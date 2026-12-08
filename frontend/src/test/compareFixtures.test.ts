/**
 * Plan 25-19: the comparison fixtures carry the collector fields the server now serves
 * (D-626: each observation holds its own drive's PMF, Mobile and span, three states each).
 * Counted here with plain loops, never through the code the fixtures feed.
 */

import { describe, expect, it } from "vitest";

import { comparePageSample, compareMapSample } from "./fixtures.ts";

describe("comparison fixtures carry the collector fields", () => {
  it("every observation has pmf, mobile and span_m states", () => {
    const rows = comparePageSample().rows;
    let seen = 0;
    for (const row of rows) {
      if (row.observation === null) continue;
      seen += 1;
      for (const key of ["pmf", "mobile", "span_m"] as const) {
        const state = row.observation[key];
        expect(["value", "na", "unknown"]).toContain(state.state);
      }
    }
    expect(seen).toBeGreaterThan(0);
  });

  it("every row has a not_comparable list and every comparability entry a fields list", () => {
    const page = comparePageSample();
    for (const row of page.rows) expect(Array.isArray(row.not_comparable)).toBe(true);
    expect(page.rows.some((r) => r.not_comparable.length > 0)).toBe(true);
    for (const entry of page.comparability) expect(Array.isArray(entry.fields)).toBe(true);
    expect(page.comparability.some((e) => e.kind === "collector_differs" && e.fields.length > 0)).toBe(true);
  });

  it("every comparison map AP feature carries not_comparable beside varies", () => {
    const aps = compareMapSample().features.filter((f) => f.properties.kind === "ap");
    expect(aps.length).toBeGreaterThan(0);
    for (const f of aps) {
      if (f.properties.kind !== "ap") continue;
      expect(Array.isArray(f.properties.not_comparable)).toBe(true);
    }
  });
});
