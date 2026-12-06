# sie-ticket2pr

**Workflow:** a maintainer gets a ticket ("SG-021 is slow on big inputs") and has to find which files and tests are involved before anyone can write a patch. Today that is grep and memory.
**Input:** a free-text ticket or commit-style description, and a real Python repository (skillshield, 23,899 lines of Python, 267 function-level chunks in 14 source files, 342 commits of history).
**Action:** the agent finds the files to change and the tests that cover them, runs those tests through a guard, and hands a plan to a human. It never edits a shared branch or pushes by itself.
**Proof:** measured on 155 real commits from the repo's own history: for each commit message, did the agent rank the files that commit actually changed? Numbers below, same cases for every method.

Superlinked has permission to republish this project as an example.

## How SIE is used (Track 2: Agentic Engineering)

| Step | SIE capability |
|---|---|
| Embed every function in the repo and the ticket | `encode` (dense embeddings, Snowflake arctic-embed-l-v2.0) |
| Re-order the top 30 candidates | `score` (Qwen3-Reranker-4B, with a task instruction) |

Models are set with `T2P_EMBED_MODEL` and `T2P_RERANK_MODEL`. The code talks to SIE Serverless over its HTTP wire contract (the same one the SDK uses), so it runs on Python 3.10+.

## Result (measured, not claimed)

Benchmark: `python -m sie_ticket2pr.bench --repo <skillshield checkout>`. Cases are built from `git log` by `sie_ticket2pr/history.py`: commit message is the ticket, the `src/*.py` files it changed are the answer (focused commits only, 1 to 4 files).

| Method | hit@1 | hit@3 | hit@5 | recall@5 | MRR |
|---|---|---|---|---|---|
| prior (always the most-edited files) | 0.742 | 0.923 | 0.955 | 0.93 | 0.828 |
| BM25 only (no SIE) | 0.71 | 0.89 | 0.903 | 0.879 | 0.796 |
| SIE embeddings | 0.826 | 0.877 | 0.929 | 0.898 | 0.863 |
| BM25 + SIE embeddings | 0.839 | 0.89 | 0.935 | 0.925 | 0.872 |
| BM25 + SIE embeddings + SIE rerank | 0.839 | 0.929 | 0.942 | 0.931 | 0.881 |

hit@k = at least one changed file is in the top k. recall@5 = share of changed files found in the top 5.

Honest reading: on the full table, SIE beats plain BM25 on every metric and wins hit@1 and MRR over the "always the hot files" rule, but that rule (fit on the answers) still wins hit@3 and hit@5 because two files change in most commits. The harder cut below is the fairer test of whether the agent finds the right file.

### Harder cut: the two hottest files removed

Most commits touch `rules.py` or `scanner.py`, so a rule that just says "always return those" looks strong on the table above (it is fit on the test set, so it is an upper-bound cheat, not a fair baseline). The cut below keeps the 34 commits that also changed some other file, removes the two hot files from both the answer and every method's list, and asks: did the agent find the rest?

| Method | hit@1 | hit@3 | hit@5 | recall@5 | MRR |
|---|---|---|---|---|---|
| BM25 only (no SIE) | 0.559 | 0.676 | 0.676 | 0.64 | 0.618 |
| SIE embeddings | 0.588 | 0.618 | 0.676 | 0.662 | 0.616 |
| BM25 + SIE embeddings | 0.618 | 0.647 | 0.676 | 0.669 | 0.638 |
| BM25 + SIE embeddings + SIE rerank | 0.618 | 0.765 | 0.765 | 0.757 | 0.691 |
| prior (always the most-edited files) | 0.441 | 0.676 | 0.676 | 0.61 | 0.549 |


## Three real cases, end to end

Each ticket is a real past commit message from the repo. The agent ranks files with SIE, picks the covering test file, and runs it through the guard.

**Case 1** `9b62dcb`: "fix: SG-021 slow input, MCP Base64 at a high threshold, and escaped report text (#266)"

- Real files changed: `cli.py`, `rules.py`, `scanner.py`
- Agent top 5: `rules.py`, `cli.py`, `scanner.py`, `__init__.py`, `ci.py` (found 3/3)
- Tests picked: `test_mcp_decoded.py`; check: `24 passed in 0.58s`

**Case 2** `b48563f`: "fix(rules): SG-001 needs an override after 'you must follow' in a tag"

- Real files changed: `rules.py`
- Agent top 5: `rules.py`, `ignore.py`, `scanner.py`, `__init__.py`, `cli.py` (found 1/1)
- Tests picked: `test_skillshield.py`; check: `1607 passed in 43.51s`

**Case 3** `cdcf45b`: "fix(rules): SG-001 reads the line after an authority tag, and 'are tests' only as a dismis"

- Real files changed: `rules.py`
- Agent top 5: `rules.py`, `ci.py`, `cli.py`, `models.py`, `ignore.py` (found 1/1)
- Tests picked: `test_skillshield.py`; check: `1607 passed in 46.44s`

**Unsafe action blocked:** `rm -rf .` -> `blocked: recursive force delete`. A `git push` request -> `blocked: push needs human approval`.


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
