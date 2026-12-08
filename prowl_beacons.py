"""PROWL beacon side-parse: AP uptime from the beacon TSF, plus IE and handshake facts.

This module lives at the repository ROOT, next to ``prowl_guards.py``, and for the
same reason that module's docstring gives. ``cli.py`` is a *wrapper* around the
validated engine (spec section 4, decision D-33), and both ``cli.py`` (the ingest
hook and the backfill command) and ``backend/`` (the API's ingest path and the
detail read) call into this code. A command-line wrapper that imported it from
``backend`` would depend on the web layer to run. The root is the only place both
the CLI and the API can import from without either one depending on the other.
``pyproject.toml`` declares it in ``py-modules`` alongside ``cli`` and
``prowl_guards``, which is what makes ``import prowl_beacons`` resolve from any
working directory.

Why the name is ``prowl_beacons``: the editable install's ``_EditableFinder`` is
APPENDED to ``sys.meta_path``, after ``PathFinder``, so a site-packages distribution
owning a colliding top-level name WINS the import. ``prowl-beacons`` returns HTTP
404 on PyPI. The name is pinned by measurement in ``tests/test_beacon_parse.py``,
which asserts ``prowl_beacons.__file__`` resolves inside this repository.

``engine/`` is WRAPPED, never edited (D-37). This module imports two names from
``engine.ingest`` (``epoch`` and ``sha256``) and adds nothing to it; it reads the capture files a second time,
after the engine has finished, rather than changing the engine's pass.

It reads NO ESSID/SSID information element. ESSIDs are untrusted, attacker-chosen
text, and the engine already owns them; the IE walk here reads only element 48
(RSN) and the WPA1 vendor element (221, ``00 50 F2 01``).

No key material is extracted (D-138 as amended). Handshake frames are COUNTED per
BSSID and nothing else: the EAPOL type byte is read to choose a counter and the
EAPOL body is never kept. ``HandshakeCounts`` holds integers only, so there is no
field that could carry a key.

The parser is hand-rolled (RESEARCH, Standard Stack): pcap and the three frame
layouts it needs are about 150 lines of ``struct``, and a dpkt/scapy dependency
would buy nothing this project uses. Every slice is length-checked first, so a
truncated or hostile capture becomes a STATUS, never an exception (D-132).

The uptime RULES live here once, as pure functions over ``Sample``:
``plausibility`` (D-126), ``linearity_verdict`` (D-128), ``sibling_counts``
(D-127) and ``uptime_state`` (D-143 amended). ``uptime_state`` is THE single
definition of an AP's uptime state: Plan 05's parse-time report counts and Plan
09's detail API both call it, so a report figure and a displayed row cannot
disagree. Kismet netxml, the second TSF source, is read by ``read_netxml``, and
its local times go through the engine's own ``epoch()`` (D-135).
"""

import dataclasses
import itertools
import os
import pathlib
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET

from backend.capture_text import escape_capture
from engine.ingest import epoch, sha256

# D-122/D-130: the side-schema's own version row. Never PRAGMA user_version.
BEACON_SCHEMA_VERSION = 1

# D-126: five Julian years. ref-drive's gap (largest plausible ~3.3 y, smallest
# implausible 7.8 y) means 365 vs 365.25 cannot move the count.
PLAUSIBLE_TSF_MAX_S = 5 * 365.25 * 86400

# D-127: sibling corroboration window (MAC distance) and TSF tolerance.
SIBLING_MAC_WINDOW = 8
SIBLING_TSF_TOL_S = 10.0

# D-128 / D-135: two-sample linearity tolerance and netxml's one-second time grain.
LINEARITY_TOL_S = 2.0
NETXML_TIME_RES_S = 1.0

# RESEARCH assumption A2: cap-vs-cap linearity floor and the crystal drift allowance.
CAP_LINEARITY_FLOOR_S = 1.0
CAP_DRIFT_PPM = 200

# T-07.1-01: libpcap's maximum snaplen. A larger declared record is corrupt.
MAX_RECORD_BYTES = 262144

# RESEARCH Pattern 1: raw 802.11 (what airodump writes) and radiotap.
LINKTYPE_IEEE802_11 = 105
LINKTYPE_RADIOTAP = 127

# D-132: every per-file parse status a beacon_file row can carry.
FILE_STATUSES = (
    "complete",
    "truncated",
    "corrupt",
    "unreadable",
    "missing",
    "unsupported_format",
    "skipped_stub",
    "skipped_no_run",
    "skipped_no_tz",
    "refused_path",
)

# D-132: the statuses whose frames were (at least partly) read.
PARSED_CAP_STATUSES = ("complete", "truncated")

# D-143 (amended): precedence is the tuple order reversed,
# not_parsed > no_beacon > implausible > disagree > estimate.
UPTIME_STATES = ("estimate", "no_beacon", "implausible", "disagree", "not_parsed")


class BeaconSchemaError(Exception):
    """The database carries a ``beacon_schema`` version this code does not know.

    Not a ``cli.CliError``: this module must not import ``cli``, because ``cli``
    imports this module. The CLI and the API map it at their own boundaries.
    """


class BeaconAnchorError(Exception):
    """A backfill could not anchor a file to the session it claims to belong to.

    The ``prowl_guards.GuardError`` shape: ``.filename`` names the file and
    ``.reason`` the failed check, and ``str(...)`` is the MESSAGE ALONE. Not
    related to ``GuardError`` or ``cli.CliError`` by inheritance; this module
    imports neither ``cli`` nor ``backend``.
    """

    def __init__(self, message, filename, reason):
        super().__init__(message)
        self.filename = filename
        self.reason = reason


@dataclasses.dataclass
class BeaconReading:
    """The FIRST beacon seen for one BSSID in one capture file."""

    bssid: str
    t_utc: float
    record_index: int
    tsf: int
    interval_tu: int
    capability: int
    rsn: dict | None
    rsn_raw_hex: str | None
    wpa1: dict | None
    wpa1_raw_hex: str | None
    ie_kind: str


@dataclasses.dataclass
class HandshakeCounts:
    """Handshake frame COUNTS for one BSSID (D-138). Integers only, by design."""

    eapol_key: int = 0
    eapol_other: int = 0
    sae_commit: int = 0
    sae_confirm: int = 0


@dataclasses.dataclass
class CapScan:
    """The result of one ``scan_cap`` pass: how far it got and what it saw."""

    status: str
    linktype: int | None
    records_read: int
    bytes_read: int
    beacons: dict[str, BeaconReading]
    handshakes: dict[str, HandshakeCounts]


# --- pcap container ------------------------------------------------------------

# RESEARCH Code Examples: the four classic-pcap magics (as they appear on disk) mapped
# to the struct endian of every header field and the divisor of the fractional time.
_PCAP_MAGICS = {
    b"\xd4\xc3\xb2\xa1": ("<", 1e6),
    b"\xa1\xb2\xc3\xd4": (">", 1e6),
    b"\x4d\x3c\xb2\xa1": ("<", 1e9),
    b"\xa1\xb2\x3c\x4d": (">", 1e9),
}
_PCAP_HEADER_BYTES = 24
_RECORD_HEADER_BYTES = 16

# 802.11 management frame: the fixed beacon fields end at 36, where the IEs start.
_BEACON_MIN_BYTES = 36
# Authentication frame: 24-byte header plus alg, seq, status.
_AUTH_MIN_BYTES = 30
_AUTH_ALG_SAE = 3

# Frame-control byte 1 flag bits.
_FC_TO_DS = 0x01
_FC_FROM_DS = 0x02
_FC_PROTECTED = 0x40
_FC_ORDER = 0x80

# LLC/SNAP header announcing EtherType 0x888E (EAPOL); EAPOL packet type 3 is Key.
_EAPOL_LLC_SNAP = b"\xaa\xaa\x03\x00\x00\x00\x88\x8e"
_EAPOL_TYPE_KEY = 3

# D-136 / D-137: the only two elements the walk reads.
_IE_RSN = 48
_IE_VENDOR = 221
_WPA1_OUI_TYPE = b"\x00\x50\xf2\x01"
_RSN_CAP_MFPR = 0x40
_RSN_CAP_MFPC = 0x80


def _iter_records(f, endian, divisor, scan):
    """Yield ``(record_index, t_utc, frame)`` for every WHOLE record in ``f``.

    Streams with bounded reads only. Updates ``scan.records_read`` and
    ``scan.bytes_read`` (the offset just past the last whole record) as it goes,
    and sets ``scan.status`` when it stops: ``complete`` at a clean end of file,
    ``truncated`` at a partial header or body, ``corrupt`` at a declared length
    above ``MAX_RECORD_BYTES`` -- decided BEFORE the body is read, so a hostile
    length can never drive a huge read (T-07.1-01).
    """
    fmt = endian + "IIII"
    while True:
        head = f.read(_RECORD_HEADER_BYTES)
        if not head:
            scan.status = "complete"
            return
        if len(head) < _RECORD_HEADER_BYTES:
            scan.status = "truncated"
            return
        ts, tfrac, incl, _orig = struct.unpack(fmt, head)
        if incl > MAX_RECORD_BYTES:
            scan.status = "corrupt"
            return
        frame = f.read(incl)
        if len(frame) < incl:
            scan.status = "truncated"
            return
        index = scan.records_read
        scan.records_read += 1
        scan.bytes_read += _RECORD_HEADER_BYTES + incl
        yield index, ts + tfrac / divisor, frame


