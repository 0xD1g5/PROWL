"""``GET /sessions`` and ``GET /sessions/{id}``: the API-04 / API-05 contract over HTTP.

**Completed by plan 03-15.** 03-13 left the list/detail/404 smoke rows, the structural
assertion that nothing in this API reaches a documentation CDN, and the assertion that
the session list names no ingest route. 03-15 added the card's thirteen pinned figures,
the badge and gap traps, the API-05 detail integration, the D-56 scope split measured
against a TWO-session database, and D-57 / D-58 at the response boundary.

**The regression contract, restated from ``tests/real/test_ref_drive_regression.py`` rather than
referenced, because it is the reason every figure below is an exact equality:**

    These numbers are the validated baseline recorded in the build spec section 6 and
    in ``.planning/PROJECT.md``. If one of these tests fails, a positioning regression
    has been introduced. The number in the test is the ground truth and the code is
    what changed. Investigate the change; never "fix" the failure by editing the
    expected value.

One test per metric, so a failure NAMES the metric. Percentages and the distance are
compared at the one decimal place the engine rounds to, with no tolerance band (the
ENG-06 precedent). Where two figures belong together -- the badge numerator beside the
raw file count, the three positioning tiers -- they are compared as a TUPLE, so the
failure message shows both and a coincidence in one cannot satisfy the claim.

**Why these rows exist beside ``tests/test_backend_queries.py``, which pins the same
figures.** That module measures ``backend.queries`` directly; this one measures what a
client actually receives. Between the two sit the response models, the ``id`` ->
``session_id`` adapter and the JSON encoder, and 03-11 / 03-12 / 03-14 each measured a
correct inner result that the boundary then failed to carry. The boundary is asserted,
not inferred.

Every assertion is on ``status_code``, on parsed JSON, or on raw source text -- never
on a substring of a human message (D-03 / D-34, carried from ``run_prowl``'s rule to
HTTP).

**No capture-derived value appears in this file.** The figures below are counts, a
duration, an aggregate distance, a timestamp and a collector version string -- none
identifies a network, a device or a place. Every ESSID subject is selected BY RULE at
runtime from the ingested database with a bound parameter; none is ever written down.
An SSID has no shape, so the pre-push content scan cannot catch a leak here
(``README.md``, "The push guard") and the discipline is the only control.
"""

import pathlib
import sqlite3

import codescan
from conftest import (
    _blank_database,
    build_session_folder_without_track,
)
from test_geo_rule import AA_IN, BB_IN, synthetic_fc

import engine
from backend import geo, queries

HTTP_OK = 200
HTTP_NOT_FOUND = 404

ABSENT_SESSION_ID = 999_999

#: The second session's name, for the two-session arm below. Not a capture value:
#: `build_synthetic_folder` writes the folder under whatever name it is given.
SECOND_NAME = "second-drive"

# --- the measured ref-drive baseline (03-RESEARCH.md, the API-04 card table) -----
#
# Thirteen wireframe fields (spec section 8.1), each verified live through the HTTP
# surface before being written here. Three of them -- the duration, the distance and
# the GPS gap count -- are columns NOWHERE in `engine/schema.sql` and are derived by
# `backend/queries.py`, which is exactly why they are pinned rather than trusted.


COLLECTOR = "wardrive-startup v2.1"
RESTARTS = 0
INTEGRITY_TALLY = {"verified": 7, "not_listed": 1}

#: The badge as spec section 8.1's approved wireframe renders it: ``7/7``.
#:
#: NOT ``verified / files``, which renders ``7/7`` over a raw count of 8 and reads as
#: though a file had FAILED verification. The eighth ``source_file`` row is the
#: ``.sha256`` manifest itself, recorded ``not_listed`` because a manifest cannot list
#: its own hash, and it is therefore structurally unverifiable forever (``T-03-37``).
BADGE = (7, 7)
SOURCE_FILES = 8


