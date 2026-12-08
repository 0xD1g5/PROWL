"""26-06 (XCK-03): every native position carries a radius derived from its cross-check.

drive-c figures are read from the database, never re-typed. No MAC literal appears here;
addresses come from ``c.kismet_mac`` or from the database. Plan 26-06 supersedes D-571's
"no radius" for native positions; D-61 (a track-placed AP has none) is unchanged.
"""

import math
import sqlite3
import sys

import pytest

from backend import crosscheck, field_state, queries
from engine.interpolate import hav

sys.path.insert(0, "tests")
import conftest as c

T0 = c.KISMET_SYNTH_T0
LAT, LON = c.SYNTHETIC_LAT, c.SYNTHETIC_LON
DPM_E = 1e-4 / hav(LAT, LON, LAT, LON + 1e-4)  # degrees of lon per metre east
DPM_N = 1e-4 / hav(LAT, LON, LAT + 1e-4, LON)  # degrees of lat per metre north


def _open(db):
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True)


def _sid(con):
    return con.execute("SELECT id FROM session ORDER BY id LIMIT 1").fetchone()[0]


def _ingest(tmp_path, devices, track):
    folder = c.build_kismet_capture_folder(
        tmp_path / "f", manifest=False, devices=devices, gps_fixes=track
    )
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    return db


def _ap(i, t, north_m=0.0, east_m=None):
    east = 10.0 * (t - T0) if east_m is None else east_m
    peak = (LAT + north_m * DPM_N, LON + east * DPM_E, 3, t)
    return c.kismet_device(
        c.kismet_mac(i), "Wi-Fi AP", first_time=T0, last_time=T0 + 300, peak=peak
    )


def _gap_track():
    # One fix a second at 10 m/s east, with a 72 s hole (t0+40 .. t0+111): a peak inside it
    # has no fix within the 30 s window.
    return [
        (T0 + k, LAT, LON + 10.0 * k * DPM_E, 10.0)
        for k in list(range(40)) + list(range(112, 200))
    ]


