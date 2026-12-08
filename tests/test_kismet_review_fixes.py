"""Phase 23 code-review regressions (CR-01, WR-01..WR-05).

Every capture is synthetic and lives under tmp; no MAC literal appears here (addresses
come from ``kismet_mac``). Each test failed against the reviewed code.
"""

import json
import sqlite3

import pytest
from test_beacon_hook_cli import _report_args
from test_kismet_report import STATS, _capture_big

import cli
import engine.kismet as K
from tests.conftest import (
    KISMET_SYNTH_T0,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture,
    build_kismet_capture_folder,
    kismet_device,
    kismet_mac,
    kismet_packet,
    standard_kismet_scenario,
)

T = KISMET_SYNTH_T0
NAME = "kis"
CAP_NAME = "kis-20260919-00-00-00-1.kismet"


def _dev(i, dtype="Wi-Fi AP", **kw):
    kw.setdefault("first_time", T)
    kw.setdefault("last_time", T + 10)
    return kismet_device(kismet_mac(i), dtype, **kw)


def _with_blob(row, blob):
    row = dict(row)
    row["device"] = blob if isinstance(blob, bytes) else json.dumps(blob).encode()
    return row


def _write(tmp_path, devices, packets=()):
    folder = build_kismet_capture_folder(
        tmp_path / "f", NAME, devices=devices, packets=packets
    )
    cap = K.read_capture(folder / CAP_NAME)
    db = str(tmp_path / "p.db")
    con = sqlite3.connect(db)
    try:
        K.write_capture(con, cap, str(folder), NAME, tz_offset_min=-240)
    finally:
        con.close()
    return cap, db


# --- CR-01 -------------------------------------------------------------------------


def test_cr01_deeply_nested_json_is_a_structural_refusal(tmp_path):
    row = _with_blob(_dev(1), b"[" * 200_000)
    p = build_kismet_capture(tmp_path / "c.kismet", devices=[row])
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "bad_device_record"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.__setitem__("kismet.device.base.frequency", 10**400),
        lambda b: b["kismet.device.base.signal"][
            "kismet.common.signal.peak_loc"
        ].__setitem__("kismet.common.location.geopoint", [10**400, 10**400]),
        lambda b: b["kismet.device.base.signal"][
            "kismet.common.signal.peak_loc"
        ].__setitem__("kismet.common.location.time_usec", 10**400),
    ],
)
def test_cr01_huge_integers_do_not_escape(tmp_path, mutate):
    base = json.loads(_dev(1, peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, T))["device"])
    mutate(base)
    p = build_kismet_capture(
        tmp_path / "c.kismet", devices=[_with_blob(_dev(1), base)]
    )
    try:
        cap = K.read_capture(p)
    except K.KismetCaptureRefused as e:
        assert e.args[0] == "bad_device_record"
    else:
        assert len(cap.devices) == 1


# --- WR-01 -------------------------------------------------------------------------


def test_wr01_one_type_in_two_destinations_is_written(tmp_path):
    good = _dev(1)
    bad = kismet_device("not-a-mac", "Wi-Fi AP", first_time=T, last_time=T)
    cap, db = _write(tmp_path, [good, bad])
    dests = {(t["destination"], t["reason"]) for t in cap.type_counts}
    assert dests == {("ap", None), ("remainder", K.REASON_BAD_MAC)}
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM kismet_type_count").fetchone()[0] == 2
    assert con.execute("SELECT version FROM kismet_schema").fetchall() == [
        (K.KISMET_SCHEMA_VERSION,)
    ]
    con.close()


# --- WR-02 -------------------------------------------------------------------------


def test_wr02_shared_mac_across_phys_keeps_the_ap_sightings(tmp_path):
    bt = _dev(1, "BR/EDR", phy="Bluetooth")
    ap = _dev(1, "Wi-Fi AP")
    pkt = kismet_packet(kismet_mac(1), T + 1, lat=SYNTHETIC_LAT, lon=SYNTHETIC_LON)
    p = build_kismet_capture(tmp_path / "c.kismet", devices=[bt, ap], packets=[pkt])
    cap = K.read_capture(p)
    assert len(cap.devices) == 1
    assert len(cap.sightings) == 1


# --- WR-03 -------------------------------------------------------------------------


