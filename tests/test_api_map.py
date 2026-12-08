"""``GET /sessions/{id}/map``: the API-08 contract over HTTP.

**Completed by plan 04-09.** 04-08 built the route, ``queries.map_features``,
``queries.track_segments``, ``queries.track_bounds`` and the ``CoordinateOrderError``
guard, and deliberately shipped ZERO test rows -- it says so in its own summary. This
module is where the behaviour is pinned.

**The regression contract, restated rather than referenced, because it is the reason
every figure below is an exact equality:**

    These numbers are the validated baseline recorded in the build spec section 6 and
    in ``.planning/PROJECT.md``. If one of these tests fails, a positioning regression
    has been introduced. The number in the test is the ground truth and the code is
    what changed. Investigate the change; never "fix" the failure by editing the
    expected value.

**Why these rows exist beside ``tests/test_backend_queries.py``, which pins the same
figures.** That module measures the query layer directly; this one measures what a
CLIENT receives. Between the two sit the FeatureCollection assembly, the
``[longitude, latitude]`` ordering, the ``CoordinateOrderError`` guard, the
``GZipMiddleware`` and the JSON encoder -- five things that can each turn a correct
inner result into a wrong response, and three of which exist only on this path. The
boundary is asserted, not inferred.

One test per property, so a failure NAMES the property. Where two figures belong
together they are compared as a TUPLE, so the failure message shows both and a
coincidence in one cannot satisfy the claim. Every assertion is on ``status_code``, on
parsed JSON, or on a figure read from the very database the endpoint served -- never on
a substring of a human message (D-03 / D-34).

**Every candidate set is asserted NON-EMPTY before any property is asserted over its
members.** A derivation that silently returns nothing makes every loop below pass by
executing none of its assertions, which is the shape this project's anti-vacuity rule
exists to refuse.

**NO capture-derived coordinate is written down (D-58, extended).** A coordinate is a
capture identifier -- it names a PLACE -- and ``scripts/hooks/pre-push`` scans the
pushed tree for literals with six or more decimal places for exactly that reason. Every
coordinate subject below is derived at RUNTIME from the ingested database with a bound
parameter. The only coordinate literals in this file are BOUNDS: RFC 7946's
``-180..180`` / ``-90..90`` domain, and a coarse hemisphere discrimination. The drive's
own box is read off ``gps_fix`` at runtime and never spelled. No MAC appears either.

**Measurement discipline, recorded because this repo has been bitten (04-08).** A
``.pyc`` whose recorded mtime AND size both matched the live source served ``[lat, lon]``
bytecode against ``[lon, lat]`` text, and CPython cannot detect that -- ``python -B``
suppresses WRITING bytecode, not READING it. Any figure below is only as trustworthy as
the cache it was measured against; clear ``__pycache__`` before trusting a red or a
green from a mutation.
"""

import shutil
import sqlite3

import pytest
from conftest import (
    GOOD_INTERP_ERR_M,
    SYNTHETIC_BSSIDS,
    build_degenerate_estimate_db,
    build_half_positioned_db,
    build_mixed_estimate_db,
    client_over,
)

from backend import queries

HTTP_OK = 200
HTTP_NOT_FOUND = 404

ABSENT_SESSION_ID = 999_999

# --- the measured ref-drive baseline (04-08's re-measurement, cleared bytecode) --
#
# Every figure here was taken against a freshly cleared `__pycache__`, and each one is
# also re-derived from the served database by the row that asserts it, so the constant
# is the regression anchor and the database is the corroboration -- neither alone.


#: The engine's own two spellings for how an AP was placed. Passed through RAW (D-60).
EST_METHODS = frozenset({"strongest_sighting", "strongest_interp"})


#: RFC 7946 section 3.1.1: a position is ``[longitude, latitude]``, and those are the
#: domains of the two. These are the only coordinate literals this file is allowed, and
#: they are BOUNDS -- they name no place.
LON_DOMAIN = (-180, 180)
LAT_DOMAIN = (-90, 90)

