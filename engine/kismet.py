"""The one opener for ``.kismet`` files (D-544).

Exactly one function in the repository opens a ``.kismet`` file: ``open_readonly``.
It lives in the engine, not in a root module, because Phase 23 ingests Kismet data
from here and the engine may not import the wrapper (D-33). Phase 22 holds only the
opener; Phase 23 adds ingest to this file and pins it then.

The immutable URI flag tells SQLite the file cannot change, so it takes no locks and
creates no sidecar. That is only safe on a CLOSED file: a hot ``-journal`` is
silently ignored when opened immutable (measured), which would read a half-written
state. The sidecar refusal therefore comes first, before ``sqlite3.connect``.

A ``.kismet`` is untrusted input parsed by SQLite, so the connection is hardened
(no trusted schema, no triggers, no views, no mmap). The hardening API needs
Python 3.12; on older interpreters ``open_readonly`` fails closed rather than
opening unhardened (D-553). Airodump ingest never calls this module.
"""

import dataclasses
import datetime
import json
import math
import os
import pathlib
import re
import sqlite3
import sys

from .ingest import (
    is_locally_admin,
    load_track,
    parse_meta,
    session_key_for,
    sha256,
)
from .oui import OUI

SIDECAR_SUFFIXES = ("-journal", "-wal", "-shm")

_HARDENING_FLAGS = (
    "SQLITE_DBCONFIG_TRUSTED_SCHEMA",
    "SQLITE_DBCONFIG_ENABLE_TRIGGER",
    "SQLITE_DBCONFIG_ENABLE_VIEW",
)


class KismetOpenRefused(Exception):
    """A journal, WAL or shm sidecar sits beside the file; ``args[0]`` is the suffix."""


class KismetHardeningUnavailable(Exception):
    """The SQLite hardening API is missing; ``args[0]`` is the running Python version."""

    def __str__(self):
        return (
            "opening a .kismet safely needs Python 3.12 or newer for SQLite hardening"
            f" (this is Python {self.args[0]})"
        )


def _hardening_available():
    return hasattr(sqlite3.Connection, "setconfig") and all(
        hasattr(sqlite3, n) for n in _HARDENING_FLAGS
    )


def open_readonly(path):
    """Open ``path`` read-only and immutable, hardened, refusing any sidecar."""
    if not _hardening_available():
        raise KismetHardeningUnavailable(sys.version.split()[0])
    real = pathlib.Path(path).resolve()
    for suffix in SIDECAR_SUFFIXES:
        if os.path.lexists(str(real) + suffix):
            raise KismetOpenRefused(suffix)
    con = sqlite3.connect(real.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        con.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
        con.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        con.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_VIEW, False)
        con.execute("PRAGMA mmap_size=0")
        con.execute("PRAGMA cell_size_check=ON")
    except BaseException:
        con.close()
        raise
    return con


# ---------------------------------------------------------------------------
# Phase 23: classification (pure functions, no I/O)
# ---------------------------------------------------------------------------

WIFI_PHY = "IEEE802.11"
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

# D-554. WDS and Ad-Hoc go to the AP table because airodump lists them as APs;
# Wi-Fi Device is remainder because Kismet could not classify it.
KISMET_TYPE_MAP = {
    "Wi-Fi AP": "ap",
    "Wi-Fi WDS AP": "ap",
    "Wi-Fi WDS": "ap",
    "Wi-Fi Ad-Hoc": "ap",
    "Wi-Fi Client": "client",
    "Wi-Fi Bridged": "remainder",
    "Wi-Fi Device": "remainder",
}

REMAINDER_REASONS = {
    "Wi-Fi Bridged": "wired, never transmitted",
    "Wi-Fi Device": "unclassified",
}
REASON_UNMAPPED = "type not in PROWL's mapping table"
REASON_NOT_WIFI = "not a Wi-Fi device"
REASON_BAD_MAC = "malformed device address"
REASON_DUPLICATE = "duplicate device address"
REASON_BAD_TIMES = "invalid first or last seen time"


def normalise_mac(raw):
    """Upper-cased, stripped address, or None when not a well-formed MAC string."""
    if not isinstance(raw, str):
        return None
    mac = raw.strip().upper()
    return mac if MAC_RE.match(mac) else None


def classify_device(phy, dtype, mac):
    """Return ``(destination, reason, warn)`` for one Kismet device.

    Anything unmapped, non-Wi-Fi or with a malformed address goes to the remainder
    with a data-quality warning; it is never ap or client by default (D-567).
    """
    if phy != WIFI_PHY:
        return ("remainder", REASON_NOT_WIFI, True)
    if normalise_mac(mac) is None:
        return ("remainder", REASON_BAD_MAC, True)
    if isinstance(dtype, str) and dtype in KISMET_TYPE_MAP:
        dest = KISMET_TYPE_MAP[dtype]
        reason = REMAINDER_REASONS.get(dtype) if dest == "remainder" else None
        return (dest, reason, False)
    return ("remainder", REASON_UNMAPPED, True)


# CR-01: JSON integers are unbounded; math.isfinite and "/ 1e6" raise OverflowError on
# one above the float range. Capture bytes are untrusted, so numbers are bounded first.
_INT_LIMIT = 2**63


