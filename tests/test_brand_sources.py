"""Standing census: the brand SVGs in docs/brand/ are the source (D-11) and must not drift.

Why: the SVGs are copies of a design-system export whose generator script is lost, except the
P's geometry (trail fixes, track path, sighting, error ring, ghost point, favicon P), which since
quick 261012-0tv comes from scripts/build_brand_mark.py. Any edit, re-export or retype silently
changes the brand. This module pins their bytes,
proves they carry no egress (the SVG namespace is the only URL-like string), that the only
non-ASCII character is the single separator in each descriptor lockup, and that the
pre-push hook arms match nothing in them.

Scope: every ``docs/brand/*.svg`` plus ``docs/brand/SHA256SUMS``. Raw text throughout.
Each absence claim is proven by a planted positive control through the SAME helper.
"""

import hashlib
import importlib.util
import re

from conftest import REPO
from hookarms import scan_paths

BRAND = REPO / "docs" / "brand"
SVG_NS = "http://www.w3.org/2000/svg"
MIDDLE_DOT = chr(0xB7)
EM_DASH = chr(0x2014)
DESCRIPTORS = ("prowl-logo-descriptor.svg", "prowl-logo-descriptor-dark.svg")

BRAND_SHA256 = {
    "prowl-favicon-dark.svg": "10b2857a91bd81dd780bed78c47ad484b3914b82093c937e2022998818f97cb8",
    "prowl-favicon.svg": "dff12ab83cb4050f0b774fd5b32e958fb6773ddbed14a245db010efbb7724b50",
    "prowl-logo-dark.svg": "a6d6a6350d768b71411152d256abde69fe130df18f3ee6044b33f8c1abcd8b8c",
    "prowl-logo-descriptor-dark.svg": "964da06da1048f389fdd6ced8cad815e7def543d713b87d5aa5221b6a287a9e3",
    "prowl-logo-descriptor.svg": "768e1309a71d3b92d8aaa4dd08d6ce8e99abfc5a47783831b27cc9593b2ea699",
    "prowl-logo.svg": "b2919ac308e003bd503518c96ca53ef41815a185e65179bc8489512ee977806a",
    "prowl-mark-dark.svg": "13dc75c3cd81d8de3255fe78b5e27bd3318906265abcf623477c65571407c00c",
    "prowl-mark.svg": "a729da1f87907a0db83db22490e9ac5e7fd936fa53463819680c18d8bcff4a23",
}


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_sums(text):
    out = {}
    for line in text.splitlines():
        found = re.fullmatch(r"([0-9a-f]{64})  (\S+)", line.strip())
        if found:
            out[found.group(2)] = found.group(1)
    return out


def _egress_problems(text):
    problems = []
    if text.count(SVG_NS) != 1:
        problems.append(f"namespace occurs {text.count(SVG_NS)} times, expected 1")
    rest = text.replace(SVG_NS, "")
    for needle in ("http://", "https://", "@import"):
        if needle in rest:
            problems.append(f"contains {needle}")
    if re.search(r"url\((?!#)", rest):
        problems.append("non-fragment url(")
    if re.search(r"href\s*=", rest):
        problems.append("href attribute")
    return problems


def _svgs():
    return sorted(BRAND.glob("*.svg"))


def test_brand_files_match_their_pins():
    names = {p.name for p in _svgs()}
    assert names == set(BRAND_SHA256), f"brand SVG set drifted: {sorted(names ^ set(BRAND_SHA256))}"
    for path in _svgs():
        assert _sha(path) == BRAND_SHA256[path.name], f"{path.name} drifted from its pin"
    parsed = _parse_sums((BRAND / "SHA256SUMS").read_text())
    assert parsed == BRAND_SHA256, "docs/brand/SHA256SUMS and BRAND_SHA256 disagree"


