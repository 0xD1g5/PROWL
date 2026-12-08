"""Bind the documentation to the app it describes (Phase 12, D-325/D-327/D-336).

**Why this exists.** The docs are a set of lists that must agree with lists the app
already owns: the CLI's subcommands and options, the HTTP routes, the router's pages,
the screenshots on disk, the links between the docs, the messages the app prints. Each
of those drifted silently in earlier phases, because nothing read both sides. This
module reads both sides and fails with the missing or extra item named.

**Lists are DERIVED, never restated.** Subcommands and options come from ``prowl
--help`` at runtime, endpoints from ``create_app().routes``, router pages from
``frontend/src/App.tsx`` with its comments stripped, content arms from the pre-push
hook (through ``hookarms``). No path, flag or pattern is written down here as the
expected value; every ``MIN_*`` constant below is an anti-vacuity FLOOR, not an
equality, so growth in the app fails on the doc check and not on the floor.

**Each check is bound to one home file** (D-316): CLI flags to docs/user-guide.md, the
endpoint list to docs/api.md.

**What this deliberately does NOT check:** that the prose beside any item is accurate.
Presence is mechanical; accuracy is the D-326 walk of the docs against the running app,
and claiming otherwise would be a criterion satisfied by its own documentation.
"""

import ast
import hashlib
import io
import re
import struct
import tokenize

from conftest import REPO, run_prowl
from hookarms import scan_paths
from test_readme_documents_the_cli import (
    MIN_BACKFILL_OPTIONS,
    MIN_DOCTOR_OPTIONS,
    MIN_INGEST_OPTIONS,
    MIN_LAUNCH_OPTIONS,
    MIN_RESTORE_OPTIONS,
    MIN_SERVE_OPTIONS,
)

import cli

DOCS = REPO / "docs"
USER_GUIDE = DOCS / "user-guide.md"
API_DOC = DOCS / "api.md"
APP_TSX = REPO / "frontend" / "src" / "App.tsx"
TROUBLESHOOTING = DOCS / "troubleshooting.md"
LAUNCHER_SWIFT = REPO / "scripts" / "launcher" / "main.swift"
MIN_LAUNCHER_TITLES = 17

# Floors (anti-vacuity). Each is below the measured size of the set it guards, and a
# set that shrinks under it means the extraction broke, not that the app lost items.
MIN_SUBCOMMANDS = 3
MIN_API_ENDPOINTS = 26
MIN_FRONTEND_ROUTES = 10

#: The subcommands that have a documented-option floor in the CLI binding. A derived
#: subcommand with no entry here fails until it is documented and given a floor.
SUBCOMMAND_FLOORS = {
    "ingest": MIN_INGEST_OPTIONS,
    "serve": MIN_SERVE_OPTIONS,
    "backfill-beacons": MIN_BACKFILL_OPTIONS,
    "launch": MIN_LAUNCH_OPTIONS,
    "restore": MIN_RESTORE_OPTIONS,
    "doctor": MIN_DOCTOR_OPTIONS,
}

LONG_OPTION = re.compile(r"--[a-z][a-z0-9-]+")
SUBCOMMAND_LINE = re.compile(r"^ {4}([a-z][a-z0-9-]+)\s", re.MULTILINE)
API_HEADING = re.compile(
    r"^#{2,4} `(GET|POST|PUT|PATCH|DELETE) (/[^`\s]*)`\s*$", re.MULTILINE
)


