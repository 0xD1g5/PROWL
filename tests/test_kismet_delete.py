"""Plan 23-05: delete and --replace remove a Kismet session's kismet_* rows first."""

import sqlite3

import pytest

import cli
import engine
import engine.kismet as K
from tests.conftest import (
    build_kismet_capture_folder,
    build_synthetic_folder,
    downgrade_kismet_side_to_v2,
    standard_kismet_scenario,
)

NAME = "kis"
CAP_NAME = "kis-20260919-00-00-00-1.kismet"
ENGINE_TABLES = (
    "ap_session",
    "client_session",
    "sighting",
    "probe",
    "gps_fix",
    "run",
    "source_file",
)


def _kismet_db(tmp_path):
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        tmp_path / "kfolder", NAME, devices=devices, packets=packets
    )
    cap = K.read_capture(folder / CAP_NAME)
    db = str(tmp_path / "p.db")
    con = sqlite3.connect(db)
    try:
        K.write_capture(con, cap, str(folder), NAME, tz_offset_min=-240)
        sid = con.execute("SELECT id FROM session").fetchone()[0]
    finally:
        con.close()
    return db, sid


def _counts(db, tables):
    con = sqlite3.connect(db)
    try:
        return {
            t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables
        }
    finally:
        con.close()


def _assert_empty(db):
    tables = K.DELETE_ORDER + ENGINE_TABLES + ("session", "ap", "client")
    got = _counts(db, tables)
    assert got == dict.fromkeys(tables, 0), got


def test_delete_session_rows_removes_every_kismet_row(tmp_path):
    db, sid = _kismet_db(tmp_path)
    assert _counts(db, K.DELETE_ORDER)["kismet_device"] > 0
    cli.delete_session_rows(db, [sid])
    _assert_empty(db)


def test_replace_session_removes_the_kismet_rows(tmp_path):
    db, sid = _kismet_db(tmp_path)
    cli.replace_session(db, sid)
    got = _counts(db, K.DELETE_ORDER)
    assert got == dict.fromkeys(K.DELETE_ORDER, 0)


def test_airodump_delete_never_creates_kismet_tables(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = str(tmp_path / "a.db")
    stats = engine.ingest_session(db, str(folder), "synth")
    con = sqlite3.connect(db)
    sid = con.execute("SELECT id FROM session").fetchone()[0]
    con.close()
    assert stats
    cli.delete_session_rows(db, [sid])
    con = sqlite3.connect(db)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'kismet_%'"
            )
        ]
    finally:
        con.close()
    assert names == []


def test_delete_order_covers_every_kismet_session_scoped_table(tmp_path):
    db, _sid = _kismet_db(tmp_path)
    con = sqlite3.connect(db)
    try:
        scoped = set()
        for (name,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kismet_%'"
        ).fetchall():
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})")]
            if "session_id" in cols:
                scoped.add(name)
    finally:
        con.close()
    assert scoped, "the DDL built no session-scoped kismet table: the census is vacuous"
    assert scoped == set(K.DELETE_ORDER)


def test_kismet_tables_are_not_in_the_engine_delete_order():
    assert not set(K.DELETE_ORDER) & set(cli.DELETE_ORDER)


def test_two_sessions_only_the_target_goes(tmp_path):
    db, sid = _kismet_db(tmp_path)
    # a second airodump session in the same database must survive the delete
    folder = build_synthetic_folder(tmp_path / "synth")
    engine.ingest_session(db, str(folder), "synth")
    cli.delete_session_rows(db, [sid])
    got = _counts(db, ("session",) + K.DELETE_ORDER)
    assert got["session"] == 1
    assert got["kismet_capture"] == 0
    with pytest.raises(AssertionError):
        _assert_empty(db)


# --- 25-01 (D-613 prerequisite): delete on a side schema that lacks a DELETE_ORDER table ---
# Plan 25-05 adds kismet_alert to K.DELETE_ORDER. A v2 database has no such table, and
# --replace deletes BEFORE the Kismet write migrates the side schema (RESEARCH Pitfall 1),
# so the delete must probe each table and never create one.

FUTURE_ORDER = ("kismet_device", "kismet_type_count", "kismet_alert", "kismet_capture")


def _schema_names(db):
    con = sqlite3.connect(db)
    try:
        # kismet_* only: the delete path's existing beacon ensure_schema (07.1) is not
        # this plan's concern, and the rule under test is "no kismet DDL on delete".
        return sorted(
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE 'kismet\\_%' ESCAPE '\\'"
            )
        )
    finally:
        con.close()


def test_delete_tolerates_a_side_schema_without_a_later_table(tmp_path, monkeypatch):
    db, sid = _kismet_db(tmp_path)
    downgrade_kismet_side_to_v2(db)  # plan 25-05: a real v2 side schema, no kismet_alert
    monkeypatch.setattr(K, "DELETE_ORDER", FUTURE_ORDER)
    names = _schema_names(db)
    assert "kismet_alert" not in names
    cli.delete_session_rows(db, [sid])
    assert _schema_names(db) == names  # no kismet DDL: nothing created, nothing dropped
    got = _counts(db, ("session", "kismet_device", "kismet_type_count", "kismet_capture"))
    assert got == dict.fromkeys(got, 0), got


def test_api_delete_tolerates_a_side_schema_without_a_later_table(tmp_path, monkeypatch):
    from tests.conftest import client_over

    db, sid = _kismet_db(tmp_path)
    downgrade_kismet_side_to_v2(db)  # plan 25-05: a real v2 side schema, no kismet_alert
    monkeypatch.setattr(K, "DELETE_ORDER", FUTURE_ORDER)
    names = _schema_names(db)
    with client_over(db, tmp_path / "client") as client:
        card = next(c for c in client.get("/sessions").json() if c["session_id"] == sid)
        r = client.post(
            "/sessions/delete",
            json={"sessions": [{"id": sid, "session_key": card["session_key"]}]},
        )
    assert r.status_code == 200, r.text
    assert "kismet_alert" not in _schema_names(db)
    assert _counts(db, ("session", "kismet_device", "kismet_capture")) == {
        "session": 0,
        "kismet_device": 0,
        "kismet_capture": 0,
    }
    assert _schema_names(db) == names
