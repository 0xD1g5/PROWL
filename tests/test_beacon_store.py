"""Storage tests for `prowl_beacons` (Phase 07.1 Plan 05: CAP-01's storage half).

What this file proves:

* the side-schema (``ensure_schema``) creates five tables and two indexes
  idempotently, carries its OWN version row, never issues ``PRAGMA user_version``
  and coexists with ``cli.check_schema_version`` on v0 and v1 databases (D-37);
* ``prowl_beacons.DELETE_ORDER`` is DERIVED-census-pinned against the side DDL,
  child-first, and disjoint from ``cli.DELETE_ORDER`` (Pitfall 3);
* every SQL string ``prowl_beacons`` hands to a cursor is a literal, except the one
  f-string over the literal ``DELETE_ORDER`` tuple (T-07.1-08);
* ``parse_session_beacons`` reads only catalogued files, stores every sample, IE and
  handshake count, is idempotent, isolates its own transaction from the engine's
  rows, and reports D-134 counts and D-132 warnings.

Subjects are selected BY RULE at runtime. Every constructed address comes from
``synthetic_bssid()``; no capture identifier is written in this file.

The session-scoped ``ref_drive`` database is asserted on by exact equality elsewhere,
so it is COPIED (``shutil.copy2``) into a test-owned directory before any side table
is written. It is never written in place.
"""

import ast
import pathlib
import re
import shutil
import sqlite3

import codescan
import pytest
from conftest import (
    REPO,
    beacon_frame,
    build_pcap,
    synthetic_bssid,
)

import cli
import engine
import prowl_beacons
from engine.ingest import sha256

MODULE = REPO / "prowl_beacons.py"
SIDE_TABLES = ("beacon_schema", "beacon_file", "tsf_sample", "beacon_ie", "handshake_count")
SIDE_INDEXES = ("tsf_sample_session_bssid", "tsf_sample_session_oui")
EXECUTORS = ("execute", "executemany", "executescript")


def _master(con):
    return sorted(
        con.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
    )


def _user_version(con):
    return con.execute("PRAGMA user_version").fetchone()[0]


def _engine_ddl_without_stamp():
    ddl = (REPO / "engine" / "schema.sql").read_text(encoding="utf-8")
    lines = [ln for ln in ddl.splitlines() if not ln.strip().startswith("PRAGMA user_version")]
    stripped = "\n".join(lines)
    assert "PRAGMA user_version" not in stripped
    return stripped


def _docstring_ids(tree):
    scopes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, scopes)
        and node.body
        and ast.get_docstring(node, clean=False) is not None
    }


# --- ensure_schema --------------------------------------------------------------


def test_ensure_schema_creates_the_side_tables_and_indexes_idempotently():
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        names = {r[1] for r in _master(con)}
        assert set(SIDE_TABLES) <= names
        assert set(SIDE_INDEXES) <= names
        first = _master(con)
        prowl_beacons.ensure_schema(con)
        assert _master(con) == first
        rows = con.execute("SELECT version FROM beacon_schema").fetchall()
        assert rows == [(prowl_beacons.BEACON_SCHEMA_VERSION,)]
    finally:
        con.close()


def test_ensure_schema_never_moves_user_version_on_a_fresh_db():
    con = sqlite3.connect(":memory:")
    try:
        assert _user_version(con) == 0
        prowl_beacons.ensure_schema(con)
        assert _user_version(con) == 0
    finally:
        con.close()


def test_ensure_schema_ignores_a_foreign_user_version():
    con = sqlite3.connect(":memory:")
    try:
        con.execute("PRAGMA user_version = 7")
        prowl_beacons.ensure_schema(con)
        assert _user_version(con) == 7
    finally:
        con.close()


def test_no_executable_string_in_the_module_names_user_version():
    """The pragma may be EXPLAINED in a docstring; no other string may carry it."""
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    docstrings = _docstring_ids(tree)
    assert docstrings, "no docstring found: the exclusion below would be vacuous"
    hits = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        and "user_version" in node.value.lower()
    ]
    assert hits == [], f"prowl_beacons.py names user_version in code at lines {hits}"