def _num_ok(v):
    """True for a non-bool int within the SQLite integer range or a finite float."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(v, int):
        return -_INT_LIMIT < v < _INT_LIMIT
    return math.isfinite(v)


def band_from_khz(freq):
    """Band label from a frequency in kHz; "unknown" outside 2.4 and 5 GHz."""
    if not _num_ok(freq):
        return "unknown"
    if 2_400_000 <= freq <= 2_500_000:
        return "2.4"
    if 5_000_000 <= freq <= 5_925_000:
        return "5"
    return "unknown"


def channel_from_base(raw):
    """Positive integer channel, else None (channel -1 / blank -> NULL)."""
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def assoc_bssid(raw):
    """Associated BSSID, or None for the all-zero or broadcast address."""
    mac = normalise_mac(raw)
    if mac is None or mac in (":".join(["00"] * 6), ":".join(["FF"] * 6)):
        return None
    return mac


KMH_PER_MS = 3.6


def kmh_to_ms(v):
    """Kilometres per hour to metres per second (D-568).

    No Kismet speed is persisted in Phase 23; any future speed write must go
    through this helper.
    """
    return None if v is None else v / KMH_PER_MS


# Kismet crypt bit layout, packet_ieee80211.h @ kismet-2025-09-R1.
CRYPT_WEP = 1 << 0
CRYPT_WPA = 1 << 1
CRYPT_WPA1 = 1 << 2
CRYPT_WPA2 = 1 << 3
CRYPT_WPA3 = 1 << 4
CRYPT_WEP40 = 1 << 23
CRYPT_WEP104 = 1 << 24
CRYPT_TKIP = 1 << 25
CRYPT_CCMP128 = 1 << 26
CRYPT_BIP_CMAC128 = 1 << 27
CRYPT_GCMP128 = 1 << 28
CRYPT_GCMP256 = 1 << 29
CRYPT_CCMP256 = 1 << 30
CRYPT_BIP_GMAC128 = 1 << 31
CRYPT_BIP_GMAC256 = 1 << 32
CRYPT_BIP_CMAC256 = 1 << 33
CRYPT_OCB = 1 << 34
CRYPT_1X = 1 << 37
CRYPT_PSK = 1 << 38
CRYPT_1X_FT = 1 << 39
CRYPT_PSK_FT = 1 << 40
CRYPT_1X_SHA256 = 1 << 41
CRYPT_PSK_SHA256 = 1 << 42
CRYPT_TDLS = 1 << 43
CRYPT_SAE = 1 << 44
CRYPT_SAE_FT = 1 << 45
CRYPT_AP_PEER = 1 << 46
CRYPT_SUITEB = (1 << 47) | (1 << 48)
CRYPT_1X_FT_SHA384 = 1 << 49
CRYPT_FILS = (1 << 50) | (1 << 51) | (1 << 52) | (1 << 53)
CRYPT_OWE = 1 << 54
CRYPT_PSK_SHA384_FT = 1 << 55
CRYPT_PSK_SHA384 = 1 << 56
CRYPT_WPS = 1 << 57
CRYPT_EAP_METHODS = sum(1 << b for b in range(58, 63))

WEP_FAMILY = CRYPT_WEP | CRYPT_WEP40 | CRYPT_WEP104
ENTERPRISE_FAMILY = (
    CRYPT_1X
    | CRYPT_1X_FT
    | CRYPT_1X_SHA256
    | CRYPT_SUITEB
    | CRYPT_1X_FT_SHA384
    | CRYPT_EAP_METHODS
)
PSK_FAMILY = (
    CRYPT_PSK | CRYPT_PSK_FT | CRYPT_PSK_SHA256 | CRYPT_PSK_SHA384 | CRYPT_PSK_SHA384_FT
)
SAE_FAMILY = CRYPT_SAE | CRYPT_SAE_FT


def _string_security_class(s):
    """Fallback from Kismet's crypt string; empty is "unknown", never "open".

    A -SAE token cannot tell SAE from OWE (Kismet writes both as -SAE); it is
    treated as SAE here.
    """
    tokens = str(s or "").split()
    if not tokens:
        return "unknown"
    if tokens == ["Open"]:
        return "open"
    if any(t in ("WEP", "WEP40", "WEP104") for t in tokens):
        return "wep"
    for t in tokens:
        if t.endswith(("-EAP", "-PEAP", "-LEAP", "-TTLS", "-TLS")) or "-EAP-" in t:
            return "enterprise"
    has_psk = any(t.endswith("-PSK") for t in tokens)
    if any(t.endswith("-SAE") for t in tokens):
        return "wpa3_transition" if has_psk else "wpa3"
    if has_psk:
        if any(t in ("WPA2", "WPA3") for t in tokens):
            return "wpa2"
        if any(t in ("WPA", "WPA1") for t in tokens):
            return "wpa"
    return "unknown"


def kismet_security_class(bitfield, base_crypt):
    """Security class from the SSID record's crypt_bitfield; string only as fallback.

    ``bitfield`` is None when the device has no SSID record. First match wins.
    """
    if bitfield is None:
        return _string_security_class(base_crypt)
    if bitfield == 0:
        return "open"
    if bitfield & WEP_FAMILY:
        return "wep"
    if bitfield & ENTERPRISE_FAMILY:
        return "enterprise"
    if bitfield & SAE_FAMILY:
        return "wpa3_transition" if bitfield & PSK_FAMILY else "wpa3"
    if bitfield & CRYPT_OWE:  # D-566: the string says -SAE, the bit says OWE
        return "wpa3"
    if bitfield & PSK_FAMILY:
        if bitfield & (CRYPT_WPA2 | CRYPT_WPA3):
            return "wpa2"
        if bitfield & (CRYPT_WPA | CRYPT_WPA1):
            return "wpa"
        return "unknown"
    return "unknown"


def valid_position(lat, lon):
    """True for finite, in-range, non-(0,0) numeric coordinates."""
    for v in (lat, lon):
        if not _num_ok(v):
            return False
    if lat == 0 and lon == 0:
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180


def peak_position(signal):
    """``(lat, lon, t)`` from the peak location, or None when not located.

    Never reads the averaged location (it can be corrupt).
    """
    if not isinstance(signal, dict):
        return None
    pk = signal.get("kismet.common.signal.peak_loc")
    if not isinstance(pk, dict):
        return None
    geo = pk.get("kismet.common.location.geopoint")
    if not isinstance(geo, list) or len(geo) != 2:
        return None
    lon, lat = geo  # GeoJSON order: LON FIRST
    fix = pk.get("kismet.common.location.fix")
    if isinstance(fix, bool) or not isinstance(fix, int) or fix < 2:
        return None
    if not valid_position(lat, lon):
        return None
    sec = pk.get("kismet.common.location.time_sec")
    usec = pk.get("kismet.common.location.time_usec")
    ok = _int(sec) and _int(usec)
    t = sec + usec / 1e6 if ok else None
    return (lat, lon, t)


def location_box(location):
    """``(min_lat, min_lon, max_lat, max_lon)`` from the location object, or None.

    The same defensive walk as peak_position (GeoJSON order: LON FIRST). It applies
    no range or sanity rule: the read layer decides (D-618), so a rule change never
    needs a re-pin. The averaged location is never read (it can be corrupt).
    """
    if not isinstance(location, dict):
        return None
    pts = []
    for key in (
        "kismet.common.location.min_loc",
        "kismet.common.location.max_loc",
    ):
        corner = location.get(key)
        if not isinstance(corner, dict):
            return None
        geo = corner.get("kismet.common.location.geopoint")
        if not isinstance(geo, list) or len(geo) != 2:
            return None
        lon, lat = geo
        if not (_num_ok(lon) and _num_ok(lat)):
            return None
        pts.append((float(lat), float(lon)))
    return (pts[0][0], pts[0][1], pts[1][0], pts[1][1])


# ---------------------------------------------------------------------------
# Phase 23: the read phase (validates the whole capture, touches no PROWL database)
# ---------------------------------------------------------------------------


class KismetCaptureRefused(Exception):
    """Structural refusal. args[0] is a reason key, args[1] a dict of operand strings.

    Reasons: missing_table, missing_columns, db_version_changed, bad_device_record,
    bad_alert_record, capture_changed. The wrapper templates and escapes them; the engine formats no
    user message.
    """


REQUIRED_DEVICE_COLUMNS = (
    "devmac",
    "phyname",
    "type",
    "first_time",
    "last_time",
    "strongest_signal",
    "device",
)
REQUIRED_PACKET_COLUMNS = ("ts_sec", "ts_usec", "sourcemac", "signal", "lat", "lon")

EXTRACTED_KEYS = frozenset(
    {
        "mac",
        "kind",
        "kismet_type",
        "first_t",
        "last_t",
        "best_power",
        "channel",
        "band",
        "base_crypt",
        "privacy_raw",
        "bitfield",
        "security_class",
        "essid",
        "hidden",
        "last_bssid",
        "probes",
        "peak",
        "mfp_required",
        "mfp_supported",
        "box",
    }
)

_ZERO_MAC = ":".join(["00"] * 6)


@dataclasses.dataclass(frozen=True)
class KismetCapture:
    path: str
    filename: str
    sha256: str
    size: int
    kismet_version: str
    db_version: int
    device_total: int
    devices: tuple
    type_counts: tuple
    # RAW capture text (IN-01): never print it; cli.kismet_capture_warnings escapes.
    warnings: tuple
    sightings: tuple
    packets_total: int
    packets_no_device: int
    macs_no_device: int
    packets_zero_mac: int
    packets_no_position: int
    sightings_unlocated_devices: int
    # D-612 / D-615: header, class, time and the two addresses only; never the text.
    alerts: tuple
    alerts_read: bool


# D-631: a header or class longer than this refuses the capture (untrusted text).
ALERT_TEXT_MAX = 256


def _int(v):
    """A non-bool int within the SQLite integer range (CR-01: bounded for float maths)."""
    return isinstance(v, int) and not isinstance(v, bool) and -_INT_LIMIT < v < _INT_LIMIT


def _extract(mac, dtype, destination, first_t, last_t, strongest, d):
    dot11 = d.get("dot11.device") or {}
    if not isinstance(dot11, dict):
        raise TypeError("dot11.device is not an object")

    def recs(key):
        v = dot11.get(key)
        return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []

    adv = recs("dot11.device.advertised_ssid_map")
    resp = recs("dot11.device.responded_ssid_map")
    records = adv + resp
    bits = [
        r.get("dot11.advertisedssid.crypt_bitfield")
        for r in records
        if _int(r.get("dot11.advertisedssid.crypt_bitfield"))
    ]
    # WR-03: only an integer bitfield is evidence. A record without one leaves the
    # bitfield unknown, so the crypt string decides; it must never read as "open".
    bitfield = None
    if bits:
        bitfield = 0
        for b in bits:
            bitfield |= b

    def last_time(r):
        v = r.get("dot11.advertisedssid.last_time")
        return v if _int(v) else -1

    chosen = None
    if adv:
        chosen = max(adv, key=last_time)
    elif resp:
        chosen = max(resp, key=last_time)
    essid = ""
    cloaked = True
    if chosen is not None:
        ssid = chosen.get("dot11.advertisedssid.ssid")
        cloaked = bool(chosen.get("dot11.advertisedssid.cloaked"))
        if isinstance(ssid, str) and not cloaked:
            essid = ssid
    hidden = 1 if (chosen is None or cloaked or not essid) else 0

    base_crypt = d.get("kismet.device.base.crypt")
    base_crypt = base_crypt if isinstance(base_crypt, str) else ""
    privacy_raw = base_crypt
    if chosen is not None:
        cs = chosen.get("dot11.advertisedssid.crypt_string")
        if isinstance(cs, str) and cs:
            privacy_raw = cs

    def mfp_flag(key):
        v = chosen.get(key) if chosen is not None else None
        return v if isinstance(v, int) and not isinstance(v, bool) and v in (0, 1) else None

    is_ap = destination == "ap"
    out = {
        "mac": mac,
        "kind": destination,
        "kismet_type": dtype,
        "first_t": first_t,
        "last_t": last_t,
        "best_power": strongest if _int(strongest) and strongest != 0 else None,
        "channel": channel_from_base(d.get("kismet.device.base.channel")),
        "band": band_from_khz(d.get("kismet.device.base.frequency")),
        "base_crypt": base_crypt,
        "privacy_raw": privacy_raw,
        "bitfield": bitfield,
        "security_class": kismet_security_class(bitfield, base_crypt)
        if is_ap
        else None,
        "essid": essid,
        "hidden": hidden,
        "last_bssid": None
        if is_ap
        else assoc_bssid(dot11.get("dot11.device.last_bssid")),
        "probes": (),
        "peak": peak_position(d.get("kismet.device.base.signal")),
        # D-612: raw evidence for the read layer, which decides what it means.
        "mfp_required": mfp_flag("dot11.advertisedssid.wpa_mfp_required")
        if is_ap
        else None,
        "mfp_supported": mfp_flag("dot11.advertisedssid.wpa_mfp_supported")
        if is_ap
        else None,
        "box": location_box(d.get("kismet.device.base.location")),
    }
    if not is_ap:
        pm = dot11.get("dot11.device.probed_ssid_map")
        names = set()
        if isinstance(pm, list):
            for r in pm:
                if isinstance(r, dict):
                    s = r.get("dot11.probedssid.ssid")
                    if isinstance(s, str) and s:
                        names.add(s)
        out["probes"] = tuple(sorted(names))
    return out


def _refuse(reason, **operands):
    raise KismetCaptureRefused(reason, dict(operands))


def _check_schema(con, filename, kversion, dbv):
    for table, required in (
        ("devices", REQUIRED_DEVICE_COLUMNS),
        ("packets", REQUIRED_PACKET_COLUMNS),
    ):
        row = con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table,),
        ).fetchone()
        if row is None:
            _refuse(
                "missing_table",
                file=filename,
                kismet_version=str(kversion),
                db_version=str(dbv),
                table=table,
            )
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        missing = [c for c in required if c not in have]
        if missing:
            _refuse(
                "missing_columns",
                file=filename,
                kismet_version=str(kversion),
                db_version=str(dbv),
                table=table,
                columns=", ".join(missing),
            )


def _read_alerts(con, filename):
    """``(alerts, alerts_read)``: the alerts table's rows, or ``((), False)`` if absent.

    Only the header column and the class and two address keys of the row's JSON are
    read (D-615). A malformed row refuses the whole capture (D-631); no operand ever
    carries a capture value.
    """
    row = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'alerts'"
    ).fetchone()
    if row is None:
        return (), False
    have = {r[1] for r in con.execute("PRAGMA table_info(alerts)")}
    if not {"ts_sec", "ts_usec", "header", "json"} <= have:
        return (), False
    out = []
    cur = con.execute(
        "SELECT ts_sec, ts_usec, header, json FROM alerts ORDER BY ts_sec, ts_usec"
    )
    for ts_sec, ts_usec, header, blob in cur:
        try:
            body = json.loads(blob)
        except (ValueError, UnicodeDecodeError, TypeError, RecursionError):
            _refuse("bad_alert_record", file=filename, why="alert not JSON")
        if not isinstance(body, dict):
            _refuse("bad_alert_record", file=filename, why="alert not an object")
        alert_class = body.get("kismet.alert.class")
        for text in (header, alert_class):
            if not isinstance(text, str) or len(text) > ALERT_TEXT_MAX:
                _refuse("bad_alert_record", file=filename, why="alert text unusable")
        if not (_int(ts_sec) and _int(ts_usec)):
            _refuse("bad_alert_record", file=filename, why="alert time unusable")
        out.append(
            {
                "t": ts_sec + ts_usec / 1e6,
                "header": header,
                "alert_class": alert_class,
                "source_mac": assoc_bssid(body.get("kismet.alert.source_mac")),
                "dest_mac": assoc_bssid(body.get("kismet.alert.dest_mac")),
            }
        )
    return tuple(out), True


def read_capture(path):
    """Validate and read a whole Kismet capture into an in-memory model."""
    real = pathlib.Path(path).resolve()
    filename = real.name
    st1 = os.stat(real)
    digest = sha256(real)
    con = open_readonly(real)
    warnings = []
    ingested = []
    by_mac = {}  # normalised mac -> (kind, type key, has_peak)
    counts = {}  # (type, destination, reason) -> [devices, located, packets]
    sightings = []
    packets_total = no_device = zero_mac = no_position = unlocated = 0
    no_device_macs = set()
    device_total = 0
    alerts, alerts_read = (), False
    try:
        row = con.execute("SELECT kismet_version, db_version FROM KISMET").fetchone()
        kversion = row[0] if row else None
        dbv = row[1] if row else None
        if not _int(dbv) or dbv != 9:
            _refuse(
                "db_version_changed",
                file=filename,
                kismet_version=str(kversion),
                db_version=str(dbv),
            )
        _check_schema(con, filename, kversion, dbv)

        cur = con.execute(
            "SELECT devmac, phyname, type, first_time, last_time, strongest_signal,"
            " device FROM devices ORDER BY devmac, phyname, type"
        )
        for devmac, phy, dtype, ft, lt, strongest, blob in cur:
            device_total += 1
            tname = dtype if isinstance(dtype, str) else str(dtype)
            try:
                d = json.loads(blob)
            except (ValueError, UnicodeDecodeError, TypeError, RecursionError):
                _refuse(
                    "bad_device_record",
                    file=filename,
                    why="not JSON",
                    kismet_type=tname,
                )
            if not isinstance(d, dict):
                _refuse(
                    "bad_device_record",
                    file=filename,
                    why="not an object",
                    kismet_type=tname,
                )
            dest, reason, warn = classify_device(phy, dtype, devmac)
            mac = normalise_mac(devmac)
            if dest != "remainder" and mac in by_mac and by_mac[mac][0] != "remainder":
                dest, reason, warn = "remainder", REASON_DUPLICATE, True
            if dest != "remainder" and not (_int(ft) and _int(lt) and ft <= lt):
                # WR-04: unusable times would null or corrupt the cross-session ap and
                # client rows, so the device is disclosed, not ingested (as a bad MAC is).
                dest, reason, warn = "remainder", REASON_BAD_TIMES, True
            if warn:
                warnings.append(f"{reason}: {tname}")
            peak = None
            if dest != "remainder":
                try:
                    rec = _extract(mac, tname, dest, ft, lt, strongest, d)
                except (
                    ValueError,
                    TypeError,
                    AttributeError,
                    ArithmeticError,
                    RecursionError,
                ):
                    _refuse(
                        "bad_device_record",
                        file=filename,
                        why="unreadable fields",
                        kismet_type=tname,
                    )
                ingested.append(rec)
                peak = rec["peak"]
            # WR-02: Kismet keys a device by (phy, mac), so a MAC can appear twice. An
            # ingested record owns the address; a remainder row never shadows it.
            if mac is not None and (
                mac not in by_mac or (by_mac[mac][0] == "remainder" and dest != "remainder")
            ):
                by_mac[mac] = (dest, (tname, dest, reason), peak is not None)
            c = counts.setdefault((tname, dest, reason), [0, 0, 0])
            c[0] += 1
            if peak is not None:
                c[1] += 1

        cur = con.execute(
            "SELECT ts_sec, ts_usec, sourcemac, signal, lat, lon FROM packets"
            " ORDER BY ts_sec, ts_usec"
        )
        for ts_sec, ts_usec, src, signal, lat, lon in cur:
            packets_total += 1
            mac = normalise_mac(src)
            if mac == _ZERO_MAC:
                zero_mac += 1
                continue
            info = by_mac.get(mac) if mac is not None else None
            if info is None:
                no_device += 1
                no_device_macs.add(src if mac is None else mac)
                continue
            kind, key, has_peak = info
            counts[key][2] += 1
            if kind == "remainder":
                continue
            if not (_int(ts_sec) and _int(ts_usec)) or not valid_position(lat, lon):
                no_position += 1
                continue
            power = signal if _int(signal) and signal != 0 else None
            sightings.append((kind, mac, ts_sec + ts_usec / 1e6, power, lat, lon))
            if not has_peak:
                unlocated += 1
        alerts, alerts_read = _read_alerts(con, filename)
    finally:
        con.close()
    st2 = os.stat(real)
    if (st1.st_ino, st1.st_size, st1.st_mtime_ns) != (
        st2.st_ino,
        st2.st_size,
        st2.st_mtime_ns,
    ):
        _refuse("capture_changed", file=filename)

    order = {"ap": 0, "client": 1, "remainder": 2}
    type_counts = tuple(
        {
            "kismet_type": k[0],
            "destination": k[1],
            "reason": k[2],
            "devices": v[0],
            "located": v[1],
            "packets": v[2],
        }
        for k, v in sorted(
            counts.items(), key=lambda kv: (order[kv[0][1]], kv[0][0], kv[0][2] or "")
        )
    )
    ingested.sort(key=lambda r: r["mac"])
    sightings.sort(key=lambda s: (s[2], s[1]))
    return KismetCapture(
        path=str(real),
        filename=filename,
        sha256=digest,
        size=st1.st_size,
        kismet_version=str(kversion),
        db_version=dbv,
        device_total=device_total,
        devices=tuple(ingested),
        type_counts=type_counts,
        warnings=tuple(warnings),
        sightings=tuple(sightings),
        packets_total=packets_total,
        packets_no_device=no_device,
        macs_no_device=len(no_device_macs),
        packets_zero_mac=zero_mac,
        packets_no_position=no_position,
        sightings_unlocated_devices=unlocated,
        alerts=alerts,
        alerts_read=alerts_read,
    )


# ---------------------------------------------------------------------------
# Phase 23: the write phase (one transaction into the frozen tables + kismet_*)
# ---------------------------------------------------------------------------

KISMET_SCHEMA_VERSION = 3  # v3 (D-613): MFP flags, location box, alerts; v2 is migrated in place on a write
ACCEPTED_SCHEMA_VERSIONS = (2, 3)  # v2 (WR-01): one row per full disposition


class KismetSchemaError(ValueError):
    """The kismet_* side tables carry a version this build does not understand."""


# D-588 (IN-03): the side-schema rule has ONE definition, kismet_schema_problem, shared
# by _create_kismet_schema (inside the write) and check_kismet_schema (a read-only check
# the CLI and the API run beside check_schema_version, before any --replace snapshot or
# delete, so a bad version is refused with nothing touched).
#
# D-589 / D-592 / D-600 (IN-08): a v1.1 PROWL recorded a .kismet as a source_file of
# kind 'other' with sha256 NULL (the frozen engine/ingest.py stores no hash), so the
# content-hash duplicate check cannot see it. find_kismet_phantom matches that shape by
# suffix, basename (case-insensitive) and byte size; a v2.0 row carries a hash and kind
# 'kismet' and is never a phantom. _write_rows re-checks it as its first statement,
# inside BEGIN IMMEDIATE, so a CLI and an API ingest racing across processes cannot both
# pass. A renamed file slips past; that gap is accepted (D-592).


def kismet_schema_problem(con):
    """Return why the kismet_* side schema on ``con`` is unusable, or None (D-588)."""
    present = {
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('kismet_schema', 'kismet_capture')"
        )
    }
    if "kismet_schema" not in present:
        return None
    versions = [r[0] for r in con.execute("SELECT version FROM kismet_schema")]
    if len(versions) == 1 and versions[0] in ACCEPTED_SCHEMA_VERSIONS:
        return None
    if (
        not versions
        and (
            "kismet_capture" not in present
            or con.execute("SELECT 1 FROM kismet_capture").fetchone() is None
        )
    ):
        return None
    accepted = " or ".join(str(v) for v in ACCEPTED_SCHEMA_VERSIONS)
    return f"kismet schema version {versions} is not {accepted}"


def check_kismet_schema(db_path):
    """Read-only D-588 check of ``db_path``'s kismet side schema; raise KismetSchemaError.

    A missing file, or one with no kismet_schema table, returns quietly: the write
    creates and stamps it. Opened ``?mode=ro`` and always closed.
    """
    if not os.path.exists(db_path):
        return
    con = sqlite3.connect(pathlib.Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        problem = kismet_schema_problem(con)
    finally:
        con.close()
    if problem is not None:
        raise KismetSchemaError(problem)


class KismetPhantomDuplicateError(ValueError):
    """This capture matches a v1.1 phantom session (D-589 / D-592)."""

    def __init__(self, session_key, filename):
        super().__init__("this capture matches a v1.1 phantom session")
        self.session_key = session_key
        self.filename = filename


_PHANTOM_SUFFIX = ".kismet"


def find_kismet_phantom(con, filename, size, exclude_session_id=-1):
    """Return the session_key of a v1.1 phantom holding this capture, or None (D-600).

    The zero-run condition is prowl doctor's KISMET_PHANTOM_SQL signature (BE-WR-02),
    so the refusal and doctor list the same sessions.
    """
    base = os.path.basename(filename)
    row = con.execute(
        "SELECT s.session_key FROM source_file sf JOIN session s ON s.id = sf.session_id"
        " WHERE sf.sha256 IS NULL AND sf.kind = 'other'"
        " AND NOT EXISTS (SELECT 1 FROM run r WHERE r.session_id = s.id)"
        " AND substr(lower(sf.filename), -length(?)) = ?"
        " AND lower(sf.filename) = lower(?) AND sf.bytes = ? AND s.id != ?"
        " ORDER BY s.id LIMIT 1",
        (_PHANTOM_SUFFIX, _PHANTOM_SUFFIX, base, size, exclude_session_id),
    ).fetchone()
    return row[0] if row else None


# T-02-16: a module-level literal tuple, never built from data. Child rows first;
# the session row itself is deleted by the caller.
DELETE_ORDER = ("kismet_device", "kismet_type_count", "kismet_alert", "kismet_capture")

_WARN_REASONS = (
    REASON_UNMAPPED,
    REASON_NOT_WIFI,
    REASON_BAD_MAC,
    REASON_DUPLICATE,
    REASON_BAD_TIMES,
)

_SCHEMA_SQL = os.path.join(os.path.dirname(__file__), "schema.sql")
_MANUF = os.path.join(os.path.dirname(__file__), "data", "manuf")


# D-613: the v3 additions in the fixed order the fresh DDL carries them, so a migrated
# v2 database and a fresh v3 one have identical table_info. Module-level literals.
_V3_COLUMNS = (
    ("kismet_device", "mfp_required", "ALTER TABLE kismet_device ADD COLUMN mfp_required INTEGER"),
    ("kismet_device", "mfp_supported", "ALTER TABLE kismet_device ADD COLUMN mfp_supported INTEGER"),
    ("kismet_device", "box_min_lat", "ALTER TABLE kismet_device ADD COLUMN box_min_lat REAL"),
    ("kismet_device", "box_min_lon", "ALTER TABLE kismet_device ADD COLUMN box_min_lon REAL"),
    ("kismet_device", "box_max_lat", "ALTER TABLE kismet_device ADD COLUMN box_max_lat REAL"),
    ("kismet_device", "box_max_lon", "ALTER TABLE kismet_device ADD COLUMN box_max_lon REAL"),
    ("kismet_capture", "side_version", "ALTER TABLE kismet_capture ADD COLUMN side_version INTEGER"),
    ("kismet_capture", "alerts_read", "ALTER TABLE kismet_capture ADD COLUMN alerts_read INTEGER"),
)


def _create_kismet_schema(con):
    """Create the PROWL-owned side tables. Never touches PRAGMA's schema stamp."""
    con.execute("CREATE TABLE IF NOT EXISTS kismet_schema (version INTEGER NOT NULL)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_capture ("
        " session_id INTEGER PRIMARY KEY REFERENCES session(id),"
        " kismet_version TEXT NOT NULL, db_version INTEGER NOT NULL,"
        " capture_sha256 TEXT NOT NULL, devices INTEGER NOT NULL,"
        " packets INTEGER NOT NULL, sightings INTEGER NOT NULL,"
        " sightings_unlocated_devices INTEGER NOT NULL,"
        " packets_no_device INTEGER NOT NULL, macs_no_device INTEGER NOT NULL,"
        " packets_zero_mac INTEGER NOT NULL, packets_no_position INTEGER NOT NULL,"
        " side_version INTEGER, alerts_read INTEGER)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_type_count ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " kismet_type TEXT NOT NULL,"
        " destination TEXT NOT NULL CHECK (destination IN ('ap','client','remainder')),"
        " reason TEXT, reason_key TEXT NOT NULL, warn INTEGER NOT NULL CHECK (warn IN (0,1)),"
        " devices INTEGER NOT NULL, located INTEGER NOT NULL,"
        " packets INTEGER NOT NULL,"
        " UNIQUE (session_id, kismet_type, destination, reason_key))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_device ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " mac TEXT NOT NULL,"
        " kind TEXT NOT NULL CHECK (kind IN ('ap','client')),"
        " kismet_type TEXT NOT NULL, crypt_bitfield INTEGER,"
        " peak_lat REAL, peak_lon REAL, peak_t REAL,"
        " mfp_required INTEGER, mfp_supported INTEGER,"
        " box_min_lat REAL, box_min_lon REAL, box_max_lat REAL, box_max_lon REAL,"
        " PRIMARY KEY (session_id, mac))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_alert ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " seq INTEGER NOT NULL, t REAL NOT NULL,"
        " header TEXT NOT NULL, alert_class TEXT NOT NULL,"
        " source_mac TEXT, dest_mac TEXT,"
        " PRIMARY KEY (session_id, seq))"
    )
    problem = kismet_schema_problem(con)  # D-588: the one shared rule
    if problem is not None:
        raise KismetSchemaError(problem)
    # D-613: a v2 database predates these columns. Nullable, no default: NULL means
    # "unknown" on a pre-v3 row. Literal statements only, run inside the ingest's own
    # BEGIN IMMEDIATE, so a failure rolls the DDL back with the rows.
    for table, column, ddl in _V3_COLUMNS:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if column not in have:
            con.execute(ddl)
    if con.execute("SELECT 1 FROM kismet_schema").fetchone() is None:
        con.execute(
            "INSERT INTO kismet_schema(version) VALUES (?)", (KISMET_SCHEMA_VERSION,)
        )
    else:
        con.execute(
            "UPDATE kismet_schema SET version = ? WHERE version != ?",
            (KISMET_SCHEMA_VERSION, KISMET_SCHEMA_VERSION),
        )


