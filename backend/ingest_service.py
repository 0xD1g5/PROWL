"""The ONE function both ``POST /ingest`` routes converge on (D-52).

:func:`ingest_confined_folder` takes an ALREADY-VALIDATED, ALREADY-CONFINED folder
path and owns everything downstream of it: the schema check, the identity
reconciliation, the non-blocking ingest lock, the two frozen engine calls, the
session-scoped re-query and the report. The folder route calls it with the caller's
validated path; the upload route stages bytes and calls it with the staging path.
Neither route duplicates a step of it.

That single call site is what makes ROADMAP success criterion 3 -- "the upload route
produces the same result as the folder path" -- a STRUCTURAL property rather than a
claim two code paths happen to share today, and it gives the D-44 entry-point census
one place where the guards must already have run.

**The order of operations is copied from ``cli.py::cmd_ingest``, and copied exactly.**
Each step's position is defended by a recorded defect, and the reasons are restated at
the step rather than left to this paragraph:

* the readability check FIRST (IN-02);
* ``prowl_collectors.detect`` after the readability check and BEFORE ``check_schema_version``
  (D-540: a refused folder opens no database);
* ``check_schema_version`` BEFORE ``engine.ingest_session`` (D-21/WR-02 -- the schema's
  tail ``PRAGMA`` re-stamps ``user_version`` on every call, so after the engine has run
  a downgrade is undetectable);
* ``reconcile_session_identity`` before the engine call and gated on NOTHING (D-46);
* the protected ``try`` opening ABOVE the first engine call, with ``completed = True``
  as its LAST statement (CR-03).

**``AR-2-11`` / ``OT-01-R`` stays OPEN at ``engine/ingest.py``'s ``__main__``, by
deliberate decision.** D-46 closes the internally-inconsistent-identity class at three
of four entry points -- the CLI, this module's folder route and this module's upload
route. The fourth is ``engine/ingest.py``'s ``__main__`` block, and it is left open
because D-41's exemption there is for ARGV PLUMBING only: adding
``reconcile_session_identity`` to it would widen that exemption to session-identity
POLICY, and the call needs ``session_key_for``, which parses a ``.meta`` off disk
inside a file the D-37 pin freezes byte for byte. The residual is recorded here, in the
module the Phase 03 reader opens, rather than only in the security register.

**There is no replace path in this phase, and no delete of any kind.**
``cli.replace_session``, ``cli.backup_database`` and ``cli.restore_database`` are
absent from this module's call set and that absence is asserted, not assumed
(``tests/test_backend_ingest_service.py``). If a replace is ever added here, ``02-08``'s
findings bind: a pre-ingest snapshot taken with ``sqlite3.Connection.backup`` and never
``shutil.copy2``, plus ``WR-05``'s refusal to act on a ``$PROWL_DB``-resolved target.

**``except Exception`` appears nowhere below, and lint is not what stops it.** Measured
for this plan: ruff PERMITS ``except Exception as e: raise ... from e`` -- ``BLE001``
does not fire when the exception is re-raised -- so the constraint here is the
project's own recorded rule (T-02-39), not the linter. An unhandled exception in
Starlette ALREADY becomes HTTP 500, which is exactly what D-54 asks for on a structural
failure, so a handler would buy nothing and would launder every programming bug into a
tidy 500. There is deliberately no ``except`` clause in this module at all.
"""

import logging
import os
import sqlite3
import sys

