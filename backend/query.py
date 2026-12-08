"""The query builder's allowlist and strict tree validator (10.1, QRY-01, QRY-03).

**READ-ONLY by census and by authorizer (D-259).** Nothing in this module writes. The
write census (10.1-08) proves it over the source, and ``_open_read_only`` enforces it at
run time: the query connection carries ``set_authorizer(_deny_writes)``, so a write is
refused by SQLite itself, not by convention.

**The tree is the language.** A query is a JSON tree (version 1): a top ``match`` of
``all`` or ``any`` over groups, each a ``match`` over conditions of
``{field, op[, value]}``. A future free-text syntax compiles TO this tree, never to
SQL, so this validator stays the single trust boundary.

**"Compiled to parameterised SQL" means** the validated tree is bound as ONE parameter
of a literal statement and evaluated by a registered function (RESEARCH Open Question
1). No field, operator or value from a request ever becomes SQL text; field and
operator are looked up in the code tables below, and values are only compared in
Python. This module holds no SQL yet.

**One allowlist.** ``FIELDS`` maps every queryable field name to its type, its closed
operator set and, for enums, its vocabulary. The request supplies a field's NAME and
nothing else about it. Two lists that must agree are how an allowlist drifts
(``backend/app.py``'s sort and filter tables are the precedent), so the frontend reads
this table through ``GET /query/fields`` and never keeps its own.

**A refusal names the condition, never the value** (the ``AmbiguousEstimateError``
rule, D-58 precedent): ``QueryRefusal`` carries the operand path and the accepted set,
so an HTTP body built from it cannot reflect caller text.
"""

import contextlib
import dataclasses
import datetime
import functools
import json
import operator
import sqlite3
from collections.abc import Callable

from backend import geo, limits, pqc, queries
from backend.field_state import PMF_VALUE_KEYS

# --- operators by type (D-255, D-266; UI-SPEC section 7 order) -------------------

TYPE_OPS = {
    "text": ("is", "is_not", "contains", "starts_with", "is_empty", "is_not_empty"),
    "number": ("eq", "ne", "lt", "le", "gt", "ge", "between", "no_reading"),
    "enum": ("is", "is_not", "any_of"),
    "boolean": ("is_true", "is_false"),
    "time": ("before", "after", "between"),
}

#: Operators that carry no ``value`` key at all.
NO_VALUE_OPS = ("is_empty", "is_not_empty", "no_reading", "is_true", "is_false")
#: Operators whose value is a ``[lo, hi]`` pair.
PAIR_OPS = ("between",)
#: Operators whose value is a non-empty list of unique members.
LIST_OPS = ("any_of",)

# --- vocabularies ----------------------------------------------------------------
#
# Security and band have no backend constant: ``engine/ingest.py`` writes them inline
# (the engine is frozen), and the only list is the frontend's. They are declared here
# in ``frontend/src/table/vocabulary.ts`` order, and a test pins the labels against
# the TypeScript. ``unknown`` is a real stored value (ref-drive: security 145 rows, band
# 85 rows), so it is a member of both.

SECURITY_CLASSES = (
    "wep",
    "open",
    "wpa",
    "wpa2",
    "wpa3",
    "wpa3_transition",
    "enterprise",
    "unknown",
)
BANDS = ("2.4", "5", "unknown")

#: Position tier (measured / interpolated / not located on an airodump drive): the estimate method decides it.
#: ``native`` is Kismet's own GPS fix (D-570); a Kismet drive holds only these.
TIERS = ("measured", "interpolated", "native", "not_located")
TIER_OF_METHOD = {
    "strongest_sighting": "measured",
    "strongest_interp": "interpolated",
    "native_peak": "native",
}
#: An access point with no estimate method (NULL) is ``not_located``.
TIER_NO_METHOD = "not_located"


@functools.cache
def state_vocabulary():
    """The values a ``state`` condition accepts (D-271): USPS codes, then the kinds.

    Sorted codes from the bundled boundary set, followed by the three non-state
    attribution kinds (uncertain, outside_us, unknown). Memoised: the boundary set is
    read once per process.
    """
    kinds = tuple(k for k in geo.GEO_KINDS if k != "state")
    return tuple(sorted(geo.load().names)) + kinds


# Labels. Copied from the TypeScript maps and pinned equal by a test: the server owns
# them so a saved-query summary and a CSV header can be worded without the frontend.
SECURITY_LABEL = {
    "wep": "WEP",
    "open": "Open",
    "wpa": "WPA",
    "wpa2": "WPA2",
    "wpa3": "WPA3",
    "wpa3_transition": "WPA3-transition",
    "enterprise": "Enterprise",
    "unknown": "Unknown",
}
BAND_LABEL = {"2.4": "2.4 GHz", "5": "5 GHz", "unknown": "Unknown"}
PQC_LABEL = {
    "broken_today": "Broken today",
    "quantum_vulnerable": "Quantum-vulnerable",
    "quantum_weakened": "Quantum-weakened",
    "pqc_safe": "PQC-safe",
    "unknown": "Unknown",
}
TIER_LABEL = {
    "measured": "measured",
    "interpolated": "interpolated",
    "native": "native",
    "not_located": "not located",
}
#: The collector families a ``collector`` condition accepts (D-581). The same pair as
#: ``prowl_collectors.COLLECTOR_KINDS``; a test pins them equal.
COLLECTORS = ("airodump", "kismet")
COLLECTOR_LABEL = {"airodump": "airodump", "kismet": "Kismet"}
#: The AP-destination Kismet types a ``kismet_type`` condition accepts (D-581). A static
#: vocabulary, never capture bytes; its source is the ``ap`` keys of
#: ``engine.kismet.KISMET_TYPE_MAP`` and a test cross-checks the two.
KISMET_AP_TYPES = ("Wi-Fi AP", "Wi-Fi WDS AP", "Wi-Fi WDS", "Wi-Fi Ad-Hoc")
GEO_KIND_LABEL = {
    "uncertain": "uncertain",
    "outside_us": "outside US",
    "unknown": "no position",
}


# --- the allowlist ---------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class FieldSpec:
    """One queryable field. ``vocabulary`` is None for non-enums, and for ``state``
    and ``session``, whose vocabularies are resolved at validation time."""

    key: str
    type: str
    ops: tuple
    vocabulary: tuple | None


def _field(key, type_, vocabulary=None):
    return key, FieldSpec(key, type_, TYPE_OPS[type_], vocabulary)


FIELDS = dict(
    [
        _field("ssid", "text"),
        _field("bssid", "text"),
        _field("vendor", "text"),
        _field("channel", "number"),
        _field("power", "number"),
        _field("band", "enum", BANDS),
        _field("security", "enum", SECURITY_CLASSES),
        _field("pqc", "enum", tuple(pqc.PQC_BUCKETS)),
        _field("state", "enum"),
        _field("tier", "enum", TIERS),
        _field("hidden", "boolean"),
        _field("self", "boolean"),
        _field("randomized", "boolean"),
        _field("session", "enum"),
        _field("first_seen", "time"),
        _field("last_seen", "time"),
        _field("collector", "enum", COLLECTORS),
        _field("kismet_type", "enum", KISMET_AP_TYPES),
        _field("pmf", "enum", PMF_VALUE_KEYS),
        _field("mobile", "boolean"),
    ]
)

#: D-624 (generalises D-581): the fields only one collector can capture. A row whose value is
#: n/a or unknown (the accessor yields None) NEVER matches a condition on one of them, for
#: any operator: a negative condition must not silently include a row it cannot test.
COLLECTOR_SPECIFIC_FIELDS = ("kismet_type", "pmf", "mobile")

# --- result columns and sort keys (UI-SPEC section 11) ---------------------------

RESULT_COLUMNS = (
    "essid",
    "session",
    "collector",
    "kismet_type",
    "mobile",
    "span_m",
    "bssid",
    "vendor",
    "channel",
    "band",
    "security_class",
    "pqc",
    "pqc_bits",
    "pqc_nist",
    "pmf",
    "state",
    "tier",
    "first_seen",
    "last_seen",
    "best_power",
)
ROW_HEADER_COLUMN = "essid"
HIDEABLE_RESULT_COLUMNS = tuple(c for c in RESULT_COLUMNS if c != ROW_HEADER_COLUMN)

