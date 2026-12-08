import { describe, expect, it } from "vitest";
import type { CardPositionCheck, CardPositionCheckAp, ErrBasisState } from "../api/types.ts";
import * as copy from "./crossCheck.ts";
import {
  CARD_LEAD_NA_UNKNOWN,
  CROSSCHECK_FLOOR_M,
  CROSSCHECK_NA_TEXT,
  CROSSCHECK_OUTLIER_M,
  CROSSCHECK_SPEED_FLOOR_MS,
  CROSSCHECK_UNKNOWN_TEXT,
  CROSSCHECK_UNKNOWN_TITLE,
  CROSSCHECK_WINDOW_S,
  NATIVE_BASE_TITLE,
  OUTLIER_SECTION_LABEL,
  OUTLIER_UNKNOWN_NOTE,
  RADIUS_UNKNOWN_TITLE,
  UNTESTED_TAG,
  basisLine,
  crossCheckTitle,
  figuresText,
  offsetText,
  outlierLabel,
  outlierNote,
  radiusText,
  residualText,
  timingNotUsedText,
  timingText,
  timingTitle,
  verdictLead,
} from "./crossCheck.ts";
import { NO_ROUTE_REASON } from "./report.ts";

const PM = String.fromCodePoint(0xb1);

const CONSTANTS = {
  window_s: 30,
  speed_floor_ms: 3,
  floor_m: 1,
  outlier_m: 10,
  agrees_p95_m: 1,
  partly_p95_m: 10,
  min_tested: 30,
};

const DRIVE_C_AP: CardPositionCheckAp = {
  population: 4571,
  tested: 4356,
  no_fix: 215,
  no_fix_time: 0,
  no_track_near: 0,
  outside_track_window: 0,
  no_route: 0,
  residual_p50_m: 0.05,
  residual_p95_m: 0.08,
  residual_max_m: 0.76,
  offset_n: 4189,
  offset_p5_s: 1.37,
  offset_p50_s: 2.17,
  offset_p95_s: 2.7,
  offset_too_large: false,
  offset_no_speed: 0,
  timejoin_p50_m: 15.2,
};

const value = (
  over: Partial<CardPositionCheckAp> = {},
  verdict: CardPositionCheck["verdict"] = "agrees",
): CardPositionCheck => ({
  state: "value",
  reason: null,
  verdict,
  ap: { ...DRIVE_C_AP, ...over },
  clients: null,
  constants: CONSTANTS,
});

const driveC = value();
const NA: CardPositionCheck = {
  state: "na",
  reason: "no_route",
  verdict: null,
  ap: null,
  clients: null,
  constants: null,
};
const UNKNOWN: CardPositionCheck = {
  state: "unknown",
  reason: "not_cross_checked",
  verdict: null,
  ap: null,
  clients: null,
  constants: null,
};

describe("residualText", () => {
  it.each([
    [0.037, "0.1 m"],
    [0.08, "0.1 m"],
    [0.3, "0.3 m"],
    [0.31, "0.4 m"],
    [0.0, "0.1 m"],
    [1.0, "1 m"],
    [13.2, "14 m"],
    [1202.4, "1,203 m"],
  ])("%s -> %s", (m, out) => {
    expect(residualText(m)).toBe(out);
  });
  it("never shows 1.0 m below a metre", () => {
    expect(residualText(0.96)).toBe("1 m");
  });
});

describe("radiusText", () => {
  it.each([
    [1, `${PM}1m`],
    [15.2, `${PM}16m`],
    [250.01, `${PM}251m`],
  ])("%s -> %s", (m, out) => {
    expect(radiusText(m)).toBe(out);
  });
});

describe("offsetText", () => {
  it("rounds half up with a minimum of 1", () => {
    expect(offsetText(2.17)).toBe("about 2 s behind");
    expect(offsetText(0.5)).toBe("about 1 s behind");
    expect(offsetText(-2.6)).toBe("about 3 s ahead of");
    expect(offsetText(0.3)).toBe("within 1 s");
  });
});

