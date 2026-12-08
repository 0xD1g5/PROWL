"""The report-store HTTP surface (10.2-11): D-287 routes, D-274 re-validation, D-275 limits.

Mirrors ``test_api_saved_queries.py``: seven routes under ``/reports``; strict JSON
bodies (an extra key is a refusal whose operand never reflects the caller's key); a
duplicate name is a 422 carrying ``existing_id`` / ``existing_name``; every read
re-validates the stored definition against the live session keys.

Mutation discipline: back up backend/app.py to scratch, mutate, run, restore by copying
the backup back (PYTHONDONTWRITEBYTECODE=1 throughout).
"""

import json
import sqlite3

from conftest import (
    _blank_database,
    _seed_session_and_run,
    build_client,
    client_over,
)

from backend import limits

HTTP_OK = 200
HTTP_CREATED = 201
HTTP_NO_CONTENT = 204
HTTP_NOT_FOUND = 404
HTTP_UNPROCESSABLE = 422


def _definition(*sections, scope=None):
    return json.dumps(
        {
            "v": 1,
            "default_scope": scope or {"kind": "dates", "from": "2026-01-01", "to": "2026-12-31"},
            "sections": list(sections) or [{"type": "summary"}],
        }
    )


GOOD = _definition({"type": "text", "text": "Hello"}, {"type": "pqc"})
OTHER = _definition({"type": "summary"})


def _save(client, name="Weekly", definition=GOOD):
    return client.post("/reports", json={"name": name, "definition": definition})


def _tables(path):
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    finally:
        con.close()


def _count(client):
    return len(client.get("/reports").json())


def _raw(client, method, path, text):
    return client.request(
        method, path, content=text, headers={"Content-Type": "application/json"}
    )


def test_report_listing_on_a_fresh_database_writes_nothing(tmp_path):
    with build_client(tmp_path) as client:
        response = client.get("/reports")
        assert response.status_code == HTTP_OK
        assert response.json() == []
    assert "report" not in _tables(tmp_path / "api.db")


def test_report_missing_id_on_a_fresh_database_is_a_404_and_writes_nothing(tmp_path):
    with build_client(tmp_path) as client:
        missing = client.get("/reports/9")
        assert missing.status_code == HTTP_NOT_FOUND
        assert missing.json() == {
            "error": "no report with this id",
            "operand": "report_id",
            "tier": missing.json()["tier"],
        }
        assert client.delete("/reports/9").status_code == HTTP_NOT_FOUND
    assert "report" not in _tables(tmp_path / "api.db")


def test_report_post_then_list_and_get_round_trip(client):
    created = _save(client)
    assert created.status_code == HTTP_CREATED, created.text
    body = created.json()
    assert body["valid"] is True and body["refusal"] is None
    assert body["created_utc"].endswith("Z") and body["updated_utc"].endswith("Z")
    assert json.loads(body["definition"])["sections"][0]["text"] == "Hello"
    listed = client.get("/reports").json()
    assert [(e["id"], e["name"], e["sections"]) for e in listed] == [(body["id"], "Weekly", 2)]
    got = client.get(f"/reports/{body['id']}").json()
    assert got == body


def test_report_duplicate_name_is_a_targetable_422(client):
    first = _save(client, name="Straße").json()
    response = _save(client, name="STRASSE", definition=OTHER)
    assert response.status_code == HTTP_UNPROCESSABLE
    body = response.json()
    assert body["operand"] == "name"
    assert body["existing_id"] == first["id"]
    assert body["existing_name"] == "Straße"
    assert _count(client) == 1


def test_report_refused_definition_names_its_operand_and_never_echoes(client):
    planted = "zzplanted" + "value"
    bad = _definition({"type": "summary"}, {"type": "text", "text": "x" + chr(0x202E) + planted})
    response = _save(client, definition=bad)
    assert response.status_code == HTTP_UNPROCESSABLE
    assert response.json()["operand"] == "sections[1].text"
    assert planted not in response.text
    assert set(response.json()) >= {"error", "operand", "tier"}
    assert _count(client) == 0


def test_report_put_overwrites_definition_and_keeps_the_name(client, monkeypatch):
    from backend import reports

    ticks = iter([1000.0, 2000.0, 3000.0])
    monkeypatch.setattr(reports, "_now", lambda: next(ticks))
    first = _save(client).json()
    response = client.put(f"/reports/{first['id']}", json={"definition": OTHER})
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["name"] == "Weekly"
    assert json.loads(body["definition"])["sections"] == [{"type": "summary"}]
    assert body["updated_utc"] > first["updated_utc"]
    assert body["created_utc"] == first["created_utc"]
    assert _count(client) == 1


