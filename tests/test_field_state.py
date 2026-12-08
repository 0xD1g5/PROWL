"""Unit tests for backend.field_state (Phase 25 plan 04): three states, PMF entry, mobile rule."""

import math

import pytest

from backend import field_state as fs
from backend import posture
from engine import kismet as ek
from engine.interpolate import hav


def test_builders_shape():
    assert fs.value("required") == {"state": "value", "value": "required", "reason": None}
    assert fs.na("airodump") == {"state": "na", "value": None, "reason": "airodump"}
    assert fs.unknown("no_beacon") == {"state": "unknown", "value": None, "reason": "no_beacon"}
    assert fs.unknown("no_type")["reason"] == "no_type"
    assert fs.FIELD_STATES == ("value", "na", "unknown")


def test_builders_refuse_bad_input():
    with pytest.raises(ValueError):
        fs.na("other")
    with pytest.raises(ValueError):
        fs.unknown("made_up")
    with pytest.raises(ValueError):
        fs.value(None)


def test_not_captured_wording():
    assert fs.not_captured_text("airodump") == "n/a (not captured by airodump)"
    assert fs.not_captured_text("kismet") == "n/a (not captured by Kismet)"
    assert fs.NOT_CAPTURED_AIRODUMP == fs.not_captured_text("airodump")
    with pytest.raises(ValueError):
        fs.not_captured_text("other")


def test_markers():
    assert fs.NA_MARKER == "n/a"
    assert fs.UNKNOWN_MARKER == "unknown"


def _row(bitfield, required, supported):
    return posture._pmf_row(fs.kismet_pmf_entry(bitfield, required, supported))


@pytest.mark.parametrize(
    "bitfield,required,supported,expected",
    [
        (None, None, None, "no_beacon"),
        (1, 0, 0, "no_rsn_element"),
        (0, 0, 0, "no_rsn_element"),
        (1 << 3, 1, 1, "required"),
        (1 << 3, 0, 1, "capable"),
        (1 << 3, 0, 0, "absent"),
        (1 << 3, 1, 0, "malformed"),
        (1 << 4, 0, 1, "capable"),
        (1 << 3, True, False, "undecoded"),
        (1 << 3, 2, 0, "undecoded"),
        (1 << 3, None, None, "undecoded"),
        (1 << 3, 0, None, "undecoded"),
    ],
)
def test_kismet_pmf_entry(bitfield, required, supported, expected):
    assert _row(bitfield, required, supported) == expected


def test_pmf_state():
    for key in ("required", "capable", "absent", "malformed"):
        assert fs.pmf_state(key) == fs.value(key)
    for key in ("undecoded", "no_rsn_element", "no_beacon"):
        assert fs.pmf_state(key) == fs.unknown(key)


def test_csv_cell_never_blank():
    assert fs.csv_cell(fs.value(5), str) == "5"
    assert fs.csv_cell(fs.na("kismet"), str) == "n/a"
    assert fs.csv_cell(fs.unknown("pre_v3"), str) == "unknown"
    assert fs.csv_cell(fs.value(False), lambda v: "Yes" if v else "No") == "No"


# ---- Task 2: mobile sanity rule, span display and CSV --------------------------------

# Invented origin for the boxes below; far from any real track.
LAT0 = 38.0
LON0 = -98.0
BAD_LON = -190.0
BOX = (LAT0, LON0, LAT0, LON0)


def _box_with_span(metres):
    """A box whose south-north span is about `metres` (hav is spherical, R = 6,371,000 m)."""
    d_lat = math.degrees(metres / 6371000.0)
    return (LAT0, LON0, LAT0 + d_lat, LON0)


def test_no_box_is_no_location():
    out = fs.mobile_states(None, (LAT0, LON0), distance=hav)
    assert out == (fs.unknown("no_location"), fs.unknown("no_location"))


@pytest.mark.parametrize("box", [(0.0, 0.0, 0.0, 0.0), (0, 0, 0, 0), (0.0, 0, -0.0, 0.0)])
@pytest.mark.parametrize("peak", [None, (0.0, 0.0), (LAT0 + 0.05, LON0)])
def test_zero_box_is_no_location_not_bad_box(box, peak):
    # Review WR-01 / D-618: Kismet's 0.0 zero box on an unlocated device is "no located
    # fix", never a box that failed a consistency check.
    out = fs.mobile_states(box, peak, distance=hav)
    assert out == (fs.unknown("no_location"), fs.unknown("no_location"))


