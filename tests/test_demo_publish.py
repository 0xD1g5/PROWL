"""The publish-standard scan of the demo generator's output (D-699, D-723).

Phase 30 copies the generator into a fresh public tree. This scan proves, on the real
output of a real run, that nothing capture-derived or personal is in it. It reads every
output byte (both drives, the broken drive, the ``.kismet`` SQLite file, both seeded
databases after ingest) and applies these arms:

* **MAC arm.** Every MAC-shaped value (colon, dash or bare hex) belongs to one of the
  generator's ``FAMILIES`` patterns: the family's five prefix octets plus one synthetic low
  octet. The ``cisco`` family is the real Cisco OUI with invented low octets; it is the one
  allowed real-OUI exception (D-723) so offline vendor lookup is demonstrated. Phase 30
  adds only the publish-only scans on top of this one.
* **ESSID arm.** Every ESSID in the ingested databases (access points and client probes)
  is in the generator's invented list, or is the empty hidden SSID. A raw half reads the
  drive folders themselves, which are what Phase 30 publishes: the airodump CSV's ESSID
  and Probed ESSIDs, the log CSV, IE 0 of every ``.cap`` management frame, the ``.kismet``
  device, alert and packet data, and the netxml. It covers what the engine never ingests,
  such as the stub increment (29-REVIEW WR-04).
* **Coordinate arm.** Every latitude and longitude (gpsjson, the ``.kismet`` JSON and
  columns, the databases' position columns) lies inside the loop's bounding box around
  ORIGIN plus a stated margin. A NULL coordinate is not a coordinate: it is not checked
  and it is not counted as inside the box (the Kismet packets with no position are stored
  that way).
* **Self-AP arm, by stage (D-767, D-780).** The engine's schema seeds zero self-AP rows
  (D-712), and each stage asserts that first, so a reintroduced seed fails here. Before
  ingest, no schema-seeded name is in any byte of the generator's output (the folders and
  the seeded databases); after ingest only the observed ESSIDs (``ap_session`` and
  ``probe``) are checked against the same list. The controls plant an invented name. Only
  seeded databases are ever published, never ingested ones.
* **Fixture arm.** No SHA256 of any file under ``fixtures/`` is in any output byte.

Every arm has a planted control that goes through the same helper, built at runtime. No
value that a scan would match is spelled in this file, and a failure reports counts and
file names, never the matched value.
"""

import json
import math
import re
import shutil
import sqlite3

import pytest
from conftest import REPO, run_prowl
from test_demo_session import (
    _generated_bytes,
    _generator,
    _invented_name,
    _schema_seeded_names,
    _sources,
)
from test_publish_scan import publish_scan

#: Metres of slack around the loop's bounding box. The route is laid out by metre offsets
#: from the origin, so the box is the loop's extent plus this margin.
MARGIN_M = 500

HEX = "0123456789abcdefABCDEF"
_SHA256 = re.compile(rb"(?<![0-9A-Fa-f])[0-9A-Fa-f]{64}(?![0-9A-Fa-f])")


# --- the arms, each a helper the planted controls reuse ------------------------------------


# The family rule and the generator's ESSID list have one home, ``scripts/publish_scan.py``
# (plan 30-29), shared with the export scan.


def family_prefixes(make_demo):
    """The five-octet prefix of each family, upper-case colon form."""
    return publish_scan.family_prefixes(make_demo.FAMILIES)


def mac_hits(blob, make_demo):
    """Count of MAC-shaped values in ``blob`` that fit no family pattern."""
    return publish_scan.mac_hits(blob, make_demo.FAMILIES)


#: The generator's own list: every name its tables spell, from its constants.
invented_essids = publish_scan.invented_essids


def essid_hits(essids, allowed):
    """Count of ESSIDs that are neither in ``allowed`` nor the empty hidden SSID."""
    return sum(1 for e in essids if e not in ("", None) and e not in allowed)


