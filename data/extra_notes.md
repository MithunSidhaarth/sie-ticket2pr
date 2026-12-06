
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
