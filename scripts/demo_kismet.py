"""The Kismet half of the demo harbor loop: a standalone ``.kismet`` writer and drive 2.

``scripts/make_demo_session.py`` imports this module to write ``demo-harbor-loop-kismet``,
the D-686 Kismet drive: a real SQLite ``.kismet`` (db v9 shape: KISMET, devices, packets and
alerts tables) beside a ``.meta``, a ``.gpsjson`` and a ``.sha256``. ``prowl ingest --strict``
reads it through the real Kismet collector path; nothing is ever inserted into a PROWL
database from here.

This file is self-contained on purpose (D-698): Phase 30 copies ``scripts/`` into a fresh
tree, so it imports nothing from ``tests/`` and nothing from the generator. The caller hands
in the address builder and the route (``mac``, ``loop_point``), so every address is still a
family plus an index and no full address is spelled here. Every value is invented: the
epochs come from the drive's own start, the positions from the route's metre offsets, and no
constant is copied from a test builder or a real capture. The column tuples below are copies
of the Kismet db v9 shapes; ``tests/test_demo_kismet.py`` proves they equal the test
builder's.

The device model carries the device-level D-686 figures (48 networks, 31 clients, the
security and PMF distributions, the remainder, the alerts, the mobility boxes and the
version label). The position-level figures (D-764, D-765, D-766) are laid out here too: a
Kismet drive has native positions only, so 33 networks carry a peak (each offset from the
track by its own residual) and 15 are heard but never placed; the track has 1,176 fixes with
one long gap, three short 2 Hz stretches and a late start; 18,420 packets are logged, of
which 13,854 carry a position (all native) and 4,566 carry none.
"""

import hashlib
import json
import math
import sqlite3
from pathlib import Path

#: Kismet db v9 column shapes, as ``(name, SQLite type)`` in table order.
DEVICE_COLUMNS = (
    ("first_time", "INT"),
    ("last_time", "INT"),
    ("devkey", "TEXT"),
    ("phyname", "TEXT"),
    ("devmac", "TEXT"),
    ("strongest_signal", "INT"),
    ("min_lat", "REAL"),
    ("min_lon", "REAL"),
    ("max_lat", "REAL"),
    ("max_lon", "REAL"),
    ("avg_lat", "REAL"),
    ("avg_lon", "REAL"),
    ("bytes_data", "INT"),
    ("type", "TEXT"),
    ("device", "BLOB"),
)
PACKET_COLUMNS = (
    ("ts_sec", "INT"),
    ("ts_usec", "INT"),
    ("phyname", "TEXT"),
    ("sourcemac", "TEXT"),
    ("destmac", "TEXT"),
    ("transmac", "TEXT"),
    ("frequency", "REAL"),
    ("devkey", "TEXT"),
    ("lat", "REAL"),
    ("lon", "REAL"),
    ("alt", "REAL"),
    ("speed", "REAL"),
    ("heading", "REAL"),
    ("packet_len", "INT"),
    ("signal", "INT"),
    ("datasource", "TEXT"),
    ("dlt", "INT"),
    ("packet", "BLOB"),
    ("error", "INT"),
    ("tags", "TEXT"),
    ("datarate", "REAL"),
    ("hash", "INT"),
    ("packetid", "INT"),
    ("packet_full_len", "INT"),
)
ALERT_COLUMNS = (
    ("ts_sec", "INT"),
    ("ts_usec", "INT"),
    ("phyname", "TEXT"),
    ("devmac", "TEXT"),
    ("lat", "REAL"),
    ("lon", "REAL"),
    ("header", "TEXT"),
    ("json", "BLOB"),
)

#: The version label the session card reads, and the db version the collector accepts.
VERSION_LABEL = "Kismet 2025-09-R1"
DB_VERSION = 9

#: Drive length in seconds and the loop in metres. The receiver starts at second 0 but the
#: track recorder starts late (second 36, the car waiting at the origin), so the car covers
#: the loop in the remaining 1,164 s at a steady 10.3 m/s.
DURATION_S = 1200
LOOP_M = 12_000
TRACK_START_S = 36
MOVE_S = DURATION_S - TRACK_START_S
METRES_PER_SECOND = LOOP_M / MOVE_S

#: The one long track gap: no fix from second 471 to second 531, so the fixes either side are
#: 62 s apart and a peak in the middle has no track point within 30 s. It sits on the second
#: leg, between S6 and S8.
GAP_FIRST_S = 470
GAP_NEXT_S = 532
#: Three short 2 Hz stretches (first second, seconds covered): a half-second fix is added
#: after each whole second, which brings the track to 1,176 fixes.
DOUBLE_RATE = ((100, 24), (700, 24), (1000, 24))
#: Peak seconds of the two native networks the cross-check cannot test: one has no track
#: point within 30 s (the gap), one is heard before the track starts (outside its span).
GAP_PEAK_S = 501
EARLY_PEAK_S = 4

#: Radius of a small location box around a stationary access point, in metres, and the
#: metres per degree of latitude used to turn it into degrees (an expression, not a literal).
BOX_PAD_M = 3
M_PER_DEG = 111_320

ZERO_MAC = ":".join(["00"] * 6)

