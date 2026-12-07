import os, subprocess, tempfile
import numpy as np
import pytest

from sie_ticket2pr import sie_backend as sb
from sie_ticket2pr.evaluate import identifiers, name_in_message, make_splits, per_case, boot_ci
from sie_ticket2pr.history import build
from sie_ticket2pr.snapshot import chunks_at, changed_lines


def _git(repo, *a):
    subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.fixture
def repo(tmp_path):
    r = str(tmp_path)
    _git(r, "init", "-q")
    os.makedirs(f"{r}/src/pkg")
    open(f"{r}/src/pkg/a.py", "w").write("def old():\n    return 1\n")
    _git(r, "add", "."); _git(r, "commit", "-qm", "first commit with enough words to count as a case")
    open(f"{r}/src/pkg/b.py", "w").write("def later_added():\n    return 2\n")
    open(f"{r}/src/pkg/a.py", "w").write("def old():\n    return 3\n")
    _git(r, "add", "."); _git(r, "commit", "-qm", "fix: add later_added and change old in a single commit")
    return r


def test_index_at_parent_cannot_see_future_code(repo):
    cases = build(repo, prefix="src/", name="t")
    assert len(cases) == 1  # the root commit has no parent and is skipped
    c = cases[0]
    names = {ch["name"] for ch in chunks_at(repo, c["parent"], "src")}
    assert names == {"old"}  # later_added() is invisible to the query
    head = {ch["name"] for ch in chunks_at(repo, c["sha"], "src")}
    assert "later_added" in head


def test_changed_lines_map_to_parent_version(repo):
    c = build(repo, prefix="src/")[0]
    assert changed_lines(repo, c["parent"], c["sha"], "src/pkg/a.py") == {2}


def test_splits_are_time_ordered_and_disjoint():
    cases = [{"repo": "r", "sha": f"{i:02d}", "time": i} for i in range(40)]
    sp = make_splits(cases)["repos"]["r"]
    assert not set(sp["dev"]) & set(sp["test"])
    assert max(sp["dev"]) < min(sp["test"])  # test is strictly newer
    for f in sp["folds"]:
        assert max(f["train"]) < min(f["test"])


def test_identifiers_and_name_flag():
    ids = identifiers("fix SG-021 in `scan_file`; Command.main() and camelCase plus parse_args()")
    for t in ("SG-021", "scan_file", "Command.main", "main", "camelCase", "parse_args"):
        assert t in ids
    assert name_in_message({"query": "fix(rules): x", "files": ["src/p/rules.py"]})
    assert not name_in_message({"query": "fix: x", "files": ["src/p/rules.py"]})
    assert name_in_message({"query": "fix(api): x", "files": ["src/p/_api.py"]})


def test_metrics_and_ci():
    r = per_case(["a", "b", "c"], ["b"])
    assert r["hit@1"] == 0 and r["hit@3"] == 1 and r["MRR"] == 0.5
    lo, hi = boot_ci([0, 1] * 50)
    assert lo < 0.5 < hi


def test_cache_roundtrip_and_offline_miss(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "CACHE_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setattr(sb, "_db", None)

    class Fake:
        calls = 0

        def post(self, path, body):
            Fake.calls += 1
            if "/encode/" in path:
                return {"items": [{"dense": [1.0, float(len(it["text"]))]} for it in body["items"]]}
            return {"scores": [{"item_id": it["id"], "score": 0.5} for it in body["items"]]}

    v1 = sb.embed(Fake(), ["x", "yy"])
    v2 = sb.embed(sb.Offline(), ["yy", "x"])  # served from disk, no client needed
    assert Fake.calls == 1 and np.allclose(v1[::-1], v2)
    assert sb.rerank(Fake(), "q", ["a", "b"]) == [0.5, 0.5]
    assert sb.rerank(sb.Offline(), "q", ["b"]) == [0.5]
    with pytest.raises(sb.CacheMiss):
        sb.embed(sb.Offline(), ["never seen"])
    monkeypatch.setattr(sb, "_db", None)
