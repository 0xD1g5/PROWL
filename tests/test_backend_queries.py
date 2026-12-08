"""The API-04 card metrics, pinned at their measured ref-drive values.

This module inherits ``tests/real/test_ref_drive_regression.py``'s contract verbatim, and it
is restated here rather than referenced because it is the reason every number below
is written as an exact equality:

    These numbers are the validated baseline. If one of these tests fails, a
    positioning regression has been introduced. The number in the test is the
    ground truth and the code is what changed. Investigate the change; never "fix"
    the failure by editing the expected value.

One test per metric, so a failure names the metric. Percentages are compared at the
one decimal place the engine rounds to, with no tolerance band (the ENG-06
precedent); the distance is compared at one decimal for the same reason, and a
derivation landing a different value is a real disagreement between the card and
the engine about the same capture, which is the thing the core value forbids.

**Scope.** Every figure asserted here is SESSION-scoped (D-56). The ``ref_drive``
fixture is a single-session database, which is exactly what makes these counts a
gate: ``interpolate_positions`` is DB-wide, and on a two-session database its
totals would legitimately move while the session's own figures did not.

**No capture value is named.** These are counts, a duration, an aggregate distance,
a timestamp and a collector version string -- none of them identifies a network, a
device or a place.
"""

import ast
import inspect
import pathlib
import re
import sqlite3

import codescan
import pytest
from conftest import (
    AMBIGUOUS_ERR_M,
    _blank_database,
    _insert_ap,
    _seed_session_and_run,
    beacon_frame,
    build_cased_ssid_db,
    build_cross_session_radius_db,
    build_degenerate_estimate_db,
    build_session_folder_without_meta,
    build_session_folder_without_track,
    build_synthetic_folder,
)
from test_beacon_store import BASE, T0, TZ, US, build_session, synthetic_bssid

import cli
import engine
import prowl_beacons
from backend import app as backend_app
from backend import posture, pqc, queries

# --- the measured ref-drive baseline (03-RESEARCH.md, the API-04 card table) -----

RESTARTS = 0
COLLECTOR = "wardrive-startup v2.1"


INTEGRITY_TALLY = {"verified": 7, "not_listed": 1}
BADGE = (7, 7)
SOURCE_FILES = 8

SCHEMA = pathlib.Path(engine.__file__).parent / "schema.sql"


# --- the 13 card metrics ------------------------------------------------------


def test_gap_threshold_is_pinned_in_both_directions(tmp_path):
    """The ref-drive equality cannot see an UPWARD drift of the threshold; this can.

    **This test exists because a mutation falsified the plan's prediction.**
    Changing ``GPS_GAP_S`` from 3 to 4 left ``test_gps_gaps_equal_the_engines_own_count``
    GREEN. Measured cause: of ref-drive's intervals, all but 19 are exactly 1.0 s, five
    are 2.0, one is exactly 3.0, and the seven above three are 5, 6, 32, 47, 57, 103
    and 121 s. Nothing falls in ``(3, 4]``, so the real capture cannot distinguish
    ``> 3`` from ``> 4`` and the equality was blind to half the threshold's
    neighbourhood.

    A three-interval track closes it. Deltas 1.0 / 3.0 / 3.5 make exactly one gap:

    * 3.0 is NOT a gap -- ``engine/interpolate.py:34`` skips ``g <= 3`` -- so a
      ``>=`` mis-transcription counts 2.
    * 3.5 IS a gap, so a threshold raised to 4 counts 0.

    Only ``> 3`` yields 1, which is what makes this an exact pin rather than a
    one-sided one. It is a synthetic track by necessity: the real fixture does not
    contain the interval that separates the two answers.
    """
    db = pathlib.Path(tmp_path) / "gaps.db"
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA.read_text())
        con.execute(
            "INSERT INTO session (session_key, name, has_track, ingested_utc)"
            " VALUES (?, ?, 1, ?)",
            ("gap-probe", "gap-probe", "2026-01-01T00:00:00Z"),
        )
        # lat/lon are NOT NULL in the schema and are irrelevant to a time-delta
        # count; the null island keeps every capture coordinate out of this file.
        con.executemany(
            "INSERT INTO gps_fix (session_id, t_utc, lat, lon) VALUES (1, ?, 0.0, 0.0)",
            [(0.0,), (1.0,), (4.0,), (7.5,)],
        )
        con.commit()
    finally:
        con.close()
    assert queries.gps_gap_count(db, 1) == 1


# --- unknown is null, and a fresh database is empty ---------------------------


def _null_metadata_db(tmp_path):
    """A hand-built database holding one session with no ``.meta``-derived fields.

    A legacy folder with no ``.meta`` makes ``session_key_for`` fall through to
    returning ``name`` and leaves ``start_utc``, ``end_utc``, ``collector`` and
    ``tz_offset_min`` all NULL. The schema is applied from ``engine/schema.sql``,
    the definition of record, never from a second schema authority.
    """
    db = pathlib.Path(tmp_path) / "legacy.db"
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA.read_text())
        con.execute(
            "INSERT INTO session (session_key, name, has_track, ingested_utc)"
            " VALUES (?, ?, 0, ?)",
            ("legacy-run", "legacy-run", "2026-01-01T00:00:00Z"),
        )
        con.commit()
    finally:
        con.close()
    return db


def test_null_metadata_yields_null_duration_and_null_local_start(tmp_path):
    """Unknown is ``null``, never ``0`` and never UTC relabelled as local."""
    db = _null_metadata_db(tmp_path)
    card = queries.session_card(db, queries.list_sessions(db)[0]["id"])
    assert card["duration_s"] is None
    assert card["local_start"] is None
    # Stated explicitly: a `0` duration is a positive claim that the drive took no
    # time, which is the map lying about what it knows.
    assert card["duration_s"] != 0
    assert card["local_start"] != 0


# --- V-12: an absent restart count vs a measured zero (D-19) ------------------

#: The restart count planted into the second arm's ``.meta``. Deliberately not
#: ``0``: the arm exists to prove the D-19 correction DISCRIMINATES, and a
#: planted zero is exactly the value an unconditional ``return None`` would also
#: have to be distinguished from.
DECLARED_RESTARTS = 3


def test_a_session_without_a_meta_reports_unknown_not_zero(tmp_path):
    """D-19: with no ``.meta`` ingested, ``airodump_restarts`` is ``None``, never ``0``.

    ``engine/ingest.py:109`` writes ``int(meta.get('airodump_restarts', 0) or 0)``,
    so a folder carrying no ``.meta`` is recorded with **zero** restarts -- a
    positive claim about a measurement that was never taken, and the exact failure
    D-09 and D-55 exist to forbid. D-37 freezes the engine, so the compensation
    belongs to ``queries.session_meta``. It cannot live in the renderer: the
    frontend never sees ``source_file`` and so cannot tell a declared zero from an
    absent one, which would leave the UI-SPEC's ``UnknownValue`` branch for
    ``Restarts`` unreachable dead code.

    Measured RED before the correction: ``airodump_restarts == 0``.
    """
    folder = build_session_folder_without_meta(tmp_path / "nometa")
    # Anti-vacuity, asserted at THIS call site and BEFORE the ingest. The builder
    # ships the same assertion; naming the specific member that must be absent
    # here too makes the row readable standalone, and without it the card
    # assertion below could be reporting unknown-vs-zero over a folder that still
    # had a manifest to read a restart count from.
    assert list(folder.glob("*.meta")) == [], (
        f"{folder} still holds a .meta, so the card assertion below would be made"
        " over a session whose restart count came from a manifest -- it would not"
        " be measuring D-19 at all"
    )

    db = str(tmp_path / "nometa.db")
    engine.ingest_session(db, str(folder), "nometa")
    card = queries.session_card(db, queries.list_sessions(db)[0]["id"])

    # ``is None``, never ``assert not ...``: falsiness passes against the very
    # ``0`` this row exists to forbid.
    assert card["airodump_restarts"] is None, (
        "a session ingested with NO .meta reported airodump_restarts="
        f"{card['airodump_restarts']!r}, asserting a restart count that was never"
        " recorded (D-19)"
    )


def test_a_session_whose_meta_declares_restarts_still_reports_the_integer(tmp_path):
    """The reverse arm: the D-19 correction must discriminate, not blanket-null.

    An unconditional ``return None`` for ``airodump_restarts`` would satisfy the
    row above while destroying every real restart count in the database. This arm
    is what makes that mutation visible: the same synthetic folder, its ``.meta``
    rewritten to declare a non-zero count, and the card must hand that integer
    back unchanged. (``test_airodump_restarts`` covers the harder neighbour -- a
    ``.meta`` that declares a genuine ``0`` -- on the ref-drive fixture.)
    """
    folder = build_synthetic_folder(tmp_path / "withmeta", name="withmeta")
    metas = sorted(folder.glob("*.meta"))
    assert len(metas) == 1, (
        f"expected exactly one .meta in {folder}, found {[m.name for m in metas]}:"
        " this arm's entire subject is a session that DOES carry one"
    )
    original = metas[0].read_text()
    planted = original.replace(
        "airodump_restarts=0", f"airodump_restarts={DECLARED_RESTARTS}"
    )
    assert planted != original, (
        f"no `airodump_restarts=` line was rewritten in {metas[0].name}, so this"
        " arm would assert against whatever count the fixture happened to carry"
        " rather than against one it planted"
    )
    metas[0].write_text(planted)

    db = str(tmp_path / "withmeta.db")
    engine.ingest_session(db, str(folder), "withmeta")
    card = queries.session_card(db, queries.list_sessions(db)[0]["id"])

    assert card["airodump_restarts"] == DECLARED_RESTARTS, (
        "a DECLARED restart count was not passed through:"
        f" {card['airodump_restarts']!r} != {DECLARED_RESTARTS}. The D-19"
        " correction must null only the absent case, never a measured one"
    )


def test_fresh_database_yields_an_empty_session_list(tmp_path):
    """Absence is an empty result, not an exception -- and no ``pytest.raises``.

    Two shapes: no file at all, and a file that exists but carries no ``session``
    table. Both are answered structurally via ``sqlite_master``, so a genuinely
    corrupt database still raises rather than being reported as empty.
    """
    missing = pathlib.Path(tmp_path) / "absent.db"
    assert queries.list_sessions(missing) == []
    assert queries.session_cards(missing) == []

    empty = pathlib.Path(tmp_path) / "empty.db"
    con = sqlite3.connect(empty)
    try:
        con.execute("CREATE TABLE unrelated (x INTEGER)")
        con.commit()
    finally:
        con.close()
    assert queries.list_sessions(empty) == []
    assert queries.session_cards(empty) == []
    assert queries.session_meta(empty, 1) is None
    assert queries.session_card(empty, 1) is None


# --- D-57 / D-58: probes are redacted by default, and an ESSID is only data ----

#: The minimum ESSID length the runtime selection will accept.
#:
#: MEASURED, not chosen: ``02-SECURITY.md`` records that a >=4-character floor
#: matched ordinary English words in 97 of 97 tracked files and was pure noise, so
#: the rule needs a >=8-character floor PLUS dictionary filtering PLUS a
#: whole-field comparison before the signal survives.
ESSID_FLOOR = 8

#: Where to look for a list of ordinary words, if this machine has one.
WORDLISTS = ("/usr/share/dict/words",)


def test_the_queries_module_has_no_glob_and_no_command_sink():
    """D-58's structural arm, in its OWN test (``T-03-15``).

    Separate from the behaviour tests on purpose: pytest halts at the first failing
    assertion, so a mutation that trips a redaction arm would never reach this one
    if they shared a test.

    The call set is asserted NON-EMPTY first. An AST census over a file that failed
    to parse, or over a renamed module, yields an empty set, and every "no sink
    appears in it" claim over an empty set passes measuring nothing.
    """
    calls = {c.name for c in codescan.scoped_calls("backend/queries.py")}
    assert calls, "no call was derived from backend/queries.py at all"

    sinks = sorted(
        name
        for name in calls
        if name.split(".")[-1]
        in {"run", "Popen", "system", "execv", "spawn", "run_path", "glob", "iglob"}
    )
    assert sinks == [], (
        f"backend/queries.py reaches a command sink or a glob at {sinks}: an ESSID"
        " is data and must never become an operand (D-58)"
    )


