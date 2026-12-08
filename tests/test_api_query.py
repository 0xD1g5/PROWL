"""``GET /query`` and ``GET /query/fields``: the QRY-01 / QRY-03 contract over HTTP (10.1-10).

Every refusal is a 422 in the API's one error shape (``error``, ``tier``, ``operand``,
``accepted``), the operand is the exact path of the refused node, and the caller's value
never appears in the body (D-262, D-17). Refusal tests carry ``refuse`` in their name so
``-k refuse`` selects the suite.

Mutation discipline: back the file under test up to a scratch directory, mutate it,
confirm the mutation applied, run, restore by copying the backup back and ``cmp``.
Set PYTHONDONTWRITEBYTECODE=1 on every such run.

No capture identifier, MAC or coordinate is written here; ref-drive counts are totals.
"""

import json

from conftest import (
    SYNTHETIC_BSSIDS,
    build_degenerate_estimate_db,
    client_over,
)

from backend import limits, query

HTTP_OK = 200
HTTP_UNPROCESSABLE = 422
HTTP_SERVER_ERROR = 500


#: A distinctive token no vocabulary contains; every refusal row smuggles it in.
TOKEN = "zqxjtoken"
ERROR_KEYS = ("error", "tier", "operand", "accepted")


def _tree(*conditions, groups=None, v=1, match="all"):
    if groups is None:
        groups = [{"match": "all", "conditions": list(conditions)}]
    return {"v": v, "match": match, "groups": groups}


def _q(tree):
    return json.dumps(tree)


def _cond(field, op, *value):
    c = {"field": field, "op": op}
    if value:
        c["value"] = value[0]
    return c


GOOD = _cond("security", "any_of", ["wep", "open"])
GOOD_GROUP = {"match": "all", "conditions": [GOOD]}
WHERE = "groups[0].conditions[0]"

# --- the q refusals ---------------------------------------------------------------


def _bad_unknown_field(_ctx):
    return _q(
        _tree(
            groups=[
                GOOD_GROUP,
                {"match": "all", "conditions": [_cond(TOKEN, "is", "x")]},
            ]
        )
    ), "groups[1].conditions[0].field"


def _row(q, operand):
    return lambda _ctx: (q, operand)


