/**
 * The query view's URL contract, its draft model and the wire form (D-260, D-266, R-10.1-5,
 * R-10.1-11). Pure: no React, no fetch, no DOM beyond `URLSearchParams`.
 *
 * **One versioned `q`.** The whole query (scope included) is the v1 JSON tree in the `q`
 * key (D-260). `sort`, `dir`, `page`, `size` and `hide` ride beside it with the
 * `tableState.ts` idioms: a value equal to its default emits no key, and nothing is clamped
 * (a refused `size` or `page` travels so its 422 can be read).
 *
 * **The hide contract, one rule for every layer.**
 * - On the `/app/query` URL, `hide` ABSENT means `QUERY_DEFAULT_HIDE` and `hide=` PRESENT
 *   AND EMPTY means nothing hidden (the 07.2 D-160 rule: `tableState.ts` writes
 *   `hidden.join(",")`, so show-all is `hide=`).
 * - On the API (`GET /query/export`) the frontend ALWAYS sends the effective list
 *   explicitly: `buildExportParams` never omits the key. `hide=` means nothing hidden, and
 *   an absent key also means nothing hidden, because the API has no display default (a
 *   scripted consumer gets the whole record). The URL's absent key is resolved here,
 *   client-side, before it reaches the API.
 * - In a saved-query body, `view.hide` is a JSON list, never a comma string, so `[]` is
 *   nothing hidden and there is no absent form (the server's `validate_view` requires it).
 * - `GET /query` takes no `hide`: it is display-only, so `buildQueryRequest` cannot see it.
 * No other comma-list URL parameter crosses from the frontend to the backend in this phase.
 *
 * **No second validator (R-10.1-5, QRY-03).** `draftToWire` sends a draft as it stands: an
 * incomplete row is serialised incomplete and the server refuses it with its own operand
 * path. Number text is the only thing converted (`^-?[0-9]+$` becomes a JSON integer;
 * anything else stays the string typed), and time values become instants with an explicit
 * offset (D-266, `queryTime.ts`). Nothing is filtered, coerced or clamped.
 *
 * **What the operator did not touch travels as it came (review WR-01, QRY-03).** The lenient
 * display parse can only show part of a tree: a value with seconds is shown to the minute, a
 * value of the wrong JSON type or on a no-value operator has no control, and unknown keys
 * have no row. A condition or group object produced by `parseDraftLenient` and never
 * replaced by an edit is therefore re-emitted by `draftToWire` as the URL's own JSON, so an
 * edit elsewhere in the query cannot silently rewrite it.
 */

import { integerParam, offsetFor } from "./tableState.ts";
import { isoToLocalInput, localInputToIso } from "./queryTime.ts";

// --- URL state ---

export interface QueryState {
  /** The canonical `q` string exactly as it is in the URL, or `null` when there is none. */
  q: string | null;
  /** A sort key. Sent verbatim; the server's allowlist is the only validator. */
  sort: string;
  /** `asc` or `desc`. Sent verbatim. */
  dir: "asc" | "desc" | string;
  /** 1-based. Not clamped. */
  page: number;
  /** Rows per page. Not clamped. */
  size: number;
  /** The hidden column ids (display only), in column order. */
  hide: readonly string[];
}

/** R-10.1-3: the hidden set an ABSENT `hide` key means, in column-definition order. */
export const QUERY_DEFAULT_HIDE: readonly string[] = Object.freeze([
  "kismet_type",
  "mobile",
  "span_m",
  "bssid",
  "vendor",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "pmf",
  "first_seen",
  "last_seen",
]);

const EMPTY_HIDE: readonly string[] = Object.freeze([]);

/** `backend/queries.py DEFAULT_PAGE_SIZE`, mirrored only so `limit` can be omitted at it. */
const API_DEFAULT_PAGE_SIZE = 50;

export const DEFAULT_QUERY_STATE: QueryState = Object.freeze({
  q: null,
  sort: "best_power",
  dir: "desc",
  page: 1,
  size: API_DEFAULT_PAGE_SIZE,
  hide: QUERY_DEFAULT_HIDE,
});

