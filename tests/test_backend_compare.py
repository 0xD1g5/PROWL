"""Unit tests for backend.compare: coverage geometry, capture bands, drive ordering (Phase 18).

Everything is constructed from plain floats; no capture identifier appears here.
"""

import math
import sys

import pytest

sys.path.insert(0, "tests")
import compare_oracle

from backend import compare, field_state
from backend.compare import (
    CompareRefusal,
    Coverage,
    _dist_point_segment,
    order_drives,
    parse_capture_bands,
)

LAT0 = 42.0
LON0 = -78.0
KX = 111320.0 * math.cos(math.radians(LAT0))


def _east(m, north=0.0):
    """A (lat, lon) offset by metres from the origin."""
    return (LAT0 + north / 111320.0, LON0 + m / KX)


def _fix(t, east_m, north_m=0.0):
    lat, lon = _east(east_m, north_m)
    return (float(t), lat, lon)


# --- point to segment ------------------------------------------------------------------


def test_coverage_point_segment_distances():
    a, b = (0.0, 0.0), (10.0, 0.0)
    assert _dist_point_segment((5.0, 3.0), a, b) == pytest.approx(3.0, abs=1e-6)
    assert _dist_point_segment((-3.0, 4.0), a, b) == pytest.approx(5.0, abs=1e-6)
    assert _dist_point_segment((13.0, 4.0), a, b) == pytest.approx(5.0, abs=1e-6)
    assert _dist_point_segment((3.0, 4.0), a, a) == pytest.approx(5.0, abs=1e-6)


# --- the two driven-segment arms -------------------------------------------------------


def test_coverage_gap_arm_uses_gps_gap_not_five_seconds():
    mid = _east(50.0)
    driven = Coverage([_fix(0, 0), _fix(3, 100)], 40.0)
    assert driven.reason(*mid) == "covered"
    hole = Coverage([_fix(0, 0), _fix(4, 100)], 40.0)
    assert hole.reason(*mid) == "track_gap"


def test_coverage_speed_arm_makes_a_jump_a_hole():
    mid = _east(1000.0)
    jump = Coverage([_fix(0, 0), _fix(1, 2000)], 50.0)
    assert jump.reason(*mid) == "track_gap"
    slow_gap = Coverage([_fix(0, 0), _fix(60, 2000)], 50.0)
    assert slow_gap.reason(*mid) == "track_gap"
    # about 79.9 mph over 2 s is under the cap, so it is driven
    ok = Coverage([_fix(0, 0), _fix(2, 71.5)], 10.0)
    assert ok.reason(*_east(35.0)) == "covered"


def _glitch_track():
    """Driven eastward at 10 m/s with one fix 1 s apart about 5 km north (a GPS glitch)."""
    return [
        _fix(-2, -20),
        _fix(-1, -10),
        _fix(0, 0),
        _fix(1, 0, 5000.0),
        _fix(2, 10),
        _fix(3, 20),
    ]


def test_coverage_speed_glitch_fix_does_not_cover():
    """D-450: a fix the speed cap rejects on both sides covers nothing (review CR-01)."""
    cov = Coverage(_glitch_track(), 50.0)
    at_glitch = cov.reason(*_east(0.0, 5000.0))
    assert at_glitch != "covered"
    assert at_glitch in ("track_gap", "out_of_radius")
    # Beside the glitch, off its chords, nothing was driven either.
    assert cov.reason(*_east(200.0, 5000.0)) == "out_of_radius"
    # The real driving either side of the glitch still covers.
    assert cov.reason(*_east(-15.0)) == "covered"
    assert cov.reason(*_east(15.0)) == "covered"
    assert compare_oracle.naive_reason(_glitch_track(), 50.0, *_east(0.0, 5000.0)) == (
        at_glitch
    )


def test_coverage_time_isolated_fix_does_not_cover():
    """D-450: a lone fix with no driven neighbour is not drawn, so it is not coverage."""
    lone = [_fix(0, 0), _fix(1, 10), _fix(500, 5000), _fix(1000, 9000), _fix(1001, 9010)]
    cov = Coverage(lone, 50.0)
    assert cov.reason(*_east(5000.0)) == "track_gap"
    assert cov.reason(*_east(5000.0, 100.0)) == "out_of_radius"
    assert compare_oracle.naive_reason(lone, 50.0, *_east(5000.0)) == "track_gap"
    single = Coverage([_fix(0, 0)], 50.0)
    assert single.reason(*_east(0.0)) == "out_of_radius"
    assert compare_oracle.naive_reason([_fix(0, 0)], 50.0, *_east(0.0)) == (
        "out_of_radius"
    )


def test_coverage_driven_segment_endpoints_cover():
    cov = Coverage([_fix(0, 0), _fix(1, 10)], 50.0)
    for east in map(float, (0, 10, -49, 59)):
        assert cov.reason(*_east(east)) == "covered", east
    assert cov.reason(*_east(-60.0)) == "out_of_radius"
    assert cov.reason(*_east(70.0)) == "out_of_radius"


def test_classify_glitch_is_never_gone_evidence():
    """A baseline AP at a comparison drive's glitch fix is not re-surveyed, never gone."""
    glitch = [_fix(t, 0) for t in range(-5, 0)] + [_fix(0, 0, 5000.0)] + [
        _fix(t, 0) for t in range(1, 6)
    ]
    sessions, fixes = _world(extra_fixes={2: glitch, 3: glitch})
    b = _bssid()
    lat, lon = _east(0.0, 5000.0)
    row = _one(_run(sessions, fixes, [_row(1, b, est_lat=lat, est_lon=lon)]), b)
    assert row["status"] == "not_re_surveyed"
    assert row["gone_evidence"] == []
    assert row["coverage"]["reason"] in ("track_gap", "out_of_radius")


def test_coverage_far_outlier_gap_is_bounded():
    """WR-03: a jump to a far GPS outlier never registers its bounding box in the grid."""
    from backend.limits import COMPARE_HOLE_GRID_MAX_M

    radius = 50.0
    far = 1_000_000.0  # about 1,000 km east and north: a diagonal chord
    track = [
        _fix(0, 0),
        _fix(1, 10),
        _fix(2, 20),
        _fix(3, far, far),
        _fix(400, 30),
        _fix(401, 40),
    ]
    cov = Coverage(track, radius)
    # The bounding-box insert would register (2 * far / R) ** 2, about 1.6e9, cells.
    registered = sum(len(v) for v in cov._hole.values())
    hole_chords = 3
    assert registered <= hole_chords * 25 * (COMPARE_HOLE_GRID_MAX_M / radius + 2)
    assert len(cov._hole_long) == 2  # out to the outlier and back
    # Semantics are unchanged: a point on the long chord is still a track gap.
    mid = _east(far / 2, far / 2)
    assert cov.reason(*mid) == "track_gap"
    assert cov.reason(*_east(far / 2, far / 2 + 500.0)) == "out_of_radius"
    assert cov.reason(*_east(15.0)) == "covered"
    # A chord under the bound is gridded along its line only, and still exact.
    mid_track = [_fix(0, 0), _fix(1, 10), _fix(100, 20_000, 20_000), _fix(101, 20_010, 20_000)]
    cov = Coverage(mid_track, radius)
    assert cov._hole_long == []
    assert sum(len(v) for v in cov._hole.values()) <= 25 * (40_000 / radius + 2)
    for k in (0.1, 0.5, 0.9):
        p = _east(20 + k * 19_980, k * 20_000)
        assert cov.reason(*p) == "track_gap"
        assert compare_oracle.naive_reason(mid_track, radius, *p) == "track_gap"


