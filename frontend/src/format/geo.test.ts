/**
 * `stateCell` and `trackStatesLine` (07.3-07 Task 2, UI-SPEC Component Inventory 19b).
 *
 * One constructed case per row of 07.3-UI-SPEC § 2 (the State cell, including every row
 * of the `{basis}` table) and § 3 (the heading line, including `{TRACK_TITLE}`, `{NEAR}`
 * and `{OUTSIDE}` with each null rule). Every title is compared WHOLE with `toBe`: the
 * copy is the contract, and a paraphrase is a defect. The arms ref-drive cannot reach are
 * fed constructed inputs and say so (FIXTURE-ONLY in `test/fixtures.ts`).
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
  trackStatesEmpty,
  trackStatesMulti,
  trackStatesNoTrack,
  trackStatesNullFigures,
  trackStatesOf,
  trackStatesOne,
  trackStatesOtherKind,
  trackStatesOutsideOnly,
  trackStatesWithOutside,
} from "../test/fixtures.ts";
import {
  KISMET_NOT_PLACED_TITLE,
  NEVER_SIGHTED_TITLE,
  NOT_PLACED_TITLE,
  STATE_HEADER_TITLE,
  stateCell,
  trackStatesLine,
} from "./geo.ts";
import geoSource from "./geo.ts?raw";

const SIGHT = "strongest_sighting";
const INTERP = "strongest_interp";

/** The § 3 {TRACK_TITLE} for the default fixtures (1,200 fixes, 250 m). */
const TRACK_TITLE =
  "Every US state or territory the GPS track passed through, in order of first entry, " +
  "from 1,200 track fixes checked offline against the bundled Census boundary file with " +
  "a 250 m tolerance. Each network's own State column comes from its position, not from " +
  "this line.";

/**
 * CR-01 (07.3 code review): with a near-boundary entry present the opening says "or came
 * near", because a (near boundary) state was not passed through.
 */
const TRACK_TITLE_NEAR = TRACK_TITLE.replace(
  "the GPS track passed through, in order",
  "the GPS track passed through or came near, in order",
);

/**
 * CR-02 (07.3 code review): {OUTSIDE} states what the server counted -- fixes on no US
 * land AND more than the tolerance from all of it -- and says where the off-shore fixes
 * within the tolerance went (near boundary), so the figure is not read as every fix off
 * US land.
 */
const OUTSIDE_TAIL =
  " That file follows the shoreline, so open water such as a ferry crossing can read " +
  "outside US; a fix off the shore but within 250 m of land counts as near boundary " +
  "instead.";

describe("STATE_HEADER_TITLE (UI-SPEC § 1)", () => {
  it("is the header title, exact", () => {
    expect(STATE_HEADER_TITLE).toBe(
      "The US state or territory this network's position falls in, decided offline " +
        "against a Census boundary file bundled with PROWL. No geocoding service is used. " +
        "! marks an uncertain attribution: the position's error radius, plus the boundary " +
        "file's tolerance, reaches more than one place, and every candidate is named. " +
        "outside US means no US state or territory's land is within that radius; open " +
        "water inside a state can read outside US, because the file follows the " +
        "shoreline. A dash means the network has no position. Sorts A to Z, then " +
        "uncertain, then outside US; networks with no position sort last.",
    );
  });
});

describe("stateCell: state (UI-SPEC § 2)", () => {
  it("a measured position: code visible, name spoken, full title", () => {
    const c = stateCell(geoStateMeasured, SIGHT, "airodump");
    expect(c.kind).toBe("state");
    expect(c.glyph).toBeNull();
    expect(c.visible).toBe("UT");
    expect(c.spoken).toBe("Utah");
    expect(c.tone).toBe("ink");
    expect(c.cause).toBeNull();
    expect(c.title).toBe(
      "Utah. The position is inside Utah, and no other state, territory or non-US area " +
        "is within 250 m of it (a measured position plus the boundary file's 250 m " +
        "tolerance).",
    );
  });

  it("an interpolated position: the ±e basis and the server's radius", () => {
    expect(stateCell(geoStateInterp, INTERP, "airodump").title).toBe(
      "Utah. The position is inside Utah, and no other state, territory or non-US area " +
        "is within 310 m of it (an interpolated position's ±60 m error plus the boundary " +
        "file's 250 m tolerance).",
    );
  });

  it("radius_m null drops the radius sentence tail", () => {
    expect(stateCell(geoOf({ radius_m: null }), SIGHT, "airodump").title).toBe(
      "Utah. The position is inside Utah.",
    );
  });

  it("DC (D-169): code DC, titled by its name, never 'this state'", () => {
    const c = stateCell(geoStateDc, SIGHT, "airodump");
    expect(c.visible).toBe("DC");
    expect(c.spoken).toBe("District of Columbia");
    expect(c.title).toContain("District of Columbia. The position is inside District of Columbia");
    expect(c.title).not.toContain("this state");
  });

  it("a territory (D-169): its server code, titled by its name", () => {
    const c = stateCell(geoStateTerritory, SIGHT, "airodump");
    expect(c.visible).toBe("PR");
    expect(c.title.startsWith("Puerto Rico. The position is inside Puerto Rico,")).toBe(true);
    expect(c.title).not.toContain("this state");
  });
});