#: Every key an AP feature's ``properties`` object must carry, and no other. The lens
#: attributes Phases 09 and 10 consume: a property silently dropped from the assembly
#: is a legend that renders blank with nothing saying why.
AP_PROPERTY_KEYS = frozenset(
    {
        "kind",
        "bssid",
        "essid",
        "hidden",
        "is_self",
        "security_class",
        "band",
        "best_power",
        "vendor",
        "locally_admin",
        "est_method",
        "err_m",
        # Plan 26-07 (XCK-03): the radius basis beside the radius.
        "err_basis",
        "crosscheck_reason",
        "radius_source_m",
        # Phase 25 (D-619, 25-16): PMF, Mobile and span for the popup.
        "pmf",
        "mobile",
        "span_m",
    }
)

#: Every top-level member of the map payload. Plan 26-07 (XCK-04) adds exactly the last five
#: foreign members; Leaflet drops foreign members, so the frontend reads them first (D-80).
MAP_TOP_LEVEL_KEYS = frozenset(
    {
        "type",
        "features",
        "unlocated_sightings",
        "unpositioned_aps",
        "ambiguous_aps",
        "placeholder_aps",
        "collector_kind",
        "position_check_state",
        "position_outlier_count",
        "position_outliers",
        "floor_m",
        "outlier_m",
    }
)

#: The two ``kind`` discriminators D-72 requires every feature to carry, so a consumer
#: never infers a feature's type from its geometry.
AP_KIND = "ap"
TRACK_KIND = "track"


def _db(client):
    """A read-only look at the very database the endpoint just served from."""
    return sqlite3.connect(client.app.state.db_path)


def _only_session_id(client):
    """The id of the one session in this client's database, asserted to be the only one."""
    ids = [row[0] for row in _db(client).execute("SELECT id FROM session ORDER BY id")]
    assert len(ids) == 1, (
        f"this fixture's database holds {len(ids)} sessions ({ids}), so 'the session'"
        " is not a well-defined subject and every session-scoped figure below would be"
        " asserted against an arbitrary one"
    )
    return ids[0]


def _map(client, session_id):
    """One parsed map payload, with the 200 and the FeatureCollection type asserted."""
    response = client.get(f"/sessions/{session_id}/map")
    assert response.status_code == HTTP_OK, response.json()
    body = response.json()
    assert body["type"] == "FeatureCollection", body["type"]
    return body


def _features_of_kind(body, kind):
    """Every feature whose ``properties.kind`` is ``kind`` (D-72's discriminator)."""
    return [f for f in body["features"] if f["properties"]["kind"] == kind]