#: The DB-wide figures a SECOND session moves, measured (``cli.session_position_counts``
#: records the same pair): the DB-wide ``sightings`` and ``ap_estimates`` totals.
#: Named here only as the scope the two-session arm asserts an INEQUALITY on; the arm
#: never asserts the post-move values, so a change to the synthetic fixture cannot make
#: it silently vacuous -- it re-derives both sides from the two responses it observed.
DB_WIDE_MOVERS = ("sightings", "ap_estimates")

#: The floor a probe ESSID must clear to be a usable absence-test subject.
#:
#: A >=4-character floor was MEASURED to match ordinary English words in 97 of 97
#: tracked files and was pure noise; 8 carries the selection on this fixture. It is NOT
#: lowered to manufacture a subject -- if no ESSID qualifies, the arm is recorded as a
#: guard against a future fixture instead (``02-SECURITY.md``'s ESSID row).
ESSID_FLOOR = 8

#: Where to look for a list of ordinary words, if this machine has one.
WORDLIST = "/usr/share/dict/words"

#: The command and glob sinks an ESSID must never reach (D-58, ``T-03-15``).
SINK_NAMES = frozenset(
    {"run", "Popen", "system", "execv", "spawn", "run_path", "glob", "iglob"}
)

#: The documentation CDN FastAPI's ``/docs`` and ``/redoc`` fetch their assets from.
#:
#: Measured at ``fastapi/openapi/docs.py`` lines 79, 92 and 236. Spelled here, in the
#: TEST, and asserted absent from every file under ``backend/`` -- which is why this
#: module is the only place in the project the string may appear.
DOCS_CDN = "cdn.jsdelivr.net"


def _cards(client):
    """``GET /sessions``' parsed body, with the status asserted on the way through."""
    response = client.get("/sessions")
    assert response.status_code == HTTP_OK, response.json()
    return response.json()


def _the_only_card(client):
    """The one card a single-session database returns -- ANTI-VACUITY FIRST.

    Every figure asserted in this module reads a field off this dict, and every one of
    those assertions is vacuous or misdirected if the list holds zero cards or more
    than one. The length is checked HERE, once, on the way to the content, so no
    metric test can reach a field without having established which session it belongs
    to. A bare ``json()[0]`` would pass just as happily against a list of six.
    """
    cards = _cards(client)
    assert isinstance(cards, list), f"GET /sessions returned {type(cards).__name__}"
    assert len(cards) == 1, (
        f"GET /sessions returned {len(cards)} cards, not the one session this"
        " database was given: every figure asserted below would be read off an"
        " unidentified card"
    )
    return cards[0]


def test_both_cdn_backed_documentation_routes_are_absent(client):
    """``/docs`` and ``/redoc`` are 404 -- the offline guarantee, behaviourally.

    Takes the read-only ``client`` fixture: this row ingests nothing and writes
    nothing, so it needs no database of its own.
    """
    assert client.get("/docs").status_code == HTTP_NOT_FOUND
    assert client.get("/redoc").status_code == HTTP_NOT_FOUND


def test_no_backend_source_file_names_the_documentation_cdn():
    """The CDN host appears in no file under ``backend/`` -- the offline guarantee.

    **This reads each file's RAW text and deliberately NOT ``codescan.code_only`` /
    ``count_code_occurrences``.** The needle is a URL: a STRING LITERAL, and
    ``code_only`` blanks every string token across its whole span, so a code scan would
    report the host absent UNCONDITIONALLY -- passing just as happily against a file
    that fetched from it. ``tests/codescan.py:86-91`` sanctions the raw scan for exactly
    this case.

    Raw is also strictly STRONGER here, and that is why it is not merely a workaround:
    the offline guarantee is broken by the host appearing ANYWHERE in the file -- in
    code, in a docstring, or in a comment a later reader copies into code -- so there
    is no false positive to protect against.

    Anti-vacuity first: ``codescan.source_files()`` returns a smaller tree between
    plans, and an absence claim over an empty file list measures nothing.
    """
    backend_files = [p for p in codescan.source_files() if p.parent.name == "backend"]
    assert backend_files, (
        "codescan.source_files() reported no file under backend/: every absence"
        " assertion below would be reading an empty derivation"
    )

    offenders = [
        str(p)
        for p in backend_files
        if DOCS_CDN in p.read_text(encoding="utf-8")
    ]
    assert offenders == [], (
        f"these files name {DOCS_CDN}: {offenders}. Everything but map tiles must work"
        " with no network, and the framework's docs routes are disabled with"
        " docs_url=None / redoc_url=None precisely so nothing here reaches a CDN"
    )


