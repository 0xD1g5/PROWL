"""backend/report_export.py: the pure HTML exporter, part 1 (10.2-13, D-282..D-286).

Models are synthetic run models (no database). Hostile strings are built at runtime.
"""

import ast
import copy
import datetime
import html
import html.parser
import importlib.metadata
import json
import pathlib
import re
import shutil
import sqlite3
import unicodedata

import codescan
import pytest

from backend import (
    compare_copy,
    field_state,
    query,
    query_export,
    report_copy,
    report_export,
    report_posture,
    report_render,
    reports,
    saved_queries,
)

REPO = pathlib.Path(__file__).resolve().parent.parent
SOURCE = REPO / "backend" / "report_export.py"
TOKENS_CSS = REPO / "frontend" / "src" / "styles" / "tokens.css"

NOW = datetime.datetime(2026, 10, 3, 13, 20, 0, tzinfo=datetime.UTC)
RLO = "\u202e"
HOSTILE = "<script>alert(1)</script>"
HOSTILE_ATTR = '"><img src=x onerror=y>'

FORBIDDEN_TAGS = {
    "script", "link", "img", "iframe", "object", "embed", "base", "form", "a", "svg"
}
FORBIDDEN_ATTRS = {"src", "href", "action", "srcset", "poster"}


class Audit(html.parser.HTMLParser):
    """Collects every structural violation and the visible text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems = []
        self.tags = []
        self.styles = []
        self.text = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag in FORBIDDEN_TAGS:
            self.problems.append(f"tag {tag}")
        for name, _ in attrs:
            if name in FORBIDDEN_ATTRS or name.startswith("on"):
                self.problems.append(f"attr {name} on {tag}")
        self._in_style = tag == "style"

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.styles.append(data)
            if "url(" in data or "@import" in data:
                self.problems.append("url or import in style")
        else:
            self.text.append(data)


def audit(doc):
    parser = Audit()
    parser.feed(doc.decode("utf-8") if isinstance(doc, bytes) else doc)
    parser.close()
    return parser


class Terms(html.parser.HTMLParser):
    """Ordered dt texts, with the snapshot box position among the dl blocks."""

    def __init__(self):
        super().__init__()
        self.events = []
        self._dt = False
        self._buf = ""
        self.h1 = self.h2 = None

    def handle_starttag(self, tag, attrs):
        if tag == "dt":
            self._dt = True
            self._buf = ""
        if tag == "div" and ("class", "snapshot") in attrs:
            self.events.append("SNAPSHOT")
        if tag in ("h1", "h2"):
            self.events.append(tag)

    def handle_endtag(self, tag):
        if tag == "dt":
            self._dt = False
            self.events.append(self._buf)

    def handle_data(self, data):
        if self._dt:
            self._buf += data


#: An invented local start (D-814): the as-of pins below render this date, not a drive's.
AS_OF_START = "2021-04-17T09:30:00"


def _as_of(name="Drive A", key="k1", start=AS_OF_START):
    return {"session_key": key, "name": name, "local_start": start}


def _scope(sessions, undatable=()):
    return {
        "kind": "sessions",
        "from": None,
        "to": None,
        "sessions": list(sessions),
        "undatable": list(undatable),
    }


def _row(**over):
    row = {
        "essid": "Cafe",
        "hidden": False,
        "session_key": "k1",
        "session_name": "Drive A",
        "bssid": "02:00:0C:11:22:33",
        "vendor": "Acme",
        "channel": 6,
        "band": "2.4",
        "security_class": "wep",
        "pqc": {"bucket": "broken_today", "bits": None, "nist": None, "bits_exact": None},
        "geo": {"kind": "state", "code": "UT"},
        "est_method": "strongest_sighting",
        "err_m": None,
        "first_seen_utc": 1790000000,
        "last_seen_utc": 1790000600,
        "best_power": -55,
    }
    row.update(over)
    return row


def _saved(name="WEP and open", hide=(), sort="best_power", direction="desc"):
    return {
        "id": 3,
        "name": name,
        "canonical": "security any_of [wep, open]",
        "hide": list(hide),
        "sort": sort,
        "dir": direction,
    }


def _side(status="ok", as_of=None, rows=(), total=None, scope_total=3706, **extra):
    as_of = [_as_of()] if as_of is None else as_of
    side = {
        "status": status,
        "as_of": as_of,
        "outside_scope": False,
        "refusal": None,
        "query": None,
        "posture": None,
        "summary": None,
    }
    if status in ("ok", "no_match", "empty_scope"):
        rows = list(rows)
        side["query"] = {
            "rows": rows,
            "total": len(rows) if total is None else total,
            "scope_total": scope_total,
            "capped": (len(rows) if total is None else total) > 5000,
        }
    side.update(extra)
    return side


def _qsection(side, index=1, saved=None, heading=None):
    return {
        "index": index,
        "type": "query",
        "heading": heading,
        "text": None,
        "saved_query_id": 3,
        "saved_query": _saved() if saved is None else saved,
        "a": side,
        "b": None,
        "deltas": None,
        "delta_note": None,
        "parse_note": None,
    }


def _tsection(text, index=1):
    return {
        "index": index,
        "type": "text",
        "heading": None,
        "text": text,
        "saved_query_id": None,
        "saved_query": None,
        "a": None,
        "b": None,
        "deltas": None,
        "delta_note": None,
        "parse_note": None,
    }


def _model(sections, name="Route audit", compare=None, scope=None):
    return {
        "report": {"id": 7, "name": name, "updated_utc": "2026-10-01T00:00:00Z", "section_count": len(sections)},
        "generated_utc": "2026-10-03T13:20:00Z",
        "scope": scope or _scope([_as_of()]),
        "compare_to": compare,
        "sections": sections,
    }


def _doc(model, **kw):
    kw.setdefault("version", "0.1.0")
    return report_export.html_bytes(model, now=NOW, **kw).decode("utf-8")


def _every_arm_model():
    refusal = {"error": "the saved query this section names no longer exists", "operand": "x", "kind": "missing"}
    ambiguous = {"error": "ambiguous radius", "operand": "s", "kind": "ambiguous"}
    rows = [
        _row(),
        _row(essid=HOSTILE, vendor=HOSTILE_ATTR, session_name=RLO + "x"),
        _row(essid="", hidden=True),
        _row(essid=HOSTILE_ATTR, security_class="open"),
    ]
    two = [_as_of(), _as_of("Drive B", "k2")]
    sections = [
        _tsection("a<b>\n" + HOSTILE),
        _qsection(_side(rows=rows, total=4), 2),
        _qsection(_side("no_sessions", as_of=[]), 3),
        _qsection(_side("no_sessions", as_of=[], outside_scope=True), 4),
        _qsection(_side("empty_scope", scope_total=0), 5),
        _qsection(_side("empty_scope", as_of=two, scope_total=0), 6),
        _qsection(_side("no_match"), 7),
        _qsection(_side("no_match", as_of=two), 8),
        _qsection(_side(rows=rows, as_of=two, total=5001), 9),
        _qsection(_side("refused", refusal=refusal), 10),
        _qsection(_side("refused", refusal=ambiguous), 11),
        _cross_section(
            _cross(
                [_change(essid=HOSTILE), _change(essid=HOSTILE_ATTR)],
                capped=True,
                more=3,
                sessions=[
                    {"session_key": HOSTILE_ATTR, "label": HOSTILE + RLO, "role": "baseline"},
                    {"session_key": "k2", "label": "", "role": "comparison"},
                ],
            ),
            12,
            delta_note="scope_only",
        ),
        _cross_section(_cross(unavailable=_unavailable("unordered", label=HOSTILE, session_key="k9")), 13),
        _cross_section(_cross(unavailable=_unavailable("drive_count", drive_count=9)), 14),
    ]
    sections[3]["a"]["outside_scope"] = True
    return _model(sections, name=HOSTILE + RLO)


# --- filename ---------------------------------------------------------------


def test_html_filename_uses_utc_date_and_report_fallback():
    local = datetime.timezone(datetime.timedelta(hours=-5))
    now = datetime.datetime(2026, 10, 2, 22, 0, tzinfo=local)
    assert report_export.export_filename("Route audit", now) == "Route-audit-2026-10-03.html"
    assert report_export.export_filename("///", now) == "report-2026-10-03.html"


def test_csv_filename_behaviour_unchanged():
    assert query_export.export_filename("///", NOW) == "query-2026-10-03.csv"
    assert query_export.sanitise_name("") == "query"
    assert query_export.sanitise_name("", "report") == "report"


# --- shell ------------------------------------------------------------------


def test_document_shell():
    doc = _doc(_model([_tsection("hello")], name="A & B"))
    assert doc.startswith("<!DOCTYPE html>")
    assert doc.count('http-equiv="Content-Security-Policy"') == 1
    assert (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
        in html.unescape(doc)
    )
    assert '<meta name="referrer" content="no-referrer">' in doc
    assert '<meta name="viewport" content="width=device-width">' in doc
    assert "<title>A &amp; B</title>" in doc


def test_output_audit_clean_over_every_arm_and_hostile_values():
    a = audit(_doc(_every_arm_model()))
    assert a.problems == []
    assert "script" not in a.tags


def test_audit_helper_catches_violations():
    bad = '<a href="x">y</a><img src=z><p onclick="1">q</p><style>a{background:url(x)}</style>'
    assert len(audit(bad).problems) >= 4


def test_hostile_report_name_is_escaped_and_isolated():
    doc = _doc(_every_arm_model())
    assert HOSTILE not in doc
    assert f"<h1><bdi>{html.escape(HOSTILE + RLO, quote=True)}</bdi></h1>" in doc


# --- provenance -------------------------------------------------------------


def test_provenance_order_and_snapshot_placement():
    model = _model(
        [_qsection(_side(rows=[_row()], total=1))],
        compare=_scope([_as_of("Drive B", "k2")], undatable=[_as_of("Old", "k9", None)]),
    )
    parser = Terms()
    parser.feed(_doc(model))
    assert parser.events[:-1] == [
        "h1", "h2", "Report", "Scope", "Compared with", "No start date", "Generated",
        "SNAPSHOT", "PROWL version", "Probed SSIDs", "Questions asked",
    ]  # fmt: skip


def test_provenance_optional_terms_absent():
    parser = Terms()
    parser.feed(_doc(_model([_tsection("x")])))
    assert "Compared with" not in parser.events
    assert "No start date" not in parser.events


def test_snapshot_statement_verbatim_after_generated_and_no_time_below():
    doc = _doc(_model([_tsection("x")]))
    statement = report_copy.SNAPSHOT_STATEMENT
    assert statement == (
        "This file is a snapshot of a report computed at the time above; "
        "re-run the report in PROWL for current figures."
    )
    assert doc.index("Generated") < doc.index(statement)
    assert "time below" not in doc
    assert doc.index("<h1>") < doc.index("Provenance")


def test_redaction_value_and_no_reveal_control():
    doc = _doc(_model([_tsection("x")]))
    assert "redacted (no section in this report includes probes)" in doc
    for tag in ("<input", "<button", "<select", "<textarea"):
        assert tag not in doc


def test_report_scope_and_session_keys_rendered():
    doc = _doc(_model([_tsection("x")]))
    assert "Route audit</bdi> (report 7)" in doc
    assert "Drive A · Sat 17 Apr 2021, 9:30 AM" in doc
    assert '<span class="mono"><bdi>k1</bdi></span>' in doc


def test_undatable_disclosure_rendered_when_served():
    model = _model([_tsection("x")], scope=_scope([_as_of()], undatable=[_as_of("Old", "k9", None)]))
    assert "1 session has no recorded start date" in _doc(model)


def test_generated_line_two_clocks(monkeypatch):
    import time

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        doc = _doc(_model([_tsection("x")]))
    finally:
        monkeypatch.undo()
        time.tzset()
    assert (
        "2026-10-03 13:20 UTC · Sat 3 Oct 2026, 9:20 AM on the computer that produced it "
        "(UTC−04:00)"
    ) in doc
    assert "−" in doc  # U+2212 is the sign character


def test_prowl_version(monkeypatch):
    assert report_export.prowl_version() == importlib.metadata.version("prowl")

    def missing(_name):
        raise importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert report_export.prowl_version() == "unknown"
    doc = report_export.html_bytes(_model([_tsection("x")]), now=NOW).decode()
    assert "<dd>unknown</dd>" in doc


def test_questions_asked_lists_saved_name_and_canonical_text():
    refusal = {"error": "gone", "operand": "x", "kind": "missing"}
    model = _model(
        [
            _qsection(_side(rows=[_row()], total=1), 1, saved=_saved("<b>q</b>")),
            _qsection(_side("refused", refusal=refusal), 2, saved=_saved()),
        ]
    )
    doc = _doc(model)
    assert "<bdi>&lt;b&gt;q&lt;/b&gt;</bdi> (section 1)<pre>security any_of [wep, open]</pre>" in doc
    assert "<bdi>gone</bdi> (section 2)" in doc


# --- tokens and source census --------------------------------------------------


def _tokens_css():
    css = re.sub(r"/\*.*?\*/", "", TOKENS_CSS.read_text(encoding="utf-8"), flags=re.DOTALL)
    return {
        m.group(1): " ".join(m.group(2).split())
        for m in re.finditer(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", css)
    }


def _declared(doc):
    style = re.search(r"<style>(.*?)</style>", doc, re.DOTALL).group(1)
    root = re.search(r":root\{(.*?)\}", style, re.DOTALL).group(1)
    return {
        m.group(1): m.group(2)
        for m in re.finditer(r"(--[a-z0-9-]+):([^;]+);", root)
    }


def test_token_parity_with_tokens_css():
    declared = _declared(_doc(_model([_tsection("x")])))
    reference = _tokens_css()
    assert len(declared) >= 20
    for name, value in declared.items():
        assert reference.get(name) == value, name


#: WR-01: both brand colours in every spelling, searched inside a value rather than compared
#: to it whole. Fix 24CDE0 = rgb(36 205 224) = hsl(186 75% 51%); brand ink 0D0124 =
#: rgb(13 1 36) = hsl(261 95% 7%).
BRAND_COLOUR = re.compile(
    r"24cde0|0d0124"
    r"|rgba?\(\s*36[\s,]+205[\s,]+224\b"
    r"|rgba?\(\s*13[\s,]+1[\s,]+36\b"
    r"|hsla?\(\s*186(?:\.\d+)?(?:deg)?[\s,]+75(?:\.\d+)?%"
    r"|hsla?\(\s*26[01](?:\.\d+)?(?:deg)?[\s,]+9[45](?:\.\d+)?%",
    re.IGNORECASE,
)


def test_brand_colour_pattern_sees_every_spelling():
    for planted in (
        "#24CDE0 ",
        "#24cde080",
        "rgb(36 205 224)",
        "rgba(36,205,224,.5)",
        "hsl(186 75% 51%)",
        "#0D0124",
        "rgb(13, 1, 36)",
        "hsl(261deg 95% 7%)",
    ):
        assert BRAND_COLOUR.search(planted), planted
    assert not BRAND_COLOUR.search("#111827")


def test_export_tokens_carry_no_brand_token():
    """D-17: exported reports are text-only; no brand token or brand colour reaches them."""
    assert len(report_export.EXPORT_TOKENS) >= 20
    for name, value in report_export.EXPORT_TOKENS:
        assert not name.startswith("--brand-"), name
        assert value.lower() not in ("#24cde0", "#0d0124"), (name, value)
        assert not BRAND_COLOUR.search(value), (name, value)
    declared = _declared(_doc(_model([_tsection("x")])))
    assert declared
    for name, value in declared.items():
        assert not name.startswith("--brand-"), name
        assert value.lower() not in ("#24cde0", "#0d0124"), (name, value)
        assert not BRAND_COLOUR.search(value), (name, value)


def _style(doc):
    return re.search(r"<style>(.*?)</style>", doc, re.DOTALL).group(1)


def _rule(css, selector):
    """The declarations of the LAST plain rule for ``selector`` in ``css`` as a dict."""
    found = None
    for m in re.finditer(r"([^{}@]+)\{([^{}]*)\}", css):
        if selector in [s.strip() for s in m.group(1).split(",")]:
            found = m.group(2)
    assert found is not None, selector
    pairs = (d.split(":", 1) for d in found.split(";") if ":" in d)
    return {k.strip(): v.strip() for k, v in pairs}


def _media(css, query):
    start = css.index("@media(" + query + "){") + len("@media(" + query + "){")
    depth, i = 1, start
    while depth:
        depth += {"{": 1, "}": -1}.get(css[i], 0)
        i += 1
    return css[start : i - 1]


def test_no_grid_track_has_a_min_content_floor():
    """WR-01: a bare ``1fr`` track is ``minmax(auto,1fr)`` and cannot shrink below its
    content (a wide table, a UUID-length session_key), so the file scrolls sideways
    below 1024 px. Every flexible track is ``minmax(0,1fr)``, as ReportSection.css does."""
    css = _style(_doc(_model([_tsection("x")])))
    tracks = re.findall(r"grid-template-columns:([^;}]+)", css)
    assert tracks, "no grid tracks found"
    for value in tracks:
        assert re.search(r"(?<!minmax\(0,)\b1fr", value) is None, value
    assert _rule(_media(css, "max-width:1023px"), ".grid")["grid-template-columns"] == (
        "minmax(0,1fr)"
    )
    assert _rule(css, "dl.prov")["grid-template-columns"] == "max-content minmax(0,1fr)"
    dd = _rule(css, "dl.prov dd")
    assert dd.get("min-width") == "0" and dd.get("overflow-wrap") == "anywhere"


def test_interleaved_cell_card_fills_the_cell_not_100_percent_of_it():
    """WR-02: an interleaved cell is ``<p class="tag">`` then ``.card``. With
    ``height:100%`` the card is as tall as the whole cell and the tag pushes it out by
    the tag's height, past the 16 px gap into the next row. The cell is a flex column
    and the card takes the remaining space, as ``.report-section__cell`` does in the app."""
    css = _style(_doc(_model([_tsection("x")])))
    cell = _rule(css, ".cell")
    assert cell.get("display") == "flex" and cell.get("flex-direction") == "column"
    assert cell.get("min-width") == "0"
    card = _rule(css, ".cell .card")
    assert card.get("height") == "auto" and card.get("flex") == "1 1 auto"


def test_palette_has_no_accent_or_data_blue():
    declared = _declared(_doc(_model([_tsection("x")])))
    assert not [n for n in declared if n.startswith(("--color-accent", "--color-data-blue"))]
    assert "accent" not in _doc(_model([_tsection("x")]))


def _string_constants():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
    ]


def test_source_census_strings_carry_no_url_script_or_import():
    for text in _string_constants():
        for needle in ("<script", "http://", "https://", "@import", "url("):
            assert needle not in text, (needle, text)


def test_source_census_code_and_imports():
    code = codescan.code_only(SOURCE)
    for needle in ("jinja", "mako"):
        assert needle not in code
    imported = codescan.imported_modules(SOURCE)
    assert not imported & {"sqlite3", "backend.queries", "backend.db", "jinja2", "mako"}
    assert codescan.sql_literals(SOURCE) == []


def test_pyproject_gains_no_dependency():
    assert "jinja" not in (REPO / "pyproject.toml").read_text(encoding="utf-8").lower()


# --- text sections -----------------------------------------------------------


def test_text_section_escaped_isolated_with_one_br():
    doc = _doc(_model([_tsection("a<b>\n\"c\"&" + RLO)]))
    expected = "<bdi>a&lt;b&gt;<br>&quot;c&quot;&amp;" + RLO + "</bdi>"
    assert expected in doc
    assert doc.count("<br>") == 1
    body = doc.split("<hr>")[1]
    assert "<h2" not in body


def test_text_section_crlf_is_one_break():
    doc = _doc(_model([_tsection("a\r\nb")]))
    assert "<bdi>a<br>b</bdi>" in doc


# --- query sections ------------------------------------------------------------


def _section_html(doc):
    return doc.split("<hr>")[1]


def test_query_ok_one_session_readout_table_and_sort():
    rows = [_row(), _row(essid="Two", bssid="06:00:0C:11:22:33")]
    side = _side(rows=rows, total=280, scope_total=3706)
    doc = _doc(_model([_qsection(side)]))
    body = _section_html(doc)
    assert "<h2><bdi>WEP and open</bdi></h2>" in body
    assert "As of Drive A · Sat 17 Apr 2021, 9:30 AM" in body
    assert "280 of 3,706 networks in Drive A match this query" in body
    assert "Sorted by Power, strongest first, as saved." in body
    assert body.count("<tr>") == 3  # head + two served rows
    heads = re.findall(r'<th scope="col">(.*?)</th>', body)
    assert heads[0] == "SSID"
    assert "First seen (UTC)" in heads and "Last seen (UTC)" in heads
    assert len(heads) == len(query.RESULT_COLUMNS)
    assert "2026-09-21 15:33 UTC" in body or "UTC</td>" in body
    assert "<a " not in body


def test_query_visible_columns_follow_saved_hide_in_result_order():
    saved = _saved(hide=["vendor", "band", "tier"])
    doc = _doc(_model([_qsection(_side(rows=[_row()], total=1), saved=saved)]))
    heads = re.findall(r'<th scope="col">(.*?)</th>', _section_html(doc))
    expected = [c for c in query.RESULT_COLUMNS if c not in {"vendor", "band", "tier"}]
    assert len(heads) == len(expected)
    assert "Vendor" not in heads and "Band" not in heads and "Position" not in heads


def test_time_cells_are_utc_text():
    doc = _doc(_model([_qsection(_side(rows=[_row(first_seen_utc=0, last_seen_utc=None)], total=1))]))
    assert "1970-01-01 00:00 UTC" in doc


def test_hidden_essid_never_empty_cell():
    doc = _doc(_model([_qsection(_side(rows=[_row(essid="", hidden=True)], total=1))]))
    assert "<bdi>&lt;hidden&gt;</bdi>" in doc
    assert '<th scope="row"></th>' not in doc and "<th scope=\"row\"><bdi></bdi>" not in doc


def test_absent_essid_is_dash_not_placeholder():
    doc = _doc(_model([_qsection(_side(rows=[_row(essid=None)], total=1))]))
    assert '<th scope="row">—</th>' in doc


@pytest.mark.parametrize("essid", [HOSTILE, HOSTILE_ATTR])
def test_hostile_essid_rendered_escaped_in_bdi(essid):
    doc = _doc(_model([_qsection(_side(rows=[_row(essid=essid)], total=1))]))
    assert f"<bdi>{html.escape(essid, quote=True)}</bdi>" in doc
    assert essid not in doc
    assert audit(doc).problems == []


def test_hostile_session_name_and_vendor_isolated():
    doc = _doc(_model([_qsection(_side(rows=[_row(vendor=HOSTILE_ATTR, session_name=RLO + "n")], total=1))]))
    assert f"<bdi>{html.escape(HOSTILE_ATTR, quote=True)}</bdi>" in doc
    # Phase 14: the raw session name is escaped, so the U+202E shows as a visible token.
    assert "<bdi>" + chr(92) + "u202en</bdi>" in doc
    assert RLO not in doc


def test_chips_keep_glyph_and_label_text():
    rows = [
        _row(security_class="wep"),
        _row(security_class="open", pqc={"bucket": "quantum_vulnerable", "bits": None, "nist": None}),
    ]
    doc = _doc(_model([_qsection(_side(rows=rows, total=2))]))
    assert "✕ WEP" in doc and "! Open" in doc
    assert "✕ Broken today" in doc and "! Quantum-vulnerable" in doc


def test_tier_cell_words():
    rows = [
        _row(),
        _row(est_method="strongest_interp", err_m=41.2),
        _row(est_method=None),
    ]
    doc = _doc(_model([_qsection(_side(rows=rows, total=3))]))
    assert "measured" in doc and "interpolated ±42m" in doc and "not located" in doc


# --- D-301: airodump -1 dBm is "no reading" (R-11-21) ------------------------

@pytest.mark.parametrize(
    ("power", "expected"),
    [
        (-1, "— " + f'<span class="reason">{report_copy.NO_READING_REASON}</span>'),
        (None, "—"),
        (-61, "-61 dBm"),
    ],
)
def test_power_cell_minus_one_prints_visible_reason(power, expected):
    assert report_export._cell_html("best_power", _row(best_power=power)) == expected


def test_reason_span_css_is_label_not_the_cells_mono_numeric_styling():
    rule = _rule(_style(_doc(_model([_tsection("x")]))), "td .reason")
    assert rule == {
        "font-family": "var(--font-sans)",
        "font-variant-numeric": "normal",
        "font-size": "var(--text-label)",
        "line-height": "var(--lh-label)",
        "font-weight": "var(--weight-semibold)",
        "color": "var(--color-ink-muted)",
        "white-space": "normal",
        "overflow-wrap": "anywhere",
    }
    assert "text-align" not in rule


class _PowerCells(html.parser.HTMLParser):
    """Collect each body row's Power ``td`` (its classes, its text and its reason spans)."""

    def __init__(self, power_index):
        super().__init__()
        self.power_index = power_index
        self.cells = []
        self._col = -1
        self._in_body = False
        self._cur = None
        self._in_reason = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "tbody":
            self._in_body = True
        elif tag == "tr" and self._in_body:
            self._col = -1
        elif tag in ("td", "th") and self._in_body:
            self._col += 1
            if self._col == self.power_index:
                self._cur = {"classes": (attrs.get("class") or "").split(), "text": "", "reasons": []}
        elif tag == "span" and self._cur is not None and attrs.get("class") == "reason":
            self._in_reason = True
            self._cur["reasons"].append("")

    def handle_endtag(self, tag):
        if tag == "tbody":
            self._in_body = False
        elif tag == "span" and self._in_reason:
            self._in_reason = False
        elif tag in ("td", "th") and self._cur is not None and self._col == self.power_index:
            self.cells.append(self._cur)
            self._cur = None

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"] += data
            if self._in_reason:
                self._cur["reasons"][-1] += data


