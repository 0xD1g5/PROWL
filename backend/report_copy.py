"""Pure: no SQL, no executor, no I/O. The Python half of the report copy.

``frontend/src/format/report.ts`` is the source of truth and
``frontend/src/test/report-copy-golden.json`` pins the two together: vitest asserts the
TypeScript output against the golden and ``tests/test_report_copy_golden.py`` asserts this
module's output against the same file. A paraphrase is a defect (D-289).

Only what the exported file uses is ported. App-only copy (list, editor and run-view
controls, status lines) stays in TypeScript. HTML escaping belongs to the exporter
(D-285); every string here is plain text.

Figures are formatted, never derived (D-280): ``count`` / ``percent`` / ``duration`` /
``miles`` / ``local_date_time`` format served numbers and no builder divides, subtracts
or sums them. One-decimal figures use ``Decimal(x).quantize(Decimal("0.1"),
ROUND_HALF_UP)``, which rounds the exact binary value the way ``Number.toFixed`` does;
``f"{x:.1f}"`` rounds half to even and would differ on ties (RESEARCH Pitfall 2).

SQL head-word trap: ``codescan.sql_literals`` treats any string constant whose text
begins, after whitespace, with select / with / insert / update / delete / replace /
create / drop / alter / pragma as SQL, and an f-string's literal pieces are separate
constants. No literal below starts that way; keep it so.

The posture card groups of the golden are asserted by plans 10.2-07 and 10.2-08, which
import the posture constants from here.
"""

import datetime
import math
import re
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from backend import field_state
from backend.capture_text import escape_capture

# --- Formatters (frontend/src/format/count.ts, duration.ts, miles.ts, localDateTime.ts) ---

# Exactly, by definition (miles.ts).
METRES_PER_MILE = 1609.344

_TENTH = Decimal("0.1")


def _group(whole: int) -> str:
    sign = "-" if whole < 0 else ""
    return f"{sign}{abs(whole):,}"


def count(n: float) -> str:
    """Whole number with thousands commas; ``Math.round`` rounds halves upward."""
    return _group(math.floor(n + 0.5))


def _one_decimal(x: float) -> str:
    return str(Decimal(x).quantize(_TENTH, rounding=ROUND_HALF_UP))


def percent(n: float) -> str:
    return _one_decimal(n) + "%"


def duration(seconds: float) -> str:
    whole = math.floor(seconds)
    return f"{whole // 3600}h {(whole % 3600) // 60}m"


def miles(metres: float) -> str:
    return _one_decimal(metres / METRES_PER_MILE) + " mi"


def raw_metres(metres: float) -> str:
    return _group(math.floor(metres + 0.5)) + " m"


_DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MON = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_LOCAL_START = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})")


def local_date_time(s: str) -> str:
    """``Tue 16 Sep 2025, 7:42 PM`` from a naive ISO string; no zone conversion."""
    m = _LOCAL_START.match(s)
    if m is None:
        raise ValueError(f"unparseable local_start: {escape_capture(s)}")
    y, mo, d, hh, mm = m.groups()
    dow = _DOW[datetime.date(int(y), int(mo), int(d)).weekday()]
    h24 = int(hh)
    h12 = h24 % 12 or 12
    meridiem = "AM" if h24 < 12 else "PM"
    return f"{dow} {int(d)} {_MON[int(mo) - 1]} {y}, {h12}:{mm} {meridiem}"


# --- Constants (report.ts and posture.ts exports the exported file uses) ---

REPORT_ROW_CAP = 5000
NO_SESSIONS_SENTENCE = "No sessions in scope for this section."
QUERY_ASKED = "Query asked"
SAVED_QUERY_NOT_FOUND = "Saved query not found"
PQC_HEADING = "PQC posture"
SUMMARY_HEADING = "Session summary"
CROSS_SESSION_HEADING = "Cross-session comparison"
# The compare_to note for the cross-session section (D-501).
SCOPE_ONLY_NOTE = "Compares the drives in this report's scope; the compare-to scope doesn't apply here."
MULTI_SESSION_NOTE = (
    "A network seen in more than one session is counted once for each session."
)