def loop_box(make_demo):
    """``(lat_min, lat_max, lon_min, lon_max)``: the loop's extent plus MARGIN_M."""
    east = north = 0.0
    x = y = 0.0
    for heading, length in make_demo.LEGS:
        x += length * math.sin(math.radians(heading))
        y += length * math.cos(math.radians(heading))
        east, north = max(east, x), max(north, y)
    lat0, lon0, per_deg = make_demo.ORIGIN_LAT, make_demo.ORIGIN_LON, make_demo.M_PER_DEG
    lat_pad = MARGIN_M / per_deg
    lat_max = lat0 + north / per_deg + lat_pad
    lon_pad = MARGIN_M / (per_deg * math.cos(math.radians(lat_max)))
    lon_span = east / (per_deg * math.cos(math.radians(lat0)))
    return (lat0 - lat_pad, lat_max, lon0 - lon_pad, lon0 + lon_span + lon_pad)


def coordinate_hits(pairs, box):
    """``(checked, outside)`` over ``(lat, lon)`` pairs.

    A pair with a NULL member is not a coordinate: it is neither checked nor outside,
    and it is never counted as inside the box. An exact (0, 0) pair is Kismet's no-fix
    marker, which the backend already reads as no location (D-618); it is skipped the
    same way (D-767). Any other value outside the box is still outside.
    """
    lat_min, lat_max, lon_min, lon_max = box
    checked = outside = 0
    for lat, lon in pairs:
        if lat is None or lon is None:
            continue
        if lat == 0 and lon == 0:  # Kismet no-fix marker (D-618, D-767)
            continue
        checked += 1
        if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
            outside += 1
    return checked, outside


def name_hits(blob, names):
    """Count of ``names`` spelled in ``blob``."""
    return sum(1 for n in names if n.encode() in blob)


def shipped_name_observed(essids, names):
    """Count of observed ESSIDs that equal one of ``names`` (the schema-seeded names)."""
    return sum(1 for e in essids if e in set(names))


#: The fixture-hash walk has one home, ``scripts/publish_scan.py`` (D-713), shared with the
#: deny-list census and the export. It returns an empty set when the folder is absent (W9).
fixture_hashes = publish_scan.fixture_hashes


def hash_hits(blob, hashes):
    return sum(
        1 for m in _SHA256.finditer(blob) if m.group(0).decode().lower() in hashes
    )


# --- gathering the coordinates and ESSIDs from the output ----------------------------------


def gpsjson_pairs(out, make_demo):
    pairs = []
    for name in (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME):
        for path in sorted((out / name).glob("*.gpsjson")):
            for line in path.read_text().splitlines():
                rec = json.loads(line)
                if "lat" in rec or "lon" in rec:
                    pairs.append((rec.get("lat"), rec.get("lon")))
    return pairs


def _geopoints(node, found):
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("geopoint") and isinstance(value, list) and len(value) == 2:
                found.append((value[1], value[0]))
            else:
                _geopoints(value, found)
    elif isinstance(node, list):
        for item in node:
            _geopoints(item, found)


def kismet_pairs(out, make_demo):
    pairs = []
    for path in sorted((out / make_demo.DRIVE2_NAME).glob("*.kismet")):
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            pairs += con.execute("SELECT lat, lon FROM packets").fetchall()
            pairs += con.execute("SELECT lat, lon FROM alerts").fetchall()
            pairs += con.execute("SELECT min_lat, min_lon FROM devices").fetchall()
            pairs += con.execute("SELECT max_lat, max_lon FROM devices").fetchall()
            pairs += con.execute("SELECT avg_lat, avg_lon FROM devices").fetchall()
            for (blob,) in con.execute("SELECT device FROM devices"):
                _geopoints(json.loads(blob), pairs)
        finally:
            con.close()
    return pairs


def db_pairs(path):
    """Every ``lat``/``lon`` style column pair of every table in a PROWL database."""
    pairs = []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
            for col in cols:
                if col == "lat" or col.endswith("_lat"):
                    lon = col[:-3] + "lon"
                    if lon in cols:
                        pairs += con.execute(f"SELECT {col}, {lon} FROM {table}").fetchall()
    finally:
        con.close()
    return pairs


def db_essids(path):
    """Observed ESSIDs: access points (``ap_session``) and client probes (``probe``).

    The ``self_ap_allowlist`` table is not read: the engine re-seeds it at every ingest.
    """
    out = []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        for table in ("ap_session", "probe"):
            out += [r[0] for r in con.execute(f"SELECT essid FROM {table}")]
    finally:
        con.close()
    return out


# --- the raw drive folders: the ESSIDs Phase 30 publishes, read from every format --------


