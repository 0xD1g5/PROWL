"""PROWL post-quantum rule: one pure classifier over CSV security fields and a beacon IE.

This module holds THE post-quantum classification (PQC-01, D-149): the declared
selector and token tables and one function, ``classify``. Every surface that shows a
PQC bucket calls it: ``backend/queries.py``'s row and detail reads in Phase 07.2 (and
the per-request SQL functions that filter and sort on it), then 07.4's posture view and
10.2's reports. Because the rule is stated once, a figure a report prints and a chip a
row shows cannot disagree.

Decisions implemented: D-145 (the arm order, first match wins; ``pqc_safe`` only through
an allowlist that ships empty), D-146 (SAE + PSK transition is vulnerable), D-147 (TKIP
beside CCMP is weakened, the TKIP offer named), D-148 (open beside secured follows the
secured path, the open path named), D-150 (the raw fields and the IE's selectors and hex
travel beside the verdict; the engine's own security class is never relabelled:
PQC is a second, independent classification), D-151 /
D-152 (this session's beacon IE decides where it exists; a CSV verdict that differs is
reported, not hidden), D-154..D-157 (bits are the Grover-halved strength of the WEAKEST
non-broken pairwise cipher, exact from a beacon, approximate from the CSV; NIST L1 / L5,
never level 0), and the operator confirmation of 2026-10-01 (privacy ``WPA`` with empty
cipher and auth is ``broken_today`` behind ONE named constant).

Sources each table was verified against (07.2-RESEARCH, Selector Tables): hostap
``src/common/wpa_common.h`` and Wireshark ``epan/dissectors/packet-ieee80211.c`` for the
AKM and cipher suite selectors (they agree on every entry), and aircrack-ng
``src/airodump-ng/airodump-ng.c`` / ``dump_write.c`` for the CSV tokens airodump writes.

It imports nothing from ``engine/`` (D-37) and stores nothing (D-149): a verdict is a
function of the stored raw fields and the stored ``beacon_ie`` row, so a rule change
needs no re-ingest and a pre-7.1 session classifies from its CSV alone.
"""

# D-145: the five buckets, in weakest-first display order.
PQC_BUCKETS = ("broken_today", "quantum_vulnerable", "quantum_weakened", "pqc_safe", "unknown")

# D-152: where the deciding evidence came from.
PQC_SOURCES = ("beacon_ie", "csv", "kismet")

# D-145 / D-154 / UI-SPEC section 5: the machine token for the bucket's reason.
PQC_CAUSES = (
    "open",
    "wep",
    "tkip_only",
    "wpa_no_cipher",
    "shor",
    "grover",
    "allowlisted",
    "no_evidence",
    "akm_not_captured",
    "akm_unrecognised",
    "cmac_ambiguous",
    "wpa_no_cipher_unknown",
    "csv_unclassified",
    "cipher_unrecognised",
    "kismet_unclassified",
)

# D-145 arms 3-5: how an advertised AKM establishes its key.
AKM_KINDS = ("psk", "public_key", "ambiguous", "unrecognised")

# D-145 arm 2 / UI-SPEC N5: the paths broken without a quantum computer, in cause order.
BROKEN_PATHS = ("open", "wep", "tkip")

# D-145 arm 6: the ONLY route to pqc_safe, and it ships EMPTY. The IEEE P802.11bt draft
# PQC AKMs (suite types 31 and 32, hostap CONFIG_PQC, "do not enable for production")
# are deliberately NOT allowlisted; they classify as unrecognised (RESEARCH Pitfall 3).
PQC_SAFE_AKMS = frozenset()

# D-146 / 07.4 D-187.2: the public-key key-establishment families, in precedence order.
# A quantum_vulnerable AP falls in exactly one (``akm_family``), so SAE + PSK is counted
# once, as transition, never also as SAE-only.
AKM_FAMILIES = ("sae_transition", "sae_only", "ieee8021x", "owe", "other_public_key")

