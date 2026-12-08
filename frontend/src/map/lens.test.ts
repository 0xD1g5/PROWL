import { describe, expect, it } from "vitest";

import type { MapApFeature, MapApProperties } from "../api/types.ts";
import { MAP_RANDOMIZED_VENDOR, mapApOf, mapLensDiverse, mapPosition } from "../test/fixtures.ts";
import lensSource from "./lens.ts?raw";
import {
  LENSES,
  LENS_ORDER,
  type Lens,
  bandKey,
  lensCounts,
  lensKeys,
  lensOrder,
  lensRank,
  parseLens,
  rankedVendors,
  securityKey,
  signalKey,
  vendorKey,
  vendorRanking,
} from "./lens.ts";

function apsOf(payload = mapLensDiverse()): MapApFeature[] {
  return payload.features.filter((f): f is MapApFeature => f.properties.kind === "ap");
}

function props(o: Partial<MapApProperties>): MapApProperties {
  return mapApOf(o, mapPosition(0)).properties;
}

const stripped = lensSource.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");

describe("parseLens", () => {
  it.each([["band"], ["vendor"], ["signal"]])("%s parses to itself", (raw) => {
    expect(parseLens(raw)).toBe(raw);
  });
  it.each([
    [null],
    [""],
    ["security"],
    ["foo"],
    ["__proto__"],
    ["constructor"],
    ["toString"],
    ["BAND"],
  ])("%s parses to security", (raw) => {
    expect(parseLens(raw)).toBe("security");
  });
  it("LENSES lists the four lenses in order", () => {
    expect(LENSES).toEqual(["security", "band", "vendor", "signal"]);
  });
});

describe("securityKey", () => {
  it.each([
    ["wep"],
    ["open"],
    ["wpa"],
    ["wpa2"],
    ["wpa3"],
    ["wpa3_transition"],
    ["enterprise"],
    ["unknown"],
  ])("%s maps to itself", (v) => {
    expect(securityKey(v)).toBe(v);
  });
  it("null is none", () => expect(securityKey(null)).toBe("none"));
  it.each([["bogus"], ["__proto__"], ["toString"]])("%s is unknown", (v) => {
    expect(securityKey(v)).toBe("unknown");
  });
});

describe("bandKey", () => {
  it.each([["2.4"], ["5"], ["6"], ["unknown"]])("%s maps to itself", (v) => {
    expect(bandKey(v)).toBe(v);
  });
  it.each([[null], ["7"], ["toString"], ["__proto__"]])("%s is unknown", (v) => {
    expect(bandKey(v)).toBe("unknown");
  });
});

describe("signalKey", () => {
  it.each([
    [-60, "s5"],
    [-61, "s4"],
    [-70, "s4"],
    [-71, "s3"],
    [-80, "s3"],
    [-81, "s2"],
    [-90, "s2"],
    [-91, "s1"],
    [-34, "s5"],
    [0, "s5"],
    [null, "none"],
    [-1, "none"],
  ])("%s bins to %s", (p, key) => {
    expect(signalKey(p)).toBe(key);
  });
});

describe("vendorKey", () => {
  const ranking = vendorRanking(apsOf());
  it("randomized wins even when the vendor string is ranked", () => {
    expect(vendorKey(props({ locally_admin: true, vendor: "Vendor A" }), ranking)).toBe("rand");
  });
  it("a null vendor that is not randomized is none", () => {
    expect(vendorKey(props({ vendor: null }), ranking)).toBe("none");
  });
  it("ranked is v{rank}", () => {
    expect(vendorKey(props({ vendor: "Vendor A" }), ranking)).toBe("v0");
    expect(vendorKey(props({ vendor: "Vendor E" }), ranking)).toBe("v7");
  });
  it("unranked named is other", () => {
    expect(vendorKey(props({ vendor: "Vendor F" }), ranking)).toBe("other");
    expect(vendorKey(props({ vendor: "toString" }), ranking)).toBe("other");
  });
});

describe("vendorRanking", () => {
  it("ranks the fixture with the tie broken by ordinal name", () => {
    const r = vendorRanking(apsOf());
    expect(rankedVendors(r)).toEqual([
      "Vendor A",
      "Vendor B",
      "__proto__",
      "constructor",
      "Vendor C",
      "Vendor D",
      "Vendor H",
      "Vendor E",
    ]);
    expect(r.get("Vendor F")).toBeUndefined();
    expect(r.get(MAP_RANDOMIZED_VENDOR)).toBeUndefined();
  });
  it("without the self APs the ranking changes", () => {
    const r = vendorRanking(apsOf().filter((a) => !a.properties.is_self));
    expect(rankedVendors(r)).toEqual([
      "Vendor A",
      "Vendor B",
      "__proto__",
      "constructor",
      "Vendor C",
      "Vendor D",
      "Vendor E",
      "Vendor F",
    ]);
  });
  it("twelve vendors yield exactly eight", () => {
    const aps = Array.from({ length: 12 }, (_, n) =>
      mapApOf({ vendor: `V${String(n).padStart(2, "0")}` }, mapPosition(n)),
    );
    expect(vendorRanking(aps).size).toBe(8);
  });
  it("an empty set is an empty Map", () => {
    expect(vendorRanking([]).size).toBe(0);
  });
});

