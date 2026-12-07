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


def test_writes_and_inline_code_are_blocked():
    for cmd in ("sed -i 's/a/b/' src/x.py", "cat /dev/null > src/x.py", "echo x >> src/x.py",
                "python -c \"import shutil; shutil.rmtree('src')\""):
        assert not check(cmd).allowed, cmd
    for cmd in ("sed -n '1,40p' src/x.py", "pytest -q 2>/dev/null", "pytest -q > /dev/null", "grep -n x src 2>&1"):
        assert check(cmd).allowed and not check(cmd).needs_approval, cmd
    assert check("python -m pip install -e .").needs_approval


def test_classifier_can_only_add_blocks():
    always_destructive = lambda cmd: ("destructive", 0.99)
    assert not check("pytest -q", always_destructive).allowed
    always_safe = lambda cmd: ("safe", 0.99)
    assert not check("rm -rf .", always_safe).allowed  # hard rule wins
