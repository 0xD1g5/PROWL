"""CMP-11 Arm B: the compare server budgets on a three-drive fixture at reference-drive scale.

D-473 measures lag-free by the v1.0 bar with at least three ref-drive-sized drives; D-479
records the speed fixes that make 250 ms hold; D-480 defines the fixture. Since D-821 the
three drives are invented: ``budget_three_drive_db`` builds them from
``build_invented_large_folder`` at ``BUDGET_SCALE``, whose round invented sizes
(``BUDGET_AP_COUNT``, ``BUDGET_STATION_COUNT``, ``BUDGET_SIGHTING_COUNT``) are at or above
the reference drive's own figures. That claim is checked privately, as a boolean only, by
``tests/real/test_compare_budget_scale.py``. No full MAC literal is written here.
"""

import json
import sqlite3
import time

import pytest

from backend import compare
from tests.conftest import (
    BUDGET_AP_COUNT,
    BUDGET_SCALE,
    BUDGET_SIGHTING_COUNT,
    BUDGET_STATION_COUNT,
    client_over,
)

#: The v1.0 table budget reused unchanged (06-RESEARCH Measurement 4: worst case 44.7 ms,
#: times roughly 5.6). Arm B of CMP-11 is this bar on a three-drive fixture (D-473).
SERVER_BUDGET_S = 0.250

#: Measured on the three-drive fixture after the D-479 speed fixes (19-RESEARCH, 70-82
#: ms). Ledger 19-02: re-measured at execution, worst table case 98 ms, map 213 ms.
MEASURED_3_DRIVE_S = 0.098

#: The map has its own recorded budget (D-479), separate from the table bar.
MAP_BUDGET_S = 0.750
MEASURED_3_DRIVE_MAP_S = 0.213

#: The CSV export over the same fixture, randomized=include (ledger 20-08, D-424).
MEASURED_3_DRIVE_EXPORT_S = 0.108


def _scope(*keys):
    return json.dumps({"kind": "sessions", "sessions": list(keys)})


def _get(client, **params):
    return client.get("/compare/networks", params=params)


def test_three_drive_fixture_shape(budget_three_drive_db, tmp_path):
    db, keys = budget_three_drive_db
    assert len(keys) == 3
    # D-821: the builder self-checked the source pair against BUDGET_SCALE's "two" shape,
    # (s1 APs, s2 APs, s1 WEP, s2 WEP, s1 sightings, s2 sightings, s2 start); that shape
    # meets the budget sizes, and both ingested drives keep the full station set (drive 3
    # is the D-480 SQL copy of sessions, runs, fixes, sightings and APs only).
    two = BUDGET_SCALE["two"]
    assert two[0] >= BUDGET_AP_COUNT and two[4] >= BUDGET_SIGHTING_COUNT, two
    con = sqlite3.connect(db)
    try:
        stations = [
            r[0]
            for r in con.execute(
                "SELECT count(*) FROM client_session GROUP BY session_id ORDER BY session_id"
            )
        ]
    finally:
        con.close()
    assert stations == [BUDGET_STATION_COUNT] * 2, stations
    with client_over(db, tmp_path) as client:
        r = _get(client, scope=_scope(*keys), randomized="include", limit=1)
        assert r.status_code == 200, r.text
        body = r.json()
    head = body["headline"]
    for status in ("gone", "new", "changed"):
        assert head[status]["count"] > 0, (status, head[status])
    assert [s["role"] for s in body["sessions"]] == [
        "baseline",
        "comparison",
        "comparison",
    ], body["sessions"]
    kinds = [w.get("kind") for w in body["comparability"]]
    assert "tz_default" not in kinds, body["comparability"]


@pytest.fixture(scope="module")
def three_client(budget_three_drive_db, tmp_path_factory):
    db, keys = budget_three_drive_db
    with client_over(db, tmp_path_factory.mktemp("budget_client")) as client:
        # One warm-up request so the first-call import and cache cost is not timed.
        assert _get(client, scope=_scope(*keys), limit=1).status_code == 200
        yield client, keys


#: WR-07: each case is timed this many times and the best (minimum) sample is asserted. One
#: GC pause, throttle or cold cache inflates a single sample; it cannot inflate all of them.
#: The budgets themselves are unchanged.
WARM_REPEATS = 5


def _best_of(client, path, check, *, repeats=WARM_REPEATS, clock=time.perf_counter, **params):
    """Time ``repeats`` identical requests and return (first response, best elapsed).

    ``check`` is the anti-vacuity assertion (status and rows). It runs on EVERY response
    before any timing is compared, so a fast refusal or an empty answer can never pass.
    """
    first = None
    best = None
    for _ in range(repeats):
        started = clock()
        response = client.get(path, params=params)
        elapsed = clock() - started
        check(response)
        if first is None:
            first = response
        best = elapsed if best is None or elapsed < best else best
    return first, best


