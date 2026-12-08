"""Write docs/field-coverage.md from backend.field_coverage (the one source of truth).

Run from the repo root:  python3 scripts/build_field_coverage.py   (or: make coverage-doc)

The document is generated, never hand-edited; tests/test_field_coverage.py fails when the
committed file differs from ``render_markdown()``.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import field_coverage

DOC = ROOT / "docs" / "field-coverage.md"


def main() -> int:
    with DOC.open("w", encoding="utf-8", newline="") as handle:
        handle.write(field_coverage.render_markdown())
    print(DOC)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