def _suffix_kind(base):
    return (
        "gpsjson"
        if base.endswith(".gpsjson")
        else "meta"
        if base.endswith(".meta")
        else "sha256"
        if base.endswith(".sha256")
        else "other"
    )


def _first_entry(folder, name, suffix):
    for entry in sorted(os.listdir(folder)):
        if entry.startswith(f"{name}-") and entry.endswith(suffix):
            return os.path.join(folder, entry)
    return None


def _int_or_zero(v):
    return int(v or 0)


def write_capture(con, capture, folder, name, *, tz_offset_min):
    """Write ``capture`` into the PROWL database on ``con`` in ONE transaction.

    ``con`` is injected so the engine opens no connection of its own. Any
    exception rolls everything back. Returns a stats dict shaped like
    ``engine.ingest_session``'s.
    """
    folder = str(folder)
    with open(_SCHEMA_SQL, encoding="utf-8") as fh:
        con.executescript(fh.read())  # commits any open transaction: before BEGIN
    con.execute("BEGIN IMMEDIATE")
    try:
        sid, skey = _write_rows(con, capture, folder, name, tz_offset_min)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return _stats(con, sid, skey)


def _write_rows(con, capture, folder, name, tz_offset_min):
    phantom = find_kismet_phantom(con, capture.filename, capture.size)  # D-589
    if phantom is not None:
        raise KismetPhantomDuplicateError(phantom, capture.filename)
    cur = con.cursor()
    oui = OUI(_MANUF)

    metafile = _first_entry(folder, name, ".meta")
    meta = parse_meta(metafile) if metafile else {}
    skey = session_key_for(folder, name)
    cur.execute(
        "INSERT INTO session(session_key,name,collector,host,kernel,interface,driver,"
        "band,dwell_ms,start_utc,end_utc,airodump_restarts,watchdog_events,has_track,"
        "tz_offset_min,ingested_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            skey,
            name,
            meta.get("collector", "kismet"),
            meta.get("host"),
            meta.get("kernel"),
            meta.get("interface"),
            meta.get("driver"),
            meta.get("band"),
            _int_or_zero(meta.get("dwell_ms")),
            meta.get("start"),
            meta.get("end"),
            _int_or_zero(meta.get("airodump_restarts")),
            _int_or_zero(meta.get("watchdog_events")),
            0,
            tz_offset_min,
            datetime.datetime.now(datetime.UTC).isoformat(),
        ),
    )
    sid = cur.lastrowid

    run_key = capture.filename.removesuffix(".kismet")
    cur.execute(
        "INSERT INTO run(session_id,run_key,cap_bytes,is_stub) VALUES(?,?,?,0)",
        (sid, run_key, capture.size),
    )
    run_id = cur.lastrowid

    manifest = {}
    shafile = _first_entry(folder, name, ".sha256")
    if shafile:
        with open(shafile, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split(None, 1)
                if len(parts) == 2:
                    manifest[parts[1].strip().lstrip("*")] = parts[0]

    entries = [
        e
        for e in sorted(os.listdir(folder))
        if e.startswith(f"{name}-") and os.path.isfile(os.path.join(folder, e))
    ]
    if capture.filename not in entries:
        entries.append(capture.filename)
    for base in entries:
        is_cap = base == capture.filename
        path = capture.path if is_cap else os.path.join(folder, base)
        exp = manifest.get(base)
        if not manifest:
            integ = "no_manifest"
        elif exp is None:
            integ = "not_listed"
        else:
            actual = capture.sha256 if is_cap else sha256(path)
            integ = "verified" if exp == actual else "mismatch"
        cur.execute(
            "INSERT INTO source_file(session_id,run_id,filename,kind,bytes,sha256,"
            "integrity) VALUES(?,?,?,?,?,?,?)",
            (
                sid,
                run_id if is_cap else None,
                base,
                "kismet" if is_cap else _suffix_kind(base),
                capture.size if is_cap else os.path.getsize(path),
                capture.sha256 if is_cap else None,
                integ,
            ),
        )

    tj = _first_entry(folder, name, ".gpsjson")
    if tj:
        load_track(tj, sid, cur)  # D-561: the route only, positions nothing here
        cur.execute("UPDATE session SET has_track=1 WHERE id=?", (sid,))

    allow = {r[0] for r in cur.execute("SELECT essid FROM self_ap_allowlist")}

    for rec in capture.devices:
        mac = rec["mac"]
        fs, ls = rec["first_t"], rec["last_t"]
        peak = rec["peak"]
        if rec["kind"] == "ap":
            if rec["bitfield"] is not None and not 0 <= rec["bitfield"] < 2**63:
                raise KismetSchemaError("crypt bitfield does not fit a signed 64-bit")
            cur.execute(
                "INSERT OR IGNORE INTO ap(bssid,locally_admin,manufacturer,"
                "first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?)",
                (mac, 1 if is_locally_admin(mac) else 0, oui.lookup(mac), fs, ls),
            )
            cur.execute(
                "UPDATE ap SET first_seen_utc=min(first_seen_utc,?),"
                "last_seen_utc=max(last_seen_utc,?) WHERE bssid=?",
                (fs, ls, mac),
            )
            cur.execute(
                "INSERT OR REPLACE INTO ap_session(session_id,bssid,essid,hidden,"
                "channel,band,privacy_raw,cipher_raw,auth_raw,security_class,"
                "best_power,beacons,is_self,first_seen_utc,last_seen_utc,"
                "est_lat,est_lon,est_method) "
                "VALUES(?,?,?,?,?,?,?,NULL,NULL,?,?,NULL,?,?,?,?,?,?)",
                (
                    sid,
                    mac,
                    rec["essid"],
                    rec["hidden"],
                    rec["channel"],
                    rec["band"],
                    rec["privacy_raw"],
                    rec["security_class"],
                    rec["best_power"],
                    1 if rec["essid"] in allow else 0,
                    fs,
                    ls,
                    peak[0] if peak else None,
                    peak[1] if peak else None,
                    "native_peak" if peak else None,
                ),
            )
        else:
            cur.execute(
                "INSERT OR IGNORE INTO client(mac,randomized,manufacturer,"
                "first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?)",
                (mac, 1 if is_locally_admin(mac) else 0, oui.lookup(mac), fs, ls),
            )
            cur.execute(
                "INSERT OR REPLACE INTO client_session(session_id,mac,assoc_bssid,"
                "best_power,first_seen_utc,last_seen_utc) VALUES(?,?,?,?,?,?)",
                (sid, mac, rec["last_bssid"], rec["best_power"], fs, ls),
            )
            for essid in rec["probes"]:
                cur.execute(
                    "INSERT OR IGNORE INTO probe VALUES(?,?,?)", (sid, mac, essid)
                )

    cur.executemany(
        "INSERT INTO sighting(session_id,run_id,t_utc,kind,mac,essid,power,security,"
        "lat,lon,pos_source,pos_dt_s,airodump_gps_lag_s) "
        "VALUES(?,?,?,?,?,NULL,?,NULL,?,?,'native',NULL,NULL)",
        [
            (sid, run_id, t, kind, mac, power, lat, lon)
            for (kind, mac, t, power, lat, lon) in capture.sightings
        ],
    )

    _create_kismet_schema(con)
    cur.execute(
        "INSERT INTO kismet_capture(session_id,kismet_version,db_version,"
        "capture_sha256,devices,packets,sightings,sightings_unlocated_devices,"
        "packets_no_device,macs_no_device,packets_zero_mac,packets_no_position,"
        "side_version,alerts_read) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            sid,
            capture.kismet_version,
            capture.db_version,
            capture.sha256,
            capture.device_total,
            capture.packets_total,
            len(capture.sightings),
            capture.sightings_unlocated_devices,
            capture.packets_no_device,
            capture.macs_no_device,
            capture.packets_zero_mac,
            capture.packets_no_position,
            KISMET_SCHEMA_VERSION,
            1 if capture.alerts_read else 0,
        ),
    )
    cur.executemany(
        "INSERT INTO kismet_type_count(session_id,kismet_type,destination,reason,"
        "reason_key,warn,devices,located,packets) VALUES(?,?,?,?,?,?,?,?,?)",
        [
            (
                sid,
                t["kismet_type"],
                t["destination"],
                t["reason"],
                t["reason"] or "",
                1 if t["reason"] in _WARN_REASONS else 0,
                t["devices"],
                t["located"],
                t["packets"],
            )
            for t in capture.type_counts
        ],
    )
    cur.executemany(
        "INSERT INTO kismet_device(session_id,mac,kind,kismet_type,crypt_bitfield,"
        "peak_lat,peak_lon,peak_t,mfp_required,mfp_supported,box_min_lat,box_min_lon,"
        "box_max_lat,box_max_lon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                sid,
                r["mac"],
                r["kind"],
                r["kismet_type"],
                r["bitfield"] if r["kind"] == "ap" else None,
                r["peak"][0] if r["peak"] else None,
                r["peak"][1] if r["peak"] else None,
                r["peak"][2] if r["peak"] else None,
                r["mfp_required"] if r["kind"] == "ap" else None,
                r["mfp_supported"] if r["kind"] == "ap" else None,
                r["box"][0] if r["box"] else None,
                r["box"][1] if r["box"] else None,
                r["box"][2] if r["box"] else None,
                r["box"][3] if r["box"] else None,
            )
            for r in capture.devices
        ],
    )
    cur.executemany(
        "INSERT INTO kismet_alert(session_id,seq,t,header,alert_class,source_mac,"
        "dest_mac) VALUES(?,?,?,?,?,?,?)",
        [
            (sid, i, a["t"], a["header"], a["alert_class"], a["source_mac"], a["dest_mac"])
            for i, a in enumerate(capture.alerts)
        ],
    )
    return sid, skey


