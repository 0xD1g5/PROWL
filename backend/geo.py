"""PROWL geographic attribution rule: which US state (or territory) a position lies in.

This module holds THE attribution rule (GEO-01, GEO-02; D-170): the closed vocabularies, the
indexed boundary set and the functions that turn a position and its error into a verdict.
Every surface that shows a state calls it: ``backend/queries.py``'s row verdicts, the State
sort rank and a session's track state set in Phase 07.3, then 07.4 and 10.1. Because the rule
is stated once, a heading line, a table cell and a report figure cannot disagree.

Decisions implemented: D-166..D-169 (the bundled Census cb_2025_us_state_500k set, 56
entities: 50 states, DC and five territories), D-170 (one pure stdlib module, decided at read
time), D-171 (the closed vocabulary state / uncertain / outside_us / unknown, never
substituted), D-172 (the uncertainty radius is the position's own error plus the file's
declared generalisation tolerance; every entity whose boundary lies within it is a
candidate), D-173 (a shared edge or a sliver is uncertain naming every candidate, never
tie-broken; a point in no polygon but near one is uncertain, never snapped), D-174 (metres
from a local equirectangular projection at the query latitude, error measured against
``engine.interpolate.hav`` in the tests), D-175 / D-176 (the unknown arm names its cause),
D-177 (a track's state set in order of first entry), and the operator confirmations of
2026-10-01: the 500k scale with a 250 m tolerance, outside US kept as computed, and the track
set listing STATES only (outside US only for a fix actually outside every boundary).

Data: ``backend/data/us_states_500k.geojson.gz`` (gzipped 5-decimal GeoJSON, properties
usps / name / geoid, MultiPolygon in lon/lat) and its provenance manifest
``us_states_500k.manifest.json``, both produced by ``scripts/build_state_boundaries.py``. The
manifest's ``generalisation_tolerance_m`` equals ``GENERALISATION_TOLERANCE_M`` (pinned by
``tests/test_geo_data.py``).

It imports nothing from ``engine/`` (D-37: the D-174 test compares against
``engine.interpolate.hav``; this module does not) and no network-capable module (D-170; an
AST census with a positive control proves it). It stores nothing (the D-149 pattern): a
verdict is a function of the stored position and the bundled file. The process-level index
and the segment-free-cell owner cache are derived purely from the bundled file and hold no
capture data (RESEARCH A5).

Known limitation (RESEARCH Pitfall 7): Alaska's Aleutian polygons are split at +/-180 degrees
of longitude; a radius that crosses the antimeridian does not see the other side's edges.
Nothing in the fixture is there.
"""

import collections
import functools
import gzip
import itertools
import json
import math
import pathlib

# D-171: the four attribution kinds, every one distinct, never substituted.
GEO_KINDS = ("state", "uncertain", "outside_us", "unknown")

# D-175 / D-176: why a position is unknown. Never a nearest-state guess.
GEO_CAUSES = ("never_sighted", "not_placed", "no_track")

# D-177 / D-176: the kinds of a session's track state set.
TRACK_KINDS = ("states", "no_track")

# D-168 resolved (operator 2026-10-01): the bundled 500k file's generalisation tolerance in
# metres. Equal to the manifest's generalisation_tolerance_m (tests/test_geo_data.py).
GENERALISATION_TOLERANCE_M = 250

# D-174: the earth radius engine/interpolate.py hav uses, so the two distances agree.
R = 6371000.0

# RESEARCH Pattern 1: the segment grid's cell size in degrees (about 5.5 km north-south).
CELL_DEG = 0.05

# engine/oui.py idiom: the data lives beside the module, never at a working-directory path.
DATA_FILE = pathlib.Path(__file__).parent / "data" / "us_states_500k.geojson.gz"
MANIFEST_FILE = pathlib.Path(__file__).parent / "data" / "us_states_500k.manifest.json"

