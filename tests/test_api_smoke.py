"""Wave 0 blocker: does the installed HTTP stack actually work on this interpreter?

This file is `03-VALIDATION.md`'s Wave 0 blocker. It exists because `03-RESEARCH.md`
rated assumption A1 at MEDIUM-LOW confidence: the test client's HTTP library declares
no Python 3.14 classifier and its last release was 2024-12-04, and the same is true of
its two transitive dependencies. All three are pure Python with no compiled extension,
so research could argue they "almost certainly" work -- but that is inference, and
every automated command in the phase's validation table binds to the test client. If
the inference were wrong, the ASGI-direct fallback would change the shape of every
later API test, and discovering that in the phase's last plan would waste the work in
between.

**This file is a measurement, not a restatement of that inference.** It constructs a
real application, drives it through the real client, and asserts on observed bytes and
observed status codes. Nothing here asserts that the stack works because research said
it would. The answer A1 got is recorded in `03-01-SUMMARY.md` against the exact
versions it was measured on, because a version-free "it works" is not a usable record.

The subject under test is the installed third-party stack, deliberately NOT this
project's code. The application is built inline in this module and nothing here imports
the project's own backend package, which does not exist yet -- it arrives in plan 03-04.
That is why the routes are prefixed and trivial: they are probes, not a preview of the
real API surface, and no later plan should read them as one.

Three properties beyond "the client returns 200" are pinned here, each because a later
plan depends on it:

* **Byte fidelity through multipart.** The bytes a route reads back out of an upload
  are compared for byte-identity against the bytes sent, not merely for equal length.
  A length-only check passes while the transport has rewritten line endings, and this
  project's captures carry CRLF pairs that the seven-of-seven integrity manifest
  hashes. A transport that silently normalised them would break that count, so the
  probe payloads carry CRLF pairs on purpose, plus one byte historically used to mean
  end-of-file in text mode.
* **Schema generation.** The application's generated schema is asserted to contain the
  declared paths, which exercises the model layer on this interpreter as well as the
  routing layer.
* **The offline guarantee.** The framework's two interactive documentation routes load
  their JavaScript and CSS from a public CDN, which for a local-first tool is both an
  offline break and unexpected egress. They are disabled at construction and both are
  asserted to be absent. Establishing that here means the pattern predates the real
  application rather than being retrofitted onto it.

**Measured finding, recorded because it is not in the research and a later plan will
trip over it.** Importing the test client on these pinned versions emits a framework
deprecation warning on standard error, advising a successor HTTP library. It is a
warning, not a failure, and the stack is fully functional -- but two consequences
follow. This project's existing subprocess smoke tests run child interpreters with
warnings promoted to errors, so any future test that imports the client that way must
filter it rather than inherit the promotion. And if the suite's configuration ever
promotes warnings to errors globally, every test built on this client fails at import.
No assertion is made about the warning here: the deprecation will eventually be
resolved by a dependency bump, and a test pinning its presence would then fail for
being right too early.

Payloads in this file are invented, not sliced out of the capture fixtures. This
measurement needs no capture bytes at all, so it carries none.
"""

from typing import Annotated

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.testclient import TestClient

HTTP_OK = 200
HTTP_NOT_FOUND = 404

# Both payloads carry CRLF. The first is line-oriented text whose endings a text-mode
# transport would be tempted to normalise; the second is binary, leads with a NUL and a
# high byte so a latin-1 or UTF-8 round trip would corrupt it, and ends with the byte
# that terminates a text-mode read on some platforms.
PART_ONE = b"line1\r\nline2\r\n"
PART_TWO = b"\x00\xff\r\nmid\r\n\x1a"

app = FastAPI(docs_url=None, redoc_url=None)


@app.get("/smoke/ping")
def smoke_ping():
    """A plain `def` handler, so the framework dispatches it through its threadpool."""
    return {"ok": True, "probe": "wave-0"}


@app.post("/smoke/upload")
def smoke_upload(
    label: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
    note: Annotated[str | None, Form()] = None,
):
    """Echo each part's length and its bytes, hex-encoded.

    The bytes are returned hex-encoded rather than decoded, because any text decoding
    in the response path would hide exactly the corruption this probe is looking for.
    Declared with `Annotated[...]` on every parameter: a bare `File(...)` or `Form(...)`
    default argument is a measured lint failure at this repo's pinned linter version.
    """
    parts = [
        {"filename": handle.filename, "length": len(raw), "hex": raw.hex()}
        for handle, raw in ((handle, handle.file.read()) for handle in files)
    ]
    return {"label": label, "note": note, "parts": parts}


client = TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")


def test_plain_get_route_returns_a_json_body():
    """The client reaches a `def` route and the JSON body decodes (A1, the GET half)."""
    response = client.get("/smoke/ping")
    assert response.status_code == HTTP_OK
    assert response.json() == {"ok": True, "probe": "wave-0"}


def test_multipart_upload_round_trips_crlf_bytes_identically():
    """Two uploaded parts come back byte-identical, CRLF included (A1, the upload half).

    The comparison is on `bytes`, not on lengths: a transport that rewrote each CRLF to
    a bare LF would change the length too, but one that rewrote a lone CR or reordered
    nothing at all would not, and the capture integrity manifest hashes the real bytes.
    """
    response = client.post(
        "/smoke/upload",
        data={"label": "wave-0", "note": "byte-fidelity probe"},
        files=[
            ("files", ("one.txt", PART_ONE, "application/octet-stream")),
            ("files", ("two.bin", PART_TWO, "application/octet-stream")),
        ],
    )
    assert response.status_code == HTTP_OK
    body = response.json()
    assert body["label"] == "wave-0"
    assert body["note"] == "byte-fidelity probe"

    parts = body["parts"]
    assert [part["filename"] for part in parts] == ["one.txt", "two.bin"]
    assert [part["length"] for part in parts] == [len(PART_ONE), len(PART_TWO)]

    received = [bytes.fromhex(part["hex"]) for part in parts]
    assert received == [PART_ONE, PART_TWO]
    assert b"\r\n" in received[0]
    assert b"\r\n" in received[1]


def test_schema_generation_works_on_this_interpreter():
    """The generated schema names both declared paths, exercising the model layer."""
    schema = app.openapi()
    assert isinstance(schema, dict)
    assert sorted(schema["paths"]) == ["/smoke/ping", "/smoke/upload"]


def test_interactive_docs_routes_are_absent():
    """Both CDN-backed documentation routes are disabled -- the offline guarantee."""
    assert client.get("/docs").status_code == HTTP_NOT_FOUND
    assert client.get("/redoc").status_code == HTTP_NOT_FOUND
