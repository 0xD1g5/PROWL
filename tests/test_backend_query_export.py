"""backend/query_export.py: the pure CSV layer (10.1-11, D-264, D-267, D-270).

Rows are synthetic. BSSIDs are built at runtime from fragments.
"""

import csv
import datetime
import io
import re

import codescan
import pytest

from backend import query, query_export

BOM = b"\xef\xbb\xbf"


def _bssid(tail):
    head, mid = "02:00", "5e:00:00"
    return f"{head}:{mid}:{tail}"


def _row(**over):
    row = {
        "bssid": _bssid("01"),
        "essid": "cafe",
        "hidden": False,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -60,
        "is_self": False,
        "first_seen_utc": 1_700_000_000.0,
        "last_seen_utc": 1_700_000_100.0,
        "est_lat": None,
        "est_lon": None,
        "est_method": "strongest_interp",
        "vendor": "Acme",
        "locally_admin": False,
        "err_m": 16.5,
        "err_basis": {"state": "value", "value": "interpolation", "reason": None},
        "pqc": {"bucket": "quantum_vulnerable", "bits": 128, "nist": "L1"},
        "geo": {"kind": "state", "code": "KS"},
        "session_id": 1,
        "session_key": "sess-one",
        "session_name": "One",
        "collector_kind": "airodump",
        "kismet_type": None,
        "pmf": {"state": "unknown", "value": None, "reason": "beacons_not_parsed"},
        "mobile": {"state": "na", "value": None, "reason": "airodump"},
        "span_m": {"state": "na", "value": None, "reason": "airodump"},
    }
    row.update(over)
    return row


NAMES = {"KS": "Kansas"}
ALL = tuple(c for c in query.RESULT_COLUMNS if c in query_export.EXPORT_COLUMNS)


def _parse(data):
    text = data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline="")))


TRIGGERS = [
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
]


@pytest.mark.parametrize("lead", TRIGGERS)
def test_guard_cell_prefixes_every_trigger(lead):
    assert query_export.guard_cell(lead + "SUM(A1)") == "'" + lead + "SUM(A1)"


def test_guard_cell_leaves_plain_text_alone():
    assert query_export.guard_cell("plain") == "plain"
    assert query_export.guard_cell("") == ""


def test_numbers_are_written_unguarded_and_strings_guarded():
    data = query_export.csv_bytes(
        [_row(essid="=SUM(A1)")], ["essid", "best_power", "tier"], NAMES
    )
    header, record = _parse(data)
    # plan 26-12: err_basis sits directly after err_m (D-653)
    assert header == ["ssid", "hidden", "power_dbm", "est_method", "tier", "err_m", "err_basis"]
    assert record[0] == "'=SUM(A1)"
    assert record[2] == "-60"
    assert record[5] == "16.5"


def test_bytes_have_bom_crlf_and_rfc4180_quoting():
    data = query_export.csv_bytes([_row(essid='a,"b"' + chr(10) + "c")], ["essid", "bssid"], NAMES)
    assert data.startswith(BOM)
    body = data[len(BOM) :]
    assert body.endswith(b"\r\n")
    assert body.count(b"\r\n") == 2
    assert body.split(b"\r\n")[0] == b"ssid,hidden,bssid"
    # D-359: the LF is escaped, so the row stays one physical line.
    assert b'"a,""b""' + bytes([92]) + b'x0ac"' in body
    assert _parse(data)[1][0] == 'a,"b"' + chr(92) + "x0ac"


def test_header_follows_result_columns_order():
    header = _parse(query_export.csv_bytes([], ALL, NAMES))[0]
    expected = [name for col in ALL for name, _ in query_export.EXPORT_COLUMNS[col]]
    assert header == expected
    assert header[:3] == ["ssid", "hidden", "session_key"]
    for name in header:
        assert "probe" not in name
        assert "lat" not in name
        assert "lon" not in name


def test_hidden_null_state_and_tier_cells():
    rows = [
        _row(essid="", hidden=True, vendor=None),
        _row(geo={"kind": "outside_us", "code": None}),
    ]
    header, first, second = _parse(query_export.csv_bytes(rows, ALL, NAMES))
    cell = dict(zip(header, first, strict=True))
    assert (cell["ssid"], cell["hidden"], cell["vendor"]) == ("", "true", "")
    assert (cell["state"], cell["state_label"]) == ("KS", "Kansas")
    assert (cell["est_method"], cell["tier"], cell["err_m"]) == (
        "strongest_interp",
        "interpolated",
        "16.5",
    )
    cell2 = dict(zip(header, second, strict=True))
    assert (cell2["state"], cell2["state_label"]) == ("outside_us", "outside US")
    assert cell["first_seen_utc"] == "2023-11-14T22:13:20Z"


def test_sanitise_name():
    assert query_export.sanitise_name("WEP and open") == "WEP-and-open"
    dirty = 'a"b\r\nc;d/e'
    assert query_export.sanitise_name(dirty) == "a-b-c-d-e"
    assert query_export.sanitise_name("..") == "query"
    assert query_export.sanitise_name("") == "query"
    assert query_export.sanitise_name(None) == "query"
    assert len(query_export.sanitise_name("x" * 500)) <= 64


def test_export_filename_uses_the_utc_date():
    tz = datetime.timezone(datetime.timedelta(hours=-4))
    local = datetime.datetime(2026, 10, 3, 23, 30, tzinfo=tz)
    assert query_export.export_filename("WEP and open", local) == (
        "WEP-and-open-2026-10-04.csv"
    )
    utc = datetime.datetime(2026, 10, 4, 3, 30, tzinfo=datetime.UTC)
    assert query_export.export_filename(None, utc) == "query-2026-10-04.csv"


