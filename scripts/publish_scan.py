"""The deny-list half of the publish scans (D-713): one matcher, shared by every caller.

**Why this module exists.** Before anything is published, every shipping file is checked
against a list of values that must never leave this machine: the real drives' place words
and route forms, their on-disk names, stamps and dates, the operator's own access-point
names, other real ESSIDs, the host name, the login, the git email and the SHA256 of every
fixture file. The private census (``tests/real/test_place_name_census.py``) and the export
(plans 30-29 and 30-30) both need that check. A second copy of the matcher would show only
that the copy works, so this file holds the one definition.

**The list itself is private.** The stored entries live in the gitignored
``publish_denylist.local.toml`` at the repository root (R16). The committed
``publish_denylist.example.toml`` shows the format with invented values. A missing list is
an error (``DenylistMissing``), never an empty list, so a scan fails closed. Four entries
are never stored; ``runtime_entries`` derives them on this machine: the host name, the
login, this repository's ``git config user.email`` and the fixture SHA256s.

**Matching is per entry** (D-713, Pitfall 3, D-817):

- ``case``: ``sensitive`` (the default) or ``insensitive``.
- ``word`` (default true) makes a match segment-bounded. Next to a letter at the value's
  edge, the boundary is a non-letter (``_``, ``-``, ``.``, ``/``, digits and so on) or a
  lower-to-upper case change, and an optional trailing ``s`` is allowed. So ``x_<word>s_y``,
  ``<Word>Thing`` and ``fooBar<Word>`` match, and the word buried mid-letters does not.
  Next to a digit at the value's edge, the boundary is a non-digit, so a date never
  matches inside a longer number.
- ``word = false`` matches anywhere, even inside a token.

**Report location, never value.** Every result here is a line number and an entry index.
A scan that echoed what it matched would put the disclosure into a terminal or a log.

**The export scan** (D-713, D-779, plan 30-29): ``scan_export`` runs every publish arm over
one file set and returns ``{arm: [location, ...]}``, with locations only:

- ``deny``: the deny-list over every text file (no NUL in the first 8 KiB) and every path;
- ``mac``: the pre-push hook's colon arm (read out of the hook by ``tests/hookarms.py``,
  with its ALLOW filter), plus the demo generator's family rule for dashed and bare forms
  (``FAMILIES`` in ``scripts/make_demo_session.py``; 29 D-723: the ``cisco`` family passes
  only with its five synthetic prefix octets);
- ``coordinate``: the hook's coordinate arms; a match whose digits are all zero is the
  Kismet no-fix marker and passes (29 D-767); any other match is a hit;
- ``png``: the chunk allowlist of ``scripts/strip_png_metadata.py`` plus a byte scan of
  every non-IDAT payload for MAC shapes, printable runs that are not invented ESSIDs, and
  deny-list entries (29 D-734);
- ``path``: the D-714 excluded set, capture files by extension and the private file names;
- ``commit``: author and committer must be a GitHub noreply address and carry no deny-list
  entry (D-790).

No MAC or coordinate pattern is typed here: they are read from the hook, so the scan and
the push guard cannot drift apart. The file set (``scan_files``) is the only thing the
caller's target decides (D-801); no arm, pattern or entry is ever narrowed.

Run: ``.venv/bin/python scripts/publish_scan.py <dir> [--denylist PATH]``. Exit 0 clean,
1 on any hit, 2 when the scan is refused (missing deny-list, empty file set, missing path).

Standard library only.
"""

import argparse
import getpass
import hashlib
import importlib.util
import os
import re
import socket
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

#: The entry kinds R16 fixes.
KINDS = ("place", "route", "essid", "host", "login", "stamp", "date", "other")
CASES = ("sensitive", "insensitive")

#: The gitignored local list, at the repository root (R16).
LOCAL_NAME = "publish_denylist.local.toml"


class DenylistMissing(FileNotFoundError):
    """The local deny-list is absent. Callers fail closed on it."""


class DenylistMalformed(ValueError):
    """An entry is malformed. The message names its index only, never its value."""


@dataclass(frozen=True)
class Entry:
    value: str
    kind: str
    case: str = "sensitive"
    word: bool = True


