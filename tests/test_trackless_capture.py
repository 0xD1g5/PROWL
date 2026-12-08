"""A capture carrying NO GPS track, ingested end to end: a SUPPORTED scenario.

**Why this module exists.** The operator's rig does not record GPS by default, so a
folder with no ``.gpsjson`` is their PRIMARY capture shape, not an accident that
happens to work. Until this module there was no automated coverage of it at all:
``conftest.build_synthetic_folder`` ALWAYS writes a track, and every other
``has_track = 0`` row in the suite manufactures its session with a direct SQL
``INSERT`` (D-12 / V-16). Those rows pin the RENDER side -- that the frontend shows
``no GPS track`` when the flag is false -- and say nothing about whether a trackless
folder can be INGESTED. That rested on a single manual observation and nothing would
have caught it regressing.

**The discrimination this module is built around, and the reason the non-zero-AP arm
is not decoration.** ``ingest_session`` discovers a session's increments by the
session NAME's prefix. Handed a name that does not match the files on disk it exits
**0** and writes a session row with zero runs, zero source files and zero APs -- a
silent EMPTY ingest (the prefix rule behind phase-05's CR-02; measured, and recorded
in ``build_session_folder_without_track``'s docstring). A silently-empty ingest and a
genuine trackless ingest are INDISTINGUISHABLE on ``gps_fix == 0``, on
``has_track == false`` and on ``percent_located == 0.0``: all three hold of both.
**Only a non-zero AP/client count tells them apart.** So every row below that asserts
a zero also asserts, or is guarded by a row that asserts, that real capture data
landed. Without that arm this module would be the phase-05 "insufficiently
discriminating" shape -- reachable, visible, and unable to separate right from wrong.

**The zeros here are DERIVED and HONEST, not D-55 invented zeros.** ``percent_located
== 0.0`` is ``(track + interp) / sightings`` over a real, non-empty sighting
population, every member of which is genuinely unpositioned; ``distance_driven_m ==
0.0`` is the haversine sum over an empty set of segments, which is zero metres driven
and not an unknown distance. Neither should ever be "corrected" to ``null``. The
project's unknown-is-null rule (``backend/queries.py``) bites on ``airodump_restarts``
and ``duration_s``, where a ``0`` would be a positive claim nothing supports. It does
not bite here, because here the zero IS the measurement.

One test per property, so a failure names the property. Figures come from the very
database the ingest wrote, or from the parsed JSON a client received -- never from a
substring of a human message (D-03 / D-34). No MAC and no coordinate is spelled.

**Measurement discipline.** Clear ``__pycache__`` before trusting a red or a green
from a mutation here: a ``.pyc`` matching on both mtime AND size has already masked a
real bug in this repo, and ``python -B`` suppresses WRITING bytecode, not READING it.
"""

import sqlite3
import subprocess
import sys

from conftest import REPO, build_session_folder_without_track, client_over

import engine
from backend import geo, queries


def _ingest_trackless(tmp_path, name="notrack"):
    """Build a trackless folder, ingest it, interpolate, return everything.

    Calls the BUILDER with this test's own ``tmp_path`` rather than taking the thin
    ``session_folder_without_track`` fixture, per the rule ``conftest.build_client``
    states: a row that MUTATES -- and ingesting is mutating -- owns its tree, so a
    destructive run can never reach another test's.

    ``interpolate_positions`` is run because the real pipeline runs it, and because
    a trackless session is exactly the case where it must do NOTHING: it walks every
    ``has_track = 1`` session, and this one is not in that set. A module that skipped
    it would leave the most likely place for a trackless regression unexercised.

    ``name`` is a parameter solely so a falsification can pass a WRONG one and watch
    the non-zero-AP arm redden on the silent empty ingest. Production callers pass
    the builder's own name.
    """
    folder = build_session_folder_without_track(tmp_path / "notrack")
    db = str(tmp_path / "notrack.db")
    stats = engine.ingest_session(db, str(folder), name)
    interp = engine.interpolate_positions(db)
    return {"folder": folder, "db": db, "name": name, "stats": stats, "interp": interp}


def _counts(db):
    """Row counts for every table a trackless claim depends on.

    Returned as one mapping, and every assertion message below interpolates the
    WHOLE mapping, so a failure shows which of the seven populations was wrong
    rather than only the one figure the assertion happened to name.
    """
    con = sqlite3.connect(db)
    try:
        return {
            table: con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in (
                "session",
                "run",
                "source_file",
                "gps_fix",
                "ap_session",
                "client_session",
                "sighting",
            )
        }
    finally:
        con.close()


