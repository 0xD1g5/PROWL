"""The frontend's result column order is the server's (10.1 D-263, D-254 spirit).

Reads the two TypeScript files as text and compares them with ``backend.query``; there is
one column list in two languages and this is the pin between them.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend import query

ROOT = Path(__file__).resolve().parent.parent
COLUMNS_TSX = ROOT / "frontend" / "src" / "table" / "queryColumns.tsx"
STATE_TS = ROOT / "frontend" / "src" / "format" / "queryState.ts"


def _array_literal(path: Path, name: str) -> list[str]:
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"export const " + re.escape(name) + r"\b[^=]*=\s*(?:Object\.freeze\()?\[(.*?)\]",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"{name} must be declared exactly once in {path.name}"
    return re.findall(r'"([a-z_]+)"', matches[0])


def test_frontend_column_order_equals_result_columns() -> None:
    ids = _array_literal(COLUMNS_TSX, "QUERY_COLUMN_IDS")
    assert ids == list(query.RESULT_COLUMNS)


def test_default_hide_is_hideable() -> None:
    hide = _array_literal(STATE_TS, "QUERY_DEFAULT_HIDE")
    assert hide, "the default hide list was not found"
    assert set(hide) <= set(query.HIDEABLE_RESULT_COLUMNS)
