"""Census: every position-method switch site handles ``native_peak`` explicitly (D-586).

Phase 23 gave the ``ap.est_method`` vocabulary a third value, ``native_peak`` (Kismet's
own GPS fix at the strongest packet), and ``sighting.pos_source`` a fourth, ``native``.
Every place that branches on either must say what a native position is: never measured,
never interpolated, never "not located" (NAT-01, roadmap SC-3). A site that relies on its
unknown-method fallback for ``native_peak`` is the bug this census exists to catch.

**What it scans.**

* Python half (AST): ``backend/`` plus ``cli.py`` from ``codescan.source_files()``.
  ``engine/`` is excluded: it WRITES the vocabulary, it does not switch on it.
* TypeScript half (regex): ``frontend/src/**/*.ts(x)`` minus test sources, comments
  stripped with ``test_docs_drift._strip_ts_comments`` (imported, never copied).

**Why aliases and derived-tier sites are included.** About half of the switch points are
second-order (RESEARCH Switch-Site Inventory): they compare a module alias
(``_TRACK_METHOD``, ``TIER_OF_METHOD``, ``OBSERVATION_RANK``) or a derived tier word
(``MarkerKind``, ``pct_none``, ``has_track``) rather than a method literal. A census that
greps only for the three literals would miss ``_choose_observation`` and the cluster rule
that once made every all-native cluster read as "estimated".

**Python needles** (kept explicit; a change here is a change to the census):

1. a non-docstring ``ast.Constant`` equal to a member of ``METHOD_LITERALS``;
2. a Load of a module-level alias: a Name assigned a method literal, or a Name assigned a
   dict literal whose keys include a method literal. A bare ``Name`` counts in the file
   that binds it; an ``Attribute`` whose ``attr`` is an alias name counts in any file
   (``query.TIER_OF_METHOD`` read from ``report_export``);
3. a non-docstring ``ast.Constant`` equal to ``"pct_none"``;
4. an ``"interp"`` constant used as a dict key or subscript slice (the positioning tier
   dicts). A ``"none"`` key alone is not a needle, so ``SECURITY_RANK["none"]`` is not a
   site (operator decision 2026-10-17, refinement 4);
5. a non-docstring string constant holding a ``pos_source`` comparison
   (``pos_source = 'track' | 'interp' | 'none' | 'native'``);
6. a ``has_track`` read (subscript key, attribute or name Load) in a scope that also
   reads a positioning count key (``POSITIONING_KEYS``).

**TypeScript needles:** the method literals, and the derived-kind comparisons
``.kind === / !== "measured" | "interpolated" | "other" | "not-located"``,
``SOLID_KINDS``, ``Record<MarkerKind``, ``tally.``, ``pct_none``, ``has_track`` and a
``case "measured" | "interpolated" | "native" | "other" | "not-located":`` switch arm
(so ``map.ts::legendRow`` is seen; operator decision 2026-10-17, refinement 3). Two
pass-through needles find the ``<TierLine`` call sites and ``est_method`` forwarding.
Trailing ``//`` comments survive the strip on purpose (operator resolution 4): a site they
create is over-reported, which is the safe direction, and is pinned with that reason.

**Adding a site consciously.** A new switch point fails the two-way diff until it is
added to ``SITES_PY`` / ``SITES_TS`` with a one-line reason. A reason starting
``pass-through:`` declares a site that only forwards the method (or reads a tier for a
reason other than labelling it); every other site's code (docstrings and comments
removed) must name ``native`` itself, or an alias bound to ``native_peak``. A site whose
ONLY needle is ``has_track`` may instead hold the Kismet collector check
(``collector_kind == "kismet"``, ``!= "kismet"``, ``isKismet``): native placement needs no
route, so the family arm IS its native arm (D-574, Pitfall 4; operator decision
2026-10-17, refinement 1). A ``has_track`` site with neither still fails.

Every discovery helper takes an iterable of ``(relative path, source text)`` pairs, so
the planted and mutation checks feed scratch text through the same helpers and no real
module is edited (D-601). The one file this module writes outside ``tests/`` is the
planted ``frontend/src/__native_probe__.tmp.ts``, removed in ``finally``.
"""

import ast
import re

from tests import codescan
from tests.test_docs_drift import _is_test_source, _strip_ts_comments

REPO = codescan.REPO
MODULE = codescan.MODULE_SCOPE

METHOD_LITERALS = frozenset({"strongest_sighting", "strongest_interp", "native_peak"})
NATIVE_METHOD = "native_peak"
PASS = "pass-through:"

POSITIONING_KEYS = frozenset(
    {
        "track",
        "interp",
        "none",
        "native",
        "pct_track",
        "pct_interp",
        "pct_none",
        "pct_native",
        "sightings_located",
        "located",
        "percent_located",
    }
)
_POS_SOURCE_RE = re.compile(r"pos_source\s*=\s*'(?:track|interp|none|native)'")


# --- Python half ---------------------------------------------------------------------


