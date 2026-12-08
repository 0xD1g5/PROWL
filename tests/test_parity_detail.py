"""Plan 25-16: PMF, Mobile and span on detail observations, clients and map features.

D-607 / D-619 (per-observation fields from THAT observation's session), D-626 / D-579
(no value crosses sessions), D-630 (Kismet Uptime is "na", never "not_parsed"), D-570 /
D-571 (the marker style inputs are untouched).

Messages print counts only; no MAC literal is written (identifiers come from the database
at run time).
"""

import sys

import pytest

sys.path.insert(0, "tests")

import prowl_beacons
from backend import schemas


def _na_uptime():
    return {
        "state": "na",
        "uptime_s": None,
        "samples": 0,
        "verdict": None,
        "siblings_agree": 0,
        "readings": [],
        "bound_s": prowl_beacons.PLAUSIBLE_TSF_MAX_S,
    }


# --- Task 1: detail observations -----------------------------------------------------


def test_uptime_wire_states_extend_but_do_not_edit_the_parse_states():
    assert schemas.UPTIME_WIRE_STATES == (*prowl_beacons.UPTIME_STATES, "na")
    assert "na" not in prowl_beacons.UPTIME_STATES
    ok = schemas.Uptime(**_na_uptime())
    assert ok.state == "na"
    with pytest.raises(ValueError):
        schemas.Uptime(**{**_na_uptime(), "state": "not_a_state"})


# --- Task 2: the session map features -------------------------------------------------