#: ``tier`` is NOT sortable: the server cannot sort it, and the header renders plain.
QUERY_SORT_KEYS = (
    tuple(queries.SORTABLE_COLUMNS)
    + tuple(queries.DERIVED_SORT_KEYS)
    + ("session", "span_m")  # span_m: metres from the per-session preload (query rows only)
)
QUERY_DEFAULT_SORT = "best_power"
QUERY_DEFAULT_DIR = "desc"


# --- refusals --------------------------------------------------------------------


class QueryRefusal(Exception):
    """A query the validator refuses (QRY-03): never coerced, never ignored.

    ``operand`` is the path of the offending operand (``q``, ``v``, ``groups[1]``,
    ``groups[0].conditions[2].value``). ``accepted`` is what WOULD have been accepted:
    a list of allowed keys, a range string such as ``"1..8"``, or None.

    **The message names the CONDITION and nothing else** (the
    ``queries.AmbiguousEstimateError`` rule, D-58 precedent): an HTTP error body is
    built from it, so caller text can never be reflected. It deliberately does NOT
    subclass ``cli.CliError``: that type maps to a 500 (the server's fault), and a
    refused query is the caller's (a 4xx).
    """

    def __init__(self, message, operand, accepted=None):
        super().__init__(message)
        self.operand = operand
        self.accepted = accepted


@dataclasses.dataclass(frozen=True)
class ValidatedQuery:
    """A tree that passed ``validate``.

    ``canonical`` is the one string form (sorted keys, no spaces, no ASCII escaping);
    ``tree`` the parsed tree; ``fields_used`` the field keys it names. ``times`` maps
    ``(group_index, condition_index)`` to the epoch float, or ``(lo, hi)`` pair of
    floats, of a time condition, so the evaluator never re-parses a timestamp.
    """

    canonical: str
    tree: dict
    fields_used: frozenset
    times: dict


def _refuse_constant(_name):
    # json.loads hands NaN, Infinity and -Infinity here; Python accepts them by default.
    raise QueryRefusal("q holds a number that is not finite", "q")