/**
 * The `hide` parameter against `QUERY_DEFAULT_HIDE`. Local equivalent of `tableState.ts`
 * `hideParam`, whose default is the network table's and is not a parameter there: absent is
 * the query default, present-and-empty is nothing hidden, otherwise the requested ids that
 * are hideable in canonical order (membership via a `Set`, so `__proto__` is not an id),
 * and if every hideable column is named the LAST stays visible (D-100).
 */
function hideParam(raw: string | null, hideable: readonly string[]): readonly string[] {
  if (raw === null) return QUERY_DEFAULT_HIDE;
  if (raw === "") return EMPTY_HIDE;
  const asked = new Set(raw.split(","));
  const hidden = hideable.filter((id) => asked.has(id));
  if (hideable.length > 0 && hidden.length === hideable.length) return hidden.slice(0, -1);
  return hidden;
}

/** Read the URL's query keys, applying the defaults. `hideable` is the column model's ids. */
export function parseQueryState(sp: URLSearchParams, hideable: readonly string[]): QueryState {
  return {
    q: sp.get("q"),
    // `??`, not `||`: a present-but-empty `?dir=` travels so its refusal can be read.
    sort: sp.get("sort") ?? DEFAULT_QUERY_STATE.sort,
    dir: sp.get("dir") ?? DEFAULT_QUERY_STATE.dir,
    page: integerParam(sp.get("page"), DEFAULT_QUERY_STATE.page),
    size: integerParam(sp.get("size"), DEFAULT_QUERY_STATE.size),
    hide: hideParam(sp.get("hide"), hideable),
  };
}

function sameList(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

/**
 * `QueryState` to the query string the BROWSER shows. A value equal to its default emits no
 * key; `q` is appended verbatim and `URLSearchParams` does the encoding (no template
 * literal builds a query string here). `hide` is omitted exactly when it equals
 * `QUERY_DEFAULT_HIDE`; an empty list emits `hide=` (present, empty: show all).
 */
export function queryUrlParams(state: QueryState): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q !== null) params.append("q", state.q);
  if (state.sort !== DEFAULT_QUERY_STATE.sort) params.append("sort", state.sort);
  if (state.dir !== DEFAULT_QUERY_STATE.dir) params.append("dir", state.dir);
  if (state.page !== DEFAULT_QUERY_STATE.page) params.append("page", String(state.page));
  if (state.size !== DEFAULT_QUERY_STATE.size) params.append("size", String(state.size));
  if (!sameList(state.hide, QUERY_DEFAULT_HIDE)) params.append("hide", state.hide.join(","));
  return params;
}

/**
 * The `GET /query` request. `sort` and `dir` are always sent (the client default differs
 * from the API's), `limit` is omitted at the server's own default, `offset` is derived. The
 * parameter type is `QueryState` minus `hide`, so the body cannot read it.
 */
export function buildQueryRequest(state: Omit<QueryState, "hide">): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q !== null) params.append("q", state.q);
  params.append("sort", state.sort);
  params.append("dir", state.dir);
  if (state.size !== API_DEFAULT_PAGE_SIZE) params.append("limit", String(state.size));
  const offset = offsetFor(state);
  if (offset !== 0) params.append("offset", String(offset));
  return params;
}

/**
 * The `GET /query/export` request: `q`, `sort`, `dir`, the effective `hide` and, only when
 * given, the saved query's `name`. **`hide` is never omitted** (see the module comment):
 * the default state carries the seven default ids explicitly, and an empty list carries
 * `hide=` exactly.
 */
export function buildExportParams(
  state: QueryState,
  name?: string | null,
): URLSearchParams {
  const params = new URLSearchParams();
  if (state.q !== null) params.append("q", state.q);
  params.append("sort", state.sort);
  params.append("dir", state.dir);
  params.append("hide", state.hide.join(","));
  if (name !== undefined && name !== null) params.append("name", name);
  return params;
}

// --- The draft ---

export type DraftValue = string | string[] | [string, string];

export interface DraftCondition {
  field: string;
  op: string;
  /** What the operator typed or chose, held as text. Absent for no-value operators. */
  value?: DraftValue;
}

export interface DraftGroup {
  match: string;
  conditions: DraftCondition[];
}

export interface Draft {
  match: string;
  groups: DraftGroup[];
}