describe("verdictLead", () => {
  it("gives the four leads", () => {
    expect(verdictLead(value({}, "agrees"))).toBe("Agrees with the track recorder:");
    expect(verdictLead(value({}, "partly"))).toBe("Partly agrees with the track recorder:");
    expect(verdictLead(value({}, "disagrees"))).toBe("Disagrees with the track recorder:");
    expect(verdictLead(value({}, "too_few"))).toBe(
      "Too few fixes to judge against the track recorder:",
    );
  });
  it("na and unknown share one lead", () => {
    expect(verdictLead(NA)).toBe("Track recorder cross-check:");
    expect(verdictLead(UNKNOWN)).toBe("Track recorder cross-check:");
    expect(CARD_LEAD_NA_UNKNOWN).toBe("Track recorder cross-check:");
  });
});

describe("figuresText", () => {
  it("reads the drive-c sentence", () => {
    expect(figuresText(driveC)).toBe(
      "95% of fixes within 0.1 m (4,356 of 4,571 APs tested; 215 had no Kismet fix).",
    );
  });
  it("orders and singularises the untested segments", () => {
    const pc = value({
      population: 20,
      tested: 5,
      no_fix: 1,
      no_fix_time: 2,
      no_track_near: 3,
      outside_track_window: 1,
    });
    expect(figuresText(pc)).toBe(
      "95% of fixes within 0.1 m (5 of 20 APs tested; 1 had no Kismet fix; 2 had no fix time; 3 had no track point within 30 s; 1 was outside the track's time span).",
    );
    expect(figuresText(value({ outside_track_window: 4, no_fix: 0 }))).toContain(
      "4 were outside the track's time span",
    );
  });
  it("uses the served window", () => {
    const pc = value({ no_fix: 0, no_track_near: 2 });
    pc.constants = { ...CONSTANTS, window_s: 45 };
    expect(figuresText(pc)).toContain("2 had no track point within 45 s");
  });
  it("says 1 of 1 AP tested", () => {
    expect(figuresText(value({ population: 1, tested: 1, no_fix: 0 }, "too_few"))).toBe(
      "95% of fixes within 0.1 m (1 of 1 AP tested).",
    );
  });
  it("tested 0 says no fix could be tested", () => {
    const pc = value(
      { population: 3, tested: 0, no_fix: 3, residual_p50_m: null, residual_p95_m: null, residual_max_m: null },
      "too_few",
    );
    expect(figuresText(pc)).toBe("no fix could be tested (0 of 3 APs tested; 3 had no Kismet fix).");
  });
});

describe("timingText", () => {
  it("drive-c reads behind", () => {
    expect(timingText(driveC)).toBe(
      "Kismet's timestamps ran about 2 s behind the track recorder (4,189 moving fixes). This is a timing difference, not a position error.",
    );
  });
  it("ahead, matched, and the half-second edge", () => {
    expect(timingText(value({ offset_p50_s: -2.6 }))).toContain("about 3 s ahead of the track recorder");
    expect(timingText(value({ offset_p50_s: 0.3 }))).toBe(
      "Kismet's timestamps matched the track recorder to within 1 s (4,189 moving fixes).",
    );
    expect(timingText(value({ offset_p50_s: 0.5 }))).toContain("about 1 s behind");
    expect(timingText(value({ offset_p50_s: -0.5 }))).toContain("about 1 s ahead of");
  });
  it("singular moving fix", () => {
    expect(timingText(value({ offset_n: 1 }))).toContain("(1 moving fix).");
  });
  it("precedence: not measured beats too large, and too large never prints p50", () => {
    expect(timingText(value({ offset_n: 0, offset_too_large: true, offset_p50_s: -29.6 }))).toBe(
      "Timing difference not measured: no tested fix was taken while moving faster than 3 m/s.",
    );
    const big = timingText(value({ offset_too_large: true, offset_p50_s: -29.6 }));
    expect(big).toBe("Timing difference too large to measure within 30 s.");
    expect(big).not.toMatch(/29|30\.|behind|ahead/);
  });
  it("a track with no logged speed never blames a slow car (26 review WR-02)", () => {
    expect(timingText(value({ offset_n: 0, tested: 12, offset_no_speed: 12 }))).toBe(
      "Timing difference not measured: the track recorder logged no speed for the tested fixes.",
    );
    const mixed = timingText(value({ offset_n: 0, tested: 12, offset_no_speed: 5 }));
    expect(mixed).toBe(
      "Timing difference not measured: no tested fix had a logged track speed above 3 m/s.",
    );
    for (const s of [mixed, timingText(value({ offset_n: 0, tested: 12, offset_no_speed: 12 }))])
      expect(s).not.toMatch(/stopped|slower|moving faster/);
  });
  it("is empty outside the value state", () => {
    expect(timingText(NA)).toBe("");
    expect(timingText(UNKNOWN)).toBe("");
  });
});