# --- D-57's structural half: the confinement census ---------------------------

#: The SQL read keywords that turn a `probe` literal into a READ of the table.
_SQL_READ_KEYWORDS = ("select", "join", "from")

_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

#: The one file whose `probe` literal is a DECLARATION, not a read, with its
#: binding reason. See `test_probe_readers_are_confined_to_the_accessor`.
DECLARED_NON_READER = "backend/models.py"


def _docstring_nodes(tree):
    """The ``id()`` of every docstring constant in ``tree``.

    Docstrings are excluded from the census because this phase's modules EXPLAIN
    the confinement in prose -- and a criterion failed by its own documentation is
    a false positive, which five of this phase's eight plans have now hit.
    """
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, *_SCOPE_NODES)) and node.body:
            first = node.body[0]
            if (
                ast.get_docstring(node, clean=False) is not None
                and isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
            ):
                found.add(id(first.value))
    return found


def _probe_census():
    """``(readers, scanned, declares_probe)`` over ``backend/``.

    ``readers`` is every ``(relative path, enclosing scope)`` carrying a
    NON-DOCSTRING string constant whose lowercased value holds BOTH the token
    ``probe`` and one of ``select`` / ``join`` / ``from`` -- that is, an SQL
    statement reading the ``probe`` table. ``scanned`` is every file the census
    actually opened, and ``declares_probe`` every file carrying a non-docstring
    ``probe`` literal of any kind. The last two exist so the declared non-reader's
    exemption can be asserted rather than assumed.

    The tree comes from ``codescan.source_files()``, which is anchored on the repo
    and enumerates ``backend/`` recursively, so a NEW module added by Phase 04 or
    Phase 07 is in this census the moment it lands -- no list to remember to update.
    """
    readers, scanned, declares = set(), set(), set()
    for path in codescan.source_files():
        rel = path.relative_to(codescan.REPO).as_posix()
        if not rel.startswith("backend/"):
            continue
        scanned.add(rel)
        tree = ast.parse(path.read_text())
        docstrings = _docstring_nodes(tree)

        def visit(node, scope, rel=rel, docstrings=docstrings):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                text = node.value.lower()
                if "probe" in text:
                    declares.add(rel)
                    if any(word in text for word in _SQL_READ_KEYWORDS):
                        readers.add((rel, scope))
            if isinstance(node, _SCOPE_NODES):
                for decorator in node.decorator_list:
                    visit(decorator, scope)
                for statement in node.body:
                    visit(statement, node.name)
                return
            for child in ast.iter_child_nodes(node):
                visit(child, scope)

        visit(tree, codescan.MODULE_SCOPE)
    return readers, scanned, declares


def test_probe_readers_are_confined_to_the_accessor():
    """A SECOND reader of ``probe`` anywhere in ``backend/`` FAILS the build (T-03-60).

    **This is D-57's structural half, and it is the half a docstring cannot do.**
    The default-parameter half makes a forgetful caller inherit redaction; this half
    makes a caller that bypasses the accessor entirely -- a Phase 04 function added
    to ``backend/queries.py``, or a new ``backend/query_networks.py`` writing
    ``SELECT essid FROM probe`` -- go red. Without it such a module leaks and every
    other criterion in this phase stays green, which is exactly what D-57's own text
    rejects: "a Phase 04 or Phase 07 endpoint that forgets the call leaks, *and
    nothing fails to say so*".

    The subject is read from ``queries.PROBE_READER_SCOPE`` rather than written here
    as a function name. A hardcoded name would silently stop matching after a rename
    and this test would go green over an empty derivation -- so the derived set is
    asserted NON-EMPTY first.

    **``backend/models.py`` is a DECLARED NON-READER, with its binding reason.** It
    carries ``__tablename__ = "probe"`` and an ``essid`` ``mapped_column`` (plan
    ``03-06``), which is a DDL/mapping DECLARATION: it names the table and its
    columns and issues no statement against them. The derivation rule tells the two
    apart WITHOUT an exception list -- a bare ``"probe"`` tablename literal carries
    no SQL read keyword -- and both halves of that distinction are asserted, because
    an exemption with no assertion behind it is how a residual becomes invisible
    (``03-16``'s rule). The second half is what an executor who silently narrowed
    this census to ``backend/queries.py`` could not produce.
    """
    readers, scanned, declares = _probe_census()

    assert scanned, "codescan.source_files() reported no file under backend/ at all"
    assert readers, (
        "no probe reader was derived at all, so the confinement claim below is"
        " vacuous: either the accessor's SQL changed shape or the census stopped"
        " seeing backend/"
    )

    assert readers == {("backend/queries.py", queries.PROBE_READER_SCOPE)}, (
        f"the probe table is read outside the one sanctioned accessor: {sorted(readers)}."
        " Route the read through backend.queries.probes, which redacts by default"
        " (D-57); do NOT add an exemption here"
    )

    # The declared non-reader, asserted in BOTH directions.
    assert DECLARED_NON_READER in scanned
    assert not [r for r in readers if r[0] == DECLARED_NON_READER]
    assert DECLARED_NON_READER in declares, (
        f"{DECLARED_NON_READER} carries no `probe` literal, so its absence from the"
        " reader set proves nothing -- the census may simply have been narrowed"
    )


# --- the write-path census: the enforced premise behind 260928-e4r's deletion --

#: SQL statement heads that WRITE. A literal beginning with one of these, anywhere
#: in `backend/queries.py`, fails the build.
SQL_WRITE_HEADS = (
    "insert",
    "update",
    "delete",
    "replace",
    "create",
    "drop",
    "alter",
)

#: SQL statement heads that READ. These are what the anti-vacuity arm counts, so a
#: derivation that stopped seeing the module cannot report "no writes".
SQL_READ_HEADS = ("select", "with", "pragma")

#: The methods that hand a string to a cursor. `exec_driver_sql` is included even
#: though no SQLAlchemy connection exists in this process any more (task
#: `260928-e4r` deleted the engine): the point of a census is to see a shape the
#: day it arrives, not the day someone remembers to extend the list.
SQL_EXECUTORS = ("execute", "executemany", "executescript", "exec_driver_sql")

#: Literal READ statements measured in `backend/queries.py` on this tree at task
#: `260928-e4r`: 12, at lines 132, 157, 175, 206, 209, 213, 216, 278, 312, 341,
#: 374, 470. It is asserted as a FLOOR with `>=`, for two reasons. Adding a READ is
#: ordinary Phase 04 work and must not require editing a test constant. And a floor
#: cannot be nudged DOWNWARD to turn a red arm green -- the failure mode
#: `codescan.count_code_occurrences` records for exact counts -- because lowering it
#: only weakens the arm that is already passing, never the write arm.
#:
#: RAISED to 32 by plan 07.1-09 (measured): the tree had grown to 28 literal reads
#: by Phase 07, and the uptime read path adds four, at lines 305
#: (``_has_beacon_tables``), 323 (``_session_beacons_parsed``), 354 (the
#: per-session sample SELECT) and 366 (the per-session OUI neighbour SELECT).
#:
#: RAISED to 39 by plan 07.2-04 (measured 2026-10-01): HEAD measured 36 before the
#: plan (the floor had trailed the tree), and the PQC read path adds three, at lines
#: 323 (``_has_beacon_ie_table``), 358 (``_beacon_ie_for``, this session's IE rows)
#: and 376 (``_beacon_ie_row``, one session and one BSSID).
#:
#: UNCHANGED by plan 07.2-07: the whole-session PQC filter and sort add no
#: statement. They widen the two existing ``networks_page`` literals (the guard in
#: both, two ``pqc_rank`` arms in the page ``ORDER BY``) and call two SQL functions
#: registered per request, so the floor stays 39.
#:
#: UNCHANGED as a floor by plan 07.3-04: ``_geo_classifier`` adds three literal reads
#: (this session's ``has_track``, its interp radii, and its kind='ap' sighted set), so
#: the tree grows past 39 and the floor, which may trail the tree, stays 39.
#:
#: UNCHANGED by plan 07.3-06: the whole-session State sort adds no statement. It
#: widens the page literal's ``ORDER BY`` (two ``geo_rank`` arms) and registers one
#: more SQL function per request, so the floor stays 39.
#:
#: RAISED to 50 by plan 07.4-02, the measured count. The tree stood at 44 at the plan's
#: base; ``pqc_posture`` adds five literal reads (the session-row guard, the AP SELECT,
#: the PMF projection of ``beacon_ie``, the ``handshake_count`` frame counts and the
#: truncated-cap count) and ``_has_handshake_table`` adds one ``sqlite_master`` check.
#:
#: RAISED to 54 by Phase 10.2 (plans 10.2-01 / 10.2-02: the report scope, posture and session-card
#: reads), measured 54 by plan 10.2-14. The floor may trail the tree;
#: it is raised here to the measured value and never lowered.
#:
#: RAISED to 62 by plan 17-04 (D-424): live_sessions_by_id; research had measured 61 against
#: the old floor 54.
#:
#: RAISED to 64 by plan 17-06 (D-423/D-424): session_labels and the has-table check.
#:
#: RAISED to 79 by plan 18-01 (D-424): compare_sessions, compare_presence, compare_fixes, compare_meta_files.
MEASURED_SELECT_STATEMENTS = (
    102  # plan 26-06: +2 native radius reads (position_check by PK, per-session map); was 100; plan 26-05: +1 position_check card read (tree measured 99 before; floor had trailed at 81)
)
#: RAISED to 81 by plan 21-05 (D-538): the session_setup has-table check and the guarded session_setup read.

_SQL_WRITE_RE = re.compile(rf"^\s*({'|'.join(SQL_WRITE_HEADS)})\b", re.IGNORECASE)
_SQL_READ_RE = re.compile(rf"^\s*({'|'.join(SQL_READ_HEADS)})\b", re.IGNORECASE)

#: Any statement head at all. Used to decide whether a `;`-separated fragment is a
#: SQL STATEMENT or just prose that happens to contain a semicolon.
_SQL_HEAD_RE = re.compile(
    rf"^\s*({'|'.join(SQL_WRITE_HEADS + SQL_READ_HEADS)})\b", re.IGNORECASE
)

#: A SECOND statement inside ONE literal. `sqlite3.Cursor.executescript` runs every
#: statement in the string it is given, so `"SELECT 1; DELETE FROM sighting"`
#: classifies as a READ under a first-token test and DELETES under execution. Phase
#: 04 review finding WR-02 measured exactly that: the census reported it as a read
#: AND counted it toward the anti-vacuity floor, so the evasion made the gate look
#: HEALTHIER than before.
_SQL_MULTI_RE = re.compile(r";\s*\S")

#: A pragma that ASSIGNS. `PRAGMA user_version = 2` writes; `PRAGMA table_info(ap)`
#: reads; both begin with the same token, which is why `pragma` cannot be a read
#: head on its own. The `[^;]*` keeps this arm inside the FIRST statement, so a
#: multi-statement literal is classified by the arm above rather than by a pragma
#: three statements along.
_PRAGMA_WRITE_RE = re.compile(r"^\s*pragma\b[^;]*=", re.IGNORECASE)


def _write_head(text):
    """The reason ``text`` is a WRITE, or ``None`` if it is not one.

    Three shapes, checked in order, each returning the label that appears in the
    census output so a failure message NAMES which evasion it caught:

    * a literal whose FIRST TOKEN is a write keyword -- the original arm;
    * ``PRAGMA <anything> = <anything>`` -- an assignment, which writes;
    * a literal holding MORE THAN ONE statement -- refused wholesale rather than
      classified, because ``executescript`` runs all of them and a census that
      reads only the first token is by construction blind to the rest.

    The multi-statement arm requires the fragments to BEGIN with statement heads,
    so a prose literal carrying a semicolon ("...one contract; not two") is not a
    write. Docstrings are excluded before this function is ever reached.
    """
    head = _SQL_WRITE_RE.match(text)
    if head is not None:
        return head.group(1).upper()
    if _PRAGMA_WRITE_RE.match(text) is not None:
        return "PRAGMA-ASSIGN"
    if _SQL_MULTI_RE.search(text) is not None:
        statements = [f for f in text.split(";") if _SQL_HEAD_RE.match(f)]
        if len(statements) > 1:
            return "MULTI-STATEMENT"
    return None


