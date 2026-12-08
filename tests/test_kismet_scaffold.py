"""Plan 25-03: Wave 0 scaffolding for the Kismet engine plan (D-612 / D-613).

The helpers under test live in ``tests/conftest.py``. Nothing here changes the
engine: a capture carrying boxes, MFP keys and alerts must ingest exactly like
one without them, and the literal v2 side schema must equal what today's engine
creates.
"""

import json
import sqlite3

import engine.kismet as K
from tests.conftest import (
    KISMET_SYNTH_T0,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture,
    build_kismet_capture_folder,
    kismet_alert_row,
    kismet_device,
    kismet_mac,
    standard_kismet_scenario,
    write_kismet_v2_side_schema,
)

NAME = "kis"
CAP_NAME = "kis-20260919-00-00-00-1.kismet"
T0 = KISMET_SYNTH_T0
PLANTED = "PLANTED-ALERT-TEXT"


def _dev(**kw):
    return kismet_device(
        kismet_mac(1), "Wi-Fi AP", first_time=T0, last_time=T0 + 100, **kw
    )


def test_box_writes_geojson_lon_lat_and_columns():
    row = _dev(
        peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, T0),
        box=(10.0, 20.0, 11.0, 21.0),
    )
    loc = json.loads(row["device"])["kismet.device.base.location"]
    pt = "kismet.common.location.geopoint"
    assert loc["kismet.common.location.min_loc"][pt] == [20.0, 10.0]
    assert loc["kismet.common.location.max_loc"][pt] == [21.0, 11.0]
    assert "kismet.common.location.avg_loc" in loc
    assert (row["min_lat"], row["min_lon"], row["max_lat"], row["max_lon"]) == (
        10.0,
        20.0,
        11.0,
        21.0,
    )


def test_box_none_keeps_default_output():
    peak = (SYNTHETIC_LAT, SYNTHETIC_LON, 3, T0)
    row = _dev(peak=peak)
    loc = json.loads(row["device"])["kismet.device.base.location"]
    assert set(loc) == {"kismet.common.location.avg_loc"}
    assert row["min_lat"] == row["max_lat"] == SYNTHETIC_LAT


def test_mfp_keys_only_when_given():
    recs = [
        {"kind": "advertised", "ssid": "A", "mfp_required": 1, "mfp_supported": 1},
        {"kind": "responded", "ssid": "B", "mfp_required": 0, "mfp_supported": 1},
        {"kind": "advertised", "ssid": "C"},
    ]
    dot11 = json.loads(_dev(ssid_records=recs)["device"])["dot11.device"]
    adv = dot11["dot11.device.advertised_ssid_map"]
    resp = dot11["dot11.device.responded_ssid_map"]
    assert adv[0]["dot11.advertisedssid.wpa_mfp_required"] == 1
    assert adv[0]["dot11.advertisedssid.wpa_mfp_supported"] == 1
    assert resp[0]["dot11.advertisedssid.wpa_mfp_required"] == 0
    assert resp[0]["dot11.advertisedssid.wpa_mfp_supported"] == 1
    assert "dot11.advertisedssid.wpa_mfp_required" not in adv[1]
    assert "dot11.advertisedssid.wpa_mfp_supported" not in adv[1]


def test_alert_row_shape():
    a = kismet_alert_row(
        t=T0 + 0.25,
        header="DEAUTHFLOOD",
        alert_class="DENIAL",
        source_mac=kismet_mac(5),
        dest_mac=kismet_mac(6),
    )
    assert a["ts_sec"] == T0 and a["ts_usec"] == 250000
    assert a["header"] == "DEAUTHFLOOD"
    j = json.loads(a["json"])
    assert j["kismet.alert.header"] == "DEAUTHFLOOD"
    assert j["kismet.alert.class"] == "DENIAL"
    assert j["kismet.alert.timestamp"] == T0 + 0.25
    assert j["kismet.alert.source_mac"] == kismet_mac(5)
    assert j["kismet.alert.dest_mac"] == kismet_mac(6)
    assert j["kismet.alert.text"] == PLANTED


def _tables(path):
    con = sqlite3.connect(str(path))
    try:
        return {
            r[0]: r[1]
            for r in con.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table'"
            )
        }
    finally:
        con.close()


def test_alerts_table_measured_columns_and_omit(tmp_path):
    rows = [
        kismet_alert_row(t=T0, header="H1", alert_class="C"),
        kismet_alert_row(t=T0 + 1, header="H2", alert_class="C"),
    ]
    p = build_kismet_capture(tmp_path / "a.kismet", alerts=rows)
    con = sqlite3.connect(str(p))
    cols = [(r[1], r[2]) for r in con.execute("PRAGMA table_info(alerts)")]
    assert cols == [
        ("ts_sec", "INT"),
        ("ts_usec", "INT"),
        ("phyname", "TEXT"),
        ("devmac", "TEXT"),
        ("lat", "REAL"),
        ("lon", "REAL"),
        ("header", "TEXT"),
        ("json", "BLOB"),
    ]
    assert con.execute("SELECT count(*) FROM alerts").fetchone()[0] == 2
    con.close()
    empty = build_kismet_capture(tmp_path / "e.kismet", alerts=())
    con = sqlite3.connect(str(empty))
    assert con.execute("SELECT count(*) FROM alerts").fetchone()[0] == 0
    con.close()
    none = build_kismet_capture(tmp_path / "n.kismet", omit_tables=("alerts",))
    assert "alerts" not in _tables(none)


