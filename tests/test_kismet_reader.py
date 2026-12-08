"""Plan 23-03: read_capture on synthetic captures (no PROWL database touched)."""

import dataclasses

import pytest

import engine.kismet as K
from tests.conftest import (
    KISMET_SYNTH_T0,
    build_kismet_capture,
    build_kismet_db,
    kismet_alert_row,
    kismet_device,
    kismet_mac,
    standard_kismet_scenario,
)
from tests.conftest import (
    STANDARD_KISMET_EXPECTED as X,
)


@pytest.fixture
def std(tmp_path):
    devices, packets = standard_kismet_scenario()
    path = build_kismet_capture(tmp_path / "s.kismet", devices=devices, packets=packets)
    return K.read_capture(path), path


def test_standard_counts(std):
    cap, _ = std
    assert cap.device_total == X["devices"]
    kinds = [d["kind"] for d in cap.devices]
    assert kinds.count("ap") == X["aps"]
    assert kinds.count("client") == X["clients"]
    rem = [t for t in cap.type_counts if t["destination"] == "remainder"]
    assert sum(t["devices"] for t in rem) == X["remainder"]
    assert (
        sum(1 for d in cap.devices if d["kind"] == "ap" and d["peak"])
        == X["located_aps"]
    )
    assert (
        sum(1 for d in cap.devices if d["kind"] == "client" and d["peak"])
        == X["located_clients"]
    )
    assert len(cap.sightings) == X["sightings"]
    assert sum(1 for s in cap.sightings if s[0] == "ap") == X["sightings_ap"]
    assert sum(1 for s in cap.sightings if s[0] == "client") == X["sightings_client"]
    assert cap.sightings_unlocated_devices == X["sightings_unlocated_devices"]
    assert cap.packets_total == X["packets_total"]
    assert sum(t["packets"] for t in rem) == X["packets_remainder"]
    assert cap.packets_no_device == X["packets_no_device"]
    assert cap.macs_no_device == X["macs_no_device"]
    assert cap.packets_zero_mac == X["packets_zero_mac"]
    assert cap.packets_no_position == X["packets_no_position"]


def test_partitions_sum(std):
    cap, _ = std
    assert sum(t["devices"] for t in cap.type_counts) == cap.device_total
    assert (
        sum(t["packets"] for t in cap.type_counts)
        + cap.packets_no_device
        + cap.packets_zero_mac
        == cap.packets_total
    )
    ingested = sum(
        t["packets"] for t in cap.type_counts if t["destination"] != "remainder"
    )
    assert len(cap.sightings) + cap.packets_no_position == ingested


def test_zero_zero_packet_is_not_a_sighting(std):
    cap, _ = std
    a1 = kismet_mac(1)
    assert cap.packets_no_position == 1
    assert not any(s[1] == a1 and s[2] == KISMET_SYNTH_T0 + 22 for s in cap.sightings)
    assert not any(s[4] == 0.0 and s[5] == 0.0 for s in cap.sightings)


def test_position_is_peak_not_average(std):
    cap, _ = std
    by = {d["mac"]: d for d in cap.devices}
    a1 = by[kismet_mac(1)]
    assert a1["peak"] is not None
    from tests.conftest import SYNTHETIC_LAT

    assert a1["peak"][0] == pytest.approx(SYNTHETIC_LAT + 0.001)  # avg was +0.01
    assert by[kismet_mac(2)]["peak"] is None
    assert any(s[1] == kismet_mac(2) for s in cap.sightings)


def test_header_only_capture_is_missing_table(tmp_path):
    p = build_kismet_db(tmp_path / "h.kismet")
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "missing_table"


def test_missing_type_column(tmp_path):
    p = build_kismet_capture(tmp_path / "m.kismet", omit_device_columns=("type",))
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "missing_columns"
    assert "type" in ei.value.args[1]["columns"]


def test_wrong_db_version(tmp_path):
    p = build_kismet_capture(tmp_path / "v.kismet", db_version=8)
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "db_version_changed"


def test_bad_device_blob(tmp_path):
    t = KISMET_SYNTH_T0
    dev = kismet_device(
        kismet_mac(1), "Wi-Fi AP", first_time=t, last_time=t, raw_blob=b"\xff not json"
    )
    p = build_kismet_capture(tmp_path / "b.kismet", devices=[dev])
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "bad_device_record"
    assert kismet_mac(1) not in repr(ei.value.args)


def test_stability_capture_changed_is_refused(tmp_path, monkeypatch):
    devices, packets = standard_kismet_scenario()
    p = build_kismet_capture(tmp_path / "c.kismet", devices=devices, packets=packets)
    real = K.sha256

    def tamper(path):
        d = real(path)
        with open(path, "ab") as fh:
            fh.write(b"\0")
        return d

    monkeypatch.setattr(K, "sha256", tamper)
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "capture_changed"


