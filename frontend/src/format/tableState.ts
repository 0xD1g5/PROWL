/**
 * The URL <-> API translation for the network table: `parseTableState` reads the
 * TEN URL parameters out of a query string -- the eight D-82 API parameters, 07.2's
 * `pqc` filter (D-162), and the display-only `hide` (06.1 D-98) -- and
 * `buildNetworksQuery` turns the nine API-bound ones back into the request. `hide`
 * never reaches the API (D-79): it decides which columns render, not which rows exist.
 * Pure -- no React, no DOM beyond `URLSearchParams`, no fetch.
 *
 * Three measurements are the reason particular lines here exist.
 *
 * **1. An empty query parameter is a filter VALUE, not an absent filter.** Measured
 * over HTTP against the real server (`06-RESEARCH.md` Measurement 3, re-measured and
 * pinned in `tests/test_api_networks.py` by plan 06-04):
 *
 *     security=      ->  200, total: 0
 *     band=          ->  200, total: 0
 *     hide_self=     ->  422
 *     (omitted)      ->  200, total: 3706
 *
 * `networks_page`'s optionality guard is `(:security IS NULL OR a.security_class =
 * :security)`; an empty STRING is not NULL, so it is compared and matches nothing.
 * The consequence in one sentence: a default `<option value="">` fed through
 * `URLSearchParams` produces a silently empty table wearing D-93 arm 1's honest empty
 * state -- the view calmly reporting "no networks match these filters" for a filter
 * the operator never set. It is prevented by DELETING the key, never by setting it to
 * something, which is why `buildNetworksQuery` below appends conditionally and why
 * `security`/`band` are `string | null` rather than `string` on `TableState`.
 *
 * **2. Three representations of "which page" (Pitfall 6).**
 * `pagination.pageIndex` (0-based) <-> URL `page` (1-based, D-82) <-> API `offset`
 * (rows). One conversion lives here, and its boundaries over ref-drive's 3,706 rows are:
 *
 *     page 1,  size 50  ->  offset 0
 *     page 2,  size 50  ->  offset 50
 *     page 75, size 50  ->  offset 3700   (the last page of 3,706)
 *     page 76, size 50  ->  offset 3750   (past the end: R-2's fourth zero surface)
 *
 * Nothing is clamped. `page=76` is reachable by hand-editing the URL and by shrinking
 * `size` while deep in the result set, and it is a state this view RENDERS (UI-SPEC
 * state D) rather than a condition it prevents.
 *
 * **3. R-1: the client's default sort is `best_power desc` and it DIFFERS from the
 * API's own `bssid asc`** -- so `sort` and `dir` are always sent. `bssid` has no
 * column in Phase 6 (BUILD-SPEC 8.2's six), so under the API's default no header
 * could show `aria-sort` and the table's ordering would be invisible; and the obvious
 * alternative `essid asc` opens on 1,254 consecutive blank-ESSID rows (SQLite orders
 * `''` first), making a populated table look empty on arrival. **This is a
 * client-side default only. No API change, and `DEFAULT_PAGE_SIZE`'s sibling defaults
 * in `backend/queries.py` are untouched.**
 *
 * **Why the server does the filtering and sorting at all (D-79), and it is NOT
 * speed.** RESEARCH measured walking all 3,706 rows as 19 chained requests at 0.42 s
 * / 1.26 MiB -- fast, which refutes the performance argument rather than supporting
 * it (F-3). D-79 stands on correctness: the API is the authority for filter and sort
 * semantics -- Unicode casefolding, `unknown` as a real stored value, NULL ordering --
 * and there must be exactly ONE implementation of them. A client-side row model
 * alongside `manualFiltering` is a second one waiting to disagree.
 *
 * **No client-side clamping of `sort`, `dir`, `size` or `page`.** UI-SPEC § 2 forbids
 * it by name: silently correcting `size=500` to 200 hides a refusal, teaches the
 * operator a bound that is not the real one, and makes D-93 arm 2 unreachable -- which
 * CONTEXT wants reachable precisely because D-82 puts these in an editable URL. There
 * is no `Math.min` in this file and there must never be one.
 */

