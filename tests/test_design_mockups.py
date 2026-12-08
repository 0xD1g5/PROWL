"""Mockup export guard rails: PNG metadata strip and the mockup census helpers.

Why: the design mockups are committed as PNGs (D-685) and published later (PUB-03 scans image
metadata). The pre-push guard cannot read PNG bytes, so these tests are the only machine check
that exported images carry no metadata chunks, are at 2x, and that the MANIFEST proves
both-theme, phone and DES-02 state coverage.

Scope: docs/design/mockups and, for the chunk rule, docs/screenshots.

Each absence claim is proven by a planted positive control through the SAME helper.
This module never reads the planning tree.
"""

from __future__ import annotations

import copy
import datetime
import importlib.util
import re
import struct
import zlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _load_stripper():
    """`scripts/` is not a package: load the stripper as a module by path."""
    spec = importlib.util.spec_from_file_location(
        "strip_png_metadata", REPO / "scripts" / "strip_png_metadata.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sig() -> bytes:
    return bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])


def _chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


def _ihdr(width: int = 1, height: int = 1) -> bytes:
    return struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)


def _png(chunks=None, width: int = 1, height: int = 1) -> bytes:
    """A minimal valid PNG from (type, data) pairs; default is IHDR, IDAT, IEND."""
    if chunks is None:
        row = zlib.compress(b"\x00" + b"\x7f" * width)
        chunks = [(b"IHDR", _ihdr(width, height)), (b"IDAT", row), (b"IEND", b"")]
    return _sig() + b"".join(_chunk(t, d) for t, d in chunks)


def _dirty_png() -> bytes:
    row = zlib.compress(b"\x00\x7f")
    return _png(
        [
            (b"IHDR", _ihdr()),
            (b"tEXt", b"Software\x00somewhere"),
            (b"tIME", bytes(7)),
            (b"IDAT", row),
            (b"IEND", b""),
        ]
    )


def _types(data: bytes) -> list[bytes]:
    return [t for t, _ in _load_stripper().chunks(data)]


def test_strip_drops_text_and_time_chunks():
    mod = _load_stripper()
    src = _dirty_png()
    out = mod.strip(src)
    assert _types(out) == [b"IHDR", b"IDAT", b"IEND"]
    before = dict(mod.chunks(src))
    after = dict(mod.chunks(out))
    assert after[b"IHDR"] == before[b"IHDR"]
    assert after[b"IDAT"] == before[b"IDAT"]


def test_strip_leaves_a_clean_png_identical():
    mod = _load_stripper()
    src = _png()
    assert mod.strip(src) == src


def test_chunks_refuses_a_bad_signature():
    mod = _load_stripper()
    with pytest.raises(ValueError):
        list(mod.chunks(b"GIF89a" + bytes(40)))


def test_chunks_refuses_a_truncated_chunk():
    mod = _load_stripper()
    src = _png()
    with pytest.raises(ValueError):
        list(mod.chunks(src[:-9]))


def test_chunks_refuses_a_bad_crc():
    mod = _load_stripper()
    src = bytearray(_png())
    src[-1] ^= 0xFF
    with pytest.raises(ValueError):
        list(mod.chunks(bytes(src)))


def test_size_reads_ihdr():
    mod = _load_stripper()
    assert mod.size(_png(width=7, height=3)) == (7, 3)


def test_main_rewrites_reports_and_refuses(tmp_path, capsys):
    mod = _load_stripper()
    dirty = tmp_path / "dirty.png"
    dirty.write_bytes(_dirty_png())
    assert mod.main([str(dirty)]) == 0
    out = capsys.readouterr().out
    assert "stripped: dirty.png" in out
    assert "tEXt" in out and "tIME" in out
    assert _types(dirty.read_bytes()) == [b"IHDR", b"IDAT", b"IEND"]

    before = dirty.read_bytes()
    assert mod.main([str(dirty)]) == 0
    assert "already clean: dirty.png" in capsys.readouterr().out
    assert dirty.read_bytes() == before

    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png at all")
    assert mod.main([str(bad)]) == 2
    assert "REFUSING" in capsys.readouterr().err
    assert bad.read_bytes() == b"not a png at all"