def all_doc_files():
    """README.md, ETHICS.md (D-720) plus every markdown file under docs/, as paths."""
    return [REPO / "README.md", REPO / "ETHICS.md", *sorted(DOCS.rglob("*.md"))]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _subcommands(tmp_path):
    res = run_prowl("--help", cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    return sorted(set(SUBCOMMAND_LINE.findall(res["stdout"])))


def test_cli_subcommands_are_the_documented_set(tmp_path):
    """The derived subcommand set is exactly the set that has an option floor.

    A fourth subcommand fails here until it is documented in docs/user-guide.md and
    given a floor in the CLI binding.
    """
    subs = _subcommands(tmp_path)
    assert len(subs) >= MIN_SUBCOMMANDS, (
        f"only {len(subs)} subcommands parsed out of `prowl --help` ({subs}); the"
        " extraction is broken and this test would pass vacuously"
    )
    assert set(subs) == set(SUBCOMMAND_FLOORS), (
        f"`prowl --help` lists {subs} but the CLI binding has floors for"
        f" {sorted(SUBCOMMAND_FLOORS)}. Document the new subcommand in"
        " docs/user-guide.md and give it a floor in"
        " tests/test_readme_documents_the_cli.py."
    )


def test_user_guide_names_every_subcommand_and_option(tmp_path):
    """Every `prowl <sub>` and every long option of every subcommand is in the guide."""
    text = USER_GUIDE.read_text()
    subs = _subcommands(tmp_path)
    assert len(subs) >= MIN_SUBCOMMANDS
    missing = [f"prowl {s}" for s in subs if f"prowl {s}" not in text]
    for sub in subs:
        res = run_prowl(sub, "--help", cwd=tmp_path)
        assert res["returncode"] == 0, res["stderr"]
        options = set(LONG_OPTION.findall(res["stdout"])) - {"--help"}
        assert options, f"no long options parsed from `prowl {sub} --help`"
        missing += [f"{sub} {o}" for o in sorted(options) if o not in text]
    assert not missing, (
        f"docs/user-guide.md does not mention {missing}. Document each one there."
    )


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def _app_endpoints():
    from fastapi.routing import APIRoute

    from backend.app import create_app

    return {
        (method, route.path)
        for route in create_app().routes
        if isinstance(route, APIRoute) and route.include_in_schema
        for method in route.methods
    }


def _api_headings():
    return API_HEADING.findall(API_DOC.read_text())


def test_api_reference_covers_every_endpoint():
    """Every endpoint the app serves has a `### `METHOD /path`` heading in api.md."""
    endpoints = _app_endpoints()
    assert len(endpoints) >= MIN_API_ENDPOINTS, (
        f"only {len(endpoints)} endpoints derived from the route table; the"
        " extraction is broken and this test would pass vacuously"
    )
    documented = set(_api_headings())
    missing = sorted(endpoints - documented)
    assert not missing, (
        f"the app serves {missing} and docs/api.md has no heading for them. Add one"
        " per endpoint."
    )


def test_api_reference_documents_only_real_endpoints():
    """Every `METHOD /path` heading in api.md is an endpoint the app serves."""
    endpoints = _app_endpoints()
    assert len(endpoints) >= MIN_API_ENDPOINTS
    headings = _api_headings()
    assert len(headings) >= MIN_API_ENDPOINTS, (
        f"only {len(headings)} endpoint headings parsed out of docs/api.md"
    )
    extra = sorted(set(headings) - endpoints)
    assert not extra, f"docs/api.md documents {extra}, which the app does not serve."


def test_api_reference_has_no_duplicate_headings():
    """Exactly one heading per endpoint."""
    headings = _api_headings()
    assert len(headings) >= MIN_API_ENDPOINTS
    dupes = sorted({h for h in headings if headings.count(h) > 1})
    assert not dupes, f"docs/api.md has more than one heading for {dupes}."


# ---------------------------------------------------------------------------
# Frontend routes
# ---------------------------------------------------------------------------


def _strip_ts_comments(src):
    """Remove JSX ``{/* */}``, block comments and whole-line ``//`` comments only.

    A ``//`` inside a string (a URL) must survive, so line comments are only removed
    when the line starts with them.
    """
    src = re.sub(r"\{\s*/\*.*?\*/\s*\}", "", src, flags=re.DOTALL)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", "", src, flags=re.MULTILINE)


ROUTE_PATH = re.compile(r'<Route\b[^>]*?\bpath="([^"]+)"', flags=re.DOTALL)
ROUTE_OPEN = re.compile(r"<Route\b")


def _route_paths(src):
    """Every literal ``path="..."`` of a ``<Route>`` in ``src``, refusing unparsed shapes.

    The path regex cannot cross a ``>``, so a route whose ``path`` follows a JSX prop
    (``element={<Foo />} path="/x"``), a ``path={...}`` expression or an ``index`` route
    would be skipped silently. Every ``<Route`` opening must yield one literal path, or
    the extraction fails loudly instead of leaving a route undocumented.
    """
    paths = ROUTE_PATH.findall(src)
    opened = len(ROUTE_OPEN.findall(src))
    assert opened == len(paths), (
        f"{opened} <Route> tags but {len(paths)} literal paths parsed ({paths}); a"
        " route is written in a shape this extraction cannot read"
    )
    return paths


def _router():
    src = _strip_ts_comments(APP_TSX.read_text())
    base = re.search(r'export const SPA_BASENAME = "([^"]+)"', src)
    assert base is not None, "App.tsx no longer declares SPA_BASENAME as a literal"
    paths = _route_paths(src)
    return base.group(1), sorted({p for p in paths if p != "*"})


def test_route_extraction_refuses_shapes_it_cannot_read():
    """A path after a JSX prop, a path expression and an index route each fail loudly."""
    ok = '<Routes><Route path="/a" element={<A />} />\n<Route\n  path="/b"\n/></Routes>'
    assert _route_paths(ok) == ["/a", "/b"]
    for shape in (
        '<Route element={<Foo />} path="/x" />',
        "<Route path={ROUTES.x} element={<Foo />} />",
        "<Route index element={<Foo />} />",
    ):
        try:
            _route_paths(ok + shape)
        except AssertionError:
            continue
        raise AssertionError(f"unreadable route shape was skipped silently: {shape}")


def test_strip_comments_positive_control():
    """A commented-out Route never counts; a URL's double slash survives."""
    sample = (
        '{/* <Route path="/gone" /> */}\n'
        '// <Route path="/gone-too" />\n'
        '/* <Route path="/gone-three" /> */\n'
        'const u = "http://example.invalid/x"; <Route path="/kept" />\n'
    )
    stripped = _strip_ts_comments(sample)
    assert "/gone" not in stripped
    assert "/kept" in stripped
    assert "http://example.invalid/x" in stripped


def test_user_guide_lists_every_frontend_route():
    """Every router page, with the SPA prefix, is written in docs/user-guide.md."""
    base, paths = _router()
    assert len(paths) >= MIN_FRONTEND_ROUTES, (
        f"only {len(paths)} routes parsed out of App.tsx ({paths}); the extraction"
        " is broken and this test would pass vacuously"
    )
    text = USER_GUIDE.read_text()
    missing = [base + p for p in paths if base + p not in text]
    assert not missing, (
        f"the router has {missing} and docs/user-guide.md does not write them down."
    )


# ---------------------------------------------------------------------------
# Content safety (D-336)
# ---------------------------------------------------------------------------


def _scanned_files():
    return [
        *all_doc_files(),
        REPO / "scripts" / "make_demo_session.py",
        REPO / "scripts" / "demo_kismet.py",
    ]


def _mac_shaped():
    """A MAC-shaped string built at runtime so this file holds no such literal."""
    octets = [format(0x02 + i * 0x11, "02x") for i in range(6)]
    return ":".join(octets)


def test_docs_carry_no_capture_shaped_values(tmp_path):
    """The pre-push hook's own arms, minus its ALLOW filter, find nothing in the docs."""
    files = _scanned_files()
    assert len(files) >= 6, "the doc file census is implausibly small"
    relative = [f.relative_to(REPO) for f in files]
    hits = scan_paths(relative)
    assert not hits, (
        f"capture-shaped values at (file: line numbers) {hits}. Replace each with a"
        " documentation value the hook allows, or remove it."
    )

    # Positive control: the same scan DOES report a MAC-shaped string.
    probe = tmp_path / "probe.md"
    probe.write_text(f"seen {_mac_shaped()} here\n")
    found = scan_paths([probe.name], root=tmp_path)
    assert found == {probe.name: [1]}, (
        "the scan did not report a MAC-shaped control, so it would pass vacuously"
    )


# ---------------------------------------------------------------------------
# Screenshots and the manifest (D-325 item 4)
# ---------------------------------------------------------------------------

SHOTS = DOCS / "screenshots"
MANIFEST = SHOTS / "MANIFEST.md"
SHOT_DIR = DOCS / "screenshots"

# D-700 / D-701: the same 15 views in two themes. The row-count floor is the whole set.
MIN_SCREENSHOTS = 30

# WR-03: inline images with an optional <angle> destination and an optional title;
# <img src> double-, single- or un-quoted; srcset on <source> or <img>, any quoting;
# reference-style images (full, collapsed and shortcut) resolved through their definitions.
MD_IMAGE = re.compile(r"""!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+["'(][^)]*)?\)""")
HTML_IMAGE = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']?([^"'\s>]+)""", re.IGNORECASE)
SRCSET = re.compile(
    r"""<(?:source|img)\b[^>]*?\bsrcset\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))""",
    re.IGNORECASE,
)
MD_REF_IMAGE = re.compile(r"!\[([^\]]*)\](?:\[([^\]]*)\])?(?!\()")
MD_REF_DEF = re.compile(r"""^ {0,3}\[([^\]]+)\]:\s*<?([^\s>]+)>?""", re.MULTILINE)
BRAND_DIR = DOCS / "brand"


COL_THEME, COL_ROUTE, COL_QUERY, COL_VIEWPORT, COL_BUILD, COL_SHA = 1, 2, 3, 4, 5, 7


def _manifest_cells():
    """``{file: [cells]}`` from the manifest's table.

    Columns: File, Theme, Route, Query, Viewport, Build, Data, SHA-256 (D-701 added Theme).
    """
    rows = {}
    for line in MANIFEST.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 8 and cells[0].endswith(".png"):
            rows[cells[0]] = cells
    return rows


def _manifest_rows():
    """``{file: (route, sha256)}`` from the manifest's table."""
    return {name: (cells[COL_ROUTE].strip("`"), cells[COL_SHA]) for name, cells in _manifest_cells().items()}