UNKNOWN_GLYPH = "—"
NO_GPS_TRACK = "⊘ no GPS track"
NO_META_REASON = "no .meta in this session folder"
# NB-01: the Local start row's reason when a .meta is present but gives no local start.
# The TS twins are frontend/src/format/collector.ts META_WITHOUT_START /
# META_OFFSET_UNUSABLE (pinned equal by literal tests on both stacks).
META_WITHOUT_START_REASON = "the .meta records no start= time, so the local start time is unknown"
META_OFFSET_UNUSABLE_REASON = (
    "the UTC offset could not be worked out from the .meta name and its start= time, "
    "so the local start time is unknown"
)
# D-301: airodump writes -1 dBm when it has no level; the TS twin is
# frontend/src/format/networkDetail.ts NO_READING_REASON (pinned equal by the golden).
NO_READING_REASON = "airodump reported -1 dBm: no reading"
NO_DISTANCE_REASON = "no distance was computed for this session"
# D-576: Kismet records no restarts, and its fix/gap counts need an ingested route. The TS
# twins are report.ts RESTARTS_NA_REASON / NO_ROUTE_REASON (re-exports of the card's).
NA = "n/a"
RESTARTS_NA_REASON = "not captured by Kismet"
NO_ROUTE_REASON = "no GPS route was ingested for this session"
# XCK-03 / XCK-02 (plan 26-08): the native radius tag and unknown reason, and the cross-check
# numbers the radius copy discloses. TS twins are crossCheck.ts UNTESTED_TAG /
# NATIVE_RADIUS_UNKNOWN / CROSSCHECK_* (re-exported by report.ts and pinned by the golden);
# tests/test_crosscheck_copy_twins.py asserts the numbers equal backend.crosscheck's. This
# module stays pure: it does not import backend.crosscheck.
NATIVE_UNTESTED_TAG = "(untested)"
NATIVE_RADIUS_UNKNOWN = "radius not computed yet"
CROSSCHECK_FLOOR_M = 1
CROSSCHECK_OUTLIER_M = 10
CROSSCHECK_WINDOW_S = 30
CROSSCHECK_SPEED_FLOOR_MS = 3
# NAT-05 / D-614 / D-617: the Kismet alerts row. TS twins are report.ts ALERTS_NA_REASON /
# ALERTS_PRE_V3 / ALERTS_NO_TABLE (re-exports of collector.ts).
ALERTS_NA_REASON = "not captured by airodump"
ALERTS_PRE_V3 = "ingested before PROWL read this from Kismet; re-ingest with --replace"
ALERTS_NO_TABLE = "this capture has no alerts table, so Kismet's alerts were not read"
ALERT_LIST_CAP = 10
_REMAINDER_LEAD = (
    "Kismet logged these devices, but PROWL ingests only access points and clients."
)

SUMMARY_ROW_LABELS: dict[str, str] = {
    "local_start": "Local start",
    "duration_s": "Duration",
    "distance_driven_m": "Distance",
    "aps": "Access points",
    "aps_5ghz": "5 GHz access points",
    "clients": "Clients",
    "gps_fixes": "GPS fixes",
    "gps_gaps": "GPS gaps",
    "airodump_restarts": "Restarts",
    "kismet_alerts": "Kismet alerts",
    "sightings_located": "Sightings located",
    "logged_packets_located": "Logged packets located",
    "kismet_remainder": "Not ingested",
    "integrity": "Integrity",
    "integrity_verified": "Integrity",
}

COLUMN_FIGURE = "Figure"
COLUMN_SCOPE_A = "Scope A"
COLUMN_SCOPE_B = "Scope B"
COLUMN_CHANGE = "Change (B − A)"
NOT_A_COUNT = "not a count"
NOT_A_COUNT_TITLE = "Changes are computed for counts only. Percentages and measurements are shown side by side."
EMPTY_SCOPE_DELTA = "No networks in scope"
EMPTY_SCOPE_CHANGE = "not computed"
EMPTY_SCOPE_CHANGE_TITLE = (
    "A change is not computed when either scope holds no networks."
)
UNKNOWN_CHANGE_TITLE = "A change is not computed when either figure is unknown."
# A side whose collector cannot capture the figure reads n/a (its sentence is field_state's).
NA_CHANGE_TITLE = "A change is not computed when either scope has no value to compare for it (n/a)."
MULTI_SESSION_DELTA_NOTE = (
    "Changes are shown only when each scope holds exactly one session. "
    "Each session's figures are listed below."
)
MATCHING_LABEL = "Matching networks"

BROKEN_CAUSE_LABELS: dict[str, str] = {
    "open": "Open: no encryption",
    "wep": "WEP",
    "tkip_only": "TKIP only",
    "wpa_no_cipher": "WPA with no cipher advertised (worst case)",
}

REDACTION_LINE = "Probed SSIDs: redacted (no section in this report includes probes)."
SNAPSHOT_STATEMENT = (
    "This file is a snapshot of a report computed at the time above; "
    "re-run the report in PROWL for current figures."
)
SECTION_NOT_COMPUTED = "✕ Section not computed"
AMBIGUOUS_SENTENCE = (
    "A network in this result has an ambiguous error radius, so this section cannot be "
    "computed. The other sections are not affected."
)
ZERO_AP_HEADING = "This session holds no access points"
REPORT_ZERO_AP_BODY = (
    "Nothing was captured in this session, so there is no posture to show."
)

PROVENANCE_HEADING = "Provenance"
PROVENANCE_TERMS: dict[str, str] = {
    "report": "Report",
    "scope": "Scope",
    "comparedWith": "Compared with",
    "noStartDate": "No start date",
    "generated": "Generated",
    "version": "PROWL version",
    "probedSsids": "Probed SSIDs",
    "questionsAsked": "Questions asked",
}
PROBED_SSIDS_VALUE = "redacted (no section in this report includes probes)"
TIME_COLUMN_SUFFIX = " (UTC)"

