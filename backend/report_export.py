"""The handoff HTML of a report run (phase 10.2, RPT-04, D-282..D-286).

Pure: no SQL, no executor, no I/O beyond building bytes. The new untrusted boundary is
the handed-off file (D-285): every interpolated value is html.escape(quote=True);
untrusted text is wrapped in <bdi>; there is no raw-HTML path, no script and no URL.

The document is built by stdlib string building (no template engine). Every sentence
comes from the golden-pinned ``report_copy`` builders; this module only escapes and
arranges. Part 1 (plan 10.2-13): document shell, provenance, text and query sections. Part 2
(plan 10.2-14): PQC, summary and comparison sections. There is deliberately no probe
accessor here (D-283).
"""

import datetime
import html
import importlib.metadata
import math

from backend import (
    compare,
    compare_copy,
    field_state,
    query,
    query_export,
    report_copy,
    report_posture,
)
from backend.capture_text import escape_capture

#: Token name -> value, copied from frontend/src/styles/tokens.css for exactly the tokens
#: the exported file uses (UI-SPEC "Exported file palette"). A parity test parses
#: tokens.css and asserts every entry matches. No accent and no data-blue token: the file
#: holds nothing interactive, so the colour that means "you can act on this" has no job.
EXPORT_TOKENS = (
    ("--color-bg", "#F4F5F9"),
    ("--color-surface", "#ffffff"),
    ("--color-surface-sunken", "#f3f4f6"),
    ("--color-border", "#DCDAE6"),
    ("--color-border-strong", "#d1d5db"),
    ("--color-ink", "#111827"),
    ("--color-ink-muted", "#4A4565"),
    ("--color-ink-subtle", "#6A6585"),
    ("--color-danger", "#b91c1c"),
    ("--color-danger-tint", "#fef2f2"),
    ("--color-warning", "#92400e"),
    ("--color-warning-tint", "#fffbeb"),
    ("--color-success", "#15803d"),
    ("--color-success-tint", "#f0fdf4"),
    ("--color-neutral", "#4b5563"),
    ("--color-neutral-tint", "#f3f4f6"),
    ("--text-label", "13px"),
    ("--lh-label", "1.4"),
    ("--text-body", "14px"),
    ("--lh-body", "1.5"),
    ("--text-head", "20px"),
    ("--lh-head", "1.2"),
    ("--text-disp", "28px"),
    ("--lh-disp", "1.2"),
    ("--weight-normal", "400"),
    ("--weight-semibold", "600"),
    ("--space-xs", "4px"),
    ("--space-sm", "8px"),
    ("--space-md", "16px"),
    ("--space-lg", "24px"),
    ("--space-xl", "32px"),
    ("--radius-sm", "6px"),
    ("--radius-md", "6px"),
    ("--radius-lg", "6px"),
    ("--radius-bar", "0"),
    (
        "--font-sans",
        (
            '"Instrument Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, '
            '"Helvetica Neue", Arial, sans-serif'
        ),
    ),
    (
        "--font-mono",
        (
            '"JetBrains Mono", ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, '
            '"Liberation Mono", monospace'
        ),
    ),
    ("--posture-bar-h", "16px"),
    ("--posture-rowbar-h", "8px"),
    ("--posture-rowbar-w", "96px"),
    ("--posture-seg-min", "4px"),
)

CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
)
MINUS = "−"  # U+2212, the sign character the UI-SPEC writes in the UTC offset
HIDDEN_LABEL = "<hidden>"
DASH = report_copy.UNKNOWN_GLYPH
_UTC = datetime.UTC