def _label(text):
    """A markdown reference label, normalised the way CommonMark matches them."""
    return " ".join(text.split()).casefold()


def _srcset_urls(value):
    """The URL of each srcset candidate, width/density descriptors dropped."""
    return [c.split()[0] for c in value.split(",") if c.split()]


def _image_refs(text):
    """Every image ref in ``text``: markdown images (inline and reference-style),
    ``<img src>`` and every ``srcset`` candidate."""
    refs = MD_IMAGE.findall(text) + HTML_IMAGE.findall(text)
    for groups in SRCSET.findall(text):
        refs += _srcset_urls(next(g for g in groups if g))
    defs = {}
    for label, url in MD_REF_DEF.findall(text):
        defs.setdefault(_label(label), url)
    for alt, label in MD_REF_IMAGE.findall(text):
        url = defs.get(_label(label or alt))
        if url is not None:
            refs.append(url)
    return refs


def _linked_image_refs():
    """``[(doc, ref)]`` for every image ref in README.md and docs/**/*.md, none skipped."""
    return [(doc, ref) for doc in all_doc_files() for ref in _image_refs(doc.read_text())]


def _image_problems(pairs, rows):
    """Problems among (doc, ref) pairs: remote, missing, wrong place, not in the manifest."""
    problems = []
    for doc, ref in pairs:
        name = doc.relative_to(REPO) if doc.is_relative_to(REPO) else doc
        if ref.lower().startswith(("http:", "https:", "//")):
            problems.append(f"{name} has a remote image {ref}")
            continue
        target = (doc.parent / ref.split("#")[0]).resolve()
        if not target.is_file():
            problems.append(f"{name} links {target.name}, which is not on disk")
        elif target.parent == BRAND_DIR.resolve():
            if target.suffix != ".svg":
                problems.append(f"{name} links {target.name}, which is not an .svg in docs/brand")
        elif target.parent != SHOT_DIR.resolve() or target.name not in rows:
            problems.append(f"{name} links {target.name}, which is not in the manifest")
    return problems


def test_linked_images_exist_and_are_in_the_manifest():
    """Every linked image is a manifest PNG or a docs/brand SVG; srcset is checked too."""
    rows = _manifest_rows()
    assert len(rows) >= MIN_SCREENSHOTS, f"only {len(rows)} manifest rows parsed"
    linked = _linked_image_refs()
    assert linked, "no image links were found in README.md or docs/*.md"
    problems = _image_problems(linked, rows)
    assert not problems, "; ".join(problems)


