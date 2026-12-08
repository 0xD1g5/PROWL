"""Shared pytest fixtures for the PROWL engine tests.

Two groups (the real session fixtures, such as ``ref_drive``, live in the private
``tests/real/conftest.py``, D-775):

* ``build_synthetic_folder`` / ``synthetic_session`` / ``synthetic_stats``
  assemble a tiny collector-style session folder from invented bytes with the
  real collector structure (D-783), so the guardrail tests exercise the engine's
  real discovery globs, manifest parser, and stub rule rather than a mock.
* ``run_prowl`` / ``two_session_db`` invoke the installed ``prowl`` console
  script from a foreign working directory and return exit code, parsed ``--json``
  object and stderr, so ``tests/test_cli_ingest.py`` can assert on structure and
  on the database rather than on report prose (D-03).

``interpolate`` is run exactly once per database: a second pass over an
already-interpolated database reports ``upgraded: 0`` because no
``pos_source='none'`` rows remain inside the gates' gaps.

Every database written here lives under a pytest-managed temporary directory
(``tmp_path_factory`` for the module- and session-scoped databases, ``tmp_path`` for the
per-test synthetic ones), never at a fixed location, so two concurrent or one
interrupted pytest run can never share, lock, or corrupt a database (ENG-06).
"""

import json
import os
import pathlib
import sqlite3
import struct
import subprocess

import pytest

import engine
from backend import geo
from engine.ingest import sha256

REPO = pathlib.Path(__file__).resolve().parent.parent
# D-775: the real session fixtures and real-only helpers live in the private
# tests/real/conftest.py, which the public export excludes. Nothing here reads a real drive.

# WR-04 (D-672): the real three-drive timing arm asserts wall-clock bars that only hold
# standalone, so pytest collects it only when PROWL_TIMING=1, which `make test-timing`
# sets. collect_ignore skips the file only during directory collection, as for a bare
# `pytest` and `make test`. A file named explicitly on the command line is still collected,
# so every grep-derived pin list must drop tests/real/test_real_compare_budget.py from the list
# itself with `grep -v` (D-757).
TIMING_ENV = "PROWL_TIMING"
collect_ignore = [] if os.environ.get(TIMING_ENV) == "1" else ["real/test_real_compare_budget.py"]
PROWL_BIN = REPO / ".venv" / "bin" / "prowl"


# --- the geo boundary warm-up (07.3, RESEARCH Pitfall 3) ----------------------


@pytest.fixture(scope="session", autouse=True)
def geo_boundaries():
    """Parse and index the bundled boundary file once per test session.

    The server does this in its lifespan; the suite does it here too, so a direct
    ``queries.networks_page`` call never pays the ~0.4 s load inside a measured region
    and the TBL-06 250 ms networks budget rows time requests, not the load.
    """
    geo.load()


# --- synthetic collector folder (D-13, D-14) --------------------------------


@pytest.fixture
def synthetic_session(tmp_path):
    """A fresh synthetic collector folder and a fresh database path for it."""
    folder = build_synthetic_folder(tmp_path / "synth")
    return {"folder": folder, "name": "synth", "db": str(tmp_path / "synth.db")}


@pytest.fixture
def synthetic_stats(synthetic_session):
    """``synthetic_session`` run through the real ``ingest_session``.

    Yields the ``synthetic_session`` mapping plus ``stats`` (the returned dict)
    and ``con`` (an open connection to the ingested database).
    """
    stats = engine.ingest_session(
        synthetic_session["db"],
        str(synthetic_session["folder"]),
        synthetic_session["name"],
    )
    con = sqlite3.connect(synthetic_session["db"])
    yield {**synthetic_session, "stats": stats, "con": con}
    con.close()


# --- prowl console-script invocation (D-03, D-33, D-34) ---------------------


def plain_env(env=None):
    """Return ``env`` (default: this process's environment) with colour switched off.

    Python 3.13+ colours tracebacks and argparse help whenever ``FORCE_COLOR`` is
    set, even into a pipe, so a shell that exports it splits ``in commit`` and
    every ``prowl --help`` subcommand line with escape codes. ``PYTHON_COLORS=0``
    outranks ``FORCE_COLOR`` and ``NO_COLOR`` covers any other library; both are
    set, and ``FORCE_COLOR`` is dropped, so a child's text is plain whatever the
    launching shell exports.
    """
    out = dict(os.environ if env is None else env)
    # D-712: a caller-built env without the self-AP file variable inherits this
    # process's (the empty per-session file, or the real one a real fixture set), so
    # a child never falls back to the repository-root file by omission.
    if SELF_APS_ENV not in out and SELF_APS_ENV in os.environ:
        out[SELF_APS_ENV] = os.environ[SELF_APS_ENV]
    out.pop("FORCE_COLOR", None)
    out["PYTHON_COLORS"] = "0"
    out["NO_COLOR"] = "1"
    return out


def run_prowl(*args, cwd, env=None, timeout=None):
    """Run the installed ``prowl`` console script and return a result mapping.

    ``args`` become argv after the program name, each stringified, in an argv
    LIST -- never a command string, and no shell is ever asked for (T-01-16 /
    AR-07): the ``shell`` argument is not passed at all, so it keeps its False
    default and there is no quoting boundary for a path to cross.
    ``cwd`` is keyword-only and mandatory on purpose: every caller must hand in
    its own ``tmp_path``. From the repository root ``import cli`` resolves on cwd
    alone, so a run rooted there would succeed even with the ``py-modules``
    packaging broken and would silently alias the whole D-33 question that the
    console script exists to answer.

    The script under test is ``.venv/bin/prowl``, not ``python -m cli`` and not
    ``python cli.py``: only the console script samples the installed entry point
    a real operator invokes.

    The child always runs under ``plain_env(env)``, so its output is uncoloured.

    Returns ``{"returncode", "json", "stdout", "stderr", "argv"}``. ``json`` is
    the parsed stdout object when stdout holds one and ``None`` otherwise, so a
    caller can read either the four-key success object or the ``{"error": ...}``
    structural-failure object without scraping text. Tests assert on this mapping
    and on direct database queries, never on report prose (D-03 / D-34) -- a
    reworded report line can therefore never turn an ENG-03 test red, and a flag
    that is parsed but not honoured can never pass by printing that it was.

    ``timeout`` is seconds, and exists for ``prowl serve``: every other
    subcommand terminates on its own, but a ``serve`` row that reached a
    successful bind would block the suite forever. The rows in
    ``tests/test_cli_serve.py`` are all written so the server cannot start, and
    this bound is what turns "the mutation under test accidentally let it start"
    into a named failure in seconds instead of a hung run. On expiry the child is
    killed by ``subprocess.run`` and an ``AssertionError`` is raised saying so --
    never a silent result mapping, which a caller could mistake for an exit code.
    """
    argv = [str(PROWL_BIN), *(str(a) for a in args)]
    # An argv list with no shell, per the docstring: there is nothing to quote.
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            env=plain_env(env),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise AssertionError(
            f"{argv} was still running after {timeout}s and was killed. For a"
            " `serve` row this means the server STARTED, which every row in"
            " tests/test_cli_serve.py is constructed to prevent -- so the"
            " failure path the row exists to measure did not happen."
        ) from e
    parsed = None
    if proc.stdout.strip():
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            parsed = None
    return {
        "returncode": proc.returncode,
        "json": parsed,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "argv": argv,
    }


def build_two_session_db(dest):
    """Ingest the invented large session and then the synthetic one into ONE database under ``dest``.

    Serves D-22 (accumulation), D-28 (the cross-session warning) and D-20 (the
    two-block scope split), and is the pairing D-26's orphan sweep needs. BOTH
    ingests go through ``run_prowl``, so the returned mapping carries each
    invocation's full result -- exit code, parsed ``--json`` object, raw stdout
    and ``stderr`` -- under ``first`` (the large session) and ``second``
    (synthetic). The D-28 assertion is that the warning is ABSENT from
    ``first["stderr"]`` and PRESENT in ``second["stderr"]``; having both here means
    that assertion costs no extra large-session ingest.

    The large + synthetic pairing is load-bearing and must not be "simplified" to
    two synthetic sessions. ``build_synthetic_folder`` writes the same AP rows
    regardless of its ``name`` argument, so two synthetic sessions carry IDENTICAL
    BSSIDs: deleting one leaves zero orphans and a completely broken orphan sweep
    still passes (RESEARCH Pitfall 4, measured). The invented large session's
    thousands of APs (``build_invented_large_folder``) against the synthetic
    session's 3 -- all a subset of the large one's -- is what gives the assertion
    teeth: replacing the large session strands thousands of ``ap`` rows the sweep
    must remove, while the 3 shared ones must SURVIVE.

    Both sessions are invented (D-783). The large ingest reads a tmp
    ``PROWL_SELF_APS`` file naming ``INVENTED_SELF_AP``, so its self radios land
    ``is_self = 1``; the path is returned as ``self_aps``. Nothing here is marked
    slow -- ENG-06's discipline is that the gate always runs.

    This is the plain builder; ``two_session_db`` is the thin module-scoped
    fixture over it. A test that only READS the database should take the fixture.
    A test that MUTATES it -- D-26's ``--replace`` sweep -- must call this builder
    with its own ``tmp_path`` instead, so a destructive run can never reach
    another test's database.
    """
    dest = pathlib.Path(dest)
    db = dest / "multi.db"
    large = build_invented_large_folder(dest / LARGE_NAME)
    synth = build_synthetic_folder(dest / "synth")
    env = invented_self_aps_env(dest)
    first = run_prowl(
        "ingest", large, "--name", LARGE_NAME, "--db", db, "--json", cwd=dest, env=env
    )
    second = run_prowl("ingest", synth, "--db", db, "--json", cwd=dest)
    return {
        "db": db,
        "first": first,
        "second": second,
        "first_name": LARGE_NAME,
        "second_name": "synth",
        "first_folder": large,
        "second_folder": synth,
        "first_key": (first["json"] or {}).get("session_key"),
        "second_key": (second["json"] or {}).get("session_key"),
        "self_aps": env[SELF_APS_ENV],
    }


@pytest.fixture(scope="module")
def two_session_db(tmp_path_factory):
    """``build_two_session_db`` run once per test module, for READ-ONLY consumers.

    Module-scoped because the pairing costs two console-script ingests and three
    D-22 / D-28 / D-20 tests read the same two result mappings; per-test scope tripled that for no
    added coverage. Every consumer must therefore treat the database as immutable.
    A test that deletes or replaces a session must call ``build_two_session_db``
    with its own ``tmp_path``.
    """
    return build_two_session_db(tmp_path_factory.mktemp("two_session"))


# --- capture root and WAL database (D-50, RESEARCH Pitfall 4) ----------------
#
# Appended by plan 03-02. Everything above this line predates Phase 03 and is
# imported by five test modules; this file is APPEND-ONLY for that reason.
#
# There is deliberately NO TestClient fixture here, which is where a reader would
# expect one: `backend/app.py` does not exist until plan 03-13, so a fixture over
# it could not import today. 03-13 owns that append, next to these.

#: D-50's staging subdirectory, relative to the configured capture root.
#: A constant rather than a literal repeated per test: staging lives INSIDE the
#: capture root precisely so D-43's confinement check is uniform across both
#: routes and needs no bypass flag, and a test that spelled the name itself
#: could drift from the code under test without either side going red.
STAGING_DIRNAME = ".staging"


def build_capture_root(tmp_path):
    """Create a directory to act as the configured capture root and return it.

    The ``.staging`` subdirectory is deliberately NOT pre-created. Whether the
    code under test creates it, and where, is itself the thing D-50 is asserted
    on: a fixture that made the directory first would satisfy an "it exists"
    claim on its own behalf, which is the self-satisfying-gate class this suite
    guards against. Tests reach it as ``root / STAGING_DIRNAME`` rather than by
    spelling the name twice.

    Follows the rule ``build_two_session_db`` states and this file applies
    throughout: a test that only READS takes the thin ``capture_root`` fixture;
    a test that MUTATES -- stages bytes, rejects an upload, sweeps a leftover
    staging directory -- calls this builder with its OWN ``tmp_path``, so a
    destructive run can never reach another test's tree.
    """
    root = pathlib.Path(tmp_path) / "captures"
    root.mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def capture_root(tmp_path):
    """A fresh, empty capture root under this test's ``tmp_path``.

    Function-scoped and never shared: the directory is cheap to build, and a
    shared capture root would let one test's staging leftovers satisfy or break
    another's assertion about what the root contains.
    """
    return build_capture_root(tmp_path)


def build_wal_db(tmp_path):
    """Create a throwaway SQLite database in WAL mode and return its path.

    Exists because WAL is not a preference here but a measured requirement
    (RESEARCH Pitfall 4): a 10 ms-interval reader against a real ref-drive ingest
    got 21 reads OK and 4 ``database is locked`` under SQLite's default rollback
    journal, against 121 OK and 0 locked under WAL. A concurrency test needs a
    database that is already in the mode whose behaviour it is measuring.

    **The mode is verified from a SECOND, FRESH connection before this returns,
    and that assertion lives here on purpose.** ``PRAGMA journal_mode=WAL`` is
    persistent -- it is recorded in the database header, not in the connection --
    and a fixture that merely ISSUED the pragma would hand back a database whose
    central property was assumed rather than observed. Reading it back on a
    connection that did not set it is the difference between the two, and putting
    it inside the fixture means no consumer can forget it. The setting connection
    is closed in a ``finally`` so the check cannot read a mode belonging to a
    handle that is still open.

    The file lives under a pytest-managed temp dir and never at a fixed location,
    per this module's header rule -- which matters MORE with WAL in play, not
    less: WAL adds ``-wal`` and ``-shm`` sidecars, so a shared path would let two
    concurrent or one interrupted pytest run corrupt each other through three
    files instead of one.
    """
    db = pathlib.Path(tmp_path) / "wal.db"
    con = sqlite3.connect(db)
    try:
        mode = con.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    finally:
        con.close()
    assert mode == "wal", (
        f"PRAGMA journal_mode=WAL returned {mode!r} on {db}: the mode was not"
        " taken, so every consumer would measure rollback-journal behaviour"
        " while believing it measured WAL"
    )

    verify = sqlite3.connect(db)
    try:
        persisted = verify.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        verify.close()
    assert persisted == "wal", (
        f"a fresh connection to {db} reports journal_mode {persisted!r}, not"
        " 'wal': WAL did not persist into the database header, so it is a"
        " property of the connection that set it and not of this fixture"
    )
    return db


@pytest.fixture
def wal_db(tmp_path):
    """A throwaway WAL-mode database under this test's ``tmp_path``.

    Function-scoped and throwaway by design: it carries no schema and no rows,
    so it is for tests about journal mode, locking and concurrency. A test that
    needs ingested DATA wants ``ref_drive``, ``synthetic_stats`` or
    ``two_session_db`` instead.
    """
    return build_wal_db(tmp_path)


def build_client(tmp_path):
    """An un-entered ``TestClient`` over an app pointed at this test's ``tmp_path``.

    **``raise_server_exceptions=False``, and that flag is the whole reason this
    builder exists rather than each test constructing its own client.** The
    default is ``True``, which RE-RAISES an unhandled exception out of the
    request instead of returning a response -- so a test asserting a 500 would
    never see one, and would pass or fail for a reason unrelated to the status
    D-54 assigns. Measured and recorded as ``03-RESEARCH.md`` Pitfall 6.

    **The real ``TestClient`` is in force, not an ASGI-direct fallback.** Plan
    03-01 measured the installed HTTP stack on this interpreter -- a GET, a
    multipart upload compared byte-for-byte including CRLF, schema generation
    and both docs routes absent -- and recorded assumption A1 as CONFIRMED, so
    ``tests/asgiclient.py`` was never needed and does not exist. Importing the
    client emits a framework deprecation warning on stderr; it is a warning and
    not a failure, but a test that runs a CHILD interpreter with warnings
    promoted to errors must filter it rather than inherit the promotion.

    **Returned UN-ENTERED, on purpose.** FastAPI's lifespan is what resolves the
    database path and the capture root, checks the schema revision (D-21: it
    must run before any ingest, because the engine re-stamps ``user_version``)
    and sets WAL -- and ``TestClient`` runs a lifespan only when it is used as a
    context manager. A caller therefore writes ``with build_client(tmp_path) as
    client:``; the thin ``client`` fixture below does exactly that and yields.
    A client that is never entered reaches routes with unresolved state, which
    is a real failure rather than a silent one.

    The import is function-level rather than at the top of this file for two
    reasons: this module is APPEND-ONLY, so a new top-of-file import would mean
    rewriting lines this suite's 280-test baseline already rests on, and a
    bottom-of-file module import is a measured ruff ``E402`` failure at this
    repo's configuration.

    Follows the builder+fixture rule this file applies throughout: a test that
    only READS takes the ``client`` fixture; a test that MUTATES -- ingests,
    stages, or fills a database -- calls this builder with its OWN ``tmp_path``,
    so a destructive run can never reach another test's tree. D-48 is honoured
    by construction here: the database path is an argument to ``create_app``, a
    server-startup value, and never a request field.
    """
    from fastapi.testclient import TestClient

    from backend.app import create_app

    root = build_capture_root(tmp_path)
    app = create_app(
        db_path=str(pathlib.Path(tmp_path) / "api.db"),
        capture_root=str(root),
    )
    # base_url: create_app answers loopback Host headers only (WR-07).
    return TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")


@pytest.fixture
def client(tmp_path):
    """An entered ``TestClient`` over a fresh app, database and capture root.

    Function-scoped and never shared: the app's lifespan creates and stamps the
    database, and a shared client would let one test's ingested session satisfy
    or break another's assertion about what ``GET /sessions`` returns.

    Entered as a context manager so the lifespan actually runs -- see
    ``build_client`` for why that is the difference between a configured app and
    one whose state was merely assigned.
    """
    with build_client(tmp_path) as entered:
        yield entered


# --- Phase 04 fixtures: properties the ref-drive capture cannot supply ----------
#
# Appended by plan 04-01, and still APPEND-ONLY: everything below adds to this
# file and rewrites nothing above it. Imports inside these builders are
# FUNCTION-LEVEL for the reason ``build_client`` records -- a module import at
# the bottom of this file is a measured ruff ``E402`` failure at this repo's
# configuration, and a new top-of-file import would rewrite lines five test
# modules already rest on.
#
# Each builder below promises a PROPERTY the ref-drive fixture cannot provide, and
# each one ASSERTS that property before it returns. An unasserted builder can
# silently degrade into a duplicate of the fixture it was built to escape, and
# every test over it then passes vacuously.

# ``SECOND_SESSION_STAMP`` (the ``session_id`` stamp written into a COPIED ``.meta``
# to mint a second session) is defined with the invented large folder below: one
# second past ``LARGE_STAMP`` (D-785).


def _mint_second_session_meta(folder):
    """Rewrite the one ``session_id=`` line in ``folder``'s ``.meta`` and return the new key.

    A LINE replacement on the ``session_id=`` key, never a whole-file rewrite:
    everything else in the ``.meta`` -- collector, host, interface, the local
    timezone offset -- must survive byte for byte, because the ingest reads all
    of it and a second session that differed in more than its key would no
    longer be the controlled variant these builders promise.

    Asserts exactly one line was replaced. A ``.meta`` whose key line had moved
    or been renamed would otherwise leave the copy identical to the original,
    and the second ingest would hit the already-present refusal instead of
    minting a session -- a confusing failure two steps away from its cause.
    """
    metas = sorted(folder.glob("*.meta"))
    assert len(metas) == 1, (
        f"expected exactly one .meta in {folder}, found {[m.name for m in metas]}:"
        " the session_id edit has no single unambiguous target"
    )
    meta = metas[0]
    # The session name is the meta file's prefix: ``<name>-<stamp>.meta``.
    name = meta.name[: -len(f"-{SECOND_SESSION_STAMP}.meta")]
    key = f"{name}-{SECOND_SESSION_STAMP}"
    out, replaced = [], 0
    for line in meta.read_text().splitlines(keepends=True):
        if line.startswith("session_id="):
            assert name and line.startswith(f"session_id={name}-"), (
                f"{meta.name}'s session_id does not belong to the name {name!r}"
            )
            out.append(f"session_id={key}\n")
            replaced += 1
        else:
            out.append(line)
    assert replaced == 1, (
        f"replaced {replaced} 'session_id=' lines in {meta.name}, expected exactly 1:"
        " without that edit the second ingest re-presents the first session's key"
    )
    meta.write_text("".join(out))
    return key


def build_shared_bssid_two_session_db(dest, scale=None):
    """Ingest the invented large session TWICE into one database under ``dest``; return the db path.

    Serves D-68: ``GET /networks/{bssid}`` returns an ARRAY of per-session
    observations, so every cross-session behaviour needs a second session. This
    builder is the cheapest honest one -- the same invented drive
    (``build_invented_large_folder``, D-783), ingested again under a different
    session key.

    **Why the obvious recipes do not work.** ``engine/ingest.py``'s
    ``session_key_for`` reads ``session_id=`` out of the ``.meta`` and IGNORES
    ``--name`` whenever a ``.meta`` is present, while every input file must
    still be prefixed by ``--name``. So a second ingest of the pristine folder
    under the SAME name hits ``session '...' is already in <db>``, and a second
    ingest under a DIFFERENT name fails the filename-prefix guard. Editing the
    ``.meta``'s one ``session_id=`` line in a COPY is the only lever.

    **Two costs this recipe carries, which are NOT failures and are not
    suppressed here.** The rewritten ``.meta`` no longer matches its own
    ``.sha256`` entry, so the SECOND session reads one mismatch -- the D-47
    mechanism, and the reason any count assertion over this database must be
    session-scoped. And the ingest emits ``WARNING: the interpolation pass
    re-walked 1 other track-bearing session(s) ... their positions may have
    changed``. Session 1's ``est_method`` counts do not move -- which this builder
    asserts rather than assumes, because the warning is real even though its
    feared effect does not materialise.

    Both ingests read a tmp ``PROWL_SELF_APS`` file naming ``INVENTED_SELF_AP``, so
    each session carries the invented self radios ``is_self = 1`` (D-712).

    ``scale`` (D-821) is ``None`` for the default invented size, or ``BUDGET_SCALE``:
    its ``folder`` sizes go to ``build_invented_large_folder`` and its ``shared``
    shape replaces ``LARGE_SHARED_SHAPE``.

    Returns the path of the two-session database. This is the plain builder;
    ``shared_bssid_two_session_db`` is the thin module-scoped fixture over it. A
    test that only READS takes the fixture; a test that MUTATES calls this
    builder with its OWN ``tmp_path``, so a destructive run can never reach
    another test's database.
    """
    import shutil

    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "shared.db"
    env = invented_self_aps_env(dest)

    first_folder = build_invented_large_folder(dest / "first", **(scale["folder"] if scale else {}))
    first = run_prowl(
        "ingest", first_folder, "--name", LARGE_NAME, "--db", db, "--json", cwd=dest,
        env=env,
    )
    assert first["returncode"] == 0, f"first invented ingest failed: {first['stderr']}"

    second_folder = dest / "second"
    shutil.copytree(first_folder, second_folder)
    _mint_second_session_meta(second_folder)

    second = run_prowl(
        "ingest", second_folder, "--name", LARGE_NAME, "--db", db, "--json", cwd=dest,
        env=env,
    )
    assert second["returncode"] == 0, f"second ingest failed: {second['stderr']}"

    _assert_two_sessions_share_every_bssid(db, scale["shared"] if scale else None)
    return db


#: ``_assert_two_sessions_share_every_bssid``'s shape for the invented pair:
#: (BSSIDs both sessions carry, session 1's (strongest_sighting, strongest_interp,
#: unpositioned) tallies), measured on ``build_invented_large_folder``.
LARGE_SHARED_SHAPE = (2604, (2174, 107, 323))


def _assert_two_sessions_share_every_bssid(db, shape=None):
    """Fail loudly unless ``db`` really holds the two-session shape it promises.

    The ``est_method`` tallies are asserted as a TUPLE on purpose: compared one
    figure at a time, a coincidence in any single count could satisfy the claim
    while the split had actually moved.

    ``shape`` is ``(shared, tallies)``: the BSSIDs both sessions carry (each
    session carries exactly these) and session 1's ``est_method`` tallies. The
    default is the invented large session's (``LARGE_SHARED_SHAPE``).
    """
    expected_shared, expected_tallies = LARGE_SHARED_SHAPE if shape is None else shape
    con = sqlite3.connect(db)
    try:
        sessions = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
        assert len(sessions) == 2, (
            f"expected 2 session rows in {db}, found {len(sessions)}: the second"
            " ingest did not mint a distinct session and every cross-session"
            " assertion over this database would be vacuous"
        )
        shared = con.execute(
            "SELECT count(*) FROM (SELECT bssid FROM ap_session"
            " GROUP BY bssid HAVING count(DISTINCT session_id) = 2)"
        ).fetchone()[0]
        assert shared == expected_shared, (
            f"{shared} BSSIDs carry two ap_session rows, expected {expected_shared}"
        )
        per_session = [
            con.execute(
                "SELECT count(*) FROM ap_session WHERE session_id = ?", (s,)
            ).fetchone()[0]
            for s in sessions
        ]
        assert per_session == [expected_shared, expected_shared], (
            f"per-session ap_session counts are {per_session}, expected"
            f" {[expected_shared, expected_shared]}"
        )
        tallies = con.execute(
            "SELECT sum(est_method = 'strongest_sighting'),"
            " sum(est_method = 'strongest_interp'),"
            " sum(est_method IS NULL) FROM ap_session WHERE session_id = ?",
            (sessions[0],),
        ).fetchone()
        assert tuple(tallies) == expected_tallies, (
            f"session 1's est_method tallies are {tuple(tallies)}, expected"
            f" {expected_tallies}: the re-walk warning's feared effect materialised"
            " and the first session's positions moved"
        )
    finally:
        con.close()


@pytest.fixture(scope="module")
def shared_bssid_two_session_db(tmp_path_factory):
    """``build_shared_bssid_two_session_db`` run once per module, for READ-ONLY consumers.

    Module-scoped because two full large-session ingests are the expensive part of
    this suite and several D-68 / D-69 tests read the same database. Every consumer
    must therefore treat it as immutable: a test that WRITES to it must call
    ``build_shared_bssid_two_session_db`` with its own ``tmp_path`` instead.
    """
    return build_shared_bssid_two_session_db(tmp_path_factory.mktemp("shared_bssid"))


#: The inter-fix gap the perturbation widens, in seconds. One of the invented
#: track's gaps (``LARGE_TRACK_RUNS``); the 32 s one is chosen because
#: it is comfortably inside ``MAX_GAP_S`` (120 s) both before and after
#: widening, so the interpolation safety gate keeps USING it -- a gap the gate
#: refuses yields no interpolated sightings at all, and therefore no radius to
#: differ.
PERTURBED_GAP_S = 32.0

