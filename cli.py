"""PROWL command-line entry point.

This module lives at the repository root, not inside ``engine/``, because spec
section 4 and decision D-33 make the CLI a *wrapper* around the validated engine
rather than a part of it: ``engine/`` stays importable and testable with no
argparse, no stdout contract and no exit-code policy of its own. ``pyproject.toml``
exposes it as the ``prowl`` console script via
``py-modules = ["cli", "prowl_guards", "prowl_beacons", "prowl_collectors"]``, which is what makes ``import cli``
resolve from any working directory. The operand guards it used to define now live
in ``prowl_guards`` so the API inherits them by construction rather than by
remembering (D-42); this module keeps ``CliError`` and the exit-code policy, which
are the CLI's own and not the API's.

Usage: prowl ingest <folder> [--name NAME] [--db PATH] [--json] [...]
"""

import argparse
import contextlib
import datetime as dt
import errno
import glob
import http.client
import ipaddress
import json
import logging
import logging.config
import math
import os
import pathlib
import re
import shutil
import signal
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse

import engine
import prowl_beacons
import prowl_collectors
from backend import capture_setup, crosscheck
from backend.capture_text import escape_capture
from engine import kismet as kismet_engine
from engine.ingest import (
    CAP_STUB_BYTES,
    LOCAL_TZ_OFFSET_MIN,
    parse_meta,
    session_key_for,
)
from engine.interpolate import MAX_GAP_S, MAX_IMPLIED_MPH, STRAIGHT_RATIO
from prowl_guards import (
    GuardError,
    reconcile_session_identity,
    validate_folder,
    validate_session_name,
)

# Tiered exit codes (D-35). 2 is argparse's own usage-error code and is also what
# the two engine `__main__` guards return (D-41, plan 02-01), so all three entry
# points agree on what a usage error looks like to a shell.
EXIT_OK = 0
EXIT_DATA_QUALITY = 1
EXIT_USAGE = 2

# D-21: the schema contract version stamped into every database by
# `engine/schema.sql`'s tail `PRAGMA user_version = 1`. Bump both together.
SCHEMA_VERSION = 1

# D-32: a collector session folder is named for its capture, not for the folder.
# The stamp is the `-YYYYmmdd-HHMMSS` suffix airodump's wrapper appends.
META_STAMP = re.compile(r"^(?P<name>.+)-\d{8}-\d{6}$")


class CliError(Exception):
    """A structural failure the operator can fix: bad folder, bad name, bad DB.

    Carries an optional ``session_key`` so a ``--json`` failure can name the session
    it was working on, letting the ENG-05 test assert on parsed JSON rather than
    scraping a message (D-03).

    A concrete exception type exists so every handler in this module can catch
    *this* rather than the base class; ruff lints ``cli.py`` in full (it is not in
    ``pyproject.toml``'s ``extend-exclude``) and ``BLE001`` rejects a blind
    catch-all handler here.
    """

    def __init__(self, message, session_key=None):
        super().__init__(message)
        self.session_key = session_key


def positive_float(s):
    """argparse ``type=`` callable: a finite float strictly greater than zero.

    ``type=float`` is not enough. It accepts ``nan`` and ``inf``, and every
    comparison against ``nan`` is ``False`` -- so ``--straight nan`` or
    ``--max-gap nan`` silently disables the interpolation gate it names instead of
    tightening or loosening it (T-02-14). A non-positive value is equally wrong:
    ``--max-gap -5`` blocks every gap and reports a clean capture.
    """
    try:
        v = float(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{s!r} is not a number") from None
    if not math.isfinite(v):
        raise argparse.ArgumentTypeError(f"{s!r} is not a finite number")
    if v <= 0:
        raise argparse.ArgumentTypeError(f"{s!r} must be greater than 0")
    return v


def launch_port(s):
    """argparse ``type=`` callable: an unprivileged TCP port, 1024..65535 (T-16-18)."""
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{escape_capture(s)}' is not a port number"
        ) from None
    if not 1024 <= v <= 65535:
        raise argparse.ArgumentTypeError(
            f"'{escape_capture(s)}' must be between 1024 and 65535"
        )
    return v


def straightness(s):
    """argparse ``type=`` callable for ``--straight``: finite and at least 1.0.

    A path-length/chord ratio below 1.0 is geometrically impossible -- the chord is
    the shortest path between its endpoints, and the engine forces ratio 1.0 for a
    chord of 1 m or less. Accepting ``0.5`` would reject every gap while looking
    like a tuning choice (T-02-14).
    """
    v = positive_float(s)
    if v < 1.0:
        raise argparse.ArgumentTypeError(
            f"{s!r} must be at least 1.0 (a path/chord ratio below 1 is impossible)"
        )
    return v


