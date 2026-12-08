"""V-21 (API-09) -- no remote URL appears anywhere in the frontend's source.

The census is index.html + src/** + public/** (D-18; Vite ships public/ verbatim).

The constraint is the spec's: **everything but map tiles must work with no network.**
The backend's half is already closed -- ``docs_url=None`` / ``redoc_url=None`` removed the
two CDN-backed documentation routes (T-03-17), and
``test_api_sessions.py::test_no_backend_source_file_names_the_documentation_cdn`` pins that
no file under ``backend/`` names the host. This module is the frontend's half: the egress
the backend closed must not be reopened by a font import, an icon CDN, or a script tag in
``index.html``.

**Two tests, deliberately a pair.** An absence assertion over a derivation that produced
nothing passes forever and measures nothing -- STATE.md's recurring finding, and the reason
``test_backend_schemas.py:342``/``:385`` are written as an absence claim beside a positive
control. Arm 1 asserts its own derivation non-empty at every narrowing step; arm 2 plants
all four needles inside the scanned tree and requires **the same helper** to report them.
"""

import pathlib
import re

from conftest import REPO

#: The one place the scanned tree is named. Both the census and its own anti-vacuity
#: diagnostic read it, so a mutation that points the scan somewhere else cannot leave the
#: failure message truthfully naming a directory the run never looked at.
FRONTEND = REPO / "frontend"

#: Every spelling of "this file reaches the network" that the offline constraint forbids.
#: ``http://`` and ``https://`` catch a script tag, a fetch, or a CSS ``url()``;
#: ``@import url(`` catches a stylesheet import even written protocol-relative; and
#: ``fonts.googleapis`` is named on its own because a web-font import is the single most
#: likely way this guarantee gets reopened by accident.
NEEDLES = ("https://", "http://", "@import url(", "fonts.googleapis")

#: Members the census MUST contain. A non-empty census over the WRONG files is still
#: vacuous, so the glob is pinned to specific names rather than only to a count: the HTML
#: entry point (where a script tag would live), the JS entry point, and the design-token
#: stylesheet (where an ``@import`` of a web font would live). One name per file *kind*
#: the needles can hide in.
#: ``favicon.svg`` is the public asset kind (D-18): Vite copies ``public/`` verbatim.
REQUIRED_MEMBERS = ("index.html", "main.tsx", "tokens.css", "tiles.ts", "favicon.svg")

#: D-212 -- the ONE exception to the offline claim, by EXACT repo-relative path and EXACT
#: strings. The tile template, plus both attribution URLs because CARTO's terms require
#: OpenStreetMap and CARTO attribution (RESEARCH A3 / UI-SPEC R-08-13). D-224: the
#: template carries a ``{key}`` placeholder; no key value appears anywhere in this test.
TILE_MODULE = "frontend/src/map/tiles.ts"
FAVICON = "frontend/public/favicon.svg"
SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED = {
    TILE_MODULE: (
        "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png?key={key}",
        "https://www.openstreetmap.org/copyright",
        "https://carto.com/attributions",
    ),
    # D-18: the SVG namespace, allowed by exact path the way the tile URL is. A future
    # public SVG adds its own key deliberately. WR-02: the allowance is the exact xmlns
    # attribute, not the bare namespace string, so it cannot act as a URL prefix.
    FAVICON: (f'xmlns="{SVG_NS}"',),
}

#: Arm 2's planted file. Named with a ``__``-fenced stem so it cannot collide with a real
#: source file, and `.tmp.ts` so that `git status` shows it unmistakably if a crash ever
#: outruns the ``finally``.
PROBE_NAME = "__offline_probe__.tmp.ts"


def _frontend_sources(root=None):
    """Every file the built bundle ships: ``frontend/index.html`` + ``src/**`` + ``public/**``.

    Vite copies ``public/`` verbatim to the dist root, so it ships and is scanned.

    **A fresh ``pathlib`` glob, deliberately NOT ``codescan.source_files()``.** That census
    is an allow-list of ``cli.py``, ``prowl_guards.py``, ``engine/`` and ``backend/``
    (``tests/codescan.py:306-307``) -- it enumerates Python only and **can never see
    ``frontend/``**. A ``codescan``-shaped scan here would run over ZERO files, report the
    forbidden URLs absent, and keep reporting it absent no matter what the frontend did.
    A census over an empty set makes an absence claim vacuous *and permanent*, which is
    strictly worse than having no test at all.

    ``root`` exists so the falsification can point the derivation at a nonexistent
    directory and confirm arm 1 goes RED on its own anti-vacuity assertion rather than
    passing.
    """
    root = pathlib.Path(root) if root is not None else FRONTEND
    files = []
    index = root / "index.html"
    if index.is_file():
        files.append(index)
    files.extend(p for p in (root / "src").rglob("*") if p.is_file())
    files.extend(p for p in (root / "public").rglob("*") if p.is_file())
    return sorted(files)


