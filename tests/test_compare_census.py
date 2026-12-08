"""One classifier, structurally enforced (D-441, ROADMAP SC5 "one definition").

Phase 18 defines "new", "gone", "not re-surveyed" and "first observed" exactly once, in
``backend/compare.py::classify``. A second computation of any of them, anywhere, is
forbidden: the report layer says net change, the comparison says new and gone, and the
only thing that ties them is the arithmetic identity in ``test_compare_reconcile.py``.
Phase 20 callers (the CSV route and the report compare section) now go through
``backend/compare_run.py::classify_keys``, the one declared caller; a new path is added by
editing ``DECLARED_CALLERS`` below, consciously, never by calling the classifier silently.

The vocabulary arm was measured before it was written: of the six status
tokens, none occurs as a non-docstring string constant under ``backend/`` outside
``backend/compare.py`` and ``backend/schemas.py`` (Phase 20 adds
``backend/compare_copy.py``, D-504). That includes "new", "persisting" and
"changed", so all six are watched. Each arm starts with an anti-vacuity assertion and has
a planted positive control, so none can pass over an empty derivation.
"""

import ast
import re

import pytest

from backend import limits
from tests import codescan
from tests.test_backend_queries import _sql_bearing

# Phase 20 (D-506): the one read-and-classify helper; /compare/networks, /compare/map,
# /compare/export and the report compare section all reach classify through it
DECLARED_CALLERS = {("backend/compare_run.py", "classify_keys")}
SHARED_HELPER = "_compare_request"
# Ledger 20-08: the CSV route joins the handlers that must reach classify via the helper
HANDLERS = ("get_compare_networks", "get_compare_map", "get_compare_export")
VOCABULARY = frozenset(
    {"persisting", "changed", "gone", "not_re_surveyed", "new", "first_observed"}
)
VOCABULARY_HOMES = {
    "backend/compare.py",
    "backend/schemas.py",
    # Phase 20 D-504: display words for the report HTML twin of compare.ts; holds no SQL
    # and imports only constants from compare, proven by tests/test_compare_copy_golden.py
    "backend/compare_copy.py",
}


def _rel(path):
    return path.relative_to(codescan.REPO).as_posix()