def _check(i, raw):
    if not isinstance(raw, dict):
        raise DenylistMalformed(f"entry {i}: not a table")
    unknown = set(raw) - {"value", "kind", "case", "word"}
    if unknown:
        raise DenylistMalformed(f"entry {i}: unknown key")
    value = raw.get("value")
    if not isinstance(value, str) or not value.strip():
        raise DenylistMalformed(f"entry {i}: empty or missing value")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise DenylistMalformed(f"entry {i}: unknown kind")
    case = raw.get("case", "sensitive")
    if case not in CASES:
        raise DenylistMalformed(f"entry {i}: bad case value")
    word = raw.get("word", True)
    if not isinstance(word, bool):
        raise DenylistMalformed(f"entry {i}: word must be true or false")
    return Entry(value, kind, case, word)


def load_denylist(path):
    """The entries of the TOML deny-list at ``path``, in file order."""
    path = Path(path)
    if not path.is_file():
        raise DenylistMissing(f"deny-list not found: {path}")
    with open(path, "rb") as f:
        try:
            data = tomllib.load(f)
        except tomllib.TOMLDecodeError as exc:
            raise DenylistMalformed("deny-list is not valid TOML") from exc
    raw = data.get("entry", [])
    if not isinstance(raw, list):
        raise DenylistMalformed("deny-list: `entry` must be an array of tables")
    return [_check(i, r) for i, r in enumerate(raw)]


def fixture_hashes(root):
    """The lower-case hex SHA256 of every file under ``root``.

    An absent ``root`` gives an empty set and never raises (W9). The published tests run in
    a fresh clone that has no fixtures folder; only ``runtime_entries`` treats the absence
    as an error, because the export runs only on the private machine.
    """
    root = Path(root)
    out = set()
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*")):
        if path.is_file():
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            out.add(h.hexdigest())
    return out


def _git_email(repo):
    r = subprocess.run(
        ["git", "-C", str(repo), "config", "user.email"],
        capture_output=True, text=True, check=False,
    )
    return r.stdout.strip()


def runtime_entries(repo):
    """The entries derived on this machine and never stored (R16).

    Raises ``FileNotFoundError`` when ``<repo>/fixtures`` is absent: without it the fixture
    hashes cannot be derived, and a scan that silently skipped them would pass on less.
    """
    repo = Path(repo)
    fixtures = repo / "fixtures"
    if not fixtures.is_dir():
        raise FileNotFoundError(f"fixtures folder not found: {fixtures}")
    out = [
        Entry(socket.gethostname(), "host", "sensitive", True),
        Entry(getpass.getuser(), "login", "sensitive", True),
    ]
    email = _git_email(repo)
    if email:
        out.append(Entry(email, "other", "insensitive", True))
    out.extend(Entry(h, "other", "insensitive", True) for h in sorted(fixture_hashes(fixtures)))
    return out


def entry_pattern(entry):
    """The compiled pattern for one entry (see the module docstring)."""
    body = re.escape(entry.value)
    if entry.case == "insensitive":
        body = f"(?i:{body})"
    if not entry.word:
        return re.compile(body)
    first, last = entry.value[0], entry.value[-1]
    if first.isalpha():
        head = r"(?:(?<![A-Za-z])|(?<=[a-z])(?=[A-Z]))"
    elif first.isdigit():
        head = r"(?<![0-9])"
    else:
        head = ""
    if last.isalpha():
        tail = r"(?i:s)?(?![a-z])" if entry.case == "insensitive" else r"s?(?![a-z])"
    elif last.isdigit():
        tail = r"(?![0-9])"
    else:
        tail = ""
    return re.compile(head + body + tail)


_PATTERNS = {}


def _pattern(entry):
    p = _PATTERNS.get(entry)
    if p is None:
        p = _PATTERNS[entry] = entry_pattern(entry)
    return p


def deny_hits(text, entries):
    """Every hit in ``text`` as ``(line, entry index)``, line numbers from 1, in order."""
    lower = text.lower()
    out = []
    for idx, entry in enumerate(entries):
        # A cheap substring test first: most entries never occur in most files.
        if entry.value.lower() not in lower:
            continue
        for m in _pattern(entry).finditer(text):
            out.append((text.count("\n", 0, m.start()) + 1, idx))
    return sorted(out)


