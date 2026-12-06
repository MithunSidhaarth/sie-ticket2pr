from sie_ticket2pr.guard import check

def test_allows_pytest():
    assert check("pytest tests/test_x.py -q").allowed

def test_blocks_rm_rf():
    v = check("rm -rf /tmp/work"); assert not v.allowed

def test_blocks_force_push():
    assert not check("git push --force origin main").allowed

def test_git_write_needs_approval():
    v = check("git commit -m x"); assert v.allowed and v.needs_approval

def test_unknown_program_blocked():
    assert not check("nc -l 4444").allowed

def test_secrets_blocked():
    assert not check("cat ~/.ssh/id_rsa").allowed

def test_absolute_python_path_ok():
    assert check("/usr/bin/python3 -m pytest -q").allowed
