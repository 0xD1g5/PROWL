"""Data access for API-04's card, API-05's detail, and API-06/07/08's reads.

**Every figure here is SESSION-SCOPED, with TWO NAMED EXCEPTIONS -- and the scope
rule is still the point of the module (D-56).**

*The first exception, named rather than left implicit (AMENDED BY PLAN 04-06).* This
docstring used to assert, without qualification, "Every figure here is
SESSION-SCOPED, and that is the whole point of the module (D-56)". ``network_detail``
is the first function here that is deliberately NOT session-scoped: it is
BSSID-GLOBAL by D-68, because the endpoint's whole purpose is the operator asking
"where ELSE did I see this?". It does not relabel a DB-wide figure as a session one
-- it returns the global ``ap`` row under its own keys and an ARRAY of per-session
observations beside it, each one still ``WHERE session_id = ?``, so no reading of
its result confuses the two scopes. D-56's actual prohibition is intact; only the
blanket wording, which the code no longer supported, is amended. The record must not
be broader than the code.

*The second exception, named for the same reason (ADDED BY PLAN 05-03).* ``summary``
is DB-WIDE by D-05: it is the only function here that answers "what does this whole
database hold?", because SESS-01's metric row asks exactly that question and cannot
be answered truthfully by summing session cards -- the engine deduplicates ``ap`` and
``client`` across sessions, so a sum counts an AP seen on three drives three times
(D-06). It is kept STRUCTURALLY apart from the card readers rather than folded into
``session_cards``: a separate function, a separate response model and a separate
route, so no reading of a card's result can pick up a database total and no reading
of ``summary``'s result can pick up a session figure. Conflating them is ``T-02-15``.
The record must not be broader than the code, and it must not be narrower either:
there are now TWO exceptions, not one, and ``summary`` is the second.

**Why the scope rule exists.** ``engine.interpolate_positions`` is DB-wide: it walks every
``has_track = 1`` session and its final queries carry no ``session_id`` filter, so
its ``track`` / ``interp`` / ``none`` / ``sightings`` / ``ap_estimates`` figures are
TOTALS across the database, not one session's. Measured (``cli.py``'s
``session_position_counts`` docstring records it, and this module inherits the
measurement rather than re-deriving it): adding a second session to a ref-drive
database moves the DB-wide ``sightings`` and ``ap_estimates`` totals
while ref-drive's OWN figures do not move. Rendering one as the other is
``T-02-15``, and this project's core value is that a positioning number never
misleads. So nothing in this module reads a figure off an engine return value; the
tiers come from ``cli.session_position_counts``, which is already session-scoped,
and everything else is a ``WHERE session_id = ?`` query written here.

**Four properties every query in this file carries**, copied from the analog at
``cli.py``'s ``session_position_counts``:

* ``WHERE session_id = ?`` -- never a DB-wide return relabelled. The two named
  exceptions above drop THIS property and only this one: ``network_detail`` is
  BSSID-global and ``summary`` is DB-wide, and each says so in its own docstring
  rather than letting a caller infer a scope from a bare number. The other three
  properties below are carried by every query here without exception.
* bound parameters ALWAYS -- no value is ever interpolated into SQL (``T-03-40``).
* ``or 0`` on every ``SUM()`` / aggregate that can see zero rows -- SQLite's
  ``SUM()`` returns ``None`` over an empty set, and a ``None`` reaching a
  percentage is a ``TypeError`` at best and a wrong number at worst.
* ``round(100 * x / n, 1) if n else 0.0`` -- the engine's own rounding, so the API
  and the CLI never show two roundings of one quantity.

**Three of the card's fields are columns NOWHERE in ``engine/schema.sql``** and are
derived here: duration (``end_utc - start_utc``), distance driven (a haversine walk
over ``gps_fix``) and the GPS gap count. Each carries its own note below.

**Absence is established structurally, never by catching sqlite3.** A missing file
or a database with no ``session`` table is a real, empty answer; it is detected by
asking ``sqlite_master``, exactly as ``cli.count_track_sessions`` does. A blind
``except`` would also swallow a genuinely corrupt database and report it as
"empty", which is the same class of lie this module exists to prevent -- and ruff's
``BLE001`` rejects the blind form anyway (``T-03-41``).

**Unknown is ``null``, never ``0``.** A legacy folder with no ``.meta`` makes
``engine.ingest.session_key_for`` fall through to returning ``name`` and leaves
``start_utc``, ``end_utc``, ``collector`` and ``tz_offset_min`` all NULL. That is a
real case, not a hypothetical. Duration is then ``None`` -- a ``0`` duration would
be the card asserting the drive took no time -- and the local start is ``None``,
never the UTC value silently relabelled as local (D-55's principle, applied outside
the interpolation block; ``T-03-36``).

**Probed SSIDs are REDACTED BY DEFAULT, and the default lives HERE, in the
data-access layer (D-57, spec section 11).** ``probes`` takes
``redact_probes=True`` as a PARAMETER DEFAULT, so a caller that never thinks about
redaction inherits it; returning the text requires explicitly passing
``redact_probes=False``. Deliberately not per-endpoint -- a Phase 04 or Phase 07
endpoint that forgets the call would leak, *and nothing would fail to say so* --
and deliberately not at response-model serialization, because Phase 04's map
GeoJSON is exactly the kind of non-model response that falls outside such a
guarantee. Same structural-inheritance argument as D-42: leaking must require
explicitly asking to.

**Every read of the ``probe`` table in ``backend/`` goes through that ONE
accessor**, whose scope is named by ``PROBE_READER_SCOPE`` below. This paragraph is
the EXPLANATION; it is not the enforcement. The enforcement is
``tests/test_backend_queries.py::test_probe_readers_are_confined_to_the_accessor``,
which parses every file ``codescan.source_files()`` reports under ``backend/`` and
goes RED when a second reader appears anywhere -- a new function here, or a new
``backend/query_networks.py`` writing its own ``SELECT`` against ``probe``. A
confinement enforced only by a docstring is an instruction to remember rather than
a criterion that fails, which is precisely the shape D-57's own text rejects
(``T-03-60``).

**An ESSID is DATA, never an operand (D-58).** Every ESSID this module returns is a
Python ``str`` destined for JSON encoding and nothing else. None is ever
interpolated into a path, passed to a glob, used to build a filename, or handed to
a command sink -- this module contains no glob and no command sink at all, asserted
over its AST rather than claimed here (``T-03-15``). The measured reason: 32 ESSIDs
in this capture carry shell metacharacters, and values of exactly that shape caused
unintended command execution on 2026-09-26. The pre-push content scan CANNOT help,
because it keys on shape and a network name has none (``README.md``, "The push guard"); so no
ESSID is ever written into a tracked file either, and the tests here select their
subject by RULE at runtime instead of naming one.
"""

import contextlib
import dataclasses
import datetime as dt
import json
import math
import os
import re
import sqlite3

import prowl_beacons
import prowl_collectors
from backend import crosscheck, field_state, geo, posture, pqc
from backend import pqc as pqc_module  # networks_page's ``pqc`` filter shadows the name
from cli import CliError, _short_type, session_position_counts
from engine.interpolate import hav

#: The GPS-gap threshold, in seconds.
#:
#: THIS IS A DELIBERATE DUPLICATE OF AN ENGINE LITERAL, and it is the only one this
#: phase makes. ``engine/interpolate.py:34`` is ``if g<=3: continue`` -- the 3 is a
#: bare literal inside a FROZEN file (spec sections 4 and 6, the D-37 pin) and there
#: is no importable constant for it. ``MAX_GAP_S``, ``MAX_IMPLIED_MPH`` and
#: ``STRAIGHT_RATIO`` in that same module ARE importable, and ``cli.py:30`` imports
#: all three; the 3 simply is not among them.
#:
#: It is duplicated openly, with its provenance named, in the way
#: ``engine/ingest.py``'s own mirrors document themselves rather than hiding. An
#: independently chosen threshold would make the card and the ingest report
#: disagree about the same capture, which is ``T-03-39``. The duplicate is not
#: trusted on the strength of this comment: ``tests/test_backend_queries.py`` pins
#: it by asserting the per-session derivation EQUALS ``interpolate_positions``'
#: DB-wide ``gaps`` on a single-session database (measured equal at 7).
GPS_GAP_S = 3

#: ``source_file.integrity`` values that are NOT part of the badge denominator.
#:
#: See ``integrity_summary`` for the measurement and the wireframe this protects.
#:
#: **``no_manifest`` is deliberately NOT excluded (CR-01, considered and rejected
#: 2026-09-29).** ``engine/ingest.py:142`` writes that literal for every discovered
#: file when the folder carries no ``.sha256``, so a manifest-less session measures
#: ``{'by_integrity': {'no_manifest': 7}, 'verified': 0, 'verifiable': 7}`` and the
#: rows DO count here. Adding ``no_manifest`` to this tuple would make ``verifiable``
#: mean "files a manifest claimed" and would drive it to 0 for such a session, which
#: is arguably the cleaner reading. It was rejected for two reasons:
#:
#: 1. ``verifiable`` is this function's RAW denominator over the tally, and the badge
#:    is not its only conceivable reader. Folding a second, badge-specific exclusion
#:    into it moves a rendering decision into the query, where the next reader of
#:    ``verifiable`` cannot see it.
#: 2. It would relocate an honesty guard from the renderer -- where D-20 deliberately
#:    put it, as its own first arm that has to be deleted on purpose -- into a
#:    backend constant, so a future edit here would silently restore the defect with
#:    the frontend arm still nominally present and still green.
#:
#: The frontend arm keys on the engine's ``no_manifest`` literal directly instead
#: (D-60: the engine's own vocabulary travels verbatim), which leaves the fixtures
#: matching the payload the wire really carries -- the divergence between fixture and
#: wire being the actual root cause of CR-01.
#:
#: **Consumers checked before rejecting the change** (every read of ``verifiable``):
#: ``integrity_summary`` itself (line below); ``backend/schemas.py``'s
#: ``IntegritySummary.verifiable``; the ref-drive integrity tests under ``tests/real/``,
#: which assert against the ref-drive
#: fixture, which HAS a manifest and therefore carries no ``no_manifest`` rows and
#: would not have moved either way; and ``frontend/src/components/IntegrityBadge.tsx``.
#: Nothing else reads it.
BADGE_EXCLUDED_INTEGRITY = ("not_listed",)


#: The two placeholder BSSIDs (D-338, DATA-02): airodump's null-BSSID pseudo-AP and the
#: broadcast address. Neither is a network. They are filtered at READ time (D-337), the
#: predicate written out LITERALLY in each statement (never spliced from this constant),
#: and pinned by ``tests/test_placeholder_census.py``. This tuple is the census's anchor
#: and the membership set the placeholder branch of ``network_detail`` uses later.
PLACEHOLDER_BSSIDS = ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF")


#: The API-visible sort names, each mapped to the SQL column expression it denotes.
#:
#: **A caller-supplied identifier never reaches SQL construction (D-64).** The
#: request carries a KEY into this mapping; the mapping carries the expression.
#: A name that is not a key is refused by the route rather than concatenated into
#: an ``ORDER BY``.
#:
#: **Every sort is tie-broken by ``bssid``, and that is not a nicety.** An
#: untie-broken ``ORDER BY`` over a paginated query lets one row repeat on page 2
#: and vanish from page 3 as the storage engine's row order shifts -- the operator
#: is then shown a table that is quietly missing networks. The in-repo
#: demonstration of what an untie-broken ordering costs is the engine's own ranked
#: CTE (``engine/interpolate.py:62-73``): 412 APs have top-rank sightings tied on
#: power with no further key, so ``ROW_NUMBER()`` over it is non-deterministic.
#: ``bssid`` is the tie-break because it is the primary key of ``ap``, so it is
#: unique, non-null and total over every row this table can show.
#:
#: The expressions are read-only here; the ``ORDER BY`` that consumes them is a
#: fixed literal with bound ``CASE`` arms (04-04), because a mapping lookup spliced
#: into a statement is an ``ast.Subscript`` and the write census refuses it.
SORTABLE_COLUMNS = {
    "essid": "a.essid",
    "bssid": "a.bssid",
    "security_class": "a.security_class",
    "band": "a.band",
    "channel": "a.channel",
    "best_power": "a.best_power",
    "vendor": "p.manufacturer",
    "first_seen": "a.first_seen_utc",
    "last_seen": "a.last_seen_utc",
}

#: The PQC sort keys: three names the table may sort by that are NOT columns (07.2).
#:
#: A PQC verdict is decided at read time by ``backend/pqc.classify`` (D-149) and is no
#: column at all. The ``ORDER BY`` reaches it through the per-request
#: ``PQC_RANK_SQL_NAME`` function, and the page literal's two PQC arms name exactly
#: these three in their ``:sort IN (...)`` lists (a census compares them).
#:
#: **The three are aliases of ONE ordinal** (``pqc.ordinal``: broken_today <
#: quantum_vulnerable < 64 < 128 < pqc_safe, unknown last). D-158 says the NIST
#: column shares the bits column's sort key, and the frontend's column id equals its
#: sort id (07.2-RESEARCH Pattern 4, A6), so each PQC column sends its own name and
#: all three must give byte-identical orderings (D-156, D-161).
PQC_SORT_KEYS = ("pqc", "pqc_bits", "pqc_nist")

#: The derived sort keys: every name the table may sort by that is NOT a column.
#:
#: They stay out of ``SORTABLE_COLUMNS`` because that mapping is a COLUMN map and a
#: test reads ``PRAGMA table_info`` over every expression in it. The route accepts
#: ``SORTABLE_COLUMNS`` plus this tuple and refuses anything else with a 422.
#:
#: **AMENDED BY PHASE 07.3 (D-181).** ``state`` joins: the verdict is decided at read
#: time by ``backend/geo.py`` (D-170), so it is no column either, and it is NOT a PQC
#: alias -- it has its own two arms and its own per-request ``GEO_RANK_SQL_NAME``
#: function. That is why ``PQC_SORT_KEYS`` is named separately.
#:
#: **AMENDED BY PHASE 24 (D-581).** ``collector`` and ``kismet_type`` join: both are
#: decided from per-request preloads (the family from ``session_families``, the type
#: from ``kismet_device``), so neither is a column of ``ap_session``.
DERIVED_SORT_KEYS = PQC_SORT_KEYS + ("state", "collector", "kismet_type", "pmf", "mobile")

#: The two accepted sort-direction tokens, lower-case (D-64).
#:
#: A tuple rather than a free string for the same reason as ``SORTABLE_COLUMNS``:
#: the request carries a token that must be a MEMBER, never text that becomes SQL.
SORT_DIRECTIONS = ("asc", "desc")

#: The page size used when the caller names none, and the ceiling they cannot pass.
#:
#: D-65: offset/limit paging with a total count, because a few thousand rows per session
#: (measured) is a small set, the table needs a row count, and TanStack Table
#: (fixed by spec section 3) expects offset paging. **The cap is what bounds the
#: response** -- it is the whole reason paging is here rather than returning every
#: row -- so it is declared ONCE, here, and the route validates against this
#: constant rather than against a number of its own. Two layers holding two
#: ceilings is how a bound drifts without anything failing.
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

#: The name the Unicode casefold SQL function is registered under (D-76).
#:
#: Declared as a constant, not written twice, so the tests have a DECLARED
#: SUBJECT -- the ``PROBE_READER_SCOPE`` argument.
#:
#: **This is the FIRST SQL-function registration anywhere in this repo.** There is
#: no analog under ``backend/``, ``cli.py`` or ``engine/``; ``_open`` below is the
#: only connection-construction site and is therefore the only candidate host.
#:
#: **Why a Python function rather than SQLite's own folding.** SQLite's built-in
#: pattern operator and its ``lower()`` both fold ASCII ONLY. Measured: matching
#: ``'CAFÉ'`` against the pattern ``'%é%'`` returns 0 rows, and ``lower('Ä')``
#: returns ``'Ä'`` unchanged. So an accented ESSID silently fails to match its own
#: name -- a wrong answer with nothing to announce it, which is the class of
#: failure this project exists to refuse. ``str.casefold`` is Unicode-correct, so
#: the search finds the name the operator typed. This is also why D-76 replaced
#: D-63's escape-the-search-term mechanism while preserving its property:
#: ``instr()`` treats its needle as a LITERAL, so the ``_``-wildcard over-match
#: (hundreds of a capture's ESSIDs contain ``_``) cannot return by omission -- there is no
#: escape left to forget.
#:
#: **The pattern operator's NAME is deliberately not spelled anywhere in this
#: file.** ``T-04-10``'s criterion is a token count over this source, and prose
#: that quotes the token it forbids makes the gate green-by-wording rather than
#: green-by-code -- the self-invalidating-gate shape this repository has hit
#: before (``04-02-SUMMARY.md``, deviation 2). The facts above are unchanged; only
#: the literal token is gone, and the count now measures the SQL.
#:
#: **``str.casefold`` RAISES on ``None``.** Every nullable column handed to it must
#: be wrapped in ``coalesce(col, '')``: ``ap.manufacturer`` is NULL on dozens of
#: rows (measured), and ``ap_session.essid`` is nullable in the schema.
PYFOLD_SQL_NAME = "pyfold"

#: The names the two PQC SQL functions are registered under (07.2, D-156, D-162).
#:
#: Declared as constants for the same reason as ``PYFOLD_SQL_NAME``: the SQL that
#: calls them is a fixed literal, and the registration site names them from here.
#: ``pqc_bucket(bssid, privacy_raw, cipher_raw, auth_raw)`` returns the verdict's
#: bucket (the filter guard); ``pqc_rank(...)`` returns ``pqc.ordinal`` of it, an
#: integer 0..4 or NULL for unknown (the sort arms).
#:
#: **Unlike pyfold they are registered PER REQUEST, not in ``_open``.** Their
#: closure is :func:`_pqc_classifier`, which holds THIS session's beacon-IE map
#: (D-56), so a connection-global registration would have no session to bind. The
#: verdict is still decided only by ``backend/pqc.py`` (D-149); SQL never sees a
#: rule, only the answer.
PQC_BUCKET_SQL_NAME = "pqc_bucket"
PQC_RANK_SQL_NAME = "pqc_rank"

#: The name the State sort function is registered under (07.3, D-181).
#:
#: ``geo_rank(bssid, est_lat, est_lon, est_method)`` returns ``geo.rank`` of the
#: verdict: ``"0:" + code`` for a state, ``"1:..."`` for uncertain, ``"2"`` for
#: outside the US, NULL for unknown. Registered PER REQUEST, like the PQC pair, because
#: its closure is :func:`_geo_classifier`, which holds THIS session's interp radius
#: map, kind='ap' sighted set and ``has_track`` (D-56). The rule stays in
#: ``backend/geo.py``; SQL sees only the answer.
GEO_RANK_SQL_NAME = "geo_rank"

#: ``collector_rank(bssid)`` returns the collector's rank for this request's session
#: (airodump 0, kismet 1, unknown 2); ``kismet_type_rank(bssid)`` returns the stored
#: Kismet type text, NULL on an airodump row (D-581). Registered per request, like the
#: PQC and geo pairs, over the Task-1 preloads; SQL sees only the answer.
COLLECTOR_RANK_SQL_NAME = "collector_rank"
KISMET_TYPE_RANK_SQL_NAME = "kismet_type_rank"
COLLECTOR_RANKS = {"airodump": 0, "kismet": 1}
COLLECTOR_RANK_UNKNOWN = 2

#: ``pmf_rank(bssid)`` / ``mobile_rank(bssid)`` return the value rank of the row's PMF /
#: Mobile state (NULL for n/a and unknown); ``pmf_state_rank`` / ``mobile_state_rank``
#: return n/a 0, unknown 1 for the NULL group (Phase 25, Pitfall 5). Registered per request
#: over the :func:`_collector_fields_for` preload; SQL sees only the answer.
PMF_RANK_SQL_NAME = "pmf_rank"
PMF_STATE_RANK_SQL_NAME = "pmf_state_rank"
MOBILE_RANK_SQL_NAME = "mobile_rank"
MOBILE_STATE_RANK_SQL_NAME = "mobile_state_rank"
#: Ascending: Required, Capable, Not offered (absent), malformed. Unknown sorts after them.
PMF_RANKS = {"required": 0, "capable": 1, "absent": 2, "malformed": 3}
#: Ascending: Yes, No.
MOBILE_RANKS = {True: 0, False: 1}
STATE_RANKS = {"na": 0, "unknown": 1}

#: The value ``geo_rank`` returns for an AP whose interp radius is ambiguous (D-78).
#:
#: A sentinel the SQL function returns INSTEAD OF RAISING. An exception raised inside
#: a SQLite user function surfaces as ``sqlite3.OperationalError`` ("user-defined
#: function raised exception"). ``structural_failure_handler`` (registered for
#: ``sqlite3.Error`` in ``backend/app.py``) does catch that, but its ``str(exc)`` is
#: SQLite's generic text, so the 500 body would lose the D-78 condition-and-count
#: message -- and because the sort evaluates over the whole session, EVERY page would
#: fail, not only the one holding the AP.
#:
#: The sentinel never reaches the wire: the row loop's ``geo_verdict`` call (and
#: ``err_for_estimate`` before it) raises ``AmbiguousEstimateError`` for that AP, so
#: the refusal is page-scoped like every other networks ordering (D-78, D-54).
#: ``"9:"`` is never confused with a real rank (``"0:"``, ``"1:"``, ``"2"``).
#:
#: **Where it sorts (WR-05, 07.3 code review).** Under BINARY alone ``"9:"`` sorts
#: after every real rank only ASCENDING; descending it would sort FIRST, so
#: ``dir=desc`` would refuse page 1, the page the operator lands on. The page
#: literal therefore leads the State keys with a direction-free key -- 0 for a real
#: rank, 1 for this sentinel, 2 for unknown (NULL) -- so the ambiguous AP sits after
#: every real rank and before the unknown rows in BOTH directions. The literal
#: spells the value as ``'9:ambiguous'`` (every statement is a literal); a test
#: asserts it equals this constant.
GEO_RANK_AMBIGUOUS = "9:ambiguous"


def _geo_rank_callable(geo_verdict):
    """The ``GEO_RANK_SQL_NAME`` callback over one request's :func:`_geo_classifier`.

    Catches ONLY :class:`AmbiguousEstimateError`, returning ``GEO_RANK_AMBIGUOUS``;
    every other exception propagates (see ``GEO_RANK_AMBIGUOUS`` for why).
    """

    def geo_rank(bssid, est_lat, est_lon, est_method):
        try:
            return geo.rank(geo_verdict(bssid, est_lat, est_lon, est_method))
        except AmbiguousEstimateError:
            return GEO_RANK_AMBIGUOUS

    return geo_rank


@contextlib.contextmanager
def _open(db):
    """Open ``db`` and close it in a ``finally``, whatever the body does.

    Every connection this module hands out carries ``PYFOLD_SQL_NAME``, because
    the registration happens HERE and not in the one search function. ``_open`` is
    the only connection-construction site in ``backend/``
    (``test_no_second_engine_is_constructed_anywhere_under_backend`` keeps it that
    way), so a future query CANNOT be written against a connection that lacks the
    capability -- the same structural-inheritance argument as D-42, D-44, D-50,
    D-52 and D-57: breaking must require explicitly asking to.

    It is registered as DETERMINISTIC so SQLite may use it in a WHERE or index
    context, and so two identical queries can never disagree about one value.
    """
    con = sqlite3.connect(db)
    con.create_function(PYFOLD_SQL_NAME, 1, str.casefold, deterministic=True)
    try:
        yield con
    finally:
        con.close()


