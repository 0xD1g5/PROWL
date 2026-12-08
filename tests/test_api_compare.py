"""``GET /compare/networks`` contract, refusals and planted set equality (CMP-03, CMP-04).

Expected numbers come from SQL on the planted fixture and from the naive oracle in
``tests/compare_oracle.py``, never from typed constants (D-444). Every test that writes
works on a private file copy of the module fixture. No full MAC literal is written here.
"""

import json
import re
import shutil
import sqlite3
import urllib.parse

import pytest

from backend import compare, limits, queries
from tests.compare_oracle import MARGIN_M, naive_min_distances, naive_reason
from tests.conftest import client_over

RADIUS = 150
PLACEHOLDERS = (":".join(["00"] * 6), ":".join(["FF"] * 6))
BAND_OF_LETTER = {"a": "5", "b": "2.4", "g": "2.4"}


# --- helpers ----------------------------------------------------------------------


def _scope(*keys):
    return json.dumps({"kind": "sessions", "sessions": list(keys)})


def _get(client, **params):
    return client.get("/compare/networks", params=params)


def _raw(client, query):
    return client.get("/compare/networks?" + query)


def _sql(db, sql, *args):
    con = sqlite3.connect(str(db))
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _one(db, sql, *args):
    return _sql(db, sql, *args)[0][0]


def _copy_db(db, tmp_path):
    dest = tmp_path / "copy.db"
    shutil.copy2(db, dest)
    return dest


@pytest.fixture(scope="module")
def env(compare_planted_db, tmp_path_factory):
    db, manifest = compare_planted_db
    with client_over(db, tmp_path_factory.mktemp("compare_client")) as client:
        yield {
            "db": db,
            "manifest": manifest,
            "client": client,
            "k1": manifest["keys"]["d1"],
            "k2": manifest["keys"]["d2"],
            "k3": manifest["keys"]["d3"],
            "cache": {},
        }


