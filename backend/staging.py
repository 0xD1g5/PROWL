"""Staging for the upload route: an allowlist, binary writes, and a ``finally``.

**Why an allowlist and not a sanitiser.** ``engine/ingest.py`` line 134 globs
``{upl}/{name}-*`` and turns EVERY match into a ``source_file`` row, with the kind
mapping at 136-140 falling through to ``kind='other'`` for anything it does not
recognise. On the folder route the operator owns the directory; on the UPLOAD route
the client chooses both the names and the count, so the staging directory's CONTENTS
are part of the record. A part named ``ref-drive-EVIL`` does not need to escape
the directory to do damage -- it only needs to be in it, and it lands in the record
as ``source_file kind='other'``. That is D-49, and it is why the control here is an
allowlist of expected suffixes rather than a filter of forbidden shapes.

**Why ``os.path.basename`` alone is not the control.** Measured on this platform
(CPython 3.14, POSIX)::

    os.path.basename('../evil')    -> 'evil'          reduced
    os.path.basename('..\\evil')   -> '..\\evil'      UNCHANGED
    os.path.basename('')           -> ''              UNCHANGED
    os.path.basename('.')          -> '.'             UNCHANGED

A backslash is a legal POSIX filename character, so the second row is not traversal
and not neutralised either -- it is simply passed through. A reader who sees only
``basename`` will believe traversal is handled; three of those four rows say it is
not. What actually refuses all four is the ``{name}-`` prefix plus the suffix
allowlist, applied to the basename, BEFORE the first ``open``.

**Why staging lives inside the capture root.** D-50: ``<root>/.staging/<uuid4>/``.
Putting it outside the root would mean ``backend.config.confine_to_capture_root``
had to grow a bypass parameter for the upload route, and a bypass parameter on a
guard is how a guard comes to cover one caller and not another. Inside the root it
keeps ONE unconditional signature. The paired half lives in ``backend/config.py``,
which REFUSES the ``.staging`` subtree to the folder route (T-03-04) -- so a caller
cannot name another request's staging directory as a capture folder. Read the two
decisions together; neither is sufficient alone.

**Why teardown is a ``finally``.** CR-03's class-enumerated ``except`` had three
measured escapes, including ``KeyboardInterrupt``, which is not an ``Exception``
subclass and which arrives from the ROUTINE D-31 interruption. A ``finally`` covers
``BaseException``, names no class, and satisfies ruff ``BLE001`` with no ``noqa``.

**No path is named through ``os.path.realpath`` in any message here.** 03-03
measured that ``realpath`` inside a refusal f-string raises
``ValueError: embedded null character in path`` on exactly the input the guard
exists to refuse -- and an HTTP body carries ``\\u0000`` where ``execve`` could not.
An upload filename is reported with ``!r`` alone, which needs no syscall at all.
Where a real PATH must be named (the teardown's failure log), it goes through
``prowl_guards._named_path``, which is the only permitted spelling in this project.
"""

import logging
import os
import pathlib
import shutil
import uuid

from backend.capture_text import escape_capture
from backend.config import STAGING_DIRNAME
from engine.kismet import SIDECAR_SUFFIXES
from prowl_collectors import KISMET_SUFFIX, RUN_SUFFIXES, SQLITE_MAGIC, is_kismet_name
from prowl_guards import _UNSAFE_NAME, GuardError, _named_path

_LOG = logging.getLogger(__name__)

SESSION_SUFFIXES = (".meta", ".sha256", ".gpsjson", KISMET_SUFFIX)
"""The four once-per-session files: meta, manifest, GPS track, and a native Kismet capture (D-541; more than one .kismet is refused later by prowl_collectors.detect, D-548)."""

# RUN_SUFFIXES is owned by prowl_collectors (22-02): the collector gate needs it and cannot import staging.

ALLOWED_SUFFIXES = SESSION_SUFFIXES + RUN_SUFFIXES

MAX_INCREMENTS = 99
"""The engine's own ceiling, read off its glob: ``{name}-[0-9][0-9].cap``.

Two digit positions, so increment ``-99`` is the last one ``engine/ingest.py`` line
128 can discover. This is not a policy number chosen here; it is the engine's, and
if the engine's glob ever grew a third digit this constant is the single place that
would have to follow.
"""