# Operator confirmation 2026-10-01 (D-145 arm 2): privacy WPA with empty cipher and auth
# (126 ref-drive rows; airodump writes it from encrypted data frames when no beacon was heard)
# is kept broken_today as the conservative reading for a risk report, cause wpa_no_cipher,
# never a TKIP claim. Flip to False and the same rows give unknown / wpa_no_cipher_unknown
# (ref-drive pins 284 / 834 / 2,313 / 272 / 0). Read at call time, so the flip needs no edit
# to the classifier.
WPA_WITHOUT_CIPHER_IS_BROKEN = True

# D-145 arms 4/5: AKM suite selector -> (kind, display name). Selectors absent here
# (TDLS 7, APPeerKey 10, the P802.11bt drafts 31 / 32, any vendor suite) are
# unrecognised. [ASSUMED] classifications (RESEARCH A1-A3): FILS 14-17, PASN 21,
# EPPKE 29, CCKM and OSEN are public_key.
AKM_SUITES = {
    "00-0F-AC:1": ("public_key", "802.1X/EAP"),
    "00-0F-AC:2": ("psk", "PSK"),
    "00-0F-AC:3": ("public_key", "FT-802.1X"),
    "00-0F-AC:4": ("psk", "FT-PSK"),
    "00-0F-AC:5": ("public_key", "802.1X-SHA256"),
    "00-0F-AC:6": ("psk", "PSK-SHA256"),
    "00-0F-AC:8": ("public_key", "SAE"),
    "00-0F-AC:9": ("public_key", "FT-SAE"),
    "00-0F-AC:11": ("public_key", "802.1X Suite B"),
    "00-0F-AC:12": ("public_key", "802.1X Suite B 192"),
    "00-0F-AC:13": ("public_key", "FT-802.1X Suite B 192"),
    "00-0F-AC:14": ("public_key", "FILS-SHA256"),  # [ASSUMED] A1
    "00-0F-AC:15": ("public_key", "FILS-SHA384"),  # [ASSUMED] A1
    "00-0F-AC:16": ("public_key", "FT-FILS-SHA256"),  # [ASSUMED] A1
    "00-0F-AC:17": ("public_key", "FT-FILS-SHA384"),  # [ASSUMED] A1
    "00-0F-AC:18": ("public_key", "OWE"),
    "00-0F-AC:19": ("psk", "FT-PSK-SHA384"),
    "00-0F-AC:20": ("psk", "PSK-SHA384"),
    "00-0F-AC:21": ("public_key", "PASN"),  # [ASSUMED] A2
    "00-0F-AC:22": ("public_key", "FT-802.1X-SHA384"),
    "00-0F-AC:23": ("public_key", "802.1X-SHA384"),
    "00-0F-AC:24": ("public_key", "SAE-EXT-KEY"),
    "00-0F-AC:25": ("public_key", "FT-SAE-EXT-KEY"),
    "00-0F-AC:29": ("public_key", "EPPKE"),  # [ASSUMED] A2
    "00-50-F2:1": ("public_key", "802.1X/EAP (WPA1)"),
    "00-50-F2:2": ("psk", "PSK (WPA1)"),
    "00-40-96:0": ("public_key", "CCKM"),  # [ASSUMED] A3
    "50-6F-9A:1": ("public_key", "OSEN"),  # [ASSUMED] A3
    "50-6F-9A:2": ("public_key", "DPP"),
}

# D-145 arm 2 / D-154: pairwise cipher selector -> (display name, broken today,
# Grover-halved bits). Broken ciphers carry no figure. [ASSUMED] A4: WRAP (AES-OCB)
# is not broken, 64 bits.
CIPHER_SUITES = {
    "00-0F-AC:1": ("WEP-40", True, None),
    "00-0F-AC:2": ("TKIP", True, None),
    "00-0F-AC:3": ("WRAP", False, 64),  # [ASSUMED] A4
    "00-0F-AC:4": ("CCMP-128", False, 64),
    "00-0F-AC:5": ("WEP-104", True, None),
    "00-0F-AC:8": ("GCMP-128", False, 64),
    "00-0F-AC:9": ("GCMP-256", False, 128),
    "00-0F-AC:10": ("CCMP-256", False, 128),
    "00-50-F2:1": ("WEP-40", True, None),
    "00-50-F2:2": ("TKIP", True, None),
    "00-50-F2:4": ("CCMP-128", False, 64),
    "00-50-F2:5": ("WEP-104", True, None),
}