Q_ROWS = {
    "empty-q": lambda _ctx: ("", "q"),
    "too-long": lambda _ctx: (
        _q(_tree(_cond("ssid", "is", TOKEN + "x" * limits.MAX_QUERY_BYTES))),
        "q",
    ),
    "not-json": lambda _ctx: (TOKEN + "{", "q"),
    "nan": lambda _ctx: (
        '{"v":1,"match":"all","groups":[{"match":"all","conditions":'
        '[{"field":"channel","op":"eq","value":NaN}]}],"x":"' + TOKEN + '"}',
        "q",
    ),
    "duplicate-key": lambda _ctx: (
        '{"v":1,"v":1,"match":"all","groups":[],"t":"' + TOKEN + '"}',
        "q",
    ),
    "extra-root-key": lambda _ctx: (
        _q({**_tree(GOOD), TOKEN: 1}),
        "q",
    ),
    "v2": lambda _ctx: (_q(_tree(GOOD, v=2)), "v"),
    "v-true": lambda _ctx: (_q(_tree(GOOD, v=True)), "v"),
    "bad-match": lambda _ctx: (_q(_tree(GOOD, match=TOKEN)), "match"),
    "nine-groups": lambda _ctx: (
        _q(_tree(groups=[GOOD_GROUP] * (limits.MAX_GROUPS + 1))),
        "groups",
    ),
    "thirty-three-conditions": lambda _ctx: (
        _q(
            _tree(
                groups=[
                    {"match": "all", "conditions": [GOOD] * 8}
                    for _ in range(limits.MAX_CONDITIONS // 8)
                ]
                + [{"match": "all", "conditions": [GOOD]}]
            )
        ),
        "groups",
    ),
    "unknown-field": _bad_unknown_field,
    "op-not-for-type": lambda _ctx: (
        _q(_tree(_cond("ssid", "lt", TOKEN))),
        WHERE + ".op",
    ),
    "string-for-number": lambda _ctx: (
        _q(_tree(_cond("channel", "eq", TOKEN))),
        WHERE + ".value",
    ),
    "bool-for-number": lambda _ctx: (
        _q(_tree(_cond("channel", "eq", True))),
        WHERE + ".value",
    ),
    "float-for-number": lambda _ctx: (
        _q(_tree(_cond("channel", "eq", 6.5))),
        WHERE + ".value",
    ),
    "enum-out-of-vocabulary": lambda ctx: (
        _q(_tree(_cond("band", "is", ctx["unused"]))),
        WHERE + ".value",
    ),
    "empty-any-of": lambda _ctx: (
        _q(_tree(_cond("security", "any_of", []))),
        WHERE + ".value",
    ),
    "between-lo-gt-hi": lambda _ctx: (
        _q(_tree(_cond("channel", "between", [11, 1]))),
        WHERE + ".value",
    ),
    "text-too-long": lambda _ctx: (
        _q(_tree(_cond("ssid", "contains", TOKEN + "x" * limits.MAX_VALUE_CHARS))),
        WHERE + ".value",
    ),
    "naive-time": lambda _ctx: (
        _q(_tree(_cond("first_seen", "after", "2026-01-01T00:00:00"))),
        WHERE + ".value",
    ),
    "eq-on-time": lambda _ctx: (
        _q(_tree(_cond("first_seen", "eq", "2026-01-01T00:00:00Z"))),
        WHERE + ".op",
    ),
    "session-id-int": lambda ctx: (
        _q(_tree(_cond("session", "is", ctx["session_id"]))),
        WHERE + ".value",
    ),
    "session-id-string": lambda ctx: (
        _q(_tree(_cond("session", "is", str(ctx["session_id"])))),
        WHERE + ".value",
    ),
    "session-unknown-key": lambda _ctx: (
        _q(_tree(_cond("session", "is", TOKEN))),
        WHERE + ".value",
    ),
    "value-on-no-value-op": lambda _ctx: (
        _q(_tree(_cond("hidden", "is_true", TOKEN))),
        WHERE + ".value",
    ),
    "missing-value": lambda _ctx: (
        _q(_tree({"field": "ssid", "op": "contains", TOKEN: 1})),
        WHERE,
    ),
    "range-wrong-length": lambda _ctx: (
        _q(_tree(_cond("channel", "between", [1, 2, 3]))),
        WHERE + ".value",
    ),
    "duplicate-any-of": lambda ctx: (
        _q(_tree(_cond("security", "any_of", ["wep", "wep"]))),
        WHERE + ".value",
    ),
    "empty-conditions": lambda _ctx: (
        _q(_tree(groups=[{"match": "all", "conditions": []}])),
        "groups[0].conditions",
    ),
    "group-bad-match": lambda _ctx: (
        _q(_tree(groups=[{"match": TOKEN, "conditions": [GOOD]}])),
        "groups[0].match",
    ),
}


def test_the_refuse_table_clears_the_floor():
    """Anti-vacuity: the parametrised table plus the parameter rows number at least 30."""
    assert len(Q_ROWS) + 1 + len(PARAM_ROWS) >= 30


# --- the parameter refusals -------------------------------------------------------

PARAM_ROWS = {
    "sort-unknown": ({"sort": TOKEN}, "sort"),
    "sort-tier": ({"sort": "tier"}, "sort"),
    "dir": ({"dir": TOKEN}, "dir"),
    "limit-zero": ({"limit": 0}, "limit"),
    "limit-over": ({"limit": 201}, "limit"),
    "offset-negative": ({"offset": -1}, "offset"),
    "limit-not-int": ({"limit": TOKEN}, "limit"),
    "offset-not-int": ({"offset": TOKEN}, "offset"),
}


# --- the page ---------------------------------------------------------------------


# --- the fields -------------------------------------------------------------------


def test_a_fresh_database_serves_fields_with_no_sessions(client):
    payload = client.get("/query/fields").json()
    assert payload["sessions"] == []
    assert next(f for f in payload["fields"] if f["key"] == "session")["values"] == []


# --- read-only at run time ---------------------------------------------------------


# --- the structural 500 (D-268) ----------------------------------------------------


def test_an_ambiguous_radius_on_the_page_is_the_structural_500(tmp_path):
    db_path = build_degenerate_estimate_db(tmp_path / "db", "ambiguous")
    with client_over(db_path, tmp_path / "client") as client:
        response = client.get(
            "/query", params={"q": _q(_tree(_cond("tier", "is", "interpolated")))}
        )
    assert response.status_code == HTTP_SERVER_ERROR, response.text
    body = response.json()
    assert "error" in body and "tier" in body
    for bssid in SYNTHETIC_BSSIDS:
        assert bssid not in response.text


# --- the CSV export (10.1-11) --------------------------------------------------------

EXPORT_FORMULA_TRIGGERS = (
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


def test_a_stored_view_hiding_collector_still_validates():
    view = {"hide": ["collector"], "sort": "best_power", "dir": "desc"}
    assert query.validate_view(view)["hide"] == ["collector"]


# --- review finding WR-03: no silent last-wins, no lax integer --------------------


# --- review finding WR-11: a busy database is a retryable 500 ---------------------


def test_an_ambiguous_radius_500_is_not_marked_retryable(tmp_path):
    db_path = build_degenerate_estimate_db(tmp_path / "db", "ambiguous")
    with client_over(db_path, tmp_path / "client") as client:
        response = client.get(
            "/query", params={"q": _q(_tree(_cond("tier", "is", "interpolated")))}
        )
    assert response.status_code == HTTP_SERVER_ERROR, response.text
    assert "retryable" not in response.json()
