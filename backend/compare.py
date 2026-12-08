"""PROWL cross-session comparison core: pure geometry, band and ordering rules (Phase 18).

This module is the pure classifier for ``/compare`` (D-441). It opens no database and
runs no SQL: every read arrives from ``queries.compare_*`` through the caller. It imports
``MAX_IMPLIED_MPH`` and ``hav`` from ``engine.interpolate`` and ``GPS_GAP_S`` from
``backend.queries`` (D-445), so the coverage corridor is the drawn track less any step
the speed cap rejects, and the speed cap is never re-declared. A fix is driven only as
an endpoint of a driven step (D-450): a speed-cap glitch or a time-isolated fix covers
nothing.

Coverage reads only a drive's real ``gps_fix`` chain (D-432). It never averages a
position (D-434) and takes no signal-strength or sighting-count input (D-436).

Capture bands are strict (D-435): only the letters ``a``, ``b`` and ``g`` are
understood, and case is not folded, so any doubt gives the empty set and the caller
reports ``band_not_captured`` rather than vouching for a band. A drive's bands may come
from its ``session_setup`` row (``band=`` or ``channels=``, D-524) with ``session.band``
as the fallback when no setup keys are present (CLI reports, older DBs). Unknown bands are
never treated as both bands (D-526).

Drive ordering (D-426) is by parsed ``start_utc`` instant then ``session_key``, never id,
name or local time. Doubtful input is refused with :class:`CompareRefusal`.
"""

import datetime
import math

from backend import security_explained
from backend.capture_setup import BAND_LETTERS as _BAND_LETTERS
from backend.capture_text import escape_capture
from backend.limits import COMPARE_HOLE_GRID_MAX_M, COMPARE_RADIUS_DEFAULT_M
from backend.queries import GPS_GAP_S
from backend.query import SECURITY_CLASSES
from cli import tz_offset_from_meta
from engine.interpolate import MAX_IMPLIED_MPH, hav

# D-427: one status per non-randomized BSSID.
STATUSES = (
    "persisting",
    "changed",
    "gone",
    "not_re_surveyed",
    "new",
    "first_observed",
)

# D-460: the display rank for sort=status. A sort order only: it changes no status
# meaning (D-441). Changes first, steady state last.
STATUS_RANK = {
    name: rank
    for rank, name in enumerate(
        ("gone", "new", "changed", "not_re_surveyed", "first_observed", "persisting")
    )
}
if set(STATUS_RANK) != set(STATUSES):
    raise RuntimeError("STATUS_RANK must rank exactly the STATUSES vocabulary")

# D-486, D-505: worse is higher. The twin is frontend/src/map/lens.ts SECURITY_RANK; the
# two literals are pinned equal by tests/test_security_rank_parity.py.
SECURITY_RANK = {
    "none": 0,
    "unknown": 1,
    "enterprise": 2,
    "wpa3": 2,
    "wpa3_transition": 3,
    "wpa2": 4,
    "wpa": 5,
    "open": 6,
    "wep": 7,
}
if set(SECURITY_RANK) != set(SECURITY_CLASSES) | {"none"}:
    raise RuntimeError("SECURITY_RANK must rank exactly the security classes plus none")

#: D-487: the direction vocabulary, also the sort group order (downgrades first).
DIRECTIONS = ("downgrade", "same_tier", "upgrade")
SECURITY_CHANGE_SORT = "security_change"

#: D-504: the headline strips, so no other module holds a status-word constant.
HEADLINE_STRIPS = (
    ("persisting", "changed", "gone", "not_re_surveyed"),
    ("new", "first_observed"),
)

# D-429: the machine-readable coverage reasons.
REASONS = (
    "covered",
    "no_track",
    "out_of_radius",
    "track_gap",
    "band_not_captured",
    "band_unknown",
    "no_position",
    "position_uncertain",
)

# D-430: the randomized filter vocabulary.
RANDOMIZED_MODES = ("exclude", "include", "only")

#: metres per second to miles per hour; engine/interpolate.py:36 holds the same bare
#: literal (2.23694) with no importable name.
MS_TO_MPH = 2.23694

#: Metres per degree of latitude in the local equirectangular projection.
M_PER_DEG = 111320.0


class CompareRefusal(Exception):
    """A refused comparison request: the operand at fault, a message, what is accepted."""

    def __init__(self, operand, message, accepted=None):
        super().__init__(message)
        self.operand = operand
        self.message = message
        self.accepted = accepted


