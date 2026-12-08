"""RADIUS_STOPS_M / DEFAULT_RADIUS_M (TS) pinned against backend/limits.py (D-489, D-508)."""

from __future__ import annotations

import re
from pathlib import Path

from backend import limits

TS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "format" / "compareRadius.ts"


def parse(ts_text: str) -> tuple[list[int], int | None]:
    arr = re.search(r"RADIUS_STOPS_M[^=]*=\s*(?:Object\.freeze\()?\[([^\]]*)\]", ts_text)
    assert arr is not None, "RADIUS_STOPS_M array not found"
    stops = [int(x) for x in re.findall(r"\d+", arr.group(1))]
    d = re.search(r"DEFAULT_RADIUS_M\s*=\s*(\d+)", ts_text)
    return stops, (int(d.group(1)) if d else None)


def stop_problems(ts_text: str, lo: int, hi: int, default: int) -> list[str]:
    stops, dflt = parse(ts_text)
    problems = [f"stop {s} out of range" for s in stops if not lo <= s <= hi]
    if not stops or stops[0] != lo:
        problems.append("first stop is not the backend min (endpoint mismatch)")
    if not stops or stops[-1] != hi:
        problems.append("last stop is not the backend max (endpoint mismatch)")
    if dflt != default:
        problems.append("default radius mismatch")
    if dflt not in stops:
        problems.append("default radius is not a stop")
    return problems


def live() -> str:
    return TS.read_text(encoding="utf-8")


LO, HI, DEF = limits.COMPARE_RADIUS_MIN_M, limits.COMPARE_RADIUS_MAX_M, limits.COMPARE_RADIUS_DEFAULT_M


def test_live_stops_have_no_problems():
    assert stop_problems(live(), LO, HI, DEF) == []


def test_every_stop_in_backend_range():
    stops, _ = parse(live())
    assert stops and all(LO <= s <= HI for s in stops)


def test_first_stop_is_backend_min():
    assert parse(live())[0][0] == LO


def test_last_stop_is_backend_max():
    assert parse(live())[0][-1] == HI


def test_default_matches_backend_and_is_a_stop():
    stops, dflt = parse(live())
    assert dflt == DEF and dflt in stops


def test_planted_out_of_range_stop_is_reported():
    text = live().replace("300]", "300, 400]")
    assert any("out of range" in p for p in stop_problems(text, LO, HI, DEF))


def test_planted_missing_endpoint_is_reported():
    for arr in ("[100, 150, 200, 250, 300]", "[50, 100, 150, 200, 250]"):
        text = f"export const RADIUS_STOPS_M: readonly number[] = {arr};\nexport const DEFAULT_RADIUS_M = 150;\n"
        probs = stop_problems(text, LO, HI, DEF)
        assert any("endpoint" in p for p in probs)
        assert not any("out of range" in p for p in probs)
