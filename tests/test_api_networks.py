"""``GET /sessions/{id}/networks``: the API-06 contract over HTTP.

**Completed by plan 04-05.** 04-03 delivered ``queries.networks_page`` and the two
response models and deliberately shipped no test row; 04-04 wired the route and
carries the correct-against-the-database rows below; 04-05 added the HAZARD MATRIX
that follows them and completed the module -- the ``_`` over-match arm,
Unicode-correct folding, pagination stability across all eighteen orderings, the
order itself compared against a Python-computed expectation, the out-of-range total,
``T-03-40``'s behavioural and structural arms, hide-self, the empty-ESSID
passthrough and the ``err_m`` population.

**Why that mattered enough to be its own plan.** Six of those properties were
measured INTERACTIVELY by 04-03 and written down in a summary, with no committed
criterion anywhere. A measurement in a summary is not a criterion that fails, so a
regression in any of them was silent; STATE.md carried it as a coverage blocker until
these rows landed. 04-04's own summary named the debt rather than letting the green
suite be over-read, which is the only reason it was still findable.

**The regression contract, restated from ``tests/real/test_ref_drive_regression.py`` rather
than referenced, because it is the reason every figure below is an exact equality:**

    These numbers are the validated baseline recorded in the build spec section 6 and
    in ``.planning/PROJECT.md``. If one of these tests fails, a positioning regression
    has been introduced. The number in the test is the ground truth and the code is
    what changed. Investigate the change; never "fix" the failure by editing the
    expected value.

One test per property, so a failure NAMES the property. Where two figures belong
together -- the endpoint's total beside the database's own count -- they are compared
as a TUPLE, so the failure message shows both and a coincidence in one cannot satisfy
the claim.

**Why these rows exist beside ``tests/test_backend_queries.py``, which pins the same
figures.** That module measures ``backend.queries`` directly; this one measures what a
client actually receives. Between the two sit the response models, the ``vendor``
adapter and the JSON encoder, and 03-11 / 03-12 / 03-14 each measured a correct inner
result that the boundary then failed to carry. The boundary is asserted, not inferred.

Every assertion is on ``status_code``, on parsed JSON, or on a figure read from the
same database the endpoint served -- never on a substring of a human message
(D-03 / D-34, carried from ``run_prowl``'s rule to HTTP).

**No capture-derived value appears in this file.** Every figure below is a count.
Every ESSID subject is selected BY RULE at runtime from the ingested database with a
bound parameter; none is ever written down. An SSID has no shape, so the pre-push
content scan cannot catch a leak here (``README.md``, "The push guard") and the discipline is the
only control (D-58).
"""

import ast
import sqlite3

from conftest import (
    EMPTY_ESSID,
    SYNTHETIC_BSSIDS,
    build_capture_root,
    build_cased_ssid_db,
    build_null_essid_db,
    client_over,
)

from backend import queries

HTTP_OK = 200
HTTP_NOT_FOUND = 404
HTTP_UNPROCESSABLE = 422

ABSENT_SESSION_ID = 999_999

#: The keys every failure this API produces must carry. ``error`` and ``tier`` are
#: the contract ``backend/app.py:122-135`` and docs/api.md#conventions both declare;
#: ``operand`` is what lets a caller -- and a test -- bind to the CONDITION rather
#: than to prose. Written out here rather than read back off ``_error_body``, because
#: a test that derives its expectation from its subject asserts only that the subject
#: equals itself.
DOCUMENTED_ERROR_KEYS = ("error", "tier", "operand")