def test_query_table_minus_one_power_row_has_one_reason_span_and_no_minus_one_dbm():
    rows = [_row(), _row(essid="Quiet", best_power=-1), _row(essid="Blank", best_power=None)]
    doc = _doc(_model([_qsection(_side(rows=rows, total=3))]))
    columns = list(query.RESULT_COLUMNS)
    parser = _PowerCells(columns.index("best_power"))
    parser.feed(_section_html(doc))
    assert len(parser.cells) == 3
    good, quiet, blank = parser.cells
    assert good["text"] == "-55 dBm" and good["reasons"] == []
    assert quiet["reasons"] == [report_copy.NO_READING_REASON]
    assert quiet["text"].startswith("—")
    assert blank["text"] == "—" and blank["reasons"] == []
    for cell in parser.cells:
        assert "num" in cell["classes"] and "mono" in cell["classes"]
        # the reason itself names "-1 dBm"; outside it, no -1 dBm reading is printed
        outside = cell["text"]
        for reason in cell["reasons"]:
            outside = outside.replace(reason, "")
        assert "-1 dBm" not in outside
    assert quiet["text"] == "— " + report_copy.NO_READING_REASON
    assert audit(doc).problems == []


@pytest.mark.parametrize(
    ("status", "as_of_n", "kwargs", "expected"),
    [
        ("no_sessions", 0, {}, "No sessions in scope for this section."),
        ("no_sessions", 0, {"outside_scope": True}, "names only sessions outside this run"),
        ("empty_scope", 1, {"scope_total": 0}, "There are no networks in Drive A."),
        ("empty_scope", 2, {"scope_total": 0}, "There are no networks in these 2 sessions."),
        ("no_match", 1, {}, 'No networks in Drive A match "WEP and open" (0 of 3,706).'),
        ("no_match", 2, {}, "No network observations across 2 sessions"),
    ],
)
def test_honest_arms_have_sentence_and_no_table(status, as_of_n, kwargs, expected):
    as_of = [_as_of(), _as_of("Drive B", "k2")][:as_of_n]
    side = _side(status, as_of=as_of, **kwargs)
    body = _section_html(_doc(_model([_qsection(side)])))
    assert expected in html.unescape(body)
    assert "<table" not in body and "<tr" not in body


