"""Verdict tests for `prowl_beacons` (Phase 07.1, D-126..D-129 and D-143 amended).

The rules are pure functions over `Sample`s, pinned first on CONSTRUCTED inputs
(every edge of every tolerance) and then on the ref-drive fixture, whose whole-session
distribution is RESEARCH's Measured Figures. Plan 05's report counts and Plan 09's
detail API both call these same functions, so a figure pinned here is the figure
those surfaces show.

Every constructed address comes from `synthetic_bssid()`; any ref-drive subject is
selected BY RULE at runtime. No capture identifier is written in this file.
"""

import inspect

import pytest
from conftest import (
    synthetic_bssid,
)

import prowl_beacons
from prowl_beacons import Sample

US = 1_000_000


def cap(t, tsf, run=1):
    return Sample("cap", run, t, tsf, prowl_beacons.plausibility(tsf), False)


def nx(t, tsf, run=1, same=False):
    return Sample("netxml", run, t, tsf, prowl_beacons.plausibility(tsf), same)


# --- tsf_hex / tsf_us_storable / plausibility ------------------------------------


def test_tsf_hex_is_sixteen_lowercase_digits():
    assert prowl_beacons.tsf_hex(5) == "0000000000000005"
    assert prowl_beacons.tsf_hex(2**64 - 1) == "ffffffffffffffff"


def test_tsf_us_storable_refuses_the_top_bit():
    assert prowl_beacons.tsf_us_storable(2**63) is None
    assert prowl_beacons.tsf_us_storable(2**63 - 1) == 2**63 - 1
    assert prowl_beacons.tsf_us_storable(0) == 0


def test_plausibility_at_the_bound():
    bound_us = int(prowl_beacons.PLAUSIBLE_TSF_MAX_S * US)
    assert prowl_beacons.plausibility(bound_us - 1) == "plausible"
    assert prowl_beacons.plausibility(bound_us) == "implausible"
    assert prowl_beacons.plausibility(2**63 + 5) == "implausible"
    assert prowl_beacons.plausibility(0) == "plausible"


# --- linearity: netxml vs cap (asymmetric) ------------------------------------------

T0 = 1_800_000_000.0
BASE = 3_600 * US


def _netxml_pair(delta_tsf_us, dwall=60.0):
    return [cap(T0, BASE), nx(T0 + dwall, BASE + delta_tsf_us)]


def test_linearity_equal_advance_is_consistent():
    assert prowl_beacons.linearity_verdict(_netxml_pair(60 * US)) == "consistent"


def test_linearity_netxml_upper_edge_is_inclusive():
    slack = prowl_beacons.NETXML_TIME_RES_S + prowl_beacons.LINEARITY_TOL_S
    edge = int((60 + slack) * US)
    assert prowl_beacons.linearity_verdict(_netxml_pair(edge)) == "consistent"
    assert prowl_beacons.linearity_verdict(_netxml_pair(edge + 1)) == "disagree"


def test_linearity_netxml_lower_edge_is_inclusive():
    edge = -int(prowl_beacons.LINEARITY_TOL_S * US)
    assert prowl_beacons.linearity_verdict(_netxml_pair(edge)) == "consistent"
    assert prowl_beacons.linearity_verdict(_netxml_pair(edge - 1)) == "disagree"


def test_linearity_netxml_uses_its_own_runs_cap_then_the_latest_earlier():
    # run 2's netxml is checked against run 2's cap (consistent there), not run 1's.
    samples = [
        cap(T0, BASE, run=1),
        cap(T0 + 1000, BASE + 1000 * US, run=2),
        nx(T0 + 1060, BASE + 1060 * US, run=2),
    ]
    assert prowl_beacons.linearity_verdict(samples) == "consistent"
    # run 3 has no cap: compare to the latest earlier cap (run 2's).
    samples3 = samples[:2] + [nx(T0 + 2000, BASE + 2000 * US, run=3)]
    assert prowl_beacons.linearity_verdict(samples3) == "consistent"
    backwards = samples[:2] + [nx(T0 + 2000, BASE + 500 * US, run=3)]
    assert prowl_beacons.linearity_verdict(backwards) == "disagree"


