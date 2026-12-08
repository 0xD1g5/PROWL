/**
 * The /compare/map payload -> the model the comparison map draws. Pure: no Leaflet, no DOM.
 *
 * D-467 hidden statuses are filtered out before the model is built, so a hidden AP is never a
 * stack member, a cluster member or a badge; legend counts come from the whole payload and are
 * map counts, never headline figures (Pitfall 5). D-474 a stack's badge is its highest-ranked
 * visible badged status. D-477 the payload's randomized flag fills the locally_admin slot and
 * best_power rides along, so lensKeys works unchanged (Pitfall 6). D-481 tracks come one per
 * drive in session order. The stacking, radius circles and tier tally are readMap's: toLatLng
 * stays the only coordinate swap site, and no position is averaged or invented here.
 */

import type {
  CompareMap,
  CompareMapApFeature,
  CompareMapApProperties,
  CompareMapTrackFeature,
  CompareStatus,
  MapApFeature,
  SessionMap,
} from "../api/types.ts";
import { BADGED_STATUSES, STATUS_ORDER, type BadgedStatus } from "../format/compare.ts";
import { readMap, toLatLng, type LatLngPair, type MapModel } from "./features.ts";

export interface CompareTrack {
  index: number;
  sessionKey: string;
  segments: LatLngPair[][];
}

export interface CompareMapModel {
  model: MapModel;
  /** One entry per payload session, baseline first; null where the drive has no track. */
  tracks: Array<CompareTrack | null>;
  /** Index aligned with model.stacks. */
  stackTop: Array<BadgedStatus | null>;
  /**
   * The original compare properties of an adapted feature, looked up by BSSID (D-438: one
   * feature per BSSID in the payload). Identity-independent and non-throwing (CR-01): a feature
   * from an earlier model still resolves, and an unknown BSSID returns undefined.
   */
  compareOf: (f: MapApFeature) => CompareMapApProperties | undefined;
  /** Per-status counts over the whole payload, before the hidden filter. Map counts only. */
  legendCounts: Record<CompareStatus, number>;
  /** How many AP markers survive the hidden filter. */
  drawableCount: number;
}

const STATUS_SET: ReadonlySet<string> = new Set(STATUS_ORDER);

function isApFeature(
  f: CompareMap["features"][number],
): f is CompareMapApFeature {
  return f.properties.kind === "ap";
}

function isTrackFeature(
  f: CompareMap["features"][number],
): f is CompareMapTrackFeature {
  return f.properties.kind === "track";
}

/** The highest-ranked badged status among `statuses`, or null (persisting earns no badge). */
export function topStatus(statuses: Iterable<CompareStatus>): BadgedStatus | null {
  const present = new Set<string>(statuses);
  for (const s of BADGED_STATUSES) if (present.has(s)) return s;
  return null;
}

/** Every status present, zeros included, over the whole payload (hidden ignored). */
export function statusCounts(payload: CompareMap): Record<CompareStatus, number> {
  const out = {} as Record<CompareStatus, number>;
  for (const s of STATUS_ORDER) out[s] = 0;
  for (const f of payload.features) {
    if (isApFeature(f) && STATUS_SET.has(f.properties.status)) out[f.properties.status] += 1;
  }
  return out;
}

function adapt(f: CompareMapApFeature): MapApFeature {
  const p = f.properties;
  return {
    type: "Feature",
    properties: {
      kind: "ap",
      bssid: p.bssid,
      essid: p.essid,
      hidden: p.hidden,
      is_self: p.is_self,
      security_class: p.security_class,
      band: p.band,
      best_power: p.best_power,
      vendor: p.vendor,
      locally_admin: p.randomized,
      est_method: p.est_method,
      err_m: p.err_m,
      // XCK-03: the compare popup's TierLine reads the radius basis.
      err_basis: p.err_basis,
      crosscheck_reason: p.crosscheck_reason,
      radius_source_m: p.radius_source_m,
    },
    geometry: f.geometry,
  };
}

export function readCompareMap(
  payload: CompareMap,
  hidden: ReadonlySet<CompareStatus>,
): CompareMapModel {
  // CR-01: keyed by BSSID over the whole payload, never by object identity, so a popup still
  // holding a feature adapted by an earlier call resolves instead of throwing during render.
  const byBssid = new Map<string, CompareMapApProperties>();
  const adapted: MapApFeature[] = [];
  for (const f of payload.features) {
    if (!isApFeature(f)) continue;
    if (!byBssid.has(f.properties.bssid)) byBssid.set(f.properties.bssid, f.properties);
    if (hidden.has(f.properties.status)) continue;
    adapted.push(adapt(f));
  }

  // The five cross-check foreign members of SessionMap are optional and deliberately absent
  // here: the comparison payload serves none of them (XCK-04 is the route map).
  const shaped: SessionMap = {
    type: "FeatureCollection",
    features: adapted,
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
    placeholder_aps: 0,
    // The comparison map spans collectors; the legend variant is a session-map concern.
    collector_kind: null,
  };
  const model = readMap(shaped);

  const compareOf = (f: MapApFeature): CompareMapApProperties | undefined =>
    byBssid.get(f.properties.bssid);

  const trackBy = new Map<string, CompareMapTrackFeature>();
  for (const f of payload.features) {
    if (isTrackFeature(f) && !trackBy.has(f.properties.session_key)) {
      trackBy.set(f.properties.session_key, f);
    }
  }
  const tracks = payload.sessions.map((s, index): CompareTrack | null => {
    const t = trackBy.get(s.session_key);
    if (t === undefined || t.geometry === null) return null;
    return {
      index,
      sessionKey: s.session_key,
      segments: t.geometry.coordinates.map((ring) => ring.map(toLatLng)),
    };
  });

  const stackTop = model.stacks.map((st) =>
    topStatus(
      st.aps.flatMap((a) => {
        const c = compareOf(a);
        return c === undefined ? [] : [c.status];
      }),
    ),
  );

  return {
    model,
    tracks,
    stackTop,
    compareOf,
    legendCounts: statusCounts(payload),
    drawableCount: adapted.length,
  };
}