describe("stateCell: the {basis} table (UI-SPEC § 2)", () => {
  const titleWith = (geo: GeoAttribution, est: string | null) =>
    stateCell(geo, est, "airodump").title;
  const frame = (basis: string) =>
    "Utah. The position is inside Utah, and no other state, territory or non-US area " +
    `is within 310 m of it (${basis}).`;

  it("strongest_sighting", () => {
    expect(titleWith(geoOf({ radius_m: 310 }), SIGHT)).toBe(
      frame("a measured position plus the boundary file's 250 m tolerance"),
    );
  });

  it("strongest_interp", () => {
    expect(titleWith(geoStateInterp, INTERP)).toBe(
      frame("an interpolated position's ±60 m error plus the boundary file's 250 m tolerance"),
    );
  });

  it("any other est_method with an error figure", () => {
    expect(titleWith(geoStateInterp, "future_method")).toBe(
      frame("a position error of 60 m plus the boundary file's 250 m tolerance"),
    );
  });

  it("a null est_method with an error figure takes the 'any other value' arm", () => {
    expect(titleWith(geoStateInterp, null)).toBe(
      frame("a position error of 60 m plus the boundary file's 250 m tolerance"),
    );
  });

  it("any other est_method with the error null", () => {
    expect(titleWith(geoOf({ radius_m: 310, position_err_m: null }), "future_method")).toBe(
      frame("a position (its error radius was not returned) plus the boundary file's 250 m tolerance"),
    );
  });

  it("an interpolated row with the error null", () => {
    expect(titleWith(geoOf({ radius_m: 310, position_err_m: null }), INTERP)).toBe(
      frame(
        "an interpolated position (its error radius was not returned) plus the boundary " +
          "file's 250 m tolerance",
      ),
    );
  });

  it("tolerance_m null drops the tolerance tail on every arm", () => {
    const noT = { ...geoStateInterp, tolerance_m: null };
    expect(titleWith(noT, SIGHT)).toBe(frame("a measured position"));
    expect(titleWith(noT, INTERP)).toBe(frame("an interpolated position's ±60 m error"));
    expect(titleWith(noT, "future_method")).toBe(frame("a position error of 60 m"));
    expect(titleWith({ ...noT, position_err_m: null }, INTERP)).toBe(
      frame("an interpolated position (its error radius was not returned)"),
    );
  });

  it("figures go through count(): thousands separators", () => {
    expect(titleWith(geoOf({ radius_m: 1250, position_err_m: 1000 }), INTERP)).toContain(
      "within 1,250 m of it (an interpolated position's ±1,000 m error",
    );
  });
});

describe("stateCell: native Kismet position (D-572)", () => {
  it("basis reads as a native Kismet position, never measured", () => {
    const t = stateCell(geoStateMeasured, "native_peak", "kismet").title;
    expect(t).toContain("a native Kismet position plus the boundary file's 250 m tolerance");
    expect(t).not.toContain("measured");
  });

  it("a native row with a null error claims no missing error", () => {
    const c = stateCell({ ...geoUncertainTwo, position_err_m: null }, "native_peak", "kismet");
    expect(c.title).toContain("a native Kismet position");
    expect(c.title).not.toContain("own error was not returned");
    expect(c.title).not.toContain("measured");
  });
});

describe("stateCell: measured position with a null error (WR-02)", () => {
  it("the measured basis never prints the error, so null is never shown", () => {
    const c = stateCell(geoStateMeasured, SIGHT, "airodump");
    expect(geoStateMeasured.position_err_m).toBeNull();
    expect(c.title).toContain(
      "within 250 m of it (a measured position plus the boundary file's 250 m tolerance).",
    );
    expect(c.title).not.toMatch(/null|NaN|±0| 0 m|error radius was not returned/);
  });
});