function deepFreeze<T extends object>(o: T): T {
  for (const v of Object.values(o)) {
    if (v !== null && typeof v === "object") deepFreeze(v);
  }
  return Object.freeze(o);
}

/** The empty builder: match all, one group match all, one condition with nothing chosen. */
export const EMPTY_DRAFT: Draft = deepFreeze({
  match: "all",
  groups: [{ match: "all", conditions: [{ field: "", op: "" }] }],
});

/**
 * The JSON each condition and group object came from, keyed by the object that
 * `parseDraftLenient` produced for it. Edits replace the object (the draft is immutable), so
 * an entry exists exactly while that part of the draft is unchanged since the parse.
 */
const PARSED_FROM = new WeakMap<object, unknown>();

export type WireResult =
  | { kind: "ok"; q: string }
  | { kind: "nonexistent"; group: number; condition: number; index: number };

type WireValue = string | number | string[] | number[];

interface WireCondition {
  field: string;
  op: string;
  value?: WireValue;
}

/** Operators that take no value. The server owns the list; this only avoids sending one. */
const NO_VALUE_OPS: ReadonlySet<string> = new Set([
  "is_empty",
  "is_not_empty",
  "no_reading",
  "is_true",
  "is_false",
]);

const INTEGER_TEXT = /^-?[0-9]+$/;

/** Number text matching `^-?[0-9]+$` becomes a JSON integer; anything else stays a string. */
function numberOrText(text: string): string | number {
  if (!INTEGER_TEXT.test(text)) return text;
  const n = Number(text);
  // An integer too large to be exact in a double is left as the text, for the server to refuse.
  return Number.isSafeInteger(n) ? n : text;
}

function vocabularyOrder(
  selected: readonly string[],
  vocabulary: readonly string[] | undefined,
): string[] {
  if (vocabulary === undefined) return [...selected];
  const chosen = new Set(selected);
  const inOrder = vocabulary.filter((v) => chosen.has(v));
  const known = new Set(vocabulary);
  // A value outside the vocabulary is not dropped: the server refuses it by name.
  return [...inOrder, ...selected.filter((v) => !known.has(v))];
}

/**
 * Serialise a draft to the v1 wire tree. Keys are emitted in the order `v`, `match`,
 * `groups` / `match`, `conditions` / `field`, `op`, `value`. No row is ever filtered.
 *
 * A time value that names a skipped local hour has no instant, so the whole result is
 * `{ kind: "nonexistent", group, condition, index }` (`index` is 0 for the single value or
 * the first of a pair, 1 for the second) and no string is produced: Run issues no request.
 */
export function draftToWire(
  draft: Draft,
  fieldTypes: ReadonlyMap<string, string>,
  vocabularies: ReadonlyMap<string, readonly string[]>,
): WireResult {
  const groups: unknown[] = [];
  for (let g = 0; g < draft.groups.length; g++) {
    const group = draft.groups[g];
    if (PARSED_FROM.has(group)) {
      groups.push(PARSED_FROM.get(group));
      continue;
    }
    const conditions: unknown[] = [];
    for (let c = 0; c < group.conditions.length; c++) {
      const cond = group.conditions[c];
      if (PARSED_FROM.has(cond)) {
        conditions.push(PARSED_FROM.get(cond));
        continue;
      }
      const wire: WireCondition = { field: cond.field, op: cond.op };
      const type = fieldTypes.get(cond.field);
      const raw = cond.value;
      if (raw !== undefined && !NO_VALUE_OPS.has(cond.op)) {
        const one = (text: string): string | number | "nonexistent" => {
          if (type === "number") return numberOrText(text);
          if (type === "time") {
            const r = localInputToIso(text);
            if (r.kind === "ok") return r.iso;
            if (r.kind === "nonexistent") return "nonexistent";
          }
          return text;
        };
        if (typeof raw === "string") {
          const v = one(raw);
          if (v === "nonexistent" && type === "time") {
            return { kind: "nonexistent", group: g, condition: c, index: 0 };
          }
          wire.value = v as string | number;
        } else if (cond.op === "any_of") {
          wire.value = vocabularyOrder(raw, vocabularies.get(cond.field));
        } else {
          const out: (string | number)[] = [];
          for (let i = 0; i < raw.length; i++) {
            const v = one(raw[i]);
            if (v === "nonexistent" && type === "time") {
              return { kind: "nonexistent", group: g, condition: c, index: i };
            }
            out.push(v as string | number);
          }
          wire.value = out as string[] | number[];
        }
      }
      conditions.push(wire);
    }
    groups.push({ match: group.match, conditions });
  }
  return { kind: "ok", q: JSON.stringify({ v: 1, match: draft.match, groups }) };
}