# --- linearity: cap run vs cap run (symmetric) ---------------------------------------


def test_linearity_cap_pair_floor_and_drift():
    floor = prowl_beacons.CAP_LINEARITY_FLOOR_S
    # Short gap: the 1 s floor governs.
    ok = [cap(T0, BASE, 1), cap(T0 + 100, BASE + int((100 + floor) * US), 2)]
    bad = [cap(T0, BASE, 1), cap(T0 + 100, BASE + int((100 + floor) * US) + 1, 2)]
    assert prowl_beacons.linearity_verdict(ok) == "consistent"
    assert prowl_beacons.linearity_verdict(bad) == "disagree"
    # Long gap: 200 ppm of a day is 17.28 s, well above the floor.
    day = 86_400
    drift = prowl_beacons.CAP_DRIFT_PPM * 1e-6 * day
    ok_long = [cap(T0, BASE, 1), cap(T0 + day, BASE + round((day - drift) * US) + 1, 2)]
    bad_long = [cap(T0, BASE, 1), cap(T0 + day, BASE + round((day - drift) * US) - 2, 2)]
    assert prowl_beacons.linearity_verdict(ok_long) == "consistent"
    assert prowl_beacons.linearity_verdict(bad_long) == "disagree"


def test_linearity_cap_reset_disagrees():
    samples = [cap(T0, 400 * 86_400 * US, 1), cap(T0 + 3_600, 30 * US, 2)]
    assert prowl_beacons.linearity_verdict(samples) == "disagree"


def test_linearity_same_as_cap_is_not_a_second_sample():
    samples = [cap(T0, BASE), nx(T0 + 60, BASE, same=True)]
    assert prowl_beacons.linearity_verdict(samples) is None
    assert prowl_beacons.linearity_verdict([cap(T0, BASE)]) is None
    assert prowl_beacons.linearity_verdict([]) is None
    state = prowl_beacons.uptime_state(True, samples, 0)
    assert (state["state"], state["samples"], state["verdict"]) == ("estimate", 1, "unverified")


# --- sibling_counts -----------------------------------------------------------------


def _reading(nic, boot, t=T0 + 500, prefix=None):
    bssid = synthetic_bssid(nic)
    if prefix is not None:
        bssid = prefix + bssid[2:]
    return (bssid, t, round((t - boot) * US))


def test_siblings_trio_window_tolerance_and_prefix():
    boot = T0 - 100 * 86_400
    trio = [_reading(0x10, boot), _reading(0x11, boot + 0.001), _reading(0x12, boot + 0.003)]
    far_mac = _reading(0x1A, boot)  # NIC distance 10 from 0x10, 8 from 0x12
    far_mac_counts = prowl_beacons.sibling_counts([*trio, _reading(0x1B, boot)])
    assert far_mac_counts[synthetic_bssid(0x1B)] == 0
    off_time = _reading(0x13, boot + 11)
    other_prefix = _reading(0x11, boot, prefix="02")
    counts = prowl_beacons.sibling_counts([*trio, off_time, other_prefix])
    assert [counts[synthetic_bssid(n)] for n in (0x10, 0x11, 0x12)] == [2, 2, 2]
    assert counts[synthetic_bssid(0x13)] == 0
    assert counts[other_prefix[0]] == 0
    # 0x1A sits 8 from 0x12 (inside W) but 10 from 0x10: it pairs with 0x12 only.
    with_far = prowl_beacons.sibling_counts([*trio, far_mac])
    assert with_far[synthetic_bssid(0x1A)] == 1
    assert with_far[synthetic_bssid(0x10)] == 2


def test_siblings_window_distance_ten_is_out():
    boot = T0 - 100 * 86_400
    counts = prowl_beacons.sibling_counts([_reading(0x10, boot), _reading(0x1A, boot)])
    assert counts == {synthetic_bssid(0x10): 0, synthetic_bssid(0x1A): 0}


