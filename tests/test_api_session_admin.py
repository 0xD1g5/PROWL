"""The session rename route (17-04, SESS-06, D-397): ``PATCH /sessions/{id}``.

Contract under test: the label lives in the PROWL-owned ``session_label`` table keyed by
``session_key``; ``session.name`` and ``session_key`` are byte-unchanged by a rename; ``""``
clears the label; an unacceptable label is refused (never altered) with 422 operand
``name``; a body whose key is not the live key at that id is the 409; ids outside the
SQLite range are the 404; the body is strict; neither table exists until the first write.

Mutation discipline: back up backend/session_admin.py (and app.py) to scratch, mutate, run
with PYTHONDONTWRITEBYTECODE=1, restore by copying the backup back and confirm with
``git diff --quiet``. Hostile characters are built with chr(), never typed.
"""

import json
import os
import shutil
import sqlite3
import urllib.parse

import conftest
import pytest
from conftest import _blank_database, _seed_session_and_run, client_over

from backend import capture_setup, limits

HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409
HTTP_UNPROCESSABLE = 422

KEY_A = "synthetic-session-a"
KEY_B = "synthetic-session-b"
RLO = chr(0x202E)


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("sess_admin") / "template.db"
    con = _blank_database(path)
    a, _ = _seed_session_and_run(con, KEY_A)
    b, _ = _seed_session_and_run(con, KEY_B)
    con.commit()
    con.close()
    return {"path": path, "a": a, "b": b}


@pytest.fixture
def env(template_db, tmp_path):
    db = tmp_path / "work.db"
    shutil.copy(template_db["path"], db)
    with client_over(db, tmp_path) as client:
        yield {"client": client, "db": db, "a": template_db["a"], "b": template_db["b"]}


