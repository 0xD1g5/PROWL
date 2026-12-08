"""PAR-01 census: every displayed or exported field has exactly one coverage row (D-583..D-599).

Five introspected sources (schema leaves, export column lists, GeoJSON feature properties,
map response keys, report summary row keys) are diffed against
``backend.field_coverage.COVERAGE`` in both directions. Every planted check runs through the
same helpers as the real test (anti-vacuity), and nothing here edits a shared module in place
(D-601): mutations use a test-local model or an in-memory copy.
"""

from __future__ import annotations

import ast
import typing

import pytest
from pydantic import BaseModel

from backend import (
    compare_copy,
    compare_export,
    field_coverage,
    query,
    query_export,
    report_copy,
    report_render,
    schemas,
)
from backend.field_coverage import COVERAGE, METADATA_NOTE, SOURCES
from tests.codescan import REPO
from tests.test_docs_drift import all_doc_files

APP_PATH = REPO / "backend" / "app.py"
DOC_PATH = REPO / "docs" / "field-coverage.md"

REQUEST_BODIES = frozenset(
    {
        "SavedQueryView",
        "SavedQueryCreate",
        "SavedQueryOverwrite",
        "SavedQueryRename",
        "SessionRename",
        "SessionRef",
        "SessionBatch",
        "ReportCreate",
        "ReportOverwrite",
        "ReportRename",
    }
)


# --- schema leaves ----------------------------------------------------------------


def _response_models():
    out = []
    for name, obj in vars(schemas).items():
        if (
            isinstance(obj, type)
            and issubclass(obj, BaseModel)
            and obj is not BaseModel
            and obj.__module__ == "backend.schemas"
            and name not in REQUEST_BODIES
        ):
            out.append(obj)
    return out


def _is_leaf(annotation):
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return False
    return all(_is_leaf(arg) for arg in typing.get_args(annotation))


def _own_leaves(model):
    inherited = set()
    for parent in model.__mro__[1:]:
        if isinstance(parent, type) and issubclass(parent, BaseModel):
            inherited |= set(parent.model_fields)
    return {
        name
        for name, info in model.model_fields.items()
        if name not in inherited and _is_leaf(info.annotation)
    }


def _schema_keys():
    return {
        f"schema:{model.__name__}.{field}"
        for model in _response_models()
        for field in _own_leaves(model)
    }


# --- export columns ---------------------------------------------------------------


def _export_keys():
    keys = set()
    for pairs in query_export.EXPORT_COLUMNS.values():
        for pair in pairs:
            keys.add(f"export:query_csv:{pair[0]}")
    keys |= {f"export:report_query:{c}" for c in query.RESULT_COLUMNS}
    keys |= {f"export:compare_csv:{c}" for c in compare_export.DISPLAY_ORDER}
    keys |= {f"export:compare_csv:{c}" for c in compare_export.EVIDENCE_COLUMNS}
    keys |= {f"export:compare_csv:{c}" for c in compare_export.TAIL_COLUMNS}
    keys.add("export:compare_csv:<per-drive>")
    keys.add("export:compare_csv:<per-drive collector>")
    keys |= {f"export:compare_changes:{h}" for h in compare_copy.CHANGES_HEADERS}
    keys |= {f"export:report_changes:{f}" for f in report_render._CHANGE_FIELDS}
    return keys


# --- AST sources ------------------------------------------------------------------


def _function(source_text, function_name):
    tree = ast.parse(source_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            return node
    raise AssertionError(f"function {function_name} not found")


def _const_keys(node, function_name):
    out = set()
    for key in node.keys:
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            raise AssertionError(  # noqa: TRY004
                f"{function_name}: non-constant dict key {ast.dump(key) if key else '**spread'}; "
                "the coverage census cannot see dynamically built keys"
            )
        out.add(key.value)
    return out


def _geojson_keys(source_text, function_name):
    out = set()
    func = _function(source_text, function_name)
    for node in ast.walk(func):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if (
                isinstance(key, ast.Constant)
                and key.value == "properties"
                and isinstance(value, ast.Dict)
            ):
                out |= _const_keys(value, function_name)
    return out


def _map_response_keys(source_text, function_name):
    out = set()
    func = _function(source_text, function_name)
    for node in ast.walk(func):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            out |= _const_keys(node.value, function_name)
    return out


def _compare_session_fields(source_text):
    tree = ast.parse(source_text)
    value = None
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "_COMPARE_SESSION_FIELDS"
        ):
            value = node.value
    if value is None:
        raise AssertionError("_COMPARE_SESSION_FIELDS assignment not found")
    if isinstance(value, ast.Tuple | ast.List) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts
    ):
        return {e.value for e in value.elts}
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "tuple"
        and len(value.args) == 1
        and not value.keywords
        and isinstance(value.args[0], ast.Attribute)
        and value.args[0].attr == "model_fields"
        and isinstance(value.args[0].value, ast.Attribute)
        and isinstance(value.args[0].value.value, ast.Name)
        and value.args[0].value.value.id == "schemas"
    ):
        model = getattr(schemas, value.args[0].value.attr, None)
        fields = list(model.model_fields) if model is not None else []
        if not fields:
            raise AssertionError(f"unresolvable or empty model: {ast.dump(value)}")
        return set(fields)
    raise AssertionError(f"unsupported _COMPARE_SESSION_FIELDS shape: {ast.dump(value)}")


def _map_keys():
    text = APP_PATH.read_text(encoding="utf-8")
    keys = set()
    for route, func in (("session_map", "get_session_map"), ("compare_map", "get_compare_map")):
        keys |= {f"geojson:{route}:{k}" for k in _geojson_keys(text, func)}
        keys |= {f"mapresp:{route}:{k}" for k in _map_response_keys(text, func)}
    keys |= {f"mapresp:compare_map:sessions.{f}" for f in _compare_session_fields(text)}
    return keys


