"""Build a benchmark from REAL repo history: commit message -> source files it changed.

Each case also records the parent commit (the leak-free index is built there), the commit time
(for time-ordered splits) and the test files the commit touched.
"""
import argparse, json, subprocess, re


def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def build(repo, limit=400, min_len=40, prefix="src/", test_prefix="tests/", max_files=4, name=None, rev="HEAD"):
    out = _git(repo, "log", rev, f"-n{limit}", "--no-merges", "--name-only",
               "--pretty=format:<<REC>>%H<<F>>%P<<F>>%ct<<F>>%s<<F>>%b<<F>>")
    cases = []
    for rec in out.split("<<REC>>"):
        rec = rec.strip()
        if not rec:
            continue
        parts = rec.split("<<F>>")
        sha, parents, ts, subj, body = parts[0], parts[1].split(), int(parts[2]), parts[3], parts[4]
        flist = [f for f in parts[5].split("\n") if f.strip()]
        src = [f for f in flist if f.startswith(prefix) and f.endswith(".py")]
        if not src or len(src) > max_files or len(parents) != 1:
            continue  # keep focused changes: 1-4 source files, ordinary (non-root) commits
        text = (subj + "\n" + body).strip()
        text = re.sub(r"Co-authored-by:.*", "", text)
        text = re.sub(r"Signed-off-by:.*", "", text).strip()
        if len(text) < min_len:
            continue
        c = {"sha": sha, "query": text[:1200], "files": src, "parent": parents[0], "time": ts,
             "tests": [f for f in flist if f.startswith(test_prefix) and f.endswith(".py")]}
        if name:
            c["repo"] = name
        cases.append(c)
    return cases


def file_history(repo, prefix="src/", rev="HEAD"):
    """[(time, [files])] for every non-merge commit, oldest first: the past a time-aware prior may use."""
    out = _git(repo, "log", rev, "--no-merges", "--name-only", "--pretty=format:<<REC>>%ct")
    res = []
    for rec in out.split("<<REC>>"):
        rec = rec.strip()
        if not rec:
            continue
        lines = rec.splitlines()
        res.append((int(lines[0]), [f for f in lines[1:] if f.startswith(prefix) and f.endswith(".py")]))
    return sorted(res)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repo"); ap.add_argument("out")
    ap.add_argument("--prefix", default="src/"); ap.add_argument("--tests", default="tests/")
    ap.add_argument("--limit", type=int, default=400); ap.add_argument("--name")
    a = ap.parse_args()
    c = build(a.repo, a.limit, prefix=a.prefix, test_prefix=a.tests, name=a.name)
    json.dump(c, open(a.out, "w"), indent=1)
    print(len(c), "cases")