# posture.ts
CAPTURED_HEADING = "Captured key-exchange material"
CAPTURED_LEAD = (
    "What this session's capture file actually holds, counted frame by frame. "
    "This is a different question from the cards above: advertised exposure is not "
    "evidence that any traffic was harvested."
)
EXPOSURE_HEADING = "Advertised exposure"
EXPOSURE_LEAD = (
    "What the access points in this session advertised in their beacons and in "
    "airodump's summary of them. Advertised exposure is a property of each network's "
    "configuration, not of any traffic that was captured."
)
NOT_PARSED_NOTICE = (
    "This session's beacon frames were not parsed, so every verdict here comes from "
    "airodump's CSV summary, and the PMF and captured-frame cards show not parsed. "
    "Run prowl backfill-beacons with this session's folder to read them; some counts "
    "may change when they are."
)

# Kismet variants (D-580, UI-SPEC Component 10); twins of posture.ts, chosen by the
# posture payload's collector_kind.
KISMET_NOT_PARSED_NOTICE = (
    "This is a Kismet session, so every verdict here comes from Kismet's security record "
    "for each network. It was ingested before PROWL stored PMF, so the PMF card reads not "
    "parsed; re-ingest it with --replace to fill it in. Key-exchange frames are not part of a "
    "Kismet capture, so the captured-frame card reads n/a."
)
KISMET_PMF_NOTICE = (
    "This is a Kismet session, so every verdict here comes from Kismet's security record for "
    "each network, and PMF comes from its advertised SSID record. Key-exchange frames are not "
    "part of a Kismet capture, so the captured-frame card reads n/a."
)
KISMET_EXPOSURE_LEAD = (
    "What the access points in this session advertised, as Kismet's security record states "
    "it. Advertised exposure is a property of each network's configuration, not of any "
    "traffic that was captured."
)


def not_parsed_notice(p):
    """The not-parsed notice for one posture's collector family (twin of notParsedNotice)."""
    if p.get("collector_kind") != "kismet":
        return NOT_PARSED_NOTICE
    pmf = p.get("pmf") or {}
    read = pmf.get("source") == "kismet_ssid_record" and pmf.get("state") != "not_parsed"
    return KISMET_PMF_NOTICE if read else KISMET_NOT_PARSED_NOTICE


def exposure_lead(*postures):
    """The exposure lead for the posture(s) it introduces (twin of exposureLead).

    Kismet's lead only when every posture shown is Kismet's; any airodump side keeps the
    inherited lead.
    """
    if postures and all(p.get("collector_kind") == "kismet" for p in postures):
        return KISMET_EXPOSURE_LEAD
    return EXPOSURE_LEAD


# Labels looked up by the server's keys: a key not listed renders as itself.
_PQC_LABEL = {
    "broken_today": "Broken today",
    "quantum_vulnerable": "Quantum-vulnerable",
    "quantum_weakened": "Quantum-weakened",
    "pqc_safe": "PQC-safe",
    "unknown": "Unknown",
}

# The query table's own string headers, by column id (table/queryColumns.tsx). A column
# whose header is not a plain string, and any unknown key, renders as itself.
_QUERY_COLUMN_LABELS = {
    "best_power": "Power",
    "channel": "Channel",
    "pqc_bits": "PQ bits",
    "pqc_nist": "≈ NIST level",
    "first_seen": "First seen",
    "last_seen": "Last seen",
    "bssid": "BSSID",
    "session": "Session",
    "tier": "Position",
    "vendor": "Vendor",
    "band": "Band",
    "pqc": "PQC",
    "collector": "Collector",
    "kismet_type": "Kismet type",
    "pmf": "PMF",
    "mobile": "Mobile",
    "span_m": "Span",
}


# --- As-of and scope ---


def of_text(n: float, d: float) -> str:
    return f"{count(n)} of {count(d)}"


def as_of_text(a: dict[str, Any]) -> str:
    """The session name is capture text: escaped once here (D-368, D-372), so the exporter
    and the run view render the sentence as plain text without escaping again."""
    name = escape_capture(a["name"])
    if a["local_start"] is None:
        return name
    try:
        return f"{name} · {local_date_time(a['local_start'])}"
    except ValueError:
        # A malformed start is not a date; the name is still true.
        return name


def as_of_line(sessions: list[dict[str, Any]]) -> str | None:
    if len(sessions) == 0:
        return None
    if len(sessions) == 1:
        return f"As of {as_of_text(sessions[0])}"
    joined = "; ".join(as_of_text(s) for s in sessions)
    return f"As of {count(len(sessions))} sessions: {joined}"


def _sessions_noun(k: int) -> str:
    return "1 session" if k == 1 else f"{count(k)} sessions"


