"""Bind the docs to the CLI and the HTTP surface they document (WR-07).

Phase 12 (2026-10-07, D-315/D-316): the README became a landing page and the content
these checks read moved into the docs. The binding moved with it, and each check is
bound to ONE home file, never a union: the CLI options and the exit-code table are
read from docs/user-guide.md, the served paths from docs/api.md. Every floor below is
kept. (Older prose in this docstring says "README"; read it as that home file.)

WR-07's real failure mode is not the paragraph that was missing -- plan 02-11 wrote
that -- it is the ABSENCE of anything that notices when the paragraph goes stale. The
README's flag list and the parser in ``cli.py`` are two lists that must agree, and
nothing before this module observed the drift. The phase's own README defect set is
what drift looks like here: WR-06 (a rule D-19 had deleted, still stated), IN-07 (a
Python floor ``pyproject.toml`` contradicted), IN-08 (a fixture called committed four
sections after the README explained it is not), and the five embedded suite figures
D-39 removed. Each was written true and went stale silently.

So the option list is DERIVED from ``prowl <subcommand> --help`` at runtime -- for
``ingest`` and, since plan 05-11, for ``serve`` -- and never restated here: a future
phase that adds a flag and forgets the docs turns this red, which no
grep over prose can do -- a grep over README text is satisfied by the very sentence it
is checking.

What these tests deliberately do NOT check: that the DESCRIPTION beside each flag in
the README is CORRECT. Presence of an option string is mechanically checkable;
accuracy of the prose about it is not, and claiming otherwise would be the same
overreach as a criterion satisfied by its own documentation.
"""

import re

from conftest import REPO, run_prowl

import cli

# The single home file for each binding (D-316).
CLI_HOME = REPO / "docs" / "user-guide.md"
API_HOME = REPO / "docs" / "api.md"

# The only option name written down in this module, and it is an EXCLUSION: `--help`
# is argparse's own and is not part of the documented ingest surface.
HELP_OPTION = "--help"

# Anti-vacuity floor for the derived set. Without it a regex that matched nothing
# would make the membership assertion trivially true. `prowl ingest` accepts nine long
# options besides `--help`; the bound is a floor, not an equality, so adding a tenth
# does not fail here -- it fails on the README membership check below, which is the
# failure this module exists to produce.
# RAISED by plan 17-05: --force (D-412)
MIN_INGEST_OPTIONS = 10

# The SAME floor, kept SEPARATELY for `serve`, and the separation is the whole
# point. `prowl serve` accepts five long options besides `--help` -- measured off
# `build_parser()`, not assumed. A SINGLE shared floor would be satisfied by
# `ingest`'s nine even if the `serve` extraction returned the empty set, so the
# vacuous case this floor exists to catch would sail through on the other
# subcommand's count. Like the bound above it is a floor, not an equality: a sixth
# `serve` flag does not fail here, it fails on the README membership check, which
# is the failure this module exists to produce.
MIN_SERVE_OPTIONS = 5

# The same floor for `prowl backfill-beacons` (07.1-08), measured off its `--help`:
# `--name`, `--db` and `--json` besides `--help`. Kept separate for the reason the
# `serve` floor is: ingest's nine would satisfy a shared floor over an empty set.
MIN_BACKFILL_OPTIONS = 3

# The same floor for `prowl launch` (16-03), measured off its `--help`: `--db`,
# `--port`, `--static-dir` and `--capture-root` besides `--help`.
MIN_LAUNCH_OPTIONS = 4

# The same floor for `prowl restore` (17-07), measured off its `--help`: `--list`,
# `--latest` and `--db` besides `--help`.
MIN_RESTORE_OPTIONS = 3

# The same floor for `prowl doctor` (22-04), measured off `prowl doctor --help`: `--db`
# and `--json` besides `--help`.
MIN_DOCTOR_OPTIONS = 2

LONG_OPTION = re.compile(r"--[a-z][a-z0-9-]+")


def _documented_options(subcommand, tmp_path):
    """Return the sorted long options `prowl <subcommand> --help` advertises."""
    res = run_prowl(subcommand, HELP_OPTION, cwd=tmp_path)
    assert res["returncode"] == 0, res["stderr"]
    found = set(LONG_OPTION.findall(res["stdout"])) - {HELP_OPTION}
    return sorted(found)