#: How many GPS fixes to delete immediately before ``PERTURBED_GAP_S``, tried in
#: order until the differing-radius property holds. 5 suffices on the invented
#: large session (measured: dozens of shared BSSIDs interpolated in both sessions
#: with unequal radii); the larger rungs exist so a future builder change widens
#: the perturbation rather than silently producing a database without the property.
PERTURBATION_LADDER = (5, 12, 25)


def _track_fix_lines(gpsjson):
    """Return ``(ordered_epochs, {epoch: [line indices]})`` for a ``.gpsjson``.

    The distinction matters: a collector track (the invented large one included)
    holds nearly twice as many TPV fix lines as distinct epochs, because the
    collector wrote most epochs twice and ``engine.ingest.load_track`` keeps the
    LAST write per epoch. Deleting "a
    fix" therefore means deleting EVERY line carrying that epoch -- drop only
    one of a duplicate pair and the fix survives, the gap does not widen, and
    the perturbation is a silent no-op.
    """
    import datetime as dt

    order, by_epoch = [], {}
    for index, line in enumerate(gpsjson.read_text().splitlines(keepends=True)):
        if '"TPV"' not in line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("mode", 0) < 2 or "lat" not in obj or "time" not in obj:
            continue
        # ``fromisoformat`` parses the trailing ``Z`` directly on 3.11+, which is
        # this project's floor; the engine's own ``+00:00`` swap predates that.
        epoch = dt.datetime.fromisoformat(obj["time"]).timestamp()
        if epoch not in by_epoch:
            by_epoch[epoch] = []
            order.append(epoch)
        by_epoch[epoch].append(index)
    return order, by_epoch


def _widen_track_gap(folder, gap_s, drop):
    """Delete the ``drop`` GPS fixes immediately BEFORE the ``gap_s`` gap; return the count.

    The lever on the error radius is the CHORD: ``engine/interpolate.py:50``
    writes ``pos_err_m = max(15, chord/2)``, so moving the gap's left endpoint
    earlier lengthens the chord and changes every radius interpolated across
    that gap. Deleting on the left rather than the right keeps the gap's right
    endpoint -- and so the sightings after it -- exactly where they were.

    Asserts it found the gap and removed at least one line: a perturbation that
    matched nothing would leave the copy byte-identical to the original and hand
    back a database indistinguishable from
    ``build_shared_bssid_two_session_db``'s, which is the degradation
    ``build_perturbed_two_session_db`` exists to make impossible.
    """
    tracks = sorted(folder.glob("*.gpsjson"))
    assert len(tracks) == 1, (
        f"expected exactly one .gpsjson in {folder}, found {[t.name for t in tracks]}"
    )
    gpsjson = tracks[0]
    lines = gpsjson.read_text().splitlines(keepends=True)
    order, by_epoch = _track_fix_lines(gpsjson)
    target = None
    for k in range(1, len(order)):
        if abs((order[k] - order[k - 1]) - gap_s) < 0.5:
            target = k
            break
    assert target is not None, (
        f"no inter-fix gap of about {gap_s}s in {gpsjson.name}: the track's gap"
        " structure changed and this perturbation no longer has a target"
    )
    doomed = set()
    for epoch in order[max(0, target - drop) : target]:
        doomed.update(by_epoch[epoch])
    assert doomed, f"widening the {gap_s}s gap by {drop} fixes removed no lines"
    gpsjson.write_text("".join(line for i, line in enumerate(lines) if i not in doomed))
    return len(doomed)


def interp_radius_by_session(db):
    """Map ``bssid -> {session_id: frozenset(pos_err_m)}`` over interp-placed APs.

    The join is the D-59/D-77 derivation itself, spelled out here so a test can
    observe it independently of whatever ``backend/queries.py`` ends up doing:
    the sightings of THIS AP, in THIS session, at EXACTLY the coordinates the
    engine copied into ``ap_session``. Values, not rows -- the engine's ranked
    CTE has no tie-break, so anything that selects a row is non-deterministic.
    """
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            """SELECT a.bssid, a.session_id, s.pos_err_m
                 FROM ap_session a
                 JOIN sighting s
                   ON s.session_id = a.session_id AND s.mac = a.bssid
                  AND s.kind = 'ap' AND s.pos_source = 'interp'
                  AND s.lat = a.est_lat AND s.lon = a.est_lon
                WHERE a.est_method = 'strongest_interp'
                  AND s.pos_err_m IS NOT NULL"""
        ).fetchall()
    finally:
        con.close()
    out = {}
    for bssid, session_id, err in rows:
        out.setdefault(bssid, {}).setdefault(session_id, set()).add(err)
    return {b: {s: frozenset(v) for s, v in d.items()} for b, d in out.items()}


def bssids_with_differing_interp_radius(db):
    """BSSIDs interpolated in BOTH sessions whose error radius DIFFERS between them.

    This set is the whole point of ``build_perturbed_two_session_db``: it is
    empty on any byte-duplicate two-session database, and non-empty only when
    the second session's track was genuinely perturbed.
    """
    return {
        bssid
        for bssid, per_session in interp_radius_by_session(db).items()
        # Two sessions, and their two VALUE-SETS are not the same set.
        if len(per_session) == 2 and len(set(per_session.values())) == 2
    }


def build_perturbed_two_session_db(dest):
    """Two sessions whose SHARED BSSIDs carry DIFFERENT interpolated radii; return the db path.

    ``build_shared_bssid_two_session_db``'s four steps, plus one: after minting
    the second ``.meta``, the copy's ``.gpsjson`` track is perturbed so the
    second session's interpolated radii are not the first session's.

    **Why this builder exists in addition to that one.** Research measured that
    the byte-duplicate two-session database CANNOT catch a dropped
    ``session_id`` in the error-radius join: run WITHOUT its ``session_id``
    filter it returns every row with zero ambiguity -- 0 ambiguous APs,
    indistinguishable from the correctly scoped form -- because both sessions
    carry identical ``pos_err_m`` values. A mutation deleting ``AND session_id =
    ?`` passes there. Only DIFFERING radii make that mutation catchable, which
    is why D-78 records the blind spot explicitly and forbids folding it into
    the two-session test.

    **AMENDED by plan 04-07: the last sentence of the paragraph above is FALSE,
    and it is preserved verbatim rather than deleted so the correction is
    visible.** Differing radii are necessary and NOT sufficient. Measured by 04-07
    on the database this builder then returned, and again on the invented large
    session it ingests now (D-783): BSSIDs interpolated in both sessions carry
    unequal radii -- the promised property, delivered -- but **none of those with
    unequal radii sits at the same estimate COORDINATE in both sessions**, and for
    every observation the unscoped candidate query still returns exactly ONE
    distinct value. The mutation was applied and the whole suite,
    including a row written over this very database, stayed GREEN. The
    derivation also filters on ``lat`` and ``lon``, and widening a GPS gap moves
    the interpolated POSITION as well as lengthening the chord, so the
    coordinate predicates silently do the scoping the deleted predicate was
    supposed to do. Catching the mutation needs a BSSID whose two sessions agree
    on the COORDINATE and disagree on the RADIUS, which no re-drive of one track
    produces; :func:`build_cross_session_radius_db` is hand-built for that shape
    and is the only fixture measured to redden.

    **Nothing about this builder's own promise is withdrawn.** Two sessions with
    genuinely differing interpolated radii over an ingested capture is a property
    worth having and worth asserting -- 04-07 asserts it -- it is simply not the
    tripwire the record said it was.

    **How the radii are made to differ.** ``engine/interpolate.py:50`` writes
    ``pos_err_m = max(15, chord/2)``, so the lever is the chord. Deleting a run
    of fixes immediately before the invented track's ``PERTURBED_GAP_S`` gap widens
    that gap and lengthens the chord across it. Measured at
    ``PERTURBATION_LADDER``'s first rung: session 2 has more ``strongest_interp``
    APs than session 1, and the BSSIDs interpolated across that gap in both
    sessions carry unequal radii.

    **A third integrity cost on top of the two the sibling builder records.**
    The edited ``.gpsjson`` fails its manifest entry as well as the ``.meta``,
    so the second session reads **2 mismatch** rather than one.
    Not suppressed -- a session-scoped assertion is the correct response, not a
    quieter fixture.

    **Self-validating.** It escalates the perturbation until the property holds
    and RAISES if the ladder is exhausted. It never returns a database whose
    differing-radius set is empty, because such a database would be a silent
    duplicate of ``build_shared_bssid_two_session_db``'s while claiming to be
    the tripwire.

    Returns the database path. ``perturbed_two_session_db`` is the thin
    module-scoped fixture over it; a test that MUTATES calls this builder with
    its own ``tmp_path``.
    """
    import shutil

    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    # The pristine ingest is done ONCE and kept as a template that each rung of
    # the ladder copies, so widening the perturbation costs one further ingest
    # rather than two. Both ingests read the invented self-AP file (D-712).
    env = invented_self_aps_env(dest)
    pristine = build_invented_large_folder(dest / "first")
    base = dest / "base.db"
    first = run_prowl(
        "ingest", pristine, "--name", LARGE_NAME, "--db", base, "--json", cwd=dest,
        env=env,
    )
    assert first["returncode"] == 0, f"first invented ingest failed: {first['stderr']}"

    db = dest / "perturbed.db"
    tried = []
    for drop in PERTURBATION_LADDER:
        folder = dest / f"second-{drop}"
        shutil.copytree(pristine, folder)
        _mint_second_session_meta(folder)
        removed = _widen_track_gap(folder, PERTURBED_GAP_S, drop)

        for suffix in ("", "-wal", "-shm"):
            source = base.with_name(base.name + suffix)
            target = db.with_name(db.name + suffix)
            target.unlink(missing_ok=True)
            if source.exists():
                shutil.copy2(source, target)

        second = run_prowl(
            "ingest", folder, "--name", LARGE_NAME, "--db", db, "--json", cwd=dest,
            env=env,
        )
        assert second["returncode"] == 0, f"second ingest failed: {second['stderr']}"

        sessions = _session_count(db)
        assert sessions == 2, (
            f"expected 2 session rows in {db}, found {sessions}: the perturbed"
            " copy did not mint a distinct session"
        )
        differing = bssids_with_differing_interp_radius(db)
        tried.append((drop, removed, len(differing)))
        if differing:
            return db

    raise AssertionError(
        "no BSSID is interpolated in both sessions with a DIFFERENT error radius"
        f" after trying {tried} (drop, lines removed, differing BSSIDs)."
        " Returning this database would hand back a silent duplicate of"
        " build_shared_bssid_two_session_db's while claiming to be the"
        " session_id tripwire D-78 requires -- widen the perturbation, never"
        " the assertion"
    )


def _session_count(db):
    """The number of ``session`` rows in ``db``."""
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT count(*) FROM session").fetchone()[0]
    finally:
        con.close()


@pytest.fixture(scope="module")
def perturbed_two_session_db(tmp_path_factory):
    """``build_perturbed_two_session_db`` run once per module, for READ-ONLY consumers.

    Module-scoped for the same reason ``shared_bssid_two_session_db`` is: two
    full large-session ingests. Treat the database as immutable; a test that writes to
    it must call the builder with its own ``tmp_path``.
    """
    return build_perturbed_two_session_db(tmp_path_factory.mktemp("perturbed"))


# --- hand-built databases: shapes no ingest of the ref-drive capture can produce --

#: The engine's own schema script. These builders run it rather than declaring
#: tables inline, so a column added or a constraint tightened in the engine
#: reaches them automatically and cannot leave a hand-written CREATE behind at
#: the old shape. (``schema.sql`` also stamps ``PRAGMA user_version``, which is
#: the revision the CLI's D-21 pre-read checks.)
SCHEMA_SQL = REPO / "engine" / "schema.sql"

#: BSSIDs for the hand-built databases. **Every one is INVENTED**, drawn from
#: the documentation range this repo's ``scripts/hooks/pre-push`` enumerates in
#: its ``ALLOW`` list, and no value here is copied out of ``fixtures/``.
#:
#: That discipline is not decoration. ``fixtures/`` holds a real war-driving
#: capture, and review finding CR-01 recorded that ``.gitignore``, the history
#: purge and the hook's first guard all keyed on the fixtures/ PATH -- so an
#: identifier copied by hand into tracked source stepped around all three at
#: once. The hook's second guard greps the pushed tree for MAC-shaped and
#: high-precision-coordinate literals for exactly that reason, and it REFUSES
#: any MAC outside its allowlist. A test fixture that invented a
#: plausible-looking address would therefore fail to push even when the address
#: was harmless -- and, worse, a fixture that borrowed a real one would look
#: exactly the same in review.
SYNTHETIC_BSSIDS = ("02:00:0C:11:22:33", "06:00:0C:11:22:33", "0A:00:0C:11:22:33")

#: Coordinates for the hand-built databases: deliberately ROUND numbers, which
#: no GPS receiver ever reports and the pre-push hook's
#: ``[0-9]{1,3}\.[0-9]{6,}`` pattern therefore cannot confuse with a real fix.
SYNTHETIC_LAT = 42.0
SYNTHETIC_LON = -112.0

#: The fixture's real extremes for ``pos_err_m``. These are ENGINE OUTPUTS --
#: ``max(15, chord/2)`` over a gap -- not capture identifiers: they name no
#: network, no device and no place, so using them costs nothing and keeps the
#: ambiguous case in the range a real derivation would meet.
AMBIGUOUS_ERR_M = (19.57, 774.74)


def _blank_database(path):
    """Create ``path`` from ``engine/schema.sql`` and return an open connection.

    Asserts the schema stamped its revision, because ``schema.sql``'s tables are
    all ``IF NOT EXISTS``: running it against a file that somehow already held
    tables would SKIP them silently and hand back a database at the old shape.
    """
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_SQL.read_text())
    stamped = con.execute("PRAGMA user_version").fetchone()[0]
    assert stamped == 1, (
        f"{path} reports user_version {stamped} after running {SCHEMA_SQL.name},"
        " so the schema script did not create these tables and the rows below"
        " would land in a database of unknown shape"
    )
    return con


def _seed_session_and_run(con, session_key):
    """Insert the one ``session`` row and one ``run`` row the FKs require.

    ``sighting.run_id`` is NOT NULL and references ``run``, and ``run`` and
    ``ap_session`` both reference ``session``, so even a database built to
    exercise a single join needs this spine. Returns ``(session_id, run_id)``.
    """
    con.execute(
        "INSERT INTO session (session_key, name, collector, has_track, ingested_utc)"
        " VALUES (?, ?, ?, 1, ?)",
        (session_key, "synthetic", "hand-built test fixture", "2026-01-01T00:00:00Z"),
    )
    session_id = con.execute(
        "SELECT id FROM session WHERE session_key = ?", (session_key,)
    ).fetchone()[0]
    con.execute(
        "INSERT INTO run (session_id, run_key, cap_bytes, is_stub) VALUES (?, ?, ?, 0)",
        (session_id, f"{session_key}-01", 4096),
    )
    run_id = con.execute(
        "SELECT id FROM run WHERE session_id = ?", (session_id,)
    ).fetchone()[0]
    return session_id, run_id


def _insert_ap(con, session_id, bssid, essid, **overrides):
    """Insert the global ``ap`` row and its per-session ``ap_session`` row."""
    con.execute(
        "INSERT INTO ap (bssid, locally_admin, manufacturer) VALUES (?, 1, NULL)",
        (bssid,),
    )
    row = {
        "session_id": session_id,
        "bssid": bssid,
        "essid": essid,
        "hidden": 0,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -50,
        "is_self": 0,
        "est_lat": None,
        "est_lon": None,
        "est_method": None,
    }
    unknown = set(overrides) - set(row)
    assert not unknown, f"ap_session has no column(s) {sorted(unknown)}"
    row.update(overrides)
    columns = ", ".join(row)
    placeholders = ", ".join(f":{c}" for c in row)
    # The column list is built from this function's own fixed dict, never from
    # caller text: ``unknown`` above refuses any key that is not already in it.
    con.execute(f"INSERT INTO ap_session ({columns}) VALUES ({placeholders})", row)


def _insert_sighting(
    con, session_id, run_id, mac, t_utc, pos_source, lat, lon, pos_err_m
):
    """Insert one ``sighting`` row of ``kind='ap'``."""
    con.execute(
        "INSERT INTO sighting (session_id, run_id, t_utc, kind, mac, power, lat, lon,"
        " pos_source, pos_err_m) VALUES (?, ?, ?, 'ap', ?, -50, ?, ?, ?, ?)",
        (session_id, run_id, t_utc, mac, lat, lon, pos_source, pos_err_m),
    )


def build_degenerate_estimate_db(dest, variant):
    """A database whose one interp-placed AP has a DEGENERATE radius candidate set.

    ``variant`` is ``"ambiguous"`` or ``"orphan"``. Both hold one session, one
    run, one AP placed at ``(SYNTHETIC_LAT, SYNTHETIC_LON)`` with
    ``est_method = 'strongest_interp'``; they differ ONLY in their ``sighting``
    rows. Returns the database path.

    * ``"ambiguous"`` -- TWO ``pos_source='interp'`` sightings of that AP at
      EXACTLY the estimate coordinates, carrying two DIFFERENT ``pos_err_m``
      values. This is the degenerate case D-59 required be DETECTED rather than
      assumed away: measured 0 times on ref-drive across 53 interp APs and 116
      matched sighting rows, which is a property of one drive and not a proof.
      A derivation that takes a max, a mean or a first row reports a radius from
      a sighting that is not where the AP was placed -- the misattribution
      D-59's second hard constraint forbids.
    * ``"orphan"`` -- the AP is still ``strongest_interp``, and sightings of it
      still exist, but NONE is an ``interp`` sighting at the estimate
      coordinates, so the candidate set is EMPTY. This is the highest-value arm
      (RESEARCH Pitfall 3): it is what goes red if anyone rounds ``est_lat``,
      changes the join, or adds a ``sighting`` write path. The decoy interp
      sighting sits at DIFFERENT coordinates on purpose -- drop the coordinate
      equality from the join and this variant silently starts matching.

    **Every MAC and coordinate here is invented** -- see ``SYNTHETIC_BSSIDS``
    for why that is enforced rather than merely intended.
    """
    assert variant in ("ambiguous", "orphan"), f"unknown variant {variant!r}"
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / f"degenerate-{variant}.db"

    con = _blank_database(db)
    try:
        session_id, run_id = _seed_session_and_run(con, f"synthetic-{variant}")
        bssid = SYNTHETIC_BSSIDS[0]
        _insert_ap(
            con,
            session_id,
            bssid,
            "synthetic-estimate",
            est_lat=SYNTHETIC_LAT,
            est_lon=SYNTHETIC_LON,
            est_method="strongest_interp",
        )
        if variant == "ambiguous":
            for offset, err in enumerate(AMBIGUOUS_ERR_M):
                _insert_sighting(
                    con,
                    session_id,
                    run_id,
                    bssid,
                    100.0 + offset,
                    "interp",
                    SYNTHETIC_LAT,
                    SYNTHETIC_LON,
                    err,
                )
        else:
            # A track sighting AT the estimate (pos_err_m NULL, as every one of
            # the fixture's track sightings is) and an interp sighting
            # AWAY from it: sightings exist, the candidate set does not.
            _insert_sighting(
                con,
                session_id,
                run_id,
                bssid,
                100.0,
                "track",
                SYNTHETIC_LAT,
                SYNTHETIC_LON,
                None,
            )
            _insert_sighting(
                con,
                session_id,
                run_id,
                bssid,
                101.0,
                "interp",
                SYNTHETIC_LAT + 1.0,
                SYNTHETIC_LON + 1.0,
                AMBIGUOUS_ERR_M[0],
            )
        con.commit()
    finally:
        con.close()

    _assert_degenerate_shape(db, variant)
    return db


def _assert_degenerate_shape(db, variant):
    """Fail loudly unless ``db`` has the degenerate candidate set ``variant`` names."""
    expected = 2 if variant == "ambiguous" else 0
    con = sqlite3.connect(db)
    try:
        found = con.execute(
            """SELECT count(DISTINCT s.pos_err_m)
                 FROM ap_session a JOIN sighting s
                   ON s.session_id = a.session_id AND s.mac = a.bssid
                  AND s.kind = 'ap' AND s.pos_source = 'interp'
                  AND s.lat = a.est_lat AND s.lon = a.est_lon
                WHERE a.est_method = 'strongest_interp'"""
        ).fetchone()[0]
        interp_aps = con.execute(
            "SELECT count(*) FROM ap_session WHERE est_method = 'strongest_interp'"
        ).fetchone()[0]
    finally:
        con.close()
    assert interp_aps == 1, (
        f"{db} holds {interp_aps} strongest_interp APs, expected exactly 1"
    )
    assert found == expected, (
        f"the {variant} database offers {found} distinct pos_err_m values at the"
        f" estimate coordinate, expected {expected}: it does not have the"
        " degenerate shape its name promises and any refusal test over it would"
        " pass for the wrong reason"
    )


#: An engine-shaped radius, a short literal so the pre-push coordinate pattern
#: cannot match; 466.5 ceils to the table's ``+-467m``.
GOOD_INTERP_ERR_M = 466.5
#: Each on its OWN line: the pre-push hook's third pattern flags a decimal
#: followed on the same line by a negative decimal.
GOOD_LAT = SYNTHETIC_LAT + 1.0
GOOD_LON = SYNTHETIC_LON + 1.0


def build_mixed_estimate_db(dest):
    """A database with one GOOD interp-placed AP beside one AMBIGUOUS one (D-219).

    The ambiguous AP (``SYNTHETIC_BSSIDS[0]``) has two ``interp`` sightings at
    its estimate carrying different ``pos_err_m`` values; the good AP
    (``SYNTHETIC_BSSIDS[1]``) has exactly one, ``GOOD_INTERP_ERR_M``. The map
    must serve the good AP with that exact radius and count the other. No
    ``gps_fix`` row is seeded, so the route's bounds arm cannot refuse the
    synthetic positions. Every MAC and coordinate is invented; see
    ``SYNTHETIC_BSSIDS``. Returns the database path.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "mixed-estimate.db"

    con = _blank_database(db)
    try:
        session_id, run_id = _seed_session_and_run(con, "synthetic-mixed")
        bad = SYNTHETIC_BSSIDS[0]
        _insert_ap(
            con,
            session_id,
            bad,
            "synthetic-ambiguous",
            est_lat=SYNTHETIC_LAT,
            est_lon=SYNTHETIC_LON,
            est_method="strongest_interp",
        )
        for offset, err in enumerate(AMBIGUOUS_ERR_M):
            _insert_sighting(
                con,
                session_id,
                run_id,
                bad,
                100.0 + offset,
                "interp",
                SYNTHETIC_LAT,
                SYNTHETIC_LON,
                err,
            )
        good = SYNTHETIC_BSSIDS[1]
        _insert_ap(
            con,
            session_id,
            good,
            "synthetic-good",
            est_lat=GOOD_LAT,
            est_lon=GOOD_LON,
            est_method="strongest_interp",
        )
        _insert_sighting(
            con,
            session_id,
            run_id,
            good,
            102.0,
            "interp",
            GOOD_LAT,
            GOOD_LON,
            GOOD_INTERP_ERR_M,
        )
        con.commit()
    finally:
        con.close()

    _assert_mixed_shape(db)
    return db


def _assert_mixed_shape(db):
    """Fail loudly unless ``db`` is one good and one ambiguous interp AP, no track."""
    con = sqlite3.connect(db)
    try:
        interp_aps = con.execute(
            "SELECT count(*) FROM ap_session WHERE est_method = 'strongest_interp'"
        ).fetchone()[0]
        per_ap = {}
        for bssid in SYNTHETIC_BSSIDS[:2]:
            per_ap[bssid] = con.execute(
                """SELECT count(DISTINCT s.pos_err_m)
                     FROM ap_session a JOIN sighting s
                       ON s.session_id = a.session_id AND s.mac = a.bssid
                      AND s.kind = 'ap' AND s.pos_source = 'interp'
                      AND s.lat = a.est_lat AND s.lon = a.est_lon
                    WHERE a.bssid = ?""",
                (bssid,),
            ).fetchone()[0]
        fixes = con.execute("SELECT count(*) FROM gps_fix").fetchone()[0]
    finally:
        con.close()
    assert interp_aps == 2, f"{db} holds {interp_aps} strongest_interp APs, expected 2"
    assert per_ap[SYNTHETIC_BSSIDS[0]] == 2 and per_ap[SYNTHETIC_BSSIDS[1]] == 1, (
        f"the mixed database offers distinct radii {per_ap}, expected 2 for the"
        " ambiguous AP and 1 for the good one: it does not have the shape its"
        " name promises and any survival test over it would pass for the wrong reason"
    )
    assert fixes == 0, f"{db} holds {fixes} gps_fix rows, expected 0"


#: The ESSID a NULL ``ap_session.essid`` must NOT be confused with. ``engine/schema.sql``
#: declares the column ``TEXT`` -- nullable -- while an AP broadcasting a blank name
#: stores the EMPTY STRING and is flagged ``hidden`` beside it. The two are different
#: measured states (D-67), and ``build_null_essid_db`` puts one of each in one session
#: so a test can assert the API keeps them apart rather than collapsing one onto the
#: other. Invented; it names nothing in any capture.
EMPTY_ESSID = ""


def build_null_essid_db(dest):
    """A one-session database holding a NULL essid AND an empty-string essid.

    ``engine/schema.sql:63`` declares ``ap_session.essid TEXT`` with no ``NOT NULL``,
    so a NULL is a state the SCHEMA permits. Today's ingest path cannot write one --
    ``engine/ingest.py`` always stores a ``str`` -- which is exactly why a hand-built
    database is the only way to reach it, and why review finding CR-01 found the
    response models rejecting a row the schema allows. Returns the database path.

    Two APs, not one, and that is the point of the builder rather than a spare row:
    a fix that coalesced NULL to ``""`` would satisfy a single-row test and would
    silently merge two different measured facts. The pair makes the distinction
    assertable from the outside.

    **Every address here is invented** -- see ``SYNTHETIC_BSSIDS``.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "null-essid.db"

    con = _blank_database(db)
    try:
        session_id, _run_id = _seed_session_and_run(con, "synthetic-null-essid")
        _insert_ap(con, session_id, SYNTHETIC_BSSIDS[0], None)
        _insert_ap(con, session_id, SYNTHETIC_BSSIDS[1], EMPTY_ESSID, hidden=1)
        con.commit()
    finally:
        con.close()

    _assert_null_essid_shape(db)
    return db


def _assert_null_essid_shape(db):
    """Fail loudly unless ``db`` holds exactly one NULL essid and one empty one."""
    con = sqlite3.connect(db)
    try:
        nulls = con.execute(
            "SELECT count(*) FROM ap_session WHERE essid IS NULL"
        ).fetchone()[0]
        empties = con.execute(
            "SELECT count(*) FROM ap_session WHERE essid = ''"
        ).fetchone()[0]
    finally:
        con.close()
    assert (nulls, empties) == (1, 1), (
        f"the null-essid database holds {nulls} NULL and {empties} empty ESSIDs,"
        " expected exactly 1 of each: it does not have the shape its name promises"
        " and a test over it would pass for the wrong reason"
    )