def build_parser():
    """Build the ``prowl`` parser.

    The three threshold defaults are imported from ``engine.interpolate`` (D-29) so
    ``--help`` prints the engine's real 120.0 / 90.0 / 1.6 and there is no second
    copy to drift. Note that ``engine.interpolate`` is the *submodule* that holds
    the constants; the callable is ``engine.interpolate_positions``.
    """
    p = argparse.ArgumentParser(
        prog="prowl",
        description="Ingest wireless survey capture sessions into a local SQLite database.",
    )
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    ing = sub.add_parser(
        "ingest",
        help="ingest a capture session folder and interpolate positions",
        description=(
            "Ingest one capture session folder, then run the interpolation pass "
            "(D-27: one command, not two)."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ing.add_argument("folder", help="capture session folder to ingest")
    ing.add_argument(
        "--name",
        default=None,
        help="session name; overrides derivation from the folder's *.meta file",
    )
    ing.add_argument(
        "--db",
        default=None,
        help="database path; falls back to $PROWL_DB then ./prowl.db",
    )
    ing.add_argument(
        "--replace",
        action="store_true",
        # D-24 / plan 02-03 implements the behaviour. Parsed here so the flag's
        # spelling is fixed by this plan's published contract; the branch that acts
        # on it belongs immediately before the ingest_session call in cmd_ingest.
        help="replace an existing session with the same session_key (plan 02-03)",
    )
    ing.add_argument(
        "--force",
        action="store_true",
        help=(
            "with --replace: proceed even when a PROWL server is serving this "
            "database (no effect without --replace)"
        ),
    )
    ing.add_argument(
        "--strict",
        action="store_true",
        help="promote data-quality warnings to a non-zero exit",
    )
    ing.add_argument(
        "--no-interpolate",
        action="store_true",
        help="ingest only; skip the interpolation pass",
    )
    ing.add_argument(
        "--json",
        action="store_true",
        dest="json",
        help="emit one JSON object on stdout instead of the human report",
    )
    ing.add_argument(
        "--max-gap",
        type=positive_float,
        default=MAX_GAP_S,
        metavar="S",
        help="gaps longer than this many seconds are never interpolated",
    )
    ing.add_argument(
        "--max-implied-mph",
        type=positive_float,
        default=MAX_IMPLIED_MPH,
        metavar="MPH",
        help="chord distance/time above this is a GPS jump, not driving",
    )
    ing.add_argument(
        "--straight",
        type=straightness,
        default=STRAIGHT_RATIO,
        metavar="R",
        help="pre-gap path length / chord; higher means too twisty to trust",
    )

    srv = sub.add_parser(
        "serve",
        help="serve the API and the built frontend bundle on one port",
        description=(
            "Start the API and the built frontend bundle in ONE process on ONE "
            "port (D-01), so the operator runs one command and opens one URL."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    srv.add_argument(
        "--db",
        default=None,
        help="database path; falls back to $PROWL_DB then ./prowl.db",
    )
    # T-05-28 / ASVS V1. `127.0.0.1` IS the security property here, not the mere
    # existence of the flag: this API carries no authentication at all (CLAUDE.md:
    # single machine, single user, "no server deployment story in v1"), so a
    # default of the WILDCARD ALL-INTERFACES ADDRESS would publish an
    # unauthenticated read/ingest surface to every host on the operator's network
    # the moment they typed `prowl serve`. Changing this default to the wildcard
    # must therefore be a deliberate, reviewed act and not a convenience edit --
    # passing the wildcard to `--host` remains available and is visibly a CHOICE
    # the operator made. The literal is spelled out nowhere in this file on
    # purpose, so `grep -c '0\.0\.0\.0' cli.py` staying at 0 is itself a cheap
    # mechanical guard against the edit. `tests/test_cli_serve.py::
    # test_the_default_host_is_loopback` pins the default, not the flag.
    srv.add_argument(
        "--host",
        default="127.0.0.1",
        help=(
            "interface to bind; the default is loopback, so the API is not "
            "reachable from the LAN"
        ),
    )
    srv.add_argument(
        "--port",
        type=int,
        default=8000,
        help="TCP port to bind",
    )
    srv.add_argument(
        "--static-dir",
        default=None,
        help=(
            "path to the built frontend bundle; falls back to $PROWL_STATIC_DIR "
            "then <repo>/frontend/dist"
        ),
    )
    srv.add_argument(
        "--capture-root",
        default=None,
        help=(
            "directory capture folders are resolved under; falls back to "
            "$PROWL_CAPTURE_ROOT"
        ),
    )
    lau = sub.add_parser(
        "launch",
        help=(
            "what PROWL.app runs: start or reuse a loopback server and report "
            "JSON events on stdout"
        ),
        description=(
            "Start (or reuse) a PROWL server bound to 127.0.0.1 only. Never reads "
            "$PROWL_DB or the working directory. Prints one JSON event per line on "
            "stdout (ready, attached, dialog). Terminal users normally want "
            "`prowl serve`."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    lau.add_argument(
        "--db",
        default=None,
        help=(
            "database file; falls back to the remembered database, then prowl.db "
            "in the repository; $PROWL_DB is never read"
        ),
    )
    lau.add_argument(
        "--port",
        type=launch_port,
        default=None,
        help="loopback TCP port; falls back to the remembered port, then 8000",
    )
    lau.add_argument(
        "--static-dir",
        default=None,
        help=("built frontend bundle; falls back to frontend/dist in the repository"),
    )
    lau.add_argument(
        "--capture-root",
        default=None,
        help=(
            "folder browser uploads land in; falls back to captures in the repository"
        ),
    )
    bf = sub.add_parser(
        "backfill-beacons",
        help=(
            "re-read beacon metadata for an already-ingested session from its"
            " capture folder"
        ),
        description=(
            "Re-read the beacon metadata of a session that is already in the database"
            " (D-133). Sessions ingested before beacon parsing existed, and sessions"
            " whose beacon parse failed, show 'not parsed'; this fills them in. Only"
            " files anchored to the session are read: by the sha256 stored at an"
            " earlier parse, or, when none was stored, by the folder's own .sha256"
            " manifest. Anything else is refused and nothing is written. Only that"
            " session's beacon rows are replaced, and re-running is harmless."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    # No --replace and no --strict, deliberately: replacing this session's beacon rows
    # IS the operation and it is idempotent, so there is nothing to opt into; and a file
    # that cannot be anchored is refused outright rather than read with a warning, so
    # there is no warning tier for --strict to promote.
    bf.add_argument("folder", help="the session's original capture folder")
    bf.add_argument(
        "--name",
        default=None,
        help="session name; overrides derivation from the folder's *.meta file",
    )
    bf.add_argument(
        "--db",
        default=None,
        help="database path; falls back to $PROWL_DB then ./prowl.db",
    )
    bf.add_argument(
        "--json",
        action="store_true",
        dest="json",
        help="emit one JSON object on stdout instead of the human report",
    )
    rs = sub.add_parser(
        "restore",
        help="restore a database from one of the snapshots PROWL keeps beside it",
        description=(
            "List the snapshots PROWL keeps beside a database, or restore one of them"
            " (D-409). Run it with PROWL stopped: it refuses while a PROWL server is"
            " serving the database, and there is no override. It snapshots the current"
            " database first, so a restore can itself be undone. The API never"
            " restores; this command is the only restore path. Capture files on disk"
            " are never touched."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    rs.add_argument(
        "snapshot",
        nargs="?",
        default=None,
        help="a snapshot file beside the database",
    )
    rs.add_argument(
        "--list",
        action="store_true",
        dest="list",
        help="list the kept snapshots, newest first, and the sessions each holds",
    )
    rs.add_argument(
        "--latest",
        action="store_true",
        dest="latest",
        help="restore the newest kept snapshot",
    )
    rs.add_argument(
        "--db",
        default=None,
        help="database path; falls back to $PROWL_DB then ./prowl.db",
    )
    dr = sub.add_parser(
        "doctor",
        help="check the database for problems PROWL can name, such as empty sessions v1.1 created from Kismet folders",
        description=(
            "List sessions that hold a .kismet file but no run: the empty sessions v1.1"
            " created from Kismet folders (KIS-12). Exits 0 whether or not any is found;"
            " exits 2 for a missing or non-PROWL database. It never creates a database and"
            " leaves the database file unchanged; on a WAL-mode database SQLite may leave"
            " its -wal and -shm side files beside it, as any read does."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    dr.add_argument(
        "--db",
        default=None,
        help="database path; falls back to $PROWL_DB then ./prowl.db",
    )
    dr.add_argument(
        "--json",
        action="store_true",
        dest="json",
        help="emit one JSON object on stdout instead of the human report",
    )
    return p


def derive_name(folder):
    """Derive the session name from ``<folder>/*.meta`` (D-32).

    The name is the ``.meta`` stem with its ``-YYYYmmdd-HHMMSS`` stamp removed.
    ``os.path.basename(folder)`` is deliberately NOT used: on this project's only
    real capture it yields ``fixtures``, which matches nothing the engine's
    discovery globs look for, while the ``.meta`` stem yields ``ref-drive``,
    the name every Phase 1 test passes by hand.

    Raises ``CliError`` when no stamped ``.meta`` exists (the legacy single-file
    session path -- ``--name`` is required there) or when the folder holds more than
    one session, in which case the operator must pick.
    """
    names = set()
    for path in sorted(glob.glob(os.path.join(folder, "*.meta"))):
        m = META_STAMP.match(os.path.basename(path)[: -len(".meta")])
        if m:
            names.add(m.group("name"))
    if not names:
        raise CliError(
            f"no <name>-YYYYmmdd-HHMMSS.meta found in '{escape_capture(os.path.realpath(folder))}'; "
            "pass --name to name the session explicitly"
        )
    if len(names) > 1:
        raise CliError(
            "folder holds more than one session: "
            + ", ".join(escape_capture(n) for n in sorted(names))
            + " -- pass --name to choose one"
        )
    return names.pop()


def capture_tz_offset_min(folder, name):
    """Derive the capture's UTC offset from the session's ``.meta`` (R-12-1).

    The collector names the ``.meta`` with the LOCAL start time and writes ``start=`` in
    UTC, so their difference, rounded to 15 minutes, is the offset the airodump CSV and
    log wall-clock times were written in. Reads the same ``.meta`` the engine reads (same
    glob, first match) and returns ``(offset_min, source, reason)``: ``source`` is
    ``"meta"`` with an empty reason, or ``"default"`` -- the engine default -- with a
    short reason naming why the offset could not be trusted. Never raises on bad data.
    """
    metafiles = glob.glob(f"{folder}/{name}-*.meta")
    if not metafiles:
        return LOCAL_TZ_OFFSET_MIN, "default", "no .meta file"
    path = metafiles[0]
    try:
        start = parse_meta(path).get("start")
    except (OSError, UnicodeDecodeError):
        return LOCAL_TZ_OFFSET_MIN, "default", "the .meta could not be read"
    return tz_offset_from_meta(os.path.basename(path), start)


def tz_offset_from_meta(meta_basename, start):
    """The pure tail of :func:`capture_tz_offset_min` (D-448): opens no file.

    ``meta_basename`` is the ``.meta`` file name including its suffix (as stored in
    ``source_file.filename``) and ``start`` the stored ``start=`` text. Returns the same
    ``(offset_min, source, reason)`` tuple, so the derivation can be replayed over stored
    rows. Never raises on bad data.
    """
    if not start:
        return LOCAL_TZ_OFFSET_MIN, "default", "the .meta has no start="
    stem = os.path.basename(meta_basename)[: -len(".meta")]
    m = re.search(r"-(\d{8})-(\d{6})$", stem)
    if not m:
        return LOCAL_TZ_OFFSET_MIN, "default", "the .meta name carries no timestamp"
    try:
        # The local wall clock is read AS IF it were UTC: only the difference is used.
        local = dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(
            tzinfo=dt.UTC
        )
        utc = dt.datetime.fromisoformat(start.strip())
    except ValueError:
        return LOCAL_TZ_OFFSET_MIN, "default", "the .meta stamp or start= is unparseable"
    if utc.tzinfo is None:
        return LOCAL_TZ_OFFSET_MIN, "default", "start= carries no UTC marker"
    diff_s = (local - utc).total_seconds()
    offset_s = round(diff_s / 900) * 900
    if abs(diff_s - offset_s) > 60:
        return LOCAL_TZ_OFFSET_MIN, "default", "the .meta stamp and start= disagree"
    offset_min = int(offset_s // 60)
    if not -720 <= offset_min <= 840:
        return LOCAL_TZ_OFFSET_MIN, "default", "the derived offset is out of range"
    return offset_min, "meta", ""


def tz_fallback_notice(name, reason):
    """The one sentence both routes print when the offset could not be derived."""
    return (
        f"could not read the capture's UTC offset from {escape_capture(name)}'s .meta ({reason});"
        " CSV times were read as UTC-4, the engine default -- if the capture was taken"
        " at another offset its sightings will not join the track"
    )


def resolve_db_path(arg):
    """Resolve the database path: ``--db`` > ``$PROWL_DB`` > ``./prowl.db`` (D-33).

    The path is returned as given so the operator sees what they typed; callers use
    ``os.path.realpath`` when naming it in an error message, so a relative path can
    never hide which file was actually read (T-02-02). No sandboxing: this is a
    single-user local tool operating on the operator's own files, and restricting
    the path would be scope creep.
    """
    if arg:
        return arg
    env = os.environ.get("PROWL_DB")
    if env:
        return env
    return os.path.join(".", "prowl.db")


def resolve_static_dir(arg):
    """Resolve the bundle path: ``--static-dir`` > ``$PROWL_STATIC_DIR`` > repo default.

    This is ``resolve_db_path``'s precedence shape, deliberately, and it is the
    THIRD instance of it in this project -- the second is
    ``backend/config.py:42`` ``resolve_capture_root``, whose docstring already
    names the ``prowl serve`` flag this function serves. The path is returned as
    given, not realpath'd, for ``resolve_db_path``'s stated reason: the operator
    sees what they typed, and the caller that reports a problem with it
    (``backend.app.mount_spa``, which resolves once and confines every served
    path under the result) is the one place that needs the resolved form.

    The repo-relative default is ``Path(cli.__file__).parent / "frontend" /
    "dist"``.

    **Its measured limit, so nobody later reports it as a bug.** That default
    works for the editable install this project documents (``make setup``) and
    for a plain clone run through ``.venv/bin/prowl``. It **cannot** work for a
    plain wheel, ``pipx``, a zipapp or any relocated install: ``pyproject.toml``
    exposes this module through ``[tool.setuptools] py-modules``, so ``cli.py``
    lands at the site-packages ROOT and ``site-packages/frontend/dist`` will
    never exist. ``py-modules`` has no package-data mechanism at all -- data can
    only attach to a declared *package*, which is why ``engine = ["schema.sql",
    "data/manuf"]`` works and no equivalent entry can be written for this module.
    A wheel was built and its contents listed for 05-RESEARCH.md § Pattern 2:
    zero ``frontend/`` entries. For such an install ``--static-dir`` is the only
    remedy, which is what ``backend.app.SPA_NO_DIRECTORY_MESSAGE`` tells the
    operator instead of telling them to run a build that cannot help.

    **The supported future route, recorded so the decision is not re-litigated:**
    add a real package subdirectory ``backend/static/`` plus
    ``[tool.setuptools.package-data] backend = ["static/**/*"]``, point Vite's
    ``build.outDir`` at it, and resolve with ``Path(backend.__file__).parent /
    "static"`` -- the same ``os.path.dirname(__file__)`` shape ``engine/oui.py``
    already uses for ``data/manuf``. Out of scope for v1 per CLAUDE.md's "no
    server deployment story in v1"; this is a tool the operator runs on the
    machine they drove with.
    """
    if arg:
        return arg
    env = os.environ.get("PROWL_STATIC_DIR")
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.realpath(__file__)), "frontend", "dist")


def expected_table_columns():
    """The reference table shape, derived by APPLYING ``engine/schema.sql`` (WR-02).

    Returns ``{table_name: frozenset(column_names)}`` for every table
    ``schema.sql`` creates, read back with ``PRAGMA table_info`` from a throwaway
    in-memory database.

    Why the shape is READ from an applied schema rather than regex-parsed out of the
    DDL text: a parser would be a SECOND reader of ``schema.sql`` with its own
    understanding of SQLite's grammar, and the day the two disagree is the day this
    guard reports a drift that is not there or misses one that is. Applying the file
    and asking SQLite what it built has no second parser to drift, and it keeps
    ``schema.sql`` the single source of truth exactly as D-19 and D-21 intend -- the
    same reason ``DELETE_ORDER``'s companion test derives its expectation from the
    file instead of restating it.

    The path is derived from ``engine.ingest.__file__``'s directory, which is exactly
    how ``engine/ingest.py`` itself locates the file, so this works from the installed
    console script in any cwd and can never read a different ``schema.sql`` than the
    engine is about to apply. No repo-relative path is hard-coded.

    T-02-16, recorded: the table names are interpolated into ``PRAGMA table_info``,
    because a PRAGMA takes no bound parameter. They come from ``sqlite_master`` of a
    database this function just built from ``schema.sql`` -- never from input, capture
    data or the operator -- which is the same single permitted category as
    ``DELETE_ORDER``'s literal tuple.
    """
    schema_sql = os.path.join(os.path.dirname(engine.ingest.__file__), "schema.sql")
    with open(schema_sql, encoding="utf-8") as fh:
        ddl = fh.read()
    con = sqlite3.connect(":memory:")
    try:
        con.executescript(ddl)
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            name: frozenset(r[1] for r in con.execute(f'PRAGMA table_info("{name}")'))
            for name in names
        }
    finally:
        con.close()


def check_schema_version(db_path, *, readonly=False):
    """Refuse a database built by a schema revision this engine does not know (D-21).

    This guard exists because of D-19. Now that ``schema.sql`` is idempotent,
    ``executescript`` SKIPS any table that already exists -- so a database written by
    a future revision that added a column would be appended to at the old shape and
    silently half-populated (T-02-08). D-19 creates that threat and this read is its
    only mitigation, which is why they land in the same plan.

    The test below is a MEMBERSHIP test against zero and the known version, not a bare
    inequality against the known version, and that difference is load-bearing rather
    than stylistic: every database created before this phase -- including
    the scratch ``/tmp/prowl.db`` an early README documented, accepted as T-01-12 / AR-06 -- carries
    ``user_version = 0`` and must keep working. ``0`` means fresh-or-pre-stamp and
    proceeds; only an unknown non-zero value is refused.

    Callers MUST invoke this before ``engine.ingest_session``: the schema re-stamps
    ``user_version`` on every call, so after the engine has run a downgrade is
    undetectable. A missing or zero-byte file returns immediately -- the engine will
    create and stamp it.

    WR-02: accepting ``0`` on the STAMP alone was a laundering hole, and the stamp is
    checked here precisely because it cannot be checked afterwards -- so the SHAPE is
    now checked in the same place, before the engine runs, for the same reason. The
    hole existed because of D-19 from the other side: ``IF NOT EXISTS`` means
    ``executescript`` SKIPS a table that already exists at a DRIFTED shape, appends
    this session's rows to it at whatever shape it has, and then the tail
    ``PRAGMA user_version = 1`` stamps the file as current. After one ingest this
    guard reports a never-validated database as current, and the only evidence that it
    was never validated has been destroyed. The refusal below therefore leaves
    ``user_version`` at 0 -- it does not stamp, repair or migrate anything, because the
    0 IS the evidence.

    The shape check is deliberately gated on a ``session`` table already being
    present. A ``v == 0`` file with no PROWL tables in it is the T-01-12 / AR-06 case
    -- the scratch ``/tmp/prowl.db`` an early README documented, and every pre-stamp database -- and
    it must keep proceeding; ``test_schema_version_zero_proceeds`` pins that boundary.

    ``readonly=True`` (keyword-only, used by ``prowl doctor``) opens the file
    ``?mode=ro`` (WR-02). A read-write connection that is the last to close a WAL
    database checkpoints its frames into the main file and changes its bytes, and a
    read-write connect on a path that vanished after the exists check creates an
    empty database. A read-only open does neither: it raises instead.
    """
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return
    if readonly:
        con = sqlite3.connect(
            pathlib.Path(db_path).resolve().as_uri() + "?mode=ro", uri=True
        )
    else:
        con = sqlite3.connect(db_path)
    try:
        v = con.execute("PRAGMA user_version").fetchone()[0]
        if v == 0:
            present = {
                r[0]
                for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            # No `session` table means no PROWL tables to have drifted: AR-06.
            if "session" in present:
                reference = expected_table_columns()
                # `session` FIRST, then the rest in a deterministic order. The first
                # offending table is what the message names, and when a database
                # drifted at all it is `session` the operator recognises -- it is the
                # table whose presence gated this check, and the one whose UNIQUE
                # `session_key` the whole D-23 / D-24 identity contract rests on.
                # Naming an alphabetically-earlier table instead would report a
                # consequence before the cause.
                order = ["session", *sorted(k for k in reference if k != "session")]
                for table in order:
                    columns = reference[table]
                    if table not in present:
                        raise CliError(
                            f"{os.path.realpath(db_path)} holds PROWL tables but no"
                            f" {table!r} table, and carries no schema version stamp --"
                            " it was never validated against this engine's schema;"
                            " re-ingest into a fresh DB"
                        )
                    actual = frozenset(
                        r[1] for r in con.execute(f'PRAGMA table_info("{table}")')
                    )
                    if actual != columns:
                        missing = ", ".join(sorted(columns - actual)) or "(none)"
                        unexpected = ", ".join(sorted(actual - columns)) or "(none)"
                        raise CliError(
                            f"{os.path.realpath(db_path)} carries no schema version"
                            f" stamp and its {table!r} table does not match this"
                            f" engine's schema -- missing columns: {missing};"
                            f" unexpected columns: {unexpected}."
                            " Re-ingest into a fresh DB"
                        )
    finally:
        con.close()
    if v not in (0, SCHEMA_VERSION):
        raise CliError(
            f"{os.path.realpath(db_path)} was built by schema v{v}, this engine"
            f" expects v{SCHEMA_VERSION} -- re-ingest into a fresh DB"
        )


def find_session_id(db, session_key):
    """Return the ``session.id`` already holding ``session_key``, or ``None`` (D-23).

    A pre-check rather than a caught ``sqlite3.IntegrityError``, per D-25: ``--replace``
    needs the key BEFORE deleting anything, so catching would degrade into
    attempt-fail-delete-retry. A missing file or a database with no ``session`` table
    counts as absent, established by querying ``sqlite_master`` rather than by
    swallowing whatever sqlite3 raises -- a blind handler would also hide a genuinely
    corrupt database.
    """
    if not os.path.exists(db):
        return None
    con = sqlite3.connect(db)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
        if not present:
            return None
        row = con.execute(
            "SELECT id FROM session WHERE session_key = ?", (session_key,)
        ).fetchone()
        return row[0] if row else None
    finally:
        con.close()


def session_collector(db, session_id):
    """Return ``"kismet"`` or ``"airodump"`` for the session ``session_id`` (D-564).

    A session is a Kismet session when any of its ``source_file`` rows passes
    ``prowl_collectors.is_kismet_session_file`` (D-604, BE-WR-03): a ``.kismet`` name
    (any case) that is a v2.0 capture row (kind 'kismet') or belongs to a session with
    zero run rows (a v1.1 phantom recorded as kind 'other', the ``find_kismet_phantoms``
    signature). A stray ``.kismet`` on a session WITH runs is airodump. The same
    predicate decides ``backend.queries.session_families``, so the CLI and the read
    layer cannot disagree. Read-only.
    """
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT filename, kind FROM source_file WHERE session_id = ?", (session_id,)
        ).fetchall()
        has_run = (
            con.execute(
                "SELECT 1 FROM run WHERE session_id = ? LIMIT 1", (session_id,)
            ).fetchone()
            is not None
        )
    finally:
        con.close()
    if any(prowl_collectors.is_kismet_session_file(n, k, has_run) for n, k in rows):
        return "kismet"
    return "airodump"


def find_capture_duplicate(db, sha, exclude_session_id):
    """Return the ``session_key`` of ANOTHER session holding this Kismet content hash (D-563).

    ``exclude_session_id`` is the session that holds the key being ingested (its own
    capture is never "another session's" duplicate), or -1. Returns ``None`` when the
    database or its ``source_file`` table does not exist yet, established through
    ``sqlite_master`` rather than a blind handler.
    """
    if not os.path.exists(db):
        return None
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('source_file', 'session')"
        ).fetchone()[0]
        if present < 2:
            return None
        row = con.execute(
            "SELECT s.session_key FROM source_file f JOIN session s ON s.id = f.session_id"
            " WHERE f.kind = 'kismet' AND f.sha256 = ? AND s.id != ?",
            (sha, exclude_session_id),
        ).fetchone()
        return row[0] if row else None
    finally:
        con.close()


def _kismet_phantom_lead(filename, session_key):
    """The D-592 phantom refusal's shared fact sentence; capture text escaped here."""
    return (
        f"this capture ({escape_capture(filename)}) matches session"
        f" '{escape_capture(session_key)}', ingested by an earlier PROWL that recorded the"
        " .kismet as an unrecognised file (same name and size); nothing was written."
    )


def kismet_phantom_message(filename, session_key):
    """The D-592 refusal for a capture matching a v1.1 phantom, as the CLI shows it.

    BE-WR-01: --replace is not offered. The refusal fires only when the phantom's key
    differs from this folder's key, so --replace on this folder targets a different key
    and is refused again. The remedy that works is deleting the phantom session, then
    ingesting this folder; prowl doctor lists such sessions (the same zero-run match).
    """
    key = escape_capture(session_key)
    return (
        _kismet_phantom_lead(filename, session_key)
        + f" Delete session '{key}' with Delete in the session list (PROWL snapshots the"
        " database first), then ingest this folder again; prowl doctor lists every such"
        " session."
    )


def kismet_phantom_api_message(filename, session_key):
    """The D-592 phantom refusal as the API's 409 shows it (``PhantomCaptureError``).

    BE-WR-01: the API has no replace and the uploader has no CLI, so the remedy names
    neither --replace nor a prowl command; it matches ``DuplicateCaptureError``'s own
    "delete that session in the session list and upload again".
    """
    return (
        _kismet_phantom_lead(filename, session_key)
        + " Delete that session in the session list and upload again."
    )


def check_kismet_side_schema(db):
    """D-588 (IN-03): the read-only Kismet side-schema check, refused as ``CliError``.

    Called right after ``check_schema_version`` by ``cmd_ingest`` and by
    ``backend.ingest_service.ingest_confined_folder`` (which keeps no except clause),
    so the API maps the refusal to the same 500 as the schema-version refusal.
    """
    try:
        kismet_engine.check_kismet_schema(db)
    except kismet_engine.KismetSchemaError as e:
        raise CliError(str(e)) from e


#: D-712: the environment variable naming the self-AP file, read by ``self_aps_path``. The
#: test suite points it at an empty file for every test (``tests/conftest.py``), so no
#: synthetic test reads the operator's names, and at the repository file for real ones.
SELF_APS_ENV = "PROWL_SELF_APS"
#: An ESSID is at most 32 bytes on the air (IEEE 802.11 SSID element).
SELF_AP_MAX_BYTES = 32


def self_aps_path():
    """The self-AP file to read: ``$PROWL_SELF_APS`` when set and non-empty, else
    ``self_aps.txt`` beside this file (the repository root, gitignored; R16).

    Resolved the same way as ``resolve_static_dir``'s default, from this file's real
    directory, so the console script finds it from any working directory.
    """
    env = os.environ.get(SELF_APS_ENV)
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.realpath(__file__)), "self_aps.txt")


def _read_self_aps(path):
    """Parse and validate the self-AP file; return its names in file order.

    Format (R16): UTF-8, one ESSID per line; a line starting with ``#`` and a blank (or
    whitespace-only) line are ignored; a leading byte-order mark is dropped. Lines are
    split on LF only, and one trailing CR is dropped, so a CRLF file reads the same. A
    name is NOT stripped: an ESSID may begin or end with a space. Each name is 1 to 32
    bytes of UTF-8 with no control (Cc) or format (Cf) code point.

    A malformed line raises ``CliError`` naming the file and the line NUMBER only. The
    names are the operator's own access points and are private, so no message, log line
    or output here ever carries one (T-30-13-02).
    """
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise CliError(
            f"could not read the self-AP file {escape_capture(os.path.realpath(path))}"
        ) from e
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    names = []
    for number, line in enumerate(raw.split(b"\n"), start=1):
        if line.endswith(b"\r"):
            line = line[:-1]
        try:
            text = line.decode("utf-8")
        except UnicodeDecodeError:
            raise CliError(
                f"the self-AP file {escape_capture(os.path.realpath(path))} is not valid"
                f" UTF-8 at line {int(number)}"
            ) from None
        if not text.strip() or text.startswith("#"):
            continue
        if len(line) > SELF_AP_MAX_BYTES:
            raise CliError(
                f"the self-AP file {escape_capture(os.path.realpath(path))} line"
                f" {int(number)} is longer than 32 bytes"
            )
        if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in text):
            raise CliError(
                f"the self-AP file {escape_capture(os.path.realpath(path))} line"
                f" {int(number)} holds a control or format character"
            )
        names.append(text)
    return names


def load_self_aps(db, path=None):
    """D-712: copy the operator's self-AP names into ``self_ap_allowlist``; return the
    number of rows inserted.

    ``path`` defaults to ``self_aps_path()`` (``$PROWL_SELF_APS``, else ``self_aps.txt``
    at the repository root). A missing file, or one with no names, loads nothing, is not
    an error and does not open the database. A malformed file is refused before the
    database is opened (``_read_self_aps``).

    Called by ``cmd_ingest`` and ``backend.ingest_service.ingest_confined_folder`` after
    the schema checks and any ``--replace`` snapshot, immediately before the engine call,
    so the engine's read of the allowlist table sees the names. Rows are
    added with ``INSERT OR IGNORE`` and never removed, exactly like the schema's own
    seed, so an existing database keeps every row it had.

    A database without the table (new, or an empty pre-stamp file) gets the engine's own
    ``schema.sql`` applied the way ``engine.ingest_session`` applies it, never a
    hand-written CREATE, so its table shape and ``user_version`` are the ones the engine
    alone would produce. Names are never printed or logged.
    """
    names = _read_self_aps(self_aps_path() if path is None else path)
    if not names:
        return 0
    con = sqlite3.connect(db)
    try:
        present = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'self_ap_allowlist'"
        ).fetchone()
        if present is None:
            schema_sql = os.path.join(os.path.dirname(engine.ingest.__file__), "schema.sql")
            with open(schema_sql, encoding="utf-8") as fh:
                con.executescript(fh.read())
        before = con.total_changes
        con.executemany(
            "INSERT OR IGNORE INTO self_ap_allowlist (essid) VALUES (?)",
            [(n,) for n in names],
        )
        con.commit()
        return con.total_changes - before
    finally:
        con.close()


def _cli_phantom_error(session_key, filename):
    return CliError(kismet_phantom_message(filename, session_key), session_key=session_key)


def find_capture_phantom(db, capture, exclude_session_id):
    """Read-only D-589 / D-600 pre-check: the key of a v1.1 phantom holding ``capture``.

    Runs AFTER ``find_capture_duplicate`` so an exact content match is reported as the
    sha duplicate. Returns ``None`` when the database or its tables do not exist yet.
    The engine re-checks inside its write transaction (``_write_rows``).
    """
    if not os.path.exists(db):
        return None
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('source_file', 'session')"
        ).fetchone()[0]
        if present < 2:
            return None
        return kismet_engine.find_kismet_phantom(
            con, capture.filename, capture.size, exclude_session_id
        )
    finally:
        con.close()


SNAPSHOT_SUFFIX = ".prowl-bak-"
SNAPSHOT_ATTEMPTS = 5
_SNAPSHOT_STAMP = r"(\d{8}T\d{6})(?:\.(\d{6}))?Z"


def _snapshot_regex(db_path):
    """Anchored matcher for this database's snapshot names; never a glob (T-17-11)."""
    base = os.path.basename(db_path) + SNAPSHOT_SUFFIX
    return re.compile("^" + re.escape(base) + _SNAPSHOT_STAMP + "$")


def _snapshot_time(match):
    """Sort key for a snapshot name: the UTC instant its stamp encodes."""
    whole = dt.datetime.strptime(match.group(1) + "+0000", "%Y%m%dT%H%M%S%z")
    return whole.replace(microsecond=int(match.group(2) or 0))


def list_snapshots(db_path):
    """Full paths of ``db_path``'s PROWL snapshots, newest first (D-408)."""
    directory = os.path.dirname(os.path.abspath(db_path))
    pattern = _snapshot_regex(db_path)
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return []
    found = []
    for entry in names:
        match = pattern.match(entry)
        if match:
            found.append((_snapshot_time(match), entry))
    found.sort(reverse=True)
    return [os.path.join(directory, entry) for _when, entry in found]


def prune_snapshots(db_path, keep):
    """Remove all but the newest ``keep`` snapshots and their sidecars (D-408).

    Returns the removed snapshot paths. Only names matching the anchored pattern are
    ever touched. Other ``OSError`` propagates; the caller decides what it means.
    """
    removed = []
    for path in list_snapshots(db_path)[keep:]:
        for suffix in ("", "-wal", "-shm", "-journal"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path + suffix)
        removed.append(path)
    return removed


def backup_database(db_path):
    """Snapshot ``db_path`` beside itself and return the snapshot's path (CR-03).

    Returns ``None`` when ``db_path`` does not exist -- a first ingest has nothing
    to snapshot, and returning ``None`` rather than raising is what lets the caller
    take the backup unconditionally on the ``--replace`` branch.

    The snapshot name is ``f"{db_path}.prowl-bak-{stamp}"`` with ``stamp`` a UTC
    ``%Y%m%dT%H%M%S.%fZ`` (sub-second). The name is RESERVED with ``O_CREAT | O_EXCL``
    before SQLite writes into it and retried on a clash, so two snapshots taken in
    one instant are two files: with second-precision names a same-second pre-restore
    snapshot silently overwrote the very snapshot about to be restored (research
    Pitfall 4). It lives in the SAME directory as the database on purpose:
    ``restore_database``'s ``os.replace`` is atomic only within one filesystem, and
    a snapshot in ``/tmp`` or under ``$TMPDIR`` could easily be on another.

    **Why SQLite's own online-backup API and not ``shutil.copy2``.** Two reasons,
    and the second is what makes this a safety control rather than a convenience:

    1. ``Connection.backup`` produces a transactionally consistent snapshot. It
       copies pages under a read transaction, so it cannot capture a half-written
       page or miss a rollback journal the way a byte copy of a live database can.
    2. It RAISES ``sqlite3.Error`` on a source that is unreadable or is not a
       database. ``main``'s CR-02 boundary then reports that as a structural
       failure with the cause named, BEFORE ``replace_session`` deletes anything. A
       byte copy would happily snapshot a corrupt file and report success, so the
       operator would be handed a worthless undo for a delete that then failed --
       which is the CR-03 harm with an extra step, not a fix for it.

    On any failure the reserved name and its sidecars are removed before the
    original exception is re-raised, so a failed snapshot never becomes ``--latest``
    or counts toward SNAPSHOTS_KEPT (WR-04).

    The snapshot is kept; prune_snapshots keeps the newest limits.SNAPSHOTS_KEPT (D-408).
    See the comment at the call site.
    """
    if not os.path.exists(db_path):
        return None
    # `dt.UTC`, not `dt.timezone.utc`: ruff's UP017 is active in this repo and
    # rejects the longer spelling. They are the same object on this project's
    # Python 3.11+ floor.
    for _attempt in range(SNAPSHOT_ATTEMPTS):
        stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S.%fZ")
        backup_path = f"{db_path}{SNAPSHOT_SUFFIX}{stamp}"
        try:
            fd = os.open(backup_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        os.close(fd)
        break
    else:
        raise CliError(
            f"could not reserve a unique snapshot name beside {os.path.realpath(db_path)!r}"
        )
    try:
        source = sqlite3.connect(db_path)
        try:
            destination = sqlite3.connect(backup_path)
            try:
                source.backup(destination)
            finally:
                destination.close()
        finally:
            source.close()
    except BaseException:
        # WR-04: a failed snapshot must not stay behind as a 0-byte "newest"
        # snapshot. OSError is suppressed so a cleanup failure never replaces
        # the original exception.
        for suffix in ("", "-journal", "-wal", "-shm"):
            with contextlib.suppress(OSError):
                os.unlink(backup_path + suffix)
        raise
    return backup_path


def restore_database(backup_path, db_path):
    """Move ``backup_path`` back over ``db_path``, then clear stale sidecars (CR-03, W1).

    Three steps, not one. A bare ``os.replace`` is under-specified against two real
    conditions, and both of them turn the recovery path into a new defect:

    1. ``os.replace(backup_path, db_path)`` is wrapped, because it really can fail
       -- a read-only directory, a snapshot that ended up on a different
       filesystem, a full disk. An uncaught ``OSError`` here exits 1, which is
       ``EXIT_DATA_QUALITY``, **re-opening CR-02 on the recovery path itself**. It
       is re-raised as ``CliError`` naming both realpaths and the manual remedy,
       because a failed restore is the single most urgent thing this program can
       tell an operator and it must not arrive as a stack trace.
    2. After a successful replace, any ``-journal`` / ``-wal`` / ``-shm`` sidecar
       belonging to ``db_path`` is unlinked. The failed ``ingest_session`` never
       closes its connection on exception -- ``engine/ingest.py:96`` opens it with
       no ``finally`` -- and the raised exception keeps that frame alive through
       ``__traceback__``, so a rollback journal describing the LIVE database can
       still be on disk at the moment ``os.replace`` swaps the inode underneath it.
       Left there, it is a ``<db>-journal`` sitting beside a restored database it
       does not describe, which SQLite may try to replay if the process is then
       killed. Unlinking is correct because the restored file is a complete,
       transactionally consistent snapshot: by construction there is nothing for a
       journal to roll back. The unlink happens AFTER the replace for the same
       reason -- a stale hot journal beside the restored inode is the hazard, not
       one beside the file being discarded. The ``-wal`` / ``-shm`` unlinks are
       LIVE: ``backend/db.py``'s ``set_wal`` issues ``PRAGMA journal_mode=WAL`` at
       server startup, and the mode is a persistent property of the database FILE,
       so once the API has opened a database every later connection to it is a WAL
       connection -- INCLUDING the frozen engine's own ``sqlite3.connect``, which
       is how the engine participates without an engine edit. Restoring a snapshot
       over such a database without removing the sidecars would leave a stale
       write-ahead log beside a restored main file it does not describe. Written
       in Phase 02, when this project set WAL nowhere and the two unlinks were
       deliberate no-ops kept "so that a future WAL switch does not silently
       reopen the hole"; that switch is Phase 03, and this paragraph is its half
       of the bargain.
    3. ``os.replace`` is atomic within one filesystem, which is why
       ``backup_database`` puts the snapshot beside the database rather than in a
       temporary directory. Note also that a restore CONSUMES the snapshot: after
       this returns there is no backup left, and that is correct, because the
       database is once again exactly the pre-replace state the snapshot held.
    """
    try:
        os.replace(backup_path, db_path)
    except OSError as e:
        raise CliError(
            "FAILED to restore the pre-replace snapshot"
            f" {os.path.realpath(backup_path)!r} over"
            f" {os.path.realpath(db_path)!r}: {e}. The snapshot is intact and is"
            " the database as it was before --replace deleted anything, so move it"
            " back by hand -- mv"
            f" {os.path.realpath(backup_path)!r} {os.path.realpath(db_path)!r} --"
            " before running anything else against that database"
        ) from e
    for suffix in ("-journal", "-wal", "-shm"):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{db_path}{suffix}")


# D-24: children first, so every FOREIGN KEY reference is gone before its parent
# row is. A module-level LITERAL tuple, which is the only reason `replace_session`
# may interpolate these names into its SQL (T-02-16).
DELETE_ORDER = (
    "sighting",
    "probe",
    "client_session",
    "ap_session",
    "source_file",
    "gps_fix",
    "run",
)


def delete_session_rows(db_path, session_ids, *, before=None, inside=None, verb="replace"):
    """Delete one or more sessions and everything that references them, in one transaction (D-24).

    The shared body behind ``prowl ingest --replace`` (via ``replace_session``) and the
    API delete (D-398): there is exactly one delete list.

    This is the highest-consequence code path in the phase, so three traps, in order:

    1. ``PRAGMA foreign_keys`` is PER-CONNECTION, defaults to OFF, and is a silent
       NO-OP inside a transaction. The PRAGMA at the head of ``engine/schema.sql``
       applied to the engine's connection, not to this one -- measured: a fresh
       ``sqlite3.connect()`` reports 0. It is therefore issued immediately after
       ``connect()`` and BEFORE ``with con:`` opens the transaction. With it ON, a
       parent-first delete raises ``IntegrityError: FOREIGN KEY constraint failed``,
       so ``DELETE_ORDER`` is *enforced* rather than merely intended; with it OFF the
       wrong order succeeds and silently orphans every dependent row.
    2. The table names are interpolated into the SQL string. That is safe ONLY
       because ``DELETE_ORDER`` is a module-level literal tuple never built from
       input -- the same single permitted category as the table list in
       ``tests/test_guardrails.py``. ``session_id`` is a BOUND parameter, and
       T-01-01's parameterisation rule still applies to every value (T-02-16).
    3. (07.1, RESEARCH Pitfall 3) The beacon side-tables reference ``session(id)``
       too, and ``beacon_file`` also references ``source_file(id)``. Under FK=ON
       their rows must go FIRST or the engine deletes raise ``IntegrityError`` --
       outside the CR-02 wrapper. Without the FK they would be orphaned instead,
       and because ``session.id`` is an ``INTEGER PRIMARY KEY`` without
       AUTOINCREMENT a later ingest can REUSE the id and silently adopt them. Their
       names live in ``prowl_beacons.DELETE_ORDER`` (a literal tuple, the same
       T-02-16 category as trap 2), NOT in ``DELETE_ORDER`` here: that one is
       census-pinned to ``engine/schema.sql``'s session-scoped tables
       (``test_delete_order_covers_every_session_scoped_table``). ``ensure_schema``
       runs first, in its own committed step before the delete transaction
       (07.1 CR-01), so a pre-7.1 database gets the tables (and the delete is a
       no-op), and an unknown ``beacon_schema`` version refuses the replace before
       any row is deleted.

    Every DELETE runs inside one ``with con:`` block, so an interruption rolls back
    rather than leaving half a session behind. **That is the wrong atomicity
    boundary for the operation ``--replace`` actually performs, and CR-03 was
    measured on exactly that gap.** Intra-delete atomicity guarantees only that the
    delete is all-or-nothing; it says nothing about the window between a COMMITTED
    delete and the re-ingest that was supposed to justify it. The reviewer's
    reproduction went ``session`` 1 -> 0 with the delete committed and
    ``ingest_session`` raising afterwards. The boundary that covers the real
    operation is ``cmd_ingest``'s ``backup_database`` / ``try: ... finally:
    restore_database`` pair, and the phrase "there is no undo" -- which used to open
    this docstring -- is no longer true because of it. This function is still
    irreversible on its own; the caller is what makes the operation reversible.

    The trailing sweep is required because no ``REFERENCES`` clause in the schema
    declares ``ON DELETE CASCADE`` and ``ap`` / ``client`` are cross-session identity
    tables keyed by BSSID / MAC. It is a ``NOT IN (SELECT ...)`` predicate, never an
    unconditional ``DELETE FROM ap`` -- that would take rows other sessions still
    need (T-02-06). Leaving orphans instead would permanently inflate the four
    DB-wide vendor figures from D-20. Dropping and rebuilding the database is
    explicitly rejected: it destroys every other session in order to replace one.
    

    4. (D-410) ``PRAGMA secure_delete = ON`` is issued per connection, so freed pages
       are zeroed in the live database file. Kept snapshots and WAL frames that have
       not yet been checkpointed still hold the old bytes, so nothing here claims
       erasure.

    The session ids are bound as ONE JSON array through ``json_each(?)``, never as an
    ``IN (?, ?, ...)`` list built from a length, which the SQL census reports as
    dynamic SQL. Every id is coerced with ``int()`` first.

    The surviving ``ap`` / ``client`` first/last-seen are recomputed ONLY for the
    BSSIDs and MACs the deleted sessions held (D-399, research Pitfall 1), captured
    inside the transaction before the deletes. The engine widens ``ap`` across
    increments while ``ap_session`` keeps the last increment only, so a blanket
    recompute would rewrite rows no deleted session touched. A recomputed value is the
    best available from the surviving per-session rows.

    ``BEGIN IMMEDIATE`` is the first statement of the transaction (revision 1):
    Python's sqlite3 opens a deferred transaction only at the first DML, so without
    it the affected-key capture and any caller check would run outside the
    transaction. Holding the write lock from the start means a terminal
    ``prowl ingest --replace --force``, which ``backend.db.INGEST_LOCK`` cannot see,
    either finishes before this delete starts or waits behind it. ``before(con)`` runs
    right after it, so a caller can re-verify what it is about to delete inside that
    same transaction; a raise from it rolls back with nothing deleted.

    ``inside(con)`` is called LAST, inside the same ``with con:``, so a raise rolls the
    whole delete back (D-411). Callers create their own tables BEFORE calling; never
    DDL inside the callback.

    ``verb`` changes only the wording of the beacon-schema refusal: ``replace`` keeps
    the pinned ``cannot replace:`` prefix, the API passes ``delete``.
    """
    ids = json.dumps(sorted({int(i) for i in session_ids}))
    if ids == "[]":
        raise CliError("cannot delete: no session ids")
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys = ON")  # before the transaction; see trap 1
        con.execute("PRAGMA secure_delete = ON")  # trap 4
        # CR-01: the side schema is created in its OWN committed step, BEFORE the
        # delete transaction opens. ensure_schema is atomic on its own (all DDL and
        # the version stamp commit or roll back together), so a later raise inside
        # the delete transaction rolls back only the DELETEs and can never strand an
        # empty beacon_schema behind it.
        try:
            prowl_beacons.ensure_schema(con)
        except prowl_beacons.BeaconSchemaError as e:
            # Narrow and named: the one refusal ensure_schema exists to make. It
            # rolled its own unit back, and no DELETE has run yet.
            raise CliError(f"cannot {verb}: {e}") from e
        if con.in_transaction:
            con.commit()
        with con:
            con.execute("BEGIN IMMEDIATE")
            if before is not None:
                before(con)
            bssids = json.dumps(
                [
                    r[0]
                    for r in con.execute(
                        "SELECT DISTINCT bssid FROM ap_session"
                        " WHERE session_id IN (SELECT value FROM json_each(?))",
                        (ids,),
                    )
                ]
            )
            macs = json.dumps(
                [
                    r[0]
                    for r in con.execute(
                        "SELECT DISTINCT mac FROM client_session"
                        " WHERE session_id IN (SELECT value FROM json_each(?))",
                        (ids,),
                    )
                ]
            )
            # Trap 3: side rows first, before any engine row they reference.
            for table in prowl_beacons.DELETE_ORDER:
                con.execute(
                    f"DELETE FROM {table} WHERE session_id IN (SELECT value FROM json_each(?))",
                    (ids,),
                )
            # 21 RESEARCH Pitfall 5: no ensure_schema and no backfill on the delete path,
            # so a refused delete leaves counts exactly as before. Pitfall 6: child row
            # first, so a reused session id never adopts an orphan setup row.
            if con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session_setup'"
            ).fetchone()[0]:
                for table in capture_setup.DELETE_ORDER:
                    con.execute(
                        f"DELETE FROM {table} WHERE session_id IN (SELECT value FROM json_each(?))",
                        (ids,),
                    )
            # 26-03: the cross-check side rows, child first, guarded like the setup row so the
            # delete path never creates a table (T-26-11). crosscheck.DELETE_ORDER is a literal
            # tuple, never cli.DELETE_ORDER (census-pinned to the engine schema).
            if con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
                " AND name = 'position_check_summary'"
            ).fetchone()[0]:
                for table in crosscheck.DELETE_ORDER:
                    if not con.execute(
                        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (table,),
                    ).fetchone()[0]:
                        continue
                    con.execute(
                        f"DELETE FROM {table} WHERE session_id IN (SELECT value FROM json_each(?))",
                        (ids,),
                    )
            # 23-05: Kismet side rows go before the engine rows they reference (foreign_keys
            # ON). Guarded by sqlite_master so an airodump-only database never grows a
            # kismet_* table: no DDL on the delete path. Each table is probed separately
            # because a v2 side schema predates kismet_alert, and the delete path never
            # creates or migrates a table (RESEARCH Pitfall 1).
            if con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'kismet_capture'"
            ).fetchone()[0]:
                for table in kismet_engine.DELETE_ORDER:
                    if not con.execute(
                        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?",
                        (table,),
                    ).fetchone()[0]:
                        continue
                    con.execute(
                        f"DELETE FROM {table} WHERE session_id IN (SELECT value FROM json_each(?))",
                        (ids,),
                    )
            for table in DELETE_ORDER:
                con.execute(
                    f"DELETE FROM {table} WHERE session_id IN (SELECT value FROM json_each(?))",
                    (ids,),
                )
            con.execute("DELETE FROM session WHERE id IN (SELECT value FROM json_each(?))", (ids,))
            con.execute("DELETE FROM ap WHERE bssid NOT IN (SELECT bssid FROM ap_session)")
            con.execute("DELETE FROM client WHERE mac NOT IN (SELECT mac FROM client_session)")
            con.execute(
                "UPDATE ap SET"
                " first_seen_utc = (SELECT min(s.first_seen_utc) FROM ap_session s"
                " WHERE s.bssid = ap.bssid),"
                " last_seen_utc = (SELECT max(s.last_seen_utc) FROM ap_session s"
                " WHERE s.bssid = ap.bssid)"
                " WHERE bssid IN (SELECT value FROM json_each(?))",
                (bssids,),
            )
            con.execute(
                "UPDATE client SET"
                " first_seen_utc = (SELECT min(s.first_seen_utc) FROM client_session s"
                " WHERE s.mac = client.mac),"
                " last_seen_utc = (SELECT max(s.last_seen_utc) FROM client_session s"
                " WHERE s.mac = client.mac)"
                " WHERE mac IN (SELECT value FROM json_each(?))",
                (macs,),
            )
            if inside is not None:
                inside(con)
    finally:
        con.close()


def replace_session(db_path, session_id):
    """The ``--replace`` delete: one session through the shared body (D-398).

    See ``delete_session_rows``.
    """
    delete_session_rows(db_path, [session_id])


# D-20 / D-28: the six `ingest_session` keys that are DB-wide and must never be
# printed or serialised as though they belonged to the session just ingested.
# Everything else `ingest_session` returns is session-scoped; EVERY key
# `interpolate_positions` returns is DB-wide, without exception.
DB_WIDE_INGEST_KEYS = (
    "locally_admin_aps",
    "top_vendors",
    "vendor_resolved",
    "vendor_locally_admin",
    "vendor_unresolved",
    "vendor_total",
)


def count_track_sessions(db):
    """Count ``session`` rows with ``has_track = 1`` in an existing database.

    Returns 0 when the file does not exist or carries no ``session`` table yet --
    checked by querying ``sqlite_master`` rather than by catching whatever sqlite3
    happens to raise, because a blind handler here would also swallow a genuinely
    corrupt database (and ruff's ``BLE001`` would reject it anyway).
    """
    if not os.path.exists(db):
        return 0
    con = sqlite3.connect(db)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
        if not present:
            return 0
        return con.execute("SELECT count(*) FROM session WHERE has_track = 1").fetchone()[0]
    finally:
        con.close()


def session_position_counts(db, session_key):
    """Re-query THIS session's positioning tiers with the CLI's own connection (D-28).

    ``interpolate_positions`` is DB-wide -- it walks every ``has_track = 1`` session
    and its final queries carry no ``session_id`` filter -- so its ``track`` /
    ``interp`` / ``none`` figures are totals, not this session's. Measured: adding a
    second session moves the DB-wide ``sightings`` and ``ap_estimates`` totals
    while ref-drive's own figures do not move. Printing one as the other is
    T-02-15, and this project's core value is that a positioning number never
    misleads.

    Percentages use the engine's own rounding (``round(100*x/n, 1) if n else 0.0``)
    so a reader never sees two different roundings of one quantity, and ``SUM()``
    gets the ``or 0`` guard because it returns ``None`` over zero rows in SQLite.
    """
    con = sqlite3.connect(db)
    try:
        row = con.execute(
            "SELECT id, has_track FROM session WHERE session_key = ?", (session_key,)
        ).fetchone()
        if row is None:
            raise CliError(
                f"session '{escape_capture(session_key)}' is absent from "
                f"{os.path.realpath(db)!r} after ingest",
                session_key=session_key,
            )
        sid, has_track = row
        tot = con.execute(
            "SELECT count(*), sum(pos_source = 'track'), sum(pos_source = 'interp'),"
            " sum(pos_source = 'none'), sum(pos_source = 'native') FROM sighting"
            " WHERE session_id = ?",
            (sid,),
        ).fetchone()
    finally:
        con.close()
    n = tot[0] or 0
    track, interp, none_rows = tot[1] or 0, tot[2] or 0, tot[3] or 0
    native = tot[4] or 0
    return {
        "session_id": sid,
        "has_track": bool(has_track),
        "track": track,
        "interp": interp,
        "none": none_rows,
        "pct_interp": round(100 * interp / n, 1) if n else 0.0,
        "pct_none": round(100 * none_rows / n, 1) if n else 0.0,
        # WR-05: a Kismet session's sightings are all pos_source = 'native'; without
        # this tier the four tiers do not sum to the sightings.
        "native": native,
        "pct_native": round(100 * native / n, 1) if n else 0.0,
    }


def database_native_totals(db):
    """``(native, pct_native)`` over every sighting row in the database (read-only).

    The engine's DB-wide interpolate stats (frozen) count track/interp/none only, and its
    ``sightings`` figure is ``count(*)`` over the whole sighting table, native rows
    included, so the percentage here uses that same denominator.
    """
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        native, total = con.execute(
            "SELECT sum(pos_source = 'native'), count(*) FROM sighting"
        ).fetchone()
    finally:
        con.close()
    native = native or 0
    return native, round(100 * native / total, 1) if total else 0.0


def split_scopes(ingest_stats, interp_stats, native_totals=None):
    """Split the engine's returns into the session block and the DB-totals block.

    The DB-wide ``interpolate_positions`` dict is flattened into ``db_totals`` whole;
    its keys are unique against ``DB_WIDE_INGEST_KEYS``, so nothing is shadowed.

    ``native_totals`` is ``database_native_totals``' ``(native, pct_native)`` pair, or
    None. BE-WR-05: this is the ONE place the DB-wide native tier joins ``db_totals``,
    so ``cmd_ingest`` and ``backend.schemas.ingest_report`` report the same tiers. On a
    mixed database the three engine tiers do not add up to the sightings figure; the
    native tier is added only when interpolation ran and it is non-zero, so an
    airodump-only report and payload stay byte-identical (24-04).
    """
    session = {k: v for k, v in ingest_stats.items() if k not in DB_WIDE_INGEST_KEYS}
    db_totals = {k: ingest_stats[k] for k in DB_WIDE_INGEST_KEYS if k in ingest_stats}
    if interp_stats:
        db_totals.update(interp_stats)
        if native_totals and native_totals[0]:
            db_totals["native"] = native_totals[0]
            db_totals["pct_native"] = native_totals[1]
    return session, db_totals


# 07.1 D-134: `format_report`'s `beacons` default. A sentinel rather than None,
# because None is a real value meaning "the parse did not complete" and gets its own
# line; only a caller that passes nothing gets the pre-7.1 report byte for byte.
_NO_BEACONS = object()

# Phase 13 (D-134 style): `format_report`'s `served` default. A sentinel, so a caller that
# passes nothing gets the pre-13 report byte for byte; the served figures are the read
# layer's, never the engine's, and the engine rows are only relabelled when they appear.
_NO_SERVED = object()


def served_counts(db, session_id):
    """What the read layer serves for a session: the ONE source of the CLI/API served figures.

    ``{"aps", "placeholder_aps", "placeholder_stations"}`` from
    ``backend.queries.session_counts``, so ``prowl ingest``, ``--json`` and
    ``POST /ingest`` agree with every other surface. Counts only (T-01-04 / AR-02).
    The import is function-local because ``backend.queries`` imports this module at
    module level (the ``cmd_serve`` precedent).
    """
    from backend import queries

    c = queries.session_counts(db, session_id)
    return {
        "aps": c["aps"],
        "placeholder_aps": c["placeholder_aps"],
        "placeholder_stations": c["placeholder_stations"],
    }


def format_beacon_line(beacons):
    """The one ``beacons:`` report line, shared by ``prowl ingest`` and backfill.

    ``beacons`` is the ``parse_session_beacons`` counts dict (D-134), or None when the
    parse did not complete. Counts only, never an identifier (T-07.1-07).
    """
    if beacons is None:
        return " beacons: not parsed (see warnings)"
    return (
        f" beacons: parsed {beacons['parsed']}  plausible {beacons['plausible']}"
        f"  implausible {beacons['implausible']}  no beacon {beacons['no_beacon']}"
        f"  2+ samples {beacons['multi_sample']}"
    )


# Phase 23 (D-134 style): `format_report`'s `kismet` default. A sentinel, so a caller that
# passes nothing gets the airodump report byte for byte; a Kismet session passes its block.
_NO_KISMET = object()

_KISMET_DEST_ORDER = {"ap": 0, "client": 1, "remainder": 2}


def ingest_kismet_session(db, capture, folder, name, tz_offset_min, *, phantom_error=None):
    """Write a read Kismet capture to ``db``; the one PROWL-connection owner for it.

    Keeps engine/kismet.py's connect census true (RESEARCH Open Question 1 option a):
    the engine opens no read-write PROWL connection. Since 2026-10-17 it has two connect
    sites, open_readonly for the capture and check_kismet_schema for the read-only
    PROWL side-schema check (D-588). Called by cmd_ingest and ingest_confined_folder only.

    D-589: when the engine's in-transaction phantom re-check refuses (already rolled
    back), ``phantom_error(session_key, filename)`` builds the caller's exception: a
    ``CliError`` with the D-592 message by default, ``PhantomCaptureError`` (409) from
    the API, which keeps ``backend/ingest_service.py`` free of except clauses.
    """
    build = phantom_error if phantom_error is not None else _cli_phantom_error
    con = sqlite3.connect(db)
    try:
        return kismet_engine.write_capture(
            con, capture, folder, name, tz_offset_min=tz_offset_min
        )
    except kismet_engine.KismetPhantomDuplicateError as e:
        raise build(e.session_key, e.filename) from e
    finally:
        con.close()


def kismet_capture_warnings(capture):
    """One data-quality warning per warn-true Kismet type row (D-567); none for D-558 rows.

    The type label is capture text and is escaped here, at its source.
    """
    out = []
    for t in capture.type_counts:
        reason = t["reason"]
        if reason not in kismet_engine._WARN_REASONS:
            continue
        out.append(
            f"{t['devices']} Kismet device(s) of type '{escape_capture(str(t['kismet_type']))}'"
            f" were not ingested ({reason}); review PROWL's Kismet type table for this capture"
        )
    return out


def kismet_report_block(capture, stats):
    """The D-556 / D-557 / D-560 disclosure for a Kismet session, as the KismetBlock dict.

    ``capture`` is the ``engine.kismet.KismetCapture``; ``stats`` the dict
    ``write_capture`` returned. Every capture-derived label (the Kismet type and the
    version) passes through ``escape_capture`` here, once, so the human report, the
    ``--json`` block and the API block all carry the escaped text (KIS-10). Counts and
    labels only: no MAC, ESSID or coordinate.
    """
    rows = []
    for t in capture.type_counts:
        reason = t["reason"]
        rows.append(
            {
                "kismet_type": escape_capture(str(t["kismet_type"])),
                "destination": t["destination"],
                "reason": reason,
                "warn": reason in kismet_engine._WARN_REASONS,
                "devices": t["devices"],
                "located": t["located"],
                "packets": t["packets"],
            }
        )
    rows.sort(key=lambda r: (_KISMET_DEST_ORDER[r["destination"]], r["kismet_type"]))
    not_ingested = sum(r["devices"] for r in rows if r["destination"] == "remainder")
    located_clients = sum(r["located"] for r in rows if r["destination"] == "client")
    located_aps = stats["ap_estimates"]
    ingested = stats["aps"] + stats["clients"]
    sightings_ap = sum(1 for x in capture.sightings if x[0] == "ap")
    sightings_client = sum(1 for x in capture.sightings if x[0] == "client")
    return {
        "kismet_version": escape_capture(str(capture.kismet_version)),
        "db_version": capture.db_version,
        "devices": capture.device_total,
        "aps": stats["aps"],
        "clients": stats["clients"],
        "not_ingested": not_ingested,
        "located_aps": located_aps,
        "located_clients": located_clients,
        # not located = ingested devices (APs + clients) minus those with a peak position
        "not_located": ingested - located_aps - located_clients,
        "sightings": len(capture.sightings),
        "sightings_ap": sightings_ap,
        "sightings_client": sightings_client,
        "sightings_unlocated_devices": capture.sightings_unlocated_devices,
        "packets": capture.packets_total,
        "packets_not_ingested": capture.packets_total - len(capture.sightings),
        "packets_no_device": capture.packets_no_device,
        "macs_no_device": capture.macs_no_device,
        "packets_zero_mac": capture.packets_zero_mac,
        "packets_no_position": capture.packets_no_position,
        "types": rows,
        "interpolation": "not_run",
        "beacons": "not_applicable",
    }


def _short_type(label):
    """Drop a leading "Wi-Fi " for the human line only; applied after escaping."""
    return label.removeprefix("Wi-Fi ")


def format_kismet_lines(block):
    """The human Kismet disclosure lines for a KismetBlock dict (D-557 / D-560)."""
    remainder = [r for r in block["types"] if r["destination"] == "remainder"]
    lines = [
        (
            f" KISMET {block['kismet_version']} (db v{block['db_version']}):"
            f" {block['devices']:,} devices"
        ),
        (
            f" ingested: {block['aps']:,} APs ({block['located_aps']:,} located),"
            f" {block['clients']:,} clients ({block['located_clients']:,} located);"
            " not-located devices get no device position"
        ),
    ]
    parts = [
        f"{r['devices']:,} {_short_type(r['kismet_type'])} ({r['reason']})"
        for r in remainder
    ]
    lines.append(
        f" not ingested: {', '.join(parts) or 'none'};"
        f" {block['aps']:,} APs + {block['clients']:,} clients"
        f" + {block['not_ingested']:,} not ingested = {block['devices']:,} devices"
    )
    pparts = [
        f"{r['packets']:,} {_short_type(r['kismet_type'])}"
        for r in remainder
        if r["packets"] > 0
    ]
    pparts.append(
        f"{block['packets_no_device']:,} from {block['macs_no_device']:,}"
        " addresses with no device record"
    )
    pparts.append(f"{block['packets_zero_mac']:,} from the all-zero address")
    if block["packets_no_position"]:
        pparts.append(f"{block['packets_no_position']:,} without a valid position")
    lines.append(
        f" packets: {block['sightings']:,} native sightings;"
        f" {block['packets_not_ingested']:,} not ingested ({', '.join(pparts)})"
    )
    lines.append(" interpolation not run: Kismet positions are native")
    lines.append(" beacons: not parsed (a Kismet capture has no .cap or netxml)")
    return lines


def format_report(
    session_key,
    session,
    db_totals,
    thresholds,
    interpolated,
    *,
    beacons=_NO_BEACONS,
    served=_NO_SERVED,
    kismet=_NO_KISMET,
):
    """Render the two-block human report (D-20, D-34).

    ``beacons`` (07.1 D-134) is the ``parse_session_beacons`` counts dict, or None
    when that parse did not complete; either way one line closes the session block.
    It carries counts only, so T-01-04 / AR-02 below still hold.

    Labels and ``:.1f`` figures are adapted from the frozen ``__main__`` blocks in
    ``engine/ingest.py`` and ``engine/interpolate.py`` so the numbers stay
    recognisable against the validated baseline; their dense one-liner formatting is
    not. The report prints no ESSID, MAC or coordinate -- counts and totals only.
    That is precisely the property on which Phase 1 accepted T-01-04 / AR-02, so
    adding an identifier here would re-open it.
    """
    th = (
        f"thresholds in effect: --max-gap {thresholds['max_gap']}"
        f"  --max-implied-mph {thresholds['max_implied_mph']}"
        f"  --straight {thresholds['straight']}"
    )
    out = [f"SESSION {escape_capture(session_key)}", ""]
    # D-30: the thresholds are not persisted this phase, so the report is the only
    # provenance the operator gets for what gates produced these numbers.
    out.append(th)
    out.append("")
    out.append("--- This session ---")
    out.append(f" runs: {session['runs']} stub: {session['stub_runs']}")
    out.append(
        f" files: {session['files']} verified {session['files_verified']}"
        f" mismatch {session['files_mismatch']}"
    )
    out.append(f" gps fixes: {session['gps_fixes']}")
    has_served = served is not _NO_SERVED
    # Phase 13: with served figures present the engine's own figures are labelled as
    # engine rows (the engine counts the null-BSSID pseudo-AP), and the served count
    # follows the security line.
    eng = " (engine rows)" if has_served else ""
    out.append(
        f" APs{eng}: {session['aps']} self: {session['self_aps']}"
        f" hidden: {session['hidden_aps']}"
    )
    out.append(f" security{eng}: {session['security']}")
    if has_served:
        line = f" networks shown: {served['aps']}"
        if served["placeholder_aps"] > 0:
            n, m = served["placeholder_aps"], served["placeholder_stations"]
            line += (
                f" ({n} null-BSSID {'pseudo-AP' if n == 1 else 'pseudo-APs'} excluded"
                f" · {m} {'station' if m == 1 else 'stations'} kept as clients)"
            )
        out.append(line)
    out.append(
        f" clients: {session['clients']} randomized: {session['randomized_clients']}"
        f" probes: {session['clients_with_probes']}"
    )
    native = session.get("native", 0)
    if kismet is not _NO_KISMET:
        # WR-05: a Kismet session positions every sighting natively, never from a track.
        out.append(
            f" sightings: {session['sightings']} positioned (native) {native}"
            f" ({session.get('pct_native', 0.0):.1f}%)"
        )
    else:
        out.append(
            f" sightings: {session['sightings']} positioned {session['positioned_track']}"
            f" ({session['pct_track']:.1f}%)"
        )
    tiers = (
        f" this session's sightings: track {session['track']}"
        f" ({session['pct_track']:.1f}%)  interp {session['interp']}"
        f" ({session['pct_interp']:.1f}%)  none {session['none']}"
        f" ({session['pct_none']:.1f}%)"
    )
    if kismet is not _NO_KISMET:
        tiers += f"  native {native} ({session.get('pct_native', 0.0):.1f}%)"
    out.append(tiers)
    out.append(f" AP position estimates: {session['ap_estimates']}")
    has_kismet = kismet is not _NO_KISMET
    if has_kismet:
        # Phase 23: the Kismet disclosure replaces the beacon line (no .cap/netxml).
        out.extend(format_kismet_lines(kismet))
    elif beacons is not _NO_BEACONS:
        out.append(format_beacon_line(beacons))
    out.append("")
    out.append("--- Database totals (every session in this database) ---")
    out.append(f" localadmin APs: {db_totals['locally_admin_aps']}")
    out.append(f" top AP vendors: {db_totals['top_vendors']}")
    out.append(
        f" AP vendor coverage: {db_totals['vendor_resolved']} resolved,"
        f" {db_totals['vendor_locally_admin']} locally-admin,"
        f" {db_totals['vendor_unresolved']} unresolved of {db_totals['vendor_total']}"
        f"{' engine rows' if has_served else ''}"
    )
    if interpolated:
        out.append(
            f" gaps: {db_totals['gaps']} total, {db_totals['gaps_used']} interpolated,"
            f" skipped: {db_totals['skipped_len']} too-long /"
            f" {db_totals['skipped_speed']} gps-jump /"
            f" {db_totals['skipped_twisty']} too-twisty"
        )
        out.append(f" sightings upgraded none->interp: {db_totals['upgraded']}")
        out.append(
            f" sightings now: {db_totals['sightings']}"
            f"  track {db_totals['track']} ({db_totals['pct_track']:.1f}%)"
            f"  interp {db_totals['interp']} ({db_totals['pct_interp']:.1f}%)"
            f"  none {db_totals['none']} ({db_totals['pct_none']:.1f}%)"
            + (
                f"  native {db_totals['native']} ({db_totals['pct_native']:.1f}%)"
                if db_totals.get("native", 0) > 0
                else ""
            )
        )
        out.append(
            f" interp error radius (m): min {db_totals['err_min_m']}"
            f" avg {db_totals['err_avg_m']} max {db_totals['err_max_m']}"
        )
        out.append(
            f" AP estimates: {db_totals['ap_estimates']}"
            f" (track {db_totals['ap_estimates_track']},"
            f" interp-only {db_totals['ap_estimates_interp']})"
        )
    elif not has_kismet:
        # The block's shape does not change with the flag; the figures are simply
        # absent and the reason is stated, so the report stays easy to read and easy
        # to test either way.
        out.append(" interpolation skipped (--no-interpolate)")
    return "\n".join(out)


NO_FIX_TRACK_WARNING = (
    "GPS track file has no position fixes -- the receiver never got a lock, so"
    " nothing can be positioned from the track"
)


def data_quality_warnings(ingest_stats, has_track):
    """The five facts the engine exists to record, per D-35.

    None of them is a structural failure: a capture with a real mid-drive GPS
    dropout is still a session worth reviewing, and in every case the session lands
    in the database -- that is what makes a bad capture diagnosable. ``--strict``
    promotes them so CI can demand a clean session.

    The FOURTH -- ``files == 0`` (WR-04) -- is here because it is the condition a
    typo'd folder, a wrong ``--name`` or a permissions problem produces, and none of
    D-35's original three reads the ``files`` stat: the all-runs-stub condition is
    gated on ``runs`` being non-zero, so a folder the engine's discovery matched
    NOTHING in trips only the no-track one incidentally. It is also the exact
    condition under which CR-01's bracketed folder reported success at exit 0.

    RECONCILED with LOCKED D-35 rather than asserted past it. D-35 lists "unreadable
    or empty folder" in the STRUCTURAL, non-zero tier, and that clause is discharged
    by ``derive_name``'s structural refusal: with no ``--name``, an empty folder yields
    no ``*.meta``, ``derive_name`` cannot resolve a name, and the run exits
    ``EXIT_USAGE`` with nothing in the database, exactly as D-35 requires (measured).
    This warning is reachable only on the DIFFERENT path where the operator passed an
    explicit ``--name`` -- there a ``session`` row DOES land, and D-35's own stated
    rationale for the warning tier, "the session still lands in the DB either way --
    that is what makes a bad capture diagnosable", is the clause that governs. So the
    two tiers partition the empty-folder case by whether a row landed, which is the
    distinction D-35 draws everywhere else. The basis for taking the warning form
    rather than promoting ``files == 0`` to structural is the review's own WR-04 fix,
    which prescribes it. Both arms of that partition are pinned by behaviour in
    ``test_zero_files_warns_and_no_name_refuses_structurally``, not by this docstring.

    The FIFTH -- a track file with zero fixes. ``engine/ingest.py`` sets
    ``has_track = 1`` whenever a ``.gpsjson`` exists, while ``load_track`` drops every
    ``mode < 2`` or position-less TPV line, so a drive made without a satellite lock
    lands with ``has_track = 1`` and zero fixes. It is an ``elif`` of the no-track
    branch, so the two are mutually exclusive. The engine is wrapped, not modified.
    """
    warnings = []
    if not ingest_stats["files"]:
        warnings.append(
            "no session files matched in this folder -- check the folder path and"
            " --name; nothing from this capture was read"
        )
    if ingest_stats["files_mismatch"] > 0:
        warnings.append(
            f"{ingest_stats['files_mismatch']} file(s) failed integrity verification"
        )
    if not has_track:
        warnings.append("no GPS track ingested -- nothing can be positioned from the track")
    elif not ingest_stats["gps_fixes"]:
        warnings.append(NO_FIX_TRACK_WARNING)
    if ingest_stats["runs"] and ingest_stats["stub_runs"] == ingest_stats["runs"]:
        warnings.append("every run is a stub .cap -- no capture data was read")
    return warnings


# The two per-increment files the collector writes with an underscore and the integrity
# manifest lists with a dot. (dot spelling, underscore spelling).
DOT_SPELLINGS = ((".log.csv", "_log.csv"), (".kismet.netxml", "_kismet.netxml"))


def check_increment_spellings(folder, name):
    """Return the dot-named per-increment files in ``folder``; refuse a mixed increment.

    Built from ``os.listdir`` and a ``{name}-`` prefix test, never from a glob over the
    operands. An increment that carries BOTH ``<rk>.log.csv`` and ``<rk>_log.csv`` (or
    the netxml pair) has two candidates for one record, so it is refused with a
    ``GuardError`` (caller blame: HTTP 400, CLI exit 2) before anything is written.
    """
    entries = [e for e in os.listdir(folder) if e.startswith(f"{name}-")]
    present = set(entries)
    dotted = []
    for entry in sorted(entries):
        for dot, under in DOT_SPELLINGS:
            if entry.endswith(dot):
                rk = entry[: -len(dot)]
                if rk + under in present:
                    raise GuardError(
                        f"increment {escape_capture(rk)} carries both {escape_capture(rk)}{dot}"
                        f" and {escape_capture(rk)}{under};"
                        " keep the one the collector wrote and remove the other",
                        operand="session files",
                    )
                dotted.append(entry)
    return dotted


@contextlib.contextmanager
def engine_view(folder, name):
    """Yield the folder the frozen engine should read.

    The engine reads sightings only from ``{rk}_log.csv`` and classifies only the
    underscore spellings, while the integrity map accepts both. A session that arrives
    dot-named (the manifest's spelling) would therefore be hashed, verified and never
    parsed. When dot-named files are present this yields a temporary directory of
    symlinks to every ``{name}-*`` entry, with ``.log.csv`` and ``.kismet.netxml``
    renamed to their underscore spellings; the source_file rows then record the
    underscore spelling and still verify against the dot manifest entries. The view
    holds links only, never copies of capture bytes, and is removed on exit even when
    the body raises. An underscore-named folder is yielded unchanged and nothing is
    created.
    """
    if not check_increment_spellings(folder, name):
        yield folder
        return
    view = tempfile.mkdtemp(prefix="prowl-view-")
    try:
        for entry in os.listdir(folder):
            if not entry.startswith(f"{name}-"):
                continue
            target = entry
            for dot, under in DOT_SPELLINGS:
                if entry.endswith(dot):
                    target = entry[: -len(dot)] + under
            os.symlink(os.path.abspath(os.path.join(folder, entry)), os.path.join(view, target))
        yield view
    finally:
        shutil.rmtree(view, ignore_errors=True)


SILENT_LOG_WARNING = (
    "the session has a GPS track and its sightings log has rows, but no sighting was"
    " read; check the per-increment file names"
)


def silent_log_warning(view_folder, name, sightings, has_track):
    """One-item warning list when a tracked session read 0 sightings from a log with rows."""
    if not has_track or sightings:
        return []
    for cap in sorted(glob.glob(os.path.join(glob.escape(view_folder), f"{glob.escape(name)}-[0-9][0-9].cap"))):
        if os.path.getsize(cap) < CAP_STUB_BYTES:
            continue
        # Either spelling counts: the point is a log WITH ROWS that nothing read.
        for suffix in ("_log.csv", ".log.csv"):
            log = cap[:-4] + suffix
            if os.path.isfile(log):
                with open(log, "rb") as fh:
                    if fh.readline() and fh.readline():
                        return [SILENT_LOG_WARNING]
    return []


def cmd_ingest(args):
    """Ingest one folder, interpolate, report, and return a tiered exit code.

    D-27: ingest and interpolation are one command. There is no standalone
    ``prowl interpolate`` subcommand and none is to be added -- interpolation only
    ever upgrades ``pos_source = 'none'`` rows, so it ratchets and can never tighten
    a database that has already been walked. Reviewing a session at different
    thresholds is done by re-ingesting with ``--replace`` (D-31, plan 02-03).

    D-36, structurally: this function spawns nothing. No shell, no command string,
    no filename is ever built from capture-supplied data; ESSIDs reach this module
    only inside database rows and pass only through parameterised SQL.
    """
    # IN-02: the readability check is the FIRST statement, before any derivation.
    # When `derive_name` ran first, a typo'd folder reported "no
    # <name>-YYYYmmdd-HHMMSS.meta found ... pass --name", pointing the operator at the
    # wrong remedy for a folder that does not exist at all.
    if not os.path.isdir(args.folder):
        raise CliError(f"'{escape_capture(os.path.realpath(args.folder))}' is not a readable folder")
    # CR-01 / T-02-23: before `derive_name`, because `derive_name` itself globs
    # `{folder}/*.meta` and is therefore already inside the sink.
    validate_folder(args.folder)
    name = validate_session_name(args.name if args.name else derive_name(args.folder))
    # 12-19: refuse a session carrying both spellings of one file BEFORE find_session_id
    # and the --replace branch, so a refusal can never follow a delete.
    check_increment_spellings(args.folder, name)
    # 22-05 / D-540, D-545: route by content before anything touches a database. A refused
    # folder never resolves the DB path, so nothing is written, even under --replace (no
    # snapshot, no delete).
    collector = prowl_collectors.detect(args.folder, name)
    db = resolve_db_path(args.db)
    db_real = os.path.realpath(db)

    # WR-05 / T-02-29: `--replace` must not act on a target it INFERRED. The operand
    # this guard covers is the RESOLUTION SOURCE of `db`, not `--replace` itself.
    #
    # Three facts make the narrow rule correct rather than scope creep:
    #   1. `--replace` has no prompt and no confirmation of any kind.
    #   2. D-31 makes it the ONLY way to re-review a session at different thresholds,
    #      so it is a routine operation an operator runs often, not a rare one they
    #      stop and think about.
    #   3. The stderr notice at the delete does print the realpath, but it is printed
    #      and acted on in the same breath -- it is a log line, not a checkpoint.
    # And the docs (docs/user-guide.md#where-the-database-lives) promote `export PROWL_DB` as the way to point a shell,
    # a script or a cron job at one database, so a stale export from an earlier shell
    # is a realistic way to reach the wrong file.
    #
    # It deliberately does NOT fire without `--replace`: D-33's `--db` > `$PROWL_DB` >
    # `./prowl.db` precedence -- the convention Phase 3's API and `prowl serve` share
    # -- is untouched for every non-destructive command. And it is PAIRED with plan
    # 02-08's pre-delete snapshot, not a replacement for it: the snapshot is the undo
    # for a correctly-targeted but unwanted replace, this is the prevention for a
    # wrongly-targeted one. It fires BEFORE any snapshot is taken.
    if args.replace and not args.db and os.environ.get("PROWL_DB"):
        raise CliError(
            f"--replace resolved its target from $PROWL_DB"
            f" ({os.path.realpath(db)}); pass --db explicitly to confirm that is the"
            " database you mean to overwrite"
        )

    # D-412 / D-413 / D-420: `--replace` swaps rows (and on failure the whole file)
    # under a server that may hold WAL readers. Placed before any snapshot so a
    # refusal leaves nothing behind.
    if args.replace and not args.force:
        lock = held_by_server(db)
        if lock:
            raise CliError(
                held_message(db, lock)
                + " Quit PROWL first, or re-run with --force."
                + stale_lock_hint(db, lock)
            )

    # D-21: refuse a database stamped by an unknown schema revision. This must happen
    # BEFORE ingest_session runs, because ingest_session applies schema.sql itself and
    # its tail PRAGMA re-stamps user_version on every call -- after the engine has run,
    # a downgrade is undetectable.
    check_schema_version(db)
    # D-588 (IN-03): the Kismet side-schema version, read-only, before any snapshot or
    # delete; it was checked only inside the write, after the --replace delete.
    check_kismet_side_schema(db)

    interpolate = not args.no_interpolate

    # D-23: reject-by-default. `session_key_for` is imported from engine.ingest directly
    # because it is deliberately NOT re-exported from `engine` (test_guardrails pins
    # engine.__all__ by exact list equality).
    #
    # `session_key_for` interpolates BOTH operands into one glob,
    # `glob.glob(f"{upl}/{name}-*.meta")`, and validates neither. The checkpoint for
    # the `name` operand is `validate_session_name`; the checkpoint for the
    # `upl` / `folder` operand is `validate_folder`. Both run above, and both must:
    # the recorded lesson of CR-01 is that a mitigation logged against ONE argument
    # reads, in the record, as covering the whole operation, which is how a glob
    # metacharacter reached a sink D-40 was written to close.
    #
    # CR-04 / T-02-24: the identity that glob RETURNS is capture data too. The
    # `session_id` in the folder's own `.meta` decides which row `find_session_id`
    # matches and therefore which session `replace_session` deletes, so
    # `reconcile_session_identity` runs between the two and makes `--replace` refuse
    # outright when the key it would delete was not derivable from the name the
    # operator supplied. It is deliberately NOT gated on `args.replace`: the
    # inconsistent `session_key`/`name` row lands on this ordinary first-ingest path
    # too, and Phase 3 renders it.
    #
    # T-02-07: `--replace` is never implied, never the default, and never inferred from
    # --strict or any other flag. There is no undo, and a mistyped folder name must not
    # destroy a real session.
    existing_key = reconcile_session_identity(
        args.folder, name, session_key_for(args.folder, name)
    )
    existing_id = find_session_id(db, existing_key)

    # R-12-1: read-only, so it sits before any --replace delete (a failure here must
    # not cost a deleted session). The engine default is used, loudly, when the .meta
    # cannot say. WR-01 (12 review): the notice is a data-quality warning, not a bare
    # stderr line, so it joins `warnings` below and `--strict` promotes it -- a capture
    # read at the wrong offset is the likeliest way for the map to lie about positions.
    tz_min, tz_source, tz_reason = capture_tz_offset_min(args.folder, name)
    # KIS-09: Kismet times are UTC epochs and tz_offset_min is stored for display only, so
    # the airodump "CSV times were read as UTC-N" notice would be false on a Kismet capture.
    tz_warnings = (
        [] if (tz_source == "meta" or collector == "kismet") else [tz_fallback_notice(name, tz_reason)]
    )

    # 23-06 (RESEARCH Pattern 1): read and fully validate the Kismet capture BEFORE the
    # --replace snapshot and delete, so a bad capture is refused with nothing touched.
    capture = prowl_collectors.read_kismet(args.folder) if collector == "kismet" else None

    # CR-01 (12 review): the view is entered HERE, before the --replace branch, so
    # every way its setup can fail -- a re-check that finds a second spelling, an
    # unreadable folder, mkdtemp, a symlink, Ctrl-C during the link loop -- happens
    # before the snapshot and the delete, and can never cost a deleted session. Built
    # after the delete, a setup failure escaped to `main` with the CR-03 `finally`
    # never entered. The engine reads the view (underscore names); everything that
    # reads the original folder (identity, tz offset) already ran above.
    with engine_view(args.folder, name) as view:
        # CR-03 / W2: the three names the recovery logic reads. They are initialised HERE,
        # at the top of the view block and BEFORE the --replace branch, and none of
        # them is defensive noise -- each is read on a path where the --replace branch
        # never ran and therefore never assigned it:
        #
        #   backup_path        read by the `finally` below as `backup_path is not None`.
        #   replace_committed  read by the `finally` and by the failure handler, which
        #                      chooses between two message shapes on it. Its real value
        #                      is assigned immediately after `replace_session` returns.
        #   completed          assigned True as the LAST statement of the protected `try`,
        #                      so on EVERY failure path -- which is every path the
        #                      `finally` exists for -- it is unbound unless it is
        #                      initialised here.
        #
        # `completed` is the fatal one, and the failure mode is worth naming because it
        # resurrects the very defect it sits inside the fix for: unbound, the `finally`
        # raises UnboundLocalError, that exception MASKS the in-flight CliError, the
        # process exits 1 with a traceback (colliding with EXIT_DATA_QUALITY), and NO
        # RESTORE HAPPENS AT ALL. A first ingest whose engine call raises is enough to
        # reach it -- no --replace required.
        backup_path = None
        replace_committed = False
        completed = False

        if existing_id is not None and not args.replace:
            raise CliError(
                f"session '{escape_capture(existing_key)}' is already in"
                f" {os.path.realpath(db)} -- pass --replace to overwrite it",
                session_key=existing_key,
            )
        # D-564: --replace cannot change a session's collector. Structural, and placed
        # before the snapshot so a refusal leaves nothing behind (no snapshot, no delete).
        # A v1.1 empty Kismet phantom counts as Kismet via session_collector.
        if existing_id is not None:
            old_collector = session_collector(db, existing_id)
            if old_collector != collector:
                raise CliError(
                    f"session '{escape_capture(existing_key)}' holds {old_collector} data and"
                    f" this folder is a {collector} capture; --replace cannot change a"
                    " session's collector -- delete the session first (Delete in the session"
                    " list), then ingest this folder",
                    session_key=existing_key,
                )
        # D-563: the same .kismet content under another session is refused under any name,
        # .meta or --replace. It follows the same-key refusal (a same-folder repeat must
        # meet that one; the key-holding session is excluded) and precedes the snapshot.
        if capture is not None:
            dup = find_capture_duplicate(
                db, capture.sha256, existing_id if existing_id is not None else -1
            )
            if dup:
                raise CliError(
                    f"this capture ({escape_capture(capture.filename)}) is already in"
                    f" {os.path.realpath(db)} as session '{escape_capture(dup)}' (same .kismet"
                    " content) -- delete that session first, or re-ingest from its own folder"
                    " with --replace; nothing was written to the database",
                    session_key=dup,
                )
            # D-589 / D-592 / D-600: a v1.1 phantom (no stored hash) by suffix, basename
            # and size, AFTER the sha check and before the snapshot; the session being
            # replaced is excluded.
            phantom = find_capture_phantom(
                db, capture, existing_id if existing_id is not None else -1
            )
            if phantom:
                raise CliError(
                    kismet_phantom_message(capture.filename, phantom), session_key=phantom
                )
        if existing_id is not None:
            # D-24: destructive with no undo, so the operator sees which session is
            # about to go before it goes. The re-ingest below is the ordinary first-ingest
            # path, so the resulting counts equal the single-ingest baseline, not double.
            print(
                f"replacing session '{escape_capture(existing_key)}' (id {existing_id}) in"
                f" {os.path.realpath(db)}",
                file=sys.stderr,
            )
            # CR-03: snapshot BEFORE the delete, so the snapshot predates it. The
            # `finally` below restores this automatically if anything after the delete
            # fails; the reviewer measured `session` 1 -> 0 with a traceback as the only
            # notice, because the delete commits and the re-ingest that justifies it can
            # raise for reasons no pre-check can rule out.
            backup_path = backup_database(db_real)
            if backup_path is not None:
                from backend import limits  # lazy: limits imports starlette
                # The path is PRINTED, not merely written. `--replace` has no prompt and
                # resolves its target through $PROWL_DB, so a correctly-targeted but
                # unwanted replace is a real outcome that no identity check and no
                # reject-by-default rule can catch -- and the retained snapshot is its
                # only undo. That is why the snapshot is deliberately NOT deleted on
                # success, and it is the residual mitigation WR-05 asks plan 02-09's
                # $PROWL_DB guard to be paired with. Retention is bounded (D-408): the
                # newest SNAPSHOTS_KEPT are kept and older ones pruned after success.
                print(
                    f"snapshot of the database as it was before this replace:"
                    f" {backup_path} -- PROWL keeps the newest {limits.SNAPSHOTS_KEPT}"
                    " snapshots of this database and removes older ones",
                    file=sys.stderr,
                )
            replace_session(db, existing_id)
            # CR-03: set AFTER the call returns, never before it. `replace_session` runs
            # its DELETEs inside `with con:`, and its only DDL (`ensure_schema`) commits
            # as one complete, stamped unit BEFORE that transaction opens (07.1 CR-01), so
            # a raise from inside it has already rolled the delete back and leaves at most
            # an empty, correctly stamped side schema -- nothing to restore. Flagging
            # before the call would make the `finally` overwrite a database whose rows
            # were never modified.
            replace_committed = True

        # D-28: interpolate_positions walks EVERY has_track=1 session and its final
        # queries carry no session_id filter, so a second ingest silently recomputes
        # every earlier session's positions at these thresholds. Saying so out loud is
        # the whole mitigation. The count is taken before the ingest writes anything, and
        # deliberately AFTER the --replace delete above: the session being replaced is not
        # an "other" session, and counting it would name a number that is about to be false.
        #
        # CR-03: the protected region opens HERE, before `count_track_sessions`, and not
        # around the two engine calls alone. `count_track_sessions` runs AFTER the
        # `--replace` delete has committed, so with the `try` opened any lower a
        # `sqlite3.Error` from it was caught by the new boundary in `main`, returned a
        # clean EXIT_USAGE, and never restored -- the session silently gone on exactly
        # the locked-database scenario CR-02 measured. A clean exit code over lost data
        # is WORSE than the traceback it replaced, not better. `session_position_counts`
        # is inside for the same reason.
        #
        # The handler below exists ONLY to produce a good message. The `finally` is what
        # makes the data safe. See both comments at the bottom of this block.
        try:
            prior_track_sessions = count_track_sessions(db)
            if prior_track_sessions and interpolate and collector == "airodump":
                print(
                    f"WARNING: the interpolation pass re-walked {prior_track_sessions}"
                    f" other track-bearing session(s) already in"
                    f" {os.path.realpath(db)} at these thresholds; their positions may"
                    " have changed",
                    file=sys.stderr,
                )

            # D-712: the operator's self-AP names, after any --replace snapshot and
            # immediately before the engine reads the allowlist (both collectors). Inside
            # the protected region, so a refusal here after a --replace delete is
            # restored by the `finally` below.
            load_self_aps(db)
            if collector == "kismet":
                # Kismet positions are native: no DB-wide interpolation pass.
                # D-587 / IN-04: a Kismet capture with no usable .meta start stores a NULL
                # offset, never the assumed -240; views show the unknown marker (D-19).
                kismet_tz_min = None if tz_source == "default" else tz_min
                ingest_stats = ingest_kismet_session(db, capture, view, name, kismet_tz_min)
                interp_stats = None
            else:
                ingest_stats = engine.ingest_session(
                    db, view, name, tz_offset_min=tz_min
                )
                interp_stats = None
                if interpolate:
                    interp_stats = engine.interpolate_positions(
                        db, args.max_gap, args.max_implied_mph, args.straight
                    )
            session_key = ingest_stats["session_key"]

            counts = session_position_counts(db, session_key)
            # LAST statement in the protected body, on purpose. Everything above it can
            # raise; reaching this line is the definition of "the replace was made good".
            completed = True
        except (sqlite3.Error, ValueError, OSError, IndexError) as e:
            # WHY EACH CLASS IS HERE. This tuple is a MESSAGE-QUALITY list, not the
            # durability mechanism -- the `finally` below is that, and it is
            # class-independent. So do NOT widen this to a blind catch-all: ruff's
            # BLE001 rejects it, and a programming bug must stay loud. It simply now
            # stays loud over an intact database.
            #
            #   sqlite3.Error  a locked or corrupt database at any of the four call
            #                  sites in this block, or mid-transaction inside the engine.
            #   ValueError     engine/ingest.py:161 calls `epoch()` UNGUARDED in the AP
            #                  loop while the log.csv loop at 197-198 guards the same
            #                  call, so a malformed airodump `First time seen` raises a
            #                  plain ValueError. Measured: this is the exact class that
            #                  caused the reviewer's 1 -> 0 session loss.
            #   OSError        a capture file that disappears or becomes unreadable
            #                  mid-ingest is the same category of failure.
            #   IndexError     engine/ingest.py's log.csv loop does
            #                  `p = line.rsplit(',', 5)` and then reads `p[1]` / `p[5]`,
            #                  so a line that passes the `epoch()` guard but carries
            #                  fewer than five commas raises it. Bound worth recording:
            #                  the AP-row and station-row variants are NOT reachable,
            #                  because `split_csv` filters `len(r) > 13` and
            #                  `len(r) > 5`. This is the log.csv path only.
            #
            # engine/ingest.py:161 STAYS UNGUARDED, and the BINDING reason is the first
            # of three: spec §4/§6 freeze that validated AP-parse stage and D-37 pins its
            # SHA-256, so an edit there is an engine edit with a hash bump this plan is
            # not scoped to make. Second, aborting on a malformed `First time seen` is
            # the correct behaviour anyway -- a silent `continue` there would drop an
            # access point from the record with no trace, which is worse for this
            # project's core value than a loud refusal. Third, the `finally` makes the
            # abort non-destructive without knowing its class, so an engine-side guard
            # would add nothing. The OLD justification -- "the CLI recovery covers it" --
            # is RETIRED: it was true only of a class-enumerated recovery that the
            # plan-checker proved had three escapes, and it is not what this rests on.
            if replace_committed:
                # The sentence says "has been restored" in the past tense before the
                # `finally` has run, and that reads wrong but is truthful: `finally`
                # executes before this exception leaves `cmd_ingest`, and `main` prints
                # only after that, so the restore has completed before any operator sees
                # it. The word `restored` is asserted on through the --json error
                # payload (D-03), so do not reword it away.
                raise CliError(
                    f"ingest of '{escape_capture(name)}' FAILED after --replace deleted the previous"
                    f" session '{escape_capture(existing_key)}' from {os.path.realpath(db)!r}; that"
                    " previous session HAS BEEN RESTORED from the pre-replace snapshot,"
                    f" so nothing was lost. Underlying error: {escape_capture(str(e))}",
                    session_key=existing_key,
                ) from e
            raise CliError(
                f"database error while ingesting '{escape_capture(name)}' into "
                f"{os.path.realpath(db)!r}: {escape_capture(str(e))}"
            ) from e
        finally:
            # THE DURABILITY GUARANTEE. A `finally`, not an `except`, and that is the
            # load-bearing decision in this fix: `finally` covers BaseException, so
            # KeyboardInterrupt is covered -- and Ctrl-C during a long re-ingest is the
            # ROUTINE D-31 operation, since `--replace` is the only way to re-review a
            # session at different thresholds. KeyboardInterrupt is not an Exception
            # subclass, so no class tuple would ever have caught it.
            #
            # The general principle: the set of things that can go wrong between a
            # committed delete and a committed re-ingest is not enumerable, so a
            # durability guarantee must not be conditional on an exception class. This
            # also satisfies ruff's BLE001 with no `noqa`, because it names no class at
            # all.
            if (
                replace_committed
                and not completed
                and backup_path is not None
                and os.path.exists(backup_path)
            ):
                restore_database(backup_path, db_real)

        if backup_path is not None:
            from backend import limits  # lazy: limits imports starlette

            try:
                prune_snapshots(db_real, limits.SNAPSHOTS_KEPT)
            except OSError as e:
                print(
                    f"warning: could not prune old snapshots of {os.path.realpath(db)}:"
                    f" {escape_capture(str(e))}",
                    file=sys.stderr,
                )

        # 07.1 D-130: the beacon hook, at the ONLY safe site. It runs after the CR-03
        # `try/except/finally` above has closed, at function level, and never inside it:
        # inside the `try`, a beacon failure would make the `finally` restore the
        # pre-replace snapshot over an ingest that succeeded, rolling back committed
        # engine rows for the sake of side data. `parse_session_beacons` opens its own
        # connection, writes in its own transaction, and turns its own narrow failures
        # into warnings, so nothing here needs a handler. Pinned structurally by
        # tests/test_beacon_hook_cli.py (call_order AND try_ancestors).
        # 21 D-536: the capture-setup writer, same placement rule as the beacon hook. It
        # sits outside the CR-03 try so a side write can never restore the pre-replace
        # snapshot over a good ingest; it opens its own connection and turns its own
        # failures into warnings. Pinned by tests/test_capture_setup_hooks.py.
        setup = capture_setup.write_session_setup(db, view, name, counts["session_id"])
        # 26 D-651: the native-vs-track cross-check, Kismet sessions only, same placement
        # rule as the hooks above (outside the CR-03 try; its own failures are warnings).
        # Pinned by tests/test_crosscheck_hooks.py.
        crosscheck_result = (
            crosscheck.write_session_crosscheck(db, counts["session_id"])
            if collector == "kismet"
            else {"summary": None, "warnings": []}
        )
        # The beacon parse catalogues only cap/netxml; on a Kismet session it parses
        # nothing, and `beacons: null` must not read as a failed parse (the kismet block
        # says not_applicable).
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

    # BE-WR-05: split_scopes owns the DB-wide native addition (see its docstring).
    session, db_totals = split_scopes(
        ingest_stats, interp_stats, database_native_totals(db) if interp_stats else None
    )
    session.update(counts)
    thresholds = {
        "max_gap": args.max_gap,
        "max_implied_mph": args.max_implied_mph,
        "straight": args.straight,
    }

    served = served_counts(db, counts["session_id"])
    kismet_block = kismet_report_block(capture, ingest_stats) if capture is not None else None
    warnings = data_quality_warnings(ingest_stats, counts["has_track"])
    # D-132: beacon warnings are data-quality facts like the four above, so they join
    # the same list and `--strict` promotes them exactly the same way.
    warnings.extend(beacon["warnings"])
    warnings.extend(setup["warnings"])
    warnings.extend(crosscheck_result["warnings"])
    warnings.extend(silent)
    warnings.extend(tz_warnings)
    # D-567: an unmapped / non-Wi-Fi / malformed / duplicate Kismet device landed in the
    # remainder and is disclosed as a data-quality warning. D-558: the known remainder
    # (Bridged, Device) never warns.
    if capture is not None:
        warnings.extend(kismet_capture_warnings(capture))

    if args.json:
        # Shape is FIXED, not illustrative: plans 02-03, 02-04 and 02-05 index into
        # these top-level keys. 07.1 added `beacons` deliberately (D-134): the
        # parse_session_beacons counts, or null when the parse did not complete. It
        # is top-level, never inside `session`, because SessionBlock's field set is
        # pinned to the engine's own session partition (07.1-RESEARCH Pitfall 5).
        print(
            json.dumps(
                {
                    "session_key": session_key,
                    "session": session,
                    "db_totals": db_totals,
                    "thresholds": thresholds,
                    "beacons": beacon["counts"],
                    # Phase 13: top-level, never inside `session`, because SessionBlock is
                    # pinned to the engine partition (D-134 precedent).
                    "served": served,
                    # Phase 23: top-level, never inside session (D-134 precedent);
                    # null for airodump
                    "kismet": kismet_block,
                    # Phase 26 D-655: top-level, never inside session; the writer's raw
                    # summary figures, null for airodump.
                    "position_check": crosscheck_result["summary"],
                }
            )
        )
    else:
        extra = {} if kismet_block is None else {"kismet": kismet_block}
        print(
            format_report(
                session_key,
                session,
                db_totals,
                thresholds,
                interpolate and collector == "airodump",
                beacons=beacon["counts"],
                served=served,
                **extra,
            )
        )

    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    return EXIT_DATA_QUALITY if (warnings and args.strict) else EXIT_OK


class _AccessLogEscape(logging.Filter):
    """Escape every string argument of a ``uvicorn.access`` record (D-374).

    uvicorn's access record args are ``(client_addr, method, full_path, http_version,
    status_code)``; ``full_path`` carries the operator's query string. Phase 14
    research row 7 measured that h11 rejects raw control bytes in a request target with
    a 400 and keeps percent-encoded input percent-encoded, so today the log is safe by
    the parser. This filter is defence in depth that survives a parser swap (httptools)
    and gives the row a mutation-able control. The access log stays ON under
    ``prowl serve``; Phase 16 LAUNCH-07 turns it off for the launcher's persisted log.
    """

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(
                escape_capture(a) if isinstance(a, str) else a for a in record.args
            )
        return True


def install_access_log_escape():
    """Attach one ``_AccessLogEscape`` to the ``uvicorn.access`` logger (idempotent)."""
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _AccessLogEscape) for f in logger.filters):
        logger.addFilter(_AccessLogEscape())