import { escapeCapture } from "./captureText.ts";
import { COLUMN_LABELS, HIDEABLE_COLUMN_IDS } from "../table/columns.tsx";
import { pqcLabel } from "../table/pqcVocabulary.ts";
import { bandLabel, securityLabel } from "../table/vocabulary.ts";

/**
 * The ten URL parameters, after defaults have been applied: the eight D-82 API
 * parameters, 07.2's `pqc` filter (D-162), and the display-only `hide` (06.1).
 *
 * Every field is required. Following `count.ts`'s signature-as-enforcement rule
 * (T-05-26), a missing field is a compile error at the construction site rather than
 * a `?? default` scattered through three components.
 */
export interface TableState {
  /** Free text over SSID/BSSID/vendor. `""` means "no search" and is NOT sent. */
  q: string;
  /**
   * A `security_class` value, or `null` for "all".
   *
   * **`null`, never `""`.** The empty string is the WIRE value that matches nothing
   * (`security=` -> 200 / total 0, measured); letting it into the state type is
   * precisely how it reaches `URLSearchParams` and empties the table. The dropdown's
   * default option therefore maps to `null` here, not to its own `value=""`.
   */
  security: string | null;
  /**
   * 07.2 D-162: a post-quantum bucket (a value from `backend/pqc.py::PQC_BUCKETS`), or
   * `null` for "all". **`null`, never `""`** -- see `security`: `pqc=` is a wire VALUE,
   * so it is folded on the way in and never emitted on the way out (RESEARCH Pitfall 8).
   */
  pqc: string | null;
  /** A `band` value, or `null` for "all". `null`, never `""` -- see `security`. */
  band: string | null;
  /** D-94's toggle. `false` is the default and emits NO key -- `hide_self=` is a 422. */
  hideSelf: boolean;
  /** A sort key. Sent verbatim; the server's allowlist is the only validator (T-06-18). */
  sort: string;
  /** `asc` or `desc`. Sent verbatim, same reason. */
  dir: string;
  /** 1-based (D-82). Not clamped against `total`. */
  page: number;
  /** Rows per page. Not clamped against `MAX_PAGE_SIZE`; a 500 earns its 422. */
  size: number;
  /**
   * 06.1 D-98: the column ids the operator has HIDDEN, in canonical column-definition
   * order, allowlisted against `HIDEABLE_COLUMN_IDS`. DISPLAY-ONLY (D-79): it is never
   * sent to the API -- `buildNetworksQuery` cannot even see it. Lives in the URL only
   * (D-102): no storage write anywhere.
   *
   * **07.2 D-160 (amends D-102; reconciles D-98).** The default is no longer empty: it
   * is `DEFAULT_HIDE`, the two opt-in PQC figure columns (D-159). The superseded 06.1
   * sentence, kept as the record: "the default is the empty list, a clean URL emits no
   * key, and a column added later (07.2) appears by default in every shared link". The
   * three URL encodings now are:
   *   - key ABSENT            -> `DEFAULT_HIDE` (`pqc_bits`, `pqc_nist`, and since 24
   *                              `collector`, `kismet_type`; since 25 `pmf`, `mobile`); a clean URL
   *                              still emits no key;
   *   - `hide=` (present, "") -> nothing hidden (what `Show all columns` writes);
   *   - `hide=a,b`            -> exactly that set, so a link shared before 07.2 with an
   *                              explicit list SHOWS bits and NIST (D-98's intent).
   */
  hide: readonly string[];
}

/**
 * `backend/queries.py:220 DEFAULT_PAGE_SIZE`. Mirrored here only so that `limit` can
 * be OMITTED when it equals the server's own default, which is what makes the server
 * the single declaration of the page size (UI-SPEC § 10).
 *
 * `MAX_PAGE_SIZE = 200` is deliberately NOT mirrored. A second ceiling in the client
 * is how a bound drifts, and this module does not enforce one. The rows-per-page
 * selector's three options are UI copy, not a bound.
 */
const API_DEFAULT_PAGE_SIZE = 50;

/**
 * The shared "nothing hidden" value, frozen so no caller can push into the default.
 * Frozen as a second statement, the same idiom as `EMPTY_ROWS` in the route, so the
 * declared type stays a plain `readonly string[]`.
 */