def python_sources():
    """``(relative path, text)`` for every backend/ file and cli.py, engine excluded."""
    out = []
    for path in codescan.source_files():
        rel = path.relative_to(REPO).as_posix()
        if rel == "cli.py" or rel.startswith("backend/"):
            out.append((rel, path.read_text(encoding="utf-8")))
    return out


def _docstring_ids(tree):
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                skip.add(id(body[0].value))
    return skip


def _is_str(node, values=None):
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and (values is None or node.value in values)
    )


def module_aliases(tree):
    """``{name: frozenset(method literals it binds)}`` for module-level aliases."""
    aliases = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            targets, value = stmt.targets, stmt.value
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets, value = [stmt.target], stmt.value
        else:
            continue
        bound = set()
        if _is_str(value, METHOD_LITERALS):
            bound.add(value.value)
        elif isinstance(value, ast.Dict):
            bound |= {k.value for k in value.keys if _is_str(k, METHOD_LITERALS)}
        if bound:
            for target in targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = frozenset(bound)
    return aliases


def all_aliases(sources):
    """``{(relative path, alias name): bound literals}`` across ``sources``."""
    found = {}
    for rel, text in sources:
        for name, bound in module_aliases(ast.parse(text)).items():
            found[(rel, name)] = bound
    return found


def _key_constants(node):
    """String constants used as a dict key or a subscript slice anywhere under ``node``."""
    keys = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Dict):
            keys += [k for k in sub.keys if _is_str(k)]
        elif isinstance(sub, ast.Subscript) and _is_str(sub.slice):
            keys.append(sub.slice)
    return keys


def _scopes(tree):
    """``[(qualname, scope node, [own nodes])]``; nested scopes are dotted.

    A nested ``def`` / ``class`` body belongs to the nested scope, never to the enclosing
    one (its decorators stay outside), so every node is attributed to exactly one
    innermost scope. Module level is ``codescan.MODULE_SCOPE``.
    """
    out = []

    def visit(stmts, qual, scope_node):
        own, nested = [], []

        def walk(node):
            if isinstance(node, codescan._SCOPE_NODES):
                for decorator in node.decorator_list:
                    walk(decorator)
                nested.append(node)
                return
            own.append(node)
            for child in ast.iter_child_nodes(node):
                walk(child)

        for stmt in stmts:
            walk(stmt)
        out.append((qual, scope_node, own))
        for node in nested:
            visit(node.body, node.name if qual == MODULE else f"{qual}.{node.name}", node)

    visit(tree.body, MODULE, tree)
    return out


def _scope_findings(rel, nodes, docstrings, local_aliases, attr_aliases):
    """The needle names a scope's own nodes trip (empty when it is not a site)."""
    found = set()
    keys = []
    for n in nodes:
        if isinstance(n, ast.Dict):
            keys += [k.value for k in n.keys if _is_str(k)]
        elif isinstance(n, ast.Subscript) and _is_str(n.slice):
            keys.append(n.slice.value)
    has_track = False
    for n in nodes:
        if _is_str(n) and id(n) not in docstrings:
            if n.value in METHOD_LITERALS:
                found.add(f"literal:{n.value}")
            if n.value == "pct_none":
                found.add("pct_none")
            if _POS_SOURCE_RE.search(n.value):
                found.add("pos_source")
            if n.value == "has_track":
                has_track = True
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id in local_aliases:
                found.add(f"alias:{n.id}")
            if n.id == "has_track":
                has_track = True
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
            if n.attr in attr_aliases:
                found.add(f"alias:{n.attr}")
            if n.attr == "has_track":
                has_track = True
    if "interp" in keys:
        # the positioning tier dict; a "none" key alone is not a needle, so
        # SECURITY_RANK["none"] is not a site
        found.add("tier_dict")
    if has_track and POSITIONING_KEYS & set(keys):
        found.add("has_track")
    return found


def python_sites(sources):
    """``{(relative path, qualname): {needles}}`` over ``(path, text)`` pairs."""
    sources = list(sources)
    aliases = all_aliases(sources)
    attr_aliases = {name for (_rel, name) in aliases}
    sites = {}
    for rel, text in sources:
        tree = ast.parse(text)
        docstrings = _docstring_ids(tree)
        local = {name for (r, name) in aliases if r == rel}
        for qual, _node, nodes in _scopes(tree):
            hits = _scope_findings(rel, nodes, docstrings, local, attr_aliases)
            if hits:
                sites[(rel, qual)] = hits
    return sites


def _strip_docstring(node):
    body = getattr(node, "body", None)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and _is_str(body[0].value)
    ):
        node.body = body[1:] or [ast.Pass()]
    for child in ast.walk(node):
        if child is not node and isinstance(child, codescan._SCOPE_NODES + (ast.Module,)):
            _strip_docstring(child)


