"""The HTTP surface: six routes, a startup that fixes the database path, and four
exception handlers that map by BLAME rather than by tier.

**The three things carried across from ``cli.py::main``.** The database path is
resolved through the ONE precedence ``cli.resolve_db_path`` owns; the schema revision
is checked BEFORE any engine call, because ``engine/schema.sql``'s tail re-stamps
``user_version`` on every call and after the engine has run a downgrade is
undetectable; and the failure payload keeps the ``{"error": ...}`` + optional
``session_key`` shape ``main.present_operator_error`` established, so a test asserts on
parsed JSON rather than scraping a message (D-03).

**What this module does NOT carry across is the exit-code COLLAPSE, and that is D-54.**
``main`` maps ``cli.CliError``, ``prowl_guards.GuardError`` and ``sqlite3.Error`` all to
``EXIT_USAGE``, and ``main``'s docstring says why that was right for a CLI: nothing
usable was produced, and a shell has no richer vocabulary than the three D-35 tiers.
Over HTTP the vocabulary is richer and the question is different -- a status code says
WHO must act. So the tiers do not map one to one:

============================  ======  ==========================================
condition                     status  why
============================  ======  ==========================================
tier 0                        200     the session landed
tier 1 (data quality)         200     the rows DID land; ``warnings`` is non-empty
``GuardError``                400     the caller's operand, named
``IngestInFlightError``       409     the server is busy; retry
``SessionExistsError``        409     the session is already in; use the CLI --replace
``DuplicateCaptureError``     409     the same .kismet content is already in another session
``InsufficientStorageError``  507     the server's disk; free space
``CliError`` / ``sqlite3``    500     the server's database
============================  ======  ==========================================

Tier 1 is deliberately NOT a 4xx. A 4xx would invite a retry straight into the
``session_key`` UNIQUE constraint, or suggest nothing landed when it did. Because the
mapping is non-injective -- 200 covers two tiers, 400/507/500 all echo
``cli.EXIT_USAGE`` -- **every response echoes the CLI tier as a FIELD**, so CLI/API
parity is assertable against ``cli.EXIT_OK`` / ``cli.EXIT_DATA_QUALITY`` /
``cli.EXIT_USAGE`` by name instead of being inferred from a status code that cannot be
inverted back into a tier.

**``except Exception`` appears nowhere below, and the 500 needs no handler of its own
to exist.** Starlette's ``ServerErrorMiddleware`` already turns an unhandled exception
into a 500, which is exactly what D-54 asks for on a structural failure. Measured for
this phase: ruff PERMITS ``except Exception as e: raise ... from e`` (``BLE001`` does
not fire when the exception is re-raised), so lint is not what stops it -- the
project's own rule is (T-02-39 / ``AR-2-06``). A widened handler here would launder
every programming bug into a tidy 500 and the bug would stop being loud. The two
handlers below that DO produce 500 name two concrete classes and nothing else.

**The offline guarantee is enforced at construction: ``docs_url=None`` and
``redoc_url=None``.** FastAPI's ``/docs`` and ``/redoc`` load their JavaScript and CSS
from a public CDN (``fastapi/openapi/docs.py`` lines 79, 92 and 236), which for a
local-first tool is both an offline break and unexpected egress. ``openapi_url`` stays:
the schema is plain JSON generated in-process and serves fine with no network.

**D-48: the database path is fixed at startup and no endpoint accepts it.** It is
resolved once, in the lifespan, and held in application state. A per-request ``db``
would reopen the surface ``WR-05`` closed, on a route a later phase could give a
delete to. ``tests/test_api_ingest.py`` asserts over this module's AST that no function
here declares a ``db`` parameter at all.
"""

import datetime
import html
import json
import logging
import os
import pathlib
import re
import sqlite3
import urllib.parse
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
    HTTP_422_UNPROCESSABLE_CONTENT,
    HTTP_500_INTERNAL_SERVER_ERROR,
)

import cli
from backend import (
    capture_setup,
    compare,
    compare_export,
    compare_run,
    config,
    crosscheck,
    geo,
    limits,
    queries,
    query,
    query_export,
    report_export,
    report_render,
    reports,
    saved_queries,
    schemas,
    session_admin,
    staging,
)
from backend import pqc as pqc_module  # the route's ``pqc`` parameter shadows the name
from backend.capture_text import escape_capture
from backend.db import set_wal
from backend.ingest_service import (
    DuplicateCaptureError,
    IngestInFlightError,
    SessionExistsError,
    ingest_confined_folder,
)
from prowl_guards import GuardError, validate_folder, validate_session_name

_LOG = logging.getLogger(__name__)

OPERAND_BOTH_SUPPLIED = "folder+files:both-supplied"
"""The operand token for a request that sent BOTH a server-side folder and an upload.

Declared as a constant rather than written twice, because the two mutual-exclusion
refusals must be TOLD APART by a test asserting on parsed JSON: 03-14 carries one row
per condition, and "a 4xx" is not something a row can be written against. It is also
what keeps 03-16's generated ``upload x folder-glob-operand`` row from "passing" on a
4xx that this unrelated check produced.
"""

OPERAND_NEITHER_SUPPLIED = "folder+files:neither-supplied"
"""The operand token for a request that sent NEITHER a folder nor any file part."""

BSSID_SHAPE = re.compile(r"\A(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\Z")
"""Six colon-separated hex octets, anchored at BOTH ends.

The shape a path value must have before ``get_network`` will carry it anywhere near
the data layer. Compiled once at import rather than per request, and written as a
PATTERN rather than as any literal address, so no capture-shaped value appears in
this module (D-58, and the tree-content scan ``scripts/hooks/pre-push`` runs).

``\\A``/``\\Z`` rather than ``^``/``$``: ``$`` also matches before a trailing
newline, so ``"00:00:0C:11:22:33\\n"`` would pass a ``$``-anchored test and reach
the query as a value that can never match a stored row -- a malformed request
answered as missing data, which is precisely the 422-vs-404 distinction this
constant exists to keep.

BOTH cases are accepted because the lookup is case-normalised (D-71); the
normalisation itself lives in ``queries.network_detail`` and is deliberately not
repeated here.
"""

BSSID_ACCEPTED = "six colon-separated hex octets"
"""What a refusal of the ``bssid`` path value NAMES as acceptable.

Prose, not the pattern's source text: a caller fixing a request needs the rule, and
echoing a regular expression into a response body publishes an implementation detail
that would then have to stay true of it.
"""


def _error_body(exc, tier, **extra):
    """The failure payload shape ``cli.main.present_operator_error`` established.

    ``{"error": <message>}``, plus ``session_key`` when the failure knew which session
    identity it was working on -- which is the whole reason
    ``prowl_guards.reconcile_session_identity`` raises carrying one -- plus the echoed
    CLI ``tier``. One builder rather than one copy per handler, because the payload is
    the contract and two copies of a contract drift.
    """
    body = {"error": str(exc), "tier": tier}
    session_key = getattr(exc, "session_key", None)
    if session_key:
        body["session_key"] = session_key
    return {**body, **extra}


def guard_error_handler(request, exc):
    """``prowl_guards.GuardError`` -> 400. The caller supplied something we refuse.

    The OPERAND is in the body, not only in the message. The recorded lesson of CR-01
    is that a mitigation logged against one argument reads, in the record, as covering
    the whole operation; the same is true of a refusal a caller reads. A body that
    names ``"folder"`` or ``OPERAND_BOTH_SUPPLIED`` tells the caller which field to
    change, and lets a test bind to the condition rather than to prose.

    The echoed tier is ``cli.EXIT_USAGE``, identical to the 507 and 500 paths: the CLI
    has one structural tier and D-54's whole point is that it does not map one to one
    onto HTTP. The STATUS is what carries the blame; the tier carries the parity.
    """
    return JSONResponse(
        status_code=HTTP_400_BAD_REQUEST,
        content=_error_body(exc, cli.EXIT_USAGE, operand=exc.operand),
    )


def ingest_in_flight_handler(request, exc):
    """``IngestInFlightError`` -> 409, naming the session whose request was declined.

    Nothing about the request is wrong and the server's database is not broken -- the
    server is simply busy, and the remedy is to retry. The status is read from the
    exception type's own ``status_code`` attribute rather than repeated here, so the
    handler and the HTTP test bind to one source.

    The refusal is a REFUSAL and never a queue: ``engine/ingest.py:96`` opens its
    connection with sqlite3's default 5.0 s busy-wait ceiling on a line the D-37 pin
    freezes, and a blocking acquire would convert a bounded refusal into an unbounded
    request and then lose the gamble anyway on a larger capture.
    """
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc, cli.EXIT_USAGE, name=exc.name),
    )


def session_exists_handler(request, exc):
    """``SessionExistsError`` -> 409 with the ``session_key`` and the CLI's remedy."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc, cli.EXIT_USAGE),
    )


def duplicate_capture_handler(request, exc):
    """``DuplicateCaptureError`` -> 409 with the existing ``session_key`` (D-563)."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc, cli.EXIT_USAGE),
    )


def insufficient_storage_handler(request, exc):
    """``backend.limits.InsufficientStorageError`` -> 507, naming both figures.

    **D-54's weighing, recorded here because a status code is a claim about who must
    act.** A full server disk is the SERVER's condition: the identical request succeeds
    on a disk with room. A 4xx would blame the caller and tell them to send less when
    the remedy is to free space. 413 is D-51's answer to SIZE and is not reused here --
    reusing it would merge two different diagnoses into one number. 503 was rejected
    too: it names no cause and its "try again later" reading is what proxies and health
    checks act on, which would describe a full disk as a transient outage of the whole
    service. 507 (RFC 4918 section 11.5) sits on the same server-blame side as the 500
    below and NAMES the condition, so the status and the body's remedy agree.

    The status is read from ``exc.status_code`` -- the exception type's own declared
    attribute -- so the integer lives in exactly one place in this project.

    The body names WHICH filesystem was short, because there are two candidates (the
    multipart spool's temp directory and the capture root) and an operator who frees
    space on the wrong one has learned nothing.

    The echoed tier is ``cli.EXIT_USAGE``, the same as the 500 path: nothing landed,
    and the CLI has no separate tier for "no room".
    """
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(
            exc,
            cli.EXIT_USAGE,
            path=exc.path,
            needed_bytes=exc.needed_bytes,
            free_bytes=exc.free_bytes,
        ),
    )


def structural_failure_handler(request, exc):
    """``cli.CliError`` and ``sqlite3.Error`` -> 500. The SERVER's database, not yours.

    **This is where D-54 diverges from ``cli.py``, and the divergence is the point.**
    ``main`` (``cli.py:1246-1259``) collapses ``CliError``, ``GuardError`` and
    ``sqlite3.Error`` onto one code because "nothing usable was produced" and a shell
    has only the three D-35 tiers to say it with. That was right for a CLI. Over HTTP a
    status code says who must act, and an unknown schema revision or a locked database
    is the server's database rather than the caller's mistake -- presenting it as a 4xx
    would tell the operator to fix their request when there is nothing wrong with it,
    which is T-03-52.

    Two named classes and no catch-all. ``prowl_guards.GuardError`` and ``cli.CliError``
    are deliberately unrelated by inheritance (no shared base, in either direction), and
    that is what makes this split a type distinction rather than a judgement call.

    An exception class nobody anticipated still escapes this module entirely and still
    becomes a 500, through Starlette's ``ServerErrorMiddleware``. That residual is
    T-02-39, accepted, and it is why there is no ``except Exception`` anywhere here: a
    handler would buy the same status while laundering every programming bug into it.

    **A busy or locked database says so (review WR-11).** ``SQLITE_BUSY`` and
    ``SQLITE_LOCKED`` (an ingest holding the write lock past the 5 s timeout) are the
    one structural failure that the same request can get past later, so their body adds
    ``retryable: true``. The query view then offers a retry instead of its D-268
    "retrying will not change the result" paragraph. Nothing else changes shape.
    """
    extra = {}
    code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(exc, sqlite3.Error) and code is not None and (code & 0xFF) in (
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
    ):
        extra["retryable"] = True
    return JSONResponse(
        status_code=HTTP_500_INTERNAL_SERVER_ERROR,
        content=_error_body(exc, cli.EXIT_USAGE, **extra),
    )


