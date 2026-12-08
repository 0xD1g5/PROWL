"""Census: every collector-specific field has an n/a arm and an unknown arm (D-627, D-629).

Phase 25 gave each collector-dependent field three states: a value, "n/a" (the other
collector cannot capture it, D-584) and "unknown" (it could have, but the evidence is
absent). This census keeps those arms from eroding, in the style of
``tests/test_native_census.py`` (D-583, D-586): it finds every display or export site that
reads one of those fields and requires the site to name both arms, or to be pinned in
``SITES_PY`` / ``SITES_TS`` with a reason.

**Needles come from the coverage matrix, never a hand-copied list.**
``backend.field_coverage.COVERAGE`` rows whose source is ``airodump`` or ``kismet`` are
mapped to their wire name: the field after the model, the CSV column, the geojson property
or the report summary key. A row on a nested three-state model (``MobileState``,
``SpanState``, ``CardKismetAlerts``, ``Uptime``) names the row field that carries it
(``mobile``, ``span_m``, ``kismet_alerts``, ``uptime``). A row on a structurally
single-collector container (``CONTAINERS``) is not a needle: the container is only ever
rendered inside one collector's own block (D-629). PMF's coverage source is ``both``, so
it is not a needle; its unknown arm is enforced by the schema half (``PmfState``) and the
``pmf`` entries in ``PY_REQUIRED`` / ``TS_REQUIRED``.

**What it scans.**

* Python half (AST): ``backend/`` plus ``cli.py``; ``engine/`` is excluded; docstrings are
  skipped.
* TypeScript half (regex): ``frontend/src/**/*.ts(x)`` minus test sources, comments
  stripped with ``test_docs_drift._strip_ts_comments``.
* Schema half: the row models carry each collector-specific field as a structured
  three-state model, or declare it in ``LEGACY_ROW_FIELDS`` with a reason.

**Passing.** A site passes when its code (docstrings and comments removed) names an n/a
arm AND an unknown arm; otherwise it must be pinned with a reason. Reason prefixes:
``container:`` (rendered only inside one collector's own block), ``partition:`` (a
partition count such as "0.0% native" on an airodump card) and ``pass-through:`` (hands the
value on unrendered). Every discovery helper takes ``(relative path, source text)`` pairs,
so the planted and mutation controls feed scratch text through the same helpers and no real
module is edited (D-601). The one file this module writes outside ``tests/`` is the planted
``frontend/src/__parity_probe__.tmp.ts``, removed in ``finally``.
"""

import ast
import re

import pytest

from backend import field_coverage, schemas
from tests import codescan
from tests.test_docs_drift import _strip_ts_comments
from tests.test_native_census import (
    FRONTEND_SRC,
    _docstring_ids,
    _is_str,
    _scopes,
    _strip_docstring,
    _ts_declarations,
    _ts_site,
    frontend_sources,
    python_sources,
)

REPO = codescan.REPO
MODULE = codescan.MODULE_SCOPE
PROBE_NAME = "__parity_probe__.tmp.ts"

CONTAINER = "container:"
PARTITION = "partition:"
PASS = "pass-through:"
PREFIXES = (CONTAINER, PARTITION, PASS)

#: Models rendered only inside one collector's own block (D-629). A coverage row on one of
#: these is not a needle.
CONTAINERS: dict[str, str] = {
    "BeaconCounts": "airodump-only beacon parse tally, inside the ingest report's own block",
    "CardAlertItem": "one alert row, inside the Alerts stat's own detail",
    "CardKismetBlock": "the Kismet remainder block on a card, shown only for a Kismet card",
    "CardKismetRemainderRow": "a row of that Kismet-only block",
    "DbTotalsBlock": "database totals on the ingest report; the native total is a partition",
    "InterpolationBlock": "the airodump interpolation block, shown only for an airodump session",
    "KismetBlock": "the Kismet ingest block, shown only for a Kismet session",
    "KismetTypeRow": "a row of the Kismet ingest block's type table",
    "PositioningBlock": "positioning partition counts on a card",
    "SessionBlock": "the ingest report's session block; counts are partitions",
    "Summary": "the integrity summary; counts are partitions",
    "PqcAkm": "an IE field inside the PQC panel's own beacon arm",
    "PqcCipher": "an IE field inside the PQC panel's own beacon arm",
    "PqcVerdict": "an IE field inside the PQC panel's own beacon arm",
    "PqcFrames": "frame counts inside the PQC panel's own captured block",
    "PqcCaptured": "the PQC panel's own captured block",
    "PqcPosture": "posture buckets; the posture card states its own coverage",
    "UptimeReading": "a reading inside the Uptime fact's own table",
    "CardPositionCheckAp": "AP figures inside the cross-check's own value block on a Kismet card",
    "CardPositionCheckClients": "client figures inside the cross-check's own value block, served not shown",
    "CardPositionCheckConstants": "the locked thresholds inside the cross-check's own value block",
}

#: Models whose coverage rows name a field on a row model rather than themselves.
NESTED_STATE = ("MobileState", "SpanState", "CardKismetAlerts", "Uptime", "CardPositionCheck")

