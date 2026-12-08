"""PROWL collector detection: which tool wrote a capture folder, and what to do about it.

This module lives at the repository ROOT, like ``prowl_guards`` and ``prowl_beacons``,
because the CLI and the API both call it and neither may depend on the other. The root
is the only place both can import from. ``pyproject.toml`` declares it in
``py-modules``, which is what makes ``import prowl_collectors`` resolve from any
working directory (the editable install must be re-run when that list changes).

Why the name is ``prowl_collectors`` and not ``collectors``: the editable install's
finder is APPENDED to ``sys.meta_path``, so a site-packages distribution owning a
colliding top-level name WINS the import. A bare ``collectors`` exists on PyPI;
``prowl-collectors`` / ``prowl_collectors`` measured 404. The name alone is not the
guard: ``tests/test_kismet_detection.py`` asserts the module resolves inside this
repository.

The one import from the package, ``backend.capture_text.escape_capture``, does not
break the no-web-layer rule: ``backend/capture_text.py`` is a stdlib-only leaf and
``backend/__init__.py`` imports nothing, so no fastapi, starlette, sqlalchemy or
uvicorn module is loaded. This module never imports ``cli`` (``backend/config.py``
imports ``cli``, and ``cli`` imports this module: a cycle) and never imports
``backend.staging`` (staging imports its constants FROM here).

Decisions recorded here (Phase 22):

* ``RUN_SUFFIXES`` has exactly one definition, in this module; ``backend/staging.py``
  imports it. The collector gate needs the airodump per-increment suffixes and cannot
  import staging.
* ``SUPPORTED_DB_VERSIONS`` is an allowlist of ``{9}``. Versions 5 to 8 are refused:
  no capture of those versions exists to validate a reader against.
* A bare ``.kismet`` with no ``.meta`` and no ``--name`` is left to ``derive_name``'s
  existing exit-2 "pass --name" refusal.
* No manifest, or a manifest that does not list the file, skips the hash step. That
  is safe because the opener cannot write; the size-and-mtime stability promise is
  kept by ``engine.kismet.read_capture``'s stat-before/after check (IN-03).

Every refusal is a ``CollectorRefusal`` raised through ``_refuse``, which escapes every
string operand and ends the message by saying nothing was written (D-542).
"""

import os
import sqlite3

from backend.capture_text import escape_capture
from engine.ingest import parse_meta, sha256
from engine.kismet import (
    SIDECAR_SUFFIXES,
    KismetCaptureRefused,
    KismetHardeningUnavailable,
    KismetOpenRefused,
    open_readonly,
    read_capture,
)
from prowl_beacons import _read_manifest
from prowl_guards import GuardError

KISMET_SUFFIX = ".kismet"

# The two capture families a session can belong to (D-574); sorted for stable output.
COLLECTOR_KINDS = ("airodump", "kismet")

SQLITE_MAGIC = b"SQLite format 3" + bytes(1)

RUN_SUFFIXES = (
    ".cap",
    ".csv",
    ".gps",
    "_log.csv",
    ".log.csv",
    "_kismet.netxml",
    ".kismet.netxml",
)
"""The per-increment files, with BOTH filename variants -- D-49, spec line 126.

The collector writes ``_log.csv`` / ``_kismet.netxml`` on disk while the integrity
manifest lists ``.log.csv`` / ``.kismet.netxml``; ``engine/ingest.py`` line 140
translates between them with a ``.replace`` pair precisely because both spellings
are real. Accepting only one variant would refuse a legitimately named file, which
is why "both filename variants" is a NAMED guardrail rather than a nicety.

Staging only ACCEPTS both spellings; it does not rename. The engine reads only the
underscore spelling, and ``cli.engine_view`` (not staging) maps a dot-named session to
it at ingest time. An upload carrying both spellings of one file is refused up front.
"""

SUPPORTED_DB_VERSIONS = frozenset({9})
"""Kismet db versions this build reads. 9 is the real fixture (Kismet 2025.09.0); 10
awaits review (D-547, deferred); everything else is refused by name."""

REVIEW_DB_VERSION = 10


class CollectorRefusal(GuardError):
    """A capture folder this build refuses to ingest, with the reason as a short key.

    Subclassing ``GuardError`` means ``cli.main``'s ``except GuardError`` arm (exit 2)
    and ``backend/app.py``'s ``guard_error_handler`` (400, tier 2, operand echoed) both
    apply with no edit. ``GuardError`` and ``CliError`` stay unrelated.
    """

    def __init__(self, message, reason):
        super().__init__(message, operand="collector")
        self.reason = reason


