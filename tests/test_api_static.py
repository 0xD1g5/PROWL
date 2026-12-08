"""Serving the built bundle beside the API: V-09, V-10, V-11 and V-20.

**Written BEFORE ``backend.app.mount_spa`` existed and measured RED against its
absence**, so the greenness recorded for these four rows in plan 05-05's SUMMARY is
evidence rather than assumption. V-20 in particular is RED *by construction* on the
code as it stands before this plan: ``/sessions/1/map`` is a registered API route
(``backend/app.py:959``) and returns JSON, so the SPA route D-16 originally named was
unreachable. D-18 resolves that by confining the SPA under ``/app``.

**Nothing here requires ``npm`` or a ``vite build``.** Every row builds its own fake
``dist/`` with ``conftest.build_fake_dist`` -- which ships its own shape assertion,
and that assertion IS V-09's anti-vacuity arm: a dist whose files were never written
would let "the bundle is served" pass against a mount that served nothing. What these
rows assert is the MOUNT's behaviour -- which paths answer, with which status and
which content type, and that the API routes still win -- and none of that is a claim
about Vite's output. The string ``npm --prefix frontend run build`` appears below only
as an expected RESPONSE SUBSTRING; this suite never shells out to a bundler.

**Why the two no-bundle rows compare their bodies against each other (V-11).** D-03
requires an operator to tell "not built" from "broken", and the two failure modes have
different remedies: an unbuilt bundle is fixed by running the build, a missing bundle
DIRECTORY is not -- there is nothing to build into, which is the non-editable-install
case 05-RESEARCH.md § Pattern 2 measured against a real wheel. Emitting the build
command for the second would tell the operator to run a command that cannot help, so
the rows assert the two bodies DIFFER rather than each merely being non-empty.

**Why V-20 has three arms.** The first (``/app/...`` is HTML) proves the SPA is
reachable. The second (``/sessions/1/map`` is still the API's JSON, carrying the
API's own ``error`` payload rather than the framework's ``detail``) proves D-02's six
locked paths survived -- it is the arm that fails if the catch-all is ever widened to
``/{full_path:path}``. The third (``/typo`` is an honest JSON 404) proves the second
defect D-18 fixes for free: a root-level catch-all swallows every unknown API path
into a ``200 text/html`` SPA response, which is a server lying about what it has.
"""

import pathlib
import re

from conftest import (
    FAKE_DIST_ASSET,
    FAKE_DIST_MARKER,
    REPO,
    build_capture_root,
    build_fake_dist,
)

from backend.app import SPA_PREFIX, create_app, mount_spa

HTTP_OK = 200
HTTP_NOT_FOUND = 404

#: The exact remedy D-03 requires the UNBUILT page to name, and the exact string the
#: MISSING-DIRECTORY page must NOT name (V-11).
BUILD_COMMAND = "npm --prefix frontend run build"


def _app(tmp_path, static_dir):
    """An app over this test's own database and capture root, with ``static_dir`` mounted.

    ``mount_spa`` is called EXPLICITLY here rather than relied on through
    ``create_app``'s default, because the signature plan 05-07's ``cmd_serve`` calls
    is ``mount_spa(app, static_dir)`` and that is the call this module measures.
    """
    app = create_app(
        db_path=str(pathlib.Path(tmp_path) / "api.db"),
        capture_root=str(build_capture_root(tmp_path)),
    )
    mount_spa(app, static_dir)
    return app


def _client(app):
    from fastapi.testclient import TestClient

    return TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")


def test_the_bundle_is_served_beside_the_api(tmp_path):
    """V-09. The bundle answers under ``/app`` and ``GET /sessions`` is still JSON.

    The anti-vacuity arm runs FIRST and on the FILESYSTEM: unless both fake-bundle
    files were really written and are really non-empty, every response assertion
    below would be made against a bundle that does not exist, and a mount serving
    nothing at all would satisfy them.
    """
    dist = build_fake_dist(tmp_path / "dist")

    index = dist / "index.html"
    asset = dist / FAKE_DIST_ASSET
    assert index.is_file() and index.stat().st_size > 0, (
        f"{index} was not written: every assertion below would measure a mount"
        " over a bundle that does not exist"
    )
    assert asset.is_file() and asset.stat().st_size > 0, (
        f"{asset} was not written: the asset content-type assertion below would"
        " measure nothing"
    )

    with _client(_app(tmp_path, dist)) as client:
        page = client.get("/app")
        assert page.status_code == HTTP_OK
        assert "text/html" in page.headers["content-type"]
        assert FAKE_DIST_MARKER in page.text, (
            "the /app response carries no bundle marker, so it may be the D-03"
            " unbuilt page rather than index.html -- both are generic HTML"
        )

        script = client.get(f"/app/{FAKE_DIST_ASSET}")
        assert script.status_code == HTTP_OK
        assert "javascript" in script.headers["content-type"], (
            f"/app/{FAKE_DIST_ASSET} answered"
            f" {script.headers['content-type']!r}, so the asset was not served"
            " as a real file"
        )

        sessions = client.get("/sessions")
        assert sessions.status_code == HTTP_OK
        assert "application/json" in sessions.headers["content-type"], (
            "GET /sessions stopped being JSON, so the static mount shadowed a"
            " D-02 API route"
        )


