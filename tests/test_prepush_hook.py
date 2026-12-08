"""``scripts/hooks/pre-push``'s CONTENT scanner, asserted as a scanner.

**Why this module exists.** Phase 04 review finding WR-01 found three tracked files
-- ``README.md``, ``backend/app.py`` and ``backend/queries.py`` -- each writing down
the drive's location: the capture's city in plain text, and its latitude and
longitude rounded to one decimal place. All three passed the hook, because its
coordinate arm required SIX or more decimals. Rounding the value did not remove the
disclosure; it removed the scanner's ability to see it. A scanner that only sees
unrounded coordinates gives false assurance, which is worse than no scanner, so the
arm was widened and this module is what keeps it widened.

**No coordinate is written down here either, and that is the point of the fixture
dependency.** The subject strings below are the ones that were REMOVED from those
three files, and they are rebuilt at RUNTIME from the ingested ``gps_fix`` table --
rounded exactly as the removed prose had rounded them -- so this file asserts over
the real disclosure without spelling it. That is the hook's own standing advice,
quoted in its refusal message: derive the value at runtime. The city name is not
reconstructed at all: a place name has no shape, no scanner can see one, and the
only control over it is review.

**The regexes are READ OUT OF THE HOOK, never retyped.** A test carrying its own
copy of the pattern asserts that the copy works and says nothing about the file that
runs on push -- and the two would drift the first time either was edited. The
extraction is asserted non-empty, and each arm is identified by its own shape, so a
hook whose patterns were deleted fails here rather than passing over an empty
derivation.

**Every figure asserted is a count or a boolean.** No MAC, no ESSID, no place.
"""

import os
import pathlib
import re
import shutil
import subprocess
import tempfile

import pytest
from hookarms import content_arms

REPO = pathlib.Path(__file__).resolve().parent.parent
HOOK = REPO / "scripts" / "hooks" / "pre-push"

#: How each arm is TOLD APART from the others by its own STRUCTURE rather than by
#: its position in the file -- reordering the ``-e`` flags must not silently
#: re-point any assertion below at a different pattern. The MAC arm is the one
#: spelling a hex character class; of the two coordinate arms, the one matching a
#: SINGLE decimal number carries one ``\.`` and the one matching a PAIR carries two.
#: Keying on the repetition counts instead would make an edit to a count look like a
#: different arm, which is how a mutation goes green by re-pointing the derivation.
MAC_ARM = "A-Fa-f"
DECIMAL_POINT = r"\."

#: How many ``-e`` patterns guard 2 carries. Asserted exactly: a NEW arm is a real
#: change to what the hook can see and must be reviewed here, and a MISSING arm is
#: the regression this module exists to catch.
EXPECTED_ARMS = 3


#: Shapes that are NOT coordinates and must not be reported, each drawn from a real
#: line of this repo's own tracked records. Every one of them was matched by the
#: obvious widening -- a bare ``[0-9]{1,3}\\.[0-9]+`` pair -- and is what forced the
#: arm to require the sign be preceded by neither a digit nor a letter.
NOT_COORDINATES = (
    "pytest-9.1 pluggy-1.6 pygments-2.21",
    "packaging-26.3 prowl-0.1",
    "3.11-vs-3.14",
    "`2.5` admits the straightness-2.128",
    "ruff-0.16.1",
)

#: The files WR-01 named. The pair arm must report nothing in any of them, now and
#: from now on: this is the standing half of the finding, and the arm above is only
#: the half that makes it visible on push.
WR_01_FILES = ("README.md", "backend/app.py", "backend/queries.py")


#: The extraction lives in ``tests/hookarms.py`` so the documentation scans read the
#: same definition; the alias keeps this module's tests and docstrings unchanged.
_content_arms = content_arms


def _arm(arms, decimal_points):
    """The one coordinate arm carrying ``decimal_points`` decimal points.

    Asserted UNIQUE on the way out: two arms of the same structure, or none, means
    the derivation is no longer pointing at the pattern the caller thinks it is, and
    a row that silently scanned a different regex would be green about nothing.
    """
    found = [
        a
        for a in arms
        if MAC_ARM not in a and a.count(DECIMAL_POINT) == decimal_points
    ]
    assert len(found) == 1, (
        f"{len(found)} of guard 2's arms carry {decimal_points} decimal point(s),"
        f" expected exactly 1: {arms}"
    )
    return found[0]


