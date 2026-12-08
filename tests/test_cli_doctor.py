"""KIS-12 / D-549 / D-551: ``prowl doctor`` lists empty Kismet sessions v1.1 created."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys

import pytest
from conftest import build_kismet_folder, build_synthetic_folder, run_prowl

import cli
import engine


def _plant(tmp_path, name="kis"):
    db = tmp_path / "p.db"
    engine.ingest_session(str(db), str(build_kismet_folder(tmp_path / "k", name)), name)
    return db


def _sql(db, statement, params=()):
    con = sqlite3.connect(db)
    try:
        con.execute(statement, params)
        con.commit()
    finally:
        con.close()


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_doctor_lists_a_planted_phantom(tmp_path):
    db = _plant(tmp_path)
    res = run_prowl("doctor", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    out = res["stdout"]
    con = sqlite3.connect(db)
    key = con.execute("SELECT session_key FROM session").fetchone()[0]
    fname = con.execute("SELECT filename FROM source_file").fetchone()[0]
    con.close()
    assert "kis" in out and key in out and fname in out
    assert "--replace" in out and "Delete" in out
    assert (
        "To re-ingest it, run `prowl ingest <folder> --db <db> --replace` on its capture"
        " folder; PROWL snapshots the database first." in out
    )
    assert "Once Kismet ingest ships" not in out


def test_doctor_json_shape(tmp_path):
    db = _plant(tmp_path)
    res = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    data = json.loads(res["stdout"])
    assert data["db"] == os.path.realpath(db)
    (item,) = data["kismet_phantoms"]
    assert isinstance(item["session_id"], int)
    assert set(item) == {"session_id", "session_key", "name", "label", "files"}
    assert item["label"] is None
    assert any(f.endswith(".kismet") for f in item["files"])


def test_doctor_clean_db_lists_none(tmp_path):
    db = tmp_path / "c.db"
    engine.ingest_session(str(db), str(build_synthetic_folder(tmp_path / "s", "syn")), "syn")
    res = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert json.loads(res["stdout"])["kismet_phantoms"] == []
    res = run_prowl("doctor", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0
    assert "no empty Kismet sessions" in res["stdout"]


def test_doctor_session_with_runs_not_listed(tmp_path):
    db = tmp_path / "r.db"
    engine.ingest_session(str(db), str(build_synthetic_folder(tmp_path / "s", "syn")), "syn")
    con = sqlite3.connect(db)
    sid = con.execute("SELECT id FROM session").fetchone()[0]
    assert con.execute("SELECT count(*) FROM run WHERE session_id=?", (sid,)).fetchone()[0]
    con.execute(
        "INSERT INTO source_file (session_id, filename, kind) VALUES (?, ?, 'other')",
        (sid, "x-1.kismet"),
    )
    con.commit()
    con.close()
    res = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert json.loads(res["stdout"])["kismet_phantoms"] == []


def test_doctor_lists_phantom_whatever_its_kind(tmp_path):
    db = _plant(tmp_path)
    _sql(db, "UPDATE source_file SET kind = 'kismet' WHERE filename LIKE '%.kismet'")
    res = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    (item,) = json.loads(res["stdout"])["kismet_phantoms"]
    assert any(f.endswith(".kismet") for f in item["files"])
    res = run_prowl("doctor", "--db", db, cwd=tmp_path, timeout=60)
    assert ".kismet" in res["stdout"]


@pytest.mark.parametrize("suffix", [".KISMET", ".Kismet"])
def test_doctor_lists_a_case_variant_phantom(tmp_path, suffix):
    # WR-01: the frozen engine records an upper-case .kismet as an empty session too.
    variant = "kc-20260919-00-00-00-1" + suffix
    folder = build_kismet_folder(tmp_path / "k", "kc", tool=None, kismet_filename=variant)
    db = tmp_path / "p.db"
    engine.ingest_session(str(db), str(folder), "kc")
    res = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    (item,) = json.loads(res["stdout"])["kismet_phantoms"]
    assert item["files"] == [variant]


def test_doctor_shows_name_and_label_escaped(tmp_path):
    db = _plant(tmp_path)
    esc, rlo = chr(0x1B), chr(0x202E)
    name, label = f"bad{esc}name", f"lab{rlo}el"
    con = sqlite3.connect(db)
    key = con.execute("SELECT session_key FROM session").fetchone()[0]
    con.execute("UPDATE session SET name = ?", (name,))
    con.execute(
        "CREATE TABLE IF NOT EXISTS session_label (session_key TEXT PRIMARY KEY, label TEXT)"
    )
    con.execute("INSERT INTO session_label (session_key, label) VALUES (?, ?)", (key, label))
    con.commit()
    con.close()
    res = run_prowl("doctor", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    out = res["stdout"]
    assert cli.escape_capture(name) in out and cli.escape_capture(label) in out
    assert esc not in out and rlo not in out


def test_doctor_missing_db_exits_2_and_creates_nothing(tmp_path):
    absent = tmp_path / "absent.db"
    res = run_prowl("doctor", "--db", absent, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 2
    assert not absent.exists()


def test_doctor_not_a_prowl_db_exits_2(tmp_path):
    text = tmp_path / "t.db"
    text.write_text("this is not sqlite, just text\n" * 20)
    empty = tmp_path / "e.db"
    empty.write_bytes(b"")
    before = (_sha(text), _sha(empty))
    for p in (text, empty):
        res = run_prowl("doctor", "--db", p, cwd=tmp_path, timeout=60)
        assert res["returncode"] == 2, res["stderr"]
    assert (_sha(text), _sha(empty)) == before


def test_doctor_does_not_silently_exit_zero(tmp_path):
    res = run_prowl("doctor", "--db", tmp_path / "absent.db", cwd=tmp_path, timeout=60)
    assert res["returncode"] != 0


def test_doctor_leaves_the_db_unchanged(tmp_path):
    db = _plant(tmp_path)
    before_files = set(os.listdir(tmp_path))
    before = _sha(db)
    for extra in ((), ("--json",)):
        res = run_prowl("doctor", "--db", db, *extra, cwd=tmp_path, timeout=60)
        assert res["returncode"] == 0, res["stderr"]
    assert _sha(db) == before
    assert set(os.listdir(tmp_path)) == before_files


_LEAVE_WAL_FRAMES = """
import os, sqlite3, sys
con = sqlite3.connect(sys.argv[1])
con.execute("PRAGMA journal_mode=WAL")
con.execute("PRAGMA wal_autocheckpoint=0")
con.execute("CREATE TABLE IF NOT EXISTS wr02_probe (x INTEGER)")
con.execute("INSERT INTO wr02_probe VALUES (1)")
con.commit()
os._exit(0)  # no close, so nothing checkpoints the frames into the main file
"""


def test_doctor_leaves_a_wal_db_unchanged(tmp_path):
    # WR-02: a read-write connect checkpoints a WAL database's frames on close.
    db = _plant(tmp_path)
    subprocess.run([sys.executable, "-c", _LEAVE_WAL_FRAMES, str(db)], check=True)
    wal = tmp_path / "p.db-wal"
    assert wal.exists() and wal.stat().st_size > 0, "the WAL frames were not left behind"
    before = (_sha(db), _sha(wal))
    before_files = set(os.listdir(tmp_path))
    for extra in ((), ("--json",)):
        res = run_prowl("doctor", "--db", db, *extra, cwd=tmp_path, timeout=60)
        assert res["returncode"] == 0, res["stderr"]
    assert (_sha(db), _sha(wal)) == before
    assert set(os.listdir(tmp_path)) == before_files


def test_readonly_schema_check_creates_no_file(tmp_path):
    # WR-02: the read-only path must never create a database, even past the exists check.
    absent = tmp_path / "absent.db"
    cli.check_schema_version(str(absent), readonly=True)
    assert not absent.exists()