def test_a_trackless_folder_ingests_real_capture_data(tmp_path):
    """**The anti-vacuity arm.** The ingest succeeds AND lands non-zero APs/clients.

    This is the row that separates a genuine trackless ingest from the silent empty
    one. Every zero asserted elsewhere in this module is true of both; the non-zero
    counts here are true of only the first. All five populations are required in ONE
    assertion and the failure message carries the whole count mapping, so a
    coincidence in one of them cannot satisfy the claim.

    ``ingest_session`` returning at all is the "exit 0" half: it raises on a failed
    ingest, and the CLI's exit code is derived from that.
    """
    counts = _counts(_ingest_trackless(tmp_path)["db"])

    assert (
        counts["run"] > 0
        and counts["source_file"] > 0
        and counts["ap_session"] > 0
        and counts["client_session"] > 0
        and counts["sighting"] > 0
    ), (
        "a trackless ingest landed no capture data: this is the SILENT EMPTY"
        f" ingest, not a supported no-GPS capture -- {counts}"
    )


def test_a_trackless_session_holds_no_gps_fix_and_has_track_is_false(tmp_path):
    """No ``gps_fix`` row is written and the session flag says so.

    ``has_track`` is the flag the API card carries and D-12's ``no GPS track``
    rendering keys off. ``engine/ingest.py:124`` only ever raises it, so the false
    case is the DEFAULT surviving untouched -- which is precisely why it needs a row
    that reaches it through a real ingest rather than through an ``INSERT``.

    Guarded against the empty ingest by the non-zero sighting count in the same
    tuple: without it, a session row that ingested nothing satisfies both zeros.
    """
    built = _ingest_trackless(tmp_path)
    counts = _counts(built["db"])
    con = sqlite3.connect(built["db"])
    try:
        has_track = con.execute("SELECT has_track FROM session").fetchall()
    finally:
        con.close()

    assert (has_track, counts["gps_fix"], built["stats"]["gps_fixes"]) == (
        [(0,)],
        0,
        0,
    ), f"a trackless session must carry no fixes and has_track = 0 -- {counts}"
    assert counts["sighting"] > 0, (
        "no sightings: the zeros above are the empty ingest's, not a trackless"
        f" capture's -- {counts}"
    )


def test_every_sighting_in_a_trackless_session_is_unpositioned(tmp_path):
    """``track == 0``, ``interp == 0``, and ``none`` accounts for EVERY sighting.

    The three tiers are asserted against the total rather than each against zero,
    because ``none == sightings`` over a non-empty population is the claim that
    carries content: it says the rows exist and not one of them was positioned. Two
    zeros over an empty table would say nothing.

    ``interp == 0`` is the interpolation pass's own result, not an assumption:
    ``interpolate_positions`` walks every ``has_track = 1`` session, so a trackless
    one must come back with nothing upgraded. A regression that dropped that filter
    would position these sightings off ANOTHER session's track, which is the exact
    failure this project's core value forbids.
    """
    built = _ingest_trackless(tmp_path)
    total = _counts(built["db"])["sighting"]
    con = sqlite3.connect(built["db"])
    try:
        by_source = dict(
            con.execute("SELECT pos_source, count(*) FROM sighting GROUP BY 1")
        )
    finally:
        con.close()

    assert total > 0, "no sightings to classify: this is the empty ingest"
    assert by_source == {"none": total}, (
        "a trackless session positioned something: every sighting must stay"
        f" unpositioned -- {by_source} over {total} sightings"
    )
    assert (built["interp"]["track"], built["interp"]["interp"]) == (0, 0), built[
        "interp"
    ]
    assert built["interp"]["upgraded"] == 0, (
        "interpolate_positions upgraded a sighting in a session with no track:"
        f" the has_track filter is not holding -- {built['interp']}"
    )


def test_percent_located_and_distance_driven_are_honest_derived_zeros(tmp_path):
    """``percent_located`` and ``distance_driven_m`` are ``0.0``, and that is correct.

    **Do not "fix" these to ``null``.** They are not the D-55 invented-zero case.
    ``percent_located`` is ``(track + interp) / sightings`` over a real, non-empty
    sighting population in which nothing was located -- zero per cent located is the
    measured answer. ``distance_driven_m`` is the haversine sum over an empty set of
    segments -- zero metres driven, which ``backend/queries.distance_driven_m``
    already documents as a derived zero and not an unknown. The unknown-is-null rule
    applies where a ``0`` would assert something unsupported; here the ``0`` IS what
    was observed.

    The card's ``aps`` and ``clients`` are asserted non-zero in the same row so these
    zeros cannot be the empty ingest's.
    """
    from backend import queries

    built = _ingest_trackless(tmp_path)
    card = queries.session_card(built["db"], 1)

    assert (card["aps"], card["clients"]) > (0, 0), (
        f"the card describes an empty session, so its zeros prove nothing -- {card}"
    )
    assert (
        card["positioning"]["percent_located"],
        card["positioning"]["located"],
        card["distance_driven_m"],
        card["gps_fixes"],
    ) == (0.0, 0, 0.0, 0), card


