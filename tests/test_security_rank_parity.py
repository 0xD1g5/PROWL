"""frontend/src/map/lens.ts SECURITY_RANK <-> backend.compare.SECURITY_RANK (D-486, D-505).

The TS literal is read as text (the test_report_wire_parity precedent). The planted-drift
case is the positive control: a one-rank change in the parsed text must be reported.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend import compare

LENS_TS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "map" / "lens.ts"


def parse_rank(text: str) -> dict[str, int]:
    body = re.search(r"const SECURITY_RANK[^=]*=\s*new Map\(\[(.*?)\]\);", text, re.DOTALL)
    assert body, "SECURITY_RANK literal not found in lens.ts"
    return {k: int(v) for k, v in re.findall(r'\["([a-z0-9_]+)",\s*(\d+)\]', body.group(1))}


def test_security_rank_matches_lens():
    parsed = parse_rank(LENS_TS.read_text(encoding="utf-8"))
    assert len(parsed) == 9
    assert parsed == compare.SECURITY_RANK


def test_planted_drift_is_reported():
    text = LENS_TS.read_text(encoding="utf-8")
    drifted = text.replace('["wep", 7]', '["wep", 5]')
    assert drifted != text
    assert parse_rank(drifted) != compare.SECURITY_RANK