def test_image_check_catches_brand_and_remote_problems():
    """Positive controls: each arm of the classifier fires on a planted input."""
    rows = _manifest_rows()
    doc = DOCS / "user-guide.md"
    assert _image_problems([(doc, "brand/nope.svg")], rows)
    assert _image_problems([(doc, "brand/README.md")], rows)
    assert _image_problems([(doc, "https://example.invalid/logo.svg")], rows)
    assert _image_problems([(doc, "//example.invalid/logo.svg")], rows)
    assert not _image_problems([(doc, "brand/prowl-logo.svg")], rows)
    html = '<picture><source media="x" srcset="https://example.invalid/d.svg"></picture>'
    assert _image_refs(html) == ["https://example.invalid/d.svg"]
    # WR-03: one control per previously-missed form, each extracted AND classified remote.
    remote = "https://example.invalid/a.png"
    forms = {
        "titled markdown": f'![x]({remote} "t")',
        "angle markdown": f"![x](<{remote}>)",
        "single-quoted img": f"<img src='{remote}'>",
        "unquoted img": f"<img alt=x src={remote}>",
        "single-quoted srcset": f"<picture><source srcset='{remote}'></picture>",
        "srcset second candidate": f'<source srcset="brand/prowl-logo.svg 1x, {remote} 2x">',
        "img srcset": f'<img src="brand/prowl-logo.svg" srcset="{remote} 2x">',
        "full reference": f"![a][logo]\n\n[logo]: {remote}\n",
        "collapsed reference": f"![Logo][]\n\n[logo]: <{remote}>\n",
        "shortcut reference": f'![logo]\n\n  [logo]: {remote} "t"\n',
    }
    for form, text in forms.items():
        refs = _image_refs(text)
        assert remote in refs, (form, refs)
        assert _image_problems([(doc, remote)], rows), form
    # A plain (non-image) reference link is not an image.
    assert _image_refs(f"[a][b]\n\n[b]: {remote}\n") == []


def _host_hits(text):
    """Occurrences of the design-artifact host in ``text``, case-insensitive."""
    return re.findall("claude" + r"\." + "ai", text, flags=re.IGNORECASE)


def test_docs_never_name_the_design_artifact_host():
    """No README/docs file names the design-artifact host."""
    assert _host_hits("see Claude" + ".AI/x")
    assert not _host_hits("nothing here")
    hits = [d.relative_to(REPO) for d in all_doc_files() if _host_hits(d.read_text())]
    assert not hits, f"artifact host named in {hits}"


def test_manifest_and_png_files_agree():
    """Every PNG has a manifest row and every row has a PNG."""
    rows = set(_manifest_rows())
    on_disk = {p.name for p in SHOT_DIR.glob("*.png")}
    assert len(on_disk) >= MIN_SCREENSHOTS, f"only {len(on_disk)} PNGs on disk"
    assert on_disk == rows, (
        f"PNGs without a manifest row: {sorted(on_disk - rows)}; manifest rows"
        f" without a PNG: {sorted(rows - on_disk)}"
    )


def test_manifest_routes_are_router_routes():
    """Each manifest route matches a router path under the SPA prefix."""
    base, paths = _router()
    patterns = [
        re.compile("^" + re.escape(base + p).replace(re.escape(":id"), r"\d+") + "$")
        for p in paths
    ]
    rows = _manifest_rows()
    assert len(rows) >= MIN_SCREENSHOTS
    bad = [f for f, (route, _) in rows.items() if not any(p.match(route) for p in patterns)]
    assert not bad, f"manifest rows whose route is not a router route: {bad}"


HIDE_SELF = re.compile(r"(?<![a-z_])hide_self=1(?![0-9])")
# What the query-builder shot filters on; the self-AP name must not contain it.
DEMO_SSID_FILTER = '{"field":"ssid","op":"contains","value":"PROWL-DEMO"}'


def test_manifest_shots_keep_the_self_ap_out():
    """No committed screenshot can show the operator's own access point (WR-05).

    The demo session carries one self-AP row (the generator reads its name from the
    shipped allowlist, so ``is_self`` is exercised). Every per-session view is
    therefore shot with ``hide_self=1``; the query-builder shot instead filters to the
    demo's own SSID prefix, which no self-AP name contains. The PNGs cannot be scanned
    for an ESSID and the pre-push hook cannot see one, so this row check is the guard.
    """
    base, _ = _router()
    cells = _manifest_cells()
    assert len(cells) >= MIN_SCREENSHOTS
    per_session = re.compile("^" + re.escape(base) + r"/sessions/\d+/")
    checked, bad = 0, []
    for name, row in cells.items():
        route, query = row[COL_ROUTE].strip("`"), row[COL_QUERY]
        if per_session.match(route):
            checked += 1
            if not HIDE_SELF.search(query):
                bad.append(f"{name} ({route} without hide_self=1)")
    assert checked >= 18, f"only {checked} per-session shots found; the parse is broken"
    query_rows = [r for r in cells.values() if r[COL_ROUTE].strip("`") == base + "/query"]
    assert len(query_rows) >= 4, "the query-builder shots (two views, two themes) were not found"
    for row in query_rows:
        if DEMO_SSID_FILTER not in row[COL_QUERY]:
            bad.append(f"{row[0]} (query shot not limited to the demo SSID prefix)")
    assert not bad, f"screenshots that could show the self AP: {bad}"


DESKTOP_VIEWPORT = "1280x800"
PHONE_VIEWPORT = "375x667"
THEMES = ("light", "dark")
DARK_SUFFIX = "-dark.png"
# D-701: the one phone shot of each theme, by name.
PHONE_SHOTS = {"light": "route-map-phone.png", "dark": "route-map-phone-dark.png"}
# D-701: map-no-tiles in both themes, built with an empty VITE_CARTO_API_KEY.
NO_TILES_SHOTS = ("map-no-tiles.png", "map-no-tiles-dark.png")
NO_KEY_BUILD = "VITE_CARTO_API_KEY"


