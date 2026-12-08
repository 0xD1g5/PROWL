"""CSV export of a query result (QRY-02, D-264, D-267, D-270).

The CSV is a new untrusted-ESSID boundary: capture text leaves the app in a file a
spreadsheet interprets. Every STRING cell that begins with a formula trigger gets a
leading apostrophe. The guard applies to string cells only because OWASP's CSV-injection
guidance is about untrusted text and a numeric cell is server-formatted (D-267 amends
D-264): a power of -60 is written as ``-60``, not ``'-60``.

No ``defusedcsv`` (or any other CSV-sanitiser) dependency is used: it declares support
only up to Python 3.13 and the project runs 3.14, so the in-tree guard is widened
instead (D-356).

This is the one place an ESSID is altered on export (D-359, D-360). Every string cell is
first passed through ``escape_capture`` (control characters become a backslash, ``x`` and
two hex digits; format characters a backslash, ``u`` and four hex digits; a backslash is
doubled) and THEN through ``guard_cell`` (D-362). The order matters: after escaping, the
first character is either the original, non-escapable first character or a backslash, so
a leading U+001B or U+200B before ``=`` becomes a cell starting with a backslash, which
no spreadsheet reads as a formula, instead of hiding the trigger behind an invisible
character. The trigger set (D-361) adds ``|``, ``%`` and the full-width equals, plus,
minus and at sign. TAB, CR and LF stay in the tuple even though escaping means they can
no longer lead a cell: ``guard_cell`` is public and tested alone, and they matter again
if the escape is ever removed. Escaping also leaves no CR or LF in a cell, so every CSV
row is one physical line.

Probes are not network fields, so nothing redacted can leak, and there is no coordinate
column because the table shows none.

Pure: no SQL, no executor, no I/O beyond an in-memory buffer.
"""

import csv
import datetime
import io
import re

from backend import field_state, query
from backend.capture_text import escape_capture
from backend.report_posture import PMF_LABEL

FORMULA_TRIGGERS = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
    "\n",
    "|",
    "%",
    chr(0xFF1D),
    chr(0xFF0B),
    chr(0xFF0D),
    chr(0xFF20),
)
MAX_FILENAME_STEM = 64
FALLBACK_NAME = "query"
_UNSAFE_RUN = re.compile(r"[^A-Za-z0-9._-]+")