# RESEARCH cipher table: BIP group-management suites. Not pairwise ciphers; ignored if
# one appears in a pairwise list.
GROUP_MGMT_SUITES = frozenset({"00-0F-AC:6", "00-0F-AC:11", "00-0F-AC:12", "00-0F-AC:13"})

# RESEARCH cipher table: "use group cipher" in a pairwise list resolves to the element's
# own group cipher before it is classified (RSN to rsn_group, WPA1 to wpa1_group).
USE_GROUP_CIPHER = frozenset({"00-0F-AC:0", "00-50-F2:0"})

# CSV fallback (D-151): airodump auth token -> (kind, display name). CMAC is AKM 6 OR
# 13, so it is ambiguous (RESEARCH A5, adopted at Claude's discretion: a guess is
# forbidden by D-145 arm 3). SKA and OPN are WEP authentication, not AKMs: their kind
# is the broken path "wep".
AIRODUMP_AUTH_TOKENS = {
    "PSK": ("psk", "PSK"),
    "MGT": ("public_key", "802.1X/EAP"),
    "SAE": ("public_key", "SAE"),
    "OWE": ("public_key", "OWE"),
    "CMAC": ("ambiguous", "CMAC (AKM 6 or 13)"),
    "SKA": ("wep", "WEP shared key"),
    "OPN": ("wep", "WEP open system"),
}

# 07.4 D-187.2 / D-187.3: the SAE-family display names, DERIVED from the two tables above
# (never retyped), so a selector-table change cannot silently desync the family split.
SAE_FAMILY_NAMES = frozenset(
    {name for (_, name) in AKM_SUITES.values() if "SAE" in name}
    | {AIRODUMP_AUTH_TOKENS["SAE"][1]}
)

# CSV fallback (D-151 / D-155): airodump cipher token -> (display name, broken today,
# assumed Grover bits). CCMP and GCMP do not say 128 or 256, so 128 is assumed (64
# bits) and the figure is approximate. GMAC is malformed and stays unrecognised.
AIRODUMP_CIPHER_TOKENS = {
    "CCMP": ("CCMP", False, 64),
    "GCMP": ("GCMP", False, 64),
    "WRAP": ("WRAP", False, 64),
    "TKIP": ("TKIP", True, None),
    "WEP": ("WEP", True, None),
    "WEP40": ("WEP-40", True, None),
    "WEP104": ("WEP-104", True, None),
}

# D-157: the NIST equivalence of a Grover-halved figure. There is no level 0.
NIST_FOR_BITS = {64: "L1", 128: "L5"}

# D-150 / RESEARCH Pattern 3: the row surface (the table) carries the verdict, the raw
# CSV fields verbatim, and this session's IE selectors and hex.
ROW_KEYS = (
    "bucket",
    "bits",
    "bits_exact",
    "nist",
    "source",
    "cause",
    "privacy_raw",
    "cipher_raw",
    "auth_raw",
    "ie_kind",
    "akm_selectors",
    "pairwise_selectors",
    "rsn_raw_hex",
    "wpa1_raw_hex",
)

# D-150 / UI-SPEC sections 6-8: the detail surface (the expanded row's "why").
DETAIL_KEYS = (
    "bucket",
    "bits",
    "bits_exact",
    "nist",
    "source",
    "cause",
    "privacy_raw",
    "cipher_raw",
    "auth_raw",
    "akms",
    "pairwise",
    "ie_kind",
    "akm_selectors",
    "pairwise_selectors",
    "rsn_raw_hex",
    "wpa1_raw_hex",
    "legacy_ciphers",
    "open_path",
    "broken_paths",
    "disagreement",
)