def post_ingest(
    request: Request,
    name: Annotated[str, Form()],
    folder: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    """Ingest one session -- from a server-side folder, or from an upload -- and report.

    **A plain ``def``, deliberately, and this is D-53.** FastAPI dispatches a
    non-``async`` handler with ``run_in_threadpool``, so a multi-minute ingest does not
    block the event loop and the read routes stay answerable while it runs. It is also
    what keeps D-51's size ceiling where it can work: the ceiling lives in an ASGI
    middleware counting bytes as they arrive, because by the time this function is
    reached the form has already been parsed and spooled to disk, and a size check here
    would be a REPORT rather than a ceiling. ``tests/test_api_ingest.py`` asserts this
    over the AST, because it is invisible to behaviour.

    **Synchronous by design (D-53).** The request blocks and returns the full report,
    mirroring what ``prowl ingest`` prints. There is no job store in a foundation
    phase: nothing consumes progress until ``prowl serve`` in Phase 05, and spec
    section 10 says ship something runnable early.

    **Exactly one of ``folder`` and ``files``.** Both, or neither, is the caller's
    mistake and is refused with a ``GuardError`` whose operand says WHICH condition
    held -- the route must never guess which path a caller meant, and a shared message
    would leave the two conditions indistinguishable to a test (T-03-64).

    Both branches converge on ``backend.ingest_service.ingest_confined_folder`` (D-52),
    which owns the schema check, the identity reconciliation, the non-blocking ingest
    lock, the two frozen engine calls, the session-scoped re-query and the report. No
    step of it is duplicated here. That single call site is what makes "the upload
    route produces the same result as the folder route" a structural property rather
    than a claim two code paths happen to share today.

    Returns 200 for both tier 0 and tier 1; the report carries ``warnings`` and the
    explicit ``tier``. Everything else is presented by the four handlers above.
    """
    db_path = request.app.state.db_path
    capture_root = request.app.state.capture_root

    if folder and files:
        raise GuardError(
            "this request supplied BOTH a server-side folder and uploaded files;"
            " exactly one of them is accepted, because the two name different"
            " sources for the same session and the server must not guess which one"
            " was meant -- send the folder alone to ingest in place, or the files"
            " alone to upload them",
            operand=OPERAND_BOTH_SUPPLIED,
        )
    if not folder and not files:
        raise GuardError(
            "this request supplied NEITHER a server-side folder nor any uploaded"
            " file; exactly one of them is required -- send 'folder' to ingest a"
            " capture the server can already see, or send 'files' to upload one",
            operand=OPERAND_NEITHER_SUPPLIED,
        )

    name = validate_session_name(name)

    if folder:
        # T-03-05 / T-03-06 / T-03-01 / T-03-04. Two checks, two failure modes, and
        # both are required: `validate_folder` closes the glob-metacharacter operand
        # (CR-01) and deliberately permits `/`, `\` and `..` because a path
        # legitimately contains them, so confinement is the half that closes
        # traversal. On the CLI the missing half was correct -- the operator owns the
        # filesystem -- but over HTTP an unconfined server-side path is an
        # arbitrary-directory read primitive.
        validate_folder(folder)
        confined = config.confine_to_capture_root(folder, capture_root)
        return ingest_confined_folder(db_path, confined, name)

    # D-51 / T-03-63. The free-space precheck runs BEFORE a single byte is staged, and
    # it is the NEWEST guard at the NEWEST entry point -- the shape CR-01 recorded is a
    # rule that exists while nothing fails if the call is deleted, so this call's
    # presence and its ORDERING ahead of staging are both asserted structurally, and
    # 03-14 deletes it to measure what goes red.
    #
    # Peak usage is the request's bytes on BOTH filesystems: the multipart spool rolls
    # over into the system temp directory above 1 MB, and staging then writes the same
    # bytes into <root>/.staging/. `free_space_ok` is the DECISION; `require_free_space`
    # re-measures only to NAME which filesystem was short and by how much, because
    # "no room" without a subject is unactionable when there are two candidates. If
    # space appears between the two calls the request simply proceeds, which is the
    # honest outcome -- there is room now.
    declared_bytes = sum(part.size or 0 for part in files)
    if not limits.free_space_ok(declared_bytes, capture_root):
        limits.require_free_space(declared_bytes, capture_root)

    # `stage_and_consume` rather than a bare `stage_upload`: it owns the unconditional
    # try/finally that tears the staging tree down on EVERY path, including the
    # KeyboardInterrupt that is this tool's routine D-31 interruption, and duplicating
    # that teardown here would be a second copy of a safety mechanism (T-03-19).
    # Staging lives INSIDE the capture root (D-50) so confinement keeps one
    # unconditional signature with no bypass flag; the staging path is
    # server-constructed, so no caller-supplied folder string exists on this route at
    # all, and the folder route refuses the `.staging` subtree (T-03-04).
    return staging.stage_and_consume(
        files,
        name,
        capture_root,
        lambda staged_folder: ingest_confined_folder(db_path, staged_folder, name),
    )


def _card_model(card):
    """Turn a ``backend.queries`` card dict into a :class:`schemas.SessionCard`.

    ``queries`` names the primary key ``id`` (it is a ``session`` column) while the
    response model names it ``session_id`` (it is a field on a card that also carries
    a ``session_key``). One adapter, here, rather than a rename in either layer.
    """
    return schemas.SessionCard(session_id=card["id"], **card)


def _network_row_model(row):
    """Turn a ``backend.queries`` network-table row dict into a :class:`schemas.NetworkRow`.

    The same one-adapter rule ``_card_model`` states: if a key ever has to be renamed
    between the query layer and the response layer, it is renamed HERE, in one place,
    and never in both layers.

    **Today that rule costs exactly zero renames, and that is deliberate rather than
    an accident of naming.** 04-03 chose to emit ``vendor`` from the page query --
    even though the column it reads is the ``ap`` table's manufacturer -- and to
    convert ``hidden``, ``is_self`` and ``locally_admin`` to ``bool`` there, beside
    ``session_meta``'s identical treatment of ``has_track``, so that the SQLite
    integer never reaches a caller as a ``0``/``1`` that could be summed. A rename
    performed here as well would be a SECOND place the two names have to agree, and
    two places that must agree are how a field silently goes missing.

    So this function validates and does nothing else. ``err_m``, ``est_lat`` and
    ``est_lon`` pass through UNTOUCHED -- no rounding, no defaulting, no reformatting.
    The radius arrives already derived, on the query's own connection, and a
    coordinate that got rounded anywhere on this path would break the exact equality
    that derivation rests on. The keyword expansion is also the guard: a key the
    query starts emitting that the model does not declare fails loudly here rather
    than being dropped on the floor.
    """
    return schemas.NetworkRow(**row)


def _refused_parameter(operand, accepted):
    """A 422 naming WHICH query parameter was refused and what this route accepts.

    The caller's own value is NOT echoed back. The operand and the accepted set are
    everything a caller needs to fix the request, and reflecting an arbitrary
    caller-supplied string into a response body is a sink D-58 has no reason to
    tolerate on a route whose other parameters carry ESSID text.

    The body is built by ``_error_body``, so this refusal parses as the same payload
    shape as every other failure this API produces -- one contract, not two.

    **Both promises above now hold for the FRAMEWORK's refusals too, and until
    review finding WR-04 they did not.** ``id``, ``limit``, ``offset`` and
    ``hide_self`` are typed, so FastAPI rejects a malformed value before any handler
    body runs; that rejection used to bypass every registered handler and answer with
    its own ``{"detail": [...{"input": <the caller's raw text>}...]}``.
    ``validation_error_handler`` routes it through here instead.
    """
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE_CONTENT,
        content=_error_body(
            f"unacceptable value for {operand}",
            cli.EXIT_USAGE,
            operand=operand,
            accepted=accepted,
        ),
    )


def validation_error_handler(request, exc):
    """The FRAMEWORK's own refusal, re-shaped into this API's one error payload.

    **Review finding WR-04.** ``_refused_parameter``'s docstring promises that "the
    caller's own value is NOT echoed back", and ``get_session``' promises that "a
    caller parses one payload shape from this API and not two". Four parameters --
    ``id: int``, ``limit: int``, ``offset: int`` and ``hide_self: bool`` -- are
    validated by FastAPI BEFORE any handler body runs, and until this handler was
    registered ``RequestValidationError`` bypassed all four of the existing ones.
    Measured on the tree before it was:

    .. code-block:: text

        GET /sessions/1/networks?hide_self=bogus
          -> 422 {"detail":[{"type":"bool_parsing","loc":["query","hide_self"],
                             "msg":"...","input":"bogus"}]}

    So the route reflected arbitrary caller text AND emitted a SECOND error-body
    shape, breaking both promises at once.

    **Honest severity, because the record must not be broader than the code.** ``q``
    -- the one parameter that carries ESSID text -- is typed ``str | None`` and can
    never fail validation, so the reflected value was always something the caller
    typed rather than anything from the capture. This is a broken guarantee and an
    inconsistent contract; it was not a live capture-identifier leak.

    **Only the OPERAND and the framework's own ACCEPTED-set message cross into the
    body; ``input`` never does.** Pydantic composes ``msg`` from the error type and
    its context ("Input should be a valid boolean, unable to interpret input"), not
    from the value -- the value lives in the separate ``input`` key, which this
    handler does not read. A custom validator raising ``ValueError`` could put a
    value into ``msg``; there is none on any parameter of any route here, and if one
    is ever added it must build its own message.

    An ``extra_forbidden`` body error names operand ``body``: its last location element is the caller's own key.

    The FIRST error only. A caller fixing a request fixes one parameter at a time,
    and enumerating every failure would put more caller text in the body for no
    remedy the first one does not already give.
    """
    first = exc.errors()[0]
    location = first.get("loc") or ()
    operand = str(location[-1]) if location else "request"
    if first.get("type") == "extra_forbidden":
        operand = "body"  # the last loc element is the CALLER's key; never reflect it
    return _refused_parameter(operand, first["msg"])


def query_refusal_handler(request, exc):
    """``query.QueryRefusal`` -> 422 with ``{error, tier, operand, accepted}`` (D-262, D-17).

    The message is the validator's condition text, shown verbatim; the caller's value
    is never in it, so nothing here can reflect caller text. A duplicate saved-query or report name
    adds ``existing_id`` and ``existing_name`` so the UI's Replace can target the entry.
    """
    extra = {}
    if isinstance(exc, (saved_queries.DuplicateNameError, reports.ReportDuplicateNameError)):
        extra = {"existing_id": exc.existing_id, "existing_name": exc.existing_name}
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE_CONTENT,
        content=_error_body(
            exc, cli.EXIT_USAGE, operand=exc.operand, accepted=exc.accepted, **extra
        ),
    )


def _iso_utc(epoch):
    """Epoch seconds -> ISO-8601 UTC ending in ``Z``."""
    moment = datetime.datetime.fromtimestamp(epoch, tz=datetime.UTC)
    return moment.isoformat().replace("+00:00", "Z")


def _saved_detail_model(entry, valid, refusal):
    """The one adapter from a stored entry to ``SavedQueryDetail``."""
    return schemas.SavedQueryDetail(
        id=entry["id"],
        name=entry["name"],
        query=entry["query"],
        view=schemas.SavedQueryView(**entry["view"]),
        created_utc=_iso_utc(entry["created_utc"]),
        updated_utc=_iso_utc(entry["updated_utc"]),
        valid=valid,
        refusal=refusal,
    )


def _saved_not_found():
    return JSONResponse(
        status_code=HTTP_404_NOT_FOUND,
        content={
            "error": "no saved query with this id",
            "operand": "saved_query_id",
            "tier": cli.EXIT_USAGE,
        },
    )


def _saved_id_out_of_range(saved_id):
    """Review WR-04: an id SQLite cannot bind (past int64) names no entry; it is the 404.

    Before this check ``GET /saved-queries/99999999999999999999999`` reached the bind and
    raised ``OverflowError``, a 500. Every id the store issues is in ``1.._SQLITE_INT_MAX``.
    """
    return not 1 <= saved_id <= _SQLITE_INT_MAX


def _deleted_ref(t):
    """The wire fields of a tombstone (D-406)."""
    return {
        "session_key": t["session_key"],
        "label": t["label"],
        "deleted_utc": t["deleted_utc"],
    }


def _deletion_refusal(path, keys):
    """The tombstone of the first deleted (not live) key in ``keys``, else ``None`` (D-406)."""
    return queries.first_deleted_session(path, keys)


def _report_scope_keys(entry):
    """The session keys a stored report's default scope names, in order (empty if none)."""
    try:
        scope = json.loads(entry["definition_text"]).get("default_scope")
    except (ValueError, AttributeError):
        return []
    if not isinstance(scope, dict) or scope.get("kind") != "sessions":
        return []
    keys = scope.get("sessions")
    return [k for k in keys if isinstance(k, str)] if isinstance(keys, list) else []


def _report_deleted_message(entry, t):
    """The D-406 wording for a report whose session ``t`` (a tombstone) was deleted."""
    return (
        f'Report "{escape_capture(entry["name"])}" can\'t run. Its session '
        f'"{escape_capture(t["label"])}" was deleted on {t["deleted_utc"][:10]} (UTC).'
    )


_EXPLICIT_OPERAND = re.compile(r"^(scope|compare_to)\.sessions\[(\d+)\]$")


def _explicit_scope_deletion(path, entry, exc, scope_obj, compare_obj):
    """The deletion 422 for an explicit scope naming a deleted drive, else ``None`` (TD-1).

    ``exc`` is the unknown-key refusal ``report_render.resolve`` raised. Every key of the
    refused operand is checked against the tombstones, so a never-existed key listed
    before a deleted drive still gets the deletion message. The caller's keys are looked
    up, never echoed.
    """
    m = _EXPLICIT_OPERAND.match(str(getattr(exc, "operand", "")))
    if m is None:
        return None
    obj = scope_obj if m.group(1) == "scope" else compare_obj
    if not isinstance(obj, dict) or obj.get("kind") != "sessions":
        return None
    keys = obj.get("sessions")
    if not isinstance(keys, list):
        return None
    t = _deletion_refusal(path, [k for k in keys if isinstance(k, str)])
    if t is None:
        return None
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "error": _report_deleted_message(entry, t),
            "tier": cli.EXIT_USAGE,
            "operand": exc.operand,
            "deleted": _deleted_ref(t),
        },
    )


def _report_deletion(path, entry, refusal):
    """Rewrite a report refusal to name the deleted session, when one is the cause (D-406)."""
    if refusal is None:
        return None
    t = _deletion_refusal(path, _report_scope_keys(entry))
    if t is None:
        return refusal
    return {
        "error": _report_deleted_message(entry, t),
        "operand": refusal["operand"],
        "deleted": _deleted_ref(t),
    }


def _revalidated(path, entry):
    """Re-validate the stored query against the live session keys (D-261, D-272)."""
    keys = frozenset(s["session_key"] for s in queries.list_sessions(path))
    try:
        query.validate(entry["query"], session_keys=keys)
    except query.QueryRefusal as exc:
        error, deleted = str(exc), None
        t = _deletion_refusal(path, query.referenced_session_keys_text(entry["query"]))
        if t is not None:
            error = (
                f'Its session "{escape_capture(t["label"])}" was deleted on '
                f'{t["deleted_utc"][:10]} (UTC).'
            )
            deleted = _deleted_ref(t)
        return _saved_detail_model(
            entry,
            False,
            schemas.SavedQueryRefusal(error=error, operand=exc.operand, deleted=deleted),
        )
    return _saved_detail_model(entry, True, None)


def list_saved_queries(request: Request):
    """Every saved query, newest first; a fresh database writes nothing (D-261)."""
    return [
        schemas.SavedQuerySummary(
            id=e["id"], name=e["name"], updated_utc=_iso_utc(e["updated_utc"])
        )
        for e in saved_queries.list_saved(request.app.state.db_path)
    ]


def get_saved_query(request: Request, id: int):
    """One saved query, re-validated now: ``valid`` and ``refusal``, never silently fixed."""
    if _saved_id_out_of_range(id):
        return _saved_not_found()
    db = request.app.state.db_path
    entry = saved_queries.get_saved(db, id)
    if entry is None:
        return _saved_not_found()
    return _revalidated(db, entry)


