"""The committed screenshot tooling (D-787, D-791): provenance, import census and --list pins.

Why: every published docs shot must have a tracked, testable provenance (D-779/D-734). The
clock-pinning launcher must serve only the generator's docs database, and nothing the app ships
may reach it. Each absence claim is proven by a planted positive control through the same helper.
"""

from __future__ import annotations

import datetime
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import codescan
import hookarms
import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"
SERVER = SCRIPTS / "screenshot_server.py"
DRIVER = SCRIPTS / "take_screenshots.mjs"
ORCHESTRATOR = SCRIPTS / "screenshots.py"
MANIFEST = REPO / "docs" / "screenshots" / "MANIFEST.md"
PINNED = datetime.datetime(2026, 9, 26, 15, 30, 0, tzinfo=datetime.UTC)


def _load(name, path):
    """`scripts/` is not a package: load a script as a module by path."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def server():
    return _load("screenshot_server_under_test", SERVER)


# --- the launcher: docs database only (T-30-05-01) ----------------------------------------


def test_resolve_db_accepts_the_docs_database_and_its_copies(server):
    docs = REPO / "demo-session" / "docs.db"
    assert server.resolve_db(None) == str(docs)
    assert server.resolve_db(str(docs)) == str(docs)
    copy = REPO / "demo-session" / "docs-3.db"
    assert server.resolve_db(str(copy)) == str(copy)


def test_resolve_db_refuses_any_other_database(server, tmp_path):
    planted = tmp_path / "docs.db"
    planted.write_bytes(b"")
    for other in (
        planted,
        REPO / "demo-session" / "paired.db",
        REPO / "demo-session" / "docs-x.db",
        REPO / "demo-session" / "sub" / "docs.db",
        REPO / "prowl.db",
    ):
        with pytest.raises(SystemExit) as caught:
            server.resolve_db(str(other))
        assert str(other) in str(caught.value)


def test_main_refuses_a_planted_db_before_serving(server, tmp_path, monkeypatch):
    served = []
    monkeypatch.setattr(server.cli, "main", lambda argv: served.append(argv) or 0)
    with pytest.raises(SystemExit):
        server.main(["--db", str(tmp_path / "other.db"), "--port", "1"])
    assert served == []
    docs = str(REPO / "demo-session" / "docs-1.db")
    assert server.main(["--db", docs, "--port", "1"]) == 0
    assert served == [["serve", "--db", docs, "--port", "1"]]


# --- the pinned clocks (D-791) ------------------------------------------------------------


def test_pin_clocks_pins_all_four_seams(server, monkeypatch):
    from backend import query_export, report_export, reports, saved_queries

    for module, name in (
        (query_export, "_utc_now"),
        (report_export, "_utc_now"),
        (reports, "_now"),
        (saved_queries, "_now"),
    ):
        monkeypatch.setattr(module, name, getattr(module, name))  # restored on teardown
    server.pin_clocks()
    assert query_export._utc_now() == PINNED
    assert report_export._utc_now() == PINNED
    assert reports._now() == PINNED.timestamp()
    assert saved_queries._now() == PINNED.timestamp()
    assert PINNED.timestamp() == 1790436600


# --- nothing the app ships reaches the tooling (T-30-05-03) -------------------------------


def _mentions(paths, needles=("screenshot_server", "take_screenshots")):
    return sorted(
        str(p)
        for p in paths
        if p.is_file() and any(n in p.read_text(errors="replace") for n in needles)
    )


def _shipped_files():
    paths = [Path(p) for p in codescan.source_files()]
    frontend = REPO / "frontend"
    for sub in ("src", "public"):
        paths += [p for p in (frontend / sub).rglob("*") if p.is_file()]
    paths += [p for p in frontend.glob("*") if p.is_file() and p.name != ".env.local"]
    return paths


def test_no_shipped_module_mentions_the_screenshot_tooling():
    paths = _shipped_files()
    assert len(paths) > 20, "the census read almost nothing"
    assert _mentions(paths) == []


def test_import_census_catches_a_planted_reference(tmp_path):
    planted = tmp_path / "backend_like.py"
    planted.write_text("import screenshot_server\n")
    assert _mentions([planted]) == [str(planted)]


# --- hook arms over the tooling sources ---------------------------------------------------


def test_tooling_sources_match_no_hook_arm():
    names = [
        Path("scripts") / "screenshot_server.py",
        Path("scripts") / "take_screenshots.mjs",
        Path("scripts") / "screenshots.py",
        Path("tests") / "test_screenshot_driver.py",
    ]
    present = [n for n in names if (REPO / n).is_file()]
    assert Path("scripts") / "screenshot_server.py" in present
    assert hookarms.scan_paths(present) == {}


# --- the driver's --list dry run (D-787) --------------------------------------------------


def _manifest_rows():
    rows = []
    for line in MANIFEST.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 8 and cells[0].endswith(".png"):
            rows.append(cells)
    return rows


node = shutil.which("node")
needs_node = pytest.mark.skipif(node is None, reason="node is not on PATH")


def _list(*extra):
    return subprocess.run(
        [node, str(DRIVER), "--list", *extra], capture_output=True, text=True, timeout=60, check=False
    )


@needs_node
def test_list_prints_one_line_per_manifest_row_in_order():
    rows = _manifest_rows()
    assert len(rows) == 30
    done = _list()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert len(lines) == len(rows)
    for line, cells in zip(lines, rows, strict=True):
        name, theme, size, route = line.split("\t")
        assert (name, theme, size) == (cells[0], cells[1], cells[4])
        assert route.startswith(cells[2].strip("`"))
    assert [ln.split("\t")[2] for ln in lines].count("375x667") == 2


@needs_node
def test_list_only_selects_rows_and_refuses_an_unknown_name():
    one = _list("--only", "session-list.png")
    assert one.returncode == 0
    assert [ln.split("\t")[0] for ln in one.stdout.splitlines()] == ["session-list.png"]
    bad = _list("--only", "no-such-shot.png")
    assert bad.returncode != 0
    assert "no-such-shot.png" in bad.stderr


def _plan():
    done = subprocess.run(
        [node, str(DRIVER), "--plan"], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stderr
    return {ln.split("\t")[0]: json.loads(ln.split("\t")[1]) for ln in done.stdout.splitlines()}


@needs_node
def test_plan_scripts_the_map_tiers_choreography_in_both_themes():
    """D-809: three wheel steps at the interpolated AP and the legend scrolled to the cluster note."""
    plan = _plan()
    for name in ("map-tiers.png", "map-tiers-dark.png"):
        assert plan[name]["zoomWheelSteps"] == 3, name
        assert plan[name]["legendToClusterNote"] is True, name
        assert plan[name]["notes"] == [], name


@needs_node
def test_plan_scripts_the_network_detail_scroll_in_both_themes():
    """D-809: the BSSID line sits just under the sticky header, with the Shuttle row expanded."""
    plan = _plan()
    for name in ("network-detail.png", "network-detail-dark.png"):
        assert plan[name]["bssidUnderHeader"] is True, name
        assert plan[name]["expandRow"] == "PROWL-DEMO-Shuttle", name
        assert plan[name]["notes"] == [], name


@needs_node
def test_plan_leaves_every_other_row_without_map_or_detail_steps():
    plan = _plan()
    assert len(plan) == 30
    special = {"map-tiers.png", "map-tiers-dark.png", "network-detail.png", "network-detail-dark.png"}
    for name, steps in plan.items():
        if name in special:
            continue
        assert steps["zoomWheelSteps"] == 0, name
        assert steps["legendToClusterNote"] is False, name
        assert steps["bssidUnderHeader"] is False, name


def test_driver_finds_the_interpolated_ap_by_dom_hook_and_never_by_coordinate():
    text = DRIVER.read_text()
    assert "ap-marker--interpolated" in text  # the marker class
    assert 'data-cluster-tier="estimated"' in text  # the cluster that still folds it in
    assert "mouseWheel" in text  # CDP wheel zoom
    assert 'data-line="cluster-rule"' in text  # the legend's cluster note
    # no latitude or longitude literal: a decimal with four or more fraction digits
    assert not re.search(r"\b\d+\.\d{4,}\b", text)


def test_driver_imports_only_node_builtins():
    text = DRIVER.read_text()
    specs = re.findall(r"""(?:from\s+|import\s*\(\s*|require\s*\(\s*)["']([^"']+)["']""", text)
    assert specs, "no import specifiers found"
    assert all(s.startswith("node:") for s in specs), specs
    assert "require(" not in text


def test_driver_keeps_its_chrome_profile_outside_the_repo():
    text = DRIVER.read_text()
    assert "mkdtempSync" in text and "tmpdir()" in text
    assert "rmSync" in text, "the profile directory must be removed after use"
    assert "pkill" not in text and "killall" not in text


@needs_node
def test_driver_refuses_a_profile_directory_inside_the_repo(tmp_path):
    """A Chrome profile in the repo would hold the tile key; the driver exits before spawning."""
    inside = REPO / ".pytest-tmp-driver-guard"
    env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(inside)}
    done = subprocess.run(
        [node, str(DRIVER), "--base-url", "http://127.0.0.1:1", "--out", str(tmp_path),
         "--only", "session-list.png", "--chrome", "/bin/echo"],
        capture_output=True, text=True, timeout=60, check=False, env=env,
    )
    assert done.returncode == 2
    assert "inside the repository" in done.stderr
    assert not inside.exists()


# --- the orchestrator (D-787) -------------------------------------------------------------

_DB_FLAG = re.compile(r'"--db",\s*db\b')
_DB_FROM_RESOLVER = re.compile(r"\bdb\s*=\s*screenshot_server\.resolve_db\(")


def _serve_db_comes_from_the_resolver(text):
    """Every ``"--db", db`` handed to the launcher is preceded by ``db = ...resolve_db(``."""
    flags = [m.start() for m in _DB_FLAG.finditer(text)]
    sources = [m.start() for m in _DB_FROM_RESOLVER.finditer(text)]
    return bool(flags) and all(any(s < f for s in sources) for f in flags)


def test_seeded_report_has_exactly_summary_query_pqc_in_that_order():
    """D-810: the committed report-run shots read "3 sections", Session summary first."""
    orch = _load("screenshots_under_test", ORCHESTRATOR)
    assert orch.report_sections(7) == [
        {"type": "summary"},
        {"type": "query", "saved_query_id": 7, "heading": "Open and weak networks"},
        {"type": "pqc"},
    ]
    assert "report_sections(saved[" in ORCHESTRATOR.read_text()  # the seed uses it


def test_orchestrator_passes_db_to_the_launcher_only_through_resolve_db():
    text = ORCHESTRATOR.read_text()
    assert _serve_db_comes_from_the_resolver(text)
    # the launcher is started from exactly one place
    assert text.count('SCRIPTS / "screenshot_server.py"') == 1


def test_resolver_check_catches_a_planted_unresolved_db():
    planted = 'cmd = ["x", "screenshot_server.py", "--db", path]\n'
    assert not _serve_db_comes_from_the_resolver(planted)
    assert not _serve_db_comes_from_the_resolver('db = other(path)\ncmd = ["--db", db]\n')


def test_make_screenshots_target_and_guide_point_at_the_tooling():
    makefile = (REPO / "Makefile").read_text()
    assert re.search(r"^screenshots:", makefile, re.MULTILINE)
    assert "screenshots" in makefile.split(".PHONY:")[1].splitlines()[0]
    guide = (REPO / "docs" / "developer.md").read_text()
    assert "make screenshots" in guide
    for tool in ("scripts/screenshots.py", "scripts/screenshot_server.py", "scripts/take_screenshots.mjs"):
        assert tool in guide, tool
    assert "Never commit it" not in guide