def _ingest(tmp_path, tag, devices, packets, **kw):
    folder = build_kismet_capture_folder(
        tmp_path / tag, NAME, devices=devices, packets=packets, **kw
    )
    cap = K.read_capture(folder / CAP_NAME)
    db = str(tmp_path / f"{tag}.db")
    con = sqlite3.connect(db)
    try:
        K.write_capture(con, cap, str(folder), NAME, tz_offset_min=-240)
        out = {}
        for t in (
            "ap_session",
            "client_session",
            "sighting",
            "kismet_type_count",
        ):
            out[t] = sorted(con.execute(f"SELECT * FROM {t}").fetchall(), key=repr)
        # Plan 25-05: the v3 columns (MFP, box) carry the extras by design, so only the
        # v2 columns are compared; positioning and every other table stay inert.
        out["kismet_device"] = sorted(
            con.execute(
                "SELECT session_id, mac, kind, kismet_type, crypt_bitfield, peak_lat,"
                " peak_lon, peak_t FROM kismet_device"
            ).fetchall(),
            key=repr,
        )
        # capture_sha256 hashes the file bytes, which the extras change by design.
        out["kismet_capture"] = con.execute(
            "SELECT session_id, kismet_version, db_version, devices, packets,"
            " sightings, sightings_unlocated_devices, packets_no_device,"
            " macs_no_device, packets_zero_mac, packets_no_position"
            " FROM kismet_capture"
        ).fetchall()
        out["session"] = con.execute(
            "SELECT session_key, name, collector, has_track, tz_offset_min FROM session"
        ).fetchall()
        return out
    finally:
        con.close()


def test_scaffold_is_inert_for_todays_engine(tmp_path):
    devices, packets = standard_kismet_scenario()
    plain = _ingest(tmp_path, "plain", devices, packets)

    dressed = []
    for i, d in enumerate(devices):
        blob = json.loads(d["device"])
        blob.setdefault("kismet.device.base.location", {}).update(
            {
                "kismet.common.location.min_loc": {
                    "kismet.common.location.geopoint": [SYNTHETIC_LON, SYNTHETIC_LAT]
                },
                "kismet.common.location.max_loc": {
                    "kismet.common.location.geopoint": [
                        SYNTHETIC_LON + 0.01,
                        SYNTHETIC_LAT + 0.01,
                    ]
                },
            }
        )
        for key in ("advertised_ssid_map", "responded_ssid_map"):
            for rec in blob.get("dot11.device", {}).get(f"dot11.device.{key}", []):
                rec["dot11.advertisedssid.wpa_mfp_required"] = 1
                rec["dot11.advertisedssid.wpa_mfp_supported"] = 1
        dressed.append({**d, "device": json.dumps(blob).encode("utf-8")})
        assert i >= 0
    alerts = [
        kismet_alert_row(t=T0 + 5, header="DEAUTHFLOOD", alert_class="DENIAL"),
        kismet_alert_row(
            t=T0 + 6,
            header="BCASTDISCON",
            alert_class="DENIAL",
            source_mac=kismet_mac(1),
        ),
    ]
    with_extras = _ingest(tmp_path, "extras", dressed, packets, alerts=alerts)
    assert with_extras == plain


def test_boxed_builder_devices_are_inert(tmp_path):
    peak = (SYNTHETIC_LAT, SYNTHETIC_LON, 3, T0)
    recs = [
        {
            "kind": "advertised",
            "ssid": "N",
            "crypt_bitfield": 1 << 22,
            "crypt_string": "WPA2-PSK AES-CCMP",
        }
    ]

    def devs(**extra):
        return [
            kismet_device(
                kismet_mac(1),
                "Wi-Fi AP",
                first_time=T0,
                last_time=T0 + 100,
                peak=peak,
                ssid_records=recs,
                **extra,
            )
        ]

    plain = _ingest(tmp_path, "p", devs(), [])
    boxed = _ingest(tmp_path, "b", devs(box=(1.0, 2.0, 3.0, 4.0)), [])
    assert boxed == plain


def test_v3_migration_equivalence(tmp_path):
    """The frozen v2 helper, migrated by an ingest, equals a fresh v3 ingest (D-613)."""
    devices, packets = standard_kismet_scenario()
    folder = build_kismet_capture_folder(
        tmp_path / "f", NAME, devices=devices, packets=packets
    )
    cap = K.read_capture(folder / CAP_NAME)
    a = sqlite3.connect(str(tmp_path / "a.db"))
    K.write_capture(a, cap, str(folder), NAME, tz_offset_min=-240)

    b = sqlite3.connect(str(tmp_path / "b.db"))
    with open(K._SCHEMA_SQL, encoding="utf-8") as fh:
        b.executescript(fh.read())
    write_kismet_v2_side_schema(b)
    b.commit()
    v2_cols = {
        t: [tuple(r) for r in b.execute(f"PRAGMA table_info({t})")]
        for t in ("kismet_device", "kismet_capture")
    }
    assert [c[1] for c in v2_cols["kismet_device"]] == [
        "session_id", "mac", "kind", "kismet_type", "crypt_bitfield",
        "peak_lat", "peak_lon", "peak_t",
    ]  # the helper keeps producing the frozen v2 shape
    assert b.execute("SELECT version FROM kismet_schema").fetchall() == [(2,)]

    K.write_capture(b, cap, str(folder), NAME, tz_offset_min=-240)  # migrates in place
    for t in ("kismet_device", "kismet_capture", "kismet_alert", "kismet_type_count"):
        assert [tuple(r) for r in a.execute(f"PRAGMA table_info({t})")] == [
            tuple(r) for r in b.execute(f"PRAGMA table_info({t})")
        ], t
    assert a.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
    assert b.execute("SELECT version FROM kismet_schema").fetchall() == [(3,)]
    a.close()
    b.close()