# RESEARCH Pattern 5: the row surface of a verdict. No coordinate is ever re-exposed.
ROW_KEYS = (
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

# D-177 / UI-SPEC section 3: the track state set's surface.
TRACK_KEYS = (
    "kind",
    "entries",
    "fixes",
    "near_boundary_fixes",
    "outside_fixes",
    "tolerance_m",
)

# D-177: one entry of the track state set.
ENTRY_KEYS = ("code", "name", "near_boundary", "outside")

_DEG = math.pi / 180

# A segment is registered in every cell its bounding box, widened by this many degrees,
# overlaps, so a segment lying on a cell line within float rounding is seen by both cells.
_CELL_PAD = 1e-9

# WR-01 (07.3 code review): a point in no polygon within this many metres of a SHARED edge
# and of no unshared one lies on a land state line, where the two polygons' opposite-
# winding ray casts can both miss through float rounding. It is contained by every side
# (1 mm is far below the file's 5-decimal vertex precision, about 1 m, so it only ever
# catches a rounding artefact, never a real gap between two states).
_ON_EDGE_M = 1e-3


def _cell(lon, lat):
    return (math.floor(lon / CELL_DEG), math.floor(lat / CELL_DEG))


def _cell_range(x0, y0, x1, y1):
    return (
        range(math.floor(x0 / CELL_DEG), math.floor(x1 / CELL_DEG) + 1),
        range(math.floor(y0 / CELL_DEG), math.floor(y1 / CELL_DEG) + 1),
    )


def _in_ring(ring, x, y):
    """Even-odd ray cast: is (x, y) inside the closed ring?"""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _scales(lat):
    """Metres per degree of longitude and of latitude at `lat` (equirectangular, D-174)."""
    return R * _DEG * math.cos(lat * _DEG), R * _DEG


class Boundaries:
    """The indexed boundary set: containment and edge proximity for a lon/lat point.

    Built once from a FeatureCollection of the Plan 01 shape (properties usps / name / geoid,
    MultiPolygon geometry). Three indexes (RESEARCH Pattern 1):

    * a 1-degree grid of per-polygon bounding boxes, for containment;
    * a ``CELL_DEG`` grid of boundary segments ``(feature index, ax, ay, bx, by, shared)``,
      for edge proximity; an edge is *shared* when its unordered endpoint pair appears in two
      or more features (a state line), unshared otherwise (a coast or an international line);
    * a cache of the owner of each segment-free cell: no boundary crosses such a cell, so
      every point in it has the containment of the cell's centre.
    """

    def __init__(self, feature_collection):
        self._codes = []
        self.names = {}
        edges = collections.defaultdict(set)
        polygons = []
        for fi, feature in enumerate(feature_collection["features"]):
            props = feature["properties"]
            self._codes.append(props["usps"])
            self.names[props["usps"]] = props["name"]
            for poly in feature["geometry"]["coordinates"]:
                rings = [[(float(x), float(y)) for x, y in ring] for ring in poly]
                polygons.append((fi, rings))
                for ring in rings:
                    for a, b in itertools.pairwise(ring):
                        edges[(a, b) if a <= b else (b, a)].add(fi)

        self._poly_cells = collections.defaultdict(list)
        self._seg_cells = collections.defaultdict(list)
        for fi, rings in polygons:
            xs = [p[0] for p in rings[0]]
            ys = [p[1] for p in rings[0]]
            bbox = (min(xs), min(ys), max(xs), max(ys))
            for gx in range(math.floor(bbox[0]), math.floor(bbox[2]) + 1):
                for gy in range(math.floor(bbox[1]), math.floor(bbox[3]) + 1):
                    self._poly_cells[(gx, gy)].append((fi, bbox, rings))
            for ring in rings:
                for a, b in itertools.pairwise(ring):
                    shared = len(edges[(a, b) if a <= b else (b, a)]) > 1
                    seg = (fi, a[0], a[1], b[0], b[1], shared)
                    gxs, gys = _cell_range(
                        min(a[0], b[0]) - _CELL_PAD,
                        min(a[1], b[1]) - _CELL_PAD,
                        max(a[0], b[0]) + _CELL_PAD,
                        max(a[1], b[1]) + _CELL_PAD,
                    )
                    for gx in gxs:
                        for gy in gys:
                            self._seg_cells[(gx, gy)].append(seg)
        self._cell_owner = {}

    def segment_free(self, lon, lat):
        """True when no boundary segment is registered in the point's cell."""
        return _cell(lon, lat) not in self._seg_cells

    def contains_direct(self, lon, lat):
        """The usps codes whose polygon (outer ring minus holes) contains the point: ray cast."""
        out = set()
        for fi, bbox, rings in self._poly_cells.get(
            (math.floor(lon), math.floor(lat)), ()
        ):
            in_bbox = bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]
            if (
                in_bbox
                and _in_ring(rings[0], lon, lat)
                and not any(_in_ring(hole, lon, lat) for hole in rings[1:])
            ):
                out.add(self._codes[fi])
        return frozenset(out)

    def contains(self, lon, lat):
        """The usps codes containing the point; a segment-free cell answers from its cache."""
        cell = _cell(lon, lat)
        if cell in self._seg_cells:
            return self.contains_direct(lon, lat)
        owner = self._cell_owner.get(cell)
        if owner is None:
            owner = self.contains_direct(
                (cell[0] + 0.5) * CELL_DEG, (cell[1] + 0.5) * CELL_DEG
            )
            self._cell_owner[cell] = owner
        return owner

    def near(self, lon, lat, radius_m):
        """Codes with any boundary edge within `radius_m` metres, and whether an UNSHARED one is.

        Distances are point-to-segment in the local equirectangular projection at `lat`
        (D-174). The walk covers the cells of the radius's bounding rectangle, unless that
        rectangle holds more cells than there are non-empty segment cells: then it iterates
        the non-empty cells with a bounding-box test instead, so a pathological radius cannot
        become a globe walk (RESEARCH Pitfall 6).
        """
        kx, ky = _scales(lat)
        dlon = radius_m / kx if kx > 0 else 360.0
        dlat = radius_m / ky
        gxs, gys = _cell_range(lon - dlon, lat - dlat, lon + dlon, lat + dlat)
        if len(gxs) * len(gys) > len(self._seg_cells):
            lo_x, hi_x = gxs.start, gxs.stop - 1
            lo_y, hi_y = gys.start, gys.stop - 1
            buckets = (
                segs
                for (gx, gy), segs in self._seg_cells.items()
                if lo_x <= gx <= hi_x and lo_y <= gy <= hi_y
            )
        else:
            buckets = (self._seg_cells.get((gx, gy), ()) for gx in gxs for gy in gys)

        r2 = radius_m * radius_m
        hit = set()
        unshared = False
        for segs in buckets:
            for fi, ax, ay, bx, by, shared in segs:
                if fi in hit and (shared or unshared):
                    continue
                ax, ay = (ax - lon) * kx, (ay - lat) * ky
                bx, by = (bx - lon) * kx, (by - lat) * ky
                dx, dy = bx - ax, by - ay
                length2 = dx * dx + dy * dy
                t = (
                    0.0
                    if length2 == 0
                    else max(0.0, min(1.0, -(ax * dx + ay * dy) / length2))
                )
                px, py = ax + t * dx, ay + t * dy
                if px * px + py * py <= r2:
                    hit.add(fi)
                    if not shared:
                        unshared = True
        return frozenset(self._codes[fi] for fi in hit), unshared


