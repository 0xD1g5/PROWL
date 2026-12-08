"""Reports say net change; the comparison says new and gone (D-442, D-446).

The two vocabularies are kept apart on purpose, and this module ties them together by
arithmetic instead of merging them. For a pair of drives, over every BSSID (self and
unpositioned rows included, randomized bucket included, ``hide_self`` false):

    report aps change (drive 2 minus drive 1)
        == (new + first_observed) - (gone + not_re_surveyed)

The report side is computed by the report runner on a per-test copy, the compare side by
``/compare/networks``; no expected figure is typed. A run with ``hide_self`` true is NOT
asserted equal: the comparison would then drop rows the report still counts (population
mismatch, RESEARCH Pitfall 4). The report layer's wording is guarded separately so the
words "new" and "gone" never reach report copy.
"""

import ast
import hashlib
import inspect
import json
import re
import shutil
import sqlite3

import pytest

from backend import report_copy, report_render
from tests import codescan
from tests.conftest import client_over
from tests.test_report_compare_ref_drive import _by_key, _run, _scope

WORD = re.compile(r"\b(new|gone)\b", re.IGNORECASE)

# Source hashes measured at the start of plan 18-08. A change to either
# function is a change to the report layer's meaning and needs a decision of its own.
# Re-pinned twice on 2026-10-21 by the operator's decisions (25-22 follow-ups): reason "na" for
# a side whose collector does not capture the Restarts figure, then for a Kismet side with no
# ingested GPS route on the GPS fixes and GPS gaps rows.
DELTA_SHA256 = "9a5ce4acbd1e59585100f5fbf5159a8137842fb5e829d4dac0bcb625036978aa"
DELTAS_SUMMARY_SHA256 = "70a489e770f99e9bd2645dbf5b1a2b59ae5242435533cd1165d8a47edf263f82"
CHANGE_HEADER = "Change (B − A)"


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _rows(client, k1, k2, **params):
    rows, offset = [], 0
    while True:
        r = client.get(
            "/compare/networks",
            params={
                "scope": json.dumps({"kind": "sessions", "sessions": [k1, k2]}),
                "randomized": "include",
                "limit": 200,
                "offset": offset,
                **params,
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        rows.extend(body["rows"])
        offset += 200
        if offset >= body["total"]:
            return rows, body


def _net(rows):
    """(new + first_observed) - (gone + not_re_surveyed) for ``rows``."""
    count = lambda *names: sum(1 for r in rows if r["status"] in names)
    return count("new", "first_observed") - count("gone", "not_re_surveyed")


def _report_aps_change(db, k1, k2):
    section = _run(db, [{"type": "summary"}], _scope(k1), _scope(k2))["sections"][0]
    return _by_key(section["deltas"])["aps"]["change"]


def _reconcile(db, tmp_path, k1, k2):
    copy = tmp_path / "report.db"
    shutil.copyfile(db, copy)
    report = _report_aps_change(str(copy), k1, k2)
    with client_over(db, tmp_path / "app") as client:
        rows, body = _rows(client, k1, k2)
        assert body["total"] == len(rows) and rows
        plain = [r for r in rows if not r["randomized"]]
        random_ = [r for r in rows if r["randomized"]]
        return report, rows, plain, random_


@pytest.fixture
def two_drive(two_drive_compare_db):
    k1, k2 = _keys(two_drive_compare_db)
    return two_drive_compare_db, k1, k2


def test_reconcile_two_drive(two_drive, tmp_path):
    """D-446: the unplanted pair nets session 2's missing WEP rows, split across both buckets."""
    db, k1, k2 = two_drive
    report, rows, plain, random_ = _reconcile(db, tmp_path, k1, k2)
    assert report == -130
    assert _net(rows) == report
    assert (_net(plain), _net(random_)) == (-115, -15)
    assert _net(plain) + _net(random_) == _net(rows)


def test_reconcile_planted(compare_planted_db, tmp_path):
    """The identity holds on the planted pair with report figures computed, never typed."""
    db, manifest = compare_planted_db
    k1, k2 = manifest["keys"]["d1"], manifest["keys"]["d2"]
    report, rows, plain, random_ = _reconcile(db, tmp_path, k1, k2)
    assert isinstance(report, int)
    assert _net(rows) == report, (report, _net(rows))
    assert _net(plain) + _net(random_) == report
    # the split is asserted as two figures so a cancelling pair cannot hide
    assert plain and random_
    assert {r["status"] for r in rows} >= {"new", "gone", "first_observed", "not_re_surveyed"}


def test_reconcile_population_is_every_bssid(compare_planted_db, tmp_path):
    """Self and no_position rows are in the identity's population; hide_self is not.

    The identity is exact only over every BSSID (Pitfall 4). With hide_self true the
    comparison drops self rows the report still counts, so equality is deliberately not
    claimed there; the rows differ in population, which this test makes visible.
    """
    db, manifest = compare_planted_db
    k1, k2 = manifest["keys"]["d1"], manifest["keys"]["d2"]
    report, rows, _plain, _random = _reconcile(db, tmp_path, k1, k2)
    assert _net(rows) == report
    with client_over(db, tmp_path / "hs") as client:
        hidden, _ = _rows(client, k1, k2, hide_self="true")
    assert len(hidden) <= len(rows)
    if any(r["is_self"] for r in rows):
        assert len(hidden) < len(rows)


def test_wording_guard_copy_has_no_new_or_gone():
    tree = ast.parse(inspect.getsource(report_copy))
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and (
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        ):
            skip.add(id(node.body[0].value))
    constants = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip
    ]
    assert len(constants) > 20, "the scan read almost nothing: it would pass vacuously"
    assert [c for c in constants if WORD.search(c)] == []
    assert report_copy.COLUMN_CHANGE == CHANGE_HEADER
    # control: the same predicate catches a planted constant
    assert WORD.search("Networks that are new") and WORD.search("GONE")


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def test_wording_guard_golden_has_no_new_or_gone():
    path = codescan.REPO / "frontend" / "src" / "test" / "report-copy-golden.json"
    values = list(_strings(json.loads(path.read_text())))
    assert len(values) > 20, "the golden held almost no strings: the scan would be vacuous"
    assert [v for v in values if WORD.search(v)] == []
    assert list(_strings({"a": ["x", {"b": "gone"}]})) == ["x", "gone"]


def test_delta_functions_are_untouched():
    """report_render._delta and _deltas_summary hash to the values measured at plan start."""
    def digest(fn):
        return hashlib.sha256(inspect.getsource(fn).encode()).hexdigest()

    assert digest(report_render._delta) == DELTA_SHA256
    assert digest(report_render._deltas_summary) == DELTAS_SUMMARY_SHA256
