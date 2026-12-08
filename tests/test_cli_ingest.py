"""The `prowl` CLI gate: every pinned figure the command must reproduce.

Every number here was measured against this repository's own ``.venv`` and the
``fixtures/`` ref-drive capture, by running the engine directly and then the CLI over
the same folder. If one of these tests fails, the number is the ground truth and
the code is what changed: investigate the change, never "fix" the failure by
editing the expected value. Every assertion is exact equality, one test per
metric so the failure names the metric, and percentages are compared at the one
decimal place the engine rounds to.

Every CLI assertion reads either the parsed ``--json`` object or the database
itself (D-03 / D-34). Nothing here asserts on report prose, so rewording a report
line can never turn an ENG-03 test red -- and, more importantly, a flag that is
parsed but never honoured can never pass by printing that it was honoured.

No capture-derived identifier appears in this file: no ESSID, no BSSID, no client
MAC, no coordinate. Where a value from the capture is needed it is selected by
RULE at runtime and bound as a SQL parameter (T-02-09). The ref-drive session
name and stamp are read from ``REF`` (the gitignored local file, D-778); they are
session identifiers, not capture-derived identifiers.
"""

import ast
import json
import os
import pathlib
import shutil
import socket
import sqlite3
import subprocess
import sys

import codescan
import pytest
from conftest import (
    REPO,
    SYNTH_STAMP,
    build_synthetic_folder,
    build_two_session_db,
    run_prowl,
)

import cli
import engine


def _scalar(db, sql, params=()):
    """Run a one-value query against ``db`` over its own short-lived connection."""
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchone()[0]
    finally:
        con.close()


def _session_id(db, session_key):
    """The ``session.id`` holding ``session_key``, with the key BOUND (T-01-01)."""
    return _scalar(db, "SELECT id FROM session WHERE session_key = ?", (session_key,))


def _session_keys(db):
    """Every ``session_key`` in ``db``; ``[]`` when the database was never created.

    A rejection at the CLI boundary must leave NO database, but "no file" and "a
    file holding no session" are both acceptable outcomes and only one of them can
    be queried. Collapsing them here lets a test assert the thing that matters --
    which identities exist -- rather than asserting file absence, which a future
    change that creates the database earlier would turn red for no security reason.
    """
    db = pathlib.Path(db)
    if not db.exists():
        return []
    con = sqlite3.connect(db)
    try:
        present = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
        if not present:
            return []
        return [row[0] for row in con.execute("SELECT session_key FROM session")]
    finally:
        con.close()


# --- baseline reproduction through the CLI (D-34, D-20, ENG-03) -------------


# --- console-script packaging (D-33, ENG-03) --------------------------------


