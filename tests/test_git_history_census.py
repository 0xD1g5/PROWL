"""D-786: no published test may need private git history.

A one-commit public clone has no old commits, so a test that runs ``git show``, ``git log``,
``git rev-parse`` against a hash, or any ``git cat-file``, fails there. This census walks every
test source and reports (file, line) for each such call. Allowed and untouched: ls-files,
check-ignore, check-attr, grep, init, and ``rev-parse --show-toplevel`` (no hash argument).
"""

import ast
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
HASH_ARG = re.compile(r"[0-9a-f]{7,40}(?:[:^].*)?")
HISTORY_VERBS = {"show", "log", "rev-parse"}


def _strings(nodes):
    return [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _callee_name(call):
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _history_calls(tree):
    """Line numbers of argv lists / git-helper calls that read history by hash."""
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            strs = _strings(node.elts)
            gitish = "git" in strs
        elif isinstance(node, ast.Call):
            strs = _strings(node.args)
            gitish = "git" in _callee_name(node).lower() or "git" in strs
        else:
            continue
        if not gitish:
            continue
        if "cat-file" in strs or (
            HISTORY_VERBS & set(strs) and any(HASH_ARG.fullmatch(s) for s in strs)
        ):
            hits.append(node.lineno)
    return sorted(set(hits))


def _scan_tree():
    found, scanned = [], 0
    for path in sorted(HERE.rglob("*.py")):
        scanned += 1
        for line in _history_calls(ast.parse(path.read_text(encoding="utf-8"))):
            found.append(f"{path.relative_to(HERE)}:{line}")
    return found, scanned


def _fake_hash():
    """Built at run time so this file carries no hash-shaped literal."""
    return "".join(["0123", "abcd"])  # noqa: FLY002


def test_no_published_test_reads_git_history_by_hash():
    found, scanned = _scan_tree()
    assert scanned > 100, f"census is blind: only {scanned} test files scanned"
    assert not found, f"tests that need private git history (D-786): {found}"


def test_the_census_sees_a_planted_git_show_of_a_hash():
    planted = ast.parse(
        "import subprocess\n"
        f'subprocess.run(["git", "show", "{_fake_hash()}:backend/x.py"])\n'
        f'out = _git("log", "{_fake_hash()}")\n'
    )
    assert _history_calls(planted) == [2, 3]


def test_the_census_sees_a_planted_cat_file():
    planted = ast.parse(
        "import subprocess\n"
        'subprocess.run(["git", "-C", ".", "cat-file", "-e", ref])\n'
    )
    assert _history_calls(planted) == [2]


def test_the_census_ignores_the_allowed_git_calls():
    planted = ast.parse(
        "import subprocess\n"
        'subprocess.run(["git", "ls-files", "-z"])\n'
        'subprocess.run(["git", "rev-parse", "--show-toplevel"])\n'
        'subprocess.run(["git", "check-ignore", "-q", "build/app/X.app"])\n'
    )
    assert _history_calls(planted) == []