def test_capped_section_shows_cap_line_above_table_and_stops_at_cap():
    rows = [_row(bssid=f"02:00:5e:00:{i // 256:02x}:{i % 256:02x}") for i in range(5001)]
    side = _side(rows=rows, total=7403, as_of=[_as_of(), _as_of("Drive B", "k2")])
    body = _section_html(_doc(_model([_qsection(side)])))
    cap = "Showing 5,000 of 7,403; export the query as CSV for all rows."
    assert cap in body
    assert body.index(cap) < body.index("<table")
    assert body.count("<tr>") == 5001  # head + 5,000 rows, not 5,001
    assert "network observations across 2 sessions" in body
    assert "counted once for each session" in body


def test_ok_without_cap_has_no_cap_line():
    body = _section_html(_doc(_model([_qsection(_side(rows=[_row()], total=1))])))
    assert "Showing 5,000" not in body


def test_refused_side_block_reason_and_ambiguous_sentence():
    missing = {"error": "the saved query this section names no longer exists", "operand": "x", "kind": "missing"}
    ambiguous = {"error": "ambiguous radius", "operand": "s", "kind": "ambiguous"}
    doc = _doc(
        _model(
            [
                _qsection(_side("refused", refusal=missing), 1),
                _qsection(_side("refused", refusal=ambiguous), 2),
            ]
        )
    )
    assert doc.count("✕ Section not computed") == 2
    assert "the saved query this section names no longer exists" in doc
    assert doc.count(report_copy.AMBIGUOUS_SENTENCE) == 1
    assert "Edit report" not in doc
    assert "<table" not in doc


