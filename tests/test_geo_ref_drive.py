"""ref-drive pins for the geographic attribution rule (GEO-01 / GEO-02, D-171..D-177).

The figures below are the operator-confirmed pins of 2026-10-01 at the bundled Census
``cb_2025_us_state_500k`` set with its 250 m generalisation tolerance: the pure rule in
``backend/geo.py`` run over every ref-drive AP's stored estimate and over every
GPS fix of the session's own track. They are the regression gate for attribution, in the
sense ``tests/real/test_ref_drive_regression.py`` states for positioning: the number in the test is
the ground truth, and a failure means the rule or the data changed. Investigate the change;
never "fix" a failure by editing the expected value.

Every subject is selected BY RULE at runtime (a SQL predicate, a verdict predicate or a
geometric predicate over the loaded boundary file), never by address or coordinate; no
capture identifier and no coordinate literal is written in this file, and assertion
messages carry counts and codes only. The shared ``ref_drive`` database is only read: the
module fixture opens its own read-only connection and issues SELECTs (T-07.3-11).

These rows characterise a rule Plan 02 already implements (the 07.2-03 precedent): they may
pass on first run, so each pin family was proven able to fail by a mutation (07.3-03
SUMMARY).
"""

import gzip
import itertools
import json
import math

from backend import geo

# --- D-171 / D-172: the AP pins ---------------------------------------------------------


# --- D-175: the unknown split -----------------------------------------------------------


# --- D-177: fixes and the track set -----------------------------------------------------


# --- D-174: the projection error at ref-drive's own latitudes --------------------------------


# --- the 250 m pin has measured margin (documentation-level guard, not a re-pin) --------


# --- the real bundled file, probed at points derived at runtime (Pitfall 4) -------------
#
# Every point below is computed from the loaded boundary file: a segment chosen by a
# deterministic rule, offset along its normal in local metres. No coordinate is written.

#: D-169: DC and the five territories, each a US entity with its own code.
TERRITORIES = ("DC", "PR", "AS", "GU", "MP", "VI")

#: The farthest reach of a +/-260 m probe: offset plus the 250 m tolerance radius, with
#: margin. The straightness check covers every boundary segment within this distance.
STRAIGHT_REACH_M = 600

#: Colinearity slack: the +260 m probe stays >= 255 m from every boundary, still > 250 m.
COLINEAR_SLACK_M = 5


def _scales(lat):
    """Metres per degree of longitude and latitude at `lat`: the projection geo uses."""
    return geo.R * math.pi / 180 * math.cos(math.radians(lat)), geo.R * math.pi / 180


def _offset(lon, lat, ux, uy, metres):
    """The point `metres` from (lon, lat) along the local-metre unit vector (ux, uy)."""
    kx, ky = _scales(lat)
    return lon + ux * metres / kx, lat + uy * metres / ky


def _segments_in_order(boundaries):
    """Every indexed segment, deterministically: cells sorted, then index position."""
    cells = boundaries._seg_cells
    for cell in sorted(cells):
        yield from cells[cell]


def _segment_geometry(ax, ay, bx, by):
    """Midpoint, length (m) and unit normal (local metres at the midpoint)."""
    mx, my = (ax + bx) / 2, (ay + by) / 2
    kx, ky = _scales(my)
    dx, dy = (bx - ax) * kx, (by - ay) * ky
    length = math.hypot(dx, dy)
    if length == 0:
        return mx, my, 0.0, (0.0, 0.0)
    return mx, my, length, (-dy / length, dx / length)


def _segments_near(boundaries, lon, lat, metres):
    """Every indexed segment with any point within `metres` of (lon, lat), in local metres."""
    kx, ky = _scales(lat)
    dlon, dlat = metres / kx, metres / ky
    step = geo.CELL_DEG
    seen = set()
    out = []
    for gx in range(
        math.floor((lon - dlon) / step), math.floor((lon + dlon) / step) + 1
    ):
        for gy in range(
            math.floor((lat - dlat) / step), math.floor((lat + dlat) / step) + 1
        ):
            for seg in boundaries._seg_cells.get((gx, gy), ()):
                if seg in seen:
                    continue
                seen.add(seg)
                _fi, ax, ay, bx, by, _shared = seg
                ax, ay = (ax - lon) * kx, (ay - lat) * ky
                bx, by = (bx - lon) * kx, (by - lat) * ky
                dx, dy = bx - ax, by - ay
                length2 = dx * dx + dy * dy
                t = (
                    0.0
                    if length2 == 0
                    else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
                )
                if math.hypot(ax + t * dx, ay + t * dy) <= metres:
                    out.append(seg)
    return out


def _straight_around(boundaries, seg, mx, my, normal):
    """True when every segment within STRAIGHT_REACH_M lies on `seg`'s line within slack."""
    kx, ky = _scales(my)
    _fi, ax, ay, _bx, _by, _shared = seg
    nx, ny = normal
    for other in _segments_near(boundaries, mx, my, STRAIGHT_REACH_M):
        _ofi, oax, oay, obx, oby, _oshared = other
        for px, py in ((oax, oay), (obx, oby)):
            perp = abs((px - ax) * kx * nx + (py - ay) * ky * ny)
            if perp > COLINEAR_SLACK_M:
                return False
    return True


def _select_shared_edge(boundaries):
    """The first shared, >= 300 m, isolated and straight segment, and how many were examined."""
    examined = 0
    for seg in _segments_in_order(boundaries):
        fi, ax, ay, bx, by, shared = seg
        if not shared:
            continue
        mx, my, length, normal = _segment_geometry(ax, ay, bx, by)
        if length < 300:
            continue
        examined += 1
        codes, unshared = boundaries.near(mx, my, 1000)
        if len(codes) != 2 or unshared or boundaries._codes[fi] not in codes:
            continue
        if _straight_around(boundaries, seg, mx, my, normal):
            return seg, codes, mx, my, normal, examined
    return None, None, None, None, None, examined