def test_the_favicon_is_served_from_the_bundle_root(tmp_path):
    """BRAND-02 / D-10. ``/app/favicon.svg`` answers 200 as an SVG with the file's bytes.

    First test of the deep-link branch for a root-level, non-``/assets`` file; the
    favicon note in conftest was a claim only. Written here, not in ``build_fake_dist``.
    """
    dist = build_fake_dist(tmp_path / "dist")
    source = REPO / "frontend/public/favicon.svg"
    data = source.read_bytes()
    assert data, f"{source} is empty: the byte comparison below would measure nothing"
    (dist / "favicon.svg").write_bytes(data)

    with _client(_app(tmp_path, dist)) as client:
        icon = client.get("/app/favicon.svg")
        assert icon.status_code == HTTP_OK
        assert "image/svg+xml" in icon.headers["content-type"]
        assert icon.content == data


def test_an_unbuilt_bundle_names_the_build_command(tmp_path):
    """V-10 / D-03. An empty dist directory: 200 naming the build, API still serving.

    ``status_code == 200`` is asserted on its own, BEFORE the body is inspected. A
    404 body would satisfy a carelessly written substring check, and "never a bare
    404" is half of what D-03 says.
    """
    empty = tmp_path / "dist"
    empty.mkdir()
    assert list(empty.iterdir()) == [], (
        "the unbuilt fixture is not empty, so this row would measure some other"
        " state than 'directory present, nothing built into it'"
    )

    with _client(_app(tmp_path, empty)) as client:
        page = client.get("/app")
        assert page.status_code == HTTP_OK
        assert BUILD_COMMAND in page.text, (
            f"the unbuilt page does not name {BUILD_COMMAND!r}, so an operator is"
            " told the app is broken rather than told how to fix it"
        )

        sessions = client.get("/sessions")
        assert sessions.status_code == HTTP_OK
        assert "application/json" in sessions.headers["content-type"], (
            "the API stopped serving because the bundle was absent; D-03 requires"
            " prowl serve to keep serving the API either way"
        )


def test_a_missing_directory_is_not_reported_as_unbuilt(tmp_path):
    """V-11. No bundle DIRECTORY is a different diagnosis from an UNBUILT one.

    The two bodies are compared directly against each other: unify the messages and
    this row goes RED. Telling an operator whose install carries no ``frontend/`` at
    all to run a build names a remedy that cannot work -- 05-RESEARCH.md § Pattern 2
    measured a real wheel and found no ``frontend/`` entry and no mechanism to add
    one.
    """
    absent = tmp_path / "nowhere" / "dist"
    assert not absent.exists(), "the missing-directory fixture exists"

    unbuilt_dir = tmp_path / "dist"
    unbuilt_dir.mkdir()

    with _client(_app(tmp_path, absent)) as client:
        missing = client.get("/app")
    with _client(_app(tmp_path, unbuilt_dir)) as client:
        unbuilt = client.get("/app")

    assert missing.status_code == HTTP_OK
    assert BUILD_COMMAND not in missing.text, (
        "the missing-directory page names the build command, which tells the"
        " operator to run a build that cannot help: there is no directory to"
        " build into"
    )
    assert str(absent) in missing.text, (
        f"the missing-directory page does not name {absent}, so the operator"
        " cannot tell WHERE the server looked"
    )
    assert BUILD_COMMAND in unbuilt.text
    assert missing.text != unbuilt.text, (
        "the two no-bundle diagnostics are byte-identical, so the two states D-03"
        " exists to keep apart are indistinguishable to an operator"
    )


