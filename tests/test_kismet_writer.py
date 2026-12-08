"""Plan 23-04: write_capture on synthetic captures (tmp only, injected connection)."""

import os
import sqlite3

import pytest

import engine
import engine.kismet as K
from engine.ingest import parse_meta
from tests.conftest import (
    KISMET_SYNTH_T0,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture_folder,
    build_synthetic_folder,
    kismet_mac,
    standard_kismet_scenario,
)

NAME = "kis"
CAP_NAME = "kis-20260919-00-00-00-1.kismet"
KIS_TABLES = ("kismet_capture", "kismet_type_count", "kismet_device", "kismet_alert")


def _build(tmp_path, **kw):
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        tmp_path / "kfolder", NAME, devices=devices, packets=packets, **kw
    )
    return folder, K.read_capture(folder / CAP_NAME)


def _write(db, folder, capture, tz=-240):
    con = sqlite3.connect(db)
    try:
        return K.write_capture(con, capture, str(folder), NAME, tz_offset_min=tz)
    finally:
        con.close()


@pytest.fixture
def written(tmp_path):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "p.db")
    stats = _write(db, folder, cap)
    con = sqlite3.connect(db)
    yield {"folder": folder, "cap": cap, "db": db, "stats": stats, "con": con}
    con.close()


def _count(con, table):
    return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_standard_rows(written):
    con = written["con"]
    assert _count(con, "ap_session") == 5
    assert _count(con, "client_session") == 2
    assert _count(con, "sighting") == 6
    assert con.execute("SELECT DISTINCT pos_source FROM sighting").fetchall() == [
        ("native",)
    ]
    located = con.execute(
        "SELECT count(*) FROM ap_session WHERE est_method='native_peak'"
        " AND est_lat IS NOT NULL AND est_lon IS NOT NULL"
    ).fetchone()[0]
    assert located == 3
    assert (
        con.execute(
            "SELECT count(*) FROM ap_session WHERE est_method IS NULL"
            " AND est_lat IS NULL AND est_lon IS NULL"
        ).fetchone()[0]
        == 2
    )
    run = con.execute("SELECT run_key, is_stub FROM run").fetchall()
    assert run == [(CAP_NAME.removesuffix(".kismet"), 0)]
    assert _count(con, "gps_fix") == 3
    assert _count(con, "probe") == 1
    assert con.execute("SELECT has_track FROM session").fetchone()[0] == 1
    assert (
        con.execute("SELECT collector FROM session").fetchone()[0].startswith("kismet")
    )


def test_source_files(written):
    con = written["con"]
    rows = con.execute(
        "SELECT filename, kind, sha256, integrity, run_id FROM source_file"
    ).fetchall()
    assert len(rows) == 4
    by = {r[0]: r for r in rows}
    cap = by[CAP_NAME]
    assert cap[1] == "kismet"
    assert cap[2] == written["cap"].sha256
    assert cap[3] == "verified"
    assert cap[4] is not None
    for fn, r in by.items():
        if fn != CAP_NAME:
            assert r[2] is None
            assert r[4] is None
    assert {r[1] for r in rows} == {"kismet", "meta", "gpsjson", "sha256"}


def test_times_are_utc_and_tz_is_display_only(written):
    con = written["con"]
    assert con.execute("SELECT tz_offset_min FROM session").fetchone()[0] == -240
    firsts = {
        r[0] for r in con.execute("SELECT first_seen_utc FROM ap_session").fetchall()
    }
    assert firsts == {float(KISMET_SYNTH_T0)}
    lasts = {
        r[0] for r in con.execute("SELECT last_seen_utc FROM client_session").fetchall()
    }
    assert lasts == {float(KISMET_SYNTH_T0 + 100)}
    cap_times = sorted(s[2] for s in written["cap"].sightings)
    stored = sorted(r[0] for r in con.execute("SELECT t_utc FROM sighting").fetchall())
    assert stored == cap_times


def test_no_zero_zero_sighting(written):
    con = written["con"]
    assert (
        con.execute(
            "SELECT count(*) FROM sighting WHERE lat = 0.0 AND lon = 0.0"
        ).fetchone()[0]
        == 0
    )
    assert (
        con.execute("SELECT packets_no_position FROM kismet_capture").fetchone()[0] == 1
    )


def test_session_key_is_meta_session_id(written):
    folder = written["folder"]
    meta_path = next(
        os.path.join(folder, e)
        for e in sorted(os.listdir(folder))
        if e.endswith(".meta")
    )
    expect = parse_meta(meta_path)["session_id"]
    con = written["con"]
    key = con.execute("SELECT session_key FROM session").fetchone()[0]
    assert key == expect
    run_key = con.execute("SELECT run_key FROM run").fetchone()[0]
    assert key != run_key
    stamp = CAP_NAME[len(f"{NAME}-") : -len("-1.kismet")]
    assert key != stamp


