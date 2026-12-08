"""Report scope resolution and the database fingerprint (10.2-02, D-277, RESEARCH Pitfall 4)."""

import sqlite3

from backend import queries


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _sessions_scope(*keys):
    return {"kind": "sessions", "sessions": list(keys)}


def _dates(lo, hi):
    return {"kind": "dates", "from": lo, "to": hi}


def test_key_order_is_preserved(two_drive_compare_db):
    k1, k2 = _keys(two_drive_compare_db)
    got = queries.resolve_scope(two_drive_compare_db, _sessions_scope(k2, k1))
    assert [s["session_key"] for s in got["sessions"]] == [k2, k1]


def test_unknown_key_is_reported_by_index_and_never_echoed(two_drive_compare_db):
    k1, _ = _keys(two_drive_compare_db)
    bad = "no-such-session-key-zzz"
    got = queries.resolve_scope(two_drive_compare_db, _sessions_scope(k1, bad))
    assert got["unknown"] == [1]
    assert bad not in repr(got)
    assert [s["session_key"] for s in got["sessions"]] == [k1]


def test_date_ranges_use_local_start_dates(two_drive_compare_db):
    k1, k2 = _keys(two_drive_compare_db)
    only1 = queries.resolve_scope(two_drive_compare_db, _dates("2026-08-29", "2026-08-29"))
    assert [s["session_key"] for s in only1["sessions"]] == [k1]
    both = queries.resolve_scope(two_drive_compare_db, _dates("2026-08-29", "2026-09-30"))
    assert [s["session_key"] for s in both["sessions"]] == [k1, k2]
    none = queries.resolve_scope(two_drive_compare_db, _dates("2026-10-01", "2026-10-31"))
    assert none["sessions"] == [] and none["undatable"] == []


def test_missing_and_blank_databases_resolve_empty_and_create_nothing(tmp_path):
    missing = tmp_path / "missing.db"
    got = queries.resolve_scope(missing, _dates("2026-01-01", "2026-12-31"))
    assert got["sessions"] == [] and not missing.exists()
    assert queries.db_fingerprint(missing, []) == (0, None, None, ())
    assert not missing.exists()
    blank = tmp_path / "blank.db"
    sqlite3.connect(blank).close()
    assert queries.resolve_scope(blank, _sessions_scope("x"))["sessions"] == []
    assert queries.db_fingerprint(blank, [1]) == (0, None, None, ())