@pytest.fixture(scope="module")
def gap_db(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("radius_gap")
    devices = [_ap(i, T0 + (i % 30), north_m=3.0) for i in range(1, 32)]  # 31 tested, 3 m off
    devices.append(_ap(40, T0 + 75, east_m=750.0))  # in the hole: no_track_near
    devices.append(_ap(41, T0 + 5, north_m=13.2))  # one tested 13.2 m north
    return {"db": _ingest(tmp_path, devices, _gap_track()), "gap": c.kismet_mac(40),
            "far": c.kismet_mac(41), "near": c.kismet_mac(1)}


@pytest.fixture(scope="module")
def untested_db(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("radius_untested")
    # Both peaks are minutes after the last fix: outside the track window, none tested.
    devices = [_ap(1, T0 + 400, east_m=0.0), _ap(2, T0 + 500, east_m=5.0)]
    track = [(T0 + k, LAT, LON + 10.0 * k * DPM_E, 10.0) for k in range(60)]
    return {"db": _ingest(tmp_path, devices, track), "mac": c.kismet_mac(1)}


def test_untested_ap_reads_session_p95(gap_db):
    con = _open(gap_db["db"])
    try:
        sid = _sid(con)
        summary = crosscheck.read_summary(con, sid)
        p95 = summary["ap_residual_p95_m"]
        assert 2.5 < p95 < 3.5
        got = queries._native_radius_state(con, sid, gap_db["gap"])
        assert got["err_basis"] == field_state.value("session_p95")
        assert got["crosscheck_reason"] == "no_track_near"
        assert got["err_m"] == max(1, p95)
        assert got["radius_source_m"] == p95
    finally:
        con.close()


def test_tested_ap_radius_is_unceiled_residual(gap_db):
    con = _open(gap_db["db"])
    try:
        sid = _sid(con)
        got = queries._native_radius_state(con, sid, gap_db["far"])
        assert got["err_basis"] == field_state.value("tested")
        assert abs(got["err_m"] - 13.2) < 0.05
        assert got["err_m"] != math.ceil(got["err_m"])
        assert got["radius_source_m"] == got["err_m"]
    finally:
        con.close()


def test_all_untested_session_reads_floor_untested(untested_db):
    con = _open(untested_db["db"])
    try:
        sid = _sid(con)
        assert crosscheck.read_summary(con, sid)["ap_tested"] == 0
        got = queries._native_radius_state(con, sid, untested_db["mac"])
        assert got["err_m"] == 1
        assert got["err_basis"] == field_state.value("floor_untested")
        assert got["crosscheck_reason"] == "outside_track_window"
        assert got["radius_source_m"] is None
    finally:
        con.close()


def test_database_without_side_tables_reads_unknown_and_creates_nothing(gap_db, tmp_path):
    db = tmp_path / "bare.db"
    src = sqlite3.connect(gap_db["db"])
    dst = sqlite3.connect(db)
    src.backup(dst)
    src.close()
    with dst:
        for t in ("position_check", "position_check_summary", "crosscheck_schema"):
            dst.execute("DROP TABLE IF EXISTS " + t)
    dst.close()
    con = _open(db)
    try:
        sid = _sid(con)
        before = con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        got = queries._native_radius_state(con, sid, gap_db["near"])
        assert got["err_m"] is None
        assert got["err_basis"] == field_state.unknown("not_cross_checked")
        assert queries._native_radius_map(con, sid) == {}
        assert queries.err_for_estimate(con, sid, gap_db["near"], "native_peak", 1.0, 2.0) is None
        after = con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        assert before == after
    finally:
        con.close()


def test_strongest_sighting_issues_no_query():
    class Boom:
        def execute(self, *a, **k):
            raise AssertionError("query issued")

    assert queries.err_for_estimate(Boom(), 1, "x", "strongest_sighting", 1.0, 2.0) is None


# --- API: the table and the detail serve the radius with its basis ------------------------


def _walk(c, path):
    out, offset = [], 0
    while True:
        r = c.get(path, params={"limit": 200, "offset": offset})
        assert r.status_code == 200, r.status_code
        body = r.json()
        out.extend(body["rows"])
        offset += 200
        if offset >= body["total"]:
            return out


def test_gap_table_serves_session_p95_with_reason(gap_db, tmp_path):
    con = _open(gap_db["db"])
    try:
        sid = _sid(con)
        p95 = crosscheck.read_summary(con, sid)["ap_residual_p95_m"]
    finally:
        con.close()
    with c.client_over(gap_db["db"], tmp_path) as client:
        rows = {r["bssid"]: r for r in _walk(client, f"/sessions/{sid}/networks")}
    gap = rows[gap_db["gap"]]
    assert gap["err_basis"] == field_state.value("session_p95")
    assert gap["crosscheck_reason"] == "no_track_near"
    assert gap["err_m"] == max(1, p95) and gap["radius_source_m"] == p95
    far = rows[gap_db["far"]]
    assert far["err_basis"] == field_state.value("tested")
    assert abs(far["err_m"] - 13.2) < 0.05


def test_database_without_side_tables_serves_unknown_basis(gap_db, tmp_path):
    # 34 APs: one page.
    db = tmp_path / "bare.db"
    src = sqlite3.connect(gap_db["db"])
    dst = sqlite3.connect(db)
    src.backup(dst)
    src.close()
    with dst:
        for t in ("position_check", "position_check_summary", "crosscheck_schema"):
            dst.execute("DROP TABLE IF EXISTS " + t)
    dst.close()
    con = _open(db)
    try:
        sid = _sid(con)
    finally:
        con.close()
    # Straight to the read model: the app's startup backfill would rebuild the side tables.
    rows = queries.networks_page(str(db), sid, limit=queries.MAX_PAGE_SIZE, offset=0)["rows"]
    native = [r for r in rows if r["est_method"] == "native_peak" and r["est_lat"] is not None]
    assert native
    for r in native:
        assert r["err_m"] is None
        assert r["err_basis"] == field_state.unknown("not_cross_checked")


def test_error_basis_state_refuses_out_of_vocabulary_values():
    from pydantic import ValidationError

    from backend.schemas import ErrBasisState

    ErrBasisState(**field_state.value("interpolation"))
    ErrBasisState(**field_state.value("floor_no_route"))
    ErrBasisState(**field_state.unknown("not_cross_checked"))
    ErrBasisState(**field_state.na("kismet"))
    for bad in (
        {"state": "value", "value": "made_up", "reason": None},
        {"state": "unknown", "value": None, "reason": "pre_v3"},
        {"state": "na", "value": None, "reason": "not_a_collector"},
        {"state": "value", "value": None, "reason": None},
    ):
        with pytest.raises(ValidationError):
            ErrBasisState(**bad)