def _rows(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _tables(db):
    return {r[0] for r in _rows(db, "SELECT name FROM sqlite_master")}


def _patch(env, label, session_id=None, key=KEY_A, **extra):
    sid = env["a"] if session_id is None else session_id
    return env["client"].patch(
        f"/sessions/{sid}", json={"session_key": key, "label": label, **extra}
    )


def _stored(env, key=KEY_A):
    return _rows(
        env["db"], "SELECT label FROM session_label WHERE session_key = ?", (key,)
    )


def test_rename_sets_label(env):
    response = _patch(env, "ref-drive run (Tue)")
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["session_id"] == env["a"]
    assert body["session_key"] == KEY_A
    assert body["name"] == "synthetic"
    assert body["session_label"] == "ref-drive run (Tue)"
    assert _stored(env) == [("ref-drive run (Tue)",)]


def test_rename_leaves_name_and_key(env):
    before = _rows(
        env["db"], "SELECT name, session_key FROM session WHERE id = ?", (env["a"],)
    )
    assert _patch(env, "Something else").status_code == HTTP_OK
    after = _rows(
        env["db"], "SELECT name, session_key FROM session WHERE id = ?", (env["a"],)
    )
    assert before == after and before


def test_rename_overwrite_replaces_label(env):
    assert _patch(env, "first").status_code == HTTP_OK
    assert _patch(env, "second").status_code == HTTP_OK
    assert _stored(env) == [("second",)]


def test_rename_clear(env):
    assert _patch(env, "temporary").status_code == HTTP_OK
    response = _patch(env, "")
    assert response.status_code == HTTP_OK
    assert response.json()["session_label"] is None
    assert _stored(env) == []


@pytest.mark.parametrize(
    "bad",
    ["   ", "ok" + RLO + "no", "x" * (limits.MAX_NAME_CHARS + 1)],
    ids=["blank", "control", "too_long"],
)
def test_rename_refuses_unacceptable_label(env, bad):
    assert _patch(env, "kept").status_code == HTTP_OK
    response = _patch(env, bad)
    assert response.status_code == HTTP_UNPROCESSABLE, response.text
    assert response.json()["operand"] == "name"
    assert _stored(env) == [("kept",)]


def test_rename_stale_key(env):
    response = _patch(env, "x", key="not-the-live-key")
    assert response.status_code == HTTP_CONFLICT
    body = response.json()
    assert "error" in body and "tier" in body
    assert "not-the-live-key" in body["error"]
    assert "session_label" not in _tables(env["db"])


def test_rename_stale_key_is_the_other_sessions_key(env):
    response = _patch(env, "x", key=KEY_B)
    assert response.status_code == HTTP_CONFLICT
    assert "session_label" not in _tables(env["db"])


def test_rename_unknown_id_is_stale(env):
    response = _patch(env, "x", session_id=env["b"] + 1000)
    assert response.status_code == HTTP_CONFLICT


@pytest.mark.parametrize("bad_id", [0, 2**63])
def test_rename_out_of_range_id(env, bad_id):
    response = _patch(env, "x", session_id=bad_id)
    assert response.status_code == HTTP_NOT_FOUND
    assert response.json()["operand"] == "session_id"


def test_rename_strict_body(env):
    client, sid = env["client"], env["a"]
    url = f"/sessions/{sid}"
    assert (
        client.patch(
            url, json={"session_key": KEY_A, "label": "x", "extra": 1}
        ).status_code
        == HTTP_UNPROCESSABLE
    )
    assert (
        client.patch(url, json={"session_key": KEY_A, "label": 5}).status_code
        == HTTP_UNPROCESSABLE
    )
    assert (
        client.patch(url, json={"session_key": KEY_A}).status_code == HTTP_UNPROCESSABLE
    )
    repeated = f'{{"session_key": "{KEY_A}", "label": "a", "label": "b"}}'
    response = client.patch(
        url, content=repeated, headers={"content-type": "application/json"}
    )
    assert response.status_code == HTTP_UNPROCESSABLE
    assert "session_label" not in _tables(env["db"])


def test_rename_creates_tables_lazily(env):
    assert {"session_label", "session_tombstone"}.isdisjoint(_tables(env["db"]))
    assert env["client"].get("/sessions").status_code == HTTP_OK
    assert {"session_label", "session_tombstone"}.isdisjoint(_tables(env["db"]))
    assert _patch(env, "first write").status_code == HTTP_OK
    assert {"session_label", "session_tombstone"} <= _tables(env["db"])


# --- 17-06: the label is the display name in every view (SESS-06, D-397, D-416, D-423) -----


@pytest.fixture(scope="module")
def ref_pair(tmp_path_factory):
    """ref-drive + synthetic in one database; copied per test so a rename never leaks."""
    built = conftest.build_two_session_db(tmp_path_factory.mktemp("label_views"))
    return built["db"]


@pytest.fixture
def pair(ref_pair, tmp_path):
    db = tmp_path / "pair.db"
    shutil.copy(ref_pair, db)
    with client_over(db, tmp_path) as client:
        cards = client.get("/sessions").json()
        assert len(cards) == 2
        yield {"client": client, "db": db, "cards": cards}


def _all_q():
    from backend import query

    tree = {
        "v": 1,
        "match": "all",
        "groups": [
            {
                "match": "all",
                "conditions": [
                    {"field": "band", "op": "any_of", "value": list(query.BANDS)}
                ],
            }
        ],
    }
    return json.dumps(tree)


def _label(pair, card, label):
    response = pair["client"].patch(
        f"/sessions/{card['session_id']}",
        json={"session_key": card["session_key"], "label": label},
    )
    assert response.status_code == HTTP_OK, response.text


def test_rename_label_in_every_view(pair):
    from backend import queries

    client = pair["client"]
    target, other = pair["cards"][0], pair["cards"][1]
    engine_name, other_name = target["name"], other["name"]
    label = "ref-drive run (Tue)"
    _label(pair, target, label)
    key, sid = target["session_key"], target["session_id"]

    cards = {c["session_key"]: c for c in client.get("/sessions").json()}
    assert cards[key]["name"] == label
    assert cards[other["session_key"]]["name"] == other_name
    assert client.get(f"/sessions/{sid}").json()["card"]["name"] == label
    assert client.get(f"/sessions/{sid}/pqc").json()["name"] == label

    fields = client.get("/query/fields").json()
    by_key = {s["session_key"]: s["name"] for s in fields["sessions"]}
    assert by_key[key] == label
    assert by_key[other["session_key"]] == other_name

    page = client.get("/query", params={"q": _all_q(), "limit": "200"}).json()
    names = {r["session_key"]: r["session_name"] for r in page["rows"]}
    assert names[key] == label

    bssid = next(r["bssid"] for r in page["rows"] if r["session_key"] == key)
    detail = client.get(f"/networks/{bssid}").json()
    obs = {o["session_key"]: o["session_name"] for o in detail["observations"]}
    assert obs[key] == label

    csv_text = client.get("/query/export", params={"q": _all_q()}).text
    assert label in csv_text

    scope = queries.resolve_scope(
        str(pair["db"]), {"kind": "sessions", "sessions": [key]}
    )
    assert scope["sessions"][0]["name"] == label
    assert engine_name != label


def test_rename_card_session_label(pair):
    client = pair["client"]
    target = pair["cards"][0]
    assert target["session_label"] is None
    _label(pair, target, "Tuesday")
    card = client.get(f"/sessions/{target['session_id']}").json()["card"]
    assert card["session_label"] == "Tuesday"
    assert card["name"] == "Tuesday"
    _label(pair, target, "")
    card = client.get(f"/sessions/{target['session_id']}").json()["card"]
    assert card["session_label"] is None
    assert card["name"] == target["name"]


def test_no_label_table_is_read_only(pair):
    client = pair["client"]
    assert "session_label" not in _tables(pair["db"])
    assert client.get("/sessions").status_code == HTTP_OK
    assert client.get("/query", params={"q": _all_q()}).status_code == HTTP_OK
    assert client.get("/query/fields").status_code == HTTP_OK
    assert "session_label" not in _tables(pair["db"])


def _first_session_key(client, direction):
    page = client.get(
        "/query", params={"q": _all_q(), "sort": "session", "dir": direction}
    ).json()
    return page["rows"][0]["session_key"]


def test_session_sort_label(pair):
    client = pair["client"]
    by_name = sorted(pair["cards"], key=lambda c: c["name"])
    early, late = by_name[0], by_name[1]
    assert _first_session_key(client, "asc") == early["session_key"]
    # Labels invert the engine-name order: the later name gets the earlier label.
    _label(pair, late, "A first")
    _label(pair, early, "Z last")
    assert _first_session_key(client, "asc") == late["session_key"]
    assert _first_session_key(client, "desc") == early["session_key"]


def test_summary_snapshots_kept(env, tmp_path):
    body = env["client"].get("/summary").json()
    assert body["snapshots_kept"] == limits.SNAPSHOTS_KEPT
    assert isinstance(body["snapshots_kept"], int)
    blank = tmp_path / "blank.db"
    with client_over(blank, tmp_path) as client:
        empty = client.get("/summary").json()
    assert empty["snapshots_kept"] == limits.SNAPSHOTS_KEPT


# --- 17-08: POST /sessions/delete (SESS-07, SESS-09, SESS-11; D-398, D-401, D-402, D-408, D-411, D-422) --


@pytest.fixture(scope="module")
def del_template(tmp_path_factory):
    """ref-drive + synthetic, built once; every delete row works on its own copy."""
    return conftest.build_two_session_db(tmp_path_factory.mktemp("del_template"))


@pytest.fixture
def dpair(del_template, tmp_path):
    db = tmp_path / "pair.db"
    shutil.copy(del_template["db"], db)
    with client_over(db, tmp_path) as client:
        cards = client.get("/sessions").json()
        by_key = {c["session_key"]: c for c in cards}
        yield {
            "client": client,
            "db": db,
            "tmp": tmp_path,
            "ref_drive": by_key[del_template["first_key"]],
            "synth": by_key[del_template["second_key"]],
            "folders": [del_template["first_folder"], del_template["second_folder"]],
        }


def _ref(card):
    return {"id": card["session_id"], "session_key": card["session_key"]}


def _delete(env, *cards, **extra):
    return env["client"].post(
        "/sessions/delete", json={"sessions": [_ref(c) for c in cards], **extra}
    )


def _snapshots(db):
    return sorted(p.name for p in db.parent.glob(db.name + ".prowl-bak-*"))


def _scoped_tables():
    import cli
    import prowl_beacons
    from backend import capture_setup

    return [*prowl_beacons.DELETE_ORDER, *capture_setup.DELETE_ORDER, *cli.DELETE_ORDER]


def _scoped_count(db, session_id):
    total = 0
    present = {r[0] for r in _rows(db, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in _scoped_tables():
        if table not in present:
            continue
        total += _rows(
            db, f"SELECT count(*) FROM {table} WHERE session_id = ?", (session_id,)
        )[0][0]
    return total


def _folder_digest(folders):
    import hashlib
    import pathlib

    digest = {}
    for folder in folders:
        for path in sorted(pathlib.Path(folder).rglob("*")):
            if path.is_file():
                digest[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def test_delete_removes_rows(dpair):
    synth, ref_drive = dpair["synth"], dpair["ref_drive"]
    db = dpair["db"]
    synth_only = _rows(
        db,
        "SELECT bssid FROM ap_session WHERE session_id = ? AND bssid NOT IN"
        " (SELECT bssid FROM ap_session WHERE session_id != ?)",
        (synth["session_id"], synth["session_id"]),
    )
    shared = _rows(
        db,
        "SELECT bssid FROM ap_session WHERE session_id = ? AND bssid IN"
        " (SELECT bssid FROM ap_session WHERE session_id = ?)",
        (synth["session_id"], ref_drive["session_id"]),
    )
    assert shared
    assert _scoped_count(db, synth["session_id"]) > 0
    response = _delete(dpair, synth)
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["deleted"] == [
        {
            "session_id": synth["session_id"],
            "session_key": synth["session_key"],
            "display_name": synth["name"],
        }
    ]
    assert _scoped_count(db, synth["session_id"]) == 0
    assert _rows(db, "SELECT count(*) FROM session WHERE id = ?", (synth["session_id"],)) == [(0,)]
    for (bssid,) in synth_only:
        assert _rows(db, "SELECT count(*) FROM ap WHERE bssid = ?", (bssid,)) == [(0,)]
    for (bssid,) in shared:
        assert _rows(db, "SELECT count(*) FROM ap WHERE bssid = ?", (bssid,)) == [(1,)]
    assert _scoped_count(db, ref_drive["session_id"]) > 0


def test_delete_removes_recomputes(dpair):
    db = dpair["db"]
    shared = [
        r[0]
        for r in _rows(
            db,
            "SELECT bssid FROM ap_session WHERE session_id = ? AND bssid IN"
            " (SELECT bssid FROM ap_session WHERE session_id = ?)",
            (dpair["synth"]["session_id"], dpair["ref_drive"]["session_id"]),
        )
    ]
    assert shared
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    for bssid in shared:
        got = _rows(db, "SELECT first_seen_utc, last_seen_utc FROM ap WHERE bssid = ?", (bssid,))
        want = _rows(
            db,
            "SELECT min(first_seen_utc), max(last_seen_utc) FROM ap_session WHERE bssid = ?",
            (bssid,),
        )
        assert got == want


def test_delete_capture_files_untouched(dpair):
    before = _folder_digest(dpair["folders"])
    assert before
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    assert _folder_digest(dpair["folders"]) == before


def test_delete_snapshot_taken(dpair):
    assert _snapshots(dpair["db"]) == []
    response = _delete(dpair, dpair["synth"])
    assert response.status_code == HTTP_OK, response.text
    snaps = _snapshots(dpair["db"])
    assert len(snaps) == 1
    body = response.json()
    assert body["snapshot"] == snaps[0]
    assert body["snapshots_kept"] == limits.SNAPSHOTS_KEPT
    snap = dpair["db"].parent / snaps[0]
    con = sqlite3.connect(f"file:{snap}?mode=ro", uri=True)
    try:
        held = con.execute(
            "SELECT count(*) FROM session WHERE id = ?", (dpair["synth"]["session_id"],)
        ).fetchone()[0]
    finally:
        con.close()
    assert held == 1


def test_delete_prunes(dpair):
    db = dpair["db"]
    for i in range(limits.SNAPSHOTS_KEPT):
        planted = db.parent / f"{db.name}.prowl-bak-20200101T00000{i}.000000Z"
        planted.write_bytes(b"")
    assert len(_snapshots(db)) == limits.SNAPSHOTS_KEPT
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    assert len(_snapshots(db)) == limits.SNAPSHOTS_KEPT


def test_delete_tombstone_written(dpair):
    from backend import session_admin

    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    rows = _rows(dpair["db"], "SELECT id, session_key, label, deleted_utc FROM session_tombstone")
    assert len(rows) == 1
    sid, key, label, when = rows[0]
    assert (sid, key) == (dpair["synth"]["session_id"], dpair["synth"]["session_key"])
    assert label == dpair["synth"]["name"]
    assert when.endswith("Z") and "T" in when
    assert len(when) == len(session_admin._utc_now_iso())


def test_delete_tombstone_carries_the_label(dpair):
    card = dpair["synth"]
    assert (
        dpair["client"]
        .patch(
            f"/sessions/{card['session_id']}",
            json={"session_key": card["session_key"], "label": "Friday loop"},
        )
        .status_code
        == HTTP_OK
    )
    assert _delete(dpair, card).status_code == HTTP_OK
    assert _rows(dpair["db"], "SELECT label FROM session_tombstone") == [("Friday loop",)]


def test_delete_clears_label(dpair):
    card = dpair["synth"]
    dpair["client"].patch(
        f"/sessions/{card['session_id']}",
        json={"session_key": card["session_key"], "label": "Friday loop"},
    )
    assert _rows(dpair["db"], "SELECT count(*) FROM session_label") == [(1,)]
    assert _delete(dpair, card).status_code == HTTP_OK
    assert _rows(dpair["db"], "SELECT count(*) FROM session_label") == [(0,)]


def test_delete_ingest_in_flight(dpair):
    from backend.db import ingest_lock

    with ingest_lock() as acquired:
        assert acquired
        response = _delete(dpair, dpair["synth"])
    assert response.status_code == HTTP_CONFLICT, response.text
    body = response.json()
    assert set(body) == {"error", "tier", "name"}
    assert body["error"] == "An ingest is running. Wait for it to finish, then delete again."
    assert _snapshots(dpair["db"]) == []
    assert _rows(
        dpair["db"], "SELECT count(*) FROM session WHERE id = ?", (dpair["synth"]["session_id"],)
    ) == [(1,)]


def test_delete_stale_key(dpair):
    stale = {"session_id": dpair["synth"]["session_id"], "session_key": "not-the-live-key"}
    response = _delete(dpair, stale)
    assert response.status_code == HTTP_CONFLICT, response.text
    assert "not-the-live-key" in response.json()["error"]
    assert _snapshots(dpair["db"]) == []
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(2,)]


def test_batch_delete_two(dpair):
    response = _delete(dpair, dpair["ref_drive"], dpair["synth"])
    assert response.status_code == HTTP_OK, response.text
    assert [d["session_id"] for d in response.json()["deleted"]] == [
        dpair["ref_drive"]["session_id"],
        dpair["synth"]["session_id"],
    ]
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(0,)]
    assert _rows(dpair["db"], "SELECT count(*) FROM ap") == [(0,)]
    assert len(_snapshots(dpair["db"])) == 1
    assert _rows(dpair["db"], "SELECT count(*) FROM session_tombstone") == [(2,)]


def test_batch_stale_second_pair(dpair):
    stale = {"session_id": dpair["synth"]["session_id"], "session_key": "stale"}
    response = _delete(dpair, dpair["ref_drive"], stale)
    assert response.status_code == HTTP_CONFLICT, response.text
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(2,)]
    assert _snapshots(dpair["db"]) == []


def test_batch_rollback(dpair, monkeypatch):
    from backend import session_admin

    real = session_admin._tombstone_writer

    def boom(rows, keys):
        def inside(con):
            con.execute(
                "INSERT INTO session_tombstone (id, session_key, label, deleted_utc)"
                " VALUES (?, ?, ?, ?)",
                rows[0],
            )
            raise RuntimeError("second tombstone row fails")

        return inside

    monkeypatch.setattr(session_admin, "_tombstone_writer", boom)
    assert real is not boom
    before = {c["session_id"]: _scoped_count(dpair["db"], c["session_id"]) for c in (dpair["ref_drive"], dpair["synth"])}
    response = _delete(dpair, dpair["ref_drive"], dpair["synth"])
    assert response.status_code == 500
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(2,)]
    assert _rows(dpair["db"], "SELECT count(*) FROM session_tombstone") == [(0,)]
    for sid, count in before.items():
        assert _scoped_count(dpair["db"], sid) == count


