"""The licence, the third-party notice and the ethics note (PUB-04; D-708, D-709, D-720, D-789).

LICENSE is the verbatim GPL-3.0 text, pinned by hash. NOTICE names every third-party item the
repository carries and the attribution each one requires. These tests fail when the text drifts
or when a path NOTICE names stops existing.
"""

import hashlib
import pathlib
import re
import tomllib

REPO = pathlib.Path(__file__).resolve().parent.parent

#: SHA256 of the GPL-3.0 text from the GitHub licence API, checked once against gnu.org
#: (equal ignoring whitespace). A change to LICENSE must be a deliberate re-pin.
LICENSE_SHA256 = "e57f1c320b8cf8798a7d2ff83a6f9e06a33a03585f6e065fea97f1d86db84052"


def _text(name):
    return (REPO / name).read_text(encoding="utf-8")


def test_license_is_the_verbatim_gpl3_text():
    data = (REPO / "LICENSE").read_bytes()
    assert hashlib.sha256(data).hexdigest() == LICENSE_SHA256
    head = data.decode("utf-8").splitlines()[:3]
    assert any("GNU GENERAL PUBLIC LICENSE" in line for line in head)
    assert any("Version 3, 29 June 2007" in line for line in head)


def test_notice_states_the_project_licence():
    notice = _text("NOTICE")
    assert "SPDX-License-Identifier: GPL-3.0-or-later" in notice
    assert "or (at your option) any later version" in notice
    assert "not licensed for use as another project's branding" in notice


def test_notice_names_each_third_party_item():
    notice = _text("NOTICE")
    for needle in (
        "engine/data/manuf",
        "Wireshark",
        "Gerald Combs",
        "GPL-2.0-or-later",
        "Instrument Sans",
        "JetBrains Mono",
        "OFL-1.1",
        "docs/design/fonts/instrument-sans/",
        "docs/design/fonts/jetbrains-mono/",
        "frontend/src/assets/fonts/",
        "U.S. Census Bureau",
        "OpenStreetMap",
        "CARTO",
    ):
        assert needle in notice, needle


def test_every_path_notice_names_exists():
    """A path that moves or is deleted must be fixed in NOTICE too."""
    notice = _text("NOTICE")
    paths = set(re.findall(r"\b((?:engine|docs|frontend|backend)/[\w./-]+?)(?=[\s,)]|\.?$)", notice, re.M))
    assert paths, "NOTICE names no paths, so this check would pass vacuously"
    for path in sorted(paths):
        if "*" in path:
            continue
        assert (REPO / path).exists(), path


def test_font_licences_stay_beside_the_design_copy():
    """NOTICE points at the OFL files; none is added under frontend/ (test_brand_census)."""
    for family in ("instrument-sans", "jetbrains-mono"):
        assert (REPO / "docs" / "design" / "fonts" / family / "OFL.txt").is_file()


def test_pyproject_carries_the_gplv3_plus_classifier():
    project = tomllib.loads(_text("pyproject.toml"))["project"]
    assert (
        "License :: OSI Approved :: GNU General Public License v3 or later (GPLv3+)"
        in project["classifiers"]
    )


def test_ethics_note_has_its_sections():
    """D-720: the five topics the ethics note must cover, as headings."""
    headings = re.findall(r"^#{1,3} (.+)$", _text("ETHICS.md"), re.M)
    for wanted in (
        "Passive survey only",
        "Follow local law",
        "No traffic content",
        "Probe redaction",
        "No warranty",
    ):
        assert wanted in headings, wanted
    assert "sections 15 and 16 of [LICENSE](LICENSE)" in _text("ETHICS.md")


def test_readme_has_the_public_sections():
    """D-720: the README headings a technical stranger needs, in order."""
    headings = re.findall(r"^## (.+)$", _text("README.md"), re.M)
    wanted = [
        "What PROWL is",
        "Positions come from the GPS track",
        "Quick start with the demo",
        "Screenshots",
        "Licence",
        "The PROWL name and mark",
        "Ethics",
        "Developing",
    ]
    positions = [headings.index(h) for h in wanted]
    assert positions == sorted(positions)


def test_readme_states_the_licence_and_the_name_reservation():
    readme = _text("README.md")
    assert "GPL-3.0-or-later" in readme
    assert "(LICENSE)" in readme and "(NOTICE)" in readme and "(ETHICS.md)" in readme
    assert "not licensed for use as another project's branding" in readme


def test_readme_quick_start_runs_the_demo():
    """The quick start names the PY override, node, the generator, the ingest and the serve."""
    readme = _text("README.md")
    for needle in (
        "make setup PY=python3.12",
        "Node with npm",
        "scripts/make_demo_session.py demo-session",
        "prowl ingest demo-session/demo-harbor-loop-airodump",
        "prowl serve --db demo-session/docs.db",
    ):
        assert needle in readme, needle


def test_readme_does_not_point_at_the_private_spec_file():
    """D-716: the build contract is not in the public tree, so the README must not send readers to it."""
    assert "PROWL-BUILD-SPEC.md" not in _text("README.md")


def test_readme_screenshots_exist_and_dark_twins_are_named():
    readme = _text("README.md")
    shots = re.findall(r"\]\((docs/screenshots/[\w.-]+\.png)\)", readme)
    assert len(shots) >= 3
    for shot in shots:
        assert (REPO / shot).is_file(), shot
        assert (REPO / shot.replace(".png", "-dark.png")).is_file(), shot