def test_report_patch_renames_and_a_taken_name_is_refused(client):
    a = _save(client, name="Alpha").json()
    b = _save(client, name="Beta", definition=OTHER).json()
    renamed = client.patch(f"/reports/{a['id']}", json={"name": "Gamma"})
    assert renamed.status_code == HTTP_OK and renamed.json()["name"] == "Gamma"
    clash = client.patch(f"/reports/{a['id']}", json={"name": "BETA"})
    assert clash.status_code == HTTP_UNPROCESSABLE
    assert clash.json()["operand"] == "name"
    assert clash.json()["existing_id"] == b["id"]
    assert client.get(f"/reports/{b['id']}").json()["name"] == "Beta"
    assert client.get(f"/reports/{a['id']}").json()["name"] == "Gamma"


def test_report_delete_then_every_route_is_the_404_shape_and_ids_never_reuse(client):
    saved = _save(client).json()
    gone = client.delete(f"/reports/{saved['id']}")
    assert gone.status_code == HTTP_NO_CONTENT and gone.content == b""
    for response in (
        client.get(f"/reports/{saved['id']}"),
        client.delete(f"/reports/{saved['id']}"),
        client.put(f"/reports/{saved['id']}", json={"definition": GOOD}),
        client.patch(f"/reports/{saved['id']}", json={"name": "x"}),
    ):
        assert response.status_code == HTTP_NOT_FOUND
        assert response.json()["operand"] == "report_id"
        assert "error" in response.json() and "tier" in response.json()
    again = _save(client).json()
    assert again["id"] != saved["id"]


def test_report_strict_bodies_refuse_coercion(client):
    cases = {
        "name number": {"name": 5, "definition": GOOD},
        "definition object": {"name": "n", "definition": json.loads(GOOD)},
        "missing definition": {"name": "n"},
    }
    for label, body in cases.items():
        response = client.post("/reports", json=body)
        assert response.status_code == HTTP_UNPROCESSABLE, label
    assert _count(client) == 0


def test_report_extra_key_is_refused_without_reflecting_it(client):
    extra = "zzz-extra" + "-key"
    response = client.post("/reports", json={"name": "n", "definition": GOOD, extra: 1})
    assert response.status_code == HTTP_UNPROCESSABLE
    assert extra not in response.text
    assert response.json()["operand"] == "body"
    assert _count(client) == 0


