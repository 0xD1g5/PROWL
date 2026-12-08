"""The write-route Origin guard: D-414, D-421, D-425.

Measured in research: the JSON write routes already reject cross-site "simple requests"
(a text/plain body is a 422), but ``POST /ingest`` takes Form fields and is reachable by
a cross-site form post. ``require_local_origin`` is the one shared dependency that
closes it, and the census below pins it on every POST, PUT, PATCH and DELETE route the
app registers -- PUT included (D-425) -- so a later write route cannot be added bare.

Per D-421 writes require loopback serving: no same-origin LAN widening exists, so a page
served from a LAN address is refused like any other foreign origin.

Mutation discipline: back up backend/app.py to scratch, mutate, run, restore by copying
the backup back and confirm with ``cmp`` (PYTHONDONTWRITEBYTECODE=1 throughout).
"""

import json
import os

from conftest import build_client
from fastapi import FastAPI
from fastapi.routing import APIRoute

from backend import app as app_module

HTTP_FORBIDDEN = 403
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
MIN_WRITE_ROUTES = 9

VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}
QUERY = json.dumps(
    {
        "v": 1,
        "match": "all",
        "groups": [
            {
                "match": "all",
                "conditions": [
                    {"field": "security", "op": "any_of", "value": ["open"]}
                ],
            }
        ],
    }
)

LOOPBACK_ORIGINS = (
    "http://127.0.0.1:8000",
    "http://localhost:5173",
    "http://[::1]:8000",
)
# Built from plain ASCII; "null" is the opaque-origin literal browsers send.
REFUSED_ORIGINS = (
    "null",
    "http://example.invalid",
    "http://127.0.0.1.example.invalid",
)


def _write_routes_missing_origin(app):
    """Every write route on ``app`` that does not carry ``require_local_origin``."""
    missing = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not (set(route.methods) & WRITE_METHODS):
            continue
        guards = [d.dependency for d in route.dependencies]
        if app_module.require_local_origin not in guards:
            missing.append((sorted(route.methods), route.path))
    return missing


def _write_routes(app):
    return [
        r
        for r in app.routes
        if isinstance(r, APIRoute) and set(r.methods) & WRITE_METHODS
    ]


def _made(client):
    response = client.post(
        "/saved-queries", json={"name": "Weak", "query": QUERY, "view": VIEW}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _patch(client, saved_id, headers):
    return client.patch(
        f"/saved-queries/{saved_id}", json={"name": "renamed"}, headers=headers
    )


def test_loopback_origins_and_no_origin_are_not_refused(client):
    saved_id = _made(client)
    assert _patch(client, saved_id, {}).status_code != HTTP_FORBIDDEN
    for origin in LOOPBACK_ORIGINS:
        response = _patch(client, saved_id, {"Origin": origin})
        assert response.status_code != HTTP_FORBIDDEN, (origin, response.text)


def test_foreign_origins_are_refused_in_the_project_error_shape(client):
    saved_id = _made(client)
    for origin in REFUSED_ORIGINS:
        response = _patch(client, saved_id, {"Origin": origin})
        assert response.status_code == HTTP_FORBIDDEN, (origin, response.text)
        body = response.json()
        assert set(body) == {"error", "tier", "operand"}, body
        assert body["operand"] == "origin"
        assert origin not in body["error"] or origin == "null"
    assert client.get(f"/saved-queries/{saved_id}").json()["name"] == "Weak"


def test_cross_site_fetch_metadata_is_refused_with_or_without_origin(client):
    saved_id = _made(client)
    bare = _patch(client, saved_id, {"Sec-Fetch-Site": "cross-site"})
    assert bare.status_code == HTTP_FORBIDDEN, bare.text
    both = _patch(
        client,
        saved_id,
        {"Sec-Fetch-Site": "cross-site", "Origin": LOOPBACK_ORIGINS[0]},
    )
    assert both.status_code == HTTP_FORBIDDEN, both.text
    same = _patch(client, saved_id, {"Sec-Fetch-Site": "same-origin"})
    assert same.status_code != HTTP_FORBIDDEN


def _tree(root):
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs)


def test_a_foreign_origin_ingest_upload_writes_nothing(tmp_path):
    with build_client(tmp_path) as client:
        root = client.app.state.capture_root
        before = _tree(root)
        response = client.post(
            "/ingest",
            data={"name": "originprobe"},
            files=[("files", ("a.csv", b"x,y\n", "text/csv"))],
            headers={"Origin": "http://example.invalid"},
        )
        assert response.status_code == HTTP_FORBIDDEN, response.text
        assert response.json()["operand"] == "origin"
        assert _tree(root) == before
        assert client.get("/sessions").json() == []


def test_census_every_write_route_carries_the_origin_guard(client):
    app = client.app
    assert _write_routes_missing_origin(app) == []
    routes = _write_routes(app)
    assert len(routes) >= MIN_WRITE_ROUTES
    assert "PUT" in {m for r in routes for m in r.methods}


def test_census_positive_control_reports_an_undecorated_write_route():
    bare = FastAPI()

    @bare.post("/x")
    def _x():
        return {}

    assert _write_routes_missing_origin(bare) == [(["POST"], "/x")]
