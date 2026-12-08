"""The pre-push hook's content arms and ALLOW filter, read OUT of the hook.

**Why this module exists.** ``scripts/hooks/pre-push`` is the one definition of what a
tracked file may not contain: MAC-shaped strings and coordinates. More than one test
needs that definition -- the hook's own scanner test and the documentation content
scans -- and a second copy of a pattern asserts that the copy works while saying
nothing about the file that runs on push. So the patterns are extracted from the hook's
text here, once, and every scan imports them.

It has no ``test_`` prefix, so pytest does not collect it; it is a helper, not a test.

**Report location, never value.** ``scan_paths`` returns line numbers only. A scan that
echoed what it matched would put the disclosure it found into a failure message, and
from there into a terminal, a log or a CI page -- the hook itself reports location only
for the same reason.

No MAC-shaped literal is written in this file, not even the hook-allowed ones.
"""

import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parent.parent
HOOK = REPO / "scripts" / "hooks" / "pre-push"

#: POSIX bracket classes the hook might one day use. Python's ``re`` cannot read them,
#: so an arm carrying one is refused loudly rather than silently mis-scanned.
_POSIX_CLASS = re.compile(r"\[\[?:[a-z]+:\]\]?")


def content_arms():
    """Every ``-e '<pattern>'`` guard 2 hands to ``git grep``, in file order.

    Read out of the hook's text. The shell continuation lines are matched rather
    than the whole invocation, so a reformatting of the pipeline below them does not
    move this derivation.
    """
    return re.findall(r"^\s*-e\s+'(.+)'\s*\\\s*$", HOOK.read_text(), re.MULTILINE)


def allow_regex():
    """The hook's ``ALLOW='...'`` pattern: enumerated documentation values only.

    The hook applies it to each ``git grep -o`` output line (``path:line:MATCH``), so
    the pattern begins with a literal colon and ends with ``$``.
    """
    found = re.search(r"^ALLOW='(.+)'$", HOOK.read_text(), re.MULTILINE)
    assert found is not None, f"{HOOK} carries no ALLOW='...' line; the extraction is broken"
    return found.group(1)


def scan_paths(paths, root=REPO):
    """Line numbers where any arm matches and the ALLOW filter does not drop the match.

    ``paths`` are relative to ``root``. Returns ``{relative_path: [line numbers]}``
    for files with at least one surviving match, and never the matched value.
    """
    arms = content_arms()
    for arm in arms:
        if _POSIX_CLASS.search(arm):
            raise AssertionError(
                "a hook arm uses a POSIX bracket class; translate it before scanning"
            )
    compiled = [re.compile(arm) for arm in arms]
    allow = re.compile(allow_regex())
    hits = {}
    for relative in paths:
        text = (pathlib.Path(root) / relative).read_text(errors="replace")
        lines = []
        for number, line in enumerate(text.splitlines(), start=1):
            for pattern in compiled:
                # The leading colon is part of what ALLOW tests: the hook filters
                # ``path:line:MATCH`` lines, so the colon before the match is there.
                if any(
                    allow.search(":" + m.group(0)) is None for m in pattern.finditer(line)
                ):
                    lines.append(number)
                    break
        if lines:
            hits[str(relative)] = lines
    return hits