def _refuse_repeated_keys(pairs):
    """``object_pairs_hook``: a JSON object that names one key twice is a refusal.

    The key is not echoed (D-58): the operand is ``body`` and the message is fixed.
    """
    if len({key for key, _ in pairs}) != len(pairs):
        raise query.QueryRefusal("the request body repeats a key", "body")
    return dict(pairs)


async def _no_repeated_body_keys(request: Request):
    """Review WR-03: a saved-query body that repeats a key, at any depth, is a 422.

    The framework's JSON decoder keeps the LAST of two equal keys, so
    ``{"name": "x", "name": "y"}`` used to save ``y`` without a word (QRY-03: never
    coerced). The body is parsed once more here, with a hook that refuses the repeat.
    A body that is not JSON at all is left to the framework's own refusal.
    """
    try:
        json.loads(await request.body(), object_pairs_hook=_refuse_repeated_keys)
    except ValueError:
        return


_NO_REPEATED_BODY_KEYS = Depends(_no_repeated_body_keys)


_ORIGIN_REFUSED_MESSAGE = (
    "this write came from a page that is not PROWL; "
    "open PROWL at its own address and try again"
)


class OriginRefused(Exception):
    """A write came from a page that is not PROWL. 403; the message is constant."""

    status_code = 403
    operand = "origin"


def require_local_origin(request: Request):
    """Refuse a write whose browser-supplied origin is not a loopback page (D-414).

    Defence in depth for every POST, PUT, PATCH and DELETE (D-425, PUT included). No
    Origin header (the CLI, scripts, ``http.client``, tests) passes. ``Origin: null``,
    ``Sec-Fetch-Site: cross-site`` and any non-loopback host are refused. D-421: writes
    require loopback serving; there is no same-origin LAN widening, so a server started
    with a LAN ``--host`` refuses browser writes.

    The host is taken from ``urlsplit(origin).hostname`` and judged by
    ``cli.is_loopback_host``, NOT by comparing against ``LOOPBACK_HOSTS``: urlsplit
    strips the brackets from ``[::1]``, so a string comparison would refuse IPv6.

    Measured: FastAPI parses a form or multipart body BEFORE it solves dependencies, so
    a refused cross-site upload is spooled first (the request size limit still bounds
    it); the refusal is not an early one and nothing is promised beyond "nothing lands".
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise OriginRefused(_ORIGIN_REFUSED_MESSAGE)
    origin = request.headers.get("origin")
    if origin is None:
        return
    if origin == "null":
        raise OriginRefused(_ORIGIN_REFUSED_MESSAGE)
    try:
        host = urllib.parse.urlsplit(origin).hostname
    except ValueError:
        host = None
    if host is None or not cli.is_loopback_host(host):
        raise OriginRefused(_ORIGIN_REFUSED_MESSAGE)


_LOCAL_ORIGIN = Depends(require_local_origin)


def origin_refused_handler(request, exc):
    """``OriginRefused`` -> 403 in the project's ``{error, tier, operand}`` shape."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc, cli.EXIT_USAGE, operand=exc.operand),
    )


def post_saved_query(
    request: Request,
    body: schemas.SavedQueryCreate,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Save a new named query; a duplicate name is a 422 and never an overwrite (D-262)."""
    db = request.app.state.db_path
    entry = saved_queries.create_saved(
        db, body.name, body.query, body.view.model_dump()
    )
    return _revalidated(db, entry)


def put_saved_query(
    request: Request,
    id: int,
    body: schemas.SavedQueryOverwrite,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """The explicit overwrite of query and view; the name stays."""
    if _saved_id_out_of_range(id):
        return _saved_not_found()
    db = request.app.state.db_path
    try:
        entry = saved_queries.overwrite_saved(db, id, body.query, body.view.model_dump())
    except saved_queries.SavedQueryNotFound:
        return _saved_not_found()
    return _revalidated(db, entry)


def patch_saved_query(
    request: Request,
    id: int,
    body: schemas.SavedQueryRename,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Rename an entry."""
    if _saved_id_out_of_range(id):
        return _saved_not_found()
    db = request.app.state.db_path
    try:
        entry = saved_queries.rename_saved(db, id, body.name)
    except saved_queries.SavedQueryNotFound:
        return _saved_not_found()
    return _revalidated(db, entry)


def delete_saved_query(request: Request, id: int):
    """Delete an entry: 204 with an empty body, or the 404."""
    if _saved_id_out_of_range(id) or not saved_queries.delete_saved(
        request.app.state.db_path, id
    ):
        return _saved_not_found()
    return Response(status_code=204)


def _report_not_found():
    return JSONResponse(
        status_code=HTTP_404_NOT_FOUND,
        content={
            "error": "no report with this id",
            "operand": "report_id",
            "tier": cli.EXIT_USAGE,
        },
    )


def _report_detail(path, entry):
    """The one adapter from a stored report to ``ReportDetail``, re-validated now (D-274)."""
    valid, refusal = reports.revalidate(path, entry)
    refusal = _report_deletion(path, entry, refusal)  # Phase 17 (D-406)
    return schemas.ReportDetail(
        id=entry["id"],
        name=entry["name"],
        definition=entry["definition_text"],
        created_utc=_iso_utc(entry["created_utc"]),
        updated_utc=_iso_utc(entry["updated_utc"]),
        valid=valid,
        refusal=None if refusal is None else schemas.ReportRefusal(**refusal),
    )


def list_reports(request: Request):
    """Every report, newest first; a fresh database writes nothing (D-287)."""
    return [
        schemas.ReportSummary(
            id=e["id"],
            name=e["name"],
            sections=e["sections"],
            updated_utc=_iso_utc(e["updated_utc"]),
        )
        for e in reports.list_reports(request.app.state.db_path)
    ]


def get_report_limits(request: Request):
    """The report limits the editor states, from ``backend/limits.py`` (R-10.2-17)."""
    return schemas.ReportLimits(
        max_sections=limits.MAX_REPORT_SECTIONS,
        max_text_chars=limits.MAX_TEXT_SECTION_CHARS,
        max_name_chars=limits.MAX_NAME_CHARS,
    )


def get_report(request: Request, id: int):
    """One report, re-validated now: ``valid`` and ``refusal``, never failing (D-274)."""
    if _saved_id_out_of_range(id):
        return _report_not_found()
    db = request.app.state.db_path
    entry = reports.get_report(db, id)
    if entry is None:
        return _report_not_found()
    return _report_detail(db, entry)


def post_report(
    request: Request,
    body: schemas.ReportCreate,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Save a new named report; a duplicate name is a 422 and never an overwrite."""
    db = request.app.state.db_path
    entry = reports.create_report(db, body.name, body.definition)
    return _report_detail(db, entry)


def put_report(
    request: Request,
    id: int,
    body: schemas.ReportOverwrite,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """The explicit overwrite of the definition; the name stays."""
    if _saved_id_out_of_range(id):
        return _report_not_found()
    db = request.app.state.db_path
    try:
        entry = reports.overwrite_report(db, id, body.definition)
    except reports.ReportNotFound:
        return _report_not_found()
    return _report_detail(db, entry)


def patch_report(
    request: Request,
    id: int,
    body: schemas.ReportRename,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Rename a report; a taken name is a refusal, never an overwrite."""
    if _saved_id_out_of_range(id):
        return _report_not_found()
    db = request.app.state.db_path
    try:
        entry = reports.rename_report(db, id, body.name)
    except reports.ReportNotFound:
        return _report_not_found()
    return _report_detail(db, entry)


def delete_report(request: Request, id: int):
    """Delete a report: 204 with an empty body, or the 404."""
    if _saved_id_out_of_range(id) or not reports.delete_report(request.app.state.db_path, id):
        return _report_not_found()
    return Response(status_code=204)


def _report_model(request, id, scope, compare_to):
    """The ONE run model for a report: ``(model, None)`` or ``(None, refusal_response)``.

    Shared by the run and export routes so the page and the file are built from the same
    code and cannot disagree (D-287, D-289). Order: repeated parameters, the id guard, the
    404, re-validation of the stored definition (422; the default scope's liveness only
    when no ``scope`` is given, WR-05), the scope parameters (an absent ``scope`` is the
    stored default), then the build. A database change during the build
    is the 409. An explicit ``scope`` / ``compare_to`` naming a deleted drive refuses with
    the D-406 deletion message, like the default scope (TD-1, SESS-10/CMP-09).
    """
    refused = _repeated_parameter(request, ("scope", "compare_to"))
    if refused is not None:
        return None, refused
    if _saved_id_out_of_range(id):
        return None, _report_not_found()
    db = request.app.state.db_path
    entry = reports.get_report(db, id)
    if entry is None:
        return None, _report_not_found()
    # WR-05: the stored default scope is only read when the run names no ``scope``, so
    # only then can a deleted session in it refuse the run. Shape checks always apply.
    valid, refusal = reports.revalidate(db, entry, default_scope_liveness=scope is None)
    if not valid:
        refusal = _report_deletion(db, entry, refusal)  # Phase 17 (D-406)
        content = {
            "error": refusal["error"],
            "tier": cli.EXIT_USAGE,
            "operand": refusal["operand"],
        }
        if "deleted" in refusal:
            content["deleted"] = refusal["deleted"]
        return None, JSONResponse(status_code=HTTP_422_UNPROCESSABLE_CONTENT, content=content)
    scope_obj = None if scope is None else reports.parse_scope(scope, "scope")
    compare_obj = None if compare_to is None else reports.parse_scope(compare_to, "compare_to")
    try:
        model = report_render.build(
            db, entry, scope_obj, compare_obj, now=report_export._utc_now()
        )
    except query.QueryRefusal as exc:
        response = _explicit_scope_deletion(db, entry, exc, scope_obj, compare_obj)
        if response is None:
            raise
        return None, response
    except report_render.ReportDatabaseChanged as exc:
        return None, JSONResponse(
            status_code=HTTP_409_CONFLICT,
            content={"error": str(exc), "operand": "report", "tier": cli.EXIT_USAGE},
        )
    return model, None


def get_report_run(
    request: Request,
    id: int,
    scope: str | None = None,
    compare_to: str | None = None,
):
    """Run a report over a scope (and optionally a comparison scope): the run model."""
    model, refused = _report_model(request, id, scope, compare_to)
    if refused is not None:
        return refused
    return schemas.ReportRun.model_validate(model)


def get_report_export(
    request: Request,
    id: int,
    scope: str | None = None,
    compare_to: str | None = None,
):
    """The same run model as a self-contained HTML download (D-282, D-285, D-289).

    One model builds the body and the filename. The headers keep the file inert even if
    it is opened from the app origin: attachment disposition, ``nosniff`` and a CSP that
    allows inline style only and sandboxes everything else.
    """
    model, refused = _report_model(request, id, scope, compare_to)
    if refused is not None:
        return refused
    now = report_export._utc_now()
    body = report_export.html_bytes(model, now=now)
    filename = report_export.export_filename(model["report"]["name"], now)
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        },
    )


def get_query_fields(request: Request):
    """The field allowlist the frontend renders (D-254, D-258, D-272).

    Declares no ``db`` parameter; the path is read from ``request.app.state``.
    """
    return schemas.QueryFields(**query.fields_payload(request.app.state.db_path))


#: The largest integer SQLite binds; a larger ``offset`` would be an OverflowError (a 500).
_SQLITE_INT_MAX = 2**63 - 1

#: Integer query-parameter text: ASCII digits with an optional minus, nothing else. FastAPI's
#: lax ``int`` accepted ``limit=1.0`` as ``1`` (review WR-03, QRY-03: never coerced).
_INTEGER_TEXT = re.compile(r"-?[0-9]{1,20}")


def _repeated_parameter(request, keys):
    """Review WR-03: a query parameter given twice is refused, never last-wins."""
    for key in keys:
        if len(request.query_params.getlist(key)) > 1:
            return _refused_parameter(key, "one value")
    return None


def _page_parameters(limit, offset):
    """``(limit, offset, None)`` as ints, or ``(None, None, refusal)``. Text is never coerced."""
    if limit is None:
        limit_n = queries.DEFAULT_PAGE_SIZE
    elif _INTEGER_TEXT.fullmatch(limit) is None:
        return None, None, _refused_parameter("limit", f"1..{queries.MAX_PAGE_SIZE}")
    else:
        limit_n = int(limit)
    if offset is None:
        offset_n = 0
    elif _INTEGER_TEXT.fullmatch(offset) is None:
        return None, None, _refused_parameter("offset", "0 or greater")
    else:
        offset_n = int(offset)
    if not 1 <= limit_n <= queries.MAX_PAGE_SIZE:
        return None, None, _refused_parameter("limit", f"1..{queries.MAX_PAGE_SIZE}")
    if offset_n < 0:
        return None, None, _refused_parameter("offset", "0 or greater")
    if offset_n > _SQLITE_INT_MAX:
        return None, None, _refused_parameter("offset", f"0..{_SQLITE_INT_MAX}")
    return limit_n, offset_n, None


def _query_parameter_refusal(q, sort, dir):
    """The ``q`` / ``sort`` / ``dir`` refusals shared by ``/query`` and ``/query/export``.

    One helper so the two routes cannot drift. Returns the 422 response, or None.
    """
    if q is None or q == "":
        return _refused_parameter("q", "a v1 query tree")
    if sort not in query.QUERY_SORT_KEYS:
        return _refused_parameter("sort", sorted(query.QUERY_SORT_KEYS))
    if dir not in queries.SORT_DIRECTIONS:
        return _refused_parameter("dir", list(queries.SORT_DIRECTIONS))
    return None


def get_query(
    request: Request,
    q: str | None = None,
    sort: str = query.QUERY_DEFAULT_SORT,
    dir: str = query.QUERY_DEFAULT_DIR,
    limit: str | None = None,
    offset: str | None = None,
):
    """One page of the query over every session (D-253, D-263).

    Refusal order, all before the database is touched: ``q`` missing or empty, then
    ``sort``, ``dir``, ``limit``, ``offset``; then ``query.run_query``, whose
    ``QueryRefusal`` propagates to ``query_refusal_handler``. The accepted sets are read
    from the data-layer constants. An ambiguous error radius on the page is the
    structural 500 through ``cli.CliError`` (D-268), as for the network table. No
    ``db`` parameter is declared.

    Review WR-03: a parameter given twice is refused first, and ``limit`` / ``offset``
    are read as text and accepted only as plain integers (``1.0`` is refused).
    """
    refused = _repeated_parameter(request, ("q", "sort", "dir", "limit", "offset"))
    if refused is not None:
        return refused
    refused = _query_parameter_refusal(q, sort, dir)
    if refused is not None:
        return refused
    limit, offset, refused = _page_parameters(limit, offset)
    if refused is not None:
        return refused
    page = query.run_query(request.app.state.db_path, q, sort, dir, limit, offset)
    return schemas.QueryPage(
        rows=[schemas.QueryRow(**r) for r in page["rows"]],
        total=page["total"],
        scope_total=page["scope_total"],
        limit=page["limit"],
        offset=page["offset"],
        disclosure=page["disclosure"],
    )


