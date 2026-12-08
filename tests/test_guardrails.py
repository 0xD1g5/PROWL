"""Direct tests for the spec §11 guardrails and the ENG-01 module API.

`test_ref_drive_regression.py` catches drift in the ref-drive totals; this file catches
drift in the individual rules that produce them, and names the rule. The five
spec §11 guardrails ENG-07 covers are:

* **Never position from airodump lat/lon** — every sighting's coordinates come
  from the independent gpspipe track (`test_local_csv_time_matches_utc_track`,
  `test_track_window_boundary_ref`, `test_synthetic_positions_come_from_track`).
* **Match both filename variants** — `_kismet.netxml`/`.kismet.netxml` and
  `_log.csv`/`.log.csv` (`test_both_filename_variants_verified`).
* **Skip stub increments** — a `.cap` under `CAP_STUB_BYTES`
  (`test_stub_run_flagged_and_skipped`, `test_stub_threshold_boundary`).
* **Randomized MACs get no vendor lookup** — they get a label
  (`test_randomized_mac_gets_label_not_lookup`, `test_ref_locally_admin_ap_labelled`).
* **Channel -1 is not a channel** — store NULL (`test_parse_channel_boundaries`,
  `test_ref_null_channels`).
* **Times: CSV is local, track is UTC** — normalize on the way in
  (`test_local_csv_time_matches_utc_track`).

Nothing here substitutes a test double for engine behavior: the pure helpers are
the real functions, and the synthetic session folder goes through the real
`ingest_session`, so the discovery globs, manifest mapping, and stub rule under
test are the ones that run in production.
"""

import importlib
import inspect
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import (
    SYNTH_STAMP,
    build_synthetic_folder,
    run_prowl,
)

import cli
import engine
from engine.ingest import band_of, nearest_fix, parse_channel
from engine.oui import OUI

# --- pure-function guardrails (D-11, D-12) ---


def test_randomized_mac_gets_label_not_lookup(tmp_path):
    """A locally administered MAC is labelled before any table access.

    The manuf table below deliberately contains an entry for the locally
    administered prefix `02:00:0C`. The short-circuit in `OUI.lookup` runs
    before the 36/28/24-bit table walk, so that entry can never be returned.
    """
    table = tmp_path / "manuf"
    table.write_text(
        "00:00:0C\tCisco\tCisco Systems, Inc\n"
        "02:00:0C\tBogus\tShould never be returned\n"
    )
    oui = OUI(str(table))

    assert oui.lookup("02:00:0C:11:22:33") == "Locally administered (randomized)"
    assert oui.lookup("06:00:0C:11:22:33") == "Locally administered (randomized)"
    assert oui.lookup("0A:00:0C:11:22:33") == "Locally administered (randomized)"
    # The same table still resolves a globally administered prefix.
    assert oui.lookup("00:00:0C:11:22:33") == "Cisco Systems, Inc"


def test_parse_channel_boundaries():
    """`-1` and `0` are not channels; the 2.4/5 GHz split sits between 14 and 15."""
    assert parse_channel("-1") is None
    assert parse_channel(" -1") is None
    assert parse_channel("0") is None
    assert parse_channel("") is None
    assert parse_channel("abc") is None
    assert parse_channel(None) is None

    assert parse_channel("1") == 1
    assert parse_channel(" 6") == 6
    assert parse_channel("165") == 165

    assert band_of(parse_channel("14")) == "2.4"
    assert band_of(parse_channel("15")) == "5"
    assert band_of(None) == "unknown"


def test_nearest_fix_tie_prefers_earlier():
    """An equidistant fix resolves toward the earlier one, and no index runs past an end."""
    assert nearest_fix([0.0, 4.0], 2.0) == (0, 2.0)
    assert nearest_fix([0.0, 4.0], 2.5) == (1, 1.5)
    assert nearest_fix([10.0], 12.5) == (0, 2.5)
    assert nearest_fix([], 1.0) == (None, None)
    assert nearest_fix([5.0, 6.0], 0.0) == (0, 5.0)


# --- module API (ENG-01: D-01, D-03, D-05, D-06) ---


def test_signatures():
    """The two exported entry points, their parameter names and their defaults (D-01, D-03).

    What this body exercises: both exports are callable, their `inspect.signature`
    parameter lists and defaults are the ones downstream binds to, `__all__` is the
    published pair, an unknown attribute raises AttributeError, and the attribute
    `engine.interpolate` denotes the submodule object.

    It does not cover import-order resolution or the namespace rule that makes the
    old collision impossible. For those two contracts:
    see test_export_resolution_is_import_order_independent
    see test_no_export_name_shadows_a_submodule
    """
    assert callable(engine.ingest_session)
    assert callable(engine.interpolate_positions)

    ing = inspect.signature(engine.ingest_session)
    assert list(ing.parameters) == ["db", "upl", "name", "tz_offset_min"]
    assert ing.parameters["tz_offset_min"].default == -240

    itp = inspect.signature(engine.interpolate_positions)
    assert list(itp.parameters) == ["db", "max_gap", "max_mph", "straight"]
    assert (
        itp.parameters["max_gap"].default,
        itp.parameters["max_mph"].default,
        itp.parameters["straight"].default,
    ) == (120.0, 90.0, 1.6)

    assert engine.__all__ == ["ingest_session", "interpolate_positions"]
    with pytest.raises(AttributeError):
        _ = engine.nonexistent

    # The rename's in-process consequence: the attribute is the module, not a function.
    assert engine.interpolate is importlib.import_module("engine.interpolate")