def test_real_file_shared_edge_both_sides():
    boundaries = geo.load()
    seg, codes, mx, my, normal, examined = _select_shared_edge(boundaries)
    assert seg is not None, (
        "no shared segment >= 300 m with exactly two features within 1,000 m and a"
        f" straight 600 m neighbourhood (examined {examined})"
    )
    assert _straight_around(boundaries, seg, mx, my, normal)
    nx, ny = normal
    sides = []
    for sign in (1, -1):
        lon, lat = _offset(mx, my, nx, ny, sign * 260)
        verdict = geo.attribute(lon, lat, 0)
        assert verdict["kind"] == "state", (
            sign,
            verdict["kind"],
            verdict["candidates"],
        )
        sides.append(verdict["code"])
    assert sides[0] != sides[1]
    assert set(sides) == set(codes)
    for sign in (1, -1):
        lon, lat = _offset(mx, my, nx, ny, sign * 240)
        verdict = geo.attribute(lon, lat, 0)
        assert verdict["kind"] == "uncertain", (sign, verdict["kind"])
        assert {c["code"] for c in verdict["candidates"]} == set(codes)
        assert len(verdict["candidates"]) == 2
        assert verdict["includes_outside"] is False


def test_real_file_offshore_is_outside_us():
    boundaries = geo.load()
    found = 0
    for fi, ax, ay, bx, by, shared in _segments_in_order(boundaries):
        if shared:
            continue
        mx, my, length, (nx, ny) = _segment_geometry(ax, ay, bx, by)
        if length < 20:
            continue
        code = boundaries._codes[fi]
        inward = [
            sign
            for sign in (1, -1)
            if code in boundaries.contains(*_offset(mx, my, nx, ny, sign * 10))
        ]
        if len(inward) != 1:
            continue
        lon, lat = _offset(mx, my, nx, ny, -inward[0] * 50_000)
        if boundaries.contains(lon, lat) or boundaries.near(lon, lat, 250)[0]:
            continue
        verdict = geo.attribute(lon, lat, 0)
        assert verdict["kind"] == "outside_us", verdict["kind"]
        assert verdict["candidates"] == [] and verdict["code"] is None
        assert geo.rank(verdict) == "2"
        found += 1
        break
    assert found == 1, (
        "no unshared segment whose 50 km outward offset is clear of every entity"
    )


def _largest_polygons():
    """Each code's largest polygon (outer ring, by shoelace area in degrees), from the file."""
    with gzip.open(geo.DATA_FILE, "rb") as fh:
        fc = json.load(fh)
    out = {}
    for feature in fc["features"]:
        best = None
        for poly in feature["geometry"]["coordinates"]:
            ring = poly[0]
            area = abs(
                sum(
                    x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in itertools.pairwise(ring)
                )
            )
            if best is None or area > best[0]:
                best = (area, ring)
        out[feature["properties"]["usps"]] = best[1]
    return out


def _interior_point(boundaries, code, ring, steps=60):
    """A grid point (centre outward) inside `code` alone and 250 m clear of every edge.

    Returns ``(point, clear)``: the first clear point, or else the nearest-to-centre point
    contained by `code` alone with ``clear`` False, or ``(None, False)``.
    """
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    grid = [
        (x0 + (x1 - x0) * (i + 0.5) / steps, y0 + (y1 - y0) * (j + 0.5) / steps)
        for i in range(steps)
        for j in range(steps)
    ]
    grid.sort(key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, p))
    fallback = None
    for lon, lat in grid:
        if boundaries.contains(lon, lat) != {code}:
            continue
        if fallback is None:
            fallback = (lon, lat)
        if boundaries.near(lon, lat, geo.GENERALISATION_TOLERANCE_M) == (
            frozenset(),
            False,
        ):
            return (lon, lat), True
    return fallback, False


def test_real_file_territories_have_their_own_code():
    boundaries = geo.load()
    polygons = _largest_polygons()
    for code in TERRITORIES:
        point, clear = _interior_point(boundaries, code, polygons[code])
        assert point is not None and clear, (code, "no interior point 250 m clear")
        verdict = geo.attribute(*point, 0)
        assert verdict["kind"] == "state", (code, verdict["kind"])
        assert verdict["code"] == code
        assert verdict["name"] == boundaries.names[code]
    assert boundaries.names["DC"] == "District of Columbia"


def test_real_file_every_entity_reachable():
    boundaries = geo.load()
    polygons = _largest_polygons()
    assert len(polygons) == 56
    reachable = set()
    for code, ring in polygons.items():
        point, clear = _interior_point(boundaries, code, ring)
        assert point is not None, (code, "no grid point inside its largest polygon")
        verdict = geo.attribute(*point, 0)
        assert verdict["kind"] != "outside_us", code
        if clear:
            assert (verdict["kind"], verdict["code"]) == ("state", code)
        else:
            assert verdict["kind"] == "uncertain", code
            assert code in {c["code"] for c in verdict["candidates"]}
        reachable.add(code)
    assert len(reachable) == 56


# --- 07.3-06: the read path agrees with the pure rule (07.2-08 agreement precedent) -----
#
# The figures above are the PURE rule over stored estimates. The rows below prove the
# served path -- ``queries._geo_classifier`` and ``queries.networks_page`` -- reproduces
# them exactly. A disagreement is diagnosed, never re-pinned.
