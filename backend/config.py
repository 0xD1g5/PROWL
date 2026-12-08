"""Startup configuration for the web layer: the capture root, and the database path.

Two values are fixed here, once, at server startup, and neither is ever taken from a
request body. That is the whole point of the module: ``cli.py`` resolves both from an
operator-typed argument, and the sentence ``resolve_db_path``'s docstring uses to
decline sandboxing -- "this is a single-user local tool operating on the operator's own
files" -- is TRUE of something the operator typed and FALSE of a field that arrived over
HTTP. The API therefore inherits the precedence and not the permissiveness.

``confine_to_capture_root`` lives here rather than in ``prowl_guards`` because it is
configuration-relative: it cannot be evaluated without the root, and the root is this
module's responsibility. ``prowl_guards`` holds the rules that need nothing but the
operand.
"""

import os
import pathlib

import cli
from backend.capture_text import escape_capture
from prowl_guards import GuardError, _named_path

STAGING_DIRNAME = ".staging"
"""D-50's staging subdirectory, relative to the configured capture root.

One constant, referenced by this module and by ``backend/staging.py``, so the directory
name is never spelled twice. ``tests/conftest.py`` holds its own copy for the same
reason and reaches the directory as ``root / STAGING_DIRNAME`` rather than by writing
the literal per test.
"""

DEFAULT_CAPTURE_ROOT = os.path.join(".", "captures")
"""The documented default capture root when ``$PROWL_CAPTURE_ROOT`` is unset.

A NAMED subdirectory, never ``.`` itself. Defaulting to the working directory would
make every relative folder a caller could name confine trivially, and
``confine_to_capture_root`` would be a no-op wherever the server happened to be
started -- a guard that is green because it is vacuous. The capture root is explicit
configuration; the default is a documented location, not an implicit cwd.
"""


def resolve_capture_root(arg: str | None = None) -> str:
    """Resolve the capture root: argument > ``$PROWL_CAPTURE_ROOT`` > the default.

    The shape is deliberately ``resolve_db_path``'s, one layer of precedence shorter
    than it needs today: ``$PROWL_DB`` is the established precedent (D-33, reused by
    D-48) and docs/user-guide.md#configuration already documents ``$PROWL_DB``, so an operator who has
    configured one already knows how to configure the other. ``arg`` exists for the
    ``prowl serve`` flag phase 05 will add and for tests that pass their own
    ``tmp_path``; no request ever supplies it.

    The path is returned as given, not resolved, for ``resolve_db_path``'s reason: the
    operator sees what they configured. ``confine_to_capture_root`` applies
    ``os.path.realpath`` itself, at the point where the comparison is actually made.

    The known hazard, measured by ``WR-05``: a stale export from an earlier shell is a
    realistic way to reach the wrong target. ``--replace``'s refusal discipline is NOT
    applied here, and that is a deliberate asymmetry rather than an omission --
    ``WR-05`` was about a ``$PROWL_DB`` that a DELETE would then act on, and
    ``POST /ingest`` performs no delete this phase. The day a route deletes something
    reached through this root, the refusal discipline comes with it.
    """
    if arg:
        return arg
    env = os.environ.get("PROWL_CAPTURE_ROOT")
    if env:
        return env
    return DEFAULT_CAPTURE_ROOT


