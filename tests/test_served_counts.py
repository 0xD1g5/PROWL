"""Phase 13 end to end: every surface serves the same network count (DATA-01/02/04/05).

Two kinds of proof live here.

* ref-drive: the engine writes one ``ap_session`` row per network plus the null-BSSID
  pseudo-AP, so every surface must serve one fewer than the engine's rows and agree with each other.
* A planted database: ref-drive's pseudo-AP is the ZERO BSSID, UNPOSITIONED and 2.4 GHz,
  so two predicates (the map-point SELECT and the 5 GHz count) are invisible on it
  (RESEARCH Pitfall 1). ``build_broadcast_db`` plants a POSITIONED, track-placed,
  5 GHz ``FF:FF:FF:FF:FF:FF`` AP that those predicates must exclude.

Mutation discipline: back up backend/queries.py to scratch, mutate, run, restore by
copying the backup back and ``cmp`` (PYTHONDONTWRITEBYTECODE=1 throughout).
"""

import json

from conftest import (
    SYNTHETIC_BSSIDS,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    _blank_database,
    _insert_ap,
    _insert_client,
    _insert_sighting,
    _seed_session_and_run,
    client_over,
)

from backend import queries

HTTP_OK = 200
BROADCAST = "FF:FF:FF:FF:FF:FF"
ALL_TIERS = {
    "field": "tier",
    "op": "any_of",
    # Pitfall 2: "every row" must include native on a database that can hold Kismet.
    "value": ["measured", "interpolated", "native", "not_located"],
}
EVERY_ROW = json.dumps(
    {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [ALL_TIERS]}]}
)
_PH = ", ".join("?" for _ in queries.PLACEHOLDER_BSSIDS)


def _only_session(client):
    cards = client.get("/sessions").json()
    assert len(cards) == 1, cards
    return cards[0]


def build_broadcast_db(path):
    """Two real APs (5 GHz and 2.4 GHz) and a positioned 5 GHz FF AP with two stations."""
    con = _blank_database(path)
    sid, run_id = _seed_session_and_run(con, "broadcast-13-15")
    for bssid, band in ((SYNTHETIC_BSSIDS[0], "5"), (SYNTHETIC_BSSIDS[1], "2.4")):
        _insert_ap(
            con,
            sid,
            bssid,
            "real",
            band=band,
            est_lat=SYNTHETIC_LAT,
            est_lon=SYNTHETIC_LON,
            est_method="track",
        )
        _insert_sighting(
            con,
            sid,
            run_id,
            bssid,
            "2026-01-01T00:00:01Z",
            "track",
            SYNTHETIC_LAT,
            SYNTHETIC_LON,
            None,
        )
    _insert_ap(
        con,
        sid,
        BROADCAST,
        "",
        band="5",
        security_class="open",
        est_lat=SYNTHETIC_LAT,
        est_lon=SYNTHETIC_LON,
        est_method="track",
    )
    _insert_sighting(
        con,
        sid,
        run_id,
        BROADCAST,
        "2026-01-01T00:00:02Z",
        "track",
        SYNTHETIC_LAT,
        SYNTHETIC_LON,
        None,
    )
    for index in (1, 2):
        _insert_client(con, sid, f"02:00:00:00:00:{index:02X}", assoc_bssid=BROADCAST)
    con.commit()
    # Anti-vacuity: the raw DB really holds a positioned, track-placed 5 GHz FF row.
    row = con.execute(
        "SELECT band, est_method, est_lat, est_lon FROM ap_session WHERE bssid = ?",
        (BROADCAST,),
    ).fetchone()
    assert row == ("5", "track", SYNTHETIC_LAT, SYNTHETIC_LON), row
    assert con.execute("SELECT count(*) FROM ap_session").fetchone()[0] == 3
    assert (
        con.execute("SELECT count(*) FROM ap_session WHERE band = '5'").fetchone()[0]
        == 2
    )
    con.close()
    return path