def _no_duplicate_keys(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise QueryRefusal("q repeats a key within one object", "q")
        seen[key] = value
    return seen


def _is_int(x):
    # bool is a subclass of int; ``type(x) is int`` is the only check that refuses it.
    return type(x) is int


def _text_ok(value):
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _parse_time(value):
    """Epoch seconds of an ISO-8601 instant WITH an offset, or None."""
    if not isinstance(value, str) or "T" not in value:
        return None
    if len(value) > limits.MAX_VALUE_CHARS:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _vocabulary(spec, session_keys):
    if spec.key == "state":
        return state_vocabulary()
    if spec.key == "session":
        return session_keys
    return spec.vocabulary


def _check_scalar(spec, op, value, where, session_keys):
    """Validate one scalar of ``spec``'s type; return the parsed time or None."""
    kind = spec.type
    if kind == "text":
        if not isinstance(value, str):
            raise QueryRefusal("a value must be text", where)
        if value == "" and op != "is":
            raise QueryRefusal(
                "an empty needle matches everything; use is empty", where
            )
        if value == "" and op == "is":
            raise QueryRefusal("an empty value; use is empty", where)
        if len(value) > limits.MAX_VALUE_CHARS:
            raise QueryRefusal(
                "a value is too long",
                where,
                f"at most {limits.MAX_VALUE_CHARS} characters",
            )
        if not _text_ok(value):
            raise QueryRefusal("a value is not valid text", where)
        return None
    if kind == "number":
        if not _is_int(value):
            raise QueryRefusal("a value must be a whole number", where)
        return None
    if kind == "enum":
        if spec.key == "session":
            if not isinstance(value, str) or value not in session_keys:
                raise QueryRefusal(
                    "this value names no session in this database", where
                )
            return None
        vocabulary = _vocabulary(spec, session_keys)
        if not isinstance(value, str) or value not in vocabulary:
            raise QueryRefusal(
                "this value is not in the field's vocabulary", where, list(vocabulary)
            )
        return None
    # time
    epoch = _parse_time(value)
    if epoch is None:
        raise QueryRefusal(
            "a time must be an ISO-8601 instant with a UTC offset", where
        )
    return epoch


def _check_value(spec, op, cond, where, session_keys):
    """Validate the ``value`` of one condition. Returns parsed times or None."""
    if op in NO_VALUE_OPS:
        if "value" in cond:
            raise QueryRefusal("this operator takes no value", where)
        return None
    if "value" not in cond:
        raise QueryRefusal("this operator needs a value", where)
    value = cond["value"]
    if op in PAIR_OPS:
        if not isinstance(value, list) or len(value) != 2:
            raise QueryRefusal("a range needs exactly two values", where)
        parts = [_check_scalar(spec, op, v, where, session_keys) for v in value]
        if spec.type == "time":
            if parts[0] > parts[1]:
                raise QueryRefusal("a range must run from low to high", where)
            return (parts[0], parts[1])
        if value[0] > value[1]:
            raise QueryRefusal("a range must run from low to high", where)
        return None
    if op in LIST_OPS:
        if not isinstance(value, list) or not value:
            raise QueryRefusal("any of needs a non-empty list", where)
        for member in value:
            _check_scalar(spec, op, member, where, session_keys)
        if len(set(value)) != len(value):
            raise QueryRefusal("any of lists a value twice", where)
        return None
    return _check_scalar(spec, op, value, where, session_keys)


def _check_condition(gi, ci, cond, session_keys):
    where = f"groups[{gi}].conditions[{ci}]"
    if not isinstance(cond, dict) or not set(cond) <= {"field", "op", "value"}:
        raise QueryRefusal("a condition holds exactly field, op and value", where)
    field = cond.get("field")
    if not isinstance(field, str) or field not in FIELDS:
        raise QueryRefusal("unknown query field", f"{where}.field", list(FIELDS))
    spec = FIELDS[field]
    op = cond.get("op")
    if not isinstance(op, str) or op not in spec.ops:
        raise QueryRefusal(
            f"this operator does not apply to a {spec.type} field",
            f"{where}.op",
            list(spec.ops),
        )
    return field, _check_value(spec, op, cond, f"{where}.value", session_keys)


def validate(raw, *, session_keys):
    """Parse and validate ``raw`` (the ``q`` string); return a ``ValidatedQuery``.

    Strict by construction: the byte cap is checked before parsing, NaN and duplicate
    keys are refused by ``json.loads`` hooks, every container has an exact key set, an
    integer is ``type(x) is int`` (so ``True`` is not 1), and nothing is coerced.
    The first refusal wins and names its operand path.
    """
    if not isinstance(raw, str) or raw == "":
        raise QueryRefusal("q is empty", "q")
    try:
        size = len(raw.encode("utf-8"))
    except UnicodeEncodeError:
        raise QueryRefusal("q is not valid text", "q") from None
    if size > limits.MAX_QUERY_BYTES:
        raise QueryRefusal(
            "q is too long", "q", f"at most {limits.MAX_QUERY_BYTES} bytes"
        )
    try:
        tree = json.loads(
            raw, parse_constant=_refuse_constant, object_pairs_hook=_no_duplicate_keys
        )
    except (ValueError, RecursionError):
        raise QueryRefusal("q is not valid JSON", "q") from None
    if not isinstance(tree, dict) or not set(tree) <= {"v", "match", "groups"}:
        raise QueryRefusal("q holds exactly v, match and groups", "q")
    if not _is_int(tree.get("v")) or tree["v"] != 1:
        raise QueryRefusal("unsupported query version", "v", [1])
    if tree.get("match") not in ("all", "any") or not isinstance(
        tree.get("match"), str
    ):
        raise QueryRefusal("match must be all or any", "match", ["all", "any"])
    groups = tree.get("groups")
    cap = f"1..{limits.MAX_GROUPS}"
    if not isinstance(groups, list) or not 1 <= len(groups) <= limits.MAX_GROUPS:
        raise QueryRefusal(
            f"at least 1 and at most {limits.MAX_GROUPS} groups are accepted",
            "groups",
            cap,
        )
    total = 0
    for gi, group in enumerate(groups):
        where = f"groups[{gi}]"
        if not isinstance(group, dict) or not set(group) <= {"match", "conditions"}:
            raise QueryRefusal("a group holds exactly match and conditions", where)
        if not isinstance(group.get("match"), str) or group["match"] not in (
            "all",
            "any",
        ):
            raise QueryRefusal(
                "match must be all or any", f"{where}.match", ["all", "any"]
            )
        conditions = group.get("conditions")
        if not isinstance(conditions, list) or not conditions:
            raise QueryRefusal(
                "a group needs a non-empty list of conditions", f"{where}.conditions"
            )
        total += len(conditions)
    if not 1 <= total <= limits.MAX_CONDITIONS:
        raise QueryRefusal(
            f"at least 1 and at most {limits.MAX_CONDITIONS} conditions are accepted",
            "groups",
            f"1..{limits.MAX_CONDITIONS}",
        )
    used = set()
    times = {}
    for gi, group in enumerate(groups):
        for ci, cond in enumerate(group["conditions"]):
            field, parsed = _check_condition(gi, ci, cond, session_keys)
            used.add(field)
            if parsed is not None:
                times[(gi, ci)] = parsed
    canonical = json.dumps(
        tree, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return ValidatedQuery(canonical, tree, frozenset(used), times)


def validate_view(view):
    """Validate a saved query's view (D-263): ``{hide, sort, dir}``, all required.

    ``hide`` is the EFFECTIVE hidden-column list, so an empty list is a real value
    (nothing hidden), not a default marker. Returned with ``hide`` in
    ``RESULT_COLUMNS`` order.
    """
    if not isinstance(view, dict) or not set(view) <= {"hide", "sort", "dir"}:
        raise QueryRefusal("a view holds exactly hide, sort and dir", "view")
    hide = view.get("hide")
    if (
        not isinstance(hide, list)
        or not all(isinstance(c, str) and c in HIDEABLE_RESULT_COLUMNS for c in hide)
        or len(set(hide)) != len(hide)
    ):
        raise QueryRefusal(
            "hide must be a list of distinct hideable columns",
            "view.hide",
            list(HIDEABLE_RESULT_COLUMNS),
        )
    sort = view.get("sort")
    if not isinstance(sort, str) or sort not in QUERY_SORT_KEYS:
        raise QueryRefusal(
            "this column cannot be sorted", "view.sort", list(QUERY_SORT_KEYS)
        )
    direction = view.get("dir")
    if not isinstance(direction, str) or direction not in queries.SORT_DIRECTIONS:
        raise QueryRefusal(
            "dir must be asc or desc", "view.dir", list(queries.SORT_DIRECTIONS)
        )
    return {
        "hide": [c for c in RESULT_COLUMNS if c in hide],
        "sort": sort,
        "dir": direction,
    }


# --- the pure evaluator (D-255, D-256, D-271) -------------------------------------

#: The 20 SQL column expressions ``prowl_match`` receives after ``:q``, in order. The
#: count and page literals in ``_execute`` spell exactly this list; a test keeps the two
#: in step. The evaluator reads a row only through ``ROW_INDEX``.
ROW_COLUMNS = (
    "a.session_id",
    "a.bssid",
    "s.session_key",
    "a.essid",
    "a.hidden",
    "a.channel",
    "a.band",
    "a.security_class",
    "a.best_power",
    "a.is_self",
    "a.first_seen_utc",
    "a.last_seen_utc",
    "a.est_lat",
    "a.est_lon",
    "a.est_method",
    "p.manufacturer",
    "p.locally_admin",
    "a.privacy_raw",
    "a.cipher_raw",
    "a.auth_raw",
)
ROW_INDEX = {name: i for i, name in enumerate(ROW_COLUMNS)}

#: What a state condition sees for an estimate whose radius is ambiguous. It is in no
#: vocabulary, so it matches nothing (even ``is_not``) and never raises.
GEO_VALUE_AMBIGUOUS = "<ambiguous>"
#: ``unknown`` is "no position" for a state condition: ``is_not`` cannot claim it.
_STATE_NO_POSITION = ("unknown", GEO_VALUE_AMBIGUOUS)

#: The "no reading" sentinel airodump writes for power (and, defensively, channel).
NO_READING = -1

_NUMBER_OPS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
}


def _col(name):
    i = ROW_INDEX[name]
    return lambda row: row[i]


def _reading(name):
    i = ROW_INDEX[name]

    def read(row):
        v = row[i]
        return None if v is None or v == NO_READING else v

    return read


def _text(name):
    i = ROW_INDEX[name]

    def read(row):
        v = row[i]
        return "" if v is None else v

    return read


def _flag(name):
    i = ROW_INDEX[name]
    return lambda row: 1 if row[i] else 0


def _tier(row):
    return TIER_OF_METHOD.get(row[ROW_INDEX["a.est_method"]], TIER_NO_METHOD)


def _accessors(
    pqc_bucket, geo_value, collector_value, kismet_type_value, pmf_value, mobile_value
):
    """Field key -> function of one row tuple. The only place a field meets a column."""
    return {
        "ssid": _text("a.essid"),
        "bssid": _text("a.bssid"),
        "vendor": _text("p.manufacturer"),
        "channel": _reading("a.channel"),
        "power": _reading("a.best_power"),
        "band": _col("a.band"),
        "security": _col("a.security_class"),
        "pqc": pqc_bucket,
        "state": geo_value,
        "tier": _tier,
        "hidden": _flag("a.hidden"),
        "self": _flag("a.is_self"),
        "randomized": _flag("p.locally_admin"),
        "session": _col("s.session_key"),
        "first_seen": _col("a.first_seen_utc"),
        "last_seen": _col("a.last_seen_utc"),
        "collector": collector_value,
        "kismet_type": kismet_type_value,
        "pmf": pmf_value,
        "mobile": mobile_value,
    }


def _text_condition(get, op, value):
    # Needles are casefolded once. ``in`` / ``startswith`` are literal: an underscore or
    # percent in a needle is just that character (D-76; no pattern operator exists here).
    if op == "is_empty":
        return lambda row: get(row) == ""
    if op == "is_not_empty":
        return lambda row: get(row) != ""
    needle = value.casefold()
    if op == "is":
        return lambda row: get(row).casefold() == needle
    if op == "is_not":
        return lambda row: get(row).casefold() != needle
    if op == "contains":
        return lambda row: needle in get(row).casefold()
    return lambda row: get(row).casefold().startswith(needle)  # starts_with


def _number_condition(get, op, value):
    if op == "no_reading":
        return lambda row: get(row) is None
    if op == "between":
        lo, hi = value

        def between(row):
            v = get(row)
            return v is not None and lo <= v <= hi

        return between
    compare = _NUMBER_OPS[op]

    def number(row):
        v = get(row)
        return v is not None and compare(v, value)

    return number


def _enum_condition(key, get, op, value):
    if key == "state":
        # D-271: the row value is the state code (or the kind), so ``is KS`` cannot match
        # an uncertain verdict that merely lists KS. No position is neither is nor is_not.
        if op == "is":
            return lambda row: get(row) == value
        if op == "is_not":
            return lambda row: (v := get(row)) not in _STATE_NO_POSITION and v != value
        members = frozenset(value)
        return lambda row: get(row) in members
    if key in COLLECTOR_SPECIFIC_FIELDS:
        # D-581 -> D-624: an n/a or unknown row (the accessor yields None) never matches a
        # condition on a collector-specific field, whatever the operator.
        if op == "is":
            return lambda row: (v := get(row)) is not None and v == value
        if op == "is_not":
            return lambda row: (v := get(row)) is not None and v != value
        members = frozenset(value)
        return lambda row: (v := get(row)) is not None and v in members
    if op == "is":
        return lambda row: get(row) == value
    if op == "is_not":
        return lambda row: get(row) != value
    members = frozenset(value)
    return lambda row: get(row) in members


def _time_condition(get, op, parsed):
    if op == "between":
        lo, hi = parsed

        def between(row):
            v = get(row)
            return v is not None and lo <= v <= hi

        return between
    if op == "before":
        return lambda row: (v := get(row)) is not None and v < parsed
    return lambda row: (v := get(row)) is not None and v > parsed  # after


def _condition(key, accessor, op, cond, parsed):
    spec_type = FIELDS[key].type
    value = cond.get("value")
    if spec_type == "text":
        return _text_condition(accessor, op, value)
    if spec_type == "number":
        return _number_condition(accessor, op, value)
    if spec_type == "enum":
        return _enum_condition(key, accessor, op, value)
    if spec_type == "boolean" and key in COLLECTOR_SPECIFIC_FIELDS:
        # D-624: None (n/a or unknown) is neither true nor false.
        if op == "is_true":
            return lambda row: (v := accessor(row)) is not None and bool(v)
        return lambda row: (v := accessor(row)) is not None and not v
    if spec_type == "boolean":
        want = 1 if op == "is_true" else 0
        return lambda row: accessor(row) == want
    return _time_condition(accessor, op, parsed)


#: Fields that cost a classifier call: evaluated after the cheap column tests.
_COSTLY_FIELDS = ("pqc", "state")


def _combine(closures, match):
    if match == "all":
        return lambda row: all(c(row) for c in closures)
    return lambda row: any(c(row) for c in closures)


def compile_predicate(
    validated: ValidatedQuery,
    *,
    pqc_bucket: Callable[[tuple], str],
    geo_value: Callable[[tuple], str],
    collector_value: Callable[[tuple], str | None] = lambda row: None,
    kismet_type_value: Callable[[tuple], str | None] = lambda row: None,
    pmf_value: Callable[[tuple], str | None] = lambda row: None,
    mobile_value: Callable[[tuple], bool | None] = lambda row: None,
) -> Callable[[tuple], bool]:
    """Compile a validated tree to a pure predicate over one row's 20 fixed columns.

    ``pqc_bucket(row)`` and ``geo_value(row)`` are injected so this stays pure:
    ``geo_value`` returns a state code, a non-state kind, or ``GEO_VALUE_AMBIGUOUS``.
    ``collector_value(row)`` and ``kismet_type_value(row)`` (D-581) read the per-request
    preloads; ``kismet_type_value`` is None for an airodump row. ``pmf_value(row)`` and
    ``mobile_value(row)`` (D-611, D-621) return the field's value only when its state is
    ``value``, else None (n/a or unknown), which never matches (D-624).
    Inside a group the cheap column conditions run before pqc and state (cost order),
    and ``all`` / ``any`` short-circuit. No exception escapes for any row the 20
    columns can carry: every comparison is guarded on None.
    """
    accessors = _accessors(
        pqc_bucket, geo_value, collector_value, kismet_type_value, pmf_value, mobile_value
    )
    groups = []
    for gi, group in enumerate(validated.tree["groups"]):
        cheap, costly = [], []
        for ci, cond in enumerate(group["conditions"]):
            key = cond["field"]
            closure = _condition(
                key, accessors[key], cond["op"], cond, validated.times.get((gi, ci))
            )
            (costly if key in _COSTLY_FIELDS else cheap).append(closure)
        groups.append(_combine(cheap + costly, group["match"]))
    return _combine(groups, validated.tree["match"])


# --- the read-only connection (D-259) ---------------------------------------------

#: The SQL names of the per-request functions. The ``prowl_`` prefix is load-bearing:
#: ``queries`` already registers ``pqc_rank`` / ``geo_rank`` at arity 4, and SQLite
#: keys a function by (name, arity), so reusing the name at another arity is a trap.
PROWL_MATCH_SQL_NAME = "prowl_match"
PROWL_PQC_RANK_SQL_NAME = "prowl_pqc_rank"
PROWL_GEO_RANK_SQL_NAME = "prowl_geo_rank"
PROWL_COLLECTOR_RANK_SQL_NAME = "prowl_collector_rank"
PROWL_KISMET_TYPE_RANK_SQL_NAME = "prowl_kismet_type_rank"
PROWL_PMF_RANK_SQL_NAME = "prowl_pmf_rank"
PROWL_PMF_STATE_RANK_SQL_NAME = "prowl_pmf_state_rank"
PROWL_MOBILE_RANK_SQL_NAME = "prowl_mobile_rank"
PROWL_MOBILE_STATE_RANK_SQL_NAME = "prowl_mobile_state_rank"
PROWL_SPAN_RANK_SQL_NAME = "prowl_span_rank"
PROWL_SPAN_STATE_RANK_SQL_NAME = "prowl_span_state_rank"

_WRITE_ACTION_PREFIXES = (
    "SQLITE_INSERT",
    "SQLITE_UPDATE",
    "SQLITE_DELETE",
    "SQLITE_CREATE_",
    "SQLITE_DROP_",
    "SQLITE_ALTER_TABLE",
    "SQLITE_ATTACH",
    "SQLITE_DETACH",
    "SQLITE_REINDEX",
    "SQLITE_ANALYZE",
)
#: Every sqlite3 authorizer action code that writes or reshapes the database.
_WRITE_ACTIONS = frozenset(
    getattr(sqlite3, name)
    for name in dir(sqlite3)
    if name.startswith(_WRITE_ACTION_PREFIXES)
)


def _deny_writes(action, arg1, arg2, db_name, trigger):
    """The connection authorizer: deny every write; allow reads and pragma reads."""
    if action in _WRITE_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA and arg2 is not None:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


@contextlib.contextmanager
def _open_read_only(db):
    """``queries._open`` with a write-denying authorizer: read-only is engine-enforced."""
    with queries._open(db) as con:
        con.set_authorizer(_deny_writes)
        yield con


@contextlib.contextmanager
def _one_snapshot(con):
    """Hold ONE read transaction across every statement of a run (review WR-05).

    In sqlite3's legacy mode each SELECT is its own implicit transaction, so the
    session list, the classifiers built from it, the two counts and the page each saw
    their own snapshot. An ingest committing between them could hand a UDF a session id
    with no classifier (a ``KeyError`` surfacing as a 500) or make the counts and the
    page disagree. ``BEGIN`` (deferred) pins the snapshot at the first read; the
    authorizer allows it because a transaction statement writes nothing, and it is
    rolled back, never committed, because nothing was written.
    """
    con.execute("BEGIN")
    try:
        yield
    finally:
        if con.in_transaction:
            con.execute("ROLLBACK")


class QueryIntegrityError(Exception):
    """``prowl_match`` was handed a tree other than the validated one.

    Unreachable over HTTP: the statement binds ``validated.canonical`` and nothing else.
    It exists so the function can never evaluate an unvalidated string (T-10.1-18).
    """


# --- run_query ---------------------------------------------------------------------


def _row_dict(
    r, pqc_verdict, geo_verdict, err_fields, labels, collector_kind, kismet_type, collector_fields
):
    """One decorated result row (the ``networks_page`` row plus the session names).

    ``err_fields`` is the ``queries._err_fields`` dict: ``err_m`` with its basis (plan 26-06,
    XCK-03), the same derivation the network table serves.
    """
    row = {
        "bssid": r[1],
        "essid": r[3],
        "hidden": bool(r[4]),
        "channel": r[5],
        "band": r[6],
        "security_class": r[7],
        "best_power": r[8],
        "is_self": bool(r[9]),
        "first_seen_utc": r[10],
        "last_seen_utc": r[11],
        "est_lat": r[12],
        "est_lon": r[13],
        "est_method": r[14],
        "vendor": r[15],
        "locally_admin": bool(r[16]),
        "session_id": r[0],
        "session_key": r[2],
        # D-397/D-416: display name (label, else engine name)
        "session_name": queries.display_name(labels, r[2], r[20]),
        # D-581: collector family and Kismet device type, from per-request preloads.
        "collector_kind": collector_kind,
        "kismet_type": kismet_type,
        # Phase 25 (D-607, D-618): this row's own session's PMF, Mobile and span.
        "pmf": collector_fields.pmf(r[1]),
        "mobile": collector_fields.mobile(r[1]),
        "span_m": collector_fields.span(r[1]),
    }
    row.update(err_fields)
    row["pqc"] = pqc.row_view(pqc_verdict)
    row["geo"] = geo.row_view(geo_verdict)
    return row


# --- the disclosure pass (PAR-05, D-624, RESEARCH Pattern 3) ---------------------------

# Session-level reasons: the whole session cannot test the field (the default state of its
# per-session preload). Anything else unknown is row-level.
_DISCLOSURE_SESSION_REASONS = ("beacons_not_parsed", "pre_v3")
# Row-level reason order within a field (UI-SPEC 5b); then the collector order.
_DISCLOSURE_ROW_REASONS = (
    "no_beacon",
    "no_rsn_element",
    "undecoded",
    "no_location",
    "bad_box",
    "no_type",
)
_DISCLOSURE_COLLECTORS = ("airodump", "kismet")


def _fields_in_query_order(tree):
    """The collector-specific field keys a validated tree names, first appearance first."""
    seen = []
    for group in tree["groups"]:
        for cond in group["conditions"]:
            key = cond["field"]
            if key in COLLECTOR_SPECIFIC_FIELDS and key not in seen:
                seen.append(key)
    return seen


def _disclosure(con, validated, scope, families, kismet_types, collector_fields):
    """What a collector-specific condition could not test, or ``None`` (PAR-05, D-624).

    A SEPARATE pass over the per-session preloads the predicate reads and the scoped row
    population; it never calls the memoised, short-circuiting match predicate and never
    registers a UDF, so the answer cannot depend on evaluation order (Pattern 3). One literal
    SELECT per population, bound to the scope; the rest is dictionary work.

    Returns ``{"fields": [...], "segments": [...]}``. A segment is ``{field, scope, collector,
    reason, sessions, rows}``: ``scope`` "session" (the whole session cannot test the field;
    ``rows`` None) or "row" (some rows cannot). Session-level segments come first per field,
    then row-level ones. A count of an unknown that came from not being observed names its
    reason (D-624).
    """
    fields = _fields_in_query_order(validated.tree)
    if not fields:
        return None
    sessions = [
        r[0]
        for r in con.execute(
            "SELECT id FROM session WHERE (:scope IS NULL OR id IN (SELECT value"
            "\nFROM json_each(:scope))) ORDER BY id",
            {"scope": scope},
        )
    ]
    population = con.execute(
        "SELECT a.session_id, a.bssid FROM ap_session a"
        " WHERE (:scope IS NULL OR a.session_id IN (SELECT value"
        "\nFROM json_each(:scope)))"
        " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
        {"scope": scope},
    ).fetchall()

    def state_of(field, sid, bssid):
        """('value'|'na'|'unknown', reason) for one row, from the per-session preloads."""
        if field == "kismet_type":
            if families.get(sid) != "kismet":
                return "na", "airodump"
            if kismet_types.get(sid, {}).get(bssid) is None:
                return "unknown", "no_type"
            return "value", None
        cf = collector_fields.get(sid)
        if cf is None:
            return "value", None
        st = getattr(cf, field)(bssid)
        return st["state"], st["reason"]

    def session_level(field, sid):
        """The session-level reason that makes the whole session untestable, else None."""
        if field == "kismet_type":
            return "airodump" if families.get(sid) != "kismet" else None
        cf = collector_fields.get(sid)
        if cf is None:
            return None
        default = getattr(cf, "default_" + field)
        if default["state"] == "na":
            return default["reason"]
        if default["state"] == "unknown" and default["reason"] in _DISCLOSURE_SESSION_REASONS:
            return default["reason"]
        return None

    segments = []
    for field in fields:
        whole = {sid: session_level(field, sid) for sid in sessions}
        per_reason = {}
        for sid, reason in whole.items():
            if reason is not None:
                key = (families.get(sid, "airodump"), reason)
                per_reason.setdefault(key, set()).add(sid)
        session_order = ("airodump", *_DISCLOSURE_SESSION_REASONS)
        for (collector, reason), sids in sorted(
            per_reason.items(),
            key=lambda kv: (
                _DISCLOSURE_COLLECTORS.index(kv[0][0]),
                session_order.index(kv[0][1]) if kv[0][1] in session_order else 99,
            ),
        ):
            segments.append(
                {
                    "field": field,
                    "scope": "session",
                    "collector": collector,
                    "reason": reason,
                    "sessions": len(sids),
                    "rows": None,
                }
            )
        rows_by = {}
        for sid, bssid in population:
            if sid not in whole or whole[sid] is not None:
                continue
            state, reason = state_of(field, sid, bssid)
            if state != "unknown":
                continue
            key = (reason, families.get(sid, "airodump"))
            slot = rows_by.setdefault(key, [set(), 0])
            slot[0].add(sid)
            slot[1] += 1
        for (reason, collector), (sids, n) in sorted(
            rows_by.items(),
            key=lambda kv: (
                _DISCLOSURE_ROW_REASONS.index(kv[0][0])
                if kv[0][0] in _DISCLOSURE_ROW_REASONS
                else 99,
                _DISCLOSURE_COLLECTORS.index(kv[0][1]),
            ),
        ):
            segments.append(
                {
                    "field": field,
                    "scope": "row",
                    "collector": collector,
                    "reason": reason,
                    "sessions": len(sids),
                    "rows": n,
                }
            )
    return {"fields": fields, "segments": segments}


def _empty(limit, offset):
    return {
        "rows": [],
        "total": 0,
        "scope_total": 0,
        "limit": limit,
        "offset": offset,
        "disclosure": None,
    }


def _execute(db, raw_q, sort, direction, limit, offset, scope_ids=None):
    """Validate, register, and run the three literal statements. ``limit=-1`` is all.

    Every statement runs inside one read snapshot (``_one_snapshot``, review WR-05).
    ``scope_ids`` (None = every session) restricts all three statements through ONE
    bound JSON parameter read by ``json_each`` (D-278); it is never spliced into SQL.
    The guard's ``FROM`` follows a newline so each literal still has one `` FROM ``
    (the shared-FROM test counts spaces-delimited ones); SQL treats it as a space.
    """
    scope = None if scope_ids is None else json.dumps(sorted(int(i) for i in scope_ids))
    with _open_read_only(db) as con, _one_snapshot(con):
        if not queries._has_session_table(con):
            validate(raw_q, session_keys=frozenset())
            return _empty(limit, offset)
        keys = frozenset(r[0] for r in con.execute("SELECT session_key FROM session"))
        validated = validate(raw_q, session_keys=keys)
        session_ids = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
        # Classifiers are built BEFORE any statement and never inside a UDF: a query
        # issued while a statement runs is re-entrant, and costs one query per AP.
        pqc_verdicts = {}
        if "pqc" in validated.fields_used or sort in queries.PQC_SORT_KEYS:
            pqc_verdicts = {s: queries._pqc_classifier(con, s) for s in session_ids}
        geo_verdicts = {}
        if "state" in validated.fields_used or sort == "state":
            geo_verdicts = {s: queries._geo_classifier(con, s) for s in session_ids}
        # D-581: the collector family and each session's Kismet AP types, once, before
        # any statement runs (same re-entrancy rule as the classifiers above).
        families = queries.session_families(con)
        kismet_types = {s: queries._kismet_types_for(con, s) for s in session_ids}
        # Phase 25: PMF, Mobile and span per session, same before-any-statement rule.
        collector_fields = {s: queries._collector_fields_for(con, s) for s in session_ids}
        sid_at = ROW_INDEX["a.session_id"]

        def pqc_bucket(row):
            i = ROW_INDEX
            return pqc_verdicts[row[sid_at]](
                row[i["a.bssid"]],
                row[i["a.privacy_raw"]],
                row[i["a.cipher_raw"]],
                row[i["a.auth_raw"]],
            )["bucket"]

        def geo_value(row):
            i = ROW_INDEX
            try:
                v = geo_verdicts[row[sid_at]](
                    row[i["a.bssid"]],
                    row[i["a.est_lat"]],
                    row[i["a.est_lon"]],
                    row[i["a.est_method"]],
                )
            except queries.AmbiguousEstimateError:
                return GEO_VALUE_AMBIGUOUS
            return v["code"] if v["kind"] == "state" else v["kind"]

        def collector_value(row):
            return families.get(row[sid_at])

        def kismet_type_value(row):
            return kismet_types.get(row[sid_at], {}).get(row[ROW_INDEX["a.bssid"]])

        def _state_value(state):
            return state["value"] if state["state"] == "value" else None

        def pmf_value(row):
            fields = collector_fields.get(row[sid_at])
            return None if fields is None else _state_value(fields.pmf(row[ROW_INDEX["a.bssid"]]))

        def mobile_value(row):
            fields = collector_fields.get(row[sid_at])
            return (
                None if fields is None else _state_value(fields.mobile(row[ROW_INDEX["a.bssid"]]))
            )

        predicate = compile_predicate(
            validated,
            pqc_bucket=pqc_bucket,
            geo_value=geo_value,
            collector_value=collector_value,
            kismet_type_value=kismet_type_value,
            pmf_value=pmf_value,
            mobile_value=mobile_value,
        )
        memo = {}

        def prowl_match(q, *row):
            if q != validated.canonical:
                raise QueryIntegrityError("prowl_match saw an unvalidated tree")
            key = (row[sid_at], row[ROW_INDEX["a.bssid"]])
            if key not in memo:
                memo[key] = 1 if predicate(row) else 0
            return memo[key]

        def prowl_pqc_rank(session_id, bssid, privacy_raw, cipher_raw, auth_raw):
            verdict = pqc_verdicts[session_id](bssid, privacy_raw, cipher_raw, auth_raw)
            return pqc.ordinal(verdict)

        def prowl_geo_rank(session_id, bssid, est_lat, est_lon, est_method):
            try:
                return geo.rank(
                    geo_verdicts[session_id](bssid, est_lat, est_lon, est_method)
                )
            except queries.AmbiguousEstimateError:
                return queries.GEO_RANK_AMBIGUOUS

        def prowl_collector_rank(session_id):
            return queries.COLLECTOR_RANKS.get(
                families.get(session_id), queries.COLLECTOR_RANK_UNKNOWN
            )

        def prowl_kismet_type_rank(session_id, bssid):
            return kismet_types.get(session_id, {}).get(bssid)

        def _rank_of(method):
            """A (session_id, bssid) UDF over the per-session preloads (never queries)."""

            def rank(session_id, bssid):
                fields = collector_fields.get(session_id)
                return None if fields is None else getattr(fields, method)(bssid)

            return rank

        for name, method in (
            (PROWL_PMF_RANK_SQL_NAME, "pmf_rank"),
            (PROWL_PMF_STATE_RANK_SQL_NAME, "pmf_state_rank"),
            (PROWL_MOBILE_RANK_SQL_NAME, "mobile_rank"),
            (PROWL_MOBILE_STATE_RANK_SQL_NAME, "mobile_state_rank"),
        ):
            con.create_function(name, 2, _rank_of(method), deterministic=True)

        def prowl_span_rank(session_id, bssid):
            """Metres for a value state, else None (n/a and unknown sort last, both ways)."""
            fields = collector_fields.get(session_id)
            if fields is None:
                return None
            state = fields.span(bssid)
            return state["value"] if state["state"] == "value" else None

        def prowl_span_state_rank(session_id, bssid):
            fields = collector_fields.get(session_id)
            return None if fields is None else queries.STATE_RANKS.get(fields.span(bssid)["state"])

        con.create_function(PROWL_SPAN_RANK_SQL_NAME, 2, prowl_span_rank, deterministic=True)
        con.create_function(
            PROWL_SPAN_STATE_RANK_SQL_NAME, 2, prowl_span_state_rank, deterministic=True
        )
        con.create_function(PROWL_MATCH_SQL_NAME, 21, prowl_match, deterministic=True)
        con.create_function(
            PROWL_COLLECTOR_RANK_SQL_NAME, 1, prowl_collector_rank, deterministic=True
        )
        con.create_function(
            PROWL_KISMET_TYPE_RANK_SQL_NAME, 2, prowl_kismet_type_rank, deterministic=True
        )
        con.create_function(
            PROWL_PQC_RANK_SQL_NAME, 5, prowl_pqc_rank, deterministic=True
        )
        con.create_function(
            PROWL_GEO_RANK_SQL_NAME, 5, prowl_geo_rank, deterministic=True
        )
        scope_total = (
            con.execute(
                "SELECT count(*)"
                " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
                " JOIN session s ON s.id = a.session_id"
                " WHERE (:scope IS NULL OR a.session_id IN (SELECT value"
                "\nFROM json_each(:scope)))"
                " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
                {"scope": scope},
            ).fetchone()[0]
            or 0
        )
        total = (
            con.execute(
                "SELECT count(*)"
                " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
                " JOIN session s ON s.id = a.session_id"
                " WHERE prowl_match(:q, a.session_id, a.bssid, s.session_key,"
                " a.essid, a.hidden, a.channel, a.band, a.security_class,"
                " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
                " a.est_lat, a.est_lon, a.est_method, p.manufacturer,"
                " p.locally_admin, a.privacy_raw, a.cipher_raw, a.auth_raw)"
                " AND (:scope IS NULL OR a.session_id IN (SELECT value"
                "\nFROM json_each(:scope)))"
                " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')",
                {"q": validated.canonical, "scope": scope},
            ).fetchone()[0]
            or 0
        )
        page_params = {
            "q": validated.canonical,
            "sort": sort,
            "dir": direction,
            "limit": limit,
            "offset": offset,
            "scope": scope,
        }
        # D-423: the session sort follows the visible label. Two complete inline
        # literals (never a composed statement): the labelled one only when the
        # PROWL-owned session_label table exists, the engine-name one otherwise.
        if queries._has_session_label_table(con):
            page = con.execute(
                "SELECT a.session_id, a.bssid, s.session_key,"
                " a.essid, a.hidden, a.channel, a.band, a.security_class,"
                " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
                " a.est_lat, a.est_lon, a.est_method, p.manufacturer,"
                " p.locally_admin, a.privacy_raw, a.cipher_raw, a.auth_raw, s.name"
                " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
                " JOIN session s ON s.id = a.session_id"
                " LEFT JOIN session_label sl ON sl.session_key = s.session_key"
                " WHERE prowl_match(:q, a.session_id, a.bssid, s.session_key,"
                " a.essid, a.hidden, a.channel, a.band, a.security_class,"
                " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
                " a.est_lat, a.est_lon, a.est_method, p.manufacturer,"
                " p.locally_admin, a.privacy_raw, a.cipher_raw, a.auth_raw)"
                " AND (:scope IS NULL OR a.session_id IN (SELECT value"
                "\nFROM json_each(:scope)))"
                " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
                " ORDER BY"
                "   CASE WHEN :sort IS NOT 'state' THEN 0"
                "        WHEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method) IS NULL THEN 2"
                "        WHEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method) = '9:ambiguous' THEN 1"
                "        ELSE 0 END ASC,"
                "   CASE WHEN :sort = 'state' AND :dir = 'asc'"
                "        THEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method)"
                "        END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'state' AND :dir = 'desc'"
                "        THEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method)"
                "        END DESC NULLS LAST,"
                "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'asc'"
                "        THEN prowl_pqc_rank(a.session_id, a.bssid, a.privacy_raw,"
                "             a.cipher_raw, a.auth_raw)"
                "        END ASC NULLS LAST,"
                "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'desc'"
                "        THEN prowl_pqc_rank(a.session_id, a.bssid, a.privacy_raw,"
                "             a.cipher_raw, a.auth_raw)"
                "        END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'collector' AND :dir = 'asc'"
                "        THEN prowl_collector_rank(a.session_id) END ASC,"
                "   CASE WHEN :sort = 'collector' AND :dir = 'desc'"
                "        THEN prowl_collector_rank(a.session_id) END DESC,"
                "   CASE WHEN :sort = 'kismet_type' AND :dir = 'asc'"
                "        THEN prowl_kismet_type_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'kismet_type' AND :dir = 'desc'"
                "        THEN prowl_kismet_type_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf' AND :dir = 'asc'"
                "        THEN prowl_pmf_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf' AND :dir = 'desc'"
                "        THEN prowl_pmf_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf'"
                "        THEN prowl_pmf_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile' AND :dir = 'asc'"
                "        THEN prowl_mobile_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile' AND :dir = 'desc'"
                "        THEN prowl_mobile_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile'"
                "        THEN prowl_mobile_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m' AND :dir = 'asc'"
                "        THEN prowl_span_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m' AND :dir = 'desc'"
                "        THEN prowl_span_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m'"
                "        THEN prowl_span_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'session' AND :dir = 'asc' THEN coalesce(sl.label, s.name) END ASC,"
                "   CASE WHEN :sort = 'session' AND :dir = 'desc' THEN coalesce(sl.label, s.name) END DESC,"
                "   CASE WHEN :sort = 'essid' AND :dir = 'asc' THEN a.essid END ASC,"
                "   CASE WHEN :sort = 'essid' AND :dir = 'desc' THEN a.essid END DESC,"
                "   CASE WHEN :sort = 'bssid' AND :dir = 'asc' THEN a.bssid END ASC,"
                "   CASE WHEN :sort = 'bssid' AND :dir = 'desc' THEN a.bssid END DESC,"
                "   CASE WHEN :sort = 'security_class' AND :dir = 'asc'"
                "        THEN a.security_class END ASC,"
                "   CASE WHEN :sort = 'security_class' AND :dir = 'desc'"
                "        THEN a.security_class END DESC,"
                "   CASE WHEN :sort = 'band' AND :dir = 'asc' THEN a.band END ASC,"
                "   CASE WHEN :sort = 'band' AND :dir = 'desc' THEN a.band END DESC,"
                "   CASE WHEN :sort = 'channel' AND :dir = 'asc' THEN a.channel END ASC,"
                "   CASE WHEN :sort = 'channel' AND :dir = 'desc' THEN a.channel END DESC,"
                # D-301 (Phase 11): airodump's -1 is its no-reading sentinel, so it sorts with
                # NULL, last in both directions. Byte-identical in queries.networks_page and
                # query._execute (census: test_power_arm_is_identical_in_networks_page_and_...).
                "   CASE WHEN :sort = 'best_power' AND :dir = 'asc'"
                "        THEN nullif(a.best_power, -1) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'best_power' AND :dir = 'desc'"
                "        THEN nullif(a.best_power, -1) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'vendor' AND :dir = 'asc' THEN p.manufacturer END ASC,"
                "   CASE WHEN :sort = 'vendor' AND :dir = 'desc' THEN p.manufacturer END DESC,"
                "   CASE WHEN :sort = 'first_seen' AND :dir = 'asc'"
                "        THEN a.first_seen_utc END ASC,"
                "   CASE WHEN :sort = 'first_seen' AND :dir = 'desc'"
                "        THEN a.first_seen_utc END DESC,"
                "   CASE WHEN :sort = 'last_seen' AND :dir = 'asc'"
                "        THEN a.last_seen_utc END ASC,"
                "   CASE WHEN :sort = 'last_seen' AND :dir = 'desc'"
                "        THEN a.last_seen_utc END DESC,"
                "   a.session_id, a.bssid"
                " LIMIT :limit OFFSET :offset",
                page_params,
            ).fetchall()
        else:
            page = con.execute(
                "SELECT a.session_id, a.bssid, s.session_key,"
                " a.essid, a.hidden, a.channel, a.band, a.security_class,"
                " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
                " a.est_lat, a.est_lon, a.est_method, p.manufacturer,"
                " p.locally_admin, a.privacy_raw, a.cipher_raw, a.auth_raw, s.name"
                " FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
                " JOIN session s ON s.id = a.session_id"
                " WHERE prowl_match(:q, a.session_id, a.bssid, s.session_key,"
                " a.essid, a.hidden, a.channel, a.band, a.security_class,"
                " a.best_power, a.is_self, a.first_seen_utc, a.last_seen_utc,"
                " a.est_lat, a.est_lon, a.est_method, p.manufacturer,"
                " p.locally_admin, a.privacy_raw, a.cipher_raw, a.auth_raw)"
                " AND (:scope IS NULL OR a.session_id IN (SELECT value"
                "\nFROM json_each(:scope)))"
                " AND a.bssid NOT IN ('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"
                " ORDER BY"
                "   CASE WHEN :sort IS NOT 'state' THEN 0"
                "        WHEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method) IS NULL THEN 2"
                "        WHEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method) = '9:ambiguous' THEN 1"
                "        ELSE 0 END ASC,"
                "   CASE WHEN :sort = 'state' AND :dir = 'asc'"
                "        THEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method)"
                "        END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'state' AND :dir = 'desc'"
                "        THEN prowl_geo_rank(a.session_id, a.bssid, a.est_lat, a.est_lon,"
                "             a.est_method)"
                "        END DESC NULLS LAST,"
                "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'asc'"
                "        THEN prowl_pqc_rank(a.session_id, a.bssid, a.privacy_raw,"
                "             a.cipher_raw, a.auth_raw)"
                "        END ASC NULLS LAST,"
                "   CASE WHEN :sort IN ('pqc', 'pqc_bits', 'pqc_nist') AND :dir = 'desc'"
                "        THEN prowl_pqc_rank(a.session_id, a.bssid, a.privacy_raw,"
                "             a.cipher_raw, a.auth_raw)"
                "        END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'collector' AND :dir = 'asc'"
                "        THEN prowl_collector_rank(a.session_id) END ASC,"
                "   CASE WHEN :sort = 'collector' AND :dir = 'desc'"
                "        THEN prowl_collector_rank(a.session_id) END DESC,"
                "   CASE WHEN :sort = 'kismet_type' AND :dir = 'asc'"
                "        THEN prowl_kismet_type_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'kismet_type' AND :dir = 'desc'"
                "        THEN prowl_kismet_type_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf' AND :dir = 'asc'"
                "        THEN prowl_pmf_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf' AND :dir = 'desc'"
                "        THEN prowl_pmf_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'pmf'"
                "        THEN prowl_pmf_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile' AND :dir = 'asc'"
                "        THEN prowl_mobile_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile' AND :dir = 'desc'"
                "        THEN prowl_mobile_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'mobile'"
                "        THEN prowl_mobile_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m' AND :dir = 'asc'"
                "        THEN prowl_span_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m' AND :dir = 'desc'"
                "        THEN prowl_span_rank(a.session_id, a.bssid) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'span_m'"
                "        THEN prowl_span_state_rank(a.session_id, a.bssid) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'session' AND :dir = 'asc' THEN s.name END ASC,"
                "   CASE WHEN :sort = 'session' AND :dir = 'desc' THEN s.name END DESC,"
                "   CASE WHEN :sort = 'essid' AND :dir = 'asc' THEN a.essid END ASC,"
                "   CASE WHEN :sort = 'essid' AND :dir = 'desc' THEN a.essid END DESC,"
                "   CASE WHEN :sort = 'bssid' AND :dir = 'asc' THEN a.bssid END ASC,"
                "   CASE WHEN :sort = 'bssid' AND :dir = 'desc' THEN a.bssid END DESC,"
                "   CASE WHEN :sort = 'security_class' AND :dir = 'asc'"
                "        THEN a.security_class END ASC,"
                "   CASE WHEN :sort = 'security_class' AND :dir = 'desc'"
                "        THEN a.security_class END DESC,"
                "   CASE WHEN :sort = 'band' AND :dir = 'asc' THEN a.band END ASC,"
                "   CASE WHEN :sort = 'band' AND :dir = 'desc' THEN a.band END DESC,"
                "   CASE WHEN :sort = 'channel' AND :dir = 'asc' THEN a.channel END ASC,"
                "   CASE WHEN :sort = 'channel' AND :dir = 'desc' THEN a.channel END DESC,"
                # D-301 (Phase 11): airodump's -1 is its no-reading sentinel, so it sorts with
                # NULL, last in both directions. Byte-identical in queries.networks_page and
                # query._execute (census: test_power_arm_is_identical_in_networks_page_and_...).
                "   CASE WHEN :sort = 'best_power' AND :dir = 'asc'"
                "        THEN nullif(a.best_power, -1) END ASC NULLS LAST,"
                "   CASE WHEN :sort = 'best_power' AND :dir = 'desc'"
                "        THEN nullif(a.best_power, -1) END DESC NULLS LAST,"
                "   CASE WHEN :sort = 'vendor' AND :dir = 'asc' THEN p.manufacturer END ASC,"
                "   CASE WHEN :sort = 'vendor' AND :dir = 'desc' THEN p.manufacturer END DESC,"
                "   CASE WHEN :sort = 'first_seen' AND :dir = 'asc'"
                "        THEN a.first_seen_utc END ASC,"
                "   CASE WHEN :sort = 'first_seen' AND :dir = 'desc'"
                "        THEN a.first_seen_utc END DESC,"
                "   CASE WHEN :sort = 'last_seen' AND :dir = 'asc'"
                "        THEN a.last_seen_utc END ASC,"
                "   CASE WHEN :sort = 'last_seen' AND :dir = 'desc'"
                "        THEN a.last_seen_utc END DESC,"
                "   a.session_id, a.bssid"
                " LIMIT :limit OFFSET :offset",
                page_params,
            ).fetchall()
        labels = queries.session_labels(con)  # D-397/D-416: display name
        # Display classifiers: reuse the query's, build the rest lazily per session.
        shown_pqc = dict(pqc_verdicts)
        shown_geo = dict(geo_verdicts)
        rows = []
        radius_maps = {}
        for r in page:
            sid = r[0]
            if sid not in shown_pqc:
                shown_pqc[sid] = queries._pqc_classifier(con, sid)
            if sid not in shown_geo:
                shown_geo[sid] = queries._geo_classifier(con, sid)
            if r[14] == "native_peak":
                err_m = None
                # XCK-03 (plan 26-07): one prefetch per session seen, not a read per row.
                if sid not in radius_maps:
                    radius_maps[sid] = (
                        queries._native_radius_map(con, sid)
                        if families.get(sid) == "kismet"
                        else {}
                    )
                native_state = radius_maps[sid].get(r[1])
            else:
                err_m = queries.err_for_estimate(con, sid, r[1], r[14], r[12], r[13])
                native_state = None
            err_fields = queries._err_fields(r[14], r[12], families.get(sid), err_m, native_state)
            rows.append(
                _row_dict(
                    r,
                    shown_pqc[sid](r[1], r[17], r[18], r[19]),
                    shown_geo[sid](r[1], r[12], r[13], r[14]),
                    err_fields,
                    labels,
                    families.get(sid),
                    kismet_types.get(sid, {}).get(r[1]),
                    collector_fields[sid],
                )
            )
        disclosure = _disclosure(con, validated, scope, families, kismet_types, collector_fields)
    return {
        "rows": rows,
        "total": total,
        "scope_total": scope_total,
        "limit": limit,
        "offset": offset,
        "disclosure": disclosure,
    }


def run_query(
    db,
    raw_q,
    sort=QUERY_DEFAULT_SORT,
    direction=QUERY_DEFAULT_DIR,
    limit=queries.DEFAULT_PAGE_SIZE,
    offset=0,
):
    """Run one validated query over every session; return ``{rows, total, scope_total,
    limit, offset}``.

    Raises ``QueryRefusal`` before any statement runs. ``limit`` and ``offset`` are
    clamped here as ``networks_page`` clamps them (T-04-12); the route refuses first.
    May raise ``queries.AmbiguousEstimateError`` for a page row whose radius is
    ambiguous (D-268 mirrors ``networks_page``).
    """
    limit = max(1, min(int(limit), queries.MAX_PAGE_SIZE))
    offset = max(0, int(offset))
    return _execute(db, raw_q, sort, direction, limit, offset)


def export_rows(db, raw_q, sort=QUERY_DEFAULT_SORT, direction=QUERY_DEFAULT_DIR):
    """Run the query for the CSV export: EVERY matching row, plus the state-name map.

    The ONLY caller of ``_execute`` with ``limit=-1``; the HTTP ``limit`` stays 1..200
    and is never forwarded here. The same ``validate`` path as ``run_query`` runs first
    inside ``_execute``, so a refused query raises ``QueryRefusal`` and exports nothing.
    D-268 applies: an ambiguous radius refuses the export, as it refuses the page. Rows
    are materialised as a list inside the read-only connection scope, which is closed
    on return.
    """
    result = _execute(db, raw_q, sort, direction, limit=-1, offset=0)
    return {"rows": list(result["rows"]), "state_names": dict(geo.load().names)}


def _condition_sessions(cond):
    """The session keys one positive ``session`` condition names, else None."""
    if cond.get("field") != "session":
        return None
    if cond.get("op") == "is":
        return {cond["value"]}
    if cond.get("op") == "any_of":
        return set(cond["value"])
    return None


def tree_session_keys(tree):
    """The session keys every row matching ``tree`` must belong to, or None (D-278).

    ``tree`` already passed ``validate``. Pure: reads no database. Sound by
    construction: it may return None for a tree that does restrict sessions, but never a
    set smaller than the true restriction. ``session is_not`` never restricts. A group
    matching ``all`` intersects the sets its conditions contribute; a group matching
    ``any`` is the union, and only when EVERY condition contributes. The top level
    combines its groups the same way. The renderer intersects the result with the run
    scope and shows the "no sessions in scope" arm when that is empty.
    """

    def combine(sets, match):
        if match == "all":
            known = [x for x in sets if x is not None]
            if not known:
                return None
            out = set(known[0])
            for x in known[1:]:
                out &= x
            return out
        if not sets or any(x is None for x in sets):
            return None
        out = set()
        for x in sets:
            out |= x
        return out

    group_sets = [
        combine(
            [_condition_sessions(c) for c in g["conditions"]],
            g["match"],
        )
        for g in tree["groups"]
    ]
    result = combine(group_sets, tree["match"])
    return None if result is None else frozenset(result)


def referenced_session_keys(tree):
    """Every session key a query tree names, in any session condition (D-400, D-417).

    Pure. This is NOT ``tree_session_keys``: that returns the RESTRICTION set and so
    skips ``is_not`` and any-groups. A delete must list every query that would refuse
    afterwards, and an unknown key in ``is_not`` refuses just the same.
    """
    keys = set()
    for group in tree.get("groups", []):
        for cond in group.get("conditions", []):
            if cond.get("field") != "session":
                continue
            value = cond.get("value")
            if cond.get("op") in ("is", "is_not") and isinstance(value, str):
                keys.add(value)
            elif cond.get("op") == "any_of" and isinstance(value, list):
                keys.update(v for v in value if isinstance(v, str))
    return keys


def referenced_session_keys_text(raw):
    """:func:`referenced_session_keys` over stored query text; ``[]`` if it is not a tree (D-406)."""
    try:
        tree = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(tree, dict):
        return []
    groups = tree.get("groups")
    if not isinstance(groups, list) or not all(
        isinstance(g, dict) and isinstance(g.get("conditions", []), list) for g in groups
    ):
        return []
    try:
        return sorted(referenced_session_keys(tree))
    except (AttributeError, TypeError):
        return []


def report_rows(db, raw_q, sort, direction, scope_ids, cap):
    """Run one report query section over an explicit session scope (D-278, D-280, D-286).

    The only caller that passes a scope. ``scope_ids`` is never None: an empty scope must
    never widen to all sessions (a None raises ``TypeError``; ``[]`` yields total 0 and
    scope_total 0). ``cap`` must be an int >= 1. This does NOT go through ``run_query``
    (which clamps to 200); it asks ``_execute`` for ``cap`` rows from offset 0 and
    returns ``{rows, total, scope_total, state_names}`` where ``total`` is the uncapped N
    and ``scope_total`` the scoped denominator D. ``QueryRefusal`` and
    ``queries.AmbiguousEstimateError`` propagate; the renderer turns them into section
    refusals.
    """
    if scope_ids is None:
        raise TypeError("report_rows needs an explicit list of session ids")
    if not isinstance(cap, int) or isinstance(cap, bool) or cap < 1:
        raise ValueError("cap must be an int >= 1")
    result = _execute(
        db, raw_q, sort, direction, limit=cap, offset=0, scope_ids=list(scope_ids)
    )
    return {
        "rows": list(result["rows"]),
        "total": result["total"],
        "scope_total": result["scope_total"],
        "state_names": dict(geo.load().names),
        "disclosure": result["disclosure"],
    }


def fields_payload(db):
    """The allowlist the frontend renders, served by ``GET /query/fields`` (D-254, D-258).

    Read-only (through ``_open_read_only``). The live sessions come from ONE literal
    read; a database without a session table yields an empty session list. A result
    column is sortable exactly when its id is in ``QUERY_SORT_KEYS``.
    """
    with _open_read_only(db) as con:
        sessions = []
        if queries._has_session_table(con):
            labels = queries.session_labels(con)  # D-397/D-416: display name
            for key, name, start_utc, tz in con.execute(
                "SELECT session_key, name, start_utc, tz_offset_min"
                " FROM session ORDER BY ingested_utc, id"
            ):
                sessions.append(
                    {
                        "session_key": key,
                        "name": queries.display_name(labels, key, name),
                        "local_start": queries.local_start(start_utc, tz),
                    }
                )
        # Phase 17 (D-406): the builder's condition rows can say "Session deleted".
        deleted = queries.deleted_sessions(con)
    session_keys = [s["session_key"] for s in sessions]
    fields = []
    for spec in FIELDS.values():
        if spec.key == "state":
            values = list(state_vocabulary())
        elif spec.key == "session":
            values = session_keys
        elif spec.vocabulary is not None:
            values = list(spec.vocabulary)
        else:
            values = None
        fields.append(
            {"key": spec.key, "type": spec.type, "ops": list(spec.ops), "values": values}
        )
    return {
        "version": 1,
        "fields": fields,
        "sessions": sessions,
        "deleted_sessions": deleted,
        "state_names": dict(geo.load().names),
        "limits": {
            "max_groups": limits.MAX_GROUPS,
            "max_conditions": limits.MAX_CONDITIONS,
            "max_value_chars": limits.MAX_VALUE_CHARS,
            "max_query_bytes": limits.MAX_QUERY_BYTES,
            "max_name_chars": limits.MAX_NAME_CHARS,
        },
        "columns": [
            {"id": c, "sortable": c in QUERY_SORT_KEYS} for c in RESULT_COLUMNS
        ],
        "sort_keys": list(QUERY_SORT_KEYS),
        "default_sort": QUERY_DEFAULT_SORT,
        "default_dir": QUERY_DEFAULT_DIR,
    }