def test_query_heading_override_and_deleted_saved_query():
    refusal = {"error": "gone", "operand": "x", "kind": "missing"}
    section = _qsection(_side("refused", refusal=refusal))
    section["saved_query"] = None
    assert "<h2><bdi>Saved query not found</bdi></h2>" in _doc(_model([section]))
    section["heading"] = "My <b> heading"
    assert "<h2><bdi>My &lt;b&gt; heading</bdi></h2>" in _doc(_model([section]))


def test_model_is_not_mutated():
    model = _every_arm_model()
    before = copy.deepcopy(model)
    _doc(model)
    assert model == before


def test_unknown_section_types_render_heading_and_as_of_only():
    section = _qsection(_side())
    section["type"] = "pqc"
    section["saved_query"] = None
    section["a"] = _side("ok", query=None)
    body = _section_html(_doc(_model([section])))
    assert "<h2><bdi>PQC posture</bdi></h2>" in body
    assert "As of Drive A" in body


# --- cross-session section (20-18) --------------------------------------------------


def _hl(count, of, label, **extra):
    return {"count": count, "of": of, "of_label": label, **extra}


def _cross(
    changes=(), capped=False, more=0, unavailable=None, comparability=None, sessions=None, explained=0
):
    sessions = sessions or [
        {"session_key": "k1", "label": "ref-drive run", "role": "baseline"},
        {"session_key": "k2", "label": "", "role": "comparison"},
        {"session_key": "k3", "label": "Airport loop", "role": "comparison"},
    ]
    base = "networks in the baseline"
    comp = "networks seen only in comparison drives"
    headline = {
        "persisting": _hl(1476, 2087, base),
        "changed": _hl(141, 2087, base, downgrades=12),
        "gone": _hl(218, 2087, base),
        "not_re_surveyed": _hl(23, 2087, base),
        "new": _hl(106, 211, comp),
        "first_observed": _hl(11, 211, comp),
        "randomized": _hl(1521, 3496, "distinct networks"),
        "security_explained": {
            **_hl(explained, 2087, base),
            "by_category": {"kismet_sae_only": explained},
        },
    }
    if unavailable is not None:
        headline = None
        sessions = []
    return {
        "sessions": sessions,
        "coverage_radius_m": 200,
        "radius_is_default": False,
        "headline": headline,
        "comparability": comparability
        if comparability is not None
        else [
            {"kind": "coverage_radius", "session_keys": [], "detail": "x"},
            {"kind": "band_differs", "session_keys": ["k3"], "detail": ""},
            {"kind": "mystery_kind", "session_keys": ["k3"], "detail": ""},
        ],
        "changes": list(changes),
        "changes_total": len(changes) + more,
        "changes_more": more,
        "capped": capped,
        "unavailable": unavailable,
    }


def _change(essid="Corp-Guest", bssid="00:00:0C", frm="wpa2", to="open", direction="downgrade", **over):
    return {
        "bssid": bssid,
        "essid": essid,
        "hidden": False,
        "security_from": frm,
        "security_to": to,
        "security_direction": direction,
        **over,
    }


def _cross_section(cs, index=1, **extra):
    side = _side("ok", cross_session=cs)
    section = _other_section("compare", side, index=index, **extra)
    section["radius_m"] = 200
    return section


def _unavailable(reason, **fields):
    return {"reason": reason, "drive_count": None, "label": None, "session_key": None, **fields}


def test_cross_session_blocks_render_in_ui_spec_order():
    cs = _cross([_change()])
    body = _section_html(_doc(_model([_cross_section(cs)])))
    text = _text_of(body)
    ordered = [
        "Cross-session comparison",
        "ref-drive run (earliest)",
        "Airport loop",
        "Coverage radius 200 m (default 150 m).",
        "Of 2,087 networks in the baseline:",
        "Of 211 networks seen only in comparison drives:",
        "Randomized: 1,521 of 3,496 distinct networks",
        "Security changes",
        "Corp-Guest",
    ]
    last = -1
    for piece in ordered:
        at = text.find(piece, last + 1)
        assert at > last, piece
        last = at
    assert "<a " not in body and "<script" not in body


def test_cross_warnings_render_setup_detail_and_new_kinds_escaped():
    cs = _cross(
        comparability=[
            {
                "kind": "setup_differs",
                "session_keys": ["k3"],
                "detail": "hop interval: 250 ms in the baseline, 200 ms in Airport loop <b>",
            },
            {"kind": "bands_from_channels", "session_keys": ["k3"], "detail": ""},
            {"kind": "bands_not_recorded", "session_keys": ["k3"], "detail": ""},
            {"kind": "setup_differs", "session_keys": ["k3"]},
        ]
    )
    out = report_export._cross_warnings(cs)
    assert "hop interval: 250 ms in the baseline, 200 ms in Airport loop &lt;b&gt;)." in out
    assert "<b>" not in out
    assert "worked out from the channels." in out
    assert "didn&#x27;t record which bands it captured" in out or "didn't record which bands it captured" in out
    assert "different capture setup from the baseline. Some differences" in out


def test_cross_session_strips_carry_denominators_and_downgrades():
    body = _section_html(_doc(_model([_cross_section(_cross())])))
    text = html.unescape(body)
    assert "persisting 1,476 \u00b7 changed 141 (12 downgrades) \u00b7 gone 218 \u00b7 not re-surveyed 23" in text
    assert "new 106 \u00b7 first observed 11" in text


def test_cross_session_scope_only_note_once_and_no_side_blocks():
    section = _cross_section(_cross(), delta_note="scope_only")
    body = _section_html(_doc(_model([section])))
    assert body.count(html.escape(report_copy.SCOPE_ONLY_NOTE, quote=True)) == 1
    assert "Scope A" not in body and "Scope B" not in body
    plain = _section_html(_doc(_model([_cross_section(_cross())])))
    assert html.escape(report_copy.SCOPE_ONLY_NOTE, quote=True) not in plain


