"""Plan 26-02 task 1: the pure native-vs-track cross-check rules (XCK-01, XCK-03, XCK-04).

A synthetic due-east track at 10 m/s proves the spatial residual and the clock offset
are two separate figures: shifting the peak time moves only the offset, shifting the
peak position moves only the residual. No MAC, ESSID or coordinate of a real capture.
"""

import math

import pytest

from backend import crosscheck as xc
from engine.interpolate import hav
from tests.conftest import KISMET_SYNTH_T0, SYNTHETIC_LAT, SYNTHETIC_LON, kismet_mac

T0 = KISMET_SYNTH_T0


def _deg_per_metre():
    """(north, east) degrees per metre, derived from hav itself (no second haversine)."""
    n = 1e-4 / hav(SYNTHETIC_LAT, SYNTHETIC_LON, SYNTHETIC_LAT + 1e-4, SYNTHETIC_LON)
    e = 1e-4 / hav(SYNTHETIC_LAT, SYNTHETIC_LON, SYNTHETIC_LAT, SYNTHETIC_LON + 1e-4)
    return n, e


DPM_N, DPM_E = _deg_per_metre()


def _track(count=120, speed=10.0, skip=()):
    fixes = []
    for k in range(count):
        if k in skip:
            continue
        fixes.append((T0 + k, SYNTHETIC_LAT, SYNTHETIC_LON + 10.0 * k * DPM_E, speed))
    return [f[0] for f in fixes], fixes


def _peak(k=60, north_m=0.0):
    return SYNTHETIC_LAT + north_m * DPM_N, SYNTHETIC_LON + 10.0 * k * DPM_E


def _check(peak_lat, peak_lon, peak_t, *, has_track=True, track=None):
    ts, fixes = track if track is not None else _track()
    return xc.check_device(ts, fixes, peak_lat, peak_lon, peak_t, has_track)


def test_residual_and_offset_are_separate_figures():
    lat, lon = _peak(60, 20.0)
    base = _check(lat, lon, T0 + 58)
    assert base["status"] == "tested"
    assert base["residual_m"] == pytest.approx(20.0, abs=0.05)
    assert base["offset_s"] == pytest.approx(2.0, abs=1e-9)

    shifted_t = _check(lat, lon, T0 + 63)
    assert shifted_t["offset_s"] == pytest.approx(base["offset_s"] - 5.0, abs=1e-9)
    assert shifted_t["residual_m"] == base["residual_m"]

    on_track = _check(*_peak(60, 0.0), T0 + 58)
    assert on_track["residual_m"] < 0.01
    assert on_track["offset_s"] == pytest.approx(base["offset_s"], abs=1e-9)


def test_status_vocabulary_matches_the_ddl_words():
    assert xc.STATUSES == (
        "tested",
        "no_fix",
        "no_fix_time",
        "no_track_near",
        "outside_track_window",
        "no_route",
    )


def test_status_precedence():
    lat, lon = _peak()
    assert _check(None, None, T0 + 10, has_track=False)["status"] == "no_fix"
    assert _check(None, lon, T0 + 10)["status"] == "no_fix"
    assert _check(float("nan"), lon, T0 + 10)["status"] == "no_fix"
    assert _check(lat, float("inf"), T0 + 10)["status"] == "no_fix"
    assert _check(lat, lon, T0 + 10, has_track=False)["status"] == "no_route"
    assert _check(lat, lon, None)["status"] == "no_fix_time"
    assert _check(lat, lon, float("nan"))["status"] == "no_fix_time"
    assert _check(lat, lon, T0 + 119 + 45)["status"] == "outside_track_window"
    assert _check(lat, lon, T0 - 45)["status"] == "outside_track_window"
    gapped = _track(skip=range(30, 100))  # fixes 0..29 and 100..119, a 71 s hole
    assert _check(lat, lon, T0 + 65, track=gapped)["status"] == "no_track_near"
    assert _check(lat, lon, T0 + 60)["status"] == "tested"


def test_no_fix_wins_even_without_a_route():
    assert _check(None, None, None, has_track=False)["status"] == "no_fix"


def test_untested_rows_carry_no_measurement():
    row = _check(*_peak(), None)
    assert row["residual_m"] is None and row["offset_s"] is None


def test_offset_sample_needs_the_speed_floor():
    slow = _track(speed=2.9)
    lat, lon = _peak(60, 5.0)
    row = _check(lat, lon, T0 + 58, track=slow)
    assert row["status"] == "tested" and row["residual_m"] is not None
    rows = [{**row, "subject_kind": "ap", "mac": kismet_mac(1)}]
    assert xc.summarise(rows)["ap_offset_n"] == 0
    fast = _check(lat, lon, T0 + 58)
    rows = [{**fast, "subject_kind": "ap", "mac": kismet_mac(1)}]
    assert xc.summarise(rows)["ap_offset_n"] == 1


def test_time_join_within_two_seconds_only():
    lat, lon = _peak(60, 3.0)
    near = _check(lat, lon, T0 + 60.4)
    assert near["timejoin_dt_s"] == pytest.approx(0.4, abs=1e-6)
    assert near["timejoin_m"] == pytest.approx(3.0, abs=0.05)
    gapped = _track(skip=range(50, 70))
    far = _check(lat, lon, T0 + 60, track=gapped)
    assert far["timejoin_dt_s"] is None and far["timejoin_m"] is None


def test_pct_helper():
    assert xc._pct([], 50) is None
    assert xc._pct([7.0], 95) == 7.0
    xs = [float(i) for i in range(1, 101)]
    assert xc._pct(xs, 50) == pytest.approx(50.5)
    assert xc._pct(xs, 5) == pytest.approx(5.95)
    assert xc._pct(xs, 95) == pytest.approx(95.05)