def _summary_row_keys():
    return {f"report_summary:{k}" for k in report_copy.SUMMARY_ROW_LABELS}


def _introspected():
    return _schema_keys() | _export_keys() | _map_keys() | _summary_row_keys()


def _diff(introspected, coverage):
    return sorted(set(introspected) - set(coverage)), sorted(set(coverage) - set(introspected))


# --- tests ------------------------------------------------------------------------


def test_request_bodies_still_exist():
    for name in REQUEST_BODIES:
        assert issubclass(getattr(schemas, name), BaseModel), name


def test_every_field_has_a_row():
    undeclared, vanished = _diff(_introspected(), COVERAGE)
    assert not undeclared, (
        "add a row to backend/field_coverage.py COVERAGE for: " + ", ".join(undeclared)
    )
    assert not vanished, "remove the stale row consciously: " + ", ".join(vanished)


def test_rows_use_the_four_sources():
    for key, row in COVERAGE.items():
        assert isinstance(row, tuple) and len(row) == 2, key
        source, note = row
        assert source in SOURCES, key
        assert isinstance(note, str) and note.strip() and "\n" not in note, key


def test_metadata_rows_use_the_metadata_note():
    for key, (source, note) in COVERAGE.items():
        if note == METADATA_NOTE:
            assert source == "derived", key


def test_anti_vacuity_floors_and_members():
    # plan 24-01: measured
    schema = _schema_keys()
    assert len(schema) >= 500
    assert len(_export_keys()) >= 60
    map_keys = _map_keys()
    geo = {k for k in map_keys if k.startswith("geojson:")}
    resp = {k for k in map_keys if k.startswith("mapresp:")}
    assert len(geo) >= 14
    assert len(resp) >= 15
    assert len(_summary_row_keys()) >= 12
    required = {
        "schema:NetworkRow.est_method",
        "schema:NetworkRow.err_m",
        "schema:PositioningBlock.track",
        "schema:SessionCard.airodump_restarts",
        "export:query_csv:tier",
        "export:report_query:tier",
        "geojson:session_map:est_method",
        "mapresp:session_map:unlocated_sightings",
        "mapresp:compare_map:comparability",
        "mapresp:compare_map:sessions.session_key",
        "report_summary:sightings_located",
    }
    missing = required - _introspected()
    assert not missing, sorted(missing)


def test_planted_leaf_control():
    class Planted(BaseModel):
        planted_leaf: int
        nested: schemas.PqcVerdict

    assert _own_leaves(Planted) == {"planted_leaf"}


def test_planted_geojson_controls():
    src = "def get_session_map():\n    return {'properties': {'planted_prop': 1}}\n"
    assert _geojson_keys(src, "get_session_map") == {"planted_prop"}
    bad = "def get_session_map():\n    return {'properties': {**x}}\n"
    with pytest.raises(AssertionError, match="get_session_map"):
        _geojson_keys(bad, "get_session_map")


def test_planted_map_response_controls():
    src = "def get_session_map():\n    return {'type': 'FeatureCollection', 'planted_top': 1}\n"
    assert _map_response_keys(src, "get_session_map") == {"type", "planted_top"}
    bad = "def get_session_map():\n    return {'type': 1, **x}\n"
    with pytest.raises(AssertionError, match="get_session_map"):
        _map_response_keys(bad, "get_session_map")


def test_compare_session_fields_forms():
    assert _compare_session_fields("_COMPARE_SESSION_FIELDS = ('a', 'b')\n") == {"a", "b"}
    resolved = _compare_session_fields(
        "_COMPARE_SESSION_FIELDS = tuple(schemas.CompareSession.model_fields)\n"
    )
    assert resolved == set(schemas.CompareSession.model_fields)
    assert "session_key" in resolved
    for bad in (
        "_COMPARE_SESSION_FIELDS = tuple(x)\n",
        "_COMPARE_SESSION_FIELDS = tuple(schemas.NoSuchModel.model_fields)\n",
        "x = 1\n",
    ):
        with pytest.raises(AssertionError):
            _compare_session_fields(bad)
    real = _compare_session_fields(APP_PATH.read_text(encoding="utf-8"))
    assert real == set(schemas.CompareSession.model_fields)


def test_planted_schema_model_is_reported(monkeypatch):
    class PlantedRow(schemas.NetworkRow):
        planted_field: int

    PlantedRow.__module__ = "backend.schemas"
    monkeypatch.setattr(schemas, "PlantedRow", PlantedRow, raising=False)
    undeclared, _ = _diff(_introspected(), COVERAGE)
    assert "schema:PlantedRow.planted_field" in undeclared


def test_dropped_row_is_reported():
    cov = dict(COVERAGE)
    cov.pop("schema:NetworkRow.est_method", None)
    assert "schema:NetworkRow.est_method" in _diff(_introspected(), cov)[0]
    cov["schema:Nope.nothing"] = ("derived", "stale")
    assert "schema:Nope.nothing" in _diff(_introspected(), cov)[1]


def test_doc_is_not_stale():
    assert DOC_PATH.read_text(encoding="utf-8") == field_coverage.render_markdown(), (
        "docs/field-coverage.md is stale; run make coverage-doc"
    )


def test_doc_is_inside_the_docs_census():
    assert DOC_PATH in all_doc_files()


def test_registry_is_import_pure():
    tree = ast.parse((REPO / "backend" / "field_coverage.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {"__future__", "typing"}, imported

