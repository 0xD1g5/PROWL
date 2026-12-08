"""``GET /compare/export`` route contract (CMP-08, CMP-10, D-493..D-496).

Expected counts come from the JSON route or SQL on the same fixture. No MAC literal is
written here.
"""

import csv
import io
import json
import re
import sqlite3

import pytest

from tests.conftest import (
    build_two_drive_compare_db,
    client_over,
    plant_security_directions,
)


def _scope(*keys):
    return json.dumps({"kind": "sessions", "sessions": list(keys)})


def _keys(db):
    con = sqlite3.connect(str(db))
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _table(response):
    assert response.status_code == 200, response.text
    text = response.content.decode("utf-8")
    assert text.startswith(chr(0xFEFF)), "the CSV BOM is missing"
    return list(csv.reader(io.StringIO(text[1:], newline="")))


def _export(client, **params):
    return client.get("/compare/export", params=params)


@pytest.fixture(scope="module")
def env(two_drive_compare_db, tmp_path_factory):
    db = two_drive_compare_db
    keys = _keys(db)
    with client_over(db, tmp_path_factory.mktemp("export_client")) as client:
        yield {"db": db, "keys": keys, "client": client, "scope": _scope(*keys)}


def test_export_shape_and_filename(env):
    r = _export(env["client"], scope=env["scope"])
    rows = _table(r)
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert re.fullmatch(
        r'attachment; filename="compare-2-drives-r150-\d{4}-\d{2}-\d{2}\.csv"',
        r.headers["content-disposition"],
    ), r.headers["content-disposition"]
    assert r.content.decode("utf-8").count("\r\n") == len(rows)
    assert len(rows) > 1


def test_export_radius_in_every_row_and_filename(env):
    r = _export(env["client"], scope=env["scope"], radius_m="200")
    rows = _table(r)
    assert "r200-" in r.headers["content-disposition"]
    header = rows[0]
    ri, di = header.index("coverage_radius_m"), header.index("radius_is_default")
    assert len(rows) > 1
    for row in rows[1:]:
        assert row[ri] == "200" and row[di].lower() == "false", row


@pytest.mark.parametrize(
    "params",
    [
        {"randomized": "include"},
        {"randomized": "include", "status": "gone"},
        {"randomized": "include", "status": "persisting"},
    ],
)
def test_export_rows_equal_json_total(env, params):
    """All pages: the data row count equals the JSON route's total for the same filters."""
    total = env["client"].get(
        "/compare/networks", params={"scope": env["scope"], "limit": 1, **params}
    ).json()["total"]
    rows = _table(_export(env["client"], scope=env["scope"], **params))
    assert total > 0 and len(rows) - 1 == total


def test_export_rows_equal_json_total_bssid_chip(env):
    page = env["client"].get(
        "/compare/networks",
        params={"scope": env["scope"], "randomized": "include", "limit": 1},
    ).json()
    chip = page["rows"][0]["bssid"]
    total = env["client"].get(
        "/compare/networks",
        params={"scope": env["scope"], "randomized": "include", "bssid": chip, "limit": 5},
    ).json()["total"]
    rows = _table(
        _export(env["client"], scope=env["scope"], randomized="include", bssid=chip)
    )
    assert total >= 1 and len(rows) - 1 == total


def test_export_security_change_order(tmp_path):
    db = build_two_drive_compare_db(tmp_path / "dir")
    plant_security_directions(db)
    keys = _keys(db)
    with client_over(db, tmp_path / "c") as client:
        params = {"scope": _scope(*keys), "status": "changed", "sort": "security_change"}
        rows = _table(_export(client, **params))
        page = {"rows": []}
        while True:
            got = client.get(
                "/compare/networks",
                params={**params, "limit": 200, "offset": len(page["rows"])},
            ).json()
            page["rows"].extend(got["rows"])
            if len(page["rows"]) >= got["total"]:
                break
    header = rows[0]
    di, bi = header.index("security_direction"), header.index("bssid")
    assert [r[bi] for r in rows[1:]] == [r["bssid"] for r in page["rows"]]
    rank = {"downgrade": 0, "same_tier": 1, "upgrade": 2}
    seen = [rank[r[di]] for r in rows[1:] if r[di] in rank]
    assert seen and seen == sorted(seen)
    assert seen[0] == 0