def is_loopback_host(host):
    """True for ``localhost`` or a loopback IP literal (brackets allowed), WR-07."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def cmd_serve(args):
    """Serve the API and the built bundle on ONE port, in one process (D-01, API-09).

    Inherits ``main``'s D-35 tiers rather than inventing any, and that inheritance
    is the only difficult thing in this function. **uvicorn exits 3**, which is not
    one of the three tiers -- measured on uvicorn 0.54.0, where
    ``config.py:81`` defines ``STARTUP_FAILURE = 3`` and ``server.py`` calls
    ``sys.exit(STARTUP_FAILURE)`` from two places: ``:192`` when the bind fails and
    ``:118`` when lifespan startup raises. Switching from ``uvicorn.run()`` to
    ``Config``/``Server`` does **not** avoid it, because the ``sys.exit`` is inside
    ``Server`` itself. Both reproductions were executed for 05-RESEARCH.md
    § Pattern 3. So a shell or CI job branching on PROWL's tiers would read a
    perfectly ordinary "port already in use" as something outside the contract.

    Two independent closures, because the two exit-3 paths are different:

    1. **``check_schema_version`` runs here as a PRE-FLIGHT**, before the
       application exists. It also runs in ``backend.app``'s lifespan, and that is
       not redundancy to be tidied away: from the lifespan the very same
       ``CliError`` -- the one ``main`` maps to ``EXIT_USAGE`` with the CLI's own
       message for ``prowl ingest`` -- becomes uvicorn's exit 3 with uvicorn's
       "Application startup failed" instead (measured on a ``user_version = 99``
       database). Raising it here, where ``main``'s existing ``except CliError``
       can see it, is what makes ``prowl serve`` and ``prowl ingest`` refuse an
       unknown schema revision identically.
    2. **A narrow ``except SystemExit`` backstop** around ``server.run()`` for the
       bind failure, which no pre-flight can predict without racing the bind
       itself. It re-raises the clean case untouched and only remaps a truthy
       code. It is deliberately **not** a broad ``except Exception``: that is
       forbidden here by T-02-39 / AR-2-06 (a programming bug must stay loud)
       and rejected by ruff's ``BLE001``. No handler of that class is added by
       this function -- ``grep -c '^ *except Exception' cli.py`` stays at 0.

    ``uvicorn`` and ``backend.app`` are imported INSIDE the function so that
    ``prowl ingest`` -- the command that runs in a loop over a drive's worth of
    folders -- never pays for FastAPI's import.

    Ctrl-C needs no handler: ``Server.serve()`` wraps its loop in
    ``self.capture_signals()`` (``uvicorn/server.py:89``, ``:332``) and sets
    ``should_exit`` on SIGINT, so ``run()`` returns normally, no
    ``KeyboardInterrupt`` escapes, and control reaches the ``return EXIT_OK``
    below. A second SIGINT force-exits inside uvicorn (``:353``).

    ``mount_spa``'s return value is deliberately ignored. D-03 handles "the bundle
    is not built" *inside* ``mount_spa`` by registering a diagnostic page, and both
    outcomes are the same thing to this function: a server that starts and an API
    that serves. ``create_app`` already mounted the no-argument diagnostic set;
    ``_register_spa`` REPLACES it rather than queueing behind it, which is why
    calling it a second time here with the resolved path is correct and not a
    duplicate registration.
    """
    import uvicorn  # local import: keeps `prowl ingest` startup lean

    from backend.app import create_app, mount_spa

    db = resolve_db_path(args.db)
    check_schema_version(db)  # PRE-FLIGHT -- see point 1 above

    static_dir = resolve_static_dir(args.static_dir)
    # WR-07: on loopback (the default) create_app's Host allow-list stands, so a
    # DNS-rebinding page cannot read the API. A non-loopback --host is the operator
    # publishing the API on purpose; its clients send that interface's own name,
    # and the API is reachable directly anyway, so the check is lifted there only.
    hosts = {} if is_loopback_host(args.host) else {"allowed_hosts": ("*",)}
    app = create_app(db_path=db, capture_root=args.capture_root, **hosts)
    mount_spa(app, static_dir)

    config = uvicorn.Config(app, host=args.host, port=args.port, log_level="info")
    # Config's constructor configures logging, so the filter goes on AFTER it and
    # before the server runs (D-374: the access log stays on, escaped).
    install_access_log_escape()
    server = uvicorn.Server(config)
    with serve_lock(db, args.port):
        try:
            server.run()
        except KeyboardInterrupt:
            # Ctrl-C IS the documented way to stop a foreground server, so it is a
            # SUCCESSFUL operator-requested stop and not a failure (H-5, measured
            # 2026-09-29 during phase-05 UAT). Uvicorn has already drained the server
            # by the time this propagates -- it logs "Application shutdown complete"
            # and "Finished server process" first -- so nothing is left to clean up
            # here and the only thing this handler suppresses is noise.
            #
            # WITHOUT it the operator saw a full `KeyboardInterrupt` traceback through
            # `asyncio.runners` and `uvicorn/server.py`, and the process died by signal
            # with returncode -2 instead of returning a D-35 tier at all. Both were
            # measured. A traceback tells the operator something broke; nothing did.
            #
            # This is deliberately NOT folded into the `SystemExit` arm below: that arm
            # turns a NON-ZERO uvicorn exit into a CliError because a bind failure is a
            # real refusal the operator must fix, whereas this one is the operator
            # getting exactly what they asked for.
            return EXIT_OK
        except SystemExit as e:  # BACKSTOP -- see point 2 above
            if e.code:
                raise CliError(
                    f"the server could not start on {args.host}:{args.port}"
                ) from e
            raise
        return EXIT_OK


#: How the backfill report names each anchor. The manifest wording says plainly that
#: no stored hash existed, because that anchor trusts the folder's own manifest.
_ANCHOR_LABELS = {
    "stored_sha256": "sha256 stored at an earlier parse",
    "manifest": "the folder's .sha256 manifest (no stored hash existed)",
}


def _present_caps(db, folder, session_id):
    """How many catalogued, non-stub, run-bearing caps are present in ``folder``.

    Through ``prowl_beacons._catalogued_inputs``, the parse's own selection, so this
    pre-check and the parse cannot disagree about which files count. Read-only.
    """
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = prowl_beacons._catalogued_inputs(con, session_id)
    finally:
        con.close()
    return sum(
        1
        for r in rows
        if r.kind == "cap"
        and not r.skipped()
        and os.path.basename(r.filename) == r.filename
        and os.path.isfile(os.path.join(folder, r.filename))
    )


# --- Phase 16: launcher helpers (D-375, D-385, D-386, D-392) -------------------
#
# Real launcher logic lives here, in Python, so pytest can reach it (D-375). The
# macOS app shell only draws the dialogs these helpers describe. Nothing in this
# section imports a process-spawning module: cli.py stays shell-free (D-36).

LAUNCH_HOST = "127.0.0.1"
DEFAULT_LAUNCH_PORT = 8000
SUGGEST_PORTS = range(8001, 8010)
LAUNCH_STATE_VERSION = 1
_LAUNCH_LOG = logging.getLogger("prowl.launcher")

ACTION_LABELS = {
    "choose_db": "Choose Database…",
    "use_port": "Use Another Port…",
    "show_logs": "Show Logs",
    "quit": "Quit",
}

TITLE_NO_DB = "Choose a PROWL database"
TITLE_DB_MISSING = "Database not found"
TITLE_NOT_PROWL_DB = "Not a PROWL database"
TITLE_DB_UNUSABLE = "PROWL could not open this database"
TITLE_PRIVACY = "macOS is blocking access to a file PROWL needs"
TITLE_UNREADABLE = "PROWL cannot read a file it needs"
TITLE_NOT_BUILT = "The PROWL app is not built"
TITLE_UPLOADS_MISSING = "The uploads folder is missing"
TITLE_PORT_HELD = "Another program is using PROWL's port"
TITLE_OTHER_DB = "PROWL is already running on another database"
TITLE_NOT_STARTED = "PROWL did not start"
LAUNCH_DIALOG_TITLES = (
    TITLE_NO_DB,
    TITLE_DB_MISSING,
    TITLE_NOT_PROWL_DB,
    TITLE_DB_UNUSABLE,
    TITLE_PRIVACY,
    TITLE_UNREADABLE,
    TITLE_NOT_BUILT,
    TITLE_UPLOADS_MISSING,
    TITLE_PORT_HELD,
    TITLE_OTHER_DB,
    TITLE_NOT_STARTED,
)


def launch_url(port):
    """The URL the launcher opens; built from LAUNCH_HOST (D-377)."""
    return f"http://{LAUNCH_HOST}:{port}/app/"


def launcher_state_path(home=None):
    """``launcher.json`` under Application Support, derived from the home dir."""
    base = pathlib.Path(home) if home is not None else pathlib.Path.home()
    return base / "Library" / "Application Support" / "PROWL" / "launcher.json"


def launcher_log_dir(home=None):
    """The launcher's log directory, derived from the home dir."""
    base = pathlib.Path(home) if home is not None else pathlib.Path.home()
    return base / "Library" / "Logs" / "PROWL"


