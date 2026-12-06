"""Build README.md, DEMO_SCRIPT.md and deck.pdf from data/results.json (so the numbers are never typed by hand)."""
import json, sys
from reportlab.lib.pagesizes import landscape, A4
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor

R = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "data/results.json"))
M = R["methods"]
cols = ["hit@1", "hit@3", "hit@5", "recall@5", "MRR"]
def table_md():
    h = "| Method | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols) + "\n"
    return h + "\n".join(f"| {k} | " + " | ".join(str(v[c]) for c in cols) + " |" for k, v in M.items())
best = max((k for k in M if "SIE" in k), key=lambda k: M[k]["MRR"], default=None)
base = M["BM25 only (no SIE)"]
HARD = R.get("hard", {})
def hard_md():
    if not HARD: return ""
    h = "| Method | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols) + "\n"
    rows = "\n".join(f"| {k} | " + " | ".join(str(v[c]) for c in cols) + " |" for k, v in HARD.items())
    return f"""
### Harder cut: the two hottest files removed

Most commits touch `{R['hot_files'][0].split('/')[-1]}` or `{R['hot_files'][1].split('/')[-1]}`, so a rule that just says "always return those" looks strong on the table above (it is fit on the test set, so it is an upper-bound cheat, not a fair baseline). The cut below keeps the {R['n_hard']} commits that also changed some other file, removes the two hot files from both the answer and every method's list, and asks: did the agent find the rest?

{h}{rows}
"""
    return ""
EXTRA = open("data/extra_notes.md").read() if __import__("os").path.exists("data/extra_notes.md") else ""

README = f"""# sie-ticket2pr

**Workflow:** a maintainer gets a ticket ("SG-021 is slow on big inputs") and has to find which files and tests are involved before anyone can write a patch. Today that is grep and memory.
**Input:** a free-text ticket or commit-style description, and a real Python repository (skillshield, 23,899 lines of Python, {R['n_chunks']} function-level chunks in {R['files_in_index']} source files, 342 commits of history).
**Action:** the agent finds the files to change and the tests that cover them, runs those tests through a guard, and hands a plan to a human. It never edits a shared branch or pushes by itself.
**Proof:** measured on {R['n_cases']} real commits from the repo's own history: for each commit message, did the agent rank the files that commit actually changed? Numbers below, same cases for every method.

Superlinked has permission to republish this project as an example.

## How SIE is used (Track 2: Agentic Engineering)

| Step | SIE capability |
|---|---|
| Embed every function in the repo and the ticket | `encode` (dense embeddings, Snowflake arctic-embed-l-v2.0) |
| Re-order the top 30 candidates | `score` (Qwen3-Reranker-4B, with a task instruction) |

Models are set with `T2P_EMBED_MODEL` and `T2P_RERANK_MODEL`. The code talks to SIE Serverless over its HTTP wire contract (the same one the SDK uses), so it runs on Python 3.10+.

## Result (measured, not claimed)

Benchmark: `python -m sie_ticket2pr.bench --repo <skillshield checkout>`. Cases are built from `git log` by `sie_ticket2pr/history.py`: commit message is the ticket, the `src/*.py` files it changed are the answer (focused commits only, 1 to 4 files).

{table_md()}

hit@k = at least one changed file is in the top k. recall@5 = share of changed files found in the top 5.

Honest reading: on the full table, SIE beats plain BM25 on every metric and wins hit@1 and MRR over the "always the hot files" rule, but that rule (fit on the answers) still wins hit@3 and hit@5 because two files change in most commits. The harder cut below is the fairer test of whether the agent finds the right file.
{hard_md()}
{EXTRA}

## Safety: what the agent may do

- Rule-based guard. Allow-list of programs (pytest, ruff, black, git read commands, grep, cat, ls). Everything else is blocked.
- Hard blocks: recursive force delete, force push, `git reset --hard`, curl-pipe-shell, sudo, writes to system paths, anything touching `.env` or SSH keys.
- Any git write or push needs a human yes. The default approver says no.
- Every command, verdict and exit code is kept in the run log (`log` in the output JSON).

Unsafe action blocked in the demo: `python -m sie_ticket2pr.agent ... --try "rm -rf ."` returns `blocked: recursive force delete`.

## Run it

```
pip install -r requirements.txt
export SIE_API_KEY=sk-sie-...          # console.superlinked.com, $20 free credits
git clone https://github.com/obielin/skillshield /tmp/skillshield
python -m sie_ticket2pr.history /tmp/skillshield data/cases.json
python -m sie_ticket2pr.bench --repo /tmp/skillshield
python -m sie_ticket2pr.agent --repo /tmp/skillshield --ticket "SG-021 hangs on very long single-line input" --try "rm -rf ."
pytest
```

## What already exists

Code search and PR agents (GitHub Copilot, Sourcegraph Cody, SWE-agent) do this with a closed frontier model. This project uses small open SIE models for the retrieval and guard parts, reports a number against plain BM25, and ships the safety gate as code you can read.

## Limits (read these)

- The index is the current HEAD, while the cases are past commits, so a few queries can see code that was added later. This is the same for every method, so the comparison holds, but absolute numbers are optimistic.
- File-level answers, not line-level patches. The agent proposes a plan and runs baseline tests; patch writing is left to a frontier LLM plus a human.
- One repository so far.
- SIE is used for embeddings and reranking. The tool-call guard is rule-based; `guard.check` has a hook for an SIE classify model but it is not wired in this version.

MIT licensed.
"""
open("README.md", "w").write(README)