export const EMPTY_HIDE: readonly string[] = [];
Object.freeze(EMPTY_HIDE);

/**
 * 07.2 D-160: the hidden set an ABSENT `hide` key means -- the two opt-in PQC figure
 * columns (D-159), in column-definition order. Frozen, like `EMPTY_HIDE`. `tableUrlParams`
 * emits no key when the canonical hidden set equals this one element-wise.
 *
 * 24 (D-581, 24-UI-SPEC section 8, operator-locked 2026-10-16): `collector` and
 * `kismet_type` join it. Every row of a session table has one collector, so both are
 * opt-in through the Columns control here (the query results' own defaults differ).
 */
export const DEFAULT_HIDE: readonly string[] = ["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"];
Object.freeze(DEFAULT_HIDE);

/** The default view: a clean URL, R-1's sort, page 1 of 50, D-160's default hidden set. */
export const DEFAULT_TABLE_STATE: TableState = {
  q: "",
  security: null,
  pqc: null,
  band: null,
  hideSelf: false,
  sort: "best_power",
  dir: "desc",
  page: 1,
  size: API_DEFAULT_PAGE_SIZE,
  hide: DEFAULT_HIDE,
};

/**
 * A positive-or-any integer parameter, read verbatim.
 *
 * Only a value that is not an integer at all falls back to the default -- a value the
 * API would REFUSE (`size=500`, `page=0`) is returned as written, so that the refusal
 * reaches the operator instead of being quietly rewritten into something that works.
 */
export function integerParam(raw: string | null, fallback: number): number {
  if (raw === null || raw.trim() === "") return fallback;
  const n = Number(raw);
  return Number.isInteger(n) ? n : fallback;
}

/**
 * A filter parameter: `null` when absent AND when present-but-empty.
 *
 * Folding `""` to `null` on the way IN is the mirror of never emitting it on the way
 * OUT. A hand-edited `?security=` would otherwise be carried faithfully to the wire
 * and empty the table -- the exact 200/total-0 measurement above, arrived at through
 * the parser instead of through the dropdown.
 */
function filterParam(raw: string | null): string | null {
  return raw === null || raw === "" ? null : raw;
}

/**
 * The tokens that turn a boolean URL parameter ON, matched case-insensitively.
 *
 * These are exactly the six spellings FastAPI's own boolean coercion accepts, which is the
 * point: D-82 makes these URLs a HAND-OFF ARTEFACT, so one may be composed from the API's
 * vocabulary rather than this client's. `?hide_self=1` used to mean the opposite of what
 * its author intended -- the toggle rendered unchecked, no filter clause appeared, and
 * nothing on screen was wrong, which is why `06-REVIEW.md` filed IN-06 as Info rather than
 * a defect. It still matters, because the link is shared.
 *
 * A `Set`, deliberately, and not an object literal keyed by token: `LOOKUP[raw]` walks the
 * prototype chain, which is how WR-01 turned `?band=__proto__` into `Band = [object
 * Object]` inside the sentence whose job is naming what was actually sent.
 */
const TRUE_TOKENS: ReadonlySet<string> = new Set(["true", "1", "on", "yes", "t", "y"]);

/**
 * A boolean parameter: ON for any member of `TRUE_TOKENS`, OFF for everything else.
 *
 * **An unrecognised PRESENT value (`?hide_self=maybe`) is folded to `false` here and does
 * NOT travel to the server for a 422, and that is a decision rather than an oversight.**
 * WR-05 made `?dir=` travel precisely because `sort` and `dir` are `string` in `TableState`
 * and have a raw carrier all the way to `buildNetworksQuery`. `hideSelf` is a `boolean` and
 * has no such carrier: passing an unrecognised token through would mean widening the type
 * and the request builder so a tri-state could reach the wire. That is a larger change than
 * IN-06 warrants, and it is recorded here so a later reader sees the reasoning.
 *
 * Exported because the route map imports it for `?hide_self=` (09 D-235, reused not copied).
 */
export function booleanParam(raw: string | null): boolean {
  return raw !== null && TRUE_TOKENS.has(raw.toLowerCase());
}

