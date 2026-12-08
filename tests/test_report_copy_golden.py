"""The Python report copy against the cross-language golden (D-289, Pitfall 3).

``frontend/src/test/report-copy-golden.json`` is written by vitest from the TypeScript
builders (``frontend/src/format/reportGolden.test.ts``, regenerated only with
``vitest -u``). This module asserts that ``backend/report_copy.py`` produces the same
output for the same arguments, so the run view and the exported file cannot say
different things.

The ``posture`` group is asserted by plans 10.2-07 and 10.2-08, which port the card
builders; the number, constant, report and summary groups are asserted here.
"""

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import report_copy

GOLDEN = codescan.REPO / "frontend/src/test/report-copy-golden.json"
_CASES = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
_ASSERTED = ("number", "report", "summary")


def _params():
    for i, c in enumerate(_CASES):
        if c["group"] in _ASSERTED:
            yield pytest.param(c, id=f"{c['group']}-{i}-{c['builder']}")


@pytest.mark.parametrize("case", list(_params()))
def test_python_builder_matches_golden(case):
    builder = report_copy.PY_BUILDERS[case["builder"]]
    assert builder(*case["args"]) == case["out"]


@pytest.mark.parametrize(
    "case",
    [pytest.param(c, id=c["builder"]) for c in _CASES if c["group"] == "constant"],
)
def test_python_constant_matches_golden(case):
    assert case["builder"] in report_copy.PY_CONSTANTS, (
        f"missing constant {case['builder']}"
    )
    assert report_copy.PY_CONSTANTS[case["builder"]] == case["out"]


def test_every_golden_builder_has_a_python_port():
    missing = sorted(
        {c["builder"] for c in _CASES if c["group"] in _ASSERTED}
        - set(report_copy.PY_BUILDERS)
    )
    assert missing == [], f"builders in the golden with no Python port: {missing}"
    missing_constants = sorted(
        {c["builder"] for c in _CASES if c["group"] == "constant"}
        - set(report_copy.PY_CONSTANTS)
    )
    assert missing_constants == [], (
        f"constants with no Python value: {missing_constants}"
    )


def test_one_decimal_rounding_matches_to_fixed_on_ties():
    assert report_copy.percent(0.25) == "0.3%"
    assert report_copy.percent(1.25) == "1.3%"
    assert report_copy.percent(0.35) == "0.3%"
    assert report_copy.count(2.5) == "3"
    assert report_copy.count(1234567) == "1,234,567"


def test_the_golden_is_not_vacuous():
    groups = {g: sum(1 for c in _CASES if c["group"] == g) for g in _ASSERTED}
    assert all(n >= 15 for n in groups.values()), groups
    assert sum(groups.values()) >= 100


def test_report_copy_is_pure():
    path = "backend/report_copy.py"
    assert codescan.sql_literals(path) == []
    text = (codescan.REPO / path).read_text(encoding="utf-8")
    code = codescan.code_only(path) if hasattr(codescan, "code_only") else text
    for banned in ("sqlite3", "backend.queries", "backend.db", ".execute("):
        assert banned not in code, banned


def test_trackless_summary_says_no_track_for_fixes_gaps_and_located():
    """CR-01 (D-281): a trackless session's GPS gaps row is the no-track marker, never 0.

    ``gps_gaps`` is served as an integer even with no track (``gps_gap_count`` counts
    intervals over zero fixes), so the row keys on ``has_track`` like GPS fixes does.
    """
    [case] = [
        c
        for c in _CASES
        if c["builder"] == "summaryRows" and c.get("fixture") == "cardNoTrack"
    ]
    card = case["args"][0]
    assert card["has_track"] is False and card["gps_gaps"] == 0
    rows = {r["key"]: r for r in report_copy.summary_rows(card)}
    for key in ("gps_fixes", "gps_gaps", "sightings_located"):
        assert rows[key]["value"] == report_copy.NO_GPS_TRACK, key
        assert rows[key]["reason"] is None, key


@pytest.mark.parametrize(
    ("key", "direction", "want"),
    [
        ("pmf", "asc", "Sorted by PMF, required first, as saved."),
        ("pmf", "desc", "Sorted by PMF, required last, as saved."),
        ("mobile", "asc", "Sorted by Mobile, mobile first, as saved."),
        ("mobile", "desc", "Sorted by Mobile, not mobile first, as saved."),
    ],
)
def test_pmf_and_mobile_sort_sentences_follow_the_server_order(key, direction, want):
    # Review WR-02: PMF_RANKS / MOBILE_RANKS are ordinals, not text (asc: Required first;
    # Yes before No).
    from backend import queries

    assert list(queries.PMF_RANKS) == ["required", "capable", "absent", "malformed"]
    assert list(queries.MOBILE_RANKS) == [True, False]
    assert report_copy.sort_sentence(key, direction) == want
