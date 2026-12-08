"""22-05: the collector gate end to end on the CLI and the folder route.

D-540 / D-545: a refused Kismet folder writes nothing, even under --replace. The real
drive-c capture is evidence: the CLI is pointed at it directly (read-only), the
folder route reaches it through symlinks in a tmp capture root, and both are followed
by assert_evidence_untouched. Hostile text is built with chr() so no raw control
codepoint is typed in this file.
"""

import hashlib
import json
import pathlib
import random
import sqlite3

import pytest
from conftest import (
    build_client,
    build_kismet_db,
    build_kismet_folder,
    build_synthetic_folder,
    run_prowl,
)

import engine
import prowl_collectors
from backend.capture_text import escape_capture

NOTHING_WRITTEN = "nothing was written to the database"
HOSTILE = "2025" + chr(0x1B) + chr(0x202E)


def _file_sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def _session_rows(db):
    path = pathlib.Path(db)
    if not path.exists():
        return 0
    con = sqlite3.connect(path)
    try:
        present = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='session'"
        ).fetchone()
        if not present:
            return 0
        return con.execute("SELECT COUNT(*) FROM session").fetchone()[0]
    finally:
        con.close()


def _mixed_folder(dest):
    folder = build_synthetic_folder(dest, name="mix")
    build_kismet_db(folder / "mix-20260919-00-00-00-1.kismet")
    return folder


def _tool_folder(dest):
    return build_kismet_folder(dest, "tl", tool="airodump")


def _case_folder(dest):
    # WR-01: an upper-case suffix and no tool= line, the shape that used to exit 0.
    return build_kismet_folder(
        dest, "kc", tool=None, kismet_filename="kc-20260919-00-00-00-1.KISMET"
    )


def _post(client, folder, name):
    return client.post("/ingest", data={"name": name, "folder": str(folder)})


# --- CLI ---------------------------------------------------------------------


def test_replace_on_kismet_folder_changes_nothing(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", "kis")
    db = tmp_path / "work" / "p.db"
    db.parent.mkdir()
    engine.ingest_session(str(db), str(folder), "kis")
    assert _session_rows(db) == 1
    digest = _file_sha(db)
    listing = sorted(p.name for p in db.parent.iterdir())

    res = run_prowl(
        "ingest", folder, "--db", db, "--replace", cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 2, res["stderr"]
    assert NOTHING_WRITTEN in res["stderr"]
    assert "has no devices table" in res["stderr"]
    assert _file_sha(db) == digest
    assert _session_rows(db) == 1, "the phantom row must survive a refused --replace"
    assert sorted(p.name for p in db.parent.iterdir()) == listing
    assert not [p for p in db.parent.iterdir() if ".prowl-bak-" in p.name]


@pytest.mark.parametrize(
    "build", [_mixed_folder, _tool_folder, _case_folder], ids=["mixed", "tool", "case"]
)
def test_mixed_and_tool_refused_on_cli(tmp_path, build):
    folder = build(tmp_path / "f")
    db = tmp_path / "x.db"
    res = run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 2, res["stderr"]
    assert NOTHING_WRITTEN in res["stderr"]
    assert not db.exists()


def test_cli_hostile_kismet_version_escaped(tmp_path):
    folder = build_kismet_folder(tmp_path / "h", "hos", kismet_version=HOSTILE)
    escaped = escape_capture(HOSTILE)
    db = tmp_path / "h.db"
    res = run_prowl("ingest", folder, "--db", db, cwd=tmp_path, timeout=120)
    assert res["returncode"] == 2
    assert "has no devices table" in res["stderr"]
    assert escaped in res["stderr"]
    assert chr(0x1B) not in res["stderr"] and chr(0x202E) not in res["stderr"]

    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 2
    assert chr(0x1B) not in res["stdout"] and chr(0x202E) not in res["stdout"]
    payload = json.loads(res["stdout"].strip().splitlines()[-1])
    assert escaped in payload["error"]
    assert not db.exists()


# --- folder route -----------------------------------------------------------


def test_folder_route_corrupt_body_is_400_not_500(tmp_path):
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = root / "corrupt"
        folder.mkdir()
        body_bytes = prowl_collectors.SQLITE_MAGIC + random.Random(22).randbytes(8192)
        (folder / "cor-20260919-00-00-00-1.kismet").write_bytes(body_bytes)
        response = _post(client, folder, "cor")
        assert response.status_code == 400, response.text
        assert response.json()["operand"] == "collector"


def test_folder_route_hostile_kismet_version_escaped(tmp_path):
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = build_kismet_folder(root / "hos", "hos", kismet_version=HOSTILE)
        response = _post(client, folder, "hos")
        assert response.status_code == 400, response.text
        assert response.json()["operand"] == "collector"
        assert chr(0x1B) not in response.text and chr(0x202E) not in response.text
        assert escape_capture(HOSTILE) in response.json()["error"]


@pytest.mark.parametrize(
    "build", [_mixed_folder, _tool_folder, _case_folder], ids=["mixed", "tool", "case"]
)
def test_folder_route_mixed_and_tool_refused(tmp_path, build):
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = build(root / "f")
        name = {_mixed_folder: "mix", _tool_folder: "tl", _case_folder: "kc"}[build]
        response = _post(client, folder, name)
        assert response.status_code == 400, response.text
        assert response.json()["operand"] == "collector"
        assert _session_rows(client.app.state.db_path) == 0


def test_folder_route_mixed_refused(tmp_path):
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _mixed_folder(root / "m")
        response = _post(client, folder, "mix")
        assert response.status_code == 400
        assert response.json()["operand"] == "collector"