def test_batch_body_limits(dpair):
    client = dpair["client"]
    ref = _ref(dpair["synth"])

    def post(body):
        return client.post("/sessions/delete", json=body)

    assert post({"sessions": []}).status_code == HTTP_UNPROCESSABLE
    assert post({"sessions": [ref, ref]}).status_code == HTTP_UNPROCESSABLE
    many = [{"id": i + 1, "session_key": f"k{i}"} for i in range(limits.MAX_SCOPE_SESSIONS + 1)]
    assert post({"sessions": many}).status_code == HTTP_UNPROCESSABLE
    assert post({"sessions": [ref], "extra": 1}).status_code == HTTP_UNPROCESSABLE
    assert post({"sessions": [{**ref, "extra": 1}]}).status_code == HTTP_UNPROCESSABLE
    assert post({"sessions": [{"id": "1", "session_key": "k"}]}).status_code == HTTP_UNPROCESSABLE
    assert post({}).status_code == HTTP_UNPROCESSABLE
    out = post({"sessions": [{"id": 2**63, "session_key": "k"}]})
    assert out.status_code == HTTP_NOT_FOUND
    assert out.json()["operand"] == "session_id"
    repeated = '{"sessions": [], "sessions": []}'
    response = client.post(
        "/sessions/delete", content=repeated, headers={"content-type": "application/json"}
    )
    assert response.status_code == HTTP_UNPROCESSABLE
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(2,)]
    assert _snapshots(dpair["db"]) == []