def _needles_in(rel, text):
    """Needles found in ``text`` of the file at repo-relative path ``rel``.

    If ``rel`` is a key of ALLOWED, each allowed string is removed first, so the exception
    is exactly as wide as its strings. WR-02: an occurrence is removed only where the string
    ENDS -- the next character closes a quote, or it already ends in one -- so an allowed
    string cannot act as a prefix (``{SVG_NS}.evil.example/p`` keeps its ``http://``).
    """
    for allowed in ALLOWED.get(rel, ()):
        end = "" if allowed[-1] in "\"'`" else "(?=[\"'`])"
        text = re.sub(re.escape(allowed) + end, "", text)
    return [needle for needle in NEEDLES if needle in text]


def _scan(files):
    """Read each file's RAW text and return the ``(path, needle)`` pairs found.

    **Raw text, never ``codescan.code_only``.** Every needle here is a URL, i.e. a STRING
    LITERAL, and ``code_only`` blanks every string token across its whole span -- a code
    scan would report the hosts absent *unconditionally*, passing just as happily against
    a file that fetched from one. ``tests/codescan.py:86-91`` sanctions the raw read for
    exactly this case. Raw is also strictly stronger: the guarantee is broken by the URL
    appearing anywhere -- in code, in a comment, or in prose a later reader copies into
    code -- so there is no false positive to protect against.

    Returns ``(offenders, total_bytes)``. ``total_bytes`` is the third narrowing step:
    it proves the files were READ, not merely listed.
    """
    offenders = []
    total_bytes = 0
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        total_bytes += len(text)
        rel = str(path.relative_to(REPO))
        for needle in _needles_in(rel, text):
            offenders.append((rel, needle))
    return offenders, total_bytes


def test_no_remote_url_appears_in_the_source():
    """No ``https://``, ``http://``, ``@import url(`` or ``fonts.googleapis`` in the bundle's source.

    Everything but map tiles must work with no network. D-212: the claim is absolute
    everywhere except exactly ALLOWED's strings in exactly TILE_MODULE, and arms 3-5 prove
    that exception is neither by string, nor by file name, nor wider than its strings.

    The derivation is asserted non-empty at **three narrowing steps** before the absence
    claim is made: the glob found files, the set contains the specific members the needles
    could hide in, and the bytes actually read are non-zero. Point ``_frontend_sources()``
    at a nonexistent directory and this test goes RED on step 1 -- that mutation is the
    whole reason the row exists.
    """
    files = _frontend_sources()

    # Step 1 -- the glob found something at all.
    assert files, (
        "_frontend_sources() enumerated ZERO files, so every absence claim below would be"
        f" reading an empty derivation. Looked under {FRONTEND}."
    )

    # Step 2 -- and it found the RIGHT something. A non-empty census over the wrong files
    # is still vacuous.
    names = {p.name for p in files}
    for required in REQUIRED_MEMBERS:
        assert required in names, (
            f"{required} -- a file a forbidden URL could hide in -- is NOT in the census,"
            " so the scan's clean verdict says nothing about it."
            f" Found {len(files)} files: {sorted(names)}"
        )

    # Step 2b -- the exception is alive: every allowed string really is in its file.
    for rel, strings in ALLOWED.items():
        text = (REPO / rel).read_text(encoding="utf-8")
        for allowed in strings:
            assert allowed in text, (
                f"{rel} no longer holds an allowed string -- a dead exception, an allowance"
                " for text that is not there."
            )

    offenders, total_bytes = _scan(files)

    # Step 3 -- the files were read, not merely listed.
    assert total_bytes > 0, (
        f"the scan listed {len(files)} files but read 0 bytes from them, so it would"
        " report 'clean' for a tree whose every line fetched from a CDN. The derivation"
        " is broken, not the code."
    )

    assert offenders == [], (
        f"these frontend sources name a remote URL: {offenders}. Everything but map tiles"
        " must work with no network; the CDN egress already closed on the backend with"
        " docs_url=None / redoc_url=None must not be reopened by the frontend."
    )