def test_every_ap_is_either_a_map_feature_or_counted_as_missing_from_the_map(
    tmp_path,
):
    """The feature filter and ``unpositioned_aps`` PARTITION the session's APs (CR-02).

    **The identity, not the two numbers.** ``len(ap features) + unpositioned_aps``
    equals ``count(*) FROM ap_session`` for the session -- no AP in neither set, none
    in both. Asserting the two figures separately would let a matched pair of wrong
    answers pass; asserting the identity cannot.

    **Why a hand-built database and not ref-drive.** The engine writes ``est_lat`` and
    ``est_lon`` from ONE correlated subquery, so every real row has both or neither
    and the identity holds on the fixture no matter what the counter says. The defect
    review finding CR-02 measured lives in the guard, not in the data: the filter
    emitted a feature on ``est_lat IS NOT NULL AND est_lon IS NOT NULL`` while the
    counter counted on ``est_lat IS NULL``, and those two do not partition anything.
    A row with a latitude and no longitude was excluded from the features AND from the
    count -- it simply ceased to exist in the payload, with no figure to say so, which
    is the one thing this endpoint exists to make impossible.

    **BOTH mirror cases are in the database**, latitude-without-longitude and
    longitude-without-latitude, because a counter fixed for only one half would still
    lose the other and the identity would still hold for the half that was fixed.
    ``build_half_positioned_db`` carries one AP of each of the four
    coordinate-nullity combinations and asserts that shape itself before returning.

    Measured over that database on the tree before the fix: 4 ``ap_session`` rows,
    1 AP feature, ``unpositioned_aps`` 2, sum 3 -- one network in neither set. After
    the fix: 1 AP feature, ``unpositioned_aps`` 3, sum 4.

    Every coordinate here is invented (``conftest.SYNTHETIC_LAT``), and every figure
    asserted is a count.
    """
    db_path = build_half_positioned_db(tmp_path / "db")
    with sqlite3.connect(db_path) as db:
        session_id = db.execute("SELECT id FROM session").fetchone()[0]
        total = db.execute("SELECT count(*) FROM ap_session").fetchone()[0]
        placed = {
            bssid
            for (bssid,) in db.execute(
                "SELECT bssid FROM ap_session"
                " WHERE est_lat IS NOT NULL AND est_lon IS NOT NULL"
            )
        }
        half = db.execute(
            "SELECT count(*) FROM ap_session"
            " WHERE (est_lat IS NULL) <> (est_lon IS NULL)"
        ).fetchone()[0]
    assert total == 4, (
        f"the hand-built session holds {total} APs, not the four the identity below"
        " needs one of per coordinate-nullity combination"
    )
    assert half == 2, (
        f"{half} of the hand-built APs are HALF positioned, not 2: both mirror cases"
        " must be present or the partition claim is only tested in one direction"
    )

    with client_over(db_path, tmp_path / "client") as client:
        body = _map(client, session_id)

    features = _features_of_kind(body, AP_KIND)
    served = {f["properties"]["bssid"] for f in features}
    missing = body["unpositioned_aps"]

    assert served == placed, (
        "the map emitted a feature set that is not exactly the fully-positioned APs:"
        f" {sorted(served ^ placed)} differ. A half-null estimate has no place to be"
        " drawn, so it must be COUNTED, never emitted"
    )
    assert body["ambiguous_aps"] == 0, (
        f"ambiguous_aps is {body['ambiguous_aps']} over the half-positioned database:"
        " a half-null AP is unpositioned, never ambiguous"
    )
    # AMENDED BY PHASE 13 (D-339): placeholder_aps is the fourth term (0 on this synthetic DB).
    assert body["placeholder_aps"] == 0
    assert len(features) + body["ambiguous_aps"] + missing + body["placeholder_aps"] == total, (
        f"{len(features)} AP features plus {body['ambiguous_aps']} ambiguous_aps plus"
        f" {missing} unpositioned_aps is"
        f" {len(features) + body['ambiguous_aps'] + missing}, against {total} rows"
        " in ap_session. The two"
        " predicates are not complements, so some network is in NEITHER the map nor"
        " the legend -- a partial map an operator cannot see the edge of -- or in"
        " BOTH, which double-counts it"
    )


def _ap_session_count(db_path):
    with sqlite3.connect(db_path) as db:
        return db.execute("SELECT count(*) FROM ap_session").fetchone()[0]


def _assert_counted_not_placed(db_path, tmp_path):
    """Serve ``db_path`` and assert its one degenerate AP is counted, not placed."""
    with client_over(db_path, tmp_path / "client") as client:
        body = _map(client, _only_session_id(client))

    aps = _features_of_kind(body, AP_KIND)
    tracks = _features_of_kind(body, TRACK_KIND)
    assert aps == [], (
        f"the degenerate AP was emitted as a feature ({len(aps)}): its radius is"
        " not knowable, so it must not be placed"
    )
    assert len(tracks) == 1 and tracks[0]["geometry"] is None, (
        f"the track feature is missing or has a geometry: {tracks}"
    )
    assert body["ambiguous_aps"] == 1, (
        f"ambiguous_aps is {body['ambiguous_aps']}, expected 1"
    )
    assert (body["unpositioned_aps"], body["unlocated_sightings"]) == (0, 0), (
        f"unexpected unplaced counts: {body['unpositioned_aps']},"
        f" {body['unlocated_sightings']}"
    )
    total = _ap_session_count(db_path)
    # AMENDED BY PHASE 13 (D-339): placeholder_aps is the fourth term (0 on this synthetic DB).
    assert body["placeholder_aps"] == 0
    assert (
        len(aps) + body["ambiguous_aps"] + body["unpositioned_aps"] + body["placeholder_aps"]
        == total
        == 1
    ), (
        "the partition identity broke over the degenerate database"
    )


