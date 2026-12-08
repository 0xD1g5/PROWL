"""Standing census: the token files carry both themes and the contract holds (UI-01, UI-02).

tokens.css holds the LIGHT values only, because the exported report's token parity
(tests/test_backend_report_export.py) folds that file into one dict and compares it to
EXPORT_TOKENS. The PROWL Ink dark values live in tokens-dark.css. Every check here is a
helper that takes CSS text, so each absence claim is paired with a planted control run
through the SAME helper on temp text, never on the real file.
"""

import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
STYLES = REPO / "frontend" / "src" / "styles"
TOKENS = STYLES / "tokens.css"

RADIUS_VALUE = "6px"
RADIUS_ROUNDED = ("--radius-xs", "--radius-sm", "--radius-md", "--radius-lg")
RADIUS_SQUARE = "--radius-bar"
TEXT_SIZES = {"11.52px", "13px", "14px", "20px", "28px"}
ACCENT_FAMILY = {"--color-accent", "--color-accent-hover", "--color-accent-tint"}


def _strip(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _decls(css):
    """(name, value) pairs of every custom property declaration, comments stripped."""
    return [
        (m.group(1), " ".join(m.group(2).split()))
        for m in re.finditer(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", _strip(css))
    ]


def _radius_problems(css):
    got = {}
    problems = []
    for name, value in _decls(css):
        if name.startswith("--radius-"):
            got[name] = value
    for name in RADIUS_ROUNDED:
        if got.get(name) != RADIUS_VALUE:
            problems.append(f"{name} is {got.get(name)!r}, expected {RADIUS_VALUE}")
    if got.get(RADIUS_SQUARE) != "0":
        problems.append(f"{RADIUS_SQUARE} is {got.get(RADIUS_SQUARE)!r}, expected 0")
    extra = set(got) - set(RADIUS_ROUNDED) - {RADIUS_SQUARE}
    if extra:
        problems.append(f"unexpected radius tokens {sorted(extra)}")
    return problems


def _type_size_problems(css):
    sizes = {v for n, v in _decls(css) if re.fullmatch(r"--text-[a-z]+", n)}
    return [] if sizes == TEXT_SIZES else [f"--text-* sizes are {sorted(sizes)}"]


FONT_SIZE_OK = re.compile(r"var\(--text-[a-z]+\)|inherit")


def _font_size_problems(css):
    problems = []
    for m in re.finditer(r"font-size\s*:\s*([^;}]+)", _strip(css)):
        value = m.group(1).strip()
        if FONT_SIZE_OK.fullmatch(value) or value in TEXT_SIZES:
            continue
        problems.append(value)
    return problems


def _accent_name_problems(css):
    names = {n for n, _ in _decls(css) if n.startswith("--color-accent")}
    return [] if names == ACCENT_FAMILY else [f"accent-family tokens are {sorted(names)}"]


def _frontend_css():
    return sorted((REPO / "frontend" / "src").rglob("*.css"))


# --- light side -------------------------------------------------------------------------


def test_radius_tokens_are_one_six_px_radius_and_a_square_bar():
    assert _radius_problems(TOKENS.read_text(encoding="utf-8")) == []


def test_radius_check_reports_a_planted_drift():
    real = TOKENS.read_text(encoding="utf-8")
    assert _radius_problems(real.replace("--radius-sm: 6px;", "--radius-sm: 4px;")) != []
    assert _radius_problems(real + ":root { --radius-full: 9999px; }") != []
    assert _radius_problems(real.replace("--radius-bar: 0;", "--radius-bar: 2px;")) != []


def test_type_scale_is_exactly_five_sizes():
    assert _type_size_problems(TOKENS.read_text(encoding="utf-8")) == []


def test_every_font_size_is_a_token_or_inherit():
    files = _frontend_css()
    assert len(files) > 20
    bad = {}
    for p in files:
        found = _font_size_problems(p.read_text(encoding="utf-8"))
        if found:
            bad[str(p.relative_to(REPO))] = found
    # The three shipped 13px literals equal --text-label and are a pre-existing pattern.
    assert all(set(v) <= {"13px"} for v in bad.values()), bad


def test_type_checks_report_a_planted_drift():
    real = TOKENS.read_text(encoding="utf-8")
    assert _type_size_problems(real.replace("--text-eyebrow: 11.52px;", "--text-eyebrow: 12px;")) != []
    assert _type_size_problems(real + ":root { --text-tiny: 9px; }") != []
    assert _font_size_problems(".a { font-size: 15px; }") == ["15px"]
    assert _font_size_problems(".a { font-size: var(--text-body); }") == []
    assert _font_size_problems(".a { font-size: 11.52px; }") == []


def test_accent_family_holds_exactly_three_names():
    assert _accent_name_problems(TOKENS.read_text(encoding="utf-8")) == []


def test_accent_name_check_reports_a_planted_name():
    real = TOKENS.read_text(encoding="utf-8")
    assert _accent_name_problems(real + ":root { --color-accent-text: #2F5FCC; }") != []
    assert _accent_name_problems(real.replace("--color-accent-hover:", "--color-x-hover:")) != []


def test_light_values_follow_the_foundations_decisions():
    got = dict(_decls(TOKENS.read_text(encoding="utf-8")))
    want = {
        "--color-bg": "#f4f5f9",
        "--color-border": "#dcdae6",
        "--color-ink": "#111827",
        "--color-ink-muted": "#4a4565",
        "--color-ink-subtle": "#6a6585",
        "--color-accent": "#3b6fe0",
        "--color-accent-hover": "#2f5fcc",
        "--color-text-accent": "#2f5fcc",
        "--color-on-accent": "#ffffff",
        "--color-legend-plate": "#fafaf8",
        "--color-data-blue": "#1e40af",
        "--color-data-blue-strong": "#1e3a8a",
    }
    for name, value in want.items():
        assert got[name].lower() == value, name


# --- dark side (mechanism B: light-dark() in tokens-dark.css, measured in plan 29-01) ---------

DARK = STYLES / "tokens-dark.css"
LIGHT_IN_BOTH = (
    {f"--color-cat-{i}" for i in range(1, 9)}
    | {f"--color-signal-{i}" for i in range(1, 6)}
    | {"--color-data-blue", "--color-legend-plate"}
)
LIGHT_DARK = re.compile(r"light-dark\(\s*([^,()]+?)\s*,\s*([^,()]+?)\s*\)")


def _dark_values(css):
    """name -> (light, dark) for every light-dark() declaration; plain values give None."""
    out = {}
    for name, value in _decls(css):
        m = LIGHT_DARK.fullmatch(value)
        out[name] = (m.group(1), m.group(2)) if m else None
    return out


def _dark_parity_problems(dark_css, light_css):
    light = {n: v.lower() for n, v in _decls(light_css)}
    problems = []
    for name, pair in _dark_values(dark_css).items():
        if pair is None:
            continue
        if name not in light:
            problems.append(f"{name} is not declared in tokens.css")
        elif pair[0].lower() != light[name]:
            problems.append(f"{name}: first argument {pair[0]} != tokens.css {light[name]}")
    return problems


def _dark_coverage_problems(dark_css, light_css):
    have = {n for n, p in _dark_values(dark_css).items() if p is not None}
    need = {
        n for n, _ in _decls(light_css) if n.startswith("--color-") or n == "--brand-ink"
    } - LIGHT_IN_BOTH
    return [f"{n} has no dark value" for n in sorted(need - have)] + [
        f"{n} is light-in-both but has a dark value" for n in sorted(have & LIGHT_IN_BOTH)
    ]


def _light():
    return TOKENS.read_text(encoding="utf-8")


def _dark():
    return DARK.read_text(encoding="utf-8")


def test_dark_first_arguments_equal_the_light_values():
    assert len(_dark_values(_dark())) >= 20
    assert _dark_parity_problems(_dark(), _light()) == []


def test_dark_parity_reports_a_planted_drift():
    drifted = _dark().replace("light-dark(#111827,", "light-dark(#111828,")
    assert _dark_parity_problems(drifted, _light()) != []
    unknown = _dark() + ":root { --color-nope: light-dark(#000000, #ffffff); }"
    assert _dark_parity_problems(unknown, _light()) != []


def test_every_colour_token_has_a_dark_value_unless_light_in_both():
    assert _dark_coverage_problems(_dark(), _light()) == []


def test_dark_coverage_reports_a_planted_gap():
    gap = re.sub(r"\n\s*--color-warning: light-dark\([^)]*\);", "", _dark())
    assert _dark_coverage_problems(gap, _light()) == ["--color-warning has no dark value"]
    leak = _dark() + ":root { --color-data-blue: light-dark(#1e40af, #ffffff); }"
    assert _dark_coverage_problems(leak, _light()) != []


def test_dark_file_never_names_the_fix_token_and_selects_both_pins():
    text = _dark()
    assert "brand-fix" not in text.lower()
    assert "24cde0" not in text.lower()
    assert re.search(r"color-scheme:\s*light dark;", text)
    assert re.search(r':root\[data-theme="light"\]\s*\{\s*color-scheme:\s*light;', text)
    assert re.search(r':root\[data-theme="dark"\]\s*\{\s*color-scheme:\s*dark;', text)


def test_ink_ground_appears_only_as_a_dark_value():
    for name, pair in _dark_values(_dark()).items():
        if pair is None:
            continue
        assert pair[0].lower() != "#0d0124" or name == "--brand-ink", name


def test_dark_light_values_are_never_plain_declarations():
    plain = [n for n, p in _dark_values(_dark()).items() if p is None]
    assert plain == []


# --- map-pane light scope (D-678, D-728; mechanism B: color-scheme: light in RouteMap.css) ---

ROUTE_MAP_CSS = REPO / "frontend" / "src" / "routes" / "RouteMap.css"
MAP_PANE_LIGHT_SELECTORS = {
    ".route-map__canvas .leaflet-overlay-pane",
    ".route-map__canvas .leaflet-shadow-pane",
    ".route-map__canvas .leaflet-marker-pane",
    ".route-map__canvas .leaflet-compare-status-pane",
    ".route-map__canvas.leaflet-container::before",  # the no-tiles ground
}
# What map paints read: each must resolve to its tokens.css value inside the light scope.
MAP_PAINT_TOKENS = (
    "--color-ink",
    "--color-ink-muted",
    "--color-ink-subtle",
    "--color-neutral",
    "--color-surface",
    "--color-surface-sunken",
)
MAP_PAINT_LIGHT = {
    "--color-ink": "#111827",
    "--color-ink-muted": "#4a4565",
    "--color-ink-subtle": "#6a6585",
    "--color-neutral": "#4b5563",
    "--color-surface": "#ffffff",
    "--color-surface-sunken": "#f3f4f6",
}


def _color_scheme_scopes(css):
    """{selector: value} for every selector in a rule body that declares color-scheme."""
    out = {}
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", _strip(css)):
        cs = re.search(r"color-scheme\s*:\s*([^;]+);", m.group(2))
        if not cs:
            continue
        for sel in m.group(1).split(","):
            out[" ".join(sel.split())] = cs.group(1).strip()
    return out


def _map_pane_problems(route_css, dark_css, light_css):
    problems = []
    scopes = _color_scheme_scopes(route_css)
    lit = {s for s, v in scopes.items() if v == "light"}
    if lit != MAP_PANE_LIGHT_SELECTORS:
        problems.append(f"light scopes are {sorted(lit)}, expected {sorted(MAP_PANE_LIGHT_SELECTORS)}")
    other = {s: v for s, v in scopes.items() if v != "light"}
    if other:
        problems.append(f"RouteMap.css sets a non-light color-scheme: {other}")
    light = {n: v.lower() for n, v in _decls(light_css)}
    pairs = _dark_values(dark_css)
    for name, want in MAP_PAINT_LIGHT.items():
        if light.get(name, "").lower() != want:
            problems.append(f"tokens.css {name} is {light.get(name)!r}, expected {want}")
        pair = pairs.get(name)
        if pair is None or pair[0].lower() != want:
            problems.append(f"{name} first light-dark() argument is not {want}")
    ground = re.search(
        r"\.route-map__canvas\.leaflet-container::before\s*\{([^}]*)\}", _strip(route_css)
    )
    if not ground or "background: var(--color-surface-sunken)" not in ground.group(1):
        problems.append("the no-tiles ground does not read --color-surface-sunken")
    return problems


def _route_css():
    return ROUTE_MAP_CSS.read_text(encoding="utf-8")


def test_map_panes_take_the_light_scope_and_nothing_else_does():
    assert _map_pane_problems(_route_css(), _dark(), _light()) == []


def test_map_pane_values_equal_tokens_css():
    got = dict(_decls(_light()))
    assert {n: got[n].lower() for n in MAP_PAINT_TOKENS} == MAP_PAINT_LIGHT


def test_map_pane_check_reports_planted_scope_and_value_drift():
    route = _route_css()
    popup = route + "\n.route-map__canvas .leaflet-popup-pane { color-scheme: light; }\n"
    assert _map_pane_problems(popup, _dark(), _light()) != []
    controls = route + "\n.route-map__canvas .leaflet-control-container { color-scheme: light; }\n"
    assert _map_pane_problems(controls, _dark(), _light()) != []
    dark_pane = route.replace(
        ".route-map__canvas .leaflet-marker-pane,", ".route-map__canvas .leaflet-marker-pane-x,"
    )
    assert _map_pane_problems(dark_pane, _dark(), _light()) != []
    drifted = _dark().replace("light-dark(#111827,", "light-dark(#111828,")
    assert _map_pane_problems(route, drifted, _light()) != []
    no_ground = route.replace("background: var(--color-surface-sunken);\n}\n\n.route-map__canvas .leaflet-overlay-pane", "}\n\n.route-map__canvas .leaflet-overlay-pane")
    assert _map_pane_problems(no_ground, _dark(), _light()) != []


def test_map_pane_scope_has_no_tile_filter_and_no_hex():
    route = _strip(_route_css())
    assert not re.search(r"\bfilter\s*:", route)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", route)


# --- D-751: the production CSS keeps native light-dark() ------------------------------------
# Vite 8 minifies CSS with lightningcss; with no CSS target it rewrites light-dark() to
# --lightningcss-light / --lightningcss-dark var() fallbacks, which resolve each token once on
# :root and defeat the map panes' color-scheme: light. Two arms: the config pins a target whose
# floors all support light-dark() natively (always runs), and any built dist CSS is scanned for
# the rewrite. The dist is gitignored and no test builds it, so with no built CSS the dist arm
# skips with a reason naming `npm run build` rather than passing having checked nothing (D-752).
# The config arm is the one that always bites.

VITE_CONFIG = REPO / "frontend" / "vite.config.ts"
DIST_ASSETS = REPO / "frontend" / "dist" / "assets"
LIGHT_DARK_FLOORS = {"chrome": 123, "edge": 123, "firefox": 120, "safari": 17.5}


def _lightningcss_rewrites(css):
    return re.findall(r"--lightningcss-(?:light|dark)", css)


def _css_target_problems(config_text):
    text = re.sub(r"//[^\n]*", "", config_text)
    m = re.search(r"cssTarget\s*:\s*\[([^\]]*)\]", text)
    if not m:
        return ["build.cssTarget is not set"]
    got = {}
    for item in re.findall(r"[\"']([a-z]+)([0-9.]+)[\"']", m.group(1)):
        got[item[0]] = float(item[1])
    problems = []
    for browser, floor in LIGHT_DARK_FLOORS.items():
        if browser not in got:
            problems.append(f"cssTarget names no {browser}")
        elif got[browser] < floor:
            problems.append(f"cssTarget {browser}{got[browser]:g} is below {floor:g}")
    extra = set(got) - set(LIGHT_DARK_FLOORS)
    if extra:
        problems.append(f"cssTarget names a browser with no light-dark() floor: {sorted(extra)}")
    return problems


def test_vite_config_targets_native_light_dark_browsers():
    assert _css_target_problems(VITE_CONFIG.read_text(encoding="utf-8")) == []


def test_css_target_check_reports_a_planted_drift():
    real = VITE_CONFIG.read_text(encoding="utf-8")
    assert _css_target_problems(real.replace('"chrome123"', '"chrome110"')) != []
    assert _css_target_problems(real.replace('"safari17.5", ', "").replace(', "safari17.5"', "")) != []
    assert _css_target_problems(re.sub(r"cssTarget\s*:\s*\[[^\]]*\],?", "", real)) != []
    assert _css_target_problems(real.replace('"firefox120"', '"firefox120", "ie11"')) != []


def test_built_css_holds_no_lightningcss_rewrite():
    built = sorted(DIST_ASSETS.glob("*.css")) if DIST_ASSETS.is_dir() else []
    if not built:
        pytest.skip("no built CSS in frontend/dist/assets; run `npm run build` to check the dist (D-752)")
    for path in built:
        assert _lightningcss_rewrites(path.read_text(encoding="utf-8")) == [], path.name


def test_lightningcss_scan_reports_a_planted_rewrite():
    planted = ":root{--c:var(--lightningcss-light,#fff) var(--lightningcss-dark,#000)}"
    assert _lightningcss_rewrites(planted) == ["--lightningcss-light", "--lightningcss-dark"]
    assert _lightningcss_rewrites(":root{--c:light-dark(#fff,#000)}") == []
