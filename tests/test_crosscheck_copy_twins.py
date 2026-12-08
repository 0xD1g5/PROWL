"""The TS/Python twins of the cross-check constants and strings (plan 26-08, T-26-30).

``frontend/src/format/crossCheck.ts`` holds the numbers and tags the card and tier line
print; ``backend/report_copy.py`` holds the copies the exported file prints. The golden
pins the TS values, and this test pins the Python values to the backend's own constants,
so the disclosed floor can never disagree with the radius.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import crosscheck, report_copy

GOLDEN = codescan.REPO / "frontend/src/test/report-copy-golden.json"


def _golden_constants() -> dict:
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
    return {c["builder"]: c["out"] for c in cases if c["group"] == "constant"}


def test_report_copy_numbers_equal_the_backend_constants():
    assert report_copy.CROSSCHECK_FLOOR_M == crosscheck.FLOOR_M
    assert report_copy.CROSSCHECK_OUTLIER_M == crosscheck.OUTLIER_M
    assert report_copy.CROSSCHECK_WINDOW_S == crosscheck.WINDOW_S
    assert report_copy.CROSSCHECK_SPEED_FLOOR_MS == crosscheck.SPEED_FLOOR_MS


def test_literals_are_the_spec_strings():
    assert report_copy.NATIVE_UNTESTED_TAG == "(untested)"
    assert report_copy.NATIVE_RADIUS_UNKNOWN == "radius not computed yet"


def test_the_golden_pins_the_typescript_side_to_the_python_side():
    golden = _golden_constants()
    for name in (
        "NATIVE_UNTESTED_TAG",
        "NATIVE_RADIUS_UNKNOWN",
        "CROSSCHECK_FLOOR_M",
        "CROSSCHECK_OUTLIER_M",
        "CROSSCHECK_WINDOW_S",
        "CROSSCHECK_SPEED_FLOOR_MS",
    ):
        assert name in golden, name
        assert golden[name] == getattr(report_copy, name), name
    assert golden["CROSSCHECK_FLOOR_M"] == crosscheck.FLOOR_M
    assert golden["CROSSCHECK_OUTLIER_M"] == crosscheck.OUTLIER_M
    assert golden["CROSSCHECK_WINDOW_S"] == crosscheck.WINDOW_S
    assert golden["CROSSCHECK_SPEED_FLOOR_MS"] == crosscheck.SPEED_FLOOR_MS