def test_coverage_no_track():
    assert Coverage([_fix(0, 0)], 50.0, has_track=False).reason(*_east(0)) == "no_track"
    assert Coverage([], 50.0).reason(*_east(0)) == "no_track"


def test_coverage_out_of_radius():
    cov = Coverage([_fix(0, 0), _fix(1, 30)], 50.0)
    assert cov.reason(*_east(0, 500.0)) == "out_of_radius"


def test_coverage_boundary_projection_margin():
    cov = Coverage([_fix(0, 0, -5.0), _fix(1, 0, 5.0)], 100.0)
    assert cov.reason(*_east(99.5)) == "covered"
    assert cov.reason(*_east(100.5)) == "out_of_radius"


# --- grid equals naive -----------------------------------------------------------------


# --- capture bands ---------------------------------------------------------------------


def test_band_parse_vocabulary():
    assert parse_capture_bands("abg") == frozenset({"2.4", "5"})
    assert parse_capture_bands("bg") == frozenset({"2.4"})
    assert parse_capture_bands("a") == frozenset({"5"})
    assert parse_capture_bands("bga") == parse_capture_bands("abg")


@pytest.mark.parametrize("text", [None, "", "ABG", "abgn", "x"])
def test_band_parse_doubt_is_empty(text):
    assert parse_capture_bands(text) == frozenset()


# --- ordering --------------------------------------------------------------------------


def _s(key, start, label=None):
    return {"session_key": key, "start_utc": start, "label": label or key, "id": 0}


def test_order_by_start_not_id():
    a = dict(_s("k-a", "2026-01-03T00:00:00"), id=1)
    b = dict(_s("k-b", "2026-01-01T00:00:00"), id=2)
    c = dict(_s("k-c", "2026-01-02T00:00:00"), id=3)
    # naive timestamps are refused, so give each an explicit offset
    for s in (a, b, c):
        s["start_utc"] += "+00:00"
    assert [s["session_key"] for s in order_drives([a, b, c])] == ["k-b", "k-c", "k-a"]


def test_order_tie_break_session_key():
    t = "2026-01-01T00:00:00+00:00"
    out = order_drives([_s("k-z", t), _s("k-a", t)])
    assert [s["session_key"] for s in out] == ["k-a", "k-z"]


def test_order_not_by_text():
    late_text = _s("k-1", "2026-01-01T05:00:00+05:00")  # 00:00 UTC, text sorts later
    early_text = _s("k-2", "2026-01-01T01:00:00+00:00")
    assert [s["session_key"] for s in order_drives([early_text, late_text])] == [
        "k-1",
        "k-2",
    ]


@pytest.mark.parametrize("start", [None, "not a time", "2026-01-01T00:00:00"])
def test_order_null_start_refused(start):
    with pytest.raises(CompareRefusal) as exc:
        order_drives(
            [_s("k-a", "2026-01-01T00:00:00+00:00"), _s("k-b", start, "Drive B")]
        )
    assert exc.value.operand == "scope"
    assert "Drive B" in exc.value.message


def test_order_baseline_default_is_earliest():
    out = order_drives(
        [_s("k-b", "2026-01-02T00:00:00+00:00"), _s("k-a", "2026-01-01T00:00:00+00:00")]
    )
    assert out[0]["session_key"] == "k-a"
    ok = order_drives(
        [_s("k-b", "2026-01-02T00:00:00Z"), _s("k-a", "2026-01-01T00:00:00Z")], "k-a"
    )
    assert ok[0]["session_key"] == "k-a"


def test_order_baseline_not_earliest_names_earlier_drive():
    with pytest.raises(CompareRefusal) as exc:
        order_drives(
            [
                _s("k-a", "2026-01-01T00:00:00+00:00", "First drive"),
                _s("k-b", "2026-01-02T00:00:00+00:00"),
            ],
            "k-b",
        )
    assert exc.value.operand == "baseline"
    assert "First drive" in exc.value.message


def test_order_baseline_unknown_does_not_echo_key():
    with pytest.raises(CompareRefusal) as exc:
        order_drives([_s("k-a", "2026-01-01T00:00:00+00:00")], "secret-key-xyz")
    assert exc.value.operand == "baseline"
    assert "secret-key-xyz" not in exc.value.message


def test_order_label_is_escaped_in_refusal():
    rlo = chr(0x202E)
    with pytest.raises(CompareRefusal) as exc:
        order_drives([_s("k-a", None, "bad" + rlo + "name")])
    assert rlo not in exc.value.message
    assert "\\u202e" in exc.value.message


# --- classification over a synthetic world (Phase 18-05) -------------------------------

_COUNTER = [0]


def _bssid():
    """A fresh runtime-built identifier; never a typed literal."""
    _COUNTER[0] += 1
    n = _COUNTER[0]
    return ":".join(f"{x:02X}" for x in (2, 0, 0, 0, n >> 8, n & 255))


