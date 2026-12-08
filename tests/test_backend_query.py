"""The query allowlist and strict tree validator (10.1-02; QRY-01, QRY-03).

Everything here is pure: no SQL runs. The one database read is the ref-drive fixture's
distinct security and band values, which pin the server-owned vocabularies to what the
engine really stores.

No capture identifier, MAC or coordinate appears in this file; session keys are
synthetic.
"""

import json
import pathlib
import re
import sqlite3
import urllib.parse

import codescan
import pytest

import cli
import prowl_collectors
from backend import limits, queries, query

REPO = pathlib.Path(__file__).resolve().parent.parent
QUERY_PY = REPO / "backend" / "query.py"
VOCAB_TS = REPO / "frontend" / "src" / "table" / "vocabulary.ts"
PQC_TS = REPO / "frontend" / "src" / "table" / "pqcVocabulary.ts"

EXPECTED_FIELDS = (
    "ssid",
    "bssid",
    "vendor",
    "channel",
    "power",
    "band",
    "security",
    "pqc",
    "state",
    "tier",
    "hidden",
    "self",
    "randomized",
    "session",
    "first_seen",
    "last_seen",
    "collector",
    "kismet_type",
    "pmf",
    "mobile",
)


# --- the allowlist ----------------------------------------------------------------


def test_fields_keys_and_order():
    assert tuple(query.FIELDS) == EXPECTED_FIELDS


def test_each_field_ops_equal_its_type_ops():
    for key, spec in query.FIELDS.items():
        assert spec.key == key
        assert spec.ops == query.TYPE_OPS[spec.type], key


def test_field_types():
    types = {k: s.type for k, s in query.FIELDS.items()}
    assert {k for k, t in types.items() if t == "text"} == {"ssid", "bssid", "vendor"}
    assert {k for k, t in types.items() if t == "number"} == {"channel", "power"}
    assert {k for k, t in types.items() if t == "boolean"} == {
        "hidden",
        "self",
        "randomized",
        "mobile",
    }
    assert {k for k, t in types.items() if t == "time"} == {"first_seen", "last_seen"}
    assert {k for k, t in types.items() if t == "enum"} == {
        "band",
        "security",
        "pqc",
        "state",
        "tier",
        "session",
        "collector",
        "kismet_type",
        "pmf",
    }


def test_state_vocabulary_is_codes_then_kinds():
    vocab = query.state_vocabulary()
    assert vocab[-3:] == ("uncertain", "outside_us", "unknown")
    codes = vocab[:-3]
    assert list(codes) == sorted(codes)
    assert "KS" in codes and len(codes) >= 50


# --- labels pinned to the frontend --------------------------------------------------


def _ts_map(path, name):
    src = path.read_text(encoding="utf-8")
    start = src.index(f"export const {name}")
    body = src[src.index("{", src.index("=", start)) : src.index("};", start)]
    return dict(re.findall(r'"?([\w.]+)"?:\s*"([^"]*)"', body))


def _ts_map_entries(path, name):
    src = path.read_text(encoding="utf-8")
    marker = f"export const {name}"
    assert src.count(marker) == 1
    start = src.index(marker)
    body = src[src.index("new Map([", start) : src.index("]);", start)]
    return dict(re.findall(r'\[\s*"([^"]*)"\s*,\s*"([^"]*)"\s*\]', body))


def test_tier_label_equals_the_typescript():
    ts = _ts_map_entries(REPO / "frontend" / "src" / "format" / "query.ts", "TIER_LABEL")
    assert query.TIER_LABEL == ts


def test_collector_label_equals_the_typescript():
    ts = _ts_map_entries(REPO / "frontend" / "src" / "format" / "query.ts", "COLLECTOR_LABEL")
    assert query.COLLECTOR_LABEL == ts
    assert query.COLLECTORS == tuple(prowl_collectors.COLLECTOR_KINDS)


def _kismet_ap_types_match_engine(candidate):
    from engine import kismet

    return tuple(candidate) == tuple(
        k for k, dest in kismet.KISMET_TYPE_MAP.items() if dest == "ap"
    )


def test_kismet_ap_types_equal_the_engine_ap_destinations():
    assert _kismet_ap_types_match_engine(query.KISMET_AP_TYPES)
    assert not _kismet_ap_types_match_engine(
        tuple(t for t in query.KISMET_AP_TYPES if t != "Wi-Fi WDS")
    )


def test_native_tier_helpers():
    from backend import report_export

    # plan 26-12: XCK-03 / D-653 supersede D-571's bare native text; the radius is ceiled.
    row = {"est_method": "native_peak", "err_m": 30.0, "err_basis": {"state": "value", "value": "tested"}}
    assert report_export._tier_text(row) == chr(0x25C6) + " native " + chr(0xB1) + "30m"
    assert query.TIER_OF_METHOD.get("future_method", query.TIER_NO_METHOD) == "not_located"


def test_native_tier_vocabulary():
    assert query.TIERS == ("measured", "interpolated", "native", "not_located")
    assert query.TIER_OF_METHOD["native_peak"] == "native"
    assert query.TIER_LABEL["native"] == "native"


def test_security_label_equals_the_typescript():
    assert query.SECURITY_LABEL == _ts_map(VOCAB_TS, "SECURITY_LABEL")


def test_band_label_equals_the_typescript():
    assert query.BAND_LABEL == _ts_map(VOCAB_TS, "BAND_LABEL")


def test_pqc_label_equals_the_typescript():
    assert query.PQC_LABEL == _ts_map(PQC_TS, "PQC_LABEL")


def test_security_and_band_lists_equal_the_typescript():
    src = VOCAB_TS.read_text(encoding="utf-8")

    def tuple_of(name):
        block = src[src.index(f"export const {name}") :]
        block = block[: block.index("]")]
        return tuple(re.findall(r'"([^"]+)"', block))

    assert tuple_of("SECURITY_CLASSES") == query.SECURITY_CLASSES
    assert tuple_of("BANDS") == query.BANDS


# --- result columns and sort keys -----------------------------------------------------