describe("crossCheckTitle", () => {
  it("carries the drive-c figures and the disclaimer", () => {
    const t = crossCheckTitle(driveC)!;
    expect(t).toContain("independent track recorder on the same receiver");
    expect(t).toContain("Half are within 0.1 m");
    expect(t).toContain("95% within 0.1 m");
    expect(t).toContain("the largest is 0.8 m");
    expect(t).toContain("Agrees means 95% within 1 m");
    expect(t).toContain("it does not say how close the receiver was to the true position");
  });
  it("na and unknown give the reason only", () => {
    expect(crossCheckTitle(NA)).toBe(NO_ROUTE_REASON);
    expect(crossCheckTitle(UNKNOWN)).toBe(CROSSCHECK_UNKNOWN_TITLE);
    expect(crossCheckTitle({ ...NA, reason: "airodump" })).toBeNull();
  });
});

describe("timingNotUsedText and timingTitle", () => {
  it("is null when every tested fix was used", () => {
    expect(timingNotUsedText(30, 30, 3, 0)).toBeNull();
    expect(timingNotUsedText(10, 12, 3, 0)).toBeNull();
  });
  it("singular, plural, and the served speed floor", () => {
    expect(timingNotUsedText(31, 30, 3, 0)).toBe(
      "1 fix was not used for timing: the car was stopped or slower than 3 m/s.",
    );
    expect(timingNotUsedText(4356, 4189, 3, 0)).toBe(
      "167 fixes were not used for timing: the car was stopped or slower than 3 m/s.",
    );
    expect(timingNotUsedText(40, 30, 5, 0)).toContain("slower than 5 m/s");
  });
  it("names the no-speed fixes apart from the slow ones (26 review WR-02)", () => {
    expect(timingNotUsedText(12, 0, 3, 12)).toBe(
      "12 fixes were not used for timing: the track recorder logged no speed for them.",
    );
    expect(timingNotUsedText(31, 30, 3, 1)).toBe(
      "1 fix was not used for timing: the track recorder logged no speed for it.",
    );
    expect(timingNotUsedText(4356, 4189, 3, 100)).toBe(
      "67 fixes were not used for timing: the car was stopped or slower than 3 m/s." +
        " 100 fixes were not used for timing: the track recorder logged no speed for them.",
    );
    // A served count larger than the excluded fixes never makes the slow count negative.
    expect(timingNotUsedText(40, 30, 3, 99)).toBe(
      "10 fixes were not used for timing: the track recorder logged no speed for them.",
    );
    expect(timingTitle(value({ offset_n: 0, tested: 12, offset_no_speed: 12 }))).toBe(
      "12 fixes were not used for timing: the track recorder logged no speed for them.",
    );
  });
  it("the drive-c title keeps the clock explanation and ends with the sentence", () => {
    const t = timingTitle(driveC)!;
    expect(t).toContain("capture computer's clock");
    expect(t).toContain("1.4 s to 2.7 s");
    expect(t).toContain("a median 16 m from the track");
    expect(t.endsWith("167 fixes were not used for timing: the car was stopped or slower than 3 m/s.")).toBe(
      true,
    );
  });
  it("the other arms have the sentence as their whole title", () => {
    expect(timingTitle(value({ offset_p50_s: 0.3 }))).toBe(
      "167 fixes were not used for timing: the car was stopped or slower than 3 m/s.",
    );
    expect(timingTitle(value({ offset_n: 0, tested: 12 }))).toBe(
      "12 fixes were not used for timing: the car was stopped or slower than 3 m/s.",
    );
    const big = timingTitle(value({ offset_too_large: true, offset_p50_s: -29.6 }))!;
    expect(big).toBe("167 fixes were not used for timing: the car was stopped or slower than 3 m/s.");
  });
  it("has no title when there is nothing to say", () => {
    expect(timingTitle(value({ tested: 4189, offset_p50_s: 0.3 }))).toBeNull();
    expect(timingTitle(NA)).toBeNull();
  });
  it("the not-measured arm with no tested fix has no title", () => {
    expect(timingTitle(value({ tested: 0, offset_n: 0 }))).toBeNull();
  });
});

