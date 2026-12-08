"""Standing census: the brand never reaches a data encoding (BRAND-04).

Why: the Fix accent (24CDE0) has a contrast on white of about 1.9:1, below any data floor,
and the brand reserves it for one point in the logo. If it leaked into a map, chip, tier,
legend, popup or table style it would assert a meaning it does not carry (D-16). The app also
ships only four allowlisted, hash-pinned font files (D-17 as replaced in Phase 29), and the
wordmark geometry is an exact copy of the brand file (D-02).

Every absence claim is paired with a planted control run through the SAME helpers, and an
anti-vacuity row proves the haystack holds the data-encoding files.

Haystack: frontend/index.html, frontend/src/**, frontend/public/**, backend/**/*.py, raw text,
excluding *.test.ts, *.test.tsx and frontend/src/test/** (they never ship in the bundle).

Scope: fonts named in docs (the descriptor's monospace stack names a font but ships none) are
out of scope because docs never load in the app (D-12). The dist/ build output is checked by
the recorded build check, not here, so no row of this file can pass vacuously on a missing dist.
"""

import hashlib
import pathlib
import re
import xml.etree.ElementTree as ET

REPO = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = REPO / "frontend"

#: Every spelling of the Fix accent: hex (any case, with or without alpha digits), rgb() and
#: rgba() in comma or space syntax, hsl()/hsla() (24CDE0 is hsl(186 75% 51%)), and the token.
FIX = re.compile(
    r"24cde0"
    r"|rgba?\(\s*36[\s,]+205[\s,]+224\b"
    r"|hsla?\(\s*186(?:\.\d+)?(?:deg)?[\s,]+75(?:\.\d+)?%"
    r"|--brand-fix",
    re.IGNORECASE,
)

FIX_ALLOWED = {
    "frontend/src/styles/tokens.css": 1,
    "frontend/src/components/Wordmark.css": 1,
    "frontend/public/favicon.svg": 2,
}

DATA_ENCODING_FILES = (
    "frontend/src/map/markerStyle.ts",
    "frontend/src/map/cluster.ts",
    "frontend/src/map/clusterMark.ts",
    "frontend/src/map/lens.ts",
    "frontend/src/map/features.ts",
    "frontend/src/map/tiles.ts",
    "frontend/src/map/RouteMapCanvas.tsx",
    "frontend/src/routes/RouteMap.css",
    "frontend/src/components/MapLegend.css",
    "frontend/src/components/MapPopup.css",
    "frontend/src/components/SecurityChip.css",
    "frontend/src/components/PqcChip.css",
    "frontend/src/components/TierLine.css",
    "frontend/src/components/GeoCell.css",
    "frontend/src/components/IntegrityBadge.css",
    "frontend/src/components/PostureCard.css",
    "frontend/src/components/CollectorBadge.css",
    "frontend/src/routes/NetworkTable.css",
    "frontend/src/routes/PqcPosture.css",
    # Phase 19/20 status encodings
    "frontend/src/components/StatusGlyph.css",
    "frontend/src/map/statusBadge.ts",
    "frontend/src/map/compareFeatures.ts",
    "frontend/src/routes/CompareMap.css",
    "frontend/src/components/SecurityChangeMark.css",
    "frontend/src/styles/tokens.css",
    "frontend/src/styles/tokens-dark.css",
)

FONT_SUFFIXES = {".woff", ".woff2", ".ttf", ".otf", ".eot"}
SKIP_DIRS = {"node_modules", "dist"}
WORDMARK = REPO / "frontend" / "src" / "components" / "Wordmark.tsx"
BRAND_SVG = REPO / "docs" / "brand" / "prowl-logo.svg"


def _is_test_file(rel):
    return (
        rel.endswith((".test.ts", ".test.tsx"))
        or rel.startswith("frontend/src/test/")
    )