def test_sort_keys_are_networks_page_keys_except_session_and_tier_is_unsortable():
    allowed = set(queries.SORTABLE_COLUMNS) | set(queries.DERIVED_SORT_KEYS)
    # session and span_m are query-only keys (span_m: Phase 25, D-619; /networks has no Span).
    assert set(query.QUERY_SORT_KEYS) - {"session", "span_m"} <= allowed
    assert "session" in query.QUERY_SORT_KEYS and "span_m" in query.QUERY_SORT_KEYS
    assert "span_m" not in allowed
    assert "tier" not in query.QUERY_SORT_KEYS
    assert query.QUERY_DEFAULT_SORT in query.QUERY_SORT_KEYS
    assert query.QUERY_DEFAULT_DIR in queries.SORT_DIRECTIONS


def test_result_columns_and_hideable():
    assert query.ROW_HEADER_COLUMN == "essid"
    assert query.RESULT_COLUMNS[0] == "essid"
    assert "essid" not in query.HIDEABLE_RESULT_COLUMNS
    assert len(query.HIDEABLE_RESULT_COLUMNS) == len(query.RESULT_COLUMNS) - 1
    assert len(set(query.RESULT_COLUMNS)) == len(query.RESULT_COLUMNS)


# --- the URL budget (RESEARCH Pattern 5, Pitfall 6) -------------------------------------


def test_url_budget_for_the_worst_case_accepted_query():
    assert limits.MAX_QUERY_BYTES == 4096
    assert limits.MAX_GROUPS == 8 and limits.MAX_CONDITIONS == 32
    pad = "€"  # three UTF-8 bytes, nine characters once percent-encoded

    def build(n):
        groups = [
            {
                "match": "all",
                "conditions": [
                    {
                        "field": "ssid",
                        "op": "contains",
                        "value": pad * n if (g, c) == (0, 0) else "x",
                    }
                    for c in range(4)
                ],
            }
            for g in range(8)
        ]
        tree = {"v": 1, "match": "all", "groups": groups}
        return json.dumps(
            tree, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )

    n = 1
    while len(build(n + 1).encode("utf-8")) <= limits.MAX_QUERY_BYTES:
        n += 1
    q = build(n)
    # pad to exactly the cap with single-byte characters in the last short value
    q = q.replace(
        '"value":"x"',
        '"value":"' + "x" * (limits.MAX_QUERY_BYTES - len(q.encode("utf-8")) + 1) + '"',
        1,
    )
    assert len(q.encode("utf-8")) == limits.MAX_QUERY_BYTES
    encoded = urllib.parse.quote(q, safe="")
    request_line = (
        "/app/query?q="
        + encoded
        + "&sort=best_power&dir=desc&page=1&size=200&hide="
        + ",".join(query.HIDEABLE_RESULT_COLUMNS)
    )
    assert len(request_line) < 16384 - 2048
    # and the general bound: no byte costs more than three characters
    assert len(encoded) <= 3 * limits.MAX_QUERY_BYTES


# --- codescan.sql_literals -----------------------------------------------------------------


def test_sql_literals_reads_sql_and_skips_prose(tmp_path):
    src = (
        '"""SELECT probe FROM nowhere"""\n'
        "\n"
        "\n"
        "def f():\n"
        '    """DELETE FROM ap"""\n'
        "    # INSERT INTO ap\n"
        '    msg = "probes are not network fields"\n'
        '    return msg, "SELECT bssid FROM probe"\n'
    )
    planted = tmp_path / "planted.py"
    planted.write_text(src, encoding="utf-8")
    assert codescan.sql_literals(planted) == [(8, "SELECT bssid FROM probe")]


# --- the forbidden-source test ---------------------------------------------------------------

_FORBIDDEN = re.compile(r"\b(glob|subprocess|prowl_beacons|airodump_gps_lag_s)\b")
_FORBIDDEN_SQL = re.compile(r"\b(probe|airodump_gps_lag_s)\b", re.IGNORECASE)


def test_query_module_reaches_no_forbidden_source():
    mods = codescan.imported_modules(QUERY_PY)
    assert not mods & {"prowl_beacons", "glob", "subprocess"}
    assert _FORBIDDEN.search(codescan.code_only(QUERY_PY)) is None
    for lineno, text in codescan.sql_literals(QUERY_PY):
        assert _FORBIDDEN_SQL.search(text) is None, lineno


# --- the validator ---------------------------------------------------------------------------

SESSIONS = frozenset({"k-a", "k-b"})
TOKEN = "zq9x-offender"


def _tree(*conds, match="all", gmatch="all"):
    return {
        "v": 1,
        "match": match,
        "groups": [{"match": gmatch, "conditions": list(conds)}],
    }


def _raw(tree):
    return json.dumps(tree)


def _c(field="ssid", op="is", **kw):
    cond = {"field": field, "op": op}
    cond.update(kw)
    return cond


def _one(cond):
    return _raw(_tree(cond))


def _mutate(fn):
    tree = _tree(_c(value="x"))
    fn(tree)
    return _raw(tree)


def _many(groups, per):
    return _raw(
        {
            "v": 1,
            "match": "all",
            "groups": [
                {"match": "all", "conditions": [_c(value="x") for _ in range(per)]}
                for _ in range(groups)
            ],
        }
    )


COND = "groups[0].conditions[0]"
VALUE = COND + ".value"