def test_no_export_name_shadows_a_submodule():
    """No name in `engine.__all__` equals a submodule name, file OR directory.

    The root-cause guard. Names are discovered from the package directory at
    runtime rather than listed, so a submodule added in a later phase whose name
    matches an export fails here on the day it lands.

    Discovery uses `iterdir()`, not `glob("*.py")`: a DIRECTORY is equally a
    submodule and equally binds itself onto the package as an attribute. This
    tree proves it — `engine/data/` is tracked, `import engine.data` yields a
    module, and `type(engine.data)` is `module`, yet neither `glob("*.py")` nor
    `pkgutil.iter_modules` reports it. A file-only guard would therefore stay
    green while a future `engine/interpolate_positions/` package reintroduced
    the exact collision this phase existed to remove.
    """
    pkg = Path(engine.__file__).parent
    stems = {
        entry.stem
        for entry in pkg.iterdir()
        if entry.is_file() and entry.suffix == ".py" and entry.stem != "__init__"
    } | {
        entry.name
        for entry in pkg.iterdir()
        if entry.is_dir() and entry.name != "__pycache__"
    }
    collisions = sorted(set(engine.__all__) & stems)
    assert collisions == [], (
        f"exported names that also name a submodule: {collisions} "
        f"(__all__={sorted(engine.__all__)}, submodules={sorted(stems)})"
    )