def _line(north_m=0.0, length=1000, step=10, t0=0):
    """1 s fixes eastward at 10 m/s along a line ``north_m`` north of the origin."""
    return [_fix(t0 + i, i * step, north_m) for i in range(length // step + 1)]


def _sess(sid, key, start, **kw):
    s = {
        "id": sid,
        "session_key": key,
        "name": key,
        "label": key,
        "start_utc": start,
        "has_track": 1,
        "band": "abg",
        "interface": "wlan1",
        "driver": "drv",
        "dwell_ms": 200,
        "collector": "col",
    }
    s.update(kw)
    return s


def _row(sid, bssid, **kw):
    lat, lon = _east(500.0)
    r = {
        "session_id": sid,
        "bssid": bssid,
        "essid": "net",
        "hidden": 0,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -50,
        "est_lat": lat,
        "est_lon": lon,
        "est_method": "strongest_sighting",
        "is_self": False,
        "locally_admin": False,
        "err_m": None,
        "ambiguous": False,
        # D-626: the three-state collector fields a presence row now carries.
        "pmf": field_state.pmf_state("capable"),
        "mobile": field_state.na("airodump"),
        "span_m": field_state.na("airodump"),
    }
    r.update(kw)
    return r


def _meta(sid, start="2026-01-01T12:00:00+00:00"):
    return {sid: ["col-20260101-080000.meta"]}


def _world(extra_fixes=None, **sess_over):
    """Three drives; drive 1 baseline. Every drive drives the line unless overridden."""
    sessions = [
        _sess(1, "a", "2026-01-01T12:00:00+00:00", **sess_over.get("a", {})),
        _sess(2, "b", "2026-01-02T12:00:00+00:00", **sess_over.get("b", {})),
        _sess(3, "c", "2026-01-03T12:00:00+00:00", **sess_over.get("c", {})),
    ]
    fixes = {1: _line(), 2: _line(), 3: _line()}
    fixes.update(extra_fixes or {})
    return sessions, fixes


def _run(sessions, fixes, presence, **kw):
    meta = {}
    for s in sessions:
        meta.update(_meta(s["id"]))
    kw.setdefault("radius_m", 150)
    return compare.classify(sessions, presence, fixes, kw.pop("meta", meta), **kw)


def _one(result, bssid):
    return next(r for r in result["rows"] if r["bssid"] == bssid)


def test_classify_persisting():
    sessions, fixes = _world()
    b = _bssid()
    out = _run(sessions, fixes, [_row(1, b), _row(2, b)])
    row = _one(out, b)
    assert row["status"] == "persisting"
    assert row["security_from"] is None and row["security_to"] is None
    assert row["coverage"] is None


def test_classify_changed_uses_latest_comparison_drive():
    sessions, fixes = _world()
    b, m = _bssid(), _bssid()
    out = _run(
        sessions,
        fixes,
        [
            _row(1, b),
            _row(2, b, security_class="open"),
            _row(3, b),
            _row(1, m),
            _row(2, m),
            _row(3, m, security_class="wep"),
        ],
    )
    assert _one(out, b)["status"] == "persisting"
    row = _one(out, m)
    assert row["status"] == "changed"
    assert (row["security_from"], row["security_to"]) == ("wpa2", "wep")


def test_classify_changed_shows_latest_security_class():
    """D-452: a track-tier baseline must not put the pre-change class on a changed row."""
    sessions, fixes = _world()
    b = _bssid()
    lat_i, lon_i = _east(200.0)
    out = _run(
        sessions,
        fixes,
        [
            _row(1, b, security_class="wep"),
            _row(
                2,
                b,
                security_class="wpa2",
                est_lat=lat_i,
                est_lon=lon_i,
                est_method="strongest_interp",
                err_m=5.0,
            ),
        ],
    )
    row = _one(out, b)
    assert row["status"] == "changed"
    assert row["observation"]["session_key"] == "a"  # track tier still places it
    assert (row["security_from"], row["security_to"]) == ("wep", "wpa2")
    assert row["security_class"] == row["security_to"] == "wpa2"


@pytest.mark.parametrize(
    "before, after",
    [("unknown", "wpa2"), ("wpa2", "unknown"), (None, "wep"), ("open", None)],
)
def test_classify_unknown_security_is_never_changed(before, after):
    """D-451: an unknown class on either side gives persisting, flagged in varies."""
    sessions, fixes = _world()
    b = _bssid()
    out = _run(
        sessions,
        fixes,
        [_row(1, b, security_class=before), _row(2, b, security_class=after)],
    )
    row = _one(out, b)
    assert row["status"] == "persisting"
    assert row["varies"] == ["security_class"]
    assert row["security_from"] is None and row["security_to"] is None
    assert out["headline"]["changed"]["count"] == 0


def test_classify_unknown_both_sides_is_plain_persisting():
    sessions, fixes = _world()
    b = _bssid()
    out = _run(
        sessions,
        fixes,
        [_row(1, b, security_class="unknown"), _row(2, b, security_class="unknown")],
    )
    row = _one(out, b)
    assert row["status"] == "persisting" and row["varies"] == []


def test_classify_gone_covered():
    sessions, fixes = _world(extra_fixes={3: _line(north_m=2000)})
    b = _bssid()
    out = _run(sessions, fixes, [_row(1, b)])
    row = _one(out, b)
    assert row["status"] == "gone"
    assert row["coverage"]["reason"] == "covered"
    assert row["gone_evidence"] == ["b"]
    assert row["coverage"]["by_session"] == {"b": "covered", "c": "out_of_radius"}


def test_classify_nrs_out_of_radius():
    sessions, fixes = _world(
        extra_fixes={2: _line(north_m=2000), 3: _line(north_m=3000)}
    )
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b)]), b)
    assert row["status"] == "not_re_surveyed"
    assert row["coverage"]["reason"] == "out_of_radius"
    assert row["gone_evidence"] == []


def test_classify_nrs_track_gap():
    gap = [_fix(0, 0), _fix(1, 100), _fix(30, 900), _fix(31, 1000)]
    sessions, fixes = _world(extra_fixes={2: gap, 3: gap})
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b)]), b)
    assert row["status"] == "not_re_surveyed"
    assert row["coverage"]["reason"] == "track_gap"


def test_classify_nrs_no_track():
    sessions, fixes = _world(b={"has_track": 0}, c={"has_track": 0})
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b)]), b)
    assert row["status"] == "not_re_surveyed"
    assert row["coverage"]["reason"] == "no_track"


def test_classify_band_not_captured():
    sessions, fixes = _world(b={"band": "bg"}, c={"band": "bg"})
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["status"] == "not_re_surveyed"
    assert row["coverage"]["reason"] == "band_not_captured"
    sessions, fixes = _world(b={"band": None}, c={"band": None})
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["coverage"]["reason"] == "band_not_captured"


def test_classify_band_precedence():
    gap = [_fix(0, 0), _fix(1, 100), _fix(30, 900), _fix(31, 1000)]
    sessions, fixes = _world(extra_fixes={3: gap}, b={"band": "bg"})
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["coverage"]["reason"] == "band_not_captured"
    assert row["coverage"]["by_session"] == {"b": "band_not_captured", "c": "track_gap"}


def test_classify_ap_level():
    sessions, fixes = _world()
    nil, amb, bad, ok, unk = (_bssid() for _ in range(5))
    presence = [
        _row(1, nil, est_lat=None, est_lon=None, est_method=None),
        _row(1, amb, ambiguous=True),
        _row(1, bad, est_method="strongest_interp", err_m=151.0),
        _row(1, ok, est_method="strongest_interp", err_m=150.0),
        _row(1, unk, band="unknown"),
    ]
    out = _run(sessions, fixes, presence)
    assert _one(out, nil)["coverage"]["reason"] == "no_position"
    assert _one(out, amb)["coverage"]["reason"] == "no_position"
    assert _one(out, bad)["coverage"]["reason"] == "position_uncertain"
    assert _one(out, ok)["coverage"]["reason"] == "covered"
    assert _one(out, ok)["status"] == "gone"
    assert _one(out, unk)["coverage"]["reason"] == "band_unknown"
    for b in (nil, amb, bad, unk):
        assert _one(out, b)["status"] == "not_re_surveyed"


def test_classify_new_and_first_observed():
    sessions, fixes = _world(extra_fixes={1: _line(north_m=2000)})
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(2, b)]), b)
    assert row["status"] == "first_observed"
    assert row["coverage"]["reason"] == "out_of_radius"
    assert row["new_evidence"] == []
    sessions, fixes = _world()
    row = _one(_run(sessions, fixes, [_row(2, b)]), b)
    assert row["status"] == "new"
    assert row["new_evidence"] == ["a"]
    sessions, fixes = _world(a={"has_track": 0})
    row = _one(_run(sessions, fixes, [_row(2, b)]), b)
    assert row["status"] == "first_observed"
    assert row["coverage"]["reason"] == "no_track"


def test_classify_observation_rule():
    sessions, fixes = _world()
    b = _bssid()
    lat_t, lon_t = _east(100.0)
    lat_i, lon_i = _east(200.0)
    lat_t2, lon_t2 = _east(300.0)
    out = _run(
        sessions,
        fixes,
        [
            _row(2, b, est_lat=lat_t, est_lon=lon_t),
            _row(
                3,
                b,
                est_lat=lat_i,
                est_lon=lon_i,
                est_method="strongest_interp",
                err_m=5.0,
            ),
        ],
    )
    assert _one(out, b)["observation"]["session_key"] == "b"
    out = _run(
        sessions,
        fixes,
        [
            _row(2, b, est_lat=lat_t, est_lon=lon_t),
            _row(3, b, est_lat=lat_t2, est_lon=lon_t2),
        ],
    )
    assert _one(out, b)["observation"]["session_key"] == "c"
    # equal start_utc: the later position in drive order (session_key) wins
    tied = [
        _sess(2, "b", "2026-01-02T12:00:00+00:00"),
        _sess(3, "c", "2026-01-02T12:00:00+00:00"),
    ]
    tied.insert(0, _sess(1, "a", "2026-01-01T12:00:00+00:00"))
    out = _run(
        tied,
        fixes,
        [
            _row(2, b, est_lat=lat_t, est_lon=lon_t),
            _row(3, b, est_lat=lat_t2, est_lon=lon_t2),
        ],
    )
    assert _one(out, b)["observation"]["session_key"] == "c"
    # gone: the baseline estimate
    g = _bssid()
    out = _run(sessions, fixes, [_row(1, g, est_lat=lat_t, est_lon=lon_t)])
    obs = _one(out, g)["observation"]
    assert (obs["session_key"], obs["est_lat"]) == ("a", lat_t)


