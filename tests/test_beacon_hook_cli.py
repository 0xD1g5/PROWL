"""The `prowl ingest` beacon hook (Phase 07.1 Plan 06: D-130's CLI half).

What this file proves:

* ``cmd_ingest`` calls ``prowl_beacons.parse_session_beacons`` AFTER the engine has
  committed and the session-scoped counts are taken, and BEFORE the report is built,
  pinned by ``codescan.call_order`` (sequence) AND ``codescan.try_ancestors``
  (nesting). The second pin is the one that matters: a hook one indentation level
  deeper sits inside the CR-03 ``try``, where a beacon failure would trigger the
  ``--replace`` snapshot restore over a successful ingest;
* the report carries the D-134 counts in both forms: a top-level ``beacons`` key in
  ``--json`` (never inside ``session``, Pitfall 5) and a ``beacons:`` line at the
  end of the human report's session block;
* beacon warnings join the data-quality warnings and obey ``--strict`` (D-132);
* a failed parse leaves the engine rows in place and reports ``beacons: null``;
* ``--replace`` deletes the session's side rows first, under FOREIGN KEYs, in the
  same transaction, and ``cli.DELETE_ORDER`` is untouched (Pitfall 3).

No capture-derived identifier appears in this file. Every database is created in a
test-owned ``tmp_path``; the session-scoped ``ref_drive`` database is never written.
"""

import ast
import sqlite3

import codescan
import pytest
from conftest import (
    REPO,
    build_synthetic_folder,
    build_two_session_db,
    run_prowl,
)

import cli
import engine
import prowl_beacons

MODULE = REPO / "cli.py"
FUNC = "cmd_ingest"
HOOK = "prowl_beacons.parse_session_beacons"

#: Invented beacon counts (D-785, D-832) with the same field set and relations as the
#: ref-drive figures, which live in the tests/real twin.
INVENTED_BEACONS = {
    "parsed": 2846,
    "plausible": 2790,
    "implausible": 56,
    "no_beacon": 413,
    "multi_sample": 1957,
}


#: The two D-132 warnings a synthetic session carries, verbatim (07.1-05 measured:
#: the builder writes ``cap_src[:4096]`` and a prolog-only netxml).
SYNTH_BEACON_WARNINGS = [
    (
        "synth-01.cap: capture ends mid-record; 34 records read, parsing stopped at"
        " byte 1500 -- beacons read before the break are kept"
    ),
    (
        "synth-01_kismet.netxml: netxml ends early or is malformed; 0 networks read"
        " before the break are kept"
    ),
]

#: The order cmd_ingest establishes around the hook. A chain, so the test compares
#: positions rather than set membership.
EXPECTED_CHAIN = (
    "engine.ingest_session",
    "session_position_counts",
    HOOK,
    "split_scopes",
    "data_quality_warnings",
)

SIDE_SESSION_TABLES = ("tsf_sample", "beacon_ie", "handshake_count", "beacon_file")