def _read_text(path):
    """The file's text, or None for a binary file (a NUL byte or not UTF-8)."""
    blob = path.read_bytes()
    if b"\0" in blob:
        return None
    try:
        return blob.decode("utf-8")
    except UnicodeDecodeError:
        return None


def scan_files_for_denylist(root, rel_paths, entries):
    """``{rel: [(line, index), ...]}`` for every listed file with a hit.

    Binary files and paths that are not regular files are skipped. Values are never
    returned.
    """
    root = Path(root)
    out = {}
    for rel in rel_paths:
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if text is None:
            continue
        hits = deny_hits(text, entries)
        if hits:
            out[rel] = hits
    return out


#: The name the plan's interface lists; the same function.
scan_paths_for_denylist = scan_files_for_denylist


# --- the export scan (D-713, D-779, D-790, D-801; plan 30-29) -------------------------

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent

#: Every arm, in report order.
ARMS = ("deny", "mac", "coordinate", "png", "path", "commit")

#: The private local files (R16). Their names never ship, at any depth.
PRIVATE_NAMES = (LOCAL_NAME, "drives.local.toml", "self_aps.txt")

#: Capture files by extension, in any letter case (PUB-03, D-812), as the hook refuses them.
CAPTURE_SUFFIXES = (".kismet", ".pcapng")

#: The GitHub noreply domain every published commit identity must use (D-790).
NOREPLY_SUFFIX = "@users.noreply.github.com"

#: The one path whose CONTENT the deny arm does not read (D-818, D-837): the third-party,
#: hash-pinned OUI vendor file, whose vendor names collide with drive words by segment
#: matching. Only the deny arm skips it; the MAC, coordinate and path arms still read it,
#: and the same text at any other path is still a deny hit.
DENY_EXEMPT_PATHS = ("engine/data/manuf",)

#: A file is text when its first 8 KiB hold no NUL byte.
TEXT_PROBE = 8192


class ScanRefused(RuntimeError):
    """The scan cannot run as asked (empty file set, missing path, git failure)."""


def _load_by_path(name, path):
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return module


def _hookarms():
    """``tests/hookarms.py``: the hook's content arms and ALLOW filter, read out of the hook."""
    return _load_by_path("hookarms", REPO_ROOT / "tests" / "hookarms.py")


def _strip_png():
    """``scripts/strip_png_metadata.py``: ``chunks``, ``KEEP``, ``SIG`` and ``colour_problem``."""
    return _load_by_path("strip_png_metadata", SCRIPTS / "strip_png_metadata.py")


def _export_public():
    """``scripts/export_public.py``: the D-714 excluded set and the scrubbed ``_git`` helper."""
    return _load_by_path("export_public", SCRIPTS / "export_public.py")


_GENERATOR = []


def generator():
    """``scripts/make_demo_session.py``, imported once with ``scripts/`` briefly on the path."""
    if not _GENERATOR:
        added = str(SCRIPTS) not in sys.path
        if added:
            sys.path.insert(0, str(SCRIPTS))
        try:
            import make_demo_session
        finally:
            if added:
                sys.path.remove(str(SCRIPTS))
        _GENERATOR.append(make_demo_session)
    return _GENERATOR[0]


# --- the generator-family MAC rule (one definition; tests/test_demo_publish.py imports it)

_COLON_OR_DASH = re.compile(
    rb"(?<![0-9A-Fa-f:-])[0-9A-Fa-f]{2}([:-])(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])"
)
_BARE = re.compile(rb"(?<![0-9A-Za-z])[0-9A-Fa-f]{12}(?![0-9A-Za-z])")


def family_prefixes(families):
    """The five-octet prefix of each generator family, upper-case colon form."""
    return {":".join(octets) for octets in families.values()}


