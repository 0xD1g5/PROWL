"""Pure: no SQL, no executor, no I/O. The Python half of the compare copy the report prints.

``frontend/src/format/compare.ts`` is the source of truth and
``frontend/src/test/compare-copy-golden.json`` pins the two together: vitest asserts the
TypeScript output against the golden and ``tests/test_compare_copy_golden.py`` asserts this
module's output against the same file (D-503). A paraphrase is a defect. Display words
only; this module is a declared vocabulary home in ``tests/test_compare_census.py``
(D-504): it renders the status words, it never classifies anything.

Only what the exported report section prints is ported. App-only copy (radius control,
export button, recompute lines) stays in TypeScript. HTML escaping belongs to the
exporter; every string here is plain text. Figures are formatted, never derived (D-461):
``changes_more`` is rendered from the served figure, never computed here.

Special characters, by code point, built with ``chr()``:
middle dot U+00B7, right arrow U+2192, down arrow U+2193, up arrow U+2191, left-right
arrow U+2194, warning sign U+26A0.

SQL head-word trap: ``codescan.sql_literals`` treats any string constant whose text
begins, after whitespace, with select / with / insert / update / delete / replace /
create / drop / alter / pragma as SQL, and an f-string's literal pieces are separate
constants. No literal below starts that way; keep it so.
"""

from collections.abc import Callable
from typing import Any

from backend import field_state, limits
from backend.report_copy import count

_DOT = chr(0xB7)
_ARROW_RIGHT = chr(0x2192)
_ARROW_DOWN = chr(0x2193)
_ARROW_UP = chr(0x2191)
_ARROW_BOTH = chr(0x2194)

EARLIEST = " (earliest)"
WARNING_GLYPH = chr(0x26A0)
ARROW = f" {_ARROW_RIGHT} "
SECURITY_CHANGES_HEADING = "Security changes"
CHANGES_HEADERS = ["ESSID", "BSSID", "Change", "Direction"]
NO_SECURITY_CHANGES = "No network changed security between these drives."
UNORDERED_PREFIX = '"'
UNORDERED_SUFFIX = "\" has no start time, so the drives can't be put in order."

_FIELD_WORDS = {
    "pmf": "PMF",
    "mobile": "Mobile flag",
    "kismet_type": "Kismet type",
}
_COLLECTOR_WORDS = {"airodump": "airodump", "kismet": "Kismet"}
_EVIDENCE_MISSING = "evidence missing"
NOT_COMPARABLE_PREFIX = "Not comparable: "
_COLLECTOR_DIFFERS_HEAD = " used a different collector from the baseline."
_COLLECTOR_DIFFERS_TAIL = (
    " PMF is compared only where both drives hold a value,"
    " and security only by its normalised class."
    " A security difference that one collector's record explains is not compared."
    " Gone and new across collectors can reflect what each collector could hear,"
    " not only what changed."
)
_SECURITY_CLAUSES = {
    "airodump_no_beacon": (
        "Security, because airodump heard no beacon from this network on ",
        ", so it recorded no cipher or authentication",
    ),
    "kismet_no_beacon": (
        "Security, because Kismet heard no frame that carries this network's security on ",
        "",
    ),
    "kismet_sae_only": (
        "Security, because Kismet recorded SAE only on ",
        ", while airodump recorded both WPA3 and WPA2",
    ),
    "kismet_owe": (
        "Security, because Kismet recorded this Enhanced Open (OWE) network as WPA3 on ",
        "",
    ),
    "kismet_group_cipher_only": (
        "Security, because Kismet recorded only a group cipher and no key management on ",
        ", while airodump recorded the network as open",
    ),
}
_SECURITY_FALLBACK_LEAD = "Security, explained by the collector on "

_STATUS_WORDS = {
    "persisting": "persisting",
    "changed": "changed",
    "gone": "gone",
    "not_re_surveyed": "not re-surveyed",
    "new": "new",
    "first_observed": "first observed",
}
_DIRECTION_WORDS = {
    "downgrade": "Downgrade",
    "upgrade": "Upgrade",
    "same_tier": "Same tier",
}
_DIRECTION_GLYPHS = {
    "downgrade": _ARROW_DOWN,
    "upgrade": _ARROW_UP,
    "same_tier": _ARROW_BOTH,
}
_RANDOMIZED_CLAUSE = {
    "exclude": "counted apart and not shown.",
    "include": "counted apart and shown with a randomized tag.",
    "only": "counted apart. Only these are shown.",
}


def _plural(n: float, one: str, many: str) -> str:
    return f"{count(n)} {one if n == 1 else many}"