/**
 * The `hide` parameter (06.1 D-98, D-99, D-100): the requested ids that are hideable,
 * in canonical column-definition order.
 *
 * The ALLOWLIST is filtered by the request, never the request by the allowlist, which
 * yields canonical order and dedup in one step and drops `essid`, unknown ids, empty
 * segments and wrong-case ids (`VENDOR`) by construction (D-99: exact match, no trim, no
 * case folding). Membership is a `Set` for the WR-01 reason recorded on `TRUE_TOKENS`
 * above: an object lookup keyed by URL text would let `__proto__` through.
 *
 * D-100: if every hideable column is named, the LAST one in definition order stays
 * visible (today `best_power`), so the table can never render as SSID alone.
 *
 * 07.2 D-160: an ABSENT key (`raw === null`) is `DEFAULT_HIDE`; a PRESENT EMPTY key
 * (`hide=`) is nothing hidden. The two are different requests and never collapse.
 *
 * Pure. A bad value is folded quietly and the URL is NOT rewritten (D-99).
 *
 * Phase 19 D-463: exported and parameterised so the comparison table (`compareState.ts`)
 * parses ITS `hide` with its own hideable ids and its own absent-key default; the network
 * table's `DEFAULT_HIDE` (the PQC columns) must never leak into compare. Existing callers
 * pass neither and behave identically.
 */
export function hideParam(
  raw: string | null,
  hideable: readonly string[] = HIDEABLE_COLUMN_IDS,
  defaultHide: readonly string[] = DEFAULT_HIDE,
): readonly string[] {
  if (raw === null) return defaultHide;
  if (raw === "") return EMPTY_HIDE;
  const asked = new Set(raw.split(","));
  const hidden = hideable.filter((id) => asked.has(id));
  if (hidden.length === hideable.length) return hidden.slice(0, -1);
  return hidden;
}

/** Read the ten parameters out of a query string, applying D-82's defaults. */
export function parseTableState(sp: URLSearchParams): TableState {
  return {
    q: sp.get("q") ?? DEFAULT_TABLE_STATE.q,
    security: filterParam(sp.get("security")),
    // 07.2 D-162: folded like `security`, so a hand-edited `?pqc=` never reaches the wire.
    pqc: filterParam(sp.get("pqc")),
    band: filterParam(sp.get("band")),
    // D-94: off by default, on for any of FastAPI's six boolean spellings in any case
    // (`booleanParam`). Everything else -- absent, empty, `false`, `0`, `off`, `maybe` --
    // is off, and none of those reach the wire (`hide_self=` is a 422 and
    // `hide_self=maybe` is another). IN-06: this used to require the literal `true`.
    hideSelf: booleanParam(sp.get("hide_self")),
    // `??`, NOT `||` (WR-05). `||` treats `""` as absent, so `?dir=` was silently
    // rewritten to `desc` and a normal table rendered — contradicting this module's own
    // no-correction rule two lines from where `filterParam` folds `""` for the OPPOSITE
    // and documented reason. `?dir=` is a 422 carrying an `accepted: ["asc","desc"]` array
    // the operator could read, and the rewrite meant that refusal never happened, which is
    // exactly the D-93 arm 2 unreachability the rule names. An ABSENT parameter still
    // takes the default; only a present-but-empty one now travels.
    sort: sp.get("sort") ?? DEFAULT_TABLE_STATE.sort,
    dir: sp.get("dir") ?? DEFAULT_TABLE_STATE.dir,
    page: integerParam(sp.get("page"), DEFAULT_TABLE_STATE.page),
    size: integerParam(sp.get("size"), DEFAULT_TABLE_STATE.size),
    // 06.1 D-98/D-99/D-100: allowlisted, canonical, never every hideable column.
    hide: hideParam(sp.get("hide")),
  };
}

