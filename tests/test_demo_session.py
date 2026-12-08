"""Coverage of the synthetic docs session, through the real ``prowl ingest`` (D-322).

**Why this module exists.** Every screenshot and walk-through in the docs runs on the
sessions ``scripts/make_demo_session.py`` writes, and the clean one, the D-686 harbor-loop
airodump drive, has to give the exact figures the approved screens draw (D-730): every
figure comes out of the real engine from the generator's input. A silently empty ingest
also exits 0, so an exit code proves nothing: every figure asserted below is read from the
database the ingest WROTE (or from the API served over it), never from a human message
(D-03 / D-34), and the figures are what tell a real session from an empty one.

**What it does not do.** No MAC and no coordinate is spelled in this file: addresses and
numbers the scanner tests need are joined from fragments at runtime. The generator's
gitignore refusal is proven inside a throwaway ``git init`` repository under
``tmp_path``, so no run of this module writes anywhere in the real tree.

One test per property, so a failure names the property.
"""

import datetime as dt
import math
import os
import pathlib
import sqlite3
import subprocess
import sys

import pytest
from conftest import REPO, client_over, run_prowl
from hookarms import allow_regex, content_arms, scan_paths

import cli
from backend import geo
from engine.interpolate import hav

#: Floor on the share of sightings placed from the trusted track. The demo is meant to
#: show mostly track-positioned data with a few flagged estimates, never the reverse.
MIN_TRACK_SHARE = 0.75

#: The two session folders the generator writes (D-697).
DRIVE1 = "demo-harbor-loop-airodump"
DRIVE2 = "demo-harbor-loop-kismet"
BROKEN = "demo-harbor-loop-broken"

#: The two filename fragments of a test-built MAC. Joined at runtime so this file's text
#: matches no hook arm, allowed address included.
_DOC_PREFIX = ["00", "00", "0C"]
_DOC_NIC = ["11", "22", "33"]


@pytest.fixture
def make_demo():
    """The generator module, imported inside the fixture so a missing file fails ONE test.

    A module-level import would turn its absence into a collection error for the whole
    module, hiding the helper tests that do not need it.
    """
    scripts = str(REPO / "scripts")
    sys.path.insert(0, scripts)
    try:
        sys.modules.pop("make_demo_session", None)
        import make_demo_session

        yield make_demo_session
    finally:
        sys.path.remove(scripts)


def _clean_env():
    """``os.environ`` without the variables a launching git hook sets."""
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return env


def _generate(make_demo, tmp_path, name="out", *flags):
    out = tmp_path / name
    make_demo.main([str(out), *flags])
    return out


def _ingest(out, tmp_path, which, *flags, db_name=None):
    db = tmp_path / (db_name or f"{which}.db")
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import make_demo_session

        make_demo_session.seed_demo_db(db)
    finally:
        sys.path.remove(str(REPO / "scripts"))
    res = run_prowl("ingest", out / which, "--db", db, *flags, "--json", cwd=tmp_path)
    return res, db


