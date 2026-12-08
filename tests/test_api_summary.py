"""``GET /summary``: SESS-01's metric row over HTTP, DB-WIDE (D-05..D-08).

**The regression contract, restated from ``tests/real/test_ref_drive_regression.py`` rather than
referenced, because it is the reason every figure below is an exact equality:**

    These numbers are the validated baseline recorded in the build spec section 6 and
    in ``.planning/PROJECT.md``. If one of these tests fails, a positioning regression
    has been introduced. The number in the test is the ground truth and the code is
    what changed. Investigate the change; never "fix" the failure by editing the
    expected value.

**Why these rows exist beside ``tests/test_backend_queries.py``.** That module measures
``backend.queries`` directly; this one measures what a CLIENT actually receives. Between
the two sit ``schemas.Summary`` and the JSON encoder, and plans 03-11, 03-12 and 03-14
each measured a correct inner result that the boundary then failed to carry. So any
``queries.summary`` UNIT assertion belongs in ``test_backend_queries.py`` and every row
here goes through the HTTP surface. The boundary is asserted, not inferred.

**Why this endpoint exists at all.** The browser could have summed the cards
``GET /sessions`` already returns. Doing so would count an AP seen on three drives
three times -- the engine deduplicates ``ap`` and ``client`` across sessions (D-06) --
and would render a database total as a session figure, which is ``T-02-15``, the
failure this project's core value exists to prevent. Scoping any query in
``queries.summary`` with ``WHERE session_id = ?`` IS that mutation performed
deliberately.

**Which row catches that mutation, and which cannot.** It is
``test_unique_counts_do_not_double_count_across_sessions``, and ONLY that one: its
database holds two sessions, so the DB-wide and session-scoped answers differ there.
Every other row in this module runs against the shipped single-session fixture, whose
one session has ``id = 1``, so ``WHERE session_id = 1`` returns exactly the DB-wide
figures and the mutation is undetectable however many numbers those rows pin.
**Measured, not reasoned:** plan 05-03 applied the mutation and the module stayed
GREEN until the two-session ``DOUBLED`` arm was added. A row cannot be made a
detector by wanting it to be one; it needs a database where the two answers disagree.

**The same caution applies to "empty".** Three shapes of empty database reach this
module and only the third executes any SQL -- see
``test_summary_on_empty_database_is_zeros``, where deleting the ``or 0`` guards was
also measured GREEN against the first two arms.

Every assertion is on ``status_code`` or on parsed JSON -- never on a substring of a
human message (D-03 / D-34, carried from ``run_prowl``'s rule to HTTP). Related figures
are compared as TUPLES, so a failure shows every member and a coincidence in one cannot
satisfy the claim.

No capture-derived value appears in this file: every figure below is a count or a
percentage, and none identifies a network, a device or a place.
"""


from conftest import (
    _assert_two_sessions_share_every_bssid,
    _blank_database,
    build_session_folder_without_track,
    build_shared_bssid_two_session_db,
    build_synthetic_folder,
    client_over,
)

import engine
from backend import limits

HTTP_OK = 200

# --- the measured ref-drive baseline, taken live through GET /summary -----------
#
# Every one of these already appears in the suite under a SESSION scope
# (`tests/real/test_api_sessions_real.py`: APS, CLIENTS, TIERS, PERCENT_LOCATED, PCT_TIERS).
# On the shipped single-session fixture the DB-wide and session-scoped figures
# necessarily coincide, which is exactly why V-03 below builds a SECOND session:
# the coincidence is what would otherwise let a session-scoped `/summary` pass.

#: One ingested session. The DB-wide count, not a per-session anything.
SESSIONS = 1


#: The SAME three totals over the TWO-session database V-03 builds, measured:
#: exactly twice the single-session figures, because that database is one drive
#: ingested twice (the invented large session since 30-16, D-783; re-pinned). These are the only figures in this module that a
#: session-scoped `/summary` could not also produce, and asserting them is what
#: makes the `WHERE session_id = ?` mutation detectable AT ALL -- see the note on
#: `test_summary_matches_ref_totals`.
DOUBLED = (11156, 9706, 508)

#: The single-session and DISTINCT figures of that two-session database (the invented
#: large session, D-783): (sightings, track, interp) for one session, and the
#: (aps, clients) ``/summary`` must report once deduplicated.
INVENTED_SINGLE = (5578, 4853, 254)
INVENTED_UNIQUE = (2603, 600)


