import { describe, expect, it } from "vitest";

import {
  buildCompareExportQuery,
  buildCompareMapQuery,
  defaultSortFor,
  buildCompareNetworksQuery,
  COMPARE_HIDEABLE_COLUMN_IDS,
  compareMapUrlParams,
  compareTableUrlParams,
  DEFAULT_COMPARE_HIDE,
  parseCompareMapState,
  parseCompareTableState,
} from "./compareState.ts";
import { DEFAULT_TABLE_STATE, parseTableState } from "./tableState.ts";

const sp = (q: string) => new URLSearchParams(q);

describe("parseCompareTableState", () => {
  it("keys keep order and duplicates, drop empties", () => {
    expect(parseCompareTableState(sp("k=a&k=&k=b&k=a")).keys).toEqual(["a", "b", "a"]);
  });

  it("defaults, and the writer emits only k", () => {
    const s = parseCompareTableState(sp("k=a&k=b"));
    expect(s).toMatchObject({
      status: null,
      randomized: "exclude",
      hideSelf: false,
      sort: "status",
      dir: "asc",
      page: 1,
      size: DEFAULT_TABLE_STATE.size,
      hide: [],
      bssid: null,
    });
    expect(compareTableUrlParams(s).toString()).toBe("k=a&k=b");
  });

  it("randomized allowlist", () => {
    expect(parseCompareTableState(sp("randomized=include")).randomized).toBe("include");
    expect(parseCompareTableState(sp("randomized=only")).randomized).toBe("only");
    expect(parseCompareTableState(sp("randomized=zzz")).randomized).toBe("exclude");
    expect(parseCompareTableState(sp("randomized=")).randomized).toBe("exclude");
    expect(compareTableUrlParams(parseCompareTableState(sp("randomized=only"))).get("randomized")).toBe("only");
  });

  it("hide_self is true or absent, never empty", () => {
    expect(parseCompareTableState(sp("hide_self=true")).hideSelf).toBe(true);
    const w = compareTableUrlParams(parseCompareTableState(sp("hide_self=true")));
    expect(w.toString()).toBe("hide_self=true");
    expect(compareTableUrlParams(parseCompareTableState(sp("hide_self="))).has("hide_self")).toBe(false);
  });

  it("status: token parses, unknown is kept, empty is null", () => {
    expect(parseCompareTableState(sp("status=gone")).status).toBe("gone");
    expect(parseCompareTableState(sp("status=bogus")).status).toBe("bogus");
    expect(parseCompareTableState(sp("status=")).status).toBeNull();
  });

  it("hide parses through compare's own ids", () => {
    expect(parseCompareTableState(sp("")).hide).toEqual([]);
    expect(DEFAULT_COMPARE_HIDE).toEqual([]);
    expect(parseCompareTableState(sp("hide=drives")).hide).toEqual(["drives"]);
    expect(
      parseCompareTableState(sp("hide=drives,vendor,bogus,pqc_bits,bssid")).hide,
    ).toEqual(["vendor", "drives"]);
    expect(parseCompareTableState(sp("hide=")).hide).toEqual([]);
    const s = parseCompareTableState(sp("hide=drives,vendor"));
    expect(compareTableUrlParams(s).get("hide")).toBe("vendor,drives");
    expect(COMPARE_HIDEABLE_COLUMN_IDS).not.toContain("bssid");
  });

  it("the network table still defaults to its PQC hide", () => {
    expect(parseTableState(sp("")).hide).toEqual(["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
  });
});

describe("buildCompareNetworksQuery", () => {
  it("scope JSON once; no k, no baseline; sort and dir always", () => {
    const q = buildCompareNetworksQuery(parseCompareTableState(sp("k=a&k=b")));
    expect(q.getAll("scope")).toHaveLength(1);
    expect(JSON.parse(q.get("scope")!)).toEqual({ kind: "sessions", sessions: ["a", "b"] });
    expect(q.has("k")).toBe(false);
    expect(q.has("baseline")).toBe(false);
    expect(q.get("sort")).toBe("status");
    expect(q.get("dir")).toBe("asc");
    expect(q.has("randomized")).toBe(false);
    expect(q.has("limit")).toBe(false);
    expect(q.has("offset")).toBe(false);
  });

  it("optional params appear only when set", () => {
    const q = buildCompareNetworksQuery(
      parseCompareTableState(sp("k=a&randomized=only&hide_self=true&status=gone&bssid=x&page=3&size=20")),
    );
    expect(q.get("randomized")).toBe("only");
    expect(q.get("hide_self")).toBe("true");
    expect(q.get("status")).toBe("gone");
    expect(q.get("bssid")).toBe("x");
    expect(q.get("limit")).toBe("20");
    expect(q.get("offset")).toBe("40");
  });

  it("a hostile key round-trips unchanged", () => {
    const key = "a&b=c#d" + String.fromCodePoint(0x00e9, 0x1f600);
    const url = new URLSearchParams();
    url.append("k", key);
    const state = parseCompareTableState(new URLSearchParams(url.toString()));
    expect(state.keys).toEqual([key]);
    const q = buildCompareNetworksQuery(state);
    expect([...q.keys()].sort()).toEqual(["dir", "scope", "sort"]);
    expect(JSON.parse(new URLSearchParams(q.toString()).get("scope")!).sessions).toEqual([key]);
  });
});

describe("compare map state", () => {
  it("WR-01: the same hidden value parses to the same set identity on every call", () => {
    for (const q of ["", "hidden=none", "hidden=gone", "hidden=new,gone,bogus", "hidden=not_re_surveyed"]) {
      expect(parseCompareMapState(sp(q)).hidden).toBe(parseCompareMapState(sp(q)).hidden);
    }
    // Different spellings of one canonical list share the identity too.
    expect(parseCompareMapState(sp("hidden=new,gone")).hidden).toBe(
      parseCompareMapState(sp("hidden=gone,bogus,new")).hidden,
    );
    expect(parseCompareMapState(sp("hidden=gone")).hidden).not.toBe(
      parseCompareMapState(sp("hidden=new")).hidden,
    );
  });

  it("hidden default, none, filtering and canonical order", () => {
    expect([...parseCompareMapState(sp("")).hidden]).toEqual(["not_re_surveyed"]);
    expect([...parseCompareMapState(sp("hidden=")).hidden]).toEqual(["not_re_surveyed"]);
    expect(parseCompareMapState(sp("hidden=none")).hidden.size).toBe(0);
    const s = parseCompareMapState(sp("hidden=gone,bogus,new"));
    expect([...s.hidden].sort()).toEqual(["gone", "new"]);
    expect(compareMapUrlParams(s).get("hidden")).toBe("gone,new");
  });

  it("writer: default emits nothing, empty emits none", () => {
    expect(compareMapUrlParams(parseCompareMapState(sp("k=a"))).toString()).toBe("k=a");
    expect(compareMapUrlParams(parseCompareMapState(sp("hidden=none"))).get("hidden")).toBe("none");
  });

  it("lens, randomized, hide_self round-trip", () => {
    const s = parseCompareMapState(sp("k=a&lens=band&randomized=include&hide_self=true"));
    expect(s.lens).toBe("band");
    expect(compareMapUrlParams(s).toString()).toBe("k=a&lens=band&randomized=include&hide_self=true");
    expect(parseCompareMapState(sp("lens=bogus")).lens).toBe("security");
  });

  it("map query carries scope, randomized, hide_self only", () => {
    const q = buildCompareMapQuery(parseCompareMapState(sp("k=a&lens=band&hidden=none&randomized=only&hide_self=true")));
    expect([...q.keys()].sort()).toEqual(["hide_self", "randomized", "scope"]);
  });
});

describe("radius_m state (D-490, D-492)", () => {
  it("absent is null; present text is kept raw", () => {
    expect(parseCompareTableState(sp("k=a")).radiusM).toBeNull();
    expect(parseCompareTableState(sp("radius_m=200")).radiusM).toBe("200");
    expect(parseCompareTableState(sp("radius_m=")).radiusM).toBe("");
    expect(parseCompareTableState(sp("radius_m=abc")).radiusM).toBe("abc");
  });

  it("writer omits null and the default, keeps the rest", () => {
    const w = (q: string) => compareTableUrlParams(parseCompareTableState(sp(q))).get("radius_m");
    expect(w("k=a")).toBeNull();
    expect(w("k=a&radius_m=150")).toBeNull();
    expect(w("k=a&radius_m=200")).toBe("200");
    expect(w("k=a&radius_m=abc")).toBe("abc");
  });

  it("map writer and both query builders", () => {
    expect(compareMapUrlParams(parseCompareMapState(sp("k=a&radius_m=250"))).get("radius_m")).toBe("250");
    expect(compareMapUrlParams(parseCompareMapState(sp("k=a&radius_m=150"))).get("radius_m")).toBeNull();
    expect(buildCompareMapQuery(parseCompareMapState(sp("k=a&radius_m=150"))).get("radius_m")).toBe("150");
    expect(buildCompareMapQuery(parseCompareMapState(sp("k=a"))).has("radius_m")).toBe(false);
    expect(buildCompareNetworksQuery(parseCompareTableState(sp("k=a&radius_m="))).get("radius_m")).toBe("");
    expect(buildCompareNetworksQuery(parseCompareTableState(sp("k=a"))).has("radius_m")).toBe(false);
  });
});

describe("status-dependent default sort (D-487, D-507)", () => {
  it("defaultSortFor", () => {
    expect(defaultSortFor("changed")).toBe("security_change");
    expect(defaultSortFor("new")).toBe("status");
    expect(defaultSortFor(null)).toBe("status");
  });

  it("parse and write", () => {
    expect(parseCompareTableState(sp("status=changed")).sort).toBe("security_change");
    const explicit = parseCompareTableState(sp("status=changed&sort=status"));
    expect(explicit.sort).toBe("status");
    expect(compareTableUrlParams(explicit).get("sort")).toBe("status");
    expect(parseCompareTableState(sp("k=a")).sort).toBe("status");
    expect(compareTableUrlParams(parseCompareTableState(sp("status=changed"))).has("sort")).toBe(false);
  });
});

describe("buildCompareExportQuery (CMP-08)", () => {
  it("has no paging and always sends hide in canonical order", () => {
    const s = parseCompareTableState(sp("k=a&page=3&size=10&hide=vendor,essid&radius_m=200"));
    const q = buildCompareExportQuery(s);
    expect(q.has("limit")).toBe(false);
    expect(q.has("offset")).toBe(false);
    expect(q.get("hide")).toBe("essid,vendor");
    expect(q.get("radius_m")).toBe("200");
    expect(q.get("sort")).toBe("status");
    expect(buildCompareExportQuery(parseCompareTableState(sp("k=a"))).get("hide")).toBe("");
  });
});