def _viewport_problems(cells, sizes):
    """Problems with the Viewport column and the PNGs' real sizes.

    ``cells`` is ``{file: [cells]}``; ``sizes`` is ``{file: "WxH"}`` read from the PNG
    headers. Every row is 1280x800 except exactly one 375x667 phone shot per theme
    (``route-map-phone.png`` light, ``route-map-phone-dark.png`` dark), and each PNG's
    pixel size equals its row's Viewport.
    """
    problems = []
    for name, row in cells.items():
        viewport = row[COL_VIEWPORT]
        if viewport not in (DESKTOP_VIEWPORT, PHONE_VIEWPORT):
            problems.append(f"{name}: viewport {viewport!r} is neither {DESKTOP_VIEWPORT} nor {PHONE_VIEWPORT}")
        if sizes.get(name) != viewport:
            problems.append(f"{name}: PNG is {sizes.get(name)} but the row says {viewport}")
    for theme in THEMES:
        phones = sorted(
            n for n, row in cells.items() if row[COL_VIEWPORT] == PHONE_VIEWPORT and row[COL_THEME] == theme
        )
        if phones != [PHONE_SHOTS[theme]]:
            problems.append(
                f"expected exactly one {PHONE_VIEWPORT} {theme} row, {PHONE_SHOTS[theme]}, found {phones}"
            )
    return problems


def _png_sizes():
    sizes = {}
    for png in SHOT_DIR.glob("*.png"):
        width, height = struct.unpack(">II", png.read_bytes()[16:24])
        sizes[png.name] = f"{width}x{height}"
    return sizes


def test_screenshot_viewports_are_uniform_and_match_the_pixels():
    """Every shot is 1280x800 but one 375x667 phone shot per theme, and each PNG is the size its row says."""
    cells = _manifest_cells()
    assert len(cells) >= MIN_SCREENSHOTS
    assert _viewport_problems(cells, _png_sizes()) == []


def test_viewport_check_catches_a_wrong_row_a_second_phone_shot_and_a_wrong_png():
    cells = _manifest_cells()
    sizes = _png_sizes()
    first = next(n for n, row in cells.items() if row[COL_VIEWPORT] == DESKTOP_VIEWPORT)
    dark = next(
        n for n, row in cells.items() if row[COL_VIEWPORT] == DESKTOP_VIEWPORT and row[COL_THEME] == "dark"
    )
    assert _viewport_problems(cells, sizes) == []

    tall = {n: list(row) for n, row in cells.items()}
    tall[first][COL_VIEWPORT] = "1280x1000"
    assert any("neither" in p for p in _viewport_problems(tall, {**sizes, first: "1280x1000"}))

    # A second phone row in the light theme, and one in the dark theme, are each reported.
    for second in (first, dark):
        two = {n: list(row) for n, row in cells.items()}
        two[second][COL_VIEWPORT] = PHONE_VIEWPORT
        theme = two[second][COL_THEME]
        found = [p for p in _viewport_problems(two, {**sizes, second: PHONE_VIEWPORT}) if "exactly one" in p]
        assert any(theme in p for p in found), (second, found)

    # A theme with no phone row is reported.
    none = {n: list(row) for n, row in cells.items() if n != PHONE_SHOTS["dark"]}
    assert any("dark row" in p for p in _viewport_problems(none, sizes))

    assert any("PNG is" in p for p in _viewport_problems(cells, {**sizes, first: "1280x1000"}))


def _twin_name(name):
    """The dark twin's file name for a light shot."""
    return name[: -len(".png")] + DARK_SUFFIX


def _theme_problems(cells):
    """Problems with the Theme column and the light/dark twin pairing (D-701).

    Every Theme is light or dark; a dark row's file is its light twin's name with -dark
    before .png; every light row has exactly one dark twin and the reverse; twins share
    route, query and viewport.
    """
    problems = []
    for name, row in cells.items():
        theme = row[COL_THEME]
        if theme not in THEMES:
            problems.append(f"{name}: theme {theme!r} is neither light nor dark")
        elif (theme == "dark") != name.endswith(DARK_SUFFIX):
            problems.append(f"{name}: a {theme} row must {'end' if theme == 'dark' else 'not end'} in {DARK_SUFFIX}")
    light = {n: r for n, r in cells.items() if r[COL_THEME] == "light"}
    dark = {n: r for n, r in cells.items() if r[COL_THEME] == "dark"}
    for name, row in light.items():
        twin = cells.get(_twin_name(name))
        if twin is None or twin[COL_THEME] != "dark":
            problems.append(f"{name}: no dark twin {_twin_name(name)}")
            continue
        for label, col in (("route", COL_ROUTE), ("query", COL_QUERY), ("viewport", COL_VIEWPORT)):
            if row[col] != twin[col]:
                problems.append(f"{name}: its dark twin has a different {label} ({row[col]!r} against {twin[col]!r})")
    for name in dark:
        light_name = name[: -len(DARK_SUFFIX)] + ".png"
        if light.get(light_name) is None:
            problems.append(f"{name}: no light twin {light_name}")
    return problems


def _no_tiles_problems(cells):
    """map-no-tiles is built with an empty key in both themes; no other shot is (D-701)."""
    problems = []
    for name in NO_TILES_SHOTS:
        row = cells.get(name)
        if row is None:
            problems.append(f"{name}: no manifest row")
        elif NO_KEY_BUILD not in row[COL_BUILD] or "empty" not in row[COL_BUILD]:
            problems.append(f"{name}: Build {row[COL_BUILD]!r} is not a build with an empty {NO_KEY_BUILD}")
    for name, row in cells.items():
        if name not in NO_TILES_SHOTS and (NO_KEY_BUILD in row[COL_BUILD] or "no key" in row[COL_BUILD]):
            problems.append(f"{name}: only the map-no-tiles shots are built without a key")
    return problems


def test_manifest_has_both_themes_twinned_and_no_tiles_built_without_a_key():
    """30 rows: a light and a dark twin of each view, and map-no-tiles in both themes with an empty key."""
    cells = _manifest_cells()
    assert len(cells) == MIN_SCREENSHOTS
    assert sum(1 for r in cells.values() if r[COL_THEME] == "dark") == MIN_SCREENSHOTS // 2
    assert _theme_problems(cells) == []
    assert _no_tiles_problems(cells) == []


