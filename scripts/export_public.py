"""Export the public tree: ``git archive HEAD`` minus the D-714 excluded set (PUB-01).

**Why this script exists.** The public repository is rebuilt from this one, never edited by
hand (D-718). What crosses is decided here, once: every path committed at ``HEAD`` minus the
excluded set below. The tree is read from the archive stream of the commit, so the script
never walks the working directory and an untracked file can never ship (D-714).

**Refusals.** Any open question is a refusal (``SystemExit`` naming the path):

- a modified tracked file (the export would not match what the operator reviewed): "dirty";
- a destination inside this repository, found by realpath and by ``git rev-parse
  --show-toplevel`` from the destination's nearest existing ancestor;
- a destination that exists and is not an empty directory;
- any git failure.

After extraction the destination is listed and compared with the archive's member set, and
no member may match an excluded pattern.

**Publishing (D-718, D-790).** ``publish`` turns the export into the public clone's next
commit. On a missing clone directory it exports, scans, runs ``git init -b main`` and makes
the first commit. On an existing clone (one made by an earlier publish, with no remote or the
public ``origin``) it removes every tracked path, extracts the export over the work tree,
scans, stages exactly the export's paths plus ``git add -u`` (so deletions propagate), checks
that the clone's ``git ls-files`` equals the export's path set, and commits once. Untracked
files in the clone (``.venv/``, ``.pytest-tmp/``, ``frontend/node_modules``) are never
staged: staging names each exported path, never ``.`` or the whole tree (D-714).

- The scan gate is ``publish_scan.scan_export`` over exactly the paths about to be
  committed, with the local deny-list plus the runtime entries. Any hit refuses: no
  commit, the clone's ``HEAD`` unchanged, its tracked files restored.
- The commit identity is set in the clone's own config only: name ``0xD1g5`` (the GitHub
  login) and that account's ``users.noreply.github.com`` address, looked up with
  ``gh api user``. Any other name or email domain is refused. This repository's git config
  is never written. Author and committer dates are the export time.
- After the commit, ``make hooks`` installs the exported pre-push guard in the clone.
- Nothing here adds a remote or pushes.

Usage::

    .venv/bin/python scripts/export_public.py --list     # print the path set, write nothing
    .venv/bin/python scripts/export_public.py <dest>     # export into <dest> (outside the repo)
    .venv/bin/python scripts/export_public.py publish <clone_dir> [--denylist PATH]
"""

import argparse
import fnmatch
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Top-level paths that never cross (D-714). ``tests/real`` holds the private real-capture
#: tests (D-775).
EXCLUDED_PREFIXES = (
    ".planning",
    ".claude",
    "PROWL-BUILD-SPEC.md",
    "tests/real",
    "fixtures",
    "captures",
    "demo-session",
    "build",
)

#: Patterns excluded at any depth (D-714): databases and their sidecars, the ``--replace``
#: undo snapshots, bytecode caches and packaging metadata.
EXCLUDED_GLOBS = (
    "**/*.db*",
    "**/*.prowl-bak-*",
    "**/__pycache__/**",
    "**/*.egg-info/**",
)

EXCLUDE_PATHSPECS = tuple(f":(exclude){p}" for p in EXCLUDED_PREFIXES) + tuple(
    f":(exclude,glob){g}" for g in EXCLUDED_GLOBS
)


