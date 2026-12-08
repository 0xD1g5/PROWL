"""23-11 / KIS-11: the CLI, the folder route and the upload route write identical rows.

The real drive-c capture is evidence: the CLI reads it in place, the folder route
reaches it through symlinks in a tmp capture root, the upload route posts its bytes from
memory. Every route is followed by assert_evidence_untouched and a listing comparison.
Assertion messages name the table and the count difference only, never row contents, and
no MAC literal is written in this file.
"""

import json
import pathlib
import shutil
import sqlite3

from conftest import (
    STAGING_DIRNAME,
    build_client,
    build_kismet_capture_folder,
    build_kismet_folder,
    run_prowl,
    standard_kismet_scenario,
)

TABLES = (
    "session",
    "run",
    "source_file",
    "gps_fix",
    "ap",
    "ap_session",
    "client",
    "client_session",
    "probe",
    "sighting",
    "kismet_capture",
    "kismet_type_count",
    "kismet_device",
)
DROP = {
    "session": {"id", "ingested_utc"},
    "sighting": {"id"},
}
NOTHING_WRITTEN = "nothing was written to the database"


def _rank_map(con, table):
    return {
        row[0]: i
        for i, row in enumerate(con.execute(f"SELECT id FROM {table} ORDER BY id"), 1)
    }


