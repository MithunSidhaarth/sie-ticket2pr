"""Benchmark: does SIE find the files a real commit changed? Real repo history, measured."""
import argparse, json, os, collections
from .chunks import chunk_repo
from .retrieve import Index, files_from_chunks

def score(preds, truths):
    n = len(truths)
    res = {}
    for k in (1, 3, 5):
        res[f"hit@{k}"] = round(sum(bool(set(p[:k]) & set(t)) for p, t in zip(preds, truths)) / n, 3)
    res["recall@5"] = round(sum(len(set(p[:5]) & set(t)) / len(t) for p, t in zip(preds, truths)) / n, 3)
    mrr = 0
    for p, t in zip(preds, truths):
        for i, f in enumerate(p):
            if f in t:
                mrr += 1 / (i + 1)
                break
    res["MRR"] = round(mrr / n, 3)
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--cases", default="data/cases.json")
    ap.add_argument("--out", default="data/results.json")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-sie", action="store_true")
    a = ap.parse_args()
    cases = json.load(open(a.cases))
    if a.limit:
        cases = cases[: a.limit]
    chunks = chunk_repo(a.repo)
    sie = None
    if not a.no_sie:
        from . import sie_backend as sb
        sie = sb.client()
    idx = Index(chunks, sie)
    truths = [c["files"] for c in cases]
    freq = collections.Counter(f for t in truths for f in t)
    prior = [f for f, _ in freq.most_common(5)]
    hot = {f for f, _ in freq.most_common(2)}
    hard_idx = [i for i, t in enumerate(truths) if set(t) - hot]
    sub_t = [[f for f in truths[i] if f not in hot] for i in hard_idx]
    sub_p = lambda preds, idx: [preds[i] for i in idx]
    results = {"hot_files": sorted(hot), "n_hard": len(hard_idx), "n_cases": len(cases), "n_chunks": len(chunks),
               "files_in_index": len({c["file"] for c in chunks}),
               "methods": {"prior (always the most-edited files)": score([prior] * len(cases), truths)}}
    methods = ["bm25"] + ([] if a.no_sie else ["dense", "hybrid", "rerank"])
    names = {"bm25": "BM25 only (no SIE)", "dense": "SIE embeddings", "hybrid": "BM25 + SIE embeddings",
             "rerank": "BM25 + SIE embeddings + SIE rerank"}
    for m in methods:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            preds = list(ex.map(lambda c: idx.locate(c["query"], m, 5), cases))
        results["methods"][names[m]] = score(preds, truths)
        results.setdefault("hard", {})[names[m]] = score([[f for f in p if f not in hot][:5] for p in sub_p(preds, hard_idx)], [t for t in sub_t])
        print(names[m], results["methods"][names[m]], flush=True)
    results["hard"]["prior (always the most-edited files)"] = score([[f for f in prior if f not in hot][:5]] * len(hard_idx), sub_t)
    json.dump(results, open(a.out, "w"), indent=1)

if __name__ == "__main__":
    main()