def test_an_ambiguous_radius_ap_is_counted_not_placed_and_the_map_still_answers(
    tmp_path,
):
    """D-219: one ambiguous AP is counted, not placed; never a guessed radius.

    The same rule as the posture page's D-200. Before this the whole map was a 500.
    """
    db = build_degenerate_estimate_db(tmp_path / "db", "ambiguous")
    _assert_counted_not_placed(db, tmp_path)


def test_an_orphan_radius_ap_is_counted_not_placed(tmp_path):
    """D-219: the empty-candidate-set arm of the same class is counted, not placed."""
    db = build_degenerate_estimate_db(tmp_path / "db", "orphan")
    _assert_counted_not_placed(db, tmp_path)


def test_every_other_marker_survives_one_ambiguous_ap(tmp_path):
    """D-219: the good AP keeps its exact radius beside an ambiguous one."""
    db = build_mixed_estimate_db(tmp_path / "db")
    with client_over(db, tmp_path / "client") as client:
        body = _map(client, _only_session_id(client))

    aps = _features_of_kind(body, AP_KIND)
    assert len(aps) == 1, f"expected exactly 1 AP feature, got {len(aps)}"
    props = aps[0]["properties"]
    assert props["bssid"] == SYNTHETIC_BSSIDS[1], (
        f"the surviving AP is {props['bssid']}, not the good one"
    )
    assert props["err_m"] == GOOD_INTERP_ERR_M == 466.5, (
        f"the good AP's err_m is {props['err_m']}, expected exactly 466.5"
    )
    assert props["est_method"] == "strongest_interp", props["est_method"]
    assert body["ambiguous_aps"] == 1, body["ambiguous_aps"]
    total = _ap_session_count(db)
    # AMENDED BY PHASE 13 (D-339): placeholder_aps is the fourth term (0 on this synthetic DB).
    assert body["placeholder_aps"] == 0
    assert (
        len(aps) + body["ambiguous_aps"] + body["unpositioned_aps"] + body["placeholder_aps"]
        == total
        == 2
    ), (
        "the partition identity broke over the mixed database"
    )


# --- ROADMAP criterion 4, discharged POSITIVELY (D-79) -----------------------
#
# "No AP point in the map GeoJSON ever uses airodump's own lat/lon" is the phase's
# hardest claim to test, because it is an ABSENCE and an absence claim is
# unfalsifiable: a test that finds no taint is indistinguishable from a test that
# looked nowhere. D-79 resolves it by turning the claim around. Research established
# that airodump's own coordinates are parsed into `ad_lat` / `ad_lon` at
# `engine/ingest.py:199`, consumed ONLY by the lag diagnostic, and never written to any
# column -- so instead of asserting the absence of a taint, row 6 asserts the PRESENCE
# of the right provenance, countably, and row 7 censuses the structure. They are
# COMPLEMENTS, not redundancy, and each has been observed firing alone under its own
# mutation.

#: The one airodump-supplied column that reaches the database at all. Spec section 5
#: marks it DIAGNOSTIC ONLY: it records how stale airodump's own fix was, and it must
#: never position anything.
AIRODUMP_COLUMN = "airodump_gps_lag_s"

#: The engine-local names airodump's own coordinates are parsed into. Neither crosses
#: the boundary into ``backend/`` in any form -- code, string or comment.
AIRODUMP_COORDINATE_NAMES = ("ad_lat", "ad_lon")

