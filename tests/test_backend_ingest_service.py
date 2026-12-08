"""Unit tests for `backend/ingest_service.py`: the order, the ungatedness, the refusal.

Every test here MUTATES -- it ingests into a database, or holds a process-wide lock --
so each one builds its own folder and its own database path under its own `tmp_path`.
Nothing here shares a database with another test. `fixtures/` is READ ONLY: the
mislabeled-`.meta` arm rewrites a copy that `build_synthetic_folder` produced, never
the fixture tree itself.

**The structural arms and the behaviour arms are both kept, and they are not
redundant.** The measured proof is 02-08's mutation M3c: sliding a protected `try`
below a call passed BOTH behaviour tests and was caught only by an AST criterion. A
behaviour test can only observe what this one fixture happens to make observable; the
AST criteria hold for every input, including the ones nobody wrote a fixture for.

The `call_order` chain below resolves the ambiguity `03-VALIDATION.md` records as gap
G3. `codescan._dotted` returns the SOURCE spelling of a call target, so the import
style decides the form: under `import cli` every CLI-sourced name would read as
`cli.X`, and under `from cli import ...` it reads bare. `backend/ingest_service.py`
imports the CLI helpers and the guard by NAME and the engine as a MODULE -- exactly as
`cli.py` itself does -- so the chain is bare for the CLI and guard names and dotted for
the two engine calls. That is one consistent rule, stated here so the criterion cannot
be read as a mixture.

No capture-derived value is written into this file. The mislabeled-`.meta` folder is
built by `build_synthetic_folder` from invented bytes (D-783), and
the offending `session_id` is derived from what the test itself wrote.
"""

import ast
import os
import pathlib
import sqlite3

import codescan
import pytest
from conftest import (
    SYNTH_STAMP,
    build_synthetic_folder,
)

from backend.ingest_service import ingest_confined_folder
from prowl_guards import GuardError

MODULE = pathlib.Path(__file__).resolve().parents[1] / "backend" / "ingest_service.py"
FUNC = "ingest_confined_folder"

#: The order `cli.py::cmd_ingest` establishes, each position defended by a recorded
#: defect. Written as a sequence so the test asserts a CHAIN of `<` comparisons rather
#: than a set membership: a set would pass on a function that called everything in the
#: wrong order, which is the whole thing being pinned.
EXPECTED_CHAIN = (
    "prowl_collectors.detect",
    "check_schema_version",
    "reconcile_session_identity",
    "check_increment_spellings",
    "capture_tz_offset_min",
    "find_session_id",
    "engine_view",
    "engine.ingest_session",
    "engine.interpolate_positions",
    "session_position_counts",
    # 07.1 D-130: the shared beacon parse, after the session-scoped re-query (it
    # needs counts["session_id"]) and before the warnings are assembled (its
    # warnings join them, D-132).
    # 21-04 D-536: the capture-setup writer sits right before the beacon parse.
    "capture_setup.write_session_setup",
    "prowl_beacons.parse_session_beacons",
    "silent_log_warning",
    "data_quality_warnings",
    "schemas.ingest_report",
)


