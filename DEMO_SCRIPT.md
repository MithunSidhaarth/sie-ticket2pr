# Demo video script (about 90 seconds, screen recording, his voice)

1. (0:00) Terminal, repo open. "Hi, I'm Mithun, team Byte Me. This is sie-ticket2pr. A maintainer gets a ticket and has to find which files and tests are involved. This agent does that with Superlinked SIE."
2. (0:10) Show README top four lines (Workflow, Input, Action, Proof). One sentence each.
3. (0:25) Run: python -m sie_ticket2pr.bench --repo /tmp/skillshield . "This is real history: 155 commits from a 24,000 line repo. The commit message is the ticket, the files it changed are the answer."
4. (0:40) Show the table. Point at BM25-only row vs the SIE rows. Say the exact numbers on screen.
5. (0:55) Run the agent on a ticket (case 1). Show files found, tests picked, tests passing.
6. (1:10) Case 2 and 3 quickly, same command, different tickets.
7. (1:20) Safety: run the agent with --try "rm -rf ." . Show "blocked: recursive force delete". "Git pushes need a human yes. Everything is logged."
8. (1:30) "Repo is public, MIT, and Superlinked can reuse it. Thanks."