def read_launcher_state(path):
    """The remembered ``{db, port}`` subset, or ``{}``; never raises (D-385)."""
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _LAUNCH_LOG.warning("launcher state unreadable: %s", escape_capture(str(path)))
        return {}
    if not isinstance(raw, dict):
        _LAUNCH_LOG.warning("launcher state malformed: %s", escape_capture(str(path)))
        return {}
    out = {}
    db = raw.get("db")
    if isinstance(db, str) and os.path.isabs(db):
        out["db"] = db
    port = raw.get("port")
    if type(port) is int and 1024 <= port <= 65535:
        out["port"] = port
    if set(out) != {k for k in ("db", "port") if k in raw}:
        _LAUNCH_LOG.warning("launcher state partly invalid: %s", escape_capture(str(path)))
    return out


def write_launcher_state(path, *, db, port):
    """Atomically write the state file: same-dir temp, fsync, ``os.replace``.

    The temp file lives beside the target so the rename never crosses a
    filesystem, the same reasoning as ``backup_database``.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": LAUNCH_STATE_VERSION,
        "db": os.path.realpath(db),
        "port": int(port),
    }
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".launcher-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def repo_default_db():
    """``<repo>/prowl.db``; cwd-independent (D-376)."""
    return os.path.join(os.path.dirname(os.path.realpath(__file__)), "prowl.db")


def choose_launch_db(arg_db, remembered_db, repo_default):
    """``--db``, then remembered, then the repo default if it exists (D-386)."""
    if arg_db:
        return arg_db, "argument"
    if remembered_db:
        return remembered_db, "remembered"
    if repo_default and os.path.exists(repo_default):
        return repo_default, "repo-default"
    return None, "none"


def dialog(title, body, actions, suggested_port=None):
    """One dialog description for the shell to draw (D-392)."""
    out = {
        "event": "dialog",
        "title": title,
        "body": body,
        "buttons": [ACTION_LABELS[a] for a in actions],
        "actions": list(actions),
    }
    if "use_port" in actions:
        out["suggested_port"] = suggested_port
    return out


def no_database_dialog():
    return dialog(
        TITLE_NO_DB,
        "PROWL has no database to open. Choose an existing one, or create one "
        "from a terminal with: prowl ingest --db <path> <folder>",
        ["choose_db", "quit"],
    )


def _access_dialog(path, err):
    """TITLE_PRIVACY for EPERM, TITLE_UNREADABLE for EACCES; None otherwise."""
    shown = escape_capture(str(path))
    if err.errno == errno.EPERM:
        return dialog(
            TITLE_PRIVACY,
            f"macOS refused access to {shown}: Operation not permitted. Open "
            "System Settings > Privacy & Security > Files and Folders (or Full "
            "Disk Access): allow PROWL to access the volume.",
            ["show_logs", "quit"],
        )
    if err.errno == errno.EACCES:
        return dialog(
            TITLE_UNREADABLE,
            f"The permissions on {shown} do not let you read it. Fix them "
            "(for example with chmod) and launch again.",
            ["show_logs", "quit"],
        )
    return None


def precheck_static_dir(static_dir):
    """None when the built frontend is present, else the not-built dialog."""
    index = os.path.join(static_dir, "index.html")
    try:
        os.stat(index)
    except PermissionError as err:
        found = _access_dialog(index, err)
        if found is not None:
            return found
    except OSError:
        pass
    else:
        return None
    return dialog(
        TITLE_NOT_BUILT,
        f"No index.html in {escape_capture(str(static_dir))}. In the repository "
        "run: npm --prefix frontend ci then npm --prefix frontend run build",
        ["show_logs", "quit"],
    )


def precheck_capture_root(root):
    """None when the uploads folder is a directory, else the missing dialog."""
    try:
        st = os.stat(root)
        ok = (st.st_mode & 0o170000) == 0o040000
    except PermissionError as err:
        found = _access_dialog(root, err)
        if found is not None:
            return found
        ok = False
    except OSError:
        ok = False
    if ok:
        return None
    return dialog(
        TITLE_UPLOADS_MISSING,
        f"Create it with: mkdir {escape_capture(str(root))}",
        ["show_logs", "quit"],
    )


def precheck_db(db):
    """None when ``db`` is a readable PROWL database, else a dialog (D-376, D-386).

    Nothing here can create a file: a raw ``O_RDONLY`` open (no ``O_CREAT``) comes
    first so a macOS TCC denial on open is reported as such rather than as a
    generic sqlite error, then a ``mode=ro`` URI open.
    """
    shown = escape_capture(str(db))
    unusable = dialog(
        TITLE_DB_UNUSABLE, f"PROWL could not open {shown}.", ["choose_db", "quit"]
    )
    try:
        st = os.stat(db)
        if (st.st_mode & 0o170000) != 0o100000:
            return dialog(
                TITLE_NOT_PROWL_DB,
                f"{shown} is not a file, so it cannot be a PROWL database.",
                ["choose_db", "quit"],
            )
        fd = os.open(db, os.O_RDONLY)
        os.close(fd)
    except FileNotFoundError:
        return dialog(
            TITLE_DB_MISSING,
            f"There is no database at {shown}. Choose Database…, or create one "
            "from a terminal with: prowl ingest --db <path> <folder>",
            ["choose_db", "quit"],
        )
    except PermissionError as err:
        return _access_dialog(db, err) or unusable
    except OSError:
        return unusable
    uri = pathlib.Path(db).resolve().as_uri() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True)
        try:
            n = con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
            ).fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        # WR-02: only "file is not a database" (SQLITE_NOTADB: not SQLite at all)
        # is a verdict on what the file IS. Corruption, a lock, an I/O or an open
        # failure says the file could not be read, which is the unusable dialog
        # docs/troubleshooting.md documents, not "Not a PROWL database".
        _LAUNCH_LOG.warning("precheck_db: %s", escape_capture(str(e)))
        if getattr(e, "sqlite_errorcode", None) == sqlite3.SQLITE_NOTADB:
            return dialog(
                TITLE_NOT_PROWL_DB,
                f"{shown} is not a PROWL database (it is not an SQLite database). "
                "Choose another, or create one with: prowl ingest --db <path> <folder>",
                ["choose_db", "quit"],
            )
        return dialog(
            TITLE_DB_UNUSABLE,
            f"PROWL could not open {shown}: {escape_capture(str(e))}. Choose another "
            "database, or check the log folder ~/Library/Logs/PROWL.",
            ["choose_db", "show_logs", "quit"],
        )
    if n:
        return None
    return dialog(
        TITLE_NOT_PROWL_DB,
        f"{shown} is not a PROWL database (it has no session table). Choose "
        "another, or create one with: prowl ingest --db <path> <folder>",
        ["choose_db", "quit"],
    )


def _get_health(port, timeout=2.0):
    """The ``/health`` object from 127.0.0.1:``port``, or None.

    ``http.client`` connects directly; urllib would honour proxy environment
    variables and could send a loopback probe somewhere else.
    """
    conn = http.client.HTTPConnection(LAUNCH_HOST, port, timeout=timeout)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        if resp.status != 200:
            return None
        body = json.loads(resp.read().decode("utf-8"))
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        conn.close()
    return body if isinstance(body, dict) else None


SERVE_LOCK_SUFFIX = ".prowl-serve"


def serve_lock_path(db):
    """``<realpath(db)>.prowl-serve``: the lockfile a running server keeps (D-413)."""
    return os.path.realpath(db) + SERVE_LOCK_SUFFIX


def read_serve_lock(db):
    """``{"pid": int, "port": int}`` from the lockfile, or None on any content problem."""
    try:
        with open(serve_lock_path(db), encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    pid, port = raw.get("pid"), raw.get("port")
    if type(pid) is not int or pid <= 0:
        return None
    if type(port) is not int or not 1 <= port <= 65535:
        return None
    return {"pid": pid, "port": port}


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _same_db(a, b):
    """True when ``a`` and ``b`` name the same database file (WR-02, D-413).

    Identity, not spelling: case-insensitive APFS and hard links give one file
    several paths. Uses ``os.path.samefile``; when either path cannot be stat'ed it
    falls back to realpath string equality. An embedded U+0000 never matches.
    """
    try:
        return os.path.samefile(a, b)
    except OSError:
        pass
    except ValueError:
        return False
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except ValueError:
        return False


def held_by_server(db):
    """The lock mapping when a PROWL server is serving ``db``, else None.

    D-413 as amended by D-420: held when /health answers ``app=prowl`` with the
    lockfile pid and this database file (same inode, ``_same_db``), or when /health is silent but the
    lockfile pid is alive (a server still starting counts as serving). A /health
    answering for another pid or db is not held and the lockfile is left alone
    while its pid lives. Only a lockfile whose pid is dead is stale and removed.
    D-421: the probe is 127.0.0.1 only, so a LAN-only bind looks silent and, with
    a live pid, is held. The silent case returns the lock marked ``silent`` so
    refusals can name the lockfile (WR-05).
    """
    lock = read_serve_lock(db)
    if lock is None:
        return None
    health = _get_health(lock["port"])
    if isinstance(health, dict):
        matches = (
            health.get("app") == "prowl"
            and health.get("pid") == lock["pid"]
            and isinstance(health.get("db"), str)
            and _same_db(health["db"], db)
        )
        return lock if matches else None
    if _pid_alive(lock["pid"]):
        return {**lock, "silent": True}
    with contextlib.suppress(FileNotFoundError):
        os.unlink(serve_lock_path(db))
    return None


def held_message(db, lock):
    return (
        f"PROWL is serving {escape_capture(os.path.basename(db))} "
        f"(pid {lock['pid']} at http://{LAUNCH_HOST}:{lock['port']}/)."
    )


def stale_lock_hint(db, lock):
    """The remove-and-retry sentence for a silent-/health live-pid lock, else "".

    D-420 keeps the refusal; after a crash with pid reuse the lockfile is the only
    blocker and restore has no override (D-409), so the operator is told which file
    to remove (WR-05). The path goes through ``escape_capture``.
    """
    if not lock.get("silent"):
        return ""
    return (
        f" If no PROWL is running, remove {escape_capture(serve_lock_path(db))}"
        " and retry."
    )


class ServeLockHeld(CliError):
    """A live server already holds the database (WR-03)."""

    def __init__(self, message, lock):
        super().__init__(message)
        self.lock = lock


@contextlib.contextmanager
def serve_lock(db, port):
    """Keep ``<db>.prowl-serve`` ({pid, port} only) while the server runs (D-413).

    Written atomically beside the database; removed on exit only if it still names
    this pid. A directory that cannot be written warns and still serves.

    Refuses (``ServeLockHeld``) when a live server holds the db (WR-03); it never
    overwrites or removes a live holder's lockfile. A dead-pid lock is cleared by
    ``held_by_server`` and replaced. A lock whose pid lives but whose port answers
    /health for another pid or db is "not held" (D-420) and is overwritten, the same
    semantics as ``--replace``.
    """
    holder = held_by_server(db)
    if holder:
        raise ServeLockHeld(
            held_message(db, holder)
            + " Quit that server first, or serve a different database.",
            holder,
        )
    path = serve_lock_path(db)
    payload = {"pid": os.getpid(), "port": int(port)}
    try:
        fd, tmp = tempfile.mkstemp(
            dir=os.path.dirname(path), prefix=".prowl-serve-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(payload))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    except OSError as e:
        print(
            f"warning: could not write the serve lockfile: {escape_capture(str(e))}",
            file=sys.stderr,
        )
    try:
        yield
    finally:
        held = read_serve_lock(db)
        if held is not None and held["pid"] == os.getpid():
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)


def probe_port(port, timeout=1.0):
    """Classify ``port`` as ``free``, ``prowl`` (with its health) or ``foreign``.

    Connects to loopback only; a wildcard listener also accepts that connect, so
    it is foreign, never free (D-375 amended). Touches no other port (D-380).
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        refused = sock.connect_ex((LAUNCH_HOST, port)) != 0
    if refused:
        return "free", None
    health = _get_health(port)
    if health is not None and health.get("app") == "prowl":
        return "prowl", health
    return "foreign", None