# --- the Kismet crypt bit layout used here (kismet-2025-09-R1) ---------------------------
_WEP = 1 << 0
_WPA = 1 << 1
_WPA1 = 1 << 2
_WPA2 = 1 << 3
_WPA3 = 1 << 4
_WEP40 = 1 << 23
_TKIP = 1 << 25
_CCMP = 1 << 26
_1X = 1 << 37
_PSK = 1 << 38
_SAE = 1 << 44
_WPS = 1 << 57

#: Security key -> (crypt bitfield, Kismet crypt string, security class this must read as).
SECURITY = {
    "wpa2": (_WPA2 | _CCMP | _PSK, "WPA2 PSK AES-CCMP", "wpa2"),
    "wpa2tkip": (_WPA2 | _TKIP | _CCMP | _PSK, "WPA2 PSK TKIP AES-CCMP", "wpa2"),
    "wpa3t": (_WPA3 | _WPA2 | _CCMP | _PSK | _SAE, "WPA3 WPA2 SAE PSK AES-CCMP", "wpa3_transition"),
    "wpa3": (_WPA3 | _CCMP | _SAE, "WPA3 SAE AES-CCMP", "wpa3"),
    "ent": (_WPA2 | _CCMP | _1X, "WPA2 802.1X AES-CCMP", "enterprise"),
    "open": (0, "Open", "open"),
    "wep": (_WEP | _WEP40, "WEP", "wep"),
    "wpa": (_WPA | _WPA1 | _TKIP | _PSK, "WPA PSK TKIP", "wpa"),
    # A record whose only bit is one the classifier does not read: security Unknown.
    "unknown": (_WPS, "", "unknown"),
}

#: The management-frame-protection flags a PMF state writes: (required, supported).
PMF_FLAGS = {"required": (1, 1), "capable": (0, 1), "absent": (0, 0)}

# --- drive 2's access points -------------------------------------------------------------

#: The twelve named networks, from the D-686 drive 2 table: ``(id, ESSID, family, index,
#: security key, channel, best power in dBm, route metre, PMF state or None, tier)``. The
#: tier is ``native`` (the network carries a Kismet peak) or ``none`` (heard, never placed:
#: a Kismet drive has no track or interpolated tier, D-765).
NAMED_APS = (
    ("S1", "PROWL-DEMO-Quay", "cisco", 1, "wpa2", 6, -48, 300, "absent", "native"),
    ("S2", "PROWL-DEMO-Pier", "cisco", 2, "wpa2", 11, -55, 900, "capable", "native"),
    ("S3", "PROWL-DEMO-Ferry", "iana", 3, "wpa2", 1, -61, 1500, "absent", "native"),
    ("S4", "PROWL-DEMO-Lantern", "iana", 4, "wpa3t", 36, -52, 2300, "capable", "native"),
    ("S5", "PROWL-DEMO-Mooring", "cisco", 5, "wpa2", 44, -67, 3100, "absent", "none"),
    ("S6", "PROWL-DEMO-Staff", "cisco", 6, "ent", 149, -58, 4200, "required", "native"),
    ("S7", "PROWL-DEMO-Guest", "random", 7, "open", 6, -72, 5100, None, "none"),
    ("S8", "PROWL-DEMO-Buoy", "cisco", 8, "wpa3t", 11, -63, 5900, "capable", "native"),
    ("S9", "PROWL-DEMO-Anchor", "cisco", 9, "wpa3", 40, -57, 7200, "required", "native"),
    ("S10", "PROWL-DEMO-Galley", "iana", 10, "open", 1, -69, 8400, None, "native"),
    ("N1", "PROWL-DEMO-Shuttle", "random", 13, "wpa2", 11, -74, 7800, "absent", "native"),
    ("N2", "PROWL-DEMO-Kiosk", "cisco", 14, "wpa3", 149, -50, 10800, "required", "native"),
)

#: The unnamed network F0 (``cisco #15``) is shared with drive 1. Drive 2 records no signal
#: for it (best power NULL, "not recorded"). Its route metre is the one drive 1 chose.
F0 = ("cisco", 15)
F0_METRE = 11_500

#: The five unnamed WPA3-transition networks: ``(family, index, channel, power)``; each PMF
#: capable, hidden, Mobile no (the query-builder rows of the spec).
UNNAMED_WPA3T = (
    ("iana", 32, 149, -56),
    ("iana", 33, 6, -61),
    ("iana", 34, 44, -66),
    ("iana", 35, 1, -71),
    ("iana", 36, 36, -79),
)
UNNAMED_ENT = (("cisco", 32), ("cisco", 33), ("cisco", 34))