_REFUSALS = {
    "sidecar": "{file} has a SQLite {sidecar} file beside it, so the capture was not"
    " closed cleanly; copy the folder and recover the copy, never the original",
    "many": "the folder holds {count} .kismet files ({files}); this version ingests"
    " one .kismet per session",
    "mixed": "the folder mixes collectors: {file} is a native Kismet capture and"
    " {increment} is an airodump increment; split them into separate folders",
    "tool_disagrees": "{meta} says tool={tool} but the folder holds the native Kismet"
    " capture {file}; the collector cannot be decided",
    "meta_says_kismet": "{meta} says tool=kismet but the folder holds no .kismet file",
    "kismet_case": "{file} looks like a Kismet capture with a suffix that is not"
    " lowercase; rename it to end in .kismet so the collector can be decided",
    "meta_unreadable": "{meta} could not be read ({why}), so the collector cannot be"
    " cross-checked",
    "not_sqlite": "{file} ends with .kismet but is not a SQLite database",
    "manifest_ambiguous": "the folder holds {count} .sha256 manifests ({files}); which"
    " one covers {file} cannot be told",
    "manifest_unreadable": "the manifest {manifest} could not be read ({why})",
    "hash_mismatch": "{file} does not match its entry in {manifest}",
    "unreadable": "{file} could not be read as a Kismet database ({why})",
    "no_kismet_table": "{file} is a SQLite database with no KISMET table, so it is not"
    " a Kismet capture",
    "bad_kismet_row": "{file} has a KISMET table that does not describe a Kismet log"
    " ({why})",
    "quick_check": "{file} failed SQLite's integrity check ({why})",
    "db_version": "{file} is Kismet db v{db_version}; this version of PROWL reads db v9"
    " only",
    "db_version_review": "{file} is Kismet db v{db_version}, which has not been reviewed"
    " yet; this version of PROWL reads db v9 only",
    "missing_table": "{file} (Kismet {kismet_version}, db v{db_version}) has no {table}"
    " table, so it holds nothing to ingest",
    "missing_columns": "{file} (Kismet {kismet_version}, db v{db_version}) lacks the"
    " {table} column(s) PROWL reads: {columns}",
    "db_version_changed": "{file} reported Kismet db v{db_version} when it was read,"
    " which differs from the version checked a moment earlier; copy the folder and"
    " ingest the copy",
    "bad_device_record": "{file} holds a {kismet_type} device record PROWL cannot read"
    " ({why})",
    "capture_changed": "{file} changed while it was being read; copy the folder and"
    " ingest the copy",
    "hardening_unavailable": "{file} is a native Kismet capture, but opening it safely"
    " needs Python 3.12 or newer for SQLite hardening (this is Python {python}); PROWL"
    " never opens a capture without it",
}


def _refuse(reason, **fmt):
    # D-542: every str operand is escaped before it reaches the template, and the
    # message always ends by saying nothing was written.
    fmt = {k: escape_capture(v) if isinstance(v, str) else v for k, v in fmt.items()}
    raise CollectorRefusal(
        _REFUSALS[reason].format(**fmt) + "; nothing was written to the database",
        reason,
    )


def is_kismet_name(name):
    """True only for an exact, case-sensitive ``.kismet`` suffix (the D-546 trap).

    ``a-01.kismet.netxml`` and ``a-01_kismet.netxml`` are airodump files and are False.
    """
    return name.endswith(KISMET_SUFFIX)


def is_kismet_session_file(filename, kind, session_has_run):
    """True when this ``source_file`` row makes its session a Kismet session (D-604).

    The one collector-family predicate (BE-WR-03): ``backend.queries`` (D-574) and
    ``cli.session_collector`` (D-564) both call it, so the read layer and the CLI cannot
    disagree. A row counts only when its name ends in ``.kismet`` (any case, the
    ``.kismet.netxml`` / ``_kismet.netxml`` trap still False) and it is one of the two
    real Kismet shapes:

    - a v2.0 capture row, recorded with kind ``'kismet'`` by ``engine/kismet.py``;
    - a v1.1 phantom, a session with no run rows at all (prowl doctor's signature).

    A stray ``.kismet`` recorded as kind ``'other'`` on a session WITH runs is a v1.1
    airodump session, and stays airodump.
    """
    return is_kismet_name((filename or "").lower()) and (
        kind == "kismet" or not session_has_run
    )