/**
 * The outgoing request parameters. **This is the only place client values become a
 * request, and the only place the empty-parameter defect can be closed.**
 *
 * Built by CONDITIONAL APPEND. It is never constructed from an object literal:
 * `new URLSearchParams({security: state.security ?? ""})` serialises to `security=`,
 * so an object literal makes the defect reachable by construction rather than by
 * mistake. A key whose value equals its default is not appended at all.
 *
 * Every value goes through `URLSearchParams`, which percent-encodes `&`, `=` and `#`
 * (T-06-16). A template literal (`` `?q=${q}&limit=50` ``) would let
 * `q = "x&limit=100000"` smuggle a second parameter; there is no template-literal
 * query string in this module.
 *
 * 06.1 D-79: the parameter type is `TableState` MINUS the display-only column field,
 * following `offsetFor`'s narrowed-`Pick` precedent. The body therefore cannot read that
 * field -- a read is a compile error, not a review finding -- and it does not mention it,
 * not even to skip it. Which columns render is not a question the API answers.
 */
export function buildNetworksQuery(state: Omit<TableState, "hide">): URLSearchParams {
  const params = new URLSearchParams();

  if (state.q !== "") params.append("q", state.q);
  // Truthiness, not `!== null`: it also refuses a `""` that reached the state through
  // an unchecked cast, which is the one way the type could be bypassed at runtime.
  if (state.security) params.append("security", state.security);
  // 07.2 D-162: guarded the same way, so `pqc=` is never sent.
  if (state.pqc) params.append("pqc", state.pqc);
  if (state.band) params.append("band", state.band);
  // Never `hide_self=false` and never `hide_self=` -- both are wire values, and the
  // second is a measured 422. Off means the key is not there.
  if (state.hideSelf) params.append("hide_self", "true");

  // ALWAYS sent: R-1 makes the client default (best_power/desc) differ from the API's
  // own (bssid/asc), so omitting them would silently hand the table an ordering with
  // no column to show it in.
  params.append("sort", state.sort);
  params.append("dir", state.dir);

  // Omitted at the server's own default so the page size has one declaration.
  if (state.size !== API_DEFAULT_PAGE_SIZE) {
    params.append("limit", String(state.size));
  }
  const offset = offsetFor(state);
  if (offset !== 0) params.append("offset", String(offset));

  return params;
}

/**
 * `TableState` -> the query string the BROWSER shows (D-82), which is not the same
 * thing as the query string the API receives (`buildNetworksQuery`).
 *
 * A parameter appears only when it DIFFERS from its default, so a first arrival at
 * `/app/sessions/3/networks` has a clean URL and is unambiguously the default view.
 * Built by conditional append for `buildNetworksQuery`'s reason: an object literal
 * serialises `security` as an empty value, and an empty filter parameter is a wire
 * VALUE that matches 0 of 3,706 rows.
 *
 * 06.1: moved here from `NetworkTable.tsx` (where it was the private `urlParamsFor`) so
 * that it can be unit-tested, and because it is the ONE place `hide` is serialized.
 * Every URL write in the route -- sort, page, size, filter, reset -- goes through this
 * function, so every write carries `hide` (RESEARCH Pitfall 1: a second serializer that
 * forgot it would drop the operator's hidden columns on the next sort). `hide` is
 * emitted in canonical column-definition order and allowlisted again on the way out.
 * 07.2 D-160: the key is omitted exactly when that canonical set equals `DEFAULT_HIDE`
 * element-wise (the default view still emits no key); otherwise it is emitted, which is
 * `hide=` (present, empty) for show-all -- RESEARCH Pitfall 7: omitting it there would
 * read back as the default set and re-hide the two PQC figure columns. `URLSearchParams` encodes
 * its comma as `%2C` in the address bar (F-8); the decoded value is comma-separated.
 */
export function tableUrlParams(state: TableState): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q !== "") params.append("q", state.q);
  if (state.security) params.append("security", state.security);
  if (state.pqc) params.append("pqc", state.pqc);
  if (state.band) params.append("band", state.band);
  if (state.hideSelf) params.append("hide_self", "true");
  if (state.sort !== DEFAULT_TABLE_STATE.sort) params.append("sort", state.sort);
  if (state.dir !== DEFAULT_TABLE_STATE.dir) params.append("dir", state.dir);
  if (state.page !== DEFAULT_TABLE_STATE.page) {
    params.append("page", String(state.page));
  }
  if (state.size !== DEFAULT_TABLE_STATE.size) {
    params.append("size", String(state.size));
  }
  const hiddenSet = new Set(state.hide);
  const hidden = HIDEABLE_COLUMN_IDS.filter((id) => hiddenSet.has(id));
  const isDefault =
    hidden.length === DEFAULT_HIDE.length && hidden.every((id, i) => id === DEFAULT_HIDE[i]);
  if (!isDefault) params.append("hide", hidden.join(","));
  return params;
}

