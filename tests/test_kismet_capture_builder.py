"""Plan 23-01, Wave 0: the synthetic db v9 .kismet builder and its standard scenario.

Guards: the synthetic devices/packets columns equal the real capture's (read only
through the D-544 opener, evidence hash unchanged), geopoints are written lon-first,
the builder refuses fixtures/, and the standard scenario matches its recorded counts.
"""

import json
import os
import sqlite3

from conftest import (
    KISMET_SYNTH_T0,
    KISMET_V9_DEVICE_COLUMNS,
    KISMET_V9_PACKET_COLUMNS,
    KISMET_ZERO_MAC,
    STANDARD_KISMET_EXPECTED,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture,
    build_kismet_capture_folder,
    kismet_device,
    kismet_mac,
    standard_kismet_scenario,
)

import prowl_collectors
from engine.kismet import open_readonly

PEAK_KEY = "kismet.device.base.signal"
PEAK_LOC = "kismet.common.signal.peak_loc"
GEOPOINT = "kismet.common.location.geopoint"


def _columns(con, table):
    return tuple((r[1], r[2]) for r in con.execute(f"PRAGMA table_info({table})"))


def test_synthetic_capture_opens_readonly_with_v9_columns(tmp_path):
    devices, packets = standard_kismet_scenario()
    path = build_kismet_capture(tmp_path / "x.kismet", devices=devices, packets=packets)
    con = open_readonly(path)
    try:
        assert _columns(con, "devices") == KISMET_V9_DEVICE_COLUMNS
        assert _columns(con, "packets") == KISMET_V9_PACKET_COLUMNS
        assert con.execute("SELECT * FROM KISMET").fetchone() == (
            "2025.09.0",
            9,
            "kismetlog",
        )
    finally:
        con.close()
    assert prowl_collectors._read_kismet_header(path) == ("2025.09.0", 9)


def test_geopoint_is_lon_first():
    row = kismet_device(
        kismet_mac(1),
        "Wi-Fi AP",
        first_time=KISMET_SYNTH_T0,
        last_time=KISMET_SYNTH_T0,
        peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, KISMET_SYNTH_T0),
    )
    point = json.loads(row["device"])[PEAK_KEY][PEAK_LOC][GEOPOINT]
    assert point[0] == SYNTHETIC_LON
    assert point[1] == SYNTHETIC_LAT


def test_planted_average_differs_from_peak():
    devices, _ = standard_kismet_scenario()
    a1 = devices[0]
    peak = json.loads(a1["device"])[PEAK_KEY][PEAK_LOC][GEOPOINT]
    assert (a1["avg_lon"], a1["avg_lat"]) != tuple(peak)


def test_standard_scenario_matches_expected():
    devices, packets = standard_kismet_scenario()
    exp = STANDARD_KISMET_EXPECTED
    types = [d["type"] for d in devices]
    assert len(devices) == exp["devices"]
    assert {
        "Wi-Fi AP",
        "Wi-Fi WDS AP",
        "Wi-Fi WDS",
        "Wi-Fi Ad-Hoc",
        "Wi-Fi Client",
        "Wi-Fi Bridged",
        "Wi-Fi Device",
    } == set(types)
    ap_types = {"Wi-Fi AP", "Wi-Fi WDS AP", "Wi-Fi WDS", "Wi-Fi Ad-Hoc"}
    assert sum(t in ap_types for t in types) == exp["aps"]
    assert types.count("Wi-Fi Client") == exp["clients"]
    assert (
        types.count("Wi-Fi Bridged") + types.count("Wi-Fi Device") == exp["remainder"]
    )

    by_mac = {d["devmac"]: d["type"] for d in devices}
    assert len(packets) == exp["packets_total"]
    assert (
        sum(p["sourcemac"] == KISMET_ZERO_MAC for p in packets)
        == exp["packets_zero_mac"]
    )
    stray = [
        p["sourcemac"]
        for p in packets
        if p["sourcemac"] not in by_mac and p["sourcemac"] != KISMET_ZERO_MAC
    ]
    assert len(stray) == exp["packets_no_device"]
    assert len(set(stray)) == exp["macs_no_device"]
    remainder = sum(
        by_mac.get(p["sourcemac"]) in ("Wi-Fi Bridged", "Wi-Fi Device") for p in packets
    )
    assert remainder == exp["packets_remainder"]
    located = [d for d in devices if d["type"] in ap_types and d["min_lat"] != 0.0]
    assert len(located) == exp["located_aps"]
    assert (
        exp["sightings"]
        + exp["packets_no_position"]
        + exp["packets_remainder"]
        + exp["packets_no_device"]
        + exp["packets_zero_mac"]
        == exp["packets_total"]
    )


def test_no_position_packet_is_planted_from_an_ingested_device():
    devices, packets = standard_kismet_scenario()
    zero = [p for p in packets if p["lat"] == 0.0 and p["lon"] == 0.0]
    assert len(zero) == 1
    by_mac = {d["devmac"]: d["type"] for d in devices}
    assert by_mac[zero[0]["sourcemac"]] == "Wi-Fi AP"
    assert STANDARD_KISMET_EXPECTED["packets_no_position"] == 1
    assert STANDARD_KISMET_EXPECTED["sightings"] == 6


def test_no_sidecar_left(tmp_path):
    devices, packets = standard_kismet_scenario()
    path = build_kismet_capture(tmp_path / "x.kismet", devices=devices, packets=packets)
    assert sorted(os.listdir(tmp_path)) == [path.name]
    con = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    try:
        assert con.execute("SELECT count(*) FROM devices").fetchone()[0] == len(devices)
    finally:
        con.close()


def test_folder_has_manifest_meta_gpsjson(tmp_path):
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        tmp_path / "a", devices=devices, packets=packets
    )
    suffixes = sorted(os.path.splitext(n)[1] for n in os.listdir(folder))
    assert suffixes == [".gpsjson", ".kismet", ".meta", ".sha256"]
    bare = build_kismet_capture_folder(tmp_path / "b", meta=False)
    assert not [n for n in os.listdir(bare) if n.endswith(".meta")]


def test_mac_helper_bits():
    laa = kismet_mac(5, laa=True)
    assert int(laa[:2], 16) & 0x02
    assert int(kismet_mac(5, multicast=True)[:2], 16) & 0x01
    assert not int(kismet_mac(5)[:2], 16) & 0x03
    for mac in (laa, kismet_mac(70000)):
        assert len(mac) == 17
        assert mac == mac.upper()