def _haystack():
    files = []
    index = FRONTEND / "index.html"
    if index.is_file():
        files.append(index)
    for sub in ("src", "public"):
        files += [p for p in (FRONTEND / sub).rglob("*") if p.is_file()]
    files += [p for p in (REPO / "backend").rglob("*.py") if p.is_file()]
    kept = []
    for p in files:
        if SKIP_DIRS & set(p.relative_to(REPO).parts):
            continue
        if "__pycache__" in p.parts:
            continue
        if _is_test_file(str(p.relative_to(REPO))):
            continue
        kept.append(p)
    return sorted(set(kept))


def _fix_hits(text):
    """Line numbers (1-based) whose text mentions the Fix accent in any spelling."""
    return [n for n, line in enumerate(text.splitlines(), 1) if FIX.search(line)]


def _scan_fix(files):
    """Return ({rel: [line numbers]}, total bytes read) over ``files``."""
    hits = {}
    total = 0
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        total += len(text)
        lines = _fix_hits(text)
        if lines:
            hits[str(p.relative_to(REPO))] = lines
    return hits, total


def _alias_lines(css):
    """Declarations other than --brand-fix whose value mentions brand-fix."""
    out = []
    for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]*);", css):
        if m.group(1) != "--brand-fix" and "brand-fix" in m.group(2).lower():
            out.append(m.group(1))
    return out


def test_fix_reaches_only_the_brand_allowlist():
    hits, total = _scan_fix(_haystack())
    assert total > 0
    stray = {k: v for k, v in hits.items() if k not in FIX_ALLOWED}
    assert stray == {}, f"the Fix accent appears outside the brand allowlist: {stray}"
    for rel, count in FIX_ALLOWED.items():
        assert len(hits.get(rel, [])) == count, (rel, hits.get(rel))
    tokens = (REPO / "frontend/src/styles/tokens.css").read_text(encoding="utf-8").splitlines()
    line = tokens[hits["frontend/src/styles/tokens.css"][0] - 1]
    assert re.match(r"^\s*--brand-fix:\s*#24CDE0;", line), line
    css = (REPO / "frontend/src/components/Wordmark.css").read_text(encoding="utf-8").splitlines()
    wline = css[hits["frontend/src/components/Wordmark.css"][0] - 1]
    assert "var(--brand-fix)" in wline
    assert not re.search(r"24cde0|rgb\(", wline, re.IGNORECASE), wline


def test_no_token_aliases_the_fix_token():
    for rel in ("frontend/src/styles/tokens.css", "frontend/src/styles/tokens-dark.css"):
        css = (REPO / rel).read_text(encoding="utf-8")
        assert _alias_lines(css) == [], rel


def test_the_alias_check_reports_a_planted_alias():
    planted = ":root { --brand-fix: #24CDE0; --color-x: var(--brand-fix); }"
    assert _alias_lines(planted) == ["--color-x"]


def test_fix_allowlist_is_not_stale():
    for rel in FIX_ALLOWED:
        path = REPO / rel
        assert path.is_file(), rel
        assert _fix_hits(path.read_text(encoding="utf-8")), f"{rel} has no hit; dead allowance"


def test_census_holds_the_data_encoding_files():
    assert len(DATA_ENCODING_FILES) >= 18
    hay = {str(p.relative_to(REPO)) for p in _haystack()}
    for rel in DATA_ENCODING_FILES:
        assert (REPO / rel).is_file(), f"{rel} does not exist"
        assert rel in hay, f"{rel} is not in the census haystack"
    _, total = _scan_fix(_haystack())
    assert total > 0


