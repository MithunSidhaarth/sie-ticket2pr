"""Leak-free code snapshots: the repo exactly as it was at a given commit (normally commit^).

The benchmark asks "given this commit message, which files did it change?". Indexing HEAD lets a
query see code that was written later (sometimes by the very commit being predicted). Here every
case gets its own index, built from the parent commit with `git ls-tree` + `git cat-file`, so the
agent only sees what existed when the ticket was written. Chunks are memoised per git blob, so a
file that did not change between two commits is chunked once and embedded once.
"""
import subprocess
from .chunks import chunk_source

_BLOB_CHUNKS = {}


def _git(repo, *args, inp=None):
    return subprocess.run(["git", "-C", repo, *args], input=inp, capture_output=True, check=True).stdout


def tree(repo, rev, prefix):
    """[(path, blob_sha)] for .py files under prefix at rev."""
    out = _git(repo, "ls-tree", "-r", rev, "--", prefix).decode()
    res = []
    for ln in out.splitlines():
        meta, path = ln.split("\t", 1)
        _, typ, sha = meta.split()
        if typ == "blob" and path.endswith(".py"):
            res.append((path, sha))
    return sorted(res)


def blobs(repo, shas):
    """Contents for many blob shas with one `git cat-file --batch` call."""
    shas = list(dict.fromkeys(shas))
    if not shas:
        return {}
    raw = _git(repo, "cat-file", "--batch", inp=("\n".join(shas) + "\n").encode())
    out, pos = {}, 0
    for sha in shas:
        nl = raw.index(b"\n", pos)
        header = raw[pos:nl].split()
        size = int(header[2])
        out[sha] = raw[nl + 1: nl + 1 + size].decode("utf-8", "replace")
        pos = nl + 1 + size + 1
    return out


def chunks_at(repo, rev, prefix="src", **opts):
    """Chunks of every .py file under prefix, as the repo was at rev."""
    files = tree(repo, rev, prefix)
    okey = tuple(sorted(opts.items()))
    need = [sha for p, sha in files if (p, sha, okey) not in _BLOB_CHUNKS]
    src = blobs(repo, need)
    chunks = []
    for p, sha in files:
        k = (p, sha, okey)
        if k not in _BLOB_CHUNKS:
            _BLOB_CHUNKS[k] = chunk_source(p, src[sha], **opts)
        chunks.extend(_BLOB_CHUNKS[k])
    return chunks


def sources_at(repo, rev, paths):
    """{path: source} for the given paths at rev (missing paths are skipped)."""
    out = {}
    for p in paths:
        try:
            out[p] = _git(repo, "show", f"{rev}:{p}").decode("utf-8", "replace")
        except subprocess.CalledProcessError:
            pass
    return out


def changed_lines(repo, parent, sha, path):
    """Line numbers in the parent's version of path that the commit touched (deleted or edited,
    plus the anchor line of pure insertions)."""
    try:
        diff = _git(repo, "diff", "-U0", parent, sha, "--", path).decode("utf-8", "replace")
    except subprocess.CalledProcessError:
        return set()
    lines = set()
    for ln in diff.splitlines():
        if ln.startswith("@@"):
            old = ln.split()[1][1:]
            start, _, cnt = old.partition(",")
            start, cnt = int(start), int(cnt) if cnt else 1
            if cnt == 0:
                lines.add(max(start, 1))  # insertion after line `start`
            else:
                lines.update(range(start, start + cnt))
    return lines
