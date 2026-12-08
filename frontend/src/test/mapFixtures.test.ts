/**
 * Census of the Phase 08 map fixtures (08-03 Task 1). Every figure is computed here with
 * simple loops of its own -- never through map/features.ts -- so the fixtures cannot be
 * checked by the code they exist to feed. A drifted fixture would make every later count
 * assertion pass for the wrong reason.
 */

import { describe, expect, it } from "vitest";

import type { MapApFeature, MapTrackFeature, SessionMap } from "../api/types.ts";
import { clusterSummary, type ClusterMember } from "../map/cluster.ts";
import { readMap, withoutSelf } from "../map/features.ts";
import { lensKeys, vendorRanking } from "../map/lens.ts";
import { markerStyle } from "../map/markerStyle.ts";
import {
  MAP_CLUSTER_CASES,
  mapClusterDiverse,
  mapClusterXl,
  MAP_PLANTED_SSID,
  MAP_PLANTED_VENDOR,
  MAP_RADIUS_FAR,
  MAP_RADIUS_NEAR,
  mapRefShaped,
  mapSample,
  mapTrackOnly,
  mapTrackless,
} from "./fixtures.ts";

function split(map: SessionMap): { aps: MapApFeature[]; track: MapTrackFeature } {
  const aps: MapApFeature[] = [];
  let track: MapTrackFeature | null = null;
  for (const f of map.features) {
    if (f.properties.kind === "ap") aps.push(f as MapApFeature);
    else track = f as MapTrackFeature;
  }
  expect(track).not.toBeNull();
  expect(map.features[map.features.length - 1]!.properties.kind).toBe("track");
  return { aps, track: track! };
}

function groups(aps: MapApFeature[]): Map<string, MapApFeature[]> {
  const out = new Map<string, MapApFeature[]>();
  for (const ap of aps) {
    const key = `${ap.geometry.coordinates[0]},${ap.geometry.coordinates[1]}`;
    const list = out.get(key) ?? [];
    list.push(ap);
    out.set(key, list);
  }
  return out;
}

describe("mapRefShaped", () => {
  it("reproduces every ref-drive map figure the UI pins", () => {
    const map = mapRefShaped();
    const { aps, track } = split(map);
    expect(aps.length).toBe(3426);
    expect(aps.filter((a) => a.properties.est_method === "strongest_sighting").length).toBe(3373);
    expect(aps.filter((a) => a.properties.est_method === "strongest_interp").length).toBe(53);
    expect(new Set(aps.map((a) => a.properties.bssid)).size).toBe(3426);

    const g = groups(aps);
    expect(g.size).toBe(1194);
    let largest = 0;
    let stacks = 0;
    let singletons = 0;
    let under = 0;
    for (const list of g.values()) {
      largest = Math.max(largest, list.length);
      if (list.length >= 2) stacks += 1;
      else singletons += 1;
      under += list.length - 1;
    }
    expect(largest).toBe(37);
    expect(stacks).toBe(638);
    expect(singletons).toBe(556);
    expect(under).toBe(2232);

    const triples = new Set<string>();
    let near = 0;
    let far = 0;
    for (const a of aps) {
      if (a.properties.est_method === "strongest_interp") {
        triples.add(`${a.geometry.coordinates[0]},${a.geometry.coordinates[1]},${a.properties.err_m}`);
        if (a.properties.err_m === MAP_RADIUS_NEAR) near += 1;
        if (a.properties.err_m === MAP_RADIUS_FAR) far += 1;
      } else {
        expect(a.properties.err_m).toBeNull();
      }
    }
    expect(triples.size).toBe(6);
    expect(near).toBe(52);
    expect(far).toBe(1);

    expect(track.properties.segments).toBe(8);
    expect(track.geometry?.coordinates.length).toBe(8);
    expect(map.unlocated_sightings).toBe(1382);
    expect(map.unpositioned_aps).toBe(255);
    expect(map.ambiguous_aps).toBe(0);
  });

  it("uses at most 5 decimals in every coordinate", () => {
    const map = mapRefShaped();
    const text = JSON.stringify(map.features);
    expect(/\d\.\d{6,}/.test(text)).toBe(false);
  });

  it("returns a fresh object per call", () => {
    expect(mapRefShaped()).not.toBe(mapRefShaped());
  });
});