def test_check_schema_version_passes_on_a_v0_db_carrying_side_tables(tmp_path):
    db = tmp_path / "v0.db"
    con = sqlite3.connect(db)
    try:
        con.executescript(_engine_ddl_without_stamp())
        prowl_beacons.ensure_schema(con)
        con.commit()
        assert _user_version(con) == 0
        assert con.execute(
            "SELECT count(*) FROM sqlite_master WHERE name = 'session'"
        ).fetchone()[0] == 1
    finally:
        con.close()
    cli.check_schema_version(str(db))


def test_ensure_schema_refuses_an_unknown_version():
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        con.execute("UPDATE beacon_schema SET version = 99")
        with pytest.raises(prowl_beacons.BeaconSchemaError) as info:
            prowl_beacons.ensure_schema(con)
        assert "99" in str(info.value)
        assert str(prowl_beacons.BEACON_SCHEMA_VERSION) in str(info.value)
    finally:
        con.close()


def test_ensure_schema_refuses_a_version_table_with_two_rows():
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        con.execute(
            "INSERT INTO beacon_schema(version) VALUES (?)",
            (prowl_beacons.BEACON_SCHEMA_VERSION,),
        )
        with pytest.raises(prowl_beacons.BeaconSchemaError):
            prowl_beacons.ensure_schema(con)
    finally:
        con.close()


def test_ensure_schema_refuses_an_empty_version_table_over_side_rows():
    """No version row but side data present: the rows' revision is unknown, so refuse."""
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        con.execute("DELETE FROM beacon_schema")
        con.execute(
            "INSERT INTO handshake_count(session_id, bssid, eapol_key_frames,"
            " eapol_other_frames, sae_commit_frames, sae_confirm_frames)"
            " VALUES (1, ?, 0, 0, 0, 0)",
            (synthetic_bssid(0x01),),
        )
        with pytest.raises(prowl_beacons.BeaconSchemaError):
            prowl_beacons.ensure_schema(con)
    finally:
        con.close()


def test_ensure_schema_stamps_an_empty_version_table_over_empty_side_tables():
    """CR-01 repair: a half-created side schema (no rows anywhere) is unstamped, not bricked.

    This is the state the pre-fix DDL autocommit left behind; a database already in it
    must recover on the next call rather than refuse every parse and replace for good.
    """
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        con.execute("DELETE FROM beacon_schema")
        prowl_beacons.ensure_schema(con)
        rows = con.execute("SELECT version FROM beacon_schema").fetchall()
        assert rows == [(prowl_beacons.BEACON_SCHEMA_VERSION,)]
    finally:
        con.close()


def test_a_rolled_back_caller_transaction_does_not_strand_beacon_schema(tmp_path):
    """CR-01: the reviewer's reproduction. Legacy transaction control, then a raise."""
    db = tmp_path / "rollback.db"
    con = sqlite3.connect(db)
    try:
        with pytest.raises(RuntimeError), con:
            prowl_beacons.ensure_schema(con)
            raise RuntimeError("a later statement in the caller's transaction failed")
        prowl_beacons.ensure_schema(con)
        rows = con.execute("SELECT version FROM beacon_schema").fetchall()
        assert rows == [(prowl_beacons.BEACON_SCHEMA_VERSION,)]
    finally:
        con.close()


class _FailingCreate:
    """A connection proxy whose CREATE TABLE for tsf_sample raises OperationalError."""

    def __init__(self, con):
        self._con = con

    def __getattr__(self, name):
        return getattr(self._con, name)

    def execute(self, sql, *args):
        if "CREATE TABLE IF NOT EXISTS TSF_SAMPLE" in sql.upper():
            raise sqlite3.OperationalError("disk I/O error")
        return self._con.execute(sql, *args)