def radius_line(radius_m: float, is_default: bool) -> str:
    note = (
        " (default)"
        if is_default
        else f" (default {count(limits.COMPARE_RADIUS_DEFAULT_M)} m)"
    )
    return (
        f"Coverage radius {count(radius_m)} m{note}. "
        f"Gone and new need the other drive's GPS track within {count(radius_m)} m."
    )


def headline_lead_in(of: float, of_label: str) -> str:
    return f"Of {count(of)} {of_label}:"


def status_word(status: str) -> str:
    return _STATUS_WORDS.get(status, "unclassified")


def changed_clause(downgrades: float) -> str:
    return f"({_plural(downgrades, 'downgrade', 'downgrades')})"


def strip_text(items: list[dict[str, Any]]) -> str:
    parts = []
    for item in items:
        text = f"{status_word(item['status'])} {count(item['count'])}"
        if item.get("downgrades") is not None:
            text += f" {changed_clause(item['downgrades'])}"
        parts.append(text)
    return f" {_DOT} ".join(parts)


def randomized_line(n: float, of: float, of_label: str, mode: str) -> str:
    clause = _RANDOMIZED_CLAUSE.get(mode, _RANDOMIZED_CLAUSE["exclude"])
    return f"Randomized: {count(n)} of {count(of)} {of_label}, {clause}"


def security_explained_line(n: float) -> str | None:
    """The explained-security disclosure line; None at 0 so nothing renders."""
    if n == 0:
        return None
    noun = _plural(n, "security difference", "security differences")
    return f"{noun} explained by the collector, not compared."


def name_separators(n: int) -> list[str]:
    return [" and " if i == n - 2 else ", " for i in range(max(0, n - 1))]


def _no_track_text(n: int) -> str:
    if n == 1:
        return " has no GPS track, so it can't confirm anything gone or new."
    return " have no GPS track, so they can't confirm anything gone or new."


def _no_route_text(n: int) -> str:
    if n == 1:
        return (
            " has no GPS route, so it can't confirm anything gone or new."
            " Its networks are still placed at Kismet's own GPS fixes."
        )
    return (
        " have no GPS route, so they can't confirm anything gone or new."
        " Their networks are still placed at Kismet's own GPS fixes."
    )


def _bands_from_channels_text(n: int) -> str:
    if n == 1:
        return (
            " recorded a channel list instead of a band setting, so its bands were"
            " worked out from the channels."
        )
    return (
        " recorded channel lists instead of a band setting, so their bands were"
        " worked out from the channels."
    )


def _bands_not_recorded_text(n: int) -> str:
    if n == 1:
        return (
            " didn't record which bands it captured, so a network it missed there"
            " can't be called gone or new."
        )
    return (
        " didn't record which bands they captured, so a network they missed there"
        " can't be called gone or new."
    )


_COMPARABILITY_TEXT: dict[str, Callable[[int], str]] = {
    "band_differs": lambda n: (
        " captured different bands from the baseline. A network on a band a drive"
        " didn't capture can't be called gone or new there."
    ),
    "no_track": _no_track_text,
    "no_route": _no_route_text,
    "collector_differs": lambda n: _COLLECTOR_DIFFERS_HEAD + _COLLECTOR_DIFFERS_TAIL,
    "setup_differs": lambda n: (
        " used a different capture setup from the baseline. Some differences may"
        " come from the setup, not the area."
    ),
    "bands_from_channels": _bands_from_channels_text,
    "bands_not_recorded": _bands_not_recorded_text,
    "tz_default": lambda n: (
        ": the time zone couldn't be read from the capture, so the default was used."
        " Start times may be off by hours."
    ),
}


def _collector_differs_text(fields: list[str] | None) -> str:
    """The collector_differs body: the served fields named, never one the server omitted."""
    words = [_FIELD_WORDS[f] for f in (fields or []) if f in _FIELD_WORDS]
    if not words:
        return _COLLECTOR_DIFFERS_HEAD + _COLLECTOR_DIFFERS_TAIL
    seps = name_separators(len(words))
    names = "".join(w + (seps[i] if i < len(seps) else "") for i, w in enumerate(words))
    return (
        f"{_COLLECTOR_DIFFERS_HEAD} Fields only one collector captures are not"
        f" compared across them: {names}.{_COLLECTOR_DIFFERS_TAIL}"
    )


def comparability_sentence(
    kind: str,
    labels: list[str],
    detail: str | None = None,
    fields: list[str] | None = None,
) -> dict[str, Any] | None:
    text = _COMPARABILITY_TEXT.get(kind)
    if text is None:
        return None
    if kind == "setup_differs" and detail:
        body = (
            " used a different capture setup from the baseline ("
            + detail
            + "). Some differences may come from the setup, not the area."
        )
    elif kind == "collector_differs":
        body = _collector_differs_text(fields)
    else:
        body = text(len(labels))
    return {
        "labels": list(labels),
        "separators": name_separators(len(labels)),
        "text": body,
    }


