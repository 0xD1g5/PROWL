"""The API ingest beacon hook (Phase 07.1 Plan 07: D-130's API half and its parity proof).

What this file proves:

* ``backend/ingest_service.py::ingest_confined_folder`` calls
  ``prowl_beacons.parse_session_beacons`` -- the SAME function ``cmd_ingest`` calls --
  after the engine's diagnostic ``try/finally`` and still inside D-52's
  ``with ingest_lock()``. Both halves are pinned structurally: ``try_ancestors``
  (with a positive control on ``engine.ingest_session``) for "outside the try", and
  an AST ancestor walk for "inside the lock". The hook is a WRITER, and the frozen
  engine's 5 s busy ceiling is why it must not run outside the lock;
* the module's stated "no ``except`` clause at all" invariant is now a test;
* the typed response carries ``beacons`` (``BeaconCounts`` or null) as a REQUIRED,
  top-level field, never inside ``SessionBlock`` (Pitfall 5);
* beacon warnings join D-54's array and move the tier to 1 (D-132);
* a failed parse leaves the engine rows in place and reports ``beacons: null``;
* the CLI and the API store row-identical side tables for the same capture, with no
  excluded column, and the diff helper is shown to SEE a one-row perturbation so the
  parity row cannot pass vacuously.

No capture-derived identifier appears in this file. Every database is created in a
test-owned temporary directory; ``fixtures/`` is read only.
"""

import ast
import json
import sqlite3

import codescan
import pydantic
import pytest
from conftest import (
    REPO,
    build_synthetic_folder,
)

import cli
import prowl_beacons
from backend import schemas
from backend.ingest_service import ingest_confined_folder

MODULE = REPO / "backend" / "ingest_service.py"
FUNC = "ingest_confined_folder"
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


#: The two D-132 warnings a default-named synthetic session carries, verbatim. Same
#: strings as tests/test_beacon_hook_cli.py::SYNTH_BEACON_WARNINGS.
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


def _scalar(db, sql, params=()):
    con = sqlite3.connect(str(db))
    try:
        return con.execute(sql, params).fetchone()[0]
    finally:
        con.close()


def _with_ingest_lock_nodes(func):
    """Every ``With`` in ``func`` whose context expression calls ``ingest_lock``."""
    out = []
    for node in ast.walk(func):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            expr = item.context_expr
            if isinstance(expr, ast.Call) and codescan._dotted(expr.func) == "ingest_lock":
                out.append(node)
    return out


def _hook_calls(node):
    return [
        n
        for n in ast.walk(node)
        if isinstance(n, ast.Call) and codescan._dotted(n.func) == HOOK
    ]


# --- structural pins -----------------------------------------------------------


def test_hook_has_no_try_ancestor_and_the_helper_sees_the_diagnostic_try():
    """D-130: outside the diagnostic try. Positive control first, or [] means nothing."""
    assert HOOK in codescan.call_order(MODULE, FUNC), "the API hook is not called at all"
    assert codescan.try_ancestors(MODULE, FUNC, "engine.ingest_session") != [], (
        "positive control: try_ancestors must see the diagnostic try around the engine"
    )
    assert codescan.try_ancestors(MODULE, FUNC, "parse_session_beacons") == [], (
        "the beacon hook sits inside a try in ingest_confined_folder; it belongs after"
        " the diagnostic try/finally, which records only the ENGINE's abort"
    )


def test_hook_is_inside_the_ingest_lock():
    """T-07.1-12: the hook is a writer, so it runs under D-52's lock.

    Outside the lock a second ingest could start its frozen engine connection while
    the beacon transaction holds the write lock, and that connection's 5 s busy
    ceiling cannot be raised. The positive control is that the engine call is ALSO a
    descendant of the same ``With``; without it a walker that matched nothing would
    make the hook's absence look like a pass of the negative.
    """
    func = codescan._function(MODULE, FUNC)
    locks = _with_ingest_lock_nodes(func)
    assert len(locks) == 1, f"expected one `with ingest_lock()` in {FUNC}, found {len(locks)}"
    engine_calls = [
        n
        for n in ast.walk(locks[0])
        if isinstance(n, ast.Call) and codescan._dotted(n.func) == "engine.ingest_session"
    ]
    assert engine_calls, "positive control: the engine call is inside the lock"
    assert len(_hook_calls(func)) == 1, f"expected exactly one {HOOK} call in {FUNC}"
    assert len(_hook_calls(locks[0])) == 1, (
        "the beacon hook is outside `with ingest_lock()`: it writes, and a concurrent"
        " ingest's frozen engine connection would hit its 5 s busy ceiling"
    )