#: A fourth invented address, drawn from the same documentation range
#: ``SYNTHETIC_BSSIDS`` enumerates and for the same reason. ``build_half_positioned_db``
#: needs FOUR APs -- one per ``(est_lat, est_lon)`` nullity combination -- and that
#: tuple holds three.
HALF_POSITIONED_UNPLACED_BSSID = "0E:00:0C:11:22:33"


def build_half_positioned_db(dest):
    """A one-session database whose four APs cover every ``(est_lat, est_lon)`` nullity.

    One AP with BOTH coordinates, one with a latitude and NO longitude, one with a
    longitude and NO latitude, one with neither. Returns the database path.

    Review finding CR-02: ``map_features`` selects features on
    ``est_lat IS NOT NULL AND est_lon IS NOT NULL`` while counting the missing on
    ``est_lat IS NULL``, and those two predicates do not partition ``ap_session``.
    The two half-null rows are the ones that fall between them -- present in neither
    the map nor the legend -- and BOTH mirror cases are built, because a counter
    fixed only for the ``est_lon IS NULL`` half would still lose the other.

    Today's engine writes both coordinates from one correlated subquery and so never
    produces this state; the defect is in the guard, not in the data, which is why
    the database is hand-built. **Every address and coordinate here is invented** --
    see ``SYNTHETIC_BSSIDS`` and ``SYNTHETIC_LAT``.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "half-positioned.db"

    con = _blank_database(db)
    try:
        session_id, _run_id = _seed_session_and_run(con, "synthetic-half-positioned")
        _insert_ap(
            con,
            session_id,
            SYNTHETIC_BSSIDS[0],
            "synthetic-both",
            est_lat=SYNTHETIC_LAT,
            est_lon=SYNTHETIC_LON,
            est_method="strongest_sighting",
        )
        _insert_ap(
            con,
            session_id,
            SYNTHETIC_BSSIDS[1],
            "synthetic-lat-only",
            est_lat=SYNTHETIC_LAT,
            est_lon=None,
            est_method="strongest_sighting",
        )
        _insert_ap(
            con,
            session_id,
            SYNTHETIC_BSSIDS[2],
            "synthetic-lon-only",
            est_lat=None,
            est_lon=SYNTHETIC_LON,
            est_method="strongest_sighting",
        )
        _insert_ap(con, session_id, HALF_POSITIONED_UNPLACED_BSSID, "synthetic-neither")
        con.commit()
    finally:
        con.close()

    _assert_half_positioned_shape(db)
    return db


def _assert_half_positioned_shape(db):
    """Fail loudly unless ``db`` holds one AP of each coordinate-nullity combination."""
    con = sqlite3.connect(db)
    try:
        found = dict(
            con.execute(
                "SELECT (est_lat IS NULL) * 2 + (est_lon IS NULL), count(*)"
                " FROM ap_session GROUP BY 1"
            ).fetchall()
        )
    finally:
        con.close()
    assert found == {0: 1, 1: 1, 2: 1, 3: 1}, (
        f"the half-positioned database's coordinate-nullity census is {found},"
        " expected exactly one AP in each of the four combinations: it does not"
        " have the shape its name promises and a completeness test over it would"
        " pass for the wrong reason"
    )


#: ``CAFÉ`` and ``café`` differ only by the case of a NON-ASCII letter;
#: ``Cafeteria`` is the ASCII near-miss that must not match a search for
#: ``café``. All three are invented.
CASED_ESSIDS = ("CAFÉ", "café", "Cafeteria")


def build_cased_ssid_db(dest):
    """A database holding two ESSIDs that differ ONLY by non-ASCII case; return its path.

    Three invented ESSIDs: ``CAFÉ``, ``café`` and ``Cafeteria``. The first two
    differ only in case, and the differing letter is non-ASCII; the third is an
    ASCII near-miss that must NOT be returned by a search for ``café``.

    **The measurement this pins.** SQLite's built-in ``LIKE`` and ``lower()``
    fold ASCII only: measured, ``'CAFÉ' LIKE '%é%'`` returns 0 rows and
    ``lower('Ä')`` returns ``'Ä'``. So an accented SSID silently fails to match
    its own name -- the second silent-wrong-answer bug D-76 exists to close,
    alongside the ``_``-wildcard over-match D-63 identified. Python's
    ``str.casefold`` is Unicode-correct, which is why D-76 replaced
    ``LIKE ... ESCAPE`` with ``instr()`` over a registered casefold function.

    **Why the ref-drive capture cannot exercise this.** It has 6 non-ASCII ESSIDs
    and ALL SIX use U+2019, the right single quotation mark -- a character with
    no case. Cased non-ASCII text simply does not occur in it, so a
    fixture-only test would report green against a search that cannot find
    accented names. Named here so the blind spot is not quietly treated as
    covered.

    Every ESSID, BSSID and coordinate below is INVENTED; see
    ``SYNTHETIC_BSSIDS``.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "cased-ssid.db"

    con = _blank_database(db)
    try:
        session_id, _run_id = _seed_session_and_run(con, "synthetic-cased-ssid")
        for bssid, essid in zip(SYNTHETIC_BSSIDS, CASED_ESSIDS, strict=True):
            _insert_ap(con, session_id, bssid, essid)
        con.commit()
    finally:
        con.close()

    con = sqlite3.connect(db)
    try:
        stored = [
            r[0] for r in con.execute("SELECT essid FROM ap_session ORDER BY bssid")
        ]
    finally:
        con.close()
    assert sorted(stored) == sorted(CASED_ESSIDS), (
        f"{db} stored {stored!r}, expected {list(CASED_ESSIDS)!r}: the cased pair"
        " did not survive the round trip, so nothing here tests case folding"
    )
    return db


# --- the cross-session radius tripwire (appended by plan 04-07) -------------
#
# Appended, never editing a line above: this file is APPEND-ONLY and six test
# modules import from it.