def row_reason(
    code: str,
    radius_m: float,
    band: str | None = None,
    est_method: str | None = None,
) -> str | None:
    """The row-level coverage reason, or None for a code this build does not know.

    Only the covered reason has a native arm (D-582); the rest mirror ``rowReason``.
    """
    if code == "covered" and est_method == "native_peak":
        return (
            "Checked at a native Kismet position: the track of the drive that missed it"
            f" passed within {count(radius_m)} m."
        )
    band_words = "that band" if band is None or band == "" else f"{band} GHz"
    reasons = {
        "covered": f"Checked: the track of the drive that missed it passed within {count(radius_m)} m.",
        "track_gap": "Not checked: GPS gap near this position.",
        "out_of_radius": f"Not checked: no track passed within {count(radius_m)} m.",
        "band_not_captured": f"Not checked: a drive didn't capture {band_words}.",
        "no_track": "Not checked: a drive has no GPS track.",
        "no_position": "Not checked: no drive could place this network.",
        "position_uncertain": "Not checked: the position is too uncertain.",
        "band_unknown": "Not checked: the band is unknown.",
    }
    return reasons.get(code)


def _cause(field: str, reason: str, family: str | None) -> str:
    if field == "pmf":
        key = (reason, "kismet" if family == "kismet" else "airodump")
        return field_state.PMF_CAUSE.get(key, _EVIDENCE_MISSING)
    return field_state.MOBILE_CAUSE.get((reason, "kismet"), _EVIDENCE_MISSING)


def not_comparable_line(items: list[dict[str, Any]]) -> str | None:
    """``Not comparable: <clause>; <clause>.`` or None; twin of ``notComparableLine``."""
    clauses = []
    for item in items:
        field = item["field"]
        if field == "security_class":
            lead, tail = _SECURITY_CLAUSES.get(item["reason"], (_SECURITY_FALLBACK_LEAD, ""))
            clauses.append(f"{lead}{item['drive']}{tail}")
            continue
        if field not in ("pmf", "mobile"):
            continue
        word = _FIELD_WORDS.get(field, field)
        by = _COLLECTOR_WORDS.get(item["reason"])
        if by is not None:
            clauses.append(f"{word} not captured by {by} on {item['drive']}")
        else:
            cause = _cause(field, item["reason"], item.get("family"))
            clauses.append(f"{word} unknown on {item['drive']} ({cause})")
    if not clauses:
        return None
    return NOT_COMPARABLE_PREFIX + "; ".join(clauses) + "."


def direction_word(direction: str | None) -> str:
    return "" if direction is None else _DIRECTION_WORDS.get(direction, "")


def direction_glyph(direction: str | None) -> str:
    return "" if direction is None else _DIRECTION_GLYPHS.get(direction, "")


def drive_count_unavailable(n: float) -> str:
    return f"This section needs 2 to 8 drives; this scope has {count(n)}."


def changes_more(n: float) -> str:
    return (
        f"And {count(n)} more. The comparison table filtered to changed lists"
        " every one and exports them as CSV."
    )


# --- Registries, keyed by the TypeScript export name ---

PY_BUILDERS: dict[str, Callable[..., Any]] = {
    "radiusLine": radius_line,
    "headlineLeadIn": headline_lead_in,
    "statusWord": status_word,
    "stripText": strip_text,
    "changedClause": changed_clause,
    "randomizedLine": randomized_line,
    "comparabilitySentence": comparability_sentence,
    "nameSeparators": name_separators,
    "directionWord": direction_word,
    "directionGlyph": direction_glyph,
    "driveCountUnavailable": drive_count_unavailable,
    "changesMore": changes_more,
    "rowReason": row_reason,
    "notComparableLine": not_comparable_line,
    "securityExplainedLine": security_explained_line,
}

PY_CONSTANTS: dict[str, Any] = {
    "EARLIEST": EARLIEST,
    "WARNING_GLYPH": WARNING_GLYPH,
    "ARROW": ARROW,
    "SECURITY_CHANGES_HEADING": SECURITY_CHANGES_HEADING,
    "CHANGES_HEADERS": CHANGES_HEADERS,
    "NO_SECURITY_CHANGES": NO_SECURITY_CHANGES,
    "UNORDERED_PREFIX": UNORDERED_PREFIX,
    "UNORDERED_SUFFIX": UNORDERED_SUFFIX,
}
