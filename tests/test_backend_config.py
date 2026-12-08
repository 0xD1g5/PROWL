"""Unit tests for `backend/config.py`: confinement, provenance and the startup db path.

The subject of this file is D-43's confinement check, and the reason it needs its own
file rather than a few rows in `test_prowl_guards.py` is that confinement is a
*different* check from the glob guard, not a stronger version of it. `_UNSAFE_FOLDER`
deliberately permits `/`, `\\` and `..` because a path legitimately contains them, so
`validate_folder` does not and cannot close traversal. Two checks, two failure modes,
two test files.

Nothing here reads `fixtures/` or the real capture root. Every path is built under the
test's own `tmp_path` via `build_capture_root`, per the rule `conftest.py` records: a
test that MUTATES -- and every row here creates directories, and one creates a symlink
-- calls the builder with its own `tmp_path` so a destructive run can never reach
another test's tree.
"""

import ast
import inspect
import os
import pathlib
import subprocess
import sys

import codescan
import pytest
from conftest import build_capture_root

import backend
from backend import config
from backend.config import (
    STAGING_DIRNAME,
    confine_to_capture_root,
    resolve_capture_root,
    startup_db_path,
)
from prowl_guards import GuardError, validate_folder

REPO = pathlib.Path(__file__).resolve().parent.parent
"""The repository root, anchored on this file the way `codescan.REPO` is.

Never on the process working directory: `pytest` may be invoked from anywhere, and a
repository anchor that moved with the cwd would make the provenance test below assert
something different depending on where it ran.
"""


# ---------------------------------------------------------------------------
# The positive arm comes FIRST, deliberately.
#
# A purely negative confinement suite passes against a function that refuses
# everything, which is the same shape as the defect the suite exists to catch. The
# accepting rows are what make the refusing rows mean something.
# ---------------------------------------------------------------------------


def test_a_folder_inside_the_root_is_accepted_and_returned_resolved(tmp_path):
    """The ordinary case: a capture folder directly under the root is accepted.

    The return value is asserted to be `os.path.realpath` of the input, not merely
    truthy: the function returns the resolved form precisely so a caller that passed
    confinement cannot re-resolve it differently and act on a path the check never saw.
    """
    root = build_capture_root(tmp_path)
    folder = root / "drive-01"
    folder.mkdir()

    assert confine_to_capture_root(str(folder), str(root)) == os.path.realpath(folder)


def test_a_dotdot_path_that_lands_inside_the_root_is_accepted(tmp_path):
    """`..` is not this check's business -- resolution is.

    `<root>/a/../b` spells a traversal and resolves to `<root>/b`, which is inside the
    root, so confinement accepts it. That is the two-checks-two-failure-modes property
    stated as a test: `confine_to_capture_root` neither accepts nor refuses on glob
    metacharacters or on the presence of `..`, and `validate_folder` neither accepts
    nor refuses on where a path resolves to.
    """
    root = build_capture_root(tmp_path)
    (root / "a").mkdir()
    (root / "b").mkdir()
    spelled = root / "a" / ".." / "b"

    assert confine_to_capture_root(str(spelled), str(root)) == os.path.realpath(root / "b")


def test_a_staging_prefix_sibling_inside_the_root_is_accepted(tmp_path):
    """`<root>/.stagingx` is a legitimate capture folder and must be ACCEPTED.

    The `.staging` clause's own anti-vacuity arm, and the one that gives it a
    `startswith`-sensitive failure mode of its own. Measured: with both clauses
    rewritten as `str.startswith`, every refusal row except `prefix-sibling` and
    `suffix-sibling` stayed GREEN -- including `staging-subtree`, because a prefix test
    happens to refuse a genuine child too. A refusal row cannot distinguish the two
    forms here; only an ACCEPTANCE row can, because `startswith` is wrong in the other
    direction as well and would refuse this folder.

    The recorded phase-02 finding applies: each arm needs its own isolating mutation.
    Deleting the clause outright reddens `staging-subtree`; rewriting it as a prefix
    test reddens this one. Neither mutation reddens both.
    """
    root = build_capture_root(tmp_path)
    sibling = root / f"{STAGING_DIRNAME}x"
    sibling.mkdir()

    assert confine_to_capture_root(str(sibling), str(root)) == os.path.realpath(sibling)


def test_the_two_checks_have_two_failure_modes(tmp_path):
    """A folder can pass one check and fail the other, in both directions.

    The composition claim, measured rather than asserted in prose: a glob-bearing
    directory INSIDE the root passes confinement and is refused by `validate_folder`,
    while a clean path OUTSIDE the root passes `validate_folder` and is refused by
    confinement. Neither guard closes the other's obligation.
    """
    root = build_capture_root(tmp_path)
    globby = root / "brack[A]"
    globby.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()

    assert confine_to_capture_root(str(globby), str(root)) == os.path.realpath(globby)
    with pytest.raises(GuardError):
        validate_folder(str(globby))

    assert validate_folder(str(outside)) == str(outside)
    with pytest.raises(GuardError):
        confine_to_capture_root(str(outside), str(root))


