"""``GET /networks/{bssid}``: the API-07 contract over HTTP.

**Completed by plan 04-07.** 04-06 delivered ``queries.network_detail`` and the four
response models and deliberately shipped no test row, recording plainly that the
single-session ref-drive fixture makes every cross-session behaviour of that function
UNMEASURABLE. This module wires the route's rows, including the two arms this phase
built fixtures for: the observations ARRAY over a genuine second session, and the
per-session error RADIUS over a second session whose track was perturbed so the two
radii actually differ.

**The measurement limits, stated before any green is read.** ref-drive has one session,
so a green run over it proves the array has ONE element and nothing about its shape.
And research measured that even a byte-duplicate two-session database cannot catch a
dropped ``session_id`` in the error-radius join -- the unscoped join returns 106 rows
with ZERO ambiguity there, indistinguishable from the correct form. The last two rows
below use ``build_two_session_db`` and ``build_perturbed_two_session_db`` for exactly
those two reasons, and each row's docstring says why a cheaper fixture would not do.

One test per property, so a failure NAMES the property. Every assertion is on
``status_code``, on parsed JSON, or on a figure read from the very database the
endpoint served -- never on a substring of a human message (D-03 / D-34).

**Every candidate set is asserted NON-EMPTY before any property is asserted over its
members.** A derivation that silently returns nothing makes every loop below pass by
executing none of its assertions, which is the shape this project's anti-vacuity rule
exists to refuse.

**No capture-derived value appears in this file.** Every figure below is a count.
Every BSSID, MAC and ESSID subject is selected BY RULE at runtime from the ingested
database with a bound parameter; none is ever written down. The one address literal
this module could have needed -- an absent BSSID for the 404 arm -- is imported from
``conftest.SYNTHETIC_BSSIDS`` instead, so not even a documentation-range address is
spelled here. An SSID has no shape, so the pre-push content scan cannot catch a leak
in this file (``README.md``, "The push guard") and the discipline is the only control (D-58).
"""

import ast
import re
import sqlite3
import statistics

import codescan
import pytest
from conftest import (
    SYNTHETIC_BSSIDS,
    _blank_database,
    _insert_ap,
    _insert_client,
    _seed_session_and_run,
    beacon_frame,
    build_cross_session_radius_db,
    build_perturbed_two_session_db,
    build_pqc_contradiction_db,
    build_shared_bssid_two_session_db,
    build_two_session_db,
    client_over,
    synthetic_bssid,
)
from test_beacon_store import BASE, T0, TZ, US, build_session

import engine
import prowl_beacons
from backend import pqc, queries

HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_UNPROCESSABLE = 422

#: The module whose handler signatures the D-70 census reads, and whose text the same
#: row scans. Named once so the anti-vacuity arm can assert the census actually
#: reached THIS file rather than an empty tree.
CENSUS_SUBJECT = "backend/app.py"

#: AMENDED BY PHASE 07 (D-125). Original wording, preserved verbatim:
#:
#:     The three parameter-name stems a probe-unredaction affordance would have to be
#:     spelled with. D-70 forbids all of them over HTTP in this phase; Phase 07 --
#:     "Network Table Detail and Redaction" -- owns the affordance and will add it
#:     under review.
#:
#: What is true now: Phase 07 added it. ONE parameter carrying one of these stems
#: exists -- ``reveal_probes`` -- declared by ONE handler, ``get_network``. The stems
#: are unchanged; the census below pins that exact set and exact code counts instead
#: of an absence.
REDACTION_PARAMETER_STEMS = ("reveal", "redact", "unredact")

#: The one sanctioned probe-reveal parameter name (D-125), and the handler that alone
#: may declare it.
REVEAL_PARAMETER = "reveal_probes"
REVEAL_HANDLER = "get_network"

#: Exact occurrences of each stem in the CODE of ``backend/app.py`` (comments and
#: docstrings excluded): ``reveal_probes: bool = False`` and ``not reveal_probes``
#: carry ``reveal`` twice; ``redact_probes=`` carries ``redact`` once. A deliberate
#: contract, measured -- revised consciously and recorded, never nudged (D-37).
EXPECTED_STEM_CODE_COUNTS = {"reveal": 2, "redact": 1, "unredact": 0}

#: AMENDED BY PHASE 07 (D-125). Original wording, preserved verbatim:
#:
#:     The three plausible spellings a caller might TRY, sent as
#:     ``?reveal_probes=true``, ``?redact_probes=false`` and ``?redacted=false``. The
#:     endpoint must answer all three byte-identically to a plain request, which is
#:     what proves there is no such parameter to FIND rather than merely none
#:     documented.
#:
#: What is true now: ``?reveal_probes=true`` is the one opt-in and DOES change the
#: body, so it moved out of this set into ``REVEAL_PARAM``. Every spelling that does
#: NOT ask for names -- the false spellings of the real parameter, and the two
#: look-alike names that do not exist -- must still answer byte-identically to a
#: plain request. Pairs, not a dict: ``reveal_probes`` appears three times, and the
#: rows send each pair ALONE, because the framework's last-value-wins handling of a
#: repeated key would hide all but one of them.
NON_REVEALING_PARAMS = (
    ("reveal_probes", "false"),
    ("reveal_probes", "0"),
    ("reveal_probes", "off"),
    ("redact_probes", "false"),
    ("redacted", "false"),
)

#: The canonical revealing spelling, and the pinned numeric alternate. FastAPI's bool
#: parsing accepts 1/true/on/yes as true; ``1`` is pinned so the accepted spellings are
#: a measured contract rather than an accident.
REVEAL_PARAM = ("reveal_probes", "true")
REVEAL_PARAM_NUMERIC = ("reveal_probes", "1")