def build_cross_session_radius_db(dest):
    """Two sessions placing ONE BSSID at the SAME coordinates with DIFFERENT radii.

    **This builder exists because a MEASUREMENT falsified the recorded plan for
    catching a dropped ``session_id`` in ``queries.err_for_estimate``'s candidate
    query.** D-78, ``04-RESEARCH.md`` and this file's own
    ``build_perturbed_two_session_db`` docstring all record that DIFFERING
    interpolated radii are what make that mutation catchable, and that the
    byte-duplicate two-session database cannot catch it. The first half is false.

    *Measured by plan 04-07, on the database ``build_perturbed_two_session_db``
    actually returns:* 53 BSSIDs are interpolated in both sessions, **52 carry
    unequal radii** -- the property that builder promises, and it delivers it --
    but **0 of those 52 sit at the same estimate COORDINATES in both sessions**,
    and for **all 106** observations the candidate query run WITHOUT its
    ``session_id`` predicate still returns exactly ONE distinct value. The
    mutation therefore survives the perturbed database too, and the whole suite
    stays green under it.

    *Why, stated mechanically:* the candidate query filters on ``lat = ? AND
    lon = ?`` as well, binding THAT observation's own estimate coordinates. The
    perturbation widens a GPS gap, which moves the interpolated POSITION as well
    as lengthening the chord the radius is computed from -- so the coordinate
    predicate silently does the scoping the deleted ``session_id`` predicate was
    supposed to do. Differing radii are not sufficient. What is required is a
    BSSID whose two sessions agree on the estimate COORDINATE and disagree on the
    RADIUS, and no real re-drive produces that, because a different drive
    positions the AP somewhere slightly different.

    So this is hand-built, in the shape ``build_degenerate_estimate_db`` already
    uses: one ``ap`` row, two sessions, two ``ap_session`` rows at the SAME
    ``(SYNTHETIC_LAT, SYNTHETIC_LON)`` and both ``strongest_interp``, and one
    ``interp`` sighting per session at exactly those coordinates carrying that
    session's own ``AMBIGUOUS_ERR_M`` value.

    Correctly scoped, each session's candidate set holds ONE value and the two
    observations report DIFFERENT radii. With ``AND session_id = ?`` deleted, the
    set holds TWO and ``AmbiguousEstimateError`` is raised for both -- a 500 at
    the boundary. That is a loud, unambiguous red, and it is the only shape
    measured to produce one.

    **Self-validating, and its assertion is the tripwire restated.** It refuses
    to return a database unless the scoped candidate set is single-valued per
    session AND the unscoped one is not, so it can never silently degrade into a
    database over which the mutation would survive -- which is precisely what
    happened to the fixture it supplements.

    Every MAC and coordinate is INVENTED; see ``SYNTHETIC_BSSIDS``.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    db = dest / "cross-session-radius.db"

    bssid = SYNTHETIC_BSSIDS[0]
    con = _blank_database(db)
    try:
        for index, err in enumerate(AMBIGUOUS_ERR_M):
            session_id, run_id = _seed_session_and_run(con, f"cross-radius-{index}")
            if index == 0:
                _insert_ap(
                    con,
                    session_id,
                    bssid,
                    "synthetic-estimate",
                    est_lat=SYNTHETIC_LAT,
                    est_lon=SYNTHETIC_LON,
                    est_method="strongest_interp",
                )
            else:
                # The GLOBAL ap row already exists -- `ap` is keyed by BSSID and
                # that is the whole premise of D-68's array. Only the per-session
                # row is added here, which is why `_insert_ap` (which inserts
                # both) cannot be reused for the second session.
                con.execute(
                    "INSERT INTO ap_session (session_id, bssid, essid, hidden,"
                    " channel, band, security_class, best_power, is_self, est_lat,"
                    " est_lon, est_method)"
                    " VALUES (?, ?, 'synthetic-estimate', 0, 6, '2.4', 'wpa2', -50,"
                    " 0, ?, ?, 'strongest_interp')",
                    (session_id, bssid, SYNTHETIC_LAT, SYNTHETIC_LON),
                )
            _insert_sighting(
                con,
                session_id,
                run_id,
                bssid,
                100.0 + index,
                "interp",
                SYNTHETIC_LAT,
                SYNTHETIC_LON,
                err,
            )
        con.commit()
    finally:
        con.close()

    _assert_cross_session_radius_shape(db)
    return db


def _assert_cross_session_radius_shape(db):
    """Refuse to hand back a database the ``session_id`` mutation would survive."""
    con = sqlite3.connect(db)
    try:
        sessions = con.execute("SELECT count(*) FROM session").fetchone()[0]
        scoped = [
            row[0]
            for row in con.execute(
                """SELECT count(DISTINCT s.pos_err_m)
                     FROM ap_session a JOIN sighting s
                       ON s.session_id = a.session_id AND s.mac = a.bssid
                      AND s.kind = 'ap' AND s.pos_source = 'interp'
                      AND s.lat = a.est_lat AND s.lon = a.est_lon
                    WHERE a.est_method = 'strongest_interp'
                    GROUP BY a.session_id"""
            ).fetchall()
        ]
        unscoped = con.execute(
            """SELECT count(DISTINCT s.pos_err_m)
                 FROM ap_session a JOIN sighting s
                   ON s.mac = a.bssid AND s.kind = 'ap'
                  AND s.pos_source = 'interp'
                  AND s.lat = a.est_lat AND s.lon = a.est_lon
                WHERE a.est_method = 'strongest_interp'"""
        ).fetchone()[0]
    finally:
        con.close()
    assert sessions == 2, f"{db} holds {sessions} sessions, expected 2"
    assert scoped == [1, 1], (
        f"{db}'s session-scoped candidate sets hold {scoped} distinct radii,"
        " expected exactly one each: the correctly scoped code would raise here"
        " and the tripwire below could not tell a refusal from a detection"
    )
    assert unscoped == 2, (
        f"{db}'s UNSCOPED candidate set holds {unscoped} distinct radii, expected"
        " 2. With only one value there, deleting `AND session_id = ?` returns the"
        " same answer as keeping it and this database would be a silent duplicate"
        " of one the mutation already survives -- the exact failure that made this"
        " builder necessary"
    )


def client_over(db_path, tmp_path):
    """An UN-ENTERED ``TestClient`` serving a database that ALREADY EXISTS.

    ``build_client`` fixes the database at ``<tmp_path>/api.db``, which is right for
    a test that ingests through the route and wrong for a row whose whole subject is
    a database one of the builders above already produced. The path is passed to
    ``create_app`` as a STARTUP value, never as a request field (D-48), and the
    caller enters it so the lifespan runs against that file rather than against a
    path assigned after the fact.

    ``raise_server_exceptions=False`` for the reason ``build_client`` records: a row
    asserting a status would otherwise never see a 500 at all.

    Lives here rather than in one test module because more than one module now needs
    it, and two copies of "how a test points an app at a hand-built database" are two
    things that can disagree about whether the lifespan ran.
    """
    from fastapi.testclient import TestClient

    from backend.app import create_app

    app = create_app(
        db_path=str(db_path), capture_root=str(build_capture_root(tmp_path))
    )
    # base_url: create_app answers loopback Host headers only (WR-07).
    return TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1")


# --- Phase 05: static bundle and meta-less folder builders ------------------
#
# Appended by plan 05-02, and still APPEND-ONLY: everything below adds to this
# file and rewrites nothing above it. Neither builder needs an import this
# module does not already hold at the top, and if one ever does the import goes
# INSIDE the function, for the reason ``build_client`` records -- a module
# import at the bottom of this file is a measured ruff ``E402`` failure at this
# repo's configuration.
#
# Both follow the builder+fixture rule stated at ``build_client``: a test that
# only READS takes the thin fixture; a test that MUTATES -- ingests, serves, or
# deletes -- calls the builder with its OWN ``tmp_path``, so a destructive run
# can never reach another test's tree.


#: The marker string ``build_fake_dist``'s index page carries, and the only
#: thing a static-serving row should match on to prove it got the BUNDLE rather
#: than the D-03 unbuilt page. A bare ``<html`` would match both.
#:
#: **Was ``"PROWL"`` and did not discriminate** (found by plan 05-07, fixed here).
#: ``backend/app.py``'s D-03 diagnostic page emits ``<h1>PROWL</h1>``, so the bare
#: product name matched the unbuilt page as readily as the bundle -- the exact
#: confusion this constant's own docstring says it exists to prevent. V-20 relied
#: on it as its ONLY bundle-vs-unbuilt discriminator (its other two assertions,
#: ``200`` and ``text/html``, are both true of the D-03 page too), so that row was
#: measuring nothing about which page it got. The value is now a string that
#: appears in the fake bundle and NOWHERE in ``backend/``; a grep gate below keeps
#: it that way.
FAKE_DIST_MARKER = "prowl-fake-dist-bundle-marker"

#: The one asset the fake bundle emits, referenced ABSOLUTELY from the index as
#: ``/assets/x.js``. A real ``vite build`` emits a CONTENT-HASHED name here
#: (``index-Bouzf-2h.js``, measured in 05-RESEARCH.md § Pattern 1), so no test
#: may hardcode a hash; this fixed name exists only because the fake builder
#: chooses it.
FAKE_DIST_ASSET = "assets/x.js"


def build_fake_dist(dest):
    """Write a minimal FAKE Vite output tree at ``dest`` and return the path.

    Layout::

        index.html          a module <script src="/assets/x.js"> plus the marker
        assets/x.js         a one-line JS body

    **It is FAKE on purpose, and that is the whole reason this builder exists.**
    The pytest suite must never require ``npm`` or a ``vite build`` to run: the
    static-serving rows (V-09, V-10, V-11, V-20) assert on the MOUNT's behaviour
    -- which paths answer, with which status and which content type, and that the
    API routes still win -- and none of that is a claim about Vite's output. A
    suite that shelled out to a bundler would make every backend row depend on a
    node toolchain and on network access to install it, which the offline
    constraint in spec section 11 rules out.

    Two measured properties of a REAL build the fake deliberately does not
    imitate, recorded here so no test mistakes the fake for the contract
    (05-RESEARCH.md § Pattern 1):

    * asset names are CONTENT-HASHED (``index-Bouzf-2h.js``), so a test that
      pinned ``/assets/x.js`` as the bundle's asset name would be pinning this
      builder, not Vite;
    * the asset URL in ``index.html`` is content-hashed AND carries the ``/app/``
      base, which this fake imitates in SHAPE (the prefix) but not in NAME (the
      hash) -- see ``test_the_served_page_can_load_its_own_script``;
    * files in ``public/`` land at the dist ROOT (``favicon.ico``, measured 200),
      which is why the mount has to serve root-level files and not only
      ``/assets`` -- a mount scoped to ``/assets`` passes every test written
      against this fake and 404s the first favicon in production.

    **Ships its own shape assertion**, following ``_assert_degenerate_shape``'s
    precedent, and that placement is deliberate: this IS V-09's anti-vacuity arm.
    A dist whose files were never written would let "the bundle is served" pass
    against a mount that served nothing, and copy-pasting the check into each of
    the four consuming rows is four places it can be forgotten.
    """
    dest = pathlib.Path(dest)
    (dest / "assets").mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_text(
        "<!doctype html>\n"
        '<html lang="en">\n'
        "  <head>\n"
        '    <meta charset="utf-8" />\n'
        f"    <title>{FAKE_DIST_MARKER}</title>\n"
        # The src is prefixed with the SPA mount, because a real `vite build`
        # emits exactly that: `base` is "/app/" in frontend/vite.config.ts, for
        # the reason measured in plan 05-12 -- with vite's default base the page
        # references /assets/index-<hash>.js, the API owns the root, and the
        # served page 404s its own script while every row below still passes.
        f'    <script type="module" src="/app/{FAKE_DIST_ASSET}"></script>\n'
        "  </head>\n"
        f'  <body><div id="root">{FAKE_DIST_MARKER}</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )
    (dest / FAKE_DIST_ASSET).write_text(
        'document.getElementById("root").textContent = "PROWL";\n',
        encoding="utf-8",
    )
    _assert_fake_dist_shape(dest)
    return dest


def _assert_fake_dist_shape(dest):
    """Fail loudly unless ``dest`` holds both fake-bundle files and both are non-empty.

    Existence is not enough: a zero-byte ``index.html`` is served with status 200
    and an empty body, so a row asserting "the bundle is served" would pass while
    the operator saw the blank page D-03 exists to prevent.
    """
    dest = pathlib.Path(dest)
    for relative in ("index.html", FAKE_DIST_ASSET):
        path = dest / relative
        assert path.is_file(), (
            f"{path} was not written, so every static-serving assertion over"
            f" {dest} would be made against a bundle that does not exist"
        )
        size = path.stat().st_size
        assert size > 0, (
            f"{path} is {size} bytes. An empty file still answers 200 with an"
            " empty body, which is exactly the blank page D-03 forbids, so a"
            " row asserting the bundle is served would pass over it"
        )
    index = (dest / "index.html").read_text(encoding="utf-8")
    assert FAKE_DIST_MARKER in index, (
        f"{dest / 'index.html'} does not contain {FAKE_DIST_MARKER!r}: a test"
        " distinguishing the bundle from the D-03 unbuilt page has nothing to"
        " match on but generic HTML, which both pages carry"
    )


@pytest.fixture
def fake_dist(tmp_path):
    """A fresh fake ``dist/`` tree under this test's ``tmp_path``.

    Function-scoped: the tree is three files and costs nothing to rebuild, and a
    shared one would let a row that deleted ``index.html`` to reach the D-03
    unbuilt branch break the next row's bundle.
    """
    return build_fake_dist(tmp_path / "dist")


def build_session_folder_without_meta(dest, name="nometa"):
    """``build_synthetic_folder`` with the ``.meta`` removed; returns the folder.

    DERIVED from the base builder rather than written from scratch, which is the
    precedent ``_mint_second_session_meta`` and ``_widen_track_gap`` set: a second
    hand-written folder would be free to drift from the first, and then a
    difference between a session WITH a manifest-era ``.meta`` and one without it
    would no longer be the only difference under test.

    **The property this folder exists to supply**, which the ref-drive capture cannot:
    a legacy collector folder carrying no ``.meta`` at all. Two frozen engine
    behaviours act on that absence (D-37 freezes both, so any correction lives
    above the engine):

    * ``engine/ingest.py:105`` writes the literal ``'legacy airodump'`` for
      ``collector`` when there is no ``.meta`` to read one from;
    * ``engine/ingest.py:109`` writes ``int(meta.get('airodump_restarts', 0) or 0)``
      -- so a session that never DECLARED a restart count is recorded as ``0``,
      indistinguishable from one that declared zero. That invented zero is D-19,
      and V-12 is the row that pins it.

    The manifest is left listing the ``.meta`` it no longer has, deliberately: a
    file listed in a ``.sha256`` and absent from disk is a real integrity state
    the engine already reports, and rewriting the manifest here would quietly
    make this folder cleaner than the legacy case it stands in for.

    **Ships its own shape assertion.** The absence is the entire subject, and an
    absence claim made over a folder that still had its ``.meta`` would be
    vacuous -- V-12's card row would report ``unknown`` or ``0`` for reasons
    unrelated to what it thinks it is measuring.
    """
    folder = build_synthetic_folder(dest, name=name)
    for meta in folder.glob("*.meta"):
        meta.unlink()
    _assert_no_meta(folder)
    return folder


def _assert_no_meta(folder):
    """Fail loudly unless ``folder`` has no ``.meta`` and still has its capture members.

    Both halves are required. Without the first, the absence V-12 rests on was
    never achieved. Without the second, a builder that had deleted the whole
    folder would satisfy the first and hand back a directory no ingest can read,
    turning a measurement about a MISSING MANIFEST into a measurement about a
    missing capture.
    """
    folder = pathlib.Path(folder)
    metas = sorted(p.name for p in folder.glob("*.meta"))
    assert metas == [], (
        f"{folder} still holds {metas}: the no-.meta property was not achieved,"
        " and the V-12 card row's absence claim would be vacuous -- it would"
        " read a session whose collector and restart count came from a manifest"
    )
    for suffix in ("*.cap", "*.csv", "*.gpsjson"):
        members = sorted(p.name for p in folder.glob(suffix))
        assert members, (
            f"{folder} holds no {suffix} member. A folder stripped of its"
            " captures satisfies the .meta-absence check above while being"
            " unreadable by any ingest, so the row over it would measure a"
            " missing capture and report it as a missing manifest"
        )


@pytest.fixture
def session_folder_without_meta(tmp_path):
    """A fresh meta-less collector folder plus a fresh database path for it.

    Shaped like ``synthetic_session`` so the two are interchangeable at a call
    site that only cares which folder it is pointed at.
    """
    folder = build_session_folder_without_meta(tmp_path / "nometa")
    return {"folder": folder, "name": "nometa", "db": str(tmp_path / "nometa.db")}


# --- Quick task 260929-iv1: the trackless (no-GPS) collector folder ---------
#
# Still APPEND-ONLY, and still no module-level import: anything this builder
# needs beyond the top-of-file set goes INSIDE the function, for the reason the
# phase-05 block above records -- an import down here is a measured ruff E402.


def build_session_folder_without_track(dest, name="notrack"):
    """``build_synthetic_folder`` with every track file removed; returns the folder.

    DERIVED from the base builder, the precedent
    ``build_session_folder_without_meta`` sets: a second hand-written folder
    would be free to drift, and then a difference between a session WITH a GPS
    track and one without it would no longer be the only difference under test.

    **The property this folder exists to supply**, which no other builder can:
    a real collector folder carrying ``.cap`` / ``.csv`` / ``_log.csv`` /
    ``.meta`` / ``.sha256`` and **no ``.gpsjson`` and no ``.gps``**. This is the
    operator's PRIMARY capture shape -- their rig does not record GPS by default
    -- not an edge case. Every other ``has_track = 0`` row in this suite
    manufactures its session with a direct SQL ``INSERT`` (D-12 / V-16), which
    covers the RENDER side and leaves the INGEST side untested.

    The manifest is left listing the ``.gpsjson`` it no longer has, deliberately
    and for the same reason the meta-less builder leaves its own stale line:
    rewriting it here would quietly make this folder cleaner than the case it
    stands in for. Measured, the stale line costs nothing observable -- discovery
    walks the DISK, so the absent track is never registered at all and the
    session reports ``files 9, verified 8, mismatch 0``, the base builder's
    figures minus the track.

    **The name-prefix trap, and why the test over this folder must assert
    non-zero APs.** ``ingest_session`` discovers increments by the session name's
    prefix. Handed a name that does not match the files (``nogps-test`` against
    ``notrack-01.*``) it exits **0** and writes a session row with zero runs,
    zero source files, zero APs -- a silent EMPTY ingest. That is the same prefix
    rule behind phase-05's CR-02, and it is measured here: ``runs 0, files 0,
    aps 0, clients 0, sightings 0, has_track 0``. A silently-empty ingest and a
    genuine trackless ingest are INDISTINGUISHABLE on ``gps_fix == 0``,
    ``has_track == false`` and ``percent_located == 0.0``. Only a non-zero
    AP/client count separates them. So this builder names the session correctly
    by construction, and any row over it must carry that arm.

    **Ships its own shape assertion.** The absence is the entire subject, and an
    absence claim made over a folder that still had its track would be vacuous.
    """
    folder = build_synthetic_folder(dest, name=name)
    for track in list(folder.glob("*.gpsjson")) + list(folder.glob("*.gps")):
        track.unlink()
    _assert_no_track(folder)
    return folder


def _assert_no_track(folder):
    """Fail loudly unless ``folder`` has no track file and still has its captures.

    Both halves are required, exactly as in ``_assert_no_meta``. Without the
    first, the absence the trackless rows rest on was never achieved and every
    ``gps_fix == 0`` claim below is about a folder that had a track. Without the
    second, a builder that had deleted the whole folder would satisfy the first
    and hand back a directory no ingest can read -- turning a measurement about a
    MISSING TRACK into a measurement about a missing capture, which is precisely
    the silent-empty-ingest confusion the builder's docstring warns about.

    Both ``.gpsjson`` (``gpspipe -w`` JSON lines, what the engine reads) and
    ``.gps`` (the older plain variant) are checked: a folder that kept a ``.gps``
    is not a trackless folder even if the engine would ignore it, and a future
    reader would be entitled to believe it was.
    """
    folder = pathlib.Path(folder)
    tracks = sorted(
        p.name for p in list(folder.glob("*.gpsjson")) + list(folder.glob("*.gps"))
    )
    assert tracks == [], (
        f"{folder} still holds {tracks}: the no-track property was not achieved,"
        " and every gps_fix/has_track/percent_located claim over this folder"
        " would be vacuous -- it would read a session that HAD a GPS track"
    )
    for suffix in ("*.cap", "*.csv", "*.meta"):
        members = sorted(p.name for p in folder.glob(suffix))
        assert members, (
            f"{folder} holds no {suffix} member. A folder stripped of its"
            " captures satisfies the track-absence check above while being"
            " unreadable by any ingest, so a row over it would measure a silent"
            " EMPTY ingest and report it as a successful trackless one"
        )


@pytest.fixture
def session_folder_without_track(tmp_path):
    """A fresh trackless collector folder plus a fresh database path for it.

    Shaped like ``synthetic_session`` and ``session_folder_without_meta`` so the
    three are interchangeable at a call site that only cares which folder it is
    pointed at. ``name`` is the value that must be handed to ``ingest_session``:
    passing anything else triggers the silent empty ingest the builder documents.
    """
    folder = build_session_folder_without_track(tmp_path / "notrack")
    return {"folder": folder, "name": "notrack", "db": str(tmp_path / "notrack.db")}


# --- constructed pcap builders (07.1 Wave 0) ---------------------------------
#
# Pure byte builders: none of them reads fixtures/. ref-drive is one run of raw
# 802.11 with no radiotap, no EAPOL-Key, no SAE Confirm and no TSF above 2**63
# (RESEARCH Pitfall 12), so every one of those paths is exercised on frames built
# here. Every address a test passes comes from ``synthetic_bssid`` or
# ``SYNTHETIC_BSSIDS``; no MAC literal is written outside the pre-push hook's
# ALLOW list.

#: pcap global-header magic numbers, keyed by the ``magic`` argument of
#: ``build_pcap``: (struct endian, magic as written in that endian, divisor).
_PCAP_MAGIC = {
    "le_us": ("<", 0xA1B2C3D4, 10**6),
    "be_us": (">", 0xA1B2C3D4, 10**6),
    "le_ns": ("<", 0xA1B23C4D, 10**9),
    "be_ns": (">", 0xA1B23C4D, 10**9),
}

#: The 802.2 LLC/SNAP header that announces an EAPOL payload (EtherType 0x888E).
EAPOL_LLC_SNAP = b"\xaa\xaa\x03\x00\x00\x00\x88\x8e"

#: Broadcast, the destination of every constructed beacon.
_BROADCAST = b"\xff" * 6


def synthetic_bssid(nic):
    """A synthetic BSSID whose last octet is ``nic``, built at RUNTIME.

    The prefix is the hook's ALLOW-listed documentation address; only
    ``synthetic_bssid(0x33)`` equals an allow-listed literal, and no other
    value this returns is ever written down in a tracked file.
    """
    return "00:00:0C:11:22:" + f"{nic:02X}"


def mac_bytes(text):
    """The 6 bytes of a colon-separated MAC address."""
    return bytes.fromhex(text.replace(":", ""))


def build_pcap(path, records, linktype=105, magic="le_us"):
    """Write a classic pcap file at ``path`` and return the path.

    ``records`` is a list of ``(t_utc_float, frame_bytes)``. ``magic`` is one of
    ``le_us`` / ``be_us`` / ``le_ns`` / ``be_ns``; the fractional timestamp is
    written in the unit that magic declares.
    """
    endian, number, divisor = _PCAP_MAGIC[magic]
    out = bytearray(
        struct.pack(endian + "IHHiIII", number, 2, 4, 0, 0, 65535, linktype)
    )
    for t_utc, frame in records:
        sec = int(t_utc)
        frac = round((t_utc - sec) * divisor)
        out += struct.pack(endian + "IIII", sec, frac, len(frame), len(frame))
        out += frame
    path = pathlib.Path(path)
    path.write_bytes(bytes(out))
    return path


def ie(eid, body):
    """One information element: id byte, length byte, body."""
    return bytes([eid, len(body)]) + body


def _mgmt_header(subtype, addr1, addr2, addr3):
    fc = bytes([(subtype << 4) | (0 << 2), 0])
    return fc + b"\x00\x00" + addr1 + addr2 + addr3 + b"\x00\x00"


def rsn_ie(
    group=b"\x00\x0f\xac\x04",
    pairwise=(b"\x00\x0f\xac\x04",),
    akm=(b"\x00\x0f\xac\x02",),
    caps=None,
    pmkid_count=None,
    group_mgmt=None,
    truncate_after=None,
    pairwise_count=None,
):
    """A whole RSN element (id 48) with the optional tail fields as given.

    ``caps``, ``pmkid_count`` and ``group_mgmt`` are written only when not None
    (a later one implies the earlier ones, written as zero). ``truncate_after``
    names the last field kept (``version``, ``group``, ``pairwise``, ``akm``,
    ``caps``, ``pmkid``). ``pairwise_count`` overrides the declared count so a
    test can build an element that claims more selectors than it holds.
    """
    if group_mgmt is not None and pmkid_count is None:
        pmkid_count = 0
    if pmkid_count is not None and caps is None:
        caps = 0
    parts = [("version", struct.pack("<H", 1)), ("group", group)]
    count = len(pairwise) if pairwise_count is None else pairwise_count
    parts.append(("pairwise", struct.pack("<H", count) + b"".join(pairwise)))
    parts.append(("akm", struct.pack("<H", len(akm)) + b"".join(akm)))
    if caps is not None:
        parts.append(("caps", struct.pack("<H", caps)))
    if pmkid_count is not None:
        parts.append(
            ("pmkid", struct.pack("<H", pmkid_count) + b"\x00" * 16 * pmkid_count)
        )
    if group_mgmt is not None:
        parts.append(("group_mgmt", group_mgmt))
    body = b""
    for name, chunk in parts:
        body += chunk
        if name == truncate_after:
            break
    return ie(48, body)


def wpa1_ie(
    group=b"\x00\x50\xf2\x02",
    pairwise=(b"\x00\x50\xf2\x02",),
    akm=(b"\x00\x50\xf2\x02",),
    caps=None,
):
    """A whole WPA1 vendor element (221, ``00 50 F2 01`` then the RSN-like body)."""
    body = b"\x00\x50\xf2\x01" + struct.pack("<H", 1) + group
    body += struct.pack("<H", len(pairwise)) + b"".join(pairwise)
    body += struct.pack("<H", len(akm)) + b"".join(akm)
    if caps is not None:
        body += struct.pack("<H", caps)
    return ie(221, body)


def beacon_frame(bssid, tsf, interval_tu=100, capability=0x0431, ies=b"", subtype=8):
    """A management beacon (subtype 8): BSSID as addr2/addr3, TSF ``<Q`` at 24."""
    b = mac_bytes(bssid)
    return (
        _mgmt_header(subtype, _BROADCAST, b, b)
        + struct.pack("<QHH", tsf, interval_tu, capability)
        + ies
    )


def probe_response_frame(bssid, tsf, interval_tu=100, capability=0x0431, ies=b""):
    """A probe response (subtype 5): the beacon layout, a different subtype."""
    return beacon_frame(bssid, tsf, interval_tu, capability, ies, subtype=5)


# --- the invented synthetic collector folder (D-783) -------------------------
#
# Invented bytes, real structure. ``build_synthetic_folder`` writes the same
# collector layout the sliced builder above wrote, and every value in it is a
# named invented constant below or is built from one at run time: the addresses
# come from ``synthetic_bssid`` (the hook's documentation prefix, with the
# locally administered bit set where the row's role needs it), the ESSIDs carry
# the ``Invent`` prefix, the track sits on the round ``SYNTHETIC_LAT`` /
# ``SYNTHETIC_LON`` origin, and the clock is an invented instant. Nothing here
# opens a path under the capture folder.


def _invented_t0():
    """The first track fix of the invented folder, as UTC epoch seconds."""
    # Function-level import: this file takes no new top-of-file imports.
    import datetime as dt

    return dt.datetime(2026, 9, 12, 12, 30, 12, tzinfo=dt.UTC).timestamp()


#: The invented folder's clock: its first track fix, UTC epoch seconds. The CSV and
#: log rows carry local time at the engine's ``LOCAL_TZ_OFFSET_MIN``, the local-vs-UTC
#: guardrail the folder exercises.
SYNTH_T0 = _invented_t0()

#: Seconds between the folder stamp (local) and the first fix, as a collector that
#: starts its track a few seconds after the session clock writes it.
_SYNTH_STAMP_LEAD_S = 12

#: Seconds the invented ``.meta`` says the session ran.
_SYNTH_SESSION_S = 120


def _synth_local(t_utc):
    """``t_utc`` as airodump's local ``YYYY-MM-DD HH:MM:SS`` at the engine's offset."""
    import datetime as dt

    from engine.ingest import LOCAL_TZ_OFFSET_MIN

    zone = dt.timezone(dt.timedelta(minutes=LOCAL_TZ_OFFSET_MIN))
    return dt.datetime.fromtimestamp(t_utc, zone).strftime("%Y-%m-%d %H:%M:%S")


def _synth_iso(t_utc, millis=True):
    """``t_utc`` as gpsd's ISO-8601 UTC text (``...Z``), with or without milliseconds."""
    import datetime as dt

    text = dt.datetime.fromtimestamp(t_utc, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S")
    return text + (".000Z" if millis else "Z")


def _synth_stamp():
    """The invented folder stamp: local ``YYYYMMDD-HHMMSS``, the collector's shape."""
    local = _synth_local(SYNTH_T0 - _SYNTH_STAMP_LEAD_S)
    return local.replace("-", "").replace(":", "").replace(" ", "-")


#: The invented session stamp every ``build_synthetic_folder`` file name carries.
SYNTH_STAMP = _synth_stamp()


def _synth_la(nic):
    """``synthetic_bssid(nic)`` with the locally administered bit set (a randomized AP)."""
    return "02" + synthetic_bssid(nic)[2:]


#: The access points, by role. Each is ``(bssid, channel, speed, (privacy, cipher,
#: auth), power, beacons, essid, last_seen_s)``; ``last_seen_s`` is seconds after
#: ``SYNTH_T0`` and every AP is first seen one second after it.
#:
#: * ``la_wpa3t``: a locally administered WPA3/WPA2 transition AP (no vendor lookup);
#: * ``vendor_wpa2``: a vendor-resolvable WPA2 AP (the cisco-family prefix, 29 D-723);
#: * ``no_channel``: an AP airodump reports on channel -1 (stored NULL), hidden ESSID;
#: * ``stub_only``: the AP only the stub run -02 carries, so a test can prove the
#:   stub's rows were skipped rather than deduplicated.
SYNTH_APS = {
    "la_wpa3t": (
        _synth_la(0xB0), 6, 270, ("WPA3 WPA2", "CCMP", "SAE PSK"), -70, 6,
        "Invent-WPA3T", 57,
    ),
    "vendor_wpa2": (
        synthetic_bssid(0xB1), 6, 300, ("WPA2", "CCMP", "PSK"), -78, 9,
        "Invent-WPA2", 57,
    ),
    "no_channel": (synthetic_bssid(0xB2), -1, -1, ("", "", ""), -1, 0, "", 57),
    "stub_only": (
        synthetic_bssid(0xB3), 1, 130, ("WPA2 WPA", "CCMP TKIP", "PSK"), -84, 12, "", 92,
    ),
}  # fmt: skip

#: The probed network name, an invented ESSID no AP in the folder carries.
SYNTH_PROBE = "Invent-Probe"

#: The stations: ``(mac, first_s, last_s, power, packets, associated AP role or None,
#: probed ESSID)``. One is associated to the transition AP; the other is
#: unassociated and probes ``SYNTH_PROBE`` (spec section 11: probes redacted by default).
SYNTH_STATIONS = (
    (synthetic_bssid(0xB4), 1, 57, -88, 5, "la_wpa3t", ""),
    (synthetic_bssid(0xB5), 2, 57, -80, 8, None, SYNTH_PROBE),
)

#: The -01 sightings log, one second after ``SYNTH_T0`` (inside the track):
#: ``(mac, power, type)``. Two rows are a station and an AP the CSV carries; three are
#: devices only the log saw.
SYNTH_LOG_ROWS = (
    (synthetic_bssid(0xB4), -82, "Client"),
    (synthetic_bssid(0xB1), -77, "AP"),
    (synthetic_bssid(0xB6), -64, "Client"),
    (synthetic_bssid(0xB7), -83, "AP"),
    (synthetic_bssid(0xB8), -55, "AP"),
)

#: Beacons in the -01 capture: ``(bssid, tsf_seconds, capability, wpa1)``. Six
#: BSSIDs, all plausible; of the session's three -01 APs only ``vendor_wpa2``
#: beacons, so the other two report ``no beacon``.
SYNTH_BEACONS = (
    (synthetic_bssid(0xB1), 3_000_000, 0x0411, False),
    (synthetic_bssid(0xB9), 4_000_000, 0x0411, False),
    (synthetic_bssid(0xB3), 50_000, 0x0431, True),
    (synthetic_bssid(0xBA), 2_000_000, 0x0431, False),
    (synthetic_bssid(0xBB), 100, 0x0431, True),
    (synthetic_bssid(0xBC), 5_000_000, 0x0411, True),
)

#: Size of the -01 capture (a real increment) and of the -02 stub (below
#: ``CAP_STUB_BYTES``).
SYNTH_CAP_BYTES = 4096
SYNTH_STUB_BYTES = 10

#: Track fixes: ``SYNTH_FIXES`` distinct one-second epochs, each written twice, so
#: the gpsjson holds twice as many TPV lines as ``load_track`` keeps fixes.
SYNTH_FIXES = 10

#: The invented ``.meta`` machine fields (no real host, kernel, interface or driver).
#: The collector label is the published one ``engine/schema.sql`` documents.
SYNTH_META = {
    "host": "synth-host",
    "kernel": "synth-kernel",
    "interface": "wlan-synth",
    "driver": "synth-driver",
    "band": "abg",
    "dwell_ms": "250",
    "gps_device": "/dev/ttySYNTH0",
    "gps_fix_at_start": "1",
    "collector": "wardrive-startup v2.1",
}

#: An invented self-AP ESSID (D-712) for tests that must exercise ``is_self`` on
#: invented data. It is not the demo prefix and not a name in ``self_aps.txt.example``.
INVENTED_SELF_AP = "PROWL-INVENTED-Van"


def write_invented_self_aps(directory):
    """Write a one-name self-AP file (R16 format) under ``directory``; return its path.

    Point ``PROWL_SELF_APS`` at it (the env for ``run_prowl``, ``monkeypatch`` in
    process) so an ingest of an invented folder carrying ``INVENTED_SELF_AP`` marks
    that AP ``is_self = 1``.
    """
    path = pathlib.Path(directory) / "self_aps.txt"
    path.write_text(f"{INVENTED_SELF_AP}\n", encoding="utf-8")
    return path


_SYNTH_AP_HEADER = (
    "BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, "
    "Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key"
)
_SYNTH_STATION_HEADER = (
    "Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs"
)
_SYNTH_LOG_HEADER = (
    "LocalTime, GPSTime, ESSID, BSSID, Power, Security, Latitude, Longitude, "
    "Latitude Error, Longitude Error, Type"
)
#: airodump's GPSTime when it has no fix of its own, and its zero position.
_NO_AIRODUMP_GPS_TIME = "1900-01-00 00:00:00"
_ZERO_POS = "0.000000"
_ZERO_ERR = "0.000"


def _synth_ap_row(role):
    bssid, channel, speed, (privacy, cipher, auth), power, beacons, essid, last = SYNTH_APS[
        role
    ]
    first = _synth_local(SYNTH_T0 + 1)
    return (
        f"{bssid}, {first}, {_synth_local(SYNTH_T0 + last)}, {channel:>2}, {speed:>3},"
        f" {privacy}, {cipher}, {auth}, {power:>3}, {beacons:>8}, {0:>8},"
        f"   0.  0.  0.  0, {len(essid):>3}, {essid}, "
    )


def _synth_station_row(station):
    mac, first, last, power, packets, assoc, probe = station
    link = f" {SYNTH_APS[assoc][0]}" if assoc else " (not associated) "
    return (
        f"{mac}, {_synth_local(SYNTH_T0 + first)}, {_synth_local(SYNTH_T0 + last)},"
        f" {power:>3}, {packets:>8},{link},{probe}"
    )


def synth_csv_bytes(ap_roles, stations=()):
    """An airodump CSV (CRLF) holding the given AP roles and station rows."""
    lines = ["", _SYNTH_AP_HEADER]
    lines += [_synth_ap_row(role) for role in ap_roles]
    lines += ["", _SYNTH_STATION_HEADER]
    lines += [_synth_station_row(station) for station in stations]
    return ("\r\n".join(lines) + "\r\n").encode()


def _synth_log_bytes(rows):
    local = _synth_local(SYNTH_T0 + 1)
    lines = [_SYNTH_LOG_HEADER]
    for mac, power, kind in rows:
        lines.append(
            f"{local},{_NO_AIRODUMP_GPS_TIME},,{mac},{power},,"
            f"{_ZERO_POS},{_ZERO_POS},{_ZERO_ERR},{_ZERO_ERR},{kind}"
        )
    return ("\r\n".join(lines) + "\r\n").encode()


def _synth_netxml_bytes():
    """The netxml prolog airodump writes first; registered and hashed only."""
    return (
        b'<?xml version="1.0" encoding="ISO-8859-1"?>\n'
        b'<!DOCTYPE detection-run SYSTEM "http://kismetwireless.net/kismet-3.1.0.dtd">\n'
        b"\n"
    )


def _synth_gpsjson_bytes():
    """``SYNTH_FIXES`` one-second 3D fixes on the round origin, each line twice."""
    lines = []
    for i in range(SYNTH_FIXES):
        tpv = {
            "class": "TPV",
            "device": SYNTH_META["gps_device"],
            "status": 2,
            "mode": 3,
            "time": _synth_iso(SYNTH_T0 + i),
            "ept": 0.005,
            "lat": SYNTHETIC_LAT + i * 1e-6,
            "lon": SYNTHETIC_LON + i * 1e-6,
            "altMSL": 100.0,
            "eph": 3.0,
            "speed": 0.1,
            "track": 45.0,
        }
        line = json.dumps(tpv, separators=(",", ":"))
        lines += [line, line]
    return ("\r\n".join(lines) + "\r\n").encode()


def _synth_meta_bytes(name):
    fields = {
        "session_id": f"{name}-{SYNTH_STAMP}",
        "runs": f"{name}-01",
        "gps_track": f"{name}-{SYNTH_STAMP}.gpsjson",
        "airodump_restarts": "0",
        "watchdog_events": "0",
        **{k: v for k, v in SYNTH_META.items() if k != "collector"},
        "start": _synth_iso(SYNTH_T0 - _SYNTH_STAMP_LEAD_S, millis=False),
        "end": _synth_iso(SYNTH_T0 - _SYNTH_STAMP_LEAD_S + _SYNTH_SESSION_S, millis=False),
        "collector": SYNTH_META["collector"],
    }
    return "".join(f"{k}={v}\n" for k, v in fields.items()).encode()


def _synth_cap_bytes(path):
    """The -01 capture: raw 802.11 records, then one record cut off at ``SYNTH_CAP_BYTES``.

    Beacons (``SYNTH_BEACONS``) carry an RSN element (plus WPA1 where flagged);
    the other records are the management, control and data frames a capture
    interleaves. The final record declares more bytes than the file holds, so a
    scan reports ``truncated`` exactly as a capture copied mid-write does.
    """
    t = SYNTH_T0 + 1
    station = mac_bytes(SYNTH_STATIONS[0][0])
    ap = mac_bytes(SYNTH_APS["la_wpa3t"][0])
    probe_from = mac_bytes(SYNTH_STATIONS[1][0])
    records = []

    def ack(i):
        return (t + 0.01 * i, bytes([0xD4, 0, 0, 0]) + station)

    def null_data(i):
        header = bytes([0x48, 0x01, 0, 0]) + ap + station + ap + b"\x00\x00"
        return (t + 0.02 + 0.01 * i, header)

    def probe_req(i):
        header = bytes([0x40, 0, 0, 0]) + b"\xff" * 6 + probe_from + b"\xff" * 6
        return (t + 0.03 + 0.01 * i, header + b"\x00\x00" + ie(0, b""))

    for i in range(15):
        records.append(ack(i))
    for i in range(5):
        records.append(null_data(i))
    for i in range(3):
        records.append(probe_req(i))
    data = bytes([0x88, 0x01, 0, 0]) + ap + station + ap + b"\x00\x00" + b"\x00\x00"
    records.append((t + 0.3, data + b"\x00" * 16))
    action = bytes([0xD0, 0, 0, 0]) + ap + station + ap + b"\x00\x00" + b"\x04\x00"
    records.append((t + 0.35, action))
    for i, (bssid, _tsf_s, capability, _wpa1) in enumerate(SYNTH_BEACONS[:3]):
        records.append(
            (t + 0.4 + 0.01 * i, probe_response_frame(bssid, 1, capability=capability))
        )
    for i, (bssid, tsf_s, capability, wpa1) in enumerate(SYNTH_BEACONS):
        ies = rsn_ie() + (wpa1_ie() if wpa1 else b"")
        frame = beacon_frame(bssid, tsf_s * 10**6 + 1234, capability=capability, ies=ies)
        records.append((t + 0.5 + 0.25 * i, frame))
    records.sort(key=lambda r: r[0])
    build_pcap(path, records)
    whole = pathlib.Path(path).read_bytes()
    room = SYNTH_CAP_BYTES - len(whole) - 16
    assert room > 0, "the invented capture outgrew SYNTH_CAP_BYTES"
    tail = struct.pack("<IIII", int(t) + 3, 0, room + 64, room + 64) + b"\x00" * room
    pathlib.Path(path).write_bytes(whole + tail)
    return path


def build_synthetic_folder(dest, name="synth"):
    """Write a collector-style session folder at ``dest`` and return its path.

    Invented bytes, real structure (D-783): every value comes from the ``SYNTH_*``
    constants above, and nothing is read from the capture folder. On-disk layout
    (upload-style names)::

        <name>-01.cap                pcap, 4096 bytes (not a stub), last record cut off
        <name>-01.csv                AP header + 3 APs, station header + 2 stations
        <name>-01_log.csv            header + 5 sightings
        <name>-01_kismet.netxml      XML prolog (registered and hashed only)
        <name>-02.cap                10 bytes, below CAP_STUB_BYTES -> a stub run
        <name>-02.csv                one BSSID absent from -01, must stay unread
        <name>-02_log.csv            one row, must not become a sighting
        <name>-<stamp>.gpsjson       20 TPV lines -> 10 deduped gps fixes
        <name>-<stamp>.meta          an invented meta naming this session
        <name>-<stamp>.sha256        manifest over the nine files above

    The manifest lists the dot variants (``.kismet.netxml``, ``.log.csv``) while
    the files on disk use the underscore variants; that mismatch is the
    both-filename-variants guardrail under test. The manifest never lists
    itself, so it lands as ``integrity='not_listed'``.

    The three -01 APs keep the sliced builder's roles: a locally administered
    WPA3/WPA2 AP, a vendor-resolvable WPA2 AP and an AP on channel -1. The CSV and
    log rows are local time, the track is UTC, and the log rows fall inside the
    track once shifted. The probed network name stays out of every report unless
    asked for (spec section 11: probes redacted by default).
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    # Run -01: a real capture increment.
    cap = _synth_cap_bytes(dest / f"{name}-01.cap")
    (dest / f"{name}-01.csv").write_bytes(
        synth_csv_bytes(("la_wpa3t", "vendor_wpa2", "no_channel"), SYNTH_STATIONS)
    )
    (dest / f"{name}-01_log.csv").write_bytes(_synth_log_bytes(SYNTH_LOG_ROWS))
    (dest / f"{name}-01_kismet.netxml").write_bytes(_synth_netxml_bytes())

    # Run -02: a truncated cap marks the run as a stub, so the engine must skip
    # its CSV and log.csv entirely. -02.csv carries a BSSID that does not appear
    # in -01, so a test can prove the rows were skipped, not deduplicated.
    (dest / f"{name}-02.cap").write_bytes(cap.read_bytes()[:SYNTH_STUB_BYTES])
    (dest / f"{name}-02.csv").write_bytes(synth_csv_bytes(("stub_only",)))
    (dest / f"{name}-02_log.csv").write_bytes(_synth_log_bytes(SYNTH_LOG_ROWS[1:2]))

    (dest / f"{name}-{SYNTH_STAMP}.gpsjson").write_bytes(_synth_gpsjson_bytes())
    (dest / f"{name}-{SYNTH_STAMP}.meta").write_bytes(_synth_meta_bytes(name))

    listed = [
        f"{name}-01.cap",
        f"{name}-01.csv",
        f"{name}-01.kismet.netxml",
        f"{name}-01.log.csv",
        f"{name}-02.cap",
        f"{name}-02.csv",
        f"{name}-02.log.csv",
        f"{name}-{SYNTH_STAMP}.gpsjson",
        f"{name}-{SYNTH_STAMP}.meta",
    ]
    manifest = b""
    for listed_name in listed:
        on_disk = listed_name.replace(".kismet.netxml", "_kismet.netxml").replace(
            ".log.csv", "_log.csv"
        )
        # Hashed with the engine's own helper over the bytes just written, so
        # "verified" is a property of this builder.
        manifest += f"{sha256(dest / on_disk)}  {listed_name}\n".encode()
    (dest / f"{name}-{SYNTH_STAMP}.sha256").write_bytes(manifest)

    return dest


# --- the invented LARGE session (D-783, D-785) --------------------------------
#
# The two-session builders need one session with MANY access points next to the
# three-AP ``build_synthetic_folder`` session: the D-26 orphan sweep has teeth only
# when replacing the large session strands far more ``ap`` rows than the small one
# holds, and the report cap (``limits.MAX_REPORT_ROWS``, 5000) is reachable only
# when two copies of the large session together exceed it. Everything below is
# invented and built at run time on the same writers ``build_synthetic_folder``
# uses: addresses from the ``synthetic_bssid`` family widened over a second octet
# (``_large_mac``), ``Invent``-prefixed ESSIDs, a straight track out of the round
# ``SYNTHETIC_LAT`` / ``SYNTHETIC_LON`` origin, and an invented clock distinct from
# ``SYNTH_T0``. Nothing here opens a path under the capture folder.


def _large_t0():
    """The first track fix of the invented large folder, as UTC epoch seconds."""
    import datetime as dt

    return dt.datetime(2026, 8, 29, 14, 5, 20, tzinfo=dt.UTC).timestamp()


#: The invented large folder's clock: its first track fix, UTC epoch seconds.
LARGE_T0 = _large_t0()

#: The invented large session's name: every file in its folder carries this prefix.
LARGE_NAME = "invented"


def _stamp_at(t_utc):
    """``t_utc`` as the collector's local ``YYYYMMDD-HHMMSS`` stamp."""
    return _synth_local(t_utc).replace("-", "").replace(":", "").replace(" ", "-")


#: The invented large session stamp every ``build_invented_large_folder`` file name
#: carries (local time, ``_SYNTH_STAMP_LEAD_S`` before the first fix).
LARGE_STAMP = _stamp_at(LARGE_T0 - _SYNTH_STAMP_LEAD_S)

#: The ``session_id`` stamp written into a COPIED ``.meta`` to mint a second session
#: (D-785): one second past ``LARGE_STAMP``, so it is distinct from the invented
#: session key and obviously derived from it.
SECOND_SESSION_STAMP = _stamp_at(LARGE_T0 - _SYNTH_STAMP_LEAD_S + 1)

#: Default access-point count. Two copies of the session must exceed the 5000-row
#: report cap with the placeholder pseudo-AP excluded (so at least 2501 networks
#: each), and the orphan-sweep row needs more than 100 times the small session's
#: three; 2600 clears both.
LARGE_AP_COUNT = 2600

#: Stations in the large session's CSV.
LARGE_STATION_COUNT = 600

#: The track's 1 Hz fix runs, as inclusive ``(first_s, last_s)`` offsets from
#: ``LARGE_T0``. The gaps between them are 6 s, 32 s (``PERTURBED_GAP_S``), 44 s and
#: 130 s: the first three sit inside ``MAX_GAP_S`` and are interpolated, the last is
#: too long and leaves its sightings unpositioned.
LARGE_TRACK_RUNS = ((0, 200), (206, 400), (432, 700), (744, 1000), (1130, 1500))

#: Ground speed along the straight track, m/s north and east (12 m/s overall).
_LARGE_V_NORTH = 7.2
_LARGE_V_EAST = 9.6

#: Second octet values for ``_large_mac``: one family per row kind, none the
#: ``synthetic_bssid`` octet the small folder uses.
_LARGE_AP_FAMILY = 0x40
_LARGE_STATION_FAMILY = 0x60
_LARGE_STUB_FAMILY = 0x5F

#: The AP indices that carry ``INVENTED_SELF_AP`` (the collector's own radios).
LARGE_SELF_AP_INDICES = (10, 11)

#: ``(privacy, cipher, auth)`` by ``index % 20``; any index not listed is plain WPA2.
_LARGE_SECURITY = {
    0: ("OPN", "", ""),
    1: ("OPN", "", ""),
    2: ("WEP", "WEP", ""),
    3: ("WPA", "TKIP", "PSK"),
    4: ("WPA3", "CCMP", "SAE"),
    5: ("WPA3 WPA2", "CCMP", "SAE PSK"),
    6: ("WPA2", "CCMP", "MGT"),
    7: ("WPA2 WPA", "CCMP TKIP", "PSK"),
}
_LARGE_WPA2 = ("WPA2", "CCMP", "PSK")

#: Channel by ``index % 8``; every 97th AP (offset 50) reports channel -1.
_LARGE_CHANNELS = (1, 6, 11, 36, 44, 149, 6, 1)


def _large_mac(family, index, local=False):
    """A ``synthetic_bssid``-family address whose last two octets are ``family`` and ``index``.

    Built at RUNTIME and never written down; ``local`` sets the locally
    administered bit (a randomized address).
    """
    family = family + (index >> 8)
    text = synthetic_bssid(index & 0xFF)[:12] + f"{family:02X}:{index & 0xFF:02X}"
    return ("02" + text[2:]) if local else text


def _large_fix_offsets():
    """Every track fix offset (seconds after ``LARGE_T0``), in order."""
    return [s for first, last in LARGE_TRACK_RUNS for s in range(first, last + 1)]


def _large_position(offset_s):
    """The invented track position ``offset_s`` seconds after ``LARGE_T0``."""
    import math

    lat = SYNTHETIC_LAT + offset_s * _LARGE_V_NORTH / 111320.0
    per_deg_lon = 111320.0 * math.cos(math.radians(SYNTHETIC_LAT))
    return lat, SYNTHETIC_LON + offset_s * _LARGE_V_EAST / per_deg_lon


def _large_ap(index, wep_indices=None):
    """One invented AP row as a dict, by rule from its index.

    ``wep_indices`` (30-18) is ``None`` for the ``_LARGE_SECURITY`` mix, or the exact
    set of indices that carry WEP: each listed index is WEP whatever its ``index % 20``
    slot says, and an unlisted WEP slot is plain WPA2.
    """
    track_end = LARGE_TRACK_RUNS[-1][1]
    security = _LARGE_SECURITY.get(index % 20, _LARGE_WPA2)
    if wep_indices is not None:
        if index in wep_indices:
            security = _LARGE_SECURITY[2]
        elif security == _LARGE_SECURITY[2]:
            security = _LARGE_WPA2
    seen = 1 + (index * 7919) % (track_end - 1)
    channel = -1 if index % 97 == 50 else _LARGE_CHANNELS[index % 8]
    if index in LARGE_SELF_AP_INDICES:
        essid = INVENTED_SELF_AP
    elif index % 17 == 9:
        essid = ""
    else:
        essid = f"Invent-Net-{index:04d}"
    return {
        "bssid": _large_mac(_LARGE_AP_FAMILY, index, local=index % 9 == 4),
        "first": seen,
        "last": min(track_end, seen + 1 + index % 30),
        "channel": channel,
        "speed": -1 if channel < 0 else (54 if channel <= 14 else 866),
        "security": security,
        "power": -30 - (index * 37) % 60,
        "beacons": (index * 13) % 500,
        "essid": essid,
        # Every 23rd AP is in the CSV only: no sighting, so no position estimate.
        "sighted": index % 23 != 0,
    }


def _large_shared_aps():
    """The three -01 APs of ``build_synthetic_folder``, re-seen on the large clock.

    They make the small session's APs a SUBSET of the large one's, so exactly three
    BSSIDs carry two ``ap_session`` rows in ``build_two_session_db``.
    """
    rows = []
    for k, role in enumerate(("la_wpa3t", "vendor_wpa2", "no_channel")):
        bssid, channel, speed, security, power, beacons, essid, _last = SYNTH_APS[role]
        rows.append({
            "bssid": bssid, "first": 50 + k, "last": 60 + k, "channel": channel,
            "speed": speed, "security": security, "power": power, "beacons": beacons,
            "essid": essid, "sighted": True,
        })  # fmt: skip
    return rows


def _large_placeholder_ap():
    """The all-zero placeholder pseudo-AP row airodump files unbound frames under (D-337)."""
    return {
        "bssid": ":".join(["00"] * 6), "first": 1, "last": 2, "channel": -1, "speed": -1,
        "security": ("", "", ""), "power": -1, "beacons": 0, "essid": "", "sighted": False,
    }  # fmt: skip


def _large_aps(ap_count, wep_indices=None):
    """Every AP row of the large -01 CSV: ``ap_count`` invented, three shared, one placeholder."""
    return [_large_ap(i, wep_indices) for i in range(ap_count)] + _large_shared_aps() + [
        _large_placeholder_ap()
    ]


def _large_stations(ap_rows, station_count=LARGE_STATION_COUNT):
    """The large session's station rows as dicts, by rule from their index."""
    track_end = LARGE_TRACK_RUNS[-1][1]
    out = []
    for j in range(station_count):
        seen = 1 + (j * 4099) % (track_end - 1)
        probes = ""
        if j % 5 == 2:
            probes = f"Invent-Probe-{j % 40:02d}"
            if j % 10 == 2:
                probes += f",Invent-Probe-{(j + 7) % 40:02d}"
        out.append({
            "mac": _large_mac(_LARGE_STATION_FAMILY, j, local=j % 4 == 1),
            "first": seen,
            "last": min(track_end, seen + j % 45),
            "power": -40 - (j * 29) % 55,
            "packets": 1 + (j * 11) % 300,
            "assoc": ap_rows[(j * 5) % len(ap_rows)]["bssid"] if j % 3 == 0 else None,
            "probes": probes,
        })  # fmt: skip
    return out


def _large_ap_line(ap, t0):
    privacy, cipher, auth = ap["security"]
    return (
        f"{ap['bssid']}, {_synth_local(t0 + ap['first'])}, {_synth_local(t0 + ap['last'])},"
        f" {ap['channel']:>2}, {ap['speed']:>3}, {privacy}, {cipher}, {auth},"
        f" {ap['power']:>3}, {ap['beacons']:>8}, {0:>8},   0.  0.  0.  0,"
        f" {len(ap['essid']):>3}, {ap['essid']}, "
    )


def _large_station_line(station, t0):
    link = f" {station['assoc']}" if station["assoc"] else " (not associated) "
    return (
        f"{station['mac']}, {_synth_local(t0 + station['first'])},"
        f" {_synth_local(t0 + station['last'])}, {station['power']:>3},"
        f" {station['packets']:>8},{link},{station['probes']}"
    )


def _large_csv_bytes(ap_rows, stations):
    t0 = LARGE_T0
    lines = ["", _SYNTH_AP_HEADER]
    lines += [_large_ap_line(ap, t0) for ap in ap_rows]
    lines += ["", _SYNTH_STATION_HEADER]
    lines += [_large_station_line(station, t0) for station in stations]
    return ("\r\n".join(lines) + "\r\n").encode()


def _large_log_bytes(ap_rows, stations, sightings_per_ap=2):
    """The -01 sightings log: ``sightings_per_ap`` AP rows per sighted AP, one row per station.

    The AP rows fall one second apart from the AP's first sighting, each 3 dB weaker
    than the one before, and stop at the end of the track.
    """
    track_end = LARGE_TRACK_RUNS[-1][1]
    rows = []
    for ap in ap_rows:
        if not ap["sighted"]:
            continue
        for k in range(sightings_per_ap):
            if k and ap["first"] + k > track_end:
                break
            rows.append(
                (ap["first"] + k, ap["essid"], ap["bssid"], ap["power"] - 3 * k, ap["security"][0], "AP")
            )
    for station in stations:
        rows.append((station["first"], "", station["mac"], station["power"], "", "Client"))
    rows.sort(key=lambda r: (r[0], r[2]))
    lines = [_SYNTH_LOG_HEADER]
    for offset, essid, mac, power, security, kind in rows:
        lines.append(
            f"{_synth_local(LARGE_T0 + offset)},{_NO_AIRODUMP_GPS_TIME},{essid},{mac},"
            f"{power},{security},{_ZERO_POS},{_ZERO_POS},{_ZERO_ERR},{_ZERO_ERR},{kind}"
        )
    return ("\r\n".join(lines) + "\r\n").encode()


def _large_gpsjson_bytes():
    """The straight 1 Hz track; most epochs written twice, as the collector does."""
    lines = []
    for k, offset in enumerate(_large_fix_offsets()):
        lat, lon = _large_position(offset)
        tpv = {
            "class": "TPV",
            "device": SYNTH_META["gps_device"],
            "status": 2,
            "mode": 3,
            "time": _synth_iso(LARGE_T0 + offset),
            "ept": 0.005,
            "lat": round(lat, 9),
            "lon": round(lon, 9),
            "altMSL": 100.0,
            "eph": 3.0,
            "speed": 12.0,
            "track": 53.1,
        }
        line = json.dumps(tpv, separators=(",", ":"))
        lines += [line] if k % 40 == 0 else [line, line]
    return ("\r\n".join(lines) + "\r\n").encode()


def _large_cap_bytes(path, ap_rows):
    """The -01 capture: one beacon (RSN, a distinct TSF) for every third plain-WPA2 AP."""
    records = []
    for index, ap in enumerate(ap_rows):
        if ap["security"] != _LARGE_WPA2 or index % 3:
            continue
        # Every 101st beacon reads above the plausibility bound (six years of uptime).
        uptime_s = 6 * 366 * 86400 if index % 101 == 0 else 3600 * (1 + (index * 31) % 20000)
        frame = beacon_frame(ap["bssid"], uptime_s * 10**6 + index, ies=rsn_ie())
        records.append((LARGE_T0 + ap["first"] + 0.5, frame))
    records.sort(key=lambda r: r[0])
    return build_pcap(path, records)


def _large_meta_bytes(name):
    start = LARGE_T0 - _SYNTH_STAMP_LEAD_S
    fields = {
        "session_id": f"{name}-{LARGE_STAMP}",
        "runs": f"{name}-01",
        "gps_track": f"{name}-{LARGE_STAMP}.gpsjson",
        "airodump_restarts": "0",
        "watchdog_events": "0",
        **{k: v for k, v in SYNTH_META.items() if k != "collector"},
        "start": _synth_iso(start, millis=False),
        "end": _synth_iso(start + LARGE_TRACK_RUNS[-1][1] + 30, millis=False),
        "collector": SYNTH_META["collector"],
    }
    return "".join(f"{k}={v}\n" for k, v in fields.items()).encode()


def build_invented_large_folder(
    dest,
    name=LARGE_NAME,
    ap_count=LARGE_AP_COUNT,
    station_count=LARGE_STATION_COUNT,
    sightings_per_ap=2,
    wep_indices=None,
):
    """Write the invented LARGE collector folder at ``dest`` and return its path.

    Invented bytes, real structure (D-783), on the same writers as
    ``build_synthetic_folder``. On-disk layout::

        <name>-01.cap                pcap of beacons (not a stub)
        <name>-01.csv                ``ap_count`` + 4 APs, ``LARGE_STATION_COUNT`` stations
        <name>-01_log.csv            two sightings per sighted AP, one per station
        <name>-01_kismet.netxml      XML prolog (registered and hashed only)
        <name>-02.cap                10 bytes, below CAP_STUB_BYTES -> a stub run
        <name>-02.csv                one AP absent from -01, must stay unread
        <name>-02_log.csv            one row, must not become a sighting
        <name>-<LARGE_STAMP>.gpsjson the ``LARGE_TRACK_RUNS`` track
        <name>-<LARGE_STAMP>.meta    an invented meta naming this session
        <name>-<LARGE_STAMP>.sha256  manifest (dot variants) over the nine files above

    The -01 CSV holds ``ap_count`` rule-built APs (a security, channel, hidden and
    locally administered mix; two carry ``INVENTED_SELF_AP``), the three -01 APs of
    ``build_synthetic_folder`` so that session's APs are a subset of this one's,
    and the all-zero placeholder pseudo-AP. Sightings fall along the whole track,
    so the gaps give measured, interpolated and unpositioned APs; every 23rd AP has
    no sighting at all. ``wep_indices`` (30-18, ``PLANTED_SCALE``) names the only WEP
    APs; ``None`` keeps the ``index % 20`` mix, so the default build is unchanged.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    aps = _large_aps(ap_count, wep_indices)
    stations = _large_stations(aps[:ap_count], station_count)

    cap = _large_cap_bytes(dest / f"{name}-01.cap", aps)
    assert cap.stat().st_size > 100, "the invented -01 capture would read as a stub"
    (dest / f"{name}-01.csv").write_bytes(_large_csv_bytes(aps, stations))
    (dest / f"{name}-01_log.csv").write_bytes(_large_log_bytes(aps, stations, sightings_per_ap))
    (dest / f"{name}-01_kismet.netxml").write_bytes(_synth_netxml_bytes())

    stub_ap = {**aps[0], "bssid": _large_mac(_LARGE_STUB_FAMILY, 0), "essid": "Invent-Stub"}
    (dest / f"{name}-02.cap").write_bytes(cap.read_bytes()[:SYNTH_STUB_BYTES])
    (dest / f"{name}-02.csv").write_bytes(_large_csv_bytes([stub_ap], []))
    (dest / f"{name}-02_log.csv").write_bytes(_large_log_bytes([stub_ap], []))

    (dest / f"{name}-{LARGE_STAMP}.gpsjson").write_bytes(_large_gpsjson_bytes())
    (dest / f"{name}-{LARGE_STAMP}.meta").write_bytes(_large_meta_bytes(name))

    listed = [
        f"{name}-01.cap",
        f"{name}-01.csv",
        f"{name}-01.kismet.netxml",
        f"{name}-01.log.csv",
        f"{name}-02.cap",
        f"{name}-02.csv",
        f"{name}-02.log.csv",
        f"{name}-{LARGE_STAMP}.gpsjson",
        f"{name}-{LARGE_STAMP}.meta",
    ]
    manifest = b""
    for listed_name in listed:
        on_disk = listed_name.replace(".kismet.netxml", "_kismet.netxml").replace(
            ".log.csv", "_log.csv"
        )
        manifest += f"{sha256(dest / on_disk)}  {listed_name}\n".encode()
    (dest / f"{name}-{LARGE_STAMP}.sha256").write_bytes(manifest)
    return dest


def invented_self_aps_env(directory):
    """``os.environ`` with ``PROWL_SELF_APS`` pointed at a fresh invented self-AP file.

    For ``run_prowl``: an ingest of ``build_invented_large_folder`` then marks the
    ``INVENTED_SELF_AP`` radios ``is_self = 1`` (D-712).
    """
    return {**os.environ, SELF_APS_ENV: str(write_invented_self_aps(directory))}


def auth_frame(bssid, alg, seq, status):
    """An authentication frame (mgmt subtype 11) addressed to ``bssid``.

    The body after ``alg, seq, status`` is two zero bytes (an SAE group field's
    width); nothing a counter reads comes from it.
    """
    b = mac_bytes(bssid)
    client = mac_bytes(synthetic_bssid(0xEE))
    return (
        _mgmt_header(11, b, client, b)
        + struct.pack("<HHH", alg, seq, status)
        + b"\x00\x00"
    )


def eapol_frame(
    bssid,
    eapol_type,
    to_ds=True,
    qos=False,
    from_ds=False,
    protected=False,
    order=False,
):
    """A data frame carrying an EAPOL header of type ``eapol_type``.

    Addresses follow 802.11's DS rules so a test can prove attribution: ToDS puts
    the BSSID in addr1, FromDS in addr2, neither in addr3; ToDS+FromDS (WDS) adds
    addr4. The EAPOL body is ZERO-FILLED: no key material is ever built here.
    """
    b = mac_bytes(bssid)
    client = mac_bytes(synthetic_bssid(0xEE))
    other = mac_bytes(synthetic_bssid(0xDD))
    if to_ds:  # ToDS alone, and WDS (ToDS+FromDS) with the BSSID as the receiver
        addrs = b + client + other
    elif from_ds:
        addrs = client + b + other
    else:
        addrs = client + other + b
    subtype = 8 if qos else 0
    flags = (0x01 if to_ds else 0) | (0x02 if from_ds else 0)
    flags |= (0x40 if protected else 0) | (0x80 if order else 0)
    header = (
        bytes([(subtype << 4) | (2 << 2), flags]) + b"\x00\x00" + addrs + b"\x00\x00"
    )
    if to_ds and from_ds:
        header += mac_bytes(synthetic_bssid(0xCC))
    if qos:
        header += b"\x00\x00"
        if order:
            header += b"\x00\x00\x00\x00"
    body = b"\x00" * (95 if eapol_type == 3 else 4)
    eapol = bytes([2, eapol_type]) + struct.pack(">H", len(body)) + body
    return header + EAPOL_LLC_SNAP + eapol


def radiotap_wrap(frame, fcs=False, extended_present=False):
    """Prefix ``frame`` with a minimal radiotap header (TSFT and Flags present).

    With ``fcs`` the Flags 0x10 bit is set and 4 trailing FCS bytes are appended.
    With ``extended_present`` a second (empty) it_present word follows the first,
    which moves the 8-byte-aligned TSFT field from offset 8 to offset 16.
    """
    words = [0x80000003, 0] if extended_present else [0x00000003]
    head = b"".join(struct.pack("<I", w) for w in words)
    offset = 4 + len(head)
    pad = (-offset) % 8
    fields = b"\x00" * pad + struct.pack("<Q", 0) + bytes([0x10 if fcs else 0])
    it_len = 4 + len(head) + len(fields)
    radiotap = struct.pack("<BBH", 0, 0, it_len) + head + fields
    return radiotap + frame + (b"\xde\xad\xbe\xef" if fcs else b"")


# --- 07.2 PQC conflict capture (D-151, D-152; RESEARCH Pitfall 9) -------------------

#: The CSV security fields both conflict subjects carry: a plain WPA2-Personal claim,
#: which the CSV fallback alone reads as quantum_weakened / grover.
PQC_CONFLICT_CSV_FIELDS = ("WPA2", "CCMP", "PSK")


def _pqc_conflict_csv(bssids, first, last):
    """One airodump CSV text holding an AP row per BSSID, security fields as above."""
    privacy, cipher, auth = PQC_CONFLICT_CSV_FIELDS
    header = (
        "\r\nBSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher,"
        " Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key\r\n"
    )
    rows = "".join(
        f"{bssid}, {first}, {last},  6,  54, {privacy}, {cipher}, {auth}, -60,"
        f"        1,        0,   0.  0.  0.  0,   0, , \r\n"
        for bssid in bssids
    )
    stations = (
        "\r\nStation MAC, First time seen, Last time seen, Power, # packets, BSSID,"
        " Probed ESSIDs\r\n"
    )
    return header + rows + stations


def build_pqc_contradiction_db(dest):
    """A constructed, ingested and beacon-parsed session holding two IE/CSV conflicts.

    D-152 says a CSV verdict that differs from the beacon's is surfaced, not hidden,
    and no ref-drive AP has a non-unknown CSV bucket the IE contradicts (N8 / N9), so the
    path needs a constructed subject. RESEARCH Pitfall 9 / D-151: an IE-less beacon
    beside a CSV that claims WPA2 is decided by the frame (its Privacy bit), never by
    the CSV. Two APs, both written into the run's airodump CSV as WPA2 / CCMP / PSK:

    * ``sae_vs_psk``: its beacon's RSN element advertises AKM SAE (00-0F-AC:8) with
      pairwise CCMP, so the IE reads quantum_vulnerable against the CSV's
      quantum_weakened.
    * ``ienone_vs_wpa2``: its beacon carries no RSN / WPA element and the capability
      Privacy bit is CLEAR, so the IE reads broken_today / open.

    ``build_session`` writes a header-only CSV, so the run's CSV is rewritten here
    with the two AP rows already carrying the conflicting security fields: the CSV
    side of the conflict enters through the engine's own ingest, and no row is
    patched afterwards. Every address comes from :func:`synthetic_bssid`; the
    database is the caller's own file under ``dest``. Returns ``{"db", "session_id",
    "sae_vs_psk", "ienone_vs_wpa2"}``.
    """
    import datetime

    from test_beacon_store import BASE, T0, TZ, build_session

    import prowl_beacons

    dest = pathlib.Path(dest)
    name = "pqcconflict"
    sae, bare = synthetic_bssid(0x81), synthetic_bssid(0x82)
    sae_ies = rsn_ie(pairwise=(b"\x00\x0f\xac\x04",), akm=(b"\x00\x0f\xac\x08",))
    privacy_clear = 0x0431 & ~0x0010
    records = [
        (T0, beacon_frame(sae, BASE, ies=sae_ies)),
        (T0 + 1, beacon_frame(bare, 2 * BASE, capability=privacy_clear)),
    ]
    folder = build_session(dest / name, name, [records])
    # The CSV is local wall time at the session's offset (guardrail: local CSV vs UTC).
    local = datetime.timezone(datetime.timedelta(minutes=TZ))

    def stamp(t_utc):
        return datetime.datetime.fromtimestamp(t_utc, local).strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    (folder / f"{name}-01.csv").write_text(
        _pqc_conflict_csv((sae, bare), stamp(T0), stamp(T0 + 60)), encoding="utf-8"
    )
    db = dest / f"{name}.db"
    engine.ingest_session(str(db), str(folder), name, TZ)
    con = sqlite3.connect(db)
    try:
        session_id = con.execute("SELECT id FROM session").fetchone()[0]
    finally:
        con.close()
    parsed = prowl_beacons.parse_session_beacons(str(db), str(folder), session_id)
    assert parsed["counts"]["parsed"] == 2, parsed["counts"]
    return {
        "db": db,
        "session_id": session_id,
        "sae_vs_psk": sae,
        "ienone_vs_wpa2": bare,
    }


# --- two-drive comparison fixture (10.2-02) ---------------------------------


def build_two_drive_compare_db(dest, scale=None):
    """A two-drive database with exact, known differences, for comparison tests.

    Builds the invented shared-BSSID pair (:func:`build_shared_bssid_two_session_db`,
    D-783), then on THAT test-owned file removes session 2's WEP access points (their
    sightings and their ``ap_session`` rows) and moves session 2's start to a later
    local day. The WEP rows are chosen by ``security_class = 'wep'``, never by a BSSID
    literal. The pair's ingests read a tmp ``PROWL_SELF_APS`` file naming
    ``INVENTED_SELF_AP``, so both drives keep ``is_self = 1`` rows. Self-checks
    through :func:`_assert_two_drive_compare_shape` before returning. ``scale``
    (D-821) passes ``BUDGET_SCALE`` through to the pair and picks its ``two`` shape.
    """
    db = build_shared_bssid_two_session_db(dest, scale)
    _derive_two_drive_compare(db)
    _assert_two_drive_compare_shape(db, scale["two"] if scale else None)
    return db


def _derive_two_drive_compare(db):
    """Drop session 2's WEP rows and move its start a later local day, by SQL (D-444)."""
    con = sqlite3.connect(db)
    try:
        with con:
            s2 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")][1]
            con.execute(
                "DELETE FROM sighting WHERE session_id = ? AND mac IN"
                " (SELECT bssid FROM ap_session"
                "  WHERE session_id = ? AND security_class = 'wep')",
                (s2, s2),
            )
            con.execute(
                "DELETE FROM ap_session WHERE session_id = ? AND security_class = 'wep'",
                (s2,),
            )
            con.execute(
                "UPDATE session SET start_utc = '2026-09-30T12:45:17Z',"
                " end_utc = '2026-09-30T13:56:58Z' WHERE id = ?",
                (s2,),
            )
    finally:
        con.close()


