"""Pure-function unit tests for the Kismet classification rules (KIS-06..09)."""

import math

import pytest

from engine import kismet as K
from tests.conftest import KISMET_SYNTH_T0, SYNTHETIC_LAT, SYNTHETIC_LON, kismet_mac

MAC = kismet_mac(0x1234)


def test_type_map_is_the_written_table():
    assert K.KISMET_TYPE_MAP == {
        "Wi-Fi AP": "ap",
        "Wi-Fi WDS AP": "ap",
        "Wi-Fi WDS": "ap",
        "Wi-Fi Ad-Hoc": "ap",
        "Wi-Fi Client": "client",
        "Wi-Fi Bridged": "remainder",
        "Wi-Fi Device": "remainder",
    }


@pytest.mark.parametrize(
    "phy,dtype,mac,expected",
    [
        ("IEEE802.11", "Wi-Fi AP", MAC, ("ap", None, False)),
        ("IEEE802.11", "Wi-Fi WDS", MAC, ("ap", None, False)),
        ("IEEE802.11", "Wi-Fi Client", MAC, ("client", None, False)),
        (
            "IEEE802.11",
            "Wi-Fi Bridged",
            MAC,
            ("remainder", "wired, never transmitted", False),
        ),
        ("IEEE802.11", "Wi-Fi Device", MAC, ("remainder", "unclassified", False)),
        ("IEEE802.11", "Wi-Fi WDS Device", MAC, ("remainder", K.REASON_UNMAPPED, True)),
        ("Bluetooth", "Wi-Fi AP", MAC, ("remainder", "not a Wi-Fi device", True)),
        (
            "IEEE802.11",
            "Wi-Fi AP",
            "not-a-mac",
            ("remainder", "malformed device address", True),
        ),
        (
            "IEEE802.11",
            "Wi-Fi AP",
            None,
            ("remainder", "malformed device address", True),
        ),
    ],
)
def test_classify_device(phy, dtype, mac, expected):
    assert K.classify_device(phy, dtype, mac) == expected


@pytest.mark.parametrize(
    "label",
    ["Wi-Fi WDS Device", "Wi-Fi Device (Inferred)", chr(0x1B) + chr(0x202E), ""],
)
def test_classify_never_maps_unknown_to_ap_or_client(label):
    dest, reason, warn = K.classify_device("IEEE802.11", label, MAC)
    assert dest == "remainder"
    assert reason == K.REASON_UNMAPPED
    assert warn is True


@pytest.mark.parametrize(
    "freq,band",
    [
        (2437000, "2.4"),
        (5180000, "5"),
        (0, "unknown"),
        (5955000, "unknown"),
        (None, "unknown"),
        (True, "unknown"),
        (float("nan"), "unknown"),
    ],
)
def test_band_from_khz(freq, band):
    assert K.band_from_khz(freq) == band


@pytest.mark.parametrize(
    "raw,ch",
    [("", None), ("6", 6), ("-1", None), (None, None), ("x", None), (" 11 ", 11)],
)
def test_channel_from_base(raw, ch):
    assert K.channel_from_base(raw) == ch


def test_assoc_bssid():
    assert K.assoc_bssid(":".join(["00"] * 6)) is None
    assert K.assoc_bssid(":".join(["FF"] * 6)) is None
    assert K.assoc_bssid(None) is None
    assert K.assoc_bssid(MAC.lower()) == MAC


def test_speed_helper():
    assert K.KMH_PER_MS == 3.6
    assert K.kmh_to_ms(36.0) == 10.0
    assert K.kmh_to_ms(None) is None


# --- security -------------------------------------------------------------

C = K
_WPA2_PSK = C.CRYPT_WPA2 | C.CRYPT_PSK | C.CRYPT_CCMP128
_WPA3_TRANS = C.CRYPT_WPA3 | C.CRYPT_PSK | C.CRYPT_SAE | C.CRYPT_CCMP128