def scope_description(scope: dict[str, Any]) -> str:
    sessions = scope["sessions"]
    k = len(sessions)
    if scope["kind"] == "dates":
        lo = scope["from"] if scope["from"] is not None else ""
        hi = scope["to"] if scope["to"] is not None else ""
        head = f"Sessions starting {lo} to {hi}"
        return f"{head} (no sessions)" if k == 0 else f"{head} ({_sessions_noun(k)})"
    if k == 0:
        return "No sessions"
    if k == 1:
        return as_of_text(sessions[0])
    return f"{count(k)} sessions: " + "; ".join(as_of_text(s) for s in sessions)


def undatable_disclosure(undatable: list[dict[str, Any]]) -> str | None:
    """Names are capture text, escaped once here (D-368, D-372)."""
    if len(undatable) == 0:
        return None
    names = ", ".join(escape_capture(u["name"]) for u in undatable)
    if len(undatable) == 1:
        lead = "1 session has no recorded start date"
    else:
        lead = f"{count(len(undatable))} sessions have no recorded start date"
    return f"{lead} and cannot be placed in a date range: {names}."


# --- Query sections ---


def query_readout(n: float, d: float, sessions: list[dict[str, Any]]) -> str:
    """The session name is capture text, escaped once here (D-368, D-372)."""
    verb = "matches" if n == 1 else "match"
    figure = of_text(n, d)
    if len(sessions) == 1:
        return f"{figure} networks in {escape_capture(sessions[0]['name'])} {verb} this query"
    return f"{figure} network observations across {count(len(sessions))} sessions {verb} this query"


def query_arm_text(side: dict[str, Any], saved_name: str) -> str | None:
    as_of = side["as_of"]
    k = len(as_of)
    status = side["status"]
    if status == "no_sessions":
        if side["outside_scope"]:
            return (
                f'{NO_SESSIONS_SENTENCE} The saved query "{saved_name}" '
                "names only sessions outside this run's scope."
            )
        return NO_SESSIONS_SENTENCE
    if status == "empty_scope":
        if k == 1:
            return f"There are no networks in {escape_capture(as_of[0]['name'])}."
        return f"There are no networks in these {count(k)} sessions."
    if status == "no_match":
        q = side.get("query")
        d = count(q["scope_total"] if q is not None else 0)
        if k == 1:
            return f'No networks in {escape_capture(as_of[0]["name"])} match "{saved_name}" (0 of {d}).'
        return (
            f"No network observations across {count(k)} sessions "
            f'match "{saved_name}" (0 of {d}).'
        )
    return None


def cap_line(total: float) -> str:
    return f"Showing {count(REPORT_ROW_CAP)} of {count(total)}; export the query as CSV for all rows."


def section_heading(s: dict[str, Any]) -> str | None:
    kind = s["type"]
    if kind == "query":
        heading = s["heading"]
        if heading is not None and heading != "":
            return heading
        saved = s["saved_query"]
        return SAVED_QUERY_NOT_FOUND if saved is None else saved["name"]
    if kind == "pqc":
        return PQC_HEADING
    if kind == "summary":
        return SUMMARY_HEADING
    if kind == "compare":
        return CROSS_SESSION_HEADING
    return None


# --- The saved sort ---

_SORT_KIND = {
    "best_power": "power",
    "channel": "numeric",
    "pqc_bits": "numeric",
    "pqc_nist": "numeric",
    "span_m": "numeric",
    "first_seen": "time",
    "last_seen": "time",
    "pmf": "pmf_order",
    "mobile": "mobile_order",
}
_DIRECTION_PHRASE = {
    "power": {"desc": "strongest first", "asc": "weakest first"},
    "numeric": {"desc": "highest first", "asc": "lowest first"},
    "time": {"desc": "newest first", "asc": "oldest first"},
    "text": {"desc": "Z to A", "asc": "A to Z"},
    # Ordinal keys (queries.PMF_RANKS / MOBILE_RANKS): ascending PMF is Required, Capable,
    # Not offered, malformed; ascending Mobile is Yes before No. Unknown sorts last either way.
    "pmf_order": {"desc": "required last", "asc": "required first"},
    "mobile_order": {"desc": "not mobile first", "asc": "mobile first"},
}


def sort_sentence(sort: str, direction: str) -> str:
    label = _QUERY_COLUMN_LABELS.get(sort, sort)
    phrase = _DIRECTION_PHRASE[_SORT_KIND.get(sort, "text")][direction]
    return f"Sorted by {label}, {phrase}, as saved."


# --- The disclosure line (frontend/src/format/query.ts disclosureLine; PAR-05, D-624) ---

_DISCLOSURE_LEAD = "Never matched, because the condition could not be tested: "
_DISCLOSURE_FIELD_PHRASE = {"pmf": "PMF", "mobile": "Mobile flag", "kismet_type": "Kismet type"}
_DISCLOSURE_COLLECTOR_WORD = {"airodump": "airodump", "kismet": "Kismet"}
_EVIDENCE_MISSING = "evidence missing"