describe("stateCell: uncertain with an unknown position error (WR-03)", () => {
  const FUTURE = "future_method";
  const unknownError = geoOf({
    kind: "uncertain",
    candidates: [{ code: "UT", name: "Utah" }],
    position_err_m: null,
  });

  it("says the error was not returned, so no state is claimed with confidence", () => {
    const c = stateCell(unknownError, FUTURE, "airodump");
    expect(c.visible).toBe("UT");
    expect(c.glyph).toBe("!");
    expect(c.title).toBe(
      "Uncertain: no single state is claimed. Within 250 m of this position (a position " +
        "(its error radius was not returned) plus the boundary file's 250 m tolerance) lie " +
        "Utah. The position itself falls in Utah. The position's own error was not " +
        "returned, so the true radius may be larger than 250 m and no state is claimed " +
        "with confidence.",
    );
  });

  it("radius null: the sentence names no figure", () => {
    expect(stateCell({ ...unknownError, radius_m: null }, FUTURE, "airodump").title).toContain(
      " The position's own error was not returned, so no state is claimed with confidence.",
    );
  });

  it("never added for a measured row (its null error is not an unknown error)", () => {
    expect(stateCell({ ...geoUncertainTwo, position_err_m: null }, SIGHT, "airodump").title).not.toContain(
      "own error was not returned",
    );
  });
});

describe("stateCell: uncertain (UI-SPEC § 2; ref-drive 1)", () => {
  it("two states: glyph apart, codes joined ' / ', warning, every name spoken", () => {
    const c = stateCell(geoUncertainTwo, SIGHT, "airodump");
    expect(c.kind).toBe("uncertain");
    expect(c.glyph).toBe("!");
    expect(c.visible).toBe("UT / ID");
    expect(c.visible).not.toContain("!");
    expect(c.tone).toBe("warning");
    expect(c.spoken).toBe("uncertain: Utah or Idaho");
    expect(c.title).toBe(
      "Uncertain: no single state is claimed. Within 250 m of this position (a measured " +
        "position plus the boundary file's 250 m tolerance) lie Utah, Idaho. The position " +
        "itself falls in Utah.",
    );
  });

  it("one state plus outside: ' / outside' last, spoken 'or outside the US'", () => {
    const c = stateCell(geoUncertainOutside, SIGHT, "airodump");
    expect(c.glyph).toBe("!");
    expect(c.visible).toBe("UT / outside");
    expect(c.spoken).toBe("uncertain: Utah or outside the US");
    expect(c.title).toBe(
      "Uncertain: no single state is claimed. Within 250 m of this position (a measured " +
        "position plus the boundary file's 250 m tolerance) lie Utah, and area outside " +
        "every US state or territory's land in the boundary file (open water or another " +
        "country). The position itself falls in Utah.",
    );
  });

  it("a position that itself falls outside every US state or territory (position_in empty)", () => {
    const c = stateCell(
      { ...geoUncertainOutside, code: null, name: null, position_in: [] },
      SIGHT,
      "airodump",
    );
    expect(c.title).toContain(
      "The position itself falls outside every US state or territory in the boundary file.",
    );
    expect(c.title.endsWith("in the boundary file.")).toBe(true);
  });

  it("WR-01: a position inside TWO places (name null) never reads 'outside every'", () => {
    const c = stateCell(
      { ...geoUncertainTwo, code: null, name: null, position_in: [...geoUncertainTwo.candidates] },
      SIGHT,
      "airodump",
    );
    expect(c.title).toBe(
      "Uncertain: no single state is claimed. Within 250 m of this position (a measured " +
        "position plus the boundary file's 250 m tolerance) lie Utah, Idaho. The position " +
        "itself falls in Utah and Idaho at once, where their boundaries meet or overlap in " +
        "the boundary file.",
    );
    expect(c.title).not.toContain("outside every");
  });

  it("WR-01: containment comes from position_in, never from name", () => {
    // name set but position_in empty: the server says the position is in no entity.
    const c = stateCell({ ...geoUncertainTwo, position_in: [] }, SIGHT, "airodump");
    expect(c.title).toContain(
      "The position itself falls outside every US state or territory in the boundary file.",
    );
  });

  it("WR-01: position_in absent drops the 'falls' sentence (D-182), never guesses", () => {
    const { position_in: _dropped, ...rest } = geoUncertainTwo;
    const c = stateCell(rest as GeoAttribution, SIGHT, "airodump");
    expect(c.title).toBe(
      "Uncertain: no single state is claimed. Within 250 m of this position (a measured " +
        "position plus the boundary file's 250 m tolerance) lie Utah, Idaho.",
    );
    expect(c.title).not.toContain("falls");
  });

  it("radius_m null opens the second sentence 'Near this position lie'", () => {
    expect(stateCell(geoUncertainNullRadius, SIGHT, "airodump").title).toBe(
      "Uncertain: no single state is claimed. Near this position lie Utah, Idaho. The " +
        "position itself falls in Utah.",
    );
  });

  it("three candidates: the title and spoken text name all three", () => {
    const c = stateCell(geoUncertainThree, SIGHT, "airodump");
    expect(c.visible).toBe("UT / ID / WY");
    expect(c.spoken).toBe("uncertain: Utah or Idaho or Wyoming");
    expect(c.title).toContain("lie Utah, Idaho, Wyoming.");
  });

  it("an interpolated uncertain row carries the interpolated basis", () => {
    const c = stateCell({ ...geoUncertainTwo, position_err_m: 60, radius_m: 310 }, INTERP, "airodump");
    expect(c.title).toContain(
      "Within 310 m of this position (an interpolated position's ±60 m error plus the " +
        "boundary file's 250 m tolerance) lie Utah, Idaho.",
    );
  });

  it("never renders a single code for an uncertain verdict", () => {
    for (const g of [geoUncertainTwo, geoUncertainOutside, geoUncertainThree]) {
      const c = stateCell(g, SIGHT, "airodump");
      expect(c.visible).toContain(" / ");
      expect(c.visible).not.toBe(g.code);
    }
  });

  it("defensive: fewer than two names still renders ! plus what was sent", () => {
    const c = stateCell({ ...geoUncertainTwo, candidates: [{ code: "UT", name: "Utah" }] }, SIGHT, "airodump");
    expect(c.glyph).toBe("!");
    expect(c.visible).toBe("UT");
    expect(c.tone).toBe("warning");
  });
});