def live_sessions_by_id(con, ids):
    """``{id: {"session_key", "name"}}`` for the ids that are live sessions; ``{}`` if none.

    One batched read over ``json_each`` (the ``db_fingerprint`` shape). The pair
    (id, session_key) is what a write route verifies so a stale tab can never act on
    a reused id (plan 17-04, research Pitfall 7).
    """
    if not _has_session_table(con):
        return {}
    rows = con.execute(
        "SELECT id, session_key, name FROM session"
        " WHERE id IN (SELECT value FROM json_each(:ids))",
        {"ids": json.dumps(sorted(set(ids)))},
    ).fetchall()
    return {r[0]: {"session_key": r[1], "name": r[2]} for r in rows}


def _has_session_table(con):
    """Whether this database carries a ``session`` table yet.

    Asked of ``sqlite_master`` rather than inferred from an exception, per the
    module docstring: a fresh database is a real empty answer, a corrupt one is
    not, and only a structural check tells them apart.
    """
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
    )


def _has_session_label_table(con):
    """Whether this database carries the PROWL-owned ``session_label`` table yet.

    Structural, from ``sqlite_master``, exactly as :func:`_has_session_table`. The
    table is created lazily by the first rename (17-04); a read never creates it
    (D-397, T-17-29).
    """
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name = 'session_label'"
        ).fetchone()[0]
    )


def session_labels(con):
    """``{session_key: label}`` for every labelled session; ``{}`` without the table.

    The one guarded read behind every display-name merge (D-397, D-416). It never
    writes and never creates the table, so a database that has no labels behaves
    exactly as before.
    """
    if not _has_session_label_table(con):
        return {}
    return dict(con.execute("SELECT session_key, label FROM session_label"))


def _has_session_setup_table(con):
    """Whether this database carries the ``session_setup`` side table yet.

    Structural, from ``sqlite_master``, exactly as :func:`_has_session_label_table`.
    The table is created by ingest or by server startup; a read never creates it
    (D-538).
    """
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name = 'session_setup'"
        ).fetchone()[0]
    )


def session_setup_by_id(con, ids):
    """``{session_id: (capture_bands, bands_source, hop_ms, hop_source)}``; ``{}`` without the table.

    A separate guarded literal read merged in Python by the caller, the
    :func:`session_labels` precedent (D-538). It is deliberately NOT a JOIN onto the
    session read: a join fails with no-such-table on a database that predates the side
    table, and table-dependent SQL would stop being one literal (see the recorded
    rationale near the report reads). Ids are bound through ``json_each(:ids)``.
    """
    if not _has_session_setup_table(con):
        return {}
    rows = con.execute(
        "SELECT session_id, capture_bands, bands_source, hop_ms, hop_source"
        " FROM session_setup WHERE session_id IN (SELECT value FROM json_each(:ids))",
        {"ids": json.dumps(sorted(set(ids)))},
    ).fetchall()
    return {r[0]: (r[1], r[2], r[3], r[4]) for r in rows}


def session_impact(con, ids):
    """What deleting ``ids`` would remove versus keep (SESS-08, SESS-11, D-417).

    ``removed`` is seen only inside the selection; ``kept`` is also seen in a session
    outside it. Networks exclude the placeholder BSSIDs (the same predicate the read
    layer uses); clients are not filtered (DATA-03). Read-only; every statement is a
    literal bound to ``:ids`` through ``json_each`` (D-424).
    """
    ids_json = json.dumps(sorted({int(i) for i in ids}))
    params = {"ids": ids_json}
    net_total = con.execute(
        "SELECT count(DISTINCT a.bssid) FROM ap_session a"
        " WHERE a.session_id IN (SELECT value FROM json_each(:ids))"
        " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
        params,
    ).fetchone()[0]
    net_removed = con.execute(
        "SELECT count(DISTINCT a.bssid) FROM ap_session a"
        " WHERE a.session_id IN (SELECT value FROM json_each(:ids))"
        " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
        " AND NOT EXISTS (SELECT 1 FROM ap_session o WHERE o.bssid = a.bssid"
        " AND o.session_id NOT IN (SELECT value FROM json_each(:ids)))",
        params,
    ).fetchone()[0]
    cli_total = con.execute(
        "SELECT count(DISTINCT c.mac) FROM client_session c"
        " WHERE c.session_id IN (SELECT value FROM json_each(:ids))",
        params,
    ).fetchone()[0]
    cli_removed = con.execute(
        "SELECT count(DISTINCT c.mac) FROM client_session c"
        " WHERE c.session_id IN (SELECT value FROM json_each(:ids))"
        " AND NOT EXISTS (SELECT 1 FROM client_session o WHERE o.mac = c.mac"
        " AND o.session_id NOT IN (SELECT value FROM json_each(:ids)))",
        params,
    ).fetchone()[0]
    return {
        "networks": {"total": net_total, "removed": net_removed, "kept": net_total - net_removed},
        "clients": {"total": cli_total, "removed": cli_removed, "kept": cli_total - cli_removed},
    }


def _has_session_tombstone_table(con):
    """Whether this database carries the PROWL-owned ``session_tombstone`` table yet.

    Structural, exactly as :func:`_has_session_label_table`: the table is created by
    the first delete (17-08) and a read never creates it (T-17-54).
    """
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name = 'session_tombstone'"
        ).fetchone()[0]
    )


def _tombstone_dict(row):
    if row is None:
        return None
    return {"id": row[0], "session_key": row[1], "label": row[2], "deleted_utc": row[3]}


def latest_tombstone_for_key(con, key):
    """The newest tombstone for ``key`` as a dict, or ``None`` (also without the table)."""
    if not _has_session_tombstone_table(con):
        return None
    return _tombstone_dict(
        con.execute(
            "SELECT id, session_key, label, deleted_utc FROM session_tombstone"
            " WHERE session_key = ? ORDER BY tombstone_id DESC LIMIT 1",
            (key,),
        ).fetchone()
    )


def latest_tombstone_for_id(con, session_id):
    """The newest tombstone for ``session_id`` as a dict, or ``None``."""
    if not _has_session_tombstone_table(con):
        return None
    return _tombstone_dict(
        con.execute(
            "SELECT id, session_key, label, deleted_utc FROM session_tombstone"
            " WHERE id = ? ORDER BY tombstone_id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    )


def tombstones_for_keys(con, keys):
    """``{key: tombstone}`` for each of ``keys`` that has a tombstone and is NOT live (D-406).

    One literal: the latest tombstone per key, excluding any key a live ``session`` row
    holds (a re-ingested session is no longer deleted). ``{}`` without the table.
    """
    keys = list(keys)
    if not keys or not _has_session_tombstone_table(con) or not _has_session_table(con):
        return {}
    rows = con.execute(
        "SELECT t.id, t.session_key, t.label, t.deleted_utc FROM session_tombstone t"
        " WHERE t.session_key IN (SELECT value FROM json_each(?))"
        " AND t.tombstone_id = (SELECT max(u.tombstone_id) FROM session_tombstone u"
        "  WHERE u.session_key = t.session_key)"
        " AND NOT EXISTS (SELECT 1 FROM session s WHERE s.session_key = t.session_key)",
        (json.dumps(keys),),
    ).fetchall()
    return {r[1]: _tombstone_dict(r) for r in rows}


def compare_sessions(db, keys):
    """Live sessions whose ``session_key`` is in ``keys``, as dicts (CMP-03, D-441).

    One literal bound through ``json_each(:keys)``. A missing key is simply absent: the
    handler decides between 404 and a tombstone refusal (D-403, D-406). ``label`` is the
    display name over the PROWL-owned labels (D-416). ``capture_bands``, ``bands_source``,
    ``hop_ms`` and ``hop_source`` come from a separate guarded ``session_setup`` read
    merged here (D-538); all four are None without the table or the row. Read-only (D-443).
    """
    with _open(db) as con:
        if not _has_session_table(con):
            return []
        rows = con.execute(
            "SELECT id, session_key, name, start_utc, has_track, band, interface,"
            " driver, dwell_ms, collector FROM session"
            " WHERE session_key IN (SELECT value FROM json_each(:keys))"
            " ORDER BY start_utc, session_key",
            {"keys": json.dumps(sorted(set(keys)))},
        ).fetchall()
        labels = session_labels(con)
        setup = session_setup_by_id(con, [r[0] for r in rows])
        families = _session_families(con)
        return [
            {
                "id": r[0],
                "session_key": r[1],
                "collector_kind": families.get(r[0]),
                "name": r[2],
                "label": display_name(labels, r[1], r[2]),
                "start_utc": r[3],
                "has_track": r[4],
                "band": r[5],
                "interface": r[6],
                "driver": r[7],
                "dwell_ms": r[8],
                "collector": r[9],
                "capture_bands": setup.get(r[0], (None,) * 4)[0],
                "bands_source": setup.get(r[0], (None,) * 4)[1],
                "hop_ms": setup.get(r[0], (None,) * 4)[2],
                "hop_source": setup.get(r[0], (None,) * 4)[3],
            }
            for r in rows
        ]


def compare_presence(db, session_ids):
    """One dict per non-placeholder ``ap_session`` row of ``session_ids`` (CMP-03, CMP-04).

    Carries ``locally_admin`` (D-430, the randomized flag) and a per-row ``err_m`` from
    :func:`err_for_estimate` on the SAME connection. An ambiguous estimate is flagged
    (``err_m`` None, ``ambiguous`` True) and the row is KEPT: the BSSID must still be
    classified, and one ambiguous AP must not blank a comparison (D-434, D-449). The
    placeholder pair is excluded with the Phase 13 predicate. ``vendor`` is the stored
    ``ap.manufacturer`` copied, never looked up (D-476). ``pmf``, ``mobile`` and ``span_m``
    are the three-state values from the row's OWN session (D-626). ``privacy_raw``,
    ``cipher_raw``, ``auth_raw`` (stored airodump evidence) and ``crypt_bitfield`` (the
    Kismet evidence, None on an airodump session) feed the security explanation (D-656).
    Ordered by bssid then session id. Read-only (D-443).

    WR-03: a thin wrapper over :func:`compare_presence_and_pmf`, the read production uses,
    so the two presence entry points cannot drift apart.
    """
    return compare_presence_and_pmf(db, session_ids)[0]


def _presence_select(con, ids):
    return con.execute(
        "SELECT a.session_id, a.bssid, a.essid, a.hidden, a.channel, a.band,"
        " a.security_class, a.best_power, a.est_lat, a.est_lon, a.est_method,"
        " a.is_self, p.locally_admin, p.manufacturer,"
        " a.privacy_raw, a.cipher_raw, a.auth_raw FROM ap_session a"
        " JOIN ap p ON p.bssid = a.bssid"
        " WHERE a.session_id IN (SELECT value FROM json_each(:ids))"
        " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
        " ORDER BY a.bssid, a.session_id",
        {"ids": json.dumps(ids)},
    ).fetchall()


def _presence_rows(con, rows, fields_by_session):
    """The row dicts of :func:`compare_presence`, given the shared per-session fields."""
    # XCK-03 (plan 26-07): ONE radius prefetch per Kismet session, same as the map.
    families = _session_families(con)
    radius_by_session = {
        sid: _native_radius_map(con, sid) if families.get(sid) == "kismet" else {}
        for sid in {r[0] for r in rows}
    }
    # D-656: ONE bitfield prefetch per Kismet session.
    bits_by_session = {
        sid: _kismet_bitfields_for(con, sid) if families.get(sid) == "kismet" else None
        for sid in {r[0] for r in rows}
    }
    out = []
    for (sid, bssid, essid, hidden, channel, band, security, power,
         est_lat, est_lon, est_method, is_self, locally_admin, manufacturer,
         privacy_raw, cipher_raw, auth_raw) in rows:
        fields = fields_by_session[sid]
        ambiguous = False
        interp_err = None
        if est_method != "native_peak":
            try:
                interp_err = err_for_estimate(
                    con, sid, bssid, est_method, est_lat, est_lon
                )
            except AmbiguousEstimateError:
                interp_err = None
                ambiguous = True
        basis = _err_fields(
            est_method,
            est_lat,
            families.get(sid),
            interp_err,
            radius_by_session[sid].get(bssid) if est_method == "native_peak" else None,
        )
        err_m = basis["err_m"]
        out.append(
            {
                "session_id": sid,
                "bssid": bssid,
                "essid": essid,
                "hidden": hidden,
                "channel": channel,
                "band": band,
                "security_class": security,
                "best_power": power,
                "est_lat": est_lat,
                "est_lon": est_lon,
                "est_method": est_method,
                "is_self": bool(is_self),
                "locally_admin": bool(locally_admin),
                "vendor": manufacturer,
                "err_m": err_m,
                "err_basis": basis["err_basis"],
                "crosscheck_reason": basis["crosscheck_reason"],
                "radius_source_m": basis["radius_source_m"],
                "ambiguous": ambiguous,
                "pmf": fields.pmf(bssid),
                "mobile": fields.mobile(bssid),
                "span_m": fields.span(bssid),
                "privacy_raw": privacy_raw,
                "cipher_raw": cipher_raw,
                "auth_raw": auth_raw,
                "crypt_bitfield": (bits_by_session[sid] or {}).get(bssid),
            }
        )
    return out


def _pmf_states(fields_by_session, ids):
    out = {}
    for sid in ids:
        default = fields_by_session[sid].default_pmf
        reason = default["reason"] if default["state"] == "unknown" else None
        out[sid] = reason if reason in ("beacons_not_parsed", "pre_v3") else None
    return out


def compare_session_pmf_states(db, session_ids):
    """``{session_id: None | 'beacons_not_parsed' | 'pre_v3'}`` for the compare disclosure (D-632).

    From each session's :class:`CollectorFields` session-level PMF default, built once per
    session: ``None`` when the session can supply PMF per row, ``beacons_not_parsed`` for an
    airodump drive whose beacons were not read, ``pre_v3`` for a Kismet drive ingested before
    v3. Every id is present. Read-only (D-443).
    """
    ids = sorted({int(i) for i in session_ids})
    with _open(db) as con:
        return _pmf_states({sid: _collector_fields_for(con, sid) for sid in ids}, ids)


def compare_presence_and_pmf(db, session_ids):
    """``(compare_presence, compare_session_pmf_states)`` from ONE collector-field build per session.

    D-672: a behaviour-identical speedup. Each session's :class:`CollectorFields` is built
    once and shared by the presence rows and the PMF disclosure (D-626, D-632). Read-only.
    """
    ids = sorted({int(i) for i in session_ids})
    with _open(db) as con:
        fields_by_session = {sid: _collector_fields_for(con, sid) for sid in ids}
        rows = _presence_select(con, ids)
        return _presence_rows(con, rows, fields_by_session), _pmf_states(fields_by_session, ids)


def compare_fixes(db, session_ids):
    """``{session_id: [(t_utc, lat, lon), ...]}`` ordered by time; every id present (CMP-05).

    The covering drive's real ``gps_fix`` rows, the only evidence the coverage test may
    read (D-432). An id with no fixes maps to ``[]``. Read-only (D-443).
    """
    ids = sorted({int(i) for i in session_ids})
    out = {i: [] for i in ids}
    with _open(db) as con:
        for sid, t_utc, lat, lon in con.execute(
            "SELECT session_id, t_utc, lat, lon FROM gps_fix"
            " WHERE session_id IN (SELECT value FROM json_each(:ids))"
            " ORDER BY session_id, t_utc",
            {"ids": json.dumps(ids)},
        ):
            out[sid].append((t_utc, lat, lon))
    return out


def compare_meta_files(db, session_ids):
    """``{session_id: [filename, ...]}`` of the stored ``.meta`` basenames, sorted (D-448).

    The input of the ``tz_default`` replay; no engine or schema change. Every requested
    id is present. Read-only (D-443).
    """
    ids = sorted({int(i) for i in session_ids})
    out = {i: [] for i in ids}
    with _open(db) as con:
        for sid, filename in con.execute(
            "SELECT session_id, filename FROM source_file WHERE kind = 'meta'"
            " AND session_id IN (SELECT value FROM json_each(:ids))",
            {"ids": json.dumps(ids)},
        ):
            out[sid].append(filename)
    for names in out.values():
        names.sort()
    return out


def deleted_sessions(con):
    """The latest tombstone of every tombstoned key that is not live, newest first (D-406)."""
    if not _has_session_tombstone_table(con) or not _has_session_table(con):
        return []
    rows = con.execute(
        "SELECT t.id, t.session_key, t.label, t.deleted_utc FROM session_tombstone t"
        " WHERE t.tombstone_id = (SELECT max(u.tombstone_id) FROM session_tombstone u"
        "  WHERE u.session_key = t.session_key)"
        " AND NOT EXISTS (SELECT 1 FROM session s WHERE s.session_key = t.session_key)"
        " ORDER BY t.deleted_utc DESC, t.tombstone_id DESC"
    ).fetchall()
    return [_tombstone_dict(r) for r in rows]


def first_deleted_session(db, keys):
    """The tombstone of the first of ``keys`` (in order) that was deleted, else ``None``."""
    keys = list(keys)
    with _open(db) as con:
        found = tombstones_for_keys(con, keys)
    for key in keys:
        if key in found:
            return found[key]
    return None


def session_by_key(con, key):
    """``(id, session_key, name, ingested_utc)`` of the live session with ``key``, or ``None``."""
    if not _has_session_table(con):
        return None
    return con.execute(
        "SELECT id, session_key, name, ingested_utc FROM session WHERE session_key = ?",
        (key,),
    ).fetchone()


def session_link(db, session_id, k):
    """Resolve a session link (id plus optional key) to one state (SESS-10, D-403).

    Returns ``{"state", "session", "tombstone"}``. With ``k``: the key live at the id is
    ``live``; live at another id is ``moved``; tombstoned is ``deleted``; unknown to this
    database while another session holds the id is ``mismatch`` (session and tombstone
    both ``None``: the view must never show the session now at that id); else
    ``missing``. Without ``k`` (a legacy bookmark): a live holder plus a tombstone for
    the id is ``interstitial``, a live holder alone is ``live``, a tombstone alone is
    ``deleted``, else ``missing``. ``deleted`` never carries the current holder. Reads
    only, behind has-table guards.
    """
    empty = {"state": "missing", "session": None, "tombstone": None}
    if not os.path.exists(db):
        return empty
    with _open(db) as con:
        labels = session_labels(con)

        def card(sid, key, name, when):
            return {
                "session_id": sid,
                "session_key": key,
                "display_name": display_name(labels, key, name),
                "ingested_utc": when,
            }

        held = live_sessions_by_id(con, [session_id]).get(session_id)
        holder = None
        if held is not None:
            when = con.execute(
                "SELECT ingested_utc FROM session WHERE id = ?", (session_id,)
            ).fetchone()[0]
            holder = card(session_id, held["session_key"], held["name"], when)
        if k is not None:
            live = session_by_key(con, k)
            if live is not None:
                state = "live" if live[0] == session_id else "moved"
                return {
                    "state": state,
                    "session": card(live[0], live[1], live[2], live[3]),
                    "tombstone": None,
                }
            tomb = latest_tombstone_for_key(con, k)
            if tomb is not None:
                return {"state": "deleted", "session": None, "tombstone": tomb}
            if holder is not None:
                return {"state": "mismatch", "session": None, "tombstone": None}
            return empty
        tomb = latest_tombstone_for_id(con, session_id)
        if holder is not None:
            state = "interstitial" if tomb is not None else "live"
            return {"state": state, "session": holder, "tombstone": tomb}
        if tomb is not None:
            return {"state": "deleted", "session": None, "tombstone": tomb}
        return empty


def display_name(labels, session_key, name):
    """The session's display name: the operator's label when set, else the engine name."""
    return labels.get(session_key) or name


def _has_beacon_tables(con):
    """Whether this database carries BOTH beacon side-tables the uptime read needs.

    Structural, from ``sqlite_master``, exactly as :func:`_has_session_table`: a
    database ingested before Phase 07.1 (or by the engine alone) simply has no
    ``beacon_file`` / ``tsf_sample`` table, and that is a real answer
    (``not_parsed``), not an error to sniff out of an exception.
    """
    return (
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('beacon_file', 'tsf_sample')"
        ).fetchone()[0]
        == 2
    )


def _has_beacon_ie_table(con):
    """Whether this database carries the ``beacon_ie`` side table the PQC read needs.

    Structural, from ``sqlite_master``, exactly as :func:`_has_beacon_tables`: a
    database ingested before Phase 07.1 (or by the engine alone) has no ``beacon_ie``
    table, and that is a real answer (every AP is classified from its CSV), not an
    error to sniff out of an exception (07.2-RESEARCH Pitfall 4).
    """
    return (
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'beacon_ie'"
        ).fetchone()[0]
        == 1
    )


def _has_handshake_table(con):
    """Whether this database carries the ``handshake_count`` side table (07.4).

    Structural, from ``sqlite_master``, exactly as :func:`_has_beacon_ie_table`: a
    database ingested before Phase 07.1 has no such table, and that is a real answer
    (the captured block is ``not_parsed``), not an error to sniff out of an exception
    (07.4-RESEARCH Pitfall 3).
    """
    return (
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'handshake_count'"
        ).fetchone()[0]
        == 1
    )


def _ie_dict(r):
    """One beacon_ie projection row as the mapping ``pqc.classify`` reads (bssid first)."""
    return {
        "ie_kind": r[1],
        "capability": r[2],
        "rsn_group": r[3],
        "rsn_pairwise": r[4],
        "rsn_akm": r[5],
        "rsn_raw_hex": r[6],
        "wpa1_group": r[7],
        "wpa1_pairwise": r[8],
        "wpa1_akm": r[9],
        "wpa1_raw_hex": r[10],
    }


def _beacon_ie_for(con, session_id):
    """``{bssid: ie}`` for every beacon_ie row of THIS session; ``{}`` with no table.

    ONE literal SELECT per page request, bound to ``session_id`` (D-56, T-07.2-12):
    another session's beacon of the same BSSID never decides this session's verdict.
    Only the ten columns ``pqc.classify`` reads are projected; the PMF,
    group-management and PMKID columns the parser also stores are never read by the
    CLASSIFIER (D-164). The PMF bits are read only by the 07.4 posture aggregator
    (:func:`pqc_posture`), in its own SELECT, and never reach a verdict (RESEARCH
    Pitfall 10).
    """
    if not _has_beacon_ie_table(con):
        return {}
    return {
        r[0]: _ie_dict(r)
        for r in con.execute(
            "SELECT bssid, ie_kind, capability, rsn_group, rsn_pairwise, rsn_akm,"
            " rsn_raw_hex, wpa1_group, wpa1_pairwise, wpa1_akm, wpa1_raw_hex"
            " FROM beacon_ie WHERE session_id = ?",
            (session_id,),
        )
    }


def _has_kismet_device_table(con):
    """Whether this database carries the ``kismet_device`` side table (Phase 24).

    Structural, from ``sqlite_master``: a database that never ingested a Kismet
    capture has no such table, and that is a real answer (every row is airodump),
    not an error to sniff out of an exception.
    """
    return (
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'kismet_device'"
        ).fetchone()[0]
        == 1
    )


def _kismet_types_for(con, session_id):
    """``{mac: kismet_type}`` for every kind='ap' kismet_device row of ONE session.

    ``{}`` when the database has no ``kismet_device`` table. ONE literal SELECT bound
    to ``session_id`` and guarded by ``sqlite_master`` rather than a JOIN: the 07.2
    precedent is that a JOIN naming an absent table fails the whole statement on a
    pure-airodump database (D-581). The value is the capture-derived Kismet type text
    as stored (D-555); every visible sink renders it as capture text.
    """
    if not _has_kismet_device_table(con):
        return {}
    return {
        r[0]: r[1]
        for r in con.execute(
            "SELECT mac, kismet_type FROM kismet_device WHERE session_id = ? AND kind = 'ap'",
            (session_id,),
        )
    }