def _disclosure_cause(field: str, reason: str, collector: str) -> str:
    if field == "pmf":
        key = (reason, collector if collector == "kismet" else "airodump")
        return field_state.PMF_CAUSE.get(key, _EVIDENCE_MISSING)
    if field == "mobile":
        return field_state.MOBILE_CAUSE.get((reason, "kismet"), _EVIDENCE_MISSING)
    return field_state.KISMET_TYPE_CAUSE if reason == "no_type" else _EVIDENCE_MISSING


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def _disclosure_segment(seg: dict[str, Any]) -> str:
    field, collector = seg["field"], seg["collector"]
    phrase = _DISCLOSURE_FIELD_PHRASE.get(field, field)
    word = _DISCLOSURE_COLLECTOR_WORD.get(collector, collector)
    cause = _disclosure_cause(field, seg["reason"], collector)
    sessions = seg["sessions"]
    if seg["scope"] == "session":
        tail = "not captured" if seg["reason"] == collector else f"unknown ({cause})"
        return f"{count(sessions)} {word} {_plural(sessions, 'session', 'sessions')}: {phrase} {tail}"
    rows = seg["rows"] or 0
    return (
        f"{count(rows)} {_plural(rows, 'access point', 'access points')} in "
        f"{count(sessions)} {_plural(sessions, 'session', 'sessions')}: {phrase} unknown ({cause})"
    )


def disclosure_line(disclosure: dict[str, Any]) -> str:
    """The sentence under the results readout: what a query could not test (plain text)."""
    segments = disclosure["segments"]
    if not segments:
        names = [_DISCLOSURE_FIELD_PHRASE.get(f, f) for f in disclosure["fields"]]
        joined = (
            names[0] if len(names) <= 1 else ", ".join(names[:-1]) + " and " + names[-1]
        )
        return f"Every session in scope could test {joined}."
    return _DISCLOSURE_LEAD + "; ".join(_disclosure_segment(g) for g in segments) + "."


# --- Summary rows ---


def integrity_text(integrity: dict[str, Any]) -> str:
    verified = integrity["verified"]
    verifiable = integrity["verifiable"]
    by_integrity = integrity["by_integrity"]
    if by_integrity.get("no_manifest", 0) > 0 or verifiable == 0:
        return "no manifest"
    ratio = f"{count(verified)}/{count(verifiable)}"
    others = [(k, n) for k, n in by_integrity.items() if k != "verified" and n > 0]

    def clause(states: list[tuple[str, int]]) -> str:
        return "".join(f" · {count(n)} {k.replace('_', ' ')}" for k, n in states)

    if verified < verifiable:
        return f"✕ {ratio} verified{clause([o for o in others if o[0] != 'mismatch'])}"
    if len(others) > 0:
        return f"! {ratio} verified{clause(others)}"
    return f"✓ {ratio} verified"


def _placeholder_reason(n: int) -> str | None:
    """The excluded-placeholder clause for the Access points row (D-349)."""
    if n <= 0:
        return None
    word = "pseudo-AP" if n == 1 else "pseudo-APs"
    return f"({count(n)} null-BSSID {word} excluded)"


