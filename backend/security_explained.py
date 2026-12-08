"""PROWL reviewed security categories R1..R5 (Phase 27, D-658, D-670; KIS-08).

The single home of the five reviewed reasons a Kismet drive and an airodump drive can
disagree about a network's security class. Each predicate is a test over STORED evidence
(privacy strings, crypt bitfield), never a per-BSSID literal. tests/real/test_kismet_security_overlap.py
imports them from here, so the KIS-08 gate and the comparison read one definition.

This module opens no database and runs no SQL. It imports only constants from
``engine.kismet``.

Tuple contract: ``h`` is the Kismet side (bssid, security_class, privacy_raw, crypt_bitfield,
kismet_type) and ``n`` the airodump side (bssid, security_class, privacy_raw, cipher_raw,
auth_raw). ``explain`` names a category only when exactly one predicate matches. It never
explains a Kismet wep or open class under R1 (D-670), and never a Kismet wep, open or
enterprise class, or a Kismet bitfield carrying an SAE flag, under R4 (WR-02, D-673). The
predicates themselves are the KIS-08 definitions and stay as reviewed.
"""

from typing import NamedTuple

from engine import kismet as K

# Kismet group-cipher bits are 7..18 (packet_ieee80211.h); AES-BIP-CMAC256 as a group
# cipher sits in this range, distinct from the pairwise bip_* bits 27, 31-33.
GROUP_CIPHERS = sum(1 << b for b in range(7, 19))
PAIRWISE = (
    K.CRYPT_TKIP
    | K.CRYPT_CCMP128
    | K.CRYPT_GCMP128
    | K.CRYPT_GCMP256
    | K.CRYPT_CCMP256
    | K.CRYPT_WEP
    | K.CRYPT_WEP40
    | K.CRYPT_WEP104
)
AKM = (
    K.PSK_FAMILY
    | K.SAE_FAMILY
    | K.ENTERPRISE_FAMILY
    | K.CRYPT_OWE
    | K.CRYPT_WPS
    | K.CRYPT_FILS
)


class KismetEvidence(NamedTuple):
    bssid: str
    security_class: str
    privacy_raw: str | None
    crypt_bitfield: int | None
    kismet_type: str | None


class AirodumpEvidence(NamedTuple):
    bssid: str
    security_class: str
    privacy_raw: str | None
    cipher_raw: str | None
    auth_raw: str | None


def r1(h, n):
    """airodump never heard a beacon: privacy WPA with empty cipher and auth, or blank."""
    if r2(h, n):  # R2 owns the pairs where Kismet heard nothing either
        return False
    if h[1] == "open":  # IN-07: a protected network must never be explained as open
        return False
    priv = (n[2] or "").strip()
    cipher = (n[3] or "").strip()
    auth = (n[4] or "").strip()
    return priv == "" or (priv == "WPA" and cipher == "" and auth == "")


def r2(h, n):
    """Kismet never heard a beacon or probe response."""
    return h[3] is None and (h[2] or "") == ""


def r3(h, n):
    """SAE-only AKM on Kismet; airodump privacy WPA3+WPA2 with SAE auth is transition."""
    b = h[3]
    if b is None:
        return False
    priv = (n[2] or "").upper()
    return (
        bool(b & K.SAE_FAMILY)
        and not b & K.PSK_FAMILY
        and "WPA3" in priv
        and "WPA2" in priv
        and "SAE" in (n[4] or "").upper()
    )


def r4(h, n):
    """OWE bit on Kismet (wpa3, D-566); airodump auth OWE."""
    b = h[3]
    if b is None:
        return False
    return bool(b & K.CRYPT_OWE) and "OWE" in (n[4] or "").upper()


def r5(h, n):
    """Group-management cipher only on Kismet (no AKM, no pairwise); airodump OPN."""
    b = h[3]
    if b is None:
        return False
    return (
        bool(b & GROUP_CIPHERS)
        and not b & AKM
        and not b & PAIRWISE
        and (n[2] or "").upper() == "OPN"
    )


PREDICATES = {"R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5}

CATEGORY_CODES = (
    "airodump_no_beacon",
    "kismet_no_beacon",
    "kismet_sae_only",
    "kismet_owe",
    "kismet_group_cipher_only",
)
CODE_OF = {
    "R1": "airodump_no_beacon",
    "R2": "kismet_no_beacon",
    "R3": "kismet_sae_only",
    "R4": "kismet_owe",
    "R5": "kismet_group_cipher_only",
}
# Which drive the reason names (27-UI-SPEC 1b).
NAMES_COLLECTOR = {
    "airodump_no_beacon": "airodump",
    "kismet_no_beacon": "kismet",
    "kismet_sae_only": "kismet",
    "kismet_owe": "kismet",
    "kismet_group_cipher_only": "kismet",
}
# D-670, WR-02: the Kismet classes a category must never explain. A wep or open class is
# never "airodump heard no beacon" (R1); the engine decides wep and enterprise before OWE,
# so a wep, open or enterprise class is never "an OWE network Kismet called WPA3" (R4).
REFUSED_KISMET_CLASSES = {
    "R1": ("wep", "open"),
    "R4": ("wep", "open", "enterprise"),
}
R1_REFUSED_KISMET_CLASSES = REFUSED_KISMET_CLASSES["R1"]

KISMET_KEYS = ("privacy_raw", "crypt_bitfield")
AIRODUMP_KEYS = ("privacy_raw", "cipher_raw", "auth_raw")


def explain(h, n):
    """The reviewed category code for a disagreeing pair, or None."""
    matches = [k for k, p in PREDICATES.items() if p(h, n)]
    if len(matches) != 1:
        return None
    (category,) = matches
    if h[1] in REFUSED_KISMET_CLASSES.get(category, ()):
        return None
    # D-673: the reviewed R4 shape is an OWE flag with no SAE flag.
    if category == "R4" and h[3] & K.SAE_FAMILY:
        return None
    return CODE_OF[category]


def explain_rows(kis_row, air_row):
    """``explain`` over two presence rows; None when any evidence key is absent.

    r1 and r2 treat a blank privacy string as a match, so a missing key must never reach
    them: absent evidence is never an explanation.
    """
    if any(k not in kis_row for k in KISMET_KEYS):
        return None
    if any(k not in air_row for k in AIRODUMP_KEYS):
        return None
    h = KismetEvidence(
        kis_row["bssid"],
        kis_row["security_class"],
        kis_row["privacy_raw"],
        kis_row["crypt_bitfield"],
        kis_row.get("kismet_type"),
    )
    n = AirodumpEvidence(
        air_row["bssid"],
        air_row["security_class"],
        air_row["privacy_raw"],
        air_row["cipher_raw"],
        air_row["auth_raw"],
    )
    return explain(h, n)