#: The floor the route's whole sort allowlist must clear before the all-keys loop is
#: allowed to claim anything. Nine column keys were declared (D-64); a loop over an
#: emptied allowlist passes every assertion inside it by executing none of them.
#:
#: RAISED to 12 by plan 07.2-07: the route also accepts the three derived PQC keys
#: (``queries.DERIVED_SORT_KEYS``: pqc, pqc_bits, pqc_nist; D-156, D-158), which are
#: not columns and so live outside ``SORTABLE_COLUMNS``. The floor now counts
#: ``SORT_ALLOWLIST``, the union the route refuses against.
#:
#: RAISED to 13 by plan 07.3-06: ``state`` is the thirteenth (D-181), a derived key
#: decided at read time by ``backend/geo.py``. It joins ``queries.DERIVED_SORT_KEYS``
#: but is NOT a PQC alias, so the alias rows compare ``queries.PQC_SORT_KEYS`` only.
#:
#: RAISED to 15 by plan 24-10 (D-581): ``collector`` and ``kismet_type`` are derived keys
#: from per-request preloads. On the airodump-only ref-drive session every row ties (one
#: collector, a NULL type), so both orderings are the bssid tie-break, ascending in
#: both directions.
#:
#: RAISED to 17 by plan 25-07 (D-607, D-618): ``pmf`` and ``mobile`` are derived keys from
#: the per-session collector-field preload. On the unparsed airodump-only ref-drive session
#: every row ties (PMF unknown, Mobile n/a), so both orderings are the bssid tie-break.
SORTABLE_FLOOR = 17


#: The route's whole sort vocabulary, sorted: the column map plus the derived PQC keys.
#: Read from the two module constants, never re-typed, exactly as ``backend/app.py``
#: builds its refusal's ``accepted`` array.
SORT_ALLOWLIST = sorted(set(queries.SORTABLE_COLUMNS) | set(queries.DERIVED_SORT_KEYS))

#: The two columns whose filter vocabulary must reach ``unknown``, paired with the
#: query parameter that filters each. ``unknown`` is a REAL stored value in both --
#: 85 rows and 145 rows measured -- so a vocabulary that treated it as "unset" would
#: make 230 networks unreachable and the operator's filtered counts would stop
#: summing to the session card's total.
FILTER_COLUMNS = {"band": "band", "security_class": "security"}


def _session_id(client):
    """The one session id this database holds -- ANTI-VACUITY FIRST.

    Every figure asserted below is read for a session id obtained here, and every one
    of those assertions is vacuous or misdirected if the list holds zero sessions or
    more than one. The length is checked HERE, once, on the way to the id.
    """
    response = client.get("/sessions")
    assert response.status_code == HTTP_OK, response.json()
    cards = response.json()
    assert len(cards) == 1, (
        f"GET /sessions returned {len(cards)} cards, not the one session this"
        " database was given: every figure asserted below would be read off an"
        " unidentified session"
    )
    return cards[0]["session_id"]


def _page(client, session_id, **params):
    """One parsed page, with the 200 asserted on the way through."""
    response = client.get(f"/sessions/{session_id}/networks", params=params)
    assert response.status_code == HTTP_OK, response.json()
    return response.json()


def _db(client):
    """A read-only look at the very database the endpoint just served from."""
    return sqlite3.connect(client.app.state.db_path)


# --- the API-06 hazard matrix (plan 04-05) ----------------------------------
#
# Everything above this line proves the endpoint returns the right COUNT. Everything
# below proves it returns the right ROWS under the conditions that make it return the
# wrong ones silently -- the properties 04-03 measured interactively and 04-04
# explicitly declined to claim.

#: ``ap_session`` rows whose ``essid`` contains an underscore, and the number of
#: DISTINCT such values. Both are asserted, because either one alone is satisfied by
#: an enumeration that is wrong in the other direction -- and the enumeration being
#: right is the whole basis of the over-match row.
#:
#: **Enumerate these with ``instr(essid, '_') > 0``, never with a pattern operator.**
#: Under the pattern operator the underscore is ITSELF a single-character wildcard, so
#: the obvious enumeration -- wrapping one in the any-run marker and matching -- finds
#: every non-empty SSID instead of the ones that contain it. The researcher measuring
#: this walked into exactly that and got 1,949. Matching 568 exactly is the cross-check
#: that the enumeration below has no pattern semantics in it at all.
#:
#: The prohibited form is described rather than SPELLED, deliberately. An acceptance
#: criterion for this plan counts that literal across this file and requires zero, and
#: a comment quoting the token it forbids makes the gate green-by-wording instead of
#: green-by-code -- the self-invalidating shape 04-02 and 04-03 each recorded, and the
#: same reason ``backend/queries.py`` declines to spell the operator's name.
UNDERSCORE_ROWS = 568
UNDERSCORE_ESSIDS = 511