describe("NA and unknown card text", () => {
  it("builds the n/a text from the imported reason", () => {
    expect(`${CARD_LEAD_NA_UNKNOWN} ${CROSSCHECK_NA_TEXT}`).toBe(
      "Track recorder cross-check: n/a (no GPS route was ingested for this session)",
    );
    expect(CROSSCHECK_UNKNOWN_TEXT).toBe("not computed yet; restart PROWL to compute it");
    expect(CROSSCHECK_UNKNOWN_TITLE).toBe(
      "not computed yet; restart PROWL to run the track cross-check",
    );
  });
});

const tested = (): ErrBasisState => ({ state: "value", value: "tested", reason: null });
const basis = (key: "session_p95" | "floor_untested" | "floor_no_route"): ErrBasisState => ({
  state: "value",
  value: key,
  reason: null,
});
const BASIS_UNKNOWN: ErrBasisState = { state: "unknown", value: null, reason: "not_cross_checked" };

describe("basisLine", () => {
  it("tested, three ranges", () => {
    expect(basisLine({ err_basis: tested(), crosscheck_reason: null, radius_source_m: 0.08 })).toBe(
      "Track cross-check: 0.1 m from the track recorder's nearest point. The radius is the 1 m floor.",
    );
    expect(basisLine({ err_basis: tested(), crosscheck_reason: null, radius_source_m: 4.2 })).toBe(
      `Track cross-check: 5 m from the track recorder's nearest point, so the radius is ${PM}5m.`,
    );
    expect(basisLine({ err_basis: tested(), crosscheck_reason: null, radius_source_m: 13.2 })).toBe(
      `Track cross-check: 14 m from the track recorder's nearest point, so the radius is ${PM}14m. That is more than 10 m, so the map can draw its outlier line.`,
    );
  });
  it("session_p95 with each reason", () => {
    expect(
      basisLine({ err_basis: basis("session_p95"), crosscheck_reason: "no_track_near", radius_source_m: 0.4 }),
    ).toBe(
      "Track cross-check: not tested, because the track has no point within 30 s of this fix. The radius comes from the session's tested fixes: 95% within 0.4 m, never below the 1 m floor.",
    );
    expect(
      basisLine({ err_basis: basis("session_p95"), crosscheck_reason: "no_fix_time", radius_source_m: 2 }),
    ).toContain("because Kismet stored no time for this fix.");
  });
  it("floor_untested and floor_no_route", () => {
    expect(
      basisLine({ err_basis: basis("floor_untested"), crosscheck_reason: "outside_track_window", radius_source_m: null }),
    ).toBe(
      "Track cross-check: not tested, because this fix was taken outside the track's time span. No fix in this session could be tested, so the radius is the 1 m floor.",
    );
    expect(
      basisLine({ err_basis: basis("floor_no_route"), crosscheck_reason: null, radius_source_m: null }),
    ).toBe(
      "Track cross-check: not tested, because no GPS route was ingested for this session. The radius is the 1 m floor.",
    );
  });
  it("unknown and rows with no native radius", () => {
    expect(basisLine({ err_basis: BASIS_UNKNOWN, crosscheck_reason: null, radius_source_m: null })).toBe(
      "Track cross-check: radius not computed yet. Restart PROWL to run it.",
    );
    expect(
      basisLine({ err_basis: { state: "na", value: null, reason: "kismet" }, crosscheck_reason: null, radius_source_m: null }),
    ).toBeNull();
    expect(
      basisLine({
        err_basis: { state: "value", value: "interpolation", reason: null },
        crosscheck_reason: null,
        radius_source_m: null,
      }),
    ).toBeNull();
  });
});

