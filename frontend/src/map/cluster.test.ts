import { describe, expect, it } from "vitest";

import type { CompareStatus } from "../api/types.ts";
import tokensCss from "../styles/tokens.css?raw";
import clusterSource from "./cluster.ts?raw";
import type { BandKey, LensKeys, SecurityKey, SignalKey, VendorKey } from "./lens.ts";
import { type MarkerKind, markerStyle } from "./markerStyle.ts";
import {
  type ClusterMember,
  clusterSummary,
  BAND_STRIPE_ORDER,
  CLUSTER_D,
  CLUSTER_HIT_MIN,
  CLUSTER_OFF_ZOOM,
  type ClusterSize,
  clusterIconSide,
  clusterRadiusPx,
  clusterSize,
} from "./cluster.ts";

function tokenValue(name: string): string {
  const decl = new RegExp(`${name}:\\s*([^;]+);`, "g");
  const hits = Array.from(tokensCss.matchAll(decl));
  expect(hits.length).toBe(1);
  return hits[0][1].trim();
}

function tokenPx(name: string): number {
  return Number.parseInt(tokenValue(name), 10);
}

describe("cluster constants", () => {
  it("clusters stop at zoom 18 (D-249)", () => {
    expect(CLUSTER_OFF_ZOOM).toBe(18);
  });

  it.each([
    [10, 60],
    [14, 60],
    [15, 80],
    [17, 80],
  ])("clusterRadiusPx(%s) is %s (R-10-2)", (z, r) => {
    expect(clusterRadiusPx(z)).toBe(r);
  });

  it.each([
    [2, "s"],
    [9, "s"],
    [10, "m"],
    [99, "m"],
    [100, "l"],
    [999, "l"],
    [1000, "xl"],
    [9999, "xl"],
    [10000, "xxl"],
    [99999, "xxl"],
  ])("clusterSize(%s) is %s", (n, size) => {
    expect(clusterSize(n)).toBe(size);
  });

  it.each([
    [2, 44],
    [50, 44],
    [508, 44],
    [1380, 60],
    [10000, 68],
  ])("clusterIconSide(%s) is %s", (n, side) => {
    expect(clusterIconSide(n)).toBe(side);
  });

  it("BAND_STRIPE_ORDER is the D-241 order", () => {
    expect([...BAND_STRIPE_ORDER]).toEqual(["2.4", "5", "6", "unknown"]);
  });
});

describe("cluster constants mirror tokens.css", () => {
  it("CLUSTER_HIT_MIN equals --touch-min", () => {
    expect(CLUSTER_HIT_MIN).toBe(tokenPx("--touch-min"));
  });

  it.each(["s", "m", "l", "xl", "xxl"] as ClusterSize[])("CLUSTER_D.%s equals its token", (size) => {
    expect(CLUSTER_D[size]).toBe(tokenPx(`--map-cluster-d-${size}`));
  });
});

describe("tokens.css -- the nine Phase 10 cluster tokens", () => {
  it.each([
    ["--map-cluster-d-s", "32px"],
    ["--map-cluster-d-m", "36px"],
    ["--map-cluster-d-l", "44px"],
    ["--map-cluster-d-xl", "60px"],
    ["--map-cluster-d-xxl", "68px"],
    ["--map-cluster-ring-w", "4px"],
    ["--map-cluster-stroke-w", "2px"],
    ["--map-cluster-badge-d", "16px"],
    ["--map-cluster-round", "50%"],
  ])("declares %s: %s exactly once", (name, value) => {
    expect(tokenValue(name)).toBe(value);
  });
});

function mem(o: Partial<LensKeys> = {}, kind: MarkerKind = "measured"): ClusterMember {
  return {
    keys: { security: "wpa2", band: "5", vendor: "v0", signal: "s3", ...o },
    kind,
  };
}

const secs = (...ks: SecurityKey[]) => ks.map((security) => mem({ security }));
const bnds = (...ks: BandKey[]) => ks.map((band) => mem({ band }));
const vnds = (...ks: VendorKey[]) => ks.map((vendor) => mem({ vendor }));
const sigs = (...ks: SignalKey[]) => ks.map((signal) => mem({ signal }));

describe("clusterSummary -- security is the most severe, never the majority (D-240)", () => {
  it.each([
    ["one wep among nine wpa2", [...secs("wpa2", "wpa2", "wpa2", "wpa2", "wep", "wpa2", "wpa2", "wpa2", "wpa2", "wpa2")], "wep"],
    ["open + wpa2 + wpa3_transition", secs("wpa2", "open", "wpa3_transition"), "open"],
    ["unknown + none", secs("none", "unknown"), "unknown"],
    ["wpa3 + enterprise (R-10-1)", secs("wpa3", "enterprise"), "wpa3"],
    ["enterprise + wpa3 (R-10-1, other order)", secs("enterprise", "wpa3"), "wpa3"],
    ["enterprise + unknown", secs("unknown", "enterprise"), "enterprise"],
  ] as [string, ClusterMember[], SecurityKey][])("%s", (_n, members, want) => {
    expect(clusterSummary(members).security).toBe(want);
  });
});

