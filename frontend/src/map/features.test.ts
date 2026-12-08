import { describe, expect, it } from "vitest";

import {
  MAP_RADIUS_FAR,
  MAP_RADIUS_NEAR,
  mapApOf,
  mapBssid,
  mapLensDiverse,
  mapRefShaped,
  mapPosition,
  mapSample,
  mapTrackOf,
  nativeApFeature,
  sessionMapOf,
} from "../test/fixtures.ts";
import type { MapTrackFeature } from "../api/types.ts";
import featuresSource from "./features.ts?raw";
import markerSource from "./markerStyle.ts?raw";
import { readMap, toLatLng, withoutSelf } from "./features.ts";
import { markerStyle } from "./markerStyle.ts";

// Invented outlier-line origin for the position-check fixtures.
const OUT_LAT = 38.25;
const OUT_LON = -98.5;

const FORBIDDEN = /(Math\.round|Math\.ceil|Math\.floor|Math\.trunc|toFixed|toPrecision)\(/;
const strip = (src: string): string => src.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");

describe("toLatLng", () => {
  it("swaps [lon, lat] to [lat, lng]", () => {
    const p = mapPosition(3);
    expect(toLatLng(p)).toEqual([p[1], p[0]]);
  });
});

describe("readMap -- ref-drive-shaped", () => {
  const payload = mapRefShaped();
  const m = readMap(payload);

  it("reads counts, sizes and tallies", () => {
    expect(m.counts).toEqual({ unlocatedSightings: 1382, unpositionedAps: 255, ambiguousAps: 0, placeholderAps: 0 });
    expect(m.aps.length).toBe(3426);
    expect(m.positions).toBe(1194);
    expect(m.stacks.length).toBe(1194);
    expect(Math.max(...m.stacks.map((s) => s.aps.length))).toBe(37);
    expect(m.stacks.filter((s) => s.aps.length >= 2).length).toBe(638);
    expect(m.tally).toEqual({ measured: 3373, interpolated: 53, native: 0, other: 0 });
  });

  it("draws six distinct circles with verbatim radii", () => {
    expect(m.circles.length).toBe(6);
    expect(m.circles.filter((c) => c.radiusM === MAP_RADIUS_NEAR).length).toBe(5);
    expect(m.circles.filter((c) => c.radiusM === MAP_RADIUS_FAR).length).toBe(1);
  });

  it("keeps every track ring whole and swapped", () => {
    const track = payload.features.find((f) => f.properties.kind === "track") as MapTrackFeature;
    const rings = track.geometry!.coordinates;
    expect(m.track!.segmentCount).toBe(8);
    expect(m.track!.segments.length).toBe(8);
    rings.forEach((ring, i) => {
      expect(m.track!.segments[i].length).toBe(ring.length);
      ring.forEach((v, j) => expect(m.track!.segments[i][j]).toEqual(toLatLng(v)));
    });
  });
});

describe("readMap -- sample", () => {
  const m = readMap(mapSample());
  it("groups in served order and dedupes circles", () => {
    expect(m.positions).toBe(6);
    expect(m.stacks[1].aps.map((a) => a.properties.bssid)).toEqual([
      mapBssid(2),
      mapBssid(3),
      mapBssid(4),
    ]);
    expect(m.circles.length).toBe(2);
    expect(m.circles[0].latLng).toEqual(toLatLng(mapPosition(102)));
    expect(m.circles[0].radiusM).toBe(466.5);
    expect(m.circles[1].latLng).toEqual(toLatLng(mapPosition(103)));
    expect(m.circles[1].radiusM).toBe(812.3);
    expect(m.tally).toEqual({ measured: 4, interpolated: 3, native: 0, other: 2 });
  });
});

describe("readMap -- native tally", () => {
  it("counts native_peak separately from the other tiers", () => {
    const at = (i: number) => mapPosition(200 + i);
    const aps = [
      ...[0, 1, 2].map((i) => mapApOf({ bssid: mapBssid(i), est_method: "native_peak" }, at(i))),
      ...[3, 4].map((i) => mapApOf({ bssid: mapBssid(i) }, at(i))),
      mapApOf({ bssid: mapBssid(5), est_method: "strongest_interp", err_m: 20 }, at(5)),
      mapApOf({ bssid: mapBssid(6), est_method: "future_method" }, at(6)),
    ];
    const m = readMap(sessionMapOf({ aps, track: mapTrackOf(null), unlocated_sightings: 0, unpositioned_aps: 0, ambiguous_aps: 0 }));
    expect(m.tally).toEqual({ measured: 2, interpolated: 1, native: 3, other: 1 });
  });
});

describe("readMap -- counts come from top-level members", () => {
  it("reads 7 / 5 / 3 with no features", () => {
    const m = readMap(
      sessionMapOf({
        aps: [],
        track: mapTrackOf(null),
        unlocated_sightings: 7,
        unpositioned_aps: 5,
        ambiguous_aps: 3,
      }),
    );
    expect(m.counts).toEqual({
      unlocatedSightings: 7,
      unpositionedAps: 5,
      ambiguousAps: 3,
      placeholderAps: 0,
    });
    expect(m.aps).toEqual([]);
    expect(m.track).toBeNull();
    expect(m.positions).toBe(0);
  });
});

describe("readMap -- placeholderAps", () => {
  it("reads placeholder_aps through", () => {
    const m = readMap(
      sessionMapOf({
        aps: [],
        track: mapTrackOf(null),
        unlocated_sightings: 0,
        unpositioned_aps: 0,
        ambiguous_aps: 0,
        placeholder_aps: 1,
      }),
    );
    expect(m.counts.placeholderAps).toBe(1);
  });
});

describe("readMap -- order and exact equality", () => {
  const wrap = (aps: ReturnType<typeof mapApOf>[]) =>
    readMap(
      sessionMapOf({
        aps,
        track: mapTrackOf(null),
        unlocated_sightings: 0,
        unpositioned_aps: 0,
        ambiguous_aps: 0,
      }),
    );

  it("never re-sorts a stack", () => {
    const at = mapPosition(1);
    const m = wrap([9, 2, 5].map((i) => mapApOf({ bssid: mapBssid(i) }, at)));
    expect(m.stacks[0].aps.map((a) => a.properties.bssid)).toEqual([9, 2, 5].map(mapBssid));
  });

  it("two latitudes 1e-12 apart are two stacks", () => {
    const a = mapPosition(1);
    const b: [number, number] = [a[0], a[1] + 1e-12];
    expect(wrap([mapApOf({}, a), mapApOf({}, b)]).stacks.length).toBe(2);
  });

  it("two radii 1e-8 apart at one position are two circles", () => {
    const at = mapPosition(1);
    const interp = (err: number) =>
      mapApOf({ est_method: "strongest_interp", err_m: err }, at);
    const m = wrap([interp(MAP_RADIUS_NEAR), interp(MAP_RADIUS_NEAR + 1e-8)]);
    expect(m.circles.length).toBe(2);
  });
});

describe("no-rounding census", () => {
  it("features.ts and markerStyle.ts contain no rounding call", () => {
    expect(FORBIDDEN.test(strip(featuresSource))).toBe(false);
    expect(FORBIDDEN.test(strip(markerSource))).toBe(false);
  });
  it("positive control: a planted Math.ceil is caught", () => {
    expect(FORBIDDEN.test(strip("const r = Math.ceil(x);"))).toBe(true);
  });
});

describe("withoutSelf", () => {
  it("drops exactly the self APs, keeps the track and counts, returns a new object", () => {
    const input = mapLensDiverse();
    const before = input.features.length;
    const out = withoutSelf(input);
    expect(out).not.toBe(input);
    expect(input.features.length).toBe(before);
    const aps = out.features.filter((f) => f.properties.kind === "ap");
    expect(aps.length).toBe(43);
    expect(out.features.filter((f) => f.properties.kind === "track").length).toBe(1);
    expect(out.unlocated_sightings).toBe(5);
    expect(out.unpositioned_aps).toBe(3);
    expect(out.ambiguous_aps).toBe(2);
  });

  describe("outlier connectors (26 review WR-01)", () => {
    const selfAt = mapPosition(10);
    const sharedAt = mapPosition(11);
    const otherAt = mapPosition(12);
    const payload = () => ({
      ...sessionMapOf({
        aps: [
          mapApOf({ bssid: mapBssid(1), is_self: true }, selfAt),
          mapApOf({ bssid: mapBssid(2), is_self: true }, sharedAt),
          mapApOf({ bssid: mapBssid(3), is_self: false }, sharedAt),
          mapApOf({ bssid: mapBssid(4), is_self: false }, otherAt),
        ],
        track: mapTrackOf([[mapPosition(200), mapPosition(201)]]),
        unlocated_sightings: 0,
        unpositioned_aps: 0,
        ambiguous_aps: 0,
        collector_kind: "kismet",
      }),
      position_check_state: { state: "value" as const, reason: null },
      position_outlier_count: 3,
      position_outliers: [
        { from: selfAt, to: mapPosition(200), residual_m: 20 },
        { from: sharedAt, to: mapPosition(201), residual_m: 30 },
        { from: otherAt, to: mapPosition(201), residual_m: 40 },
      ],
    });

    it("drops a connector whose dot is hidden and recounts the kept ones", () => {
      const input = payload();
      const out = withoutSelf(input);
      expect(out.position_outliers!.map((o) => o.residual_m)).toEqual([30, 40]);
      expect(out.position_outlier_count).toBe(2);
      expect(readMap(out).outliers.count).toBe(2);
      expect(readMap(out).outliers.lines.length).toBe(2);
      // The input is not mutated.
      expect(input.position_outliers.length).toBe(3);
      expect(input.position_outlier_count).toBe(3);
    });

    it("every kept connector starts at a drawn dot", () => {
      const out = withoutSelf(payload());
      const m = readMap(out);
      const dots = new Set(m.stacks.map((s) => s.latLng.join(",")));
      for (const l of m.outliers.lines) expect(dots.has(l.from.join(","))).toBe(true);
    });

    it("keeps a null count null and leaves a payload with no outliers member alone", () => {
      const na = { ...payload(), position_outlier_count: null, position_outliers: [] };
      expect(withoutSelf(na).position_outlier_count).toBeNull();
      const bare = mapLensDiverse();
      const out = withoutSelf(bare);
      expect("position_outliers" in out).toBe(false);
      expect("position_outlier_count" in out).toBe(false);
    });
  });
});

describe("readMap -- IN-02 unknown feature kinds", () => {
  it("counts a feature of kind future as neither track nor AP", () => {
    const base = mapSample();
    const baseline = readMap(base).aps.length;
    const odd = {
      type: "Feature",
      properties: { kind: "future" },
      geometry: { type: "Point", coordinates: [0, 0] },
    };
    const withOdd = { ...base, features: [...base.features, odd] } as unknown as typeof base;
    const m = readMap(withOdd);
    expect(m.aps.length).toBe(baseline);
    expect(m.positions).toBe(readMap(base).positions);
  });
});

describe("readMap -- Phase 25 popup properties (NAT-03, NAT-04, D-570)", () => {
  const pmfCapable = { state: "value", value: "capable", reason: null } as const;
  const mobileYes = { state: "value", value: true, reason: null } as const;
  const span3200 = { state: "value", value: 3200, reason: null } as const;
  const mobileNa = { state: "na", value: null, reason: "airodump" } as const;
  const pos = mapPosition(5);

  it("carries pmf, mobile and span_m exactly as served, per stacked entry", () => {
    const a = mapApOf({ bssid: mapBssid(1), pmf: pmfCapable, mobile: mobileYes, span_m: span3200 }, pos);
    const b = mapApOf({ bssid: mapBssid(2), mobile: mobileNa }, pos);
    const m = readMap({ ...mapSample(), features: [a, b] });
    expect(m.stacks.length).toBe(1);
    const [first, second] = m.stacks[0]!.aps;
    expect(first!.properties.pmf).toBe(pmfCapable);
    expect(first!.properties.mobile).toBe(mobileYes);
    expect(first!.properties.span_m).toBe(span3200);
    expect(second!.properties.pmf).toEqual({ state: "unknown", value: null, reason: "beacons_not_parsed" });
    expect(second!.properties.mobile).toBe(mobileNa);
  });

  it("leaves the marker style and circles independent of pmf / mobile / span_m", () => {
    const plain = mapApOf({ bssid: mapBssid(3), est_method: "interpolated", err_m: 40 }, pos);
    const rich = mapApOf(
      { bssid: mapBssid(3), est_method: "interpolated", err_m: 40, pmf: pmfCapable, mobile: mobileYes, span_m: span3200 },
      pos,
    );
    const base = { ...mapSample(), features: [plain] };
    const withFields = { ...mapSample(), features: [rich] };
    expect(readMap(withFields).tally).toEqual(readMap(base).tally);
    expect(readMap(withFields).circles).toEqual(readMap(base).circles);
    const style = markerStyle("interpolated", 40);
    expect(Object.keys(style)).not.toContain("pmf");
    expect(Object.keys(style)).not.toContain("mobile");
    expect(Object.keys(style)).not.toContain("span_m");
  });

  it("does not import leaflet", () => {
    expect(strip(featuresSource)).not.toMatch(/from\s+["']leaflet/);
  });
});

describe("readMap floorM (XCK-03, D-80)", () => {
  it("reads the served floor_m onto the model", () => {
    expect(readMap({ ...mapSample(), floor_m: 1 }).floorM).toBe(1);
  });
  it("is null when no floor is served (airodump, compare-adapted payload)", () => {
    expect(readMap(mapSample()).floorM).toBeNull();
  });
});

describe("readMap outliers (XCK-04, D-80, D-81)", () => {
  it("reads the served connectors, swapping each endpoint once through toLatLng", () => {
    const model = readMap({
      ...mapSample(),
      position_check_state: { state: "value", reason: null },
      position_outlier_count: 1,
      position_outliers: [
        { from: [OUT_LON, OUT_LAT], to: [OUT_LON - 0.01, OUT_LAT + 0.01], residual_m: 20 },
      ],
      outlier_m: 10,
    });
    expect(model.outliers.state).toBe("value");
    expect(model.outliers.count).toBe(1);
    expect(model.outliers.outlierM).toBe(10);
    expect(model.outliers.lines).toEqual([
      { from: [OUT_LAT, OUT_LON], to: [OUT_LAT + 0.01, OUT_LON - 0.01], residualM: 20 },
    ]);
  });
  it("a payload without the members yields no lines and no state served", () => {
    const model = readMap(mapSample());
    expect(model.outliers.lines).toEqual([]);
    expect(model.outliers.state).toBeNull();
    expect(model.outliers.count).toBeNull();
    expect(model.outliers.outlierM).toBeNull();
  });
  it("copies the na and unknown states with a null count", () => {
    const na = readMap({
      ...mapSample(),
      position_check_state: { state: "na", reason: "no_route" },
      position_outlier_count: null,
    });
    expect(na.outliers.state).toBe("na");
    expect(na.outliers.count).toBeNull();
    expect(na.outliers.lines).toEqual([]);
  });
});

describe("readMap native draws no circle (D-643 / D-570; XCK-03 supersedes D-571)", () => {
  it("an all-native payload with a served err_m of 1 yields no circle entries", () => {
    const native = nativeApFeature(901, 200);
    native.properties.err_m = 1;
    native.properties.err_basis = { state: "value", value: "tested", reason: null };
    const m = readMap({ ...mapSample(), features: [native] });
    expect(m.aps).toHaveLength(1);
    expect(m.tally.native).toBe(1);
    expect(m.circles).toEqual([]);
  });
});