MAX_FILES = len(SESSION_SUFFIXES) + len(RUN_SUFFIXES) * MAX_INCREMENTS
"""The file-count ceiling, DERIVED from the allowlist above -- D-51, T-03-11.

Computed at import time, never written down as an integer. An eighth suffix moves
the ceiling automatically; a magic number is exactly what D-51 rules out, because a
written-down ceiling goes stale the moment the allowlist changes and nothing fails.

That is not hypothetical here. ``03-RESEARCH.md:686-688`` derives ``3 + 5x99 = 498``
from FIVE per-increment suffixes, while that same document's own code example at
``:1151-1155`` gives ``RUN_SUFFIXES`` SEVEN members once D-49's both-variants rule
is applied -- so the written figure was stale against the document that carried it,
and the plan's anti-magic-number criterion pinned the wrong integer. The criterion
now asserts that no integer literal in this file equals the COMPUTED ``MAX_FILES``,
which cannot go stale for the same reason the derivation cannot.

ref-drive's measured 8 files for one increment (3 + 5) is a real-capture observation,
not the ceiling: an increment PRODUCES five files while seven basenames are
ACCEPTABLE, since the two variant spellings are alternatives, not additions.
"""


def _require_allowed(base, name):
    """Return ``base`` if the allowlist accepts it for session ``name``; else raise.

    Four refusals, in order, each naming the operand ``"upload filename"``:

    1. A path separator or glob metacharacter anywhere in the basename. The class is
       ``prowl_guards._UNSAFE_NAME``, IMPORTED rather than re-spelled -- a second
       copy of a character class is a second place for a fix to be missing (the
       reason ``backend/config.py`` imports ``_named_path`` instead of re-deriving
       it). This is what refuses ``..\\evil``, whose basename ``os.path.basename``
       returns UNCHANGED on POSIX, and a residual shape the suffix check alone would
       let through: ``synth-01\\evil.cap`` both starts with the prefix and ends with
       an allowed suffix, and would otherwise be written as a single oddly named
       file that ``engine/ingest.py``'s glob would then record.
    2. A basename that does not begin with ``{name}-``. This is what refuses the
       empty string and ``.``, neither of which ``basename`` alters.
    3. A SQLite sidecar of a Kismet capture (``.kismet-journal``, ``-wal``, ``-shm``),
       refused with its own message (D-541) before the generic suffix check.
    4. A basename that does not end with one of the allowed suffixes. This is the
       ``ref-drive-EVIL`` shape -- correct prefix, no accepted suffix, and
       ``kind='other'`` in the record if it were ever staged.

    Per CONTEXT's deferred sub-question 4, answered in the conservative direction:
    the refusal names the rejected suffix CLASS and the COUNTS, and quotes the
    filename only through ``escape_capture`` (D-372). A filename is caller-supplied
    and untrusted; echoing it raw into an error body is not warranted, and
    ``escape_capture`` is the one vocabulary every guard in this project uses.
    """
    if _UNSAFE_NAME.search(base):
        raise GuardError(
            f"upload filename '{escape_capture(base)}' carries a path separator, a glob"
            " metacharacter or a NUL; a staged filename is a plain basename, never"
            " a path -- upload the file under the name the collector wrote",
            operand="upload filename",
        )
    if not base.startswith(f"{name}-"):
        raise GuardError(
            f"upload filename '{escape_capture(base)}' does not begin with the session name"
            f" '{escape_capture(name)}' followed by '-'; every file this session accepts is"
            " discovered by that prefix -- upload the files the collector wrote for"
            " this session, or ingest under the name they actually carry",
            operand="upload filename",
        )
    if any(base.endswith(KISMET_SUFFIX + sidecar) for sidecar in SIDECAR_SUFFIXES):
        raise GuardError(
            f"upload filename '{escape_capture(base)}' is a SQLite -journal, -wal or -shm"
            " sidecar; upload a closed .kismet capture without its sidecars (copy the"
            " folder and recover the copy, never the original)",
            operand="upload filename",
        )
    if not base.endswith(ALLOWED_SUFFIXES):
        raise GuardError(
            f"upload filename '{escape_capture(base)}' ends with no accepted suffix; this route"
            f" accepts {len(ALLOWED_SUFFIXES)} suffixes"
            f" ({len(SESSION_SUFFIXES)} once-per-session,"
            f" {len(RUN_SUFFIXES)} per-increment including both filename variants)"
            " -- every staged file becomes a source_file row, so a file that is not"
            " one of them would enter the record as kind='other'; upload only the"
            " capture files themselves",
            operand="upload filename",
        )
    return base