def _remainder_by_type(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The remainder rows grouped by type for the visible line (BE-WR-04).

    The server serves one row per (type, reason) with a type's rows adjacent. This sums
    ADJACENT rows of the same ``kismet_type`` (never the label: two raw types can
    shorten to one label) in first-appearance order; on a one-reason-per-type payload it
    returns the rows as served. The title stays per row, so no stored reason is hidden.
    The twin of collector.ts ``remainderByType``.
    """
    out: list[dict[str, Any]] = []
    for r in rows:
        if out and out[-1]["kismet_type"] == r["kismet_type"]:
            out[-1]["devices"] += r["devices"]
        else:
            out.append(
                {"kismet_type": r["kismet_type"], "label": r["label"], "devices": r["devices"]}
            )
    return out


def _remainder_value(k: dict[str, Any]) -> str:
    """"939 devices not ingested (752 Bridged, 187 Device)"; the twin of report.ts.

    Each type once with its total (BE-WR-04); ``_remainder_title`` lists every reason.
    """
    total = k["remainder_total"]
    head = f"{count(total)} {'device' if total == 1 else 'devices'} not ingested"
    if not k["remainder"]:
        return head
    parts = ", ".join(
        f"{count(r['devices'])} {escape_capture(r['label'])}"
        for r in _remainder_by_type(k["remainder"])
    )
    return f"{head} ({parts})"


def _remainder_title(k: dict[str, Any]) -> str:
    """The per-type reasons sentence; the twin of collector.ts remainderTitle."""
    parts = []
    for r in k["remainder"]:
        head = f"{escape_capture(r['label'])} ({count(r['devices'])})"
        parts.append(
            f"{head}." if r["reason"] is None else f"{head}: {escape_capture(r['reason'])}."
        )
    return " ".join([_REMAINDER_LEAD, *parts])


def alert_entry(item: dict[str, Any]) -> str:
    """One alert: ``<HEADER>, <CLASS>, <HH:MM:SS> UTC``, header and class escaped once.

    The clock is UTC from the epoch (never local, D-587), whole seconds truncated. Twin of
    ``frontend/src/format/collector.ts::alertEntry``.
    """
    clock = datetime.datetime.fromtimestamp(int(item["t"]), tz=datetime.UTC).strftime("%H:%M:%S")
    return f"{escape_capture(item['header'])}, {escape_capture(item['alert_class'])}, {clock} UTC"


def alert_list(items: list[dict[str, Any]]) -> str:
    """The alerts joined by ``; ``; past ten, the first ten then ``and <m> more``."""
    shown = [alert_entry(i) for i in items[:ALERT_LIST_CAP]]
    if len(items) > ALERT_LIST_CAP:
        shown.append(f"and {len(items) - ALERT_LIST_CAP} more")
    return "; ".join(shown)


def alert_summary_value(alerts: dict[str, Any]) -> str:
    """``2 (+1 system)``: the non-system figure with the system count beside it."""
    return f"{count(alerts['non_system'] or 0)} (+{count(alerts['system'] or 0)} system)"


def summary_rows(card: dict[str, Any]) -> list[dict[str, Any]]:
    def row(
        key: str,
        value: str,
        reason: str | None = None,
        title: str | None = None,
        mono: bool = True,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "label": SUMMARY_ROW_LABELS.get(key, key),
            "value": value,
            "reason": reason,
            "title": title,
            "mono": mono,
        }

    def unknown(key: str, reason: str) -> dict[str, Any]:
        return row(key, UNKNOWN_GLYPH, reason=reason, mono=False)

    def no_track(key: str) -> dict[str, Any]:
        return row(key, NO_GPS_TRACK, mono=False)

    if card["local_start"] is None:
        reason = {
            "meta_without_start": META_WITHOUT_START_REASON,
            "meta_offset_unusable": META_OFFSET_UNUSABLE_REASON,
        }.get(card.get("local_start_reason"), NO_META_REASON)
        start = unknown("local_start", reason)
    else:
        try:
            start = row("local_start", local_date_time(card["local_start"]))
        except ValueError:
            start = unknown("local_start", "the recorded start time could not be read")
    p = card["positioning"]
    tier_split = (
        f"{percent(p['pct_track'])} track, {percent(p['pct_interp'])} interpolated, "
        f"{percent(p['pct_native'])} native, {percent(p['pct_none'])} unlocated"
    )
    kismet = card.get("collector_kind") == "kismet"

    def na_row(key: str, reason: str) -> dict[str, Any]:
        return row(key, NA, reason=reason, mono=False)

    # D-576: Kismet has no restarts, and its fix and gap counts need an ingested route.
    if card["has_track"]:
        fixes = row("gps_fixes", count(card["gps_fixes"]))
    else:
        fixes = (
            na_row("gps_fixes", NO_ROUTE_REASON)
            if field_state.has_no_route(card)
            else no_track("gps_fixes")
        )
    if not card["has_track"]:
        gaps = (
            na_row("gps_gaps", NO_ROUTE_REASON)
            if field_state.has_no_route(card)
            else no_track("gps_gaps")
        )
    elif card["gps_gaps"] is None:
        gaps = unknown("gps_gaps", NO_META_REASON)
    else:
        gaps = row("gps_gaps", count(card["gps_gaps"]))
    if kismet:
        restarts = na_row("airodump_restarts", RESTARTS_NA_REASON)
    elif card["airodump_restarts"] is None:
        restarts = unknown("airodump_restarts", NO_META_REASON)
    else:
        restarts = row("airodump_restarts", count(card["airodump_restarts"]))
    # NAT-05: the report has no hover, so the alert list is the row's visible reason.
    ka = card["kismet_alerts"]
    if ka["state"] == "na":
        alerts_row = na_row("kismet_alerts", ALERTS_NA_REASON)
    elif ka["state"] == "unknown":
        alerts_row = unknown(
            "kismet_alerts",
            ALERTS_NO_TABLE if ka["reason"] == "no_alerts_table" else ALERTS_PRE_V3,
        )
    else:
        alerts_row = row(
            "kismet_alerts",
            alert_summary_value(ka),
            reason=alert_list(ka["items"]) if ka["items"] else None,
        )
    located_value = (
        f"{of_text(p['located'], p['sightings'])} ({percent(p['percent_located'])})"
    )
    # Native placement needs no route (Pitfall 4), so the Kismet row shows either way.
    if kismet:
        located = row("logged_packets_located", located_value, title=tier_split)
    elif card["has_track"]:
        located = row("sightings_located", located_value, title=tier_split)
    else:
        located = no_track("sightings_located")
    remainder: list[dict[str, Any]] = []
    if kismet and card.get("kismet") is not None:
        k = card["kismet"]
        remainder.append(
            row(
                "kismet_remainder",
                _remainder_value(k),
                title=_remainder_title(k) if k["remainder"] else None,
                mono=False,
            )
        )
    rows = [
        start,
        unknown("duration_s", NO_META_REASON)
        if card["duration_s"] is None
        else row("duration_s", duration(card["duration_s"])),
        unknown("distance_driven_m", NO_DISTANCE_REASON)
        if card["distance_driven_m"] is None
        else row(
            "distance_driven_m",
            miles(card["distance_driven_m"]),
            title=raw_metres(card["distance_driven_m"]),
        ),
        row("aps", count(card["aps"]), reason=_placeholder_reason(card["placeholder_aps"])),
        row("aps_5ghz", count(card["aps_5ghz"])),
        row("clients", count(card["clients"])),
        fixes,
        # CR-01 (D-281): gaps are counted over the track's fixes, so with no track the
        # served 0 is not a measured zero.
        gaps,
        restarts,
        alerts_row,
        located,
        *remainder,
        row("integrity", integrity_text(card["integrity"]), mono=False),
    ]
    return rows


# --- Deltas ---


def parse_state_note(csv_side: str, ie_side: str) -> str:
    return (
        f"! Scope {csv_side} was classified from airodump's CSV summary only and "
        f"scope {ie_side} from parsed beacon frames, so some bucket counts can differ "
        "for that reason alone."
    )


def delta_label(key: str) -> str:
    if key == "matching":
        return MATCHING_LABEL
    if key.startswith("bucket."):
        bucket = key[len("bucket.") :]
        return _PQC_LABEL.get(bucket, bucket)
    if key.startswith("broken."):
        cause = key[len("broken.") :]
        return BROKEN_CAUSE_LABELS.get(cause, cause)
    return SUMMARY_ROW_LABELS.get(key, key)


def format_delta(change: float | None, reason: str | None = None) -> str:
    if change is None:
        if reason == "not_a_count":
            return NOT_A_COUNT
        if reason == "empty_scope":
            return EMPTY_SCOPE_CHANGE
        if reason == "na":
            return NA
        return UNKNOWN_GLYPH
    if change > 0:
        return f"+{count(change)}"
    if change < 0:
        return f"−{count(abs(change))}"
    return "0"


def delta_spoken(change: float | None) -> str:
    if change is None:
        return "not computed"
    if change > 0:
        return f"plus {count(change)}"
    if change < 0:
        return f"minus {count(abs(change))}"
    return "no change"


_MEASURE_FORMAT: dict[str, Callable[[float], str]] = {
    "duration_s": duration,
    "distance_driven_m": miles,
}
_CHANGE_TITLE = {
    "not_a_count": NOT_A_COUNT_TITLE,
    "empty_scope": EMPTY_SCOPE_CHANGE_TITLE,
    "unknown": UNKNOWN_CHANGE_TITLE,
    "na": NA_CHANGE_TITLE,
}


def delta_rows(section: dict[str, Any]) -> list[dict[str, Any]]:
    """The served deltas in served order; the zero-denominator rule is the served reason."""
    rows = []
    for d in section.get("deltas") or []:
        measure = _MEASURE_FORMAT.get(d["key"])
        empty = d["reason"] == "empty_scope"

        def cell(
            value: float | None, of: float | None, na: str | None, *, _m=measure, _e=empty
        ) -> str:
            if na == field_state.NO_ROUTE_NA:
                return f"{NA} ({NO_ROUTE_REASON})"
            if na is not None:
                return field_state.not_captured_text(na)
            if value is None:
                return UNKNOWN_GLYPH
            if _e and (value if of is None else of) == 0:
                return EMPTY_SCOPE_DELTA
            if _m is not None:
                return _m(value)
            return count(value) if of is None else of_text(value, of)

        reason = d["reason"]
        rows.append(
            {
                "key": d["key"],
                "label": delta_label(d["key"]),
                "a": cell(d["a"], d["a_of"], d.get("a_na")),
                "b": cell(d["b"], d["b_of"], d.get("b_na")),
                "change": EMPTY_SCOPE_CHANGE
                if empty
                else format_delta(d["change"], reason),
                "spoken": EMPTY_SCOPE_CHANGE if empty else delta_spoken(d["change"]),
                "notCount": reason == "not_a_count",
                "reason": reason,
                "changeTitle": None if reason is None else _CHANGE_TITLE.get(reason),
            }
        )
    return rows


# --- Registries, keyed by the TypeScript export name ---

PY_BUILDERS: dict[str, Callable[..., Any]] = {
    "count": count,
    "percent": percent,
    "duration": duration,
    "miles": miles,
    "localDateTime": local_date_time,
    "asOfText": as_of_text,
    "asOfLine": as_of_line,
    "scopeDescription": scope_description,
    "undatableDisclosure": undatable_disclosure,
    "queryReadout": query_readout,
    "queryArmText": query_arm_text,
    "capLine": cap_line,
    "sectionHeading": section_heading,
    "sortSentence": sort_sentence,
    "disclosureLine": disclosure_line,
    "ofText": of_text,
    "summaryRows": summary_rows,
    "integrityText": integrity_text,
    "formatDelta": format_delta,
    "deltaRows": delta_rows,
    "parseStateNote": parse_state_note,
}

PY_CONSTANTS: dict[str, Any] = {
    "REDACTION_LINE": REDACTION_LINE,
    "SNAPSHOT_STATEMENT": SNAPSHOT_STATEMENT,
    "SECTION_NOT_COMPUTED": SECTION_NOT_COMPUTED,
    "AMBIGUOUS_SENTENCE": AMBIGUOUS_SENTENCE,
    "MULTI_SESSION_NOTE": MULTI_SESSION_NOTE,
    "MULTI_SESSION_DELTA_NOTE": MULTI_SESSION_DELTA_NOTE,
    "SCOPE_ONLY_NOTE": SCOPE_ONLY_NOTE,
    "CROSS_SESSION_HEADING": CROSS_SESSION_HEADING,
    "NOT_A_COUNT_TITLE": NOT_A_COUNT_TITLE,
    "EMPTY_SCOPE_DELTA": EMPTY_SCOPE_DELTA,
    "EMPTY_SCOPE_CHANGE": EMPTY_SCOPE_CHANGE,
    "NA_CHANGE_TITLE": NA_CHANGE_TITLE,
    "EMPTY_SCOPE_CHANGE_TITLE": EMPTY_SCOPE_CHANGE_TITLE,
    "UNKNOWN_CHANGE_TITLE": UNKNOWN_CHANGE_TITLE,
    "ZERO_AP_HEADING": ZERO_AP_HEADING,
    "REPORT_ZERO_AP_BODY": REPORT_ZERO_AP_BODY,
    "CAPTURED_HEADING": CAPTURED_HEADING,
    "CAPTURED_LEAD": CAPTURED_LEAD,
    "EXPOSURE_HEADING": EXPOSURE_HEADING,
    "EXPOSURE_LEAD": EXPOSURE_LEAD,
    "NOT_PARSED_NOTICE": NOT_PARSED_NOTICE,
    "KISMET_NOT_PARSED_NOTICE": KISMET_NOT_PARSED_NOTICE,
    "KISMET_PMF_NOTICE": KISMET_PMF_NOTICE,
    "KISMET_EXPOSURE_LEAD": KISMET_EXPOSURE_LEAD,
    "NO_SESSIONS_SENTENCE": NO_SESSIONS_SENTENCE,
    "QUERY_ASKED": QUERY_ASKED,
    "SAVED_QUERY_NOT_FOUND": SAVED_QUERY_NOT_FOUND,
    "PQC_HEADING": PQC_HEADING,
    "SUMMARY_HEADING": SUMMARY_HEADING,
    "UNKNOWN_GLYPH": UNKNOWN_GLYPH,
    "NO_GPS_TRACK": NO_GPS_TRACK,
    "NO_META_REASON": NO_META_REASON,
    "NO_READING_REASON": NO_READING_REASON,
    "NO_DISTANCE_REASON": NO_DISTANCE_REASON,
    "RESTARTS_NA_REASON": RESTARTS_NA_REASON,
    "NO_ROUTE_REASON": NO_ROUTE_REASON,
    "NATIVE_UNTESTED_TAG": NATIVE_UNTESTED_TAG,
    "NATIVE_RADIUS_UNKNOWN": NATIVE_RADIUS_UNKNOWN,
    "CROSSCHECK_FLOOR_M": CROSSCHECK_FLOOR_M,
    "CROSSCHECK_OUTLIER_M": CROSSCHECK_OUTLIER_M,
    "CROSSCHECK_WINDOW_S": CROSSCHECK_WINDOW_S,
    "CROSSCHECK_SPEED_FLOOR_MS": CROSSCHECK_SPEED_FLOOR_MS,
    "ALERTS_NA_REASON": ALERTS_NA_REASON,
    "ALERTS_PRE_V3": ALERTS_PRE_V3,
    "ALERTS_NO_TABLE": ALERTS_NO_TABLE,
    "SUMMARY_ROW_LABELS": SUMMARY_ROW_LABELS,
    "COLUMN_FIGURE": COLUMN_FIGURE,
    "COLUMN_SCOPE_A": COLUMN_SCOPE_A,
    "COLUMN_SCOPE_B": COLUMN_SCOPE_B,
    "COLUMN_CHANGE": COLUMN_CHANGE,
    "NOT_A_COUNT": NOT_A_COUNT,
    "MATCHING_LABEL": MATCHING_LABEL,
    "PROVENANCE_HEADING": PROVENANCE_HEADING,
    "PROVENANCE_TERMS": PROVENANCE_TERMS,
    "PROBED_SSIDS_VALUE": PROBED_SSIDS_VALUE,
    "TIME_COLUMN_SUFFIX": TIME_COLUMN_SUFFIX,
    "REPORT_ROW_CAP": REPORT_ROW_CAP,
    "BROKEN_CAUSE_LABELS": BROKEN_CAUSE_LABELS,
}