#: The MEASURED mention map: how many times ``airodump_gps_lag_s`` appears in the
#: string-and-comment text of each file under ``backend/``, and how many times it
#: appears in CODE. Every one of these is the guardrail ASSERTING ITSELF -- two
#: docstrings saying the column is diagnostic only, one model docstring saying the same,
#: and the single declarative column mapping the ORM needs because the column exists in
#: ``engine/schema.sql``.
#:
#: Pinned exactly rather than bounded, per ``codescan.count_code_occurrences``' own
#: rule: a count that is nudged to match whatever the code now does pins nothing. A NEW
#: mention on either side is red and must be reviewed, not absorbed.
AIRODUMP_STRING_MENTIONS = {"app.py": 1, "models.py": 1, "queries.py": 1}
AIRODUMP_CODE_MENTIONS = {"models.py": 1}

#: The two files the census must be able to name, so an empty derivation cannot pass as
#: a clean bill of health. ``backend/queries.py`` holds every SQL statement in this
#: application and ``backend/app.py`` assembles the payload; a scan that reached neither
#: would report "no airodump column found" over a tree it never opened.
CENSUS_SUBJECTS = ("backend/queries.py", "backend/app.py")

#: Columns the map path is EXPECTED to read, used as the authorizer census's
#: anti-vacuity control: if these are absent the authorizer recorded nothing and its
#: absence claim is worthless.
EXPECTED_READS = (
    ("ap_session", "est_lat"),
    ("ap_session", "est_lon"),
    ("gps_fix", "lat"),
    ("gps_fix", "lon"),
    ("sighting", "pos_err_m"),
)


# --- D-74: full precision on the wire, compressed (T-04-50) ------------------

#: The floor the compression ratio must clear, as a RATIO and never as a byte count.
#: Measured on ref-drive: about 10x. A hard-coded compressed size would go red on any
#: future fixture while proving nothing extra; a floor states the PROPERTY -- "this
#: payload compresses well enough that paging it would be solving the wrong problem" --
#: and leaves room for a different drive.
MIN_COMPRESSION_RATIO = 5

#: ``GZipMiddleware``'s ``minimum_size``, mirrored from ``create_app``'s registration.
#: Named so the gate arm below says what it is testing rather than showing a bare
#: number, and so a change on one side is visible as a disagreement rather than as a
#: silently passing test.
GZIP_MINIMUM_SIZE = 500


# --- appended by plan 24-14 (KIS-02, D-591) ---------------------------------------
# The native-aware bounds guard. Kismet writes 6 decimals and gpsjson 7, so a native
# peak can sit a hair outside the gps_fix box; a lat/lon swap still fails loudly.

_NATIVE_LAT0 = 42.1
_NATIVE_LON0 = -71.5
_NATIVE_STEP = 0.001