def _sql_census(tree):
    """``(writes, dynamic, selects)`` for one parsed module.

    * ``writes`` -- ``(lineno, REASON)`` for every NON-DOCSTRING ``str`` constant
      ``_write_head`` classifies as a write: one beginning with a write keyword, one
      assigning a ``PRAGMA``, or one holding more than one statement.
    * ``dynamic`` -- ``lineno`` for every call to one of ``SQL_EXECUTORS`` whose first
      positional argument is not a ``str`` constant. SQL assembled at runtime cannot
      be classified by the first two arms, so it is REFUSED rather than waved
      through: without this arm the write census is bypassed by one ``sql = ...``
      hoist.
    * ``selects`` -- ``lineno`` for every non-docstring ``str`` constant beginning
      with a read keyword AND not already reported as a write. This is the
      anti-vacuity quantity, and the exclusion is load-bearing: review finding WR-02
      measured ``"SELECT 1; DELETE FROM sighting"`` being counted toward this FLOOR
      while its ``DELETE`` went unreported, so the evasion did not merely slip past
      the gate -- it made the gate report itself as better covered.

    **Two shapes that reach a cursor as writes but are NOT write-headed, added by
    review finding WR-02.** ``PRAGMA user_version = 2`` begins with a token that is
    also a read head, and ``executescript("SELECT 1; DELETE FROM sighting")`` begins
    with a read head outright. Both were reported as READS by the first-token test,
    and this matters more here than it would elsewhere: the sibling test's own
    docstring records that task ``260928-e4r`` deleted ``backend/db.py``'s
    ``_set_sqlite_pragmas`` listener ON THE STRENGTH OF THIS CENSUS, so nothing under
    ``backend/`` issues ``PRAGMA foreign_keys=ON`` any more, and ``_open`` opens a
    normal read-WRITE connection. Either evasion would therefore have written, with
    foreign keys off, and the build would have stayed green. ``_write_head`` above
    carries all three arms.

    **Why the head is matched at the START of the literal and not searched for.**
    ``queries.py:238`` is ``utc.replace(tzinfo=...)`` -- a Python method call, not SQL
    ``REPLACE`` -- and ``queries.py`` returns a ``"replace"`` -flavoured nothing
    anywhere. A text scan for the word would false-positive on it; anchoring on the
    statement head cannot, because a SQL statement's keyword is its first token.

    **Why docstrings are excluded, via the existing ``_docstring_nodes``.** The write
    census's own failure message, and the module docstring this task adds to
    ``backend/db.py``, both SPELL the forbidden words. A census a mandated docstring
    invalidates is the self-invalidating gate ``tests/codescan.py`` was written
    against and that five of Phase 03's eight plans hit. Comments need no handling:
    ``ast`` cannot see one.
    """
    docstrings = _docstring_nodes(tree)
    writes, dynamic, selects = [], [], []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            head = _write_head(node.value)
            if head is not None:
                writes.append((node.lineno, head))
            elif _SQL_READ_RE.match(node.value) is not None:
                selects.append(node.lineno)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in SQL_EXECUTORS
        ):
            first = node.args[0] if node.args else None
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                dynamic.append(node.lineno)
    return sorted(writes), sorted(dynamic), sorted(selects)


#: The module the write census is FOR. A module-level constant so mutation A4 --
#: pointing the derivation elsewhere -- is a one-line edit whose effect is visible.
WRITE_CENSUS_SUBJECT = "backend/queries.py"

#: Read-only census subjects (D-259): repo-relative path -> MEASURED SELECT floor.
#: A module that must never write is declared here with a measured floor, in the
#: comment-ledger convention ("ADDED by plan NN, measured N at lines ..."). A backend
#: module absent from this table and from ``WRITE_CONFINED_CENSUS_SUBJECTS`` is
#: uncovered; plan 10.1-08 turns that rule into an enforced completeness test.
#:
#: ADDED by plan 10.1-01: backend/queries.py at ``MEASURED_SELECT_STATEMENTS`` (50),
#: the single-subject floor above, unchanged.
#:
#: ADDED by plan 10.1-08: backend/query.py, measured 5 at lines 819, 821, 888, 896, 909
#: (the session-key and session-id reads, the scope count, the filtered count and the
#: page SELECT inside ``_execute``). Its writes and dynamic lists are both empty.
#:
#: RAISED by Phase 10.2 (plan 10.2-01: the report-run row reader ``report_rows``), measured 6 by plan
#: 10.2-14; backend/queries.py is measured 54 (``MEASURED_SELECT_STATEMENTS`` above).
READ_ONLY_CENSUS_SUBJECTS: dict[str, int] = {
    "backend/queries.py": MEASURED_SELECT_STATEMENTS,
    # RAISED to 7 by plan 17-06 (D-423/D-424): the labelled page literal (LEFT JOIN session_label).
    "backend/query.py": 7,
}


def _census_of(subject):
    """``_sql_census`` of one repo-relative subject path."""
    return _sql_census(ast.parse((codescan.REPO / subject).read_text()))


def test_read_only_census_table_is_not_vacuous():
    """A parametrised test over an empty table would silently collect nothing."""
    assert "backend/queries.py" in READ_ONLY_CENSUS_SUBJECTS
    assert all(
        isinstance(floor, int) and floor > 0
        for floor in READ_ONLY_CENSUS_SUBJECTS.values()
    )


@pytest.mark.parametrize("subject", sorted(READ_ONLY_CENSUS_SUBJECTS))
def test_every_read_only_subject_issues_no_write_statement(subject):
    """Each declared read-only module reads only, with literal SQL (D-259).

    Anti-vacuity first, as in the single-subject test: a derivation that saw nothing
    would report no writes for a module that wrote on every line.
    """
    assert (codescan.REPO / subject).is_file(), f"{subject} is not a file"
    writes, dynamic, selects = _census_of(subject)
    floor = READ_ONLY_CENSUS_SUBJECTS[subject]
    assert len(selects) >= floor, (
        f"only {len(selects)} literal read statements were derived from {subject},"
        f" against a measured floor of {floor}: the census has stopped seeing its SQL"
    )
    assert dynamic == [], (
        f"SQL is built at runtime and handed to a cursor at {subject} lines"
        f" {dynamic}: refused rather than waved through (T-03-40)"
    )
    assert writes == [], (
        f"{subject} is read-only by premise but issues writes at {writes}"
    )


def test_the_queries_module_issues_no_write_statement():
    """``backend/queries.py`` READS. A write here fails the build (``260928-e4r``).

    **This is an enforced premise, not a style rule.** Task ``260928-e4r`` deleted
    ``backend/db.py``'s ``_set_sqlite_pragmas`` connect-event listener as dead code
    (RV-01: ``get_engine`` had zero callers, so the listener never fired for an
    application connection and 03-05's "``foreign_keys`` is ON for every pooled
    connection" must-have was vacuously true over an EMPTY set of pooled
    connections). That deletion is safe only while this module writes nothing,
    because nothing under ``backend/`` issues ``PRAGMA foreign_keys=ON`` any more.
    So the premise is asserted rather than commented: the day a write appears here,
    this goes red and the message names the obligation.

    **Why this test lives in ``test_backend_queries.py`` and not in
    ``test_backend_db.py``.** Its subject is ``backend/queries.py``'s SQL, and the
    ``_docstring_nodes`` helper its non-self-invalidation depends on is already in
    this file, next to the sibling ``probe`` confinement census that shares its
    shape. A second copy of that helper in another file is two definitions of "what
    counts as prose" that can disagree.

    The three arms are ordered deliberately and the anti-vacuity one is FIRST: a
    derivation that saw nothing would report "no writes" for a module that wrote on
    every line -- the exact defect (a census passing over an empty derivation) that
    W1 exists to close.
    """
    tree = ast.parse((codescan.REPO / WRITE_CENSUS_SUBJECT).read_text())
    writes, dynamic, selects = _sql_census(tree)

    assert len(selects) >= MEASURED_SELECT_STATEMENTS, (
        f"only {len(selects)} literal read statements were derived from"
        f" {WRITE_CENSUS_SUBJECT}, against {MEASURED_SELECT_STATEMENTS} measured at"
        " task 260928-e4r: the census has stopped seeing the module's SQL, so the"
        " 'no writes' arm below would pass over an empty derivation and measure"
        " nothing. Check the subject path and the literal shapes before touching"
        " this floor"
    )

    assert dynamic == [], (
        f"SQL is built at runtime and handed to a cursor at {WRITE_CENSUS_SUBJECT}"
        f" lines {dynamic}: a non-literal argument cannot be classified as a read or"
        " a write, so it is refused rather than waved through -- otherwise the write"
        " census below is bypassed by hoisting one statement into a variable. Pass"
        " the statement as a literal (parameters stay bound, per T-03-40)"
    )

    assert writes == [], (
        f"{WRITE_CENSUS_SUBJECT} now issues write statements at {writes}. This module"
        " is read-only BY PREMISE, and that premise is load-bearing: task"
        " 260928-e4r deleted backend/db.py's connect-event listener (RV-01, dead"
        " code -- get_engine had zero callers), so NOTHING under backend/ issues"
        " PRAGMA foreign_keys=ON any more and this connection would have it OFF. A"
        " write that deletes or updates a parent row would therefore silently orphan"
        " dependent rows instead of raising. If this write is intended, issue"
        " 'PRAGMA foreign_keys=ON' on the connection BEFORE the transaction opens"
        " (the pragma is a silent no-op inside one) and guard it with a test -- the"
        " precedent is cli.py:568, guarded by tests/test_cli_ingest.py:1589"
    )


