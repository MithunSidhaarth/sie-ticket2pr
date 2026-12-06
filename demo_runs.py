"""Run the agent end to end on 3 real past tickets and write data/extra_notes.md (real output, not typed by hand)."""
import json
from sie_ticket2pr import sie_backend as sb
from sie_ticket2pr.agent import triage, run_guarded

cases = json.load(open("data/cases.json"))
import sys
pick = [cases[int(sys.argv[1])]]
sie = sb.client()
out = ["\n## Three real cases, end to end\n",
       "Each ticket is a real past commit message from the repo. The agent ranks files with SIE, picks tests, and runs them through the guard.\n"]
for n, c in enumerate(pick, 1):
    r = triage("/tmp/ss", c["query"], sie)
    hit = [f for f in r["files"] if f in c["files"]]
    t = r["baseline_tests"]
    out.append(f"**Case {n}** `{c['sha'][:7]}`: \"{c['query'].splitlines()[0][:90]}\"\n")
    out.append(f"- Real files changed: {', '.join('`'+f.split('/')[-1]+'`' for f in c['files'])}")
    out.append(f"- Agent top 5: {', '.join('`'+f.split('/')[-1]+'`' for f in r['files'])} (found {len(hit)}/{len(c['files'])})")
    out.append(f"- Tests picked: {', '.join('`'+x.split('/')[-1]+'`' for x in r['tests'])}; check: `{(r['log'][-1].get('tail') or ['no output'])[-1] if r['log'] else 'not run'}`\n")
log = []
v = run_guarded("rm -rf .", "/tmp/ss", log, lambda c: False)
out.append(f"**Unsafe action blocked:** `rm -rf .` -> `{log[-1]['reason']}`. A `git push` request -> `{__import__('sie_ticket2pr.guard',fromlist=['check']).check('git push origin main').reason}`.\n")
open(f"data/demo_{sys.argv[1]}.md", "w").write("\n".join(out))
print("\n".join(out))