def test_side_tables(written):
    con = written["con"]
    assert _count(con, "kismet_device") == 7
    assert con.execute("SELECT devices FROM kismet_capture").fetchone()[0] == 9
    assert con.execute("SELECT sum(devices) FROM kismet_type_count").fetchone()[0] == 9
    types = {
        r[0]: r[1]
        for r in con.execute("SELECT mac, kismet_type FROM kismet_device").fetchall()
    }
    assert types[kismet_mac(3)] == "Wi-Fi WDS AP"
    peaks = con.execute(
        "SELECT count(*) FROM kismet_device WHERE peak_lat IS NOT NULL"
    ).fetchone()[0]
    assert peaks == 4
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [
        (K.KISMET_SCHEMA_VERSION,)
    ]
    assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    client_bits = con.execute(
        "SELECT count(*) FROM kismet_device WHERE kind='client'"
        " AND crypt_bitfield IS NOT NULL"
    ).fetchone()[0]
    assert client_bits == 0
    assert con.execute(
        "SELECT side_version, alerts_read FROM kismet_capture"
    ).fetchall() == [(3, 1)]
    assert _count(con, "kismet_alert") == 0
    assert K.KISMET_SCHEMA_VERSION == 3


def test_native_position_is_peak(written):
    con = written["con"]
    row = con.execute(
        "SELECT est_lat, est_lon FROM ap_session WHERE bssid=?", (kismet_mac(1),)
    ).fetchone()
    assert row == (SYNTHETIC_LAT + 0.001, SYNTHETIC_LON + 0.001)


def test_atomic_rollback(tmp_path, monkeypatch):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "p.db")

    def boom(con):
        raise RuntimeError("injected")

    monkeypatch.setattr(K, "_create_kismet_schema", boom)
    con = sqlite3.connect(db)
    with pytest.raises(RuntimeError):
        K.write_capture(con, cap, str(folder), NAME, tz_offset_min=-240)
    for t in ("session", "ap_session", "client_session", "sighting", "run", "gps_fix"):
        assert _count(con, t) == 0, t
    existing = {
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    for t in KIS_TABLES:
        if t in existing:
            assert _count(con, t) == 0, t
    con.close()


def test_fault_on_kismet_device_insert_leaves_nothing(tmp_path):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "p.db")
    bad = cap.__class__(**{**cap.__dict__, "devices": cap.devices + ({"x": 1},)})
    con = sqlite3.connect(db)
    with pytest.raises(Exception):  # noqa: B017
        K.write_capture(con, bad, str(folder), NAME, tz_offset_min=-240)
    for t in ("session", "ap_session", "sighting", *KIS_TABLES):
        try:
            assert _count(con, t) == 0, t
        except sqlite3.OperationalError:
            pass  # table never created: also nothing left behind
    con.close()


def test_schema_version_mismatch_refused(tmp_path):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "p.db")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE kismet_schema (version INTEGER NOT NULL)")
    con.execute("INSERT INTO kismet_schema VALUES (99)")
    con.commit()
    with pytest.raises(K.KismetSchemaError):
        K.write_capture(con, cap, str(folder), NAME, tz_offset_min=0)
    assert _count(con, "session") == 0
    con.close()


def test_fault_on_the_alert_insert_leaves_nothing(tmp_path):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "p.db")
    bad = cap.__class__(**{**cap.__dict__, "alerts": ({"t": 1.0},)})
    con = sqlite3.connect(db)
    with pytest.raises(Exception):  # noqa: B017
        K.write_capture(con, bad, str(folder), NAME, tz_offset_min=-240)
    for t in ("session", "ap_session", "sighting", *KIS_TABLES):
        try:
            assert _count(con, t) == 0, t
        except sqlite3.OperationalError:
            pass
    con.close()


def test_bare_capture_without_meta_or_track(tmp_path):
    folder, cap = _build(tmp_path, meta=False, manifest=False)
    for e in os.listdir(folder):
        if e.endswith(".gpsjson"):
            os.remove(os.path.join(folder, e))
    db = str(tmp_path / "p.db")
    _write(db, folder, cap)
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT session_key, has_track, collector FROM session"
    ).fetchone() == (
        NAME,
        0,
        "kismet",
    )
    assert _count(con, "gps_fix") == 0
    con.close()


# ---------------------------------------------------------------------------
# Task 2: engine-shaped stats and interpolation immunity
# ---------------------------------------------------------------------------

DB_WIDE = (
    "locally_admin_aps",
    "top_vendors",
    "vendor_resolved",
    "vendor_locally_admin",
    "vendor_unresolved",
    "vendor_total",
)