def test_theme_check_catches_a_lone_dark_row_a_different_query_and_a_bad_theme():
    cells = _manifest_cells()
    first_dark = next(n for n, r in cells.items() if r[COL_THEME] == "dark")
    first_light = first_dark[: -len(DARK_SUFFIX)] + ".png"

    # A dark row with no light twin.
    lone = {n: list(r) for n, r in cells.items() if n != first_light}
    assert any("no light twin" in p for p in _theme_problems(lone))

    # A light row with no dark twin.
    unpaired = {n: list(r) for n, r in cells.items() if n != first_dark}
    assert any("no dark twin" in p for p in _theme_problems(unpaired))

    # A twin whose query differs from its light shot's (and, separately, its route and viewport).
    for label, col, value in (
        ("query", COL_QUERY, "hide_self=0"),
        ("route", COL_ROUTE, "`/app/query`"),
        ("viewport", COL_VIEWPORT, PHONE_VIEWPORT),
    ):
        drift = {n: list(r) for n, r in cells.items()}
        drift[first_dark][col] = value
        assert any(f"different {label}" in p for p in _theme_problems(drift)), label

    # A Theme value outside the set.
    odd = {n: list(r) for n, r in cells.items()}
    odd[first_dark][COL_THEME] = "sepia"
    assert any("neither light nor dark" in p for p in _theme_problems(odd))

    # A dark theme on a file that is not a -dark file.
    wrong = {n: list(r) for n, r in cells.items()}
    wrong[first_light][COL_THEME] = "dark"
    assert any("must end in" in p for p in _theme_problems(wrong))


def test_no_tiles_check_catches_a_keyed_build_and_a_keyless_map_shot():
    cells = _manifest_cells()
    for name in NO_TILES_SHOTS:
        keyed = {n: list(r) for n, r in cells.items()}
        keyed[name][COL_BUILD] = "CARTO key"
        assert any(name in p and "empty" in p for p in _no_tiles_problems(keyed)), name
    other = next(n for n in cells if n not in NO_TILES_SHOTS)
    stray = {n: list(r) for n, r in cells.items()}
    stray[other][COL_BUILD] = f"no key (built with `{NO_KEY_BUILD}` empty)"
    assert any(other in p for p in _no_tiles_problems(stray))
    gone = {n: list(r) for n, r in cells.items() if n != NO_TILES_SHOTS[1]}
    assert any("no manifest row" in p for p in _no_tiles_problems(gone))


SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def _hash_problems(rows, folder):
    """Each manifest SHA-256 cell must be 64 lowercase hex and match the PNG's bytes (D-786)."""
    bad = []
    for name, (_, cell) in rows.items():
        if not SHA256_HEX.fullmatch(cell):
            bad.append(f"{name} (cell is not a 64-hex SHA-256)")
            continue
        path = folder / name
        if not path.is_file():
            bad.append(f"{name} (no image)")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != cell:
            bad.append(f"{name} (SHA-256 does not match the image)")
    return bad


def test_manifest_hashes_match_the_images():
    """Each manifest SHA-256 is the hash of that screenshot's bytes (no git history needed)."""
    rows = _manifest_rows()
    assert len(rows) >= MIN_SCREENSHOTS
    bad = _hash_problems(rows, SHOTS)
    assert not bad, f"manifest hashes that do not match: {bad}"


def test_manifest_hash_check_catches_a_mismatch(tmp_path):
    """Planted control: a wrong hash, a malformed cell and a missing image are each reported."""
    (tmp_path / "a.png").write_bytes(b"planted-bytes")
    good = hashlib.sha256(b"planted-bytes").hexdigest()
    assert not _hash_problems({"a.png": ("/x", good)}, tmp_path)
    assert _hash_problems({"a.png": ("/x", "0" * 64)}, tmp_path)
    assert _hash_problems({"a.png": ("/x", "f82189c8")}, tmp_path)
    assert _hash_problems({"b.png": ("/x", good)}, tmp_path)


# ---------------------------------------------------------------------------
# Links and anchors (D-325 item 5)
# ---------------------------------------------------------------------------

# Floor, measured 2026-10-07 on the finished docs (see the SUMMARY), rounded down to 5.
MIN_DOC_LINKS = 60

MD_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def github_slug(heading):
    """GitHub's heading anchor: lowercase, keep alphanumerics, space, hyphen, underscore."""
    kept = "".join(
        c for c in heading.lower() if c.isalnum() or c in " -_"
    )
    return kept.replace(" ", "-")


def _outside_fences(text):
    inside = False
    for number, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            inside = not inside
            continue
        if not inside:
            yield number, line


def heading_slugs(path):
    """The set of anchors a markdown file offers, duplicates numbered ``-1``, ``-2``."""
    seen = {}
    slugs = set()
    for _, line in _outside_fences(path.read_text()):
        match = HEADING.match(line)
        if not match:
            continue
        slug = github_slug(match.group(1))
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        slugs.add(slug if count == 0 else f"{slug}-{count}")
    return slugs


def _doc_links():
    """``[(doc, line, target, fragment)]`` for every non-external markdown link."""
    out = []
    for doc in all_doc_files():
        for number, line in _outside_fences(doc.read_text()):
            for ref in MD_LINK.findall(line):
                if ref.startswith(("http:", "https:", "mailto:")):
                    continue
                target, _, fragment = ref.partition("#")
                out.append((doc, number, target, fragment))
    return out


def test_slug_positive_control():
    """The slug function reproduces GitHub's slug for a heading with dashes and a quote."""
    heading = "What the upload route's identity check does \u2014 and does not \u2014 prove"
    assert github_slug(heading) == (
        "what-the-upload-routes-identity-check-does--and-does-not--prove"
    )


def test_relative_links_resolve():
    """Every relative link in README.md and docs/*.md points at a file or directory."""
    links = _doc_links()
    assert len(links) >= MIN_DOC_LINKS, f"only {len(links)} links found"
    broken = []
    for doc, number, target, _ in links:
        resolved = (doc.parent / target) if target else doc
        if not resolved.exists():
            broken.append(f"{doc.relative_to(REPO)}:{number} -> {target}")
    assert not broken, f"links that do not resolve: {broken}"


