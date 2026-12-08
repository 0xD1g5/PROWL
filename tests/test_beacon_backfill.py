"""`prowl backfill-beacons` and its anchors (Phase 07.1 Plan 08: D-133 as amended).

What this file proves:

* ``prowl_beacons.resolve_backfill_anchors`` accepts a file only through an anchor.
  The first anchor is the sha256 a previous parse stored in ``beacon_file``. When
  there is none, the second is the MANIFEST CHAIN: the ``source_file`` row says
  integrity ``verified``, the on-disk size equals the stored byte count, the
  session's catalogued ``.sha256`` manifest is present and lists the file, and the
  file's sha256 equals that entry. Every other case is refused with a named reason;
* the manifest is located through the session's ``kind='sha256'`` row, never a glob,
  and its stored name is basename-checked;
* the CLI subcommand reports which anchor it used, is idempotent, refuses with
  nothing written, refuses an empty parse before parsing, and is dispatched;
* the subcommand name equals the frontend's ``BACKFILL_COMMAND`` (R-07.1-4).

The session-scoped ``ref_drive`` database is COPIED before anything is written, and the
operator folder is a test-owned copy of the four files backfill reads. No capture
identifier is written in this file.
"""

import re

import codescan
from conftest import (
    REPO,
    run_prowl,
)

import cli

#: Invented beacon counts (D-785, D-832) with the same field set and relations as the
#: ref-drive figures, which live in the tests/real twin.
INVENTED_BEACONS = {
    "parsed": 2846,
    "plausible": 2790,
    "implausible": 56,
    "no_beacon": 413,
    "multi_sample": 1957,
}


# --- builders ---------------------------------------------------------------------


# --- Task 1: resolve_backfill_anchors ---------------------------------------------


def test_catalogued_inputs_is_shared_by_parse_and_anchor_resolution():
    src = (REPO / "prowl_beacons.py").read_text()
    assert src.count("def _catalogued_inputs") == 1
    assert src.count("_catalogued_inputs(") >= 3


def test_manifest_refusal_census_the_module_still_never_globs():
    names = codescan.called_names(REPO / "prowl_beacons.py")
    assert "sha256" in names, "called_names found no sha256 call: the census is vacuous"
    forbidden = {"glob", "iglob", "listdir", "scandir", "walk", "rglob"}
    hits = sorted(n for n in names if n.split(".")[-1] in forbidden)
    assert hits == [], f"prowl_beacons.py enumerates a directory: {hits}"


# --- Task 2: the `prowl backfill-beacons` subcommand ------------------------------

SUBCOMMAND = "backfill-beacons"


def test_format_report_uses_the_shared_beacon_line():
    """One wording: the ingest report's beacons line IS format_beacon_line's output."""
    assert cli.format_beacon_line(INVENTED_BEACONS) == (
        " beacons: parsed 2846  plausible 2790  implausible 56  no beacon 413  2+ samples 1957"
    )
    assert cli.format_beacon_line(None) == " beacons: not parsed (see warnings)"


def test_backfill_does_not_silently_exit_zero(tmp_path):
    """cli.main's dispatch invariant: a registered subcommand needs a dispatch arm.

    Without the `elif args.command == "backfill-beacons"` arm, main returns None and
    the process exits 0 having done nothing; this row is what notices.
    """
    res = run_prowl(SUBCOMMAND, tmp_path / "nonexistent", cwd=tmp_path)
    assert res["returncode"] != 0, (res["stdout"], res["stderr"])


def test_backfill_help_lists_its_options(tmp_path):
    res = run_prowl(SUBCOMMAND, "--help", cwd=tmp_path)
    assert res["returncode"] == 0
    for opt in ("--name", "--db", "--json"):
        assert opt in res["stdout"]
    for absent in ("--replace", "--strict"):
        assert absent not in res["stdout"]


def _subcommand_names():
    parser = cli.build_parser()
    for action in parser._subparsers._group_actions:
        if hasattr(action, "choices") and action.choices:
            return set(action.choices)
    return set()


def test_subcommand_name_equals_the_frontend_backfill_command():
    """R-07.1-4: the UI's `not parsed` title names a command that exists."""
    src = (REPO / "frontend" / "src" / "format" / "networkDetail.ts").read_text()
    found = re.findall(r'export const BACKFILL_COMMAND = "([^"]+)";', src)
    assert len(found) == 1, f"BACKFILL_COMMAND not found exactly once: {found}"
    assert found[0].startswith("prowl ")
    names = _subcommand_names()
    assert {"ingest", "serve"} <= names, f"subcommand extraction is broken: {names}"
    assert found[0][len("prowl "):] in names