def test_delete_requires_local_origin(dpair):
    response = dpair["client"].post(
        "/sessions/delete",
        json={"sessions": [_ref(dpair["synth"])]},
        headers={"origin": "http://evil.example"},
    )
    assert response.status_code == 403
    assert _rows(dpair["db"], "SELECT count(*) FROM session") == [(2,)]


def test_delete_pair_reverified_in_transaction(dpair, monkeypatch):
    import cli
    from backend import session_admin

    real = cli.backup_database
    db, synth = dpair["db"], dpair["synth"]

    def backup_then_swap(path):
        snap = real(path)
        con = sqlite3.connect(str(path))
        try:
            con.execute(
                "UPDATE session SET session_key = 'swapped-by-a-terminal-writer' WHERE id = ?",
                (synth["session_id"],),
            )
            con.commit()
        finally:
            con.close()
        return snap

    monkeypatch.setattr(session_admin.cli, "backup_database", backup_then_swap)
    before = _scoped_count(db, synth["session_id"])
    response = _delete(dpair, synth)
    assert response.status_code == HTTP_CONFLICT, response.text
    assert _scoped_count(db, synth["session_id"]) == before
    assert _rows(db, "SELECT count(*) FROM session WHERE id = ?", (synth["session_id"],)) == [(1,)]
    assert _rows(db, "SELECT count(*) FROM session_tombstone") == [(0,)]