# 802.11 capability information: the Privacy bit. With no RSN or WPA1 element
# (ie_kind none), it decides WEP (set) against open (clear) (D-151 / D-152).
CAPABILITY_PRIVACY = 0x0010

# D-145 arm 2: the cause a broken path gives when it is the first one found.
_CAUSE_FOR_PATH = {"open": "open", "wep": "wep", "tkip": "tkip_only"}

# D-580: the Kismet crypt bitfield decode. Bit positions are the 64-bit dot11_crypt_* set
# declared in kismetwireless/kismet packet_ieee80211.h at tag kismet-2025-09-R1, which is
# what kismet_device.crypt_bitfield stores. The legacy 32-bit crypt_* enum in the same
# header is never read. A bit absent from these tables (group cipher bits 7-18, BIP bits
# 27 and 31-33, general wpa/wpa1/wpa2/wpa3 bits 1-4, WPS bit 57) is ignored by the verdict, as
# GROUP_MGMT_SUITES is for the beacon arm. Cross-checked against engine.kismet in tests;
# never imported here (D-37).
KISMET_GENERAL_WEP_BIT = 0
# The general WPA2 and WPA3 bits mean the SSID record carries an RSN element (RESEARCH A1,
# fixture-consistent: no non-RSN AP sets an MFP flag). Used only for PMF presence, never
# for the PQC verdict.
KISMET_RSN_BITS = (3, 4)
KISMET_PAIRWISE_BITS = {
    23: ("WEP-40", True, None),
    24: ("WEP-104", True, None),
    25: ("TKIP", True, None),
    26: ("CCMP-128", False, 64),
    28: ("GCMP-128", False, 64),
    29: ("GCMP-256", False, 128),
    30: ("CCMP-256", False, 128),
    34: ("WRAP", False, 64),
}
KISMET_AKM_BITS = {
    37: ("public_key", "802.1X/EAP"),
    38: ("psk", "PSK"),
    39: ("public_key", "FT-802.1X"),
    40: ("psk", "FT-PSK"),
    41: ("public_key", "802.1X-SHA256"),
    42: ("psk", "PSK-SHA256"),
    43: ("unrecognised", None),
    44: ("public_key", "SAE"),
    45: ("public_key", "FT-SAE"),
    46: ("unrecognised", None),
    47: ("public_key", "802.1X Suite B"),
    48: ("public_key", "802.1X Suite B 192"),
    49: ("public_key", "FT-802.1X-SHA384"),
    50: ("public_key", "FILS-SHA256"),
    51: ("public_key", "FILS-SHA384"),
    52: ("public_key", "FT-FILS-SHA256"),
    53: ("public_key", "FT-FILS-SHA384"),
    54: ("public_key", "OWE"),
    55: ("psk", "FT-PSK-SHA384"),
    56: ("psk", "PSK-SHA384"),
}
KISMET_EAP_METHOD_BITS = range(58, 63)

# Sentinel: classify() was not given a Kismet bitfield (None is a real value: no SSID record).
_ABSENT = object()


def _tokens(field):
    """Whitespace-separated tokens of a CSV field, de-duplicated in order; None and "" give none."""
    return list(dict.fromkeys(field.split())) if field else []


def _split(column):
    """A beacon_ie multi-valued column (selectors joined by one space) as a list."""
    return column.split(" ") if column else []


def _col(ie, key):
    """``ie[key]``, or None when the mapping lacks the key (dicts and sqlite3.Row alike)."""
    try:
        return ie[key]
    except (KeyError, IndexError):
        return None


def _cipher_path(name):
    """The broken path a broken cipher opens: WEP-family -> wep, otherwise TKIP."""
    return "wep" if name.startswith("WEP") else "tkip"