#: Unnamed networks by security class, as ``(family, index)`` keys.
UNNAMED_OPEN = (("cisco", 35), ("cisco", 36), ("iana", 37), ("iana", 38))
UNNAMED_WEP = (("cisco", 37),)
UNNAMED_WPA = (("iana", 39),)
UNNAMED_UNKNOWN = (("cisco", 38), ("iana", 40))
UNNAMED_TKIP_BESIDE = (("cisco", 43), ("cisco", 44))
UNNAMED_WPA2_REQUIRED = (("cisco", 48),)
UNNAMED_WPA2_CAPABLE = (("cisco", 46), ("cisco", 47))
#: Two RSN networks Kismet holds no SSID record for (hidden; security from the crypt string).
UNNAMED_NO_RECORD = (("iana", 47), ("iana", 48))
#: The three unnamed networks that stay unlocated.
UNNAMED_NOT_LOCATED = (("cisco", 41), ("iana", 38), ("iana", 40))
#: The fixed tiers of the unnamed ones the query-builder rows name. F0 and rows 3 and 4 are
#: heard but never placed (D-765): a Kismet drive has native positions only.
UNNAMED_FIXED_TIER = {
    F0: "none",
    ("iana", 32): "native",
    ("iana", 33): "native",
    ("iana", 34): "none",
    ("iana", 35): "none",
    ("iana", 36): "native",
}
#: Of the other unnamed networks, the first seven are heard but never placed (the six the
#: spec once called track tier and the three it once called interpolated, less F0 and the two
#: query rows above), so 13 unnamed networks are unplaced and 23 carry a peak.
UNNAMED_UNPLACED_EXTRA = 7

#: The query-builder rows that carry a native peak, with the residual in metres their
#: cross-check should read (the spec's 3 m, 5 m and 7 m).
QUERY_ROW_RESIDUAL_M = {("iana", 32): 3, ("iana", 33): 5, ("iana", 36): 7}
#: The native radius each named network reads, in metres (the spec's list). N2 sits at the
#: 1 m floor: its residual is half a metre.
NAMED_RESIDUAL_M = {
    "S1": 3,
    "S2": 3,
    "S3": 5,
    "S4": 2,
    "S6": 6,
    "S8": 4,
    "S9": 14,
    "S10": 3,
    "N1": 4,
    "N2": 0.5,
}
#: The residuals of the other 18 tested unnamed networks, in the order those networks appear.
#: With the thirteen above they make the 31 tested fixes whose median reads 3 m, 95th
#: percentile 8 m and maximum 14 m (S9 alone beyond the 10 m outlier line).
FILLER_RESIDUAL_M = (2, 6, 3, 1, 8, 2, 5, 3, 4, 2, 7, 1, 3, 5, 2, 6, 8, 3)
#: A residual is generated this far under its whole-metre value: the server rounds a radius
#: up, so 2.98 m reads 3 m while 3.01 m would read 4.
RESIDUAL_MARGIN_M = 0.02
#: Of the 18 filler networks, the first five sit on a track fix that logs no speed and the
#: next two on a fix logged below the speed floor; the rest sit on moving fixes.
NO_SPEED_FILLERS = 5
SLOW_FILLERS = 2
SLOW_SPEED_MS = 1.5

#: Channels: the first eleven of the 30 non-F0, non-transition unnamed networks sit on 5 GHz.
FIVE_GHZ_CHANNELS = (36, 40, 44, 48, 149, 153, 157)
TWO_GHZ_CHANNELS = (1, 6, 11)
UNNAMED_FIVE_GHZ = 11

#: Drive 2's clients: the 2 that ride with N1, the 4 re-heard from drive 1 (passed in) and
#: 25 more. ``(family, index, N1 association, probed SSIDs, power in dBm)``.
N1_CLIENTS = (
    ("random", 21, (), -71),
    ("iana", 22, ("PROWL-DEMO-PROBE-SHUTTLE", "PROWL-DEMO-PROBE-QUAY"), -76),
)
NEW_CLIENT_FAMILIES = ("cisco", "iana", "random")
NEW_CLIENT_FIRST_INDEX = 70
NEW_CLIENT_COUNT = 25

#: Devices Kismet could not classify as access points or clients: 11 Bridged and 6 Device.
REMAINDER_FIRST_INDEX = 100
REMAINDER_BRIDGED = 11
REMAINDER_DEVICE = 6

#: Alerts, as ``(seconds after the start, header, class)``. Times: the D-686 UTC clock
#: (the drive starts at 13:20:00 UTC): 13:27:41, 13:33:09 and 13:38:52 are the three real
#: alerts; the two SYSTEM alerts describe Kismet itself.
ALERTS = (
    (5, "DATASOURCEUP", "SYSTEM"),
    (7 * 60 + 41, "DEAUTHFLOOD", "DENIAL"),
    (13 * 60 + 9, "BCASTDISCON", "DENIAL"),
    (18 * 60 + 52, "APSPOOF", "SPOOF"),
    (19 * 60 + 50, "LOGROTATE", "SYSTEM"),
)
#: The access point each alert names as its source.
ALERT_SOURCES = (None, "S3", "S6", "S8", None)

#: N1 is mobile: its location box spans this many metres. S4 and S8 are not.
N1_SPAN_M = 2400
#: D-771 (N-01): the server serves a box's corner-to-corner haversine as span_m and rounds a
#: span above 1,000 m UP to the next tenth of a kilometre. The east-west leg alone is 2,400 m, and
#: the latitude pad adds about 0.02 m to the diagonal, which read 2.5 km. The west edge is solved on
#: the diagonal so it sits just under 2,400 m (D-766: generated figures stay just under their
#: integer, because the server rounds up), mid-way in the 2399.5 to 2400 window.
N1_DIAGONAL_M = 2399.75
N1_ID = "N1"


def _hav(lat1, lon1, lat2, lon2):
    """Great-circle metres between two points."""
    radius = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(x))


