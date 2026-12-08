"""Plan 26-02 task 2: the cross-check side schema, backfill and writer (XCK-01, D-561).

Databases come from a real ``prowl ingest`` of a synthetic Kismet folder, so the
engine's own rows feed the writer. No test here reads a real capture.
"""

import hashlib
import re
import sqlite3
import sys
from pathlib import Path

import pytest

from backend import crosscheck as xc
from engine.interpolate import hav

sys.path.insert(0, "tests")
import conftest as c

REPO = Path(__file__).resolve().parent.parent
SCHEMA_SQL = (REPO / "engine" / "schema.sql").read_text()
T0 = c.KISMET_SYNTH_T0
LAT, LON = c.SYNTHETIC_LAT, c.SYNTHETIC_LON
DPM_E = 1e-4 / hav(LAT, LON, LAT, LON + 1e-4)
MAC_RE = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")


def _track():
    return [(T0 + k, LAT, LON + 10.0 * k * DPM_E, 10.0) for k in range(120)]


def _ingest(tmp_path):
    devices = []
    for i in range(1, 4):  # three APs on the track, offset 2 s
        k = 10 * i
        peak = (LAT, LON + 10.0 * k * DPM_E, 3, T0 + k - 2)
        devices.append(
            c.kismet_device(
                c.kismet_mac(i),
                "Wi-Fi AP",
                first_time=T0,
                last_time=T0 + 100,
                peak=peak,
            )
        )
    devices.append(
        c.kismet_device(c.kismet_mac(4), "Wi-Fi AP", first_time=T0, last_time=T0 + 100)
    )
    devices.append(
        c.kismet_device(
            c.kismet_mac(5),
            "Wi-Fi Client",
            first_time=T0,
            last_time=T0 + 100,
            peak=(LAT, LON + 300 * DPM_E, 3, T0 + 30),
        )
    )
    folder = c.build_kismet_capture_folder(
        tmp_path / "f", manifest=False, devices=devices, gps_fixes=_track()
    )
    db = tmp_path / "k.db"
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["returncode"]
    # Since plan 26-03 the ingest hook writes the cross-check itself; these tests model a
    # database the hook has not touched (pre-Phase-26), so the side tables are dropped.
    con = sqlite3.connect(db)
    with con:
        for t in ("position_check", "position_check_summary", "crosscheck_schema"):
            con.execute("DROP TABLE IF EXISTS " + t)
    con.close()
    return db


def _digest(db, table, order):
    con = sqlite3.connect(db)
    try:
        h = hashlib.sha256()
        for row in con.execute("SELECT * FROM " + table + " ORDER BY " + order):
            h.update(repr(row).encode())
        n = con.execute("SELECT count(*) FROM " + table).fetchone()[0]
        return n, h.hexdigest()
    finally:
        con.close()


