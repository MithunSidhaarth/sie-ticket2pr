"""Leak-free, multi-repo benchmark.

For every case (a real commit), the index is the repo at the commit's PARENT, so the agent never
sees code written later. Splits are time-ordered: per repo, the newest 25% of cases are a frozen
final test set; the rest is dev, cut into expanding-window folds (train on older, test on newer)
for any choice that needs tuning. Every row is reported with its case count and a bootstrap 95% CI.

    python -m sie_ticket2pr.evaluate --split dev            # all methods on dev
    python -m sie_ticket2pr.evaluate --split test --final   # the one read of the final test set
Without SIE_API_KEY, SIE rows are computed from cache/sie.sqlite; rows the cache cannot answer
are reported as not run.
"""
import argparse, collections, json, math, os, re, random
import numpy as np
from .bm25 import BM25
from .history import file_history
from .retrieve import rrf
from .snapshot import chunks_at, changed_lines
from . import sie_backend as sb

REPOS_DIR = os.environ.get("T2P_REPOS", ".repos")
SEED = 20261207
TEST_FRAC = 0.25
N_FOLDS = 4


# ------------------------------------------------------------------ data + splits
def repos():
    return json.load(open("data/repos.json"))


def load_cases(names=None):
    out = []
    for r in repos():
        if names and r["name"] not in names:
            continue
        for c in json.load(open(f"data/cases/{r['name']}.json")):
            c["repo"] = r["name"]
            out.append(c)
    return out


def make_splits(cases):
    """Per repo: oldest 75% dev, newest 25% final test. Dev folds are expanding windows."""
    by = collections.defaultdict(list)
    for c in cases:
        by[c["repo"]].append(c)
    sp = {"seed": SEED, "test_frac": TEST_FRAC, "n_folds": N_FOLDS, "repos": {}}
    for name, cs in by.items():
        cs = sorted(cs, key=lambda c: (c["time"], c["sha"]))
        nt = int(round(len(cs) * TEST_FRAC))
        dev, test = cs[: len(cs) - nt], cs[len(cs) - nt:]
        blocks = np.array_split(np.arange(len(dev)), N_FOLDS + 1)
        folds = [{"train": [dev[i]["sha"] for b in blocks[: k + 1] for i in b],
                  "test": [dev[i]["sha"] for i in blocks[k + 1]]} for k in range(N_FOLDS)]
        sp["repos"][name] = {"dev": [c["sha"] for c in dev], "test": [c["sha"] for c in test],
                             "test_starts": test[0]["time"] if test else None, "folds": folds}
    return sp


def splits(cases):
    path = "data/splits.json"
    if os.path.exists(path):
        return json.load(open(path))
    sp = make_splits(cases)
    json.dump(sp, open(path, "w"), indent=1)
    return sp


def select(cases, sp, split):
    keep = set()
    for r in sp["repos"].values():
        keep.update(r["dev"] if split == "dev" else r["test"] if split == "test" else r["dev"] + r["test"])
    return [c for c in cases if c["sha"] in keep]


# ------------------------------------------------------------------ per-case context
_HIST = {}


def history(repo):
    if repo not in _HIST:
        _HIST[repo] = file_history(os.path.join(REPOS_DIR, repo))
    return _HIST[repo]


class Ctx:
    """Everything the agent may know for one case: the repo at the parent commit, and the past."""

    def __init__(self, c, **chunk_opts):
        self.c, self.repo = c, os.path.join(REPOS_DIR, c["repo"])
        self.chunks = chunks_at(self.repo, c["parent"], "src", **chunk_opts)
        self.texts = [ch["text"] for ch in self.chunks]
        self.files = list(dict.fromkeys(ch["file"] for ch in self.chunks))
        self._bm = None

    @property
    def bm(self):
        if self._bm is None:
            self._bm = BM25(self.texts)
        return self._bm

    def prior(self):
        """How often each file was changed by commits strictly older than this one (time-aware, no peeking)."""
        cnt = collections.Counter()
        for t, fs in history(self.c["repo"]):
            if t >= self.c["time"]:
                break
            cnt.update(fs)
        return cnt


_CTX = {}


def ctx(c, **opts):
    k = (c["sha"], tuple(sorted(opts.items())))
    if k not in _CTX:
        _CTX[k] = Ctx(c, **opts)
    return _CTX[k]


# ------------------------------------------------------------------ signals
IDENT = re.compile(r"`([^`\s]{3,})`|\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)\b|"
                   r"\b([a-z]+_[a-z0-9_]+|[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]+|[a-z]+[A-Z][A-Za-z0-9]*|[A-Z]{2,}-\d+)\b|\b([A-Za-z_]\w*)\(\)")


def identifiers(q):
    """Code-like tokens in the ticket: `backticked`, dotted.names, snake_case, CamelCase, IDs like SG-021, func()."""
    out = []
    for m in IDENT.finditer(q):
        tok = next(g for g in m.groups() if g)
        tok = tok.strip("`().,:;")
        if len(tok) >= 3:
            out.append(tok)
            if "." in tok:
                out.append(tok.rsplit(".", 1)[-1])
    return list(dict.fromkeys(t for t in out if len(t) >= 3))