#: The row models that carry a collector-specific field directly.
ROW_MODELS = (
    "NetworkRow",
    "ApObservation",
    "ClientObservation",
    "CompareObservation",
    "SessionCard",
)

STATE_MODELS = {
    "pmf": "PmfState",
    "mobile": "MobileState",
    "span_m": "SpanState",
    "kismet_alerts": "CardKismetAlerts",
    "position_check": "CardPositionCheck",
    "uptime": "Uptime",
}

#: Row fields that keep their legacy shape, each with the reason it is not a state model.
LEGACY_ROW_FIELDS: dict[str, str] = {
    "kismet_type": (
        "an AP's Kismet type is a text label; a non-Kismet AP serves null and the row has no"
        " reason to carry (D-624)"
    ),
    "err_m": (
        "the interpolation radius is a number with null for 'none returned'; the tier line"
        " says why (D-571)"
    ),
    "airodump_restarts": (
        "a count with null for a Kismet card or an old session; every sink renders null as"
        " n/a or unknown from the card's collector_kind"
    ),
    "packets": (
        "a per-client packet count served null for a Kismet client; no surface renders it"
    ),
}

#: Needles that are not single-collector in COVERAGE but still need both arms at every site:
#: PMF's source is ``both``, yet a network with no decodable RSN element is unknown, never absent.
EXTRA_NEEDLES: dict[str, str] = {
    "pmf": "coverage source is both, but PmfState is three-state and a missing beacon is unknown",
}

#: Helpers that carry both arms themselves. ``test_arm_helpers_carry_both_arms`` checks each.
ARM_HELPERS_PY: dict[tuple[str, str], str] = {
    ("backend/report_export.py", "_state_cell"): "n/a sentence, unknown dash plus reason span",
}
_HELPER_RE = "|".join(rf"\b{re.escape(name)}\b" for (_p, name) in ARM_HELPERS_PY)
ARM_NA = re.compile(
    r"FieldStateValue|notCapturedText|not_captured_text|NOT_CAPTURED_\w+|data-not-captured"
    rf"|\bNA\b|\bna_row\b|NA_MARKER|csv_cell|\bna\(|not captured by|\ba_na\b|{_HELPER_RE}"
)
ARM_UNKNOWN = re.compile(
    r"UnknownValue|\bunknown\(|UNKNOWN_MARKER|csv_cell|data-unknown|unknown-reason"
    rf"|class=.reason.|\b[A-Z_]+_CAUSE\b|\bunknown on\b|NOT_PARSED|\bnotParsed\b|\b_delta\b|{_HELPER_RE}"
)


def _wire_name(key):
    kind, _, rest = key.partition(":")
    if kind == "schema":
        model, _, field = rest.partition(".")
        return model, field
    return None, rest.rsplit(":", 1)[-1]


def _nested_attribute_names(model):
    """Names of schema fields whose annotation is ``model``."""
    names = set()
    for obj in vars(schemas).values():
        fields = getattr(obj, "model_fields", None)
        if not isinstance(obj, type) or not fields:
            continue
        for name, info in fields.items():
            if re.search(rf"\b{model}\b", str(info.annotation)):
                names.add(name)
    return names


def needles():
    """``{wire name: set of COVERAGE keys it comes from}`` (D-627)."""
    found: dict[str, set[str]] = {}
    for key, (source, _note) in field_coverage.COVERAGE.items():
        if source not in ("airodump", "kismet"):
            continue
        model, field = _wire_name(key)
        if model in CONTAINERS:
            continue
        if model in NESTED_STATE:
            names = _nested_attribute_names(model)
        else:
            names = {field}
        for name in names:
            found.setdefault(name, set()).add(key)
    for name in EXTRA_NEEDLES:
        found.setdefault(name, set()).add("extra")
    return found


# --- Python half ---------------------------------------------------------------------


def _scope_needles(nodes, docstrings, names):
    found = set()
    for n in nodes:
        if _is_str(n) and id(n) not in docstrings and n.value in names:
            found.add(n.value)
        elif isinstance(n, ast.Attribute) and n.attr in names:
            found.add(n.attr)
        elif isinstance(n, ast.Name) and n.id in names:
            found.add(n.id)
        elif isinstance(n, ast.keyword) and n.arg in names:
            found.add(n.arg)
    return found


def python_sites(sources, names=None):
    """``{(relative path, qualname): {needles}}`` over ``(path, text)`` pairs."""
    names = frozenset(needles() if names is None else names)
    sites = {}
    for rel, text in sources:
        tree = ast.parse(text)
        docstrings = _docstring_ids(tree)
        for qual, _node, nodes in _scopes(tree):
            hits = _scope_needles(nodes, docstrings, names)
            if hits:
                sites[(rel, qual)] = hits
    return sites


