import os
from sie_ticket2pr.bm25 import BM25
from sie_ticket2pr.bench import score

def test_bm25_ranks_relevant_first():
    docs = ["parse the config file", "send email to user", "render pdf report"]
    s = BM25(docs).scores("pdf report render")
    assert s.index(max(s)) == 2

def test_score_metrics():
    r = score([["a", "b"], ["c", "d"]], [["b"], ["x"]])
    assert r["hit@1"] == 0.0 and r["hit@3"] == 0.5 and r["MRR"] == 0.25