# ---------------------------------------------------------------------------
# The refusal rows.
# ---------------------------------------------------------------------------


def _outside_entirely(root, tmp_path):
    target = tmp_path / "elsewhere" / "x"
    target.mkdir(parents=True)
    return target


def _prefix_sibling(root, tmp_path):
    """`<root>-evil/x` -- the row `startswith` passes and `is_relative_to` refuses."""
    target = root.parent / f"{root.name}-evil" / "x"
    target.mkdir(parents=True)
    return target


def _suffix_sibling(root, tmp_path):
    """`<root>x/y` -- the second row of the same measured table."""
    target = root.parent / f"{root.name}x" / "y"
    target.mkdir(parents=True)
    return target


def _symlink_hop(root, tmp_path):
    """A real symlink INSIDE the root pointing at a directory outside it.

    Refused only because `realpath` ran on the TARGET side: the spelling is confined
    and the target is not.
    """
    outside = tmp_path / "outside-the-root"
    outside.mkdir()
    link = root / "hop"
    os.symlink(outside, link)
    return link


def _staging_subtree(root, tmp_path):
    """`<root>/.staging/<uuid>` -- inside the root by construction (D-50)."""
    target = root / STAGING_DIRNAME / "00000000-0000-0000-0000-000000000000"
    target.mkdir(parents=True)
    return target


REFUSAL_ROWS = [
    pytest.param(_outside_entirely, id="outside-entirely"),
    pytest.param(_prefix_sibling, id="prefix-sibling"),
    pytest.param(_suffix_sibling, id="suffix-sibling"),
    pytest.param(_symlink_hop, id="symlink-hop"),
    pytest.param(_staging_subtree, id="staging-subtree"),
]


@pytest.mark.parametrize("build", REFUSAL_ROWS)
def test_confinement_refuses_the_row(build, tmp_path):
    """Every refusal row raises `GuardError(operand="folder")` naming both paths.

    The `ids=` are explicit so a failure names the row rather than a builder's repr.
    That matters most for `prefix-sibling` and `suffix-sibling`, which differ only in
    one character of the directory name and would otherwise be indistinguishable in a
    failure report.

    Both RESOLVED paths must appear in the message for T-02-02's reason, carried over
    from the guards: a relative path in a refusal message cannot show which directory
    was actually meant, and confinement's message has two paths to get wrong, not one.
    """
    root = build_capture_root(tmp_path)
    target = build(root, tmp_path)

    with pytest.raises(GuardError) as excinfo:
        confine_to_capture_root(str(target), str(root))

    assert excinfo.value.operand == "folder"
    message = str(excinfo.value)
    assert os.path.realpath(target) in message
    assert os.path.realpath(root) in message


def test_the_staging_refusal_reads_differently_from_the_outside_the_root_refusal(
    tmp_path,
):
    """The two confinement failures carry DISTINCT messages.

    Asserted by inequality, not by grepping for a word, for the reason
    `_has_glob_metacharacter`'s docstring already records about the two operand
    messages it backs: two different failures sent to the same wording send the
    operator to the wrong remedy, and a word-match assertion stays green when one
    message is edited into the other.

    The two failures are genuinely different situations. Outside the root means the
    server does not serve that directory at all. Inside `.staging` means the directory
    IS under the server's root and belongs to the upload route -- which is the harm
    Pitfall 8 measured: against a concurrent upload, a folder-route caller naming
    `<root>/.staging/<uuid>` reads another request's in-flight bytes under a
    caller-chosen identity, and against a completed-but-not-torn-down directory it is
    a second ingest of the same bytes.
    """
    root = build_capture_root(tmp_path)
    outside = _outside_entirely(root, tmp_path)
    staged = _staging_subtree(root, tmp_path)

    with pytest.raises(GuardError) as outside_info:
        confine_to_capture_root(str(outside), str(root))
    with pytest.raises(GuardError) as staged_info:
        confine_to_capture_root(str(staged), str(root))

    assert str(outside_info.value) != str(staged_info.value)