# (crypt string, bitfield the string implies, expected class)
SECURITY_ROWS = [
    ("WPA2 WPA2-PSK AES-CCMP", _WPA2_PSK, "wpa2"),
    ("WPA3 WPA3-PSK WPA3-SAE AES-CCMP", _WPA3_TRANS, "wpa3_transition"),
    (
        "WPA2 WPA2-EAP AES-CCMP",
        C.CRYPT_WPA2 | C.CRYPT_1X | C.CRYPT_CCMP128,
        "enterprise",
    ),
    ("Open", 0, "open"),
    ("WPA2 WPA2-PSK TKIP AES-CCMP", _WPA2_PSK | C.CRYPT_TKIP, "wpa2"),
    ("WPA3 WPA3-SAE AES-CCMP", C.CRYPT_WPA3 | C.CRYPT_SAE | C.CRYPT_CCMP128, "wpa3"),
    ("WPA2 WPA2-PSK WPA2-PSK AES-CCMP", _WPA2_PSK | C.CRYPT_PSK_FT, "wpa2"),
    (
        "WPA2 WPA2-PSK WPA2-PSK AES-CCMP AES-CCMP256",
        _WPA2_PSK | C.CRYPT_PSK_SHA256 | C.CRYPT_CCMP256,
        "wpa2",
    ),
    (
        "WPA2 WPA2-EAP TKIP AES-CCMP",
        C.CRYPT_WPA2 | C.CRYPT_1X | C.CRYPT_TKIP | C.CRYPT_CCMP128,
        "enterprise",
    ),
    (
        "WPA3 WPA3-PSK WPA3-SAE AES-CCMP AES-GCMP256",
        _WPA3_TRANS | C.CRYPT_GCMP256,
        "wpa3_transition",
    ),
    (
        "WPA3 WPA3-PSK WPA3-PSK WPA3-SAE WPA3-SAE AES-CCMP",
        _WPA3_TRANS | C.CRYPT_PSK_FT | C.CRYPT_SAE_FT,
        "wpa3_transition",
    ),
    (
        "WPA2 WPA2-EAP WPA2-EAP-FT AES-CCMP",
        C.CRYPT_WPA2 | C.CRYPT_1X | C.CRYPT_1X_FT,
        "enterprise",
    ),
    ("WPA1 WPA1-PSK TKIP", C.CRYPT_WPA1 | C.CRYPT_PSK | C.CRYPT_TKIP, "wpa"),
    ("WPA WPA-PSK TKIP", C.CRYPT_WPA | C.CRYPT_PSK | C.CRYPT_TKIP, "wpa"),
    (
        "WPA3 WPA3-SAE AES-CCMP AES-BIP-CMAC256",
        C.CRYPT_WPA3 | C.CRYPT_OWE | C.CRYPT_CCMP128 | C.CRYPT_BIP_CMAC256,
        "wpa3",
    ),
    ("AES-BIP-CMAC256", C.CRYPT_BIP_CMAC256, "unknown"),
    ("WEP", C.CRYPT_WEP, "wep"),
    ("WEP40", C.CRYPT_WEP40, "wep"),
]

# Strings the fallback decides on its own (no SSID record). Group-management-only
# and OWE are not distinguishable from the string and are excluded.
STRING_ROWS = [
    (s, c)
    for s, _b, c in SECURITY_ROWS
    if s != "AES-BIP-CMAC256" and "BIP-CMAC256" not in s
]


@pytest.mark.parametrize("string,bits,expected", SECURITY_ROWS)
def test_security_bitfield_cases(string, bits, expected):
    assert K.kismet_security_class(bits, string) == expected


@pytest.mark.parametrize("string,expected", STRING_ROWS)
def test_security_string_fallback(string, expected):
    assert K.kismet_security_class(None, string) == expected


def test_security_string_group_mgmt_only_is_unknown():
    assert K.kismet_security_class(None, "AES-BIP-CMAC256") == "unknown"