@pytest.fixture(scope="module")
def arms():
    """Guard 2's patterns, with the anti-vacuity arm asserted FIRST."""
    found = _content_arms()
    assert len(found) == EXPECTED_ARMS, (
        f"guard 2 of {HOOK} carries {len(found)} content patterns, not"
        f" {EXPECTED_ARMS}: {found}. Either an arm was deleted -- in which case the"
        " hook now sees less than this module asserts it sees -- or one was added"
        " and belongs under review here"
    )
    return found


def test_the_content_scanner_carries_both_a_mac_arm_and_two_coordinate_arms(arms):
    """The three arms are present and tell themselves apart by their own text.

    Identified by shape rather than by index so that reordering the ``-e`` flags
    cannot silently re-point the rows below at a different pattern -- which would
    leave them green while measuring the wrong thing.
    """
    macs = [a for a in arms if MAC_ARM in a]
    unrounded = [a for a in arms if MAC_ARM not in a and a.count(DECIMAL_POINT) == 1]
    pairs = [a for a in arms if MAC_ARM not in a and a.count(DECIMAL_POINT) == 2]

    assert len(macs) == 1, f"guard 2 has {len(macs)} MAC-shaped arms: {arms}"
    assert len(unrounded) == 1, (
        f"guard 2 has {len(unrounded)} six-or-more-decimal arms: {arms}. That arm is"
        " what catches a receiver-precision coordinate and nothing else in this tree"
        " has its shape"
    )
    assert len(pairs) == 1, (
        f"guard 2 has {len(pairs)} coordinate-PAIR arms: {arms}. Without exactly one,"
        " a coordinate rounded below six decimals is invisible to the hook -- which"
        " is review finding WR-01"
    )


def test_the_widened_arm_does_not_redden_on_version_numbers(arms):
    """The false-positive control, without which the arm would be turned off again.

    A scanner that refuses every push is a scanner someone disables with
    ``--no-verify``, and then guard 2 protects nothing at all. Each subject below is
    a real line shape from this repo's own tracked records, and every one of them is
    matched by the obvious widening (a bare decimal pair) -- they are the reason the
    arm requires the sign to be preceded by neither a digit nor a letter.
    """
    pair = _arm(arms, 2)
    assert NOT_COORDINATES, "no negative control was declared"

    flagged = [s for s in NOT_COORDINATES if re.search(pair, s) is not None]
    assert not flagged, (
        f"the pair arm reports {len(flagged)} of {len(NOT_COORDINATES)} non-coordinate"
        " shapes as capture identifiers. A hyphen between two version numbers is not"
        " a minus sign, and a guard that cries wolf on the dependency list is a guard"
        " that gets bypassed"
    )


def test_no_coordinate_pair_is_written_in_the_three_files_the_finding_named(arms):
    """The standing half of WR-01: those three files stay place-free.

    The widened arm is what makes a re-introduction VISIBLE on push; this row is what
    makes it visible in CI, in one named place, with the finding's own list of files
    as the subject. Scanned with the hook's own pattern, so the two cannot disagree
    about what counts.
    """
    pair = _arm(arms, 2)
    compiled = re.compile(pair)

    hits = {}
    for relative in WR_01_FILES:
        path = REPO / relative
        assert path.exists(), f"{relative} is not in the tree; the scan below is empty"
        lines = [
            number
            for number, line in enumerate(path.read_text().splitlines(), start=1)
            if compiled.search(line) is not None
        ]
        if lines:
            hits[relative] = lines

    assert not hits, (
        f"a coordinate pair is written into {hits}. Review finding WR-01: state the"
        " property, not the place -- the domain arm of the coordinate-order check is"
        " blind to a transposition whenever the two values share a range, and that"
        " sentence needs no number and no city to be true"
    )


# --- PUB-03: capture files by EXTENSION, run end to end --------------------------
#
# The rows above assert guard 2's patterns as patterns. The rows below run the real
# hook file, as git would on push, against a throwaway repository in the SYSTEM temp
# directory, never inside this repository (``make test`` points TMPDIR into the
# checkout, so that one is skipped). The planted files hold a few invented bytes and
# nothing read from any capture.

