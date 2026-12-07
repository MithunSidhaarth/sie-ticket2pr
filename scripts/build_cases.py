"""Clone the benchmark repos (pinned commits from data/repos.json) and write data/cases/<repo>.json.

    python scripts/build_cases.py            # clones into .repos/ if missing
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sie_ticket2pr.history import build

ROOT = os.environ.get("T2P_REPOS", ".repos")


def ensure(r):
    path = os.path.join(ROOT, r["name"])
    if not os.path.isdir(path):
        os.makedirs(ROOT, exist_ok=True)
        subprocess.run(["git", "clone", "-q", r["url"], path], check=True)
    subprocess.run(["git", "-C", path, "cat-file", "-e", r["head"]], check=True)
    return path


if __name__ == "__main__":
    os.makedirs("data/cases", exist_ok=True)
    for r in json.load(open("data/repos.json")):
        path = ensure(r)
        cases = build(path, r["limit"], prefix=r["prefix"], test_prefix=r["tests"], name=r["name"], rev=r["head"])
        json.dump(cases, open(f"data/cases/{r['name']}.json", "w"), indent=1)
        print(r["name"], len(cases), "cases")