def classify_port(port, db):
    """``free``, ``attach`` (same db), ``other_db`` or ``foreign`` (D-382, D-384)."""
    kind, health = probe_port(port)
    if kind != "prowl":
        return kind, health
    if not (isinstance(health.get("db"), str) and _same_db(health["db"], db)):
        return "other_db", health
    from backend.report_export import prowl_version

    ours = prowl_version()
    theirs = health.get("version")
    if theirs != ours:
        _LAUNCH_LOG.info(
            "reusing PROWL server version %s (this launcher is %s)",
            escape_capture(str(theirs)),
            escape_capture(str(ours)),
        )
    return "attach", health


def suggest_port(candidates=SUGGEST_PORTS):
    """The first candidate a non-reuse loopback bind accepts, or None (D-381)."""
    for port in candidates:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((LAUNCH_HOST, port))
        except OSError:
            continue
        finally:
            sock.close()
        return port
    return None


def bind_loopback(port):
    """A listening 127.0.0.1 socket on ``port`` with SO_REUSEADDR set.

    Call only after ``probe_port`` returned free (D-375 amended): SO_REUSEADDR
    avoids the measured 29.9 s TIME_WAIT stall after our own server stops, and
    the refused connect-probe is what still catches a foreign wildcard listener.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((LAUNCH_HOST, port))
        sock.listen(2048)
    except OSError:
        sock.close()
        raise
    return sock


_PORT_NOTE = (
    "Browser-saved settings (probe disclosure, columns, map) do not carry over "
    "to a new port."
)


def port_held_dialog(port, suggested):
    if suggested is None:
        tail = "No port in 8001-8009 is free; quit the other program and launch again."
    else:
        tail = f"Port {suggested} is free and can be used instead."
    return dialog(
        TITLE_PORT_HELD,
        f"Port {port} is held by another program, not PROWL. {tail} {_PORT_NOTE}",
        ["use_port", "quit"],
        suggested_port=suggested,
    )


def other_db_dialog(port, other_db, suggested):
    if suggested is None:
        tail = "No port in 8001-8009 is free."
    else:
        tail = f"Port {suggested} is free and can be used instead."
    return dialog(
        TITLE_OTHER_DB,
        f"A PROWL server on port {port} is serving {escape_capture(str(other_db))}. "
        "PROWL will not stop a server it did not start: quit it, or use another "
        f"port. {tail} {_PORT_NOTE}",
        ["use_port", "quit"],
        suggested_port=suggested,
    )


def launcher_log_config(log_dir):
    """A dictConfig writing to ``prowl.log`` with a size cap (D-379, D-394).

    ``uvicorn.access`` gets no handler and no propagation so request lines, which
    carry capture-derived text, never reach the file.
    """
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "file": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}
        },
        "handlers": {
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "formatter": "file",
                "filename": str(pathlib.Path(log_dir) / "prowl.log"),
                "maxBytes": 1_000_000,
                "backupCount": 3,
                "encoding": "utf-8",
            }
        },
        "loggers": {
            "uvicorn": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "uvicorn.error": {
                "handlers": ["file"],
                "level": "INFO",
                "propagate": False,
            },
            "uvicorn.access": {"handlers": [], "level": "INFO", "propagate": False},
            "prowl.launcher": {
                "handlers": ["file"],
                "level": "INFO",
                "propagate": False,
            },
            # WR-03: backend.staging and backend.ingest_service report upload and
            # ingest failures. Without this they fall to logging's last-resort
            # stderr handler, which PROWL.app reduces to one line, and never reach
            # the prowl.log every dialog points at. Their operands are escaped at
            # each site (tests/test_capture_log_sites.py).
            "backend": {"handlers": ["file"], "level": "INFO", "propagate": False},
        },
    }


def _emit(obj):
    """One JSON line on stdout; a closed pipe silences stdout instead of crashing."""
    try:
        print(json.dumps(obj), flush=True)
    except (BrokenPipeError, OSError):
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115


def _watch_parent(server, ppid0, interval=0.5):
    """Stop the server when the process that spawned it is gone (D-378)."""
    while not server.should_exit:
        if os.getppid() != ppid0:
            _LAUNCH_LOG.info("parent process exited; stopping the server (watchdog)")
            server.should_exit = True
            return
        time.sleep(interval)


def log_setup_dialog(log_dir, err):
    """The dialog for a log folder ``prowl launch`` cannot write (WR-04)."""
    shown = escape_capture(str(log_dir))
    return dialog(
        TITLE_NOT_STARTED,
        f"PROWL could not write its log file in {shown}: "
        f"{escape_capture(str(err))}. Make sure that folder is a folder you can "
        f"write to (check with: ls -ld {shown}), then open PROWL again.",
        ["quit"],
    )


def _not_started_dialog():
    return dialog(
        TITLE_NOT_STARTED,
        "The PROWL server did not come up. See the log folder "
        "~/Library/Logs/PROWL for details.",
        ["show_logs", "quit"],
    )


def _await_ready(server, port, db, state_path, outcome, attempts=120, pause=0.25):
    """Emit ``ready`` once /health reports THIS process's pid (D-375, T-16-12)."""
    for _ in range(attempts):
        if server.should_exit:
            return
        h = _get_health(port)
        if h and h.get("app") == "prowl" and h.get("pid") == os.getpid():
            try:
                write_launcher_state(state_path, db=db, port=port)
            except OSError as e:
                _LAUNCH_LOG.warning(
                    "could not write launcher state: %s", escape_capture(str(e))
                )
            _emit(
                {
                    "event": "ready",
                    "url": launch_url(port),
                    "db": os.path.realpath(db),
                    "port": port,
                    "pid": os.getpid(),
                }
            )
            _LAUNCH_LOG.info("ready on port %d", port)
            return
        time.sleep(pause)
    outcome["failed"] = True
    _emit(_not_started_dialog())
    server.should_exit = True


