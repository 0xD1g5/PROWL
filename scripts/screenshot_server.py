"""Serve the synthetic docs database with the clocks pinned, for the documentation screenshots.

D-791: the docs screenshots must read the harbor-loop dates, so this launcher replaces the four
server-clock seams with a fixed instant (2026-09-26T15:30:00Z) and then hands over to the normal
``prowl serve``. The pinned instant puts the report's Computed line, and the saved query's and
report's stored times, on the harbor-loop dates without any ``UPDATE``.

D-779 / D-734: it serves ONLY the generator's docs database (``demo-session/docs.db``) or a
per-server copy of it (``demo-session/docs-<n>.db``). Any other ``--db`` is refused, so a shot
can never be rendered from a real capture database.

No application, backend or CLI module imports this file and ``prowl serve`` never loads it
(``tests/test_screenshot_driver.py`` pins both). Run it from the repository root:

    .venv/bin/python scripts/screenshot_server.py --db demo-session/docs-1.db --port 8765
"""

from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

import cli
from backend import query_export, report_export, reports, saved_queries

ROOT = Path(__file__).resolve().parent.parent

#: The instant every pinned clock reports.
PINNED = datetime.datetime(2026, 9, 26, 15, 30, 0, tzinfo=datetime.UTC)

DEMO_DIR = ROOT / "demo-session"
_COPY_NAME = re.compile(r"^docs-[0-9]+\.db$")


def docs_db_name():
    """The generator's own name for the docs database (``DOCS_DB``), read at call time."""
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import make_demo_session

    return make_demo_session.DOCS_DB


def pin_clocks():
    """Replace the four clock seams with the pinned instant."""
    epoch = PINNED.timestamp()
    query_export._utc_now = lambda: PINNED
    report_export._utc_now = lambda: PINNED
    reports._now = lambda: epoch
    saved_queries._now = lambda: epoch


def resolve_db(path):
    """The absolute path of the docs database, or ``SystemExit`` naming any other path."""
    docs_db = docs_db_name()
    if path is None:
        return str(DEMO_DIR / docs_db)
    resolved = Path(path).resolve()
    if resolved.parent == DEMO_DIR.resolve() and (
        resolved.name == docs_db or _COPY_NAME.match(resolved.name)
    ):
        return str(resolved)
    raise SystemExit(
        f"refusing to serve {str(path)!r}: the screenshot server serves only "
        f"demo-session/{docs_db} or a demo-session/docs-<n>.db copy of it"
    )


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    db = None
    rest = []
    i = 0
    while i < len(args):
        if args[i] == "--db":
            if i + 1 >= len(args):
                raise SystemExit("--db needs a value")
            db = args[i + 1]
            i += 2
        elif args[i].startswith("--db="):
            db = args[i][len("--db="):]
            i += 1
        else:
            rest.append(args[i])
            i += 1
    path = resolve_db(db)
    pin_clocks()
    return cli.main(["serve", "--db", path, *rest])


if __name__ == "__main__":
    sys.exit(main())