import engine
import prowl_beacons
import prowl_collectors
from backend import capture_setup, crosscheck, schemas
from backend.capture_text import escape_capture
from backend.db import ingest_lock
from cli import (
    EXIT_DATA_QUALITY,
    EXIT_OK,
    capture_tz_offset_min,
    check_increment_spellings,
    check_kismet_side_schema,
    check_schema_version,
    data_quality_warnings,
    database_native_totals,
    engine_view,
    find_capture_duplicate,
    find_capture_phantom,
    find_session_id,
    ingest_kismet_session,
    kismet_capture_warnings,
    kismet_phantom_api_message,
    kismet_report_block,
    load_self_aps,
    served_counts,
    session_position_counts,
    silent_log_warning,
    tz_fallback_notice,
)
from engine.ingest import session_key_for
from engine.interpolate import MAX_GAP_S, MAX_IMPLIED_MPH, STRAIGHT_RATIO
from prowl_guards import GuardError, _named_path, reconcile_session_identity

_LOG = logging.getLogger(__name__)


class IngestInFlightError(Exception):
    """Another ingest holds the lock. The request is DECLINED, never queued.

    Not a :class:`prowl_guards.GuardError` and not a :class:`cli.CliError`: nothing
    about the request is wrong and the server's database is not broken -- the server is
    simply busy, and the remedy is to try again. Giving it its own type is what lets
    ``backend/app.py`` (plan 03-13) map it to 409 by TYPE alone, with no message
    sniffing, the way ``backend.limits.InsufficientStorageError`` earns its 507.

    ``status_code`` is a CLASS attribute so the handler and the HTTP test bind to one
    source rather than to an integer repeated in two files.

    Why a refusal rather than a wait, measured: ``engine/ingest.py:96`` opens its own
    connection with no ``timeout=`` argument and is FROZEN, so it carries sqlite3's
    default 5.0 s busy timeout that this project cannot raise or lower. Against a
    writer holding an ``IMMEDIATE`` transaction for 8 s, ``ingest_session`` raised
    ``database is locked`` after 5.48 s and left ZERO rows; two overlapping ref-drive
    ingests both landed, but one spent 4.84 s busy-waiting -- 0.16 s short of that
    ceiling, on the SMALLEST real capture this project has. A blocking acquire here
    would convert a bounded refusal into an unbounded request and then lose the gamble
    anyway on a larger capture.
    """

    status_code = 409

    def __init__(self, name):
        super().__init__(
            f"another ingest or a session delete is in progress on this server; the request to"
            f" ingest session '{escape_capture(name)}' was declined rather than queued -- retry it"
            " once that finishes"
        )
        self.name = name


class SessionExistsError(Exception):
    """The session is already in the database; the API does not replace a session.

    Raised by the pre-check inside the ingest lock, BEFORE the engine is called, the
    way ``cli.cmd_ingest`` refuses (D-25: a pre-check, never a caught IntegrityError).
    ``backend/app.py`` maps it to 409 by TYPE and echoes ``session_key``. The message
    never carries the server's database path. It no longer advises ``--replace`` alone:
    that now exits 2 while PROWL serves the database (D-412).
    """

    status_code = 409

    def __init__(self, session_key):
        super().__init__(
            f"session '{escape_capture(session_key)}' is already in this server's database; the API"
            " does not replace a session -- to re-ingest it, delete it from the session list and"
            " upload it again, or quit PROWL and run `prowl ingest <folder> --db <this database>"
            " --replace`"
        )
        self.session_key = session_key


class DuplicateCaptureError(Exception):
    """The same ``.kismet`` content already belongs to another session (D-563).

    Raised inside the ingest lock, right after the :class:`SessionExistsError` check and
    before any write, so the same-key refusal wins for a same-folder repeat
    (``find_capture_duplicate`` is handed no session to exclude here because the
    same-key check has already proved none holds this key). ``backend/app.py`` maps it
    to 409 by TYPE. The message names the existing session key (escaped), never the
    server's database path.
    """

    status_code = 409

    def __init__(self, existing_key, filename):
        super().__init__(
            f"this capture ({escape_capture(filename)}) is already in this server's database as"
            f" session '{escape_capture(existing_key)}' (same .kismet content); the API does not"
            " replace a session -- delete that session in the session list and upload again"
        )
        self.session_key = existing_key