def test_export_module_reaches_no_database():
    path = "backend/query_export.py"
    forbidden = {"sqlite3", "glob", "subprocess", "prowl_beacons"}
    assert not set(codescan.imported_modules(path)) & forbidden
    assert codescan.sql_literals(path) == []
    code = codescan.code_only(path)
    assert ".execute(" not in code
    assert not re.search(r"\bprobe", code)


BS = chr(92)


def test_cell_escapes_control_and_format_characters():
    cell = query_export._cell
    assert cell("a" + chr(0x1B) + "[31m") == "a" + BS + "x1b[31m"
    assert cell("Cafe" + chr(0x202E) + "resu") == "Cafe" + BS + "u202eresu"
    assert cell(chr(0) * 32) == (BS + "x00") * 32
    assert cell("a" + BS + "b") == "a" + BS * 2 + "b"
    assert cell(42) == "42"
    neg = -7 / 2
    assert cell(neg) == str(neg)
    assert cell(True) == "true"
    assert cell(None) == ""


def test_cell_escape_precedes_guard():
    cell = query_export._cell
    assert cell(chr(0x1B) + "=1+1") == BS + "x1b=1+1"
    assert cell(chr(0x200B) + "=1") == BS + "u200b=1"


@pytest.mark.parametrize("lead", ["|", "%", chr(0xFF1D), chr(0xFF0B), chr(0xFF0D), chr(0xFF20)])
def test_cell_guards_fullwidth_and_pipe_percent_triggers(lead):
    assert query_export._cell(lead + "1+1") == "'" + lead + "1+1"


def test_csv_bytes_one_physical_line_per_row():
    hostile = "a" + chr(10) + "b" + chr(13) + "c" + chr(0x2028) + "d"
    rows = [
        _row(essid=hostile, session_name=hostile, vendor=hostile) for _ in range(3)
    ]
    data = query_export.csv_bytes(rows, ["essid", "session", "vendor"], NAMES)
    text = data.decode("utf-8-sig")
    lines = text.split("\r\n")
    assert lines[-1] == ""
    assert len(lines) - 1 == 1 + len(rows)
    body = text.replace("\r\n", "")
    assert chr(10) not in body and chr(13) not in body
    import unicodedata

    assert not [c for c in body if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")]


def test_cell_escapes_vendor_and_labels():
    bad = "x" + chr(0x1B) + chr(0x202E)
    header, record = _parse(
        query_export.csv_bytes(
            [_row(vendor=bad, session_name=bad)], ["vendor", "session"], NAMES
        )
    )
    cells = dict(zip(header, record, strict=True))
    want = "x" + BS + "x1b" + BS + "u202e"
    assert cells["vendor"] == want
    assert cells["session_name"] == want
    labels = query_export.csv_bytes(
        [_row(geo={"kind": "state", "code": bad})], ["state"], {bad: bad}
    )
    header, record = _parse(labels)
    assert dict(zip(header, record, strict=True))["state_label"] == want


# --- plan 25-12: collector-specific columns and err_m markers (D-622, D-628) --------


def _cells(row, *columns):
    parsed = _parse(query_export.csv_bytes([row], list(columns), NAMES))
    return dict(zip(parsed[0], parsed[1], strict=True))


def _value(v):
    return {"state": "value", "value": v, "reason": None}


def test_airodump_row_markers():
    got = _cells(_row(), "collector", "kismet_type", "mobile", "span_m", "pmf")
    assert got == {
        "collector": "airodump",
        "kismet_type": "n/a",
        "mobile": "n/a",
        "span_m": "n/a",
        "pmf": "unknown",
        "pmf_label": "unknown",
    }


def test_kismet_row_values():
    row = _row(
        collector_kind="kismet",
        kismet_type="Wi-Fi AP",
        pmf=_value("capable"),
        mobile=_value(False),
        span_m=_value(412.4),
    )
    got = _cells(row, "collector", "kismet_type", "mobile", "span_m", "pmf")
    assert got["collector"] == "kismet"
    assert got["kismet_type"] == "Wi-Fi AP"
    assert got["mobile"] == "false"
    assert got["span_m"] == "412"
    assert got["pmf"] == "capable"
    assert got["pmf_label"] == "Capable, not required"


def test_kismet_row_without_a_type_or_collector_writes_unknown():
    got = _cells(_row(collector_kind="kismet"), "collector", "kismet_type")
    assert got["kismet_type"] == "unknown"
    got = _cells(_row(collector_kind=None), "collector", "kismet_type")
    assert (got["collector"], got["kismet_type"]) == ("unknown", "unknown")


@pytest.mark.parametrize(
    ("method", "err", "expected"),
    [
        ("strongest_interp", 16.5, "16.5"),
        ("strongest_interp", None, "unknown"),
        ("strongest_sighting", None, "n/a"),
        # plan 26-12: XCK-03 / D-653 supersede D-628's native n/a; no radius reads unknown
        ("native_peak", None, "unknown"),
        ("native_peak", 3.5, "3.5"),
        (None, None, "n/a"),
    ],
)
def test_err_m_is_never_blank(method, err, expected):
    assert _cells(_row(est_method=method, err_m=err), "tier")["err_m"] == expected


@pytest.mark.parametrize(
    ("method", "basis", "expected"),
    [
        ("strongest_interp", None, "interpolation"),
        ("strongest_sighting", None, "n/a"),
        (None, None, "n/a"),
        ("native_peak", _value("floor_no_route"), "floor_no_route"),
        ("native_peak", {"state": "unknown", "value": None, "reason": "not_cross_checked"}, "unknown"),
    ],
)
def test_err_basis_is_never_blank(method, basis, expected):
    row = _row(est_method=method, err_m=2.0)
    if basis is not None:
        row["err_basis"] = basis
    assert _cells(row, "tier")["err_basis"] == expected