def _assert_readme_documents(subcommand, floor, section, tmp_path):
    """Every long option `prowl <subcommand>` accepts appears in `docs/user-guide.md`.

    The floor is asserted BEFORE the membership check and against the caller's
    own constant, never against a shared one: the assertion below is a claim over
    a derived set, and an empty derived set makes it trivially true.
    """
    options = _documented_options(subcommand, tmp_path)
    assert len(options) >= floor, (
        f"only {len(options)} long options were parsed out of `prowl {subcommand}"
        f" --help` ({options}) -- fewer than the {floor} the CLI is known to"
        " accept, so the extraction itself is broken and this test would pass"
        " vacuously"
    )
    text = CLI_HOME.read_text()
    missing = [opt for opt in options if opt not in text]
    assert not missing, (
        f"`prowl {subcommand} --help` accepts {missing}, and docs/user-guide.md does"
        f" not mention them. Document each one in the '{section}' section (WR-07)."
    )


def test_readme_documents_every_ingest_option(tmp_path):
    """Every long option the CLI accepts appears in `docs/user-guide.md`.

    Mutation: delete the `--replace` mention from `docs/user-guide.md` and this fails with
    `--replace` named in the assertion message, which is the point of listing the
    missing options rather than asserting a boolean -- the failure tells the next
    developer exactly which flag to document.

    The option list comes from the help TEXT, not from argparse's private
    attributes: the help text is the public surface, and it is what an operator
    reads, so a flag that exists but is hidden from `--help` is not a documented
    flag either.
    """
    _assert_readme_documents(
        "ingest", MIN_INGEST_OPTIONS, "Ingesting a session", tmp_path
    )


def test_readme_documents_every_serve_option(tmp_path):
    """The same binding for `prowl serve` (V-22).

    A separate test rather than a parametrize case so that a failure NAMES the
    subcommand that drifted in the node id itself, which is what a CI log shows
    before anyone opens the traceback.

    Adding `serve` to this module did not break the ingest test, and that was the
    reason to write this one: `--host`, `--port`, `--static-dir`, `--capture-root`
    and `serve`'s own `--db` had no README binding at all, so their documentation
    could go stale exactly as WR-06, IN-07 and IN-08 did, with nothing watching.

    Mutation, measured: delete the `--static-dir` mention from `docs/user-guide.md` and
    this fails with `--static-dir` named in the assertion message while the
    ingest test stays green. Second mutation: make the extraction return the
    empty set and this fails on `MIN_SERVE_OPTIONS` -- which the ingest test's
    own floor would NOT have caught, since nine is greater than five.
    """
    _assert_readme_documents("serve", MIN_SERVE_OPTIONS, "Serving the app", tmp_path)


def test_readme_states_the_exit_code_contract():
    """Each D-35 constant and its value share one line of `docs/user-guide.md`.

    The values are read through ``getattr(cli, name)`` rather than written here, so a
    future re-tiering of the codes in ``cli.py`` fails at this assertion instead of
    drifting away from the documentation silently.

    Two mutations: swapping two values in the README's exit-code table fails the
    same-line assertion (the name is then on a line carrying the wrong number), and
    re-tiering a constant in ``cli.py`` without touching the README fails it the same
    way from the other side.

    This test needs no ``tmp_path``: it runs no subprocess and writes nothing. It
    reads ``docs/user-guide.md`` and the imported module's own constants, nothing else.
    """
    lines = CLI_HOME.read_text().splitlines()
    unpaired = []
    for name in ("EXIT_OK", "EXIT_DATA_QUALITY", "EXIT_USAGE"):
        value = str(getattr(cli, name))
        if not any(
            name in line and value in line and line.lstrip().startswith("|")
            for line in lines
        ):
            unpaired.append(f"{name}={value}")
    assert not unpaired, (
        f"docs/user-guide.md ('Exit codes') has no markdown table row carrying both the name and the value"
        f" of {unpaired}. The exit-code contract is what scripts branch on, so each"
        " constant and its integer must sit on one row together (WR-07 / D-35)."
    )