def test_a_planted_fix_in_the_map_tree_is_reported():
    hex_probe = FRONTEND / "src" / "map" / "__fix_probe__.tmp.css"
    tok_probe = FRONTEND / "src" / "map" / "__fix_probe_token__.tmp.css"
    # WR-01: the translucent and modern-syntax spellings a halo or chip style would use.
    spelled = {
        FRONTEND / "src" / "map" / "__fix_probe_rgba__.tmp.css": ".a { fill: rgba(36,205,224,.5); }\n",
        FRONTEND / "src" / "map" / "__fix_probe_rgbsp__.tmp.css": ".b { fill: rgb(36 205 224); }\n",
        FRONTEND / "src" / "map" / "__fix_probe_rgbsl__.tmp.css": ".c { fill: rgb(36 205 224 / 40%); }\n",
        FRONTEND / "src" / "map" / "__fix_probe_hsl__.tmp.css": ".d { fill: hsl(186 75% 51%); }\n",
        FRONTEND / "src" / "map" / "__fix_probe_hsla__.tmp.css": ".e { fill: hsla(186deg, 75.2%, 51%, .3); }\n",
    }
    probes = [hex_probe, tok_probe, *spelled]
    try:
        hex_probe.write_text(".x { fill: #24cde0; }\n", encoding="utf-8")
        tok_probe.write_text(".y { stroke: var(--brand-fix); }\n", encoding="utf-8")
        for path, text in spelled.items():
            path.write_text(text, encoding="utf-8")
        files = _haystack()
        assert all(p in files for p in probes)
        hits, _ = _scan_fix(files)
        for p in probes:
            assert str(p.relative_to(REPO)) in hits, p.name
    finally:
        for p in probes:
            p.unlink(missing_ok=True)
    assert not any(p.exists() for p in probes)


# --- fonts (D-17, replaced by the allowlist census in Phase 29) ---


#: WR-05: a font embedded without shipping a font file -- a data: URI or a MIME type in any
#: text file (CSS in public/, a <style> in index.html, a string in a .ts or .tsx).
EMBEDDED_FONT = re.compile(
    r"font/(?:woff2?|ttf|otf|sfnt|collection)|application/(?:x-)?font|vnd\.ms-fontobject",
    re.IGNORECASE,
)


def _font_walk():
    """Every file under frontend/, skipping node_modules and dist, sorted."""
    return sorted(
        p
        for p in FRONTEND.rglob("*")
        if p.is_file() and not SKIP_DIRS & set(p.relative_to(FRONTEND).parts)
    )


#: The four bundled font files (D-689): repo path to SHA256, the pins of docs/design/fonts.
FONT_ALLOW = {
    "frontend/src/assets/fonts/instrument-sans-latin-400.woff2": "2cc84738e790c9a6063cfcb9c988bffc683599b0c3cc6ca89d9e248b0a790c4d",
    "frontend/src/assets/fonts/instrument-sans-latin-600.woff2": "7a8bdcaeae6249109b34953b0925d012241f51aeb1dbf4ea9a085c7bd85190c8",
    "frontend/src/assets/fonts/jetbrains-mono-latin-400.woff2": "c40a7b12edd30f1e8fa223e10c8769e3694c7ee27f3aa00b30c24bac37636c6c",
    "frontend/src/assets/fonts/jetbrains-mono-latin-600.woff2": "5b9097252476ffc5ff1f0356f9ebce22669b4f2107c362cb6068e29c2a1f8a53",
}

#: The one stylesheet allowed to declare faces, and its exact block count: four family
#: blocks plus the two G1-7 unicode-range borrow blocks.
FONT_FACE_ALLOW = {"frontend/src/styles/fonts.css": 6}

FONT_FACES_CSS = "frontend/src/styles/fonts.css"
AT_FONT_FACE = "@font-" + "face"
BORROW_RANGE = [
    "U+25C6", "U+00B1", "U+26A0", "U+2713", "U+2715", "U+2298", "U+2205",
    "U+25B2", "U+25BC", "U+0394", "U+2218", "U+2248", "U+00B7",
]
WOFF2_MAGIC = b"wOF2"


def _font_file_offender(rel, data):
    """Return a reason when a font file is not an allowlisted path with its pinned bytes."""
    if rel not in FONT_ALLOW:
        return "font file"
    if hashlib.sha256(data).hexdigest() != FONT_ALLOW[rel] or data[:4] != WOFF2_MAGIC:
        return "font bytes"
    return None


def _font_text_offenders(rel, text):
    """Reasons for one text file: a face count off its allowance, or an embedded font."""
    found = []
    if text.lower().count(AT_FONT_FACE) != FONT_FACE_ALLOW.get(rel, 0):
        found.append((rel, AT_FONT_FACE))
    if EMBEDDED_FONT.search(text):
        found.append((rel, "embedded font"))
    return found


