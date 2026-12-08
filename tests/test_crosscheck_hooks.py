"""The cross-check writer hooks and the delete-path removal (plan 26-03, D-651, D-655).

* ``cmd_ingest`` and ``ingest_confined_folder`` call ``crosscheck.write_session_crosscheck``
  after the capture-setup writer, with NO ``try`` ancestor (a side write can never restore
  a snapshot over a committed ingest) and, on the API, inside ``with ingest_lock()``; the
  API module still has no except clause;
* a Kismet ingest by CLI and by API upload leaves the same summary, ``--json`` carries it as
  a top-level ``position_check`` key (null for airodump);
* the shared delete removes the session's side rows, never creates a table, and a failed
  write is a warning, not a rollback.

Databases come from synthetic folders; no real capture is read.
"""

import ast
import sqlite3
import sys

import codescan
import pytest

sys.path.insert(0, "tests")
import conftest as c

import cli
from backend import crosscheck
from engine.interpolate import hav

CLI_MODULE = c.REPO / "cli.py"
CLI_FUNC = "cmd_ingest"
API_MODULE = c.REPO / "backend" / "ingest_service.py"
API_FUNC = "ingest_confined_folder"
HOOK = "crosscheck.write_session_crosscheck"
SETUP = "capture_setup.write_session_setup"

T0 = c.KISMET_SYNTH_T0
LAT, LON = c.SYNTHETIC_LAT, c.SYNTHETIC_LON
DPM_E = 1e-4 / hav(LAT, LON, LAT, LON + 1e-4)


def _kismet_folder(dest, name="kis", count=3):
    devices = []
    for i in range(1, count + 1):
        k = 10 * i
        peak = (LAT, LON + 10.0 * k * DPM_E, 3, T0 + k - 2)
        devices.append(
            c.kismet_device(
                c.kismet_mac(i), "Wi-Fi AP", first_time=T0, last_time=T0 + 100, peak=peak
            )
        )
    track = [(T0 + k, LAT, LON + 10.0 * k * DPM_E, 10.0) for k in range(120)]
    return c.build_kismet_capture_folder(
        dest, name, manifest=False, devices=devices, gps_fixes=track
    )


def _rows(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _tables(db):
    return {r[0] for r in _rows(db, "SELECT name FROM sqlite_master WHERE type = 'table'")}


def _hook_calls(node):
    return [
        n
        for n in ast.walk(node)
        if isinstance(n, ast.Call) and codescan._dotted(n.func) == HOOK
    ]


# --- structural pins -----------------------------------------------------------


@pytest.mark.parametrize(
    ("module", "func"), [(CLI_MODULE, CLI_FUNC), (API_MODULE, API_FUNC)], ids=["cli", "api"]
)
def test_writer_order_and_no_try_ancestor(module, func):
    order = codescan.call_order(module, func)
    assert HOOK in order, f"{func} does not call the cross-check writer"
    index = {}
    for i, name in enumerate(order):
        index.setdefault(name, i)
    assert index[SETUP] < index[HOOK]
    assert codescan.try_ancestors(module, func, "engine.ingest_session") != [], (
        "positive control: try_ancestors must see the try around the engine call"
    )
    assert codescan.try_ancestors(module, func, "write_session_crosscheck") == [], (
        "the cross-check writer sits inside a try; a side-write failure could restore a"
        " snapshot over a committed ingest"
    )


def test_api_writer_is_inside_the_ingest_lock_with_the_shared_arguments():
    func = codescan._function(API_MODULE, API_FUNC)
    locks = []
    for node in ast.walk(func):
        if isinstance(node, ast.With):
            for item in node.items:
                expr = item.context_expr
                if isinstance(expr, ast.Call) and codescan._dotted(expr.func) == "ingest_lock":
                    locks.append(node)
    assert len(locks) == 1
    assert len(_hook_calls(func)) == 1
    assert len(_hook_calls(locks[0])) == 1, "the writer is outside `with ingest_lock()`"
    for module, name in ((CLI_MODULE, CLI_FUNC), (API_MODULE, API_FUNC)):
        calls = _hook_calls(codescan._function(module, name))
        assert len(calls) == 1
        assert [ast.unparse(a) for a in calls[0].args] == ["db", "counts['session_id']"]


def test_api_module_has_no_except_clause():
    tree = ast.parse(API_MODULE.read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.Try) for n in ast.walk(tree)), "positive control"
    handlers = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
    assert handlers == [], f"backend/ingest_service.py has except clauses at {handlers}"