#: The page size every full walk below uses. Well under the population, so a walk is
#: many pages over the ref-drive rows rather than one request that could hide a paging defect by
#: never paging.
WALK_PAGE_SIZE = 200

#: The operator's own kit, and what is left when it is hidden. Asserted as a TUPLE
#: against ``(REF_APS, ...)``, because a ``hide_self`` that changed the number
#: without removing those specific rows would satisfy either figure alone.
SELF_APS = 8


def _client_over(db_path, tmp_path):
    """An UN-ENTERED client serving a database that already exists.

    ``build_client`` fixes the database at ``<tmp_path>/api.db``, which is right for a
    row that ingests through the route and wrong for the case-folding row, whose whole
    subject is a database ``build_cased_ssid_db`` already produced. The path is passed
    to ``create_app`` as a startup value, never as a request field (D-48), and the
    caller enters it so the lifespan runs against that file rather than against a path
    assigned after the fact. Same shape as ``tests/test_api_network_detail.py``'s.
    """
    from fastapi.testclient import TestClient

    from backend.app import create_app

    app = create_app(
        db_path=str(db_path), capture_root=str(build_capture_root(tmp_path))
    )
    return TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")


def test_search_matches_an_essid_differing_only_by_non_ascii_case(tmp_path):
    """An accented name is found by its own name, whichever case it is typed in.

    SQLite's built-in folding is ASCII-only, so ``'CAFÉ'`` does not match a pattern
    built from ``'é'`` -- an accented SSID silently fails to match itself. That is the
    SECOND silent-wrong-answer bug D-76 closes, and the ref-drive capture cannot exercise
    it: all six of its non-ASCII ESSIDs use U+2019, a character with no case.

    The contrast is asserted explicitly rather than described: the same table, the
    same term, through SQLite's own pattern operator, returns FEWER rows than the
    endpoint does. A row that only asserted the endpoint's answer would stay green if
    the registered Unicode folding were removed and the ASCII one restored, provided
    the fixture happened to be ASCII.

    The cased pair and the ASCII near-miss are identified BY RULE from the database --
    two values equal under ``casefold`` and unequal as stored -- so no ESSID literal is
    written here either, even though these three are invented.
    """
    db = build_cased_ssid_db(tmp_path / "cased")
    with _client_over(db, tmp_path / "client") as client:
        session_id = _session_id(client)
        with _db(client) as con:
            stored = {
                bssid: essid
                for bssid, essid in con.execute(
                    "SELECT bssid, essid FROM ap_session WHERE session_id = ?",
                    (session_id,),
                )
            }
        pair = {
            bssid
            for bssid, essid in stored.items()
            if any(
                other != essid and other.casefold() == essid.casefold()
                for other in stored.values()
            )
        }
        assert len(pair) == 2, (
            f"the fixture yielded {len(pair)} case-variant rows, not the pair this row"
            " is about"
        )
        near_miss = set(stored) - pair
        assert len(near_miss) == 1, sorted(near_miss)

        lowered = min(stored[bssid] for bssid in pair)
        term = lowered.casefold()
        found = {row["bssid"] for row in _page(client, session_id, q=term)["rows"]}
        assert found == pair, (
            "the accented pair was not returned by a search for its own name, folded;"
            f" {len(found)} rows came back"
        )
        assert not (found & near_miss), (
            "the ASCII near-miss was returned; the search is matching more than the"
            " name asked for"
        )

        with _db(client) as con:
            ascii_only = con.execute(
                "SELECT count(*) FROM ap_session"
                " WHERE session_id = ? AND essid LIKE '%' || ? || '%'",
                (session_id, term),
            ).fetchone()[0]
        assert ascii_only < len(found), (
            f"SQLite's own folding returned {ascii_only} rows and the endpoint"
            f" {len(found)}; they agree, so the Unicode-correct folding this row"
            " exists to prove is not doing anything here"
        )


