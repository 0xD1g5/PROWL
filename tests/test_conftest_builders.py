"""One committed row per Phase 04 fixture builder, asserting what it promises.

Every builder this phase adds to ``tests/conftest.py`` exists because the ref-drive
capture CANNOT supply the property its consumers need: a second session (D-68),
two sessions whose interpolated radii DIFFER (D-78), an ambiguous or orphaned
error-radius candidate set (D-59, D-78), and an ESSID pair differing only by
non-ASCII case (D-76). A builder that silently lost its property would not fail
-- it would hand back a database that merely resembles the fixture it was built
to escape, and every test over it would pass vacuously. That is precisely the
fixture-dependence shape Phase 02 was burned by six times.

So each builder asserts its own property internally, and each row below asserts
it again from the outside, over a database the row built itself. The two are
not redundant: the internal assertion protects every consumer, and the row here
is what turns a silently-degraded builder into a RED test rather than a suite
that quietly stops measuring anything.

Anti-vacuity discipline throughout: the candidate SET is asserted NON-EMPTY
before any property is asserted over its members, so an empty set can never
satisfy a claim by having nothing to contradict it.
"""

import builtins
import inspect
import itertools
import json
import os
import pathlib
import re
import sqlite3

import pytest
from conftest import (
    CASED_ESSIDS,
    GOOD_INTERP_ERR_M,
    INVENTED_SELF_AP,
    LARGE_AP_COUNT,
    LARGE_NAME,
    LARGE_STAMP,
    LARGE_STATION_COUNT,
    PERTURBED_GAP_S,
    SECOND_SESSION_STAMP,
    SYNTH_APS,
    SYNTH_CAP_BYTES,
    SYNTH_FIXES,
    SYNTH_PROBE,
    SYNTH_STAMP,
    SYNTH_STATIONS,
    SYNTH_STUB_BYTES,
    SYNTHETIC_BSSIDS,
    bssids_with_differing_interp_radius,
    build_cased_ssid_db,
    build_degenerate_estimate_db,
    build_invented_large_folder,
    build_mixed_estimate_db,
    build_perturbed_two_session_db,
    build_shared_bssid_two_session_db,
    build_synthetic_folder,
    build_three_drive_compare_db,
    build_two_drive_compare_db,
    build_two_session_db,
    interp_radius_by_session,
    plant_many_downgrades,
    plant_security_directions,
    synthetic_bssid,
    write_invented_self_aps,
)

import engine

#: The error-radius candidate set, spelled out once: the ``interp`` sightings of
#: THIS AP, in THIS session, at EXACTLY the coordinates the engine copied into
#: ``ap_session``. Counting DISTINCT values rather than rows is D-77's shape --
#: the join is many-rows-but-one-value on real data.
CANDIDATE_RADII = """
    SELECT count(DISTINCT s.pos_err_m)
      FROM ap_session a JOIN sighting s
        ON s.session_id = a.session_id AND s.mac = a.bssid
       AND s.kind = 'ap' AND s.pos_source = 'interp'
       AND s.lat = a.est_lat AND s.lon = a.est_lon
     WHERE a.est_method = 'strongest_interp'
"""


def _counts(db, sql, params=()):
    """Run ``sql`` against ``db`` on a short-lived connection and return one row."""
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchone()
    finally:
        con.close()


def test_the_shared_bssid_builder_gives_one_bssid_two_sessions(tmp_path):
    """``build_shared_bssid_two_session_db`` yields a genuine SECOND session.

    Calls the builder with this test's OWN ``tmp_path`` rather than taking the
    module-scoped fixture, per the builder-vs-fixture rule ``conftest.py``
    applies throughout: this row is about the BUILDER, so it must exercise the
    build, not read a database some earlier module already made.
    """
    db = build_shared_bssid_two_session_db(tmp_path)

    sessions = _counts(db, "SELECT count(*) FROM session")[0]
    assert sessions == 2, (
        f"{db} holds {sessions} sessions, not 2: D-68's per-session observations"
        " array cannot be exercised against a single-session database"
    )

    shared = _counts(
        db,
        "SELECT count(*) FROM (SELECT bssid FROM ap_session"
        " GROUP BY bssid HAVING count(DISTINCT session_id) = 2)",
    )[0]
    # Non-emptiness FIRST: a zero here would make the equality below a claim
    # about nothing, which is the vacuity this file exists to prevent.
    assert shared > 0, (
        "no BSSID carries two ap_session rows, so there is nothing for a"
        " cross-session test to observe"
    )
    assert shared == 2604, f"{shared} BSSIDs carry two ap_session rows, expected 2604"

    # D-712 on invented data: each session marks the invented self radios.
    selfs = _counts(
        db,
        "SELECT count(DISTINCT session_id), count(*) FROM ap_session WHERE is_self = 1",
    )
    assert selfs[0] == 2 and selfs[1] >= 2, f"is_self rows by session: {selfs}"


def test_the_perturbed_builder_gives_two_sessions_with_different_interp_radii(tmp_path):
    """``build_perturbed_two_session_db`` makes a dropped ``session_id`` catchable.

    Research measured that the byte-duplicate two-session database cannot: the
    error-radius join run WITHOUT its ``session_id`` filter returns 106 rows
    with zero ambiguity there, indistinguishable from the correctly scoped
    form, so a mutation deleting ``AND session_id = ?`` survives it. This row
    asserts the perturbed database does not have that defect -- at least one
    shared BSSID's interpolated radius genuinely differs per session, which is
    the only thing that makes the mutation observable.
    """
    db = build_perturbed_two_session_db(tmp_path)

    sessions = _counts(db, "SELECT count(*) FROM session")[0]
    assert sessions == 2, f"{db} holds {sessions} sessions, not 2"
    self_sessions = _counts(
        db, "SELECT count(DISTINCT session_id) FROM ap_session WHERE is_self = 1"
    )[0]
    assert self_sessions == 2, "each perturbed session must carry the invented self radios"

    differing = bssids_with_differing_interp_radius(db)
    # Non-emptiness FIRST, before anything is asserted over a member: an empty
    # set would make the inequality below a claim about nothing.
    assert differing, (
        "no shared BSSID has a DIFFERENT interpolated error radius per session,"
        " so this database cannot catch a dropped session_id in the err_m join"
    )

    bssid = min(differing)
    per_session = interp_radius_by_session(db)[bssid]
    first_key, second_key = sorted(per_session)
    assert per_session[first_key] != per_session[second_key], (
        f"{bssid} reports the same interpolated radius in sessions"
        f" {first_key} and {second_key}: {per_session[first_key]}"
    )