def test_siblings_count_pairwise_never_close_clusters():
    boot = T0 - 100 * 86_400
    chain = [_reading(0x10, boot), _reading(0x11, boot + 6), _reading(0x12, boot + 12)]
    counts = prowl_beacons.sibling_counts(chain)
    assert [counts[synthetic_bssid(n)] for n in (0x10, 0x11, 0x12)] == [1, 2, 1]


def test_siblings_take_earliest_reading_first_then_filter_plausible():
    boot = T0 - 100 * 86_400
    a = _reading(0x10, boot)
    b = _reading(0x11, boot)
    # b's EARLIEST reading is implausible; a later plausible reading must not rescue it.
    b_early = (b[0], b[1] - 10, int(prowl_beacons.PLAUSIBLE_TSF_MAX_S * US) + 5)
    counts = prowl_beacons.sibling_counts([a, b, b_early])
    assert counts == {a[0]: 0, b[0]: 0}


# --- uptime_state precedence ----------------------------------------------------------


def test_uptime_state_signature_has_no_ie_argument():
    params = list(inspect.signature(prowl_beacons.uptime_state).parameters)
    assert params == ["parsed", "samples", "siblings_agree"]


def _check_common(state):
    assert state["state"] in prowl_beacons.UPTIME_STATES
    assert state["bound_s"] == prowl_beacons.PLAUSIBLE_TSF_MAX_S
    assert set(state) == {
        "state", "uptime_s", "samples", "verdict", "siblings_agree", "readings", "bound_s",
    }
    for r in state["readings"]:
        assert set(r) == {"source", "run", "tsf_us", "tsf_hex", "t_utc"}


def test_uptime_state_not_parsed_wins():
    s = prowl_beacons.uptime_state(False, [cap(T0, BASE)], 3)
    _check_common(s)
    assert (s["state"], s["uptime_s"], s["siblings_agree"], s["readings"]) == (
        "not_parsed", None, 0, [],
    )


def test_uptime_state_no_beacon_with_and_without_netxml():
    s = prowl_beacons.uptime_state(True, [], 0)
    _check_common(s)
    assert (s["state"], s["readings"], s["samples"]) == ("no_beacon", [], 0)
    s = prowl_beacons.uptime_state(True, [nx(T0, BASE)], 2)
    _check_common(s)
    assert s["state"] == "no_beacon"
    assert s["siblings_agree"] == 0
    assert [(r["source"], r["tsf_us"]) for r in s["readings"]] == [("netxml", BASE)]


def test_uptime_state_implausible_verdicts():
    big = int(prowl_beacons.PLAUSIBLE_TSF_MAX_S * US) * 2
    s = prowl_beacons.uptime_state(True, [cap(T0, big), nx(T0 + 60, big + 60 * US)], 4)
    _check_common(s)
    assert (s["state"], s["verdict"], s["uptime_s"], s["siblings_agree"]) == (
        "implausible", "consistent", None, 0,
    )
    assert [r["source"] for r in s["readings"]] == ["cap", "netxml"]
    s = prowl_beacons.uptime_state(True, [cap(T0, big)], 0)
    assert (s["state"], s["verdict"]) == ("implausible", None)
    s = prowl_beacons.uptime_state(True, [cap(T0, big), nx(T0 + 60, big, same=True)], 0)
    assert (s["state"], s["verdict"], s["samples"]) == ("implausible", None, 1)


def test_uptime_state_implausible_outranks_disagree():
    """An implausible first reading whose second sample DISAGREES is implausible.

    This is the row that pins the implausible > disagree order: ref-drive cannot,
    because none of its 21 implausible APs has a disagreeing second sample
    (see test_ref_no_implausible_ap_disagrees).
    """
    big = int(prowl_beacons.PLAUSIBLE_TSF_MAX_S * US) * 2
    samples = [cap(T0, big), nx(T0 + 60, big - 3_600 * US)]
    assert prowl_beacons.linearity_verdict(samples) == "disagree"
    s = prowl_beacons.uptime_state(True, samples, 0)
    assert (s["state"], s["verdict"], s["samples"]) == ("implausible", None, 2)