#: ``build_two_session_db``'s synthetic session slices three APs out of the same
#: source CSV, all of them a SUBSET of ref-drive's, so exactly three BSSIDs end up with
#: two ``ap_session`` rows. Asserted rather than assumed: a builder that stopped
#: producing shared APs would make the two-session row pass by finding nothing.
SHARED_BSSID_COUNT = 3

#: The offline OUI table the engine ships.
OUI_TABLE = codescan.REPO / "engine" / "data" / "manuf"

#: A locally-administered documentation address, and the SAME address with that one
#: bit cleared. Taken from ``conftest.SYNTHETIC_BSSIDS`` and DERIVED rather than
#: written down, so this module spells no address literal at all: the second value is
#: computed by :func:`_without_locally_administered_bit` from the first.
#:
#: The pair is what lets the randomized-vendor row derive the engine's no-lookup
#: sentinel at RUNTIME and, in the same breath, prove the table is loaded and DOES
#: resolve real prefixes -- so the sentinel is a REFUSAL to look up rather than an
#: empty table answering everything the same way. One bit apart is the strongest form
#: of that control: nothing but the locally-administered bit differs between them.
LOCALLY_ADMINISTERED_PROBE = SYNTHETIC_BSSIDS[0]


def _client_over(db_path, tmp_path):
    """An UN-ENTERED client serving a database that already exists.

    ``build_client`` fixes the database at ``<tmp_path>/api.db``, which is right for
    a test that ingests through the route and wrong for the two rows below, whose
    whole subject is a database a 04-01 builder already produced. The path is passed
    to ``create_app`` as a startup value, never as a request field (D-48), and the
    caller enters it so the lifespan runs against that file rather than against a
    path assigned after the fact.

    The construction itself now lives in ``conftest.client_over``, because a second
    test module needs the same thing and two copies of "how a test points an app at
    a hand-built database" are two things that can disagree about whether the
    lifespan ran. This wrapper stays so the rows below read unchanged.
    """
    return client_over(db_path, tmp_path)


def _detail(client, bssid, **params):
    """One parsed detail body, with the 200 asserted on the way through."""
    response = client.get(f"/networks/{bssid}", params=params)
    assert response.status_code == HTTP_OK, response.json()
    return response.json()


def _one(db, sql, params=()):
    """The first column of the first row, or ``None`` when the query matched nothing."""
    row = db.execute(sql, params).fetchone()
    return None if row is None else row[0]


def _column(db, sql, params=()):
    """The first column of every matching row, as a list."""
    return [r[0] for r in db.execute(sql, params).fetchall()]


def _handler_parameters_by_function(path):
    """``{function name: its parameter names}`` for every module-level ``def`` in ``path``.

    Replaces Phase 04's ``_handler_parameter_names``, which returned two flat sets:
    once one reveal parameter is SANCTIONED (D-125), the census must say WHICH
    handler declares it, and a flat parameter set cannot. The caller still asserts
    the mapping is non-empty and holds a known handler with a known parameter before
    asserting anything about what it lacks -- a census that silently scanned nothing
    reads exactly like a clean bill of health.
    """
    tree = ast.parse((codescan.REPO / path).read_text(encoding="utf-8"))
    return {
        node.name: {arg.arg for arg in codescan._annotated_args(node.args)}
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }


def _observation_for(body, session_id):
    """The one observation of ``body`` belonging to ``session_id``."""
    matches = [o for o in body["observations"] if o["session_id"] == session_id]
    assert len(matches) == 1, [o["session_id"] for o in body["observations"]]
    return matches[0]


ZERO_BSSID = "00:00:00:00:00:00"
BROADCAST_BSSID = "FF:FF:FF:FF:FF:FF"
#: Measured on ref-drive (13-05 SUMMARY): stations filed under a placeholder BSSID.
REF_PLACEHOLDER_STATIONS = 23
REF_PLACEHOLDER_RANDOMIZED = 6
REF_PLACEHOLDER_PROBING_RANDOMIZED = 1
_PLACEHOLDER_SQL = "('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
STATION_KEYS = {
    "mac",
    "vendor",
    "randomized",
    "best_power",
    "packets",
    "first_seen_utc",
    "last_seen_utc",
    "probes",
    "mobile",
    "span_m",
}


def _planted(tmp_path, placeholder, stations):
    """A one-session database: a ``placeholder`` ap_session row (or none) and stations."""
    db_path = tmp_path / "planted.db"
    con = _blank_database(db_path)
    session_id, _run = _seed_session_and_run(con, "planted-13-09")
    if placeholder is not None:
        _insert_ap(con, session_id, placeholder, "")
    for index in range(stations):
        _insert_client(
            con,
            session_id,
            f"02:00:00:00:00:{index + 1:02X}",
            assoc_bssid=placeholder or ZERO_BSSID,
        )
    con.commit()
    con.close()
    return db_path, session_id


def test_placeholder_detail_on_a_blank_database_is_empty_and_other_unknowns_404(tmp_path):
    """D-342: only the two constants answer 200 without a row; other unknowns stay 404."""
    db_path = tmp_path / "blank.db"
    _blank_database(db_path).close()
    with client_over(db_path, tmp_path) as client:
        for bssid in (ZERO_BSSID, BROADCAST_BSSID):
            body = _detail(client, bssid)
            assert body["placeholder"] is True
            assert body["sessions"] == []
        missing = client.get("/networks/0E:00:0C:11:22:33")
        assert missing.status_code == HTTP_NOT_FOUND
        assert missing.json() == {
            "error": "no network with the requested bssid is in this database",
            "operand": "bssid",
            "tier": 2,
        }