#: ``_assert_two_drive_compare_shape``'s tuple for the invented pair: (session 1
#: APs, session 2 APs, session 1 WEP APs, session 2 WEP APs, session 1 sightings,
#: session 2 sightings, session 2 start), measured on the invented builder.
TWO_DRIVE_SHAPE = (2604, 2474, 130, 0, 5578, 5328, "2026-09-30T12:45:17Z")


def _assert_two_drive_compare_shape(db, shape=None):
    """Fail loudly unless ``db`` holds the two-drive shape, as ONE tuple equality.

    ``shape`` defaults to the invented pair's ``TWO_DRIVE_SHAPE``.
    """
    expected = TWO_DRIVE_SHAPE if shape is None else shape
    con = sqlite3.connect(db)
    try:
        s1, s2 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]

        def one(sql, sid):
            return con.execute(sql, (sid,)).fetchone()[0]

        aps = "SELECT count(*) FROM ap_session WHERE session_id = ?"
        wep = aps + " AND security_class = 'wep'"
        sig = "SELECT count(*) FROM sighting WHERE session_id = ?"
        start = "SELECT start_utc FROM session WHERE id = ?"
        got = (
            one(aps, s1),
            one(aps, s2),
            one(wep, s1),
            one(wep, s2),
            one(sig, s1),
            one(sig, s2),
            one(start, s2),
        )
        assert got == expected, got
    finally:
        con.close()