def _imports_classify_from_compare(tree):
    """True when the module binds a bare ``classify`` imported from ``compare``."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[-1] == "compare"
            and any(a.name == "classify" and a.asname is None for a in node.names)
        ):
            return True
    return False


def _classify_callers(sources):
    """``{(relative file, scope)}`` calling the comparison classifier.

    ``pqc.classify`` is a different function and must not count, so the receiver is
    resolved: ``compare.classify`` / ``backend.compare.classify``, or a bare ``classify``
    in a module that imported that name from ``compare``.
    """
    found = set()
    for rel, path in sources:
        tree = ast.parse(path.read_text())
        bare = _imports_classify_from_compare(tree)
        for call in codescan.scoped_calls(path):
            if call.name in ("compare.classify", "backend.compare.classify") or (
                bare and call.name == "classify"
            ):
                found.add((rel, call.scope))
    return found


def _project_sources():
    return [(_rel(p), p) for p in codescan.source_files()]


def _docstring_nodes(tree):
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                skip.add(id(body[0].value))
    return skip


def _vocabulary_constants(tree):
    """Status tokens held as non-docstring string constants in ``tree``."""
    skip = _docstring_nodes(tree)
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value in VOCABULARY
        and id(node) not in skip
    }


def _vocabulary_homes(sources):
    return {rel for rel, text in sources if _vocabulary_constants(ast.parse(text))}


def test_census_anti_vacuity():
    files = codescan.source_files()
    assert files, "codescan.source_files() enumerated nothing: every census below would be empty"
    assert "backend/compare.py" in {_rel(p) for p in files}
    # the unrestricted tail census sees classify defined or called in several modules, so a
    # blind scan could not pass by finding nothing
    tails = {
        call.name.rsplit(".", 1)[-1]
        for p in files
        for call in codescan.scoped_calls(p)
    }
    assert "classify" in tails
    assert _classify_callers(_project_sources()), "no compare.classify caller was discovered"


def test_census_classify_callers():
    """The callers of compare.classify equal the declared set (D-441).

    Undeclared and vanished are reported separately: an undeclared caller is a second
    path to the classifier; a vanished one means the table describes code that moved.
    """
    found = _classify_callers(_project_sources())
    undeclared = found - DECLARED_CALLERS
    vanished = DECLARED_CALLERS - found
    assert not undeclared, (
        f"UNDECLARED compare.classify caller(s): {sorted(undeclared)}. A second new/gone"
        " computation path is forbidden (D-441); route through _compare_request or"
        " declare the new caller here on purpose"
    )
    assert not vanished, (
        f"DECLARED compare.classify caller(s) absent: {sorted(vanished)}. Update the"
        " table consciously"
    )
    assert found == DECLARED_CALLERS


def test_census_classifier_control_plants_a_second_caller(tmp_path):
    """The same scanner flags a planted second caller and ignores pqc.classify."""
    planted = tmp_path / "planted.py"
    planted.write_text(
        "from backend import compare, pqc\n"
        "def second(x):\n    return compare.classify(x)\n"
        "def other(x):\n    return pqc.classify(x)\n"
    )
    found = _classify_callers([("backend/planted.py", planted)])
    assert found == {("backend/planted.py", "second")}
    bare = tmp_path / "bare.py"
    bare.write_text("from backend.compare import classify\ndef go():\n    return classify(1)\n")
    assert _classify_callers([("backend/bare.py", bare)]) == {("backend/bare.py", "go")}


def test_census_handlers_share_helper():
    """Both compare routes reach the classifier only through _compare_request."""
    app = codescan.REPO / "backend" / "app.py"
    calls = codescan.scoped_calls(app)
    assert calls, "no calls read from backend/app.py"
    for handler in HANDLERS:
        in_handler = [c for c in calls if c.scope == handler]
        assert in_handler, f"{handler} has no calls: renamed or removed"
        assert any(c.name.rsplit(".", 1)[-1] == SHARED_HELPER for c in in_handler), (
            f"{handler} does not call {SHARED_HELPER}"
        )
        assert not any(c.name in ("compare.classify", "classify") for c in in_handler), (
            f"{handler} calls the classifier directly"
        )


def calls_in(source, func_name):
    """Dotted call names made inside the function ``func_name`` of ``source`` (text).

    Reusable census helper: the report arm test (plan 20-14) uses it to prove a caller
    reaches ``classify_keys`` and never ``compare.classify``.
    """
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            for call in ast.walk(node):
                if isinstance(call, ast.Call):
                    parts = []
                    f = call.func
                    while isinstance(f, ast.Attribute):
                        parts.append(f.attr)
                        f = f.value
                    if isinstance(f, ast.Name):
                        parts.append(f.id)
                        names.add(".".join(reversed(parts)))
    return names


def test_census_request_helper_uses_classify_keys():
    """_compare_request reaches the classifier only through compare_run.classify_keys."""
    source = (codescan.REPO / "backend" / "app.py").read_text()
    calls = calls_in(source, SHARED_HELPER)
    assert calls, f"{SHARED_HELPER} has no calls: renamed or removed"
    assert any(c.rsplit(".", 1)[-1] == "classify_keys" for c in calls)
    assert not {"compare.classify", "backend.compare.classify", "classify"} & calls


def test_census_request_helper_control_flags_direct_classify():
    planted = "def _compare_request(x):\n    return compare.classify(x)\n"
    calls = calls_in(planted, "_compare_request")
    assert "compare.classify" in calls
    assert not any(c.rsplit(".", 1)[-1] == "classify_keys" for c in calls)


def test_census_vocabulary_confined_to_declared_homes():
    """The status tokens are string constants only in the declared VOCABULARY_HOMES.

    Measured first (see the module docstring): "new", "persisting" and "changed" are
    included because each currently occurs nowhere else under backend/.
    """
    backend = [(r, p.read_text()) for r, p in _project_sources() if r.startswith("backend/")]
    assert backend
    homes = _vocabulary_homes(backend)
    assert homes, "the vocabulary scan found no home at all: it is blind"
    assert homes == VOCABULARY_HOMES, (
        f"status tokens appear as string constants in {sorted(homes)}; expected"
        f" {sorted(VOCABULARY_HOMES)}. A second new/gone definition is forbidden (D-441)"
    )
    per_module = {r: _vocabulary_constants(ast.parse(t)) for r, t in backend}
    assert per_module["backend/compare.py"] == VOCABULARY


def test_census_vocabulary_control_flags_a_planted_constant():
    leak = "STATE = 'gone'\n"
    assert _vocabulary_constants(ast.parse(leak)) == {"gone"}
    docstring_only = '"""gone"""\ndef f():\n    """new"""\n'
    assert _vocabulary_constants(ast.parse(docstring_only)) == set()
    assert _vocabulary_homes([("backend/planted.py", leak)]) == {"backend/planted.py"}


def test_census_compare_module_is_sql_free():
    """compare.py classifies rows it is handed; it never reads the database."""
    tree = ast.parse((codescan.REPO / "backend" / "compare.py").read_text())
    assert not _sql_bearing(tree)


def test_census_compare_run_module_is_sql_free():
    """compare_run.py holds no SQL text and no execute call; reads go through queries (T-20-07)."""
    tree = ast.parse((codescan.REPO / "backend" / "compare_run.py").read_text())
    assert not _sql_bearing(tree)


_SELECT_BAR = codescan.REPO / "frontend/src/components/SessionSelectBar.tsx"


def _ts_compare_limits(text):
    lo = re.search(r"const MIN_COMPARE\s*=\s*(\d+);", text)
    hi = re.search(r"const MAX_COMPARE\s*=\s*(\d+);", text)
    assert lo is not None, "MIN_COMPARE not found in SessionSelectBar.tsx"
    assert hi is not None, "MAX_COMPARE not found in SessionSelectBar.tsx"
    return int(lo.group(1)), int(hi.group(1))


def test_select_bar_compare_limits_match_backend():
    assert _ts_compare_limits(_SELECT_BAR.read_text()) == (
        limits.MIN_COMPARE_SESSIONS,
        limits.MAX_COMPARE_SESSIONS,
    )


def test_select_bar_compare_limits_planted_drift_is_reported():
    text = _SELECT_BAR.read_text()
    drifted = text.replace("MAX_COMPARE = 8;", "MAX_COMPARE = 9;", 1)
    assert drifted != text
    assert _ts_compare_limits(drifted) != (
        limits.MIN_COMPARE_SESSIONS,
        limits.MAX_COMPARE_SESSIONS,
    )


def test_census_sql_free_control_sees_planted_sql():
    planted = ast.parse("def f(con):\n    return con.execute('SELECT 1')\n")
    assert _sql_bearing(planted)


@pytest.mark.parametrize("token", sorted(VOCABULARY))
def test_census_every_token_is_defined_in_compare(token):
    assert token in _vocabulary_constants(
        ast.parse((codescan.REPO / "backend" / "compare.py").read_text())
    )


def _report_render_source():
    return (codescan.REPO / "backend" / "report_render.py").read_text()


def test_census_report_arm_reaches_classifier():
    """The report arm reads and classifies only through classify_keys (D-502, D-506)."""
    calls = calls_in(_report_render_source(), "_cross_session_side")
    assert calls, "_cross_session_side has no calls: renamed or removed"
    tails = {c.rsplit(".", 1)[-1] for c in calls}
    assert "classify_keys" in tails and "security_changes" in tails
    assert not {"compare.classify", "backend.compare.classify", "classify"} & calls


def test_census_report_arm_control():
    planted = (
        "def _cross_session_side(db):\n"
        "    queries.compare_presence(db, [])\n"
        "    return compare.classify(db)\n"
    )
    calls = calls_in(planted, "_cross_session_side")
    assert "compare.classify" in calls and "queries.compare_presence" in calls
    assert "classify_keys" not in {c.rsplit(".", 1)[-1] for c in calls}


def test_census_report_render_reads_no_presence():
    """One read path: report_render.py never reads presence, fixes or meta files itself."""
    tree = ast.parse(_report_render_source())
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            called.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    # WR-03: compare_presence_and_pmf is the presence read production uses (compare_run),
    # and compare_session_pmf_states is the other half of it; neither may be called here.
    forbidden = {
        "compare_presence",
        "compare_presence_and_pmf",
        "compare_session_pmf_states",
        "compare_fixes",
        "compare_meta_files",
    }
    assert not forbidden & called


def test_census_report_render_planted_shared_read_is_caught():
    planted = "def f(db):\n    return queries.compare_presence_and_pmf(db, [])\n"
    called = {
        n.func.attr
        for n in ast.walk(ast.parse(planted))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
    }
    assert "compare_presence_and_pmf" in called