def test_the_ambiguous_estimate_db_has_two_distinct_radii_at_one_coordinate(tmp_path):
    """The ``"ambiguous"`` variant really offers two radii for one placement.

    D-59 left the radius mechanism to planning under two hard constraints, one
    of which is that it must never misattribute a radius to a sighting other
    than the one that placed the AP. ref-drive shows 0 ambiguous APs across 53
    interp placements, so the refusal arm D-78 requires is unreachable there.
    This database makes it reachable -- and if it ever stopped offering two
    distinct values, the refusal test over it would pass without the refusal
    ever having been provoked.
    """
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")

    distinct = _counts(db, CANDIDATE_RADII)[0]
    assert distinct == 2, (
        f"the ambiguous database offers {distinct} distinct pos_err_m values at"
        " the estimate coordinate, expected exactly 2"
    )


def test_the_orphan_estimate_db_has_no_interp_sighting_at_the_estimate(tmp_path):
    """The ``"orphan"`` variant is interp-placed with an EMPTY candidate set.

    RESEARCH Pitfall 3's tripwire: the coordinate join is exact only because
    ``est_lat``/``est_lon`` are bit-for-bit copies of a ``sighting``'s
    coordinates, so rounding either one -- the payload-trimming instinct D-74
    measured and rejected -- makes the join match nothing and silently strips
    every interp AP of its radius. Both halves are asserted together: the AP IS
    ``strongest_interp`` (so a null radius cannot be explained away as
    track-placed, which is what D-61 makes null mean) and its candidate set is
    nonetheless empty.
    """
    db = build_degenerate_estimate_db(tmp_path, "orphan")

    interp_aps = _counts(
        db, "SELECT count(*) FROM ap_session WHERE est_method = 'strongest_interp'"
    )[0]
    assert interp_aps == 1, (
        f"{db} holds {interp_aps} strongest_interp APs, expected 1: without one"
        " there is no AP whose empty candidate set means anything"
    )

    distinct = _counts(db, CANDIDATE_RADII)[0]
    assert distinct == 0, (
        f"the orphan database offers {distinct} distinct pos_err_m values at the"
        " estimate coordinate, expected 0"
    )

    # The decoy is what gives the row teeth: interp sightings of this AP DO
    # exist, just not at the estimate. Drop the coordinate equality from the
    # join and the count above stops being 0.
    decoys = _counts(
        db, "SELECT count(*) FROM sighting WHERE pos_source = 'interp'"
    )[0]
    assert decoys > 0, (
        "the orphan database holds no interp sighting at all, so its empty"
        " candidate set would also be empty for a join with no coordinate test"
    )


def test_the_mixed_estimate_db_has_one_good_and_one_ambiguous_interp_ap(tmp_path):
    """D-219: one good interpolated AP beside one ambiguous one, and no track.

    The good AP is what the survival test proves is not taken down by its
    neighbour, so its candidate set must be exactly one value (the engine-shaped
    radius) and the other's exactly two. No gps_fix row is seeded, so the route's
    bounds arm cannot refuse the synthetic positions.
    """
    db = build_mixed_estimate_db(tmp_path)

    interp_aps = _counts(
        db, "SELECT count(*) FROM ap_session WHERE est_method = 'strongest_interp'"
    )[0]
    total = _counts(db, "SELECT count(*) FROM ap_session")[0]
    assert (interp_aps, total) == (2, 2), (
        f"the mixed database holds {interp_aps} strongest_interp APs of {total},"
        " expected 2 of 2"
    )

    per_ap = CANDIDATE_RADII + " AND a.bssid = ?"
    good = _counts(db, per_ap, (SYNTHETIC_BSSIDS[1],))[0]
    ambiguous = _counts(db, per_ap, (SYNTHETIC_BSSIDS[0],))[0]
    assert good == 1, f"the good AP offers {good} distinct radii, expected exactly 1"
    assert ambiguous == 2, (
        f"the ambiguous AP offers {ambiguous} distinct radii, expected exactly 2"
    )

    value = _counts(
        db,
        "SELECT s.pos_err_m FROM ap_session a JOIN sighting s"
        " ON s.session_id = a.session_id AND s.mac = a.bssid AND s.kind = 'ap'"
        " AND s.pos_source = 'interp' AND s.lat = a.est_lat AND s.lon = a.est_lon"
        " WHERE a.bssid = ?",
        (SYNTHETIC_BSSIDS[1],),
    )[0]
    assert value == GOOD_INTERP_ERR_M == 466.5, (
        f"the good AP's radius is {value}, expected exactly 466.5"
    )

    fixes = _counts(db, "SELECT count(*) FROM gps_fix")[0]
    assert fixes == 0, f"the mixed database holds {fixes} gps_fix rows, expected 0"