def _csv_fields(line):
    return [f.strip() for f in line.split(",")]


def airodump_csv_essids(text):
    """The AP section's ESSID column and the client section's Probed ESSIDs column.

    The ESSID is cut by its own ID-length column, so a name holding a comma is read whole.
    """
    out = []
    section = None
    for line in text.splitlines():
        if line.startswith("BSSID,"):
            section = "ap"
            continue
        if line.startswith("Station MAC,"):
            section = "client"
            continue
        if not line.strip() or section is None:
            continue
        if section == "ap":
            parts = line.split(", ", 13)
            if len(parts) < 14:
                continue
            length = int(parts[12]) if parts[12].strip().isdigit() else len(parts[13])
            out.append(parts[13][:length])
        else:
            fields = _csv_fields(line)
            out += [f for f in fields[6:] if f]
    return out


def log_csv_essids(text):
    """The sightings log's ESSID column (the third)."""
    lines = text.splitlines()
    return [_csv_fields(line)[2] for line in lines[1:] if line.strip()]


#: Management subtypes that carry tagged parameters, and where their IEs start.
_IE_OFFSET = {0: 28, 2: 34, 4: 24, 5: 36, 8: 36}


def frame_essids(frame):
    """IE 0 (the SSID) of an 802.11 management frame; nothing for any other frame."""
    if len(frame) < 24 or (frame[0] >> 2) & 0x3 != 0:
        return []
    start = _IE_OFFSET.get(frame[0] >> 4)
    if start is None:
        return []
    out, at = [], start
    while at + 2 <= len(frame):
        eid, length = frame[at], frame[at + 1]
        body = frame[at + 2 : at + 2 + length]
        if eid == 0:
            out.append(body.decode("utf-8", "replace"))
        at += 2 + length
    return out


def pcap_essids(blob):
    """The SSIDs of every management frame in a classic pcap (raw 802.11 or radiotap)."""
    if len(blob) < 24 or blob[:4] != bytes.fromhex("d4c3b2a1"):
        return []
    link = int.from_bytes(blob[20:24], "little")
    out, at = [], 24
    while at + 16 <= len(blob):
        caplen = int.from_bytes(blob[at + 8 : at + 12], "little")
        frame = blob[at + 16 : at + 16 + caplen]
        if link == 127 and len(frame) >= 4:
            frame = frame[int.from_bytes(frame[2:4], "little") :]
        out += frame_essids(frame)
        at += 16 + caplen
    return out


#: Kismet's device name fields, which real Kismet fills with an AP's SSID.
_KISMET_NAME_KEYS = ("kismet.device.base.name", "kismet.device.base.commonname")
#: A dotted key's last segment that names an SSID: ``ssid`` or ``..._ssid``, never ``bssid``.
_SSID_SEGMENT = re.compile(r"(?:^|_)ssid$")


def _json_ssids(node, found):
    """Every string under a key whose last dotted segment names an SSID, or a device name."""
    if isinstance(node, dict):
        for key, value in node.items():
            named = key in _KISMET_NAME_KEYS or _SSID_SEGMENT.search(key.rsplit(".", 1)[-1].lower())
            if isinstance(value, str) and named:
                found.append(value)
            else:
                _json_ssids(value, found)
    elif isinstance(node, list):
        for item in node:
            _json_ssids(item, found)


def kismet_essids(path):
    """SSIDs in the device and alert JSON and in every packet blob that is a frame."""
    out = []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        for (blob,) in con.execute("SELECT device FROM devices"):
            _json_ssids(json.loads(blob), out)
        for (blob,) in con.execute("SELECT json FROM alerts"):
            if blob:
                _json_ssids(json.loads(blob), out)
        for dlt, blob in con.execute("SELECT dlt, packet FROM packets"):
            frame = bytes(blob or b"")
            if dlt == 127 and len(frame) >= 4:
                frame = frame[int.from_bytes(frame[2:4], "little") :]
            out += frame_essids(frame)
    finally:
        con.close()
    return out


def netxml_essids(text):
    return re.findall(r"<essid[^>]*>([^<]*)</essid>", text)