def test_the_write_census_would_see_a_write_and_a_dynamic_statement():
    """The positive control, with the prose control in the same test.

    An absence assertion is worth its ink only next to a demonstration that the same
    derivation reports a planted instance -- ``03-04``'s recorded falsification, and
    the shape every census in this file now carries. So the planted source below
    carries a ``DELETE`` literal, an ``UPDATE`` literal, a dynamic
    ``con.execute(build_sql())`` site, AND a docstring that MENTIONS
    ``DELETE FROM sighting`` in prose. The first three must be reported; the fourth
    must be reported by nothing, because the real module's failure messages and
    ``backend/db.py``'s rewritten docstring both spell those words and a gate its own
    documentation fails is a false positive, not a catch.

    **Two further shapes, planted by review finding WR-02, and they are the ones
    that matter most.** WR-02 measured the census reporting
    ``executescript("SELECT 1; DELETE FROM sighting")`` and
    ``execute("PRAGMA user_version = 2")`` as READS. Both reach a cursor as writes;
    both begin with a token ``SQL_READ_HEADS`` lists; and the first would
    additionally have incremented the anti-vacuity FLOOR, so the evasion made the
    gate look HEALTHIER. They are planted here and asserted by REASON label, not
    merely by count, so a fix that caught one and mislabelled the other cannot pass.

    **The prose control is planted in both new arms too.** A plain-English literal
    carrying a semicolon must NOT be reported: ``_write_head``'s multi-statement arm
    requires the semicolon-separated fragments to BEGIN with statement heads, and a
    census that any ordinary sentence turns red is the self-invalidating gate this
    file has hit five times.

    Placed here rather than in ``test_backend_db.py`` for the reason the sibling test
    records: the subject is this file's derivation helper.
    """
    planted = ast.parse(
        '''"""A docstring that mentions DELETE FROM sighting and INSERT in prose."""

def read(con, session_id):
    return con.execute("SELECT count(*) FROM sighting WHERE session_id = ?",
                       (session_id,)).fetchone()[0]

def wipe(con, session_id):
    con.execute("DELETE FROM sighting WHERE session_id = ?", (session_id,))

def touch(con, session_id):
    con.execute("UPDATE session SET name = ? WHERE id = ?", ("x", session_id))

def sneak(con, column):
    return con.execute(build_sql(column)).fetchall()

def script(con):
    con.executescript("SELECT 1; DELETE FROM sighting")

def stamp(con):
    con.execute("PRAGMA user_version = 2")

def inspect(con):
    return con.execute("PRAGMA table_info(ap_session)").fetchall()

def explain(con):
    return con.execute("SELECT 1", ("one contract; not two",)).fetchone()
'''
    )
    writes, dynamic, selects = _sql_census(planted)

    assert sorted(head for _, head in writes) == [
        "DELETE",
        "MULTI-STATEMENT",
        "PRAGMA-ASSIGN",
        "UPDATE",
    ], (
        f"the census did not report all four planted write shapes: {writes}. The two"
        " WR-02 added are the load-bearing ones -- executescript runs every statement"
        " in its string, and PRAGMA <x> = <y> assigns -- and both begin with a token"
        " SQL_READ_HEADS lists, so a first-token test calls them reads. It cannot"
        " catch a real write of either shape either, and the absence assertion in the"
        " sibling test is vacuous for both"
    )
    assert len(dynamic) == 1, (
        f"the census did not report the planted con.execute(build_sql()) site:"
        f" {dynamic}. Runtime-built SQL would then bypass the write arm entirely"
    )
    assert len(selects) == 3, (
        f"the census reported {len(selects)} reads over the planted module, not the"
        " three genuine ones (the bare SELECT, the read-only PRAGMA table_info, and"
        " the SELECT carrying a semicolon in a BOUND PARAMETER). If it is 4 or 5, a"
        " write shape is still being counted toward the anti-vacuity FLOOR in the"
        " sibling test -- which is worse than missing it, because the gate then"
        " reports itself as better covered by the very literal that evades it"
    )

    multi_line = next(line for line, head in writes if head == "MULTI-STATEMENT")
    assert multi_line not in selects, (
        "the multi-statement literal was reported as a write AND counted toward the"
        " anti-vacuity floor. WR-02 measured exactly that double-count"
    )
    prose_with_semicolon = [
        line
        for line, _ in writes
        if line
        == next(
            n.lineno
            for n in ast.walk(planted)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and n.value == "one contract; not two"
        )
    ]
    assert not prose_with_semicolon, (
        "an ordinary sentence carrying a semicolon was reported as a multi-statement"
        " write. The arm must require the fragments to BEGIN with statement heads,"
        " or every docstring and every bound parameter in the project turns the gate"
        " red and the gate gets deleted"
    )

    docstring_line = 1
    assert docstring_line not in [line for line, _ in writes], (
        "the prose DELETE/INSERT mention on line 1 was reported as a write: the gate"
        " is self-invalidating and any docstring explaining the rule turns it red"
    )
    assert docstring_line not in selects
    assert docstring_line not in dynamic


# --- D-259/D-261: the write-confined census arm ---------------------------------

#: The sentinel a write literal maps to when its target table cannot be attributed.
#: No subject may ever declare it, so an unrecognised write is reported, not waved by.
UNATTRIBUTED = "<unattributed>"

_TBL = r"""["`\[]?(\w+)["`\]]?"""
_WRITE_TARGET_RES = (
    re.compile(rf"^\s*insert\s+(?:or\s+\w+\s+)?into\s+{_TBL}", re.IGNORECASE),
    re.compile(rf"^\s*replace\s+into\s+{_TBL}", re.IGNORECASE),
    re.compile(rf"^\s*update\s+(?:or\s+\w+\s+)?{_TBL}", re.IGNORECASE),
    re.compile(rf"^\s*delete\s+from\s+{_TBL}", re.IGNORECASE),
    re.compile(
        rf"^\s*create\s+(?:unique\s+)?index\s+(?:if\s+not\s+exists\s+)?\S+\s+on\s+{_TBL}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"^\s*create\s+(?:temp\s+|temporary\s+)?table\s+(?:if\s+not\s+exists\s+)?{_TBL}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"^\s*drop\s+(?:table|index)\s+(?:if\s+exists\s+)?{_TBL}", re.IGNORECASE
    ),
    re.compile(rf"^\s*alter\s+table\s+{_TBL}", re.IGNORECASE),
)


def _write_targets(text):
    """The table a WRITE literal writes, or ``{UNATTRIBUTED}`` if it cannot be told.

    PRAGMA assignments, multi-statement literals, triggers, views and any shape the
    anchored regexes do not recognise all map to the sentinel.
    """
    if _write_head(text) in (None, "PRAGMA-ASSIGN", "MULTI-STATEMENT"):
        return frozenset({UNATTRIBUTED})
    for regex in _WRITE_TARGET_RES:
        match = regex.match(text)
        if match is not None:
            return frozenset({match.group(1).lower()})
    return frozenset({UNATTRIBUTED})


def _write_literals(tree):
    """``(lineno, text)`` for every non-docstring str constant that is a write."""
    docstrings = _docstring_nodes(tree)
    return sorted(
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        # A lone word ("delete", the verb passed to cli.delete_session_rows) is not a
        # statement: no write head is valid SQL without an operand. ADDED by plan 17-08.
        and len(node.value.split()) > 1
        and _write_head(node.value) is not None
    )


#: Write-confined census subjects (D-259, D-261): a module that writes ONLY its own
#: side tables is declared with the exact table set it may write. Plan 10.1-06 adds
#: ``backend/saved_queries.py`` -> ``frozenset({"saved_query"})``. Engine tables are
#: derived from ``cli.expected_table_columns()`` and may never appear in a set.
#: ADDED by plan 10.1-06.
WRITE_CONFINED_CENSUS_SUBJECTS: dict[str, frozenset[str]] = {
    "backend/saved_queries.py": frozenset({"saved_query"}),
    # ADDED by plan 10.2-03 (declared before reports.py holds any write literal).
    "backend/reports.py": frozenset({"report"}),
    # ADDED by plan 17-04 (declared in the same commit as the module's first SQL literal).
    "backend/session_admin.py": frozenset({"session_label", "session_tombstone"}),
    # ADDED by plan 21-02 (declared in the same commit as the module's first SQL literal).
    "backend/capture_setup.py": frozenset({"session_setup", "setup_schema"}),
    # ADDED by plan 26-02 (declared in the same commit as the module's first SQL literal).
    "backend/crosscheck.py": frozenset(
        {"position_check", "position_check_summary", "crosscheck_schema"}
    ),
}


def test_every_write_confined_subject_writes_only_its_own_tables():
    """Each write-confined module writes only its declared tables, via literals.

    The table is empty until plan 10.1-06 declares the saved-query store, which makes
    this loop non-vacuous; it is one visible test rather than a parametrisation so an
    empty table is not silently collected as nothing.
    """
    assert "backend/saved_queries.py" in WRITE_CONFINED_CENSUS_SUBJECTS
    saved_tree = ast.parse((codescan.REPO / "backend/saved_queries.py").read_text())
    attributed = [
        t
        for _, t in _write_literals(saved_tree)
        if _write_targets(t) == {"saved_query"}
    ]
    assert len(attributed) >= 3, f"only {len(attributed)} write literals attributed"
    reports_tree = ast.parse((codescan.REPO / "backend/reports.py").read_text())
    report_attributed = [
        t for _, t in _write_literals(reports_tree) if _write_targets(t) == {"report"}
    ]
    assert len(report_attributed) >= 3, f"only {len(report_attributed)} report writes"
    admin_tree = ast.parse((codescan.REPO / "backend/session_admin.py").read_text())
    label_attributed = [
        t
        for _, t in _write_literals(admin_tree)
        if _write_targets(t) == {"session_label"}
    ]
    assert len(label_attributed) >= 2, (
        f"only {len(label_attributed)} session_label writes"
    )
    # ADDED by plan 17-08: the batch delete writes tombstones.
    tomb_attributed = [
        t
        for _, t in _write_literals(admin_tree)
        if _write_targets(t) == {"session_tombstone"}
    ]
    assert len(tomb_attributed) >= 1, (
        f"only {len(tomb_attributed)} session_tombstone writes"
    )
    engine_tables = set(cli.expected_table_columns())
    for subject, declared in WRITE_CONFINED_CENSUS_SUBJECTS.items():
        assert (codescan.REPO / subject).is_file(), f"{subject} is not a file"
        assert UNATTRIBUTED not in declared
        assert declared.isdisjoint(engine_tables), (
            f"{subject} declares engine tables {sorted(declared & engine_tables)}"
        )
        tree = ast.parse((codescan.REPO / subject).read_text())
        _, dynamic, _ = _sql_census(tree)
        assert dynamic == [], f"runtime-built SQL at {subject} lines {dynamic}"
        for lineno, text in _write_literals(tree):
            assert _write_targets(text) <= declared, (
                f"{subject}:{lineno} writes {sorted(_write_targets(text))}, outside"
                f" its declared tables {sorted(declared)}"
            )


def test_the_write_confined_census_would_see_a_foreign_write():
    """Positive control: the confined arm attributes and reports every evasion."""
    planted = ast.parse(
        """
def go(con):
    con.execute("INSERT INTO saved_query (name) VALUES (?)", ("x",))
    con.execute("CREATE TABLE IF NOT EXISTS saved_query (id INTEGER PRIMARY KEY)")
    con.execute("UPDATE saved_query SET name = ?", ("y",))
    con.execute("DELETE FROM ap_session")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript("SELECT 1; DELETE FROM sighting")
    con.execute("BEGIN IMMEDIATE")
    con.execute(build_sql())
"""
    )
    by_text = {text: _write_targets(text) for _, text in _write_literals(planted)}
    own = frozenset({"saved_query"})
    assert by_text["INSERT INTO saved_query (name) VALUES (?)"] == own
    assert (
        by_text["CREATE TABLE IF NOT EXISTS saved_query (id INTEGER PRIMARY KEY)"]
        == own
    )
    assert by_text["UPDATE saved_query SET name = ?"] == own
    assert by_text["DELETE FROM ap_session"] == frozenset({"ap_session"})
    assert "ap_session" in set(cli.expected_table_columns())
    assert by_text["PRAGMA foreign_keys=ON"] == frozenset({UNATTRIBUTED})
    assert by_text["SELECT 1; DELETE FROM sighting"] == frozenset({UNATTRIBUTED})
    assert "BEGIN IMMEDIATE" not in by_text
    writes, dynamic, selects = _sql_census(planted)
    assert len(dynamic) == 1
    assert len(writes) == 6
    begin_line = next(
        n.lineno
        for n in ast.walk(planted)
        if isinstance(n, ast.Constant) and n.value == "BEGIN IMMEDIATE"
    )
    assert begin_line not in [line for line, _ in writes]
    assert begin_line not in selects


# --- D-76: the Unicode casefold SQL function, and D-64/D-65's allowlists ------

#: A cased, non-ASCII probe string that is NOT an ESSID and names nothing in any
#: capture -- it is invented here purely so the folding property has a subject.
#: ``ß`` is the load-bearing character: ``str.casefold`` maps it to ``ss`` while
#: ``str.lower`` and SQLite's ``lower()`` both leave it alone, so the two
#: operations give different answers and a test can tell which one is registered.
UNICODE_PROBE = "ÄÖÜ-Straße"

#: The sort names ``SORTABLE_COLUMNS`` must offer, written out here rather than
#: read back off the mapping. A test that derives its expectation from its subject
#: asserts only that the subject equals itself.
DECLARED_SORT_NAMES = {
    "essid",
    "bssid",
    "security_class",
    "band",
    "channel",
    "best_power",
    "vendor",
    "first_seen",
    "last_seen",
}

#: The tables a sortable column may name. Their columns are read at RUNTIME from
#: ``PRAGMA table_info``, so a schema change MOVES this test rather than leaving
#: it green over a stale list.
SORTABLE_TABLES = ("ap_session", "ap")