def _handle_taken_port(kind, health, port, db, state_path):
    """Attach or dialog for a non-free classification; returns the exit code."""
    if kind == "attach":
        try:
            write_launcher_state(state_path, db=db, port=port)
        except OSError as e:
            _LAUNCH_LOG.warning(
                "could not write launcher state: %s", escape_capture(str(e))
            )
        _emit(
            {
                "event": "attached",
                "url": launch_url(port),
                "db": health["db"],
                "port": port,
                "pid": health["pid"],
                "version": health.get("version"),
            }
        )
        return EXIT_OK
    if kind == "other_db":
        _emit(other_db_dialog(port, health["db"], suggest_port()))
    else:
        _emit(port_held_dialog(port, suggest_port()))
    return EXIT_USAGE


def cmd_launch(args):
    """Start or reuse the loopback server PROWL.app drives (LAUNCH-01, LAUNCH-02).

    D-375 (amended 2026-10-11): Python decides WHEN the browser opens by emitting
    ``ready``/``attached`` only after /health proves the server; the stub performs
    the open because cli.py may not import subprocess (D-36). D-376: no cwd, no
    $PROWL_* variables; every pre-check runs before a file can be created. D-377,
    D-385: state is written only after readiness. D-378: SIGTERM and the ppid
    watchdog stop the server gracefully. D-379: access log off, file logging.
    D-380: pre-bound loopback socket. D-386, D-392: after any dialog the exit code
    is EXIT_USAGE and uvicorn's exit 3 never escapes.

    WR-01: the parent pid is read FIRST. Read later (after the pre-checks and the
    backend import, about a second), a stub that died in between has already handed
    this process to launchd, so the watchdog would compare against pid 1 and never
    fire. A parent already gone (or pid 1 at entry) means nobody can stop or use
    this server, so it never starts.
    """
    ppid0 = os.getppid()
    log_dir = launcher_log_dir()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        logging.config.dictConfig(launcher_log_config(log_dir))
    except (OSError, ValueError) as e:
        # WR-04: before this guard, an unwritable log folder escaped as a traceback
        # and exit 1 (EXIT_DATA_QUALITY) with no dialog. dictConfig wraps the
        # handler's OSError in a ValueError, so the cause names the real reason.
        _emit(log_setup_dialog(log_dir, e.__cause__ or e))
        return EXIT_USAGE
    state_path = launcher_state_path()
    state = read_launcher_state(state_path)

    repo = os.path.dirname(os.path.realpath(__file__))
    static_dir = (
        os.path.abspath(args.static_dir)
        if args.static_dir
        else os.path.join(repo, "frontend", "dist")
    )
    capture_root = (
        os.path.abspath(args.capture_root)
        if args.capture_root
        else os.path.join(repo, "captures")
    )
    port = args.port
    if port is None:
        port = state.get("port") or DEFAULT_LAUNCH_PORT

    for check in (precheck_static_dir(static_dir), precheck_capture_root(capture_root)):
        if check is not None:
            _emit(check)
            return EXIT_USAGE
    db, _source = choose_launch_db(
        args.db and os.path.abspath(args.db), state.get("db"), repo_default_db()
    )
    if db is None:
        _emit(no_database_dialog())
        return EXIT_USAGE
    d = precheck_db(db)
    if d is not None:
        _emit(d)
        return EXIT_USAGE

    try:
        check_schema_version(db)
    except CliError as e:
        _emit(
            dialog(
                TITLE_DB_UNUSABLE,
                f"{escape_capture(str(e))} Choose another database, or check the log folder "
                "~/Library/Logs/PROWL.",
                ["choose_db", "show_logs", "quit"],
            )
        )
        return EXIT_USAGE
    except sqlite3.Error as e:
        _emit(
            dialog(
                TITLE_DB_UNUSABLE,
                f"{escape_capture(str(e))} Choose another database, or check the "
                "log folder ~/Library/Logs/PROWL.",
                ["choose_db", "show_logs", "quit"],
            )
        )
        return EXIT_USAGE

    if ppid0 == 1 or os.getppid() != ppid0:
        _LAUNCH_LOG.info("parent process exited before startup; not starting (watchdog)")
        return EXIT_USAGE

    kind, health = classify_port(port, db)
    if kind != "free":
        return _handle_taken_port(kind, health, port, db, state_path)
    try:
        sock = bind_loopback(port)
    except OSError:
        kind, health = classify_port(port, db)
        return _handle_taken_port(kind, health, port, db, state_path)
    _LAUNCH_LOG.info(
        "starting on port %d with database %s", port, escape_capture(str(db))
    )

    import uvicorn

    from backend.app import create_app, mount_spa

    app = create_app(db_path=db, capture_root=capture_root)
    mount_spa(app, static_dir)
    config = uvicorn.Config(
        app,
        log_config=launcher_log_config(log_dir),
        access_log=False,
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)

    def _on_sigterm(_signum, _frame):
        server.should_exit = True

    signal.signal(signal.SIGTERM, _on_sigterm)

    outcome = {"failed": False}
    threading.Thread(
        target=_watch_parent, args=(server, ppid0), daemon=True
    ).start()
    threading.Thread(
        target=_await_ready,
        args=(server, port, db, state_path, outcome),
        daemon=True,
    ).start()
    try:
        with serve_lock(db, port):
            try:
                server.run(sockets=[sock])
            except KeyboardInterrupt:
                return EXIT_OK
            except SystemExit as e:
                if e.code:
                    _emit(_not_started_dialog())
                    return EXIT_USAGE
                raise
            finally:
                sock.close()
    except ServeLockHeld as e:
        server.should_exit = True
        sock.close()
        _LAUNCH_LOG.info("not started: %s", escape_capture(str(e)))
        _emit(
            dialog(
                TITLE_NOT_STARTED,
                f"{e} See the log folder ~/Library/Logs/PROWL for details.",
                ["show_logs", "quit"],
            )
        )
        return EXIT_USAGE
    return EXIT_USAGE if outcome["failed"] else EXIT_OK