@pytest.mark.parametrize("isolation_level", [None, ""])
def test_an_interrupted_ensure_schema_leaves_nothing_half_built(tmp_path, isolation_level):
    """CR-01: the side DDL and its version stamp commit or roll back as one unit."""
    db = tmp_path / "interrupted.db"
    con = sqlite3.connect(db, isolation_level=isolation_level)
    try:
        with pytest.raises(sqlite3.OperationalError):
            prowl_beacons.ensure_schema(_FailingCreate(con))
        assert not con.in_transaction
        names = {r[1] for r in _master(con)}
        assert names.isdisjoint(SIDE_TABLES), f"half-built side schema left: {sorted(names)}"
        prowl_beacons.ensure_schema(con)
        rows = con.execute("SELECT version FROM beacon_schema").fetchall()
        assert rows == [(prowl_beacons.BEACON_SCHEMA_VERSION,)]
    finally:
        con.close()


def test_a_failed_replace_on_a_pre_side_schema_db_does_not_brick_the_next_one(tmp_path):
    """CR-01 through ``cli.replace_session``: a DELETE that raises must not leave
    ``beacon_schema`` empty, or every later ``--replace`` is refused for good."""
    db, _folder, sid, _ = one_beacon_session(tmp_path)
    assert not query(db, "SELECT name FROM sqlite_master WHERE name = 'beacon_schema'")
    con = sqlite3.connect(db)
    try:
        con.execute(
            "CREATE TRIGGER block_session_delete BEFORE DELETE ON session"
            " BEGIN SELECT RAISE(ABORT, 'blocked for the test'); END"
        )
        con.commit()
    finally:
        con.close()
    with pytest.raises(sqlite3.Error):
        cli.replace_session(str(db), sid)
    assert query(db, "SELECT id FROM session") == [(sid,)], "the delete was not rolled back"
    con = sqlite3.connect(db)
    try:
        con.execute("DROP TRIGGER block_session_delete")
        con.commit()
    finally:
        con.close()
    cli.replace_session(str(db), sid)
    assert query(db, "SELECT id FROM session") == []
    assert query(db, "SELECT version FROM beacon_schema") == [
        (prowl_beacons.BEACON_SCHEMA_VERSION,)
    ]


# --- DELETE_ORDER census -----------------------------------------------------------


def _side_scoped_tables(con):
    tables = [
        name
        for (name,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    # Names come from sqlite_master of a DB this test just built: the same permitted
    # interpolation category as DELETE_ORDER's literal tuple (a PRAGMA binds nothing).
    return {
        name
        for name in tables
        if name != "session"
        and any(col[1] == "session_id" for col in con.execute(f'PRAGMA table_info("{name}")'))
    }


def test_delete_order_covers_every_side_table_with_a_session_id():
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        scoped = _side_scoped_tables(con)
    finally:
        con.close()
    order = prowl_beacons.DELETE_ORDER
    assert scoped, "the side DDL built no session-scoped table: the census is vacuous"
    assert scoped == set(order), (
        f"missing from prowl_beacons.DELETE_ORDER: {sorted(scoped - set(order))};"
        f" in DELETE_ORDER but not in the side DDL: {sorted(set(order) - scoped)}"
    )
    assert len(order) == len(set(order)), f"DELETE_ORDER has a duplicate: {order}"
    assert order[-1] == "beacon_file"


def test_delete_order_is_child_first():
    con = sqlite3.connect(":memory:")
    try:
        prowl_beacons.ensure_schema(con)
        order = prowl_beacons.DELETE_ORDER
        pairs = [
            (table, row[2])
            for table in order
            for row in con.execute(f'PRAGMA foreign_key_list("{table}")')
            if row[2] in order
        ]
    finally:
        con.close()
    bad = [(c, p) for c, p in pairs if order.index(c) > order.index(p)]
    assert bad == [], f"prowl_beacons.DELETE_ORDER deletes a parent before its child: {bad}"


def test_side_delete_order_stays_out_of_the_engine_census():
    assert set(cli.DELETE_ORDER) & set(prowl_beacons.DELETE_ORDER) == set()


# --- literal-SQL census ------------------------------------------------------------


def _for_over_delete_order(tree):
    """``id()`` of every node inside a ``for ... in DELETE_ORDER`` loop body."""
    inside = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.For)
            and isinstance(node.iter, ast.Name)
            and node.iter.id == "DELETE_ORDER"
        ):
            for stmt in node.body:
                inside.update(id(n) for n in ast.walk(stmt))
    return inside


