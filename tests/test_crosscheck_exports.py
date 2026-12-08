"""Plan 26-12 (XCK-03, D-653): the native radius and its basis in the handed-off files.

Query CSV: every native row carries err_m and an err_basis cell, never blank. HTML report:
the tier text carries the radius and the untested tag. Counts only in messages.
"""

import json
import sys

sys.path.insert(0, "tests")

from backend import compare_export, query, query_export, report_copy, report_export

UNTESTED = ("session_p95", "floor_untested", "floor_no_route")


# --- query CSV --------------------------------------------------------------------------


def test_err_basis_follows_err_m_visibility():
    shown = [c for c in query.RESULT_COLUMNS if c != "tier"]
    header = query_export.csv_bytes([], shown, {}).decode("utf-8-sig").splitlines()[0]
    assert "err_m" not in header and "err_basis" not in header
    header = query_export.csv_bytes([], list(query.RESULT_COLUMNS), {}).decode("utf-8-sig")
    names = header.splitlines()[0].split(",")
    assert names.index("err_basis") == names.index("err_m") + 1


def test_compare_csv_header_has_neither_column():
    result = {
        "coverage_radius_m": 50,
        "radius_is_default": True,
        "sessions": [
            {"session_key": "k1", "name": "One", "kind": "airodump"},
            {"session_key": "k2", "name": "Two", "kind": "kismet"},
        ]
    }
    header, _ = compare_export.header_and_rows(result, [], [])
    assert "err_m" not in header and "err_basis" not in header
    assert "coverage_radius_m" in header


# --- HTML report tier text --------------------------------------------------------------

DIAMOND = chr(0x25C6)
PM = chr(0xB1)


def _row(err_m, basis_state):
    return {"est_method": "native_peak", "err_m": err_m, "err_basis": basis_state}


def _value(basis):
    return {"state": "value", "value": basis}


def test_tier_text_native_tested():
    assert report_export._tier_text(_row(1, _value("tested"))) == DIAMOND + " native " + PM + "1m"


def test_tier_text_native_ceils():
    assert report_export._tier_text(_row(250.01, _value("tested"))).endswith(PM + "251m")


def test_tier_text_untested_bases_carry_the_tag():
    for basis in UNTESTED:
        text = report_export._tier_text(_row(3.2, _value(basis)))
        assert text == DIAMOND + " native " + PM + "4m " + report_copy.NATIVE_UNTESTED_TAG


def test_tier_text_unknown_has_dash_and_visible_reason():
    unknown = {"state": "unknown", "reason": "not_cross_checked"}
    text = report_export._tier_text(_row(None, unknown))
    want = DIAMOND + " native " + report_copy.UNKNOWN_GLYPH + " " + report_copy.NATIVE_RADIUS_UNKNOWN
    assert text == want
    assert "radius not computed yet" in text


def test_summary_row_labels_unchanged_by_the_cross_check():
    """D-654: no summary row was added for the cross-check (labels as recorded before it)."""
    import pathlib

    golden = pathlib.Path(__file__).parent / "goldens" / "summary_row_labels_d654.json"
    old_value = json.loads(golden.read_text(encoding="utf-8"))
    assert old_value
    assert report_copy.SUMMARY_ROW_LABELS == old_value