def python_site_code(sources, names=None):
    """``{(path, qualname): code}`` with docstrings and comments removed."""
    names = frozenset(needles() if names is None else names)
    code = {}
    for rel, text in sources:
        tree = ast.parse(text)
        docstrings = _docstring_ids(tree)
        for qual, node, nodes in _scopes(tree):
            if not _scope_needles(nodes, docstrings, names):
                continue
            if qual == MODULE:
                parts = []
                for stmt in node.body:
                    if isinstance(stmt, codescan._SCOPE_NODES):
                        continue
                    if _scope_needles(list(ast.walk(stmt)), docstrings, names):
                        parts.append(ast.unparse(stmt))
                code[(rel, qual)] = "\n".join(parts)
            else:
                clone = ast.parse(ast.unparse(node)).body[0]
                _strip_docstring(clone)
                code[(rel, qual)] = ast.unparse(clone)
    return code


def has_both_arms(text, found=()):
    """Both arms; a site whose only needle is ``pmf`` needs the unknown arm alone, because
    both collectors capture PMF so there is no collector it is n/a for."""
    if set(found) == set(EXTRA_NEEDLES):
        return bool(ARM_UNKNOWN.search(text))
    return bool(ARM_NA.search(text)) and bool(ARM_UNKNOWN.search(text))


def declared(table, key):
    return table.get(key, "").startswith(PREFIXES)


def python_unhandled(sources, table, names=None):
    """Undeclared sites whose code lacks an n/a arm or an unknown arm."""
    sources = list(sources)
    sites = python_sites(sources, names)
    return sorted(
        key
        for key, text in python_site_code(sources, names).items()
        if not declared(table, key) and not has_both_arms(text, sites[key])
    )


# --- Schema half ---------------------------------------------------------------------


def schema_findings(models, state_names=STATE_MODELS, legacy=LEGACY_ROW_FIELDS):
    """Row-model fields that are collector-specific but neither structured nor declared.

    ``models`` is ``{model name: {field: annotation text}}``.
    """
    bad = []
    for model, fields in models.items():
        for field, annotation in fields.items():
            if field in state_names:
                if not re.search(rf"\b{state_names[field]}\b", annotation):
                    bad.append((model, field))
            elif field in needles() and field not in legacy:
                bad.append((model, field))
    return sorted(bad)


def row_model_annotations():
    out = {}
    for name in ROW_MODELS + ("CompareTestedAt",):
        model = getattr(schemas, name)
        out[name] = {f: str(i.annotation) for f, i in model.model_fields.items()}
    return out


# --- TypeScript half -----------------------------------------------------------------

TS_ARM_NA = re.compile(
    r"FieldStateValue|notCapturedText|NOT_CAPTURED_\w+|data-not-captured|\bNA\b|\bnaRow\b"
    r"|not captured by"
)
TS_ARM_UNKNOWN = re.compile(
    r"FieldStateValue|UnknownValue|\bunknown\(|\bUNKNOWN_\w+|data-unknown|unknown-reason"
    r"|\bunknown on\b|NOT_PARSED|\bnotParsed\b"
)


def _ts_needle_res(names):
    return {
        name: re.compile(rf"""(?:\?\.|\.)\b{re.escape(name)}\b|["']{re.escape(name)}["']""")
        for name in names
    }


def ts_findings(sources, names=None):
    """``[(path, qualname, needle)]`` for every needle read in ``(path, text)`` pairs."""
    res = _ts_needle_res(needles() if names is None else names)
    found = []
    for rel, text in sources:
        decls = _ts_declarations(text)
        for name, rx in res.items():
            for m in rx.finditer(text):
                qual, _span = _ts_site(decls, m.start())
                found.append((rel, qual, name))
    return sorted(set(found))


def ts_sites(sources, names=None):
    sites = {}
    for rel, qual, needle in ts_findings(sources, names):
        sites.setdefault((rel, qual), set()).add(needle)
    return sites


def ts_site_code(sources, names=None):
    res = _ts_needle_res(needles() if names is None else names)
    code = {}
    for rel, text in sources:
        decls = _ts_declarations(text)
        for rx in res.values():
            for m in rx.finditer(text):
                qual, span = _ts_site(decls, m.start())
                if span is None:
                    a = text.rfind("\n", 0, m.start()) + 1
                    b = text.find("\n", m.end())
                    piece = text[a : b if b != -1 else len(text)]
                else:
                    piece = text[span[0] : span[1]]
                key = (rel, qual)
                code[key] = code[key] + "\n" + piece if key in code else piece
    return code


def ts_has_arms(text, found=()):
    if set(found) == set(EXTRA_NEEDLES):
        return bool(TS_ARM_UNKNOWN.search(text))
    return bool(TS_ARM_NA.search(text)) and bool(TS_ARM_UNKNOWN.search(text))


def ts_unhandled(sources, table, names=None):
    sources = list(sources)
    sites = ts_sites(sources, names)
    return sorted(
        key
        for key, text in ts_site_code(sources, names).items()
        if not declared(table, key) and not ts_has_arms(text, sites[key])
    )


# --- pinned site tables --------------------------------------------------------------