def is_kismet_case_variant(name):
    """True for ``.KISMET`` / ``.Kismet`` and every other non-lowercase spelling (WR-01).

    On a case-insensitive volume such a file is still a Kismet capture, but
    ``is_kismet_name`` is False for it; ``detect`` refuses it rather than routing the
    folder as airodump. Lowering keeps the D-546 trap: ``.kismet.netxml`` and
    ``_kismet.netxml`` still do not end with ``.kismet``.
    """
    return name.lower().endswith(KISMET_SUFFIX) and not is_kismet_name(name)


def is_kismet_sidecar(name):
    """True for ``<x>.kismet-journal`` / ``-wal`` / ``-shm``."""
    return any(name.endswith(KISMET_SUFFIX + s) for s in SIDECAR_SUFFIXES)


def _is_airodump_increment(entry, name):
    """True for ``{name}-NN<run suffix>``, the airodump per-increment files."""
    if not entry.startswith(f"{name}-"):
        return False
    rest = entry[len(name) + 1 :]
    return (
        len(rest) > 2
        and rest[0] in "0123456789"
        and rest[1] in "0123456789"
        and rest[2:] in RUN_SUFFIXES
    )


def detect(folder, name):
    """Decide which collector wrote ``folder``: ``"airodump"``, ``"kismet"``, or refuse.

    Gate order, first structural reason wins: sidecar, case-variant suffix
    (``kismet_case``, WR-01; with no lowercase capture it is the only check), many,
    mixed, tool disagreement, SQLite magic, manifest hash, content, db_version, then
    ``"kismet"``. D-543 permits reordering the middle steps: mixed and tool need
    no evidence bytes, so they precede magic and hash; magic precedes hash because it
    reads 16 bytes where the hash reads 115 MB. Sidecars stay first.

    Opens no database except through ``_read_kismet_header``, and runs before any
    PROWL database access (D-540).
    """
    entries = sorted(os.listdir(folder))
    candidates = [e for e in entries if is_kismet_name(e)]
    sidecars = [e for e in entries if is_kismet_sidecar(e)]
    metas = [e for e in entries if e.startswith(f"{name}-") and e.endswith(".meta")]
    variants = [e for e in entries if is_kismet_case_variant(e)]

    if not candidates and not sidecars:
        # WR-01: a case-variant suffix is refused by name alone, before any .meta is
        # read, so a folder with no tool= line cannot route as airodump.
        if variants:
            _refuse("kismet_case", file=variants[0])
        for meta in metas:
            try:
                tool = parse_meta(os.path.join(folder, meta)).get("tool")
            except (OSError, ValueError):
                # The existing airodump path reports an unreadable .meta exactly as
                # before (Pitfall 7).
                return "airodump"
            if tool == "kismet":
                _refuse("meta_says_kismet", meta=meta)
        return "airodump"

    # Step 1: sidecar. No open, stat or read of the .kismet happens before this.
    if sidecars:
        s = sidecars[0]
        suffix = next(x for x in SIDECAR_SUFFIXES if s.endswith(KISMET_SUFFIX + x))
        _refuse("sidecar", file=s[: -len(suffix)], sidecar=suffix)

    # Step 1b: a case-variant suffix beside a lowercase capture (WR-01). Name only.
    if variants:
        _refuse("kismet_case", file=variants[0])

    # Step 2: many.
    if len(candidates) > 1:
        _refuse("many", count=str(len(candidates)), files=", ".join(candidates))

    # Step 3: mixed, then tool cross-check.
    for entry in entries:
        if _is_airodump_increment(entry, name):
            _refuse("mixed", file=candidates[0], increment=entry)
    for meta in metas:
        try:
            tool = parse_meta(os.path.join(folder, meta)).get("tool")
        except (OSError, ValueError) as e:
            _refuse("meta_unreadable", meta=meta, why=type(e).__name__)
        if tool is not None and tool != "kismet":
            _refuse("tool_disagrees", meta=meta, tool=tool, file=candidates[0])

    # Step 4: SQLite magic (16 bytes, cheap).
    kismet = candidates[0]
    path = os.path.join(folder, kismet)
    try:
        with open(path, "rb") as f:
            head = f.read(len(SQLITE_MAGIC))
    except OSError as e:
        _refuse("unreadable", file=kismet, why=type(e).__name__)
    if head != SQLITE_MAGIC:
        _refuse("not_sqlite", file=kismet)

    # Step 5: manifest hash, when the session manifest lists this file.
    manifests = [
        e for e in entries if e.startswith(f"{name}-") and e.endswith(".sha256")
    ]
    if len(manifests) > 1:
        _refuse(
            "manifest_ambiguous",
            count=str(len(manifests)),
            files=", ".join(manifests),
            file=kismet,
        )
    if manifests:
        try:
            listed = _read_manifest(os.path.join(folder, manifests[0]))
        except (OSError, ValueError) as e:
            _refuse("manifest_unreadable", manifest=manifests[0], why=type(e).__name__)
        expected = listed.get(kismet) or listed.get("*" + kismet)
        if expected is not None:
            try:
                actual = sha256(path)
            except OSError as e:
                _refuse("unreadable", file=kismet, why=type(e).__name__)
            if actual.lower() != expected.lower():
                _refuse("hash_mismatch", file=kismet, manifest=manifests[0])

    # Steps 6 and 7: content through the one opener, then the db version.
    _kismet_version, version = _read_kismet_header(path)
    ok = (
        isinstance(version, int)
        and not isinstance(version, bool)
        and version in SUPPORTED_DB_VERSIONS
    )
    if not ok:
        is_review = (
            isinstance(version, int)
            and not isinstance(version, bool)
            and version == REVIEW_DB_VERSION
        )
        _refuse(
            "db_version_review" if is_review else "db_version",
            file=kismet,
            db_version=str(version),
        )

    # 23-06: Phase 22's step 8 refusal becomes the route (D-540: every structural
    # refusal above is unchanged).
    return "kismet"