# --- colour chunks (WR-02, 28-REVIEW): kept, and a non-sRGB ICC profile is refused ----------

# sRGB's colorants (D50-adapted, as an ICC profile stores them) and Adobe RGB (1998)'s.
_SRGB_XYZ = ((0.4361, 0.2225, 0.0139), (0.3851, 0.7169, 0.0971), (0.1431, 0.0606, 0.7141))
_ADOBE_RGB_XYZ = ((0.6097, 0.3111, 0.0195), (0.2053, 0.6257, 0.0609), (0.1492, 0.0632, 0.7446))
# The sRGB tone curve as ICC parametric function type 3: g, a, b, c, d.
_SRGB_PARA = (3, (2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045))
_GAMMA_18_PARA = (0, (1.8,))


def _s15(v: float) -> bytes:
    return struct.pack(">i", round(v * 65536))


def _icc_profile(colorants, para) -> bytes:
    """A minimal RGB ICC profile: three XYZ colorant tags and three parametric tone curves."""
    ftype, params = para
    curve = b"para" + bytes(4) + struct.pack(">H", ftype) + bytes(2)
    curve += b"".join(_s15(p) for p in params)
    curve += bytes(-len(curve) % 4)
    tags = [
        (sig, b"XYZ " + bytes(4) + b"".join(_s15(v) for v in xyz))
        for sig, xyz in zip((b"rXYZ", b"gXYZ", b"bXYZ"), colorants)
    ]
    tags += [(sig, curve) for sig in (b"rTRC", b"gTRC", b"bTRC")]
    offset = 128 + 4 + 12 * len(tags)
    table, body = b"", b""
    for sig, data in tags:
        table += sig + struct.pack(">II", offset + len(body), len(data))
        body += data
    header = bytearray(128)
    header[16:20] = b"RGB "
    header[20:24] = b"XYZ "
    header[36:40] = b"acsp"
    profile = bytes(header) + struct.pack(">I", len(tags)) + table + body
    return struct.pack(">I", len(profile)) + profile[4:]


def _iccp(colorants, para=_SRGB_PARA) -> bytes:
    return b"ICC Profile\x00\x00" + zlib.compress(_icc_profile(colorants, para))


def _png_with(*extra) -> bytes:
    """IHDR, then the extra (type, data) chunks, then IDAT and IEND."""
    row = zlib.compress(b"\x00\x7f")
    return _png([(b"IHDR", _ihdr()), *extra, (b"IDAT", row), (b"IEND", b"")])


_COLOUR_CHUNKS = (
    (b"sRGB", b"\x00"),
    (b"gAMA", struct.pack(">I", 45455)),
    (b"cHRM", struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)),
)


def test_strip_keeps_the_colour_chunks():
    mod = _load_stripper()
    out = mod.strip(_png_with(*_COLOUR_CHUNKS, (b"tEXt", b"Software\x00somewhere")))
    assert _types(out) == [b"IHDR", b"sRGB", b"gAMA", b"cHRM", b"IDAT", b"IEND"]


# R-28-01: a colour chunk has a fixed size, so a longer payload is a hiding place for a path.
_PATH_26 = b"/home/demo/route-0001.pcap"
assert len(_PATH_26) == 26
_BAD_COLOUR_CHUNKS = (
    pytest.param(b"sRGB", _PATH_26, 1, id="sRGB-26"),
    pytest.param(b"sRGB", b"", 1, id="sRGB-0"),
    pytest.param(b"gAMA", b"\x00" * 5, 4, id="gAMA-5"),
    pytest.param(b"gAMA", b"\x00" * 3, 4, id="gAMA-3"),
    pytest.param(b"cHRM", b"\x00" * 33, 32, id="cHRM-33"),
    pytest.param(b"cHRM", b"\x00" * 31, 32, id="cHRM-31"),
)


@pytest.mark.parametrize(("ctype", "payload", "expected"), _BAD_COLOUR_CHUNKS)
def test_strip_refuses_a_colour_chunk_of_the_wrong_length(ctype, payload, expected):
    mod = _load_stripper()
    with pytest.raises(ValueError) as caught:
        mod.strip(_png_with((ctype, payload)))
    message = str(caught.value)
    assert ctype.decode() in message
    assert f"{len(payload)} bytes" in message
    assert f"not {expected}" in message


