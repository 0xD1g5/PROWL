"""PQC-04 / PQC-05 over HTTP: ``GET /sessions/{id}/pqc`` (Phase 07.4, D-183, D-192).

**Regression contract.** Every subject is selected BY RULE at runtime: the ref-drive
session id is read off ``GET /sessions``, never written down. No MAC address and no
coordinate literal appears in this file. The constructed databases use conftest's
``SYNTHETIC_BSSIDS`` / ``synthetic_bssid`` (built at runtime) and its round
``SYNTHETIC_LAT`` / ``SYNTHETIC_LON`` only, so the pre-push content scan has nothing
here to refuse and nothing here could be a real capture identifier.

The ref-drive rows serve a BYTE COPY of the session-scoped ``ref_drive["db"]``: the app's
lifespan sets WAL on the file it opens, and the shared database must stay exactly the
file every other module's ref-drive pins read.
"""

import re
import sqlite3

import pytest
from conftest import (
    _blank_database,
    _insert_ap,
    _seed_session_and_run,
    build_degenerate_estimate_db,
    client_over,
    synthetic_bssid,
)

import prowl_beacons
from backend import geo, posture, pqc, queries, schemas

HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_UNPROCESSABLE = 422

ABSENT_SESSION_ID = 999_999

#: The keys every refusal this API produces carries (test_api_networks idiom): written
#: out here rather than read back off the handler, because a test that derives its
#: expectation from its subject asserts only that the subject equals itself.
DOCUMENTED_ERROR_KEYS = ("error", "tier", "operand")


def _only_session_id(client):
    """The one session id the served database holds -- anti-vacuity first."""
    sessions = client.get("/sessions").json()
    assert len(sessions) == 1, f"expected exactly one session, found {len(sessions)}"
    return sessions[0]["session_id"]


def test_payload_vanishing_between_reads_is_the_404(tmp_path, monkeypatch):
    """WR-05: no row for the posture read is the documented 404, never a TypeError 500."""
    db = _posture_db(tmp_path, "vanishing", aps=[_ap(0x77)])
    monkeypatch.setattr(queries, "pqc_posture", lambda db_path, sid: None)
    with client_over(db, tmp_path / "client") as client:
        sid = _only_session_id(client)
        response = client.get(f"/sessions/{sid}/pqc")
        reference = client.get(f"/sessions/{ABSENT_SESSION_ID}").json()
    assert response.status_code == HTTP_NOT_FOUND, response.text
    body = response.json()
    assert set(body) == set(DOCUMENTED_ERROR_KEYS), sorted(body)
    assert body["error"] == f"no session with id {sid} in this database"
    assert body["operand"] == reference["operand"]
    assert body["tier"] == reference["tier"]


def test_posture_reads_on_one_connection_and_names_the_session(tmp_path, monkeypatch):
    """WR-05: ONE ``_open`` per posture read, and the route needs no session card."""
    db = _posture_db(tmp_path, "one-connection", aps=[_ap(0x78), _ap(0x79)])
    with client_over(db, tmp_path / "client") as client:
        sid = _only_session_id(client)
        card = client.get(f"/sessions/{sid}").json()["card"]
    opened = []
    real_open = queries._open

    def counting_open(path):
        opened.append(path)
        return real_open(path)

    monkeypatch.setattr(queries, "_open", counting_open)
    payload = queries.pqc_posture(str(db), sid)
    assert len(opened) == 1, opened
    assert (payload["name"], payload["local_start"]) == (card["name"], card["local_start"])

    def no_card(*_args, **_kwargs):
        raise AssertionError("the posture route called session_card")

    monkeypatch.setattr(queries, "session_card", no_card)
    with client_over(db, tmp_path / "client-2") as client:
        body = _posture(client, sid)
    assert (body["name"], body["local_start"]) == (card["name"], card["local_start"])


# --- constructed databases over HTTP (D-187.4, D-187.7, D-194, D-200, D-202) ----------

#: The CSV fields of a plain WPA2-PSK / CCMP network, as airodump writes them.
CSV_WPA2 = ("WPA2", "CCMP", "PSK")

#: Suite selectors (pqc.CIPHER_SUITES / AKM keys): TKIP, CCMP, and the PSK AKM.
TKIP, CCMP, PSK = "00-0F-AC:2", "00-0F-AC:4", "00-0F-AC:2"

#: An RSN beacon offering CCMP pairwise with a TKIP GROUP cipher and PSK.
IE_GROUP_TKIP = {"ie_kind": "rsn", "rsn_group": TKIP, "rsn_pairwise": CCMP, "rsn_akm": PSK}

#: Keys that would identify a network or a device, or place one (D-199, spec section 11).
BANNED_KEYS = frozenset(
    {"bssid", "essid", "mac", "client_mac", "lat", "lon", "latitude", "longitude",
     "est_lat", "est_lon"}
)