def _refuse_both_spellings(bases):
    """Refuse an upload holding both spellings of one increment's log or netxml."""
    present = set(bases)
    for base in bases:
        for dot, under in (
            (".log.csv", "_log.csv"),
            (".kismet.netxml", "_kismet.netxml"),
        ):
            if base.endswith(dot) and base[: -len(dot)] + under in present:
                rk = base[: -len(dot)]
                raise GuardError(
                    f"upload carries both {escape_capture(rk)}{dot} and {escape_capture(rk)}{under}; keep the one"
                    " the collector wrote and remove the other",
                    operand="upload filename",
                )


def stage_part(upload, name, dest_dir):
    """Write one uploaded part into ``dest_dir`` under its allowlisted basename.

    The ORDER is the control and is asserted structurally over the AST, not only by
    behaviour: ``os.path.basename`` first, then ``_require_allowed``, then -- and
    only then -- ``open``. A behaviour test alone was measured insufficient for
    exactly this shape of question (mutation M3c: a reordering that both behaviour
    tests still passed), so ``tests/test_backend_staging.py`` reads the call sites'
    ``(lineno, col_offset)`` as well as the refusals.

    Binary mode is MANDATORY. The fixture ``.cap`` and ``_log.csv`` bytes carry CRLF,
    deliberately preserved since Phase 01; text-mode newline translation would
    rewrite them, and the integrity manifest is the detector -- ``files_verified``
    would drop below the 7/7 the ref-drive gate pins. ``shutil.copyfileobj`` streams the
    part rather than buffering it, which is D-51's half of the same write.
    """
    base = os.path.basename(upload.filename or "")
    _require_allowed(base, name)
    target = os.path.join(str(dest_dir), base)
    with open(target, "wb") as handle:  # "wb": CRLF must survive verbatim
        shutil.copyfileobj(upload.file, handle)
    return target


def stage_upload(uploads, name, capture_root):
    """Stage every part into a fresh ``<root>/.staging/<uuid4>/`` and return its path.

    Two things happen BEFORE the staging directory is created, and both are the
    point:

    * the COUNT is measured against ``MAX_FILES`` (T-03-11), and
    * every filename is run through the allowlist.

    Validating all the names up front is what makes "a rejected upload leaves the
    staging directory EMPTY" true of the REQUEST and not merely of the part: a bad
    name in position three would otherwise leave parts one and two on disk inside
    the capture root, which is precisely the residue T-03-19 is about.
    ``stage_part`` re-checks each name anyway -- a guard that trusts its caller to
    have already checked is not a guard.

    The directory is created with ``exist_ok=False`` on a ``uuid4`` name, so two
    concurrent requests cannot share one, and ``parents=True`` creates the
    ``.staging`` root on first use rather than requiring a fixture or an installer
    to have made it.

    Staging INSIDE the capture root is D-50. It is what lets
    ``backend.config.confine_to_capture_root`` keep one unconditional signature with
    no bypass flag; the paired constraint is that the same function REFUSES the
    ``.staging`` subtree to the folder route (T-03-04), so a caller cannot ingest
    another request's staging directory. Confinement itself never runs on this path
    -- 03-16 declares the upload entry point exempt by construction, because the
    server chooses this path and no caller supplies it.
    """
    if len(uploads) > MAX_FILES:
        raise GuardError(
            f"upload carries {len(uploads)} files, above the {MAX_FILES} this route"
            f" accepts ({len(SESSION_SUFFIXES)} once-per-session plus"
            f" {len(RUN_SUFFIXES)} per-increment across at most"
            f" {MAX_INCREMENTS} increments) -- upload one session at a time, or"
            " ingest the folder in place with the folder route",
            operand="upload count",
        )
    bases = [os.path.basename(upload.filename or "") for upload in uploads]
    for base in bases:
        _require_allowed(base, name)
    _refuse_both_spellings(bases)
    for base, upload in zip(bases, uploads, strict=True):
        if is_kismet_name(base):
            head = upload.file.read(len(SQLITE_MAGIC))
            upload.file.seek(0)
            if head != SQLITE_MAGIC:
                raise GuardError(
                    f"upload filename '{escape_capture(base)}' ends with .kismet but is not a SQLite database",
                    operand="upload filename",
                )

    staging_dir = pathlib.Path(capture_root) / STAGING_DIRNAME / uuid.uuid4().hex
    staging_dir.mkdir(parents=True, exist_ok=False)
    for upload in uploads:
        stage_part(upload, name, staging_dir)
    return str(staging_dir)


