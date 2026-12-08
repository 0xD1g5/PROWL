"""Unit tests for `prowl_guards`, at the module the rules now live in (D-42).

Every other test of these rules in this suite drives them through a SUBPROCESS --
`run_prowl` or `python -m engine.ingest` -- because what those tests are about is
an entry point's exit code and its `--json` contract. That is the right shape for
them and the wrong shape for this file: a subprocess can only ever show that
*something* refused the operand, never which operand the refusal named, and D-45
exists precisely so a record can name the operand rather than only the sink. These
tests call the guards in-process and assert `GuardError.operand` by equality.

Nothing here reads `fixtures/`. Every folder and every `.meta` is built by hand in
`tmp_path`: a guard unit test needs a path with a `*` in it, not a capture, and
slicing the real capture for one would put capture-derived values in reach of a
file that has no use for them.
"""

import os
import pathlib

import pytest

import prowl_guards
from prowl_guards import (
    GuardError,
    reconcile_session_identity,
    validate_folder,
    validate_session_name,
)

REPO = pathlib.Path(__file__).resolve().parent.parent
"""The repository root, anchored on this file the way `codescan.REPO` is.

Never on the process working directory: `pytest` may be invoked from anywhere,
and a repository anchor that moved with the cwd would make the provenance test
below assert something different depending on where it ran.
"""

STAMP = "20260101-000000"
"""A syntactically valid `-YYYYmmdd-HHMMSS` stamp that is not any real capture's.

It has to *look* like a stamp because `reconcile_session_identity`'s `name-` prefix
rule is what is under test, and it must not be a capture's because no tracked file
in this repository may carry a capture-derived value.
"""


# --- folder: the glob-metacharacter class (CR-01 / T-02-23) -----------------


@pytest.mark.parametrize(
    "hostile",
    ["star*dir", "q?dir", "brack[A]", "nul\x00dir"],
    ids=["star", "question", "bracket", "nul"],
)
def test_folder_operand_refuses_the_whole_metacharacter_class(tmp_path, hostile):
    """Each member of `_UNSAFE_FOLDER` is refused, naming the `folder` operand.

    Parametrized one row per character rather than written as one test over the
    class, so a failure names the character that regressed instead of reporting
    that "the folder guard" broke. The NUL row is the one that is not a glob
    metacharacter at all: it is in the class so a NUL path raises `GuardError`
    here instead of surfacing as an `os`-level `ValueError` from inside the
    engine, and without its own row a rewrite that dropped `\\x00` from the
    pattern would leave the other three green.

    The ABSOLUTE path must be IN the message (T-02-02): a relative path must
    never be able to hide which directory the globs would have resolved to. The
    expectation is derived from `tmp_path`'s OWN realpath rather than from the
    guard's -- `os.path.realpath` on the whole target raises
    `ValueError: embedded null character` for the NUL row, which is how that row
    found the bug `prowl_guards._named_path` now records: the realpath inside the
    refusal MESSAGE raised the very `os`-level error the `\\x00` member of
    `_UNSAFE_FOLDER` was added to pre-empt, so a NUL folder was refused by a
    `ValueError` and not by a `GuardError` at all. `tmp_path` holds no symlink
    component below its own root, so its realpath joined with the basename is the
    absolute path either way.

    Matched as a `repr`, because the message interpolates the path with `!r` --
    which is what makes a trailing space or a control character in a folder name
    visible to the operator reading it, and which is also why the NUL row would
    not match the raw string: `repr` escapes it to `\\x00` in the message.
    """
    target = str(tmp_path / hostile)
    expected_absolute = os.path.join(os.path.realpath(str(tmp_path)), hostile)

    with pytest.raises(GuardError) as excinfo:
        validate_folder(target)

    assert excinfo.value.operand == "folder", (
        f"validate_folder refused {hostile!r} but named operand"
        f" {excinfo.value.operand!r}. D-45 exists so a record names the operand;"
        " an operand that goes silently wrong is the failure this asserts against"
    )
    assert repr(expected_absolute) in str(excinfo.value), (
        f"the message for {hostile!r} does not carry {expected_absolute!r};"
        " a relative path could then hide which directory the globs would"
        " actually have resolved to (T-02-02)"
    )
    assert excinfo.value.session_key is None, (
        "validate_folder invented a session_key; only"
        " reconcile_session_identity has a session identity to name"
    )