_LAYOUT_CSS = """
*{box-sizing:border-box}
body{margin:0 auto;max-width:1152px;padding:var(--space-lg);background:var(--color-bg);\
color:var(--color-ink);font-family:var(--font-sans);font-size:var(--text-body);\
line-height:var(--lh-body);font-weight:var(--weight-normal)}
h1{font-size:var(--text-disp);line-height:var(--lh-disp);font-weight:var(--weight-semibold);\
margin:0 0 var(--space-md)}
h2{font-size:var(--text-head);line-height:var(--lh-head);font-weight:var(--weight-semibold);\
margin:0 0 var(--space-sm)}
h3,h4{font-size:var(--text-body);font-weight:var(--weight-semibold);margin:var(--space-md) 0 \
var(--space-xs)}
p{margin:0 0 var(--space-sm)}
hr{border:0;border-top:1px solid var(--color-border);margin:var(--space-xl) 0}
dl.prov{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:var(--space-sm) var(--space-md);\
margin:0 0 var(--space-md);padding:var(--space-md);background:var(--color-surface);\
border:1px solid var(--color-border);border-radius:var(--radius-lg)}
dl.prov dt{font-size:var(--text-label);line-height:var(--lh-label);\
font-weight:var(--weight-semibold);color:var(--color-ink-muted)}
dl.prov dd{margin:0;min-width:0;overflow-wrap:anywhere}
.snapshot{background:var(--color-surface);border:1px solid var(--color-border);\
border-radius:var(--radius-lg);padding:var(--space-md);margin:0 0 var(--space-md)}
.snapshot p{margin:0}
.mono,pre{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
pre{margin:var(--space-xs) 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
.muted{color:var(--color-ink-muted)}
td .reason{font-family:var(--font-sans);font-variant-numeric:normal;font-size:var(--text-label);\
line-height:var(--lh-label);font-weight:var(--weight-semibold);color:var(--color-ink-muted);\
white-space:normal;overflow-wrap:anywhere}
.sec{margin:0 0 var(--space-xl)}
.scroll{overflow-x:auto}
ol.drives{list-style:none;margin:0 0 var(--space-sm);padding:0}
table{border-collapse:collapse;width:100%;background:var(--color-surface)}
th,td{text-align:left;padding:var(--space-xs) var(--space-sm);min-height:44px;\
border-bottom:1px solid var(--color-border);vertical-align:top}
th{font-size:var(--text-label);line-height:var(--lh-label);font-weight:var(--weight-semibold);\
color:var(--color-ink-muted);background:var(--color-surface-sunken)}
td.num{text-align:right}
.refused{background:var(--color-surface);border:1px solid var(--color-border);\
border-inline-start:2px solid var(--color-danger);border-radius:var(--radius-lg);\
padding:var(--space-md)}
.refused .label{display:block;font-size:var(--text-label);line-height:var(--lh-label);\
font-weight:var(--weight-semibold);color:var(--color-danger)}
.note{color:var(--color-ink-muted)}
.tag{font-size:var(--text-label);line-height:var(--lh-label);font-weight:var(--weight-semibold);\
color:var(--color-ink-muted);margin:0 0 var(--space-xs)}
.notice{background:var(--color-warning-tint);color:var(--color-ink);border-radius:var(--radius-md);\
padding:var(--space-sm) var(--space-md);margin:0 0 var(--space-sm)}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-md);\
margin:0 0 var(--space-md)}
.cell{min-width:0;display:flex;flex-direction:column}
.card{background:var(--color-surface);border:1px solid var(--color-border);\
border-radius:var(--radius-lg);padding:var(--space-md);margin:0 0 var(--space-md);height:100%}
.grid .card{margin:0}
.cell .card{height:auto;flex:1 1 auto}
.card h4,.card h5{margin:0 0 var(--space-xs)}
.denom{color:var(--color-ink-muted);margin:0 0 var(--space-sm)}
dl.stats{display:flex;flex-wrap:wrap;gap:var(--space-md);margin:0 0 var(--space-sm)}
dl.stats dt{font-size:var(--text-label);line-height:var(--lh-label);\
font-weight:var(--weight-semibold);color:var(--color-ink-muted)}
dl.stats dd{margin:0;font-variant-numeric:tabular-nums}
dl.stats dd.disp{font-size:var(--text-head);line-height:var(--lh-head);\
font-weight:var(--weight-semibold)}
dl.stats dd.sub{color:var(--color-ink-muted)}
.bar{display:flex;height:var(--posture-bar-h);background:var(--color-surface-sunken);\
border-radius:var(--radius-bar);overflow:hidden;margin:0 0 var(--space-sm)}
.bar .seg{display:block;min-width:var(--posture-seg-min);height:100%}
.rowbar{display:block;width:var(--posture-rowbar-w);height:var(--posture-rowbar-h);\
background:var(--color-surface-sunken);border-radius:var(--radius-bar);overflow:hidden}
.rowbar .fill{display:block;height:100%}
.f-danger{background:var(--color-danger)}
.f-warning{background:var(--color-warning)}
.f-success{background:var(--color-success)}
.f-neutral{background:var(--color-neutral)}
.f-ink-muted{background:var(--color-ink-muted)}
.f-outline{background:var(--color-surface);border:1px solid var(--color-ink-muted)}
td.barcell{width:var(--posture-rowbar-w)}
tbody.group{border-top:2px solid var(--color-border-strong)}
th.indent{padding-inline-start:var(--space-lg)}
.zero{font-weight:var(--weight-semibold);margin:0 0 var(--space-xs)}
@media(max-width:1023px){.grid{grid-template-columns:minmax(0,1fr)}}
@media print{body{background:#ffffff;max-width:none}\
.refused,table,tr,.snapshot,.card{break-inside:avoid}thead{display:table-header-group}}
"""


