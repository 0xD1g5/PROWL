"""The saved-query HTTP surface (10.1-12): D-261 routes, D-262 duplicates, D-272 re-validation.

Contract under test: six routes under ``/saved-queries``; strict JSON bodies (an extra
key is a refusal whose operand never reflects the caller's key); a duplicate name is a
422 with operand ``name`` carrying ``existing_id`` / ``existing_name``; every read
re-validates the stored query against the live session keys and reports ``valid`` and
the refusal rather than fixing it; a deleted session's key is never rematched by a later
session that reuses its numeric id.

Mutation discipline: back up backend/app.py to scratch, mutate, run, restore by copying
the backup back and confirm with ``cmp`` (PYTHONDONTWRITEBYTECODE=1 throughout).
"""

import json
import sqlite3

from conftest import (
    _blank_database,
    _seed_session_and_run,
    build_client,
    client_over,
)

HTTP_OK = 200
HTTP_CREATED = 201
HTTP_NO_CONTENT = 204
HTTP_NOT_FOUND = 404
HTTP_UNPROCESSABLE = 422

VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}
VIEW_2 = {"hide": [], "sort": "essid", "dir": "asc"}


def _q(*conditions):
    return json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": list(conditions)}]}
    )


GOOD_Q = _q({"field": "security", "op": "any_of", "value": ["wep", "open"]})
OTHER_Q = _q({"field": "security", "op": "any_of", "value": ["open"]})


def _save(client, name="Weak", q=GOOD_Q, view=VIEW):
    return client.post("/saved-queries", json={"name": name, "query": q, "view": view})


def _tables(path):
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    finally:
        con.close()


def _count(client):
    return len(client.get("/saved-queries").json())


def test_saved_listing_on_a_fresh_database_writes_nothing(tmp_path):
    with build_client(tmp_path) as client:
        response = client.get("/saved-queries")
        assert response.status_code == HTTP_OK
        assert response.json() == []
    assert "saved_query" not in _tables(tmp_path / "api.db")


def test_saved_post_then_list_and_get_round_trip(client):
    created = _save(client)
    assert created.status_code == HTTP_CREATED, created.text
    body = created.json()
    assert body["valid"] is True and body["refusal"] is None
    assert body["created_utc"].endswith("Z") and body["updated_utc"].endswith("Z")
    listed = client.get("/saved-queries").json()
    assert [(e["id"], e["name"]) for e in listed] == [(body["id"], "Weak")]
    assert listed[0]["updated_utc"].endswith("Z")
    got = client.get(f"/saved-queries/{body['id']}").json()
    assert got["view"] == VIEW
    assert json.loads(got["query"])["groups"][0]["conditions"][0]["field"] == "security"


def test_saved_duplicate_name_is_a_targetable_422(client):
    first = _save(client, name="Straße").json()
    response = _save(client, name="STRASSE", q=OTHER_Q)
    assert response.status_code == HTTP_UNPROCESSABLE
    body = response.json()
    assert body["operand"] == "name"
    assert body["existing_id"] == first["id"]
    assert body["existing_name"] == "Straße"
    assert _count(client) == 1


def test_saved_put_overwrites_query_and_view_and_keeps_the_name(client, monkeypatch):
    from backend import saved_queries

    ticks = iter([1000.0, 2000.0, 3000.0])
    monkeypatch.setattr(saved_queries, "_now", lambda: next(ticks))
    first = _save(client).json()
    response = client.put(
        f"/saved-queries/{first['id']}", json={"query": OTHER_Q, "view": VIEW_2}
    )
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["name"] == "Weak" and body["view"] == VIEW_2
    assert body["updated_utc"] > first["updated_utc"]
    assert body["created_utc"] == first["created_utc"]
    assert _count(client) == 1


def test_saved_patch_renames_and_a_taken_name_is_refused(client):
    a = _save(client, name="Alpha").json()
    b = _save(client, name="Beta", q=OTHER_Q).json()
    renamed = client.patch(f"/saved-queries/{a['id']}", json={"name": "Gamma"})
    assert renamed.status_code == HTTP_OK and renamed.json()["name"] == "Gamma"
    clash = client.patch(f"/saved-queries/{a['id']}", json={"name": "BETA"})
    assert clash.status_code == HTTP_UNPROCESSABLE
    assert clash.json()["operand"] == "name"
    assert clash.json()["existing_id"] == b["id"]