@pytest.mark.parametrize(
    "legitimate",
    ["sub/dir", "sub\\dir", "./dir", "../dir", "a.b.dir"],
    ids=["slash", "backslash", "dot", "dotdot", "dots-in-name"],
)
def test_folder_operand_accepts_a_path(legitimate):
    """`/`, `\\`, `.` and `..` are ACCEPTED in a folder -- it is a PATH.

    This is the positive arm, and it is not decoration: every refusal assertion
    above is satisfied by a guard that refuses everything, and a folder rule that
    reused `_UNSAFE_NAME`'s character class would refuse every ordinary relative
    folder argument while passing all four rows above.

    It is also the reason D-43's confinement check is a SEPARATE composed check
    and not a replacement for this one. `validate_folder` does not and cannot
    close traversal: `../dir` passes here deliberately, because refusing it would
    refuse the operator's own legitimate relative paths. Anything that reads this
    guard as covering traversal is reading the CR-01 mistake back into the record
    one operand further on.
    """
    assert validate_folder(legitimate) == legitimate


# --- name: the whole validate_session_name rule (D-40) ---------------------


@pytest.mark.parametrize(
    "hostile",
    [
        "",
        "*",
        "?",
        "[",
        "]",
        "a/b",
        "a\\b",
        "a\x00b",
        f"a{os.sep}b",
        ".",
        "..",
        "-lead",
    ],
    ids=[
        "empty",
        "star",
        "question",
        "open-bracket",
        "close-bracket",
        "slash",
        "backslash",
        "nul",
        "os-sep",
        "dot",
        "dotdot",
        "leading-dash",
    ],
)
def test_name_operand_refuses_every_clause_of_the_rule(hostile):
    """One row per clause of `validate_session_name`, all naming `name`.

    The rows cover all three clauses, not only the character class: the empty
    name, the `*?[]/\\`+NUL class, `os.sep` (and `os.altsep` where the platform
    has one -- on POSIX it is `None` and the backslash row stands alone), `.`,
    `..` and a leading `-`. A partial list would let a rewrite that kept only the
    metacharacter class pass while `--name ..` walked back out of the capture
    root, which `glob` follows.

    No `os.path.realpath` assertion here, and that asymmetry with the folder rows
    is deliberate: a session name is not a path and has no filesystem location to
    resolve. The message names the operand and the allowed character set, which
    is the remedy a name can have.
    """
    with pytest.raises(GuardError) as excinfo:
        validate_session_name(hostile)

    assert excinfo.value.operand == "name", (
        f"validate_session_name refused {hostile!r} but named operand"
        f" {excinfo.value.operand!r}"
    )


def test_name_operand_accepts_what_the_project_produces():
    """The positive arm: the shapes `build_synthetic_folder` and ref-drive produce.

    Without it every assertion above holds for `raise GuardError` as the whole
    function body. Letters, digits, `-`, `_` and `.` are the set the refusal
    message names as allowed, so this is that message asserted from the other
    side rather than a second opinion about it.
    """
    for legitimate in ("wanted", "north-quay-loop", "a_b", "v1.2", "keepme"):
        assert validate_session_name(legitimate) == legitimate


def test_altsep_is_refused_where_the_platform_has_one():
    """`os.altsep` is refused too, on the platforms that define it.

    Skipped rather than asserted-away on POSIX, where `os.altsep` is `None`: a
    row that silently degraded to testing nothing would report this rule as
    covered on every platform while covering it on none.
    """
    if not os.altsep:
        pytest.skip(f"os.altsep is {os.altsep!r} on this platform")

    with pytest.raises(GuardError) as excinfo:
        validate_session_name(f"a{os.altsep}b")

    assert excinfo.value.operand == "name"


# --- session identity: the .meta-declared session_id (CR-04 / T-02-24) -----


def _mislabeled_folder(tmp_path, declared):
    """A folder whose only interesting property is the `session_id` it declares.

    Built by hand, not sliced from `fixtures/`: `reconcile_session_identity` is
    handed the derived key directly by its caller, so what this needs is a real
    directory for `os.path.realpath` to resolve and nothing else.
    """
    folder = tmp_path / "capture"
    folder.mkdir(exist_ok=True)
    (folder / f"other-{STAMP}.meta").write_text(
        f"session_id={declared}\n", encoding="utf-8"
    )
    return str(folder)