def kismet_capture_path(folder):
    """The folder's one ``.kismet`` file, as a path (detect guaranteed exactly one)."""
    found = [e for e in sorted(os.listdir(folder)) if is_kismet_name(e)]
    if len(found) != 1:
        raise AssertionError(
            "kismet_capture_path requires a folder detect() accepted as kismet"
            f" (exactly one .kismet), found {len(found)}"
        )
    return os.path.join(folder, found[0])


def read_kismet(folder):
    """Read and validate the folder's Kismet capture; refusals are CollectorRefusal.

    Runs before any PROWL database access, snapshot or delete.
    """
    path = kismet_capture_path(folder)
    file = os.path.basename(path)
    try:
        return read_capture(path)
    except KismetHardeningUnavailable as e:
        _refuse("hardening_unavailable", file=file, python=str(e.args[0]))
    except KismetOpenRefused as e:
        _refuse("sidecar", file=file, sidecar=str(e.args[0]))
    except KismetCaptureRefused as e:
        _refuse(
            e.args[0],
            file=file,
            **{k: str(v) for k, v in e.args[1].items() if k != "file"},
        )
    except sqlite3.Error as e:
        _refuse("unreadable", file=file, why=str(e))
    except OSError as e:
        _refuse("unreadable", file=file, why=type(e).__name__)


def _read_kismet_header(path):
    """Read ``(kismet_version, db_version)`` from a ``.kismet``; the ONLY opener call.

    Every failure becomes a ``CollectorRefusal``: a crafted or damaged capture must
    never surface as a raw ``sqlite3.Error`` (Pitfall 4).
    """
    file = os.path.basename(path)
    try:
        con = open_readonly(path)
    except KismetHardeningUnavailable as e:
        _refuse("hardening_unavailable", file=file, python=str(e.args[0]))
    except KismetOpenRefused as e:
        _refuse("sidecar", file=file, sidecar=e.args[0])
    except sqlite3.Error as e:
        _refuse("unreadable", file=file, why=str(e))
    try:
        found = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'KISMET'"
        ).fetchone()[0]
        if found == 0:
            _refuse("no_kismet_table", file=file)
        rows = con.execute(
            "SELECT kismet_version, db_version, db_module FROM KISMET"
        ).fetchall()
        if len(rows) != 1:
            _refuse("bad_kismet_row", file=file, why=f"{len(rows)} rows")
        kismet_version, version, module = rows[0]
        if module != "kismetlog":
            _refuse("bad_kismet_row", file=file, why="db_module " + str(module))
        verdict = con.execute("PRAGMA quick_check").fetchone()[0]
        if verdict != "ok":
            _refuse("quick_check", file=file, why=str(verdict))
    except sqlite3.Error as e:
        _refuse("unreadable", file=file, why=str(e))
    finally:
        con.close()
    return kismet_version, version