@pytest.mark.parametrize("bitfield", [None, "7", 1.5])
def test_wr03_missing_bitfield_falls_back_to_the_crypt_string(tmp_path, bitfield):
    base = json.loads(_dev(1)["device"])
    rec = {
        "dot11.advertisedssid.ssid": "PlantedNet",
        "dot11.advertisedssid.cloaked": 0,
        "dot11.advertisedssid.crypt_string": "WPA2 WPA2-PSK AES-CCMP",
        "dot11.advertisedssid.last_time": T,
    }
    if bitfield is not None:
        rec["dot11.advertisedssid.crypt_bitfield"] = bitfield
    base["kismet.device.base.crypt"] = "WPA2 WPA2-PSK AES-CCMP"
    base["dot11.device"] = {"dot11.device.advertised_ssid_map": [rec]}
    p = build_kismet_capture(
        tmp_path / "c.kismet", devices=[_with_blob(_dev(1), base)]
    )
    (d,) = K.read_capture(p).devices
    assert d["security_class"] == "wpa2"


# --- WR-04 -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ft,lt",
    [(None, T), (T, None), ("soon", T), (T + 5, T), (T, "later")],
)
def test_wr04_invalid_device_times_go_to_the_remainder(tmp_path, ft, lt):
    row = _dev(1, first_time=ft, last_time=lt)
    p = build_kismet_capture(tmp_path / "c.kismet", devices=[row])
    cap = K.read_capture(p)
    assert cap.devices == ()
    (tc,) = cap.type_counts
    assert (tc["destination"], tc["reason"]) == ("remainder", K.REASON_BAD_TIMES)
    assert K.REASON_BAD_TIMES in K._WARN_REASONS
    assert any(K.REASON_BAD_TIMES in w for w in cap.warnings)
    assert cli.kismet_capture_warnings(cap)


# --- WR-05 -------------------------------------------------------------------------


def test_wr05_native_tier_sums_to_sightings(tmp_path):
    devices, packets = standard_kismet_scenario()
    cap, db = _write(tmp_path, devices, packets)
    key = sqlite3.connect(db).execute("SELECT session_key FROM session").fetchone()[0]
    c = cli.session_position_counts(db, key)
    assert c["native"] == len(cap.sightings) > 0
    assert c["track"] + c["interp"] + c["none"] + c["native"] == len(cap.sightings)
    assert c["pct_native"] == 100.0


def test_wr05_kismet_report_does_not_claim_zero_positioned():
    block = cli.kismet_report_block(_capture_big(), STATS)
    args = list(_report_args())
    session = dict(args[1])
    session.update(
        sightings=17532,
        positioned_track=0,
        pct_track=0.0,
        track=0,
        native=17532,
        pct_native=100.0,
    )
    args[1] = session
    text = cli.format_report(*args, kismet=block)
    assert "positioned (native) 17532 (100.0%)" in text
    assert "native 17532 (100.0%)" in text
    assert "positioned 0 (0.0%)" not in text
    # An airodump report (no Kismet block) is unchanged and carries no native tier.
    assert "native" not in cli.format_report(*_report_args())


# --- IN-02 -------------------------------------------------------------------------


def test_in02_unreadable_fields_text_is_accurate():
    from prowl_collectors import _REFUSALS

    text = _REFUSALS["bad_device_record"]
    assert "not a JSON object" not in text
    assert "cannot read" in text


# --- IN-06 -------------------------------------------------------------------------


def test_in06_empty_remainder_prints_none():
    cap = _capture_big()
    import dataclasses

    rows = tuple(t for t in cap.type_counts if t["destination"] != "remainder")
    block = cli.kismet_report_block(dataclasses.replace(cap, type_counts=rows), STATS)
    line = next(x for x in cli.format_kismet_lines(block) if "not ingested:" in x)
    assert line.startswith(" not ingested: none;")


# --- IN-09 -------------------------------------------------------------------------


def test_in09_kismet_block_literals_match_types_ts():
    from pydantic import ValidationError

    from backend import schemas

    block = cli.kismet_report_block(_capture_big(), STATS)
    schemas.KismetBlock(**block)
    for field in ("interpolation", "beacons"):
        with pytest.raises(ValidationError):
            schemas.KismetBlock(**{**block, field: "drifted"})