describe("stateCell: outside_us (UI-SPEC § 2; ref-drive 0)", () => {
  it("the literal 'outside US', muted, full title", () => {
    const c = stateCell(geoOutside, SIGHT, "airodump");
    expect(c.kind).toBe("outside_us");
    expect(c.glyph).toBeNull();
    expect(c.visible).toBe("outside US");
    expect(c.spoken).toBe("outside US");
    expect(c.tone).toBe("muted");
    expect(c.title).toBe(
      "Outside US: this position is not on the land of any US state or territory in the " +
        "bundled Census boundary file, and none is within 250 m of it (a measured position " +
        "plus the boundary file's 250 m tolerance). That file follows the shoreline, so " +
        "open water, such as a harbour or a bay, can read outside US just as another " +
        "country does; a position off the shore but within the boundary file's 250 m " +
        "tolerance of land reads uncertain instead.",
    );
  });

  it("radius_m null drops ', and none is within {r} m of it ({basis})'", () => {
    expect(stateCell(geoOutsideNullRadius, SIGHT, "airodump").title).toBe(
      "Outside US: this position is not on the land of any US state or territory in the " +
        "bundled Census boundary file. That file follows the shoreline, so open water, " +
        "such as a harbour or a bay, can read outside US just as another country does; a " +
        "position off the shore but within the boundary file's 250 m tolerance of land " +
        "reads uncertain instead.",
    );
  });

  it("tolerance_m null: the basis drops its tolerance tail and the shore clause names no figure (UAT A-07.3-UAT-01)", () => {
    expect(stateCell({ ...geoOutside, tolerance_m: null }, SIGHT, "airodump").title).toBe(
      "Outside US: this position is not on the land of any US state or territory in the " +
        "bundled Census boundary file, and none is within 250 m of it (a measured " +
        "position). That file follows the shoreline, so open water, such as a harbour or " +
        "a bay, can read outside US just as another country does; a position off the " +
        "shore but within the boundary file's tolerance of land reads uncertain instead.",
    );
  });
});

