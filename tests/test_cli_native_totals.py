"""BE-WR-06: ``cli.database_native_totals`` opens a hostile database path correctly.

The function runs after an ingest has committed. It used to build a raw
``file:{db}?mode=ro`` URI, so a ``--db`` / ``$PROWL_DB`` path holding ``#``, ``?`` or
``%XX`` was misparsed: it opened another file or raised ``OperationalError``, and a
successful ingest ended in an error exit with no report. The fix is the module's own
``pathlib.Path(db).resolve().as_uri() + "?mode=ro"`` pattern. No MAC literal here; the
sightings reuse conftest's synthetic addresses.
"""

import hashlib
import os

from conftest import (
    SYNTHETIC_BSSIDS,
    _blank_database,
    _insert_sighting,
    _seed_session_and_run,
    build_synthetic_folder,
    run_prowl,
)

import cli

# A directory name holding every URI metacharacter the raw form misparsed.
HOSTILE_DIR = "a#b?c%41"


def _hostile_db(tmp_path):
    parent = tmp_path / "h"
    hostile = parent / HOSTILE_DIR
    hostile.mkdir(parents=True)
    return parent, hostile / "prowl.db"


def _tree(root):
    return sorted(
        os.path.relpath(os.path.join(d, f), root)
        for d, _, files in os.walk(root)
        for f in files
    )


def test_native_totals_reads_a_hostile_path(tmp_path):
    parent, db = _hostile_db(tmp_path)
    con = _blank_database(db)
    try:
        sid, rid = _seed_session_and_run(con, "synth-20260101-000000")
        sources = ("native", "track", "none")
        for i, (mac, src) in enumerate(zip(SYNTHETIC_BSSIDS, sources, strict=True)):
            fix_lat = 38.0
            fix_lon = -98.0
            lat, lon, err = (fix_lat, fix_lon, 5.0) if src != "none" else (None, None, None)
            _insert_sighting(con, sid, rid, mac, 1700000000 + i, src, lat, lon, err)
        con.commit()
    finally:
        con.close()
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    tree = _tree(parent)

    assert cli.database_native_totals(str(db)) == (1, 33.3)

    # Read-only: the bytes are unchanged and nothing appears anywhere under the parent
    # (a misparsed URI would have created the truncated path's file beside the dir).
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest
    assert _tree(parent) == tree == [os.path.join(HOSTILE_DIR, "prowl.db")]


def test_airodump_ingest_into_a_hostile_path_reports(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    _, db = _hostile_db(tmp_path)
    res = run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    assert "OperationalError" not in res["stderr"]
    assert res["stdout"].strip(), "the ingest report is missing"
    assert db.exists()
