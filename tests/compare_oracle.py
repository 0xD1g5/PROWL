"""Naive full-scan coverage oracle for backend.compare, with its OWN geometry (review WR-06).

Nothing here is imported from ``backend.compare``: not the projection, not the
point-to-segment distance, not the m/s-to-mph factor. Every exact distance is computed in
a local equirectangular frame centred on the QUERY point's own latitude, where the
classifier projects once per drive around the median fix. The two agree to well under a
metre over a drive the size of ref-drive's, so callers that need an exact reason either skip
points within ``MARGIN_M`` of R or rely on fixtures that keep every decisive distance
outside it.

Only the rule constants are shared, because they ARE the rule: ``GPS_GAP_S`` (the
drawn-track gap) and the engine's ``MAX_IMPLIED_MPH`` and ``hav``.
"""

import math

from backend.queries import GPS_GAP_S
from engine.interpolate import MAX_IMPLIED_MPH, hav

#: metres per degree of latitude, and m/s to mph: this oracle's own copies.
_M_PER_DEG = 111320.0
_MS_TO_MPH = 2.23694

#: How close to R a distance may be before the two projections could disagree.
MARGIN_M = 2.0


def _segments(fixes):
    """``(driven, hole)`` lists of ``((lat, lon), (lat, lon))`` under D-445 and D-450.

    A fix is driven only as an endpoint of a driven step; there is no per-fix segment.
    """
    driven, hole = [], []
    for i in range(1, len(fixes)):
        t0, la0, lo0 = fixes[i - 1]
        t1, la1, lo1 = fixes[i]
        dt = t1 - t0
        ok = 0 < dt <= GPS_GAP_S
        if ok:
            ok = hav(la0, lo0, la1, lo1) / dt * _MS_TO_MPH <= MAX_IMPLIED_MPH
        (driven if ok else hole).append(((la0, lo0), (la1, lo1)))
    return driven, hole


def _boxed(segs):
    """Each segment with its lat/lon bounding box, for a conservative skip."""
    return [
        (min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), a, b)
        for a, b in segs
    ]


_CACHE = {}


def _cached(fixes):
    """Boxed segments and the largest |lat| for ``fixes``, built once per list object."""
    hit = _CACHE.get(id(fixes))
    if hit is None or hit[0] is not fixes:
        driven, hole = _segments(fixes)
        max_abs_lat = max(abs(f[1]) for f in fixes)
        _CACHE.clear()
        _CACHE[id(fixes)] = (fixes, _boxed(driven), _boxed(hole), max_abs_lat)
        hit = _CACHE[id(fixes)]
    return hit[1:]


def _local_distance(lat, lon, kx, a, b):
    """Metres from (lat, lon) to segment a-b in a frame centred on the query point.

    ``kx`` is metres per degree of longitude at the query's own latitude.
    """
    ax, ay = (a[1] - lon) * kx, (a[0] - lat) * _M_PER_DEG
    bx, by = (b[1] - lon) * kx, (b[0] - lat) * _M_PER_DEG
    vx, vy = bx - ax, by - ay
    vv = vx * vx + vy * vy
    s = 0.0 if vv == 0.0 else max(0.0, min(1.0, -(ax * vx + ay * vy) / vv))
    return math.hypot(ax + s * vx, ay + s * vy)


def _min_scan(lat, lon, segs, max_abs_lat):
    """Minimum distance over EVERY segment; a degree-space lower bound skips the exact call.

    The skip converts the best distance so far to degrees, using the smallest metres per
    degree of longitude in play (at the largest |lat|), so it never discards a segment
    that could be closer.
    """
    best = math.inf
    dlat = dlon = math.inf
    kx = _M_PER_DEG * math.cos(math.radians(lat))
    kx_min = _M_PER_DEG * math.cos(math.radians(max(max_abs_lat, abs(lat))))
    for lat_lo, lat_hi, lon_lo, lon_hi, a, b in segs:
        if (
            lat_lo - lat >= dlat
            or lat - lat_hi >= dlat
            or lon_lo - lon >= dlon
            or lon - lon_hi >= dlon
        ):
            continue
        d = _local_distance(lat, lon, kx, a, b)
        if d < best:
            best = d
            dlat = best / _M_PER_DEG
            dlon = best / kx_min
    return None if best == math.inf else best


def naive_min_distances(fixes, lat, lon):
    """(min distance to a driven segment, min distance to a hole chord); None if absent."""
    if not fixes:
        return (None, None)
    driven, hole, max_abs_lat = _cached(fixes)
    return (
        _min_scan(lat, lon, driven, max_abs_lat),
        _min_scan(lat, lon, hole, max_abs_lat),
    )


def naive_reason(fixes, radius_m, lat, lon, *, has_track=True):
    if not has_track or not fixes:
        return "no_track"
    dd, dh = naive_min_distances(fixes, lat, lon)
    if dd is not None and dd <= radius_m:
        return "covered"
    if dh is not None and dh <= radius_m:
        return "track_gap"
    return "out_of_radius"


def near_boundary(fixes, radius_m, lat, lon):
    """True when a decisive distance sits within ``MARGIN_M`` of R (projection-sensitive)."""
    return any(
        d is not None and abs(d - radius_m) <= MARGIN_M
        for d in naive_min_distances(fixes, lat, lon)
    )