def test_the_staging_refusal_takes_no_bypass_parameter():
    """`confine_to_capture_root` accepts exactly `folder` and `root` (D-50).

    A bypass flag is how a guard comes to cover one caller and not another, which is
    the defect class D-50 names outright. Staging lives INSIDE the capture root
    precisely so the check is uniform across both routes and needs no exception: the
    upload route reaches its own staging directory by construction, because the server
    builds that path itself rather than confining a caller-supplied one.

    Asserted over the signature rather than over behaviour, because behaviour cannot
    see a parameter nobody passed yet.
    """
    params = list(inspect.signature(confine_to_capture_root).parameters)

    assert params == ["folder", "root"], (
        f"confine_to_capture_root takes {params}; a third parameter is a bypass"
        " surface unless proven otherwise (D-50)"
    )


def test_a_nul_bearing_folder_does_not_raise_value_error_out_of_confinement(tmp_path):
    """A `\\u0000` in the folder produces no `ValueError` from this function.

    03-03 measured the hole this closes: `os.path.realpath` `lstat`s its argument and
    raises `ValueError: embedded null character in path` on exactly the input
    `_UNSAFE_FOLDER`'s `\\x00` member exists to refuse. `cli.py` never reaches it --
    `execve` refuses a NUL in argv -- but a JSON request body carries `\\u0000`, and
    this module is on the path that receives one.

    Confinement does not claim the refusal: `validate_folder` owns the NUL operand and
    names it. What this asserts is that confinement raises `GuardError` or returns,
    never `ValueError`, whichever side of the root the NUL path lands on.
    """
    root = build_capture_root(tmp_path)
    hostile = str(root / "a\x00b")

    try:
        confine_to_capture_root(hostile, str(root))
    except GuardError:
        pass
    except ValueError as exc:  # pragma: no cover - the regression this pins
        pytest.fail(f"confinement leaked an os-level ValueError: {exc}")

    with pytest.raises(GuardError) as excinfo:
        validate_folder(hostile)
    assert excinfo.value.operand == "folder"


# ---------------------------------------------------------------------------
# Structure: the checks that behaviour cannot see.
# ---------------------------------------------------------------------------


def test_startswith_is_absent_from_the_module_ast():
    """No `startswith` call anywhere in `backend/config.py`.

    Measured, and the reason the whole confinement family exists in this shape:

    ==========================  ===============================  ==================
    candidate                   `.startswith('/captures')`       `is_relative_to`
    ==========================  ===============================  ==================
    `/captures/x`               True                             True
    `/captures-evil/x`          **True**                         **False**
    `/capturesx`                **True**                         **False**
    ==========================  ===============================  ==================

    Asserted over the AST rather than over source text so a docstring or comment that
    NAMES `startswith` -- this module's does, at length, because the measurement is
    the deliverable -- cannot flip the assertion. `ast` cannot see a comment at all and
    a docstring holds no `Call` node, so prose is absent from the result for free.

    **The name census alone is not enough, and that is measured, not feared.** The
    `startswith` mutation this file was written against was written the natural way,
    as `str(real).startswith(str(real_root))` -- a call on a CALL, which `_dotted`
    reports as ABSENT rather than guessing at a name, exactly as its docstring says it
    will. `scoped_calls` therefore stayed silent and this criterion stayed GREEN
    against the very mutation it exists to catch. The attribute walk below is what
    closed that: it asks whether the ATTRIBUTE `startswith` appears at all, whatever
    the receiver's shape, and it is still blind to prose for the same reason.
    """
    called = {site.name for site in codescan.scoped_calls("backend/config.py")}

    assert "startswith" not in called
    assert not any(name and name.endswith(".startswith") for name in called)

    tree = ast.parse(pathlib.Path(REPO / "backend" / "config.py").read_text())
    attributes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "startswith"
    ]
    assert attributes == [], (
        "backend/config.py reaches for .startswith at line(s)"
        f" {[node.lineno for node in attributes]}; a string prefix cannot tell a child"
        " from a sibling that merely shares the root's name"
    )


def test_confinement_calls_realpath_and_is_relative_to():
    """The two primitives the confinement claim rests on are actually called.

    `called_names` reports an `Attribute` call by its FULL dotted chain, so the name
    here is `real.is_relative_to` and not a bare `is_relative_to` -- measured, and
    asserted in the measured form rather than by a suffix match, because pinning the
    receiver is strictly more than pinning the method.

    `scoped_calls` is what counts the two `is_relative_to` calls: `called_names` is a
    SET and both calls share the receiver `real`, so it reports ONE name for the
    outside-the-root clause and the `.staging` clause together. A criterion built on
    the set alone would stay green if the `.staging` clause were deleted.
    """
    names = codescan.called_names("backend/config.py")

    assert "os.path.realpath" in names
    assert "real.is_relative_to" in names
    assert "cli.resolve_db_path" in names

    relative_calls = [
        site
        for site in codescan.scoped_calls("backend/config.py")
        if site.name == "real.is_relative_to"
    ]
    assert len(relative_calls) == 2, (
        "expected two is_relative_to calls -- the outside-the-root clause and the"
        f" .staging clause -- found {len(relative_calls)}"
    )


