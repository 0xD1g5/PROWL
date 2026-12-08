"""NAT-01 / D-572: a native Kismet position gets a point-plus-tolerance geo verdict.

The native arm in ``queries._geo_classifier.decide`` sits BEFORE the has_track gate
(D-559: a native position never comes from the track, so it needs no track). Messages
print counts only.
"""

import sqlite3
import sys

import pytest

from backend import queries

sys.path.insert(0, "tests")
import conftest as c


def _rows(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        sid = con.execute("SELECT id FROM session ORDER BY id LIMIT 1").fetchone()[0]
        aps = con.execute(
            "SELECT bssid, est_lat, est_lon, est_method FROM ap_session"
            " WHERE session_id = ?",
            (sid,),
        ).fetchall()
        verdict = queries._geo_classifier(con, sid)
        got = [(a, verdict(*a)) for a in aps]
    finally:
        con.close()
    return got


@pytest.fixture
def no_route_db(tmp_path):
    t0 = c.KISMET_SYNTH_T0
    devs = [
        c.kismet_device(
            c.kismet_mac(1),
            "Wi-Fi AP",
            first_time=t0,
            last_time=t0 + 100,
            peak=(c.SYNTHETIC_LAT, c.SYNTHETIC_LON, 3, t0),
        ),
        c.kismet_device(
            c.kismet_mac(2), "Wi-Fi AP", first_time=t0, last_time=t0 + 100
        ),
    ]
    folder = c.build_kismet_capture_folder(
        tmp_path / "f", devices=devs, gps_fixes=[], manifest=False
    )
    for p in folder.glob("*.gpsjson"):
        p.unlink()
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    return db


def test_no_route_kismet_session_gets_real_native_verdict(no_route_db):
    con = sqlite3.connect(f"file:{no_route_db}?mode=ro", uri=True)
    try:
        assert con.execute("SELECT has_track FROM session").fetchone()[0] == 0
    finally:
        con.close()
    got = _rows(no_route_db)
    native = [v for a, v in got if a[3] == "native_peak"]
    unplaced = [v for a, v in got if a[1] is None]
    assert len(native) == 1 and len(unplaced) == 1
    assert native[0]["kind"] != "unknown"
    assert unplaced[0]["kind"] == "unknown"
    # D-602: a Kismet device's unplaced cause never depends on the route.
    assert unplaced[0]["cause"] in ("not_placed", "never_sighted")
    assert unplaced[0]["cause"] != "no_track"


def test_routed_kismet_session_unplaced_row_stays_not_placed(tmp_path):
    t0 = c.KISMET_SYNTH_T0
    devs = [
        c.kismet_device(
            c.kismet_mac(1),
            "Wi-Fi AP",
            first_time=t0,
            last_time=t0 + 100,
            peak=(c.SYNTHETIC_LAT, c.SYNTHETIC_LON, 3, t0),
        ),
        c.kismet_device(
            c.kismet_mac(2), "Wi-Fi AP", first_time=t0, last_time=t0 + 100
        ),
    ]
    folder = c.build_kismet_capture_folder(tmp_path / "f", devices=devs)
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    got = _rows(db)
    unplaced = [v for a, v in got if a[1] is None]
    assert len(unplaced) == 1
    assert unplaced[0]["cause"] in ("not_placed", "never_sighted")


def test_err_for_estimate_strongest_sighting_issues_no_query():
    # D-61 holds: a track-placed AP has no radius and no query is issued. (Plan 26-06
    # replaced the native half of this test: a native AP now reads its radius, below.)
    class Boom:
        def execute(self, *a, **k):
            raise AssertionError("query issued")

    assert queries.err_for_estimate(Boom(), 1, "x", "strongest_sighting", 1.0, 2.0) is None


def test_err_for_estimate_native_without_side_table_is_none_and_creates_none():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE session (id INTEGER PRIMARY KEY, has_track INTEGER)")
    before = con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    assert queries.err_for_estimate(con, 1, "x", "native_peak", 1.0, 2.0) is None
    after = con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    assert before == after


def test_airodump_session_without_track_still_no_track():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE session (id INTEGER PRIMARY KEY, has_track INTEGER)")
    con.execute(
        "CREATE TABLE sighting (session_id INT, mac TEXT, kind TEXT, pos_source TEXT,"
        " lat REAL, lon REAL, pos_err_m REAL)"
    )
    con.execute("INSERT INTO session VALUES (1, 0)")
    con.execute("INSERT INTO sighting VALUES (1, 'x', 'ap', NULL, NULL, NULL, NULL)")
    verdict = queries._geo_classifier(con, 1)
    assert verdict("x", None, None, None)["cause"] == "no_track"
    assert verdict("y", None, None, None)["cause"] == "no_track"
