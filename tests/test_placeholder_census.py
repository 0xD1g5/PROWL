"""Census: every AP-reading statement excludes the placeholder BSSIDs (D-337, D-338).

The null-BSSID pseudo-AP and the broadcast address are not networks. The read layer
drops them with one predicate written out LITERALLY in each statement:

    a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')

This census walks the three modules that read ``ap`` / ``ap_session`` and fails when a
non-docstring SQL literal reads either table without that text. It reuses
``_docstring_nodes`` and ``_SQL_READ_RE`` from ``test_backend_queries`` (imported, never
forked).

**Documented non-subjects** (never read ``ap`` / ``ap_session``; deliberately NOT in the
exemption table, whose stale check would fail on them): ``err_for_estimate``,
``_uptime_for``, ``_geo_classifier``, ``_beacon_ie_for`` / ``_beacon_ie_row``, and
prowl_beacons' TSF / beacon_ie reads.
"""

import ast
import re

import codescan
import pytest
from test_backend_queries import _SCOPE_NODES, _SQL_READ_RE, _docstring_nodes

from backend import queries

PLACEHOLDER_EXCLUDE = "a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
PLACEHOLDER_COUNT = "a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"

_AP_TABLE_RE = re.compile(r"\b(?:FROM|JOIN)\s+(?:ap_session|ap)\b", re.IGNORECASE)

PLACEHOLDER_CENSUS_SUBJECTS = (
    "backend/queries.py",
    "backend/query.py",
    "prowl_beacons.py",
)

#: Measured AP-read floors (ledger style). ADDED by plan 13-01, measured 12 / 3 / 1.
PLACEHOLDER_AP_READ_FLOORS: dict[str, int] = {
    "backend/queries.py": 19,  # plan 18-01: re-measured (was 18)
    "backend/query.py": 4,  # plan 17-09: re-measured (was 3)
    "prowl_beacons.py": 1,
}

#: (path, function) -> why no predicate belongs there.
PLACEHOLDER_EXEMPT: dict[tuple[str, str], str] = {
    ("backend/queries.py", "db_fingerprint"): (
        "change detector over per-session est_method counts; it counts nothing served"
    ),
    ("backend/queries.py", "_beacon_absence_provable"): (
        "per-BSSID lookup of an AP a filtered statement already chose"
    ),
}

#: (path, function) -> why a COUNT-form (`a.bssid IN (...)`) literal lives there.
#: Plans 13-08 and 13-09 add `session_counts`, `map_features` and the
#: placeholder-detail helper as they add COUNT-form statements (D-339, D-341).
PLACEHOLDER_COUNTERS: dict[tuple[str, str], str] = {
    ("backend/queries.py", "session_counts"): (
        "counts what is omitted (D-339): placeholder_aps, placeholder_bssids"
    ),
    ("backend/queries.py", "_placeholder_detail"): (
        "locates the sessions holding a placeholder row (D-341, D-342)"
    ),
    # WR-02 (13-REVIEW): an allow-list, not an exemption, so the census still checks
    # the served map-point SELECT and the unpositioned_aps count in this function.
    ("backend/queries.py", "map_features"): (
        "placeholder_aps partition term (D-339, D-56)"
    ),
}


def _ap_reads_of_tree(tree):
    """``(lineno, enclosing function, text)`` of each non-docstring AP-reading literal."""
    docstrings = _docstring_nodes(tree)
    found = []

    def visit(node, scope):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and _SQL_READ_RE.search(node.value)
            and _AP_TABLE_RE.search(node.value)
        ):
            found.append((node.lineno, scope, node.value))
        if isinstance(node, _SCOPE_NODES):
            for decorator in node.decorator_list:
                visit(decorator, scope)
            for statement in node.body:
                visit(statement, node.name)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, codescan.MODULE_SCOPE)
    return found


def _ap_reads(subject):
    return _ap_reads_of_tree(ast.parse((codescan.REPO / subject).read_text()))


def _is_count_form(text):
    return PLACEHOLDER_COUNT in text and PLACEHOLDER_EXCLUDE not in text


def _placeholder_violations(path, tree):
    bad = []
    for lineno, fn, text in _ap_reads_of_tree(tree):
        if (path, fn) in PLACEHOLDER_EXEMPT:
            continue
        if PLACEHOLDER_EXCLUDE in text:
            continue
        if (path, fn) in PLACEHOLDER_COUNTERS and _is_count_form(text):
            continue
        bad.append((path, fn, lineno))
    return bad


def test_placeholder_census_tables_are_not_vacuous():
    assert PLACEHOLDER_CENSUS_SUBJECTS
    for subject in PLACEHOLDER_CENSUS_SUBJECTS:
        assert (codescan.REPO / subject).is_file(), subject
    assert set(PLACEHOLDER_AP_READ_FLOORS) == set(PLACEHOLDER_CENSUS_SUBJECTS)


@pytest.mark.parametrize("subject", PLACEHOLDER_CENSUS_SUBJECTS)
def test_placeholder_census_sees_its_ap_reads(subject):
    assert len(_ap_reads(subject)) >= PLACEHOLDER_AP_READ_FLOORS[subject]


@pytest.mark.parametrize("subject", PLACEHOLDER_CENSUS_SUBJECTS)
def test_every_ap_read_carries_the_placeholder_predicate(subject):
    tree = ast.parse((codescan.REPO / subject).read_text())
    assert _placeholder_violations(subject, tree) == []