# ---------------------------------------------------------------------------
# The HTTP surface (plan 03-17), appended to the CLI bindings above for the
# reason the module docstring gives: the README's endpoint list and the app's
# route table are two lists that must agree, and nothing else observes drift.
#
# The endpoint paths are DERIVED from the application's own route table at
# runtime and are never restated in this file -- a grep of this module for any
# one of the three route paths finds nothing, and that is correct. (This comment
# deliberately does not quote a path to say so: a comment asserting its own
# absence would be the first thing to falsify it.) A future phase that adds a
# fourth route and forgets the README turns this red, which no grep over prose
# can do.
#
# What these deliberately do NOT check: that the METHOD, the description or the
# status-code prose beside each endpoint in the README is CORRECT. Presence of a
# path string is mechanically checkable; accuracy of the prose about it is not,
# and claiming otherwise would be exactly the overreach this module's docstring
# already warns against -- a criterion satisfied by its own documentation.
# ---------------------------------------------------------------------------

# Anti-vacuity floor for the derived route set, in the style of
# `MIN_INGEST_OPTIONS` above. Without it, a subtraction that removed everything
# would make the membership assertion trivially true. The application defines
# three routes of its own; the bound is a floor, not an equality, so a fourth
# route does not fail HERE -- it fails on the README membership check below,
# which is the failure this test exists to produce.
MIN_APPLICATION_ROUTES = 3


def _application_route_paths():
    """Return the sorted paths this application defines, framework routes removed.

    The framework's own routes (``/openapi.json``, and ``/docs`` / ``/redoc``
    when they are enabled) are removed by DIFFERENCE against a bare ``FastAPI``
    built the same way, rather than by an exclusion list naming them. An
    exclusion list would be one more place a path is written down, and the whole
    point of this test is that no path is written down here.
    """
    from fastapi import FastAPI

    from backend.app import create_app

    framework = {getattr(r, "path", None) for r in FastAPI(docs_url=None, redoc_url=None).routes}
    ours = {getattr(r, "path", None) for r in create_app().routes} - framework
    return sorted(p for p in ours if p)


def test_readme_documents_every_api_endpoint():
    """Every path the application serves appears in `docs/api.md`.

    Mutation, measured for plan 03-17: registering a fourth route in
    ``backend/app.py`` and leaving the README alone fails here with that path
    named in the assertion message -- listing the missing paths rather than
    asserting a boolean is what tells the next developer which endpoint to
    document.

    The paths come from ``app.routes`` rather than from the source text of
    ``backend/app.py``, because the route table is what the server actually
    answers on; a path spelled in a string constant that is never registered is
    not an endpoint, and a registered one is, however it was spelled.
    """
    paths = _application_route_paths()
    assert len(paths) >= MIN_APPLICATION_ROUTES, (
        f"only {len(paths)} application routes were derived from the route table"
        f" ({paths}) -- fewer than the {MIN_APPLICATION_ROUTES} the application is"
        " known to define, so the extraction itself is broken and this test would"
        " pass vacuously"
    )
    text = API_HOME.read_text()
    missing = [path for path in paths if path not in text]
    assert not missing, (
        f"the application serves {missing}, and docs/api.md does not mention them."
        " Document each one in docs/api.md (WR-07): the docs"
        " endpoint list and the app's route table are two lists that must agree."
    )


def test_readme_documents_every_backfill_beacons_option(tmp_path):
    """The same binding for `prowl backfill-beacons` (07.1-08).

    The floor is exactly the measured option count, so an extraction that found
    nothing (or only some of them) fails before the README check can pass vacuously.
    """
    _assert_readme_documents(
        "backfill-beacons", MIN_BACKFILL_OPTIONS, "Backfilling beacon data", tmp_path
    )


def test_readme_documents_every_launch_option(tmp_path):
    """The same binding for `prowl launch` (16-03)."""
    _assert_readme_documents("launch", MIN_LAUNCH_OPTIONS, "The PROWL app", tmp_path)


def test_readme_documents_every_restore_option(tmp_path):
    """The same binding for `prowl restore` (17-07)."""
    _assert_readme_documents(
        "restore", MIN_RESTORE_OPTIONS, "Restoring a snapshot", tmp_path
    )


def test_readme_documents_every_doctor_option(tmp_path):
    """The same binding for `prowl doctor` (22-04)."""
    _assert_readme_documents(
        "doctor", MIN_DOCTOR_OPTIONS, "Checking for empty Kismet sessions", tmp_path
    )