def test_saved_delete_then_get_is_the_404_shape(client):
    saved = _save(client).json()
    gone = client.delete(f"/saved-queries/{saved['id']}")
    assert gone.status_code == HTTP_NO_CONTENT and gone.content == b""
    for response in (
        client.get(f"/saved-queries/{saved['id']}"),
        client.delete(f"/saved-queries/{saved['id']}"),
        client.put(f"/saved-queries/{saved['id']}", json={"query": GOOD_Q, "view": VIEW}),
        client.patch(f"/saved-queries/{saved['id']}", json={"name": "x"}),
    ):
        assert response.status_code == HTTP_NOT_FOUND
        assert response.json()["operand"] == "saved_query_id"
        assert "error" in response.json() and "tier" in response.json()


def test_saved_missing_id_on_a_fresh_database_is_a_404_and_writes_nothing(tmp_path):
    with build_client(tmp_path) as client:
        assert client.get("/saved-queries/7").status_code == HTTP_NOT_FOUND
        assert client.delete("/saved-queries/7").status_code == HTTP_NOT_FOUND
    assert "saved_query" not in _tables(tmp_path / "api.db")


def test_saved_strict_bodies_refuse_coercion(client):
    cases = {
        "name number": {"name": 5, "query": GOOD_Q, "view": VIEW},
        "query object": {"name": "n", "query": json.loads(GOOD_Q), "view": VIEW},
        "missing view": {"name": "n", "query": GOOD_Q},
        "view hide string": {"name": "n", "query": GOOD_Q, "view": {**VIEW, "hide": "x"}},
    }
    for label, body in cases.items():
        response = client.post("/saved-queries", json=body)
        assert response.status_code == HTTP_UNPROCESSABLE, label
    assert _count(client) == 0


def test_saved_extra_key_is_refused_without_reflecting_it(client):
    extra = "zzz-extra" + "-key"
    for body in (
        {"name": "n", "query": GOOD_Q, "view": VIEW, extra: 1},
        {"name": "n", "query": GOOD_Q, "view": {**VIEW, extra: 1}},
    ):
        response = client.post("/saved-queries", json=body)
        assert response.status_code == HTTP_UNPROCESSABLE
        assert extra not in response.text
        assert response.json()["operand"] == "body"
    assert _count(client) == 0