def get_query_export(
    request: Request,
    q: str | None = None,
    sort: str = query.QUERY_DEFAULT_SORT,
    dir: str = query.QUERY_DEFAULT_DIR,
    hide: str | None = None,
    name: str | None = None,
):
    """The whole result of the query as a CSV download (QRY-02, D-264).

    ``q``, ``sort`` and ``dir`` are refused exactly as ``get_query`` refuses them, and
    ``query.export_rows`` validates the tree, so a refused query is the JSON 422 and no
    CSV. ``hide`` is a comma list of hideable result columns. Absent and present-and-empty
    (``hide=``) both mean nothing hidden: this API has no display default
    (``QUERY_DEFAULT_HIDE`` lives in the frontend URL layer, where absent and ``hide=``
    differ), and the frontend never relies on absence because it always sends the
    effective list. The empty string is mapped to no columns BEFORE any split, because
    ``"".split(",")`` is ``[""]``. ``name`` is sanitised for the filename. A parameter
    given twice is refused (review WR-03).
    """
    refused = _repeated_parameter(request, ("q", "sort", "dir", "hide", "name"))
    if refused is not None:
        return refused
    refused = _query_parameter_refusal(q, sort, dir)
    if refused is not None:
        return refused
    hidden = []
    if hide:
        hidden = hide.split(",")
        if len(set(hidden)) != len(hidden) or any(
            c not in query.HIDEABLE_RESULT_COLUMNS for c in hidden
        ):
            return _refused_parameter("hide", list(query.HIDEABLE_RESULT_COLUMNS))
    if name is not None and len(name) > limits.MAX_NAME_CHARS:
        return _refused_parameter("name", f"at most {limits.MAX_NAME_CHARS} characters")
    result = query.export_rows(request.app.state.db_path, q, sort, dir)
    # D-623 / RESEARCH Pitfall 6a: collector stays hideable in a view so stored views
    # validate, but the file always names it; every other column follows the hide list.
    visible = [
        c
        for c in query.RESULT_COLUMNS
        if c in query_export.EXPORT_COLUMNS and (c == "collector" or c not in hidden)
    ]
    body = query_export.csv_bytes(result["rows"], visible, result["state_names"])
    filename = query_export.export_filename(name, query_export._utc_now())
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def get_sessions(request: Request):
    """Every session's API-04 card, in ingest order. ``[]`` on a fresh database.

    **This response deliberately carries NO field naming the route a session was
    ingested through, and that omission is load-bearing rather than an oversight.**
    Nothing in the 11-table schema records the route; adding a column would mean
    editing ``engine/schema.sql``, which the D-37 pin freezes; and the two ingest
    routes were MEASURED byte-identical across all 11 tables, which is exactly the
    property ROADMAP criterion 3 demands. Recording the route would be the one
    deliberate difference between them. Do not add it back (T-03-54).

    Every figure here is SESSION-SCOPED (D-56). Nothing DB-wide is merged in: the
    interpolation pass returns totals across the database, and rendering one as the
    other is T-02-15, the failure this project's core value exists to prevent.
    """
    cards = queries.session_cards(request.app.state.db_path)
    return [_card_model(card) for card in cards]


def get_health(request: Request):
    """Server identity for the launcher (D-383, D-384).

    Exactly four fields and no capture-derived text. The launcher reuses a server only
    when ``app`` is ``prowl`` and ``db`` equals its own database's realpath.
    """
    return {
        "app": "prowl",
        "version": report_export.prowl_version(),
        "db": os.path.realpath(request.app.state.db_path),
        "pid": os.getpid(),
    }


def get_summary(request: Request):
    """SESS-01's metric row: the whole database's figures, on a fresh DB all zeros.

    **This is ``get_sessions``' docstring read from the other side.** Every figure
    there is SESSION-SCOPED and nothing DB-wide is merged in; every figure HERE is
    DB-WIDE and nothing session-scoped is merged in. It is the one D-56 rule, and
    the reason this is a separate route with a separate model rather than four more
    keys on ``GET /sessions``: rendering a database total as a session figure, or
    the reverse, is T-02-15 -- the failure this project's core value exists to
    prevent -- and the browser summing the cards it already has would reintroduce it
    one layer up, where no test looks. ``aps`` and ``clients`` in particular are
    DISTINCT counts (D-06): the engine deduplicates across sessions, so summing the
    cards would count an AP seen on three drives three times.

    **No 404 arm, deliberately.** ``get_session_networks`` states the rule this
    follows: 404 describes the REQUEST; an empty page describes the DATA. This
    request carries no parameters at all, so there is nothing it could be wrong
    about, and an empty database is a real answer -- rendered as the derived zeros
    D-08 requires, never as ``null`` and never as a refusal.

    ``snapshots_kept`` is the one non-figure here: the snapshot retention, added by
    Phase 17 (see the ``schemas.Summary`` paragraph).
    """
    return schemas.Summary(
        **queries.summary(request.app.state.db_path),
        snapshots_kept=limits.SNAPSHOTS_KEPT,
    )


def get_session(request: Request, id: int):
    """One session's full API-05 detail, or 404 when there is no such row.

    The card is NESTED under ``card`` rather than flattened, and that is D-56 at the
    response layer: a reader who takes a number off ``detail.card`` has a session
    figure, and no reading of this object confuses it with a database total.
    ``db_totals`` and ``interpolation`` are ``null`` here because a plain read re-runs
    no DB-wide interpolation pass -- and D-55's rule forbids inventing zeros to fill
    them, since a reader could not then tell "did not run" from "estimated nothing".

    The 404 body keeps the same ``{"error": ..., "tier": ...}`` shape as every other
    refusal, so a caller parses one payload shape from this API and not two.

    **AMENDED BY PHASE 07.3 (D-177, D-178).** ``track_states`` -- the set of states the
    session's GPS track crossed -- is computed ONCE per request, after the 404 guard,
    by ``queries.track_states`` (D-178 "memoised per session per request"), and placed
    beside the card so the 8.1 list (``get_sessions``) never computes it.
    """
    card = queries.session_card(request.app.state.db_path, id)
    if card is None:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": f"no session with id {id} in this database",
                "operand": "session_id",
                "tier": cli.EXIT_USAGE,
            },
        )
    track_states = queries.track_states(request.app.state.db_path, id)
    return schemas.SessionDetail(card=_card_model(card), track_states=track_states)


def session_not_live_handler(request, exc):
    """``session_admin.SessionNotLive`` -> 409: the tab's (id, key) pair is stale."""
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc, cli.EXIT_USAGE, operand=exc.operand),
    )


def patch_session(
    request: Request,
    id: int,
    body: schemas.SessionRename,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Set or clear a session's display label (SESS-06, D-397); never touches name or key."""
    if _saved_id_out_of_range(id):
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": f"no session with id {id} in this database",
                "operand": "session_id",
                "tier": cli.EXIT_USAGE,
            },
        )
    result = session_admin.rename_session(
        request.app.state.db_path, id, body.session_key, body.label
    )
    return schemas.SessionLabelResult(**result)