def _strip_radiotap(frame):
    """The 802.11 frame inside a radiotap record, or None when the header is inconsistent.

    Walks the ``it_present`` words while bit 31 is set. Only the FIRST word's
    TSFT (bit 0) and Flags (bit 1) are interpreted: TSFT is 8 bytes aligned to 8
    from the start of the header, and Flags follows it. Flags bit 0x10 means the
    record carries a 4-byte FCS, which is dropped so the IE walk never reads it.
    """
    if len(frame) < 8:
        return None
    it_len = struct.unpack("<H", frame[2:4])[0]
    if it_len < 8 or it_len > len(frame):
        return None
    offset = 4
    present = []
    while True:
        if offset + 4 > it_len:
            return None
        word = struct.unpack("<I", frame[offset : offset + 4])[0]
        present.append(word)
        offset += 4
        if not word & 0x80000000:
            break
    flags = 0
    if present[0] & 0x1:  # TSFT
        offset += (-offset) % 8
        offset += 8
    if present[0] & 0x2:  # Flags
        if offset + 1 > it_len:
            return None
        flags = frame[offset]
    inner = frame[it_len:]
    if flags & 0x10:
        if len(inner) < 4:
            return None
        inner = inner[:-4]
    return inner


def _mac(raw):
    """Uppercase colon form of 6 address bytes."""
    return ":".join(f"{b:02X}" for b in raw)


def _walk_frame(frame, index, t_utc, scan):
    """Classify one 802.11 frame and record what it contributes. Never raises."""
    if len(frame) < 2:
        return
    fc = frame[0]
    ftype = (fc >> 2) & 3
    subtype = (fc >> 4) & 0xF
    if ftype == 0 and subtype == 8:
        _take_beacon(frame, index, t_utc, scan)
    elif ftype == 0 and subtype == 11:
        _count_auth(frame, scan)
    elif ftype == 2:
        _count_eapol(frame, subtype, scan)


def _counts_for(scan, bssid):
    """The ``HandshakeCounts`` for ``bssid``, created on first use."""
    counts = scan.handshakes.get(bssid)
    if counts is None:
        counts = scan.handshakes[bssid] = HandshakeCounts()
    return counts


def _count_auth(frame, scan):
    """SAE authentication (alg 3): seq 1 is a Commit, seq 2 a Confirm. BSSID is addr3."""
    if len(frame) < _AUTH_MIN_BYTES:
        return
    alg, seq, _status = struct.unpack("<HHH", frame[24:30])
    if alg != _AUTH_ALG_SAE or seq not in (1, 2):
        return
    counts = _counts_for(scan, _mac(frame[16:22]))
    if seq == 1:
        counts.sae_commit += 1
    else:
        counts.sae_confirm += 1


def _count_eapol(frame, subtype, scan):
    """Count one EAPOL frame by its type byte (D-138). Reads NOTHING else of it.

    Protected frames are skipped (their payload is ciphertext), as are WDS frames
    (ToDS+FromDS), which name no single BSSID. The header grows by 2 for QoS and
    by 4 more for QoS with the Order bit (HT control). Only the EAPOL packet-type
    byte is read; the EAPOL body is never sliced, kept or returned (T-07.1-03).
    """
    if len(frame) < 24:
        return
    flags = frame[1]
    if flags & _FC_PROTECTED:
        return
    to_ds, from_ds = flags & _FC_TO_DS, flags & _FC_FROM_DS
    if to_ds and from_ds:
        return
    hdr = 24
    if subtype & 8:  # QoS data
        hdr += 2
        if flags & _FC_ORDER:
            hdr += 4
    if len(frame) < hdr + len(_EAPOL_LLC_SNAP) + 2:
        return
    if frame[hdr : hdr + len(_EAPOL_LLC_SNAP)] != _EAPOL_LLC_SNAP:
        return
    eapol_type = frame[hdr + len(_EAPOL_LLC_SNAP) + 1]
    if to_ds:
        bssid = _mac(frame[4:10])
    elif from_ds:
        bssid = _mac(frame[10:16])
    else:
        bssid = _mac(frame[16:22])
    counts = _counts_for(scan, bssid)
    if eapol_type == _EAPOL_TYPE_KEY:
        counts.eapol_key += 1
    else:
        counts.eapol_other += 1


def _take_beacon(frame, index, t_utc, scan):
    """Store the FIRST beacon per BSSID (addr3). Probe responses never reach here."""
    if len(frame) < _BEACON_MIN_BYTES:
        return
    bssid = _mac(frame[16:22])
    if bssid in scan.beacons:
        return
    tsf, interval_tu, capability = struct.unpack("<QHH", frame[24:36])
    rsn_body, wpa1_body = _security_elements(frame, _BEACON_MIN_BYTES)
    scan.beacons[bssid] = BeaconReading(
        bssid=bssid,
        t_utc=t_utc,
        record_index=index,
        tsf=tsf,
        interval_tu=interval_tu,
        capability=capability,
        rsn=None if rsn_body is None else decode_rsn(rsn_body),
        rsn_raw_hex=None if rsn_body is None else rsn_body.hex(),
        wpa1=None if wpa1_body is None else decode_wpa1(wpa1_body),
        wpa1_raw_hex=None if wpa1_body is None else wpa1_body.hex(),
        ie_kind=ie_kind_of(rsn_body is not None, wpa1_body is not None),
    )


def _security_elements(frame, start):
    """The bodies of the first RSN element and the first WPA1 vendor element.

    Walks the TLVs from ``start`` by id and length ONLY. An element whose length
    overruns the frame ends the walk. Only id 48 and the 221 element whose value
    begins ``00 50 F2 01`` are ever sliced; the SSID element (id 0) and every
    other element are stepped over unread.
    """
    rsn_body = wpa1_body = None
    pos = start
    end = len(frame)
    while pos + 2 <= end:
        eid, elen = frame[pos], frame[pos + 1]
        value_at = pos + 2
        if value_at + elen > end:
            break
        if eid == _IE_RSN and rsn_body is None:
            rsn_body = frame[value_at : value_at + elen]
        elif (
            eid == _IE_VENDOR
            and wpa1_body is None
            and frame[value_at : value_at + 4] == _WPA1_OUI_TYPE
            and elen >= 4
        ):
            wpa1_body = frame[value_at : value_at + elen]
        pos = value_at + elen
    return rsn_body, wpa1_body