def raw_essids(folder):
    """``{file name: [ESSID, ...]}`` for every name-carrying file in one drive folder."""
    out = {}
    for path in sorted(folder.iterdir()):
        name = path.name
        if name.endswith("_log.csv"):
            out[name] = log_csv_essids(path.read_text())
        elif name.endswith(".csv"):
            out[name] = airodump_csv_essids(path.read_text())
        elif name.endswith((".cap", ".pcap")):
            out[name] = pcap_essids(path.read_bytes())
        elif name.endswith(".kismet"):
            out[name] = kismet_essids(path)
        elif name.endswith(".netxml"):
            out[name] = netxml_essids(path.read_text())
    return out


# --- the real output, generated and ingested once -----------------------------------------


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("publish")
    make_demo = _generator()
    out = tmp_path / "out"
    make_demo.main([str(out)])
    harbor = (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME)
    for name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        for drive in harbor:
            res = run_prowl("ingest", out / drive, "--db", out / name, "--strict", "--json", cwd=tmp_path)
            assert res["returncode"] == 0, res["stderr"]
    res = run_prowl("ingest", out / make_demo.BROKEN_NAME, "--db", out / make_demo.DOCS_DB, "--json", cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    return {"make_demo": make_demo, "out": out, "box": loop_box(make_demo)}


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    """A run of the generator with nothing ingested: what would be published."""
    make_demo = _generator()
    out = tmp_path_factory.mktemp("seeded") / "out"
    make_demo.main([str(out)])
    return {"make_demo": make_demo, "out": out}


def _all_bytes(published):
    """Every file under every OUTPUT_CHILDREN entry, folders recursively, files directly."""
    out, make_demo = published["out"], published["make_demo"]
    return _generated_bytes(out, make_demo.OUTPUT_CHILDREN)


# --- the scan of the real output ----------------------------------------------------------


def test_every_output_mac_belongs_to_a_family_pattern(published):
    blob = _all_bytes(published)
    assert blob
    assert mac_hits(blob, published["make_demo"]) == 0


def test_every_ingested_essid_is_in_the_invented_list(published):
    make_demo, out = published["make_demo"], published["out"]
    allowed = invented_essids(make_demo)
    seen = []
    for name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        seen += db_essids(out / name)
    assert any(seen), "no ESSID read from the databases: the arm would be blind"
    assert essid_hits(seen, allowed) == 0


def test_every_raw_essid_in_the_drive_folders_is_in_the_invented_list(seeded):
    """29-REVIEW WR-04: the published bytes are the drive folders, not the databases.

    Every ESSID in every raw format (the airodump CSV's ESSID and Probed ESSIDs, the log
    CSV, the ``.cap`` beacons' IE 0, the ``.kismet`` device, alert and packet data, the
    netxml) is checked, including what the engine never ingests (the stub increment).
    """
    make_demo, out = seeded["make_demo"], seeded["out"]
    allowed = invented_essids(make_demo)
    read = {}
    for drive in (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME, make_demo.BROKEN_NAME):
        for name, essids in raw_essids(out / drive).items():
            read[name] = essids
    for kind in ("_log.csv", "-01.csv", ".cap", ".kismet"):
        assert any(n.endswith(kind) and v for n, v in read.items()), f"no ESSID read from a {kind} file"
    stub = [n for n in read if n.startswith(make_demo.BROKEN_NAME) and n.endswith("-02.csv")]
    assert stub and read[stub[0]], "the stub increment's CSV was not read"
    bad = {n: essid_hits(v, allowed) for n, v in read.items() if essid_hits(v, allowed)}
    assert bad == {}, f"unlisted ESSIDs per file (counts only): {bad}"


def test_every_coordinate_is_inside_the_loop_box(published):
    make_demo, out, box = published["make_demo"], published["out"], published["box"]
    sources = {
        "gpsjson": gpsjson_pairs(out, make_demo),
        "kismet": kismet_pairs(out, make_demo),
        "paired": db_pairs(out / make_demo.PAIRED_DB),
        "docs": db_pairs(out / make_demo.DOCS_DB),
    }
    for label, pairs in sources.items():
        checked, outside = coordinate_hits(pairs, box)
        assert checked > 0, f"{label}: no coordinate was checked"
        assert outside == 0, f"{label}: {outside} coordinates outside the loop box"


def test_the_kismet_packets_with_no_position_are_null_and_are_not_counted_as_checked(published):
    """The 4,566 unplaced packets hold NULL coordinates: skipped, never counted inside."""
    make_demo, out = published["make_demo"], published["out"]
    (path,) = (out / make_demo.DRIVE2_NAME).glob("*.kismet")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        nulls = con.execute(
            "SELECT count(*) FROM packets WHERE lat IS NULL AND lon IS NULL"
        ).fetchone()[0]
        total = con.execute("SELECT count(*) FROM packets").fetchone()[0]
        pairs = con.execute("SELECT lat, lon FROM packets").fetchall()
    finally:
        con.close()
    assert nulls == 4_566 and total == 18_420
    checked, outside = coordinate_hits(pairs, published["box"])
    assert checked == total - nulls == 13_854
    assert outside == 0


def test_no_shipped_self_ap_name_is_in_any_seeded_output_byte(seeded):
    """Before ingest (D-767): the schema seeds no name, and no seeded name is in any byte."""
    blob = _all_bytes(seeded)
    assert blob
    names = _schema_seeded_names()
    assert names == [], "engine/schema.sql seeds self-AP rows (D-712)"
    assert name_hits(blob, names) == 0


def test_no_observed_essid_after_ingest_is_a_shipped_self_ap_name(published):
    """After ingest (D-767): only ap_session and probe are read; the allowlist is not."""
    make_demo, out = published["make_demo"], published["out"]
    seen = []
    for name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        seen += db_essids(out / name)
    assert any(seen)
    names = _schema_seeded_names()
    assert names == [], "engine/schema.sql seeds self-AP rows (D-712)"
    assert shipped_name_observed(seen, names) == 0


def test_the_scan_covers_the_kismet_file_the_second_drive_and_both_databases(published):
    make_demo, out = published["make_demo"], published["out"]
    names = {p.name for c in make_demo.OUTPUT_CHILDREN for p in
             ([out / c] if (out / c).is_file() else (out / c).rglob("*")) if p.is_file()}
    assert any(n.endswith(".kismet") for n in names)
    assert {make_demo.PAIRED_DB, make_demo.DOCS_DB} <= names
    assert any(n.startswith(make_demo.DRIVE2_NAME) for n in names)


# --- planted controls: each arm catches a value built at runtime through the same helper ----


def test_control_a_mac_outside_every_family_is_reported(published):
    make_demo = published["make_demo"]
    # Built at run time so no MAC literal sits in a file the pre-push guard scans (R8).
    stray = ":".join(["3C", "1A", "2B", "4D", "5E", "6F"]).encode()  # noqa: FLY002
    assert mac_hits(stray, make_demo) == 1
    assert mac_hits(stray.replace(b":", b"-"), make_demo) == 1
    assert mac_hits(stray.replace(b":", b""), make_demo) == 1
    assert mac_hits(make_demo.mac("cisco", 7).encode(), make_demo) == 0
    assert mac_hits(make_demo.mac("random", 7).replace(":", "-").encode(), make_demo) == 0


def test_control_an_essid_outside_the_list_is_reported(published):
    allowed = invented_essids(published["make_demo"])
    assert essid_hits(["Not-" + "In-The-List"], allowed) == 1
    assert essid_hits(["", None, min(allowed)], allowed) == 0


def test_control_an_unlisted_name_in_each_raw_format_is_reported(seeded, tmp_path):
    """The raw arm catches a runtime-built name in a stub CSV, a beacon, a device blob."""
    make_demo, out = seeded["make_demo"], seeded["out"]
    allowed = invented_essids(make_demo)
    # Built at run time: the raw arm must catch a name that is not a literal in this file.
    stray = "-".join(["Not", "In", "The", "List"])  # noqa: FLY002
    folder = tmp_path / "planted"
    shutil.copytree(out / make_demo.BROKEN_NAME, folder)
    (stub,) = folder.glob("*-02.csv")
    spec = {"essid": stray, "sec": "wpa2", "channel": 6, "power": -60, "peak_t": 20,
            "times": [20], "bssid": make_demo.mac("iana", 201)}
    stub.write_text(make_demo.csv_text([spec], [], -240), newline="")
    beacon = make_demo.beacon_frame({**spec, "sec": "open"}, 1)
    (folder / "planted.cap").write_bytes(make_demo.pcap_bytes([(1.0, beacon)]))
    kismet = folder / "planted.kismet"
    (src,) = (out / make_demo.DRIVE2_NAME).glob("*.kismet")
    shutil.copyfile(src, kismet)
    con = sqlite3.connect(kismet)
    try:
        con.execute(
            "UPDATE devices SET device = ? WHERE rowid = (SELECT min(rowid) FROM devices)",
            (json.dumps({"dot11.device": {"dot11.device.probed_ssid_map": [{"dot11.probedssid.ssid": stray}]}}),),
        )
        con.commit()
    finally:
        con.close()
    read = raw_essids(folder)
    hits = {n: essid_hits(v, allowed) for n, v in read.items() if essid_hits(v, allowed)}
    assert hits == {stub.name: 1, "planted.cap": 1, "planted.kismet": 1}
    # The control's other half: the untouched folder reads clean through the same helper.
    assert not any(essid_hits(v, allowed) for v in raw_essids(out / make_demo.BROKEN_NAME).values())


def test_control_a_coordinate_outside_the_box_is_reported(published):
    box = published["box"]
    far = (box[1] + 1, box[2])
    inside = ((box[0] + box[1]) / 2, (box[2] + box[3]) / 2)
    assert coordinate_hits([far, inside], box) == (2, 1)


def test_control_a_null_coordinate_is_neither_checked_nor_inside(published):
    box = published["box"]
    assert coordinate_hits([(None, None), (None, box[2]), (box[0], None)], box) == (0, 0)


def test_control_a_non_zero_coordinate_outside_the_box_still_fails(published):
    box = published["box"]
    assert coordinate_hits([(0, 0), (0, box[2]), (box[0], 0)], box) == (2, 2)
    assert coordinate_hits([(0, 0)], box) == (0, 0)


def test_the_kismet_file_holds_zero_pairs_and_they_are_the_only_skipped_values(published):
    make_demo, out = published["make_demo"], published["out"]
    pairs = kismet_pairs(out, make_demo)
    zeros = sum(1 for p in pairs if p == (0.0, 0.0))
    nulls = sum(1 for p in pairs if None in p)
    assert zeros == 194 and nulls == 4_566
    checked, outside = coordinate_hits(pairs, published["box"])
    assert checked == len(pairs) - zeros - nulls and outside == 0


def test_control_a_shipped_name_observed_in_an_ingested_copy_fails_the_post_ingest_check(
    published, tmp_path
):
    make_demo, out = published["make_demo"], published["out"]
    copy = tmp_path / "copy.db"
    shutil.copy(out / make_demo.DOCS_DB, copy)
    names = [_invented_name()]
    assert shipped_name_observed(db_essids(copy), names) == 0
    con = sqlite3.connect(copy)
    try:
        con.execute("UPDATE ap_session SET essid = ? WHERE rowid = 1", (names[0],))
        con.commit()
    finally:
        con.close()
    assert shipped_name_observed(db_essids(copy), names) == 1


def test_control_a_fixture_hash_is_reported(tmp_path):
    root = tmp_path / "fixtures"
    root.mkdir()
    (root / "capture.bin").write_bytes(bytes(range(64)))
    hashes = fixture_hashes(root)
    assert len(hashes) == 1
    assert hash_hits(b"x " + next(iter(hashes)).upper().encode() + b" y", hashes) == 1
    assert hash_hits(b"x " + (b"0" * 64) + b" y", hashes) == 0


def test_control_a_shipped_self_ap_name_is_reported():
    names = [_invented_name()]
    assert name_hits(b"x " + names[0].encode() + b" y", names) == 1
    assert name_hits(b"nothing here", names) == 0


# --- the helpers are pinned to the generator's own constants (OQ-29-P04) ---------------------


def test_the_scan_helpers_are_built_from_the_generators_constants(published):
    make_demo = published["make_demo"]
    assert len(make_demo.OUTPUT_CHILDREN) == 5
    sources = {p.name for p in _sources()}
    assert set(make_demo.SOURCE_FILES) <= sources
    assert "demo_kismet.py" in sources


def test_every_generator_module_is_in_the_declared_source_list(published):
    make_demo = published["make_demo"]
    modules = {
        p.name
        for p in (REPO / "scripts").glob("*.py")
        if p.name.startswith(("make_demo", "demo_"))
    }
    assert modules <= set(make_demo.SOURCE_FILES)
