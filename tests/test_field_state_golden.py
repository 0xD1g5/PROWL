"""The Python field-state copy against the cross-language golden (D-618, T-25-20).

``frontend/src/test/field-state-golden.json`` is written by vitest from the TypeScript
builders (``frontend/src/format/fieldStateGolden.test.ts``, regenerated only with
``vitest -u``). This module asserts ``backend/field_state.py`` produces the same strings, so
the HTML report and the screen cannot disagree about a span, an n/a sentence, a Mobile word
or a visible cause.
"""

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import codescan

from backend import field_state

GOLDEN = codescan.REPO / "frontend/src/test/field-state-golden.json"
_G = json.loads(GOLDEN.read_text(encoding="utf-8"))


def _mismatches(golden, pmf_cause, mobile_cause, mobile_word):
    bad = []
    for c in golden["span"]:
        if field_state.span_text(c["m"]) != c["out"]:
            bad.append(("span", c["m"]))
    for c in golden["not_captured"]:
        if field_state.not_captured_text(c["collector"]) != c["out"]:
            bad.append(("na", c["collector"]))
    for c in golden["mobile_word"]:
        if mobile_word[c["mobile"]] != c["out"]:
            bad.append(("word", c["mobile"]))
    for c in golden["pmf_cause"]:
        if pmf_cause.get((c["reason"], c["collector"])) != c["out"]:
            bad.append(("pmf", c["reason"], c["collector"]))
    for c in golden["mobile_cause"]:
        if mobile_cause.get((c["reason"], c["collector"])) != c["out"]:
            bad.append(("mobile", c["reason"]))
    return bad


def test_header_is_the_generated_note():
    assert next(iter(_G)) == "note"
    assert "do not edit by hand" in _G["note"]


@pytest.mark.parametrize("c", _G["span"], ids=lambda c: f"span-{c['m']}")
def test_span_text_matches_golden(c):
    assert field_state.span_text(c["m"]) == c["out"]


@pytest.mark.parametrize("c", _G["not_captured"], ids=lambda c: c["collector"])
def test_not_captured_matches_golden(c):
    assert field_state.not_captured_text(c["collector"]) == c["out"]


@pytest.mark.parametrize("c", _G["mobile_word"], ids=lambda c: str(c["mobile"]))
def test_mobile_word_matches_golden(c):
    assert field_state.MOBILE_WORD[c["mobile"]] == c["out"]


@pytest.mark.parametrize("c", _G["pmf_cause"], ids=lambda c: f"{c['reason']}-{c['collector']}")
def test_pmf_cause_matches_golden(c):
    assert field_state.PMF_CAUSE[(c["reason"], c["collector"])] == c["out"]


@pytest.mark.parametrize("c", _G["mobile_cause"], ids=lambda c: c["reason"])
def test_mobile_cause_matches_golden(c):
    assert field_state.MOBILE_CAUSE[(c["reason"], c["collector"])] == c["out"]


def test_every_python_cause_key_is_in_the_golden():
    assert {(c["reason"], c["collector"]) for c in _G["pmf_cause"]} == set(field_state.PMF_CAUSE)
    assert {(c["reason"], c["collector"]) for c in _G["mobile_cause"]} == set(
        field_state.MOBILE_CAUSE
    )


def test_the_golden_is_not_vacuous():
    assert len(_G["span"]) >= 10
    assert len(_G["pmf_cause"]) >= 10
    assert len(_G["mobile_cause"]) >= 3
    assert len(_G["not_captured"]) == 2


def test_a_planted_mismatch_in_a_scratch_copy_is_caught():
    assert _mismatches(_G, field_state.PMF_CAUSE, field_state.MOBILE_CAUSE, field_state.MOBILE_WORD) == []
    scratch = dict(field_state.PMF_CAUSE)
    scratch[("no_beacon", "kismet")] = "no SSID record"
    assert _mismatches(_G, scratch, field_state.MOBILE_CAUSE, field_state.MOBILE_WORD) == [
        ("pmf", "no_beacon", "kismet")
    ]
    words = {True: "Yes", False: "no"}
    assert _mismatches(_G, field_state.PMF_CAUSE, field_state.MOBILE_CAUSE, words) == [
        ("word", False)
    ]