def test_the_card_routes_reach_the_frontend(tmp_path):
    """V-20 / D-18. ``/app/sessions/1/map`` is the SPA; ``/sessions/1/map`` is the API.

    All three arms are required, and the second and third are the ones a
    root-level catch-all breaks.
    """
    dist = build_fake_dist(tmp_path / "dist")

    with _client(_app(tmp_path, dist)) as client:
        for deep_link in (
            "/app/sessions/1/map",
            "/app/sessions/1/networks",
            "/app/sessions/1/pqc",
            "/app/pqc",
        ):
            spa = client.get(deep_link)
            assert spa.status_code == HTTP_OK, (
                f"{deep_link} answered {spa.status_code}; a deep link must survive"
                " a page reload"
            )
            assert "text/html" in spa.headers["content-type"], (
                f"{deep_link} answered {spa.headers['content-type']!r} instead of"
                " HTML, so the card's link does not reach the frontend"
            )
            assert FAKE_DIST_MARKER in spa.text

        api = client.get("/sessions/1/map")
        assert "application/json" in api.headers["content-type"], (
            "/sessions/1/map stopped being JSON: the SPA catch-all shadowed a"
            " D-02 locked API route"
        )
        assert "error" in api.json(), (
            "/sessions/1/map answered a payload with no `error` key, so the"
            " request was not handled by get_session_map at all -- an unmatched"
            " path also yields a JSON 404, and that would satisfy the"
            " content-type arm above while proving nothing"
        )

        posture = client.get("/sessions/1/pqc")
        assert "application/json" in posture.headers["content-type"], (
            "/sessions/1/pqc stopped being JSON: the SPA catch-all shadowed the"
            " Phase 07.4 posture route"
        )
        assert "error" in posture.json(), (
            "/sessions/1/pqc answered a payload with no `error` key, so the request"
            " was not handled by get_session_pqc at all"
        )

        typo = client.get("/typo")
        assert typo.status_code == HTTP_NOT_FOUND, (
            "/typo answered"
            f" {typo.status_code}: an unknown API path is being swallowed into an"
            " SPA response, which is the second defect D-18 fixes"
        )
        assert "application/json" in typo.headers["content-type"], (
            "/typo answered HTML, so the catch-all is not confined to /app"
        )


def test_no_path_outside_the_bundle_is_served(tmp_path):
    """T-05-18. The confinement guard refuses a candidate resolving outside the root.

    **This row calls the endpoint DIRECTLY rather than over HTTP, and that is the
    point.** Starlette normalizes ``..`` before routing -- measured, and measured
    again here: an HTTP ``GET /app/../../etc/hosts`` never reaches the catch-all at
    all. So an HTTP-level traversal row would pass identically against an
    implementation carrying no guard whatsoever, which is a check that runs, returns
    success and examines nothing. Reaching the function is what makes the claim
    about ``is_relative_to`` rather than about httpx's URL handling.

    A SYMLINK is used for the escape because it is the case normalization cannot
    close: the path ``dist/escape`` is spelled entirely inside the root and its
    target is not, which is the same distinction ``confine_to_capture_root``'s
    docstring records for the capture tree.
    """
    dist = build_fake_dist(tmp_path / "dist")
    (dist / "escape").symlink_to("/etc/hosts")
    assert (dist / "escape").is_file(), (
        "the symlink does not resolve to a readable file, so an unguarded"
        " implementation would fall through to the index for an unrelated"
        " reason and this row would prove nothing"
    )

    app = _app(tmp_path, dist)
    catch_all = [
        route
        for route in app.routes
        if getattr(route, "path", "") == f"{SPA_PREFIX}/{{full_path:path}}"
    ]
    assert len(catch_all) == 1, (
        f"expected exactly one SPA catch-all, found {len(catch_all)}: the"
        " endpoint probed below would be the wrong one or none at all"
    )
    endpoint = catch_all[0].endpoint

    served = endpoint(FAKE_DIST_ASSET)
    assert pathlib.Path(served.path) == dist / FAKE_DIST_ASSET, (
        "the endpoint does not serve a real file inside the root, so the"
        " refusals below are not evidence of confinement -- they would be what"
        " this endpoint does with every input"
    )

    index = dist / "index.html"
    for outside in ("escape", "../../etc/hosts"):
        refused = endpoint(outside)
        assert pathlib.Path(refused.path) == index, (
            f"{outside!r} was served as {refused.path}, which resolves outside"
            f" {dist}: the catch-all is an arbitrary-file read primitive"
        )