describe("stateCell: unknown (UI-SPEC § 2)", () => {
  it.each([
    [
      "never_sighted",
      geoUnknownNeverSighted,
      "not located: no access-point sighting in this session, so there is no position to attribute to a state",
    ],
    [
      "not_placed",
      geoUnknownNotPlaced,
      "not located: sighted in this session, but no sighting could be placed on the GPS track, so there is no position to attribute to a state",
    ],
    [
      "no_track",
      geoUnknownNoTrack,
      "not located: this session has no GPS track, so no network has a position to attribute to a state",
    ],
    ["null cause", geoUnknownNullCause, "not located: the server returned no position and no reason"],
    ["another cause", geoUnknownOtherCause, "not located: future_cause"],
  ])("%s: the cause title, exact; empty visible (UnknownValue)", (_n, geo, title) => {
    const c = stateCell(geo, null, "airodump");
    expect(c.kind).toBe("unknown");
    expect(c.glyph).toBeNull();
    expect(c.visible).toBe("");
    expect(c.title).toBe(title);
    expect(c.spoken).toBe(title);
    expect(c.tone).toBe("muted");
    expect(c.cause).toBe(geo.cause);
  });

  it("the never_sighted wording is one exported constant (R-07.3-8), not D-175's quote", () => {
    expect(stateCell(geoUnknownNeverSighted, null, "airodump").title).toBe(NEVER_SIGHTED_TITLE);
    expect(NEVER_SIGHTED_TITLE).not.toContain("never sighted");
  });

  it("test_unknown_cells_never_name_a_code (D-175): no code token, never 'nearest'", () => {
    const unknowns = [
      geoUnknownNeverSighted,
      geoUnknownNotPlaced,
      geoUnknownNoTrack,
      geoUnknownNullCause,
      geoUnknownOtherCause,
    ];
    for (const g of unknowns) {
      // Even a server that wrongly sent a code beside `unknown` must not surface it.
      for (const geo of [g, { ...g, code: "UT", name: "Utah" }]) {
        const c = stateCell(geo, SIGHT, "airodump");
        for (const text of [c.visible, c.spoken, c.title]) {
          expect(text).not.toMatch(/\b[A-Z]{2}\b/);
          expect(text).not.toContain("nearest");
          expect(text).not.toContain("Utah");
        }
      }
    }
  });

  it("an unknown cause is looked up own-property only (T-07.3-24)", () => {
    expect(stateCell({ ...geoUnknownOtherCause, cause: "toString" }, null, "airodump").title).toBe(
      "not located: toString",
    );
    expect(stateCell({ ...geoUnknownOtherCause, cause: "__proto__" }, null, "airodump").title).toBe(
      "not located: __proto__",
    );
  });
});

describe("stateCell: the Kismet not_placed title (D-598, D-573)", () => {
  const KISMET_TITLE =
    "not located: Kismet recorded no strongest-signal fix for this device, and its packets are not used to place it, so there is no position to attribute to a state";

  it("a Kismet not_placed row reads the Kismet title, spoken the same", () => {
    const c = stateCell(geoUnknownNotPlaced, null, "kismet");
    expect(c.kind).toBe("unknown");
    expect(c.title).toBe(KISMET_NOT_PLACED_TITLE);
    expect(c.title).toBe(KISMET_TITLE);
    expect(c.spoken).toBe(KISMET_TITLE);
    expect(c.visible).toBe("");
    expect(c.cause).toBe("not_placed");
  });

  it("the Kismet title never blames the GPS track and reads like its siblings", () => {
    expect(KISMET_NOT_PLACED_TITLE.startsWith("not located: ")).toBe(true);
    expect(KISMET_NOT_PLACED_TITLE).not.toContain("GPS track");
    expect(KISMET_NOT_PLACED_TITLE).not.toContain("could be placed");
  });

  it("airodump and an unknown collector keep NOT_PLACED_TITLE byte for byte", () => {
    for (const collector of ["airodump", null] as const) {
      const c = stateCell(geoUnknownNotPlaced, null, collector);
      expect(c.title).toBe(NOT_PLACED_TITLE);
      expect(c.spoken).toBe(NOT_PLACED_TITLE);
    }
  });

  it("every other unknown cause keeps its title for every collector", () => {
    for (const collector of ["airodump", "kismet", null] as const) {
      expect(stateCell(geoUnknownNeverSighted, null, collector).title).toBe(NEVER_SIGHTED_TITLE);
      expect(stateCell(geoUnknownNoTrack, null, collector).title).toBe(
        "not located: this session has no GPS track, so no network has a position to attribute to a state",
      );
      expect(stateCell(geoUnknownNullCause, null, collector).title).toBe(
        "not located: the server returned no position and no reason",
      );
      expect(stateCell(geoUnknownOtherCause, null, collector).title).toBe(
        "not located: future_cause",
      );
    }
  });
});

