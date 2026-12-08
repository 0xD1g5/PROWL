"""The Kismet half of the demo harbor loop (D-698, D-699, D-730), through the real ingest.

``scripts/demo_kismet.py`` writes drive 2, ``demo-harbor-loop-kismet``: a synthetic db v9
``.kismet`` with its meta, track and manifest. Every figure asserted here is read from the
database ``prowl ingest --strict`` WROTE (or from the API served over it), never from the
generator's tables and never inserted by hand (D-03 / D-34): the figures are what tell a
real ingest from an empty one.

No MAC and no coordinate is spelled in this file; addresses are built by the generator's own
``mac(family, index)``. One test per property, so a failure names the property.
"""

import datetime as dt
import itertools
import json
import sqlite3
import sys

import pytest
from conftest import (
    KISMET_ALERT_COLUMNS,
    KISMET_SYNTH_T0,
    KISMET_V9_DEVICE_COLUMNS,
    KISMET_V9_PACKET_COLUMNS,
    REPO,
    client_over,
    run_prowl,
)

from backend import field_state
from engine import kismet as engine_kismet


def _load(name):
    """A module of ``scripts/``, imported with the directory on the path only briefly."""
    scripts = str(REPO / "scripts")
    sys.path.insert(0, scripts)
    try:
        sys.modules.pop(name, None)
        return __import__(name)
    finally:
        sys.path.remove(scripts)


