"""Tests for the one read-only immutable .kismet opener (plan 22-01, D-544, D-553)."""

import ast
import hashlib
import pathlib
import sqlite3
import types

import codescan
import pytest
from conftest import (
    build_kismet_db,
)

from engine import kismet
from engine.kismet import (
    SIDECAR_SUFFIXES,
    KismetHardeningUnavailable,
    KismetOpenRefused,
    open_readonly,
)

KISMET_ROW = ("2025.09.0", 9, "kismetlog")
ROW_SQL = "SELECT kismet_version, db_version, db_module FROM KISMET"


def _digest(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def _connect_spy(monkeypatch):
    calls = []
    real = sqlite3.connect

    def spy(*a, **kw):
        calls.append((a, kw))
        return real(*a, **kw)

    monkeypatch.setattr(kismet.sqlite3, "connect", spy)
    return calls


def test_open_readonly_reads_the_kismet_row(tmp_path):
    db = build_kismet_db(tmp_path / "a.kismet")
    con = open_readonly(db)
    try:
        assert con.execute(ROW_SQL).fetchone() == KISMET_ROW
    finally:
        con.close()


@pytest.mark.parametrize("suffix", SIDECAR_SUFFIXES)
def test_open_readonly_refuses_each_sidecar(tmp_path, monkeypatch, suffix):
    db = build_kismet_db(tmp_path / "a.kismet")
    pathlib.Path(str(db) + suffix).write_bytes(b"")
    calls = _connect_spy(monkeypatch)
    with pytest.raises(KismetOpenRefused) as exc:
        open_readonly(db)
    assert exc.value.args[0] == suffix
    assert calls == []


def test_open_readonly_checks_beside_the_resolved_target(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    build_kismet_db(b / "real.kismet")
    (a / "link.kismet").symlink_to(b / "real.kismet")
    (b / "real.kismet-journal").write_bytes(b"")
    with pytest.raises(KismetOpenRefused):
        open_readonly(a / "link.kismet")
    (b / "real.kismet-journal").unlink()
    (a / "link.kismet-journal").write_bytes(b"")
    con = open_readonly(a / "link.kismet")
    try:
        assert con.execute(ROW_SQL).fetchone() == KISMET_ROW
    finally:
        con.close()


def test_open_readonly_cannot_write(tmp_path):
    db = build_kismet_db(tmp_path / "a.kismet")
    before = _digest(db)
    con = open_readonly(db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            con.execute("CREATE TABLE t(x)")
    finally:
        con.close()
    assert _digest(db) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.kismet"]


def test_open_readonly_hardening_applied(tmp_path):
    db = build_kismet_db(tmp_path / "a.kismet")
    con = open_readonly(db)
    try:
        assert con.getconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA) is False
        assert con.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER) is False
        assert con.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_VIEW) is False
        assert con.execute("PRAGMA mmap_size").fetchone()[0] == 0
    finally:
        con.close()


def test_hardening_is_available_on_this_interpreter():
    assert kismet._hardening_available() is True


@pytest.mark.parametrize(
    "missing",
    [
        "setconfig",
        "SQLITE_DBCONFIG_TRUSTED_SCHEMA",
        "SQLITE_DBCONFIG_ENABLE_TRIGGER",
        "SQLITE_DBCONFIG_ENABLE_VIEW",
    ],
)
def test_open_readonly_refuses_without_hardening_api(tmp_path, monkeypatch, missing):
    db = build_kismet_db(tmp_path / "a.kismet")
    calls = []

    def spy(*a, **kw):
        calls.append((a, kw))
        raise AssertionError("connect must not be reached")

    names = {n: getattr(sqlite3, n) for n in kismet._HARDENING_FLAGS}
    if missing == "setconfig":
        connection = type("Connection", (), {})
    else:
        del names[missing]
        connection = sqlite3.Connection
    stand_in = types.SimpleNamespace(Connection=connection, connect=spy, **names)
    monkeypatch.setattr(kismet, "sqlite3", stand_in)
    with pytest.raises(KismetHardeningUnavailable) as exc:
        open_readonly(db)
    assert "Python 3.12" in str(exc.value)
    assert calls == []