def confine_to_capture_root(folder: str, root: str) -> str:
    """Require ``folder`` to resolve inside ``root``, and outside its staging subtree.

    **Composed WITH ``validate_folder``, never instead of it.** ``_UNSAFE_FOLDER``
    deliberately permits ``/``, ``\\`` and ``..`` because a path legitimately contains
    them, so the glob guard does not and cannot close traversal, and this check says
    nothing about glob metacharacters. Two checks, two failure modes, two tests (D-43).
    On the CLI the missing half was correct -- the operator owns the filesystem -- but
    over HTTP an unconfined server-side path is an arbitrary-directory read primitive.

    **Why this is ``is_relative_to`` and not ``startswith``.** Measured:

    ==========================  =========================  ===================
    candidate                   ``.startswith('/captures')``  ``is_relative_to``
    ==========================  =========================  ===================
    ``/captures/x``             True                       True
    ``/captures-evil/x``        **True**                   **False**
    ``/capturesx``              **True**                   **False**
    ==========================  =========================  ===================

    A prefix sibling is not a child, and string prefixes cannot tell the difference.

    **Why ``realpath`` runs on BOTH sides.** A symlink INSIDE the root pointing to a
    directory outside it is a path whose spelling is confined and whose target is not;
    resolving only the root would accept it. Resolving the target is what refuses it.

    The folder side is resolved through ``prowl_guards._named_path`` rather than
    ``os.path.realpath`` directly. That is the fix 03-03 measured: ``realpath``
    ``lstat``s its argument and raises ``ValueError: embedded null character in path``
    on exactly the input ``_UNSAFE_FOLDER``'s ``\\x00`` member exists to refuse, so a
    bare ``realpath`` here would leak an ``os``-level ``ValueError`` out of a guard,
    from a request body carrying ``\\u0000``, one layer EARLIER than the guard that was
    written to pre-empt it. The private name is imported rather than re-derived on
    purpose: a second copy of that fallback is a second place for the fix to be missing.
    The ROOT side calls ``os.path.realpath`` directly -- it is configuration, reached
    through an environment variable or a flag, and neither ``setenv`` nor ``execve``
    will carry a NUL, so the root is NUL-free by transport the way ``cli.py`` was.

    A NUL-bearing folder is therefore resolved without a syscall and then measured like
    any other path; whether it lands inside the root or not, ``validate_folder`` owns
    its refusal and names the right operand. This function does not usurp that.

    Returns the RESOLVED path, so a caller that passes confinement also gets the form
    the comparison was made on and cannot re-resolve it differently.
    """
    real_root = pathlib.Path(os.path.realpath(root))
    real = pathlib.Path(_named_path(folder))
    if not real.is_relative_to(real_root):
        raise GuardError(
            f"capture folder '{escape_capture(str(real))}' is outside the configured capture root"
            f" {str(real_root)!r}; the server only ingests from inside its configured"
            " capture root -- move the folder under that root, or set"
            " $PROWL_CAPTURE_ROOT to the root the folder actually lives in",
            operand="folder",
        )
    if real.is_relative_to(real_root / STAGING_DIRNAME):
        raise GuardError(
            f"capture folder '{escape_capture(str(real))}' is inside the upload staging area"
            f" {str(real_root / STAGING_DIRNAME)!r}, which belongs to the upload route"
            " and is not an ingestable capture folder -- ingest the folder the upload"
            " produced, or pass a capture folder elsewhere under the capture root",
            operand="folder",
        )
    return str(real)


def startup_db_path() -> str:
    """The database path for the whole server process: ``cli.resolve_db_path(None)``.

    D-48 in full. The path is fixed at server STARTUP, resolved once through the
    existing ``--db`` > ``$PROWL_DB`` > ``./prowl.db`` precedence with no ``--db`` to
    supply, and held in application state. **No endpoint accepts a ``db`` field, ever.**

    ``resolve_db_path`` is called, not reimplemented, so there is exactly one
    precedence in this project and a change to it cannot reach the CLI and miss the
    API. Its docstring declines to sandbox the path because "this is a single-user
    local tool operating on the operator's own files" -- true of an argument the
    operator typed into their own shell, false of a field that arrived from a request.
    Reusing the resolution while refusing the per-request field is the distinction
    D-48 draws.

    A per-request ``db`` would also reopen the surface ``WR-05`` closed with its
    ``$PROWL_DB --replace`` refusal, on a route that can DELETE sessions -- the caller
    would choose which database a delete lands in. The structural test that no route
    declares a ``db`` parameter lands with the routes, in plan 03-13; this docstring is
    where the rule is stated, that test is where it is enforced.
    """
    return cli.resolve_db_path(None)
