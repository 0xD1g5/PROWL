"""23-07: Kismet re-ingest policy (D-562..D-564, D-569) and D-567 / D-558 exit tiering.

Every capture here is synthetic and built under tmp_path; no MAC literal is written
(addresses come from the conftest builders at runtime).
"""

import json
import os
import pathlib
import shutil
import sqlite3

import codescan
import pytest
from conftest import (
    KISMET_SYNTH_T0,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_client,
    build_kismet_capture_folder,
    build_kismet_folder,
    build_synthetic_folder,
    kismet_device,
    kismet_mac,
    run_prowl,
    seed_kismet_phantom,
    seed_kismet_v2_row,
    standard_kismet_scenario,
)

import cli
import engine
import engine.kismet
import prowl_collectors

REPO = pathlib.Path(__file__).resolve().parent.parent


def _folder(dest, name="kis", stamp="20260919-000000", **kw):
    devices, packets = standard_kismet_scenario()
    return build_kismet_capture_folder(
        dest, name, stamp=stamp, devices=devices, packets=packets, **kw
    )


def _kismet_file(folder):
    (path,) = pathlib.Path(folder).glob("*.kismet")
    return path


def _twin(dest, src_folder, name, stamp="20261016-000000"):
    """A folder with its own name/.meta holding byte-identical .kismet content."""
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        dest, name, stamp=stamp, devices=devices, packets=packets, manifest=False
    )
    shutil.copyfile(_kismet_file(src_folder), _kismet_file(folder))
    return folder


def _ingest(folder, db, tmp_path, *extra):
    return run_prowl("ingest", folder, "--db", db, *extra, cwd=tmp_path, timeout=120)


def _count(db, table="session"):
    con = sqlite3.connect(db)
    try:
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


def _snapshots(db):
    db = pathlib.Path(db)
    return sorted(db.parent.glob(f"{db.name}.prowl-bak-*"))


def _table_counts(db):
    con = sqlite3.connect(db)
    try:
        return {
            t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("session", "run", "ap_session", "client_session", "sighting")
        }
    finally:
        con.close()


def _upload(client, src, name):
    parts = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(pathlib.Path(src).iterdir())
    ]
    return client.post("/ingest", data={"name": name}, files=parts)


# --- D-563: content-hash duplicate ------------------------------------------


