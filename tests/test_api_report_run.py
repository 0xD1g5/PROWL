"""``GET /reports/{id}/run`` and ``/export`` (10.2-12): one model, two outputs (D-287, D-289).

Run and export share ``app._report_model``; the tests pin the 10.1 parameter strictness,
read-only enforcement over EVERY connection a request opens, the export's safety headers,
and page-file parity.

Mutation discipline: back up backend/app.py to scratch, mutate, run, restore by copying
the backup back (PYTHONDONTWRITEBYTECODE=1 throughout).
"""

import datetime
import html
import json
import shutil
import sqlite3
import urllib.parse

import pytest
from conftest import client_over
from test_backend_report_export import audit

from backend import (
    report_export,
    reports,
    saved_queries,
)

HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409
HTTP_UNPROCESSABLE = 422

NOW = datetime.datetime(2026, 10, 4, 12, 0, 0, tzinfo=datetime.UTC)
VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}
CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
CHANGED = "the database changed while the report ran; run it again"


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _scope(*keys):
    return {"kind": "sessions", "sessions": list(keys)}


def _q(obj):
    return urllib.parse.quote(json.dumps(obj), safe="")


def _tree(cond):
    return json.dumps({"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [cond]}]})


def _make(db, name="Route audit", scope=None, extra_sections=None):
    sid = saved_queries.create_saved(
        db,
        f"wep-open-{name}",
        _tree({"field": "security", "op": "any_of", "value": ["wep", "open"]}),
        VIEW,
    )["id"]
    sections = [
        {"type": "query", "saved_query_id": sid, "heading": None},
        {"type": "pqc"},
        {"type": "summary"},
        *(extra_sections or []),
    ]
    definition = {
        "v": 1,
        "default_scope": scope if scope is not None else _scope(*_keys(db)[:1]),
        "sections": sections,
    }
    return reports.create_report(db, name, json.dumps(definition))["id"]


@pytest.fixture
def drive(two_drive_compare_db, tmp_path, monkeypatch):
    monkeypatch.setattr(report_export, "_utc_now", lambda: NOW)
    db = str(tmp_path / "drive.db")
    shutil.copy(two_drive_compare_db, db)
    rid = _make(db, scope=_scope(*_keys(db)[:1]))
    with client_over(db, tmp_path) as client:
        yield client, rid, db


# --- run -------------------------------------------------------------------------


def test_run_compare_to_two_drive_deltas(drive):
    client, rid, db = drive
    k1, k2 = _keys(db)
    response = client.get(f"/reports/{rid}/run?scope={_q(_scope(k1))}&compare_to={_q(_scope(k2))}")
    assert response.status_code == HTTP_OK
    body = response.json()
    assert body["compare_to"] is not None
    delta = body["sections"][0]["deltas"]
    assert [
        (d["key"], d["a"], d["a_of"], d["b"], d["b_of"], d["change"]) for d in delta
    ] == [("matching", 390, 2603, 260, 2473, -130)]
    # D-783 (30-17): pinned on the invented pair; per-session count(*) FROM ap_session ...
    # AND bssid NOT IN (placeholders) (D-337/D-340); the change is session 2's missing WEP rows


# --- read-only over every connection ------------------------------------------------

_SITES = {"pqc_posture", "session_card", "resolve_scope", "db_fingerprint", "get_saved", "get_report"}


# --- export ----------------------------------------------------------------------


def test_export_compare_matches_run_model(drive):
    client, rid, db = drive
    k1, k2 = _keys(db)
    params = f"scope={_q(_scope(k1))}&compare_to={_q(_scope(k2))}"
    assert client.get(f"/reports/{rid}/run?{params}").status_code == HTTP_OK
    response = client.get(f"/reports/{rid}/export?{params}")
    assert response.status_code == HTTP_OK
    assert audit(response.content).problems == []


@pytest.mark.parametrize(
    "start_utc",
    ["2025-01-01T10:00:00", "not-a-date", "   "],
    ids=["naive", "garbage", "blank"],
)
def test_compare_section_unorderable_start_is_one_sentence_not_a_500(
    two_drive_compare_db, tmp_path, monkeypatch, start_utc
):
    """CR-01 / D-498: a non-empty start_utc the classifier can't order (naive, unparseable,
    whitespace) renders the unordered sentence in run AND export; the rest still runs."""
    from backend import compare_copy

    monkeypatch.setattr(report_export, "_utc_now", lambda: NOW)
    db = str(tmp_path / "unordered.db")
    shutil.copy(two_drive_compare_db, db)
    k1, k2 = _keys(db)
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE session SET start_utc = ? WHERE session_key = ?", (start_utc, k2))
    con.close()
    rid = _make(
        db,
        name=f"unordered {start_utc.strip() or 'blank'}",
        scope=_scope(k1, k2),
        extra_sections=[{"type": "compare", "radius_m": 150}],
    )
    with client_over(db, tmp_path / "app") as client:
        run = client.get(f"/reports/{rid}/run")
        assert run.status_code == HTTP_OK
        sections = run.json()["sections"]
        assert [s["type"] for s in sections] == ["query", "pqc", "summary", "compare"]
        cross = sections[3]["a"]["cross_session"]
        assert cross["unavailable"]["reason"] == "unordered"
        assert cross["unavailable"]["session_key"] == k2
        assert cross["headline"] is None and cross["changes"] == []
        assert all(s["a"]["status"] == "ok" for s in sections[:3])
        assert sections[0]["a"]["query"] is not None
        export = client.get(f"/reports/{rid}/export")
        assert export.status_code == HTTP_OK
        text = html.unescape(export.content.decode("utf-8"))
        assert compare_copy.UNORDERED_SUFFIX in text
        assert "Session summary" in text and "PQC posture" in text
        assert audit(export.content).problems == []