def test_every_sql_string_is_a_literal_except_the_delete_order_loop():
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    loop_nodes = _for_over_delete_order(tree)
    calls, dynamic, scripts = 0, [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr not in EXECUTORS:
                continue
            calls += 1
            if node.func.attr == "executescript":
                scripts.append(node.lineno)
            first = node.args[0] if node.args else None
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                dynamic.append(node)
    assert calls > 0, "no execute call found: the census is vacuous"
    assert scripts == [], f"executescript used at lines {scripts}"
    assert len(dynamic) <= 1, f"dynamic SQL at lines {[n.lineno for n in dynamic]}"
    for node in dynamic:
        assert isinstance(node.args[0], ast.JoinedStr), f"line {node.lineno}"
        assert id(node) in loop_nodes, (
            f"the dynamic SQL at line {node.lineno} does not iterate DELETE_ORDER"
        )


# --- manifest_name -----------------------------------------------------------------


def test_manifest_name_copies_the_engine_mapping():
    assert prowl_beacons.manifest_name("x-01_kismet.netxml") == "x-01.kismet.netxml"
    assert prowl_beacons.manifest_name("x-01_log.csv") == "x-01.log.csv"
    assert prowl_beacons.manifest_name("x-01.cap") == "x-01.cap"
    engine_src = (REPO / "engine" / "ingest.py").read_text(encoding="utf-8")
    assert (
        "base.replace('_kismet.netxml','.kismet.netxml').replace('_log.csv','.log.csv')"
        in engine_src
    ), "engine/ingest.py's manifest mapping changed: re-copy it into manifest_name"


def test_prowl_beacons_is_inside_the_codescan_census():
    """Pitfall 7: the AST censuses (blind-except, sinks) must see this module."""
    assert MODULE in codescan.source_files()


# --- parse_session_beacons: helpers -------------------------------------------------

MAC_RE = re.compile(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
SIDE_DATA = ("beacon_file", "tsf_sample", "beacon_ie", "handshake_count")
US = 1_000_000

# Header rows only: the runs are real (a .cap and a .csv each) without any AP row.
CSV_HEADER = (
    "\r\nBSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher,"
    " Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key\r\n"
    "\r\nStation MAC, First time seen, Last time seen, Power, # packets, BSSID,"
    " Probed ESSIDs\r\n"
)
# Management subtype 0 (association request): never walked by the parser. It keeps a
# one-beacon capture above engine.ingest.CAP_STUB_BYTES so the run is not a stub.
FILLER = b"\x00" * 64
LOCAL_FIRST = "Sat Sep 12 08:45:30 2026"
LOCAL_LAST = "Sat Sep 12 08:46:30 2026"
TZ = -240
T0 = prowl_beacons.kismet_local_to_utc(LOCAL_FIRST, TZ)
BASE = 3_600 * US


def parse(db, folder, session_id, **kwargs):
    """``parse_session_beacons`` plus the T-07.1-07 census on every warning it returns."""
    result = prowl_beacons.parse_session_beacons(str(db), str(folder), session_id, **kwargs)
    leaked = [w for w in result["warnings"] if MAC_RE.search(w)]
    assert leaked == [], f"a warning carries a MAC address: {leaked}"
    return result


def session_id_of(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT id FROM session").fetchone()[0]
    finally:
        con.close()


def side_counts(db):
    con = sqlite3.connect(db)
    try:
        return {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in SIDE_DATA}
    finally:
        con.close()


def side_rows(db):
    con = sqlite3.connect(db)
    try:
        return {
            t: sorted(con.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr) for t in SIDE_DATA
        }
    finally:
        con.close()


def engine_rows(db):
    """Every engine table's rows, the table list derived from ``engine/schema.sql``."""
    con = sqlite3.connect(db)
    try:
        return {
            t: sorted(con.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr)
            for t in sorted(cli.expected_table_columns())
        }
    finally:
        con.close()


def query(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def netxml_text(bssid, tsf):
    return (
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n'
        f'<detection-run kismet-version="airodump-ng-1.0" start-time="{LOCAL_FIRST}">\n'
        f'<wireless-network number="1" type="infrastructure" first-time="{LOCAL_FIRST}"'
        f' last-time="{LOCAL_LAST}">\n'
        f"<BSSID>{bssid}</BSSID>\n<bsstimestamp>{tsf}</bsstimestamp>\n"
        "</wireless-network>\n</detection-run>\n"
    )


def build_session(dest, name, runs, netxml=None, netxml_suffix="_kismet.netxml"):
    """A constructed session folder: one .cap + .csv per run, optional run-1 netxml.

    ``runs`` is a list of record lists ``[(t_utc, frame), ...]``, one per run.
    """
    dest = pathlib.Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for i, records in enumerate(runs, 1):
        last_t = records[-1][0] if records else T0
        build_pcap(dest / f"{name}-{i:02d}.cap", [*records, (last_t, FILLER)])
        (dest / f"{name}-{i:02d}.csv").write_text(CSV_HEADER, encoding="utf-8")
    if netxml is not None:
        (dest / f"{name}-01{netxml_suffix}").write_text(netxml, encoding="iso-8859-1")
    return dest


def ingest(tmp_path, folder, name):
    db = pathlib.Path(tmp_path) / f"{name}.db"
    engine.ingest_session(str(db), str(folder), name, TZ)
    return db, session_id_of(db)


def one_beacon_session(tmp_path, name="solo", tsf=BASE, netxml=None, nic=0x40, **kwargs):
    bssid = synthetic_bssid(nic)
    folder = build_session(
        tmp_path / name, name, [[(T0, beacon_frame(bssid, tsf))]], netxml=netxml, **kwargs
    )
    db, sid = ingest(tmp_path, folder, name)
    return db, folder, sid, bssid


# --- ref-drive --------------------------------------------------------------------------


# --- constructed sessions -----------------------------------------------------------


def test_overflow_tsf_is_stored_as_hex_only(tmp_path):
    db, folder, sid, _ = one_beacon_session(tmp_path, tsf=2**63 + 5)
    parse(db, folder, sid)
    rows = query(db, "SELECT tsf_hex, tsf_us, plausibility FROM tsf_sample")
    assert rows == [("8000000000000005", None, "implausible")]


def test_synthetic_folder_statuses_and_warnings(synthetic_stats):
    db, folder = synthetic_stats["db"], synthetic_stats["folder"]
    result = parse(db, folder, session_id_of(db))
    status = dict(query(db, "SELECT filename, status FROM beacon_file"))
    assert status == {
        "synth-01.cap": "truncated",
        "synth-01_kismet.netxml": "truncated",
        "synth-02.cap": "skipped_stub",
    }
    assert query(
        db, "SELECT records_read, bytes_read FROM beacon_file WHERE filename = 'synth-01.cap'"
    ) == [(34, 1500)]
    warnings = result["warnings"]
    assert len(warnings) == 2, warnings
    cap_w = [w for w in warnings if "synth-01.cap" in w]
    assert len(cap_w) == 1 and "34 records" in cap_w[0] and "byte 1500" in cap_w[0]
    assert len([w for w in warnings if "synth-01_kismet.netxml" in w]) == 1
    assert not any("synth-02" in w for w in warnings)
    assert result["counts"] is not None


@pytest.mark.parametrize(("run2_tsf_offset", "verdict"), [(600 * US, "consistent"), (None, "disagree")])
def test_two_runs_store_two_cap_samples(tmp_path, run2_tsf_offset, verdict):
    bssid = synthetic_bssid(0x41)
    run2_tsf = 30 if run2_tsf_offset is None else BASE + run2_tsf_offset
    folder = build_session(
        tmp_path / "duo",
        "duo",
        [[(T0, beacon_frame(bssid, BASE))], [(T0 + 600, beacon_frame(bssid, run2_tsf))]],
    )
    db, sid = ingest(tmp_path, folder, "duo")
    result = parse(db, folder, sid)
    rows = query(db, "SELECT run, t_utc, tsf_hex, plausibility FROM tsf_sample ORDER BY run")
    assert [r[0] for r in rows] == [1, 2]
    assert result["counts"]["multi_sample"] == 1
    samples = [
        prowl_beacons.Sample("cap", run, t, int(h, 16), p, False) for run, t, h, p in rows
    ]
    assert prowl_beacons.linearity_verdict(samples) == verdict


def test_a_malformed_netxml_bssid_does_not_abort_the_session_parse(tmp_path):
    """WR-01: one bad <BSSID> used to raise in _nic24 and discard EVERY reading."""
    good = synthetic_bssid(0x40)
    text = netxml_text(good, BASE + 30 * US)
    bad_net = netxml_text(good[:5], BASE).split("<wireless-network", 1)[1]
    bad_net = "<wireless-network" + bad_net.rsplit("</detection-run>", 1)[0]
    text = text.replace("</detection-run>", bad_net + "</detection-run>")
    assert text.count("<wireless-network") == 2
    db, folder, sid, _ = one_beacon_session(tmp_path, netxml=text)
    result = parse(db, folder, sid)
    assert result["counts"] is not None, result["warnings"]
    assert result["counts"]["parsed"] == 1
    rows = query(db, "SELECT source, bssid FROM tsf_sample ORDER BY source")
    assert rows == [("cap", good), ("netxml", good)]
    assert any("1 netxml network" in w and "BSSID" in w for w in result["warnings"]), (
        result["warnings"]
    )


def test_dot_variant_netxml_is_read(tmp_path):
    bssid = synthetic_bssid(0x42)
    db, folder, sid, _ = one_beacon_session(
        tmp_path,
        name="dot",
        nic=0x42,
        netxml=netxml_text(bssid, BASE + 60 * US),
        netxml_suffix=".kismet.netxml",
    )
    kinds = query(db, "SELECT kind FROM source_file WHERE filename = 'dot-01.kismet.netxml'")
    assert kinds == [("other",)], "the dot variant is not catalogued as 'other': vacuous"
    result = parse(db, folder, sid)
    assert query(
        db, "SELECT status, kind FROM beacon_file WHERE filename = 'dot-01.kismet.netxml'"
    ) == [("complete", "netxml")]
    nx_rows = query(db, "SELECT same_as_cap FROM tsf_sample WHERE source = 'netxml'")
    assert nx_rows == [(0,)]
    assert result["counts"]["multi_sample"] == 1


def test_missing_file_is_a_status_not_an_exception(tmp_path):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    (folder / "solo-01.cap").unlink()
    result = parse(db, folder, sid)
    assert query(db, "SELECT status FROM beacon_file WHERE filename = 'solo-01.cap'") == [
        ("missing",)
    ]
    assert result["counts"] is None
    assert any("solo-01.cap" in w for w in result["warnings"])


@pytest.mark.parametrize("absolute", [False, True])
def test_a_non_basename_filename_is_refused_and_never_opened(tmp_path, absolute):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    decoy = tmp_path / "x-01.cap"
    shutil.copy2(folder / "solo-01.cap", decoy)
    bad = str(decoy) if absolute else "../x-01.cap"
    assert (folder / bad).resolve() == decoy.resolve(), "the decoy is not where the path points"
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE source_file SET filename = ? WHERE kind = 'cap'", (bad,))
    con.close()
    result = parse(db, folder, sid)
    assert query(db, "SELECT status FROM beacon_file WHERE filename = ?", (bad,)) == [
        ("refused_path",)
    ]
    assert query(db, "SELECT count(*) FROM tsf_sample")[0][0] == 0, "the decoy was opened"
    assert any(bad in w for w in result["warnings"])


class _FailingTsfInsert:
    """A connection proxy whose INSERT into tsf_sample raises OperationalError."""

    SECRET = "injected-detail-that-must-not-surface"

    def __init__(self, con):
        self._con = con

    def __getattr__(self, name):
        return getattr(self._con, name)

    def __enter__(self):
        self._con.__enter__()
        return self

    def __exit__(self, *exc):
        return self._con.__exit__(*exc)

    def _check(self, sql):
        if sql.lstrip().upper().startswith("INSERT INTO TSF_SAMPLE"):
            raise sqlite3.OperationalError(self.SECRET)

    def execute(self, sql, *args):
        self._check(sql)
        return self._con.execute(sql, *args)

    def executemany(self, sql, *args):
        self._check(sql)
        return self._con.executemany(sql, *args)


def _inject_write_failure(monkeypatch):
    real = sqlite3.connect
    monkeypatch.setattr(
        prowl_beacons.sqlite3, "connect", lambda *a, **k: _FailingTsfInsert(real(*a, **k))
    )


def _assert_write_failure_result(result):
    assert result["counts"] is None
    failure = [w for w in result["warnings"] if "OperationalError" in w]
    assert len(failure) == 1, result["warnings"]
    assert _FailingTsfInsert.SECRET not in failure[0]


def test_write_failure_on_a_fresh_session_leaves_no_side_rows(tmp_path, monkeypatch):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    before = engine_rows(db)
    _inject_write_failure(monkeypatch)
    result = parse(db, folder, sid)
    monkeypatch.undo()
    _assert_write_failure_result(result)
    assert side_counts(db) == dict.fromkeys(SIDE_DATA, 0)
    assert engine_rows(db) == before


def test_write_failure_rolls_back_the_delete_too(tmp_path, monkeypatch):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    parse(db, folder, sid)
    rows_before = side_rows(db)
    assert rows_before["tsf_sample"], "no prior rows: the rollback check would be vacuous"
    before = engine_rows(db)
    _inject_write_failure(monkeypatch)
    result = parse(db, folder, sid)
    monkeypatch.undo()
    _assert_write_failure_result(result)
    assert side_rows(db) == rows_before
    assert engine_rows(db) == before


@pytest.mark.parametrize("reason", ["mismatch", "unanchored"])
def test_anchor_failure_raises_before_any_write(tmp_path, reason):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    parse(db, folder, sid)
    rows_before = side_rows(db)
    (folder / "solo-01.cap").write_bytes((folder / "solo-01.cap").read_bytes() + FILLER)
    expected = {"solo-01.cap": "0" * 64} if reason == "mismatch" else {}
    with pytest.raises(prowl_beacons.BeaconAnchorError) as info:
        prowl_beacons.parse_session_beacons(str(db), str(folder), sid, expected_sha256=expected)
    assert info.value.filename == "solo-01.cap"
    assert info.value.reason == reason
    assert side_rows(db) == rows_before


def test_matching_anchor_parses(tmp_path):
    db, folder, sid, _ = one_beacon_session(tmp_path)
    expected = {"solo-01.cap": sha256(folder / "solo-01.cap")}
    result = parse(db, folder, sid, expected_sha256=expected)
    assert result["counts"]["parsed"] == 1


def _two_run_session(tmp_path, name="two"):
    """Two runs of one AP, 600 s apart, plus a run-1 netxml; ingested, not yet parsed."""
    bssid = synthetic_bssid(0x41)
    folder = build_session(
        tmp_path / name,
        name,
        [
            [(T0, beacon_frame(bssid, BASE))],
            [(T0 + 600, beacon_frame(bssid, BASE + 600 * US))],
        ],
        netxml=netxml_text(bssid, BASE + 60 * US),
    )
    db, sid = ingest(tmp_path, folder, name)
    return db, folder, sid


@pytest.mark.parametrize("absent", ["two-02.cap", "two-01_kismet.netxml"])
def test_backfill_refuses_to_discard_a_parsed_file_absent_from_the_folder(tmp_path, absent):
    """CR-03: a partial folder must not wipe a parsed file's rows and stored anchor."""
    db, folder, sid = _two_run_session(tmp_path)
    parse(db, folder, sid)
    before = side_rows(db)
    stored = dict(query(db, "SELECT filename, sha256 FROM beacon_file"))
    assert stored[absent] is not None, "no stored anchor: the check would be vacuous"
    present = sorted(n for n in stored if n != absent)
    expected = {n: sha256(folder / n) for n in present}
    (folder / absent).unlink()
    with pytest.raises(prowl_beacons.BeaconAnchorError) as info:
        prowl_beacons.parse_session_beacons(str(db), str(folder), sid, expected_sha256=expected)
    assert info.value.filename == absent
    assert info.value.reason == "would_discard"
    assert str(info.value).endswith("; nothing was written")
    assert side_rows(db) == before
    assert dict(query(db, "SELECT filename, sha256 FROM beacon_file")) == stored


def test_backfill_may_skip_an_absent_file_that_was_never_parsed(tmp_path):
    """CR-03's refusal is about discarding rows; nothing stored means nothing to lose."""
    db, folder, sid = _two_run_session(tmp_path)
    (folder / "two-01_kismet.netxml").unlink()
    expected = {n: sha256(folder / n) for n in ("two-01.cap", "two-02.cap")}
    result = parse(db, folder, sid, expected_sha256=expected)
    assert result["counts"]["parsed"] == 1
    status = dict(query(db, "SELECT filename, status FROM beacon_file"))
    assert status["two-01_kismet.netxml"] == "missing"


def test_backfill_with_no_parseable_cap_leaves_stored_rows_untouched(tmp_path):
    """CR-03 secondary: a backfill whose caps all fail to parse writes nothing at all."""
    db, folder, sid, _ = one_beacon_session(tmp_path)
    build_pcap(folder / "solo-01.cap", [(T0, FILLER), (T0, FILLER)], linktype=1)
    parse(db, folder, sid)
    status = query(db, "SELECT status FROM beacon_file WHERE filename = 'solo-01.cap'")
    assert status and status[0][0] not in prowl_beacons.PARSED_CAP_STATUSES, status
    # A marker the replace would overwrite: proves whether _store ran again.
    con = sqlite3.connect(db)
    try:
        con.execute("UPDATE beacon_file SET records_read = 4242 WHERE session_id = ?", (sid,))
        con.commit()
    finally:
        con.close()
    before = side_rows(db)
    expected = {"solo-01.cap": sha256(folder / "solo-01.cap")}
    result = parse(db, folder, sid, expected_sha256=expected)
    assert result["counts"] is None
    assert any("left as they were" in w for w in result["warnings"]), result["warnings"]
    assert side_rows(db) == before


def test_the_module_never_globs():
    names = codescan.called_names(MODULE)
    assert "scan_cap" in names, "called_names found no scan_cap call: the census is vacuous"
    forbidden = {"glob", "iglob", "listdir", "scandir", "walk", "rglob"}
    hits = sorted(n for n in names if n.split(".")[-1] in forbidden)
    assert hits == [], f"prowl_beacons.py enumerates a directory: {hits}"
