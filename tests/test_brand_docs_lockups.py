"""BRAND-03 / D-13 / D-14: the README and the docs pages open with the brand lockup.

The docs-drift image check proves every image that IS linked is a local docs/brand SVG or a
manifest PNG, but it is satisfied by a page with no image at all: deleting the lockup from
the README, swapping its light and dark files, or moving it below the title left every row
green. These rows pin the placement and the dark-mode swap itself.

D-13: the README gets the descriptor lockup; each of the five docs pages gets the plain logo.
D-14: every lockup is a ``<picture>`` with a ``prefers-color-scheme: dark`` source naming the
``-dark`` file and an ``<img>`` naming the light file, ``alt="PROWL"``, relative paths only.
"""

import re

from conftest import REPO

BRAND_DIR = REPO / "docs" / "brand"
DOC_PAGES = ("user-guide", "developer", "field-workflow", "troubleshooting", "api")

# page -> (light file, dark file) the lockup must name
EXPECTED = {REPO / "README.md": ("prowl-logo-descriptor.svg", "prowl-logo-descriptor-dark.svg")}
EXPECTED.update(
    {REPO / "docs" / f"{p}.md": ("prowl-logo.svg", "prowl-logo-dark.svg") for p in DOC_PAGES}
)

PICTURE = re.compile(r"<picture>(.*?)</picture>", re.DOTALL)
SOURCE = re.compile(r"<source\b([^>]*)>")
IMG = re.compile(r"<img\b([^>]*)>")


def _attr(tag_attrs, name):
    m = re.search(rf'\b{name}="([^"]*)"', tag_attrs)
    return m.group(1) if m else None


def _lockup_problems(doc, text, light, dark):
    """Problems with the lockup at the top of ``text`` (``doc`` resolves relative paths)."""
    h1 = re.search(r"^# ", text, re.MULTILINE)
    if h1 is None:
        return ["no H1"]
    head = text[: h1.start()]
    pictures = PICTURE.findall(head)
    if len(pictures) != 1:
        return [f"{len(pictures)} <picture> blocks above the H1, want 1"]
    if head.strip() != PICTURE.search(head).group(0).strip():
        return ["something other than the lockup sits above the H1"]
    body = pictures[0]
    problems = []
    sources, imgs = SOURCE.findall(body), IMG.findall(body)
    if len(sources) != 1 or len(imgs) != 1:
        return [f"{len(sources)} <source> and {len(imgs)} <img>, want 1 and 1"]
    media = _attr(sources[0], "media")
    if media != "(prefers-color-scheme: dark)":
        problems.append(f"source media is {media!r}")
    if _attr(imgs[0], "alt") != "PROWL":
        problems.append("img alt is not PROWL")
    for kind, ref, want in (
        ("dark srcset", _attr(sources[0], "srcset"), dark),
        ("light src", _attr(imgs[0], "src"), light),
    ):
        if ref is None:
            problems.append(f"no {kind}")
            continue
        if "://" in ref or ref.startswith(("/", "//")):
            problems.append(f"{kind} {ref} is not a relative path")
            continue
        target = (doc.parent / ref).resolve()
        if target != (BRAND_DIR / want).resolve():
            problems.append(f"{kind} {ref} is not docs/brand/{want}")
        elif not target.is_file():
            problems.append(f"{kind} {ref} is not on disk")
    return problems


def test_every_page_opens_with_its_brand_lockup():
    assert len(EXPECTED) == 6
    found = {}
    for doc, (light, dark) in EXPECTED.items():
        assert doc.is_file(), doc
        found[doc.relative_to(REPO).as_posix()] = _lockup_problems(
            doc, doc.read_text(encoding="utf-8"), light, dark
        )
    bad = {k: v for k, v in found.items() if v}
    assert not bad, bad


def test_the_lockup_check_sees_each_planted_break():
    """Positive controls: each arm fires on a planted edit of the real README."""
    doc = REPO / "README.md"
    light, dark = EXPECTED[doc]
    text = doc.read_text(encoding="utf-8")
    assert not _lockup_problems(doc, text, light, dark)

    block = PICTURE.search(text).group(0)
    swapped = (
        block.replace(dark, "@@D").replace(light, dark).replace("@@D", light)
    )
    planted = {
        "lockup deleted": text.replace(block, "", 1),
        "lockup below the H1": text.replace(block, "", 1).replace("# PROWL", "# PROWL\n" + block, 1),
        "light and dark swapped": text.replace(block, swapped, 1),
        "plain logo instead of descriptor": text.replace("prowl-logo-descriptor", "prowl-logo"),
        "remote src": text.replace('src="docs/brand/', 'src="https://example.invalid/', 1),
        "root-absolute srcset": text.replace('srcset="docs/brand/', 'srcset="/docs/brand/', 1),
        "no dark media": text.replace("(prefers-color-scheme: dark)", "(min-width: 1px)", 1),
        "alt changed": text.replace('alt="PROWL"', 'alt=""', 1),
        "two lockups": block + "\n" + text,
    }
    for name, variant in planted.items():
        assert variant != text, name
        assert _lockup_problems(doc, variant, light, dark), name
