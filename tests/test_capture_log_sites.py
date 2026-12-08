"""The server-log half of ESS-04: capture text is escaped at every logging site.

D-372 and D-373. Under ``prowl serve`` a ``_LOG`` record reaches stderr through
``logging.lastResort`` with no escaping, so a session name, upload basename or
catalogued filename carrying LF, ESC or a bidi override could forge a second log line
or drive the terminal. Every capture-derived argument therefore passes through
``backend.capture_text.escape_capture``. Python ``repr`` / ``%r`` is not an
acceptable substitute at a log site (D-372): it leaves some format characters live.

**Escape once, at the source (research Pitfall 8).** A message that later reaches the
API ``warnings``, the server log and the CLI is escaped where it is BUILT
(``cli.tz_fallback_notice``, the ``prowl_beacons`` warnings), so the three sinks show
the same text and nothing is double-escaped. The log call that receives such a
pre-escaped message is listed in ``LOG_ARGS_EXPECTED`` with that reason.

The census walks every ``_LOG`` / ``logging`` call in ``backend/*.py``, ``cli.py``,
``prowl_guards.py`` and ``prowl_beacons.py`` (``engine/`` is frozen and excluded).
CLI ``print`` sites and the human-report builders join this module in plan 14-06,
and the uvicorn access-log filter is tested at the bottom.

No hostile character is typed in this file: each is built with ``chr()``.
"""

import ast
import logging
import os
import pathlib

import codescan
import pytest
from conftest import build_capture_root
from test_backend_staging import NAME as STAGING_NAME
from test_backend_staging import _Part

import cli
from backend import staging
from backend.capture_text import escape_capture

BS = chr(92)
ESC = chr(0x1B)
RLO = chr(0x202E)
LF = chr(10)

LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
SCOPE_ROOT_FILES = {"cli.py", "prowl_guards.py", "prowl_beacons.py", "prowl_collectors.py"}

#: (file, enclosing function, unparsed expression) -> why it is not capture text.
LOG_ARGS_EXPECTED = {
    ("backend/ingest_service.py", "_release_engine_connection", "closed"): (
        "an int count of released connections"
    ),
    ("backend/ingest_service.py", "ingest_confined_folder", "notice"): (
        "the tz notice, escaped once at its source, cli.tz_fallback_notice (Pitfall 8)"
    ),
    (
        "backend/ingest_service.py",
        "ingest_confined_folder",
        "'wrote nothing' if ingest_stats is None else 'returned'",
    ): "a literal choice between two fixed words",
    (
        "backend/ingest_service.py",
        "ingest_confined_folder",
        (
            "'did not run' if interp_stats is None else "
            "\"DID run and may have changed other sessions' positions (D-28)\""
        ),
    ): "a literal choice between two fixed phrases",
    ("cli.py", "_await_ready", "port"): (
        "an int 1024..65535 from launch_port or the validated state file"
    ),
    ("cli.py", "cmd_launch", "port"): (
        "an int 1024..65535 from launch_port or the validated state file"
    ),
    ("backend/crosscheck.py", "write_session_crosscheck", "kind"): (
        "an exception class name, type(e).__name__; never a message, MAC or coordinate"
    ),
    ("backend/staging.py", "teardown", "_named_path(str(staging_dir))"): (
        "a server-chosen path: capture_root / .staging / uuid4 hex, never an upload name"
    ),
}


def _scope_files():
    root = codescan.REPO
    out = []
    for path in codescan.source_files():
        rel = path.relative_to(root).as_posix()
        if rel in SCOPE_ROOT_FILES or (rel.startswith("backend/") and rel.endswith(".py")):
            out.append((rel, path))
    return out


def _logger_names(tree):
    names = {"_LOG", "logging"}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and ast.unparse(node.value.func) == "logging.getLogger"
        ):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def _log_calls(source, filename="<planted>"):
    """Yield ``(enclosing function, ast.Call)`` for every logging call in ``source``."""
    tree = ast.parse(source, filename=filename)
    names = _logger_names(tree)
    found = []

    def visit(node, func):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else func
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr in LOG_METHODS
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id in names
            ):
                found.append((func, child))
            visit(child, inner)

    visit(tree, "<module>")
    return found


def _checked_args(call):
    """The argument expressions that carry values into the message."""
    args = list(call.args)
    if not args:
        return []
    first, rest = args[0], args[1:]
    checked = list(rest)
    if isinstance(first, ast.JoinedStr):
        checked += [v.value for v in first.values if isinstance(v, ast.FormattedValue)]
    elif not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
        checked.append(first)
    return checked


