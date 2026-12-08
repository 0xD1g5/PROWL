"""Plan 23-03: census half of KIS-10 and the D-568 speed census over engine/kismet.py.

Plan 23-10 appends the behavioural half.
"""

import ast
import dataclasses
import json
import pathlib
import re
import sqlite3

import engine.kismet as K
from backend import query
from backend.capture_text import escape_capture
from tests import codescan
from tests.conftest import (
    KISMET_SYNTH_T0,
    build_client,
    build_kismet_capture,
    build_kismet_capture_folder,
    client_over,
    kismet_device,
    kismet_mac,
    kismet_packet,
    run_prowl,
)

# Invented fix shared by the synthetic devices.
SYNTH_LAT = 40.0
SYNTH_LON = -75.0
PATH = codescan.REPO / "engine" / "kismet.py"

# Plain words, not secrets: the key families the extractor must never name.
FORBIDDEN = (
    "base" + ".manuf",
    "hand" + "shake",
    "eap" + "ol",
    "non" + "ce",
    "pmk" + "id",
    "kismet.alert." + "text",  # D-615: the alert text embeds full MACs
)


def _string_constants():
    tree = ast.parse(PATH.read_text(encoding="utf-8"))
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def test_no_forbidden_json_key_literal():
    consts = _string_constants()
    assert consts, "no string literal found: the census is vacuous"
    for text in consts:
        low = text.lower()
        for word in FORBIDDEN:
            assert word not in low, f"forbidden key family {word!r} in {text[:60]!r}"


def test_packets_select_names_its_columns():
    lits = [
        t
        for _, t in codescan.sql_literals(PATH)
        if re.search(r"\bFROM\s+packets\b", t, re.IGNORECASE)
    ]
    assert lits, "no packets SQL literal found: the census is vacuous"
    for text in lits:
        m = re.match(
            r"\s*SELECT\s+(.*?)\s+FROM\s+packets\b", text, re.IGNORECASE | re.DOTALL
        )
        assert m, f"packets literal is not a plain SELECT: {text!r}"
        cols = [c.strip() for c in m.group(1).split(",")]
        assert cols and "*" not in m.group(1)
        assert set(cols) <= set(K.REQUIRED_PACKET_COLUMNS), cols
        assert not re.search(r"\bspeed\b", text, re.IGNORECASE)


def test_no_select_star_on_capture_tables():
    lits = codescan.sql_literals(PATH)
    assert lits, "no SQL literal found: the census is vacuous"
    for _, text in lits:
        assert not re.search(r"SELECT\s+\*", text, re.IGNORECASE), text


def test_no_speed_write():
    lits = codescan.sql_literals(PATH)
    assert lits, "no SQL literal found: the census is vacuous"
    for _, text in lits:
        if re.match(r"\s*(INSERT|UPDATE)\b", text, re.IGNORECASE):
            assert not re.search(r"\bspeed(_ms)?\b", text, re.IGNORECASE), text
    assert codescan.count_code_occurrences(PATH, "KMH_PER_MS =") == 1


def test_extractor_returns_only_allowlisted_keys(tmp_path):
    t = KISMET_SYNTH_T0
    dev = kismet_device(
        kismet_mac(1),
        "Wi-Fi AP",
        first_time=t,
        last_time=t,
        peak=(SYNTH_LAT, SYNTH_LON, 3, t),
        manuf="PlantedVendorXyz",
        handshake=True,
        ssid_records=[{"kind": "advertised", "ssid": "Net", "last_time": t}],
    )
    pkt = kismet_packet(kismet_mac(1), t, lat=SYNTH_LAT, lon=SYNTH_LON)
    p = build_kismet_capture(tmp_path / "g.kismet", devices=[dev], packets=[pkt])
    cap = K.read_capture(p)
    assert cap.devices
    for rec in cap.devices:
        assert set(rec) <= K.EXTRACTED_KEYS
    dumped = json.dumps(dataclasses.asdict(cap), default=str)
    for marker in (
        "PlantedVendorXyz",
        "PLANTED-HANDSHAKE",
        "PLANTED-ANONCE",
        "PLANTED-NONCE",
        "PLANTED-EAPOL",
        "PLANTED-PMKID",
        b"PLANTED-EAPOL-BYTES".decode(),
    ):
        assert marker not in dumped, marker


# --- 23-10 behavioural half ------------------------------------------------------
# KIS-10 on rows that came through the shipped routes. Hostile text is built with
# chr() so no raw control codepoint is typed in this file. No MAC literal is written:
# addresses are selected from the data at run time.

ESC = chr(0x1B)
RLO = chr(0x202E)
HOSTILE_TYPE = "Wi-Fi " + ESC + "[31m" + RLO + "X"
PLANTED_MARKERS = (
    "PlantedVendorString",
    "PLANTED-HANDSHAKE",
    "PLANTED-ANONCE",
    "PLANTED-NONCE",
    "PLANTED-EAPOL",
    "PLANTED-PMKID",
)


def _all_networks_q():
    cond = {"field": "band", "op": "any_of", "value": list(query.BANDS)}
    return json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [cond]}]}
    )