def test_classify_observation_fallthrough():
    sessions, fixes = _world()
    b = _bssid()
    lat, lon = _east(250.0)
    out = _run(
        sessions,
        fixes,
        [_row(2, b, est_lat=lat, est_lon=lon), _row(3, b, ambiguous=True)],
    )
    assert _one(out, b)["observation"]["session_key"] == "b"
    n = _bssid()
    out = _run(
        sessions,
        fixes,
        [
            _row(2, n, ambiguous=True),
            _row(3, n, est_lat=None, est_lon=None, est_method=None),
        ],
    )
    row = _one(out, n)
    assert row["observation"] is None
    assert row["status"] == "first_observed"
    assert row["coverage"]["reason"] == "no_position"


def test_classify_never_averaged():
    sessions, fixes = _world()
    b = _bssid()
    p2 = _row(2, b, est_lat=_east(111.0)[0], est_lon=_east(111.0)[1])
    p3 = _row(3, b, est_lat=_east(777.0)[0], est_lon=_east(777.0)[1])
    obs = _one(_run(sessions, fixes, [p2, p3]), b)["observation"]
    assert (obs["est_lat"], obs["est_lon"]) in {
        (p2["est_lat"], p2["est_lon"]),
        (p3["est_lat"], p3["est_lon"]),
    }


def test_classify_varies():
    sessions, fixes = _world()
    a, h, e, s = (_bssid() for _ in range(4))
    presence = [
        _row(1, a),
        _row(2, a, channel=11),
        _row(1, h, essid="", hidden=1),
        _row(2, h, essid="shown"),
        _row(1, e, essid="one"),
        _row(2, e, essid="two"),
        _row(1, s),
        _row(2, s, channel=11),
    ]
    out = _run(sessions, fixes, presence)
    assert _one(out, a)["varies"] == ["channel"]
    assert _one(out, h)["varies"] == []
    assert _one(out, e)["varies"] == ["essid"]
    assert _one(out, s)["status"] == "persisting"


def test_classify_seen_in_order():
    sessions = [
        _sess(9, "late", "2026-01-05T12:00:00+00:00"),
        _sess(2, "early", "2026-01-01T12:00:00+00:00"),
    ]
    fixes = {9: _line(), 2: _line()}
    b = _bssid()
    out = _run(sessions, fixes, [_row(9, b), _row(2, b)])
    assert _one(out, b)["seen_in"] == ["early", "late"]
    assert [s["role"] for s in out["sessions"]] == ["baseline", "comparison"]


def test_classify_randomized_flag():
    sessions, fixes = _world()
    b = _bssid()
    row = _one(_run(sessions, fixes, [_row(1, b, locally_admin=True)]), b)
    assert row["randomized"] is True
    assert row["status"] == "gone"


def test_classify_ambiguous_split():
    """D-453: an ambiguous row is omitted only when no drive can place its BSSID."""
    sessions, fixes = _world()
    drawn, lost = _bssid(), _bssid()
    presence = [
        _row(1, drawn),
        _row(2, drawn, ambiguous=True),
        _row(2, lost, ambiguous=True),
        _row(3, lost, est_lat=None, est_lon=None, est_method=None),
    ]
    out = _run(sessions, fixes, presence)
    assert out["ambiguous_by_session"] == {
        "a": {"unplaceable": 0, "placed_elsewhere": 0},
        "b": {"unplaceable": 1, "placed_elsewhere": 1},
        "c": {"unplaceable": 0, "placed_elsewhere": 0},
    }


# --- headline, comparability, filter and sort -------------------------------------------


def _headline_world():
    sessions, fixes = _world()
    ids = [_bssid() for _ in range(6)]
    presence = [
        _row(1, ids[0]),
        _row(2, ids[0]),
        _row(1, ids[1]),
        _row(2, ids[1], security_class="open"),
        _row(1, ids[2]),
        _row(2, ids[3]),
        _row(3, ids[4]),
        _row(1, ids[5], locally_admin=True),
    ]
    return sessions, fixes, ids, presence


def test_headline_denominators():
    sessions, fixes, _ids, presence = _headline_world()
    h = _run(sessions, fixes, presence)["headline"]
    for k in ("persisting", "changed", "gone", "not_re_surveyed"):
        assert h[k]["of"] == 3
        extra = {"downgrades"} if k == "changed" else set()
        assert set(h[k]) == {"count", "of", "of_label"} | extra
    for k in ("new", "first_observed"):
        assert h[k]["of"] == 2
        assert set(h[k]) == {"count", "of", "of_label"}
    assert (h["persisting"]["count"], h["changed"]["count"], h["gone"]["count"]) == (
        1,
        1,
        1,
    )
    assert h["new"]["count"] == 2
    assert h["union"]["count"] == 6


def test_headline_randomized_excluded():
    sessions, fixes, _ids, presence = _headline_world()
    before = _run(sessions, fixes, presence)["headline"]
    more = presence + [
        _row(1, _bssid(), locally_admin=True),
        _row(3, _bssid(), locally_admin=True),
    ]
    after = _run(sessions, fixes, more)["headline"]
    for k in (
        "persisting",
        "changed",
        "gone",
        "not_re_surveyed",
        "new",
        "first_observed",
    ):
        assert after[k] == before[k]
    assert after["randomized"]["count"] == before["randomized"]["count"] + 2
    assert after["randomized"]["by_session"] == {"a": 2, "b": 0, "c": 1}
    assert after["randomized"]["of"] == after["union"]["count"]


def test_headline_hide_self():
    sessions, fixes, ids, presence = _headline_world()
    presence.append(_row(2, ids[0], is_self=True))
    presence = [
        r
        for r in presence
        if not (r["session_id"] == 2 and r["bssid"] == ids[0] and not r["is_self"])
    ]
    shown = _run(sessions, fixes, presence)
    assert any(r["bssid"] == ids[0] for r in shown["rows"])
    assert shown["headline"]["self_excluded"] is False
    hidden = _run(sessions, fixes, presence, hide_self=True)
    assert all(r["bssid"] != ids[0] for r in hidden["rows"])
    assert hidden["headline"]["persisting"]["count"] == 0
    assert (
        hidden["headline"]["union"]["count"] == shown["headline"]["union"]["count"] - 1
    )
    assert hidden["headline"]["self_excluded"] is True


def _kinds(out):
    return {c["kind"]: c for c in out["comparability"]}


def test_comparability_radius():
    sessions, fixes = _world()
    out = _run(sessions, fixes, [])
    assert [c["kind"] for c in out["comparability"]].count("coverage_radius") == 1
    assert out["radius_is_default"] is True and out["coverage_radius_m"] == 150
    out = _run(sessions, fixes, [], radius_m=120)
    assert out["radius_is_default"] is False
    assert "120" in _kinds(out)["coverage_radius"]["detail"]


def test_comparability_band_differs():
    sessions, fixes = _world(b={"band": "bg"}, c={"band": "bga"})
    kinds = _kinds(_run(sessions, fixes, []))
    assert kinds["band_differs"]["session_keys"] == ["b"]


def test_comparability_no_track():
    sessions, fixes = _world(b={"has_track": 0}, extra_fixes={3: []})
    kinds = _kinds(_run(sessions, fixes, []))
    assert kinds["no_track"]["session_keys"] == ["b", "c"]