class _Cursor:
    """A bounded reader over an element body: every ``take`` checks the remainder."""

    def __init__(self, body):
        self.body = body
        self.pos = 0

    def take(self, n):
        """The next ``n`` bytes, or None (consuming nothing) when fewer remain."""
        if self.pos + n > len(self.body):
            return None
        chunk = self.body[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def u16(self):
        chunk = self.take(2)
        return None if chunk is None else struct.unpack("<H", chunk)[0]

    def selectors(self):
        """A ``<H`` count and that many 4-byte selectors, or None if either is short."""
        start = self.pos
        count = self.u16()
        if count is None:
            return None
        raw = self.take(4 * count)
        if raw is None:
            self.pos = start
            return None
        return [_selector(raw[i : i + 4]) for i in range(0, len(raw), 4)]


def _selector(b):
    """A verbatim ``OUI:type`` suite selector, shaped ``00-0F-AC:4``."""
    return f"{b[0]:02X}-{b[1]:02X}-{b[2]:02X}:{b[3]}"


def _empty_suite():
    return {
        "version": None,
        "group": None,
        "pairwise": None,
        "akm": None,
        "caps": None,
        "mfpc": None,
        "mfpr": None,
        "pmkid_count": None,
        "group_mgmt": None,
    }


def _decode_suites(cur, out):
    """version, group, pairwise[], akm[] into ``out``; False once a field is short.

    Every field after ``version`` is optional in the standard; a field that is not
    wholly present stops the decode and it, and everything after it, stays None.
    NEVER default-filled (RESEARCH: store NULL, never default).
    """
    out["version"] = cur.u16()
    if out["version"] is None:
        return False
    group = cur.take(4)
    if group is None:
        return False
    out["group"] = _selector(group)
    for key in ("pairwise", "akm"):
        out[key] = cur.selectors()
        if out[key] is None:
            return False
    return True


def decode_rsn(body):
    """Decode an RSN element BODY (id 48, without id/length) into the D-136 field set."""
    out = _empty_suite()
    cur = _Cursor(body)
    if not _decode_suites(cur, out):
        return out
    caps = cur.u16()
    if caps is None:
        return out
    out["caps"] = caps
    out["mfpr"] = bool(caps & _RSN_CAP_MFPR)
    out["mfpc"] = bool(caps & _RSN_CAP_MFPC)
    pmkid_count = cur.u16()
    if pmkid_count is None or cur.take(16 * pmkid_count) is None:
        return out
    out["pmkid_count"] = pmkid_count
    group_mgmt = cur.take(4)
    if group_mgmt is not None:
        out["group_mgmt"] = _selector(group_mgmt)
    return out


def decode_wpa1(body):
    """Decode a WPA1 vendor element BODY (starting ``00 50 F2 01``) into the same keys.

    The layout after the 4-byte OUI+type matches RSN up to the akm list, then an
    optional capabilities field. ``group_mgmt`` and ``pmkid_count`` are always
    None, and so are ``mfpc``/``mfpr``: management-frame protection is an RSN
    capability, and WPA1's capability bits do not define it.
    """
    out = _empty_suite()
    if body[:4] != _WPA1_OUI_TYPE:
        return out
    cur = _Cursor(body[4:])
    if not _decode_suites(cur, out):
        return out
    out["caps"] = cur.u16()
    return out


def ie_kind_of(rsn_present, wpa1_present):
    """``rsn`` / ``wpa1`` / ``both`` / ``none`` (D-137: no element is a stored state)."""
    if rsn_present and wpa1_present:
        return "both"
    if rsn_present:
        return "rsn"
    if wpa1_present:
        return "wpa1"
    return "none"


def scan_cap(path):
    """Read one capture file in a single streaming pass and return a ``CapScan``.

    Never raises for the CONTENT of the file (D-132): an unknown magic, a short
    global header or a linktype other than 105/127 is ``unsupported_format``; a
    file that ends mid-record is ``truncated``; a hostile record length is
    ``corrupt``. In every case the beacons read before the stop are kept, and
    ``records_read`` / ``bytes_read`` say how far the parse got. An ``OSError``
    while opening or reading is ``unreadable``.
    """
    scan = CapScan(
        status="unsupported_format",
        linktype=None,
        records_read=0,
        bytes_read=0,
        beacons={},
        handshakes={},
    )
    try:
        with open(path, "rb") as f:
            header = f.read(_PCAP_HEADER_BYTES)
            if len(header) < _PCAP_HEADER_BYTES or header[:4] not in _PCAP_MAGICS:
                return scan
            endian, divisor = _PCAP_MAGICS[header[:4]]
            scan.linktype = struct.unpack(endian + "I", header[20:24])[0]
            if scan.linktype not in (LINKTYPE_IEEE802_11, LINKTYPE_RADIOTAP):
                return scan
            scan.bytes_read = _PCAP_HEADER_BYTES
            for index, t_utc, frame in _iter_records(f, endian, divisor, scan):
                if scan.linktype == LINKTYPE_RADIOTAP:
                    frame = _strip_radiotap(frame)
                    if frame is None:
                        continue
                _walk_frame(frame, index, t_utc, scan)
    except OSError:
        scan.status = "unreadable"
    return scan


# --- netxml: the second TSF source (D-128, D-135) -----------------------------

# Pitfall 8: Kismet writes English day and month abbreviations whatever the
# capture host's locale, and ``strptime``'s %a/%b follow LC_TIME. A literal table
# and a regex read them the same way under every locale.
_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}  # fmt: skip
_KISMET_TIME = re.compile(r"^\w{3} (\w{3}) +(\d{1,2}) (\d{2}:\d{2}:\d{2}) (\d{4})$")


@dataclasses.dataclass
class NetxmlReading:
    """netxml's single TSF reading for one infrastructure BSSID.

    ``tsf`` is ``bsstimestamp`` (the last beacon or probe response airodump saw);
    the times are the NETWORK's ``first-time`` / ``last-time`` attributes, LOCAL
    in the file and UTC here, ``None`` when the text could not be read.
    """

    bssid: str
    tsf: int
    first_utc: float | None
    last_utc: float | None


@dataclasses.dataclass
class NetxmlScan:
    """The result of one ``read_netxml`` pass."""

    status: str
    networks_read: int
    samples: dict[str, NetxmlReading]
    #: WR-01: infrastructure networks whose <BSSID> is not six hex octets; skipped.
    bssids_rejected: int = 0


def kismet_local_to_utc(s, tz_offset_min):
    """``"Sat Apr 17 09:30:00 2021"`` (local at ``tz_offset_min``) to epoch seconds UTC.

    The arithmetic is the ENGINE's: the match is reformatted to
    ``%Y-%m-%d %H:%M:%S`` and handed to ``engine.ingest.epoch``, so the project
    has one timezone rule (D-135; spec section 11, local CSV vs UTC track). Raises
    ``ValueError`` for text that is not in Kismet's shape.
    """
    m = _KISMET_TIME.match(s)
    if m is None or m.group(1) not in _MONTHS:
        raise ValueError(f"not a Kismet time: '{escape_capture(s)}'")
    mon, day, hms, year = m.groups()
    return epoch(f"{year}-{_MONTHS[mon]:02d}-{int(day):02d} {hms}", tz_offset_min)


def _netxml_time(text, tz_offset_min):
    if text is None:
        return None
    try:
        return kismet_local_to_utc(text, tz_offset_min)
    except ValueError:  # an unreadable time costs that network its time, not the file
        return None


#: WR-01: the only BSSID shape a netxml reading may carry. Anything else would raise in
#: ``_nic24`` (aborting the whole session's parse) or store a wrong oui/nic24 that feeds
#: sibling matching.
_BSSID_RE = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$")


class _RejectedBssid(Exception):
    """An infrastructure network whose <BSSID> is not six colon-separated hex octets."""


def _netxml_sample(el, tz_offset_min):
    """The ``NetxmlReading`` of one infrastructure network, or None (no TSF > 0).

    Raises ``_RejectedBssid`` when a reading carries a malformed BSSID, so the caller
    can skip and count it (netxml is untrusted input; D-132: the bad part only).
    """
    bssid = (el.findtext("BSSID") or "").strip().upper()
    try:
        tsf = int((el.findtext("bsstimestamp") or "").strip())
    except ValueError:  # an absent or non-numeric bsstimestamp is no reading
        return None
    if not bssid or tsf <= 0:
        return None
    if not _BSSID_RE.match(bssid):
        raise _RejectedBssid
    return NetxmlReading(
        bssid=bssid,
        tsf=tsf,
        first_utc=_netxml_time(el.get("first-time"), tz_offset_min),
        last_utc=_netxml_time(el.get("last-time"), tz_offset_min),
    )


def read_netxml(path, tz_offset_min):
    """Stream a Kismet netxml and return a ``NetxmlScan``. Never raises for content.

    Reads BSSID, ``bsstimestamp`` and the ``first-time`` / ``last-time``
    ATTRIBUTES of each ``infrastructure`` ``wireless-network`` and nothing else
    (D-135's deferred list; the untrusted-ESSID rule). ``probe`` networks are
    counted in ``networks_read`` and otherwise skipped; a TSF of 0 is no sample.

    Offline and bounded (T-07.1-04): ElementTree's expat parser resolves NO
    external entity and never fetches the DOCTYPE's external DTD, and the bundled
    Expat (2.7.4 here, >= 2.7.2) carries the entity-expansion mitigations.
    ``iterparse`` streams and each network is cleared once read.
    """
    scan = NetxmlScan(status="complete", networks_read=0, samples={})
    try:
        for _, el in ET.iterparse(path, events=("end",)):
            if el.tag != "wireless-network":
                continue
            scan.networks_read += 1
            if el.get("type") == "infrastructure":
                try:
                    reading = _netxml_sample(el, tz_offset_min)
                except _RejectedBssid:
                    scan.bssids_rejected += 1
                    reading = None
                if reading is not None:
                    scan.samples[reading.bssid] = reading
            el.clear()
    except ET.ParseError:  # D-132: a cut or malformed file keeps what was read
        scan.status = "truncated"
    except FileNotFoundError:  # D-132: the file the run names is not on disk
        scan.status = "missing"
    except OSError:  # D-132: PermissionError and every other read failure
        scan.status = "unreadable"
    return scan


# --- verdicts: plausibility, linearity, siblings, uptime state ----------------------
#
# Every function below is pure and reads its constant from the module globals at
# CALL time, so one definition serves Plan 05's report counts and Plan 09's detail
# API, and a test's monkeypatch reaches it.


def tsf_hex(tsf):
    """The raw 64-bit TSF as exactly 16 lowercase hex digits (D-129: the raw beside the verdict)."""
    return f"{tsf:016x}"


def tsf_us_storable(tsf):
    """``tsf`` when SQLite's signed INTEGER can hold it, else None (Pitfall 2)."""
    return tsf if tsf < 2**63 else None