#: Invented payload for the planted capture files. The hook must name the PATH and
#: must never echo this back.
_FAKE_CAPTURE_BYTES = b"INVENTED-CAPTURE-PAYLOAD-NOT-REAL\n"

#: The remote side of the pushed ref: all zeros, i.e. a new branch.
_ZERO_SHA = "0" * 40

#: Git identity and signing for the throwaway commits only, so a developer's global
#: config can neither fail nor sign them.
_GIT_IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false")


def _clean_env():
    """``os.environ`` without the variables a launching git hook sets."""
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return env


def _system_temp():
    """The first temp directory that exists and is NOT inside this repository."""
    candidates = [os.environ.get(k) for k in ("TMPDIR", "TEMP", "TMP")]
    candidates += ["/tmp", "/var/tmp"]
    for candidate in candidates:
        if not candidate:
            continue
        path = pathlib.Path(candidate).resolve()
        if path.is_dir() and path != REPO and REPO not in path.parents:
            return path
    pytest.fail("no system temp directory outside the repository is available")


@pytest.fixture
def throwaway():
    """An empty directory in the system temp, removed afterwards."""
    root = pathlib.Path(tempfile.mkdtemp(prefix="prowl-prepush-", dir=_system_temp()))
    assert REPO not in root.parents
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _git(repo, *args):
    return subprocess.run(
        ["git", *_GIT_IDENTITY, "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=_clean_env(),
    ).stdout.strip()


def _commit_tree(root, files):
    """A throwaway repo whose one commit holds ``files`` (relative path -> bytes)."""
    repo = root / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for relative, data in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _git(repo, "add", "-f", "--", relative)
    _git(repo, "commit", "-q", "-m", "planted")
    return repo, _git(repo, "rev-parse", "HEAD")


def _run_hook(repo, sha):
    """Run THIS repository's hook file as git would on push, from ``repo``."""
    return subprocess.run(
        ["sh", str(HOOK)],
        cwd=repo,
        input=f"refs/heads/main {sha} refs/heads/main {_ZERO_SHA}\n".encode(),
        capture_output=True,
        env=_clean_env(),
        check=False,
    )


#: D-812: the extension checks ignore letter case (this checkout has core.ignorecase
#: off, so git itself would not), hence an UPPER and a Mixed case row for each.
@pytest.mark.parametrize(
    "relative", ["cap/x.kismet", "y.pcapng", "X.PCAPNG", "y.Kismet", "cap/Z.KISMET", "w.PcapNg"]
)
def test_the_hook_refuses_a_pushed_tree_carrying_a_capture_file(throwaway, relative):
    """PUB-03: a ``.kismet`` or ``.pcapng`` anywhere in the tree is refused by path."""
    repo, sha = _commit_tree(
        throwaway,
        {relative: _FAKE_CAPTURE_BYTES, "notes.txt": b"plain words only\n"},
    )
    result = _run_hook(repo, sha)
    code = result.returncode
    assert code == 1, f"the hook let a tree carrying {relative} through (exit {code})"
    named = relative.encode() in result.stderr
    assert named, f"the refusal does not name {relative}; nobody can see what to remove"
    echoed = _FAKE_CAPTURE_BYTES.strip() in result.stderr
    assert not echoed, "the refusal echoed the file's content; it must name the path only"


def test_the_hook_passes_a_clean_pushed_tree(throwaway):
    """The control: the same run over a tree with no capture file and no value exits 0."""
    repo, sha = _commit_tree(throwaway, {"notes.txt": b"plain words only\n"})
    result = _run_hook(repo, sha)
    code = result.returncode
    assert code == 0, (
        f"the hook refused a clean tree (exit {code}); a guard that cries wolf is a"
        " guard that gets bypassed"
    )
    silent = result.stderr == b""
    assert silent, "the hook wrote to stderr for a clean tree"


@pytest.mark.parametrize(
    "name",
    ["x.kismet", "x.pcapng", "cap/deep/y.kismet", "X.PCAPNG", "y.Kismet", "Z.KISMET", "w.PcapNg"],
)
def test_capture_extensions_are_gitignored(name):
    """PUB-03: this repo's .gitignore keeps capture files from ever showing as untracked."""
    code = subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "-q", "--no-index", name],
        check=False,
        env=_clean_env(),
    ).returncode
    assert code == 0, f"{name} is not ignored by this repository's .gitignore"