def esc(value):
    """``html.escape(quote=True)`` of ``str(value)``; ``None`` is the empty string."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def bdi(value):
    """Escaped, then isolated for bidi: a U+202E in capture text cannot reorder siblings."""
    return "<bdi>" + esc(value) + "</bdi>"


def capture_bdi(value):
    """Raw capture text (essid, session name, session key) for the exported file.

    Same vocabulary as the app (D-368): ``escape_capture`` turns controls and bidi/format
    characters into visible tokens (D-369), THEN ``html.escape`` runs last so the markup
    metacharacters of the original text are neutralised, THEN ``<bdi>`` isolates it. Use it
    for raw fields only; sentences from ``report_copy`` are already escaped and keep
    ``bdi`` so nothing is escaped twice.
    """
    if value is None:
        return bdi(None)
    return "<bdi>" + esc(escape_capture(str(value))) + "</bdi>"


def _css():
    root = "".join(f"{name}:{value};" for name, value in EXPORT_TOKENS)
    return ":root{" + root + "}" + _LAYOUT_CSS


def _head(title):
    return (
        '<head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{esc(CSP)}">'
        '<meta name="referrer" content="no-referrer">'
        '<meta name="viewport" content="width=device-width">'
        f"<title>{esc(title)}</title><style>{_css()}</style></head>"
    )


def prowl_version():
    """The installed package version, or ``unknown`` when there is none (Pitfall 12)."""
    try:
        return importlib.metadata.version("prowl")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _offset_text(offset):
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else MINUS
    hh, mm = divmod(abs(minutes), 60)
    return f"UTC{sign}{hh:02d}:{mm:02d}"


def _generated_line(now):
    """Two labelled clocks, because they differ (Pitfall 11)."""
    utc = now.astimezone(_UTC)
    local = now.astimezone()
    local_text = report_copy.local_date_time(local.strftime("%Y-%m-%dT%H:%M"))
    return (
        f"{utc.strftime('%Y-%m-%d %H:%M')} UTC · {local_text} "
        f"on the computer that produced it ({_offset_text(local.utcoffset())})"
    )


def _utc_now():
    return query_export._utc_now()


def export_filename(report_name, now):
    """``<sanitised name>-YYYY-MM-DD.html`` through the one sanitiser (D-285)."""
    return query_export.export_filename(report_name, now, ext="html", fallback="report")


# --- provenance ----------------------------------------------------------------


def _scope_dd(scope):
    sessions = scope["sessions"]
    parts = []
    if scope["kind"] == "dates":
        parts.append(f"<div>{bdi(report_copy.scope_description(scope))}</div>")
    if not sessions and scope["kind"] != "dates":
        parts.append(f"<div>{esc('No sessions')}</div>")
    for s in sessions:
        parts.append(
            f"<div>{bdi(report_copy.as_of_text(s))} · session_key "
            f'<span class="mono">{capture_bdi(s["session_key"])}</span></div>'
        )
    return "".join(parts)


def _undatable(model):
    seen = {}
    for scope in (model["scope"], model.get("compare_to")):
        if scope is None:
            continue
        for u in scope["undatable"]:
            seen.setdefault(u["session_key"], u)
    return report_copy.undatable_disclosure(list(seen.values()))


def _questions_asked(model):
    items = []
    for section in model["sections"]:
        if section["type"] != "query":
            continue
        n = section["index"]
        side = section["a"]
        saved = section["saved_query"]
        if side["status"] == "refused" or saved is None:
            reason = (
                side["refusal"]["error"]
                if side["refusal"] is not None
                else report_copy.SAVED_QUERY_NOT_FOUND
            )
            items.append(f"<div>{bdi(reason)} (section {n})</div>")
            continue
        items.append(
            # The canonical text can carry a session key (capture text, D-370): it is
            # escaped at this display boundary only, never in storage (D-355, CR-01).
            f"<div>{bdi(saved['name'])} (section {n})"
            f"<pre>{esc(escape_capture(saved['canonical']))}</pre></div>"
        )
    if not items:
        return f'<span class="muted">{esc("No saved queries in this report.")}</span>'
    return "".join(items)


def _provenance(model, version, now):
    terms = report_copy.PROVENANCE_TERMS
    report = model["report"]
    rows = [
        (terms["report"], f"{bdi(report['name'])} (report {esc(report['id'])})"),
        (terms["scope"], _scope_dd(model["scope"])),
    ]
    if model.get("compare_to") is not None:
        rows.append((terms["comparedWith"], _scope_dd(model["compare_to"])))
    undatable = _undatable(model)
    if undatable is not None:
        rows.append((terms["noStartDate"], bdi(undatable)))
    rows.append((terms["generated"], esc(_generated_line(now))))
    first = "".join(f"<dt>{esc(t)}</dt><dd>{d}</dd>" for t, d in rows)
    later = [
        (terms["version"], esc(version if version is not None else prowl_version())),
        (terms["probedSsids"], esc(report_copy.PROBED_SSIDS_VALUE)),
        (terms["questionsAsked"], _questions_asked(model)),
    ]
    second = "".join(f"<dt>{esc(t)}</dt><dd>{d}</dd>" for t, d in later)
    return (
        f"<h2>{esc(report_copy.PROVENANCE_HEADING)}</h2>"
        f'<dl class="prov">{first}</dl>'
        f'<div class="snapshot"><p>{esc(report_copy.SNAPSHOT_STATEMENT)}</p></div>'
        f'<dl class="prov">{second}</dl>'
    )


# --- query cells ---------------------------------------------------------------

_SECURITY_GLYPH = {"wep": "✕", "open": "!"}
_PQC_GLYPH = {"broken_today": "✕", "quantum_vulnerable": "!"}
_HEADERS = {
    "essid": "SSID",
    "security_class": "Security",
    "state": "State",
    "best_power": "Power",
    "collector": "Collector",
    "kismet_type": "Kismet type",
    "pmf": "PMF",
    "mobile": "Mobile",
    "span_m": "Span",
}
_NUMERIC = frozenset({"channel", "pqc_bits", "best_power"})
_MONO = frozenset(
    {"bssid", "channel", "pqc_bits", "first_seen", "last_seen", "best_power", "span_m"}
)


def _header(col):
    if col in _HEADERS:
        label = _HEADERS[col]
    else:
        label = report_copy._QUERY_COLUMN_LABELS.get(col, col)
    if col in ("first_seen", "last_seen"):
        label += report_copy.TIME_COLUMN_SUFFIX
    return label


def _time_text(epoch):
    moment = datetime.datetime.fromtimestamp(epoch, tz=_UTC)
    return moment.strftime("%Y-%m-%d %H:%M") + " UTC"


def _chip(glyph, label):
    return esc(f"{glyph} {label}" if glyph else label)


def _pqc_of(row):
    pqc = row.get("pqc")
    return pqc if isinstance(pqc, dict) else {}


def _essid_cell(row):
    essid = row.get("essid")
    hidden = bool(row.get("hidden"))
    if essid is None:
        text = DASH
        body = esc(text)
    elif essid == "":
        body = f'<span class="muted">{bdi(HIDDEN_LABEL)}</span>'
    else:
        body = capture_bdi(essid)
    if hidden:
        body += ' <span class="muted">∅ hidden</span>'
    return body


_UNTESTED_BASES = ("session_p95", "floor_untested", "floor_no_route")


def _tier_text(row):
    method = row.get("est_method")
    tier = query.TIER_OF_METHOD.get(method, query.TIER_NO_METHOD)
    if tier == "native":
        # XCK-03 / D-653 (supersedes D-571): the cross-check radius, tagged when untested.
        head = chr(0x25C6) + " " + query.TIER_LABEL[tier]
        err = row.get("err_m")
        if err is None:
            return head + " " + report_copy.UNKNOWN_GLYPH + " " + report_copy.NATIVE_RADIUS_UNKNOWN
        text = f"{head} {chr(0xB1)}{math.ceil(err)}m"
        basis = row.get("err_basis") or {}
        if basis.get("value") in _UNTESTED_BASES:
            text += " " + report_copy.NATIVE_UNTESTED_TAG
        return text
    if tier == "interpolated":
        err = row.get("err_m")
        if err is None:
            return query.TIER_LABEL[tier]
        return f"{query.TIER_LABEL[tier]} ±{math.ceil(err)}m"
    return query.TIER_LABEL[tier]


def _state_text(row):
    geo = row.get("geo") or {}
    kind = geo.get("kind")
    if kind == "state":
        return geo.get("code")
    return query.GEO_KIND_LABEL.get(kind, kind)


def _bits_text(row):
    pqc = _pqc_of(row)
    bits = pqc.get("bits")
    if _no_figure(pqc) or not isinstance(bits, int | float) or bits <= 0:
        return DASH
    figure = report_copy.count(bits)
    return figure if pqc.get("bits_exact") is True else "≈" + figure


def _no_figure(pqc):
    return pqc.get("bucket") in ("broken_today", "quantum_vulnerable", "unknown", None)


def _nist_text(row):
    pqc = _pqc_of(row)
    bucket = pqc.get("bucket")
    if bucket in ("broken_today", "quantum_vulnerable"):
        return "— (none)"
    nist = pqc.get("nist")
    return DASH if nist is None else f"≈ {nist}"


def _cell_html(col, row):
    if col == "essid":
        return _essid_cell(row)
    if col == "session":
        return capture_bdi(row.get("session_name"))
    if col == "vendor":
        vendor = row.get("vendor")
        return esc(DASH) if vendor is None else bdi(vendor)
    if col == "bssid":
        return esc(row.get("bssid"))
    if col == "channel":
        channel = row.get("channel")
        return esc(DASH if channel is None else channel)
    if col == "band":
        band = row.get("band")
        return esc(DASH if band is None else query.BAND_LABEL.get(band, band))
    if col == "security_class":
        sec = row.get("security_class")
        if sec is None:
            return esc(DASH)
        return _chip(_SECURITY_GLYPH.get(sec, ""), query.SECURITY_LABEL.get(sec, sec))
    if col == "pqc":
        bucket = _pqc_of(row).get("bucket")
        if bucket is None:
            return esc(DASH)
        return _chip(_PQC_GLYPH.get(bucket, ""), query.PQC_LABEL.get(bucket, bucket))
    if col == "pqc_bits":
        return esc(_bits_text(row))
    if col == "pqc_nist":
        return esc(_nist_text(row))
    if col == "state":
        return esc(_state_text(row))
    if col == "tier":
        return esc(_tier_text(row))
    if col in ("first_seen", "last_seen"):
        epoch = row.get(f"{col}_utc")
        return esc(DASH if epoch is None else _time_text(epoch))
    if col == "best_power":
        power = row.get("best_power")
        if power == -1:
            # D-301 / R-11-21: airodump's -1 is "no reading"; the export has no hover, so
            # the reason is printed visibly beside the dash.
            return esc(DASH) + f' <span class="reason">{esc(report_copy.NO_READING_REASON)}</span>'
        return esc(DASH if power is None else f"{power} dBm")
    if col == "collector":
        return esc(query.COLLECTOR_LABEL.get(row.get("collector_kind"), DASH))
    if col == "pmf":
        return _state_cell(row, "pmf", _pmf_word, field_state.PMF_CAUSE)
    if col == "mobile":
        return _state_cell(row, "mobile", _mobile_word, field_state.MOBILE_CAUSE)
    if col == "span_m":
        return _state_cell(row, "span_m", _span_word, field_state.MOBILE_CAUSE)
    if col == "kismet_type":
        kind = row.get("collector_kind")
        if kind == "airodump":
            return esc(field_state.NOT_CAPTURED_AIRODUMP)
        kismet_type = row.get("kismet_type")
        if kind == "kismet" and kismet_type is not None:
            # Capture-authored text (T-24-60): the capture path, as for essid and session.
            return capture_bdi(kismet_type)
        if kind == "kismet":
            return esc(DASH) + f' <span class="reason">{esc(field_state.KISMET_TYPE_CAUSE)}</span>'
        return esc(DASH)
    return esc(row.get(col))


def _state_cell(row, key, render_value, causes):
    """One three-state cell (Phase 25, UI-SPEC Component 1 report arm).

    A value prints its word, n/a prints the full sentence, and unknown prints the dash plus a
    visible ``<span class="reason">`` (the export has no hover). Every string comes from the
    closed vocabularies in ``field_state`` and ``report_posture``; a missing or malformed
    state is the dash, never a dict, blank or 0.
    """
    state = row.get(key)
    if not isinstance(state, dict):
        return esc(DASH)
    kind = state.get("state")
    if kind == "value":
        text = render_value(state.get("value"))
        return esc(DASH if text is None else text)
    if kind == "na":
        reason = state.get("reason")
        if reason not in field_state.COLLECTOR_WORD:
            return esc(DASH)
        return esc(field_state.not_captured_text(reason))
    if kind == "unknown":
        family = row.get("collector_kind")
        if family not in field_state.COLLECTOR_WORD:
            family = "airodump"
        other = "kismet" if family == "airodump" else "airodump"
        reason = state.get("reason")
        cause = causes.get((reason, family)) or causes.get((reason, other))
        if cause is None:
            return esc(DASH)
        return esc(DASH) + f' <span class="reason">{esc(cause)}</span>'
    return esc(DASH)


def _pmf_word(value):
    return report_posture.PMF_LABEL.get(value) if isinstance(value, str) else None


def _mobile_word(value):
    return field_state.MOBILE_WORD.get(value) if isinstance(value, bool) else None


def _span_word(value):
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return field_state.span_text(value)


def _visible(saved):
    # D-623 (Pitfall 6a): the handed-off file always names the collector, even when the saved
    # view hides it in the app (T-25-39). Every other hidden column is absent, not blank.
    hide = set(saved["hide"]) - {query.ROW_HEADER_COLUMN, "collector"}
    return [c for c in query.RESULT_COLUMNS if c not in hide]


def _table(rows, saved):
    columns = _visible(saved)
    head = "".join(f'<th scope="col">{esc(_header(c))}</th>' for c in columns)
    body = []
    for row in rows:
        cells = []
        for col in columns:
            classes = []
            if col in _NUMERIC:
                classes.append("num")
            if col in _MONO:
                classes.append("mono")
            attr = f' class="{" ".join(classes)}"' if classes else ""
            tag = "th" if col == query.ROW_HEADER_COLUMN else "td"
            scope = ' scope="row"' if tag == "th" else ""
            cells.append(f"<{tag}{scope}{attr}>{_cell_html(col, row)}</{tag}>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


# --- sections ------------------------------------------------------------------


def _refusal_block(side):
    refusal = side["refusal"] or {}
    parts = [
        f'<span class="label">{esc(report_copy.SECTION_NOT_COMPUTED)}</span>',
        f"<p>{bdi(refusal.get('error'))}</p>",
    ]
    if refusal.get("kind") == "ambiguous":
        parts.append(f"<p>{esc(report_copy.AMBIGUOUS_SENTENCE)}</p>")
    return '<div class="refused">' + "".join(parts) + "</div>"


def _text_html(text):
    body = esc(text.replace("\r\n", "\n").replace("\r", "\n")).replace("\n", "<br>")
    return f'<section class="sec"><p><bdi>{body}</bdi></p></section>'


def _heading(section, level="h2"):
    heading = report_copy.section_heading(section)
    return "" if heading is None else f"<{level}>{bdi(heading)}</{level}>"


def _as_of_html(side):
    line = report_copy.as_of_line(side["as_of"])
    return "" if line is None else f'<p class="note">{bdi(line)}</p>'


def _disclosure_html(result):
    """The could-not-evaluate line above the results (D-624), or nothing when none applies."""
    disclosure = None if result is None else result.get("disclosure")
    if disclosure is None:
        return ""
    return f'<p class="note disclosure">{esc(report_copy.disclosure_line(disclosure))}</p>'


def _query_side(section, side):
    saved = section["saved_query"]
    saved_name = saved["name"] if saved is not None else report_copy.SAVED_QUERY_NOT_FOUND
    parts = [_as_of_html(side)]
    if side["status"] == "refused":
        parts.append(_refusal_block(side))
        return "".join(parts)
    arm = report_copy.query_arm_text(side, saved_name)
    if arm is not None:
        parts.append(f"<p>{bdi(arm)}</p>")
        # A no-match result is where "could not be tested" matters most (D-624).
        parts.append(_disclosure_html(side.get("query")))
        return "".join(parts)
    result = side["query"]
    as_of = side["as_of"]
    parts.append(
        f"<p>{bdi(report_copy.query_readout(result['total'], result['scope_total'], as_of))}</p>"
    )
    if len(as_of) > 1:
        parts.append(f'<p class="note">{esc(report_copy.MULTI_SESSION_NOTE)}</p>')
    rows = result["rows"][: report_copy.REPORT_ROW_CAP]
    if result["capped"] or result["total"] > report_copy.REPORT_ROW_CAP:
        parts.append(f"<p>{esc(report_copy.cap_line(result['total']))}</p>")
    parts.append(_disclosure_html(result))
    parts.append(_table(rows, saved))
    parts.append(
        f'<p class="note">{esc(report_copy.sort_sentence(saved["sort"], saved["dir"]))}</p>'
    )
    return "".join(parts)


def _query_html(section, scopes=("", "")):
    if section.get("b") is not None:
        return '<section class="sec">' + _compare_html(section, scopes) + "</section>"
    return (
        '<section class="sec">'
        + _heading(section)
        + _query_side(section, section["a"])
        + "</section>"
    )


# --- posture cards (static) ------------------------------------------------------

#: Fixed tone -> fill class table; a wire tone outside it gets no fill (T-10.2-27).
_FILL = {
    "danger": "f-danger",
    "warning": "f-warning",
    "outline": "f-outline",
    "success": "f-success",
    "neutral": "f-neutral",
    "ink-muted": "f-ink-muted",
}
_BUCKET_TONE = {
    "broken_today": "danger",
    "quantum_vulnerable": "warning",
    "quantum_weakened": "outline",
    "pqc_safe": "success",
    "unknown": "neutral",
}


def _fill(tone):
    return _FILL.get(tone) if isinstance(tone, str) else None


def _width(pct):
    """``width:12.3%`` from a SERVED pct, formatted by the one percent builder."""
    return f' style="width:{esc(report_copy.percent(pct))}"'


def _num(value):
    return isinstance(value, int | float) and not isinstance(value, bool)


def _cell_text(cell):
    visible = cell.get("visible")
    title = cell.get("title")
    kind = cell.get("kind")
    if kind in ("unknown", "lt", "na") and title:
        return f'<span title="{esc(title)}">{esc(visible)}</span>'
    return esc(visible)


def _context_line(view):
    glyph = view.get("glyph")
    prefix = (glyph + " " if glyph else "") + view.get("prefix", "")
    entries = view.get("entries") or []
    if view.get("kind") in ("empty", "absent"):
        text = esc(prefix) + esc(DASH)
    else:
        text = esc(prefix) + ", ".join(bdi(e.get("text")) for e in entries)
    return f'<p class="note" title="{esc(view.get("title"))}">{text}</p>'


def _card_row(row, view):
    columns = view["columns"]
    has_bar = any(c.get("bar") for c in columns)
    head_class = ' class="indent"' if row.get("indent") else ""
    title = f' title="{esc(row["title"])}"' if row.get("title") else ""
    chip = row.get("chipBucket")
    label = (
        _chip(_PQC_GLYPH.get(chip, ""), row["label"]) if chip is not None else bdi(row["label"])
    )
    cells = [f'<th scope="row"{head_class}{title}>{label}</th>']
    for i, cell in enumerate(row["cells"]):
        numeric = i + 1 < len(columns) and columns[i + 1].get("numeric")
        attr = ' class="num mono"' if numeric else ""
        cells.append(f"<td{attr}>{_cell_text(cell)}</td>")
    if has_bar:
        bar = row.get("bar")
        fill = _fill(bar["tone"]) if bar is not None and bar["count"] > 0 else None
        inner = (
            f'<span class="fill {fill}"{_width(bar["pct"])}></span>' if fill is not None else ""
        )
        cells.append(f'<td class="barcell" aria-hidden="true"><span class="rowbar">{inner}</span></td>')
    return "<tr>" + "".join(cells) + "</tr>"


def _card_table(view):
    head = []
    for col in view["columns"]:
        if col.get("bar"):
            head.append('<td class="barcell" aria-hidden="true"></td>')
        else:
            attr = ' class="num"' if col.get("numeric") else ""
            head.append(f'<th scope="col"{attr}>{esc(col["label"])}</th>')
    rows = view["rows"]
    group1 = [r for r in rows if not r.get("foot") and r.get("group") == 1]
    group2 = [r for r in rows if not r.get("foot") and r.get("group") == 2]
    foot = [r for r in rows if r.get("foot")]
    out = [f'<table><thead><tr>{"".join(head)}</tr></thead>']
    out.append("<tbody>" + "".join(_card_row(r, view) for r in group1) + "</tbody>")
    if group2:
        out.append('<tbody class="group">' + "".join(_card_row(r, view) for r in group2) + "</tbody>")
    if foot:
        out.append("<tfoot>" + "".join(_card_row(r, view) for r in foot) + "</tfoot>")
    out.append("</table>")
    return '<div class="scroll">' + "".join(out) + "</div>"


def _card(view, *, level=4, pcts=None):
    """One CardView as static HTML. No element id, no link, no script (D-289)."""
    tag = f"h{level}"
    parts = [f'<div class="card"><{tag}>{bdi(view["title"])}</{tag}>']
    if view["denominator"] != "":
        parts.append(f'<p class="denom">{esc(view["denominator"])}</p>')
    if view.get("context"):
        parts.append(_context_line(view["context"]))
    not_parsed = view.get("notParsed")
    if not_parsed is not None:
        lead = not_parsed.get("lead")
        parts.append(
            f'<p title="{esc(not_parsed["title"])}">'
            f"{esc(DASH + ' not parsed' if lead is None else lead)}: "
            f"{esc(not_parsed['text'])}</p>"
        )
    else:
        stats = view["stats"]
        if stats:
            items = []
            for stat in stats:
                dd = "disp" if stat.get("display") else ""
                attr = f' class="{dd}"' if dd else ""
                sub = (
                    f'<dd class="sub">{esc(stat["sub"])}</dd>' if stat.get("sub") is not None else ""
                )
                items.append(
                    f'<div><dt>{esc(stat["label"])}</dt><dd{attr}>{esc(stat["value"])}</dd>{sub}</div>'
                )
            parts.append('<dl class="stats">' + "".join(items) + "</dl>")
        composite = view.get("composite") or []
        segments = []
        for seg in composite:
            if not (_num(seg.get("count")) and seg["count"] > 0):
                continue
            tone = _BUCKET_TONE.get(seg["bucket"], seg.get("tone"))
            fill = _fill(tone)
            pct = (pcts or {}).get(seg["bucket"])
            style = _width(pct) if _num(pct) else ""
            cls = "seg" if fill is None else f"seg {fill}"
            segments.append(f'<span class="{cls}"{style}></span>')
        if segments:
            parts.append('<div class="bar" aria-hidden="true">' + "".join(segments) + "</div>")
        parts.append(_card_table(view))
    for note in view.get("notes") or []:
        parts.append(f'<p class="note">{esc(note)}</p>')
    parts.append("</div>")
    return "".join(parts)


def _bucket_pcts(p):
    return {
        b["bucket"]: b["pct"]
        for b in (p.get("buckets") or [])
        if isinstance(b, dict) and _num(b.get("pct"))
    }


def _posture_lead(p):
    context = report_posture.context_line(p)
    method = report_posture.method_note(p)
    out = [
        f'<p class="note" title="{esc(context["title"])}">{esc(context["text"])}</p>',
        f'<p class="note">{esc(method["text"])}</p>',
    ]
    if p.get("beacons") == "not_parsed":
        out.append(f'<p class="notice">{esc(report_copy.not_parsed_notice(p))}</p>')
    return "".join(out)


def _zero_ap():
    return (
        f'<p class="zero">{esc(report_copy.ZERO_AP_HEADING)}</p>'
        f'<p class="note">{esc(report_copy.REPORT_ZERO_AP_BODY)}</p>'
    )


def _exposure_views(p):
    views = []
    for key in p["card_order"]:
        view = report_posture.card_copy(key, p)
        if view is not None:
            views.append(view)
    return views


def _posture_body(p, *, level=4):
    """One session's posture in the 07.4 body order, with no links."""
    if p.get("aps") == 0:
        return _zero_ap()
    pcts = _bucket_pcts(p)
    cards = "".join(_card(v, level=level, pcts=pcts) for v in _exposure_views(p))
    return (
        _posture_lead(p)
        + f"<h{level - 1}>{esc(report_copy.EXPOSURE_HEADING)}</h{level - 1}>"
        + f'<p class="note">{esc(report_copy.exposure_lead(p))}</p>'
        + f'<div class="grid">{cards}</div>'
        + f"<h{level - 1}>{esc(report_copy.CAPTURED_HEADING)}</h{level - 1}>"
        + f'<p class="note">{esc(report_copy.CAPTURED_LEAD)}</p>'
        + f'<div class="grid">{_card(report_posture.captured_card(p), level=level)}</div>'
    )