def test_the_served_page_can_load_its_own_script(tmp_path):
    """The script URL the SERVED page names must answer 200. Measured defect, plan 05-12.

    **Every other row here asks for a URL the TEST constructs.** V-09 fetches
    ``/app/assets/x.js`` and gets a real file, which is true of the mount and says
    nothing about whether the page an operator receives points at that path. With
    Vite's default ``base`` the real build emitted ``src="/assets/index-<hash>.js"``
    -- root-absolute, where the API lives -- so ``/app/sessions`` answered 200 with an
    HTML page whose only script 404'd, and the operator saw a blank page. Four green
    rows in this file, and not one of them could see it.

    This row closes that by parsing the script URL out of the RESPONSE BODY and
    requesting exactly that.

    **WHAT IT DOES NOT CHECK, corrected 2026-09-29 (WR-05b).** This docstring used to
    claim it was "the third place the ``/app`` contract is pinned -- the router's
    ``basename`` and Vite's ``base`` are the other two -- and the only one that checks
    the three agree end to end." **It cannot be.** The page it parses is written by
    ``build_fake_dist``, which HARDCODES ``src="/app/assets/x.js"``. Vite is never
    invoked and ``vite.config.ts`` is never read, so the exact regression the claim
    named -- ``base`` drifting back to ``"/"`` or ``"./"`` -- leaves this row green.

    What it genuinely measures is the MOUNT: that the server answers the URL shape the
    page names, which would catch the server ceasing to serve ``/app/assets/*``. That
    is worth having and is why the row stays. Vite's own ``base`` is checked against
    ``SPA_PREFIX`` by ``test_vites_base_agrees_with_the_servers_spa_prefix`` below,
    which reads the config file rather than a fake that imitates it.

    The hashed real name is deliberately not pinned: the fake imitates the URL's
    SHAPE, which is what this row is about.
    """
    dist = build_fake_dist(tmp_path / "dist")

    with _client(_app(tmp_path, dist)) as client:
        page = client.get("/app/sessions")
        assert page.status_code == HTTP_OK

        srcs = re.findall(r'<script[^>]+src="([^"]+)"', page.text)
        assert len(srcs) == 1, (
            f"the served page names {len(srcs)} script sources, expected 1:"
            " the assertion below would follow the wrong one or none at all"
        )
        src = srcs[0]
        assert src.startswith("/"), (
            f"the script src {src!r} is relative, so a browser at"
            " /app/sessions/3/map would resolve it against that directory and"
            " ask for a path that does not exist"
        )

        script = client.get(src)
        assert script.status_code == HTTP_OK, (
            f"the page served at /app/sessions names {src}, and that URL"
            f" answered {script.status_code}: the page loads and then does"
            " nothing. Vite's `base`, the router's `basename` and the server's"
            " SPA_PREFIX have stopped agreeing."
        )
        assert "javascript" in script.headers["content-type"]


def test_vites_base_agrees_with_the_servers_spa_prefix():
    """Vite's ``base`` is read from the CONFIG and compared to the server's mount (WR-05b).

    **The row the phase thought it already had.**
    ``test_the_served_page_can_load_its_own_script`` claimed to check that the
    router's ``basename``, Vite's ``base`` and the server's ``SPA_PREFIX`` agree end
    to end. It could not: the page it parses comes from ``build_fake_dist``, which
    hardcodes the ``/app/`` prefix, so ``base`` could drift back to ``"/"`` and that
    row would stay green while every page under ``/app`` served its HTML and then
    404'd its own script -- the defect plan 05-12 measured against this repo's real
    ``dist``.

    This row reads ``frontend/vite.config.ts`` itself and compares the declared
    ``base`` with ``backend.app.SPA_PREFIX``. One source of truth on each side, checked
    against each other, with **no bundler required** -- which keeps the offline
    constraint (spec section 11) and the "pytest never needs npm" rule that
    ``build_fake_dist``'s docstring sets out.

    It carries its own anti-vacuity arm: a config with no ``base:`` declaration at all
    would otherwise let a ``None`` comparison pass silently, so the absence of the
    declaration is itself a failure rather than a skip.
    """
    config_path = REPO / "frontend" / "vite.config.ts"
    config = config_path.read_text(encoding="utf-8")

    match = re.search(r'^\s*base:\s*"([^"]+)"', config, re.MULTILINE)
    assert match, (
        f"no `base:` declaration found in {config_path}; this row measures nothing,"
        " and vite would fall back to its default `/` -- the served page would name"
        f" asset URLs at the root, where the API lives and not the SPA ({SPA_PREFIX})"
    )

    assert match.group(1) == f"{SPA_PREFIX}/", (
        f"vite base is {match.group(1)!r} but the server mounts the SPA at"
        f" {SPA_PREFIX}: the served page will name asset URLs the server does not"
        " answer, so every page loads its HTML and then fails to load a single byte"
        " of script"
    )
