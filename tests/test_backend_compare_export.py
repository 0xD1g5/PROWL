"""backend/compare_export.py and the shared writer (CMP-08, D-493..D-496, D-509).

Synthetic inputs only. No MAC literals: BSSIDs are format strings from integers, and
special characters are built with chr().
"""

import datetime
import re

from backend import query_export


def test_write_csv_guards_and_escapes_headers():
    rlo = chr(0x202E)
    out = query_export.write_csv(["a", "=b", "x" + rlo + "y"], [])
    text = out.decode("utf-8")
    header = text.lstrip(chr(0xFEFF)).split("\r\n")[0]
    assert header.split(",")[1] == "'=b"
    assert rlo not in text
    assert "\\u202e" in header.lower()


def test_write_csv_bom_crlf_and_scalars():
    out = query_export.write_csv(["a", "b", "c", "d"], [[1, True, None, "x"]])
    assert out.startswith(b"\xef\xbb\xbf")
    assert out.decode("utf-8").lstrip(chr(0xFEFF)) == "a,b,c,d\r\n1,true,,x\r\n"


# ---- compare_export ---------------------------------------------------------------

import pathlib

from backend import compare_export

KEYS = ["k" + "base", "k" + "two", "k" + "three"]


def _bssid(n):
    return ":".join(f"{(n >> s) & 255:02x}" for s in (40, 32, 24, 16, 8, 0))


def _result(labels=("Run one", "Run two", "Run three"), kinds=("airodump", "kismet", None)):
    sessions = [
        {
            "session_key": k,
            "label": lab,
            "role": "baseline" if i == 0 else "drive",
            "start_utc": i,
            "id": i + 1,
            "collector_kind": kinds[i],
        }
        for i, (k, lab) in enumerate(zip(KEYS, labels, strict=True))
    ]
    return {
        "sessions": sessions,
        "coverage_radius_m": 200,
        "radius_is_default": False,
    }


def _row(n, seen, by_session=None, reason=None):
    cov = None
    if by_session is not None:
        cov = {
            "reason": reason,
            "radius_m": 200,
            "tested_at": None,
            "by_session": by_session,
        }
    return {
        "bssid": _bssid(n),
        "essid": "net",
        "hidden": False,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -60,
        "vendor": "Acme",
        "status": "st" + str(n),
        "randomized": False,
        "seen_in": list(seen),
        "security_from": None,
        "security_to": None,
        "security_direction": None,
        "coverage": cov,
    }


def _build(hidden=(), result=None, rows=None):
    result = result or _result()
    rows = rows if rows is not None else [_row(1, [KEYS[0]])]
    return compare_export.header_and_rows(result, rows, hidden)


def test_drive_cells_seen_reason_blank():
    rows = [
        _row(
            1,
            [KEYS[0]],
            {KEYS[1]: "out_of_radius", KEYS[2]: "band_not_captured"},
            "out_of_radius",
        ),
        _row(2, [KEYS[0], KEYS[1]]),
    ]
    header, values = _build(rows=rows)
    data = list(values)
    i = header.index(compare_export.drive_header(0, _result()["sessions"][0]))
    # Each drive column is followed by its collector column (D-633).
    assert data[0][i : i + 6] == [
        "seen", "airodump", "out_of_radius", "kismet", "band_not_captured", "unknown",
    ]  # fmt: skip
    assert data[1][i : i + 6] == [
        "seen", "airodump", "seen", "kismet", None, "unknown",
    ]  # fmt: skip


def test_header_order_unhidden():
    header, _ = _build()
    assert header == [
        "bssid", "ssid", "hidden", "security", "security_label", "band", "band_label",
        "channel", "power_dbm", "vendor", "status", "security_from", "security_to",
        "security_direction", "security_not_compared", "security_not_compared_from",
        "security_not_compared_to", "randomized",
        f"B Run one [{KEYS[0]}]", f"B Run one [{KEYS[0]}] collector",
        f"2 Run two [{KEYS[1]}]", f"2 Run two [{KEYS[1]}] collector",
        f"3 Run three [{KEYS[2]}]", f"3 Run three [{KEYS[2]}] collector",
        "coverage_reason", "coverage_radius_m", "radius_is_default", "baseline_key",
    ]  # fmt: skip


def test_hidden_drops_display_only():
    full, _ = _build()
    header, _ = _build(hidden=["essid", "vendor"])
    assert [h for h in full if h not in header] == ["ssid", "hidden", "vendor"]
    same, _ = _build(hidden=["status", "drives"])
    assert same == full


def test_collector_columns_survive_every_hide_and_no_row_level_column():
    full, _ = _build()
    header, _ = _build(hidden=compare_export.COMPARE_EXPORT_HIDEABLE)
    want = [h for h in full if h.endswith(" collector")]
    assert len(want) == 3
    assert [h for h in header if h.endswith(" collector")] == want
    assert "collector" not in full and "collector_kind" not in full


