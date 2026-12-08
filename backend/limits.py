"""D-51's request ceiling, enforced one tier BELOW the framework, and a free-space
precheck that has two filesystems.

**Why this tier.** D-51 asks for a generous per-request size ceiling refused with
``413`` naming the measured size. Neither half is reachable through an ``UploadFile``
parameter, and that is measured from the pinned source rather than inferred:

* ``starlette/formparsers.py:186-192`` applies ``max_part_size`` only
  ``if self._current_part.file is None``. A FILE part's bytes are appended to
  ``_file_parts_to_write`` with no accounting at all, so the parser's own limit
  cannot see the only bytes that matter here.
* ``fastapi/routing.py:430`` is a bare ``await request.form()`` with no arguments, so
  none of the parser's three limits (``max_part_size``, ``max_files``,
  ``max_fields``) is overridable from a route signature.
* A ``MultiPartException`` becomes ``HTTPException(status_code=400, ...)``
  (``starlette/requests.py:292-293``) -- the wrong status even where a limit does
  fire.
* Under D-53 the handler is a plain ``def``, dispatched with
  ``await run_in_threadpool(...)`` (``fastapi/routing.py:354``) AFTER the form is
  parsed at ``:430``. By the time the handler can look at ``sum(f.size)`` the whole
  request is already spooled to disk. A post-hoc size check is a REPORT, not a
  ceiling.

The ASGI ``receive`` callable is the only tier where a running total exists while the
bytes are still arriving, which is why the middleware here is a plain ASGI callable.
It is deliberately NOT a ``starlette.middleware.base`` request/response subclass: that
base class materialises the request, which is the very hazard the ceiling exists to
prevent, so building the guard on it would be self-defeating. Nothing in this module
accumulates a body; it accumulates an integer.

**Why ``Content-Length`` is a fast path and never the mechanism.** A chunked request
carries no ``Content-Length`` at all, and a dishonest one may understate the body. A
guard that reads the header is a guard the client can skip by omitting the header, so
the header check here exists only to refuse an obviously-too-large request before a
single byte is read. The refusal that actually holds is the mid-stream running total.

**Why the free-space precheck names two filesystems.** The multipart spool is a
``SpooledTemporaryFile(max_size=1 MB)`` (``starlette/formparsers.py:150``), so
everything above 1 MB rolls over into the system temp directory -- and staging then
copies the same bytes into ``<root>/.staging/`` (D-50). Peak usage is therefore the
request's bytes on BOTH filesystems, and measured on this machine they are not the
same filesystem: the capture root reports ``st_dev`` 16777246 with 533 GiB free while
``tempfile.gettempdir()`` reports 16777230 with 32.4 GiB free. The smaller one binds.
Research assumption A6 -- redirecting ``tempfile.tempdir`` inside the capture root to
collapse the two into one -- is UNVERIFIED (``SpooledTemporaryFile`` internals were
not read) and deliberately not relied on. It would also mutate process-global temp
behaviour for every library in the process, which must be a conscious startup choice
and never a side effect of a guard. The two-filesystem check is correct either way,
including when the two paths turn out to share a device: it asserts on FREE SPACE, not
on device equality.

**Why a full disk is 507 and not 413.** D-51 assigns ``413`` to the SIZE ceiling and
D-54 splits tier 2 by blame, caller-blame to 4xx and server-blame to 5xx. A
free-space failure makes no claim about the request: the identical request succeeds on
a disk with room. Answering ``413`` would tell the operator to send less when the real
remedy is to free space, and would blame the caller for the server's condition -- the
exact inversion D-54 exists to prevent. ``503`` was also rejected: it names no cause,
and its "try again later" reading is what health checks and proxies act on, which
would describe a full disk as a transient outage of the whole service. ``507``
(RFC 4918 section 11.5) is a 5xx, sits on the same server-blame side as D-54's
``sqlite3.Error`` -> 500, and NAMES the condition, so the status and the body's remedy
agree. The echoed CLI tier stays ``cli.EXIT_USAGE``, identical to the 500 path:
nothing landed, and the CLI has no separate tier for "no room" -- which is precisely
D-54's point that the tiers do not map one-to-one onto HTTP.

The deprecated spelling of the 413 constant is not used anywhere in this module;
``starlette/status.py`` defines the current name at ``:132`` and keeps the old one
only in a deprecation map at ``:183-192``.
"""

