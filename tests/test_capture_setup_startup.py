"""Read-layer and startup-backfill tests (plan 21-05, D-537/D-538).

compare_sessions hands compare.py the session_setup keys through a guarded separate
read; the lifespan backfills session_setup for existing databases after set_wal.
"""

import sqlite3
from pathlib import Path

import pytest

from backend import capture_setup as cs
from backend import queries
from tests.conftest import build_client, client_over

REPO = Path(__file__).resolve().parent.parent
SCHEMA_SQL = (REPO / "engine" / "schema.sql").read_text()


def _db(tmp_path, sessions=(), name="t.db"):
    """An engine-schema DB with minimal session rows: (id, band, dwell_ms)."""
    path = tmp_path / name
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_SQL)
    for sid, band, dwell in sessions:
        con.execute(
            "INSERT INTO session(id, session_key, name, band, dwell_ms, ingested_utc)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sid, f"k{sid}", f"n{sid}", band, dwell, "2026-01-01T00:00:00Z"),
        )
    con.commit()
    con.close()
    return path


def _tables(path):
    con = sqlite3.connect(path)
    try:
        return {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        con.close()


def _rows(path):
    con = sqlite3.connect(path)
    try:
        return con.execute(
            "SELECT session_id, capture_bands, bands_source, hop_ms, hop_source"
            " FROM session_setup ORDER BY session_id"
        ).fetchall()
    finally:
        con.close()


KEYS = ("capture_bands", "bands_source", "hop_ms", "hop_source")


def test_compare_sessions_reads_setup_rows(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250), (2, None, 0)])
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con)
    con.close()
    out = {r["session_key"]: r for r in queries.compare_sessions(path, ["k1", "k2"])}
    assert [out["k1"][k] for k in KEYS] == ["2.4,5", "band", 250, "dwell_ms"]
    assert [out["k2"][k] for k in KEYS] == [None, "unknown", None, None]
    assert out["k1"]["band"] == "abg"
    assert out["k1"]["dwell_ms"] == 250


def test_compare_sessions_session_without_row_gets_none(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250)])
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con)
    con.execute(
        "INSERT INTO session(id, session_key, name, band, dwell_ms, ingested_utc)"
        " VALUES (2, 'k2', 'n2', 'a', 0, '2026-01-01T00:00:00Z')"
    )
    con.close()
    out = {r["session_key"]: r for r in queries.compare_sessions(path, ["k1", "k2"])}
    assert all(out["k2"][k] is None for k in KEYS)
    assert out["k1"]["bands_source"] == "band"


def test_compare_sessions_without_table_returns_none_and_never_creates(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250)])
    out = queries.compare_sessions(path, ["k1"])
    assert len(out) == 1
    assert all(out[0][k] is None for k in KEYS)
    assert "session_setup" not in _tables(path)
    assert "setup_schema" not in _tables(path)


def test_queries_module_has_no_join_on_session_setup():
    text = (REPO / "backend" / "queries.py").read_text().lower()
    assert "join session_setup" not in text


# --- lifespan backfill (D-537) ------------------------------------------------------


def test_lifespan_backfills_pre_21_database(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250), (2, None, 0)])
    with client_over(path, tmp_path):
        pass
    assert _rows(path) == [
        (1, "2.4,5", "band", 250, "dwell_ms"),
        (2, None, "unknown", None, None),
    ]


def test_lifespan_twice_adds_no_rows(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250), (2, None, 0)])
    with client_over(path, tmp_path):
        pass
    first = _rows(path)
    with client_over(path, tmp_path):
        pass
    assert _rows(path) == first


def test_lifespan_fresh_database_writes_nothing(tmp_path):
    client = build_client(tmp_path)
    with client:
        pass
    db = tmp_path / "api.db"
    if db.exists():
        assert "setup_schema" not in _tables(db)
        assert "session_setup" not in _tables(db)


def test_lifespan_unknown_setup_schema_version_fails_startup(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250)])
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con, backfill=False)
    con.execute("UPDATE setup_schema SET version = 99")
    con.close()
    with pytest.raises(cs.SetupSchemaError), client_over(path, tmp_path):
        pass
    assert _rows(path) == []
    con = sqlite3.connect(path)
    assert con.execute("SELECT version FROM setup_schema").fetchall() == [(99,)]
    con.close()


def test_lifespan_does_not_overwrite_existing_row(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250)])
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con, backfill=False)
    con.execute(
        "INSERT INTO session_setup VALUES (1, '5', 'channels', 100, 'hop_rate')"
    )
    con.close()
    with client_over(path, tmp_path):
        pass
    assert _rows(path) == [(1, "5", "channels", 100, "hop_rate")]


# --- WR-03: the startup backfill never fails startup on lock contention ------------


def test_backfill_pending_is_a_plain_read(tmp_path):
    path = _db(tmp_path, [(1, "abg", 250)])
    con = sqlite3.connect(path, isolation_level=None)
    try:
        assert cs.backfill_pending(con) is True  # no setup tables yet
        cs.ensure_schema(con)
        assert cs.backfill_pending(con) is False  # every session has its row
        con.execute(
            "INSERT INTO session(id, session_key, name, band, dwell_ms, ingested_utc)"
            " VALUES (2, 'k2', 'n2', NULL, 0, 'x')"
        )
        assert cs.backfill_pending(con) is True  # a session without a row
        cs.ensure_schema(con)
        con.execute("UPDATE setup_schema SET version = 99")
        assert cs.backfill_pending(con) is True  # ensure_schema must raise
        assert not con.in_transaction
    finally:
        con.close()


def test_lifespan_takes_no_write_lock_when_nothing_is_pending(tmp_path, monkeypatch):
    """WR-03: an already backfilled database never reaches ensure_schema at startup."""
    path = _db(tmp_path, [(1, "abg", 250)])
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con)
    con.close()

    def no_write(con, **kw):
        raise AssertionError("ensure_schema took the write lock with nothing to do")

    monkeypatch.setattr(cs, "ensure_schema", no_write)
    with client_over(path, tmp_path):
        pass
    assert _rows(path) == [(1, "2.4,5", "band", 250, "dwell_ms")]


def test_lifespan_skips_the_backfill_when_another_writer_holds_the_lock(
    tmp_path, caplog
):
    """WR-03: a concurrent ingest holding the write lock is a warning, not a failure."""
    path = _db(tmp_path, [(1, "abg", 250)])
    holder = sqlite3.connect(path, isolation_level=None)
    holder.execute("PRAGMA journal_mode=WAL")
    holder.execute("BEGIN IMMEDIATE")
    try:
        with (
            caplog.at_level("WARNING", logger="backend.app"),
            client_over(path, tmp_path) as client,
        ):
            assert client.get("/sessions").status_code == 200
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert any(
        "capture-setup backfill skipped" in r.getMessage() for r in caplog.records
    )
    assert "session_setup" not in _tables(path)
    # The next startup, with the lock free, fills the row.
    with client_over(path, tmp_path):
        pass
    assert _rows(path) == [(1, "2.4,5", "band", 250, "dwell_ms")]


def test_lifespan_other_operational_errors_still_fail_startup(tmp_path, monkeypatch):
    path = _db(tmp_path, [(1, "abg", 250)])

    def broken(con, **kw):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(cs, "ensure_schema", broken)
    with pytest.raises(sqlite3.OperationalError), client_over(path, tmp_path):
        pass