def test_export_resolution_is_import_order_independent(tmp_path):
    """Exported names, and the retired name, resolve the same under either import order.

    This process cannot observe the contract: by the time a test runs, conftest
    has already resolved both exports, so the package dict is warm and a cold
    submodule-first resolution is unreachable. One fresh interpreter is therefore
    spawned per (import order x name) from an empty cwd.

    The retired name `engine.interpolate` is covered last, by three rows that are
    NOT three variations of one path — they split on whether the package is warm:

    * `cold-retired-name-first` imports `engine` and immediately asks for the
      attribute. This is the only row that reaches the `__getattr__` branch for
      the name, because that hook fires only when the attribute is ABSENT.
    * `submodule-first` and `export-first-then-submodule` both BIND the submodule
      before the getattr (importing `engine.interpolate` directly, or resolving
      an export, which imports it), so a real attribute already exists and the
      hook is never consulted. They pin the warm path.

    All three must yield the same submodule object. Keeping only the warm rows is
    what let a cold-path `RecursionError` ship once: a `from . import` inside
    `__getattr__` resolves through package getattr and re-enters itself, and no
    warm row can observe that.
    """
    subs = "import engine.ingest, engine.interpolate, engine.oui"
    orders = {
        "submodule-first": (
            "{subs}\n"
            "import engine\n"
            "f = getattr(engine, {n!r})\n"
            "assert callable(f), type(f)\n"
            "assert f is getattr(engine, {n!r})\n"
        ),
        "export-first-then-submodule": (
            "import engine\n"
            "f = getattr(engine, {n!r})\n"
            "{subs}\n"
            "g = getattr(engine, {n!r})\n"
            "assert callable(g), type(g)\n"
            "assert f is g, (f, g)\n"
        ),
    }

    # The retired name is not an export, so it gets its own set of programs:
    # the assertion is submodule identity, not callability.
    retired = {
        # The ONLY order that reaches the `__getattr__` branch for this name.
        # Every other row below binds `engine.interpolate` before the getattr
        # (either by importing the submodule or by resolving an export, which
        # imports it), after which a real attribute exists and `__getattr__` is
        # never consulted. Nothing may warm the package before this getattr.
        "cold-retired-name-first": (
            "import importlib\n"
            "import engine\n"
            "m = getattr(engine, 'interpolate')\n"
            "assert m is importlib.import_module('engine.interpolate'), type(m)\n"
        ),
        "submodule-first": (
            "{subs}\n"
            "import importlib\n"
            "import engine\n"
            "m = getattr(engine, 'interpolate')\n"
            "assert m is importlib.import_module('engine.interpolate'), type(m)\n"
        ),
        "export-first-then-submodule": (
            "import importlib\n"
            "import engine\n"
            "engine.interpolate_positions\n"
            "m = getattr(engine, 'interpolate')\n"
            "{subs}\n"
            "assert m is importlib.import_module('engine.interpolate'), type(m)\n"
            "assert m is getattr(engine, 'interpolate')\n"
        ),
    }

    failures = []
    cases = [(name, orders) for name in engine.__all__] + [("interpolate", retired)]
    for name, templates in cases:
        for order, template in templates.items():
            prog = template.format(subs=subs, n=name)
            proc = subprocess.run(
                [sys.executable, "-W", "error", "-c", prog],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0 or proc.stdout != "" or proc.stderr != "":
                failures.append(
                    f"{order} / engine.{name}: rc={proc.returncode} "
                    f"stdout={proc.stdout.strip()!r} stderr={proc.stderr.strip()!r}"
                )

    assert failures == [], failures
    assert list(tmp_path.iterdir()) == []


def test_import_has_no_side_effects(tmp_path):
    """Importing the submodules prints nothing and writes nothing to the cwd (D-06)."""
    proc = subprocess.run(
        [sys.executable, "-W", "error", "-c",
         "import engine.ingest, engine.interpolate, engine.oui"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout == ""
    assert proc.stderr == ""
    assert list(tmp_path.iterdir()) == []


def test_dash_m_entry_points_run_without_runpy_warning(synthetic_session, tmp_path):
    """Both `-m` entry points run from a foreign cwd, clean of the runpy warning (D-05)."""
    db = synthetic_session["db"]
    ing = subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", "engine.ingest",
         db, str(synthetic_session["folder"]), synthetic_session["name"]],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ing.returncode == 0, ing.stderr
    assert "RuntimeWarning" not in ing.stderr
    assert f"SESSION synth-{SYNTH_STAMP}" in ing.stdout
    assert " runs: 2 stub: 1" in ing.stdout
    assert " files: 10 verified 9 mismatch 0" in ing.stdout
    assert " APs: 3 " in ing.stdout

    itp = subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", "engine.interpolate",
         db, "--max-gap", "60"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert itp.returncode == 0, itp.stderr
    assert "RuntimeWarning" not in itp.stderr
    # The 10-fix, 1 s-spaced synthetic track has no gap over 3 s.
    assert itp.stdout.startswith("gaps: 0 total, 0 interpolated")
    assert "AP estimates:" in itp.stdout


# --- bare -m usage guards (D-41) ---


def test_bare_dash_m_ingest_prints_usage(tmp_path):
    """`python -m engine.ingest` with no positional arguments prints a Usage line to
    stderr, leaves stdout empty, and exits 2 (D-41).

    This fails if the argv-length guard in the `__main__` block is removed or its
    threshold drifts: without it the module raises `IndexError: list index out of
    range` and exits 1, which is what the Phase 1 UAT test 7 deferral recorded at
    `engine/ingest.py:256`. It does NOT cover the `prowl` console script, whose own
    usage behaviour is pinned in `tests/test_cli_ingest.py`.
    """
    proc = subprocess.run(
        [sys.executable, "-m", "engine.ingest"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2, proc.stderr
    assert "Usage:" in proc.stderr
    assert "IndexError" not in proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""


def test_bare_dash_m_interpolate_prints_usage(tmp_path):
    """`python -m engine.interpolate` with no positional arguments prints a Usage line
    to stderr, leaves stdout empty, and exits 2 (D-41).

    This fails if the argv-length guard in the `__main__` block is removed or its
    threshold drifts: without it the module raises `IndexError: list index out of
    range` and exits 1, which is what the Phase 1 UAT test 7 deferral recorded at
    `engine/interpolate.py:95`. It does NOT cover the `prowl` console script, whose
    own usage behaviour is pinned in `tests/test_cli_ingest.py`.
    """
    proc = subprocess.run(
        [sys.executable, "-m", "engine.interpolate"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2, proc.stderr
    assert "Usage:" in proc.stderr
    assert "IndexError" not in proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""


# --- module-entry-point threshold validation (D-41 second half, WR-03) ---


GATE_DISABLING = ("nan", "inf", "0", "-1")
"""The values that DISABLE an interpolation gate rather than tune it (T-02-14).

Every comparison against `nan` is `False`, so `--max-gap nan` interpolates every
gap; `inf` does the same for the length gate; `0` and `-1` reject every gap while
reading as a tuning choice. `0.5` is deliberately ABSENT: it is gate-disabling for
`--straight` only, it is refused by the console script's 1.0 ratio floor alone, and
the module entry point applies the finite-and-positive rule without that floor. See
`test_threshold_validation_agrees_across_entry_points`.
"""


def _interp_db(tmp_path):
    """A real, ingested database for the module entry point to open.

    A nonexistent path would also exit 2 once the parser rejects a value, so a
    rejection measured against a missing database cannot be distinguished from a
    connect failure. Ingesting first removes that ambiguity, and it is what makes
    the tier-count assertion below possible at all.
    """
    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "interp.db"
    engine.ingest_session(str(db), str(folder), "synth")
    return db


def _tier_counts(db):
    """The three `pos_source` tier totals, selected by rule (T-02-09).

    No MAC, coordinate or ESSID is read or written: the query counts rows by tier
    name only, so this helper can never carry a capture identifier into the file.
    """
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT sum(pos_source='track'),sum(pos_source='interp'),"
            "sum(pos_source='none') FROM sighting"
        ).fetchone()
    finally:
        con.close()


def _dash_m_interpolate(db, *args, cwd):
    """`python -m engine.interpolate <db> [args]` as a subprocess, never a shell.

    An argv list with `shell` left at its default, matching `conftest.run_prowl`:
    there is no quoting boundary for a path or a threshold value to cross.
    """
    return subprocess.run(
        [sys.executable, "-m", "engine.interpolate", str(db), *(str(a) for a in args)],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def test_dash_m_interpolate_flag_without_a_value(tmp_path):
    """`--max-gap` with no value prints `needs a value` and exits 2, never raising.

    D-41's first half (plan 02-01) guarded the missing `<db>` POSITIONAL only. The
    flag's VALUE slot stayed unguarded: `args[args.index(flag)+1]` raised
    `IndexError: list index out of range` and exited 1 with a traceback, which is
    the exact failure D-41 records as replaced (WR-03, T-02-31).

    Mutation: reverting `opt` to its one-line form
    `return type(d)(args[args.index(flag)+1]) if flag in args else d` makes this row
    exit 1 with `IndexError` in stderr, failing the return-code, the no-`Traceback`
    and the `needs a value` assertions together.
    """
    db = _interp_db(tmp_path)
    proc = _dash_m_interpolate(db, "--max-gap", cwd=tmp_path)
    assert proc.returncode == 2, proc.stderr
    assert "Traceback" not in proc.stderr
    assert "needs a value" in proc.stderr


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--max-gap", "nan"),
        ("--max-gap", "inf"),
        ("--max-gap", "0"),
        ("--max-gap", "-1"),
        ("--max-implied-mph", "nan"),
        ("--straight", "0"),
        ("--max-gap", "abc"),
    ],
)
def test_dash_m_interpolate_rejects_a_gate_disabling_value(tmp_path, flag, value):
    """A non-numeric, non-finite or non-positive threshold exits 2 AND changes nothing.

    The exit code alone is not enough. A rejection that printed an error and then ran
    the pass anyway would satisfy every return-code assertion while the gate it named
    was disabled (T-02-32), so the run must be shown not to have HAPPENED.

    **Two "nothing happened" assertions, and only one of them has teeth here.** The
    plan for this test predicted that reverting `opt` would leave the `nan` and `inf`
    rows exiting 0 with the tier counts MOVED. That prediction is FALSE on this
    database, and was measured so: `build_synthetic_folder`'s 10 fixes are 1 s apart
    with no gap over 3 s, and all five of its sightings land within the 2.0 s
    positioning window, so the ingested database holds five `pos_source='track'` rows,
    zero `'interp'` and zero `'none'`. `interpolate` only ever upgrades `'none'` rows,
    so NO threshold value -- disabling or not -- can move a count here. The tier-count
    assertion is kept because it is the invariant the threat names and it is nearly
    free, but on its own it cannot fail, which is the one thing worse than no test.

    `proc.stdout == ""` is therefore the assertion that carries this test. The pass
    prints five unconditional lines (`gaps:`, `sightings upgraded`, `sightings now:`,
    the error radius and `AP estimates:`) the moment `interpolate()` returns, so empty
    stdout is positive evidence the rejection happened BEFORE the pass ran, and it
    holds whether or not the database has a movable row.

    Mutation, measured: reverting `opt` to its one-line form
    `return type(d)(args[args.index(flag)+1]) if flag in args else d` makes the `nan`,
    `inf`, `0`, `-1` and `--straight 0` rows exit 0 with five lines on stdout, and the
    `abc` row exit 1 with a `ValueError` traceback. Every row fails -- the six numeric
    rows on the return code and on stdout, the `abc` row on all three assertions.
    """
    db = _interp_db(tmp_path)
    before = _tier_counts(db)
    proc = _dash_m_interpolate(db, flag, value, cwd=tmp_path)
    assert proc.returncode == 2, proc.stderr
    assert "Traceback" not in proc.stderr
    # Positive evidence the pass never ran; see the docstring for why the tier-count
    # assertion below cannot carry this test by itself on this database.
    assert proc.stdout == "", proc.stdout
    assert _tier_counts(db) == before


@pytest.mark.parametrize("value", GATE_DISABLING)
def test_threshold_validation_agrees_across_entry_points(tmp_path, value):
    """Both entry points refuse the SAME `--max-gap` value at the SAME exit code.

    Stated as an equality rather than as two independent facts: the module's exit code
    must equal the console script's, and both must equal `cli.EXIT_USAGE`. Two separate
    "is non-zero" assertions would pass while the two entry points disagreed about
    which code a usage error is, which is what WR-03 found them doing about whether a
    usage error happens at all.

    **Recorded boundary — parity is NOT claimed for `--straight 0.5`.** `cli.py`'s
    `straightness` floors the ratio at 1.0 because a path/chord ratio below 1 is
    geometrically impossible; the module entry point applies only the finite-and-positive
    rule, so `--straight 0.5` is refused by the console script alone. `GATE_DISABLING`
    therefore holds `nan`, `inf`, `0` and `-1` and not `0.5`, and the module's `opt`
    carries the same note. This test must not be read as promising more than that.

    Mutation: reverting `opt` to its one-line form makes the module side exit 0 (or 1 on
    a raise) while the console script still exits 2, so the equality fails on every row.
    """
    module = _dash_m_interpolate(
        _interp_db(tmp_path), "--max-gap", value, cwd=tmp_path
    )
    script = run_prowl(
        "ingest",
        build_synthetic_folder(tmp_path / "script-synth"),
        "--db",
        tmp_path / "script.db",
        "--max-gap",
        value,
        cwd=tmp_path,
    )
    # `run_prowl` returns a mapping, not a CompletedProcess, so the console script's
    # code is read by key -- the one asymmetry between the two invocation helpers.
    assert module.returncode == script["returncode"], (
        f"entry points disagree on --max-gap {value!r}: "
        f"module {module.returncode}, console script {script['returncode']}"
    )
    assert module.returncode == cli.EXIT_USAGE


# --- module-entry-point glob operand validation (OT-01, D-41 third half) ---


MODULE_OPERAND_REFUSALS = (
    ("folder", "decoy[A]"),
    ("folder", "decoy*"),
    ("folder", "decoy?"),
    ("name", "*"),
    ("name", "?"),
    ("name", "["),
    ("name", "sub/decoyA"),
    ("name", ".."),
)
"""Operand values BOTH entry points must refuse, as `(operand, value)` pairs (OT-01).

`glob` expands magic in EVERY path component, so the `folder` rows redirect the six
discovery globs at a DIFFERENT directory, and the `name` rows widen the
`{upl}/{name}-*.meta` glob onto another session's `.meta`. The two classes are
deliberately different and the set records why: a `folder` is a PATH, so `/`, `\\`, `.`
and `..` are legitimate in one and appear here only as `name` rows. The `name` rows
cover the whole `cli.validate_session_name` rule -- the metacharacter class, a path
separator and `..` -- not only the metacharacter class, so parity for that operand is
total rather than partial.

**One value is EXCLUDED, and the reason was measured rather than assumed: the EMPTY
name.** The module refuses it (module 2) and `prowl ingest` ACCEPTS it (console script 0),
because `name` is a mandatory third positional here while `--name` is an optional flag and
`cli.py`'s `args.name if args.name else derive_name(args.folder)` reads `--name ''` as
ABSENT -- it derives the name from the folder's `.meta` and ingests. That is a difference
between a positional and a flag, not a difference in the validation rule, so the empty
string is pinned module-side only by `test_module_empty_name_operand_is_refused`. This is
the same shape of exclusion `GATE_DISABLING` had to make for `0.5`, and it is recorded in
three places: here, in `engine/ingest.py`'s `__main__` comment, and in
`test_operand_validation_agrees_across_entry_points`'s docstring.
"""


def _dash_m_ingest(db, folder, name, cwd):
    """`python -m engine.ingest <db> <folder> <name>` as a subprocess.

    An argv LIST with no shell (T-01-16 / AR-07): a folder path carrying `*` or `[` has
    no quoting boundary to cross, so the metacharacter reaches the module as the literal
    operand byte the guard is about, not as something a shell already expanded.
    """
    return subprocess.run(
        [sys.executable, "-m", "engine.ingest", str(db), str(folder), str(name)],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _module_db_state(db):
    """`(session rows, source_file count)` for a database the module may never have made.

    **A missing file IS zero rows, and that is stated so the zero is not read as
    vacuous.** Both new operand guards `raise SystemExit(2)` before `ingest_session` is
    called, and `ingest_session` is what opens sqlite3, so on a refusal the file is never
    created at all. The two tables are looked up in `sqlite_master` rather than assumed,
    so a database that exists without a schema also reports zero instead of raising an
    `OperationalError` that a reader might mistake for a swallowed query.
    """
    if not os.path.exists(db):
        return [], 0
    con = sqlite3.connect(str(db))
    try:
        present = {
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        rows = (
            con.execute("SELECT session_key, name FROM session").fetchall()
            if "session" in present
            else []
        )
        files = (
            con.execute("SELECT count(*) FROM source_file").fetchone()[0]
            if "source_file" in present
            else 0
        )
        return rows, files
    finally:
        con.close()


def test_module_folder_operand_glob_is_refused(tmp_path):
    """The security audit's own reproduction: a literal `decoy[A]` beside a populated
    `decoyA` is refused by `python -m engine.ingest` at exit 2 with nothing ingested.

    Measured BEFORE the OT-01 fix, on this exact input: the module exited **0** and wrote
    one session row whose name was the requested `decoyA` with **ten** `source_file` rows
    -- ten capture files read out of the SIBLING directory, under the requested identity,
    with no warning -- while `prowl ingest` on the same operands exited 2 and wrote
    nothing. That is the project's core value inverted: a session whose bytes came from a
    directory the operator did not name.

    `glob` resolves magic in every path component, so `{upl}/*.meta` with `upl` ending
    `decoy[A]` is matched against the filesystem as a CHARACTER CLASS and selects the
    sibling `decoyA`. `os.path.isdir` passes for the literal directory, which is why
    existence checking never caught this.

    A zero here is not vacuous: see `_module_db_state` for why a missing database file is
    the expected shape of "nothing ingested" rather than a hidden error.
    """
    build_synthetic_folder(tmp_path / "decoyA", name="decoyA")
    literal = tmp_path / "decoy[A]"
    literal.mkdir()
    db = tmp_path / "ot01-folder.db"
    proc = _dash_m_ingest(db, literal, "decoyA", cwd=tmp_path)
    assert proc.returncode == cli.EXIT_USAGE, proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""
    # The refusal must name the OPERAND, not only the exit code: the metacharacter class
    # and the realpath-resolved folder, so a relative path cannot hide which directory
    # would have been read (T-02-02).
    assert "glob metacharacter" in proc.stderr
    assert "'['" in proc.stderr
    assert os.path.realpath(literal) in proc.stderr
    assert _module_db_state(db) == ([], 0)


def test_module_name_operand_glob_is_refused(tmp_path):
    """`python -m engine.ingest <db> <folder> '*'` is refused at exit 2, so no row can
    exist whose `session_key` does not belong to its `name`.

    The invariant protected is the one `test_session_key_belongs_to_its_name` asserts, and
    the module path could violate it: `session_key_for` globs `{upl}/{name}-*.meta`, finds
    no `.meta` matching the pattern, falls through to returning `name`, and -- measured
    before the fix -- the row landed with the `session_key` the folder's own `.meta`
    declared while `name` stayed `'*'`. Exit 0, ten source files, and a session whose key
    and name disagree. That is Phase 1's `T-01-02` / `AR-01` harm verbatim, at the entry
    point `cli.py`'s `validate_session_name` never covered.
    """
    folder = build_synthetic_folder(tmp_path / "decoyA", name="decoyA")
    db = tmp_path / "ot01-name.db"
    proc = _dash_m_ingest(db, folder, "*", cwd=tmp_path)
    assert proc.returncode == cli.EXIT_USAGE, proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""
    assert "glob metacharacter" in proc.stderr
    assert _module_db_state(db) == ([], 0)


@pytest.mark.parametrize(
    ("operand", "value"),
    MODULE_OPERAND_REFUSALS,
    ids=[
        "folder-bracket",
        "folder-star",
        "folder-question",
        "name-star",
        "name-question",
        "name-bracket",
        "name-slash",
        "name-dotdot",
    ],
)
def test_operand_validation_agrees_across_entry_points(tmp_path, operand, value):
    """Both entry points refuse the SAME operand value at the SAME exit code.

    Stated as an equality, never as two independent "is non-zero" facts: the module's code
    must equal the console script's, and both must equal `cli.EXIT_USAGE`.

    **What the equality catches that the weak form does not, measured rather than
    predicted.** This plan predicted the weak two-independent-non-zero form would PASS with
    the folder guard removed. That prediction is FALSE and was measured so: with the guard
    removed the module exits 0, which is not non-zero, so the weak form fails those rows
    too. The mutation the weak form genuinely cannot see is a refusal at the WRONG CODE --
    with both `raise SystemExit(2)` changed to `SystemExit(1)` the weak form passes all
    eight rows while this equality fails every one of them. A usage error that reports 1
    collides with `EXIT_DATA_QUALITY`, which under D-35 means "landed, with warnings": a
    wrapper script would read a refused ingest as a session that landed. That is why the
    equality is load-bearing and not stylistic.

    **Recorded boundary -- parity is NOT claimed for an EMPTY name.** Measured on this tree:
    the module exits 2 and the console script exits 0, because `name` is a mandatory
    positional here while `--name` is an optional flag that `cli.py` reads as ABSENT when it
    is empty, deriving the name from the folder instead. A positional-vs-flag difference,
    not a rule difference. `MODULE_OPERAND_REFUSALS` therefore excludes `""`, which is
    pinned module-side only by `test_module_empty_name_operand_is_refused`; the engine
    comment and that set's docstring carry the same note. This test must not be read as
    promising more.
    """
    good = build_synthetic_folder(tmp_path / "decoyA", name="decoyA")
    for literal in ("decoy[A]", "decoy*", "decoy?"):
        (tmp_path / literal).mkdir(exist_ok=True)
    folder, name = (tmp_path / value, "decoyA") if operand == "folder" else (good, value)
    module_db = tmp_path / "module.db"
    module = _dash_m_ingest(module_db, folder, name, cwd=tmp_path)
    script = run_prowl(
        "ingest", folder, "--db", tmp_path / "script.db", "--name", name, cwd=tmp_path
    )
    # `run_prowl` returns a mapping, not a CompletedProcess, so the console script's code
    # is read by key -- the one asymmetry between the two invocation helpers.
    assert module.returncode == script["returncode"], (
        f"entry points disagree on {operand}={value!r}: "
        f"module {module.returncode}, console script {script['returncode']}"
    )
    assert module.returncode == cli.EXIT_USAGE
    assert _module_db_state(module_db) == ([], 0)


def test_module_empty_name_operand_is_refused(tmp_path):
    """An EMPTY `name` positional is refused by `python -m engine.ingest` at exit 2.

    Pinned module-side only, and deliberately outside
    `test_operand_validation_agrees_across_entry_points`: `prowl ingest --name ''` exits
    **0**, because `--name` is an optional flag and `cli.py`'s
    `args.name if args.name else derive_name(args.folder)` reads an empty one as ABSENT and
    derives the name from the folder's `.meta`. Both behaviours are correct for their own
    operand shape -- there is no "absent" for a mandatory positional -- so this is a
    positional-vs-flag difference, not a hole in either validator. Measured, not assumed:
    module 2, console script 0.

    The rule mirrored is `cli.validate_session_name`'s FIRST clause, `if not name`, which
    would otherwise be the one part of that function with no module-side counterpart.
    """
    folder = build_synthetic_folder(tmp_path / "decoyA", name="decoyA")
    db = tmp_path / "ot01-empty.db"
    proc = _dash_m_ingest(db, folder, "", cwd=tmp_path)
    assert proc.returncode == cli.EXIT_USAGE, proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""
    assert "is empty" in proc.stderr
    assert _module_db_state(db) == ([], 0)


def test_module_legitimate_operands_still_ingest(tmp_path):
    """The positive arm (T-02-13): a legitimate three-positional invocation still works.

    Without this, every refusal assertion above is satisfied by a `__main__` that refuses
    everything -- the denial-of-service shape of the same guard. Three observables, so the
    arm cannot be passed by a guard that merely exits 0: the code, the `SESSION` line the
    report prints only once `ingest_session` has RETURNED, and exactly one `session` row
    with capture files behind it. Measured: replacing both guards with an unconditional
    refusal turns all three red.
    """
    folder = build_synthetic_folder(tmp_path / "decoyA", name="decoyA")
    db = tmp_path / "ot01-ok.db"
    proc = _dash_m_ingest(db, folder, "decoyA", cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("SESSION ")
    rows, files = _module_db_state(db)
    assert len(rows) == 1
    # Selected by rule, never by literal: the key must belong to the name that was asked
    # for, which is the invariant the refusal tests above protect from the other side.
    key, name = rows[0]
    assert name == "decoyA"
    assert key == "decoyA" or key.startswith("decoyA-")
    assert files > 0


def test_second_ingest_of_same_session_key_is_rejected(synthetic_session):
    """A repeat ingest of the SAME session_key fails loudly and doubles nothing.

    D-19 made `schema.sql` idempotent (`IF NOT EXISTS` throughout), so the second
    `executescript` no longer collides and a second *different* session accumulates
    into the same database. The collision is now `session.session_key`'s UNIQUE
    constraint, raised by the first INSERT in `ingest_session` before any file work
    and on a connection that is discarded without `commit()`, so the database is
    left untouched. The CLI-level reject/replace policy on top of this is covered by
    `tests/test_cli_ingest.py` (ENG-05), and multi-session accumulation by that
    file's D-22 accumulation test. What matters here is that rows are never
    silently doubled.
    """
    db = synthetic_session["db"]
    folder = str(synthetic_session["folder"])
    engine.ingest_session(db, folder, synthetic_session["name"])

    with pytest.raises(sqlite3.IntegrityError):
        engine.ingest_session(db, folder, synthetic_session["name"])

    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT count(*) FROM session").fetchone()[0] == 1
        assert con.execute("SELECT count(*) FROM sighting").fetchone()[0] == 5
    finally:
        con.close()


def test_empty_folder_returns_zeroed_stats(tmp_path):
    """An empty session folder yields zeroed stats instead of a division crash."""
    folder = tmp_path / "empty"
    folder.mkdir()
    db = str(tmp_path / "e.db")

    s = engine.ingest_session(db, str(folder), "nothing")
    assert s["session_key"] == "nothing"
    assert (
        s["runs"], s["stub_runs"], s["files"], s["files_verified"], s["files_mismatch"],
        s["gps_fixes"], s["aps"], s["clients"], s["sightings"], s["positioned_track"],
        s["pct_track"], s["ap_estimates"],
    ) == (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0, 0)
    assert s["security"] == {}

    i = engine.interpolate_positions(db)
    assert (
        i["gaps"], i["gaps_used"], i["upgraded"], i["sightings"], i["track"],
        i["pct_track"], i["ap_estimates"],
    ) == (0, 0, 0, 0, 0, 0.0, 0)

    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT has_track FROM session").fetchone()[0] == 0
    finally:
        con.close()


# --- file-level guardrails through the real ingest_session (D-13, D-14) ---


def test_stub_run_flagged_and_skipped(synthetic_stats):
    """A stub `.cap` marks its run and its whole increment is never parsed.

    `synth-02.csv` carries one AP row whose BSSID appears nowhere in `-01`, so
    that BSSID's absence from `ap`/`ap_session` proves the CSV was skipped
    outright rather than merely deduplicated by `INSERT OR REPLACE`.

    The BSSID is read out of the folder that was actually ingested rather than
    written here as a literal, so no capture identifier lives in this file.
    """
    con = synthetic_stats["con"]
    stats = synthetic_stats["stats"]

    assert con.execute(
        "SELECT run_key, cap_bytes, is_stub FROM run ORDER BY run_key"
    ).fetchall() == [("synth-01", 4096, 0), ("synth-02", 10, 1)]
    assert stats["stub_runs"] == 1

    # The stub increment's CSV is CRLF, leading blank line, AP header, then
    # exactly one AP data row. Take field 0 of the row after the AP header.
    rows = (synthetic_stats["folder"] / "synth-02.csv").read_bytes().split(b"\n")
    header = next(i for i, r in enumerate(rows) if r.startswith(b"BSSID,"))
    stub_bssid = rows[header + 1].split(b",")[0].decode().strip().upper()
    # Fail loudly on a parse slip instead of silently counting an empty string.
    assert re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", stub_bssid), stub_bssid

    assert (
        con.execute(
            "SELECT count(*) FROM ap WHERE bssid=?", (stub_bssid,)
        ).fetchone()[0]
        == 0
    )
    assert (
        con.execute(
            "SELECT count(*) FROM ap_session WHERE bssid=?", (stub_bssid,)
        ).fetchone()[0]
        == 0
    )
    assert (
        con.execute(
            "SELECT count(*) FROM sighting s JOIN run r ON r.id=s.run_id "
            "WHERE r.run_key='synth-02'"
        ).fetchone()[0]
        == 0
    )

    assert stats["sightings"] == 5
    assert stats["aps"] == 3
    assert stats["clients"] == 2


def test_both_filename_variants_verified(synthetic_stats):
    """Underscore names on disk verify against dot-variant manifest names."""
    con = synthetic_stats["con"]
    stats = synthetic_stats["stats"]

    assert con.execute(
        "SELECT filename, kind, integrity FROM source_file "
        "WHERE filename IN ('synth-01_kismet.netxml','synth-01_log.csv','synth-02_log.csv') "
        "ORDER BY filename"
    ).fetchall() == [
        ("synth-01_kismet.netxml", "netxml", "verified"),
        ("synth-01_log.csv", "logcsv", "verified"),
        ("synth-02_log.csv", "logcsv", "verified"),
    ]
    assert (stats["files"], stats["files_verified"], stats["files_mismatch"]) == (10, 9, 0)

    # The manifest never lists itself, so it is the one and only not_listed row.
    assert con.execute(
        "SELECT filename, kind FROM source_file WHERE integrity='not_listed'"
    ).fetchall() == [(f"synth-{SYNTH_STAMP}.sha256", "sha256")]
    assert (
        con.execute(
            "SELECT count(*) FROM source_file WHERE integrity='no_manifest'"
        ).fetchone()[0]
        == 0
    )


def test_synthetic_positions_come_from_track(synthetic_stats):
    """Every sighting is positioned from the track; airodump's 0.000000 never lands.

    The sliced `log.csv` rows carry airodump's own `0.000000,0.000000`
    coordinates. Those columns are read only as a diagnostic; `lat`/`lon` come
    from the gpspipe fix at the sighting's epoch (spec §2).

    The expected pair is read back out of `gps_fix` through the sighting join
    rather than written here as a literal, so no capture coordinate lives in
    this file. The `0.000000` values named above are airodump's own all-zero
    columns, not capture data.
    """
    con = synthetic_stats["con"]

    # The one track position every sighting must carry, taken from the track.
    expected = con.execute(
        "SELECT g.lat, g.lon FROM sighting s "
        "JOIN gps_fix g ON g.session_id=s.session_id AND g.t_utc=s.t_utc LIMIT 1"
    ).fetchone()

    assert (
        con.execute(
            "SELECT count(*) FROM sighting WHERE pos_source='track' AND pos_dt_s=0.0"
        ).fetchone()[0]
        == 5
    )
    assert (
        con.execute(
            "SELECT count(*) FROM sighting s "
            "JOIN gps_fix g ON g.session_id=s.session_id AND g.t_utc=s.t_utc "
            "WHERE s.lat=g.lat AND s.lon=g.lon"
        ).fetchone()[0]
        == 5
    )
    assert con.execute("SELECT DISTINCT lat, lon FROM sighting").fetchall() == [
        expected
    ]
    assert (
        con.execute(
            "SELECT count(*) FROM sighting WHERE lat=0.0 OR lon=0.0"
        ).fetchone()[0]
        == 0
    )

    assert synthetic_stats["stats"]["pct_track"] == 100.0
    # Exactly one of the three ap_session rows carries an estimate, so "the only
    # AP with an estimated position" names that row without naming its address.
    assert con.execute(
        "SELECT est_lat, est_lon, est_method FROM ap_session "
        "WHERE est_lat IS NOT NULL"
    ).fetchall() == [(*expected, "strongest_sighting")]


# --- interruption boundary (EDGE-04) ---