def test_duplicate_writes_nothing(tmp_path):
    a = _folder(tmp_path / "a", "kisa", "20260919-000000")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    before = _table_counts(db)
    b = _twin(tmp_path / "b", a, "kisb")
    res = _ingest(b, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "kisa-20260919-000000" in res["stderr"]
    assert "--replace" in res["stderr"]
    assert _table_counts(db) == before
    assert _snapshots(db) == []


def test_duplicate_refused_even_with_replace(tmp_path):
    a = _folder(tmp_path / "a", "kisa", "20260919-000000")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    before = _table_counts(db)
    b = _twin(tmp_path / "b", a, "kisb")
    res = _ingest(b, db, tmp_path, "--replace")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "same .kismet content" in res["stderr"]
    assert _table_counts(db) == before
    assert _snapshots(db) == []


def test_duplicate_escapes_the_existing_key(tmp_path):
    a = _folder(tmp_path / "a", "kisa", "20260919-000000")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    hostile = "kisa-20260919-000000" + chr(0x1B) + chr(0x202E)
    con = sqlite3.connect(db)
    con.execute("UPDATE session SET session_key = ?", (hostile,))
    con.commit()
    con.close()
    res = _ingest(_twin(tmp_path / "b", a, "kisb"), db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE
    assert chr(0x1B) not in res["stderr"] and chr(0x202E) not in res["stderr"]


def test_same_folder_replace_matches_single_ingest(tmp_path):
    a = _folder(tmp_path / "a", "kis")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    single = _table_counts(db)
    res = _ingest(a, db, tmp_path, "--replace")
    assert res["returncode"] == 0, res["stderr"]
    assert "snapshot of the database" in res["stderr"]
    assert len(_snapshots(db)) == 1
    assert _table_counts(db) == single


def test_same_folder_repeat_without_replace_is_the_same_key_refusal(tmp_path):
    a = _folder(tmp_path / "a", "kis")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    res = _ingest(a, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE
    assert "is already in" in res["stderr"]
    assert "same .kismet content" not in res["stderr"]


def test_same_folder_repeat_gets_the_same_refusal_on_cli_and_api(tmp_path):
    src = _folder(tmp_path / "cli", "kis")
    db = tmp_path / "d.db"
    assert _ingest(src, db, tmp_path)["returncode"] == 0
    size = os.path.getsize(db)
    res = _ingest(src, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE
    assert "same .kismet content" not in res["stderr"]
    assert _count(db) == 1 and os.path.getsize(db) == size

    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _folder(root / "kis", "kis")
        first = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert first.status_code == 200, first.json()
        again = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert again.status_code == 409
        assert "same .kismet content" not in again.json()["error"]
        assert "does not replace" in again.json()["error"]
        up = _upload(client, folder, "kis")
        assert up.status_code == 409
        assert "same .kismet content" not in up.json()["error"]
        assert up.json()["session_key"] == "kis-20260919-000000"


def test_api_duplicate_under_another_name_is_409(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        a = _folder(root / "kisa", "kisa", "20260919-000000")
        assert client.post(
            "/ingest", data={"name": "kisa", "folder": str(a)}
        ).status_code == 200
        b = _twin(root / "kisb", a, "kisb")
        dup = client.post("/ingest", data={"name": "kisb", "folder": str(b)})
        assert dup.status_code == 409
        body = dup.json()
        assert body["session_key"] == "kisa-20260919-000000"
        assert "same .kismet content" in body["error"]
        up = _upload(client, b, "kisb")
        assert up.status_code == 409
        assert "same .kismet content" in up.json()["error"]
        sessions = client.get("/sessions").json()
        assert len(sessions) == 1


# --- D-562: replace refused while served ------------------------------------


def test_replace_refused_while_served_unless_forced(tmp_path):
    from test_cli_launch import _FakeServer

    a = _folder(tmp_path / "a", "kis")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    before = _table_counts(db)
    lock = pathlib.Path(os.path.realpath(db) + ".prowl-serve")
    health = {"app": "prowl", "pid": os.getpid(), "db": os.path.realpath(db)}
    with _FakeServer(200, health) as stub:
        lock.write_text(json.dumps({"pid": os.getpid(), "port": stub.port}))
        res = _ingest(a, db, tmp_path, "--replace")
        assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
        assert "--force" in res["stderr"]
        assert _snapshots(db) == []
        assert _table_counts(db) == before
        forced = _ingest(a, db, tmp_path, "--replace", "--force")
        assert forced["returncode"] == 0, forced["stderr"]
        assert _table_counts(db) == before


# --- D-564: collector change ------------------------------------------------


def test_replace_cannot_turn_airodump_into_kismet(tmp_path):
    air = build_synthetic_folder(tmp_path / "air", name="mix")
    db = tmp_path / "d.db"
    assert _ingest(air, db, tmp_path)["returncode"] == 0
    con = sqlite3.connect(db)
    key = con.execute("SELECT session_key FROM session").fetchone()[0]
    con.close()
    stamp = key[len("mix-") :]
    kis = _folder(tmp_path / "kis", "mix", stamp)
    before = _table_counts(db)
    res = _ingest(kis, db, tmp_path, "--replace")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "airodump" in res["stderr"] and "kismet" in res["stderr"]
    assert "delete the session first" in res["stderr"]
    assert _snapshots(db) == []
    assert _table_counts(db) == before


def test_replace_cannot_turn_kismet_into_airodump(tmp_path):
    air = build_synthetic_folder(tmp_path / "air", name="mix")
    con_db = tmp_path / "probe.db"
    assert _ingest(air, con_db, tmp_path)["returncode"] == 0
    con = sqlite3.connect(con_db)
    key = con.execute("SELECT session_key FROM session").fetchone()[0]
    con.close()
    stamp = key[len("mix-") :]
    db = tmp_path / "d.db"
    kis = _folder(tmp_path / "kis", "mix", stamp)
    assert _ingest(kis, db, tmp_path)["returncode"] == 0
    before = _table_counts(db)
    res = _ingest(air, db, tmp_path, "--replace")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "delete the session first" in res["stderr"]
    assert _snapshots(db) == []
    assert _table_counts(db) == before


def test_replace_reingests_a_v11_phantom(tmp_path):
    db = tmp_path / "p.db"
    phantom_src = build_kismet_folder(tmp_path / "ph", "kis")
    engine.ingest_session(str(db), str(phantom_src), "kis")
    assert _count(db, "run") == 0
    assert run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)["stdout"]
    kis = _folder(tmp_path / "kis", "kis")
    res = _ingest(kis, db, tmp_path, "--replace")
    assert res["returncode"] == 0, res["stderr"]
    assert _count(db, "run") == 1
    doc = run_prowl("doctor", "--db", db, "--json", cwd=tmp_path, timeout=60)
    assert json.loads(doc["stdout"])["kismet_phantoms"] == []


def test_policy_checks_precede_the_snapshot():
    order = codescan.call_order(str(REPO / "cli.py"), "cmd_ingest")
    names = [n.split(".")[-1] for n in order]
    snap = names.index("backup_database")
    assert names.index("session_collector") < snap
    assert names.index("find_capture_duplicate") < snap


# --- D-567 / D-558: warnings and exit tiers ---------------------------------


def _hostile_scenario():
    t0 = KISMET_SYNTH_T0
    hostile = "Wi-Fi Evil" + chr(0x1B) + chr(0x202E) + "Type"
    return [
        kismet_device(
            kismet_mac(1), "Wi-Fi AP", first_time=t0, last_time=t0 + 10,
            peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, t0),
        ),
        kismet_device(kismet_mac(2), "Wi-Fi WDS Device", first_time=t0, last_time=t0 + 10),
        kismet_device(kismet_mac(3), hostile, first_time=t0, last_time=t0 + 10),
    ]


def test_unmapped_type_warns_and_strict_exits_one(tmp_path):
    folder = build_kismet_capture_folder(tmp_path / "h", "hos", devices=_hostile_scenario())
    db = tmp_path / "h.db"
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    err = res["stderr"]
    assert "WARNING:" in err
    assert "Wi-Fi WDS Device" in err
    assert "Wi-Fi Evil" in err
    assert chr(0x1B) not in err and chr(0x202E) not in err
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM ap_session").fetchone()[0] == 1
    con.close()
    strict = _ingest(folder, tmp_path / "h2.db", tmp_path, "--strict")
    assert strict["returncode"] == cli.EXIT_DATA_QUALITY, strict["stderr"]


def test_api_unmapped_type_is_tier_one_with_escaped_text(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = build_kismet_capture_folder(root / "h", "hos", devices=_hostile_scenario())
        resp = client.post("/ingest", data={"name": "hos", "folder": str(folder)})
        body = resp.json()
        assert resp.status_code == 200, body
        assert body["tier"] == cli.EXIT_DATA_QUALITY
        text = "\n".join(body["warnings"])
        assert "Wi-Fi WDS Device" in text and "Wi-Fi Evil" in text
        assert chr(0x1B) not in text and chr(0x202E) not in text


def test_known_remainder_never_fails_strict(tmp_path):
    folder = _folder(tmp_path / "s", "kis")
    res = _ingest(folder, tmp_path / "s.db", tmp_path, "--strict")
    assert res["returncode"] == 0, res["stderr"]
    assert "WARNING" not in res["stderr"]
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        f = _folder(root / "kis", "kis")
        body = client.post("/ingest", data={"name": "kis", "folder": str(f)}).json()
        assert body["tier"] == 0 and body["warnings"] == []


def test_kismet_capture_warnings_skips_known_remainder():
    class _Cap:
        type_counts = (
            {"kismet_type": "Wi-Fi Bridged", "reason": "wired, never transmitted", "devices": 1},
            {"kismet_type": "Wi-Fi Device", "reason": "unclassified", "devices": 1},
        )

    assert cli.kismet_capture_warnings(_Cap()) == []


# --- D-569 metaless identity, KIS-09 tz notice ------------------------------


def test_metaless_capture_uses_name_and_repeat_is_refused(tmp_path):
    a = _folder(tmp_path / "a", "kbare", meta=False)
    db = tmp_path / "m.db"
    res = _ingest(a, db, tmp_path, "--name", "kbare")
    assert res["returncode"] == 0, res["stderr"]
    con = sqlite3.connect(db)
    assert con.execute("SELECT session_key FROM session").fetchone()[0] == "kbare"
    con.close()
    # a second, different capture under the same --name is a same-key repeat
    t0 = KISMET_SYNTH_T0
    other = build_kismet_capture_folder(
        tmp_path / "o", "kbare", meta=False,
        devices=[kismet_device(kismet_mac(77), "Wi-Fi AP", first_time=t0, last_time=t0 + 5)],
    )
    res = _ingest(other, db, tmp_path, "--name", "kbare")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "is already in" in res["stderr"]
    # a byte-identical copy under another --name is the D-563 duplicate
    devices, packets = standard_kismet_scenario()
    twin = build_kismet_capture_folder(
        tmp_path / "t", "ktwin", meta=False, devices=devices, packets=packets
    )
    shutil.copyfile(_kismet_file(a), _kismet_file(twin))
    res = _ingest(twin, db, tmp_path, "--name", "other")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "same .kismet content" in res["stderr"]


def test_metaless_kismet_has_no_tz_warning(tmp_path):
    a = _folder(tmp_path / "a", "kbare", meta=False)
    res = _ingest(a, tmp_path / "m.db", tmp_path, "--name", "kbare", "--strict")
    assert res["returncode"] == 0, res["stderr"]
    assert "WARNING" not in res["stderr"]
    notice = cli.tz_fallback_notice("kbare", "x")
    assert "CSV times were read as" not in res["stderr"] + res["stdout"]
    assert notice.split(";")[1] not in res["stderr"]
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = _folder(root / "kb", "kbare", meta=False)
        body = client.post("/ingest", data={"name": "kbare", "folder": str(folder)}).json()
        assert body["tier"] == 0 and body["warnings"] == [], body
    with build_client(tmp_path / "srv2") as client:
        up = _upload(client, a, "kbare")
        assert up.status_code == 200, up.json()
        assert up.json()["tier"] == 0 and up.json()["warnings"] == []


def test_airodump_tz_notice_unchanged(tmp_path):
    folder = build_synthetic_folder(tmp_path / "air", name="air")
    for meta in pathlib.Path(folder).glob("*.meta"):
        meta.unlink()
    for sha in pathlib.Path(folder).glob("*.sha256"):
        sha.unlink()
    notice_head = "could not read the capture's UTC offset"
    res = _ingest(folder, tmp_path / "a.db", tmp_path, "--name", "air", "--strict")
    assert res["returncode"] == cli.EXIT_DATA_QUALITY, res["stderr"]
    assert notice_head in res["stderr"]
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        dest = root / "air"
        shutil.copytree(folder, dest)
        body = client.post("/ingest", data={"name": "air", "folder": str(dest)}).json()
        assert body["tier"] == cli.EXIT_DATA_QUALITY, body
        assert any(notice_head in w for w in body["warnings"])


@pytest.mark.parametrize("fn", ["session_collector", "find_capture_duplicate"])
def test_helpers_exist(fn):
    assert callable(getattr(cli, fn))


# --- 24-21: D-588 read-only side-schema check, D-589 / D-592 / D-600 phantom refusal ---
# Seeded rows only; no MAC literal. Hostile text is built with chr().

PHANTOM_WORDING = "earlier PROWL"


def _set_kismet_versions(db, versions):
    con = sqlite3.connect(db)
    try:
        con.execute("DELETE FROM kismet_schema")
        con.executemany("INSERT INTO kismet_schema(version) VALUES (?)", [(v,) for v in versions])
        con.commit()
    finally:
        con.close()


def _every_table_count(db):
    con = sqlite3.connect(db)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            )
        ]
        return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        con.close()


def _capture_facts(folder):
    path = _kismet_file(folder)
    return path.name, path.stat().st_size


def _swapcase_name(filename):
    return filename.swapcase()


@pytest.mark.parametrize(
    "versions",
    [[99], [], [2, 2], [4], [1], [2, 3]],
    ids=["v99", "empty", "two-rows", "v4", "v1", "mixed-2-3"],
)
def test_schema_bad_version_refused_before_replace_snapshot(tmp_path, versions):
    a = _folder(tmp_path / "a", "kis")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    _set_kismet_versions(db, versions)
    before = _every_table_count(db)
    res = _ingest(a, db, tmp_path, "--replace")
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "kismet schema version" in res["stderr"]
    assert "replacing session" not in res["stderr"]
    assert _snapshots(db) == []
    assert _every_table_count(db) == before


def test_schema_bad_version_refused_on_the_api_before_the_lock(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        db = client.app.state.db_path
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE IF NOT EXISTS kismet_schema (version INTEGER NOT NULL)")
        con.execute("INSERT INTO kismet_schema VALUES (99)")
        con.commit()
        con.close()
        before = _every_table_count(db)
        folder = _folder(root / "kis", "kis")
        resp = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert resp.status_code == 500, resp.json()
        assert "kismet schema version" in resp.json()["error"]
        assert _every_table_count(db) == before


def test_schema_absent_or_current_ingests(tmp_path):
    db = tmp_path / "d.db"
    kismet_engine_check = engine.kismet.check_kismet_schema
    kismet_engine_check(str(tmp_path / "missing.db"))
    assert not (tmp_path / "missing.db").exists()
    assert _ingest(_folder(tmp_path / "a", "kisa", "20260919-000000"), db, tmp_path)[
        "returncode"
    ] == 0
    kismet_engine_check(str(db))
    b = build_kismet_capture_folder(
        tmp_path / "b",
        "kisb",
        stamp="20261016-000000",
        devices=[
            kismet_device(
                kismet_mac(7), "Wi-Fi AP", first_time=KISMET_SYNTH_T0,
                last_time=KISMET_SYNTH_T0 + 5,
                peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, KISMET_SYNTH_T0),
            )
        ],
    )
    res = _ingest(b, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert _count(db) == 2


def test_phantom_refused_on_the_cli(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed = seed_kismet_phantom
    seed(str(db), _swapcase_name(fname), size, "oldph-20250101-000000")
    before = _every_table_count(db)
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    err = res["stderr"]
    assert "'oldph-20250101-000000'" in err and fname in err
    # BE-WR-01: --replace on this folder targets a different key and loops; the CLI
    # remedy is Delete in the session list, then ingest again.
    assert "--replace" not in err and "prowl doctor" in err
    assert "Delete in the session list" in err and PHANTOM_WORDING in err
    assert "nothing was written" in err
    assert _every_table_count(db) == before
    assert _snapshots(db) == []


def test_phantom_refused_on_the_api_with_409(tmp_path):
    seed = seed_kismet_phantom
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        db = client.app.state.db_path
        folder = _folder(root / "kis", "kis")
        fname, size = _capture_facts(folder)
        seed(str(db), _swapcase_name(fname), size, "oldph-20250101-000000")
        before = _every_table_count(db)
        for resp in (
            client.post("/ingest", data={"name": "kis", "folder": str(folder)}),
            _upload(client, folder, "kis"),
        ):
            assert resp.status_code == 409, resp.json()
            body = resp.json()
            assert body["session_key"] == "oldph-20250101-000000"
            # BE-WR-01: the API has no replace and the uploader has no CLI.
            assert "--replace" not in body["error"] and "prowl doctor" not in body["error"]
            assert "prowl " not in body["error"]
            assert "Delete that session in the session list and upload again." in body["error"]
            assert "nothing was written" in body["error"]
            assert PHANTOM_WORDING in body["error"]
            assert str(db) not in body["error"]
            assert os.path.realpath(db) not in body["error"]
        assert _every_table_count(db) == before


def test_phantom_refusal_escapes_the_key(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    hostile = "oldph" + chr(0x1B) + "[31m" + chr(0x202E) + "x"
    seed_kismet_phantom(str(db), fname, size, hostile)
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert PHANTOM_WORDING in res["stderr"]
    assert chr(0x1B) not in res["stderr"] and chr(0x202E) not in res["stderr"]
    for build in (cli.kismet_phantom_message, cli.kismet_phantom_api_message):
        msg = build(fname, hostile)
        assert chr(0x1B) not in msg and chr(0x202E) not in msg


def test_phantom_messages_share_the_fact_lead():
    """BE-WR-01: both surfaces state the same facts up to "nothing was written."."""
    fname = "kis-20250101-000000-1.kismet"
    cli_msg = cli.kismet_phantom_message(fname, "oldph-x")
    api_msg = cli.kismet_phantom_api_message(fname, "oldph-x")
    end = "nothing was written."
    assert cli_msg.index(end) == api_msg.index(end)
    lead = cli_msg[: cli_msg.index(end) + len(end)]
    assert api_msg.startswith(lead) and PHANTOM_WORDING in lead
    assert cli_msg != api_msg
    assert "--replace" not in cli_msg and "--replace" not in api_msg


def test_phantom_different_size_ingests(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_phantom(str(db), fname, size + 1, "oldph-x")
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert PHANTOM_WORDING not in res["stderr"]


def test_phantom_renamed_file_slips_past_accepted_gap(tmp_path):
    # D-592: a renamed file of the same size is not caught; asserted so the gap is documented.
    folder = _folder(tmp_path / "k", "kis")
    _, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_phantom(str(db), "renamed.kismet", size, "oldph-x")
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert _count(db) == 2


def test_phantom_negative_v2_row_same_name_and_size_is_not_a_phantom(tmp_path):
    # D-600: a v2.0 row carries kind 'kismet' and a hash; never a phantom.
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_v2_row(str(db), fname, size, "v2-other", "0" * 64)
    con = sqlite3.connect(db)
    try:
        assert engine.kismet.find_kismet_phantom(con, fname, size) is None
    finally:
        con.close()
    res = _ingest(folder, db, tmp_path)
    assert PHANTOM_WORDING not in res["stderr"]
    assert res["returncode"] == 0, res["stderr"]

    seed = seed_kismet_v2_row
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        sdb = client.app.state.db_path
        f2 = _folder(root / "kis", "kis")
        fname2, size2 = _capture_facts(f2)
        seed(str(sdb), fname2, size2, "v2-other", "0" * 64)
        resp = client.post("/ingest", data={"name": "kis", "folder": str(f2)})
        assert PHANTOM_WORDING not in json.dumps(resp.json())
        assert resp.status_code == 200, resp.json()


def test_phantom_other_kind_with_a_hash_is_not_a_phantom(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_phantom(str(db), fname, size, "hashed-other")
    con = sqlite3.connect(db)
    con.execute("UPDATE source_file SET sha256 = ?", ("1" * 64,))
    con.commit()
    try:
        assert engine.kismet.find_kismet_phantom(con, fname, size) is None
    finally:
        con.close()
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert PHANTOM_WORDING not in res["stderr"]


def test_phantom_sha_duplicate_is_reported_first(tmp_path):
    # D-600 order: an exact sha match that also matches a phantom-shaped row reports
    # the sha duplicate, on both paths.
    seed = seed_kismet_phantom
    a = _folder(tmp_path / "a", "kisa", "20260919-000000")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    b = _twin(tmp_path / "b", a, "kisb")
    fname, size = _capture_facts(b)
    seed(str(db), fname, size, "oldph-x")
    res = _ingest(b, db, tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "same .kismet content" in res["stderr"]
    assert PHANTOM_WORDING not in res["stderr"]

    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        sdb = client.app.state.db_path
        a2 = _folder(root / "kisa", "kisa", "20260919-000000")
        assert client.post(
            "/ingest", data={"name": "kisa", "folder": str(a2)}
        ).status_code == 200
        b2 = _twin(root / "kisb", a2, "kisb")
        fname2, size2 = _capture_facts(b2)
        seed(str(sdb), fname2, size2, "oldph-x")
        resp = client.post("/ingest", data={"name": "kisb", "folder": str(b2)})
        assert resp.status_code == 409
        assert "same .kismet content" in resp.json()["error"]
        assert PHANTOM_WORDING not in resp.json()["error"]


def test_phantom_in_transaction_recheck_rolls_back(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_phantom(str(db), fname.upper(), size, "oldph-x")
    capture = prowl_collectors.read_kismet(str(folder))
    before = _every_table_count(db)
    con = sqlite3.connect(db)
    try:
        with pytest.raises(engine.kismet.KismetPhantomDuplicateError) as info:
            engine.kismet.write_capture(con, capture, str(folder), "kis", tz_offset_min=0)
    finally:
        con.close()
    assert info.value.session_key == "oldph-x"
    assert _every_table_count(db) == before


def test_phantom_and_schema_checks_precede_the_snapshot():
    order = [n.split(".")[-1] for n in codescan.call_order(str(REPO / "cli.py"), "cmd_ingest")]
    snap = order.index("backup_database")
    assert order.index("check_schema_version") < order.index("check_kismet_side_schema") < snap
    assert order.index("find_capture_duplicate") < order.index("find_capture_phantom") < snap
    svc = [
        n.split(".")[-1]
        for n in codescan.call_order(
            str(REPO / "backend" / "ingest_service.py"), "ingest_confined_folder"
        )
    ]
    assert svc.index("check_schema_version") < svc.index("check_kismet_side_schema")
    assert svc.index("check_kismet_side_schema") < svc.index("ingest_lock")
    assert svc.index("find_capture_duplicate") < svc.index("find_capture_phantom")


@pytest.mark.parametrize("hook", ["cli-default", "api-409"])
def test_phantom_in_transaction_refusal_maps_through_the_hook(tmp_path, hook):
    from backend.ingest_service import PhantomCaptureError

    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    seed_kismet_phantom(str(db), fname, size, "oldph-x")
    capture = prowl_collectors.read_kismet(str(folder))
    before = _every_table_count(db)
    kw = {} if hook == "cli-default" else {"phantom_error": PhantomCaptureError}
    want = cli.CliError if hook == "cli-default" else PhantomCaptureError
    with pytest.raises(want) as info:
        cli.ingest_kismet_session(str(db), capture, str(folder), "kis", 0, **kw)
    assert info.value.session_key == "oldph-x"
    build = (
        cli.kismet_phantom_message if hook == "cli-default" else cli.kismet_phantom_api_message
    )
    assert str(info.value) == build(fname, "oldph-x")
    assert _every_table_count(db) == before
    if hook == "api-409":
        assert info.value.status_code == 409


# --- 24-24 (BE-WR-02): a phantom must have zero run rows, as prowl doctor requires ---
# A v1.1 airodump session whose folder held a stray .kismet has run rows; prowl doctor
# does not list it, so the phantom refusal must not match it either (D-603).


def _seed_stray_kismet(db, fname, size, key):
    """A phantom-shaped .kismet source_file on a session that also has a run row."""
    sid = seed_kismet_phantom(str(db), fname, size, key)
    con = sqlite3.connect(db)
    try:
        con.execute(
            "INSERT INTO run (session_id, run_key, cap_bytes, is_stub) VALUES (?, ?, ?, 0)",
            (sid, key + "-01", 1000),
        )
        con.commit()
    finally:
        con.close()
    return sid


def test_phantom_stray_kismet_on_a_session_with_runs_is_not_a_phantom(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    _seed_stray_kismet(db, fname, size, "stray-x")
    con = sqlite3.connect(db)
    try:
        assert engine.kismet.find_kismet_phantom(con, fname, size) is None
    finally:
        con.close()
    res = _ingest(folder, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert PHANTOM_WORDING not in res["stderr"]
    assert _count(db) == 2


def test_phantom_stray_kismet_on_a_session_with_runs_ingests_on_the_api(tmp_path):
    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        db = client.app.state.db_path
        folder = _folder(root / "kis", "kis")
        fname, size = _capture_facts(folder)
        _seed_stray_kismet(db, fname, size, "stray-x")
        resp = client.post("/ingest", data={"name": "kis", "folder": str(folder)})
        assert PHANTOM_WORDING not in json.dumps(resp.json())
        assert resp.status_code == 200, resp.json()


def test_phantom_in_transaction_recheck_ignores_a_session_with_runs(tmp_path):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    _seed_stray_kismet(db, fname, size, "stray-x")
    capture = prowl_collectors.read_kismet(str(folder))
    before = _count(db)
    con = sqlite3.connect(db)
    try:
        engine.kismet.write_capture(con, capture, str(folder), "kis", tz_offset_min=0)
    finally:
        con.close()
    assert _count(db) == before + 1


@pytest.mark.parametrize(
    "shape, flagged",
    [("no-run phantom", True), ("stray file with a run", False)],
    ids=["no-run", "stray-with-run"],
)
def test_phantom_refusal_agrees_with_doctor(tmp_path, shape, flagged):
    folder = _folder(tmp_path / "k", "kis")
    fname, size = _capture_facts(folder)
    db = tmp_path / "d.db"
    key = "agree-x"
    if shape == "no-run phantom":
        seed_kismet_phantom(str(db), fname, size, key)
    else:
        _seed_stray_kismet(db, fname, size, key)
    con = sqlite3.connect(db)
    try:
        refused = engine.kismet.find_kismet_phantom(con, fname, size) is not None
    finally:
        con.close()
    listed = any(p["session_key"] == key for p in cli.find_kismet_phantoms(str(db)))
    assert refused == listed
    assert refused is flagged


def test_replace_accepts_a_stamped_v2_and_migrates_it(tmp_path):
    from conftest import downgrade_kismet_side_to_v2

    a = _folder(tmp_path / "a", "kis")
    db = tmp_path / "d.db"
    assert _ingest(a, db, tmp_path)["returncode"] == 0
    downgrade_kismet_side_to_v2(db)
    engine.kismet.check_kismet_schema(str(db))  # a stamped 2 is accepted read-only
    res = _ingest(a, db, tmp_path, "--replace")
    assert res["returncode"] == 0, res["stderr"]
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
        assert con.execute("SELECT count(*) FROM session").fetchone()[0] == 1
    finally:
        con.close()