def test_hook_is_called_with_the_folder_and_the_re_queried_session_id():
    calls = _hook_calls(codescan._function(MODULE, FUNC))
    assert len(calls) == 1
    assert [ast.unparse(a) for a in calls[0].args] == [
        "db",
        "view",
        "counts['session_id']",
    ]
    assert calls[0].keywords == []


def test_ingest_service_has_no_except_clause_at_all():
    """The module docstring's invariant, pinned: no ExceptHandler node anywhere.

    The hook is except-free because ``parse_session_beacons`` converts its own narrow
    failures into warnings; adding a handler here to "protect" the hook is exactly
    the laundering the docstring forbids.
    """
    tree = ast.parse(MODULE.read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.Try) for n in ast.walk(tree)), (
        "positive control: the module has its diagnostic try"
    )
    handlers = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
    assert handlers == [], f"backend/ingest_service.py has except clauses at {handlers}"


# --- the schema ------------------------------------------------------------------


def test_beacon_counts_has_exactly_the_d134_fields():
    assert set(schemas.BeaconCounts.model_fields) == set(INVENTED_BEACONS)
    assert all(f.annotation is int for f in schemas.BeaconCounts.model_fields.values())


def test_beacons_is_top_level_and_never_inside_the_session_block():
    """Pitfall 5: SessionBlock's field set is pinned to the engine's partition."""
    assert "beacons" in schemas.IngestReport.model_fields
    assert "beacons" not in schemas.SessionBlock.model_fields
    assert set(schemas.SessionBlock.model_fields) & set(INVENTED_BEACONS) == set()


def _report_kwargs():
    session = schemas.SessionBlock(
        **{
            name: {int: 0, float: 0.0, str: "", bool: False, dict[str, int]: {}}[
                field.annotation
            ]
            for name, field in schemas.SessionBlock.model_fields.items()
        }
    )
    return {
        "session_key": "k",
        "tier": cli.EXIT_OK,
        "session": session,
        "db_totals": schemas.DbTotalsBlock(
            interpolated=False,
            locally_admin_aps=0,
            top_vendors={},
            vendor_resolved=0,
            vendor_locally_admin=0,
            vendor_unresolved=0,
            vendor_total=0,
        ),
        "interpolation": schemas.InterpolationBlock(interpolated=False),
        "thresholds": schemas.ThresholdsBlock(max_gap=1.0, max_implied_mph=1.0, straight=1.0),
        # AMENDED BY PHASE 13 (D-339): `served` is a required top-level field too.
        "served": schemas.ServedCounts(aps=0, placeholder_aps=0, placeholder_stations=0),
    }


def _report_kwargs_k():
    """The same kwargs plus the Phase 23 required `kismet` (null for airodump)."""
    return {**_report_kwargs(), "kismet": None}


def test_beacons_is_required_and_nullable():
    """Always present, null when the parse did not complete: no default to hide behind."""
    with pytest.raises(pydantic.ValidationError, match="beacons"):
        schemas.IngestReport(**_report_kwargs_k())
    report = schemas.IngestReport(**_report_kwargs_k(), beacons=None)
    payload = json.loads(report.model_dump_json())
    assert "beacons" in payload and payload["beacons"] is None


# --- behaviour through ingest_confined_folder --------------------------------------


def test_synthetic_api_ingest_is_tier_one_with_the_exact_beacon_warnings(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "api.db"
    report = ingest_confined_folder(str(db), str(folder), "synth")
    assert report.tier == cli.EXIT_DATA_QUALITY
    assert report.warnings == SYNTH_BEACON_WARNINGS
    assert _scalar(db, "SELECT count(*) FROM session") == 1
    assert _scalar(db, "SELECT count(*) FROM sighting") > 0


def test_a_failed_parse_reports_null_and_keeps_the_engine_rows(tmp_path, monkeypatch):
    """T-07.1-10: the parse cannot roll back the engine. Its failure is a warning."""
    warning = "beacon parse did not complete (forced); engine rows are unaffected"
    monkeypatch.setattr(
        prowl_beacons,
        "parse_session_beacons",
        lambda db, folder, session_id: {"counts": None, "warnings": [warning], "files": []},
    )
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "api.db"
    report = ingest_confined_folder(str(db), str(folder), "synth")
    assert report.beacons is None
    assert report.tier == cli.EXIT_DATA_QUALITY
    assert report.warnings == [warning]
    assert json.loads(report.model_dump_json())["beacons"] is None
    assert _scalar(db, "SELECT count(*) FROM session") == 1
    assert _scalar(db, "SELECT count(*) FROM sighting") > 0


# --- D-130 parity: the CLI and the API store the same beacon rows ---------------