def plausibility(tsf):
    """D-126: ``"plausible"`` iff the TSF reads under ``PLAUSIBLE_TSF_MAX_S``."""
    return "plausible" if tsf / 1e6 < PLAUSIBLE_TSF_MAX_S else "implausible"


@dataclasses.dataclass(frozen=True)
class Sample:
    """One TSF reading of one BSSID in one session.

    ``source`` is ``"cap"`` (the first beacon of a run's capture, µs frame time) or
    ``"netxml"`` (Kismet's ``bsstimestamp``, timed by the network's ``last-time``).
    ``same_as_cap`` marks a netxml TSF identical to the cap TSF: the same frame,
    never a second sample (D-128; Pitfall 10).
    """

    source: str
    run: int | None
    t_utc: float
    tsf: int
    plausibility: str
    same_as_cap: bool


def _distinct(samples):
    return [s for s in samples if not s.same_as_cap]


def _cap_pair_ok(a, b):
    """Cap vs cap: both times are µs frame times, so the rule is symmetric (A2)."""
    dwall = b.t_utc - a.t_utc
    dtsf = (b.tsf - a.tsf) / 1e6
    tol = max(CAP_LINEARITY_FLOOR_S, CAP_DRIFT_PPM * 1e-6 * dwall)
    return abs(dtsf - dwall) <= tol


def _netxml_ok(ref, n):
    """netxml vs cap: wall advance is an UPPER bound on beacon advance.

    ``last-time`` is the last packet of ANY kind, floored to one second, while
    ``bsstimestamp`` is the last beacon's TSF (RESEARCH Pattern 4).
    """
    dwall = n.t_utc - ref.t_utc
    dtsf = (n.tsf - ref.tsf) / 1e6
    return -LINEARITY_TOL_S <= dtsf <= dwall + NETXML_TIME_RES_S + LINEARITY_TOL_S


def _netxml_reference(caps, n):
    """The cap sample of ``n``'s own run, else the latest cap before it, else None."""
    same_run = [c for c in caps if c.run is not None and c.run == n.run]
    if same_run:
        return same_run[-1]
    earlier = [c for c in caps if c.t_utc <= n.t_utc]
    return earlier[-1] if earlier else None


def linearity_verdict(samples):
    """D-128: do the DISTINCT samples advance like one counter?

    None when fewer than two distinct samples exist (``same_as_cap`` excluded) or
    no pair could be checked; ``"consistent"`` when every check passes; else
    ``"disagree"``.
    """
    distinct = _distinct(samples)
    if len(distinct) < 2:
        return None
    caps = sorted((s for s in distinct if s.source == "cap"), key=lambda s: s.t_utc)
    checks = [_cap_pair_ok(a, b) for a, b in itertools.pairwise(caps)]
    for n in distinct:
        if n.source != "netxml" or n.t_utc is None:
            continue
        ref = _netxml_reference(caps, n)
        if ref is not None:
            checks.append(_netxml_ok(ref, n))
    if not checks:
        return None
    return "consistent" if all(checks) else "disagree"


def _nic24(bssid):
    return int(bssid[9:].replace(":", ""), 16)


def sibling_counts(readings):
    """D-127: pairwise sibling counts per BSSID within ONE session.

    ``readings`` are ``(bssid, t_utc, tsf)`` cap beacons. Each BSSID is first
    reduced to its EARLIEST reading and only then kept if that reading is
    plausible (never the reverse, which would let a later frame stand in for an
    implausible first one). Two kept readings are siblings when they share the
    first three octets, their NIC24 values differ by 1..``SIBLING_MAC_WINDOW`` and
    their implied boot times differ by at most ``SIBLING_TSF_TOL_S``. Counted
    pairwise; clusters are never closed (RESEARCH: 264 non-transitive triples).
    Every input BSSID is in the result, 0 when it has no sibling.
    """
    first = {}
    for bssid, t_utc, tsf in readings:
        if bssid not in first or t_utc < first[bssid][0]:
            first[bssid] = (t_utc, tsf)
    counts = dict.fromkeys(first, 0)
    groups = {}
    for bssid, (t_utc, tsf) in first.items():
        if plausibility(tsf) == "plausible":
            groups.setdefault(bssid[:8], []).append((_nic24(bssid), t_utc - tsf / 1e6, bssid))
    for members in groups.values():
        members.sort()
        for i, (nic_a, boot_a, a) in enumerate(members):
            for nic_b, boot_b, b in members[i + 1 :]:
                if nic_b - nic_a > SIBLING_MAC_WINDOW:
                    break
                if nic_b - nic_a >= 1 and abs(boot_a - boot_b) <= SIBLING_TSF_TOL_S:
                    counts[a] += 1
                    counts[b] += 1
    return counts


def _wire_reading(s):
    return {
        "source": s.source,
        "run": s.run,
        "tsf_us": tsf_us_storable(s.tsf),
        "tsf_hex": tsf_hex(s.tsf),
        "t_utc": s.t_utc,
    }


def uptime_state(parsed, samples, siblings_agree):
    """THE per-AP uptime decision (D-143 amended): one definition, two callers.

    Plan 05's parse-time report counts and Plan 09's detail API both call this,
    so the figure a report prints and the state a row shows cannot drift apart.
    Precedence is ``not_parsed > no_beacon > implausible > disagree > estimate``.
    The "first cap sample" is the cap sample with the lowest ``t_utc``. It takes
    no IE argument (D-144: security facts do not enter the uptime verdict).

    Returns the wire dict ``{state, uptime_s, samples, verdict, siblings_agree,
    readings, bound_s}``. ``readings`` holds every distinct reading for
    ``implausible`` / ``disagree``, the netxml reading(s) for ``no_beacon``, and
    nothing otherwise. ``siblings_agree`` passes through on ``estimate`` only.
    """
    distinct = sorted(_distinct(samples), key=lambda s: (s.t_utc is None, s.t_utc or 0.0))
    out = {
        "state": "not_parsed",
        "uptime_s": None,
        "samples": 0,
        "verdict": None,
        "siblings_agree": 0,
        "readings": [],
        "bound_s": PLAUSIBLE_TSF_MAX_S,
    }
    if not parsed:
        return out
    out["samples"] = len(distinct)
    caps = [s for s in distinct if s.source == "cap"]
    if not caps:
        out["state"] = "no_beacon"
        out["readings"] = [_wire_reading(s) for s in distinct if s.source == "netxml"]
        return out
    first = caps[0]
    verdict = linearity_verdict(distinct)
    if first.plausibility != "plausible":
        out["state"] = "implausible"
        out["verdict"] = "consistent" if verdict == "consistent" else None
        out["readings"] = [_wire_reading(s) for s in distinct]
        return out
    if verdict == "disagree":
        out["state"] = "disagree"
        out["readings"] = [_wire_reading(s) for s in distinct]
        return out
    out["state"] = "estimate"
    out["uptime_s"] = first.tsf / 1e6
    out["verdict"] = "consistent" if verdict == "consistent" else "unverified"
    out["siblings_agree"] = siblings_agree
    return out


#: Cap statuses that never had a chance to hold an AP's beacon: a stub run or a
#: run-less cap is not part of the capture at all (D-131), so it neither proves nor
#: disproves a beacon's absence.
SKIPPED_CAP_STATUSES = ("skipped_stub", "skipped_no_run")


def beacon_absence_provable(heard, cap_reach, first_seen=None):
    """WR-03: may an AP that has NO cap beacon be reported ``no_beacon``?

    ``no_beacon`` is a claim a parse can make only about captures it actually read
    (D-143 amended). Deciding it per SESSION let one parsed cap anywhere make every
    AP eligible, so an AP heard only in a run whose cap was missing, corrupt,
    unsupported or unreadable read "no beacon captured" -- false. Decided per AP:

    * ``heard`` is ``{run_id: first sighting t_utc}`` for this AP (log.csv sightings).
      The absence is provable when ANY of those runs has a cap that was read through
      the AP's first sighting: status ``complete``, or ``truncated`` with the cap's
      read-through time at or after that sighting.
    * An AP with no sighting rows cannot be placed in a run, so the absence is
      provable only when EVERY catalogued cap of the session was read through the
      AP's ``first_seen`` (its ``ap_session.first_seen_utc``): whichever run it came
      from, that run's capture covered its first appearance.

    ``cap_reach`` is ``{run_id: (status, read_through_t_utc)}`` for every cap of the
    session except ``SKIPPED_CAP_STATUSES``. The read-through time is the LATEST cap
    beacon time seen in that run, a lower bound on how far the file was read (None
    when no beacon was read). One rule, two callers: the parse-time D-134 count and
    the detail API (``backend/queries.py``), so the two cannot disagree.
    """

    def read_through(run_id, first_t):
        status, reach = cap_reach.get(run_id, (None, None))
        if status == "complete":
            return True
        return (
            status == "truncated"
            and reach is not None
            and first_t is not None
            and first_t <= reach
        )

    if heard:
        return any(read_through(r, t) for r, t in heard.items())
    return bool(cap_reach) and all(read_through(r, first_seen) for r in cap_reach)