def test_cross_session_unavailable_renders_one_sentence_only():
    for un, expect in (
        (_unavailable("drive_count", drive_count=1), "This section needs 2 to 8 drives; this scope has 1."),
        (_unavailable("drive_count", drive_count=0), "This section needs 2 to 8 drives; this scope has 0."),
        (
            _unavailable("unordered", label=HOSTILE, session_key="k9"),
            html.escape(compare_copy.UNORDERED_SUFFIX),
        ),
    ):
        body = _section_html(_doc(_model([_cross_section(_cross(unavailable=un))])))
        # WR-03: the inherited as-of line stays above; below it, exactly one sentence.
        as_of = f'<p class="note"><bdi>{html.escape(report_copy.as_of_line([_as_of()]), quote=True)}</bdi></p>'
        assert body.count(as_of) == 1
        assert body.replace(as_of, "").count("<p") == 1
        assert expect in body or html.escape(expect) in body
        assert "Security changes" not in body and "Coverage radius" not in body
    hostile = _section_html(
        _doc(_model([_cross_section(_cross(unavailable=_unavailable("unordered", label=HOSTILE, session_key="k9")))]))
    )
    assert HOSTILE not in hostile
    assert f"<bdi>{html.escape(HOSTILE, quote=True)}</bdi>" in hostile
    empty = _section_html(
        _doc(_model([_cross_section(_cross(unavailable=_unavailable("unordered", label="", session_key="k9")))]))
    )
    assert "<code><bdi>k9</bdi></code>" in empty


def test_cross_session_cap_line_only_when_capped_and_serves_changes_more():
    capped = _section_html(_doc(_model([_cross_section(_cross([_change()], capped=True, more=37))])))
    assert html.escape(compare_copy.changes_more(37), quote=True) in capped
    plain = _section_html(_doc(_model([_cross_section(_cross([_change()]))])))
    assert " more. The comparison table" not in plain


def test_cross_session_zero_changes_renders_sentence_not_table():
    body = _section_html(_doc(_model([_cross_section(_cross())])))
    assert compare_copy.NO_SECURITY_CHANGES in body
    assert "<table" not in body


def test_cross_session_table_headers_chips_and_direction():
    body = _section_html(_doc(_model([_cross_section(_cross([_change(), _change(essid="x", frm="open", to="wpa3", direction="upgrade")]))])))
    for header in compare_copy.CHANGES_HEADERS:
        assert f'<th scope="col">{header}</th>' in body
    text = html.unescape(body)
    assert "WPA2 \u2192 Open" in text and "\u2193 Downgrade" in text
    assert "Open \u2192 WPA3" in text and "\u2191 Upgrade" in text


def test_cross_session_warning_uses_glyph_label_and_skips_radius_and_unknown():
    body = _section_html(_doc(_model([_cross_section(_cross())])))
    text = html.unescape(body)
    assert "\u26a0 <bdi>Airport loop</bdi> captured different bands" in text
    assert text.count("\u26a0") == 1


def test_cross_session_hostile_values_stay_escaped_in_bdi():
    key_hostile = HOSTILE_ATTR + RLO
    sessions = [
        {"session_key": key_hostile, "label": "", "role": "baseline"},
        {"session_key": "k2", "label": HOSTILE + RLO, "role": "comparison"},
    ]
    cs = _cross([_change(essid=HOSTILE + RLO), _change(essid=HOSTILE_ATTR)], sessions=sessions)
    body = _section_html(_doc(_model([_cross_section(cs)])))
    assert HOSTILE not in body and HOSTILE_ATTR not in body and RLO not in body
    assert f"<bdi>{html.escape(HOSTILE, quote=True)}" in body
    assert audit(_doc(_model([_cross_section(cs)]))).problems == []


def test_cross_session_has_no_link_script_or_probe_field():
    body = _section_html(_doc(_model([_cross_section(_cross([_change()]))])))
    assert "href" not in body and "<script" not in body and "probe" not in body.lower()


def test_cross_warnings_name_the_collector_only_fields():
    cs = _cross(
        comparability=[
            {
                "kind": "collector_differs",
                "session_keys": ["k3"],
                "detail": "",
                "fields": ["mobile", "kismet_type"],
            }
        ]
    )
    out = html.unescape(report_export._cross_warnings(cs))
    assert "Fields only one collector captures are not compared across them: Mobile flag and Kismet type." in out
    assert "A security difference that one collector's record explains is not compared." in out


def test_cross_session_explained_line_after_no_changes_and_after_cap_line():
    line = html.escape(
        "21 security differences explained by the collector, not compared.", quote=True
    )
    body = _section_html(_doc(_model([_cross_section(_cross(explained=21))])))
    assert f'<p class="note">{line}</p>' in body
    order = [
        body.find("Security changes"),
        body.find(html.escape(compare_copy.NO_SECURITY_CHANGES, quote=True)),
        body.find(line),
    ]
    assert order == sorted(order) and min(order) >= 0
    capped = _section_html(
        _doc(_model([_cross_section(_cross([_change()], capped=True, more=37, explained=21))]))
    )
    assert capped.find(html.escape(compare_copy.changes_more(37), quote=True)) < capped.find(line)
    one = _section_html(_doc(_model([_cross_section(_cross(explained=1))])))
    assert "1 security difference explained by the collector, not compared." in one


def test_cross_session_explained_line_absent_at_zero():
    body = _section_html(_doc(_model([_cross_section(_cross())])))
    assert "explained by the collector" not in body


# --- pqc / summary / comparison sections (10.2-14) ----------------------------

GOLDEN = REPO / "frontend" / "src" / "test" / "report-copy-golden.json"


def _golden_cases():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]


def _posture(fixture):
    for c in _golden_cases():
        if c["group"] == "posture" and c["fixture"] == fixture:
            for a in c["args"]:
                if isinstance(a, dict) and "card_order" in a:
                    return copy.deepcopy(a)
    raise KeyError(fixture)


def _card_fixture(fixture):
    for c in _golden_cases():
        if c["builder"] == "summaryRows" and c.get("fixture") == fixture:
            return copy.deepcopy(c["args"][0])
    raise KeyError(fixture)


def _posture_side(*fixtures, status="ok", as_of_names=None):
    entries = []
    names = as_of_names or [f"Drive {i}" for i in range(len(fixtures))]
    for i, fx in enumerate(fixtures):
        entries.append(
            {"as_of": _as_of(names[i], f"k{i}"), "posture": _posture(fx)}
        )
    side = _side(status, as_of=[e["as_of"] for e in entries], posture=entries)
    return side


def _summary_side_of(*fixtures):
    entries = [
        {"as_of": _as_of(f"Drive {i}", f"k{i}"), "card": _card_fixture(fx)}
        for i, fx in enumerate(fixtures)
    ]
    return _side("ok", as_of=[e["as_of"] for e in entries], summary=entries)


def _other_section(kind, a, b=None, index=1, **extra):
    return {
        "index": index,
        "type": kind,
        "heading": None,
        "text": None,
        "saved_query_id": None,
        "saved_query": None,
        "a": a,
        "b": b,
        "deltas": extra.get("deltas"),
        "delta_note": extra.get("delta_note"),
        "parse_note": extra.get("parse_note"),
    }


def _text_of(doc):
    return "".join(audit(doc).text)


def test_pqc_section_renders_cards_in_card_order_with_served_titles():
    p = _posture("postureRef")
    side = _posture_side("postureRef")
    doc = _doc(_model([_other_section("pqc", side)]))
    assert audit(doc).problems == []
    titles = [report_posture_title(k, p) for k in p["card_order"]]
    found = re.findall(r"<h4><bdi>([^<]*)</bdi></h4>", doc)
    assert found[: len(titles)] == [html.escape(t, quote=True) for t in titles]
    ctx = report_posture.context_line(p)["text"]
    assert html.escape(ctx) in doc
    assert report_posture.method_note(p)["text"].split(" ")[0] in doc
    assert report_copy.EXPOSURE_HEADING in doc and report_copy.CAPTURED_HEADING in doc
    assert doc.index(report_copy.EXPOSURE_HEADING) < doc.index(report_copy.CAPTURED_HEADING)
    assert "<a " not in doc and "href" not in doc


def report_posture_title(key, p):
    return report_posture.card_copy(key, p)["title"]


def test_pqc_bars_use_only_served_pct_width():
    p = _posture("postureRef")
    doc = _doc(_model([_other_section("pqc", _posture_side("postureRef"))]))
    styles = re.findall(r'style="([^"]*)"', _section_html(doc))
    assert styles
    assert all(re.fullmatch(r"width:\d+(\.\d)?%", s) for s in styles), styles
    served = {b["pct"] for b in p["buckets"]}
    assert any(f"width:{report_copy.percent(x)}" in _section_html(doc) for x in served)