def python_site_code(sources):
    """``{(path, qualname): code}`` with docstrings and comments removed.

    A function or class scope is its whole unparsed node. Module scope is the top-level
    statements that hold a needle (not the whole module, which would always mention
    native somewhere).
    """
    sources = list(sources)
    aliases = all_aliases(sources)
    attr_aliases = {name for (_rel, name) in aliases}
    code = {}
    for rel, text in sources:
        tree = ast.parse(text)
        docstrings = _docstring_ids(tree)
        local = {name for (r, name) in aliases if r == rel}
        for qual, node, nodes in _scopes(tree):
            if not _scope_findings(rel, nodes, docstrings, local, attr_aliases):
                continue
            if qual == MODULE:
                parts = []
                for stmt in node.body:
                    if isinstance(stmt, codescan._SCOPE_NODES):
                        continue
                    own = list(ast.walk(stmt))
                    if _scope_findings(rel, own, docstrings, local, attr_aliases):
                        parts.append(ast.unparse(stmt))
                code[(rel, qual)] = "\n".join(parts)
            else:
                clone = ast.parse(ast.unparse(node)).body[0]
                _strip_docstring(clone)
                code[(rel, qual)] = ast.unparse(clone)
    return code


def native_aliases(sources):
    """Alias names bound to ``native_peak`` ALONE (a site naming one handles native).

    A dict alias over every method (``TIER_OF_METHOD``, ``OBSERVATION_RANK``) does not
    count: reading it proves nothing about what the site does with the tier it gets back,
    so a pure lookup through one is pinned as a pass-through instead, and the dict's own
    module-level statement is the site that must name ``native_peak``.
    """
    return {
        name
        for (_r, name), bound in all_aliases(sources).items()
        if bound == frozenset({NATIVE_METHOD})
    }


def handles_native(text, native_names):
    return "native" in text or any(re.search(rf"\b{re.escape(n)}\b", text) for n in native_names)


#: The Kismet collector check (D-574, Pitfall 4) accepted at has_track-only sites.
KISMET_CHECK_RE = re.compile(
    r"""[!=]==?\s*["']kismet["']|["']kismet["']\s*[!=]==?|\bisKismet\b"""
)
HAS_TRACK_ONLY = frozenset({"has_track"})


def site_is_handled(text, needles, native_names):
    """Native named (or a native alias), or, at a has_track-only site, the Kismet check."""
    if handles_native(text, native_names):
        return True
    return set(needles) == HAS_TRACK_ONLY and bool(KISMET_CHECK_RE.search(text))


def python_unhandled(sources, sites_table):
    """Non-pass-through sites whose code never names native."""
    sources = list(sources)
    code = python_site_code(sources)
    sites = python_sites(sources)
    names = native_aliases(sources)
    return sorted(
        key
        for key, text in code.items()
        if not sites_table.get(key, "").startswith(PASS)
        and not site_is_handled(text, sites[key], names)
    )


def python_pos_source_rule(sources):
    """Scopes that read the ``"pct_none"`` constant but never ``"pct_native"``."""
    bad = []
    for rel, text in sources:
        tree = ast.parse(text)
        docstrings = _docstring_ids(tree)
        for qual, _node, nodes in _scopes(tree):
            consts = {n.value for n in nodes if _is_str(n) and id(n) not in docstrings}
            if "pct_none" in consts and "pct_native" not in consts:
                bad.append((rel, qual))
    return sorted(bad)


# --- TypeScript half -----------------------------------------------------------------

FRONTEND_SRC = REPO / "frontend" / "src"
PROBE_NAME = "__native_probe__.tmp.ts"

#: Needle family 1: the method literals.
TS_LITERAL_RE = re.compile(r"""["'](strongest_sighting|strongest_interp|native_peak)["']""")
#: Needle family 2: derived-kind comparisons and tier tallies.
TS_DERIVED = {
    "kind_compare": re.compile(r'\.kind\s*[!=]==\s*"(?:measured|interpolated|other|not-located)"'),
    "SOLID_KINDS": re.compile(r"\bSOLID_KINDS\b"),
    "Record<MarkerKind": re.compile(r"Record<MarkerKind\b"),
    "tally.": re.compile(r"\btally\."),
    "pct_none": re.compile(r"\bpct_none\b"),
    "has_track": re.compile(r"\bhas_track\b"),
    "case_kind": re.compile(r'case\s+"(?:measured|interpolated|native|other|not-located)"\s*:'),
}
#: Pass-through family: TierLine call sites and est_method property forwarding.
TS_PASS = {
    "<TierLine": re.compile(r"<TierLine\b"),
    "est_method_forward": re.compile(r"\best_method:\s*[\w.]+\.est_method\b"),
}
#: TS aliases bound to the native tier: naming one handles native (its definition does).
TS_NATIVE_ALIASES = ("SOLID_KINDS",)

_TS_FUNCTION_RE = re.compile(r"\b(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*[<(]")
_TS_CONST_RE = re.compile(r"\b(?:export\s+)?(?:const|let)\s+(\w+)\s*(?::[^=;]+?)?=(?!=|>)")
_TS_FUNC_VALUE_RE = re.compile(
    r"\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*(?::[^=]+?)?=>|\w+\s*=>|<[^>]*>\s*\(|"
    r"(?:React\.)?(?:useCallback|useMemo|memo|forwardRef)\b)"
)
_TS_METHOD_RE = re.compile(
    r"^[ \t]*(?:async\s+)?(?!if\b|for\b|while\b|switch\b|catch\b|return\b|function\b)(\w+)\s*\([^()]*\)\s*(?::\s*[^{;=]+)?\{",
    re.MULTILINE,
)


