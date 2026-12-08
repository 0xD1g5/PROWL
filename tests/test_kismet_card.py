"""24-09 (NAT-02 / KIS-02): the session card says which collector, serves a truthful
restarts value, and carries the Kismet denominators, remainder and local-start reason.

Messages print counts only (no MAC, ESSID or coordinate).
"""

import sqlite3
import sys

from backend import queries
from backend.schemas import SessionCard

sys.path.insert(0, "tests")
import conftest as c


def _card(db):
    return queries.session_card(str(db), queries.list_sessions(str(db))[0]["id"])


def _ingest_kismet(tmp_path, **kw):
    folder = c.build_kismet_capture_folder(tmp_path / "f", manifest=False, **kw)
    db = tmp_path / "k.db"
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["returncode"]
    return folder, db


def test_bare_kismet_session_has_no_meta_reason(tmp_path):
    _folder, db = _ingest_kismet(tmp_path, meta=False)
    card = _card(db)
    assert card["collector_kind"] == "kismet"
    assert card["local_start"] is None
    assert card["local_start_reason"] == "no_meta"
    assert card["airodump_restarts"] is None


def test_kismet_meta_without_start_reason(tmp_path):
    folder = c.build_kismet_capture_folder(tmp_path / "f", manifest=False)
    (meta,) = folder.glob("*.meta")
    meta.write_text(
        "".join(
            ln
            for ln in meta.read_text().splitlines(keepends=True)
            if not ln.startswith("start=")
        )
    )
    db = tmp_path / "k.db"
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["returncode"]
    card = _card(db)
    assert card["local_start"] is None
    assert card["local_start_reason"] == "meta_without_start"


def test_airodump_session_without_meta_reports_no_meta(tmp_path):
    from engine import ingest as engine

    folder = c.build_session_folder_without_meta(tmp_path / "nometa")
    db = str(tmp_path / "nometa.db")
    engine.ingest_session(db, str(folder), "nometa")
    card = _card(db)
    SessionCard(session_id=card["id"], **card)
    assert card["collector_kind"] == "airodump"
    assert card["local_start"] is None
    assert card["local_start_reason"] == "no_meta"
    assert card["airodump_restarts"] is None
    assert card["kismet"] is None


def test_remainder_labels_are_raw_in_the_payload_and_escaped_once_at_each_sink(tmp_path):
    # T-24-20: the payload carries the type label raw, like card.name, and every
    # sink escapes it exactly once. A server-side escape on top of the sinks'
    # rendered a backslash four-fold. The code points are built with chr(), never
    # typed.
    from backend import report_copy
    from backend.capture_text import escape_capture

    raw = "X" + chr(0x5C) + "Y" + chr(0x202E) + "Z"
    bad = "Wi-Fi " + raw
    t0 = c.KISMET_SYNTH_T0
    devs = [
        c.kismet_device(c.kismet_mac(1), bad, first_time=t0, last_time=t0 + 5),
    ]
    _folder, db = _ingest_kismet(tmp_path, devices=devs)
    k = _card(db)["kismet"]
    (row,) = [r for r in k["remainder"] if r["kismet_type"] == bad]
    assert row["label"] == raw
    once, twice = escape_capture(raw), escape_capture(escape_capture(raw))
    assert once != raw and once != twice
    for text in (report_copy._remainder_value(k), report_copy._remainder_title(k)):
        assert once in text
        assert twice not in text
        assert chr(0x202E) not in text

_MULTI_REASON_BLOCK = {
    "logged_packets": 10,
    "aps_located": 0,
    "aps_total": 0,
    "remainder": [
        {
            "kismet_type": "Wi-Fi AP",
            "label": "AP",
            "devices": 2,
            "reason": "duplicate device address",
        },
        {
            "kismet_type": "Wi-Fi AP",
            "label": "AP",
            "devices": 1,
            "reason": "invalid first or last seen time",
        },
        {
            "kismet_type": "Wi-Fi Device",
            "label": "Device",
            "devices": 1,
            "reason": "unclassified",
        },
    ],
    "remainder_total": 4,
}


def test_report_remainder_lists_each_type_once_and_every_reason():
    # BE-WR-04: rows arrive one per (type, reason), a type's rows adjacent. The value
    # lists each type once with its total; the title keeps one entry per reason. The
    # twin of collector.ts remainderText / remainderTitle and report.ts remainderValue.
    from backend import report_copy

    k = _MULTI_REASON_BLOCK
    assert report_copy._remainder_value(k) == "4 devices not ingested (3 AP, 1 Device)"
    assert report_copy._remainder_title(k) == (
        "Kismet logged these devices, but PROWL ingests only access points and clients."
        " AP (2): duplicate device address. AP (1): invalid first or last seen time."
        " Device (1): unclassified."
    )


