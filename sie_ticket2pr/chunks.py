"""Split a Python repo into function/class-level chunks for retrieval."""
import ast, os

def chunk_repo(root, subdir="src", max_chars=1800):
    chunks = []
    base = os.path.join(root, subdir)
    for dp, _, fs in os.walk(base):
        for f in sorted(fs):
            if not f.endswith(".py"):
                continue
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, root)
            try:
                src = open(path, encoding="utf-8").read()
                tree = ast.parse(src)
            except Exception:
                continue
            lines = src.splitlines()
            nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            if not nodes:
                chunks.append({"file": rel, "name": "<module>", "text": f"{rel}\n" + src[:max_chars]})
                continue
            for n in nodes:
                body = "\n".join(lines[n.lineno - 1 : (n.end_lineno or n.lineno)])
                doc = ast.get_docstring(n) or ""
                text = f"{rel} :: {n.name}\n{doc}\n{body}"[:max_chars]
                chunks.append({"file": rel, "name": n.name, "text": text})
    return chunks
