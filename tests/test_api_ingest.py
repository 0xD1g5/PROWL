"""``POST /ingest``: the API-02 / API-03 contract, and the two invisible decisions.

Begun in plan 03-13 with two smoke rows and the structural criteria for D-53 (the
handler is a plain ``def``) and D-48 (no route declares a ``db`` parameter);
COMPLETED in plan 03-14 with ROADMAP criterion 3 as an exact whole-table row diff,
criterion 2's pinned ref-drive figures over HTTP, twelve refusal rows, and the tier
split asserted against the CLI's own constants and its own warning function.

**The twelve refusal rows are not duplicates of the unit tests, and the distinction
is the whole reason they exist.** ``tests/test_backend_config.py``,
``tests/test_backend_staging.py`` and ``tests/test_backend_limits.py`` prove that
each RULE is correct. These rows prove each rule is REACHED from the HTTP boundary
-- which is precisely the gap CR-01 exploited, where a correct guard existed and one
entry point did not call it. A rule with no caller fails nothing when it is deleted,
so each row carries its own isolating mutation, and ``free-space`` in particular
exists because deleting ``backend.limits.free_space_ok``'s call site turned nothing
red anywhere in this phase before it.

**Every assertion is on ``response.status_code``, on parsed JSON, or on the AST.**
Never on a substring of a human message. That is ``run_prowl``'s rule carried to HTTP:
a reworded message must not be able to turn a test red, and -- the direction that
actually matters -- a flag that is parsed but not honoured must never pass by saying
it was.

**The two structural criteria exist because their subjects are invisible to
behaviour.** An ``async def`` ingest handler returns exactly the same body with exactly
the same status; what changes is that a multi-minute ingest blocks the event loop and
the size ceiling loses the tier it works at. A per-request ``db`` field would likewise
answer every smoke row here while reopening the surface ``WR-05`` closed. Neither is
observable through a response, so neither is asserted through one.

The fixture is COPIED into the capture root rather than ingested in place, because
confinement requires the folder to resolve inside the configured root. That copy costs
nothing: 03-12 measured a copied ingest and an in-place ingest byte-identical across
all 11 tables.

No capture-derived value appears in this file. The session name and the tier are the
only identifiers used.
"""

import ast
import os
import pathlib
import shutil
import sqlite3
import time

import pytest
from conftest import (
    STAGING_DIRNAME,
    build_client,
    build_synthetic_folder,
)

import cli
from backend import app, config, db
from backend.ingest_service import ingest_confined_folder

HTTP_OK = 200

APP_SOURCE = "backend/app.py"