def frontend_sources():
    """``(relative path, comment-stripped text)`` for every non-test .ts / .tsx file."""
    out = []
    for ext in ("*.ts", "*.tsx"):
        for path in sorted(FRONTEND_SRC.rglob(ext)):
            if not _is_test_source(path):
                rel = path.relative_to(REPO).as_posix()
                out.append((rel, _strip_ts_comments(path.read_text(encoding="utf-8"))))
    return sorted(out)


def _ts_declarations(text):
    """``[(start, end, name, is_function)]`` spans of the declarations in ``text``.

    Brace depth decides the span: a ``function`` or method runs from its name to the
    brace that closes its body; a ``const`` / ``let`` runs to the first ``;`` at its own
    depth or to the brace that closes the block it sits in. A ``const`` counts as a scope
    when it is module level or its value is a function (an arrow, ``function``, or a
    ``useCallback`` / ``useMemo`` / ``memo`` / ``forwardRef`` wrapper).
    """
    depth = [0] * (len(text) + 1)
    d = 0
    for i, ch in enumerate(text):
        depth[i] = d
        if ch == "{":
            d += 1
        elif ch == "}":
            d -= 1
    depth[len(text)] = d

    def close_of_body(brace):
        """One past the ``}`` matching the ``{`` at ``brace``."""
        if brace < 0 or brace >= len(text) or text[brace] != "{":
            return len(text)
        base = depth[brace]
        j = brace + 1
        while j < len(text) and not (text[j] == "}" and depth[j] == base + 1):
            j += 1
        return j + 1

    def body_brace_after_params(paren):
        """The body ``{`` after the parameter list opening at ``paren``.

        Parentheses are matched first, so a destructured ``({ a, b }: Props)`` parameter
        is never mistaken for the body.
        """
        if paren < 0:
            return -1
        n = 0
        j = paren
        while j < len(text):
            if text[j] == "(":
                n += 1
            elif text[j] == ")":
                n -= 1
                if n == 0:
                    break
            j += 1
        return text.find("{", j)

    def end_of_statement(start):
        base = depth[start]
        j = start
        while j < len(text):
            if text[j] == ";" and depth[j] == base:
                return j + 1
            if text[j] == "}" and depth[j] == base and base > 0:
                return j
            j += 1
        return len(text)

    decls = []
    for m in _TS_FUNCTION_RE.finditer(text):
        brace = body_brace_after_params(text.find("(", m.start(1)))
        decls.append((m.start(), close_of_body(brace), m.group(1), True))
    for m in _TS_METHOD_RE.finditer(text):
        decls.append((m.start(1), close_of_body(m.end() - 1), m.group(1), True))
    for m in _TS_CONST_RE.finditer(text):
        is_fn = bool(_TS_FUNC_VALUE_RE.match(text, m.end()))
        if is_fn or depth[m.start()] == 0:
            decls.append((m.start(), end_of_statement(m.start()), m.group(1), is_fn))
    return sorted(decls)


def _ts_site(decls, pos):
    """``(qualname, (start, end))`` of the declarations enclosing ``pos``, dotted."""
    chain = [d for d in decls if d[0] <= pos < d[1]]
    if not chain:
        return MODULE, None
    return ".".join(d[2] for d in chain), (chain[-1][0], chain[-1][1])


def ts_findings(sources):
    """``[(path, qualname, needle)]`` for every needle hit in ``(path, text)`` pairs."""
    found = []
    for rel, text in sources:
        decls = _ts_declarations(text)
        families = [("literal", TS_LITERAL_RE), *TS_DERIVED.items(), *TS_PASS.items()]
        for name, rx in families:
            for m in rx.finditer(text):
                qual, _span = _ts_site(decls, m.start())
                label = f"literal:{m.group(1)}" if name == "literal" else name
                found.append((rel, qual, label))
    return sorted(set(found))


def ts_sites(sources):
    """``{(path, qualname): {needles}}``."""
    sites = {}
    for rel, qual, needle in ts_findings(sources):
        sites.setdefault((rel, qual), set()).add(needle)
    return sites


def ts_site_code(sources):
    """``{(path, qualname): text of the innermost enclosing declaration}``.

    Module level (no enclosing declaration) is the matched line itself.
    """
    code = {}
    for rel, text in sources:
        decls = _ts_declarations(text)
        families = [TS_LITERAL_RE, *TS_DERIVED.values(), *TS_PASS.values()]
        for rx in families:
            for m in rx.finditer(text):
                qual, span = _ts_site(decls, m.start())
                if span is None:
                    a = text.rfind("\n", 0, m.start()) + 1
                    b = text.find("\n", m.end())
                    piece = text[a : b if b != -1 else len(text)]
                else:
                    piece = text[span[0] : span[1]]
                key = (rel, qual)
                code[key] = code.get(key, "") + "\n" + piece if key in code else piece
    return code


