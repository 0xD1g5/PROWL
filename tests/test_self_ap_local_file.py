"""The self-AP allowlist loads from a gitignored local file (D-712, plan 30-13).

**Why this module exists.** The operator's own access points are flagged ``is_self`` by
the engine from the ``self_ap_allowlist`` table. Those names are private, so they move out
of the shipped schema into ``self_aps.txt`` at the repository root (gitignored, R16), and
``cli.load_self_aps`` copies them into the table with ``INSERT OR IGNORE`` before every
ingest. These tests pin the loader's contract: what it reads, what it refuses, that it
never echoes a name, and that a database it creates is the database the engine would
have created.

Every name here is invented. The control and format characters are built with ``chr()``,
so no such character is ever typed into this file.
"""

import os
import sqlite3
import subprocess
import sys

import pytest
from conftest import REPO

import cli
import engine

SELF_APS_ENV = "PROWL_SELF_APS"
NAME_A = "PROWL-TEST-Van"
NAME_B = "PROWL-TEST-Hotspot"


def _write(path, text):
    path.write_bytes(text.encode("utf-8"))
    return path


def _without_path(message, path):
    """``message`` with the file's escaped path removed, so the leak checks below test the
    line text only (``make test`` keeps its tmp tree inside the repository, whose directory
    name would otherwise match)."""
    escaped = cli.escape_capture(os.path.realpath(path))
    assert escaped in message, "the refusal does not name the file"
    return message.replace(escaped, "<path>")


def _allowlist(db):
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT essid FROM self_ap_allowlist")}
    finally:
        con.close()


def _table_shape(db):
    con = sqlite3.connect(db)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%'"
            )
        ]
        shape = {
            n: frozenset(r[1] for r in con.execute(f'PRAGMA table_info("{n}")'))
            for n in names
        }
        version = con.execute("PRAGMA user_version").fetchone()[0]
        return shape, version
    finally:
        con.close()


# --- reading the file ------------------------------------------------------------------