_SCHEMA = (
    PASS + " a model definition; the schema half requires each collector-specific field to be"
    " a structured three-state model or a declared legacy field"
)
_SERVE = (
    PASS + " builds the served row or feature through the field_state builders; the shape is"
    " pinned by the schema half and the arms by the surface sites that render it"
)
_QUERY_ENGINE = (
    PASS + " query engine: a row whose field is n/a or unknown is untestable, is counted in the"
    " disclosure and is worded there with its own n/a and unknown arms (report_copy._disclosure_segment)"
)
_TABLE = (
    PASS + " a label, id or getter table; it renders nothing, the cell renderers it points to"
    " carry both arms and are required sites"
)
_KISMET_BLOCK = (
    CONTAINER + " inside the Kismet ingest or card block, which is drawn only for a Kismet session"
)
_ROW_FORWARD = (
    PASS + " forwards the served row field unrendered; the rendering site carries the arms"
)

#: (path, qualname) -> reason, for Python sites that read a collector-specific field and do
#: not themselves name an n/a arm and an unknown arm. Every entry is listed for operator review.
SITES_PY: dict[tuple[str, str], str] = {
    ("backend/crosscheck.py", MODULE): (
        PASS + " the DELETE_ORDER table name position_check; the writer names a side table,"
        " the card's arms live in queries._position_check_block"
    ),
    ("cli.py", "cmd_ingest"): (
        PASS + " hands the stored cross-check summary to the --json report unrendered;"
        " the card block carries the n/a and unknown arms"
    ),
    ("backend/app.py", "get_session_map"): _SERVE,
    ("backend/compare.py", MODULE): _TABLE,
    ("backend/compare.py", "_collector_differs_fields"): (
        PASS + " names which collector-only fields the drives disagree on; compare_copy words"
        " each as 'not captured by' or 'unknown on' (not_comparable_line)"
    ),
    ("backend/compare.py", "classify"): _SERVE,
    ("backend/compare_copy.py", MODULE): _TABLE,
    ("backend/models.py", "ClientSession"): (
        PASS + " ORM column definition; stored raw, every serving site states its arms"
    ),
    ("backend/models.py", "Session"): (
        PASS + " ORM column definition; stored raw, every serving site states its arms"
    ),
    ("backend/posture.py", MODULE): _TABLE,
    ("backend/report_render.py", MODULE): _TABLE,
    ("backend/queries.py", MODULE): _TABLE,
    ("backend/queries.py", "_native_radius_map"): (
        PASS + " prefetches the derived native radius per MAC; networks_page states the"
        " n/a and unknown arms around it (plan 26-06)"
    ),
    ("backend/queries.py", "_native_radius_state"): (
        PASS + " reads one native AP's derived radius; the serving row states the n/a arm"
        " for a collector that has none (plan 26-06)"
    ),
    ("backend/queries.py", "_kismet_card_block"): _KISMET_BLOCK,
    ("backend/queries.py", "_placeholder_detail"): _SERVE,
    ("backend/queries.py", "_presence_rows"): _SERVE,
    ("backend/queries.py", "map_features"): _SERVE,
    ("backend/queries.py", "network_detail"): _SERVE,
    ("backend/queries.py", "networks_page"): _SERVE,
    ("backend/queries.py", "session_card"): _SERVE,
    ("backend/security_explained.py", "KismetEvidence"): (
        PASS + " evidence tuple over stored Kismet strings; renders nothing"
    ),
    ("backend/security_explained.py", "explain_rows"): (
        PASS + " evidence predicate over stored airodump strings; renders nothing"
    ),
    ("backend/queries.py", "session_meta"): _ROW_FORWARD,
    ("backend/query.py", MODULE): _TABLE,
    ("backend/query.py", "_accessors"): _QUERY_ENGINE,
    ("backend/query.py", "_disclosure.session_level"): _QUERY_ENGINE,
    ("backend/query.py", "_disclosure.state_of"): _QUERY_ENGINE,
    ("backend/query.py", "_execute.mobile_value"): _QUERY_ENGINE,
    ("backend/query.py", "_execute.pmf_value"): _QUERY_ENGINE,
    ("backend/query.py", "_row_dict"): _SERVE,
    ("backend/query_export.py", MODULE): _TABLE,
    ("backend/report_copy.py", MODULE): _TABLE,
    ("backend/report_copy.py", "_disclosure_cause"): (
        PASS + " returns the cause vocabulary; _disclosure_segment prints 'not captured' or"
        " 'unknown (cause)' around it"
    ),
    ("backend/report_copy.py", "_remainder_by_type"): _KISMET_BLOCK,
    ("backend/report_export.py", MODULE): _TABLE,
    ("backend/report_posture.py", MODULE): _TABLE,
    ("backend/schemas.py", "ApObservation"): _SCHEMA,
    ("backend/schemas.py", "CardKismetRemainderRow"): _KISMET_BLOCK,
    ("backend/schemas.py", "ClientObservation"): _SCHEMA,
    ("backend/schemas.py", "CompareObservation"): _SCHEMA,
    ("backend/schemas.py", "KismetBlock"): _KISMET_BLOCK,
    ("backend/schemas.py", "KismetTypeRow"): _KISMET_BLOCK,
    ("backend/schemas.py", "NetworkRow"): _SCHEMA,
    ("backend/schemas.py", "PqcPosture"): _SCHEMA,
    ("backend/schemas.py", "SessionCard"): _SCHEMA,
    ("cli.py", "format_kismet_lines"): _KISMET_BLOCK,
    ("cli.py", "kismet_capture_warnings"): _KISMET_BLOCK,
    ("cli.py", "kismet_report_block"): _KISMET_BLOCK,
}