class PhantomCaptureError(DuplicateCaptureError):
    """The capture matches a v1.1 phantom session (D-589 / D-592): 409, nothing written.

    A ``DuplicateCaptureError`` subclass so ``backend/app.py``'s by-type mapping (409)
    is unchanged. The message names the escaped key and the remedy, never the DB path.
    """

    def __init__(self, existing_key, filename):
        Exception.__init__(self, kismet_phantom_api_message(filename, existing_key))
        self.session_key = existing_key


def _release_engine_connection():
    """Close the frozen engine's sqlite3 connection after a failed engine call.

    Measured (T-12-52): after ``engine.ingest_session`` raised on the UNIQUE
    constraint, a second connection's ``BEGIN IMMEDIATE`` failed ``database is
    locked`` for as long as the exception object was referenced, because the engine's
    ``con`` local lives in the exception's traceback frames.
    ``traceback.clear_frames`` did not release it; closing the connection found in
    those frames did. Called from the caller's ``finally`` with the exception in
    flight. It has no ``except`` clause: every step is an ``isinstance`` guard.
    """
    exc = sys.exception()
    tb = exc.__traceback__ if exc is not None else None
    engine_dir = os.path.dirname(os.path.abspath(engine.__file__)) + os.sep
    closed = 0
    while tb is not None:
        frame = tb.tb_frame
        if os.path.abspath(frame.f_code.co_filename).startswith(engine_dir):
            for value in list(frame.f_locals.values()):
                if isinstance(value, sqlite3.Connection):
                    value.close()
                    closed += 1
        tb = tb.tb_next
    _LOG.info("released %d engine connection(s) after the failed ingest", closed)


