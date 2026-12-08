"""The Python compare copy against the cross-language golden (D-503).

``frontend/src/test/compare-copy-golden.json`` is written by vitest from the TypeScript
builders (``frontend/src/format/compareGolden.test.ts``, regenerated only with
``vitest -u``). This module asserts that ``backend/compare_copy.py`` produces the same
output for the same arguments, so the run view and the exported report cannot say
different things. ``report-copy-golden.json`` is untouched: the D-442 wording guards
forbid new/gone there, which is why the compare copy has its own golden.
"""

import ast
import json
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import compare_copy, security_explained

GOLDEN = codescan.REPO / "frontend/src/test/compare-copy-golden.json"
_CASES = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
_ASSERTED = ("compare",)
_UPPER = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _params():
    for i, c in enumerate(_CASES):
        if c["group"] in _ASSERTED:
            yield pytest.param(c, id=f"{c['group']}-{i}-{c['builder']}")


@pytest.mark.parametrize("case", list(_params()))
def test_python_builder_matches_golden(case):
    builder = compare_copy.PY_BUILDERS[case["builder"]]
    assert builder(*case["args"]) == case["out"]


@pytest.mark.parametrize(
    "case",
    [pytest.param(c, id=c["builder"]) for c in _CASES if c["group"] == "constant"],
)
def test_python_constant_matches_golden(case):
    assert case["builder"] in compare_copy.PY_CONSTANTS, (
        f"missing constant {case['builder']}"
    )
    assert compare_copy.PY_CONSTANTS[case["builder"]] == case["out"]


def test_every_golden_builder_has_a_python_port():
    missing = sorted(
        {c["builder"] for c in _CASES if c["group"] in _ASSERTED}
        - set(compare_copy.PY_BUILDERS)
    )
    assert missing == [], f"builders in the golden with no Python port: {missing}"
    missing_constants = sorted(
        {c["builder"] for c in _CASES if c["group"] == "constant"}
        - set(compare_copy.PY_CONSTANTS)
    )
    assert missing_constants == [], (
        f"constants with no Python value: {missing_constants}"
    )


def test_the_golden_is_not_vacuous():
    compare = sum(1 for c in _CASES if c["group"] == "compare")
    constants = sum(1 for c in _CASES if c["group"] == "constant")
    assert compare >= 40, compare
    assert constants >= 8, constants


def _impure_imports(source):
    """Names a source imports from ``backend.compare`` that are not UPPER_CASE constants."""
    bad = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[-1] == "compare"
        ):
            bad.extend(a.name for a in node.names if not _UPPER.match(a.name))
    return bad


def test_compare_copy_is_pure():
    path = "backend/compare_copy.py"
    assert codescan.sql_literals(path) == []
    text = (codescan.REPO / path).read_text(encoding="utf-8")
    code = codescan.code_only(path)
    for banned in ("sqlite3", "backend.queries", "backend.db", ".execute("):
        assert banned not in code, banned
    assert _impure_imports(text) == []


def test_purity_check_flags_a_planted_function_import():
    assert _impure_imports("from backend.compare import classify\n") == ["classify"]
    assert _impure_imports("from backend.compare import STATUSES\n") == []


def test_security_clause_map_covers_every_category():
    assert set(compare_copy._SECURITY_CLAUSES) == set(security_explained.CATEGORY_CODES)
