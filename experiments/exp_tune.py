import json, pickle, random, itertools, collections
import numpy as np
D=pickle.load(open("/tmp/signals.pkl","rb")); sig=D["sig"]; cf=D["files"]
cases=json.load(open("data/cases.json")); truths=[c["files"] for c in cases]
n=len(cases); ids=list(range(n)); random.Random(7).shuffle(ids)
train, held = ids[:77], ids[77:]
freq=collections.Counter(f for t in truths for f in t); hot={f for f,_ in freq.most_common(2)}
hard=[i for i in held if set(truths[i])-hot]
def rk(x): # rank positions (0 best)
    o=np.argsort(-x); r=np.empty(len(x)); r[o]=np.arange(len(x)); return r
def z(x): return (x-x.mean())/(x.std()+1e-9)
def files(order):
    seen=[];
    for i in order:
        f=cf[i]
        if f not in seen: seen.append(f)
    return seen
def agg(scorevec, mode):
    d={}
    for i,s in enumerate(scorevec): d.setdefault(cf[i],[]).append(s)
    f={k:(max(v) if mode=="max" else max(v)+0.3*sorted(v)[-2] if len(v)>1 and mode=="top2" else max(v)) for k,v in d.items()}
    return sorted(f,key=lambda k:-f[k])
def metrics(preds, idl, drop_hot=False):
    h1=h5=mrr=0
    for i in idl:
        t=set(truths[i])-(hot if drop_hot else set()); p=[f for f in preds[i] if not(drop_hot and f in hot)]
        h1+=bool(set(p[:1])&t); h5+=bool(set(p[:5])&t)
        for j,f in enumerate(p):
            if f in t: mrr+=1/(j+1); break
    m=len(idl); return round(h1/m,3),round(h5/m,3),round(mrr/m,3)
def pipeline(i, q="full", wb=1.0, wd=1.0, k=60, pool=30, rr="rr_full", wr=1.0, wf=0.0, mode="max"):
    s=sig[i]; b,d=s[q]["bm"],s[q]["de"]
    fused=wb/(k+rk(b))+wd/(k+rk(d))   # weighted RRF over all chunks
    if wr==0: return agg(fused,mode)
    cand=np.array(s["cand"]); cf_=fused[cand]; order=np.argsort(-cf_)[:pool]
    sel=cand[order]; rrs=s[rr][order] if False else s[rr][[list(cand).index(c) for c in sel]]
    final=np.full(len(b),-1e9); 
    sc=wr*z(rrs)+wf*z(fused[sel])
    final[sel]=sc+1e3
    final[np.setdiff1d(np.arange(len(b)),sel)]=fused[np.setdiff1d(np.arange(len(b)),sel)]
    return agg(final,mode)
def evalcfg(idl, **kw):
    P={i:pipeline(i,**kw) for i in idl}; return P
base=dict()
def show(name, **kw):
    P=evalcfg(range(n),**kw)
    print(f"{name:40s} train {metrics(P,train)} held {metrics(P,held)} hard {metrics(P,hard,True)}")
show("baseline (as shipped: full,pool30)")
show("bm25 only", wb=1,wd=0,wr=0)
grid=[]
for q in ("full","title","clean"):
  for wd in (0.5,1,2):
    for pool in (15,30,50):
      for rr in ("rr_full","rr_title"):
        for wf in (0,0.3,0.7):
          for mode in ("max","top2"):
            kw=dict(q=q,wd=wd,pool=pool,rr=rr,wf=wf,mode=mode)
            P=evalcfg(train,**kw); grid.append((metrics(P,train)[2],metrics(P,train)[1],kw))
grid.sort(key=lambda x:(-x[0],-x[1]))
for g in grid[:5]: print("TRAIN-BEST",g)
best=grid[0][2]; show("tuned on train only", **best)
json.dump({"best":best,"train_mrr":grid[0][0]},open("data/tuned_config.json","w"))