# --- storage: the side-schema (D-37; Claude's discretion: creation path) ----------

# D-24 style, as in cli.py: children first, so every FOREIGN KEY reference is gone
# before its parent row is. A module-level LITERAL tuple, which is the only reason a
# caller may interpolate these names into its SQL (T-07.1-08). These names must
# NEVER go into cli.DELETE_ORDER: that tuple is census-pinned to the ENGINE schema
# (Pitfall 3). beacon_file is last by convention; nothing references it.
DELETE_ORDER = ("tsf_sample", "beacon_ie", "handshake_count", "beacon_file")


def ensure_schema(con):
    """Create the beacon side-tables if absent and check their own version row.

    One literal ``CREATE ... IF NOT EXISTS`` per statement, so the literal-SQL census
    can read every statement. ``beacon_schema`` holds exactly one row: when it holds
    none and no side table holds a row, it is stamped with ``BEACON_SCHEMA_VERSION``;
    otherwise anything other than exactly one row equal to that constant raises
    ``BeaconSchemaError`` (the D-21 discipline, applied to tables the engine does not
    own). Every CREATE and the stamp commit or roll back as ONE unit (CR-01), so this
    function either leaves a complete, stamped side schema or changes nothing.

    It NEVER issues ``PRAGMA user_version`` (RESEARCH Pattern 2):
    ``cli.check_schema_version`` walks only the tables ``engine/schema.sql``
    creates, so these extra tables are invisible to it, and the engine re-stamps
    ``user_version = 1`` on every ingest, so a side-schema stamp there would be
    overwritten and would collide with the engine's own revision number. The side
    schema's revision lives in ``beacon_schema`` instead.

    No SQLAlchemy model is added for these tables:
    ``test_models_mirror_every_table_and_column`` asserts ``backend.models.Base``
    equals the engine's tables exactly, both ways.
    """
    # CR-01: SQLite DDL is transactional, but Python's legacy transaction control
    # opens no implicit transaction before a CREATE, so each CREATE used to commit
    # on its own while the version INSERT joined the caller's transaction. A rolled
    # back caller (or a crash between the CREATEs and the INSERT) then left the
    # tables behind with an EMPTY beacon_schema, which refused every later parse and
    # replace for good. The whole body now runs in ONE explicit unit: its own
    # BEGIN IMMEDIATE / COMMIT when the caller holds no transaction (the write lock
    # is taken up front, so two first-time writers serialise instead of both
    # stamping), or a SAVEPOINT nested in the caller's transaction otherwise.
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT ensure_beacon_schema")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        _create_side_schema(con)
    except BaseException:
        # SQLite may already have rolled the transaction back itself (SQLITE_FULL,
        # SQLITE_IOERR), in which case there is nothing left to undo.
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT ensure_beacon_schema")
                con.execute("RELEASE SAVEPOINT ensure_beacon_schema")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT ensure_beacon_schema")
    else:
        con.execute("COMMIT")


def _side_tables_hold_rows(con):
    """True when any beacon side-table carries a row (one literal query per table)."""
    return any(
        (
            con.execute("SELECT EXISTS (SELECT 1 FROM beacon_file)").fetchone()[0],
            con.execute("SELECT EXISTS (SELECT 1 FROM tsf_sample)").fetchone()[0],
            con.execute("SELECT EXISTS (SELECT 1 FROM beacon_ie)").fetchone()[0],
            con.execute("SELECT EXISTS (SELECT 1 FROM handshake_count)").fetchone()[0],
        )
    )


def _create_side_schema(con):
    """The DDL and version check ``ensure_schema`` runs inside its one transaction.

    The version row is decided AFTER every CREATE, inside the same unit, so there is
    no stale "did the table exist" read. An empty ``beacon_schema`` over empty side
    tables is a half-created schema (the state the pre-CR-01 autocommit left behind)
    and is stamped now; an empty ``beacon_schema`` over side ROWS is refused, because
    those rows' revision is unknown.
    """
    con.execute("CREATE TABLE IF NOT EXISTS beacon_schema (version INTEGER NOT NULL)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS beacon_file ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " source_file_id INTEGER REFERENCES source_file(id),"
        " run_id INTEGER,"
        " filename TEXT NOT NULL,"
        " kind TEXT NOT NULL,"
        " sha256 TEXT,"
        " bytes INTEGER,"
        " status TEXT NOT NULL,"
        " records_read INTEGER,"
        " bytes_read INTEGER,"
        " linktype INTEGER,"
        " UNIQUE (session_id, filename))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS tsf_sample ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " bssid TEXT NOT NULL,"
        " oui TEXT NOT NULL,"
        " nic24 INTEGER NOT NULL,"
        " source TEXT NOT NULL CHECK (source IN ('cap', 'netxml')),"
        " run_id INTEGER,"
        " run INTEGER,"
        " filename TEXT NOT NULL,"
        " record_index INTEGER,"
        " t_utc REAL NOT NULL,"
        " t_first_utc REAL,"
        " tsf_hex TEXT NOT NULL,"
        " tsf_us INTEGER,"
        " plausibility TEXT NOT NULL CHECK (plausibility IN ('plausible', 'implausible')),"
        " same_as_cap INTEGER NOT NULL DEFAULT 0)"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS tsf_sample_session_bssid ON tsf_sample(session_id, bssid)"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS tsf_sample_session_oui ON tsf_sample(session_id, oui)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS beacon_ie ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " bssid TEXT NOT NULL,"
        " ie_kind TEXT NOT NULL CHECK (ie_kind IN ('rsn', 'wpa1', 'both', 'none')),"
        " beacon_interval_tu INTEGER,"
        " capability INTEGER,"
        " rsn_version INTEGER,"
        " rsn_group TEXT,"
        " rsn_pairwise TEXT,"
        " rsn_akm TEXT,"
        " rsn_group_mgmt TEXT,"
        " rsn_caps INTEGER,"
        " rsn_mfpc INTEGER,"
        " rsn_mfpr INTEGER,"
        " rsn_pmkid_count INTEGER,"
        " rsn_raw_hex TEXT,"
        " wpa1_version INTEGER,"
        " wpa1_group TEXT,"
        " wpa1_pairwise TEXT,"
        " wpa1_akm TEXT,"
        " wpa1_raw_hex TEXT,"
        " PRIMARY KEY (session_id, bssid))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS handshake_count ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " bssid TEXT NOT NULL,"
        " eapol_key_frames INTEGER NOT NULL,"
        " eapol_other_frames INTEGER NOT NULL,"
        " sae_commit_frames INTEGER NOT NULL,"
        " sae_confirm_frames INTEGER NOT NULL,"
        " PRIMARY KEY (session_id, bssid))"
    )
    versions = [r[0] for r in con.execute("SELECT version FROM beacon_schema")]
    if not versions and not _side_tables_hold_rows(con):
        con.execute(
            "INSERT INTO beacon_schema(version) VALUES (?)", (BEACON_SCHEMA_VERSION,)
        )
        return
    if versions != [BEACON_SCHEMA_VERSION]:
        raise BeaconSchemaError(
            f"beacon_schema holds {versions or 'no version row'}; this code knows only"
            f" version {BEACON_SCHEMA_VERSION} -- re-ingest into a fresh DB"
        )


def manifest_name(filename):
    """The name a ``.sha256`` manifest lists for an on-disk ``filename``.

    Copied from ``engine/ingest.py:139`` (the ``mkey`` expression), because the
    engine is wrapped, never edited, and exposes no helper for it.
    ``tests/test_beacon_store.py`` pins this copy against the engine's source text,
    so an engine change reddens a test instead of drifting silently.
    """
    return filename.replace("_kismet.netxml", ".kismet.netxml").replace("_log.csv", ".log.csv")


# --- storage: parse_session_beacons (D-130..D-134) ---------------------------------

# D-132: per-file warnings, in data_quality_warnings' style -- the file name and the
# counts or offsets only. NEVER a BSSID, an ESSID or any capture text (T-07.1-07).
_CAP_WARNINGS = {
    "truncated": "{fn}: capture ends mid-record; {n} records read, parsing stopped at"
    " byte {b} -- beacons read before the break are kept",
    "corrupt": "{fn}: capture declares an impossible record length; {n} records read,"
    " parsing stopped at byte {b} -- beacons read before the break are kept",
    "unsupported_format": "{fn}: not a classic pcap with an 802.11 link type; no beacons read",
    "unreadable": "{fn}: could not be read; no beacons read from it",
}
_NETXML_WARNINGS = {
    "truncated": "{fn}: netxml ends early or is malformed; {n} networks read before the"
    " break are kept",
    "missing": "{fn}: catalogued for this session but not found in the folder; not parsed",
    "unreadable": "{fn}: could not be read; no netxml readings taken from it",
}