def _freq_khz(channel):
    """Centre frequency in kHz of a 2.4 or 5 GHz channel."""
    if channel <= 14:
        return 2_407_000 + 5_000 * channel
    return 5_000_000 + 5_000 * channel


def _unnamed_specs():
    """The 36 unnamed networks, in a fixed order, as dicts of everything the writer needs."""
    keys = []  # (family, index, security key, pmf, channel, power or None)
    keys += [(f, i, "ent", "required", None, None) for f, i in UNNAMED_ENT]
    keys += [(f, i, "wpa3t", "capable", ch, p) for f, i, ch, p in UNNAMED_WPA3T]
    cisco_rest = [F0] + [("cisco", i) for i in range(35, 50)]
    iana_rest = [("iana", i) for i in range(37, 49)]
    for f, i in cisco_rest + iana_rest:
        key = (f, i)
        if key in UNNAMED_OPEN:
            sec, pmf = "open", None
        elif key in UNNAMED_WEP:
            sec, pmf = "wep", None
        elif key in UNNAMED_WPA:
            sec, pmf = "wpa", None
        elif key in UNNAMED_UNKNOWN:
            sec, pmf = "unknown", None
        elif key in UNNAMED_TKIP_BESIDE:
            sec, pmf = "wpa2tkip", "absent"
        elif key in UNNAMED_WPA2_REQUIRED:
            sec, pmf = "wpa2", "required"
        elif key in UNNAMED_WPA2_CAPABLE:
            sec, pmf = "wpa2", "capable"
        else:
            sec, pmf = "wpa2", "absent"
        keys.append((f, i, sec, pmf, None, None))

    specs = []
    five_ghz_left = UNNAMED_FIVE_GHZ
    unplaced_left = UNNAMED_UNPLACED_EXTRA
    for k, (f, i, sec, pmf, channel, power) in enumerate(keys):
        key = (f, i)
        if channel is None:
            if key == F0:
                channel = 6
            elif five_ghz_left > 0:
                channel = FIVE_GHZ_CHANNELS[(UNNAMED_FIVE_GHZ - five_ghz_left) % len(FIVE_GHZ_CHANNELS)]
                five_ghz_left -= 1
            else:
                channel = TWO_GHZ_CHANNELS[k % len(TWO_GHZ_CHANNELS)]
        if power is None:
            power = None if key == F0 else -(52 + (k * 7) % 38)
        if key in UNNAMED_NOT_LOCATED:
            tier = "none"
        elif key in UNNAMED_FIXED_TIER:
            tier = UNNAMED_FIXED_TIER[key]
        elif unplaced_left > 0:
            tier, unplaced_left = "none", unplaced_left - 1
        else:
            tier = "native"
        metre = F0_METRE if key == F0 else 250 + (k * 331) % 11_500
        specs.append(
            {
                "id": "F0" if key == F0 else f"U{k:02d}",
                "essid": "",
                "family": f,
                "index": i,
                "sec": sec,
                "channel": channel,
                "power": power,
                "metre": metre,
                "pmf": pmf,
                "tier": tier,
                "record": key not in UNNAMED_NO_RECORD,
            }
        )
    return specs


def ap_specs():
    """All 48 access points of drive 2: the twelve named, then the 36 unnamed."""
    specs = []
    for ident, essid, family, index, sec, channel, power, metre, pmf, tier in NAMED_APS:
        specs.append(
            {
                "id": ident,
                "essid": essid,
                "family": family,
                "index": index,
                "sec": sec,
                "channel": channel,
                "power": power,
                "metre": metre,
                "pmf": pmf,
                "tier": tier,
                "record": True,
            }
        )
    specs += _unnamed_specs()
    _lay_out_natives(specs)
    return specs


def fix_seconds():
    """The whole seconds that carry a track fix: the late start, less the one long gap."""
    return [
        s
        for s in range(TRACK_START_S, DURATION_S + 1)
        if not GAP_FIRST_S < s < GAP_NEXT_S
    ]


def fix_times():
    """Every track fix time in seconds after the start: whole seconds plus the 2 Hz halves."""
    times = [float(s) for s in fix_seconds()]
    for first, length in DOUBLE_RATE:
        times += [s + 0.5 for s in range(first, first + length)]
    return sorted(times)


def metre_at(second):
    """The route metre the steady car has reached at ``second`` (the recorder's clock)."""
    return (second - TRACK_START_S) * METRES_PER_SECOND


def nearest_fix_second(metre):
    """The whole second of the fix nearest ``metre``, which is never inside the gap."""
    second = TRACK_START_S + round(metre / METRES_PER_SECOND)
    assert second in set(fix_seconds()), "a native peak was placed where the track has no fix"
    return second


def _free_metres(count, taken):
    """``count`` route metres for unnamed natives: spread out, clear of corners and the gap.

    A peak sits on a fix and is offset sideways by its residual, so it must be far enough from
    a corner (where a fix of the next leg could be nearer) and outside the gap (where no fix
    is near), and apart from the named networks.
    """
    corners = (3600, 6000, 9600)
    gap_lo = metre_at(GAP_FIRST_S) - 150
    gap_hi = metre_at(GAP_NEXT_S) + 150
    picked = []
    metre = 250
    while len(picked) < count and metre < LOOP_M - 250:
        clear = (
            all(abs(metre - c) > 250 for c in corners)
            and not gap_lo < metre < gap_hi
            and all(abs(metre - m) > 60 for m in taken)
            and all(metre - m >= 300 for m in picked)
        )
        if clear:
            picked.append(metre)
        metre += 10
    assert len(picked) == count, "not enough room on the route for the unnamed natives"
    return picked