def test_report_text_plain_post_is_refused_and_writes_nothing(client):
    response = client.post(
        "/reports",
        content=json.dumps({"name": "n", "definition": GOOD}),
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == HTTP_UNPROCESSABLE
    assert _count(client) == 0


def test_report_put_and_patch_bodies_are_strict_too(client):
    saved = _save(client).json()
    extra = "zzz-extra" + "-key"
    put = client.put(f"/reports/{saved['id']}", json={"definition": GOOD, extra: 1})
    patch = client.patch(f"/reports/{saved['id']}", json={"name": 3})
    assert put.status_code == HTTP_UNPROCESSABLE and extra not in put.text
    assert patch.status_code == HTTP_UNPROCESSABLE
    assert client.get(f"/reports/{saved['id']}").json()["name"] == "Weekly"


def test_report_lone_surrogate_name_is_a_422_on_post_and_patch(client):
    body = '{"name":"a\\ud800b","definition":' + json.dumps(GOOD) + "}"
    posted = _raw(client, "POST", "/reports", body)
    assert posted.status_code == HTTP_UNPROCESSABLE, posted.text
    assert posted.json()["operand"] == "name"
    assert _count(client) == 0
    made = _save(client).json()
    patched = _raw(client, "PATCH", f"/reports/{made['id']}", '{"name":"a\\ud800b"}')
    assert patched.status_code == HTTP_UNPROCESSABLE, patched.text
    assert patched.json()["operand"] == "name"
    assert client.get(f"/reports/{made['id']}").json()["name"] == "Weekly"


def test_report_bodies_that_repeat_a_key_are_refused_without_writing(client):
    d = json.dumps(GOOD)
    for text in (
        '{"name":"x","name":"y","definition":' + d + "}",
        '{"name":"x","definition":' + d + ',"definition":' + d + "}",
    ):
        response = _raw(client, "POST", "/reports", text)
        assert response.status_code == HTTP_UNPROCESSABLE, response.text
        assert response.json()["operand"] == "body"
    assert _count(client) == 0
    made = _save(client).json()
    put = _raw(
        client,
        "PUT",
        f"/reports/{made['id']}",
        '{"definition":' + json.dumps(OTHER) + ',"definition":' + json.dumps(OTHER) + "}",
    )
    assert put.status_code == HTTP_UNPROCESSABLE, put.text
    assert put.json()["operand"] == "body"
    patch = _raw(client, "PATCH", f"/reports/{made['id']}", '{"name":"a","name":"b"}')
    assert patch.status_code == HTTP_UNPROCESSABLE, patch.text
    assert patch.json()["operand"] == "body"
    got = client.get(f"/reports/{made['id']}").json()
    assert (got["name"], got["definition"]) == ("Weekly", made["definition"])


def test_report_ids_sqlite_cannot_bind_are_the_404_on_every_route(client):
    made = _save(client).json()
    for raw in ("0", "-1", "99999999999999999999999", str(2**63)):
        path = f"/reports/{raw}"
        responses = [
            client.get(path),
            client.put(path, json={"definition": OTHER}),
            client.patch(path, json={"name": "renamed"}),
            client.delete(path),
        ]
        for response in responses:
            assert response.status_code == HTTP_NOT_FOUND, (raw, response.text)
            assert response.json()["operand"] == "report_id"
    got = client.get(f"/reports/{made['id']}").json()
    assert (got["name"], got["definition"]) == ("Weekly", made["definition"])


def test_report_naming_a_deleted_session_reads_as_invalid_not_an_error(tmp_path):
    db_path = tmp_path / "d274.db"
    con = _blank_database(db_path)
    _seed_session_and_run(con, "k-a")
    id_b, _ = _seed_session_and_run(con, "k-b")
    con.commit()
    con.close()
    definition = _definition(
        {"type": "summary"}, scope={"kind": "sessions", "sessions": ["k-b"]}
    )
    with client_over(db_path, tmp_path / "c1") as client:
        saved = _save(client, name="kb", definition=definition)
        assert saved.status_code == HTTP_CREATED, saved.text
        assert saved.json()["valid"] is True
        saved_id = saved.json()["id"]
    con = sqlite3.connect(db_path)
    con.execute("DELETE FROM run WHERE session_id = ?", (id_b,))
    con.execute("DELETE FROM session WHERE id = ?", (id_b,))
    con.commit()
    con.close()
    with client_over(db_path, tmp_path / "c2") as client:
        got = client.get(f"/reports/{saved_id}")
        assert got.status_code == HTTP_OK
        assert got.json()["valid"] is False
        assert got.json()["refusal"]["operand"] == "default_scope.sessions[0]"
        assert "k-b" not in got.json()["refusal"]["error"]


def test_report_limits_are_the_backend_constants(client):
    response = client.get("/reports/limits")
    assert response.status_code == HTTP_OK, response.text
    assert response.json() == {
        "max_sections": 32,
        "max_text_chars": 4000,
        "max_name_chars": 80,
    }
    assert response.json() == {
        "max_sections": limits.MAX_REPORT_SECTIONS,
        "max_text_chars": limits.MAX_TEXT_SECTION_CHARS,
        "max_name_chars": limits.MAX_NAME_CHARS,
    }


def test_report_names_come_back_verbatim(client):
    name = "<b>x</b> & <script>"
    saved = _save(client, name=name).json()
    assert saved["name"] == name
    assert client.get("/reports").json()[0]["name"] == name


def test_report_limits_route_is_registered_before_the_id_route():
    from backend.app import app

    paths = [getattr(r, "path", "") for r in app.routes]
    assert paths.index("/reports/limits") < paths.index("/reports/{id}")


def test_report_over_limit_name_and_section_count_are_refused(client):
    too_long = "n" * (limits.MAX_NAME_CHARS + 1)
    response = _save(client, name=too_long)
    assert response.status_code == HTTP_UNPROCESSABLE
    assert response.json()["operand"] == "name"
    many = _definition(*[{"type": "summary"}] * (limits.MAX_REPORT_SECTIONS + 1))
    response = _save(client, definition=many)
    assert response.status_code == HTTP_UNPROCESSABLE
    assert response.json()["operand"] == "sections"
    assert _count(client) == 0
