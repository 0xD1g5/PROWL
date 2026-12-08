"""Pydantic report models <-> TypeScript interfaces: one wire shape, two declarations (D-287).

Reads ``frontend/src/api/types.ts`` as text (the ``test_query_column_order`` precedent)
and compares each interface's field names, and each string-literal union, with the
same-named model in ``backend.schemas``.
"""

from __future__ import annotations

import re
import typing
from pathlib import Path

import pydantic
import pytest

from backend import schemas

TYPES_TS = Path(__file__).resolve().parent.parent / "frontend" / "src" / "api" / "types.ts"

CONTRACT = (
    "ReportSummary",
    "ReportRefusal",
    "ReportDetail",
    "ReportLimits",
    "ReportAsOf",
    "ReportScopeOut",
    "ReportSectionRefusal",
    "ReportQueryResult",
    "ReportPostureEntry",
    "ReportSummaryEntry",
    "ReportSide",
    "ReportDelta",
    "ReportSavedQueryRef",
    "ReportParseNote",
    "ReportSectionOut",
    "ReportRunHeader",
    "ReportRun",
    "DeletedSessionRef",
    "ReportCrossSession",
    "ReportCrossDrive",
    "ReportCrossChange",
    "ReportCrossUnavailable",
)


def interface_body(text: str, name: str) -> str | None:
    match = re.search(r"export interface " + re.escape(name) + r"\s*\{(.*?)\n\}", text, re.DOTALL)
    return None if match is None else match.group(1)


def interface_fields(text: str, name: str) -> dict[str, str]:
    """Field name -> type text for one interface (comments stripped)."""
    body = interface_body(text, name)
    assert body is not None, f"interface {name} not found"
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.DOTALL)
    body = re.sub(r"//[^\n]*", "", body)
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^\s*(\w+)\??:\s*([^;]+);", body, re.MULTILINE)}


def model_fields(model) -> set[str]:
    return {(f.alias or n) for n, f in model.model_fields.items()}


def literal_values(model, field: str) -> set[str] | None:
    ann = model.model_fields[field].annotation
    for arm in (ann, *typing.get_args(ann)):
        if typing.get_origin(arm) is typing.Literal:
            return set(typing.get_args(arm))
    return None


def mismatch(text: str, name: str, model) -> set[str]:
    return set(interface_fields(text, name)) ^ model_fields(model)


@pytest.fixture(scope="module")
def ts_text() -> str:
    return TYPES_TS.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", CONTRACT)
def test_field_names_equal(ts_text: str, name: str) -> None:
    assert mismatch(ts_text, name, getattr(schemas, name)) == set()


@pytest.mark.parametrize("name", CONTRACT)
def test_literal_unions_equal(ts_text: str, name: str) -> None:
    model = getattr(schemas, name)
    fields = interface_fields(ts_text, name)
    for field in model.model_fields:
        values = literal_values(model, field)
        if values is None:
            continue
        ts_field = model.model_fields[field].alias or field
        ts_values = set(re.findall(r'"([^"]+)"', fields[ts_field]))
        assert ts_values == values, f"{name}.{field}"


def test_contract_covers_twenty_two_interfaces() -> None:
    assert len(CONTRACT) == 22
    assert len(set(CONTRACT)) == 22


def test_request_bodies_are_strict() -> None:
    with pytest.raises(pydantic.ValidationError):
        schemas.ReportCreate(name=1, definition="x")
    with pytest.raises(pydantic.ValidationError):
        schemas.ReportCreate(name="a", definition="x", extra="y")
    with pytest.raises(pydantic.ValidationError):
        schemas.ReportOverwrite(definition=1)
    with pytest.raises(pydantic.ValidationError):
        schemas.ReportRename(name=None)


def test_planted_extra_field_is_reported(ts_text: str) -> None:
    planted = ts_text.replace(
        "export interface ReportLimits {", "export interface ReportLimits {\n  planted_field: number;", 1
    )
    assert planted != ts_text
    assert mismatch(planted, "ReportLimits", schemas.ReportLimits) == {"planted_field"}


def test_planted_missing_field_is_reported(ts_text: str) -> None:
    head = ts_text.index("export interface ReportLimits {")
    planted = ts_text[:head] + ts_text[head:].replace("  max_name_chars: number;\n", "", 1)
    assert planted != ts_text
    assert mismatch(planted, "ReportLimits", schemas.ReportLimits) == {"max_name_chars"}


def test_planted_field_in_cross_session_is_reported(ts_text: str) -> None:
    planted = ts_text.replace(
        "export interface ReportCrossSession {", "export interface ReportCrossSession {\n  planted_field: number;", 1
    )
    assert planted != ts_text
    assert mismatch(planted, "ReportCrossSession", schemas.ReportCrossSession) == {"planted_field"}