def ts_unhandled(sources, sites_table):
    """Non-pass-through TS sites whose enclosing text never names native."""
    sources = list(sources)
    code = ts_site_code(sources)
    sites = ts_sites(sources)
    return sorted(
        key
        for key, text in code.items()
        if not sites_table.get(key, "").startswith(PASS)
        and not site_is_handled(text, sites[key], TS_NATIVE_ALIASES)
    )


def ts_pos_source_rule(sources):
    """TS functions (innermost declaration) that read ``pct_none`` but not ``pct_native``."""
    bad = set()
    for rel, text in sources:
        decls = _ts_declarations(text)
        for m in TS_DERIVED["pct_none"].finditer(text):
            qual, span = _ts_site(decls, m.start())
            body = text if span is None else text[span[0] : span[1]]
            if not re.search(r"\bpct_native\b", body):
                bad.add((rel, qual))
    return sorted(bad)


# --- pinned site tables ----------------------------------------------------------------

#: (path, qualname) -> how native is handled there, or ``pass-through: why``.
SITES_PY: dict[tuple[str, str], str] = {
    ("backend/app.py", "_reference_box"): (
        "native_peak features take the widened native union box (D-591)"
    ),
    ("backend/compare.py", MODULE): (
        "_NATIVE_METHOD and OBSERVATION_RANK's explicit native_peak key (rank 1, D-579)"
    ),
    ("backend/compare.py", "_choose_observation"): (
        "pass-through: a pure OBSERVATION_RANK lookup; the native_peak key in that dict is"
        " the arm, checked at compare.py module level"
    ),
    ("backend/compare.py", "_coverage_verdict"): (
        "explicit _NATIVE_METHOD arm: a native position is a placed point (D-582)"
    ),
    ("backend/compare_copy.py", "row_reason"): (
        "covered at a native Kismet position (D-582, Python twin of compare.ts rowReason)"
    ),
    ("backend/ingest_service.py", "ingest_confined_folder"): (
        "silent-log sum adds counts['native'] (RESEARCH B15)"
    ),
    ("backend/queries.py", "_empty_summary"): "native and pct_native zero tiers",
    ("backend/queries.py", "_geo_classifier"): (
        "interp radii read for decide; the nested decide holds the native_peak arm"
    ),
    ("backend/queries.py", "_geo_classifier.decide"): (
        "native_peak arm first, before the has_track gate (D-572, Pitfall 4); its position"
        " error is ceil(derived radius), plan 26-06 (D-59)"
    ),
    ("backend/queries.py", "err_for_estimate"): (
        "native_peak returns the cross-check's derived radius (plan 26-06, XCK-03,"
        " superseding D-571); strongest_sighting still returns None (D-61)"
    ),
    ("backend/queries.py", "_err_fields"): (
        "explicit native_peak arm: the stored cross-check's radius and basis (plan 26-06, XCK-03)"
    ),
    ("backend/queries.py", "network_detail"): (
        "native_peak observation reads its derived radius by primary key (plan 26-06, XCK-03)"
    ),
    ("backend/queries.py", "networks_page"): (
        "native_peak rows read the radius from one per-session prefetch (plan 26-06, TBL-06)"
    ),
    ("backend/query.py", "_execute"): (
        "native_peak result rows read their derived radius and basis (plan 26-06, XCK-03)"
    ),
    ("backend/queries.py", "map_features"): (
        "counts only pos_source = 'none'; native rows are located and never counted as"
        " unlocated (operator decision 2026-10-17); native_peak rows read the one per-session"
        " radius prefetch (plan 26-07, XCK-03)"
    ),
    ("backend/queries.py", "_presence_rows"): (
        "native_peak observations read the per-session radius prefetch and skip the interp"
        " lookup (plan 26-07, XCK-03); classification is unchanged (D-582)"
    ),
    ("backend/queries.py", "native_bounds"): "reads the pos_source = 'native' box (D-591)",
    ("backend/queries.py", "positioning"): "located = track + interp + native (B11)",
    ("backend/queries.py", "summary"): "sum(pos_source = 'native') and pct_native (B12)",
    ("backend/query.py", MODULE): "TIER_OF_METHOD['native_peak'] = 'native' (B1)",
    ("backend/query.py", "_tier"): (
        "pass-through: a pure TIER_OF_METHOD lookup; its native_peak key is the arm,"
        " checked at query.py module level"
    ),
    ("backend/query_export.py", "_tier"): (
        "pass-through: a pure query.TIER_OF_METHOD lookup; its native_peak key is the arm,"
        " checked at query.py module level"
    ),
    ("backend/report_copy.py", "summary_rows"): "tier split names pct_native (B13)",
    ("backend/report_export.py", "_tier_text"): (
        "explicit native tier arm: glyph and word, no radius (D-571)"
    ),
    ("backend/report_render.py", "_located"): (
        "has_track gate skips Kismet: native placement needs no route (D-574, Pitfall 4)"
    ),
    ("cli.py", "cmd_ingest"): "silent-log sum adds counts['native'] (RESEARCH B15)",
    ("cli.py", "database_native_totals"): "sum(pos_source = 'native') DB total",
    ("cli.py", "format_report"): "prints the native tier beside track, interp and none",
    ("cli.py", "session_position_counts"): "native and pct_native beside the three tiers",
}