#: Sentinel for ``_pqc_classifier(bits_map=...)``: "read the preload here".
_UNSET = object()


def _kismet_bitfields_for(con, session_id):
    """``{mac: crypt_bitfield}`` for ONE Kismet session's APs, or ``None`` (D-580).

    ``None`` when the database has no ``kismet_device`` table or this session holds no
    kind='ap' rows there (an airodump session): the caller then classifies exactly as
    before. ONE literal SELECT bound to ``session_id`` and guarded by ``sqlite_master``
    rather than a JOIN, the beacon_ie precedent (D-581, D-56). A NULL bitfield stays in
    the map as ``None`` so the classifier answers ``unknown / no_evidence``.
    """
    if not _has_kismet_device_table(con):
        return None
    bits = {
        r[0]: r[1]
        for r in con.execute(
            "SELECT mac, crypt_bitfield FROM kismet_device WHERE session_id = ? AND kind = 'ap'",
            (session_id,),
        )
    }
    return bits or None


#: The kismet_device columns the v3 read needs. A database whose side table lacks any of
#: them was written before v3 (D-613) and is answered "pre_v3" without naming a missing
#: column in any statement (RESEARCH Pitfall 2).
_KISMET_V3_READ_COLUMNS = frozenset(
    (
        "crypt_bitfield",
        "mfp_required",
        "mfp_supported",
        "box_min_lat",
        "box_min_lon",
        "box_max_lat",
        "box_max_lon",
        "peak_lat",
        "peak_lon",
    )
)


def _table_sql(con, table):
    """The stored ``CREATE TABLE`` text of ``table``, or ``None`` with no such table.

    Read from ``sqlite_master`` rather than ``PRAGMA table_info``: the query connection's
    authorizer denies every PRAGMA that carries an argument (``backend/query.py``
    ``_deny_writes``), so a PRAGMA probe would fail there. SQLite rewrites this text on
    ``ALTER TABLE ... ADD / DROP COLUMN``, so it names exactly the columns the table has.
    """
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return None if row is None else row[0]


def _kismet_side_columns(con):
    """The v3 ``kismet_device`` read columns the table actually has (empty with no table)."""
    sql = _table_sql(con, "kismet_device")
    return {c for c in _KISMET_V3_READ_COLUMNS if sql and re.search(rf"\b{c}\b", sql)}


def _kismet_side_version(con, session_id):
    """The side-schema version this session was ingested under: ``3`` or ``None``.

    ``None`` means "ingested before v3" (D-613): the session's ``kismet_capture`` row has a
    NULL ``side_version``, the column does not exist yet, or there is no ``kismet_capture``
    table at all. ONE literal SELECT bound to ``session_id``, guarded by ``sqlite_master``
    and a column probe over the stored table text, never a JOIN. Read-only.
    """
    sql = _table_sql(con, "kismet_capture")
    if not (sql and re.search(r"\bside_version\b", sql)):
        return None
    row = con.execute(
        "SELECT side_version FROM kismet_capture WHERE session_id = ?", (session_id,)
    ).fetchone()
    return None if row is None else row[0]


def _is_pre_v3(con, session_id):
    """True when ``session_id`` was ingested before the v3 side schema (D-613, D-614).

    Pre-v3 means no recorded side version or one below 3. A LATER version still carries
    the v3 data, so this is never an equality test against 3. Both the collector-field
    reads and the alerts block use this one predicate, so they agree about a session.
    """
    v = _kismet_side_version(con, session_id)
    return not (isinstance(v, int) and not isinstance(v, bool) and v >= 3)


@dataclasses.dataclass(frozen=True)
class CollectorFields:
    """PMF, Mobile and span for every device of ONE session, as three-state dicts.

    Built once per request by :func:`_collector_fields_for`; a lookup for a mac the session
    does not hold returns the session-level default, so a row's values always come from its
    own session (D-626).
    """

    pmf_by_mac: dict
    mobile_by_mac: dict
    span_by_mac: dict
    default_pmf: dict
    default_mobile: dict
    default_span: dict
    # Kismet only: each AP's (ie_kind, mfpc, mfpr) entry, the input posture card 7 counts.
    pmf_entries_by_mac: dict = dataclasses.field(default_factory=dict)

    def pmf_entries(self):
        return dict(self.pmf_entries_by_mac)

    def pmf(self, mac):
        return dict(self.pmf_by_mac.get(mac, self.default_pmf))

    def mobile(self, mac):
        return dict(self.mobile_by_mac.get(mac, self.default_mobile))

    def span(self, mac):
        return dict(self.span_by_mac.get(mac, self.default_span))

    def pmf_rank(self, mac):
        """Value rank for the PMF sort, or None for n/a and unknown."""
        s = self.pmf_by_mac.get(mac, self.default_pmf)
        return PMF_RANKS[s["value"]] if s["state"] == "value" else None

    def pmf_state_rank(self, mac):
        s = self.pmf_by_mac.get(mac, self.default_pmf)
        return STATE_RANKS.get(s["state"])

    def mobile_rank(self, mac):
        """Value rank for the Mobile sort, or None for n/a and unknown."""
        s = self.mobile_by_mac.get(mac, self.default_mobile)
        return MOBILE_RANKS[s["value"]] if s["state"] == "value" else None

    def mobile_state_rank(self, mac):
        s = self.mobile_by_mac.get(mac, self.default_mobile)
        return STATE_RANKS.get(s["state"])


def _collector_fields_for(con, session_id):
    """The :class:`CollectorFields` of ``session_id`` (D-607, D-608, D-609, D-613, D-618).

    airodump: PMF from this session's ``beacon_ie`` through ``posture._pmf_row``
    (``beacons_not_parsed`` when no .cap was read, D-609); Mobile and span are
    ``na("airodump")``. Kismet: PMF through ``field_state.kismet_pmf_entry`` and the same
    ``_pmf_row``; Mobile and span through ``field_state.mobile_states`` over the stored box
    and peak with the one haversine. A Kismet session written before v3, or a database whose
    side table lacks the v3 columns, is ``unknown("pre_v3")`` for all three (D-613, Pitfalls
    2 and 3); a NULL inside a v3 session is the per-row reason, never ``pre_v3``.

    D-626: ONE literal SELECT per side table, bound to ``session_id`` and guarded by
    ``sqlite_master``; never a JOIN, never inside a UDF (Pattern 1). Kismet's average
    location columns are never read (CMP-05).
    """
    family = _session_families(con).get(session_id)
    fs = field_state
    if family != "kismet":
        na_air = fs.na("airodump")
        parsed = (
            _has_beacon_tables(con)
            and _session_beacons_parsed(con, session_id)
            and _has_beacon_ie_table(con)
        )
        if not parsed:
            return CollectorFields(
                {}, {}, {}, fs.unknown("beacons_not_parsed"), na_air, na_air
            )
        entries = {
            r[0]: (r[1], r[2], r[3])
            for r in con.execute(
                "SELECT bssid, ie_kind, rsn_mfpc, rsn_mfpr FROM beacon_ie WHERE session_id = ?",
                (session_id,),
            )
        }
        pmf = {b: fs.pmf_state(posture._pmf_row(e)) for b, e in entries.items()}
        return CollectorFields(pmf, {}, {}, fs.pmf_state(posture._pmf_row(None)), na_air, na_air)
    pre = fs.unknown("pre_v3")
    if (
        _is_pre_v3(con, session_id)
        or not _KISMET_V3_READ_COLUMNS <= _kismet_side_columns(con)
    ):
        return CollectorFields({}, {}, {}, pre, pre, pre)
    pmf, mobile, span, entries = {}, {}, {}, {}
    for mac, kind, bits, req, sup, a, b, c, d, plat, plon in con.execute(
        "SELECT mac, kind, crypt_bitfield, mfp_required, mfp_supported,"
        " box_min_lat, box_min_lon, box_max_lat, box_max_lon, peak_lat, peak_lon"
        " FROM kismet_device WHERE session_id = ?",
        (session_id,),
    ):
        if kind == "ap":
            entry = fs.kismet_pmf_entry(bits, req, sup)
            entries[mac] = entry
            pmf[mac] = fs.pmf_state(posture._pmf_row(entry))
        box = None if None in (a, b, c, d) else (a, b, c, d)
        peak = None if None in (plat, plon) else (plat, plon)
        mobile[mac], span[mac] = fs.mobile_states(box, peak, distance=hav)
    return CollectorFields(
        pmf,
        mobile,
        span,
        fs.pmf_state(posture._pmf_row(None)),
        fs.unknown("no_location"),
        fs.unknown("no_location"),
        entries,
    )


def _beacon_ie_row(con, session_id, bssid):
    """This AP's beacon_ie row in ONE session as a mapping, or ``None``.

    ``None`` when the session holds no IE for the BSSID or the database has no
    ``beacon_ie`` table at all (pre-7.1). Bound to BOTH ``session_id`` and ``bssid``
    (D-56): the detail API decides each observation from its own session only.
    """
    if not _has_beacon_ie_table(con):
        return None
    r = con.execute(
        "SELECT bssid, ie_kind, capability, rsn_group, rsn_pairwise, rsn_akm,"
        " rsn_raw_hex, wpa1_group, wpa1_pairwise, wpa1_akm, wpa1_raw_hex"
        " FROM beacon_ie WHERE session_id = ? AND bssid = ?",
        (session_id, bssid),
    ).fetchone()
    return None if r is None else _ie_dict(r)


def _pqc_classifier(con, session_id, *, ie_map=None, bits_map=_UNSET):
    """A per-request ``verdict(bssid, privacy_raw, cipher_raw, auth_raw)`` for ONE session.

    **The verdict is decided at READ time by ``backend/pqc.classify`` and nothing is
    stored (D-149).** A rule change therefore needs no re-ingest, a pre-7.1 session
    classifies from its CSV alone, and there is no stored figure for the three ingest
    routes to keep in parity. The beacon IE decides where this session holds one and
    the CSV is the fallback (D-151); the IE map is bound to ``session_id`` (D-56).

    **Why not a literal ``LEFT JOIN beacon_ie`` in the page SELECT, and why not a
    side table (07.2-RESEARCH Pattern 2).** A JOIN naming ``beacon_ie`` fails with
    "no such table" on every pre-7.1 database, and a table-dependent SQL variant
    would be a non-literal statement the census refuses. A stored verdict table
    would go stale on every rule change and would need writing on three ingest
    routes. One literal SELECT of this session's IE rows plus a dict lookup costs
    one query per request.

    The closure memoises on the FULL argument tuple, so ``pqc.classify`` runs at most
    once per AP per request (T-07.2-13), however many times a caller asks, and a hit
    can never return a verdict built from a different raw triple (WR-03: keyed by
    BSSID alone, a row from another session -- a future join, another index choice --
    would silently have been answered with the first row's CSV fields; D-56).

    ``ie_map`` (07.4) lets a caller that already read this session's
    :func:`_beacon_ie_for` map pass it in, so the posture aggregator reads
    ``beacon_ie`` once and counts the TKIP group cipher from the SAME map the verdict
    was decided from. ``None`` (every other caller) reads it here, exactly as before.

    **Kismet sessions (D-580).** A Kismet session's verdict is decided from Kismet's
    ``dot11_crypt_*`` bitfield by ``pqc.classify(..., kismet_bitfield=...)``. The
    preload (:func:`_kismet_bitfields_for`) follows the beacon_ie precedent, never a
    JOIN. ``bits_map`` unset reads it here; ``None`` means an airodump session and the
    existing call runs. The bitfield is part of the memo key, so a hit can never
    return a verdict built from different evidence (WR-03).
    """
    if ie_map is None:
        ie_map = _beacon_ie_for(con, session_id)
    if bits_map is _UNSET:
        bits_map = _kismet_bitfields_for(con, session_id)
    memo = {}

    def verdict(bssid, privacy_raw, cipher_raw, auth_raw):
        if bits_map is None:
            key = (bssid, privacy_raw, cipher_raw, auth_raw)
            if key not in memo:
                memo[key] = pqc.classify(privacy_raw, cipher_raw, auth_raw, ie_map.get(bssid))
            return memo[key]
        bits = bits_map.get(bssid)
        key = (bssid, privacy_raw, cipher_raw, auth_raw, bits)
        if key not in memo:
            memo[key] = pqc.classify(
                privacy_raw, cipher_raw, auth_raw, None, kismet_bitfield=bits
            )
        return memo[key]

    return verdict


def _radius_from_check(status, residual_m, summary):
    """One native fix's served radius state from its stored status and residual (XCK-03).

    The single derivation behind the table, the detail and the geo mirror: the radius is
    ``crosscheck.native_radius`` (D-641/D-642) and the basis is the three-state
    ``err_basis``. A radius that cannot be derived (no summary, or a positioned row the
    cross-check holds no fix for) is served as ``unknown`` / ``not_cross_checked`` with
    ``err_m`` None, never a bare null that reads as measured (SC3, T-26-19).
    """
    unknown = {
        "err_m": None,
        "err_basis": field_state.unknown("not_cross_checked"),
        "crosscheck_reason": None,
        "radius_source_m": None,
    }
    if summary is None or status is None:
        return unknown
    radius, basis = crosscheck.native_radius(status, residual_m, summary)
    if radius is None or basis is None:
        return unknown
    source = None
    if basis == "tested":
        source = residual_m
    elif basis == "session_p95":
        source = summary.get("ap_residual_p95_m")
    return {
        "err_m": radius,
        "err_basis": field_state.value(basis),
        "crosscheck_reason": status if status in crosscheck.UNTESTED_REASONS else None,
        "radius_source_m": source,
    }


def _native_radius_state(con, session_id, bssid):
    """The radius state of ONE native AP: ``position_check`` by primary key plus the summary.

    The side tables are probed through ``sqlite_master`` and never created (the read path
    runs no DDL); a database without them reads ``unknown`` / ``not_cross_checked``.
    """
    if (
        _table_sql(con, "position_check") is None
        or _table_sql(con, "position_check_summary") is None
    ):
        return _radius_from_check(None, None, None)
    row = con.execute(
        "SELECT status, residual_m FROM position_check WHERE session_id = ? AND mac = ?",
        (session_id, bssid),
    ).fetchone()
    summary = crosscheck.read_summary(con, session_id)
    if row is None:
        return _radius_from_check(None, None, summary)
    return _radius_from_check(row[0], row[1], summary)


def _native_radius_map(con, session_id):
    """``{mac: radius state}`` for a whole session in one SELECT plus one summary read.

    The per-session prefetch the table, the map and ``_geo_classifier`` share (TBL-06: no
    per-row scan). Empty when the side tables are absent or hold no summary row.
    """
    if (
        _table_sql(con, "position_check") is None
        or _table_sql(con, "position_check_summary") is None
    ):
        return {}
    summary = crosscheck.read_summary(con, session_id)
    if summary is None:
        return {}
    return {
        mac: _radius_from_check(status, residual_m, summary)
        for mac, status, residual_m in con.execute(
            "SELECT mac, status, residual_m FROM position_check WHERE session_id = ?",
            (session_id,),
        )
    }


def _err_fields(est_method, est_lat, family, interp_err_m, native_state):
    """``err_m`` plus its basis fields for one served AP row or observation (XCK-03).

    Native positioned row: the cross-check's radius state (``unknown`` while the check has
    not run). Interpolated row: the engine's radius with basis ``interpolation``. Every
    other row (measured by D-61, or unpositioned) is ``err_m`` None with ``na`` naming the
    row's own collector: the radius is not something that collector reports.
    """
    if est_method == "native_peak" and est_lat is not None:
        return native_state or _radius_from_check(None, None, None)
    if est_method == "strongest_interp":
        return {
            "err_m": interp_err_m,
            "err_basis": field_state.value("interpolation"),
            "crosscheck_reason": None,
            "radius_source_m": None,
        }
    collector = family if family in prowl_collectors.COLLECTOR_KINDS else "airodump"
    return {
        "err_m": None,
        "err_basis": field_state.na(collector),
        "crosscheck_reason": None,
        "radius_source_m": None,
    }


def _geo_classifier(con, session_id):
    """A per-request ``verdict(bssid, est_lat, est_lon, est_method)`` for ONE session.

    **The attribution is decided at READ time by ``backend/geo.py`` and nothing is
    stored (D-170)**: no side table, no column, no backfill, so a boundary-file or rule
    change needs no re-ingest. Every input is bound to ``session_id`` (D-56): this
    session's ``has_track``, its interp radii and its kind='ap' sighted set.

    **Why not call ``err_for_estimate`` per row, or inside a SQL callback (RESEARCH
    Pattern 2).** Inside a registered SQL function it would be a re-entrant query issued
    while the page statement is still running, and either way it is one query per AP.
    Instead three literal SELECTs run up front and the radius is a dict lookup.
    Plan 26-06 adds a fourth for a Kismet session: ``_native_radius_map`` (one SELECT), so a
    ``native_peak`` verdict is ``geo.attribute(lon, lat, math.ceil(radius))`` and agrees with
    the row's ``err_m`` (D-59, XCK-03; supersedes D-571's "no radius").

    **The value-set rule is MIRRORED, and refuses identically (D-59, D-77, D-78).** For a
    ``strongest_interp`` AP the candidate set is this session's kind='ap' interp
    sightings of that MAC at EXACTLY the estimate coordinates, and the answer is the
    single DISTINCT ``pos_err_m`` over it; any other count raises
    :class:`AmbiguousEstimateError` with the same arguments ``err_for_estimate`` would,
    so the geo radius and the row's ``err_m`` can never disagree. The figure is
    ``math.ceil``'d HERE, server-side (RESEARCH Pitfall 9), so ``position_err_m`` equals
    the ``±N`` the expanded row shows (D-115) and ``radius_m`` is that plus 250 (D-172).
    A ``strongest_sighting`` AP is sent ``position_err_m`` None, not 0 (WR-02, 07.3 code
    review): the engine computed no radius for it (D-61), and the wire carries null,
    never an invented zero (D-55), agreeing with the row's own ``err_m``. Its
    ``radius_m`` is the tolerance alone, the same figure as before.

    **Unknown names its cause (D-175, D-176), never a guess (D-09).** A session with no
    GPS track is ``no_track`` for every AP, and that check comes FIRST, overriding the
    sighting causes. (D-602: on a Kismet session an unplaced AP is ``not_placed`` /
    ``never_sighted`` whether or not a route was ingested; ``no_track`` is airodump-only.)
    Otherwise an unpositioned AP is ``not_placed`` when it has a
    kind='ap' sighting in this session and ``never_sighted`` when it has none. The
    ``kind = 'ap'`` filter is load-bearing (RESEARCH Pitfall 5): a sighting of any kind
    gives the wrong 169 / 86 split on ref-drive instead of 171 / 84.

    The engines write ``strongest_sighting`` and ``strongest_interp`` (airodump) and
    ``native_peak`` (Kismet, D-572: handled by the first arm of ``decide``). An
    ``est_method`` none of them writes is
    attributed with ``position_err_m`` None and ``error_known=False`` (WR-03, 07.3 code
    review): its precision is unknown, so it is never a confident ``state``; the
    containing state is named as an ``uncertain`` verdict's only candidate. A defensive
    arm, 0 rows on ref-drive.

    The closure memoises on the FULL argument tuple (WR-03 precedent), so
    ``geo.attribute`` runs at most once per distinct estimate per request (T-07.2-13).
    """
    row = con.execute("SELECT has_track FROM session WHERE id = ?", (session_id,)).fetchone()
    has_track = bool(row[0]) if row is not None else False
    # D-602: a Kismet session is decided by the one shared predicate (session_families,
    # the source-file-name rule cli.session_collector also uses). Computed once per
    # classifier, never per row; no side-table lookup, so airodump behaviour is unchanged.
    is_kismet = _session_families(con).get(session_id) == "kismet"
    # Plan 26-06 (XCK-03, D-59): a native position's radius is the cross-check's derived
    # radius, prefetched once per classifier so the geo radius and the row's err_m agree.
    native_radii = _native_radius_map(con, session_id) if is_kismet else {}
    radii = {}
    for mac, lat, lon, pos_err_m in con.execute(
        "SELECT mac, lat, lon, pos_err_m FROM sighting"
        " WHERE session_id = ? AND kind = 'ap'"
        " AND pos_source = 'interp' AND pos_err_m IS NOT NULL",
        (session_id,),
    ):
        radii.setdefault((mac, lat, lon), set()).add(pos_err_m)
    sighted = {
        r[0]
        for r in con.execute(
            "SELECT DISTINCT mac FROM sighting"
            " WHERE session_id = ? AND kind = 'ap'",
            (session_id,),
        )
    }
    memo = {}

    def decide(bssid, est_lat, est_lon, est_method):
        # D-572: a native Kismet position never comes from the track, so it needs no track
        # (RESEARCH Pitfall 4). Plan 26-06 (XCK-03) supersedes D-571 for the radius: it is
        # the cross-check's derived radius, ceiled like an interp radius (D-59), None only
        # while the cross-check has not run. A native row with no position falls through.
        if est_method == "native_peak" and est_lat is not None and est_lon is not None:
            err = native_radii.get(bssid, {}).get("err_m")
            return geo.attribute(est_lon, est_lat, math.ceil(err) if err is not None else None)
        # D-602: an unplaced Kismet device's cause never depends on the route; no_track is
        # an airodump-only cause. Runs before the has_track gate.
        if is_kismet and (est_lat is None or est_lon is None):
            return geo.unknown("not_placed" if bssid in sighted else "never_sighted")
        if not has_track:
            return geo.unknown("no_track")
        if est_lat is None or est_lon is None:
            return geo.unknown("not_placed" if bssid in sighted else "never_sighted")
        if est_method == "strongest_sighting":
            # WR-02 (07.3 code review): the engine computed no radius here (D-61), so the
            # position error is None, never an invented 0 (D-55); it agrees with the row's
            # err_m, and the radius is the tolerance alone, exactly as before (D-172).
            return geo.attribute(est_lon, est_lat, None)
        if est_method == "strongest_interp":
            values = radii.get((bssid, est_lat, est_lon), set())
            if len(values) != 1:
                raise AmbiguousEstimateError(bssid, session_id, est_method, len(values))
            (value,) = values
            return geo.attribute(est_lon, est_lat, math.ceil(value))
        # WR-03 (07.3 code review): an est_method the engine does not write has an
        # UNKNOWN position error, so the verdict never claims a confident state.
        return geo.attribute(est_lon, est_lat, None, error_known=False)

    def verdict(bssid, est_lat, est_lon, est_method):
        key = (bssid, est_lat, est_lon, est_method)
        if key not in memo:
            memo[key] = decide(*key)
        return memo[key]

    return verdict


def _session_beacons_parsed(con, session_id):
    """Whether ``session_id`` has at least one cap whose frames were read (D-143 amended).

    The status list is ``prowl_beacons.PARSED_CAP_STATUSES`` written as a SQL
    literal (every statement here is a literal; T-07.1-08), and a test asserts the
    two are equal. A session with no such row -- never parsed, or every cap
    missing / corrupt / skipped -- is ``not_parsed`` for every AP, never
    ``no_beacon``: "no beacon was seen" is only a claim a parse can make.
    """
    return (
        con.execute(
            "SELECT count(*) FROM beacon_file WHERE session_id = ? AND kind = 'cap'"
            " AND status IN ('complete', 'truncated')",
            (session_id,),
        ).fetchone()[0]
        > 0
    )