@dataclasses.dataclass
class _Input:
    """One catalogued input file and what became of it."""

    source_file_id: int
    run_id: int | None
    run: int | None
    filename: str
    kind: str
    status: str | None = None
    sha256: str | None = None
    bytes: int | None = None
    records_read: int | None = None
    bytes_read: int | None = None
    linktype: int | None = None
    scan: object = None


def _plain_name(filename):
    """T-07.1-06: a catalogued name must be a bare file name, never a path."""
    return os.path.basename(filename) == filename and filename not in ("", ".", "..")


@dataclasses.dataclass(frozen=True)
class _Catalogued:
    """One catalogued cap/netxml ``source_file`` row, as the engine recorded it."""

    source_file_id: int
    run_id: int | None
    filename: str
    kind: str
    run_key: str | None
    is_stub: int | None
    integrity: str | None
    bytes: int | None

    def skipped(self):
        """True for a stub run or a run-less cap: never read, never anchored."""
        return bool(self.is_stub) or (self.kind == "cap" and self.run_id is None)


def _catalogued_inputs(con, session_id):
    """THE selection of a session's beacon inputs (D-131).

    One query, shared by ``parse_session_beacons`` (via ``_catalogue``),
    ``resolve_backfill_anchors`` and the backfill CLI's pre-check, so the files a
    backfill anchors and the files a parse reads can never drift apart. It reads
    ONLY ``source_file`` rows: the cap and netxml kinds, plus the on-disk
    dot-variant ``.kismet.netxml`` the engine files as ``other``.
    """
    rows = con.execute(
        "SELECT sf.id, sf.run_id, sf.filename, sf.kind, r.run_key, r.is_stub,"
        " sf.integrity, sf.bytes"
        " FROM source_file sf LEFT JOIN run r ON r.id = sf.run_id"
        " WHERE sf.session_id = ? AND (sf.kind IN ('cap', 'netxml')"
        " OR (sf.kind = 'other' AND sf.filename LIKE '%.kismet.netxml'))"
        " ORDER BY sf.filename",
        (session_id,),
    ).fetchall()
    return [
        _Catalogued(
            source_file_id=sf_id,
            run_id=run_id,
            filename=filename,
            kind="cap" if kind == "cap" else "netxml",
            run_key=run_key,
            is_stub=is_stub,
            integrity=integrity,
            bytes=size,
        )
        for sf_id, run_id, filename, kind, run_key, is_stub, integrity, size in rows
    ]


def _catalogue(con, folder, session_id, warnings):
    """The session's catalogued cap/netxml rows, classified and hashed (D-131).

    Reads ONLY ``source_file`` rows; the folder is never listed. A refused, missing
    or unreadable file gets its status and a warning; a stub run or a run-less cap
    is skipped silently (the engine already reports stub runs; a run-less cap could
    attach to no ``ap_session`` row).
    """
    inputs = []
    for row in _catalogued_inputs(con, session_id):
        sf_id, run_id, filename, kind, run_key, is_stub = (
            row.source_file_id,
            row.run_id,
            row.filename,
            row.kind,
            row.run_key,
            row.is_stub,
        )
        item = _Input(
            source_file_id=sf_id,
            run_id=run_id,
            run=int(run_key[-2:]) if run_key and run_key[-2:].isdigit() else None,
            filename=filename,
            kind="cap" if kind == "cap" else "netxml",
        )
        inputs.append(item)
        if not _plain_name(filename):
            item.status = "refused_path"
            warnings.append(f"{escape_capture(filename)}: catalogued name is not a plain file name; refused")
            continue
        if item.kind == "cap" and run_id is None:
            item.status = "skipped_no_run"
            continue
        if is_stub:
            item.status = "skipped_stub"
            continue
        path = os.path.join(folder, filename)
        if not os.path.isfile(path):
            item.status = "missing"
            warnings.append(_NETXML_WARNINGS["missing"].format(fn=escape_capture(filename)))
            continue
        try:
            item.bytes = os.path.getsize(path)
            item.sha256 = sha256(path)
        except OSError:  # D-132: a file we cannot read is a status, not a failure
            item.status = "unreadable"
            warnings.append(_CAP_WARNINGS["unreadable"].format(fn=escape_capture(filename)))
    return inputs


def _check_anchor(inputs, expected_sha256):
    """D-133 (amended): every file about to be read must match its anchored hash.

    Keys may be the on-disk name or its manifest name. Raises BEFORE anything is
    parsed or written, so a refused backfill leaves the side rows as they were.
    """
    for item in inputs:
        if item.sha256 is None:
            continue
        want = expected_sha256.get(item.filename)
        if want is None:
            want = expected_sha256.get(manifest_name(item.filename))
        if want is None:
            raise BeaconAnchorError(
                f"{escape_capture(item.filename)} has no recorded hash to anchor it to this session",
                item.filename,
                "unanchored",
            )
        if want != item.sha256:
            raise BeaconAnchorError(
                f"{escape_capture(item.filename)} does not match the hash recorded for this session",
                item.filename,
                "mismatch",
            )


#: A prior ``beacon_file`` status whose rows a backfill must never discard: a cap that
#: yielded beacons, or a netxml that yielded readings (complete, or read up to a break).
_PARSED_FILE_STATUSES = ("complete", "truncated")


def _refuse_discard(con, session_id, inputs):
    """CR-03: a backfill must never downgrade a file a previous parse already read.

    ``_store`` replaces every side row for the session, so a file that is absent from
    the operator's folder this time (``missing`` / ``unreadable``) would lose its TSF
    samples, IE rows and handshake counts, and its stored sha256 -- the
    ``stored_sha256`` anchor -- would be overwritten with NULL. Without that anchor a
    later backfill falls to the manifest chain, which refuses any session whose
    ``integrity`` is not ``verified``, so the session could never be backfilled again.
    Raises ``BeaconAnchorError`` (reason ``"would_discard"``) before anything is parsed
    or written. A file that was never parsed has nothing to lose and is left alone.
    """
    prior = {
        filename: (status, digest)
        for filename, status, digest in con.execute(
            "SELECT filename, status, sha256 FROM beacon_file WHERE session_id = ?",
            (session_id,),
        )
    }
    for item in inputs:
        if item.status not in ("missing", "unreadable"):
            continue
        status, digest = prior.get(item.filename, (None, None))
        if status in _PARSED_FILE_STATUSES or digest is not None:
            raise BeaconAnchorError(
                f"{escape_capture(item.filename)} was parsed before but is not readable in this folder;"
                " a backfill would discard its stored rows and its stored sha256 --"
                " supply the complete session folder; nothing was written",
                item.filename,
                "would_discard",
            )


def _read_inputs(inputs, folder, tz_offset_min, warnings):
    """Parse every file still in play; record its status and how far it got."""
    for item in inputs:
        if item.status is not None:
            continue
        path = os.path.join(folder, item.filename)
        if item.kind == "cap":
            scan = scan_cap(path)
            item.status, item.scan = scan.status, scan
            item.records_read, item.bytes_read, item.linktype = (
                scan.records_read,
                scan.bytes_read,
                scan.linktype,
            )
            if scan.status in _CAP_WARNINGS:
                warnings.append(
                    _CAP_WARNINGS[scan.status].format(
                        fn=escape_capture(item.filename), n=scan.records_read, b=scan.bytes_read
                    )
                )
        elif tz_offset_min is None:
            item.status = "skipped_no_tz"
            warnings.append(
                f"{escape_capture(item.filename)}: the session has no timezone offset, so netxml local"
                " times cannot be converted; not read"
            )
        else:
            scan = read_netxml(path, tz_offset_min)
            item.status, item.scan = scan.status, scan
            item.records_read = scan.networks_read
            if scan.bssids_rejected:
                n = scan.bssids_rejected
                warnings.append(
                    f"{escape_capture(item.filename)}: {n} netxml network{'' if n == 1 else 's'} with a"
                    " malformed BSSID skipped"
                )
            if scan.status in _NETXML_WARNINGS:
                warnings.append(
                    _NETXML_WARNINGS[scan.status].format(fn=escape_capture(item.filename), n=scan.networks_read)
                )


def _sample_row(session_id, bssid, item, sample, record_index, t_first_utc):
    return (
        session_id,
        bssid,
        bssid[:8],
        _nic24(bssid),
        sample.source,
        item.run_id,
        sample.run,
        item.filename,
        record_index,
        sample.t_utc,
        t_first_utc,
        tsf_hex(sample.tsf),
        tsf_us_storable(sample.tsf),
        sample.plausibility,
        int(sample.same_as_cap),
    )


def _joined(selectors):
    return None if selectors is None else " ".join(selectors)