def test_collector_cell_is_never_empty():
    _header, values = _build(rows=[_row(1, [KEYS[0]]), _row(2, [KEYS[1]])])
    header, _ = _build()
    idx = [i for i, h in enumerate(header) if h.endswith(" collector")]
    for vals in values:
        assert [vals[i] for i in idx] == ["airodump", "kismet", "unknown"]


def test_body_has_no_comment_or_summary_row():
    out = compare_export.csv_bytes(_result(), [_row(1, [KEYS[0]])], []).decode("utf-8")
    lines = out.lstrip(chr(0xFEFF)).split("\r\n")
    assert len(lines) == 3 and lines[2] == ""
    assert not [x for x in lines if x.startswith("#")]
    assert "Not comparable" not in out and "Never matched" not in out


def test_tail_columns_repeat_on_every_row():
    rows = [_row(1, [KEYS[0]]), _row(2, [KEYS[0]])]
    _header, values = _build(rows=rows)
    for vals in values:
        assert vals[-3:] == [200, False, KEYS[0]]


def test_empty_label_falls_back_to_key():
    header, _ = _build(result=_result(labels=("", None, "x")))
    assert f"B {KEYS[0]} [{KEYS[0]}]" in header
    assert f"2 {KEYS[1]} [{KEYS[1]}]" in header


def test_filename():
    now = datetime.datetime(2026, 3, 4, 12, tzinfo=datetime.UTC)
    assert (
        compare_export.filename(3, 150, now) == "compare-3-drives-r150-2026-03-04.csv"
    )


def test_no_probe_header_and_drive_label_guarded():
    header, _ = _build(result=_result(labels=("=evil", "b", "c")))
    assert not [h for h in header if re.search("probe", h, re.IGNORECASE)]
    out = compare_export.csv_bytes(
        _result(labels=("=evil", "b", "c")), [_row(1, [KEYS[0]])], []
    )
    assert f"'B =evil [{KEYS[0]}]".encode() not in out  # letter leads, not the label
    assert out.startswith(b"\xef\xbb\xbf")


def test_drive_label_bidi_escaped():
    rlo = chr(0x202E)
    out = compare_export.csv_bytes(
        _result(labels=("a" + rlo + "b", "b", "c")), [_row(1, [KEYS[0]])], []
    )
    assert rlo not in out.decode("utf-8")


_TS = (
    pathlib.Path(__file__).resolve().parent.parent
    / "frontend/src/format/compareState.ts"
)


def _ts_ids(text):
    m = re.search(r"COMPARE_HIDEABLE_COLUMN_IDS[^=]*=\s*\[(.*?)\]", text, re.DOTALL)
    ids = [t.strip() for t in m.group(1).split(",") if t.strip()]
    return tuple("drives" if t == "DRIVES_GROUP_ID" else t.strip('"') for t in ids)


def test_hideable_matches_frontend():
    assert _ts_ids(_TS.read_text()) == compare_export.COMPARE_EXPORT_HIDEABLE


def test_hideable_planted_drift_is_reported():
    text = _TS.read_text().replace('"essid",', '"essid",\n  "planted",', 1)
    assert _ts_ids(text) != compare_export.COMPARE_EXPORT_HIDEABLE


def test_security_not_compared_column_holds_the_category_on_explained_rows_only():
    explained = _row(1, [KEYS[0]])
    explained["not_comparable"] = [
        {"field": "mobile", "reason": "airodump", "session_key": KEYS[0]},
        {"field": "security_class", "reason": "kismet_sae_only", "session_key": KEYS[1],
         "from_class": "wpa3_transition", "to_class": "wpa3"},
    ]
    changed = _row(2, [KEYS[0]])
    changed["security_from"], changed["security_to"] = "wpa2", "open"
    changed["security_direction"] = "downgrade"
    gone = _row(3, [KEYS[0]])
    gone["not_comparable"] = [{"field": "mobile", "reason": "airodump", "session_key": KEYS[0]}]
    header, values = _build(rows=[explained, changed, gone])
    data = list(values)
    i = header.index("security_not_compared")
    assert header[i - 1] == "security_direction"
    # WR-01: the two classes sit directly after the code, in base-to-comparison order.
    assert header[i + 1 : i + 4] == [
        "security_not_compared_from", "security_not_compared_to", "randomized",
    ]  # fmt: skip
    assert [d[i] for d in data] == ["kismet_sae_only", None, None]
    assert [d[i + 1 : i + 3] for d in data] == [
        ["wpa3_transition", "wpa3"], [None, None], [None, None],
    ]  # fmt: skip
    assert data[0][i - 3 : i] == [None, None, None]