describe("tag, titles and legend copy", () => {
  it("fixed strings", () => {
    expect(UNTESTED_TAG).toBe("(untested)");
    expect(RADIUS_UNKNOWN_TITLE).toBe("radius not computed yet; restart PROWL to run the track cross-check");
    expect(NATIVE_BASE_TITLE).toBe(
      "est_method: native_peak. Kismet's own GPS fix at the device's strongest packet.",
    );
    expect(OUTLIER_SECTION_LABEL).toBe("Track cross-check");
    expect(OUTLIER_UNKNOWN_NOTE).toBe("Restart PROWL to run the track cross-check.");
  });
  it("outlierLabel", () => {
    expect(outlierLabel("value", 0)).toBe("Outlier lines (0 outliers)");
    expect(outlierLabel("value", 1)).toBe("Outlier lines (1 outlier)");
    expect(outlierLabel("value", 4254)).toBe("Outlier lines (4,254 outliers)");
    expect(outlierLabel("na", null)).toBe("Outlier lines (n/a, no GPS route)");
    expect(outlierLabel("unknown", null)).toBe("Outlier lines (not computed yet)");
  });
  it("outlierNote uses the served distance", () => {
    expect(outlierNote(10)).toBe(
      "A line joins each Kismet fix more than 10 m from the track to its nearest track point.",
    );
    expect(outlierNote(12)).toContain("more than 12 m");
  });
  it("numeric twins", () => {
    expect([CROSSCHECK_FLOOR_M, CROSSCHECK_OUTLIER_M, CROSSCHECK_WINDOW_S, CROSSCHECK_SPEED_FLOOR_MS]).toEqual([
      1, 10, 30, 3,
    ]);
  });
});

describe("forbidden-words census", () => {
  const banned = [
    /accuracy/i,
    /accurate/i,
    /GPS error/i,
    /precise/i,
    /precision/i,
    /\bsafe\b/i,
    /\bwrong\b/i,
    /!/,
    /—/,
    /Phase/i,
    /\bD-\d+/,
  ];
  it("no string over any arm matches", () => {
    const strings: string[] = [];
    for (const v of Object.values(copy)) if (typeof v === "string") strings.push(v);
    const pcs: CardPositionCheck[] = [
      driveC,
      NA,
      UNKNOWN,
      value({}, "partly"),
      value({}, "disagrees"),
      value({ tested: 0, population: 3, no_fix: 3, residual_p95_m: null }, "too_few"),
      value({ no_fix: 1, no_fix_time: 1, no_track_near: 2, outside_track_window: 1 }),
      value({ offset_p50_s: -2.6 }),
      value({ offset_p50_s: 0.3 }),
      value({ offset_n: 0 }),
      value({ offset_n: 0, tested: 12, offset_no_speed: 12 }),
      value({ offset_n: 0, tested: 12, offset_no_speed: 5 }),
      value({ offset_no_speed: 100 }),
      value({ offset_too_large: true }),
    ];
    for (const pc of pcs) {
      strings.push(verdictLead(pc), crossCheckTitle(pc) ?? "", timingTitle(pc) ?? "");
      if (pc.state === "value") strings.push(figuresText(pc), timingText(pc));
    }
    const keys = ["session_p95", "floor_untested", "floor_no_route"] as const;
    const reasons = [null, "no_fix_time", "no_track_near", "outside_track_window"];
    for (const k of keys)
      for (const r of reasons)
        strings.push(basisLine({ err_basis: basis(k), crosscheck_reason: r, radius_source_m: 0.4 }) ?? "");
    for (const r of [0.08, 4.2, 13.2])
      strings.push(basisLine({ err_basis: tested(), crosscheck_reason: null, radius_source_m: r }) ?? "");
    strings.push(basisLine({ err_basis: BASIS_UNKNOWN, crosscheck_reason: null, radius_source_m: null }) ?? "");
    for (const st of ["value", "na", "unknown"] as const) strings.push(outlierLabel(st, 3));
    strings.push(outlierNote(10), timingNotUsedText(40, 30, 3, 0) ?? "", timingNotUsedText(40, 30, 3, 4) ?? "");
    expect(strings.length).toBeGreaterThan(40);
    for (const s of strings) for (const re of banned) expect(s, s).not.toMatch(re);
  });
});