#: A MAC address anywhere in a string value: colon- or dash-separated six octets, or the
#: bare 12-hex form (IN-06). A four-part suite selector (``00-0F-AC:4``) does not match.
MAC_VALUE_RE = re.compile(r"(?i)\b[0-9a-f]{2}([:-][0-9a-f]{2}){5}\b|\b[0-9a-f]{12}\b")


def _ap(nic, csv=CSV_WPA2, ie=None):
    """One constructed AP spec: a runtime synthetic BSSID, CSV fields, optional IE row."""
    return {"nic": nic, "csv": csv, "ie": ie}


def _add_session(con, key, aps, *, cap_status=None, handshake=()):
    """Insert one session of ``aps``; with ``cap_status`` also its cap and IE rows.

    ``cap_status`` None means this session was never parsed: no beacon_file, no
    beacon_ie and no handshake_count row is written for it. ``handshake`` holds
    ``(nic, (eapol_key, eapol_other, sae_commit, sae_confirm))`` pairs.
    Returns the session id.
    """
    sid, _run = _seed_session_and_run(con, key)
    for ap in aps:
        bssid = synthetic_bssid(ap["nic"])
        _insert_ap(con, sid, bssid, "constructed")
        con.execute(
            "UPDATE ap_session SET privacy_raw = ?, cipher_raw = ?, auth_raw = ?"
            " WHERE session_id = ? AND bssid = ?",
            (*ap["csv"], sid, bssid),
        )
    if cap_status is None:
        return sid
    con.execute(
        "INSERT INTO beacon_file (session_id, filename, kind, status) VALUES (?, ?, 'cap', ?)",
        (sid, f"{key}-01.cap", cap_status),
    )
    for ap in aps:
        ie = ap["ie"]
        if ie is None:
            continue
        con.execute(
            "INSERT INTO beacon_ie (session_id, bssid, ie_kind, capability, rsn_group,"
            " rsn_pairwise, rsn_akm, rsn_mfpc, rsn_mfpr) VALUES (?, ?, ?, 17, ?, ?, ?, ?, ?)",
            (
                sid,
                synthetic_bssid(ap["nic"]),
                ie["ie_kind"],
                ie.get("rsn_group"),
                ie.get("rsn_pairwise"),
                ie.get("rsn_akm"),
                ie.get("rsn_mfpc"),
                ie.get("rsn_mfpr"),
            ),
        )
    for nic, frames in handshake:
        con.execute(
            "INSERT INTO handshake_count (session_id, bssid, eapol_key_frames,"
            " eapol_other_frames, sae_commit_frames, sae_confirm_frames)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sid, synthetic_bssid(nic), *frames),
        )
    return sid


def _posture_db(tmp_path, name, *, parsed=True, cap_status="complete", aps=(), handshake=()):
    """A one-session constructed database; returns its path.

    ``parsed`` creates the beacon side tables (``prowl_beacons.ensure_schema``) and a
    cap row of ``cap_status``. Every BSSID is ``synthetic_bssid(n)``.
    """
    db = tmp_path / f"{name}.db"
    con = _blank_database(db)
    try:
        if parsed:
            prowl_beacons.ensure_schema(con)
        _add_session(
            con, name, aps, cap_status=cap_status if parsed else None, handshake=handshake
        )
        con.commit()
    finally:
        con.close()
    return db


def _posture(client, sid):
    response = client.get(f"/sessions/{sid}/pqc")
    assert response.status_code == HTTP_OK, response.json()
    body = response.json()
    schemas.PqcPosture.model_validate(body)
    return body


def _rows(block, key="key"):
    return {row[key]: row for row in block["rows"]}


def test_ambiguous_estimate_own_row(tmp_path, monkeypatch):
    """D-200: an ambiguous interpolation radius is one counted row, never a 500."""
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")
    with client_over(db, tmp_path / "client") as client:
        sid = _only_session_id(client)
        body = _posture(client, sid)
    rows = {row["key"]: row for row in body["states"]["rows"]}
    assert "state" not in rows, "an ambiguous estimate claimed a state"
    assert rows["ambiguous"]["count"] == 1
    assert rows["ambiguous"]["code"] is None
    assert rows["ambiguous"]["name"] is None
    assert body["aps"] == 1
    assert sum(row["count"] for row in body["buckets"]) == body["aps"]
    # WR-06: "the other cards are unaffected" is checked against a payload of the SAME
    # database whose geo verdict is not ambiguous. Every non-state block must be equal.
    monkeypatch.setattr(
        queries, "_geo_classifier", lambda con, session_id: lambda *_ap: geo.unknown("not_placed")
    )
    plain = queries.pqc_posture(str(db), sid)
    plain_rows = {row["key"]: row["count"] for row in plain["states"]["rows"]}
    assert plain_rows["not_placed"] == 1 and plain_rows["ambiguous"] == 0, "patch not taken"
    blocks = [k for k in (*posture.CARD_ORDER, "captured") if k != "states"]
    assert len(blocks) == 8
    for block in blocks:
        assert body[block] == plain[block], block


