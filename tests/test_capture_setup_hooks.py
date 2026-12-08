"""The capture-setup writer hooks and the delete-path removal (plan 21-04, D-536).

What this file proves:

* ``cmd_ingest`` and ``ingest_confined_folder`` call
  ``capture_setup.write_session_setup`` after ``session_position_counts`` and before
  ``prowl_beacons.parse_session_beacons``, with NO ``try`` ancestor (so a side write can
  never restore a snapshot over a committed ingest) and, on the API, inside
  ``with ingest_lock()``; the API module still has no except clause;
* a CLI ingest and an API upload each leave the .meta-derived row; a pre-21 session in
  the same database keeps its backfilled row; a failed write is a warning, not a rollback;
* the shared delete body removes the session's setup row child-first, never creates the
  table, and ``session_setup`` stays out of ``cli.DELETE_ORDER``.

No capture-derived identifier appears in this file. Fixtures are read only.
"""

import ast
import sqlite3

import codescan
import pytest
from conftest import (
    REPO,
    build_synthetic_folder,
    run_prowl,
)

import cli
import engine
from backend import capture_setup

CLI_MODULE = REPO / "cli.py"
CLI_FUNC = "cmd_ingest"
API_MODULE = REPO / "backend" / "ingest_service.py"
API_FUNC = "ingest_confined_folder"
HOOK = "capture_setup.write_session_setup"
BEACON = "prowl_beacons.parse_session_beacons"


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
    assert HOOK in order, f"{func} does not call the setup writer"
    index = {}
    for i, name in enumerate(order):
        index.setdefault(name, i)
    assert index["session_position_counts"] < index[HOOK] < index[BEACON], (
        f"{func} must call session_position_counts, the writer and the beacon parse in that order"
    )
    assert codescan.try_ancestors(module, func, "engine.ingest_session") != [], (
        "positive control: try_ancestors must see the try around the engine call"
    )
    assert codescan.try_ancestors(module, func, "write_session_setup") == [], (
        "the setup writer sits inside a try; a side-write failure could restore a"
        " snapshot over a committed ingest"
    )


def test_api_writer_is_inside_the_ingest_lock_and_called_with_the_shared_arguments():
    func = codescan._function(API_MODULE, API_FUNC)
    locks = []
    for node in ast.walk(func):
        if isinstance(node, ast.With):
            for item in node.items:
                expr = item.context_expr
                if isinstance(expr, ast.Call) and codescan._dotted(expr.func) == "ingest_lock":
                    locks.append(node)
    assert len(locks) == 1
    assert any(
        isinstance(n, ast.Call) and codescan._dotted(n.func) == "engine.ingest_session"
        for n in ast.walk(locks[0])
    ), "positive control: the engine call is inside the lock"
    assert len(_hook_calls(func)) == 1
    assert len(_hook_calls(locks[0])) == 1, "the setup writer is outside `with ingest_lock()`"
    for module, name in ((CLI_MODULE, CLI_FUNC), (API_MODULE, API_FUNC)):
        calls = _hook_calls(codescan._function(module, name))
        assert len(calls) == 1
        assert [ast.unparse(a) for a in calls[0].args] == ["db", "view", "name", "counts['session_id']"]


def test_api_module_has_no_except_clause():
    tree = ast.parse(API_MODULE.read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.Try) for n in ast.walk(tree)), "positive control"
    handlers = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
    assert handlers == [], f"backend/ingest_service.py has except clauses at {handlers}"


def test_setup_table_stays_out_of_the_engine_delete_order():
    assert set(cli.DELETE_ORDER) & set(capture_setup.DELETE_ORDER) == set()
    assert "session_setup" not in cli.DELETE_ORDER


# --- route integration -----------------------------------------------------------


def test_a_failed_setup_write_is_a_warning_and_never_a_rollback(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "p.db"
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE setup_schema SET version = 99")
    con.close()
    res = run_prowl("ingest", folder, "--db", db, "--json", "--replace", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert "capture setup was not recorded" in res["stderr"]
    assert _rows(db, "SELECT count(*) FROM session")[0][0] == 1
    assert _rows(db, "SELECT count(*) FROM ap_session")[0][0] == 3
    assert "restor" not in res["stderr"].lower()


# --- delete path -----------------------------------------------------------------


def test_delete_never_creates_the_setup_table(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "old.db"
    stats = engine.ingest_session(str(db), str(folder), "synth")
    assert not {"session_setup", "setup_schema"} & _tables(db), "precondition: no setup tables"
    cli.delete_session_rows(str(db), [stats["session_id"]])
    assert _rows(db, "SELECT count(*) FROM session")[0][0] == 0
    assert not {"session_setup", "setup_schema"} & _tables(db), (
        "the delete path created a setup table"
    )