def test_comparability_no_route_for_kismet_drive_without_route():
    """NB-02: a no-route Kismet drive gets no_route, not the airodump no_track entry."""
    sessions, fixes = _world(b={"has_track": 0, "collector_kind": "kismet"}, c={"has_track": 0})
    kinds = _kinds(_run(sessions, fixes, []))
    assert kinds["no_track"]["session_keys"] == ["c"]
    assert kinds["no_route"]["session_keys"] == ["b"]
    assert kinds["no_route"]["detail"] == (
        "no GPS route was ingested, so this drive cannot confirm anything gone or new;"
        " its networks are placed at Kismet's own GPS fixes"
    )
    sessions, fixes = _world(b={"collector_kind": "kismet"}, extra_fixes={2: []})
    kinds = _kinds(_run(sessions, fixes, []))
    assert "no_track" not in kinds
    assert kinds["no_route"]["session_keys"] == ["b"]
    sessions, fixes = _world(b={"collector_kind": "kismet"})
    kinds = _kinds(_run(sessions, fixes, []))
    assert "no_track" not in kinds and "no_route" not in kinds


def test_comparability_setup_differs():
    sessions, fixes = _world(c={"driver": "other"})
    kinds = _kinds(_run(sessions, fixes, []))
    assert kinds["setup_differs"]["session_keys"] == ["c"]
    assert kinds["setup_differs"]["detail"] == "driver: drv in the baseline, other in c"
    sessions, fixes = _world()
    assert "setup_differs" not in _kinds(_run(sessions, fixes, []))


def test_comparability_tz_default():
    sessions, fixes = _world()
    good = {
        1: ["col-20260101-080000.meta"],
        2: ["col-20260102-080000.meta"],
        3: ["col-20260103-080000.meta"],
    }
    assert "tz_default" not in _kinds(_run(sessions, fixes, [], meta=good))
    bad = dict(good)
    bad[2] = ["col-20260102-120700.meta"]
    assert _kinds(_run(sessions, fixes, [], meta=bad))["tz_default"][
        "session_keys"
    ] == ["b"]
    missing = {1: good[1], 2: good[2]}
    assert _kinds(_run(sessions, fixes, [], meta=missing))["tz_default"][
        "session_keys"
    ] == ["c"]
    two = dict(good)
    two[3] = good[3] + ["x-20260103-080000.meta"]
    assert _kinds(_run(sessions, fixes, [], meta=two))["tz_default"][
        "session_keys"
    ] == ["c"]


def test_comparability_tz_default_skips_kismet_drives():
    """BE-WR-08 / D-606: a Kismet drive stores no default offset (D-587), so it is never listed."""
    good = {
        1: ["col-20260101-080000.meta"],
        2: ["col-20260102-080000.meta"],
        3: ["col-20260103-080000.meta"],
    }
    sessions, fixes = _world(b={"collector_kind": "kismet"})
    missing_b = {1: good[1], 3: good[3]}
    kinds = _kinds(_run(sessions, fixes, [], meta=missing_b))
    assert "tz_default" not in kinds, kinds.get("tz_default", {}).get("session_keys")
    bad_b_missing_c = {1: good[1], 2: ["col-20260102-120700.meta"]}
    kinds = _kinds(_run(sessions, fixes, [], meta=bad_b_missing_c))
    assert kinds["tz_default"]["session_keys"] == ["c"]
    sessions, fixes = _world(b={"collector_kind": None})
    bad_b = dict(good)
    bad_b[2] = ["col-20260102-120700.meta"]
    kinds = _kinds(_run(sessions, fixes, [], meta=bad_b))
    assert kinds["tz_default"]["session_keys"] == ["b"]


def _rows_for_sort():
    return [
        {
            "bssid": "B",
            "essid": "x",
            "status": "gone",
            "security_class": "open",
            "band": "5",
            "channel": 6,
            "best_power": -40,
            "seen_count": 2,
            "randomized": False,
            "security_direction": None,
        },
        {
            "bssid": "A",
            "essid": "y",
            "status": "new",
            "security_class": "wpa2",
            "band": "2.4",
            "channel": 1,
            "best_power": -1,
            "seen_count": 1,
            "randomized": False,
            "security_direction": None,
        },
        {
            "bssid": "C",
            "essid": None,
            "status": "gone",
            "security_class": "wep",
            "band": "5",
            "channel": None,
            "best_power": None,
            "seen_count": 3,
            "randomized": True,
            "security_direction": None,
        },
        {
            "bssid": "D",
            "essid": "x",
            "status": "gone",
            "security_class": "open",
            "band": "5",
            "channel": 6,
            "best_power": -70,
            "seen_count": 2,
            "randomized": False,
            "security_direction": None,
        },
    ]


def test_filter_randomized_modes():
    rows = _rows_for_sort()
    f = compare.filter_and_sort
    assert [r["bssid"] for r in f(rows)] == ["A", "B", "D"]
    assert [r["bssid"] for r in f(rows, randomized="only")] == ["C"]
    assert len(f(rows, randomized="include")) == 4


def test_filter_status_and_sort():
    rows = _rows_for_sort()
    f = compare.filter_and_sort
    assert [r["bssid"] for r in f(rows, randomized="include", status="gone")] == [
        "B",
        "C",
        "D",
    ]
    for key in compare.COMPARE_SORT_KEYS:
        for d in ("asc", "desc"):
            out = f(rows, randomized="include", sort=key, direction=d)
            assert len(out) == 4
    # ties break by bssid ascending in both directions
    assert [r["bssid"] for r in f(rows, sort="security_class", direction="desc")] == [
        "A",
        "B",
        "D",
    ]
    asc = f(rows, randomized="include", sort="best_power", direction="asc")
    desc = f(rows, randomized="include", sort="best_power", direction="desc")
    assert [r["bssid"] for r in asc] == ["D", "B", "A", "C"]
    assert [r["bssid"] for r in desc] == ["B", "D", "A", "C"]


def _rank_rows():
    # bssids chosen so the alphabetical order of status differs from the rank order
    names = ["persisting", "first_observed", "not_re_surveyed", "changed", "new", "gone"]
    return [
        {"bssid": f"X{i}", "status": st, "randomized": False} for i, st in enumerate(names)
    ]


def test_sort_status_uses_rank_not_alphabet():
    order = ["gone", "new", "changed", "not_re_surveyed", "first_observed", "persisting"]
    assert sorted(compare.STATUSES) != order
    rows = _rank_rows()
    f = compare.filter_and_sort
    assert [r["status"] for r in f(rows, sort="status")] == order
    assert [r["status"] for r in f(rows, sort="status", direction="desc")] == order[::-1]


def test_sort_status_ties_break_by_bssid_both_directions():
    rows = [
        {"bssid": b, "status": st, "randomized": False}
        for b, st in (("D", "gone"), ("A", "gone"), ("C", "new"), ("B", "new"))
    ]
    for d, first, second in (("asc", "gone", "new"), ("desc", "new", "gone")):
        out = compare.filter_and_sort(rows, sort="status", direction=d)
        assert [r["status"] for r in out] == [first] * 2 + [second] * 2
        assert [r["bssid"] for r in out[:2]] == sorted(r["bssid"] for r in out[:2])
        assert [r["bssid"] for r in out[2:]] == sorted(r["bssid"] for r in out[2:])


def test_filter_bssid_exact():
    rows = _rows_for_sort()
    f = compare.filter_and_sort
    assert [r["bssid"] for r in f(rows, randomized="include", bssid="B")] == ["B"]
    assert len(f(rows, randomized="include", bssid=None)) == 4
    assert f(rows, randomized="include", bssid="Z") == []