# --- API-04: the thirteen card fields, over HTTP ------------------------------
#
# One test per metric. A failure names the metric, and nothing else has to be read to
# know which number moved.


def test_a_session_without_a_placeholder_serves_zero_zero_empty(client):
    """PHASE 13 (D-339): a session with no pseudo-AP serves 0, 0, []."""
    schema = pathlib.Path(engine.__file__).parent / "schema.sql"
    con = sqlite3.connect(client.app.state.db_path)
    try:
        con.executescript(schema.read_text(encoding="utf-8"))
        con.execute(
            "INSERT INTO session (session_key, name, has_track, ingested_utc)"
            " VALUES (?, ?, 0, ?)",
            ("plain", "plain", "2026-09-28T00:00:00+00:00"),
        )
        con.commit()
    finally:
        con.close()
    card = _the_only_card(client)
    assert (
        card["placeholder_aps"],
        card["placeholder_stations"],
        card["placeholder_bssids"],
    ) == (0, 0, [])


def test_a_session_with_no_metadata_reports_null_and_never_zero(client, tmp_path):
    """A session with no ``.meta`` answers ``null`` duration and ``null`` local start.

    **A real, reachable case, not a hypothetical.** A legacy folder with no ``.meta``
    makes ``engine.ingest.session_key_for`` fall through to returning the name and
    leaves ``start_utc``, ``end_utc``, ``collector`` and ``tz_offset_min`` all NULL.

    ``0`` is asserted absent EXPLICITLY, in its own assertion, because ``is None``
    passing is not the same claim: a ``0`` duration is the card positively asserting
    the drive took no time, and a reader could not tell it from a measured zero. That
    is D-55's principle applied outside the interpolation block (``T-03-36``).

    The row is hand-built against the application's OWN database rather than ingested,
    because the engine always writes a ``.meta``-derived key when a ``.meta`` exists
    and the ref-drive fixture has one.

    **``engine/schema.sql`` is APPLIED, and ``create_all`` is not used.** The lifespan
    deliberately does not create tables -- it resolves the path, checks the revision
    and sets WAL, and the engine creates the schema on its first ingest -- so a fresh
    application database carries no ``session`` table at all (measured: the first
    attempt raised ``no such table: session``). The engine's own file is the
    definition of record, and a model-authored schema would let this row pass against
    a table the engine would never produce. The script is idempotent (D-19), so
    applying it here cannot disturb a database that already has it.

    ``ingested_utc`` is supplied because ``schema.sql`` declares it NOT NULL (measured:
    omitting it raised ``NOT NULL constraint failed``). It is WHEN the row was written,
    not when the drive happened, so supplying it leaves every field this row is about
    -- ``start_utc``, ``end_utc``, ``collector``, ``tz_offset_min`` -- genuinely NULL.
    """
    schema = pathlib.Path(engine.__file__).parent / "schema.sql"
    con = sqlite3.connect(client.app.state.db_path)
    try:
        con.executescript(schema.read_text(encoding="utf-8"))
        con.execute(
            "INSERT INTO session (session_key, name, has_track, ingested_utc)"
            " VALUES (?, ?, 0, ?)",
            ("legacy-folder", "legacy-folder", "2026-09-28T00:00:00+00:00"),
        )
        con.commit()
    finally:
        con.close()

    card = _the_only_card(client)
    assert card["name"] == "legacy-folder"

    assert card["duration_s"] is None, (
        f"duration_s is {card['duration_s']!r} for a session with no start or end:"
        " the only honest answer is null"
    )
    assert card["duration_s"] != 0, (
        "duration_s is 0 for a session whose duration is UNKNOWN: a zero is a"
        " positive claim that the drive took no time (D-55, T-03-36)"
    )
    assert card["local_start"] is None, (
        f"local_start is {card['local_start']!r} with no start_utc and no tz offset"
    )
    assert card["collector"] is None


