/**
 * Census of the constructed geographic-attribution fixtures (07.3-07 Task 1, UI-SPEC
 * Component Inventory 19j). `format/geo.ts`'s tests and the column and heading-line plans
 * build on these constants, so each one is pinned here to the kind / cause / candidate
 * count / includes_outside / null-figure shape its name claims. A fixture that drifted
 * would make a builder test exercise a different arm than it names, and still go green
 * (the 07.2 `pqcFixtures.test.ts` precedent).
 */

import { describe, expect, it } from "vitest";

import type { GeoAttribution, TrackStates } from "../api/types.ts";
import {
  geoOf,
  geoOtherKind,
  geoOutside,
  geoOutsideNullRadius,
  geoStateDc,
  geoStateInterp,
  geoStateMeasured,
  geoStateTerritory,
  geoUncertainNullRadius,
  geoUncertainOutside,
  geoUncertainThree,
  geoUncertainTwo,
  geoUnknownNeverSighted,
  geoUnknownNoTrack,
  geoUnknownNotPlaced,
  geoUnknownNullCause,
  geoUnknownOtherCause,
  rowNamed,
  trackStatesEmpty,
  trackStatesMulti,
  trackStatesNoTrack,
  trackStatesNullFigures,
  trackStatesOf,
  trackStatesOne,
  trackStatesOtherKind,
  trackStatesOutsideOnly,
  trackStatesWithOutside,
} from "./fixtures.ts";

/** `backend/geo.py` ROW_KEYS, by name (the wire contract in 07.3-07-PLAN). */
const ROW_KEYS = [
  "kind",
  "code",
  "name",
  "candidates",
  "position_in",
  "includes_outside",
  "radius_m",
  "position_err_m",
  "tolerance_m",
  "cause",
];

/** `backend/geo.py` TRACK_KEYS and ENTRY_KEYS, by name. */
const TRACK_KEYS = [
  "kind",
  "entries",
  "fixes",
  "near_boundary_fixes",
  "outside_fixes",
  "tolerance_m",
];
const ENTRY_KEYS = ["code", "name", "near_boundary", "outside"];

/** [name, fixture, kind, cause, candidate count, includes_outside, radius null?] */
const GEO_CENSUS: [string, GeoAttribution, string, string | null, number, boolean, boolean][] = [
  ["geoStateMeasured", geoStateMeasured, "state", null, 0, false, false],
  ["geoStateInterp", geoStateInterp, "state", null, 0, false, false],
  ["geoStateDc", geoStateDc, "state", null, 0, false, false],
  ["geoStateTerritory", geoStateTerritory, "state", null, 0, false, false],
  ["geoUncertainTwo", geoUncertainTwo, "uncertain", null, 2, false, false],
  ["geoUncertainOutside", geoUncertainOutside, "uncertain", null, 1, true, false],
  ["geoUncertainThree", geoUncertainThree, "uncertain", null, 3, false, false],
  ["geoUncertainNullRadius", geoUncertainNullRadius, "uncertain", null, 2, false, true],
  ["geoOutside", geoOutside, "outside_us", null, 0, false, false],
  ["geoOutsideNullRadius", geoOutsideNullRadius, "outside_us", null, 0, false, true],
  ["geoUnknownNeverSighted", geoUnknownNeverSighted, "unknown", "never_sighted", 0, false, true],
  ["geoUnknownNotPlaced", geoUnknownNotPlaced, "unknown", "not_placed", 0, false, true],
  ["geoUnknownNoTrack", geoUnknownNoTrack, "unknown", "no_track", 0, false, true],
  ["geoUnknownNullCause", geoUnknownNullCause, "unknown", null, 0, false, true],
  ["geoUnknownOtherCause", geoUnknownOtherCause, "unknown", "future_cause", 0, false, true],
  ["geoOtherKind", geoOtherKind, "nearest", null, 0, false, false],
];

/** [name, fixture, kind, entry count, near count, outside count, all figures null?] */
const TRACK_CENSUS: [string, TrackStates, string, number, number, number, boolean][] = [
  ["trackStatesOne", trackStatesOne, "states", 1, 0, 0, false],
  ["trackStatesMulti", trackStatesMulti, "states", 3, 1, 0, false],
  ["trackStatesWithOutside", trackStatesWithOutside, "states", 3, 0, 1, false],
  ["trackStatesOutsideOnly", trackStatesOutsideOnly, "states", 1, 0, 1, false],
  ["trackStatesNoTrack", trackStatesNoTrack, "no_track", 0, 0, 0, true],
  ["trackStatesEmpty", trackStatesEmpty, "states", 0, 0, 0, false],
  ["trackStatesNullFigures", trackStatesNullFigures, "states", 3, 1, 0, true],
  ["trackStatesOtherKind", trackStatesOtherKind, "future_kind", 1, 0, 0, false],
];

const MAC_SHAPE = /[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}/;
const SIX_DECIMALS = /\d\.\d{6,}/;