def _font_offenders():
    """Return (offenders, files visited) under frontend/, skipping node_modules and dist.

    Font files by suffix anywhere (allowlisted paths must hold their pinned bytes); the face
    count of EVERY text file against FONT_FACE_ALLOW (zero when unlisted) and embedded font
    MIME types in every text file (WR-05). A file holding a NUL byte is binary and only the
    suffix arm applies to it.
    """
    offenders = []
    visited = 0
    for p in _font_walk():
        visited += 1
        rel = p.relative_to(REPO).as_posix()
        data = p.read_bytes()
        if p.suffix.lower() in FONT_SUFFIXES:
            reason = _font_file_offender(rel, data)
            if reason:
                offenders.append((rel, reason))
            continue
        if b"\0" in data:
            continue
        offenders.extend(_font_text_offenders(rel, data.decode("utf-8", errors="replace")))
    return offenders, visited


def _face_blocks():
    text = (REPO / FONT_FACES_CSS).read_text(encoding="utf-8")
    return re.findall(re.escape(AT_FONT_FACE) + r"\s*\{(.*?)\}", text, re.DOTALL)


def test_the_app_ships_only_the_allowlisted_fonts():
    offenders, visited = _font_offenders()
    assert visited >= 100, f"font walk visited only {visited} files"
    walked = {p.relative_to(REPO).as_posix() for p in _font_walk()}
    for rel in ("frontend/index.html", "frontend/public/favicon.svg", "frontend/src/main.tsx"):
        assert rel in walked, f"{rel} is not in the font walk"
    for rel in list(FONT_ALLOW) + list(FONT_FACE_ALLOW):
        assert rel in walked, f"{rel} is not in the font walk"
    assert offenders == [], offenders


def test_the_bundled_fonts_equal_the_design_copies():
    for rel, pin in FONT_ALLOW.items():
        data = (REPO / rel).read_bytes()
        assert hashlib.sha256(data).hexdigest() == pin, rel
        assert data[:4] == WOFF2_MAGIC, rel
        family = "instrument-sans" if "instrument-sans" in rel else "jetbrains-mono"
        twin = REPO / "docs" / "design" / "fonts" / family / pathlib.Path(rel).name
        assert twin.read_bytes() == data, f"{rel} differs from {twin}"


def test_every_font_face_source_is_an_allowlisted_relative_woff2():
    blocks = _face_blocks()
    assert len(blocks) == FONT_FACE_ALLOW[FONT_FACES_CSS]
    allowed = {pathlib.PurePosixPath(r).name for r in FONT_ALLOW}
    used = set()
    for block in blocks:
        assert "local(" not in block.lower(), block
        src = re.search(r"src\s*:([^;]*);", block)
        assert src, block
        urls = re.findall(r"url\(\s*([^)]*?)\s*\)", src.group(1))
        assert len(urls) == 1, block
        target = urls[0].strip("\"'")
        assert target.startswith("../assets/fonts/"), target
        assert target.split("/")[-1] in allowed, target
        assert re.search(r'format\(\s*"woff2"\s*\)', src.group(1)), block
        used.add(target.split("/")[-1])
    assert used == allowed


def test_the_borrow_blocks_come_last_with_the_thirteen_code_points():
    blocks = _face_blocks()
    full, borrow = blocks[:4], blocks[4:]
    assert len(borrow) == 2
    for block in full:
        assert "unicode-range" not in block, block
    for block, weight in zip(borrow, ("400", "600")):
        assert 'font-family: "Instrument Sans"' in block, block
        assert f"font-weight: {weight}" in block, block
        assert f"jetbrains-mono-latin-{weight}.woff2" in block, block
        found = re.search(r"unicode-range\s*:([^;]*);", block)
        assert found, block
        assert sorted(x.strip() for x in found.group(1).split(",")) == sorted(BORROW_RANGE)


def test_the_ofl_licences_stay_in_the_design_folder():
    """D-725: licences live only in docs/design/fonts, one per family, none under frontend/."""
    for family in ("instrument-sans", "jetbrains-mono"):
        assert (REPO / "docs" / "design" / "fonts" / family / "OFL.txt").is_file(), family
    assert not [p for p in _font_walk() if p.name.upper().startswith("OFL")]


