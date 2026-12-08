/**
 * The pure lens model for the route map.
 *
 * D-226 the lens is URL state and an unrecognised value falls back to security. D-230,
 * D-231, D-232 the four lenses and their closed categories. R-09-1 draw-order ranks.
 * R-09-3 null security is its own key. R-09-17 the vendor ranking is computed on the
 * unfiltered APs by the caller. R-09-21 counts are pre-seeded so zeros show.
 *
 * Rules: every key comes from a closed set through a ReadonlySet/ReadonlyMap own-membership
 * test, never an object literal indexed by wire or URL text (06 WR-01). The paint lives in
 * CSS, never here. Vendor counting uses a Map because a vendor named `__proto__` corrupts
 * an object counter. No Leaflet, no rounding.
 */

import type { MapApFeature, MapApProperties } from "../api/types.ts";

export type Lens = "security" | "band" | "vendor" | "signal";

export const LENSES: readonly Lens[] = ["security", "band", "vendor", "signal"];

const LENS_SET: ReadonlySet<string> = new Set(["band", "vendor", "signal"]);

/** Exact-case: anything but band, vendor or signal is security (D-226). */
export function parseLens(raw: string | null): Lens {
  return raw !== null && LENS_SET.has(raw) ? (raw as Lens) : "security";
}

export type SecurityKey =
  | "wep"
  | "open"
  | "wpa"
  | "wpa2"
  | "wpa3_transition"
  | "wpa3"
  | "enterprise"
  | "unknown"
  | "none";
export type BandKey = "2.4" | "5" | "6" | "unknown";
export type VendorKey =
  | "v0"
  | "v1"
  | "v2"
  | "v3"
  | "v4"
  | "v5"
  | "v6"
  | "v7"
  | "other"
  | "rand"
  | "none";
export type SignalKey = "s1" | "s2" | "s3" | "s4" | "s5" | "none";
export type LensKey = SecurityKey | BandKey | VendorKey | SignalKey;

export interface LensKeys {
  security: SecurityKey;
  band: BandKey;
  vendor: VendorKey;
  signal: SignalKey;
}

/** vendor -> rank 0..7; insertion order is rank order. */
export type VendorRanking = ReadonlyMap<string, number>;

const SECURITY_CLASSES: ReadonlySet<string> = new Set([
  "wep",
  "open",
  "wpa",
  "wpa2",
  "wpa3_transition",
  "wpa3",
  "enterprise",
  "unknown",
]);

const BANDS: ReadonlySet<string> = new Set(["2.4", "5", "6", "unknown"]);

export function securityKey(v: string | null): SecurityKey {
  if (v === null) return "none";
  return SECURITY_CLASSES.has(v) ? (v as SecurityKey) : "unknown";
}

export function bandKey(v: string | null): BandKey {
  return v !== null && BANDS.has(v) ? (v as BandKey) : "unknown";
}

/** Fixed bins, the same for every session. Null and exactly -1 are no reading. */
export function signalKey(p: number | null): SignalKey {
  if (p === null || p === -1) return "none";
  if (p >= -60) return "s5";
  if (p >= -70) return "s4";
  if (p >= -80) return "s3";
  if (p >= -90) return "s2";
  return "s1";
}

export function vendorKey(p: MapApProperties, ranking: VendorRanking): VendorKey {
  // (1) Randomized first, whatever the vendor string (spec section 11).
  if (p.locally_admin === true) return "rand";
  // (2) No vendor match.
  if (p.vendor === null) return "none";
  // (3) Ranked vendors v0..v7.
  const rank = ranking.get(p.vendor);
  if (rank !== undefined) return `v${rank}` as VendorKey;
  // (4) Every other named vendor.
  return "other";
}

export function lensKeys(p: MapApProperties, ranking: VendorRanking): LensKeys {
  return {
    security: securityKey(p.security_class),
    band: bandKey(p.band),
    vendor: vendorKey(p, ranking),
    signal: signalKey(p.best_power),
  };
}

const SECURITY_RANK: ReadonlyMap<string, number> = new Map([
  ["none", 0],
  ["unknown", 1],
  ["enterprise", 2],
  ["wpa3", 2],
  ["wpa3_transition", 3],
  ["wpa2", 4],
  ["wpa", 5],
  ["open", 6],
  ["wep", 7],
]);

const SIGNAL_RANK: ReadonlyMap<string, number> = new Map([
  ["none", 0],
  ["s1", 1],
  ["s2", 2],
  ["s3", 3],
  ["s4", 4],
  ["s5", 5],
]);

/** Draw-order rank: the highest paints last (on top). Band and vendor are constant. */
export function lensRank(lens: Lens, keys: LensKeys): number {
  if (lens === "security") return SECURITY_RANK.get(keys.security) ?? 0;
  if (lens === "signal") return SIGNAL_RANK.get(keys.signal) ?? 0;
  return 0;
}

/** Legend row order for the lenses whose rows do not depend on the ranking. */
export const LENS_ORDER: {
  readonly security: readonly SecurityKey[];
  readonly band: readonly BandKey[];
  readonly signal: readonly SignalKey[];
} = {
  security: ["wep", "open", "wpa", "wpa2", "wpa3_transition", "wpa3", "enterprise", "unknown", "none"],
  band: ["2.4", "5", "6", "unknown"],
  signal: ["s5", "s4", "s3", "s2", "s1", "none"],
};

/** Legend row order: vendor's ranked part follows the ranking size. */
export function lensOrder(lens: Lens, ranking: VendorRanking): readonly LensKey[] {
  if (lens === "vendor") {
    const ranked: LensKey[] = [];
    for (let r = 0; r < ranking.size; r += 1) ranked.push(`v${r}` as VendorKey);
    return [...ranked, "other", "rand", "none"];
  }
  return LENS_ORDER[lens];
}

const MAX_RANKED = 8;

/** Top 8 named vendors by count, ties by ordinal name. Randomized and null are excluded. */
export function vendorRanking(aps: readonly MapApFeature[]): VendorRanking {
  const counts = new Map<string, number>();
  for (const ap of aps) {
    const p = ap.properties;
    if (p.locally_admin === true || p.vendor === null) continue;
    counts.set(p.vendor, (counts.get(p.vendor) ?? 0) + 1);
  }
  const sorted = Array.from(counts.entries()).sort((a, b) => {
    if (a[1] !== b[1]) return b[1] - a[1];
    return a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0;
  });
  const ranking = new Map<string, number>();
  sorted.slice(0, MAX_RANKED).forEach(([name], rank) => ranking.set(name, rank));
  return ranking;
}

export function rankedVendors(ranking: VendorRanking): string[] {
  return Array.from(ranking.keys());
}

/** Per-key counts, every key of the lens present (zeros included); sums to aps.length. */
export function lensCounts(
  aps: readonly MapApFeature[],
  lens: Lens,
  ranking: VendorRanking,
): ReadonlyMap<LensKey, number> {
  const counts = new Map<LensKey, number>();
  for (const key of lensOrder(lens, ranking)) counts.set(key, 0);
  for (const ap of aps) {
    const key: LensKey = lensKeys(ap.properties, ranking)[lens];
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return counts;
}
