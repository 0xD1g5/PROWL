"""Favicon rows (BRAND-02, D-07..D-10, 15-UI-SPEC Favicon Contract).

The served favicon is the brand favicon plus exactly three insertions: a ``<style>``
line, a hidden background rect and ``class="p"`` on the P path. Removing them must
reproduce docs/brand/prowl-favicon.svg byte for byte. SVG only: no raster icon.
"""

import re

from conftest import REPO

FAVICON = REPO / "frontend/public/favicon.svg"
BRAND_FAVICON = REPO / "docs/brand/prowl-favicon.svg"
INDEX = REPO / "frontend/index.html"

STYLE_LINE = (
    "<style>.bg{display:none}@media (prefers-color-scheme: dark)"
    "{.bg{display:inline}.p{stroke:#F4F5F9}}</style>"
)
BG_RECT_LINE = '<rect class="bg" width="32" height="32" fill="#0D0124"></rect>'
CLASS_P = ' class="p"'
LINK = '<link rel="icon" type="image/svg+xml" href="/favicon.svg" />'

RASTER_SUFFIXES = {".ico", ".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _icon_links(html):
    return [m for m in re.findall(r"<link\b[^>]*>", html) if 'rel="icon"' in m]


def _undiverge(text):
    """Remove the three documented insertions, each required exactly once."""
    for piece in (STYLE_LINE + "\n", BG_RECT_LINE + "\n", CLASS_P):
        if text.count(piece) != 1:
            return None
        text = text.replace(piece, "", 1)
    return text


def _diverges(text):
    return _undiverge(text) != BRAND_FAVICON.read_text()


def _style_bodies(text):
    return re.findall(r"<style>(.*?)</style>", text, flags=re.DOTALL)


def _style_has_remote(text):
    return any("url(" in b or "@import" in b for b in _style_bodies(text))


def test_index_links_the_svg_favicon_root_absolute():
    html = INDEX.read_text()
    assert LINK in html
    links = _icon_links(html)
    assert len(links) == 1
    href = re.search(r'href="([^"]*)"', links[0]).group(1)
    assert href.startswith("/") and not href.startswith("/app/")
    assert 'type="image/svg+xml"' in links[0]


def test_the_favicon_is_svg_only():
    assert FAVICON.is_file() and FAVICON.stat().st_size > 0
    raster = [
        p.name for p in FAVICON.parent.iterdir() if p.suffix.lower() in RASTER_SUFFIXES
    ]
    assert raster == []
    html = INDEX.read_text()
    assert "apple-touch-icon" not in html
    assert 'rel="manifest"' not in html


def test_the_favicon_diverges_only_by_the_documented_insertions():
    assert not _diverges(FAVICON.read_text())


def test_divergence_check_catches_an_extra_change():
    text = FAVICON.read_text()
    assert _diverges(text.replace("<circle ", '<circle data-x="1" ', 1))
    assert _diverges(text.replace('fill="#24CDE0"', 'fill="#000000"', 1))
    assert _diverges(text.replace(STYLE_LINE + "\n", "", 1))


def test_the_favicon_style_has_no_remote_reference():
    text = FAVICON.read_text()
    assert _style_bodies(text)
    assert not _style_has_remote(text)
    assert _style_has_remote("<style>@import url(x)</style>")
    assert _style_has_remote("<style>.a{background:url(x)}</style>")