def _pqc_side(side, *, level=3):
    """Every session of one pqc side: a sub-heading (as-of) then its posture."""
    arm = _non_ok(side)
    if arm is not None:
        return arm
    out = []
    for entry in side["posture"] or []:
        out.append(
            f"<h{level}>{bdi(report_copy.as_of_text(entry['as_of']))}</h{level}>"
            + _posture_body(entry["posture"], level=level + 1)
        )
    return "".join(out)


def _non_ok(side):
    if side["status"] == "no_sessions":
        return f'<p class="note">{esc(report_copy.NO_SESSIONS_SENTENCE)}</p>'
    return None


def _summary_table(card):
    body = []
    for row in report_copy.summary_rows(card):
        value = esc(row["value"])
        if row["reason"] is not None:
            value += f' <span class="muted">{esc(row["reason"])}</span>'
        cls = ' class="mono"' if row["mono"] else ""
        title = f' title="{esc(row["title"])}"' if row.get("title") else ""
        body.append(
            f'<tr><th scope="row">{esc(row["label"])}</th><td{cls}{title}>{value}</td></tr>'
        )
    return (
        '<div class="scroll"><table><thead><tr><th scope="col">'
        f"{esc(report_copy.COLUMN_FIGURE)}</th><th scope=\"col\">Value</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _summary_side(side, *, level=3):
    arm = _non_ok(side)
    if arm is not None:
        return arm
    return "".join(
        f"<h{level}>{bdi(report_copy.as_of_text(e['as_of']))}</h{level}>" + _summary_table(e["card"])
        for e in side["summary"] or []
    )


def _interleaved(a, b):
    """A1, B1, A2, B2 ... when both sides are one non-empty session with one card order."""
    if a["status"] != "ok" or b["status"] != "ok":
        return None
    if len(a["posture"] or []) != 1 or len(b["posture"] or []) != 1:
        return None
    ea, eb = a["posture"][0], b["posture"][0]
    pa, pb = ea["posture"], eb["posture"]
    if pa.get("aps") == 0 or pb.get("aps") == 0 or pa["card_order"] != pb["card_order"]:
        return None

    def tagged(letter, entry, inner):
        tag = _side_tag(letter, report_copy.as_of_text(entry["as_of"]))
        return f'<div class="cell"><p class="tag">{bdi(tag)}</p>{inner}</div>'

    def pair(view_a, view_b, pcts_a, pcts_b):
        return (
            tagged("A", ea, _card(view_a, level=5, pcts=pcts_a))
            + tagged("B", eb, _card(view_b, level=5, pcts=pcts_b))
        )

    pcts_a, pcts_b = _bucket_pcts(pa), _bucket_pcts(pb)
    cards = []
    for key in pa["card_order"]:
        va, vb = report_posture.card_copy(key, pa), report_posture.card_copy(key, pb)
        if va is not None and vb is not None:
            cards.append(pair(va, vb, pcts_a, pcts_b))
    captured = pair(
        report_posture.captured_card(pa), report_posture.captured_card(pb), None, None
    )
    leads = tagged("A", ea, _posture_lead(pa)) + tagged("B", eb, _posture_lead(pb))
    return (
        f'<div class="grid">{leads}</div>'
        f"<h4>{esc(report_copy.EXPOSURE_HEADING)}</h4>"
        f'<p class="note">{esc(report_copy.exposure_lead(pa, pb))}</p>'
        f'<div class="grid">{"".join(cards)}</div>'
        f"<h4>{esc(report_copy.CAPTURED_HEADING)}</h4>"
        f'<p class="note">{esc(report_copy.CAPTURED_LEAD)}</p>'
        f'<div class="grid">{captured}</div>'
    )


# --- comparison ----------------------------------------------------------------


def _side_tag(letter, text):
    return f"Scope {letter} · {text}"


def _deltas_table(section):
    rows = report_copy.delta_rows(section)
    if not rows:
        return ""
    head = (
        f'<th scope="col">{esc(report_copy.COLUMN_FIGURE)}</th>'
        f'<th scope="col">{esc(report_copy.COLUMN_SCOPE_A)}</th>'
        f'<th scope="col">{esc(report_copy.COLUMN_SCOPE_B)}</th>'
        f'<th scope="col">{esc(report_copy.COLUMN_CHANGE)}</th>'
    )
    body = []
    for row in rows:
        title = f' title="{esc(row["changeTitle"])}"' if row.get("changeTitle") else ""
        body.append(
            f'<tr><th scope="row">{esc(row["label"])}</th>'
            f'<td class="mono">{esc(row["a"])}</td><td class="mono">{esc(row["b"])}</td>'
            f'<td class="num mono"{title}>{esc(row["change"])}</td></tr>'
        )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table></div>'
    )


