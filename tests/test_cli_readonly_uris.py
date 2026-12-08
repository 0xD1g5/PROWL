"""Folded todo 2026-10-18 (raw SQLite URI): read-only opens quote a hostile --db path.

``cli._present_caps`` and ``prowl_beacons.resolve_backfill_anchors`` used to build a
raw ``file:{abspath}?mode=ro`` URI, so a path holding ``#``, ``?`` or ``%XX`` was
misparsed by SQLite. They now use the module's ``pathlib.Path(db).resolve().as_uri()``
pattern (BE-WR-06 precedent). No MAC literal here.
"""

import hashlib
import os
import shutil

from conftest import _blank_database, _seed_session_and_run

import cli
import prowl_beacons

HOSTILE_DIR = "a#b?c%41"
CAP_BYTES = b"x" * 4096


def _tree(root):
    return sorted(
        os.path.relpath(os.path.join(d, f), root)
        for d, _, files in os.walk(root)
        for f in files
    )


def _build(tmp_path):
    """A one-session database with one catalogued cap, under a hostile directory."""
    parent = tmp_path / "h"
    hostile = parent / HOSTILE_DIR
    hostile.mkdir(parents=True)
    db = hostile / "prowl.db"
    con = _blank_database(db)
    try:
        sid, rid = _seed_session_and_run(con, "synth-20260101-000000")
        con.execute(
            "INSERT INTO source_file (session_id, run_id, filename, kind, bytes, integrity)"
            " VALUES (?, ?, 'synth-01.cap', 'cap', 4096, 'verified')",
            (sid, rid),
        )
        # A stored hash anchors the cap, so the anchor resolution returns a real
        # result (not a refusal) on both the hostile and the plain path.
        con.execute(
            "CREATE TABLE beacon_file (session_id INTEGER NOT NULL, filename TEXT NOT NULL,"
            " sha256 TEXT)"
        )
        con.execute(
            "INSERT INTO beacon_file (session_id, filename, sha256) VALUES (?, 'synth-01.cap', ?)",
            (sid, hashlib.sha256(CAP_BYTES).hexdigest()),
        )
        con.commit()
    finally:
        con.close()
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "synth-01.cap").write_bytes(CAP_BYTES)
    plain = tmp_path / "plain" / "prowl.db"
    plain.parent.mkdir()
    shutil.copyfile(db, plain)
    return parent, db, plain, folder, sid


def _assert_untouched(parent, db, digest, tree):
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest
    assert _tree(parent) == tree == [os.path.join(HOSTILE_DIR, "prowl.db")]


def test_present_caps_reads_a_hostile_path(tmp_path):
    parent, db, plain, folder, sid = _build(tmp_path)
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    tree = _tree(parent)
    got = cli._present_caps(str(db), str(folder), sid)
    assert got == cli._present_caps(str(plain), str(folder), sid) == 1
    _assert_untouched(parent, db, digest, tree)


def test_resolve_backfill_anchors_reads_a_hostile_path(tmp_path):
    parent, db, plain, folder, sid = _build(tmp_path)
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    tree = _tree(parent)
    got = prowl_beacons.resolve_backfill_anchors(str(db), str(folder), sid)
    assert got == prowl_beacons.resolve_backfill_anchors(str(plain), str(folder), sid)
    assert got["anchors"] == {"synth-01.cap": "stored_sha256"}
    _assert_untouched(parent, db, digest, tree)