@pytest.mark.parametrize(
    "declared",
    ["keepme-" + STAMP, "unrelated", "wanted2"],
    ids=["another-sessions-key", "bare-foreign-name", "name-with-no-separator"],
)
def test_identity_that_does_not_belong_to_the_name_is_refused(tmp_path, declared):
    """A `.meta` key that neither equals `name` nor begins with `name-` is refused.

    The `wanted2` row is the one that would pass a naive `startswith(name)`: it
    begins with `wanted` and belongs to a different session. The rule is
    `name` exactly, or the `name-` prefix WITH its separator, and that row is
    what tells the two apart.

    `session_key` must be reachable on the exception: `cli.py` echoes it into the
    `--json` error object so a test can assert on parsed JSON rather than on
    prose (D-03), and a `GuardError` that dropped it would silently turn that
    object back into a message to scrape.
    """
    folder = _mislabeled_folder(tmp_path, declared)

    with pytest.raises(GuardError) as excinfo:
        reconcile_session_identity(folder, "wanted", declared)

    assert excinfo.value.operand == "session_id", (
        "the refused operand is the capture's .meta-declared session_id, not"
        f" --name; naming {excinfo.value.operand!r} sends the operator to the"
        " wrong remedy"
    )
    assert excinfo.value.session_key == declared
    message = str(excinfo.value)
    assert os.path.realpath(folder) in message
    assert ".meta" in message, (
        "the message must name the .meta as the remedy: it is the file the"
        " operator has to correct"
    )
    assert "--name is NOT the remedy" in message, (
        "the message must explicitly reject --name as a remedy -- re-targeting"
        " discovery at a mislabeled folder finds no .meta and yields an EMPTY"
        " session rather than a correctly labelled one"
    )


@pytest.mark.parametrize(
    "declared",
    ["", "a*b", "a/b"],
    ids=["empty", "metacharacter", "separator"],
)
def test_unusable_identity_is_refused_by_the_charset_clause(tmp_path, declared):
    """An empty or glob-bearing `session_id` is refused before ownership is asked.

    This value becomes `session.session_key`, so it has to be a usable identity
    whether or not it belongs to the name. Kept as its own test because the two
    clauses fail under different mutations: removing the ownership clause leaves
    these three green, and removing this one leaves the three above green.
    """
    folder = _mislabeled_folder(tmp_path, declared or "empty")

    with pytest.raises(GuardError) as excinfo:
        reconcile_session_identity(folder, "wanted", declared)

    assert excinfo.value.operand == "session_id"
    assert excinfo.value.session_key == declared
    assert "session.session_key" in str(excinfo.value)


@pytest.mark.parametrize(
    "declared",
    ["wanted", "wanted-" + STAMP],
    ids=["equal-to-the-name", "name-prefixed"],
)
def test_consistent_identity_passes_and_is_returned(tmp_path, declared):
    """The positive arm: the two shapes this project actually produces.

    Equality covers the legacy folder with no `.meta` at all, where
    `session_key_for` falls through to returning `name` itself; the `name-<stamp>`
    prefix covers everything `build_synthetic_folder` and the real capture write.
    Between them there is no shape this repository produces that the rule refuses,
    which is the claim that makes the guard safe to run on BOTH ingest paths
    rather than only under `--replace`.
    """
    folder = _mislabeled_folder(tmp_path, declared)

    assert reconcile_session_identity(folder, "wanted", declared) == declared