#: A column name that really exists on ``ap_session`` and is deliberately NOT in
#: ``SORTABLE_COLUMNS``. Derived values (``_unused_token``) cover the "nonsense token"
#: case; this covers the one an allowlist is most likely to leak -- a REAL column the
#: caller guessed correctly. An allowlist that accidentally passes through real column
#: names refuses the nonsense and accepts this.
UNLISTED_REAL_COLUMN = "privacy_raw"

#: What a caller who is probing for SQL construction appends to an otherwise valid
#: key. The suffix never reaches a statement -- the route refuses the value because it
#: is not a MEMBER of the allowlist -- and the row asserts the table is still there
#: afterwards rather than trusting that.
INJECTION_SUFFIX = "'; DROP TABLE ap_session; --"


#: The secondary index the access-path row plants, and the column it covers.
#:
#: ``band`` because it is the lowest-cardinality sortable column there is -- three
#: distinct values over thousands of rows -- so almost every comparison in that ordering is a
#: TIE, and a tie is the only place a missing tie-break can show.
ACCESS_PATH_INDEX = "idx_04_05_access_path"
ACCESS_PATH_COLUMN = "band"


def _non_constant_sql_arguments(source):
    """Every ``.execute()`` whose first argument is not a string literal, plus the count.

    Returns ``(offenders, statements)``. ``statements`` is the number of ``.execute()``
    calls the scan actually SAW, and it is returned rather than discarded so the
    caller can assert the derivation was not empty -- an absence claim over a scan
    that parsed nothing reports "clean" for any tree at all.

    Adjacent string literals are concatenated by the PARSER, so the multi-line SQL in
    ``backend/queries.py`` is a single ``ast.Constant`` here. An f-string is an
    ``ast.JoinedStr``, a ``%`` format is a ``BinOp``, a ``.format()`` is a ``Call``,
    and a variable holding runtime-built text is a ``Name``: every one of them is
    reported.
    """
    offenders = []
    statements = 0
    for node in ast.walk(ast.parse(source)):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "execute"
        ):
            continue
        statements += 1
        first = node.args[0] if node.args else None
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            offenders.append((node.lineno, ast.dump(first) if first else "no argument"))
    return offenders, statements


def test_the_sql_construction_scan_would_see_a_built_statement_if_it_were_there():
    """The positive control for the arm above: the census is not finding nothing.

    Four reachable spellings of a built statement are planted -- an f-string, a ``%``
    format, a ``.format()`` call, and a name bound to text assembled at runtime -- and
    every one must be reported. A scan that saw only the f-string would pass the
    module above while being blind to the three easiest ways to reintroduce the defect.
    """
    planted = (
        "con.execute(f'SELECT {col} FROM ap_session')\n"
        "con.execute('SELECT %s FROM ap_session' % col)\n"
        "con.execute('SELECT {} FROM ap_session'.format(col))\n"
        "sql = 'SELECT ' + col + ' FROM ap_session'\n"
        "con.execute(sql)\n"
        "con.execute('SELECT bssid FROM ap_session WHERE session_id = ?', (sid,))\n"
    )
    offenders, statements = _non_constant_sql_arguments(planted)
    assert statements == 5, statements
    assert len(offenders) == 4, offenders


