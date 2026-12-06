"""Localise a ticket to files: BM25 and SIE dense are fused, then SIE reranks."""
import numpy as np
from .bm25 import BM25

def rrf(rank_lists, k=60):
    sc = {}
    for rl in rank_lists:
        for r, i in enumerate(rl):
            sc[i] = sc.get(i, 0) + 1 / (k + r + 1)
    return [i for i, _ in sorted(sc.items(), key=lambda x: -x[1])]

def files_from_chunks(chunks, order):
    seen, out = set(), []
    for i in order:
        f = chunks[i]["file"]
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out

class Index:
    def __init__(self, chunks, sie=None):
        self.chunks, self.sie = chunks, sie
        self.texts = [c["text"] for c in chunks]
        self.bm = BM25(self.texts)
        self.emb = None
        if sie is not None:
            from . import sie_backend as sb
            self.emb = sb.embed(sie, self.texts)

    def bm25_order(self, q):
        s = np.array(self.bm.scores(q))
        return list(np.argsort(-s))

    def dense_order(self, q):
        from . import sie_backend as sb
        qv = sb.embed(self.sie, [q], is_query=True)[0]
        return list(np.argsort(-(self.emb @ qv)))

    def hybrid_order(self, q):
        return rrf([self.bm25_order(q)[:100], self.dense_order(q)[:100]])

    def rerank_order(self, q, pool=30):
        from . import sie_backend as sb
        cand = self.hybrid_order(q)[:pool]
        sc = sb.rerank(self.sie, q, [self.texts[i] for i in cand])
        return [cand[j] for j in np.argsort(-np.array(sc))] + self.hybrid_order(q)[pool:]

    def locate(self, q, method="rerank", k=5):
        order = {"bm25": self.bm25_order, "dense": getattr(self, "dense_order", None),
                 "hybrid": self.hybrid_order, "rerank": self.rerank_order}[method](q)
        return files_from_chunks(self.chunks, order)[:k]
