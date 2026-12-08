"""The D-51 ceiling, proved mid-stream, and the two-filesystem free-space precheck.

Three properties are pinned here that a plausible wrong implementation would pass the
rest of a suite with.

**The positive arm comes first, deliberately.** A ceiling suite made only of refusals
is green against a middleware that refuses everything, which is the cheapest possible
wrong answer. So the first test in the file sends an under-ceiling request and asserts
the wrapped application actually ran.

**The no-``Content-Length`` arm is the one that matters.** A ``Content-Length`` check is
the obvious implementation and it passes every other row in this file, while a client
can skip it simply by omitting the header -- which a chunked request does by
definition. Both no-header arms therefore ASSERT that the request as issued carried no
``content-length``, so neither can silently degrade into the fast-path arm it is
supposed to be distinct from.

**"Refused" means the handler never ran**, not merely that the status was 413. Every
refusal arm asserts a recorded call flag is still empty, because a middleware that
answers 413 after the application has already spooled the request to disk has reported
a size, not enforced a ceiling -- the exact distinction ``backend/limits.py``'s
docstring draws against a post-hoc ``sum(f.size)``.

The measured byte count is asserted against bytes this file computes from its own
payloads. No refusal assertion matches a message substring, so ``03-13``'s handler and
``03-14``'s HTTP row bind to the same attributes rather than to prose.

Payloads are invented. This measurement needs no capture bytes and carries none, and
the ceiling under test is kilobytes rather than the shipped gigabytes so the suite
gains no wall time -- ``02-LEARNINGS`` records 173 s / 322 s / 349 s readings for a
~63 s run on this machine, so wall time here is not evidence and is not spent.
"""

import asyncio
import collections
import os
import shutil
import tempfile
from typing import Annotated

import pytest
from fastapi import FastAPI, File, UploadFile
from fastapi.testclient import TestClient

from backend.limits import (
    InsufficientStorageError,
    RequestSizeLimitMiddleware,
    free_space_ok,
    free_space_shortfall,
    require_free_space,
)

HTTP_OK = 200
HTTP_CONTENT_TOO_LARGE = 413
HTTP_INSUFFICIENT_STORAGE = 507

CEILING = 4096
"""A kilobyte-scale ceiling for the test only; the shipped default is 4 GiB."""

BOUNDARY = "prowllimitsprobeboundary"

_Usage = collections.namedtuple("_Usage", "total used free")