def _iso(value):
    """Epoch seconds -> ISO-8601 UTC with ``Z``; anything else passes through."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    moment = datetime.datetime.fromtimestamp(value, tz=datetime.UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _label(table, key):
    return None if key is None else table.get(key, key)


def _state(row, names):
    geo = row["geo"]
    kind = geo["kind"]
    if kind == "state":
        code = geo["code"]
        return code, names.get(code, code)
    return kind, query.GEO_KIND_LABEL.get(kind, kind)


def _tier(row):
    method = row["est_method"]
    # native_peak is an explicit key in TIER_OF_METHOD, never the fallback.
    return query.TIER_OF_METHOD.get(method, query.TIER_NO_METHOD)


def _collector(row):
    kind = row["collector_kind"]
    return field_state.UNKNOWN_MARKER if kind is None else kind


def _kismet_type(row):
    """n/a on an airodump row, the stored type on Kismet, unknown when none is stored (D-622)."""
    kind = row["collector_kind"]
    if kind is None:
        return field_state.UNKNOWN_MARKER
    if kind == "airodump":
        return field_state.NA_MARKER
    kismet_type = row["kismet_type"]
    return field_state.UNKNOWN_MARKER if kismet_type is None else kismet_type


def _err_m(row):
    """The served radius on an interpolated or native row, n/a on any other tier, never blank.

    D-628 as amended by XCK-03 / D-653 (plan 26-12): a native row carries the cross-check
    radius exactly as served (not ceiled, like the interpolated precedent), or ``unknown``
    when the basis is unknown. Interpolated rows are unchanged; measured rows read ``n/a``.
    """
    if _tier(row) not in ("interpolated", "native"):
        return field_state.NA_MARKER
    err = row["err_m"]
    return field_state.UNKNOWN_MARKER if err is None else err


def _err_basis(row):
    """Why the radius is what it is (D-653): the cross-check basis, interpolation, or n/a."""
    tier = _tier(row)
    if tier == "native":
        return field_state.csv_cell(row["err_basis"], str)
    if tier == "interpolated":
        return "interpolation"
    return field_state.NA_MARKER


def _mobile(row):
    return field_state.csv_cell(row["mobile"], bool)


def _span_m(row):
    return field_state.csv_cell(row["span_m"], field_state.span_csv)


def _pmf(row):
    return field_state.csv_cell(row["pmf"], str)


def _pmf_label(row):
    return field_state.csv_cell(row["pmf"], lambda key: PMF_LABEL.get(key, key))


EXPORT_COLUMNS = {
    "essid": (
        ("ssid", lambda r, n: r["essid"]),
        ("hidden", lambda r, n: r["hidden"]),
    ),
    "session": (
        ("session_key", lambda r, n: r["session_key"]),
        ("session_name", lambda r, n: r["session_name"]),
    ),
    "collector": (("collector", lambda r, n: _collector(r)),),
    "kismet_type": (("kismet_type", lambda r, n: _kismet_type(r)),),
    "mobile": (("mobile", lambda r, n: _mobile(r)),),
    "span_m": (("span_m", lambda r, n: _span_m(r)),),
    "pmf": (
        ("pmf", lambda r, n: _pmf(r)),
        ("pmf_label", lambda r, n: _pmf_label(r)),
    ),
    "bssid": (("bssid", lambda r, n: r["bssid"]),),
    "vendor": (("vendor", lambda r, n: r["vendor"]),),
    "channel": (("channel", lambda r, n: r["channel"]),),
    "band": (
        ("band", lambda r, n: r["band"]),
        ("band_label", lambda r, n: _label(query.BAND_LABEL, r["band"])),
    ),
    "security_class": (
        ("security", lambda r, n: r["security_class"]),
        (
            "security_label",
            lambda r, n: _label(query.SECURITY_LABEL, r["security_class"]),
        ),
    ),
    "pqc": (
        ("pqc", lambda r, n: r["pqc"]["bucket"]),
        ("pqc_label", lambda r, n: _label(query.PQC_LABEL, r["pqc"]["bucket"])),
    ),
    "pqc_bits": (("pqc_bits", lambda r, n: r["pqc"]["bits"]),),
    "pqc_nist": (("pqc_nist", lambda r, n: r["pqc"]["nist"]),),
    "state": (
        ("state", lambda r, n: _state(r, n)[0]),
        ("state_label", lambda r, n: _state(r, n)[1]),
    ),
    "tier": (
        ("est_method", lambda r, n: r["est_method"]),
        ("tier", lambda r, n: _label(query.TIER_LABEL, _tier(r))),
        ("err_m", lambda r, n: _err_m(r)),
        ("err_basis", lambda r, n: _err_basis(r)),
    ),
    "first_seen": (("first_seen_utc", lambda r, n: _iso(r["first_seen_utc"])),),
    "last_seen": (("last_seen_utc", lambda r, n: _iso(r["last_seen_utc"])),),
    "best_power": (("power_dbm", lambda r, n: r["best_power"]),),
}


def guard_cell(text):
    """Prefix ``'`` to a string that a spreadsheet would read as a formula."""
    if text.startswith(FORMULA_TRIGGERS):
        return "'" + text
    return text


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return guard_cell(escape_capture(str(value)))


def write_csv(header, value_rows):
    """The one RFC 4180 writer (CRLF, minimal quoting), UTF-8 with a BOM.

    Every header and every cell goes through ``_cell``, so a drive label in a header is
    neutralised exactly like an ESSID in a body cell (D-493, D-497).
    """
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow([_cell(h) for h in header])
    for values in value_rows:
        writer.writerow([_cell(v) for v in values])
    # U+FEFF, the CSV BOM, written by code so the source holds no live format character.
    return (chr(0xFEFF) + buf.getvalue()).encode("utf-8")


def csv_bytes(rows, visible, state_names):
    """The query export file: header names and getter values handed to ``write_csv``."""
    columns = [pair for col in visible for pair in EXPORT_COLUMNS[col]]
    return write_csv(
        [name for name, _ in columns],
        ([get(row, state_names) for _, get in columns] for row in rows),
    )


def sanitise_name(name, fallback=FALLBACK_NAME):
    """Only ``[A-Za-z0-9._-]``, runs collapsed to ``-``, edges stripped, 64 chars."""
    if not name:
        return fallback
    cleaned = _UNSAFE_RUN.sub("-", name)
    cleaned = re.sub(r"-{2,}", "-", cleaned)[:MAX_FILENAME_STEM].strip("-.")
    return cleaned or fallback


def _utc_now():
    return datetime.datetime.now(datetime.UTC)


def export_filename(name, now, ext="csv", fallback=FALLBACK_NAME):
    """``<sanitised name>-YYYY-MM-DD.<ext>`` with the date taken in UTC.

    The one sanitiser for every export; the HTML report export passes ``html`` and its
    own fallback (D-285). The defaults keep the CSV behaviour unchanged.
    """
    stamp = now.astimezone(datetime.UTC).date().isoformat()
    return f"{sanitise_name(name, fallback)}-{stamp}.{ext}"
