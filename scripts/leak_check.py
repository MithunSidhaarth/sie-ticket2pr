"""How much does indexing HEAD (the old benchmark) inflate scores? Dev cases only, BM25 (no SIE).

Same cases, same method; the only difference is which snapshot of the code is indexed:
HEAD of the pinned repo (later code visible) vs the commit's parent (leak-free).
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sie_ticket2pr import evaluate as ev
from sie_ticket2pr.bm25 import BM25
from sie_ticket2pr.snapshot import chunks_at

cases = ev.select(ev.load_cases(), ev.splits(ev.load_cases()), "dev")
heads = {r["name"]: r["head"] for r in ev.repos()}
head_idx = {}
out = {}
for name in sorted(heads):
    cs = [c for c in cases if c["repo"] == name]
    if name not in head_idx:
        ch = chunks_at(os.path.join(ev.REPOS_DIR, name), heads[name], "src")
        head_idx[name] = (ch, BM25([x["text"] for x in ch]))
    ch, bm = head_idx[name]
    rr_head, rr_par = [], []
    for c in cs:
        o = np.argsort(-np.array(bm.scores(c["query"])), kind="stable")
        rr_head.append(ev.per_case(list(dict.fromkeys(ch[i]["file"] for i in o)), c["files"])["MRR"])
        rr_par.append(ev.per_case(ev.m_bm25(c)[0], c["files"])["MRR"])
    d = np.array(rr_head) - np.array(rr_par)
    out[name] = {"n": len(cs), "MRR_head_index": round(float(np.mean(rr_head)), 3),
                 "MRR_parent_index": round(float(np.mean(rr_par)), 3), "delta": round(float(d.mean()), 3),
                 "delta_ci": ev.boot_ci(d)}
    print(name, out[name])
json.dump(out, open("data/leak_check.json", "w"), indent=1)