describe("stateCell: defensive arms (UI-SPEC § 2)", () => {
  it("any other kind: raw, muted, titled 'geo: {kind}'", () => {
    const c = stateCell(geoOtherKind, SIGHT, "airodump");
    expect(c.kind).toBe("other");
    expect(c.glyph).toBeNull();
    expect(c.visible).toBe("nearest");
    expect(c.spoken).toBe("nearest");
    expect(c.tone).toBe("muted");
    expect(c.title).toBe("geo: nearest");
  });

  it.each([
    ["undefined", undefined],
    ["null", null],
  ])("geo %s: absent, the dash with its title", (_n, geo) => {
    const c = stateCell(geo, SIGHT, "airodump");
    expect(c.kind).toBe("absent");
    expect(c.glyph).toBeNull();
    expect(c.visible).toBe("");
    expect(c.title).toBe("the server returned no state attribution for this row");
    expect(c.tone).toBe("muted");
  });

  it("no title ever prints null, NaN, undefined or a 0 m figure (D-182)", () => {
    const all: [GeoAttribution, string][] = [
      [geoStateMeasured, SIGHT],
      [geoStateInterp, INTERP],
      [geoStateDc, SIGHT],
      [geoStateTerritory, SIGHT],
      [geoUncertainTwo, SIGHT],
      [geoUncertainOutside, SIGHT],
      [geoUncertainThree, SIGHT],
      [geoUncertainNullRadius, SIGHT],
      [geoOutside, SIGHT],
      [geoOutsideNullRadius, SIGHT],
      [geoUnknownNeverSighted, SIGHT],
      [geoUnknownNotPlaced, SIGHT],
      [geoUnknownNoTrack, SIGHT],
      [geoUnknownNullCause, SIGHT],
      [geoUnknownOtherCause, SIGHT],
      [geoOtherKind, SIGHT],
      [{ ...geoStateInterp, position_err_m: null, tolerance_m: null }, INTERP],
      [{ ...geoUncertainTwo, radius_m: null, tolerance_m: null }, INTERP],
    ];
    for (const [g, est] of all) {
      const c = stateCell(g, est, "airodump");
      for (const text of [c.visible, c.spoken, c.title]) {
        expect(text).not.toMatch(/null|NaN|undefined/);
        expect(text).not.toContain(" 0 m");
      }
    }
  });
});

describe("trackStatesLine: states (UI-SPEC § 3)", () => {
  it("one entry: singular prefix, the name, {TRACK_TITLE}", () => {
    const l = trackStatesLine(trackStatesOne);
    expect(l.kind).toBe("states");
    expect(l.glyph).toBeNull();
    expect(l.prefix).toBe("State on the GPS track: ");
    expect(l.entries).toEqual([{ code: "UT", text: "Utah", near: false, outside: false }]);
    expect(l.title).toBe(TRACK_TITLE);
  });

  it("several entries: plural prefix, server order, the near entry marked, {NEAR}", () => {
    const l = trackStatesLine(trackStatesMulti);
    expect(l.prefix).toBe("States on the GPS track: ");
    expect(l.entries).toEqual([
      { code: "UT", text: "Utah", near: false, outside: false },
      { code: "ID", text: "Idaho", near: false, outside: false },
      { code: "WY", text: "Wyoming (near boundary)", near: true, outside: false },
    ]);
    expect(l.title).toBe(
      TRACK_TITLE_NEAR +
        " (near boundary) marks a state the track came within 250 m of without any track " +
        "fix inside it. 14 track fixes were within the tolerance of a boundary.",
    );
  });

  it("an outside entry reads 'outside US' in its server position; {OUTSIDE}", () => {
    const l = trackStatesLine(trackStatesWithOutside);
    expect(l.prefix).toBe("States on the GPS track: ");
    expect(l.entries).toEqual([
      { code: "UT", text: "Utah", near: false, outside: false },
      { code: null, text: "outside US", near: false, outside: true },
      { code: "ID", text: "Idaho", near: false, outside: false },
    ]);
    expect(l.title).toBe(
      TRACK_TITLE +
        " outside US marks 9 track fixes on no US state or territory's land in the boundary " +
        "file and more than 250 m from any of it." +
        OUTSIDE_TAIL,
    );
  });

  it("one outside-only entry takes the singular prefix", () => {
    const l = trackStatesLine(trackStatesOutsideOnly);
    expect(l.prefix).toBe("State on the GPS track: ");
    expect(l.entries).toEqual([{ code: null, text: "outside US", near: false, outside: true }]);
    expect(l.title).toBe(
      TRACK_TITLE +
        " outside US marks 1,200 track fixes on no US state or territory's land in the " +
        "boundary file and more than 250 m from any of it." +
        OUTSIDE_TAIL,
    );
  });

  it("near and outside together append {NEAR} then {OUTSIDE}", () => {
    const l = trackStatesLine(
      trackStatesOf({
        entries: [
          ...trackStatesMulti.entries,
          { code: null, name: null, near_boundary: false, outside: true },
        ],
        near_boundary_fixes: 14,
        outside_fixes: 9,
      }),
    );
    expect(l.title).toBe(
      TRACK_TITLE_NEAR +
        " (near boundary) marks a state the track came within 250 m of without any track " +
        "fix inside it. 14 track fixes were within the tolerance of a boundary." +
        " outside US marks 9 track fixes on no US state or territory's land in the boundary " +
        "file and more than 250 m from any of it." +
        OUTSIDE_TAIL,
    );
  });
});