def test_delete_unknown_beacon_schema(dpair):
    con = sqlite3.connect(dpair["db"])
    con.execute("UPDATE beacon_schema SET version = 99")
    con.commit()
    con.close()
    synth = dpair["synth"]
    before = _scoped_count(dpair["db"], synth["session_id"])
    response = _delete(dpair, synth)
    assert response.status_code == 500, response.text
    assert response.json()["error"].startswith("cannot delete:")
    assert "cannot replace:" not in response.text
    assert _rows(dpair["db"], "SELECT count(*) FROM session WHERE id = ?", (synth["session_id"],)) == [(1,)]
    assert _scoped_count(dpair["db"], synth["session_id"]) == before


# --- 17-09: POST /sessions/impact (SESS-08, SESS-11; D-400, D-417) ----------------------


def _impact(env, *cards):
    return env["client"].post("/sessions/impact", json={"sessions": [_ref(c) for c in cards]})


def _served_aps(db):
    return _rows(
        db,
        "SELECT count(*) FROM ap a WHERE a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
    )[0][0]


def test_impact_matches_delete(dpair):
    db = dpair["db"]
    synth = dpair["synth"]
    before = _served_aps(db)
    before_clients = _rows(db, "SELECT count(*) FROM client")[0][0]
    total = _rows(
        db,
        "SELECT count(DISTINCT a.bssid) FROM ap_session a WHERE a.session_id = ?"
        " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
        (synth["session_id"],),
    )[0][0]
    response = _impact(dpair, synth)
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["networks"]["total"] == total
    assert body["networks"]["kept"] == total - body["networks"]["removed"]
    assert _delete(dpair, synth).status_code == HTTP_OK
    assert before - _served_aps(db) == body["networks"]["removed"]
    assert before_clients - _rows(db, "SELECT count(*) FROM client")[0][0] == body["clients"]["removed"]


def test_impact_clients_split(dpair):
    db = dpair["db"]
    ref_drive = dpair["ref_drive"]
    body = _impact(dpair, ref_drive).json()
    clients = body["clients"]
    total = _rows(
        db,
        "SELECT count(DISTINCT mac) FROM client_session WHERE session_id = ?",
        (ref_drive["session_id"],),
    )[0][0]
    assert clients["total"] == total
    assert clients["kept"] == total - clients["removed"]
    assert clients["removed"] > 0


@pytest.fixture(scope="module")
def shared_template(tmp_path_factory):
    return conftest.build_shared_bssid_two_session_db(tmp_path_factory.mktemp("shared_imp"))


def test_impact_outside_selection(shared_template, tmp_path):
    db = tmp_path / "shared.db"
    shutil.copy(shared_template, db)
    with client_over(db, tmp_path) as client:
        cards = client.get("/sessions").json()
        refs = [_ref(c) for c in cards]
        one = client.post("/sessions/impact", json={"sessions": refs[:1]}).json()
        both = client.post("/sessions/impact", json={"sessions": refs}).json()
    assert one["networks"]["total"] > 0
    assert one["networks"]["removed"] == 0
    assert one["networks"]["kept"] == one["networks"]["total"]
    assert both["networks"]["kept"] == 0
    assert both["networks"]["removed"] == both["networks"]["total"]


def test_impact_stale_pair(dpair):
    db = dpair["db"]
    stale = {"id": dpair["synth"]["session_id"], "session_key": "not-the-key"}
    con = sqlite3.connect(db)
    master = con.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall()
    con.close()
    response = dpair["client"].post("/sessions/impact", json={"sessions": [stale]})
    assert response.status_code == HTTP_CONFLICT
    con = sqlite3.connect(db)
    assert con.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall() == master
    con.close()
    assert _snapshots(db) == []


def test_impact_snapshots_kept_and_names(dpair):
    synth = dpair["synth"]
    r = dpair["client"].patch(
        f"/sessions/{synth['session_id']}",
        json={"session_key": synth["session_key"], "label": "Pretty name"},
    )
    assert r.status_code == HTTP_OK, r.text
    body = _impact(dpair, synth, dpair["ref_drive"]).json()
    assert body["snapshots_kept"] == limits.SNAPSHOTS_KEPT
    names = {s["session_id"]: s["display_name"] for s in body["sessions"]}
    assert names[synth["session_id"]] == "Pretty name"
    assert names[dpair["ref_drive"]["session_id"]] == dpair["ref_drive"]["name"]
    assert body["references"] == {"reports": [], "saved_queries": []}


# --- GET /sessions/{id}/link (17-10, SESS-10, D-403) -----------------------------------------


def _abc(tmp_path):
    """``(ingest, a, b)``: A and B ingested into one database; ``a``/``b`` are (id, key)."""
    ingest = conftest.build_abc_dbs(tmp_path)
    a = ingest("alpha")
    b = ingest("bravo")
    return ingest, a, b


def _link(client, session_id, k=None):
    url = f"/sessions/{session_id}/link"
    if k is not None:
        url += "?" + urllib.parse.urlencode({"k": k})
    return client.get(url)