function isRecord(x: unknown): x is Record<string, unknown> {
  return x !== null && typeof x === "object" && !Array.isArray(x);
}

function textOf(x: unknown): string | null {
  if (typeof x === "string") return x;
  if (typeof x === "number" && Number.isFinite(x)) return String(x);
  return null;
}

/**
 * Read a `q` leniently, for DISPLAY only. Whatever groups and conditions are well-formed
 * objects become rows; unknown field, operator and value keys are kept verbatim so the row
 * can show `Not a query field` and its siblings; number values become their decimal text and
 * time instants become `datetime-local` text in browser local time. `null` and non-JSON give
 * the empty builder. The URL's own `q` is still what the server receives, and every
 * condition and group object returned is remembered with the JSON it came from, so
 * `draftToWire` re-emits it unchanged until an edit replaces it (review WR-01).
 */
export function parseDraftLenient(
  q: string | null,
  fieldTypes: ReadonlyMap<string, string>,
): Draft {
  if (q === null) return EMPTY_DRAFT;
  let tree: unknown;
  try {
    tree = JSON.parse(q);
  } catch {
    return EMPTY_DRAFT;
  }
  if (!isRecord(tree) || !Array.isArray(tree.groups)) return EMPTY_DRAFT;

  const groups: DraftGroup[] = [];
  for (const g of tree.groups) {
    if (!isRecord(g)) continue;
    const conditions: DraftCondition[] = [];
    if (Array.isArray(g.conditions)) {
      for (const c of g.conditions) {
        if (!isRecord(c)) continue;
        const field = typeof c.field === "string" ? c.field : "";
        const op = typeof c.op === "string" ? c.op : "";
        const cond: DraftCondition = { field, op };
        const isTime = fieldTypes.get(field) === "time";
        const shown = (x: unknown): string | null => {
          const t = textOf(x);
          if (t === null) return null;
          if (!isTime) return t;
          const local = isoToLocalInput(t);
          return local === "" ? t : local;
        };
        if (Array.isArray(c.value)) {
          const items = c.value.map(shown);
          if (items.every((i): i is string => i !== null)) {
            cond.value = op === "between" && items.length === 2 ? [items[0], items[1]] : items;
          }
        } else if (c.value !== undefined) {
          const t = shown(c.value);
          if (t !== null) cond.value = t;
        }
        PARSED_FROM.set(cond, c);
        conditions.push(cond);
      }
    }
    const group: DraftGroup = {
      match: typeof g.match === "string" ? g.match : "all",
      conditions: conditions.length > 0 ? conditions : [{ field: "", op: "" }],
    };
    PARSED_FROM.set(group, g);
    groups.push(group);
  }
  if (groups.length === 0) return EMPTY_DRAFT;
  return { match: typeof tree.match === "string" ? tree.match : "all", groups };
}

function sameValue(a: DraftValue | undefined, b: DraftValue | undefined): boolean {
  if (a === undefined || b === undefined) return a === b;
  if (typeof a === "string" || typeof b === "string") return a === b;
  return a.length === b.length && a.every((v, i) => v === b[i]);
}

/** Structural equality of two drafts (key order and missing-versus-undefined do not matter). */
export function draftEquals(a: Draft, b: Draft): boolean {
  if (a.match !== b.match || a.groups.length !== b.groups.length) return false;
  return a.groups.every((ga, i) => {
    const gb = b.groups[i];
    return (
      ga.match === gb.match &&
      ga.conditions.length === gb.conditions.length &&
      ga.conditions.every((ca, j) => {
        const cb = gb.conditions[j];
        return ca.field === cb.field && ca.op === cb.op && sameValue(ca.value, cb.value);
      })
    );
  });
}