def _evidence():
    return {
        "akms": [],
        "pairwise": [],
        "bits": [],
        "paths": set(),
        "wpa_no_cipher": False,
        "any": False,
    }


def _add_cipher(ev, selector, token, entry):
    """Record one pairwise cipher. ``entry`` is a table value or None (unrecognised)."""
    if entry is None:
        ev["pairwise"].append({"selector": selector, "token": token, "name": None, "broken": None})
        return
    name, broken, bits = entry
    ev["pairwise"].append({"selector": selector, "token": token, "name": name, "broken": broken})
    if broken:
        ev["paths"].add(_cipher_path(name))
    else:
        ev["bits"].append(bits)


def _csv_evidence(privacy_raw, cipher_raw, auth_raw):
    """Normalise airodump's three CSV fields through the declared token tables (D-151 fallback)."""
    ev = _evidence()
    privacy, ciphers, auths = _tokens(privacy_raw), _tokens(cipher_raw), _tokens(auth_raw)
    ev["any"] = bool(privacy or ciphers or auths)
    if "OPN" in privacy:
        ev["paths"].add("open")
    if "WEP" in privacy:
        ev["paths"].add("wep")
    for token in auths:
        entry = AIRODUMP_AUTH_TOKENS.get(token)
        if entry is None:
            ev["akms"].append(
                {"selector": None, "token": token, "name": None, "kind": "unrecognised"}
            )
            continue
        kind, name = entry
        if kind in BROKEN_PATHS:
            ev["paths"].add(kind)
        else:
            ev["akms"].append({"selector": None, "token": token, "name": name, "kind": kind})
    for token in ciphers:
        _add_cipher(ev, None, token, AIRODUMP_CIPHER_TOKENS.get(token))
    # Operator confirmation 2026-10-01: privacy WPA (no WPA2 / WPA3 claim) with no
    # cipher and no auth is the data-frames-only shape; the constant decides it.
    ev["wpa_no_cipher"] = (
        "WPA" in privacy
        and "WPA2" not in privacy
        and "WPA3" not in privacy
        and not ciphers
        and not auths
    )
    return ev


def _ie_decoded(ie):
    """Whether this beacon_ie row carries ANY security evidence the rule can read (WR-01).

    ``prowl_beacons._decode_suites`` stores NULL for a suite field it could not read
    (never default-filled) and ``""`` for a list that is present with zero entries.
    ``_split`` folds both to ``[]``, so the distinction is made HERE, before folding:
    an element whose pairwise list was never decoded (the decode stops at the first
    short field, so its AKM list is then NULL too) says nothing about what the beacon
    offers. A row is undecoded when every element it claims is undecoded, or, for
    ``ie_kind`` none, when its capability (the privacy bit) was not read. Such a row is
    no beacon evidence: the CSV decides (D-151's fallback) and no disagreement is
    reported, because only one source exists.
    """
    kind = _col(ie, "ie_kind")
    if kind == "none":
        return _col(ie, "capability") is not None
    prefixes = {"rsn": ("rsn",), "wpa1": ("wpa1",), "both": ("rsn", "wpa1")}.get(
        kind, ("rsn", "wpa1")
    )
    return any(
        _col(ie, f"{p}_pairwise") is not None or _col(ie, f"{p}_akm") is not None
        for p in prefixes
    )