REFUSALS = [
    # q-level
    ("", "q"),
    ("x" * (limits.MAX_QUERY_BYTES + 1), "q"),
    ("not json", "q"),
    ('{"v":1,"match":"all","groups":[' * 600, "q"),
    ('{"v":NaN,"match":"all","groups":[]}', "q"),
    (
        '{"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"channel","op":"eq","value":Infinity}]}]}',
        "q",
    ),
    ('{"v":1,"v":1,"match":"all","groups":[]}', "q"),
    (
        (
            '{"v":1,"match":"all","groups":[{"match":"all","conditions":'
            '[{"field":"ssid","op":"is","value":"a","value":"b"}]}]}'
        ),
        "q",
    ),
    ("[1]", "q"),
    ('"text"', "q"),
    (_mutate(lambda t: t.update(extra=1)), "q"),
    # v
    (_mutate(lambda t: t.pop("v")), "v"),
    (_mutate(lambda t: t.update(v=True)), "v"),
    (_mutate(lambda t: t.update(v=1.0)), "v"),
    (_mutate(lambda t: t.update(v="1")), "v"),
    (_mutate(lambda t: t.update(v=2)), "v"),
    # match
    (_mutate(lambda t: t.update(match="some")), "match"),
    (_mutate(lambda t: t.pop("match")), "match"),
    # groups
    (_mutate(lambda t: t.update(groups="no")), "groups"),
    (_mutate(lambda t: t.update(groups=[])), "groups"),
    (_many(9, 1), "groups"),
    (_many(4, 9), "groups"),
    (_mutate(lambda t: t["groups"].append(5)), "groups[1]"),
    (_mutate(lambda t: t["groups"][0].update(extra=1)), "groups[0]"),
    (_mutate(lambda t: t["groups"][0].update(match="some")), "groups[0].match"),
    (_mutate(lambda t: t["groups"][0].update(conditions=[])), "groups[0].conditions"),
    (_mutate(lambda t: t["groups"][0].update(conditions="no")), "groups[0].conditions"),
    # condition
    (_mutate(lambda t: t["groups"][0]["conditions"][0].update(extra=1)), COND),
    (
        _mutate(lambda t: t["groups"][0]["conditions"].append("no")),
        "groups[0].conditions[1]",
    ),
    (_one(_c(field=TOKEN, value="x")), COND + ".field"),
    (_one({"op": "is", "value": "x"}), COND + ".field"),
    (_one(_c(field=["ssid"], value="x")), COND + ".field"),
    (_one(_c(op=TOKEN, value="x")), COND + ".op"),
    (_one(_c("channel", "contains", value="1")), COND + ".op"),
    (_one(_c("hidden", "is", value=True)), COND + ".op"),
    (_one(_c("first_seen", "eq", value="2025-09-16T19:42:00Z")), COND + ".op"),
    (_one(_c("ssid", "eq", value="x")), COND + ".op"),
    # value presence
    (_one(_c("ssid", "is_empty", value="x")), VALUE),
    (_one(_c("hidden", "is_true", value=True)), VALUE),
    (_one(_c("channel", "no_reading", value=1)), VALUE),
    (_one(_c("ssid", "is")), VALUE),
    (_one(_c("channel", "between")), VALUE),
    # text
    (_one(_c("ssid", "is", value=5)), VALUE),
    (_one(_c("ssid", "is", value=["a"])), VALUE),
    (_one(_c("ssid", "is", value="")), VALUE),
    (_one(_c("ssid", "is_not", value="")), VALUE),
    (_one(_c("ssid", "contains", value="")), VALUE),
    (_one(_c("ssid", "starts_with", value="")), VALUE),
    (_one(_c("ssid", "contains", value="x" * (limits.MAX_VALUE_CHARS + 1))), VALUE),
    (_one(_c("ssid", "contains", value=b"\\ud800".decode("unicode_escape"))), VALUE),
    # number
    (_one(_c("channel", "eq", value="6")), VALUE),
    (_one(_c("channel", "eq", value=True)), VALUE),
    (_one(_c("channel", "eq", value=6.0)), VALUE),
    (_one(_c("channel", "eq", value=None)), VALUE),
    (_one(_c("power", "lt", value=[1])), VALUE),
    (_one(_c("channel", "between", value=[9, 1])), VALUE),
    (_one(_c("channel", "between", value=[1])), VALUE),
    (_one(_c("channel", "between", value=[1, 2, 3])), VALUE),
    (_one(_c("channel", "between", value=5)), VALUE),
    (_one(_c("channel", "between", value=[1, 2.5])), VALUE),
    (_one(_c("channel", "between", value=[True, 2])), VALUE),
    # enum
    (_one(_c("band", "is", value=TOKEN)), VALUE),
    (_one(_c("security", "is_not", value=5)), VALUE),
    (_one(_c("pqc", "is", value=["pqc_safe"])), VALUE),
    (_one(_c("tier", "is", value="located")), VALUE),
    (_one(_c("state", "is", value=TOKEN)), VALUE),
    (_one(_c("band", "any_of", value=[])), VALUE),
    (_one(_c("band", "any_of", value="5")), VALUE),
    (_one(_c("band", "any_of", value=["5", "5"])), VALUE),
    (_one(_c("band", "any_of", value=["5", TOKEN])), VALUE),
    (_one(_c("band", "any_of", value=[["5"]])), VALUE),
    # time (D-266)
    (_one(_c("first_seen", "before", value="2025-09-16T19:42:00")), VALUE),
    (_one(_c("first_seen", "after", value="2025-09-16")), VALUE),
    (_one(_c("last_seen", "after", value="2025-09-16 19:42:00Z")), VALUE),
    (_one(_c("last_seen", "after", value=TOKEN)), VALUE),
    (_one(_c("last_seen", "after", value=1758051720)), VALUE),
    (
        _one(
            _c(
                "last_seen",
                "between",
                value=["2025-09-16T20:00:00Z", "2025-09-16T19:00:00Z"],
            )
        ),
        VALUE,
    ),
    (
        _one(
            _c(
                "last_seen",
                "between",
                value=["2025-09-16T19:00:00Z", "2025-09-16T20:00:00"],
            )
        ),
        VALUE,
    ),
    # session (D-272)
    (_one(_c("session", "is", value="k-zzz")), VALUE),
    (_one(_c("session", "is", value=1)), VALUE),
    (_one(_c("session", "any_of", value=["k-a", "k-zzz"])), VALUE),
]


@pytest.mark.parametrize(("raw", "operand"), REFUSALS)
def test_refusal_names_the_operand_and_never_the_value(raw, operand):
    with pytest.raises(query.QueryRefusal) as caught:
        query.validate(raw, session_keys=SESSIONS)
    exc = caught.value
    assert exc.operand == operand
    assert TOKEN not in str(exc)
    assert TOKEN not in repr(exc.accepted)
    assert not isinstance(exc, cli.CliError)


def test_refusal_table_is_large_enough():
    assert len(REFUSALS) >= 30


def test_oversize_q_is_refused_before_parsing():
    # one byte over the cap, and not JSON: the size check must win
    raw = "{" * (limits.MAX_QUERY_BYTES + 1)
    with pytest.raises(query.QueryRefusal) as caught:
        query.validate(raw, session_keys=SESSIONS)
    assert caught.value.operand == "q"
    assert "long" in str(caught.value)