def test_two_names_load_once(tmp_path, monkeypatch):
    names = _write(tmp_path / "self_aps.txt", f"{NAME_A}\n{NAME_B}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 2
    assert {NAME_A, NAME_B} <= _allowlist(db)
    assert cli.load_self_aps(db) == 0
    assert {NAME_A, NAME_B} <= _allowlist(db)


def test_explicit_path_wins_over_the_environment(tmp_path, monkeypatch):
    env_file = _write(tmp_path / "env.txt", f"{NAME_A}\n")
    arg_file = _write(tmp_path / "arg.txt", f"{NAME_B}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(env_file))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db, path=arg_file) == 1
    rows = _allowlist(db)
    assert NAME_B in rows
    assert NAME_A not in rows


def test_default_path_is_beside_cli(monkeypatch):
    monkeypatch.delenv(SELF_APS_ENV, raising=False)
    assert cli.self_aps_path() == os.path.join(
        os.path.dirname(os.path.realpath(cli.__file__)), "self_aps.txt"
    )
    monkeypatch.setenv(SELF_APS_ENV, "/elsewhere/names.txt")
    assert cli.self_aps_path() == "/elsewhere/names.txt"


def test_missing_file_loads_nothing_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv(SELF_APS_ENV, str(tmp_path / "absent.txt"))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 0
    assert not db.exists()


def test_empty_file_writes_nothing(tmp_path, monkeypatch):
    names = _write(tmp_path / "self_aps.txt", "")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 0
    assert not db.exists()


def test_comment_and_blank_lines_are_ignored(tmp_path, monkeypatch):
    text = f"# a comment line\n\n   \n{NAME_A}\r\n# {NAME_B}\n"
    names = _write(tmp_path / "self_aps.txt", text)
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 1
    rows = _allowlist(db)
    assert NAME_A in rows
    assert NAME_B not in rows


def test_a_name_keeps_its_inner_and_edge_spaces(tmp_path, monkeypatch):
    spaced = " PROWL TEST Cab "
    names = _write(tmp_path / "self_aps.txt", f"{spaced}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 1
    assert spaced in _allowlist(db)


def test_a_leading_byte_order_mark_is_not_part_of_the_first_name(tmp_path, monkeypatch):
    names = tmp_path / "self_aps.txt"
    names.write_bytes(chr(0xFEFF).encode("utf-8") + f"{NAME_A}\n".encode())
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 1
    assert NAME_A in _allowlist(db)


# --- refusals: the line number, never the line ------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param("PROWL-TEST-" + "x" * 22, id="33-bytes"),
        pytest.param("PROWL-TEST-" + chr(0xE9) * 11, id="33-bytes-utf8"),
        pytest.param("PROWL" + chr(0x1B) + "TEST", id="cc-escape"),
        pytest.param("PROWL" + chr(0x7F) + "TEST", id="cc-delete"),
        pytest.param("PROWL" + chr(0x202E) + "TEST", id="cf-rlo"),
        pytest.param("PROWL" + chr(0x200B) + "TEST", id="cf-zero-width"),
        pytest.param("PROWL" + chr(0x0D) + "TEST", id="cc-inner-cr"),
    ],
)
def test_a_malformed_line_is_refused_by_number_only(tmp_path, monkeypatch, bad):
    names = _write(tmp_path / "self_aps.txt", f"# header\n{NAME_A}\n{bad}\n{NAME_B}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    with pytest.raises(cli.CliError) as info:
        cli.load_self_aps(db)
    message = _without_path(str(info.value), names)
    assert "line 3" in message
    assert bad not in message
    assert "PROWL" not in message
    assert NAME_A not in message
    assert not db.exists()


def test_exactly_32_bytes_is_accepted(tmp_path, monkeypatch):
    edge = "PROWL-TEST-" + "x" * 21
    assert len(edge.encode("utf-8")) == 32
    names = _write(tmp_path / "self_aps.txt", f"{edge}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db) == 1
    assert edge in _allowlist(db)


def test_invalid_utf8_is_refused_by_number_only(tmp_path, monkeypatch):
    names = tmp_path / "self_aps.txt"
    names.write_bytes(f"{NAME_A}\n".encode() + b"PROWL\xff\xfeTEST\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    db = tmp_path / "prowl.db"
    with pytest.raises(cli.CliError) as info:
        cli.load_self_aps(db)
    message = _without_path(str(info.value), names)
    assert "line 2" in message
    assert "PROWL" not in message
    assert not db.exists()


def test_an_unreadable_path_is_a_cli_error(tmp_path, monkeypatch):
    folder = tmp_path / "self_aps.txt"
    folder.mkdir()
    monkeypatch.setenv(SELF_APS_ENV, str(folder))
    with pytest.raises(cli.CliError):
        cli.load_self_aps(tmp_path / "prowl.db")


def test_names_are_never_logged(tmp_path, monkeypatch, caplog, capsys):
    names = _write(tmp_path / "self_aps.txt", f"{NAME_A}\n{NAME_B}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    with caplog.at_level("DEBUG"):
        cli.load_self_aps(tmp_path / "prowl.db")
    out, err = capsys.readouterr()
    for text in (caplog.text, out, err):
        assert NAME_A not in text
        assert NAME_B not in text


# --- the database the loader creates ------------------------------------------------------


def _demo_generator():
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        sys.modules.pop("make_demo_session", None)
        import make_demo_session

        return make_demo_session
    finally:
        sys.path.remove(str(REPO / "scripts"))


def test_a_fresh_database_matches_the_engine_alone(tmp_path, monkeypatch):
    """Loader first, then an engine ingest: same shape and stamp as the engine alone."""
    make_demo = _demo_generator()
    offset = make_demo.DEFAULT_TZ_OFFSET_MIN
    make_demo.write_drive1(tmp_path / "out", offset)
    folder = tmp_path / "out" / make_demo.DRIVE1_NAME

    alone = tmp_path / "alone.db"
    engine.ingest_session(str(alone), str(folder), make_demo.DRIVE1_NAME, offset)

    names = _write(tmp_path / "self_aps.txt", f"{NAME_A}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    loaded = tmp_path / "loaded.db"
    assert cli.load_self_aps(loaded) == 1
    after_load = _table_shape(loaded)
    engine.ingest_session(str(loaded), str(folder), make_demo.DRIVE1_NAME, offset)

    reference = cli.expected_table_columns()
    alone_shape, alone_version = _table_shape(alone)
    loaded_shape, loaded_version = _table_shape(loaded)
    assert alone_shape == reference
    assert loaded_shape == reference
    assert after_load == (reference, cli.SCHEMA_VERSION)
    assert loaded_version == alone_version == cli.SCHEMA_VERSION
    cli.check_schema_version(str(loaded))
    assert NAME_A in _allowlist(loaded)


def test_an_existing_database_is_appended_to_not_rebuilt(tmp_path, monkeypatch):
    db = tmp_path / "prowl.db"
    con = sqlite3.connect(db)
    con.executescript(
        (REPO / "engine" / "schema.sql").read_text(encoding="utf-8")
    )
    before = {r[0] for r in con.execute("SELECT essid FROM self_ap_allowlist")}
    con.close()
    names = _write(tmp_path / "self_aps.txt", f"{NAME_A}\n")
    monkeypatch.setenv(SELF_APS_ENV, str(names))
    assert cli.load_self_aps(db) == 1
    assert _allowlist(db) == before | {NAME_A}


# --- the file is never tracked ------------------------------------------------------------


def test_the_local_file_is_gitignored():
    proc = subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "-q", "self_aps.txt"],
        check=False,
        capture_output=True,
    )
    assert proc.returncode == 0, "self_aps.txt is not ignored by .gitignore"


def test_the_example_holds_only_invented_names(tmp_path):
    example = REPO / "self_aps.txt.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    names = [ln for ln in lines if ln.strip() and not ln.startswith("#")]
    assert names, "the example lists no name"
    assert all(n.startswith("PROWL-EXAMPLE-") for n in names), "an example name is not invented"
    db = tmp_path / "prowl.db"
    assert cli.load_self_aps(db, path=example) == len(names)
    assert set(names) <= _allowlist(db)



# --- both entry points (Task 2) -----------------------------------------------------------


@pytest.fixture
def demo_folder(tmp_path):
    """An invented airodump session (the demo generator's drive 1) and one of its ESSIDs."""
    make_demo = _demo_generator()
    offset = make_demo.DEFAULT_TZ_OFFSET_MIN
    make_demo.write_drive1(tmp_path / "out", offset)
    folder = tmp_path / "out" / make_demo.DRIVE1_NAME
    name = next(
        a["essid"] for a in make_demo.build_aps() if a["essid"] and a["essid"].strip()
    )
    bssids = [a["bssid"] for a in make_demo.build_aps() if a["essid"] == name]
    return {"folder": folder, "name": make_demo.DRIVE1_NAME, "essid": name, "bssids": bssids}


def _is_self(db, bssids):
    con = sqlite3.connect(db)
    try:
        qmarks = ",".join("?" * len(bssids))
        return {
            r[0]
            for r in con.execute(
                f"SELECT is_self FROM ap_session WHERE bssid IN ({qmarks})", bssids
            )
        }
    finally:
        con.close()


def test_suite_runs_with_the_empty_session_file():
    path = os.environ.get(SELF_APS_ENV)
    assert path, "the autouse isolation fixture did not set PROWL_SELF_APS"
    assert os.path.realpath(path) != os.path.realpath(REPO / "self_aps.txt")
    with open(path, "rb") as fh:
        assert fh.read() == b""


def test_plain_env_carries_the_isolated_file_into_a_bare_env():
    from conftest import plain_env

    out = plain_env({"PATH": os.environ.get("PATH", "")})
    assert out[SELF_APS_ENV] == os.environ[SELF_APS_ENV]


def test_cli_ingest_flags_a_listed_name(demo_folder, tmp_path):
    """Sentinel: the child reads the file the suite names, never the repo-root one."""
    from conftest import run_prowl

    db_plain = tmp_path / "plain.db"
    res = run_prowl(
        "ingest", demo_folder["folder"], "--name", demo_folder["name"], "--db", db_plain,
        "--json", cwd=tmp_path,
    )
    assert res["returncode"] in (cli.EXIT_OK, cli.EXIT_DATA_QUALITY), res["stderr"]
    assert _is_self(db_plain, demo_folder["bssids"]) == {0}

    sentinel = _write(tmp_path / "sentinel_self_aps.txt", demo_folder["essid"] + "\n")
    db_listed = tmp_path / "listed.db"
    env = dict(os.environ)
    env[SELF_APS_ENV] = str(sentinel)
    res = run_prowl(
        "ingest", demo_folder["folder"], "--name", demo_folder["name"], "--db", db_listed,
        "--json", cwd=tmp_path, env=env,
    )
    assert res["returncode"] in (cli.EXIT_OK, cli.EXIT_DATA_QUALITY), res["stderr"]
    assert _is_self(db_listed, demo_folder["bssids"]) == {1}


def test_api_upload_flags_a_listed_name(demo_folder, tmp_path, monkeypatch):
    from conftest import build_client

    sentinel = _write(tmp_path / "sentinel_self_aps.txt", demo_folder["essid"] + "\n")
    monkeypatch.setenv(SELF_APS_ENV, str(sentinel))
    parts = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(demo_folder["folder"].iterdir())
        if p.is_file()
    ]
    work = tmp_path / "srv"
    work.mkdir()
    with build_client(work) as client:
        db = client.app.state.db_path
        response = client.post("/ingest", data={"name": demo_folder["name"]}, files=parts)
    assert response.status_code == 200, response.status_code
    assert _is_self(db, demo_folder["bssids"]) == {1}


def test_cli_loads_after_the_replace_snapshot_and_before_the_engine(
    demo_folder, tmp_path, monkeypatch
):
    monkeypatch.delenv("PROWL_DB", raising=False)
    sentinel = _write(tmp_path / "sentinel_self_aps.txt", NAME_A + "\n")
    db = tmp_path / "order.db"
    base = [str(demo_folder["folder"]), "--name", demo_folder["name"], "--db", str(db)]
    args = cli.build_parser().parse_args(["ingest", *base])
    assert cli.cmd_ingest(args) in (cli.EXIT_OK, cli.EXIT_DATA_QUALITY)
    assert NAME_A not in _allowlist(db)

    monkeypatch.setenv(SELF_APS_ENV, str(sentinel))
    events = []
    real_load, real_ingest = cli.load_self_aps, engine.ingest_session

    def load(db_arg, path=None):
        events.append(("load", len(cli.list_snapshots(str(db_arg)))))
        return real_load(db_arg, path)

    def ingest(db_arg, *a, **k):
        events.append(("engine", NAME_A in _allowlist(db_arg)))
        return real_ingest(db_arg, *a, **k)

    monkeypatch.setattr(cli, "load_self_aps", load)
    monkeypatch.setattr(engine, "ingest_session", ingest)
    args = cli.build_parser().parse_args(["ingest", *base, "--replace", "--force"])
    assert cli.cmd_ingest(args) in (cli.EXIT_OK, cli.EXIT_DATA_QUALITY)
    assert [e[0] for e in events] == ["load", "engine"]
    assert events[0][1] >= 1, "the self-AP load ran before the --replace snapshot"
    assert events[1][1] is True, "the engine ran before the self-AP names were loaded"