def test_export_hide_columns(env):
    full = _table(_export(env["client"], scope=env["scope"], hide=""))[0]
    hid = _table(_export(env["client"], scope=env["scope"], hide="essid,vendor"))[0]
    removed = [c for c in full if c not in hid]
    assert len(removed) >= 2, removed
    assert "bssid" in hid and "status" in hid
    assert len(hid) == len(full) - len(removed)


@pytest.mark.parametrize("hide", ["essid,essid", "nope"])
def test_export_hide_refused(env, hide):
    r = _export(env["client"], scope=env["scope"], hide=hide)
    assert r.status_code == 422 and r.json()["operand"] == "hide"
    assert "nope" not in r.json().get("error", "")


@pytest.mark.parametrize("param", ["randomized", "status", "sort", "dir"])
def test_export_refusal_vocab(env, param):
    r = _export(env["client"], scope=env["scope"], **{param: "bogus"})
    assert r.status_code == 422 and r.json()["operand"] == param
    assert "bogus" not in r.text
    assert "csv" not in r.headers["content-type"]


def test_export_refusal_bssid_shape_radius_and_repeat(env):
    r = _export(env["client"], scope=env["scope"], bssid="zzzz-bad")
    assert r.status_code == 422 and r.json()["operand"] == "bssid"
    assert "zzzz-bad" not in r.text
    r = _export(env["client"], scope=env["scope"], radius_m="301")
    assert r.status_code == 422 and r.json()["operand"] == "radius_m"
    scope = env["scope"]
    r = env["client"].get(
        "/compare/export", params=[("scope", scope), ("scope", scope)]
    )
    assert r.status_code == 422 and r.json()["operand"] == "scope"
    r = env["client"].get(
        "/compare/export", params=[("scope", scope), ("hide", ""), ("hide", "")]
    )
    assert r.status_code == 422 and r.json()["operand"] == "hide"


def test_export_unknown_key_is_404(env):
    r = _export(env["client"], scope=_scope(env["keys"][0], "no-such-drive-xyz"))
    assert r.status_code == 404
    assert "no-such-drive-xyz" not in r.text


def test_export_has_no_probe_column(env):
    rows = _table(_export(env["client"], scope=env["scope"], randomized="include"))
    assert not any(re.search("probe", h, re.IGNORECASE) for h in rows[0]), rows[0]


# --- Nyquist audit: the default radius is disclosed as default (CMP-10) ----


def _served(client, scope, **params):
    body = client.get(
        "/compare/networks", params={"scope": scope, "limit": 1, **params}
    ).json()
    baseline = [s["session_key"] for s in body["sessions"] if s["role"] == "baseline"]
    assert len(baseline) == 1, body["sessions"]
    return body, baseline[0]


@pytest.mark.parametrize(
    ("radius", "flag"), [(None, "true"), ("150", "true"), ("175", "false")]
)
def test_export_rows_disclose_the_served_radius_and_default_flag(env, radius, flag):
    """Every CSV row states the radius and default flag the JSON route serves.

    Covers the default arm the r200 test cannot: a builder that wrote a constant
    False, or dropped the served flag, would pass at 200 and fail here.
    """
    params = {} if radius is None else {"radius_m": radius}
    body, baseline = _served(env["client"], env["scope"], **params)
    want_r = str(body["coverage_radius_m"])
    assert want_r == (radius or "150")
    assert str(body["radius_is_default"]).lower() == flag
    r = _export(env["client"], scope=env["scope"], randomized="include", **params)
    rows = _table(r)
    assert f"-r{want_r}-" in r.headers["content-disposition"]
    header = rows[0]
    ri = header.index("coverage_radius_m")
    di = header.index("radius_is_default")
    bi = header.index("baseline_key")
    assert len(rows) > 1
    for row in rows[1:]:
        assert row[ri] == want_r, row
        assert row[di].lower() == flag, row
        assert row[bi] == baseline, row