def test_unmapped_type_is_remainder_with_warning(tmp_path):
    t = KISMET_SYNTH_T0
    dev = kismet_device(kismet_mac(1), "Wi-Fi WDS Device", first_time=t, last_time=t)
    p = build_kismet_capture(tmp_path / "u.kismet", devices=[dev])
    cap = K.read_capture(p)
    assert cap.devices == ()
    (tc,) = cap.type_counts
    assert (tc["kismet_type"], tc["destination"]) == ("Wi-Fi WDS Device", "remainder")
    assert len([w for w in cap.warnings if "Wi-Fi WDS Device" in w]) == 1


def test_duplicate_mac_is_remainder(tmp_path):
    t = KISMET_SYNTH_T0
    m = kismet_mac(1)
    d1 = kismet_device(m, "Wi-Fi AP", first_time=t, last_time=t)
    d2 = kismet_device(m.lower(), "Wi-Fi Client", first_time=t, last_time=t)
    p = build_kismet_capture(tmp_path / "d.kismet", devices=[d1, d2])
    cap = K.read_capture(p)
    assert len(cap.devices) == 1
    assert any(t_["reason"] == K.REASON_DUPLICATE for t_ in cap.type_counts)


def test_model_is_dataclass_and_records_use_allowlist(std):
    cap, _ = std
    assert dataclasses.is_dataclass(cap)
    for d in cap.devices:
        assert set(d) <= K.EXTRACTED_KEYS


# --- plan 25-05 (D-612 / D-615 / D-631): MFP flags, location box, alerts -----------
# No MAC literal is written: addresses are built at run time with kismet_mac.


def _read_one(tmp_path, dev, name="m.kismet", **kw):
    p = build_kismet_capture(tmp_path / name, devices=[dev], **kw)
    return K.read_capture(p)


def _ap(**kw):
    t = KISMET_SYNTH_T0
    return kismet_device(kismet_mac(1), "Wi-Fi AP", first_time=t, last_time=t, **kw)


def test_mfp_flags_read_from_the_chosen_record(tmp_path):
    t = KISMET_SYNTH_T0
    rec = {"ssid": "Net", "last_time": t, "mfp_required": 1, "mfp_supported": 1}
    cap = _read_one(tmp_path, _ap(ssid_records=[rec]))
    assert cap.devices[0]["mfp_required"] == 1
    assert cap.devices[0]["mfp_supported"] == 1


def test_mfp_flags_none_when_keys_absent_or_no_record(tmp_path):
    t = KISMET_SYNTH_T0
    cap = _read_one(tmp_path, _ap(ssid_records=[{"ssid": "N", "last_time": t}]))
    assert cap.devices[0]["mfp_required"] is None
    assert cap.devices[0]["mfp_supported"] is None
    cap = _read_one(tmp_path, _ap(), name="n.kismet")
    assert cap.devices[0]["mfp_required"] is None


@pytest.mark.parametrize("bad", [True, 2, -1, 1.0, "1"])
def test_mfp_flags_none_for_non_binary_values(tmp_path, bad):
    t = KISMET_SYNTH_T0
    rec = {"ssid": "N", "last_time": t, "mfp_required": bad, "mfp_supported": bad}
    cap = _read_one(tmp_path, _ap(ssid_records=[rec]))
    assert cap.devices[0]["mfp_required"] is None
    assert cap.devices[0]["mfp_supported"] is None


def test_mfp_flags_are_ap_only(tmp_path):
    t = KISMET_SYNTH_T0
    rec = {"ssid": "N", "last_time": t, "mfp_required": 1, "mfp_supported": 1}
    dev = kismet_device(
        kismet_mac(2),
        "Wi-Fi Client",
        first_time=t,
        last_time=t,
        ssid_records=[rec],
    )
    cap = _read_one(tmp_path, dev)
    assert cap.devices[0]["kind"] == "client"
    assert cap.devices[0]["mfp_required"] is None
    assert cap.devices[0]["mfp_supported"] is None


def test_box_is_lat_lon_de_swapped_for_ap_and_client(tmp_path):
    t = KISMET_SYNTH_T0
    box = (10.0, 20.0, 11.0, 21.0)
    cap = _read_one(tmp_path, _ap(box=box))
    assert cap.devices[0]["box"] == box
    dev = kismet_device(
        kismet_mac(2), "Wi-Fi Client", first_time=t, last_time=t, box=box
    )
    cap = _read_one(tmp_path, dev, name="c.kismet")
    assert cap.devices[0]["box"] == box


def test_box_none_without_location_and_never_from_avg(tmp_path):
    cap = _read_one(tmp_path, _ap())
    assert cap.devices[0]["box"] is None
    cap = _read_one(tmp_path, _ap(avg=(5.0, 6.0)), name="a.kismet")
    assert cap.devices[0]["box"] is None


def _mutate_box(tmp_path, mutate, name):
    import json

    dev = _ap(box=(10.0, 20.0, 11.0, 21.0))
    body = json.loads(dev["device"])
    mutate(body["kismet.device.base.location"])
    dev["device"] = json.dumps(body).encode("utf-8")
    return _read_one(tmp_path, dev, name=name).devices[0]["box"]


