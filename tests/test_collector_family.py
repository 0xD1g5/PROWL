"""BE-WR-03: the collector family; a stray .kismet on an airodump session with runs stays airodump.

D-604 (operator 2026-10-18): a session is 'kismet' exactly when a source_file name ends
in .kismet (any case) AND (that row's kind is 'kismet' OR the session has zero run rows).
Every DB lives in tmp_path. Messages print counts and keys only.
"""

import sqlite3
import sys

import pytest

sys.path.insert(0, "tests")
import conftest as c

import cli
import engine
import prowl_collectors
from backend import geo, queries

# --- the predicate truth table --------------------------------------------------------

_NAMES = ["a-01.kismet", "A-01.KISMET", "a-01.kismet.netxml", "a-01_kismet.netxml"]


@pytest.mark.parametrize("name", _NAMES)
@pytest.mark.parametrize("kind", ["kismet", "other"])
@pytest.mark.parametrize("has_run", [True, False])
def test_is_kismet_session_file_truth_table(name, kind, has_run):
    suffix = name.lower().endswith(".kismet")
    want = suffix and (kind == "kismet" or not has_run)
    assert prowl_collectors.is_kismet_session_file(name, kind, has_run) is want


def test_is_kismet_session_file_none_name():
    assert prowl_collectors.is_kismet_session_file(None, "kismet", False) is False


# --- the stray shape: a v1.1 airodump session with runs and a stray .kismet ------------


def _stray(folder_builder, tmp_path, name):
    folder = folder_builder(tmp_path / name, name)
    db = str(tmp_path / f"{name}.db")
    engine.ingest_session(db, str(folder), name)
    con = sqlite3.connect(db)
    try:
        sid, key = con.execute("SELECT id, session_key FROM session").fetchone()
        runs = con.execute("SELECT count(*) FROM run WHERE session_id = ?", (sid,)).fetchone()[0]
        assert runs > 0, runs
        con.execute(
            "INSERT INTO source_file (session_id, run_id, filename, kind, bytes, sha256)"
            " VALUES (?, NULL, ?, 'other', 1, NULL)",
            (sid, f"{name}-01.kismet"),
        )
        con.commit()
    finally:
        con.close()
    return db, sid, key


@pytest.fixture
def stray(tmp_path):
    return _stray(c.build_synthetic_folder, tmp_path, "synth")


@pytest.fixture
def stray_trackless(tmp_path):
    return _stray(c.build_session_folder_without_track, tmp_path, "notrack")


def test_stray_session_families_airodump(stray):
    db, sid, _key = stray
    assert queries.session_families(db)[sid] == "airodump"


def test_stray_cli_session_collector_airodump(stray):
    db, sid, _key = stray
    assert cli.session_collector(db, sid) == "airodump"


def test_stray_card_airodump_with_restarts(stray):
    db, sid, _key = stray
    con = sqlite3.connect(db)
    try:
        stored = con.execute(
            "SELECT airodump_restarts FROM session WHERE id = ?", (sid,)
        ).fetchone()[0]
        metas = con.execute(
            "SELECT count(*) FROM source_file WHERE session_id = ? AND kind = 'meta'", (sid,)
        ).fetchone()[0]
    finally:
        con.close()
    assert metas > 0, metas
    assert stored is not None
    card = queries.session_card(db, sid)
    assert card["collector_kind"] == "airodump"
    assert card["airodump_restarts"] == stored


def test_stray_compare_collector_kind_airodump(stray):
    db, _sid, key = stray
    rows = queries.compare_sessions(db, [key])
    assert len(rows) == 1, len(rows)
    assert [r["collector_kind"] for r in rows] == ["airodump"]


def test_stray_trackless_unplaced_cause_is_no_track(stray_trackless):
    db, sid, _key = stray_trackless
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        assert con.execute("SELECT has_track FROM session WHERE id = ?", (sid,)).fetchone()[0] == 0
        bssids = [
            r[0]
            for r in con.execute("SELECT bssid FROM ap_session WHERE session_id = ?", (sid,))
        ]
        assert len(bssids) > 0, len(bssids)
        verdict = queries._geo_classifier(con, sid)
        got = [verdict(b, None, None, None) for b in bssids]
    finally:
        con.close()
    bad = [v for v in got if v != geo.unknown("no_track")]
    assert not bad, len(bad)


# --- controls: real Kismet sessions still read kismet ---------------------------------


def test_phantom_control_reads_kismet(tmp_path):
    db = str(tmp_path / "ph.db")
    sid = c.seed_kismet_phantom(db, "P-01.KISMET", 1, "ph-key")
    assert queries.session_families(db)[sid] == "kismet"
    assert cli.session_collector(db, sid) == "kismet"


def test_v20_kismet_control_reads_kismet(tmp_path):
    devices, packets = c.standard_kismet_scenario()
    folder = c.build_kismet_capture_folder(
        tmp_path / "kis", "kis", devices=devices, packets=packets
    )
    db = str(tmp_path / "kis.db")
    res = c.run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["returncode"]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        (sid,) = con.execute("SELECT id FROM session").fetchone()
    finally:
        con.close()
    assert queries.session_families(db)[sid] == "kismet"
    assert cli.session_collector(db, sid) == "kismet"