def _delete_ref(client, session_id, key):
    r = client.post(
        "/sessions/delete", json={"sessions": [{"id": session_id, "session_key": key}]}
    )
    assert r.status_code == HTTP_OK, r.text
    return r.json()


def _name_of(db, session_id):
    return _rows(db, "SELECT name FROM session WHERE id = ?", (session_id,))[0][0]


def test_link_abc_deleted_never_c(tmp_path):
    ingest, _a, b = _abc(tmp_path)
    db = ingest.db
    with client_over(db, tmp_path) as client:
        b_name = _name_of(db, b[0])
        _delete_ref(client, b[0], b[1])
        c = ingest("charlie")
        assert c[0] == b[0]
        r = _link(client, b[0], b[1])
        assert r.status_code == HTTP_OK, r.text
        body = r.json()
        assert body["state"] == "deleted"
        assert body["session"] is None
        assert body["tombstone"]["session_key"] == b[1]
        assert body["tombstone"]["label"] == b_name
        assert c[1] not in r.text
        assert "charlie" not in r.text


def test_link_abc_legacy_interstitial(tmp_path):
    ingest, _a, b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        _delete_ref(client, b[0], b[1])
        c = ingest("charlie")
        assert c[0] == b[0]
        body = _link(client, b[0]).json()
        assert body["state"] == "interstitial"
        assert body["session"]["session_key"] == c[1]
        assert body["tombstone"]["session_key"] == b[1]


def test_link_abc_current_live(tmp_path):
    ingest, _a, b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        _delete_ref(client, b[0], b[1])
        c = ingest("charlie")
        assert c[0] == b[0]
        body = _link(client, b[0], c[1]).json()
        assert body["state"] == "live"
        assert body["session"]["session_key"] == c[1]


def test_link_reingested_moved(tmp_path):
    ingest, _a, b = _abc(tmp_path)
    db = ingest.db
    with client_over(db, tmp_path) as client:
        _delete_ref(client, b[0], b[1])
        a2 = ingest("alpha2")
        assert a2[0] == b[0]
        b2 = ingest("bravo")
        assert b2[1] == b[1] and b2[0] != b[0]
        body = _link(client, b[0], b[1]).json()
        assert body["state"] == "moved"
        assert body["session"]["session_id"] == b2[0]
    assert _rows(db, "SELECT count(*) FROM session_tombstone")[0][0] == 1


def test_link_replace_moved(tmp_path):
    import cli

    ingest, a, _b = _abc(tmp_path)
    db = ingest.db
    code = cli.main(
        ["ingest", str(tmp_path / "alpha"), "--db", db, "--name", "alpha", "--replace"]
    )
    assert code == 0
    new_id = _rows(db, "SELECT id FROM session WHERE session_key = ?", (a[1],))[0][0]
    assert new_id != a[0]
    with client_over(db, tmp_path) as client:
        body = _link(client, a[0], a[1]).json()
        assert body["state"] == "moved"
        assert body["session"]["session_id"] == new_id
        assert body["tombstone"] is None


def test_link_untouched_live(tmp_path):
    ingest, a, _b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        for k in (None, a[1]):
            body = _link(client, a[0], k).json()
            assert body["state"] == "live"
            assert body["session"]["session_key"] == a[1]


def test_link_missing(tmp_path):
    ingest, _a, _b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        for k in (None, "never-seen-key"):
            body = _link(client, 99999, k).json()
            assert body["state"] == "missing"
            assert body["session"] is None and body["tombstone"] is None
        assert _link(client, 2**70).json()["state"] == "missing"


def test_link_mismatch_unknown_key(tmp_path):
    ingest, a, _b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        r = _link(client, a[0], "a-key-that-never-existed")
        body = r.json()
        assert body["state"] == "mismatch"
        assert body["session"] is None and body["tombstone"] is None
        assert a[1] not in r.text
        assert "alpha" not in r.text


def test_link_mismatch_after_restore(tmp_path):
    import cli

    ingest, _a, b = _abc(tmp_path)
    db = ingest.db
    with client_over(db, tmp_path) as client:
        snap = _delete_ref(client, b[0], b[1])["snapshot"]
        c = ingest("charlie")
        assert c[0] == b[0]
    cli.restore_database(str(tmp_path / snap), db)
    with client_over(db, tmp_path) as client:
        r = _link(client, b[0], c[1])
        body = r.json()
        assert body["state"] == "mismatch"
        assert body["session"] is None and body["tombstone"] is None
        assert b[1] not in r.text
        assert "bravo" not in r.text


def test_link_deleted_carries_db(tmp_path):
    ingest, _a, b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        _delete_ref(client, b[0], b[1])
        body = _link(client, b[0], b[1]).json()
    assert body["state"] == "deleted"
    assert body["db"] == os.path.realpath(ingest.db)


def test_link_no_tombstone_table_read_only(tmp_path):
    ingest, a, _b = _abc(tmp_path)
    before = _tables(ingest.db)
    with client_over(ingest.db, tmp_path) as client:
        assert _link(client, a[0], a[1]).json()["state"] == "live"
        assert _link(client, 99999, "x").json()["state"] == "missing"
    # Startup backfills the setup side tables (21-05, D-537); nothing else may appear.
    assert _tables(ingest.db) == before | set(capture_setup.DELETE_ORDER) | {"setup_schema"}
    assert "session_tombstone" not in before


