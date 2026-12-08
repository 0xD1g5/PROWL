"""Plan 25-19: the comparison is collector-honest.

D-579 / D-626 (the chosen observation carries its own session's collector fields and
nothing from another drive), D-625 (a field only one collector captures, or that is
unknown on a drive, is not comparable -- never changed, never varies), D-578 (security
changes still compare only the normalised class), D-632 (the collector_differs entry names
the collector-only fields).

Messages print counts only; no MAC literal is written (identifiers are built at run time
or read from the database).
"""

import copy
import json
import pathlib
import sys

import pytest

sys.path.insert(0, "tests")
from conftest import client_over

from backend import compare, field_coverage, field_state, schemas

SESSION_KEYS = ("air-a", "kis-b")


def _bssid(n=1):
    return ":".join(f"{x:02X}" for x in (2, 0, 0, 0, 0, n))


def _sess(sid, key, start, kind, **kw):
    s = {
        "id": sid,
        "session_key": key,
        "name": key,
        "label": key,
        "start_utc": start,
        "has_track": 0,
        "band": "abg",
        "interface": "wlan1",
        "driver": "drv",
        "dwell_ms": 200,
        "collector": "col",
        "collector_kind": kind,
    }
    s.update(kw)
    return s


def _row(sid, bssid, **kw):
    r = {
        "session_id": sid,
        "bssid": bssid,
        "essid": "net",
        "hidden": 0,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -50,
        "est_lat": 42.0,
        "est_lon": -71.0,
        "est_method": "strongest_sighting",
        "is_self": False,
        "locally_admin": False,
        "err_m": None,
        # Plan 26-07 (XCK-03): the basis fields compare_presence now serves.
        "err_basis": field_state.na("airodump"),
        "crosscheck_reason": None,
        "radius_source_m": None,
        "ambiguous": False,
        "pmf": field_state.pmf_state("capable"),
        "mobile": field_state.na("airodump"),
        "span_m": field_state.na("airodump"),
    }
    r.update(kw)
    return r


def _kis(sid, bssid, **kw):
    over = {
        "est_method": "native_peak",
        "pmf": field_state.pmf_state("required"),
        "mobile": field_state.value(True),
        "span_m": field_state.value(12.0),
    }
    over.update(kw)
    return _row(sid, bssid, **over)


def _two(air_kind="airodump", kis_kind="kismet"):
    return [
        _sess(1, SESSION_KEYS[0], "2026-01-01T12:00:00+00:00", air_kind),
        _sess(2, SESSION_KEYS[1], "2026-01-02T12:00:00+00:00", kis_kind),
    ]


def _run(presence, sessions=None, **kw):
    sessions = sessions or _two()
    kw.setdefault("radius_m", 150)
    return compare.classify(sessions, presence, {s["id"]: [] for s in sessions}, {}, **kw)


def _row_of(out, bssid):
    return next(r for r in out["rows"] if r["bssid"] == bssid)


# --- D-626: the observation carries its own session's values ---------------------------


def test_observation_carries_the_chosen_drives_own_collector_fields():
    b = _bssid()
    air = _row(1, b)
    kis = _kis(2, b)
    out = _run([air, kis])
    obs = _row_of(out, b)["observation"]
    # airodump's strongest_sighting outranks Kismet's native_peak.
    assert obs["session_key"] == SESSION_KEYS[0]
    assert obs["pmf"] == field_state.pmf_state("capable")
    assert obs["mobile"] == field_state.na("airodump")
    assert obs["span_m"] == field_state.na("airodump")
    # Take the airodump drive out of the running: the Kismet values appear, whole.
    out = _run([_row(1, b, est_lat=None, est_lon=None), kis])
    obs = _row_of(out, b)["observation"]
    assert obs["session_key"] == SESSION_KEYS[1]
    assert obs["pmf"] == field_state.pmf_state("required")
    assert obs["mobile"] == field_state.value(True)
    assert obs["span_m"] == field_state.value(12.0)


def test_airodump_observation_reads_unknown_pmf_not_the_kismet_value():
    b = _bssid()
    air = _row(1, b, pmf=field_state.unknown("beacons_not_parsed"))
    out = _run([air, _kis(2, b)])
    obs = _row_of(out, b)["observation"]
    assert obs["pmf"] == field_state.unknown("beacons_not_parsed")
    assert obs["mobile"]["state"] == "na"


def test_no_row_level_collector_field_is_added():
    assert "collector_kind" not in schemas.CompareRow.model_fields
    assert "pmf" not in schemas.CompareRow.model_fields
    assert {"pmf", "mobile", "span_m"} <= set(schemas.CompareObservation.model_fields)