def make_projector(fixes):
    """Return ``project(lat, lon) -> (x_m, y_m)`` centred on the median fix latitude."""
    lats = sorted(f[1] for f in fixes)
    lons = sorted(f[2] for f in fixes)
    n = len(lats)
    lat0 = lats[n // 2] if n else 0.0
    lon0 = lons[n // 2] if n else 0.0
    kx = M_PER_DEG * math.cos(math.radians(lat0))

    def project(lat, lon):
        return ((lon - lon0) * kx, (lat - lat0) * M_PER_DEG)

    return project


def _dist_point_segment(p, a, b):
    """Metres from point ``p`` to segment ``a``-``b`` (all projected (x, y) pairs)."""
    ax, ay = a
    bx, by = b
    px, py = p
    dx = bx - ax
    dy = by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def split_steps(fixes):
    """Split consecutive fix pairs into ``(driven, hole)`` index-pair lists.

    A step is driven only when ``0 < dt <= GPS_GAP_S`` and its implied speed is not above
    ``MAX_IMPLIED_MPH`` (D-432, D-445). Everything else is a hole chord.
    """
    driven = []
    hole = []
    for i in range(1, len(fixes)):
        t0, la0, lo0 = fixes[i - 1]
        t1, la1, lo1 = fixes[i]
        dt = t1 - t0
        ok = 0 < dt <= GPS_GAP_S
        if ok:
            mph = hav(la0, lo0, la1, lo1) / dt * MS_TO_MPH
            ok = mph <= MAX_IMPLIED_MPH
        (driven if ok else hole).append((i - 1, i))
    return driven, hole


class Coverage:
    """Per-drive coverage index over the real ``gps_fix`` chain (D-432, D-434, D-445).

    ``fixes`` is ``[(t_utc, lat, lon)]`` sorted by ``t_utc``. ``reason(lat, lon)`` returns
    ``covered`` (within ``radius_m`` of a driven segment), else ``track_gap`` (within
    ``radius_m`` of a hole chord), else ``out_of_radius``; a drive with no track or no
    fixes gives ``no_track``. A uniform grid of cell size R prefilters segments; each
    segment is registered only in the cells along its own line (WR-03), and a hole
    chord longer than ``COMPARE_HOLE_GRID_MAX_M`` is scanned directly instead.

    Only driven steps are inserted as driven segments (D-450). A fix is driven solely as
    an endpoint of such a step, so a fix the speed cap rejects on every side (a GPS
    glitch) or one isolated in time vouches for no coverage on its own.
    """

    def __init__(self, fixes, radius_m, *, has_track=True):
        self.radius_m = radius_m
        self.has_track = bool(has_track) and len(fixes) > 0
        self._driven = {}
        self._hole = {}
        self._hole_long = []
        if not self.has_track:
            return
        self._project = make_projector(fixes)
        pts = [self._project(f[1], f[2]) for f in fixes]
        driven, hole = split_steps(fixes)
        for i, j in driven:
            self._insert(self._driven, pts[i], pts[j])
        for i, j in hole:
            a, b = pts[i], pts[j]
            if math.hypot(b[0] - a[0], b[1] - a[1]) > COMPARE_HOLE_GRID_MAX_M:
                self._hole_long.append((a, b))
            else:
                self._insert(self._hole, a, b)

    def _cells(self, a, b):
        """Every grid cell that can hold a point within R of segment ``a``-``b``.

        D-479: a segment of length <= R registers every cell of its bounding box
        widened by R. A point within R of the segment lies inside that widened box
        (each coordinate of the point is within R of the segment's coordinate range),
        so its cell, found by the same floor-division as ``_near``, is registered.
        The cost is 9 to 16 cells for a short segment.

        A longer segment keeps the sampled path (WR-03): sampled at a spacing of at
        most R, a point within R of the segment is within R/2 + R = 1.5R of some
        sample, so its cell index is within 2 of that sample's on each axis and the
        5 x 5 block around each sample covers it. That cost is about
        25 * (length / R + 1) cells, never the segment's bounding box.
        """
        r = self.radius_m
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= r:
            x0 = math.floor((min(a[0], b[0]) - r) / r)
            x1 = math.floor((max(a[0], b[0]) + r) / r)
            y0 = math.floor((min(a[1], b[1]) - r) / r)
            y1 = math.floor((max(a[1], b[1]) + r) / r)
            return {(cx, cy) for cx in range(x0, x1 + 1) for cy in range(y0, y1 + 1)}
        n = max(1, math.ceil(length / r))
        cells = set()
        for k in range(n + 1):
            t = k / n
            cx = math.floor((a[0] + t * dx) / r)
            cy = math.floor((a[1] + t * dy) / r)
            for ox in range(-2, 3):
                for oy in range(-2, 3):
                    cells.add((cx + ox, cy + oy))
        return cells

    def _insert(self, grid, a, b):
        for cell in self._cells(a, b):
            grid.setdefault(cell, []).append((a, b))

    def _near(self, grid, p):
        r = self.radius_m
        cell = grid.get((math.floor(p[0] / r), math.floor(p[1] / r)))
        if not cell:
            return False
        return any(_dist_point_segment(p, a, b) <= r for a, b in cell)

    def _near_long_hole(self, p):
        r = self.radius_m
        return any(_dist_point_segment(p, a, b) <= r for a, b in self._hole_long)

    def reason(self, lat, lon):
        if not self.has_track:
            return "no_track"
        p = self._project(lat, lon)
        if self._near(self._driven, p):
            return "covered"
        if self._near(self._hole, p) or self._near_long_hole(p):
            return "track_gap"
        return "out_of_radius"


def parse_capture_bands(text):
    """Bands a ``session.band`` setup string vouches for: a subset of {"2.4", "5"} (D-435)."""
    if not text or not set(text) <= set(_BAND_LETTERS):
        return frozenset()
    return frozenset(_BAND_LETTERS[c] for c in text)


def _bands_source(s):
    """Where a drive's bands came from: "band", "channels" or "unknown" (D-527)."""
    src = s.get("bands_source")
    if src in ("band", "channels", "unknown"):
        return src
    return "band" if s.get("band") else "unknown"


def _session_bands(s):
    """The bands a drive vouches for, from session_setup when present (D-524, D-526, D-537)."""
    src = s.get("bands_source")
    if src in ("band", "channels"):
        toks = (s.get("capture_bands") or "").split(",")
        return frozenset(t for t in toks if t in ("2.4", "5"))
    if src == "unknown":
        return frozenset()
    return parse_capture_bands(s.get("band"))


def _start_instant(text):
    """Aware datetime for an ISO ``start_utc``, or None when absent, unparseable or naive."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt


def _label(session):
    """The raw display text for a drive; every message site wraps it in escape_capture (D-372)."""
    return str(session.get("label") or session.get("name") or session["session_key"])


def unorderable(sessions):
    """The first drive whose ``start_utc`` can't be ordered, or None (D-426, D-498).

    The ONE predicate: :func:`order_drives` refuses on it and the report's compare arm
    names the same drive, so absent, blank, unparseable and naive starts all agree (CR-01).
    """
    return next((s for s in sessions if _start_instant(s.get("start_utc")) is None), None)


def order_drives(sessions, baseline_key=None):
    """Order drives by start instant then ``session_key``; baseline first (D-426)."""
    undated = unorderable(sessions)
    if undated is not None:
        raise CompareRefusal(
            "scope",
            f'Drive "{escape_capture(_label(undated))}" has no start time, so it can\'t be ordered.',
        )
    keyed = [(_start_instant(s.get("start_utc")), s["session_key"], s) for s in sessions]
    keyed.sort(key=lambda k: (k[0], k[1]))
    ordered = [k[2] for k in keyed]
    if baseline_key is not None:
        if baseline_key not in [s["session_key"] for s in ordered]:
            raise CompareRefusal(
                "baseline", "The baseline must be one of the selected drives."
            )
        if ordered and ordered[0]["session_key"] != baseline_key:
            raise CompareRefusal(
                "baseline",
                "The baseline must be the earliest selected drive:"
                f' "{escape_capture(_label(ordered[0]))}".',
            )
    return ordered


# --- classification (D-427..D-438, D-441, D-448, D-449) --------------------------------

#: The closed sort vocabulary for the compare table (T-18-18); the handler refuses others.
COMPARE_SORT_KEYS = (
    "bssid",
    "essid",
    "status",
    "security_class",
    "band",
    "channel",
    "best_power",
    "seen_count",
    SECURITY_CHANGE_SORT,
)

OF_BASELINE = "non-randomized networks in the baseline"
OF_COMPARISON_ONLY = "non-randomized networks seen only in comparison drives"
OF_UNION = "distinct networks across the selected drives"

_TRACK_METHOD = "strongest_sighting"
_INTERP_METHOD = "strongest_interp"
_NATIVE_METHOD = "native_peak"

#: Which observation a cross-session row is drawn from (D-579, amending D-438): the
#: strongest placed tier first. A measured track sighting beats a native Kismet position,
#: which beats an interpolated one. An unknown future method ranks below interpolated, so
#: it can never outrank a tier this table knows.
OBSERVATION_RANK = {"strongest_sighting": 2, "native_peak": 1, "strongest_interp": 0}
_UNKNOWN_METHOD_RANK = -1

# Best doubtful per-drive reason first (D-429).
_DOUBT_PRECEDENCE = ("band_not_captured", "track_gap", "out_of_radius", "no_track")
_SETUP_ATTRS = ("interface", "driver", "hop_ms", "collector")
_SETUP_WORDS = {
    "interface": "interface",
    "driver": "driver",
    "hop_ms": "hop interval",
    "collector": "collector",
}
#: Security classes that are doubt, not evidence (D-451): the engine's parse failure and
#: an absent value. Either side being one of these never makes a row ``changed``.
_UNKNOWN_SECURITY = (None, "unknown")


def security_direction(before, after):
    """downgrade / upgrade / same_tier for a security change; None when it is not one.

    An unknown or NULL side is doubt, not evidence (D-451), and equal classes are no
    change, so both return None.
    """
    if before in _UNKNOWN_SECURITY or after in _UNKNOWN_SECURITY or before == after:
        return None
    b, a = SECURITY_RANK[before], SECURITY_RANK[after]
    if a > b:
        return "downgrade"
    if a < b:
        return "upgrade"
    return "same_tier"


def _placed(row):
    """True when the row carries a usable, unambiguous estimate (D-449)."""
    return (
        row is not None
        and row.get("est_lat") is not None
        and row.get("est_lon") is not None
        and not row.get("ambiguous")
    )


def _choose_observation(rows_by_drive, order):
    """The D-579 observation: best tier by OBSERVATION_RANK, then latest drive (D-438).

    ``rows_by_drive`` is ``{session_id: presence row}`` and ``order`` the ordered session
    dicts. Ambiguous or unplaced rows are skipped and the rule falls through (D-449); with
    nothing placeable the answer is None. "Latest" is position in the D-426 drive order,
    so an equal ``start_utc`` is settled by ``session_key``. The returned dict is one of
    the input rows, never a blend (D-434).
    """
    best = None
    best_rank = None
    for idx, s in enumerate(order):
        row = rows_by_drive.get(s["id"])
        if not _placed(row):
            continue
        rank = (OBSERVATION_RANK.get(row.get("est_method"), _UNKNOWN_METHOD_RANK), idx)
        if best_rank is None or rank > best_rank:
            best, best_rank = row, rank
    return best


#: D-625: the collector-specific fields a comparison is asked to compare per row. A field
#: here is compared only when every drive that saw the BSSID holds a value for it; a drive
#: whose value is n/a or unknown makes the field "not comparable" for that row, never a
#: change and never a variance. A field n/a on every drive is skipped (nothing to compare).
#: Status and the security-change list ignore these fields.
COMPARED_COLLECTOR_FIELDS = ("pmf", "mobile")
# D-656: the not_comparable entry that names a reviewed security category; it is not a
# compared collector field, so it never joins the pinned tuple above.
SECURITY_ENTRY_FIELD = "security_class"

#: D-632: the fields only ONE collector captures, named by the collector_differs entry when
#: the compared drives mix that collector with another. Uptime is deliberately absent: it is
#: a per-AP reading the comparison never uses (D-632).
COLLECTOR_ONLY_FIELDS = ("mobile", "kismet_type")

#: Which collector captures each COLLECTOR_ONLY_FIELDS member (cross-checked against the
#: coverage table by tests/test_parity_compare.py).
_CAPTURING_COLLECTOR = {"mobile": "kismet", "kismet_type": "kismet"}


def _varies(rows):
    """Which of essid, channel and band differ across the drives that saw it (D-428).

    A hidden or empty ESSID is ignored, so hidden-to-revealed is not a variance.
    """
    out = []
    essids = {r["essid"] for r in rows if not r.get("hidden") and r.get("essid")}
    if len(essids) > 1:
        out.append("essid")
    if len({r["channel"] for r in rows if r.get("channel") is not None}) > 1:
        out.append("channel")
    if len({r["band"] for r in rows if r.get("band") is not None}) > 1:
        out.append("band")
    return out


def _not_comparable(seen_sessions, seen_rows):
    """``(not_comparable, varies)`` for the collector fields of one BSSID (D-625).

    Nothing is compared for a BSSID one drive saw. Otherwise, per field in
    :data:`COMPARED_COLLECTOR_FIELDS`: a field that is n/a on EVERY drive (no compared
    drive's collector captures it, e.g. Mobile on two airodump drives) is skipped, with no
    entry and no variance, matching ``_collector_differs_fields``. Otherwise every drive
    whose state is n/a or unknown adds an entry ``{field, reason, session_key}`` plus null
    ``from_class`` / ``to_class`` (only the security entry carries classes; the reason
    is the collector that cannot capture it, or the unknown reason) and the field is not
    compared; when every drive holds a value the field varies only if the values differ. A
    field unknown on every drive still lists each drive (D-625: "unknown on either drive").
    Status is never touched by either list.
    """
    entries, varies = [], []
    if len(seen_rows) < 2:
        return entries, varies
    for field in COMPARED_COLLECTOR_FIELDS:
        if all(row[field]["state"] == "na" for row in seen_rows):
            continue  # no drive's collector captures it: nothing to compare or disclose
        held = []
        for session, row in zip(seen_sessions, seen_rows, strict=True):
            state = row[field]
            if state["state"] == "value":
                held.append(state["value"])
            else:
                entries.append(
                    {
                        "field": field,
                        "reason": state["reason"],
                        "session_key": session["session_key"],
                        # WR-01: only the security entry carries the two classes.
                        "from_class": None,
                        "to_class": None,
                    }
                )
        if len(held) == len(seen_rows) and len(set(held)) > 1:
            varies.append(field)
    return entries, varies


def _tested_at(session_by_id, row):
    if row is None:
        return None
    return {
        "session_key": session_by_id[row["session_id"]]["session_key"],
        "est_method": row.get("est_method"),
        "err_m": row.get("err_m"),
    }


def _coverage_verdict(row, candidates, coverages, session_by_id, radius_m):
    """The D-429 coverage object for one tested estimate over ``candidates`` drives.

    AP-level doubt first (no_position, position_uncertain, band_unknown), then per drive
    covered / band_not_captured / track_gap / out_of_radius / no_track. The result is
    ``covered`` only when some candidate covers the point AND captured the AP's band
    (D-434, D-435); otherwise the best doubtful reason wins. Returns
    ``(coverage dict, covering session_keys)``.
    """
    tested = _tested_at(session_by_id, row)
    by_session = {}
    covering = []
    if _placed(row):
        band_ok = row.get("band") in ("2.4", "5")
        for s in candidates:
            reason = coverages[s["id"]].reason(row["est_lat"], row["est_lon"])
            if reason == "covered":
                if row.get("band") not in _session_bands(s):
                    reason = "band_not_captured"
                else:
                    covering.append(s["session_key"])
            by_session[s["session_key"]] = reason
    else:
        band_ok = True
    if not _placed(row):
        reason = "no_position"
    elif row.get("est_method") == _NATIVE_METHOD:
        # D-582: a native Kismet position is a placed point, tested at its point like a
        # measured one. Its error radius never makes it position_uncertain; that rule is
        # interpolated-only. Fall through to the band and covering logic.
        if not band_ok:
            reason = "band_unknown"
        elif covering:
            reason = "covered"
        else:
            seen = set(by_session.values())
            reason = next((r for r in _DOUBT_PRECEDENCE if r in seen), "no_track")
    elif row.get("est_method") == _INTERP_METHOD and (
        row.get("err_m") is None or row["err_m"] > radius_m
    ):
        reason = "position_uncertain"
    elif not band_ok:
        reason = "band_unknown"
    elif covering:
        reason = "covered"
    else:
        seen = set(by_session.values())
        reason = next((r for r in _DOUBT_PRECEDENCE if r in seen), "no_track")
    if reason != "covered":
        covering = []
    return (
        {
            "reason": reason,
            "radius_m": radius_m,
            "tested_at": tested,
            "by_session": by_session,
        },
        covering,
    )


def classify(
    sessions,
    presence,
    fixes,
    meta_files,
    *,
    radius_m,
    baseline_key=None,
    hide_self=False,
    session_pmf=None,
):
    """Classify every BSSID across the selected drives (D-427..D-438, D-441).

    The single definition of new, first observed, gone, not re-surveyed, persisting and
    changed. Phase 20's CMP-07 list and CMP-09 report section must call this, never
    re-derive it. Pure Python over rows from ``queries.compare_*``; no SQL. No signal
    strength or sighting-count input exists (D-436). ``tz_default`` is replayed from the
    stored ``.meta`` basename and ``start_utc`` (D-448; plan 18-02 proved the condition).
    """
    order = order_drives(sessions, baseline_key)
    session_by_id = {s["id"]: s for s in order}
    base = order[0] if order else None
    comparisons = order[1:]
    coverages = {
        s["id"]: Coverage(
            fixes.get(s["id"], []), radius_m, has_track=bool(s.get("has_track"))
        )
        for s in order
    }

    by_bssid = {}
    for row in presence:
        if row["session_id"] in session_by_id:
            by_bssid.setdefault(row["bssid"], {})[row["session_id"]] = row
    ambiguous_split = _ambiguous_split(by_bssid, order, session_by_id)
    if hide_self:
        by_bssid = {
            b: d
            for b, d in by_bssid.items()
            if not any(r["is_self"] for r in d.values())
        }

    rows = []
    for bssid in sorted(by_bssid):
        seen = by_bssid[bssid]
        seen_sessions = [s for s in order if s["id"] in seen]
        seen_rows = [seen[s["id"]] for s in seen_sessions]
        in_base = base is not None and base["id"] in seen
        comp_seen = [s for s in comparisons if s["id"] in seen]
        observation_row = _choose_observation(seen, order)
        coverage = None
        gone_evidence = []
        new_evidence = []
        security_from = security_to = None
        security_doubt = False
        explained = None
        explained_class = None
        if in_base and comp_seen:
            before = seen[base["id"]]["security_class"]
            after = seen[comp_seen[-1]["id"]]["security_class"]
            if before == after:
                status = "persisting"
            elif before in _UNKNOWN_SECURITY or after in _UNKNOWN_SECURITY:
                # D-451: parse noise is not a change; flag the difference instead.
                status = "persisting"
                security_doubt = True
            else:
                # D-656, D-657: `changed` is security-only in this classifier, so an
                # explained difference has no other reason to stay changed. The rule
                # fires only for one airodump and one Kismet drive; evidence is
                # assigned by collector_kind, never by position (D-668b).
                pair = (base, comp_seen[-1])
                if _family_differs(*pair) and {
                    s.get("collector_kind") for s in pair
                } == {"airodump", "kismet"}:
                    kis_s, air_s = (
                        (pair[0], pair[1])
                        if pair[0].get("collector_kind") == "kismet"
                        else (pair[1], pair[0])
                    )
                    code = security_explained.explain_rows(
                        seen[kis_s["id"]], seen[air_s["id"]]
                    )
                    if code:
                        named = (
                            air_s
                            if security_explained.NAMES_COLLECTOR[code] == "airodump"
                            else kis_s
                        )
                        # WR-01: the two classes ride on the entry, base-to-comparison
                        # order; the row's security_from/to/direction stay null so an
                        # explained row never counts as a change or a downgrade (D-656).
                        explained = {
                            "field": SECURITY_ENTRY_FIELD,
                            "reason": code,
                            "session_key": named["session_key"],
                            "from_class": before,
                            "to_class": after,
                        }
                        # CR-01: the named drive holds the incomplete record, so the
                        # row shows the class of the drive the reason does not name.
                        trusted = kis_s if named is air_s else air_s
                        explained_class = seen[trusted["id"]]["security_class"]
                if explained is not None:
                    status = "persisting"
                else:
                    status = "changed"
                    security_from, security_to = before, after
        elif in_base:
            observation_row = seen[base["id"]]
            coverage, covering = _coverage_verdict(
                observation_row, comparisons, coverages, session_by_id, radius_m
            )
            if covering:
                status, gone_evidence = "gone", covering
            else:
                status = "not_re_surveyed"
            if not _placed(observation_row):
                observation_row = None
        else:
            coverage, covering = _coverage_verdict(
                observation_row, [base], coverages, session_by_id, radius_m
            )
            if covering:
                status, new_evidence = "new", covering
            else:
                status = "first_observed"
        not_comparable, collector_varies = _not_comparable(seen_sessions, seen_rows)
        if explained is not None:
            not_comparable = [*not_comparable, explained]
        shown = observation_row if observation_row is not None else seen_rows[-1]
        if in_base and not comp_seen:
            shown = seen[base["id"]]
        observation = None
        if observation_row is not None:
            observation = {
                "session_key": session_by_id[observation_row["session_id"]][
                    "session_key"
                ],
                "session_id": observation_row["session_id"],
                "est_lat": observation_row["est_lat"],
                "est_lon": observation_row["est_lon"],
                "est_method": observation_row.get("est_method"),
                "err_m": observation_row.get("err_m"),
                # XCK-03 (plan 26-07): the basis of that radius, from the same row.
                "err_basis": observation_row.get("err_basis"),
                "crosscheck_reason": observation_row.get("crosscheck_reason"),
                "radius_source_m": observation_row.get("radius_source_m"),
                # The drive's collector family, so a Kismet not-located observation can
                # be worded by the shared tier line (plan 24-17).
                "collector_kind": session_by_id[observation_row["session_id"]].get(
                    "collector_kind"
                ),
                # D-626: the CHOSEN observation's own session values, never another drive's.
                "pmf": observation_row["pmf"],
                "mobile": observation_row["mobile"],
                "span_m": observation_row["span_m"],
            }
        rows.append(
            {
                "bssid": bssid,
                "essid": shown["essid"],
                "hidden": shown["hidden"],
                "channel": shown["channel"],
                "band": shown["band"],
                # D-452: a changed row shows the latest drive's class (== security_to);
                # an explained row shows the class of the drive its reason does not
                # name (CR-01). The D-438 observation governs position, tier and err_m only.
                "security_class": (
                    security_to
                    if status == "changed"
                    else explained_class
                    if explained is not None
                    else shown["security_class"]
                ),
                "best_power": shown["best_power"],
                # D-476: copied from the same presence row, never classified or looked up.
                "vendor": shown.get("vendor"),
                "status": status,
                "randomized": any(r["locally_admin"] for r in seen_rows),
                "is_self": any(r["is_self"] for r in seen_rows),
                "seen_in": [s["session_key"] for s in seen_sessions],
                "seen_count": len(seen_sessions),
                "varies": _varies(seen_rows)
                + collector_varies
                + (["security_class"] if security_doubt else []),
                "not_comparable": not_comparable,
                "security_from": security_from,
                "security_to": security_to,
                "security_direction": security_direction(security_from, security_to),
                "gone_evidence": gone_evidence,
                "new_evidence": new_evidence,
                "coverage": coverage,
                "observation": observation,
            }
        )

    return {
        "sessions": [
            {
                "session_key": s["session_key"],
                "label": s.get("label"),
                "start_utc": s.get("start_utc"),
                "role": "baseline" if s is base else "comparison",
                "collector_kind": s.get("collector_kind"),
                "id": s["id"],
            }
            for s in order
        ],
        "rows": rows,
        "headline": _headline(rows, order, base, hide_self),
        "comparability": _comparability(
            order, fixes, meta_files, radius_m, session_pmf
        ),
        "coverage_radius_m": radius_m,
        "radius_is_default": radius_m == COMPARE_RADIUS_DEFAULT_M,
        "ambiguous_by_session": ambiguous_split,
    }


def _ambiguous_split(by_bssid, order, session_by_id):
    """Per drive, its ambiguous rows split by whether the BSSID is placeable anywhere (D-453).

    ``unplaceable`` counts a drive's ambiguous rows whose BSSID has no placeable row in
    any selected drive; only these are omitted from the map. ``placed_elsewhere`` counts
    the ones another drive can place, which are therefore not omitted anywhere. The two
    sum to the drive's ambiguous rows. Computed before ``hide_self`` and independent of
    the randomized filter: it describes the data, not the view.
    """
    out = {s["session_key"]: {"unplaceable": 0, "placed_elsewhere": 0} for s in order}
    for rows in by_bssid.values():
        placeable = any(_placed(r) for r in rows.values())
        bucket = "placed_elsewhere" if placeable else "unplaceable"
        for sid, r in rows.items():
            if r.get("ambiguous"):
                out[session_by_id[sid]["session_key"]][bucket] += 1
    return out


def _explained_code(row):
    """The reviewed category code on the row's security entry, or None."""
    for entry in row["not_comparable"]:
        if entry["field"] == SECURITY_ENTRY_FIELD:
            return entry["reason"]
    return None


def _headline(rows, order, base, hide_self):
    """Denominated counts; randomized rows never enter a status count (D-430, D-431)."""
    plain = [r for r in rows if not r["randomized"]]
    base_key = base["session_key"] if base is not None else None
    in_base = [r for r in plain if base_key in r["seen_in"]]
    comp_only = [r for r in plain if base_key not in r["seen_in"]]

    def entry(status, pool, label):
        return {
            "count": sum(1 for r in pool if r["status"] == status),
            "of": len(pool),
            "of_label": label,
        }

    headline = {}
    for status in HEADLINE_STRIPS[0]:
        headline[status] = entry(status, in_base, OF_BASELINE)
    for status in HEADLINE_STRIPS[1]:
        headline[status] = entry(status, comp_only, OF_COMPARISON_ONLY)
    # D-488: same pool, so the same denominator as ``changed``.
    headline["changed"]["downgrades"] = sum(
        1
        for r in in_base
        if r["status"] == "changed" and r["security_direction"] == "downgrade"
    )
    headline["union"] = {"count": len(rows), "of_label": OF_UNION}
    random_rows = [r for r in rows if r["randomized"]]
    headline["randomized"] = {
        "count": len(random_rows),
        "of": len(rows),
        "of_label": OF_UNION,
        "by_session": {
            s["session_key"]: sum(
                1 for r in random_rows if s["session_key"] in r["seen_in"]
            )
            for s in order
        },
    }
    codes = [c for c in (_explained_code(r) for r in in_base) if c is not None]
    headline["security_explained"] = {
        "count": len(codes),
        "of": len(in_base),
        "of_label": OF_BASELINE,
        "by_category": {c: codes.count(c) for c in security_explained.CATEGORY_CODES},
    }
    headline["self_excluded"] = bool(hide_self)
    return headline


def _positive_int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def _setup_value(s, attr):
    """A drive's setup value, or None when missing (D-528, D-530).

    the hop interval and the legacy session dwell are the same setting: the session_setup value when a setup row
    exists, else the legacy session dwell. None, "" and 0 are missing, never compared.
    """
    if attr == "hop_ms":
        if s.get("bands_source") is not None:
            return _positive_int(s.get("hop_ms"))
        return _positive_int(s.get("dwell_ms"))
    v = s.get(attr)
    return None if v is None or v == "" else v


def _setup_text(attr, value):
    """Plain-word value text; capture strings go through escape_capture (D-372, D-539)."""
    if attr == "hop_ms":
        return f"{value} ms"
    return escape_capture(str(value))


def _family_differs(base, s):
    """True when both drives have a known collector family and the families differ (D-578)."""
    b, v = base.get("collector_kind"), s.get("collector_kind")
    return b is not None and v is not None and b != v


def _differing_attrs(base, s):
    out = []
    family_differs = _family_differs(base, s)
    for a in _SETUP_ATTRS:
        if a == "collector" and family_differs:
            # D-578: a family difference is stated once, by collector_differs.
            continue
        b = _setup_value(base, a)
        v = _setup_value(s, a)
        if b is not None and v is not None and v != b:
            out.append(a)
    return out


def _setup_detail(base, drives):
    """Per differing attribute: the baseline value and each differing drive's value (D-531)."""
    clauses = []
    for a in _SETUP_ATTRS:
        parts = [
            f"{_setup_text(a, _setup_value(s, a))} in {escape_capture(_label(s))}"
            for s in drives
            if a in _differing_attrs(base, s)
        ]
        if parts:
            clauses.append(
                f"{_SETUP_WORDS[a]}: {_setup_text(a, _setup_value(base, a))} in the baseline, "
                + ", ".join(parts)
            )
    return "; ".join(clauses)


def _collector_differs_fields(order, session_pmf):
    """The collector-only fields the compared drives disagree on (D-625, D-632).

    ``pmf`` first, only when at least one drive cannot supply PMF at the session level
    (``session_pmf`` maps a session id to ``None``, ``beacons_not_parsed`` or ``pre_v3``)
    while another can; when every drive holds PMF it compares per row and is not named.
    Then each :data:`COLLECTOR_ONLY_FIELDS` member whose capturing collector is held by some
    but not all drives, in field order. Uptime is never named (D-632).
    """
    fields = []
    gaps = [(session_pmf or {}).get(s["id"]) is not None for s in order]
    if any(gaps) and not all(gaps):
        fields.append("pmf")
    kinds = [s.get("collector_kind") for s in order if s.get("collector_kind") is not None]
    for name in COLLECTOR_ONLY_FIELDS:
        held = sum(1 for k in kinds if k == _CAPTURING_COLLECTOR[name])
        if 0 < held < len(kinds):
            fields.append(name)
    return fields


def _comparability(order, fixes, meta_files, radius_m, session_pmf=None):
    """The D-437 list with a ``fields`` list on every entry (empty but for collector_differs)."""
    out = _comparability_entries(order, fixes, meta_files, radius_m, session_pmf)
    for entry in out:
        entry.setdefault("fields", [])
    return out


def _comparability_entries(order, fixes, meta_files, radius_m, session_pmf):
    """The D-437 disclosure list; the radius is always present (D-433, D-448)."""
    keys = [s["session_key"] for s in order]
    default = radius_m == COMPARE_RADIUS_DEFAULT_M
    out = [
        {
            "kind": "coverage_radius",
            "session_keys": keys,
            "detail": f"{radius_m} m ({'default' if default else 'chosen'})",
        }
    ]
    if not order:
        return out
    base = order[0]
    collector_drives = [s["session_key"] for s in order[1:] if _family_differs(base, s)]
    if collector_drives:
        out.append(
            {
                "kind": "collector_differs",
                "session_keys": collector_drives,
                "detail": "the collector family differs from the baseline",
                "fields": _collector_differs_fields(order, session_pmf),
            }
        )
    if _bands_source(base) != "unknown":
        base_bands = _session_bands(base)
        differing = [
            s["session_key"]
            for s in order[1:]
            if _bands_source(s) != "unknown" and _session_bands(s) != base_bands
        ]
        if differing:
            out.append(
                {
                    "kind": "band_differs",
                    "session_keys": differing,
                    "detail": "capture bands differ from the baseline",
                }
            )
    from_channels = [s["session_key"] for s in order if _bands_source(s) == "channels"]
    if from_channels:
        out.append(
            {
                "kind": "bands_from_channels",
                "session_keys": from_channels,
                "detail": "capture bands were worked out from the channel list",
            }
        )
    not_recorded = [s["session_key"] for s in order if _bands_source(s) == "unknown"]
    if not_recorded:
        out.append(
            {
                "kind": "bands_not_recorded",
                "session_keys": not_recorded,
                "detail": "capture bands were not recorded",
            }
        )
    # NB-02 (operator 2026-10-18): a Kismet drive with no route cannot confirm gone or
    # new (coverage is tested against a route) but its networks are still placed at
    # Kismet's own GPS fixes (D-559), so it gets no_route, not the airodump no_track.
    no_track, no_route = [], []
    for s in order:
        if not s.get("has_track") or not fixes.get(s["id"]):
            if s.get("collector_kind") == "kismet":
                no_route.append(s["session_key"])
            else:
                no_track.append(s["session_key"])
    if no_track:
        out.append(
            {
                "kind": "no_track",
                "session_keys": no_track,
                "detail": "no GPS track, so this drive covers nothing",
            }
        )
    if no_route:
        out.append(
            {
                "kind": "no_route",
                "session_keys": no_route,
                "detail": (
                    "no GPS route was ingested, so this drive cannot confirm anything"
                    " gone or new; its networks are placed at Kismet's own GPS fixes"
                ),
            }
        )
    setup_drives = [s for s in order[1:] if _differing_attrs(base, s)]
    if setup_drives:
        out.append(
            {
                "kind": "setup_differs",
                "session_keys": [s["session_key"] for s in setup_drives],
                "detail": _setup_detail(base, setup_drives),
            }
        )
    tz_keys = []
    for s in order:
        if s.get("collector_kind") == "kismet":
            # BE-WR-08 / D-587: a Kismet drive stores a NULL offset when the .meta
            # cannot give one; no default is applied, and its times are UTC epochs,
            # so 'the default was used' is false for it.
            continue
        names = meta_files.get(s["id"]) or []
        if (
            len(names) != 1
            or tz_offset_from_meta(names[0], s.get("start_utc"))[1] == "default"
        ):
            tz_keys.append(s["session_key"])
    if tz_keys:
        out.append(
            {
                "kind": "tz_default",
                "session_keys": tz_keys,
                "detail": "the UTC offset could not be read from the .meta; the default was used",
            }
        )
    return out


def _sort_value(row, sort):
    """The sort key for a row: the D-460 status rank, the D-487 security-change key, else the column."""
    if sort == "status":
        return STATUS_RANK[row["status"]]
    if sort == SECURITY_CHANGE_SORT:
        group = DIRECTIONS.index(row["security_direction"])
        if row["security_direction"] == "downgrade":
            to_rank = SECURITY_RANK[row["security_to"]]
            return (group, -to_rank, -(to_rank - SECURITY_RANK[row["security_from"]]))
        return (group, 0, 0)
    return row[sort]


def filter_and_sort(
    rows,
    *,
    randomized="exclude",
    status=None,
    sort="bssid",
    direction="asc",
    bssid=None,
):
    """Filter by randomized mode and status, then sort with bssid as final tie-break.

    ``sort="status"`` orders by STATUS_RANK (D-460), not alphabetically; ties break by
    BSSID ascending in both directions. ``bssid`` is an exact-match filter (D-478); the
    headline is built by classify, so it is unaffected.

    The handler validates the vocabularies first (T-18-18), but this is also an entry
    point for later callers, so an out-of-vocabulary value is refused here explicitly
    with :class:`CompareRefusal` (never an ``assert``, which ``python -O`` strips). NULL
    and the airodump -1 power sentinel sort last in both directions (D-301 arm).

    ``sort="security_change"`` (D-487): downgrades first by destination rank descending,
    then drop size descending; then same-tier changes, then upgrades, each by BSSID.
    ``desc`` reverses the groups. Rows with no direction (not changed) always come last.
    """
    for operand, value, accepted, message in (
        ("randomized", randomized, RANDOMIZED_MODES, "randomized is not an accepted value."),
        ("sort", sort, COMPARE_SORT_KEYS, "sort is not an accepted value."),
        ("dir", direction, ("asc", "desc"), "dir is not an accepted value."),
    ):
        if value not in accepted:
            raise CompareRefusal(operand, message, list(accepted))
    if status is not None and status not in STATUSES:
        raise CompareRefusal("status", "status is not an accepted value.", list(STATUSES))
    kept = [
        r
        for r in rows
        if (
            randomized == "include"
            or (randomized == "exclude" and not r["randomized"])
            or (randomized == "only" and r["randomized"])
        )
        and (status is None or r["status"] == status)
        and (bssid is None or r["bssid"] == bssid)
    ]

    def missing(r):
        if sort == SECURITY_CHANGE_SORT:
            return r["security_direction"] is None
        v = r[sort]
        return v is None or (sort == "best_power" and v == -1)

    present = sorted((r for r in kept if not missing(r)), key=lambda r: r["bssid"])
    present.sort(key=lambda r: _sort_value(r, sort), reverse=direction == "desc")
    absent = sorted((r for r in kept if missing(r)), key=lambda r: r["bssid"])
    return present + absent


def security_changes(rows, randomized="exclude"):
    """The security-change list: changed rows in D-487 order (D-504)."""
    return filter_and_sort(
        rows,
        randomized=randomized,
        status="changed",
        sort=SECURITY_CHANGE_SORT,
        direction="asc",
        bssid=None,
    )
