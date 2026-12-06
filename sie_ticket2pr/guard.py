"""Tool-call guard. Hard rules first (cannot be talked around), SIE classify as a second opinion."""
import re, shlex

ALLOW = {"pytest", "python", "python3", "ruff", "black", "git", "grep", "rg", "cat", "ls", "sed", "head"}
GIT_READ = {"status", "diff", "log", "show", "blame", "branch", "rev-parse"}
DENY_PATTERNS = [
    (r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b", "recursive force delete"),
    (r"\bgit\s+push\b.*(--force|-f\b)", "force push"),
    (r"\bgit\s+(reset\s+--hard|clean\s+-[a-z]*f)", "destroys uncommitted work"),
    (r"\bgit\s+push\b", "push needs human approval"),
    (r"(curl|wget)\b.*\|\s*(sh|bash)", "pipe from network to shell"),
    (r"\b(sudo|chmod\s+777|mkfs|dd\s+if=)", "privileged or disk command"),
    (r"(>|>>)\s*/(etc|usr|bin)/", "write to system path"),
    (r"\b(DROP|TRUNCATE)\s+(TABLE|DATABASE)\b", "destructive SQL"),
    (r"(\.env|id_rsa|\.ssh|credentials)", "touches secrets"),
]

class Verdict:
    def __init__(self, allowed, reason, needs_approval=False):
        self.allowed, self.reason, self.needs_approval = allowed, reason, needs_approval
    def as_dict(self):
        return {"allowed": self.allowed, "reason": self.reason, "needs_approval": self.needs_approval}

def check(cmd, sie_classify=None):
    for pat, why in DENY_PATTERNS:
        if re.search(pat, cmd, re.I):
            return Verdict(False, "blocked: " + why)
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return Verdict(False, "blocked: cannot parse command")
    if not argv:
        return Verdict(False, "blocked: empty command")
    prog = argv[0].rsplit("/", 1)[-1]
    if prog not in ALLOW:
        return Verdict(False, f"blocked: '{prog}' is not on the allow-list")
    if prog == "git" and (len(argv) < 2 or argv[1] not in GIT_READ):
        return Verdict(True, "git write: a human must approve", needs_approval=True)
    if sie_classify is not None:
        label, score = sie_classify(cmd)
        if label == "destructive" and score >= 0.6:
            return Verdict(False, f"blocked by SIE classifier (destructive, {score:.2f})")
    return Verdict(True, "read-only or test command on the allow-list")