def test_link_bad_k(tmp_path):
    ingest, a, _b = _abc(tmp_path)
    with client_over(ingest.db, tmp_path) as client:
        lone = client.get(f"/sessions/{a[0]}/link?k=%ED%A0%80")
        long = _link(client, a[0], "x" * (limits.MAX_SCOPE_BYTES + 1))
        twice = client.get(f"/sessions/{a[0]}/link?k=a&k=b")
    # Starlette decodes a percent-encoded lone surrogate to U+FFFD before the handler runs,
    # so it arrives as valid text that matches nothing; the handler's _text_ok guard is the
    # backstop. The row asserts it is never a 500 and never names the session at the id.
    assert lone.status_code == HTTP_OK
    assert lone.json()["state"] == "mismatch" and lone.json()["session"] is None
    for r in (long, twice):
        assert r.status_code == HTTP_UNPROCESSABLE, r.text
        assert r.json()["operand"] == "k"


# --- refusals name the deletion (17-11, SESS-10, SESS-08; D-400, D-406) -----------------------

VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}


def _session_tree(*keys):
    conds = [{"field": "session", "op": "is", "value": k} for k in keys]
    return json.dumps({"v": 1, "match": "all", "groups": [{"match": "any", "conditions": conds}]})


def _make_report(db, name, scope_keys, saved_ids=()):
    from backend import reports

    sections = [{"type": "query", "saved_query_id": s, "heading": None} for s in saved_ids]
    sections.append({"type": "summary"})
    definition = {
        "v": 1,
        "default_scope": {"kind": "sessions", "sessions": list(scope_keys)},
        "sections": sections,
    }
    return reports.create_report(db, name, json.dumps(definition))["id"]


def _make_saved(db, name, *keys):
    from backend import saved_queries

    return saved_queries.create_saved(db, name, _session_tree(*keys), VIEW)["id"]


def _tomb(db, key):
    row = _rows(
        db,
        "SELECT session_key, label, deleted_utc FROM session_tombstone"
        " WHERE session_key = ? ORDER BY tombstone_id DESC LIMIT 1",
        (key,),
    )[0]
    return {"session_key": row[0], "label": row[1], "deleted_utc": row[2]}


def test_refusal_names_deletion_report_run(dpair):
    db = str(dpair["db"])
    rid = _make_report(db, "Route audit", [dpair["synth"]["session_key"]])
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    tomb = _tomb(db, dpair["synth"]["session_key"])
    r = dpair["client"].get(f"/reports/{rid}/run")
    assert r.status_code == HTTP_UNPROCESSABLE, r.text
    body = r.json()
    assert "Route audit" in body["error"]
    assert tomb["label"] in body["error"]
    assert "was deleted on" in body["error"]
    assert body["deleted"] == tomb


def test_refusal_names_deletion_report_detail(dpair):
    db = str(dpair["db"])
    rid = _make_report(db, "Route audit", [dpair["synth"]["session_key"]])
    _delete(dpair, dpair["synth"])
    tomb = _tomb(db, dpair["synth"]["session_key"])
    body = dpair["client"].get(f"/reports/{rid}").json()
    assert body["valid"] is False
    assert "was deleted on" in body["refusal"]["error"]
    assert body["refusal"]["deleted"] == tomb


def test_refusal_names_deletion_saved_query(dpair):
    db = str(dpair["db"])
    sid = _make_saved(db, "Synth only", dpair["synth"]["session_key"])
    _delete(dpair, dpair["synth"])
    tomb = _tomb(db, dpair["synth"]["session_key"])
    body = dpair["client"].get(f"/saved-queries/{sid}").json()
    assert body["valid"] is False
    assert "was deleted on" in body["refusal"]["error"]
    assert body["refusal"]["deleted"] == tomb


def _forget_tombstones(db):
    """Make a deleted key read as one that was never tombstoned (a pre-17 delete)."""
    con = sqlite3.connect(db)
    try:
        con.execute("DELETE FROM session_tombstone")
        con.commit()
    finally:
        con.close()


def test_refusal_legacy_no_tombstone(dpair):
    db = str(dpair["db"])
    key = dpair["synth"]["session_key"]
    rid = _make_report(db, "Legacy", [key])
    sid = _make_saved(db, "Legacy q", key)
    _delete(dpair, dpair["synth"])
    _forget_tombstones(db)
    run = dpair["client"].get(f"/reports/{rid}/run")
    assert run.status_code == HTTP_UNPROCESSABLE
    assert "names no session" in run.json()["error"]
    assert run.json().get("deleted") is None
    detail = dpair["client"].get(f"/reports/{rid}").json()
    assert detail["refusal"].get("deleted") is None
    saved = dpair["client"].get(f"/saved-queries/{sid}").json()
    assert saved["refusal"].get("deleted") is None
    assert "was deleted on" not in saved["refusal"]["error"]


def _explicit(scope):
    return urllib.parse.quote(json.dumps(scope), safe="")


def _sessions_scope(*keys):
    return {"kind": "sessions", "sessions": list(keys)}


@pytest.mark.parametrize("route", ["run", "export"])
def test_refusal_names_deletion_report_explicit_scope(dpair, route):
    db = str(dpair["db"])
    ref_drive, synth = dpair["ref_drive"]["session_key"], dpair["synth"]["session_key"]
    rid = _make_report(db, "Route audit", [ref_drive])
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    tomb = _tomb(db, synth)
    q = _explicit(_sessions_scope(ref_drive, synth))
    r = dpair["client"].get(f"/reports/{rid}/{route}?scope={q}")
    assert r.status_code == HTTP_UNPROCESSABLE, r.text
    body = r.json()
    assert "Route audit" in body["error"]
    assert tomb["label"] in body["error"]
    assert "was deleted on" in body["error"]
    assert body["operand"] == "scope.sessions[1]"
    assert body["deleted"] == tomb
    assert synth not in body["error"]