def test_the_casefold_function_folds_beyond_ascii_where_sqlite_lower_does_not(
    tmp_path,
):
    """An accented ESSID matches its own name under ``pyfold`` -- and not under ``lower``.

    The subject pair is DERIVED AT RUNTIME from the fixture database (D-58: an
    ESSID is never written into a tracked file, and it has no shape a scan could
    find), by looking for two stored names that are distinct as bytes and equal
    under ``str.casefold``. The derived pair is asserted NON-EMPTY before any
    property is asserted over it, so an empty derivation can never satisfy the
    claim by having nothing to contradict.

    The second half is the measurement D-76 rests on: SQLite's own ``lower()``
    folds ASCII only, so the counterpart is MISSING from the ``LIKE`` result --
    the operator searches for a name that is on the map and is told it is not
    there, with nothing to announce the wrong answer.
    """
    db = build_cased_ssid_db(tmp_path)
    fold = queries.PYFOLD_SQL_NAME

    with queries._open(db) as con:
        stored = [r[0] for r in con.execute("SELECT essid FROM ap_session")]
        pairs = [
            (x, y)
            for i, x in enumerate(stored)
            for y in stored[i + 1 :]
            if x != y and x.casefold() == y.casefold()
        ]
        assert pairs, (
            "no two stored ESSIDs differ only by case, so the builder's promised"
            " cased pair did not survive and this test measures nothing"
        )
        term, counterpart = pairs[0]

        folded_hits = {
            r[0]
            for r in con.execute(
                f"SELECT essid FROM ap_session"
                f" WHERE instr({fold}(essid), {fold}(?)) > 0",
                (term,),
            )
        }
        like_hits = {
            r[0]
            for r in con.execute(
                "SELECT essid FROM ap_session"
                " WHERE lower(essid) LIKE '%' || lower(?) || '%'",
                (term,),
            )
        }

    assert {term, counterpart} <= folded_hits, (
        f"searching for one of the cased pair returned {sorted(folded_hits)}:"
        " the Unicode-correct fold did not find the counterpart"
    )
    assert counterpart not in like_hits, (
        "SQLite's lower()/LIKE found the non-ASCII counterpart, so this test no"
        " longer demonstrates the ASCII-only folding limit D-76 exists to fix"
    )


# --- D-59/D-61/D-77/D-78: the error-radius derivation and its two refusals ----


#: The one ``est_method`` value for which a radius exists to be recovered. Read
#: from the engine's own vocabulary (D-60: it is passed through raw), and written
#: once here rather than in each row.
INTERP_METHOD = "strongest_interp"
TRACK_METHOD = "strongest_sighting"


def _estimates(con, est_method):
    """Every ``ap_session`` row placed by ``est_method``, as ``err_for_estimate`` args."""
    return con.execute(
        "SELECT session_id, bssid, est_method, est_lat, est_lon FROM ap_session"
        " WHERE est_method = ?",
        (est_method,),
    ).fetchall()


def test_two_distinct_candidate_radii_are_refused_rather_than_picked(tmp_path):
    """D-78: an AMBIGUOUS candidate set raises; it is never resolved by picking.

    A max, a mean or a first row would each report a radius from a sighting that
    is not where the AP was placed -- the misattribution D-59's second hard
    constraint forbids -- and would do it silently.

    The message is asserted to carry NEITHER candidate value, because
    ``_error_body`` puts ``str(exc)`` into the HTTP response body: a caller must
    not be able to reconstruct the candidates from it, nor to pick a winner the
    server refused to pick. The values are read from the builder's own constant
    rather than written here.
    """
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")
    with queries._open(db) as con:
        subject = _estimates(con, INTERP_METHOD)
        assert len(subject) == 1, (
            f"the ambiguous fixture offers {len(subject)} interp-placed APs,"
            " expected exactly 1"
        )
        with pytest.raises(queries.AmbiguousEstimateError) as caught:
            queries.err_for_estimate(con, *subject[0])

    exc = caught.value
    assert exc.candidates == 2, (
        f"the refusal reported {exc.candidates} candidates, expected the 2 the"
        " builder planted"
    )
    for value in AMBIGUOUS_ERR_M:
        assert str(value) not in str(exc), (
            f"the candidate value {value} appears in the message that reaches the"
            f" response body: {str(exc)!r}"
        )


def test_an_empty_candidate_set_is_refused_rather_than_reported_as_track_placed(
    tmp_path,
):
    """D-78: an EMPTY candidate set raises rather than degrading to ``None``.

    This is the highest-value arm. ``None`` is D-61's signal that the AP was placed
    from the trusted track, so returning it for an interp-placed AP whose radius
    could not be recovered makes the two indistinguishable -- the map quietly
    claiming precision it does not have, in exactly the case where it matters.

    It is also the tripwire: it goes red if anyone rounds ``est_lat`` (coordinate
    equality on REAL doubles is exact ONLY because the engine COPIES the value with
    no arithmetic), changes the join, or adds a ``sighting`` write path. The
    fixture's decoy interp sighting at DIFFERENT coordinates is what makes dropping
    the coordinate equality visible here rather than silently satisfying the join.
    """
    db = build_degenerate_estimate_db(tmp_path, "orphan")
    with queries._open(db) as con:
        subject = _estimates(con, INTERP_METHOD)
        assert len(subject) == 1
        with pytest.raises(queries.AmbiguousEstimateError) as caught:
            queries.err_for_estimate(con, *subject[0])

    assert caught.value.candidates == 0, (
        f"the refusal reported {caught.value.candidates} candidates, expected the"
        " empty set the orphan fixture plants"
    )


def test_the_ambiguous_estimate_error_reaches_the_structural_failure_handler():
    """The refusal becomes a 500 through the handler already registered (D-54).

    BOTH arms, because neither proves the other. The subclass relation alone does
    not show a handler is registered for it, and a registration alone does not show
    this type reaches it -- Starlette resolves a handler by walking the raised
    type's MRO, so the resolution is what is asserted, not the presence of a key.

    Looked up through the built application's ``exception_handlers`` mapping rather
    than by grepping ``backend/app.py``: a registration that was deleted, shadowed
    or registered against a different type would still match a grep.
    """
    assert issubclass(queries.AmbiguousEstimateError, cli.CliError), (
        "AmbiguousEstimateError no longer subclasses cli.CliError, so the BY-TYPE"
        " registration of structural_failure_handler cannot reach it and the"
        " refusal escapes as an unhandled 500 with a different body shape"
    )

    handlers = backend_app.create_app().exception_handlers
    resolved = next(
        (
            handlers[klass]
            for klass in queries.AmbiguousEstimateError.__mro__
            if klass in handlers
        ),
        None,
    )
    assert resolved is backend_app.structural_failure_handler, (
        f"AmbiguousEstimateError resolves to {resolved!r}, not the structural"
        " failure handler: a structural database failure would be presented as"
        " something other than the server's problem"
    )


# --- WR-03: one connection per call, whatever the observation count ----------

#: How many connections ``network_detail`` may open for ONE call. Not "few", not
#: "fewer than before": ONE. ``err_for_estimate``'s docstring (T-04-09) states the
#: rule as an absolute -- "a second connection here would be a second connection
#: path" -- and a bound expressed as a maximum is a bound someone raises.
PERMITTED_CONNECTIONS = 1

#: The observation count the database under test must supply before the count above
#: means anything. At ONE observation the loop body runs once and a per-observation
#: connection is indistinguishable from no per-observation connection, so the row
#: would pass over the defect it exists to catch.
REQUIRED_OBSERVATIONS = 2


def test_network_detail_opens_exactly_one_connection_for_a_multi_session_bssid(
    tmp_path, monkeypatch
):
    """``network_detail`` holds ONE connection, however many sessions saw the AP.

    **Review finding WR-03, measured.** ``probes`` took a PATH and opened its own
    connection, and it was called once per observation from INSIDE the
    ``with _open(db)`` block that already held one: THREE connections for a
    two-observation BSSID. Three things were wrong with that, and only the first is
    about tidiness.

    * It is the second connection path this module says must not exist.
      ``err_for_estimate``'s docstring is explicit (``T-04-09``) and
      ``get_session_networks``' repeats it. No census caught it, because ``_open``
      was still the only CONSTRUCTION site -- the confinement was over where a
      connection is built, not over how many are opened.
    * The snapshot was TORN. The ``ap_session`` and ``client_session`` rows came
      from the held connection; the probe rows came from one opened and closed
      afterwards. A concurrent ingest could therefore be observed half-applied
      inside a single response -- the same class of failure as a map that shows
      part of a drive, reached through the detail view.
    * It re-read and re-grouped every probe row of the session per observation.

    **The subject is the CONSTRUCTOR, not the module's behaviour.**
    ``sqlite3.connect`` is counted as ``backend.queries`` itself sees it, so a
    connection opened by any helper on the path -- ``probes``, ``err_for_estimate``,
    anything added later -- is counted. Patching ``queries._open`` instead would
    have measured only the connections that went through the sanctioned helper,
    which is precisely the blind spot that let this defect live.

    ``build_cross_session_radius_db`` is the database because it is hand-built for
    ONE BSSID across TWO sessions, which is the shape the count needs; the
    observation count is asserted BEFORE the connection count, because at one
    observation the claim is vacuous.
    """
    db_path = build_cross_session_radius_db(tmp_path)
    con = sqlite3.connect(db_path)
    try:
        bssid = con.execute("SELECT bssid FROM ap").fetchone()[0]
    finally:
        con.close()
    assert bssid is not None, "the hand-built database holds no ap row to look up"

    opened = []
    real_connect = queries.sqlite3.connect

    def counting_connect(*args, **kwargs):
        opened.append(args[0] if args else kwargs.get("database"))
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(queries.sqlite3, "connect", counting_connect)
    detail = queries.network_detail(db_path, bssid)

    assert len(detail["observations"]) == REQUIRED_OBSERVATIONS, (
        f"the database gave {len(detail['observations'])} observations, not"
        f" {REQUIRED_OBSERVATIONS}. At one observation a per-observation connection"
        " is indistinguishable from none and the count below proves nothing"
    )
    assert len(opened) == PERMITTED_CONNECTIONS, (
        f"network_detail opened {len(opened)} connections for a"
        f" {REQUIRED_OBSERVATIONS}-observation BSSID, not {PERMITTED_CONNECTIONS}."
        " A second connection is a second connection path (T-04-09) and it tears the"
        " snapshot: some rows in this response came from a database state that no"
        " single reader ever saw"
    )


# --- 07.1 uptime read path (CAP-02, D-140..D-143 amended) -----------------------
#
# The distribution and agreement rows live HERE, over a private parsed COPY of the
# session-scoped engine-only ``ref_drive`` DB, so they measure storage + read against
# the pure rule without depending on the route. The API rows (tests/
# test_api_network_detail.py) cover the same states over HTTP.


def _uptime(con, session_id, bssid):
    """``_uptime_for`` with the structural table check done the way network_detail does."""
    return queries._uptime_for(con, session_id, bssid, queries._has_beacon_tables(con))


def _constructed_session(tmp_path, db, name, runs):
    """Ingest a constructed session folder into ``db``; return its session id."""
    folder = build_session(tmp_path / name, name, runs)
    engine.ingest_session(str(db), str(folder), name, TZ)
    con = sqlite3.connect(db)
    try:
        sid = con.execute(
            "SELECT id FROM session WHERE session_key = ?", (name,)
        ).fetchone()
    finally:
        con.close()
    assert sid is not None, f"session {name} was not ingested"
    return sid[0], folder


def test_the_parsed_status_literal_equals_parsed_cap_statuses():
    """The beacon_file SQL names exactly ``prowl_beacons.PARSED_CAP_STATUSES``."""
    tree = ast.parse((codescan.REPO / "backend" / "queries.py").read_text())
    literals = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and "FROM beacon_file" in n.value
        and "status IN (" in n.value
    ]
    assert len(literals) == 1, literals
    inside = re.search(r"status IN \(([^)]*)\)", literals[0]).group(1)
    assert tuple(re.findall(r"'([^']*)'", inside)) == prowl_beacons.PARSED_CAP_STATUSES


def test_the_unread_status_literal_excludes_parsed_and_skipped():
    """CR-01: ``unread_caps`` excludes exactly the parsed and the by-design skipped statuses."""
    tree = ast.parse((codescan.REPO / "backend" / "queries.py").read_text())
    literals = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and "FROM beacon_file" in n.value
        and "status NOT IN (" in n.value
    ]
    assert len(literals) == 1, literals
    inside = re.search(r"status NOT IN \(([^)]*)\)", literals[0]).group(1)
    assert tuple(re.findall(r"'([^']*)'", inside)) == (
        prowl_beacons.PARSED_CAP_STATUSES + prowl_beacons.SKIPPED_CAP_STATUSES
    )