def ident_order(cx, idents):
    """Chunks ranked by how many ticket identifiers they contain verbatim (ties broken by index)."""
    if not idents:
        return []
    s = np.array([sum(t in tx for t in idents) for tx in cx.texts], dtype=float)
    return [i for i in np.argsort(-s, kind="stable") if s[i] > 0]


def bm25_order(cx, q):
    return list(np.argsort(-np.array(cx.bm.scores(q)), kind="stable"))


def dense_scores(cx, q, model=None):
    e = sb.embed(SIE, cx.texts, model=model)
    qv = sb.embed(SIE, [q], is_query=True, model=model)[0]
    return e @ qv


def dense_order(cx, q, model=None):
    return list(np.argsort(-dense_scores(cx, q, model), kind="stable"))


def rerank_chunks(cx, q, cand, instruction=None):
    sc = sb.rerank(SIE, q, [cx.texts[i] for i in cand], instruction=instruction)
    return [cand[j] for j in np.argsort(-np.array(sc), kind="stable")]


def files_of(cx, order):
    seen = list(dict.fromkeys(cx.chunks[i]["file"] for i in order))
    return seen + [f for f in cx.files if f not in set(seen)]


SIE = None


# ------------------------------------------------------------------ methods
def m_prior(c):
    cx = ctx(c); p = cx.prior()
    return sorted(cx.files, key=lambda f: (-p[f], cx.files.index(f))), None, cx


def m_bm25(c):
    cx = ctx(c); o = bm25_order(cx, c["query"]); return files_of(cx, o), o, cx


def m_bm25_ident(c):
    cx = ctx(c); o = rrf([bm25_order(cx, c["query"])[:100], ident_order(cx, identifiers(c["query"]))[:100]])
    return files_of(cx, o), o, cx


def m_bm25_filechunk(c):
    cx = ctx(c, file_chunk=True); o = bm25_order(cx, c["query"]); return files_of(cx, o), o, cx


def m_dense(c):
    cx = ctx(c); o = dense_order(cx, c["query"]); return files_of(cx, o), o, cx


def _hybrid(cx, q, extra=()):
    return rrf([bm25_order(cx, q)[:100], dense_order(cx, q)[:100], *[e[:100] for e in extra]])


def m_hybrid(c):
    cx = ctx(c); o = _hybrid(cx, c["query"]); return files_of(cx, o), o, cx


def m_rerank(c, pool=30, instruction=None, extra=False):
    cx = ctx(c)
    h = _hybrid(cx, c["query"], [ident_order(cx, identifiers(c["query"]))] if extra else ())
    o = rerank_chunks(cx, c["query"], h[:pool], instruction) + h[pool:]
    return files_of(cx, o), o, cx


def m_hybrid_ident(c):
    cx = ctx(c); o = _hybrid(cx, c["query"], [ident_order(cx, identifiers(c["query"]))]); return files_of(cx, o), o, cx


METHODS = {
    "prior (time-aware: files most edited before this commit)": (m_prior, False),
    "BM25 only (no SIE)": (m_bm25, False),
    "BM25 + identifier exact-match (no SIE)": (m_bm25_ident, False),
    "BM25 with file-level chunks (no SIE)": (m_bm25_filechunk, False),
    "SIE dense": (m_dense, True),
    "BM25 + SIE dense (RRF)": (m_hybrid, True),
    "BM25 + SIE dense + identifiers (RRF)": (m_hybrid_ident, True),
    "BM25 + SIE dense + SIE rerank@30 (shipped)": (m_rerank, True),
}


# ------------------------------------------------------------------ metrics
def per_case(pred, truth):
    t = set(truth)
    rr = next((1 / (i + 1) for i, f in enumerate(pred) if f in t), 0.0)
    return {"hit@1": float(bool(set(pred[:1]) & t)), "hit@3": float(bool(set(pred[:3]) & t)),
            "hit@5": float(bool(set(pred[:5]) & t)), "recall@5": len(set(pred[:5]) & t) / len(t), "MRR": rr}


def boot_ci(x, n=2000, seed=SEED):
    x = np.asarray(x, float)
    if len(x) == 0:
        return (math.nan, math.nan)
    rng = np.random.default_rng(seed)
    m = x[rng.integers(0, len(x), (n, len(x)))].mean(1)
    return (round(float(np.percentile(m, 2.5)), 3), round(float(np.percentile(m, 97.5)), 3))


def summarise(rows):
    """rows: list of per-case dicts. Means plus bootstrap CI for MRR and hit@1."""
    if not rows:
        return {"n": 0}
    out = {"n": len(rows)}
    for k in rows[0]:
        out[k] = round(float(np.mean([r[k] for r in rows])), 3)
    for k in ("MRR", "hit@1", "func_hit@3"):
        if k in rows[0]:
            out[k + "_ci"] = boot_ci([r[k] for r in rows])
    return out


def name_in_message(c):
    """True when the message names an answer file (its module name as a word, e.g. 'fix(rules):')."""
    q = c["query"].lower()
    for f in c["files"]:
        stem = os.path.splitext(os.path.basename(f))[0].lower().strip("_")
        if stem and stem != "init" and re.search(r"(?<![a-z0-9])" + re.escape(stem) + r"(?![a-z0-9])", q):
            return True
    return False