def _db_state(db):
    """`(session rows, sighting count)` for a database the code may never have made.

    **A missing file IS zero rows, and that is stated so the zero is not read as
    vacuous.** `reconcile_session_identity` raises BEFORE `engine.ingest_session` is
    called, and `ingest_session` is what opens sqlite3 and applies the schema, so on a
    refusal the file is never created at all -- the absence is ESTABLISHED by the
    refusal, not assumed by the reader. The tables are looked up in `sqlite_master`
    rather than assumed, so a database that exists without a schema also reports zero
    instead of raising an `OperationalError` a reader might mistake for a swallowed
    query. Shape taken from `tests/test_guardrails.py::_module_db_state`.
    """
    if not os.path.exists(db):
        return [], 0
    con = sqlite3.connect(str(db))
    try:
        present = {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        rows = (
            con.execute("SELECT session_key, name FROM session").fetchall()
            if "session" in present
            else []
        )
        sightings = (
            con.execute("SELECT count(*) FROM sighting").fetchone()[0]
            if "sighting" in present
            else 0
        )
    finally:
        con.close()
    return rows, sightings


def _mislabel_meta(folder, name, wrong_name):
    """Rewrite the folder's `.meta` `session_id=` line to belong to `wrong_name`.

    Returns the key the folder now declares. The value is DERIVED from what
    `build_synthetic_folder` just wrote -- its invented stamp, ``SYNTH_STAMP`` --
    so no capture-derived string is spelled in this file, and the test asserts against
    the identity it created rather than against a constant that could drift.
    """
    meta = pathlib.Path(folder) / f"{name}-{SYNTH_STAMP}.meta"
    text = meta.read_text()
    declared = f"{wrong_name}-{SYNTH_STAMP}"
    out = []
    for line in text.splitlines(keepends=True):
        if line.startswith("session_id="):
            out.append(f"session_id={declared}\n")
        else:
            out.append(line)
    meta.write_text("".join(out))
    return declared


# --- structural arms --------------------------------------------------------


def test_call_order_matches_cmd_ingest():
    """The guards run BEFORE the engine call, proven by structure and not by behaviour.

    This is the D-44 before-the-engine-call evidence, and it exists because behaviour
    cannot supply it: 02-08's M3c slid a protected `try` below a call and both
    behaviour tests stayed green. `codescan.call_order` sorts by `(lineno, col_offset)`,
    so this compares STATEMENT SEQUENCE, not tree shape and not source offsets of
    strings -- a comment mentioning `check_schema_version` cannot satisfy it, because
    `call_order` reads calls only.

    `check_schema_version` before `engine.ingest_session` is the one with a destroyed-
    evidence failure mode: `schema.sql`'s tail PRAGMA re-stamps `user_version` on every
    call, so after the engine has run a downgrade is undetectable (D-21 / WR-02).
    """
    order = codescan.call_order(MODULE, FUNC)
    # Anti-vacuity, ahead of the chain: every comparison below is over an index
    # mapping, and an index mapping built from an empty call list would make the
    # chain unreachable rather than false. A module that failed to parse, or a
    # renamed function, must fail HERE.
    assert order, f"codescan.call_order found no call in {FUNC}: the chain below would be vacuous"
    index = {name: i for i, name in enumerate(order)}
    missing = [name for name in EXPECTED_CHAIN if name not in index]
    assert missing == [], (
        f"{FUNC} does not call {missing}; the ordering chain below would compare"
        f" indices that do not exist. Calls found, in source order: {order}"
    )

    assert index["prowl_collectors.detect"] < index["check_schema_version"], (
        f"D-540: the collector gate must run before any database open: {order}"
    )
    assert index["check_schema_version"] < index["reconcile_session_identity"], (
        f"check_schema_version must run before reconcile_session_identity: {order}"
    )
    assert index["reconcile_session_identity"] < index["capture_tz_offset_min"] < index[
        "engine.ingest_session"
    ], (f"the offset is derived after the identity guard and before the engine call: {order}")
    assert index["find_session_id"] < index["engine.ingest_session"], (
        f"the duplicate pre-check runs before the engine call (R-12-3): {order}"
    )
    assert index["reconcile_session_identity"] < index["engine.ingest_session"], (
        "reconcile_session_identity must run BEFORE the engine call (D-46): once"
        f" ingest_session has written rows the refusal is too late. {order}"
    )
    assert index["engine.ingest_session"] < index["engine.interpolate_positions"], (
        f"interpolation runs on what the ingest wrote: {order}"
    )
    assert index["engine.interpolate_positions"] < index["session_position_counts"], (
        "D-28: the session-scoped re-query must happen AFTER the DB-wide"
        f" interpolation pass, or it reports pre-interpolation tiers. {order}"
    )
    assert index["session_position_counts"] < index["data_quality_warnings"], (
        f"the warnings read counts['has_track'], so the counts come first: {order}"
    )
    assert index["data_quality_warnings"] < index["schemas.ingest_report"], (
        f"the report carries the warnings array, so the warnings come first: {order}"
    )
    # And the whole chain in one comparison, so a future reordering that satisfies
    # each pairwise claim by inserting a call between them still fails.
    positions = [index[name] for name in EXPECTED_CHAIN]
    assert positions == sorted(positions), (
        f"{FUNC} does not call {list(EXPECTED_CHAIN)} in that order: {order}"
    )


def test_reconcile_session_identity_is_gated_on_nothing():
    """D-46: the identity check is UNCONDITIONAL, asserted over the statement chain.

    `codescan.call_guards` walks the enclosing `if`/`while` chain of each call site and
    returns the `ast.unparse` of every guarding test, outermost first. An empty result
    therefore means "always reached" -- which is why the first assertion establishes
    that the call happens at all. Without it, deleting the call entirely would satisfy
    the emptiness claim, and that is the same vacuity a `grep` for `if` would have.

    A `grep` would also be wrong in the other direction: this module's own comment
    explains that the call is NOT gated on a replace flag, and a substring scan for
    `args.replace` or for `if` near the call would be satisfied -- or flipped -- by
    that comment. The tree cannot be argued with.

    The rule matters because the harm is not the replace path. The internally
    inconsistent row -- a `session_key` that does not belong to its `name` -- lands on
    the ordinary FIRST-INGEST path too, where nothing is deleted, and this phase's
    `GET /sessions` and Phase 04's map are what render it.
    """
    order = codescan.call_order(MODULE, FUNC)
    assert "reconcile_session_identity" in order, (
        f"{FUNC} never calls reconcile_session_identity, so the ungatedness claim"
        f" below would be vacuously true. Calls found: {order}"
    )
    guards = codescan.call_guards(MODULE, FUNC, "reconcile_session_identity")
    assert guards == [], (
        "reconcile_session_identity is reached only under"
        f" {guards}; D-46 requires it ungated on BOTH routes. A flag that skips the"
        " identity check is a flag that re-opens AR-2-11 at the newest entry point"
    )


def test_no_delete_path_exists_in_the_convergence_module():
    """T-03-21: `POST /ingest` cannot delete a row, because no delete is reachable.

    Read off the module's whole AST call set rather than the one function, so a helper
    added beside the convergence function is in scope too. The names are matched on
    their LAST dotted component, so `cli.replace_session`, `cli.delete_session_rows`, a bare `replace_session`
    from a `from cli import ...`, and `something.replace_session` are all caught.
    """
    names = {c.name for c in codescan.scoped_calls(MODULE)}
    assert names, "codescan.scoped_calls found no call: the emptiness claim below would be vacuous"
    destructive = sorted(
        n
        for n in names
        if n.split(".")[-1]
        in {"replace_session", "delete_session_rows", "backup_database", "restore_database"}
    )
    assert destructive == [], (
        f"backend/ingest_service.py reaches a delete path: {destructive}. This phase's"
        " ingest route has no replace flag; if one is added, 02-08's findings bind"
        " (a sqlite3.Connection.backup snapshot, never shutil.copy2, plus WR-05)"
    )


def test_no_blind_handler_and_the_finally_names_are_bound_at_the_top_level():
    """T-02-39: `except Exception` count is 0, and the `finally` cannot mask an error.

    The count is taken through `codescan.count_code_occurrences`, which strips comments
    AND blanks string literals, so the module's own paragraph explaining why
    `except Exception` is absent cannot satisfy the criterion it explains. Lint is NOT
    what stops it -- measured for this plan, ruff PERMITS
    `except Exception as e: raise ... from e` -- so this assertion is the guard.

    The second arm is the CR-03 initialisation rule read off the tree: every name the
    `finally` body reads must be assigned at the FUNCTION's top level, not inside the
    `try`. The measured failure mode is exact: with only the flag initialisation
    removed, `cli.py`'s `finally` raised `UnboundLocalError`, and that exception MASKED
    the in-flight error -- reproducing the whole harm inside the fix for it.
    """
    assert codescan.count_code_occurrences(MODULE, "except Exception") == 0, (
        "backend/ingest_service.py widened a handler to Exception. An unhandled"
        " exception already becomes Starlette's 500, so this buys nothing and"
        " launders every programming bug into a tidy 500 (T-02-39)"
    )
    assert codescan.count_code_occurrences(MODULE, "finally") >= 1, (
        "the cleanup/diagnostic block must be a `finally`, never an `except` over"
        " enumerated classes: `finally` covers BaseException, and Ctrl-C during a"
        " long ingest is the routine D-31 interruption (CR-03)"
    )

    func = codescan._function(MODULE, FUNC)
    tries = [n for n in ast.walk(func) if isinstance(n, ast.Try) and n.finalbody]
    assert tries, f"{FUNC} has no try/finally: the name-binding claim below is vacuous"

    # Names assigned at the FUNCTION's top level -- direct children of the body, so an
    # assignment nested inside the `try` does not count.
    top_level = set()
    for stmt in func.body:
        for target in getattr(stmt, "targets", []):
            if isinstance(target, ast.Name):
                top_level.add(target.id)
    params = {a.arg for a in [*func.args.args, *func.args.kwonlyargs]}

    for node in tries:
        read = {
            n.id
            for stmt in node.finalbody
            for n in ast.walk(stmt)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        local_reads = {n for n in read if n in _local_names(func)}
        unbound = sorted(local_reads - top_level - params)
        assert unbound == [], (
            f"the `finally` in {FUNC} reads {unbound}, which is/are assigned inside the"
            " protected `try`. On a failure path that name is unbound, the `finally`"
            " raises UnboundLocalError, and that exception MASKS the in-flight error"
            " (CR-03, measured in cli.py)"
        )


def _local_names(func):
    """Every name assigned anywhere inside `func`, i.e. its local variables.

    Used to tell a module-level import (`_LOG`, `_named_path`) apart from a local the
    `finally` could find unbound. Only locals can raise `UnboundLocalError`, so
    including globals in that check would make it fail against correct code.
    """
    names = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return names


# --- behaviour arms ---------------------------------------------------------


def test_mislabeled_meta_is_refused_before_the_engine_runs(tmp_path):
    """CR-04 / T-02-24 / D-46: a `.meta` that belongs to another name lands NOTHING.

    The refusal is asserted on the DATABASE, not only on the exception type. That is
    the 03-11 lesson in its general form: a guard that reports correctly and enforces
    nothing passes every status assertion. Here the consequence is the absence of a
    `session` row, and the absence is ESTABLISHED rather than assumed -- the refusal
    happens before `engine.ingest_session`, which is what creates the file at all, so
    `_db_state` reports zero on a database that was never opened.

    The folder is built from bytes sliced out of `fixtures/` and its `.meta` is then
    rewritten, so the offending identity is one this test authored.
    """
    folder = build_synthetic_folder(tmp_path / "folder", name="alpha")
    declared = _mislabel_meta(folder, "alpha", "beta")
    db = tmp_path / "prowl.db"

    with pytest.raises(GuardError) as caught:
        ingest_confined_folder(str(db), str(folder), "alpha")

    assert caught.value.operand == "session_id", (
        "the operand is session_id: the value came from the capture's .meta, not from"
        f" the declared name, and naming `name` sends the operator to the wrong remedy"
        f" (got {caught.value.operand!r})"
    )
    assert caught.value.session_key == declared

    rows, sightings = _db_state(db)
    assert rows == [], (
        f"a mislabeled capture folder must land NOTHING; the database holds {rows}."
        " A guard that raises after the engine has written rows has reported"
        " correctly and enforced nothing"
    )
    assert sightings == 0