def test_uptime_is_scoped_to_the_observation_session(tmp_path):
    """D-56 / T-07.1-14: another session's samples never leak into this one's state.

    Session A is parsed, session B is not: B reports not_parsed although tsf_sample
    rows for the same BSSID exist (under A). Then B is parsed with a different TSF:
    B's state is computed from B's single sample only.
    """
    db = tmp_path / "two.db"
    bssid = synthetic_bssid(0x60)
    sid_a, folder_a = _constructed_session(
        tmp_path, db, "alpha", [[(T0, beacon_frame(bssid, BASE))]]
    )
    sid_b, folder_b = _constructed_session(
        tmp_path, db, "bravo", [[(T0 + 7200, beacon_frame(bssid, 2 * BASE))]]
    )
    assert prowl_beacons.parse_session_beacons(str(db), str(folder_a), sid_a)["counts"]
    con = sqlite3.connect(db)
    try:
        assert _uptime(con, sid_a, bssid)["state"] == "estimate"
        assert _uptime(con, sid_b, bssid)["state"] == "not_parsed"
    finally:
        con.close()
    assert prowl_beacons.parse_session_beacons(str(db), str(folder_b), sid_b)["counts"]
    con = sqlite3.connect(db)
    try:
        a, b = _uptime(con, sid_a, bssid), _uptime(con, sid_b, bssid)
    finally:
        con.close()
    assert (a["state"], a["samples"], a["uptime_s"]) == ("estimate", 1, BASE / US)
    assert (b["state"], b["samples"], b["uptime_s"]) == ("estimate", 1, 2 * BASE / US)


def _hear_ap(db, sid, run_key, bssid, t_utc):
    """Record a constructed AP as heard (ap + ap_session + one sighting) in one run."""
    con = sqlite3.connect(db)
    try:
        (run_id,) = con.execute(
            "SELECT id FROM run WHERE session_id = ? AND run_key = ?", (sid, run_key)
        ).fetchone()
        con.execute(
            "INSERT OR IGNORE INTO ap(bssid, locally_admin) VALUES (?, 0)", (bssid,)
        )
        con.execute(
            "INSERT OR IGNORE INTO ap_session(session_id, bssid, hidden) VALUES (?, ?, 0)",
            (sid, bssid),
        )
        con.execute(
            "INSERT INTO sighting(session_id, run_id, t_utc, kind, mac, pos_source)"
            " VALUES (?, ?, ?, 'ap', ?, 'none')",
            (sid, run_id, t_utc, bssid),
        )
        con.commit()
    finally:
        con.close()


@pytest.mark.parametrize("run2_cap", ["present", "missing", "truncated"])
def test_no_beacon_is_decided_per_ap_from_the_runs_it_was_heard_in(tmp_path, run2_cap):
    """WR-03: an AP heard only in a run whose cap was not read is not_parsed, not
    no_beacon -- in the detail API and in the parse-time D-134 count alike.

    Run 1's cap is always complete. Run 2's cap holds one beacon (from an AP not in
    ap_session) at T0+600, then a filler record; ``truncated`` cuts that filler, so
    run 2 was read through T0+600 and no further.
    """
    beaconing, run1_only = synthetic_bssid(0x70), synthetic_bssid(0x71)
    run2_early, run2_late = synthetic_bssid(0x72), synthetic_bssid(0x73)
    db = tmp_path / "per-ap.db"
    sid, folder = _constructed_session(
        tmp_path,
        db,
        "perap",
        [
            [(T0, beacon_frame(beaconing, BASE))],
            [(T0 + 600, beacon_frame(beaconing, BASE + 600 * US))],
        ],
    )
    _hear_ap(db, sid, "perap-01", run1_only, T0 + 10)
    _hear_ap(db, sid, "perap-02", run2_early, T0 + 500)
    _hear_ap(db, sid, "perap-02", run2_late, T0 + 700)
    cap2 = folder / "perap-02.cap"
    if run2_cap == "missing":
        cap2.unlink()
    elif run2_cap == "truncated":
        cap2.write_bytes(cap2.read_bytes()[:-5])
    result = prowl_beacons.parse_session_beacons(str(db), str(folder), sid)
    con = sqlite3.connect(db)
    try:
        status = con.execute(
            "SELECT status FROM beacon_file WHERE filename = 'perap-02.cap'"
        ).fetchone()[0]
        states = {
            b: _uptime(con, sid, b)["state"] for b in (run1_only, run2_early, run2_late)
        }
    finally:
        con.close()
    want_status = {
        "present": "complete",
        "missing": "missing",
        "truncated": "truncated",
    }
    assert status == want_status[run2_cap]
    expected = {
        "present": ("no_beacon", "no_beacon", "no_beacon"),
        "missing": ("no_beacon", "not_parsed", "not_parsed"),
        "truncated": ("no_beacon", "no_beacon", "not_parsed"),
    }[run2_cap]
    assert (states[run1_only], states[run2_early], states[run2_late]) == expected
    assert result["counts"]["no_beacon"] == expected.count("no_beacon")


def test_an_implausible_first_beacon_is_not_a_sibling_contributor(tmp_path):
    """Reduce to each BSSID's EARLIEST cap row FIRST, then keep the plausible ones.

    X's run-1 beacon is implausible; its run-2 beacon is plausible and boot-aligned
    with plausible neighbour Y (adjacent NIC). Filtering before reducing would let
    X's run-2 frame stand in for its implausible first one and give Y a sibling.
    """
    x, y = synthetic_bssid(0x50), synthetic_bssid(0x51)
    db = tmp_path / "multi.db"
    sid, folder = _constructed_session(
        tmp_path,
        db,
        "multi",
        [
            [(T0, beacon_frame(x, 2**62)), (T0 + 1, beacon_frame(y, BASE + US))],
            [(T0 + 600, beacon_frame(x, BASE + 600 * US))],
        ],
    )
    assert prowl_beacons.parse_session_beacons(str(db), str(folder), sid)["counts"]
    con = sqlite3.connect(db)
    try:
        assert (
            con.execute(
                "SELECT count(*) FROM tsf_sample WHERE session_id = ? AND bssid = ?",
                (sid, x),
            ).fetchone()[0]
            == 2
        )
        # Positive control: X's run-2 frame really is boot-aligned with Y.
        later = prowl_beacons.sibling_counts(
            [(x, T0 + 600, BASE + 600 * US), (y, T0 + 1, BASE + US)]
        )
        assert later[y] == 1
        ux, uy = _uptime(con, sid, x), _uptime(con, sid, y)
    finally:
        con.close()
    assert ux["state"] == "implausible"
    assert (uy["state"], uy["siblings_agree"]) == ("estimate", 0)


#: The read loop's ceiling over all of ref-drive's APs (plan 07.1-09 behaviour row).
UPTIME_LOOP_CEILING_S = 15.0


# --- 07.2 PQC read path (PQC-01, D-149..D-151, D-56) -----------------------------
#
# The verdict is computed at read time by ``backend/pqc.classify``. Subjects: an
# engine-only COPY of the session-scoped ``ref_drive`` DB (no beacon side tables, the
# pre-7.1 shape), the same copy after ``parse_session_beacons``, and constructed
# two-session databases for the session-scoping rows. No MAC literal is written.

#: The ten beacon_ie columns ``pqc.classify`` reads, plus the key.
PQC_IE_COLUMNS = {
    "bssid",
    "ie_kind",
    "capability",
    "rsn_group",
    "rsn_pairwise",
    "rsn_akm",
    "rsn_raw_hex",
    "wpa1_group",
    "wpa1_pairwise",
    "wpa1_akm",
    "wpa1_raw_hex",
}

RAW_FIELDS = ("privacy_raw", "cipher_raw", "auth_raw")


def _two_beacon_sessions(tmp_path):
    """Two constructed, parsed sessions, each beaconing a DIFFERENT BSSID plus a shared one."""
    db = tmp_path / "pqc-two.db"
    only_a, only_b, shared = (
        synthetic_bssid(0x80),
        synthetic_bssid(0x81),
        synthetic_bssid(0x82),
    )
    run_a = [(T0, beacon_frame(only_a, BASE)), (T0 + 1, beacon_frame(shared, BASE))]
    # The shared BSSID's Privacy bit differs between the sessions (0x0431 vs 0x0401).
    run_b = [
        (T0 + 7200, beacon_frame(only_b, BASE)),
        (T0 + 7201, beacon_frame(shared, BASE, capability=0x0401)),
    ]
    sid_a, folder_a = _constructed_session(tmp_path, db, "alpha", [run_a])
    sid_b, folder_b = _constructed_session(tmp_path, db, "bravo", [run_b])
    assert prowl_beacons.parse_session_beacons(str(db), str(folder_a), sid_a)["counts"]
    assert prowl_beacons.parse_session_beacons(str(db), str(folder_b), sid_b)["counts"]
    return db, (sid_a, sid_b), (only_a, only_b, shared)


def test_beacon_ie_lookups_are_scoped_to_one_session(tmp_path):
    """D-56: only THIS session's beacon_ie rows are read."""
    db, (sid_a, sid_b), (only_a, only_b, shared) = _two_beacon_sessions(tmp_path)
    with sqlite3.connect(db) as con:
        # Positive control: both sessions really stored IE rows.
        assert con.execute("SELECT count(*) FROM beacon_ie").fetchone()[0] == 4
        map_a, map_b = (
            queries._beacon_ie_for(con, sid_a),
            queries._beacon_ie_for(con, sid_b),
        )
        assert set(map_a) == {only_a, shared}
        assert set(map_b) == {only_b, shared}
        for row in (*map_a.values(), *map_b.values()):
            assert set(row) >= PQC_IE_COLUMNS - {"bssid"}, sorted(row)
        assert map_a[shared]["capability"] != map_b[shared]["capability"]
        assert queries._beacon_ie_row(con, sid_a, only_b) is None
        assert queries._beacon_ie_row(con, sid_b, only_a) is None
        row_a = queries._beacon_ie_row(con, sid_a, shared)
        row_b = queries._beacon_ie_row(con, sid_b, shared)
        assert row_a["capability"] == map_a[shared]["capability"]
        assert row_b["capability"] == map_b[shared]["capability"]


# --- 07.2-07: the whole-session PQC filter and the shared-ordinal sort ---------

#: The PQC sort names ``queries.PQC_SORT_KEYS`` must offer, written out here rather
#: than read back off the module (D-156, D-158: three aliases of one ordinal).
DECLARED_PQC_SORT_NAMES = ("pqc", "pqc_bits", "pqc_nist")

#: Census-exempt subjects (10.1-08, RESEARCH Pitfall 1): a SQL-bearing backend module that
#: is neither read-only nor write-confined, with the reason it is exempt. Measured at
#: plan start over every backend/*.py: the SQL-bearing modules are queries.py and
#: query.py (read-only), saved_queries.py (write-confined) and db.py (below).
CENSUS_EXEMPT_SUBJECTS: dict[str, str] = {
    "backend/db.py": (
        "connection setup: the PRAGMA journal_mode=WAL assignment and its read-back,"
        " a PRAGMA-ASSIGN write the read-only table cannot hold; it touches no table"
    ),
}


def _sql_bearing(tree):
    """True when a module holds SQL text or an executor call (docstrings never count)."""
    writes, dynamic, selects = _sql_census(tree)
    if writes or dynamic or selects:
        return True
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr in SQL_EXECUTORS
        for n in ast.walk(tree)
    )


def _uncovered_sql_modules(trees):
    """Sorted keys of SQL-bearing trees declared in none of the three census tables."""
    return sorted(
        path
        for path, tree in trees.items()
        if _sql_bearing(tree)
        and path not in READ_ONLY_CENSUS_SUBJECTS
        and path not in WRITE_CONFINED_CENSUS_SUBJECTS
        and path not in CENSUS_EXEMPT_SUBJECTS
    )


def _backend_trees():
    trees = {}
    for p in codescan.source_files():
        if codescan.REPO / "backend" in p.parents:
            trees[p.relative_to(codescan.REPO).as_posix()] = ast.parse(p.read_text())
    return trees