def cmd_backfill_beacons(args):
    """Re-parse an existing session's beacon inputs from its folder (D-133 amended).

    The guard prelude is ``cmd_ingest``'s, in the same order: the folder is readable,
    ``validate_folder`` (CR-01), ``validate_session_name`` over the derived or given
    name, ``resolve_db_path``, ``check_schema_version``, then
    ``reconcile_session_identity`` over ``session_key_for`` (CR-04) and
    ``find_session_id``. Backfill never creates a session: an absent one is refused.

    Then, before anything is written: at least one catalogued non-stub cap must be
    present (so an empty parse can never replace good rows, T-07.1-19), and
    ``resolve_backfill_anchors`` must anchor every file the parse will read. Its
    ``expected`` map goes to ``parse_session_beacons`` as ``expected_sha256``, which
    re-checks each file before its one transaction. A ``BeaconAnchorError`` from
    either becomes a ``CliError`` (exit 2, nothing written).

    Never returns ``EXIT_DATA_QUALITY``: a parse that did not complete is reported as
    a structural failure, since producing the parse is this command's whole purpose.
    """
    if not os.path.isdir(args.folder):
        raise CliError(f"'{escape_capture(os.path.realpath(args.folder))}' is not a readable folder")
    validate_folder(args.folder)
    name = validate_session_name(args.name if args.name else derive_name(args.folder))
    db = resolve_db_path(args.db)
    check_schema_version(db)
    existing_key = reconcile_session_identity(
        args.folder, name, session_key_for(args.folder, name)
    )
    session_id = find_session_id(db, existing_key)
    if session_id is None:
        raise CliError(
            f"session '{escape_capture(existing_key)}' is not in {os.path.realpath(db)}; backfill only"
            " fills in a session that is already there -- run `prowl ingest` on this"
            " folder first",
            session_key=existing_key,
        )
    # CR-02 (12 review): read the folder through the same view `cmd_ingest` used. Since
    # 12-19 a dot-named session's source_file and beacon_file rows record the view's
    # underscore names, which do not exist in the operator's folder; read raw, every
    # catalogued file looked missing and the discard guard refused the backfill. An
    # underscore-named folder is yielded unchanged, so that path is exactly as before.
    with engine_view(args.folder, name) as view:
        if not _present_caps(db, view, session_id):
            raise CliError(
                "none of this session's catalogued non-stub .cap files is in the folder;"
                " nothing to parse, nothing was written",
                session_key=existing_key,
            )
        try:
            anchors = prowl_beacons.resolve_backfill_anchors(db, view, session_id)
            result = prowl_beacons.parse_session_beacons(
                db, view, session_id, expected_sha256=anchors["expected"]
            )
        except prowl_beacons.BeaconAnchorError as e:
            raise CliError(str(e), session_key=existing_key) from e

    for w in result["warnings"]:
        print(f"WARNING: {w}", file=sys.stderr)
    by_manifest = sorted(f for f, a in anchors["anchors"].items() if a == "manifest")
    if by_manifest:
        print(
            f"NOTE: {len(by_manifest)} file(s) had no stored hash, so the anchor was the"
            " folder's .sha256 manifest, matched against the integrity the engine"
            f" recorded at ingest: {', '.join(escape_capture(f) for f in by_manifest)}",
            file=sys.stderr,
        )
    if result["counts"] is None:
        raise CliError(
            "the beacon parse did not complete; see the warnings above",
            session_key=existing_key,
        )
    if args.json:
        print(
            json.dumps(
                {
                    "session_key": existing_key,
                    "beacons": result["counts"],
                    "anchors": anchors["anchors"],
                }
            )
        )
    else:
        out = [f"BACKFILL {escape_capture(existing_key)}", format_beacon_line(result["counts"])]
        out.extend(
            f" anchor: {escape_capture(f)} -- {_ANCHOR_LABELS[a]}" for f, a in sorted(anchors["anchors"].items())
        )
        print("\n".join(out))
    return EXIT_OK