@pytest.mark.parametrize("base", ["", None])
def test_empty_crypt_is_unknown_never_open(base):
    assert K.kismet_security_class(None, base) == "unknown"


def test_owe_is_wpa3():
    bits = C.CRYPT_WPA3 | C.CRYPT_OWE | C.CRYPT_CCMP128 | C.CRYPT_BIP_CMAC256
    assert (
        K.kismet_security_class(bits, "WPA3 WPA3-SAE AES-CCMP AES-BIP-CMAC256")
        == "wpa3"
    )


def test_security_bitfield_beats_string():
    # Kismet's "crypt changed to Open" case: base string Open, record says WPA2-PSK.
    assert K.kismet_security_class(_WPA2_PSK, "Open") == "wpa2"


# --- peak position --------------------------------------------------------

PK = "kismet.common.signal.peak_loc"
GEO = "kismet.common.location.geopoint"
FIX = "kismet.common.location.fix"


def _signal(geo, fix=3, sec=KISMET_SYNTH_T0, usec=500000):
    return {
        PK: {
            GEO: geo,
            FIX: fix,
            "kismet.common.location.time_sec": sec,
            "kismet.common.location.time_usec": usec,
        }
    }


def test_peak_located_lon_first():
    got = K.peak_position(_signal([SYNTHETIC_LON, SYNTHETIC_LAT]))
    assert got == (SYNTHETIC_LAT, SYNTHETIC_LON, KISMET_SYNTH_T0 + 0.5)
    assert got[0] == SYNTHETIC_LAT


def test_peak_swapped_is_not_accepted():
    got = K.peak_position(_signal([SYNTHETIC_LAT, SYNTHETIC_LON]))
    assert got is None or got[0] != SYNTHETIC_LAT


def test_peak_time_none_when_missing():
    sig = _signal([SYNTHETIC_LON, SYNTHETIC_LAT])
    del sig[PK]["kismet.common.location.time_sec"]
    assert K.peak_position(sig) == (SYNTHETIC_LAT, SYNTHETIC_LON, None)


@pytest.mark.parametrize(
    "sig",
    [
        _signal([0, 0]),
        _signal([0.0, 0.0]),
        _signal([SYNTHETIC_LON, SYNTHETIC_LAT], fix=1),
        _signal([SYNTHETIC_LON, SYNTHETIC_LAT], fix=0),
        _signal([SYNTHETIC_LON, SYNTHETIC_LAT], fix=None),
        _signal([SYNTHETIC_LON, float("nan")]),
        _signal([float("inf"), SYNTHETIC_LAT]),
        _signal([SYNTHETIC_LON, 95.0]),
        _signal([181.0, SYNTHETIC_LAT]),
        _signal([SYNTHETIC_LON]),
        _signal("nope"),
        _signal([True, False]),
        {},
        None,
        {PK: "x"},
        {"kismet.common.signal.avg_loc": {GEO: [SYNTHETIC_LON, SYNTHETIC_LAT], FIX: 3}},
    ],
)
def test_peak_not_located(sig):
    assert K.peak_position(sig) is None


def test_peak_ignores_average():
    sig = _signal([SYNTHETIC_LON, SYNTHETIC_LAT])
    sig["kismet.common.signal.avg_loc"] = {GEO: [10.0, 20.0], FIX: 3}
    sig["kismet.device.base.location"] = {"avg_lat": 1.0, "avg_lon": 2.0}
    got = K.peak_position(sig)
    assert (got[0], got[1]) == (SYNTHETIC_LAT, SYNTHETIC_LON)


def test_valid_position():
    assert K.valid_position(SYNTHETIC_LAT, SYNTHETIC_LON)
    assert not K.valid_position(0, 0)
    assert not K.valid_position(math.nan, 1.0)
    assert not K.valid_position(True, 1.0)
    assert not K.valid_position("1", 1.0)