import os
import pathlib
import shutil
import tempfile

from starlette.responses import JSONResponse
from starlette.status import HTTP_413_CONTENT_TOO_LARGE, HTTP_507_INSUFFICIENT_STORAGE

REF_INCREMENT_BYTES = 34_244_030
"""One measured increment of the ref-drive capture: 8 files, 32.7 MiB.

A scale reference read off a real capture, not a policy number. It is recorded here
because the ceiling below is only defensible against a measured size, and because a
future reader asking "is 4 GiB generous or stingy?" needs the unit it is generous in.
"""

DEFAULT_MAX_REQUEST_BYTES = 4 * 1024 * 1024 * 1024
"""The documented default per-request ceiling: 4 GiB.

Derived, not picked. ``backend/staging.py`` caps a session at 99 increments (the
engine's own two-digit glob), and one measured increment is
``REF_INCREMENT_BYTES``; 99 of them is roughly 3.4 GB, so the default clears a
maximal legitimate session with room to spare. D-51's hazard is an ordinary mistake --
the wrong folder chosen in a file picker -- so the ceiling must be generous enough
that no real capture ever meets it.

It is NOT sized to this machine's ``$TMPDIR``. Research A4 records 32.4 GiB there as a
scale reference, and a ceiling tuned to one machine's temp filesystem would reject a
legitimate capture on another (T-03-50). That is also why this is configuration with a
default rather than a constant: ``resolve_max_request_bytes`` takes an argument or
``$PROWL_MAX_REQUEST_BYTES``, in the precedence ``backend/config.py`` already
establishes.
"""

MAX_REQUEST_BYTES_ENV = "PROWL_MAX_REQUEST_BYTES"
"""The environment variable that overrides the default ceiling."""


def resolve_max_request_bytes(arg=None):
    """Resolve the ceiling: argument > ``$PROWL_MAX_REQUEST_BYTES`` > the default.

    The same three-layer precedence as ``backend.config.resolve_capture_root`` and
    ``cli.resolve_db_path``, for the same reason: an operator who has configured one
    of this project's knobs already knows how to configure the others. A value that
    is not a positive integer is a startup misconfiguration and raises here, loudly,
    rather than silently reverting to the default -- a ceiling that quietly ignores
    what the operator set is a ceiling nobody can trust.
    """
    if arg is None:
        raw = os.environ.get(MAX_REQUEST_BYTES_ENV)
        arg = int(raw) if raw else DEFAULT_MAX_REQUEST_BYTES
    value = int(arg)
    if value <= 0:
        message = f"{MAX_REQUEST_BYTES_ENV} must be a positive number of bytes"
        raise ValueError(message)
    return value


