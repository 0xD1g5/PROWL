/**
 * The pure cluster model for the route map.
 *
 * D-240..D-244 what a cluster says under each lens (most severe, striped, strongest, one
 * vendor or mixed, estimated when any member is). D-249 the clustering cut-off.
 * R-10-1 severity ties resolve by legend order. R-10-2 the measured radius.
 * R-10-5 five size tiers and their hit boxes.
 *
 * Rules: No Leaflet, no DOM, no paint, no rounding (no Math.). Output keys come only from
 * LensKeys or the literal "mixed", so no wire text can reach a mark.
 */

import {
  LENS_ORDER,
  lensRank,
  type BandKey,
  type LensKeys,
  type SecurityKey,
  type SignalKey,
  type VendorKey,
} from "./lens.ts";
import type { CompareStatus } from "../api/types.ts";
import { SOLID_KINDS, type MarkerKind } from "./markerStyle.ts";

/** Clustering stops at this zoom: unclustered AT 18 AND ABOVE. The plugin README states
 * disableClusteringAtZoom backwards (RESEARCH Pitfall 4). */
export const CLUSTER_OFF_ZOOM = 18;

/** ref-drive measured 0 overlapping 44 px marks at every clustered zoom, 17 marks at the 1280 fit. */
export function clusterRadiusPx(zoom: number): number {
  return zoom <= 14 ? 60 : 80;
}

/** Mirrors --touch-min. */
export const CLUSTER_HIT_MIN = 44;

export type ClusterSize = "s" | "m" | "l" | "xl" | "xxl";

/** Mirrors --map-cluster-d-*. */
export const CLUSTER_D: Readonly<Record<ClusterSize, number>> = {
  s: 32,
  m: 36,
  l: 44,
  xl: 60,
  xxl: 68,
};

export function clusterSize(n: number): ClusterSize {
  if (n < 10) return "s";
  if (n < 100) return "m";
  if (n < 1000) return "l";
  if (n < 10000) return "xl";
  return "xxl";
}

/** The icon box side: the larger of the touch minimum and the mark diameter. */
export function clusterIconSide(n: number): number {
  const d = CLUSTER_D[clusterSize(n)];
  return d > CLUSTER_HIT_MIN ? d : CLUSTER_HIT_MIN;
}

/** D-241 stripe order, whatever order the members were served in. */
export const BAND_STRIPE_ORDER: readonly BandKey[] = LENS_ORDER.band;

export interface ClusterMember {
  keys: LensKeys;
  kind: MarkerKind;
  /** Comparison map only (D-468); absent on the single-drive map. */
  status?: CompareStatus;
}

/** The statuses a cluster's change count tallies (D-468). */
const CHANGE_STATUSES: ReadonlySet<string> = new Set(["new", "gone", "changed"]);

export interface ClusterSummary {
  count: number;
  security: SecurityKey;
  signal: SignalKey;
  band: BandKey | "mixed";
  bands: readonly BandKey[];
  vendor: VendorKey | "mixed";
  estimated: boolean;
  /** Members that are new, gone or changed (D-468). Never part of the severity ring. */
  changes: number;
}

/**
 * What a cluster says under each lens, in one pass.
 *
 * Security is the MAXIMUM severity rank, never the majority (D-240). The spec ranks
 * "WPA3/enterprise" as one level while D-230 paints them differently, so equal ranks
 * resolve to the key FIRST in LENS_ORDER.security (wpa3 beats enterprise, R-10-1).
 */
export function clusterSummary(members: readonly ClusterMember[]): ClusterSummary {
  if (members.length === 0) {
    return {
      count: 0,
      security: "none",
      signal: "none",
      band: "unknown",
      bands: [],
      vendor: "none",
      estimated: false,
      changes: 0,
    };
  }
  const secOrder = LENS_ORDER.security;
  let security = members[0].keys.security;
  let secRank = lensRank("security", members[0].keys);
  let signal = members[0].keys.signal;
  let sigRank = lensRank("signal", members[0].keys);
  const bandSet = new Set<BandKey>();
  const vendor0 = members[0].keys.vendor;
  let sameVendor = true;
  let estimated = false;
  let changes = 0;
  for (const m of members) {
    const r = lensRank("security", m.keys);
    if (
      r > secRank ||
      (r === secRank && secOrder.indexOf(m.keys.security) < secOrder.indexOf(security))
    ) {
      security = m.keys.security;
      secRank = r;
    }
    const sr = lensRank("signal", m.keys);
    if (sr > sigRank) {
      signal = m.keys.signal;
      sigRank = sr;
    }
    bandSet.add(m.keys.band);
    if (m.keys.vendor !== vendor0) sameVendor = false;
    // D-594: only measured or native members keep a cluster solid.
    if (!SOLID_KINDS.has(m.kind)) estimated = true;
    if (m.status !== undefined && CHANGE_STATUSES.has(m.status)) changes += 1;
  }
  const bands = LENS_ORDER.band.filter((b) => bandSet.has(b));
  return {
    count: members.length,
    security,
    signal,
    band: bands.length === 1 ? bands[0] : "mixed",
    bands,
    vendor: sameVendor ? vendor0 : "mixed",
    estimated,
    changes,
  };
}
