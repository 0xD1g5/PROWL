/**
 * The comparison's URL <-> state <-> API translation (D-290: the URL is the single source of
 * truth; D-456: the compare URL carries session keys as repeated `k` params, never ids).
 *
 * Rules pinned here:
 * - `k` is read in URL order, empty values dropped, duplicates KEPT and sent so the server
 *   refuses them (D-457); the client never "corrects" a link.
 * - The UI default sort is `status asc` (D-460) and `sort`/`dir` are always sent (R-1).
 * - `hide_self` is `true` or absent, never empty (`hide_self=` is a 422).
 * - `randomized` is allowlisted (exclude / include / only); anything else is `exclude`.
 * - `hidden` (map, D-467, D-482): absent = {not_re_surveyed}; literal `none` = show all;
 *   unknown tokens are ignored without rewriting the URL; empty `hidden=` is the default,
 *   not show-all. The writer emits canonical rank order.
 * - `hide` (table columns, D-463) is display-only, parsed through tableState's `hideParam`
 *   with compare's own hideable ids and an EMPTY default.
 * - The request carries the keys once, as `scope` JSON through URLSearchParams (T-19-16:
 *   a key holding `&` or `=` cannot smuggle a parameter). `k` and baseline never go on the
 *   wire (D-455).
 * Pure: no React, no fetch.
 */

import type { CompareStatus } from "../api/types.ts";
import { parseLens, type Lens } from "../map/lens.ts";
import { STATUS_ORDER } from "./compare.ts";
import { DEFAULT_RADIUS_M, RADIUS_STOPS_M } from "./compareRadius.ts";
import {
  booleanParam,
  hideParam,
  integerParam,
  offsetFor,
} from "./tableState.ts";

export { DEFAULT_RADIUS_M, RADIUS_STOPS_M };

export type Randomized = "exclude" | "include" | "only";

export const DEFAULT_COMPARE_SORT = "status";
export const DEFAULT_COMPARE_DIR = "asc";
const API_DEFAULT_PAGE_SIZE = 50;

/** The default sort when the status filter is `changed`: downgrades first (D-487, D-507). */
export const SECURITY_CHANGE_SORT = "security_change";

export const defaultSortFor = (status: string | null): string =>
  status === "changed" ? SECURITY_CHANGE_SORT : DEFAULT_COMPARE_SORT;

/** The one definition of the drives column group id (19-16 imports it). */
export const DRIVES_GROUP_ID = "drives";

/** UI-SPEC section 5 column order. `bssid` is never hideable. */
export const COMPARE_HIDEABLE_COLUMN_IDS: readonly string[] = [
  "essid",
  "status",
  "security_class",
  "band",
  "channel",
  "best_power",
  "vendor",
  DRIVES_GROUP_ID,
];
Object.freeze(COMPARE_HIDEABLE_COLUMN_IDS);

/** Nothing hidden by default; the network table's PQC defaults never apply here. */
export const DEFAULT_COMPARE_HIDE: readonly string[] = [];
Object.freeze(DEFAULT_COMPARE_HIDE);

/** The map hides not-re-surveyed networks until asked (D-467). */
export const DEFAULT_HIDDEN: ReadonlySet<CompareStatus> = new Set<CompareStatus>([
  "not_re_surveyed",
]);

export interface CompareTableState {
  keys: string[];
  status: string | null;
  randomized: Randomized;
  hideSelf: boolean;
  sort: string;
  dir: string;
  page: number;
  size: number;
  hide: readonly string[];
  bssid: string | null;
  /** Raw `radius_m` URL text; null when absent. Never trimmed or snapped (D-490). */
  radiusM: string | null;
}

export interface CompareMapState {
  keys: string[];
  lens: Lens;
  randomized: Randomized;
  hideSelf: boolean;
  hidden: ReadonlySet<CompareStatus>;
  radiusM: string | null;
}

const RANDOMIZED_VALUES: ReadonlySet<string> = new Set(["include", "only"]);

function randomizedParam(raw: string | null): Randomized {
  return raw !== null && RANDOMIZED_VALUES.has(raw) ? (raw as Randomized) : "exclude";
}

function filterParam(raw: string | null): string | null {
  return raw === null || raw === "" ? null : raw;
}

/** Keys in URL order; empty dropped; duplicates kept (D-457). */
export function parseCompareKeys(sp: URLSearchParams): string[] {
  return sp.getAll("k").filter((k) => k !== "");
}

export function scopeJson(keys: readonly string[]): string {
  return JSON.stringify({ kind: "sessions", sessions: [...keys] });
}

function appendRadiusUrl(params: URLSearchParams, radiusM: string | null): void {
  if (radiusM !== null && radiusM !== String(DEFAULT_RADIUS_M)) params.append("radius_m", radiusM);
}

export function parseCompareTableState(sp: URLSearchParams): CompareTableState {
  return {
    keys: parseCompareKeys(sp),
    status: filterParam(sp.get("status")),
    randomized: randomizedParam(sp.get("randomized")),
    hideSelf: booleanParam(sp.get("hide_self")),
    // `??` not `||`: a present-but-empty sort travels so the server refuses it.
    sort: sp.get("sort") ?? defaultSortFor(filterParam(sp.get("status"))),
    dir: sp.get("dir") ?? DEFAULT_COMPARE_DIR,
    page: integerParam(sp.get("page"), 1),
    size: integerParam(sp.get("size"), API_DEFAULT_PAGE_SIZE),
    hide: hideParam(sp.get("hide"), COMPARE_HIDEABLE_COLUMN_IDS, DEFAULT_COMPARE_HIDE),
    bssid: filterParam(sp.get("bssid")),
    radiusM: sp.get("radius_m"),
  };
}