def test_report_remainder_groups_by_type_not_label():
    from backend import report_copy

    k = {
        **_MULTI_REASON_BLOCK,
        "remainder": [
            {"kismet_type": "Wi-Fi Odd", "label": "Odd", "devices": 2, "reason": "r"},
            {"kismet_type": "Odd", "label": "Odd", "devices": 1, "reason": "r"},
        ],
        "remainder_total": 3,
    }
    assert report_copy._remainder_value(k) == "3 devices not ingested (2 Odd, 1 Odd)"


def test_report_remainder_is_unchanged_on_one_reason_per_type():
    from backend import report_copy

    k = {
        **_MULTI_REASON_BLOCK,
        "remainder": [
            {
                "kismet_type": "Wi-Fi Bridged",
                "label": "Bridged",
                "devices": 752,
                "reason": "wired, never transmitted",
            },
            {
                "kismet_type": "Wi-Fi Device",
                "label": "Device",
                "devices": 187,
                "reason": "unclassified",
            },
        ],
        "remainder_total": 939,
    }
    assert report_copy._remainder_value(k) == (
        "939 devices not ingested (752 Bridged, 187 Device)"
    )
    assert report_copy._remainder_title(k) == (
        "Kismet logged these devices, but PROWL ingests only access points and clients."
        " Bridged (752): wired, never transmitted. Device (187): unclassified."
    )


# BE-WR-04: the card serves one remainder row per (type, reason), deterministically.
_TYPE_COUNT_ROWS = [
    # (kismet_type, destination, reason, devices, located)
    ("Wi-Fi AP", "ap", None, 5, 4),
    ("Wi-Fi AP", "remainder", "duplicate device address", 2, 0),
    ("Wi-Fi AP", "remainder", "invalid first or last seen time", 1, 0),
    ("Wi-Fi Device", "remainder", "unclassified", 1, 0),
]


def _hand_built_block(path, rows):
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE kismet_capture (session_id INTEGER, sightings INTEGER)")
        con.execute(
            "CREATE TABLE kismet_type_count (session_id INTEGER, kismet_type TEXT,"
            " destination TEXT, reason TEXT, reason_key TEXT NOT NULL, devices INTEGER,"
            " located INTEGER)"
        )
        con.execute("INSERT INTO kismet_capture VALUES (1, 10)")
        con.executemany(
            "INSERT INTO kismet_type_count VALUES (1, ?, ?, ?, ?, ?, ?)",
            [(t, d, r, r or "", n, loc) for (t, d, r, n, loc) in rows],
        )
        con.commit()
        return queries._kismet_card_block(con, 1)
    finally:
        con.close()


def test_card_remainder_is_one_row_per_type_and_reason_in_any_insert_order(tmp_path):
    forward = _hand_built_block(tmp_path / "a.db", _TYPE_COUNT_ROWS)
    backward = _hand_built_block(tmp_path / "b.db", list(reversed(_TYPE_COUNT_ROWS)))
    assert forward == backward
    assert forward["aps_total"] == 5 and forward["aps_located"] == 4
    assert forward["remainder"] == [
        {
            "kismet_type": "Wi-Fi AP",
            "label": "AP",
            "devices": 2,
            "reason": "duplicate device address",
        },
        {
            "kismet_type": "Wi-Fi AP",
            "label": "AP",
            "devices": 1,
            "reason": "invalid first or last seen time",
        },
        {
            "kismet_type": "Wi-Fi Device",
            "label": "Device",
            "devices": 1,
            "reason": "unclassified",
        },
    ]
    assert forward["remainder_total"] == 4


def test_card_remainder_keeps_a_type_adjacent_and_a_null_reason_last(tmp_path):
    # A lighter type with one heavy row never splits a heavier type's rows apart.
    rows = [
        ("Wi-Fi Odd", "remainder", None, 3, 0),
        ("Wi-Fi Odd", "remainder", "malformed device address", 3, 0),
        ("Wi-Fi Bridged", "remainder", "wired, never transmitted", 5, 0),
    ]
    block = _hand_built_block(tmp_path / "n.db", rows)
    assert [(r["label"], r["devices"], r["reason"]) for r in block["remainder"]] == [
        ("Odd", 3, "malformed device address"),
        ("Odd", 3, None),
        ("Bridged", 5, "wired, never transmitted"),
    ]
    assert block["remainder_total"] == 11


