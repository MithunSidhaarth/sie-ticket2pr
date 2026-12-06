import json,pickle,random,collections,re,itertools,numpy as np
exec(open("exp_tune.py").read().split("base=dict()")[0].split("train, held")[0])  # loads D, helpers up to split
def rk(x):
    o=np.argsort(-x); r=np.empty(len(x)); r[o]=np.arange(len(x)); return r
def z(x): return (x-x.mean())/(x.std()+1e-9)
freq=collections.Counter(f for t in truths for f in t); hot={f for f,_ in freq.most_common(2)}
def metrics(preds, idl, drop_hot=False):
    h1=h5=mrr=0
    for i in idl:
        t=set(truths[i])-(hot if drop_hot else set()); p=[f for f in preds[i] if not(drop_hot and f in hot)]
        h1+=bool(set(p[:1])&t); h5+=bool(set(p[:5])&t)
        for j,f in enumerate(p):
            if f in t: mrr+=1/(j+1); break
    m=len(idl); return round(h1/m,3),round(h5/m,3),round(mrr/m,3)
allfiles=sorted(set(cf)); 
def filescore(i, wb=1,wd=1,k=60,pool=30,wf=0.0):
    s=sig[i]["full"]; fused=wb/(k+rk(s["bm"]))+wd/(k+rk(s["de"]))
    cand=np.array(sig[i]["cand"]); sel=cand[np.argsort(-fused[cand])[:pool]]
    rr=sig[i]["rr_full"][[list(cand).index(c) for c in sel]]
    sc=z(rr)+wf*z(fused[sel]); d={}
    for c,v in zip(sel,sc): d[cf[c]]=max(d.get(cf[c],-9),v)
    return d
def stem_hits(i):
    q=cases[i]["query"].lower(); return {f:(1.0 if re.sub(r"\.py$","",f.split("/")[-1]) in q and len(f.split("/")[-1])>6 else 0.0) for f in allfiles}
def predict(i, prior, wp, wm, base_floor=-3.0):
    d=filescore(i); sh=stem_hits(i)
    tot={f:d.get(f,base_floor)+wp*prior.get(f,0)+wm*sh[f] for f in allfiles}
    return sorted(tot,key=lambda f:-tot[f])
def cv(wp,wm,folds=5,seed=3):
    ids=list(range(n)); random.Random(seed).shuffle(ids); P={}
    for k in range(folds):
        te=ids[k::folds]; tr=[i for i in ids if i not in te]
        fr=collections.Counter(f for i in tr for f in truths[i]); mx=max(fr.values())
        prior={f:np.log1p(c)/np.log1p(mx) for f,c in fr.items()}
        for i in te: P[i]=predict(i,prior,wp,wm)
    return P
allids=list(range(n)); hardall=[i for i in allids if set(truths[i])-hot]
print("config               all(h1,h5,mrr)         hard(h1,h5,mrr)")
res={}
for wp,wm in itertools.product((0,0.3,0.6,1.0),(0,0.5,1.0)):
    P=cv(wp,wm); res[(wp,wm)]=(metrics(P,allids),metrics(P,hardall,True)); print(wp,wm,res[(wp,wm)])