def test_pqc_no_element_ids_and_no_duplicates():
    two = _model([_other_section("pqc", _posture_side("postureRef", "postureRef"))])
    doc = _doc(two)
    assert " id=" not in _section_html(doc)


def test_pqc_not_parsed_notice_and_no_zero_figure():
    side = _posture_side("posturePre71")
    doc = _doc(_model([_other_section("pqc", side)]))
    body = _section_html(doc)
    assert html.escape(report_copy.NOT_PARSED_NOTICE) in body
    p = side["posture"][0]["posture"]
    assert p["beacons"] == "not_parsed"
    for key in p["card_order"]:
        view = report_posture.card_copy(key, p)
        if view["notParsed"] is not None:
            assert html.escape(view["notParsed"]["text"], quote=True) in body
            assert f"{DASH_}</span> not parsed" in body or f"{DASH_} not parsed" in body
    captured = report_posture.captured_card(p)
    if captured["notParsed"] is not None:
        assert html.escape(captured["notParsed"]["text"], quote=True) in body


DASH_ = "—"


def test_pqc_zero_ap_session_renders_heading_body_and_no_cards():
    side = _posture_side("postureZeroAp")
    body = _section_html(_doc(_model([_other_section("pqc", side)])))
    assert "This session holds no access points" in body
    assert "Nothing was captured in this session, so there is no posture to show." in body
    assert 'class="card"' not in body


def test_pqc_multi_session_side_has_one_block_per_session():
    side = _posture_side("postureRef", "postureTrackless", as_of_names=["Alpha", "Beta"])
    body = _section_html(_doc(_model([_other_section("pqc", side)])))
    assert body.index("Alpha") < body.index("Beta")
    assert body.count(f"<h3>{report_copy.EXPOSURE_HEADING}</h3>") == 2


def test_pqc_no_sessions_arm():
    side = _side("no_sessions", as_of=[])
    body = _section_html(_doc(_model([_other_section("pqc", side)])))
    assert report_copy.NO_SESSIONS_SENTENCE in body


def test_summary_rows_in_order_with_reasons():
    card = _card_fixture("cardNoMeta")
    side = _side("ok", as_of=[_as_of()], summary=[{"as_of": _as_of(), "card": card}])
    body = _section_html(_doc(_model([_other_section("summary", side)])))
    labels = [r["label"] for r in report_copy.summary_rows(card)]
    positions = [body.index(f"<th scope=\"row\">{label}</th>") for label in labels]
    assert positions == sorted(positions)
    assert f"{DASH_} <span class=\"muted\">{report_copy.NO_META_REASON}</span>" in body
    for label in ("Local start", "Duration"):
        assert label in body


def test_summary_trackless_card_says_no_gps_track():
    side = _side("ok", as_of=[_as_of()], summary=[{"as_of": _as_of(), "card": _card_fixture("cardNoTrack")}])
    body = _section_html(_doc(_model([_other_section("summary", side)])))
    assert "⊘ no GPS track" in body


def _delta(key, a, a_of, b, b_of, change, reason=None):
    return {"key": key, "a": a, "a_of": a_of, "b": b, "b_of": b_of, "change": change, "reason": reason}


def _compare_model(sections):
    return _model(
        sections,
        compare=_scope([_as_of("Drive B", "kb")]),
    )


def test_compare_pqc_deltas_first_then_interleaved_cards_with_side_tags():
    a = _posture_side("postureRef", as_of_names=["Drive A"])
    b = _posture_side("postureRef", as_of_names=["Drive B"])
    deltas = [_delta("bucket.broken_today", 410, 3706, 407, 3700, -3)]
    section = _other_section("pqc", a, b, deltas=deltas)
    doc = _doc(_compare_model([section]))
    assert audit(doc).problems == []
    body = _section_html(doc)
    assert body.index("Change (B − A)") < body.index('class="card"')
    assert "−3" in body and "280" not in body
    p = _posture("postureRef")
    titles = [html.escape(report_posture_title(k, p)) for k in p["card_order"]]
    tags = re.findall(r"Scope ([AB]) · Drive [AB][^<]*</bdi></p><div class=\"card\"><h5><bdi>([^<]*)</bdi>", body)
    expected = []
    for t in titles:
        expected += [("A", t), ("B", t)]
    assert tags[: len(expected)] == expected


def test_compare_deltas_precede_sides_for_query_and_stack_a_then_b():
    qa = _side(rows=[_row()], total=1, scope_total=3706)
    qb = _side(rows=[_row(essid="Other")], total=1, scope_total=3700, as_of=[_as_of("Drive B", "kb")])
    section = _qsection(qa)
    section["b"] = qb
    section["deltas"] = [_delta("matching", 280, 3706, 277, 3700, -3)]
    body = _section_html(_doc(_compare_model([section])))
    assert body.index("Change (B − A)") < body.index("<bdi>Cafe</bdi>") < body.index("<bdi>Other</bdi>")
    assert "−3" in body
    assert "277 of 3,700" in body


def test_compare_summary_one_session_has_no_per_side_table():
    a = _summary_side_of("cardHappy")
    b = _summary_side_of("cardHappy")
    deltas = [_delta("aps", 3706, None, 3700, None, -6), _delta("duration_s", 6420, None, 6000, None, None, "not_a_count")]
    section = _other_section("summary", a, b, deltas=deltas)
    body = _section_html(_doc(_compare_model([section])))
    assert body.count("<table>") == 1
    assert "not a count" in body
    assert "Scope A" in body and "Scope B" in body


def test_compare_empty_scope_delta_never_zero_of_zero():
    a = _posture_side("postureRef")
    b = _posture_side("postureRef")
    deltas = [_delta("bucket.broken_today", 0, 0, 5, 10, None, "empty_scope")]
    section = _other_section("pqc", a, b, deltas=deltas)
    body = _section_html(_doc(_compare_model([section])))
    assert "No networks in scope" in body and "not computed" in body
    assert "0 of 0" not in body


def test_compare_multi_session_sentence_and_no_deltas_table():
    a = _posture_side("postureRef", "postureTrackless")
    b = _posture_side("postureRef")
    section = _other_section("pqc", a, b, delta_note="multi_session")
    body = _section_html(_doc(_compare_model([section])))
    assert html.escape(report_copy.MULTI_SESSION_DELTA_NOTE) in body
    assert "Change (B − A)" not in body


def test_compare_parse_state_note_rendered_when_served():
    a = _posture_side("posturePre71")
    b = _posture_side("postureRef")
    section = _other_section("pqc", a, b, deltas=[], parse_note={"csv_side": "A", "ie_side": "B"})
    body = _section_html(_doc(_compare_model([section])))
    assert html.escape(report_copy.parse_state_note("A", "B")) in body


def test_compare_deltas_colour_free():
    a = _posture_side("postureRef")
    b = _posture_side("postureRef")
    deltas = [_delta("bucket.broken_today", 410, 3706, 400, 3700, -10), _delta("bucket.unknown", 1, 3706, 5, 3700, 4)]
    body = _section_html(_doc(_compare_model([_other_section("pqc", a, b, deltas=deltas)])))
    table = body[body.index("<table>") : body.index("</table>")]
    assert "danger" not in table and "success" not in table and "class=\"f-" not in table
    assert "+4" in table and "−10" in table


def test_card_bar_width_is_percent_builder_output(monkeypatch):
    seen = []
    real = report_copy.percent
    monkeypatch.setattr(report_copy, "percent", lambda n: (seen.append(n), real(n))[1])
    _doc(_model([_other_section("pqc", _posture_side("postureRef"))]))
    assert seen


# --- probe census (D-283) ---------------------------------------------------------

REPORT_MODULES = (
    "backend/reports.py",
    "backend/report_render.py",
    "backend/report_export.py",
    "backend/report_copy.py",
    "backend/report_posture.py",
    "backend/compare_copy.py",
    "backend/compare_run.py",
)
PROBE_NAMES = frozenset({"probes", "network_detail"})
_PROBE_TABLE = re.compile(r"\bprobe\b", re.IGNORECASE)


def _docstring_ids(tree):
    ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def probe_findings(source):
    """Every probe-accessor reference in ``source``: attributes, names, imports, literals."""
    tree = ast.parse(source)
    skip = _docstring_ids(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in PROBE_NAMES:
            found.append((node.lineno, f"attribute {node.attr}"))
        elif isinstance(node, ast.Name) and node.id in PROBE_NAMES:
            found.append((node.lineno, f"name {node.id}"))
        elif isinstance(node, ast.alias) and node.name.split(".")[-1] in PROBE_NAMES:
            found.append((node.lineno, f"import {node.name}"))
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skip
            and _PROBE_TABLE.search(node.value)
        ):
            found.append((node.lineno, f"literal {node.value[:40]!r}"))
    return found


def test_no_report_module_reads_probes():
    for module in REPORT_MODULES:
        source = (REPO / module).read_text(encoding="utf-8")
        assert probe_findings(source) == [], module