def test_crosscheck_tables_stay_out_of_the_engine_delete_order():
    assert set(cli.DELETE_ORDER) & set(crosscheck.DELETE_ORDER) == set()


# --- route integration -----------------------------------------------------------


def test_cli_json_carries_position_check_for_kismet(tmp_path):
    folder = _kismet_folder(tmp_path / "f")
    db = tmp_path / "k.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    pc = res["json"]["position_check"]
    assert isinstance(pc, dict)
    assert pc["ap_tested"] == 3 and pc["ap_no_fix"] == 0
    assert "method_version" in pc
    assert "position_check_summary" in _tables(db)
    assert "position_check" not in res["json"]["session"]


def test_cli_json_position_check_is_null_for_airodump(tmp_path):
    folder = c.build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "a.db"
    res = c.run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert res["json"]["position_check"] is None
    assert "position_check" not in _tables(db) or (
        _rows(db, "SELECT count(*) FROM position_check")[0][0] == 0
    )


def test_api_upload_writes_the_same_summary(tmp_path):
    folder = _kismet_folder(tmp_path / "f")
    cli_db = tmp_path / "cli.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", cli_db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    parts = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(folder.iterdir())
        if p.is_file()
    ]
    with c.build_client(tmp_path / "api") as client:
        db = client.app.state.db_path
        response = client.post("/ingest", data={"name": "kis"}, files=parts)
    assert response.status_code == 200, response.text
    sql = (
        "SELECT ap_tested, ap_no_fix, ap_offset_p50_s, ap_residual_max_m, method_version"
        " FROM position_check_summary"
    )
    assert _rows(db, sql) == _rows(cli_db, sql)
    assert len(_rows(db, sql)) == 1


def test_a_failed_crosscheck_write_is_a_warning_and_never_a_rollback(tmp_path):
    folder = _kismet_folder(tmp_path / "f")
    db = tmp_path / "p.db"
    clean = tmp_path / "clean.db"
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", clean, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    res = c.run_prowl("ingest", folder, "--name", "kis", "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE crosscheck_schema SET version = 99")
    con.close()
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, "--json", "--replace", cwd=tmp_path
    )
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert "cross-check" in res["stderr"]
    assert "restor" not in res["stderr"].lower()
    for table in ("session", "ap_session", "sighting"):
        sql = "SELECT count(*) FROM " + table
        assert _rows(db, sql) == _rows(clean, sql), table


# --- delete path -----------------------------------------------------------------


def test_delete_removes_only_that_sessions_rows(tmp_path):
    db = tmp_path / "two.db"
    for name, count in (("kisa", 3), ("kisb", 2)):
        folder = _kismet_folder(tmp_path / name, name, count)
        res = c.run_prowl("ingest", folder, "--name", name, "--db", db, "--json", cwd=tmp_path)
        assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert _rows(db, "SELECT count(*) FROM position_check_summary")[0][0] == 2
    ids = [r[0] for r in _rows(db, "SELECT id FROM session ORDER BY id")]
    cli.delete_session_rows(str(db), [ids[0]])
    assert _rows(db, "SELECT session_id FROM position_check_summary") == [(ids[1],)]
    assert {r[0] for r in _rows(db, "SELECT session_id FROM position_check")} == {ids[1]}


def test_replace_leaves_exactly_one_summary_row(tmp_path):
    folder = _kismet_folder(tmp_path / "f")
    db = tmp_path / "r.db"
    for extra in ((), ("--replace",)):
        res = c.run_prowl(
            "ingest", folder, "--name", "kis", "--db", db, "--json", *extra, cwd=tmp_path
        )
        assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert _rows(db, "SELECT count(*) FROM position_check_summary")[0][0] == 1
    assert _rows(db, "SELECT count(*) FROM session")[0][0] == 1


def test_delete_never_creates_the_crosscheck_tables(tmp_path):
    import engine

    folder = c.build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "old.db"
    stats = engine.ingest_session(str(db), str(folder), "synth")
    names = {"position_check", "position_check_summary", "crosscheck_schema"}
    assert not names & _tables(db), "precondition"
    cli.delete_session_rows(str(db), [stats["session_id"]])
    assert _rows(db, "SELECT count(*) FROM session")[0][0] == 0
    assert not names & _tables(db), "the delete path created a cross-check table"
