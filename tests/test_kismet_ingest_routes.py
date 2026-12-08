"""23-06: a synthetic Kismet folder ingests identically on the CLI, folder route, upload route.

KIS-11 is structural: both entry functions call one reader (prowl_collectors.read_kismet),
one wrapper (cli.ingest_kismet_session) and one report builder (cli.kismet_report_block).
These tests drive the standard synthetic scenario (9 devices, 5 APs, 2 clients, 6
sightings) through each entry point and compare the kismet block.
"""

import json
import pathlib
import sqlite3

import codescan
from conftest import (
    STAGING_DIRNAME,
    STANDARD_KISMET_EXPECTED,
    build_client,
    build_kismet_capture_folder,
    build_synthetic_folder,
    run_prowl,
    standard_kismet_scenario,
)


def _folder(dest, name="kis"):
    devices, packets = standard_kismet_scenario()
    return build_kismet_capture_folder(dest, name, devices=devices, packets=packets)


def _cli_json(folder, db, tmp_path):
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    return json.loads(res["stdout"].strip().splitlines()[-1]), res


def test_cli_ingests_synthetic_kismet_folder(tmp_path):
    folder = _folder(tmp_path / "f")
    payload, _ = _cli_json(folder, tmp_path / "k.db", tmp_path)
    s = payload["session"]
    assert (s["aps"], s["clients"], s["sightings"]) == (5, 2, 6)
    assert s["track"] == 0
    assert s["none"] == 0
    assert payload["kismet"]["devices"] == STANDARD_KISMET_EXPECTED["devices"]
    assert payload["kismet"]["not_ingested"] == 2
    assert payload["beacons"] is None
    con = sqlite3.connect(tmp_path / "k.db")
    try:
        sources = {r[0] for r in con.execute("SELECT DISTINCT pos_source FROM sighting")}
    finally:
        con.close()
    assert sources == {"native"}


def test_cli_human_output_discloses_and_does_not_rewalk(tmp_path):
    folder = _folder(tmp_path / "f")
    res = run_prowl("ingest", folder, "--db", tmp_path / "k.db", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    assert "not ingested:" in res["stdout"]
    assert "interpolation not run: Kismet positions are native" in res["stdout"]
    assert "re-walked" not in res["stdout"] + res["stderr"]


def test_folder_route_matches_cli_kismet_block(tmp_path):
    cli_payload, _ = _cli_json(_folder(tmp_path / "c"), tmp_path / "c.db", tmp_path)
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _folder(root / "kis")
        response = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        body = response.json()
        assert response.status_code == 200, body
        assert body["tier"] == 0
        assert body["kismet"] == cli_payload["kismet"]


def test_upload_route_matches_cli_kismet_block(tmp_path):
    cli_payload, _ = _cli_json(_folder(tmp_path / "c"), tmp_path / "c.db", tmp_path)
    src = _folder(tmp_path / "u")
    parts = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(src.iterdir())
    ]
    with build_client(tmp_path / "srv") as client:
        response = client.post("/ingest", data={"name": "kis"}, files=parts)
        body = response.json()
        assert response.status_code == 200, body
        assert body["kismet"] == cli_payload["kismet"]
        staging = pathlib.Path(client.app.state.capture_root) / STAGING_DIRNAME
        assert not staging.exists() or not list(staging.iterdir())


def test_airodump_folder_still_has_null_kismet(tmp_path):
    folder = build_synthetic_folder(tmp_path / "a", name="air")
    payload, _ = _cli_json(folder, tmp_path / "a.db", tmp_path)
    assert payload["kismet"] is None
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = build_synthetic_folder(root / "air2", name="air2")
        response = client.post("/ingest", data={"name": "air2", "folder": str(folder)})
        assert response.status_code == 200, response.json()
        assert response.json()["kismet"] is None


def test_read_kismet_callers():
    calls = []
    for path in codescan.source_files():
        for site in codescan.scoped_calls(str(path)):
            calls.append((path.name, site))
    assert calls, "census read no calls at all"
    assert any(site.name.endswith("detect") for _, site in calls), "census is blind"
    callers = sorted(
        (name, site.scope)
        for name, site in calls
        if site.name.split(".")[-1] == "read_kismet"
    )
    assert callers == [
        ("cli.py", "cmd_ingest"),
        ("ingest_service.py", "ingest_confined_folder"),
    ]


# ---- D-587 / IN-04: a Kismet capture with no trustworthy start stores a NULL offset ----


def _strip_start(folder):
    for meta in pathlib.Path(folder).glob("*.meta"):
        lines = [x for x in meta.read_text().splitlines() if not x.startswith("start=")]
        meta.write_text("\n".join(lines) + "\n")


def _kismet_variant(dest, variant):
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        dest, "kis", devices=devices, packets=packets, meta=(variant != "bare")
    )
    if variant == "nostart":
        _strip_start(folder)
    return folder


def _tz_offsets(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return [r[0] for r in con.execute("SELECT tz_offset_min FROM session")]
    finally:
        con.close()


def test_tz_cli_bare_kismet_stores_null(tmp_path):
    folder = _kismet_variant(tmp_path / "f", "bare")
    res = run_prowl(
        "ingest", folder, "--name", "kis", "--db", tmp_path / "k.db", cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["stderr"]
    assert _tz_offsets(tmp_path / "k.db") == [None]


def test_tz_cli_kismet_meta_without_start_stores_null(tmp_path):
    _cli_json(_kismet_variant(tmp_path / "f", "nostart"), tmp_path / "k.db", tmp_path)
    assert _tz_offsets(tmp_path / "k.db") == [None]


def test_tz_cli_kismet_meta_with_agreeing_start_stores_derived_offset(tmp_path):
    _cli_json(_kismet_variant(tmp_path / "f", "meta"), tmp_path / "k.db", tmp_path)
    (offset,) = _tz_offsets(tmp_path / "k.db")
    assert offset is not None


def test_tz_cli_airodump_without_meta_keeps_engine_default(tmp_path):
    folder = build_synthetic_folder(tmp_path / "a", name="air")
    for meta in pathlib.Path(folder).glob("*.meta"):
        meta.unlink()
    res = run_prowl(
        "ingest", folder, "--name", "air", "--db", tmp_path / "a.db", cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["stderr"]
    assert _tz_offsets(tmp_path / "a.db") == [-240]


def test_tz_api_bare_kismet_stores_null_and_query_fields_ok(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _kismet_variant(root / "kis", "bare")
        response = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert response.status_code == 200, response.json()
        fields = client.get("/query/fields")
        assert fields.status_code == 200
        sessions = fields.json()["sessions"]
        assert sessions and all(s["local_start"] is None for s in sessions)
        assert _tz_offsets(client.app.state.db_path) == [None]


def test_tz_api_kismet_meta_without_start_stores_null(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _kismet_variant(root / "kis", "nostart")
        response = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert response.status_code == 200, response.json()
        con = sqlite3.connect(f"file:{client.app.state.db_path}?mode=ro", uri=True)
        try:
            assert [r[0] for r in con.execute("SELECT tz_offset_min FROM session")] == [None]
        finally:
            con.close()