#: Open findings: real display gaps the census found. They are NOT exemptions. Each entry is
#: tracked so the build stays honest; fixing the surface makes the entry stale, which fails
#: ``test_known_gaps_are_still_real`` until the entry is removed.
# Empty since the 25-22 follow-up: the Restarts delta row now reads n/a for a Kismet side. The
# mechanism and its tests stay so a future census finding is tracked, never silently exempted.
KNOWN_GAPS: dict[tuple[str, str], str] = {}

PY_SITE_FLOOR = 49  # plan 25-22, measured 2026-10-20
PY_REQUIRED = (
    ("backend/query_export.py", "_pmf"),
    ("backend/query_export.py", "_pmf_label"),
    ("backend/query_export.py", "_kismet_type"),
    ("backend/query_export.py", "_mobile"),
    ("backend/query_export.py", "_span_m"),
    ("backend/report_export.py", "_cell_html"),
    ("backend/report_copy.py", "summary_rows"),
    ("backend/report_copy.py", "not_parsed_notice"),
    ("backend/report_posture.py", "pmf_card"),
    ("backend/compare_copy.py", "not_comparable_line"),
    ("backend/report_render.py", "_deltas_summary"),
)

_TS_TABLE = (
    PASS + " a label, id, sort or visibility table; it renders nothing, the cell and fact"
    " renderers carry both arms and are required sites"
)

SITES_TS: dict[tuple[str, str], str] = {
    ("frontend/src/api/types.ts", MODULE): PASS + " field type declarations; no branch",
    ("frontend/src/components/NetworkDetail.tsx", "FactStrip"): (
        PASS + " renders <TierLine> and <Uptime>; Uptime is its own three-state fact with a"
        " Kismet n/a arm (D-630)"
    ),
    ("frontend/src/components/PostureCard.tsx", "CARD_KEYS"): _TS_TABLE,
    ("frontend/src/format/collector.ts", "remainderByType"): _KISMET_BLOCK,
    ("frontend/src/map/features.ts", "readMap"): (
        PASS + " copies the served position_check_state, outlier count and connectors onto"
        " MapModel.outliers verbatim, state included; the legend arms it (plan 26-13)"
    ),
    ("frontend/src/format/compare.ts", "FIELD_WORDS"): _TS_TABLE,
    ("frontend/src/format/compare.ts", "causeOf"): (
        PASS + " returns the cause vocabulary; notComparableParts words 'not captured by' or"
        " 'unknown on' around it"
    ),
    ("frontend/src/format/query.ts", "DISCLOSURE_FIELD_PHRASE"): _TS_TABLE,
    ("frontend/src/format/query.ts", "FIELD_LABEL"): _TS_TABLE,
    ("frontend/src/format/query.ts", "disclosureCause"): (
        PASS + " returns the cause vocabulary; segmentTokens words 'not captured' or"
        " 'unknown (cause)' around it"
    ),
    ("frontend/src/format/query.ts", "valueLabel"): (
        PASS + " labels a PMF value key for the query picker; a value only, no state"
    ),
    ("frontend/src/format/queryState.ts", "QUERY_DEFAULT_HIDE"): _TS_TABLE,
    ("frontend/src/format/report.ts", "SORT_KIND"): _TS_TABLE,
    ("frontend/src/format/report.ts", "SUMMARY_ROW_LABELS"): _TS_TABLE,
    ("frontend/src/format/tableState.ts", "DEFAULT_HIDE"): _TS_TABLE,
    ("frontend/src/table/queryColumns.tsx", "QUERY_COLUMN_IDS"): _TS_TABLE,
    ("frontend/src/table/vocabulary.ts", "SORTABLE_IN_UI"): _TS_TABLE,
}

# Plan 26-12 lowered 31 -> 27: XCK-03 moved the last single-collector err_m coverage row to "both"
# (a native Kismet row now carries a radius), so err_m stopped being a needle and its arm-less
# TypeScript pass-through sites left the census (the 26-12 SUMMARY names them).
TS_SITE_FLOOR = 27
TS_REQUIRED = (
    ("frontend/src/table/columns.tsx", "networkColumns"),
    ("frontend/src/table/queryColumns.tsx", "NEW_COLUMNS"),
    ("frontend/src/components/SessionCard.tsx", "SessionCard"),
    ("frontend/src/components/NetworkDetail.tsx", "CollectorFacts"),
    ("frontend/src/components/MapPopup.tsx", "CollectorFacts"),
    ("frontend/src/components/CompareRowDetail.tsx", "ObservedFacts"),
    ("frontend/src/components/ClientsTable.tsx", "ClientMobile"),
    ("frontend/src/format/report.ts", "summaryRows"),
    ("frontend/src/format/posture.ts", "pmfCard"),
)