@pytest.fixture(scope="module")
def native_seed(tmp_path_factory):
    """One ingested synthetic Kismet session: a single AP, a packet trail, a one-point track."""
    from conftest import (
        KISMET_SYNTH_T0,
        build_kismet_capture_folder,
        kismet_device,
        kismet_mac,
        kismet_packet,
        run_prowl,
    )

    dest = tmp_path_factory.mktemp("native_seed")
    t0 = KISMET_SYNTH_T0
    mac = kismet_mac(1)
    device = kismet_device(
        mac,
        "Wi-Fi AP",
        first_time=t0,
        last_time=t0 + 100,
        peak=(_NATIVE_LAT0 + _NATIVE_STEP, _NATIVE_LON0 + _NATIVE_STEP, 3, t0 + 1),
    )
    packets = [
        kismet_packet(
            mac,
            t0 + k,
            lat=_NATIVE_LAT0 + _NATIVE_STEP * k,
            lon=_NATIVE_LON0 + _NATIVE_STEP * k,
        )
        for k in range(1, 4)
    ]
    folder = build_kismet_capture_folder(
        dest / "folder",
        "nat",
        devices=[device],
        packets=packets,
        gps_fixes=[(t0 + k, _NATIVE_LAT0, _NATIVE_LON0, 10.0) for k in range(3)],
    )
    db = dest / "seed.db"
    res = run_prowl("ingest", folder, "--db", db, cwd=dest, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    return db


def _native_planted(native_seed, tmp_path, lon, lat, method="native_peak"):
    """A scratch copy of the seed with the one AP's stored position replaced."""
    db = tmp_path / "planted.db"
    shutil.copy(native_seed, db)
    with sqlite3.connect(db) as con:
        n = con.execute(
            "UPDATE ap_session SET est_lon = ?, est_lat = ?, est_method = ?",
            (lon, lat, method),
        ).rowcount
        assert n == 1
    return db


def _native_status(db, tmp_path):
    with client_over(db, tmp_path / "client") as client:
        sid = _only_session_id(client)
        response = client.get(f"/sessions/{sid}/map")
    return response


def _native_boxes(db):
    with sqlite3.connect(db) as con:
        sid = con.execute("SELECT id FROM session").fetchone()[0]
    return queries.track_bounds(db, sid), queries.native_bounds(db, sid)


def test_native_peak_inside_the_native_box_serves_and_reports_the_kismet_collector(
    native_seed, tmp_path
):
    response = _native_status(native_seed, tmp_path)
    assert response.status_code == HTTP_OK, response.text
    body = response.json()
    assert body["collector_kind"] == "kismet"
    aps = _features_of_kind(body, AP_KIND)
    assert [f["properties"]["est_method"] for f in aps] == ["native_peak"]


def test_native_peak_within_rounding_of_the_native_box_is_served(native_seed, tmp_path):
    _track, native = _native_boxes(native_seed)
    db = _native_planted(
        native_seed, tmp_path, native["max_lon"] + 5e-7, native["max_lat"]
    )
    assert _native_status(db, tmp_path).status_code == HTTP_OK


def test_native_peak_one_e_minus_five_outside_both_boxes_is_refused(
    native_seed, tmp_path
):
    _track, native = _native_boxes(native_seed)
    db = _native_planted(
        native_seed, tmp_path, native["max_lon"] + 1e-5, native["max_lat"]
    )
    response = _native_status(db, tmp_path)
    assert response.status_code == 500
    assert "gps_fix bounds" in response.text


def test_native_peak_with_swapped_latitude_and_longitude_is_refused(
    native_seed, tmp_path
):
    # Both swapped values are inside the RFC 7946 domain, so only the box can catch it.
    swapped_lon, swapped_lat = _NATIVE_LAT0 + _NATIVE_STEP, _NATIVE_LON0 + _NATIVE_STEP
    assert -90 <= swapped_lat <= 90 and -180 <= swapped_lon <= 180
    db = _native_planted(native_seed, tmp_path, swapped_lon, swapped_lat)
    response = _native_status(db, tmp_path)
    assert response.status_code == 500
    assert "coordinate pair" in response.text


def test_native_margin_does_not_apply_to_a_track_positioned_feature(
    native_seed, tmp_path
):
    track, _native = _native_boxes(native_seed)
    db = _native_planted(
        native_seed,
        tmp_path,
        track["min_lon"] - 5e-7,
        track["min_lat"],
        method="strongest_sighting",
    )
    response = _native_status(db, tmp_path)
    assert response.status_code == 500
    assert "gps_fix bounds" in response.text


def test_native_bounds_reads_sightings_and_never_the_peak_positions(
    native_seed, tmp_path
):
    track, native = _native_boxes(native_seed)
    assert native is not None and track is not None
    # Moving the stored peak must not move the box the guard checks against.
    db = _native_planted(native_seed, tmp_path, 10.0, 20.0)
    _track2, native2 = _native_boxes(db)
    assert native2 == native