def test_saved_text_plain_post_is_refused_and_writes_nothing(client):
    response = client.post(
        "/saved-queries",
        content=json.dumps({"name": "n", "query": GOOD_Q, "view": VIEW}),
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == HTTP_UNPROCESSABLE
    assert _count(client) == 0


def test_saved_invalid_query_is_refused_with_its_operand_and_writes_nothing(client):
    bad = _q({"field": "no_such_field", "op": "is", "value": "x"})
    response = _save(client, q=bad)
    assert response.status_code == HTTP_UNPROCESSABLE
    assert response.json()["operand"] == "groups[0].conditions[0].field"
    assert "no_such_field" not in response.text
    assert _count(client) == 0


def test_saved_names_come_back_verbatim(client):
    name = "<b>x</b> & <script>"
    saved = _save(client, name=name).json()
    assert saved["name"] == name
    assert client.get("/saved-queries").json()[0]["name"] == name
    assert client.get(f"/saved-queries/{saved['id']}").json()["name"] == name


def test_saved_query_naming_a_deleted_session_is_refused_even_after_id_reuse(tmp_path):
    db_path = tmp_path / "d272.db"
    con = _blank_database(db_path)
    _seed_session_and_run(con, "k-a")
    id_b, _ = _seed_session_and_run(con, "k-b")
    con.commit()
    con.close()
    q = _q({"field": "session", "op": "is", "value": "k-b"})
    operand = "groups[0].conditions[0].value"
    with client_over(db_path, tmp_path / "c1") as client:
        saved = _save(client, name="kb", q=q)
        assert saved.status_code == HTTP_CREATED, saved.text
        assert saved.json()["valid"] is True
        saved_id = saved.json()["id"]

    con = sqlite3.connect(db_path)
    con.execute("DELETE FROM run WHERE session_id = ?", (id_b,))
    con.execute("DELETE FROM session WHERE id = ?", (id_b,))
    id_c, _ = _seed_session_and_run(con, "k-c")
    con.commit()
    con.close()
    assert id_c == id_b, "anti-vacuity: the numeric id must really have been reused"

    with client_over(db_path, tmp_path / "c2") as client:
        got = client.get(f"/saved-queries/{saved_id}")
        assert got.status_code == HTTP_OK
        assert got.json()["valid"] is False
        assert got.json()["refusal"]["operand"] == operand
        run = client.get("/query", params={"q": got.json()["query"]})
        assert run.status_code == HTTP_UNPROCESSABLE
        assert run.json()["operand"] == operand
        assert "k-c" not in run.text


def test_saved_put_and_patch_bodies_are_strict_too(client):
    saved = _save(client).json()
    extra = "zzz-extra" + "-key"
    put = client.put(
        f"/saved-queries/{saved['id']}", json={"query": GOOD_Q, "view": VIEW, extra: 1}
    )
    patch = client.patch(f"/saved-queries/{saved['id']}", json={"name": 3})
    assert put.status_code == HTTP_UNPROCESSABLE and extra not in put.text
    assert patch.status_code == HTTP_UNPROCESSABLE
    assert client.get(f"/saved-queries/{saved['id']}").json()["name"] == "Weak"


def test_saved_lone_surrogate_name_is_a_422_on_post_and_patch(client):
    """Review CR-02: ``\\ud800`` in a JSON name is the refusal shape, never a 500."""
    body = (
        '{"name":"a\\ud800b","query":'
        + json.dumps(GOOD_Q)
        + ',"view":'
        + json.dumps(VIEW)
        + "}"
    )
    posted = client.post(
        "/saved-queries", content=body, headers={"Content-Type": "application/json"}
    )
    assert posted.status_code == HTTP_UNPROCESSABLE, posted.text
    assert posted.json()["operand"] == "name"
    assert set(posted.json()) >= {"error", "operand", "tier"}
    assert _count(client) == 0
    made = _save(client).json()
    patched = client.patch(
        f"/saved-queries/{made['id']}",
        content='{"name":"a\\ud800b"}',
        headers={"Content-Type": "application/json"},
    )
    assert patched.status_code == HTTP_UNPROCESSABLE, patched.text
    assert patched.json()["operand"] == "name"
    assert client.get(f"/saved-queries/{made['id']}").json()["name"] == "Weak"


def _raw(client, method, path, text):
    return client.request(
        method, path, content=text, headers={"Content-Type": "application/json"}
    )


def test_saved_bodies_that_repeat_a_key_are_refused_without_writing(client):
    """Review WR-03: a repeated key at any depth is a 422, never last-wins."""
    view = json.dumps(VIEW)
    q = json.dumps(GOOD_Q)
    for text in (
        '{"name":"x","name":"y","query":' + q + ',"view":' + view + "}",
        '{"name":"x","query":' + q + ',"query":' + q + ',"view":' + view + "}",
        '{"name":"x","query":' + q + ',"view":{"hide":[],"hide":[],"sort":"essid","dir":"asc"}}',
    ):
        response = _raw(client, "POST", "/saved-queries", text)
        assert response.status_code == HTTP_UNPROCESSABLE, response.text
        assert response.json()["operand"] == "body"
        assert set(response.json()) >= {"error", "operand", "tier"}
    assert _count(client) == 0
    made = _save(client).json()
    put = _raw(
        client,
        "PUT",
        f"/saved-queries/{made['id']}",
        '{"query":' + json.dumps(OTHER_Q) + ',"view":{"hide":[],"sort":"essid","sort":"channel","dir":"asc"}}',
    )
    assert put.status_code == HTTP_UNPROCESSABLE, put.text
    assert put.json()["operand"] == "body"
    patch = _raw(client, "PATCH", f"/saved-queries/{made['id']}", '{"name":"a","name":"b"}')
    assert patch.status_code == HTTP_UNPROCESSABLE, patch.text
    assert patch.json()["operand"] == "body"
    got = client.get(f"/saved-queries/{made['id']}").json()
    assert (got["name"], got["query"], got["view"]) == ("Weak", made["query"], VIEW)


def test_saved_ids_sqlite_cannot_bind_are_the_404_on_every_route(client):
    """Review WR-04: an id past int64 is the not-found shape, never a 500."""
    made = _save(client).json()
    for raw in ("99999999999999999999999", str(2**63), "-99999999999999999999999"):
        path = f"/saved-queries/{raw}"
        responses = [
            client.get(path),
            client.put(path, json={"query": OTHER_Q, "view": VIEW}),
            client.patch(path, json={"name": "renamed"}),
            client.delete(path),
        ]
        for response in responses:
            assert response.status_code == HTTP_NOT_FOUND, (raw, response.text)
            assert response.json()["operand"] == "saved_query_id"
    got = client.get(f"/saved-queries/{made['id']}").json()
    assert (got["name"], got["query"]) == ("Weak", made["query"])
