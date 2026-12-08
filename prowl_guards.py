"""PROWL operand guards, shared by every entry point that reaches the glob sinks.

This module lives at the repository ROOT, not at ``backend/guards.py``, for the same
reason ``cli.py``'s own module docstring gives for its placement: ``cli.py`` is a
*wrapper* around the validated engine (spec section 4, decision D-33) and a
command-line wrapper that imported its guards from ``backend`` would depend on the web
layer to run. The root is the only place both the CLI and the API can import from
without either one depending on the other. ``pyproject.toml`` declares it in
``py-modules`` alongside ``cli``, which is what makes ``import prowl_guards`` resolve
from any working directory rather than only from the repository root.

``engine/ingest.py`` keeps its own MIRRORED copy of these rules and imports nothing
from here. That is not an oversight and not debt: spec sections 4 and 6, decision D-33
and the four D-37 byte-identity pins forbid ``engine/`` depending on the CLI wrapper,
and the reason D-33 gave -- ``engine/`` stays importable and testable with no argparse,
no stdout contract and no exit-code policy of its own -- is still binding. The mirror
stays mirrored; ``tests/test_guardrails.py``'s cross-entry-point parity table is what
keeps the two copies agreeing.

Why the name is ``prowl_guards`` and not ``guards``: the editable install's
``_EditableFinder`` is APPENDED to ``sys.meta_path``, after ``PathFinder``, so a
site-packages distribution owning a colliding top-level name WINS the import. A PyPI
package named ``guards`` exists (HTTP 200); ``prowl-guards`` does not (HTTP 404). The
name is pinned by measurement in ``tests/test_prowl_guards.py``, which asserts
``prowl_guards.__file__`` resolves inside this repository -- the name alone is not the
guard, the assertion is.

The one import from the package, ``backend.capture_text.escape_capture``, does not
break the no-web-layer rule: ``backend/capture_text.py`` is a stdlib-only leaf (it
imports only ``re``) and ``backend/__init__.py`` imports nothing, so no fastapi,
starlette, sqlalchemy or uvicorn module is loaded. ``tests/test_capture_log_sites.py``
pins that by measurement. Every capture operand in a message is escaped with it (D-372).

Every function here RAISES ``GuardError`` and never returns a checkable result (D-45):
an ignored return value is a silently-unchecked guard, and the AST census cannot see
it. The ``return folder`` / ``return name`` tails are conveniences on the SUCCESS path,
not results a caller is meant to test.
"""

import os
import re

from backend.capture_text import escape_capture

# D-40: glob metacharacters and path separators. `]` is included for symmetry with
# `[` even though a bare `]` is literal to fnmatch -- a name carrying one is not a
# session name this project produces, and rejecting it costs nothing.
_UNSAFE_NAME = re.compile(r"[*?\[\]/\\\x00]")

# CR-01 / T-02-23: the OTHER operand of the same globs. This character class is
# deliberately NOT a copy of _UNSAFE_NAME's, because a folder is a PATH: `/`, `\`,
# `.` and `..` are all legitimate in one and rejecting them would refuse every
# ordinary relative folder argument. A bare `]` is literal to fnmatch and is not
# worth refusing in a path the operator may not control (a collector wrote it).
# What is left is exactly what `glob` interprets -- the set `glob.has_magic` tests
# for -- plus `\x00`, so a NUL path raises GuardError here instead of surfacing as
# an `os`-level ValueError from inside the engine. Making that true of the NUL case
# took a second fix: see `_named_path`, whose docstring records the measurement --
# `os.path.realpath` in the refusal MESSAGE raised the very ValueError this class
# was written to pre-empt.
_UNSAFE_FOLDER = re.compile(r"[*?\[\x00]")


class GuardError(Exception):
    """An operand this project refuses, named by the operand it refuses (D-45).

    Carries ``operand`` -- ``"folder"``, ``"name"`` or ``"session_id"`` -- because the
    recorded lesson of CR-01 is that a mitigation logged against ONE argument reads,
    in the record, as covering the whole OPERATION. A failure record that names only
    the sink cannot distinguish the two operands of the same six globs, so ``operand``
    is required rather than optional.

    Carries an optional ``session_key`` so a ``--json`` failure can name the session
    identity it was working on, letting a test assert on parsed JSON rather than
    scraping a message (D-03). ``reconcile_session_identity`` sets it; nothing else
    does, because nothing else has a session identity to name.

    ``str(...)`` is the MESSAGE ALONE, with no operand prefix. Every message assertion
    in the existing suite matches against the text the CLI prints, and prefixing the
    operand would change that text at every call site at once.

    **This class is not related to ``cli.CliError`` by inheritance, in either
    direction, and that is load-bearing.** D-54 maps a ``GuardError`` to a 4xx -- the
    caller supplied something this project refuses -- while ``cli.check_schema_version``
    and ``cli.session_position_counts`` raise ``CliError`` for a STRUCTURAL database
    failure, which maps to a 500. A shared base class would let one ``except`` arm
    catch both, and the server's own broken database would be presented to the caller
    as the caller's mistake. Two unrelated classes make that a type error rather than
    a judgement call. ``cli.py`` maps ``GuardError`` onto its exit-code path at
    ``main``'s boundary; the guard owns the truth, the boundary owns the presentation.
    """

    def __init__(self, message, operand, session_key=None):
        super().__init__(message)
        self.operand = operand
        self.session_key = session_key