def test_a_placeholder_row_without_stations_yields_one_empty_group(tmp_path):
    db_path, session_id = _planted(tmp_path, ZERO_BSSID, 0)
    with client_over(db_path, tmp_path) as client:
        body = _detail(client, ZERO_BSSID)
    assert body["placeholder"] is True
    (group,) = body["sessions"]
    assert group["session_id"] == session_id
    assert group["stations"] == []


def test_the_broadcast_bssid_answers_in_either_case_with_its_stations(tmp_path):
    db_path, _sid = _planted(tmp_path, BROADCAST_BSSID, 2)
    with client_over(db_path, tmp_path) as client:
        upper = _detail(client, BROADCAST_BSSID)
        lower = _detail(client, BROADCAST_BSSID.lower())
    assert upper == lower
    assert lower["bssid"] == BROADCAST_BSSID
    assert lower["placeholder"] is True
    (group,) = lower["sessions"]
    assert len(group["stations"]) == 2


def test_reveal_census_one_parameter_on_one_handler():
    """The D-70 census, AMENDED BY PHASE 07 (D-125): one parameter, one handler.

    *Original claim (Phase 04 arm 3):* no handler in ``backend/app.py`` declares any
    parameter carrying a redaction stem, and no stem occurs in its code at all.

    *What is true now.* (i) across EVERY handler, the set of stem-bearing parameter
    names is exactly ``{reveal_probes}``; (ii) the only handler declaring it is
    ``get_network``; (iii) the stem counts in the module's CODE are exact, so a
    second call site that turned redaction off would move a count even if it
    declared no parameter. The anti-vacuity controls are kept: the census must be
    shown to have scanned the real module and to SEE ``get_network``'s own ``bssid``.
    """
    by_function = _handler_parameters_by_function(CENSUS_SUBJECT)
    assert by_function, (
        f"the census scanned {CENSUS_SUBJECT} and found no module-level function at"
        " all: an empty scan finds no reveal parameter for the wrong reason"
    )
    assert REVEAL_HANDLER in by_function, (
        f"the census scanned {CENSUS_SUBJECT} without seeing {REVEAL_HANDLER}, so it"
        " is not reading the module under test"
    )
    assert "bssid" in by_function[REVEAL_HANDLER], (
        "the census did not see get_network's own bssid parameter, so it cannot be"
        " trusted to have seen a redaction parameter either"
    )

    stem_bearing = {
        parameter
        for parameters in by_function.values()
        for parameter in parameters
        if any(stem in parameter.lower() for stem in REDACTION_PARAMETER_STEMS)
    }
    assert stem_bearing == {REVEAL_PARAMETER}, (
        f"the redaction-stem parameters across {CENSUS_SUBJECT} are"
        f" {sorted(stem_bearing)}, not exactly [{REVEAL_PARAMETER!r}] (D-125)"
    )

    declaring = {
        function
        for function, parameters in by_function.items()
        if REVEAL_PARAMETER in parameters
    }
    assert declaring == {REVEAL_HANDLER}, (
        f"{REVEAL_PARAMETER} is declared by {sorted(declaring)}, not by"
        f" {REVEAL_HANDLER} alone (D-125)"
    )

    counts = {
        stem: codescan.count_code_occurrences(CENSUS_SUBJECT, stem)
        for stem in REDACTION_PARAMETER_STEMS
    }
    assert counts == EXPECTED_STEM_CODE_COUNTS, (
        f"the redaction stems occur {counts} times in the CODE of {CENSUS_SUBJECT}"
        f" (prose excluded), not the pinned {EXPECTED_STEM_CODE_COUNTS}: something"
        " beyond the one sanctioned site refers to redaction"
    )