def test_the_offline_scan_would_see_a_remote_url_if_it_were_there():
    """The positive control for the arm above: the same derivation DOES report a planted URL.

    An absence assertion is only worth its ink beside a demonstration that the derivation
    it rests on can still see the thing it claims is absent. Plan 03-04's recorded
    falsification was an AST criterion that stayed GREEN against its own mutation, which is
    exactly what this pair exists to make impossible.

    The probe is written **inside the scanned tree** and the scan is re-run through
    ``_frontend_sources()`` + ``_scan()`` -- the same two functions arm 1 uses. A control
    that called a different derivation would prove nothing about arm 1.
    """
    probe = FRONTEND / "src" / PROBE_NAME
    try:
        probe.write_text(
            "// offline-scan positive control -- removed in a finally block\n"
            'export const A = "https://fonts.googleapis.com/css2?family=Inter";\n'
            'export const B = "http://example.invalid/icon.svg";\n'
            'export const C = "@import url(theme.css)";\n',
            encoding="utf-8",
        )

        files = _frontend_sources()
        assert probe in files, (
            f"the probe was written to {probe} but _frontend_sources() did not enumerate"
            " it, so the glob does not see new files under frontend/src and arm 1's clean"
            f" verdict covers an unknown subset. Census: {len(files)} files."
        )

        offenders, total_bytes = _scan(files)
        assert total_bytes > 0, "the control read zero bytes; the derivation is broken"

        reported = {needle for path, needle in offenders if path.endswith(PROBE_NAME)}
        assert reported == set(NEEDLES), (
            "the scan failed to report every planted needle, so arm 1's clean verdict"
            f" means nothing for the ones it missed. Missed: {sorted(set(NEEDLES) - reported)}."
            f" Full offender list: {offenders}"
        )
    finally:
        probe.unlink(missing_ok=True)

    # And the tree is left exactly as it was found -- a probe surviving the run would be a
    # committable artefact inside frontend/src (T-05-62).
    assert not probe.exists(), f"the positive control left {probe} behind"


def _plant_and_scan(path, text):
    """Write ``text`` at ``path`` inside the scanned tree, scan, and return the offenders."""
    path.write_text(text, encoding="utf-8")
    files = _frontend_sources()
    assert path in files, f"the probe {path} was not enumerated by _frontend_sources()"
    offenders, _ = _scan(files)
    return [(p, n) for p, n in offenders if p == str(path.relative_to(REPO))]


def test_the_tile_exception_is_by_path_not_by_string():
    """Arm 3: the three allowed strings in ANY other file are still reported."""
    probe = FRONTEND / "src" / "__offline_probe_tile__.tmp.ts"
    try:
        reported = _plant_and_scan(probe, "\n".join(ALLOWED[TILE_MODULE]) + "\n")
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists(), f"the control left {probe} behind"
    assert any(n == "https://" for _, n in reported), (
        "the allowed strings were NOT reported in a file other than the tile module, so the"
        " exception is keyed on the string, not the path."
    )


def test_the_tile_exception_is_by_exact_path_not_file_name():
    """Arm 4: a file merely NAMED tiles.ts in another directory is still scanned in full."""
    probe_dir = FRONTEND / "src" / "__offline_probe_dir__"
    probe = probe_dir / "tiles.ts"
    try:
        probe_dir.mkdir()
        reported = _plant_and_scan(probe, "\n".join(ALLOWED[TILE_MODULE]) + "\n")
    finally:
        probe.unlink(missing_ok=True)
        if probe_dir.exists():
            probe_dir.rmdir()
    assert not probe.exists() and not probe_dir.exists(), "the control left files behind"
    assert any(n == "https://" for _, n in reported), (
        "a file named tiles.ts in another directory was NOT reported, so the exception is"
        " keyed on the file name, not the exact path."
    )


def test_any_other_url_in_the_tile_module_still_fails():
    """Arm 5: the exception is exactly its strings -- a second URL in the module is reported."""
    real = (REPO / TILE_MODULE).read_text(encoding="utf-8")
    assert _needles_in(TILE_MODULE, real) == [], "the real tile module is not clean"
    planted = real + '\nexport const X = "https://example.invalid/x";\n'
    assert "https://" in _needles_in(TILE_MODULE, planted), (
        "an extra URL inside the tile module was NOT reported, so the exception is wider"
        " than its three strings."
    )


def test_a_planted_url_in_a_public_asset_is_reported():
    """D-18: an external href and an ``@import url(`` planted in frontend/public are reported."""
    probe = FRONTEND / "public" / "__offline_probe__.tmp.svg"
    try:
        reported = _plant_and_scan(
            probe,
            '<svg><image href="https://example.invalid/x.png"/>'
            "<style>@import url(theme.css)</style></svg>\n",
        )
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists(), f"the control left {probe} behind"
    assert {n for _, n in reported} >= {"https://", "@import url("}, reported