def _declarations(found, table, handled, half):
    """Two-way: an undeclared arm-less site fails, and so does a stale declaration.

    A declaration is stale when its site is gone, or when the site now names both arms (a
    reason that no longer explains anything).
    """
    unhandled = sorted(k for k in found if k not in table and k not in handled)
    stale = sorted(k for k in table if k not in found or k in handled)
    assert not unhandled, (
        f"{half}: collector-specific field sites with no n/a arm and unknown arm and no pinned"
        f" reason: {unhandled}. Give each both arms or pin it with a reason (D-627, D-629)."
    )
    assert not stale, (
        f"{half}: pinned declarations that no longer describe an arm-less site: {stale}."
        " Remove them (the site moved, or it now names both arms)."
    )


def _replace_source(sources, rel, old, new, count=1):
    out = []
    hit = False
    for path, text in sources:
        if path == rel:
            assert text.count(old) == count, f"{rel} no longer holds the mutation anchor"
            text = text.replace(old, new)
            hit = True
        out.append((path, text))
    assert hit, rel
    return out


# --- needles and declarations --------------------------------------------------------


def test_needles_come_from_the_coverage_rows():
    found = needles()
    for name in (
        "mobile",
        "span_m",
        "kismet_type",
        "kismet_alerts",
        "airodump_restarts",
        "uptime",
    ):
        assert name in found, name
    for name, keys in found.items():
        if name in EXTRA_NEEDLES:
            continue
        assert keys <= set(field_coverage.COVERAGE), name
        assert all(field_coverage.COVERAGE[k][0] in ("airodump", "kismet") for k in keys), name
    assert "pmf" in found and found["pmf"] == {"extra"}
    # a container model's rows are not needles: its fields are only ever drawn in its own block
    assert "gaps_used" not in found and "alert_class" not in found


def test_every_container_is_a_schema_model_with_coverage_rows():
    models = {
        k.split(":")[1].split(".")[0] for k in field_coverage.COVERAGE if k.startswith("schema:")
    }
    for name, reason in CONTAINERS.items():
        assert name in models and hasattr(schemas, name), name
        assert reason.strip(), name


def test_every_declaration_states_a_checkable_reason():
    for table in (SITES_PY, SITES_TS):
        for key, reason in table.items():
            assert reason.startswith(PREFIXES), key
            prefix = next(p for p in PREFIXES if reason.startswith(p))
            assert len(reason[len(prefix) :].split()) >= 5, key
    for key, reason in KNOWN_GAPS.items():
        assert reason.startswith("gap:") and len(reason.split()) >= 10, key
    for name, reason in LEGACY_ROW_FIELDS.items():
        assert len(reason.split()) >= 5, name


def test_delta_builder_orders_na_before_unknown():
    """``_deltas_summary`` names the n/a side and leaves the unknown arm to ``_delta``."""
    tree = ast.parse(dict(python_sources())["backend/report_render.py"])
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_delta")
    text = ast.unparse(fn)
    assert text.index("a_na is not None") < text.index("reason = 'unknown'")


def test_arm_helpers_carry_both_arms():
    sources = dict(python_sources())
    for rel, name in ARM_HELPERS_PY:
        tree = ast.parse(sources[rel])
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
        clone = ast.parse(ast.unparse(fn)).body[0]
        _strip_docstring(clone)
        text = ast.unparse(clone)
        assert ARM_NA.search(text.replace(name, "")), name
        assert ARM_UNKNOWN.search(text.replace(name, "")), name
    state = (FRONTEND_SRC / "components" / "FieldStateValue.tsx").read_text(encoding="utf-8")
    code = _strip_ts_comments(state)
    assert "notCapturedText" in code and "UnknownValue" in code


# --- schema half ----------------------------------------------------------------------


def test_row_models_type_collector_fields_as_three_state_models():
    assert schema_findings(row_model_annotations()) == []


def test_row_models_hold_each_state_field():
    ann = row_model_annotations()
    for model in ("NetworkRow", "ApObservation", "CompareObservation"):
        assert {"pmf", "mobile", "span_m"} <= set(ann[model]), model
    assert {"mobile", "span_m"} <= set(ann["ClientObservation"])
    assert "kismet_alerts" in ann["SessionCard"]
    for name, reason in LEGACY_ROW_FIELDS.items():
        assert reason.strip(), name
        assert any(name in fields for fields in ann.values()), name


