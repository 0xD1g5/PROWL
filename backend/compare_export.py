"""Comparison-table CSV: columns, rows and filename (CMP-08, CMP-10, D-493..D-496, D-509).

Pure: no SQL, no I/O. Every header and cell is written by ``query_export.write_csv``, so
ESSIDs and operator drive labels are escaped and formula-guarded on the one hardened
path. No probe accessor is read, so nothing redacted can leak. Status text is copied from
the classified row; this module holds no status-token constant.

Display columns follow the compare table's order minus the hidden ones; the evidence
columns are always present. The radius and baseline repeat on every row so the file is
self-describing without a preamble line.

D-633 (refines D-623): each drive's column is followed by a ``<drive header> collector``
column holding that drive's collector family, or the bare ``unknown`` marker when the
session has none recorded. These columns are always written; the hide list never removes
them. There is no row-level collector column, so the value comes from ``result["sessions"]``.
"""

from backend import compare, query_export
from backend.field_state import UNKNOWN_MARKER

# Twin of frontend/src/format/compareState.ts COMPARE_HIDEABLE_COLUMN_IDS.
COMPARE_EXPORT_HIDEABLE = (
    "essid",
    "status",
    "security_class",
    "band",
    "channel",
    "best_power",
    "vendor",
    "drives",
)

# Visible compare columns reusing the query export getters. Status and drives are
# evidence columns and always present.
DISPLAY_ORDER = (
    "bssid",
    "essid",
    "security_class",
    "band",
    "channel",
    "best_power",
    "vendor",
)

EVIDENCE_COLUMNS = (
    "status",
    "security_from",
    "security_to",
    "security_direction",
    "security_not_compared",
    "security_not_compared_from",
    "security_not_compared_to",
    "randomized",
)
TAIL_COLUMNS = (
    "coverage_reason",
    "coverage_radius_m",
    "radius_is_default",
    "baseline_key",
)


def drive_header(index, session):
    """``<letter> <label> [<session_key>]``: B for the baseline, then 2..N."""
    letter = "B" if index == 0 else str(index + 1)
    label = session.get("label") or session["session_key"]
    return f"{letter} {label} [{session['session_key']}]"


def _drive_cell(row, key):
    if key in row["seen_in"]:
        return "seen"
    return (row.get("coverage") or {}).get("by_session", {}).get(key)


def _baseline_key(result):
    for session in result["sessions"]:
        if session.get("role") == "baseline":
            return session["session_key"]
    return result["sessions"][0]["session_key"] if result["sessions"] else None


def _security_not_compared(row):
    """``(code, from_class, to_class)`` of the row's security entry, else three Nones.

    WR-01: the classes are the baseline side's then the comparison side's, as the entry
    carries them; they never fill ``security_from`` / ``security_to``.
    """
    for entry in row.get("not_comparable") or []:
        if entry["field"] == compare.SECURITY_ENTRY_FIELD:
            return entry["reason"], entry.get("from_class"), entry.get("to_class")
    return None, None, None


def header_and_rows(result, rows, hidden):
    """(header list, generator of value lists) for the classified rows."""
    hidden = set(hidden)
    pairs = [
        pair
        for col in DISPLAY_ORDER
        if col not in hidden
        for pair in query_export.EXPORT_COLUMNS[col]
    ]
    sessions = result["sessions"]
    header = (
        [name for name, _ in pairs]
        + list(EVIDENCE_COLUMNS)
        + [
            name
            for i, s in enumerate(sessions)
            for name in (drive_header(i, s), drive_header(i, s) + " collector")
        ]
        + list(TAIL_COLUMNS)
    )
    radius = result["coverage_radius_m"]
    is_default = result["radius_is_default"]
    baseline = _baseline_key(result)

    def values():
        for row in rows:
            out = [get(row, {}) for _, get in pairs]
            out += [
                row["status"],
                row["security_from"],
                row["security_to"],
                row["security_direction"],
                *_security_not_compared(row),
                row["randomized"],
            ]
            for s in sessions:
                out.append(_drive_cell(row, s["session_key"]))
                out.append(s.get("collector_kind") or UNKNOWN_MARKER)
            out += [
                (row.get("coverage") or {}).get("reason"),
                radius,
                is_default,
                baseline,
            ]
            yield out

    return header, values()


def csv_bytes(result, rows, hidden):
    header, values = header_and_rows(result, rows, hidden)
    return query_export.write_csv(header, values)


def filename(n_drives, radius_m, now):
    return query_export.export_filename(f"compare-{n_drives}-drives-r{radius_m}", now)