def test_the_namespace_allowance_is_by_path_not_by_string():
    """D-18: SVG_NS alone in any public file other than the favicon is reported."""
    probe = FRONTEND / "public" / "__offline_probe_ns__.tmp.svg"
    try:
        reported = _plant_and_scan(probe, f'<svg xmlns="{SVG_NS}"/>\n')
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists(), f"the control left {probe} behind"
    assert any(n == "http://" for _, n in reported), (
        "the namespace was NOT reported outside the favicon, so the allowance is keyed on"
        " the string, not the path."
    )


def test_any_other_url_in_the_favicon_still_fails():
    """D-18: the favicon allowance is exactly the namespace; a second URL is reported."""
    real = (REPO / FAVICON).read_text(encoding="utf-8")
    assert _needles_in(FAVICON, real) == [], "the real favicon is not clean"
    planted = real + '\n<a href="https://example.invalid/x"/>\n'
    assert "https://" in _needles_in(FAVICON, planted), (
        "an extra URL inside the favicon was NOT reported, so the allowance is wider than"
        " the namespace."
    )
    # WR-02: a URL that merely STARTS with the namespace is not the namespace.
    for prefixed in (
        f'<a x="{SVG_NS}.evil.example/p"/>',
        f'<svg xmlns="{SVG_NS}.evil.example/p"/>',
        f"<a x='{SVG_NS}/x'/>",
    ):
        assert "http://" in _needles_in(FAVICON, real + prefixed), (
            f"{prefixed} was NOT reported, so the namespace allowance acts as a prefix."
        )


def test_the_tile_allowance_is_not_a_prefix():
    """WR-02: an allowed tile string extended into another URL is still reported."""
    real = (REPO / TILE_MODULE).read_text(encoding="utf-8")
    for allowed in ALLOWED[TILE_MODULE]:
        planted = real + f'\nexport const X = "{allowed}.evil.example/p";\n'
        assert "https://" in _needles_in(TILE_MODULE, planted), (
            f"{allowed!r} acts as a prefix: an extension of it was NOT reported."
        )


#: Forms that make a served SVG fetch or execute, labelled. NEEDLES are substring checks for
#: absolute URLs; a protocol-relative ``url(//...)``, an ``<image href>`` or an inline script
#: slips past them (15-RESEARCH Pattern 3). Fragment ``url(#id)`` is the one permitted form.
_HYGIENE = (
    ("@import", re.compile(r"@import")),
    ("non-fragment url(", re.compile(r"url\((?!#)")),
    ("href=", re.compile(r"\bhref\s*=")),
    ("<image", re.compile(r"<image")),
    ("<script", re.compile(r"<script")),
    ("<foreignObject", re.compile(r"<foreignObject")),
    ("on*= attribute", re.compile(r"\son[a-z]+\s*=")),
)


def _svg_hygiene(text):
    """Labels of the forbidden SVG forms present in ``text``."""
    return [label for label, rx in _HYGIENE if rx.search(text)]


def _hygiene_svgs():
    """Every SVG that ships (frontend/public) or is brand source (docs/brand), sorted."""
    files = list((FRONTEND / "public").rglob("*.svg"))
    files.extend((REPO / "docs" / "brand").glob("*.svg"))
    return sorted(files)


def test_served_and_brand_svgs_pass_the_hygiene_arm():
    files = _hygiene_svgs()
    names = {p.name for p in files}
    assert "favicon.svg" in names, f"favicon.svg missing from the SVG census: {sorted(names)}"
    brand = [p for p in files if p.parent == REPO / "docs" / "brand"]
    assert len(brand) == 8, f"expected exactly 8 docs/brand SVGs, found {len(brand)}"
    total = 0
    bad = {}
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        total += len(text)
        hits = _svg_hygiene(text)
        if hits:
            bad[str(p.relative_to(REPO))] = hits
    assert total > 0, "the hygiene census read zero bytes"
    assert bad == {}, f"SVGs hold remote-reference or active-content forms: {bad}"


def test_the_hygiene_arm_sees_each_forbidden_form(tmp_path):
    probe = tmp_path / "probe.svg"
    probe.write_text(
        '<svg><style>@import "x";</style><rect fill="url(//cdn.example.invalid/x)"/>'
        '<image href="x.png"/><script>1</script><foreignObject/>'
        '<g onload="x"/></svg>',
        encoding="utf-8",
    )
    hits = _svg_hygiene(probe.read_text(encoding="utf-8"))
    assert set(hits) == {label for label, _ in _HYGIENE}, hits
    ok = tmp_path / "ok.svg"
    ok.write_text('<svg><g mask="url(#fixes)" clip-path="url(#cap40)"/></svg>', encoding="utf-8")
    assert _svg_hygiene(ok.read_text(encoding="utf-8")) == []