describe("trackStatesLine: null rules (UI-SPEC § 3)", () => {
  it("every figure null: 'from the track fixes', no tolerance clause, {NEAR} figure-free", () => {
    expect(trackStatesLine(trackStatesNullFigures).title).toBe(
      "Every US state or territory the GPS track passed through or came near, in order of " +
        "first entry, from the track fixes checked offline against the bundled Census boundary file. " +
        "Each network's own State column comes from its position, not from this line. " +
        "(near boundary) marks a state the track came within the boundary file's " +
        "tolerance of without any track fix inside it.",
    );
  });

  it("{NEAR} with only near_boundary_fixes null drops its second sentence", () => {
    expect(trackStatesLine({ ...trackStatesMulti, near_boundary_fixes: null }).title).toBe(
      TRACK_TITLE_NEAR +
        " (near boundary) marks a state the track came within 250 m of without any track " +
        "fix inside it.",
    );
  });

  it("{NEAR} with only tolerance_m null keeps its second sentence", () => {
    const title = trackStatesLine({ ...trackStatesMulti, tolerance_m: null }).title;
    expect(title).toContain(
      " (near boundary) marks a state the track came within the boundary file's " +
        "tolerance of without any track fix inside it. 14 track fixes were within the " +
        "tolerance of a boundary.",
    );
    expect(title).toContain("checked offline against the bundled Census boundary file. Each");
  });

  it("{OUTSIDE} with outside_fixes null", () => {
    expect(trackStatesLine({ ...trackStatesWithOutside, outside_fixes: null }).title).toBe(
      TRACK_TITLE +
        " outside US marks track fixes on no US state or territory's land in the boundary " +
        "file and more than 250 m from any of it." +
        OUTSIDE_TAIL,
    );
  });

  it("{OUTSIDE} with tolerance_m null names the boundary file's tolerance, never a figure", () => {
    const title = trackStatesLine({ ...trackStatesWithOutside, tolerance_m: null }).title;
    expect(title).toContain(
      " outside US marks 9 track fixes on no US state or territory's land in the boundary " +
        "file and more than the boundary file's tolerance from any of it. That file follows " +
        "the shoreline, so open water such as a ferry crossing can read outside US; a fix " +
        "off the shore but within the boundary file's tolerance of land counts as near " +
        "boundary instead.",
    );
    expect(title).not.toMatch(/null|NaN| 0 m/);
  });

  it("{OUTSIDE} never claims a bridge reads outside US (CR-02)", () => {
    expect(trackStatesLine(trackStatesWithOutside).title).not.toContain("bridge");
  });

  it("fixes go through count()", () => {
    expect(trackStatesLine(trackStatesOf({ fixes: 6413 })).title).toContain(
      "from 6,413 track fixes checked",
    );
  });
});