def test_every_sql_bearing_backend_module_is_declared():
    """No backend module can hold SQL outside a census table (RESEARCH Pitfall 1).

    Root-level writers (cli.py, prowl_beacons.py) are outside this test's scope and
    covered by their own tests. If a later plan trips this with a prose literal that
    merely starts with a SQL head word, the fix is to reword that literal or declare
    the module with a reason, never to narrow ``_sql_bearing``.
    """
    trees = _backend_trees()
    for key in (
        "backend/queries.py",
        "backend/query.py",
        "backend/saved_queries.py",
        "backend/reports.py",
    ):
        assert key in trees and _sql_bearing(trees[key]), (
            f"{key} is not seen as SQL-bearing"
        )
    uncovered = _uncovered_sql_modules(trees)
    assert uncovered == [], (
        f"SQL-bearing backend modules outside every census table: {uncovered}. Declare"
        " each in READ_ONLY_CENSUS_SUBJECTS (with a measured floor),"
        " WRITE_CONFINED_CENSUS_SUBJECTS (with its table set) or CENSUS_EXEMPT_SUBJECTS"
        " (with a written reason)"
    )
    tables = (
        set(READ_ONLY_CENSUS_SUBJECTS),
        set(WRITE_CONFINED_CENSUS_SUBJECTS),
        set(CENSUS_EXEMPT_SUBJECTS),
    )
    assert not (tables[0] & tables[1] or tables[0] & tables[2] or tables[1] & tables[2])
    for path, reason in CENSUS_EXEMPT_SUBJECTS.items():
        assert isinstance(reason, str) and reason.strip(), path
        assert path in trees, f"stale exemption: {path} does not exist"
        assert _sql_bearing(trees[path]), f"stale exemption: {path} holds no SQL"


def test_census_completeness_would_see_an_undeclared_module():
    parse = ast.parse
    trees = {
        "backend/planted_reader.py": parse(
            "def f(con):\n    return con.execute('SELECT 1')\n"
        ),
        "backend/planted_dynamic.py": parse(
            "def f(con):\n    return con.execute(build_sql())\n"
        ),
        "backend/planted_prose.py": parse('"""SELECT * FROM ap"""\nX = 1\n'),
        "backend/db.py": parse((codescan.REPO / "backend/db.py").read_text()),
    }
    assert _uncovered_sql_modules(trees) == [
        "backend/planted_dynamic.py",
        "backend/planted_reader.py",
    ]


def _query_literals():
    """Every string constant inside ``query._execute`` (adjacent literals merged by ast)."""
    tree = ast.parse((codescan.REPO / "backend" / "query.py").read_text())
    (fn,) = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "_execute"
    ]
    return [
        n.value
        for n in ast.walk(fn)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


QUERY_FROM = "FROM ap_session a JOIN ap p ON p.bssid = a.bssid JOIN session s ON s.id = a.session_id"


def _match_literals():
    lits = [t for t in _query_literals() if "prowl_match(:q," in t]
    # AMENDED BY PHASE 17 (plan 17-06, D-423): the count literal and TWO page literals,
    # the engine-name one and the LEFT JOIN session_label one.
    assert len(lits) == 3, lits
    return lits


LABEL_JOIN = " LEFT JOIN session_label sl ON sl.session_key = s.session_key"
LABEL_SORT = "coalesce(sl.label, s.name)"


def _page_literals():
    return [t for t in _match_literals() if t.startswith("SELECT a.session_id")]


def test_query_count_and_page_literals_share_one_where():
    wheres = [
        t.split(" WHERE ", 1)[1].split(" ORDER BY", 1)[0] for t in _match_literals()
    ]
    assert wheres[0] == wheres[1] == wheres[2]
    assert wheres[0].startswith("prowl_match(:q, ")


def test_query_literals_share_one_from():
    froms = [
        t
        for t in _query_literals()
        if t.lstrip().startswith(("SELECT count(*)", "SELECT a.session_id"))
    ]
    assert len(froms) == 4, froms  # (17-06: plus the labelled page literal)
    for t in froms:
        assert QUERY_FROM in t, t
        assert t.count(" FROM ") == 1


def test_query_prowl_match_column_list_equals_row_columns():
    from backend import query

    for t in _match_literals():
        (args,) = re.findall(r"prowl_match\(:q, ([^)]*)\)", t)
        assert [a.strip() for a in args.split(",")] == list(query.ROW_COLUMNS)
    pages = _page_literals()
    assert len(pages) == 2
    for page in pages:
        head = page.split(" FROM ", 1)[0]
        # the SELECT list is the same 20 columns in order, plus the session name last
        assert [c.strip() for c in head[len("SELECT ") :].split(",")] == [
            *query.ROW_COLUMNS,
            "s.name",
        ]


def test_query_order_by_ladder_keys_equal_query_sort_keys():
    from backend import query

    for page in _page_literals():
        keys = set(re.findall(r":sort = '([^']*)'", page))
        for inside in re.findall(r":sort IN \(([^)]*)\)", page):
            keys |= set(re.findall(r"'([^']*)'", inside))
        assert keys == set(query.QUERY_SORT_KEYS)


def test_query_page_literal_ends_with_the_total_tie_break():
    for page in _page_literals():
        assert page.endswith("   a.session_id, a.bssid LIMIT :limit OFFSET :offset")


def test_the_two_page_literals_differ_only_by_the_label_join_and_sort():
    """D-423: the labelled page literal is the engine one plus the join and the sort arm."""
    plain = [t for t in _page_literals() if LABEL_JOIN not in t]
    labelled = [t for t in _page_literals() if LABEL_JOIN in t]
    assert len(plain) == 1 and len(labelled) == 1
    assert labelled[0].replace(LABEL_JOIN, "").replace(LABEL_SORT, "s.name") == plain[0]
    assert labelled[0].count(LABEL_SORT) == 2


def test_query_literals_never_call_the_unprefixed_rank_udfs():
    for t in _query_literals():
        assert not re.search(r"(?<![A-Za-z_])(pqc_rank|geo_rank)\(", t), t


#: AMENDED BY PHASE 07.3 (D-181): the derived sort names ``queries.DERIVED_SORT_KEYS``
#: must offer. ``state`` is derived at read time by ``backend/geo.py`` and is NOT a
#: PQC alias, so the alias rows below compare ``DECLARED_PQC_SORT_NAMES`` only.
DECLARED_DERIVED_SORT_NAMES = DECLARED_PQC_SORT_NAMES + (
    "state",
    "collector",
    "kismet_type",
    "pmf",
    "mobile",
)

#: The guard both networks_page literals must carry, verbatim.
PQC_GUARD = "AND (:pqc IS NULL OR pqc_bucket(a.bssid, a.privacy_raw, a.cipher_raw, a.auth_raw) = :pqc)"


def _networks_page_literals():
    """Every string constant inside ``networks_page`` (adjacent literals merged by ast)."""
    tree = ast.parse((codescan.REPO / "backend" / "queries.py").read_text())
    (fn,) = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "networks_page"
    ]
    return [
        n.value
        for n in ast.walk(fn)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def test_pqc_derived_sort_keys_are_declared_and_stay_out_of_the_column_map():
    assert queries.PQC_SORT_KEYS == DECLARED_PQC_SORT_NAMES
    assert set(queries.PQC_SORT_KEYS) <= set(queries.DERIVED_SORT_KEYS)
    assert not set(queries.DERIVED_SORT_KEYS) & set(queries.SORTABLE_COLUMNS)
    assert queries.PQC_BUCKET_SQL_NAME == "pqc_bucket"
    assert queries.PQC_RANK_SQL_NAME == "pqc_rank"


def test_pqc_sort_in_list_literal_equals_derived_sort_keys():
    """One SQL constant carries ``:sort IN (``, twice (asc and desc), naming exactly the keys."""
    tree = ast.parse((codescan.REPO / "backend" / "queries.py").read_text())
    literals = [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and ":sort IN (" in n.value
    ]
    assert len(literals) == 1, literals
    lists = re.findall(r":sort IN \(([^)]*)\)", literals[0])
    assert len(lists) == 2, lists
    for inside in lists:
        assert tuple(re.findall(r"'([^']*)'", inside)) == queries.PQC_SORT_KEYS


def test_pqc_guard_is_in_both_networks_page_literals_and_they_share_one_where():
    """The count and the page SELECT filter identically, so total always describes the rows."""
    wheres = []
    for text in _networks_page_literals():
        if "WHERE a.session_id = :session_id" not in text:
            continue
        where = text.split(" WHERE ", 1)[1]
        wheres.append(where.split(" ORDER BY", 1)[0])
    assert len(wheres) == 2, wheres
    assert wheres[0] == wheres[1]
    assert PQC_GUARD in wheres[0]


#: D-301 (Phase 11): the one power sort arm, verbatim in networks_page and query._execute.
#: airodump's ``-1`` is its no-reading sentinel, so it sorts with NULL: last both ways.
POWER_ARM = (
    "   CASE WHEN :sort = 'best_power' AND :dir = 'asc'"
    "        THEN nullif(a.best_power, -1) END ASC NULLS LAST,"
    "   CASE WHEN :sort = 'best_power' AND :dir = 'desc'"
    "        THEN nullif(a.best_power, -1) END DESC NULLS LAST,"
)


def test_power_arm_is_identical_in_networks_page_and_query_execute():
    """D-301 / D-269: the table and the query evaluator share one power sort text."""
    (np_page,) = [
        t
        for t in _networks_page_literals()
        if "ORDER BY" in t and t.startswith("SELECT a.bssid")
    ]
    q_pages = [
        t
        for t in _query_literals()
        if "ORDER BY" in t and t.startswith("SELECT a.session_id")
    ]
    assert len(q_pages) == 2  # (17-06: engine-name and labelled page literals)
    for page in (np_page, *q_pages):
        assert page.count(POWER_ARM) == 1, page
        assert "THEN a.best_power END" not in page


# --- PHASE 07.3: the per-request geo classifier (D-170, D-172, D-175, D-176, D-182) ---


# --- PHASE 07.3-06: the whole-session State sort (D-181, D-156, D-64, D-78) ---------

#: The ``geo_rank`` call both state arms must carry, verbatim.
GEO_RANK_CALL = "geo_rank(a.bssid, a.est_lat, a.est_lon, a.est_method)"


def test_geo_derived_sort_keys_are_declared():
    assert queries.PQC_SORT_KEYS == DECLARED_PQC_SORT_NAMES
    assert queries.DERIVED_SORT_KEYS == DECLARED_DERIVED_SORT_NAMES
    assert not set(queries.DERIVED_SORT_KEYS) & set(queries.SORTABLE_COLUMNS)
    assert queries.GEO_RANK_SQL_NAME == "geo_rank"
    assert queries.GEO_RANK_AMBIGUOUS == "9:ambiguous"


def test_geo_state_sort_arms_are_literal():
    """One literal carries the state keys: a direction-free leading key, then both arms.

    WR-05 (07.3 code review): the leading key places the ambiguous sentinel after every
    real rank and before unknown in BOTH directions, so ``dir=desc`` no longer refuses
    page 1. It precedes the two direction arms, which keep NULLS LAST both ways."""
    literals = _networks_page_literals()
    carriers = [t for t in literals if ":sort = 'state'" in t]
    assert len(carriers) == 1, carriers
    (text,) = carriers
    assert text.count(GEO_RANK_CALL) == 4
    parts = text.split(GEO_RANK_CALL)
    lead = text[text.index("CASE WHEN :sort IS NOT 'state' THEN 0") :]
    assert lead.index("CASE WHEN :sort IS NOT 'state' THEN 0") < lead.index(
        ":sort = 'state' AND :dir = 'asc'"
    )
    assert parts[1].lstrip().startswith("IS NULL THEN 2")
    assert parts[2].lstrip().startswith(f"= '{queries.GEO_RANK_AMBIGUOUS}' THEN 1")
    assert parts[2].split("END", 1)[1].lstrip().startswith("ASC,")
    assert parts[3].lstrip().startswith("END ASC NULLS LAST")
    assert parts[4].lstrip().startswith("END DESC NULLS LAST")
    counts = [t for t in literals if t.lstrip().startswith("SELECT count(*)")]
    assert len(counts) == 1
    assert "geo_rank" not in counts[0]


def test_geo_no_state_filter_parameter():
    assert "state" not in inspect.signature(queries.networks_page).parameters
    tree = ast.parse((codescan.REPO / "backend" / "queries.py").read_text())
    (fn,) = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "networks_page"
    ]
    (filters,) = [
        n.value
        for n in ast.walk(fn)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "filters" for t in n.targets)
    ]
    keys = [k.value for k in filters.keys]
    assert "session_id" in keys and "pqc" in keys
    assert "state" not in keys


