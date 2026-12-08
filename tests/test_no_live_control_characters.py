"""Standing census: no tracked file holds a live control or format character.

Why: agent tooling converted typed escape text into live code points (a real U+202E)
three times in this project (CONTEXT specifics). A live bidi or format character in a
source file or document is invisible in review, so this census makes it red.

Scope: every path from ``git ls-files -z``; categories Cc, Cf, Zl, Zp, Cs, except LF and TAB.
D-358: the scanner is proven by a planted positive control run through the SAME helper.

A new ALLOWED entry needs a reason as strong as "frozen engine data". To fix an offender,
build the character with chr() / String.fromCodePoint(), or name it as U+XXXX in prose.
"""

import pathlib
import subprocess
import unicodedata

REPO = pathlib.Path(__file__).resolve().parent.parent

BAD_CATEGORIES = {"Cc", "Cf", "Zl", "Zp", "Cs"}
OK_CHARS = {chr(10), chr(9)}
# .woff2: the pinned design fonts (docs/design/fonts/); tests/test_design_fonts.py pins their bytes and wOF2 magic.
BINARY_SUFFIXES = (".png", ".gz", ".woff2")

ALLOWED = {
    "engine/data/manuf": "frozen vendor OUI data (engine/ is never modified); holds U+200B and U+00AD",
}


def _tracked():
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, check=True
    ).stdout
    return [p for p in out.decode("utf-8", errors="replace").split("\0") if p]


def _scan(paths):
    """Return (offenders, undecodable); offenders are (path, line, "U+XXXX")."""
    offenders = []
    undecodable = []
    decoded = 0
    for path in paths:
        try:
            text = pathlib.Path(path).read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            undecodable.append(str(path))
            continue
        decoded += 1
        line = 1
        for ch in text:
            if ch == chr(10):
                line += 1
            if ch in OK_CHARS:
                continue
            if unicodedata.category(ch) in BAD_CATEGORIES:
                offenders.append((str(path), line, f"U+{ord(ch):04X}"))
    _scan.decoded = decoded
    return offenders, undecodable


def _scan_tracked():
    paths = _tracked()
    offenders, undecodable = _scan([REPO / p for p in paths])
    rel = lambda p: str(pathlib.Path(p).relative_to(REPO))
    offenders = [(rel(p), n, c) for p, n, c in offenders]
    undecodable = [rel(p) for p in undecodable]
    return paths, offenders, undecodable, _scan.decoded


def test_no_tracked_file_holds_a_live_control_character():
    _, offenders, _, _ = _scan_tracked()
    bad = [o for o in offenders if o[0] not in ALLOWED]
    assert bad == [], (
        "live control/format characters in tracked files: "
        + ", ".join(f"{o[0]}:{o[1]} {o[2]}" for o in bad)
        + ". Build the character with chr()/String.fromCodePoint(), or name it as U+XXXX in docs."
    )


def test_the_scanner_finds_a_planted_rlo_and_cr(tmp_path):
    rlo = tmp_path / "rlo.txt"
    rlo.write_bytes(("x" + chr(0x202E) + "y").encode("utf-8"))
    offenders, undecodable = _scan([rlo])
    assert undecodable == []
    assert [(o[1], o[2]) for o in offenders] == [(1, "U+202E")]

    cr = tmp_path / "cr.txt"
    cr.write_bytes(("a" + chr(13) + "b").encode("utf-8"))
    offenders, _ = _scan([cr])
    assert [o[2] for o in offenders] == ["U+000D"]


def test_only_binary_files_are_undecodable():
    _, _, undecodable, _ = _scan_tracked()
    assert undecodable, "expected the png/gz files to be undecodable; the census may be broken"
    wrong = [p for p in undecodable if not p.endswith(BINARY_SUFFIXES)]
    assert wrong == [], f"text files that fail UTF-8 decoding would be skipped silently: {wrong}"


def test_allowlist_is_not_stale():
    paths, offenders, _, _ = _scan_tracked()
    for path in ALLOWED:
        assert path in paths, f"{path} is allowlisted but not tracked; remove the entry"
        assert any(o[0] == path for o in offenders), (
            f"{path} is allowlisted but holds no live character; remove the entry"
        )


def test_census_is_not_vacuous():
    paths, _, _, decoded = _scan_tracked()
    assert len(paths) >= 500
    assert decoded >= 500
