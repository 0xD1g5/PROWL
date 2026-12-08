"""Rule tests for `backend.geo` (Phase 07.3, D-170..D-177, operator confirmations 2026-10-01).

`backend/geo.py` is THE geographic attribution rule: one pure module that loads the bundled
boundary set once, indexes it, and answers state / uncertain / outside_us / unknown for a
point and a radius, the sort rank, and the ordered state set of a GPS track. Every later
surface (row verdicts, filter, sort, the session heading line, 07.4 and 10.1) calls it, so a
verdict pinned here is the verdict those surfaces show.

Everything here is a CONSTRUCTED input. The boundary fixture below is a synthetic
FeatureCollection of four small squares built from integers and simple fractions at runtime.
Its coordinates are POSITIVE only, because pre-push guard arm 2b keys on a signed second
number, and every offset in metres is converted to degrees at runtime with geo's own earth
radius, so no coordinate literal is ever written. No capture identifier (MAC address, ESSID,
real coordinate) appears in this file. The ref-drive pins follow in Plan 03.
"""

import math
import socket

import pytest

from backend import geo

# --- the synthetic boundary fixture ----------------------------------------------------

#: The latitude every edge offset is measured at (the squares' common mid-latitude).
MID_LAT = 40 + 1 / 2


def m_lon(metres, lat=MID_LAT):
    """Degrees of longitude spanning `metres` at `lat` (geo's own equirectangular scale)."""
    return metres / (geo.R * math.radians(1) * math.cos(math.radians(lat)))


def m_lat(metres):
    """Degrees of latitude spanning `metres`."""
    return metres / (geo.R * math.radians(1))


#: The sliver between BB and DD: about 100 m wide at MID_LAT (D-173).
SLIVER = m_lon(100)