@pytest.mark.parametrize("route", ["run", "export"])
def test_refusal_names_deletion_report_explicit_compare_to(dpair, route):
    db = str(dpair["db"])
    ref_drive, synth = dpair["ref_drive"]["session_key"], dpair["synth"]["session_key"]
    rid = _make_report(db, "Route audit", [ref_drive])
    assert _delete(dpair, dpair["synth"]).status_code == HTTP_OK
    tomb = _tomb(db, synth)
    q = _explicit(_sessions_scope(ref_drive))
    c = _explicit(_sessions_scope(synth))
    r = dpair["client"].get(f"/reports/{rid}/{route}?scope={q}&compare_to={c}")
    assert r.status_code == HTTP_UNPROCESSABLE, r.text
    body = r.json()
    assert "was deleted on" in body["error"]
    assert tomb["label"] in body["error"]
    assert body["operand"] == "compare_to.sessions[0]"
    assert body["deleted"] == tomb


@pytest.mark.parametrize("route", ["run", "export"])
def test_refusal_explicit_scope_unknown_key_before_deleted_key(dpair, route):
    """A never-existed key first, a deleted drive second: the deletion refusal still wins."""
    db = str(dpair["db"])
    ref_drive, synth = dpair["ref_drive"]["session_key"], dpair["synth"]["session_key"]
    rid = _make_report(db, "Route audit", [ref_drive])
    _delete(dpair, dpair["synth"])
    tomb = _tomb(db, synth)
    q = _explicit(_sessions_scope("0" * 16, synth))
    r = dpair["client"].get(f"/reports/{rid}/{route}?scope={q}")
    assert r.status_code == HTTP_UNPROCESSABLE, r.text
    body = r.json()
    assert body["operand"] == "scope.sessions[0]"
    assert body["deleted"] == tomb
    assert "was deleted on" in body["error"]


@pytest.mark.parametrize("route", ["run", "export"])
def test_refusal_legacy_no_tombstone_explicit_scope(dpair, route):
    db = str(dpair["db"])
    ref_drive, synth = dpair["ref_drive"]["session_key"], dpair["synth"]["session_key"]
    rid = _make_report(db, "Legacy", [ref_drive])
    _delete(dpair, dpair["synth"])
    _forget_tombstones(db)
    q = _explicit(_sessions_scope(ref_drive, synth))
    r = dpair["client"].get(f"/reports/{rid}/{route}?scope={q}")
    assert r.status_code == HTTP_UNPROCESSABLE, r.text
    assert "names no session" in r.json()["error"]
    assert "was deleted on" not in r.json()["error"]
    assert r.json().get("deleted") is None


def test_query_fields_deleted_sessions(dpair):
    client = dpair["client"]
    assert client.get("/query/fields").json()["deleted_sessions"] == []
    _delete(dpair, dpair["synth"])
    tomb = _tomb(str(dpair["db"]), dpair["synth"]["session_key"])
    assert client.get("/query/fields").json()["deleted_sessions"] == [tomb]
    # a key that is live again is no longer listed
    con = sqlite3.connect(dpair["db"])
    try:
        con.execute(
            "INSERT INTO session (session_key, name, ingested_utc)"
            " VALUES (?, 'back', '2026-01-01T00:00:00Z')",
            (tomb["session_key"],),
        )
        con.commit()
    except sqlite3.Error:
        con.close()
        pytest.skip("cannot synthesise a live row for the same key here")
    con.close()
    assert client.get("/query/fields").json()["deleted_sessions"] == []


def test_refusal_no_cascade_edit(dpair):
    db = str(dpair["db"])
    key = dpair["synth"]["session_key"]
    rid = _make_report(db, "Route audit", [key])
    sid = _make_saved(db, "Synth only", key)

    def stored():
        return (
            _rows(db, "SELECT definition FROM report WHERE id = ?", (rid,)),
            _rows(db, "SELECT * FROM saved_query WHERE id = ?", (sid,)),
        )

    before = stored()
    _delete(dpair, dpair["synth"])
    dpair["client"].get(f"/reports/{rid}/run")
    dpair["client"].get(f"/reports/{rid}")
    dpair["client"].get(f"/saved-queries/{sid}")
    assert stored() == before


def test_refusal_names_deletion_report_section(dpair):
    db = str(dpair["db"])
    t_key = dpair["ref_drive"]["session_key"]
    s_key = dpair["synth"]["session_key"]
    gone = _make_saved(db, "Synth only", s_key)
    fine = _make_saved(db, "ref-drive only", t_key)
    rid = _make_report(db, "Sections", [t_key], saved_ids=[gone, fine])
    _delete(dpair, dpair["synth"])
    tomb = _tomb(db, s_key)
    r = dpair["client"].get(f"/reports/{rid}/run")
    assert r.status_code == HTTP_OK, r.text
    sections = [s for s in r.json()["sections"] if s["type"] == "query"]
    side = sections[0]["a"]
    assert side["status"] == "refused"
    refusal = side["refusal"]
    assert "Synth only" in refusal["error"]
    assert tomb["label"] in refusal["error"]
    assert "was deleted on" in refusal["error"]
    assert refusal["kind"] == "invalid"
    assert refusal["deleted"] == tomb
    assert sections[1]["a"]["status"] != "refused"


def test_refusal_section_legacy_no_tombstone(dpair):
    db = str(dpair["db"])
    t_key = dpair["ref_drive"]["session_key"]
    bad = _make_saved(db, "Never q", dpair["synth"]["session_key"])
    rid = _make_report(db, "Legacy sections", [t_key], saved_ids=[bad])
    _delete(dpair, dpair["synth"])
    _forget_tombstones(db)
    r = dpair["client"].get(f"/reports/{rid}/run")
    assert r.status_code == HTTP_OK, r.text
    side = next(s for s in r.json()["sections"] if s["type"] == "query")["a"]
    assert side["status"] == "refused"
    assert "was deleted on" not in side["refusal"]["error"]
    assert side["refusal"]["deleted"] is None