def test_the_cased_ssid_db_holds_two_essids_differing_only_by_non_ascii_case(tmp_path):
    """SQLite's ``LIKE`` finds fewer of the accented pair than ``casefold`` does.

    The contrast IS the fixture's purpose. Measured: SQLite folds case for ASCII
    only, so ``'CAFÉ' LIKE '%é%'`` returns 0 rows -- an accented SSID silently
    fails to match its own name. Python's ``str.casefold`` is Unicode-correct
    and finds both members of the pair. Asserting ``LIKE < casefold`` rather
    than pinning either number states the defect D-76 exists to close without
    baking in a particular SQLite build's behaviour.

    Per D-58 the SSIDs are read back out of the database rather than compared to
    literals typed here a second time; ``CASED_ESSIDS`` is the single place they
    are written down, beside the builder that inserts them.
    """
    db = build_cased_ssid_db(tmp_path)

    con = sqlite3.connect(db)
    try:
        stored = [r[0] for r in con.execute("SELECT essid FROM ap_session")]
        needle = min(CASED_ESSIDS, key=len).casefold()[-1]  # the accented letter
        like_rows = con.execute(
            "SELECT count(*) FROM ap_session WHERE essid LIKE '%' || ? || '%'",
            (needle,),
        ).fetchone()[0]
    finally:
        con.close()

    assert sorted(stored) == sorted(CASED_ESSIDS), (
        f"{db} stored {sorted(stored)!r}, expected {sorted(CASED_ESSIDS)!r}"
    )

    casefold_rows = sum(1 for essid in stored if needle in essid.casefold())
    assert casefold_rows == 2, (
        f"casefold matching finds {casefold_rows} of the three ESSIDs for"
        f" {needle!r}, expected the cased pair and not the ASCII near-miss"
    )
    assert like_rows < casefold_rows, (
        f"SQLite LIKE found {like_rows} rows and casefold found {casefold_rows}:"
        " LIKE is folding non-ASCII case here, so this database no longer"
        " demonstrates the silent-wrong-answer bug D-76 exists to close"
    )


# --- Phase 18: the planted compare fixture (plan 18-04) -----------------------
#
# Every row reads the module fixture READ-ONLY. The geometry rows use the builder's own
# planted-distance helpers; the independent naive oracle lives with the endpoint tests.

_RADIUS_M = 150.0
_MARGIN_M = 2.0


