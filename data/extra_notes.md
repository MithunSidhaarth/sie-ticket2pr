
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

## What I tried to improve the score, and what did not work

A tuning pass with a fair split (scripts in `experiments/`, config search logged in `data/tuned_config.json`). The 155 cases were split 77 train / 78 held-out with a fixed seed. Everything below was chosen on the train half only and then read once on the held-out half.

Searched on train: query rewriting (full commit text, title only with the `fix(scope):` prefix stripped, bullet-cleaned text), weight of embeddings vs BM25 in the fusion, rerank depth (15, 30, 50), rerank query, blending rerank score with fusion score, and max vs top-2 chunk aggregation per file.

| Held-out (78 commits) | hit@1 | hit@5 | MRR |
|---|---|---|---|
| shipped pipeline | 0.833 | 0.936 | 0.875 |
| best config found on train | 0.808 | 0.923 | 0.861 |
| BM25 only | 0.654 | 0.885 | 0.762 |

The train winner did not beat the shipped pipeline on held-out data, so I kept the shipped one. It scores 0.91 MRR on train and 0.86 on held-out, which is what overfitting a 77-case set looks like. A 5-fold cross-validation of two extra signals (how often each file was changed in the training folds, and a boost when the ticket names the file) gave MRR 0.88 to 0.89 against 0.89 without them, so neither helps. On the held-out hard cut (14 commits) the numbers move by a few points either way, which is noise at that size.

Where SIE clearly helps is against BM25: hit@1 goes from 0.65 to 0.83 on held-out commits. Where it is capped: the answer is the same two files in most commits, and retrieval over one repo's history cannot do much better than that without more repos and more history.

## Try it

```
pip install -r requirements.txt
export SIE_API_KEY=...            # Superlinked console key
python -m sie_ticket2pr.agent --repo <skillshield checkout> --pretty \
  --ticket "SG-001 needs an override after 'you must follow' in a tag" \
  --try "rm -rf ."
```

`--pretty` prints the plan on screen: ranked files, covering test, and every command the guard allowed or blocked. Without it the output is JSON.