def _ie_evidence(ie):
    """Normalise this session's beacon_ie row (D-151: the frame itself decides).

    ``ie_kind`` none carries no AKM or cipher list; the capability Privacy bit decides
    WEP against open. Otherwise the AKM and pairwise lists are the union of the RSN
    and WPA1 elements; "use group cipher" resolves to that element's own group cipher,
    and BIP group-management suites in a pairwise list are ignored.
    """
    ev = _evidence()
    ev["any"] = True
    if _col(ie, "ie_kind") == "none":
        capability = _col(ie, "capability")
        if capability is not None:
            ev["paths"].add("wep" if capability & CAPABILITY_PRIVACY else "open")
        return ev
    seen = set()
    for selector in _split(_col(ie, "rsn_akm")) + _split(_col(ie, "wpa1_akm")):
        if selector in seen:
            continue
        seen.add(selector)
        entry = AKM_SUITES.get(selector)
        kind, name = entry if entry is not None else ("unrecognised", None)
        ev["akms"].append({"selector": selector, "token": None, "name": name, "kind": kind})
    for prefix in ("rsn", "wpa1"):
        group = _col(ie, f"{prefix}_group")
        for selector in _split(_col(ie, f"{prefix}_pairwise")):
            if selector in USE_GROUP_CIPHER and group is not None:
                selector = group
            if selector in GROUP_MGMT_SUITES:
                continue
            _add_cipher(ev, selector, None, CIPHER_SUITES.get(selector))
    return ev


def _kismet_evidence(bits):
    """Normalise a Kismet crypt_bitfield through the declared bit tables (D-580)."""
    ev = _evidence()
    ev["any"] = True
    if bits == 0:
        ev["paths"].add("open")
        return ev
    if bits & (1 << KISMET_GENERAL_WEP_BIT):
        ev["paths"].add("wep")
    for bit, (kind, name) in KISMET_AKM_BITS.items():
        if bits & (1 << bit):
            ev["akms"].append({"selector": None, "token": None, "name": name, "kind": kind})
    if any(bits & (1 << b) for b in KISMET_EAP_METHOD_BITS) and not any(
        a["kind"] == "public_key" for a in ev["akms"]
    ):
        ev["akms"].append(
            {"selector": None, "token": None, "name": "802.1X/EAP", "kind": "public_key"}
        )
    for bit, entry in KISMET_PAIRWISE_BITS.items():
        if bits & (1 << bit):
            _add_cipher(ev, None, None, entry)
    return ev


def _decide(ev):
    """D-145's arms in order, first match wins, over normalised evidence -> (bucket, cause).

    WPA_WITHOUT_CIPHER_IS_BROKEN and PQC_SAFE_AKMS are read as module globals HERE, at
    call time, never bound as defaults, so flipping either needs no classifier edit.
    """
    # Arm 1: no security evidence at all.
    if not ev["any"]:
        return "unknown", "no_evidence"
    # Arm 2: no recognised non-broken pairwise cipher on offer.
    if not ev["bits"]:
        for path in BROKEN_PATHS:
            if path in ev["paths"]:
                return "broken_today", _CAUSE_FOR_PATH[path]
        if ev["wpa_no_cipher"]:
            if WPA_WITHOUT_CIPHER_IS_BROKEN:
                return "broken_today", "wpa_no_cipher"
            return "unknown", "wpa_no_cipher_unknown"
        if any(p["broken"] is None for p in ev["pairwise"]):
            return "unknown", "cipher_unrecognised"
        return "unknown", "csv_unclassified"
    akms = ev["akms"]
    # Arm 4 (D-146): any public-key key establishment falls to Shor, whatever else is offered.
    if any(a["kind"] == "public_key" for a in akms):
        return "quantum_vulnerable", "shor"
    # Arm 3: a non-broken path exists but the AKM was not captured; never guessed.
    if not akms:
        return "unknown", "akm_not_captured"
    safe = PQC_SAFE_AKMS
    # Arm 6: pqc_safe ONLY when every AKM is allowlisted (the allowlist ships empty).
    if all(a["selector"] in safe for a in akms):
        return "pqc_safe", "allowlisted"
    # Arm 5: every AKM is PSK-family (or allowlisted): symmetric only, Grover.
    if all(a["kind"] == "psk" or a["selector"] in safe for a in akms):
        return "quantum_weakened", "grover"
    # RESEARCH Pitfall 3: an unrecognised AKM is unknown, never weakened.
    if any(a["kind"] == "unrecognised" and a["selector"] not in safe for a in akms):
        return "unknown", "akm_unrecognised"
    # RESEARCH A5: airodump's CMAC is AKM 6 or 13; a guess is forbidden.
    return "unknown", "cmac_ambiguous"