def test_main_refuses_a_wrong_length_colour_chunk_and_carries_on(tmp_path, capsys):
    mod = _load_stripper()
    bad, dirty = tmp_path / "bad.png", tmp_path / "dirty.png"
    src = _png_with((b"sRGB", _PATH_26))
    bad.write_bytes(src)
    dirty.write_bytes(_dirty_png())
    assert mod.main([str(bad), str(dirty)]) == 2
    captured = capsys.readouterr()
    assert "REFUSING" in captured.err and "bad.png" in captured.err
    assert bad.read_bytes() == src
    assert not list(tmp_path.glob("*.tmp"))
    assert b"tEXt" not in _types(dirty.read_bytes())


def test_the_icc_helper_accepts_srgb_and_refuses_other_profiles():
    mod = _load_stripper()
    assert mod.icc_problem(_iccp(_SRGB_XYZ)) is None
    assert "rXYZ colorant" in mod.icc_problem(_iccp(_ADOBE_RGB_XYZ))
    # sRGB's colorants on a 1.8 gamma curve still draw differently, so they are refused too.
    assert "tone curve" in mod.icc_problem(_iccp(_SRGB_XYZ, _GAMMA_18_PARA))
    assert mod.icc_problem(b"ICC Profile\x00\x00not zlib") is not None
    assert mod.icc_problem(b"no separator") is not None


def test_strip_drops_an_srgb_icc_profile():
    mod = _load_stripper()
    out = mod.strip(_png_with((b"iCCP", _iccp(_SRGB_XYZ))))
    assert _types(out) == [b"IHDR", b"IDAT", b"IEND"]


def test_strip_refuses_a_display_p3_icc_profile():
    mod = _load_stripper()
    with pytest.raises(ValueError, match="non-sRGB ICC profile"):
        mod.strip(_png_with((b"iCCP", _iccp(_ADOBE_RGB_XYZ))))


def test_main_refuses_a_display_p3_png_and_leaves_it_untouched(tmp_path, capsys):
    mod = _load_stripper()
    wide = tmp_path / "wide.png"
    src = _png_with((b"iCCP", _iccp(_ADOBE_RGB_XYZ)), (b"tEXt", b"Software\x00somewhere"))
    wide.write_bytes(src)
    assert mod.main([str(wide)]) == 2
    assert "non-sRGB ICC profile" in capsys.readouterr().err
    assert wide.read_bytes() == src


# --- write failures (WR-04, 28-REVIEW): refused, no .tmp left, the batch carries on ----------


def test_a_failed_replace_is_refused_leaves_no_tmp_and_the_batch_continues(
    tmp_path, capsys, monkeypatch
):
    mod = _load_stripper()
    first, second = tmp_path / "first.png", tmp_path / "second.png"
    first.write_bytes(_dirty_png())
    second.write_bytes(_dirty_png())
    real_replace = mod.os.replace

    def failing_replace(src, dst):
        if Path(dst).name == "first.png":
            raise OSError(30, "Read-only file system")
        return real_replace(src, dst)

    monkeypatch.setattr(mod.os, "replace", failing_replace)
    assert mod.main([str(first), str(second)]) == 2
    captured = capsys.readouterr()
    assert "REFUSING" in captured.err and "first.png" in captured.err
    assert first.read_bytes() == _dirty_png()
    assert not (tmp_path / "first.png.tmp").exists()
    assert "stripped: second.png" in captured.out
    assert _types(second.read_bytes()) == [b"IHDR", b"IDAT", b"IEND"]