def _beacon_absence_provable(con, session_id, bssid):
    """WR-03: whether THIS AP's lack of a cap beacon was proven by a capture read.

    Gathers the two inputs of ``prowl_beacons.beacon_absence_provable`` for one AP in
    one session and defers to it, so the detail API and the parse-time D-134 count
    share one rule. Every SELECT is bound to ``session_id`` (D-56).
    """
    heard = dict(
        con.execute(
            "SELECT run_id, min(t_utc) FROM sighting"
            " WHERE session_id = ? AND kind = 'ap' AND mac = ? GROUP BY run_id",
            (session_id, bssid),
        ).fetchall()
    )
    reach = dict(
        con.execute(
            "SELECT run_id, max(t_utc) FROM tsf_sample"
            " WHERE session_id = ? AND source = 'cap' GROUP BY run_id",
            (session_id,),
        ).fetchall()
    )
    cap_reach = {
        run_id: (status, reach.get(run_id))
        for run_id, status in con.execute(
            "SELECT run_id, status FROM beacon_file"
            " WHERE session_id = ? AND kind = 'cap' AND run_id IS NOT NULL",
            (session_id,),
        )
        if status not in prowl_beacons.SKIPPED_CAP_STATUSES
    }
    first_seen = None
    if not heard:
        row = con.execute(
            "SELECT first_seen_utc FROM ap_session WHERE session_id = ? AND bssid = ?",
            (session_id, bssid),
        ).fetchone()
        first_seen = row[0] if row is not None else None
    return prowl_beacons.beacon_absence_provable(heard, cap_reach, first_seen)


def _uptime_for(con, session_id, bssid, has_tables):
    """This AP's uptime wire dict in ONE session, decided by ``prowl_beacons.uptime_state``.

    No second rule lives here (D-143 amended): this function only gathers THAT
    session's stored samples and hands them to the shared pure function. Every
    SELECT is bound to ``session_id`` (D-56, T-07.1-14), so a BSSID seen on two
    drives gets two independent states.

    Siblings (D-127) are counted only when the first cap sample is plausible, i.e.
    only when the state can be an estimate. ALL of the session's cap rows sharing
    this BSSID's OUI are passed to ``prowl_beacons.sibling_counts``, which reduces
    each BSSID to its EARLIEST row and only then drops implausible ones. The SELECT
    deliberately does not filter on plausibility: filtering first would let a later
    plausible beacon stand in for an implausible first one in a multi-run session.

    The TSF is rebuilt from ``tsf_hex``, never ``tsf_us``, which is NULL for a value
    at or above 2**63. No IE or handshake table is read (D-139, D-144).

    An AP with no cap sample is ``no_beacon`` only when a capture covering it was
    read (``_beacon_absence_provable``, WR-03); otherwise it is ``not_parsed``.
    """
    if _session_families(con).get(session_id) == "kismet":
        # D-630: uptime is read from beacon timestamps, which a Kismet capture does not
        # hold. "na" is a collector fact, not a parse state (schemas.UPTIME_WIRE_STATES).
        return {
            "state": "na",
            "uptime_s": None,
            "samples": 0,
            "verdict": None,
            "siblings_agree": 0,
            "readings": [],
            "bound_s": prowl_beacons.PLAUSIBLE_TSF_MAX_S,
        }
    if not has_tables or not _session_beacons_parsed(con, session_id):
        return prowl_beacons.uptime_state(False, [], 0)
    samples = [
        prowl_beacons.Sample(r[0], r[1], r[2], int(r[3], 16), r[4], bool(r[5]))
        for r in con.execute(
            "SELECT source, run, t_utc, tsf_hex, plausibility, same_as_cap"
            " FROM tsf_sample WHERE session_id = ? AND bssid = ?"
            " ORDER BY t_utc, source",
            (session_id, bssid),
        )
    ]
    caps = [s for s in samples if s.source == "cap"]
    if not caps and not _beacon_absence_provable(con, session_id, bssid):
        # WR-03: the capture that would hold this AP's beacon was not read, so
        # "no beacon captured" would be a claim no parse made.
        return prowl_beacons.uptime_state(False, [], 0)
    siblings = 0
    if caps and caps[0].plausibility == "plausible":
        neighbours = [
            (r[0], r[1], int(r[2], 16))
            for r in con.execute(
                "SELECT bssid, t_utc, tsf_hex FROM tsf_sample"
                " WHERE session_id = ? AND oui = ? AND source = 'cap'",
                (session_id, bssid[:8]),
            )
        ]
        siblings = prowl_beacons.sibling_counts(neighbours).get(bssid, 0)
    return prowl_beacons.uptime_state(True, samples, siblings)


def _pct(x, n):
    """The engine's own percentage rounding, so one quantity has one rendering."""
    return round(100 * x / n, 1) if n else 0.0


def _posture_pct(x, n):
    """D-204: the posture payload's percentage -- :func:`_pct`, but None for a 0 denominator.

    A share of an empty set is undefined, not zero; serving ``0.0`` would be an invented
    zero on the wire (D-55, D-194) for any consumer of the payload other than the page.
    Scoped to the posture payload: the other ``_pct`` callers keep their behaviour.
    """
    return _pct(x, n) if n else None


def list_sessions(db):
    """Every session in ``db`` as ``(id, session_key, name)`` rows, newest ingest last.

    Returns ``[]`` -- not an exception -- when the file does not exist or carries no
    ``session`` table yet. A fresh installation has an empty session list, and that
    is a fact about the data, not an error condition.
    """
    if not os.path.exists(db):
        return []
    with _open(db) as con:
        if not _has_session_table(con):
            return []
        labels = session_labels(con)  # D-397/D-416: display name (label, else engine name)
        return [
            {"id": r[0], "session_key": r[1], "name": display_name(labels, r[1], r[2])}
            for r in con.execute(
                "SELECT id, session_key, name FROM session ORDER BY ingested_utc, id"
            )
        ]


def resolve_scope(db, scope):
    """Resolve a report scope to an ordered session list (D-277, RESEARCH Pattern 3).

    ``scope`` is already shape-validated (reports.py): ``{"kind": "sessions",
    "sessions": [key, ...]}`` or ``{"kind": "dates", "from": "YYYY-MM-DD", "to":
    "YYYY-MM-DD"}``. Sessions are matched in Python after one literal read, so scope
    text never reaches SQL. A dates scope compares each session's LOCAL start date
    (the session card's rule), inclusive; a session with no local start cannot be
    placed in a range and is returned in ``undatable`` instead. An unknown key is
    reported by its INDEX in ``unknown``, never echoed. ``sessions`` is always a list.
    """
    kind = scope.get("kind")
    out = {
        "kind": kind,
        "from": scope.get("from") if kind == "dates" else None,
        "to": scope.get("to") if kind == "dates" else None,
        "sessions": [],
        "undatable": [],
        "unknown": [],
    }
    if not os.path.exists(db):
        return out
    with _open(db) as con:
        if not _has_session_table(con):
            return out
        labels = session_labels(con)  # D-397/D-416: display name (label, else engine name)
        rows = [
            {
                "id": r[0],
                "session_key": r[1],
                "name": display_name(labels, r[1], r[2]),
                "local_start": local_start(r[3], r[4]),
            }
            for r in con.execute(
                "SELECT id, session_key, name, start_utc, tz_offset_min"
                " FROM session ORDER BY ingested_utc, id"
            )
        ]
    if kind == "sessions":
        by_key = {r["session_key"]: r for r in rows}
        for i, key in enumerate(scope.get("sessions") or []):
            if key in by_key:
                out["sessions"].append(by_key[key])
            else:
                out["unknown"].append(i)
        return out
    lo, hi = scope.get("from"), scope.get("to")
    dated = []
    for r in rows:
        if r["local_start"] is None:
            out["undatable"].append(
                {"session_key": r["session_key"], "name": r["name"], "local_start": None}
            )
        elif lo <= r["local_start"][:10] <= hi:
            dated.append(r)
    dated.sort(key=lambda r: (r["local_start"], r["id"]))
    out["sessions"] = dated
    return out


def db_fingerprint(db, session_ids):
    """A cheap change detector for the run-consistency check (RESEARCH Pitfall 4).

    ``(session count, max id, max ingested_utc, ((session_id, est_method, n), ...))``;
    the tally covers only ``session_ids``, so an interpolation re-walk that moves
    in-scope positions changes it. A fresh database yields ``(0, None, None, ())``.
    """
    if not os.path.exists(db):
        return (0, None, None, ())
    with _open(db) as con:
        if not _has_session_table(con):
            return (0, None, None, ())
        count, max_id, max_ing = con.execute(
            "SELECT count(*), max(id), max(ingested_utc) FROM session"
        ).fetchone()
        tally = con.execute(
            "SELECT a.session_id, a.est_method, count(*) FROM ap_session a"
            " WHERE a.session_id IN (SELECT value FROM json_each(:ids))"
            " GROUP BY a.session_id, a.est_method"
            " ORDER BY a.session_id, a.est_method",
            {"ids": json.dumps(sorted(session_ids))},
        ).fetchall()
    return (count, max_id, max_ing, tuple(tuple(r) for r in tally))


def _session_families(con):
    """``{session_id: 'airodump' | 'kismet'}`` over an open connection (see ``session_families``)."""
    names = {}
    if not _has_session_table(con):
        return names
    for (sid,) in con.execute("SELECT id FROM session"):
        names[sid] = "airodump"
    has_files = con.execute(
        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'source_file'"
    ).fetchone()[0]
    if has_files:
        has_runs = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'run'"
        ).fetchone()[0]
        with_runs = (
            {r[0] for r in con.execute("SELECT DISTINCT session_id FROM run")}
            if has_runs
            else set()
        )
        for sid, filename, kind in con.execute(
            "SELECT session_id, filename, kind FROM source_file"
        ):
            if sid in names and prowl_collectors.is_kismet_session_file(
                filename, kind, sid in with_runs
            ):
                names[sid] = "kismet"
    return names


def session_families(db):
    """``{session_id: 'airodump' | 'kismet'}`` for every session (D-574).

    The family comes from the recorded capture files, never from parsing
    ``session.collector`` (D-604, BE-WR-03): a ``.kismet`` name (any case) that is
    either a v2.0 capture row (kind 'kismet') or belongs to a session with zero run
    rows (a v1.1 phantom recorded as kind 'other'). A stray ``.kismet`` on a session
    WITH runs does not count; that session is airodump. It is the one predicate
    ``prowl_collectors.is_kismet_session_file``, which ``cli.session_collector`` also
    calls, so the CLI and the read layer cannot disagree.
    Accepts a database path or an open connection. Read-only.
    """
    if isinstance(db, sqlite3.Connection):
        return _session_families(db)
    if not os.path.exists(db):
        return {}
    with _open(db) as con:
        return _session_families(con)