def test_unparsed_session_in_parsed_db(tmp_path):
    """D-194 / RESEARCH Pitfall 4: side tables exist, but session B was never parsed."""
    db = tmp_path / "two.db"
    con = _blank_database(db)
    try:
        prowl_beacons.ensure_schema(con)
        sid_a = _add_session(
            con,
            "parsed-a",
            [_ap(0x40, ie=IE_GROUP_TKIP), _ap(0x41)],
            cap_status="complete",
            handshake=[(0x40, (4, 1, 0, 0))],
        )
        sid_b = _add_session(con, "unparsed-b", [_ap(0x50), _ap(0x51)])
        con.commit()
    finally:
        con.close()
    with client_over(db, tmp_path / "client") as client:
        a = _posture(client, sid_a)
        b = _posture(client, sid_b)
    assert b["beacons"] == "not_parsed"
    assert b["pmf"]["rsn"] is None
    assert all(row["count"] is None for row in b["pmf"]["rows"])
    for cls in posture.FRAME_CLASSES:
        assert b["captured"][cls] == {"frames": None, "bssids": None}, cls
    assert a["beacons"] == "parsed"
    for cls in posture.FRAME_CLASSES:
        assert isinstance(a["captured"][cls]["frames"], int), cls
    assert a["captured"]["eapol_key"] == {"frames": 4, "bssids": 1}


def test_group_only_tkip_counts(tmp_path):
    """D-187.4: a TKIP GROUP cipher with CCMP pairwise is counted, from the beacon."""
    beacon = _posture_db(tmp_path, "group-tkip", aps=[_ap(0x60, ie=IE_GROUP_TKIP)])
    with client_over(beacon, tmp_path / "beacon-client") as client:
        legacy = _rows(_posture(client, _only_session_id(client))["legacy_ciphers"])
    assert legacy["tkip_any"]["count"] == 1
    assert legacy["tkip_group_only"]["count"] == 1
    assert legacy["tkip_beside"]["count"] == 0

    csv_only = _posture_db(tmp_path, "csv-only", aps=[_ap(0x61)])
    with client_over(csv_only, tmp_path / "csv-client") as client:
        legacy = _rows(_posture(client, _only_session_id(client))["legacy_ciphers"])
    assert legacy["tkip_any"]["count"] == 0
    assert legacy["tkip_group_only"]["count"] == 0


@pytest.mark.parametrize(("status", "truncated"), [("truncated", True), ("complete", False)])
def test_truncated_cap_flag(tmp_path, status, truncated):
    """D-202: a partially read cap is flagged, and its session still reads parsed."""
    db = _posture_db(tmp_path, f"cap-{status}", cap_status=status, aps=[_ap(0x70)])
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["truncated"] is truncated
    assert body["beacons"] == "parsed"


#: CR-01: the cap statuses whose frames were NOT read and whose skip is not by design.
UNREAD_CAP_STATUSES = tuple(
    s
    for s in prowl_beacons.FILE_STATUSES
    if s not in prowl_beacons.PARSED_CAP_STATUSES
    and s not in prowl_beacons.SKIPPED_CAP_STATUSES
)


def _two_cap_db(tmp_path, second_status, *, eapol_key=0):
    """One session with a ``complete`` cap and a second cap of ``second_status``."""
    db = _posture_db(
        tmp_path,
        f"two-caps-{second_status}",
        aps=[_ap(0x74, ie={"ie_kind": "rsn", "rsn_pairwise": CCMP, "rsn_akm": PSK,
                           "rsn_group": CCMP, "rsn_mfpc": 1, "rsn_mfpr": 0})],
        handshake=[(0x74, (eapol_key, 0, 0, 0))],
    )
    con = sqlite3.connect(db)
    try:
        sid = con.execute("SELECT id FROM session").fetchone()[0]
        con.execute(
            "INSERT INTO beacon_file (session_id, filename, kind, status)"
            " VALUES (?, ?, 'cap', ?)",
            (sid, f"two-caps-{second_status}-02.cap", second_status),
        )
        con.commit()
    finally:
        con.close()
    return db


def test_unread_statuses_are_the_unparsed_unskipped_ones():
    """Anti-vacuity for CR-01: the parametrisation below covers six real statuses."""
    assert UNREAD_CAP_STATUSES == (
        "corrupt",
        "unreadable",
        "missing",
        "unsupported_format",
        "skipped_no_tz",
        "refused_path",
    )