def _git_env():
    """``os.environ`` with every ``GIT_*`` variable removed and git's messages in English.

    Same scrub as ``scripts/make_demo_session.py``: a leaked ``GIT_DIR``, ``GIT_WORK_TREE``,
    ``GIT_INDEX_FILE`` or ``GIT_CONFIG_*`` could point git at another repository or change
    what it reports, and none of them may decide what is exported.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("LANGUAGE", None)
    env["LC_ALL"] = "C"
    return env


def _git(root, *args, text=True):
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=text,
            check=False,
            env=_git_env(),
        )
    except FileNotFoundError:
        raise SystemExit("git was not found, so nothing can be exported") from None


def _detail(result):
    err = result.stderr
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    return err.strip() or f"exit {result.returncode}"


def is_excluded(path):
    """True when the POSIX relative ``path`` falls under the D-714 excluded set."""
    pure = PurePosixPath(path)
    text = pure.as_posix()
    for prefix in EXCLUDED_PREFIXES:
        if text == prefix or text.startswith(prefix + "/"):
            return True
    parts = pure.parts
    if any(part == "__pycache__" or part.endswith(".egg-info") for part in parts[:-1]):
        return True
    name = pure.name
    return fnmatch.fnmatchcase(name, "*.db*") or fnmatch.fnmatchcase(name, "*.prowl-bak-*")


def _toplevel(repo):
    top = _git(repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        raise SystemExit(f"{repo}: not a git repository ({_detail(top)})")
    return Path(top.stdout.strip()).resolve()


def _archive(repo):
    """The tar bytes of ``HEAD`` minus the excluded set. Nothing is written."""
    result = _git(
        repo, "archive", "--format=tar", "HEAD", "--", ".", *EXCLUDE_PATHSPECS, text=False
    )
    if result.returncode != 0:
        raise SystemExit(f"{repo}: git archive failed ({_detail(result)})")
    return result.stdout


def _members(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        return [m for m in tar.getmembers() if not m.isdir()]


def list_paths(repo=REPO_ROOT):
    """The sorted relative paths the export would write, read from the archive stream."""
    repo = _toplevel(repo)
    names = sorted(m.name for m in _members(_archive(repo)))
    bad = [n for n in names if is_excluded(n)]
    if bad:
        raise SystemExit(f"excluded paths reached the archive: {bad}")
    return names


def _refuse_dirty(repo):
    status = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if status.returncode != 0:
        raise SystemExit(f"{repo}: git status failed ({_detail(status)})")
    if status.stdout.strip():
        raise SystemExit(
            f"{repo}: the tracked tree is dirty; commit or revert before exporting"
        )


def _refuse_inside(repo, dest):
    """``dest`` resolved; refuses a destination inside ``repo`` (by realpath and by git)."""
    dest = Path(os.path.realpath(dest))
    if dest == repo or repo in dest.parents:
        raise SystemExit(f"{dest}: the destination is inside the repository at {repo}")
    ancestor = dest
    while not ancestor.exists():
        ancestor = ancestor.parent
    if ancestor.is_file():
        raise SystemExit(f"{dest}: an ancestor of the destination is a file")
    top = _git(ancestor, "rev-parse", "--show-toplevel")
    if top.returncode == 0 and Path(top.stdout.strip()).resolve() == repo:
        raise SystemExit(f"{dest}: the destination is inside the repository at {repo}")
    return dest


def _refuse_dest(repo, dest):
    dest = _refuse_inside(repo, dest)
    if dest.exists():
        if not dest.is_dir():
            raise SystemExit(f"{dest}: the destination exists and is not a directory")
        if any(dest.iterdir()):
            raise SystemExit(f"{dest}: the destination is not empty")
    return dest


def _written(dest):
    """Every non-directory path under ``dest``, relative, POSIX. Reads the export only."""
    found = []
    stack = [dest]
    while stack:
        here = stack.pop()
        with os.scandir(here) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                else:
                    found.append(Path(entry.path).relative_to(dest).as_posix())
    return sorted(found)


def export_tree(repo, dest):
    """Export ``HEAD`` of ``repo`` minus the excluded set into ``dest``. Returns the paths."""
    repo = _toplevel(repo)
    _refuse_dirty(repo)
    dest = _refuse_dest(repo, dest)
    data = _archive(repo)
    names = sorted(m.name for m in _members(data))
    bad = [n for n in names if is_excluded(n)]
    if bad:
        raise SystemExit(f"excluded paths reached the archive: {bad}")
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        tar.extractall(dest, filter="data")
    written = _written(dest)
    if written != names:
        raise SystemExit(f"{dest}: the written tree does not match the archive")
    leaked = [n for n in written if is_excluded(n)]
    if leaked:
        raise SystemExit(f"{dest}: excluded paths were written: {leaked}")
    return names


# --- publishing (D-718, D-790) -------------------------------------------------------------

#: The public commit's author and committer name: the GitHub login (D-790 detail).
PUBLIC_LOGIN = "0xD1g5"

#: Every public commit email ends with this (D-790); anything else is refused.
NOREPLY_SUFFIX = "@users.noreply.github.com"

#: The only remote an existing clone may carry: ``origin`` at the public repository.
PUBLIC_ORIGINS = (
    "https://github.com/0xD1g5/PROWL",
    "https://github.com/0xD1g5/PROWL.git",
    "git@github.com:0xD1g5/PROWL.git",
)

COMMIT_MESSAGE = "Public export of PROWL"


def _publish_scan():
    """``scripts/publish_scan.py`` (the D-713/D-779 arms), loaded by path once."""
    module = sys.modules.get("publish_scan")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "publish_scan", Path(__file__).resolve().parent / "publish_scan.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["publish_scan"] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop("publish_scan", None)
            raise
    return module


def check_identity(identity):
    """``(name, email)`` when it is the public noreply identity; refuses anything else."""
    name, email = identity
    if name != PUBLIC_LOGIN:
        raise SystemExit(f"the public commit name must be the GitHub login {PUBLIC_LOGIN}")
    local, at, domain = email.rpartition("@")
    if not local or not at or "@" + domain.lower() != NOREPLY_SUFFIX:
        raise SystemExit("the public commit email must be a users.noreply.github.com address")
    return name, email


def _ok(result, what):
    if result.returncode != 0:
        raise SystemExit(f"{what} failed ({_detail(result)})")
    return result


def _git_in(root, *args, stdin=None):
    """``git -C root`` with the scrubbed environment, feeding ``stdin`` bytes."""
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            input=stdin,
            capture_output=True,
            check=False,
            env=_git_env(),
        )
    except FileNotFoundError:
        raise SystemExit("git was not found, so nothing can be published") from None


def _ls_files(clone):
    out = _ok(_git_in(clone, "ls-files", "-z"), f"{clone}: git ls-files").stdout
    return sorted(p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p)


def _head(clone):
    r = _git(clone, "rev-parse", "--verify", "-q", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else None


def _existing_clone(clone):
    """True for a clone made by an earlier publish; refuses any other existing directory."""
    if not clone.exists():
        return False
    if not clone.is_dir():
        raise SystemExit(f"{clone}: exists and is not a directory")
    top = _git(clone, "rev-parse", "--show-toplevel")
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != clone:
        raise SystemExit(f"{clone}: exists and is not a git repository's top level")
    if _head(clone) is None:
        raise SystemExit(f"{clone}: has no commit, so it was not made by publish")
    remotes = _ok(_git(clone, "remote"), f"{clone}: git remote").stdout.split()
    if remotes and remotes != ["origin"]:
        raise SystemExit(f"{clone}: carries a remote other than origin")
    if remotes:
        url = _ok(_git(clone, "remote", "get-url", "origin"), "git remote get-url").stdout
        if url.strip() not in PUBLIC_ORIGINS:
            raise SystemExit(f"{clone}: origin is not the public repository")
    dirty = _ok(_git(clone, "status", "--porcelain", "--untracked-files=no"), "git status")
    if dirty.stdout.strip():
        raise SystemExit(f"{clone}: the clone has uncommitted tracked changes")
    return True


def _extract(data, dest):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        tar.extractall(dest, filter="data")


def _restore(clone):
    """Put an existing clone's index and tracked files back to its ``HEAD``."""
    _git(clone, "reset", "-q")
    _git(clone, "checkout", "-q", "HEAD", "--", ".")