def _rows(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _fixes(db, sid):
    return [
        tuple(r)
        for r in _rows(
            db, "SELECT t_utc, lat, lon FROM gps_fix WHERE session_id = ? ORDER BY t_utc", (sid,)
        )
    ]


def _d1_estimates(db, sid, bssids):
    return {
        b: (la, lo)
        for b, la, lo in _rows(
            db, "SELECT bssid, est_lat, est_lon FROM ap_session WHERE session_id = ?", (sid,)
        )
        if b in bssids
    }


def test_compare_planted_shape(compare_planted_db):
    """The builder returns its manifest and every planted verdict is a distinct, live AP."""
    db, manifest = compare_planted_db
    planted = manifest["planted"]
    assert set(planted) == {
        "gone",
        "changed",
        "new",
        "first_observed",
        "new_randomized",
        "first_observed_randomized",
        "position_uncertain",
        "band_unknown",
        "no_position",
        "ambiguous",
        "varies_channel",
    }
    values = list(planted.values())
    assert len(set(values)) == len(values) == 11
    excluded = (
        manifest["window"]["removed"]
        | manifest["truncation"]["removed"]
        | manifest["d3"]["aps"]
        | manifest["wep"]
    )
    assert excluded, "the exclusion sets are empty, so the disjointness claim below is vacuous"
    assert not excluded & set(values)

    ids = manifest["ids"]

    def present(sid, bssid):
        return bool(
            _rows(
                db,
                "SELECT 1 FROM ap_session WHERE session_id = ? AND bssid = ?",
                (sid, bssid),
            )
        )

    for name in ("gone", "position_uncertain", "band_unknown", "no_position"):
        assert present(ids["d1"], planted[name]) and not present(ids["d2"], planted[name]), name
    for name in ("new", "new_randomized", "first_observed", "first_observed_randomized"):
        assert present(ids["d2"], planted[name]) and not present(ids["d1"], planted[name]), name
    for name in ("changed", "ambiguous", "varies_channel"):
        assert present(ids["d1"], planted[name]) and present(ids["d2"], planted[name]), name


def test_compare_planted_no_position_is_real(compare_planted_db):
    """The no_position plant is a real, unpositioned, drive-1-only AP, never a placeholder."""
    from backend.queries import PLACEHOLDER_BSSIDS

    db, manifest = compare_planted_db
    bssid = manifest["planted"]["no_position"]
    ids = manifest["ids"]
    assert bssid not in PLACEHOLDER_BSSIDS
    assert _rows(db, "SELECT locally_admin FROM ap WHERE bssid = ?", (bssid,)) == [(0,)]
    assert _rows(
        db,
        "SELECT est_lat, est_lon FROM ap_session WHERE session_id = ? AND bssid = ?",
        (ids["d1"], bssid),
    ) == [(None, None)]
    for table, col in (("ap_session", "bssid"), ("sighting", "mac")):
        assert not _rows(
            db,
            f"SELECT 1 FROM {table} WHERE session_id = ? AND {col} = ?",
            (ids["d2"], bssid),
        )


def test_compare_planted_randomized_flags(compare_planted_db):
    """Only the randomized plantings and the WEP trio carry ``ap.locally_admin = 1``."""
    db, manifest = compare_planted_db
    flags = dict(_rows(db, "SELECT bssid, locally_admin FROM ap"))
    randomized = {"new_randomized", "first_observed_randomized"}
    for name, bssid in manifest["planted"].items():
        assert flags[bssid] == (1 if name in randomized else 0), name
    assert len(manifest["wep"]) == 3
    assert {flags[b] for b in manifest["wep"]} == {1}


def test_compare_planted_proof_ready(compare_planted_db):
    """Every drive-2 and drive-3 track-placed estimate sits on a fix of its own session."""
    db, manifest = compare_planted_db
    for key in ("d2", "d3"):
        sid = manifest["ids"][key]
        placed = _rows(
            db,
            "SELECT count(*) FROM ap_session WHERE session_id = ?"
            " AND est_method = 'strongest_sighting'",
            (sid,),
        )[0][0]
        orphans = _rows(
            db,
            "SELECT count(*) FROM ap_session a WHERE a.session_id = ?"
            " AND a.est_method = 'strongest_sighting' AND NOT EXISTS (SELECT 1 FROM gps_fix g"
            " WHERE g.session_id = a.session_id AND g.lat = a.est_lat AND g.lon = a.est_lon)",
            (sid,),
        )[0][0]
        assert placed > 0, key
        assert orphans == 0, f"{key}: {orphans} track-placed estimates are off its own track"


def test_compare_planted_ambiguous(compare_planted_db):
    """The ambiguous AP offers two radii at one coordinate in drive 2 and one in drive 1."""
    db, manifest = compare_planted_db
    sql = (
        "SELECT count(DISTINCT s.pos_err_m) FROM ap_session a JOIN sighting s"
        " ON s.session_id = a.session_id AND s.mac = a.bssid AND s.pos_source = 'interp'"
        " AND s.lat = a.est_lat AND s.lon = a.est_lon WHERE a.session_id = ? AND a.bssid = ?"
    )
    bssid = manifest["planted"]["ambiguous"]
    assert _rows(db, sql, (manifest["ids"]["d2"], bssid))[0][0] == 2
    assert _rows(db, sql, (manifest["ids"]["d1"], bssid))[0][0] == 1


def test_compare_planted_window_candidates(compare_planted_db):
    """Anti-vacuity: each window candidate set is non-empty and clear of the radius margin."""
    from conftest import _planted_min_dist, _planted_split

    db, manifest = compare_planted_db
    ids, window = manifest["ids"], manifest["window"]
    split2 = _planted_split(_fixes(db, ids["d2"]))
    d3_fixes = _fixes(db, ids["d3"])
    split3 = _planted_split(d3_fixes)
    d3_coords = {(la, lo) for _t, la, lo in d3_fixes}
    removed = window["removed"]
    assert removed
    est = _d1_estimates(db, ids["d1"], removed | manifest["truncation"]["removed"])
    bands = dict(_rows(db, "SELECT bssid, band FROM ap_session WHERE session_id = ?", (ids["d1"],)))
    d3_aps = {r[0] for r in _rows(db, "SELECT bssid FROM ap_session WHERE session_id = ?", (ids["d3"],))}

    for name in ("edge_gone", "track_gap", "band_not_captured", "pair_kept"):
        assert window[name], f"window[{name!r}] is empty"
        assert window[name] <= removed, name

    def dist(split, bssid):
        la, lo = est[bssid]
        return _planted_min_dist(split[0], la, lo), _planted_min_dist(split[1], la, lo)

    for b in window["edge_gone"]:
        assert dist(split2, b)[0] <= _RADIUS_M - _MARGIN_M, "edge_gone"
    for b in window["track_gap"]:
        dd, dh = dist(split2, b)
        assert dd > _RADIUS_M + _MARGIN_M and dh <= _RADIUS_M - _MARGIN_M, "track_gap"
    for b in window["band_not_captured"]:
        assert bands[b] == "5" and est[b] in d3_coords and b not in d3_aps, "band_not_captured"
    for b in window["pair_kept"]:
        assert dist(split2, b)[0] > _RADIUS_M + _MARGIN_M, "pair_kept d2"
        assert dist(split3, b)[0] > _RADIUS_M + _MARGIN_M, "pair_kept d3"
    for b in removed | manifest["truncation"]["removed"]:
        dd, dh = dist(split3, b)
        assert abs(dd - _RADIUS_M) > _MARGIN_M, b[:2]
        if dd > _RADIUS_M:
            assert abs(dh - _RADIUS_M) > _MARGIN_M, b[:2]


def test_compare_planted_truncation_candidate(compare_planted_db):
    """At least one truncation-removed AP is beyond R_max + 50 m of every remaining fix."""
    from conftest import _planted_near

    db, manifest = compare_planted_db
    removed = manifest["truncation"]["removed"]
    assert removed
    remaining = _fixes(db, manifest["ids"]["d2"])
    est = _d1_estimates(db, manifest["ids"]["d1"], removed)
    far = [b for b, (la, lo) in est.items() if not _planted_near(remaining, la, lo, 350.0)]
    assert far, "no truncation-removed AP is out of radius at the largest radius"
    assert manifest["truncation"]["t_end"] < manifest["window"]["t0"]


def test_compare_planted_meta_stamps(compare_planted_db):
    """Drive 2 and 3 meta stamps equal their start_utc shifted by the stored -240 minutes."""
    import datetime
    import re

    db, manifest = compare_planted_db
    for key in ("d2", "d3"):
        sid = manifest["ids"][key]
        name = _rows(
            db, "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'meta'", (sid,)
        )[0][0]
        start, tz = _rows(
            db, "SELECT start_utc, tz_offset_min FROM session WHERE id = ?", (sid,)
        )[0]
        assert tz == -240
        parsed = datetime.datetime.fromisoformat(start)
        local = parsed + datetime.timedelta(minutes=tz)
        stamp = re.search(r"(\d{8}-\d{6})\.meta$", name).group(1)
        assert stamp == local.strftime("%Y%m%d-%H%M%S"), key


# --- the invented synthetic collector folder (D-783, plan 30-15) -------------------

#: A MAC-shaped token in a text file.
_MAC_SHAPE = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")

#: The on-disk names, with ``{s}`` standing for the stamp.
_SYNTH_ON_DISK = sorted(
    [
        "synth-01.cap", "synth-01.csv", "synth-01_log.csv", "synth-01_kismet.netxml",
        "synth-02.cap", "synth-02.csv", "synth-02_log.csv",
        "synth-{s}.gpsjson", "synth-{s}.meta", "synth-{s}.sha256",
    ]
)  # fmt: skip


def _csv_bssids(path):
    """The AP-table BSSIDs of an airodump CSV, upper-cased."""
    ap_part = path.read_text().split("Station MAC", 1)[0]
    return {m.group(0).upper() for m in _MAC_SHAPE.finditer(ap_part)}


def test_synthetic_folder_has_the_collector_layout(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    names = sorted(p.name for p in folder.iterdir())
    assert names == sorted(n.format(s=SYNTH_STAMP) for n in _SYNTH_ON_DISK)

    # Run -01 is a real increment with a valid pcap global header; -02 is a stub.
    cap01 = (folder / "synth-01.cap").read_bytes()
    assert len(cap01) == SYNTH_CAP_BYTES == 4096
    assert cap01[:4] == bytes.fromhex("d4c3b2a1")
    assert int.from_bytes(cap01[20:24], "little") == 105
    assert (folder / "synth-02.cap").stat().st_size == SYNTH_STUB_BYTES == 10
    assert SYNTH_STUB_BYTES < engine.ingest.CAP_STUB_BYTES <= SYNTH_CAP_BYTES

    # -02.csv holds a BSSID absent from -01.csv.
    only_02 = _csv_bssids(folder / "synth-02.csv") - _csv_bssids(folder / "synth-01.csv")
    assert only_02 == {SYNTH_APS["stub_only"][0]}

    # 20 TPV lines that dedupe to 10 fixes.
    tpv = [
        json.loads(line)
        for line in (folder / f"synth-{SYNTH_STAMP}.gpsjson").read_text().splitlines()
        if '"TPV"' in line
    ]
    assert len(tpv) == 2 * SYNTH_FIXES == 20
    assert len({t["time"] for t in tpv}) == SYNTH_FIXES == 10
    assert all(t["mode"] == 3 for t in tpv)


def test_synthetic_manifest_lists_dot_variants_and_every_hash_verifies(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    lines = (folder / f"synth-{SYNTH_STAMP}.sha256").read_text().splitlines()
    listed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    assert "synth-01.kismet.netxml" in listed and "synth-01.log.csv" in listed
    assert "synth-02.log.csv" in listed
    assert not any(n.endswith(("_kismet.netxml", "_log.csv")) for n in listed)
    assert f"synth-{SYNTH_STAMP}.sha256" not in listed
    assert len(listed) == 9
    for name, digest in listed.items():
        on_disk = name.replace(".kismet.netxml", "_kismet.netxml").replace(".log.csv", "_log.csv")
        assert engine.ingest.sha256(folder / on_disk) == digest, name


def test_synthetic_folder_carries_only_invented_addresses(tmp_path):
    """Every MAC-shaped value is ``synthetic_bssid``-derived (documentation prefix,
    LA bit set or not) or ALLOW-listed; the capture's raw address bytes too."""
    folder = build_synthetic_folder(tmp_path / "synth")
    prefix = synthetic_bssid(0)[2:-2]
    seen = 0
    for path in folder.iterdir():
        if path.suffix == ".cap":
            continue
        for m in _MAC_SHAPE.finditer(path.read_text(errors="replace")):
            seen += 1
            value = m.group(0).upper()
            assert value[2:-2] == prefix and value[:2] in ("00", "02"), (path.name, m.start())
    assert seen > 0, "the census read no address at all"
    cap = (folder / "synth-01.cap").read_bytes()
    invented = {bytes.fromhex(v[0].replace(":", "")) for v in SYNTH_APS.values()}
    assert any(addr in cap for addr in invented)
    assert bytes.fromhex(prefix.replace(":", "")) in cap
    assert set(SYNTHETIC_BSSIDS) & {v[0] for v in SYNTH_APS.values()} == set()


def test_synthetic_builder_opens_nothing_under_the_capture_folder(tmp_path, monkeypatch):
    """Every open stays under ``tmp_path``, and the builder source names no capture path."""
    from test_real_split_census import fixtures_reads

    opened = []
    real_open = builtins.open
    real_path_open = pathlib.Path.open

    def recording_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def recording_path_open(self, *args, **kwargs):
        opened.append(str(self))
        return real_path_open(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", recording_open)
    monkeypatch.setattr(pathlib.Path, "open", recording_path_open)
    build_synthetic_folder(tmp_path / "synth")
    monkeypatch.undo()
    assert opened, "the recorder saw no open at all"
    # Every file the builder opened is one it wrote under tmp_path; nothing else.
    inside = pathlib.Path(tmp_path).resolve()
    outside = [p for p in opened if not pathlib.Path(p).resolve().is_relative_to(inside)]
    assert outside == [], f"{len(outside)} opens outside tmp_path"

    import conftest

    names = [
        n for n, v in vars(conftest).items()
        if inspect.isfunction(v) and (n == "build_synthetic_folder" or n.startswith("_synth"))
    ]
    assert len(names) > 5
    source = "\n\n".join(inspect.getsource(getattr(conftest, n)) for n in names)
    assert fixtures_reads({"tests/conftest.py": source}) == []
    assert "FIXTURES" not in source and "fixtures/" not in source


def test_synthetic_folder_rows_keep_their_roles(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = str(tmp_path / "roles.db")
    stats = engine.ingest_session(db, str(folder), "synth")
    con = sqlite3.connect(db)
    try:
        aps = {
            r[0]: r[1:]
            for r in con.execute(
                "SELECT a.bssid, a.locally_admin, a.manufacturer, s.security_class,"
                " s.channel, s.hidden FROM ap a JOIN ap_session s USING (bssid)"
            )
        }
        clients = dict(con.execute("SELECT mac, assoc_bssid FROM client_session"))
        probes = con.execute("SELECT mac, essid FROM probe").fetchall()
        runs = con.execute("SELECT run_key, is_stub FROM run ORDER BY run_key").fetchall()
    finally:
        con.close()
    la, vendor, no_channel, stub_only = (
        SYNTH_APS[k][0] for k in ("la_wpa3t", "vendor_wpa2", "no_channel", "stub_only")
    )
    assert set(aps) == {la, vendor, no_channel}, "the stub run's AP must stay unread"
    assert stub_only not in aps
    assert aps[la][0] == 1 and aps[la][1].startswith("Locally") and aps[la][2] == "wpa3_transition"
    assert aps[vendor][0] == 0 and "Cisco" in aps[vendor][1] and aps[vendor][2] == "wpa2"
    assert aps[no_channel][3] is None, "channel -1 must be stored NULL"
    assert aps[no_channel][4] == 1
    stations = [s[0] for s in SYNTH_STATIONS]
    assert clients == {stations[0]: la, stations[1]: None}
    assert len(probes) == 1 and probes[0][1] == SYNTH_PROBE
    assert runs == [("synth-01", 0), ("synth-02", 1)]
    assert (stats["sightings"], stats["positioned_track"], stats["gps_fixes"]) == (5, 5, 10)
    assert stats["files"] == 10 and stats["files_verified"] == 9


def test_write_invented_self_aps_writes_one_name(tmp_path):
    path = write_invented_self_aps(tmp_path)
    assert path.parent == tmp_path
    assert path.read_text(encoding="utf-8").splitlines() == [INVENTED_SELF_AP]
    assert not INVENTED_SELF_AP.startswith("PROWL-DEMO")


# --- the invented large session and the two-session family (D-783, plan 30-16) ------


def _parse_stamp(stamp):
    """A collector ``YYYYMMDD-HHMMSS`` stamp as a datetime (read at a zero offset)."""
    import datetime

    return datetime.datetime.strptime(stamp + "+0000", "%Y%m%d-%H%M%S%z")


def test_invented_large_folder_has_the_collector_layout(tmp_path):
    import datetime

    from engine.interpolate import MAX_GAP_S

    folder = build_invented_large_folder(tmp_path / "large")
    names = sorted(p.name for p in folder.iterdir())
    assert names == sorted(
        n.replace("synth-", f"{LARGE_NAME}-").format(s=LARGE_STAMP) for n in _SYNTH_ON_DISK
    )

    cap01 = (folder / f"{LARGE_NAME}-01.cap").read_bytes()
    assert cap01[:4] == bytes.fromhex("d4c3b2a1")
    assert int.from_bytes(cap01[20:24], "little") == 105
    assert len(cap01) > engine.ingest.CAP_STUB_BYTES
    assert (folder / f"{LARGE_NAME}-02.cap").stat().st_size < engine.ingest.CAP_STUB_BYTES
    only_02 = _csv_bssids(folder / f"{LARGE_NAME}-02.csv") - _csv_bssids(
        folder / f"{LARGE_NAME}-01.csv"
    )
    assert len(only_02) == 1, "the stub run must carry an AP -01 does not"

    lines = (folder / f"{LARGE_NAME}-{LARGE_STAMP}.sha256").read_text().splitlines()
    listed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    assert len(listed) == 9 and f"{LARGE_NAME}-01.log.csv" in listed
    assert not any(n.endswith(("_kismet.netxml", "_log.csv")) for n in listed)
    for name, digest in listed.items():
        on_disk = name.replace(".kismet.netxml", "_kismet.netxml").replace(".log.csv", "_log.csv")
        assert engine.ingest.sha256(folder / on_disk) == digest, name

    tpv = [
        json.loads(line)
        for line in (folder / f"{LARGE_NAME}-{LARGE_STAMP}.gpsjson").read_text().splitlines()
        if '"TPV"' in line
    ]
    epochs = sorted({datetime.datetime.fromisoformat(t["time"]).timestamp() for t in tpv})
    assert len(tpv) > len(epochs) > 1000, "most epochs are written twice"
    gaps = [b - a for a, b in itertools.pairwise(epochs) if b - a > 3]
    assert gaps.count(PERTURBED_GAP_S) == 1, "the perturbation needs exactly one target gap"
    assert any(g > MAX_GAP_S for g in gaps), "no gap too long to interpolate"

    # AP rows: the invented ones, the small folder's three, and the placeholder.
    assert len(_csv_bssids(folder / f"{LARGE_NAME}-01.csv")) == LARGE_AP_COUNT + 4


def test_invented_large_folder_carries_only_invented_values(tmp_path):
    """Every MAC-shaped value is ``synthetic_bssid``-family (LA bit set or not) or the
    all-zero placeholder; every ESSID is ``Invent``-prefixed, hidden or the invented
    self-AP name; the stamps are invented and distinct."""
    import datetime

    folder = build_invented_large_folder(tmp_path / "large")
    family = synthetic_bssid(0)[2:12]
    placeholder = ":".join(["00"] * 6)
    seen = 0
    for path in folder.iterdir():
        if path.suffix == ".cap":
            continue
        for m in _MAC_SHAPE.finditer(path.read_text(errors="replace")):
            seen += 1
            value = m.group(0).upper()
            assert value == placeholder or (
                value[2:12] == family and value[:2] in ("00", "02")
            ), (path.name, m.start())
    assert seen > LARGE_AP_COUNT, "the census read too few addresses"

    ap_part = (folder / f"{LARGE_NAME}-01.csv").read_text().split("Station MAC", 1)[0]
    essids = {line.rsplit(",", 2)[1].strip() for line in ap_part.splitlines()[2:] if line}
    assert essids, "the census read no ESSID"
    odd = {e for e in essids if e and not e.startswith("Invent") and e != INVENTED_SELF_AP}
    assert odd == set(), f"{len(odd)} ESSIDs are neither invented nor hidden"
    assert INVENTED_SELF_AP in essids

    assert LARGE_STAMP != SYNTH_STAMP
    step = _parse_stamp(SECOND_SESSION_STAMP) - _parse_stamp(LARGE_STAMP)
    assert step == datetime.timedelta(seconds=1)


def test_the_two_session_builders_open_nothing_under_the_capture_folder(tmp_path, monkeypatch):
    """The large folder's opens stay under ``tmp_path``; no rebuilt builder names a capture path."""
    from test_real_split_census import fixtures_reads

    opened = []
    real_open = builtins.open
    real_path_open = pathlib.Path.open

    def recording_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def recording_path_open(self, *args, **kwargs):
        opened.append(str(self))
        return real_path_open(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", recording_open)
    monkeypatch.setattr(pathlib.Path, "open", recording_path_open)
    build_invented_large_folder(tmp_path / "large")
    monkeypatch.undo()
    assert opened, "the recorder saw no open at all"
    inside = pathlib.Path(tmp_path).resolve()
    outside = [p for p in opened if not pathlib.Path(p).resolve().is_relative_to(inside)]
    assert outside == [], f"{len(outside)} opens outside tmp_path"

    import conftest

    rebuilt = (
        "build_two_session_db",
        "build_shared_bssid_two_session_db",
        "build_perturbed_two_session_db",
        "build_invented_large_folder",
        "invented_self_aps_env",
        "_mint_second_session_meta",
    )
    names = list(rebuilt) + [
        n for n, v in vars(conftest).items() if inspect.isfunction(v) and n.startswith("_large")
    ]
    assert len(names) > len(rebuilt)
    source = "\n\n".join(inspect.getsource(getattr(conftest, n)) for n in names)
    assert fixtures_reads({"tests/conftest.py": source}) == []
    for word in ("FIXTURES", "fixtures/", "REF.", "real_self_aps", "_build_sliced"):
        assert word not in source, word


def test_two_session_db_keeps_the_large_against_small_asymmetry(tmp_path):
    """The D-26 orphan-sweep pairing: many APs against three, the three a subset.

    Replacing the large session must strand far more ``ap`` rows than the small one
    holds, and the small session's three BSSIDs must be the only ones both carry.
    The large ingest read the invented self-AP file, so it carries ``is_self`` rows.
    """
    built = build_two_session_db(tmp_path)
    assert (built["first"]["returncode"], built["second"]["returncode"]) == (0, 0)
    db = built["db"]
    first, second = (
        _counts(db, "SELECT id FROM session WHERE session_key = ?", (k,))[0]
        for k in (built["first_key"], built["second_key"])
    )
    large = _counts(db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (first,))[0]
    small = _counts(db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (second,))[0]
    assert small == 3
    assert large > 100 * small, f"{large} APs against {small}: the sweep would pass vacuously"
    shared = _counts(
        db,
        "SELECT count(*) FROM ap_session s WHERE s.session_id = ? AND s.bssid IN"
        " (SELECT bssid FROM ap_session WHERE session_id = ?)",
        (second, first),
    )[0]
    assert shared == small, "the small session's APs must be a subset of the large one's"
    selfs = _counts(
        db, "SELECT count(*) FROM ap_session WHERE session_id = ? AND is_self = 1", (first,)
    )[0]
    assert selfs >= 1, "the large session must carry the invented self radios"
    assert pathlib.Path(built["self_aps"]).read_text(encoding="utf-8").split() == [
        INVENTED_SELF_AP
    ]
    stations = _counts(
        db, "SELECT count(*) FROM client_session WHERE session_id = ?", (first,)
    )[0]
    assert stations == LARGE_STATION_COUNT


def _self_rows_by_session(db):
    """``[(session_id, is_self rows, distinct self ESSIDs)]`` over every session of ``db``."""
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT s.id, count(a.bssid), count(DISTINCT a.essid) FROM session s"
            " LEFT JOIN ap_session a ON a.session_id = s.id AND a.is_self = 1"
            " GROUP BY s.id ORDER BY s.id"
        ).fetchall()
    finally:
        con.close()


def test_the_two_drive_compare_builder_runs_on_the_invented_pair(tmp_path):
    """D-783: the two-drive compare base is the invented pair, self radios included.

    The builder's own shape check runs inside the call; this row re-asserts the
    properties the compare suites lean on from the outside: session 2 lost every WEP
    AP that session 1 still has (the ``gone`` class), both drives keep ``is_self``
    rows naming ``INVENTED_SELF_AP`` (hide_self has something to hide), and the
    security plantings still find eligible rows.
    """
    import shutil

    db = build_two_drive_compare_db(tmp_path / "base")
    s1, s2 = [r[0] for r in _rows(db, "SELECT id FROM session ORDER BY id")]
    wep = "SELECT count(*) FROM ap_session WHERE session_id = ? AND security_class = 'wep'"
    assert _counts(db, wep, (s1,))[0] > 0, "session 1 has no WEP AP for session 2 to lose"
    assert _counts(db, wep, (s2,))[0] == 0
    gone = _counts(
        db,
        "SELECT count(*) FROM ap_session WHERE session_id = ? AND bssid NOT IN"
        " (SELECT bssid FROM ap_session WHERE session_id = ?)",
        (s1, s2),
    )[0]
    assert gone == _counts(db, wep, (s1,))[0], "the gone class is exactly session 1's WEP"

    selfs = _self_rows_by_session(db)
    assert [sid for sid, _, _ in selfs] == [s1, s2]
    assert all(rows > 0 and names == 1 for _, rows, names in selfs), selfs
    names = _rows(db, "SELECT DISTINCT essid FROM ap_session WHERE is_self = 1")
    assert names == [(INVENTED_SELF_AP,)]

    planted = tmp_path / "planted.db"
    shutil.copyfile(db, planted)
    manifest = plant_security_directions(planted, per_pair=3)
    pairs = {k: n for k, n in manifest.items() if isinstance(k, tuple)}
    assert len(pairs) == 6 and all(n == 3 for n in pairs.values()), pairs
    assert manifest["downgrades"] > 0
    many = tmp_path / "many.db"
    shutil.copyfile(db, many)
    flipped = plant_many_downgrades(many, 50)
    assert flipped["flipped"] == 50 and len(set(flipped["bssids"])) == 50


def test_the_three_drive_compare_builder_has_every_status_and_self_rows(tmp_path):
    """The three-drive base carries gone, new and changed rows, and self rows in each drive."""
    db = build_three_drive_compare_db(tmp_path)
    s1, s2, s3 = [r[0] for r in _rows(db, "SELECT id FROM session ORDER BY id")]
    absent = (
        "SELECT count(*) FROM ap_session WHERE session_id = ? AND bssid NOT IN"
        " (SELECT bssid FROM ap_session WHERE session_id = ?)"
    )
    assert _counts(db, absent, (s1, s3))[0] > 0, "no gone row"
    assert _counts(db, absent, (s3, s1))[0] > 0, "no new row"
    changed = _counts(
        db,
        "SELECT count(*) FROM ap_session a JOIN ap_session b ON b.bssid = a.bssid"
        " WHERE a.session_id = ? AND b.session_id = ?"
        " AND coalesce(a.security_class, '') <> coalesce(b.security_class, '')",
        (s1, s3),
    )[0]
    assert changed > 0, "no changed row"
    selfs = _self_rows_by_session(db)
    assert [sid for sid, _, _ in selfs] == [s1, s2, s3]
    assert all(rows > 0 for _, rows, _ in selfs), selfs


def test_the_compare_builders_name_no_capture_path():
    """The public two- and three-drive builders read nothing from the capture folder."""
    import conftest
    from test_real_split_census import fixtures_reads

    names = (
        "build_two_drive_compare_db",
        "_derive_two_drive_compare",
        "_assert_two_drive_compare_shape",
        "build_three_drive_compare_db",
        "_assert_three_drive_compare_shape",
    )
    source = "\n\n".join(inspect.getsource(getattr(conftest, n)) for n in names)
    assert "build_shared_bssid_two_session_db(dest, scale)" in source
    assert fixtures_reads({"tests/conftest.py": source}) == []
    for word in ("FIXTURES", "fixtures/", "REF.", "real_self_aps", "_build_sliced"):
        assert word not in source, word


# --- the planted compare on the invented pair (D-783, plan 30-18) -------------------


def test_the_planted_wep_trio_is_the_only_wep_and_the_default_mix_is_unchanged():
    """``PLANTED_WEP_INDICES`` names the only WEP rows; ``None`` keeps the default rows."""
    import conftest

    count = conftest.LARGE_AP_COUNT
    default = conftest._large_aps(count)
    assert conftest._large_aps(count, None) == default
    planted = conftest._large_aps(count, conftest.PLANTED_WEP_INDICES)
    wep = conftest._LARGE_SECURITY[2]
    assert {i for i, ap in enumerate(planted) if ap["security"] == wep} == set(
        conftest.PLANTED_WEP_INDICES
    )
    assert len(conftest.PLANTED_WEP_INDICES) == 3
    for i, (old, new) in enumerate(zip(default, planted, strict=True)):
        if i in conftest.PLANTED_WEP_INDICES:
            assert new["sighted"] and new["bssid"].startswith("02"), i
        elif old["security"] == wep:
            assert new == {**old, "security": conftest._LARGE_WPA2}, i
        else:
            assert new == old, i
    channels = sorted(planted[i]["channel"] for i in conftest.PLANTED_WEP_INDICES)
    assert channels[0] == -1 and all(0 < c <= 14 for c in channels[1:]), channels


def test_the_planted_compare_builder_keeps_invented_self_rows(compare_planted_db):
    """Checker pass 2 (d): drives 1 and 2 of the planted base carry ``INVENTED_SELF_AP`` rows."""
    db, manifest = compare_planted_db
    ids = manifest["ids"]
    selfs = {sid: rows for sid, rows, _names in _self_rows_by_session(db)}
    assert selfs[ids["d1"]] > 0 and selfs[ids["d2"]] > 0, selfs
    names = _rows(db, "SELECT DISTINCT essid FROM ap_session WHERE is_self = 1")
    assert names == [(INVENTED_SELF_AP,)]
    wep = _rows(
        db,
        "SELECT count(*) FROM ap_session WHERE session_id = ? AND security_class = 'wep'",
        (ids["d1"],),
    )
    assert wep == [(len(manifest["wep"]),)]


def test_the_planted_compare_builder_names_no_capture_path():
    """The planted builder derives from the public two-drive builder on ``PLANTED_SCALE``."""
    import conftest
    from test_real_split_census import fixtures_reads

    names = (
        "build_compare_planted_db",
        "_plant_compare",
        "_plant_compare_points",
        "_planted_find_window",
        "_assert_compare_planted_shape",
    )
    source = "\n\n".join(inspect.getsource(getattr(conftest, n)) for n in names)
    assert "build_two_drive_compare_db(dest, PLANTED_SCALE)" in source
    assert fixtures_reads({"tests/conftest.py": source}) == []
    for word in ("FIXTURES", "fixtures/", "REF.", "real_self_aps", "_build_sliced"):
        assert word not in source, word


# --- the Kismet builders' refusal guard (D-783, D-823, plan 30-19) ------------------
#
# The guard refuses any in-repo destination outside a dot-directory temp root. These
# plants use a generic in-repo path; the real capture root is planted privately in
# tests/real/test_kismet_refusal_real.py.

KISMET_BUILDERS = ("build_kismet_db", "build_kismet_capture")


def _kismet_builder(name):
    import conftest

    return getattr(conftest, name)


@pytest.mark.parametrize("name", KISMET_BUILDERS)
def test_kismet_builder_refuses_a_generic_in_repo_destination(name):
    import conftest

    probe = conftest.REPO / "build" / f"kismet-refusal-probe-{os.getpid()}"
    assert not probe.exists()
    with pytest.raises(AssertionError, match="refuses a destination inside the repo"):
        _kismet_builder(name)(probe / "x.kismet")
    assert not probe.exists()


@pytest.mark.parametrize("name", KISMET_BUILDERS)
def test_kismet_builder_refuses_in_repo_when_tmpdir_is_the_repo_root(name, monkeypatch):
    import tempfile

    import conftest

    monkeypatch.setattr(tempfile, "tempdir", str(conftest.REPO))
    assert tempfile.gettempdir() == str(conftest.REPO)
    probe = conftest.REPO / f"kismet-refusal-probe-{os.getpid()}"
    assert not probe.exists()
    with pytest.raises(AssertionError, match="refuses a destination inside the repo"):
        _kismet_builder(name)(probe / "x.kismet")
    assert not probe.exists()


@pytest.mark.parametrize("name", KISMET_BUILDERS)
def test_kismet_builder_writes_a_tmp_destination(name, tmp_path):
    target = tmp_path / "x.kismet"
    _kismet_builder(name)(target)
    assert target.is_file()
    con = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    try:
        assert con.execute("SELECT count(*) FROM KISMET").fetchone()[0] == 1
    finally:
        con.close()