@pytest.mark.parametrize("status", UNREAD_CAP_STATUSES)
def test_unread_cap_flag(tmp_path, status):
    """CR-01: one cap read and one not is still parsed, but flagged ``unread_caps``."""
    db = _two_cap_db(tmp_path, status)
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["beacons"] == "parsed"
    assert body["truncated"] is False
    assert body["unread_caps"] is True
    assert body["captured"]["eapol_key"] == {"frames": 0, "bssids": 0}


@pytest.mark.parametrize("status", ["complete", "truncated", *prowl_beacons.SKIPPED_CAP_STATUSES])
def test_read_or_skipped_cap_is_not_unread(tmp_path, status):
    """CR-01: a second cap that was read, or skipped by design, raises no flag."""
    db = _two_cap_db(tmp_path, status)
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["unread_caps"] is False


def test_pre71_database_has_no_unread_flag(tmp_path):
    """CR-01: no side tables means not_parsed, and the flag is a real ``false``."""
    db = _posture_db(tmp_path, "pre71", parsed=False, aps=[_ap(0x75)])
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["beacons"] == "not_parsed"
    assert body["unread_caps"] is False


def test_pmf_constructed_rows(tmp_path):
    """D-187.7: malformed and undecoded bits, and the two "not captured" rows."""
    aps = [
        _ap(0x80, ie={"ie_kind": "rsn", "rsn_pairwise": CCMP, "rsn_akm": PSK,
                      "rsn_group": CCMP, "rsn_mfpc": 0, "rsn_mfpr": 1}),
        _ap(0x81, ie={"ie_kind": "rsn", "rsn_pairwise": CCMP, "rsn_akm": PSK,
                      "rsn_group": CCMP}),
        _ap(0x82, csv=("OPN", "", ""), ie={"ie_kind": "none"}),
        _ap(0x83),
    ]
    db = _posture_db(tmp_path, "pmf", aps=aps)
    with client_over(db, tmp_path / "client") as client:
        pmf = _posture(client, _only_session_id(client))["pmf"]
    assert pmf["state"] == "parsed"
    rows = _rows(pmf)
    assert list(rows) == list(posture.PMF_ROWS)
    assert rows["malformed"]["count"] == 1
    assert rows["undecoded"]["count"] == 1
    assert rows["no_rsn_element"]["count"] == 1
    assert rows["no_beacon"]["count"] == 1
    assert (rows["required"]["count"], rows["capable"]["count"], rows["absent"]["count"]) == (
        0,
        0,
        0,
    )
    assert pmf["rsn"] == 2


#: Every percentage key the posture payload carries (D-193).
PCT_KEYS = frozenset({"pct", "pct_of_subset", "pct_of_all", "sae_pct_of_all", "rsn_pct_of_all"})


def _pct_values(value, path=""):
    """Every (path, value) of a percentage key anywhere in a parsed JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in PCT_KEYS:
                yield f"{path}.{k}", v
            else:
                yield from _pct_values(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _pct_values(v, f"{path}[{i}]")


def test_zero_ap_session(tmp_path):
    """A session with no APs answers real zero COUNTS and no percentage at all (D-204)."""
    db = _posture_db(tmp_path, "empty", aps=[])
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["aps"] == 0
    assert [row["bucket"] for row in body["buckets"]] == list(pqc.PQC_BUCKETS)
    for row in body["buckets"]:
        assert (row["count"], row["pct"]) == (0, None), row
    assert body["vendors"]["total"] == 0
    for row in body["states"]["rows"]:
        assert row["count"] == 0, row
    pcts = list(_pct_values(body))
    assert len(pcts) > 40, "the walk saw almost nothing"
    assert [(path, v) for path, v in pcts if v is not None] == []


def test_empty_subset_serves_no_percentage(tmp_path):
    """D-204 / WR-02: a 0/0 subset share is null, while a measured 0 of N stays 0.0."""
    db = _posture_db(tmp_path, "one-psk", aps=[_ap(0x76)])
    with client_over(db, tmp_path / "client") as client:
        body = _posture(client, _only_session_id(client))
    assert body["aps"] == 1
    dg = body["downgrade"]
    assert dg["sae"] == 0
    assert dg["sae_pct_of_all"] == 0.0
    for row in dg["rows"]:
        assert (row["pct_of_subset"], row["pct_of_all"]) == (None, 0.0), row
    br = body["broken"]
    assert br["total"] == 0
    for row in br["rows"]:
        assert (row["pct_of_subset"], row["pct_of_all"]) == (None, 0.0), row
    v = body["vendors"]
    assert (v["total"], v["pct_of_all"]) == (0, 0.0)
    assert v["other"]["pct"] is None
    assert v["unknown_vendor"]["pct"] is None
    assert v["locally_administered"]["pct"] is None