def test_a_bssid_seen_in_two_sessions_returns_two_observations(tmp_path):
    """The observations ARRAY, over a real second session (D-68 / T-04-35).

    **Why not the ref-drive fixture.** It holds exactly ONE session, so every
    ``observations`` list built against it has exactly one element and a green run
    proves nothing whatever about the array's shape. This is the single cheapest
    fixture that CAN prove it: ``build_two_session_db`` is ref-drive plus the synthetic
    session in about 8 seconds, and the synthetic session's three APs are a SUBSET of
    ref-drive's -- which is what gives the assertion teeth. Two synthetic sessions would
    share every BSSID and prove less for more; the expensive 04-01 builders are
    reserved for the radius row below, which is the only thing they can prove that
    this cannot.

    The response is also asserted to carry NO top-level position at all. D-68's
    "never flattened to a single current position" is enforced at the SCHEMA level by
    ``NetworkDetail`` having no such field, but a schema is not a boundary: this
    states the absence where a caller would actually meet it.
    """
    built = build_two_session_db(tmp_path)
    with sqlite3.connect(built["db"]) as db:
        shared = _column(
            db,
            "SELECT bssid FROM ap_session GROUP BY bssid HAVING count(*) = 2"
            " ORDER BY bssid",
        )
    assert shared, (
        "no BSSID in the two-session database carries two ap_session rows, so this"
        " row would assert the array shape over nothing at all"
    )
    assert len(shared) == SHARED_BSSID_COUNT, (
        f"{len(shared)} BSSIDs carry two ap_session rows, not the"
        f" {SHARED_BSSID_COUNT} this pairing is built to produce: the synthetic"
        " session's APs are no longer a subset of ref-drive's"
    )

    bssid = shared[0]
    with _client_over(built["db"], tmp_path / "client") as client:
        body = _detail(client, bssid)

    # `est_lat` is spelled out rather than only iterated because it is the field
    # D-68 names, and a criterion that reads this file for the property should find
    # the property and not a loop variable.
    assert "est_lat" not in body, (
        "the detail body carries a top-level est_lat. A BSSID seen on two drives has"
        " TWO positions, so a single top-level one must have picked a winner"
        " silently -- which is the map lying about where something was"
    )
    flattened = [key for key in ("est_lat", "est_lon", "position") if key in body]
    assert not flattened, (
        f"the detail body carries top-level {flattened}: the per-session array was"
        " collapsed into a single position somewhere on this path"
    )

    observations = body["observations"]
    assert len(observations) == 2, (
        f"a BSSID with two ap_session rows returned {len(observations)}"
        " observation(s): the per-session array was collapsed"
    )
    assert len({o["session_id"] for o in observations}) == 2, (
        "the two observations carry the same session_id"
    )

    with sqlite3.connect(built["db"]) as db:
        for observation in observations:
            expected = db.execute(
                "SELECT security_class, best_power, est_method FROM ap_session"
                " WHERE bssid = ? AND session_id = ?",
                (bssid, observation["session_id"]),
            ).fetchone()
            assert expected is not None, (
                "an observation names a session_id that has no ap_session row for"
                " this BSSID"
            )
            assert (
                observation["security_class"],
                observation["best_power"],
                observation["est_method"],
            ) == tuple(expected), (
                "an observation's figures are not its OWN session's row: a"
                " per-session value was attributed across sessions"
            )


def test_each_observations_error_radius_is_scoped_to_its_own_session(tmp_path):
    """Each observation reports its OWN session's measured radius (D-78 / T-04-34).

    Two sessions really did interpolate this access point, they really did measure
    different radii for it, and each observation comes back carrying its own -- read
    against that session's database row with a bound parameter. That is the property
    an operator cares about, over a real capture rather than a hand-built database,
    and it is what this row asserts.

    **What this row does NOT do, measured rather than assumed, because the record
    said otherwise.** It does not catch the deletion of ``AND session_id = ?`` from
    the candidate query. D-78, ``04-RESEARCH.md`` and ``build_perturbed_two_session_db``'s
    own docstring all record that DIFFERING radii are what make that mutation
    catchable and that only the byte-duplicate database is blind to it. The first
    half is FALSE, and plan 04-07 measured it on the database this row runs against:
    53 BSSIDs are interpolated in both sessions, 52 carry unequal radii -- the
    builder delivers exactly what it promises -- but **0 of those 52 sit at the same
    estimate COORDINATES in both sessions**, and for all 106 observations the
    unscoped query still returns exactly ONE distinct value. The mutation was applied
    and the whole suite, this row included, stayed GREEN.

    The mechanism: the candidate query also filters on ``lat = ? AND lon = ?``,
    bound to that observation's own estimate coordinates. Widening a GPS gap moves
    the interpolated POSITION as well as lengthening the chord, so the coordinate
    predicate silently does the scoping the deleted predicate was supposed to do.
    No real re-drive produces a BSSID positioned identically in two sessions with
    different radii, which is why
    :func:`test_removing_the_session_scope_from_the_radius_join_is_caught` below
    uses a hand-built database and is the row that actually bites. The two are NOT
    interchangeable and neither is redundant: this one proves the real-capture
    behaviour, that one is the tripwire.
    """
    db_path = build_perturbed_two_session_db(tmp_path)
    with sqlite3.connect(db_path) as db:
        candidates = _column(
            db,
            """SELECT a.bssid
                 FROM ap_session a
                 JOIN sighting s
                   ON s.session_id = a.session_id AND s.mac = a.bssid
                  AND s.kind = 'ap' AND s.pos_source = 'interp'
                  AND s.lat = a.est_lat AND s.lon = a.est_lon
                WHERE a.est_method = 'strongest_interp'
                  AND s.pos_err_m IS NOT NULL
                GROUP BY a.bssid
               HAVING count(DISTINCT a.session_id) = 2
                  AND count(DISTINCT s.pos_err_m) = 2
                ORDER BY a.bssid""",
        )
    assert candidates, (
        "no BSSID in the perturbed database is interpolated in BOTH sessions with"
        " DIFFERENT error radii. The whole point of this fixture is that set being"
        " non-empty: over a byte-duplicate database the session_id-removal mutation"
        " is undetectable, so asserting anything below would prove nothing"
    )

    bssid = candidates[0]
    with sqlite3.connect(db_path) as db:
        expected = {
            session_id: err
            for session_id, err in db.execute(
                """SELECT a.session_id, s.pos_err_m
                     FROM ap_session a
                     JOIN sighting s
                       ON s.session_id = a.session_id AND s.mac = a.bssid
                      AND s.kind = 'ap' AND s.pos_source = 'interp'
                      AND s.lat = a.est_lat AND s.lon = a.est_lon
                    WHERE a.bssid = ? AND a.est_method = 'strongest_interp'
                      AND s.pos_err_m IS NOT NULL""",
                (bssid,),
            ).fetchall()
        }
    assert len(expected) == 2, (
        f"the derived subject has {len(expected)} session-scoped radii, not 2"
    )
    assert len(set(expected.values())) == 2, (
        "the derived subject's two session-scoped radii are EQUAL, so an unscoped"
        " join would return the same answer and this row could not tell the two"
        " apart"
    )

    with _client_over(db_path, tmp_path / "client") as client:
        observations = _detail(client, bssid)["observations"]

    assert len(observations) == 2, len(observations)
    served = {o["session_id"]: o["err_m"] for o in observations}
    assert set(served) == set(expected), (served.keys(), expected.keys())
    assert len(set(served.values())) == 2, (
        "both observations reported the SAME error radius for a BSSID whose two"
        " sessions measured different ones: the radius derivation is not scoped to"
        " the session it is reported against, and one drive's measurement is being"
        " served as another's"
    )
    assert served == expected, (
        "an observation's err_m is not its own session's measured radius"
    )