def test_open_readonly_survives_hostile_path_characters(tmp_path):
    d = tmp_path / "we?ird #dir%20 x"
    d.mkdir()
    db = build_kismet_db(d / "a b?#%20.kismet")
    con = open_readonly(db)
    try:
        assert con.execute(ROW_SQL).fetchone() == KISMET_ROW
    finally:
        con.close()


def test_open_readonly_missing_file_creates_nothing(tmp_path):
    target = tmp_path / "absent.kismet"
    with pytest.raises(sqlite3.OperationalError):
        open_readonly(target).execute("SELECT 1")
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def _immutable_sites():
    found = set()
    for path in codescan.source_files():
        tree = ast.parse(pathlib.Path(path).read_text(encoding="utf-8"))
        rel = pathlib.Path(path).relative_to(codescan.REPO).as_posix()

        def visit(node, scope, rel=rel):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = node.name
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and "immutable=1" in node.value
            ):
                found.add((rel, scope))
            for child in ast.iter_child_nodes(node):
                visit(child, scope, rel)

        visit(tree, "<module>")
    return found


def test_immutable_opener_census():
    declared = {("cli.py", "_open_snapshot_ro"), ("engine/kismet.py", "open_readonly")}
    found = _immutable_sites()
    assert found, "census found no immutable=1 literal at all: it is vacuous"
    assert not (found - declared), (
        f"undeclared immutable=1 sites: {sorted(found - declared)}"
    )
    assert not (declared - found), (
        f"declared sites that vanished: {sorted(declared - found)}"
    )


def test_engine_kismet_connects_only_in_open_readonly():
    """engine/kismet.py has exactly two connect sites (operator decision 2026-10-17).

    open_readonly opens the capture (immutable, hardened). check_kismet_schema opens the
    PROWL database ?mode=ro for the read-only side-schema check before any --replace
    snapshot or delete (D-588, plan 24-21). Any other connect site fails this census.
    """
    path = codescan.REPO / "engine" / "kismet.py"
    sites = [
        c
        for c in codescan.scoped_calls(path)
        if c.name in ("sqlite3.connect", "connect")
    ]
    assert len(sites) == 2, sites
    assert sorted(s.scope for s in sites) == ["check_kismet_schema", "open_readonly"]


def test_engine_kismet_imports_stdlib_only():
    path = codescan.REPO / "engine" / "kismet.py"
    mods = codescan.imported_modules(path)
    assert mods, "imported_modules found nothing: the check below is vacuous"
    bad = sorted(m for m in mods if m.startswith(("cli", "backend", "prowl_")))
    assert bad == [], bad
    assert "__main__" not in path.read_text(encoding="utf-8")


# Phase 23 adds its engine/kismet.py ingest scope consciously (D-544).
OPEN_READONLY_CALLERS = {
    ("prowl_collectors.py", "_read_kismet_header"),
    # 23-03: the ingest reader, declared consciously (D-544)
    ("engine/kismet.py", "read_capture"),
}


def test_open_readonly_callers_equal_the_declared_set():
    found = set()
    for path in codescan.source_files():
        rel = pathlib.Path(path).relative_to(codescan.REPO).as_posix()
        for call in codescan.scoped_calls(path):
            if call.name.split(".")[-1] == "open_readonly":
                found.add((rel, call.scope))
    assert found, "census found no open_readonly call at all: it is vacuous"
    undeclared = found - OPEN_READONLY_CALLERS
    vanished = OPEN_READONLY_CALLERS - found
    assert undeclared == set(), (
        f"undeclared open_readonly callers {sorted(undeclared)}: D-544 allows one"
    )
    assert vanished == set(), (
        f"declared open_readonly callers vanished: {sorted(vanished)}"
    )
