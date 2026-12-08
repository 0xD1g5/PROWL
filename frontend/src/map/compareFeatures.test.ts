import { describe, expect, it } from "vitest";

import type { CompareStatus } from "../api/types.ts";
import { COMPARE_TRACK_A_START, compareMapNativeSample, compareMapSample } from "../test/fixtures.ts";
import { readCompareMap, statusCounts, topStatus } from "./compareFeatures.ts";
import { lensKeys } from "./lens.ts";
import source from "./compareFeatures.ts?raw";

const none = new Set<CompareStatus>();
const ranking = { ranked: [], other: [] } as never;

describe("topStatus", () => {
  it("ranks by D-460 and ignores persisting", () => {
    expect(topStatus(["persisting", "new", "gone"])).toBe("gone");
    expect(topStatus(["persisting"])).toBeNull();
    expect(topStatus([])).toBeNull();
    expect(topStatus(["first_observed", "not_re_surveyed"])).toBe("not_re_surveyed");
  });
});

describe("statusCounts", () => {
  it("counts the whole payload with all six keys", () => {
    const c = statusCounts(compareMapSample());
    expect(Object.keys(c).sort()).toEqual(
      ["changed", "first_observed", "gone", "new", "not_re_surveyed", "persisting"],
    );
    expect(c).toMatchObject({ gone: 3, new: 2, changed: 1, persisting: 2, not_re_surveyed: 1, first_observed: 1 });
  });
  it("includes zeros", () => {
    const p = compareMapSample();
    p.features = p.features.filter((f) => f.properties.kind === "track");
    expect(Object.values(statusCounts(p)).every((n) => n === 0)).toBe(true);
  });
});

describe("readCompareMap radius basis (XCK-03, plan 26-07)", () => {
  const adaptedBy = (bssid: string) => {
    const r = readCompareMap(compareMapNativeSample(), none);
    return r.model.aps.find((a) => a.properties.bssid === bssid)!;
  };
  const bssidOf = (status: string, method: string) =>
    compareMapNativeSample().features.flatMap((f) =>
      f.properties.kind === "ap" && f.properties.status === status && f.properties.est_method === method
        ? [f.properties.bssid]
        : [],
    )[0]!;

  it("carries a native AP's basis, reason and source onto the adapted feature", () => {
    const p = adaptedBy(bssidOf("persisting", "native_peak")).properties;
    expect(p.err_m).toBe(1);
    expect(p.err_basis).toEqual({ state: "value", value: "tested", reason: null });
    expect(p.crosscheck_reason).toBeNull();
    expect(p.radius_source_m).toBe(0.08);
  });
  it("carries an interpolated AP's basis", () => {
    const p = adaptedBy(bssidOf("gone", "strongest_interp")).properties;
    expect(p.err_basis).toEqual({ state: "value", value: "interpolation", reason: null });
  });
  it("carries a track-placed airodump AP's basis", () => {
    const p = adaptedBy(bssidOf("gone", "strongest_sighting")).properties;
    expect(p.err_basis).toEqual({ state: "na", value: null, reason: "airodump" });
  });
  it("keeps the existing sample's status counts", () => {
    expect(statusCounts(compareMapSample())).toMatchObject({ gone: 3, new: 2, persisting: 2 });
  });
});

describe("readCompareMap", () => {
  it("filters hidden statuses before the model and keeps legend counts whole", () => {
    const r = readCompareMap(compareMapSample(), new Set<CompareStatus>(["not_re_surveyed"]));
    expect(r.model.aps.some((a) => r.compareOf(a)?.status === "not_re_surveyed")).toBe(false);
    expect(r.model.aps).toHaveLength(9);
    expect(r.drawableCount).toBe(9);
    expect(r.legendCounts.not_re_surveyed).toBe(1);
  });

  it("stack top follows the visible statuses", () => {
    const p = compareMapSample();
    const all = readCompareMap(p, none);
    const idx = all.model.stacks.findIndex((s) => s.aps.length === 2 && s.latLng[0] === 42.36);
    expect(all.stackTop[idx]).toBe("gone");
    const hid = readCompareMap(p, new Set<CompareStatus>(["gone"]));
    const idx2 = hid.model.stacks.findIndex((s) => s.latLng[0] === 42.36);
    expect(hid.stackTop[idx2]).toBe("new");
    const pers = all.model.stacks.findIndex((s) => s.latLng[0] === 42.38);
    expect(all.stackTop[pers]).toBeNull();
    expect(all.stackTop).toHaveLength(all.model.stacks.length);
  });

  it("adapts randomized and best_power so lensKeys works", () => {
    const p = compareMapSample();
    p.features.forEach((f) => {
      if (f.properties.kind === "ap") f.properties.randomized = true;
    });
    const r = readCompareMap(p, none);
    for (const a of r.model.aps) {
      expect(a.properties.locally_admin).toBe(true);
      expect(lensKeys(a.properties, ranking).signal).not.toBe("none");
    }
  });

  it("returns tracks per drive in session order, null for a trackless drive, swapped to lat/lng", () => {
    const p = compareMapSample();
    const r = readCompareMap(p, none);
    expect(r.tracks).toHaveLength(p.sessions.length);
    expect(r.tracks[0]?.sessionKey).toBe(p.sessions[0].session_key);
    expect(r.tracks[0]?.segments[0][0]).toEqual([COMPARE_TRACK_A_START[1], COMPARE_TRACK_A_START[0]]);
    expect(r.tracks[2]).toBeNull();
  });

  it("compareOf returns the original compare props", () => {
    const r = readCompareMap(compareMapSample(), none);
    for (const a of r.model.aps) {
      const c = r.compareOf(a)!;
      expect(c.bssid).toBe(a.properties.bssid);
      expect(Array.isArray(c.seen_in)).toBe(true);
    }
  });

  it("CR-01: compareOf resolves a feature adapted by an earlier call and never throws", () => {
    const p = compareMapSample();
    const earlier = readCompareMap(p, none);
    const later = readCompareMap(p, new Set<CompareStatus>(["gone"]));
    for (const a of earlier.model.aps) {
      expect(() => later.compareOf(a)).not.toThrow();
      expect(later.compareOf(a)?.bssid).toBe(a.properties.bssid);
    }
    const stranger = { ...earlier.model.aps[0]!, properties: { ...earlier.model.aps[0]!.properties, bssid: "not-in-payload" } };
    expect(later.compareOf(stranger)).toBeUndefined();
  });

  it("keeps everything with an empty hidden set and does not mutate", () => {
    const p = compareMapSample();
    const before = JSON.stringify(p);
    const r = readCompareMap(p, none);
    expect(r.model.aps).toHaveLength(10);
    expect(JSON.stringify(p)).toBe(before);
  });
});

describe("compareFeatures.ts source", () => {
  it("is pure and reuses readMap", () => {
    expect(source).toMatch(/readMap\(/);
    expect(source).not.toMatch(/from "leaflet"|document\.|Math\.round|toFixed/);
  });
});