def _multipart(payload, filename="probe-01.cap"):
    """A complete multipart body carrying ``payload`` as one file part."""
    head = (
        f"--{BOUNDARY}\r\n"
        f'Content-Disposition: form-data; name="files"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    tail = f"\r\n--{BOUNDARY}--\r\n".encode()
    return head + payload + tail


MULTIPART_HEADERS = {"content-type": f"multipart/form-data; boundary={BOUNDARY}"}


def _build_client(max_bytes=CEILING):
    """Return a client over a minimal wrapped app, plus the list it records calls in.

    The route is a plain ``def`` with ``Annotated`` parameters, matching D-53 and the
    lint shape ``03-01`` measured: a bare ``File(...)`` default is a lint failure at
    this repo's pinned linter version.
    """
    calls = []
    app = FastAPI(docs_url=None, redoc_url=None)

    @app.post("/limits-probe")
    def limits_probe(files: Annotated[list[UploadFile], File()]):
        calls.append(len(files))
        return {"parts": len(files)}

    app.add_middleware(RequestSizeLimitMiddleware, max_bytes=max_bytes)
    return TestClient(app, raise_server_exceptions=False), calls


def _issued_header_names(response):
    return {name.lower() for name in response.request.headers}


def test_an_under_ceiling_request_passes_through_and_reaches_the_handler():
    """The POSITIVE arm, first: a middleware that refuses everything fails here."""
    client, calls = _build_client()
    body = _multipart(b"z" * 64)
    assert len(body) < CEILING

    response = client.post("/limits-probe", content=body, headers=MULTIPART_HEADERS)

    assert response.status_code == HTTP_OK
    assert response.json() == {"parts": 1}
    assert calls == [1]


def test_an_over_ceiling_request_with_content_length_is_refused_naming_its_size():
    """The fast path: an honest ``Content-Length`` is refused before a byte is read."""
    client, calls = _build_client()
    body = _multipart(b"z" * (CEILING * 2))
    assert len(body) > CEILING

    response = client.post("/limits-probe", content=body, headers=MULTIPART_HEADERS)

    assert "content-length" in _issued_header_names(response)
    assert response.status_code == HTTP_CONTENT_TOO_LARGE
    assert response.json()["measured_bytes"] == len(body)
    assert response.json()["max_bytes"] == CEILING
    assert calls == []


def test_an_over_ceiling_request_without_content_length_is_still_refused():
    """The arm a ``Content-Length``-only implementation passes everything else with.

    The body is streamed from a generator, which makes the client use chunked transfer
    encoding and issue NO ``content-length`` at all. The absence is asserted on the
    request as issued, so this arm cannot quietly become a second copy of the fast-path
    arm above.

    The measured size is bounded rather than equated because the transport chooses the
    ``http.request`` message boundaries: the refusal fires on the first message that
    crosses the ceiling, so the count is above the ceiling and no larger than what the
    test sent. Both bounds are computed from this test's own bytes. The exact count is
    pinned in the ASGI-direct arm below, where the message boundaries are the test's.
    """
    client, calls = _build_client()
    body = _multipart(b"z" * (CEILING * 2))

    def stream():
        yield body

    response = client.post("/limits-probe", content=stream(), headers=MULTIPART_HEADERS)

    issued = _issued_header_names(response)
    assert "content-length" not in issued
    assert "transfer-encoding" in issued
    assert response.status_code == HTTP_CONTENT_TOO_LARGE
    assert CEILING < response.json()["measured_bytes"] <= len(body)
    assert calls == []


class _DrainingApp:
    """A raw ASGI app that records whether it drained a COMPLETE body.

    ``ran`` flips only after the last ``http.request`` message. A truncated body raises
    instead, which is what a real application does when the guard cuts the stream --
    and exercising that path proves the middleware's 413 survives an application
    unwinding underneath it.
    """

    def __init__(self):
        self.ran = False

    async def __call__(self, scope, receive, send):
        while True:
            message = await receive()
            if message["type"] != "http.request":
                truncated = "the guard cut the body stream"
                raise RuntimeError(truncated)
            if not message.get("more_body"):
                break
        self.ran = True
        await send({"type": "http.response.start", "status": HTTP_OK, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


def test_the_refusal_is_mid_stream_and_the_remaining_chunks_are_never_read():
    """Drive ASGI directly, so the message boundaries -- and the count -- are the test's.

    The scope is built here with an empty header list, so the request as issued carries
    no ``content-length`` and the fast path cannot possibly be what refuses it.
    """
    chunks = [b"a" * 2000, b"b" * 2500, b"c" * 3000]
    assert len(chunks[0]) < CEILING
    assert len(chunks[0]) + len(chunks[1]) > CEILING

    inner = _DrainingApp()
    app = RequestSizeLimitMiddleware(inner, max_bytes=CEILING)
    scope = {"type": "http", "method": "POST", "path": "/limits-probe", "headers": []}
    assert not [name for name, _ in scope["headers"]]

    sent = []
    consumed = []

    async def receive():
        index = len(consumed)
        consumed.append(index)
        return {
            "type": "http.request",
            "body": chunks[index],
            "more_body": index + 1 < len(chunks),
        }

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))

    assert inner.ran is False
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == HTTP_CONTENT_TOO_LARGE
    payload = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    assert str(len(chunks[0]) + len(chunks[1])).encode() in payload
    assert len(consumed) == 2
    assert len([m for m in sent if m["type"] == "http.response.start"]) == 1


def _patch_disk_usage(monkeypatch, short_path, needed):
    """Make ``short_path``'s filesystem one byte short and every other one ample."""
    target = os.path.realpath(short_path)

    def fake_disk_usage(path):
        free = needed - 1 if os.path.realpath(path) == target else needed * 100
        return _Usage(total=needed * 100, used=0, free=free)

    monkeypatch.setattr(shutil, "disk_usage", fake_disk_usage)


def test_free_space_ok_is_true_when_both_filesystems_have_room(monkeypatch, tmp_path):
    """The positive arm: a precheck that always refuses would be useless and green."""
    needed = 1024
    monkeypatch.setattr(
        shutil, "disk_usage", lambda path: _Usage(needed * 100, 0, needed * 100)
    )
    assert free_space_ok(needed, str(tmp_path)) is True
    assert free_space_shortfall(needed, str(tmp_path)) is None
    assert require_free_space(needed, str(tmp_path)) is None


@pytest.mark.parametrize(
    "which",
    ["capture-root", "tempdir"],
    ids=["capture-root-short", "tempdir-short"],
)
def test_free_space_ok_is_false_when_either_filesystem_is_short(
    monkeypatch, tmp_path, which
):
    """One row per filesystem, because they are measurably different ones here.

    A precheck that looks only at the capture root passes ``capture-root-short`` and
    fails ``tempdir-short``, which is exactly what the mutation in the SUMMARY records.
    """
    needed = 1024
    short_path = str(tmp_path) if which == "capture-root" else tempfile.gettempdir()
    _patch_disk_usage(monkeypatch, short_path, needed)

    assert free_space_ok(needed, str(tmp_path)) is False
    reported_path, reported_free = free_space_shortfall(needed, str(tmp_path))
    assert os.path.realpath(reported_path) == os.path.realpath(short_path)
    assert reported_free == needed - 1


@pytest.mark.parametrize(
    "which",
    ["capture-root", "tempdir"],
    ids=["capture-root-short", "tempdir-short"],
)
def test_insufficient_storage_error_names_the_short_filesystem_and_both_figures(
    monkeypatch, tmp_path, which
):
    """The contract ``03-13`` maps and ``03-14`` asserts over HTTP: attributes, not prose.

    ``status_code`` is read off the CLASS as well as the instance, so the handler and
    this test bind to one source rather than to a literal repeated in two files.
    """
    needed = 2048
    short_path = str(tmp_path) if which == "capture-root" else tempfile.gettempdir()
    _patch_disk_usage(monkeypatch, short_path, needed)

    with pytest.raises(InsufficientStorageError) as excinfo:
        require_free_space(needed, str(tmp_path))

    error = excinfo.value
    assert InsufficientStorageError.status_code == HTTP_INSUFFICIENT_STORAGE
    assert error.status_code == HTTP_INSUFFICIENT_STORAGE
    assert os.path.realpath(error.path) == os.path.realpath(short_path)
    assert error.needed_bytes == needed
    assert error.free_bytes == needed - 1