def _row(i, residual, offset=1.0, kind="ap", status="tested", mac=None, speed=10.0):
    return {
        "mac": mac or kismet_mac(i),
        "subject_kind": kind,
        "status": status,
        "residual_m": residual,
        "offset_s": offset,
        "track_speed_ms": speed,
        "timejoin_dt_s": None,
        "timejoin_m": None,
    }


def test_summarise_excludes_placeholder_macs_and_counts_statuses():
    rows = [_row(i, 0.5) for i in range(1, 6)]
    rows.append(_row(0, 900.0, mac="00:00:00:00:00:00"))
    rows.append(_row(0, 900.0, mac="FF:FF:FF:FF:FF:FF".lower()))
    rows.append(_row(7, None, None, status="no_fix"))
    rows.append(_row(8, None, None, status="no_route"))
    rows.append(_row(9, None, None, status="no_fix_time"))
    rows.append(_row(10, None, None, status="no_track_near"))
    rows.append(_row(11, None, None, status="outside_track_window"))
    rows.append(_row(20, 4.0, 2.0, kind="client"))
    rows.append(_row(21, None, None, kind="client", status="no_fix"))
    rows.append(_row(22, None, None, kind="client", status="no_track_near"))
    s = xc.summarise(rows)
    assert s["ap_tested"] == 5
    assert s["ap_residual_max_m"] == 0.5
    assert (s["ap_no_fix"], s["ap_no_route"], s["ap_no_fix_time"]) == (1, 1, 1)
    assert (s["ap_no_track_near"], s["ap_outside_window"]) == (1, 1)
    assert s["ap_offset_n"] == 5 and s["ap_offset_p50_s"] == 1.0
    assert (s["client_tested"], s["client_no_fix"], s["client_untested_other"]) == (
        1,
        1,
        1,
    )
    assert s["client_residual_p50_m"] == 4.0 and s["client_offset_p50_s"] == 2.0
    assert (s["method_version"], s["window_s"]) == (1, 30.0)
    assert (s["speed_floor_ms"], s["join_s"]) == (3.0, 2.0)


def test_summarise_empty_population():
    s = xc.summarise([])
    assert s["ap_tested"] == 0
    assert s["ap_residual_p95_m"] is None and s["ap_offset_p50_s"] is None
    assert s["ap_offset_n"] == 0 and s["ap_offset_at_edge"] == 0


def test_offset_at_edge_counts_clamped_offsets():
    edge = 29.5
    rows = [
        _row(1, 1.0, offset=-edge),
        _row(2, 1.0, offset=29.0),
        _row(3, 1.0, offset=3.0),
    ]
    assert xc.summarise(rows)["ap_offset_at_edge"] == 2


@pytest.mark.parametrize(
    "tested, p95, expect",
    [
        (0, None, "too_few"),
        (29, 0.1, "too_few"),
        (30, 0.1, "agrees"),
        (30, 1.0, "agrees"),
        (30, 1.0001, "partly"),
        (30, 10.0, "partly"),
        (30, 10.0001, "disagrees"),
    ],
)
def test_verdict(tested, p95, expect):
    assert xc.verdict({"ap_tested": tested, "ap_residual_p95_m": p95}) == expect


@pytest.mark.parametrize(
    "status, residual, summary, expect",
    [
        ("tested", 0.061, None, (1, "tested")),
        ("tested", 13.2, None, (13.2, "tested")),
        (
            "no_route",
            None,
            {"ap_tested": 50, "ap_residual_p95_m": 5.0},
            (1, "floor_no_route"),
        ),
        (
            "no_track_near",
            None,
            {"ap_tested": 5, "ap_residual_p95_m": 0.4},
            (1, "session_p95"),
        ),
        (
            "no_track_near",
            None,
            {"ap_tested": 5, "ap_residual_p95_m": 3.7},
            (3.7, "session_p95"),
        ),
        (
            "no_fix_time",
            None,
            {"ap_tested": 0, "ap_residual_p95_m": None},
            (1, "floor_untested"),
        ),
        ("outside_track_window", None, None, (1, "floor_untested")),
        ("no_fix", None, {"ap_tested": 50, "ap_residual_p95_m": 5.0}, (None, None)),
    ],
)
def test_native_radius(status, residual, summary, expect):
    assert xc.native_radius(status, residual, summary) == expect


def test_is_outlier_boundary():
    assert xc.is_outlier({"status": "tested", "residual_m": 10.01})
    assert not xc.is_outlier({"status": "tested", "residual_m": 10.0})
    assert not xc.is_outlier({"status": "no_track_near", "residual_m": 50.0})
    assert not xc.is_outlier({"status": "tested", "residual_m": None})


def test_offset_too_large():
    assert not xc.offset_too_large({"ap_offset_n": 0, "ap_offset_p50_s": None})
    assert xc.offset_too_large({"ap_offset_n": 9, "ap_offset_p50_s": -29.57})
    assert not xc.offset_too_large({"ap_offset_n": 9, "ap_offset_p50_s": 2.04})


def test_constants_are_the_locked_values():
    assert (xc.FLOOR_M, xc.OUTLIER_M, xc.AGREES_P95_M, xc.PARTLY_P95_M) == (
        1,
        10,
        1,
        10,
    )
    assert (xc.MIN_TESTED, xc.WINDOW_S, xc.SPEED_FLOOR_MS, xc.JOIN_S) == (
        30,
        30.0,
        3.0,
        2.0,
    )
    assert (xc.METHOD_VERSION, xc.CROSSCHECK_SCHEMA_VERSION) == (1, 1)
    assert math.isfinite(xc.WINDOW_S)