def _lay_out_natives(specs):
    """Give every native network its role, residual, speed bucket and route metre, in place.

    Of the 33 natives two cannot be tested (the first two unnamed ones that are not a
    query-builder row): ``early`` is heard before the track starts and ``gap`` in the middle
    of the long gap. The other 31 are tested: the ten named, the three query rows and 18
    fillers. A network without a peak keeps no residual.
    """
    unnamed_native = [s for s in specs if s["tier"] == "native" and s["id"][0] == "U"]
    query_rows = [s for s in unnamed_native if (s["family"], s["index"]) in QUERY_ROW_RESIDUAL_M]
    others = [s for s in unnamed_native if s not in query_rows]
    assert len(query_rows) == 3 and len(others) == 20
    for spec in specs:
        spec["role"] = None
        spec["residual_m"] = None
        spec["speed"] = "moving"
    others[0]["role"] = "early"
    others[1]["role"] = "gap"
    fillers = others[2:]
    assert len(fillers) == len(FILLER_RESIDUAL_M) == 18
    for spec in specs:
        if spec["tier"] == "native" and spec["id"] in NAMED_RESIDUAL_M:
            spec["residual_m"] = NAMED_RESIDUAL_M[spec["id"]]
    for spec in query_rows:
        spec["residual_m"] = QUERY_ROW_RESIDUAL_M[(spec["family"], spec["index"])]
    for k, (spec, residual) in enumerate(zip(fillers, FILLER_RESIDUAL_M, strict=True)):
        spec["residual_m"] = residual
        if k < NO_SPEED_FILLERS:
            spec["speed"] = "none"
        elif k < NO_SPEED_FILLERS + SLOW_FILLERS:
            spec["speed"] = "slow"
    taken = [s["metre"] for s in specs if s["tier"] == "native" and s["id"][0] != "U"]
    tested_unnamed = query_rows + fillers
    for spec, metre in zip(tested_unnamed, _free_metres(len(tested_unnamed), taken), strict=True):
        spec["metre"] = metre


def client_specs(shared):
    """Drive 2's 31 clients: N1's two, the four ``shared`` with drive 1, then 25 new.

    ``shared`` is a sequence of ``(family, index, associated AP id or None)`` for stations
    drive 1 also heard. Each spec carries ``assoc`` as an AP id (resolved by the caller of
    ``write_drive``) and its probes and power.
    """
    out = []
    for family, index, probes, power in N1_CLIENTS:
        out.append(
            {"family": family, "index": index, "assoc": N1_ID, "probes": probes, "power": power}
        )
    for k, (family, index, assoc) in enumerate(shared):
        out.append(
            {
                "family": family,
                "index": index,
                "assoc": assoc,
                "probes": (),
                "power": -(57 + 4 * k),
            }
        )
    for k in range(NEW_CLIENT_COUNT):
        out.append(
            {
                "family": NEW_CLIENT_FAMILIES[k % len(NEW_CLIENT_FAMILIES)],
                "index": NEW_CLIENT_FIRST_INDEX + k,
                "assoc": None,
                "probes": (),
                "power": -(58 + (k * 5) % 30),
            }
        )
    return out


def _span_lon_diag(south, north, lon_east, metres):
    """The west longitude whose box ``(south, west)`` to ``(north, lon_east)`` has a corner-to-corner
    great-circle distance of ``metres`` (the measure the backend serves as span_m)."""
    low, high = 0.0, 1.0
    while _hav(south, lon_east - high, north, lon_east) < metres:
        high *= 2
    for _ in range(80):
        mid = (low + high) / 2
        if _hav(south, lon_east - mid, north, lon_east) < metres:
            low = mid
        else:
            high = mid
    return lon_east - (low + high) / 2


def _crypt_fields(sec):
    bits, text, _cls = SECURITY[sec]
    return bits, text


