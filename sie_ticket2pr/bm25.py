"""Plain BM25 baseline (no SIE) for the with/without comparison."""
import math, re
from collections import Counter

_tok = re.compile(r"[A-Za-z_][A-Za-z0-9_]+|\d+")

def tokens(t):
    out = []
    for w in _tok.findall(t):
        out.append(w.lower())
        out.extend(p.lower() for p in re.split(r"_|(?<=[a-z])(?=[A-Z])", w) if p and p.lower() != w.lower())
    return out

class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(tokens(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = sum(self.len) / max(1, len(docs))
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - v + .5) / (v + .5)) for t, v in df.items()}

    def scores(self, query):
        q = tokens(query)
        res = []
        for c, L in zip(self.tf, self.len):
            s = 0.0
            for t in q:
                if t in c:
                    f = c[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * L / self.avg))
            res.append(s)
        return res