def classify(privacy_raw, cipher_raw, auth_raw, ie=None, *, kismet_bitfield=_ABSENT):
    """THE post-quantum verdict for one AP in one session (D-145..D-158).

    ``privacy_raw`` / ``cipher_raw`` / ``auth_raw`` are airodump's CSV fields as stored.
    ``ie`` is this session's ``beacon_ie`` row for the AP (any mapping with its column
    names), or None. When an IE exists it decides (D-151) and the CSV verdict is still
    computed, so a different CSV bucket is returned as ``disagreement`` (D-152). An
    ``ie_kind`` none row is attributed to the beacon: its Privacy bit decides. An IE row
    whose suites (or, for ``ie_kind`` none, capability) were never decoded is no
    evidence, and the CSV decides (WR-01, :func:`_ie_decoded`); its ``ie_kind`` and raw
    hex still travel beside the verdict (D-150).

    Returns a new dict with exactly ``DETAIL_KEYS``. ``bits`` / ``bits_exact`` / ``nist``
    are set only for quantum_weakened and pqc_safe (D-154, D-157): the weakest
    non-broken pairwise cipher, exact iff the beacon decided (D-155), and only when
    every offered pairwise cipher is recognised (WR-02).

    ``kismet_bitfield`` (D-580, D-597) selects the Kismet arm: the stored
    ``kismet_device.crypt_bitfield`` (an int, or None for a device with no SSID record)
    is decoded and decided by the same ``_decide``; the airodump CSV evidence is not
    computed, ``source`` is "kismet" and ``bits_exact`` is True. A record with no
    recognised pairwise cipher gets ``kismet_unclassified``; None is no_evidence.
    """
    disagreement = None
    if kismet_bitfield is not _ABSENT:
        # The CSV evidence is not computed: a Kismet crypt string is not an airodump token.
        csv_ev = _evidence()
        ev = csv_ev if kismet_bitfield is None else _kismet_evidence(kismet_bitfield)
        ie = None
        bucket, cause = _decide(ev)
        if cause == "csv_unclassified":
            cause = "kismet_unclassified"
        source = "kismet"
    else:
        csv_ev = _csv_evidence(privacy_raw, cipher_raw, auth_raw)
        csv_bucket, csv_cause = _decide(csv_ev)
        if ie is not None and _ie_decoded(ie):
            ev = _ie_evidence(ie)
            bucket, cause = _decide(ev)
            source = "beacon_ie"
            if bucket != csv_bucket:
                disagreement = {"csv_bucket": csv_bucket, "ie_bucket": bucket}
        else:
            ev = csv_ev
            bucket, cause = csv_bucket, csv_cause
            source = None if cause == "no_evidence" else "csv"
    # D-148: an OPN privacy token is this session's own observation of an open path,
    # so it is named even when the beacon decides.
    open_path = "open" in csv_ev["paths"] or "open" in ev["paths"]
    broken_paths = [
        p for p in BROKEN_PATHS if p in ev["paths"] or (p == "open" and open_path)
    ]
    bits = bits_exact = nist = None
    # WR-02: an unrecognised pairwise cipher on offer may be weaker than every
    # recognised one, so "the weakest cipher a client can negotiate" (D-154) is not
    # established and no figure is quoted. The bucket stands: the AKMs decide it.
    weakest_known = not any(p["broken"] is None for p in ev["pairwise"])
    if bucket in ("quantum_weakened", "pqc_safe") and weakest_known:
        bits = min(ev["bits"])
        bits_exact = source in ("beacon_ie", "kismet")
        nist = NIST_FOR_BITS[bits]
    legacy = []
    if ev["bits"]:
        legacy = list(dict.fromkeys(p["name"] for p in ev["pairwise"] if p["broken"]))
    if ie is None:
        ie_kind = rsn_hex = wpa1_hex = akm_selectors = pairwise_selectors = None
    else:
        ie_kind = _col(ie, "ie_kind")
        rsn_hex = _col(ie, "rsn_raw_hex")
        wpa1_hex = _col(ie, "wpa1_raw_hex")
        akm_selectors = _split(_col(ie, "rsn_akm")) + _split(_col(ie, "wpa1_akm"))
        pairwise_selectors = _split(_col(ie, "rsn_pairwise")) + _split(
            _col(ie, "wpa1_pairwise")
        )
    return {
        "bucket": bucket,
        "bits": bits,
        "bits_exact": bits_exact,
        "nist": nist,
        "source": source,
        "cause": cause,
        "privacy_raw": privacy_raw,
        "cipher_raw": cipher_raw,
        "auth_raw": auth_raw,
        "akms": ev["akms"],
        "pairwise": ev["pairwise"],
        "ie_kind": ie_kind,
        "akm_selectors": akm_selectors,
        "pairwise_selectors": pairwise_selectors,
        "rsn_raw_hex": rsn_hex,
        "wpa1_raw_hex": wpa1_hex,
        "legacy_ciphers": legacy,
        "open_path": open_path,
        "broken_paths": broken_paths,
        "disagreement": disagreement,
    }