def _snapshot(db):
    """{table: sorted list of normalised row tuples}; ids replaced by 1-based rank."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        ranks = {t: _rank_map(con, t) for t in ("session", "run")}
        out = {}
        for table in TABLES:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            keep = [c for c in cols if c not in DROP.get(table, ())]
            if not keep:
                out[table] = []
                continue
            rows = con.execute(
                f"SELECT {', '.join(keep)} FROM {table}"
            ).fetchall()
            norm = []
            for row in rows:
                row = list(row)
                for i, col in enumerate(keep):
                    if col == "session_id" and table != "session":
                        row[i] = ranks["session"].get(row[i], row[i])
                    elif col == "run_id":
                        row[i] = ranks["run"].get(row[i], row[i])
                    elif col == "id" and table in ("session", "run"):
                        row[i] = ranks[table].get(row[i], row[i])
                norm.append(tuple(row))
            out[table] = sorted(norm, key=repr)
        return out
    finally:
        con.close()


def _assert_same(a, b, label):
    for table in TABLES:
        assert len(a[table]) == len(b[table]), (
            f"{label}: table {table} row count differs by "
            f"{len(a[table]) - len(b[table])}"
        )
        assert a[table] == b[table], f"{label}: table {table} rows differ"


def _upload_parts(src):
    return [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(pathlib.Path(src).iterdir())
        if p.is_file() and not p.name.startswith(".")
    ]


def _server_db(client):
    return pathlib.Path(client.app.state.db_path)


def _staging_empty(client):
    staging = pathlib.Path(client.app.state.capture_root) / STAGING_DIRNAME
    return not staging.exists() or not list(staging.iterdir())


def _blocks(payload):
    kismet = dict(payload["kismet"])
    session = {
        k: v for k, v in payload.get("session", {}).items() if k != "session_id"
    }
    return kismet, session


# --- Task 2: synthetic parity -------------------------------------------------


def _scenario_folder(dest, name="kis", stamp="20260919-000000"):
    devices, packets = standard_kismet_scenario()
    return build_kismet_capture_folder(
        dest, name, stamp=stamp, devices=devices, packets=packets
    )


def _cli(folder, db, tmp_path):
    return run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)


def _sessions(db):
    path = pathlib.Path(db)
    if not path.exists():
        return 0
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        try:
            return con.execute("SELECT COUNT(*) FROM session").fetchone()[0]
        except sqlite3.OperationalError:
            return 0
    finally:
        con.close()


def _error_text(payload):
    return str(payload.get("error", ""))


def test_refusal_parity_header_only(tmp_path):
    folder = build_kismet_folder(tmp_path / "src" / "hdr", "hdr")
    cli_db = tmp_path / "cli.db"
    res = _cli(folder, cli_db, tmp_path)
    assert res["returncode"] == 2, res["stderr"]
    assert NOTHING_WRITTEN in res["stderr"]
    assert "has no devices table" in res["stderr"]
    assert _sessions(cli_db) == 0

    with build_client(tmp_path / "folder") as client:
        root = pathlib.Path(client.app.state.capture_root)
        linked = build_kismet_folder(root / "hdr", "hdr")
        response = client.post("/ingest", data={"name": "hdr", "folder": str(linked)})
        assert response.status_code == 400, response.text
        folder_err = _error_text(response.json())
        assert _sessions(_server_db(client)) == 0

    with build_client(tmp_path / "upload") as client:
        response = client.post(
            "/ingest", data={"name": "hdr"}, files=_upload_parts(folder)
        )
        assert response.status_code == 400, response.text
        upload_err = _error_text(response.json())
        assert _sessions(_server_db(client)) == 0
        assert _staging_empty(client)

    for text in (folder_err, upload_err):
        assert NOTHING_WRITTEN in text
        assert "has no devices table" in text
    assert folder_err == upload_err


def test_duplicate_parity(tmp_path):
    first = _scenario_folder(tmp_path / "first", "kisa")
    seed = tmp_path / "seed.db"
    assert _cli(first, seed, tmp_path)["returncode"] == 0
    twin = _scenario_folder(tmp_path / "twin", "kisb", "20261016-000000")
    kismet_src = next(pathlib.Path(first).glob("*.kismet"))
    shutil.copyfile(kismet_src, next(pathlib.Path(twin).glob("*.kismet")))

    cli_db = tmp_path / "cli.db"
    shutil.copyfile(seed, cli_db)
    res = _cli(twin, cli_db, tmp_path)
    assert res["returncode"] == 2, res["stderr"]
    assert "kisa-20260919-000000" in res["stderr"]
    assert _sessions(cli_db) == 1

    existing = {}
    for route in ("folder", "upload"):
        work = tmp_path / route
        work.mkdir()
        shutil.copyfile(seed, work / "api.db")
        with build_client(work) as client:
            if route == "folder":
                root = pathlib.Path(client.app.state.capture_root)
                linked = _scenario_folder(root / "kisb", "kisb", "20261016-000000")
                shutil.copyfile(kismet_src, next(linked.glob("*.kismet")))
                response = client.post(
                    "/ingest", data={"name": "kisb", "folder": str(linked)}
                )
            else:
                response = client.post(
                    "/ingest", data={"name": "kisb"}, files=_upload_parts(twin)
                )
            assert response.status_code == 409, response.text
            body = response.json()
            existing[route] = body["session_key"]
            assert "same .kismet content" in body["error"]
            assert _sessions(_server_db(client)) == 1
    assert existing["folder"] == existing["upload"] == "kisa-20260919-000000"


def test_synthetic_rows_identical_on_three_routes(tmp_path):
    folder = _scenario_folder(tmp_path / "src" / "kis", "kis")
    cli_db = tmp_path / "cli.db"
    res = _cli(folder, cli_db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]

    with build_client(tmp_path / "folder") as client:
        root = pathlib.Path(client.app.state.capture_root)
        linked = _scenario_folder(root / "kis", "kis")
        response = client.post("/ingest", data={"name": "kis", "folder": str(linked)})
        assert response.status_code == 200, response.text
        folder_json = response.json()
        folder_db = tmp_path / "folder.db"
        shutil.copyfile(_server_db(client), folder_db)

    with build_client(tmp_path / "upload") as client:
        response = client.post(
            "/ingest", data={"name": "kis"}, files=_upload_parts(folder)
        )
        assert response.status_code == 200, response.text
        upload_json = response.json()
        upload_db = tmp_path / "upload.db"
        shutil.copyfile(_server_db(client), upload_db)

    cli_snap = _snapshot(cli_db)
    assert cli_snap["kismet_device"], "the standard scenario must write devices"
    _assert_same(cli_snap, _snapshot(folder_db), "synthetic cli vs folder")
    _assert_same(cli_snap, _snapshot(upload_db), "synthetic cli vs upload")
    cli_k, cli_s = _blocks(json.loads(json.dumps(res["json"])))
    for payload in (folder_json, upload_json):
        k, s = _blocks(payload)
        assert k == cli_k and s == cli_s