#: APs the engine placed by interpolation on this capture, and therefore the only
#: rows that can carry an ``err_m``. Measured: 53 rows are ``strongest_interp`` and
#: exactly 53 rows carry a non-null radius, and they are the same 53.
INTERPOLATED_APS = 53

#: The engine's own vocabulary for the interpolated tier, spelled here because the
#: value is returned VERBATIM (D-60) and a test that accepted any tier would not be
#: asserting the round trip. It is engine text, not capture data.
INTERPOLATED_METHOD = "strongest_interp"


def test_a_null_essid_is_served_as_null_on_both_routes_and_never_as_the_empty_string(
    tmp_path,
):
    """One NULL ESSID does not take the page down, and does not become ``""``.

    **Review finding CR-01, measured before the fix and after.** ``engine/schema.sql``
    declares ``ap_session.essid TEXT`` -- nullable -- and ``queries.networks_page``
    says so in its own prose, but ``schemas.NetworkRow.essid`` and
    ``schemas.ApObservation.essid`` were typed ``str``. A single NULL row therefore
    failed Pydantic validation while the response LIST was being built, which takes
    the ENTIRE page down rather than the one row, and the exception escaped all four
    registered handlers -- so the caller got Starlette's plain-text
    ``Internal Server Error`` instead of the ``{"error", "tier"}`` shape this API
    declares as its one contract. Measured on the tree before the fix: 500 on both
    routes.

    **The row asserts the DISTINCTION, not merely the 200, and that is the point.**
    The cheapest way to make the 500 go away is ``coalesce(a.essid, '')`` in the
    projection, and that would pass a status-only test while silently merging two
    different measured facts: ``""`` is an AP that broadcast a blank name (1,254 of
    them on this capture, pinned by the passthrough row above), and ``null`` is a
    row with no name recorded at all. So the database holds ONE of each and both
    values are read back off the parsed JSON.

    ``"essid" in row`` is asserted explicitly on both routes for the reason the
    passthrough row records: an OMITTED key and a key holding ``null`` are different
    answers, and no default is declared on either model precisely so the key cannot
    go missing.

    The database is hand-built because today's ingest path cannot produce a NULL --
    ``engine/ingest.py`` always stores a ``str``. The reachable producers are the
    declared schema itself: any hand-built row, any fixture, any future second
    collector, any ``INSERT`` that omits the column.
    """
    db_path = build_null_essid_db(tmp_path / "db")
    with sqlite3.connect(db_path) as db:
        stored = dict(
            db.execute("SELECT bssid, essid FROM ap_session").fetchall()
        )
        session_id = db.execute("SELECT id FROM session").fetchone()[0]
    assert sorted(stored.values(), key=lambda v: v is not None) == [None, EMPTY_ESSID], (
        f"the hand-built database does not hold exactly one NULL essid and one empty"
        f" one ({stored!r}), so the distinction asserted below would be vacuous"
    )
    nulled, emptied = SYNTHETIC_BSSIDS[0], SYNTHETIC_BSSIDS[1]

    with client_over(db_path, tmp_path / "client") as client:
        page = client.get(f"/sessions/{session_id}/networks")
        detail = client.get(f"/networks/{nulled}")

    assert page.status_code == HTTP_OK, (
        "the network table refused a session holding one NULL essid. A 500 here is"
        " the whole page taken down by one row the SCHEMA permits, and the body is"
        f" not even this API's error shape: {page.text[:200]!r}"
    )
    assert detail.status_code == HTTP_OK, (
        "the AP detail refused a BSSID whose essid is NULL, which the schema"
        f" permits: {detail.text[:200]!r}"
    )

    served = {row["bssid"]: row for row in page.json()["rows"]}
    assert set(served) == {nulled, emptied}, (
        f"the page served {sorted(served)}, not both hand-built APs: a row went"
        " missing rather than the page failing, which is the quieter half of the"
        " same defect"
    )
    for bssid in (nulled, emptied):
        assert "essid" in served[bssid], (
            "the essid key is ABSENT from a served row. An omitted key and a null"
            " are different answers, and neither model declares a default"
        )
    assert (served[nulled]["essid"], served[emptied]["essid"]) == (None, EMPTY_ESSID), (
        "the NULL and the empty ESSID did not survive as two DIFFERENT values"
        f" ({served[nulled]['essid']!r} and {served[emptied]['essid']!r}). A"
        " coalesce in the projection removes the 500 by turning 'no name recorded'"
        " into 'broadcast a blank name', which is D-67 broken from the other side"
    )

    observations = detail.json()["observations"]
    assert len(observations) == 1, (
        f"the detail carries {len(observations)} observations for a one-session"
        " database, so the assertion below would be about the wrong row"
    )
    assert "essid" in observations[0], (
        "the essid key is ABSENT from the observation; an omitted key is not a null"
    )
    assert observations[0]["essid"] is None, (
        f"the detail served {observations[0]['essid']!r} for a stored NULL essid"
    )