describe("clusterSummary -- band (D-241)", () => {
  it("one shared band", () => {
    const s = clusterSummary(bnds("5", "5", "5"));
    expect(s.band).toBe("5");
    expect(s.bands).toEqual(["5"]);
  });
  it("mixed lists bands in fixed order whatever the served order", () => {
    const s = clusterSummary(bnds("unknown", "5", "2.4", "5"));
    expect(s.band).toBe("mixed");
    expect(s.bands).toEqual(["2.4", "5", "unknown"]);
  });
  it("6 and 5 -> 5, 6", () => {
    expect(clusterSummary(bnds("6", "5")).bands).toEqual(["5", "6"]);
  });
});

describe("clusterSummary -- signal is the strongest member (D-242)", () => {
  it.each([
    ["s5 among four s2", sigs("s2", "s2", "s5", "s2", "s2"), "s5"],
    ["all none", sigs("none", "none", "none"), "none"],
    ["s1 + none", sigs("none", "s1"), "s1"],
  ] as [string, ClusterMember[], SignalKey][])("%s", (_n, members, want) => {
    expect(clusterSummary(members).signal).toBe(want);
  });
});

describe("clusterSummary -- vendor is one bucket or mixed (D-243)", () => {
  it.each([
    ["all v0", vnds("v0", "v0"), "v0"],
    ["all other", vnds("other", "other"), "other"],
    ["all rand", vnds("rand", "rand"), "rand"],
    ["v0 + v3", vnds("v0", "v3"), "mixed"],
    ["v0 + other", vnds("v0", "other"), "mixed"],
    ["v3 + v0 (first member is not the answer)", vnds("v3", "v0"), "mixed"],
  ] as [string, ClusterMember[], string][])("%s", (_n, members, want) => {
    expect(clusterSummary(members).vendor).toBe(want);
  });
});

describe("clusterSummary -- estimated when any member is not measured (D-244)", () => {
  it("all measured", () => {
    expect(clusterSummary([mem(), mem()]).estimated).toBe(false);
  });
  it("one interpolated", () => {
    expect(clusterSummary([mem(), mem({}, "interpolated")]).estimated).toBe(true);
  });
  it("all native is solid (D-594)", () => {
    expect(clusterSummary([mem({}, "native"), mem({}, "native")]).estimated).toBe(false);
  });
  it("measured + native is solid, one interpolated or other makes it dashed", () => {
    const base = [mem(), mem({}, "native")];
    expect(clusterSummary(base).estimated).toBe(false);
    expect(clusterSummary([...base, mem({}, "interpolated")]).estimated).toBe(true);
    expect(clusterSummary([...base, mem({}, "other")]).estimated).toBe(true);
  });
  it("one other kind (future_method)", () => {
    const kind = markerStyle("future_method", null).kind;
    expect(kind).toBe("other");
    expect(clusterSummary([mem(), mem({}, kind)]).estimated).toBe(true);
  });
});

describe("clusterSummary -- count and empty", () => {
  it("count equals members.length", () => {
    expect(clusterSummary([mem(), mem(), mem()]).count).toBe(3);
  });
  it("empty input is the defensive neutral summary", () => {
    expect(clusterSummary([])).toEqual({
      count: 0,
      security: "none",
      signal: "none",
      band: "unknown",
      bands: [],
      vendor: "none",
      estimated: false,
      changes: 0,
    });
  });
});

describe("clusterSummary -- change count (D-468)", () => {
  const withStatus = (status?: CompareStatus): ClusterMember => ({ ...mem(), ...(status ? { status } : {}) });
  it("counts new, gone and changed only", () => {
    const members = ["new", "gone", "changed", "persisting", "first_observed", undefined].map((s) =>
      withStatus(s as CompareStatus | undefined),
    );
    expect(clusterSummary(members).changes).toBe(3);
  });
  it("leaves every other field as the status-free summary", () => {
    const a = clusterSummary([withStatus("gone"), withStatus("new")]);
    const b = clusterSummary([mem(), mem()]);
    const { changes: _c, ...rest } = a;
    const { changes: _d, ...restB } = b;
    expect(rest).toEqual(restB);
  });
  it("is 0 for members without status", () => {
    expect(clusterSummary([mem(), mem()]).changes).toBe(0);
  });
});

describe("cluster.ts source census", () => {
  const stripped = clusterSource.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
  const bans: [string, RegExp][] = [
    ["Math.", /Math\./],
    ["document", /document/],
    ["createElement", /createElement/],
    ["leaflet", /leaflet/i],
    ["localeCompare", /localeCompare/],
    ["colour literal", /#[0-9a-fA-F]{3,6}\b/],
    ["--color-", /--color-/],
  ];
  it.each(bans)("has no %s", (_n, re) => {
    expect(re.test(stripped)).toBe(false);
  });
  it.each([
    ["Math.", "Math.round(1)"],
    ["document", "document.body"],
    ["createElement", "x.createElement('a')"],
    ["leaflet", "import L from 'Leaflet'"],
    ["localeCompare", "a.localeCompare(b)"],
    ["colour literal", "const c = '#abc123'"],
    ["--color-", "var(--color-cat-1)"],
  ])("positive control: the %s regex catches a planted violation", (name, planted) => {
    const re = bans.find(([n]) => n === name)![1];
    expect(re.test(planted)).toBe(true);
  });
});