def test_backend_resolves_inside_the_repo():
    """`backend.__file__` resolves inside THIS repository, from a FOREIGN cwd.

    A PyPI distribution named `backend` EXISTS (measured: HTTP 200), and setuptools'
    `_EditableFinder` is APPENDED to `sys.meta_path` -- the measured order is
    `BuiltinImporter`, `FrozenImporter`, `PathFinder`, `_EditableFinder` -- so
    `PathFinder` consults site-packages FIRST and such a distribution would WIN the
    import, silently, with every test in this suite still green against somebody
    else's code. `prowl_guards` renamed its way around the same hazard; `backend` is
    named by spec section 4 and cannot, so the name is pinned by this measurement.

    The subprocess is not ceremony. The repo root is NOT on `sys.path` under the
    editable install -- measured: the `.pth` adds no path and the finder resolves only
    what is in `MAPPING` -- but an in-process import during a pytest run started from
    the repo root can be satisfied by the empty-string cwd entry instead, which would
    make this assertion pass even with `backend` absent from `MAPPING` and therefore
    absent from a built wheel. Running from `tmp_path` removes that rescue. The
    in-process assertion is kept too: it is what catches the shadowing case.
    """
    resolved = pathlib.Path(backend.__file__).resolve()
    assert resolved == (REPO / "backend" / "__init__.py").resolve(), (
        f"backend resolved to {resolved}, not to the repository's own package;"
        " a site-packages distribution is shadowing it"
    )

    proc = subprocess.run(
        [sys.executable, "-c", "import backend, backend.config; print(backend.__file__)"],
        cwd=str(pathlib.Path(__file__).resolve().parent.parent.parent),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"import backend failed from a foreign cwd: {proc.stderr}"
    from_foreign_cwd = pathlib.Path(proc.stdout.strip()).resolve()
    assert from_foreign_cwd == (REPO / "backend" / "__init__.py").resolve(), (
        f"from a foreign cwd backend resolved to {from_foreign_cwd}; the editable"
        " install's MAPPING is missing the package, so it would be absent from a"
        " built wheel"
    )


# ---------------------------------------------------------------------------
# Configuration: the capture root and the startup database path.
# ---------------------------------------------------------------------------


def test_the_capture_root_is_explicit_configuration_never_the_cwd(monkeypatch):
    """`$PROWL_CAPTURE_ROOT` > the documented default, and the default is not `.`.

    The precedence is `$PROWL_DB`'s on purpose (D-33, reused by D-48): an operator who
    has configured one already knows how to configure the other, and
    docs/user-guide.md#configuration already documents `$PROWL_DB`.

    The second assertion is the load-bearing one. A default of `.` would make every
    relative folder a caller could name confine trivially, and `confine_to_capture_root`
    would be a no-op wherever the server happened to be started -- green because it is
    vacuous. The default is a NAMED subdirectory.
    """
    monkeypatch.setenv("PROWL_CAPTURE_ROOT", "/srv/captures")
    assert resolve_capture_root() == "/srv/captures"

    monkeypatch.delenv("PROWL_CAPTURE_ROOT", raising=False)
    default = resolve_capture_root()
    assert default == config.DEFAULT_CAPTURE_ROOT
    assert pathlib.Path(default) != pathlib.Path(".")
    assert pathlib.Path(default).name != ""

    assert resolve_capture_root("/explicit") == "/explicit"


def test_the_startup_db_path_is_cli_resolve_db_path(monkeypatch):
    """The D-33 precedence, unchanged, obtained by CALLING `cli.resolve_db_path` (D-48).

    Reused rather than reimplemented so there is exactly one precedence in this
    project and a change to it cannot reach the CLI and miss the API. That the call is
    real, and not a copy that happens to agree today, is asserted over the AST in
    `test_confinement_calls_realpath_and_is_relative_to`.

    `resolve_db_path`'s docstring declines to sandbox the path because "this is a
    single-user local tool operating on the operator's own files" -- true of an
    argument the operator typed, false of a field that arrived over HTTP. The
    structural test that no route declares a `db` parameter lands with the routes in
    plan 03-13; what this file can pin is that the startup resolution takes no
    argument at all.
    """
    monkeypatch.delenv("PROWL_DB", raising=False)
    assert startup_db_path() == os.path.join(".", "prowl.db")

    monkeypatch.setenv("PROWL_DB", "/tmp/x.db")
    assert startup_db_path() == "/tmp/x.db"

    assert list(inspect.signature(startup_db_path).parameters) == []