def test_removing_the_session_scope_from_the_radius_join_is_caught(tmp_path):
    """The ``session_id`` tripwire: the row 04-02 measured that nothing catches.

    **This is the debt, and it is paid here rather than by the row above.** 04-02
    measured that deleting ``AND session_id = ?`` from ``err_for_estimate``'s
    candidate query leaves the entire suite green, and STATE.md has carried that as
    an open blocker since. D-78 recorded the remedy as a two-session database with
    DIFFERING interpolated radii. Plan 04-07 applied the mutation against exactly
    that database and the suite stayed green anyway -- see the row above for the
    measurement and the mechanism. Differing radii are necessary and not sufficient;
    the two sessions must also agree on the estimate COORDINATE, which no real
    re-drive produces.

    ``build_cross_session_radius_db`` is hand-built for that shape: one BSSID, two
    sessions, the SAME estimate coordinates, DIFFERENT ``pos_err_m``. Correctly
    scoped, each observation's candidate set holds one value and the two radii come
    back different. Unscoped, the set holds two, ``AmbiguousEstimateError`` is
    raised, and the boundary answers 500 -- which is a loud red rather than a subtly
    wrong number.

    **Measured under the mutation, not predicted:** this row goes RED (500 where 200
    was asserted) while every other row in the suite stays green. Restoring the
    predicate turns it green again.

    The row asserts BOTH halves, so it cannot pass by half: the status is 200 (the
    candidate sets are single-valued, so nothing refused) AND the two radii are
    unequal and each equals its own session's stored value.
    """
    db_path = build_cross_session_radius_db(tmp_path)
    with sqlite3.connect(db_path) as db:
        expected = dict(
            db.execute(
                """SELECT a.session_id, s.pos_err_m
                     FROM ap_session a JOIN sighting s
                       ON s.session_id = a.session_id AND s.mac = a.bssid
                      AND s.kind = 'ap' AND s.pos_source = 'interp'
                      AND s.lat = a.est_lat AND s.lon = a.est_lon
                    WHERE a.est_method = 'strongest_interp'"""
            ).fetchall()
        )
        # AMENDED BY PHASE 13 (D-337): placeholders are not networks; the placeholder detail is tested below (plan 13-09)
        bssid = _one(db, "SELECT bssid FROM ap WHERE bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')")
    assert len(expected) == 2, (
        f"the tripwire database offers {len(expected)} session-scoped radii, not 2:"
        " the mutation would be undetectable over it and this row would prove"
        " nothing"
    )
    assert len(set(expected.values())) == 2, (
        "the tripwire database's two sessions measured the SAME radius, so an"
        " unscoped join returns the same answer as a scoped one"
    )
    assert bssid is not None, "the tripwire database holds no ap row to request"

    with _client_over(db_path, tmp_path / "client") as client:
        response = client.get(f"/networks/{bssid}")
    assert response.status_code == HTTP_OK, (
        "the endpoint refused a BSSID whose two sessions each have a single-valued"
        " candidate set. A 500 here is AmbiguousEstimateError, which means the"
        " candidate query is no longer scoped to one session and is pooling both"
        f" drives' radii into one set: {response.json()}"
    )

    served = {o["session_id"]: o["err_m"] for o in response.json()["observations"]}
    assert served == expected, (
        "an observation's err_m is not its own session's stored radius: one drive's"
        f" measurement is being served as another's ({served} against {expected})"
    )


#: The per-request wall-clock budget for one detail read (TBL-06 ``expands``, Arm B).
#:
#: **Same budget as the page route** (``tests/test_api_networks.py`` SERVER_BUDGET_S),
#: because D-113 makes expansion a lazy per-row request and the operator feels the two
#: the same way. **The measured worst case is 21.0 ms max / 1.62 ms p99 / 0.75 ms p50**
#: over all of ref-drive's BSSIDs (07-RESEARCH), so 250 ms is more than ten times the max.
#: That multiplier absorbs a loaded, coverage-instrumented developer machine without
#: hiding a regression of an order of magnitude (an N+1 over the 99 clients, a dropped
#: index under the per-request radius computation). A tighter budget is refused for the
#: reason recorded beside SERVER_BUDGET_S: a stopwatch that reddens on a busy afternoon
#: pressures someone toward damaging correct code.
DETAIL_BUDGET_S = 0.250

#: The worst case that budget is derived FROM, kept beside it for re-derivation.
DETAIL_MEASURED_WORST_CASE_S = 0.0210


#: **Review finding WR-04 -- the budget is asserted on ROBUST STATISTICS, not on every
#: single request.** The original gate failed if ANY one of ~106 requests crossed 250 ms,
#: so one GC pause, a coverage tracer, a cold read off the external volume or a busy
#: runner reddened the suite with no code change -- exactly the "stopwatch that reddens
#: on a busy afternoon" the budget's own rationale refuses. The regressions this gate
#: exists for (an N+1 over the clients, a dropped index under the per-request radius)
#: slow EVERY request by an order of magnitude, so they move the median and the p90
#: just as surely as the max; a lone outlier moves neither. The median and p90 of each
#: form's samples must both sit inside the budget.
DETAIL_BUDGET_QUANTILE = 0.90