def test_brand_svgs_carry_only_the_svg_namespace():
    for path in _svgs():
        problems = _egress_problems(path.read_text(encoding="utf-8"))
        assert not problems, f"{path.name}: {problems}"


def test_the_namespace_check_sees_a_planted_url():
    base = _svgs()[0].read_text(encoding="utf-8")
    planted = base + '<image href="https://example.invalid/x.png"/>'
    assert _egress_problems(planted), "a planted URL was not reported"
    assert _egress_problems(SVG_NS + SVG_NS), "a doubled namespace was not reported"
    assert not _egress_problems(base)


def test_only_the_descriptors_hold_a_non_ascii_byte():
    for path in _svgs():
        text = path.read_text(encoding="utf-8")
        non_ascii = {c for c in text if ord(c) > 127}
        if path.name in DESCRIPTORS:
            assert non_ascii == {MIDDLE_DOT, EM_DASH}, f"{path.name}: {sorted(map(ord, non_ascii))}"
            assert text.count(MIDDLE_DOT) == 1, f"{path.name}: separator count changed"
            assert text.count(EM_DASH) == 1, f"{path.name}: em dash count changed"
        else:
            assert not non_ascii, f"{path.name} holds non-ASCII text"


def _mac_shaped():
    """A MAC-shaped string built at runtime so this file holds no such literal."""
    octets = [format(0x02 + i * 0x11, "02x") for i in range(6)]
    return ":".join(octets)


def test_brand_files_are_clean_against_the_hook_arms(tmp_path):
    relative = [p.relative_to(REPO) for p in sorted(BRAND.iterdir())]
    assert len(relative) >= 9
    assert scan_paths(relative) == {}, "hook arms match a brand file"

    probe = tmp_path / "probe.svg"
    probe.write_text(f"<text>{_mac_shaped()}</text>\n")
    assert scan_paths([probe.name], root=tmp_path) == {probe.name: [1]}, (
        "the scan did not report a MAC-shaped control, so it would pass vacuously"
    )


def test_census_is_not_vacuous():
    total = sum(len(p.read_bytes()) for p in _svgs())
    assert total > 30000, f"only {total} bytes read across the brand SVGs"


def _load_generator():
    """`scripts/` is not a package: load the generator as a module by path."""
    spec = importlib.util.spec_from_file_location(
        "build_brand_mark", REPO / "scripts" / "build_brand_mark.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_brand_mark_matches_its_generator():
    gen = _load_generator()
    mark = gen.mark_geometry(gen.NEW)
    fav = gen.favicon_geometry(gen.NEW)
    trail = [
        "prowl-mark.svg",
        "prowl-mark-dark.svg",
        "prowl-logo.svg",
        "prowl-logo-dark.svg",
        "prowl-logo-descriptor.svg",
        "prowl-logo-descriptor-dark.svg",
    ]
    for name in trail:
        text = (BRAND / name).read_text(encoding="utf-8")
        for key, snippet in mark.items():
            assert text.count(snippet) == 1, f"{name}: {key} not exactly once"
    for name in ("prowl-favicon.svg", "prowl-favicon-dark.svg"):
        text = (BRAND / name).read_text(encoding="utf-8")
        for key, snippet in fav.items():
            assert text.count(snippet) == 1, f"{name}: favicon {key} not exactly once"
    clear = gen.clearances(gen.NEW)
    assert clear["ring_to_stroke"] >= 3.0
    assert clear["ghost_to_stroke"] >= 3.0
    assert clear["ghost_to_ring"] >= 3.0
    assert clear["favicon_dot_margin"] >= 1.0
    assert len(gen.fixes(gen.NEW)) == 60
    # Positive control: the Phase 15 mask run must be gone from every brand file.
    old_run = gen.mark_geometry(gen.OLD)["mask"]
    assert old_run != mark["mask"]
    for path in sorted(BRAND.glob("*.svg")):
        assert old_run not in path.read_text(encoding="utf-8"), path.name