def test_anchors_match_headings():
    """Every ``#anchor`` is a heading slug in the file it points at."""
    links = [link for link in _doc_links() if link[3]]
    assert len(links) >= 5, "too few anchored links; the extraction is broken"
    # Positive control: a known anchor in a known heading resolves.
    assert "configuration" in heading_slugs(USER_GUIDE)
    broken = []
    for doc, number, target, fragment in links:
        resolved = (doc.parent / target) if target else doc
        if resolved.suffix != ".md" or not resolved.is_file():
            continue
        if fragment not in heading_slugs(resolved):
            broken.append(f"{doc.relative_to(REPO)}:{number} -> {target}#{fragment}")
    assert not broken, f"anchors with no matching heading: {broken}"


# ---------------------------------------------------------------------------
# Quoted messages (D-327)
# ---------------------------------------------------------------------------

# Floor on SUBSTANTIVE quoted messages (at least one fragment of MIN_FRAGMENT+ characters).
# Re-measured 2026-10-07 after WR-07: 27 quoted, 27 substantive; rounded down to 5.
MIN_QUOTED_MESSAGES = 25

QUOTED = re.compile(r"^> `([^`]+)`\s*$", re.MULTILINE)
# A placeholder is ``<words>``, optionally inside single quotes. The quotes are part of
# the claim: ``'<key>'`` says the app renders the value quoted (Python ``{key!r}``, or
# literal quotes around an interpolation), ``<key>`` says it renders it bare.
PLACEHOLDER = re.compile(r"('?)(<[a-z_ ]+>)('?)")
# Matching rule: a quoted line becomes ONE regex, searched for in ONE source file at a
# time, so its literal fragments must appear in that file in the doc's order, each
# separated from the next by exactly one interpolation where the doc has a placeholder.
# Before matching, each source file gets two normalisations.
# (1) String seams are removed: a closing quote, optional ``+``, a newline and an
# opening quote (with an optional ``f`` prefix) join the two literals into one.
# (2) Whitespace runs collapse to one space. Nothing else is loosened: a fragment is
# never trimmed, case-folded or matched by prefix. A word the source assembles at
# runtime (a plural chosen by a helper, a count) is written in the doc as a
# <placeholder>, and a placeholder matches only an interpolation (``{expr}`` or
# ``${expr}``, bounded in length) or the same ``<placeholder>`` spelled literally.
SEAM = re.compile(r"[\"']\s*\+?\s*\n\s*f?[\"']")
MIN_FRAGMENT = 8
# An interpolation in a Python f-string, a TS template literal or JSX text.
_INTERP = r"\$?\{[^{}\n]{1,80}\}"
# A bare interpolation must not be ``{x!r}``, which renders quotes the doc left out.
_INTERP_BARE = r"\$?\{[^{}\n]{1,80}(?<!!r)\}"
_INTERP_REPR = r"\{[^{}\n]{1,80}!r\}"


def _placeholder_regex(quoted, literal):
    lit = re.escape(literal)
    if quoted:
        return rf"(?:{_INTERP_REPR}|'{_INTERP}'|'{lit}')"
    return rf"(?:{_INTERP_BARE}|{lit})"


def message_regex(message):
    """One regex for a whole quoted message: fragments in order, placeholders between.

    A placeholder written with only one of its two quotes is malformed and raises, so a
    half-quoted doc line cannot slip through as either form.
    """
    out = []
    pos = 0
    for m in PLACEHOLDER.finditer(message):
        out.append(re.escape(re.sub(r"\s+", " ", message[pos : m.start()])))
        opened, literal, closed = m.groups()
        if opened != closed:
            raise ValueError(f"half-quoted placeholder {m.group(0)!r} in {message!r}")
        out.append(_placeholder_regex(bool(opened), literal))
        pos = m.end()
    out.append(re.escape(re.sub(r"\s+", " ", message[pos:])))
    return re.compile("".join(out))


def message_fragments(message):
    """The literal text between placeholders, whitespace runs collapsed."""
    pieces = PLACEHOLDER.sub("\x00", message).split("\x00")
    return [re.sub(r"\s+", " ", p) for p in pieces]


def is_substantive(message):
    """True when a message has a literal fragment of MIN_FRAGMENT or more characters.

    A message made only of placeholders and short glue (``no <name> for <path>``) can be
    matched by too much source text to prove anything, so it is still checked but never
    counted toward MIN_QUOTED_MESSAGES.
    """
    return any(len(f) >= MIN_FRAGMENT for f in message_fragments(message))


def normalise_source(text):
    """Join string-literal seams and collapse whitespace (the documented matching rule)."""
    return re.sub(r"\s+", " ", SEAM.sub("", text))


def _is_test_source(path):
    """A frontend file that only tests run: ``src/test/``, ``__tests__``, ``.test.``/``.spec.``."""
    rel = path.relative_to(REPO / "frontend" / "src").parts
    return (
        rel[0] == "test"
        or "__tests__" in rel
        or ".test." in path.name
        or ".spec." in path.name
    )


def _source_paths():
    paths = [
        REPO / "cli.py",
        REPO / "prowl_guards.py",
        REPO / "prowl_beacons.py",
        REPO / "prowl_collectors.py",
    ]
    paths += sorted((REPO / "backend").rglob("*.py"))
    for ext in ("*.ts", "*.tsx"):
        paths += [
            p
            for p in sorted((REPO / "frontend" / "src").rglob(ext))
            if not _is_test_source(p)
        ]
    return paths


