"""Collect raw retrieval signals per case once (BM25 / dense for 2 query rewrites, rerank scores), so tuning is offline and cheap."""
import json, re, pickle, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from sie_ticket2pr.chunks import chunk_repo
from sie_ticket2pr.retrieve import Index
from sie_ticket2pr import sie_backend as sb

def rewrite_title(q):
    t = q.strip().splitlines()[0]
    t = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", t)
    return re.sub(r"\s*\(#\d+\)\s*$", "", t)

def rewrite_clean(q):
    """Drop markdown/bullet noise and the conventional-commit prefix on every line, keep the words."""
    out = []
    for ln in q.splitlines():
        ln = re.sub(r"^[\s\*\-]*(\w+(\([^)]*\))?!?:\s*)?", "", ln).strip()
        if ln: out.append(ln)
    return "\n".join(out)

import os, time
T0=time.time()
cases = json.load(open("data/cases.json"))
if os.path.exists("/tmp/ecache.pkl"): sb._CACHE.update(pickle.load(open("/tmp/ecache.pkl","rb")))
DONE = pickle.load(open("/tmp/edone.pkl","rb")) if os.path.exists("/tmp/edone.pkl") else {}
chunks = chunk_repo("/tmp/ss")
c = sb.client()
idx = Index(chunks, c)
N = len(chunks); POOL = 50
def one(cs):
    q = cs["query"]; r = {}
    for name, qq in (("full", q), ("title", rewrite_title(q)), ("clean", rewrite_clean(q))):
        b = idx.bm.scores(qq); qv = sb.embed(c, [qq], is_query=True)[0]
        r[name] = {"bm": np.array(b, dtype="float32"), "de": (idx.emb @ qv).astype("float32")}
    hyb = np.argsort(-(r["full"]["de"]))[:0]  # placeholder
    # rerank pool: union of top 30 bm25 and top 30 dense of full query, capped
    cand = list(dict.fromkeys(list(np.argsort(-r["full"]["bm"])[:30]) + list(np.argsort(-r["full"]["de"])[:30]) +
                              list(np.argsort(-r["clean"]["bm"])[:20]) + list(np.argsort(-r["clean"]["de"])[:20])))[:80]
    r["cand"] = cand
    r["rr_full"] = np.array(sb.rerank(c, q, [idx.texts[i] for i in cand]))
    r["rr_title"] = np.array(sb.rerank(c, rewrite_title(q), [idx.texts[i] for i in cand]))
    return r
def safe(i):
    if i in DONE or time.time()-T0>85: return
    try: DONE[i]=one(cases[i])
    except Exception as e: print("err",i,e)
with ThreadPoolExecutor(8) as ex:
    list(ex.map(safe, range(len(cases))))
pickle.dump(dict(sb._CACHE), open("/tmp/ecache.pkl","wb")); pickle.dump(DONE, open("/tmp/edone.pkl","wb"))
print("progress", len(DONE), "/", len(cases))
if len(DONE)<len(cases): sys.exit(0)
sig=[DONE[i] for i in range(len(cases))]
pickle.dump({"sig": sig, "files": [ch["file"] for ch in chunks]}, open("/tmp/signals.pkl", "wb"))
print("done", len(sig), N)