def func_truth(cx, c):
    """Function/class chunks (at the parent) whose lines the commit edited."""
    out = set()
    for f in c["files"]:
        lines = changed_lines(cx.repo, c["parent"], c["sha"], f)
        for i, ch in enumerate(cx.chunks):
            if ch["file"] == f and "start" in ch and any(ch["start"] <= ln <= ch["end"] for ln in lines):
                out.add(i)
    return out


def func_metrics(cx, order, truth):
    funcs = [i for i in order if "start" in cx.chunks[i]]
    return {"func_hit@1": float(bool(set(funcs[:1]) & truth)), "func_hit@3": float(bool(set(funcs[:3]) & truth)),
            "func_hit@5": float(bool(set(funcs[:5]) & truth))}


def evaluate(cases, method_fn):
    """Per-case rows: file metrics for every case, function metrics where the truth is non-empty."""
    rows, frows = [], []
    for c in cases:
        pred, order, cx = method_fn(c)
        r = per_case(pred[:10], c["files"]); r["_sha"] = c["sha"]
        rows.append(r)
        if order is not None:
            ft = func_truth(cx, c)
            if ft:
                fr = func_metrics(cx, order, ft); fr["_sha"] = c["sha"]; frows.append(fr)
    return rows, frows


def strip(rows):
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]


def report(cases, methods, label):
    """All methods on `cases`; pooled, per repo, without name-in-message cases, and the hard cut."""
    res = {"label": label, "n_cases": len(cases), "methods": {}}
    flag = {c["sha"]: name_in_message(c) for c in cases}
    unseen = {c["sha"]: not (set(c["files"]) & set(ctx(c).files)) for c in cases}
    # hard cut: an answer file outside the two files most edited BEFORE this commit (time-aware)
    hard = {}
    for c in cases:
        top2 = {f for f, _ in ctx(c).prior().most_common(2)}
        hard[c["sha"]] = bool(set(c["files"]) - top2)
    res["n_name_in_message"] = sum(flag.values())
    res["n_answer_not_in_index"] = sum(unseen.values())
    res["n_hard"] = sum(hard.values())
    for name, (fn, needs_sie) in methods.items():
        try:
            rows, frows = evaluate(cases, fn)
        except sb.CacheMiss as e:
            res["methods"][name] = {"not_run": str(e)}
            print(f"{name:55s} not run ({e})", flush=True)
            continue
        by = collections.defaultdict(list)
        repo_of = {c["sha"]: c["repo"] for c in cases}
        for r in rows:
            by[repo_of[r["_sha"]]].append(r)
        res["methods"][name] = {
            "pooled": summarise(strip(rows)),
            "per_repo": {k: summarise(strip(v)) for k, v in sorted(by.items())},
            "without_name_in_message": summarise(strip([r for r in rows if not flag[r["_sha"]]])),
            "hard": summarise(strip([r for r in rows if hard[r["_sha"]]])),
            "function_level": summarise(strip(frows)) if frows else {"n": 0},
            "_rr": {r["_sha"]: r["MRR"] for r in rows},
        }
        p = res["methods"][name]["pooled"]
        print(f"{name:55s} n={p['n']} hit@1={p['hit@1']} hit@5={p['hit@5']} MRR={p['MRR']} {p['MRR_ci']}", flush=True)
    return res


def paired_delta(res, a, b, n=2000):
    """MRR(b) - MRR(a) on the same cases, with a paired bootstrap CI."""
    ra, rb = res["methods"][a].get("_rr"), res["methods"][b].get("_rr")
    if not ra or not rb:
        return None
    keys = sorted(set(ra) & set(rb))
    d = np.array([rb[k] - ra[k] for k in keys])
    lo, hi = boot_ci(d, n)
    return {"delta": round(float(d.mean()), 3), "ci": (lo, hi), "n": len(keys)}


def main():
    global SIE
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--final", action="store_true", help="required to read the frozen final test set")
    ap.add_argument("--repos", nargs="*")
    ap.add_argument("--methods", nargs="*", help="substrings of method names to run")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.split in ("test", "all") and not a.final:
        ap.error("the final test set is read once: pass --final")
    SIE = sb.client()
    cases = load_cases(a.repos)
    sp = splits(load_cases())
    cs = select(cases, sp, a.split)
    ms = {k: v for k, v in METHODS.items() if not a.methods or any(s.lower() in k.lower() for s in a.methods)}
    res = report(cs, ms, a.split)
    base = "BM25 only (no SIE)"
    res["delta_vs_bm25"] = {k: paired_delta(res, base, k) for k in ms if k != base and base in res["methods"]}
    res["sie_calls"] = dict(sb.STATS)
    for v in res["methods"].values():
        v.pop("_rr", None)
    out = a.out or f"data/results_{a.split}.json"
    json.dump(res, open(out, "w"), indent=1)
    print("wrote", out, "| SIE", sb.STATS)


if __name__ == "__main__":
    main()
