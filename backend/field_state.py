"""PROWL three-state field helper (Phase 25, D-622 / D-584 / D-608 / D-618 / D-627).

One backend home for the three states a collector-dependent field can be in: a value, "n/a"
(the other collector cannot capture it, D-584) and "unknown" (the collector could have
captured it but the evidence is absent or unusable). Every surface that serves, exports or
compares such a field builds it here, so no surface invents its own blank, dash or
"not parsed" (PAR-02).

Properties shared with ``backend/posture.py``: it opens no database, runs no SQL and imports
nothing from ``engine/`` (D-37). ``kismet_pmf_entry`` returns the same (ie_kind, mfpc, mfpr)
entry that ``backend.posture._pmf_row`` consumes, so both collectors share one PMF vocabulary. The one haversine (engine.interpolate.hav, T-03-38) is
injected by the caller as ``distance``, the way posture takes ``pct``.

The Kismet bounding box is diagnostic only and is never a position (spec section 11);
``avg_lat`` / ``avg_lon`` are never read here (CMP-05).
"""

import math
from decimal import Decimal

from backend.pqc import KISMET_RSN_BITS
from prowl_collectors import COLLECTOR_KINDS

FIELD_STATES = ("value", "na", "unknown")

NA_MARKER = "n/a"
UNKNOWN_MARKER = "unknown"

COLLECTOR_WORD = {"airodump": "airodump", "kismet": "Kismet"}

PMF_VALUE_KEYS = ("required", "capable", "absent", "malformed")
PMF_UNKNOWN_REASONS = ("undecoded", "no_rsn_element", "no_beacon", "beacons_not_parsed", "pre_v3")
MOBILE_UNKNOWN_REASONS = ("no_location", "bad_box", "pre_v3")
# A Kismet AP with no stored Kismet type (D-624).
KISMET_TYPE_UNKNOWN_REASONS = ("no_type",)
# Kismet's own alert count on a card (D-614, D-616): a pre-v3 session, or a capture with no
# alerts table, is unknown -- never a zero.
ALERTS_UNKNOWN_REASONS = ("pre_v3", "no_alerts_table")
# The native-vs-track cross-check on a card (XCK-01): a Kismet session whose side tables hold
# no summary row yet is unknown, never a fabricated figure.
CROSSCHECK_UNKNOWN_REASONS = ("not_cross_checked",)
UNKNOWN_REASONS = tuple(
    dict.fromkeys(
        PMF_UNKNOWN_REASONS
        + MOBILE_UNKNOWN_REASONS
        + KISMET_TYPE_UNKNOWN_REASONS
        + ALERTS_UNKNOWN_REASONS
        + CROSSCHECK_UNKNOWN_REASONS
    )
)


# A comparison-delta side that is n/a because no GPS route was ingested (not because its
# collector cannot capture the figure); a_na / b_na carry this word in place of a collector.
NO_ROUTE_NA = "no_route"


def has_no_route(card):
    """True for a Kismet card with no ingested route: its fix and gap counts are n/a (D-576).

    The one decision behind the summary rows and the comparison deltas, so they cannot
    disagree. An airodump card with no track is "no GPS track", not n/a.
    """
    return card.get("collector_kind") == "kismet" and not card["has_track"]


def _check_collector(collector):
    if collector not in COLLECTOR_KINDS:
        raise ValueError("unknown collector")


def not_captured_text(collector):
    """The display sentence for a field the named collector cannot capture (D-584)."""
    _check_collector(collector)
    return f"n/a (not captured by {COLLECTOR_WORD[collector]})"


NOT_CAPTURED_AIRODUMP = not_captured_text("airodump")
NOT_CAPTURED_KISMET = not_captured_text("kismet")


def value(v):
    if v is None:
        raise ValueError("a value state never carries None")
    return {"state": "value", "value": v, "reason": None}


def na(collector):
    _check_collector(collector)
    return {"state": "na", "value": None, "reason": collector}


def unknown(reason):
    if reason not in UNKNOWN_REASONS:
        raise ValueError("unknown reason")
    return {"state": "unknown", "value": None, "reason": reason}


def pmf_state(row_key):
    """A _pmf_row key as a three-state dict."""
    if row_key in PMF_VALUE_KEYS:
        return value(row_key)
    return unknown(row_key)


def csv_cell(state_dict, render):
    """The CSV text for a state: render(value), NA_MARKER or UNKNOWN_MARKER, never blank."""
    state = state_dict["state"]
    if state == "value":
        return render(state_dict["value"])
    if state == "na":
        return NA_MARKER
    return UNKNOWN_MARKER


def _flag_ok(v):
    return isinstance(v, int) and not isinstance(v, bool) and v in (0, 1)


def kismet_pmf_entry(bitfield, required, supported):
    """Kismet evidence as the (ie_kind, mfpc, mfpr) entry posture._pmf_row consumes (D-608).

    None when the AP has no SSID record at all (-> "no_beacon"). RSN presence is read from
    the crypt_bitfield bits KISMET_RSN_BITS, so a non-RSN AP reporting 0/0 is
    "no_rsn_element" (unknown), never "absent".
    """
    if bitfield is None and required is None and supported is None:
        return None
    rsn = (
        isinstance(bitfield, int)
        and not isinstance(bitfield, bool)
        and any(bitfield >> b & 1 for b in KISMET_RSN_BITS)
    )
    kind = "rsn" if rsn else "none"
    return (
        kind,
        supported if _flag_ok(supported) else None,
        required if _flag_ok(required) else None,
    )