def test_probe_census_flags_a_planted_reader_and_exempts_a_docstring():
    planted = (
        '"""This module never calls probes or network_detail; it says so."""\n'
        "from backend import queries\n"
        "def leak(db):\n"
        "    return queries.probes(db, 1)\n"
        "def sql():\n"
        '    return "SELECT essid FROM probe"\n'
        "def detail(db):\n"
        "    return queries.network_detail(db, 1, 'x')\n"
    )
    kinds = {what.split()[0] for _, what in probe_findings(planted)}
    assert kinds == {"attribute", "literal"}
    lines = [n for n, _ in probe_findings(planted)]
    assert 4 in lines and 6 in lines and 8 in lines and 1 not in lines
    imported = probe_findings("from backend.queries import probes\n")
    assert imported and imported[0][1] == "import probes"
    assert probe_findings('"""probes everywhere"""\nx = 1\n') == []


def test_probe_census_covers_all_seven_report_and_compare_modules():
    names = {path.name for path in (REPO / "backend").glob("report*.py")}
    assert names >= {pathlib.Path(m).name for m in REPORT_MODULES if pathlib.Path(m).name.startswith("report_")}
    assert {"compare_copy.py", "compare_run.py"} <= {pathlib.Path(m).name for m in REPORT_MODULES}
    assert all((REPO / m).is_file() for m in REPORT_MODULES)


# --- full-export audits over real data -------------------------------------------

_VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}
_RUN_NOW = datetime.datetime(2026, 10, 4, 12, 0, 0, tzinfo=datetime.UTC)
_RUN_ID = iter(range(10000))


def _cond(field, op, **kw):
    return {"field": field, "op": op, **kw}


def _tree(cond):
    return json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [cond]}]}
    )


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _save(db, cond, name):
    return saved_queries.create_saved(db, name, _tree(cond), _VIEW)["id"]


def _build(db, sections, scope, compare_to=None):
    definition = {"v": 1, "default_scope": scope, "sections": sections}
    made = reports.create_report(db, f"export-{next(_RUN_ID)}", json.dumps(definition))
    entry = reports.get_report(db, made["id"])
    return report_render.build(db, entry, None, compare_to, now=_RUN_NOW)


def _copy(src, tmp_path):
    db = str(tmp_path / "work.db")
    shutil.copyfile(src, db)
    return db


def _interleaves(section):
    a, b = section["a"], section["b"]
    return (
        len(a["posture"] or []) == 1
        and len(b["posture"] or []) == 1
        and a["posture"][0]["posture"]["aps"] > 0
        and b["posture"][0]["posture"]["aps"] > 0
    )


def _expected_sentences(model):
    """Every sentence of the run model's copy, in section order (D-289)."""
    out = []
    for section in model["sections"]:
        kind = section["type"]
        if kind == "text":
            continue
        heading = report_copy.section_heading(section)
        if heading is not None:
            out.append(heading)
        if section["b"] is not None:
            for key in ("a", "b"):
                line = report_copy.as_of_line(section[key]["as_of"])
                if line is not None:
                    out.append(line)
        for key in ("a", "b"):
            side = section[key]
            if side is None:
                continue
            line = report_copy.as_of_line(side["as_of"])
            if line is not None and (section["b"] is None or kind == "query"):
                out.append(line)
            if kind == "query" and side["query"] is not None and side["status"] == "ok":
                q = side["query"]
                out.append(report_copy.query_readout(q["total"], q["scope_total"], side["as_of"]))
            if kind == "pqc" and section["b"] is not None and _interleaves(section):
                if key == "b":
                    continue
                pa = section["a"]["posture"][0]["posture"]
                pb = section["b"]["posture"][0]["posture"]
                out.append(report_posture.context_line(pa)["text"])
                out.append(report_posture.context_line(pb)["text"])
                for card in pa["card_order"]:
                    title = report_posture.card_copy(card, pa)["title"]
                    out.extend([title, title])
            elif kind == "pqc":
                for entry in side["posture"] or []:
                    p = entry["posture"]
                    out.append(report_posture.context_line(p)["text"])
                    for card in p["card_order"]:
                        view = report_posture.card_copy(card, p)
                        if view is not None:
                            out.append(view["title"])
            if kind == "summary" and section["b"] is None:
                for entry in side["summary"] or []:
                    out.extend(r["label"] for r in report_copy.summary_rows(entry["card"]))
    return out


def _assert_in_order(text, sentences):
    cursor = 0
    for sentence in sentences:
        at = text.find(sentence, cursor)
        assert at >= 0, f"missing or out of order: {sentence!r}"
        cursor = at + len(sentence)


def _export(model):
    return report_export.html_bytes(model, now=NOW, version="0.1.0")


def test_two_drive_comparison_export(two_drive_compare_db, tmp_path):
    db = _copy(two_drive_compare_db, tmp_path)
    k1, k2 = _keys(db)
    wo = _save(db, _cond("security", "any_of", value=["wep", "open"]), "wo")
    every = _save(
        db, _cond("tier", "any_of", value=["measured", "interpolated", "not_located"]), "all"
    )
    sections = [
        {"type": "query", "saved_query_id": wo, "heading": None},
        {"type": "pqc"},
        {"type": "summary"},
    ]
    model = _build(
        db,
        sections,
        {"kind": "sessions", "sessions": [k1]},
        {"kind": "sessions", "sessions": [k2]},
    )
    doc = _export(model)
    parsed = audit(doc)
    assert parsed.problems == []
    text = "".join(parsed.text)
    # D-783 (30-17): pinned on the invented pair; per session, count(*) FROM ap_session WHERE
    # session_id = N AND security_class IN ('wep','open') AND bssid NOT IN (placeholders) (D-337/D-340)
    assert "390 of 2,603" in text and "260 of 2,473" in text and "−130" in text
    assert text.index("Change (B − A)") < text.index("PQC posture")
    _assert_in_order(text, _expected_sentences(model))

    both = _build(
        db,
        [{"type": "query", "saved_query_id": every, "heading": None}],
        {"kind": "sessions", "sessions": [k1, k2]},
    )
    capped = _export(both).decode("utf-8")
    assert audit(capped).problems == []
    # D-783 (30-17): count(*) FROM ap_session WHERE bssid NOT IN (placeholders) over both
    # sessions of the invented pair (D-337/D-340)
    assert "Showing 5,000 of 5,076" in capped
    body = capped[capped.index("<tbody>") : capped.index("</tbody>")]
    assert body.count("<tr>") == 5000


# --- capture_bdi: raw capture fields (phase 14, D-368, D-369) ---


def test_capture_bdi_escapes_then_html_escapes_then_isolates():
    bs = chr(92)
    assert report_export.capture_bdi("a" + chr(0x1B) + "<b>") == "<bdi>a" + bs + "x1b&lt;b&gt;</bdi>"
    assert report_export.capture_bdi(None) == report_export.bdi(None)


