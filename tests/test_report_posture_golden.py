"""The Python posture copy (cards 1-4, context line, method note) against the golden.

``frontend/src/test/report-copy-golden.json`` holds the TypeScript output of the 07.4
posture builders under the report option for every posture fixture (D-289). The keys ported are listed in ``PORTED``; the captured card is asserted separately.
"""

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import report_posture

GOLDEN = codescan.REPO / "frontend/src/test/report-copy-golden.json"
_POSTURE = [
    c
    for c in json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
    if c["group"] == "posture"
]
PORTED = (
    "buckets",
    "key_establishment",
    "downgrade",
    "legacy_ciphers",
    "broken",
    "vendors",
    "pmf",
    "states",
)
_HEADERS = {
    "contextLine": report_posture.context_line,
    "methodNote": report_posture.method_note,
}


def _cards():
    for i, c in enumerate(_POSTURE):
        if c["builder"] == "cardCopy" and c["args"][0] in PORTED:
            yield pytest.param(c, id=f"{c['fixture']}-{c['args'][0]}-{i}")


def _headers():
    for i, c in enumerate(_POSTURE):
        if c["builder"] in _HEADERS:
            yield pytest.param(c, id=f"{c['fixture']}-{c['builder']}-{i}")


@pytest.mark.parametrize("case", list(_cards()))
def test_card_matches_golden(case):
    key, payload, options = case["args"]
    assert options == {"report": True}
    assert report_posture.PY_CARD_BUILDERS[key](payload) == case["out"]
    assert report_posture.card_copy(key, payload) == case["out"]


@pytest.mark.parametrize("case", list(_headers()))
def test_header_line_matches_golden(case):
    assert _HEADERS[case["builder"]](case["args"][0]) == case["out"]


def test_ported_keys_are_registered_and_covered():
    assert tuple(report_posture.PY_CARD_BUILDERS) == PORTED
    fixtures = {c["fixture"] for c in _POSTURE}
    for key in PORTED:
        covered = {
            c["fixture"]
            for c in _POSTURE
            if c["builder"] == "cardCopy" and c["args"][0] == key
        }
        assert covered == fixtures, key
    assert len(list(_cards())) >= 2 * len(fixtures)


def test_served_pct_is_laid_out_not_recomputed():
    case = next(
        c
        for c in _POSTURE
        if c["fixture"] == "postureServedPctDiffers" and c["args"][0] == "buckets"
    )
    card = report_posture.buckets_card(case["args"][1])
    served = {b["bucket"]: b["pct"] for b in case["args"][1]["buckets"]}
    shown = {r["key"]: r["cells"][1]["visible"] for r in card["rows"]}
    for bucket, pct in served.items():
        if pct not in (None, 0):
            assert shown[bucket] == report_posture.percent(pct)


def test_null_figures_never_render_zero():
    p = {
        "aps": 0,
        "buckets": [{"bucket": "unknown", "count": None, "pct": None}],
        "pqc_safe_allowlist_size": 1,
    }
    row = report_posture.buckets_card(p)["rows"][0]
    assert [c["kind"] for c in row["cells"]] == ["unknown", "unknown"]
    assert all(c["visible"] == "—" for c in row["cells"])


def test_report_posture_is_pure():
    path = "backend/report_posture.py"
    assert codescan.sql_literals(path) == []
    text = (codescan.REPO / path).read_text(encoding="utf-8")
    code = codescan.code_only(path) if hasattr(codescan, "code_only") else text
    for banned in ("sqlite3", "backend.queries", "backend.db", ".execute("):
        assert banned not in code, banned


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(c, id=f"{c['fixture']}-captured-{i}")
        for i, c in enumerate(_POSTURE)
        if c["builder"] == "capturedCard"
    ],
)
def test_captured_card_matches_golden(case):
    assert report_posture.captured_card(case["args"][0]) == case["out"]


@pytest.mark.parametrize(
    "key",
    [
        "__proto__",
        "constructor",
        "captured",
        "nope",
        "",
        "toString",
        # names that exist in the module's own namespace must not dispatch either
        "captured_card",
        "pct_cell",
        "card_copy",
        "__class__",
        "__name__",
    ],
)
def test_card_copy_unknown_key_is_none(key):
    payload = _POSTURE[0]["args"][1] if _POSTURE[0]["builder"] == "cardCopy" else {}
    assert report_posture.card_copy(key, payload) is None


def test_card_copy_dispatches_every_card_order_key():
    seen = set()
    for c in _POSTURE:
        if c["builder"] == "cardCopy":
            seen.add(c["args"][0])
            assert report_posture.card_copy(c["args"][0], c["args"][1]) is not None
        for key in (
            (c["args"][1].get("card_order") or []) if c["builder"] == "cardCopy" else []
        ):
            seen.add(key)
    assert seen <= set(report_posture.PY_CARD_BUILDERS)


def test_every_posture_golden_case_is_asserted():
    """Names any golden posture case this file does not reproduce."""
    covered = set()
    for i, c in enumerate(_POSTURE):
        b = c["builder"]
        if (
            b == "cardCopy"
            and c["args"][0] in PORTED
            or b in _HEADERS
            or b == "capturedCard"
        ):
            covered.add(i)
    uncovered = [
        f"{c['fixture']}/{c['builder']}/{c['args'][0] if c['builder'] == 'cardCopy' else ''}"
        for i, c in enumerate(_POSTURE)
        if i not in covered
    ]
    assert uncovered == []
    assert len(covered) == len(_POSTURE) == 143


def test_vendor_names_stay_plain_strings():
    p = {
        "aps": 1,
        "vendors": {
            "total": 1,
            "pct_of_all": 100.0,
            "named": [{"manufacturer": "<b>X&Y</b>", "count": 1, "pct": 100.0}],
            "other": {"manufacturers": 0, "count": 0, "pct": 0.0},
            "unknown_vendor": {"count": 0, "pct": 0.0},
            "locally_administered": {"count": 0, "pct": 0.0},
        },
    }
    row = report_posture.vendors_card(p)["rows"][0]
    assert row["label"] == "<b>X&Y</b>"