def _rows(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _one(db, sql, *args):
    return _rows(db, sql, *args)[0][0]


def _seed(make_demo, db):
    make_demo.seed_demo_db(db)


def _ingest_drive(make_demo, out, which, db, tmp_path):
    return run_prowl("ingest", out / which, "--db", db, "--strict", "--json", cwd=tmp_path)


@pytest.fixture(scope="module")
def kismet(tmp_path_factory):
    """Drive 2 generated and strictly ingested once, with the API payloads its tests read."""
    tmp_path = tmp_path_factory.mktemp("kismet")
    make_demo = _load("make_demo_session")
    out = tmp_path / "out"
    make_demo.main([str(out)])
    db = tmp_path / "drive2.db"
    _seed(make_demo, db)
    res = _ingest_drive(make_demo, out, make_demo.DRIVE2_NAME, db, tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    with client_over(db, tmp_path / "client") as client:
        card = client.get("/sessions/1").json()["card"]
        rows = client.get("/sessions/1/networks?limit=100").json()["rows"]
        pqc = client.get("/sessions/1/pqc").json()
    return {
        "make_demo": make_demo,
        "demo_kismet": _load("demo_kismet"),
        "out": out,
        "res": res,
        "db": db,
        "tmp": tmp_path,
        "card": card,
        "rows": rows,
        "by_essid": {r["essid"]: r for r in rows if r["essid"]},
        "pqc": pqc,
    }


# --- the standalone writer ---------------------------------------------------------------


def test_demo_kismet_columns_match_conftest():
    dk = _load("demo_kismet")
    assert dk.DEVICE_COLUMNS == KISMET_V9_DEVICE_COLUMNS
    assert dk.PACKET_COLUMNS == KISMET_V9_PACKET_COLUMNS
    assert dk.ALERT_COLUMNS == KISMET_ALERT_COLUMNS


def test_demo_kismet_is_self_contained_and_copies_no_capture_constant():
    source = (REPO / "scripts" / "demo_kismet.py").read_text()
    assert "KISMET_SYNTH_T0" not in source
    assert str(KISMET_SYNTH_T0) not in source
    assert "conftest" not in source
    assert "SYNTHETIC_" not in source
    generator = (REPO / "scripts" / "make_demo_session.py").read_text()
    assert "KISMET_SYNTH_T0" not in generator and str(KISMET_SYNTH_T0) not in generator
    assert "conftest" not in generator


def test_demo_kismet_writer_leaves_no_sidecar_and_the_capture_opens_read_only(kismet, tmp_path):
    dk = kismet["demo_kismet"]
    folder = kismet["out"] / kismet["make_demo"].DRIVE2_NAME
    capture = next(folder.glob("*.kismet"))
    assert not list(folder.glob("*.kismet-*"))
    con = engine_kismet.open_readonly(capture)
    try:
        label, version, module = con.execute(
            "SELECT kismet_version, db_version, db_module FROM KISMET"
        ).fetchone()
    finally:
        con.close()
    assert (label, version, module) == ("Kismet 2025-09-R1", 9, "kismetlog")
    assert label == dk.VERSION_LABEL
    # Rewriting the same path replaces the file and still leaves nothing beside it.
    dk.write_capture(tmp_path / "again.kismet", devices=[], packets=[], alerts=[])
    assert [p.name for p in tmp_path.iterdir()] == ["again.kismet"]


def test_demo_kismet_drive_ingests_strict_through_the_kismet_collector(kismet):
    res = kismet["res"]
    assert res["returncode"] == 0, res["stderr"]
    assert res["stderr"] == "", res["stderr"]
    assert res["json"]["kismet"]["db_version"] == 9
    assert _one(kismet["db"], "SELECT count(*) FROM kismet_capture") == 1
    assert _one(kismet["db"], "SELECT count(*) FROM run WHERE is_stub = 0") == 1
    assert kismet["card"]["collector_kind"] == "kismet"


def test_demo_kismet_folder_holds_the_four_files_of_a_kismet_session(kismet):
    folder = kismet["out"] / kismet["make_demo"].DRIVE2_NAME
    suffixes = sorted(p.suffix for p in folder.iterdir())
    assert suffixes == [".gpsjson", ".kismet", ".meta", ".sha256"]


def test_demo_kismet_is_a_listed_child_of_the_generator_output(kismet):
    make_demo = kismet["make_demo"]
    assert make_demo.DRIVE2_NAME == "demo-harbor-loop-kismet"
    assert make_demo.DRIVE2_NAME in make_demo.OUTPUT_CHILDREN
    assert "demo_kismet.py" in make_demo.SOURCE_FILES
    assert {p.name for p in kismet["out"].iterdir()} == set(make_demo.OUTPUT_CHILDREN)


def test_demo_kismet_epochs_come_from_the_d686_date_not_a_test_constant(kismet):
    start = dt.datetime(2026, 9, 19, 13, 20, 0, tzinfo=dt.UTC)
    card = kismet["card"]
    assert card["start_utc"] == "2026-09-19T13:20:00Z"
    assert card["local_start"] == "2026-09-19T09:20:00"
    assert card["tz_offset_min"] == -240
    assert card["duration_s"] == 1200
    first = _one(kismet["db"], "SELECT min(first_seen_utc) FROM ap")
    last = _one(kismet["db"], "SELECT max(last_seen_utc) FROM ap")
    assert start.timestamp() <= first and last <= start.timestamp() + 1200


# --- drive 2's device-level D-686 figures (D-730), one test per figure -------------------

#: The twelve named networks as the spec draws them: (ESSID, channel, security class, best
#: power in dBm, PMF row). Keyed by the spec's id; addresses come from the generator.
NAMED = {
    "S1": ("PROWL-DEMO-Quay", 6, "wpa2", -48, "absent"),
    "S2": ("PROWL-DEMO-Pier", 11, "wpa2", -55, "capable"),
    "S3": ("PROWL-DEMO-Ferry", 1, "wpa2", -61, "absent"),
    "S4": ("PROWL-DEMO-Lantern", 36, "wpa3_transition", -52, "capable"),
    "S5": ("PROWL-DEMO-Mooring", 44, "wpa2", -67, "absent"),
    "S6": ("PROWL-DEMO-Staff", 149, "enterprise", -58, "required"),
    "S7": ("PROWL-DEMO-Guest", 6, "open", -72, "no_rsn_element"),
    "S8": ("PROWL-DEMO-Buoy", 11, "wpa3_transition", -63, "capable"),
    "S9": ("PROWL-DEMO-Anchor", 40, "wpa3", -57, "required"),
    "S10": ("PROWL-DEMO-Galley", 1, "open", -69, "no_rsn_element"),
    "N1": ("PROWL-DEMO-Shuttle", 11, "wpa2", -74, "absent"),
    "N2": ("PROWL-DEMO-Kiosk", 149, "wpa3", -50, "required"),
}


def _row(kismet, ident):
    return kismet["by_essid"][NAMED[ident][0]]


def _pmf(kismet):
    return {r["key"]: r for r in kismet["pqc"]["pmf"]["rows"]}


def test_harbor_drive2_forty_eight_networks_twelve_named_thirty_six_hidden(kismet):
    db = kismet["db"]
    assert _one(db, "SELECT count(*) FROM ap_session") == 48
    assert _one(db, "SELECT count(*) FROM ap_session WHERE essid <> ''") == 12
    assert _one(db, "SELECT count(*) FROM ap_session WHERE essid = '' AND hidden = 1") == 36
    assert kismet["card"]["aps"] == 48 and kismet["card"]["clients"] == 31
    assert _one(db, "SELECT count(*) FROM client_session") == 31


def test_harbor_drive2_security_totals(kismet):
    got = dict(_rows(kismet["db"], "SELECT security_class, count(*) FROM ap_session GROUP BY 1"))
    assert got == {
        "wpa2": 25,
        "wpa3_transition": 7,
        "enterprise": 4,
        "open": 6,
        "wpa3": 2,
        "wep": 1,
        "wpa": 1,
        "unknown": 2,
    }, got
    assert sum(got.values()) == 48


def test_harbor_drive2_named_channels_securities_and_s9_s8_amendments(kismet):
    for ident, (essid, channel, security, _power, _pmf_row) in NAMED.items():
        row = kismet["by_essid"][essid]
        assert (row["channel"], row["security_class"]) == (channel, security), ident
    assert _row(kismet, "S9")["security_class"] == "wpa3"
    assert _row(kismet, "S8")["security_class"] == "wpa3_transition"
    assert _row(kismet, "S8")["vendor"].startswith("Cisco")


def test_harbor_drive2_pmf_rows_are_code_true(kismet):
    rows = _pmf(kismet)
    counts = {k: rows[k]["count"] for k in rows}
    assert counts == {
        "required": 7,
        "capable": 10,
        "absent": 19,
        "malformed": 0,
        "undecoded": 0,
        "no_rsn_element": 10,
        "no_beacon": 2,
    }, counts
    assert kismet["pqc"]["pmf"]["rsn"] == 36
    assert kismet["pqc"]["pmf"]["source"] == "kismet_ssid_record"
    assert [rows[k]["pct_of_subset"] for k in ("required", "capable", "absent")] == [
        19.4,
        27.8,
        52.8,
    ]
    assert [rows[k]["pct_of_all"] for k in ("required", "no_rsn_element")] == [14.6, 20.8]


def test_harbor_drive2_each_named_network_reads_its_pmf_state(kismet):
    for ident, (_essid, _ch, _sec, _power, expected) in NAMED.items():
        pmf = _row(kismet, ident)["pmf"]
        if expected == "no_rsn_element":
            assert (pmf["state"], pmf["reason"]) == ("unknown", "no_rsn_element"), ident
        else:
            assert (pmf["state"], pmf["value"]) == ("value", expected), ident


def test_harbor_drive2_remainder_is_eleven_bridged_and_six_device(kismet):
    block = kismet["card"]["kismet"]
    assert block["remainder_total"] == 17
    assert {r["label"]: r["devices"] for r in block["remainder"]} == {"Bridged": 11, "Device": 6}
    assert block["aps_total"] == 48


def test_harbor_drive2_three_alerts_plus_two_system_at_the_d686_utc_times(kismet):
    alerts = kismet["card"]["kismet_alerts"]
    assert (alerts["state"], alerts["non_system"], alerts["system"]) == ("value", 3, 2)
    real = [a for a in alerts["items"] if a["alert_class"] != "SYSTEM"]
    clock = [
        (a["header"], a["alert_class"], dt.datetime.fromtimestamp(a["t"], dt.UTC).strftime("%H:%M:%S"))
        for a in real
    ]
    assert clock == [
        ("DEAUTHFLOOD", "DENIAL", "13:27:41"),
        ("BCASTDISCON", "DENIAL", "13:33:09"),
        ("APSPOOF", "SPOOF", "13:38:52"),
    ]


def test_harbor_drive2_restarts_are_not_captured_and_the_version_label_reads(kismet):
    card = kismet["card"]
    assert card["collector"] == "Kismet 2025-09-R1"
    assert card["collector_kind"] == "kismet"
    assert card["airodump_restarts"] is None
    assert kismet["res"]["json"]["kismet"]["kismet_version"] == "Kismet 2025-09-R1"


def test_harbor_drive2_n1_is_mobile_over_2400_m_and_s4_s8_are_not(kismet):
    n1 = _row(kismet, "N1")
    assert (n1["mobile"]["state"], n1["mobile"]["value"]) == ("value", True)
    # D-771 (N-01): just under 2,400 m, so the server's round-up reads 2.4 km, not 2.5 km.
    assert 2399.5 <= n1["span_m"]["value"] < 2400
    assert field_state.span_text(n1["span_m"]["value"]) == "2.4 km"
    for ident in ("S4", "S8"):
        row = _row(kismet, ident)
        assert (row["mobile"]["state"], row["mobile"]["value"]) == ("value", False), ident


def test_harbor_drive2_n1_has_two_clients_one_randomized_one_with_two_probes(kismet):
    make_demo = kismet["make_demo"]
    mac = make_demo.mac
    random_21, iana_22 = mac("random", 21), mac("iana", 22)
    with client_over(kismet["db"], kismet["tmp"] / "n1") as client:
        detail = client.get(f"/networks/{_row(kismet, 'N1')['bssid']}").json()
    clients = {c["mac"]: c for c in detail["observations"][0]["clients"]}
    assert set(clients) == {random_21, iana_22}
    assert clients[random_21]["randomized"] is True
    assert clients[iana_22]["randomized"] is False
    assert clients[iana_22]["probes"]["probes"] == 2
    assert clients[iana_22]["probes"]["essids"] is None  # redacted by default
    assert _one(
        kismet["db"], "SELECT count(*) FROM client_session WHERE assoc_bssid = ?", _row(kismet, "N1")["bssid"]
    ) == 2


def test_harbor_drive2_best_power(kismet):
    for ident, (_e, _c, _s, power, _p) in NAMED.items():
        assert _row(kismet, ident)["best_power"] == power, ident
    mac = kismet["make_demo"].mac
    client_power = dict(_rows(kismet["db"], "SELECT mac, best_power FROM client_session"))
    assert client_power[mac("random", 21)] == -71
    assert client_power[mac("iana", 22)] == -76


def test_harbor_drive2_f0_power_is_not_recorded(kismet):
    mac = kismet["make_demo"].mac
    f0 = mac("cisco", 15)
    assert _one(kismet["db"], "SELECT best_power FROM ap_session WHERE bssid = ?", f0) is None
    row = next(r for r in kismet["rows"] if r["bssid"] == f0)
    assert row["best_power"] is None and row["essid"] == "" and row["hidden"] is True
    assert (row["channel"], row["security_class"]) == (6, "wpa2")
    assert _one(kismet["db"], "SELECT count(*) FROM ap_session WHERE best_power IS NULL") == 1


def test_harbor_drive2_n1_security_string(kismet):
    with client_over(kismet["db"], kismet["tmp"] / "str") as client:
        detail = client.get(f"/networks/{_row(kismet, 'N1')['bssid']}").json()
    assert detail["observations"][0]["pqc"]["privacy_raw"] == "WPA2 PSK AES-CCMP"
    assert _row(kismet, "N1")["pqc"]["privacy_raw"] == "WPA2 PSK AES-CCMP"


def test_harbor_drive2_nineteen_networks_on_5ghz(kismet):
    assert kismet["card"]["aps_5ghz"] == 19
    named = [i for i, v in NAMED.items() if v[1] >= 36]
    assert len(named) == 5


def test_harbor_drive2_thirty_three_networks_carry_a_native_peak(kismet):
    db = kismet["db"]
    assert _one(db, "SELECT count(*) FROM ap_session WHERE est_method = 'native_peak'") == 33
    native_named = [i for i in NAMED if _row(kismet, i)["est_method"] == "native_peak"]
    assert len(native_named) == 10 and "S5" not in native_named and "S7" not in native_named


def test_harbor_drive2_posture_card_4_tkip_and_wep(kismet):
    rows = {r["key"]: r["count"] for r in kismet["pqc"]["legacy_ciphers"]["rows"]}
    assert rows == {
        "tkip_any": 3,
        "tkip_only": 1,
        "tkip_beside": 2,
        "tkip_group_only": 0,
        "wep": 1,
    }, rows
    assert rows["tkip_any"] == rows["tkip_only"] + rows["tkip_beside"]
    pct = {r["key"]: r["pct"] for r in kismet["pqc"]["legacy_ciphers"]["rows"]}
    assert pct["tkip_any"] == 6.2  # 3 of 48 rounds half to even


def test_harbor_drive2_posture_card_5_broken_causes(kismet):
    broken = kismet["pqc"]["broken"]
    got = {r["key"]: r["count"] for r in broken["rows"]}
    assert got == {"open": 6, "wep": 1, "tkip_only": 1, "wpa_no_cipher": 0}, got
    assert broken["total"] == 8 == sum(got.values())


def test_harbor_drive2_posture_card_6_vulnerable_vendors(kismet):
    vendors = kismet["pqc"]["vendors"]
    assert vendors["total"] == 13
    named = {v["manufacturer"][:5]: (v["count"], v["pct"]) for v in vendors["named"]}
    assert named == {"Cisco": (7, 53.8), "ICANN": (6, 46.2)}
    assert vendors["locally_administered"]["count"] == 0
    assert vendors["unknown_vendor"]["count"] == 0
    unnamed = [r for r in kismet["rows"] if r["essid"] == "" and r["pqc"]["bucket"] == "quantum_vulnerable"]
    split = {}
    for r in unnamed:
        split[r["vendor"][:5]] = split.get(r["vendor"][:5], 0) + 1
    assert split == {"Cisco": 3, "ICANN": 5}, split


def test_harbor_drive2_integrity_is_two_of_two(kismet):
    integ = kismet["card"]["integrity"]
    assert integ["verified"] == 2 and integ["verifiable"] == 2


def test_harbor_drive2_arithmetic_identities(kismet):
    security = dict(_rows(kismet["db"], "SELECT security_class, count(*) FROM ap_session GROUP BY 1"))
    assert sum(security.values()) == 48
    rsn = security["wpa2"] + security["wpa3"] + security["wpa3_transition"] + security["enterprise"]
    assert rsn == 38 == 25 + 2 + 7 + 4
    pmf = _pmf(kismet)
    denominator = kismet["pqc"]["pmf"]["rsn"]
    assert denominator == rsn - pmf["no_beacon"]["count"] == 36
    assert pmf["required"]["count"] + pmf["capable"]["count"] + pmf["absent"]["count"] == 36
    assert sum(r["count"] for r in pmf.values()) == 48 == 36 + 10 + 2
    assert 11 + 6 == kismet["card"]["kismet"]["remainder_total"] == 17
    assert 9 + 31 - 4 == 36
    block = kismet["card"]["kismet"]
    assert block["aps_total"] + 0 == 48 and block["logged_packets"] > 0


# --- the two drives together -------------------------------------------------------------


def test_harbor_unique_clients_across_drives(tmp_path):
    make_demo = _load("make_demo_session")
    out = tmp_path / "out"
    make_demo.main([str(out)])
    db = tmp_path / "both.db"
    _seed(make_demo, db)
    for which in (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME):
        res = _ingest_drive(make_demo, out, which, db, tmp_path)
        assert res["returncode"] == 0, res["stderr"]
    with client_over(db, tmp_path / "client") as client:
        summary = client.get("/summary").json()
        cards = [client.get(f"/sessions/{i}").json()["card"] for i in (1, 2)]
    assert summary["clients"] == 36
    assert [c["clients"] for c in cards] == [9, 31]
    shared = {
        r[0]
        for r in _rows(
            db,
            "SELECT a.mac FROM client_session a JOIN client_session b ON a.mac = b.mac"
            " WHERE a.session_id = 1 AND b.session_id = 2",
        )
    }
    assert len(shared) == 4
    mac = make_demo.mac
    # The four are drive 1 stations re-heard (OQ-29-PL03), never N1's two clients.
    expected = {
        mac(make_demo.DRIVE1_CLIENTS[i][0], make_demo.DRIVE1_CLIENTS[i][1])
        for i in make_demo.DRIVE2_SHARED_CLIENTS
    }
    assert shared == expected
    assert mac("random", 21) not in shared and mac("iana", 22) not in shared
    assert _one(db, "SELECT count(*) FROM client_session WHERE session_id = 1 AND mac = ?", mac("random", 21)) == 0
    assert _one(db, "SELECT count(*) FROM client_session WHERE session_id = 1 AND mac = ?", mac("iana", 22)) == 0
    # Drive 1 reads the same as before: its nine stations and their powers.
    assert _one(db, "SELECT count(*) FROM client_session WHERE session_id = 1") == 9


def test_harbor_drive2_meta_carries_a_band_setting_so_the_channel_caution_is_gone(tmp_path):
    # D-771 (N-05): drive 2's meta writes band=abg beside the channel list, so derive_setup takes
    # bands_source "band" with the same 2.4 and 5 GHz set; the collector caution stays.
    make_demo = _load("make_demo_session")
    out = tmp_path / "out"
    make_demo.main([str(out)])
    db = tmp_path / "both.db"
    _seed(make_demo, db)
    for which in (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME):
        res = _ingest_drive(make_demo, out, which, db, tmp_path)
        assert res["returncode"] == 0, res["stderr"]
    assert _rows(db, "SELECT bands_source, capture_bands FROM session_setup WHERE session_id = 2") == [
        ("band", "2.4,5")
    ]
    with client_over(db, tmp_path / "client") as client:
        keys = [c["session_key"] for c in client.get("/sessions").json()]
        scope = json.dumps({"kind": "sessions", "sessions": sorted(keys)})
        page = client.get("/compare/networks", params={"scope": scope, "limit": 5}).json()
    kinds = [w["kind"] for w in page["comparability"]]
    assert "bands_from_channels" not in kinds
    assert "collector_differs" in kinds


# --- drive 2's position-level figures (D-730, D-764, D-765, D-766) ------------------------
# A Kismet drive has native positions only: 33 networks carry a peak, 15 are heard but never
# placed, and the track exists for the cross-check and the route. Every figure is read from
# the database the strict ingest wrote.


def _fix_times(db):
    return [r[0] for r in _rows(db, "SELECT t_utc FROM gps_fix WHERE session_id = 1 ORDER BY t_utc")]


def _specs(kismet):
    return {s["id"]: s for s in kismet["demo_kismet"].ap_specs()}


def _bssid(kismet, spec):
    return kismet["make_demo"].mac(spec["family"], spec["index"])


def test_harbor_drive2_track_has_1176_fixes_and_one_gap(kismet):
    card = kismet["card"]
    assert card["gps_fixes"] == 1176 == len(_fix_times(kismet["db"]))
    assert card["gps_gaps"] == 1
    assert card["has_track"] is True


def test_harbor_drive2_the_one_gap_is_longer_than_sixty_seconds(kismet):
    from backend import crosscheck

    times = _fix_times(kismet["db"])
    gaps = [b - a for a, b in itertools.pairwise(times) if b - a > 3]
    assert len(gaps) == 1
    assert gaps[0] > 2 * crosscheck.WINDOW_S


def test_harbor_drive2_track_adds_short_2hz_stretches_and_stays_inside_the_capture(kismet):
    start = dt.datetime(2026, 9, 19, 13, 20, 0, tzinfo=dt.UTC).timestamp()
    times = _fix_times(kismet["db"])
    assert start <= times[0] and times[-1] <= start + 1200
    halves = [t for t in times if t != int(t)]
    assert len(halves) == 72
    steps = {round(b - a, 1) for a, b in itertools.pairwise(times) if b - a <= 3}
    assert steps == {0.5, 1.0}


def test_harbor_drive2_distance_still_reads_twelve_km(kismet):
    card = kismet["card"]
    assert round(card["distance_driven_m"] / 1000, 1) == 12.0
    assert card["duration_s"] == 1200


def test_harbor_drive2_located_33_of_48_all_native_and_15_not_located(kismet):
    db = kismet["db"]
    method = dict(_rows(db, "SELECT coalesce(est_method, 'none'), count(*) FROM ap_session GROUP BY 1"))
    assert method == {"native_peak": 33, "none": 15}, method
    block = kismet["card"]["kismet"]
    assert (block["aps_located"], block["aps_total"]) == (33, 48)
    assert round(100 * block["aps_located"] / block["aps_total"], 1) == 68.8
    # located = track + interpolated + native, networks = located + not located
    assert 33 == 0 + 0 + 33 and 48 == 33 + 15
    assert _one(db, "SELECT count(*) FROM ap_session WHERE est_method IN ('strongest_sighting', 'strongest_interp')") == 0


def test_harbor_drive2_the_twelve_moved_networks_are_heard_but_never_placed(kismet):
    specs = kismet["demo_kismet"].ap_specs()
    unplaced = [s for s in specs if s["tier"] != "native"]
    assert len(unplaced) == 15
    for spec in unplaced:
        bssid = _bssid(kismet, spec)
        row = next(r for r in kismet["rows"] if r["bssid"] == bssid)
        assert row["est_method"] is None and row["est_lat"] is None, spec["id"]
        assert row["channel"] == spec["channel"] and row["security_class"] in {
            "wpa2", "wpa3_transition", "enterprise", "open", "wep", "wpa", "unknown",
        }
    ids = {s["id"] for s in unplaced}
    assert {"S5", "S7", "F0"} <= ids
    for ident in ("S5", "S7"):
        assert _row(kismet, ident)["est_method"] is None


def test_harbor_drive2_three_original_unlocated_networks_are_wpa2_open_and_unknown(kismet):
    dk, mac = kismet["demo_kismet"], kismet["make_demo"].mac
    classes = sorted(
        next(r for r in kismet["rows"] if r["bssid"] == mac(f, i))["security_class"]
        for f, i in dk.UNNAMED_NOT_LOCATED
    )
    assert classes == ["open", "unknown", "wpa2"]


def test_harbor_drive2_packets_18420_of_which_13854_are_located_native_and_4566_are_not(kismet):
    block = kismet["res"]["json"]["kismet"]
    assert block["packets"] == 18_420
    assert block["sightings"] == 13_854
    assert block["packets_no_position"] == 4_566
    assert 13_854 + 4_566 == 18_420
    assert block["packets_no_device"] == 0 and block["packets_zero_mac"] == 0
    assert block["sightings_unlocated_devices"] == 0
    assert kismet["card"]["kismet"]["logged_packets"] == 13_854


def test_harbor_drive2_every_logged_packet_is_native_so_the_card_reads_100_percent(kismet):
    pos = kismet["card"]["positioning"]
    assert (pos["track"], pos["interp"], pos["native"]) == (0, 0, 13_854)
    assert pos["sightings"] == pos["located"] == 13_854
    assert pos["percent_located"] == 100.0 and pos["pct_native"] == 100.0


def test_harbor_drive2_cross_check_population_is_48_with_31_tested_and_two_untested(kismet):
    ap = kismet["card"]["position_check"]["ap"]
    assert ap["population"] == 48
    assert (ap["tested"], ap["no_fix"], ap["no_track_near"], ap["outside_track_window"]) == (31, 15, 1, 1)
    assert ap["no_fix_time"] == ap["no_route"] == 0
    assert ap["tested"] + ap["no_track_near"] + ap["outside_track_window"] == 33
    assert 33 + ap["no_fix"] == ap["population"]


def test_harbor_drive2_the_two_untested_are_the_gap_peak_and_the_early_peak(kismet):
    specs = kismet["demo_kismet"].ap_specs()
    by_role = {s["role"]: s for s in specs if s["role"]}
    status = dict(_rows(kismet["db"], "SELECT mac, status FROM position_check"))
    assert status[_bssid(kismet, by_role["gap"])] == "no_track_near"
    assert status[_bssid(kismet, by_role["early"])] == "outside_track_window"
    untested = [m for m, s in status.items() if s in ("no_track_near", "outside_track_window")]
    assert len(untested) == 2


def test_harbor_drive2_posture_card_8_kansas_33_not_located_15(kismet):
    rows = {r["key"]: (r["count"], r["pct"]) for r in kismet["pqc"]["states"]["rows"]}
    assert rows["state"] == (33, 68.8)
    assert rows["never_sighted"] == (15, 31.2)  # 15 of 48 rounds half to even
    assert sum(c for c, _ in rows.values()) == 48
    assert kismet["pqc"]["states"]["rows"][0]["code"] == "KS"


# --- drive 2's cross-check residuals, timing and radii (D-730) ---------------------------
# The thresholds are read from the shipped module, never restated. A displayed figure is the
# module's own rounding (the card shows a residual rounded up, so 2.98 m reads 3 m).


def _shown(metres):
    import math

    return math.ceil(metres - 1e-9)


def _check_rows(db):
    return _rows(
        db,
        "SELECT mac, status, residual_m, offset_s, track_speed_ms FROM position_check"
        " WHERE subject_kind = 'ap'",
    )


def test_harbor_drive2_residual_p50_3_p95_8_max_14(kismet):
    ap = kismet["card"]["position_check"]["ap"]
    assert _shown(ap["residual_p50_m"]) == 3
    assert _shown(ap["residual_p95_m"]) == 8
    assert _shown(ap["residual_max_m"]) == 14


def test_harbor_drive2_verdict_is_partly_agrees(kismet):
    from backend import crosscheck

    pc = kismet["card"]["position_check"]
    assert pc["verdict"] == "partly"
    p95 = pc["ap"]["residual_p95_m"]
    assert crosscheck.AGREES_P95_M < p95 <= crosscheck.PARTLY_P95_M
    assert pc["ap"]["tested"] >= crosscheck.MIN_TESTED


def test_harbor_drive2_one_outlier_and_it_is_s9(kismet):
    from backend import crosscheck

    beyond = [r for r in _check_rows(kismet["db"]) if r[2] is not None and r[2] > crosscheck.OUTLIER_M]
    assert [r[0] for r in beyond] == [_row(kismet, "S9")["bssid"]]
    assert _shown(beyond[0][2]) == 14


def test_harbor_drive2_the_outlier_draws_a_connector_on_the_map(kismet):
    with client_over(kismet["db"], kismet["tmp"] / "map") as client:
        data = client.get("/sessions/1/map").json()
    assert data["position_outlier_count"] == 1
    assert len(data["position_outliers"]) == 1
    assert _shown(data["position_outliers"][0]["residual_m"]) == 14


def test_harbor_drive2_native_radii_are_the_spec_list(kismet):
    expected = {"S1": 3, "S2": 3, "S3": 5, "S4": 2, "S6": 6, "S8": 4, "S9": 14, "S10": 3, "N1": 4, "N2": 1}
    got = {i: _shown(_row(kismet, i)["err_m"]) for i in expected}
    assert got == expected, got
    assert _row(kismet, "N2")["err_m"] == 1.0  # the floor


def test_harbor_drive2_no_other_tested_residual_is_over_the_outlier_line(kismet):
    from backend import crosscheck

    tested = [r[2] for r in _check_rows(kismet["db"]) if r[1] == "tested"]
    assert len(tested) == 31
    assert sum(1 for r in tested if r > crosscheck.OUTLIER_M) == 1


def test_harbor_drive2_timing_24_moving_5_no_speed_2_slow(kismet):
    from backend import crosscheck

    ap = kismet["card"]["position_check"]["ap"]
    assert (ap["offset_n"], ap["offset_no_speed"]) == (24, 5)
    slow = ap["tested"] - ap["offset_n"] - ap["offset_no_speed"]
    assert slow == 2 and 24 + 5 + 2 == ap["tested"] == 31
    speeds = [r[4] for r in _check_rows(kismet["db"]) if r[1] == "tested"]
    assert sum(1 for s in speeds if s is None) == 5
    assert sum(1 for s in speeds if s is not None and s <= crosscheck.SPEED_FLOOR_MS) == 2
    assert sum(1 for s in speeds if s is not None and s > crosscheck.SPEED_FLOOR_MS) == 24


def test_harbor_drive2_kismet_timestamps_match_the_track_recorder_within_one_second(kismet):
    ap = kismet["card"]["position_check"]["ap"]
    assert -0.5 < ap["offset_p50_s"] < 0.5
    assert ap["offset_too_large"] is False
    offsets = [r[3] for r in _check_rows(kismet["db"]) if r[1] == "tested"]
    assert all(abs(o) < 1 for o in offsets)


def _query_rows(kismet):
    q = {
        "v": 1,
        "match": "all",
        "groups": [
            {
                "match": "all",
                "conditions": [
                    {"field": "security", "op": "is", "value": "wpa3_transition"},
                    {"field": "ssid", "op": "is_empty"},
                ],
            }
        ],
    }
    with client_over(kismet["db"], kismet["tmp"] / "query") as client:
        res = client.get("/query", params={"q": json.dumps(q), "limit": 50})
    assert res.status_code == 200
    rows = [r for r in res.json()["rows"] if r["session_key"].startswith("demo-harbor-loop-kismet")]
    return sorted(rows, key=lambda r: -r["best_power"])


def test_harbor_drive2_query_builder_five_unnamed_wpa3_transition_rows(kismet):
    rows = _query_rows(kismet)
    assert [(r["best_power"], r["channel"]) for r in rows] == [
        (-56, 149),
        (-61, 6),
        (-66, 44),
        (-71, 1),
        (-79, 36),
    ]
    for r in rows:
        assert r["hidden"] is True
        assert (r["pmf"]["state"], r["pmf"]["value"]) == ("value", "capable")


def test_harbor_drive2_query_rows_1_2_5_are_native_3_5_7_and_rows_3_4_are_not_located(kismet):
    rows = _query_rows(kismet)
    native = [r for r in rows if r["est_method"] == "native_peak"]
    assert [_shown(r["err_m"]) for r in native] == [3, 5, 7]
    assert [r["best_power"] for r in native] == [-56, -61, -79]
    for r in (rows[2], rows[3]):
        assert r["est_method"] is None and r["err_m"] is None
        assert r["err_basis"]["state"] == "na"
        # D-766: no location was recorded, so Mobile is unknown (code-true), never invented
        assert (r["mobile"]["state"], r["mobile"]["reason"]) == ("unknown", "no_location")
    for r in native:
        assert (r["mobile"]["state"], r["mobile"]["value"]) == ("value", False)


# --- both drives together: the comparison, the summary row and the clients ----------------


@pytest.fixture(scope="module")
def paired(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("paired")
    make_demo = _load("make_demo_session")
    out = tmp_path / "out"
    make_demo.main([str(out)])
    db = out / make_demo.PAIRED_DB  # the generator's own seeded paired database (D-731)
    for which in (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME):
        res = _ingest_drive(make_demo, out, which, db, tmp_path)
        assert res["returncode"] == 0, res["stderr"]
    with client_over(db, tmp_path / "client") as client:
        keys = [s["session_key"] for s in client.get("/sessions").json()]
        scope = json.dumps({"kind": "sessions", "sessions": keys})
        compare = client.get(
            "/compare/networks", params={"scope": scope, "baseline": keys[0], "limit": 200}
        ).json()
        summary = client.get("/summary").json()
    return {"db": db, "keys": keys, "compare": compare, "summary": summary, "make_demo": make_demo}


def test_harbor_comparison_headline_is_code_true_with_f0_and_s5_persisting(paired):
    c = paired["compare"]
    head = c["headline"]
    assert c["total"] == 47
    assert head["persisting"]["count"] == 8 and head["persisting"]["of"] == 11
    assert (head["changed"]["count"], head["changed"]["downgrades"]) == (2, 1)
    assert head["gone"]["count"] == 1 and head["not_re_surveyed"]["count"] == 0
    assert (head["new"]["count"], head["first_observed"]["count"]) == (24, 12)
    assert head["new"]["of"] == head["first_observed"]["of"] == 36
    assert head["union"]["count"] == 50 and head["randomized"]["count"] == 3
    assert head["security_explained"]["count"] == 1
    assert head["security_explained"]["by_category"]["kismet_sae_only"] == 1


def test_harbor_comparison_identities(paired):
    head = paired["compare"]["headline"]
    persisting, changed = head["persisting"]["count"], head["changed"]["count"]
    gone, lost = head["gone"]["count"], head["not_re_surveyed"]["count"]
    assert 11 == persisting + changed + gone + lost
    assert 36 == head["new"]["count"] + head["first_observed"]["count"]
    assert 50 == 11 + 36 + head["randomized"]["count"]
    assert paired["compare"]["total"] == 50 - head["randomized"]["count"]


def test_harbor_comparison_f0_and_s5_persist_though_unplaced_in_drive_2(paired):
    mac = paired["make_demo"].mac
    rows = {r["bssid"]: r for r in paired["compare"]["rows"]}
    f0, s5 = mac("cisco", 15), mac("cisco", 5)
    assert rows[f0]["status"] == "persisting" and rows[s5]["status"] == "persisting"


def test_harbor_summary_row_gps_coverage_over_16038_sightings(paired):
    s = paired["summary"]
    assert s["sightings"] == 16_038 == 2_184 + 13_854
    assert (s["track"], s["interp"], s["native"]) == (1_968, 83, 13_854)
    located = s["track"] + s["interp"] + s["native"]
    assert located == 15_905
    assert s["gps_coverage"] == 99.2
    assert (s["pct_track"], s["pct_interp"], s["pct_native"]) == (12.3, 0.5, 86.4)
    assert s["clients"] == 36 and s["aps"] == 50


# --- 29-REVIEW IN-02: the publish-standard guards survive ``python -O`` -------------------


def _guard_asserts(source, guards):
    """``{guard: (asserts, SystemExit raises)}`` for each named function, nested ones too."""
    import ast

    found = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name in guards:
            asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(node))
            raises = sum(
                isinstance(n, ast.Raise)
                and isinstance(n.exc, ast.Call)
                and getattr(n.exc.func, "id", None) == "SystemExit"
                for n in ast.walk(node)
            )
            found[node.name] = (asserts, raises)
    return found


def test_the_address_and_sidecar_guards_raise_rather_than_assert():
    """``python -O`` strips ``assert``; these two guards hold the D-699 publish standard."""
    source = (REPO / "scripts" / "demo_kismet.py").read_text()
    assert _guard_asserts(source, {"claim", "write_capture"}) == {
        "claim": (0, 1),
        "write_capture": (0, 1),
    }
    # Planted control: an assert-only guard is reported through the same helper.
    planted = "def claim(t):\n    assert t, 'dup'\n"
    assert _guard_asserts(planted, {"claim"}) == {"claim": (1, 0)}