def _named_path(path):
    """``os.path.realpath(path)``, with a fallback for the path it cannot resolve.

    Every guard message names the offending path through ``os.path.realpath`` so a
    relative path cannot hide which directory was actually meant (T-02-02). But
    ``realpath`` ``lstat``s its argument, and ``lstat`` raises
    ``ValueError: embedded null character in path`` on exactly the input that
    ``_UNSAFE_FOLDER``'s ``\\x00`` member exists to refuse.

    Measured, not assumed. Before this fallback existed,
    ``validate_folder("a\\x00b")`` raised that ``ValueError`` from inside the guard's
    own f-string, BEFORE the ``GuardError`` was ever constructed -- so the constant's
    comment ("a NUL path raises GuardError here instead of surfacing as an
    ``os``-level ValueError from inside the engine") was false of the one case it
    was written about, and the guard leaked the engine's failure mode from one layer
    earlier instead of closing it. ``reconcile_session_identity`` had the same hole
    for a NUL-bearing folder.

    ``cli.py`` never reaches this: ``execve`` refuses an argv element containing NUL,
    so the CLI cannot be handed one. The API can -- a JSON string body carries
    ``\\u0000`` -- which is the whole reason these rules moved into a module the API
    imports rather than staying at the CLI boundary that happened to be immune.

    The fallback keeps the property the realpath was for: the message still names an
    ABSOLUTE path (``os.getcwd()`` is a real path, and joining an already-absolute
    argument onto it returns the argument). It does not resolve symlinks, and it does
    not need to -- there is no file at the end of a NUL path to resolve.
    """
    try:
        return os.path.realpath(path)
    except ValueError:
        return os.path.join(os.getcwd(), path)


def _has_glob_metacharacter(value):
    """True when ``value`` carries a glob metacharacter or a path separator.

    The shared predicate behind ``validate_session_name`` and
    ``reconcile_session_identity``'s charset rule. Only the predicate is shared: the
    two MESSAGES must stay distinct, because they name different operands and an
    operator whose ``--name`` was fine and whose ``.meta`` was not would be sent to
    the wrong file by the wrong wording.
    """
    seps = [s for s in (os.sep, os.altsep) if s]
    return bool(_UNSAFE_NAME.search(value)) or any(s in value for s in seps)


def validate_session_name(name):
    """Reject a session name that could escape or widen a glob (D-40).

    This discharges Phase 1's carried-forward accepted risk **AR-01 / threat
    T-01-02**, which ``01-SECURITY.md`` accepted *explicitly conditional* on the CLI
    boundary validating this field: ``engine/ingest.py`` interpolates ``name`` into
    five ``glob.glob`` patterns (and ``session_key_for`` into a sixth), and those
    globs are the sink, not the checkpoint. Measured harm: ``--name '*'`` matches an
    unrelated session's ``.meta``, so the derived ``session_key`` silently becomes
    that other session's identity, and ``glob`` follows ``..``.

    This is **NOT** D-36's surface: D-40 is glob metacharacters in the
    operator-supplied session name, whereas D-36 is shell metacharacters in
    capture-supplied ESSIDs -- different input, different sink, different test, and
    neither function closes the other's obligation.
    """
    if not name:
        raise GuardError("session name is empty", operand="name")
    if _has_glob_metacharacter(name):
        raise GuardError(
            f"session name '{escape_capture(name)}' contains a glob metacharacter or path separator; "
            "allowed: letters, digits, '-', '_', '.'",
            operand="name",
        )
    if name in (".", "..") or name.startswith("-"):
        raise GuardError(
            f"session name '{escape_capture(name)}' is not a valid session name", operand="name"
        )
    return name