#: How many times the single max-client subject is timed per form, so it too has a
#: median rather than one sample a scheduler hiccup can decide.
DETAIL_BUDGET_REPEATS = 5

#: **Review finding WR-01 (iteration 2) -- the p90 arm needs enough samples to mean
#: anything.** ``_quantile`` is nearest-rank, ``rank = ceil(n * q)``: for the five
#: max-client repeats that is ``ceil(4.5) = 5``, the SLOWEST sample, so a "p90" over
#: five samples is the per-request maximum WR-04 set out to remove -- and five draws
#: make a lone GC pause five times as likely to land in it. From n = 10 the rank is
#: ``ceil(9) = 9``, strictly below the maximum, so one outlier is tolerated. Below that
#: floor only the median is judged; a real regression slows every request and moves
#: the median just as surely.
DETAIL_BUDGET_P90_MIN_SAMPLES = 10


def _quantile(samples, q):
    """The nearest-rank ``q`` quantile of ``samples`` (non-empty)."""
    ordered = sorted(samples)
    rank = max(1, -(-len(ordered) * q // 1))  # ceil(n * q), at least 1
    return ordered[int(rank) - 1]


def _assert_detail_inside_budget(label, samples):
    """The budget arm over a SAMPLE SET: median and p90 inside the budget (WR-04).

    The p90 arm applies only from ``DETAIL_BUDGET_P90_MIN_SAMPLES`` samples; below
    that the nearest-rank p90 IS the maximum (WR-01, iteration 2), so only the median
    is judged. ``label`` never carries a BSSID (D-58 posture in test output).
    """
    assert samples, f"{label}: no timing samples, so the budget arm is vacuous"
    checks = [("median", statistics.median(samples))]
    if len(samples) >= DETAIL_BUDGET_P90_MIN_SAMPLES:
        checks.append(("p90", _quantile(samples, DETAIL_BUDGET_QUANTILE)))
    for name, value in checks:
        assert value <= DETAIL_BUDGET_S, (
            f"{label}: {name} {value * 1000:.1f} ms over {len(samples)} request(s) is"
            f" over the {DETAIL_BUDGET_S * 1000:.0f} ms detail budget (max"
            f" {max(samples) * 1000:.1f} ms). The measured worst case is"
            f" {DETAIL_MEASURED_WORST_CASE_S * 1000:.1f} ms (07-RESEARCH), so this is an"
            " order of magnitude off rather than a loaded machine"
        )


def test_the_budget_statistic_tolerates_one_outlier_and_catches_a_regression():
    """WR-04's control: the statistic is robust AND still bites.

    One request at ten times the budget among otherwise-fast ones -- the GC pause or
    cold read that used to redden the suite -- passes. A set where every request is
    over budget -- the order-of-magnitude regression the gate exists for -- fails, as
    does a set whose slowest 20% are over (p90 catches a partial regression).
    """
    fast = DETAIL_MEASURED_WORST_CASE_S
    one_outlier = [fast] * 105 + [DETAIL_BUDGET_S * 10]
    _assert_detail_inside_budget("one outlier", one_outlier)

    regressed = [DETAIL_BUDGET_S * 2] * 106
    with pytest.raises(AssertionError):
        _assert_detail_inside_budget("regressed", regressed)

    slow_tail = [fast] * 80 + [DETAIL_BUDGET_S * 2] * 20
    with pytest.raises(AssertionError):
        _assert_detail_inside_budget("slow tail", slow_tail)


def test_the_budget_statistic_tolerates_one_outlier_in_a_small_sample_set():
    """WR-01 (iteration 2): the max-client test's small set is robust too.

    With ``DETAIL_BUDGET_REPEATS`` samples, one at ten times the budget -- the lone GC
    pause -- must pass; a nearest-rank p90 over so few samples is the maximum and
    would fail it. Every sample over budget still fails on the median. The boundary
    set (exactly ``DETAIL_BUDGET_P90_MIN_SAMPLES``) keeps its p90 below the maximum.
    """
    fast = DETAIL_MEASURED_WORST_CASE_S
    assert DETAIL_BUDGET_REPEATS < DETAIL_BUDGET_P90_MIN_SAMPLES, (
        "the max-client set now reaches the p90 floor; this control no longer covers it"
    )
    one_outlier = [fast] * (DETAIL_BUDGET_REPEATS - 1) + [DETAIL_BUDGET_S * 10]
    _assert_detail_inside_budget("small set, one outlier", one_outlier)

    regressed = [DETAIL_BUDGET_S * 2] * DETAIL_BUDGET_REPEATS
    with pytest.raises(AssertionError):
        _assert_detail_inside_budget("small set, regressed", regressed)

    boundary = [fast] * (DETAIL_BUDGET_P90_MIN_SAMPLES - 1) + [DETAIL_BUDGET_S * 10]
    assert _quantile(boundary, DETAIL_BUDGET_QUANTILE) < max(boundary)
    _assert_detail_inside_budget("p90 floor, one outlier", boundary)


#: The two forms every budget subject is timed in: the redacted default and the
#: revealed form (D-125), which additionally reads the probe rows.
BUDGET_FORMS = (("redacted", {}), ("revealed", {REVEAL_PARAM[0]: REVEAL_PARAM[1]}))


# --- 07.1 uptime (CAP-02, D-140..D-143) ---
#
# Every subject is selected BY RULE from the route-ingested database: a SQL predicate
# over tsf_sample / ap_session / beacon_ie, and -- where the rule needs a sibling
# count or a multi-sample verdict -- the server's OWN ``queries._uptime_for`` on the
# test's read connection, never a hand-written copy of the rule. Each selector
# asserts its subject exists (anti-vacuity). No MAC literal is written.

#: The seven keys of every ``uptime`` object (frontend/src/api/types.ts ``Uptime``).
UPTIME_KEYS = {"state", "uptime_s", "samples", "verdict", "siblings_agree", "readings", "bound_s"}

#: D-139: no key anywhere in a detail body may name an IE or handshake fact.
BANNED_KEY_RE = re.compile(r"rsn|wpa1|akm|eapol|sae|handshake|ie_kind", re.IGNORECASE)

#: D-164: no key inside a ``pqc`` subtree may name a PMF, group-management or handshake fact.
PQC_BANNED_KEY_RE = re.compile(r"mfp|pmf|pmkid|group_mgmt|handshake|eapol|caps", re.IGNORECASE)


def _session_of(db):
    rows = db.execute("SELECT id FROM session").fetchall()
    assert len(rows) == 1, rows
    return rows[0][0]


def _server_uptimes(db, session_id, bssids):
    """``{bssid: uptime}`` by the server's own rule, on this read connection."""
    has = queries._has_beacon_tables(db)
    return {b: queries._uptime_for(db, session_id, b, has) for b in bssids}


def _first(candidates, label):
    assert candidates, f"no {label} subject in this database; the row would be vacuous"
    return candidates[0]


def _single_cap_subjects(db, session_id):
    """Rule: one plausible cap sample and no DISTINCT netxml sample, sorted by BSSID."""
    return _column(
        db,
        "SELECT bssid FROM tsf_sample WHERE session_id = ? GROUP BY bssid"
        " HAVING sum(source = 'cap') = 1"
        " AND sum(source = 'cap' AND plausibility = 'plausible') = 1"
        " AND sum(source = 'netxml' AND same_as_cap = 0) = 0"
        " ORDER BY bssid",
        (session_id,),
    )


def _walk_keys(value):
    """Every dict key anywhere in a parsed JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk_keys(v)


def _walk_keys_outside_pqc(value):
    """Every dict key anywhere in a parsed JSON value, EXCEPT inside a ``pqc`` subtree.

    The ``pqc`` key itself is yielded; what it holds is walked by the D-164 census.
    """
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            if k != "pqc":
                yield from _walk_keys_outside_pqc(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk_keys_outside_pqc(v)


def _pqc_subtrees(value):
    """Every value held under a ``pqc`` key anywhere in a parsed JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "pqc":
                yield v
            else:
                yield from _pqc_subtrees(v)
    elif isinstance(value, list):
        for v in value:
            yield from _pqc_subtrees(v)


def test_a_constructed_ie_less_beacon_still_gets_an_uptime(tmp_path):
    """D-144, constructed: a beacon carrying no RSN/WPA1 element is an estimate."""
    bssid = synthetic_bssid(0x70)
    folder = build_session(tmp_path / "bare", "bare", [[(T0, beacon_frame(bssid, BASE))]])
    db = tmp_path / "bare.db"
    engine.ingest_session(str(db), str(folder), "bare", TZ)
    with sqlite3.connect(db) as con:
        sid = _session_of(con)
    assert prowl_beacons.parse_session_beacons(str(db), str(folder), sid)["counts"]
    with sqlite3.connect(db) as con:
        assert _one(con, "SELECT ie_kind FROM beacon_ie WHERE bssid = ?", (bssid,)) == "none"
        uptime = _server_uptimes(con, sid, [bssid])[bssid]
    assert (uptime["state"], uptime["uptime_s"]) == ("estimate", BASE / US)


def test_the_banned_key_walk_would_see_a_nested_key():
    """Positive control for the D-139 walk: a nested list-of-dicts key is found."""
    body = {"observations": [{"uptime": {"readings": [{"rsn_akm": 1}]}}]}
    assert [k for k in _walk_keys(body) if BANNED_KEY_RE.search(k)] == ["rsn_akm"]


def test_the_narrowed_walk_still_sees_a_key_outside_pqc_and_skips_only_pqc():
    """Positive control for the D-164 narrowing: only the ``pqc`` subtree is skipped."""
    body = {
        "observations": [
            {"uptime": {"readings": [{"rsn_akm": 1}]}, "pqc": {"ie_kind": "rsn"}},
        ]
    }
    seen = [k for k in _walk_keys_outside_pqc(body) if BANNED_KEY_RE.search(k)]
    assert seen == ["rsn_akm"]


def test_the_pqc_subtree_walk_would_see_a_nested_pmf_key():
    """Positive control for the D-164 walk: a nested key inside pqc is found."""
    body = {"observations": [{"pqc": {"akms": [{"rsn_mfpc": 1}], "group_mgmt": None}}]}
    found = sorted(
        k
        for subtree in _pqc_subtrees(body)
        for k in _walk_keys(subtree)
        if PQC_BANNED_KEY_RE.search(k)
    )
    assert found == ["group_mgmt", "rsn_mfpc"]


def test_pqc_is_per_session_on_a_shared_bssid(tmp_path):
    """D-56: each observation's verdict comes from ITS OWN session's beacon IE.

    Both sessions are parsed by the CLI hook. Positive control first: both
    observations are beacon-decided. Then the SECOND session's beacon_ie rows are
    deleted (on this test's own database) and only its observation falls back to the
    CSV.
    """
    db_path = build_shared_bssid_two_session_db(tmp_path / "built")
    with sqlite3.connect(db_path) as db:
        first, second = _column(db, "SELECT id FROM session ORDER BY id")
        bssid = _first(
            _column(
                db,
                "SELECT a.bssid FROM ap_session a JOIN beacon_ie b"
                " ON b.session_id = a.session_id AND b.bssid = a.bssid"
                " WHERE a.session_id = ? AND coalesce(a.privacy_raw, '') <> ''"
                " ORDER BY a.bssid",
                (first,),
            ),
            "beacon-decided shared",
        )
    with _client_over(db_path, tmp_path / "client") as client:
        body = _detail(client, bssid)
    before = [_observation_for(body, s)["pqc"]["source"] for s in (first, second)]
    assert before == ["beacon_ie", "beacon_ie"], before
    for s in (first, second):
        assert set(_observation_for(body, s)["pqc"]) == set(pqc.DETAIL_KEYS)

    con = sqlite3.connect(db_path)
    try:
        with con:
            con.execute("DELETE FROM beacon_ie WHERE session_id = ?", (second,))
    finally:
        con.close()
    with _client_over(db_path, tmp_path / "client2") as client:
        body = _detail(client, bssid)
    after = [_observation_for(body, s)["pqc"]["source"] for s in (first, second)]
    assert after == ["beacon_ie", "csv"], after
    assert _observation_for(body, second)["pqc"]["ie_kind"] is None


def test_uptime_is_per_session_on_a_shared_bssid(tmp_path):
    """D-56: the same BSSID's two observations each carry their OWN session's state.

    Both sessions are parsed by the CLI hook. Positive control first: the two
    observations agree. Then the SECOND session's side rows are deleted (on this
    test's own database) and only its observation becomes not_parsed.
    """
    db_path = build_shared_bssid_two_session_db(tmp_path / "built")
    with sqlite3.connect(db_path) as db:
        first, second = _column(db, "SELECT id FROM session ORDER BY id")
        candidates = _single_cap_subjects(db, first)
        by_rule = _server_uptimes(db, first, candidates)
        bssid = _first([b for b in candidates if by_rule[b]["state"] == "estimate"], "shared")
    with _client_over(db_path, tmp_path / "client") as client:
        body = _detail(client, bssid)
    before = [_observation_for(body, s)["uptime"]["state"] for s in (first, second)]
    assert before == ["estimate", "estimate"], before

    con = sqlite3.connect(db_path)
    try:
        with con:
            con.execute("DELETE FROM tsf_sample WHERE session_id = ?", (second,))
            con.execute("DELETE FROM beacon_ie WHERE session_id = ?", (second,))
            con.execute("DELETE FROM handshake_count WHERE session_id = ?", (second,))
            con.execute("DELETE FROM beacon_file WHERE session_id = ?", (second,))
    finally:
        con.close()
    with _client_over(db_path, tmp_path / "client2") as client:
        body = _detail(client, bssid)
    after = [_observation_for(body, s)["uptime"]["state"] for s in (first, second)]
    assert after == ["estimate", "not_parsed"], after


# --- 07.2 post-quantum (PQC-01, PQC-03, D-150..D-152, D-164) ---
#
# Every subject is selected BY RULE: the server's own ``queries._pqc_classifier`` run on
# the test's read connection gives each AP's verdict, and a verdict predicate picks the
# lowest matching BSSID. No hand-written copy of the rule, and no address.

#: D-150: the exact key set of every observation's ``pqc`` object.
PQC_DETAIL_KEYS = set(pqc.DETAIL_KEYS)


def _pqc_conflict_bodies(tmp_path):
    """The built conflict session and both subjects' served detail bodies."""
    built = build_pqc_contradiction_db(tmp_path / "built")
    with _client_over(built["db"], tmp_path / "client") as client:
        bodies = {
            key: _detail(client, built[key]) for key in ("sae_vs_psk", "ienone_vs_wpa2")
        }
    return built, bodies


def test_pqc_constructed_conflicts_are_surfaced(tmp_path):
    """D-152 / D-151 conflict, RESEARCH Pitfall 9: the IE decides and the CSV is reported.

    Both subjects' CSV rows say WPA2 / CCMP / PSK (quantum_weakened alone). The SAE
    beacon is served quantum_vulnerable; the IE-less open beacon broken_today / open.
    """
    built, bodies = _pqc_conflict_bodies(tmp_path)
    sid = built["session_id"]
    sae = _observation_for(bodies["sae_vs_psk"], sid)["pqc"]
    bare = _observation_for(bodies["ienone_vs_wpa2"], sid)["pqc"]
    for served in (sae, bare):
        assert set(served) == PQC_DETAIL_KEYS
        assert (served["privacy_raw"], served["cipher_raw"], served["auth_raw"]) == (
            "WPA2",
            "CCMP",
            "PSK",
        )
        assert served["source"] == "beacon_ie"
    assert sae["bucket"] == "quantum_vulnerable"
    assert sae["ie_kind"] == "rsn"
    assert sae["disagreement"] == {"csv_bucket": "quantum_weakened", "ie_bucket": "quantum_vulnerable"}
    assert (bare["bucket"], bare["cause"], bare["ie_kind"]) == ("broken_today", "open", "none")
    assert bare["disagreement"] == {"csv_bucket": "quantum_weakened", "ie_bucket": "broken_today"}