@functools.cache
def load():
    """The bundled boundary set, read and indexed once per process. No network (D-170)."""
    with gzip.open(DATA_FILE, "rb") as fh:
        return Boundaries(json.load(fh))


def local_distance_m(lon0, lat0, lon, lat):
    """Metres from (lon0, lat0) to (lon, lat) in the equirectangular projection at lat0.

    The same projection ``Boundaries.near`` uses (D-174). Its error against
    ``engine.interpolate.hav`` is measured and pinned in tests/test_geo_rule.py.
    """
    kx, ky = _scales(lat0)
    return math.hypot((lon - lon0) * kx, (lat - lat0) * ky)


def attribute(
    lon,
    lat,
    position_err_m,
    tolerance_m=GENERALISATION_TOLERANCE_M,
    boundaries=None,
    *,
    error_known=True,
):
    """The D-171 verdict for a position with its error: state, uncertain or outside_us.

    D-172: the uncertainty radius is ``position_err_m`` (the same ceiling-rounded figure the
    table's tier shows) plus ``tolerance_m``; every entity whose boundary lies within it is
    a candidate. ``position_err_m`` None means no error was computed (a measured position,
    WR-02, or an unrecognised est_method): the tolerance alone applies and the verdict
    carries None, never an invented 0 (D-55). Rejected
    alternative: point-only attribution, which would show a position 40 m from a line with a
    60 m error as certainly in one state.

    D-173: a point on a shared edge, at a corner or in a sliver is ``uncertain`` naming every
    candidate, never tie-broken; a point in no polygon but within the radius of one is
    ``uncertain`` naming it with ``includes_outside`` true, never ``outside_us`` and never
    snapped. The outside is the boolean ``includes_outside``, never a pseudo-code among the
    candidates (RESEARCH Pattern 5).

    WR-01 (07.3 code review): ``position_in`` lists every entity the position itself lies
    in, so a title states containment from the server's answer instead of inferring it
    from a null ``name`` (which is null both in no entity and in two). ``code`` / ``name``
    stay set only for exactly one. A point in no polygon within ``_ON_EDGE_M`` of a shared
    edge and of no unshared one sits on a land state line where both ray casts missed by
    float rounding: it is contained by every side, never read as outside.

    WR-03 (07.3 code review): ``error_known=False`` says the position's own error is
    UNKNOWN (an est_method the engine does not write), not merely uncomputed. Then the
    verdict is never ``state``: "no other state is within the radius" needs a radius, so
    the containing state is named as the only candidate of an ``uncertain`` verdict (the
    one arm where an uncertain verdict names fewer than two places). Every other arm is
    unchanged.
    """
    boundaries = boundaries if boundaries is not None else load()
    radius_m = tolerance_m if position_err_m is None else position_err_m + tolerance_m
    own = boundaries.contains(lon, lat)
    if not own:
        edge_codes, edge_unshared = boundaries.near(lon, lat, _ON_EDGE_M)
        if edge_codes and not edge_unshared:
            own = edge_codes
    near_codes, unshared = boundaries.near(lon, lat, radius_m)
    candidates = own | near_codes
    includes_outside = (not own) or unshared
    verdict = {
        "kind": "uncertain",
        "code": None,
        "name": None,
        "candidates": [],
        "position_in": [{"code": c, "name": boundaries.names[c]} for c in sorted(own)],
        "includes_outside": False,
        "radius_m": radius_m,
        "position_err_m": position_err_m,
        "tolerance_m": tolerance_m,
        "cause": None,
    }
    if not candidates:
        verdict["kind"] = "outside_us"
        return verdict
    if len(own) == 1:
        (code,) = own
        verdict["code"], verdict["name"] = code, boundaries.names[code]
    if len(candidates) == 1 and own == candidates and not includes_outside and error_known:
        verdict["kind"] = "state"
        return verdict
    verdict["candidates"] = [
        {"code": code, "name": boundaries.names[code]} for code in sorted(candidates)
    ]
    verdict["includes_outside"] = includes_outside
    return verdict