class RequestSizeLimitMiddleware:
    """A pure ASGI middleware that refuses a request once its body exceeds the ceiling.

    ``__call__(scope, receive, send)`` and nothing else. Non-``http`` scopes (lifespan,
    websocket) pass straight through untouched.

    The mechanism is the wrapped ``receive``: every ``http.request`` message adds its
    body length to a running total, and the moment that total exceeds ``max_bytes`` the
    request is refused with ``413`` and a JSON body naming both the measured size and
    the ceiling, so the operator learns what was actually sent rather than only that it
    was too much. Because the refusal happens while ``receive`` is being awaited, the
    wrapped application's handler has not run and the remaining bytes are never read.

    **The refusal is SENT from inside the counting ``receive``, not signalled by an
    exception, and that is a measured correction to this phase's research.** The
    research code example raised a private exception out of ``receive`` and caught it
    around the application call. Driven through a real multipart request with no
    ``Content-Length``, that shape produced HTTP **400** ("There was an error parsing
    the body"), not 413: ``fastapi/routing.py:469-471`` wraps form parsing in a broad
    ``except Exception`` that converts ANY exception escaping the body read into a 400
    ``HTTPException``. The exception never reaches the middleware. The same swallow
    would apply to any future ``except Exception`` in the request path, so the signal
    must not be an exception at all. Instead the guard writes its own response with the
    real ``send``, then returns ``http.disconnect`` so the application unwinds on a
    truncated body, and every later message the application tries to send is dropped --
    an ASGI application may not send two response starts, and the 413 is the one that
    is already on the wire.

    Once the application has begun its OWN response, the status can no longer be
    changed. In that corner the guard still stops feeding the body -- which is the
    resource protection the ceiling exists for -- and lets the application finish
    answering. No route in this project reads its body after starting a response.
    """

    def __init__(self, app, max_bytes=None):
        self.app = app
        self.max_bytes = resolve_max_request_bytes(max_bytes)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = _declared_content_length(scope)
        if declared is not None and declared > self.max_bytes:
            await self._refuse(scope, send, declared)
            return

        seen = 0
        started = False
        refused = False

        async def counting_receive():
            nonlocal seen, refused
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes and not refused:
                    if not started:
                        refused = True
                        await self._refuse(scope, send, seen)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            nonlocal started
            if refused:
                # The 413 is already on the wire; a second response start is a
                # protocol violation, so whatever the application produced while
                # unwinding on a truncated body is dropped here.
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except Exception:
            # Loud by default: this re-raises unless the guard has ALREADY answered.
            # After a refusal, an exception from an application unwinding on a
            # deliberately truncated body is a CONSEQUENCE of the refusal, and letting
            # it out would replace the 413 the operator needs with a 500.
            if not refused:
                raise

    async def _refuse(self, scope, send, measured):
        response = JSONResponse(
            status_code=HTTP_413_CONTENT_TOO_LARGE,
            content={
                "detail": (
                    f"request body is {measured} bytes, above the"
                    f" {self.max_bytes} this server accepts -- upload one session at"
                    " a time, or ingest the folder in place with the folder route"
                ),
                "measured_bytes": measured,
                "max_bytes": self.max_bytes,
            },
        )
        await response(scope, _no_more_body, send)


async def _no_more_body():
    """A ``receive`` for the refusal response, which reads nothing.

    A response never awaits its ``receive`` except to notice a disconnect, and the
    guard must not pull the rest of an over-sized body off the wire just to answer it.
    """
    return {"type": "http.disconnect"}


def _declared_content_length(scope):
    """Return the declared body length as an int, or ``None`` if there isn't one.

    A FAST PATH ONLY. A chunked request carries no ``Content-Length`` header, and a
    client is free to declare one that understates the body, so a check built on this
    is a check the client can opt out of. It exists so that an obviously oversized
    request is refused before a single byte is read; the mid-stream running total in
    ``RequestSizeLimitMiddleware.__call__`` is what actually holds.

    Header names arrive as lower-case bytes per the ASGI spec, but they are decoded
    and lower-cased here anyway rather than trusted: this is a guard.
    """
    for raw_name, raw_value in scope.get("headers") or ():
        if raw_name.decode("latin-1").lower() == "content-length":
            try:
                return int(raw_value)
            except ValueError:
                return None
    return None


class InsufficientStorageError(Exception):
    """No room for the staged bytes. Carries the SHORT filesystem and both figures.

    Not a ``prowl_guards.GuardError``, and the distinction is D-54's: a ``GuardError``
    is caller-blame and maps to a 4xx, while a full server disk is the server's
    condition and maps to ``507``. Making this a separate type is what lets
    ``backend/app.py`` (plan 03-13) map the two to different statuses by type alone,
    with no message sniffing.

    ``status_code`` is a CLASS attribute so that the handler and the HTTP test bind to
    one source rather than to a literal repeated in two files.

    The attributes -- ``path``, ``needed_bytes``, ``free_bytes`` -- exist because "no
    room" without a subject is unactionable when there are two candidate filesystems:
    the operator who frees space on the wrong one has learned nothing.
    """

    status_code = HTTP_507_INSUFFICIENT_STORAGE

    def __init__(self, path, needed_bytes, free_bytes):
        self.path = path
        self.needed_bytes = needed_bytes
        self.free_bytes = free_bytes
        super().__init__(
            f"no room for {needed_bytes} bytes on the filesystem holding"
            f" {path!r}, which has {free_bytes} bytes free -- the upload is"
            " staged on both the temporary-spool filesystem and the capture root,"
            " so both need the full size; free space there and retry"
        )


