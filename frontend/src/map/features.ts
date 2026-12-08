/**
 * Payload -> everything the map draws. Pure: no Leaflet import.
 *
 * D-80: counts are read off the parsed JSON before Leaflet sees anything (the GeoJSON
 * factory drops foreign members, so it is never used). D-81: the coordinate swap happens
 * in exactly one place, toLatLng, because a transposition is silent. D-73: track rings
 * are never joined. D-207/D-222: radius is verbatim, and there is one circle per
 * distinct exact (position, radius) pair; coordinates and radii are bit copies, so exact
 * equality is valid and rounding is the failure mode. D-221: stacks group by exact
 * coordinate in served order. D-209: tallies count served features. 08-REVIEW IN-02: only a
 * feature whose kind is "ap" is an AP, so an unknown future kind is drawn as nothing rather
 * than as an AP.
 */

import type { MapApFeature, MapTrackFeature, SessionMap } from "../api/types.ts";
import { markerStyle, type MarkerKind } from "./markerStyle.ts";

export type LatLngPair = [number, number];

export interface MapCounts {
  unlocatedSightings: number;
  unpositionedAps: number;
  ambiguousAps: number;
  placeholderAps: number;
}

export interface MapStack {
  latLng: LatLngPair;
  aps: MapApFeature[];
}

export interface RadiusCircle {
  latLng: LatLngPair;
  radiusM: number;
}

/** One outlier connector, endpoints already swapped to Leaflet order (D-81). */
export interface OutlierLine {
  from: LatLngPair;
  to: LatLngPair;
  residualM: number;
}

/**
 * The served cross-check members (XCK-04). `state` is null where none is served (airodump,
 * the compare-adapted payload); the browser decides no state and filters no outlier (D-644).
 */
export interface MapOutliers {
  state: "value" | "na" | "unknown" | null;
  count: number | null;
  /** The served outlier_m, for the legend note; null where none is served. */
  outlierM: number | null;
  lines: OutlierLine[];
}

export interface MapModel {
  counts: MapCounts;
  track: { segments: LatLngPair[][]; segmentCount: number } | null;
  aps: MapApFeature[];
  stacks: MapStack[];
  positions: number;
  circles: RadiusCircle[];
  tally: Record<MarkerKind, number>;
  /** The floor_m the server served on the single-session map; null where none is served (D-80). */
  floorM: number | null;
  outliers: MapOutliers;
}

/** GeoJSON [lon, lat] -> Leaflet [lat, lng]. The only swap site. */
export function toLatLng(c: [number, number]): LatLngPair {
  return [c[1], c[0]];
}

/**
 * The payload minus every self AP (D-235). Filtering before readMap means stacks, circles,
 * tallies and positions follow for free. R-09-17: callers keep the unfiltered model for
 * `drawable`, the vendor ranking and the hidden-self figure. The track feature and the three
 * top-level counts are kept; the outlier connectors follow the kept dots; the input is not
 * mutated.
 */
export function withoutSelf(payload: SessionMap): SessionMap {
  const features = payload.features.filter(
    (f) => f.properties.kind === "track" || !(f as MapApFeature).properties.is_self,
  );
  // 26 review WR-01: an outlier entry carries no MAC (T-26-25), but its `from` is a bit copy
  // of the drawn AP's own coordinate, so a connector is kept only while a dot is still drawn
  // at that exact position. Hiding a self AP never leaves a line starting at an empty spot,
  // and the legend count follows the kept lines.
  const outliers = payload.position_outliers;
  if (outliers === undefined) return { ...payload, features };
  const drawnAt = new Set<string>();
  for (const f of features) {
    if (f.properties.kind !== "ap") continue;
    const [lon, lat] = (f as MapApFeature).geometry.coordinates;
    drawnAt.add(`${lon},${lat}`);
  }
  const kept = outliers.filter((o) => drawnAt.has(`${o.from[0]},${o.from[1]}`));
  const servedCount = payload.position_outlier_count;
  return {
    ...payload,
    features,
    position_outliers: kept,
    position_outlier_count: typeof servedCount === "number" ? kept.length : servedCount,
  };
}

export function readMap(payload: SessionMap): MapModel {
  const counts: MapCounts = {
    unlocatedSightings: payload.unlocated_sightings,
    unpositionedAps: payload.unpositioned_aps,
    ambiguousAps: payload.ambiguous_aps,
    placeholderAps: payload.placeholder_aps,
  };

  const aps: MapApFeature[] = [];
  let trackFeature: MapTrackFeature | null = null;
  for (const f of payload.features) {
    if (f.properties.kind === "track") {
      if (trackFeature === null) trackFeature = f as MapTrackFeature;
    } else if (f.properties.kind === "ap") {
      aps.push(f as MapApFeature);
    }
  }

  const geometry = trackFeature === null ? null : trackFeature.geometry;
  const track =
    trackFeature !== null && geometry !== null
      ? {
          segments: geometry.coordinates.map((ring) => ring.map(toLatLng)),
          segmentCount: trackFeature.properties.segments,
        }
      : null;

  const stackMap = new Map<string, MapStack>();
  const circleKeys = new Set<string>();
  const circles: RadiusCircle[] = [];
  const tally: Record<MarkerKind, number> = { measured: 0, interpolated: 0, native: 0, other: 0 };

  for (const ap of aps) {
    const [lon, lat] = ap.geometry.coordinates;
    const key = `${lon},${lat}`;
    let stack = stackMap.get(key);
    if (stack === undefined) {
      stack = { latLng: toLatLng(ap.geometry.coordinates), aps: [] };
      stackMap.set(key, stack);
    }
    stack.aps.push(ap);

    const style = markerStyle(ap.properties.est_method, ap.properties.err_m);
    tally[style.kind] += 1;
    if (style.hasCircle && ap.properties.err_m !== null) {
      const ckey = `${lon},${lat},${ap.properties.err_m}`;
      if (!circleKeys.has(ckey)) {
        circleKeys.add(ckey);
        circles.push({ latLng: toLatLng(ap.geometry.coordinates), radiusM: ap.properties.err_m });
      }
    }
  }

  const stacks = Array.from(stackMap.values());
  const floorM = typeof payload.floor_m === "number" ? payload.floor_m : null;
  const outliers: MapOutliers = {
    state: payload.position_check_state?.state ?? null,
    count: typeof payload.position_outlier_count === "number" ? payload.position_outlier_count : null,
    outlierM: typeof payload.outlier_m === "number" ? payload.outlier_m : null,
    lines: (payload.position_outliers ?? []).map((o) => ({
      from: toLatLng(o.from),
      to: toLatLng(o.to),
      residualM: o.residual_m,
    })),
  };
  return { counts, track, aps, stacks, positions: stacks.length, circles, tally, floorM, outliers };
}