def test_broadcast_bssid_is_excluded_from_every_surface(tmp_path):
    """RULE: a positioned 5 GHz broadcast AP is served by NO surface; its URL is flagged."""
    db = build_broadcast_db(tmp_path / "bc.db")
    with client_over(db, tmp_path) as client:
        card = _only_session(client)
        sid = card["session_id"]
        assert card["aps_5ghz"] == 1
        assert card["aps"] == 2
        assert card["placeholder_aps"] == 1
        assert card["placeholder_stations"] == 2
        assert card["placeholder_bssids"] == [BROADCAST]

        mp = client.get(f"/sessions/{sid}/map").json()
        ap_feats = [f for f in mp["features"] if f["properties"]["kind"] == "ap"]
        assert BROADCAST not in {f["properties"]["bssid"] for f in ap_feats}
        assert len(ap_feats) == 2
        assert (
            len(ap_feats)
            + mp["ambiguous_aps"]
            + mp["unpositioned_aps"]
            + mp["placeholder_aps"]
            == 3
        )
        assert mp["placeholder_aps"] == 1

        table = client.get(f"/sessions/{sid}/networks").json()
        assert table["total"] == 2
        assert BROADCAST not in {r["bssid"] for r in table["rows"]}

        q = client.get("/query", params={"q": EVERY_ROW}).json()
        assert q["scope_total"] == 2
        assert BROADCAST not in {r["bssid"] for r in q["rows"]}

        assert client.get(f"/sessions/{sid}/pqc").json()["aps"] == 2
        assert client.get("/summary").json()["aps"] == 2

        upper = client.get(f"/networks/{BROADCAST}")
        lower = client.get(f"/networks/{BROADCAST.lower()}")
        assert upper.status_code == lower.status_code == HTTP_OK
        for body in (upper.json(), lower.json()):
            assert body["placeholder"] is True
            assert body["bssid"] == BROADCAST
            assert sum(len(g["stations"]) for g in body["sessions"]) == 2


ZERO = "00:00:00:00:00:00"


def build_split_placeholder_db(path):
    """WR-01 planted positive control (ref-drive has one zero row, so it cannot discriminate).

    Session A holds BOTH placeholder AP rows: two stations under ZERO, one under FF.
    Session B holds NO placeholder AP row, yet files two stations under FF.
    """
    con = _blank_database(path)
    sid_a, _run_a = _seed_session_and_run(con, "split-13-a")
    _insert_ap(con, sid_a, SYNTHETIC_BSSIDS[0], "real")
    _insert_ap(con, sid_a, ZERO, "")
    _insert_ap(con, sid_a, BROADCAST, "")
    for index, assoc in ((1, ZERO), (2, ZERO), (3, BROADCAST)):
        _insert_client(con, sid_a, f"02:00:00:00:0A:{index:02X}", assoc_bssid=assoc)
    sid_b, _run_b = _seed_session_and_run(con, "split-13-b")
    _insert_ap(con, sid_b, SYNTHETIC_BSSIDS[1], "real")
    for index in (1, 2):
        _insert_client(con, sid_b, f"02:00:00:00:0B:{index:02X}", assoc_bssid=BROADCAST)
    con.commit()
    # Anti-vacuity: the raw rows really are split as the docstring says.
    placeholder_rows = con.execute(
        f"SELECT session_id, bssid FROM ap_session WHERE bssid IN ({_PH}) ORDER BY 1, 2",
        queries.PLACEHOLDER_BSSIDS,
    ).fetchall()
    assert placeholder_rows == [(sid_a, ZERO), (sid_a, BROADCAST)], placeholder_rows
    con.close()
    return path, sid_a, sid_b


def _reachable_stations(client, card):
    """Stations of this card's session reachable by following its placeholder links."""
    reached = 0
    for bssid in card["placeholder_bssids"]:
        body = client.get(f"/networks/{bssid}").json()
        assert body["placeholder"] is True
        reached += sum(
            len(g["stations"])
            for g in body["sessions"]
            if g["session_id"] == card["session_id"]
        )
    return reached


def test_every_counted_placeholder_station_has_a_link_target(tmp_path):
    """RULE (WR-01): placeholder_bssids covers AP rows AND station assoc_bssids, so
    every station counted on the card is reachable from one of its links."""
    db, sid_a, sid_b = build_split_placeholder_db(tmp_path / "split.db")
    with client_over(db, tmp_path) as client:
        cards = {c["session_id"]: c for c in client.get("/sessions").json()}
        a, b = cards[sid_a], cards[sid_b]

        assert a["aps"] == 1
        assert a["placeholder_aps"] == 2
        assert a["placeholder_stations"] == 3
        assert a["placeholder_bssids"] == [ZERO, BROADCAST]
        assert _reachable_stations(client, a) == a["placeholder_stations"]

        assert b["aps"] == 1
        assert b["placeholder_aps"] == 0
        assert b["placeholder_stations"] == 2
        assert b["placeholder_bssids"] == [BROADCAST]
        assert _reachable_stations(client, b) == b["placeholder_stations"]
        # D-346: the stations still count as clients.
        assert (a["clients"], b["clients"]) == (3, 2)