def test_a_nul_bearing_folder_is_refused_by_a_guard_error_in_both_guards():
    """A NUL in the `folder` argument raises `GuardError`, never `ValueError`.

    Its own test rather than a row, because it pins a fix rather than a rule and
    the two guards fail it independently. Measured during this plan: both
    `validate_folder` and `reconcile_session_identity` called `os.path.realpath`
    INSIDE their refusal message, and `realpath` `lstat`s its argument, so a
    NUL-bearing folder raised `ValueError: embedded null character in path` from
    inside the guard before the `GuardError` was ever constructed. That is the
    exact failure mode `_UNSAFE_FOLDER`'s comment claims the `\\x00` member
    pre-empts, arriving one layer earlier than the engine instead of being closed.

    `reconcile_session_identity` is asserted with an OWNERSHIP failure, not a
    charset one, so the NUL reaches the message through the second raise site too
    -- a fix applied to only the first would leave this half red.

    Unreachable from `cli.py`, and that is the point: `execve` refuses an argv
    element containing NUL, so the CLI boundary was immune by accident of its
    transport. A JSON request body is not, which is why this rule had to leave the
    boundary that happened to be safe.
    """
    hostile = "a\x00b"

    with pytest.raises(GuardError) as folder_err:
        validate_folder(hostile)
    assert folder_err.value.operand == "folder"

    with pytest.raises(GuardError) as identity_err:
        reconcile_session_identity(hostile, "wanted", "unrelated")
    assert identity_err.value.operand == "session_id"
    assert identity_err.value.session_key == "unrelated"


# --- the class relationship and the module's provenance ---------------------


def test_guard_error_is_unrelated_to_cli_error_in_both_directions():
    """Neither exception class subclasses the other, asserted both ways (T-03-26).

    D-54 maps a `GuardError` to a 4xx -- the caller supplied something this
    project refuses -- and a `cli.CliError` from `check_schema_version` or
    `session_position_counts` to a 500, because that one is a STRUCTURAL failure
    of the server's own database. A shared base class, in either direction, would
    let one `except` arm catch both and present the server's broken database as
    the caller's mistake. Asserted in both directions because one direction alone
    is satisfied by the other relationship existing.
    """
    import cli

    assert not issubclass(GuardError, cli.CliError)
    assert not issubclass(cli.CliError, GuardError)


def test_guard_error_stringifies_to_the_message_alone():
    """`str(GuardError)` carries no operand prefix.

    Every message assertion in this suite matches against the text `cli.py`
    prints, which is `f"prowl: {e}"`. An operand prefix would change that text at
    every call site at once, so the operand is an ATTRIBUTE and never part of the
    message. The anti-vacuity half is the `operand` assertion: the operand must
    really be set, or "not in the message" is true of it for the wrong reason.
    """
    e = GuardError("the message", operand="folder")

    assert e.operand == "folder"
    assert str(e) == "the message"


def test_prowl_guards_is_not_shadowed_by_a_site_packages_distribution():
    """`prowl_guards.__file__` resolves inside THIS repository.

    The name is the mitigation and this assertion is the proof, because the name
    alone cannot be one. Measured: `setuptools`' `_EditableFinder` is APPENDED to
    `sys.meta_path`, after `PathFinder` -- the order is `BuiltinImporter`,
    `FrozenImporter`, `PathFinder`, `_EditableFinder` -- so a distribution in
    site-packages owning a colliding top-level name WINS the import and the
    editable finder is never consulted. A PyPI package named `guards` exists
    (HTTP 200), as does one named `backend` (HTTP 200); `prowl-guards` returns
    404, which is why the module is named `prowl_guards` and not `guards`.

    404 today is not a guarantee for tomorrow, and that is exactly what this test
    is for: if someone later publishes `prowl-guards`, or if a dependency vendors
    a module by that name, the guards this project's three entry points call stop
    being the guards in this repository and this assertion goes red on the day it
    happens -- rather than the day a hostile operand reaches a glob.

    The interpreter matters here more than anywhere else in the suite, because
    interpreter provenance IS this test's subject: `/opt/homebrew/bin/python3` is
    3.14.7 and `/usr/bin/python3` is 3.9.6, so a bare `pytest` resolves outside
    the project venv and would be asserting about a different `sys.path`
    entirely. Run it as `.venv/bin/python -m pytest`.
    """
    resolved = pathlib.Path(prowl_guards.__file__).resolve()

    assert resolved.is_relative_to(REPO), (
        f"prowl_guards resolved to {resolved}, which is outside {REPO}."
        " A site-packages distribution is shadowing the repository's module, so"
        " cli.py and the API are now calling somebody else's guards"
    )
    assert resolved == (REPO / "prowl_guards.py").resolve(), (
        f"prowl_guards resolved to {resolved}, inside the repository but not to"
        f" {REPO / 'prowl_guards.py'}"
    )