describe("mapSample", () => {
  it("exercises every honesty case", () => {
    const map = mapSample();
    const { aps, track } = split(map);
    expect(aps.length).toBe(9);
    expect(track.properties.segments).toBe(3);
    expect(track.geometry?.coordinates.length).toBe(3);
    expect(groups(aps).size).toBe(6);

    let measured = 0;
    let withRadius = 0;
    let other = 0;
    for (const a of aps) {
      const m = a.properties.est_method;
      if (m === "strongest_sighting") measured += 1;
      else if (m === "strongest_interp" && a.properties.err_m !== null) withRadius += 1;
      else other += 1;
    }
    expect([measured, withRadius, other]).toEqual([4, 3, 2]);
    expect(aps.some((a) => a.properties.est_method === "future_method")).toBe(true);

    expect(aps.filter((a) => a.properties.essid === MAP_PLANTED_SSID).length).toBe(1);
    expect(
      aps.filter((a) => a.properties.essid === MAP_PLANTED_SSID && a.properties.vendor === MAP_PLANTED_VENDOR)
        .length,
    ).toBe(1);
    expect(aps.filter((a) => a.properties.vendor === null).length).toBe(1);
    expect(aps.filter((a) => a.properties.is_self).length).toBe(1);
    expect(aps.filter((a) => a.properties.essid === "" && a.properties.hidden).length).toBe(1);
    expect(map.unlocated_sightings).toBe(9);
    expect(map.unpositioned_aps).toBe(4);
    expect(map.ambiguous_aps).toBe(0);
  });
});

describe("mapTrackless and mapTrackOnly", () => {
  it("trackless: no APs, null geometry, zero counts", () => {
    const map = mapTrackless();
    const { aps, track } = split(map);
    expect(aps.length).toBe(0);
    expect(track.geometry).toBeNull();
    expect(track.properties.segments).toBe(0);
    expect([map.unlocated_sightings, map.unpositioned_aps, map.ambiguous_aps]).toEqual([0, 0, 0]);
  });

  it("track-only: 2 segments, counts 9 / 4 / 0", () => {
    const map = mapTrackOnly();
    const { aps, track } = split(map);
    expect(aps.length).toBe(0);
    expect(track.properties.segments).toBe(2);
    expect(track.geometry?.coordinates.map((s) => s.length)).toEqual([2, 3]);
    expect([map.unlocated_sightings, map.unpositioned_aps, map.ambiguous_aps]).toEqual([9, 4, 0]);
  });
});

// ---- Phase 10 cluster fixtures --------------------------------------------------------

/** The group's anchor: positions are k, k + 1, k + 2 around a multiple of 100. */
function anchorOf(ap: MapApFeature): number {
  const k = Math.round(-ap.geometry.coordinates[0] * 1000) - 111000;
  return Math.floor(k / 100) * 100;
}

function byAnchor(aps: MapApFeature[]): Map<number, MapApFeature[]> {
  const out = new Map<number, MapApFeature[]>();
  for (const ap of aps) {
    const list = out.get(anchorOf(ap)) ?? [];
    list.push(ap);
    out.set(anchorOf(ap), list);
  }
  return out;
}

function membersOf(group: MapApFeature[], ranking: ReturnType<typeof vendorRanking>): ClusterMember[] {
  return group.map((a) => ({
    keys: lensKeys(a.properties, ranking),
    kind: markerStyle(a.properties.est_method, a.properties.err_m).kind,
  }));
}