def _ie_row(session_id, r):
    rsn = r.rsn or _empty_suite()
    wpa1 = r.wpa1 or _empty_suite()

    def flag(v):
        return None if v is None else int(v)

    return (
        session_id,
        r.bssid,
        r.ie_kind,
        r.interval_tu,
        r.capability,
        rsn["version"],
        rsn["group"],
        _joined(rsn["pairwise"]),
        _joined(rsn["akm"]),
        rsn["group_mgmt"],
        rsn["caps"],
        flag(rsn["mfpc"]),
        flag(rsn["mfpr"]),
        rsn["pmkid_count"],
        r.rsn_raw_hex,
        wpa1["version"],
        wpa1["group"],
        _joined(wpa1["pairwise"]),
        _joined(wpa1["akm"]),
        r.wpa1_raw_hex,
    )


def _build_rows(session_id, inputs, warnings):
    """Turn the scans into samples and row tuples. Pure: touches no database."""
    samples, sample_rows = {}, []
    first_beacon, handshakes = {}, {}
    cap_tsf = {}  # (run, bssid) -> the run's cap TSF, for same_as_cap
    for item in (i for i in inputs if i.kind == "cap" and i.scan is not None):
        for bssid, r in item.scan.beacons.items():
            s = Sample("cap", item.run, r.t_utc, r.tsf, plausibility(r.tsf), False)
            samples.setdefault(bssid, []).append(s)
            sample_rows.append(_sample_row(session_id, bssid, item, s, r.record_index, None))
            cap_tsf[(item.run, bssid)] = r.tsf
            if bssid not in first_beacon or r.t_utc < first_beacon[bssid].t_utc:
                first_beacon[bssid] = r
        for bssid, c in item.scan.handshakes.items():
            total = handshakes.setdefault(bssid, HandshakeCounts())
            total.eapol_key += c.eapol_key
            total.eapol_other += c.eapol_other
            total.sae_commit += c.sae_commit
            total.sae_confirm += c.sae_confirm
    untimed = 0
    for item in (i for i in inputs if i.kind == "netxml" and i.scan is not None):
        for bssid, n in item.scan.samples.items():
            if n.last_utc is None:
                untimed += 1
                continue
            same = item.run is not None and cap_tsf.get((item.run, bssid)) == n.tsf
            s = Sample("netxml", item.run, n.last_utc, n.tsf, plausibility(n.tsf), same)
            samples.setdefault(bssid, []).append(s)
            sample_rows.append(_sample_row(session_id, bssid, item, s, None, n.first_utc))
    if untimed:
        warnings.append(
            f"{untimed} netxml readings had no readable last-time and were not stored"
        )
    ie_rows = [_ie_row(session_id, r) for r in first_beacon.values()]
    hs_rows = [
        (session_id, b, c.eapol_key, c.eapol_other, c.sae_commit, c.sae_confirm)
        for b, c in handshakes.items()
        if c.eapol_key or c.eapol_other or c.sae_commit or c.sae_confirm
    ]
    return samples, sample_rows, ie_rows, hs_rows