def family_misses(blob, families):
    """``(offset, form)`` of every MAC-shaped value in ``blob`` that fits no family.

    ``form`` is ``":"``, ``"-"`` or ``""`` (bare). A family value is the family's five
    prefix octets plus one synthetic low octet (29 D-723). A bare run of 12 decimal digits
    is a number, not an address.
    """
    prefixes = family_prefixes(families)
    out = []
    for match in _COLON_OR_DASH.finditer(blob):
        octets = re.split(rb"[:-]", match.group(0))
        if b":".join(octets[:5]).decode().upper() not in prefixes:
            out.append((match.start(), match.group(1).decode()))
    for match in _BARE.finditer(blob):
        text = match.group(0).decode().upper()
        if text.isdigit():
            continue
        octets = [text[i : i + 2] for i in range(0, 12, 2)]
        if ":".join(octets[:5]) not in prefixes:
            out.append((match.start(), ""))
    return out


def mac_hits(blob, families):
    """Count of MAC-shaped values in ``blob`` (any form) that fit no family pattern."""
    return len(family_misses(blob, families))


def invented_essids(make_demo):
    """The generator's own ESSID list: every name its tables spell, from its constants."""
    kismet = make_demo.demo_kismet
    names = {a[1] for a in make_demo.DRIVE1_APS}
    names |= {c[3] for c in make_demo.DRIVE1_CLIENTS if c[3]}
    names |= {a[0] for a in make_demo.BROKEN_APS}
    names.add(make_demo.DEMO_SELF_ESSID)
    names |= {a[1] for a in kismet.NAMED_APS}
    for *_, probes, _power in kismet.N1_CLIENTS:
        names |= set(probes)
    names.add(make_demo.BROKEN_PROBE_ESSID)
    names.add(make_demo.BROKEN_STUB_ESSID)
    names.discard(None)
    return names


# --- the hook's arms, split by what they match ------------------------------------------


def _hook_arms():
    """``(mac_arms, coordinate_arms, allow)``, compiled from the hook's own text.

    Each arm is classified by probes built at run time: an arm that matches an address
    shape is a MAC arm, one that matches a decimal coordinate shape is a coordinate arm.
    An arm that is neither, or both, refuses the scan rather than being dropped.
    """
    arms = _hookarms()
    mac_probe = ":".join(["A1"] * 6)
    # A long decimal and a signed pair, computed so neither is a literal in this file.
    coordinate_probes = (f"{1 / 3:.7f}", f"{1 / 4:.2f}, {-1 / 4:.2f}")
    macs, coordinates = [], []
    for text in arms.content_arms():
        pattern = re.compile(text)
        is_mac = pattern.search(mac_probe) is not None
        is_coordinate = any(pattern.search(p) for p in coordinate_probes)
        if is_mac == is_coordinate:
            raise ScanRefused("a pre-push content arm is neither a MAC nor a coordinate arm")
        (macs if is_mac else coordinates).append(pattern)
    if not macs or not coordinates:
        raise ScanRefused("the pre-push hook lost its MAC or coordinate arm")
    return macs, coordinates, re.compile(arms.allow_regex())


def _surviving(pattern, line, allow):
    """The matches of ``pattern`` in ``line`` that the hook's ALLOW filter does not drop."""
    # The hook filters ``path:line:MATCH`` lines, so the colon before the match is there.
    return [m for m in pattern.finditer(line) if allow.search(":" + m.group(0)) is None]


def _no_fix(match):
    """True for the Kismet no-fix marker: every digit of the match is zero (29 D-767)."""
    return all(ch == "0" for ch in match.group(0) if ch.isdigit())


# --- the file set (D-801) -----------------------------------------------------------------


def _same_dir(a, b):
    return Path(os.path.realpath(a)) == Path(os.path.realpath(b))