def test_status_rank_matches_statuses():
    assert set(compare.STATUS_RANK) == set(compare.STATUSES)
    assert sorted(compare.STATUS_RANK.values()) == list(range(6))


@pytest.mark.parametrize(
    "kwargs, operand",
    [
        ({"randomized": "bogus"}, "randomized"),
        ({"sort": "bogus"}, "sort"),
        ({"direction": "up"}, "dir"),
        ({"status": "bogus"}, "status"),
    ],
)
def test_filter_refuses_out_of_vocabulary(kwargs, operand):
    """IN-03: an explicit refusal that survives ``python -O``, never echoing the value."""
    with pytest.raises(CompareRefusal) as exc:
        compare.filter_and_sort(_rows_for_sort(), **kwargs)
    assert exc.value.operand == operand
    assert exc.value.accepted
    assert next(iter(kwargs.values())) not in exc.value.message


def test_of_labels_not_sql():
    sessions, fixes, _ids, presence = _headline_world()
    out = _run(sessions, fixes, presence)
    heads = (
        "select",
        "with",
        "pragma",
        "insert",
        "update",
        "delete",
        "create",
        "drop",
        "alter",
    )
    texts = [v["of_label"] for v in out["headline"].values() if isinstance(v, dict)]
    texts += [c["detail"] for c in out["comparability"]]
    for t in texts:
        assert not t.lower().startswith(heads)


# --- D-479: bounding-box registration for short segments ----------------------------------