describe("geo fixture census", () => {
  it("is not vacuous", () => {
    expect(GEO_CENSUS.length).toBe(16);
    expect(TRACK_CENSUS.length).toBe(8);
  });

  it.each(GEO_CENSUS)(
    "%s has its stated kind, cause, candidates, includes_outside and radius",
    (_name, fx, kind, cause, candidates, includesOutside, radiusNull) => {
      expect(fx.kind).toBe(kind);
      expect(fx.cause).toBe(cause);
      expect(fx.candidates).toHaveLength(candidates);
      expect(fx.includes_outside).toBe(includesOutside);
      expect(fx.radius_m === null).toBe(radiusNull);
    },
  );

  it.each(GEO_CENSUS)("%s carries exactly the server's ROW_KEYS", (_name, fx) => {
    expect(Object.keys(fx).sort()).toEqual([...ROW_KEYS].sort());
  });

  it.each(GEO_CENSUS)(
    "%s states containment as the server would: position_in is its code, or empty",
    (_name, fx) => {
      expect(fx.position_in).toEqual(
        fx.code !== null && fx.name !== null ? [{ code: fx.code, name: fx.name }] : [],
      );
    },
  );

  it.each(GEO_CENSUS.filter(([, fx]) => fx.kind === "unknown"))(
    "%s (unknown) names no code, no name and no figure",
    (_name, fx) => {
      expect(fx.code).toBeNull();
      expect(fx.name).toBeNull();
      expect(fx.position_err_m).toBeNull();
      expect(fx.tolerance_m).toBeNull();
    },
  );

  it.each(GEO_CENSUS.filter(([, fx]) => fx.kind === "uncertain"))(
    "%s (uncertain) names two or more places counting outside",
    (_name, fx) => {
      expect(fx.candidates.length + (fx.includes_outside ? 1 : 0)).toBeGreaterThanOrEqual(2);
    },
  );

  it.each(TRACK_CENSUS)(
    "%s has its stated kind, entries, near and outside counts and figures",
    (_name, fx, kind, entries, near, outside, figuresNull) => {
      expect(fx.kind).toBe(kind);
      expect(fx.entries).toHaveLength(entries);
      expect(fx.entries.filter((e) => e.near_boundary)).toHaveLength(near);
      expect(fx.entries.filter((e) => e.outside)).toHaveLength(outside);
      const figures = [fx.fixes, fx.near_boundary_fixes, fx.outside_fixes, fx.tolerance_m];
      expect(figures.every((f) => f === null)).toBe(figuresNull);
      if (!figuresNull) expect(figures.every((f) => f !== null)).toBe(true);
    },
  );

  it.each(TRACK_CENSUS)("%s carries exactly TRACK_KEYS and ENTRY_KEYS", (_name, fx) => {
    expect(Object.keys(fx).sort()).toEqual([...TRACK_KEYS].sort());
    for (const e of fx.entries) expect(Object.keys(e).sort()).toEqual([...ENTRY_KEYS].sort());
  });

  it.each(TRACK_CENSUS)("%s shapes every outside entry closed: code and name null", (_name, fx) => {
    for (const e of fx.entries) {
      if (e.outside) {
        expect(e.code).toBeNull();
        expect(e.name).toBeNull();
      } else {
        expect(e.code).toEqual(expect.any(String));
        expect(e.name).toEqual(expect.any(String));
      }
    }
  });

  it("trackStatesMulti puts its near-boundary entry last", () => {
    expect(trackStatesMulti.entries.map((e) => e.near_boundary)).toEqual([false, false, true]);
  });

  it("trackStatesWithOutside keeps the outside entry in the middle (server order)", () => {
    expect(trackStatesWithOutside.entries.map((e) => e.outside)).toEqual([false, true, false]);
  });

  it("the defaults are the measured state verdict and the one-entry track set", () => {
    expect(geoOf()).toEqual(geoStateMeasured);
    expect(geoStateMeasured).toMatchObject({
      code: "UT",
      name: "Utah",
      radius_m: 250,
      position_err_m: null, // WR-02: a measured AP's error is null, never 0
      tolerance_m: 250,
    });
    expect(trackStatesOf()).toEqual(trackStatesOne);
  });

  it("geoStateInterp carries the interpolated ±60 m and a 310 m radius", () => {
    expect(geoStateInterp.position_err_m).toBe(60);
    expect(geoStateInterp.radius_m).toBe(310);
  });

  it("geoStateDc is the District of Columbia; geoStateTerritory is a territory", () => {
    expect(geoStateDc).toMatchObject({ code: "DC", name: "District of Columbia" });
    expect(geoStateTerritory).toMatchObject({ code: "PR", name: "Puerto Rico" });
  });

  it("rowNamed carries a geo verdict", () => {
    expect(rowNamed.geo).toEqual(geoOf());
  });

  it("no fixture string is MAC-shaped or carries a 6+-decimal number", () => {
    const all = [...GEO_CENSUS.map(([, fx]) => fx), ...TRACK_CENSUS.map(([, fx]) => fx)];
    for (const fx of all) {
      const text = JSON.stringify(fx);
      expect(text).not.toMatch(MAC_SHAPE);
      expect(text).not.toMatch(SIX_DECIMALS);
    }
  });
});