def _square(x0, y0, x1, y1):
    return [[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]


def _feature(code, name, rings):
    return {
        "type": "Feature",
        "properties": {"usps": code, "name": name, "geoid": code},
        "geometry": {"type": "MultiPolygon", "coordinates": [rings]},
    }


def synthetic_fc():
    """AA with a hole; BB sharing AA's east edge; CC touching AA at one corner; DD past a sliver."""
    hole_lo, hole_hi = 10 + 2 / 5, 10 + 3 / 5
    lat_lo, lat_hi = 40 + 2 / 5, 40 + 3 / 5
    hole = [
        [hole_lo, lat_lo],
        [hole_hi, lat_lo],
        [hole_hi, lat_hi],
        [hole_lo, lat_hi],
        [hole_lo, lat_lo],
    ]
    return {
        "type": "FeatureCollection",
        "features": [
            _feature("AA", "Alpha Territory", [_square(10, 40, 11, 41), hole]),
            _feature("BB", "Beta Territory", [_square(11, 40, 12, 41)]),
            _feature("CC", "Gamma Territory", [_square(9, 41, 10, 42)]),
            _feature("DD", "Delta Territory", [_square(12 + SLIVER, 40, 13, 41)]),
        ],
    }


@pytest.fixture(scope="module")
def bnd():
    return geo.Boundaries(synthetic_fc())


#: Named synthetic points (lon, lat), every one derived at runtime.
AA_IN = (10 + 1 / 5, 40 + 4 / 5)  # far from every AA edge and from the hole
BB_IN = (11 + 1 / 2, MID_LAT)
CC_IN = (9 + 1 / 2, 41 + 1 / 2)
DD_IN = (12 + 3 / 5, MID_LAT)
HOLE = (10 + 1 / 2, MID_LAT)
SLIVER_MID = (12 + SLIVER / 2, MID_LAT)
FAR = (20, 50)


def inside_aa_from_shared(metres):
    """A point `metres` west of the shared AA/BB edge at lon 11, inside AA."""
    return (11 - m_lon(metres), MID_LAT)


def inside_aa_from_south(metres):
    """A point `metres` north of AA's south (unshared, coast-like) edge, inside AA."""
    return (10 + 1 / 5, 40 + m_lat(metres))


def south_of_aa(metres):
    """A point `metres` south of AA's south edge: in no polygon."""
    return (10 + 1 / 5, 40 - m_lat(metres))


# --- vocabularies --------------------------------------------------------------------


def test_vocabularies_in_declared_order():
    assert geo.GEO_KINDS == ("state", "uncertain", "outside_us", "unknown")
    assert geo.GEO_CAUSES == ("never_sighted", "not_placed", "no_track")
    assert geo.TRACK_KINDS == ("states", "no_track")
    assert geo.ROW_KEYS == (
        "kind",
        "code",
        "name",
        "candidates",
        "position_in",
        "includes_outside",
        "radius_m",
        "position_err_m",
        "tolerance_m",
        "cause",
    )
    assert geo.TRACK_KEYS == (
        "kind",
        "entries",
        "fixes",
        "near_boundary_fixes",
        "outside_fixes",
        "tolerance_m",
    )
    assert geo.ENTRY_KEYS == ("code", "name", "near_boundary", "outside")
    assert geo.GENERALISATION_TOLERANCE_M == 250
    assert geo.R == 6371000.0
    assert geo.CELL_DEG == 1 / 20


# --- the indexed boundaries ------------------------------------------------------------


def test_boundaries_names(bnd):
    assert bnd.names == {
        "AA": "Alpha Territory",
        "BB": "Beta Territory",
        "CC": "Gamma Territory",
        "DD": "Delta Territory",
    }


def test_boundaries_contains(bnd):
    assert bnd.contains(*AA_IN) == frozenset({"AA"})
    assert bnd.contains(*BB_IN) == frozenset({"BB"})
    assert bnd.contains(*CC_IN) == frozenset({"CC"})
    assert bnd.contains(*DD_IN) == frozenset({"DD"})
    assert bnd.contains(*HOLE) == frozenset()
    assert bnd.contains(*SLIVER_MID) == frozenset()
    assert bnd.contains(*FAR) == frozenset()
    assert bnd.contains(*south_of_aa(100)) == frozenset()
    assert bnd.contains(*inside_aa_from_south(100)) == frozenset({"AA"})


def test_boundaries_shared_edge_flag(bnd):
    assert bnd.near(*inside_aa_from_shared(100), 150) == (
        frozenset({"AA", "BB"}),
        False,
    )
    assert bnd.near(*inside_aa_from_south(100), 150) == (frozenset({"AA"}), True)
    # Below the distance to every edge, nothing is near.
    assert bnd.near(*inside_aa_from_shared(100), 50) == (frozenset(), False)


def tilted_fc():
    """Off-grid geometry for the cache row: the squares above sit on cell lines, so no cell
    of theirs straddles an edge. These two quadrilaterals have slanted edges (one of them
    shared) that cross cells at every angle, so a straddling cell is common."""
    a = [20 + 1 / 7, 40 + 1 / 9]
    b = [21 + 1 / 3, 40 + 2 / 7]
    c = [21 + 1 / 13, 41 + 2 / 9]
    d = [20 + 1 / 11, 41 + 1 / 17]
    e = [22 + 1 / 5, 40 + 1 / 3]
    f = [22 + 1 / 19, 41 + 1 / 2]
    return {
        "type": "FeatureCollection",
        "features": [
            _feature("EE", "Epsilon Territory", [[a, d, c, b, a]]),
            _feature("FF", "Zeta Territory", [[b, c, f, e, b]]),
        ],
    }


def _grid_agreement(boundaries, x0, x1, y0, y1):
    """Compare the cached and direct containment over a grid; return (checked, cached, inside)."""
    step = (
        1 / 197
    )  # not a divisor of the cell size, so points land everywhere in a cell
    checked = cached = inside = 0
    x = x0 + step / 3
    while x < x1:
        y = y0 + step / 3
        while y < y1:
            fast = boundaries.contains(x, y)
            slow = boundaries.contains_direct(x, y)
            assert fast == slow, (x, y)
            checked += 1
            cached += boundaries.segment_free(x, y)
            inside += bool(slow)
            y += step
        x += step
    return checked, cached, inside


def test_boundaries_cell_cache_agrees(bnd):
    """The segment-free-cell owner cache gives the same answer as a direct ray-cast."""
    checked, cached, inside = _grid_agreement(bnd, 8, 14, 39, 43)
    # Anti-vacuity: both paths ran over a large grid, inside and outside every square.
    assert checked > 100000
    assert 0 < cached < checked
    assert 0 < inside < checked
    tilted = geo.Boundaries(tilted_fc())
    checked, cached, inside = _grid_agreement(tilted, 19, 23, 39, 42)
    assert checked > 100000
    assert 0 < cached < checked
    assert 0 < inside < checked


def test_load_is_cached_and_offline(monkeypatch):
    first = geo.load()
    assert geo.load() is first
    assert isinstance(first, geo.Boundaries)
    assert geo.DATA_FILE.parent.name == "data"
    assert geo.DATA_FILE.parent.parent.name == "backend"
    assert geo.MANIFEST_FILE.parent == geo.DATA_FILE.parent

    fired = []

    def refuse(*args, **kwargs):
        fired.append(args)
        raise OSError("network refused by test")

    # The cache_clear is load-bearing: without it load() would return the cached object
    # (Plan 04 warms it) and the socket patch below would prove nothing.
    geo.load.cache_clear()
    try:
        monkeypatch.setattr(socket.socket, "connect", refuse)
        monkeypatch.setattr(socket, "create_connection", refuse)
        fresh = geo.load()
        assert fresh is not first
        assert len(fresh.names) == 56
        assert fired == []
    finally:
        monkeypatch.undo()
        geo.load()  # leave a warm cache behind


# --- D-171 / D-172: attribute ----------------------------------------------------------


def attr(bnd, point, position_err_m=0, **kw):
    return geo.attribute(point[0], point[1], position_err_m, boundaries=bnd, **kw)


def codes(verdict):
    return [c["code"] for c in verdict["candidates"]]


def test_attribute_interior_is_state(bnd):
    v = attr(bnd, AA_IN)
    assert v == {
        "kind": "state",
        "code": "AA",
        "name": "Alpha Territory",
        "candidates": [],
        "position_in": [{"code": "AA", "name": "Alpha Territory"}],
        "includes_outside": False,
        "radius_m": 250,
        "position_err_m": 0,
        "tolerance_m": 250,
        "cause": None,
    }


# --- D-173: shared edges, corners and slivers are never tie-broken ---------------------


def test_attribute_shared_edge_is_uncertain_with_both(bnd):
    on_edge = attr(bnd, (11, MID_LAT))
    assert on_edge["kind"] == "uncertain"
    assert codes(on_edge) == ["AA", "BB"]
    assert on_edge["candidates"] == [
        {"code": "AA", "name": "Alpha Territory"},
        {"code": "BB", "name": "Beta Territory"},
    ]
    assert on_edge["includes_outside"] is False
    assert on_edge["code"] in ("AA", "BB", None)
    near = attr(bnd, inside_aa_from_shared(240))
    assert (near["kind"], near["code"], codes(near)) == (
        "uncertain",
        "AA",
        ["AA", "BB"],
    )
    assert near["includes_outside"] is False
    clear = attr(bnd, inside_aa_from_shared(260))
    assert (clear["kind"], clear["code"], clear["candidates"]) == ("state", "AA", [])


def test_attribute_sliver_is_uncertain_never_outside(bnd):
    v = attr(bnd, SLIVER_MID)
    assert v["kind"] == "uncertain"
    assert codes(v) == ["BB", "DD"]
    assert v["includes_outside"] is True
    assert v["code"] is None and v["name"] is None


def test_attribute_near_coast_inside_is_uncertain_with_outside(bnd):
    v = attr(bnd, inside_aa_from_south(100))
    assert (v["kind"], v["code"], codes(v)) == ("uncertain", "AA", ["AA"])
    assert v["includes_outside"] is True


def test_attribute_outside_within_radius_is_uncertain_not_snapped(bnd):
    v = attr(bnd, south_of_aa(100))
    assert (v["kind"], v["code"], v["name"], codes(v)) == (
        "uncertain",
        None,
        None,
        ["AA"],
    )
    assert v["includes_outside"] is True


def test_attribute_far_outside_is_outside_us(bnd):
    far = (13 + m_lon(50000), MID_LAT)  # 50 km east of DD, far from every square
    for point in (far, FAR, HOLE):
        v = attr(bnd, point)
        assert v["kind"] == "outside_us", point
        assert (v["code"], v["name"], v["candidates"]) == (None, None, [])
        assert v["includes_outside"] is False
        assert v["cause"] is None


def test_attribute_corner_touch(bnd):
    v = attr(bnd, (10, 41))
    assert v["kind"] == "uncertain"
    assert codes(v) == ["AA", "CC"]


# --- WR-01 (07.3 code review): containment travels explicitly, and an exact shared edge
# --- is never read as outside ------------------------------------------------------------


def _tilted_shared_edge_points():
    """Points ON the tilted fixture's slanted shared EE/FF edge, sampled at k/N.

    Found by rule at runtime, never written: the first sample whose direct ray casts BOTH
    miss (own is empty on a land state line) and the first that BOTH hit (the point reads
    as inside two polygons). Float rounding of the two opposite-winding intersections makes
    both happen on a slanted edge; measured 147 and 148 of 199,999 samples.
    """
    tilted = geo.Boundaries(tilted_fc())
    (bx, by), (cx, cy) = (21 + 1 / 3, 40 + 2 / 7), (21 + 1 / 13, 41 + 2 / 9)
    n = 200_000
    neither = both = None
    for k in range(1, n):
        x, y = bx + (cx - bx) * k / n, by + (cy - by) * k / n
        own = tilted.contains_direct(x, y)
        if neither is None and not own:
            neither = (x, y)
        if both is None and len(own) == 2:
            both = (x, y)
        if neither and both:
            break
    # Anti-vacuity: both shapes really occur on this edge.
    assert neither is not None and both is not None
    return tilted, neither, both


def test_attribute_sends_position_in(bnd):
    """``position_in`` is every entity the position lies in, so a title never infers it."""
    assert attr(bnd, AA_IN)["position_in"] == [{"code": "AA", "name": "Alpha Territory"}]
    near = attr(bnd, inside_aa_from_shared(100))
    assert near["position_in"] == [{"code": "AA", "name": "Alpha Territory"}]
    for point in (SLIVER_MID, south_of_aa(100), FAR, HOLE):
        assert attr(bnd, point)["position_in"] == [], point


def test_attribute_in_two_polygons_says_so(bnd):
    """A point both ray casts call inside: code / name null, position_in names both."""
    tilted, _neither, both = _tilted_shared_edge_points()
    v = geo.attribute(*both, 0, boundaries=tilted)
    assert v["kind"] == "uncertain"
    assert (v["code"], v["name"]) == (None, None)
    assert [c["code"] for c in v["position_in"]] == ["EE", "FF"]
    assert v["includes_outside"] is False


def test_attribute_exact_shared_edge_miss_is_contained_by_both_sides(bnd):
    """WR-01: a point on a land state line where both ray casts miss is NOT outside.

    Before the fix own was empty there, so includes_outside was true and the cell said
    the position fell outside every US state or territory, on a land state line."""
    tilted, neither, _both = _tilted_shared_edge_points()
    assert tilted.contains(*neither) == frozenset()
    v = geo.attribute(*neither, 0, boundaries=tilted)
    assert v["kind"] == "uncertain"
    assert v["includes_outside"] is False
    assert [c["code"] for c in v["candidates"]] == ["EE", "FF"]
    assert [c["code"] for c in v["position_in"]] == ["EE", "FF"]
    # A point in no polygon near an UNSHARED (coast-like) edge is still outside.
    off = attr(bnd, south_of_aa(1))
    assert off["position_in"] == [] and off["includes_outside"] is True


def test_track_set_fix_in_two_polygons_enters_both(bnd):
    """WR-01 / CR-01: a fix inside two polygons entered both; neither is near-boundary."""
    tilted, neither, both = _tilted_shared_edge_points()
    for fix in (both, neither):
        t = geo.track_set([fix], boundaries=tilted)
        assert [(e["code"], e["near_boundary"]) for e in t["entries"]] == [
            ("EE", False),
            ("FF", False),
        ]
        assert t["outside_fixes"] == 0


def test_attribute_radius_adds_position_error(bnd):
    point = inside_aa_from_shared(400)
    wide = attr(bnd, point, 300)
    assert (wide["kind"], codes(wide)) == ("uncertain", ["AA", "BB"])
    assert wide["radius_m"] == 550 == wide["position_err_m"] + wide["tolerance_m"]
    narrow = attr(bnd, point, 0)
    assert narrow["kind"] == "state" and narrow["radius_m"] == 250
    # No computed position error (a measured position, WR-02): the tolerance alone applies.
    none = attr(bnd, point, None)
    assert none["radius_m"] == geo.GENERALISATION_TOLERANCE_M
    assert none["position_err_m"] is None and none["kind"] == "state"
    # The tolerance is a parameter (the D-177 track set and tests pass it explicitly).
    assert attr(bnd, point, 0, tolerance_m=450)["kind"] == "uncertain"


def test_attribute_unknown_error_is_never_a_confident_state(bnd):
    """WR-03 (07.3 code review): with the position's own error UNKNOWN (an est_method the
    engine does not write) the verdict never claims ``state``: the containing state is
    named as the only candidate of an ``uncertain`` verdict, because the precision behind
    "no other state is within the radius" is not known."""
    for point in (AA_IN, inside_aa_from_shared(400)):
        v = attr(bnd, point, None, error_known=False)
        assert v["kind"] == "uncertain", point
        assert (v["code"], codes(v)) == ("AA", ["AA"])
        assert v["includes_outside"] is False
        assert v["position_err_m"] is None
        assert v["radius_m"] == geo.GENERALISATION_TOLERANCE_M
        assert geo.rank(v) == "1:AA"
        # The same position with a known error is a confident state.
        assert attr(bnd, point, None)["kind"] == "state"
    # Arms that were never state are unchanged by the flag.
    for point in (inside_aa_from_shared(100), SLIVER_MID, south_of_aa(100), FAR):
        assert attr(bnd, point, None, error_known=False) == attr(bnd, point, None), point


def test_attribute_vocabulary_is_closed(bnd):
    points = [
        AA_IN,
        BB_IN,
        CC_IN,
        DD_IN,
        HOLE,
        SLIVER_MID,
        FAR,
        (11, MID_LAT),
        (10, 41),
        inside_aa_from_shared(100),
        inside_aa_from_south(100),
        south_of_aa(100),
    ]
    seen = set()
    for point in points:
        for err in (0, 60, 813):
            v = attr(bnd, point, err)
            assert v["kind"] in geo.GEO_KINDS
            assert tuple(v) == geo.ROW_KEYS
            seen.add(v["kind"])
            if v["kind"] == "uncertain":
                assert len(v["candidates"]) + v["includes_outside"] >= 2
    assert seen == {"state", "uncertain", "outside_us"}


# --- D-175 / D-176: unknown names its cause ---------------------------------------------


def test_unknown_carries_its_cause():
    for cause in ("never_sighted", "not_placed", "no_track"):
        v = geo.unknown(cause)
        assert v == {
            "kind": "unknown",
            "code": None,
            "name": None,
            "candidates": [],
            "position_in": [],
            "includes_outside": False,
            "radius_m": None,
            "position_err_m": None,
            "tolerance_m": None,
            "cause": cause,
        }
    with pytest.raises(ValueError):
        geo.unknown("nearest")  # D-175: never a nearest-state guess


# --- D-181: rank --------------------------------------------------------------------------


def test_rank_orders_d181(bnd):
    state = attr(bnd, AA_IN)
    both = attr(bnd, inside_aa_from_shared(100))
    coast = attr(bnd, inside_aa_from_south(100))
    sliver = attr(bnd, SLIVER_MID)
    outside = attr(bnd, FAR)
    unknown = geo.unknown("never_sighted")
    assert geo.rank(state) == "0:AA"
    assert geo.rank(both) == "1:AA/BB"
    assert geo.rank(coast) == "1:AA/outside"
    assert geo.rank(sliver) == "1:BB/DD/outside"
    assert geo.rank(outside) == "2"
    assert geo.rank(unknown) is None
    mixed = [outside, sliver, attr(bnd, DD_IN), coast, state, both, attr(bnd, BB_IN)]
    ranks = sorted(geo.rank(v) for v in mixed)
    assert ranks == [
        "0:AA",
        "0:BB",
        "0:DD",
        "1:AA/BB",
        "1:AA/outside",
        "1:BB/DD/outside",
        "2",
    ]


def test_row_view_is_exactly_row_keys(bnd):
    v = attr(bnd, inside_aa_from_shared(100))
    v_extra = dict(v, lat=1, lon=2)
    view = geo.row_view(v_extra)
    assert tuple(view) == geo.ROW_KEYS
    assert "lat" not in view and "lon" not in view
    assert geo.row_view(geo.unknown("no_track"))["cause"] == "no_track"


# --- D-174: the equirectangular bound, measured then pinned --------------------------------


def _destination(lat, lon, bearing, metres):
    """The spherical direct formula: the point `metres` from (lat, lon) along `bearing`."""
    p1, l1, t, dr = (
        math.radians(lat),
        math.radians(lon),
        math.radians(bearing),
        metres / geo.R,
    )
    p2 = math.asin(
        math.sin(p1) * math.cos(dr) + math.cos(p1) * math.sin(dr) * math.cos(t)
    )
    l2 = l1 + math.atan2(
        math.sin(t) * math.sin(dr) * math.cos(p1),
        math.cos(dr) - math.sin(p1) * math.sin(p2),
    )
    return math.degrees(p2), math.degrees(l2)


def test_equirect_bound_measured_then_pinned():
    from engine.interpolate import hav

    worst = {}
    lon0 = 10
    for lat0 in range(10, 72):
        for bearing in range(0, 360, 15):
            for d in (500, 1000, 2000, 5000, 10000):
                lat, lon = _destination(lat0, lon0, bearing, d)
                err = abs(
                    geo.local_distance_m(lon0, lat0, lon, lat)
                    - hav(lat0, lon0, lat, lon)
                )
                for band, ok in (("le45", lat0 <= 45), ("le71", True)):
                    if ok:
                        worst[(d, band)] = max(worst.get((d, band), 0.0), err)
    # Measured 2026-10-01 (07.3-02 SUMMARY): 0.1177 m / 0.3420 m / 0.0856 %. Pins, never re-pin.
    for d in (500, 1000, 2000):
        assert worst[(d, "le45")] <= 0.15, (d, worst[(d, "le45")])
        assert worst[(d, "le71")] <= 0.40, (d, worst[(d, "le71")])
    for d in (500, 1000, 2000, 5000, 10000):
        assert worst[(d, "le71")] / d <= 0.001, (d, worst[(d, "le71")])
    # Anti-vacuity: the projection is not exact, and it is the same scale near() uses.
    assert worst[(10000, "le71")] > 0
    assert geo.local_distance_m(lon0, 40, lon0, 40 + m_lat(1000)) == pytest.approx(1000)


# --- RESEARCH Pitfall 6: a pathological radius stays bounded ---------------------------------


def test_pathological_radius_is_bounded(bnd):
    """A huge position error cannot turn near() into a globe walk (RESEARCH Pitfall 6).

    10,000 km is the plan's row. On a fast machine the UNCAPPED walk at 10,000 km still
    finishes inside 2 s (measured 0.92 s, 07.3-02), so a 30,000 km row (uncapped: 8.3 s)
    is what makes the cap observable."""
    import time

    for position_err_m in (10_000_000, 30_000_000):
        start = time.perf_counter()
        v = attr(bnd, AA_IN, position_err_m)
        elapsed = time.perf_counter() - start
        assert v["kind"] == "uncertain"
        assert v["code"] == "AA"
        assert codes(v) == ["AA", "BB", "CC", "DD"]
        assert elapsed < 2, (position_err_m, elapsed)


# --- D-177 (amended 2026-10-01): the track state set, states only ---------------------------


def entry(code, near=False):
    names = {"AA": "Alpha Territory", "BB": "Beta Territory", "DD": "Delta Territory"}
    return {"code": code, "name": names[code], "near_boundary": near, "outside": False}


OUTSIDE_ENTRY = {"code": None, "name": None, "near_boundary": False, "outside": True}


def track(bnd, fixes, **kw):
    return geo.track_set(fixes, boundaries=bnd, **kw)


def test_track_set_first_entry_order(bnd):
    t = track(bnd, [AA_IN, AA_IN, BB_IN, AA_IN, BB_IN])
    assert tuple(t) == geo.TRACK_KEYS
    assert t == {
        "kind": "states",
        "entries": [entry("AA"), entry("BB")],
        "fixes": 5,
        "near_boundary_fixes": 0,
        "outside_fixes": 0,
        "tolerance_m": 250,
    }
    assert all(tuple(e) == geo.ENTRY_KEYS for e in t["entries"])


def test_track_set_reverse_order(bnd):
    t = track(bnd, [BB_IN, AA_IN])
    assert [e["code"] for e in t["entries"]] == ["BB", "AA"]


def test_track_set_near_boundary_marks_the_neighbour_only(bnd):
    """CR-01 (07.3 code review): the fix lies INSIDE AA, so AA was entered, not approached.

    Only BB, which the fix is within the tolerance of without being inside, is marked
    near-boundary. Before the fix both were, so the heading line said the track "only came
    within" a state it was inside."""
    t = track(bnd, [inside_aa_from_shared(100)])
    assert t["entries"] == [entry("AA"), entry("BB", near=True)]
    assert t["near_boundary_fixes"] == 1
    assert t["fixes"] == 1


def test_track_set_containing_state_is_entered_even_when_first_seen_near(bnd):
    """CR-01: an entry first created near-boundary (a fix outside it) becomes entered once a
    near-boundary fix lies inside it, and a state no fix is inside stays near-boundary."""
    # A fix inside BB, 100 m from AA: BB entered, AA only near (candidates in code order).
    t = track(bnd, [inside_aa_from_shared(-100)])
    assert t["entries"] == [entry("AA", near=True), entry("BB")]
    # A later fix inside AA upgrades AA in place.
    t = track(bnd, [inside_aa_from_shared(-100), inside_aa_from_shared(100)])
    assert t["entries"] == [entry("AA"), entry("BB")]
    assert t["near_boundary_fixes"] == 2
    # A fix in no polygon (just outside AA's coast-like edge) enters nothing.
    t = track(bnd, [south_of_aa(100), inside_aa_from_south(100)])
    assert t["entries"] == [entry("AA")]


def test_track_set_near_entry_upgrades_in_place(bnd):
    t = track(bnd, [inside_aa_from_shared(100), AA_IN])
    assert t["entries"] == [entry("AA"), entry("BB", near=True)]
    assert t["near_boundary_fixes"] == 1


def test_track_set_states_only_near_coast(bnd):
    # CR-01: the fix is inside AA, so AA is entered; still no outside entry.
    t = track(bnd, [inside_aa_from_south(100)])
    assert t["entries"] == [entry("AA")]
    assert t["near_boundary_fixes"] == 1
    assert t["outside_fixes"] == 0
    # The same holds just OUTSIDE the coast: near AA, so uncertain, never an outside entry.
    t = track(bnd, [south_of_aa(100)])
    assert t["entries"] == [entry("AA", near=True)]
    assert t["outside_fixes"] == 0


def test_track_set_outside_only_when_actually_outside(bnd):
    far = (13 + m_lon(50000), MID_LAT)
    t = track(bnd, [AA_IN, far, far, BB_IN])
    assert t["entries"] == [entry("AA"), OUTSIDE_ENTRY, entry("BB")]
    assert t["outside_fixes"] == 2
    assert t["fixes"] == 4


def test_track_set_sliver_fix_contributes_states_not_outside(bnd):
    t = track(bnd, [SLIVER_MID])
    assert t["entries"] == [entry("BB", near=True), entry("DD", near=True)]
    assert t["outside_fixes"] == 0


def test_track_set_empty_track(bnd):
    t = track(bnd, [])
    assert t["entries"] == [] and t["fixes"] == 0
    assert t["near_boundary_fixes"] == 0 and t["outside_fixes"] == 0
    assert t["kind"] == "states"
    # A generator is consumed once, in order.
    assert track(bnd, iter([BB_IN, AA_IN]))["fixes"] == 2


def test_track_set_names_come_from_the_file(bnd):
    t = track(bnd, [AA_IN, BB_IN, CC_IN, DD_IN], tolerance_m=100)
    assert [e["code"] for e in t["entries"]] == ["AA", "BB", "CC", "DD"]
    for e in t["entries"]:
        assert e["name"] == bnd.names[e["code"]]
    assert t["tolerance_m"] == 100