def _stage(clone, names, existing):
    """Stage exactly ``names`` (plus ``add -u`` on an existing clone); never the whole tree."""
    listed = b"".join(n.encode("utf-8", "surrogateescape") + b"\0" for n in names)
    _ok(
        _git_in(clone, "add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=listed),
        f"{clone}: git add",
    )
    if existing:
        _ok(_git_in(clone, "add", "-u"), f"{clone}: git add -u")
    staged = _ls_files(clone)
    if set(staged) != set(names):
        raise SystemExit(
            f"{clone}: the staged set differs from the export "
            f"({len(set(staged) - set(names))} extra, {len(set(names) - set(staged))} missing)"
        )


def publish(repo, clone_dir, identity, denylist, *, runtime_repo=None, install_hooks=True):
    """Make the public clone's next commit from ``HEAD`` of ``repo``. Returns the new sha.

    Refuses (``SystemExit``, no commit, the clone's ``HEAD`` unchanged) on any scan hit, a
    wrong identity, a dirty source, a clone that publish did not make, or a staged set that
    is not exactly the export. Returns the unchanged ``HEAD`` when nothing changed.
    """
    name, email = check_identity(identity)
    repo = _toplevel(repo)
    _refuse_dirty(repo)
    ps = _publish_scan()
    entries = list(ps.load_denylist(denylist)) + list(
        ps.runtime_entries(repo if runtime_repo is None else runtime_repo)
    )
    if ps.deny_hits(name, entries) or ps.deny_hits(email, entries):
        raise SystemExit("the public identity matches a deny-list entry")
    clone = _refuse_inside(repo, clone_dir)
    existing = _existing_clone(clone)
    data = _archive(repo)
    names = sorted(m.name for m in _members(data))
    bad = [n for n in names if is_excluded(n)]
    if bad:
        raise SystemExit(f"excluded paths reached the archive: {bad}")
    if not names:
        raise SystemExit(f"{repo}: the export is empty")

    if existing:
        before = _head(clone)
        try:
            for rel in _ls_files(clone):
                path = clone / rel
                if path.is_symlink() or path.is_file():
                    path.unlink()
            _extract(data, clone)
            hits = ps.scan_export(clone, entries, paths=names, repo_for_commit=None)
            if hits:
                raise SystemExit(_hit_message(hits))
            _stage(clone, names, existing=True)
        except BaseException:
            _restore(clone)
            raise
        if not _ok(_git(clone, "status", "--porcelain", "--untracked-files=no"),
                   "git status").stdout.strip():
            print("publish: nothing changed; no commit made", file=sys.stderr)
            return before
    else:
        clone.mkdir(parents=True)
        try:
            _extract(data, clone)
            if _written(clone) != names:
                raise SystemExit(f"{clone}: the written tree does not match the archive")
            hits = ps.scan_export(clone, entries, paths=names, repo_for_commit=None)
            if hits:
                raise SystemExit(_hit_message(hits))
            _ok(_git(clone, "init", "-q", "-b", "main"), f"{clone}: git init")
            _stage(clone, names, existing=False)
        except BaseException:
            shutil.rmtree(clone)
            raise
        before = None

    _ok(_git(clone, "config", "--local", "user.name", name), "git config user.name")
    _ok(_git(clone, "config", "--local", "user.email", email), "git config user.email")
    _ok(
        _git(clone, "-c", "commit.gpgsign=false", "commit", "-q", "-m", COMMIT_MESSAGE),
        f"{clone}: git commit",
    )
    sha = _head(clone)
    if sha is None or sha == before:
        raise SystemExit(f"{clone}: the commit was not made")
    leaked = ps.commit_hits(clone, entries)
    if leaked:
        raise SystemExit(f"{clone}: the new commit's identity fails the commit arm: {leaked}")
    if install_hooks:
        _ok(
            subprocess.run(
                ["make", "--no-print-directory", "-C", str(clone), "hooks"],
                capture_output=True, text=True, check=False, env=_git_env(),
            ),
            f"{clone}: make hooks",
        )
    return sha


def _hit_message(hits):
    counts = ", ".join(f"{arm} {len(items)}" for arm, items in hits.items())
    lines = "\n".join(f"  {arm}\t{loc}" for arm, items in hits.items() for loc in items)
    return f"publish refused: the scan found hits ({counts}); nothing was committed\n{lines}"


def gh_identity():
    """``(login, noreply email)`` of the authenticated GitHub account. The id is not printed."""
    def ask(field):
        try:
            r = subprocess.run(
                ["gh", "api", "user", "--jq", field], capture_output=True, text=True, check=False
            )
        except FileNotFoundError:
            raise SystemExit("gh was not found; it is needed for the noreply identity") from None
        if r.returncode != 0 or not r.stdout.strip():
            raise SystemExit(f"gh api user failed for {field}")
        return r.stdout.strip()

    login = ask(".login")
    if login != PUBLIC_LOGIN:
        raise SystemExit(f"gh is authenticated as another account, not {PUBLIC_LOGIN}")
    uid = ask(".id")
    if not uid.isdigit():
        raise SystemExit("gh api user returned a malformed id")
    return login, f"{uid}+{login}{NOREPLY_SUFFIX}"


def _publish_main(argv):
    parser = argparse.ArgumentParser(
        prog="export_public.py publish",
        description="Commit the export into the public clone (D-718, D-790). Never pushes.",
    )
    parser.add_argument("clone_dir", help="the public clone (missing: made by this run)")
    parser.add_argument(
        "--denylist", default=str(REPO_ROOT / "publish_denylist.local.toml"),
        help="the deny-list TOML (default: the gitignored local list)",
    )
    args = parser.parse_args(argv)
    sha = publish(REPO_ROOT, args.clone_dir, gh_identity(), args.denylist)
    print(f"published commit {sha[:12]}", file=sys.stderr)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["publish"]:
        return _publish_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="print the path set, write nothing")
    group.add_argument("dest", nargs="?", help="an empty directory outside this repository")
    args = parser.parse_args(argv)
    if args.list:
        for name in list_paths(REPO_ROOT):
            print(name)
        return 0
    names = export_tree(REPO_ROOT, args.dest)
    print(f"exported {len(names)} files to {Path(args.dest).resolve()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