def _device_blob(spec, start_s, end_s, peak, box):
    """The ``devices.device`` JSON of one access point."""
    bits, text = _crypt_fields(spec["sec"])
    base = {
        "kismet.device.base.channel": str(spec["channel"]),
        "kismet.device.base.frequency": _freq_khz(spec["channel"]),
        "kismet.device.base.crypt": text,
        "kismet.device.base.manuf": "",
    }
    if spec["record"]:
        # Every record of a hidden network carries the cloaked flag and an empty name.
        named = bool(spec["essid"])
        rec = {
            "dot11.advertisedssid.ssid": spec["essid"],
            "dot11.advertisedssid.cloaked": 0 if named else 1,
            "dot11.advertisedssid.crypt_bitfield": bits,
            "dot11.advertisedssid.crypt_string": text,
            "dot11.advertisedssid.last_time": end_s,
        }
        if spec["pmf"] in PMF_FLAGS:
            required, supported = PMF_FLAGS[spec["pmf"]]
            rec["dot11.advertisedssid.wpa_mfp_required"] = required
            rec["dot11.advertisedssid.wpa_mfp_supported"] = supported
        dot11 = {"dot11.device.advertised_ssid_map": [rec]}
    else:
        # No SSID record at all, so the crypt string decides the class and the PMF row
        # reads "no record". The classifier wants a bare WPA2 token beside the PSK token.
        base["kismet.device.base.crypt"] = "WPA2 WPA2-PSK AES-CCMP"
        dot11 = {}
    if peak is not None:
        lat, lon, when = peak
        base["kismet.device.base.signal"] = {
            "kismet.common.signal.peak_loc": {
                "kismet.common.location.geopoint": [lon, lat],
                "kismet.common.location.alt": 300.0,
                "kismet.common.location.fix": 3,
                "kismet.common.location.time_sec": when,
                "kismet.common.location.time_usec": 0,
            }
        }
    if box is not None:
        min_lat, min_lon, max_lat, max_lon = box
        base["kismet.device.base.location"] = {
            "kismet.common.location.min_loc": {
                "kismet.common.location.geopoint": [min_lon, min_lat]
            },
            "kismet.common.location.max_loc": {
                "kismet.common.location.geopoint": [max_lon, max_lat]
            },
        }
    if dot11:
        base["dot11.device"] = dot11
    return json.dumps(base).encode("utf-8")


def _offset_sideways(lat, lon, heading, metres):
    """``(lat, lon)`` moved ``metres`` to the left of travel, by the same degree metres."""
    east = round(math.sin(math.radians(heading - 90)))
    north = round(math.cos(math.radians(heading - 90)))
    return (
        lat + north * metres / M_PER_DEG,
        lon + east * metres / (M_PER_DEG * math.cos(math.radians(lat))),
    )


def native_position(spec, loop_point):
    """``(lat, lon, second, metre)`` of a native network's peak, from its role and residual.

    A tested peak sits exactly on a track fix (so its time offset is zero) and is moved
    sideways by its residual less ``RESIDUAL_MARGIN_M``. The ``early`` peak is heard before
    the track starts and the ``gap`` peak in the middle of the long gap; neither is tested.
    """
    if spec["role"] == "early":
        lat, lon, _ = loop_point(0)
        return lat, lon, EARLY_PEAK_S, 0.0
    if spec["role"] == "gap":
        metre = metre_at(GAP_PEAK_S)
        lat, lon, _ = loop_point(metre)
        return lat, lon, GAP_PEAK_S, metre
    second = nearest_fix_second(spec["metre"])
    metre = metre_at(second)
    lat, lon, heading = loop_point(metre)
    lat, lon = _offset_sideways(lat, lon, heading, spec["residual_m"] - RESIDUAL_MARGIN_M)
    return lat, lon, second, metre


def _device_row(mac_text, dtype, first, last, power, blob, box=None, peak=None):
    lat_lo = lon_lo = lat_hi = lon_hi = avg_lat = avg_lon = 0.0
    if box is not None:
        lat_lo, lon_lo, lat_hi, lon_hi = box
    if peak is not None:
        avg_lat, avg_lon = peak[0], peak[1]
    return {
        "first_time": first,
        "last_time": last,
        "devkey": f"DEMO_{mac_text}",
        "phyname": "IEEE802.11",
        "devmac": mac_text,
        "strongest_signal": power,
        "min_lat": lat_lo,
        "min_lon": lon_lo,
        "max_lat": lat_hi,
        "max_lon": lon_hi,
        "avg_lat": avg_lat,
        "avg_lon": avg_lon,
        "bytes_data": 0,
        "type": dtype,
        "device": blob,
    }


#: Packets logged per native network, and per network heard but never placed: 27 natives log
#: 420 and 6 log 419 (13,854 in all, each with a position); 6 of the 15 unplaced networks log
#: 305 and 9 log 304 (4,566 in all, none with a position).
NATIVE_PACKETS = (420, 419)
NATIVE_PACKET_TOTAL = 13_854
UNPLACED_PACKETS = (305, 304)
UNPLACED_PACKET_TOTAL = 4_566


def _split(total, count, high, low):
    """``count`` sizes of ``high`` or ``low`` (``high`` = ``low`` + 1) that add to ``total``."""
    highs = total - low * count
    assert 0 <= highs <= count and high == low + 1
    return [high] * highs + [low] * (count - highs)


def _packet_row(mac_text, when, lat, lon, power, channel):
    return {
        "ts_sec": when,
        "ts_usec": 0,
        "phyname": "IEEE802.11",
        "sourcemac": mac_text,
        "destmac": ZERO_MAC,
        "transmac": ZERO_MAC,
        "frequency": float(_freq_khz(channel)),
        "devkey": "0",
        "lat": lat,
        "lon": lon,
        "alt": 300.0,
        "speed": METRES_PER_SECOND * 3.6,
        "heading": 90.0,
        "packet_len": 32,
        "signal": power,
        "datasource": "demo-source",
        "dlt": 127,
        "packet": b"demo-frame",
        "error": 0,
        "tags": "",
        "datarate": 1.0,
        "hash": 0,
        "packetid": 0,
        "packet_full_len": 32,
    }