@pytest.fixture(scope="module")
def two_drive_compare_db(tmp_path_factory):
    """``build_two_drive_compare_db`` once per module, for READ-ONLY consumers.

    A test that WRITES must call the builder with its own ``tmp_path``.
    """
    return build_two_drive_compare_db(tmp_path_factory.mktemp("two_drive"))


def build_three_drive_compare_db(dest, scale=None):
    """A three-drive database for the CMP-11 budget tests (D-480), on the invented pair.

    Builds the two-drive pair, then SQL-copies drive 2 into a third session whose
    ``session_key`` stamp, ``.meta`` name stamp and ``start_utc`` agree (D-448). Status
    differences are planted by rank predicate over ``ap_session`` only, never by an
    address literal. Self-checks through :func:`_assert_three_drive_compare_shape`.
    ``scale`` (D-821) passes ``BUDGET_SCALE`` through and picks its ``three`` shape.
    """
    import datetime
    import re

    db = build_two_drive_compare_db(dest, scale)
    con = sqlite3.connect(db)
    try:
        with con:
            s1, s2 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
            scols = [
                r[1] for r in con.execute("PRAGMA table_info(session)") if r[1] != "id"
            ]
            row2 = dict(
                zip(
                    scols,
                    con.execute(
                        f"SELECT {', '.join(scols)} FROM session WHERE id = ?", (s2,)
                    ).fetchone(),
                )
            )
            key2 = row2["session_key"]
            start2 = datetime.datetime.strptime(
                row2["start_utc"], "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=datetime.UTC)
            end2 = datetime.datetime.strptime(
                row2["end_utc"], "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=datetime.UTC)
            start3 = start2 + datetime.timedelta(days=4)
            local3 = start3 + datetime.timedelta(minutes=row2["tz_offset_min"])
            stamp = local3.strftime("%Y%m%d-%H%M%S")
            row2["session_key"] = re.sub(r"-\d{8}-\d{6}$", "-" + stamp, key2)
            assert row2["session_key"] != key2
            row2["start_utc"] = start3.strftime("%Y-%m-%dT%H:%M:%SZ")
            row2["end_utc"] = (end2 + datetime.timedelta(days=4)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            s3 = con.execute(
                f"INSERT INTO session ({', '.join(row2)})"
                f" VALUES ({', '.join('?' for _ in row2)})",
                list(row2.values()),
            ).lastrowid
            name2 = con.execute(
                "SELECT filename FROM source_file WHERE session_id = ?"
                " AND kind = 'meta'",
                (s2,),
            ).fetchone()[0]
            # Drive 2's own stamp follows its shifted start so the D-448 replay is quiet.
            con.execute(
                "UPDATE source_file SET filename = ? WHERE session_id = ?"
                " AND kind = 'meta'",
                (re.sub(r"\d{8}-\d{6}(?=\.meta$)", "20260930-084517", name2), s2),
            )
            name3 = re.sub(r"\d{8}-\d{6}(?=\.meta$)", stamp, name2)
            assert name3 != name2
            con.execute(
                "INSERT INTO source_file (session_id, run_id, filename, kind, integrity)"
                " VALUES (?, NULL, ?, 'meta', 'no_manifest')",
                (s3, name3),
            )
            # One run per copied session; sighting.run_id is NOT NULL.
            rcols = [
                r[1]
                for r in con.execute("PRAGMA table_info(run)")
                if r[1] not in ("id", "session_id", "run_key")
            ]
            run2 = con.execute(
                "SELECT id, run_key FROM run WHERE session_id = ? ORDER BY id LIMIT 1",
                (s2,),
            ).fetchone()
            run3 = con.execute(
                f"INSERT INTO run (session_id, run_key, {', '.join(rcols)})"
                f" SELECT ?, ?, {', '.join(rcols)} FROM run WHERE id = ?",
                (s3, row2["session_key"] + "-01", run2[0]),
            ).lastrowid
            fcols = [
                r[1]
                for r in con.execute("PRAGMA table_info(gps_fix)")
                if r[1] not in ("id", "session_id")
            ]
            con.execute(
                f"INSERT INTO gps_fix (session_id, {', '.join(fcols)})"
                f" SELECT ?, {', '.join(fcols)} FROM gps_fix WHERE session_id = ?",
                (s3, s2),
            )
            gcols = [
                r[1]
                for r in con.execute("PRAGMA table_info(sighting)")
                if r[1] not in ("id", "session_id", "run_id")
            ]
            con.execute(
                f"INSERT INTO sighting (session_id, run_id, {', '.join(gcols)})"
                f" SELECT ?, ?, {', '.join(gcols)} FROM sighting WHERE session_id = ?",
                (s3, run3, s2),
            )
            acols = [
                r[1]
                for r in con.execute("PRAGMA table_info(ap_session)")
                if r[1] != "session_id"
            ]
            con.execute(
                f"INSERT INTO ap_session (session_id, {', '.join(acols)})"
                f" SELECT ?, {', '.join(acols)} FROM ap_session WHERE session_id = ?",
                (s3, s2),
            )
            # Planted differences, by rank predicate over drive 1's sorted bssid list.
            ranked = [
                r[0]
                for r in con.execute(
                    "SELECT bssid FROM ap_session WHERE session_id = ? ORDER BY bssid",
                    (s1,),
                )
            ]
            gone = [b for i, b in enumerate(ranked) if i % 6 == 0]
            new = [b for i, b in enumerate(ranked) if i % 9 == 3]
            flip = [b for i, b in enumerate(ranked) if i % 11 == 5]
            # Gone means absent from every comparison drive, so both lose the row.
            for b in gone:
                for sid in (s2, s3):
                    con.execute(
                        "DELETE FROM sighting WHERE session_id = ? AND mac = ?",
                        (sid, b),
                    )
                    con.execute(
                        "DELETE FROM ap_session WHERE session_id = ? AND bssid = ?",
                        (sid, b),
                    )
            for b in new:
                con.execute(
                    "DELETE FROM sighting WHERE session_id = ? AND mac = ?", (s1, b)
                )
                con.execute(
                    "DELETE FROM ap_session WHERE session_id = ? AND bssid = ?",
                    (s1, b),
                )
            for b in flip:
                con.execute(
                    "UPDATE ap_session SET security_class = 'open'"
                    " WHERE session_id = ? AND bssid = ?"
                    " AND coalesce(security_class, '') <> 'open'",
                    (s3, b),
                )
    finally:
        con.close()
    _assert_three_drive_compare_shape(db, scale["three"] if scale else None)
    return db


#: ``_assert_three_drive_compare_shape``'s tuple for the invented base: (sessions,
#: distinct BSSIDs, drive 3 APs, drive 3 fixes, drive 3 start), measured on the builder.
THREE_DRIVE_SHAPE = (3, 2450, 2058, 1293, "2026-10-04T12:45:17Z")


def _assert_three_drive_compare_shape(db, shape=None):
    """Fail loudly unless ``db`` holds the three-drive shape, as ONE tuple equality.

    The tuple is the D-480 self-check, measured on first run of the builder;
    ``shape`` defaults to ``THREE_DRIVE_SHAPE``.
    """
    expected = THREE_DRIVE_SHAPE if shape is None else shape
    con = sqlite3.connect(db)
    try:
        s3 = con.execute("SELECT max(id) FROM session").fetchone()[0]
        got = (
            con.execute("SELECT count(*) FROM session").fetchone()[0],
            con.execute("SELECT count(DISTINCT bssid) FROM ap_session").fetchone()[0],
            con.execute(
                "SELECT count(*) FROM ap_session WHERE session_id = ?", (s3,)
            ).fetchone()[0],
            con.execute(
                "SELECT count(*) FROM gps_fix WHERE session_id = ?", (s3,)
            ).fetchone()[0],
            con.execute("SELECT start_utc FROM session WHERE id = ?", (s3,)).fetchone()[
                0
            ],
        )
        assert got == expected, got
    finally:
        con.close()


@pytest.fixture(scope="module")
def three_drive_compare_db(tmp_path_factory):
    """``build_three_drive_compare_db`` once per module, for READ-ONLY consumers.

    Returns ``(db_path, keys_in_start_order)``. A test that WRITES must call the
    builder with its own ``tmp_path``.
    """
    db = build_three_drive_compare_db(tmp_path_factory.mktemp("three_drive"))
    con = sqlite3.connect(db)
    try:
        keys = [
            r[0]
            for r in con.execute("SELECT session_key FROM session ORDER BY start_utc")
        ]
    finally:
        con.close()
    return db, keys


# --- D-821: the CMP-11 budget drives at reference-drive scale, from invented bytes ----
# Round invented sizes, chosen at or above the reference drive's own figures. They are
# never equal to those figures or derived from them; the real figures stay in the
# gitignored local file, and tests/real/test_compare_budget_scale.py checks the
# "at or above" claim privately, reporting only a boolean.

#: Invented APs in each budget drive's source session.
BUDGET_AP_COUNT = 4000

#: Invented stations in each budget drive's source session.
BUDGET_STATION_COUNT = 1200

#: The least sighting count each budget drive's source session must hold.
BUDGET_SIGHTING_COUNT = 20000

#: AP log rows per sighted AP; with the counts above this clears ``BUDGET_SIGHTING_COUNT``.
_BUDGET_SIGHTINGS_PER_AP = 5

#: The budget scale for ``build_three_drive_compare_db(dest, BUDGET_SCALE)``: the folder
#: sizes, then the shared, two-drive and three-drive shapes measured on that build.
BUDGET_SCALE = {
    "folder": {
        "ap_count": BUDGET_AP_COUNT,
        "station_count": BUDGET_STATION_COUNT,
        "sightings_per_ap": _BUDGET_SIGHTINGS_PER_AP,
    },
    "shared": (4004, (3372, 149, 483)),
    "two": (4004, 3804, 200, 0, 20328, 19368, "2026-09-30T12:45:17Z"),
    "three": (3, 3770, 3172, 1293, "2026-10-04T12:45:17Z"),
}


@pytest.fixture(scope="module")
def budget_three_drive_db(tmp_path_factory):
    """The three-drive compare database at budget scale (D-821), for READ-ONLY consumers.

    Returns ``(db_path, keys_in_start_order)``, like ``three_drive_compare_db``.
    """
    db = build_three_drive_compare_db(tmp_path_factory.mktemp("budget_three"), BUDGET_SCALE)
    con = sqlite3.connect(db)
    try:
        keys = [
            r[0]
            for r in con.execute("SELECT session_key FROM session ORDER BY start_utc")
        ]
    finally:
        con.close()
    return db, keys


# --- Phase 13: station rows for the placeholder detail (plan 13-09) ----------


def _insert_client(con, session_id, mac, **overrides):
    """Insert the global ``client`` row and its per-session ``client_session`` row.

    Append-only, in ``_insert_ap``'s fixed-dict style: a key that is not already a
    column is refused, so the column list is never built from caller text.
    ``randomized`` is the one ``client`` column an override may set; ``assoc_bssid``
    defaults to ``None`` (not associated).
    """
    row = {
        "session_id": session_id,
        "mac": mac,
        "assoc_bssid": None,
        "best_power": -60,
        "packets": 3,
        "first_seen_utc": 1.0,
        "last_seen_utc": 2.0,
        "randomized": 0,
    }
    unknown = set(overrides) - set(row)
    assert not unknown, f"client_session has no column(s) {sorted(unknown)}"
    row.update(overrides)
    con.execute(
        "INSERT OR IGNORE INTO client (mac, randomized, manufacturer) VALUES (?, ?, NULL)",
        (mac, row["randomized"]),
    )
    con.execute(
        "INSERT INTO client_session (session_id, mac, assoc_bssid, best_power, packets,"
        " first_seen_utc, last_seen_utc) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session_id,
            mac,
            row["assoc_bssid"],
            row["best_power"],
            row["packets"],
            row["first_seen_utc"],
            row["last_seen_utc"],
        ),
    )


# --- Phase 14: hostile-SSID planted fixtures (ESS-05, D-363, D-365..D-367, D-370) ----
#
# Appended by plan 14-02, APPEND-ONLY. Every payload is built with chr()/bytes() so no
# live control, format or bidi character (and no backslash escape for one) is ever
# typed in this file. Rows are chosen by RULE (structure), never by value; nothing
# capture-derived is committed, and BSSIDs / MACs live only in memory (quick 260926-kjy).
# Imports go INSIDE the functions, for the reason stated at ``client_over``'s section.

#: label -> raw bytes written into AP field 13 (after a leading space, except ``lf``).
HOSTILE_AP_PAYLOADS = {
    "html": b"<img src=x onerror=alert(1)>",
    "formula": b'=HYPERLINK("http://example.invalid")',
    "fullwidth": (chr(0xFF1D) + "1+1").encode("utf-8"),
    "esc": ("a" + chr(0x1B) + "[31mred" + chr(0x1B) + "[0m").encode("utf-8"),
    "rlo": ("Cafe" + chr(0x202E) + "resu").encode("utf-8"),
    "nul": b"\x00" * 32,
    "invalid": b"bad" + bytes([0xFF, 0xFE, 0xC3]) + b"(end",
    "lf": ("top" + chr(10) + "tail").encode("utf-8"),
    "backslash": ("a" + chr(92) + "b").encode("utf-8"),
}

#: label -> the string the engine must store (each invalid byte -> U+FFFD, D-363 as amended).
HOSTILE_AP_EXPECTED = {
    "html": "<img src=x onerror=alert(1)>",
    "formula": '=HYPERLINK("http://example.invalid")',
    "fullwidth": chr(0xFF1D) + "1+1",
    "esc": "a" + chr(0x1B) + "[31mred" + chr(0x1B) + "[0m",
    "rlo": "Cafe" + chr(0x202E) + "resu",
    "nul": chr(0) * 32,
    "invalid": "bad" + chr(0xFFFD) * 3 + "(end",
    "lf": "top" + chr(10) + "tail",
    "backslash": "a" + chr(92) + "b",
}

HOSTILE_PROBE = "p" + chr(0x1B) + "[2J" + chr(0x202E) + "x"

#: Appended to the original ``session_id=`` value. ESC + "c" (not ESC + "[": "[" is a glob
#: metacharacter the identity reconciliation refuses).
HOSTILE_KEY_SUFFIX = chr(0x1B) + "c" + chr(0x202E) + "kcab"


def _rewrite_manifest_line(folder, listed_name, on_disk_name):
    """Replace the hash on ``listed_name``'s manifest line with the engine's own sha256."""
    from engine.ingest import sha256 as engine_sha256

    manifests = sorted(folder.glob("*.sha256"))
    assert len(manifests) == 1, f"expected one manifest in {folder}"
    out, hit = [], 0
    for line in manifests[0].read_bytes().split(b"\n"):
        if line.endswith(b"  " + listed_name.encode("utf-8")):
            line = (
                engine_sha256(folder / on_disk_name).encode()
                + b"  "
                + listed_name.encode("utf-8")
            )
            hit += 1
        out.append(line)
    assert hit == 1, f"manifest lists {listed_name} {hit} times, expected exactly 1"
    manifests[0].write_bytes(b"\n".join(out))


# --- appended by plan 17-01: builders for the shared session delete ----------


def _synthetic_other_folder(dest, name):
    """A synthetic folder whose only AP is one the standard synthetic folder lacks.

    ``build_synthetic_folder`` gives every session the same three BSSIDs, so
    deleting one such session always touches the others' access points. Replacing
    the -01 AP table with the row the standard builder keeps only in its (stub)
    -02 increment (the invented ``stub_only`` AP, D-783) gives a session with a
    BSSID of its own and no stations.
    """
    folder = build_synthetic_folder(dest, name=name)
    (folder / f"{name}-01.csv").write_bytes(synth_csv_bytes(("stub_only",)))
    return folder


def build_two_increment_db(dest):
    """One database: a session with TWO real increments, plus an unrelated session.

    Session ``twoinc`` has increment -02 promoted from stub to a real capture, its
    AP table the -01 table with every time moved one hour later. The engine writes
    ``ap_session`` with INSERT OR REPLACE (last increment wins) and widens ``ap``
    with min()/max(), so afterwards ``ap.first_seen_utc`` is EARLIER than
    ``ap_session.first_seen_utc`` for each of its APs. Session ``other`` carries a
    BSSID of its own. Deleting ``other`` therefore touches none of ``twoinc``'s
    APs, which is exactly what a scoped recompute must leave alone.

    Returns ``(db_path, twoinc_id, other_id, bssid)`` where ``bssid`` is one of
    ``twoinc``'s APs. Self-checks via :func:`_assert_two_increment_shape`.
    """
    dest = pathlib.Path(dest)
    db = str(dest / "twoinc.db")
    folder = build_synthetic_folder(dest / "twoinc", name="twoinc")
    # D-783: increment -02 is promoted with the invented -01 capture's own bytes.
    cap01 = (folder / "twoinc-01.cap").read_bytes()
    csv01 = (folder / "twoinc-01.csv").read_bytes()
    (folder / "twoinc-02.cap").write_bytes(cap01)
    (folder / "twoinc-02.csv").write_bytes(csv01.replace(b" 08:", b" 09:"))
    engine.ingest_session(db, str(folder), "twoinc")
    other = _synthetic_other_folder(dest / "other", "other")
    engine.ingest_session(db, str(other), "other")
    con = sqlite3.connect(db)
    try:
        ids = dict(con.execute("SELECT name, id FROM session"))
        bssid = con.execute(
            "SELECT bssid FROM ap_session WHERE session_id = ? ORDER BY bssid LIMIT 1",
            (ids["twoinc"],),
        ).fetchone()[0]
    finally:
        con.close()
    _assert_two_increment_shape(db, bssid)
    return db, ids["twoinc"], ids["other"], bssid


def _assert_two_increment_shape(db, bssid):
    """Fail loudly unless ``ap`` and ``ap_session`` disagree for ``bssid``.

    If they agreed, the untouched-row recompute test could not tell a scoped
    recompute from a blanket one.
    """
    con = sqlite3.connect(db)
    try:
        ap_first = con.execute(
            "SELECT first_seen_utc FROM ap WHERE bssid = ?", (bssid,)
        ).fetchone()[0]
        sess_first = con.execute(
            "SELECT first_seen_utc FROM ap_session WHERE bssid = ?", (bssid,)
        ).fetchone()[0]
    finally:
        con.close()
    assert ap_first < sess_first, (
        "the two-increment shape is not planted: ap.first_seen_utc should be earlier"
        f" than ap_session.first_seen_utc ({ap_first} vs {sess_first})"
    )


def build_abc_dbs(tmp_path):
    """Return ``ingest(name)``: ingest one more synthetic session into ONE database.

    Each call builds ``build_synthetic_folder(tmp_path / name, name=name)``, runs the
    real ``engine.ingest_session`` into ``tmp_path / "abc.db"`` and returns
    ``(session_id, session_key)``. The returned function carries the path as its
    ``db`` attribute. Drives the A/B/delete-B/C id-reuse test.
    """
    tmp_path = pathlib.Path(tmp_path)
    db = str(tmp_path / "abc.db")

    def ingest(name):
        folder = build_synthetic_folder(tmp_path / name, name=name)
        engine.ingest_session(db, str(folder), name)
        con = sqlite3.connect(db)
        try:
            return con.execute(
                "SELECT id, session_key FROM session WHERE name = ? ORDER BY id DESC",
                (name,),
            ).fetchone()
        finally:
            con.close()

    ingest.db = db
    return ingest


# --- Phase 18: planted cross-session compare fixture (plan 18-04) ------------

#: Metres per degree of latitude, the local equirectangular scale used by the planted
#: geometry below (a private copy: this block never imports the oracle or the classifier).
_PLANTED_M_PER_DEG = 111320.0
_PLANTED_MS_TO_MPH = 2.23694
#: The planted-radius margin: no decisive distance may sit within this of R.
_PLANTED_MARGIN_M = 2.0
_PLANTED_RADIUS_M = 150.0


def _insert_compare_ap(con, session_id, bssid, essid, **overrides):
    """``_insert_ap`` for the compare fixture: ``ap.locally_admin`` follows the address.

    ``_insert_ap`` hard-codes ``locally_admin = 1``. The compare plantings need both
    kinds, so this derives the flag from the first octet's locally-administered bit
    (0x02, as ``engine/ingest.py`` does) and inserts the ``ap`` row with ``OR IGNORE``
    so a BSSID that already has one keeps it (D-446, D-447).
    """
    la = 1 if int(bssid[:2], 16) & 2 else 0
    con.execute(
        "INSERT OR IGNORE INTO ap (bssid, locally_admin, manufacturer) VALUES (?, ?, NULL)",
        (bssid, la),
    )
    row = {
        "session_id": session_id,
        "bssid": bssid,
        "essid": essid,
        "hidden": 0,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -50,
        "is_self": 0,
        "est_lat": None,
        "est_lon": None,
        "est_method": None,
    }
    unknown = set(overrides) - set(row)
    assert not unknown, f"ap_session has no column(s) {sorted(unknown)}"
    row.update(overrides)
    columns = ", ".join(row)
    placeholders = ", ".join(f":{c}" for c in row)
    # Column list comes from this function's own fixed dict (guarded above).
    con.execute(f"INSERT INTO ap_session ({columns}) VALUES ({placeholders})", row)


def _planted_split(fixes):
    """``(driven, hole)`` segment lists of ``[(t, lat, lon)]`` under the D-445 rule.

    A step is driven when ``0 < dt <= GPS_GAP_S`` and its implied speed is within the
    engine cap. A fix is driven only as an endpoint of a driven step (D-450), so a
    speed-cap glitch or a time-isolated fix adds no segment of its own. Each segment is
    a pair of ``(lat, lon)`` tuples.
    """
    from backend.queries import GPS_GAP_S
    from engine.interpolate import MAX_IMPLIED_MPH, hav

    driven = []
    hole = []
    for k in range(1, len(fixes)):
        t0, a0, o0 = fixes[k - 1]
        t1, a1, o1 = fixes[k]
        dt = t1 - t0
        ok = 0 < dt <= GPS_GAP_S
        if ok:
            ok = hav(a0, o0, a1, o1) / dt * _PLANTED_MS_TO_MPH <= MAX_IMPLIED_MPH
        (driven if ok else hole).append(((a0, o0), (a1, o1)))
    return driven, hole


def _planted_min_dist(segments, lat, lon, cap=1000.0):
    """Metres from ``(lat, lon)`` to the nearest segment, or ``cap`` when none is closer."""
    import math

    kx = _PLANTED_M_PER_DEG * math.cos(math.radians(lat))
    ky = _PLANTED_M_PER_DEG
    best = cap
    for (a0, o0), (a1, o1) in segments:
        ax = (o0 - lon) * kx
        ay = (a0 - lat) * ky
        bx = (o1 - lon) * kx
        by = (a1 - lat) * ky
        if (
            (ax > best and bx > best)
            or (ax < -best and bx < -best)
            or (ay > best and by > best)
            or (ay < -best and by < -best)
        ):
            continue
        dx = bx - ax
        dy = by - ay
        length2 = dx * dx + dy * dy
        if length2 == 0.0:
            d = math.hypot(ax, ay)
        else:
            t = -(ax * dx + ay * dy) / length2
            t = max(0.0, min(t, 1.0))
            d = math.hypot(ax + t * dx, ay + t * dy)
        best = min(best, d)
    return best


def _planted_decide(split, radius_m, lat, lon):
    """``(reason, margin_ok)`` for a point against a ``_planted_split`` result.

    ``margin_ok`` is False when a distance that decided the reason sits within the
    planted margin of R, where projection rounding could flip it.
    """
    driven, hole = split
    dd = _planted_min_dist(driven, lat, lon)
    if dd <= radius_m:
        return "covered", abs(dd - radius_m) > _PLANTED_MARGIN_M
    dh = _planted_min_dist(hole, lat, lon)
    margin = (
        abs(dd - radius_m) > _PLANTED_MARGIN_M
        and abs(dh - radius_m) > _PLANTED_MARGIN_M
    )
    return ("track_gap" if dh <= radius_m else "out_of_radius"), margin


def _planted_reason(fixes, radius_m, lat, lon):
    """The D-445 coverage reason of a point against ``[(t, lat, lon)]`` by full scan."""
    if not fixes:
        return "no_track"
    return _planted_decide(_planted_split(fixes), radius_m, lat, lon)[0]


def _planted_near(fixes_slice, lat, lon, limit_m):
    """True when ``(lat, lon)`` is within ``limit_m`` of any fix in ``fixes_slice``."""
    import math

    kx = _PLANTED_M_PER_DEG * math.cos(math.radians(lat))
    for _t, a, o in fixes_slice:
        dy = (a - lat) * _PLANTED_M_PER_DEG
        if abs(dy) > limit_m:
            continue
        if math.hypot((o - lon) * kx, dy) <= limit_m:
            return True
    return False


def _planted_find_window(fixes, aps, wep_pts, far_fix, trunc_n, removed_t, d1_est):
    """Choose the drive-2 deletion window by a deterministic retry loop (D-444, D-445).

    ``fixes`` are drive 2's original fixes; ``aps`` maps bssid -> (index, band) for its
    track-placed APs; the far fix is appended to the surviving track for every check.
    Returns ``(i, j)``; raises with the criteria that never held otherwise.
    """
    import bisect

    n = len(fixes)
    t0 = fixes[0][0]
    times = [f[0] for f in fixes]
    ordered = sorted((idx, b) for b, (idx, _band) in aps.items())
    idxs = [o[0] for o in ordered]
    first_i = max(bisect.bisect_left(times, t0 + 600.0), trunc_n)
    middle = max(n // 3, first_i)
    ever = dict.fromkeys(("c", "d", "e", "f1", "f2"), False)
    tried = 0
    for length in (120, 180, 240, 360, 480, 600):
        starts = list(range(middle, n, 10)) + list(range(first_i, middle, 10))
        for i in starts:
            j = bisect.bisect_left(times, times[i] + length)
            if j > n - 20:
                continue
            lo, hi = bisect.bisect_left(idxs, i), bisect.bisect_left(idxs, j)
            window_aps = [ordered[k][0] for k in range(lo, hi)]
            if not window_aps:
                continue
            by_idx = {aps_b: b for b, (aps_b, _x) in aps.items()}
            removed_w = [by_idx[x] for x in window_aps]
            if any(_planted_near(fixes[i:j], la, lo_, 400.0) for la, lo_ in wep_pts):
                continue
            tried += 1
            survivors = fixes[trunc_n:i] + fixes[j:] + [far_fix]
            half = (j - i) // 2
            chain = fixes[i : i + half]
            if not chain:
                continue
            split2 = _planted_split(survivors)
            split3 = _planted_split(chain)
            ok = True
            hit = dict.fromkeys(ever, False)
            for b in removed_w:
                la, lo_ = d1_est[b]
                idx, band = aps[b]
                reason, m2 = _planted_decide(split2, _PLANTED_RADIUS_M, la, lo_)
                reason3, m3 = _planted_decide(split3, _PLANTED_RADIUS_M, la, lo_)
                if not (m2 and m3):
                    ok = False
                    break
                useful = band in ("2.4", "5")
                if useful and reason == "covered":
                    hit["c"] = True
                if useful and reason == "track_gap":
                    hit["d"] = True
                if band == "5" and i <= idx < i + half and reason != "covered":
                    hit["e"] = True
                if useful and reason != "covered" and reason3 != "covered":
                    hit["f2"] = True
            if not ok:
                continue
            for b in removed_t:
                la, lo_ = d1_est[b]
                m2 = _planted_decide(split2, _PLANTED_RADIUS_M, la, lo_)[1]
                m3 = _planted_decide(split3, _PLANTED_RADIUS_M, la, lo_)[1]
                if not (m2 and m3):
                    ok = False
                    break
            hit["f1"] = ok
            for key, value in hit.items():
                ever[key] = ever[key] or value
            if ok and all(hit.values()):
                return i, j
    missing = sorted(k for k, v in ever.items() if not v)
    raise AssertionError(
        f"no drive-2 window satisfied the planted-fixture criteria after {tried}"
        f" candidate windows; criteria that never held: {missing}"
    )


#: The planted compare's WEP trio (30-18, D-783): the only WEP APs of its invented
#: folder. All three are locally administered (``index % 9 == 4``) and sighted; their
#: strongest sightings sit on the second track run, clear of the truncated prefix and
#: of every candidate deletion window. Two report a 2.4 GHz channel (gone in drive 2)
#: and one reports channel -1 (``index % 97 == 50``), so its band is unknown.
PLANTED_WEP_INDICES = frozenset({22, 2182, 2281})

#: The planted scale for ``build_two_drive_compare_db(dest, PLANTED_SCALE)``: the
#: default invented folder with the WEP trio above, then the shared and two-drive
#: shapes measured on that build.
PLANTED_SCALE = {
    "folder": {"wep_indices": PLANTED_WEP_INDICES},
    "shared": (2604, (2174, 107, 323)),
    "two": (2604, 2601, 3, 0, 5578, 5572, "2026-09-30T12:45:17Z"),
}


def build_compare_planted_db(dest):
    """The two-drive database plus plantings that exercise every compare verdict.

    Derives from :func:`build_two_drive_compare_db` (on ``PLANTED_SCALE``, the invented
    pair with the WEP trio, D-783) with SQL only (D-444) and returns
    ``(db_path, manifest)``. The manifest records what was planted, chosen by predicate
    (never by a literal address); geometry-edge expectations stay with the test's naive
    oracle. The invented pair's ingests read a tmp ``PROWL_SELF_APS`` file naming
    ``INVENTED_SELF_AP``, so every drive keeps ``is_self = 1`` rows. See the module
    fixture :func:`compare_planted_db`.
    """
    db = build_two_drive_compare_db(dest, PLANTED_SCALE)
    con = sqlite3.connect(db)
    try:
        with con:
            manifest = _plant_compare(con)
    finally:
        con.close()
    _assert_compare_planted_shape(db)
    return db, manifest


def _plant_compare(con):
    """Apply every planting to the open ``con`` (one transaction); return the manifest."""
    import datetime
    import re

    sids = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
    s1, s2 = sids
    keys = {r[0]: r[1] for r in con.execute("SELECT id, session_key FROM session")}
    run2 = con.execute("SELECT id FROM run WHERE session_id = ?", (s2,)).fetchone()[0]
    fixes = [
        tuple(r)
        for r in con.execute(
            "SELECT t_utc, lat, lon FROM gps_fix WHERE session_id = ? ORDER BY t_utc",
            (s2,),
        )
    ]
    by_coord = {}
    for k, (_t, la, lo) in enumerate(fixes):
        by_coord.setdefault((la, lo), k)
    d1_est = {}
    for b, la, lo in con.execute(
        "SELECT bssid, est_lat, est_lon FROM ap_session WHERE session_id = ?"
        " AND est_lat IS NOT NULL",
        (s1,),
    ):
        d1_est[b] = (la, lo)
    aps = {}  # bssid -> (fix index, band) for drive-2 track-placed APs
    for b, la, lo, band in con.execute(
        "SELECT bssid, est_lat, est_lon, band FROM ap_session"
        " WHERE session_id = ? AND est_method = 'strongest_sighting'",
        (s2,),
    ):
        aps[b] = (by_coord[(la, lo)], band)
    wep_pts = [
        d1_est[r[0]]
        for r in con.execute(
            "SELECT bssid FROM ap_session WHERE session_id = ? AND security_class = 'wep'",
            (s1,),
        )
    ]
    wep = {
        r[0]
        for r in con.execute(
            "SELECT bssid FROM ap_session WHERE session_id = ? AND security_class = 'wep'",
            (s1,),
        )
    }
    assert len(wep) == 3 and len(wep_pts) == 3, (len(wep), len(wep_pts))

    # The far drive-2 fix (row 6) joins the surviving track for every check below.
    last_t, last_la, last_lo = fixes[-1]
    d1_fixes = [
        (la, lo)
        for la, lo in con.execute(
            "SELECT lat, lon FROM gps_fix WHERE session_id = ?", (s1,)
        )
    ]
    far_fix = None
    step = 0.05
    for dla, dlo in ((step, 0.0), (-step, 0.0), (0.0, step), (0.0, -step)):
        cand = (last_t + 1000.0, last_la + dla, last_lo + dlo)
        if not _planted_near(
            [(0, la, lo) for la, lo in d1_fixes], cand[1], cand[2], 5000.0
        ):
            far_fix = cand
            break
    assert far_fix is not None, (
        "no offset puts a drive-2 fix 5 km from every drive-1 fix"
    )

    # Row 4 (truncation) size, from the full list: a monotone condition, so the smallest
    # N is the largest of (AP index + 1, one past the last fix within 350 m of the AP).
    import math

    third = len(fixes) // 3
    best_n = None
    for b, (idx, _band) in aps.items():
        if idx >= third or b not in d1_est:
            continue
        la, lo = d1_est[b]
        kx = _PLANTED_M_PER_DEG * math.cos(math.radians(la))
        g = 0
        for k in range(len(fixes) - 1, -1, -1):
            dy = (fixes[k][1] - la) * _PLANTED_M_PER_DEG
            if abs(dy) <= 350.0 and math.hypot((fixes[k][2] - lo) * kx, dy) <= 350.0:
                g = k + 1
                break
        need = max(idx + 1, g)
        if best_n is None or need < best_n:
            best_n = need
    assert best_n is not None and best_n < third, best_n
    trunc_n = best_n
    removed_t = {b for b, (idx, _x) in aps.items() if idx < trunc_n}
    assert not any(
        _planted_near(fixes[:trunc_n], la, lo, 400.0) for la, lo in wep_pts
    ), "a WEP estimate sits within 400 m of the truncated drive-2 prefix"

    i, j = _planted_find_window(
        fixes, aps, wep_pts, far_fix, trunc_n, removed_t, d1_est
    )
    half = (j - i) // 2
    removed_w = {b for b, (idx, _x) in aps.items() if i <= idx < j}
    t_lo, t_hi = fixes[i][0], fixes[j - 1][0]
    assert fixes[trunc_n - 1][0] < t_lo, (
        f"truncation ends at {fixes[trunc_n - 1][0]} but the window starts at {t_lo}"
    )

    # Rows 3, 4: delete the fixes and every drive-2 row placed on them.
    deleted = fixes[:trunc_n] + fixes[i:j]
    con.execute(
        "DELETE FROM gps_fix WHERE session_id = ? AND (t_utc < ? OR t_utc BETWEEN ? AND ?)",
        (s2, fixes[trunc_n][0], t_lo, t_hi),
    )
    for group in (removed_w, removed_t):
        for b in sorted(group):
            con.execute(
                "DELETE FROM sighting WHERE session_id = ? AND mac = ?", (s2, b)
            )
            con.execute(
                "DELETE FROM ap_session WHERE session_id = ? AND bssid = ?", (s2, b)
            )

    # Row 6: the far drive-2 fix itself.
    con.execute(
        "INSERT INTO gps_fix (session_id, t_utc, lat, lon) VALUES (?, ?, ?, ?)",
        (s2,) + far_fix,
    )

    # Row 11: the third drive, copying drive 1's setup and the first half of the window.
    cols = [
        r[1] for r in con.execute("PRAGMA table_info(session)") if r[1] not in ("id",)
    ]
    row1 = dict(
        zip(
            cols,
            con.execute(
                f"SELECT {', '.join(cols)} FROM session WHERE id = ?", (s1,)
            ).fetchone(),
        )
    )
    end1 = datetime.datetime.strptime(row1["end_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.UTC
    )
    row1["session_key"] = re.sub(r"-\d{8}-\d{6}$", "-20261007-084517", keys[s1])
    assert row1["session_key"] != keys[s1]
    row1["band"] = "bg"
    row1["has_track"] = 1
    row1["start_utc"] = "2026-10-07T12:45:17Z"
    row1["end_utc"] = (end1 + datetime.timedelta(days=14)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    cur = con.execute(
        f"INSERT INTO session ({', '.join(row1)}) VALUES ({', '.join('?' for _ in row1)})",
        list(row1.values()),
    )
    s3 = cur.lastrowid
    con.execute(
        "INSERT INTO source_file (session_id, run_id, filename, kind) VALUES (?, NULL, ?, 'meta')",
        (s3, row1["session_key"] + ".meta"),
    )
    chain = fixes[i : i + half]
    fcols = [
        r[1] for r in con.execute("PRAGMA table_info(gps_fix)") if r[1] != "session_id"
    ]
    con.execute(
        f"INSERT INTO gps_fix (session_id, {', '.join(fcols)})"
        f" SELECT ?, {', '.join(fcols)} FROM gps_fix WHERE session_id = ?"
        " AND t_utc BETWEEN ? AND ?",
        (s3, s1, chain[0][0], chain[-1][0]),
    )
    acols = [
        r[1]
        for r in con.execute("PRAGMA table_info(ap_session)")
        if r[1] != "session_id"
    ]
    d3_aps = {
        r[0]
        for r in con.execute(
            "SELECT a.bssid FROM ap_session a WHERE a.session_id = ?"
            " AND a.est_method = 'strongest_sighting' AND a.band = '2.4'"
            " AND EXISTS (SELECT 1 FROM gps_fix g WHERE g.session_id = ?"
            "   AND g.lat = a.est_lat AND g.lon = a.est_lon)",
            (s1, s3),
        )
    }
    for b in sorted(d3_aps):
        con.execute(
            f"INSERT INTO ap_session (session_id, {', '.join(acols)})"
            f" SELECT ?, {', '.join(acols)} FROM ap_session WHERE session_id = ? AND bssid = ?",
            (s3, s1, b),
        )

    # Row 14: drive 2's meta stamp follows its shifted start (the D-448 replay stays quiet).
    name2 = con.execute(
        "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'meta'", (s2,)
    ).fetchone()[0]
    new_name = re.sub(r"\d{8}-\d{6}(?=\.meta$)", "20260930-084517", name2)
    assert new_name != name2
    con.execute(
        "UPDATE source_file SET filename = ? WHERE session_id = ? AND kind = 'meta'",
        (new_name, s2),
    )

    # The recorded window subsets describe the FINAL drive-2 track.
    final = con.execute(
        "SELECT t_utc, lat, lon FROM gps_fix WHERE session_id = ? ORDER BY t_utc", (s2,)
    ).fetchall()
    split2 = _planted_split(final)
    split3 = _planted_split(chain)
    edge_gone, track_gap, band_nc, pair_kept = set(), set(), set(), set()
    for b in sorted(removed_w):
        idx, band = aps[b]
        la, lo = d1_est[b]
        reason = _planted_decide(split2, _PLANTED_RADIUS_M, la, lo)[0]
        reason3 = _planted_decide(split3, _PLANTED_RADIUS_M, la, lo)[0]
        useful = band in ("2.4", "5")
        if useful and reason == "covered":
            edge_gone.add(b)
        if useful and reason == "track_gap":
            track_gap.add(b)
        if band == "5" and i <= idx < i + half and reason != "covered":
            band_nc.add(b)
        if useful and reason != "covered" and reason3 != "covered":
            pair_kept.add(b)
    manifest = {
        "keys": {"d1": keys[s1], "d2": keys[s2], "d3": row1["session_key"]},
        "ids": {"d1": s1, "d2": s2, "d3": s3},
        "window": {
            "t0": t_lo,
            "t1": t_hi,
            "removed": removed_w,
            "edge_gone": edge_gone,
            "track_gap": track_gap,
            "band_not_captured": band_nc,
            "pair_kept": pair_kept,
        },
        "truncation": {"t_end": fixes[trunc_n - 1][0], "removed": removed_t},
        "d3": {"t0": chain[0][0], "t1": chain[-1][0], "aps": d3_aps},
        "wep": wep,
        "far_fix": far_fix,
    }
    manifest["planted"] = _plant_compare_points(
        con, manifest, s1, s2, run2, deleted, far_fix
    )
    return manifest


def _plant_compare_points(con, manifest, s1, s2, run2, deleted, far_fix):
    """Rows 1, 2, 5-10, 12, 13: one planted BSSID per verdict, chosen by predicate."""
    taken = set(manifest["window"]["removed"]) | set(manifest["truncation"]["removed"])
    taken |= manifest["d3"]["aps"] | manifest["wep"]
    planted = {}
    from backend.queries import PLACEHOLDER_BSSIDS

    def pick(name, where, params=(), far=True):
        sql = (
            "SELECT a.bssid, a.est_lat, a.est_lon FROM ap_session a"
            " JOIN ap ON ap.bssid = a.bssid"
            " WHERE a.session_id = ? AND a.is_self = 0 AND EXISTS (SELECT 1 FROM ap_session b"
            "   WHERE b.session_id = ? AND b.bssid = a.bssid) AND "
            + where
            + " ORDER BY a.bssid"
        )
        for bssid, la, lo in con.execute(sql, (s1, s2) + tuple(params)).fetchall():
            if bssid in taken:
                continue
            if far and la is not None and _planted_near(deleted, la, lo, 400.0):
                continue
            taken.add(bssid)
            planted[name] = bssid
            return bssid
        raise AssertionError(f"no drive-1 AP satisfies the {name} predicate")

    track = "a.est_method = 'strongest_sighting' AND a.band IN ('2.4', '5')"
    gone = pick("gone", f"ap.locally_admin = 0 AND {track}")
    changed = pick(
        "changed",
        "ap.locally_admin = 0 AND a.est_method = 'strongest_sighting'"
        " AND a.security_class = 'wpa2'",
    )
    new = pick("new", f"ap.locally_admin = 0 AND {track}")
    new_rand = pick("new_randomized", f"ap.locally_admin = 1 AND {track}")
    pick(
        "position_uncertain",
        "ap.locally_admin = 0 AND a.est_method = 'strongest_interp'",
    )
    pick(
        "band_unknown",
        "ap.locally_admin = 0 AND a.est_method = 'strongest_sighting'"
        " AND a.band = 'unknown'",
    )
    pick(
        "no_position",
        "ap.locally_admin = 0 AND a.est_lat IS NULL AND a.band IN ('2.4', '5')"
        " AND a.bssid NOT IN (?, ?)",
        PLACEHOLDER_BSSIDS,
        far=False,
    )
    ambiguous = pick(
        "ambiguous",
        "ap.locally_admin = 0 AND a.est_method = 'strongest_interp' AND EXISTS ("
        "SELECT 1 FROM sighting s WHERE s.session_id = ? AND s.mac = a.bssid"
        " AND s.pos_source = 'interp' AND s.lat = a.est_lat AND s.lon = a.est_lon"
        " AND s.pos_err_m IS NOT NULL)",
        (s2,),
    )
    varies = pick(
        "varies_channel",
        "ap.locally_admin = 0 AND a.est_method = 'strongest_sighting' AND a.band = '2.4'"
        " AND a.channel IS NOT NULL",
    )

    for sid, mac in ((s2, gone), (s1, new), (s1, new_rand)):
        con.execute("DELETE FROM sighting WHERE session_id = ? AND mac = ?", (sid, mac))
        con.execute(
            "DELETE FROM ap_session WHERE session_id = ? AND bssid = ?", (sid, mac)
        )
    con.execute(
        "UPDATE ap_session SET security_class = 'open' WHERE session_id = ? AND bssid = ?",
        (s2, changed),
    )
    for name in ("position_uncertain", "band_unknown", "no_position"):
        mac = planted[name]
        con.execute("DELETE FROM sighting WHERE session_id = ? AND mac = ?", (s2, mac))
        con.execute(
            "DELETE FROM ap_session WHERE session_id = ? AND bssid = ?", (s2, mac)
        )

    # Row 12: a second interp sighting at the same coordinate with a different radius.
    t_utc, lat, lon, err = con.execute(
        "SELECT s.t_utc, s.lat, s.lon, s.pos_err_m FROM sighting s JOIN ap_session a"
        " ON a.session_id = s.session_id AND a.bssid = s.mac WHERE s.session_id = ?"
        " AND s.mac = ? AND s.pos_source = 'interp' AND s.lat = a.est_lat AND s.lon = a.est_lon"
        " ORDER BY s.t_utc LIMIT 1",
        (s2, ambiguous),
    ).fetchone()
    con.execute(
        "INSERT INTO sighting (session_id, run_id, t_utc, kind, mac, power, lat, lon,"
        " pos_source, pos_err_m) VALUES (?, ?, ?, 'ap', ?, -50, ?, ?, 'interp', ?)",
        (s2, run2, t_utc, ambiguous, lat, lon, err + 1.0),
    )

    # Row 13: a different 2.4 GHz channel in drive 2 only.
    old = con.execute(
        "SELECT channel FROM ap_session WHERE session_id = ? AND bssid = ?",
        (s2, varies),
    ).fetchone()[0]
    new_channel = (old % 11) + 1
    if new_channel == old:
        new_channel = 1
    con.execute(
        "UPDATE ap_session SET channel = ? WHERE session_id = ? AND bssid = ?",
        (new_channel, s2, varies),
    )

    # Row 6: drive-2-only APs on the far fix, one ordinary and one randomized.
    track_source = [
        r[0]
        for r in con.execute(
            "SELECT DISTINCT s.pos_source FROM sighting s WHERE s.session_id = ?"
            " AND EXISTS (SELECT 1 FROM ap_session a WHERE a.session_id = s.session_id"
            " AND a.bssid = s.mac AND a.est_method = 'strongest_sighting'"
            " AND a.est_lat = s.lat AND a.est_lon = s.lon)",
            (s2,),
        )
    ]
    assert len(track_source) == 1, track_source
    nic = 0x40
    while True:
        plain = synthetic_bssid(nic)
        rand = "02" + plain[2:]
        free = not con.execute(
            "SELECT 1 FROM ap WHERE bssid IN (?, ?)", (plain, rand)
        ).fetchone()
        if free:
            break
        nic += 1
    for name, bssid in (("first_observed", plain), ("first_observed_randomized", rand)):
        _insert_compare_ap(
            con,
            s2,
            bssid,
            "compare-planted",
            est_lat=far_fix[1],
            est_lon=far_fix[2],
            est_method="strongest_sighting",
        )
        _insert_sighting(
            con,
            s2,
            run2,
            bssid,
            far_fix[0],
            track_source[0],
            far_fix[1],
            far_fix[2],
            None,
        )
        planted[name] = bssid
    assert len(set(planted.values())) == len(planted) == 11, planted
    return planted


def _assert_compare_planted_shape(db):
    """Fail loudly unless ``db`` holds the planted shape, as ONE tuple equality."""
    con = sqlite3.connect(db)
    try:
        s1, s2, s3 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]

        def one(sql, *args):
            return con.execute(sql, args).fetchone()[0]

        aps = "SELECT count(*) FROM ap_session WHERE session_id = ?"
        fixes = "SELECT count(*) FROM gps_fix WHERE session_id = ?"
        meta = "SELECT filename FROM source_file WHERE session_id = ? AND kind = 'meta'"
        got = (
            one("SELECT count(*) FROM session"),
            one(aps, s1),
            one(aps, s2),
            one(aps, s3),
            one(fixes, s2),
            one(fixes, s3),
            one("SELECT band FROM session WHERE id = ?", s3),
            one(meta, s2)[-18:],
            one(meta, s3)[-18:],
            one(
                "SELECT count(*) FROM (SELECT s.mac FROM sighting s JOIN ap_session a"
                " ON a.session_id = s.session_id AND a.bssid = s.mac WHERE s.session_id = ?"
                " AND s.pos_source = 'interp' AND s.lat = a.est_lat AND s.lon = a.est_lon"
                " GROUP BY s.mac HAVING count(DISTINCT s.pos_err_m) > 1)",
                s2,
            ),
        )
        # Measured on the first build, never guessed: sessions, ap_session per drive,
        # gps_fix of d2 and d3, d3 band, the two meta stamps, ambiguous estimates.
        want = (
            3,
            2602,
            2378,
            51,
            1162,
            50,
            "bg",
            "260930-084517.meta",
            "261007-084517.meta",
            1,
        )
        assert got == want, got
    finally:
        con.close()


@pytest.fixture(scope="module")
def compare_planted_db(tmp_path_factory):
    """``build_compare_planted_db`` once per module: ``(db_path, manifest)``, READ-ONLY.

    A test that WRITES must call the builder with its own ``tmp_path``.
    """
    return build_compare_planted_db(tmp_path_factory.mktemp("compare_planted"))


# --- Phase 20 security-direction plantings (20-07; APPEND-ONLY) ---------------------


def _direction_eligible(con, s1, s2, from_class, taken):
    """Non-randomized BSSIDs in both drives with ``from_class`` in both, not yet taken."""
    from backend.queries import PLACEHOLDER_BSSIDS

    rows = con.execute(
        "SELECT a.bssid FROM ap_session a"
        " JOIN ap_session b ON b.bssid = a.bssid AND b.session_id = ?"
        " JOIN ap p ON p.bssid = a.bssid"
        " WHERE a.session_id = ? AND p.locally_admin = 0"
        " AND a.security_class = ? AND b.security_class = ?"
        " AND a.bssid NOT IN (?, ?) ORDER BY a.bssid",
        (s2, s1, from_class, from_class) + tuple(PLACEHOLDER_BSSIDS),
    ).fetchall()
    return [r[0] for r in rows if r[0] not in taken]


def plant_security_directions(db_path, per_pair=3):
    """Plant security changes of every direction on a test-owned two-drive DB.

    Picks by predicate (non-randomized, in both drives, same class in both before
    planting, never reused) and returns a manifest ``{(from, to): count}`` plus
    ``downgrades`` and ``total``. Raises ValueError when a pair has no eligible row
    (the fixture changed; do not widen the class choice).
    """
    con = sqlite3.connect(str(db_path))
    try:
        s1, s2 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")][:2]
        taken = set()
        manifest = {}
        # (from, to, drive written): the wep -> open pair writes the baseline drive.
        pairs = (
            ("enterprise", "wpa3", s2),
            ("wpa2", "wpa3_transition", s2),
            ("open", "wep", s2),
            ("wpa2", "open", s2),
            ("wpa3_transition", "open", s2),
            ("wep", "open", s1),
        )
        with con:
            for frm, to, written in pairs:
                # wep -> open: open in both drives, baseline rewritten to wep.
                pick_class = "open" if frm == "wep" else frm
                value = "wep" if frm == "wep" else to
                found = _direction_eligible(con, s1, s2, pick_class, taken)[:per_pair]
                if not found:
                    raise ValueError(f"no eligible BSSID for {frm} -> {to}")
                for bssid in found:
                    con.execute(
                        "UPDATE ap_session SET security_class = ?"
                        " WHERE session_id = ? AND bssid = ?",
                        (value, written, bssid),
                    )
                    taken.add(bssid)
                manifest[(frm, to)] = len(found)
    finally:
        con.close()
    from backend import compare

    manifest["downgrades"] = sum(
        n
        for k, n in manifest.items()
        if isinstance(k, tuple) and compare.security_direction(*k) == "downgrade"
    )
    manifest["total"] = sum(n for k, n in manifest.items() if isinstance(k, tuple))
    return manifest


def plant_many_downgrades(db_path, n):
    """Flip ``n`` eligible rows to open in the comparison drive; return the bssids.

    Eligible: non-randomized, in both drives, same class in both, class wpa2, wpa,
    wpa3_transition or enterprise (in that preference). Raises ValueError naming the
    eligible count when fewer than ``n`` exist.
    """
    con = sqlite3.connect(str(db_path))
    try:
        s1, s2 = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")][:2]
        pool = []
        for cls in ("wpa2", "wpa", "wpa3_transition", "enterprise"):
            pool.extend(_direction_eligible(con, s1, s2, cls, set(pool)))
        if len(pool) < n:
            raise ValueError(f"only {len(pool)} eligible rows, {n} requested")
        chosen = pool[:n]
        with con:
            for bssid in chosen:
                con.execute(
                    "UPDATE ap_session SET security_class = 'open'"
                    " WHERE session_id = ? AND bssid = ?",
                    (s2, bssid),
                )
    finally:
        con.close()
    return {"flipped": n, "bssids": chosen}


# --- appended by plan 22-01 (KIS-03..05, D-544) ---------------------------------
# Kismet test builders. Everything is written under tmp; nothing under fixtures/ is
# ever written, and the real drive-c folder is only symlinked or hashed.


#: The session basetemp when ``--basetemp`` is given (D-823); recorded at configure.
_SESSION_BASETEMP = []


def pytest_configure(config):
    basetemp = config.option.basetemp
    if basetemp:
        _SESSION_BASETEMP.append(pathlib.Path(basetemp))


def _refuse_in_repo_destination(path, builder):
    """Refuse a write destination inside the repo unless it sits under a temp root (D-823).

    A destination outside the repo is allowed. Inside the repo, only a temp root (the
    ``TMPDIR`` that ``tempfile`` resolves, or the session basetemp) whose first segment
    under the repo is a dot-directory, as ``.pytest-tmp`` is, admits a write. A temp
    root equal to the repo, or one outside it, never admits an in-repo write, so every
    captured-evidence folder stays refused for any ``TMPDIR`` value. Nothing is written
    before the check.
    """
    import tempfile

    repo = REPO.resolve()
    target = pathlib.Path(path).resolve()
    if not target.is_relative_to(repo):
        return
    for root in [pathlib.Path(tempfile.gettempdir()), *_SESSION_BASETEMP]:
        root = root.resolve()
        if (
            root != repo
            and root.is_relative_to(repo)
            and root.relative_to(repo).parts[0].startswith(".")
            and target.is_relative_to(root)
        ):
            return
    raise AssertionError(
        f"{builder} refuses a destination inside the repo outside a temp root: {path}"
    )


def build_kismet_db(
    path,
    *,
    db_version=9,
    kismet_version="2025.09.0",
    module="kismetlog",
    create_table=True,
):
    """Write a tiny SQLite file shaped like a .kismet header at ``path`` (tmp only).

    An existing target and its -journal/-wal/-shm sidecars are removed first so a
    test can rebuild a .kismet in place.
    """
    import os

    path = pathlib.Path(path)
    _refuse_in_repo_destination(path, "build_kismet_db")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    for suffix in ("-journal", "-wal", "-shm"):
        pathlib.Path(str(path) + suffix).unlink(missing_ok=True)
    con = sqlite3.connect(str(path))
    try:
        if create_table:
            con.execute(
                "CREATE TABLE KISMET (kismet_version TEXT, db_version INT, db_module TEXT)"
            )
            con.execute(
                "INSERT INTO KISMET VALUES (?, ?, ?)",
                (kismet_version, db_version, module),
            )
        else:
            con.execute("CREATE TABLE other (x)")
        con.commit()
    finally:
        con.close()
    for suffix in ("-journal", "-wal"):
        assert not os.path.lexists(str(path) + suffix), (
            f"build_kismet_db left a {suffix} sidecar beside {path}"
        )
    return path


def build_kismet_folder(
    dest,
    name="kis",
    *,
    stamp="20260919-000000",
    kismet_filename=None,
    tool="kismet",
    manifest=True,
    gpsjson=True,
    **db_kw,
):
    """Write a collector-style Kismet session folder at ``dest`` (tmp only)."""
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    written = []

    meta_name = f"{name}-{stamp}.meta"
    meta = f"session_id={name}-{stamp}\n"
    if tool is not None:
        meta += f"tool={tool}\n"
    (dest / meta_name).write_text(meta)
    written.append(meta_name)

    kis_name = kismet_filename or f"{name}-20260919-00-00-00-1.kismet"
    build_kismet_db(dest / kis_name, **db_kw)
    written.append(kis_name)

    if gpsjson:
        gps_name = f"{name}-{stamp}.gpsjson"
        tpv_lat = 38.0
        tpv_lon = -98.0
        tpv = (
            '{"class":"TPV","mode":3,"time":"2026-09-19T00:00:0%dZ",'
            f'"lat":{tpv_lat},"lon":{tpv_lon},"alt":1400.0}}\n'
        )
        (dest / gps_name).write_text(tpv % 1 + tpv % 2)
        written.append(gps_name)

    if manifest:
        man_name = f"{name}-{stamp}.sha256"
        body = "".join(f"{sha256(dest / n)}  {n}\n" for n in written)
        (dest / man_name).write_text(body)
    return dest


# --- appended by plan 23-01 (KIS-01 Wave 0, D-554/D-559/D-560/D-565) -----------------
# Synthetic db v9 .kismet builder. Everything is written under tmp; the builder refuses
# any path under fixtures/. MAC addresses are built at runtime; coordinates come from the
# SYNTHETIC_LAT / SYNTHETIC_LON names (Kismet geopoints are [lon, lat]).

KISMET_V9_DEVICE_COLUMNS = (
    ("first_time", "INT"),
    ("last_time", "INT"),
    ("devkey", "TEXT"),
    ("phyname", "TEXT"),
    ("devmac", "TEXT"),
    ("strongest_signal", "INT"),
    ("min_lat", "REAL"),
    ("min_lon", "REAL"),
    ("max_lat", "REAL"),
    ("max_lon", "REAL"),
    ("avg_lat", "REAL"),
    ("avg_lon", "REAL"),
    ("bytes_data", "INT"),
    ("type", "TEXT"),
    ("device", "BLOB"),
)
KISMET_V9_PACKET_COLUMNS = (
    ("ts_sec", "INT"),
    ("ts_usec", "INT"),
    ("phyname", "TEXT"),
    ("sourcemac", "TEXT"),
    ("destmac", "TEXT"),
    ("transmac", "TEXT"),
    ("frequency", "REAL"),
    ("devkey", "TEXT"),
    ("lat", "REAL"),
    ("lon", "REAL"),
    ("alt", "REAL"),
    ("speed", "REAL"),
    ("heading", "REAL"),
    ("packet_len", "INT"),
    ("signal", "INT"),
    ("datasource", "TEXT"),
    ("dlt", "INT"),
    ("packet", "BLOB"),
    ("error", "INT"),
    ("tags", "TEXT"),
    ("datarate", "REAL"),
    ("hash", "INT"),
    ("packetid", "INT"),
    ("packet_full_len", "INT"),
)

#: Invented; no real drive. 2026-09-19T00:15:00Z, on the harbor-loop date (D-783/D-785). It keeps the
#: conditions the Kismet rule tests lean on: a whole minute, EDT season, and a New York local date one
#: day behind the UTC date (20:15 local on the 18th).
KISMET_SYNTH_T0 = 1789776900
KISMET_ZERO_MAC = ":".join(["00"] * 6)


def kismet_mac(i, *, laa=False, multicast=False):
    """Uppercase colon-separated six-octet address built at runtime from integer ``i``."""
    first = (0x02 if laa else 0) | (0x01 if multicast else 0)
    octets = [first] + list(int(i).to_bytes(5, "big"))
    return ":".join(f"{o:02X}" for o in octets)


def kismet_device(
    mac,
    dtype,
    *,
    phy="IEEE802.11",
    first_time,
    last_time,
    strongest_signal=-60,
    peak=None,
    avg=None,
    channel="6",
    frequency_khz=2437000,
    base_crypt="",
    ssid_records=(),
    last_bssid=None,
    probes=(),
    manuf="PlantedVendorString",
    handshake=False,
    raw_blob=None,
    box=None,
):
    """A ``devices`` row dict. ``peak`` is (lat, lon, fix, time_sec) or None.

    ``box`` is (min_lat, min_lon, max_lat, max_lon) or None; plan 25-03 writes it
    as min_loc / max_loc geopoints in GeoJSON [lon, lat] order.
    """
    import json

    base = {
        "kismet.device.base.channel": channel,
        "kismet.device.base.frequency": frequency_khz,
        "kismet.device.base.crypt": base_crypt,
        "kismet.device.base.manuf": manuf,
    }
    if peak is not None:
        p_lat, p_lon, fix, tsec = peak
        base["kismet.device.base.signal"] = {
            "kismet.common.signal.peak_loc": {
                "kismet.common.location.geopoint": [p_lon, p_lat],
                "kismet.common.location.alt": 1400.0,
                "kismet.common.location.fix": fix,
                "kismet.common.location.time_sec": tsec,
                "kismet.common.location.time_usec": 0,
            }
        }
    if avg is not None:
        a_lat, a_lon = avg
    elif peak is not None:
        a_lat, a_lon = peak[0], peak[1]
    else:
        a_lat = a_lon = 0.0
    if peak is not None or avg is not None:
        base["kismet.device.base.location"] = {
            "kismet.common.location.avg_loc": {
                "kismet.common.location.geopoint": [a_lon, a_lat],
            }
        }
    if box is not None:
        b_min_lat, b_min_lon, b_max_lat, b_max_lon = box
        loc = base.setdefault("kismet.device.base.location", {})
        loc["kismet.common.location.min_loc"] = {
            "kismet.common.location.geopoint": [b_min_lon, b_min_lat]
        }
        loc["kismet.common.location.max_loc"] = {
            "kismet.common.location.geopoint": [b_max_lon, b_max_lat]
        }
    dot11 = {}
    adv, resp = [], []
    for rec in ssid_records:
        out = {
            "dot11.advertisedssid.ssid": rec.get("ssid", ""),
            "dot11.advertisedssid.cloaked": rec.get("cloaked", 0),
            "dot11.advertisedssid.crypt_bitfield": rec.get("crypt_bitfield", 0),
            "dot11.advertisedssid.crypt_string": rec.get("crypt_string", ""),
            "dot11.advertisedssid.last_time": rec.get("last_time", last_time),
        }
        if "mfp_required" in rec:
            out["dot11.advertisedssid.wpa_mfp_required"] = rec["mfp_required"]
        if "mfp_supported" in rec:
            out["dot11.advertisedssid.wpa_mfp_supported"] = rec["mfp_supported"]
        (resp if rec.get("kind") == "responded" else adv).append(out)
    if adv:
        dot11["dot11.device.advertised_ssid_map"] = adv
    if resp:
        dot11["dot11.device.responded_ssid_map"] = resp
    if probes:
        dot11["dot11.device.probed_ssid_map"] = [
            {"dot11.probedssid.ssid": s} for s in probes
        ]
    if last_bssid is not None:
        dot11["dot11.device.last_bssid"] = last_bssid
    if handshake:
        dot11["dot11.device.wpa_handshake_list"] = ["PLANTED-HANDSHAKE"]
        dot11["dot11.device.wpa_anonce_list"] = ["PLANTED-ANONCE"]
        dot11["dot11.device.wpa_nonce_list"] = ["PLANTED-NONCE"]
        dot11["dot11.eapol.packet"] = "PLANTED-EAPOL"
        dot11["dot11.eapol.rsn_pmkid"] = "PLANTED-PMKID"
    if dot11:
        base["dot11.device"] = dot11
    blob = raw_blob if raw_blob is not None else json.dumps(base).encode("utf-8")
    if box is not None:
        lat_lo, lon_lo, lat_hi, lon_hi = box
    elif peak is not None or avg is not None:
        lat_lo = lat_hi = peak[0] if peak is not None else a_lat
        lon_lo = lon_hi = peak[1] if peak is not None else a_lon
    else:
        lat_lo = lat_hi = lon_lo = lon_hi = 0.0
    return {
        "first_time": first_time,
        "last_time": last_time,
        "devkey": f"PLANTED_{mac}",
        "phyname": phy,
        "devmac": mac,
        "strongest_signal": strongest_signal,
        "min_lat": lat_lo,
        "min_lon": lon_lo,
        "max_lat": lat_hi,
        "max_lon": lon_hi,
        "avg_lat": a_lat,
        "avg_lon": a_lon,
        "bytes_data": 0,
        "type": dtype,
        "device": blob,
    }


def kismet_packet(
    sourcemac,
    ts_sec,
    *,
    ts_usec=0,
    lat,
    lon,
    signal=-55,
    speed_kmh=36.0,
    phy="IEEE802.11",
    error=0,
    packet_blob=None,
):
    """A ``packets`` row dict (speed is km/h, as Kismet stores it)."""
    return {
        "ts_sec": ts_sec,
        "ts_usec": ts_usec,
        "phyname": phy,
        "sourcemac": sourcemac,
        "destmac": KISMET_ZERO_MAC,
        "transmac": KISMET_ZERO_MAC,
        "frequency": 2437000.0,
        "devkey": "0",
        "lat": lat,
        "lon": lon,
        "alt": 1400.0,
        "speed": speed_kmh,
        "heading": 90.0,
        "packet_len": 32,
        "signal": signal,
        "datasource": "PLANTED-SOURCE",
        "dlt": 127,
        "packet": packet_blob if packet_blob is not None else b"PLANTED-EAPOL-BYTES",
        "error": error,
        "tags": "",
        "datarate": 1.0,
        "hash": 0,
        "packetid": 0,
        "packet_full_len": 32,
    }


# --- appended by plan 25-03 (Wave 0 for D-612/D-613) -------------------------------
KISMET_ALERT_COLUMNS = (
    ("ts_sec", "INT"),
    ("ts_usec", "INT"),
    ("phyname", "TEXT"),
    ("devmac", "TEXT"),
    ("lat", "REAL"),
    ("lon", "REAL"),
    ("header", "TEXT"),
    ("json", "BLOB"),
)
KISMET_ALERT_PLANTED_TEXT = "PLANTED-ALERT-TEXT"


def kismet_alert_row(
    *,
    t,
    header,
    alert_class,
    source_mac=None,
    dest_mac=None,
    phyname="IEEE802.11",
    text=KISMET_ALERT_PLANTED_TEXT,
):
    """An ``alerts`` row dict; ``t`` is a float epoch split into ts_sec / ts_usec.

    The json carries kismet.alert.text set to a planted marker the engine must
    never read.
    """
    import json

    sec = int(t)
    usec = round((t - sec) * 1_000_000)
    body = {
        "kismet.alert.header": header,
        "kismet.alert.class": alert_class,
        "kismet.alert.timestamp": t,
        "kismet.alert.text": text,
    }
    if source_mac is not None:
        body["kismet.alert.source_mac"] = source_mac
    if dest_mac is not None:
        body["kismet.alert.dest_mac"] = dest_mac
    return {
        "ts_sec": sec,
        "ts_usec": usec,
        "phyname": phyname,
        "devmac": source_mac or KISMET_ZERO_MAC,
        "lat": 0.0,
        "lon": 0.0,
        "header": header,
        "json": json.dumps(body).encode("utf-8"),
    }


def write_kismet_v2_side_schema(con):
    """Create the v2 PROWL Kismet side tables exactly as engine/kismet.py shipped them.

    The DDL below is a frozen literal copy of ``_create_kismet_schema`` at engine
    SHA prefix 0c82e148 (kismet_schema version 2). It is deliberately NOT imported
    from the engine: plan 25-05 moves the engine to v3 and keeps this helper as the
    frozen v2 shape for the v2 to v3 migration tests. The caller owns the
    transaction; nothing is committed here.
    """
    con.execute("CREATE TABLE IF NOT EXISTS kismet_schema (version INTEGER NOT NULL)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_capture ("
        " session_id INTEGER PRIMARY KEY REFERENCES session(id),"
        " kismet_version TEXT NOT NULL, db_version INTEGER NOT NULL,"
        " capture_sha256 TEXT NOT NULL, devices INTEGER NOT NULL,"
        " packets INTEGER NOT NULL, sightings INTEGER NOT NULL,"
        " sightings_unlocated_devices INTEGER NOT NULL,"
        " packets_no_device INTEGER NOT NULL, macs_no_device INTEGER NOT NULL,"
        " packets_zero_mac INTEGER NOT NULL, packets_no_position INTEGER NOT NULL)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_type_count ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " kismet_type TEXT NOT NULL,"
        " destination TEXT NOT NULL CHECK (destination IN ('ap','client','remainder')),"
        " reason TEXT, reason_key TEXT NOT NULL, warn INTEGER NOT NULL CHECK (warn IN (0,1)),"
        " devices INTEGER NOT NULL, located INTEGER NOT NULL,"
        " packets INTEGER NOT NULL,"
        " UNIQUE (session_id, kismet_type, destination, reason_key))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS kismet_device ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " mac TEXT NOT NULL,"
        " kind TEXT NOT NULL CHECK (kind IN ('ap','client')),"
        " kismet_type TEXT NOT NULL, crypt_bitfield INTEGER,"
        " peak_lat REAL, peak_lon REAL, peak_t REAL,"
        " PRIMARY KEY (session_id, mac))"
    )
    if con.execute("SELECT 1 FROM kismet_schema").fetchone() is None:
        con.execute("INSERT INTO kismet_schema(version) VALUES (2)")


def build_kismet_capture(
    path,
    *,
    devices=(),
    packets=(),
    kismet_version="2025.09.0",
    db_version=9,
    module="kismetlog",
    omit_device_columns=(),
    omit_tables=(),
    alerts=(),
):
    """Write a synthetic db v9 .kismet at ``path`` (tmp only; fixtures/ is refused)."""
    import os

    path = pathlib.Path(path)
    _refuse_in_repo_destination(path, "build_kismet_capture")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    for suffix in ("-journal", "-wal", "-shm"):
        pathlib.Path(str(path) + suffix).unlink(missing_ok=True)

    dev_cols = [c for c in KISMET_V9_DEVICE_COLUMNS if c[0] not in omit_device_columns]
    con = sqlite3.connect(str(path))
    try:
        if "KISMET" not in omit_tables:
            con.execute(
                "CREATE TABLE KISMET (kismet_version TEXT, db_version INT, db_module TEXT)"
            )
            con.execute(
                "INSERT INTO KISMET VALUES (?, ?, ?)",
                (kismet_version, db_version, module),
            )
        if "devices" not in omit_tables:
            con.execute(
                "CREATE TABLE devices ("
                + ", ".join(f"{n} {t}" for n, t in dev_cols)
                + ")"
            )
            names = [n for n, _ in dev_cols]
            for row in devices:
                con.execute(
                    f"INSERT INTO devices ({', '.join(names)}) VALUES"
                    f" ({', '.join('?' * len(names))})",
                    [row[n] for n in names],
                )
        if "packets" not in omit_tables:
            con.execute(
                "CREATE TABLE packets ("
                + ", ".join(f"{n} {t}" for n, t in KISMET_V9_PACKET_COLUMNS)
                + ")"
            )
            names = [n for n, _ in KISMET_V9_PACKET_COLUMNS]
            for row in packets:
                con.execute(
                    f"INSERT INTO packets ({', '.join(names)}) VALUES"
                    f" ({', '.join('?' * len(names))})",
                    [row[n] for n in names],
                )
        if "alerts" not in omit_tables:
            con.execute(
                "CREATE TABLE alerts (ts_sec INT, ts_usec INT, phyname TEXT,"
                " devmac TEXT, lat REAL, lon REAL, header TEXT, json BLOB)"
            )
            names = [n for n, _ in KISMET_ALERT_COLUMNS]
            for row in alerts:
                con.execute(
                    f"INSERT INTO alerts ({', '.join(names)}) VALUES"
                    f" ({', '.join('?' * len(names))})",
                    [row[n] for n in names],
                )
        con.commit()
    finally:
        con.close()
    for suffix in ("-journal", "-wal"):
        assert not os.path.lexists(str(path) + suffix), (
            f"build_kismet_capture left a {suffix} sidecar beside {path}"
        )
    return path


def build_kismet_capture_folder(
    dest,
    name="kis",
    *,
    stamp="20260919-000000",
    devices=(),
    packets=(),
    kismet_filename=None,
    meta=True,
    tool="kismet",
    manifest=True,
    gps_fixes=None,
    meta_extra=(),
    **capture_kw,
):
    """Write a collector-style Kismet session folder with a synthetic v9 capture."""
    import datetime as _dt

    def iso(t):
        return _dt.datetime.fromtimestamp(t, tz=_dt.UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    written = []

    if meta:
        meta_name = f"{name}-{stamp}.meta"
        text = f"session_id={name}-{stamp}\n"
        if tool is not None:
            text += f"tool={tool}\n"
        text += "collector=kismet_wardrive test\n"
        text += f"start={iso(KISMET_SYNTH_T0 - 60)}\n"
        text += f"end={iso(KISMET_SYNTH_T0 + 3600)}\n"
        text += "channels=1,6,11\n"
        for extra in meta_extra:
            text += extra.rstrip("\n") + "\n"
        (dest / meta_name).write_text(text)
        written.append(meta_name)

    kis_name = kismet_filename or f"{name}-20260919-00-00-00-1.kismet"
    build_kismet_capture(dest / kis_name, devices=devices, packets=packets, **capture_kw)
    written.append(kis_name)

    if gps_fixes is None:
        gps_fixes = [
            (KISMET_SYNTH_T0 + k, SYNTHETIC_LAT, SYNTHETIC_LON, 10.0) for k in range(3)
        ]
    gps_name = f"{name}-{stamp}.gpsjson"
    lines = "".join(
        f'{{"class":"TPV","mode":3,"time":"{iso(t)}","lat":{lat!r},"lon":{lon!r},'
        f'"alt":1400.0,"speed":{spd!r}}}\n'
        for (t, lat, lon, spd) in gps_fixes
    )
    (dest / gps_name).write_text(lines)
    written.append(gps_name)

    if manifest:
        man_name = f"{name}-{stamp}.sha256"
        body = "".join(f"{sha256(dest / n)}  {n}\n" for n in written)
        (dest / man_name).write_text(body)
    return dest


def standard_kismet_scenario():
    """(devices, packets) covering every device type and every packet partition (D-554)."""
    t0 = KISMET_SYNTH_T0
    ft, lt = t0, t0 + 100

    def at(k):
        return (SYNTHETIC_LAT + k * 0.001, SYNTHETIC_LON + k * 0.001, 3, t0 + k)

    def dev(i, dtype, **kw):
        laa = kw.pop("laa", False)
        return kismet_device(
            kismet_mac(i, laa=laa), dtype, first_time=ft, last_time=lt, **kw
        )

    a1, c1 = kismet_mac(1), kismet_mac(6)
    bridged, device = kismet_mac(8), kismet_mac(9)
    nodev = kismet_mac(10)

    devices = [
        dev(
            1,
            "Wi-Fi AP",
            peak=at(1),
            avg=(SYNTHETIC_LAT + 0.01, SYNTHETIC_LON + 0.01),
            base_crypt="WPA2-PSK AES-CCMP",
            ssid_records=[
                {
                    "kind": "advertised",
                    "ssid": "PlantedNet",
                    "cloaked": 0,
                    "crypt_bitfield": 1 << 22,
                    "crypt_string": "WPA2-PSK AES-CCMP",
                    "last_time": lt,
                }
            ],
        ),
        dev(2, "Wi-Fi AP", base_crypt=""),
        dev(3, "Wi-Fi WDS AP", peak=at(2)),
        dev(4, "Wi-Fi WDS"),
        dev(5, "Wi-Fi Ad-Hoc", laa=True, peak=at(3)),
        dev(6, "Wi-Fi Client", peak=at(4), last_bssid=a1, probes=("ProbeOne",)),
        dev(7, "Wi-Fi Client", laa=True, last_bssid=KISMET_ZERO_MAC),
        dev(8, "Wi-Fi Bridged"),
        dev(9, "Wi-Fi Device"),
    ]

    packets = []

    def pk(mac, k, **kw):
        lat, lon = SYNTHETIC_LAT + k * 0.0001, SYNTHETIC_LON + k * 0.0001
        packets.append(kismet_packet(mac, t0 + k, lat=lat, lon=lon, **kw))

    for k in (10, 11, 12):
        pk(a1, k)
    pk(kismet_mac(2), 13)
    for k in (14, 15):
        pk(c1, k)
    for k in (16, 17):
        pk(bridged, k)
    pk(device, 18)
    for k in (19, 20):
        pk(nodev, k)
    pk(KISMET_ZERO_MAC, 21)
    zero = 0.0
    packets.append(kismet_packet(a1, t0 + 22, lat=zero, lon=zero))
    return devices, packets


STANDARD_KISMET_EXPECTED = {
    "devices": 9,
    "aps": 5,
    "clients": 2,
    "remainder": 2,
    "located_aps": 3,
    "located_clients": 1,
    "sightings": 6,
    "sightings_ap": 4,
    "sightings_client": 2,
    "sightings_unlocated_devices": 1,
    "packets_total": 13,
    "packets_remainder": 3,
    "packets_no_device": 2,
    "macs_no_device": 1,
    "packets_zero_mac": 1,
    "packets_no_position": 1,
}


# --- appended by plan 24-21 (D-589/D-592) -----------------------------------------
# Hand-built rows for the phantom refusal. The v1.1 phantom is seeded exactly as the
# frozen engine/ingest.py wrote it (RESEARCH Pitfall 7): source_file kind 'other',
# sha256 NULL, no run row. The v2.0 row is the Phase 23 shape (kind 'kismet', a hash,
# a run) for the D-600 negative case.


def _seed_session_only(con, key):
    con.execute(
        "INSERT INTO session (session_key, name, collector, has_track, ingested_utc)"
        " VALUES (?, ?, ?, 0, ?)",
        (key, "seeded", "hand-built test fixture", "2026-01-01T00:00:00Z"),
    )
    return con.execute("SELECT id FROM session WHERE session_key = ?", (key,)).fetchone()[0]


def seed_kismet_phantom(db, filename, size, key):
    """Write a v1.1 phantom session into ``db``; returns its session id."""
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA_SQL.read_text())
        sid = _seed_session_only(con, key)
        con.execute(
            "INSERT INTO source_file (session_id, run_id, filename, kind, bytes, sha256,"
            " integrity) VALUES (?, NULL, ?, 'other', ?, NULL, 'no_manifest')",
            (sid, filename, size),
        )
        con.commit()
        return sid
    finally:
        con.close()


def seed_kismet_v2_row(db, filename, size, key, sha256):
    """Write a v2.0-shaped Kismet session row set into ``db``; returns its session id."""
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA_SQL.read_text())
        sid = _seed_session_only(con, key)
        cur = con.execute(
            "INSERT INTO run (session_id, run_key, cap_bytes, is_stub) VALUES (?, ?, ?, 0)",
            (sid, filename.removesuffix(".kismet"), size),
        )
        con.execute(
            "INSERT INTO source_file (session_id, run_id, filename, kind, bytes, sha256,"
            " integrity) VALUES (?, ?, ?, 'kismet', ?, ?, 'no_manifest')",
            (sid, cur.lastrowid, filename, size, sha256),
        )
        con.commit()
        return sid
    finally:
        con.close()


# --- appended by plan 25-05 (D-613) ---------------------------------------------
# The columns and table a v3 side schema adds on top of v2, in the engine's order.
KISMET_V3_DEVICE_COLUMNS = (
    "mfp_required",
    "mfp_supported",
    "box_min_lat",
    "box_min_lon",
    "box_max_lat",
    "box_max_lon",
)
KISMET_V3_CAPTURE_COLUMNS = ("side_version", "alerts_read")


def downgrade_kismet_side_to_v2(db):
    """Turn a v3 database file back into the v2 side-schema shape (tmp copies only).

    Drops kismet_alert and the six kismet_device and two kismet_capture columns the
    v3 schema added, then stamps version 2. Committed in its own transaction. Later
    plans use it to prove pre-v3 reads and the in-place migration.
    """
    con = sqlite3.connect(str(db))
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DROP TABLE IF EXISTS kismet_alert")
        for col in KISMET_V3_DEVICE_COLUMNS:
            con.execute(f"ALTER TABLE kismet_device DROP COLUMN {col}")
        for col in KISMET_V3_CAPTURE_COLUMNS:
            con.execute(f"ALTER TABLE kismet_capture DROP COLUMN {col}")
        con.execute("UPDATE kismet_schema SET version = 2")
        con.commit()
    finally:
        con.close()


# --- appended by plan 30-13 (D-712, D-778) ----------------------------------------
# The self-AP allowlist loads from the gitignored repository-root self_aps.txt
# (cli.load_self_aps). Synthetic tests must never read it, or the private and public
# suites would see different allowlists, so every test runs with PROWL_SELF_APS
# pointing at an empty per-session file. Every REAL ingest points it back at the
# repository file through one of the three real self-AP helpers in the private
# tests/real/conftest.py (D-775), so no real figure depends on the schema seed that 30-14
# removes.

#: The variable cli.self_aps_path reads; the same literal as cli.SELF_APS_ENV.
SELF_APS_ENV = "PROWL_SELF_APS"


@pytest.fixture(scope="session", autouse=True)
def isolated_self_aps(tmp_path_factory):
    """Point PROWL_SELF_APS at an empty file for the whole session (D-712)."""
    empty = tmp_path_factory.mktemp("self_aps") / "empty_self_aps.txt"
    empty.write_bytes(b"")
    mp = pytest.MonkeyPatch()
    mp.setenv(SELF_APS_ENV, str(empty))
    yield empty
    mp.undo()