describe("trackStatesLine: no_track and defensive arms (UI-SPEC § 3)", () => {
  it("no_track: the D-12 phrase with the ⊘ glyph apart, exact title", () => {
    const l = trackStatesLine(trackStatesNoTrack);
    expect(l.kind).toBe("no_track");
    expect(l.glyph).toBe("⊘");
    expect(l.prefix).toBe("no GPS track, so no state is attributed");
    expect(l.prefix).not.toContain("⊘");
    expect(l.entries).toEqual([]);
    expect(l.title).toBe(
      "This session has no GPS track, so PROWL places no network in it and attributes no " +
        "state. Every network's State reads not located.",
    );
  });

  it("no_track: the Kismet variant lists no states and keeps the glyph (24-15 addendum)", () => {
    const l = trackStatesLine(trackStatesNoTrack, "kismet");
    expect(l.kind).toBe("no_track");
    expect(l.glyph).toBe("\u2298");
    expect(l.prefix).toBe("no GPS route was ingested, so the line lists no states");
    expect(l.title).toBe(
      "No GPS route was ingested for this session, so there is no track to list states for. Access points Kismet placed natively are still attributed to a state.",
    );
    // airodump, null and absent collector are byte-identical to the one-argument call.
    for (const k of ["airodump", null, undefined] as const) {
      expect(trackStatesLine(trackStatesNoTrack, k)).toEqual(trackStatesLine(trackStatesNoTrack));
    }
  });

  it("states with zero entries: plural prefix, the dash's title", () => {
    const l = trackStatesLine(trackStatesEmpty);
    expect(l.kind).toBe("empty");
    expect(l.glyph).toBeNull();
    expect(l.prefix).toBe("States on the GPS track: ");
    expect(l.entries).toEqual([]);
    expect(l.title).toBe("the server returned no states for this GPS track");
  });

  it.each([
    ["undefined", undefined],
    ["null", null],
  ])("track_states %s: plural prefix, the dash's title", (_n, ts) => {
    const l = trackStatesLine(ts as TrackStates | null | undefined);
    expect(l.kind).toBe("absent");
    expect(l.glyph).toBeNull();
    expect(l.prefix).toBe("States on the GPS track: ");
    expect(l.entries).toEqual([]);
    expect(l.title).toBe("the server returned no track state set for this session");
  });

  it("any other kind: 'States on the GPS track: {kind}', titled 'track_states: {kind}'", () => {
    const l = trackStatesLine(trackStatesOtherKind);
    expect(l.kind).toBe("other");
    expect(l.glyph).toBeNull();
    expect(l.prefix).toBe("States on the GPS track: ");
    expect(l.entries).toEqual([
      { code: null, text: "future_kind", near: false, outside: false },
    ]);
    expect(l.title).toBe("track_states: future_kind");
  });

  it("no heading-line title ever prints null, NaN or undefined (D-182)", () => {
    const all = [
      trackStatesOne,
      trackStatesMulti,
      trackStatesWithOutside,
      trackStatesOutsideOnly,
      trackStatesNoTrack,
      trackStatesEmpty,
      trackStatesNullFigures,
      trackStatesOtherKind,
      { ...trackStatesWithOutside, fixes: null, outside_fixes: null, tolerance_m: null },
    ];
    for (const ts of all) {
      const l = trackStatesLine(ts);
      for (const text of [l.prefix, l.title, ...l.entries.map((e) => e.text)]) {
        expect(text).not.toMatch(/null|NaN|undefined/);
      }
    }
  });
});

/** Block comments, then whole-line `//` comments: enough for a module with no `//` in a string. */
function stripComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

describe("format/geo.ts source (UI-SPEC 19a, D-182)", () => {
  const code = stripComments(geoSource);

  it("test_geo_builder_imports_only_count: one non-type import, from ./count.ts", () => {
    const imports = code.match(/^import\s[^;]*;/gm) ?? [];
    const valueImports = imports.filter((i) => !/^import\s+type\s/.test(i));
    expect(valueImports).toHaveLength(1);
    expect(valueImports[0]).toMatch(/from\s+"\.\/count\.ts"/);
    expect(valueImports[0]).toMatch(/\{\s*count\s*\}/);
  });

  it("never rounds a figure itself: no Math.ceil (the server rounds)", () => {
    expect(code.length).toBeGreaterThan(1000);
    expect(code).not.toContain("Math.ceil");
  });

  it("keyed lookups use Object.hasOwn, never `in`", () => {
    expect(code).toContain("Object.hasOwn");
    expect(code).not.toMatch(/\bin\s+[A-Z_]{3,}\b/);
  });
});