def test_uptime_state_disagree():
    s = prowl_beacons.uptime_state(True, [cap(T0, BASE), nx(T0 + 60, BASE - 10 * US)], 2)
    _check_common(s)
    assert (s["state"], s["verdict"], s["uptime_s"], s["siblings_agree"]) == (
        "disagree", None, None, 0,
    )
    assert [r["source"] for r in s["readings"]] == ["cap", "netxml"]


def test_uptime_state_estimates():
    s = prowl_beacons.uptime_state(True, [cap(T0, BASE)], 2)
    _check_common(s)
    assert (s["state"], s["uptime_s"], s["samples"], s["verdict"], s["siblings_agree"]) == (
        "estimate", BASE / US, 1, "unverified", 2,
    )
    assert s["readings"] == []
    s = prowl_beacons.uptime_state(True, [cap(T0, BASE), nx(T0 + 60, BASE + 60 * US)], 0)
    assert (s["state"], s["samples"], s["verdict"]) == ("estimate", 2, "consistent")


def test_uptime_state_first_cap_is_the_earliest():
    s = prowl_beacons.uptime_state(
        True, [cap(T0 + 100, BASE + 100 * US, 2), cap(T0, BASE, 1)], 0
    )
    assert (s["state"], s["uptime_s"]) == ("estimate", BASE / US)


def test_uptime_state_overflow_tsf_reads_as_hex_only():
    s = prowl_beacons.uptime_state(True, [cap(T0, 2**63 + 5)], 0)
    assert s["state"] == "implausible"
    r = s["readings"][0]
    assert (r["tsf_us"], r["tsf_hex"], r["source"], r["run"], r["t_utc"]) == (
        None, "8000000000000005", "cap", 1, T0,
    )


# --- ref-drive whole-session pipeline ----------------------------------------------------


# --- WR-03: beacon_absence_provable (per-AP not_parsed vs no_beacon) ---------------


@pytest.mark.parametrize(
    ("heard", "cap_reach", "provable"),
    [
        # Heard in run 1 only; run 1's cap complete: absence proven.
        ({1: 100.0}, {1: ("complete", 50.0), 2: ("missing", None)}, True),
        # Heard in run 2 only; run 2's cap missing / corrupt / unsupported / unreadable.
        ({2: 100.0}, {1: ("complete", 50.0), 2: ("missing", None)}, False),
        ({2: 100.0}, {1: ("complete", 50.0), 2: ("corrupt", 90.0)}, False),
        ({2: 100.0}, {1: ("complete", 50.0), 2: ("unsupported_format", None)}, False),
        ({2: 100.0}, {1: ("complete", 50.0), 2: ("unreadable", None)}, False),
        # Heard in a run with no catalogued cap at all.
        ({3: 100.0}, {1: ("complete", 50.0)}, False),
        # Truncated: read through the first sighting (inclusive) or not.
        ({2: 100.0}, {2: ("truncated", 100.0)}, True),
        ({2: 100.0}, {2: ("truncated", 99.0)}, False),
        ({2: 100.0}, {2: ("truncated", None)}, False),
        # Heard in two runs: one read-through run is enough.
        ({1: 10.0, 2: 100.0}, {1: ("missing", None), 2: ("complete", 50.0)}, True),
        # No sightings: every cap must be read through the AP's first_seen (given
        # below as 8.0), whichever run the AP came from.
        ({}, {1: ("complete", 5.0), 2: ("complete", 9.0)}, True),
        ({}, {1: ("complete", 5.0), 2: ("truncated", 9.0)}, True),
        ({}, {1: ("complete", 5.0), 2: ("truncated", 7.0)}, False),
        ({}, {1: ("complete", 5.0), 2: ("missing", None)}, False),
        ({}, {}, False),
    ],
)
def test_beacon_absence_provable(heard, cap_reach, provable):
    assert prowl_beacons.beacon_absence_provable(heard, cap_reach, 8.0) is provable


def test_beacon_absence_without_sightings_or_first_seen_needs_every_cap_complete():
    complete = {1: ("complete", 5.0)}
    truncated = {1: ("truncated", 9.0)}
    assert prowl_beacons.beacon_absence_provable({}, complete, None) is True
    assert prowl_beacons.beacon_absence_provable({}, truncated, None) is False