/**
 * Toggle one column's hidden state (06.1 D-98, D-100). This is the ONE write-side place
 * D-98's canonical order and D-100's refusal are applied; `hideParam` applies them on
 * the read side.
 *
 * - A non-hideable id (`essid`, `__proto__`, anything unknown) returns `hide` itself.
 * - A toggle that would hide EVERY hideable column returns `hide` itself: the picker
 *   disables that checkbox, and this is the second layer, so a crafted event still
 *   cannot produce an SSID-only table.
 * - Otherwise the result is a new, canonical array.
 *
 * Callers skip the URL write when the returned reference equals the input.
 */
export function toggleHidden(
  hide: readonly string[],
  id: string,
  hideable: readonly string[] = HIDEABLE_COLUMN_IDS,
): readonly string[] {
  if (!hideable.includes(id)) return hide;
  const next = new Set(hide);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  const canonical = hideable.filter((c) => next.has(c));
  if (canonical.length === hideable.length) return hide;
  return canonical;
}

/**
 * URL `page` (1-based) -> API `offset` (rows). See the boundary table in the module
 * docstring. Not clamped against `total`: page 76 of a 3,706-row result asks for
 * offset 3750 and gets R-2's fourth zero surface, which is the honest answer.
 */
export function offsetFor(state: Pick<TableState, "page" | "size">): number {
  return (state.page - 1) * state.size;
}

/** URL `page` (1-based) -> TanStack `pagination.pageIndex` (0-based). */
export function pageIndexOf(state: Pick<TableState, "page">): number {
  return state.page - 1;
}

/** TanStack `pagination.pageIndex` (0-based) -> URL `page` (1-based). */
export function pageFromIndex(pageIndex: number): number {
  return pageIndex + 1;
}

/** The separator between clauses, verbatim from UI-SPEC's active-filter line. */
const CLAUSE_SEPARATOR = " · ";

/**
 * The one sentence describing the active filters -- `Search "cafe" · Security = Open`
 * -- or `null` when nothing is filtered.
 *
 * **Pattern 3: one builder, three consumers.** The active-filter line, the empty-state
 * body (UI-SPEC state C) and the clip-hidden `<caption>` all render this string. Three
 * hand-written variants of the same sentence is three places that can stop matching
 * the filters actually applied -- a view that tells the operator it is filtered by
 * something it is not filtered by.
 *
 * It returns `null`, not the word "none", so each consumer supplies its own no-filter
 * copy: the line renders nothing at all, and the caption substitutes `No filters
 * active` (UI-SPEC § Semantics).
 *
 * Sorting and paging are NOT filters and never appear here. `Clear filters` does not
 * reset `sort`, `dir`, `page` or `size` (UI-SPEC § 4: silently resetting them would
 * move the operator's view without being asked), so naming them in the sentence that
 * button is attached to would misdescribe what it does.
 *
 * Values render through `securityLabel` / `bandLabel`, so a hand-edited
 * `security=bogus` prints as `Security = bogus` -- Q-1's discretionary fallback, which
 * names what was actually sent. Never `undefined`, never a crash. Any FIGURE a
 * consumer wraps around this string goes through `format/count.ts` and never
 * `toLocaleString`; this clause itself carries none.
 */
export function filterClause(state: TableState): string | null {
  const clauses: string[] = [];
  if (state.q !== "") clauses.push(`Search "${escapeCapture(state.q)}"`);
  if (state.security) clauses.push(`Security = ${securityLabel(state.security)}`);
  // 07.2 D-162: control order (Search, Security, PQC, Band); `pqcLabel` goes through
  // `ownLabel`, so `pqc=__proto__` prints as itself (T-07.2-19).
  if (state.pqc) clauses.push(`PQC = ${pqcLabel(state.pqc)}`);
  if (state.band) clauses.push(`Band = ${bandLabel(state.band)}`);
  if (state.hideSelf) clauses.push("Hiding my own APs");
  return clauses.length === 0 ? null : clauses.join(CLAUSE_SEPARATOR);
}