def _open_snapshot_ro(path):
    """Open a snapshot read-only and immutable: no -wal/-shm sidecar is ever created (T-17-36)."""
    uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def _snapshot_sessions(path):
    """Display lines for the sessions a snapshot holds, every text escaped (T-17-34)."""
    con = _open_snapshot_ro(path)
    try:
        rows = con.execute(
            "SELECT id, session_key, name FROM session ORDER BY id"
        ).fetchall()
        labels = {}
        has_label = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session_label'"
        ).fetchone()[0]
        if has_label:
            labels = dict(con.execute("SELECT session_key, label FROM session_label"))
    finally:
        con.close()
    lines = []
    for sid, key, name in rows:
        shown = labels.get(key) or name
        lines.append(f"{sid}, {escape_capture(shown)} ({escape_capture(key)})")
    return lines


def _validate_snapshot(path):
    """Refuse a snapshot that is not a readable PROWL database of a known schema (T-17-32)."""
    try:
        con = _open_snapshot_ro(path)
        try:
            verdict = con.execute("PRAGMA quick_check").fetchone()[0]
            has_session = con.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
            ).fetchone()[0]
            version = con.execute("PRAGMA user_version").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error as e:
        raise CliError(
            f"the snapshot {escape_capture(os.path.basename(path))} is not a readable PROWL database: {escape_capture(str(e))}"
        ) from e
    if verdict != "ok":
        raise CliError(
            f"the snapshot {escape_capture(os.path.basename(path))} is not a readable PROWL database: integrity check failed"
        )
    if not has_session:
        raise CliError(
            f"the snapshot {escape_capture(os.path.basename(path))} is not a readable PROWL database: it has no session table"
        )
    if version not in (0, SCHEMA_VERSION):
        raise CliError(
            f"the snapshot {escape_capture(os.path.basename(path))} was built by schema v{version}, this engine"
            f" expects v{SCHEMA_VERSION}"
        )


# 22-04 (KIS-12 / D-549): the whole phantom signature is "a session with zero run rows
# that holds a .kismet source_file". There is deliberately NO condition on f.kind: v1.1
# recorded the file as kind 'other', but the signature must not depend on that. A Phase 23
# Kismet session carries a run row, so the NOT EXISTS clause alone keeps it off the list.
# The .kismet suffix test is applied in Python by prowl_collectors.is_kismet_name so the
# predicate has one owner.
KISMET_PHANTOM_SQL = (
    "SELECT s.id, s.session_key, s.name, f.filename"
    " FROM session s JOIN source_file f ON f.session_id = s.id"
    " WHERE NOT EXISTS (SELECT 1 FROM run r WHERE r.session_id = s.id)"
    " ORDER BY s.id, f.filename"
)


def find_kismet_phantoms(db):
    """Sessions v1.1 created from a Kismet folder: a .kismet file and no run (D-549).

    Opened ``?mode=ro`` so a mistyped path can never create a file.
    """
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = con.execute(KISMET_PHANTOM_SQL).fetchall()
        labels = {}
        has_label = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session_label'"
        ).fetchone()[0]
        if has_label:
            labels = dict(con.execute("SELECT session_key, label FROM session_label"))
    finally:
        con.close()
    found = {}
    for sid, key, name, filename in rows:
        # WR-01: case-insensitive, so a v1.1 phantom from a .KISMET file is listed too.
        if not filename.lower().endswith(prowl_collectors.KISMET_SUFFIX):
            continue
        item = found.setdefault(
            sid,
            {
                "session_id": sid,
                "session_key": key,
                "name": name,
                "label": labels.get(key) or None,
                "files": [],
            },
        )
        item["files"].append(filename)
    return list(found.values())


def cmd_doctor(args):
    """List empty Kismet sessions v1.1 created (KIS-12 / D-549 / D-551).

    Exit 0 whether or not any is found; exit 2 for a missing or non-PROWL database.
    It never creates a database and leaves the database bytes unchanged. On a WAL-mode
    database the read-only open may leave an empty ``-wal`` and a ``-shm`` beside it
    (Phase 22 re-verification W-1); those are SQLite's, not a change to the data.
    """
    db = os.path.realpath(resolve_db_path(args.db))
    if not os.path.exists(db):
        raise CliError(
            f"there is no database at {escape_capture(db)}; doctor never creates one"
        )
    if os.path.getsize(db) == 0:
        raise CliError(
            f"{escape_capture(db)} is empty, so it is not a PROWL database"
        )
    try:
        check_schema_version(db, readonly=True)  # WR-02: never a read-write open
        con = sqlite3.connect(pathlib.Path(db).as_uri() + "?mode=ro", uri=True)
        try:
            tables = {
                r[0]
                for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
        finally:
            con.close()
        if not {"session", "source_file", "run"} <= tables:
            raise CliError(f"{escape_capture(db)} is not a PROWL database")
        phantoms = find_kismet_phantoms(db)
    except sqlite3.DatabaseError as e:
        raise CliError(
            f"{escape_capture(db)} is not a PROWL database: {escape_capture(str(e))}"
        ) from e
    if args.json:
        print(json.dumps({"db": db, "kismet_phantoms": phantoms}))
        return EXIT_OK
    if not phantoms:
        print(f"no empty Kismet sessions from v1.1 in {db}")
        return EXIT_OK
    print(f"{len(phantoms)} empty Kismet session(s) from v1.1 in {db}:")
    for p in phantoms:
        line = f"  session {p['session_id']}: {escape_capture(p['name'])}"
        if p["label"]:
            line += f" (shown as {escape_capture(p['label'])})"
        line += f" key {escape_capture(p['session_key'])}"
        line += f" files {escape_capture(', '.join(p['files']))}"
        print(line)
    print("Remove it now with Delete in the session list (PROWL snapshots the database first).")
    print(
        "To re-ingest it, run `prowl ingest <folder> --db <db> --replace` on its capture"
        " folder; PROWL snapshots the database first."
    )
    return EXIT_OK


def cmd_restore(args):
    """List kept snapshots or restore one over the database (SESS-09 / D-409 / D-420).

    A symlinked --db is resolved once, so snapshots sit beside and restore over the
    real file and the link stays a link (WR-09).
    """
    from backend import limits

    db = os.path.realpath(resolve_db_path(args.db))
    real = db
    forms = [bool(args.snapshot), bool(args.list), bool(args.latest)]
    if sum(forms) != 1:
        raise CliError(
            "restore needs exactly one of: --list, --latest, or a snapshot file"
            " (prowl restore --list --db <db>; prowl restore --latest --db <db>;"
            " prowl restore <snapshot-file> --db <db>)"
        )
    if not args.db and os.environ.get("PROWL_DB") and not args.list:
        raise CliError(
            f"restore resolved its target from $PROWL_DB ({real}); pass --db"
            " explicitly to confirm that is the database you mean to overwrite"
        )
    if args.list:
        snaps = list_snapshots(db)
        if not snaps:
            print(f"no snapshots of {real}")
            return EXIT_OK
        print(
            f"snapshots of {real} (newest first; PROWL keeps {limits.SNAPSHOTS_KEPT}):"
        )
        pattern = _snapshot_regex(db)
        for path in snaps:
            base = os.path.basename(path)
            when = _snapshot_time(pattern.match(base)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            print(f"{base}  {when}")
            try:
                for line in _snapshot_sessions(path):
                    print(f"    {line}")
            except sqlite3.Error as e:
                print(f"    (unreadable: {escape_capture(str(e))})")
        return EXIT_OK

    lock = held_by_server(db)
    if lock:
        raise CliError(
            held_message(db, lock) + " Quit PROWL first." + stale_lock_hint(db, lock)
        )

    if args.latest:
        snaps = list_snapshots(db)
        if not snaps:
            raise CliError(f"no snapshots of {real} to restore")
        chosen = snaps[0]
    else:
        chosen = args.snapshot
        same_dir = os.path.dirname(os.path.realpath(chosen)) == os.path.dirname(real)
        if not (same_dir and _snapshot_regex(db).match(os.path.basename(chosen))):
            raise CliError(
                f"{escape_capture(os.path.basename(chosen))} is not a snapshot of {real}:"
                " a snapshot must sit beside the database and carry its snapshot name"
            )
        if not os.path.isfile(chosen):
            raise CliError(
                f"no such snapshot: {escape_capture(os.path.basename(chosen))}"
            )

    _validate_snapshot(chosen)
    pre = backup_database(db)
    if pre:
        print(f"snapshot of the database as it was before this restore: {pre}")
    restore_database(chosen, db)
    print(f"restored {real} from {os.path.basename(chosen)}")
    try:
        prune_snapshots(db, limits.SNAPSHOTS_KEPT)
    except OSError as e:
        print(
            f"prowl: warning: could not prune old snapshots: {escape_capture(str(e))}",
            file=sys.stderr,
        )
    return EXIT_OK


def main(argv=None):
    """Parse ``argv`` and dispatch, returning one of the three D-35 exit codes.

    Three things an operator or a wrapper script needs to know about how this
    function terminates, in the order they can happen:

    1. ``argparse`` exits the PROCESS directly on a usage error -- it calls
       ``parser.error``, which raises ``SystemExit(2)`` from inside
       ``parse_args``. That path never reaches the ``try`` below and never returns
       a value to this function's caller.
    2. ``CliError``, ``prowl_guards.GuardError`` and ``sqlite3.Error`` are all
       handled here and all return ``EXIT_USAGE``. ``CliError`` is the structural
       failure the CLI itself diagnosed (bad folder, duplicate session, unknown
       schema revision); ``GuardError`` is an operand the shared guards refused
       (D-42/D-45) -- it reaches the SAME presentation and the same exit code, but
       it is a separate class rather than a subclass because D-54 maps it to a 4xx
       at the HTTP boundary while a ``CliError`` from ``check_schema_version`` or
       ``session_position_counts`` maps to a 500, and a shared base would let one
       handler present the server's own broken database as the caller's mistake;
       ``sqlite3.Error`` is the structural failure the DATABASE
       reported, from any of the CLI's own sqlite3 call sites --
       ``check_schema_version``, ``find_session_id``, ``replace_session``,
       ``count_track_sessions``, ``session_position_counts`` and
       ``backup_database``. Before CR-02 was fixed, only the two engine calls sat
       inside a handler, so a corrupt, locked or unopenable database produced a
       raw traceback whose process exit code was 1.
    3. ``EXIT_DATA_QUALITY`` is returned from exactly ONE place in this module --
       ``cmd_ingest``'s final statement, the data-quality tier, reached only when
       ``--strict`` is set and the ingest recorded a warning. That is what makes
       exit 1 mean "the session landed, with warnings" and nothing else: an
       uncaught exception's incidental exit code of 1 can no longer be confused
       with it, because the three classes that reach this boundary are mapped to
       the structural tier instead.

    An exception class nobody anticipated still escapes and still exits 1 with a
    traceback. That residual is recorded as T-02-39 and deliberately accepted: a
    programming bug is not one of D-35's tiers, mapping it to ``EXIT_USAGE``
    would misreport it as a usage error, and ruff's ``BLE001`` rejects the
    ``except Exception`` that would catch it. A bug must stay loud.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    def present_operator_error(e):
        """Present a failure the OPERATOR can fix, and return the structural tier.

        One helper rather than one copy per handler, because the presentation is
        the contract and two copies of a contract drift: the human line always
        goes to stderr; under ``--json`` a machine-readable object goes to stdout
        too, so an ENG-05 test can assert on parsed JSON rather than scraping a
        message (D-03); and ``session_key`` is echoed when the failure knew which
        session identity it was working on, which is the whole reason
        ``reconcile_session_identity`` raises carrying it.

        It is nested inside ``main`` rather than defined at module level because
        ``args`` is the only thing it needs beyond the exception, and a
        module-level helper would have to take it as a second parameter that no
        other caller could ever supply -- the ``--json`` flag exists only once a
        command line has been parsed.

        It is deliberately NOT typed to one exception class: both ``CliError`` and
        ``GuardError`` carry ``session_key`` and stringify to their message alone,
        and that shared SHAPE is what this function depends on. It is not a shared
        BASE CLASS, and nothing here should become one -- see point 2 of ``main``'s
        docstring for what a shared base would let a later handler do.
        """
        print(f"prowl: {e}", file=sys.stderr)
        if getattr(args, "json", False):
            payload = {"error": str(e)}
            if e.session_key:
                payload["session_key"] = e.session_key
            print(json.dumps(payload))
        return EXIT_USAGE

    try:
        if args.command == "ingest":
            return cmd_ingest(args)
        # Inside the SAME `try` as `ingest`, deliberately: `serve` must inherit
        # this boundary's three handlers and `present_operator_error`'s
        # presentation rather than invent a second exit-code policy. That is what
        # makes `check_schema_version`'s CliError exit 2 under `serve` exactly as
        # it does under `ingest`. `present_operator_error` reads
        # `getattr(args, "json", False)`, which is safe when `serve` has no
        # `--json` flag.
        elif args.command == "serve":
            return cmd_serve(args)
        # 07.1-08: the third subcommand, inside the same `try` for the same reason.
        # Its own does-not-silently-exit-zero row is tests/test_beacon_backfill.py::
        # test_backfill_does_not_silently_exit_zero.
        elif args.command == "backfill-beacons":
            return cmd_backfill_beacons(args)
        # 16-03: the fourth subcommand, inside the same `try`. Its own
        # does-not-silently-exit-zero row is tests/test_cli_launch.py::
        # test_launch_does_not_silently_exit_zero.
        elif args.command == "launch":
            return cmd_launch(args)
        # 17-07: the fifth subcommand, inside the same `try`. Its own
        # does-not-silently-exit-zero row is tests/test_cli_restore.py::
        # test_restore_does_not_silently_exit_zero.
        elif args.command == "restore":
            return cmd_restore(args)
        # 22-04: the sixth subcommand, inside the same `try`. Its own
        # does-not-silently-exit-zero row is tests/test_cli_doctor.py::
        # test_doctor_does_not_silently_exit_zero.
        elif args.command == "doctor":
            return cmd_doctor(args)
    except sqlite3.Error as e:
        # CR-02 / T-02-25, and the reason this handler is at the main() boundary
        # rather than beside each call: five of the CLI's six sqlite3 call sites
        # run OUTSIDE cmd_ingest's inner wrap, and three of them
        # (check_schema_version, find_session_id, count_track_sessions) have
        # nothing session-specific to add to the message -- the database path and
        # sqlite3's own text are the whole diagnosis. Wrapping each in place would
        # be five handlers saying the same sentence.
        #
        # The exit code is the point, not the absence of the traceback. Python's
        # default exit code for an uncaught exception is 1, which this phase's D-35
        # contract defines as EXIT_DATA_QUALITY -- "the session landed, with
        # warnings". A CI job branching on the tiers therefore read "database is
        # locked" as a successful ingest of a degraded capture, inverting the
        # meaning of the tier this phase exists to establish. EXIT_USAGE is the
        # structural tier: nothing usable was produced.
        print(f"prowl: database error: {e}", file=sys.stderr)
        if getattr(args, "json", False):
            # T-02-26: under --json this whole failure class previously printed
            # NOTHING to stdout, so a caller parsing the D-34 contract got an
            # empty string rather than an error object. No session_key: a
            # database-level failure may not have reached a session at all.
            print(json.dumps({"error": f"database error: {e}"}))
        return EXIT_USAGE
    except CliError as e:
        return present_operator_error(e)
    except GuardError as e:
        # D-42/D-45: the guard owns the truth, this boundary owns the presentation.
        # A separate arm rather than a wider one -- `GuardError` is deliberately NOT
        # a `CliError` (see point 2 above), so `except (CliError, GuardError)` would
        # only be legal here by accident of both classes having the same attributes,
        # and the two arms are what make the split visible at the boundary that
        # depends on it. `except Exception` is not an option either: ruff's BLE001
        # rejects it and T-02-39 requires a bug to stay loud.
        return present_operator_error(e)
    # IN-01: no `parser.error(...)` tail beneath this block. `add_subparsers(
    # dest="command", required=True)` guarantees `args.command` is one of the
    # registered subcommands -- "ingest", since plan 05-07 "serve", and since
    # plan 07.1-08 "backfill-beacons", since plan 16-03 "launch", since plan 17-07 "restore", since plan 22-04 "doctor" -- and
    # argparse exits the process itself on anything else, so both that call and
    # the `return EXIT_USAGE` beneath it were unreachable, the second doubly so
    # (`parser.error` raises SystemExit). They are deleted rather than kept as
    # defence, because dead code that claims to handle a case reads, in review,
    # as evidence the case is handled.
    #
    # What replaces that guarantee is an INVARIANT this file cannot enforce on
    # its own: every subcommand registered in `build_parser` must have a dispatch
    # arm inside the `try` above. There is no `else` here, so a subcommand that
    # is registered and NOT dispatched makes `main` return `None`, which
    # `sys.exit(None)` turns into exit 0 -- a command that runs, reports success
    # to the shell, and did nothing at all. `tests/test_cli_serve.py::
    # test_serve_does_not_silently_exit_zero` is what enforces the invariant for
    # `serve`, and `tests/test_beacon_backfill.py::
    # test_backfill_does_not_silently_exit_zero` for `backfill-beacons`; every one
    # `launch` has tests/test_cli_launch.py::test_launch_does_not_silently_exit_zero, and `restore` has
    # tests/test_cli_restore.py::test_restore_does_not_silently_exit_zero, and `doctor` has
    # tests/test_cli_doctor.py::test_doctor_does_not_silently_exit_zero;
    # every one of the six subcommands needs its own such row, because `--help` passing
    # proves only that the PARSER knows the name.


if __name__ == "__main__":
    raise SystemExit(main())