def _sid(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT id FROM session").fetchone()[0]
    finally:
        con.close()


def _count(db, table):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT count(*) FROM " + table).fetchone()[0]
    finally:
        con.close()


def test_writer_stores_rows_and_summary(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    out = xc.write_session_crosscheck(db, sid)
    assert out["warnings"] == []
    assert out["summary"]["method_version"] == 1
    con = sqlite3.connect(db)
    try:
        rows = xc.read_rows(con, sid)
        summ = xc.read_summary(con, sid)
    finally:
        con.close()
    assert len(rows) == _count(db, "kismet_device") == 5
    by_status = sorted(r["status"] for r in rows.values())
    assert by_status.count("no_fix") == 1
    assert by_status.count("tested") == 4
    assert summ["method_version"] == 1
    assert (summ["window_s"], summ["speed_floor_ms"], summ["join_s"]) == (
        30.0,
        3.0,
        2.0,
    )
    assert summ["ap_tested"] == 3 and summ["ap_no_fix"] == 1
    assert summ["client_tested"] == 1
    assert summ["ap_offset_p50_s"] == pytest.approx(2.0, abs=1e-6)
    assert summ["ap_residual_max_m"] < 0.01


def test_writer_is_idempotent(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    xc.write_session_crosscheck(db, sid)
    first = _count(db, "position_check")
    xc.write_session_crosscheck(db, sid)
    assert _count(db, "position_check_summary") == 1
    assert _count(db, "position_check") == first == 5


def test_writer_never_touches_the_engine_tables(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    before = {
        "gps_fix": _digest(db, "gps_fix", "session_id, t_utc"),
        "ap_session": _digest(db, "ap_session", "1, 2"),
        "sighting": _digest(db, "sighting", "1, 2, 3"),
        "kismet_device": _digest(db, "kismet_device", "session_id, mac"),
    }
    assert before["gps_fix"][0] == 120
    xc.write_session_crosscheck(db, sid)
    xc.write_session_crosscheck(db, sid)
    after = {
        "gps_fix": _digest(db, "gps_fix", "session_id, t_utc"),
        "ap_session": _digest(db, "ap_session", "1, 2"),
        "sighting": _digest(db, "sighting", "1, 2, 3"),
        "kismet_device": _digest(db, "kismet_device", "session_id, mac"),
    }
    assert after == before


def _engine_db(tmp_path, name="e.db"):
    path = tmp_path / name
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_SQL)
    con.commit()
    con.close()
    return path


def test_ensure_schema_stamps_version_one(tmp_path):
    path = _engine_db(tmp_path)
    con = sqlite3.connect(path, isolation_level=None)
    try:
        before = con.execute("PRAGMA user_version").fetchone()[0]
        xc.ensure_schema(con)
        assert [r[0] for r in con.execute("SELECT version FROM crosscheck_schema")] == [
            1
        ]
        xc.ensure_schema(con)
        assert con.execute("SELECT count(*) FROM crosscheck_schema").fetchone()[0] == 1
        assert con.execute("PRAGMA user_version").fetchone()[0] == before
    finally:
        con.close()


def test_unknown_higher_version_raises_and_writer_warns(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    con = sqlite3.connect(db, isolation_level=None)
    con.execute("CREATE TABLE crosscheck_schema (version INTEGER NOT NULL)")
    con.execute("INSERT INTO crosscheck_schema(version) VALUES (99)")
    with pytest.raises(xc.CrosscheckSchemaError):
        xc.ensure_schema(con)
    con.close()
    out = xc.write_session_crosscheck(db, sid)
    assert out["summary"] is None
    (warning,) = out["warnings"]
    assert "CrosscheckSchemaError" in warning
    assert MAC_RE.search(warning) is None
    assert not re.search(r"\d{3,}", warning)


def _assert_warned(out, kind):
    assert out["summary"] is None
    (warning,) = out["warnings"]
    assert f"({kind})" in warning
    assert MAC_RE.search(warning) is None
    assert not re.search(r"\d{3,}", warning)


@pytest.mark.parametrize("exc", [ValueError, TypeError, ZeroDivisionError])
def test_writer_turns_any_exception_into_a_warning(tmp_path, monkeypatch, caplog, exc):
    """26 review WR-03: an error outside the database classes never escapes the writer."""
    db = _ingest(tmp_path)
    sid = _sid(db)

    def boom(con, session_id):
        raise exc("planted")

    monkeypatch.setattr(xc, "_compute_and_store", boom)
    with caplog.at_level("WARNING", logger="backend.crosscheck"):
        out = xc.write_session_crosscheck(db, sid)
    _assert_warned(out, exc.__name__)
    assert any(exc.__name__ in r.getMessage() for r in caplog.records)
    assert all("planted" not in r.getMessage() for r in caplog.records)
    # The failed write left no lock or half-written transaction behind: a new write succeeds.
    monkeypatch.undo()
    assert xc.write_session_crosscheck(db, sid)["warnings"] == []


class _FailingConnection:
    """A real connection whose ROLLBACK and close raise, as a connection in a failed state can."""

    def __init__(self, real):
        self._real = real

    @property
    def in_transaction(self):
        return self._real.in_transaction

    def execute(self, sql, *args):
        if sql.strip().upper() == "ROLLBACK":
            raise sqlite3.OperationalError("planted rollback failure")
        return self._real.execute(sql, *args)

    def close(self):
        self._real.close()
        raise sqlite3.ProgrammingError("planted close failure")


def test_a_failing_rollback_and_close_never_escape_the_writer(tmp_path, monkeypatch):
    db = _ingest(tmp_path)
    sid = _sid(db)
    real_connect = sqlite3.connect
    made = []

    def connect(*a, **kw):
        made.append(_FailingConnection(real_connect(*a, **kw)))
        return made[-1]

    def boom(con, session_id):
        assert con.in_transaction, "positive control: the ROLLBACK arm is reached"
        raise sqlite3.OperationalError("planted")

    monkeypatch.setattr(xc.sqlite3, "connect", connect)
    monkeypatch.setattr(xc, "_compute_and_store", boom)
    out = xc.write_session_crosscheck(db, sid)
    assert made, "positive control: the writer used the planted connection"
    _assert_warned(out, "OperationalError")


def test_keyboard_interrupt_still_propagates(tmp_path, monkeypatch):
    db = _ingest(tmp_path)
    sid = _sid(db)

    def interrupt(con, session_id):
        raise KeyboardInterrupt

    monkeypatch.setattr(xc, "_compute_and_store", interrupt)
    with pytest.raises(KeyboardInterrupt):
        xc.write_session_crosscheck(db, sid)


def test_backfill_pending_is_a_plain_read(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    con = sqlite3.connect(db, isolation_level=None)
    seen = []
    con.set_trace_callback(seen.append)
    try:
        assert xc.backfill_pending(con) is True
        assert seen and all(s.lstrip().upper().startswith("SELECT") for s in seen)
        con.set_trace_callback(None)
        xc.ensure_schema(con, backfill=True)
        assert xc.read_summary(con, sid)["method_version"] == 1
        assert xc.backfill_pending(con) is False
        con.execute("UPDATE position_check_summary SET method_version = 0")
        assert xc.backfill_pending(con) is True
        xc.ensure_schema(con, backfill=True)
        assert xc.read_summary(con, sid)["method_version"] == 1
        assert xc.backfill_pending(con) is False
    finally:
        con.close()


def test_null_method_version_is_recomputed(tmp_path):
    db = _ingest(tmp_path)
    sid = _sid(db)
    xc.write_session_crosscheck(db, sid)
    con = sqlite3.connect(db, isolation_level=None)
    try:
        # NOT NULL on the column means NULL can only arrive via a recreated table; the
        # rule is exercised through a stale (lower) version instead.
        con.execute("UPDATE position_check_summary SET method_version = -1")
        assert xc.backfill_pending(con) is True
    finally:
        con.close()


def test_airodump_only_database_has_nothing_to_do(tmp_path):
    path = _engine_db(tmp_path)
    con = sqlite3.connect(path, isolation_level=None)
    try:
        con.execute(
            "INSERT INTO session(id, session_key, name, ingested_utc)"
            " VALUES (1, 'k1', 'n1', '2026-01-01T00:00:00Z')"
        )
        assert xc.backfill_pending(con) is False
        xc.ensure_schema(con, backfill=True)
        assert (
            con.execute("SELECT count(*) FROM position_check_summary").fetchone()[0]
            == 0
        )
        assert xc.backfill_pending(con) is False
    finally:
        con.close()


def test_kismet_session_without_device_table_gets_a_zero_summary(tmp_path):
    path = _engine_db(tmp_path)
    con = sqlite3.connect(path, isolation_level=None)
    try:
        con.execute(
            "INSERT INTO session(id, session_key, name, ingested_utc)"
            " VALUES (1, 'k1', 'n1', '2026-01-01T00:00:00Z')"
        )
        con.execute(
            "INSERT INTO source_file(session_id, filename, kind)"
            " VALUES (1, 'n1-x.kismet', 'kismet')"
        )
        assert xc.backfill_pending(con) is True
        xc.ensure_schema(con, backfill=True)
        summ = xc.read_summary(con, 1)
        assert summ["ap_tested"] == 0 and summ["ap_residual_p95_m"] is None
        assert xc.verdict(summ) == "too_few"
    finally:
        con.close()


def test_ensure_schema_nested_uses_a_savepoint(tmp_path):
    path = _engine_db(tmp_path)
    con = sqlite3.connect(path, isolation_level=None)
    seen = []
    try:
        con.execute("BEGIN IMMEDIATE")
        con.set_trace_callback(seen.append)
        xc.ensure_schema(con)
        con.set_trace_callback(None)
        assert con.in_transaction
        con.execute("COMMIT")
    finally:
        con.close()
    assert any("SAVEPOINT ensure_crosscheck_schema" in s for s in seen)
    assert any("RELEASE SAVEPOINT ensure_crosscheck_schema" in s for s in seen)


# --- plan 26-03 task 2: the lifespan backfill (D-651) -----------------------------


def _strip_crosscheck(db):
    con = sqlite3.connect(db)
    with con:
        for t in ("position_check", "position_check_summary", "crosscheck_schema"):
            con.execute("DROP TABLE IF EXISTS " + t)
    con.close()


def _summary(db):
    return _rows(db, "SELECT * FROM position_check_summary")


def _rows(db, sql):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _start(db, tmp_path):
    with c.client_over(db, tmp_path) as client:
        client.get("/sessions")


def test_startup_backfills_a_pre_26_database_once(tmp_path):
    db = _ingest(tmp_path)
    xc.write_session_crosscheck(db, _sid(db))
    _strip_crosscheck(db)
    _start(db, tmp_path)
    first = _summary(db)
    assert len(first) == 1
    _start(db, tmp_path)
    assert _summary(db) == first
    assert _count(db, "position_check") == 5


def test_startup_recomputes_an_old_method_version(tmp_path):
    db = _ingest(tmp_path)
    xc.write_session_crosscheck(db, _sid(db))
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE position_check_summary SET method_version = 0")
    con.close()
    _start(db, tmp_path)
    assert _rows(db, "SELECT method_version FROM position_check_summary") == [(1,)]


def test_startup_fails_on_an_unknown_schema_version(tmp_path):
    db = _ingest(tmp_path)
    xc.write_session_crosscheck(db, _sid(db))
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE crosscheck_schema SET version = 99")
    con.close()
    with pytest.raises(xc.CrosscheckSchemaError), c.client_over(db, tmp_path):
        pass


def test_startup_on_a_fresh_database_writes_nothing(tmp_path):
    db = tmp_path / "fresh.db"
    with c.client_over(db, tmp_path) as client:
        client.get("/sessions")
    names = {r[0] for r in _rows(db, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "position_check_summary" not in names


def test_startup_skips_a_busy_database_with_a_warning(tmp_path, caplog):
    db = _ingest(tmp_path)
    holder = sqlite3.connect(db, isolation_level=None, timeout=0)
    holder.execute("BEGIN IMMEDIATE")
    try:
        import logging

        with caplog.at_level(logging.WARNING):
            from backend import app as app_module

            app_module._backfill_crosscheck(db)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert "track cross-check backfill skipped, the database is busy" in caplog.text
    names = {r[0] for r in _rows(db, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert "position_check_summary" not in names


def test_up_to_date_database_takes_no_write_lock(tmp_path):
    db = _ingest(tmp_path)
    xc.write_session_crosscheck(db, _sid(db))
    holder = sqlite3.connect(db, isolation_level=None, timeout=0)
    holder.execute("BEGIN IMMEDIATE")
    try:
        from backend import app as app_module

        app_module._backfill_crosscheck(db)  # nothing pending: no write, no error
    finally:
        holder.execute("ROLLBACK")
        holder.close()