/**
 * What `sortDisclosure` says about a sort the header row cannot show (06.1 D-95).
 *
 * - `text`: the sentence, WITHOUT a trailing full stop. The caption adds one; the
 *   visible line does not.
 * - `showColumnId`: the hidden column that would show the sort, or `null` when no
 *   column in this view corresponds to the sort key (`bssid`, `first_seen`).
 * - `offerClear`: whether `Clear sort` is offered -- only when the sort differs from
 *   the default (D-97).
 */
export interface SortDisclosure {
  text: string;
  showColumnId: string | null;
  offerClear: boolean;
}

/**
 * The one sentence disclosing a sort that no visible header carries -- `Sorted by
 * Power, descending (column hidden)` -- or `null` when a visible header does.
 *
 * **One builder, two consumers** (the `filterClause` Pattern 3 precedent above): the
 * table's `<caption>` appends this sentence for assistive technology (D-96) and the
 * visible disclosure line under the table renders it for sighted operators (D-95). Two
 * hand-written variants would be two places that can stop matching the ordering
 * actually applied.
 *
 * **The gate is "the sort key is not among the VISIBLE column ids" (D-106), not "the
 * sorted column is hidden".** D-96 as first worded missed `?sort=bssid`: the API
 * accepts it, the rows are ordered by it, and no column in this view exists to carry
 * `aria-sort`. Such a key takes the second branch, `(no column in this view)`, with no
 * column to show. A hidden column takes the first, and UI-SPEC § 12 fixes its one
 * wording, `(column hidden)`: it states the ordering, never anything about redaction.
 *
 * `Clear sort` is offered only when `sort` or `dir` differs from the default (D-97);
 * at the default there is nothing to clear, only a column to show.
 *
 * **The branch is decided by the column model, the label is looked up separately**
 * (06.1 review WR-01). "Is this sort key a column that is hidden?" is membership in
 * `hideable` (`HIDEABLE_COLUMN_IDS`: a column that is not visible is hidden, and only a
 * hideable column can be hidden). Whether that column has a printable string header is
 * a SEPARATE fact: a column whose `header` is JSX or a render function has no
 * `COLUMN_LABELS` entry, and its id is used as the label instead. Deciding the branch
 * from the label would say `(no column in this view)` and withhold Show column for a
 * column that exists and is merely hidden -- the view lying about itself.
 *
 * `hideable.includes` is an array scan and `labels.get` is a `Map` lookup, so
 * `?sort=__proto__` matches neither and falls to the no-column branch (T-06.1-02). The
 * unknown key is then carried into `text` verbatim, which is safe only because every
 * consumer renders it as React TEXT: never `dangerouslySetInnerHTML`, never an
 * attribute, never a selector (T-06.1-04). Pure. `hideable` and `labels` default to the
 * real column model; they are parameters only so a test can supply a column without a
 * string label.
 */
export function sortDisclosure(
  state: Pick<TableState, "sort" | "dir">,
  visibleIds: readonly string[],
  hideable: readonly string[] = HIDEABLE_COLUMN_IDS,
  labels: ReadonlyMap<string, string> = COLUMN_LABELS,
): SortDisclosure | null {
  if (visibleIds.includes(state.sort)) return null;
  const direction =
    state.dir === "asc" ? "ascending" : state.dir === "desc" ? "descending" : state.dir;
  const offerClear =
    state.sort !== DEFAULT_TABLE_STATE.sort || state.dir !== DEFAULT_TABLE_STATE.dir;
  if (hideable.includes(state.sort)) {
    const label = labels.get(state.sort) ?? state.sort;
    return {
      text: `Sorted by ${label}, ${direction} (column hidden)`,
      showColumnId: state.sort,
      offerClear,
    };
  }
  return {
    text: `Sorted by ${state.sort}, ${direction} (no column in this view)`,
    showColumnId: null,
    offerClear,
  };
}