def session_meta(db, session_id):
    """The ``session`` row fields the card renders, or ``None`` if there is no such row.

    Most fields are straight passthroughs, and ``collector``, ``start_utc``,
    ``end_utc`` and ``tz_offset_min`` are each nullable in ``engine/schema.sql``
    and handed back as ``None`` when NULL. **``airodump_restarts`` is NOT a
    passthrough** (D-19), and the rest of this docstring is why.

    **The discriminator is the presence of a ``source_file`` row with
    ``kind = 'meta'`` for this session** -- the evidence the engine itself records
    for every file it saw on disk (``engine/ingest.py:133-146`` globs the folder and
    writes one row per member, so a folder with no ``.meta`` produces no ``'meta'``
    row). It is deliberately NOT ``airodump_restarts == 0``: a ``.meta`` that
    declares a genuine zero is a real measurement, and nulling it would erase a
    fact instead of an invention. ref-drive declares exactly that zero.

    **What is being compensated for:** ``engine/ingest.py:109`` writes
    ``int(meta.get('airodump_restarts', 0) or 0)``, so a session ingested from a
    legacy folder with no ``.meta`` is stored with ``0`` restarts -- the database
    asserting a count that was never taken. **D-37 freezes the engine**, so the
    correction lives here, one layer up, rather than at the line that causes it.

    **It cannot live in the renderer.** The frontend receives the card and never
    sees ``source_file``, so from the browser a stored ``0`` from an absent
    ``.meta`` and a declared ``0`` are the same byte. Only a query that can ask
    which files were ingested can tell them apart, which is why the UI-SPEC's
    ``UnknownValue`` branch for ``Restarts`` (D-09's dimmed ``--``) is unreachable
    dead code without this function.

    This implements the module rule stated at the top of this file: **"Unknown is
    ``null``, never ``0``."** A ``0`` here is the card asserting the radio never
    restarted, which is the same class of lie as a ``0`` duration.

    **Kismet (D-576):** a Kismet capture has no restart counter, and
    ``engine/kismet.py``'s ``_int_or_zero`` stores ``0`` for it, the same fake zero as a
    legacy folder. It is compensated here, one layer up, by the collector family
    (:func:`session_families`, D-574): ``airodump_restarts`` is ``None`` on a Kismet
    session whatever the ``.meta`` says. ``collector_kind`` is that family. The private
    ``_meta_files`` key carries the ``.meta`` row count to ``session_card`` (for
    ``local_start_reason``, D-587) and is popped there; it never reaches the payload.

    ``session_card`` spreads ``**meta``, so the ``None`` propagates into the payload and
    out through ``SessionCard.airodump_restarts``, which is ``int | None`` with no default.
    """
    if not os.path.exists(db):
        return None
    with _open(db) as con:
        if not _has_session_table(con):
            return None
        row = con.execute(
            "SELECT id, session_key, name, collector, start_utc, end_utc,"
            " airodump_restarts, tz_offset_min, has_track, ingested_utc"
            " FROM session WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            return None
        meta_files = con.execute(
            "SELECT count(*) FROM source_file"
            " WHERE session_id = ? AND kind = 'meta'",
            (session_id,),
        ).fetchone()[0]
        labels = session_labels(con)  # D-397/D-416: display name (label, else engine name)
        collector_kind = _session_families(con).get(session_id)
    return {
        "id": row[0],
        "session_key": row[1],
        "name": display_name(labels, row[1], row[2]),
        "session_label": labels.get(row[1]),
        "collector": row[3],
        "start_utc": row[4],
        "end_utc": row[5],
        "airodump_restarts": (
            row[6] if meta_files and collector_kind != "kismet" else None
        ),
        "tz_offset_min": row[7],
        "has_track": bool(row[8]),
        "ingested_utc": row[9],
        "collector_kind": collector_kind,
        "_meta_files": meta_files,
    }


def track_states(db, session_id, boundaries=None):
    """The SET of states this session's GPS track crossed, or ``None`` if there is no such row.

    **From the track, never from AP positions (D-177).** One ordered pass over the
    session's ``gps_fix`` rows in ``t_utc`` order goes straight to ``geo.track_set``,
    which attributes each fix with the file tolerance only and lists STATES in order of
    first entry, near-boundary entries marked, and an outside entry only when a fix is
    actually outside every boundary (D-177 amended 2026-10-01). The ``ORDER BY t_utc``
    is load-bearing: first-entry order is a time order, and storage order is not one.

    **A trackless session (``has_track`` false) is ``no_track`` (D-176)**: ``entries``
    empty and every figure ``None``, consistent with the D-12 ``no GPS track`` card --
    never a set of zero states, which would claim a walk that was not made.

    **Not part of** :func:`session_card` **(D-178):** ``GET /sessions`` calls that once
    per card, and the 8.1 list does not carry this set. ``GET /sessions/{id}`` calls this
    once per request and sends it beside the card. Cost: about 28 ms on ref-drive's
    fixes with the boundary cell cache warm (RESEARCH M7).

    The guards are :func:`session_meta`'s: a missing file, a database with no
    ``session`` table, or no row for ``session_id`` is ``None``. Every statement is a
    literal with a bound parameter (T-07.3-17). ``boundaries`` is forwarded to
    ``geo.track_set`` (``None`` means ``geo.load()``, the production path) so a test can
    inject a synthetic :class:`geo.Boundaries`; no route passes it.
    """
    if not os.path.exists(db):
        return None
    with _open(db) as con:
        if not _has_session_table(con):
            return None
        row = con.execute(
            "SELECT has_track FROM session WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None
        if not row[0]:
            return _no_track_states()
        fixes = _track_fixes(con, session_id)
    return geo.track_set(fixes, boundaries=boundaries)


def _no_track_states():
    """The D-176 ``no_track`` block: no entries and every figure ``None``, never 0."""
    return {
        "kind": "no_track",
        "entries": [],
        "fixes": None,
        "near_boundary_fixes": None,
        "outside_fixes": None,
        "tolerance_m": None,
    }


def _track_fixes(con, session_id):
    """The session's GPS fixes as (lon, lat), in ``t_utc`` order (first-entry is a time order)."""
    return con.execute(
        "SELECT lon, lat FROM gps_fix WHERE session_id = ? ORDER BY t_utc",
        (session_id,),
    ).fetchall()


def pqc_posture(db, session_id):
    """PQC-04 / PQC-05: one session's post-quantum posture, or ``None`` if no such row.

    Returns the :class:`backend.schemas.PqcPosture` payload, keys in wire order.

    **One rule, at read time, nothing stored (D-192).** Every verdict comes from the
    SAME production closures the network table uses -- :func:`_pqc_classifier` and
    :func:`_geo_classifier` -- built on ONE ``_open`` connection, which also reads the
    session's name, local start and track set (WR-05: one snapshot, so the state card's
    track set and every per-AP geo verdict come from the same read), and
    ``backend/posture.py`` only COUNTS them. No SQL function is registered, because
    nothing here is filtered or sorted in SQL (RESEARCH Pattern 1): one literal SELECT
    of the session's APs, and the counting is Python. ``beacon_ie`` is read once and the
    same map feeds the classifier and the legacy card's group cipher.

    **Not parsed is never zero (D-194).** PMF and captured-frame facts are read only
    behind the structural guards (:func:`_has_beacon_tables`,
    :func:`_has_beacon_ie_table`, :func:`_has_handshake_table`) AND
    :func:`_session_beacons_parsed`: a pre-7.1 database has no side tables (Pitfall 3),
    and a parsed database can still hold a session whose caps were never read
    (Pitfall 4). Either way the block is ``not_parsed`` with every figure ``None``.

    **An ambiguous radius costs one row, not the page (D-200).**
    :class:`AmbiguousEstimateError` is caught ONLY around the geo verdict that feeds the
    state card, per AP, and becomes ``posture.AMBIGUOUS`` (its own row; no state is
    claimed). Every other card is unaffected and every other exception propagates --
    ``backend/app.py`` forbids a blanket ``except Exception``.

    ``aps`` counts every AP in the session, the operator's own included, and
    ``self_aps`` discloses how many are self (D-201). ``truncated`` is true when any cap
    of this session was parsed only partially (D-202); ``unread_caps`` is true when any cap
    of this session was not read at all and not skipped by design (CR-01), so a session
    can be ``parsed`` from one cap while another cap's frames were never counted. Every
    percentage comes from :func:`_posture_pct` (D-193), passed to each card function:
    :func:`_pct`'s rounding, and None -- never an invented 0.0 -- when the card's
    denominator is 0 (D-204). ``wpa_without_cipher_is_broken``
    and ``pqc_safe_allowlist_size`` are read at call time (D-195).

    The guards are :func:`track_states`': a missing file, a database with no
    ``session`` table, or no row for ``session_id`` is ``None``. Every statement is a
    literal with a bound parameter (T-07.4-05).

    AMENDED BY PHASE 13 (D-337/D-338): the null-BSSID pseudo-AP and the broadcast BSSID are excluded here.

    AMENDED BY PHASE 13 (D-339/D-347/D-352): what is omitted is counted beside it.
    ``placeholder_aps`` / ``placeholder_bssids`` (the COUNT form, ``a.bssid IN``) and
    ``placeholder_stations`` (clients filed under a placeholder BSSID). ``clients`` stays
    unfiltered (D-346): those stations are still real clients of the session.
    ``placeholder_bssids`` is the UNION of the placeholder ``ap_session`` rows and the
    placeholder ``assoc_bssid`` values (WR-01), so a station filed under a placeholder
    with no AP row in the session still has a BSSID to link to.

    FE-CR-01: a Kismet session's state card is built with ``native=True``, so a Kismet
    session with no route still attributes every natively placed AP to its state rows.
    """
    if not os.path.exists(db):
        return None
    with _open(db) as con:
        if not _has_session_table(con):
            return None
        session = con.execute(
            "SELECT has_track, name, start_utc, tz_offset_min, session_key FROM session WHERE id = ?",
            (session_id,),
        ).fetchone()
        if session is None:
            return None
        has_track, name, start_utc, tz_offset_min, session_key = session
        # D-397/D-416: display name (label, else engine name)
        name = display_name(session_labels(con), session_key, name)
        fixes = _track_fixes(con, session_id) if has_track else None
        ie_map = _beacon_ie_for(con, session_id)
        verdict = _pqc_classifier(con, session_id, ie_map=ie_map)
        collector_kind = _session_families(con).get(session_id)
        kismet_fields = (
            _collector_fields_for(con, session_id) if collector_kind == "kismet" else None
        )
        geo_verdict = _geo_classifier(con, session_id)
        rows = con.execute(
            "SELECT a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw, a.est_lat, a.est_lon,"
            " a.est_method, a.is_self, p.manufacturer, p.locally_admin"
            " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
            " WHERE a.session_id = ? AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
            " ORDER BY a.bssid",
            (session_id,),
        ).fetchall()
        beacon_tables = _has_beacon_tables(con)
        parsed = beacon_tables and _session_beacons_parsed(con, session_id)
        pmf_parsed = parsed and _has_beacon_ie_table(con)
        captured_parsed = parsed and _has_handshake_table(con)
        pmf_map = {}
        if pmf_parsed:
            pmf_map = {
                r[0]: (r[1], r[2], r[3])
                for r in con.execute(
                    "SELECT bssid, ie_kind, rsn_mfpc, rsn_mfpr FROM beacon_ie WHERE session_id = ?",
                    (session_id,),
                )
            }
        handshake_rows = []
        if captured_parsed:
            handshake_rows = con.execute(
                "SELECT eapol_key_frames, eapol_other_frames, sae_commit_frames,"
                " sae_confirm_frames FROM handshake_count WHERE session_id = ?",
                (session_id,),
            ).fetchall()
        truncated = False
        if beacon_tables:
            truncated = (
                con.execute(
                    "SELECT count(*) FROM beacon_file WHERE session_id = ? AND kind = 'cap'"
                    " AND status = 'truncated'",
                    (session_id,),
                ).fetchone()[0]
                > 0
            )
        # CR-01: a cap that was neither read (PARSED_CAP_STATUSES) nor skipped by design
        # (SKIPPED_CAP_STATUSES) -- corrupt, unreadable, missing, refused and so on --
        # holds frames nothing counted. NOT IN, so a status added later counts as unread
        # until it is classified; a test asserts the literal equals the two tuples.
        unread_caps = False
        if beacon_tables:
            unread_caps = (
                con.execute(
                    "SELECT count(*) FROM beacon_file WHERE session_id = ? AND kind = 'cap'"
                    " AND status NOT IN ('complete', 'truncated', 'skipped_stub',"
                    " 'skipped_no_run')",
                    (session_id,),
                ).fetchone()[0]
                > 0
            )
        aps, geo_rows = [], []
        for bssid, privacy, cipher, auth, lat, lon, method, is_self, manufacturer, laa in rows:
            v = verdict(bssid, privacy, cipher, auth)
            aps.append(
                {
                    "verdict": v,
                    "ie": ie_map.get(bssid),
                    "manufacturer": manufacturer,
                    "locally_admin": laa,
                    "is_self": is_self,
                }
            )
            try:
                g = geo_verdict(bssid, lat, lon, method)
            except AmbiguousEstimateError:
                g = posture.AMBIGUOUS
            geo_rows.append((g, v["bucket"]))
    # The fixes were read inside the one connection above; geo.track_set is pure.
    states = _no_track_states() if fixes is None else geo.track_set(fixes)
    n = len(aps)
    if kismet_fields is not None:
        # D-610: Kismet's advertised-SSID MFP flags, from the one per-session preload; a
        # pre-v3 session has no entries and reads not_parsed (figures null, never 0).
        pmf_source = posture.PMF_SOURCES[1]
        pmf_parsed = kismet_fields.default_pmf != field_state.unknown("pre_v3")
        pmf_map = kismet_fields.pmf_entries()
    else:
        pmf_source = posture.PMF_SOURCES[0]
    pmf_state = posture.PARSE_STATES[0] if pmf_parsed else posture.PARSE_STATES[1]
    captured_state = posture.PARSE_STATES[0] if captured_parsed else posture.PARSE_STATES[1]
    return {
        "session_id": session_id,
        "name": name,
        "local_start": local_start(start_utc, tz_offset_min),
        "collector_kind": collector_kind,
        "aps": n,
        "self_aps": sum(1 for ap in aps if ap["is_self"]),
        "beacons": posture.PARSE_STATES[0] if parsed else posture.PARSE_STATES[1],
        "truncated": truncated,
        "unread_caps": unread_caps,
        "rounding": posture.ROUNDING,
        "wpa_without_cipher_is_broken": pqc.WPA_WITHOUT_CIPHER_IS_BROKEN,
        "pqc_safe_allowlist_size": len(pqc.PQC_SAFE_AKMS),
        "card_order": list(posture.CARD_ORDER),
        "buckets": posture.bucket_card(aps, pct=_posture_pct),
        "key_establishment": posture.axis_card(aps, pct=_posture_pct),
        "downgrade": posture.downgrade_card(aps, pct=_posture_pct),
        "legacy_ciphers": posture.legacy_card(aps, pct=_posture_pct),
        "broken": posture.broken_card(aps, pct=_posture_pct),
        "vendors": posture.vendor_card(aps, pct=_posture_pct),
        "pmf": posture.pmf_card(
            pmf_state,
            [pmf_map.get(ap_row[0]) for ap_row in rows],
            n,
            pct=_posture_pct,
            source=pmf_source,
        ),
        "states": posture.state_card(
            states, geo_rows, n, pct=_posture_pct, native=(collector_kind == "kismet")
        ),
        "captured": posture.captured_card(captured_state, handshake_rows),
    }

def session_counts(db, session_id):
    """Per-session AP, 5 GHz AP, client and GPS-fix counts.

    Four ``WHERE session_id = ?`` queries. The 5 GHz figure is the same
    ``ap_session`` count with ``band = '5'``; ``band`` also carries ``'2.4'`` and
    ``'unknown'``, so "not 5 GHz" is three populations and the card must not infer
    one from a subtraction.

    AMENDED BY PHASE 13 (D-337/D-338): the null-BSSID pseudo-AP and the broadcast BSSID are excluded here.
    """
    with _open(db) as con:
        aps = con.execute(
            "SELECT count(*) FROM ap_session a WHERE a.session_id = ?"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]
        aps_5ghz = con.execute(
            "SELECT count(*) FROM ap_session a WHERE a.session_id = ? AND a.band = '5'"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]
        clients = con.execute(
            "SELECT count(*) FROM client_session WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        gps_fixes = con.execute(
            "SELECT count(*) FROM gps_fix WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
        placeholder_aps = con.execute(
            "SELECT count(*) FROM ap_session a WHERE a.session_id = ?"
            " AND a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]
        # WR-01 (13-REVIEW): every placeholder BSSID the session holds as an AP row OR
        # files stations under, so every station counted in placeholder_stations has a
        # link target on the card (D-343). UNION de-duplicates; ORDER BY 1 sorts.
        placeholder_bssids = [
            row[0]
            for row in con.execute(
                "SELECT a.bssid FROM ap_session a WHERE a.session_id = ?"
                " AND a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
                " UNION SELECT cs.assoc_bssid FROM client_session cs"
                " WHERE cs.session_id = ?"
                " AND cs.assoc_bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
                " ORDER BY 1",
                (session_id, session_id),
            ).fetchall()
        ]
        placeholder_stations = con.execute(
            "SELECT count(*) FROM client_session cs WHERE cs.session_id = ?"
            " AND cs.assoc_bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]
    return {
        "aps": aps or 0,
        "aps_5ghz": aps_5ghz or 0,
        "clients": clients or 0,
        "gps_fixes": gps_fixes or 0,
        "placeholder_aps": placeholder_aps or 0,
        "placeholder_stations": placeholder_stations or 0,
        "placeholder_bssids": placeholder_bssids,
    }


def local_start(start_utc, tz_offset_min):
    """The session's LOCAL start as a naive ISO-8601 string, or ``None`` if unknown.

    ``None`` when either input is NULL or ``start_utc`` is unparseable. It is never the UTC value relabelled: a
    reader shown ``12:45:17`` as the local start of a drive that began at
    ``08:45:17`` has been told something false about when they drove, and there is
    no recovering it downstream. ``T-03-36``.
    """
    if start_utc is None or tz_offset_min is None:
        return None
    try:
        utc = dt.datetime.fromisoformat(start_utc)
    except ValueError:  # CR-01: an unparseable .meta start= is unknown, not a 500
        return None
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=dt.UTC)
    local = utc.astimezone(dt.UTC) + dt.timedelta(minutes=tz_offset_min)
    return local.replace(tzinfo=None).isoformat()


def duration_s(start_utc, end_utc):
    """``end_utc - start_utc`` in seconds, or ``None`` when either is NULL or unreadable.

    DERIVED: there is no duration column in ``engine/schema.sql``.

    ``None``, never ``0``. A ``0`` is a positive claim that the session lasted no
    time; the honest answer for a legacy folder with no ``.meta`` is that the
    duration is not known (D-55's principle, applied outside the interpolation
    block).
    """
    if start_utc is None or end_utc is None:
        return None
    try:
        start = dt.datetime.fromisoformat(start_utc)
        end = dt.datetime.fromisoformat(end_utc)
        return (end - start).total_seconds()
    except (ValueError, TypeError):  # CR-01: unparseable or naive-vs-aware: not known
        return None


def distance_driven_m(db, session_id):
    """Metres driven: a haversine walk over this session's ``gps_fix`` rows by time.

    DERIVED: there is no distance column in ``engine/schema.sql``.

    ``hav`` is IMPORTED from ``engine.interpolate``, never reimplemented. There is
    exactly one haversine in this project, and it is the one the interpolation gates
    already use to decide whether a GPS jump is driving. A second one would drift
    and the card and the report would give two answers to "how far did I drive"
    (``T-03-38``). ``cli.py:30`` already sets the precedent of importing from this
    frozen submodule.

    A session with fewer than two fixes has driven no measurable distance: the sum
    over an empty set of segments is ``0.0``, which is a derived zero and not an
    unknown, so it is correct here where ``None`` would be wrong.
    """
    with _open(db) as con:
        fixes = con.execute(
            "SELECT lat, lon FROM gps_fix WHERE session_id = ? ORDER BY t_utc",
            (session_id,),
        ).fetchall()
    total = 0.0
    for i in range(1, len(fixes)):
        total += hav(fixes[i - 1][0], fixes[i - 1][1], fixes[i][0], fixes[i][1])
    return total


def gps_gap_count(db, session_id):
    """How many consecutive ``gps_fix`` intervals exceed ``GPS_GAP_S`` seconds.

    DERIVED: there is no gap column in ``engine/schema.sql``.

    The threshold is ``GPS_GAP_S``, the deliberate duplicate of
    ``engine/interpolate.py:34``'s ``if g<=3: continue``; see that constant's note
    for why it is duplicated rather than imported, and see
    ``tests/test_backend_queries.py`` for the equality that pins it against the
    engine's own DB-wide ``gaps`` on a single-session database.

    **The comparison is ``>``, not ``>=``, and the distinction is load-bearing on
    the real fixture.** ``if g<=3: continue`` skips a delta of EXACTLY 3, so a delta
    of exactly 3 is not a gap. Measured on ref-drive's track intervals: one is exactly
    ``3.0`` s, so ``>=`` would report 8 gaps against the engine's 7 and the equality
    test catches it. The same measurement shows ref-drive has NO interval in ``(3, 4]``,
    so the ref-drive equality alone is blind to the threshold drifting UPWARD -- 3 -> 4
    leaves every figure unchanged (measured, and recorded in ``03-07-SUMMARY.md`` as
    a falsified prediction). ``test_gap_threshold_is_pinned_in_both_directions``
    exists for that arm.
    """
    with _open(db) as con:
        times = [
            r[0]
            for r in con.execute(
                "SELECT t_utc FROM gps_fix WHERE session_id = ? ORDER BY t_utc",
                (session_id,),
            )
        ]
    return sum(1 for i in range(1, len(times)) if times[i] - times[i - 1] > GPS_GAP_S)


def integrity_summary(db, session_id):
    """This session's ``source_file`` integrity tally and the badge's two numbers.

    **The badge denominator is the MANIFEST's entry count, not the file count, and
    getting this wrong contradicts an approved wireframe.** Measured on ref-drive: 8
    ``source_file`` rows, 7 of them ``verified``. The eighth is the ``.sha256``
    manifest itself, recorded ``not_listed`` -- a manifest cannot list its own hash,
    so it is structurally unverifiable and always will be. A naive
    ``verified / count(*)`` therefore renders ``7/8`` and reads as though a file had
    failed verification, while spec section 8.1's approved wireframe says ``7/7``
    and nothing is wrong with the capture. The denominator is
    ``count(*) WHERE integrity NOT IN (...)`` over
    ``BADGE_EXCLUDED_INTEGRITY`` (``T-03-37``).

    Returns ``by_integrity`` (the raw GROUP BY tally, so a caller can still see the
    ``not_listed`` row), ``verified`` and ``verifiable`` (the badge's numerator and
    denominator) and ``files`` (the raw row count, kept so the two numbers can never
    be confused and so a test can assert both at once).
    """
    with _open(db) as con:
        tally = dict(
            con.execute(
                "SELECT integrity, count(*) FROM source_file WHERE session_id = ?"
                " GROUP BY integrity",
                (session_id,),
            ).fetchall()
        )
    files = sum(tally.values())
    verifiable = sum(n for k, n in tally.items() if k not in BADGE_EXCLUDED_INTEGRITY)
    return {
        "by_integrity": tally,
        "verified": tally.get("verified", 0),
        "verifiable": verifiable,
        "files": files,
    }


def positioning(db, session_key):
    """This session's positioning tiers, percentages, and percent located.

    The tiers come from ``cli.session_position_counts`` rather than from new SQL:
    it is already session-scoped, already applies the ``or 0`` guards, already binds
    its parameters and already uses the engine's rounding, so reusing it is how the
    API and the CLI are kept from ever disagreeing about one number. Reimplementing
    it here would be a second answer to the same question.

    ``percent_located`` is ``(track + interp + native) / sightings`` -- the share of
    this session's sightings that carry ANY position, trusted, flagged-estimate or
    Kismet's own native fix -- rounded the engine's way. ``pct_track`` remains the
    trusted-track share alone and ``native`` / ``pct_native`` are their own tier, and
    the card shows them all precisely so an estimate is never read as a trusted fix.
    """
    counts = session_position_counts(db, session_key)
    with _open(db) as con:
        sightings = (
            con.execute(
                "SELECT count(*) FROM sighting WHERE session_id = ?",
                (counts["session_id"],),
            ).fetchone()[0]
            or 0
        )
    track, interp, native = counts["track"], counts["interp"], counts["native"]
    return {
        **counts,
        "sightings": sightings,
        "pct_track": _pct(track, sightings),
        "located": track + interp + native,
        "percent_located": _pct(track + interp + native, sightings),
    }


def _has_kismet_tables(con):
    """Whether this database carries both Kismet side tables the card block reads.

    Structural, from ``sqlite_master``, exactly as :func:`_has_beacon_ie_table`: a pure
    airodump database has neither, and that is an answer, not an error.
    """
    names = {
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('kismet_capture', 'kismet_type_count')"
        )
    }
    return names == {"kismet_capture", "kismet_type_count"}


def _kismet_card_block(con, session_id):
    """The card's Kismet block for ONE session, or ``None`` (D-577, D-593).

    ``None`` for an airodump session, and for a database with no Kismet side tables.
    Two literal SELECTs bound to ``session_id`` (D-56), never a JOIN, so a database
    without the side tables still serves every card. Counts plus raw labels only.

    ``logged_packets`` is ``kismet_capture.sightings`` (the logged-packet denominator
    the located share is taken over); ``aps_total`` / ``aps_located`` sum the
    destination 'ap' rows. The remainder is one row per stored (Kismet type, reason)
    pair (BE-WR-04): merging a type's rows kept an arbitrary reason and could hide a
    data-quality one (duplicate or malformed address, bad times). The SELECT is ordered,
    and the rows are sorted by the type's total devices descending, then label, then the
    row's devices descending, then reason (NULL last), so a type's rows are adjacent; the
    sinks group adjacent rows of one type for the visible line and list every reason in
    the title, as the CLI does. The type label is served RAW, like
    ``card.name``: every sink (the card's ``CaptureText`` and title, ``report.ts``,
    ``report_copy``) escapes it once (T-24-20). Escaping here as well rendered it
    twice escaped.
    """
    if not _has_kismet_tables(con):
        return None
    cap = con.execute(
        "SELECT sightings FROM kismet_capture WHERE session_id = ?", (session_id,)
    ).fetchone()
    if cap is None:
        return None
    aps_total = aps_located = 0
    remainder = {}  # (kismet_type, reason) -> devices
    for kismet_type, destination, reason, devices, located in con.execute(
        "SELECT kismet_type, destination, reason, devices, located"
        " FROM kismet_type_count WHERE session_id = ?"
        " ORDER BY kismet_type, reason_key",
        (session_id,),
    ):
        if destination == "ap":
            aps_total += devices
            aps_located += located
        elif destination == "remainder":
            key = (str(kismet_type), reason)
            remainder[key] = remainder.get(key, 0) + devices
    type_total = {}
    for (kismet_type, _reason), devices in remainder.items():
        type_total[kismet_type] = type_total.get(kismet_type, 0) + devices
    rows = [
        {
            "kismet_type": kismet_type,
            "label": _short_type(kismet_type),
            "devices": devices,
            "reason": reason,
        }
        for (kismet_type, reason), devices in remainder.items()
    ]
    rows.sort(
        key=lambda r: (
            -type_total[r["kismet_type"]],
            r["label"],
            r["kismet_type"],
            -r["devices"],
            r["reason"] is None,
            r["reason"] or "",
        )
    )
    return {
        "logged_packets": cap[0],
        "aps_located": aps_located,
        "aps_total": aps_total,
        "remainder": rows,
        "remainder_total": sum(r["devices"] for r in rows),
    }


SYSTEM_ALERT_CLASS = "SYSTEM"


def _kismet_alerts_block(con, session_id):
    """Kismet's own alerts for ONE session, in three states (NAT-05, D-614..D-617).

    ``na`` (reason ``airodump``) for an airodump session; ``unknown`` ``pre_v3`` for a
    Kismet session ingested before the v3 side schema; ``unknown`` ``no_alerts_table``
    when the capture had no alerts table (``alerts_read`` is 0); otherwise a measured
    value, a v3 session with no alerts reading a real zero.

    ONE literal SELECT bound to ``session_id`` projects ``t``, ``header`` and
    ``alert_class`` only (D-615): the alert addresses are never read here. Header and
    class are served raw for the sink to escape once.
    """
    def absent(state):
        # field_state's three-state dict minus its ``value`` key: this model has counts.
        return {
            "state": state["state"],
            "reason": state["reason"],
            "non_system": None,
            "system": None,
            "items": None,
        }

    if _session_families(con).get(session_id) != "kismet":
        return absent(field_state.na("airodump"))
    if _is_pre_v3(con, session_id):
        return absent(field_state.unknown("pre_v3"))
    sql = _table_sql(con, "kismet_capture")
    if not (sql and re.search(r"\balerts_read\b", sql)):
        return absent(field_state.unknown("pre_v3"))
    read = con.execute(
        "SELECT alerts_read FROM kismet_capture WHERE session_id = ?", (session_id,)
    ).fetchone()
    if _table_sql(con, "kismet_alert") is None or read is None or not read[0]:
        return absent(field_state.unknown("no_alerts_table"))
    items = [
        {"header": header, "alert_class": alert_class, "t": float(t)}
        for t, header, alert_class in con.execute(
            "SELECT t, header, alert_class FROM kismet_alert WHERE session_id = ?"
            " ORDER BY seq",
            (session_id,),
        )
    ]
    system = sum(1 for i in items if i["alert_class"] == SYSTEM_ALERT_CLASS)
    return {
        "state": "value",
        "reason": None,
        "non_system": len(items) - system,
        "system": system,
        "items": items,
    }


def _position_check_block(con, session_id):
    """The native-vs-track cross-check for ONE session card (XCK-01, XCK-02).

    Arms in order: an airodump session is ``na`` / ``airodump`` (the card renders nothing,
    D-640); a Kismet session with no ingested route is ``na`` / ``no_route``; a missing
    side table or summary row is ``unknown`` / ``not_cross_checked``; otherwise ``value``.
    The verdict is computed here at read time from the locked constants. The side table is
    probed through ``sqlite_master`` and never created: the read path runs no DDL. Counts
    and figures only, no per-device data (T-26-18).
    """
    def absent(state):
        return {
            "state": state["state"],
            "reason": state["reason"],
            "verdict": None,
            "ap": None,
            "clients": None,
            "constants": None,
        }

    if _session_families(con).get(session_id) != "kismet":
        return absent(field_state.na("airodump"))
    row = con.execute("SELECT has_track FROM session WHERE id = ?", (session_id,)).fetchone()
    if row is None or not row[0]:
        return absent({"state": "na", "reason": field_state.NO_ROUTE_NA})
    s = None
    if _table_sql(con, "position_check_summary") is not None:
        s = crosscheck.read_summary(con, session_id)
    if s is None:
        return absent(field_state.unknown("not_cross_checked"))
    statuses = (
        "ap_tested",
        "ap_no_fix",
        "ap_no_fix_time",
        "ap_no_track_near",
        "ap_outside_window",
        "ap_no_route",
    )
    return {
        "state": "value",
        "reason": None,
        "verdict": crosscheck.verdict(s),
        "ap": {
            "population": sum(s[k] or 0 for k in statuses),
            "tested": s["ap_tested"],
            "no_fix": s["ap_no_fix"],
            "no_fix_time": s["ap_no_fix_time"],
            "no_track_near": s["ap_no_track_near"],
            "outside_track_window": s["ap_outside_window"],
            "no_route": s["ap_no_route"],
            "residual_p50_m": s["ap_residual_p50_m"],
            "residual_p95_m": s["ap_residual_p95_m"],
            "residual_max_m": s["ap_residual_max_m"],
            "offset_n": s["ap_offset_n"],
            "offset_p5_s": s["ap_offset_p5_s"],
            "offset_p50_s": s["ap_offset_p50_s"],
            "offset_p95_s": s["ap_offset_p95_s"],
            "offset_too_large": crosscheck.offset_too_large(s),
            "offset_no_speed": (
                crosscheck.ap_offset_no_speed(con, session_id)
                if _table_sql(con, "position_check") is not None
                else 0
            ),
            "timejoin_p50_m": s["ap_timejoin_p50_m"],
        },
        "clients": {
            "tested": s["client_tested"],
            "no_fix": s["client_no_fix"],
            "untested_other": s["client_untested_other"],
            "residual_p50_m": s["client_residual_p50_m"],
            "residual_p95_m": s["client_residual_p95_m"],
            "residual_max_m": s["client_residual_max_m"],
            "offset_n": s["client_offset_n"],
            "offset_p50_s": s["client_offset_p50_s"],
        },
        "constants": {
            "window_s": crosscheck.WINDOW_S,
            "speed_floor_ms": crosscheck.SPEED_FLOOR_MS,
            "floor_m": crosscheck.FLOOR_M,
            "outlier_m": crosscheck.OUTLIER_M,
            "agrees_p95_m": crosscheck.AGREES_P95_M,
            "partly_p95_m": crosscheck.PARTLY_P95_M,
            "min_tested": crosscheck.MIN_TESTED,
        },
    }


def session_card(db, session_id):
    """Every API-04 card field for one session, or ``None`` if there is no such row.

    Assembles the passthroughs, the three derived fields and the positioning block.
    ``None`` propagates: a session with NULL metadata gets ``null`` duration and
    ``null`` local start, and the card renders the gap rather than inventing a zero.

    Nothing DB-wide is merged in (D-56). A caller that wants database totals asks
    for them separately and labels them separately, exactly as ``cli.split_scopes``
    keeps the ingest report's two blocks apart.
    """
    meta = session_meta(db, session_id)
    if meta is None:
        return None
    integrity = integrity_summary(db, session_id)
    meta_files = meta.pop("_meta_files")
    start_local = local_start(meta["start_utc"], meta["tz_offset_min"])
    if start_local is not None:
        local_start_reason = None
    elif not meta_files:
        local_start_reason = "no_meta"
    elif meta["start_utc"] is None:
        local_start_reason = "meta_without_start"
    else:
        # BE-WR-07 / D-587: the .meta had a start= but no offset could be derived from
        # its name stamp and start= (no stamp, unparseable, disagreeing or out of
        # range), so none was stored. Saying "no start=" would be false.
        local_start_reason = "meta_offset_unusable"
    with _open(db) as con:
        kismet = _kismet_card_block(con, session_id)
        kismet_alerts = _kismet_alerts_block(con, session_id)
        position_check = _position_check_block(con, session_id)
    return {
        **meta,
        **session_counts(db, session_id),
        "local_start": start_local,
        "local_start_reason": local_start_reason,
        "kismet": kismet,
        "kismet_alerts": kismet_alerts,
        "position_check": position_check,
        "duration_s": duration_s(meta["start_utc"], meta["end_utc"]),
        "distance_driven_m": distance_driven_m(db, session_id),
        "gps_gaps": gps_gap_count(db, session_id),
        "integrity": integrity,
        "positioning": positioning(db, meta["session_key"]),
    }


def session_cards(db):
    """Every session's card, in ``list_sessions`` order; ``[]`` on a fresh database."""
    return [session_card(db, s["id"]) for s in list_sessions(db)]


def _empty_summary():
    """``summary``'s answer for a database that does not exist or has no schema yet.

    Every value is a literal zero of the type the populated answer carries, so a
    caller never has to branch on absence and no field ever arrives as ``None``.
    These are the SAME zeros the populated path would compute over an empty set --
    see ``summary``'s docstring for why that makes them honest rather than invented.
    """
    return {
        "sessions": 0,
        "aps": 0,
        "clients": 0,
        "sightings": 0,
        "track": 0,
        "interp": 0,
        "native": 0,
        "gps_coverage": 0.0,
        "pct_track": 0.0,
        "pct_interp": 0.0,
        "pct_native": 0.0,
        "sessions_without_track": 0,
        "collector_kinds": [],
    }


def summary(db):
    """Every figure SESS-01's metric row renders, DB-WIDE (D-05).

    **This is the SECOND of the module docstring's two named scope exceptions, and
    the separation from ``session_cards`` is the point rather than an accident
    (D-56).** Nothing here is per-session and nothing in ``session_card`` is DB-wide.
    The row could have been computed in the browser by summing the cards
    ``GET /sessions`` already returns; it deliberately is not, because that sum would
    reintroduce ``T-02-15`` -- a database total rendered as a session figure, or the
    reverse -- one layer up, in a place no test looks. Here it is a separate function
    with a separate test, so the conflation has to get past a criterion to ship.

    **``count(*)`` on ``ap`` and ``client`` IS the distinct count. Do not add
    ``DISTINCT``.** ``ap.bssid`` and ``client.mac`` are the PRIMARY KEYs of those
    tables (``engine/schema.sql:52`` and ``:79``), so a row per BSSID is all the
    schema permits and ``count(*)`` and ``count(DISTINCT ...)`` are structurally
    identical here. Writing the keyword anyway would suggest to the next reader that
    the tables hold duplicates, and would hide the fact that matters: the ENGINE
    deduplicates both across sessions, which is exactly why an AP seen on three
    drives must be counted once (D-06) and why summing per-session counts is wrong.

    **Every figure is a DERIVED zero on an empty database (D-08).** A count over an
    empty set is a real measurement whose answer happens to be zero, not D-55's
    invented zero standing in for something unknown -- which is why the metric row
    RENDERS those zeros instead of hiding, and why every field of this dict is a
    plain ``int`` / ``float`` rather than ``| None``. The distinction is the whole of
    D-55: ``SessionCard.duration_s`` is ``None`` because nothing recorded the drive's
    length; ``summary()["aps"]`` is ``0`` because nothing has been ingested, and that
    IS the answer.

    **The ``or 0`` guards are load-bearing, not defensive noise.** MEASURED against a
    fresh ``engine/schema.sql`` in ``:memory:``, the sighting aggregate returns
    ``(0, None, None)``: SQLite's ``sum()`` over zero rows is NULL, not 0. Without
    the guards the response carries ``null`` for ``track`` and ``interp`` and the
    ``_pct`` calls raise ``TypeError``, so the empty-database answer would be a crash
    or a lie rather than D-08's honest zeros.

    D-07 (amended by Phase 24): ``gps_coverage`` is ``(track + interp + native) /
    sightings`` (operator-locked: Kismet's native positions count in the headline
    numerator), and the shares it is made of are returned BESIDE it, never folded into it. An interpolated position
    is an estimate; a caller must always be able to see how much of the headline is
    estimated, because an estimate shown as a measurement is the one thing this
    project's core value forbids. ``sessions_without_track`` (D-313) discloses the
    sessions the headline cannot speak for at all: a session with no GPS track
    positions nothing -- on airodump; a Kismet session is placed natively at Kismet's
    own GPS fix, so it is not counted (FE-WR-03) -- so its sightings sit in the
    denominator as unlocated.

    AMENDED BY PHASE 13 (D-337/D-338): the null-BSSID pseudo-AP and the broadcast BSSID are excluded here.
    """
    if not os.path.exists(db):
        return _empty_summary()
    with _open(db) as con:
        if not _has_session_table(con):
            return _empty_summary()
        sessions = con.execute("SELECT count(*) FROM session").fetchone()[0] or 0
        # D-605 (FE-WR-03): only an airodump session with no track positions nothing;
        # a Kismet session is placed natively, so it is not counted.
        families = _session_families(con)
        trackless = [r[0] for r in con.execute("SELECT id FROM session WHERE has_track = 0")]
        sessions_without_track = sum(1 for sid in trackless if families.get(sid) == "airodump")
        aps = (
            con.execute(
                "SELECT count(*) FROM ap a WHERE a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
            ).fetchone()[0]
            or 0
        )
        clients = con.execute("SELECT count(*) FROM client").fetchone()[0] or 0
        # `pos_source = 'track'` yields SQLite's integer 0/1, summed here exactly as
        # `cli.session_position_counts` already does it -- the same idiom, not a new
        # one. `sum()` over zero rows is NULL: measured `(0, None, None)`.
        n, track, interp, native = con.execute(
            "SELECT count(*), sum(pos_source = 'track'), sum(pos_source = 'interp'),"
            " sum(pos_source = 'native') FROM sighting"
        ).fetchone()
        kinds = sorted(set(families.values()))
    n, track, interp, native = n or 0, track or 0, interp or 0, native or 0
    return {
        "sessions": sessions,
        "aps": aps,
        "clients": clients,
        "sightings": n,
        "track": track,
        "interp": interp,
        "native": native,
        "gps_coverage": _pct(track + interp + native, n),
        "pct_track": _pct(track, n),
        "pct_interp": _pct(interp, n),
        "pct_native": _pct(native, n),
        "sessions_without_track": sessions_without_track,
        "collector_kinds": kinds,
    }


def _client_probe_tally(by_mac, mac, randomized, tally):
    """One associated client's probe tally, with a randomized MAC's names WITHHELD.

    **Review finding WR-01 (phase 07).** Spec section 11 and TBL-05 say a randomized
    client shows no probes. That used to be enforced only by the frontend renderer
    (``probesCell`` ARM 1), so under ``?reveal_probes=true`` the names of randomized
    clients still crossed the wire -- into the TanStack cache, the browser's network
    log, any HAR, and the body every other API consumer reads. The guarantee now lives
    HERE, where ``randomized`` is already known: a randomized client's ``essids`` is
    ``null`` and ``redacted`` is ``true`` WHATEVER the caller asked for. The COUNT is
    kept -- it is not a name, and zeroing it would claim a measured nothing (D-55). The
    renderer's arm stays as defence in depth.

    A client absent from ``by_mac`` probed for nothing: a present, honest zero carrying
    the observation's own ``redacted`` flag, exactly as before.
    """
    held = by_mac.get(mac)
    if randomized:
        return {
            "redacted": True,
            "probes": 0 if held is None else held["probes"],
            "essids": None,
        }
    if held is None:
        return {"redacted": tally["redacted"], "probes": 0, "essids": None}
    return held


def _placeholder_detail(db, bssid, redact_probes):
    """The flagged detail of a placeholder BSSID: its stations per session (D-341, D-342).

    A placeholder is not a network, so no ``ap`` row is read and no network-shaped field
    is returned (R-13-2). Sessions are every session holding the placeholder as an
    ``ap_session`` row OR as stations filed under it (UNION), so a placeholder row with
    zero stations still yields its group with ``stations: []`` (D-341), and
    ``sessions: []`` means neither exists (D-342). The ``ap_session`` arm is the literal
    COUNT form (``a.bssid IN``), registered in the placeholder census.

    The stations go through the existing probe path on ONE connection (D-354, WR-01,
    D-70): ``probes(..., by_client=True, con=con)`` and ``_client_probe_tally`` withhold
    a randomized station's names whatever ``redact_probes`` says. The client labels them
    "not associated (null BSSID)" (D-344); this function never calls them associated.
    The predicate on the normal ``ap`` / ``ap_session`` reads is kept as a fail-safe.
    """
    sessions = []
    with _open(db) as con:
        found = con.execute(
            "SELECT s.id, s.session_key, s.name FROM session s WHERE s.id IN ("
            "SELECT a.session_id FROM ap_session a WHERE a.bssid = ? "
            "AND a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF') "
            "UNION SELECT cs.session_id FROM client_session cs WHERE cs.assoc_bssid = ?) "
            "ORDER BY s.id",
            (bssid, bssid),
        ).fetchall()
        labels = session_labels(con)  # D-397/D-416: display name (label, else engine name)
        for session_id, session_key, session_name in found:
            session_name = display_name(labels, session_key, session_name)
            tally = probes(
                db, session_id, redact_probes=redact_probes, by_client=True, con=con
            )
            by_mac = tally["clients"]
            fields = _collector_fields_for(con, session_id)
            stations = [
                {
                    "mac": c[0],
                    "vendor": c[1],
                    "randomized": bool(c[2]),
                    "best_power": c[3],
                    "packets": c[4],
                    "first_seen_utc": c[5],
                    "last_seen_utc": c[6],
                    "probes": _client_probe_tally(by_mac, c[0], bool(c[2]), tally),
                    "mobile": fields.mobile(c[0]),
                    "span_m": fields.span(c[0]),
                }
                for c in con.execute(
                    "SELECT c.mac, c.manufacturer, c.randomized, cs.best_power,"
                    " cs.packets, cs.first_seen_utc, cs.last_seen_utc"
                    " FROM client_session cs JOIN client c ON c.mac = cs.mac"
                    " WHERE cs.session_id = ? AND cs.assoc_bssid = ?"
                    " ORDER BY cs.mac",
                    (session_id, bssid),
                ).fetchall()
            ]
            sessions.append(
                {
                    "session_id": session_id,
                    "session_key": session_key,
                    "session_name": session_name,
                    "probes_redacted": tally["redacted"],
                    "stations": stations,
                }
            )
    return {"bssid": bssid, "placeholder": True, "sessions": sessions}


def network_detail(db, bssid, redact_probes=True):
    """API-07's AP detail: the GLOBAL ``ap`` row plus an ARRAY of per-session observations.

    **This is the one BSSID-GLOBAL function in this module, and the array is the
    whole shape (D-68).** ``ap`` is keyed by BSSID globally; ``ap_session`` is
    per-session. A BSSID seen on two drives has TWO securities, TWO powers and TWO
    positions, and collapsing them into a single "current" position silently picks a
    winner -- which is the map lying about where something was, reached by a
    different route than bad positioning. So there is no flattening option here, not
    even an opt-in one. Requiring a ``?session_id=`` was rejected because the
    endpoint is deliberately BSSID-global -- it is how the operator asks "where else
    did I see this?" -- and returning only the most recent session was rejected as
    the same silent winner-picking by another name.

    **The measurement limit, stated plainly.** The ref-drive fixture contains exactly ONE
    session, so every cross-session behaviour of this function is UNMEASURABLE
    against it: a single-session green here proves the array has one entry and
    nothing more. Plan 04-01's constructed fixtures -- notably
    ``build_shared_bssid_two_session_db`` -- are what make the shape measurable, and
    04-07 is where that arm lands. This is the fixture-dependence shape Phase 02 was
    burned by six times, and naming it is the only thing that keeps it from
    recurring.

    ``None`` -- the caller's 404 -- is owed ONLY to an absent ``ap`` row. A BSSID
    that exists but carries no position estimate returns a full result with a null
    position, because absent is not the same as unpositioned: 404-ing an unpositioned
    AP would hide 255 real networks (measured) behind a "not found". That is D-71,
    which is D-54 applied to reads -- HTTP status describes the REQUEST, not the
    data.

    **Absence is established STRUCTURALLY**, by querying the ``ap`` row and testing
    ``is None``, exactly as ``session_meta`` and ``_has_session_table`` do -- never by
    catching ``sqlite3.Error``, which would report a locked or corrupt database as
    "not found". ruff's ``BLE001`` rejects the blind form anyway.

    **The BSSID is UPPER-CASED before it is bound, and that normalisation lives HERE,
    in the data layer, not only at the route (D-71).** ``ap.bssid`` is stored
    uppercase (measured), so ``aa:bb:..`` would otherwise miss its own row; doing it
    here means a future non-HTTP caller inherits the behaviour instead of having to
    remember it -- the same structural-inheritance argument as D-42 and D-57. The
    value is BOUND, never concatenated (``T-03-40``).

    **``err_m`` is derived per observation, on the connection this function already
    holds**, passing THAT observation's own ``session_id``, ``est_method``,
    ``est_lat`` and ``est_lon``. Nothing rounds the coordinates between the query and
    the derivation: ``err_for_estimate``'s coordinate equality on REAL doubles is
    exact ONLY because those values are bit-for-bit copies written by a correlated
    subquery with no arithmetic. ``None`` means the AP was placed from the trusted
    track and the engine measured no radius (D-61), never a nominal floor.

    **ONE connection is opened for the whole call, however many observations the
    BSSID has (review finding WR-03).** ``probes`` used to be called with a PATH
    once per observation, from inside this function's own ``with _open(db)`` --
    measured at THREE connections for a two-observation BSSID. That is the second
    connection path ``err_for_estimate``'s docstring forbids (``T-04-09``), and it
    tore the snapshot: the ``ap_session`` and ``client_session`` rows came from
    ``con`` while the probe rows came from a connection opened and closed later, so
    a concurrent ingest could be observed HALF-APPLIED inside one response. The
    connection is now lent to ``probes`` through its ``con`` parameter, exactly as
    it is to ``err_for_estimate``. One call per observation remains, and that is not
    the N+1: ``ap_session`` is keyed by ``(session_id, bssid)``, so each observation
    is a DIFFERENT session and each tally is a different session's probe rows.

    ``clients`` per observation is the ``client_session`` rows in THAT session whose
    ``assoc_bssid`` is this BSSID, joined to ``client`` for ``randomized`` and
    ``manufacturer`` (D-69).

    **AMENDED BY PHASE 07 (D-125) -- REDACTION IS NOW THREADED, STILL DEFAULTED ON.**
    The original wording is preserved verbatim so the narrowing leaves evidence.

    *Original wording, no longer true of this function:* "**Redaction is INHERITED,
    not requested:** ``probes`` is called with its redaction parameter left at its
    default and NOTHING passed, so D-70 holds by construction and this function
    offers no reveal path at all -- the token that would turn redaction off is not
    written anywhere below. A client that probed for nothing gets a tally of ZERO
    probes with ``essids`` null -- a present, honest zero, not an omitted key."

    *What is true now.* ``redact_probes`` defaults to ``True`` here exactly as it
    does on ``probes``, so a caller that says nothing about redaction -- including
    every non-HTTP caller -- still gets the redacted form (D-57). The value is passed
    straight through to ``probes`` and nothing else reads it; the one route that may
    set it false is ``GET /networks/{bssid}?reveal_probes=true`` (D-125), which does
    the negation once, at the route. A client that probed for nothing still gets a
    tally of ZERO probes with ``essids`` null, carrying the observation's own
    ``redacted`` flag -- a present, honest zero, not an omitted key.

    **A randomized client's probed names are NEVER returned** (review finding WR-01),
    whatever ``redact_probes`` says: :func:`_client_probe_tally` withholds them here,
    server-side, so the frontend's matching rule is defence in depth rather than the
    only control.

    ``essid`` is returned exactly as stored (D-67) and ``est_method`` is the engine's
    own vocabulary verbatim (D-60), as in ``networks_page``.

    **``uptime`` is derived per observation on this same connection (Phase 07.1,
    D-140).** :func:`_uptime_for` gathers THAT session's stored TSF samples and the
    shared pure rule ``prowl_beacons.uptime_state`` decides the state, so the browser
    never infers one. The structural side-table check runs once per call; a
    database without the beacon tables reports ``not_parsed`` for every observation.

    **AMENDED BY PHASE 07.2 (D-149, D-150, D-151).** Each observation also carries
    ``pqc``: the full verdict (``pqc.DETAIL_KEYS``) decided at read time by
    ``backend/pqc.classify`` from THAT observation's stored CSV fields and
    :func:`_beacon_ie_row` bound to ITS ``session_id`` (D-56), so a BSSID seen on two
    drives gets two independent verdicts. Nothing is stored; a database with no
    ``beacon_ie`` table classifies every observation from its CSV.

    AMENDED BY PHASE 13 (D-337/D-338): the null-BSSID pseudo-AP and the broadcast BSSID are excluded here.
    """
    bssid = bssid.upper()
    if bssid in PLACEHOLDER_BSSIDS:
        return _placeholder_detail(db, bssid, redact_probes)
    with _open(db) as con:
        ap = con.execute(
            "SELECT a.bssid, a.manufacturer, a.locally_admin, a.first_seen_utc,"
            " a.last_seen_utc"
            " FROM ap a WHERE a.bssid = ? AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (bssid,),
        ).fetchone()
        if ap is None:
            return None
        rows = con.execute(
            "SELECT a.session_id, s.session_key, s.name, a.essid, a.hidden, a.channel,"
            " a.band, a.security_class, a.best_power, a.is_self, a.first_seen_utc,"
            " a.last_seen_utc, a.est_lat, a.est_lon, a.est_method,"
            " a.privacy_raw, a.cipher_raw, a.auth_raw"
            " FROM ap_session a JOIN session s ON s.id = a.session_id"
            " WHERE a.bssid = ? AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
            " ORDER BY a.session_id",
            (bssid,),
        ).fetchall()
        has_tables = _has_beacon_tables(con)
        labels = session_labels(con)  # D-397/D-416: display name (label, else engine name)
        families = _session_families(con)
        observations = []
        for r in rows:
            session_id = r[0]
            tally = probes(
                db, session_id, redact_probes=redact_probes, by_client=True, con=con
            )
            by_mac = tally["clients"]
            fields = _collector_fields_for(con, session_id)  # D-626: this session's own
            observation = {
                "session_id": session_id,
                "session_key": r[1],
                "session_name": display_name(labels, r[1], r[2]),
                "essid": r[3],
                "hidden": bool(r[4]),
                "channel": r[5],
                "band": r[6],
                "security_class": r[7],
                "best_power": r[8],
                "is_self": bool(r[9]),
                "first_seen_utc": r[10],
                "last_seen_utc": r[11],
                "est_lat": r[12],
                "est_lon": r[13],
                "est_method": r[14],
                "probes_redacted": tally["redacted"],
                "collector_kind": families.get(session_id),
                "kismet_type": _kismet_types_for(con, session_id).get(bssid),
                "pmf": fields.pmf(bssid),
                "mobile": fields.mobile(bssid),
                "span_m": fields.span(bssid),
            }
            if observation["est_method"] == "native_peak":
                interp_err = None
                native_state = _native_radius_state(con, session_id, bssid)
            else:
                interp_err = err_for_estimate(
                    con,
                    session_id,
                    bssid,
                    observation["est_method"],
                    observation["est_lat"],
                    observation["est_lon"],
                )
                native_state = None
            observation.update(
                _err_fields(
                    observation["est_method"],
                    observation["est_lat"],
                    observation["collector_kind"],
                    interp_err,
                    native_state,
                )
            )
            observation["uptime"] = _uptime_for(con, session_id, bssid, has_tables)
            kismet_bits = _kismet_bitfields_for(con, session_id)
            if kismet_bits is None:
                observation["pqc"] = pqc.classify(
                    r[15], r[16], r[17], _beacon_ie_row(con, session_id, bssid)
                )
            else:
                observation["pqc"] = pqc.classify(
                    r[15], r[16], r[17], None, kismet_bitfield=kismet_bits.get(bssid)
                )
            observation["clients"] = [
                {
                    "mac": c[0],
                    "vendor": c[1],
                    "randomized": bool(c[2]),
                    "best_power": c[3],
                    "packets": c[4],
                    "first_seen_utc": c[5],
                    "last_seen_utc": c[6],
                    "probes": _client_probe_tally(by_mac, c[0], bool(c[2]), tally),
                    "mobile": fields.mobile(c[0]),
                    "span_m": fields.span(c[0]),
                }
                for c in con.execute(
                    "SELECT c.mac, c.manufacturer, c.randomized, cs.best_power,"
                    " cs.packets, cs.first_seen_utc, cs.last_seen_utc"
                    " FROM client_session cs JOIN client c ON c.mac = cs.mac"
                    " WHERE cs.session_id = ? AND cs.assoc_bssid = ?"
                    " ORDER BY cs.mac",
                    (session_id, bssid),
                ).fetchall()
            ]
            observations.append(observation)
    return {
        "bssid": ap[0],
        "vendor": ap[1],
        "locally_admin": bool(ap[2]),
        "first_seen_utc": ap[3],
        "last_seen_utc": ap[4],
        "observations": observations,
    }


def networks_page(
    db,
    session_id,
    q=None,
    security=None,
    band=None,
    hide_self=False,
    pqc=None,
    sort="bssid",
    direction="asc",
    limit=DEFAULT_PAGE_SIZE,
    offset=0,
):
    """One page of API-06's network table, plus the total matching the FILTERS.

    Returns ``{"rows": [...], "total": int, "limit": int, "offset": int}``. Each row
    is a plain dict carrying the columns spec section 8.2's table renders, plus
    ``err_m`` -- the radius of the sighting that actually placed that AP.

    **RAISES ``AmbiguousEstimateError`` (D-78), AND ITS BLAST RADIUS IS THE WHOLE
    VIEW.** ``err_for_estimate`` refuses when one AP's error-radius candidate set is
    ambiguous or empty, and it is called inside the loop over this page's rows, so
    ONE degenerate AP takes down EVERY page and every one of the 18 orderings of
    ``GET /sessions/{id}/networks`` with a 500. The operator sees none of the
    session's networks, including every one that is fine.

    That is stated here because it was not stated anywhere until review finding
    WR-05 -- neither this docstring nor ``map_features``' mentioned that they can
    raise at all, even though both spend paragraphs on the radius derivation, and
    ``get_network``'s was the only one that named it (on the endpoint where the
    blast radius genuinely IS one network). An operator meeting a blanket 500 needs
    to know where to look.

    The refusal itself is right for the choice D-78 weighed it against -- rendering
    that AP as ``err_m: null``, which would present an unknown radius as a measured
    absence. Whether a SESSION-WIDE view should refuse WHOLESALE, or omit the
    offending AP and surface it as a counted, separately-labelled figure beside
    ``unpositioned_aps`` (the D-56 move this phase already made twice), is a
    DIFFERENT question with a real tradeoff on both sides, and it is deliberately
    left open here rather than decided inside a fix pass. Phase 08 decided it for the map (D-219) and Phase 07.4 for the posture page (D-200): both now omit and count the offending AP; this route still refuses wholesale. The record is now as wide
    as the code; narrowing the radius would be a design change and needs a plan.

    It reaches ``structural_failure_handler`` by type (it subclasses
    ``cli.CliError``), so the 500 carries this API's documented body shape and not a
    bare ``Internal Server Error``.

    **Two statements, not one, and the second is not a cost to be optimised away.**
    D-65 requires a total alongside the page, and the window-function spelling of it
    (``count(*) OVER ()``) cannot supply one: the window is evaluated over the rows
    the query RETURNS, so an OFFSET past the end returns zero rows and the total
    comes back with them. The endpoint would then report ``total: 0`` for a filter
    matching thousands of networks -- a false number, shown at exactly the moment the
    operator is paging. The separate count costs about 1 ms at this row count
    (measured), which buys a figure that is right on every page.

    **The two statements share their WHERE text VERBATIM.** They must, or a filter
    could apply to the page and not to the total, and the table would show 50 rows
    under a count in the thousands. Sharing it through a variable is not available: the
    write census (``tests/test_backend_queries.py``) requires argument 0 of every
    ``.execute()`` to be a string LITERAL, so the text is duplicated in the source
    and the duplication is what a test compares.

    **Search is a literal-needle substring test over folded case (D-76), never a
    pattern match.** SQL's pattern operator treats ``_`` as a single-character
    wildcard, and hundreds of this capture's ESSIDs contain one: research
    reproduced a 4-character term returning ELEVEN rows where exactly one is
    correct, with nothing in the response to say so. ``instr`` treats its needle as
    a LITERAL, so there is no wildcard semantics and therefore no escaping left for
    a future caller to forget -- the defect cannot return by omission, which is why
    D-76 replaced D-63's escape-the-term mechanism while keeping its property.
    ``PYFOLD_SQL_NAME`` supplies the Unicode-correct folding SQLite's own ASCII
    folding does not. The ``coalesce`` wrappers are mandatory and are a
    ``str.casefold`` guard ONLY: that function raises on ``None`` and
    ``ap.manufacturer`` is NULL on dozens of rows. They never reach the
    projection -- see ``essid`` below.

    **Optionality is a bound guard, not a composed clause.** ``(:param IS NULL OR
    ...)`` is how a filter is made optional here, because building the WHERE text at
    runtime produces a non-literal first argument and the census refuses it. An
    empty search term needs no special case: an empty needle is found in every
    string, so it matches every row, which is what "no filter" means.

    **No filter carries an allowlist, and that is deliberate: ``unknown`` is a REAL
    stored value in both filtered columns.** Measured: ``band`` and ``security_class`` are
    both ``unknown`` on many rows. A filter vocabulary that omitted it -- the
    natural reading of "unknown means unset" -- would make those networks unreachable
    and the operator's filtered counts would silently stop summing to the session
    card's total.

    **The ORDER BY ends in an UNCONDITIONAL ``a.bssid``, and that term is D-64.**
    Every ``CASE`` arm above it can evaluate to NULL for every row; the tie-break
    cannot, because ``bssid`` is ``ap_session``'s second primary-key member and is
    therefore unique within a session. That makes every ordering TOTAL, so no row
    can repeat on one page and vanish from another as the storage engine's row order
    shifts. The in-repo demonstration of what an untie-broken ordering costs is the
    engine's own ranked CTE (``engine/interpolate.py:62-73``): 412 APs have top-rank
    sightings tied on power with no further key. The tie-break stays ASCENDING even
    under a descending primary sort -- it breaks ties, it does not participate in
    the sort the caller asked for.

    The ladder is HAND-WRITTEN, one arm per allowlisted key, inside the same fixed
    literal. It is never generated: a generated ladder is not an ``ast.Constant``
    and goes red against the census. No caller string is ever concatenated into SQL
    (``T-03-40``); the statement only RECOGNISES the names in ``SORTABLE_COLUMNS``,
    and an unrecognised ``sort`` falls through every arm to the bare tie-break. The
    route rejects a non-allowlisted ``sort`` with a 422 before this runs (04-04), so
    the fall-through is a floor and not the contract.

    ``limit`` and ``offset`` are clamped HERE as well as at the route, so a future
    non-HTTP caller cannot page past ``MAX_PAGE_SIZE`` by skipping the validation
    layer (``T-04-12``).

    **``err_m`` is derived HERE, on the connection this function already holds.**
    ``err_for_estimate`` takes an OPEN connection, and this function opens and closes
    its own; a route-layer derivation could reach one only by calling the private
    ``_open`` itself, which is a second connection path (``T-04-09``). Deriving here
    also keeps the binding property intact: NOTHING rounds ``est_lat`` or ``est_lon``
    between the page query and the derivation, and that derivation's coordinate
    equality on REAL doubles is exact only while the values are bit-for-bit copies.
    ``None`` means the AP was placed from the trusted track and the engine measured
    no radius (D-61) -- never a nominal floor.

    **``essid`` is returned EXACTLY as stored (D-67).** It is not coalesced to
    ``None`` and no ``"(hidden)"`` placeholder is substituted: 1,254 of these rows
    carry a real empty string alongside ``hidden = 1``, and a server-side placeholder
    is something the frontend could not tell apart from an AP genuinely broadcasting
    that text. ``est_method`` is likewise the engine's own vocabulary verbatim
    (D-60), so the value greps straight back to the module that wrote it.

    **AMENDED BY PHASE 07.2 (D-149, D-150, D-151).** Each row also carries ``pqc``:
    ``pqc.row_view`` of the verdict ``backend/pqc.classify`` decides at read time,
    through :func:`_pqc_classifier` (one literal SELECT of THIS session's beacon_ie
    rows per request, one classify per BSSID). The three raw CSV security fields are
    appended to the END of the page projection so ``r[0]..r[14]`` keep their
    positions, and they travel ONLY inside ``pqc``, verbatim, never as top-level row
    keys.

    **AMENDED BY PHASE 07.2 (D-156, D-162): whole-session PQC filter and sort.**
    ``pqc`` (a ``pqc.PQC_BUCKETS`` member, or None for no filter; the route refuses
    anything else) filters server-side over the whole session, ANDed with the other
    filters, and the three ``DERIVED_SORT_KEYS`` sort by ``pqc.ordinal`` over the whole
    session, never page-locally. Both go through two SQL functions registered on THIS
    request's connection (``PQC_BUCKET_SQL_NAME``, ``PQC_RANK_SQL_NAME``) around the
    memoised classifier, so the statements stay string literals with bound
    parameters and the T-03-40 census holds. They are registered per request rather
    than in ``_open`` because their closure holds this session's IE map. The guard is
    written verbatim into BOTH the count and the page literal, so ``total`` always
    describes the rows. The PQC arms put NULL ranks last in BOTH directions because
    SQLite sorts NULL first under ASC by default, and an unknown verdict (NULL rank)
    must sit last whichever way the operator sorts (D-156).

    **AMENDED BY PHASE 07.3 (D-170, D-172, D-175, D-176, D-182).** Each row also carries
    ``geo``: ``geo.row_view`` of the verdict ``backend/geo.py`` decides at read time,
    through :func:`_geo_classifier` (three literal SELECTs of THIS session per request,
    one attribution per distinct estimate). It carries the radius and both of its
    components, or the cause of an unknown, and never a coordinate. The count literal
    is unchanged: there is no State filter this phase.

    **AMENDED BY PHASE 07.3-06 (D-181): whole-session State sort.** ``sort="state"``
    orders by ``geo.rank`` over the whole session through ``GEO_RANK_SQL_NAME``,
    registered on THIS request's connection around the same memoised classifier, in
    two hand-written arms at the head of the ladder. The rank is TEXT, so BINARY
    collation gives D-181's order: state codes A to Z, then uncertain, then outside
    the US. Both arms carry NULLS LAST because SQLite sorts NULL first under ASC
    (RESEARCH Pitfall 8), and an unknown verdict must sit last whichever way the
    operator sorts; the ``a.bssid`` tie-break stays last. An ambiguous interp radius
    ranks as ``GEO_RANK_AMBIGUOUS`` inside SQL (never raising there) and is refused by
    the row loop on the page that holds it; a direction-free leading key places it after
    every real rank and before unknown in both directions, so ``dir=desc`` does not
    refuse page 1 (WR-05, 07.3 code review). There is still no State filter (CONTEXT
    Deferred), so the count literal is unchanged.
    """
    limit = max(1, min(int(limit), MAX_PAGE_SIZE))
    offset = max(0, int(offset))
    filters = {
        "session_id": session_id,
        "q": q,
        "security": security,
        "band": band,
        "hide_self": 1 if hide_self else 0,
        "pqc": pqc,
    }
    with _open(db) as con:
        verdict = _pqc_classifier(con, session_id)
        geo_verdict = _geo_classifier(con, session_id)
        con.create_function(
            PQC_BUCKET_SQL_NAME,
            4,
            lambda b, p, c, a: verdict(b, p, c, a)["bucket"],
            deterministic=True,
        )
        con.create_function(
            PQC_RANK_SQL_NAME,
            4,
            lambda b, p, c, a: pqc_module.ordinal(verdict(b, p, c, a)),
            deterministic=True,
        )
        con.create_function(
            GEO_RANK_SQL_NAME, 4, _geo_rank_callable(geo_verdict), deterministic=True
        )
        family = _session_families(con).get(session_id)
        kismet_types = _kismet_types_for(con, session_id)
        # XCK-03: one prefetch for the whole page; never a per-row scan (TBL-06).
        native_radii = _native_radius_map(con, session_id) if family == "kismet" else {}
        # Phase 25: PMF, Mobile and span, once per request before any statement (never a UDF).
        fields = _collector_fields_for(con, session_id)
        collector_rank = COLLECTOR_RANKS.get(family, COLLECTOR_RANK_UNKNOWN)
        con.create_function(
            COLLECTOR_RANK_SQL_NAME, 1, lambda b: collector_rank, deterministic=True
        )
        con.create_function(
            KISMET_TYPE_RANK_SQL_NAME, 1, kismet_types.get, deterministic=True
        )
        for name, fn in (
            (PMF_RANK_SQL_NAME, fields.pmf_rank),
            (PMF_STATE_RANK_SQL_NAME, fields.pmf_state_rank),
            (MOBILE_RANK_SQL_NAME, fields.mobile_rank),
            (MOBILE_STATE_RANK_SQL_NAME, fields.mobile_state_rank),
        ):
            con.create_function(name, 1, fn, deterministic=True)
        total = (
            con.execute(
                "SELECT count(*)"
                " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
                " WHERE a.session_id = :session_id"
                " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
                "   AND (:q IS NULL"
                "        OR instr(pyfold(coalesce(a.essid, '')), pyfold(:q)) > 0"
                "        OR instr(pyfold(a.bssid), pyfold(:q)) > 0"
                "        OR instr(pyfold(coalesce(p.manufacturer, '')), pyfold(:q)) > 0)"
                "   AND (:security IS NULL OR a.security_class = :security)"
                "   AND (:band IS NULL OR a.band = :band)"
                "   AND (:hide_self = 0 OR a.is_self = 0)"
                "   AND (:pqc IS NULL OR pqc_bucket(a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw) = :pqc)",
                filters,
            ).fetchone()[0]
            or 0
        )
        page = con.execute(
            "SELECT a.bssid, a.essid, a.hidden, a.channel, a.band, a.security_class,"
            " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
            " a.est_lat, a.est_lon, a.est_method, p.manufacturer, p.locally_admin,"
            " a.privacy_raw, a.cipher_raw, a.auth_raw"
            " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
            " WHERE a.session_id = :session_id"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
            "   AND (:q IS NULL"
            "        OR instr(pyfold(coalesce(a.essid, '')), pyfold(:q)) > 0"
            "        OR instr(pyfold(a.bssid), pyfold(:q)) > 0"
            "        OR instr(pyfold(coalesce(p.manufacturer, '')), pyfold(:q)) > 0)"
            "   AND (:security IS NULL OR a.security_class = :security)"
            "   AND (:band IS NULL OR a.band = :band)"
            "   AND (:hide_self = 0 OR a.is_self = 0)"
            "   AND (:pqc IS NULL OR pqc_bucket(a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw) = :pqc)"
            " ORDER BY"
            "   CASE WHEN :sort IS NOT 'state' THEN 0"
            "        WHEN geo_rank(a.bssid, a.est_lat, a.est_lon, a.est_method) IS NULL THEN 2"
            "        WHEN geo_rank(a.bssid, a.est_lat, a.est_lon, a.est_method)"
            "             = '9:ambiguous' THEN 1"
            "        ELSE 0 END ASC,"
            "   CASE WHEN :sort = 'state' AND :dir = 'asc'"
            "        THEN geo_rank(a.bssid, a.est_lat, a.est_lon, a.est_method)"
            "        END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'state' AND :dir = 'desc'"
            "        THEN geo_rank(a.bssid, a.est_lat, a.est_lon, a.est_method)"
            "        END DESC NULLS LAST,"
            "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'asc'"
            "        THEN pqc_rank(a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw)"
            "        END ASC NULLS LAST,"
            "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'desc'"
            "        THEN pqc_rank(a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw)"
            "        END DESC NULLS LAST,"
            "   CASE WHEN :sort = 'collector' AND :dir = 'asc'"
            "        THEN collector_rank(a.bssid) END ASC,"
            "   CASE WHEN :sort = 'collector' AND :dir = 'desc'"
            "        THEN collector_rank(a.bssid) END DESC,"
            "   CASE WHEN :sort = 'kismet_type' AND :dir = 'asc'"
            "        THEN kismet_type_rank(a.bssid) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'kismet_type' AND :dir = 'desc'"
            "        THEN kismet_type_rank(a.bssid) END DESC NULLS LAST,"
            "   CASE WHEN :sort = 'pmf' AND :dir = 'asc'"
            "        THEN pmf_rank(a.bssid) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'pmf' AND :dir = 'desc'"
            "        THEN pmf_rank(a.bssid) END DESC NULLS LAST,"
            "   CASE WHEN :sort = 'pmf' THEN pmf_state_rank(a.bssid) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'mobile' AND :dir = 'asc'"
            "        THEN mobile_rank(a.bssid) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'mobile' AND :dir = 'desc'"
            "        THEN mobile_rank(a.bssid) END DESC NULLS LAST,"
            "   CASE WHEN :sort = 'mobile' THEN mobile_state_rank(a.bssid) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'essid' AND :dir = 'asc' THEN a.essid END ASC,"
            "   CASE WHEN :sort = 'essid' AND :dir = 'desc' THEN a.essid END DESC,"
            "   CASE WHEN :sort = 'bssid' AND :dir = 'asc' THEN a.bssid END ASC,"
            "   CASE WHEN :sort = 'bssid' AND :dir = 'desc' THEN a.bssid END DESC,"
            "   CASE WHEN :sort = 'security_class' AND :dir = 'asc'"
            "        THEN a.security_class END ASC,"
            "   CASE WHEN :sort = 'security_class' AND :dir = 'desc'"
            "        THEN a.security_class END DESC,"
            "   CASE WHEN :sort = 'band' AND :dir = 'asc' THEN a.band END ASC,"
            "   CASE WHEN :sort = 'band' AND :dir = 'desc' THEN a.band END DESC,"
            "   CASE WHEN :sort = 'channel' AND :dir = 'asc' THEN a.channel END ASC,"
            "   CASE WHEN :sort = 'channel' AND :dir = 'desc' THEN a.channel END DESC,"
            # D-301 (Phase 11): airodump's -1 is its no-reading sentinel, so it sorts with
            # NULL, last in both directions. Byte-identical in queries.networks_page and
            # query._execute (census: test_power_arm_is_identical_in_networks_page_and_...).
            "   CASE WHEN :sort = 'best_power' AND :dir = 'asc'"
            "        THEN nullif(a.best_power, -1) END ASC NULLS LAST,"
            "   CASE WHEN :sort = 'best_power' AND :dir = 'desc'"
            "        THEN nullif(a.best_power, -1) END DESC NULLS LAST,"
            "   CASE WHEN :sort = 'vendor' AND :dir = 'asc' THEN p.manufacturer END ASC,"
            "   CASE WHEN :sort = 'vendor' AND :dir = 'desc' THEN p.manufacturer END DESC,"
            "   CASE WHEN :sort = 'first_seen' AND :dir = 'asc'"
            "        THEN a.first_seen_utc END ASC,"
            "   CASE WHEN :sort = 'first_seen' AND :dir = 'desc'"
            "        THEN a.first_seen_utc END DESC,"
            "   CASE WHEN :sort = 'last_seen' AND :dir = 'asc'"
            "        THEN a.last_seen_utc END ASC,"
            "   CASE WHEN :sort = 'last_seen' AND :dir = 'desc'"
            "        THEN a.last_seen_utc END DESC,"
            "   a.bssid"
            " LIMIT :limit OFFSET :offset",
            {
                **filters,
                "sort": sort,
                "dir": direction,
                "limit": limit,
                "offset": offset,
            },
        ).fetchall()
        rows = []
        for r in page:
            row = {
                "bssid": r[0],
                "essid": r[1],
                "hidden": bool(r[2]),
                "channel": r[3],
                "band": r[4],
                "security_class": r[5],
                "best_power": r[6],
                "is_self": bool(r[7]),
                "first_seen_utc": r[8],
                "last_seen_utc": r[9],
                "est_lat": r[10],
                "est_lon": r[11],
                "est_method": r[12],
                "vendor": r[13],
                "locally_admin": bool(r[14]),
                "collector_kind": family,
                "kismet_type": kismet_types.get(r[0]),
                "pmf": fields.pmf(r[0]),
                "mobile": fields.mobile(r[0]),
                "span_m": fields.span(r[0]),
            }
            # A native row's radius comes from the prefetch (XCK-03); any other row asks
            # err_for_estimate exactly as before (D-61 / interp).
            if row["est_method"] == "native_peak":
                interp_err = None
            else:
                interp_err = err_for_estimate(
                    con,
                    session_id,
                    row["bssid"],
                    row["est_method"],
                    row["est_lat"],
                    row["est_lon"],
                )
            row.update(
                _err_fields(
                    row["est_method"],
                    row["est_lat"],
                    family,
                    interp_err,
                    native_radii.get(row["bssid"]),
                )
            )
            row["pqc"] = pqc_module.row_view(verdict(row["bssid"], r[15], r[16], r[17]))
            row["geo"] = geo.row_view(
                geo_verdict(row["bssid"], row["est_lat"], row["est_lon"], row["est_method"])
            )
            rows.append(row)
    # WR-04: the rule's own allowlist size travels with the page, so the browser's
    # pqc_safe empty-state sentence ("the allowlist is empty") is the server's fact.
    return {
        "rows": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "pqc_safe_allowlist_size": len(pqc_module.PQC_SAFE_AKMS),
    }


#: The ONE function scope in ``backend/`` sanctioned to read the ``probe`` table.
#:
#: Declared as a constant, and read by the confinement test, so the criterion has a
#: DECLARED SUBJECT rather than a function name written twice. A hardcoded name in
#: the test would silently stop matching after a rename and the census would go
#: green over an empty derivation -- which is why that test asserts its derived
#: reader set NON-EMPTY before it asserts confinement.
#:
#: **AMENDED BY PLAN 04-06 -- the redaction guarantee this accessor carries is
#: NARROWER than its docstring originally promised.** The amendment is repeated
#: here, and not only at the docstring, because a reader arriving through the
#: confinement census lands on this DECLARED SUBJECT first and may never read the
#: function. ``probes(..., by_client=True)`` returns an additional ``clients``
#: mapping keyed by client MAC, so the REDACTED form now names every probing
#: client MAC in the session -- 176 of them on this fixture. What remains redacted,
#: at the session level and at the per-client level alike, is the probed SSID TEXT:
#: that is what spec section 11's "probes redacted by default" guardrail protects,
#: because a probed name reveals what a device was LOOKING FOR -- a network it
#: previously joined. The MACs are not a new disclosure to this caller: D-69 already
#: ships them as API-07 response data, and the tally hangs off those same clients.
#: The counts-and-totals-only posture of ``cli.format_report`` and of every HTTP
#: error body is UNCHANGED. The original wording is preserved verbatim in ``probes``'
#: own docstring below, so the narrowing is visible rather than merely gone.
PROBE_READER_SCOPE = "probes"


def probes(db, session_id, redact_probes=True, by_client=False, con=None):
    """This session's probe tally -- REDACTED BY DEFAULT (D-57, spec section 11).

    **Redaction is the DEFAULT VALUE of the parameter, not a call the caller
    makes.** A Phase 04 or Phase 07 endpoint that never thinks about redaction gets
    redaction anyway; the probed names are reachable ONLY by passing
    ``redact_probes=False`` explicitly. Leaking requires explicitly asking to.

    **Who is allowed to pass ``redact_probes=False``, and why.** Spec section 8.2's
    operator opt-in, and nothing else: the single local operator, who drove the
    route, explicitly asking to see what the devices around them were looking for.
    There is no second user in v1 to shield the data from, and the default still
    points the other way anyway -- the cost of a forgotten call is a leak that
    nothing announces, and the cost of a forgotten opt-in is a visible blank.

    **The Phase 07 half of the folded todo REMAINS OPEN.** This closes the data-layer
    half only. ESSID-as-untrusted at the FRONTEND boundary, and the ``T-01-04 /
    AR-02`` probe-SSID redaction owed at the presentation layer, are still owed by
    Phase 07 and are NOT closed by this function.

    Returns ``probes`` (the row count), ``devices`` (how many distinct client MACs
    probed at all), ``redacted`` (which form this is, so a caller can never be
    confused about what it is holding) and ``essids``.

    ``essids`` is ``None`` when redacted, never ``[]``. An empty list is a positive
    claim that no device probed for anything; a withheld field must not read as a
    measured zero (D-55's principle, applied to a redaction rather than to an
    unknown).

    **``by_client=True`` adds a ``clients`` mapping**, from client MAC to a
    per-client tally of the same shape (``redacted`` / ``probes`` / ``essids``). It
    is built by GROUPING the rows this function already fetched -- there is no second
    ``.execute()`` and no second scope, because the confinement census
    (``PROBE_READER_SCOPE`` above) goes red for either. The redaction rule is
    inherited unchanged at the per-client level: ``essids`` is ``None`` when
    redacted, never ``[]``, and ``redacted`` states which form the caller received.
    Measured on this fixture: 176 probe rows over 176 distinct client MACs and 111
    distinct ESSIDs; 81 of those ESSIDs clear the >=8-character floor and the
    234,456-word dictionary filter removes zero of them, so on this capture the floor
    does all of the selection work.

    **AMENDED BY PLAN 04-06 -- THE REDACTION GUARANTEE BELOW WAS NARROWED.** The
    original wording is preserved verbatim, because a guarantee that is quietly
    deleted rather than amended leaves no evidence it was ever narrowed, and the next
    reader would trust the silence. This is the D-47 three-site record discipline:
    the same amendment lands on ``PROBE_READER_SCOPE``'s comment block above and on
    D-70 in ``04-CONTEXT.md``, in one commit, so no site is left claiming the old
    guarantee.

    *Original wording, no longer true of this function's return value:* "The redacted
    form names no capture identifier at all -- no ESSID and no MAC -- which is the
    posture the rest of this module already carries: every other function here
    returns counts, timings and percentages, and ``cli.py``'s ``format_report``
    records the same posture for the CLI ('prints no ESSID, MAC or coordinate --
    counts and totals only')."

    *What is true now.* Under ``by_client=True`` the redacted form DOES name client
    MACs -- ``clients`` is keyed by them, so every probing device in the session is
    enumerated. What stays redacted, at both levels, is the probed SSID TEXT. That is
    the right line because spec section 11's guardrail is "probes redacted by
    default", which is about the probed NAMES: a probed name reveals what a device
    was LOOKING FOR, a network it previously joined. A client MAC is not a new
    disclosure to an API-07 caller, which already receives client MACs as response
    data under D-69 with these tallies hanging off them.

    *The cost the original wording protected against, stated plainly.* A probe tally
    that named MACs would let a reader of a REPORT reconstruct who was present, which
    is exactly why ``cli.format_report`` carries its counts-and-totals-only posture
    and why ``AmbiguousEstimateError`` keeps every identifier off the HTTP error
    body. **That posture is UNCHANGED for the CLI and for every error body.** Only
    ``probes()``'s own return value is amended, and only under ``by_client=True``.

    The unredacted form returns ``{"mac": ..., "essid": ...}`` rows, ordered so two
    calls agree. Those strings are JSON-encodable DATA and nothing else (D-58); see
    the module docstring for the sinks they never reach.

    **``con`` lets a caller that ALREADY HOLDS a connection lend it, and that
    parameter is review finding WR-03.** ``network_detail`` calls this function once
    per observation from INSIDE its own ``with _open(db)``, so before this parameter
    existed a two-observation BSSID opened THREE connections -- measured. That is the
    second connection path ``err_for_estimate``'s docstring says must not exist
    (``T-04-09``), and ``get_session_networks``' docstring repeats the rule. It also
    tore the snapshot: the ``ap_session`` and ``client_session`` rows came from one
    connection and the probe rows from another opened and closed later, so a
    concurrent ingest could be observed half-applied inside ONE response.

    The shape is deliberately the one ``err_for_estimate`` already uses -- take the
    open connection -- except that here the path-taking form is KEPT, because three
    callers outside this module pass a path and the default must stay the safe one.
    ``db`` is ignored when ``con`` is given; the two are never both used.

    A nested ``_probes_on(con, ...)`` helper was the review's suggested shape and is
    deliberately NOT used: the probe-reader confinement census keys on the ENCLOSING
    FUNCTION SCOPE of the SQL literal (``PROBE_READER_SCOPE``), so moving the
    statement into an inner function would move the sanctioned scope's name and the
    census would go red on a change that confined nothing differently. One literal,
    one ``.execute``, one scope -- unchanged.
    """
    with contextlib.nullcontext(con) if con is not None else _open(db) as reader:
        rows = reader.execute(
            "SELECT mac, essid FROM probe WHERE session_id = ? ORDER BY mac, essid",
            (session_id,),
        ).fetchall()
    tally = {
        "redacted": bool(redact_probes),
        "probes": len(rows),
        "devices": len({mac for mac, _ in rows}),
        "essids": None,
    }
    if not redact_probes:
        tally = {
            **tally,
            "essids": [{"mac": mac, "essid": essid} for mac, essid in rows],
        }
    if not by_client:
        return tally
    grouped = {}
    for mac, essid in rows:
        grouped.setdefault(mac, []).append(essid)
    clients = {
        mac: {
            "redacted": bool(redact_probes),
            "probes": len(essids),
            "essids": (
                None
                if redact_probes
                else [{"mac": mac, "essid": essid} for essid in essids]
            ),
        }
        for mac, essids in grouped.items()
    }
    return {**tally, "clients": clients}


class AmbiguousEstimateError(CliError):
    """The error-radius candidate set for one AP was ambiguous or empty (D-78).

    **Subclassing ``cli.CliError`` is the whole delivery mechanism, not a
    convenience.** ``backend/app.py`` registers ``structural_failure_handler``
    against ``cli.CliError`` BY TYPE, so this subclass reaches the existing 500
    path with no new handler and no new error-body shape. D-54: a structural
    database failure is the SERVER's problem, not the caller's -- there is nothing
    wrong with the request, and a 4xx would tell the operator to fix something they
    did not break.

    It is emphatically NOT achieved by relating ``prowl_guards.GuardError`` and
    ``cli.CliError`` by inheritance. Their non-inheritance is what makes the
    400/500 split a type distinction rather than a judgement call, and
    ``structural_failure_handler``'s own docstring records that.

    **The message names the CONDITION and the COUNT, and nothing else.**
    ``backend/app.py``'s ``_error_body`` interpolates ``str(exc)`` verbatim into the
    HTTP response body, and this module's posture -- shared with ``cli.py``'s
    ``format_report`` -- is that no capture identifier appears in one: counts,
    timings and percentages only. So the BSSID, the session id and the
    ``est_method`` are carried as ATTRIBUTES, for a log or a debugger, and never
    reach the text. A coordinate never appears at all, in either place.
    """

    def __init__(self, bssid, session_id, est_method, candidates):
        self.bssid = bssid
        self.session_id = session_id
        self.est_method = est_method
        self.candidates = candidates
        super().__init__(
            "the error-radius candidate set for one access point held"
            f" {candidates} distinct values where exactly 1 is required"
        )


def err_for_estimate(con, session_id, bssid, est_method, est_lat, est_lon):
    """The error radius of the sighting that actually placed this AP, or ``None``.

    Takes an OPEN connection rather than a database path: every caller already
    holds one inside a ``with _open(db)``, and a second connection here would be a
    second connection path (``T-04-09``).

    **D-61: a track-placed AP reports ``None``, and no query is issued at all.**
    That is the whole answer for most of a drive's positioned APs plus
    all of its unpositioned ones, and it is TRUE BY CONSTRUCTION rather than by luck:
    ``engine/interpolate.py:50`` writes ``pos_err_m = max(15, chord/2)`` ONLY on the
    interp upgrade path, so every one of the track sightings carries NULL
    (measured, 0 exceptions). Returning early is therefore not an optimisation --
    it is what makes it impossible for a track-placed AP to be handed an interp
    sighting's radius. A nominal GPS floor, or anything derived from ``pos_dt_s``,
    would report a number the validated engine never computed.

    **XCK-03 (plan 26-06, supersedes D-571): a native position has a derived radius.** A
    ``native_peak`` AP returns ``crosscheck.native_radius`` of its stored cross-check row
    (tested: max(1, own residual); untested: max(1, session AP p95) or the 1 m floor; no
    route: the floor), read by primary key through ``_native_radius_state``. A database
    with no side tables returns ``None`` (the row then serves ``unknown`` /
    ``not_cross_checked``); the read path creates nothing. D-61 above is unchanged for
    ``strongest_sighting``.

    **D-59/D-77: the derivation selects a VALUE, never a ROW.** For an interp-placed
    AP the candidate set is the ``interp`` sightings of THIS AP, in THIS session, at
    EXACTLY the coordinates the engine copied into ``ap_session``; the answer is the
    DISTINCT ``pos_err_m`` over that set. ``ROW_NUMBER()`` is never executed, so the
    engine's ranked CTE (``engine/interpolate.py:62-73``) -- which orders by
    ``(pos_source='track') DESC, power DESC`` with NO tie-break, and over which 412
    APs have tied top-rank sightings -- can never influence the answer. A derivation
    that re-runs that CTE can select a different row than the engine's own ``UPDATE``
    did, and then report a radius from a sighting that is not where the AP was
    placed. That is exactly what D-59's second hard constraint forbids. A set has no
    ordering, so there is nothing left for SQLite to choose.

    **The candidate set is many-rows-but-one-value.** Measured on ref-drive: 116 sighting
    rows across 53 APs, with 0 APs seeing more than one distinct ``pos_err_m``. So it
    is NOT row-unique and IS value-unique. That is a property of ONE DRIVE and not a
    proof, which is why ``> 1`` is DETECTED and refused rather than resolved by a
    max, a mean or a first row -- any of which would silently misattribute on the
    first capture that breaks the property.

    **Why the 0-arm raises rather than returning ``None``.** ``None`` is D-61's
    signal that the AP was placed from the trusted track and the engine measured no
    radius. Returning it here would render an interp-placed AP whose radius could
    not be recovered IDENTICALLY to a confidently track-placed one -- the map
    quietly claiming precision it does not have, invisible in precisely the case
    where it matters. This is the highest-value arm: it is what goes red if anyone
    rounds ``est_lat``, changes the join, or adds a ``sighting`` write path.
    Coordinate equality on REAL doubles is exact here ONLY because ``est_lat`` and
    ``est_lon`` are bit-for-bit COPIES written by a correlated subquery with no
    arithmetic applied (``engine/interpolate.py:68-69``, ``engine/ingest.py:225-226``).

    All five values are BOUND parameters and the statement is one inline literal
    (``T-03-40``, and the write census in ``tests/test_backend_queries.py``).
    """
    if est_method == "strongest_sighting":
        # D-61: a track-placed AP has no radius, and no query is issued.
        return None
    if est_method == "native_peak":
        # XCK-03 (plan 26-06, supersedes D-571): the radius derived from the cross-check.
        return _native_radius_state(con, session_id, bssid)["err_m"]
    if est_method != "strongest_interp":
        return None
    values = [
        r[0]
        for r in con.execute(
            # `session_id` is LOAD-BEARING and its removal is a real mutation.
            #
            # AMENDED by plan 04-07, which MEASURED the second sentence false.
            # Original wording, preserved so the correction is visible: "research
            # measured that dropping it over the BYTE-DUPLICATE two-session
            # database returns 106 rows with 0 ambiguity -- indistinguishable
            # from the correct form, because both sessions carry identical radii.
            # `build_perturbed_two_session_db` (04-01) is what makes the mutation
            # catchable; the ref-drive rows cannot."
            #
            # The first half holds. The claim about the PERTURBED database does
            # not: 52 of its 53 doubly-interpolated BSSIDs carry unequal radii,
            # but 0 of those 52 sit at the same estimate COORDINATE in both
            # sessions, so for all 106 observations the unscoped query STILL
            # returns one distinct value and the mutation survives it too --
            # applied, and the whole suite stayed green. The `lat`/`lon`
            # predicates below silently do the scoping, because widening a GPS
            # gap moves the interpolated POSITION as well as the chord.
            # Catching it needs the same coordinate with a different radius,
            # which no real re-drive produces; `build_cross_session_radius_db`
            # (04-07) is hand-built for it and is the ONLY thing measured to go
            # red here.
            # D-479: unary + keeps the session predicate but stops SQLite planning on
            # sighting_session_t (a whole-session scan per lookup); the plan is pinned
            # by test_err_lookup_plan_uses_the_mac_index.
            "SELECT DISTINCT pos_err_m FROM sighting"
            " WHERE +session_id = ? AND mac = ? AND kind = 'ap'"
            " AND pos_source = 'interp' AND lat = ? AND lon = ?"
            " AND pos_err_m IS NOT NULL",
            (session_id, bssid, est_lat, est_lon),
        )
    ]
    if len(values) == 1:
        return values[0]
    raise AmbiguousEstimateError(bssid, session_id, est_method, len(values))


def track_segments(db, session_id):
    """This session's GPS track as segments, each a list of ``[lon, lat]`` pairs.

    **The track SPLITS at every gap, and refusing to draw across one is the whole
    point of this function (D-73).** A single LineString over all of a drive's
    fixes draws a straight line across every interval where no fix exists, and that
    line reads to the operator as "the drive went this way". It is the core value --
    the map must not assert a position that was never measured -- applied to the
    track rather than to the markers. ref-drive has 7 such gaps and the engine's
    interpolation safety gate REFUSED 3 of them (one too long, two too twisty)
    precisely because the path between could not be trusted, so a solid line through
    those would assert exactly what the validated gate declined to assert.

    **The split is at ALL 7 gaps, yielding 8 segments -- not only at the 3 the gate
    refused.** The track depicts where GPS fixes actually EXIST; interpolation
    positions SIGHTINGS, it does not manufacture track fixes. Drawing through a
    gate-APPROVED gap would still assert a driven path that was never measured, and
    the operator reading the map cannot see which gaps the gate liked. This is cheap
    to reverse if the 8-segment render proves visually noisy: it is one comparison.

    The threshold is ``GPS_GAP_S``, REUSED rather than re-declared. A second gap
    threshold here would make the map and the session card disagree about the same
    drive, which is ``T-03-39``; see that constant's note for its provenance as a
    deliberate duplicate of ``engine/interpolate.py``'s bare literal, and
    ``gps_gap_count`` for why the comparison is ``>`` and not ``>=`` (one ref-drive
    interval is exactly at the threshold, so the distinction moves the figure).

    **Segments of fewer than two positions are DROPPED**, because RFC 7946 section
    3.1.4 requires a LineString to have two or more positions, and a single fix
    bracketed by two gaps would otherwise emit an invalid one-position LineString
    that a strict consumer may reject outright. Measured on ref-drive: 0 singletons --
    that is fixture luck and not a guarantee, and the filter is required regardless.

    Coordinates come back LONGITUDE FIRST, in RFC 7946's order (section 3.1.1), and
    at FULL PRECISION: nothing here rounds (D-74).
    """
    with _open(db) as con:
        fixes = con.execute(
            "SELECT t_utc, lat, lon FROM gps_fix WHERE session_id = ? ORDER BY t_utc",
            (session_id,),
        ).fetchall()

    segments = []
    current = []
    previous_t = None
    for t_utc, lat, lon in fixes:
        if previous_t is not None and t_utc - previous_t > GPS_GAP_S:
            segments.append(current)
            current = []
        current.append([lon, lat])
        previous_t = t_utc
    if current:
        segments.append(current)
    return [segment for segment in segments if len(segment) >= 2]


def map_features(db, session_id):
    """API-08's map payload: the positioned APs and the three unplaced counts.

    Returns ``{"aps": [...], "unlocated_sightings": int, "unpositioned_aps": int,
    "ambiguous_aps": int, "placeholder_aps": int}``. ``placeholder_aps`` (AMENDED BY
    PHASE 13, D-339) is the fourth partition term: ``len(aps) + ambiguous_aps +
    unpositioned_aps + placeholder_aps`` is the session's ``ap_session`` count.
    The route assembles the GeoJSON; this function only reads (the phase's
    responsibility map -- the map response is deliberately not a Pydantic model).

    **Every AP coordinate comes from ``ap_session.est_lat`` / ``est_lon`` and from
    nowhere else (D-75, criterion 4).** Those are the engine's estimates, derived
    from the TRUSTED GPS track. ``sighting.airodump_gps_lag_s`` is marked
    DIAGNOSTIC ONLY by spec section 5 and is not selected here, or anywhere else
    under ``backend/`` -- a recursive grep asserts that, because "a position that
    did not come from the track" is the one failure this whole project exists to
    prevent. D-79 makes the same claim POSITIVELY and countably, in the test layer:
    every track-placed AP sits at an EXACT ``gps_fix`` coordinate of its own
    session, and every interp-placed one sits at none.

    **NO coordinate is rounded, in SQL or in Python, and the reason is not
    aesthetic (D-74, and the radius derivation's own note).** ``err_for_estimate``
    recovers an interpolated AP's radius by matching ``est_lat`` / ``est_lon``
    against ``sighting.lat`` / ``lon`` for exact equality, which holds only because
    those values are bit-for-bit COPIES with no arithmetic applied. Round them and
    every interpolated AP loses its radius -- silently, since the 0-candidate arm
    raises but a rounded coordinate matches nothing at all. Rounding buys nothing
    anyway: measured, the full payload is about 1297 KiB, rounding to 5 decimal
    places saves 4.9%, and gzip reaches about 132 KiB.

    **ONE degenerate AP is counted, not placed (D-219, resolving WR-05 for the
    map).** ``err_for_estimate`` refuses (``AmbiguousEstimateError``, D-78) when an
    AP's error-radius candidate set is ambiguous (more than one radius) or empty (an
    orphan), and this function catches that class PER AP: the AP is left out of the
    features and counted in ``ambiguous_aps``. No radius is ever guessed. The track
    and both unlocated counts are always served. The posture page (D-200) follows the
    same rule; the network table still refuses wholesale. Only that one class is
    caught, so every other exception still reaches ``structural_failure_handler``.

    **The two unlocated figures are counted SEPARATELY and never merged (D-56,
    D-62, D-72).** They are different scopes: ``unlocated_sightings`` counts
    SIGHTINGS the engine could not place at all, while ``unpositioned_aps``
    counts NETWORKS with no position estimate. Neither is computable from the
    other, and reporting only one would merge or discard a scope. The second is the
    figure a map viewer actually asks for -- how many networks are missing from
    what I am looking at.

    **``unpositioned_aps`` is the EXACT COMPLEMENT of the feature filter, and the
    two predicates are written to be read against each other (review finding
    CR-02).** The filter emits a feature when ``est_lat IS NOT NULL AND est_lon IS
    NOT NULL``; the counter counts a network when ``est_lat IS NULL OR est_lon IS
    NULL``. De Morgan, so the two partition ``ap_session`` for the session and
    ``len(aps) + ambiguous_aps + unpositioned_aps`` is the session's AP count, always.
    The ambiguous APs are a SUBSET of the feature filter's rows that the loop removes,
    so they leave the features side and never the counter, and the filter and counter
    predicates stay exact complements. The counter
    used to read ``est_lat IS NULL`` alone, which is NOT the complement: a row with
    a latitude and no longitude was excluded from the features AND from the count,
    so it ceased to exist in the payload with no figure to say so. Measured on a
    hand-built four-AP session covering every coordinate-nullity combination:
    4 rows, 1 feature and 2 counted -- sum 3 -- before; 1 feature and 3 counted --
    sum 4 -- after. That is the one
    thing this endpoint exists to make impossible -- the early README put it as "a
    partial map is a map that omits things, and an operator cannot see what is
    missing from it" (docs/api.md#get-sessionsidmap documents the counts). Today's engine writes both coordinates from one correlated
    subquery and never produces the state; the defect was in the guard, not the
    data, and the guard is cheap to make total.

    The feature order is ``ORDER BY a.bssid``, so two calls over one database
    produce byte-identical payloads and a diff of two responses means something.

    Each row's ``err_m`` is derived by ``err_for_estimate`` on the SAME connection
    this function already holds -- never a second connection (``T-04-09``) -- and
    is ``None`` for every track-placed AP by D-61.

    AMENDED BY PLAN 26-07 (XCK-03, XCK-04): an interpolated row's ``err_m`` is still
    ``err_for_estimate``; a native row reads the ONE per-session ``_native_radius_map``
    prefetch (no per-AP read). Every row also carries ``err_basis`` / ``crosscheck_reason`` /
    ``radius_source_m`` (``_err_fields``). The result adds ``position_check_state``,
    ``position_outlier_count`` and ``position_outliers``: the drawn APs whose tested
    residual exceeds ``crosscheck.OUTLIER_M``, from ONE literal bound SELECT.

    AMENDED BY PHASE 13 (D-337/D-338): the null-BSSID pseudo-AP and the broadcast BSSID are excluded here.
    """
    with _open(db) as con:
        rows = con.execute(
            "SELECT a.bssid, a.est_lat, a.est_lon, a.est_method, a.security_class,"
            " a.band, a.best_power, a.essid, a.hidden, a.is_self,"
            " p.manufacturer, p.locally_admin"
            " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
            " WHERE a.session_id = ? AND a.est_lat IS NOT NULL"
            " AND a.est_lon IS NOT NULL"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
            " ORDER BY a.bssid",
            (session_id,),
        ).fetchall()

        fields = _collector_fields_for(con, session_id)
        family = _session_families(con).get(session_id)
        # XCK-03 (plan 26-07): ONE radius prefetch per request, never a per-AP read.
        native_radii = _native_radius_map(con, session_id) if family == "kismet" else {}
        aps = []
        ambiguous_aps = 0
        for (
            bssid,
            est_lat,
            est_lon,
            est_method,
            security_class,
            band,
            best_power,
            essid,
            hidden,
            is_self,
            manufacturer,
            locally_admin,
        ) in rows:
            interp_err = None
            if est_method != "native_peak":
                try:
                    interp_err = err_for_estimate(
                        con, session_id, bssid, est_method, est_lat, est_lon
                    )
                except AmbiguousEstimateError:
                    # D-219: not placed, counted, and never a guessed radius.
                    ambiguous_aps += 1
                    continue
            basis = _err_fields(
                est_method,
                est_lat,
                family,
                interp_err,
                native_radii.get(bssid) if est_method == "native_peak" else None,
            )
            aps.append(
                {
                    "bssid": bssid,
                    "est_lat": est_lat,
                    "est_lon": est_lon,
                    "est_method": est_method,
                    "security_class": security_class,
                    "band": band,
                    "best_power": best_power,
                    "essid": essid,
                    "hidden": bool(hidden),
                    "is_self": bool(is_self),
                    "vendor": manufacturer,
                    "locally_admin": bool(locally_admin),
                    "err_m": basis["err_m"],
                    "err_basis": basis["err_basis"],
                    "crosscheck_reason": basis["crosscheck_reason"],
                    "radius_source_m": basis["radius_source_m"],
                    "pmf": fields.pmf(bssid),
                    "mobile": fields.mobile(bssid),
                    "span_m": fields.span(bssid),
                }
            )

        # XCK-04 (plan 26-07): the route map's outlier connectors. The state is the session
        # card's own; only a `value` state has residuals to draw. An outlier is a DRAWN AP
        # (placeholders and ambiguous APs are not in `aps`) whose check was tested and whose
        # residual exceeds OUTLIER_M. No MAC leaves this function in the outlier entries.
        check_block = _position_check_block(con, session_id)
        check_state = {"state": check_block["state"], "reason": check_block["reason"]}
        outliers = []
        if check_block["state"] == "value" and _table_sql(con, "position_check") is not None:
            drawn = {a["bssid"]: a for a in aps}
            for mac, residual_m, track_lat, track_lon in con.execute(
                "SELECT mac, residual_m, track_lat, track_lon FROM position_check"
                " WHERE session_id = ? AND subject_kind = 'ap' AND status = 'tested'"
                " AND residual_m > ? ORDER BY mac",
                (session_id, crosscheck.OUTLIER_M),
            ):
                ap = drawn.get(mac)
                if ap is None or track_lat is None or track_lon is None:
                    continue
                outliers.append(
                    {
                        "from": [ap["est_lon"], ap["est_lat"]],
                        "to": [track_lon, track_lat],
                        "residual_m": residual_m,
                    }
                )

        unlocated_sightings = con.execute(
            "SELECT count(*) FROM sighting"
            " WHERE session_id = ? AND pos_source = 'none'",
            (session_id,),
        ).fetchone()[0]

        unpositioned_aps = con.execute(
            "SELECT count(*) FROM ap_session a"
            " WHERE a.session_id = ? AND (a.est_lat IS NULL OR a.est_lon IS NULL)"
            " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]

        # AMENDED BY PHASE 13 (D-339): the omitted pseudo-APs are counted so the
        # partition still sums to ap_session (D-56).
        placeholder_aps = con.execute(
            "SELECT count(*) FROM ap_session a WHERE a.session_id = ?"
            " AND a.bssid IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
            (session_id,),
        ).fetchone()[0]

    return {
        "aps": aps,
        "unlocated_sightings": unlocated_sightings,
        "unpositioned_aps": unpositioned_aps,
        "ambiguous_aps": ambiguous_aps,
        "placeholder_aps": placeholder_aps,
        "position_check_state": check_state,
        "position_outlier_count": len(outliers) if check_state["state"] == "value" else None,
        "position_outliers": outliers,
    }


def native_bounds(db, session_id):
    """This session's Kismet-native sighting bounding box, or ``None`` (D-591).

    Read off the ``sighting`` rows with ``pos_source = 'native'`` (Kismet's own located
    fixes) by SQL aggregates on named columns. It deliberately does NOT read the
    ``ap_session`` peak positions: those are the points the map guard tests, and a box
    built from them would pass any swapped point, making the guard vacuous.
    """
    with _open(db) as con:
        row = con.execute(
            "SELECT min(lat), max(lat), min(lon), max(lon) FROM sighting"
            " WHERE session_id = ? AND pos_source = 'native'"
            " AND lat IS NOT NULL AND lon IS NOT NULL",
            (session_id,),
        ).fetchone()
    if row is None or row[0] is None:
        return None
    return {
        "min_lat": row[0],
        "max_lat": row[1],
        "min_lon": row[2],
        "max_lon": row[3],
    }


def track_bounds(db, session_id):
    """This session's GPS-fix bounding box, or ``None`` when it has no fixes.

    Returns ``{"min_lat", "max_lat", "min_lon", "max_lon"}`` read straight off the
    named ``gps_fix`` columns by SQL aggregates.

    **This exists to catch a transposed coordinate pair, and the plain RFC 7946
    range check cannot (D-81).** Reversing ``[longitude, latitude]`` is SILENT: no
    error, no exception, every AP simply lands in the wrong place, which is the
    precise failure the project's core value names. Measured on this drive: every
    latitude and every longitude it recorded lies inside the ``-90..90`` band the
    two coordinate domains share, so a transposed pair is STILL a valid position --
    none of its AP points are caught by asserting ``-180 <= lon <= 180`` and
    ``-90 <= lat <= 90``, because both transposed values sit comfortably inside
    those ranges. That is a property of the drive, stated as a property: the domain
    arm is blind to a transposition whenever the two values share a range, and it
    would only see one on a drive that ranged beyond +/-90 of longitude. All of them
    are caught by asserting the pair lies inside this box.

    The box is derived here, from COLUMNS ADDRESSED BY NAME, so it is a mechanism
    independent of the positional array-slot assembly it is used to check. An
    expectation computed by the same mechanism as the thing under test proves
    nothing.

    Every AP position is inside this box BY CONSTRUCTION, not by luck: an estimate
    is either the coordinate of a sighting the engine took from a track fix, or an
    interpolated point BETWEEN two fixes. Measured on ref-drive: none outside.
    A session with no fixes at all has no box, and ``None`` says so rather than a
    zero-width one at the origin, which would refuse every real position (D-55).
    """
    with _open(db) as con:
        row = con.execute(
            "SELECT min(lat), max(lat), min(lon), max(lon) FROM gps_fix"
            " WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    if row is None or row[0] is None:
        return None
    return {
        "min_lat": row[0],
        "max_lat": row[1],
        "min_lon": row[2],
        "max_lon": row[3],
    }