#: Measured floors (plan 24-22: measured 24 Python sites, 27 TypeScript sites).
PY_SITE_FLOOR = 24  # plan 24-22: measured
TS_SITE_FLOOR = 27  # plan 24-22: measured

PY_REQUIRED = (
    ("backend/queries.py", "_geo_classifier.decide"),
    ("backend/compare.py", "_choose_observation"),
    ("backend/compare.py", "_coverage_verdict"),
    ("backend/report_export.py", "_tier_text"),
)

_TIERLINE_PASS = (
    "pass-through: renders <TierLine>, which takes its word and glyph from tierText"
)

SITES_TS: dict[tuple[str, str], str] = {
    ("frontend/src/api/types.ts", MODULE): (
        "pass-through: field type declarations of has_track and pct_none; no branch"
    ),
    ("frontend/src/components/ComparePopupBlock.tsx", "ComparePopupBlock"): _TIERLINE_PASS,
    ("frontend/src/components/CompareRowDetail.tsx", "CompareRowDetail"): _TIERLINE_PASS,
    ("frontend/src/components/MapLegend.tsx", "MapLegend"): (
        "native CountRow from tally.native (F8)"
    ),
    ("frontend/src/components/MapPopup.tsx", "MapPopup"): _TIERLINE_PASS,
    ("frontend/src/components/NetworkDetail.tsx", "FactStrip"): _TIERLINE_PASS,
    ("frontend/src/components/SessionCard.tsx", "SessionCard"): (
        "has_track gates are airodump-only via isKismet (D-574, Pitfall 4)"
    ),
    ("frontend/src/components/TierLine.tsx", "TierLine"): (
        "pass-through: its only branch adds the radius to interpolated; native has none"
        " (D-571) and its word and glyph come from tierText (operator decision 2026-10-17)"
    ),
    ("frontend/src/format/collector.ts", "tierSplitTitle"): "tier split names pct_native",
    ("frontend/src/format/compare.ts", "rowReason"): (
        "covered at a native Kismet position (D-582)"
    ),
    ("frontend/src/format/geo.ts", "basisClause"): "a native Kismet position (D-572)",
    ("frontend/src/format/geo.ts", "stateCell"): (
        "native exempt from the error-not-returned doubt sentence (F5)"
    ),
    ("frontend/src/format/map.ts", "legendRow"): "case native legend row (F7)",
    ("frontend/src/format/networkDetail.ts", "probesCell"): (
        "pass-through: tally. is the probe tally, not a position tier"
    ),
    ("frontend/src/format/networkDetail.ts", "tierText"): (
        "native_peak arm: word native, own glyph, D-571 title (F2)"
    ),
    ("frontend/src/format/report.ts", "summaryRows"): (
        "has_track gates branch on the kismet collector (D-576, Pitfall 4)"
    ),
    ("frontend/src/format/report.ts", "tierSplitTitle"): "tier split names pct_native",
    ("frontend/src/map/RouteMapCanvas.tsx", MODULE): (
        "pass-through: the SOLID_KINDS import line"
    ),
    ("frontend/src/map/RouteMapCanvas.tsx", "RouteMapCanvas.addMarkers"): (
        "SOLID_KINDS draw pass and tierGroup: native drawn with measured (F11)"
    ),
    ("frontend/src/map/cluster.ts", MODULE): "pass-through: the SOLID_KINDS import line",
    ("frontend/src/map/cluster.ts", "clusterSummary"): (
        "SOLID_KINDS: an all-native cluster stays solid (D-594, F10)"
    ),
    ("frontend/src/map/compareFeatures.ts", "adapt"): (
        "pass-through: forwards est_method to the map feature; no branch"
    ),
    ("frontend/src/map/features.ts", MODULE): (
        "pass-through: the tally field's type; readMap fills it"
    ),
    ("frontend/src/map/features.ts", "readMap"): "tally has a native: 0 slot (F9)",
    ("frontend/src/map/markerStyle.ts", "SOLID_KINDS"): (
        "the solid set is measured and native (D-570, D-594)"
    ),
    ("frontend/src/map/markerStyle.ts", "markerStyle"): (
        "native_peak arm: solid dot, no circle (D-570, D-571)"
    ),
    ("frontend/src/table/queryColumns.tsx", "NEW_COLUMNS"): _TIERLINE_PASS,
}

TS_REQUIRED = (
    ("frontend/src/map/markerStyle.ts", "markerStyle"),
    ("frontend/src/format/networkDetail.ts", "tierText"),
    ("frontend/src/format/map.ts", "legendRow"),
    ("frontend/src/map/cluster.ts", "clusterSummary"),
    ("frontend/src/format/geo.ts", "basisClause"),
)


