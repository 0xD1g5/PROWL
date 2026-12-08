"""The shared capture-text escape against its cross-language golden (D-359, D-360, D-372).

``frontend/src/test/capture-escape-golden.json`` is written once by a script with
``ensure_ascii=True`` and stores every input as an integer code-point array, so no
hostile character and no typed backslash-u text lives in a tracked file. Both this module
and ``frontend/src/format/captureText.test.ts`` only READ it. A hostile character is
always built here with ``chr()``; a backslash is ``chr(92)``.
"""

import json
import pathlib
import random
import subprocess
import sys
import unicodedata

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import capture_text
from backend.capture_text import escape_capture

GOLDEN = codescan.REPO / "frontend/src/test/capture-escape-golden.json"
_DOC = json.loads(GOLDEN.read_text(encoding="utf-8"))
_CASES = _DOC["cases"]
BS = chr(92)


def _text(cps):
    return "".join(map(chr, cps))


def _expected(case):
    return case["out"] if "out" in case else _text(case["out_cp"])


def _unescape(text):
    """Test-only inverse of the escape: proves the map is reversible."""
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch != BS:
            out.append(ch)
            i += 1
            continue
        kind = text[i + 1]
        if kind == BS:
            out.append(BS)
            i += 2
        elif kind == "x":
            out.append(chr(int(text[i + 2 : i + 4], 16)))
            i += 4
        elif kind == "u":
            out.append(chr(int(text[i + 2 : i + 6], 16)))
            i += 6
        elif kind == "U":
            out.append(chr(int(text[i + 2 : i + 10], 16)))
            i += 10
        else:
            raise AssertionError(f"not an escape token at {i}")
    return "".join(out)


@pytest.mark.parametrize("case", _CASES, ids=[c["label"] for c in _CASES])
def test_python_escape_matches_golden(case):
    assert escape_capture(_text(case["in_cp"])) == _expected(case)


def test_format_ranges_equal_the_golden_ranges():
    assert [list(r) for r in capture_text.FORMAT_RANGES] == _DOC["ranges"]


def test_the_range_table_equals_unicode_categories_exactly():
    """Goes red when the Unicode tables gain a Cf: both language tables must then change."""
    wrong = []
    escaped_cats = {"Cc", "Cf", "Zl", "Zp", "Cs"}
    for cp in range(0x110000):
        ch = chr(cp)
        changed = escape_capture(ch) != ch
        should = cp == 0x5C or unicodedata.category(ch) in escaped_cats
        if changed != should:
            wrong.append(hex(cp))
    assert wrong == [], f"escape set disagrees with Unicode categories at {wrong[:10]}"


def test_ordinary_names_take_the_fast_path_unchanged():
    s = "Cafe-Guest 5G"
    assert escape_capture(s) is s


def test_every_golden_input_round_trips():
    for case in _CASES:
        text = _text(case["in_cp"])
        assert _unescape(escape_capture(text)) == text, case["label"]


def test_random_sweep_round_trips():
    pool = [0x41, 0x5C, 0x20, 0xE9, 0x5E9, 0x1F600, 0x10FFFF, 0x3164, 0xFF1D]
    pool += list(range(0x20)) + [0x7F, 0x80, 0x9F, 0xA0]
    for lo, hi in capture_text.FORMAT_RANGES:
        pool += [lo, hi, lo - 1, hi + 1]
    pool = [cp for cp in pool if 0 <= cp <= 0x10FFFF]
    rng = random.Random(14)
    for _ in range(10_000):
        text = "".join(chr(rng.choice(pool)) for _ in range(rng.randint(0, 12)))
        assert _unescape(escape_capture(text)) == text


def test_the_golden_is_ascii_and_not_vacuous():
    raw = GOLDEN.read_bytes()
    assert all(b < 0x80 for b in raw), "the golden must stay pure ASCII"
    assert len(_CASES) >= 30
    differs = sum(1 for c in _CASES if _expected(c) != _text(c["in_cp"]))
    assert differs >= 10


def test_capture_text_is_pure():
    path = "backend/capture_text.py"
    code = codescan.code_only(path)
    for banned in ("fastapi", "from backend", "import backend", "unicodedata"):
        assert banned not in code, banned
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import backend.capture_text, sys; print('fastapi' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        cwd=str(codescan.REPO),
        check=True,
    )
    assert probe.stdout.strip() == "False"