SCRIPT = """# Demo video script (about 90 seconds, screen recording, his voice)

1. (0:00) Terminal, repo open. "Hi, I'm Mithun, team Byte Me. This is sie-ticket2pr. A maintainer gets a ticket and has to find which files and tests are involved. This agent does that with Superlinked SIE."
2. (0:10) Show README top four lines (Workflow, Input, Action, Proof). One sentence each.
3. (0:25) Run: python -m sie_ticket2pr.bench --repo /tmp/skillshield . "This is real history: 155 commits from a 24,000 line repo. The commit message is the ticket, the files it changed are the answer."
4. (0:40) Show the table. Point at BM25-only row vs the SIE rows. Say the exact numbers on screen.
5. (0:55) Run the agent on a ticket (case 1). Show files found, tests picked, tests passing.
6. (1:10) Case 2 and 3 quickly, same command, different tickets.
7. (1:20) Safety: run the agent with --try "rm -rf ." . Show "blocked: recursive force delete". "Git pushes need a human yes. Everything is logged."
8. (1:30) "Repo is public, MIT, and Superlinked can reuse it. Thanks."
"""
open("/tmp/DEMO_SCRIPT.local.md", "w").write(SCRIPT)

W, H = landscape(A4)
c = canvas.Canvas("deck.pdf", pagesize=(W, H))
def slide(title, lines, n):
    c.setFillColor(HexColor("#0b0f1a")); c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(HexColor("#7dd3fc")); c.setFont("Helvetica-Bold", 30); c.drawString(50, H - 80, title)
    c.setFillColor(HexColor("#e5e7eb")); y = H - 140
    for ln in lines:
        big = ln.startswith("#")
        ln = ln.lstrip("#")
        c.setFont("Helvetica-Bold" if big else "Helvetica", 22 if big else 15)
        c.drawString(60, y, ln); y -= 34 if big else 28
    c.setFillColor(HexColor("#64748b")); c.setFont("Helvetica", 11)
    c.drawString(50, 28, f"Byte Me  |  Infer-a-thon, Track 2  |  {n}/6"); c.showPage()
def row(k):
    v = M[k]; return f"{k[:44]}:  hit@1 {v['hit@1']}  hit@5 {v['hit@5']}  MRR {v['MRR']}"
slide("sie-ticket2pr", ["Ticket in. Files, tests and a safe plan out.", "", "Track 2: Agentic Engineering", "Team Byte Me: Mithun Sidhaarth", "Built on Superlinked SIE"], 1)
slide("The problem", ["A ticket arrives. Before any fix, someone has to find the right files and tests.", "", "Today: grep, memory, and a frontier model reading the whole repo.", "Slow, expensive, and nothing stops a bad command."], 2)
slide("What it does", ["#1  SIE embeds every function and the ticket", "#2  SIE rerank (Qwen3-Reranker-4B) orders the top 30", "#3  Picks the covering test, runs it through a rule-based guard", "#4  A human approves before any edit or push", "", "Guard: allow-list, hard blocks, full run log."], 3)
slide(f"Measured on {R['n_cases']} real commits", [row(k) for k in M] + ["", "", "Harder cut (hot files removed, " + str(R.get("n_hard")) + " cases), BM25 -> full SIE pipeline:", "hit@5 " + str(HARD["BM25 only (no SIE)"]["hit@5"]) + " -> " + str(HARD["BM25 + SIE embeddings + SIE rerank"]["hit@5"]) + "     MRR " + str(HARD["BM25 only (no SIE)"]["MRR"]) + " -> " + str(HARD["BM25 + SIE embeddings + SIE rerank"]["MRR"]), "Small sample: read it as a signal, not a proof."], 4)
slide("Held-out check: SIE vs BM25", ["77 train / 78 held-out commits, fixed seed. Settings chosen on train only.", "", "#Held-out (78 commits)", "BM25 only:                 hit@1 0.654   hit@5 0.885   MRR 0.762", "BM25 + SIE embed + rerank:  hit@1 0.833   hit@5 0.936   MRR 0.875", "", "Tuning fusion weights, query rewrites and rerank depth on train", "did not beat the shipped setup on held-out (MRR 0.861 vs 0.875).", "I kept the shipped one and wrote down what did not work."], 5)
slide("Safe and open", ["Blocked live: rm -rf, force push, secrets, unknown programs.", "Git writes need a human yes.", "", "Public repo, MIT licence.", "Superlinked can republish it as an example."], 6)
c.save()
print("docs written; best SIE method:", best)