def _two_way(found, table, half):
    undeclared = sorted(set(found) - set(table))
    stale = sorted(set(table) - set(found))
    assert not undeclared, (
        f"{half}: new position-method switch sites not in the pinned table: {undeclared}."
        " Give each an explicit native arm and add it with a reason (D-586)."
    )
    assert not stale, (
        f"{half}: pinned sites no longer found: {stale}. The table describes code that"
        " moved or was removed; update it."
    )


# --- Python half tests -----------------------------------------------------------------


def test_python_sites_equal_the_pinned_table():
    _two_way(python_sites(python_sources()), SITES_PY, "Python")


def test_every_python_site_handles_native():
    assert python_unhandled(python_sources(), SITES_PY) == []


def test_python_reads_of_pct_none_also_read_pct_native():
    assert python_pos_source_rule(python_sources()) == []


def test_python_half_is_not_vacuous():
    sources = python_sources()
    rels = {rel for rel, _t in sources}
    assert "cli.py" in rels and "backend/queries.py" in rels
    assert not any(rel.startswith("engine/") for rel in rels)
    assert sum(len(t) for _r, t in sources) > 0
    sites = python_sites(sources)
    assert len(sites) >= PY_SITE_FLOOR
    for member in PY_REQUIRED:
        assert member in sites, member
    aliases = all_aliases(sources)
    assert ("backend/query.py", "TIER_OF_METHOD") in aliases
    assert NATIVE_METHOD in aliases[("backend/query.py", "TIER_OF_METHOD")]
    assert "_NATIVE_METHOD" in native_aliases(sources)
    for key, reason in {**SITES_PY, **SITES_TS}.items():
        assert reason.strip() and reason.strip() != PASS, key


_PLANTED_PY = '''
_M = "strongest_sighting"


def bare(row):
    return row["est_method"] == "strongest_interp"


def via_alias(row):
    return row["est_method"] == _M


def documented(row):
    """strongest_sighting and native_peak, in prose only."""
    return row


def split(p):
    return f"{p['pct_none']} unlocated"


def gate_plain(card):
    return card["located"] if card["has_track"] else None


def gate_kismet(card):
    if not card["has_track"] and card.get("collector_kind") != "kismet":
        return None
    return card["located"]
'''


def test_the_python_census_reports_planted_sites():
    """(a) bare literal, (b) alias-only, (c) docstring-only, (d) pct_none without
    pct_native, and the has_track negative and positive controls (refinement 1)."""
    planted = [("backend/planted.py", _PLANTED_PY)]
    sites = python_sites(planted)
    assert set(sites) == {
        ("backend/planted.py", q)
        for q in (MODULE, "bare", "via_alias", "split", "gate_plain", "gate_kismet")
    }, sites
    assert sites[("backend/planted.py", "via_alias")] == {"alias:_M"}
    assert ("backend/planted.py", "documented") not in sites
    assert python_unhandled(planted, {}) == sorted(
        ("backend/planted.py", q) for q in (MODULE, "bare", "via_alias", "split", "gate_plain")
    )
    assert python_pos_source_rule(planted) == [("backend/planted.py", "split")]
    # a pass-through pin silences the body check, never the two-way diff
    assert ("backend/planted.py", "bare") not in python_unhandled(
        planted, {("backend/planted.py", "bare"): f"{PASS} planted"}
    )


def _replace_source(sources, rel, old, new):
    out = []
    hit = False
    for path, text in sources:
        if path == rel:
            assert text.count(old) == 1, f"{rel} no longer holds the mutation anchor"
            text = text.replace(old, new)
            hit = True
        out.append((path, text))
    assert hit, rel
    return out


def test_mutation_tier_text_without_its_native_arm_is_reported():
    """D-601: scratch text, no real module edited.

    Plan 26-12: the native arm grew a radius (XCK-03 supersedes D-571), so the whole arm is
    cut out by its markers rather than matched as one literal block.
    """
    sources = python_sources()
    text = dict(sources)["backend/report_export.py"]
    start = text.index('    if tier == "native":\n')
    end = text.index('    if tier == "interpolated":', start)
    mutated = _replace_source(sources, "backend/report_export.py", text[start:end], "")
    assert python_unhandled(mutated, SITES_PY) == [("backend/report_export.py", "_tier_text")]


def test_mutation_new_query_site_is_undeclared():
    sources = python_sources()
    query_text = dict(sources)["backend/query.py"]
    mutated = _replace_source(
        sources,
        "backend/query.py",
        query_text,
        query_text
        + '\n\ndef _planted_measured(row):\n    return row.est_method == "strongest_sighting"\n',
    )
    found = set(python_sites(mutated))
    assert found - set(SITES_PY) == {("backend/query.py", "_planted_measured")}
    assert ("backend/query.py", "_planted_measured") in python_unhandled(mutated, SITES_PY)


# --- TypeScript half tests -------------------------------------------------------------