def _stats(con, sid, skey):
    """Engine-shaped stats. SQL text copied from engine/ingest.py so the partition
    in cli.split_scopes (session-scoped vs DB-wide keys) stays valid."""
    cur = con.cursor()

    def q(s, *a):
        return cur.execute(s, a).fetchone()

    fi = q(
        "SELECT count(*),sum(integrity='verified'),sum(integrity='mismatch') "
        "FROM source_file WHERE session_id=?",
        sid,
    )
    tot = q(
        "SELECT count(*),sum(pos_source='track') FROM sighting WHERE session_id=?", sid
    )
    unk = q(
        "SELECT sum(manufacturer IS NULL),sum(manufacturer LIKE 'Locally%'),count(*) FROM ap"
    )
    return {
        "session_id": sid,
        "session_key": skey,
        "runs": q("SELECT count(*) FROM run WHERE session_id=?", sid)[0],
        "stub_runs": q(
            "SELECT count(*) FROM run WHERE session_id=? AND is_stub=1", sid
        )[0],
        "files": fi[0],
        "files_verified": fi[1] or 0,
        "files_mismatch": fi[2] or 0,
        "gps_fixes": q("SELECT count(*) FROM gps_fix WHERE session_id=?", sid)[0],
        "aps": q("SELECT count(*) FROM ap_session WHERE session_id=?", sid)[0],
        "self_aps": q(
            "SELECT count(*) FROM ap_session WHERE session_id=? AND is_self=1", sid
        )[0],
        "hidden_aps": q(
            "SELECT count(*) FROM ap_session WHERE session_id=? AND hidden=1", sid
        )[0],
        "locally_admin_aps": q("SELECT count(*) FROM ap WHERE locally_admin=1")[0],
        "security": dict(
            cur.execute(
                "SELECT security_class,count(*) FROM ap_session WHERE session_id=? "
                "GROUP BY security_class ORDER BY 2 DESC",
                (sid,),
            ).fetchall()
        ),
        "clients": q("SELECT count(*) FROM client_session WHERE session_id=?", sid)[0],
        "randomized_clients": q(
            "SELECT count(*) FROM client c JOIN client_session cs ON c.mac=cs.mac "
            "WHERE cs.session_id=? AND c.randomized=1",
            sid,
        )[0],
        "clients_with_probes": q(
            "SELECT count(DISTINCT mac) FROM probe WHERE session_id=?", sid
        )[0],
        "sightings": tot[0],
        "positioned_track": tot[1] or 0,
        "pct_track": round(100 * (tot[1] or 0) / tot[0], 1) if tot[0] else 0.0,
        "ap_estimates": q(
            "SELECT count(*) FROM ap_session WHERE session_id=? AND est_lat IS NOT NULL",
            sid,
        )[0],
        "top_vendors": dict(
            cur.execute(
                "SELECT manufacturer,count(*) c FROM ap WHERE manufacturer IS NOT NULL "
                "AND manufacturer NOT LIKE 'Locally%' GROUP BY manufacturer "
                "ORDER BY c DESC LIMIT 8"
            ).fetchall()
        ),
        "vendor_resolved": unk[2] - (unk[0] or 0) - (unk[1] or 0),
        "vendor_locally_admin": unk[1] or 0,
        "vendor_unresolved": unk[0] or 0,
        "vendor_total": unk[2],
    }