#: The fourteen keys the frontend's `SummaryRow` binds. UPDATED BECAUSE THE CONTRACT
#: MOVED, NOT TO MAKE A TEST PASS (D-313): `sessions_without_track` joined the nine.
#: UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (Phase 17 revision 1):
#: `snapshots_kept` joined, the retention the delete dialog footnote shows. Named as a set so a dropped
#: field (V-04's falsification drops `pct_interp`) fails on the CONTRACT rather
#: than on a `KeyError` three assertions later.
KEYS = {
    "sessions",
    "aps",
    "clients",
    "sightings",
    "track",
    "interp",
    "gps_coverage",
    "pct_track",
    "pct_interp",
    "sessions_without_track",
    "snapshots_kept",
    # UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (24-08): Kismet's own
    # GPS fix tier (`native`, `pct_native`) and the capture families present
    # (`collector_kinds`) joined /summary.
    "native",
    "pct_native",
    "collector_kinds",
}


#: D-08's answer for any of the three empty shapes, spelled once. A DERIVED zero
#: -- a real count over an empty set -- and never D-55's invented zero, which is
#: why the metric row renders it instead of hiding.
ZEROS = {
    "sessions": 0,
    "aps": 0,
    "clients": 0,
    "sightings": 0,
    "track": 0,
    "interp": 0,
    "gps_coverage": 0.0,
    "pct_track": 0.0,
    "pct_interp": 0.0,
    # UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-313).
    "sessions_without_track": 0,
    # UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (Phase 17 revision 1).
    "snapshots_kept": limits.SNAPSHOTS_KEPT,
    # UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (24-08): derived zeros,
    # and an empty family list, matching the pct_* zero convention above.
    "native": 0,
    "pct_native": 0.0,
    "collector_kinds": [],
}


def _assert_zeros(response, shape):
    """Assert one ``/summary`` response is 200 carrying D-08's derived zeros.

    The status is checked STANDALONE and BEFORE the body is touched, because 404 and
    a body of zeros are different failures and a combined assertion would not say
    which one happened. The ``None`` sweep is separate from the equality for the same
    reason: ``null`` and a wrong number are different defects, and ``{...} == {...}``
    reports only that they differ.
    """
    assert response.status_code == HTTP_OK, (
        f"/summary answered {response.status_code} on {shape}. An empty database is"
        " a real answer, not a bad request (D-08, D-54/D-71)"
    )
    body = response.json()
    assert set(body) == KEYS, f"/summary on {shape} returned keys {sorted(body)}"
    nulls = sorted(k for k, v in body.items() if v is None)
    assert nulls == [], (
        f"{nulls} arrived as null on {shape}. SQLite's sum() returns NULL over zero"
        " rows; the `or 0` guards in queries.summary are what turn that into D-08's"
        " honest zero"
    )
    assert body == ZEROS, f"/summary on {shape} is {body}"


def test_summary_on_empty_database_is_zeros(client, tmp_path):
    """V-02. An empty database answers 200 with real zeros -- not 404, not ``null``.

    D-08: these are DERIVED zeros, a genuine count over an empty set, so the metric
    row renders them rather than hiding.

    **"Empty" has THREE distinct shapes here and this row asserts all three, because
    only the LAST one reaches the SQL.** Measured during plan 05-03: no file at all
    and a file with no ``session`` table both return at ``queries.summary``'s absence
    ladder, before a single ``SELECT`` is issued -- and the client fixture's database
    is the SECOND of those (the lifespan creates the file but stamps no tables), so a
    row that stopped there would never execute the aggregate. The third arm builds
    the schema and leaves it unpopulated, which is the only shape where SQLite's
    ``sum()`` over zero rows can return NULL.

    **Falsification (performed, plan 05-03): delete the ``or 0`` guards in
    ``queries.summary``. The first two arms stay GREEN -- they never reach the SQL --
    and the THIRD goes RED**, because the aggregate returns ``(0, None, None)`` and
    ``_pct`` raises on it. The guards are load-bearing, and this arm is what proves
    the claim is not vacuous.
    """
    _assert_zeros(client.get("/summary"), "a database file the lifespan never stamped")

    absent = tmp_path / "does-not-exist.db"
    with client_over(absent, tmp_path / "absent-app") as absent_client:
        _assert_zeros(absent_client.get("/summary"), "a nonexistent database path")

    schemad = tmp_path / "schemad.db"
    _blank_database(schemad).close()
    with client_over(schemad, tmp_path / "schemad-app") as schemad_client:
        _assert_zeros(
            schemad_client.get("/summary"), "a stamped but unpopulated database"
        )


