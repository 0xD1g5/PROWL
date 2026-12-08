"""The destructive surface is censused (plan 17-08; D-398, D-401, research Pitfall 2).

Two claims, each with a positive control:

* there is exactly one engine DELETE body. A ``DELETE FROM`` literal anywhere in the
  project's own source is allowed only in a declared (file, function) with a stated reason,
  and a DELETE naming an engine table is allowed only in ``cli.delete_session_rows``;
* nothing under ``backend/`` swaps files (``os.replace``, ``os.rename``, ``shutil.move``)
  or reaches ``restore_database`` (D-401: the API only snapshots).
"""

import ast
import re

import codescan

import cli

_DELETE_RE = re.compile(r"^\s*delete\s+from\b", re.IGNORECASE)

#: (file, innermost function) -> why a DELETE FROM literal lives there.
DECLARED_DELETES = {
    (
        "cli.py",
        "delete_session_rows",
    ): "the one shared engine + beacon delete body (D-398)",
    ("prowl_beacons.py", "_store"): "beacon side tables, its own literal DELETE_ORDER",
    ("backend/saved_queries.py", "delete_saved"): "the saved-query store",
    ("backend/reports.py", "delete_report"): "the report store",
    ("backend/session_admin.py", "rename_session"): "clears the PROWL-owned label row",
    ("backend/session_admin.py", "inside"): "_tombstone_writer's label cleanup (D-422)",
    (
        "backend/crosscheck.py",
        "_compute_and_store",
    ): "recomputes its own position_check rows (plan 26-02)",
}
ENGINE_DELETE_HOME = ("cli.py", "delete_session_rows")


def _leading_text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        first = node.values[0] if node.values else None
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return None


def _delete_sites(tree):
    """``[(innermost function, text)]`` for every string literal that begins DELETE FROM."""
    found = []

    def visit(node, scope):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = node.name
        text = _leading_text(node)
        if text is not None and _DELETE_RE.match(text):
            found.append((scope, text))
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, "<module>")
    return found


def _engine_tables():
    return set(cli.expected_table_columns()) | {"session"}


def _names_engine_table(text):
    return any(
        re.match(rf"^\s*delete\s+from\s+{re.escape(t)}\b", text, re.IGNORECASE)
        for t in _engine_tables()
    )


def _scan(sources):
    """``(unknown sites, engine-table sites outside the home)`` over ``{rel: tree}``."""
    unknown, engine_outside = set(), set()
    for rel, tree in sources.items():
        for scope, text in _delete_sites(tree):
            if (rel, scope) not in DECLARED_DELETES:
                unknown.add((rel, scope))
            if _names_engine_table(text) and (rel, scope) != ENGINE_DELETE_HOME:
                engine_outside.add((rel, scope))
    return unknown, engine_outside


def _project_trees():
    return {
        str(p.relative_to(codescan.REPO)): ast.parse(p.read_text())
        for p in codescan.source_files()
    }


def test_no_second_engine_delete():
    trees = _project_trees()
    assert trees
    sites = {(rel, s) for rel, t in trees.items() for s, _ in _delete_sites(t)}
    assert ENGINE_DELETE_HOME in sites, (
        "the shared delete body was not found; census is blind"
    )
    unknown, engine_outside = _scan(trees)
    assert not unknown, f"undeclared DELETE FROM site(s) {sorted(unknown)} (D-398)"
    assert not engine_outside, (
        f"an engine table is deleted outside cli.delete_session_rows: {sorted(engine_outside)}"
    )


def test_the_delete_census_sees_a_planted_stray():
    planted = {
        "stray.py": ast.parse(
            "def go(con):\n"
            '    con.execute("DELETE FROM sighting")\n'
            '    con.execute("DELETE FROM session WHERE id = ?", (1,))\n'
        )
    }
    unknown, engine_outside = _scan(planted)
    assert unknown == {("stray.py", "go")}
    assert engine_outside == {("stray.py", "go")}
    assert (
        _delete_sites(planted["stray.py"])
        and len(_delete_sites(planted["stray.py"])) == 2
    )


def test_label_and_tombstone_deletes_are_not_engine_session_deletes():
    planted = {
        "backend/session_admin.py": ast.parse(
            "def inside(con):\n"
            '    con.execute("DELETE FROM session_label WHERE session_key = ?")\n'
            '    con.execute("DELETE FROM session_tombstone WHERE id = ?")\n'
        )
    }
    unknown, engine_outside = _scan(planted)
    assert unknown == set()
    assert engine_outside == set()


def _file_swaps(tree):
    """Line numbers of os.replace / os.rename / shutil.move calls and restore_database use."""
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            if isinstance(owner, ast.Name) and (owner.id, node.func.attr) in {
                ("os", "replace"),
                ("os", "rename"),
                ("shutil", "move"),
            }:
                hits.append(node.lineno)
        if isinstance(node, ast.Attribute) and node.attr == "restore_database":
            hits.append(node.lineno)
        if isinstance(node, ast.Name) and node.id == "restore_database":
            hits.append(node.lineno)
        if isinstance(node, ast.alias) and node.name == "restore_database":
            hits.append(getattr(node, "lineno", 0))
    return hits


def test_no_file_swap_under_backend():
    files = sorted((codescan.REPO / "backend").glob("*.py"))
    assert files
    for path in files:
        assert not _file_swaps(ast.parse(path.read_text())), (
            f"{path.name} swaps files or reaches restore_database (D-401): the API only snapshots"
        )


def test_the_file_swap_census_sees_a_planted_swap():
    planted = ast.parse(
        "import os, shutil\n"
        "from cli import restore_database\n"
        "def go(a, b):\n"
        "    os.replace(a, b)\n"
        "    os.rename(a, b)\n"
        "    shutil.move(a, b)\n"
        "    restore_database(a, b)\n"
    )
    assert len(_file_swaps(planted)) >= 4