def _format_text(call):
    if not call.args:
        return ""
    first = call.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    if isinstance(first, ast.JoinedStr):
        return "".join(
            v.value for v in first.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
    return ""


def _classified(rel, func, expr_node):
    text = ast.unparse(expr_node)
    if isinstance(expr_node, ast.Call):
        callee = ast.unparse(expr_node.func)
        if callee in ("escape_capture", "len"):
            return True
        # sep.join(escape_capture(x) for x in xs): every element is escaped.
        if callee.endswith(".join") and len(expr_node.args) == 1:
            gen = expr_node.args[0]
            if isinstance(gen, (ast.GeneratorExp, ast.ListComp)):
                elt = gen.elt
                if isinstance(elt, ast.Call) and ast.unparse(elt.func) == "escape_capture":
                    return True
    return (rel, func, text) in LOG_ARGS_EXPECTED


def _offenders(source, rel):
    bad = []
    for func, call in _log_calls(source, rel):
        for arg in _checked_args(call):
            if not _classified(rel, func, arg):
                bad.append((rel, func, ast.unparse(arg)))
    return bad


def test_every_log_argument_is_classified():
    files = _scope_files()
    assert files
    offenders = []
    for rel, path in files:
        offenders += _offenders(path.read_text(encoding="utf-8"), rel)
    assert offenders == [], (
        f"a logging call carries an argument that is neither escape_capture(...), len(...)"
        f" nor listed in LOG_ARGS_EXPECTED: {offenders} (D-372, D-373)"
    )


def test_no_repr_conversion_in_log_formats():
    bad = []
    for rel, path in _scope_files():
        for func, call in _log_calls(path.read_text(encoding="utf-8"), rel):
            text = _format_text(call)
            if "%r" in text:
                bad.append((rel, func))
    assert bad == [], f"a log format string uses %r for capture text: {bad} (D-372)"


def test_log_census_finds_planted_raw_sites():
    planted = (
        "import logging\n"
        "_LOG = logging.getLogger(__name__)\n"
        "def f(name, session_key):\n"
        "    _LOG.warning('%s', name)\n"
        "    _LOG.error('x %r', session_key)\n"
    )
    found = _offenders(planted, "planted.py")
    assert ("planted.py", "f", "name") in found
    assert ("planted.py", "f", "session_key") in found
    calls = _log_calls(planted)
    assert any("%r" in _format_text(c) for _, c in calls)


def test_log_census_is_not_vacuous():
    files = _scope_files()
    assert len(files) >= 3
    total = 0
    for rel, path in files:
        total += len(_log_calls(path.read_text(encoding="utf-8"), rel))
    assert total >= 5, f"only {total} log calls found: the census may be reading nothing"


def test_log_expected_table_is_not_stale():
    seen = set()
    for rel, path in _scope_files():
        for func, call in _log_calls(path.read_text(encoding="utf-8"), rel):
            for arg in _checked_args(call):
                seen.add((rel, func, ast.unparse(arg)))
    stale = sorted(set(LOG_ARGS_EXPECTED) - seen)
    assert stale == [], f"LOG_ARGS_EXPECTED entries no longer match any site: {stale}"


# --- behaviour --------------------------------------------------------------------


def _no_unsafe(text):
    import unicodedata

    return [c for c in text if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Cs")]


HOSTILE = "n" + ESC + "c" + LF + "x" + RLO


def test_tz_fallback_notice_escapes_the_name():
    out = cli.tz_fallback_notice(HOSTILE, "reason")
    assert _no_unsafe(out) == []
    assert escape_capture(HOSTILE) in out
    assert BS + "x1b" in out and BS + "x0a" in out


def test_tz_fallback_notice_is_unchanged_for_a_benign_name():
    out = cli.tz_fallback_notice("plain-name", "why")
    assert out.startswith("could not read the capture's UTC offset from plain-name's .meta (why);")


def test_staging_discard_log_is_escaped(tmp_path, monkeypatch, caplog):
    root = build_capture_root(tmp_path)
    hostile_base = "a" + ESC + "b" + RLO + "c.cap"

    def fake_stage_upload(uploads, name, capture_root):
        d = pathlib.Path(capture_root) / staging.STAGING_DIRNAME / "hostile"
        d.mkdir(parents=True)
        (d / hostile_base).write_bytes(b"x")
        return str(d)

    monkeypatch.setattr(staging, "stage_upload", fake_stage_upload)

    def consume(_dir):
        raise ValueError("ingest failed")

    with caplog.at_level(logging.WARNING, logger=staging.__name__), pytest.raises(ValueError):
        staging.stage_and_consume([_Part("x-01.cap", b"x")], STAGING_NAME, root, consume)
    records = [r for r in caplog.records if r.name == staging.__name__]
    assert len(records) == 1
    msg = records[0].getMessage()
    assert _no_unsafe(msg) == []
    assert BS + "x1b" in msg and BS + "u202e" in msg
    assert os.path.exists(root)


def test_ingest_incomplete_error_path_is_covered_structurally():
    """No harness reaches ``completed = False`` with a hostile name: the name passes
    ``validate_session_name`` first. The site is covered by the census instead: its
    ``name`` and ``_named_path(folder)`` arguments must be wrapped in escape_capture."""
    path = codescan.REPO / "backend" / "ingest_service.py"
    src = path.read_text(encoding="utf-8")
    wrapped = 0
    for func, call in _log_calls(src, "backend/ingest_service.py"):
        if "did not complete" in _format_text(call):
            exprs = [ast.unparse(a) for a in _checked_args(call)]
            assert "escape_capture(name)" in exprs
            assert "escape_capture(_named_path(folder))" in exprs
            wrapped += 1
    assert wrapped == 1


def test_beacon_warning_escapes_a_hostile_catalogued_filename():
    import prowl_beacons

    hostile = "a" + ESC + "b" + LF + "c"
    out = prowl_beacons._CAP_WARNINGS["unreadable"].format(fn=escape_capture(hostile))
    assert _no_unsafe(out) == []
    # the producer sites wrap the filename: every .format(fn=...) passes escape_capture
    tree = ast.parse((codescan.REPO / "prowl_beacons.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            for kw in node.keywords:
                if kw.arg == "fn":
                    assert ast.unparse(kw.value).startswith("escape_capture(")


# --- plan 14-06: CLI print sites and human-report builders ---------------------------

#: (file, enclosing function, unparsed expression) -> why a ``!r`` conversion of it is
#: acceptable. This is the explicit NON-capture allowlist (D-372): no session name,
#: session key, ESSID, capture filename or capture folder path may ever be listed.
#: Plan 14-16 filled it for the exception-message census; backend rows are pre-listed
#: as ALLOW so the backend census names only ESCAPE sites (each confirmed by reading).
def _rows(rel, reason, items):
    return {(rel, func, op): reason for func, ops in items.items() for op in ops}


REPR_OPERANDS_ALLOWED: dict = {
    **_rows("cli.py", "operator-typed numeric argument, argparse", {
        "positive_float": ["s"], "straightness": ["s"]}),
    **_rows("cli.py", "SQLite table names from the DB catalogue", {
        "check_schema_version": ["table"]}),
    **_rows("cli.py", "database / snapshot path; OSError over those paths", {
        "restore_database": ["os.path.realpath(backup_path)", "os.path.realpath(db_path)"],
        "backup_database": ["os.path.realpath(db_path)"]}),
    **_rows("cli.py", "the database path the operator typed", {
        "session_position_counts": ["os.path.realpath(db)"],
        "cmd_ingest": ["os.path.realpath(db)"]}),
    **_rows("backend/config.py", "operator-configured capture root", {
        "confine_to_capture_root": ["str(real_root)", "str(real_root / STAGING_DIRNAME)"]}),
    **_rows("backend/db.py", "server-enumerated values; OUI vendor data is exempt per D-370", {
        "set_wal": ["persisted", "db_path"]}),
    **_rows("backend/geo.py", "server-enumerated values; OUI vendor data is exempt per D-370", {
        "unknown": ["cause"]}),
    **_rows("backend/limits.py", "server-enumerated values; OUI vendor data is exempt per D-370", {
        "__init__": ["path"]}),
    **_rows("backend/posture.py", "server-enumerated values; OUI vendor data is exempt per D-370", {
        "state_card": ["kind", "verdict.get('cause')"]}),
    **_rows("backend/schemas.py", "server-enumerated values; OUI vendor data is exempt per D-370", {
        "_tier_is_a_cli_exit_tier": ["value"],
        "_interpolation_agrees_with_db_totals": ["mine", "theirs"],
        "_check_bucket": ["value"], "_kind_is_an_akm_kind": ["value"],
        "_source_is_a_pqc_source": ["value"], "_kind_is_a_geo_kind": ["value"],
        "_cause_is_a_geo_cause": ["value"], "_state_is_an_uptime_state": ["value"],
        "_outside_iff_uncoded": ["self.code", "self.name"],
        "_kind_is_a_track_kind": ["value"], "_check_parse_state": ["value"],
        "_key_is_a_state_row_key": ["value"]}),
}

#: print / builder operands that are not capture text, with the reason.
PRINT_ARGS_EXPECTED = {
    ("cli.py", "cmd_ingest", "existing_id"): "an int database row id",
    ("cli.py", "cmd_ingest", "os.path.realpath(db)"): "the database path the operator typed",
    ("cli.py", "cmd_ingest", "backup_path"): (
        "server-derived from the database path by backup_database, never capture text"
    ),
    ("cli.py", "cmd_ingest", "limits.SNAPSHOTS_KEPT"): "a server-enumerated int constant (D-408)",
    ("cli.py", "cmd_ingest", "escape_capture(str(e))"): (
        "OSError text from pruning snapshots, escaped at the print site (T-17-14)"
    ),
    ("cli.py", "cmd_ingest", "prior_track_sessions"): "an int count",
    ("cli.py", "cmd_ingest", "w"): (
        "an ingest warning: fixed text, counts, or tz_fallback_notice / beacon warnings /"
        " kismet_capture_warnings text whose type label is escaped at its source (D-567;"
        " plan 14-05, Pitfall 8)"
    ),
    ("cli.py", "cmd_backfill_beacons", "w"): (
        "a prowl_beacons warning, escaped at its source (plan 14-05, Pitfall 8)"
    ),
    ("cli.py", "cmd_backfill_beacons", "'\\n'.join(out)"): (
        "lines built from the censused backfill f-strings"
    ),
    ("cli.py", "cmd_backfill_beacons", "_ANCHOR_LABELS[a]"): (
        "a fixed label table keyed by the anchor kind"
    ),
    ("cli.py", "main", "e"): (
        "a GuardError / CliError / BeaconAnchorError message, or sqlite error text (column"
        " and constraint names, never row values); every interpolated operand in a raised"
        " message is escape_capture(...), an int, or a listed non-capture operand, enforced"
        " by the raised-message census (test_no_raw_capture_operands_in_raised_messages and"
        " test_no_repr_of_capture_operands, plans 14-16 and 14-17)"
    ),
    ("cli.py", "present_operator_error", "e"): (
        "a GuardError / CliError / BeaconAnchorError message, with the same raised-message"
        " census guarantee as main's e (plans 14-16 and 14-17)"
    ),
    ("cli.py", "cmd_restore", "real"): "the database realpath the operator typed",
    ("cli.py", "cmd_restore", "limits.SNAPSHOTS_KEPT"): "a server-enumerated int constant (D-408)",
    ("cli.py", "cmd_restore", "base"): (
        "a snapshot basename, matched by the anchored snapshot pattern (no free text)"
    ),
    ("cli.py", "cmd_restore", "os.path.basename(chosen)"): (
        "a snapshot basename that matched the anchored snapshot pattern"
    ),
    ("cli.py", "cmd_restore", "when"): "a UTC stamp parsed from the snapshot name",
    ("cli.py", "cmd_restore", "line"): (
        "built by _snapshot_sessions: an int id, the display name and the session key,"
        " both through escape_capture (T-17-34)"
    ),
    ("cli.py", "cmd_restore", "pre"): "server-derived snapshot path from backup_database",
    ("cli.py", "cmd_doctor", "db"): "the database realpath the operator typed",
    ("cli.py", "cmd_doctor", "line"): (
        "built from an int id plus the name, label, session key and file list, each through"
        " escape_capture (T-22-17)"
    ),
    ("cli.py", "format_report", "eng"): "a literal ' (engine rows)' or empty string",
    ("cli.py", "format_report", "n"): "an int count of null-BSSID pseudo-APs",
    ("cli.py", "format_report", "m"): "an int count of kept stations",
    # Phase 23 (D-556/D-560): format_kismet_lines operands.
    ("cli.py", "format_kismet_lines", "block['db_version']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['devices']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['aps']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['located_aps']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['clients']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['located_clients']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "r['devices']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['not_ingested']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "r['packets']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['packets_no_device']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['macs_no_device']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['packets_zero_mac']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['packets_no_position']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['sightings']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['packets_not_ingested']"): (
        "an int count from KismetBlock / KismetTypeRow (D-556/D-560)"
    ),
    ("cli.py", "format_kismet_lines", "block['kismet_version']"): (
        "escaped once at its source in cli.kismet_report_block (KIS-10)"
    ),
    ("cli.py", "format_kismet_lines", "_short_type(r['kismet_type'])"): (
        "escaped once at its source in cli.kismet_report_block (KIS-10); _short_type only"
        " strips the fixed 'Wi-Fi ' prefix after escaping"
    ),
    ("cli.py", "format_kismet_lines", "r['reason']"): (
        "a fixed reason string from engine.kismet's type table, never capture text"
    ),
    ("cli.py", "format_kismet_lines", "', '.join(parts) or 'none'"): (
        "a join of the censused per-type fragments built just above, or the fixed"
        " word 'none' when there is no remainder (IN-06)"
    ),
    ("cli.py", "format_report", "native"): (
        "an int count of pos_source = 'native' sightings from session_position_counts (WR-05)"
    ),
    ("cli.py", "format_report", "session.get('pct_native', 0.0)"): (
        "a float percentage from session_position_counts (WR-05)"
    ),
    ("cli.py", "format_kismet_lines", "', '.join(pparts)"): (
        "a join of the censused per-type packet fragments built just above"
    ),
}

#: report dicts whose members are counts, ratios or local vendor names, never capture text.
COUNT_DICTS = {"session", "db_totals", "thresholds", "served", "beacons"}
PRINT_SCOPE_FILES = SCOPE_ROOT_FILES
BUILDER_FUNCS = {"format_report", "format_beacon_line", "format_kismet_lines"}
ALL_FSTRING_FUNCS = {"cmd_backfill_beacons"}


def _print_classified(rel, func, node, allowed_repr, conversion):
    text = ast.unparse(node)
    if conversion == 114:  # the !r conversion
        return (rel, func, text) in allowed_repr
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.IfExp) and isinstance(node.body, ast.Constant) and isinstance(node.orelse, ast.Constant):
        return True
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id in COUNT_DICTS:
        return True
    if isinstance(node, ast.Call):
        callee = ast.unparse(node.func)
        if callee in ("escape_capture", "len", "format_report", "json.dumps"):
            return True
        if callee.endswith(".join") and len(node.args) == 1:
            gen = node.args[0]
            if isinstance(gen, (ast.GeneratorExp, ast.ListComp)):
                elt = gen.elt
                if isinstance(elt, ast.Call) and ast.unparse(elt.func) == "escape_capture":
                    return True
    return (rel, func, text) in PRINT_ARGS_EXPECTED


def _print_sites(source, rel):
    """Yield ``(func, node, conversion)`` for every value a print or builder emits."""
    tree = ast.parse(source, filename=rel)
    found = []

    def fvalues(js):
        return [(v.value, v.conversion) for v in js.values if isinstance(v, ast.FormattedValue)]

    def visit(node, func, mode):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else func
            m = mode
            if isinstance(child, ast.Raise):
                m = "raise"  # raised messages are the 14-16 / 14-17 census
            is_print = (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == "print"
            )
            if is_print:
                for a in child.args:
                    if isinstance(a, ast.JoinedStr):
                        found.extend((inner, v, c) for v, c in fvalues(a))
                    elif not (isinstance(a, ast.Constant) and isinstance(a.value, str)):
                        found.append((inner, a, -1))
                # nested f-strings inside print args are already taken; do not revisit
                for kw in child.keywords:
                    visit(kw, inner, "print")
                continue
            if (
                isinstance(child, ast.JoinedStr)
                and m != "raise"
                and (inner in BUILDER_FUNCS or inner in ALL_FSTRING_FUNCS)
            ):
                found.extend((inner, v, c) for v, c in fvalues(child))
            visit(child, inner, m)

    visit(tree, "<module>", "")
    return found


def _print_offenders(source, rel, allowed_repr=None):
    allowed_repr = REPR_OPERANDS_ALLOWED if allowed_repr is None else allowed_repr
    bad = []
    for func, node, conv in _print_sites(source, rel):
        if not _print_classified(rel, func, node, allowed_repr, conv):
            bad.append((rel, func, ast.unparse(node)))
    return bad


def test_every_print_argument_is_classified():
    offenders = []
    for rel, path in _scope_files():
        offenders += _print_offenders(path.read_text(encoding="utf-8"), rel)
    assert offenders == [], (
        f"a print argument or report-builder f-string carries an operand that is not"
        f" escape_capture(...), a count, a !r of an allowlisted non-capture operand, or"
        f" listed in PRINT_ARGS_EXPECTED: {offenders} (D-372, D-373)"
    )


_FORBIDDEN_SUBSTRINGS = (
    "session_key", "existing_key", "derived_key", "essid", "ssid", "folder", "filename",
)
_FORBIDDEN_EQUAL = ("name", "rk", "base")


def _capture_named_violations(allowed):
    """Allowlist keys whose operand looks like capture text, minus NOT_CAPTURE_EXEMPT."""
    bad = []
    for key, reason in allowed.items():
        assert reason.strip(), f"allowlist entry without a reason: {key}"
        if key in NOT_CAPTURE_EXEMPT:
            continue
        text = key[2]
        low = text.lower()
        if text in _FORBIDDEN_EQUAL or any(f in low for f in _FORBIDDEN_SUBSTRINGS):
            bad.append(key)
    return bad


def test_repr_allowlist_is_not_capture():
    assert _capture_named_violations(REPR_OPERANDS_ALLOWED) == [], (
        "REPR_OPERANDS_ALLOWED lists a capture operand (a session name may never be"
        " allowlisted for !r)"
    )


def test_print_census_finds_planted_raw_sites():
    planted = (
        "import os, sys\n"
        "def cmd_backfill_beacons(session_key, existing_key, f, db):\n"
        "    print(f'SESSION {session_key}')\n"
        "    x = f' anchor: {f}'\n"
        "    print(f'replacing session {existing_key!r}')\n"
        "    print(f'{os.path.realpath(db)!r}')\n"
    )
    found = _print_offenders(planted, "planted.py")
    assert ("planted.py", "cmd_backfill_beacons", "session_key") in found
    assert ("planted.py", "cmd_backfill_beacons", "f") in found
    assert ("planted.py", "cmd_backfill_beacons", "existing_key") in found
    assert len(found) == 4  # the unlisted realpath !r is an offender too
    allowed = {("planted.py", "cmd_backfill_beacons", "os.path.realpath(db)"): "operator-typed db path"}
    found = _print_offenders(planted, "planted.py", allowed)
    assert ("planted.py", "cmd_backfill_beacons", "os.path.realpath(db)") not in found
    assert len(found) == 3


def test_print_census_sees_format_kismet_lines():
    """Positive control (T-23-22b): a raw operand in format_kismet_lines is reported."""
    planted = "def format_kismet_lines(block):\n    return f'{block_label}'\n"
    found = _print_offenders(planted, "planted.py")
    assert ("planted.py", "format_kismet_lines", "block_label") in found


def test_print_census_is_not_vacuous():
    total = 0
    for rel, path in _scope_files():
        src = path.read_text(encoding="utf-8")
        total += len(_print_sites(src, rel))
    assert total >= 15, f"only {total} print/builder operands found"
    prints = sum(
        1
        for rel, path in _scope_files()
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
    )
    assert prints >= 10, f"only {prints} print calls found"


def test_print_expected_table_is_not_stale():
    seen = set()
    for rel, path in _scope_files():
        for func, node, _c in _print_sites(path.read_text(encoding="utf-8"), rel):
            seen.add((rel, func, ast.unparse(node)))
    stale = sorted(set(PRINT_ARGS_EXPECTED) - seen)
    assert stale == [], f"PRINT_ARGS_EXPECTED entries no longer match any site: {stale}"


def test_cli_never_disables_ensure_ascii():
    assert "ensure_ascii=False" not in codescan.code_only(codescan.REPO / "cli.py")


def test_format_report_escapes_a_hostile_session_key():
    import test_beacon_hook_cli as hook

    args = list(hook._report_args())
    args[0] = "k" + ESC + "c" + RLO
    out = cli.format_report(*args)
    assert _no_unsafe(out.replace(LF, "")) == []
    assert BS + "x1bc" + BS + "u202e" in out


def test_format_report_is_unchanged_for_a_benign_key():
    import test_beacon_hook_cli as hook

    out = cli.format_report(*hook._report_args())
    assert out.splitlines()[0] == "SESSION k"


# --- plan 14-06: uvicorn access-log escape filter -------------------------------------


@pytest.fixture
def clean_access_logger():
    logger = logging.getLogger("uvicorn.access")
    before = list(logger.filters)
    yield logger
    logger.filters[:] = before


def _run_filters(logger, record):
    for f in logger.filters:
        f.filter(record)
    return record


def test_access_filter_escapes_string_args(clean_access_logger):
    cli.install_access_log_escape()
    path = "/query?q=a" + ESC + "b" + LF + "c"
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", path, "1.1", 200), None,
    )
    _run_filters(clean_access_logger, record)
    assert BS + "x1b" in record.args[2] and BS + "x0a" in record.args[2]
    assert _no_unsafe(record.args[2]) == []
    assert record.args[4] == 200
    assert _no_unsafe(record.getMessage()) == []


def test_install_is_idempotent(clean_access_logger):
    cli.install_access_log_escape()
    cli.install_access_log_escape()
    n = [f for f in clean_access_logger.filters if isinstance(f, cli._AccessLogEscape)]
    assert len(n) == 1


def test_cmd_serve_installs_the_filter_after_config():
    order = codescan.call_order(codescan.REPO / "cli.py", "cmd_serve")
    cfg = order.index("uvicorn.Config")
    inst = order.index("install_access_log_escape")
    run = order.index("server.run")
    assert cfg < inst < run


def test_cmd_serve_keeps_the_access_log_on():
    tree = ast.parse((codescan.REPO / "cli.py").read_text(encoding="utf-8"))
    levels = [
        kw.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and ast.unparse(n.func) == "uvicorn.Config"
        for kw in n.keywords
        if kw.arg == "log_level" and isinstance(kw.value, ast.Constant)
    ]
    assert levels == ["info"]


# --- plan 14-16: raised-message censuses (D-372, one shared vocabulary) ---------------
#
# Research Open Question 3 is RESOLVED: nothing is "pre-escaped by repr". Every operand a
# raised message interpolates -- raw ``{x}``, ``{x!r}``, a ``.format`` argument, a ``%``
# right operand, a ``+`` concatenation operand or a ``<str>.join(...)`` argument -- is
# ``escape_capture(...)``, int-producing, or listed below with a reason. A capture
# operand is never allowlisted. ``prowl: {e}`` is safe only because this census holds.

#: (file, enclosing function, unparsed operand) -> why it is not capture text. Every
#: ``!r`` row above is also a message operand, so it is inherited here.
_ENUM = "server-enumerated values; OUI vendor data is exempt per D-370"
MESSAGE_OPERANDS_ALLOWED: dict = {
    **REPR_OPERANDS_ALLOWED,
    **_rows("cli.py", "database path / schema version", {
        "check_schema_version": ["os.path.realpath(db_path)", "missing", "unexpected", "v",
                                 "SCHEMA_VERSION"]}),
    **_rows("cli.py", "database / snapshot path; OSError over those paths", {
        "restore_database": ["e"]}),
    **_rows("cli.py", "snapshot schema version ints (user_version, SCHEMA_VERSION)", {
        "_validate_snapshot": ["version", "SCHEMA_VERSION"]}),
    **_rows("cli.py", "the database realpath the operator typed; held_message escapes its basename; stale_lock_hint escapes the lockfile realpath (WR-05)", {
        "cmd_restore": ["real", "held_message(db, lock)", "stale_lock_hint(db, lock)"],
        "serve_lock": ["held_message(db, holder)"]}),
    **_rows("cli.py", "BeaconSchemaError: versions read from beacon_schema", {
        "delete_session_rows": ["e"]}),
    **_rows("cli.py", "a caller-supplied literal, replace or delete", {
        "delete_session_rows": ["verb"]}),
    **_rows("cli.py", "fixed DOT_SPELLINGS suffix constants", {
        "check_increment_spellings": ["dot", "under"]}),
    **_rows("cli.py", "the database path the operator typed", {
        "cmd_backfill_beacons": ["os.path.realpath(db)"]}),
    **_rows("cli.py", "held_message: basename escaped by escape_capture, pid and port ints from our own lockfile (D-413)", {
        "cmd_ingest": ["held_message(db, lock)", "stale_lock_hint(db, lock)"]}),
    **_rows("cli.py", "one of the server-enumerated collector names 'airodump' / 'kismet' from session_collector / prowl_collectors.detect, never capture text", {
        "cmd_ingest": ["old_collector", "collector"]}),
    **_rows("cli.py", "operator-typed bind address", {
        "cmd_serve": ["args.host", "args.port"]}),
    **_rows("prowl_beacons.py", "beacon_schema versions", {
        "_create_side_schema": ["versions or 'no version row'", "BEACON_SCHEMA_VERSION"]}),
    **_rows("prowl_beacons.py",
            "fixed template; _refuse escapes every str value of fmt with escape_capture first"
            " (test_anchor_refusal_escapes_operands pins it)", {
        "_refuse": ["_ANCHOR_REFUSALS[key].format(**fmt)", "**fmt"]}),
    **_rows("prowl_collectors.py",
            "fixed template; _refuse escapes every str value of fmt with escape_capture first"
            " (tests/test_kismet_detection.py::test_refuse_escapes_operands_and_states_nothing_written"
            " pins it)", {
        "_refuse": ["_REFUSALS[reason].format(**fmt)", "**fmt"]}),
    **_rows("backend/app.py", _ENUM, {"__init__": ["index", "condition"]}),
    **_rows("backend/geo.py", _ENUM, {"unknown": ["GEO_CAUSES"]}),
    **_rows("backend/limits.py", _ENUM, {"resolve_max_request_bytes": ["MAX_REQUEST_BYTES_ENV"]}),
    **_rows("backend/posture.py", _ENUM, {"state_card": ["geo.GEO_KINDS"]}),
    **_rows("backend/queries.py", _ENUM, {"__init__": ["candidates"]}),
    **_rows("backend/query.py", _ENUM, {
        "_check_scalar": ["limits.MAX_VALUE_CHARS"],
        "_check_condition": ["where", "spec.type"],
        "validate": ["limits.MAX_QUERY_BYTES", "limits.MAX_GROUPS", "where",
                     "limits.MAX_CONDITIONS"]}),
    **_rows("backend/report_render.py", _ENUM, {
        "resolve": ["operand", "resolved['unknown'][0]"]}),
    **_rows("backend/reports.py", _ENUM, {
        "_loads": ["operand"], "_validate_section": ["here", "i"]}),
    **_rows("backend/saved_queries.py", _ENUM, {"validate_name": ["limits.MAX_NAME_CHARS"]}),
    **_rows("backend/staging.py", _ENUM, {
        "_refuse_both_spellings": ["dot", "under"],
        "stage_upload": ["MAX_FILES", "MAX_INCREMENTS"]}),
    **_rows("backend/schemas.py", _ENUM, {
        "_tier_is_a_cli_exit_tier": ["CLI_EXIT_TIERS"],
        "_interpolation_agrees_with_db_totals": ["name"],
        "_check_bucket": ["pqc.PQC_BUCKETS"], "_kind_is_an_akm_kind": ["pqc.AKM_KINDS"],
        "_source_is_a_pqc_source": ["pqc.PQC_SOURCES"], "_kind_is_a_geo_kind": ["geo.GEO_KINDS"],
        "_cause_is_a_geo_cause": ["geo.GEO_CAUSES"],
        "_state_is_an_uptime_state": ["UPTIME_WIRE_STATES"],
        "_outside_iff_uncoded": ["self.outside"], "_kind_is_a_track_kind": ["geo.TRACK_KINDS"],
        "_check_keys": ["keys", "label", "tuple(expected)"],
        "_check_parse_state": ["posture.PARSE_STATES"],
        "_keys_are_a_prefix_of_the_broken_causes": ["causes"],
        "_key_is_a_state_row_key": ["posture.STATE_ROW_KEYS"],
        "_buckets_are_every_pqc_bucket": ["buckets"],
        "_rows_follow_the_state_card_order": ["keys", "posture.STATE_GROUP_ROWS"],
        "_card_order_is_the_posture_order": ["value", "posture.CARD_ORDER"],
        "_broken_rows_follow_the_served_flag": [
            "self.wpa_without_cipher_is_broken", "expected"]}),
}

#: Names that always hold an int; each confirmed by reading its site.
INT_OPERANDS = {"needed_bytes", "free_bytes", "got", "want", "size", "gi", "ci"}

#: Allowlisted keys that collide with the forbidden-operand rule but are not capture.
NOT_CAPTURE_EXEMPT: dict = {
    ("backend/schemas.py", "_interpolation_agrees_with_db_totals", "name"): (
        "pydantic field name of InterpolationBlock (loop over InterpolationBlock.model_fields)"
    ),
}

RAW_SCOPES = REPR_SCOPES = ["root", "backend"]


def _is_join_call(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "join"
        and isinstance(node.func.value, ast.Constant)
        and isinstance(node.func.value.value, str)
        and len(node.args) == 1
    )


def _is_str_const(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _add_chain(node):
    """Flatten an ``ast.Add`` chain into its operands, left to right."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _add_chain(node.left) + _add_chain(node.right)
    return [node]


def message_operands(source, filename="<planted>"):
    """Every interpolated operand in a raised message: ``[(func, node, conversion)]``.

    Scope: the expression of every ``raise``; the arguments of every
    ``super().__init__(...)``; a function-local name assigned from an f-string,
    ``.format`` call or ``%`` BinOp and used inside a ``raise`` of the same function.
    """
    tree = ast.parse(source, filename=filename)
    out = []
    recorded = set()
    seen = set()

    def record(func, node, conv):
        if _is_join_call(node):
            node = node.args[0]
        if id(node) in recorded:
            return
        recorded.add(id(node))
        out.append((func, node, conv))

    def walk(func, node):
        if id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                if isinstance(v, ast.FormattedValue):
                    record(func, v.value, v.conversion)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
                for a in node.args:
                    record(func, a.value if isinstance(a, ast.Starred) else a, -1)
                for kw in node.keywords:
                    if kw.arg is None:
                        key = ast.Name(id="**" + ast.unparse(kw.value))
                        record(func, key, -1)
                    else:
                        record(func, kw.value, -1)
            elif _is_join_call(node):
                record(func, node, -1)
        elif isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mod) and _is_str_const(node.left):
                right = node.right
                for r in right.elts if isinstance(right, ast.Tuple) else [right]:
                    record(func, r, -1)
            elif isinstance(node.op, ast.Add):
                chain = _add_chain(node)
                if any(_is_str_const(c) or isinstance(c, ast.JoinedStr) for c in chain):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Add):
                            seen.add(id(sub))
                    for c in chain:
                        if not (_is_str_const(c) or isinstance(c, ast.JoinedStr)):
                            record(func, c, -1)
        for child in ast.iter_child_nodes(node):
            walk(func, child)

    def scan_function(func_node, name):
        local = {}
        for sub in ast.walk(func_node):
            if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                v = sub.value
                if (
                    isinstance(v, ast.JoinedStr)
                    or (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "format")
                    or (isinstance(v, ast.BinOp) and isinstance(v.op, ast.Mod))
                ):
                    local.setdefault(sub.targets[0].id, []).append(v)
        for sub in ast.walk(func_node):
            if isinstance(sub, ast.Raise) and sub.exc is not None:
                walk(name, sub.exc)
                for n in ast.walk(sub.exc):
                    if isinstance(n, ast.Name) and n.id in local:
                        for v in local[n.id]:
                            walk(name, v)
            elif (
                isinstance(sub, ast.Call)
                and ast.unparse(sub.func) == "super().__init__"
            ):
                for a in list(sub.args) + [k.value for k in sub.keywords]:
                    walk(name, a)

    def visit(node, name):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scan_function_own(child)
                visit(child, child.name)
            else:
                visit(child, name)

    def scan_function_own(fn):
        # statements of fn itself, excluding nested defs (those are scanned on their own)
        class _Own(ast.NodeVisitor):
            def __init__(self):
                self.nodes = []

            def generic_visit(self, node):
                for c in ast.iter_child_nodes(node):
                    if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    self.nodes.append(c)
                    self.generic_visit(c)

        o = _Own()
        o.generic_visit(fn)
        holder = ast.Module(body=[], type_ignores=[])
        holder.body = [n for n in o.nodes if isinstance(n, ast.stmt)]
        scan_function(holder, fn.name)

    scan_function_own_module = ast.Module(
        body=[s for s in tree.body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))],
        type_ignores=[],
    )
    scan_function(scan_function_own_module, "<module>")
    visit(tree, "<module>")
    return out


def _message_ok(rel, func, node, conv, allowed):
    text = ast.unparse(node)
    if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
        elt = node.elt
        return isinstance(elt, ast.Call) and ast.unparse(elt.func) == "escape_capture"
    if isinstance(node, ast.Constant):
        return True
    if conv == -1 and isinstance(node, ast.Call):
        callee = ast.unparse(node.func)
        if callee in ("escape_capture", "len", "int"):
            return True
    if isinstance(node, ast.Name) and node.id in INT_OPERANDS:
        return True
    return (rel, func, text) in allowed


def _message_offenders(source, rel, allowed=None):
    allowed = MESSAGE_OPERANDS_ALLOWED if allowed is None else allowed
    return [
        (rel, func, ast.unparse(node))
        for func, node, conv in message_operands(source, rel)
        if not _message_ok(rel, func, node, conv, allowed)
    ]


def _repr_sites(source, rel):
    """Every ``!r`` / ``repr()`` / ``%r`` site: ``[(func, key text)]``, anywhere in the file."""
    tree = ast.parse(source, filename=rel)
    docstrings = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and _is_str_const(b[0].value):
                docstrings.add(id(b[0].value))
    out = []

    def visit(node, func):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else func
            if isinstance(child, ast.FormattedValue) and child.conversion == 114:
                out.append((func, ast.unparse(child.value)))
            elif isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == "repr":
                out.append((func, ast.unparse(child)))
            elif (
                _is_str_const(child)
                and id(child) not in docstrings
                and ("!r}" in child.value or "%r" in child.value)
            ):
                out.append((func, child.value))
            visit(child, inner)

    visit(tree, "<module>")
    return out


def _repr_offenders(source, rel, allowed=None):
    allowed = REPR_OPERANDS_ALLOWED if allowed is None else allowed
    return [(rel, f, t) for f, t in _repr_sites(source, rel) if (rel, f, t) not in allowed]


def _message_files(scope):
    out = []
    for rel, path in _scope_files():
        if (scope == "root") == (rel in SCOPE_ROOT_FILES):
            out.append((rel, path))
    return out


@pytest.mark.parametrize("scope", RAW_SCOPES)
def test_no_raw_capture_operands_in_raised_messages(scope):
    files = _message_files(scope)
    assert files
    offenders = []
    for rel, path in files:
        offenders += _message_offenders(path.read_text(encoding="utf-8"), rel)
    assert offenders == [], (
        f"a raised message interpolates an operand that is not escape_capture(...), an int"
        f" or listed in MESSAGE_OPERANDS_ALLOWED (D-372, one vocabulary): {offenders}"
    )


@pytest.mark.parametrize("scope", REPR_SCOPES)
def test_no_repr_of_capture_operands(scope):
    files = _message_files(scope)
    assert files
    offenders = []
    for rel, path in files:
        offenders += _repr_offenders(path.read_text(encoding="utf-8"), rel)
    assert offenders == [], (
        f"a !r / repr() / %r site is not listed in REPR_OPERANDS_ALLOWED (D-372): {offenders}"
    )


def test_message_allowlist_is_not_capture():
    assert _capture_named_violations(MESSAGE_OPERANDS_ALLOWED) == [], (
        "MESSAGE_OPERANDS_ALLOWED lists a capture operand"
    )


def test_not_capture_exemptions_are_exact():
    assert set(NOT_CAPTURE_EXEMPT) == {
        ("backend/schemas.py", "_interpolation_agrees_with_db_totals", "name")
    }
    for key, reason in NOT_CAPTURE_EXEMPT.items():
        assert reason.strip()
        assert key in MESSAGE_OPERANDS_ALLOWED or key in REPR_OPERANDS_ALLOWED


def test_message_census_finds_planted_raw_sites():
    planted = (
        "import os\n"
        "def f(name, rk, db):\n"
        "    raise GuardError(f'x {rk}')\n"
        "def g(name, rk, db):\n"
        "    raise GuardError(f'session name {name!r} in {os.path.realpath(db)!r}')\n"
        "class E(Exception):\n"
        "    def __init__(self, name):\n"
        "        super().__init__(f'busy {name}')\n"
        "def h(rk):\n"
        "    msg = '{0} gone'.format(rk)\n"
        "    raise CliError(msg)\n"
        "def ok(rk):\n"
        "    raise GuardError(f'x {escape_capture(rk)}')\n"
        "def ok2(rk):\n"
        "    raise GuardError(f'{len(rk)} files')\n"
    )
    allowed = {("planted.py", "g", "os.path.realpath(db)"): "operator-typed db path"}
    found = _message_offenders(planted, "planted.py", allowed)
    assert sorted(found) == sorted([
        ("planted.py", "f", "rk"),
        ("planted.py", "g", "name"),
        ("planted.py", "__init__", "name"),
        ("planted.py", "h", "rk"),
    ])


def test_message_census_finds_planted_concat_and_join():
    planted = (
        "def a(rk):\n"
        "    raise GuardError('x ' + rk)\n"
        "def b(names):\n"
        "    raise CliError('many: ' + ', '.join(names) + ' -- pick')\n"
        "def c(names):\n"
        "    raise CliError('many: ' + ', '.join(escape_capture(n) for n in sorted(names)))\n"
        "def d(rk):\n"
        "    raise GuardError('x ' + escape_capture(rk))\n"
    )
    found = _message_offenders(planted, "planted.py", {})
    assert sorted(found) == [("planted.py", "a", "rk"), ("planted.py", "b", "names")]


def test_message_census_is_not_vacuous():
    ops = 0
    reprs = 0
    for rel, path in _scope_files():
        src = path.read_text(encoding="utf-8")
        ops += len(message_operands(src, rel))
        reprs += sum(1 for _, node, c in message_operands(src, rel) if c == 114)
    assert ops >= 100, f"only {ops} message operands found"
    assert reprs >= 20, f"only {reprs} conversion-114 sites found"


def test_message_allowlists_have_no_stale_entries():
    seen_msg = set()
    seen_repr = set()
    for rel, path in _scope_files():
        src = path.read_text(encoding="utf-8")
        seen_msg |= {(rel, f, ast.unparse(n)) for f, n, _c in message_operands(src, rel)}
        seen_repr |= {(rel, f, t) for f, t in _repr_sites(src, rel)}
    assert sorted(set(MESSAGE_OPERANDS_ALLOWED) - seen_msg) == []
    assert sorted(set(REPR_OPERANDS_ALLOWED) - seen_repr) == []


# --- plan 14-16: hostile operands reach the shared vocabulary -------------------------


def _assert_shared_vocabulary(text, *tokens):
    for t in tokens:
        assert BS + t in text, (t, text)
    assert BS + "n" not in text, text
    assert _no_unsafe(text) == [], text


def test_derive_name_escapes_meta_stems(tmp_path):
    for stem in ("a" + ESC, "b" + RLO):
        (tmp_path / (stem + "-20240101-120000.meta")).write_text("session_id=x\n")
    with pytest.raises(cli.CliError) as ei:
        cli.derive_name(str(tmp_path))
    msg = str(ei.value)
    assert BS + "x1b" in msg and BS + "u202e" in msg
    assert _no_unsafe(msg) == []


def test_guard_message_uses_shared_vocabulary(tmp_path):
    import prowl_guards

    hostile = "zzz-" + ESC + LF + RLO + "x"
    with pytest.raises(prowl_guards.GuardError) as ei:
        prowl_guards.reconcile_session_identity(str(tmp_path), "abc", hostile)
    _assert_shared_vocabulary(str(ei.value), "x1b", "x0a", "u202e")
    with pytest.raises(prowl_guards.GuardError) as ei:
        prowl_guards.validate_session_name("a" + ESC + "*")
    _assert_shared_vocabulary(str(ei.value), "x1b")


def test_increment_spelling_message_escapes_stem(tmp_path):
    from prowl_guards import GuardError

    stem = "n-a" + ESC + "b" + RLO + "c"
    (tmp_path / (stem + ".log.csv")).write_text("x")
    (tmp_path / (stem + "_log.csv")).write_text("x")
    with pytest.raises(GuardError) as ei:
        cli.check_increment_spellings(str(tmp_path), "n")
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")


def test_anchor_refusal_escapes_operands():
    import prowl_beacons

    fn = "f" + ESC
    with pytest.raises(prowl_beacons.BeaconAnchorError) as ei:
        prowl_beacons._refuse(fn, "no_manifest", why="w" + RLO)
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")
    assert ei.value.filename == fn


def test_collector_refusal_escapes_operands():
    import prowl_collectors

    with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
        prowl_collectors._refuse("not_sqlite", file="k" + ESC + RLO + ".kismet")
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")
    assert ei.value.operand == "collector"


def test_prowl_collectors_loads_no_web_layer(tmp_path):
    import subprocess
    import sys

    code = (
        "import prowl_collectors, engine.kismet, sys; print(sorted(m for m in sys.modules"
        " if m.split('.')[0] in {'fastapi','starlette','sqlalchemy','uvicorn'}))"
    )
    env = dict(os.environ, PYTHONPATH=str(codescan.REPO), PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=str(tmp_path), env=env,
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "[]"


def test_prowl_guards_loads_no_web_layer(tmp_path):
    import subprocess
    import sys

    code = (
        "import prowl_guards, sys; print(sorted(m for m in sys.modules"
        " if m.split('.')[0] in {'fastapi','starlette','sqlalchemy','uvicorn'}))"
    )
    env = dict(os.environ, PYTHONPATH=str(codescan.REPO), PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=str(tmp_path), env=env,
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "[]"


def test_upload_refusal_escapes_filename():
    from prowl_guards import GuardError

    hostile = "n-a" + ESC + "b" + RLO + "c"
    with pytest.raises(GuardError) as ei:
        staging._require_allowed(hostile + ".txt", "n")
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")
    with pytest.raises(GuardError) as ei:
        staging._require_allowed(hostile, "n" + ESC)
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")
    stem = "n-a" + ESC + "b" + RLO + "c"
    with pytest.raises(GuardError) as ei:
        staging._refuse_both_spellings([stem + ".log.csv", stem + "_log.csv"])
    _assert_shared_vocabulary(str(ei.value), "x1b", "u202e")


def test_ingest_service_messages_escape_name_and_key():
    from backend import ingest_service

    hostile = "s" + ESC + LF + RLO + "x"
    for exc in (
        ingest_service.IngestInFlightError(hostile),
        ingest_service.SessionExistsError(hostile),
    ):
        _assert_shared_vocabulary(str(exc), "x1b", "x0a", "u202e")
    assert ingest_service.IngestInFlightError(hostile).name == hostile
    assert ingest_service.SessionExistsError(hostile).session_key == hostile


def test_local_start_message_escapes_text():
    from backend import report_copy

    with pytest.raises(ValueError) as ei:
        report_copy.local_date_time("x" + ESC)
    _assert_shared_vocabulary(str(ei.value), "x1b")


def test_message_census_sees_the_kismet_refusals():
    """23-07: the D-563 / D-564 refusals in cmd_ingest are actually scanned (anti-vacuity)."""
    rel = "cli.py"
    path = dict(_scope_files())[rel]
    source = path.read_text(encoding="utf-8")
    assert _message_offenders(source, rel) == []
    texts = [
        ast.unparse(node)
        for func, node, _conv in message_operands(source, rel)
        if func == "cmd_ingest"
    ]
    assert any("escape_capture(dup)" in t for t in texts)
    assert any("escape_capture(capture.filename)" in t for t in texts)
