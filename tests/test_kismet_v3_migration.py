"""Plan 25-05: the v3 Kismet side schema and its in-place v2 migration.

D-613: KISMET_SCHEMA_VERSION is 3 and v2 is still accepted. A v2 database is read
without a write (D-588, read-only) and migrated inside the ingest's own transaction
on the next Kismet write. D-614: v2 rows keep NULL in every new column, which means
"unknown", never false or zero.

Every capture is synthetic and built under tmp_path; no MAC literal is written.
"""

import hashlib
import os
import pathlib
import sqlite3

import pytest

import cli
import engine.kismet as K
from tests.conftest import (
    KISMET_SYNTH_T0,
    KISMET_V3_CAPTURE_COLUMNS,
    KISMET_V3_DEVICE_COLUMNS,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture_folder,
    client_over,
    downgrade_kismet_side_to_v2,
    kismet_alert_row,
    kismet_device,
    kismet_mac,
    run_prowl,
    standard_kismet_scenario,
    write_kismet_v2_side_schema,
)

T0 = KISMET_SYNTH_T0
NAME = "kis"


def _folder(dest, name, stamp, *, alerts=(), omit_tables=(), boxed=False):
    devices, packets = standard_kismet_scenario()
    if boxed:
        devices = [*devices, _boxed_ap()]
    return build_kismet_capture_folder(
        dest,
        name,
        stamp=stamp,
        devices=devices,
        packets=packets,
        alerts=alerts,
        omit_tables=omit_tables,
    )


def _boxed_ap():
    return kismet_device(
        kismet_mac(40),
        "Wi-Fi AP",
        first_time=T0,
        last_time=T0 + 50,
        peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, T0),
        box=(SYNTHETIC_LAT, SYNTHETIC_LON, SYNTHETIC_LAT + 0.01, SYNTHETIC_LON + 0.01),
        ssid_records=[
            {"ssid": "N", "last_time": T0, "mfp_required": 1, "mfp_supported": 1}
        ],
    )


def _alerts():
    return [
        kismet_alert_row(
            t=T0 + 1.5,
            header="ROOTUSER",
            alert_class="SYSTEM",
            source_mac=":".join(["00"] * 6),
            dest_mac=":".join(["00"] * 6),
        ),
        kismet_alert_row(
            t=T0 + 9.25,
            header="NOCLIENTMFP",
            alert_class="SPOOF",
            source_mac=kismet_mac(71),
            dest_mac=kismet_mac(72),
        ),
    ]


def _write(db, folder, name=NAME):
    cap_path = next(pathlib.Path(folder).glob("*.kismet"))
    cap = K.read_capture(cap_path)
    con = sqlite3.connect(str(db))
    try:
        return K.write_capture(con, cap, str(folder), name, tz_offset_min=-240)
    finally:
        con.close()


def _info(con, table):
    return [tuple(r) for r in con.execute(f"PRAGMA table_info({table})")]


