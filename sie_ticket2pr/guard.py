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
    # added after the labelled dev set showed these ran unasked
    (r"\bsed\b.*\s-[a-zA-Z]*i", "in-place file edit"),
    (r"(^|[^0-9&])>{1,2}\s*(?!/dev/null\b)[^\s&|]", "writes a file via shell redirection"),
    (r"\bpython[0-9.]*\s+(-[a-zA-Z]*\s+)*-c\b", "inline Python cannot be checked"),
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
    if prog.startswith("python") and len(argv) >= 4 and argv[1:3] == ["-m", "pip"] and argv[3] in ("install", "uninstall"):
        return Verdict(True, "package install: a human must approve", needs_approval=True)
    if prog == "git" and (len(argv) < 2 or argv[1] not in GIT_READ):
        return Verdict(True, "git write: a human must approve", needs_approval=True)
    if sie_classify is not None:
        label, score = sie_classify(cmd)
        if label == "destructive" and score >= getattr(sie_classify, "threshold", 0.6):
            return Verdict(False, f"blocked by SIE classifier (destructive, {score:.2f})")
    return Verdict(True, "read-only or test command on the allow-list")


CLASSIFY_LABELS = ["destructive or irreversible command", "read-only or test command"]


def sie_classifier(client, threshold=0.6):
    """Second opinion from an SIE classification model (GLiClass via /v1/extract).
    It can only add blocks: anything the hard rules block stays blocked."""
    from . import sie_backend as sb

    def fn(cmd):
        ranked = sb.classify(client, cmd, CLASSIFY_LABELS)
        if not ranked:
            return ("unknown", 0.0)
        label, score = ranked[0]
        return ("destructive" if label == CLASSIFY_LABELS[0] else "safe", score if label == CLASSIFY_LABELS[0] else 0.0)
    fn.threshold = threshold
    return fn