def test_observation_validates_against_the_schema():
    b = _bssid()
    out = _run([_row(1, b), _kis(2, b)])
    for row in out["rows"]:
        schemas.CompareRow.model_validate(row)


# --- Task 2: not_comparable, honest varies, collector_differs fields (D-625, D-632) ---


# === Task 2: not_comparable, honest varies, collector_differs fields (D-625, D-632) =====

def _nc(row):
    return [(e["field"], e["reason"], e["session_key"]) for e in row["not_comparable"]]


def test_pmf_values_on_both_drives_compare_and_can_vary():
    b = _bssid()
    out = _run([_row(1, b), _kis(2, b)])
    row = _row_of(out, b)
    assert "pmf" in row["varies"]
    assert not any(f == "pmf" for f, _, _ in _nc(row))


def test_pmf_equal_on_both_drives_does_not_vary():
    b = _bssid()
    out = _run([_row(1, b), _kis(2, b, pmf=field_state.pmf_state("capable"))])
    assert "pmf" not in _row_of(out, b)["varies"]


def test_unknown_pmf_on_one_drive_is_not_comparable_never_varies():
    b = _bssid()
    air = _row(1, b, pmf=field_state.unknown("beacons_not_parsed"))
    row = _row_of(_run([air, _kis(2, b)]), b)
    assert _nc(row) == [("pmf", "beacons_not_parsed", SESSION_KEYS[0])] + [
        ("mobile", "airodump", SESSION_KEYS[0])
    ]
    assert "pmf" not in row["varies"]


def test_mobile_on_an_airodump_and_kismet_pair_is_never_compared():
    b = _bssid()
    row = _row_of(_run([_row(1, b), _kis(2, b, pmf=field_state.pmf_state("capable"))]), b)
    assert _nc(row) == [("mobile", "airodump", SESSION_KEYS[0])]
    assert "mobile" not in row["varies"]


def test_two_kismet_drives_mobile_yes_versus_no_varies():
    b = _bssid()
    sessions = _two("kismet", "kismet")
    row = _row_of(
        _run(
            [_kis(1, b), _kis(2, b, mobile=field_state.value(False))],
            sessions=sessions,
        ),
        b,
    )
    assert "mobile" in row["varies"]
    assert row["not_comparable"] == []


def test_two_kismet_drives_with_equal_mobile_do_not_vary_and_unknown_is_not_comparable():
    b, c = _bssid(1), _bssid(2)
    sessions = _two("kismet", "kismet")
    out = _run(
        [
            _kis(1, b),
            _kis(2, b),
            _kis(1, c),
            _kis(2, c, mobile=field_state.unknown("no_location")),
        ],
        sessions=sessions,
    )
    assert _row_of(out, b)["varies"] == [] and _row_of(out, b)["not_comparable"] == []
    row = _row_of(out, c)
    assert _nc(row) == [("mobile", "no_location", SESSION_KEYS[1])]
    assert "mobile" not in row["varies"]


def test_a_bssid_seen_by_one_drive_has_no_not_comparable_entries():
    b = _bssid()
    out = _run([_row(1, b, pmf=field_state.unknown("beacons_not_parsed"))])
    row = _row_of(out, b)
    assert row["not_comparable"] == [] and row["varies"] == []


def _strip(presence):
    """The same rows with PMF and Mobile made identical everywhere."""
    out = copy.deepcopy(presence)
    for r in out:
        r["pmf"] = field_state.pmf_state("capable")
        r["mobile"] = field_state.na("airodump")
    return out


def test_status_and_security_changes_ignore_pmf_and_mobile():
    b, c, d = _bssid(1), _bssid(2), _bssid(3)
    presence = [
        _row(1, b, pmf=field_state.unknown("beacons_not_parsed")),
        _kis(2, b),
        _row(1, c),
        _kis(2, c, security_class="wpa3"),
        _row(1, d),
        _kis(2, d, pmf=field_state.pmf_state("capable")),
        _row(1, _bssid(4)),
    ]
    for sessions in (_two(), _two("kismet", "kismet")):
        full = _run(presence, sessions=sessions)
        bare = _run(_strip(presence), sessions=sessions)
        assert [(r["bssid"], r["status"]) for r in full["rows"]] == [
            (r["bssid"], r["status"]) for r in bare["rows"]
        ]
        want = [r["bssid"] for r in compare.security_changes(bare["rows"])]
        got = [r["bssid"] for r in compare.security_changes(full["rows"])]
        assert got == want


def _entry(order, session_pmf=None):
    out = compare._comparability(order, {}, {}, 150, session_pmf or {})
    hits = [e for e in out if e["kind"] == "collector_differs"]
    return hits[0] if hits else None