def _app_functions():
    """Every function definition in ``backend/app.py``, as AST nodes, keyed by name.

    Read over the ast rather than by importing, so a docstring that MENTIONS ``async``
    or ``db`` cannot satisfy or falsify anything below.
    """
    tree = ast.parse(pathlib.Path(APP_SOURCE).read_text(encoding="utf-8"))
    return {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def test_the_ingest_handler_is_a_plain_def_and_not_a_coroutine(tmp_path):
    """D-53, asserted over the AST, because it is invisible to every behaviour row.

    **The handler is DISCOVERED through the route table, not named**: the endpoint
    registered for ``/ingest`` reports its own function name, and that name is then
    looked up in the module's AST. Hardcoding the name here would let a rename retire
    the criterion silently, which is the vacuous-gate shape this suite exists to
    prevent.

    What an ``async def`` would cost, since nothing else here would notice it: FastAPI
    dispatches a plain ``def`` with ``run_in_threadpool`` and awaits a coroutine
    handler directly on the event loop, so a multi-minute ingest would block every
    other request -- including the read routes WAL exists to keep answerable -- and
    D-51's size ceiling would lose the tier at which it can count bytes as they arrive.
    """
    with build_client(tmp_path) as client:
        routes = [r for r in client.app.routes if getattr(r, "path", None) == "/ingest"]
        assert len(routes) == 1, (
            f"expected exactly one /ingest route, found {len(routes)}: the discovery"
            " below would be reading the wrong endpoint or none at all"
        )
        handler_name = routes[0].endpoint.__name__

    node = _app_functions().get(handler_name)
    assert node is not None, (
        f"the /ingest endpoint is named {handler_name!r} but no function of that name"
        f" exists in {APP_SOURCE}: this criterion is measuring nothing"
    )
    assert isinstance(node, ast.FunctionDef), (
        f"{handler_name} is an {type(node).__name__}, not a plain FunctionDef."
        " D-53 requires a non-async handler so FastAPI dispatches the ingest through"
        " its threadpool; an async handler blocks the event loop for the whole ingest"
        " and every smoke row in this file would still pass"
    )


def test_no_function_in_the_app_module_declares_a_db_parameter():
    """D-48 / T-03-18: the database path is startup state, never a request field.

    Asserted over EVERY function in the module and over every argument position --
    positional-only, ordinary, keyword-only, ``*args`` and ``**kwargs`` -- rather than
    over the three route handlers, because a helper that took a ``db`` and was called
    with a request value would reopen the same surface one call away from a route.

    Anti-vacuity first: an "absent everywhere" claim over an empty derivation passes
    while measuring nothing.
    """
    functions = _app_functions()
    assert functions, (
        f"no function definitions were parsed out of {APP_SOURCE}: the absence claim"
        " below would be satisfied by an empty derivation"
    )

    offenders = []
    for name, node in functions.items():
        args = node.args
        every = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        every += [a for a in (args.vararg, args.kwarg) if a is not None]
        offenders += [(name, a.arg) for a in every if a.arg == "db"]

    assert offenders == [], (
        f"these functions in {APP_SOURCE} declare a 'db' parameter: {offenders}."
        " The path is fixed at server startup through cli.resolve_db_path(None) and"
        " held in application state; a per-request db would let the caller choose"
        " which database a future delete lands in (WR-05)"
    )


# ---------------------------------------------------------------------------
# Plan 03-14, task 1: the two routes produce identical rows.
#
# ROADMAP success criterion 3 -- "the upload route produces the same result as
# the folder path" -- is settled below as an EXACT whole-table row diff across
# every table `engine/schema.sql` creates, with exactly ONE excluded column. It
# is not a count comparison. Research measured the strong form directly (ref-drive
# ingested from `fixtures/` and from a staged copy produced byte-identical rows
# in all 11 tables once `session.ingested_utc` is excluded), and a criterion must
# not be weaker than the evidence that is available for it.
# ---------------------------------------------------------------------------

#: The ONLY column excluded from the whole-table diff, and the reason.
#:
#: ``session.ingested_utc`` is a wall-clock stamp taken when the row is written;
#: two ingests separated by four seconds cannot produce the same value and no
#: property of this project wants them to. Every other column in every other
#: table is compared. The set is asserted to have exactly this one entry by
#: :func:`test_the_diff_excludes_exactly_one_column`, so a future exclusion
#: cannot be slipped in to make a failing diff pass.
DIFF_EXCLUSIONS = frozenset({("session", "ingested_utc")})


EXPECTED_TABLE_COUNT = 11

#: The number of refusal rows this plan contracts. A count, asserted, because a
#: parametrized table that quietly lost an entry runs green with fewer rows.
EXPECTED_REFUSAL_ROWS = 12


def _session_count(db_path):
    """Return the number of ``session`` rows in ``db_path``; 0 if there is no table.

    Every refusal row in this module asserts "nothing landed" by QUERYING rather
    than by assuming, and a refused request often means the engine never ran and
    ``schema.sql`` was therefore never applied -- so the table genuinely does not
    exist. That is ``cli.find_session_id``'s own treatment of the same case, and
    it is asked through ``sqlite_master`` rather than by swallowing whatever
    sqlite3 raises: a blind handler would also hide a genuinely corrupt database.
    """
    if not os.path.exists(db_path):
        return 0
    con = sqlite3.connect(db_path)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master"
            " WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
        if not present:
            return 0
        return con.execute("SELECT count(*) FROM session").fetchone()[0]
    finally:
        con.close()


def _ordered_rows(db_path, table, columns):
    """Every row of ``table``, as tuples of ``columns``, in a deterministic order.

    Ordered by EVERY selected column rather than by ``rowid``: insertion order is
    an artefact of the engine's traversal, and two databases that hold the same
    facts in a different physical order hold the same facts. Sorting by the whole
    projection makes the comparison a set-of-rows comparison with duplicates
    preserved, which is what "the same rows" means.

    The table and column names are interpolated because a PRAGMA and an ORDER BY
    take no bound parameter. They come from ``cli.expected_table_columns()``,
    which derives them by APPLYING ``engine/schema.sql`` to a throwaway in-memory
    database -- never from input, capture data or the operator, which is the same
    single permitted category ``cli.expected_table_columns`` itself documents
    (T-02-16).
    """
    projection = ", ".join(f'"{column}"' for column in columns)
    con = sqlite3.connect(db_path)
    try:
        return con.execute(
            f'SELECT {projection} FROM "{table}" ORDER BY {projection}'
        ).fetchall()
    finally:
        con.close()


def _compared_columns(table, every_column):
    """The columns of ``table`` this diff compares: all of them, minus exclusions."""
    return sorted(c for c in every_column if (table, c) not in DIFF_EXCLUSIONS)


def _first_difference(db_a, db_b, tables):
    """Return ``(table, differing_row_count)`` for the first unequal table, else None.

    Returns the COUNT of differing rows as well as the table name so a failure is
    diagnosable from the assertion message without re-running an eight-second
    pair of ingests. No row CONTENT is put in the message: these are capture
    rows, and a BSSID or a six-decimal coordinate must not reach a test log.
    """
    for table in sorted(tables):
        columns = _compared_columns(table, tables[table])
        rows_a = _ordered_rows(db_a, table, columns)
        rows_b = _ordered_rows(db_b, table, columns)
        if rows_a != rows_b:
            if len(rows_a) != len(rows_b):
                return (table, abs(len(rows_a) - len(rows_b)))
            differing = sum(1 for x, y in zip(rows_a, rows_b) if x != y)
            return (table, differing)
    return None


# ---------------------------------------------------------------------------
# Plan 03-14, task 2: the refusals, proven REACHED from the HTTP boundary.
#
# These TWELVE rows are NOT duplicates of `tests/test_backend_config.py`,
# `tests/test_backend_staging.py` and `tests/test_backend_limits.py`. Those prove
# the RULE; these prove the rule is REACHED from the entry point -- which is
# precisely the gap CR-01 exploited, where a correct guard existed and one entry
# point did not call it. A rule with no caller fails nothing when it is deleted.
#
# Three of the twelve close guards that were stated in a plan and asserted
# nowhere: `free-space` (`backend.limits.free_space_ok` is called from the upload
# route and, before this plan, deleting that call turned NOTHING red anywhere in
# the phase), and the two halves of the `folder`/`files` mutual exclusion.
# ---------------------------------------------------------------------------

HTTP_BAD_REQUEST = 400
HTTP_CONFLICT = 409
HTTP_CONTENT_TOO_LARGE = 413
HTTP_INSUFFICIENT_STORAGE = 507

#: The 409 row's ceiling. `backend.db.ingest_lock` acquires with `blocking=False`,
#: so a refusal is a decision and not a wait -- measured at ~1 ms. One second is a
#: generous ceiling that still fails a blocking acquire, which would sit on
#: sqlite3's 5.0 s busy timeout (frozen at `engine/ingest.py:96`) and then lose the
#: gamble anyway on a larger capture. Wall time is corroboration here, not the
#: claim: the status is the claim.
CONFLICT_CEILING_S = 1.0

#: A ceiling small enough that the 413 row costs no measurable wall time. D-51's
#: guard counts bytes as they arrive, so it does not need gigabytes to be proven --
#: generating them would add minutes to the suite and measure the same predicate.
TINY_CEILING_BYTES = 4096

ONE_BYTE_FREE = 1


def _upload_part(name="probe-01.cap", blob=b"probe-bytes"):
    """One multipart part, with an allowlisted basename by default."""
    return [("files", (name, blob, "application/octet-stream"))]


def _refuse_outside_root(tmp_path, monkeypatch):
    """A server-side folder that resolves entirely outside the capture root."""
    with build_client(tmp_path) as client:
        outside = pathlib.Path(tmp_path) / "outside-the-root"
        outside.mkdir()
        response = client.post(
            "/ingest", data={"name": "probe", "folder": str(outside)}
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_prefix_sibling(tmp_path, monkeypatch):
    """``<root>-evil``: a string PREFIX of the root that is not a child of it.

    The row `startswith` would accept and `is_relative_to` refuses. It exists at
    the boundary because the unit row proves the comparison and this one proves
    the route performs it.
    """
    with build_client(tmp_path) as client:
        sibling = pathlib.Path(str(client.app.state.capture_root) + "-evil")
        sibling.mkdir(parents=True, exist_ok=True)
        response = client.post(
            "/ingest", data={"name": "probe", "folder": str(sibling)}
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_symlink_hop(tmp_path, monkeypatch):
    """A symlink INSIDE the root whose target is outside it.

    The path's SPELLING is confined and its target is not, so a check that
    resolved only the root would accept it. `realpath` on both sides is what
    refuses it, and this row proves the route uses that check rather than a
    spelling comparison.
    """
    with build_client(tmp_path) as client:
        outside = pathlib.Path(tmp_path) / "hop-target"
        outside.mkdir()
        hop = pathlib.Path(client.app.state.capture_root) / "hop"
        hop.symlink_to(outside, target_is_directory=True)
        response = client.post("/ingest", data={"name": "probe", "folder": str(hop)})
        return {"response": response, "db": client.app.state.db_path}


def _refuse_staging_subtree(tmp_path, monkeypatch):
    """A folder inside ``<root>/.staging/``, which belongs to the upload route.

    Staging lives inside the capture root (D-50) so confinement keeps ONE
    unconditional signature with no bypass flag; the paired constraint is that the
    folder route refuses that subtree, or one caller could ingest another request's
    staging directory mid-upload (T-03-04).
    """
    with build_client(tmp_path) as client:
        staged = (
            pathlib.Path(client.app.state.capture_root) / STAGING_DIRNAME / "deadbeef"
        )
        staged.mkdir(parents=True)
        response = client.post(
            "/ingest", data={"name": "probe", "folder": str(staged)}
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_folder_glob(tmp_path, monkeypatch):
    """T-02-23 at the new entry point: a folder whose literal name holds ``[``.

    **The directory is CREATED inside the capture root on purpose**, so that
    ``confine_to_capture_root`` would ACCEPT it and the only guard left that can
    refuse it is ``validate_folder``. Without that, a confinement failure on a
    non-existent path would stand in for the glob check and the row would prove
    nothing about T-02-23 -- both refusals carry ``operand='folder'`` and both
    messages open with the same words, so the setup is what isolates the guard,
    not the assertion.
    """
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        globbed = root / "capture[0]"
        globbed.mkdir()
        assert config.confine_to_capture_root(str(globbed), str(root)), (
            "confinement rejected this folder, so the 400 below would not be the"
            " glob refusal and this row would be measuring the wrong guard"
        )
        response = client.post(
            "/ingest", data={"name": "probe", "folder": str(globbed)}
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_name_glob(tmp_path, monkeypatch):
    """D-40 at the new entry point: a session name holding a glob metacharacter.

    The OTHER operand of the same six discovery globs. The folder supplied is a
    real directory inside the root, so confinement and ``validate_folder`` both
    pass and ``validate_session_name`` is the only guard that can refuse.
    """
    with build_client(tmp_path) as client:
        folder = pathlib.Path(client.app.state.capture_root) / "ordinary"
        folder.mkdir()
        response = client.post(
            "/ingest", data={"name": "probe[0]", "folder": str(folder)}
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_bad_filename(tmp_path, monkeypatch):
    """An uploaded basename that no allowlisted suffix accepts.

    Correct session prefix, no accepted suffix -- the ``-EVIL`` shape, which would
    enter the record as a ``source_file`` row with ``kind='other'`` if it were ever
    staged. The row also asserts the staging tree is absent afterwards, which is
    what makes "refused before a byte is written" a claim about the REQUEST rather
    than about the part: ``stage_upload`` validates every name BEFORE it creates
    the directory.
    """
    with build_client(tmp_path) as client:
        response = client.post(
            "/ingest", data={"name": "probe"}, files=_upload_part("probe-EVIL")
        )
        staging_root = pathlib.Path(client.app.state.capture_root) / STAGING_DIRNAME
        return {
            "response": response,
            "db": client.app.state.db_path,
            "staging_exists": staging_root.exists(),
        }


def _refuse_over_ceiling(tmp_path, monkeypatch):
    """A request body above D-51's ceiling, refused by the ASGI middleware as 413.

    The ceiling is lowered through ``$PROWL_MAX_REQUEST_BYTES`` rather than by
    building a bespoke app, so the row exercises the same three-layer precedence an
    operator configures and costs no measurable wall time. The environment variable
    is read by ``resolve_max_request_bytes`` when the middleware is CONSTRUCTED, so
    it must be set before the client is built.
    """
    monkeypatch.setenv("PROWL_MAX_REQUEST_BYTES", str(TINY_CEILING_BYTES))
    with build_client(tmp_path) as client:
        response = client.post(
            "/ingest",
            data={"name": "probe"},
            files=_upload_part(blob=b"x" * (TINY_CEILING_BYTES * 4)),
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_concurrent(tmp_path, monkeypatch):
    """A second ingest while one is in flight: 409, decided rather than waited for.

    The lock is held FROM THE TEST -- ``backend.db.INGEST_LOCK`` is the same object
    ``ingest_lock`` acquires -- so the conflict is real and the row is not a
    five-second gamble on two threads racing. Released in a ``finally``, because a
    leaked lock would refuse every later ingest for the life of the process.
    """
    with build_client(tmp_path) as client:
        folder = pathlib.Path(client.app.state.capture_root) / "ordinary"
        folder.mkdir()
        db.INGEST_LOCK.acquire()
        try:
            started = time.monotonic()
            response = client.post(
                "/ingest", data={"name": "probe", "folder": str(folder)}
            )
            elapsed = time.monotonic() - started
        finally:
            db.INGEST_LOCK.release()
        return {
            "response": response,
            "db": client.app.state.db_path,
            "elapsed": elapsed,
        }


def _refuse_free_space(tmp_path, monkeypatch):
    """No room on the filesystem holding the capture root: 507, naming which one.

    **Induced by monkeypatching ``shutil.disk_usage`` for ONE path -- the capture
    root -- and never by patching the route or the handler.** Patching the route
    would assert that a response can be produced; patching the measurement asserts
    that the route consults it. The temp-directory filesystem keeps its real
    figures, so the body must name the capture root specifically, which is the
    whole reason ``InsufficientStorageError`` carries a ``path`` at all.

    This is NOT a duplicate of `tests/test_backend_limits.py`: that proves the
    PREDICATE, this proves the upload route REACHES it. Mutation (d) deletes the
    call and this row is what turns red.
    """
    with build_client(tmp_path) as client:
        root_real = os.path.realpath(client.app.state.capture_root)
        real_disk_usage = shutil.disk_usage

        def one_full_filesystem(path):
            usage = real_disk_usage(path)
            if os.path.realpath(str(path)).startswith(root_real):
                return type(usage)(usage.total, usage.used, ONE_BYTE_FREE)
            return usage

        monkeypatch.setattr(shutil, "disk_usage", one_full_filesystem)
        response = client.post(
            "/ingest", data={"name": "probe"}, files=_upload_part()
        )
        return {
            "response": response,
            "db": client.app.state.db_path,
            "capture_root": root_real,
        }


def _refuse_both_supplied(tmp_path, monkeypatch):
    """BOTH a server-side folder and an upload: the server must not guess which."""
    with build_client(tmp_path) as client:
        folder = pathlib.Path(client.app.state.capture_root) / "ordinary"
        folder.mkdir()
        response = client.post(
            "/ingest",
            data={"name": "probe", "folder": str(folder)},
            files=_upload_part(),
        )
        return {"response": response, "db": client.app.state.db_path}


def _refuse_neither_supplied(tmp_path, monkeypatch):
    """NEITHER a folder nor any file part: exactly one of them is required."""
    with build_client(tmp_path) as client:
        response = client.post("/ingest", data={"name": "probe"})
        return {"response": response, "db": client.app.state.db_path}


#: The twelve refusal rows: ``(id, builder, expected status, expected operand)``.
#:
#: ``operand`` is ``None`` for the three refusals that are not ``GuardError``s --
#: the 413 comes from the ASGI middleware before any handler runs, and the 409 and
#: 507 carry a ``name`` and a ``path`` instead, because "which operand" is not the
#: question either of them answers. Those three have dedicated rows below that
#: assert what they DO carry.
REFUSAL_ROWS = [
    ("outside-root", _refuse_outside_root, HTTP_BAD_REQUEST, "folder"),
    ("prefix-sibling", _refuse_prefix_sibling, HTTP_BAD_REQUEST, "folder"),
    ("symlink-hop", _refuse_symlink_hop, HTTP_BAD_REQUEST, "folder"),
    ("staging-subtree", _refuse_staging_subtree, HTTP_BAD_REQUEST, "folder"),
    ("folder-glob", _refuse_folder_glob, HTTP_BAD_REQUEST, "folder"),
    ("name-glob", _refuse_name_glob, HTTP_BAD_REQUEST, "name"),
    ("bad-filename", _refuse_bad_filename, HTTP_BAD_REQUEST, "upload filename"),
    ("over-ceiling", _refuse_over_ceiling, HTTP_CONTENT_TOO_LARGE, None),
    ("concurrent", _refuse_concurrent, HTTP_CONFLICT, None),
    ("free-space", _refuse_free_space, HTTP_INSUFFICIENT_STORAGE, None),
    (
        "both-supplied",
        _refuse_both_supplied,
        HTTP_BAD_REQUEST,
        app.OPERAND_BOTH_SUPPLIED,
    ),
    (
        "neither-supplied",
        _refuse_neither_supplied,
        HTTP_BAD_REQUEST,
        app.OPERAND_NEITHER_SUPPLIED,
    ),
]


@pytest.mark.parametrize(
    ("builder", "status", "operand"),
    [row[1:] for row in REFUSAL_ROWS],
    ids=[row[0] for row in REFUSAL_ROWS],
)
def test_the_route_refuses_and_nothing_lands(builder, status, operand, tmp_path, monkeypatch):
    """Every refusal answers the contracted status AND leaves the database empty.

    **The nothing-landed half is the assertion that matters**, and it is QUERIED
    rather than assumed. 03-11 measured a middleware that returned the correct 413
    and handed the body on anyway: every status assertion passed. A status is what
    the caller was told; the row count is what happened.

    ``_session_count`` treats an absent ``session`` table as zero, which is the
    normal state here -- a refused request never reached the engine, so
    ``schema.sql`` was never applied.
    """
    outcome = builder(tmp_path, monkeypatch)
    response = outcome["response"]
    body = response.json()

    assert response.status_code == status, (
        f"expected {status}, got {response.status_code}: {body}"
    )
    if operand is not None:
        assert body.get("operand") == operand, (
            f"the refusal named operand {body.get('operand')!r}, not {operand!r}."
            " D-45 exists so a record can name WHICH operand was refused: a"
            " refusal that names only the sink cannot tell two operands of the"
            " same six globs apart, which is the shape CR-01 took in the record"
        )
    landed = _session_count(outcome["db"])
    assert landed == 0, (
        f"{landed} session row(s) landed despite a {status} refusal. The status"
        " the caller was told and the rows that were written are different"
        " claims, and only the second one is about the record"
    )


def test_a_rejected_upload_filename_is_refused_before_a_byte_is_written(
    tmp_path, monkeypatch
):
    """The staging directory does not exist after a refused upload.

    ``stage_upload`` validates EVERY basename before it creates the staging
    directory, so a bad name in position three cannot leave parts one and two on
    disk inside the capture root -- T-03-19's residue. Asserted on the REQUEST
    rather than on the part, which is the difference the ordering buys.
    """
    outcome = _refuse_bad_filename(tmp_path, monkeypatch)
    assert outcome["response"].status_code == HTTP_BAD_REQUEST
    assert not outcome["staging_exists"], (
        "the staging tree exists after a refused upload: bytes were written"
        " before the allowlist ran, and they are inside the capture root where"
        " the folder route refuses to look, so nothing will clear them"
    )


def test_the_over_ceiling_refusal_names_the_byte_count_the_test_actually_sent(
    tmp_path, monkeypatch
):
    """413, and ``measured_bytes`` equals the request's own Content-Length.

    The expected figure is COMPUTED from the request that was actually sent --
    ``response.request.headers['content-length']`` -- rather than written as a
    literal, so the row cannot drift into asserting a number nobody measured. The
    ceiling is echoed too: a guard that refused everything would satisfy the
    status assertion on its own.
    """
    outcome = _refuse_over_ceiling(tmp_path, monkeypatch)
    response = outcome["response"]
    body = response.json()
    sent = int(response.request.headers["content-length"])

    assert response.status_code == HTTP_CONTENT_TOO_LARGE, body
    assert body["measured_bytes"] == sent, (
        f"the refusal reported {body['measured_bytes']} bytes while the request"
        f" carried {sent}: the operator is told what was sent so they can decide"
        " what to do, and a figure that is not the measurement is worse than none"
    )
    assert body["max_bytes"] == TINY_CEILING_BYTES, (
        f"the refusal reports a ceiling of {body['max_bytes']}, not the"
        f" {TINY_CEILING_BYTES} configured: a guard that refuses everything"
        " regardless of the ceiling would pass the status assertion alone"
    )


def test_a_concurrent_ingest_is_declined_rather_than_queued(tmp_path, monkeypatch):
    """409 within a sub-second ceiling, with the database unchanged.

    **Why 409 and not 500.** ``database is locked`` raised by a busy DISK is a
    structural failure of the server's database and IS a 500. "The server is
    already ingesting" is a conflict the API itself creates by holding a
    process-wide lock, and mapping it to 500 would blame the caller's database for
    the server's scheduling. The two are told apart by TYPE --
    ``IngestInFlightError`` is raised as a value by ``ingest_lock``'s non-blocking
    acquire, never caught from sqlite3 -- so this is not message sniffing.

    The elapsed ceiling is what distinguishes a REFUSAL from a queue. A blocking
    acquire would return the same 409 eventually, after sitting on sqlite3's 5.0 s
    busy-wait ceiling frozen at ``engine/ingest.py:96`` -- and would then lose the
    gamble anyway on a capture larger than ref-drive. Wall time is not evidence on this
    machine and the ceiling is generous for that reason; the status is the claim.
    """
    outcome = _refuse_concurrent(tmp_path, monkeypatch)
    response = outcome["response"]
    body = response.json()

    assert response.status_code == HTTP_CONFLICT, body
    assert body["name"] == "probe", (
        f"the 409 names session {body.get('name')!r}: the declined request's own"
        " session is what tells the caller which retry to make"
    )
    assert body["tier"] == cli.EXIT_USAGE, (
        f"the 409 echoed tier {body['tier']!r}, not cli.EXIT_USAGE"
    )
    assert outcome["elapsed"] < CONFLICT_CEILING_S, (
        f"the refusal took {outcome['elapsed']:.3f}s, above the"
        f" {CONFLICT_CEILING_S}s ceiling: a non-blocking acquire decides in about a"
        " millisecond, so this is a queue wearing a 409's clothes"
    )
    assert _session_count(outcome["db"]) == 0, "the declined request wrote a session row"


def test_the_free_space_refusal_is_reached_from_the_upload_route(tmp_path, monkeypatch):
    """507, naming WHICH filesystem was short and BOTH figures, echoing EXIT_USAGE.

    **This row's subject is the CALL, not the predicate.** ``free_space_ok`` is
    proven correct by `tests/test_backend_limits.py`; what was unproven until this
    plan is that the upload route consults it -- and CR-01's whole shape is a
    correct rule one entry point does not call. Mutation (d) deletes the call from
    ``backend/app.py`` and this is the row that turns red.

    507 rather than a 4xx because a full server disk is the SERVER's condition: the
    identical request succeeds on a disk with room, so blaming the caller and
    telling them to send less points at the wrong remedy. 413 is D-51's answer to
    SIZE and is deliberately not reused -- reusing it would merge two diagnoses
    into one number.

    Only the capture root's filesystem is made short. The temp-directory figures
    stay real, so the body naming the capture root is a measurement rather than a
    coin flip between two candidates.
    """
    outcome = _refuse_free_space(tmp_path, monkeypatch)
    response = outcome["response"]
    body = response.json()

    assert response.status_code == HTTP_INSUFFICIENT_STORAGE, body
    assert body["path"] == outcome["capture_root"], (
        f"the 507 names {body['path']!r} as the short filesystem, not the capture"
        f" root {outcome['capture_root']!r}. Only the capture root was made short;"
        " an operator who frees space on the other candidate has learned nothing"
    )
    assert body["free_bytes"] == ONE_BYTE_FREE, (
        f"the 507 reports {body['free_bytes']} bytes free, not the"
        f" {ONE_BYTE_FREE} the patched measurement returned: the figure in the"
        " body is not the figure the decision was made on"
    )
    assert body["needed_bytes"] > 0, (
        "the 507 reports needing 0 bytes, so the shortfall it describes is not one"
    )
    assert body["tier"] == cli.EXIT_USAGE, (
        f"the 507 echoed tier {body['tier']!r}, not cli.EXIT_USAGE: D-54's mapping"
        " is non-injective and the echoed tier is the only thing CLI/API parity"
        " can be asserted against"
    )
    assert _session_count(outcome["db"]) == 0, "the refused upload wrote a session row"


def test_both_supplied_and_neither_supplied_are_told_apart(tmp_path, monkeypatch):
    """Two 4xx refusals that a test can DISTINGUISH, not one shared 4xx.

    A single shared refusal would let either check stand in for the other: delete
    the ``both`` branch and the ``neither`` row would keep the pair green. It would
    also let 03-16's generated ``upload x folder-glob-operand`` row "pass" on a 4xx
    this unrelated check produced.

    The two operand tokens are read from ``backend.app``'s own module constants
    rather than spelled here, so the test and the route bind to ONE source -- a
    literal copied into this file would be a second place for the contract to live.
    """
    both = _refuse_both_supplied(tmp_path / "both", monkeypatch)
    neither = _refuse_neither_supplied(tmp_path / "neither", monkeypatch)

    assert both["response"].status_code == HTTP_BAD_REQUEST, both["response"].json()
    assert neither["response"].status_code == HTTP_BAD_REQUEST, (
        neither["response"].json()
    )

    both_body = both["response"].json()
    neither_body = neither["response"].json()
    assert both_body["operand"] == app.OPERAND_BOTH_SUPPLIED
    assert neither_body["operand"] == app.OPERAND_NEITHER_SUPPLIED
    assert both_body["operand"] != neither_body["operand"], (
        "the two mutual-exclusion conditions carry the same operand token, so no"
        " test can tell them apart and either branch could be deleted silently"
    )
    assert both_body["error"] != neither_body["error"], (
        "the two conditions share one message: a caller who sent both and a caller"
        " who sent neither are told the same thing, and exactly one of them is"
        " being told something false about their request"
    )


def test_the_twelve_refusal_rows_are_all_present_and_distinctly_named():
    """Anti-vacuity for the table itself: twelve rows, twelve distinct ids.

    A parametrized suite whose table lost an entry runs green with fewer rows and
    reports no fewer passes than a reader expects to see. The three ids named
    explicitly below are the ones this plan ADDED, each closing a guard that was
    stated in a plan and asserted nowhere.
    """
    ids = [row[0] for row in REFUSAL_ROWS]
    assert len(ids) == len(set(ids)), f"duplicate refusal ids: {ids}"
    assert len(ids) == EXPECTED_REFUSAL_ROWS, (
        f"the refusal table holds {len(ids)} rows, not {EXPECTED_REFUSAL_ROWS}:"
        f" {ids}"
    )
    for required in ("free-space", "both-supplied", "neither-supplied"):
        assert required in ids, (
            f"the {required!r} row is gone. It closes a guard that existed with no"
            " caller asserting it, which is the CR-01 shape at the newest entry"
            " point"
        )


# ---------------------------------------------------------------------------
# Plan 03-14, task 3: the tier split, and the interpolation nulls.
#
# D-54's mapping onto HTTP is non-injective on purpose -- tier 0 and tier 1 BOTH
# answer 200 -- so a status code cannot be inverted back into a tier and every
# response echoes the CLI tier as a field. That field is the only thing CLI/API
# parity can be asserted against, and it is compared to `cli.EXIT_OK` /
# `cli.EXIT_DATA_QUALITY` by NAME. The recorded 02-10 lesson is that parity is an
# EQUALITY against the named constant, never two independent "is non-zero" facts:
# the mutation the weak form cannot see is a refusal at the WRONG code.
# ---------------------------------------------------------------------------

HTTP_SERVER_ERROR = 500


def _re_raises_server_exceptions(client):
    """Whether ``client`` re-raises an unhandled exception instead of answering 500.

    The flag is read from wherever this Starlette version keeps it -- it is
    constructor state on the client in some releases and on its transport in
    others -- rather than from one hardcoded attribute path, so a version bump
    turns this into a real failure instead of an ``AttributeError`` that reads
    like a broken test. A ``None`` return means the flag was not found at all,
    which the caller treats as a failure: a criterion that cannot locate its
    subject is not satisfied by not finding it.
    """
    for holder in (client, getattr(client, "_transport", None)):
        if hasattr(holder, "raise_server_exceptions"):
            return holder.raise_server_exceptions
    return None


def _empty_capture_folder(client, name="void"):
    """A real, readable, EMPTY folder inside the capture root.

    The genuine tier-1 condition, produced rather than monkeypatched. WR-04: a
    folder the engine's discovery matched nothing in is exactly what a typo'd
    folder, a wrong name or a permissions problem produces, and it is the
    condition CR-01's bracketed folder reported success at exit 0 under. Because
    an explicit ``name`` is supplied, a ``session`` row DOES land -- which is the
    half of D-35's partition that makes this the warning tier and not the
    structural one.
    """
    folder = pathlib.Path(client.app.state.capture_root) / name
    folder.mkdir()
    return folder


def test_a_data_quality_warning_is_two_hundred_with_the_rows_landed(tmp_path):
    """Tier 1 is 200 with a non-empty ``warnings`` array, and the rows DID land.

    **Both halves are asserted, and neither implies the other.** Mapping tier 1 to
    a 4xx would leave the rows-landed assertion passing untouched -- the session
    row is written either way -- so only the status assertion sees that mutation;
    conversely a route that answered 200 while writing nothing would satisfy the
    status assertion alone. A 4xx here would also invite a retry straight into the
    ``session_key`` UNIQUE constraint, or suggest nothing landed when it did.

    The warning condition is GENUINE -- an empty capture folder with an explicit
    name -- not a monkeypatched warning list. A patched list would assert only that
    the array is plumbed through, and D-54's echoed tier exists so that parity with
    the CLI is assertable rather than plumbed.
    """
    with build_client(tmp_path) as client:
        folder = _empty_capture_folder(client)
        response = client.post(
            "/ingest", data={"name": "void", "folder": str(folder)}
        )
        landed = _session_count(client.app.state.db_path)

    body = response.json()
    assert response.status_code == HTTP_OK, body
    assert body["warnings"], (
        "tier 1 was reported with an empty warnings array: the tier and the array"
        " are two statements about the same ingest and they contradict each other"
    )
    assert body["tier"] == cli.EXIT_DATA_QUALITY, (
        f"the route echoed tier {body['tier']!r} for a warned ingest, not"
        " cli.EXIT_DATA_QUALITY. Compared to the CLI's named constant rather than"
        " to the integer 1, because a parity claim stated as two independent"
        " 'is non-zero' facts cannot see a refusal at the WRONG code (02-10)"
    )
    assert landed == 1, (
        f"{landed} session rows landed for a tier-1 ingest. D-35's warning tier"
        " means the rows DID land -- that is what makes a bad capture"
        " diagnosable -- and a 200 that wrote nothing is a different failure"
        " wearing the same status"
    )


def test_the_warnings_array_is_the_cli_s_own_warning_function(tmp_path):
    """``warnings`` equals ``cli.data_quality_warnings`` for the same stats.

    An equality against the CLI's OWN function, fed from the response's own
    session block, so the API and the CLI cannot come to disagree about what a
    warning IS. A test that only asserted the array was non-empty would pass over
    an API that had grown a sixth warning, or lost one of the five, in silence.

    Anti-vacuity first: the expectation is asserted non-empty before it is
    compared, because two empty lists are equal and prove nothing.
    """
    with build_client(tmp_path) as client:
        folder = _empty_capture_folder(client)
        body = client.post(
            "/ingest", data={"name": "void", "folder": str(folder)}
        ).json()
        _, tz_source, tz_reason = cli.capture_tz_offset_min(str(folder), "void")

    session = body["session"]
    expected = cli.data_quality_warnings(
        {
            "files": session["files"],
            "files_mismatch": session["files_mismatch"],
            "runs": session["runs"],
            "stub_runs": session["stub_runs"],
            "gps_fixes": session["gps_fixes"],
        },
        session["has_track"],
    )
    assert expected, (
        "cli.data_quality_warnings returned nothing for these stats: the equality"
        " below would hold between two empty lists and measure nothing"
    )
    # WR-01 (12 review): the offset fallback notice is the CLI's own sentence too,
    # appended last on both routes; this folder has no .meta, so it is present.
    assert tz_source == "default"
    expected.append(cli.tz_fallback_notice("void", tz_reason))
    assert body["warnings"] == expected, (
        f"the API reported {body['warnings']!r} while the CLI's own"
        f" data_quality_warnings reports {expected!r} for the same stats. The API"
        " calls that function rather than re-deriving the five D-35 facts, so a"
        " divergence here means a second answer has appeared"
    )


def test_a_guard_rejection_is_caller_blame_and_a_broken_database_is_server_blame(
    tmp_path,
):
    """The blame split, both sides, in ONE row so the contrast is the assertion.

    A ``GuardError`` is the caller's operand and answers 4xx; a structural failure
    of the SERVER's database answers 500. The two are told apart by exception TYPE
    -- ``prowl_guards.GuardError`` and ``cli.CliError`` share no base in either
    direction -- so the split is a type distinction rather than a judgement call,
    and this row is what would see it inverted.

    **The 500 is produced by a REAL structural failure**: the database file is
    replaced with non-database bytes after startup, so ``check_schema_version``
    meets a genuine ``sqlite3.DatabaseError`` inside the request. No handler is
    monkeypatched -- patching a handler would assert that a 500 can be produced,
    not that this condition produces one.

    **The client must carry ``raise_server_exceptions=False``, and that is
    asserted rather than assumed.** The default ``True`` RE-RAISES an unhandled
    exception out of the request instead of returning a response, so a 500
    assertion would never see one and would fail for a reason unrelated to D-54
    (measured, 03-RESEARCH Pitfall 6).
    """
    with build_client(tmp_path) as client:
        assert _re_raises_server_exceptions(client) is False, (
            "this client re-raises server exceptions (or the flag could not be"
            " found at all), so the 500 below would never be observed as a"
            " response -- the default is True and it RE-RAISES out of the"
            " request instead of answering (03-RESEARCH Pitfall 6)"
        )
        folder = _empty_capture_folder(client)
        outside = pathlib.Path(tmp_path) / "outside-the-root"
        outside.mkdir()

        guard_response = client.post(
            "/ingest", data={"name": "void", "folder": str(outside)}
        )

        db_file = pathlib.Path(client.app.state.db_path)
        for sidecar in ("-wal", "-shm"):
            pathlib.Path(str(db_file) + sidecar).unlink(missing_ok=True)
        db_file.write_bytes(b"not a database, by construction " * 64)

        server_response = client.post(
            "/ingest", data={"name": "void", "folder": str(folder)}
        )

    assert guard_response.status_code == HTTP_BAD_REQUEST, guard_response.json()
    assert guard_response.json()["operand"] == "folder", (
        "the caller-blame refusal did not name the operand it refused"
    )
    assert server_response.status_code == HTTP_SERVER_ERROR, (
        f"a database the server cannot read answered"
        f" {server_response.status_code}, not 500: cli.py collapses CliError,"
        " GuardError and sqlite3.Error onto one exit code because a shell has"
        " only three tiers, and D-54 diverges precisely because an HTTP status"
        " says WHO must act -- a 4xx here tells the operator to fix a request"
        " that is not wrong"
    )
    assert server_response.json()["tier"] == cli.EXIT_USAGE, (
        "the 500 did not echo cli.EXIT_USAGE: the status carries the blame and"
        " the tier carries the parity, and both are part of the contract"
    )


def _interpolation_payloads(tmp_path):
    """The never-ran and the ran-but-upgraded-nothing interpolation blocks.

    Built through ``backend.ingest_service.ingest_confined_folder`` rather than
    through the route, and the reason is stated rather than glossed: there is no
    ``--no-interpolate`` on ``POST /ingest`` in this phase, so the never-ran
    payload is not reachable over HTTP. The object compared below is the SAME
    :class:`backend.schemas.IngestReport` the route returns -- it is the route's
    own return value, obtained one call earlier -- serialised the same way, so the
    claim is about the response body and not about a parallel structure.

    The synthetic session is used rather than ref-drive: it is seconds rather than
    four, and its interpolation pass genuinely upgrades nothing, which is the
    exact payload that must stay distinguishable from "the pass never ran".
    """
    folder = build_synthetic_folder(pathlib.Path(tmp_path) / "synth", "synth")
    never = ingest_confined_folder(
        str(pathlib.Path(tmp_path) / "never.db"), str(folder), "synth",
        interpolate=False,
    )
    ran = ingest_confined_folder(
        str(pathlib.Path(tmp_path) / "ran.db"), str(folder), "synth",
        interpolate=True,
    )
    return (
        never.model_dump(mode="json")["interpolation"],
        ran.model_dump(mode="json")["interpolation"],
    )


def test_interpolation_fields_are_present_and_null_and_never_zero(tmp_path):
    """Three separate claims per field: the key is PRESENT, it is ``None``, it is not 0.

    D-55, and the three claims are not redundant. ABSENT keys were 02-02's first
    recorded trap -- a consumer cannot tell a missing field from a field it did
    not read. ``0`` is the second and is the one that matters: ``gaps`` normalised
    to ``0`` reads as "the pass ran and found no gaps in the track", a positive
    claim about a clean GPS trace, and ``err_min_m`` normalised to ``0`` reads as
    "some sighting was positioned with a zero-metre error radius" -- the strongest
    possible claim about a fix that does not exist. Both are the map lying about
    what it knows.

    Anti-vacuity first: the field list is derived from the schema and asserted
    non-empty, so "every field is null" cannot pass over nothing.
    """
    never, _ran = _interpolation_payloads(tmp_path)
    figures = [name for name in never if name != "interpolated"]
    assert figures, (
        "no interpolation figures were derived: the per-field claims below would"
        " iterate an empty list and pass while measuring nothing"
    )

    assert never["interpolated"] is False, (
        "the never-ran payload reports interpolated=True; every null below would"
        " then be ambiguous rather than explained"
    )
    for name in figures:
        assert name in never, (
            f"interpolation field {name!r} is ABSENT when the pass did not run."
            " A consumer cannot tell a missing field from one it failed to read"
            " (02-02's first trap); D-55 requires the key to be present and null"
        )
        assert never[name] is None, (
            f"interpolation.{name} is {never[name]!r} when the pass never ran,"
            " not null"
        )
        assert never[name] != 0, (
            f"interpolation.{name} is 0 when the pass never ran. Zero is a"
            " MEASUREMENT -- 'no gaps', 'a zero-metre error radius' -- and"
            " nothing was measured. This is the one-character version of the bug"
            " D-55 exists to prevent"
        )


def test_a_pass_that_upgraded_nothing_is_distinguishable_from_one_that_never_ran(
    tmp_path,
):
    """``upgraded: 0`` and "did not run" must not serialise to the same object.

    This is D-55's point restated as the property that actually protects a reader:
    it is not that nulls are tidy, it is that a run which estimated nothing and a
    run which was never attempted are DIFFERENT facts about the map, and a payload
    in which they are indistinguishable has destroyed one of them.

    The two payloads are additionally checked to be non-trivially different --
    ``interpolated`` alone would not be enough if every figure had been normalised
    -- by requiring at least one FIGURE to differ as well.
    """
    never, ran = _interpolation_payloads(tmp_path)

    assert ran["interpolated"] is True, "the ran payload does not report having run"
    assert ran["upgraded"] == 0, (
        f"the synthetic pass upgraded {ran['upgraded']!r} sightings; this row"
        " needs a pass that upgraded NOTHING, which is the payload most easily"
        " confused with one that never ran"
    )
    assert never != ran, (
        "an interpolation pass that upgraded nothing serialises identically to one"
        " that never ran: the two are different facts about the map and the"
        " response has destroyed one of them (D-55)"
    )

    differing_figures = sorted(
        name
        for name in never
        if name != "interpolated" and never[name] != ran[name]
    )
    assert differing_figures, (
        "the two payloads differ ONLY in the `interpolated` flag: every figure has"
        " been normalised to the same value, so a consumer reading a figure"
        " without reading the flag is told the pass ran either way"
    )


# --- T-04-45 / 04-RESEARCH Pitfall 8: app-wide gzip touched these routes -----
#
# Appended by plan 04-09. 04-08 registered `GZipMiddleware` OUTERMOST for the map
# (D-74), and middleware registered on the application is registered for every route --
# including the two this module verified row-identical in Phase 03. Research measured
# the effect and found it benign: `POST /ingest`'s report arrived gzipped and intact,
# and a ~400-byte error body was not compressed at all, confirming the `minimum_size`
# gate. It also measured that NO existing test asserts a RESPONSE content-length --
# `tests/test_backend_limits.py` and every row above assert on the REQUEST's headers --
# so the property was unasserted. An unasserted property is not a verified one.


#: `GZipMiddleware`'s `minimum_size`, mirrored from `create_app`'s registration. A body
#: at or under it is sent uncompressed, and proving THAT is what distinguishes a gate
#: that is working from a middleware that is inert.
GZIP_MINIMUM_SIZE = 500


# --- V-19: the multipart shape a browser FormData actually builds -----------

#: The session name V-19 posts. Plain, hyphenated, and deliberately NOT
#: ``REF.name``: this row is about FIELD NAMES, and reusing the regression
#: fixture's identity would invite a reader to think the ref-drive counts were also
#: being asserted here. They are pinned by the two rows above.
BROWSER_SHAPE_NAME = "browser-shape"

#: 07.1 D-132: the two beacon warnings a synthetic session named BROWSER_SHAPE_NAME
#: carries, verbatim (same text as tests/test_beacon_hook_cli.py::SYNTH_BEACON_WARNINGS
#: with the session name swapped).
BROWSER_SHAPE_BEACON_WARNINGS = [
    (
        f"{BROWSER_SHAPE_NAME}-01.cap: capture ends mid-record; 34 records read,"
        " parsing stopped at byte 1500 -- beacons read before the break are kept"
    ),
    (
        f"{BROWSER_SHAPE_NAME}-01_kismet.netxml: netxml ends early or is malformed;"
        " 0 networks read before the break are kept"
    ),
]

#: The field name ``frontend/src/api/upload.ts`` must NOT send. Singular ``file``
#: is the spelling a developer reaches for by habit -- and the one that produces
#: a 400 the browser surfaces as a refusal with no obvious cause, because the
#: server cannot say "you meant files": from its side, nothing was supplied.
WRONG_FILE_FIELD = "file"


def _browser_form_parts(folder, field="files"):
    """``folder``'s members as multipart parts under ``field``, one part each.

    This is ``FormData``'s serialisation of Research Pattern 7's loop --
    ``for (const f of files) body.append("files", f, f.name)`` -- which emits the
    SAME field name once per file rather than an indexed or bracketed variant.
    Reproducing the repetition matters: a route bound to a single ``files`` part
    would satisfy a one-file test and drop every file but one from a real upload.

    Asserts it built at least one part. A folder that listed nothing would upload
    nothing, and the positive arm would then be measuring an empty request.
    """
    parts = [
        (field, (path.name, path.read_bytes(), "application/octet-stream"))
        for path in sorted(folder.iterdir())
        if path.is_file()
    ]
    assert parts, (
        f"{folder} holds no files, so the multipart request below would carry no"
        f" {field!r} part at all and would refuse for that reason rather than"
        " for the field name this row is about"
    )
    return parts


def test_the_browser_multipart_field_names_are_accepted(tmp_path):
    """``name`` + repeated ``files`` is accepted; renaming the file field is refused.

    **This row exists so ``frontend/src/api/upload.ts`` binds a contract fixed by
    EXECUTION rather than by someone reading a signature.** Renaming the form
    field on either side -- the handler's parameter or the ``FormData.append``
    key -- turns this test red, instead of producing a silent 400 in the browser
    that names no cause the operator can act on.

    Two arms, and the second is what makes the first mean anything:

    * The POSITIVE arm asserts a 2xx **and then re-reads the database**. A status
      alone would pass against a route that accepted the shape and ingested
      nothing, which is this module's standing rule -- the status is what the
      caller was told, the row count is what happened.
    * The NEGATIVE arm sends the identical request with the file field renamed to
      ``file`` and requires 400 with ``operand == OPERAND_NEITHER_SUPPLIED``.
      With ``files`` unbound and ``folder`` absent, NEITHER operand was supplied,
      so that is the condition that holds -- and it is the exact operand, not
      merely a 400, because a 400 for some other reason would let the positive
      arm pass over a route that accepted anything at all.
    """
    positive_dir = tmp_path / "positive"
    negative_dir = tmp_path / "negative"
    positive_dir.mkdir()
    negative_dir.mkdir()
    folder = build_synthetic_folder(tmp_path / "capture", name=BROWSER_SHAPE_NAME)

    with build_client(positive_dir) as client:
        accepted = client.post(
            "/ingest",
            data={"name": BROWSER_SHAPE_NAME},
            files=_browser_form_parts(folder),
        )
        accepted_db = client.app.state.db_path

    with build_client(negative_dir) as client:
        renamed = client.post(
            "/ingest",
            data={"name": BROWSER_SHAPE_NAME},
            files=_browser_form_parts(folder, field=WRONG_FILE_FIELD),
        )
        renamed_db = client.app.state.db_path

    assert accepted.status_code == HTTP_OK, (
        "the browser's own multipart shape -- `name` plus one repeated `files`"
        f" part per file -- was refused with {accepted.status_code}:"
        f" {accepted.json()}"
    )
    body = accepted.json()
    # 07.1 D-132 (Pitfall 6): was `assert body["tier"] == cli.EXIT_OK`. The
    # synthetic builder writes a cap cut at 4096 bytes and a prolog-only netxml, so
    # the API's beacon hook now reports both as data-quality warnings and the tier
    # is 1. Asserted as the EXACT list, so any other warning still turns this red.
    assert body["tier"] == cli.EXIT_DATA_QUALITY, (
        f"the upload reported tier {body['tier']!r}, not cli.EXIT_DATA_QUALITY;"
        f" warnings were {body.get('warnings')!r}"
    )
    assert body["warnings"] == BROWSER_SHAPE_BEACON_WARNINGS, (
        f"the synthetic upload's warnings were {body['warnings']!r}, not exactly"
        " the two beacon warnings its truncated cap and netxml produce"
    )
    landed = _session_count(accepted_db)
    assert landed == 1, (
        f"{landed} session rows landed behind a {accepted.status_code}. The"
        " route answered the browser's shape and then ingested nothing, which is"
        " precisely the failure a status-only assertion cannot see"
    )
    assert body["session_key"], "the accepted upload's report carries no session_key"

    renamed_body = renamed.json()
    assert renamed.status_code == HTTP_BAD_REQUEST, (
        f"the file field renamed to {WRONG_FILE_FIELD!r} was answered"
        f" {renamed.status_code}: {renamed_body}. If any field name is accepted,"
        " the positive arm above proves nothing about WHICH name the frontend"
        " must send"
    )
    assert renamed_body.get("operand") == app.OPERAND_NEITHER_SUPPLIED, (
        f"the refusal named operand {renamed_body.get('operand')!r}, not"
        f" {app.OPERAND_NEITHER_SUPPLIED!r}. With `files` unbound and no"
        " `folder`, neither operand was supplied, and naming the condition is"
        " what lets a frontend developer find the renamed field"
    )
    stranded = _session_count(renamed_db)
    assert stranded == 0, (
        f"{stranded} session row(s) landed despite the 400: the route refused the"
        " request and ingested it anyway"
    )


#: The one mechanical difference between JavaScript's and Python's named-group
#: syntax. Nothing else in the derivation regex needs translating, and the row below
#: ASSERTS that -- so this cannot quietly grow into a re-spelling of the rule.
_JS_NAMED_GROUP = "(?<name>"
_PY_NAMED_GROUP = "(?P<name>"


# --- R-12-3: a repeat ingest is refused with 409 and never leaves a lock ----------