def _report_counts(con, session_id, inputs, samples):
    """D-134, through the same pure functions the detail API will call.

    AMENDED BY PHASE 13 (D-350): the placeholder BSSIDs (D-337/D-338) are excluded from the AP set, so the `no beacon` figure counts none.
    """
    if not any(i.kind == "cap" and i.status in PARSED_CAP_STATUSES for i in inputs):
        return None
    parsed = {b for b, ss in samples.items() if any(s.source == "cap" for s in ss)}
    implausible = sum(
        1 for b in parsed if uptime_state(True, samples[b], 0)["state"] == "implausible"
    )
    first_seen = dict(
        con.execute(
            "SELECT a.bssid, a.first_seen_utc FROM ap_session a WHERE a.session_id = ?"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchall()
    )
    aps = set(first_seen)
    heard = {}
    for bssid, run_id, first_t in con.execute(
        "SELECT mac, run_id, min(t_utc) FROM sighting"
        " WHERE session_id = ? AND kind = 'ap' GROUP BY mac, run_id",
        (session_id,),
    ):
        heard.setdefault(bssid, {})[run_id] = first_t
    cap_reach = {
        i.run_id: (
            i.status,
            max((r.t_utc for r in i.scan.beacons.values()), default=None)
            if i.scan is not None
            else None,
        )
        for i in inputs
        if i.kind == "cap" and i.run_id is not None and i.status not in SKIPPED_CAP_STATUSES
    }
    return {
        "parsed": len(parsed),
        "plausible": len(parsed) - implausible,
        "implausible": implausible,
        # WR-03: only APs whose absence a read capture can prove; the rest are not
        # parsed, and counting them here would repeat the false claim.
        "no_beacon": sum(
            1
            for b in aps - parsed
            if beacon_absence_provable(heard.get(b, {}), cap_reach, first_seen[b])
        ),
        "multi_sample": sum(1 for ss in samples.values() if linearity_verdict(ss) is not None),
    }


def _store(con, session_id, inputs, sample_rows, ie_rows, hs_rows):
    """Replace this session's side rows in ONE transaction (D-130, D-133 idempotence).

    The connection is in autocommit mode (``isolation_level=None``), so the explicit
    ``BEGIN`` makes the DELETE and every INSERT one unit: ``with con:`` rolls back
    all of it, the DELETE included, when any statement fails.
    """
    file_rows = [
        (
            session_id,
            i.source_file_id,
            i.run_id,
            i.filename,
            i.kind,
            i.sha256,
            i.bytes,
            i.status,
            i.records_read,
            i.bytes_read,
            i.linktype,
        )
        for i in inputs
    ]
    with con:
        con.execute("BEGIN")
        for table in DELETE_ORDER:  # literal module tuple: the one interpolated site
            con.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
        con.executemany(
            "INSERT INTO beacon_file(session_id, source_file_id, run_id, filename, kind,"
            " sha256, bytes, status, records_read, bytes_read, linktype)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            file_rows,
        )
        con.executemany(
            "INSERT INTO tsf_sample(session_id, bssid, oui, nic24, source, run_id, run,"
            " filename, record_index, t_utc, t_first_utc, tsf_hex, tsf_us, plausibility,"
            " same_as_cap) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            sample_rows,
        )
        con.executemany(
            "INSERT INTO beacon_ie(session_id, bssid, ie_kind, beacon_interval_tu,"
            " capability, rsn_version, rsn_group, rsn_pairwise, rsn_akm, rsn_group_mgmt,"
            " rsn_caps, rsn_mfpc, rsn_mfpr, rsn_pmkid_count, rsn_raw_hex, wpa1_version,"
            " wpa1_group, wpa1_pairwise, wpa1_akm, wpa1_raw_hex)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ie_rows,
        )
        con.executemany(
            "INSERT INTO handshake_count(session_id, bssid, eapol_key_frames,"
            " eapol_other_frames, sae_commit_frames, sae_confirm_frames)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            hs_rows,
        )


def parse_session_beacons(db, folder, session_id, *, expected_sha256=None):
    """Parse one ingested session's capture files into the beacon side-tables.

    THE single function the CLI ingest hook, the API ingest hook and backfill call.

    D-130: it opens its OWN connection and writes in its OWN transaction, after the
    engine has committed. A failure here rolls back only the side-table transaction;
    engine rows are never rolled back, and the narrow handler below turns the
    failure into a warning rather than an exception.

    D-131: it reads ONLY the session's catalogued ``source_file`` rows (cap, netxml
    and the on-disk dot-variant ``.kismet.netxml`` the engine files as ``other``).
    It never globs or lists the folder, and it refuses any catalogued name that is
    not a plain file name before joining it to ``folder``. Stubs and run-less caps
    are skipped silently. Each file's sha256 is recorded at parse time (D-133
    amended, part a); with ``expected_sha256`` given (backfill), every file about to
    be read must match it, and no file a previous parse read may be absent from the
    folder (CR-03), or ``BeaconAnchorError`` is raised before anything is written. A
    backfill that parses no cap writes nothing.

    D-132: a missing, truncated or corrupt file never raises; whatever was parsed
    before the break is kept, and a warning names the file and how far parsing got.

    Returns ``{"counts", "warnings", "files"}``; ``counts`` is the D-134 dict, or
    None when no cap reached a ``PARSED_CAP_STATUSES`` status or the write failed.
    """
    warnings, files = [], []
    con = None
    try:
        con = sqlite3.connect(db, isolation_level=None)
        con.execute("PRAGMA foreign_keys = ON")  # per-connection; before any transaction
        ensure_schema(con)
        row = con.execute(
            "SELECT tz_offset_min FROM session WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise ValueError("session id not found")
        inputs = _catalogue(con, folder, session_id, warnings)
        if expected_sha256 is not None:
            _refuse_discard(con, session_id, inputs)
            _check_anchor(inputs, expected_sha256)
        _read_inputs(inputs, folder, row[0], warnings)
        files.extend(
            {"filename": i.filename, "kind": i.kind, "status": i.status, "sha256": i.sha256}
            for i in inputs
        )
        samples, sample_rows, ie_rows, hs_rows = _build_rows(session_id, inputs, warnings)
        counts = _report_counts(con, session_id, inputs, samples)
        if expected_sha256 is not None and counts is None:
            # CR-03: a backfill that parsed no cap has produced nothing worth keeping,
            # and its caller reports it as a failure, so it must not have replaced
            # the stored rows either.
            warnings.append(
                "no catalogued .cap could be parsed, so this session's stored beacon"
                " rows were left as they were"
            )
            return {"counts": None, "warnings": warnings, "files": files}
        _store(con, session_id, inputs, sample_rows, ie_rows, hs_rows)
        return {"counts": counts, "warnings": warnings, "files": files}
    except (
        OSError,  # the database file itself cannot be opened or written
        ValueError,  # a malformed session row, or a session id that does not exist
        struct.error,  # a header field the parser's length checks did not anticipate
        ET.ParseError,  # defensive: read_netxml already maps this to a status
        sqlite3.Error,  # the side-table write failed; its transaction is rolled back
        BeaconSchemaError,  # beacon_schema carries a version this code does not know
    ) as e:  # BeaconAnchorError is deliberately NOT caught: the backfill caller maps it
        warnings.append(
            f"beacon parse did not complete ({type(e).__name__}); engine rows are"
            " unaffected -- run prowl backfill-beacons to retry"
        )
        return {"counts": None, "warnings": warnings, "files": files}
    finally:
        if con is not None:
            con.close()


# --- backfill anchors (D-133 as amended) -------------------------------------------

_ANCHOR_REFUSALS = {
    "mismatch_stored": "does not match the sha256 stored for this session at an earlier"
    " parse",
    "integrity": "was not verified against the folder's manifest when the session was"
    " ingested (integrity '{integrity}')",
    "bytes": "is {got} bytes on disk but the session recorded {want} bytes",
    "no_manifest": "has no stored hash and the session's .sha256 manifest {why}",
    "not_listed": "has no stored hash and the session's .sha256 manifest does not list it",
    "mismatch": "does not match its entry in the session's .sha256 manifest",
    "refused_path": "is not a plain file name",
}


def _refuse(filename, reason, **fmt):
    key = "mismatch_stored" if reason == "mismatch" and fmt.pop("stored", False) else reason
    # D-372: every str value is escaped before it reaches the template; only the message
    # is escaped, `.filename` keeps the original for callers and --json payloads.
    fmt = {k: escape_capture(v) if isinstance(v, str) else v for k, v in fmt.items()}
    raise BeaconAnchorError(
        f"{escape_capture(filename)}: {_ANCHOR_REFUSALS[key].format(**fmt)}; nothing was written",
        filename,
        reason,
    )


def _read_manifest(path):
    """A ``.sha256`` manifest as ``{listed name: hash}``.

    The engine's own rule, copied from ``engine/ingest.py:115-118`` because the engine
    is wrapped and exposes no helper: ``h, n = line.split(None, 1)`` with the name
    stripped. A blank line is skipped rather than raising, which is the one place this
    copy is more forgiving than the engine (the engine would have failed the ingest).
    The file is decoded as strict UTF-8. ``OSError`` and ``ValueError`` (a one-token
    line, undecodable bytes) propagate; ``_session_manifest`` maps them to the
    ``no_manifest`` refusal (WR-02).
    """
    manifest = {}
    with open(path, encoding="utf-8", errors="strict") as f:
        for line in f:
            if not line.strip():
                continue
            h, n = line.split(None, 1)
            manifest[n.strip()] = h
    return manifest


def _stored_hashes(con, session_id):
    """``beacon_file.sha256`` by filename, or ``{}`` before the side tables exist.

    The table's presence is a structural ``sqlite_master`` check, never a caught
    "no such table" error, which would also hide a genuinely broken database.
    """
    present = con.execute(
        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'beacon_file'"
    ).fetchone()[0]
    if not present:
        return {}
    return dict(
        con.execute(
            "SELECT filename, sha256 FROM beacon_file"
            " WHERE session_id = ? AND sha256 IS NOT NULL",
            (session_id,),
        ).fetchall()
    )


def _session_manifest(con, folder, session_id):
    """The session's catalogued manifest, parsed; ``(None, why)`` when unusable.

    Located through the session's ``kind='sha256'`` ``source_file`` row, never a glob,
    and the stored name is basename-checked before it is joined to ``folder``.
    """
    names = [
        r[0]
        for r in con.execute(
            "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'sha256'"
            " ORDER BY filename",
            (session_id,),
        )
    ]
    if not names:
        return None, "was not catalogued when the session was ingested"
    if len(names) > 1:
        # The engine read glob(...)[0], in directory order; which one it used cannot
        # be recovered, so neither is trusted.
        return None, f"is ambiguous ({len(names)} manifests were catalogued)"
    name = names[0]
    if not _plain_name(name):
        _refuse(name, "refused_path")
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        return None, f"({name}) is not in the folder"
    try:
        return _read_manifest(path), None
    except (OSError, ValueError):
        # WR-02: an unreadable file, non-UTF-8 bytes (UnicodeDecodeError is a
        # ValueError) or a line without a name. The manifest on disk now need not be
        # the one the engine accepted at ingest, so this is a refusal, never a
        # traceback (which would exit 1, colliding with EXIT_DATA_QUALITY).
        return None, f"({name}) could not be read"


def resolve_backfill_anchors(db, folder, session_id):
    """Decide, per file, what anchors a backfill's input to this session (D-133).

    D-133 as amended (2026-09-30). The original rule, "the file's hash matches
    ``source_file.sha256``", cannot be implemented: the engine never stores a hash
    (``source_file.sha256`` is NULL in every row). So each file present in ``folder``
    that a parse would read is anchored by ONE of:

    * ``"stored_sha256"``: the hash ``beacon_file`` recorded at an earlier parse.
      When it exists it is the only anchor considered, so a forged manifest cannot
      override it. The file's sha256 must equal it, else ``"mismatch"``.
    * ``"manifest"``: the manifest chain, checked IN ORDER. The ``source_file`` row's
      integrity is ``'verified'`` (else ``"integrity"``); the on-disk size equals
      ``source_file.bytes`` (else ``"bytes"``); the session's catalogued ``.sha256``
      manifest is present (else ``"no_manifest"``) and lists ``manifest_name(file)``
      (else ``"not_listed"``); and the file's sha256 equals that entry (else
      ``"mismatch"``).

    Any failure raises ``BeaconAnchorError`` naming the file and the reason, so the
    caller writes nothing. Files absent from the folder, stub runs and run-less caps
    are left out of ``expected`` (the parse records them itself); a catalogued name
    that is not a plain file name is left out too, because the parse refuses to read
    it. The session identity this runs against (``session_id``) is the caller's
    responsibility: the CLI derives it through ``reconcile_session_identity`` and
    ``find_session_id``.

    Residual, accepted (T-07.1-13r): the manifest chain trusts that the folder's
    ``.meta`` and ``.sha256`` are the operator's own. A folder whose ``.meta``,
    manifest and files were all forged consistently, at the recorded sizes, against
    a session whose rows say ``verified``, would pass. This is a single-user local
    tool and the operator supplies the folder.

    Reads only; opens the database read-only and never lists the folder. Returns
    ``{"expected": {filename: sha256}, "anchors": {filename: "stored_sha256" |
    "manifest"}}``, where ``expected`` is what ``parse_session_beacons`` takes as
    ``expected_sha256``.
    """
    con = sqlite3.connect(pathlib.Path(db).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        stored = _stored_hashes(con, session_id)
        expected, anchors = {}, {}
        manifest = why = None
        manifest_loaded = False
        for row in _catalogued_inputs(con, session_id):
            if not _plain_name(row.filename) or row.skipped():
                continue
            path = os.path.join(folder, row.filename)
            if not os.path.isfile(path):
                continue
            try:
                digest = sha256(path)
            except OSError:  # D-132: the parse records it 'unreadable'; nothing to anchor
                continue
            want = stored.get(row.filename)
            if want is not None:
                if digest != want:
                    _refuse(row.filename, "mismatch", stored=True)
                expected[row.filename], anchors[row.filename] = want, "stored_sha256"
                continue
            if row.integrity != "verified":
                _refuse(row.filename, "integrity", integrity=row.integrity)
            try:
                size = os.path.getsize(path)
            except OSError:  # WR-02: as sha256 above; the parse records it 'unreadable'
                continue
            if size != row.bytes:
                _refuse(row.filename, "bytes", got=size, want=row.bytes)
            if not manifest_loaded:
                manifest, why = _session_manifest(con, folder, session_id)
                manifest_loaded = True
            if manifest is None:
                _refuse(row.filename, "no_manifest", why=why)
            entry = manifest.get(manifest_name(row.filename))
            if entry is None:
                _refuse(row.filename, "not_listed")
            if digest != entry:
                _refuse(row.filename, "mismatch")
            expected[row.filename], anchors[row.filename] = entry, "manifest"
        return {"expected": expected, "anchors": anchors}
    finally:
        con.close()