def test_console_script_runs_from_a_foreign_cwd(tmp_path):
    """The installed `prowl` script resolves `import cli` from any directory.

    The FOREIGN cwd is the entire point. From the repository root ``import cli``
    succeeds on the current directory alone, so a run rooted there passes even
    when ``pyproject.toml``'s ``py-modules`` entry is missing -- the exact gap that
    would hand every real operator a ``ModuleNotFoundError``. This fails if
    ``py-modules``, the ``[project.scripts]`` entry, or the editable install goes
    away. It does NOT cover any ingest behaviour.
    """
    res = run_prowl("--help", cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert "ModuleNotFoundError" not in res["stderr"]
    assert "Traceback" not in res["stderr"]


def test_console_script_ingest_help_shows_the_engine_threshold_defaults(tmp_path):
    """`prowl ingest --help` prints the engine's own 120.0 / 90.0 / 1.6 (D-29).

    This fails if the CLI grows a second copy of a threshold default instead of
    importing it from ``engine.interpolate``, because then ``--help`` and the gate
    can disagree and the operator is told the wrong provenance. It pins the parser
    only; ``-k thresholds_default`` pins the same three values at the behaviour.
    """
    res = run_prowl("ingest", "--help", cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    for shown in ("120.0", "90.0", "1.6"):
        assert shown in res["stdout"]


# --- session-name derivation (D-32) -----------------------------------------


def test_name_derivation_with_no_meta_demands_an_explicit_name(tmp_path):
    """A folder with no stamped `.meta` raises a CliError naming `--name`.

    This fails if the error stops telling the operator how to proceed; the legacy
    single-file session path has no ``.meta`` at all, and ``--name`` is the whole
    remedy. It does NOT assert the message's wording beyond that one flag.
    """
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(cli.CliError) as excinfo:
        cli.derive_name(str(empty))
    assert "--name" in str(excinfo.value)


def test_name_derivation_with_two_sessions_lists_both_candidates(tmp_path):
    """Two differently-named `.meta` files raise a CliError listing BOTH names.

    This fails if the derivation silently picks one -- which would attach a
    capture to the wrong session identity, the single worst outcome available
    here. Listing both is what lets the operator choose. It does NOT cover the
    ``--name`` override that resolves the ambiguity; the next test does.
    """
    folder = tmp_path / "two"
    folder.mkdir()
    (folder / f"alpha-{SYNTH_STAMP}.meta").write_text("")
    (folder / f"beta-{SYNTH_STAMP}.meta").write_text("")
    with pytest.raises(cli.CliError) as excinfo:
        cli.derive_name(str(folder))
    message = str(excinfo.value)
    assert "alpha" in message
    assert "beta" in message


def test_name_derivation_is_overridden_by_the_name_flag(tmp_path):
    """`--name` resolves a folder whose derivation is ambiguous, and ingests it.

    The proof is the pair: the same folder without ``--name`` exits 2 because two
    stamped ``.meta`` stems are present, and with ``--name alpha`` exits 0 with
    ``alpha``'s session_key stored. Passing a name that derivation would have
    produced anyway proves nothing -- it cannot distinguish an honoured override
    from an ignored one. This does NOT cover name validation, which is the group
    below.
    """
    folder = build_synthetic_folder(tmp_path / "amb", name="alpha")
    (folder / f"beta-{SYNTH_STAMP}.meta").write_text("")
    db = tmp_path / "override.db"

    ambiguous = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert ambiguous["returncode"] == 2
    assert not db.exists()

    named = run_prowl(
        "ingest", folder, "--name", "alpha", "--db", db, "--json", cwd=tmp_path
    )
    assert named["returncode"] == 0, named["stderr"]
    assert named["json"]["session_key"] == f"alpha-{SYNTH_STAMP}"


# --- session-name validation before any glob (D-40, AR-01 / T-01-02) --------


# --- folder validation before any glob (CR-01, D-40, T-02-23) ---------------


def test_folder_operand_resolves_elsewhere_is_refused(tmp_path):
    """A bracketed folder holding real files never ingests a sibling's bytes.

    ``glob`` expands magic in every path component, so a literal directory named
    ``brack[A]`` is resolved against the filesystem before the file pattern is
    applied and ``brackA`` is what the engine reads. This is the wrong-bytes half of
    CR-01: the operator names one folder and another folder's capture lands under
    the named folder's identity.

    The mutation this fails under is removing the ``validate_folder(args.folder)``
    call from ``cmd_ingest``: a ``decoy-`` session then lands at exit 0. The
    assertions are the exit code AND the set of ``session_key`` values, so a partial
    mutation that changes only the exit code is caught too. It does NOT cover the
    engine's own globs -- ``engine/ingest.py`` still interpolates the path unescaped;
    this is the CLI boundary only, and Phase 3's ``POST /ingest`` owes the same
    check.
    """
    wanted = build_synthetic_folder(tmp_path / "brack[A]", name="wanted")
    build_synthetic_folder(tmp_path / "brackA", name="decoy")
    # The setup itself must not be the reason the command failed.
    assert len(list(wanted.iterdir())) == 10
    db = tmp_path / "elsewhere.db"

    res = run_prowl("ingest", wanted, "--db", db, "--json", cwd=tmp_path)

    assert res["returncode"] == cli.EXIT_USAGE
    assert "Traceback" not in res["stderr"]
    assert isinstance(res["json"], dict)
    assert "error" in res["json"]
    assert _session_keys(db) == []


def test_folder_operand_empty_sibling_is_refused(tmp_path):
    """A bracketed folder resolving to an EMPTY sibling never exits 0 with no rows.

    The reviewer measured this half separately because ``derive_name`` accidentally
    masks the other one: with no ``--name`` its own ``*.meta`` glob also misses and
    raises. With ``--name`` supplied -- the path docs/user-guide.md#ingesting-a-session-with-the-cli documents for legacy
    single-file sessions -- the name operand resolves, only the folder operand is
    hostile, and the engine reported ``runs: 0, files: 0, sightings: 0`` at exit 0
    while ten real capture files sat unread in the named directory.

    The mutation this fails under is removing the ``validate_folder(args.folder)``
    call from ``cmd_ingest``: a zero-row session then lands at exit 0. Both the exit
    code and the absence of any session row are asserted.
    """
    wanted = build_synthetic_folder(tmp_path / "brack[A]", name="wanted")
    (tmp_path / "brackA").mkdir()
    assert len(list(wanted.iterdir())) == 10
    db = tmp_path / "empty_sibling.db"

    res = run_prowl(
        "ingest", wanted, "--name", "wanted", "--db", db, "--json", cwd=tmp_path
    )

    assert res["returncode"] == cli.EXIT_USAGE
    assert "Traceback" not in res["stderr"]
    assert isinstance(res["json"], dict)
    assert "error" in res["json"]
    assert _session_keys(db) == []


@pytest.mark.parametrize(
    "hostile",
    ["q?dir", "star*dir"],
    ids=["question", "star"],
)
def test_folder_operand_rejects_the_whole_metacharacter_class(tmp_path, hostile):
    """``?`` and ``*`` in a folder are refused too: the rule is a character class.

    Without these rows the guard would be indistinguishable from a special case for
    ``[``, which is only the character the reviewer happened to reproduce with. Fails
    under the same mutation -- removing the ``validate_folder(args.folder)`` call --
    and does NOT assert anything about which directory a glob would have resolved
    to; the two tests above own that.
    """
    folder = build_synthetic_folder(tmp_path / hostile, name="wanted")
    db = tmp_path / "class.db"

    res = run_prowl(
        "ingest", folder, "--name", "wanted", "--db", db, "--json", cwd=tmp_path
    )

    assert res["returncode"] == cli.EXIT_USAGE
    assert "error" in res["json"]


# --- session identity vs operator intent (CR-04, D-23, D-32, T-02-24) -------


def test_meta_identity_mismatch_is_refused_on_both_paths(tmp_path):
    """A mislabeled ``.meta`` can neither delete nor rename an unrelated session.

    The measured CR-04 destruction: folder ``B`` whose ``.meta`` declares
    ``session_id=keepme-<stamp>`` ran with ``--replace``, deleted session ``keepme``
    and re-inserted a row carrying ``keepme``'s ``session_key`` and its OWN ``name``.
    The ``name`` column is the assertion that matters -- a delete-then-reinsert leaves
    the ``session`` count at 1, so a count check alone passes on a destroyed session.

    The mutation this fails under is removing the ownership clause from
    ``reconcile_session_identity`` while keeping the charset clause: the ``--replace``
    row then fails on ``name == "keepme"`` and the plain row fails on the ``session``
    count. Both invocations are asserted because the inconsistent row lands on the
    non-``--replace`` path too. This does NOT cover CR-03: a correctly targeted
    ``--replace`` whose re-ingest raises still loses the session, and plan 02-08 owns
    that.
    """
    keep = build_synthetic_folder(tmp_path / "A", name="keepme")
    db = tmp_path / "id.db"
    seeded = run_prowl("ingest", keep, "--db", db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == 0, seeded["stderr"]

    before_sessions = _scalar(db, "SELECT count(*) FROM session")
    before_key = _scalar(db, "SELECT session_key FROM session")
    before_name = _scalar(db, "SELECT name FROM session")
    before_ap_session = _scalar(db, "SELECT count(*) FROM ap_session")
    before_sightings = _scalar(db, "SELECT count(*) FROM sighting")
    assert before_sessions == 1
    assert before_name == "keepme"

    # A mislabeled collector folder: ONLY the session_id= line is rewritten, every
    # other .meta key and every on-disk filename is left alone.
    other = build_synthetic_folder(tmp_path / "B", name="other")
    meta = other / f"other-{SYNTH_STAMP}.meta"
    lines = meta.read_text(encoding="utf-8").splitlines(keepends=True)
    rewritten = [
        f"session_id=keepme-{SYNTH_STAMP}\n" if line.startswith("session_id=") else line
        for line in lines
    ]
    assert rewritten != lines, "the .meta carried no session_id= line to mislabel"
    meta.write_text("".join(rewritten), encoding="utf-8")

    for extra in (("--replace",), ()):
        res = run_prowl("ingest", other, "--db", db, "--json", *extra, cwd=tmp_path)
        assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
        assert "Traceback" not in res["stderr"]
        assert f"keepme-{SYNTH_STAMP}" in res["json"]["error"]
        assert "other" in res["json"]["error"]
        assert _scalar(db, "SELECT count(*) FROM session") == before_sessions
        assert _scalar(db, "SELECT session_key FROM session") == before_key
        assert _scalar(db, "SELECT name FROM session") == "keepme"
        assert _scalar(db, "SELECT count(*) FROM ap_session") == before_ap_session
        assert _scalar(db, "SELECT count(*) FROM sighting") == before_sightings


def test_session_key_belongs_to_its_name(two_session_db):
    """No ``session`` row holds a key that does not describe its own ``name``.

    Stated as a table-wide RULE, in SQL with the value bound by SQL rather than
    interpolated, so it holds for rows this test never created -- which is the only
    form in which the relationship ``engine/schema.sql``'s comment states
    (``{REF.name}-{REF.stamp}`` / ``{REF.name}``) is actually enforceable.
    The second assertion is mandatory: the invariant is vacuously true over an empty
    table, so a database that failed to build would otherwise pass.

    This is NOT coverage on its own, and that is deliberate. Under the mutation that
    removes the ownership clause from ``reconcile_session_identity`` this test still
    passes, because both sessions here are legitimate -- only
    ``test_meta_identity_mismatch_is_refused_on_both_paths`` goes red. The pair is the
    coverage: one proves the rule is enforced at the boundary, this one proves the
    table can never hold a row that violates it.
    """
    db = two_session_db["db"]
    assert _scalar(db, "SELECT count(*) FROM session") == 2
    assert (
        _scalar(
            db,
            "SELECT count(*) FROM session"
            " WHERE session_key <> name AND session_key NOT LIKE name || '-%'",
        )
        == 0
    )


# --- two sessions in one database (D-22, D-19, D-28, D-20) ------------------


def test_accumulation_holds_two_sessions_with_ref_drives_counts_unchanged(two_session_db):
    """ref-drive and a second session accumulate in one database with no schema error.

    This fails if ``engine/schema.sql`` loses an ``IF NOT EXISTS`` (the second
    ingest then dies on ``table session already exists``). The schema seeds no
    self-AP rows (D-712), so the allowlist holds exactly the distinct names in the
    ``PROWL_SELF_APS`` files the two ingests read, and a reintroduced schema seed
    breaks that equality. ref-drive's own counts are read back
    ``session_id``-filtered, so the test would also catch a second ingest bleeding
    rows into the first session. It does NOT cover ``--replace``.
    """
    db = two_session_db["db"]
    first, second = two_session_db["first"], two_session_db["second"]
    assert (first["returncode"], second["returncode"]) == (0, 0), second["stderr"]
    assert _scalar(db, "SELECT count(*) FROM session") == 2

    ref_id = _session_id(db, two_session_db["first_key"])
    assert {
        "aps": _scalar(
            db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (ref_id,)
        ),
        "sightings": _scalar(
            db, "SELECT count(*) FROM sighting WHERE session_id = ?", (ref_id,)
        ),
        "positioned_track": _scalar(
            db,
            "SELECT count(*) FROM sighting WHERE session_id = ?"
            " AND pos_source = 'track'",
            (ref_id,),
        ),
    } == {"aps": 2604, "sightings": 5578, "positioned_track": 4853}

    # D-712: the rows come only from the PROWL_SELF_APS files the ingests read (the
    # first reads the builder's invented self-AP file; the second reads the session's
    # empty file). Compared without printing a name.
    expected = set(cli._read_self_aps(two_session_db["self_aps"])) | set(
        cli._read_self_aps(os.environ[cli.SELF_APS_ENV])
    )
    con = sqlite3.connect(db)
    try:
        rows = {r[0] for r in con.execute("SELECT essid FROM self_ap_allowlist")}
    finally:
        con.close()
    same = rows == expected
    assert same, (
        f"self_ap_allowlist holds {len(rows)} rows; the self-AP files list"
        f" {len(expected)} distinct names (D-712: the schema seeds none)"
    )
    assert _scalar(db, "SELECT count(*) FROM self_ap_allowlist") == len(expected)


def test_accumulation_warns_that_the_second_ingest_re_walked_the_first(two_session_db):
    """The D-28 cross-session warning is absent on the first ingest, present on the second.

    Both halves are asserted because presence alone is satisfied by a CLI that
    warns unconditionally, which tells the operator nothing. This is the only
    sampling of D-28 in the phase, and the warning is its entire mitigation:
    ``interpolate_positions`` loops every ``has_track = 1`` session and its final
    queries carry no ``session_id`` filter, so a second ingest silently recomputes
    every earlier session's positions at these thresholds. The match is on the
    stable part of the wording plus the count, not the whole sentence, so the
    realpath and the advisory tail can be reworded. It does NOT cover the
    ``--no-interpolate`` case, where no pass runs and no warning is owed.
    """
    assert "re-walked" not in two_session_db["first"]["stderr"]
    assert (
        "re-walked 1 other track-bearing session"
        in two_session_db["second"]["stderr"]
    )


def test_accumulation_moves_db_wide_figures_while_ref_drives_own_hold(two_session_db):
    """A second session moves the DB-wide block and leaves the session block alone (D-20).

    Measured on the invented pair (D-783): DB-wide ``sightings`` grow by the small
    session's 5 and ``ap_estimates`` by its 1, while the first session's own
    ``session_id``-filtered sighting count holds. This fails if a DB-wide figure is ever printed or serialised as though
    it belonged to the session just ingested (T-02-15), which is the failure this
    project's core value cannot tolerate. With ONE session in the database the two
    blocks are numerically identical, so a single-session test of the split
    measures nothing -- that is why this lives with the accumulation fixture.
    """
    first, second = two_session_db["first"], two_session_db["second"]
    assert (
        first["json"]["db_totals"]["sightings"],
        first["json"]["db_totals"]["ap_estimates"],
    ) == (5578, 2281)
    assert (
        second["json"]["db_totals"]["sightings"],
        second["json"]["db_totals"]["ap_estimates"],
    ) == (5583, 2282)

    ref_id = _session_id(two_session_db["db"], two_session_db["first_key"])
    assert (
        _scalar(
            two_session_db["db"],
            "SELECT count(*) FROM sighting WHERE session_id = ?",
            (ref_id,),
        )
        == 5578
    )


# --- schema-version guard (D-21, T-02-08) -----------------------------------


def _stamp_user_version(db, version):
    """Stamp ``PRAGMA user_version`` on ``db``, as a future schema revision would.

    ``PRAGMA`` takes no bound parameter, so the version is formatted in; it is an
    ``int`` from this module's own literals and never from input.
    """
    con = sqlite3.connect(db)
    try:
        con.execute(f"PRAGMA user_version = {int(version)}")
    finally:
        con.close()


def test_schema_version_unknown_is_refused_and_nothing_is_ingested(tmp_path):
    """A database stamped with an unknown `user_version` is refused before the engine runs.

    This fails if the guard moves after ``ingest_session``, where it is useless:
    ``schema.sql`` re-stamps ``user_version`` on every call, so once the engine has
    run a downgrade is undetectable. The unchanged session count is what proves
    the read happened first -- an ``IF NOT EXISTS`` schema would otherwise append
    to a future-shaped table and half-populate it (T-02-08). It does NOT cover the
    two versions that must proceed; those are the next two tests.
    """
    db = tmp_path / "stamped.db"
    alpha = build_synthetic_folder(tmp_path / "alpha", name="alpha")
    beta = build_synthetic_folder(tmp_path / "beta", name="beta")
    seeded = run_prowl("ingest", alpha, "--db", db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == 0, seeded["stderr"]

    _stamp_user_version(db, 99)
    refused = run_prowl("ingest", beta, "--db", db, "--json", cwd=tmp_path)
    assert refused["returncode"] != 0
    error = refused["json"]["error"]
    assert "99" in error
    assert f"v{cli.SCHEMA_VERSION}" in error
    assert _scalar(db, "SELECT count(*) FROM session") == 1


def test_schema_version_zero_proceeds(tmp_path):
    """A database carrying `user_version = 0` ingests, and is stamped on the way out.

    Zero means fresh-or-pre-stamp, not unknown: every database this project
    created before the version stamp existed -- including the scratch database an
    early README documented, accepted as T-01-12 / AR-06 -- carries 0. This test is the
    reason the guard is a MEMBERSHIP test against zero and the known version
    rather than a bare inequality against the known version; an inequality would
    reject all of them and this test is what catches that rewrite.

    Since WR-02 it also pins the BOUNDARY of the shape check: a ``v == 0`` database
    with no ``session`` table proceeds, which is AR-06 / T-01-12, and must never be
    collapsed into the drift refusal below it.
    """
    db = tmp_path / "legacy.db"
    con = sqlite3.connect(db)
    try:
        con.execute("CREATE TABLE legacy_marker (x)")
        con.commit()
        assert con.execute("PRAGMA user_version").fetchone()[0] == 0
    finally:
        con.close()

    folder = build_synthetic_folder(tmp_path / "alpha", name="alpha")
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    assert _scalar(db, "SELECT count(*) FROM session") == 1
    assert _scalar(db, "PRAGMA user_version") == cli.SCHEMA_VERSION


def test_schema_version_current_proceeds_and_accumulates(tmp_path):
    """A database already at the current `user_version` accepts a further session.

    This fails if the guard rejects the version it stamps -- an off-by-one in the
    membership test, or a bump of ``schema.sql``'s tail PRAGMA without bumping
    ``cli.SCHEMA_VERSION``, which would make every warm database unusable. It does
    NOT re-assert the accumulation counts; the D-22 group owns those.
    """
    db = tmp_path / "current.db"
    alpha = build_synthetic_folder(tmp_path / "alpha", name="alpha")
    beta = build_synthetic_folder(tmp_path / "beta", name="beta")
    first = run_prowl("ingest", alpha, "--db", db, "--json", cwd=tmp_path)
    assert first["returncode"] == 0, first["stderr"]
    assert _scalar(db, "PRAGMA user_version") == cli.SCHEMA_VERSION

    second = run_prowl("ingest", beta, "--db", db, "--json", cwd=tmp_path)
    assert second["returncode"] == 0, second["stderr"]
    assert _scalar(db, "SELECT count(*) FROM session") == 2
    assert _scalar(db, "PRAGMA user_version") == cli.SCHEMA_VERSION


def _drifted_pre_stamp_db(db, kind):
    """Build a `user_version = 0` database that already holds PROWL tables, drifted.

    Two shapes, because they reach the WR-02 harm by different routes and only the
    second one launders:

    ``missing_columns``  a hand-written GENUINE SUBSET of the real `session` shape --
        the real column names, three of them, the rest absent, which is what a
        pre-stamp database written before later columns landed looks like. Nothing
        else in it. Without the guard the engine's own INSERT fails on a missing
        column, so this shape reaches a refusal either way and it is the MESSAGE that
        distinguishes the two.
    ``extra_column``     the REAL `schema.sql` applied, then one extra column added to
        `session`, then the stamp reset to 0. Without the guard this one ingests
        cleanly at exit 0 and `schema.sql`'s tail PRAGMA stamps it 1 -- the actual
        laundering WR-02 describes, and the shape that makes the `user_version == 0`
        assertion load-bearing.

    The `extra_column` shape is built by APPLYING `engine/schema.sql`, never by
    restating it, so no second copy of the schema can drift; and it deliberately does
    not call `cli.expected_table_columns()`, which would make the test self-referential
    against the very function under test.
    """
    con = sqlite3.connect(db)
    try:
        if kind == "missing_columns":
            con.execute(
                "CREATE TABLE session (id INTEGER PRIMARY KEY,"
                " session_key TEXT UNIQUE NOT NULL, name TEXT)"
            )
        else:
            con.executescript((REPO / "engine" / "schema.sql").read_text())
            con.execute("ALTER TABLE session ADD COLUMN legacy_note TEXT")
        con.commit()
    finally:
        con.close()
    _stamp_user_version(db, 0)
    assert _scalar(db, "PRAGMA user_version") == 0


@pytest.mark.parametrize("kind", ["missing_columns", "extra_column"])
def test_schema_version_zero_with_drifted_tables_is_refused(tmp_path, kind):
    """A pre-stamp database whose PROWL tables drifted is refused, and stays unstamped.

    WR-02. `user_version = 0` used to be accepted on the STAMP alone, so a genuinely
    old database whose table shape had drifted was appended to at whatever shape it
    had -- D-19's `IF NOT EXISTS` makes `executescript` SKIP a drifted table -- and
    then permanently stamped `1` by `schema.sql`'s tail PRAGMA. After that the guard
    reported it as current and the only evidence it was never validated was gone.

    The `PRAGMA user_version == 0` assertion is what distinguishes this from an
    ordinary refusal: a fix that refuses but stamps anyway has consumed the evidence
    that makes the refusal diagnosable.

    MUTATION, performed and recorded rather than predicted -- removing the shape
    comparison from `cli.check_schema_version` does NOT produce one signature, it
    produces two, which is why both rows exist:

    * `extra_column` fails the exit-code assertion (0, not `EXIT_USAGE`), the
      `user_version == 0` assertion (1, laundered) and the session-count assertion
      (1, appended) -- three independent failures, and the full WR-02 harm.
    * `missing_columns` fails ONLY the message assertions. It still exits
      `EXIT_USAGE` and its `user_version` is still 0, because the engine's own INSERT
      raises `no such column: has_track` and plan 02-08's `main()` boundary turns that
      into a clean structural refusal whose uncommitted connection rolls the schema
      back. That is a real refusal, but it names a column instead of naming the
      drifted database, and it arrives from the engine rather than before it -- so on
      this row the mutation detector is the `"session"` / `"fresh"` message pair, NOT
      the exit code or the stamp. Stated because the plan predicted the
      `extra_column` signature for both rows, and on this tree that is false.

    Does NOT cover: drift in a table OTHER than `session`. The loop in
    `check_schema_version` covers every table in `expected_table_columns()` by
    construction, but no row here exercises one of the other ten.
    """
    db = tmp_path / "drift.db"
    _drifted_pre_stamp_db(db, kind)

    folder = build_synthetic_folder(tmp_path / "alpha", name="alpha")
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "Traceback" not in res["stderr"]
    error = res["json"]["error"]
    assert "session" in error
    assert "fresh" in error
    # The evidence survives the refusal: still never validated, still unstamped.
    assert _scalar(db, "PRAGMA user_version") == 0
    assert _scalar(db, "SELECT count(*) FROM session") == 0


# --- structural database failures and the D-35 tier boundary (CR-02, T-02-25) ---


def _structural_db_target(tmp_path, kind):
    """Build a `--db` target that makes `sqlite3.connect` raise before any engine call.

    Two shapes, both `sqlite3.Error` subclasses and both deterministic -- no lock
    contention and no timeout is needed to reproduce CR-02:

    * ``not_a_database`` -- a regular file holding non-database bytes, which
      raises ``sqlite3.DatabaseError: file is not a database``.
    * ``is_a_directory`` -- a directory, which raises
      ``sqlite3.OperationalError: unable to open database file``.
    """
    if kind == "not_a_database":
        target = tmp_path / "bad.db"
        target.write_text("not a database\n")
    else:
        target = tmp_path / "bad_dir.db"
        target.mkdir()
    return target


@pytest.mark.parametrize("kind", ["not_a_database", "is_a_directory"])
def test_structural_db_error_lands_on_the_usage_tier(tmp_path, kind):
    """A database that cannot be opened exits EXIT_USAGE with a named cause, not exit 1 (CR-02).

    Two separate defects are asserted here, and the exit code is the one that
    matters more. Python's default exit code for an uncaught exception is 1, and
    D-35 defines 1 as ``EXIT_DATA_QUALITY`` -- "the session landed, with
    warnings". Before this fix, five of the CLI's six sqlite3 call sites ran
    outside any handler, so "database is locked" and "file is not a database"
    both surfaced as a traceback at exit 1, and a wrapper script branching on the
    D-35 tiers read them as a successful ingest of a degraded capture. That
    inverts the meaning of the tier this phase exists to establish, which is why
    ``!= cli.EXIT_DATA_QUALITY`` is asserted on its own line rather than being
    left implied by ``== cli.EXIT_USAGE``.

    The second defect is the ``--json`` half: on this path the CLI previously
    printed NOTHING to stdout, so a caller parsing the D-34 contract got an empty
    string. The object need not carry the four success keys -- a database-level
    failure may never have reached a session -- but it must parse and it must
    carry ``error``, and the error must name the cause class rather than being a
    bare failure.

    The folder handed in would ingest cleanly against a good database, so nothing
    but the ``--db`` target distinguishes this run from a passing one.

    MUTATION this test fails under: remove the ``except sqlite3.Error`` handler
    from ``cli.main``. The process then exits 1 with a traceback and empty
    stdout, failing the exact-code assertion, the tier assertion, the traceback
    assertion and both JSON assertions independently.

    NOT covered: a database that becomes corrupt or locked *during* the engine's
    own transaction. ``cmd_ingest``'s inner ``sqlite3.Error`` wrap owns that case
    and adds the session name and the database realpath to the message, which
    this outer boundary cannot.
    """
    folder = build_synthetic_folder(tmp_path / "ok", name="ok")
    target = _structural_db_target(tmp_path, kind)

    res = run_prowl("ingest", folder, "--db", target, "--json", cwd=tmp_path)

    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert res["returncode"] != cli.EXIT_DATA_QUALITY, (
        "exit 1 is EXIT_DATA_QUALITY -- 'the session landed, with warnings'. A "
        "structural database failure returning it makes a wrapper script "
        "branching on the D-35 tiers read an unopenable database as a "
        "successful ingest of a degraded capture."
    )
    assert "Traceback" not in res["stderr"], res["stderr"]
    assert isinstance(res["json"], dict), res["stdout"]
    assert "error" in res["json"], res["json"]
    assert "database" in res["json"]["error"], res["json"]["error"]


def test_data_quality_tier_has_one_source():
    """`EXIT_DATA_QUALITY` has exactly one USE in `cli.py`, and it is in `cmd_ingest`.

    This exists to stop a future handler routing a structural failure onto the
    data-quality tier -- the CR-02 defect in its general form. Two assertions,
    and the ast one is PRIMARY because it is about where the value is USED, which
    is the actual contract: every ``ast.Name`` node whose ``id`` is
    ``EXIT_DATA_QUALITY`` and whose ``ctx`` is ``ast.Load``. The module-level
    definition is a ``Store`` and is excluded by that filter, so the single
    remaining ``Load`` is ``cmd_ingest``'s final
    ``return EXIT_DATA_QUALITY if (warnings and args.strict) else EXIT_OK``. No
    comment and no docstring can affect an ast reader.

    The secondary text count goes through ``codescan.count_code_occurrences``
    SPECIFICALLY, and not through a filter that drops lines beginning with ``#``.
    That was the first form of this criterion and it was self-invalidating, as
    measured: the same commit that introduces this test also rewrites
    ``cli.main``'s DOCSTRING to state that ``EXIT_DATA_QUALITY`` is returned from
    exactly one place, and a docstring line does not start with ``#``. The
    comment-only filter therefore reads 3, and the only ways out are to drop a
    mandated docstring sentence or to nudge the expected integer. ``codescan``
    strips comments AND docstrings AND every other string literal, and nothing
    else.

    Both expected integers are a CONTRACT, to be revised deliberately with the
    reason recorded -- never nudged to turn a red test green. That is the D-37
    rule applied to counts rather than to hashes.

    NOT covered: a handler that returns the literal ``1`` instead of the
    constant. No occurrence count can see that, and neither can this ast filter;
    only a reader over ``ast.Return`` values would. That gap is why the
    behavioural ``-k structural_db_error`` rows assert against
    ``cli.EXIT_DATA_QUALITY`` on a real process exit code as well.
    """
    module = ast.parse((REPO / "cli.py").read_text())
    enclosing = {}
    for func in ast.walk(module):
        if isinstance(func, ast.FunctionDef):
            for node in ast.walk(func):
                enclosing.setdefault(id(node), func.name)

    loads = [
        node
        for node in ast.walk(module)
        if isinstance(node, ast.Name)
        and node.id == "EXIT_DATA_QUALITY"
        and isinstance(node.ctx, ast.Load)
    ]
    assert len(loads) == 1, [
        (enclosing.get(id(n), "<module>"), n.lineno) for n in loads
    ]
    assert enclosing.get(id(loads[0])) == "cmd_ingest"

    assert codescan.count_code_occurrences(REPO / "cli.py", "EXIT_DATA_QUALITY") == 2


# --- threshold gates (D-29, D-30, D-31, ENG-04) -----------------------------
#
# EVERY test in this section reads a database created by exactly ONE ingest at
# the gates under test. That is not hygiene, it is the difference between
# measuring the gate and measuring nothing: `interpolate_positions` selects only
# `pos_source = 'none'` rows and never downgrades, so thresholds RATCHET.
# Measured on a warm database at a tighter gate, `gaps_used` moves 4 -> 2 while
# `upgraded` stays 0 and `pct_interp` does not move at all. A test sampling only
# `gaps_used` concludes the tighter gate worked; a test sampling only `upgraded`
# concludes the flag is unwired. Both are wrong, so every test here asserts the
# gate counters AND a `session_id`-filtered row count read back from the database.


# --- re-ingest policy (ENG-05, D-23, D-26, D-35) -----------------------------


# The same four counts for ``build_two_session_db``'s invented large first session
# (D-783), its single-ingest baseline: what its `--replace` must restore.
INVENTED_LARGE_ROW_BASELINE = {
    "sightings": 5578,
    "aps": 2604,
    "clients": 600,
    "gps_fixes": 1293,
}


def _session_rows(db, session_key):
    """The four `REF_ROW_BASELINE` counts for one session, its id BOUND (T-01-01)."""
    sid = _session_id(db, session_key)
    return {
        "sightings": _scalar(
            db, "SELECT count(*) FROM sighting WHERE session_id = ?", (sid,)
        ),
        "aps": _scalar(
            db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (sid,)
        ),
        "clients": _scalar(
            db, "SELECT count(*) FROM client_session WHERE session_id = ?", (sid,)
        ),
        "gps_fixes": _scalar(
            db, "SELECT count(*) FROM gps_fix WHERE session_id = ?", (sid,)
        ),
    }


def test_strict_promotes_a_data_quality_warning_to_a_failure(tmp_path):
    """`--strict` turns a manifest mismatch into a non-zero exit; the default lands it (D-35).

    This fails if the two tiers are collapsed -- if `--strict` stops mattering, or
    if a data-quality warning starts failing by default. Both directions are
    asserted at their exact exit codes rather than as truthiness, because
    zero-versus-non-zero cannot tell `EXIT_DATA_QUALITY` apart from the
    `EXIT_USAGE` a structural failure returns, and D-35's whole content is that
    those are different tiers. The default run must ALSO leave the session row in
    the database: a capture with a real mid-drive GPS dropout or a truncated file
    is still a session worth reviewing, and it is only reviewable if it landed.
    `--strict` is for CI and scripts, where a silent warning is worse than a stop.

    The warning is MANUFACTURED, and deliberately not with `has_track = 0`, because
    `build_synthetic_folder` cannot produce any of D-35's three conditions on its
    own: (a) it writes twenty TPV lines yielding ten deduped fixes, so the session's
    `has_track` is 1 and the no-track condition never fires; (b) it writes one real
    `-01` run and one stub `-02` run, so `runs`/`stub_runs` is 2/1 and the all-stub
    condition (`runs > 0 and stub_runs == runs`) never fires; (c) it hashes its
    manifest over the bytes it has just written, so `files_mismatch` is 0. Appending
    one byte to the manifest-LISTED `degraded-01.csv` after the builder returns is
    therefore the deterministic trigger -- and appending to a CSV data row cannot
    make the file unparseable, so the run stays a real run and the failure stays
    data-quality rather than structural. `files_mismatch == 1` is asserted, not
    assumed: a test whose warning condition silently stops triggering is a test that
    passes for the wrong reason.
    """
    folder = build_synthetic_folder(tmp_path / "degraded", name="degraded")
    listed = folder / "degraded-01.csv"
    listed.write_bytes(listed.read_bytes() + b" ")

    lenient_db = tmp_path / "lenient.db"
    lenient = run_prowl("ingest", folder, "--db", lenient_db, "--json", cwd=tmp_path)
    assert lenient["returncode"] == cli.EXIT_OK, lenient["stderr"]
    assert lenient["json"]["session"]["files_mismatch"] == 1
    assert "WARNING" in lenient["stderr"]
    assert (
        _scalar(
            lenient_db,
            "SELECT count(*) FROM session WHERE session_key = ?",
            (lenient["json"]["session_key"],),
        )
        == 1
    )

    strict_db = tmp_path / "strict.db"
    strict = run_prowl(
        "ingest", folder, "--db", strict_db, "--json", "--strict", cwd=tmp_path
    )
    assert strict["returncode"] == cli.EXIT_DATA_QUALITY
    assert "WARNING" in strict["stderr"]


# The two sweep predicates, verbatim in the shape `cli.replace_session` runs them.
# `ap` is keyed by BSSID and `client` by MAC -- both are CROSS-SESSION identity
# tables, and no `REFERENCES` clause in `engine/schema.sql` declares
# `ON DELETE CASCADE`, so deleting a session's `ap_session` rows strands the `ap`
# rows nothing else references. Leaving them permanently inflates every DB-wide
# vendor figure from D-20.
ORPHAN_AP_SQL = "SELECT count(*) FROM ap WHERE bssid NOT IN (SELECT bssid FROM ap_session)"
ORPHAN_CLIENT_SQL = (
    "SELECT count(*) FROM client WHERE mac NOT IN (SELECT mac FROM client_session)"
)


def test_reingest_replace_restores_the_baseline_and_spares_the_second_session(tmp_path):
    """`--replace` restores the large session's single-ingest baseline without touching session two (D-26b / T-02-06).

    This fails if `--replace` doubles instead of replacing, if the delete order
    stops covering a child table, or -- the consequence that matters -- if the
    delete or the orphan sweep reaches into a session the operator did not name.
    There is no undo, so the second session is asserted on directly: its
    `ap_session` count, its `sighting` count, its `session_key` and the resolvability
    of every one of its BSSIDs are all compared against what they were before the
    replace, rather than inferred from the replaced session's counts looking right.

    Every first-session count here is filtered by that session's own `session_id`.
    That is load-bearing: in this two-session database the UNFILTERED `sighting`
    count is larger (`-k accumulation` pins that figure), so an unfiltered query
    would be comparing the baseline against the wrong number. The first session is
    the invented large one (D-783), replaced from its own folder with the same
    invented self-AP file, and ``INVENTED_LARGE_ROW_BASELINE`` is its single-ingest
    baseline.

    It builds its OWN database through ``build_two_session_db(tmp_path)`` and never
    takes the module-scoped ``two_session_db`` fixture, which is shared and
    READ-ONLY; a destructive run must not be able to reach another test's database.

    What this test does NOT establish on its own: because `--replace` re-ingests the
    same folder, every BSSID it strands is re-inserted moments later, so the two
    orphan counts read zero even with the sweep removed. The zero here is a
    regression guard on the END STATE, not a proof that the sweep ran; the sibling
    ``-k reingest_replace`` test with a DISJOINT second session is what makes the
    sweep observable, and the anti-vacuity assertion below records the size of the
    set the sweep had to consider.
    """
    paired = build_two_session_db(tmp_path)
    db = paired["db"]
    assert paired["first"]["returncode"] == 0, paired["first"]["stderr"]
    assert paired["second"]["returncode"] == 0, paired["second"]["stderr"]

    second_id = _session_id(db, paired["second_key"])
    before = {
        "ap": _scalar(db, "SELECT count(*) FROM ap"),
        "second_aps": _scalar(
            db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (second_id,)
        ),
        "second_sightings": _scalar(
            db, "SELECT count(*) FROM sighting WHERE session_id = ?", (second_id,)
        ),
        "second_key": _scalar(db, "SELECT session_key FROM session WHERE id = ?", (second_id,)),
    }
    assert before["ap"] > 100 * before["second_aps"], (
        "the replaced session must strand far more `ap` rows than the surviving"
        " session holds, or the orphan assertion below passes vacuously:"
        f" {before['ap']} ap rows against {before['second_aps']} in session two"
    )

    replaced = run_prowl(
        "ingest", paired["first_folder"], "--name", paired["first_name"], "--db", db,
        "--json", "--replace", cwd=tmp_path,
        env={**os.environ, cli.SELF_APS_ENV: paired["self_aps"]},
    )
    assert replaced["returncode"] == cli.EXIT_OK, replaced["stderr"]

    assert _scalar(db, "SELECT count(*) FROM session") == 2
    assert _session_rows(db, paired["first_key"]) == INVENTED_LARGE_ROW_BASELINE

    assert _scalar(db, ORPHAN_AP_SQL) == 0
    assert _scalar(db, ORPHAN_CLIENT_SQL) == 0

    after_second_id = _session_id(db, paired["second_key"])
    assert {
        "second_aps": _scalar(
            db,
            "SELECT count(*) FROM ap_session WHERE session_id = ?",
            (after_second_id,),
        ),
        "second_sightings": _scalar(
            db,
            "SELECT count(*) FROM sighting WHERE session_id = ?",
            (after_second_id,),
        ),
        "second_key": _scalar(
            db, "SELECT session_key FROM session WHERE id = ?", (after_second_id,)
        ),
    } == {k: before[k] for k in ("second_aps", "second_sightings", "second_key")}
    assert (
        _scalar(
            db,
            "SELECT count(*) FROM ap_session WHERE session_id = ?"
            " AND bssid NOT IN (SELECT bssid FROM ap)",
            (after_second_id,),
        )
        == 0
    )


def test_foreign_keys_are_enforced_on_the_delete_connection(tmp_path):
    """A parent-first delete RAISES, so `DELETE_ORDER` is enforced and not merely intended (D-24).

    `PRAGMA foreign_keys` is PER-CONNECTION, defaults to 0, and is a silent no-op
    once a transaction is open. `engine/schema.sql:2` sets it for the ENGINE's
    connection only; a fresh ``sqlite3.connect`` reports 0, which this test asserts
    first so the PRAGMA that follows is visibly doing the work. Without the negative
    control the ordered delete in ``cli.replace_session`` "passes" in testing while
    a WRONG order would have passed just as quietly, orphaning every dependent row:
    the ordering is only load-bearing if violating it fails.

    It runs on a throwaway COPY so the raising delete cannot disturb anything else,
    and on a cheap synthetic session rather than ref-drive because what is under test is
    the constraint, not the counts. It does NOT prove ``cli.replace_session`` itself
    issues the PRAGMA outside the transaction -- ``-k reingest_replace`` covers the
    behaviour that depends on it.
    """
    folder = build_synthetic_folder(tmp_path / "fk", name="fk")
    source_db = tmp_path / "fk.db"
    seeded = run_prowl("ingest", folder, "--db", source_db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == cli.EXIT_OK, seeded["stderr"]
    session_id = _session_id(source_db, seeded["json"]["session_key"])

    throwaway = tmp_path / "fk-copy.db"
    shutil.copy(source_db, throwaway)
    con = sqlite3.connect(throwaway)
    try:
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 0
        con.execute("PRAGMA foreign_keys = ON")
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert (
            con.execute(
                "SELECT count(*) FROM sighting WHERE session_id = ?", (session_id,)
            ).fetchone()[0]
            > 0
        )
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("DELETE FROM session WHERE id = ?", (session_id,))
    finally:
        con.close()


def _schema_scratch_db(tmp_path):
    """Apply `engine/schema.sql` to a throwaway database; return an open connection.

    `cli.expected_table_columns` (plan 02-09) already applies the same file, but it
    returns ``{table: frozenset(columns)}`` and exposes no FOREIGN KEY information
    at all, so the ORDER half of D-24 cannot be derived from it. Rather than parse
    the DDL text -- the second-reader drift that function's own docstring rejects --
    this builds the database and asks SQLite, which is the same technique one level
    deeper.

    The database lives under the caller's ``tmp_path`` (T-01-07): nothing here
    shares a path with any other test, and no capture data is involved at all.
    """
    con = sqlite3.connect(tmp_path / "schema-shape.db")
    con.executescript((REPO / "engine" / "schema.sql").read_text(encoding="utf-8"))
    return con


def _schema_table_names(con):
    """Every table `schema.sql` created, read from `sqlite_master`."""
    return [
        name
        for (name,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%'"
        )
    ]


def test_delete_order_covers_every_session_scoped_table(tmp_path):
    """Every `session_id`-bearing table in the schema is in `cli.DELETE_ORDER` (D-24, WR-01).

    The expected set is DERIVED, not restated: this test contains no list of table
    names. It applies `engine/schema.sql` to a scratch database and keeps every
    table other than ``session`` whose ``PRAGMA table_info`` reports a ``session_id``
    column. That is what makes it widen when the schema does, which is the whole
    point -- `DELETE_ORDER` is correct today and, before this test, nothing compared
    it to anything.

    Mutations it catches. Removing any one name from `cli.DELETE_ORDER` fails it and
    the message names that table. More importantly -- and this is the Phase 3
    scenario WR-01 is actually about -- adding a new `session_id`-bearing table to
    `engine/schema.sql` without updating `DELETE_ORDER` fails it too: with a
    ``REFERENCES session(id)`` clause the omission makes `replace_session` raise
    ``IntegrityError`` on the parent delete, which is OUTSIDE the wrapper (CR-02) and
    surfaces as a traceback; without one, the rows are silently orphaned forever.
    The no-duplicates assertion is not decoration: a duplicated entry would let an
    equal SET hide a missing one behind it.

    What it does NOT cover. The ORDER of the tuple, which
    ``-k delete_order_is_child_first`` owns -- a membership test passes on any
    permutation. Nor the orphan SWEEP over `ap` and `client`, which are cross-session
    identity tables carrying no ``session_id`` and so are deliberately absent from
    the derived set; that is
    ``-k reingest_replace_sweeps_rows_a_disjoint_session_no_longer_references``
    (plan 02-05), and a table-membership test says nothing whatever about it.
    """
    con = _schema_scratch_db(tmp_path)
    try:
        tables = _schema_table_names(con)
        assert "session" in tables, (
            "the scratch schema built no `session` table, so the derivation below"
            " would be measuring an empty database rather than the real shape"
        )
        # T-02-16: `name` is interpolated because a PRAGMA accepts no bound
        # parameter. It comes from `sqlite_master` of a database this test just
        # built from `engine/schema.sql` -- never from input, capture data or the
        # operator -- which is the same single permitted category as
        # `DELETE_ORDER`'s own literal tuple. A reviewer scanning for string-built
        # SQL will stop here; this is why it is allowed.
        scoped = {
            name
            for name in tables
            if name != "session"
            and any(
                column[1] == "session_id"
                for column in con.execute(f'PRAGMA table_info("{name}")')
            )
        }
    finally:
        con.close()

    assert scoped == set(cli.DELETE_ORDER), (
        "cli.DELETE_ORDER does not match the schema's session-scoped tables."
        f" In the schema but missing from DELETE_ORDER: {sorted(scoped - set(cli.DELETE_ORDER))}"
        " -- `--replace` would orphan those rows forever, or raise IntegrityError on"
        " the parent delete outside the wrapper (D-24, CR-02)."
        f" In DELETE_ORDER but absent from the schema: {sorted(set(cli.DELETE_ORDER) - scoped)}"
        " -- `replace_session` would raise OperationalError: no such table"
    )
    assert len(cli.DELETE_ORDER) == len(set(cli.DELETE_ORDER)), (
        f"cli.DELETE_ORDER has a duplicate entry: {cli.DELETE_ORDER}."
        " A duplicate lets the set comparison above pass while a table is missing"
    )


def test_delete_order_is_child_first(tmp_path):
    """`cli.DELETE_ORDER` deletes every child before its parent, derived from the FKs (D-24, WR-01).

    The constraint is read from ``PRAGMA foreign_key_list`` on a database built from
    `engine/schema.sql`: for each table in `DELETE_ORDER` that references another
    table in `DELETE_ORDER`, the child must come first. No expected order is written
    down here.

    This test exists SEPARATELY from
    ``-k delete_order_covers_every_session_scoped_table`` because a membership test
    passes on every permutation of the same seven names. The proof, recorded as a
    performed mutation: moving ``"run"`` to the front of `cli.DELETE_ORDER` fails
    THIS test and leaves the membership test green. With ``PRAGMA foreign_keys = ON``
    -- which `replace_session` issues before its transaction -- a parent-first delete
    raises ``IntegrityError``; with it off it silently orphans every dependent row.

    The non-empty pair assertion comes first and deliberately. If
    ``PRAGMA foreign_key_list`` returned nothing for every table -- a renamed table,
    a schema whose ``REFERENCES`` clauses were dropped, a scratch database that
    failed to build -- the ordering loop would iterate zero times and this test would
    pass measuring nothing. That is the exact vacuity plan 02-05 measured in the
    orphan-sweep test, and it is what this plan exists to remove.

    What it does NOT cover. Which tables belong in the tuple at all (the membership
    test), the ``DELETE FROM session`` that follows the loop, or the orphan sweep over
    `ap` / `client` -- both of those tables are referenced BY `DELETE_ORDER` members
    but are not members themselves, so they contribute no pair here, and
    ``-k reingest_replace_sweeps_rows_a_disjoint_session_no_longer_references`` owns
    them.
    """
    con = _schema_scratch_db(tmp_path)
    try:
        # T-02-16: same permitted interpolation category as above -- these names
        # come from `cli.DELETE_ORDER`, a module-level literal tuple.
        pairs = [
            (table, row[2])
            for table in cli.DELETE_ORDER
            for row in con.execute(f'PRAGMA foreign_key_list("{table}")')
            if row[2] in cli.DELETE_ORDER
        ]
    finally:
        con.close()

    assert pairs, (
        "no FOREIGN KEY between two cli.DELETE_ORDER tables was derived from"
        " engine/schema.sql, so the ordering assertion below would be vacuous:"
        " either the schema's REFERENCES clauses changed or the scratch database"
        " did not build"
    )
    violations = [
        (child, parent)
        for child, parent in pairs
        if cli.DELETE_ORDER.index(child) > cli.DELETE_ORDER.index(parent)
    ]
    assert violations == [], (
        f"cli.DELETE_ORDER deletes a parent before its child: {violations}"
        f" (order as shipped: {cli.DELETE_ORDER})."
        " With PRAGMA foreign_keys = ON that raises IntegrityError inside"
        " replace_session; with it off it orphans every referencing row (D-24)"
    )


# --- `--replace` durability: the snapshot and its automatic restore (CR-03) ---

# A non-timestamp that cannot parse as `%Y-%m-%d %H:%M:%S`. It is a literal
# ADDRESS-like sentinel, not a capture value: nothing derived from any capture is
# written into this file (T-02-09).
NOT_A_TIMESTAMP = b" NOT-A-DATE"


def _corrupt_first_time_seen(csv_path):
    """Rewrite ONE AP row's `First time seen` field to a non-timestamp, in place.

    This is the reviewer's CR-03 reproduction. ``engine/ingest.py:161`` calls
    ``fs=epoch(r[1].strip(),tz)`` unguarded in the AP loop, and ``epoch`` is
    ``strptime(s, '%Y-%m-%d %H:%M:%S')``, so field index 1 of an AP data row is the
    one byte-range that raises a plain ``ValueError`` from inside a committed
    ``--replace``. The ``log.csv`` loop at ``engine/ingest.py:197-198`` guards the
    same call with a bare ``except: continue``; that asymmetry is deliberate and
    ``engine/`` is frozen by spec §4/§6 and pinned by D-37, so the CLI is where the
    escape has to be made non-destructive.

    The edit works on the file's OWN bytes: only field 1 of row index 2 -- the first
    AP data row, since row 0 is blank and row 1 the AP header -- is replaced, and
    the row is re-joined with the other fields untouched. Field 0 keeps its
    ``[0-9A-Fa-f]{2}:`` prefix and the field count stays above 13, so ``split_csv``
    still admits the row and ``epoch`` is still reached; a row the filter dropped
    would make the whole reproduction silently stop triggering. Splitting and
    re-joining on the LF byte preserves every row's trailing CR.

    Writing the corrupted row makes the folder's ``.sha256`` manifest disagree, so
    an ingest of it also reports ``files_mismatch``. That is a data-quality WARNING,
    not a failure, and the runs under test fail structurally before it could matter.
    """
    path = pathlib.Path(csv_path)
    rows = path.read_bytes().split(b"\n")
    fields = rows[2].split(b",")
    assert len(fields) > 13, f"row 2 has {len(fields)} fields, expected an AP data row"
    fields[1] = NOT_A_TIMESTAMP
    rows[2] = b",".join(fields)
    path.write_bytes(b"\n".join(rows))
    return path


def _snapshots(db):
    """Every `<db>.prowl-bak-*` snapshot beside ``db``, sorted."""
    db = pathlib.Path(db)
    return sorted(db.parent.glob(f"{db.name}.prowl-bak-*"))


def test_replace_leaves_a_restorable_snapshot(tmp_path):
    """A successful `--replace` leaves ONE queryable snapshot and prints its path (CR-03).

    `--replace` has no prompt and resolves its target through ``$PROWL_DB``, so a
    correctly-targeted but unwanted replace is a real outcome that neither
    reject-by-default nor plan 02-07's identity reconciliation can catch. The
    retained snapshot is its only undo, and D-31 makes ``--replace`` the ONLY way to
    re-review a session at different thresholds, so this is a routine operation
    rather than a rare one.

    The snapshot's CONTENTS are asserted, not only its existence, and that is the
    whole point of the test. MUTATIONS it fails under: removing the
    ``backup_database(db)`` call leaves zero matching files and fails the count
    assertion; replacing the ``Connection.backup`` call with a zero-byte
    ``Path(...).touch()`` PASSES the count assertion and fails the three query
    assertions, which is exactly why the queries are here.

    The printed path is asserted too: a snapshot the operator is never told about is
    not an undo they can use.

    NOT covered: the automatic restore. ``-k replace_reingest_failure_restores`` and
    ``-k replace_interrupt_restores`` own that.
    """
    folder = build_synthetic_folder(tmp_path / "snap", name="snap")
    db = tmp_path / "snap.db"
    first = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert first["returncode"] == cli.EXIT_OK, first["stderr"]
    session_key = first["json"]["session_key"]
    before = _session_rows(db, session_key)
    assert _snapshots(db) == [], "nothing is snapshotted on a first ingest"

    again = run_prowl(
        "ingest", folder, "--db", db, "--json", "--replace", cwd=tmp_path
    )
    assert again["returncode"] == cli.EXIT_OK, again["stderr"]

    found = _snapshots(db)
    assert len(found) == 1, found
    snapshot = found[0]
    assert snapshot.name in again["stderr"], again["stderr"]

    assert _scalar(snapshot, "SELECT count(*) FROM session") == 1
    assert _scalar(snapshot, "SELECT session_key FROM session") == session_key
    assert _session_rows(snapshot, session_key) == before


def test_first_ingest_failure_without_replace_is_clean(tmp_path):
    """A FIRST ingest that fails exits EXIT_USAGE cleanly, with no `UnboundLocalError` (W2).

    This is the regression for the three names ``cmd_ingest`` initialises at its top
    level -- ``backup_path``, ``replace_committed`` and ``completed``. All three are
    read by the failure handler or by the ``finally`` on EVERY failure path,
    including this one, where the ``--replace`` branch never ran and so never
    assigned any of them. Unbound, the ``finally`` raises ``UnboundLocalError``, that
    exception MASKS the in-flight ``CliError``, and the process exits 1 with a
    traceback -- which collides with ``EXIT_DATA_QUALITY`` and turns a
    currently-working path into the CR-02 defect.

    The database does not exist when the run starts and no ``--replace`` is passed,
    so nothing is deleted and nothing must be snapshotted either.

    MUTATION it fails under: delete the ``backup_path = None`` /
    ``replace_committed = False`` / ``completed = False`` initialisation group. The
    path then raises ``UnboundLocalError`` and fails the exact-code assertion, the
    tier assertion, the traceback assertion and the ``UnboundLocalError`` assertion
    independently.

    NOTE on task ordering: this test is written in plan 02-08 Task 2, because Task 2
    is where the three names are initialised, but it depends on Task 3's broadened
    handler to produce the ``CliError`` at all -- a ``ValueError`` from
    ``engine/ingest.py:161`` is not a ``sqlite3.Error``. It is RED between the two
    commits by design and must not be weakened to pass early.
    """
    folder = build_synthetic_folder(tmp_path / "first", name="first")
    _corrupt_first_time_seen(folder / "first-01.csv")
    db = tmp_path / "first.db"

    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)

    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert res["returncode"] != cli.EXIT_DATA_QUALITY, (
        "exit 1 is EXIT_DATA_QUALITY -- 'the session landed, with warnings'. This "
        "run landed nothing, so reporting the data-quality tier would tell a "
        "wrapper script the opposite of what happened."
    )
    assert "Traceback" not in res["stderr"], res["stderr"]
    assert "UnboundLocalError" not in res["stderr"], res["stderr"]
    assert isinstance(res["json"], dict), res["stdout"]
    assert "error" in res["json"], res["json"]
    assert _snapshots(db) == [], "nothing was replaced, so nothing may be snapshotted"


def _sidecars(root, db):
    """Every `<db>-journal`, `<db>-wal` or `<db>-shm` file anywhere under ``root``.

    Scoped to ``db``'s OWN three names rather than to ``*-journal``, and the reason
    is a measured one worth keeping: the first form of this helper globbed every
    sidecar under ``tmp_path`` and went red on
    ``throwaway.db-journal`` -- the journal of the throwaway database the
    ``pytest.raises(ValueError)`` premise check writes. That file survives because
    ``engine.ingest_session`` opens its connection with no ``finally``
    (``engine/ingest.py:96``) and ``pytest.raises`` holds the ``ValueError``, whose
    ``__traceback__`` keeps that frame -- and therefore the open connection -- alive
    for the rest of the test. It is an accidental but exact demonstration of the
    mechanism ``restore_database``'s unlink step exists for. It is not a defect in
    the CLI and it is not what the W1 claim is about: the claim is that no stale
    sidecar is left beside the RESTORED inode.
    """
    root, db = pathlib.Path(root), pathlib.Path(db)
    return sorted(
        p
        for suffix in ("-journal", "-wal", "-shm")
        for p in root.rglob(f"{db.name}{suffix}")
    )


def _whole_session(db, session_key, name, rows):
    """Assert ``db`` still holds exactly the one recorded session, intact.

    Four separate claims, because each fails under a different defect: the session
    COUNT (a restore that did not happen), the surviving row's ``session_key`` AND
    ``name`` columns (a delete-and-reinsert under a different identity, which CR-04
    showed is a real shape), and the exact child-row counts (a partial restore, or a
    restore from a snapshot taken after the delete).
    """
    assert _scalar(db, "SELECT count(*) FROM session") == 1
    surviving = sqlite3.connect(db)
    try:
        assert surviving.execute("SELECT session_key, name FROM session").fetchone() == (
            session_key,
            name,
        )
    finally:
        surviving.close()
    assert _session_rows(db, session_key) == rows


def test_replace_reingest_failure_restores_the_session(tmp_path):
    """A `--replace` whose re-ingest RAISES leaves the previous session intact (CR-03).

    This is the reviewer's measured total loss, reproduced and then closed. The
    transcript was: seed exit 0 with ``session`` (1,); ``--replace`` exit 1 with
    ``ValueError: time data 'NOT-A-DATE' does not match format``; ``session`` (0,)
    and ``sighting`` (0,) afterwards, with a traceback as the only notice.
    ``replace_session`` had committed its delete, the re-ingest that justified it
    raised, and nothing rolled the delete back because a committed transaction has
    nothing left to roll back. Intra-delete atomicity is the wrong boundary for the
    operation ``--replace`` performs.

    Step 4 -- the ``pytest.raises(ValueError)`` premise check against a direct
    ``engine.ingest_session`` call into a throwaway database -- is MANDATORY, not
    defensive. It pins the trigger. Without it, a future engine change that made the
    malformed timestamp parse would leave this whole test passing for the wrong
    reason: the ``--replace`` would simply succeed and every recovery assertion
    would read as satisfied.

    FOUR MUTATIONS and what each breaks:

    * Remove the ``restore_database`` call from ``cmd_ingest``'s ``finally``:
      ``session`` stays at 0 and the count and column assertions fail.
    * Narrow the handler back to ``except sqlite3.Error``: a ``ValueError`` is not a
      ``sqlite3.Error``, so the process exits 1 with a traceback and the exact-code,
      tier and traceback assertions fail.
    * Move the protected ``try``'s opening down so ``count_track_sessions`` sits
      OUTSIDE it: this test still passes, because its failure is a ``ValueError``
      from the engine and not a ``sqlite3.Error`` from the counter. The sibling
      ``-k replace_interrupt_restores_the_session`` and the plan's structural ast
      criterion are what catch that one -- which is precisely why both exist.
    * Remove step 4's premise check: the test can pass vacuously, as above.

    The sidecar assertion is the W1 half. ``ingest_session`` never closes its
    connection on exception (``engine/ingest.py:96`` opens it with no ``finally``)
    and the exception keeps that frame alive through ``__traceback__``, so a
    rollback journal for the LIVE database path can still be on disk when
    ``os.replace`` swaps the inode underneath it. ``restore_database`` unlinks
    ``-journal`` / ``-wal`` / ``-shm`` after the swap for exactly that reason, and
    this is what proves it did.
    """
    folder = build_synthetic_folder(tmp_path / "wreck", name="wreck")
    db = tmp_path / "wreck.db"
    seeded = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == cli.EXIT_OK, seeded["stderr"]

    session_key = seeded["json"]["session_key"]
    name = _scalar(db, "SELECT name FROM session WHERE session_key = ?", (session_key,))
    before = _session_rows(db, session_key)
    assert _scalar(db, "SELECT count(*) FROM session") == 1
    assert before["sightings"] > 0, before

    _corrupt_first_time_seen(folder / "wreck-01.csv")

    # Step 4: pin the premise. The corrupted folder MUST still raise.
    with pytest.raises(ValueError):
        engine.ingest_session(str(tmp_path / "throwaway.db"), str(folder), "wreck")

    res = run_prowl(
        "ingest", folder, "--db", db, "--json", "--replace", cwd=tmp_path
    )

    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert res["returncode"] != cli.EXIT_DATA_QUALITY, (
        "exit 1 is EXIT_DATA_QUALITY -- 'the session landed, with warnings'. This "
        "run ingested nothing and had to undo a delete; reporting the data-quality "
        "tier would tell a wrapper script the replace succeeded with warnings."
    )
    assert "Traceback" not in res["stderr"], res["stderr"]
    assert isinstance(res["json"], dict), res["stdout"]
    assert session_key in res["json"]["error"], res["json"]["error"]
    assert "restored" in res["json"]["error"].lower(), res["json"]["error"]
    assert res["json"]["session_key"] == session_key

    _whole_session(db, session_key, name, before)
    assert _snapshots(db) == [], "a restore CONSUMES the snapshot"
    assert _sidecars(tmp_path, db) == [], (
        "a stale journal for the restored database must not outlive the os.replace"
    )


def test_replace_interrupt_restores_the_session(tmp_path, monkeypatch):
    """Ctrl-C during a `--replace` re-ingest leaves the previous session intact (CR-03).

    This is the arm a class tuple could never cover: ``KeyboardInterrupt`` is not an
    ``Exception`` subclass, so ``except (sqlite3.Error, ValueError, OSError,
    IndexError)`` never sees it. It is also the arm D-31 makes ROUTINE rather than
    exotic -- ``--replace`` is the only way to re-review a session at different
    thresholds, so an operator who changes their mind about the gates during a long
    re-ingest presses Ctrl-C, and before this fix that destroyed the session.

    MUTATION it fails under: convert ``cmd_ingest``'s ``finally`` back into an
    ``except (sqlite3.Error, ValueError, OSError, IndexError)`` that restores. This
    test then finds ``session`` at 0 while its sibling
    ``-k replace_reingest_failure_restores_the_session`` still PASSES -- which is
    the proof that the ``finally`` is load-bearing and the class tuple is not.

    IT RUNS IN-PROCESS, deliberately. A subprocess cannot be made to raise
    ``KeyboardInterrupt`` at a chosen point deterministically, so the escape is
    injected by monkeypatching ``cli.engine.ingest_session`` -- which patches the
    engine call, NOT ``cli.py``, so the recovery logic under test is the shipped
    code. WHAT THAT COSTS: it does not exercise ``main``'s exit-code mapping at
    all, so nothing here says anything about the process exit code. The sibling
    test covers that. (For the record, CPython maps an uncaught
    ``KeyboardInterrupt`` to 128+SIGINT = 130, which is non-zero and is not 1, so
    the D-35 tier contract is intact for it -- but that is a threat-register
    residual, not something this test observes.)

    The exception must still PROPAGATE. Swallowing Ctrl-C to protect the database
    would be a worse defect than the one being fixed, so ``pytest.raises`` is an
    assertion about the escape, not a convenience for calling the function.
    """
    folder = build_synthetic_folder(tmp_path / "irq", name="irq")
    db = tmp_path / "irq.db"
    seeded = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == cli.EXIT_OK, seeded["stderr"]

    session_key = seeded["json"]["session_key"]
    name = _scalar(db, "SELECT name FROM session WHERE session_key = ?", (session_key,))
    before = _session_rows(db, session_key)
    assert before["sightings"] > 0, before

    def _interrupted(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.engine, "ingest_session", _interrupted)

    args = cli.build_parser().parse_args(
        ["ingest", str(folder), "--db", str(db), "--json", "--replace"]
    )
    with pytest.raises(KeyboardInterrupt):
        cli.cmd_ingest(args)

    _whole_session(db, session_key, name, before)
    assert _snapshots(db) == [], "a restore CONSUMES the snapshot"


# --- untrusted ESSID at the CLI boundary (D-36, T-02-03, T-02-11) ------------


# Every construct through which a string can become a command, as DOTTED CALL-NAME
# prefixes matched against the ast (never as substrings of source lines). The
# comparison is anchored at the START of the whole dotted name, which is what makes
# `con.execute` and `re.compile` -- both live in `cli.py` -- safe BY CONSTRUCTION
# rather than by luck: their dotted names begin `con.` and `re.`, so the bare `exec`
# and `compile` entries cannot reach them. IN-03 flagged exactly that near-miss: the
# retired substring form passed `"exec("` against `con.execute(` only by accident of
# spelling and was one rename from a false positive.
#
# Prefixes rather than exact names so one entry covers a family: `os.exec` covers
# `os.execv` / `os.execve` / `os.execvp`, `os.spawn` covers `os.spawnl` and friends,
# and `pty.` / `runpy.` / `subprocess.` cover every member of those modules. The bare
# entries cover the `from os import execv` shape, whose call site is a plain `execv(...)`.
FORBIDDEN_CALL_PREFIXES = (
    "eval",
    "exec",
    "compile",
    "__import__",
    "system",
    "popen",
    "spawn",
    "os.exec",
    "os.posix_spawn",
    "os.popen",
    "os.spawn",
    "os.system",
    "pty.",
    "runpy.",
    "subprocess.",
)

# Modules `cli.py` may not import at all. This arm is what catches
# `from subprocess import run`, which the call-name arm alone would see only as a
# bare `run(...)` -- too generic to forbid by name. `shlex` is here because quoting
# for a shell presupposes a shell; D-36 says there is none in this program.
FORBIDDEN_SINK_MODULES = frozenset(
    {
        "commands",
        "popen2",
        "pty",
        "runpy",
        "shlex",
        "subprocess",
    }
)


def _cli_tree():
    """`cli.py` parsed once, for the line numbers the sink-scan messages report."""
    return ast.parse((REPO / "cli.py").read_text(encoding="utf-8"), filename="cli.py")


def _cli_call_sites(tree, names):
    """`(line, dotted name)` for every call in ``tree`` whose dotted name is wanted."""
    wanted = set(names)
    return sorted(
        (node.lineno, ast.unparse(node.func))
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and ast.unparse(node.func) in wanted
    )


def _cli_import_sites(tree, names):
    """`(line, module)` for every import in ``tree`` of a wanted top-level package."""
    wanted = set(names)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [
                (node.lineno, alias.name)
                for alias in node.names
                if alias.name.split(".")[0] in wanted
            ]
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.module.split(".")[0] in wanted
        ):
            found.append((node.lineno, node.module))
    return sorted(found)


#: D-819: the only call names whose first argument may be a SQL literal naming the token.
_BOUND_SQL_CALLS = frozenset({"execute", "executemany"})
_ESSID_TOKEN = "essid"


def _bound_sql_literal_spans(tree):
    """``[(start, end)]`` byte spans of the plain string-literal SQL statements in ``tree``
    that are the FIRST argument of an ``execute``/``executemany`` call which passes the
    values in a SEPARATE second positional argument (D-819).

    A plain literal is an ``ast.Constant`` str: an f-string is a ``JoinedStr``, ``%`` a
    ``BinOp`` and ``.format`` a ``Call``, so none of them is ever a span here. Adjacent
    literals that Python joins at compile time are one ``Constant`` and one span.
    """
    spans = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in _BOUND_SQL_CALLS or len(node.args) != 2 or node.keywords:
            continue
        sql = node.args[0]
        if isinstance(sql, ast.Constant) and isinstance(sql.value, str):
            spans.append(
                ((sql.lineno, sql.col_offset), (sql.end_lineno, sql.end_col_offset))
            )
    return spans


def _essid_offenders(source):
    """``[(line, token kind)]`` for every occurrence of the lowercase token outside a
    bound-parameter SQL literal (D-819, the D-36 / T-02-03 arm).

    Comments never reach the AST, so the scan walks the TOKEN stream: every token whose
    text holds the token is an occurrence. A ``STRING`` token passes only when it lies
    inside a span from ``_bound_sql_literal_spans``; every other kind -- a comment, an
    identifier, an f-string part, or a string used anywhere else (a docstring, a
    filename, a path, a print or log argument, a ``%`` or ``.format`` template) -- is an
    offender. Token columns are characters and AST columns are UTF-8 bytes, so the token
    positions are converted to bytes before the containment test.
    """
    import io
    import tokenize

    lines = source.splitlines(keepends=True)

    def byte_pos(row, col):
        return (row, len(lines[row - 1][:col].encode("utf-8")))

    spans = _bound_sql_literal_spans(ast.parse(source))
    offenders = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if _ESSID_TOKEN not in tok.string:
            continue
        kind = tokenize.tok_name[tok.type]
        if tok.type == tokenize.STRING:
            start, end = byte_pos(*tok.start), byte_pos(*tok.end)
            if any(lo <= start and end <= hi for lo, hi in spans):
                continue
        offenders.append((tok.start[0], kind))
    return offenders


#: D-819 planted controls, parsed by the arm and never written to `cli.py`. Each
#: must-fail source puts the token in one forbidden context; the must-pass sources are
#: bound-parameter statements.
_ESSID_MUST_FAIL = {
    "percent-format-sql": 'con.execute("SELECT x FROM t WHERE essid = %s" % v)\n',
    "format-method-sql": 'con.execute("SELECT x FROM t WHERE essid = {}".format(v), ())\n',
    "f-string-sql": 'con.execute(f"SELECT x FROM t WHERE essid = {v}", ())\n',
    "literal-sql-without-params": 'con.execute("SELECT essid FROM t")\n',
    "params-as-keyword": 'con.execute("SELECT x FROM t WHERE essid = ?", parameters=(v,))\n',
    "path-join": 'p = os.path.join(d, "essid.txt")\n',
    "path-operator": 'p = pathlib.Path(d) / "essid"\n',
    "open-filename": 'fh = open("essid", "w")\n',
    "print": 'print("the essid is", v)\n',
    "log": '_LOG.warning("essid %s", v)\n',
    "comment": "x = 1  # the essid goes here\n",
    "identifier": "essid = v\n",
    "attribute": "v = row.essid\n",
    "docstring": 'def f():\n    """Returns the essid."""\n',
}
_ESSID_MUST_PASS = {
    "bound-execute": 'con.execute("SELECT x FROM t WHERE essid = ?", (v,))\n',
    "bound-executemany": (
        'con.executemany(\n    "INSERT OR IGNORE INTO t (essid)"\n    " VALUES (?)",\n'
        "    [(n,) for n in names],\n)\n"
    ),
}


@pytest.mark.parametrize("label", sorted(_ESSID_MUST_FAIL))
def test_essid_arm_fails_each_planted_unsafe_use(label):
    assert _essid_offenders(_ESSID_MUST_FAIL[label]), f"the D-819 arm passed {label}"


@pytest.mark.parametrize("label", sorted(_ESSID_MUST_PASS))
def test_essid_arm_passes_a_bound_parameter_statement(label):
    assert _essid_offenders(_ESSID_MUST_PASS[label]) == []


def test_essid_has_no_shell_or_command_sink_in_cli():
    """`cli.py` contains no construct through which an ESSID could become a command.

    This inspects the tree rather than the behaviour, following the
    ``test_no_export_name_shadows_a_submodule`` precedent: a behavioural test can
    only sample the SSIDs this one capture happens to contain, while the structural
    claim -- there is no shell in this program at all -- holds for every input. The
    failure message names the construct and the line, so a future author sees what
    they added and where.

    **The first assertion is now THREE ast-derived arms, and it replaced a substring
    scan over source LINES that was wrong in both directions (IN-03).** The retired
    ``FORBIDDEN_SINKS`` tuple missed four sinks, all four verified passing it:
    ``from subprocess import run``, ``os.execv``, ``pty.spawn`` and
    ``runpy.run_path``. It could also be turned RED by a comment that merely NAMED a
    forbidden construct -- ``# never pass shell=True here`` -- which is the
    self-invalidating-gate class this suite guards against elsewhere, inside a live
    D-36 security control. Three arms, because one construct check does not cover
    three ways to reach a sink:

    1. **Call names.** ``codescan.called_names`` against
       ``FORBIDDEN_CALL_PREFIXES``. Mutations, performed: ``import subprocess`` +
       ``subprocess.run(["true"])``, ``import pty`` + ``pty.spawn("/bin/sh")``,
       ``import runpy`` + ``runpy.run_path("x")``, and ``os.execv`` -- which needs no
       new import, since `os` is already imported -- each fail this arm naming the
       dotted call and its line.
    2. **Imports.** ``codescan.imported_modules`` against
       ``FORBIDDEN_SINK_MODULES``. This is the arm that catches
       ``from subprocess import run``, whose call site is a bare ``run(...)`` -- too
       generic a name for arm 1 to forbid. **Arm 2 needs its own mutation, stated
       precisely because the obvious reading is wrong:** the three import-plus-call
       mutations above do NOT exercise it. Each violates arm 1 as well, pytest halts
       at the first failing assertion in a test, so those three runs never reached
       arm 2 and their messages name only the call. The mutation that isolates arm 2
       was performed separately: ``from subprocess import run`` plus a bare
       ``run(["true"])`` leaves arm 1 green and fails arm 2, naming the import and its
       line. That source was also measured against the RETIRED substring form, which
       passed it -- the IN-03 false negative, reproduced rather than argued.
    3. **``shell=`` as a KEYWORD, not a string.** No ``ast.keyword`` node named
       ``shell`` may carry a truthy or non-constant value. This is deliberately not a
       grep for ``shell=True``: that is precisely the criterion a comment about not
       passing ``shell=True`` flips. Arm 3 needs its OWN mutation because arms 1 and 2
       cannot reach it, and it was performed: a ``print("probe", shell=True)`` inside
       a never-executed ``os.environ.get`` branch -- importing nothing, calling nothing
       in the prefix set, never running in the suite -- fails arm 3 alone. The
       false-positive direction was measured too: adding the comment
       ``# never pass shell=True here`` to `cli.py` leaves all three arms green.

    Scope is `cli.py`, by construction rather than by an exclusion list.
    ``tests/conftest.py`` imports `subprocess` legitimately, to invoke the `prowl`
    console script; it is out of scope because this test reads one file, the CLI
    boundary D-36 names, and never a glob over the tree.

    The second assertion is the stronger one, and since D-819 it is an AST arm
    (``_essid_offenders``) instead of a bare-token ban. Every occurrence of the
    lowercase token ``essid`` in ``cli.py`` must sit inside a plain string-literal SQL
    statement passed as the FIRST argument of ``execute``/``executemany``, with the
    values in a separate second positional parameters argument. That is how D-712's
    self-AP loader writes the allowlist, and it is the only form in which an ESSID
    can reach ``cli.py`` without becoming text. Any other occurrence fails: an
    f-string, a ``%`` or ``.format`` template, a filename, a path or ``os.path``/
    ``Path`` operation, a print or log argument, a docstring, a comment or an
    identifier. Comments are not in the AST, so the arm walks the token stream and
    places each string token against the bound-literal spans the AST yields. The
    planted controls in ``_ESSID_MUST_FAIL`` / ``_ESSID_MUST_PASS`` are parsed by the
    same arm in their own tests and are never written to ``cli.py``. The match is
    still case-SENSITIVE on purpose: every identifier, column name and SQL fragment in
    this repository is lowercase, while ``cli.py``'s prose discusses ESSIDs in
    capitals. A case-folding check would be a criterion the comments explaining it
    can fail.

    It does NOT cover the engine, which owns the parameterised inserts, it does NOT
    cover D-40's operator-supplied session name, and -- recorded as the limit of any
    static scan -- it does NOT see a sink reached through a dynamically built
    attribute name, e.g. ``getattr(os, "sys" + "tem")``.
    """
    source = (REPO / "cli.py").read_text()
    tree = _cli_tree()

    called = codescan.called_names(REPO / "cli.py")
    imported = codescan.imported_modules(REPO / "cli.py")
    keywords = [node for node in ast.walk(tree) if isinstance(node, ast.keyword)]
    # Anti-vacuity, ahead of all three arms: every assertion below is an emptiness
    # claim, and an emptiness claim over an empty derivation passes measuring
    # nothing. A cli.py that failed to parse, or a codescan that returned nothing,
    # must fail HERE rather than three green arms later.
    assert called, "codescan.called_names found no call in cli.py: the three arms below would be vacuous"
    assert imported, "codescan.imported_modules found no import in cli.py: arm 2 below would be vacuous"
    assert keywords, "cli.py's tree carries no ast.keyword node: arm 3 below would be vacuous"

    # Arm 1: call names, matched by dotted prefix anchored at the start of the name.
    forbidden_calls = sorted(
        name for name in called if name.startswith(FORBIDDEN_CALL_PREFIXES)
    )
    assert forbidden_calls == [], (
        f"cli.py calls a command sink: {forbidden_calls} at"
        f" {_cli_call_sites(tree, forbidden_calls)} (line, name)."
        " An ESSID must reach only parameterised SQL and json.dumps (D-36 / T-02-03)"
    )

    # Arm 2: imports, which is what catches `from subprocess import run` -- a form
    # arm 1 would see only as a bare `run(...)`.
    forbidden_imports = sorted(imported & FORBIDDEN_SINK_MODULES)
    assert forbidden_imports == [], (
        f"cli.py imports a command-sink module: {forbidden_imports} at"
        f" {_cli_import_sites(tree, forbidden_imports)} (line, module)."
        " D-36 says there is no shell in this program at all"
    )

    # Arm 3: `shell=` as a keyword argument, which is neither a call name nor an
    # import. A constant-false value is permitted; anything else -- True, 1, or a
    # variable this scan cannot evaluate -- is reported.
    shell_keywords = sorted(
        (node.lineno, ast.unparse(node.value))
        for node in keywords
        if node.arg == "shell"
        and not (isinstance(node.value, ast.Constant) and not node.value.value)
    )
    assert shell_keywords == [], (
        f"cli.py passes a truthy `shell` keyword argument at {shell_keywords}"
        " (line, value): that is a shell, whatever the callee is named (D-36)"
    )

    essid_offenders = _essid_offenders(source)
    assert essid_offenders == [], (
        f"cli.py names the lowercase ESSID token outside a bound-parameter SQL literal"
        f" at {essid_offenders} (line, token kind): each use must be a plain SQL string"
        " passed first to execute/executemany with the values as a separate parameters"
        " argument, never a format string, filename, path, print/log argument, comment"
        " or identifier (D-36 / T-02-03, D-819)"
    )


# --- zero-match folders and the implicit destructive target (WR-04, WR-05, D-33, D-35) ---


def test_zero_files_warns_and_no_name_refuses_structurally(tmp_path):
    """A folder that matched nothing says so, and D-35's two tiers partition on `--name`.

    WR-04. D-35's three original conditions never read the `files` stat -- the
    all-runs-stub one is gated on `runs` being non-zero -- so a folder the engine's
    discovery matched NOTHING in tripped only the no-track warning, incidentally.
    That is the condition CR-01's bracketed folder exited 0 under, and the condition a
    typo'd folder, a wrong `--name` or a permissions problem produces.

    This test pins BOTH ARMS of the D-35 reconciliation by BEHAVIOUR, because the
    reconciliation is otherwise only prose in `data_quality_warnings`' docstring:

    * no `--name`  -> `derive_name` cannot resolve a name from a folder with no
      `*.meta`, so the run exits `EXIT_USAGE` with NOTHING in the database. That is
      D-35's STRUCTURAL "empty folder" clause, discharged.
    * with `--name` -> a `session` row DOES land, so D-35's own warning-tier rationale
      governs: exit 0, loud warning, and `--strict` promotes it.

    MUTATION, and its LIMIT stated honestly rather than implied away: removing the new
    `files` warning from `data_quality_warnings` is detected ONLY by the stderr
    substring assertion below. The pre-existing no-track warning fires on this same
    empty folder, so it would keep the `--strict` run at `EXIT_DATA_QUALITY` on its
    own. The `--strict` half is therefore a TIER assertion -- it proves the new fact
    lands in the warning tier and not the structural one -- and is NOT the mutation
    detector. `test_data_quality_warning_conditions_are_independent` is what pins the
    warning firing on the `files` stat alone.
    """
    void = tmp_path / "void"
    void.mkdir()

    # Arm 1: no --name. D-35's structural tier, via derive_name.
    structural = run_prowl(
        "ingest", void, "--db", tmp_path / "structural.db", "--json", cwd=tmp_path
    )
    assert structural["returncode"] == cli.EXIT_USAGE, structural["stderr"]
    assert "Traceback" not in structural["stderr"]
    assert _session_keys(tmp_path / "structural.db") == []

    # Arm 2: with --name. A row lands, so D-35's warning tier governs.
    named = run_prowl(
        "ingest", void, "--name", "void", "--db", tmp_path / "named.db", "--json",
        cwd=tmp_path,
    )
    assert named["returncode"] == cli.EXIT_OK, named["stderr"]
    assert named["json"]["session"]["files"] == 0
    warning_lines = [
        line for line in named["stderr"].splitlines() if line.startswith("WARNING: ")
    ]
    assert any("no session files matched" in line for line in warning_lines), (
        f"no zero-files warning among {warning_lines}"
    )

    # The tier assertion: --strict promotes it. NOT the mutation detector.
    strict = run_prowl(
        "ingest", void, "--name", "void", "--db", tmp_path / "strict.db", "--json",
        "--strict", cwd=tmp_path,
    )
    assert strict["returncode"] == cli.EXIT_DATA_QUALITY, strict["stderr"]


def test_data_quality_warning_conditions_are_independent():
    """Each D-35 condition fires on its own stat, and a healthy session warns about nothing.

    This is the assertion the `zero_files_warns` stderr check cannot make on its own:
    with a track present and no mismatch and a non-stub run, `files == 0` must still
    produce EXACTLY ONE warning, so the new condition is proven to read the `files`
    stat rather than to be a second spelling of the no-track one.

    MUTATION: removing the `files` warning makes the first assertion read 0 warnings.
    Removing the `runs`/`stub_runs` gate from the all-runs-stub condition makes the
    healthy row warn.
    """
    only_files = cli.data_quality_warnings(
        {"files": 0, "files_mismatch": 0, "runs": 0, "stub_runs": 0, "gps_fixes": 10}, True
    )
    assert len(only_files) == 1
    assert "no session files matched" in only_files[0]

    healthy = cli.data_quality_warnings(
        {"files": 8, "files_mismatch": 0, "runs": 2, "stub_runs": 1, "gps_fixes": 10}, True
    )
    assert healthy == []


def test_replace_refuses_an_implicit_env_target(tmp_path):
    """`--replace` refuses a target it resolved from `$PROWL_DB`, before taking a snapshot.

    WR-05 / T-02-29. The operand guarded is the RESOLUTION SOURCE of `db`, not
    `--replace` itself: docs/user-guide.md#where-the-database-lives promotes `export PROWL_DB` as the way to point a
    shell, a script or a cron job at one database, `--replace` has no prompt, and D-31
    makes it the only way to re-review a session at different thresholds -- so a stale
    export from an earlier shell destroying the wrong database is a routine path.

    The refusal is asserted by the DATABASE being provably untouched -- three counts
    and the surviving row's own `session_key` -- not by the exit code alone. And by
    the ABSENCE of a `prowl-bak-*` file, which is what proves the guard fired before
    plan 02-08's snapshot was even taken: the snapshot is the undo for a correctly
    targeted but unwanted replace, this guard is the prevention for a wrongly targeted
    one, and the two are paired rather than alternatives.

    The POSITIVE CONTROL is the second half: the identical invocation WITH an explicit
    `--db` at that same path, and with `$PROWL_DB` still exported, exits 0 and
    replaces. That is what proves the guard is about the resolution source and not
    about `--replace` as such, and that D-33's precedence is intact.

    MUTATION: removing the guard from `cmd_ingest` makes the refusal arm exit 0 and
    replace the database, failing the exit-code assertion, the count assertions, the
    `session_key` assertion and the no-snapshot assertion.

    `conftest.run_prowl` passes `env=` straight to `subprocess.run`, which REPLACES
    the environment rather than merging it, so `{**os.environ, ...}` is mandatory: a
    bare one-key dict strips `PATH` and the console script's own interpreter
    resolution and produces a misleading failure that looks nothing like this bug.
    """
    db = tmp_path / "env.db"
    folder = build_synthetic_folder(tmp_path / "synth", name="synth")
    seeded = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert seeded["returncode"] == 0, seeded["stderr"]

    def counts():
        return {
            table: _scalar(db, f"SELECT count(*) FROM {table}")
            for table in ("session", "ap_session", "sighting")
        }

    before = counts()
    assert before["session"] == 1
    assert before["ap_session"] > 0
    assert before["sighting"] > 0
    key = _scalar(db, "SELECT session_key FROM session")

    env = {**os.environ, "PROWL_DB": str(db)}
    refused = run_prowl("ingest", folder, "--json", "--replace", cwd=tmp_path, env=env)
    assert refused["returncode"] == cli.EXIT_USAGE, refused["stderr"]
    assert "Traceback" not in refused["stderr"]
    error = refused["json"]["error"]
    assert "PROWL_DB" in error
    assert os.path.realpath(db) in error
    assert counts() == before
    assert _scalar(db, "SELECT session_key FROM session") == key
    assert _snapshots(db) == [], "the guard fired after a snapshot was taken"

    # Positive control: explicit --db at the same path, $PROWL_DB still exported.
    allowed = run_prowl(
        "ingest", folder, "--db", db, "--json", "--replace", cwd=tmp_path, env=env
    )
    assert allowed["returncode"] == 0, allowed["stderr"]
    assert counts() == before
    assert _scalar(db, "SELECT session_key FROM session") == key
    assert len(_snapshots(db)) == 1


# --- Phase 17 / 17-05: --replace refuses while PROWL serves the database ------
# D-412 / D-413 / D-420. Every row name carries `live_server` so `-k live_server`
# selects the set.


def _live_setup(tmp_path, name="synth"):
    """Ingest a synthetic session into a fresh db; return (folder, db, session_count_fn)."""
    folder = build_synthetic_folder(tmp_path / "cap", name=name)
    db = tmp_path / "live.db"
    first = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert first["returncode"] == cli.EXIT_OK, first["stderr"]
    return folder, db


def _write_lock(db, pid, port):
    lock = pathlib.Path(os.path.realpath(db) + ".prowl-serve")
    lock.write_text(json.dumps({"pid": pid, "port": port}))
    return lock


def _row_ids(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT id FROM session ORDER BY id").fetchall()
    finally:
        con.close()


def _health_body(db, pid=None):
    return {
        "app": "prowl",
        "pid": os.getpid() if pid is None else pid,
        "db": os.path.realpath(db),
    }


def test_replace_refuses_live_server(tmp_path):
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    before = _row_ids(db)
    with _FakeServer(200, _health_body(db)) as stub:
        lock = _write_lock(db, os.getpid(), stub.port)
        result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_USAGE, result["stderr"]
    err = result["stderr"]
    assert "PROWL is serving" in err
    assert str(os.getpid()) in err
    assert f"http://127.0.0.1:{stub.port}/" in err
    assert "--force" in err
    assert _snapshots(db) == []
    assert _row_ids(db) == before
    assert lock.exists()


def test_replace_force_overrides_live_server(tmp_path):
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    with _FakeServer(200, _health_body(db)) as stub:
        _write_lock(db, os.getpid(), stub.port)
        result = run_prowl(
            "ingest", folder, "--db", db, "--replace", "--force", cwd=tmp_path
        )
    assert result["returncode"] == cli.EXIT_OK, result["stderr"]
    assert _row_ids(db) != []


def test_replace_other_db_live_server_does_not_block(tmp_path):
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    other = tmp_path / "other.db"
    other.write_bytes(b"")
    with _FakeServer(200, _health_body(other)) as stub:
        _write_lock(other, os.getpid(), stub.port)
        result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_OK, result["stderr"]


def test_replace_live_server_dead_pid_lockfile_is_cleaned(tmp_path):
    folder, db = _live_setup(tmp_path)
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    lock = _write_lock(db, child.pid, 9)
    result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_OK, result["stderr"]
    assert not lock.exists()


def test_replace_live_server_silent_health_alive_pid_is_held(tmp_path):
    folder, db = _live_setup(tmp_path)
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    lock = _write_lock(db, os.getpid(), dead_port)
    result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_USAGE, result["stderr"]
    assert "PROWL is serving" in result["stderr"]
    assert lock.exists()
    assert _snapshots(db) == []


def test_replace_live_server_health_mismatch_is_not_held(tmp_path):
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    with _FakeServer(200, _health_body(tmp_path / "elsewhere.db")) as stub:
        lock = _write_lock(db, os.getpid(), stub.port)
        result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_OK, result["stderr"]
    assert lock.exists()


def _case_variant(db):
    """``db`` with its basename upper-cased, or None on a case-sensitive volume."""
    variant = pathlib.Path(db).with_name(pathlib.Path(db).name.upper())
    return variant if os.path.exists(variant) and str(variant) != str(db) else None


def test_replace_case_variant_path_refused_under_live_server(tmp_path):
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    variant = _case_variant(db)
    if variant is None:
        pytest.skip("case-sensitive volume")
    before = _row_ids(db)
    with _FakeServer(200, _health_body(db)) as stub:
        lock = _write_lock(db, os.getpid(), stub.port)
        result = run_prowl("ingest", folder, "--db", variant, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_USAGE, result["stderr"]
    assert "PROWL is serving" in result["stderr"]
    assert _snapshots(db) == []
    assert _row_ids(db) == before
    assert lock.exists()


def test_same_db_case_variant(tmp_path):
    db = tmp_path / "a.db"
    db.write_bytes(b"")
    variant = _case_variant(db)
    if variant is None:
        pytest.skip("case-sensitive volume")
    assert cli._same_db(str(db), str(variant)) is True


def test_same_db_hard_link_and_distinct(tmp_path):
    a, b, c = tmp_path / "a.db", tmp_path / "b.db", tmp_path / "c.db"
    a.write_bytes(b"")
    os.link(a, b)
    c.write_bytes(b"")
    assert cli._same_db(str(a), str(b)) is True
    assert cli._same_db(str(a), str(c)) is False


def test_same_db_nonexistent_falls_back_to_realpath(tmp_path):
    assert cli._same_db(str(tmp_path / "x.db"), str(tmp_path / "x.db")) is True
    assert cli._same_db(str(tmp_path / "x.db"), str(tmp_path / "y.db")) is False


def test_same_db_embedded_nul_is_false(tmp_path):
    db = tmp_path / "a.db"
    db.write_bytes(b"")
    assert cli._same_db(str(db), "x" + chr(0) + "y") is False
    assert cli._same_db("x" + chr(0) + "y", str(db)) is False


# --- quick 261013-c99: WR-05 actionable silent-lock refusal, WR-09 symlinked --db ---


def test_replace_silent_lock_names_lockfile_and_remedy(tmp_path):
    folder, db = _live_setup(tmp_path)
    before = _row_ids(db)
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    lock = _write_lock(db, os.getpid(), dead_port)
    result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_USAGE, result["stderr"]
    err = result["stderr"]
    assert os.path.realpath(db) + ".prowl-serve" in err
    assert "if no prowl is running, remove" in err.lower()
    assert "retry" in err
    assert _snapshots(db) == []
    assert _row_ids(db) == before
    assert lock.exists()


def test_replace_healthy_refusal_carries_no_lockfile_hint(tmp_path):
    """Guard row (passes before and after): a healthy server's refusal is unchanged."""
    from test_cli_launch import _FakeServer

    folder, db = _live_setup(tmp_path)
    with _FakeServer(200, _health_body(db)) as stub:
        _write_lock(db, os.getpid(), stub.port)
        result = run_prowl("ingest", folder, "--db", db, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_USAGE, result["stderr"]
    assert ".prowl-serve" not in result["stderr"]
    assert "remove" not in result["stderr"]


def test_replace_through_symlinked_db_snapshots_beside_the_real_file(tmp_path):
    """WR-09: the --replace snapshot sits beside the target, never beside the link."""
    folder, db = _live_setup(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = elsewhere / "alias.db"
    os.symlink(db, link)
    result = run_prowl("ingest", folder, "--db", link, "--replace", cwd=tmp_path)
    assert result["returncode"] == cli.EXIT_OK, result["stderr"]
    assert len(_snapshots(db)) == 1
    assert [p for p in elsewhere.iterdir() if ".prowl-bak-" in p.name] == []
    assert os.path.islink(link)