def teardown(staging_dir):
    """Remove the staging tree. Returns True once it is gone, False if it survived.

    Never raises, and that is deliberate rather than lax: this runs from a
    ``finally``, and an exception raised there would REPLACE the in-flight error
    with its own -- the masking harm ``cli.py`` reproduced inside the fix for it
    (an ``UnboundLocalError`` from the recovery block swallowed the ``CliError`` it
    was recovering from). A removal that genuinely fails is recorded loudly and the
    original failure is allowed to continue outward.

    ``None`` is accepted and is the normal case when staging never got as far as
    creating a directory; there is nothing to remove and nothing to report.
    """
    if staging_dir is None:
        return True
    shutil.rmtree(staging_dir, ignore_errors=True)
    if os.path.exists(staging_dir):
        # _named_path, not os.path.realpath: see this module's docstring.
        _LOG.error(
            "staging directory %s could not be removed; it is inside the capture"
            " root and the folder route refuses the .staging subtree, but it will"
            " not clear itself -- remove it by hand",
            _named_path(str(staging_dir)),
        )
        return False
    return True


def stage_and_consume(uploads, name, capture_root, consume):
    """Stage, hand the staging path to ``consume``, and tear the tree down always.

    The three names the ``finally`` reads are initialised at the TOP LEVEL of this
    function, before anything can fail, and none of them is defensive noise:

    * ``staging_dir`` -- ``None`` until ``stage_upload`` returns, which is exactly
      the window in which a refusal happens.
    * ``staged`` -- the basenames actually written, so an aborted upload can say
      WHAT it discarded.
    * ``completed`` -- assigned ``True`` as the LAST statement of the protected
      ``try``, so on every failure path it is still ``False``.

    ``completed`` is the one that has already gone wrong once in this project:
    unbound, ``cli.py``'s ``finally`` raised ``UnboundLocalError``, that exception
    MASKED the in-flight error, and no recovery ran at all -- the fix reproduced
    the defect it was fixing. Initialising here is the whole remedy.

    **There is deliberately no ``except`` clause.** Not a narrow one, not a tuple.
    The set of things that can go wrong between creating a directory inside the
    capture root and finishing with it is not enumerable, and CR-03 measured three
    escapes through a class-enumerated ``except`` -- including ``KeyboardInterrupt``,
    which is not an ``Exception`` subclass and is the routine D-31 interruption. If
    a later plan adds an ``except`` beside this ``finally`` for MESSAGE QUALITY, it
    must say so in a comment: the ``finally`` is the safety mechanism, and an
    ``except`` next to it must never be read as one.
    """
    staging_dir = None
    staged = ()
    completed = False
    try:
        staging_dir = stage_upload(uploads, name, capture_root)
        staged = tuple(sorted(os.listdir(staging_dir)))
        result = consume(staging_dir)
        completed = True
    finally:
        teardown(staging_dir)
        if not completed and staged:
            _LOG.warning(
                "discarded %d staged file(s) from an upload that did not complete:"
                " %s",
                len(staged),
                ", ".join(escape_capture(s) for s in staged),
            )
    return result