def test_exactly_the_group_and_condition_caps_are_accepted():
    ok = query.validate(_many(8, 4), session_keys=SESSIONS)
    assert ok.fields_used == {"ssid"}
    with pytest.raises(query.QueryRefusal) as caught:
        query.validate(_many(8, 5), session_keys=SESSIONS)
    assert caught.value.operand == "groups"


def test_valid_tree_is_canonical_and_reports_fields_used():
    tree = {
        "v": 1,
        "match": "any",
        "groups": [
            {
                "match": "all",
                "conditions": [
                    {"op": "contains", "field": "ssid", "value": "café"},
                    {"field": "channel", "op": "between", "value": [1, 11]},
                    {"field": "hidden", "op": "is_true"},
                ],
            },
            {
                "match": "any",
                "conditions": [
                    {"field": "band", "op": "any_of", "value": ["5", "unknown"]},
                    {"field": "session", "op": "is", "value": "k-a"},
                    {"field": "state", "op": "is", "value": "outside_us"},
                    {"field": "state", "op": "is", "value": "KS"},
                ],
            },
        ],
    }
    got = query.validate(_raw(tree), session_keys=SESSIONS)
    assert got.canonical == json.dumps(
        tree, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    assert got.tree == tree
    assert got.fields_used == {"ssid", "channel", "hidden", "band", "session", "state"}
    assert "\\u" not in got.canonical
    # the canonical form is itself valid and a fixed point
    again = query.validate(got.canonical, session_keys=SESSIONS)
    assert again.canonical == got.canonical


def test_whitespace_and_key_order_do_not_change_the_canonical_form():
    a = '{"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"ssid","op":"is","value":"x"}]}]}'
    b = (
        '{ "groups": [ { "conditions": [ { "value": "x", "op": "is", "field": "ssid" } ],'
        ' "match": "all" } ], "match": "all", "v": 1 }'
    )
    assert (
        query.validate(a, session_keys=SESSIONS).canonical
        == query.validate(b, session_keys=SESSIONS).canonical
    )


def test_time_values_are_parsed_once_with_their_offset():
    z = query.validate(
        _one(_c("first_seen", "after", value="2025-09-16T19:42:00Z")),
        session_keys=SESSIONS,
    )
    off = query.validate(
        _one(_c("first_seen", "after", value="2025-09-16T15:42:00-04:00")),
        session_keys=SESSIONS,
    )
    assert z.times == {(0, 0): off.times[(0, 0)]}
    rng = query.validate(
        _one(
            _c(
                "last_seen",
                "between",
                value=["2025-09-16T19:00:00Z", "2025-09-16T20:00:00Z"],
            )
        ),
        session_keys=SESSIONS,
    )
    lo, hi = rng.times[(0, 0)]
    assert hi - lo == 3600


def test_every_enum_vocabulary_member_is_accepted():
    for key in ("band", "security", "pqc", "tier"):
        for member in query.FIELDS[key].vocabulary:
            query.validate(_one(_c(key, "is", value=member)), session_keys=SESSIONS)
    for member in query.state_vocabulary():
        query.validate(_one(_c("state", "is", value=member)), session_keys=SESSIONS)


def test_a_session_value_must_be_a_live_session_key():
    ok = query.validate(_one(_c("session", "is", value="k-a")), session_keys=SESSIONS)
    assert ok.fields_used == {"session"}
    with pytest.raises(query.QueryRefusal) as caught:
        query.validate(_one(_c("session", "is", value="k-a")), session_keys=frozenset())
    assert caught.value.operand == VALUE
    assert caught.value.accepted is None


# --- the saved-query view ---------------------------------------------------------------------


def test_view_with_nothing_hidden_is_a_real_value():
    got = query.validate_view({"hide": [], "sort": "best_power", "dir": "desc"})
    assert got == {"hide": [], "sort": "best_power", "dir": "desc"}


def test_view_hide_is_returned_in_result_column_order():
    got = query.validate_view(
        {"hide": ["vendor", "bssid"], "sort": "essid", "dir": "asc"}
    )
    assert got["hide"] == ["bssid", "vendor"]


@pytest.mark.parametrize(
    ("view", "operand"),
    [
        ({"sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": "", "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": "bssid,vendor", "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": ["bssid", "bssid"], "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": ["essid"], "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": [TOKEN], "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": [["bssid"]], "sort": "essid", "dir": "asc"}, "view.hide"),
        ({"hide": [], "sort": TOKEN, "dir": "asc"}, "view.sort"),
        ({"hide": [], "sort": "tier", "dir": "asc"}, "view.sort"),
        ({"hide": [], "dir": "asc"}, "view.sort"),
        ({"hide": [], "sort": "essid", "dir": TOKEN}, "view.dir"),
        ({"hide": [], "sort": "essid"}, "view.dir"),
        ({"hide": [], "sort": "essid", "dir": "asc", "extra": 1}, "view"),
        ([], "view"),
        (None, "view"),
    ],
)
def test_view_refusals(view, operand):
    with pytest.raises(query.QueryRefusal) as caught:
        query.validate_view(view)
    assert caught.value.operand == operand
    assert TOKEN not in str(caught.value)
    assert TOKEN not in repr(caught.value.accepted)


def test_query_refusal_is_not_a_cli_error():
    assert not issubclass(query.QueryRefusal, cli.CliError)
    assert "cli" not in codescan.imported_modules(QUERY_PY)


# --- the pure evaluator (10.1-05 task 1) ------------------------------------------------


def _bssid(i):
    return ":".join(["02", "00", "00", "00", "00", f"{i:02x}"])


_BASE_ROW = {
    "a.session_id": 1,
    "a.bssid": _bssid(1),
    "s.session_key": "k-a",
    "a.essid": "Home",
    "a.hidden": 0,
    "a.channel": 6,
    "a.band": "2.4",
    "a.security_class": "wpa2",
    "a.best_power": -50,
    "a.is_self": 0,
    "a.first_seen_utc": 1000.0,
    "a.last_seen_utc": 2000.0,
    "a.est_lat": None,
    "a.est_lon": None,
    "a.est_method": None,
    "p.manufacturer": "Acme",
    "p.locally_admin": 0,
    "a.privacy_raw": None,
    "a.cipher_raw": None,
    "a.auth_raw": None,
}


def _row(**overrides):
    """A 20-tuple keyed by column name; overrides use ``a_essid`` style for ``a.essid``."""
    values = dict(_BASE_ROW)
    for key, val in overrides.items():
        values[key.replace("_", ".", 1)] = val
    return tuple(values[c] for c in query.ROW_COLUMNS)


def _pred(cond, *, bucket="unknown", geo="unknown", sessions=SESSIONS):
    validated = query.validate(_one(cond), session_keys=sessions)
    return query.compile_predicate(
        validated, pqc_bucket=lambda row: bucket, geo_value=lambda row: geo
    )


def test_row_columns_are_twenty_and_indexed():
    assert len(query.ROW_COLUMNS) == 20
    assert query.ROW_INDEX["a.best_power"] == query.ROW_COLUMNS.index("a.best_power")


def test_text_is_casefolded_and_null_is_empty():
    assert _pred(_c("ssid", "is", value="HOME"))(_row())
    assert not _pred(_c("ssid", "is", value="x"))(_row(a_essid=None))
    assert _pred(_c("ssid", "is_not", value="x"))(_row(a_essid=None))
    assert _pred(_c("ssid", "is_empty"))(_row(a_essid=None))
    assert _pred(_c("ssid", "is_empty"))(_row(a_essid=""))
    assert _pred(_c("ssid", "is_not_empty"))(_row())
    assert _pred(_c("vendor", "contains", value="CM"))(_row())
    assert _pred(_c("vendor", "starts_with", value="ac"))(_row())
    assert not _pred(_c("vendor", "starts_with", value="cm"))(_row())
    assert not _pred(_c("vendor", "contains", value="x"))(_row(p_manufacturer=None))
    assert _pred(_c("bssid", "starts_with", value="02:00"))(_row())


def test_wildcards_in_a_needle_are_literal():
    under = _pred(_c("ssid", "contains", value="_"))
    assert under(_row(a_essid="a_b"))
    assert not under(_row(a_essid="ab"))
    pct = _pred(_c("ssid", "contains", value="%"))
    assert pct(_row(a_essid="5%"))
    assert not pct(_row(a_essid="5"))


def test_non_ascii_case_folds():
    pred = _pred(_c("ssid", "contains", value="café"))
    assert pred(_row(a_essid="CAFÉ"))
    assert pred(_row(a_essid="café"))
    assert not pred(_row(a_essid="Cafeteria"))
    assert _pred(_c("ssid", "is", value="STRASSE"))(_row(a_essid="straße"))


def test_power_minus_one_and_null_are_no_reading():
    gt = _pred(_c("power", "gt", value=-60))
    assert gt(_row(a_best_power=-50))
    assert not gt(_row(a_best_power=-1))
    assert not gt(_row(a_best_power=None))
    for op in ("eq", "ne", "lt", "le", "ge"):
        assert not _pred(_c("power", op, value=0))(_row(a_best_power=-1)), op
    assert not _pred(_c("power", "between", value=[-100, 0]))(_row(a_best_power=-1))
    none = _pred(_c("power", "no_reading"))
    assert none(_row(a_best_power=-1))
    assert none(_row(a_best_power=None))
    assert not none(_row(a_best_power=-90))


def test_channel_null_is_no_reading_and_between_is_inclusive():
    assert _pred(_c("channel", "no_reading"))(_row(a_channel=None))
    assert not _pred(_c("channel", "eq", value=6))(_row(a_channel=None))
    between = _pred(_c("channel", "between", value=[1, 6]))
    assert between(_row(a_channel=1))
    assert between(_row(a_channel=6))
    assert not between(_row(a_channel=7))


def test_times_are_strict_before_and_after_and_inclusive_between():
    stamp = "2025-09-16T19:00:00Z"
    epoch = query.validate(
        _one(_c("first_seen", "after", value=stamp)), session_keys=SESSIONS
    ).times[(0, 0)]
    before = _pred(_c("first_seen", "before", value=stamp))
    after = _pred(_c("first_seen", "after", value=stamp))
    assert before(_row(a_first_seen_utc=epoch - 1))
    assert not before(_row(a_first_seen_utc=epoch))
    assert after(_row(a_first_seen_utc=epoch + 1))
    assert not after(_row(a_first_seen_utc=epoch))
    assert not before(_row(a_first_seen_utc=None))
    assert not after(_row(a_first_seen_utc=None))
    rng = _pred(_c("last_seen", "between", value=[stamp, "2025-09-16T20:00:00Z"]))
    assert rng(_row(a_last_seen_utc=epoch))
    assert rng(_row(a_last_seen_utc=epoch + 3600))
    assert not rng(_row(a_last_seen_utc=epoch + 3601))
    assert not rng(_row(a_last_seen_utc=None))


def test_enum_exact_key_and_unknown_is_a_value():
    assert _pred(_c("band", "is_not", value="5"))(_row(a_band="unknown"))
    assert _pred(_c("band", "is", value="unknown"))(_row(a_band="unknown"))
    assert _pred(_c("security", "any_of", value=["wep", "open"]))(
        _row(a_security_class="open")
    )
    assert not _pred(_c("security", "any_of", value=["wep", "open"]))(_row())
    assert _pred(_c("session", "is", value="k-a"))(_row())
    assert not _pred(_c("session", "is", value="k-b"))(_row())


def test_tier_follows_the_estimate_method():
    measured = _pred(_c("tier", "is", value="measured"))
    interp = _pred(_c("tier", "is", value="interpolated"))
    none = _pred(_c("tier", "is", value="not_located"))
    assert measured(_row(a_est_method="strongest_sighting"))
    assert interp(_row(a_est_method="strongest_interp"))
    assert none(_row())


def test_pqc_uses_the_injected_bucket():
    pred = _pred(_c("pqc", "is", value="broken_today"), bucket="broken_today")
    assert pred(_row())
    assert not _pred(_c("pqc", "is", value="broken_today"), bucket="pqc_safe")(_row())


def test_state_is_the_code_never_an_uncertain_listing_it():
    is_ks = lambda geo: _pred(_c("state", "is", value="KS"), geo=geo)(_row())
    assert is_ks("KS")
    assert not is_ks("uncertain")
    assert not is_ks("NH")
    not_ks = lambda geo: _pred(_c("state", "is_not", value="KS"), geo=geo)(_row())
    assert not_ks("NH")
    assert not_ks("uncertain")
    assert not_ks("outside_us")
    assert not not_ks("KS")
    assert not not_ks("unknown")
    assert not not_ks(query.GEO_VALUE_AMBIGUOUS)
    assert _pred(_c("state", "is", value="unknown"), geo="unknown")(_row())
    anyof = _pred(_c("state", "any_of", value=["KS", "unknown"]), geo="unknown")
    assert anyof(_row())
    assert not _pred(
        _c("state", "any_of", value=["KS", "unknown"]), geo=query.GEO_VALUE_AMBIGUOUS
    )(_row())


def test_booleans():
    assert _pred(_c("hidden", "is_true"))(_row(a_hidden=1))
    assert _pred(_c("hidden", "is_false"))(_row(a_hidden=0))
    assert _pred(_c("self", "is_true"))(_row(a_is_self=1))
    assert _pred(_c("randomized", "is_true"))(_row(p_locally_admin=1))
    assert not _pred(_c("randomized", "is_true"))(_row())


def test_groups_short_circuit_and_cost_order():
    calls = []

    def bucket(row):
        calls.append("pqc")
        return "broken_today"

    tree = _tree(_c("pqc", "is", value="broken_today"), _c("band", "is", value="5"))
    validated = query.validate(_raw(tree), session_keys=SESSIONS)
    pred = query.compile_predicate(
        validated, pqc_bucket=bucket, geo_value=lambda row: "unknown"
    )
    assert not pred(_row(a_band="2.4"))
    assert calls == []  # the cheap band test failed first; the classifier never ran
    assert pred(_row(a_band="5"))
    assert calls == ["pqc"]
    anyt = _tree(
        _c("band", "is", value="2.4"),
        _c("pqc", "is", value="pqc_safe"),
        match="all",
        gmatch="any",
    )
    pred = query.compile_predicate(
        query.validate(_raw(anyt), session_keys=SESSIONS),
        pqc_bucket=bucket,
        geo_value=lambda row: "unknown",
    )
    calls.clear()
    assert pred(_row(a_band="2.4"))
    assert calls == []


def test_top_level_any_over_groups():
    tree = {
        "v": 1,
        "match": "any",
        "groups": [
            {"match": "all", "conditions": [_c("band", "is", value="5")]},
            {"match": "all", "conditions": [_c("hidden", "is_true")]},
        ],
    }
    pred = query.compile_predicate(
        query.validate(_raw(tree), session_keys=SESSIONS),
        pqc_bucket=lambda r: "unknown",
        geo_value=lambda r: "unknown",
    )
    assert pred(_row(a_hidden=1))
    assert pred(_row(a_band="5"))
    assert not pred(_row())


# --- run_query and the ref-drive pins (10.1-05 task 2) -------------------------------------
#
# The ref-drive figures below were MEASURED by research. They are a regression gate: never
# fix a red one by editing the expected value; if a figure does not reproduce, stop and
# diagnose.


def _run(db, *conds, sort="best_power", direction="desc", limit=50, offset=0, **kw):
    tree = _tree(*conds, **kw)
    return query.run_query(db, _raw(tree), sort, direction, limit, offset)


def test_cased_ssid_matches_both_cases(tmp_path):
    from conftest import build_cased_ssid_db

    db = build_cased_ssid_db(tmp_path)
    r = _run(db, _c("ssid", "contains", value="café"))
    assert sorted(x["essid"] for x in r["rows"]) == ["CAFÉ", "café"]
    assert r["total"] == 2


def test_a_database_without_a_session_table_is_empty(tmp_path):
    db = tmp_path / "empty.db"
    sqlite3.connect(db).close()
    r = query.run_query(db, _one(_c("band", "is", value="5")))
    assert (r["rows"], r["total"], r["scope_total"]) == ([], 0, 0)
    with pytest.raises(query.QueryRefusal):
        query.run_query(db, _one(_c("session", "is", value="k-a")))


def test_the_literals_are_in_step_with_row_columns():
    sql = [s for _, s in codescan.sql_literals(QUERY_PY) if "prowl_match(:q," in s]
    assert len(sql) == 3  # (17-06: count + engine page + labelled page)
    for text in sql:
        assert ", ".join(query.ROW_COLUMNS) in " ".join(text.split())


# --- 10.1-08: multi-session dispatch, total order, D-268, D-269, authorizer ---------

import itertools
import shutil

from conftest import (
    bssids_with_differing_interp_radius,
    build_degenerate_estimate_db,
)

ALL_TIERS = _c("tier", "any_of", value=["measured", "interpolated", "native", "not_located"])


def _walk(db, raw_q, sort, direction):
    """Every row of one query under one ordering, paged at the maximum page size."""
    rows, offset = [], 0
    while True:
        page = query.run_query(
            db, raw_q, sort, direction, queries.MAX_PAGE_SIZE, offset
        )
        rows.extend(page["rows"])
        offset += queries.MAX_PAGE_SIZE
        if offset >= page["total"]:
            return rows, page["total"]


def _sessions(db):
    with sqlite3.connect(db) as con:
        return con.execute("SELECT id, session_key FROM session ORDER BY id").fetchall()


def test_multi_session_scope_and_pins(shared_bssid_two_session_db):
    db = shared_bssid_two_session_db
    (s1, k1), _ = _sessions(db)
    wep_open = _c("security", "any_of", value=["wep", "open"])
    r = _run(db, wep_open, limit=1)
    assert (r["total"], r["scope_total"]) == (780, 5206)
    # AMENDED BY PHASE 13 (D-340): two-session served count, predicate applied to both sessions
    # RE-PINNED by 30-16 (D-783): the invented large pair's figures
    r1 = _run(db, wep_open, _c("session", "is", value=k1), limit=200)
    assert r1["total"] == 390  # D-340 served count (the invented pseudo-AP is not open)
    assert {x["session_id"] for x in r1["rows"]} == {s1}
    for row in r1["rows"]:
        assert row["session_key"] == k1


def test_multi_session_pqc_dispatch_is_per_session(
    shared_bssid_two_session_db, tmp_path
):
    (s1, _), (s2, _) = _sessions(shared_bssid_two_session_db)
    db = tmp_path / "copy.db"
    shutil.copyfile(shared_bssid_two_session_db, db)
    # Test-side write to the COPY: make one BSSID open in session 2 only.
    con = sqlite3.connect(db)
    try:
        bssid = con.execute(
            "SELECT bssid FROM ap_session WHERE session_id = ? AND security_class"
            " NOT IN ('open', 'wep') AND privacy_raw LIKE '%WPA2%'"
            " AND bssid IN (SELECT bssid FROM beacon_ie WHERE session_id = ?) LIMIT 1",
            (s2, s1),
        ).fetchone()[0]
        con.execute(
            "UPDATE ap_session SET privacy_raw = 'OPN', cipher_raw = '', auth_raw = ''"
            " WHERE session_id = ? AND bssid = ?",
            (s2, bssid),
        )
        # The beacon IE decides where a session holds one (D-151), so drop session 2's.
        con.execute(
            "DELETE FROM beacon_ie WHERE session_id = ? AND bssid = ?", (s2, bssid)
        )
        con.commit()
    finally:
        con.close()
    buckets = {}
    for sid in (s1, s2):
        page = queries.networks_page(db, sid, q=bssid, limit=5)
        buckets[sid] = next(p for p in page["rows"] if p["bssid"] == bssid)
    assert buckets[s1]["pqc"]["bucket"] != buckets[s2]["pqc"]["bucket"]  # anti-vacuity
    for sid, other in ((s1, s2), (s2, s1)):
        want = buckets[sid]["pqc"]["bucket"]
        r = _run(db, _c("pqc", "is", value=want), _c("bssid", "is", value=bssid))
        got = {(x["session_id"], x["pqc"]["bucket"]) for x in r["rows"]}
        assert (sid, want) in got
        assert (other, want) not in got
        for x in r["rows"]:
            assert x["pqc"] == buckets[x["session_id"]]["pqc"]


def test_multi_session_geo_and_err_match_networks_page(perturbed_two_session_db):
    db = perturbed_two_session_db
    differing = bssids_with_differing_interp_radius(db)
    assert differing  # anti-vacuity
    sessions = [s for s, _ in _sessions(db)]
    for bssid in sorted(differing)[:15]:
        r = _run(db, _c("bssid", "is", value=bssid))
        assert {x["session_id"] for x in r["rows"]} == set(sessions)
        radii = set()
        for x in r["rows"]:
            page = queries.networks_page(db, x["session_id"], q=bssid, limit=5)
            want = next(p for p in page["rows"] if p["bssid"] == bssid)
            assert x["geo"] == want["geo"]
            assert x["err_m"] == want["err_m"]
            radii.add(x["err_m"])
        assert len(radii) == 2, bssid


def test_multi_session_total_is_the_sum_of_per_session_totals(
    shared_bssid_two_session_db,
):
    db = shared_bssid_two_session_db
    cond = _c("security", "any_of", value=["wep", "open"])
    all_total = _run(db, cond, limit=1)["total"]
    per = sum(
        queries.networks_page(db, sid, security=sc, limit=1)["total"]
        for sid, _ in _sessions(db)
        for sc in ("wep", "open")
    )
    assert all_total == per == 780  # AMENDED BY PHASE 13 (D-340); re-pinned 30-16 (D-783)


def test_total_order_shared_bssid_two_sessions(shared_bssid_two_session_db):
    db = shared_bssid_two_session_db
    for sort in ("bssid", "essid", "best_power", "session"):
        for direction in ("asc", "desc"):
            rows, total = _walk(db, _raw(_tree(ALL_TIERS)), sort, direction)
            keys = [(x["session_id"], x["bssid"]) for x in rows]
            assert total == 5206  # D-340 served count; re-pinned 30-16 (D-783)
            assert len(keys) == len(set(keys)) == total, (sort, direction)
            if sort in ("bssid", "essid"):
                # equal primary keys must fall back to (session_id, bssid) ascending
                for a, b in itertools.pairwise(rows):
                    if a[sort] == b[sort]:
                        assert (a["session_id"], a["bssid"]) < (
                            b["session_id"],
                            b["bssid"],
                        ), (sort, direction)


def test_an_ambiguous_radius_page_is_refused_but_a_count_is_not(tmp_path):
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")
    raw = _raw(_tree(_c("tier", "is", value="interpolated")))
    with pytest.raises(queries.AmbiguousEstimateError):
        query.run_query(db, raw, limit=10)
    counted = query.run_query(db, raw, limit=1, offset=50)
    assert counted["rows"] == [] and counted["total"] == 1
    state = _raw(_tree(_c("state", "any_of", value=["KS", "unknown"])))
    query.run_query(db, state, limit=1, offset=50)  # no OperationalError


def test_every_sqlite_write_action_is_in_the_authorizer_list():
    prefixes = (
        "SQLITE_INSERT",
        "SQLITE_UPDATE",
        "SQLITE_DELETE",
        "SQLITE_CREATE_",
        "SQLITE_DROP_",
        "SQLITE_ALTER_TABLE",
        "SQLITE_ATTACH",
        "SQLITE_DETACH",
    )
    names = [n for n in dir(sqlite3) if n.startswith(prefixes)]
    assert len(names) >= 10, names
    for name in names:
        assert getattr(sqlite3, name) in query._WRITE_ACTIONS, name


def test_deny_writes_verdicts():
    ok, deny = sqlite3.SQLITE_OK, sqlite3.SQLITE_DENY
    for action in (
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    ):
        assert query._deny_writes(action, None, None, "main", None) == ok
    assert query._deny_writes(sqlite3.SQLITE_PRAGMA, "table_info", None, None, None) == ok
    assert (
        query._deny_writes(sqlite3.SQLITE_PRAGMA, "user_version", "2", None, None)
        == deny
    )


# --- review finding WR-05: one snapshot per run ---------------------------------------


def test_a_run_reads_one_snapshot_while_another_connection_writes(tmp_path, monkeypatch):
    """A delete committed by another connection mid-run is invisible to the rest of the run.

    The write lands while the ``total`` count is being evaluated (inside the predicate).
    Read in one snapshot, the page still holds every row the count matched; read
    statement by statement, the page would come back empty under a non-zero total.
    """
    from conftest import build_cased_ssid_db

    db = build_cased_ssid_db(tmp_path)
    con = sqlite3.connect(db)
    try:
        assert con.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        expected = con.execute("SELECT count(*) FROM ap_session").fetchone()[0]
    finally:
        con.close()
    assert expected >= 2

    original = query.compile_predicate
    wrote = []

    def compile_with_a_concurrent_write(validated, **kw):
        predicate = original(validated, **kw)

        def predicate_and_write(row):
            if not wrote:
                other = sqlite3.connect(db, isolation_level=None)
                try:
                    other.execute("DELETE FROM ap_session")
                finally:
                    other.close()
                wrote.append(True)
            return predicate(row)

        return predicate_and_write

    monkeypatch.setattr(query, "compile_predicate", compile_with_a_concurrent_write)
    page = query.run_query(db, _raw(_tree(_c("bssid", "is_not_empty"))))
    assert wrote == [True]
    assert page["scope_total"] == expected
    assert page["total"] == expected
    assert len(page["rows"]) == expected


# --- 10.2-01: the run scope, report_rows and tree_session_keys ------------------------


def _session_ids(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
    finally:
        con.close()


_WEP_OPEN = _raw(_tree(_c("security", "any_of", value=["wep", "open"])))
_EVERY_ROW = _raw(
    _tree(_c("tier", "any_of", value=["measured", "interpolated", "native", "not_located"]))
)


def test_report_rows_two_session_denominators(shared_bssid_two_session_db):
    db = shared_bssid_two_session_db
    id1, id2 = _session_ids(db)
    sc = lambda ids: query.report_rows(
        db, _WEP_OPEN, "best_power", "desc", ids, 5000
    )
    # AMENDED BY PHASE 13 (D-340): served scope totals (one pseudo-AP per session
    # excluded); re-pinned by 30-16 (D-783) on the invented large pair
    assert sc([id1])["scope_total"] == 2603
    assert sc([id1, id2])["scope_total"] == 5206
    only2 = sc([id2])
    assert only2["total"] == 390  # AMENDED BY PHASE 13 (D-340); re-pinned 30-16 (D-783)
    assert {row["session_id"] for row in only2["rows"]} == {id2}
    assert query.run_query(db, _WEP_OPEN)["scope_total"] == 5206


def test_report_rows_cap_keeps_the_export_order(shared_bssid_two_session_db):
    db = shared_bssid_two_session_db
    ids = _session_ids(db)
    r = query.report_rows(db, _EVERY_ROW, "best_power", "desc", ids, 5000)
    assert len(r["rows"]) == 5000
    assert r["total"] == 5206  # AMENDED BY PHASE 13 (D-340); re-pinned 30-16 (D-783)
    full = query.export_rows(db, _EVERY_ROW, "best_power", "desc")["rows"]
    assert r["rows"] == full[:5000]


def test_scope_guard_text_is_in_each_of_the_three_literals():
    guard = "(:scope IS NULL OR a.session_id IN (SELECT value FROM json_each(:scope)))"
    sql = [
        " ".join(s.split())
        for _, s in codescan.sql_literals(QUERY_PY)
        if "FROM ap_session a" in s
    ]
    # (17-06: plus the labelled page literal; 25-11: plus the disclosure row population)
    assert len(sql) == 5
    assert all(t.count(guard) == 1 for t in sql)


def _g(*conds, match="all"):
    return {"match": match, "conditions": list(conds)}


def _t(*groups, match="all"):
    return {"v": 1, "match": match, "groups": list(groups)}


def _s(op, value):
    return _c("session", op, value=value)


def test_tree_session_keys_none_without_a_session_condition():
    assert query.tree_session_keys(_tree(_c("security", "is", value="wep"))) is None


def test_tree_session_keys_is_and_any_of():
    assert query.tree_session_keys(_tree(_s("is", "k1"))) == {"k1"}
    t = _tree(_s("any_of", ["k1", "k2"]), _c("security", "is", value="wep"))
    assert query.tree_session_keys(t) == {"k1", "k2"}


def test_tree_session_keys_all_group_intersects():
    t = _tree(_s("is", "k1"), _s("any_of", ["k1", "k2"]))
    assert query.tree_session_keys(t) == {"k1"}


def test_tree_session_keys_any_group_unions_only_when_all_positive():
    t = _tree(_s("is", "k1"), _s("is", "k2"), gmatch="any")
    assert query.tree_session_keys(t) == {"k1", "k2"}
    t = _tree(_s("is", "k1"), _c("security", "is", value="wep"), gmatch="any")
    assert query.tree_session_keys(t) is None


def test_tree_session_keys_is_not_never_restricts():
    assert query.tree_session_keys(_tree(_s("is_not", "k1"))) is None


def test_tree_session_keys_top_level_combination():
    g1, g2 = _g(_s("is", "k1")), _g(_s("is", "k2"))
    gn = _g(_c("security", "is", value="wep"))
    assert query.tree_session_keys(_t(g1, gn)) == {"k1"}
    assert query.tree_session_keys(_t(g1, g2, match="any")) == {"k1", "k2"}
    assert query.tree_session_keys(_t(g1, gn, match="any")) is None
    assert query.tree_session_keys(_t(gn)) is None


def test_referenced_session_keys_walker():
    """17-09 (D-400): every session key named by is / is_not / any_of, in any group."""
    tree = {
        "v": 1,
        "match": "any",
        "groups": [
            {
                "match": "all",
                "conditions": [
                    {"field": "session", "op": "is", "value": "k-one"},
                    {"field": "security", "op": "any_of", "value": ["k-nope", "open"]},
                ],
            },
            {
                "match": "any",
                "conditions": [
                    {"field": "session", "op": "is_not", "value": "k-two"},
                    {"field": "session", "op": "any_of", "value": ["k-three", "k-four"]},
                ],
            },
        ],
    }
    assert query.referenced_session_keys(tree) == {"k-one", "k-two", "k-three", "k-four"}
    assert query.referenced_session_keys({"v": 1, "match": "all", "groups": []}) == set()