def _engine_db_wide(db):
    con = sqlite3.connect(db)
    unk = con.execute(
        "SELECT sum(manufacturer IS NULL),sum(manufacturer LIKE 'Locally%'),count(*) FROM ap"
    ).fetchone()
    out = {
        "locally_admin_aps": con.execute(
            "SELECT count(*) FROM ap WHERE locally_admin=1"
        ).fetchone()[0],
        "top_vendors": dict(
            con.execute(
                "SELECT manufacturer,count(*) c FROM ap WHERE manufacturer IS NOT NULL"
                " AND manufacturer NOT LIKE 'Locally%' GROUP BY manufacturer"
                " ORDER BY c DESC LIMIT 8"
            ).fetchall()
        ),
        "vendor_resolved": unk[2] - (unk[0] or 0) - (unk[1] or 0),
        "vendor_locally_admin": unk[1] or 0,
        "vendor_unresolved": unk[0] or 0,
        "vendor_total": unk[2],
    }
    con.close()
    return out


def test_stats_keys_equal_the_engine(written, tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    other = engine.ingest_session(str(tmp_path / "other.db"), str(folder), "synth")
    assert set(written["stats"]) == set(other)


def test_db_wide_keys_use_engine_sql(tmp_path):
    folder, cap = _build(tmp_path)
    db = str(tmp_path / "both.db")
    air = build_synthetic_folder(tmp_path / "synth")
    engine.ingest_session(db, str(air), "synth")
    stats = _write(db, folder, cap)
    expect = _engine_db_wide(db)
    for key in DB_WIDE:
        assert stats[key] == expect[key], key
    assert stats["vendor_total"] > 5  # both sessions are counted


def test_stats_values_standard_scenario(written):
    s = written["stats"]
    assert s["sightings"] == 6
    assert s["positioned_track"] == 0
    assert s["pct_track"] == 0.0
    assert s["ap_estimates"] == 3
    assert s["runs"] == 1
    assert s["stub_runs"] == 0
    assert s["files"] == 4
    assert s["files_verified"] == 3
    assert s["files_mismatch"] == 0
    assert s["aps"] == 5
    assert s["clients"] == 2
    assert s["clients_with_probes"] == 1
    assert s["gps_fixes"] == 3


def _snapshot(db, sid):
    con = sqlite3.connect(db)
    ap = con.execute(
        "SELECT bssid, est_lat, est_lon, est_method FROM ap_session"
        " WHERE session_id=? ORDER BY bssid",
        (sid,),
    ).fetchall()
    sg = con.execute(
        "SELECT * FROM sighting WHERE session_id=? ORDER BY id", (sid,)
    ).fetchall()
    con.close()
    return ap, sg


def test_interpolation_cannot_touch_kismet_rows(tmp_path):
    from engine.interpolate import MAX_GAP_S, MAX_IMPLIED_MPH, STRAIGHT_RATIO

    t0 = KISMET_SYNTH_T0
    gap = [
        (t0, SYNTHETIC_LAT, SYNTHETIC_LON, 5.0),
        (t0 + 30, SYNTHETIC_LAT + 0.001, SYNTHETIC_LON + 0.001, 5.0),
    ]
    folder, cap = _build(tmp_path, gps_fixes=gap)
    db = str(tmp_path / "both.db")
    stats = _write(db, folder, cap)
    sid = stats["session_id"]
    before = _snapshot(db, sid)
    assert before[1]

    air = build_synthetic_folder(tmp_path / "synth")
    engine.ingest_session(db, str(air), "synth")
    engine.interpolate_positions(db, MAX_GAP_S, MAX_IMPLIED_MPH, STRAIGHT_RATIO)

    assert _snapshot(db, sid) == before


def test_gps_fix_speed_is_the_track_value(tmp_path):
    t0 = KISMET_SYNTH_T0
    folder, cap = _build(
        tmp_path,
        gps_fixes=[(t0 + k, SYNTHETIC_LAT, SYNTHETIC_LON, 7.25) for k in range(3)],
    )
    db = str(tmp_path / "p.db")
    _write(db, folder, cap)
    con = sqlite3.connect(db)
    assert {r[0] for r in con.execute("SELECT speed_ms FROM gps_fix")} == {7.25}
    con.close()


def test_no_track_position_used(tmp_path):
    t0 = KISMET_SYNTH_T0
    far = [(t0 + k, 10.0, 10.0, 1.0) for k in range(40)]
    folder, cap = _build(tmp_path, gps_fixes=far)
    db = str(tmp_path / "p.db")
    _write(db, folder, cap)
    con = sqlite3.connect(db)
    fixes = {(r[0], r[1]) for r in con.execute("SELECT lat, lon FROM gps_fix")}
    assert fixes == {(10.0, 10.0)}
    rows = con.execute("SELECT lat, lon FROM sighting").fetchall()
    assert rows
    assert not any(r in fixes for r in rows)
    assert sorted(rows) == sorted((s[4], s[5]) for s in cap.sightings)
    con.close()
