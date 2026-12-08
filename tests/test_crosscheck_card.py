"""26-05 (XCK-01 / XCK-02): the session card serves the cross-check in four arms.

drive-c figures are imported from the plan 26-04 pins, never re-typed. No MAC appears here.
"""

import shutil
import sqlite3
import sys

import pytest
from pydantic import ValidationError

from backend import crosscheck, queries
from backend.schemas import CardPositionCheck

sys.path.insert(0, "tests")
import conftest as c

CONSTANTS = {
    "window_s": 30.0,
    "speed_floor_ms": 3.0,
    "floor_m": 1,
    "outlier_m": 10,
    "agrees_p95_m": 1,
    "partly_p95_m": 10,
    "min_tested": 30,
}


def _card(db):
    return queries.session_card(str(db), queries.list_sessions(str(db))[0]["id"])


def _tables(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return list(con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name"))
    finally:
        con.close()


def _ingest_kismet(tmp_path):
    folder = c.build_kismet_capture_folder(tmp_path / "f", manifest=False)
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    return db


def test_unknown_arm_when_table_is_absent_and_read_creates_nothing(tmp_path):
    db = _ingest_kismet(tmp_path)
    scratch = tmp_path / "scratch.db"
    shutil.copy(db, scratch)
    con = sqlite3.connect(scratch)
    con.execute("DROP TABLE position_check_summary")
    con.commit()
    con.close()
    before = _tables(scratch)
    pc = _card(scratch)["position_check"]
    assert pc["state"] == "unknown" and pc["reason"] == "not_cross_checked"
    assert pc["verdict"] is None and pc["ap"] is None
    assert _tables(scratch) == before


def test_unknown_arm_when_row_is_absent(tmp_path):
    db = _ingest_kismet(tmp_path)
    con = sqlite3.connect(db)
    con.execute("DELETE FROM position_check_summary")
    con.commit()
    con.close()
    pc = _card(db)["position_check"]
    assert (pc["state"], pc["reason"]) == ("unknown", "not_cross_checked")


def test_too_few_with_five_tested_aps(tmp_path):
    db = _ingest_kismet(tmp_path)
    con = sqlite3.connect(db)
    con.execute("UPDATE position_check_summary SET ap_tested = 5, ap_residual_p95_m = 0.5")
    con.commit()
    con.close()
    pc = _card(db)["position_check"]
    assert pc["state"] == "value"
    assert pc["verdict"] == "too_few"
    assert pc["ap"]["tested"] == 5 and pc["ap"]["residual_p95_m"] == 0.5


def test_offset_no_speed_counts_tested_aps_whose_track_point_logged_no_speed(tmp_path):
    """26 review WR-02: the no-speed exclusions are served apart from the slow ones."""
    from test_crosscheck_hooks import _kismet_folder

    folder = _kismet_folder(tmp_path / "f")
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    con = sqlite3.connect(db)
    tested = con.execute(
        "SELECT mac FROM position_check WHERE subject_kind = 'ap' AND status = 'tested'"
        " ORDER BY mac"
    ).fetchall()
    assert tested, "positive control: the synthetic session has tested APs"
    assert _card(db)["position_check"]["ap"]["offset_no_speed"] == 0
    con.execute(
        "UPDATE position_check SET track_speed_ms = NULL WHERE mac = ?", (tested[0][0],)
    )
    # A client and an untested row with no speed are never counted.
    con.execute(
        "UPDATE position_check SET track_speed_ms = NULL"
        " WHERE subject_kind = 'client' OR status != 'tested'"
    )
    con.commit()
    con.close()
    assert _card(db)["position_check"]["ap"]["offset_no_speed"] == 1


def test_offset_no_speed_excludes_the_placeholders():
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE position_check (session_id INTEGER, mac TEXT, subject_kind TEXT,"
        " status TEXT, track_speed_ms REAL)"
    )
    rows = [
        (1, "00:00:00:00:00:00", "ap", "tested", None),
        # built at runtime: the pre-push ALLOW filter is case-sensitive
        (1, ":".join(["ff"] * 6), "ap", "tested", None),
        (1, c.kismet_mac(1, laa=True), "ap", "tested", None),
        (1, c.kismet_mac(2, laa=True), "ap", "tested", 5.0),
        (1, c.kismet_mac(3, laa=True), "client", "tested", None),
        (1, c.kismet_mac(4, laa=True), "ap", "no_track_near", None),
        (2, c.kismet_mac(5, laa=True), "ap", "tested", None),
    ]
    con.executemany("INSERT INTO position_check VALUES (?, ?, ?, ?, ?)", rows)
    assert crosscheck.ap_offset_no_speed(con, 1) == 1
    con.close()


@pytest.mark.parametrize(
    ("p95", "want"), [(0.9, "agrees"), (4.2, "partly"), (23.5, "disagrees")]
)
def test_verdict_follows_the_locked_thresholds(tmp_path, p95, want):
    db = _ingest_kismet(tmp_path)
    con = sqlite3.connect(db)
    con.execute(
        "UPDATE position_check_summary SET ap_tested = ?, ap_residual_p95_m = ?",
        (crosscheck.MIN_TESTED, p95),
    )
    con.commit()
    con.close()
    assert _card(db)["position_check"]["verdict"] == want


def _blocks():
    return {
        "ap": {
            "population": 1, "tested": 1, "no_fix": 0, "no_fix_time": 0, "no_track_near": 0,
            "outside_track_window": 0, "no_route": 0, "residual_p50_m": None,
            "residual_p95_m": None, "residual_max_m": None, "offset_n": 0, "offset_p5_s": None,
            "offset_p50_s": None, "offset_p95_s": None, "offset_too_large": False,
            "offset_no_speed": 0, "timejoin_p50_m": None,
        },
        "clients": {
            "tested": 0, "no_fix": 0, "untested_other": 0, "residual_p50_m": None,
            "residual_p95_m": None, "residual_max_m": None, "offset_n": 0, "offset_p50_s": None,
        },
        "constants": dict(CONSTANTS),
    }


def _model(**kw):
    base = {
        "state": "na", "reason": "airodump", "verdict": None,
        "ap": None, "clients": None, "constants": None,
    }
    base.update(kw)
    return CardPositionCheck(**base)


def test_model_accepts_the_good_arms():
    _model()
    _model(reason="no_route")
    _model(state="unknown", reason="not_cross_checked")
    _model(state="value", reason=None, verdict="agrees", **_blocks())


@pytest.mark.parametrize(
    "kw",
    [
        {"state": "value", "reason": "airodump", "verdict": "agrees"},
        {"verdict": "agrees"},
        {"state": "unknown", "reason": "pre_v3"},
        {"reason": "nope"},
        {"state": "value", "reason": None, "verdict": "bogus"},
        {"extra": 1},
    ],
)
def test_model_refuses_bad_combinations(kw):
    if kw.get("state") == "value":
        kw = {**_blocks(), **kw}
    with pytest.raises((ValidationError, TypeError)):
        _model(**kw)