# D-618: the mobile threshold and the peak-in-box tolerance are named constants, not settings.
MOBILE_THRESHOLD_M = 1000
BOX_TOLERANCE_DEG = 1e-6

_INT_LIMIT = 2**63


def _num_ok(v):
    """True for a non-bool int within the SQLite integer range or a finite float."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(v, int):
        return -_INT_LIMIT < v < _INT_LIMIT
    return math.isfinite(v)


def _valid_position(lat, lon):
    """True for finite, in-range, non-(0, 0) numeric coordinates."""
    if not (_num_ok(lat) and _num_ok(lon)):
        return False
    if lat == 0 and lon == 0:
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180


def _zero_box(box):
    """True for a 4-tuple of non-bool numeric zeros: Kismet's unlocated-device box (D-618)."""
    try:
        corners = tuple(box)
    except TypeError:
        return False
    return len(corners) == 4 and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0 for v in corners
    )


def mobile_states(box, peak, *, distance):
    """(mobile, span) three-state dicts from a Kismet bounding box and the stored peak.

    ``box`` is (min_lat, min_lon, max_lat, max_lon) or None; ``peak`` is (lat, lon) or None.
    A box that fails the sanity rule gives unknown, never a confident Yes or No (T-25-08).
    ``distance`` is the caller's haversine (metres), called exactly once. Kismet's 0.0
    zero box (all four corners numerically zero) is an unlocated device, so it reads
    ``no_location`` like a missing box, never ``bad_box`` (D-618).
    """
    if box is None or _zero_box(box):
        return unknown("no_location"), unknown("no_location")
    bad = unknown("bad_box"), unknown("bad_box")
    try:
        a, b, c, d = box
    except (TypeError, ValueError):
        return bad
    if not (_valid_position(a, b) and _valid_position(c, d) and a <= c and b <= d):
        return bad
    if peak is None:
        return bad
    try:
        plat, plon = peak
    except (TypeError, ValueError):
        return bad
    if not (_num_ok(plat) and _num_ok(plon)):
        return bad
    tol = BOX_TOLERANCE_DEG
    if not (a - tol <= plat <= c + tol and b - tol <= plon <= d + tol):
        return bad
    span = distance(a, b, c, d)
    if not _num_ok(span) or span < 0:
        return bad
    return value(span > MOBILE_THRESHOLD_M), value(float(span))


def _tenths_km_up(m):
    """Tenths of a kilometre, rounded up, by exact decimal arithmetic."""
    return math.ceil(Decimal(str(float(m))) / 100)


def span_text(m):
    """Display span: whole metres rounded down at or below the threshold, else km rounded up."""
    if m <= MOBILE_THRESHOLD_M:
        return f"{math.floor(m):,} m"
    tenths = _tenths_km_up(m)
    return f"{tenths // 10:,}.{tenths % 10} km"


def span_csv(m):
    """CSV span: whole metres, rounded down at or below the threshold and up above it."""
    if m <= MOBILE_THRESHOLD_M:
        return str(math.floor(m))
    return str(math.ceil(Decimal(str(float(m)))))


# D-618 / UI-SPEC 3a: the Mobile words the HTML report prints (twin of fieldState.ts).
MOBILE_WORD = {True: "Yes", False: "No"}

_PRE_V3_CAUSE = "ingested before PROWL read it"

# The visible causes the HTML report prints beside a dash (it has no hover), keyed by
# (reason, collector). Twin of frontend/src/format/fieldState.ts pmfCause / mobileCause and
# pinned by frontend/src/test/field-state-golden.json (D-618).
PMF_CAUSE = {
    ("undecoded", "airodump"): "bits not decoded",
    ("undecoded", "kismet"): "bits not decoded",
    ("no_rsn_element", "airodump"): "no RSN element",
    ("no_rsn_element", "kismet"): "no RSN in Kismet's record",
    ("no_beacon", "airodump"): "no beacon parsed",
    ("no_beacon", "kismet"): "no advertised SSID record",
    ("beacons_not_parsed", "airodump"): "beacons not parsed",
    ("beacons_not_parsed", "kismet"): "beacons not parsed",
    ("pre_v3", "airodump"): _PRE_V3_CAUSE,
    ("pre_v3", "kismet"): _PRE_V3_CAUSE,
}

#: The visible cause beside a dash for a Kismet AP with no stored device type (UI-SPEC
#: Component 1 report arm). Twin of frontend/src/format/query.ts's no-type phrase.
KISMET_TYPE_CAUSE = "no type recorded"

MOBILE_CAUSE = {
    ("no_location", "kismet"): "no location recorded",
    ("bad_box", "kismet"): "location box failed a check",
    ("pre_v3", "kismet"): _PRE_V3_CAUSE,
}