def test_schema_half_reports_a_planted_bare_field():
    planted = {
        "PlantedRow": {
            "mobile": "bool | None",
            "span_m": "<class 'backend.schemas.SpanState'>",
            "kismet_type": "str | None",
            "pmf": "str",
            "kismet_alerts": "<class 'backend.schemas.CardKismetAlerts'>",
            "airodump_restarts": "int | None",
            "brand_new": "int",
        }
    }
    assert schema_findings(planted) == [("PlantedRow", "mobile"), ("PlantedRow", "pmf")]
    # a declared legacy field is accepted; an undeclared one is reported
    assert schema_findings(planted, legacy={}) == [
        ("PlantedRow", "airodump_restarts"),
        ("PlantedRow", "kismet_type"),
        ("PlantedRow", "mobile"),
        ("PlantedRow", "pmf"),
    ]


# --- Python half tests ----------------------------------------------------------------


def _python_handled(sources):
    sites = python_sites(sources)
    return {
        key for key, text in python_site_code(sources).items() if has_both_arms(text, sites[key])
    }


def test_python_declarations_equal_the_arm_less_sites():
    sources = python_sources()
    _declarations(
        python_sites(sources), {**SITES_PY, **KNOWN_GAPS}, _python_handled(sources), "Python"
    )


def test_every_python_site_has_both_arms():
    open_sites = python_unhandled(python_sources(), SITES_PY)
    assert [k for k in open_sites if k not in KNOWN_GAPS] == []


def test_a_stale_or_missing_declaration_fails_the_diff():
    found = {("a.py", "f"), ("a.py", "g")}
    table = {("a.py", "f"): PASS + " forwards the served field and renders nothing at all"}
    # g is arm-less and undeclared
    with pytest.raises(AssertionError, match="no pinned reason"):
        _declarations(found, table, set(), "planted")
    # f is declared but now names both arms: the reason is stale
    with pytest.raises(AssertionError, match="no longer describe"):
        _declarations(found, table, {("a.py", "f"), ("a.py", "g")}, "planted")
    # a declaration for a site that no longer exists is stale
    with pytest.raises(AssertionError, match="no longer describe"):
        _declarations({("a.py", "g")}, table, {("a.py", "g")}, "planted")
    _declarations(found, table, {("a.py", "g")}, "planted")


def test_known_gaps_are_still_real():
    """A gap is not an exemption: fixing the surface makes its entry stale and fails here."""
    open_sites = python_unhandled(python_sources(), SITES_PY)
    assert open_sites == sorted(KNOWN_GAPS), (
        "KNOWN_GAPS is out of step with the code; a fixed surface must leave the table."
    )


def test_python_half_is_not_vacuous():
    sources = python_sources()
    rels = {rel for rel, _t in sources}
    assert "cli.py" in rels and "backend/report_export.py" in rels
    assert not any(rel.startswith("engine/") for rel in rels)
    sites = python_sites(sources)
    assert len(sites) >= PY_SITE_FLOOR
    for member in PY_REQUIRED:
        assert member in sites, member
    assert set(SITES_PY).isdisjoint(KNOWN_GAPS)


_PLANTED_PY = '''
def bare(row):
    return str(row["mobile"])


def wrapped(row):
    return csv_cell(row["mobile"], bool)


def kismet_only(row):
    return row["kismet_type"] if row["kismet_type"] is not None else UNKNOWN_MARKER


def pmf_plain(row):
    return row["pmf"]


def pmf_state(row):
    return unknown("no_beacon") if row["pmf"] is None else row["pmf"]


def documented(row):
    """mobile and span_m, in prose only."""
    return row
'''


def test_the_python_census_reports_planted_sites():
    planted = [("backend/planted.py", _PLANTED_PY)]
    sites = python_sites(planted)
    assert set(sites) == {
        ("backend/planted.py", q)
        for q in ("bare", "wrapped", "kismet_only", "pmf_plain", "pmf_state")
    }, sites
    assert python_unhandled(planted, {}) == [
        ("backend/planted.py", "bare"),
        ("backend/planted.py", "kismet_only"),
        ("backend/planted.py", "pmf_plain"),
    ]
    # a pinned reason silences the arm check, never the two-way diff
    pinned = {("backend/planted.py", "bare"): f"{PASS} planted control with a reason"}
    assert ("backend/planted.py", "bare") not in python_unhandled(planted, pinned)
    # a reason that does not start with a known prefix does not silence it
    loose = {("backend/planted.py", "bare"): "because"}
    assert ("backend/planted.py", "bare") in python_unhandled(planted, loose)


def test_mutation_query_export_kismet_type_without_its_na_arm_is_reported():
    """D-601: scratch text, no real module edited."""
    mutated = _replace_source(
        python_sources(),
        "backend/query_export.py",
        '    if kind == "airodump":\n        return field_state.NA_MARKER\n',
        "",
        count=1,
    )
    assert ("backend/query_export.py", "_kismet_type") in python_unhandled(
        mutated, {**SITES_PY, **KNOWN_GAPS}
    )


def test_mutation_summary_deltas_without_their_na_arms_are_reported():
    """Restarts, GPS fixes and GPS gaps all hand their n/a side to ``_delta`` (a_na / b_na)."""
    sources = python_sources()
    text = dict(sources)["backend/report_render.py"]
    stripped = re.sub(r"^ +[ab]_na=.*\n", "", text, flags=re.MULTILINE)
    assert text.count("_na=") - stripped.count("_na=") == 6  # three rows, two sides each
    mutated = [(r, stripped if r == "backend/report_render.py" else t) for r, t in sources]
    assert ("backend/report_render.py", "_deltas_summary") in python_unhandled(
        mutated, {**SITES_PY, **KNOWN_GAPS}
    )


