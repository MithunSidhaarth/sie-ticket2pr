"""Build a benchmark from REAL repo history: commit message -> source files it changed."""
import json, subprocess, sys, re

def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout

def build(repo, limit=400, min_len=40):
    out = _git(repo, "log", f"-n{limit}", "--no-merges", "--name-only", "--pretty=format:<<REC>>%H<<F>>%s<<F>>%b<<F>>")
    cases = []
    for rec in out.split("<<REC>>"):
        rec = rec.strip()
        if not rec:
            continue
        parts = rec.split("<<F>>")
        sha, subj, body = parts[0], parts[1], parts[2]
        flist = [f for f in parts[3].split("\n") if f.strip()]
        src = [f for f in flist if f.startswith("src/") and f.endswith(".py")]
        if not src or len(src) > 4:
            continue  # keep focused changes: 1-4 source files
        text = (subj + "\n" + body).strip()
        text = re.sub(r"Co-authored-by:.*", "", text)
        if len(text) < min_len:
            continue
        cases.append({"sha": sha, "query": text[:1200], "files": src})
    return cases

if __name__ == "__main__":
    repo, outp = sys.argv[1], sys.argv[2]
    c = build(repo)
    json.dump(c, open(outp, "w"), indent=1)
    print(len(c), "cases")