def post_sessions_delete(
    request: Request,
    body: schemas.SessionBatch,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Delete one or many sessions through the shared delete (SESS-07, SESS-11, D-398)."""
    for ref in body.sessions:
        if _saved_id_out_of_range(ref.id):
            return JSONResponse(
                status_code=HTTP_404_NOT_FOUND,
                content={
                    "error": f"no session with id {ref.id} in this database",
                    "operand": "session_id",
                    "tier": cli.EXIT_USAGE,
                },
            )
    result = session_admin.delete_sessions(
        request.app.state.db_path, [(s.id, s.session_key) for s in body.sessions]
    )
    return schemas.SessionDeleteResult(**result)


def post_sessions_impact(
    request: Request,
    body: schemas.SessionBatch,
    _unique: None = _NO_REPEATED_BODY_KEYS,
):
    """Read-only delete pre-check for a selection (SESS-08, SESS-11, D-417)."""
    for ref in body.sessions:
        if _saved_id_out_of_range(ref.id):
            return JSONResponse(
                status_code=HTTP_404_NOT_FOUND,
                content={
                    "error": f"no session with id {ref.id} in this database",
                    "operand": "session_id",
                    "tier": cli.EXIT_USAGE,
                },
            )
    result = session_admin.impact(
        request.app.state.db_path, [(s.id, s.session_key) for s in body.sessions]
    )
    return schemas.SessionImpact(**result)


def get_session_networks(
    request: Request,
    id: int,
    q: str | None = None,
    security: str | None = None,
    band: str | None = None,
    hide_self: bool = False,
    pqc: str | None = None,
    sort: str = "bssid",
    dir: str = "asc",
    limit: int = queries.DEFAULT_PAGE_SIZE,
    offset: int = 0,
):
    """One page of API-06's network table for a session, plus the FILTER total.

    **The order of the four steps below is the contract, not a preference.** The two
    parameter refusals come FIRST, before the database is touched at all, so a
    caller-supplied identifier is refused rather than carried anywhere near a
    statement. ``sort`` and ``dir`` are checked for MEMBERSHIP in
    ``queries.SORTABLE_COLUMNS`` and ``queries.SORT_DIRECTIONS`` -- read from those
    constants, never against a second list typed out here, because two lists that
    must agree are how an allowlist drifts. That is D-64's second reason made
    OBSERVABLE: the data layer's statement merely fails to recognise an unknown name
    and falls through to its tie-break, which is a safe floor but a silent one, and a
    caller who misspells a column would otherwise get the default ordering with
    nothing in the response to say so.

    ``limit`` outside ``1..queries.MAX_PAGE_SIZE`` and a negative ``offset`` are
    refused the same way. The data layer clamps them too, and that is not a
    duplicated check but a different one: the clamp is the BOUND, which a future
    non-HTTP caller must not be able to skip, while this refusal is the user-visible
    ERROR, so a client asking for 5,000 rows learns it was refused instead of quietly
    receiving 200 (D-65 -- the page-size cap is what bounds the response).

    **404 describes the REQUEST; an empty page describes the DATA (D-54 / D-71).**
    The session is resolved first and its absence is structural -- the row is looked
    up and tested against ``None``, the same shape ``get_session`` uses, with the
    same body. A session that EXISTS but whose filters match nothing is a 200 with
    ``total: 0`` and ``rows: []``, never a 404: the request was perfectly good and
    the honest answer is that nothing matched.

    **``hide_self`` defaults to False (D-66).** Only 8 of this capture's thousands of APs
    are the operator's own kit, and the operator opts IN to hiding them. A
    default-on filter would mean the very first view of the table is already
    silently incomplete, which is the map-lying failure reached through the
    table instead of through a coordinate.

    **This route derives no error radius and opens no connection of its own.** The
    per-row radius arrives already computed by the page query, on the connection
    that query holds while it holds it. The derivation takes an OPEN connection,
    and the page query closes its own before returning, so a radius computed here
    could only be reached through the data module's private connection helper --
    a second connection path, the exact shape Phase 03 deleted. Nothing on this
    path rounds a coordinate either, because that derivation's equality on REAL
    doubles is exact only while the values are bit-for-bit copies.

    **AMENDED BY PHASE 07.2 (D-156, D-162): ``pqc`` and the derived sort keys.**
    ``pqc`` filters by the server-decided PQC bucket over the whole session. A value
    outside ``pqc.PQC_BUCKETS`` -- the empty string included -- is REFUSED (422)
    before the database is touched, while ``security`` and ``band`` answer 200 /
    total 0 for an unknown value. The difference is whose vocabulary it is: the PQC
    buckets are this server's own closed tuple, so a non-member can only be a
    malformed request, whereas ``security_class`` and ``band`` hold the ENGINE's
    stored values and an unmatched one is an honest empty answer (07.2-RESEARCH Open
    Question 2, settled here). ``sort`` is checked for membership in
    ``queries.SORTABLE_COLUMNS`` OR ``queries.DERIVED_SORT_KEYS`` (pqc, pqc_bits,
    pqc_nist: three aliases of one ordinal), and the refusal's ``accepted`` is their
    sorted union, read from the two constants.

    **AMENDED BY PHASE 07.3 (D-181): ``state``.** ``queries.DERIVED_SORT_KEYS`` now
    also holds ``state``, derived at read time by ``backend/geo.py`` and NOT a PQC
    alias: it sorts by ``geo.rank`` over the whole session, unknown last in both
    directions. The refusal's ``accepted`` therefore names 13 keys (band, best_power,
    bssid, channel, essid, first_seen, last_seen, pqc, pqc_bits, pqc_nist,
    security_class, state, vendor). No code changed here: the membership test already
    reads the constant. There is no ``state`` filter parameter this phase.
    """
    if pqc is not None and pqc not in pqc_module.PQC_BUCKETS:
        return _refused_parameter("pqc", list(pqc_module.PQC_BUCKETS))
    if sort not in queries.SORTABLE_COLUMNS and sort not in queries.DERIVED_SORT_KEYS:
        return _refused_parameter(
            "sort", sorted(set(queries.SORTABLE_COLUMNS) | set(queries.DERIVED_SORT_KEYS))
        )
    if dir not in queries.SORT_DIRECTIONS:
        return _refused_parameter("dir", list(queries.SORT_DIRECTIONS))
    if not 1 <= limit <= queries.MAX_PAGE_SIZE:
        return _refused_parameter("limit", f"1..{queries.MAX_PAGE_SIZE}")
    if offset < 0:
        return _refused_parameter("offset", "0 or greater")

    db_path = request.app.state.db_path
    if queries.session_card(db_path, id) is None:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": f"no session with id {id} in this database",
                "operand": "session_id",
                "tier": cli.EXIT_USAGE,
            },
        )

    page = queries.networks_page(
        db_path,
        id,
        q=q,
        security=security,
        band=band,
        hide_self=hide_self,
        pqc=pqc,
        sort=sort,
        direction=dir,
        limit=limit,
        offset=offset,
    )
    return schemas.NetworkPage(
        rows=[_network_row_model(row) for row in page["rows"]],
        total=page["total"],
        limit=page["limit"],
        offset=page["offset"],
        pqc_safe_allowlist_size=page["pqc_safe_allowlist_size"],
    )


def _compare_request(request, scope, baseline, radius_m, randomized, hide_self):
    """Validate a compare request and classify it: ``(result, None)`` or ``(None, refusal)``.

    Shared by ``/compare/networks`` and the map route so both refuse identically (D-440,
    D-441). Order: repeated parameters, vocabulary, radius, scope shape (all before the
    database), then the database reads, then the classifier. A caller's value is never
    echoed in a body; a drive label reaches text only through ``escape_capture`` (D-372).
    """
    refusal = _repeated_parameter(
        request, ("scope", "baseline", "radius_m", "randomized", "hide_self")
    )
    if refusal is not None:
        return None, refusal
    if randomized not in compare.RANDOMIZED_MODES:
        return None, _refused_parameter("randomized", list(compare.RANDOMIZED_MODES))
    if radius_m is None:
        radius = limits.COMPARE_RADIUS_DEFAULT_M
    else:
        accepted = f"{limits.COMPARE_RADIUS_MIN_M}..{limits.COMPARE_RADIUS_MAX_M}"
        if _INTEGER_TEXT.fullmatch(radius_m) is None:
            return None, _refused_parameter("radius_m", accepted)
        radius = int(radius_m)
        if not limits.COMPARE_RADIUS_MIN_M <= radius <= limits.COMPARE_RADIUS_MAX_M:
            return None, _refused_parameter("radius_m", accepted)
    if scope is None:
        return None, _refused_parameter("scope", "a scope as JSON text")
    parsed = reports.parse_scope(scope, "scope")
    if parsed["kind"] != "sessions":
        return None, _refused_parameter("scope.kind", ["sessions"])
    keys = parsed["sessions"]
    if not limits.MIN_COMPARE_SESSIONS <= len(keys) <= limits.MAX_COMPARE_SESSIONS:
        return None, _refused_parameter(
            "scope.sessions",
            f"{limits.MIN_COMPARE_SESSIONS}..{limits.MAX_COMPARE_SESSIONS}",
        )

    db_path = request.app.state.db_path
    sessions = queries.compare_sessions(db_path, keys)
    live = {s["session_key"] for s in sessions}
    missing = [k for k in keys if k not in live]
    if missing:
        tomb = _deletion_refusal(db_path, missing)
        if tomb is not None:
            return None, JSONResponse(
                status_code=HTTP_422_UNPROCESSABLE_CONTENT,
                content=_error_body(
                    f'Drive "{escape_capture(tomb["label"])}" was deleted on '
                    f'{tomb["deleted_utc"][:10]} (UTC).',
                    cli.EXIT_USAGE,
                    operand="scope.sessions",
                    deleted=_deleted_ref(tomb),
                ),
            )
        return None, JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content=_error_body(
                "no session with that key in this database",
                cli.EXIT_USAGE,
                operand=f"scope.sessions[{keys.index(missing[0])}]",
            ),
        )
    try:
        result = compare_run.classify_keys(
            db_path,
            sessions,
            radius_m=radius,
            baseline_key=baseline,
            hide_self=hide_self,
        )
    except compare.CompareRefusal as exc:
        return None, JSONResponse(
            status_code=HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_body(
                exc.message, cli.EXIT_USAGE, operand=exc.operand, accepted=exc.accepted
            ),
        )
    return result, None


def get_compare_networks(
    request: Request,
    scope: str | None = None,
    baseline: str | None = None,
    radius_m: str | None = None,
    randomized: str = "exclude",
    hide_self: bool = False,
    status: str | None = None,
    sort: str = "bssid",
    dir: str = "asc",
    limit: str | None = None,
    offset: str | None = None,
    bssid: str | None = None,
):
    """One page of the cross-session comparison, keyed by session_key (CMP-03, CMP-04).

    Refusal order is the contract (D-440, WR-03): a repeated parameter over all eleven names
    first, then vocabularies and paging, then the shared request checks, then the
    database. The headline is always over the full union, never over the page (D-431).
    """
    refusal = _repeated_parameter(
        request,
        (
            "scope",
            "baseline",
            "radius_m",
            "randomized",
            "hide_self",
            "status",
            "sort",
            "dir",
            "limit",
            "offset",
            "bssid",
        ),
    )
    if refusal is not None:
        return refusal
    if randomized not in compare.RANDOMIZED_MODES:
        return _refused_parameter("randomized", list(compare.RANDOMIZED_MODES))
    if status is not None and status not in compare.STATUSES:
        return _refused_parameter("status", list(compare.STATUSES))
    if sort not in compare.COMPARE_SORT_KEYS:
        return _refused_parameter("sort", list(compare.COMPARE_SORT_KEYS))
    if dir not in queries.SORT_DIRECTIONS:
        return _refused_parameter("dir", list(queries.SORT_DIRECTIONS))
    if bssid is not None:
        # D-478: the same six-octet rule as GET /networks/{bssid}; never echoed.
        if not BSSID_SHAPE.match(bssid):
            return _refused_parameter("bssid", BSSID_ACCEPTED)
        bssid = bssid.upper()
    limit_n, offset_n, refusal = _page_parameters(limit, offset)
    if refusal is not None:
        return refusal
    result, refusal = _compare_request(
        request, scope, baseline, radius_m, randomized, hide_self
    )
    if refusal is not None:
        return refusal
    rows = compare.filter_and_sort(
        result["rows"],
        randomized=randomized,
        status=status,
        sort=sort,
        direction=dir,
        bssid=bssid,
    )
    return schemas.ComparePage(
        rows=rows[offset_n : offset_n + limit_n],
        total=len(rows),
        limit=limit_n,
        offset=offset_n,
        headline=result["headline"],
        comparability=result["comparability"],
        coverage_radius_m=result["coverage_radius_m"],
        radius_is_default=result["radius_is_default"],
        sessions=result["sessions"],
    )


def get_compare_export(
    request: Request,
    scope: str | None = None,
    baseline: str | None = None,
    radius_m: str | None = None,
    randomized: str = "exclude",
    hide_self: bool = False,
    status: str | None = None,
    sort: str = "bssid",
    dir: str = "asc",
    bssid: str | None = None,
    hide: str | None = None,
):
    """The whole filtered and sorted comparison as a CSV download (CMP-08, D-493..D-496).

    Never paged: the file holds every row of the current view. There is no row cap
    because the union is bounded by MAX_COMPARE_SESSIONS. The refusal order is the
    networks order with ``hide`` replacing limit and offset: repeated parameters,
    vocabularies, bssid shape, hide, then the shared request checks. A refusal is the
    JSON 422 and never a CSV, and no refused value is echoed. ``hide=`` (empty) means
    nothing hidden.
    """
    refusal = _repeated_parameter(
        request,
        (
            "scope",
            "baseline",
            "radius_m",
            "randomized",
            "hide_self",
            "status",
            "sort",
            "dir",
            "bssid",
            "hide",
        ),
    )
    if refusal is not None:
        return refusal
    if randomized not in compare.RANDOMIZED_MODES:
        return _refused_parameter("randomized", list(compare.RANDOMIZED_MODES))
    if status is not None and status not in compare.STATUSES:
        return _refused_parameter("status", list(compare.STATUSES))
    if sort not in compare.COMPARE_SORT_KEYS:
        return _refused_parameter("sort", list(compare.COMPARE_SORT_KEYS))
    if dir not in queries.SORT_DIRECTIONS:
        return _refused_parameter("dir", list(queries.SORT_DIRECTIONS))
    if bssid is not None:
        if not BSSID_SHAPE.match(bssid):
            return _refused_parameter("bssid", BSSID_ACCEPTED)
        bssid = bssid.upper()
    hidden = []
    if hide:
        hidden = hide.split(",")
        if len(set(hidden)) != len(hidden) or any(
            c not in compare_export.COMPARE_EXPORT_HIDEABLE for c in hidden
        ):
            return _refused_parameter("hide", list(compare_export.COMPARE_EXPORT_HIDEABLE))
    result, refusal = _compare_request(
        request, scope, baseline, radius_m, randomized, hide_self
    )
    if refusal is not None:
        return refusal
    rows = compare.filter_and_sort(
        result["rows"],
        randomized=randomized,
        status=status,
        sort=sort,
        direction=dir,
        bssid=bssid,
    )
    body = compare_export.csv_bytes(result, rows, hidden)
    filename = compare_export.filename(
        len(result["sessions"]), result["coverage_radius_m"], query_export._utc_now()
    )
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


#: The public shape of a ``/compare/map`` session, the same as ``schemas.CompareSession``.
_COMPARE_SESSION_FIELDS = tuple(schemas.CompareSession.model_fields)


def get_compare_map(
    request: Request,
    scope: str | None = None,
    baseline: str | None = None,
    radius_m: str | None = None,
    randomized: str = "exclude",
    hide_self: bool = False,
):
    """The comparison as ONE GeoJSON FeatureCollection, never paged (CMP-04, D-438, D-439).

    Leaflet needs every marker, so there is no limit or offset. Each classified BSSID is
    one ``ap`` feature placed at its D-438 observation: the coordinates, tier and radius
    are copied unchanged from that session's own ``queries.map_features`` output, so a
    track-tier point is one drive's estimate and no position is ever averaged across
    drives. ``gone`` and ``not_re_surveyed`` features sit at the baseline estimate.

    Every feature is guarded against ITS OWN session's ``gps_fix`` bounds, never a union
    box (D-439): a union box would let a point transposed into another drive's area pass.
    One ambiguous AP never fails the view (D-449). It is drawn from another drive by the
    observation's fall-through when one can place it, and then it is NOT omitted anywhere;
    only when no drive can place it is it counted in that drive's ``omitted.ambiguous``
    (D-453). ``ambiguous_placed_elsewhere`` carries the first kind per drive, so each
    drive's partition still sums to its ``ap_session`` count.
    """
    result, refusal = _compare_request(
        request, scope, baseline, radius_m, randomized, hide_self
    )
    if refusal is not None:
        return refusal
    db_path = request.app.state.db_path
    aps_by = {}
    omitted = {}
    segments_by = {}
    bounds_by_session = {}
    native_by_session = {}
    split = result["ambiguous_by_session"]
    for session in result["sessions"]:
        sid, key = session["id"], session["session_key"]
        data = queries.map_features(db_path, sid)
        segments_by[key] = queries.track_segments(db_path, sid)
        bounds_by_session[key] = queries.track_bounds(db_path, sid)
        native_by_session[key] = queries.native_bounds(db_path, sid)
        for ap in data["aps"]:
            aps_by[(sid, ap["bssid"])] = ap
        omitted[key] = {
            "ambiguous": data["ambiguous_aps"] - split[key]["placed_elsewhere"],
            "unpositioned": data["unpositioned_aps"],
            "placeholder": data["placeholder_aps"],
            "unlocated_sightings": data["unlocated_sightings"],
        }

    rows = compare.filter_and_sort(
        result["rows"], randomized=randomized, status=None, sort="bssid", direction="asc"
    )
    features = []
    for row in rows:
        obs = row["observation"]
        ap = None if obs is None else aps_by.get((obs["session_id"], row["bssid"]))
        if ap is None:
            # No drive can place it: already counted in the per-drive partition.
            continue
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "kind": "ap",
                    "bssid": row["bssid"],
                    "essid": row["essid"],
                    "hidden": row["hidden"],
                    "security_class": row["security_class"],
                    "band": row["band"],
                    "vendor": ap["vendor"],
                    "randomized": row["randomized"],
                    "is_self": row["is_self"],
                    "session_key": obs["session_key"],
                    "est_method": ap["est_method"],
                    "err_m": ap["err_m"],
                    # XCK-03 (plan 26-07): the basis, copied from the same map row.
                    "err_basis": ap["err_basis"],
                    "crosscheck_reason": ap["crosscheck_reason"],
                    "radius_source_m": ap["radius_source_m"],
                    # D-477: the observation drive's own map row, the same dict as the
                    # coordinates; never a max or mean across drives.
                    "best_power": ap["best_power"],
                    # D-441/D-477: copied verbatim from the classified row, never recomputed.
                    "coverage": row["coverage"],
                    "security_from": row["security_from"],
                    "security_to": row["security_to"],
                    # D-511: verbatim from the classified row, like security_from/to.
                    "security_direction": row["security_direction"],
                    "varies": row["varies"],
                    # D-625: verbatim from the classified row, beside varies.
                    "not_comparable": row["not_comparable"],
                    "status": row["status"],
                    "seen_in": row["seen_in"],
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [ap["est_lon"], ap["est_lat"]],
                },
            }
        )
    for session in result["sessions"]:
        key = session["session_key"]
        segments = segments_by[key]
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "kind": "track",
                    "session_key": key,
                    "segments": len(segments),
                },
                "geometry": (
                    {"type": "MultiLineString", "coordinates": segments}
                    if segments
                    else None
                ),
            }
        )

    for index, feature in enumerate(features):
        skey = feature["properties"]["session_key"]
        bounds = _reference_box(feature, bounds_by_session[skey], native_by_session[skey])
        for lon, lat in _feature_positions(feature):
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise CoordinateOrderError(index, "the RFC 7946 coordinate domain")
            if bounds is None:
                continue
            if not (
                bounds["min_lon"] <= lon <= bounds["max_lon"]
                and bounds["min_lat"] <= lat <= bounds["max_lat"]
            ):
                raise CoordinateOrderError(
                    index, "this feature's own session's gps_fix bounds"
                )

    return {
        "type": "FeatureCollection",
        "features": features,
        "omitted": omitted,
        "ambiguous_placed_elsewhere": {
            key: counts["placed_elsewhere"] for key, counts in split.items()
        },
        "headline": result["headline"],
        "comparability": result["comparability"],
        "coverage_radius_m": result["coverage_radius_m"],
        "radius_is_default": result["radius_is_default"],
        # Drives are identified by session_key only (D-403): the internal id stays here.
        "sessions": [
            {name: s[name] for name in _COMPARE_SESSION_FIELDS}
            for s in result["sessions"]
        ],
    }


def get_network(request: Request, bssid: str, reveal_probes: bool = False):
    """One access point's API-07 detail: the global row plus its per-session array.

    **This is the ONLY route in the application that reads ACROSS sessions, and that
    is deliberate rather than a missing filter.** Every other read here is scoped by
    a session id, because D-56's whole point is that a session figure and a
    database-wide figure must never be confused. This one is BSSID-global because it
    is how the operator asks "where ELSE did I see this?" -- a question a
    session-scoped route cannot answer at all. A reviewer looking for session scoping
    here is looking at the reason, not at a bug. The answer is still not flattened:
    the global ``ap`` facts come back under their own keys and every per-session
    figure sits inside an element of ``observations``, each carrying its own tier,
    its own error radius, its own security class, band and power (D-68).

    **404 describes the REQUEST; a null position describes the DATA (D-71).** The
    404 is owed ONLY to an absent ``ap`` row. A BSSID that EXISTS but has no position
    estimate returns 200 with ``est_lat``, ``est_lon``, ``est_method`` and ``err_m``
    all null and all PRESENT -- 404-ing an unpositioned access point would hide 255
    real networks (measured) behind a "not found". That is D-54 applied to reads:
    HTTP status describes the REQUEST, not the data.

    **A malformed path value is a 422, not a 404, and the two must not merge.** A
    value that is not six colon-separated hex octets could never match a stored row,
    so letting it fall through would answer a BROKEN REQUEST with a statement about
    missing DATA -- and the caller would go looking for the network instead of
    fixing the request. The shape is checked BEFORE the database is touched, and the
    refusal names the ``bssid`` operand and the accepted shape without echoing the
    caller's value back: a BSSID is a capture identifier, and no ESSID, MAC or
    coordinate appears in an error body this API produces (D-58).

    Case is NOT normalised here. ``queries.network_detail`` upper-cases and binds the
    value itself, so a future non-HTTP caller inherits the behaviour rather than
    having to remember it; doing it in both places would be two sites that must agree.

    **AMENDED BY PHASE 07 (D-125) -- ONE OPT-IN NOW EXISTS ON THIS ROUTE.** The
    original wording is preserved verbatim, because a guarantee that is quietly
    deleted rather than amended leaves no evidence it was ever narrowed.

    *Original wording, no longer true of this route:*

        **No query parameter on this route can turn probe redaction off, and its absence
        is the mitigation (D-70).** Redaction is INHERITED: ``network_detail`` calls the
        probe accessor with its redaction parameter left at its default, so every
        ``essids`` served here is null and every tally says so. Accepting a parameter
        that asked for the form carrying the probed NAMES would open a leak path ahead
        of the phase that designs, reviews and tests it -- Phase 07 is named "Network
        Table Detail and Redaction" and explicitly owns that affordance -- and spec
        section 11 requires probes redacted by default. Nothing about redaction is
        passed from this function, and the token that would turn it off is not written
        anywhere in this module at all: a census over this file's text asserts that,
        so the guarantee is measured rather than described.

    *What is true now.* ``reveal_probes`` -- a typed bool defaulting to false -- is
    the one sanctioned probe-reveal path in this API, and it lives on this handler
    alone. Absent, or any false spelling (``false``, ``0``, ``off``), means redacted exactly as before --
    byte-identical to a plain request. Only a true spelling (``true``, ``1``, ``on``,
    ``yes``; FastAPI's bool parsing) asks for the probed names, and the browser
    sends it only as an explicit request. The negation to the data layer's
    ``redact_probes`` happens ONCE, here; the data-layer default
    (``network_detail`` and ``probes`` both ``redact_probes=True``) is unchanged, so
    any other caller still inherits redaction. The parameter is typed, so a
    non-boolean value is a 422 through ``validation_error_handler`` that names the
    operand and never echoes the value. The census over this file's code no longer
    asserts absence: it pins exactly one stem-bearing parameter, on this one
    handler, with exact per-stem code counts, so a second reveal path anywhere in
    the module turns it red.

    ``queries.AmbiguousEstimateError`` is deliberately NOT caught. It subclasses
    ``cli.CliError``, which ``create_app`` already registers against
    ``structural_failure_handler`` BY TYPE, so it reaches the existing 500 with no
    new handler and no second error-body shape. A degenerate error-radius candidate
    set is the server's broken data, not the caller's mistake (D-78 / D-54).
    """
    if not BSSID_SHAPE.match(bssid):
        return _refused_parameter("bssid", BSSID_ACCEPTED)

    detail = queries.network_detail(
        request.app.state.db_path, bssid, redact_probes=not reveal_probes
    )
    if detail is None:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": "no network with the requested bssid is in this database",
                "operand": "bssid",
                "tier": cli.EXIT_USAGE,
            },
        )
    if detail.get("placeholder"):
        return schemas.PlaceholderDetail(**detail)
    return schemas.NetworkDetail(**detail)


# D-591: Kismet writes 6-decimal coordinates and gpsjson 7, so a native peak can sit a
# hair outside the gps_fix box. A lat/lon swap moves a point by tens of degrees, so this
# margin costs the guard nothing; it applies to native_peak features only.
NATIVE_BOUNDS_MARGIN_DEG = 1e-6


def _native_box(track_box, native_box):
    """The union of the track box and the native-sighting box, widened by the margin."""
    boxes = [b for b in (track_box, native_box) if b is not None]
    if not boxes:
        return None
    return {
        "min_lon": min(b["min_lon"] for b in boxes) - NATIVE_BOUNDS_MARGIN_DEG,
        "max_lon": max(b["max_lon"] for b in boxes) + NATIVE_BOUNDS_MARGIN_DEG,
        "min_lat": min(b["min_lat"] for b in boxes) - NATIVE_BOUNDS_MARGIN_DEG,
        "max_lat": max(b["max_lat"] for b in boxes) + NATIVE_BOUNDS_MARGIN_DEG,
    }


def _reference_box(feature, track_box, native_box):
    """The box a feature's positions are checked against (D-591).

    A native_peak feature uses the widened union box; every other feature keeps the
    exact track box.
    """
    if feature["properties"].get("est_method") == "native_peak":
        return _native_box(track_box, native_box)
    return track_box


class CoordinateOrderError(cli.CliError):
    """An emitted coordinate pair was not a plausible ``[longitude, latitude]``.

    **Subclassing ``cli.CliError`` is the delivery mechanism, exactly as
    ``queries.AmbiguousEstimateError`` uses it.** ``create_app`` registers
    ``structural_failure_handler`` against ``cli.CliError`` BY TYPE, so this
    reaches the existing 500 with no new handler and no second error-body shape.
    A 500 is the right blame: the SERVER assembled a payload it cannot vouch for,
    and there is nothing wrong with the caller's request (D-54).

    **The message names the CONDITION and the FEATURE INDEX, and never the
    coordinate.** ``_error_body`` interpolates ``str(exc)`` verbatim into the
    response body, and a coordinate is a capture identifier -- the posture
    ``cli.format_report`` and ``AmbiguousEstimateError`` already hold. The index is
    enough to find the feature in a payload the server still has.
    """

    def __init__(self, index, condition, outlier=False):
        self.index = index
        self.condition = condition
        if outlier:
            # Plan 26-07 (T-26-23): an entry of ``position_outliers``, named by its index.
            super().__init__(
                f"outlier {index} of the position_outliers list carries a coordinate"
                f" pair that fails {condition}, so the response cannot be vouched for"
                " as RFC 7946 [longitude, latitude]"
            )
            return
        super().__init__(
            f"feature {index} of the map payload carries a coordinate pair that"
            f" fails {condition}, so the response cannot be vouched for as"
            " RFC 7946 [longitude, latitude]"
        )


def _feature_positions(feature):
    """Every ``[lon, lat]`` pair a GeoJSON Feature's geometry carries, flattened.

    An unlocated Feature (``"geometry": null``, RFC 7946 section 3.2) carries
    none, which is a real empty answer and not a special case.
    """
    geometry = feature["geometry"]
    if geometry is None:
        return []
    if geometry["type"] == "Point":
        return [geometry["coordinates"]]
    return [position for line in geometry["coordinates"] for position in line]


def get_session_map(request: Request, id: int):
    """API-08's map: ONE GeoJSON FeatureCollection -- the track and every AP point.

    **This is the endpoint the project's core value is about.** "If the map lies
    about where something was, nothing else matters." Three properties below are
    refusals to draw something that was never measured, and they are enforced here
    rather than described.

    **Where an AP coordinate comes from, and where it does not (D-75, criterion
    4).** Only ``ap_session.est_lat`` / ``est_lon``, the estimates the engine
    derived from the TRUSTED GPS track. ``sighting.airodump_gps_lag_s`` is marked
    diagnostic only by spec section 5 and is never a position input -- no statement
    under ``backend/`` selects it. **No coordinate is rounded anywhere on this
    path**, in SQL or in Python: the error-radius derivation recovers an
    interpolated AP's radius by exact coordinate equality, which holds only while
    ``est_lat`` / ``est_lon`` are bit-for-bit copies, so a rounding here would
    silently strip the radius off every interpolated network.

    **The track splits at every GPS gap (D-73).** It is a ``MultiLineString`` of 8
    segments on ref-drive's 7 gaps, not one line over all of its fixes, because a solid
    line across a gap asserts a driven path where no fix exists. Segments of fewer
    than two positions are dropped (RFC 7946 section 3.1.4). A session with no
    usable segments gets ``"geometry": null`` -- an unlocated Feature, which says
    what is meant -- rather than an empty coordinates array, which a processor MAY
    read as a null object anyway (D-55's convention applied to a geometry).

    **Coordinate order is [longitude, latitude], and it is CHECKED, not assumed
    (D-81).** Reversing it is silent: no error, no exception, every AP simply lands
    in the wrong place. Leaflet's ``L.latLng`` is ``[lat, lng]`` while
    ``L.geoJSON`` is ``[lng, lat]``, so the two conventions sit one function call
    apart. The check ``raise``s -- it is never a bare ``assert``, because ``assert``
    is stripped under ``python -O``, which is exactly the deployment where nobody
    is watching.

    *The check has TWO arms, and the second is the one that works.* The first is
    RFC 7946's domain, ``-180 <= lon <= 180`` and ``-90 <= lat <= 90``. **Measured
    on this drive, that arm catches none of its transposed AP points.** The reason is
    a PROPERTY of the drive rather than anything about where it was: every latitude
    and every longitude it recorded lies inside the ``-90..90`` band the two domains
    share, and while that holds a transposed pair is still a perfectly valid
    position, so the domain arm has nothing to object to. It would object only to a
    drive that ranged beyond +/-90 of longitude. The second arm is the
    session's own ``gps_fix`` bounding box, read off named columns by
    ``queries.track_bounds`` -- a mechanism independent of this positional
    assembly. **It catches all of them.** Every estimate is inside that box by
    construction: it is either a sighting's own track-fix coordinate or an
    interpolated point between two fixes. A session with no fixes has no box and
    only the first arm applies, which is honest -- there is nothing to check
    against.

    **WARNING FOR THE FRONTEND: Leaflet DROPS GeoJSON foreign members (D-80).** This
    response carries ``unlocated_sightings``, ``unpositioned_aps`` and
    ``ambiguous_aps`` as top-level members of the FeatureCollection, and a frontend
    doing ``L.geoJSON(await res.json())`` will SILENTLY LOSE ALL THREE -- the badge
    renders blank and nothing says why. **The frontend must read all three counts off
    the parsed JSON BEFORE handing the object to Leaflet.** The API shape stays exactly
    as it is: it is correct per RFC 7946, whose section 6.1 permits foreign members
    and whose section 3.3 gives a FeatureCollection no ``properties`` member to put
    them in instead. This paragraph is the record; there is nowhere legal to move
    the counts to. Plan 26-07 (XCK-04) adds five more foreign members that Leaflet drops
    the same way and the frontend must read first: ``position_check_state``
    (``{state, reason}``), ``position_outlier_count`` (int, null when not a value),
    ``position_outliers`` (``[{from, to, residual_m}]``, always a list; an AP more than
    ``crosscheck.OUTLIER_M`` from the track), ``floor_m`` and ``outlier_m``.

    **Both unlocated figures are reported, separately labelled (D-56, D-62,
    D-72).** ``unlocated_sightings`` counts SIGHTINGS the engine could not
    place; ``unpositioned_aps`` counts NETWORKS missing from the map. They
    are different scopes and neither is derivable from the other. ``ambiguous_aps``
    (0 on ref-drive) counts NETWORKS whose interpolated position has no unique error
    radius; they are not placed and are counted here instead (D-219), so
    ``len(AP features) + ambiguous_aps + unpositioned_aps + placeholder_aps`` is the
    session's ``ap_session`` count (``placeholder_aps`` added by Phase 13, D-339).

    **Every feature is self-describing via its ``kind`` property (D-72)**, so a
    consumer never infers a feature's type from its geometry.

    **404 describes the REQUEST; an empty map describes the DATA (D-54 / D-71).**
    A session that exists but has no track and no positioned AP is a 200 carrying
    an empty AP list and a null-geometry track.

    The response is a raw dict, deliberately NOT a Pydantic model -- the phase's
    responsibility map puts GeoJSON assembly in the route. It is compressed by the
    ``GZipMiddleware`` ``create_app`` registers; the lens attributes below
    (security class, band, vendor, best power, position tier, error radius) are
    what Phases 09 and 10 consume, and this phase chooses no palette and no
    clustering.
    """
    db_path = request.app.state.db_path
    if queries.session_card(db_path, id) is None:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": f"no session with id {id} in this database",
                "operand": "session_id",
                "tier": cli.EXIT_USAGE,
            },
        )

    data = queries.map_features(db_path, id)
    segments = queries.track_segments(db_path, id)

    features = [
        {
            "type": "Feature",
            "properties": {
                "kind": "ap",
                "bssid": ap["bssid"],
                "essid": ap["essid"],
                "hidden": ap["hidden"],
                "is_self": ap["is_self"],
                "security_class": ap["security_class"],
                "band": ap["band"],
                "best_power": ap["best_power"],
                "vendor": ap["vendor"],
                "locally_admin": ap["locally_admin"],
                "est_method": ap["est_method"],
                "err_m": ap["err_m"],
                # XCK-03 (plan 26-07): the radius basis rides beside the radius.
                "err_basis": ap["err_basis"],
                "crosscheck_reason": ap["crosscheck_reason"],
                "radius_source_m": ap["radius_source_m"],
                "pmf": ap["pmf"],
                "mobile": ap["mobile"],
                "span_m": ap["span_m"],
            },
            "geometry": {
                "type": "Point",
                "coordinates": [ap["est_lon"], ap["est_lat"]],
            },
        }
        for ap in data["aps"]
    ]
    features.append(
        {
            "type": "Feature",
            "properties": {"kind": "track", "segments": len(segments)},
            "geometry": (
                {"type": "MultiLineString", "coordinates": segments}
                if segments
                else None
            ),
        }
    )

    track_box = queries.track_bounds(db_path, id)
    native_box = queries.native_bounds(db_path, id)
    for index, feature in enumerate(features):
        bounds = _reference_box(feature, track_box, native_box)
        for lon, lat in _feature_positions(feature):
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise CoordinateOrderError(index, "the RFC 7946 coordinate domain")
            if bounds is None:
                continue
            if not (
                bounds["min_lon"] <= lon <= bounds["max_lon"]
                and bounds["min_lat"] <= lat <= bounds["max_lat"]
            ):
                raise CoordinateOrderError(index, "this session's gps_fix bounds")

    # XCK-04 / T-26-23: each outlier connector end is checked like a feature (D-81, D-591):
    # `from` is a native position (widened union box), `to` is a track point (exact box).
    outliers = data["position_outliers"]
    native_union = _native_box(track_box, native_box)
    for index, outlier in enumerate(outliers):
        for end, box, name in (
            ("from", native_union, "this session's gps_fix bounds"),
            ("to", track_box, "this session's gps_fix bounds"),
        ):
            lon, lat = outlier[end]
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise CoordinateOrderError(
                    index, "the RFC 7946 coordinate domain", outlier=True
                )
            if box is not None and not (
                box["min_lon"] <= lon <= box["max_lon"]
                and box["min_lat"] <= lat <= box["max_lat"]
            ):
                raise CoordinateOrderError(index, name, outlier=True)

    return {
        "type": "FeatureCollection",
        "features": features,
        "unlocated_sightings": data["unlocated_sightings"],
        "unpositioned_aps": data["unpositioned_aps"],
        "ambiguous_aps": data["ambiguous_aps"],
        "placeholder_aps": data["placeholder_aps"],
        "collector_kind": queries.session_families(db_path).get(id),
        # XCK-04 (plan 26-07): the cross-check's route-map members. Foreign members, so the
        # frontend reads them off the parsed JSON before Leaflet sees it (D-80).
        "position_check_state": data["position_check_state"],
        "position_outlier_count": data["position_outlier_count"],
        "position_outliers": outliers,
        "floor_m": crosscheck.FLOOR_M,
        "outlier_m": crosscheck.OUTLIER_M,
    }


def get_session_link(request: Request, id: int, k: str | None = None):
    """SESS-10 / D-403: resolve a session link (id plus session_key ``k``) to one state.

    Ids are reused after the newest session is deleted, so the key proves which drive a
    link means. An out-of-range id is a ``missing`` payload, not a 404: the gate renders
    the view's own not-found. Never writes.
    """
    refused = _repeated_parameter(request, ("k",))
    if refused is not None:
        return refused
    if k is not None and (
        not query._text_ok(k) or len(k.encode("utf-8")) > limits.MAX_SCOPE_BYTES
    ):
        return _refused_parameter("k", f"valid text of at most {limits.MAX_SCOPE_BYTES} bytes")
    db_path = request.app.state.db_path
    if not 1 <= id <= _SQLITE_INT_MAX:
        resolved = {"state": "missing", "session": None, "tombstone": None}
    else:
        resolved = queries.session_link(db_path, id, k)
    return schemas.SessionLink(**resolved, db=os.path.realpath(db_path))


def get_session_pqc(request: Request, id: int):
    """PQC-04 / PQC-05: one session's post-quantum posture page payload (Phase 07.4).

    **Per session, one endpoint (D-183, D-192).** The page is one session's posture,
    and every figure on it comes from ONE response: ``queries.pqc_posture`` decides each
    AP at READ time through the network table's own classifiers (``_pqc_classifier`` and
    ``_geo_classifier``) and nothing is stored. A second rule here, or the browser
    re-deriving a figure, would let the posture page and the table disagree about the
    same AP.

    **Every figure is served (D-193).** Counts AND percentages come from the server, with
    the rounding rule stated in the payload, so the frontend only renders.

    **Not parsed is never zero (D-194).** A session whose captures were never read has
    its PMF and captured-frame blocks ``not_parsed`` with every figure ``null``.

    **One ambiguous radius costs one row, not the page (D-200)**, and a partially read
    capture sets ``truncated`` (D-202). Both are the aggregator's work, and so are the
    session's ``name`` and ``local_start``: the whole payload comes from ONE read on one
    connection (WR-05), so there is no second lookup whose row could vanish in between.

    The 404 and 422 shapes are IDENTICAL to ``get_session``': ``pqc_posture`` returning
    ``None`` (no file, no session table, no row) is the existence guard, so an unknown id
    answers exactly the same body, and a non-integer id is refused by
    ``validation_error_handler`` before this body runs. There is no
    ``try`` here -- a structural failure maps through ``structural_failure_handler``.
    """
    db_path = request.app.state.db_path
    payload = queries.pqc_posture(db_path, id)
    if payload is None:
        return JSONResponse(
            status_code=HTTP_404_NOT_FOUND,
            content={
                "error": f"no session with id {id} in this database",
                "operand": "session_id",
                "tier": cli.EXIT_USAGE,
            },
        )
    return schemas.PqcPosture(**payload)


def _backfill_capture_setup(db_path):
    """Backfill ``session_setup`` when the database already has a session table (D-537).

    A fresh or empty database gets no write. ``SetupSchemaError`` is deliberately not
    caught: an unknown setup_schema version fails startup loudly, like a bad engine
    schema does in ``cli.check_schema_version``.

    WR-03: a plain read decides first whether anything needs writing, so an already
    backfilled database takes no write lock at startup. When a write IS needed and
    another writer (a ``prowl ingest`` in another terminal) holds the lock past the
    busy timeout, the backfill is skipped with a warning rather than failing startup:
    ``compare.py`` falls back to ``session.band`` / ``dwell_ms`` for any session that
    lacks a row, and the next startup fills it. Any other ``OperationalError`` raises.
    """
    con = sqlite3.connect(db_path, isolation_level=None)
    try:
        if capture_setup._has_session_table(con) and capture_setup.backfill_pending(
            con
        ):
            capture_setup.ensure_schema(con)
    except sqlite3.OperationalError as e:
        code = getattr(e, "sqlite_errorcode", None)
        # The same busy/locked test as structural_failure_handler (review WR-11).
        if code is None or code & 0xFF not in (
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED,
        ):
            raise
        _LOG.warning(
            "capture-setup backfill skipped, the database is busy: %s",
            escape_capture(str(e)),
        )
    finally:
        con.close()


def _backfill_crosscheck(db_path):
    """Backfill the native-vs-track cross-check for existing databases (26 D-651).

    Same contract as ``_backfill_capture_setup``: a plain read (``backfill_pending``)
    decides first, so an up-to-date database takes no write lock; a busy or locked
    database skips with a warning and the next startup fills it; an unknown
    ``crosscheck_schema`` version raises ``CrosscheckSchemaError`` and fails startup.
    """
    con = sqlite3.connect(db_path, isolation_level=None)
    try:
        if crosscheck._has_session_table(con) and crosscheck.backfill_pending(con):
            crosscheck.ensure_schema(con)
    except sqlite3.OperationalError as e:
        code = getattr(e, "sqlite_errorcode", None)
        if code is None or code & 0xFF not in (
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED,
        ):
            raise
        _LOG.warning(
            "track cross-check backfill skipped, the database is busy: %s",
            escape_capture(str(e)),
        )
    finally:
        con.close()


@asynccontextmanager
async def lifespan(app):
    """Fix the database path and the capture root, check the schema, and set WAL.

    ``lifespan=`` and not the superseded startup-event decorator.

    Six things happen here and the ORDER is the contract:

    1. **The paths are resolved ONCE and held in application state (D-48).** The
       database path comes from ``backend.config.startup_db_path``, which calls
       ``cli.resolve_db_path(None)`` so there is exactly one ``--db`` > ``$PROWL_DB``
       > ``./prowl.db`` precedence in this project and a change to it cannot reach the
       CLI and miss the API. No endpoint accepts a database path, ever.
    2. **``cli.check_schema_version`` runs BEFORE any ingest can.** It must: the tail
       of ``engine/schema.sql`` re-stamps ``user_version`` on every ``ingest_session``
       call, so after the engine has run once, a database written by an unknown
       revision is indistinguishable from a current one and the only evidence has been
       destroyed (D-21 / WR-02). A missing or zero-byte file is fine and proceeds --
       the engine creates and stamps it.
    3. **``backend.db.set_wal`` last**, because it CREATES the file if it is absent and
       step 2 wants to see the file as it was. Measured during a real 1.86 s ref-drive
       ingest with a 10 ms-interval reader: 21 reads OK and 4 "database is locked"
       under the default rollback journal, against 121 OK and 0 locked under WAL. It
       raises when the mode did not take, which is honest -- a server that came up
       believing it had WAL would present exactly the intermittent unavailability this
       call exists to remove.
    4. **Capture-setup backfill (21-05, D-525/D-537).** The first row-writing startup
       step: ``capture_setup.ensure_schema`` creates ``session_setup`` and fills a row
       for every existing session. It runs after ``set_wal`` (WAL is set and the file
       exists) and is guarded on a ``session`` table, so a fresh database gets nothing.
       An unknown ``setup_schema`` version raises and fails startup; a write lock held
       by another writer only skips the backfill with a warning (WR-03). CLI reports never
       run it, so ``compare.py`` keeps its ``session.band`` / ``dwell_ms`` fallback.
    5. **Cross-check backfill (26-03, D-651).** ``crosscheck.ensure_schema`` creates the
       ``position_check`` side tables and computes a summary for every Kismet session
       that lacks a current one, from the stored ``kismet_device`` and ``gps_fix`` rows
       (no capture is re-read). It runs after the capture-setup backfill and before
       ``geo.load()``; a busy database skips with a warning, and an unknown
       ``crosscheck_schema`` version fails startup.
    6. **``geo.load()`` warms the boundary index (07.3, RESEARCH Pitfall 3).** The
       bundled boundary file is parsed and indexed once here (about 0.4 s, RESEARCH M7)
       so no request -- in particular no timed networks request under the TBL-06
       250 ms budget -- pays it. It reads a committed file and touches no network
       (D-170). Import and ``create_app`` stay free of it.
    """
    app.state.db_path = app.state.db_path_override or config.startup_db_path()
    app.state.capture_root = config.resolve_capture_root(
        app.state.capture_root_override
    )
    cli.check_schema_version(app.state.db_path)
    set_wal(app.state.db_path)
    _backfill_capture_setup(app.state.db_path)
    _backfill_crosscheck(app.state.db_path)
    geo.load()
    yield


#: The one prefix the single-page application lives under (D-18). Every path
#: outside it belongs to the API or to nothing at all.
SPA_PREFIX = "/app"

#: D-03's remedy for a bundle directory that exists and holds no build. The
#: command is named IN the page because "broken" and "not built yet" look
#: identical to an operator who is only shown a blank screen.
SPA_UNBUILT_MESSAGE = (
    "PROWL is running and the API is serving, but the frontend bundle at {path}"
    " has not been built yet. Build it with:  npm --prefix frontend run build"
)

#: The DIFFERENT diagnosis for a bundle directory that is not there at all, and
#: the reason V-11 exists. It deliberately does NOT name the build command: a
#: build cannot create a tree in an install that carries none. ``pip wheel`` was
#: run and the wheel inspected for 05-RESEARCH.md § Pattern 2 -- it holds no
#: ``frontend/`` entry and ``[tool.setuptools] py-modules`` has no mechanism to
#: add one -- so for a non-editable install ``--static-dir`` is the only remedy
#: and telling the operator to run a build would waste their time on a command
#: that cannot succeed.
SPA_NO_DIRECTORY_MESSAGE = (
    "PROWL is running and the API is serving, but there is no frontend bundle"
    " directory at {path}. Nothing can be built into a directory that does not"
    " exist, so this is most likely a non-editable install, which carries no"
    " frontend tree at all. Point the server at an existing built bundle with"
    " --static-dir PATH."
)

#: What the ``{path}`` slot reads when no bundle location was supplied at all.
SPA_NO_PATH_GIVEN = "(no bundle directory was given to prowl serve)"


def _spa_page(message):
    """A minimal 200 ``text/html`` page carrying one diagnostic sentence.

    **200, not 404.** D-03: never a bare 404 and never a blank page. A 404 here
    is indistinguishable from a wrong URL, and a blank page is indistinguishable
    from a crash; the operator must be able to tell "not built" from "broken".

    The message is HTML-escaped because it interpolates a filesystem path, which
    is operator-supplied through ``--static-dir``. Reflecting an argument into a
    document without escaping is the same class of defect wherever it happens,
    and the low likelihood of a ``<`` in a path is not a control.
    """
    return HTMLResponse(
        "<!doctype html>\n"
        '<html lang="en">\n'
        '  <head><meta charset="utf-8" /><title>PROWL</title></head>\n'
        f"  <body><h1>PROWL</h1><p>{html.escape(message)}</p></body>\n"
        "</html>\n",
        status_code=HTTP_200_OK,
    )


def _register_spa(app, index_endpoint, deep_link_endpoint):
    """Attach the three SPA paths, replacing any previously attached set.

    ``/`` and ``/app`` answer a bare visit; ``/app/{full_path:path}`` answers
    every deep link under the prefix, including one typed straight into the
    address bar after a reload.

    **Idempotent, and that is load-bearing.** ``create_app`` mounts whatever it
    was given so that an application built with no arguments still honours D-03
    rather than 404ing; ``cmd_serve`` then calls ``mount_spa`` again with the
    path it resolved. Starlette matches the FIRST registered route, so appending
    a second set would leave the first one answering and the operator's
    ``--static-dir`` silently ignored. The previous set is identified by a marker
    on the endpoint rather than by matching path strings, so the paths stay
    written down exactly once.

    Registered BY CALL and not by decorator, for the reason ``create_app``'s own
    registration block gives: the routes must land in ``app.routes`` as real
    ``Route`` objects for the route-table criteria this suite relies on.
    """
    app.router.routes = [
        route
        for route in app.router.routes
        if not getattr(getattr(route, "endpoint", None), "_prowl_spa", False)
    ]
    index_endpoint._prowl_spa = True
    deep_link_endpoint._prowl_spa = True
    app.get("/", include_in_schema=False)(index_endpoint)
    app.get(SPA_PREFIX, include_in_schema=False)(index_endpoint)
    app.get(f"{SPA_PREFIX}/{{full_path:path}}", include_in_schema=False)(
        deep_link_endpoint
    )


def mount_spa(app, static_dir=None):
    """Serve the built frontend from this process, under ``/app`` (D-01, D-18).

    Returns ``True`` when a real bundle was mounted and ``False`` when a
    diagnostic page was registered instead, so a caller can assert which branch
    ran without parsing HTML. ``cmd_serve`` does not branch on it for control
    flow: both outcomes are a server that starts and an API that serves.

    ``static_dir`` is resolved by the CALLER and passed in -- never resolved from
    ``$CWD`` here -- mirroring D-48's resolve-once-hold-in-state rule for the
    database path. A server that re-derived its document root per request would
    serve a different tree depending on where it was started.

    **Why the SPA sits under a prefix at all (D-18).** ``/sessions/{id}/map`` and
    ``/sessions/{id}/networks`` were byte-identical to two API routes D-02 locks
    (registered above at ``:958`` and ``:960``), so a browser deep-linking to a
    card's map received GeoJSON and the frontend route was unreachable.
    Registration order cannot resolve it, because D-02 requires the API routes
    win. Confining the SPA to ``/app`` keeps every locked path, needs no
    ``Accept``-header sniffing, and leaves a route table verifiable by
    inspection. It also **fixes a second defect for free**: with no root-level
    catch-all, an unknown API path such as ``/typo`` returns an honest JSON 404
    instead of being swallowed into a ``200 text/html`` SPA response -- a server
    claiming to have something it does not.

    **There is no list of API paths to exclude, deliberately.** The prefix IS the
    exclusion mechanism. A hand-kept exclusion list is a second copy of the route
    table and goes stale the moment a phase adds a route.

    **Neither ``StaticFiles`` nor ``app.mount`` is used, and both omissions were
    measured** (05-RESEARCH.md § Pattern 1). ``StaticFiles(html=True)`` is not an
    SPA catch-all: it serves ``index.html`` for DIRECTORY requests and answers
    ``404 {"detail":"Not Found"}`` for ``/nope`` and ``/deep/link/here``, so a
    build relying on it 404s on every reload. And a ``Mount`` at ``/`` consumes
    every path registered after it, which is precisely the D-02 violation the
    prefix exists to avoid.

    **``Cache-Control: no-store`` on ``index.html`` ONLY.** Vite content-hashes
    everything under ``assets/`` (``index-Bouzf-2h.js``, measured), so those
    files are immutable and safe to cache; the index is the one file whose name
    never changes, and a cached stale index referencing hashed assets that the
    next build deleted is an app that loads to a blank screen. Do not "tidy" the
    header onto the other responses -- that discards the hashing that makes them
    cacheable.

    Files are returned with ``FileResponse``, never ``open(path).read()``: the
    response class streams, and carries the range, ``ETag``, ``Last-Modified``
    and content-type handling that a hand-rolled read silently drops -- and a
    read into memory is unbounded in the size of whatever the root contains.

    ``is_relative_to`` on the RESOLVED candidate is belt-and-braces -- Starlette
    normalizes ``..`` before routing, measured, so ``/app/../etc/passwd`` never
    reaches the endpoint as a traversal -- but it makes the confinement a local,
    testable property of this function instead of an assumption inherited from
    the framework's routing. It is the same ``is_relative_to`` shape, and for the
    same stated reason, as ``backend/config.py:71`` ``confine_to_capture_root``.
    """
    root = pathlib.Path(static_dir).resolve() if static_dir is not None else None

    if root is None or not root.is_dir():
        shown = SPA_NO_PATH_GIVEN if root is None else str(root)
        message = SPA_NO_DIRECTORY_MESSAGE.format(path=shown)
    elif not (root / "index.html").is_file():
        message = SPA_UNBUILT_MESSAGE.format(path=str(root))
    else:
        message = None

    if message is not None:

        def spa_index_diagnostic():
            return _spa_page(message)

        def spa_deep_link_diagnostic(full_path: str):
            # The diagnostic answers under the prefix too, so a bookmarked
            # `/app/sessions` reports the missing bundle rather than 404ing --
            # the same "never a bare 404" D-03 asks of `/`.
            return _spa_page(message)

        _register_spa(app, spa_index_diagnostic, spa_deep_link_diagnostic)
        return False

    index = root / "index.html"

    def spa_index():
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    def spa_deep_link(full_path: str):
        # A real file wins; anything else is a client-side route and gets the
        # index, which is what makes a reloaded deep link work. Vite emits
        # `public/` files at the dist ROOT (`favicon.ico`, measured), so this
        # cannot be scoped to `/assets`.
        candidate = (root / full_path).resolve()
        if full_path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    _register_spa(app, spa_index, spa_deep_link)
    return True


#: WR-07. The only Host-header names the API answers by default. A web page that
#: DNS-rebinds its own hostname to 127.0.0.1 still sends THAT hostname as ``Host``, so
#: without this list any site the operator visits could read every response,
#: including ``/health``'s absolute database path. Port-agnostic (Starlette strips the
#: port), so the Vite dev proxy (``localhost:5173``) and the launcher's
#: ``http.client`` probe (``127.0.0.1:<port>``) both pass. Never ``*``.
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def create_app(
    db_path=None,
    capture_root=None,
    max_request_bytes=None,
    static_dir=None,
    allowed_hosts=LOOPBACK_HOSTS,
):
    """Build the application. Nothing here touches the environment or the filesystem.

    A FACTORY, so a test can point an application at its own ``tmp_path`` database and
    its own capture root without exporting anything into the process. The overrides are
    STORED, not resolved: resolution happens in the lifespan, so importing this module
    has no side effect and cannot bind whatever ``$PROWL_DB`` happened to be exported
    when the first import ran.

    The state is pre-seeded with the overrides so that an application which is never
    started still has the attributes -- but the schema check and WAL only happen on
    startup, which is why ``tests/conftest.py``'s client fixture enters the client as a
    context manager.

    ``docs_url=None, redoc_url=None``: the framework's two interactive documentation
    routes load their assets from a public CDN, which for a local-first tool is both an
    offline break and unexpected egress (T-03-17). ``openapi_url`` stays -- that schema
    is plain JSON generated in-process and serves with no network at all.

    ``RequestSizeLimitMiddleware`` is wired ABOVE the routes, at the ASGI tier, because
    that is the only place a running total exists while the bytes are still arriving
    (D-51).

    ``allowed_hosts`` (WR-07) is the Host-header allow-list, loopback names by default.
    Only ``prowl serve --host <non-loopback>`` widens it, because the operator has
    then published the API to that interface on purpose.
    """
    app = FastAPI(
        title="PROWL",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.db_path_override = db_path
    app.state.capture_root_override = capture_root
    app.state.db_path = db_path
    app.state.capture_root = capture_root

    app.add_middleware(limits.RequestSizeLimitMiddleware, max_bytes=max_request_bytes)

    # D-74. LAST-ADDED is OUTERMOST -- Starlette's `add_middleware` inserts at index
    # 0 -- and compression must sit outermost because it has to see the FINISHED
    # response body. Measured (starlette 1.7.0, source read): `GZipMiddleware` wraps
    # `send` ONLY and passes `receive` through untouched, so no request body,
    # including a multi-file multipart upload, is affected; `POST /ingest` on both
    # the folder and the upload route is unchanged with this registered. The map is
    # about 1297 KiB raw and about 132 KiB gzipped, and at over the 128 KiB
    # `thread_minimum_size` it is compressed OFF the event loop. No new dependency:
    # starlette already ships this as a FastAPI transitive.
    app.add_middleware(GZipMiddleware, minimum_size=500)

    # WR-07. Added LAST so it is OUTERMOST: a request with a foreign Host header is
    # refused (400) before any route, body read or compression runs.
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=list(allowed_hosts), www_redirect=False
    )

    app.add_exception_handler(GuardError, guard_error_handler)
    app.add_exception_handler(OriginRefused, origin_refused_handler)
    app.add_exception_handler(IngestInFlightError, ingest_in_flight_handler)
    app.add_exception_handler(SessionExistsError, session_exists_handler)
    app.add_exception_handler(DuplicateCaptureError, duplicate_capture_handler)
    app.add_exception_handler(
        limits.InsufficientStorageError, insufficient_storage_handler
    )
    app.add_exception_handler(cli.CliError, structural_failure_handler)
    app.add_exception_handler(sqlite3.Error, structural_failure_handler)
    # WR-04. Registered BY CALL like the four above -- never by decorator -- and
    # registered at all because FastAPI's built-in handler for this class emits a
    # `{"detail": [...]}` body carrying the caller's raw `input`, which is a second
    # payload shape and a reflection sink `_refused_parameter` explicitly disclaims.
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(query.QueryRefusal, query_refusal_handler)
    app.add_exception_handler(session_admin.SessionNotLive, session_not_live_handler)

    # Registered by CALL rather than by decorator, so every handler stays a
    # module-level `def` this module's AST criteria can read, and so the routes
    # land in `app.routes` as real `Route` objects: FastAPI 0.141 defers
    # `include_router` behind a placeholder that carries no `path`, and a criterion
    # reading `app.routes` would see only `/openapi.json` there.
    # Every POST/PUT/PATCH/DELETE carries _LOCAL_ORIGIN (D-414/D-425); tests/test_api_origin.py pins it,
    # so a new write route without it fails the build.
    app.post("/ingest", dependencies=[_LOCAL_ORIGIN])(post_ingest)
    app.get("/sessions")(get_sessions)
    app.get("/sessions/{id}")(get_session)
    app.get("/sessions/{id}/networks")(get_session_networks)
    app.get("/networks/{bssid}")(get_network)
    app.get("/sessions/{id}/map")(get_session_map)
    # Added by plan 05-03, AFTER the six above rather than among them: D-02 pins
    # those six paths and 44 executed plans' worth of behaviour tests bind them.
    app.get("/summary")(get_summary)
    # Added by Phase 07.4 (D-183, D-192), after `/summary` and before the SPA mount.
    app.get("/sessions/{id}/pqc")(get_session_pqc)
    # Phase 17 (SESS-10, D-403): stale-link resolver, key-proven.
    app.get("/sessions/{id}/link")(get_session_link)
    # Added by Phase 10.1 (QRY-01, QRY-03), before the SPA mount.
    app.get("/query/fields")(get_query_fields)
    app.get("/query")(get_query)
    app.get("/query/export")(get_query_export)
    # Added by Phase 10.1 (QRY-02, D-261): the saved-query store.
    app.get("/saved-queries")(list_saved_queries)
    app.post("/saved-queries", status_code=201, dependencies=[_LOCAL_ORIGIN])(post_saved_query)
    app.get("/saved-queries/{id}")(get_saved_query)
    app.put("/saved-queries/{id}", dependencies=[_LOCAL_ORIGIN])(put_saved_query)
    app.patch("/saved-queries/{id}", dependencies=[_LOCAL_ORIGIN])(patch_saved_query)
    app.delete("/saved-queries/{id}", status_code=204, dependencies=[_LOCAL_ORIGIN])(delete_saved_query)
    # Added by Phase 10.2 (RPT-01, D-287): the report store.
    app.get("/reports")(list_reports)
    app.post("/reports", status_code=201, dependencies=[_LOCAL_ORIGIN])(post_report)
    # `/reports/limits` BEFORE `/reports/{id}`: the int path parameter would 422 it.
    app.get("/reports/limits")(get_report_limits)
    app.get("/reports/{id}")(get_report)
    app.get("/reports/{id}/run")(get_report_run)
    app.get("/reports/{id}/export")(get_report_export)
    app.put("/reports/{id}", dependencies=[_LOCAL_ORIGIN])(put_report)
    app.patch("/reports/{id}", dependencies=[_LOCAL_ORIGIN])(patch_report)
    app.delete("/reports/{id}", status_code=204, dependencies=[_LOCAL_ORIGIN])(delete_report)
    # Added by Phase 16 (LAUNCH-03, D-383): server identity for the launcher, before the SPA mount.
    app.get("/health")(get_health)
    # Added by Phase 17 (SESS-06, D-397): the session display label.
    app.patch("/sessions/{id}", dependencies=[_LOCAL_ORIGIN])(patch_session)
    # Phase 17 (SESS-07/SESS-11): one delete route; a single delete is a batch of one.
    app.post("/sessions/delete", dependencies=[_LOCAL_ORIGIN])(post_sessions_delete)
    app.post("/sessions/impact", dependencies=[_LOCAL_ORIGIN])(post_sessions_impact)
    # Phase 18 (CMP-03/CMP-04): cross-session comparison, read-only, keyed by session_key.
    app.get("/compare/networks")(get_compare_networks)
    app.get("/compare/map")(get_compare_map)
    # Phase 20 (CMP-08): the whole filtered comparison as a hardened CSV.
    app.get("/compare/export")(get_compare_export)
    # LAST, after every API route, so D-02's six locked paths and `/summary`
    # match first. With `static_dir=None` this registers the D-03 diagnostic
    # rather than nothing at all: an application built with no arguments must
    # still answer `/` with something that says what is missing. `cmd_serve`
    # calls `mount_spa` again with the path it resolved, and `_register_spa`
    # replaces this set rather than queueing behind it.
    mount_spa(app, static_dir)
    return app


app = create_app()
"""The module-level application ``uvicorn backend.app:app`` serves.

Constructed with no overrides, so it resolves the database path and the capture root
from the operator's environment at STARTUP -- never at import.
"""