def _alert_row(when, header, alert_class, source):
    body = {
        "kismet.alert.header": header,
        "kismet.alert.class": alert_class,
        "kismet.alert.timestamp": float(when),
        "kismet.alert.text": "demo alert text the ingest never reads",
    }
    if source is not None:
        body["kismet.alert.source_mac"] = source
    return {
        "ts_sec": when,
        "ts_usec": 0,
        "phyname": "IEEE802.11",
        "devmac": source or ZERO_MAC,
        "lat": 0.0,
        "lon": 0.0,
        "header": header,
        "json": json.dumps(body).encode("utf-8"),
    }


def build_model(start, *, mac, loop_point, shared):
    """Drive 2 as ``(devices, packets, alerts)`` row dicts, ready for ``write_capture``.

    ``start`` is the drive's UTC start (a datetime), ``mac`` builds an address from a family
    and an index, ``loop_point`` gives ``(lat, lon, heading)`` at a route metre, and
    ``shared`` is the ``(family, index, AP id)`` list of stations drive 1 also heard.
    """
    t0 = int(start.timestamp())
    t_end = t0 + DURATION_S
    devices, packets = [], []
    ap_macs = {}
    seen = set()

    def claim(text):
        # An explicit raise, not an assert: ``python -O`` strips asserts (29-REVIEW IN-02).
        if text in seen:
            raise SystemExit("two demo devices share one address")
        seen.add(text)
        return text

    specs = ap_specs()
    native_sizes = iter(
        _split(NATIVE_PACKET_TOTAL, sum(1 for s in specs if s["tier"] == "native"), *NATIVE_PACKETS)
    )
    unplaced_sizes = iter(
        _split(UNPLACED_PACKET_TOTAL, sum(1 for s in specs if s["tier"] != "native"), *UNPLACED_PACKETS)
    )
    for spec in specs:
        text = claim(mac(spec["family"], spec["index"]))
        ap_macs[spec["id"]] = text
        peak = box = None
        if spec["tier"] == "native":
            lat, lon, second, metre = native_position(spec, loop_point)
            when = t0 + second
            peak = (lat, lon, when)
            # The box holds the peak: it is padded past the sideways offset of the peak.
            box_pad = max(BOX_PAD_M, (spec["residual_m"] or 0) + 1) / M_PER_DEG
            if spec["id"] == N1_ID:
                east_lat, east_lon, _ = loop_point(metre - N1_SPAN_M // 2)
                # D-771 (N-01): solved on the box diagonal, not the east-west leg, so the served
                # span_m is at least 2399.5 and below 2400 and reads 2.4 km after the round-up.
                west = _span_lon_diag(east_lat - box_pad, east_lat + box_pad, east_lon, N1_DIAGONAL_M)
                box = (east_lat - box_pad, west, east_lat + box_pad, east_lon)
            else:
                box = (lat - box_pad, lon - box_pad, lat + box_pad, lon + box_pad)
        else:
            when = t0 + min(TRACK_START_S + round(spec["metre"] / METRES_PER_SECOND), DURATION_S - 1)
        first, last = max(t0, when - 30), min(t_end, when + 30)
        power = 0 if spec["power"] is None else spec["power"]
        blob = _device_blob(spec, first, last, peak, box)
        devices.append(_device_row(text, "Wi-Fi AP", first, last, power, blob, box, peak))
        if peak is not None:
            for j in range(next(native_sizes)):
                packets.append(
                    _packet_row(
                        text,
                        min(max(when + j % 61 - 30, first), last),
                        peak[0],
                        peak[1],
                        power,
                        spec["channel"],
                    )
                )
        else:
            # Heard but never placed: the packets carry no position, so the ingest reads
            # them as logged without a valid position and writes no sighting.
            for j in range(next(unplaced_sizes)):
                packets.append(
                    _packet_row(text, min(max(when + j % 61 - 30, first), last), None, None, power, spec["channel"])
                )

    for spec in client_specs(shared):
        text = claim(mac(spec["family"], spec["index"]))
        assoc = ap_macs.get(spec["assoc"]) if spec["assoc"] else None
        dot11 = {}
        if assoc:
            dot11["dot11.device.last_bssid"] = assoc
        if spec["probes"]:
            dot11["dot11.device.probed_ssid_map"] = [
                {"dot11.probedssid.ssid": s} for s in spec["probes"]
            ]
        blob = json.dumps(
            {"kismet.device.base.channel": "0", "dot11.device": dot11}
        ).encode("utf-8")
        first, last = t0 + 60, t_end - 60
        devices.append(_device_row(text, "Wi-Fi Client", first, last, spec["power"], blob))

    for k in range(REMAINDER_BRIDGED + REMAINDER_DEVICE):
        dtype = "Wi-Fi Bridged" if k < REMAINDER_BRIDGED else "Wi-Fi Device"
        text = claim(mac(NEW_CLIENT_FAMILIES[k % 3], REMAINDER_FIRST_INDEX + k))
        blob = json.dumps({"kismet.device.base.channel": "0"}).encode("utf-8")
        devices.append(_device_row(text, dtype, t0 + 90, t_end - 90, -80, blob))

    alerts = []
    for (after, header, alert_class), source in zip(ALERTS, ALERT_SOURCES, strict=True):
        alerts.append(
            _alert_row(t0 + after, header, alert_class, ap_macs.get(source) if source else None)
        )
    return devices, packets, alerts


def write_capture(path, *, devices, packets, alerts):
    """Write a db v9 ``.kismet`` at ``path`` with parameterised inserts and no sidecar."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    for suffix in ("-journal", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE KISMET (kismet_version TEXT, db_version INT, db_module TEXT)")
        con.execute("INSERT INTO KISMET VALUES (?, ?, ?)", (VERSION_LABEL, DB_VERSION, "kismetlog"))
        for table, columns, rows in (
            ("devices", DEVICE_COLUMNS, devices),
            ("packets", PACKET_COLUMNS, packets),
            ("alerts", ALERT_COLUMNS, alerts),
        ):
            con.execute(f"CREATE TABLE {table} (" + ", ".join(f"{n} {t}" for n, t in columns) + ")")
            names = [n for n, _ in columns]
            con.executemany(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                [[row[n] for n in names] for row in rows],
            )
        con.commit()
    finally:
        con.close()
    for suffix in ("-journal", "-wal", "-shm"):
        if Path(str(path) + suffix).exists():
            raise SystemExit(f"a {suffix} sidecar is left beside {path}")
    return path


def _iso(epoch):
    import datetime as dt

    return dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _fix_speeds(specs, loop_point):
    """``{second: 'none' | 'slow'}`` for the track fixes the tested peaks sit on.

    A ``none`` fix logs no speed and a ``slow`` fix logs a speed under the floor; every other
    fix logs the car's steady speed.
    """
    out = {}
    for spec in specs:
        if spec["tier"] == "native" and spec["role"] is None and spec["speed"] != "moving":
            second = nearest_fix_second(spec["metre"])
            assert second not in out, "two peaks share one fix with different speeds"
            out[second] = spec["speed"]
    return out


def _iso_ms(epoch):
    import datetime as dt

    return dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def gpsjson_text(start, loop_point):
    """gpspipe -w output: a VERSION line then 1,176 3D TPV lines: one per second from the late
    start to the end, none inside the long gap, plus a second line half a second after each
    second of the three 2 Hz stretches."""
    t0 = int(start.timestamp())
    speeds = _fix_speeds(ap_specs(), loop_point)
    lines = ['{"class":"VERSION","release":"3.25","proto_major":3,"proto_minor":15}']
    for t in fix_times():
        lat, lon, heading = loop_point(metre_at(t))
        kind = speeds.get(t)
        if kind == "none":
            speed = ""
        else:
            speed = f'"speed":{SLOW_SPEED_MS if kind == "slow" else round(METRES_PER_SECOND, 1)},'
        lines.append(
            '{"class":"TPV","device":"/dev/demo-gps","mode":3,'
            f'"time":"{_iso_ms(t0 + t)}","lat":{lat:.7f},"lon":{lon:.7f},"altMSL":300,'
            f'"eph":5,{speed}"track":{heading}}}'
        )
    return "\n".join(lines) + "\n"


def meta_text(name, stamp, start):
    t0 = start.timestamp()
    first = _iso(t0).replace(".000Z", "Z")
    last = _iso(t0 + DURATION_S).replace(".000Z", "Z")
    return (
        f"session_id={name}-{stamp}\n"
        "tool=kismet\n"
        f"collector={VERSION_LABEL}\n"
        "host=demo-host\n"
        "kernel=demo-kernel\n"
        "interface=wlan-demo\n"
        "driver=demo-nic-driver\n"
        f"start={first}\n"
        f"end={last}\n"
        "channels=1,6,11,36,40,44,149\n"
        # D-771 (N-05): a band setting, as drive 1 writes, so derive_setup takes bands_source
        # "band" (a, b, g = 5 and 2.4 GHz, the same set the channel list gives) and the
        # channel-list caution does not fire. The channels line stays.
        "band=abg\n"
    )


def _sha256(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def write_drive(folder, name, *, start, stamp, mac, loop_point, shared):
    """Write drive 2's folder: the ``.kismet``, ``.gpsjson``, ``.meta`` and ``.sha256``.

    ``stamp`` is the collector's local wall-clock stamp (``YYYYMMDD-HHMMSS``). The manifest
    lists the capture and the track (the two files the integrity figure counts); the meta
    and the manifest are not listed. Returns ``(devices, packets, alerts)`` row counts.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    devices, packets, alerts = build_model(start, mac=mac, loop_point=loop_point, shared=shared)
    kismet_name = f"{name}-{stamp[:8]}-{stamp[9:11]}-{stamp[11:13]}-{stamp[13:15]}-1.kismet"
    write_capture(folder / kismet_name, devices=devices, packets=packets, alerts=alerts)
    gps_name = f"{name}-{stamp}.gpsjson"
    (folder / gps_name).write_text(gpsjson_text(start, loop_point))
    (folder / f"{name}-{stamp}.meta").write_text(meta_text(name, stamp, start))
    manifest = "".join(f"{_sha256(folder / n)}  {n}\n" for n in (kismet_name, gps_name))
    (folder / f"{name}-{stamp}.sha256").write_text(manifest)
    return len(devices), len(packets), len(alerts)