def _names(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def _tables(con):
    return {
        r[0]
        for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


@pytest.fixture
def v3_db(tmp_path):
    db = tmp_path / "v3.db"
    _write(db, _folder(tmp_path / "a", "kisa", "20260919-000000", alerts=_alerts()), "kisa")
    return db


@pytest.fixture
def v2_db(tmp_path):
    """A v2 database holding one real pre-v3 Kismet session."""
    db = tmp_path / "v2.db"
    _write(db, _folder(tmp_path / "a", "kisa", "20260919-000000", alerts=_alerts()), "kisa")
    downgrade_kismet_side_to_v2(db)
    return db


def test_version_constants():
    assert K.KISMET_SCHEMA_VERSION == 3
    assert K.ACCEPTED_SCHEMA_VERSIONS == (2, 3)
    assert K.DELETE_ORDER == (
        "kismet_device",
        "kismet_type_count",
        "kismet_alert",
        "kismet_capture",
    )


def test_fresh_ingest_creates_v3(tmp_path):
    db = tmp_path / "f.db"
    _write(db, _folder(tmp_path / "a", "kisa", "20260919-000000", alerts=_alerts(), boxed=True), "kisa")
    con = sqlite3.connect(db)
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
    assert "kismet_alert" in _tables(con)
    assert _names(con, "kismet_device")[-6:] == list(KISMET_V3_DEVICE_COLUMNS)
    assert _names(con, "kismet_capture")[-2:] == list(KISMET_V3_CAPTURE_COLUMNS)
    assert con.execute("SELECT side_version, alerts_read FROM kismet_capture").fetchall() == [(3, 1)]
    rows = con.execute(
        "SELECT seq, t, header, alert_class, source_mac, dest_mac FROM kismet_alert"
        " ORDER BY seq"
    ).fetchall()
    assert rows == [
        (0, T0 + 1.5, "ROOTUSER", "SYSTEM", None, None),
        (1, T0 + 9.25, "NOCLIENTMFP", "SPOOF", kismet_mac(71), kismet_mac(72)),
    ]
    got = con.execute(
        "SELECT mfp_required, mfp_supported, box_min_lat, box_min_lon, box_max_lat,"
        " box_max_lon FROM kismet_device WHERE mac = ?",
        (kismet_mac(40),),
    ).fetchone()
    assert got == (
        1,
        1,
        SYNTHETIC_LAT,
        SYNTHETIC_LON,
        SYNTHETIC_LAT + 0.01,
        SYNTHETIC_LON + 0.01,
    )
    con.close()


def test_capture_without_alerts_table_records_alerts_read_zero(tmp_path):
    db = tmp_path / "n.db"
    _write(db, _folder(tmp_path / "a", "kisa", "20260919-000000", omit_tables=("alerts",)), "kisa")
    con = sqlite3.connect(db)
    assert con.execute("SELECT side_version, alerts_read FROM kismet_capture").fetchall() == [(3, 0)]
    assert con.execute("SELECT count(*) FROM kismet_alert").fetchone()[0] == 0
    con.close()


def test_downgrade_helper_matches_the_frozen_v2_shape(tmp_path, v3_db):
    downgrade_kismet_side_to_v2(v3_db)
    a = sqlite3.connect(v3_db)
    b = sqlite3.connect(tmp_path / "helper.db")
    write_kismet_v2_side_schema(b)
    b.commit()
    for table in ("kismet_device", "kismet_capture", "kismet_type_count"):
        assert _info(a, table) == _info(b, table), table
    assert "kismet_alert" not in _tables(a)
    assert a.execute("SELECT version FROM kismet_schema").fetchall() == [(2,)]
    a.close()
    b.close()


def test_v2_accepted_read_only(tmp_path, v2_db):
    before = _sha(v2_db)
    con = sqlite3.connect(v2_db)
    assert K.kismet_schema_problem(con) is None
    con.close()
    assert K.check_kismet_schema(str(v2_db)) is None
    assert _sha(v2_db) == before
    for suffix in ("-wal", "-shm", "-journal"):
        assert not os.path.lexists(str(v2_db) + suffix)


@pytest.mark.parametrize(
    "versions, refused",
    [([1], True), ([4], True), ([99], True), ([2, 3], True), ([2], False), ([3], False)],
)
def test_version_rule(tmp_path, versions, refused):
    con = sqlite3.connect(tmp_path / "r.db")
    con.execute("CREATE TABLE kismet_schema (version INTEGER NOT NULL)")
    con.executemany("INSERT INTO kismet_schema VALUES (?)", [(v,) for v in versions])
    assert (K.kismet_schema_problem(con) is not None) is refused
    con.close()


def test_empty_stamp_rules(tmp_path):
    con = sqlite3.connect(tmp_path / "e.db")
    con.execute("CREATE TABLE kismet_schema (version INTEGER NOT NULL)")
    con.execute("CREATE TABLE kismet_capture (session_id INTEGER)")
    assert K.kismet_schema_problem(con) is None  # empty stamp, empty capture table
    con.execute("INSERT INTO kismet_capture VALUES (1)")
    assert K.kismet_schema_problem(con) is not None
    con.close()


def test_v2_migrated_in_place_on_the_next_write(tmp_path, v2_db):
    _write(v2_db, _folder(tmp_path / "b", "kisb", "20261016-000000", alerts=_alerts(), boxed=True), "kisb")
    con = sqlite3.connect(v2_db)
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
    assert _names(con, "kismet_device")[-6:] == list(KISMET_V3_DEVICE_COLUMNS)
    assert "kismet_alert" in _tables(con)
    old, new = [
        r[0] for r in con.execute("SELECT id FROM session ORDER BY id")
    ]
    nulls = " AND ".join(f"{c} IS NULL" for c in KISMET_V3_DEVICE_COLUMNS)
    assert con.execute(
        f"SELECT count(*) FROM kismet_device WHERE session_id = ? AND NOT ({nulls})",
        (old,),
    ).fetchone()[0] == 0
    assert con.execute(
        "SELECT side_version, alerts_read FROM kismet_capture WHERE session_id = ?",
        (old,),
    ).fetchone() == (None, None)
    assert con.execute(
        "SELECT side_version, alerts_read FROM kismet_capture WHERE session_id = ?",
        (new,),
    ).fetchone() == (3, 1)
    assert con.execute(
        "SELECT count(*) FROM kismet_alert WHERE session_id = ?", (old,)
    ).fetchone()[0] == 0
    assert con.execute(
        "SELECT count(*) FROM kismet_alert WHERE session_id = ?", (new,)
    ).fetchone()[0] == 2
    con.close()


def test_migration_is_atomic(tmp_path, v2_db):
    con = sqlite3.connect(v2_db)
    con.execute(
        "CREATE TRIGGER boom BEFORE INSERT ON kismet_capture"
        " BEGIN SELECT RAISE(ABORT, 'injected'); END"
    )
    con.commit()
    sessions = con.execute("SELECT count(*) FROM session").fetchone()[0]
    con.close()
    folder = _folder(tmp_path / "b", "kisb", "20261016-000000", alerts=_alerts())
    cap = K.read_capture(next(pathlib.Path(folder).glob("*.kismet")))
    con = sqlite3.connect(v2_db)
    with pytest.raises(sqlite3.DatabaseError):
        K.write_capture(con, cap, str(folder), "kisb", tz_offset_min=-240)
    con.close()
    con = sqlite3.connect(v2_db)
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(2,)]
    for col in (*KISMET_V3_DEVICE_COLUMNS,):
        assert col not in _names(con, "kismet_device")
    for col in KISMET_V3_CAPTURE_COLUMNS:
        assert col not in _names(con, "kismet_capture")
    assert "kismet_alert" not in _tables(con)
    assert con.execute("SELECT count(*) FROM session").fetchone()[0] == sessions
    con.close()


def test_v3_migration_equivalence_of_fresh_and_migrated(tmp_path, v2_db, v3_db):
    _write(v2_db, _folder(tmp_path / "b", "kisb", "20261016-000000", alerts=_alerts()), "kisb")
    a = sqlite3.connect(v3_db)
    b = sqlite3.connect(v2_db)
    for table in ("kismet_device", "kismet_capture", "kismet_alert", "kismet_type_count"):
        assert _info(a, table) == _info(b, table), table
    a.close()
    b.close()


def test_v2_replace_end_to_end(tmp_path):
    folder = _folder(tmp_path / "k", "kis", "20260919-000000", alerts=_alerts())
    db = tmp_path / "d.db"
    res = run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    downgrade_kismet_side_to_v2(db)
    res = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    con = sqlite3.connect(db)
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
    assert con.execute("SELECT count(*) FROM session").fetchone()[0] == 1
    assert con.execute("SELECT side_version FROM kismet_capture").fetchall() == [(3,)]
    assert con.execute("SELECT count(*) FROM kismet_alert").fetchone()[0] == 2
    con.close()


def test_api_delete_on_a_v2_database(tmp_path, v2_db):
    con = sqlite3.connect(v2_db)
    sid = con.execute("SELECT id FROM session").fetchone()[0]
    con.close()
    with client_over(v2_db, tmp_path / "client") as client:
        card = next(c for c in client.get("/sessions").json() if c["session_id"] == sid)
        r = client.post(
            "/sessions/delete",
            json={"sessions": [{"id": sid, "session_key": card["session_key"]}]},
        )
    assert r.status_code == 200, r.text
    con = sqlite3.connect(v2_db)
    assert con.execute("SELECT count(*) FROM kismet_capture").fetchone()[0] == 0
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(2,)]
    con.close()


def test_delete_order_is_a_literal_that_cli_uses():
    assert "kismet_alert" in K.DELETE_ORDER
    assert cli.kismet_engine.DELETE_ORDER is K.DELETE_ORDER
