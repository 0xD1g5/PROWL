"""Plan 25-11: the disclosure pass (PAR-05, D-624, RESEARCH Pattern 3).

A query that uses a collector-specific field (kismet_type, pmf, mobile) returns
``QueryPage.disclosure = {fields, segments}``: how many sessions and rows the condition could
not test, and why. The pass is a separate walk over the per-session preloads and the scoped
row population; it never runs inside the memoised, short-circuiting ``prowl_match``.

Messages print counts only (no MAC, ESSID or coordinate); no MAC literal is written.
"""

import pathlib
import sys

import pytest

sys.path.insert(0, "tests")

from backend import schemas

REPO = pathlib.Path(__file__).resolve().parent.parent
QUERY_PY = REPO / "backend" / "query.py"


def _seg(field, scope, collector, reason, sessions, rows=None):
    return {
        "field": field,
        "scope": scope,
        "collector": collector,
        "reason": reason,
        "sessions": sessions,
        "rows": rows,
    }


# --- no collector-specific field: no disclosure ------------------------------------------


# --- the unparsed-ref-drive + drive-c database ----------------------------------------------------


# --- the pre-v3 database --------------------------------------------------------------------


# --- parsed airodump rows are row-level --------------------------------------------------------


# --- kismet_type ---------------------------------------------------------------------------------


# --- structure -----------------------------------------------------------------------------------


def test_disclosure_pass_never_calls_prowl_match():
    src = QUERY_PY.read_text(encoding="utf-8")
    start = src.index("def _disclosure")
    body = src[start : src.index("\ndef ", start + 10)]
    assert "prowl_match" not in body
    assert "create_function" not in body


def test_segment_schema_refuses_an_unknown_field_or_reason():
    ok = _seg("pmf", "row", "kismet", "no_beacon", 1, 2)
    schemas.QueryDisclosureSegment(**ok)
    for patch in (
        {"field": "ssid"},
        {"scope": "table"},
        {"collector": "wigle"},
        {"reason": "made_up"},
    ):
        with pytest.raises(ValueError):
            schemas.QueryDisclosureSegment(**{**ok, **patch})
    with pytest.raises(ValueError):
        schemas.QueryDisclosureSegment(**ok, extra=1)