def ingest_confined_folder(
    db,
    folder,
    name,
    *,
    max_gap=MAX_GAP_S,
    max_implied_mph=MAX_IMPLIED_MPH,
    straight=STRAIGHT_RATIO,
    interpolate=True,
):
    """Ingest ``folder`` as session ``name`` into ``db`` and return an ``IngestReport``.

    **Precondition, stated rather than re-checked.** ``folder`` and ``name`` arrive
    ALREADY validated by ``prowl_guards.validate_folder`` /
    ``prowl_guards.validate_session_name`` and ALREADY confined to the capture root by
    ``backend.config.confine_to_capture_root``. This function does not silently
    re-assert them, and it deliberately does not accept a flag that would let a caller
    skip them: a bypass parameter on a guard is how a guard comes to cover one caller
    and not another (D-50). What proves the precondition was met is the D-44 entry-point
    census in plan ``03-16``, which walks every entry point and requires the guard calls
    to be present and ordered above this call -- an obligation on the ROUTES, checked
    where routes are defined, not a runtime re-check here that would make the census
    look optional.

    ``db`` comes from application state and is fixed at server startup (D-48). No
    endpoint accepts a database path, ever.

    ----

    **D-47, declaration site 2 of 3 (this code; site 1 is ``03-SECURITY.md``, site 3 is
    ``docs/api.md#what-the-upload-routes-identity-check-does--and-does-not--prove``). Read this before trusting the identity check below.**

    ``reconcile_session_identity`` is called on BOTH routes, but it does not prove the
    same thing on both, and the record must not over-credit it:

    * On the **CLI**, the folder's ``.meta`` and the session ``name`` are two
      INDEPENDENT sources -- the collector wrote the ``.meta``, the operator typed the
      name -- so the check genuinely ARBITRATES between them and refuses a mislabeled
      capture folder against the operator's intent.
    * On the **upload route**, the ``.meta`` bytes and the declared ``name`` come from
      the SAME caller in the SAME request. The check therefore proves INTERNAL
      CONSISTENCY of what that caller sent, and NOTHING MORE. It does not establish
      that the caller was entitled to that session identity. Do not describe it as an
      intent check on that route, here or anywhere else.

    **What was given up, and why.** A server-authored ``session_key`` -- derived from
    the declared name plus the server's own UTC stamp, with the uploaded ``session_id``
    ignored -- could not be chosen by the caller and would be trustworthy end to end.
    That guarantee is given up deliberately. ``engine.ingest_session(db, upl, name,
    tz_offset_min)`` takes no ``session_key`` parameter: ``engine/ingest.py:101``
    derives it internally via ``session_key_for`` from the staged folder's own
    ``.meta``, and ``engine/ingest.py`` is FROZEN by spec sections 4 and 6 and pinned by
    D-37. Server-authoring the key is therefore reachable ONLY by rewriting the staged
    ``.meta``, which costs two measured things: the ``.meta`` is one of exactly SEVEN
    entries in the fixture ``.sha256`` manifest and is itself recorded as a
    ``source_file`` row, so a rewritten ``.meta`` fails its own hash and the ref-drive
    integrity gate would read 6/7 verified on the upload route alone; and ROADMAP
    success criterion 3 requires the two routes to produce the same result, which a
    server-authored stamp makes false. Uploaded bytes are therefore staged UNTOUCHED.

    ----

    Returns a :class:`backend.schemas.IngestReport` carrying the session block, the
    db_totals block, the interpolation block, the thresholds, the ``warnings`` array and
    the explicit CLI ``tier`` (D-54), so CLI/API parity is assertable against
    ``cli.EXIT_OK`` / ``cli.EXIT_DATA_QUALITY`` by name rather than inferred from an
    HTTP status.

    Raises :class:`prowl_guards.GuardError` (caller blame, 4xx),
    :class:`IngestInFlightError` (409), :class:`SessionExistsError` (409), :class:`DuplicateCaptureError` (409), and lets :class:`cli.CliError` and
    ``sqlite3.Error`` out unhandled for ``backend/app.py`` to map to 500.
    """
    # IN-02: the readability check is the FIRST statement, before any derivation.
    # Measured on the CLI: when name derivation ran first, a typo'd folder reported
    # "no <name>-YYYYmmdd-HHMMSS.meta found", pointing the operator at the wrong
    # remedy for a folder that does not exist at all. A `GuardError` rather than a
    # `CliError` because this is the caller's operand, and D-54 maps caller blame to a
    # 4xx -- a missing folder is not the server's database being broken.
    if not os.path.isdir(folder):
        raise GuardError(
            f"'{escape_capture(_named_path(folder))}' is not a readable folder",
            operand="folder",
        )

    # 22-05 / D-540, D-545: the same collector gate as cmd_ingest, before any database open.
    # CollectorRefusal is a GuardError, so backend/app.py answers 400 with operand
    # 'collector'; no except clause is added here.
    collector = prowl_collectors.detect(folder, name)

    # D-21 / WR-02: refuse a database stamped by an unknown schema revision, and do it
    # BEFORE `ingest_session`, because `ingest_session` applies `schema.sql` itself and
    # its tail PRAGMA re-stamps `user_version` on every call -- after the engine has
    # run, a downgrade is undetectable and the only evidence has been destroyed.
    # Raises `cli.CliError`, which `backend/app.py` maps to 500: an unknown schema
    # revision is the SERVER's database, not the caller's mistake (D-54).
    check_schema_version(db)
    # D-588 (IN-03): the Kismet side-schema version, read-only and before the lock,
    # refused as the same CliError (500) check_schema_version raises.
    check_kismet_side_schema(db)

    # D-46 / CR-04 / T-02-24. UNGATED: there is no replace flag in this phase, and even
    # when one arrives this call must not move under it. The CLI's own reason binds
    # here -- the internally inconsistent row (a `session_key` that does not belong to
    # its `name`) lands on the ordinary FIRST-INGEST path too, where nothing is
    # deleted, and it is this phase's `GET /sessions` and Phase 04's map that render
    # the contradiction. See the D-47 block in this docstring for what this call does
    # and does NOT prove on the upload route.
    #
    # Before the engine call, and that ordering is asserted structurally by
    # `codescan.call_order` in `tests/test_backend_ingest_service.py`, not left to
    # behaviour: 02-08's mutation M3c slid a protected `try` below a call and passed
    # BOTH behaviour tests.
    declared_key = session_key_for(folder, name)
    reconcile_session_identity(folder, name, declared_key)
    # 12-19: both spellings of one increment's file is refused before any write.
    check_increment_spellings(folder, name)

    # R-12-1: the capture's UTC offset, read from the same .meta; read-only, after the
    # identity guard and before the lock and the engine call.
    # WR-01 (12 review): the notice also joins the response's `warnings` below, so the
    # caller sees it and the tier is 1; the server log line stays for the operator.
    tz_min, tz_source, tz_reason = capture_tz_offset_min(folder, name)
    # KIS-09: Kismet times are UTC epochs and tz_offset_min is stored for display only, so
    # the airodump "CSV times were read as UTC-N" notice would be false on a Kismet capture.
    tz_warnings = (
        [] if (tz_source == "meta" or collector == "kismet") else [tz_fallback_notice(name, tz_reason)]
    )
    for notice in tz_warnings:
        _LOG.warning("%s", notice)

    # 23-06: read and validate the Kismet capture before the ingest lock, so a bad
    # capture is refused (400) without holding the lock or touching the database.
    capture = prowl_collectors.read_kismet(folder) if collector == "kismet" else None

    # CR-03 / W2: the three names the `finally` below reads, initialised HERE at the
    # top level of the function, before anything that can raise. This is not defensive
    # noise; it is the remedy for a measured failure. In `cli.py` the equivalent flag
    # was left unbound, the `finally` raised `UnboundLocalError`, and that exception
    # MASKED the in-flight error -- reproducing the whole harm inside the fix for it.
    ingest_stats = None
    interp_stats = None
    completed = False

    # D-52's lock. Non-blocking by construction: `backend.db.ingest_lock` acquires with
    # `blocking=False` and yields whether it won, and it releases in its own `finally`
    # so a `KeyboardInterrupt` -- not an `Exception` subclass, and the routine D-31
    # interruption for this tool -- cannot leak the lock and refuse every later ingest
    # for the life of the process. The refusal is a VALUE here rather than an
    # exception raised inside the context manager, which is what lets this function
    # answer 409 instead of 500.
    with ingest_lock() as acquired:
        if not acquired:
            raise IngestInFlightError(name)
        # R-12-3: refuse a session already in the database, as `cmd_ingest` does,
        # BEFORE the engine call and INSIDE the lock so two concurrent duplicates
        # cannot both pass. No replace path exists on the API.
        if find_session_id(db, declared_key) is not None:
            raise SessionExistsError(declared_key)
        # D-563: the same .kismet content under another session is refused with nothing
        # written, after the same-key check so a same-folder repeat meets that one.
        if capture is not None:
            dup = find_capture_duplicate(db, capture.sha256, -1)
            if dup:
                raise DuplicateCaptureError(dup, capture.filename)
            # D-589 / D-592 / D-600: a v1.1 phantom, after the sha check (CLI order).
            phantom = find_capture_phantom(db, capture, -1)
            if phantom:
                raise PhantomCaptureError(phantom, capture.filename)
        # 12-19: the frozen engine reads only underscore names; hand it the view.
        with engine_view(folder, name) as view:
            # CR-03: the protected region opens HERE, above the first engine call.
            #
            # **This `finally` is a DIAGNOSTIC record, not a durability guarantee, and it
            # must not be read as one.** `cli.py`'s equivalent restores a pre-replace
            # snapshot; there is nothing to restore here because this phase has no replace
            # path and deletes nothing, so there is no committed destruction for a failed
            # ingest to undo. What it buys instead is real: over HTTP the caller gets a
            # 500 with no session context and there is no stderr for them to read, so the
            # SERVER LOG is the only place the abort is recorded. It names in particular
            # whether the DB-WIDE interpolation pass had already run, because D-28 makes
            # that materially different -- `interpolate_positions` walks every
            # `has_track = 1` session and its final queries carry no `session_id` filter,
            # so a failure after it has run may have changed OTHER sessions' positions.
            #
            # There is deliberately NO `except` clause beside it, narrow or otherwise:
            # the set of things that can go wrong between opening a database and finishing
            # with it is not enumerable, CR-03 traced three escapes through a
            # class-enumerated `except`, and `backend/app.py` owns the presentation by
            # blame (D-45) so there is no message to improve here.
            try:
                # D-712: the operator's self-AP names, immediately before the engine
                # reads the allowlist. A malformed file raises cli.CliError, which
                # backend/app.py maps to 500 like the schema refusal; no except here.
                load_self_aps(db)
                if collector == "kismet":
                    # Kismet positions are native: no DB-wide interpolation pass.
                    # D-587 / IN-04: a Kismet capture with no usable .meta start stores a
                    # NULL offset, never the assumed -240; views show the unknown marker
                    # (the D-19 discipline).
                    kismet_tz_min = None if tz_source == "default" else tz_min
                    # D-589: the in-transaction phantom re-check answers 409.
                    ingest_stats = ingest_kismet_session(
                        db, capture, view, name, kismet_tz_min,
                        phantom_error=PhantomCaptureError,
                    )
                else:
                    ingest_stats = engine.ingest_session(
                        db, view, name, tz_offset_min=tz_min
                    )
                    if interpolate:
                        interp_stats = engine.interpolate_positions(
                            db, max_gap, max_implied_mph, straight
                        )
                # D-28 / D-56: session-scoped re-query. `interpolate_positions` returns
                # DB-WIDE totals, and presenting one as the other is T-02-15. Measured: a
                # second session moved the DB-wide `sightings` total while ref-drive's own
                # figures did not move. `cli.session_position_counts` is CALLED, not
                # re-implemented, so the API and the CLI cannot disagree about a number.
                counts = session_position_counts(db, ingest_stats["session_key"])
                # LAST statement in the protected body, on purpose. Everything above it can
                # raise; reaching this line is the definition of "the ingest landed".
                completed = True
            finally:
                if not completed:
                    _release_engine_connection()
                    _LOG.error(
                        "ingest of session %s from %s did not complete: the engine %s, and"
                        " the DB-wide interpolation pass %s",
                        escape_capture(name),
                        escape_capture(_named_path(folder)),
                        "wrote nothing" if ingest_stats is None else "returned",
                        "did not run"
                        if interp_stats is None
                        else "DID run and may have changed other sessions' positions"
                        " (D-28)",
                    )

            # 07.1 D-130: the beacon side tables, through the ONE function `cmd_ingest`
            # also calls, so the CLI and the API cannot disagree about a beacon row.
            #
            # * It is a WRITER, so it stays INSIDE D-52's lock: outside it, a second
            #   ingest's frozen engine connection could meet this transaction's write
            #   lock with sqlite3's default 5 s busy ceiling, which this project cannot
            #   raise (IngestInFlightError's docstring has the measurement).
            # * It runs AFTER the diagnostic try/finally, so that record still describes
            #   only the engine's abort, and BEFORE staging teardown, because the upload
            #   route's teardown wraps this whole call (backend/app.py, the
            #   stage_and_consume callback) and the parse reads the staged files.
            # * This module stays except-free: parse_session_beacons opens its own
            #   connection, writes in its own transaction, and converts its own narrow
            #   failures into warnings, so the engine rows are never rolled back by it.
            # 21 D-536: the capture-setup writer, inside D-52's lock for the same reasons
            # as the beacon hook below; it opens its own connection and turns its own
            # failures into warnings, so this module needs no handler.
            setup = capture_setup.write_session_setup(db, view, name, counts["session_id"])
            # 26 D-651: the cross-check, Kismet only, inside the lock like the setup writer;
            # it turns its own failures into warnings, so no handler is needed here.
            crosscheck_result = (
                crosscheck.write_session_crosscheck(db, counts["session_id"])
                if collector == "kismet"
                else {"summary": None, "warnings": []}
            )
            # The beacon parse catalogues only cap/netxml; on a Kismet session it parses
            # nothing, and `beacons: null` must not read as a failed parse (the kismet
            # block says not_applicable).
            beacon = (
                prowl_beacons.parse_session_beacons(db, view, counts["session_id"])
                if collector == "airodump"
                else {"counts": None, "warnings": []}
            )
            silent = silent_log_warning(
                view,
                name,
                # RESEARCH B15: pos_source has a fourth value since Phase 23, so a Kismet
                # session's native sightings count as read.
                counts["track"] + counts["interp"] + counts["none"] + counts["native"],
                counts["has_track"],
            )

    # D-54's `warnings` array, taken verbatim from the CLI's own warning function
    # rather than re-derived: the four facts it reports are the ones D-35 defines, and
    # a second answer here would let the HTTP surface and the CLI disagree about
    # whether a capture was clean.
    warnings = data_quality_warnings(ingest_stats, counts["has_track"])
    # 07.1 D-132: beacon warnings join the same array, BEFORE the tier is decided, so
    # a truncated cap or netxml is tier 1 here exactly as it is a warning on the CLI.
    warnings.extend(beacon["warnings"])
    warnings.extend(setup["warnings"])
    warnings.extend(crosscheck_result["warnings"])
    warnings.extend(silent)
    warnings.extend(tz_warnings)
    # D-567: unmapped / non-Wi-Fi / malformed / duplicate Kismet devices are disclosed;
    # D-558's known remainder adds nothing.
    if capture is not None:
        warnings.extend(kismet_capture_warnings(capture))
    # D-54: warnings mean tier 1 -- "data quality; the rows DID land" -- and the route
    # still answers 200 with the array. This DIVERGES from `cmd_ingest`, which returns
    # tier 1 only under `--strict`, and the divergence is the point rather than an
    # oversight: `--strict` is a CI knob that promotes warnings to a non-zero exit, and
    # there is no such knob on this route to consult. The tier is echoed as a FIELD
    # precisely because D-54's mapping onto HTTP is non-injective (tier 0 and tier 1
    # both return 200), so a status code cannot be inverted back into it.
    tier = EXIT_DATA_QUALITY if warnings else EXIT_OK

    # D-56's two-block split is `cli.split_scopes`, called ONCE -- by
    # `backend.schemas.ingest_report`, which plan 03-07 built to call it for exactly
    # this reason. It is deliberately NOT called again here: 03-07's rule is that this
    # module must not create a second, differently-filtered answer, and two call sites
    # of a partition are two answers waiting to drift.
    return schemas.ingest_report(
        session_key=ingest_stats["session_key"],
        ingest_stats=ingest_stats,
        interp_stats=interp_stats,
        position_counts=counts,
        thresholds={
            "max_gap": max_gap,
            "max_implied_mph": max_implied_mph,
            "straight": straight,
        },
        warnings=warnings,
        tier=tier,
        beacons=beacon["counts"],
        # Phase 13: the CLI's own helper, so the two surfaces cannot drift.
        served=served_counts(db, counts["session_id"]),
        # Phase 23: null for airodump; the same builder the CLI calls for Kismet.
        kismet=None if capture is None else kismet_report_block(capture, ingest_stats),
        # BE-WR-05: the DB-wide native tier, the CLI's own helper; split_scopes adds it.
        native_totals=database_native_totals(db) if interp_stats else None,
    )