def _python_code(text):
    """Python source with comments and docstrings blanked; string literals kept.

    A message that survives only in a comment or a docstring is not one the app prints.
    """
    lines = text.splitlines(keepends=True)
    cut = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            row, col = tok.start
            cut[row] = min(col, cut.get(row, col))
    for row, col in cut.items():
        lines[row - 1] = lines[row - 1][:col] + "\n"
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, owners) and node.body:
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                for row in range(first.lineno, first.end_lineno + 1):
                    lines[row - 1] = "\n"
    return "".join(lines)


def _code_only(path):
    text = path.read_text(errors="replace")
    if path.suffix == ".py":
        return _python_code(text)
    return _strip_ts_comments(text)


def _source_texts():
    """``{relative path: normalised text}``, one entry per source file (never joined).

    Comments and docstrings are removed first, and frontend test helpers are not read.
    """
    return {str(p.relative_to(REPO)): normalise_source(_code_only(p)) for p in _source_paths()}


def test_source_haystack_excludes_comments_docstrings_and_test_helpers():
    """Controls: a comment or docstring is blanked, a literal is kept, src/test/ is skipped."""
    sample = (
        '"""module doc only-in-docstring"""\n'
        "def f():\n"
        '    """func doc only-in-docstring"""\n'
        '    x = "kept literal text"  # only-in-comment\n'
        "    # only-in-comment\n"
        "    return x\n"
    )
    code = _python_code(sample)
    assert "kept literal text" in code
    assert "only-in-comment" not in code
    assert "only-in-docstring" not in code
    names = {str(p.relative_to(REPO / "frontend" / "src")) for p in _source_paths()
             if REPO / "frontend" / "src" in p.parents}
    assert names, "no frontend source collected"
    assert not [n for n in names if n.startswith("test/") or ".test." in n], names


def find_message(message, sources):
    """The source file whose normalised text holds the whole message, or ``None``."""
    pattern = message_regex(message)
    for name, text in sources.items():
        if pattern.search(text):
            return name
    return None


def _quoted_messages():
    out = []
    for name in ("troubleshooting.md", "field-workflow.md"):
        doc = DOCS / name
        out += [(name, m) for m in QUOTED.findall(doc.read_text())]
    return out


def test_normaliser_joins_a_real_concatenation_seam():
    """Positive control on real source: text spanning a seam is found only once normalised."""
    raw = (REPO / "frontend" / "src" / "format" / "posture.ts").read_text()
    seam = re.search(r'"([^"\n]{30,})" \+\n\s*"([^"\n]{30,})"', raw)
    assert seam is not None, "posture.ts no longer holds a concatenated literal to test with"
    spanning = seam.group(1)[-20:] + seam.group(2)[:20]
    assert spanning not in raw
    assert spanning in normalise_source(raw)


def test_message_regex_controls():
    """A real message is found; the reviewer's three misquotes of real messages are not.

    The variants are built at runtime from the doc's own lines, so this tracks the docs.
    """
    sources = _source_texts()
    messages = [m for _, m in _quoted_messages()]
    gaps = next(m for m in messages if m.startswith("gaps: "))
    session = next(m for m in messages if m.startswith("session '<key>'"))
    # Positive control: the real lines are found, each in exactly one file region.
    assert find_message(gaps, sources) is not None
    assert find_message(session, sources) is not None
    # Swapped counters: the doc would tell the operator the wrong counter means what.
    swapped = gaps.replace("too-long", "\0").replace("gps-jump", "too-long")
    swapped = swapped.replace("\0", "gps-jump")
    assert swapped != gaps
    assert find_message(swapped, sources) is None, swapped
    # Dropped quotes: the app renders the key with !r, so a bare <key> is a misquote.
    unquoted = session.replace("'<key>'", "<key>")
    assert unquoted != session
    assert find_message(unquoted, sources) is None, unquoted
    # Junk filler around a real fragment: fragments are not matched one at a time.
    assert find_message("xx <n> total, <n> zz", sources) is None


def test_substantive_message_control():
    """A placeholder-and-glue message does not count; one long fragment makes it count."""
    assert not is_substantive("no <name> for <path>")
    assert is_substantive("upload carries <n> files, above the <max> this route accepts")


def test_quoted_messages_exist_in_source():
    """Every quoted message in the two docs is, whole and in order, in one app source file."""
    messages = _quoted_messages()
    substantive = [m for _, m in messages if is_substantive(m)]
    assert len(substantive) >= MIN_QUOTED_MESSAGES, (
        f"only {len(substantive)} quoted messages with a fragment of {MIN_FRAGMENT}+"
        f" characters (of {len(messages)} quoted)"
    )
    sources = _source_texts()
    missing = [f"{name}: {message!r}" for name, message in messages
               if find_message(message, sources) is None]
    assert not missing, f"quoted messages not found in app source: {missing}"


def _launcher_dialog_titles():
    """Python launch dialog titles plus the stub's StubTitle strings (derived, not restated)."""
    src = LAUNCHER_SWIFT.read_text(encoding="utf-8")
    block = src.split("enum StubTitle {", 1)[1].split("}", 1)[0]
    stub = re.findall(r'static let \w+ = "([^"]*)"', block)
    return list(cli.LAUNCH_DIALOG_TITLES) + stub


def _missing_titles(titles, text):
    return [t for t in titles if t not in text]


def test_troubleshooting_names_every_launcher_dialog_title():
    titles = _launcher_dialog_titles()
    assert len(titles) >= MIN_LAUNCHER_TITLES, titles
    text = TROUBLESHOOTING.read_text(encoding="utf-8")
    missing = _missing_titles(titles, text)
    assert not missing, f"launcher dialog titles missing from troubleshooting.md: {missing}"


def test_launcher_title_binding_finds_a_planted_omission():
    text = TROUBLESHOOTING.read_text(encoding="utf-8")
    assert _missing_titles(["A title nobody wrote"], text) == ["A title nobody wrote"]