def test_compare_export_reads_no_probe_accessor():
    src = (codescan.REPO / "backend" / "compare_export.py").read_text(encoding="utf-8")
    assert "write_csv" in src, "the census did not find the module it means to scan"
    code = "\n".join(
        n.id if isinstance(n, ast.Name) else n.attr
        for n in ast.walk(ast.parse(src))
        if isinstance(n, (ast.Name, ast.Attribute))
    )
    for token in ("probe", "client_session"):
        assert token not in code.lower(), f"compare_export references {token}"
    sql = [t for _, t in codescan.sql_literals(codescan.REPO / "backend" / "compare_export.py")]
    assert not [t for t in sql if "probe" in t.lower()]


def _hostile_folder(dest):
    t = KISMET_SYNTH_T0
    ap = kismet_device(
        kismet_mac(1),
        "Wi-Fi AP",
        first_time=t,
        last_time=t + 10,
        peak=(SYNTH_LAT, SYNTH_LON, 3, t),
        base_crypt="WPA2-PSK AES-CCMP",
        ssid_records=[
            {
                "kind": "advertised",
                "ssid": "Net",
                "crypt_bitfield": 1 << 22,
                "crypt_string": "WPA2-PSK AES-CCMP",
                "last_time": t,
            }
        ],
    )
    odd = kismet_device(kismet_mac(2), HOSTILE_TYPE, first_time=t, last_time=t + 10)
    pkt = kismet_packet(kismet_mac(1), t, lat=SYNTH_LAT, lon=SYNTH_LON)
    return build_kismet_capture_folder(dest, "hos", devices=[ap, odd], packets=[pkt])


def test_hostile_type_label_is_escaped_everywhere(tmp_path):
    escaped = escape_capture(HOSTILE_TYPE)
    assert escaped != HOSTILE_TYPE and ESC not in escaped and RLO not in escaped
    folder = _hostile_folder(tmp_path / "f")

    human = run_prowl("ingest", folder, "--db", tmp_path / "h.db", cwd=tmp_path, timeout=120)
    assert human["returncode"] == 0, human["stderr"]
    shown = human["stdout"] + human["stderr"]
    assert ESC not in shown and RLO not in shown
    assert escaped in shown

    js = run_prowl("ingest", folder, "--db", tmp_path / "j.db", "--json", cwd=tmp_path, timeout=120)
    assert js["returncode"] == 0, js["stderr"]
    assert ESC not in js["stdout"] + js["stderr"] and RLO not in js["stdout"] + js["stderr"]
    payload = js["json"]
    assert escaped in [r["kismet_type"] for r in payload["kismet"]["types"]]
    # D-567: the warning names the type; on the CLI it is a stderr line
    for text in (human["stdout"] + human["stderr"], js["stderr"]):
        warned = [x for x in text.splitlines() if "were not ingested" in x]
        assert warned and all(escaped in x for x in warned)

    with build_client(tmp_path / "srv") as client:
        root = pathlib.Path(client.app.state.capture_root)
        served = _hostile_folder(root / "hos")
        response = client.post("/ingest", data={"name": "hos", "folder": str(served)})
        assert response.status_code == 200, response.text
        assert ESC not in response.text and RLO not in response.text
        body = response.json()
        assert escaped in [r["kismet_type"] for r in body["kismet"]["types"]]
        assert any(escaped in w for w in body["warnings"])


def _planted_folder(dest):
    t = KISMET_SYNTH_T0
    ap = kismet_device(
        kismet_mac(1),
        "Wi-Fi AP",
        first_time=t,
        last_time=t + 10,
        peak=(SYNTH_LAT, SYNTH_LON, 3, t),
        handshake=True,
        base_crypt="WPA2-PSK AES-CCMP",
        ssid_records=[
            {
                "kind": "advertised",
                "ssid": "Net",
                "crypt_bitfield": 1 << 22,
                "crypt_string": "WPA2-PSK AES-CCMP",
                "last_time": t,
            }
        ],
    )
    client = kismet_device(
        kismet_mac(3),
        "Wi-Fi Client",
        first_time=t,
        last_time=t + 10,
        peak=(SYNTH_LAT, SYNTH_LON, 3, t),
        handshake=True,
        last_bssid=kismet_mac(1),
        probes=("ProbeOne",),
    )
    packets = [
        kismet_packet(kismet_mac(1), t, lat=SYNTH_LAT, lon=SYNTH_LON),
        kismet_packet(kismet_mac(3), t + 1, lat=SYNTH_LAT, lon=SYNTH_LON),
    ]
    return build_kismet_capture_folder(dest, "hs", devices=[ap, client], packets=packets)


def test_no_handshake_material_anywhere(tmp_path):
    folder = _planted_folder(tmp_path / "f")
    db = tmp_path / "p.db"
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT count(*) FROM ap").fetchone()[0] >= 1
        dump = "\n".join(con.iterdump())
    finally:
        con.close()
    assert dump and res["stdout"], "a haystack is empty: the absence check is vacuous"
    haystacks = [dump, res["stdout"], res["stderr"]]
    with client_over(db, tmp_path) as client:
        haystacks.append(client.get("/query/export", params={"q": _all_networks_q()}).text)
    planted_bytes = b"PLANTED-EAPOL-BYTES"
    for hay in haystacks:
        assert isinstance(hay, str)
        for marker in (*PLANTED_MARKERS, planted_bytes.decode(), planted_bytes.hex().upper()):
            assert marker not in hay
            assert marker.lower() not in hay.lower()