def test_ingested_capture_serves_each_remainder_reason_of_one_type(tmp_path):
    # Through the real engine: one AP with bad times and one with a malformed address
    # are two remainder rows of "Wi-Fi AP", each with its own reason. The malformed
    # address is not a six-octet MAC.
    t0 = c.KISMET_SYNTH_T0
    devs = [
        c.kismet_device(c.kismet_mac(1), "Wi-Fi AP", first_time=t0, last_time=t0 + 5),
        c.kismet_device(c.kismet_mac(2), "Wi-Fi AP", first_time=t0 + 9, last_time=t0),
        c.kismet_device("not-an-address", "Wi-Fi AP", first_time=t0, last_time=t0 + 5),
    ]
    _folder, db = _ingest_kismet(tmp_path, devices=devs)
    card = _card(db)
    SessionCard(session_id=card["id"], **card)
    k = card["kismet"]
    assert k["aps_total"] == 1
    assert [(r["kismet_type"], r["devices"], r["reason"]) for r in k["remainder"]] == [
        ("Wi-Fi AP", 1, "invalid first or last seen time"),
        ("Wi-Fi AP", 1, "malformed device address"),
    ]
    assert k["remainder_total"] == 2


def test_kismet_meta_offset_unusable_reason(tmp_path):
    # BE-WR-07: a .meta whose start= disagrees with its name stamp by 7 minutes (off
    # the 15-minute grid by more than a minute) gives no offset. The start is stored,
    # so the reason is not "meta_without_start" but "meta_offset_unusable".
    import datetime as dt

    folder = c.build_kismet_capture_folder(tmp_path / "f", manifest=False)
    (meta,) = folder.glob("*.meta")
    lines = []
    for ln in meta.read_text().splitlines(keepends=True):
        if ln.startswith("start="):
            start = dt.datetime.strptime(
                ln[len("start=") :].strip(), "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=dt.UTC)
            moved = (start + dt.timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ln = f"start={moved}\n"
        lines.append(ln)
    meta.write_text("".join(lines))
    db = tmp_path / "k.db"
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["returncode"]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        start_utc, tz = con.execute("SELECT start_utc, tz_offset_min FROM session").fetchone()
    finally:
        con.close()
    assert tz is None
    assert start_utc is not None
    card = _card(db)
    assert card["local_start"] is None
    assert card["local_start_reason"] == "meta_offset_unusable"
    SessionCard(session_id=card["id"], **card)


# ---- 25-14 (NAT-05 / D-614..D-617): Kismet's own alerts on the card ----------------



def test_capture_without_an_alerts_table_is_unknown_not_zero(tmp_path):
    _folder, db = _ingest_kismet(tmp_path, omit_tables=("alerts",))
    card = _card(db)
    SessionCard(session_id=card["id"], **card)
    assert card["kismet_alerts"]["state"] == "unknown"
    assert card["kismet_alerts"]["reason"] == "no_alerts_table"
    assert card["kismet_alerts"]["items"] is None


def test_v3_capture_with_zero_alerts_is_a_real_zero(tmp_path):
    _folder, db = _ingest_kismet(tmp_path, alerts=())
    card = _card(db)
    SessionCard(session_id=card["id"], **card)
    assert card["kismet_alerts"] == {
        "state": "value",
        "reason": None,
        "non_system": 0,
        "system": 0,
        "items": [],
    }


def test_card_kismet_alerts_model_refuses_bad_combinations():
    import pytest
    from pydantic import ValidationError

    from backend.schemas import CardKismetAlerts

    ok = {"state": "value", "reason": None, "non_system": 1, "system": 0, "items": []}
    nulls = {"non_system": None, "system": None, "items": None}
    CardKismetAlerts(**ok)
    CardKismetAlerts(state="na", reason="airodump", **nulls)
    CardKismetAlerts(state="unknown", reason="pre_v3", **nulls)
    for bad in (
        {**ok, "non_system": -1},
        {**ok, "items": None},
        {**ok, "reason": "pre_v3"},
        {"state": "na", "reason": "airodump", **nulls, "non_system": 0},
        {"state": "unknown", "reason": "airodump", **nulls},
        {"state": "unknown", "reason": "pre_v3", **nulls, "items": []},
        {"state": "bogus", "reason": None, **nulls},
    ):
        with pytest.raises(ValidationError):
            CardKismetAlerts(**bad)