def unknown(cause):
    """The D-171 unknown verdict: no position, and the D-175 / D-176 cause says why.

    Never a nearest-state guess, never a zero, never blank (D-175, D-09, D-55).
    """
    if cause not in GEO_CAUSES:
        raise ValueError(f"unknown cause {cause!r}; expected one of {GEO_CAUSES}")
    return {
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


def rank(verdict):
    """The D-181 sort key as TEXT: state, then uncertain, then outside US; unknown None.

    ``"0:" + code`` for a state, ``"1:" + "/".join(candidate codes)`` (plus ``"/outside"``)
    for uncertain, ``"2"`` for outside US. BINARY collation plus NULLS LAST gives D-181's
    order in both directions (the D-156 pattern).
    """
    kind = verdict["kind"]
    if kind == "state":
        return "0:" + verdict["code"]
    if kind == "uncertain":
        parts = [c["code"] for c in verdict["candidates"]]
        if verdict["includes_outside"]:
            parts.append("outside")
        return "1:" + "/".join(parts)
    if kind == "outside_us":
        return "2"
    return None


def row_view(verdict):
    """The row surface of a verdict: exactly ``ROW_KEYS``. No coordinate travels."""
    return {key: verdict[key] for key in ROW_KEYS}


def track_set(fixes, tolerance_m=GENERALISATION_TOLERANCE_M, boundaries=None):
    """A session's crossing set from its GPS track, in order of first entry (D-177 amended).

    ``fixes`` is an iterable of ``(lon, lat)`` in time order. Each fix is attributed with
    the file tolerance only (position error 0): a ``state`` fix appends its state on first
    sight, or upgrades an existing near-boundary entry to ``near_boundary`` False in place;
    an ``uncertain`` fix appends each candidate STATE on first sight, marked near-boundary
    unless the fix lies inside it (CR-01: the containing state was entered, so it appends,
    or upgrades in place, with ``near_boundary`` False), and never an outside entry
    (operator 2026-10-01: never merely near the coast); an
    ``outside_us`` fix appends the one outside entry on first sight. So a drive along a
    state line is not mis-summarised as one state.

    The trackless case is NOT decided here (it needs the session row). Plan 05's
    ``queries.track_states`` returns, for a session with no GPS track (D-176)::

        {"kind": "no_track", "entries": [], "fixes": None,
         "near_boundary_fixes": None, "outside_fixes": None, "tolerance_m": None}

    which has exactly ``TRACK_KEYS``, so the two shapes never drift.
    """
    boundaries = boundaries if boundaries is not None else load()
    entries = []
    by_code = {}
    outside_entry = None
    count = near_fixes = outside_fixes = 0
    for lon, lat in fixes:
        count += 1
        verdict = attribute(lon, lat, 0, tolerance_m, boundaries)
        kind = verdict["kind"]
        if kind == "state":
            code = verdict["code"]
            if code in by_code:
                by_code[code]["near_boundary"] = False
            else:
                by_code[code] = _entry(code, boundaries.names[code], False)
                entries.append(by_code[code])
        elif kind == "uncertain":
            near_fixes += 1
            # CR-01 (07.3 code review): the state the fix is INSIDE was entered, not merely
            # approached, so it is never marked near-boundary; only the candidates the fix
            # is within the tolerance of without being inside are.
            # WR-01: every state the fix lies in (two on an exact state line) was entered.
            inside = {c["code"] for c in verdict["position_in"]}
            for candidate in verdict["candidates"]:
                code = candidate["code"]
                if code not in by_code:
                    by_code[code] = _entry(code, candidate["name"], code not in inside)
                    entries.append(by_code[code])
                elif code in inside:
                    by_code[code]["near_boundary"] = False
        else:
            outside_fixes += 1
            if outside_entry is None:
                outside_entry = {
                    "code": None,
                    "name": None,
                    "near_boundary": False,
                    "outside": True,
                }
                entries.append(outside_entry)
    return {
        "kind": "states",
        "entries": entries,
        "fixes": count,
        "near_boundary_fixes": near_fixes,
        "outside_fixes": outside_fixes,
        "tolerance_m": tolerance_m,
    }


def _entry(code, name, near_boundary):
    return {
        "code": code,
        "name": name,
        "near_boundary": near_boundary,
        "outside": False,
    }