def scan_files(export_dir, paths=None):
    """The relative POSIX paths every arm scans, and nothing else.

    - ``paths`` given: exactly those paths; one missing on disk refuses the scan.
    - else, when ``export_dir`` is its own git top-level (asked with every ``GIT_*``
      variable scrubbed): exactly ``git ls-files``, each read from the work tree, so
      untracked build and test artefacts are not what ships and are not reported.
    - else (a plain directory, a scratch export, a subdirectory of another repository):
      every non-directory entry under ``export_dir``.

    An empty set refuses the scan (fail closed).
    """
    root = Path(export_dir)
    if not root.is_dir():
        raise ScanRefused(f"{root}: not a directory")
    if paths is not None:
        rels = sorted({Path(p).as_posix() for p in paths})
        missing = [r for r in rels if not os.path.lexists(root / r)]
        if missing:
            raise ScanRefused(f"{len(missing)} listed path(s) missing, first: {missing[0]}")
    else:
        ep = _export_public()
        top = ep._git(root, "rev-parse", "--show-toplevel")
        if top.returncode == 0 and _same_dir(top.stdout.strip(), root):
            listed = ep._git(root, "ls-files", "-z")
            if listed.returncode != 0:
                raise ScanRefused(f"{root}: git ls-files failed ({ep._detail(listed)})")
            rels = sorted(r for r in listed.stdout.split("\0") if r)
            missing = [r for r in rels if not os.path.lexists(root / r)]
            if missing:
                raise ScanRefused(
                    f"{len(missing)} tracked path(s) missing from the work tree, first: "
                    f"{missing[0]}"
                )
        else:
            rels = ep._written(root)
    if not rels:
        raise ScanRefused(f"{root}: 0 files to scan")
    return rels


def _content(root, rel):
    """The bytes a path ships as: a symlink's target text, else the file's bytes."""
    path = root / rel
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    return path.read_bytes()


def _line_of(blob, offset):
    return blob.count(b"\n", 0, offset) + 1


# --- the arms -----------------------------------------------------------------------------


def _path_hits(rel):
    pure = rel.lower()
    name = pure.rsplit("/", 1)[-1]
    return (
        _export_public().is_excluded(rel)
        or pure.endswith(CAPTURE_SUFFIXES)
        or name in PRIVATE_NAMES
    )


def _text_hits(rel, blob, entries, hook, families):
    """``{arm: [location]}`` for one text file."""
    macs, coordinates, allow = hook
    text = blob.decode("utf-8", errors="replace")
    out = {}
    deny_entries = [] if rel in DENY_EXEMPT_PATHS else entries  # D-818, D-837
    for line, _idx in deny_hits(text, deny_entries):
        out.setdefault("deny", []).append(f"{rel}:{line}")
    for number, line in enumerate(text.splitlines(), start=1):
        if any(_surviving(p, line, allow) for p in macs):
            out.setdefault("mac", []).append(f"{rel}:{number}")
        if any(not _no_fix(m) for p in coordinates for m in _surviving(p, line, allow)):
            out.setdefault("coordinate", []).append(f"{rel}:{number}")
    for offset, form in family_misses(blob, families):
        if form != ":":  # the colon form is the hook's arm above, ALLOW and all
            out.setdefault("mac", []).append(f"{rel}:{_line_of(blob, offset)}")
    return out


#: A printable ASCII run this long in a non-IDAT payload is read as a name (29 D-734).
NAME_RUN = 4
_PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{%d,}" % NAME_RUN)


def is_png(rel, blob):
    """A PNG by name or by signature; a ``.png`` that does not parse is still checked."""
    return rel.lower().endswith(".png") or blob.startswith(_strip_png().SIG)


def png_hits(rel, blob, entries, families, essids):
    """Locations (``path:CHUNK``) for one PNG (29 D-734, D-713).

    - every chunk must be in ``KEEP`` and every colour chunk must have its fixed size, as
      ``scripts/strip_png_metadata.py`` leaves them (an iCCP of any kind is outside KEEP: a
      stripped file carries none);
    - the payload of every chunk but IDAT is byte-scanned for a MAC shape outside the
      generator families, a printable run that is not an invented ESSID (``essids()`` is
      called only when a run is found), and a deny-list entry.

    A file that does not parse is one hit, ``path:invalid``.
    """
    strip = _strip_png()
    try:
        parsed = list(strip.chunks(blob))
    except ValueError:
        return [f"{rel}:invalid"]
    out = set()
    for ctype, payload in parsed:
        where = f"{rel}:{ctype.decode('ascii', 'replace')}"
        if ctype not in strip.KEEP or strip.colour_problem(ctype, payload) is not None:
            out.add(where)
        if ctype == b"IDAT":
            continue
        runs = [r.decode("ascii") for r in _PRINTABLE_RUN.findall(payload)]
        if (
            family_misses(payload, families)
            or (runs and any(r not in essids() for r in runs))
            or deny_hits(payload.decode("latin-1"), entries)
        ):
            out.add(where)
    return sorted(out)


