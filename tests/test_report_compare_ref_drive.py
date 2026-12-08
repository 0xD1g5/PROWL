"""Two-drive comparison pins (10.2-10, RPT-02 / RPT-03, D-279; RESEARCH table B).

A read-only consumer of ``two_drive_compare_db``: session 1 is the invented large session on
2026-08-29 (D-783), session 2 a copy of it dated 2026-09-30 lacking every WEP access point.
Saved queries and reports are written to a per-test copy.
"""

import datetime
import json
import shutil
import sqlite3

import pytest

from backend import limits, report_render, reports, saved_queries

NOW = datetime.datetime(2026, 10, 4, 12, 0, 0, tzinfo=datetime.UTC)
VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}


def _c(field, op, **kw):
    return {"field": field, "op": op, **kw}


def _tree(cond):
    return json.dumps({"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [cond]}]})


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _scope(*keys):
    return {"kind": "sessions", "sessions": list(keys)}


def _dates(first, last):
    return {"kind": "dates", "from": first, "to": last}


@pytest.fixture
def drive(two_drive_compare_db, tmp_path):
    """A writable per-test copy and its two session keys."""
    db = str(tmp_path / "drive.db")
    shutil.copyfile(two_drive_compare_db, db)
    k1, k2 = _keys(db)
    return db, k1, k2


_RUNS = iter(range(1000))


def _run(db, sections, scope, compare_to):
    definition = {"v": 1, "default_scope": scope, "sections": sections}
    made = reports.create_report(db, f"cmp-{next(_RUNS)}", json.dumps(definition))
    entry = reports.get_report(db, made["id"])
    return report_render.build(db, entry, None, compare_to, now=NOW)


def _saved(db, cond, name):
    return saved_queries.create_saved(db, name, _tree(cond), VIEW)["id"]


def _qsec(sid):
    return {"type": "query", "saved_query_id": sid, "heading": None}


def _by_key(deltas):
    return {d["key"]: d for d in deltas}


def _fig(d):
    return (d["a"], d["a_of"], d["b"], d["b_of"], d["change"], d["reason"])


def test_compare_wep_or_open_matching_delta(drive):
    db, k1, k2 = drive
    sid = _saved(db, _c("security", "any_of", value=["wep", "open"]), "wo")
    section = _run(db, [_qsec(sid)], _scope(k1), _scope(k2))["sections"][0]
    # D-783 (30-17): pinned on the invented pair. Per session, count(*) FROM ap_session WHERE
    # session_id = N [AND security_class IN ('wep','open')] AND bssid NOT IN (placeholders) (D-337/D-340);
    # the change is session 2's missing WEP rows
    assert section["deltas"] == [
        {"key": "matching", "a": 390, "a_of": 2603, "b": 260, "b_of": 2473, "change": -130, "reason": None}
    ]


def test_compare_wep_b_is_the_no_match_arm_with_a_real_delta(drive):
    db, k1, k2 = drive
    sid = _saved(db, _c("security", "is", value="wep"), "wep")
    section = _run(db, [_qsec(sid)], _scope(k1), _scope(k2))["sections"][0]
    assert section["a"]["status"] == "ok" and section["a"]["query"]["total"] == 130
    # D-783 (30-17): scope_total is count(*) FROM ap_session WHERE session_id = N AND bssid NOT IN
    # (placeholders) on the invented pair (D-337/D-340)
    assert section["a"]["query"]["scope_total"] == 2603
    assert section["b"]["status"] == "no_match"
    assert section["b"]["query"]["total"] == 0 and section["b"]["query"]["scope_total"] == 2473
    assert section["deltas"][0]["change"] == -130 and section["deltas"][0]["reason"] is None


def test_compare_summary_deltas(drive):
    db, k1, k2 = drive
    section = _run(db, [{"type": "summary"}], _scope(k1), _scope(k2))["sections"][0]
    by = _by_key(section["deltas"])
    assert section["delta_note"] is None
    # D-783 (30-17): pinned on the invented pair. aps and the aps_5ghz denominators are
    # count(*) FROM ap_session WHERE session_id = N AND bssid NOT IN (placeholders) (D-337/D-340); the
    # invented WEP rows are all 2.4 GHz, so the 5 GHz count does not change
    assert _fig(by["aps"]) == (2603, None, 2473, None, -130, None)
    assert _fig(by["aps_5ghz"]) == (964, 2603, 964, 2473, 0, None)
    assert _fig(by["clients"]) == (600, None, 600, None, 0, None)
    assert _fig(by["sightings_located"]) == (5107, 5578, 4881, 5328, -226, None)
    assert _fig(by["integrity_verified"]) == (9, 9, 8, 9, -1, None)


def test_compare_pqc_deltas_and_no_parse_note(drive):
    db, k1, k2 = drive
    section = _run(db, [{"type": "pqc"}], _scope(k1), _scope(k2))["sections"][0]
    by = _by_key(section["deltas"])
    assert section["parse_note"] is None and section["delta_note"] is None
    assert _fig(by["bucket.broken_today"]) == (520, 2603, 390, 2473, -130, None)
    # D-783 (30-17): pinned on the invented pair, by pqc_posture per session with bssid NOT IN
    # (placeholders) (D-337/D-340); the change is session 2's missing WEP rows
    for key, value in (
        ("quantum_vulnerable", 391),
        ("quantum_weakened", 1691),
        ("pqc_safe", 0),
        ("unknown", 1),
    ):
        d = by[f"bucket.{key}"]
        assert (d["a"], d["b"], d["change"]) == (value, value, 0), key
    wep = by["broken.wep"]
    assert (wep["a"], wep["b"], wep["change"]) == (130, 0, -130)


def test_compare_both_sessions_in_one_scope(drive):
    db, k1, k2 = drive
    wo = _saved(db, _c("security", "any_of", value=["wep", "open"]), "wo")
    every = _saved(db, _c("tier", "any_of", value=["measured", "interpolated", "not_located"]), "all")
    model = _run(db, [_qsec(wo), _qsec(every)], _scope(k1, k2), _scope(k1))
    both = model["sections"][0]["a"]["query"]
    # D-783 (30-17): the served per-session sums on the invented pair, wep+open and all rows
    # (count(*) FROM ap_session ... AND bssid NOT IN (placeholders), D-337/D-340)
    assert (both["total"], both["scope_total"]) == (650, 5076)
    capped = model["sections"][1]["a"]["query"]
    assert capped["total"] == 5076 and capped["capped"] is True
    assert len(capped["rows"]) == limits.MAX_REPORT_ROWS == 5000


def test_compare_date_ranges_resolve_to_the_right_sessions(drive):
    db, k1, k2 = drive
    sections = [{"type": "pqc"}, {"type": "summary"}]
    only_a = _run(db, sections, _dates("2026-08-29", "2026-08-29"), _dates("2026-08-29", "2026-09-30"))
    assert [s["session_key"] for s in only_a["scope"]["sessions"]] == [k1]
    assert [s["session_key"] for s in only_a["compare_to"]["sessions"]] == [k1, k2]
    for section in only_a["sections"]:
        assert section["delta_note"] == "multi_session" and section["deltas"] is None
    nothing = _run(db, sections, _dates("2026-08-29", "2026-09-30"), _dates("2026-10-01", "2026-10-02"))
    assert nothing["compare_to"]["sessions"] == []
    for section in nothing["sections"]:
        assert section["b"]["status"] == "no_sessions"
        assert section["deltas"] is None and section["delta_note"] is None