def _compare_head(section):
    """As-of lines per side, then the deltas table or the multi-session sentence."""
    out = []
    for letter, key in (("A", "a"), ("B", "b")):
        line = report_copy.as_of_line(section[key]["as_of"])
        if line is not None:
            out.append(f'<p class="note">{bdi(_side_tag(letter, line))}</p>')
    if section.get("delta_note") == "multi_session":
        out.append(f"<p>{esc(report_copy.MULTI_SESSION_DELTA_NOTE)}</p>")
    else:
        out.append(_deltas_table(section))
    note = section.get("parse_note")
    if note is not None:
        out.append(
            '<p class="notice">'
            + esc(report_copy.parse_state_note(note["csv_side"], note["ie_side"]))
            + "</p>"
        )
    return "".join(out)


def _side_block(letter, description, inner):
    return f'<div class="side"><h3>{bdi(_side_tag(letter, description))}</h3>{inner}</div>'


def _compare_html(section, scopes):
    kind = section["type"]
    a, b = section["a"], section["b"]
    out = [_heading(section), _compare_head(section)]
    if kind == "pqc":
        joined = _interleaved(a, b)
        if joined is not None:
            out.append(joined)
            return "".join(out)
        render = lambda side: _pqc_side(side, level=4)
    elif kind == "summary":
        one = len(a["summary"] or []) == 1 and len(b["summary"] or []) == 1
        if section.get("deltas") is not None and one:
            return "".join(out)
        render = lambda side: _summary_side(side, level=4)
    else:
        render = lambda side: _query_side(section, side)
    out.append(_side_block("A", scopes[0], render(a)))
    out.append(_side_block("B", scopes[1], render(b)))
    return "".join(out)