def test_the_api_card_for_a_trackless_session_carries_has_track_false(tmp_path):
    """Over HTTP: ``GET /sessions/{id}`` reports ``has_track: false``.

    This is the boundary the browser actually sees. Between the database flag and
    this payload sit ``queries.session_card``, ``_card_model`` and the
    ``SessionCard`` schema, where ``has_track`` is typed ``bool`` -- three places a
    correct inner ``0`` could be lost, and the frontend's ``no GPS track`` state
    (D-12 / V-16) is unreachable if any of them drops it.

    ``aps`` and ``clients`` are read off the SAME payload and asserted non-zero: a
    card for a silently empty session would carry ``has_track: false`` too.
    """
    built = _ingest_trackless(tmp_path)

    with client_over(built["db"], tmp_path / "client") as client:
        response = client.get("/sessions/1")

    assert response.status_code == 200, response.text
    card = response.json()["card"]
    assert card["has_track"] is False, card
    assert (card["aps"], card["clients"]) > (0, 0), (
        "the served card is an empty session's, so its has_track flag is not"
        f" evidence that a trackless CAPTURE survives the boundary -- {card}"
    )


# --- PHASE 07.3: a trackless session's rows are unknown with cause no_track (D-176) ---


def test_geo_trackless_rows_read_no_track(tmp_path):
    """Over HTTP: every row of a trackless session reads not located, cause no_track.

    ``total`` is asserted non-zero first: an empty session would satisfy "every row
    reads no_track" by having no rows. No row names a state, a candidate or a guess
    (D-176, D-09).
    """
    built = _ingest_trackless(tmp_path)
    rows, total, offset = [], None, 0
    with client_over(built["db"], tmp_path / "client") as client:
        while total is None or offset < total:
            response = client.get(f"/sessions/1/networks?limit=200&offset={offset}")
            assert response.status_code == 200, response.text
            body = response.json()
            total = body["total"]
            if not body["rows"]:
                break
            rows.extend(body["rows"])
            offset += len(body["rows"])
    assert total > 0
    assert len(rows) == total
    for row in rows:
        g = row["geo"]
        assert (g["kind"], g["cause"]) == ("unknown", "no_track")
        assert g["code"] is None and g["name"] is None and g["candidates"] == []
        assert g["radius_m"] is None and g["position_err_m"] is None


def test_geo_trackless_overrides_sighting_causes(tmp_path):
    """has_track false wins over the sighting causes, for every AP of the session."""
    built = _ingest_trackless(tmp_path)
    with queries._open(built["db"]) as con:
        (sid,) = con.execute("SELECT id FROM session").fetchone()
        aps = con.execute(
            "SELECT bssid, est_lat, est_lon, est_method FROM ap_session WHERE session_id = ?",
            (sid,),
        ).fetchall()
        sighted = con.execute(
            "SELECT count(DISTINCT mac) FROM sighting WHERE session_id = ? AND kind = 'ap'",
            (sid,),
        ).fetchone()[0]
        classify = queries._geo_classifier(con, sid)
        causes = {classify(*ap)["cause"] for ap in aps}
    # Anti-vacuity: the session has APs, some of them sighted as APs, so both sighting
    # causes WOULD be reachable if has_track were not checked first.
    assert aps and sighted > 0
    assert causes == {"no_track"}


def test_geo_lifespan_warms_the_boundary_load(tmp_path):
    """Pitfall 3: the boundary file is parsed at server start, never inside a request."""
    built = _ingest_trackless(tmp_path)
    geo.load.cache_clear()
    try:
        client = client_over(built["db"], tmp_path / "client")
        assert geo.load.cache_info().currsize == 0, "create_app must not load"
        with client:
            assert geo.load.cache_info().currsize == 1
    finally:
        geo.load()


def test_geo_import_has_no_load_side_effect():
    """``import backend.app`` reads no boundary file: the load belongs to the lifespan."""
    code = (
        "import backend.app\n"
        "from backend import geo\n"
        "print(geo.load.cache_info().currsize)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin:/bin"},
    )
    assert result.stdout.strip() == "0", result.stderr


def test_geo_trackless_detail_reads_no_track(tmp_path):
    """Over HTTP: a trackless session's detail carries has_track false AND no_track (D-176)."""
    built = _ingest_trackless(tmp_path)

    with client_over(built["db"], tmp_path / "client") as client:
        response = client.get("/sessions/1")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["card"]["has_track"] is False, body["card"]
    assert body["track_states"] == {
        "kind": "no_track",
        "entries": [],
        "fixes": None,
        "near_boundary_fixes": None,
        "outside_fixes": None,
        "tolerance_m": None,
    }, body["track_states"]