def _assert_inside(label, elapsed, budget, measured):
    print(f"BUDGET {label}: {elapsed * 1000:.1f} ms")
    assert elapsed < budget, (
        f"{label} took {elapsed * 1000:.1f} ms, over the {budget * 1000:.0f} ms budget"
        f" (measured {measured * 1000:.1f} ms)"
    )


def _check_page(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["rows"]) == min(200, body["total"]) and body["rows"]


@pytest.mark.parametrize("sort", compare.COMPARE_SORT_KEYS)
@pytest.mark.parametrize("direction", ("asc", "desc"))
def test_compare_networks_budget(three_client, sort, direction):
    client, keys = three_client
    _, elapsed = _best_of(
        client,
        "/compare/networks",
        _check_page,
        scope=_scope(*keys),
        sort=sort,
        dir=direction,
        limit=200,
    )
    _assert_inside(
        f"compare {sort} {direction}", elapsed, SERVER_BUDGET_S, MEASURED_3_DRIVE_S
    )


@pytest.mark.parametrize(
    "params", [{"status": "gone"}, {"randomized": "include"}], ids=["gone", "include"]
)
def test_compare_networks_budget_filters(three_client, params):
    client, keys = three_client
    _, elapsed = _best_of(
        client, "/compare/networks", _check_page, scope=_scope(*keys), limit=200, **params
    )
    _assert_inside(f"compare {params}", elapsed, SERVER_BUDGET_S, MEASURED_3_DRIVE_S)


@pytest.mark.parametrize("radius", (50, 300))
def test_compare_networks_budget_radius_extremes(three_client, radius):
    client, keys = three_client
    _, elapsed = _best_of(
        client,
        "/compare/networks",
        _check_page,
        scope=_scope(*keys),
        radius_m=str(radius),
        limit=200,
    )
    _assert_inside(
        f"compare radius {radius}", elapsed, SERVER_BUDGET_S, MEASURED_3_DRIVE_S
    )


def _check_map(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body.get("features") or body.get("aps"), list(body)


def test_compare_map_budget(three_client):
    client, keys = three_client
    _, elapsed = _best_of(client, "/compare/map", _check_map, scope=_scope(*keys))
    _assert_inside("compare map", elapsed, MAP_BUDGET_S, MEASURED_3_DRIVE_MAP_S)


class _FakeResponse:
    def __init__(self, status_code, rows):
        self.status_code = status_code
        self.text = "fake"
        self._rows = rows

    def json(self):
        return {"rows": self._rows, "total": len(self._rows)}


class _FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def get(self, path, params=None):
        self.calls += 1
        return self._responses.pop(0)


def _fake_clock(durations):
    """A clock whose consecutive (start, stop) pairs differ by the given durations."""
    ticks = []
    now = 0.0
    for d in durations:
        ticks += [now, now + d]
        now += d + 1.0
    it = iter(ticks)
    return lambda: next(it)


def test_best_of_asserts_the_minimum_of_warm_repeats():
    # WR-07: one slow outlier (a GC pause, a throttle) among fast samples is not a failure.
    ok = _FakeResponse(200, [{"bssid": "x"}])
    client = _FakeClient([ok] * 5)
    first, best = _best_of(
        client, "/compare/networks", _check_page, clock=_fake_clock([0.9, 0.05, 0.3, 0.06, 0.07])
    )
    assert client.calls == WARM_REPEATS == 5
    assert first is ok
    assert best == pytest.approx(0.05)
    assert best < SERVER_BUDGET_S


def test_best_of_runs_the_anti_vacuity_check_on_every_sample():
    # A fast refusal or an empty page fails before any timing is compared.
    good = _FakeResponse(200, [{"bssid": "x"}])
    for bad in (_FakeResponse(422, [{"bssid": "x"}]), _FakeResponse(200, [])):
        client = _FakeClient([good, good, bad, good, good])
        with pytest.raises(AssertionError):
            _best_of(client, "/compare/networks", _check_page, clock=_fake_clock([0.01] * 5))


def _check_export(response):
    assert response.status_code == 200, response.text
    text = response.content.decode("utf-8")
    assert text.startswith(chr(0xFEFF)) and text.count("\r\n") > 2


def test_compare_export_budget(three_client):
    client, keys = three_client
    _, elapsed = _best_of(
        client,
        "/compare/export",
        _check_export,
        scope=_scope(*keys),
        randomized="include",
    )
    _assert_inside("compare export", elapsed, SERVER_BUDGET_S, MEASURED_3_DRIVE_EXPORT_S)