def test_ts_sites_equal_the_pinned_table():
    _two_way(ts_sites(frontend_sources()), SITES_TS, "TypeScript")


def test_every_ts_site_handles_native():
    assert ts_unhandled(frontend_sources(), SITES_TS) == []


def test_ts_reads_of_pct_none_also_read_pct_native():
    assert ts_pos_source_rule(frontend_sources()) == []


def test_ts_half_is_not_vacuous():
    sources = frontend_sources()
    assert sources
    rels = {rel for rel, _t in sources}
    for rel, _q in TS_REQUIRED:
        assert rel in rels, rel
    assert not any(".test." in rel or "/test/" in rel for rel in rels)
    assert sum(len(t) for _r, t in sources) > 0
    sites = ts_sites(sources)
    assert len(sites) >= TS_SITE_FLOOR
    for member in TS_REQUIRED:
        assert member in sites, member


def test_trailing_line_comment_survives_the_strip():
    """Operator resolution 4: a trailing // comment naming a literal is over-reported."""
    text = _strip_ts_comments('const a = 1; // "strongest_sighting"\n// "native_peak"\n')
    sites = ts_sites([("frontend/src/x.ts", text)])
    # the const ends at its ";", so the comment after it is attributed to module level
    assert sites == {("frontend/src/x.ts", MODULE): {"literal:strongest_sighting"}}


def test_ts_has_track_site_needs_native_or_the_kismet_check():
    """Refinement 1 negative control: neither native nor the Kismet check fails."""
    plain = (
        "export function plainGate(card: Card): string {\n"
        '  return card.has_track ? "fixes" : "no GPS track";\n'
        "}\n"
    )
    kismet = (
        "export function kismetGate(card: Card): string {\n"
        '  const isKismet = card.collector_kind === "kismet";\n'
        '  return !isKismet && !card.has_track ? "no GPS track" : "fixes";\n'
        "}\n"
    )
    mixed = (
        "export function kindGate(m: Marker): boolean {\n"
        '  return m.kind === "measured" || m.collector_kind === "kismet";\n'
        "}\n"
    )
    sources = [
        ("frontend/src/p.ts", plain),
        ("frontend/src/k.ts", kismet),
        ("frontend/src/m.ts", mixed),
    ]
    # the Kismet check only rescues a has_track-only site, never a kind comparison
    assert ts_unhandled(sources, {}) == [
        ("frontend/src/m.ts", "kindGate"),
        ("frontend/src/p.ts", "plainGate"),
    ]


def test_mutation_cluster_rule_without_solid_kinds_is_reported():
    mutated = _replace_source(
        frontend_sources(),
        "frontend/src/map/cluster.ts",
        "if (!SOLID_KINDS.has(m.kind)) estimated = true;",
        'if (m.kind !== "measured") estimated = true;',
    )
    assert ts_unhandled(mutated, SITES_TS) == [("frontend/src/map/cluster.ts", "clusterSummary")]


def test_mutation_marker_style_without_its_native_arm_is_reported():
    sources = frontend_sources()
    text = dict(sources)["frontend/src/map/markerStyle.ts"]
    arm = re.search(r'  if \(estMethod === "native_peak"\) \{.*?\n  \}\n', text, re.DOTALL)
    assert arm is not None, "markerStyle.ts no longer holds its native_peak arm"
    mutated = _replace_source(sources, "frontend/src/map/markerStyle.ts", arm.group(0), "")
    assert ts_unhandled(mutated, SITES_TS) == [("frontend/src/map/markerStyle.ts", "markerStyle")]


def test_the_ts_census_would_see_a_planted_probe_file():
    """The same discovery reports a probe written inside frontend/src (removed in finally)."""
    probe = FRONTEND_SRC / PROBE_NAME
    rel = probe.relative_to(REPO).as_posix()
    try:
        probe.write_text(
            "// native-census positive control, removed in a finally block\n"
            "export function probeLiteral(m: string): boolean {\n"
            '  return m === "strongest_interp";\n'
            "}\n"
            "export function probeKind(s: { kind: string }): boolean {\n"
            '  return s.kind === "measured";\n'
            "}\n"
            "export function probeSplit(p: Split): number {\n"
            "  return p.pct_none;\n"
            "}\n",
            encoding="utf-8",
        )
        sources = frontend_sources()
        assert rel in {r for r, _t in sources}, "frontend_sources() did not enumerate the probe"
        assert sum(len(t) for _r, t in sources) > 0
        found = {(q, n) for r, q, n in ts_findings(sources) if r == rel}
        assert found == {
            ("probeLiteral", "literal:strongest_interp"),
            ("probeKind", "kind_compare"),
            ("probeSplit", "pct_none"),
        }, found
        assert [k for k in ts_unhandled(sources, SITES_TS) if k[0] == rel] == [
            (rel, "probeKind"),
            (rel, "probeLiteral"),
            (rel, "probeSplit"),
        ]
        assert [k for k in ts_pos_source_rule(sources) if k[0] == rel] == [(rel, "probeSplit")]
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists(), f"the positive control left {probe} behind"