def row_view(verdict):
    """The row surface of a verdict: exactly ``ROW_KEYS`` (D-150)."""
    return {key: verdict[key] for key in ROW_KEYS}


def ordinal(verdict):
    """The D-156 sort key: weakest first, unknown None (sorted last in both directions)."""
    bucket = verdict["bucket"]
    if bucket == "broken_today":
        return 0
    if bucket == "quantum_vulnerable":
        return 1
    if bucket == "quantum_weakened":
        # IN-05 / WR-02: mapped explicitly. A figure-less weakened verdict (an
        # unrecognised cipher on offer) ranks with the 64-bit tier: its weakest cipher
        # is not known, so it is never sorted as stronger than a 64-bit one.
        return {64: 2, 128: 3}.get(verdict["bits"], 2)
    if bucket == "pqc_safe":
        return 4
    return None


def sae_family(verdict):
    """The 07.4 downgrade-surface family of ANY verdict (D-205), or None.

    Pure. ``sae_transition`` when the verdict's AKMs include an SAE-family name AND a
    ``psk``-kind AKM, ``sae_only`` for an SAE-family name without PSK, None otherwise.
    Unlike :func:`akm_family` the bucket is NOT consulted: an AP that advertises SAE is
    counted on the downgrade card whatever its verdict, so an SAE + PSK network whose
    only pairwise cipher is TKIP (``broken_today``) is still a transition network. The
    names it reads are the verdict's own AKM display names, as ``akm_family`` reads them.
    """
    names = {a["name"] for a in verdict["akms"]}
    if not names & SAE_FAMILY_NAMES:
        return None
    if "psk" in {a["kind"] for a in verdict["akms"]}:
        return "sae_transition"
    return "sae_only"


def akm_family(verdict):
    """The 07.4 public-key family of a verdict (D-187.2 / D-187.3), or None.

    Pure. Only a ``quantum_vulnerable`` verdict has a family; any other bucket gives
    None. One family per AP, in ``AKM_FAMILIES`` precedence order, so an AP offering SAE
    beside PSK is counted once, under ``sae_transition`` (D-146, UI-SPEC card 2 note A).
    This is the key-establishment card's sub-rows; the downgrade surface counts
    :func:`sae_family`, which ignores the bucket (D-205). The names it reads are the
    verdict's own AKM display names, from ``AKM_SUITES`` or ``AIRODUMP_AUTH_TOKENS``.
    """
    if verdict["bucket"] != "quantum_vulnerable":
        return None
    sae = sae_family(verdict)
    if sae is not None:
        return sae
    names = {a["name"] for a in verdict["akms"]}
    if any(n is not None and "802.1X" in n for n in names) or "CCKM" in names:
        return "ieee8021x"
    if "OWE" in names:
        return "owe"
    return "other_public_key"
