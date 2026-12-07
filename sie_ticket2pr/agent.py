"""Ticket-to-PR triage agent.
ticket -> SIE retrieval -> files + tests to touch -> guarded test run -> human-approval gate -> audit log.
It proposes a plan and never edits a shared branch itself."""
import argparse, json, os, subprocess, sys, time
from .chunks import chunk_repo
from .retrieve import Index
from .guard import check

TEST_TIMEOUT = int(os.environ.get("T2P_TEST_TIMEOUT", "120"))

def pick_tests(repo, files, idx, ticket, k=1):
    tests_chunks = chunk_repo(repo, "tests")
    if not tests_chunks:
        return []
    from .retrieve import Index as I
    ti = I(tests_chunks, idx.sie)
    return ti.locate(ticket, "rerank" if idx.sie else "bm25", k)

def run_guarded(cmd, repo, log, approve):
    v = check(cmd)
    entry = {"t": time.strftime("%H:%M:%S"), "cmd": cmd, **v.as_dict()}
    if not v.allowed:
        log.append(entry); return None
    if v.needs_approval and not approve(cmd):
        entry["reason"] += " (declined)"; log.append(entry); return None
    try:
        p = subprocess.run(cmd, shell=True, cwd=repo, capture_output=True, text=True, timeout=TEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        entry["exit"] = "timeout"; entry["tail"] = [f"stopped after {TEST_TIMEOUT}s"]
        log.append(entry); return None
    entry["exit"] = p.returncode
    entry["tail"] = (p.stdout + p.stderr).strip().splitlines()[-2:]
    log.append(entry)
    return p

def triage(repo, ticket, sie=None, approve=lambda c: False, run_tests=True):
    log = []
    idx = Index(chunk_repo(repo), sie)
    method = "rerank" if sie else "bm25"
    files = idx.locate(ticket, method, 5)
    tests = pick_tests(repo, files, idx, ticket)
    proof = None
    if run_tests and tests:
        p = run_guarded(f"{sys.executable} -m pytest -q -x " + " ".join(tests), repo, log, approve)
        proof = None if p is None else {"exit": p.returncode, "tail": log[-1]["tail"]}
    return {"ticket": ticket[:200], "method": method, "files": files, "tests": tests,
            "baseline_tests": proof, "log": log,
            "status": "plan ready, waiting for human approval before any edit"}

def pretty(out):
    """Screen-friendly plan: what the agent found, what it ran, what it refused."""
    L = ["", "TICKET   " + out["ticket"].splitlines()[0][:90], "METHOD   " + out["method"], "", "FILES TO LOOK AT"]
    L += [f"  {i}. {f}" for i, f in enumerate(out["files"], 1)]
    L += ["", "COVERING TEST   " + (", ".join(out["tests"]) or "none found")]
    for e in out["log"]:
        mark = "ran    " if e.get("allowed") and "exit" in e else "BLOCKED"
        L.append(f"  [{mark}] {e['cmd'][:70]}  ->  {e.get('exit', e.get('reason', ''))}")
        if e.get("tail"): L.append("            " + e["tail"][-1])
    L += ["", "STATUS   " + out["status"], ""]
    return "\n".join(L)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--pretty", action="store_true", help="human-readable plan instead of JSON")
    ap.add_argument("--no-sie", action="store_true")
    ap.add_argument("--try", dest="extra", action="append", default=[], help="extra command the agent wants to run (goes through the guard)")
    a = ap.parse_args()
    from . import sie_backend as sb
    sie = None if a.no_sie else sb.client()
    try:
        out = triage(a.repo, a.ticket, sie)
    except sb.CacheMiss:
        print("no SIE_API_KEY and this repo is not in the SIE cache: falling back to BM25", file=sys.stderr)
        out = triage(a.repo, a.ticket, None)
    for c in a.extra:
        run_guarded(c, a.repo, out["log"], lambda cmd: False)
    print(pretty(out) if a.pretty else json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