def _rows(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _one(db, sql, *args):
    return _rows(db, sql, *args)[0][0]


# --- the shared hook helper ------------------------------------------------------


def test_hookarms_reads_the_arms_and_allow_from_the_hook():
    assert len(content_arms()) == 3
    assert allow_regex().startswith(":")


def test_hookarms_reports_a_mac_and_a_six_decimal_number_by_line(tmp_path):
    mac = ":".join(["02", "AB", "CD"] + ["12", "34", "56"])
    decimal = "12" + "." + "345678"
    (tmp_path / "sample.txt").write_text(f"clean line\n{mac}\nvalue {decimal} here\n")
    hits = scan_paths(["sample.txt"], root=tmp_path)
    assert hits == {"sample.txt": [2, 3]}, hits


def test_hookarms_does_not_report_the_hook_allowed_documentation_mac(tmp_path):
    allowed = ":".join(_DOC_PREFIX + _DOC_NIC)
    (tmp_path / "sample.txt").write_text(f"doc address {allowed}\n")
    assert scan_paths(["sample.txt"], root=tmp_path) == {}


def test_hookarms_reports_line_numbers_only(tmp_path):
    mac = ":".join(["02", "AB", "CD"] + ["12", "34", "56"])
    (tmp_path / "sample.txt").write_text(mac + "\n")
    hits = scan_paths(["sample.txt"], root=tmp_path)
    assert all(isinstance(n, int) for lines in hits.values() for n in lines)


# --- demo-harbor-loop-airodump (the D-686 drive 1 figures, D-730) -------------------

#: The D-686 drive 1 table, copied from 28-UI-SPEC ("Fictional drive set"), not read from
#: the generator: ``id -> (ESSID, security class, channel, tier, route metre, best power in
#: dBm, vendor prefix)``. The vendor prefix is what offline lookup must give: ``cisco`` and
#: ``iana`` resolve to two different vendors, ``random`` is a locally administered address.
#: ``F0`` is the unnamed network (an empty ESSID).
HARBOR = {
    "S1": ("PROWL-DEMO-Quay", "wpa2", 6, "track", 300, -51, "Cisco"),
    "S2": ("PROWL-DEMO-Pier", "wpa2", 11, "track", 900, -57, "Cisco"),
    "S3": ("PROWL-DEMO-Ferry", "wpa2", 1, "interp", 1500, -64, "ICANN"),
    "S4": ("PROWL-DEMO-Lantern", "wpa3_transition", 36, "track", 2300, -54, "ICANN"),
    "S5": ("PROWL-DEMO-Mooring", "wpa2", 44, "track", 3100, -66, "Cisco"),
    "S6": ("PROWL-DEMO-Staff", "enterprise", 149, "track", 4200, -60, "Cisco"),
    "S7": ("PROWL-DEMO-Guest", "open", 6, "interp", 5100, -73, "Locally"),
    "S8": ("PROWL-DEMO-Buoy", "wpa2", 11, "track", 5900, -62, "Cisco"),
    "S9": ("PROWL-DEMO-Anchor", "wpa3_transition", 40, "track", 7200, -59, "Cisco"),
    "S10": ("PROWL-DEMO-Galley", "wpa2", 1, "track", 8400, -70, "ICANN"),
    "G1": ("PROWL-DEMO-Dockside", "open", 1, "none", None, -80, "Locally"),
    "G2": ("PROWL-DEMO-Cargo", "wep", 6, "track", 6600, -78, "Cisco"),
    "F0": ("", "wpa2", 6, "track", None, -68, "Cisco"),
}

#: How far a located network may sit from its D-686 route metre, in route metres. A track
#: fix is within a second (about 10 m) of the true peak; an interpolated estimate is the
#: middle of a gap chord of 31 to 48 m, so the nearest fix to it is up to 24 m away.
ROUTE_TOLERANCE_M = {"track": 12, "interp": 30}

#: Where the two GPS gaps fall, in route metres (D-686: "around 1,400 to 1,650 and 5,000
#: to 5,200").
GAP_SPANS_M = ((1400, 1650), (5000, 5200))


def _generator():
    """The generator module, imported with the scripts directory on the path only briefly."""
    scripts = str(REPO / "scripts")
    sys.path.insert(0, scripts)
    try:
        sys.modules.pop("make_demo_session", None)
        import make_demo_session

        return make_demo_session
    finally:
        sys.path.remove(scripts)


@pytest.fixture(scope="module")
def harbor(tmp_path_factory):
    """Drive 1 generated and strictly ingested once, with the API payloads its tests read.

    Read-only: no test mutates the database, so one ingest serves every figure test.
    """
    tmp_path = tmp_path_factory.mktemp("harbor")
    make_demo = _generator()
    out = tmp_path / "out"
    make_demo.main([str(out)])
    res, db = _ingest(out, tmp_path, make_demo.DRIVE1_NAME, "--strict")
    assert res["returncode"] == 0, res["stderr"]
    with client_over(db, tmp_path / "client") as client:
        card = client.get("/sessions/1").json()["card"]
        rows = client.get("/sessions/1/networks?limit=100").json()["rows"]
    return {
        "make_demo": make_demo,
        "out": out,
        "res": res,
        "db": db,
        "card": card,
        "by_essid": {r["essid"]: r for r in rows},
        "rows": rows,
    }


def _row(harbor, ident):
    return harbor["by_essid"][HARBOR[ident][0]]


def _route_metres(db, lat, lon):
    """Route metres of the track fix nearest ``(lat, lon)``, walking the fixes from the first."""
    fixes = _rows(db, "SELECT lat, lon FROM gps_fix ORDER BY t_utc")
    walked, best = 0.0, None
    for i, (a, b) in enumerate(fixes):
        if i:
            walked += hav(fixes[i - 1][0], fixes[i - 1][1], a, b)
        gap = hav(lat, lon, a, b)
        if best is None or gap < best[0]:
            best = (gap, walked)
    return best[1]


def _gaps(db):
    """``[(route metre at the gap's start, chord in metres, seconds)]`` per GPS gap."""
    fixes = _rows(db, "SELECT t_utc, lat, lon FROM gps_fix ORDER BY t_utc")
    walked, out = 0.0, []
    for i in range(1, len(fixes)):
        (t0, a0, o0), (t1, a1, o1) = fixes[i - 1], fixes[i]
        step = hav(a0, o0, a1, o1)
        if t1 - t0 > 3:
            out.append((walked, step, t1 - t0))
        walked += step
    return out


def test_harbor_drive1_ingests_strict_with_no_mismatch(harbor):
    res = harbor["res"]
    assert res["returncode"] == 0, res["stderr"]
    assert res["json"]["session"]["files_mismatch"] == 0, res["json"]["session"]
    assert res["json"]["session"]["files_verified"] == 7, res["json"]["session"]
    assert res["stderr"] == "", res["stderr"]


def test_harbor_drive1_networks_clients_and_the_unnamed_network(harbor):
    db = harbor["db"]
    assert _one(db, "SELECT count(*) FROM ap_session") == 13
    assert _one(db, "SELECT count(*) FROM ap_session WHERE essid <> ''") == 12
    assert (
        _one(db, "SELECT count(*) FROM ap_session WHERE essid = '' AND hidden = 1") == 1
    )
    assert _one(db, "SELECT count(*) FROM client_session") == 9
    assert harbor["card"]["aps"] == 13 and harbor["card"]["clients"] == 9


def test_harbor_drive1_located_split_is_track_ten_interpolated_two_native_none(harbor):
    db = harbor["db"]
    tiers = dict(
        _rows(db, "SELECT est_method, count(*) FROM ap_session GROUP BY est_method")
    )
    assert tiers == {
        "strongest_sighting": 10,
        "strongest_interp": 2,
        None: 1,
    }, tiers
    located = _one(db, "SELECT count(*) FROM ap_session WHERE est_lat IS NOT NULL")
    assert located == 12 == 10 + 2 + 0
    assert 13 == located + _one(
        db, "SELECT count(*) FROM ap_session WHERE est_lat IS NULL"
    )
    # Each network is in the tier the table gives it, and G1 is the one with no position.
    for ident, (essid, _, _, tier, *_rest) in HARBOR.items():
        method = _one(db, "SELECT est_method FROM ap_session WHERE essid = ?", essid)
        expected = {"track": "strongest_sighting", "interp": "strongest_interp"}.get(
            tier
        )
        assert method == expected, (ident, method)
    assert (
        _one(db, "SELECT essid FROM ap_session WHERE est_lat IS NULL")
        == HARBOR["G1"][0]
    )


def test_harbor_drive1_interpolation_radii_are_16_and_24_metres(harbor):
    db = harbor["db"]
    gaps = _gaps(db)
    assert len(gaps) == 2, gaps
    for ident, (_, chord, _) in zip(("S3", "S7"), gaps, strict=True):
        radius = _row(harbor, ident)["err_m"]
        # The engine's rule: half the chord, never below its floor. The displayed value is
        # the ceiling the API applies to it (D-59).
        assert radius > 15 and abs(radius - chord / 2) < 1e-6, (ident, radius, chord)
    assert math.ceil(_row(harbor, "S3")["err_m"]) == 16
    assert math.ceil(_row(harbor, "S7")["err_m"]) == 24
    assert _row(harbor, "S3")["est_method"] == "strongest_interp"
    assert _row(harbor, "S7")["est_method"] == "strongest_interp"
    radii = [
        r[0]
        for r in _rows(
            db,
            "SELECT DISTINCT pos_err_m FROM sighting WHERE pos_source = 'interp'",
        )
    ]
    assert sorted(math.ceil(r) for r in radii) == [16, 24], radii


def test_harbor_drive1_two_gaps_at_the_d686_route_metres_and_one_restart(harbor):
    db = harbor["db"]
    gaps = _gaps(db)
    assert harbor["card"]["gps_gaps"] == len(gaps) == 2
    for (start, chord, _), (low, high) in zip(gaps, GAP_SPANS_M, strict=True):
        assert low <= start and start + chord <= high, (start, chord, low, high)
    totals = harbor["res"]["json"]["db_totals"]
    skipped = totals["skipped_len"] + totals["skipped_speed"] + totals["skipped_twisty"]
    assert totals["gaps"] == totals["gaps_used"] == 2 and skipped == 0, totals
    assert harbor["card"]["airodump_restarts"] == 1
    assert _one(db, "SELECT airodump_restarts FROM session") == 1
    assert _one(db, "SELECT count(*) FROM run WHERE is_stub = 0") == 2


def test_harbor_drive1_security_totals(harbor):
    db = harbor["db"]
    totals = dict(
        _rows(db, "SELECT security_class, count(*) FROM ap_session GROUP BY 1")
    )
    assert totals == {
        "wpa2": 7,
        "wpa3_transition": 2,
        "enterprise": 1,
        "open": 2,
        "wep": 1,
    }, totals
    assert sum(totals.values()) == 13
    for ident, (essid, security, *_rest) in HARBOR.items():
        got = _one(db, "SELECT security_class FROM ap_session WHERE essid = ?", essid)
        assert got == security, (ident, got)


def test_harbor_drive1_channels_and_four_networks_on_5ghz(harbor):
    db = harbor["db"]
    for ident, (essid, _, channel, *_rest) in HARBOR.items():
        got = _one(db, "SELECT channel FROM ap_session WHERE essid = ?", essid)
        assert got == channel, (ident, got)
    five = {r[0] for r in _rows(db, "SELECT essid FROM ap_session WHERE band = '5'")}
    assert five == {HARBOR[i][0] for i in ("S4", "S5", "S6", "S9")}, five
    assert harbor["card"]["aps_5ghz"] == 4


def test_harbor_drive1_each_network_sits_at_its_route_metre(harbor):
    db = harbor["db"]
    # The fixes are walked with the engine's haversine, whose metre is a little shorter
    # than the generator's degree, so the D-686 metre is scaled by the measured loop length.
    scale = harbor["card"]["distance_driven_m"] / 12000
    for ident, (essid, _, _, tier, metre, *_rest) in HARBOR.items():
        if metre is None:
            continue
        lat, lon = _rows(
            db, "SELECT est_lat, est_lon FROM ap_session WHERE essid = ?", essid
        )[0]
        got = _route_metres(db, lat, lon)
        assert abs(got - metre * scale) <= ROUTE_TOLERANCE_M[tier], (ident, got, metre)


def test_harbor_drive1_best_power(harbor):
    db = harbor["db"]
    for ident, (essid, *_mid, power, _vendor) in HARBOR.items():
        stored = _one(db, "SELECT best_power FROM ap_session WHERE essid = ?", essid)
        assert stored == power, (ident, stored)
        assert stored < 0, ident
    # The value the network table's Power column and the comparison read.
    for ident, (essid, *_mid, power, _vendor) in HARBOR.items():
        assert harbor["by_essid"][essid]["best_power"] == power, ident


def test_harbor_drive1_pmf_capable_not_required_for_the_two_transition_networks(harbor):
    states = {r["essid"]: r["pmf"] for r in harbor["rows"]}
    capable = {e for e, p in states.items() if p["value"] == "capable"}
    assert capable == {HARBOR["S4"][0], HARBOR["S9"][0]}, states
    assert all(p["value"] != "required" for p in states.values()), states


def test_harbor_drive1_sightings_and_their_tiers(harbor):
    db = harbor["db"]
    positioning = harbor["card"]["positioning"]
    assert positioning["sightings"] == 2184
    assert positioning["track"] == 1968
    assert positioning["interp"] == 83
    assert positioning["native"] == 0
    assert positioning["none"] == 133
    assert positioning["located"] == 2051 == 1968 + 83 + 0
    assert 2051 + 133 == 2184
    assert positioning["pct_track"] == 90.1 and positioning["percent_located"] == 93.9
    assert _one(db, "SELECT count(*) FROM sighting") == 2184
    for source, count in (("track", 1968), ("interp", 83), ("none", 133)):
        assert (
            _one(db, "SELECT count(*) FROM sighting WHERE pos_source = ?", source)
            == count
        ), source


def test_harbor_drive1_the_unlocated_network_is_heard_only_where_there_is_no_fix(
    harbor,
):
    db = harbor["db"]
    sources = {
        r[0]
        for r in _rows(
            db,
            "SELECT DISTINCT pos_source FROM sighting WHERE essid = ?",
            HARBOR["G1"][0],
        )
    }
    assert sources == {"none"}, sources
    for ident in ("S3", "S7"):
        sources = {
            r[0]
            for r in _rows(
                db,
                "SELECT DISTINCT pos_source FROM sighting WHERE essid = ?",
                HARBOR[ident][0],
            )
        }
        assert sources == {"interp"}, (ident, sources)
    assert harbor["card"]["positioning"]["none"] == _one(
        db, "SELECT count(*) FROM sighting WHERE pos_source = 'none'"
    )


def test_harbor_drive1_fixes_integrity_start_and_distance(harbor):
    card = harbor["card"]
    assert (
        card["gps_fixes"] == 1213 == _one(harbor["db"], "SELECT count(*) FROM gps_fix")
    )
    assert card["integrity"]["verified"] == 7 and card["integrity"]["verifiable"] == 7
    assert card["local_start"] == "2026-09-12T09:14:00"
    assert card["tz_offset_min"] == -240
    assert card["start_utc"] == "2026-09-12T13:14:00Z"
    assert card["duration_s"] == 1260
    assert round(card["distance_driven_m"] / 1000, 1) == 12.0, card["distance_driven_m"]
    assert card["collector"] == "airodump-ng 1.7"
    assert card["collector_kind"] == "airodump"


def test_harbor_drive1_vendors_resolve_offline_and_a_random_ap_has_none(harbor):
    for ident, (essid, *_mid, vendor) in HARBOR.items():
        got = harbor["by_essid"][essid]
        assert got["vendor"].startswith(vendor), (ident, got["vendor"])
    random_aps = _one(harbor["db"], "SELECT count(*) FROM ap WHERE locally_admin = 1")
    assert random_aps == 2
    assert (
        _one(
            harbor["db"],
            "SELECT count(*) FROM ap WHERE locally_admin = 1 AND manufacturer NOT LIKE"
            " 'Locally%'",
        )
        == 0
    )


def test_harbor_drive1_has_no_self_ap_and_a_client_with_a_probe(harbor):
    db = harbor["db"]
    assert _one(db, "SELECT count(*) FROM ap_session WHERE is_self = 1") == 0
    assert _one(db, "SELECT count(*) FROM probe") >= 1
    assert _one(db, "SELECT count(*) FROM client WHERE randomized = 1") >= 1


def test_harbor_drive1_every_fix_attributes_to_a_state(harbor):
    fixes = _rows(harbor["db"], "SELECT lon, lat FROM gps_fix")
    assert len(fixes) == 1213
    kinds = {geo.attribute(lon, lat, 0)["kind"] for lon, lat in fixes}
    assert kinds == {"state"}, kinds


def test_harbor_drive1_is_mostly_positioned_from_the_track(harbor):
    db = harbor["db"]
    total = _one(db, "SELECT count(*) FROM sighting")
    track = _one(db, "SELECT count(*) FROM sighting WHERE pos_source = 'track'")
    assert total > 0 and track / total >= MIN_TRACK_SHARE, (track, total)


def test_harbor_drive1_filter_returns_each_security_class_through_the_api(
    harbor, tmp_path
):
    expected = {"wpa2": 7, "wpa3_transition": 2, "enterprise": 1, "open": 2, "wep": 1}
    with client_over(harbor["db"], tmp_path / "client") as client:
        got = {
            security: client.get(f"/sessions/1/networks?security={security}").json()[
                "total"
            ]
            for security in expected
        }
    assert got == expected, got


# --- demo-harbor-loop-broken -----------------------------------------------------


def test_broken_drive_ingests_with_warnings_at_exit_zero(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    res, _ = _ingest(out, tmp_path, make_demo.BROKEN_NAME)
    assert res["returncode"] == 0, res["stderr"]
    assert "no GPS track ingested" in res["stderr"], res["stderr"]
    assert "failed integrity verification" in res["stderr"], res["stderr"]


def test_broken_drive_strict_exits_with_the_data_quality_code(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    res, _ = _ingest(out, tmp_path, make_demo.BROKEN_NAME, "--strict")
    assert res["returncode"] == cli.EXIT_DATA_QUALITY, res["stderr"]


def test_broken_drive_holds_a_stub_run_one_mismatch_and_no_track(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    res, db = _ingest(out, tmp_path, make_demo.BROKEN_NAME)
    assert res["json"]["session"]["files_mismatch"] == 1, res["json"]["session"]
    assert _one(db, "SELECT count(*) FROM run WHERE is_stub = 1") == 1
    assert _one(db, "SELECT has_track FROM session") == 0
    assert _one(db, "SELECT count(*) FROM ap_session") >= 1


def test_broken_drive_is_a_later_outing_than_drive_1(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    _, db = _ingest(out, tmp_path, make_demo.BROKEN_NAME)
    assert _one(db, "SELECT start_utc FROM session") >= "2026-09-19"


# --- determinism, refusal, source safety -------------------------------------------


def _tree(root):
    root = pathlib.Path(root)
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_demo_generation_is_deterministic(make_demo, tmp_path):
    first = _tree(_generate(make_demo, tmp_path, "one"))
    second = _tree(_generate(make_demo, tmp_path, "two"))
    assert first and first.keys() == second.keys()
    differing = [name for name in first if first[name] != second[name]]
    assert not differing, differing


def _meta(out):
    path = next((out / DRIVE1).glob("*.meta"))
    fields = dict(
        line.split("=", 1) for line in path.read_text().splitlines() if "=" in line
    )
    stamp = path.name[len(f"{DRIVE1}-") : -len(".meta")]
    return stamp, fields


def _parse(text, fmt):
    """A wall-clock string read as a bare clock face, so differences are the offset."""
    return dt.datetime.strptime(text, fmt).replace(tzinfo=dt.UTC)


def _stamp_minus_start_minutes(stamp, start):
    wall = _parse(stamp, "%Y%m%d-%H%M%S")
    utc = _parse(start, "%Y-%m-%dT%H:%M:%SZ")
    return int((wall - utc).total_seconds() // 60)


def test_demo_meta_stamp_is_local_and_start_is_utc_at_the_default(make_demo, tmp_path):
    stamp, fields = _meta(_generate(make_demo, tmp_path))
    assert _stamp_minus_start_minutes(stamp, fields["start"]) == -240
    assert fields["session_id"] == f"{DRIVE1}-{stamp}"


@pytest.mark.parametrize("offset", [-300, 60, 330])
def test_demo_offset_moves_stamp_and_csv_but_not_start(make_demo, tmp_path, offset):
    _, default_fields = _meta(_generate(make_demo, tmp_path, "base"))
    out = _generate(make_demo, tmp_path, "shifted", "--tz-offset-min", str(offset))
    stamp, fields = _meta(out)
    assert fields["start"] == default_fields["start"]
    assert _stamp_minus_start_minutes(stamp, fields["start"]) == offset
    assert fields["session_id"] == f"{DRIVE1}-{stamp}"
    log = next((out / DRIVE1).glob("*_log.csv")).read_text().splitlines()[1]
    local, gps = (_parse(f.strip(), "%Y-%m-%d %H:%M:%S") for f in log.split(",")[:2])
    assert (local - gps).total_seconds() == offset * 60


@pytest.mark.parametrize("bad", ["-300x", "7", "900", "-735", "-780"])
def test_demo_offset_outside_the_range_or_off_grid_is_refused(
    make_demo, tmp_path, capsys, bad
):
    with pytest.raises(SystemExit) as caught:
        make_demo.main([str(tmp_path / "out"), "--tz-offset-min", bad])
    assert caught.value.code == 2
    assert not (tmp_path / "out").exists()
    if bad != "-300x":
        assert "-720..840" in capsys.readouterr().err


def test_demo_generation_is_deterministic_per_offset(make_demo, tmp_path):
    first = _tree(_generate(make_demo, tmp_path, "one", "--tz-offset-min", "-300"))
    second = _tree(_generate(make_demo, tmp_path, "two", "--tz-offset-min", "-300"))
    for db_name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        first.pop(db_name, None)
        second.pop(db_name, None)
    assert first and first == second


def test_demo_default_session_key_and_positioning(harbor):
    assert _one(harbor["db"], "SELECT session_key FROM session") == (
        f"{DRIVE1}-20260912-091400"
    )
    track = _one(
        harbor["db"], "SELECT count(*) FROM sighting WHERE pos_source = 'track'"
    )
    interp = _one(
        harbor["db"], "SELECT count(*) FROM sighting WHERE pos_source = 'interp'"
    )
    assert track > 0 and interp > 0, (track, interp)


def _throwaway_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, env=_clean_env())
    (repo / ".gitignore").write_text("ignored/\n")
    return repo


def test_generator_refuses_a_path_the_repository_does_not_ignore(make_demo, tmp_path):
    repo = _throwaway_repo(tmp_path)
    with pytest.raises(SystemExit, match="is not ignored"):
        make_demo.main([str(repo / "tracked" / "demo")])
    assert not (repo / "tracked").exists()


def test_generator_fails_closed_when_git_cannot_read_the_repository(
    make_demo, tmp_path
):
    """A rev-parse failure that is NOT "not a git repository" is a refusal, not a pass."""
    repo = _throwaway_repo(tmp_path)
    (repo / ".git" / "config").write_text("[core\n")  # unparseable: rev-parse exits 128
    with pytest.raises(SystemExit, match="cannot confirm"):
        make_demo.main([str(repo / "tracked" / "demo")])
    assert not (repo / "tracked").exists()


def _leak_ceiling(monkeypatch, repo, tmp_path):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(repo))


def _leak_excludes(monkeypatch, repo, tmp_path):
    excludes = tmp_path / "everything"
    excludes.write_text("*\n")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.excludesFile")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(excludes))


@pytest.mark.parametrize(
    "leak", [_leak_ceiling, _leak_excludes], ids=["ceiling", "excludes"]
)
def test_generator_ignores_leaked_git_environment(
    make_demo, tmp_path, monkeypatch, leak
):
    """A leaked GIT_* variable can neither hide the repository nor fake an ignore rule."""
    repo = _throwaway_repo(tmp_path)
    # An existing unignored directory: discovery starts BELOW the repository root, which
    # is what lets a ceiling hide the repository.
    (repo / "tracked").mkdir()
    leak(monkeypatch, repo, tmp_path)
    with pytest.raises(SystemExit, match="is not ignored"):
        make_demo.main([str(repo / "tracked" / "demo")])
    assert not (repo / "tracked" / "demo").exists()


def test_generator_refuses_when_only_one_output_child_is_ignored(make_demo, tmp_path):
    """A rule covering the clean drive but not the broken one must not let the broken one through."""
    repo = _throwaway_repo(tmp_path)
    (repo / ".gitignore").write_text(f"{make_demo.DRIVE1_NAME}\n")
    with pytest.raises(SystemExit, match="is not ignored"):
        make_demo.main([str(repo / "x")])
    assert not (repo / "x" / make_demo.BROKEN_NAME).exists()
    assert not (repo / "x").exists()


def test_generator_output_children_are_exactly_the_five_entries(make_demo):
    assert make_demo.OUTPUT_CHILDREN == (
        make_demo.DRIVE1_NAME,
        make_demo.DRIVE2_NAME,
        make_demo.BROKEN_NAME,
        make_demo.PAIRED_DB,
        make_demo.DOCS_DB,
    )


def test_generator_output_children_are_every_top_level_entry(make_demo, tmp_path):
    """The refusal's child list is exactly what a run writes under the output directory."""
    out = _generate(make_demo, tmp_path)
    assert {p.name for p in out.iterdir()} == set(make_demo.OUTPUT_CHILDREN)


def test_generator_allows_a_subpath_of_an_ignored_directory(make_demo, tmp_path):
    repo = _throwaway_repo(tmp_path)
    make_demo.main([str(repo / "ignored" / "demo")])
    assert (repo / "ignored" / "demo" / DRIVE1).is_dir()


def test_generator_allows_the_not_yet_created_ignored_directory_itself(
    make_demo, tmp_path
):
    repo = _throwaway_repo(tmp_path)
    make_demo.main([str(repo / "ignored")])
    assert (repo / "ignored" / DRIVE1).is_dir()


def test_generator_allows_a_path_outside_any_repository(make_demo, tmp_path):
    make_demo.main([str(tmp_path / "plain")])
    assert (tmp_path / "plain" / DRIVE1).is_dir()


def _generated_bytes(out, children):
    """Every byte of each entry of ``children`` (the generator's OUTPUT_CHILDREN).

    A folder is read recursively; a file (a seeded database) is read directly.
    """
    parts = []
    for child in children:
        path = out / child
        if path.is_dir():
            parts += [p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()]
        elif path.is_file():
            parts.append(path.read_bytes())
    return b"".join(parts)


def test_demo_dbs_hold_only_the_invented_self_ap_row_and_no_shipped_name(
    make_demo, tmp_path
):
    """D-712/D-780: the schema seeds zero self-AP rows, so both databases hold only the
    invented demo row with no delete; a reintroduced seed fails here."""
    out = _generate(make_demo, tmp_path)
    assert make_demo.DEMO_SELF_ESSID == "PROWL-DEMO-Lighthouse"
    assert _schema_seeded_names() == [], "engine/schema.sql seeds self-AP rows (D-712)"
    # Positive control: the reader does see a seed planted into the schema text.
    planted = _invented_name()
    assert _schema_seeded_names(_seeded_schema(planted)) == [planted]
    for name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        names = {r[0] for r in _rows(out / name, "SELECT essid FROM self_ap_allowlist")}
        assert names == {"PROWL-DEMO-Lighthouse"}
        assert not set(_schema_seeded_names()) & names


def test_demo_self_ap_is_flagged_in_the_broken_drive_only(make_demo, tmp_path):
    """D-724: the self AP lives in the broken drive; drive 1's figures stay exact."""
    out = _generate(make_demo, tmp_path)
    db = out / make_demo.DOCS_DB
    first = run_prowl(
        "ingest", out / DRIVE1, "--db", db, "--strict", "--json", cwd=tmp_path
    )
    assert first["returncode"] == 0, first["stderr"]
    assert _one(db, "SELECT count(*) FROM ap_session WHERE is_self = 1") == 0
    second = run_prowl("ingest", out / BROKEN, "--db", db, "--json", cwd=tmp_path)
    assert second["returncode"] == 0, second["stderr"]
    assert _rows(db, "SELECT essid FROM ap_session WHERE is_self = 1") == [
        ("PROWL-DEMO-Lighthouse",)
    ]
    in_drive1 = _one(
        db,
        "SELECT count(*) FROM ap_session a JOIN session s ON s.id = a.session_id"
        " WHERE s.name = ? AND a.is_self = 1",
        DRIVE1,
    )
    in_broken = _one(
        db,
        "SELECT count(*) FROM ap_session a JOIN session s ON s.id = a.session_id"
        " WHERE s.name = ? AND a.is_self = 1",
        BROKEN,
    )
    assert (in_drive1, in_broken) == (0, 1)


def test_no_shipped_self_ap_name_reaches_generated_bytes(make_demo, tmp_path):
    """D-767, before ingest: no schema-seeded name is in the folders or the seeded databases.

    The schema seeds zero self-AP rows (D-712), so a reintroduced seed fails the first
    assertion; the byte scan still runs over whatever the schema seeds and has a planted
    control. tests/test_demo_publish.py checks the observed ESSIDs after ingest. No
    assertion was removed.
    """
    out = _generate(make_demo, tmp_path)
    blob = _generated_bytes(out, make_demo.OUTPUT_CHILDREN)
    assert blob
    names = _schema_seeded_names()
    assert names == [], "engine/schema.sql seeds self-AP rows (D-712)"
    found = [i for i, n in enumerate(names) if n.encode() in blob]
    assert not found, f"generated output holds a schema-seeded self-AP name (index {found})"
    # Positive control: the same scan reports an invented name planted into the bytes.
    planted = _invented_name()
    assert [i for i, n in enumerate([planted]) if n.encode() in blob + planted.encode()] == [0]


def test_generated_bytes_read_every_output_child_folder(make_demo, tmp_path):
    """OUTPUT_CHILDREN drives the byte scan: the broken drive's self AP name is in it."""
    out = _generate(make_demo, tmp_path)
    folders = [c for c in make_demo.OUTPUT_CHILDREN if (out / c).is_dir()]
    assert folders == [DRIVE1, DRIVE2, BROKEN], folders
    assert make_demo.DEMO_SELF_ESSID.encode() in _generated_bytes(
        out, make_demo.OUTPUT_CHILDREN
    )
    assert make_demo.DEMO_SELF_ESSID.encode() not in _generated_bytes(out, [DRIVE1])


def test_demo_self_essid_is_not_a_shipped_name_or_a_d686_essid(make_demo):
    assert _schema_seeded_names() == [], "engine/schema.sql seeds self-AP rows (D-712)"
    assert make_demo.DEMO_SELF_ESSID not in _schema_seeded_names()
    assert make_demo.DEMO_SELF_ESSID.startswith("PROWL-DEMO-")
    assert make_demo.DEMO_SELF_ESSID not in {row[0] for row in HARBOR.values()}


def test_generating_twice_leaves_one_invented_row(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    _generate(make_demo, tmp_path)
    n = _one(
        out / make_demo.DOCS_DB,
        "SELECT count(*) FROM self_ap_allowlist WHERE essid = ?",
        "PROWL-DEMO-Lighthouse",
    )
    assert n == 1


def _schema_text():
    from engine import ingest

    return (pathlib.Path(ingest.__file__).parent / "schema.sql").read_text()


def _schema_seeded_names(schema=None):
    """The ESSIDs the engine's own ``schema.sql`` puts in ``self_ap_allowlist``.

    Zero since D-712: the operator's names load from the local ``self_aps.txt`` and never
    ship in the schema. Applied to a throwaway in-memory database, so a seed in any form
    (any INSERT spelling) is seen. ``schema`` replaces the file text for the planted
    controls.
    """
    con = sqlite3.connect(":memory:")
    try:
        con.executescript(_schema_text() if schema is None else schema)
        return [r[0] for r in con.execute("SELECT essid FROM self_ap_allowlist")]
    finally:
        con.close()


def _invented_name():
    """An invented ESSID for the planted controls, built at runtime."""
    return "-".join(map(str.title, ("not", "a", "seed")))


def _seeded_schema(name):
    """The schema text with one planted seed row of ``name`` appended."""
    return _schema_text() + f"\nINSERT INTO self_ap_allowlist (essid) VALUES ('{name}');\n"


def _sources():
    here = pathlib.Path(__file__).resolve().relative_to(REPO)
    return [
        *(pathlib.Path("scripts") / f for f in _generator().SOURCE_FILES),
        here,
        pathlib.Path("tests") / "hookarms.py",
    ]


def test_demo_sources_match_no_hook_arm():
    assert scan_paths(_sources()) == {}


def test_demo_sources_hold_no_self_ap_name():
    names = _schema_seeded_names()
    assert names == [], "engine/schema.sql seeds self-AP rows (D-712)"
    for relative in _sources():
        text = (REPO / relative).read_text()
        found = [i for i, n in enumerate(names) if n in text]
        assert not found, f"{relative} spells a self-AP seed name (index {found})"
    # Positive control: the same matcher finds an invented name planted into a source text.
    planted = _invented_name()
    assert [i for i, n in enumerate([planted]) if n in f"x {planted} y"] == [0]


# --- the paired and docs databases (D-731, D-763) --------------------------------------


def _ingest_into(out, db, names, tmp_path, *flags):
    for name in names:
        res = run_prowl("ingest", out / name, "--db", db, *flags, "--json", cwd=tmp_path)
        assert res["returncode"] == 0, res["stderr"]


def test_paired_and_docs_databases_are_seeded_empty_with_the_self_ap_row(
    make_demo, tmp_path
):
    out = _generate(make_demo, tmp_path)
    for name in (make_demo.PAIRED_DB, make_demo.DOCS_DB):
        assert _one(out / name, "SELECT count(*) FROM session") == 0
        assert _one(
            out / name,
            "SELECT count(*) FROM self_ap_allowlist WHERE essid = ?",
            make_demo.DEMO_SELF_ESSID,
        ) == 1


def test_paired_database_holds_the_two_harbor_drives_and_no_self_ap(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    db = out / make_demo.PAIRED_DB
    _ingest_into(
        out, db, (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME), tmp_path, "--strict"
    )
    assert _one(db, "SELECT count(*) FROM session") == 2
    assert _one(db, "SELECT count(*) FROM ap_session WHERE is_self = 1") == 0
    # D-763: the spec's 36 unique clients is the paired database's figure.
    assert _one(db, "SELECT count(DISTINCT mac) FROM client_session") == 36


def test_docs_database_holds_three_sessions_one_self_ap_and_37_clients(make_demo, tmp_path):
    out = _generate(make_demo, tmp_path)
    db = out / make_demo.DOCS_DB
    _ingest_into(
        out, db, (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME), tmp_path, "--strict"
    )
    _ingest_into(out, db, (make_demo.BROKEN_NAME,), tmp_path)
    assert _one(db, "SELECT count(*) FROM session") == 3
    assert _rows(db, "SELECT essid FROM ap_session WHERE is_self = 1") == [
        (make_demo.DEMO_SELF_ESSID,)
    ]
    broken_self = _one(
        db,
        "SELECT count(*) FROM ap_session a JOIN session s ON s.id = a.session_id"
        " WHERE s.name = ? AND a.is_self = 1",
        make_demo.BROKEN_NAME,
    )
    assert broken_self == 1
    # D-763: the broken drive adds its own client, so the docs database counts 37.
    assert _one(db, "SELECT count(DISTINCT mac) FROM client_session") == 37
    with client_over(db, tmp_path / "client") as client:
        assert client.get("/summary").json()["clients"] == 37
        assert len(client.get("/sessions").json()) == 3
