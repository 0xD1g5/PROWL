"""Plan 25-10: PMF and Mobile as query fields, and the general never-match rule.

D-611 (pmf is an enum over field_state.PMF_VALUE_KEYS, no "unknown" option), D-621 (mobile
is a boolean), D-624 (generalises D-581: for every collector-specific field a row whose
value is n/a or unknown NEVER matches -- not for is, is_not, any_of, is_true or is_false).

Messages print counts only (no MAC, ESSID or coordinate); no MAC literal is written.
"""

import importlib.util
import json
import pathlib
import sys

import pytest

sys.path.insert(0, "tests")

from backend import field_state, query

REPO = pathlib.Path(__file__).resolve().parent.parent
QUERY_PY = REPO / "backend" / "query.py"

SESSIONS = frozenset({"a-session"})


def _cond(field, op, value=None):
    c = {"field": field, "op": op}
    if value is not None:
        c["value"] = value
    return c


def _tree(cond):
    return json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [cond]}]}
    )


# --- the field definitions ---------------------------------------------------------


def test_pmf_and_mobile_are_registered_after_kismet_type():
    keys = tuple(query.FIELDS)
    assert keys[-3:] == ("kismet_type", "pmf", "mobile")
    assert query.FIELDS["pmf"].type == "enum"
    assert query.FIELDS["pmf"].vocabulary == field_state.PMF_VALUE_KEYS
    assert "unknown" not in query.FIELDS["pmf"].vocabulary
    assert query.FIELDS["pmf"].ops == ("is", "is_not", "any_of")
    assert query.FIELDS["mobile"].type == "boolean"
    assert query.FIELDS["mobile"].ops == ("is_true", "is_false")


def test_collector_specific_fields_constant():
    assert query.COLLECTOR_SPECIFIC_FIELDS == ("kismet_type", "pmf", "mobile")
    for key in query.COLLECTOR_SPECIFIC_FIELDS:
        assert key in query.FIELDS


def test_unknown_pmf_value_is_refused():
    with pytest.raises(query.QueryRefusal):
        query.validate(_tree(_cond("pmf", "is", "unknown")), session_keys=SESSIONS)
    with pytest.raises(query.QueryRefusal):
        query.validate(_tree(_cond("pmf", "any_of", ["required", "nope"])), session_keys=SESSIONS)


# --- the never-match matrix ----------------------------------------------------------


def _operand(key, op):
    spec = query.FIELDS[key]
    if spec.type == "boolean":
        return None
    if op == "any_of":
        return [spec.vocabulary[0]]
    return spec.vocabulary[0]


def _untestable_predicate(mod, key, op):
    """A predicate over a row whose collector-specific accessor yields None."""
    validated = mod.validate(_tree(_cond(key, op, _operand(key, op))), session_keys=SESSIONS)
    return mod.compile_predicate(
        validated,
        pqc_bucket=lambda row: "unknown",
        geo_value=lambda row: "unknown",
        kismet_type_value=lambda row: None,
        pmf_value=lambda row: None,
        mobile_value=lambda row: None,
    )


def _matrix_failures(mod):
    bad = []
    for key in mod.COLLECTOR_SPECIFIC_FIELDS:
        for op in mod.FIELDS[key].ops:
            if _untestable_predicate(mod, key, op)(()):
                bad.append((key, op))
    return bad


def test_an_untestable_row_never_matches_any_operator():
    assert _matrix_failures(query) == []


def test_a_testable_row_still_matches():
    def pred(key, op, value, **accessors):
        validated = query.validate(_tree(_cond(key, op, value)), session_keys=SESSIONS)
        return query.compile_predicate(
            validated,
            pqc_bucket=lambda row: "unknown",
            geo_value=lambda row: "unknown",
            **accessors,
        )

    assert pred("pmf", "is", "required", pmf_value=lambda r: "required")(())
    assert pred("pmf", "is_not", "required", pmf_value=lambda r: "absent")(())
    assert not pred("pmf", "is_not", "required", pmf_value=lambda r: "required")(())
    assert pred("pmf", "any_of", ["capable", "absent"], pmf_value=lambda r: "absent")(())
    assert pred("mobile", "is_true", None, mobile_value=lambda r: True)(())
    assert not pred("mobile", "is_true", None, mobile_value=lambda r: False)(())
    assert pred("mobile", "is_false", None, mobile_value=lambda r: False)(())
    assert not pred("mobile", "is_false", None, mobile_value=lambda r: True)(())
    assert pred("kismet_type", "is_not", "Wi-Fi AP", kismet_type_value=lambda r: "Wi-Fi WDS")(())


def test_the_kismet_type_special_case_is_gone():
    src = QUERY_PY.read_text(encoding="utf-8")
    assert 'if key == "kismet_type" and op == "is_not"' not in src


def _scratch_copy(tmp_path, old, new):
    """Load a mutated COPY of backend/query.py under a scratch name (never the real file)."""
    src = QUERY_PY.read_text(encoding="utf-8")
    assert src.count(old) == 1, "the mutation target moved; update the test"
    path = tmp_path / "scratch_query_mutant.py"
    path.write_text(src.replace(old, new), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("scratch_query_mutant", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mutation_dropping_the_boolean_guard_fails_the_matrix(tmp_path):
    # Sanity: an unmutated scratch copy is green, so the red below comes from the mutation.
    clean = _scratch_copy(tmp_path, "PROWL_MATCH_SQL_NAME =", "PROWL_MATCH_SQL_NAME =")
    assert _matrix_failures(clean) == []
    mutant = _scratch_copy(
        tmp_path, "(v := accessor(row)) is not None and not v", "not accessor(row)"
    )
    assert ("mobile", "is_false") in _matrix_failures(mutant)


def test_mutation_dropping_the_enum_guard_fails_the_matrix(tmp_path):
    mutant = _scratch_copy(
        tmp_path, "(v := get(row)) is not None and v != value", "get(row) != value"
    )
    assert ("pmf", "is_not") in _matrix_failures(mutant)


# --- through the API, on real databases -----------------------------------------------


# --- span_m as a query sort key (Task 3) ----------------------------------------------------


def test_span_m_is_a_query_sort_key():
    assert "span_m" in query.QUERY_SORT_KEYS
    assert "span_m" in query.RESULT_COLUMNS


# --- saved views stored before this phase (D-630) --------------------------------------------

PRE_PHASE_25_HIDE = [
    "kismet_type",
    "bssid",
    "vendor",
    "pqc",
    "pqc_bits",
    "pqc_nist",
    "first_seen",
    "last_seen",
]


def test_a_view_stored_before_phase_25_still_validates_and_shows_the_new_columns():
    view = query.validate_view({"hide": PRE_PHASE_25_HIDE, "sort": "best_power", "dir": "desc"})
    assert view["hide"] == [c for c in query.RESULT_COLUMNS if c in PRE_PHASE_25_HIDE]
    visible = [c for c in query.RESULT_COLUMNS if c not in view["hide"]]
    assert {"pmf", "mobile", "span_m"} <= set(visible)


def test_a_view_may_sort_by_span_and_hide_the_new_columns():
    view = query.validate_view({"hide": ["pmf", "mobile", "span_m"], "sort": "span_m", "dir": "asc"})
    assert view["sort"] == "span_m"
