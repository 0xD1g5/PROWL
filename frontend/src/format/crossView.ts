/**
 * The one builder for every session-scoped cross-view link: network table, route map, PQC
 * posture page of the same session.
 *
 * D-290 hide-self rides the URL from view to view: `hide_self=true` when on, NO key when
 * off (the default emits nothing, following tableState.ts and mapState.ts). No storage is
 * read or written here (D-102 stays the storage contract).
 * D-292 the map's lens is never carried: a sibling map link always opens on the default
 * (security) lens, so `mapUrlParams` is called with `lens: "security"` and emits no key.
 * D-293 no other table state is carried: filters, sort, page, size and hidden columns are
 * the table's own; the networks view is built from `DEFAULT_TABLE_STATE`.
 * D-294 the siblings are `/sessions/{id}/networks`, `/sessions/{id}/map`, `/sessions/{id}/pqc`.
 *
 * D-403 (Phase 17) every generated session link carries `k=<session_key>`; this module is
 * the only place a `/sessions/${...}` path is built (plan 17-19 adds a source census).
 *
 * Phase 19 D-456: the compare paths (`/compare`, `/compare/map`) are owned here too, via
 * `compareUrl`. Table <-> map links carry `k` (all, in order), `randomized` and `hide_self`
 * only (D-292/D-293 precedent); `bssid`/`status`/`sort` only when explicitly given (D-478).
 *
 * Router-relative: the path is handed to `<Link to>`, and the `/app` basename comes from
 * main.tsx. Writing `/app` here renders `/app/app/...` (measured, SessionCard.tsx). Callers
 * pass an id that already passed their own digits-only gate.
 */

import { DEFAULT_RADIUS_M } from "./compareRadius.ts";
import { mapUrlParams } from "./mapState.ts";
import { DEFAULT_TABLE_STATE, tableUrlParams } from "./tableState.ts";

export type SessionView = "networks" | "map" | "pqc";

function viewParams(view: SessionView, hideSelf: boolean): URLSearchParams {
  switch (view) {
    case "networks":
      return tableUrlParams({ ...DEFAULT_TABLE_STATE, hideSelf });
    case "map":
      return mapUrlParams({ lens: "security", hideSelf });
    case "pqc": {
      const q = new URLSearchParams();
      if (hideSelf) q.set("hide_self", "true");
      return q;
    }
  }
}

/**
 * The one place a `/sessions/${id}/${view}` path is built (D-403, Phase 17). Every generated
 * session link carries `k=<session_key>` last, URL-encoded, whenever a key is given; an
 * existing `k` in `params` is replaced, never duplicated. The key is a required
 * `string | null` so a caller must choose a key or an explicit null.
 */
export function sessionUrl(
  id: number,
  view: SessionView,
  params: URLSearchParams,
  key: string | null,
): string {
  const query = withSessionKey(params, key).toString();
  const path = `/sessions/${id}/${view}`;
  return query === "" ? path : `${path}?${query}`;
}

/** A copy of `params` with `k` set last when a key is given (URL writers re-add it). */
export function withSessionKey(params: URLSearchParams, key: string | null): URLSearchParams {
  const out = new URLSearchParams(params);
  if (key !== null && key !== "") {
    out.delete("k");
    out.set("k", key);
  }
  return out;
}

export function sessionViewHref(
  id: number,
  view: SessionView,
  carry: { hideSelf: boolean; key: string | null },
): string {
  return sessionUrl(id, view, viewParams(view, carry.hideSelf), carry.key);
}

export type CompareView = "table" | "map";

/** The one builder of /compare and /compare/map paths (D-456). Keys keep URL order. */
export function compareUrl(
  view: CompareView,
  keys: readonly string[],
  carry: {
    randomized: "exclude" | "include" | "only";
    hideSelf: boolean;
    bssid?: string;
    status?: string;
    sort?: string;
    radiusM?: string | null;
  },
): string {
  const params = new URLSearchParams();
  for (const key of keys) params.append("k", key);
  if (carry.randomized !== "exclude") params.append("randomized", carry.randomized);
  if (carry.hideSelf) params.append("hide_self", "true");
  if (typeof carry.radiusM === "string" && carry.radiusM !== String(DEFAULT_RADIUS_M)) {
    params.append("radius_m", carry.radiusM);
  }
  if (carry.bssid !== undefined) params.append("bssid", carry.bssid);
  if (carry.status !== undefined) params.append("status", carry.status);
  if (carry.sort !== undefined) params.append("sort", carry.sort);
  const path = view === "map" ? "/compare/map" : "/compare";
  const query = params.toString();
  return query === "" ? path : `${path}?${query}`;
}