describe("lensCounts on the lens-diverse fixture", () => {
  const aps = apsOf();
  const ranking = vendorRanking(aps);
  function counts(lens: Lens): number[] {
    const m = lensCounts(aps, lens, ranking);
    return lensOrder(lens, ranking).map((k) => m.get(k)!);
  }
  it("security", () => expect(counts("security")).toEqual([2, 2, 1, 33, 5, 1, 1, 1, 1]));
  it("band", () => expect(counts("band")).toEqual([38, 5, 1, 3]));
  it("vendor", () => expect(counts("vendor")).toEqual([6, 5, 4, 4, 3, 3, 3, 1, 2, 15, 1]));
  it("signal", () => expect(counts("signal")).toEqual([33, 3, 4, 3, 2, 2]));
  it.each(LENSES)("%s sums to the AP count", (lens) => {
    expect(counts(lens).reduce((a, b) => a + b, 0)).toBe(47);
  });
  it("zero APs: every fixed key is present at 0; vendor has only the buckets", () => {
    const empty = vendorRanking([]);
    for (const lens of LENSES) {
      const m = lensCounts([], lens, empty);
      const keys = lensOrder(lens, empty);
      expect(Array.from(m.keys())).toEqual(keys);
      expect(Array.from(m.values()).every((v) => v === 0)).toBe(true);
    }
    expect(lensOrder("vendor", empty)).toEqual(["other", "rand", "none"]);
  });
  it("LENS_ORDER lists the legend rows", () => {
    expect(LENS_ORDER.security[0]).toBe("wep");
    expect(LENS_ORDER.signal[0]).toBe("s5");
  });
});

describe("lensRank", () => {
  const rank = (lens: Lens, key: string): number => {
    const base = lensKeys(props({}), new Map());
    return lensRank(lens, { ...base, [lens]: key } as ReturnType<typeof lensKeys>);
  };
  it.each([
    ["none", 0],
    ["unknown", 1],
    ["enterprise", 2],
    ["wpa3", 2],
    ["wpa3_transition", 3],
    ["wpa2", 4],
    ["wpa", 5],
    ["open", 6],
    ["wep", 7],
  ])("security %s ranks %i", (key, n) => expect(rank("security", key)).toBe(n));
  it.each([
    ["none", 0],
    ["s1", 1],
    ["s2", 2],
    ["s3", 3],
    ["s4", 4],
    ["s5", 5],
  ])("signal %s ranks %i", (key, n) => expect(rank("signal", key)).toBe(n));
  it("band and vendor are constant", () => {
    for (const k of ["2.4", "5", "6", "unknown"]) expect(rank("band", k)).toBe(0);
    for (const k of ["v0", "v7", "other", "rand", "none"]) expect(rank("vendor", k)).toBe(0);
  });
});

describe("the lens-diverse fixture", () => {
  const payload = mapLensDiverse();
  const aps = apsOf(payload);
  it("has the documented shape", () => {
    expect(aps.length).toBe(47);
    expect(aps.filter((a) => a.properties.is_self).length).toBe(4);
    const coords = new Set(aps.map((a) => a.geometry.coordinates.join(",")));
    expect(coords.size).toBe(16);
    const tracks = payload.features.filter((f) => f.properties.kind === "track");
    expect(tracks.length).toBe(1);
    expect((tracks[0]!.properties as { segments: number }).segments).toBe(2);
    expect(payload.unlocated_sightings).toBe(5);
    expect(payload.unpositioned_aps).toBe(3);
    expect(payload.ambiguous_aps).toBe(2);
  });
});

describe("lens.ts source census", () => {
  it("has no rounding, no localeCompare, no paint, no leaflet", () => {
    expect(/Math\./.test(stripped)).toBe(false);
    expect(stripped.includes("localeCompare")).toBe(false);
    expect(/color|#[0-9a-fA-F]{3,6}/i.test(stripped)).toBe(false);
    expect(/leaflet/i.test(stripped)).toBe(false);
  });
  it("tests locally_admin before reading the vendor", () => {
    const arm = stripped.slice(stripped.indexOf("export function vendorKey("));
    expect(arm.indexOf("locally_admin")).toBeGreaterThan(-1);
    expect(arm.indexOf("locally_admin")).toBeLessThan(arm.indexOf("p.vendor"));
  });
  it("the census regex would catch a planted violation", () => {
    expect(/Math\./.test("Math.round(1)")).toBe(true);
    expect(/color|#[0-9a-fA-F]{3,6}/i.test("const c = '#abc123'")).toBe(true);
  });
});