def test_a_bool_zero_is_not_a_zero_box():
    out = fs.mobile_states((False, 0.0, 0.0, 0.0), (LAT0 + 0.05, LON0), distance=hav)
    assert out == (fs.unknown("bad_box"), fs.unknown("bad_box"))


@pytest.mark.parametrize(
    "box",
    [
        (None, LON0, LAT0 + 0.1, LON0),
        (float("nan"), LON0, LAT0 + 0.1, LON0),
        (float("inf"), LON0, LAT0 + 0.1, LON0),
        (True, LON0, LAT0 + 0.1, LON0),
        (95.0, LON0, 96.0, LON0),
        (LAT0, LON0, LAT0 + 0.1, BAD_LON),
        (0, 0, LAT0 + 0.1, LON0),
        (LAT0, LON0, 0, 0),
        (LAT0 + 0.2, LON0, LAT0 + 0.1, LON0),
        (LAT0, LON0 + 1.0, LAT0 + 0.1, LON0),
    ],
)
def test_bad_box(box):
    out = fs.mobile_states(box, (LAT0 + 0.05, LON0), distance=hav)
    assert out == (fs.unknown("bad_box"), fs.unknown("bad_box"))


def test_peak_must_sit_in_the_box():
    box = (LAT0, LON0, LAT0 + 0.1, LON0 + 0.1)
    for peak in (None, (LAT0 + 1.0, LON0 + 0.05), (LAT0 + 0.05, LON0 + 10.0), (LAT0 + 0.05, None)):
        out = fs.mobile_states(box, peak, distance=hav)
        assert out == (fs.unknown("bad_box"), fs.unknown("bad_box"))
    inside = fs.mobile_states(box, (LAT0 - 5e-7, LON0 + 0.05), distance=hav)
    assert inside[0]["state"] == "value"


def test_threshold_is_strictly_greater():
    calls = []

    def stub(*args):
        calls.append(args)
        return 1000.0

    box = (LAT0, LON0, LAT0 + 0.1, LON0 + 0.1)
    mobile, span = fs.mobile_states(box, (LAT0 + 0.05, LON0 + 0.05), distance=stub)
    assert calls == [box]
    assert mobile == fs.value(False)
    assert span == fs.value(1000.0)
    assert fs.mobile_states(box, (LAT0 + 0.05, LON0 + 0.05), distance=lambda *a: 1014.0)[0] == fs.value(True)
    mobile, span = fs.mobile_states(BOX, BOX[:2], distance=hav)
    assert mobile == fs.value(False)
    assert span == fs.value(0.0)


def test_real_haversine_span():
    box = _box_with_span(1014)
    mobile, span = fs.mobile_states(box, (LAT0, LON0), distance=hav)
    assert mobile == fs.value(True)
    assert 1013 < span["value"] < 1015


@pytest.mark.parametrize(
    "m,text",
    [
        (0, "0 m"),
        (174.9, "174 m"),
        (923.7, "923 m"),
        (1000.0, "1,000 m"),
        (1000.04, "1.1 km"),
        (1014, "1.1 km"),
        (3200, "3.2 km"),
        (53685, "53.7 km"),
    ],
)
def test_span_text(m, text):
    assert fs.span_text(m) == text


@pytest.mark.parametrize("m,text", [(923.7, "923"), (1000.0, "1000"), (1000.04, "1001"), (53685.2, "53686")])
def test_span_csv(m, text):
    assert fs.span_csv(m) == text


def test_valid_position_agrees_with_engine():
    grid = [-91, -90, -89.5, -1, 0, 1, 89.5, 90, 91]
    lons = [-181, -180, -90, 0, 90, 180, 181]
    for lat in grid:
        for lon in lons:
            assert fs._valid_position(lat, lon) == ek.valid_position(lat, lon)
    for bad in (None, True, float("nan"), float("inf"), "1", 2**70):
        assert fs._valid_position(bad, 1.0) == ek.valid_position(bad, 1.0)
        assert fs._valid_position(1.0, bad) == ek.valid_position(1.0, bad)