def test_a_partial_write_is_refused_and_leaves_no_tmp(tmp_path, capsys, monkeypatch):
    mod = _load_stripper()
    target = tmp_path / "full.png"
    target.write_bytes(_dirty_png())
    real_write = Path.write_bytes

    def half_then_fail(self, data):
        if self.name.endswith(".tmp"):
            real_write(self, data[: len(data) // 2])
            raise OSError(28, "No space left on device")
        return real_write(self, data)

    monkeypatch.setattr(Path, "write_bytes", half_then_fail)
    assert mod.main([str(target)]) == 2
    assert "No space left on device" in capsys.readouterr().err
    monkeypatch.undo()
    assert target.read_bytes() == _dirty_png()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["full.png"]


def test_the_census_allows_colour_chunks_and_reports_an_icc_profile():
    assert _chunk_problems("colour.png", _png_with(*_COLOUR_CHUNKS)) == []
    problems = _chunk_problems("icc.png", _png_with((b"iCCP", _iccp(_SRGB_XYZ))))
    assert problems == ["icc.png: chunk iCCP is outside the allowlist"]


# The census keeps its own length table, so a change to the stripper's table cannot blind it.
_COLOUR_LENGTHS = {b"sRGB": 1, b"gAMA": 4, b"cHRM": 32}


def test_the_census_length_table_matches_the_stripper():
    mod = _load_stripper()
    assert _COLOUR_LENGTHS == mod.COLOUR_LENGTHS
    assert set(_COLOUR_LENGTHS) <= mod.KEEP
    assert set(mod.COLOUR_LENGTHS) <= mod.KEEP


@pytest.mark.parametrize(("ctype", "payload", "expected"), _BAD_COLOUR_CHUNKS)
def test_the_census_reports_a_colour_chunk_of_the_wrong_length(ctype, payload, expected):
    problems = _chunk_problems("bad.png", _png_with((ctype, payload)))
    name = ctype.decode()
    assert problems == [f"bad.png: chunk {name} is {len(payload)} bytes, expected {expected}"]


# ---------------------------------------------------------------------------
# Mockup census: vocabularies and pure helpers. Plan 28-07 points these at the
# real MANIFEST and PNGs; nothing here requires either to exist.
# ---------------------------------------------------------------------------

MOCKUPS = REPO / "docs" / "design" / "mockups"
MANIFEST = MOCKUPS / "MANIFEST.md"
COLUMNS = ("File", "Screen", "Theme", "Artboard", "DES-02 states", "Approved")
SCREENS = {
    "foundations": "foundations",
    "session list": "session-list",
    "network table": "network-table",
    "route map": "route-map",
    "posture": "posture",
    "query builder": "query-builder",
    "reports": "reports",
    "comparison table": "comparison-table",
    "comparison map": "comparison-map",
    "security changes": "security-changes",
}
THEMES = {"light", "dark", "both"}
DES02_STATES = (
    "collector badge",
    "native tier",
    "cross-check readout",
    "remainder counts",
    "n/a field states",
    "mobile flag",
    "PMF",
    "alerts",
)
# The full inventory: nine foundations artboards, nine screens in two themes at 1440, and nine
# light phone artboards. A floor, never an equality.
MIN_MOCKUPS = 36
FOUNDATIONS_REQUIRED = (
    "foundations-grounds-both.png",
    "foundations-accent-type-light.png",
    "foundations-accent-type-dark.png",
    "foundations-chips-markers-light.png",
    "foundations-chips-markers-dark.png",
    "foundations-header-light.png",
    "foundations-header-dark.png",
    "foundations-header-light-phone.png",
    "foundations-header-dark-phone.png",
)
# Every screen the app already makes responsive.
RESPONSIVE_SLUGS = (
    "session-list",
    "network-table",
    "route-map",
    "posture",
    "query-builder",
    "reports",
    "comparison-table",
    "comparison-map",
    "security-changes",
    "foundations-header",
)
PHONE_WIDTH = 390
DESKTOP_WIDTH = 1440
ARTIFACT_ID = re.compile(r"artifact, id [A-Za-z0-9]{20,}")
FILE_NAME = re.compile(
    r"(foundations-(grounds|accent-type|chips-markers|header)|session-list|network-table"
    r"|route-map|posture|query-builder|reports|comparison-table|comparison-map"
    r"|security-changes)-(light|dark|both)(-phone)?\.png"
)
MALFORMED = "<malformed>"
# Where a second row for a file name already seen lands (WR-03, 28-REVIEW): never merged.
DUPLICATE = "<duplicate>"
CELL_MARKERS = ("](", "<img", "http")
PREFIXES = ("screen:", "phone:", "foundations:", "count:", "state:")


def _parse_manifest(text: str) -> dict[str, list[str]]:
    """File name to its six cells.

    A row with any other cell count lands under MALFORMED. A second six-cell row for a file name
    already seen lands under DUPLICATE and the first row is kept, so two conflicting rows are
    reported rather than silently merged.
    """
    rows: dict[str, list[str]] = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or not cells[0].endswith(".png"):
            continue
        if len(cells) == len(COLUMNS):
            if cells[0] in rows:
                rows.setdefault(DUPLICATE, []).append(cells[0])
            else:
                rows[cells[0]] = cells
        else:
            rows.setdefault(MALFORMED, []).append(cells[0])
    return rows


def _split_name(name: str) -> tuple[str, str, bool]:
    """(slug, theme, is_phone) from a file name already matched by FILE_NAME."""
    stem = name[: -len(".png")]
    phone = stem.endswith("-phone")
    if phone:
        stem = stem[: -len("-phone")]
    slug, _, theme = stem.rpartition("-")
    return slug, theme, phone


def _artboard(cell: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d+)x(\d+)", cell)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _valid_rows(rows: dict[str, list[str]]) -> dict[str, list[str]]:
    return {k: v for k, v in rows.items() if k not in (MALFORMED, DUPLICATE)}


def _row_problems(rows: dict[str, list[str]]) -> list[str]:
    problems = [f"{n}: malformed row (not six cells)" for n in rows.get(MALFORMED, [])]
    problems += [f"{n}: duplicate row (the file has more than one row)" for n in rows.get(DUPLICATE, [])]
    for name, cells in _valid_rows(rows).items():
        _, screen, theme, board, states, approved = cells
        for cell in cells:
            for marker in CELL_MARKERS:
                if marker in cell:
                    problems.append(f"{name}: cell holds {marker!r}")
        if not FILE_NAME.fullmatch(name):
            problems.append(f"{name}: file name is outside the closed vocabulary")
            continue
        slug, name_theme, phone = _split_name(name)
        if screen not in SCREENS:
            problems.append(f"{name}: unknown screen {screen!r}")
        elif slug != SCREENS[screen] and not (
            screen == "foundations" and slug.startswith("foundations-")
        ):
            problems.append(f"{name}: slug disagrees with screen {screen!r}")
        if theme not in THEMES:
            problems.append(f"{name}: unknown theme {theme!r}")
        elif theme == "both" and screen != "foundations":
            problems.append(f"{name}: theme 'both' is only for foundations")
        if theme != name_theme:
            problems.append(
                f"{name}: theme cell {theme!r} disagrees with the file name"
            )
        dims = _artboard(board)
        if dims is None:
            problems.append(f"{name}: artboard {board!r} is not WxH")
        elif phone and dims[0] != PHONE_WIDTH:
            problems.append(f"{name}: phone row width {dims[0]} is not {PHONE_WIDTH}")
        elif not phone and screen != "foundations" and dims[0] != DESKTOP_WIDTH:
            problems.append(
                f"{name}: desktop row width {dims[0]} is not {DESKTOP_WIDTH}"
            )
        if states != "none":
            for state in (s.strip() for s in states.split(",")):
                if state not in DES02_STATES:
                    problems.append(f"{name}: unknown DES-02 state {state!r}")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", approved):
                raise ValueError(approved)
            datetime.date.fromisoformat(approved)
        except ValueError:
            problems.append(f"{name}: approved {approved!r} is not a date")
    return problems


def _coverage_problems(rows: dict[str, list[str]]) -> list[str]:
    rows = _valid_rows(rows)
    problems = []
    parsed = {n: _split_name(n) for n in rows if FILE_NAME.fullmatch(n)}
    for screen, slug in SCREENS.items():
        if screen == "foundations":
            continue
        for theme in ("light", "dark"):
            if not any(
                s == slug and t == theme and not p for s, t, p in parsed.values()
            ):
                problems.append(f"screen: {slug} has no {theme} desktop row")
    for slug in RESPONSIVE_SLUGS:
        if not any(s == slug and p for s, _, p in parsed.values()):
            problems.append(f"phone: {slug} has no phone row")
    for name in FOUNDATIONS_REQUIRED:
        if name not in rows:
            problems.append(f"foundations: {name} is missing")
    if len(rows) < MIN_MOCKUPS:
        problems.append(f"count: {len(rows)} rows, floor is {MIN_MOCKUPS}")
    seen = set()
    for cells in rows.values():
        if cells[4] != "none":
            seen.update(s.strip() for s in cells[4].split(","))
    for state in DES02_STATES:
        if state not in seen:
            problems.append(f"state: no row shows {state!r}")
    return problems


def _size_problems(
    rows: dict[str, list[str]], sizes: dict[str, tuple[int, int]]
) -> list[str]:
    problems = []
    for name, cells in _valid_rows(rows).items():
        dims = _artboard(cells[3])
        if dims is None:
            continue
        if name not in sizes:
            problems.append(f"{name}: no PNG size supplied")
        elif sizes[name] != (dims[0] * 2, dims[1] * 2):
            problems.append(
                f"{name}: PNG is {sizes[name]}, artboard {dims} needs exactly 2x"
            )
    return problems


def _chunk_problems(name: str, data: bytes) -> list[str]:
    mod = _load_stripper()
    try:
        problems = []
        for t, payload in mod.chunks(data):
            label = t.decode("ascii", "replace")
            if t not in mod.KEEP:
                problems.append(f"{name}: chunk {label} is outside the allowlist")
            elif t in _COLOUR_LENGTHS and len(payload) != _COLOUR_LENGTHS[t]:
                problems.append(
                    f"{name}: chunk {label} is {len(payload)} bytes, "
                    f"expected {_COLOUR_LENGTHS[t]}"
                )
        return problems
    except ValueError as exc:
        return [f"{name}: {exc}"]


def _artifact_problems(text: str) -> list[str]:
    """MANIFEST names the canvas as 'artifact, id <ID>' exactly once.

    This encodes Gate 1 row G1-9 option a and is provisional on the operator's answer; it
    decides nothing. If G1-9 goes another way, this helper and its callers are replanned.
    """
    found = ARTIFACT_ID.findall(text)
    if len(found) != 1:
        return [
            f"artifact: expected exactly one 'artifact, id <ID>', found {len(found)}"
        ]
    return []


def _html_problems(root: Path) -> list[str]:
    """Artboard HTML must not be committed under the design tree (D-685)."""
    if not root.exists():
        return []
    return sorted(
        f"{p.name}: artboard HTML under the design tree"
        for p in root.rglob("*")
        if p.suffix.lower() in (".html", ".htm")
    )


# --- a manifest that satisfies every rule, built at runtime ----------------------------------

_STATE_HOME = {
    "session-list-light.png": "collector badge",
    "network-table-light.png": "native tier, n/a field states",
    "route-map-light.png": "cross-check readout, remainder counts",
    "network-table-dark.png": "mobile flag",
    "posture-light.png": "PMF",
    "security-changes-light.png": "alerts",
}
_SCREEN_SLUGS = [s for k, s in SCREENS.items() if k != "foundations"]
_SCREEN_NAMES = {s: k for k, s in SCREENS.items()}


def _good_rows() -> dict[str, list[str]]:
    approved = "2026-10-30"
    rows: dict[str, list[str]] = {}

    def add(name, screen, theme, board, states="none"):
        rows[name] = [name, screen, theme, board, states, approved]

    for name in FOUNDATIONS_REQUIRED:
        _, theme, phone = _split_name(name)
        add(name, "foundations", theme, "390x844" if phone else "1440x900")
    for slug in _SCREEN_SLUGS:
        screen = _SCREEN_NAMES[slug]
        for theme in ("light", "dark"):
            name = f"{slug}-{theme}.png"
            add(name, screen, theme, "1440x900", _STATE_HOME.get(name, "none"))
        add(f"{slug}-light-phone.png", screen, "light", "390x844")
    return rows


def _manifest_text(rows: dict[str, list[str]]) -> str:
    canvas_id = "abcdefghij" + "0123456789" + "AB"
    lines = [
        f"Canvas: artifact, id {canvas_id}",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
    ]
    lines += ["| " + " | ".join(cells) + " |" for cells in rows.values()]
    return "\n".join(lines) + "\n"


def _good_sizes(rows):
    return {
        n: (_artboard(c[3])[0] * 2, _artboard(c[3])[1] * 2) for n, c in rows.items()
    }


GOOD_MANIFEST = _manifest_text(_good_rows())


def test_good_manifest_passes_every_helper():
    rows = _parse_manifest(GOOD_MANIFEST)
    assert len(rows) == MIN_MOCKUPS
    assert _row_problems(rows) == []
    assert _coverage_problems(rows) == []
    assert _size_problems(rows, _good_sizes(rows)) == []
    assert _artifact_problems(GOOD_MANIFEST) == []


def _rows():
    return copy.deepcopy(_parse_manifest(GOOD_MANIFEST))


def test_unknown_state_is_reported():
    rows = _rows()
    rows["posture-light.png"][4] = "mobile flg"
    assert any("mobile flg" in p for p in _row_problems(rows))


def test_missing_dark_row_is_reported():
    rows = _rows()
    del rows["session-list-dark.png"]
    assert any(p.startswith("screen:") for p in _coverage_problems(rows))


def test_missing_state_coverage_is_reported():
    rows = _rows()
    rows["security-changes-light.png"][4] = "none"
    assert any(
        p.startswith("state:") and "alerts" in p for p in _coverage_problems(rows)
    )


def test_both_theme_outside_foundations_is_reported():
    rows = _rows()
    rows["route-map-both.png"] = [
        "route-map-both.png",
        "route map",
        "both",
        "1440x900",
        "none",
        "2026-10-30",
    ]
    assert any("only for foundations" in p for p in _row_problems(rows))


def test_wrong_png_size_is_reported():
    rows = _rows()
    sizes = _good_sizes(rows)
    sizes["reports-dark.png"] = (1440, 900)
    assert any("reports-dark.png" in p for p in _size_problems(rows, sizes))


def test_image_link_in_a_cell_is_reported():
    rows = _rows()
    rows["reports-dark.png"][4] = "![x](reports.png)"
    assert any("](" in p for p in _row_problems(rows))


def test_malformed_row_is_reported():
    lines = GOOD_MANIFEST.splitlines()
    idx = next(i for i, ln in enumerate(lines) if ln.startswith("| reports-dark.png"))
    lines[idx] += " extra |"
    rows = _parse_manifest("\n".join(lines))
    assert any("malformed" in p for p in _row_problems(rows))


def test_duplicate_row_is_reported():
    lines = GOOD_MANIFEST.splitlines()
    idx = next(i for i, ln in enumerate(lines) if ln.startswith("| route-map-light.png"))
    conflicting = lines[idx].replace("| light |", "| dark |")
    assert conflicting != lines[idx]
    lines.insert(idx + 1, conflicting)
    rows = _parse_manifest("\n".join(lines))
    assert rows[DUPLICATE] == ["route-map-light.png"]
    assert rows["route-map-light.png"][2] == "light", "the second row overwrote the first"
    problems = _row_problems(rows)
    assert "route-map-light.png: duplicate row (the file has more than one row)" in problems
    assert not any("malformed" in p for p in problems)
    assert _parse_manifest(GOOD_MANIFEST).get(DUPLICATE) is None


def test_missing_phone_row_is_reported():
    rows = _rows()
    del rows["network-table-light-phone.png"]
    assert any(
        p.startswith("phone:") and "network-table" in p
        for p in _coverage_problems(rows)
    )


def test_phone_row_at_desktop_width_is_reported():
    rows = _rows()
    rows["posture-light-phone.png"][3] = "1440x900"
    assert any("phone row width" in p for p in _row_problems(rows))


def test_missing_dark_phone_header_is_reported():
    rows = _rows()
    del rows["foundations-header-dark-phone.png"]
    assert any(
        p.startswith("foundations:") and "foundations-header-dark-phone.png" in p
        for p in _coverage_problems(rows)
    )


def test_missing_foundations_desktop_row_is_reported():
    rows = _rows()
    del rows["foundations-chips-markers-dark.png"]
    assert any(
        p.startswith("foundations:") and "chips-markers-dark" in p
        for p in _coverage_problems(rows)
    )


def test_fewer_rows_than_the_floor_is_reported():
    rows = _rows()
    del rows["session-list-light-phone.png"]
    assert any(p.startswith("count:") for p in _coverage_problems(rows))


def test_bad_date_is_reported():
    rows = _rows()
    rows["reports-light.png"][5] = "2026-13-40"
    assert any("not a date" in p for p in _row_problems(rows))


def test_two_artifact_ids_are_reported():
    assert _artifact_problems(GOOD_MANIFEST + "artifact, id " + "Z" * 22 + "\n")
    assert _artifact_problems("no canvas named here\n")


def test_a_planted_text_chunk_is_reported():
    assert _chunk_problems("dirty.png", _dirty_png())
    assert _chunk_problems("clean.png", _png()) == []
    assert _chunk_problems("junk.png", b"junk")


def test_committed_screenshots_carry_only_allowlisted_chunks():
    files = sorted((REPO / "docs" / "screenshots").glob("*.png"))
    assert len(files) >= 15
    problems = [p for f in files for p in _chunk_problems(f.name, f.read_bytes())]
    assert problems == []


def test_no_artboard_html_under_docs_design(tmp_path):
    assert _html_problems(REPO / "docs" / "design") == []
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "board.html").write_text("x")
    assert _html_problems(tmp_path)


# ---------------------------------------------------------------------------
# On-disk census (plan 28-07): the helpers above, unchanged, over the committed
# MANIFEST and PNGs in docs/design/mockups.
# ---------------------------------------------------------------------------

TOTAL_LINE = re.compile(r"^Total: (\d+) bytes in (\d+) PNGs$", re.MULTILINE)


def _disk_rows() -> dict[str, list[str]]:
    return _parse_manifest(MANIFEST.read_text())


def _disk_pngs() -> list[Path]:
    return sorted(MOCKUPS.glob("*.png"))


def _with_prefix(problems: list[str], *prefixes: str) -> list[str]:
    return [p for p in problems if p.startswith(prefixes)]


def test_manifest_and_pngs_agree():
    rows = _disk_rows()
    assert MALFORMED not in rows
    assert DUPLICATE not in rows, f"files with more than one row: {rows.get(DUPLICATE)}"
    on_disk = {p.name for p in _disk_pngs()}
    assert set(rows) == on_disk, (
        f"PNGs without a row: {sorted(on_disk - set(rows))}; rows without a PNG:"
        f" {sorted(set(rows) - on_disk)}"
    )
    assert len(rows) >= MIN_MOCKUPS


def test_manifest_rows_are_well_formed():
    assert _row_problems(_disk_rows()) == []


def test_every_screen_group_in_both_themes():
    assert _with_prefix(_coverage_problems(_disk_rows()), "screen:") == []


def test_every_des02_state_is_shown():
    assert _with_prefix(_coverage_problems(_disk_rows()), "state:") == []


def test_foundations_artboards_are_complete():
    problems = _coverage_problems(_disk_rows())
    assert _with_prefix(problems, "foundations:", "count:") == []


def test_every_responsive_screen_has_a_phone_row():
    assert _with_prefix(_coverage_problems(_disk_rows()), "phone:") == []


def test_png_sizes_are_twice_the_artboard():
    mod = _load_stripper()
    sizes = {p.name: mod.size(p.read_bytes()) for p in _disk_pngs()}
    assert _size_problems(_disk_rows(), sizes) == []


def test_png_chunks_are_allowlisted():
    files = _disk_pngs()
    assert len(files) >= MIN_MOCKUPS
    problems = [p for f in files for p in _chunk_problems(f.name, f.read_bytes())]
    assert problems == []


def test_manifest_names_the_canvas_by_artifact_id():
    assert _artifact_problems(MANIFEST.read_text()) == []


def test_no_artboard_html_committed():
    assert _html_problems(REPO / "docs" / "design") == []


def test_manifest_total_bytes_match_the_pngs():
    found = TOTAL_LINE.findall(MANIFEST.read_text())
    assert len(found) == 1, f"expected one Total line, found {len(found)}"
    total, count = (int(v) for v in found[0])
    files = _disk_pngs()
    assert total == sum(f.stat().st_size for f in files)
    assert count == len(files)
