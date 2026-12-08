/**
 * The route map's URL state: `?lens=` and `?hide_self=`.
 *
 * D-226 the lens is URL state; an unrecognised value is ignored (security) and the URL is
 * not rewritten. D-235 hide-self parses with the table's own `booleanParam`, reused not
 * copied. The default emits no key, following `hide_self` in tableState.ts.
 */

import { parseLens, type Lens } from "../map/lens.ts";
import { booleanParam } from "./tableState.ts";

export interface MapState {
  lens: Lens;
  hideSelf: boolean;
}

export function parseMapState(sp: URLSearchParams): MapState {
  return { lens: parseLens(sp.get("lens")), hideSelf: booleanParam(sp.get("hide_self")) };
}

export function mapUrlParams(s: MapState): URLSearchParams {
  const q = new URLSearchParams();
  if (s.lens !== "security") q.set("lens", s.lens);
  if (s.hideSelf) q.set("hide_self", "true");
  return q;
}