def test_gps_deltas_share_the_summary_rows_route_decision():
    """The delta rows and the summary rows both ask ``field_state.has_no_route``."""
    sources = dict(python_sources())
    render = sources["backend/report_render.py"]
    copy_text = sources["backend/report_copy.py"]
    tree = ast.parse(render)
    summary = next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_deltas_summary"
    )
    code = ast.unparse(summary)
    assert code.count("a_na=_no_route(ca)") == 2 and code.count("b_na=_no_route(cb)") == 2
    assert "field_state.has_no_route(card)" in copy_text
    assert "field_state.has_no_route(card)" in render


def test_mutation_new_serving_site_is_undeclared():
    sources = python_sources()
    text = dict(sources)["backend/report_export.py"]
    mutated = _replace_source(
        sources,
        "backend/report_export.py",
        text,
        text + '\n\ndef _planted(row):\n    return str(row["span_m"])\n',
    )
    assert ("backend/report_export.py", "_planted") in python_unhandled(
        mutated, {**SITES_PY, **KNOWN_GAPS}
    )


# --- TypeScript half tests ------------------------------------------------------------


def test_ts_declarations_equal_the_arm_less_sites():
    sources = frontend_sources()
    sites = ts_sites(sources)
    handled = {
        key for key, text in ts_site_code(sources).items() if ts_has_arms(text, sites[key])
    }
    _declarations(sites, SITES_TS, handled, "TypeScript")


def test_every_ts_site_has_both_arms():
    assert ts_unhandled(frontend_sources(), SITES_TS) == []


def test_ts_half_is_not_vacuous():
    sources = frontend_sources()
    rels = {rel for rel, _t in sources}
    assert not any(".test." in rel or "/test/" in rel for rel in rels)
    sites = ts_sites(sources)
    assert len(sites) >= TS_SITE_FLOOR
    for member in TS_REQUIRED:
        assert member in sites, member


def test_ts_census_reports_a_planted_bare_read():
    bare = (
        "export function bareMobile(r: Row): string {\n"
        "  return String(r.mobile);\n"
        "}\n"
    )
    wrapped = (
        "export function wrapped(r: Row) {\n"
        "  return <FieldStateValue state={r.mobile} variant={\"cell\"} />;\n"
        "}\n"
    )
    sources = [("frontend/src/b.ts", bare), ("frontend/src/w.tsx", wrapped)]
    assert ts_unhandled(sources, {}) == [("frontend/src/b.ts", "bareMobile")]


def test_mutation_client_mobile_without_field_state_value_is_reported():
    mutated = _replace_source(
        frontend_sources(),
        "frontend/src/components/ClientsTable.tsx",
        "<FieldStateValue\n      state={client.mobile}",
        "<BareValue\n      state={client.mobile}",
    )
    assert ("frontend/src/components/ClientsTable.tsx", "ClientMobile") in ts_unhandled(
        mutated, SITES_TS
    )


def test_mutation_network_columns_without_field_state_value_is_reported():
    sources = frontend_sources()
    text = dict(sources)["frontend/src/table/columns.tsx"]
    # the table holds several cells, so one cell going bare is hidden by the others' arms (the
    # census is per declaration); remove every arm token to prove the site can fail
    bare = TS_ARM_UNKNOWN.sub("Bare", TS_ARM_NA.sub("Bare", text))
    assert bare != text
    mutated = _replace_source(sources, "frontend/src/table/columns.tsx", text, bare)
    assert ("frontend/src/table/columns.tsx", "networkColumns") in ts_unhandled(mutated, SITES_TS)


def test_the_ts_census_would_see_a_planted_probe_file():
    """A probe written inside frontend/src is reported; it is removed in ``finally``."""
    probe = FRONTEND_SRC / PROBE_NAME
    rel = probe.relative_to(REPO).as_posix()
    try:
        probe.write_text(
            "// parity-census positive control, removed in a finally block\n"
            "export function probeMobile(r: { mobile: unknown }): string {\n"
            "  return String(r.mobile);\n"
            "}\n"
            "export function probeSpan(r: { span_m: unknown }): string {\n"
            "  return String(r.span_m);\n"
            "}\n",
            encoding="utf-8",
        )
        sources = frontend_sources()
        assert rel in {r for r, _t in sources}, "frontend_sources() did not enumerate the probe"
        found = {(q, n) for r, q, n in ts_findings(sources) if r == rel}
        assert found == {("probeMobile", "mobile"), ("probeSpan", "span_m")}, found
        assert [k for k in ts_unhandled(sources, SITES_TS) if k[0] == rel] == [
            (rel, "probeMobile"),
            (rel, "probeSpan"),
        ]
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists(), f"the positive control left {probe} behind"