def _measurable_ancestor(path):
    """Return ``path`` if it exists, else its nearest existing ancestor.

    ``shutil.disk_usage`` raises on a path that does not exist, and the capture root
    legitimately may not exist yet on the first upload -- ``stage_upload`` creates it
    with ``parents=True``. Measuring the nearest existing ancestor answers the
    question actually being asked, which is about a FILESYSTEM and not about a
    directory entry.
    """
    candidate = pathlib.Path(path).absolute()
    for parent in (candidate, *candidate.parents):
        if parent.exists():
            return str(parent)
    return str(candidate)


def free_space_shortfall(total_bytes, capture_root):
    """Return ``(path, free)`` for the first filesystem without room, else ``None``.

    Both filesystems are measured: the capture root, where ``<root>/.staging/`` will
    hold the written copy, and ``tempfile.gettempdir()``, where the multipart spool
    rolls over above 1 MB. Peak usage is ``total_bytes`` on each, so BOTH must have
    room and the smaller one binds. See this module's docstring for the measurement
    showing the two are different filesystems here; the check is written to be correct
    when they are the same one too, because it asserts on free space and never
    compares ``st_dev``.
    """
    for path in (capture_root, tempfile.gettempdir()):
        measurable = _measurable_ancestor(path)
        free = shutil.disk_usage(measurable).free
        if free < total_bytes:
            return (measurable, free)
    return None


def free_space_ok(total_bytes, capture_root):
    """True when BOTH filesystems have room for ``total_bytes``.

    A predicate, kept separate from the raising wrapper so both directions are
    unit-testable without catching anything.
    """
    return free_space_shortfall(total_bytes, capture_root) is None


def require_free_space(total_bytes, capture_root):
    """Raise ``InsufficientStorageError`` unless both filesystems have room.

    This is what the upload route calls before staging. The predicate alone would be
    the CR-01 shape at the newest entry point -- a rule that exists while nothing
    fails if the call is deleted -- so the raising form is the one with a caller, and
    plan 03-14's HTTP row plus its deletion mutation is what proves the call is
    reached.
    """
    shortfall = free_space_shortfall(total_bytes, capture_root)
    if shortfall is not None:
        path, free = shortfall
        raise InsufficientStorageError(path, total_bytes, free)


# --- the query builder's refusal limits (10.1, D-258) ---------------------------
#
# **A limit is a refusal, never a truncation.** A query cut down to fit would run and
# answer a question the operator did not ask, so every constant below is a ceiling
# ``backend/query.py::validate`` REFUSES at, naming the operand.

MAX_QUERY_BYTES = 4096
"""The ceiling on a query tree's UTF-8 byte length: 4,096.

Derived from the transport, not picked. h11 0.16 guarantees a 16 KiB (16,384 byte)
request head. A query travels in the URL as ``q`` after percent-encoding, which
expands one byte to at most three characters (``%XX``), so 4,096 bytes is at most
12,288 URL characters. That leaves 4,096 characters for the request line's path,
the other parameters and every header. The check runs on the raw string BEFORE it is
parsed, so an oversize query costs one ``len``.
"""

MAX_GROUPS = 8
"""The most groups a tree may hold (D-258)."""

MAX_CONDITIONS = 32
"""The most conditions a tree may hold in total, across all groups (D-258)."""

MAX_VALUE_CHARS = 64
"""The longest text value a condition may carry, in characters.

An SSID is at most 32 bytes and a time value with its offset is 25 characters, so no
legitimate value approaches this; the byte cap above is the binding check.
"""

MAX_NAME_CHARS = 80
"""The longest saved-query name, in characters (D-261)."""

SNAPSHOTS_KEPT = 5
"""How many pre-delete / pre-replace / pre-restore snapshots of a database are kept beside it; older ones are pruned (D-408)."""