def _single_html(section):
    kind = section["type"]
    side = section["a"]
    head = _heading(section) + _as_of_html(side)
    if kind == "pqc":
        return head + _pqc_side(side)
    if kind == "summary":
        return head + _summary_side(side)
    return head


def _cross_names_html(labels):
    seps = compare_copy.name_separators(len(labels))
    out = []
    for i, label in enumerate(labels):
        out.append(capture_bdi(label))
        if i < len(seps):
            out.append(esc(seps[i]))
    return "".join(out)


def _cross_drive_label(session):
    label = session.get("label")
    if label:
        return capture_bdi(label)
    return "<code>" + capture_bdi(session.get("session_key")) + "</code>"


def _cross_change_cell(label_key):
    return esc(query.SECURITY_LABEL.get(label_key, label_key))


def _cross_changes_table(cs):
    head = "".join(
        f'<th scope="col">{esc(h)}</th>' for h in compare_copy.CHANGES_HEADERS
    )
    body = []
    for row in cs["changes"]:
        direction = row.get("security_direction")
        glyph = compare_copy.direction_glyph(direction)
        word = compare_copy.direction_word(direction)
        change = (
            _cross_change_cell(row.get("security_from"))
            + esc(compare_copy.ARROW)
            + _cross_change_cell(row.get("security_to"))
        )
        body.append(
            f"<tr><td>{_essid_cell(row)}</td>"
            f'<td class="mono">{esc(row.get("bssid"))}</td>'
            f"<td>{change}</td><td>{esc((glyph + ' ' + word).strip())}</td></tr>"
        )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _cross_strips(headline):
    out = []
    for strip in compare.HEADLINE_STRIPS:
        first = headline[strip[0]]
        items = []
        for token in strip:
            entry = headline[token]
            items.append(
                {
                    "status": token,
                    "count": entry["count"],
                    "downgrades": entry.get("downgrades"),
                }
            )
        out.append(
            "<p>"
            + esc(compare_copy.headline_lead_in(first["of"], first["of_label"]))
            + " "
            + esc(compare_copy.strip_text(items))
            + "</p>"
        )
    return out