export function compareTableUrlParams(state: CompareTableState): URLSearchParams {
  const params = new URLSearchParams();
  for (const k of state.keys) params.append("k", k);
  if (state.status) params.append("status", state.status);
  if (state.randomized !== "exclude") params.append("randomized", state.randomized);
  if (state.hideSelf) params.append("hide_self", "true");
  if (state.sort !== defaultSortFor(state.status)) params.append("sort", state.sort);
  if (state.dir !== DEFAULT_COMPARE_DIR) params.append("dir", state.dir);
  if (state.page !== 1) params.append("page", String(state.page));
  if (state.size !== API_DEFAULT_PAGE_SIZE) params.append("size", String(state.size));
  const hiddenSet = new Set(state.hide);
  const hidden = COMPARE_HIDEABLE_COLUMN_IDS.filter((id) => hiddenSet.has(id));
  if (hidden.length > 0) params.append("hide", hidden.join(","));
  if (state.bssid) params.append("bssid", state.bssid);
  appendRadiusUrl(params, state.radiusM);
  return params;
}

export function buildCompareNetworksQuery(
  state: Omit<CompareTableState, "hide">,
): URLSearchParams {
  const params = new URLSearchParams();
  params.append("scope", scopeJson(state.keys));
  if (state.randomized !== "exclude") params.append("randomized", state.randomized);
  if (state.hideSelf) params.append("hide_self", "true");
  if (state.status) params.append("status", state.status);
  if (state.bssid) params.append("bssid", state.bssid);
  params.append("sort", state.sort);
  params.append("dir", state.dir);
  if (state.size !== API_DEFAULT_PAGE_SIZE) params.append("limit", String(state.size));
  const offset = offsetFor(state);
  if (offset !== 0) params.append("offset", String(offset));
  if (state.radiusM !== null) params.append("radius_m", state.radiusM);
  return params;
}

/** The CSV export query: the networks query without paging, plus the effective hide list. */
export function buildCompareExportQuery(state: CompareTableState): URLSearchParams {
  const params = new URLSearchParams();
  params.append("scope", scopeJson(state.keys));
  if (state.randomized !== "exclude") params.append("randomized", state.randomized);
  if (state.hideSelf) params.append("hide_self", "true");
  if (state.status) params.append("status", state.status);
  if (state.bssid) params.append("bssid", state.bssid);
  params.append("sort", state.sort);
  params.append("dir", state.dir);
  if (state.radiusM !== null) params.append("radius_m", state.radiusM);
  const hiddenSet = new Set(state.hide);
  params.append("hide", COMPARE_HIDEABLE_COLUMN_IDS.filter((id) => hiddenSet.has(id)).join(","));
  return params;
}

/**
 * WR-01: one interned set per canonical hidden list, so the same URL value always yields the
 * same set identity. parseCompareMapState runs on every render; a fresh set there would change
 * every memo keyed on `hidden` and tear down and rebuild every map layer on unrelated renders.
 * At most 2^6 entries exist (subsets of the six statuses), so the cache is bounded.
 */
const INTERNED_HIDDEN = new Map<string, ReadonlySet<CompareStatus>>([
  [STATUS_ORDER.filter((s) => DEFAULT_HIDDEN.has(s as CompareStatus)).join(","), DEFAULT_HIDDEN],
]);

function internHidden(statuses: readonly CompareStatus[]): ReadonlySet<CompareStatus> {
  const key = statuses.join(",");
  let set = INTERNED_HIDDEN.get(key);
  if (set === undefined) {
    set = new Set<CompareStatus>(statuses);
    INTERNED_HIDDEN.set(key, set);
  }
  return set;
}

function parseHidden(raw: string | null): ReadonlySet<CompareStatus> {
  if (raw === null || raw === "") return DEFAULT_HIDDEN;
  if (raw === "none") return internHidden([]);
  const asked = new Set(raw.split(","));
  return internHidden(STATUS_ORDER.filter((s) => asked.has(s)) as CompareStatus[]);
}

export function parseCompareMapState(sp: URLSearchParams): CompareMapState {
  return {
    keys: parseCompareKeys(sp),
    lens: parseLens(sp.get("lens")),
    randomized: randomizedParam(sp.get("randomized")),
    hideSelf: booleanParam(sp.get("hide_self")),
    hidden: parseHidden(sp.get("hidden")),
    radiusM: sp.get("radius_m"),
  };
}

export function compareMapUrlParams(state: CompareMapState): URLSearchParams {
  const params = new URLSearchParams();
  for (const k of state.keys) params.append("k", k);
  if (state.lens !== "security") params.append("lens", state.lens);
  if (state.randomized !== "exclude") params.append("randomized", state.randomized);
  if (state.hideSelf) params.append("hide_self", "true");
  const canonical = STATUS_ORDER.filter((s) => state.hidden.has(s as CompareStatus));
  const isDefault =
    canonical.length === DEFAULT_HIDDEN.size && canonical.every((s) => DEFAULT_HIDDEN.has(s as CompareStatus));
  if (!isDefault) params.append("hidden", canonical.length === 0 ? "none" : canonical.join(","));
  appendRadiusUrl(params, state.radiusM);
  return params;
}

export function buildCompareMapQuery(
  state: Pick<CompareMapState, "keys" | "randomized" | "hideSelf" | "radiusM">,
): URLSearchParams {
  const params = new URLSearchParams();
  params.append("scope", scopeJson(state.keys));
  if (state.randomized !== "exclude") params.append("randomized", state.randomized);
  if (state.hideSelf) params.append("hide_self", "true");
  if (state.radiusM !== null) params.append("radius_m", state.radiusM);
  return params;
}