def test_an_unlisted_font_file_is_reported():
    probe_dir = FRONTEND / "src" / "__font_probe__"
    font = probe_dir / "x.woff2"
    try:
        probe_dir.mkdir()
        font.write_bytes(WOFF2_MAGIC)
        offenders, _ = _font_offenders()
        assert (font.relative_to(REPO).as_posix(), "font file") in offenders
    finally:
        font.unlink(missing_ok=True)
        if probe_dir.exists():
            probe_dir.rmdir()
    assert not probe_dir.exists()


def test_an_allowlisted_font_with_changed_bytes_is_reported():
    rel = next(iter(FONT_ALLOW))
    data = (REPO / rel).read_bytes()
    assert _font_file_offender(rel, data) is None
    assert _font_file_offender(rel, data + b"\0") == "font bytes"
    assert _font_file_offender(rel, b"") == "font bytes"


def test_a_font_face_in_a_second_css_file_is_reported():
    probe = FRONTEND / "src" / "styles" / "__font_probe__.tmp.css"
    try:
        probe.write_text(AT_FONT_FACE + " {}\n", encoding="utf-8")
        offenders, _ = _font_offenders()
        assert (probe.relative_to(REPO).as_posix(), AT_FONT_FACE) in offenders
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists()


def test_an_extra_block_in_the_allowed_css_is_reported():
    text = (REPO / FONT_FACES_CSS).read_text(encoding="utf-8")
    assert _font_text_offenders(FONT_FACES_CSS, text) == []
    extra = text + "\n" + AT_FONT_FACE + " { font-family: X; }\n"
    assert (FONT_FACES_CSS, AT_FONT_FACE) in _font_text_offenders(FONT_FACES_CSS, extra)
    fewer = text.replace(AT_FONT_FACE, "x-removed", 1)
    assert (FONT_FACES_CSS, AT_FONT_FACE) in _font_text_offenders(FONT_FACES_CSS, fewer)


def test_a_font_outside_src_css_is_reported():
    """WR-05: @font-face and embedded fonts in public/, a root html file and a .tsx string."""
    probes = {
        FRONTEND / "public" / "__font_probe__.tmp.css": (
            "@font-face { font-family: X; src: url(x.woff2); }\n",
            AT_FONT_FACE,
        ),
        FRONTEND / "__font_probe__.tmp.html": (
            "<style>@FONT-FACE { font-family: X; }</style>\n",
            AT_FONT_FACE,
        ),
        FRONTEND / "src" / "__font_probe__.tmp.tsx": (
            'export const F = "url(data:font/woff2;base64,AAAA)";\n',
            "embedded font",
        ),
        FRONTEND / "public" / "__font_probe_mime__.tmp.css": (
            ".x { src: url(data:application/x-font-ttf;base64,AAAA); }\n",
            "embedded font",
        ),
    }
    try:
        for path, (text, _) in probes.items():
            path.write_text(text, encoding="utf-8")
        offenders, _ = _font_offenders()
        found = set(offenders)
        for path, (_, kind) in probes.items():
            assert (str(path.relative_to(REPO)), kind) in found, (path.name, offenders)
    finally:
        for path in probes:
            path.unlink(missing_ok=True)
    assert not any(p.exists() for p in probes)


# --- wordmark geometry (D-02) ---------------------------------------------------