# --- PHASE 07.4: queries.pqc_posture (D-192, D-194, D-200, D-201, D-202) -------------


def _posture_session(con, key, nics, *, is_self_first=True):
    """One session of three constructed APs with CSV fields; returns (sid, bssids).

    The CSV fields are set with a literal UPDATE because ``_insert_ap``'s override
    dict has no privacy / cipher / auth keys. BSSIDs are built by ``synthetic_bssid``.
    """
    sid, _run = _seed_session_and_run(con, key)
    bssids = [synthetic_bssid(n) for n in nics]
    csv = [("WPA2", "CCMP", "PSK"), ("WPA2", "CCMP", "PSK"), ("OPN", "", "")]
    for i, (bssid, (privacy, cipher, auth)) in enumerate(zip(bssids, csv, strict=True)):
        _insert_ap(
            con, sid, bssid, "constructed", is_self=int(is_self_first and i == 0)
        )
        con.execute(
            "UPDATE ap_session SET privacy_raw = ?, cipher_raw = ?, auth_raw = ?"
            " WHERE session_id = ? AND bssid = ?",
            (privacy, cipher, auth, sid, bssid),
        )
    return sid, bssids


def _parse_side_tables(con, sid, bssids, cap_status="complete"):
    """A cap row, two beacon_ie rows (PMF required / capable, one TKIP group) and one
    handshake_count row for ``sid``. The third AP has no beacon_ie row."""
    con.execute(
        "INSERT INTO beacon_file (session_id, filename, kind, status) VALUES (?, ?, 'cap', ?)",
        (sid, f"s{sid}-01.cap", cap_status),
    )
    for bssid, group, mfpc, mfpr in (
        (bssids[0], "00-0F-AC:4", 1, 1),
        (bssids[1], "00-0F-AC:2", 1, 0),
    ):
        con.execute(
            "INSERT INTO beacon_ie (session_id, bssid, ie_kind, capability, rsn_group,"
            " rsn_pairwise, rsn_akm, rsn_mfpc, rsn_mfpr)"
            " VALUES (?, ?, 'rsn', 17, ?, '00-0F-AC:4', '00-0F-AC:2', ?, ?)",
            (sid, bssid, group, mfpc, mfpr),
        )
    con.execute(
        "INSERT INTO handshake_count (session_id, bssid, eapol_key_frames,"
        " eapol_other_frames, sae_commit_frames, sae_confirm_frames) VALUES (?, ?, 4, 0, 1, 1)",
        (sid, bssids[0]),
    )


def _build_posture_db(path, *, side_tables=True, cap_status="complete"):
    con = _blank_database(path)
    try:
        sid, bssids = _posture_session(con, "posture-a", (0x40, 0x41, 0x42))
        if side_tables:
            prowl_beacons.ensure_schema(con)
            _parse_side_tables(con, sid, bssids, cap_status)
        con.commit()
    finally:
        con.close()
    return path, sid


def _validated(payload):
    from backend import schemas

    # WR-05: the payload carries its own name and local start; nothing is added.
    return schemas.PqcPosture(**payload)


def test_pqc_posture_on_a_constructed_parsed_session(tmp_path):
    db, sid = _build_posture_db(tmp_path / "posture.db")
    out = queries.pqc_posture(str(db), sid)
    assert list(out)[:13] == [
        "session_id",
        "name",
        "local_start",
        "collector_kind",
        "aps",
        "self_aps",
        "beacons",
        "truncated",
        "unread_caps",
        "rounding",
        "wpa_without_cipher_is_broken",
        "pqc_safe_allowlist_size",
        "card_order",
    ]
    assert out["session_id"] == sid
    assert out["aps"] == 3
    assert out["self_aps"] == 1
    assert out["beacons"] == "parsed"
    assert out["truncated"] is False
    assert out["unread_caps"] is False
    assert out["pmf"]["state"] == "parsed"
    assert out["captured"]["state"] == "parsed"
    counts = {r["bucket"]: r["count"] for r in out["buckets"]}
    assert counts[pqc.PQC_BUCKETS[0]] == 1
    assert counts[pqc.PQC_BUCKETS[2]] == 2
    pmf = {r["key"]: r["count"] for r in out["pmf"]["rows"]}
    assert (pmf["required"], pmf["capable"], pmf["no_beacon"]) == (1, 1, 1)
    # The beacon IE map is shared with the legacy card: the TKIP group cipher counts.
    legacy = {r["key"]: r["count"] for r in out["legacy_ciphers"]["rows"]}
    assert legacy["tkip_group_only"] == 1
    assert out["captured"]["eapol_key"] == {"frames": 4, "bssids": 1}
    assert out["captured"]["eapol_other"] == {"frames": 0, "bssids": 0}
    assert out["states"]["track_states"]["kind"] == "states"
    _validated(out)


def test_pqc_posture_pre71_database_is_not_parsed(tmp_path):
    db, sid = _build_posture_db(tmp_path / "pre71.db", side_tables=False)
    out = queries.pqc_posture(str(db), sid)
    assert out["beacons"] == "not_parsed"
    assert out["truncated"] is False
    assert out["pmf"]["rsn"] is None
    assert all(r["count"] is None for r in out["pmf"]["rows"])
    for cls in posture.FRAME_CLASSES:
        assert out["captured"][cls] == {"frames": None, "bssids": None}
    assert sum(r["count"] for r in out["buckets"]) == 3
    _validated(out)


@pytest.mark.parametrize(
    ("status", "truncated"), [("truncated", True), ("complete", False)]
)
def test_pqc_posture_truncated_cap_flag(tmp_path, status, truncated):
    db, sid = _build_posture_db(tmp_path / f"{status}.db", cap_status=status)
    out = queries.pqc_posture(str(db), sid)
    assert out["truncated"] is truncated
    assert out["beacons"] == "parsed"


def test_pqc_posture_catches_ambiguity_for_the_state_card_only(tmp_path):
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")
    with sqlite3.connect(db) as con:
        sid = con.execute("SELECT id FROM session").fetchone()[0]
    out = queries.pqc_posture(str(db), sid)
    rows = {r["key"]: r["count"] for r in out["states"]["rows"]}
    assert rows["ambiguous"] == 1
    assert "state" not in rows
    assert [r["bucket"] for r in out["buckets"]] == list(pqc.PQC_BUCKETS)
    assert sum(r["count"] for r in out["buckets"]) == 1
    _validated(out)


def test_pqc_posture_reads_constant_at_call_time(tmp_path, monkeypatch):
    db, sid = _build_posture_db(tmp_path / "flag.db")
    assert queries.pqc_posture(str(db), sid)["wpa_without_cipher_is_broken"] is True
    monkeypatch.setattr(pqc, "WPA_WITHOUT_CIPHER_IS_BROKEN", False)
    out = queries.pqc_posture(str(db), sid)
    assert out["wpa_without_cipher_is_broken"] is False
    assert len(out["broken"]["rows"]) == 3


def test_pqc_posture_unparsed_session_in_parsed_db(tmp_path):
    """RESEARCH Pitfall 4: side tables exist, but THIS session was never parsed."""
    db = tmp_path / "two.db"
    con = _blank_database(db)
    try:
        sid_a, bssids_a = _posture_session(con, "posture-a", (0x40, 0x41, 0x42))
        sid_b, _ = _posture_session(con, "posture-b", (0x50, 0x51, 0x52))
        prowl_beacons.ensure_schema(con)
        _parse_side_tables(con, sid_a, bssids_a)
        con.execute(
            "INSERT INTO beacon_file (session_id, filename, kind, status)"
            " VALUES (?, 'b-01.cap', 'cap', 'skipped_stub')",
            (sid_b,),
        )
        con.commit()
    finally:
        con.close()
    a = queries.pqc_posture(str(db), sid_a)
    b = queries.pqc_posture(str(db), sid_b)
    assert a["beacons"] == "parsed"
    assert a["captured"]["eapol_key"]["frames"] == 4
    assert b["beacons"] == "not_parsed"
    assert b["pmf"]["state"] == "not_parsed"
    assert all(r["count"] is None for r in b["pmf"]["rows"])
    assert b["captured"]["state"] == "not_parsed"
    for cls in posture.FRAME_CLASSES:
        assert b["captured"][cls] == {"frames": None, "bssids": None}
    _validated(b)


def test_pqc_posture_missing_session_is_none(tmp_path):
    db, sid = _build_posture_db(tmp_path / "missing.db")
    assert queries.pqc_posture(str(db), sid + 99) is None
    assert queries.pqc_posture(str(tmp_path / "absent.db"), 1) is None


# --- 11-02 D-313: summary() counts the sessions that have no GPS track ---------


def _tracked_and_trackless_db(dest):
    """One synthetic session WITH a track and one WITHOUT, both through the real ingest.

    The trackless folder is ``build_session_folder_without_track``'s, named as its
    files are named (the builder's prefix trap), and the AP arm below proves the
    second ingest was not the silent empty one.
    """
    dest = pathlib.Path(dest)
    db = dest / "mixed.db"
    engine.ingest_session(str(db), str(build_synthetic_folder(dest / "synth")), "synth")
    notrack = build_session_folder_without_track(dest / "notrack")
    engine.ingest_session(str(db), str(notrack), "notrack")
    with sqlite3.connect(db) as con:
        rows = con.execute(
            "SELECT s.has_track, (SELECT count(*) FROM ap_session a WHERE a.session_id = s.id)"
            " FROM session s ORDER BY s.id"
        ).fetchall()
    assert [r[0] for r in rows] == [1, 0], f"has_track per session is {rows}"
    assert all(r[1] > 0 for r in rows), f"an ingest came back empty: {rows}"
    return db


def test_summary_sessions_without_track_is_zero_when_empty(tmp_path):
    """D-313 / D-08: a derived zero on all three empty shapes, never ``None``."""
    assert queries.summary(str(tmp_path / "absent.db"))["sessions_without_track"] == 0
    schemad = tmp_path / "schemad.db"
    _blank_database(schemad).close()
    out = queries.summary(str(schemad))
    assert out["sessions_without_track"] == 0
    assert len(out) == 13, f"summary() returned {sorted(out)}"


def test_summary_counts_the_trackless_session(tmp_path):
    """One tracked plus one trackless session -> exactly 1 (D-313)."""
    db = _tracked_and_trackless_db(tmp_path)
    out = queries.summary(str(db))
    assert (out["sessions"], out["sessions_without_track"]) == (2, 1)


def test_summary_schema_refuses_null_sessions_without_track():
    """The field is a non-nullable int with no default: ``None`` and absence both fail."""
    from pydantic import ValidationError

    from backend import schemas

    base = dict(queries._empty_summary())
    base["sessions_without_track"] = None
    with pytest.raises(ValidationError):
        schemas.Summary(**base)
    base.pop("sessions_without_track")
    with pytest.raises(ValidationError):
        schemas.Summary(**base)


def test_unreadable_start_is_unknown_not_a_crash():
    """CR-01: a hand-written .meta start= that won't parse reads as unknown (None)."""
    assert queries.local_start("garbage", -240) is None
    assert queries.local_start("   ", -240) is None
    assert queries.local_start("2025-01-01T10:00:00", -240) == "2025-01-01T06:00:00"
    assert queries.duration_s("garbage", "2025-01-01T11:00:00Z") is None
    assert queries.duration_s("2025-01-01T10:00:00", "2025-01-01T11:00:00Z") is None
    assert queries.duration_s("2025-01-01T10:00:00Z", "2025-01-01T11:00:00Z") == 3600.0