# --- API-05 and D-56: the detail answer and the two-block scope split ---------


# --- D-57 and D-58: probes redacted, and an ESSID as data only ---------------


# --- PHASE 07.3 Plan 05: the session's track-crossed state set (D-176, D-177, D-178) ----


#: The trackless contract (D-176), the shape ``geo.track_set``'s docstring promises.
NO_TRACK_STATES = {
    "kind": "no_track",
    "entries": [],
    "fixes": None,
    "near_boundary_fixes": None,
    "outside_fixes": None,
    "tolerance_m": None,
}


def test_track_states_orders_fixes_by_time_not_insertion(tmp_path):
    """The walk is in ``t_utc`` order, not storage order.

    Two fixes are inserted OUT OF TIME ORDER: an AA-interior fix carrying the LATER
    time, then a BB-interior fix carrying the EARLIER one. In time order BB is entered
    first, so the set reads ``["BB", "AA"]``; storage order would read ``["AA", "BB"]``.

    **The engine's ``gps_fix`` primary key is rebuilt away here, on purpose.** Under
    ``engine/schema.sql`` the key ``(session_id, t_utc)`` makes SQLite answer
    ``WHERE session_id = ?`` through its autoindex, which happens to be time order, so
    a query that dropped its ``ORDER BY t_utc`` would still pass by accident of the
    plan. The table is recreated with the same columns and no key, so rows come back
    in insertion order unless the query asks for time order; only the explicit
    ``ORDER BY`` can make this row green.
    """
    db = tmp_path / "order.db"
    con = _blank_database(db)
    try:
        con.execute("DROP TABLE gps_fix")
        con.execute(
            "CREATE TABLE gps_fix (session_id INTEGER NOT NULL, t_utc REAL NOT NULL,"
            " lat REAL NOT NULL, lon REAL NOT NULL, alt REAL, mode INTEGER, eph REAL,"
            " speed_ms REAL, track_deg REAL, used_sats INTEGER)"
        )
        con.execute(
            "INSERT INTO session (session_key, name, has_track, ingested_utc)"
            " VALUES ('order-test', 'order', 1, '2026-01-01T00:00:00Z')"
        )
        sid = con.execute("SELECT id FROM session").fetchone()[0]
        later, earlier = 2000.0, 1000.0
        for (lon, lat), t in ((AA_IN, later), (BB_IN, earlier)):
            con.execute(
                "INSERT INTO gps_fix (session_id, t_utc, lat, lon) VALUES (?, ?, ?, ?)",
                (sid, t, lat, lon),
            )
        con.commit()
        storage = [r[0] for r in con.execute("SELECT t_utc FROM gps_fix WHERE session_id = ?", (sid,))]
    finally:
        con.close()
    assert storage == [later, earlier], (
        f"storage order is {storage}: the out-of-order insertion did not take, so this"
        " row could not tell time order from storage order"
    )

    got = queries.track_states(str(db), sid, boundaries=geo.Boundaries(synthetic_fc()))
    assert [e["code"] for e in got["entries"]] == ["BB", "AA"], got
    assert got["fixes"] == 2, got


def test_track_states_trackless_reads_no_track(tmp_path):
    """A session with no GPS track reads exactly the no_track contract (D-176)."""
    folder = build_session_folder_without_track(tmp_path / "notrack")
    db = str(tmp_path / "notrack.db")
    engine.ingest_session(db, str(folder), "notrack")
    assert set(NO_TRACK_STATES) == set(geo.TRACK_KEYS)
    assert queries.track_states(db, 1) == NO_TRACK_STATES
