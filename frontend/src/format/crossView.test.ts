import { describe, expect, it } from "vitest";

import { compareUrl, sessionUrl, sessionViewHref, withSessionKey, type SessionView } from "./crossView.ts";

const CASES: ReadonlyArray<[SessionView, boolean, string]> = [
  ["networks", false, "/sessions/7/networks"],
  ["networks", true, "/sessions/7/networks?hide_self=true"],
  ["map", false, "/sessions/7/map"],
  ["map", true, "/sessions/7/map?hide_self=true"],
  ["pqc", false, "/sessions/7/pqc"],
  ["pqc", true, "/sessions/7/pqc?hide_self=true"],
];

describe("sessionViewHref (D-290, D-292, D-293, D-294)", () => {
  it.each(CASES)("%s hideSelf=%s -> %s", (view, hideSelf, want) => {
    expect(sessionViewHref(7, view, { hideSelf, key: null })).toBe(want);
  });

  const FORBIDDEN = ["NaN", "/app", "=1", "hide_self=false", "lens=", "hide=", "sort=", "page=", "q="];

  it.each(CASES)("%s hideSelf=%s carries no forbidden substring", (view, hideSelf) => {
    const href = sessionViewHref(7, view, { hideSelf, key: null });
    for (const bad of FORBIDDEN) expect(href).not.toContain(bad);
  });

  it("an empty query omits the question mark", () => {
    for (const view of ["networks", "map", "pqc"] as const) {
      expect(sessionViewHref(7, view, { hideSelf: false, key: null })).not.toContain("?");
    }
  });
});

describe("the session key (D-403)", () => {
  it("sessionViewHref appends an encoded k, after hide_self", () => {
    expect(sessionViewHref(7, "networks", { hideSelf: false, key: "a b&c" })).toMatch(/\?k=a\+b%26c$/);
    expect(sessionViewHref(7, "networks", { hideSelf: true, key: "k" })).toBe(
      "/sessions/7/networks?hide_self=true&k=k",
    );
    expect(sessionViewHref(7, "pqc", { hideSelf: false, key: "k" })).toBe("/sessions/7/pqc?k=k");
  });

  it("sessionUrl", () => {
    expect(sessionUrl(7, "networks", new URLSearchParams("q=x"), "key1")).toBe("/sessions/7/networks?q=x&k=key1");
    expect(sessionUrl(7, "networks", new URLSearchParams("q=x"), null)).toBe("/sessions/7/networks?q=x");
    expect(sessionUrl(7, "networks", new URLSearchParams(), null)).toBe("/sessions/7/networks");
    expect(sessionUrl(7, "map", new URLSearchParams("k=old&q=x"), "new")).toBe("/sessions/7/map?q=x&k=new");
  });

  it("withSessionKey sets k last, replaces, and leaves a null key alone", () => {
    expect(withSessionKey(new URLSearchParams("page=2"), "key1").toString()).toBe("page=2&k=key1");
    expect(withSessionKey(new URLSearchParams("k=old&page=2"), "key1").toString()).toBe("page=2&k=key1");
    expect(withSessionKey(new URLSearchParams("page=2"), null).toString()).toBe("page=2");
    const input = new URLSearchParams("page=2");
    withSessionKey(input, "key1");
    expect(input.toString()).toBe("page=2");
  });
});

describe("compareUrl (D-456, D-458, D-478)", () => {
  const off = { randomized: "exclude" as const, hideSelf: false };
  it("table with defaults carries only k, in order", () => {
    expect(compareUrl("table", ["a", "b"], off)).toBe("/compare?k=a&k=b");
  });
  it("map carries randomized and hide_self", () => {
    expect(compareUrl("map", ["a", "b"], { randomized: "include", hideSelf: true })).toBe(
      "/compare/map?k=a&k=b&randomized=include&hide_self=true",
    );
  });
  it("appends bssid, status and sort only when given", () => {
    expect(compareUrl("table", ["a"], { ...off, bssid: "x" })).toBe("/compare?k=a&bssid=x");
    expect(compareUrl("table", ["a"], { ...off, bssid: "x", status: "gone", sort: "bssid" })).toBe(
      "/compare?k=a&bssid=x&status=gone&sort=bssid",
    );
  });
  it("never emits lens, hidden, page, size, hide or baseline; encodes reserved characters", () => {
    const href = compareUrl("map", ["a&b=c#d"], off);
    expect(href).toBe("/compare/map?k=a%26b%3Dc%23d");
    for (const bad of ["lens", "hidden", "page", "size", "hide=", "baseline", "/app"]) {
      expect(href).not.toContain(bad);
    }
  });
});

describe("compareUrl radius carry (D-492, D-508)", () => {
  const base = { randomized: "exclude" as const, hideSelf: false };
  it("carries a non-default radius", () => {
    expect(compareUrl("table", ["a", "b"], { ...base, radiusM: "200" })).toContain("radius_m=200");
  });
  it("null, undefined and the default emit no radius", () => {
    expect(compareUrl("table", ["a"], { ...base, radiusM: null })).toBe("/compare?k=a");
    expect(compareUrl("table", ["a"], { ...base, radiusM: undefined })).toBe("/compare?k=a");
    expect(compareUrl("table", ["a"], { ...base, radiusM: "150" })).toBe("/compare?k=a");
  });
  it("junk radius travels as-is so the server refuses it", () => {
    expect(compareUrl("map", ["a"], { ...base, radiusM: "abc" })).toBe("/compare/map?k=a&radius_m=abc");
  });
  it("the session list call shape opens at the default radius", () => {
    expect(compareUrl("table", ["a", "b"], { randomized: "exclude", hideSelf: false })).not.toContain("radius_m");
  });
});