def test_unique_counts_do_not_double_count_across_sessions(tmp_path):
    """V-03 / D-06. ``aps`` is a DISTINCT DB-wide count, never the sum of the cards.

    **This row is also the module's T-02-15 detector, because it is the only one whose
    database has two sessions to disagree about.** ``DOUBLED`` pins ``sightings`` /
    ``track`` / ``interp`` at exactly twice the single-session figures, so scoping any
    query in ``queries.summary`` with ``WHERE session_id = ?`` turns this RED --
    the falsification plan 05-03 assigned to V-01, where it was measured to be
    structurally incapable of failing (see that row's docstring).

    Two sessions of the SAME invented drive (D-783), every BSSID shared. A `/summary`
    that summed the cards would answer twice the distinct count.

    **The anti-vacuity arm is ``_assert_two_sessions_share_every_bssid`` and it runs
    FIRST, before the inequality.** Without it the inequality could hold for entirely
    the wrong reason -- a second ingest that silently failed leaves one session, whose
    single card trivially cannot exceed the DB-wide count, and the row would pass
    while measuring nothing. The arm is conftest's, not a local copy: two definitions
    of "these two sessions really do share their BSSIDs" can disagree.

    Built with the plain builder and this test's OWN ``tmp_path`` rather than the
    module-scoped fixture, per conftest's builder+fixture rule.
    """
    db = build_shared_bssid_two_session_db(tmp_path / "shared")

    _assert_two_sessions_share_every_bssid(db)

    with client_over(db, tmp_path / "app") as client:
        summary = client.get("/summary")
        sessions = client.get("/sessions")
    assert (summary.status_code, sessions.status_code) == (HTTP_OK, HTTP_OK)

    cards = sessions.json()
    assert len(cards) == 2, (
        f"GET /sessions returned {len(cards)} cards over a database built to hold"
        " two; the inequality below would be measuring one session against itself"
    )

    card_sum = sum(card["aps"] for card in cards)
    card_client_sum = sum(card["clients"] for card in cards)
    body = summary.json()

    assert (body["aps"], body["clients"]) < (card_sum, card_client_sum), (
        f"/summary reports {(body['aps'], body['clients'])} unique APs/clients while"
        f" the cards sum to {(card_sum, card_client_sum)}. Equality here means the"
        " DB-wide counts were computed by summing session figures, which counts an"
        " AP seen on two drives twice (D-06)"
    )
    assert (body["aps"], body["clients"]) == INVENTED_UNIQUE, (
        f"a second ingest of the same drive moved the DISTINCT counts to"
        f" {(body['aps'], body['clients'])}; deduplication means they must stay"
        f" at {INVENTED_UNIQUE}"
    )

    # The T-02-15 arm. Sightings are NOT deduplicated -- the same drive ingested
    # twice really does hold twice the rows -- so these three figures are the ones
    # a session-scoped query would get wrong, and the only ones in this module that
    # can tell a DB-wide `/summary` from a session-scoped one.
    assert (body["sightings"], body["track"], body["interp"]) == DOUBLED, (
        "DB-wide sighting totals over a TWO-session database are"
        f" {(body['sightings'], body['track'], body['interp'])}, expected"
        f" {DOUBLED}. Getting the single-session figures"
        f" {INVENTED_SINGLE} here means queries.summary is scoped to one"
        " session and is reporting it as a database total -- T-02-15"
    )


def test_summary_counts_trackless_sessions_over_http(tmp_path):
    """D-313. ``sessions_without_track`` crosses the HTTP boundary as an int.

    One synthetic session ingested WITH its track and one ingested from the
    trackless builder's folder: the answer is 1 of 2. The AP arm rules out the
    builder's documented silent-empty ingest standing in for a trackless one.
    """
    db = tmp_path / "mixed.db"
    engine.ingest_session(str(db), str(build_synthetic_folder(tmp_path / "synth")), "synth")
    notrack = build_session_folder_without_track(tmp_path / "notrack")
    engine.ingest_session(str(db), str(notrack), "notrack")

    with client_over(db, tmp_path / "app") as client:
        summary = client.get("/summary")
        sessions = client.get("/sessions")
    assert (summary.status_code, sessions.status_code) == (HTTP_OK, HTTP_OK)
    cards = sessions.json()
    assert sorted((c["has_track"], c["aps"] > 0) for c in cards) == [
        (False, True),
        (True, True),
    ], f"cards are {[(c['has_track'], c['aps']) for c in cards]}"

    body = summary.json()
    assert set(body) == KEYS
    assert (body["sessions"], body["sessions_without_track"]) == (2, 1)