#: The per-request wall-clock budget for TBL-06's server half, in seconds.
#:
#: **The measured worst case is 44.7 ms** -- ``limit=200`` with a broad ``q``, over
#: the ref-drive rows, from 06-RESEARCH Measurement 4, whose full envelope across 18 orderings
#: x 2 page sizes x 6 filter shapes was 12.6 ms to 44.7 ms. 250 ms is that worst case
#: times roughly 5.6.
#:
#: **A tighter budget is FORBIDDEN, and the reason is recorded rather than assumed.**
#: STATE.md carries four Phase-05 instances of a gate that reddened against CORRECT
#: code -- an href grep that matched its own intended output, a pending-status gate
#: unsatisfiable without deleting a legend, a card-wide absence assertion reddened by
#: two innocent neighbouring cells, and a UAT instruction that was itself invalid --
#: and each one pressured somebody toward damaging working code to satisfy it. A
#: wall-clock assertion is the classic shape of that failure: it runs on a shared,
#: loaded developer machine under a coverage-instrumented interpreter, and a 60 ms
#: budget would fail on a busy afternoon with nothing wrong. The multiplier buys
#: headroom for the machine; it is still narrow enough that an accidental N+1 over
#: thousands of rows or a dropped index -- either of which costs an order of magnitude, not
#: 20% -- reddens this matrix. RESEARCH logs the trade-off as assumption A5.
SERVER_BUDGET_S = 0.250

#: The worst case that budget is derived FROM, kept beside it so a future reader can
#: re-derive the multiplier instead of guessing at where 250 came from.
MEASURED_WORST_CASE_S = 0.0447


#: The 17-name accepted list, written out (07.3-06, D-181; 24-10 adds ``collector`` and
#: ``kismet_type``, D-581; 25-07 adds ``pmf`` and ``mobile``). Plan 08's frontend vocabulary constant mirrors the older
#: literal and Plan 10 re-measures it live.
ACCEPTED_SORT_NAMES = [
    "band",
    "best_power",
    "bssid",
    "channel",
    "collector",
    "essid",
    "first_seen",
    "kismet_type",
    "last_seen",
    "mobile",
    "pmf",
    "pqc",
    "pqc_bits",
    "pqc_nist",
    "security_class",
    "state",
    "vendor",
]


#: The two junk filter values 06-RESEARCH Measurement 3 timed and recorded, paired with
#: the parameter each is sent through. They are written out rather than derived because
#: they are the exact pair the RESEARCH table measured at 200/0, and the row below ALSO
#: asserts a runtime-derived unrecognised token, so the literal cannot be the whole
#: claim: if either ever became a valid stored value, the derived arm still holds and the
#: literal arm reddens, which is the failure a future reader needs to see.
JUNK_FILTER_VALUES = {"security": "bogus", "band": "6"}


# --- 07.2-07: the whole-session PQC filter, its refusal and page continuity -----