def _all_rows(env, keys, **params):
    """Every row of a response, paged at the cap, plus the first response body."""
    cache_key = (tuple(keys), tuple(sorted(params.items())))
    hit = env["cache"].get(cache_key)
    if hit is not None:
        return hit
    rows, first, offset = [], None, 0
    while True:
        r = _get(
            env["client"],
            scope=_scope(*keys),
            limit=200,
            offset=offset,
            **params,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        first = first or body
        rows.extend(body["rows"])
        offset += 200
        if offset >= body["total"]:
            break
    assert len(rows) == first["total"]
    env["cache"][cache_key] = (rows, first)
    return rows, first


def _refused(response, operand, accepted=None):
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["operand"] == operand, body
    if accepted is not None:
        assert body["accepted"] == accepted, body
    return body


# --- refusals before the database -----------------------------------------------


@pytest.mark.parametrize("bad", ["49", "301", "150.0", "nan", ""])
def test_refusal_radius(env, bad):
    r = _get(env["client"], scope=_scope(env["k1"], env["k2"]), radius_m=bad)
    _refused(r, "radius_m", "50..300")
    assert bad == "" or bad not in r.text


def test_radius_bounds_are_echoed_and_default_is_disclosed(env):
    scope = _scope(env["k1"], env["k2"])
    for radius in (50, 300):
        body = _get(env["client"], scope=scope, radius_m=str(radius), limit=1).json()
        assert body["coverage_radius_m"] == radius
        assert body["radius_is_default"] is False
    body = _get(env["client"], scope=scope, limit=1).json()
    assert body["coverage_radius_m"] == 150
    assert body["radius_is_default"] is True


@pytest.mark.parametrize(
    "param", ["randomized", "status", "sort", "dir"]
)
def test_refusal_vocab(env, param):
    r = _get(
        env["client"], scope=_scope(env["k1"], env["k2"]), **{param: "bogus"}
    )
    body = _refused(r, param)
    assert isinstance(body["accepted"], list) and body["accepted"]
    assert "bogus" not in r.text
    expected = {
        "randomized": list(compare.RANDOMIZED_MODES),
        "status": list(compare.STATUSES),
        "sort": list(compare.COMPARE_SORT_KEYS),
        "dir": list(queries.SORT_DIRECTIONS),
    }[param]
    assert body["accepted"] == expected


def test_refusal_repeated(env):
    scope = urllib.parse.quote(_scope(env["k1"], env["k2"]))
    _refused(_raw(env["client"], f"scope={scope}&scope={scope}"), "scope", "one value")
    _refused(
        _raw(env["client"], f"scope={scope}&sort=bssid&sort=bssid"), "sort", "one value"
    )
    # A repeat is refused before the vocabulary is looked at.
    _refused(
        _raw(env["client"], f"scope={scope}&sort=bogus&sort=bssid"), "sort", "one value"
    )
    _refused(
        _raw(env["client"], f"scope={scope}&limit=1&limit=2"), "limit", "one value"
    )


def test_refusal_count_before_the_database(env):
    nine = _scope(*[f"synthetic-drive-{i}" for i in range(9)])
    body = _refused(_get(env["client"], scope=nine), "scope.sessions", "2..8")
    assert "synthetic-drive-0" not in json.dumps(body)
    # One key, an unknown one: a DB read would answer 404 instead of 422.
    _refused(
        _get(env["client"], scope=_scope("synthetic-drive-x")),
        "scope.sessions",
        "2..8",
    )


@pytest.mark.parametrize("route", ["/compare/networks", "/compare/map", "/compare/export"])
def test_refusal_scope_oversize_never_echoed(env, route):
    """T-18-22: a scope over MAX_SCOPE_BYTES is a 422 on every compare route, never echoed."""
    marker = "oversize-scope-marker-"
    scope = _scope(env["k1"], marker + "q" * 2100)
    assert len(scope.encode("utf-8")) > limits.MAX_SCOPE_BYTES
    r = env["client"].get(route, params={"scope": scope})
    _refused(r, "scope", f"at most {limits.MAX_SCOPE_BYTES} bytes")
    assert r.headers["content-type"].startswith("application/json"), r.headers
    assert marker not in r.text
    # Control: the same shape under the cap is not refused on the scope operand.
    ok = env["client"].get(route, params={"scope": _scope(env["k1"], marker + "q" * 10)})
    assert ok.status_code == 404, ok.text


def test_refusal_limit_above_max_never_echoed(env):
    """T-18-22: limit=201 is refused on /compare/networks and 200 is accepted.

    /compare/map and /compare/export take no limit (the map draws every marker and the
    export is never paged), so this row applies to /compare/networks only.
    """
    scope = _scope(env["k1"], env["k2"])
    r = _get(env["client"], scope=scope, limit="201")
    _refused(r, "limit", f"1..{queries.MAX_PAGE_SIZE}")
    assert "201" not in r.text
    assert _get(env["client"], scope=scope, limit="200").status_code == 200


def test_refusal_kind_dates(env):
    dates = json.dumps({"kind": "dates", "from": "2026-01-01", "to": "2026-12-31"})
    _refused(_get(env["client"], scope=dates), "scope.kind", ["sessions"])


def test_refusal_missing_scope(env):
    r = _get(env["client"])
    body = _refused(r, "scope")
    assert set(body) == {"error", "tier", "operand", "accepted"}, body
    assert isinstance(body["error"], str) and body["error"]
    assert "detail" not in body


def test_refusal_unknown_key_is_404_without_the_key(env):
    unknown = "no-such-drive-xyz"
    r = _get(env["client"], scope=_scope(env["k1"], unknown))
    assert r.status_code == 404
    assert unknown not in r.text
    body = r.json()
    assert body["operand"] == "scope.sessions[1]"
    assert set(body) == {"error", "tier", "operand"}, body


def test_host_foreign(env):
    r = env["client"].get(
        "/compare/networks",
        params={"scope": _scope(env["k1"], env["k2"])},
        headers={"host": "attacker.example:8000"},
    )
    assert r.status_code == 400


# --- refusals after the database ----------------------------------------------------


def test_tombstone_refusal(env, tmp_path):
    db = _copy_db(env["db"], tmp_path)
    ids = env["manifest"]["ids"]
    with client_over(db, tmp_path / "client") as client:
        gone = client.post(
            "/sessions/delete",
            json={"sessions": [{"id": ids["d3"], "session_key": env["k3"]}]},
        )
        assert gone.status_code == 200, gone.text
        r = _get(client, scope=_scope(env["k1"], env["k3"]))
    body = _refused(r, "scope.sessions")
    assert "was deleted on" in body["error"]
    assert body["deleted"]["session_key"] == env["k3"]


def test_refusal_null_start(env, tmp_path):
    db = _copy_db(env["db"], tmp_path)
    con = sqlite3.connect(str(db))
    with con:
        con.execute(
            "UPDATE session SET start_utc = NULL WHERE session_key = ?", (env["k2"],)
        )
    con.close()
    with client_over(db, tmp_path / "client") as client:
        r = _get(client, scope=_scope(env["k1"], env["k2"]))
    _refused(r, "scope")


def test_refusal_baseline_not_earliest(env):
    scope = _scope(env["k1"], env["k2"])
    r = _get(env["client"], scope=scope, baseline=env["k2"])
    body = _refused(r, "baseline")
    label = _one(env["db"], "SELECT name FROM session WHERE session_key = ?", env["k1"])
    assert label in body["error"]
    ok = _get(env["client"], scope=scope, baseline=env["k1"], limit=1)
    assert ok.status_code == 200
    roles = {s["session_key"]: s["role"] for s in ok.json()["sessions"]}
    assert roles == {env["k1"]: "baseline", env["k2"]: "comparison"}
    omitted = _get(env["client"], scope=scope, limit=1).json()
    assert omitted["sessions"][0]["session_key"] == env["k1"]
    assert omitted["sessions"][0]["role"] == "baseline"


# --- randomized, headline and paging ------------------------------------------------


def test_randomized_modes(env):
    keys = (env["k1"], env["k2"])
    scope = _scope(*keys)
    every, _ = _all_rows(env, keys, randomized="include")
    plain = [r for r in every if not r["randomized"]]
    rand = [r for r in every if r["randomized"]]
    assert plain and rand
    bodies = {
        mode: _get(env["client"], scope=scope, randomized=mode, limit=200).json()
        for mode in ("exclude", "include", "only")
    }
    default = _get(env["client"], scope=scope, limit=200).json()
    assert default == bodies["exclude"]
    assert bodies["exclude"]["total"] == len(plain)
    assert bodies["include"]["total"] == len(every)
    assert bodies["only"]["total"] == len(rand)
    assert all(not r["randomized"] for r in bodies["exclude"]["rows"])
    assert all(r["randomized"] for r in bodies["only"]["rows"])
    buckets = {json.dumps(b["headline"]["randomized"], sort_keys=True) for b in bodies.values()}
    assert len(buckets) == 1
    assert bodies["include"]["headline"]["randomized"]["count"] == len(rand)


def test_headline_denominators(env):
    keys = (env["k1"], env["k2"])
    db, ids = env["db"], env["manifest"]["ids"]
    body = _get(env["client"], scope=_scope(*keys), limit=1).json()
    head = body["headline"]
    ph = PLACEHOLDERS
    base = _one(
        db,
        "SELECT count(DISTINCT a.bssid) FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
        " WHERE a.session_id = ? AND p.locally_admin = 0 AND a.bssid NOT IN (?, ?)",
        ids["d1"],
        *ph,
    )
    comp_only = _one(
        db,
        "SELECT count(DISTINCT a.bssid) FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
        " WHERE a.session_id = ? AND p.locally_admin = 0 AND a.bssid NOT IN (?, ?)"
        " AND a.bssid NOT IN (SELECT bssid FROM ap_session WHERE session_id = ?)",
        ids["d2"],
        *ph,
        ids["d1"],
    )
    union = _one(
        db,
        "SELECT count(DISTINCT bssid) FROM ap_session WHERE session_id IN (?, ?)"
        " AND bssid NOT IN (?, ?)",
        ids["d1"],
        ids["d2"],
        *ph,
    )
    assert base > 0 and comp_only > 0
    for status in ("persisting", "changed", "gone", "not_re_surveyed"):
        assert head[status]["of"] == base
    for status in ("new", "first_observed"):
        assert head[status]["of"] == comp_only
    assert head["union"]["count"] == union
    for status in compare.STATUSES:
        want = {"count", "of", "of_label"}
        if status == "changed":
            want = want | {"downgrades"}  # D-488
        assert set(head[status]) == want
    assert head["self_excluded"] is False
    rows, _ = _all_rows(env, keys, randomized="exclude")
    for status in compare.STATUSES:
        assert head[status]["count"] == sum(1 for r in rows if r["status"] == status)


def test_headline_hide_self(env):
    keys = (env["k1"], env["k2"])
    db, ids = env["db"], env["manifest"]["ids"]
    plain = _get(env["client"], scope=_scope(*keys), limit=1).json()["headline"]
    hidden = _get(env["client"], scope=_scope(*keys), hide_self="true", limit=1).json()[
        "headline"
    ]
    self_in_base = _one(
        db,
        "SELECT count(DISTINCT a.bssid) FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
        " WHERE a.session_id = ? AND p.locally_admin = 0 AND a.bssid IN"
        " (SELECT bssid FROM ap_session WHERE session_id IN (?, ?) AND is_self = 1)",
        ids["d1"],
        ids["d1"],
        ids["d2"],
    )
    assert self_in_base > 0
    assert hidden["self_excluded"] is True
    assert plain["persisting"]["of"] - hidden["persisting"]["of"] == self_in_base
    rows, _ = _all_rows(env, keys, randomized="include", hide_self="true")
    assert rows and not any(r["is_self"] for r in rows)
    everything, _ = _all_rows(env, keys, randomized="include")
    assert any(r["is_self"] for r in everything)


def test_paging(env):
    scope = _scope(env["k1"], env["k2"])
    _refused(_get(env["client"], scope=scope, limit="1000"), "limit")
    body = _get(env["client"], scope=scope, status="gone", limit=2, offset=1).json()
    gone = _get(env["client"], scope=scope, status="gone", limit=200).json()
    assert body["total"] == gone["total"] == len(gone["rows"])
    assert len(body["rows"]) <= 2 and body["rows"] == gone["rows"][1:3]
    past = _get(env["client"], scope=scope, status="gone", offset=10**6).json()
    assert past["rows"] == [] and past["total"] == gone["total"]
    assert gone["total"] == _get(env["client"], scope=scope, limit=1).json()["headline"][
        "gone"
    ]["count"]


def test_api_status_rank_order(env):
    keys = (env["k1"], env["k2"])
    rank = compare.STATUS_RANK
    asc, _ = _all_rows(env, keys, randomized="include", sort="status")
    ranks = [rank[r["status"]] for r in asc]
    assert ranks == sorted(ranks) and len(set(ranks)) > 1
    desc, _ = _all_rows(env, keys, randomized="include", sort="status", dir="desc")
    dranks = [rank[r["status"]] for r in desc]
    assert dranks == sorted(dranks, reverse=True)


def test_api_bssid_filter(env):
    scope = _scope(env["k1"], env["k2"])
    full = _get(env["client"], scope=scope).json()
    target = full["rows"][0]["bssid"]
    r = _get(env["client"], scope=scope, bssid=target)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1 and body["rows"][0]["bssid"] == target
    assert body["headline"] == full["headline"]


def test_api_bssid_refused_never_echoed(env):
    scope = _scope(env["k1"], env["k2"])
    value = "zz" + "-not-an-address"
    r = _get(env["client"], scope=scope, bssid=value)
    _refused(r, "bssid")
    assert value not in r.text


def test_api_bssid_repeated(env):
    scope = urllib.parse.quote(_scope(env["k1"], env["k2"]))
    _refused(
        _raw(env["client"], f"scope={scope}&bssid=a&bssid=b"), "bssid", "one value"
    )


def test_api_default_sort_still_bssid(env):
    rows, _ = _all_rows(env, (env["k1"], env["k2"]))
    ids = [r["bssid"] for r in rows]
    assert ids == sorted(ids)


# --- the planted fixture: the naive expectation -------------------------------------


def _bands(letters):
    if not letters or not set(letters) <= set(BAND_OF_LETTER):
        return frozenset()
    return frozenset(BAND_OF_LETTER[c] for c in letters)


def _load_world(db, keys):
    """Drives (in the given order) with their fixes and per-BSSID rows, from SQL only."""
    con = sqlite3.connect(str(db))
    try:
        drives = []
        for key in keys:
            sid, has_track, band = con.execute(
                "SELECT id, has_track, band FROM session WHERE session_key = ?", (key,)
            ).fetchone()
            fixes = [
                tuple(r)
                for r in con.execute(
                    "SELECT t_utc, lat, lon FROM gps_fix WHERE session_id = ?"
                    " ORDER BY t_utc",
                    (sid,),
                )
            ]
            rows = {}
            for (bssid, band_ap, security, lat, lon, method, lad) in con.execute(
                "SELECT a.bssid, a.band, a.security_class, a.est_lat, a.est_lon,"
                " a.est_method, p.locally_admin FROM ap_session a"
                " JOIN ap p ON p.bssid = a.bssid WHERE a.session_id = ?"
                " AND a.bssid NOT IN (?, ?)",
                (sid, *PLACEHOLDERS),
            ):
                ambiguous, err = False, None
                try:
                    err = queries.err_for_estimate(con, sid, bssid, method, lat, lon)
                except queries.AmbiguousEstimateError:
                    ambiguous = True
                rows[bssid] = {
                    "band": band_ap,
                    "security": security,
                    "lat": lat,
                    "lon": lon,
                    "method": method,
                    "randomized": bool(lad),
                    "ambiguous": ambiguous,
                    "err": err,
                }
            drives.append(
                {
                    "key": key,
                    "id": sid,
                    "has_track": bool(has_track),
                    "band": band,
                    "fixes": fixes,
                    "rows": rows,
                }
            )
        return drives
    finally:
        con.close()


def _placed(row):
    return row is not None and row["lat"] is not None and not row["ambiguous"]


def _verdict(row, candidates):
    """(reason, covering keys) for a tested row against candidate drives (naive)."""
    by_session, covering = {}, []
    placed = _placed(row)
    if placed:
        for d in candidates:
            reason = naive_reason(
                d["fixes"], RADIUS, row["lat"], row["lon"], has_track=d["has_track"]
            )
            if reason == "covered":
                if row["band"] not in _bands(d["band"]):
                    reason = "band_not_captured"
                else:
                    covering.append(d["key"])
            by_session[d["key"]] = reason
    if not placed:
        return "no_position", [], by_session
    if row["method"] == "strongest_interp" and (
        row["err"] is None or row["err"] > RADIUS
    ):
        return "position_uncertain", [], by_session
    if row["band"] not in ("2.4", "5"):
        return "band_unknown", [], by_session
    if covering:
        return "covered", covering, by_session
    seen = set(by_session.values())
    for doubt in ("band_not_captured", "track_gap", "out_of_radius", "no_track"):
        if doubt in seen:
            return doubt, [], by_session
    return "no_track", [], by_session


def _expected(drives):
    """``{bssid: (status, reason or None, randomized)}`` from the naive rules."""
    base, comps = drives[0], drives[1:]
    out = {}
    every = {b for d in drives for b in d["rows"]}
    for bssid in every:
        seen = [d for d in drives if bssid in d["rows"]]
        randomized = any(d["rows"][bssid]["randomized"] for d in seen)
        in_base = bssid in base["rows"]
        comp_seen = [d for d in comps if bssid in d["rows"]]
        if in_base and comp_seen:
            latest = comp_seen[-1]["rows"][bssid]["security"]
            first = base["rows"][bssid]["security"]
            # D-451: an unknown class on either side is never a change.
            changed = first != latest and None not in (first, latest) and (
                "unknown" not in (first, latest)
            )
            out[bssid] = ("changed" if changed else "persisting", None, randomized)
        elif in_base:
            reason, covering, _ = _verdict(base["rows"][bssid], comps)
            out[bssid] = ("gone" if covering else "not_re_surveyed", reason, randomized)
        else:
            best, best_rank = None, None
            for idx, d in enumerate(drives):
                row = d["rows"].get(bssid)
                if not _placed(row):
                    continue
                rank = (1 if row["method"] == "strongest_sighting" else 0, idx)
                if best_rank is None or rank > best_rank:
                    best, best_rank = row, rank
            reason, covering, _ = _verdict(best, [base])
            out[bssid] = ("new" if covering else "first_observed", reason, randomized)
    return out


def _by_status(items):
    sets = {s: set() for s in compare.STATUSES}
    for bssid, status in items:
        sets[status].add(bssid)
    return sets


def _removed(manifest):
    return set(manifest["window"]["removed"]) | set(manifest["truncation"]["removed"])


def _assert_margins(drives, manifest):
    """Every removed BSSID sits more than 2 m from R against each comparison chain.

    The distances are the oracle's own (its per-query projection), so the margin also
    absorbs the sub-metre disagreement with the classifier's median-fix projection.
    """
    base = drives[0]["rows"]
    for bssid in _removed(manifest):
        row = base[bssid]
        for d in drives[1:]:
            for dist in naive_min_distances(d["fixes"], row["lat"], row["lon"]):
                if dist is not None:
                    assert abs(dist - RADIUS) > MARGIN_M, (d["key"], dist)


@pytest.fixture(scope="module")
def pair(env):
    keys = (env["k1"], env["k2"])
    rows, first = _all_rows(env, keys, randomized="include")
    drives = _load_world(env["db"], keys)
    return {"rows": rows, "first": first, "drives": drives, "keys": keys}


@pytest.fixture(scope="module")
def triple(env):
    keys = (env["k1"], env["k2"], env["k3"])
    rows, first = _all_rows(env, keys, randomized="include")
    drives = _load_world(env["db"], keys)
    return {"rows": rows, "first": first, "drives": drives, "keys": keys}


def _check_sets(world, manifest):
    expected = _expected(world["drives"])
    rows = world["rows"]
    assert len(rows) == len(expected)
    got = _by_status((r["bssid"], r["status"]) for r in rows)
    want = _by_status((b, v[0]) for b, v in expected.items())
    for status in compare.STATUSES:
        assert got[status] == want[status], status
    for r in rows:
        status, reason, randomized = expected[r["bssid"]]
        assert r["randomized"] is randomized
        if reason is None:
            assert r["coverage"] is None
        else:
            assert r["coverage"]["reason"] == reason, r["bssid"]
    return expected


def test_planted_pair_sets(env, pair):
    manifest = env["manifest"]
    planted = manifest["planted"]
    _assert_margins(pair["drives"], manifest)
    expected = _check_sets(pair, manifest)
    got = _by_status((r["bssid"], r["status"]) for r in pair["rows"])
    assert got["changed"] == {planted["changed"]}
    assert planted["gone"] in got["gone"]
    assert manifest["window"]["edge_gone"] <= got["gone"]
    assert planted["new"] in got["new"] and planted["new_randomized"] in got["new"]
    assert {planted["first_observed"], planted["first_observed_randomized"]} == got[
        "first_observed"
    ]
    assert {planted["position_uncertain"], planted["band_unknown"]} <= got[
        "not_re_surveyed"
    ]
    assert manifest["window"]["track_gap"] <= got["not_re_surveyed"]
    assert manifest["window"]["pair_kept"] <= got["not_re_surveyed"]
    removed_gone = {
        b for b in _removed(manifest) if expected[b][0] == "gone"
    }
    assert removed_gone  # anti-vacuity: gone-at-edge is non-empty
    reasons = {
        reason
        for b, (status, reason, _r) in expected.items()
        if status == "not_re_surveyed"
    }
    assert {"track_gap", "out_of_radius"} <= reasons
    assert got["persisting"] == {
        b
        for b, v in expected.items()
        if v[0] == "persisting"
    }
    assert "band_not_captured" not in {
        r["coverage"]["reason"] for r in pair["rows"] if r["coverage"]
    }


def test_planted_manifest_literals(env, pair, triple):
    """Each planted BSSID against the verdict it was planted for, with no oracle (WR-06).

    The manifest names what each planting is; the expected status and reason here are
    typed from the plan's planting table, not derived from a second copy of classify.
    """
    planted = env["manifest"]["planted"]
    window = env["manifest"]["window"]
    k1, k2 = env["k1"], env["k2"]
    rows = {r["bssid"]: r for r in pair["rows"]}

    def check(name, status, reason, randomized=False):
        row = rows[planted[name]]
        assert row["status"] == status, name
        assert row["randomized"] is randomized, name
        got = None if row["coverage"] is None else row["coverage"]["reason"]
        assert got == reason, (name, got)
        return row

    gone = check("gone", "gone", "covered")
    assert gone["gone_evidence"] == [k2] and gone["seen_in"] == [k1]
    changed = check("changed", "changed", None)
    assert (changed["security_from"], changed["security_to"]) == ("wpa2", "open")
    assert changed["security_class"] == "open"
    for name, randomized in (("new", False), ("new_randomized", True)):
        row = check(name, "new", "covered", randomized)
        assert row["new_evidence"] == [k1] and row["seen_in"] == [k2]
    for name, randomized in (
        ("first_observed", False),
        ("first_observed_randomized", True),
    ):
        row = check(name, "first_observed", "out_of_radius", randomized)
        assert row["new_evidence"] == [] and row["seen_in"] == [k2]
    check("position_uncertain", "not_re_surveyed", "position_uncertain")
    check("band_unknown", "not_re_surveyed", "band_unknown")
    check("no_position", "not_re_surveyed", "no_position")
    check("ambiguous", "persisting", None)
    assert check("varies_channel", "persisting", None)["varies"] == ["channel"]
    # The window subsets were decided by the fixture's own geometry, not by the oracle.
    assert window["edge_gone"] and window["track_gap"]
    for b in window["edge_gone"]:
        assert rows[b]["status"] == "gone" and rows[b]["coverage"]["reason"] == "covered"
    for b in window["track_gap"]:
        assert rows[b]["status"] == "not_re_surveyed", b
        assert rows[b]["coverage"]["reason"] == "track_gap", b
    # 5 GHz APs drive 2 did not cover: drive 3 captures bg only, so never gone.
    triple_rows = {r["bssid"]: r for r in triple["rows"]}
    assert window["band_not_captured"]
    for b in window["band_not_captured"]:
        assert triple_rows[b]["status"] == "not_re_surveyed", b
        assert triple_rows[b]["coverage"]["reason"] != "covered", b


def test_planted_triple_sets(env, triple, pair):
    manifest = env["manifest"]
    _assert_margins(triple["drives"], manifest)
    expected = _check_sets(triple, manifest)
    got = _by_status((r["bssid"], r["status"]) for r in triple["rows"])
    d3_aps = set(manifest["d3"]["aps"])
    assert d3_aps and d3_aps <= got["persisting"] | got["changed"]
    removed = _removed(manifest) - d3_aps
    reasons = {b: expected[b][1] for b in removed if expected[b][0] != "persisting"}
    by_reason = [b for b, r in reasons.items() if r == "band_not_captured"]
    assert by_reason, "no removed BSSID is not_re_surveyed with band_not_captured"
    assert all(expected[b][0] == "not_re_surveyed" for b in by_reason)
    pair_status = {r["bssid"]: r["status"] for r in pair["rows"]}
    kept = manifest["window"]["pair_kept"] - d3_aps
    assert kept, "no removed BSSID keeps its pair verdict"
    triple_status = {r["bssid"]: r["status"] for r in triple["rows"]}
    # Neither drive 2 nor drive 3 covered these, so EVERY one keeps its pair verdict.
    assert all(
        pair_status[b] == triple_status[b] == "not_re_surveyed" for b in kept
    ), {b: (pair_status[b], triple_status[b]) for b in kept}
    assert triple["first"]["comparability"] is not None
    # band_not_captured appears only in the three-drive request (D-444).
    pair_reasons = {r["coverage"]["reason"] for r in pair["rows"] if r["coverage"]}
    triple_reasons = {r["coverage"]["reason"] for r in triple["rows"] if r["coverage"]}
    assert "band_not_captured" not in pair_reasons
    assert "band_not_captured" in triple_reasons


def test_planted_reason_codes(env, pair, triple, tmp_path):
    seen = set()
    for world in (pair, triple):
        seen |= {r["coverage"]["reason"] for r in world["rows"] if r["coverage"]}
    # no_track needs a drive with has_track = 0: a private copy, never the shared fixture.
    db = tmp_path / "no_track.db"
    shutil.copyfile(env["db"], db)
    con = sqlite3.connect(str(db))
    with con:
        con.execute("UPDATE session SET has_track = 0 WHERE session_key = ?", (env["k2"],))
    con.close()
    keys = (env["k1"], env["k2"])
    with client_over(db, tmp_path / "client") as client:
        scratch = {"client": client, "cache": {}}
        rows, first = _all_rows(scratch, keys, randomized="include")
    seen |= {r["coverage"]["reason"] for r in rows if r["coverage"]}
    kinds = {c["kind"]: c for c in first["comparability"]}
    assert kinds["no_track"]["session_keys"] == [env["k2"]]
    assert seen == set(compare.REASONS)
    # The planted baseline-only AP with no position is not re-surveyed for no_position.
    plant = env["manifest"]["planted"]["no_position"]
    row = next(r for r in pair["rows"] if r["bssid"] == plant)
    assert row["status"] == "not_re_surveyed"
    assert row["coverage"]["reason"] == "no_position"


def test_planted_wep_bucket(env, pair, triple):
    wep = env["manifest"]["wep"]
    rows = {r["bssid"]: r for r in pair["rows"] if r["bssid"] in wep}
    assert len(rows) == 3
    assert all(r["randomized"] for r in rows.values())
    assert sorted(r["status"] for r in rows.values()) == [
        "gone",
        "gone",
        "not_re_surveyed",
    ]
    unknown = [r for r in rows.values() if r["status"] == "not_re_surveyed"]
    assert unknown[0]["coverage"]["reason"] == "band_unknown"
    plain, _ = _all_rows(env, pair["keys"], randomized="exclude")
    assert not wep & {r["bssid"] for r in plain}
    head = pair["first"]["headline"]
    assert head["gone"]["count"] == sum(1 for r in plain if r["status"] == "gone")
    assert head["randomized"]["count"] == sum(1 for r in pair["rows"] if r["randomized"])
    assert head["randomized"]["count"] >= 3
    for r in triple["rows"]:
        if r["bssid"] in wep:
            assert r["randomized"] and r["status"] in ("gone", "not_re_surveyed")


def test_planted_seen_in_order(env, pair, triple):
    order = {env["k1"]: 0, env["k2"]: 1, env["k3"]: 2}
    for world in (pair, triple):
        for r in world["rows"]:
            idx = [order[k] for k in r["seen_in"]]
            assert idx == sorted(idx) and r["seen_count"] == len(idx)
    varies = env["manifest"]["planted"]["varies_channel"]
    row = next(r for r in pair["rows"] if r["bssid"] == varies)
    assert row["varies"] == ["channel"] and row["status"] == "persisting"


def test_planted_observation_fallthrough(env, pair, triple):
    ambiguous = env["manifest"]["planted"]["ambiguous"]
    for world in (pair, triple):
        row = next(r for r in world["rows"] if r["bssid"] == ambiguous)
        assert row["observation"]["session_key"] == env["k1"]


def test_planted_sessions_and_comparability(env, pair, triple):
    keys = {s["session_key"]: s["role"] for s in triple["first"]["sessions"]}
    assert keys == {
        env["k1"]: "baseline",
        env["k2"]: "comparison",
        env["k3"]: "comparison",
    }
    by_kind = {c["kind"]: c for c in triple["first"]["comparability"]}
    assert by_kind["band_differs"]["session_keys"] == [env["k3"]]
    assert "coverage_radius" in by_kind
    for world in (pair, triple):
        kinds = {c["kind"] for c in world["first"]["comparability"]}
        assert "tz_default" not in kinds


def _kinds(client, keys):
    body = _get(client, scope=_scope(*keys), limit=1).json()
    return {c["kind"]: c for c in body["comparability"]}


def test_planted_comparability_no_track(env, tmp_path):
    db = _copy_db(env["db"], tmp_path)
    con = sqlite3.connect(str(db))
    with con:
        con.execute("UPDATE session SET has_track = 0 WHERE session_key = ?", (env["k2"],))
    con.close()
    with client_over(db, tmp_path / "client") as client:
        kinds = _kinds(client, (env["k1"], env["k2"]))
    assert kinds["no_track"]["session_keys"] == [env["k2"]]


def test_planted_comparability_setup_differs(env, tmp_path):
    db = _copy_db(env["db"], tmp_path)
    con = sqlite3.connect(str(db))
    with con:
        con.execute(
            "UPDATE session SET driver = coalesce(driver, '') || '-changed'"
            " WHERE session_key = ?",
            (env["k2"],),
        )
    con.close()
    with client_over(db, tmp_path / "client") as client:
        kinds = _kinds(client, (env["k1"], env["k2"]))
    assert kinds["setup_differs"]["session_keys"] == [env["k2"]]
    assert "dwell" not in kinds["setup_differs"]["detail"]
    assert "driver:" in kinds["setup_differs"]["detail"]


def test_planted_comparability_tz_default(env, tmp_path):
    db = _copy_db(env["db"], tmp_path)
    ids = env["manifest"]["ids"]
    d1_name = _one(
        db, "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'meta'",
        ids["d1"],
    )
    stamp = re.search(r"\d{8}-\d{6}(?=\.meta$)", d1_name).group(0)
    con = sqlite3.connect(str(db))
    with con:
        name2 = con.execute(
            "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'meta'",
            (ids["d2"],),
        ).fetchone()[0]
        con.execute(
            "UPDATE source_file SET filename = ? WHERE session_id = ? AND kind = 'meta'",
            (re.sub(r"\d{8}-\d{6}(?=\.meta$)", stamp, name2), ids["d2"]),
        )
    con.close()
    with client_over(db, tmp_path / "client") as client:
        kinds = _kinds(client, (env["k1"], env["k2"]))
    assert kinds["tz_default"]["session_keys"] == [env["k2"]]


# --- GET /compare/map -------------------------------------------------------------


def _map(client, keys, **params):
    return client.get("/compare/map", params={"scope": _scope(*keys), **params})


@pytest.fixture(scope="module")
def mapped(env):
    keys = (env["k1"], env["k2"], env["k3"])
    r = _map(env["client"], keys, randomized="include")
    assert r.status_code == 200, r.text
    return {"body": r.json(), "keys": keys}


def _ap_features(body):
    return [f for f in body["features"] if f["properties"]["kind"] == "ap"]


def _track_features(body):
    return [f for f in body["features"] if f["properties"]["kind"] == "track"]


def test_map_positive_proof(env, mapped):
    fixes_by_key = {}
    for key in mapped["keys"]:
        fixes_by_key[key] = {
            (lon, lat)
            for lat, lon in _sql(
                env["db"],
                "SELECT lat, lon FROM gps_fix WHERE session_id ="
                " (SELECT id FROM session WHERE session_key = ?)",
                key,
            )
        }
        assert fixes_by_key[key]
        lon, lat = next(iter(fixes_by_key[key]))
        assert (lon + 1.0, lat + 1.0) not in fixes_by_key[key]
    track, interp = 0, 0
    for f in _ap_features(mapped["body"]):
        p = f["properties"]
        pos = tuple(f["geometry"]["coordinates"])
        if p["est_method"] == "strongest_sighting":
            track += 1
            assert pos in fixes_by_key[p["session_key"]], p["bssid"]
            assert p["err_m"] is None
        elif p["est_method"] == "strongest_interp":
            interp += 1
            assert pos not in fixes_by_key[p["session_key"]], p["bssid"]
            assert p["err_m"] is not None
    assert track and interp
    for f in _track_features(mapped["body"]):
        assert "err_m" not in f["properties"] or f["properties"]["err_m"] is None


def test_map_feature_properties(env, mapped):
    feats = _ap_features(mapped["body"])
    assert feats
    for f in feats:
        p = f["properties"]
        for name in ("session_key", "est_method", "err_m", "status", "seen_in", "randomized"):
            assert name in p, name
    for f in feats:
        if f["properties"]["status"] in ("gone", "not_re_surveyed"):
            assert f["properties"]["session_key"] == env["k1"]


def test_map_never_averaged(env, mapped):
    for f in _ap_features(mapped["body"]):
        p = f["properties"]
        lat, lon = _sql(
            env["db"],
            "SELECT est_lat, est_lon FROM ap_session WHERE bssid = ? AND session_id ="
            " (SELECT id FROM session WHERE session_key = ?)",
            p["bssid"],
            p["session_key"],
        )[0]
        assert f["geometry"]["coordinates"] == [lon, lat], p["bssid"]


def test_map_one_per_bssid(env, mapped):
    bssids = [f["properties"]["bssid"] for f in _ap_features(mapped["body"])]
    assert len(bssids) == len(set(bssids))
    rows, _ = _all_rows(env, mapped["keys"], randomized="include")
    # D-453: no union-level count; a row is drawn exactly when it has an observation.
    assert "unplaced" not in mapped["body"]
    assert set(bssids) == {r["bssid"] for r in rows if r["observation"] is not None}


def test_map_omit_and_count(env, mapped):
    body = mapped["body"]
    ambiguous = env["manifest"]["planted"]["ambiguous"]
    # D-453: ambiguous in drive 2 but drawn from drive 1, so omitted nowhere.
    assert body["omitted"][env["k2"]]["ambiguous"] == 0
    assert body["ambiguous_placed_elsewhere"][env["k2"]] == 1
    assert "unplaced" not in body
    drawn = [f for f in _ap_features(body) if f["properties"]["bssid"] == ambiguous]
    assert len(drawn) == 1
    assert drawn[0]["properties"]["session_key"] == env["k1"]
    for key in mapped["keys"]:
        sid = _one(env["db"], "SELECT id FROM session WHERE session_key = ?", key)
        om = body["omitted"][key]
        data = queries.map_features(str(env["db"]), sid)
        drawn_n = len(data["aps"])
        total = _one(env["db"], "SELECT COUNT(*) FROM ap_session WHERE session_id = ?", sid)
        elsewhere = body["ambiguous_placed_elsewhere"][key]
        assert om["ambiguous"] + elsewhere == data["ambiguous_aps"]
        assert (
            om["ambiguous"] + elsewhere + om["unpositioned"] + om["placeholder"] + drawn_n
            == total
        )


def test_map_unplaceable_ambiguous_is_omitted(env, tmp_path):
    """D-453: with no placeable observation anywhere, the AP is counted where ambiguous."""
    db = _copy_db(env["db"], tmp_path)
    ambiguous = env["manifest"]["planted"]["ambiguous"]
    ids = env["manifest"]["ids"]
    con = sqlite3.connect(str(db))
    with con:
        con.execute(
            "UPDATE ap_session SET est_lat = NULL, est_lon = NULL, est_method = NULL"
            " WHERE bssid = ? AND session_id = ?",
            (ambiguous, ids["d1"]),
        )
    con.close()
    keys = (env["k1"], env["k2"])
    with client_over(db, tmp_path / "client") as client:
        body = _map(client, keys, randomized="include").json()
    assert body["omitted"][env["k2"]]["ambiguous"] == 1
    assert body["ambiguous_placed_elsewhere"][env["k2"]] == 0
    assert ambiguous not in {f["properties"]["bssid"] for f in _ap_features(body)}


def test_no_internal_id_in_compare_payloads(env, mapped):
    """D-403: drives are named by session_key only; no internal id leaves either route."""
    body = mapped["body"]
    assert body["sessions"]
    for s in body["sessions"]:
        # D-578: the drive's collector family is the one added field (plan 24-16).
        assert set(s) == {"session_key", "label", "start_utc", "role", "collector_kind"}
        assert s["collector_kind"] == "airodump"
    for f in body["features"]:
        assert "id" not in f["properties"] and "session_id" not in f["properties"]
    page = _get(env["client"], scope=_scope(*mapped["keys"]), limit=200).json()
    assert page["sessions"] == body["sessions"]
    for r in page["rows"]:
        assert "id" not in r
        if r["observation"] is not None:
            assert "session_id" not in r["observation"]


def test_map_tracks(env, mapped):
    tracks = _track_features(mapped["body"])
    assert sorted(t["properties"]["session_key"] for t in tracks) == sorted(mapped["keys"])


def test_map_randomized_filter(env):
    keys = (env["k1"], env["k2"])
    bodies = {m: _map(env["client"], keys, randomized=m).json() for m in ("exclude", "include", "only")}
    sets = {
        m: {f["properties"]["bssid"] for f in _ap_features(b)} for m, b in bodies.items()
    }
    for m in ("exclude", "only"):
        want = m == "only"
        assert all(f["properties"]["randomized"] is want for f in _ap_features(bodies[m]))
    assert sets["exclude"] | sets["only"] == sets["include"]
    assert not sets["exclude"] & sets["only"]
    assert sets["only"]
    heads = {json.dumps(b["headline"]["randomized"], sort_keys=True) for b in bodies.values()}
    assert len(heads) == 1


def test_map_per_session_bounds(env, tmp_path):
    keys = (env["k1"], env["k2"], env["k3"])
    db = _copy_db(env["db"], tmp_path)
    ids = {
        k: _one(db, "SELECT id FROM session WHERE session_key = ?", k) for k in keys
    }

    def bounds(sid):
        return _sql(
            db,
            "SELECT MIN(lat), MAX(lat), MIN(lon), MAX(lon) FROM gps_fix WHERE session_id = ?",
            sid,
        )[0]

    b2, b3 = bounds(ids[env["k2"]]), bounds(ids[env["k3"]])
    # A point inside drive 2's box and outside drive 3's box (hence inside the union).
    candidates = [
        (lat, lon)
        for lat, lon in _sql(
            db, "SELECT lat, lon FROM gps_fix WHERE session_id = ?", ids[env["k2"]]
        )
        if not (b3[0] <= lat <= b3[1] and b3[2] <= lon <= b3[3])
    ]
    assert candidates, (b2, b3)
    lat, lon = candidates[0]
    with client_over(db, tmp_path / "ok") as client:
        body = _map(client, keys, randomized="include").json()
    victim = next(
        f["properties"]["bssid"]
        for f in _ap_features(body)
        if f["properties"]["session_key"] == env["k3"]
        and f["properties"]["est_method"] == "strongest_sighting"
    )
    con = sqlite3.connect(str(db))
    with con:
        con.execute(
            "UPDATE ap_session SET est_lat = ?, est_lon = ? WHERE bssid = ? AND session_id = ?",
            (lat, lon, victim, ids[env["k3"]]),
        )
    con.close()
    with client_over(db, tmp_path / "bad") as client:
        r = _map(client, keys, randomized="include")
    assert r.status_code == 500, r.text[:200]
    assert "gps_fix bounds" in r.text, r.text[:300]


def _shared_refusal_queries(env):
    """Every refusal the two routes share, as raw query strings (WR-07)."""
    q = urllib.parse.quote
    pair = q(_scope(env["k1"], env["k2"]))
    return {
        "radius_low": f"scope={pair}&radius_m=49",
        "radius_high": f"scope={pair}&radius_m=301",
        "radius_text": f"scope={pair}&radius_m=150.0",
        "randomized": f"scope={pair}&randomized=bogus",
        "repeat_scope": f"scope={pair}&scope={pair}",
        "repeat_baseline": f"scope={pair}&baseline={q(env['k1'])}&baseline={q(env['k1'])}",
        "repeat_radius": f"scope={pair}&radius_m=150&radius_m=150",
        "repeat_randomized": f"scope={pair}&randomized=include&randomized=include",
        "repeat_hide_self": f"scope={pair}&hide_self=true&hide_self=true",
        "missing_scope": "",
        "one_key": f"scope={q(_scope(env['k1']))}",
        "nine_keys": f"scope={q(_scope(*[f'synthetic-drive-{i}' for i in range(9)]))}",
        "kind_dates": "scope="
        + q(json.dumps({"kind": "dates", "from": "2026-01-01", "to": "2026-12-31"})),
        "unknown_key": f"scope={q(_scope(env['k1'], 'no-such-drive-xyz'))}",
        "baseline_late": f"scope={pair}&baseline={q(env['k2'])}",
    }


@pytest.mark.parametrize(
    "case",
    [
        "radius_low",
        "radius_high",
        "radius_text",
        "randomized",
        "repeat_scope",
        "repeat_baseline",
        "repeat_radius",
        "repeat_randomized",
        "repeat_hide_self",
        "missing_scope",
        "one_key",
        "nine_keys",
        "kind_dates",
        "unknown_key",
        "baseline_late",
    ],
)
def test_map_refusals_shared(env, case):
    c = env["client"]
    query = _shared_refusal_queries(env)[case]
    a = c.get("/compare/map?" + query)
    b = c.get("/compare/networks?" + query)
    assert a.status_code == b.status_code, (a.text, b.text)
    assert a.status_code in (404, 422), a.text
    assert a.json() == b.json()
    assert "operand" in a.json() and "detail" not in a.json()


def test_map_refusals_shared_after_the_database(env, tmp_path):
    """The tombstone and the no-start refusals are identical on both routes too."""
    db = _copy_db(env["db"], tmp_path)
    ids = env["manifest"]["ids"]
    con = sqlite3.connect(str(db))
    with con:
        con.execute(
            "UPDATE session SET start_utc = NULL WHERE session_key = ?", (env["k2"],)
        )
    con.close()
    with client_over(db, tmp_path / "client") as client:
        gone = client.post(
            "/sessions/delete",
            json={"sessions": [{"id": ids["d3"], "session_key": env["k3"]}]},
        )
        assert gone.status_code == 200, gone.text
        for keys, operand in (
            ((env["k1"], env["k3"]), "scope.sessions"),
            ((env["k1"], env["k2"]), "scope"),
        ):
            a = _map(client, keys)
            b = _get(client, scope=_scope(*keys))
            assert a.status_code == b.status_code == 422, (a.text, b.text)
            assert a.json() == b.json()
            assert a.json()["operand"] == operand


def test_map_authorizer_census(env, monkeypatch, tmp_path):
    seen = set()
    real_connect = queries.sqlite3.connect

    def spying_connect(*args, **kwargs):
        con = real_connect(*args, **kwargs)

        def authorize(action, arg1, arg2, _dbname, _trigger):
            if action == sqlite3.SQLITE_READ:
                seen.add((arg1, arg2))
            return sqlite3.SQLITE_OK

        con.set_authorizer(authorize)
        return con

    monkeypatch.setattr(queries.sqlite3, "connect", spying_connect)
    keys = (env["k1"], env["k2"])
    assert _map(env["client"], keys, randomized="include").status_code == 200
    assert _get(env["client"], scope=_scope(*keys)).status_code == 200
    assert seen
    assert ("sighting", "airodump_gps_lag_s") not in seen
    assert not {t for t, _ in seen if t == "probe"}
    assert ("gps_fix", "lat") in seen and ("gps_fix", "lon") in seen


# --- Plan 19-04: vendor on rows, evidence fields on map features (D-476, D-477) ----


def test_api_rows_carry_vendor(env):
    keys = (env["k1"], env["k2"], env["k3"])
    rows, _ = _all_rows(env, keys, randomized="include")
    assert rows
    for row in rows:
        assert "vendor" in row
        stored = _one(env["db"], "SELECT manufacturer FROM ap WHERE bssid = ?", row["bssid"])
        assert row["vendor"] == stored


def test_api_randomized_rows_vendor_matches_ap_table(env):
    keys = (env["k1"], env["k2"], env["k3"])
    rows, _ = _all_rows(env, keys, randomized="include")
    randomized = [r for r in rows if r["randomized"]]
    assert randomized
    for row in randomized:
        stored = _one(env["db"], "SELECT manufacturer FROM ap WHERE bssid = ?", row["bssid"])
        # No lookup on randomized MACs: the row serves exactly what the engine stored.
        assert row["vendor"] == stored


def test_api_map_features_copy_best_power_from_observation_drive(env, mapped, tmp_path):
    # The planted fixture has one constant power, so give every drive its own (anti-vacuity).
    db = _copy_db(env["db"], tmp_path)
    con = sqlite3.connect(str(db))
    with con:
        con.execute("UPDATE ap_session SET best_power = -30 - session_id")
    con.close()
    with client_over(db, tmp_path / "client") as client:
        r = _map(client, mapped["keys"], randomized="include")
    assert r.status_code == 200, r.text
    feats = _ap_features(r.json())
    assert feats
    for f in feats:
        p = f["properties"]
        sid = _one(db, "SELECT id FROM session WHERE session_key = ?", p["session_key"])
        assert p["best_power"] == -30 - sid
    assert len({f["properties"]["best_power"] for f in feats}) > 1


def test_api_map_features_copy_classified_fields(env, mapped):
    rows, _ = _all_rows(env, mapped["keys"], randomized="include")
    by_bssid = {r["bssid"]: r for r in rows}
    feats = _ap_features(mapped["body"])
    assert feats
    for f in feats:
        p = f["properties"]
        row = by_bssid[p["bssid"]]
        for name in ("coverage", "security_from", "security_to", "varies"):
            assert p[name] == row[name], name


# --- security direction and downgrades (20-07; CMP-07) ------------------------------


def _planted_env(tmp_path):
    from tests.conftest import build_two_drive_compare_db

    db = build_two_drive_compare_db(tmp_path / "dir")
    keys = [r[0] for r in _sql(db, "SELECT session_key FROM session ORDER BY id")]
    return db, keys


def _changed_page(client, keys, **extra):
    params = {"scope": _scope(*keys), "limit": 200}
    params.update(extra)
    return _get(client, **params).json()


def test_downgrade_counts_derive_from_manifest(tmp_path):
    from tests.conftest import plant_security_directions

    db, keys = _planted_env(tmp_path)
    with client_over(db, tmp_path / "c0") as client:
        before = _changed_page(client, keys, limit=1)["headline"]["changed"]
    manifest = plant_security_directions(db)
    assert all(n >= 1 for k, n in manifest.items() if isinstance(k, tuple))
    with client_over(db, tmp_path / "c1") as client:
        after = _changed_page(client, keys, limit=1)["headline"]
    assert after["changed"]["count"] == before["count"] + manifest["total"]
    assert after["changed"]["downgrades"] == before["downgrades"] + manifest["downgrades"]
    assert after["changed"]["of"] == after["persisting"]["of"]
    assert after["changed"]["of_label"] == after["persisting"]["of_label"]


def test_security_change_sort_orders_downgrades_first(tmp_path):
    from tests.conftest import plant_security_directions

    db, keys = _planted_env(tmp_path)
    plant_security_directions(db)
    with client_over(db, tmp_path / "c") as client:
        body = _changed_page(client, keys, status="changed", sort="security_change")
        rows = body["rows"]
        directions = [r["security_direction"] for r in rows]
        group = [compare.DIRECTIONS.index(d) for d in directions]
        assert group == sorted(group)
        assert set(directions) == set(compare.DIRECTIONS)
        down = [r for r in rows if r["security_direction"] == "downgrade"]
        to_ranks = [compare.SECURITY_RANK[r["security_to"]] for r in down]
        assert to_ranks == sorted(to_ranks, reverse=True)
        assert (down[0]["security_from"], down[0]["security_to"]) == ("open", "wep")
        assert body["headline"]["changed"]["downgrades"] == len(down)
        for r in rows:
            if (r["security_from"], r["security_to"]) == ("enterprise", "wpa3"):
                assert r["security_direction"] == "same_tier"
        # desc reverses the groups.
        desc = _changed_page(
            client, keys, status="changed", sort="security_change", dir="desc"
        )["rows"]
        dgroup = [compare.DIRECTIONS.index(r["security_direction"]) for r in desc]
        assert dgroup == sorted(dgroup, reverse=True)
        # Non-changed rows carry no direction and sort last.
        everything = _changed_page(client, keys, sort="security_change")["rows"]
        seen_none = False
        for r in everything:
            if r["security_direction"] is None:
                seen_none = True
            else:
                assert not seen_none
            if r["status"] != "changed":
                assert r["security_direction"] is None


def test_downgrade_map_feature_matches_networks_row(tmp_path):
    from tests.conftest import plant_security_directions

    db, keys = _planted_env(tmp_path)
    plant_security_directions(db)
    with client_over(db, tmp_path / "c") as client:
        rows = {
            r["bssid"]: r
            for r in _changed_page(client, keys, status="changed")["rows"]
        }
        resp = client.get(
            "/compare/map", params={"scope": _scope(*keys), "randomized": "include"}
        )
        assert resp.status_code == 200, resp.text
        feats = [
            f["properties"]
            for f in _ap_features(resp.json())
            if f["properties"].get("bssid") in rows
        ]
    assert feats
    for props in feats:
        assert props["security_direction"] == rows[props["bssid"]]["security_direction"]


def test_downgrade_non_changed_rows_have_null_direction(env):
    rows, _ = _all_rows(env, (env["k1"], env["k2"]), randomized="include")
    assert rows
    for r in rows:
        if r["status"] != "changed":
            assert r["security_direction"] is None


def test_plant_many_downgrades_counts_from_manifest(tmp_path):
    from tests.conftest import plant_many_downgrades

    db, keys = _planted_env(tmp_path)
    with client_over(db, tmp_path / "c0") as client:
        before = _changed_page(client, keys, limit=1)["headline"]["changed"]["count"]
    got = plant_many_downgrades(db, 25)
    assert got["flipped"] == 25 and len(got["bssids"]) == 25
    with client_over(db, tmp_path / "c1") as client:
        after = _changed_page(client, keys, limit=1)["headline"]["changed"]["count"]
    assert after == before + 25
    with pytest.raises(ValueError, match=r"\d+ eligible"):
        plant_many_downgrades(db, 10**6)


# --- radius recompute on the radius-sensitive fixture (20-07; CMP-10, D-512) --------

RADIUS_STOPS = (50, 100, 150, 200, 250, 300)


def test_radius_recompute_on_planted_fixture(env):
    scope = _scope(env["k1"], env["k2"])
    bodies = {
        r: _get(env["client"], scope=scope, radius_m=str(r), limit=1).json()
        for r in RADIUS_STOPS
    }
    default = _get(env["client"], scope=scope, limit=1).json()
    gone = [bodies[r]["headline"]["gone"]["count"] for r in RADIUS_STOPS]
    nre = [bodies[r]["headline"]["not_re_surveyed"]["count"] for r in RADIUS_STOPS]
    print("RADIUS gone per stop", dict(zip(RADIUS_STOPS, gone)), "nre", nre)
    assert gone == sorted(gone)
    assert len({g + n for g, n in zip(gone, nre)}) == 1
    assert gone[0] != gone[-1]
    for r in RADIUS_STOPS:
        assert bodies[r]["coverage_radius_m"] == r
        assert bodies[r].get("radius_is_default", False) is (r == 150)
    assert default["headline"] == bodies[150]["headline"]
    assert default["radius_is_default"] is True


def test_radius_off_stop_in_range_is_served_as_is(env):
    body = _get(
        env["client"], scope=_scope(env["k1"], env["k2"]), radius_m="175", limit=1
    )
    assert body.status_code == 200, body.text
    body = body.json()
    assert body["coverage_radius_m"] == 175
    assert body["radius_is_default"] is False


@pytest.mark.parametrize("bad", ["49", "301", "abc", "", "1.5"])
def test_radius_refused_values(env, bad):
    r = _get(env["client"], scope=_scope(env["k1"], env["k2"]), radius_m=bad)
    _refused(r, "radius_m")
    assert bad == "" or bad not in r.text