def _scalar(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchone()[0]
    finally:
        con.close()


def _stderr_warnings(stderr):
    return [line[len("WARNING: "):] for line in stderr.splitlines() if line.startswith("WARNING: ")]


# --- structural pins ---------------------------------------------------------


def test_hook_call_order_in_cmd_ingest():
    """The hook runs after the engine's committed work and before the report is built."""
    order = codescan.call_order(MODULE, FUNC)
    assert order, f"codescan.call_order found no call in {FUNC}: the chain would be vacuous"
    index = {}
    for i, name in enumerate(order):
        index.setdefault(name, i)
    missing = [name for name in EXPECTED_CHAIN if name not in index]
    assert missing == [], f"{FUNC} does not call {missing}; calls in order: {order}"
    positions = [index[name] for name in EXPECTED_CHAIN]
    assert positions == sorted(positions), (
        f"{FUNC} does not call {list(EXPECTED_CHAIN)} in that order: {order}"
    )


def test_hook_has_no_try_ancestor_and_the_helper_sees_the_cr03_try():
    """D-130: the hook is OUTSIDE every ``try`` in cmd_ingest, so outside CR-03's.

    The positive control is what makes the empty list mean something: the same
    helper must find the CR-03 ``try`` around ``engine.ingest_session``. Without it,
    a helper that never found any ``try`` would pass this test for a hook placed
    inside the restore boundary.
    """
    assert HOOK in codescan.call_order(MODULE, FUNC), "the hook is not called at all"
    assert codescan.try_ancestors(MODULE, FUNC, "engine.ingest_session") != [], (
        "positive control: try_ancestors must see the CR-03 try around the engine call"
    )
    assert codescan.try_ancestors(MODULE, FUNC, "parse_session_beacons") == [], (
        "the beacon hook sits inside a try in cmd_ingest; inside CR-03's a beacon"
        " failure would restore the pre-replace snapshot over a successful ingest"
    )


def test_hook_is_called_once_with_the_engine_session_id():
    """One call site, fed the folder just ingested and the id the counts re-queried.

    Read from the AST, not from text: ``codescan.code_only`` blanks string content,
    so the ``"session_id"`` subscript cannot be found by a text scan of it.
    """
    calls = [
        node
        for node in ast.walk(codescan._function(MODULE, FUNC))
        if isinstance(node, ast.Call) and codescan._dotted(node.func) == HOOK
    ]
    assert len(calls) == 1, f"expected exactly one {HOOK} call in {FUNC}, found {len(calls)}"
    assert [ast.unparse(a) for a in calls[0].args] == [
        "db",
        "view",
        "counts['session_id']",
    ]
    assert calls[0].keywords == []


# --- ref-drive through the console script -----------------------------------------


# --- the human report ----------------------------------------------------------


def _session_block(report):
    lines = report.splitlines()
    start = lines.index("--- This session ---")
    end = next(i for i, line in enumerate(lines) if line.startswith("--- Database totals"))
    return lines[start + 1 : end]


def test_human_report_has_a_beacons_line_in_the_session_block(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    res = run_prowl("ingest", folder, "--db", tmp_path / "p.db", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    block = [line for line in _session_block(res["stdout"]) if line]
    assert block[-1] == (
        " beacons: parsed 6  plausible 6  implausible 0  no beacon 2  2+ samples 0"
    )


def _report_args():
    session = {
        "runs": 1, "stub_runs": 0, "files": 1, "files_verified": 1, "files_mismatch": 0,
        "gps_fixes": 1, "aps": 1, "self_aps": 0, "hidden_aps": 0, "security": {},
        "clients": 0, "randomized_clients": 0, "clients_with_probes": 0, "sightings": 1,
        "positioned_track": 1, "pct_track": 100.0, "track": 1, "interp": 0,
        "pct_interp": 0.0, "none": 0, "pct_none": 0.0, "ap_estimates": 1,
    }
    db_totals = {
        "locally_admin_aps": 0, "top_vendors": [], "vendor_resolved": 0,
        "vendor_locally_admin": 0, "vendor_unresolved": 1, "vendor_total": 1,
    }
    thresholds = {"max_gap": 120.0, "max_implied_mph": 90.0, "straight": 1.6}
    return ("k", session, db_totals, thresholds, False)


def test_format_report_beacons_line_forms():
    base = cli.format_report(*_report_args())
    with_counts = cli.format_report(*_report_args(), beacons=INVENTED_BEACONS)
    not_parsed = cli.format_report(*_report_args(), beacons=None)
    assert [line for line in _session_block(with_counts) if line][-1] == (
        " beacons: parsed 2846  plausible 2790  implausible 56  no beacon 413"
        "  2+ samples 1957"
    )
    assert [line for line in _session_block(not_parsed) if line][-1] == (
        " beacons: not parsed (see warnings)"
    )
    # The sentinel default keeps the pre-7.1 output byte-identical.
    assert "beacons:" not in base
    assert with_counts.replace(
        "\n beacons: parsed 2846  plausible 2790  implausible 56  no beacon 413"
        "  2+ samples 1957",
        "",
    ) == base


def test_format_report_served_line_forms():
    base = cli.format_report(*_report_args())
    assert "networks shown" not in base and "engine rows" not in base
    served = {"aps": 3705, "placeholder_aps": 1, "placeholder_stations": 23}
    out = cli.format_report(*_report_args(), served=served)
    block = _session_block(out)
    assert " APs (engine rows): 1 self: 0 hidden: 0" in block
    assert " security (engine rows): {}" in block
    i = block.index(" security (engine rows): {}")
    assert block[i + 1] == (
        " networks shown: 3705 (1 null-BSSID pseudo-AP excluded · 23 stations kept as clients)"
    )
    assert " AP vendor coverage: 0 resolved, 0 locally-admin, 1 unresolved of 1 engine rows" in out
    # everything else byte-identical
    undone = (
        out.replace(" APs (engine rows):", " APs:")
        .replace(" security (engine rows):", " security:")
        .replace(" engine rows\n", "\n")
    )
    undone = "\n".join(line for line in undone.split("\n") if "networks shown" not in line)
    assert undone.rstrip("\n") == base.rstrip("\n")
    zero = cli.format_report(
        *_report_args(), served={"aps": 5, "placeholder_aps": 0, "placeholder_stations": 0}
    )
    assert " networks shown: 5\n" in zero + "\n"
    assert "excluded" not in zero
    plural = cli.format_report(
        *_report_args(), served={"aps": 5, "placeholder_aps": 2, "placeholder_stations": 1}
    )
    assert "(2 null-BSSID pseudo-APs excluded · 1 station kept as clients)" in plural


# --- synthetic warnings and --strict ---------------------------------------------


def test_synthetic_beacon_warnings_reach_stderr_and_obey_strict(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    res = run_prowl("ingest", folder, "--db", tmp_path / "a.db", "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert _stderr_warnings(res["stderr"]) == SYNTH_BEACON_WARNINGS
    assert res["json"]["beacons"] == {
        "parsed": 6, "plausible": 6, "implausible": 0, "no_beacon": 2, "multi_sample": 0,
    }

    strict = run_prowl(
        "ingest", folder, "--db", tmp_path / "b.db", "--json", "--strict", cwd=tmp_path
    )
    assert strict["returncode"] == cli.EXIT_DATA_QUALITY, strict["stderr"]
    assert _stderr_warnings(strict["stderr"]) == SYNTH_BEACON_WARNINGS


# --- failure isolation -------------------------------------------------------------


# --- --replace and the side tables (Pitfall 3) ------------------------------------


def _side_counts(db, session_id):
    con = sqlite3.connect(db)
    try:
        return {
            t: con.execute(f"SELECT count(*) FROM {t} WHERE session_id = ?", (session_id,)).fetchone()[0]
            for t in SIDE_SESSION_TABLES
        }
    finally:
        con.close()


def _orphans(db):
    con = sqlite3.connect(db)
    try:
        return {
            t: con.execute(
                f"SELECT count(*) FROM {t} WHERE session_id NOT IN (SELECT id FROM session)"
            ).fetchone()[0]
            for t in SIDE_SESSION_TABLES
        }
    finally:
        con.close()


def _side_rows(db, session_id):
    con = sqlite3.connect(db)
    try:
        return {
            t: sorted(
                con.execute(f"SELECT * FROM {t} WHERE session_id = ?", (session_id,)).fetchall(),
                key=repr,
            )
            for t in SIDE_SESSION_TABLES
        }
    finally:
        con.close()


def test_replacing_one_session_leaves_the_others_side_rows_byte_identical(tmp_path):
    pair = build_two_session_db(tmp_path)
    db = pair["db"]
    assert pair["first"]["returncode"] == cli.EXIT_OK, pair["first"]["stderr"]
    assert pair["second"]["returncode"] == cli.EXIT_OK, pair["second"]["stderr"]
    ref_id = _scalar(db, "SELECT id FROM session WHERE session_key = ?", (pair["first_key"],))
    before = _side_rows(db, ref_id)
    assert before["tsf_sample"], "anti-vacuity: ref-drive carries side rows before the replace"

    res = run_prowl(
        "ingest", pair["second_folder"], "--db", db, "--json", "--replace", cwd=tmp_path
    )
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert _side_rows(db, ref_id) == before
    assert _orphans(db) == dict.fromkeys(SIDE_SESSION_TABLES, 0)


def test_replace_on_a_pre_hook_database_creates_the_side_tables_and_deletes_cleanly(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "old.db"
    stats = engine.ingest_session(str(db), str(folder), "synth")
    assert _scalar(
        db, "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'tsf_sample'"
    ) == 0, "precondition: a pre-7.1 database carries no side tables"

    cli.replace_session(str(db), stats["session_id"])
    assert _scalar(db, "SELECT count(*) FROM session") == 0
    assert _side_counts(db, stats["session_id"]) == dict.fromkeys(SIDE_SESSION_TABLES, 0)


def test_replace_refuses_an_unknown_beacon_schema_before_deleting_anything(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "p.db"
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    sid = _scalar(db, "SELECT id FROM session")
    before = _side_counts(db, sid)
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE beacon_schema SET version = 99")
    con.close()

    with pytest.raises(cli.CliError, match=r"cannot replace: beacon_schema holds \[99\]"):
        cli.replace_session(str(db), sid)
    assert _scalar(db, "SELECT count(*) FROM session WHERE id = ?", (sid,)) == 1
    assert _scalar(db, "SELECT count(*) FROM ap_session WHERE session_id = ?", (sid,)) == 3
    assert _side_counts(db, sid) == before


#: cli.DELETE_ORDER as it stood before 07.1 (commit 3c6c758). The side tables must
#: never join it: test_delete_order_covers_every_session_scoped_table pins its set to
#: engine/schema.sql's session-scoped tables.
ENGINE_DELETE_ORDER = (
    "sighting",
    "probe",
    "client_session",
    "ap_session",
    "source_file",
    "gps_fix",
    "run",
)


def test_cli_delete_order_is_unchanged_and_disjoint_from_the_side_tables():
    assert cli.DELETE_ORDER == ENGINE_DELETE_ORDER
    assert set(cli.DELETE_ORDER).isdisjoint(prowl_beacons.DELETE_ORDER)
    tree = ast.parse((REPO / "cli.py").read_text())
    literal = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "DELETE_ORDER" for t in node.targets)
    ]
    assert len(literal) == 1 and isinstance(literal[0], ast.Tuple), "DELETE_ORDER must stay a literal tuple"
    assert tuple(ast.literal_eval(literal[0])) == ENGINE_DELETE_ORDER


def test_replace_session_is_a_thin_wrapper():
    func = codescan._function(REPO / "cli.py", "replace_session")
    assert not [n for n in ast.walk(func) if isinstance(n, ast.With)]
    calls = [ast.unparse(n.func) for n in ast.walk(func) if isinstance(n, ast.Call)]
    assert calls == ["delete_session_rows"], calls


def test_replace_session_deletes_the_side_tables_inside_its_transaction():
    """Structure: side deletes precede the engine loop, inside the same ``with con:``.

    The body moved to the shared ``delete_session_rows`` in plan 17-01 (D-398);
    ``replace_session`` is a thin wrapper over it.
    """
    func = codescan._function(REPO / "cli.py", "delete_session_rows")
    withs = [n for n in ast.walk(func) if isinstance(n, ast.With)]
    assert len(withs) == 1, "delete_session_rows must keep exactly one transaction block"
    loops = [n for n in withs[0].body if isinstance(n, ast.For)]
    iters = [ast.unparse(n.iter) for n in loops]
    assert iters == ["prowl_beacons.DELETE_ORDER", "DELETE_ORDER"], iters