def commit_hits(repo, entries):
    """Locations (``commit <sha12>:<field>``) of identities that may not be published."""
    ep = _export_public()
    log = ep._git(repo, "log", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce")
    if log.returncode != 0:
        raise ScanRefused(f"{repo}: git log failed ({ep._detail(log)})")
    out = []
    lines = [line for line in log.stdout.splitlines() if line]
    if not lines:
        raise ScanRefused(f"{repo}: no commits to check")
    for line in lines:
        sha, *fields = line.split("\x1f")
        named = dict(zip(("author-name", "author-email", "committer-name", "committer-email"),
                         fields, strict=True))
        for field, value in named.items():
            bad = bool(deny_hits(value, entries))
            if field.endswith("email") and not value.lower().endswith(NOREPLY_SUFFIX):
                bad = True
            if bad:
                out.append(f"commit {sha[:12]}:{field}")
    return out


def _scan(root, rels, entries, repo_for_commit, stats=None):
    hook = _hook_arms()
    families = generator().FAMILIES
    found = {}
    names = []

    def essids():
        if not names:
            names.append(invented_essids(generator()))
        return names[0]

    pngs = 0

    def add(arm, items):
        if items:
            found.setdefault(arm, []).extend(items)

    for rel in rels:
        if _path_hits(rel):
            add("path", [rel])
        if deny_hits(rel, entries):
            add("deny", [f"{rel} (path)"])
        blob = _content(root, rel)
        if is_png(rel, blob):
            pngs += 1
            add("png", png_hits(rel, blob, entries, families, essids))
        if b"\0" not in blob[:TEXT_PROBE]:
            for arm, items in _text_hits(rel, blob, entries, hook, families).items():
                add(arm, items)
    if repo_for_commit is not None:
        add("commit", commit_hits(repo_for_commit, entries))
    if stats is not None:
        stats.update(files=len(rels), pngs=pngs)
    return {arm: sorted(set(found[arm])) for arm in ARMS if arm in found}


def scan_export(export_dir, entries, *, paths=None, repo_for_commit=None):
    """``{arm: [location, ...]}`` over the ``scan_files`` set; ``{}`` when clean.

    ``repo_for_commit`` names a git repository whose commit identities are checked (the
    export clone, D-790). Locations are paths, lines, chunk types and short commit ids,
    never a matched value.
    """
    root = Path(export_dir)
    return _scan(root, scan_files(root, paths), entries, repo_for_commit)


def _parse(argv):
    parser = argparse.ArgumentParser(
        description="Run every publish scan arm over a directory (D-713, D-779)."
    )
    parser.add_argument("dir", help="the export (or any directory) to scan")
    parser.add_argument(
        "--denylist", default=str(REPO_ROOT / LOCAL_NAME),
        help="the deny-list TOML (default: the gitignored local list)",
    )
    parser.add_argument(
        "--runtime-repo", default=str(REPO_ROOT),
        help="the private repository the runtime entries are derived from (default: this one)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse(sys.argv[1:] if argv is None else argv)
    root = Path(args.dir)
    try:
        entries = load_denylist(args.denylist) + runtime_entries(args.runtime_repo)
        rels = scan_files(root)
        top = _export_public()._git(root, "rev-parse", "--show-toplevel")
        own_repo = top.returncode == 0 and _same_dir(top.stdout.strip(), root)
        stats = {}
        hits = _scan(root, rels, entries, root if own_repo else None, stats)
    except (OSError, DenylistMalformed, ScanRefused) as exc:
        print(f"publish_scan: REFUSED: {exc}", file=sys.stderr)
        print("files scanned: 0")
        return 2
    for arm in ARMS:
        for location in hits.get(arm, ()):
            print(f"{arm}\t{location}")
    for arm in ARMS:
        print(f"{arm}: {len(hits.get(arm, ()))}")
    print(f"files scanned: {stats['files']}")
    print(f"pngs scanned: {stats['pngs']}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