_PLANTED = '''
def bare(con):
    con.execute("SELECT count(*) FROM ap_session WHERE session_id = ?")

def filtered(con):
    con.execute("SELECT count(*) FROM ap_session a WHERE a.session_id = ? AND "
                "a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')")

def counter(con):
    con.execute("SELECT count(*) FROM ap_session a WHERE "
                "a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')")

def doc():
    """SELECT * FROM ap"""

def other(con):
    con.execute("SELECT 1 FROM ap_session_extra")
    con.execute("SELECT 1 FROM sighting")

def exempted(con):
    con.execute("SELECT 1 FROM ap")
'''


def test_the_placeholder_census_would_see_a_missing_predicate(monkeypatch):
    tree = ast.parse(_PLANTED)
    path = "planted.py"
    monkeypatch.setitem(PLACEHOLDER_EXEMPT, (path, "exempted"), "planted exemption")
    got = {fn for (_p, fn, _l) in _placeholder_violations(path, tree)}
    assert "bare" in got  # (a)
    assert "filtered" not in got  # (b)
    assert "counter" in got  # (c) count form in a non-allowlisted function
    assert "doc" not in got  # (d) docstring text is never read
    assert "other" not in got  # (e) ap_session_extra / sighting are not AP tables
    assert "exempted" not in got  # (f)
    monkeypatch.setitem(PLACEHOLDER_COUNTERS, (path, "counter"), "planted counter")
    got = {fn for (_p, fn, _l) in _placeholder_violations(path, tree)}
    assert "counter" not in got


def test_placeholder_text_is_tied_to_the_constant():
    for text in (PLACEHOLDER_EXCLUDE, PLACEHOLDER_COUNT):
        assert tuple(re.findall(r"'([^']+)'", text)) == queries.PLACEHOLDER_BSSIDS
        assert text == text.replace("ff:ff", "FF:FF")


def test_placeholder_exemptions_are_not_stale():
    for (path, fn), reason in PLACEHOLDER_EXEMPT.items():
        assert reason.strip(), (path, fn)
        reads = [r for r in _ap_reads(path) if r[1] == fn]
        assert reads, f"{path}::{fn} no longer holds an AP-reading literal"
    for (path, fn), reason in PLACEHOLDER_COUNTERS.items():
        assert reason.strip(), (path, fn)
        reads = [r for r in _ap_reads(path) if r[1] == fn and _is_count_form(r[2])]
        assert reads, f"{path}::{fn} holds no COUNT-form literal"


# --- D-345: the association-reader census -------------------------------------

ASSOC_SUBJECTS = ("backend/queries.py", "backend/query.py")

#: (path, function) -> why this function may read ``assoc_bssid``.
#:
#: **D-345 rule.** A new reader of ``client_session.assoc_bssid`` must render a
#: placeholder value as "not associated (null BSSID)" (D-344), never as an
#: association, and must then be added here with a reason.
ASSOC_READERS: dict[tuple[str, str], str] = {
    ("backend/queries.py", "network_detail"): (
        "a real network's associated clients; placeholder BSSIDs branch away before this read"
    ),
    ("backend/queries.py", "_placeholder_detail"): (
        "the placeholder station list; the client labels it not associated (null BSSID) (D-344)"
    ),
    ("backend/queries.py", "session_counts"): "placeholder_stations count (D-339)",
}


def _assoc_reads_of_tree(tree):
    """``(lineno, enclosing function)`` of each non-docstring literal naming ``assoc_bssid``."""
    docstrings = _docstring_nodes(tree)
    found = []

    def visit(node, scope):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and "assoc_bssid" in node.value
        ):
            found.append((node.lineno, scope))
        if isinstance(node, _SCOPE_NODES):
            for decorator in node.decorator_list:
                visit(decorator, scope)
            for statement in node.body:
                visit(statement, node.name)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, codescan.MODULE_SCOPE)
    return found


def _assoc_violations(path, tree):
    return [
        (path, fn, lineno)
        for lineno, fn in _assoc_reads_of_tree(tree)
        if (path, fn) not in ASSOC_READERS
    ]


@pytest.mark.parametrize("subject", ASSOC_SUBJECTS)
def test_every_assoc_bssid_reader_is_registered(subject):
    tree = ast.parse((codescan.REPO / subject).read_text())
    assert _assoc_violations(subject, tree) == []


def test_the_assoc_census_is_not_vacuous():
    seen = {
        (s, fn)
        for s in ASSOC_SUBJECTS
        for _l, fn in _assoc_reads_of_tree(ast.parse((codescan.REPO / s).read_text()))
    }
    assert seen == set(ASSOC_READERS)


_ASSOC_PLANTED = '''
def new_reader(con):
    con.execute("SELECT cs.assoc_bssid FROM client_session cs")

def documented():
    """reads assoc_bssid in prose only"""
'''


def test_the_assoc_census_would_see_a_new_reader():
    got = {fn for (_p, fn, _l) in _assoc_violations("planted.py", ast.parse(_ASSOC_PLANTED))}
    assert got == {"new_reader"}


def test_assoc_readers_are_not_stale():
    for (path, fn), reason in ASSOC_READERS.items():
        assert reason.strip(), (path, fn)
        reads = [r for r in _assoc_reads_of_tree(ast.parse((codescan.REPO / path).read_text())) if r[1] == fn]
        assert reads, f"{path}::{fn} no longer reads assoc_bssid"