# --- the report limits (10.2, D-275, D-286) -------------------------------------
#
# Same rule as the block above: each ceiling is a REFUSAL naming the operand, never a
# truncation. MAX_REPORT_ROWS and MAX_REPORT_CHANGES are the two exceptions and both are STATED DISPLAY CAPS.

MAX_REPORT_SECTIONS = 32
"""The most sections a report definition may hold (D-275)."""

MAX_TEXT_SECTION_CHARS = 4000
"""The longest text section, in code points (D-275)."""

MAX_SCOPE_SESSIONS = 256
"""The most session keys a sessions scope may name.

A count cap only. For UUID-length keys (a ``.meta`` ``session_id``) ``MAX_SCOPE_BYTES``
binds first, at about 50 keys; this bounds a list of short keys.
"""

MAX_SCOPE_BYTES = 2048
"""The ceiling on a scope's UTF-8 byte length: 2,048.

Derived from the transport, for BOTH parameters together (review WR-06): ``scope`` and
``compare_to`` travel in one request head, and h11 refuses a head over 16 KiB with a
400/431 that names no operand. Percent-encoded at up to 3 characters per byte, the two
at this cap are at most 12,288 characters, leaving 4 KiB for the request line's path and
the headers. (At 4,096 each the pair was 24,576 characters, over the budget.) The check
runs on the raw string before it is parsed, and on a stored ``default_scope`` (its
canonical JSON), because Run report writes the default into the URL as ``scope``.
"""

MAX_REPORT_BYTES = MAX_REPORT_SECTIONS * (4 * MAX_TEXT_SECTION_CHARS + 512) + MAX_SCOPE_BYTES
"""The ceiling on a report definition's UTF-8 byte length.

Derived: the most sections, each holding the longest text at four UTF-8 bytes per code
point plus 512 bytes of keys, punctuation and heading, plus one scope at its own cap.
"""

MAX_REPORT_ROWS = 5000
"""A STATED DISPLAY CAP, not a refusal (D-286).

A query section shows the first 5,000 rows and says so; this is an exception to
the block header's rule.
"""

MAX_REPORT_CHANGES = 200
"""A STATED DISPLAY CAP, not a refusal (D-510).

A cross-session section lists the first 200 security changes in D-487 order, serves
changes_total, changes_more and capped, and says 'And N more'; the comparison table
filtered to changed lists every one and exports them as CSV.
"""


# --- the comparison limits (18, D-433, D-440) -----------------------------------
#
# Same rule as the blocks above: each ceiling is a REFUSAL naming the operand, never a
# truncation and never a silent clamp.

MIN_COMPARE_SESSIONS = 2
"""The fewest drives a comparison may name (D-440): a baseline and one comparison drive."""

MAX_COMPARE_SESSIONS = 8
"""The most drives a comparison may name (D-440).

Eight keys stay far under ``MAX_SCOPE_BYTES``, and the map draws one marker per BSSID,
not one per BSSID per drive. Phase 19 measures three or more drives (CMP-11) and the
cap can be revisited with that measurement.
"""

COMPARE_RADIUS_DEFAULT_M = 150
"""The default coverage radius in metres (D-433).

LOW confidence until two real overlapping drives exist to calibrate it against. It is
disclosed in every compare response, together with whether it is the default. An
out-of-range value is refused, never clamped.
"""

COMPARE_RADIUS_MIN_M = 50
"""The smallest coverage radius a request may ask for, in metres (D-433)."""

COMPARE_RADIUS_MAX_M = 300
"""The largest coverage radius a request may ask for, in metres (D-433)."""

COMPARE_HOLE_GRID_MAX_M = 50_000
"""The longest hole chord the coverage grid indexes, in metres (review WR-03).

NOT a refusal and NOT a truncation: it changes how a chord is searched, never what a
point's coverage reason is. A chord up to this length is registered only in the grid
cells along its own line, so its cost grows with its length over R and stays bounded.
A longer chord, such as a jump to a far GPS outlier or a transposed coordinate, is kept
in a short list that ``reason()`` scans directly, so a single bad fix can't make the
grid insert hundreds of millions of cells and hang the request. Driven segments never
reach this length: the speed cap bounds them to about 120 m.
"""