def test_collector_differs_names_collector_only_fields_when_pmf_compares():
    e = _entry(_two())
    assert e["fields"] == ["mobile", "kismet_type"]


def test_collector_differs_names_pmf_for_an_unparsed_airodump_drive():
    e = _entry(_two(), {1: "beacons_not_parsed", 2: None})
    assert e["fields"] == ["pmf", "mobile", "kismet_type"]
    assert "uptime" not in e["fields"]


def test_collector_differs_names_pmf_for_a_pre_v3_kismet_drive():
    e = _entry(_two(), {1: None, 2: "pre_v3"})
    assert e["fields"] == ["pmf", "mobile", "kismet_type"]


def test_collector_differs_does_not_name_pmf_when_every_drive_lacks_it():
    e = _entry(_two(), {1: "beacons_not_parsed", 2: "pre_v3"})
    assert "pmf" not in e["fields"]


def test_two_airodump_drives_have_no_collector_differs_entry():
    assert _entry(_two("airodump", "airodump"), {1: "beacons_not_parsed", 2: None}) is None


def test_other_comparability_entries_carry_an_empty_fields_list():
    out = compare._comparability(_two(), {}, {}, 150, {})
    radius = next(e for e in out if e["kind"] == "coverage_radius")
    assert radius["fields"] == []


def test_collector_only_fields_are_single_collector_in_the_coverage_table():
    assert compare.COMPARED_COLLECTOR_FIELDS == ("pmf", "mobile")
    assert compare.COLLECTOR_ONLY_FIELDS == ("mobile", "kismet_type")
    for name in compare.COLLECTOR_ONLY_FIELDS:
        rows = [v for k, v in field_coverage.COVERAGE.items() if k.endswith((":" + name, "." + name))]
        assert rows, name
        assert {v[0] for v in rows} == {"kismet"}, name


def test_not_comparable_entry_validates_and_refuses_an_unknown_field():
    schemas.CompareNotComparable(field="pmf", reason="airodump", session_key="k")
    schemas.CompareNotComparable(field="mobile", reason="no_location", session_key="k")
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(field="essid", reason="airodump", session_key="k")
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(field="pmf", reason="made_up", session_key="k")


def _compare_body(db, keys, route="/compare/networks"):
    scope = json.dumps({"kind": "sessions", "sessions": list(keys)})
    rows, offset, first = [], 0, None
    with client_over(db, pathlib.Path(db).parent) as client:
        if route == "/compare/map":
            r = client.get(route, params={"scope": scope})
            assert r.status_code == 200, r.status_code
            return r.json()
        while True:
            r = client.get(route, params={"scope": scope, "limit": 200, "offset": offset})
            assert r.status_code == 200, r.status_code
            body = r.json()
            first = first or body
            rows.extend(body["rows"])
            offset += 200
            if offset >= body["total"]:
                break
    first["rows"] = rows
    return first


# --- Review CR-01: a field no compared drive's collector captures is not compared ------


def test_two_airodump_drives_have_no_not_comparable_entries():
    b = _bssid()
    sessions = _two("airodump", "airodump")
    row = _row_of(_run([_row(1, b), _row(2, b)], sessions=sessions), b)
    # Both drives read Mobile n/a (airodump): nothing to compare, nothing to disclose.
    assert row["not_comparable"] == []
    assert "mobile" not in row["varies"]


def test_two_airodump_drives_still_disclose_an_unknown_pmf():
    b = _bssid()
    sessions = _two("airodump", "airodump")
    air = _row(1, b, pmf=field_state.unknown("beacons_not_parsed"))
    row = _row_of(_run([air, _row(2, b)], sessions=sessions), b)
    assert _nc(row) == [("pmf", "beacons_not_parsed", SESSION_KEYS[0])]


def test_a_field_unknown_on_every_drive_stays_not_comparable():
    # D-625: "unknown on either drive" is not comparable; two pre-v3 Kismet drives keep
    # their entries (only the all-n/a case is skipped).
    b = _bssid()
    sessions = _two("kismet", "kismet")
    pre = {"pmf": field_state.unknown("pre_v3"), "mobile": field_state.unknown("pre_v3")}
    row = _row_of(_run([_kis(1, b, **pre), _kis(2, b, **pre)], sessions=sessions), b)
    assert _nc(row) == [
        ("pmf", "pre_v3", SESSION_KEYS[0]),
        ("pmf", "pre_v3", SESSION_KEYS[1]),
        ("mobile", "pre_v3", SESSION_KEYS[0]),
        ("mobile", "pre_v3", SESSION_KEYS[1]),
    ]