PAIR = re.compile(r"\[\s*([\d.]+)\s*,\s*([\d.]+)\s*\]")
MASK_CIRCLE = re.compile(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="1\.7"')
D_ATTR = re.compile(r'\bd="([^"]*)"')


def _brand_pairs(svg):
    return MASK_CIRCLE.findall(svg)


def _wordmark_pairs(tsx):
    block = re.search(r"const FIXES[^=]*=\s*\[(.*?)\n\];", tsx, re.DOTALL).group(1)
    return PAIR.findall(block)


def _geometry_problems(tsx, svg):
    """Return a list of reasons the wordmark source differs from the brand file."""
    problems = []
    brand = _brand_pairs(svg)
    if len(brand) != 60:
        problems.append(f"brand file holds {len(brand)} mask circles, expected 60")
    if _wordmark_pairs(tsx) != brand:
        problems.append("FIXES differs from the brand mask circles")
    for d in D_ATTR.findall(svg):
        if f'"{d}"' not in tsx:
            problems.append(f"brand d string missing from Wordmark.tsx: {d[:30]}")
    for needle in ("4.2 3.0", "4.11", "1.46", "716.54 210"):
        if needle not in tsx:
            problems.append(f"missing literal {needle}")
    brand_elements = _brand_elements(svg)
    tsx_elements = _tsx_elements(tsx)
    if len(brand_elements) != len(tsx_elements):
        problems.append(
            f"brand file draws {len(brand_elements)} elements, Wordmark {len(tsx_elements)}"
        )
    for i, (b, t) in enumerate(zip(brand_elements, tsx_elements)):
        if b != t:
            problems.append(f"element {i} differs: brand {b} vs Wordmark {t}")
    return problems


# WR-04: every geometric or stroke attribute of every drawn element, in document order.
# Colour is out of scope here (D-03 reaches it by class and the census above checks the
# tokens), and ids, mask and clip-path references are rewritten by useId, so neither
# side's are compared. The root keeps only viewBox: the TSX sizes it through CSS.
GEOMETRY_TAGS = ("svg", "g", "mask", "rect", "circle", "path", "clipPath")
GEOMETRY_ATTRS = (
    "viewBox", "maskUnits", "x", "y", "width", "height", "cx", "cy", "r", "d", "fill",
    "stroke-width", "stroke-dasharray", "stroke-miterlimit", "stroke-linejoin",
    "stroke-linecap", "opacity",
)
JSX_ATTR_NAMES = {
    "strokeWidth": "stroke-width",
    "strokeDasharray": "stroke-dasharray",
    "strokeMiterlimit": "stroke-miterlimit",
    "strokeLinejoin": "stroke-linejoin",
    "strokeLinecap": "stroke-linecap",
}
BRAND_COLOURS = {"#0d0124", "#24cde0"}
_BRACED = r"\{(?:[^{}]|\{[^{}]*\})*\}"
JSX_ELEMENT = re.compile(
    rf"<({'|'.join(GEOMETRY_TAGS)})\b((?:[^>\"{{}}]|\"[^\"]*\"|{_BRACED})*)>"
)
JSX_ATTR = re.compile(rf"([\w-]+)=(?:\"([^\"]*)\"|({_BRACED}))")
JSX_CONST = re.compile(r'const (\w+)\s*=\s*"([^"]*)";')


def _geometry_tuple(tag, attrs):
    keep = ("viewBox",) if tag == "svg" else GEOMETRY_ATTRS
    items = []
    for name in keep:
        value = attrs.get(name)
        if value is None or (name == "fill" and value.lower() in BRAND_COLOURS):
            continue
        items.append((name, value))
    return (tag, tuple(items))


def _brand_elements(svg):
    out = []
    for el in ET.fromstring(svg).iter():
        tag = el.tag.split("}")[-1]
        if tag in GEOMETRY_TAGS:
            out.append(_geometry_tuple(tag, dict(el.attrib)))
    return out


def _tsx_elements(tsx):
    """The JSX return block as geometry tuples; the FIXES map expands to one circle per pair."""
    consts = dict(JSX_CONST.findall(tsx))
    body = tsx[tsx.index("return (") :]
    out = []
    for m in JSX_ELEMENT.finditer(body):
        tag = m.group(1)
        attrs = {}
        for name, literal, expr in JSX_ATTR.findall(m.group(2)):
            name = JSX_ATTR_NAMES.get(name, name)
            if literal or not expr:
                attrs[name] = literal
            else:
                inner = expr[1:-1].strip()
                attrs[name] = consts.get(inner, "{" + inner + "}")
        if attrs.get("cx") == "{cx}" and attrs.get("cy") == "{cy}":
            for cx, cy in _wordmark_pairs(tsx):
                out.append(_geometry_tuple(tag, {**attrs, "cx": cx, "cy": cy}))
        else:
            out.append(_geometry_tuple(tag, attrs))
    return out


def test_wordmark_geometry_is_the_brand_file():
    tsx = WORDMARK.read_text(encoding="utf-8")
    svg = BRAND_SVG.read_text(encoding="utf-8")
    assert len(D_ATTR.findall(svg)) >= 5
    assert _geometry_problems(tsx, svg) == []
    # Anti-vacuity for the WR-04 element comparison: both sides hold every drawn element
    # (root, 2 groups, mask + its rect + 60 dots, clipPath + its rect, 5 paths, 4 circles).
    elements = _brand_elements(svg)
    assert len(elements) == 76, len(elements)
    assert len(_tsx_elements(tsx)) == 76
    assert sum(len(attrs) for _, attrs in elements) >= 250


def test_geometry_check_sees_a_redraw():
    tsx = WORDMARK.read_text(encoding="utf-8")
    svg = BRAND_SVG.read_text(encoding="utf-8")
    changed = tsx.replace("[64.27, 50.5]", "[64.28, 50.5]", 1)
    assert changed != tsx
    assert _geometry_problems(changed, svg) != []
    shortened = tsx.replace('"M613.04 40 V149.5 H665.04"', '"M613.04 40 V149.5 H665"', 1)
    assert shortened != tsx
    assert _geometry_problems(shortened, svg) != []
    # WR-04: one control per non-path attribute the old check could not see.
    for old, new in (
        ('r="15"', 'r="16"'),
        ('strokeWidth="2.2"', 'strokeWidth="2.4"'),
        ('cx="106" cy="80.5" r="6"', 'cx="107" cy="80.5" r="6"'),
        ('cx="356.9" cy="100" r="49.5"', 'cx="356.9" cy="100" r="49"'),
        ('width="4000" height="120"', 'width="4000" height="121"'),
        ('strokeMiterlimit="12"', 'strokeMiterlimit="10"'),
        ('maskUnits="userSpaceOnUse" x="0" y="0" width="400"', 'maskUnits="userSpaceOnUse" x="0" y="0" width="300"'),
        ('r="1.7"', 'r="1.6"'),
        ('strokeLinecap="butt"', 'strokeLinecap="round"'),
        ('opacity=".5"', 'opacity=".6"'),
    ):
        redrawn = tsx.replace(old, new, 1)
        assert redrawn != tsx, old
        assert _geometry_problems(redrawn, svg) != [], f"{old} -> {new} was not seen"
    dropped = tsx.replace(' strokeMiterlimit="12"', "", 1)
    assert dropped != tsx
    assert _geometry_problems(dropped, svg) != [], "a dropped attribute was not seen"


def test_map_outlier_paint_is_neutral_and_tokenised():
    """D-646: the outlier connector is told from the track by width, dash and tone, never hue."""
    css = (REPO / "frontend/src/routes/RouteMap.css").read_text(encoding="utf-8")
    rule = re.search(r"\.map-outlier\s*\{[^}]*\}", css)
    assert rule, ".map-outlier rule is missing"
    body = rule.group(0)
    assert "var(--color-ink-muted)" in body
    assert "var(--map-outlier-w)" in body
    assert "var(--map-outlier-dash)" in body
    assert not FIX.search(body)
    assert not re.search(r"accent|success|warning|danger", body, re.IGNORECASE)
    tokens = (REPO / "frontend/src/styles/tokens.css").read_text(encoding="utf-8")
    for name in ("--map-outlier-w", "--map-outlier-dash"):
        decl = re.search(re.escape(name) + r"\s*:\s*([^;]*);", tokens)
        assert decl, name
        assert not FIX.search(decl.group(1))
        assert not re.search(r"accent|success|warning|danger", decl.group(1), re.IGNORECASE)
    assert re.search(r"--map-outlier-dash:\s*6px 4px;", tokens)
    assert re.search(r"--map-outlier-w:\s*2px;", tokens)