def test_box_none_for_malformed_geopoints(tmp_path):
    pt = "kismet.common.location.geopoint"
    min_k, max_k = "kismet.common.location.min_loc", "kismet.common.location.max_loc"
    muts = {
        "one": lambda loc: loc[min_k].update({pt: [1.0]}),
        "str": lambda loc: loc[min_k].update({pt: ["a", "b"]}),
        "bool": lambda loc: loc[max_k].update({pt: [True, False]}),
        "nonlist": lambda loc: loc[max_k].update({pt: "x"}),
        "big": lambda loc: loc[max_k].update({pt: [10**30, 1.0]}),
        "nomax": lambda loc: loc.pop(max_k),
        "notdict": lambda loc: loc.update({min_k: 5}),
    }
    for i, (label, fn) in enumerate(muts.items()):
        assert _mutate_box(tmp_path, fn, f"b{i}.kismet") is None, label


def test_alerts_read_in_time_order_with_zero_macs_as_none(tmp_path):
    a, b = kismet_mac(70), kismet_mac(71)
    zero = ":".join(["00"] * 6)
    rows = [
        kismet_alert_row(
            t=KISMET_SYNTH_T0 + 20.5,
            header="NOCLIENTMFP",
            alert_class="SPOOF",
            source_mac=a,
            dest_mac=b,
        ),
        kismet_alert_row(
            t=KISMET_SYNTH_T0 + 1.25,
            header="ROOTUSER",
            alert_class="SYSTEM",
            source_mac=zero,
            dest_mac=zero,
        ),
        kismet_alert_row(
            t=KISMET_SYNTH_T0 + 30.0,
            header="NOCLIENTMFP",
            alert_class="SPOOF",
            source_mac=a,
            dest_mac=b,
        ),
    ]
    cap = _read_one(tmp_path, _ap(), alerts=rows)
    assert cap.alerts_read is True
    assert isinstance(cap.alerts, tuple) and len(cap.alerts) == 3
    assert [x["header"] for x in cap.alerts] == ["ROOTUSER", "NOCLIENTMFP", "NOCLIENTMFP"]
    assert cap.alerts[0] == {
        "t": KISMET_SYNTH_T0 + 1.25,
        "header": "ROOTUSER",
        "alert_class": "SYSTEM",
        "source_mac": None,
        "dest_mac": None,
    }
    assert cap.alerts[1]["source_mac"] == a and cap.alerts[1]["dest_mac"] == b
    assert [x["t"] for x in cap.alerts] == sorted(x["t"] for x in cap.alerts)
    assert "PLANTED-ALERT-TEXT" not in repr(cap.alerts)


def test_missing_alerts_table_is_not_refused(tmp_path):
    cap = _read_one(tmp_path, _ap(), omit_tables=("alerts",))
    assert cap.alerts == ()
    assert cap.alerts_read is False
    cap = _read_one(tmp_path, _ap(), name="e.kismet")
    assert cap.alerts == () and cap.alerts_read is True


def _bad_alert_row(**over):
    import json

    row = kismet_alert_row(
        t=KISMET_SYNTH_T0 + 5,
        header="HDR",
        alert_class="CLS",
        source_mac=kismet_mac(80),
        dest_mac=kismet_mac(81),
    )
    if "json_raw" in over:
        row["json"] = over.pop("json_raw")
    elif "body" in over:
        body = json.loads(row["json"])
        body.update(over.pop("body"))
        row["json"] = json.dumps(body).encode("utf-8")
    row.update(over)
    return row


@pytest.mark.parametrize(
    "over",
    [
        {"json_raw": b"\xff\xfe not json"},
        {"json_raw": b"[1, 2]"},
        {"json_raw": b"[" * 100000},
        {"header": b"bytes-header"},
        {"header": "H" * 257},
        {"body": {"kismet.alert.class": 5}},
        {"body": {"kismet.alert.class": "C" * 257}},
        {"ts_sec": None},
        {"ts_usec": None},
        {"ts_sec": float("inf")},
    ],
)
def test_bad_alert_record_refuses_the_capture(tmp_path, over):
    row = _bad_alert_row(**over)
    p = build_kismet_capture(tmp_path / "x.kismet", devices=[_ap()], alerts=[row])
    with pytest.raises(K.KismetCaptureRefused) as ei:
        K.read_capture(p)
    assert ei.value.args[0] == "bad_alert_record"
    shown = repr(ei.value.args) + str(ei.value)
    assert kismet_mac(80) not in shown and kismet_mac(81) not in shown
    assert "PLANTED-ALERT-TEXT" not in shown
    assert set(ei.value.args[1]) <= {"file", "why"}


def test_alert_length_limit_is_inclusive(tmp_path):
    row = _bad_alert_row(header="H" * K.ALERT_TEXT_MAX)
    p = build_kismet_capture(tmp_path / "ok.kismet", devices=[_ap()], alerts=[row])
    assert len(K.read_capture(p).alerts) == 1