def _cross_warnings(cs):
    labels = {s["session_key"]: s.get("label") or s["session_key"] for s in cs["sessions"]}
    items = []
    for entry in cs["comparability"] or []:
        names = [labels.get(k, k) for k in entry.get("session_keys") or []]
        sentence = compare_copy.comparability_sentence(
            entry["kind"], names, entry.get("detail"), entry.get("fields")
        )
        if sentence is None:
            continue
        items.append(
            "<li>"
            + esc(compare_copy.WARNING_GLYPH)
            + " "
            + _cross_names_html(sentence["labels"])
            + esc(sentence["text"])
            + "</li>"
        )
    return f"<ul>{''.join(items)}</ul>" if items else ""


def _cross_session_html(section):
    """The cross-session compare section: served figures and copy twins only (D-500)."""
    out = [_heading(section), _as_of_html(section["a"])]  # WR-03: as the run view shows it
    if section.get("delta_note") == "scope_only":
        out.append(f'<p class="note">{esc(report_copy.SCOPE_ONLY_NOTE)}</p>')
    cs = section["a"]["cross_session"]
    unavailable = cs["unavailable"]
    if unavailable is not None:
        if unavailable["reason"] == "drive_count":
            text = esc(compare_copy.drive_count_unavailable(unavailable["drive_count"]))
        else:
            label = unavailable.get("label")
            who = (
                capture_bdi(label)
                if label
                else "<code>" + capture_bdi(unavailable.get("session_key")) + "</code>"
            )
            text = (
                esc(compare_copy.UNORDERED_PREFIX)
                + who
                + esc(compare_copy.UNORDERED_SUFFIX)
            )
        out.append(f'<p class="note">{text}</p>')
        return "".join(out)
    drives = []
    for i, session in enumerate(cs["sessions"]):
        letter = "B" if i == 0 else str(i + 1)
        earliest = esc(compare_copy.EARLIEST) if session.get("role") == "baseline" else ""
        drives.append(
            f'<li><span class="mono">{esc(letter)}</span> '
            f"{_cross_drive_label(session)}{earliest}</li>"
        )
    out.append(f'<ol class="drives">{"".join(drives)}</ol>')
    out.append(
        "<p>"
        + esc(compare_copy.radius_line(cs["coverage_radius_m"], cs["radius_is_default"]))
        + "</p>"
    )
    headline = cs["headline"]
    out.extend(_cross_strips(headline))
    rnd = headline["randomized"]
    out.append(
        "<p>"
        + esc(compare_copy.randomized_line(rnd["count"], rnd["of"], rnd["of_label"], "exclude"))
        + "</p>"
    )
    out.append(_cross_warnings(cs))
    out.append(f"<h3>{esc(compare_copy.SECURITY_CHANGES_HEADING)}</h3>")
    if cs["changes"]:
        out.append(_cross_changes_table(cs))
    else:
        out.append(f'<p class="note">{esc(compare_copy.NO_SECURITY_CHANGES)}</p>')
    if cs["capped"]:
        out.append(f"<p>{esc(compare_copy.changes_more(cs['changes_more']))}</p>")
    line = compare_copy.security_explained_line(headline["security_explained"]["count"])
    if line is not None:
        out.append(f'<p class="note">{esc(line)}</p>')
    return "".join(out)


def _other_html(section, scopes):
    if section.get("b") is not None and section.get("a") is not None:
        return '<section class="sec">' + _compare_html(section, scopes) + "</section>"
    return '<section class="sec">' + _single_html(section) + "</section>"


def _section_html(section, scopes=("", "")):
    kind = section["type"]
    if kind == "text":
        return _text_html(section["text"])
    if kind == "query":
        return _query_html(section, scopes)
    if kind == "compare":
        return '<section class="sec">' + _cross_session_html(section) + "</section>"
    return _other_html(section, scopes)


def html_bytes(model, *, now, version=None):
    """The whole self-contained document as UTF-8 bytes."""
    name = model["report"]["name"]
    scopes = (
        report_copy.scope_description(model["scope"]),
        "" if model.get("compare_to") is None else report_copy.scope_description(model["compare_to"]),
    )
    body = [
        f"<h1>{bdi(name)}</h1>",
        _provenance(model, version, now),
        "<hr>",
        *(_section_html(s, scopes) for s in model["sections"]),
    ]
    doc = (
        '<!DOCTYPE html><html lang="en">'
        + _head(name)
        + "<body>"
        + "".join(body)
        + "</body></html>"
    )
    return doc.encode("utf-8")