def validate_folder(folder):
    """Reject a capture folder path that would widen or redirect a glob (CR-01).

    ``folder`` is the OTHER operand of the six discovery globs
    ``validate_session_name`` guards the ``name`` operand of: ``derive_name``'s
    ``{folder}/*.meta``, ``session_key_for``'s ``{upl}/{name}-*.meta``, and the four
    further ``{upl}/...`` patterns ``engine/ingest.py`` builds at lines 99, 114, 121,
    128 and 134. ``glob`` expands magic in EVERY path component, not only the last,
    so a literal directory named ``brack[A]`` is resolved against the filesystem
    before the file pattern is applied and the engine reads a sibling named
    ``brackA`` instead.

    This reopens and completes Phase 1's AR-01 / T-01-02 as T-02-23. D-40's
    mitigation was logged against ``name`` and read, in the record, as covering the
    operation -- but the operation has two operands, and ``os.path.isdir`` passes for
    a directory whose literal name is a glob pattern. Measured harm, both directions:
    a populated sibling's capture bytes land under this folder's requested identity,
    or an empty sibling produces a zero-row session at exit 0.

    The character class is ``_UNSAFE_FOLDER``, not ``_UNSAFE_NAME``: see the comment
    on the constant for why a path may legitimately contain ``/``, ``\\`` and ``..``.
    This guard does not and cannot close traversal -- that is a separate composed
    check (D-43), not a replacement for this one.
    """
    if _UNSAFE_FOLDER.search(folder):
        raise GuardError(
            f"capture folder '{escape_capture(_named_path(folder))}' contains a glob"
            " metacharacter ('*', '?' or '['); the engine's discovery globs would"
            " resolve that pattern to a DIFFERENT directory, so either another"
            " directory's capture bytes would be ingested under this folder's"
            " requested identity or the session would land empty -- rename the"
            " folder, or pass a path with no glob metacharacter in any component",
            operand="folder",
        )
    return folder


def reconcile_session_identity(folder, name, derived_key):
    """Require the capture-declared session identity to belong to ``name`` (CR-04).

    The harm this closes, as measured: ``session_key_for`` returns whatever string
    follows ``session_id=`` in the folder's own ``.meta``. That value decides which
    row ``find_session_id`` matches and therefore which session ``replace_session``
    DELETES, and it is capture data -- chosen by whatever wrote the folder -- that was
    never compared to the operator's intent. ``prowl ingest idB --replace`` destroyed
    an unrelated session ``keepme`` and assumed its identity, leaving a row whose
    ``session_key`` was ``keepme-20210417-093000`` while its ``name`` was ``other``.

    The check runs on BOTH paths, not only under ``--replace``, and is deliberately
    not gated on that flag: the internally inconsistent row lands on the ordinary
    first-ingest path too, where nothing is deleted, and Phase 3's ``GET /sessions``
    and the map will render it. ``session_key`` and ``name`` are two columns written
    from two sources (``engine/ingest.py:98-105``), and ``engine/schema.sql``'s own
    comment states the relationship they are supposed to have.

    Why the rule breaks nothing this project produces: ``build_synthetic_folder`` and
    the real ref-drive fixture both write ``session_id = {name}-<stamp>``, and a legacy
    folder with no ``.meta`` at all makes ``session_key_for`` fall through to
    returning ``name`` itself. Equality or the ``name-`` prefix therefore covers every
    shape that exists.

    Returns ``derived_key``. Raises ``GuardError`` carrying ``session_key=derived_key``
    so the ``--json`` failure object names the offending identity and a test can
    assert on parsed JSON rather than on prose (D-03). The operand is ``session_id``:
    the value came from the capture's ``.meta``, not from ``--name``, and naming
    ``name`` here would send the operator to the wrong remedy.
    """
    if not derived_key or _has_glob_metacharacter(derived_key):
        raise GuardError(
            f"the .meta in '{escape_capture(_named_path(folder))}' declares a session_id"
            f" ('{escape_capture(derived_key)}') that is not a usable session identity: it is empty,"
            " or it contains a glob metacharacter or a path separator -- this value"
            " becomes session.session_key, so correct the session_id= line in that"
            " folder's .meta",
            operand="session_id",
            session_key=derived_key,
        )
    if not (derived_key == name or derived_key.startswith(f"{name}-")):
        raise GuardError(
            f"the .meta in '{escape_capture(_named_path(folder))}' declares session_id"
            f" '{escape_capture(derived_key)}', which does not belong to session"
            f" '{escape_capture(name)}': the"
            " capture folder is mislabeled. Correct the session_id= line in that"
            " folder's own .meta so it agrees with the folder's capture filenames,"
            " or re-ingest from a folder whose .meta and filenames already agree."
            " --name is NOT the remedy: --name is the glob operand discovery runs"
            " on, so re-targeting discovery at a mislabeled folder finds no .meta"
            " and yields an empty session rather than a correctly labelled one",
            operand="session_id",
            session_key=derived_key,
        )
    return derived_key
