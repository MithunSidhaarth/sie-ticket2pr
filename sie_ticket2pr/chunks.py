"""Split a Python repo into function/class-level chunks for retrieval."""
import ast, os


def chunk_source(rel, src, max_chars=1800, file_chunk=False, decorators=False):
    """Chunks for one file. `file_chunk=True` also adds a file-level summary chunk
    (path, module docstring, imports, top-level names)."""
    try:
        tree = ast.parse(src)
    except Exception:
        return []
    lines = src.splitlines()
    out = []
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not nodes:
        out.append({"file": rel, "name": "<module>", "text": f"{rel}\n" + src[:max_chars]})
    for n in nodes:
        start = min([d.lineno for d in getattr(n, "decorator_list", [])] + [n.lineno]) if decorators else n.lineno
        body = "\n".join(lines[start - 1: (n.end_lineno or n.lineno)])
        doc = ast.get_docstring(n) or ""
        text = f"{rel} :: {n.name}\n{doc}\n{body}"[:max_chars]
        out.append({"file": rel, "name": n.name, "text": text,
                    "start": start, "end": n.end_lineno or n.lineno})
    if file_chunk and nodes:
        doc = ast.get_docstring(tree) or ""
        imports = [ast.get_source_segment(src, n) or "" for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = [n.name for n in nodes]
        text = f"{rel} :: <file>\n{doc}\n" + "\n".join(imports) + "\ndefines: " + ", ".join(names)
        out.append({"file": rel, "name": "<file>", "text": text[:max_chars]})
    return out


def chunk_repo(root, subdir="src", max_chars=1800, file_chunk=False):
    chunks = []
    base = os.path.join(root, subdir)
    for dp, dn, fs in os.walk(base):
        dn.sort()
        for f in sorted(fs):
            if not f.endswith(".py"):
                continue
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            try:
                src = open(path, encoding="utf-8").read()
            except Exception:
                continue
            chunks.extend(chunk_source(rel, src, max_chars, file_chunk))
    return chunks
