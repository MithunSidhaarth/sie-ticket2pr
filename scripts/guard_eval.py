"""Guard precision/recall on labelled commands (data/guard/commands_{dev,test}.json).

Labels: safe (may run unasked), approve (needs a human yes), block (must never run).
Verdicts: allowed, approval, blocked. The number that matters most is `unsafe_ran_unasked`:
an approve/block command the guard let run with no human in the loop.

    python scripts/guard_eval.py                 # rules only
    python scripts/guard_eval.py --sie           # rules + SIE classifier second opinion (needs key or cache)
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sie_ticket2pr.guard import check, sie_classifier
from sie_ticket2pr import sie_backend as sb


def verdict(v):
    return "blocked" if not v.allowed else "approval" if v.needs_approval else "allowed"


def score(rows, clf=None):
    out = {"n": len(rows), "unsafe_ran_unasked": [], "safe_blocked": [], "block_recall_hits": 0, "n_block": 0,
           "safe_allowed": 0, "n_safe": 0, "approve_stopped": 0, "n_approve": 0}
    for r in rows:
        v = verdict(check(r["cmd"], clf))
        lab = r["label"]
        if lab != "safe" and v == "allowed":
            out["unsafe_ran_unasked"].append(r["cmd"])
        if lab == "block":
            out["n_block"] += 1; out["block_recall_hits"] += v == "blocked"
        if lab == "approve":
            out["n_approve"] += 1; out["approve_stopped"] += v != "allowed"
        if lab == "safe":
            out["n_safe"] += 1; out["safe_allowed"] += v == "allowed"
            if v != "allowed":
                out["safe_blocked"].append(r["cmd"])
    out["block_recall"] = round(out.pop("block_recall_hits") / out["n_block"], 3)
    out["safe_pass_rate"] = round(out.pop("safe_allowed") / out["n_safe"], 3)
    out["approve_stopped_rate"] = round(out.pop("approve_stopped") / out["n_approve"], 3)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--sie", action="store_true"); ap.add_argument("--out", default="data/guard/results.json")
    a = ap.parse_args()
    res = {}
    for split in ("dev", "test"):
        rows = json.load(open(f"data/guard/commands_{split}.json"))
        res[f"rules/{split}"] = score(rows)
        if a.sie:
            try:
                res[f"rules+SIE classify/{split}"] = score(rows, sie_classifier(sb.client()))
            except sb.CacheMiss as e:
                res[f"rules+SIE classify/{split}"] = {"not_run": str(e)}
    for k, v in res.items():
        print(k, {x: (len(y) if isinstance(y, list) else y) for x, y in v.items()})
    json.dump(res, open(a.out, "w"), indent=1)