describe("mapClusterDiverse", () => {
  it("every case summarises as its expectation says", () => {
    const { aps } = split(mapClusterDiverse());
    const ranking = vendorRanking(aps);
    const groups = byAnchor(aps);
    for (const [name, c] of Object.entries(MAP_CLUSTER_CASES)) {
      const group = groups.get(c.anchor)!;
      expect(group.length, name).toBe(c.count);
      const s = clusterSummary(membersOf(group, ranking));
      expect(s.count, name).toBe(c.count);
      const e = c.expect;
      if (e.security !== undefined) expect(s.security, name).toBe(e.security);
      if (e.band !== undefined) expect(s.band, name).toBe(e.band);
      if (e.bands !== undefined) expect(s.bands, name).toEqual(e.bands);
      if (e.vendor !== undefined) expect(s.vendor, name).toBe(e.vendor);
      if (e.signal !== undefined) expect(s.signal, name).toBe(e.signal);
      if (e.estimated !== undefined) expect(s.estimated, name).toBe(e.estimated);
    }
  });

  it("without self APs the counts shrink and selfOnlyWep reads wpa2", () => {
    const { aps } = split(withoutSelf(mapClusterDiverse()));
    const ranking = vendorRanking(aps);
    const groups = byAnchor(aps);
    for (const [name, c] of Object.entries(MAP_CLUSTER_CASES)) {
      expect(groups.get(c.anchor)!.length, name).toBe(c.countWithoutSelf);
    }
    const s = clusterSummary(membersOf(groups.get(MAP_CLUSTER_CASES.selfOnlyWep.anchor)!, ranking));
    expect(s.security).toBe("wpa2");
    expect(readMap(withoutSelf(mapClusterDiverse())).aps.length).toBe(aps.length);
  });

  it("every mark-forming group has a distinct member count, with and without self", () => {
    for (const payload of [mapClusterDiverse(), withoutSelf(mapClusterDiverse())]) {
      const sizes = Array.from(byAnchor(split(payload).aps).values()).map((g) => g.length);
      expect(sizes.length).toBe(23);
      expect(new Set(sizes).size).toBe(sizes.length);
    }
  });

  it("no ballast count equals any case count", () => {
    const { aps } = split(mapClusterDiverse());
    const caseAnchors = new Set(Object.values(MAP_CLUSTER_CASES).map((c) => c.anchor));
    const caseCounts = new Set(
      Object.values(MAP_CLUSTER_CASES).flatMap((c) => [c.count, c.countWithoutSelf]),
    );
    const ballast = Array.from(byAnchor(aps).entries()).filter(([k]) => !caseAnchors.has(k));
    expect(ballast.length).toBe(7);
    for (const [, g] of ballast) expect(caseCounts.has(g.length)).toBe(false);
  });

  it("vendorOther's vendor ranks ninth and the planted strings exist", () => {
    const { aps } = split(mapClusterDiverse());
    const ranking = vendorRanking(aps);
    expect(ranking.size).toBe(8);
    expect(ranking.has("Vendor Z")).toBe(false);
    expect(aps.some((a) => a.properties.vendor === MAP_PLANTED_VENDOR)).toBe(true);
    expect(aps.some((a) => a.properties.essid === MAP_PLANTED_SSID)).toBe(true);
  });

  it("pureStack sits on one position; others spread over three", () => {
    const { aps } = split(mapClusterDiverse());
    const groups = byAnchor(aps);
    const positions = (g: MapApFeature[]): number =>
      new Set(g.map((a) => a.geometry.coordinates.join(","))).size;
    expect(positions(groups.get(MAP_CLUSTER_CASES.pureStack.anchor)!)).toBe(1);
    expect(positions(groups.get(MAP_CLUSTER_CASES.oneBand.anchor)!)).toBe(3);
  });

  it("uses at most 5 decimals and returns a fresh object per call", () => {
    const map = mapClusterDiverse();
    expect(map).not.toBe(mapClusterDiverse());
    expect(mapClusterXl()).not.toBe(mapClusterXl());
    const coords = split(map).aps.flatMap((a) => a.geometry.coordinates);
    for (const c of coords) expect(String(c).split(".")[1]?.length ?? 0).toBeLessThanOrEqual(5);
  });
});

describe("mapClusterXl", () => {
  it("is 1,380 measured APs over 3 positions", () => {
    const { aps } = split(mapClusterXl());
    expect(aps.length).toBe(1380);
    expect(new Set(aps.map((a) => a.geometry.coordinates.join(","))).size).toBe(3);
    expect(aps.every((a) => a.properties.est_method === "strongest_sighting")).toBe(true);
  });
});