def _old_cells(r, a, b):
    """The pre-D-479 sampled-only ``_cells``, kept as the behaviour reference."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    n = max(1, math.ceil(math.hypot(dx, dy) / r))
    cells = set()
    for k in range(n + 1):
        t = k / n
        cx = math.floor((a[0] + t * dx) / r)
        cy = math.floor((a[1] + t * dy) / r)
        for ox in range(-2, 3):
            for oy in range(-2, 3):
                cells.add((cx + ox, cy + oy))
    return cells


def test_coverage_short_segment_cells_cover_every_point_within_r():
    r = 150.0
    cov = Coverage([(0.0, LAT0, LON0)], r)
    # Integer decimetres, so no signed decimal literal sits beside another on a line.
    segs_dm = [
        ((0, 0), (0, 0)),
        ((100, 200), (1500, 200)),
        ((-3000, -400), (-3000, 1000)),
        ((-4205, -3333), (-3300, -2500)),
        ((1499, 1), (0, 0)),
        ((-10, -10), (600, 900)),
    ]
    segs = [tuple((x / 10, y / 10) for x, y in seg) for seg in segs_dm]
    for a, b in segs:
        assert math.hypot(b[0] - a[0], b[1] - a[1]) <= r
        cells = cov._cells(a, b)
        probes = [a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)]
        for base in list(probes):
            for deg in range(0, 360, 15):
                ang = math.radians(deg)
                probes.append(
                    (
                        base[0] + (r - 0.01) * math.cos(ang),
                        base[1] + (r - 0.01) * math.sin(ang),
                    )
                )
        checked = 0
        for p in probes:
            if _dist_point_segment(p, a, b) <= r:
                checked += 1
                assert (math.floor(p[0] / r), math.floor(p[1] / r)) in cells
        assert checked > 10
        assert cells >= _old_cells(r, a, b) or len(cells) >= 9


def _planted_inputs(db, manifest):
    from backend import queries

    keys = [manifest["keys"]["d1"], manifest["keys"]["d2"]]
    sessions = queries.compare_sessions(db, keys)
    ids = [s["id"] for s in sessions]
    return (
        sessions,
        queries.compare_presence(db, ids),
        queries.compare_fixes(db, ids),
        queries.compare_meta_files(db, ids),
    )


def test_coverage_oracle_gate_after_bbox(compare_planted_db):
    db, manifest = compare_planted_db
    sessions, presence, fixes, _meta = _planted_inputs(db, manifest)
    seen = set()
    checked = 0
    for s in sessions:
        fx = fixes[s["id"]]
        if not fx:
            continue
        cov = Coverage(fx, 150)
        for row in presence:
            if row["est_lat"] is None:
                continue
            if compare_oracle.near_boundary(fx, 150, row["est_lat"], row["est_lon"]):
                continue
            got = cov.reason(row["est_lat"], row["est_lon"])
            assert got == compare_oracle.naive_reason(
                fx, 150, row["est_lat"], row["est_lon"]
            )
            seen.add(got)
            checked += 1
    assert checked > 100
    assert {"covered", "track_gap", "out_of_radius"} <= seen, seen


def test_classify_rows_unchanged_by_bbox(compare_planted_db, monkeypatch):
    db, manifest = compare_planted_db
    sessions, presence, fixes, meta = _planted_inputs(db, manifest)

    def run():
        out = compare.classify(sessions, presence, fixes, meta, radius_m=150)
        return [(r["bssid"], r["status"], r["coverage"]) for r in out["rows"]]

    new = run()
    monkeypatch.setattr(
        Coverage, "_cells", lambda self, a, b: _old_cells(self.radius_m, a, b)
    )
    old = run()
    assert len(new) > 100
    assert new == old


# --- Phase 20-01: security rank, direction, downgrade count, D-487 sort ----------------


@pytest.mark.parametrize(
    "before,after,expected",
    [
        ("wpa2", "open", "downgrade"),
        ("open", "wep", "downgrade"),
        ("wep", "open", "upgrade"),
        ("wpa2", "wpa3_transition", "upgrade"),
        ("enterprise", "wpa3", "same_tier"),
        ("wpa2", "unknown", None),
        (None, "open", None),
        ("open", "open", None),
    ],
)
def test_security_direction_pairs(before, after, expected):
    assert compare.security_direction(before, after) == expected


def test_classify_same_tier_enterprise_to_wpa3():
    sessions, fixes = _world()
    b = _bssid()
    out = _run(
        sessions,
        fixes,
        [_row(1, b, security_class="enterprise"), _row(2, b, security_class="wpa3")],
    )
    row = _one(out, b)
    assert row["status"] == "changed"
    assert row["security_direction"] == "same_tier"


def test_classify_unknown_side_has_no_direction():
    sessions, fixes = _world()
    b = _bssid()
    out = _run(
        sessions,
        fixes,
        [_row(1, b), _row(2, b, security_class="unknown")],
    )
    row = _one(out, b)
    assert row["status"] == "persisting"
    assert row["security_direction"] is None


def test_headline_changed_downgrades_same_pool():
    sessions, fixes = _world()
    down, up, rnd = _bssid(), _bssid(), _bssid()
    out = _run(
        sessions,
        fixes,
        [
            _row(1, down),
            _row(2, down, security_class="open"),
            _row(1, up, security_class="open"),
            _row(2, up, security_class="wpa2"),
            _row(1, rnd, locally_admin=True),
            _row(2, rnd, locally_admin=True, security_class="open"),
        ],
    )
    changed = out["headline"]["changed"]
    assert changed["downgrades"] == 1
    assert changed["count"] == 2
    assert _one(out, rnd)["security_direction"] == "downgrade"


def test_security_changes_helper_excludes_randomized_by_default():
    sessions, fixes = _world()
    a, r = _bssid(), _bssid()
    out = _run(
        sessions,
        fixes,
        [
            _row(1, a),
            _row(2, a, security_class="open"),
            _row(1, r, locally_admin=True),
            _row(2, r, locally_admin=True, security_class="open"),
        ],
    )
    got = compare.security_changes(out["rows"])
    assert [x["bssid"] for x in got] == [a]
    both = compare.security_changes(out["rows"], randomized="include")
    assert {x["bssid"] for x in both} == {a, r}


def test_headline_strips_vocabulary():
    flat = [s for strip in compare.HEADLINE_STRIPS for s in strip]
    assert set(flat) == set(compare.STATUSES)


def _sec_rows():
    def mk(n, status, frm=None, to=None):
        return {
            "bssid": f"{n:02d}",
            "essid": None,
            "status": status,
            "randomized": False,
            "security_class": to,
            "security_from": frm,
            "security_to": to,
            "security_direction": compare.security_direction(frm, to),
        }

    return [
        mk(1, "persisting"),
        mk(2, "changed", "wpa2", "open"),
        mk(3, "changed", "wep", "open"),
        mk(4, "changed", "enterprise", "wpa3"),
        mk(5, "changed", "open", "wep"),
        mk(6, "changed", "wpa3_transition", "open"),
        mk(7, "changed", "wpa2", "wpa3_transition"),
        mk(0, "persisting"),
    ]


def test_security_change_sort_order_asc():
    got = compare.filter_and_sort(
        _sec_rows(), randomized="exclude", sort="security_change", direction="asc"
    )
    # downgrades: to=wep(5); to=open: drop 3 (06), drop 2 (02); then same tier (04);
    # upgrades by bssid (03 wep->open, 07); then non-changed by bssid.
    assert [r["bssid"] for r in got] == ["05", "06", "02", "04", "03", "07", "00", "01"]


def test_security_change_sort_desc_reverses_groups():
    got = compare.filter_and_sort(
        _sec_rows(), randomized="exclude", sort="security_change", direction="desc"
    )
    ids = [r["bssid"] for r in got]
    assert ids[-2:] == ["00", "01"]
    assert set(ids[:2]) == {"03", "07"}
    assert ids[2] == "04"
    assert set(ids[3:6]) == {"05", "06", "02"}


def test_security_change_sort_puts_non_changed_last():
    for d in ("asc", "desc"):
        got = compare.filter_and_sort(
            _sec_rows(), randomized="exclude", sort="security_change", direction=d
        )
        assert [r["status"] for r in got[-2:]] == ["persisting", "persisting"]
    assert "security_change" in compare.COMPARE_SORT_KEYS


# ---- Phase 21: derived bands (SETUP-01) and unknown-bands rule (D-526, D-535) ----

from backend.compare import _bands_source, _session_bands


def test_session_bands_sources():
    assert _session_bands({"bands_source": "channels", "capture_bands": "2.4,5"}) == {"2.4", "5"}
    assert _session_bands({"bands_source": "band", "capture_bands": None}) == frozenset()
    assert _session_bands({"bands_source": "unknown", "capture_bands": "5", "band": "abg"}) == frozenset()
    assert _session_bands({"band": "bg"}) == {"2.4"}
    assert _bands_source({"band": "bg"}) == "band"
    assert _bands_source({"band": None}) == "unknown"
    assert _bands_source({"bands_source": "channels"}) == "channels"


def test_coverage_with_channels_bands_reaches_gone():
    b = _bssid()
    sessions, fixes = _world(b={"band": None, "bands_source": "channels", "capture_bands": "2.4,5"})
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["coverage"]["by_session"]["b"] == "covered"
    # The same drive with no setup keys stays band_not_captured.
    sessions, fixes = _world(b={"band": None})
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["coverage"]["by_session"]["b"] == "band_not_captured"


def test_unknown_bands_never_vouch():
    b = _bssid()
    sessions, fixes = _world(
        b={"bands_source": "unknown", "capture_bands": None},
        c={"bands_source": "unknown", "capture_bands": None},
    )
    row = _one(_run(sessions, fixes, [_row(1, b, band="5")]), b)
    assert row["coverage"]["reason"] == "band_not_captured"
    assert row["status"] == "not_re_surveyed"


def test_comparability_unknown_and_channels_disclosures():
    # D-535: an unknown-bands drive is in bands_not_recorded, not band_differs.
    sessions, fixes = _world(
        b={"bands_source": "unknown", "capture_bands": None},
        c={"bands_source": "channels", "capture_bands": "5", "band": None},
    )
    out = _run(sessions, fixes, [])
    kinds = _kinds(out)
    assert kinds["bands_not_recorded"]["session_keys"] == ["b"]
    assert kinds["bands_from_channels"]["session_keys"] == ["c"]
    assert kinds["band_differs"]["session_keys"] == ["c"]
    order = [c["kind"] for c in out["comparability"]]
    assert order.index("band_differs") < order.index("bands_from_channels") < order.index("bands_not_recorded")


def test_comparability_channels_equal_to_baseline_not_differing():
    sessions, fixes = _world(c={"bands_source": "channels", "capture_bands": "2.4,5", "band": None})
    kinds = _kinds(_run(sessions, fixes, []))
    assert "band_differs" not in kinds
    assert kinds["bands_from_channels"]["session_keys"] == ["c"]


def test_comparability_unknown_baseline_no_band_differs():
    sessions, fixes = _world(a={"band": None}, b={"band": "bg"})
    kinds = _kinds(_run(sessions, fixes, []))
    assert "band_differs" not in kinds
    assert "a" in kinds["bands_not_recorded"]["session_keys"]


def test_comparability_legacy_none_band_is_not_recorded():
    # D-535: band None is no longer band_differs; it is bands_not_recorded.
    sessions, fixes = _world(b={"band": None})
    kinds = _kinds(_run(sessions, fixes, []))
    assert "band_differs" not in kinds
    assert kinds["bands_not_recorded"]["session_keys"] == ["b"]


# ---- Phase 21: hop interval, missing is never different (D-528 to D-532, D-539) ----

from backend.compare import _setup_value


def _setup_detail_of(**over):
    sessions, fixes = _world(**over)
    kinds = _kinds(_run(sessions, fixes, []))
    return kinds.get("setup_differs")


def test_setup_value_rules():
    assert _setup_value({"dwell_ms": 250}, "hop_ms") == 250
    assert _setup_value({"dwell_ms": 0}, "hop_ms") is None
    assert _setup_value({"bands_source": "band", "hop_ms": 200, "dwell_ms": 250}, "hop_ms") == 200
    assert _setup_value({"bands_source": "band", "hop_ms": None, "dwell_ms": 250}, "hop_ms") is None
    assert _setup_value({"driver": ""}, "driver") is None
    assert _setup_value({"driver": None}, "driver") is None


def test_setup_hop_interval_detail():
    e = _setup_detail_of(
        a={"dwell_ms": 250},
        b={"bands_source": "band", "capture_bands": "2.4", "hop_source": "hop_ms", "hop_ms": 200},
        c={"dwell_ms": 250},
    )
    assert e["detail"] == "hop interval: 250 ms in the baseline, 200 ms in b"
    assert e["session_keys"] == ["b"]


def test_setup_missing_hop_is_not_a_difference():
    # D-530: dwell 0 with no setup row is missing.
    assert _setup_detail_of(a={"dwell_ms": 250}, b={"dwell_ms": 0}, c={"dwell_ms": None}) is None


def test_setup_missing_interface_is_not_a_difference():
    # D-530 legacy behaviour change: None on one side is no longer a difference.
    assert _setup_detail_of(b={"interface": None}, c={"interface": ""}) is None


def test_setup_collector_version_bump_reported():
    e = _setup_detail_of(
        a={"collector": "wardrive-startup v2.1"},
        b={"collector": "wardrive-startup v2.3"},
        c={"collector": "wardrive-startup v2.1"},
    )
    assert e["detail"] == "collector: wardrive-startup v2.1 in the baseline, wardrive-startup v2.3 in b"


def test_setup_clause_lists_only_differing_drives():
    e = _setup_detail_of(
        a={"dwell_ms": 250}, b={"dwell_ms": 200}, c={"dwell_ms": 250, "driver": "other"}
    )
    assert e["detail"] == (
        "driver: drv in the baseline, other in c; hop interval: 250 ms in the baseline, 200 ms in b"
    )
    assert e["session_keys"] == ["b", "c"]
    assert "dwell" not in e["detail"] and "_ms" not in e["detail"]


def test_setup_detail_escapes_capture_text():
    import unicodedata

    rlo, lf = chr(0x202E), chr(0x0A)
    e = _setup_detail_of(
        b={"collector": "col" + rlo + "x", "label": "lab" + lf + "el"},
    )
    d = e["detail"]
    assert "\\u202e" in d.lower() and "\\x0a" in d.lower()
    assert not [c for c in d if unicodedata.category(c) in ("Cc", "Cf")]


# --- plan 24-16: collector-aware comparison (D-578, D-579, D-582) ---------------------


def _methods_world(order_methods):
    """Three drives; the BSSID is seen by b and c (and optionally a) with given methods."""
    sessions, fixes = _world()
    b = _bssid()
    rows = []
    for sid, method in order_methods:
        lat, lon = _east(100.0 * sid)
        rows.append(
            _row(
                sid,
                b,
                est_lat=lat,
                est_lon=lon,
                est_method=method,
                err_m=5.0 if method != "strongest_sighting" else None,
            )
        )
    return sessions, fixes, b, rows


@pytest.mark.parametrize(
    "seen, winner",
    [
        # measured beats native beats interpolated, whatever the drive order
        ([(1, "strongest_sighting"), (2, "native_peak"), (3, "strongest_interp")], "a"),
        ([(1, "strongest_interp"), (2, "native_peak"), (3, "strongest_sighting")], "c"),
        ([(1, "native_peak"), (2, "strongest_interp")], "a"),
        ([(1, "strongest_sighting"), (2, "native_peak")], "a"),
        ([(1, "native_peak"), (2, "strongest_sighting")], "b"),
        # within a tier the later drive wins
        ([(1, "native_peak"), (2, "native_peak"), (3, "native_peak")], "c"),
        ([(2, "strongest_interp"), (3, "strongest_interp")], "c"),
        # an unknown method loses to interpolated
        ([(1, "strongest_interp"), (2, "future_method")], "a"),
        ([(1, "future_method"), (2, "future_method")], "b"),
    ],
)
def test_observation_rank_precedence(seen, winner):
    sessions, fixes, b, rows = _methods_world(seen)
    out = _run(sessions, fixes, rows)
    assert _one(out, b)["observation"]["session_key"] == winner


def test_observation_rank_table_is_explicit():
    assert compare.OBSERVATION_RANK == {
        "strongest_sighting": 2,
        "native_peak": 1,
        "strongest_interp": 0,
    }


def test_observation_skips_unplaced_and_ambiguous_under_rank():
    sessions, fixes, b, rows = _methods_world(
        [(1, "strongest_interp"), (2, "strongest_sighting"), (3, "native_peak")]
    )
    rows[1]["ambiguous"] = True
    rows[2]["est_lat"] = None
    rows[2]["est_lon"] = None
    out = _run(sessions, fixes, rows)
    assert _one(out, b)["observation"]["session_key"] == "a"


def test_observation_carries_its_drives_collector_kind():
    sessions, fixes, b, rows = _methods_world(
        [(1, "strongest_sighting"), (2, "native_peak")]
    )
    sessions[0]["collector_kind"] = "airodump"
    sessions[1]["collector_kind"] = "kismet"
    out = _run(sessions, fixes, rows)
    assert _one(out, b)["observation"]["collector_kind"] == "airodump"
    assert [s["collector_kind"] for s in out["sessions"]][:2] == ["airodump", "kismet"]
    sessions, fixes, b, rows = _methods_world([(2, "native_peak")])
    sessions[1]["collector_kind"] = "kismet"
    out = _run(sessions, fixes, rows)
    assert _one(out, b)["observation"]["collector_kind"] == "kismet"


def test_coverage_native_row_is_tested_at_its_point_not_uncertain():
    sessions, fixes = _world()
    b = _bssid()
    row = _row(1, b, est_method="native_peak", err_m=500.0)
    out = _run(sessions, fixes, [row])
    one = _one(out, b)
    assert one["coverage"]["reason"] == "covered"
    assert one["coverage"]["tested_at"]["est_method"] == "native_peak"
    assert one["status"] == "gone"
    # the same large error on an interpolated row stays position_uncertain
    i = _bssid()
    out = _run(
        sessions, fixes, [_row(1, i, est_method="strongest_interp", err_m=500.0)]
    )
    assert _one(out, i)["coverage"]["reason"] == "position_uncertain"


def test_coverage_native_row_far_from_track_is_out_of_radius():
    sessions, fixes = _world()
    b = _bssid()
    lat, lon = _east(500.0, north=5000.0)
    out = _run(
        sessions,
        fixes,
        [_row(1, b, est_method="native_peak", err_m=None, est_lat=lat, est_lon=lon)],
    )
    assert _one(out, b)["coverage"]["reason"] == "out_of_radius"
    assert _one(out, b)["status"] == "not_re_surveyed"


def test_comparability_collector_differs_is_first_warning_row():
    sessions, fixes = _world(
        a={"collector_kind": "airodump"},
        b={"collector_kind": "kismet", "collector": "kismet 2024"},
        c={"collector_kind": "airodump"},
    )
    out = _run(sessions, fixes, [])
    kinds = [c["kind"] for c in out["comparability"]]
    assert kinds[0] == "coverage_radius"
    assert kinds[1] == "collector_differs"
    row = out["comparability"][1]
    assert row["session_keys"] == ["b"]
    # the family difference leaves setup_differs: the fact is stated once
    assert "setup_differs" not in kinds


def test_comparability_collector_differs_keeps_other_setup_clauses():
    sessions, fixes = _world(
        a={"collector_kind": "airodump"},
        b={"collector_kind": "kismet", "collector": "kismet 2024", "driver": "other"},
    )
    out = _run(sessions, fixes, [])
    kinds = {c["kind"]: c for c in out["comparability"]}
    assert "collector_differs" in kinds
    assert kinds["setup_differs"]["detail"] == "driver: drv in the baseline, other in b"


def test_comparability_same_family_version_bump_stays_setup_differs():
    sessions, fixes = _world(
        a={"collector_kind": "airodump", "collector": "wardrive-startup v2.1"},
        b={"collector_kind": "airodump", "collector": "wardrive-startup v2.3"},
    )
    out = _run(sessions, fixes, [])
    kinds = {c["kind"]: c for c in out["comparability"]}
    assert "collector_differs" not in kinds
    assert "collector: wardrive-startup v2.1 in the baseline" in kinds["setup_differs"]["detail"]


def test_comparability_unknown_family_never_collector_differs():
    sessions, fixes = _world(b={"collector_kind": "kismet"})
    out = _run(sessions, fixes, [])
    assert "collector_differs" not in [c["kind"] for c in out["comparability"]]


def test_security_change_still_compares_the_normalised_class_across_families():
    sessions, fixes = _world(
        a={"collector_kind": "airodump"}, b={"collector_kind": "kismet"}
    )
    b = _bssid()
    out = _run(
        sessions,
        fixes,
        [
            _row(1, b, security_class="wpa2"),
            _row(2, b, security_class="wpa2", est_method="native_peak"),
        ],
    )
    assert _one(out, b)["status"] == "persisting"