def test_hostile_capture_fields_render_as_inert_visible_tokens():
    bs = chr(92)
    essid = "<img src=x onerror=alert(1)>" + chr(0x202E) + chr(0)
    name = "Drive" + chr(0x1B) + "<i>"
    key = "k" + chr(0x0A) + "<u>"
    model = _model(
        [_qsection(_side(rows=[_row(essid=essid, session_name=name)], total=1))],
        scope=_scope([_as_of(key=key)]),
    )
    doc = _doc(model)
    assert "<img" not in doc
    assert "&lt;img" in doc
    assert "<i>" not in doc
    assert "<u>" not in doc
    assert "<bdi>" + "&lt;img src=x onerror=alert(1)&gt;" + bs + "u202e" + bs + "x00</bdi>" in doc
    assert "<bdi>Drive" + bs + "x1b&lt;i&gt;</bdi>" in doc
    assert '<span class="mono"><bdi>k' + bs + "x0a&lt;u&gt;</bdi></span>" in doc
    live = [c for c in doc if unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t\r"]
    assert live == []


def test_backslash_in_session_name_is_doubled_once_in_a_sentence():
    bs = chr(92)
    doc = _doc(_model([_tsection("x")], scope=_scope([_as_of(name="a" + bs + "b")])))
    assert "a" + bs + bs + "b" in doc
    assert "a" + bs * 4 + "b" not in doc


def test_cross_session_carries_the_as_of_line_like_the_run_view():
    """WR-03: the export names the drive snapshots the comparison covered, as the app does."""
    sessions = [_as_of("ref-drive run", "k1"), _as_of("Airport loop", "k3", "2026-09-13T09:00:00")]
    line = report_copy.as_of_line(sessions)
    section = _cross_section(_cross([_change()]))
    section["a"]["as_of"] = sessions
    body = _section_html(_doc(_model([section])))
    text = _text_of(body)
    assert text.count(line) == 1
    assert text.index("Cross-session comparison") < text.index(line) < text.index("ref-drive run (earliest)")
    noted = _cross_section(_cross(), delta_note="scope_only")
    noted["a"]["as_of"] = sessions
    text = _text_of(_section_html(_doc(_model([noted]))))
    assert text.index(line) < text.index(report_copy.SCOPE_ONLY_NOTE)


def test_cross_session_drive_list_is_not_double_numbered():
    """WR-04: each drive <li> carries its own letter, so the <ol> drops its markers."""
    doc = _doc(_model([_cross_section(_cross([_change()]))]))
    assert '<ol class="drives">' in _section_html(doc)
    rule = _rule(_style(doc), "ol.drives")
    assert rule.get("list-style") == "none"
    assert rule.get("padding") == "0"


# --- Phase 25-10: PMF, Mobile and Span report cells (D-611, D-621, UI-SPEC section 8) ------

_NA_AIR = {"state": "na", "value": None, "reason": "airodump"}


def _unk(reason):
    return {"state": "unknown", "value": None, "reason": reason}


def _val(v):
    return {"state": "value", "value": v, "reason": None}


def _reason_of(cell):
    return re.findall(r'<span class="reason">(.*?)</span>', cell)


def test_new_columns_have_headers_and_follow_result_order():
    cols = list(query.RESULT_COLUMNS)
    assert cols.index("mobile") == cols.index("kismet_type") + 1
    assert cols.index("span_m") == cols.index("mobile") + 1
    assert cols.index("pmf") == cols.index("pqc_nist") + 1
    assert report_export._header("pmf") == "PMF"
    assert report_export._header("mobile") == "Mobile"
    assert report_export._header("span_m") == "Span"


def test_pmf_cell_three_states():
    cell = report_export._cell_html
    assert cell("pmf", _row(pmf=_val("capable"))) == "Capable, not required"
    assert cell("pmf", _row(pmf=_val("required"))) == "Required"
    for reason, kind, cause in (
        ("no_beacon", "airodump", "no beacon parsed"),
        ("no_beacon", "kismet", "no advertised SSID record"),
        ("beacons_not_parsed", "airodump", "beacons not parsed"),
        ("pre_v3", "kismet", "ingested before PROWL read it"),
    ):
        html_ = cell("pmf", _row(pmf=_unk(reason), collector_kind=kind))
        assert html_ == f'— <span class="reason">{cause}</span>', (reason, kind)
    na = cell("pmf", _row(pmf=_NA_AIR))
    assert na == "n/a (not captured by airodump)"


def test_mobile_cell_three_states():
    cell = report_export._cell_html
    assert cell("mobile", _row(mobile=_val(True))) == "Yes"
    assert cell("mobile", _row(mobile=_val(False))) == "No"
    assert cell("mobile", _row(mobile=_NA_AIR)) == "n/a (not captured by airodump)"
    got = cell("mobile", _row(mobile=_unk("no_location"), collector_kind="kismet"))
    assert got == '— <span class="reason">no location recorded</span>'
    got = cell("mobile", _row(mobile=_unk("bad_box"), collector_kind="kismet"))
    assert got == '— <span class="reason">location box failed a check</span>'


def test_span_cell_three_states():
    cell = report_export._cell_html
    assert cell("span_m", _row(span_m=_val(4321.5))) == "4.4 km"
    assert cell("span_m", _row(span_m=_val(999.9))) == "999 m"
    assert cell("span_m", _row(span_m=_val(0.0))) == "0 m"
    assert cell("span_m", _row(span_m=_NA_AIR)) == "n/a (not captured by airodump)"
    got = cell("span_m", _row(span_m=_unk("no_location"), collector_kind="kismet"))
    assert got == '— <span class="reason">no location recorded</span>'


def test_new_cells_never_print_a_dict_none_or_blank():
    states = [_val("absent"), _NA_AIR, _unk("no_beacon"), _unk("pre_v3"), None, {}]
    for state in states:
        row = _row(pmf=state, mobile=state, span_m=state)
        for col in ("pmf", "mobile", "span_m"):
            got = report_export._cell_html(col, row)
            assert "{'state'" not in got and "None" not in got and "{}" not in got, (col, state)
            assert got.strip() != "" and got != "0", (col, state)


def test_query_table_prints_the_new_columns_with_visible_reasons():
    rows = [
        _row(pmf=_val("capable"), mobile=_val(True), span_m=_val(2500.0), collector_kind="kismet"),
        _row(essid="Air", pmf=_unk("beacons_not_parsed"), mobile=_NA_AIR, span_m=_NA_AIR,
             collector_kind="airodump"),
    ]
    doc = _doc(_model([_qsection(_side(rows=rows, total=2))]))
    body = _section_html(doc)
    heads = re.findall(r'<th scope="col">(.*?)</th>', body)
    assert {"PMF", "Mobile", "Span"} <= set(heads)
    assert "Capable, not required" in body and "2.5 km" in body
    assert body.count("n/a (not captured by airodump)") >= 2
    assert '<span class="reason">beacons not parsed</span>' in body
    assert "{'state'" not in body


def test_saved_view_without_the_new_ids_in_hide_shows_them():
    # D-630: a view stored before this phase names none of pmf, mobile, span_m in its hide list.
    saved = _saved(hide=["vendor", "band"])
    doc = _doc(_model([_qsection(_side(rows=[_row()], total=1), saved=saved)]))
    heads = re.findall(r'<th scope="col">(.*?)</th>', _section_html(doc))
    assert {"PMF", "Mobile", "Span"} <= set(heads)
    hidden = _saved(hide=["pmf", "mobile", "span_m"])
    doc = _doc(_model([_qsection(_side(rows=[_row()], total=1), saved=hidden)]))
    heads = re.findall(r'<th scope="col">(.*?)</th>', _section_html(doc))
    assert not ({"PMF", "Mobile", "Span"} & set(heads))


# --- Phase 25 plan 13: collector always exported, disclosure line, Kismet type unknown ---


def _disc(*segments, fields=("pmf",)):
    return {"fields": list(fields), "segments": list(segments)}


_PMF_ROW_SEG = {
    "field": "pmf",
    "scope": "row",
    "collector": "kismet",
    "reason": "no_rsn_element",
    "sessions": 1,
    "rows": 4,
}


def _disc_section(disclosure, saved=None, rows=None):
    side = _side(rows=[_row()] if rows is None else rows, total=1)
    side["query"]["disclosure"] = disclosure
    return _qsection(side, saved=saved)


def test_collector_column_is_always_exported_even_when_the_view_hides_it():
    # D-623: the app may hide Collector; the handed-off file never does (T-25-39).
    saved = _saved(hide=["collector", "pmf", "vendor"])
    doc = _doc(_model([_disc_section(None, saved=saved)]))
    body = _section_html(doc)
    heads = re.findall(r'<th scope="col">(.*?)</th>', body)
    assert "Collector" in heads
    assert "PMF" not in heads and "Vendor" not in heads
    assert body.count("<tr>") == 2
    row = body.split("<tbody>")[1]
    assert len(re.findall(r"<td", row)) + len(re.findall(r"<th scope=\"row\"", row)) == len(heads)


def test_hiding_collector_in_the_app_still_validates():
    # The in-app view stays free to hide it: only the export subtracts it.
    view = {"hide": ["collector"], "sort": "best_power", "dir": "desc"}
    assert query.validate_view(view)["hide"] == ["collector"]
    assert "collector" in report_export._visible(_saved(hide=["collector"]))


def test_disclosure_line_prints_once_above_the_table_escaped():
    line = report_copy.disclosure_line(_disc(_PMF_ROW_SEG))
    doc = _doc(_model([_disc_section(_disc(_PMF_ROW_SEG))]))
    body = _section_html(doc)
    assert body.count(html.escape(line, quote=True)) == 1 or body.count(line) == 1
    assert body.index("Never matched") < body.index("<table")
    assert chr(0x202E) not in doc


def test_a_section_without_a_disclosure_prints_no_line():
    doc = _doc(_model([_disc_section(None)]))
    assert "Never matched" not in doc and "could test" not in _section_html(doc)


def test_kismet_type_unknown_prints_dash_and_visible_reason():
    cell = report_export._cell_html
    got = cell("kismet_type", _row(collector_kind="kismet", kismet_type=None))
    assert got == f'— <span class="reason">{field_state.KISMET_TYPE_CAUSE}</span>'
    assert cell("kismet_type", _row(collector_kind="airodump")) == "n/a (not captured by airodump)"
    assert "Wi-Fi AP" in cell("kismet_type", _row(collector_kind="kismet", kismet_type="Wi-Fi AP"))


def test_not_captured_airodump_is_imported_not_redeclared():
    assert not hasattr(report_export, "NOT_CAPTURED_AIRODUMP")
    assert "NOT_CAPTURED_AIRODUMP = " not in pathlib.Path(report_export.__file__).read_text()


def test_a_no_match_section_still_prints_the_disclosure_line():
    side = _side(status="no_match", rows=[], total=0)
    side["query"]["disclosure"] = _disc(_PMF_ROW_SEG)
    doc = _doc(_model([_qsection(side)]))
    assert "Never matched, because the condition could not be tested" in _section_html(doc)
