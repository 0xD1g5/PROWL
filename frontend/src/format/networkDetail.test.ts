/**
 * `tierText` (D-115), `probesCell` (D-119 amended, D-125) and `sortClients` (D-118).
 *
 * Every row of UI-SPEC § 14's tier table and § 15's probes-cell table is here,
 * INCLUDING the arms ref-drive cannot reach (`strongest_interp` with a null radius, an
 * unknown future `est_method`). Those are fed constructed inputs and are labelled
 * FIXTURE-ONLY: no row below claims to have reached them on the ref-drive capture.
 */

import { describe, expect, it } from "vitest";

import {
  clientOf,
  geoStateInterp,
  probeTally,
  readingOf,
  syntheticMac,
  tsfHex,
  uptimeDisagree,
  uptimeImplausibleCorrupt,
  uptimeImplausibleCounter,
  uptimeImplausibleOverflow,
  uptimeNoBeacon,
  uptimeNoBeaconWithNetxml,
  uptimeNotParsed,
  uptimeOf,
  uptimeSiblings,
  uptimeTwoUnverified,
  uptimeSubMinute,
} from "../test/fixtures.ts";
import type { Uptime } from "../api/types.ts";
import {
  BACKFILL_COMMAND,
  disagreeTitle,
  implausibleTitle,
  KISMET_NOT_LOCATED_REASON,
  type NativeBasis,
  NATIVE_GLYPH,
  probesCell,
  sortClients,
  tierText,
  uptimeBasis,
  uptimeFigure,
  uptimeSpoken,
  uptimeText,
} from "./networkDetail.ts";
import networkDetailSource from "./networkDetail.ts?raw";
import { stateCell } from "./geo.ts";
import { NA_TITLE_UPTIME, notCapturedText } from "./notCaptured.ts";
import {
  pqcBrokenMultiPath,
  pqcBrokenOpen,
  pqcBrokenOpenIeNone,
  pqcBrokenTkipOnly,
  pqcBrokenWep,
  pqcBrokenWpaNoCipher,
  pqcConflict,
  pqcDetailOf,
  pqcIeNoneConflict,
  pqcOf,
  pqcResolvedByIe,
  pqcRowView,
  pqcSafeFixture,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownCmac,
  pqcUnknownNoEvidence,
  pqcUnknownWpaNoCipherFlip,
  pqcUnrecognisedBucket,
  pqcVulnerableEnterpriseOpen,
  pqcVulnerableTransition,
  pqcWeakened128,
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakenedNullBits,
} from "../test/fixtures.ts";
import type { PqcDetail } from "../api/types.ts";
import {
  pqcBasis,
  pqcBitsCell,
  pqcNistCell,
  pqcNotes,
  pqcRawLine,
  pqcText,
  PQC_KISMET_AKM_WHERE,
  PQC_KISMET_EVIDENCE,
  PQC_KISMET_EVIDENCE_TITLE,
  PQC_KISMET_NO_EVIDENCE_BASIS,
  PQC_KISMET_RAW_LEAD,
  PQC_KISMET_UNCLASSIFIED_BASIS,
} from "./networkDetail.ts";

const MEASURED_TITLE =
  "est_method: strongest_sighting. Placed at its strongest sighting from a GPS track fix.";
const NOT_LOCATED_REASON =
  "No sighting in this session could be placed from the GPS track.";

describe("tierText (D-115)", () => {
  it("renders strongest_sighting as measured, in ink, with the raw value in the title", () => {
    expect(tierText("strongest_sighting", null, "airodump", null)).toEqual({
      kind: "measured",
      word: "measured",
      glyph: null,
      radius: null,
      tone: "ink",
      title: MEASURED_TITLE,
      radiusTitle: null,
      reason: null,
      raw: "strongest_sighting",
    });
  });

  it("ignores err_m on a measured placement (D-61)", () => {
    expect(tierText("strongest_sighting", 12.3, "airodump", null)).toEqual(
      tierText("strongest_sighting", null, "airodump", null),
    );
  });

  it("renders strongest_interp as interpolated with a radius, in warning", () => {
    const t = tierText("strongest_interp", 23, "airodump", null);
    expect(t.kind).toBe("interpolated");
    expect(t.word).toBe("interpolated");
    expect(t.radius).toBe(23);
    expect(t.tone).toBe("warning");
    expect(t.title).toBe(
      "est_method: strongest_interp. Placed by gated interpolation across a GPS gap. Error radius 23 m.",
    );
    expect(t.radiusTitle).toBeNull();
    expect(t.reason).toBeNull();
    expect(t.raw).toBe("strongest_interp");
  });

  it.each([
    [15.0, 15],
    [15.2, 16],
    [150000001 / 10 ** 7, 16],
    [15.9, 16],
  ])("rounds the radius UP, never down: %s -> ±%sm (M10)", (err, shown) => {
    expect(tierText("strongest_interp", err, "airodump", null).radius).toBe(shown);
  });

  // UPDATED BECAUSE THE CONTRACT MOVED (D-308, R-11-10, A-11-8): the title prints the same
  // ceiled radius as the visible badge and the map popup, never the raw float.
  it("D-308: the title prints the radius rounded UP, the badge's figure", () => {
    const t = tierText("strongest_interp", 15.2, "airodump", null);
    expect(t.title.endsWith("Error radius 16 m.")).toBe(true);
    expect(t.title).not.toContain("15.2");
    expect(t.radius).toBe(16);
    expect(tierText("strongest_interp", 20, "airodump", null).title.endsWith("Error radius 20 m.")).toBe(true);
  });

  it("D-308: for one interpolated AP the tier title figure equals the State cell basis figure", () => {
    // The server ceils `position_err_m` (backend/queries.py); 59.3 m reaches the State cell as 60.
    const err = 59.3;
    expect(geoStateInterp.position_err_m).toBe(Math.ceil(err));
    const tierFigure = /Error radius (\d+) m\./.exec(tierText("strongest_interp", err, "airodump", null).title)?.[1];
    const stateFigure = /±(\d+) m error/.exec(stateCell(geoStateInterp, "strongest_interp", "airodump").title)?.[1];
    expect(tierFigure, "no radius in the tier title").toBeDefined();
    expect(stateFigure, "no radius in the State basis").toBeDefined();
    expect(tierFigure).toBe(stateFigure);
  });

  it("[FIXTURE-ONLY, unreachable on ref-drive] interp with a null radius says so", () => {
    const t = tierText("strongest_interp", null, "airodump", null);
    expect(t.kind).toBe("interpolated");
    expect(t.word).toBe("interpolated");
    expect(t.radius).toBeNull();
    expect(t.tone).toBe("warning");
    expect(t.radiusTitle).toBe("no error radius was returned for this estimate");
    // No "Error radius null m." -- the title never prints a value that does not exist.
    expect(t.title).not.toContain("null");
    expect(t.title).toContain("est_method: strongest_interp.");
  });

  it("renders a null est_method as not located with the reason line", () => {
    const t = tierText(null, null, "airodump", null);
    expect(t.kind).toBe("not-located");
    expect(t.word).toBe("not located");
    expect(t.tone).toBe("ink");
    expect(t.radius).toBeNull();
    expect(t.reason).toBe(NOT_LOCATED_REASON);
    expect(t.raw).toBeNull();
  });

  it("D-573: a Kismet not-located row says Kismet recorded no fix, never the GPS-track sentence", () => {
    const t = tierText(null, null, "kismet", null);
    expect(t.kind).toBe("not-located");
    expect(t.word).toBe("not located");
    expect(t.title).toBe("est_method: null");
    expect(t.glyph).toBeNull();
    expect(t.reason).toBe(KISMET_NOT_LOCATED_REASON);
    expect(t.reason).toBe(
      "Kismet recorded no strongest-signal fix for this device, so it has no position. Its individual packets are not used to place it.",
    );
    expect(t.reason).not.toContain("GPS track");
    // airodump and an unknown collector keep the track sentence byte for byte.
    expect(tierText(null, null, "airodump", null).reason).toBe(NOT_LOCATED_REASON);
    expect(tierText(null, null, null, null).reason).toBe(NOT_LOCATED_REASON);
  });

  it("every non-native arm has no glyph, for every collector", () => {
    for (const collector of ["airodump", "kismet", null] as const) {
      for (const [est, err] of [
        ["strongest_sighting", null],
        ["strongest_interp", 23],
        ["strongest_interp", null],
        [null, null],
        ["some_future_method", 5],
      ] as const) {
        expect(tierText(est, err, collector, null).glyph).toBeNull();
      }
    }
  });

  it("[FIXTURE-ONLY] renders an unknown est_method verbatim, in ink", () => {
    const t = tierText("some_future_method", 5, "airodump", null);
    expect(t.kind).toBe("other");
    expect(t.word).toBe("some_future_method");
    expect(t.tone).toBe("ink");
    expect(t.radius).toBeNull();
    expect(t.title).toBe("est_method: some_future_method");
    expect(t.reason).toBeNull();
    expect(t.raw).toBe("some_future_method");
  });
});

// XCK-03 supersedes D-571: a native position now carries the served cross-check radius and
// its basis instead of "no radius".
describe("tierText native arm (D-570; XCK-03 supersedes D-571)", () => {
  const BLACK_DIAMOND = String.fromCodePoint(0x25c6);
  const BASE =
    "est_method: native_peak. Kismet's own GPS fix at the device's strongest packet.";
  const basis = (
    key: "tested" | "session_p95" | "floor_untested" | "floor_no_route",
    source: number | null = 0.08,
    reason: string | null = null,
  ): NativeBasis => ({
    err_basis: { state: "value", value: key, reason: null },
    crosscheck_reason: reason,
    radius_source_m: source,
  });
  const UNKNOWN: NativeBasis = {
    err_basis: { state: "unknown", value: null, reason: "not_cross_checked" },
    crosscheck_reason: null,
    radius_source_m: null,
  };

  it("tested: native, glyph, ink, ceiled radius, base title then the basis sentence", () => {
    const t = tierText("native_peak", 1, "kismet", basis("tested"));
    expect(t).toMatchObject({
      kind: "native",
      word: "native",
      glyph: BLACK_DIAMOND,
      radius: 1,
      tone: "ink",
      radiusTitle: null,
      reason: null,
      raw: "native_peak",
      untested: false,
    });
    expect(t.title.startsWith(`${BASE} `)).toBe(true);
    expect(t.title).toContain("Track cross-check:");
    expect(NATIVE_GLYPH).toBe(BLACK_DIAMOND);
  });

  it("rounds the radius up: 250.01 shows 251", () => {
    expect(tierText("native_peak", 250.01, "kismet", basis("tested", 250.01)).radius).toBe(251);
  });

  it.each(["session_p95", "floor_untested", "floor_no_route"] as const)(
    "%s is flagged untested",
    (key) => {
      expect(tierText("native_peak", 1, "kismet", basis(key)).untested).toBe(true);
    },
  );

  it("unknown basis, null basis or null err_m: no radius, explicit unknown title", () => {
    const UNKNOWN_TITLE = "radius not computed yet; restart PROWL to run the track cross-check";
    for (const t of [
      tierText("native_peak", 1, "kismet", UNKNOWN),
      tierText("native_peak", 1, "kismet", null),
      tierText("native_peak", null, "kismet", basis("tested")),
    ]) {
      expect(t.kind).toBe("native");
      expect(t.radius).toBeNull();
      expect(t.radiusTitle).toBe(UNKNOWN_TITLE);
      expect(t.untested).toBe(false);
    }
  });

  it("never takes the measured, interpolated, not-located or unrecognised arm, never warning (T-24-43)", () => {
    for (const collector of ["airodump", "kismet", null] as const) {
      for (const err of [null, 0, 25]) {
        for (const b of [null, UNKNOWN, basis("tested"), basis("session_p95")]) {
          const t = tierText("native_peak", err, collector, b);
          expect(t.kind).toBe("native");
          expect(t.word).toBe("native");
          expect(t.tone).toBe("ink");
          expect(t.reason).toBeNull();
          expect(t.raw).toBe("native_peak");
        }
      }
    }
  });
});

const RANDOMIZED_TITLE =
  "Probes from a randomized MAC are not listed here, whatever Show probed SSIDs is set to.";
const NONE_TITLE = "this client was not recorded probing for any SSID in this session";
const REDACTED_TITLE = "Turn on Show probed SSIDs in the filter bar to see these names.";

describe("probesCell (D-119 amended, D-125) -- first match wins", () => {
  const mac = syntheticMac(0x40);
  const names = [
    { mac, essid: "a-essid" },
    { mac, essid: "b-essid" },
  ];

  it("randomized wins even when names are present (ref-drive: 4 such clients)", () => {
    expect(
      probesCell(true, probeTally({ redacted: false, probes: 2, essids: names })),
    ).toEqual({
      kind: "randomized",
      text: "not listed for randomized MACs",
      title: RANDOMIZED_TITLE,
    });
  });

  it("randomized wins over a redacted tally", () => {
    expect(probesCell(true, probeTally({ redacted: true, probes: 1 })).kind).toBe(
      "randomized",
    );
  });

  it("the REVEALED zero-probe fallback is none recorded, not redacted (M9)", () => {
    // queries.network_detail's fallback shape for a client that probed for nothing.
    expect(
      probesCell(false, probeTally({ redacted: false, probes: 0, essids: null })),
    ).toEqual({ kind: "none", text: "none recorded", title: NONE_TITLE });
  });

  it("a redacted zero is none recorded", () => {
    expect(probesCell(false, probeTally({ redacted: true, probes: 0 })).kind).toBe(
      "none",
    );
  });

  it("redacted, singular", () => {
    expect(probesCell(false, probeTally({ redacted: true, probes: 1 }))).toEqual({
      kind: "redacted",
      text: "redacted (1 probed SSID)",
      title: REDACTED_TITLE,
    });
  });

  it("redacted, plural, with a grouped count", () => {
    expect(probesCell(false, probeTally({ redacted: true, probes: 3 }))).toMatchObject({
      text: "redacted (3 probed SSIDs)",
    });
    expect(probesCell(false, probeTally({ redacted: true, probes: 1234 }))).toMatchObject({
      text: "redacted (1,234 probed SSIDs)",
    });
  });

  it("a server that ignored the parameter: no names held -> redacted", () => {
    expect(
      probesCell(false, probeTally({ redacted: false, probes: 2, essids: null })).kind,
    ).toBe("redacted");
  });

  it("revealed names render as a list, in server order, with no title", () => {
    expect(
      probesCell(false, probeTally({ redacted: false, probes: 2, essids: names })),
    ).toEqual({ kind: "list", essids: ["a-essid", "b-essid"] });
  });
});

describe("sortClients (D-118)", () => {
  // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-301, A-11-7): Phase 7
  // pinned airodump's -1 FIRST (R-07-2); Phase 11 reads -1 as "no reading", so it sorts with
  // null, after every real reading, ties by MAC ascending.
  it("orders best_power descending, ties by mac ascending; -1 and null together last (D-301)", () => {
    const weak = clientOf({ mac: syntheticMac(0x05), best_power: -70 });
    const unknown = clientOf({ mac: syntheticMac(0x01), best_power: null });
    const midHigh = clientOf({ mac: syntheticMac(0x09), best_power: -40 });
    const sentinel = clientOf({ mac: syntheticMac(0x07), best_power: -1 });
    const midLow = clientOf({ mac: syntheticMac(0x03), best_power: -40 });
    const input = [weak, unknown, midHigh, sentinel, midLow];
    const snapshot = [...input];

    expect(sortClients(input)).toEqual([midLow, midHigh, weak, unknown, sentinel]);
    // The input is not mutated.
    expect(input).toEqual(snapshot);
  });

  it("-1 and null interleave by MAC ascending after the real readings (A-11-7)", () => {
    const b = clientOf({ mac: syntheticMac(0x0b), best_power: -1 });
    const c = clientOf({ mac: syntheticMac(0x0c), best_power: -50 });
    const a = clientOf({ mac: syntheticMac(0x0a), best_power: null });
    const d = clientOf({ mac: syntheticMac(0x0d), best_power: -70 });
    expect(sortClients([b, c, a, d])).toEqual([c, d, a, b]);
  });

  it("keeps nulls last even when they come first in the input", () => {
    const a = clientOf({ mac: syntheticMac(0x02), best_power: null });
    const b = clientOf({ mac: syntheticMac(0x01), best_power: null });
    const c = clientOf({ mac: syntheticMac(0x03), best_power: -90 });
    expect(sortClients([a, b, c])).toEqual([c, b, a]);
  });
});

describe("uptimeFigure (D-141, R-07.1-2) -- floored, never rounded", () => {
  it.each([
    [0, "<1m"],
    [59.999, "<1m"],
    [60, "~1m"],
    [3599, "~59m"],
    [3600, "~1h"],
    [86399, "~23h"],
    [86400, "~1d"],
    [31363200, "~363d"],
    [105329664, "~1,219d"],
  ])("%s s -> %s", (s, shown) => {
    expect(uptimeFigure(s)).toBe(shown);
  });

  it("source census: uptimeFigure's body calls neither Math.round nor Math.ceil", () => {
    const start = networkDetailSource.indexOf("export function uptimeFigure");
    expect(start).toBeGreaterThanOrEqual(0);
    const end = networkDetailSource.indexOf("export ", start + 1);
    const body = networkDetailSource.slice(start, end === -1 ? undefined : end);
    expect(body).toContain("Math.floor");
    expect(body).not.toContain("Math.round");
    expect(body).not.toContain("Math.ceil");
  });
});

describe("uptimeSpoken (UI-SPEC figure spoken forms)", () => {
  it.each([
    [31363200, "about 363 days"],
    [86400, "about 1 day"],
    [3600, "about 1 hour"],
    [7200, "about 2 hours"],
    [60, "about 1 minute"],
    [2220, "about 37 minutes"],
    [30, "under 1 minute"],
  ])("%s s -> %s", (s, spoken) => {
    expect(uptimeSpoken(s)).toBe(spoken);
  });
});

describe("uptimeBasis (D-142) -- the six UI-SPEC rows", () => {
  it.each([
    [1, "unverified", 0, "1 beacon, unverified"],
    [2, "consistent", 0, "2 samples, consistent"],
    [1, "unverified", 1, "1 beacon, 1 sibling radio agrees"],
    [1, "unverified", 2, "1 beacon, 2 sibling radios agree"],
    [2, "consistent", 1, "2 samples, consistent; 1 sibling radio agrees"],
    [3, "consistent", 2, "3 samples, consistent; 2 sibling radios agree"],
    [1200, "consistent", 0, "1,200 samples, consistent"],
  ])("samples %s, verdict %s, siblings %s -> %s", (samples, verdict, siblings, text) => {
    expect(uptimeBasis(samples, verdict, siblings)).toBe(text);
  });

  it.each([[0], [1.5], [-1]])(
    "[FIXTURE-ONLY] samples %s is not a positive integer -> null",
    (samples) => {
      expect(uptimeBasis(samples, "unverified", 0)).toBeNull();
    },
  );
});

describe("uptimeBasis (CR-02) -- `consistent` only when the server's verdict says so", () => {
  it.each([
    [2, "unverified", 0, "2 samples, unverified"],
    [3, "unverified", 0, "3 samples, unverified"],
    [2, null, 0, "2 samples, unverified"],
    [2, "unverified", 1, "2 samples, 1 sibling radio agrees"],
    [2, "unverified", 2, "2 samples, 2 sibling radios agree"],
  ])("samples %s, verdict %s, siblings %s -> %s", (samples, verdict, siblings, text) => {
    const basis = uptimeBasis(samples, verdict, siblings);
    expect(basis).toBe(text);
    expect(basis).not.toContain("consistent");
  });
});

const ESTIMATE_TITLE =
  "Read from this AP's beacon timestamp (TSF) in this session's capture: the counter stood at 31,387,123 s. Shown floored to the coarsest unit. An AP's counter can be reset or start from a non-zero value, so this is an estimate of uptime, not a measurement.";
const NOT_PARSED_TITLE =
  "Beacon frames were not read for this session: it was ingested before beacon parsing existed, or the parse did not complete. Run prowl backfill-beacons with this session's folder to read them.";
const NO_BEACON_TITLE =
  "No beacon from this AP was captured in this session's .cap, so there is no TSF reading to estimate uptime from.";
const NETXML_SENTENCE =
  " Kismet's netxml holds one TSF value for it, which is not used because it may come from a probe response rather than a beacon.";
const DISAGREE_END =
  ". The AP may have restarted between samples, so its uptime is ambiguous and no figure is shown.";

/** Narrow a result to its unknown arm, failing the test if it is an estimate. */
function unknownOf(u: Uptime | null | undefined) {
  const t = uptimeText(u);
  if (t.kind !== "unknown") throw new Error(`expected unknown, got ${t.kind}`);
  return t;
}

describe("BACKFILL_COMMAND (R-07.1-4)", () => {
  it("is the CLI subcommand the not_parsed title names", () => {
    expect(BACKFILL_COMMAND).toBe("prowl backfill-beacons");
  });
});

describe("uptimeText: the estimate (D-140..D-142)", () => {
  it("renders the default estimate with its figure, spoken form, basis and title", () => {
    expect(uptimeText(uptimeOf())).toEqual({
      kind: "estimate",
      figure: "~363d",
      spoken: "about 363 days",
      basis: "1 beacon, unverified",
      basisTitle: null,
      title: ESTIMATE_TITLE,
      state: "estimate",
    });
  });

  it("renders a sub-minute estimate as <1m, under 1 minute (R-07.1-2)", () => {
    const t = uptimeText(uptimeSubMinute);
    expect(t).toMatchObject({ kind: "estimate", figure: "<1m", spoken: "under 1 minute" });
  });

  it("carries sibling agreement in the basis", () => {
    expect(uptimeText(uptimeSiblings)).toMatchObject({
      basis: "2 samples, consistent; 2 sibling radios agree",
    });
  });

  it("CR-02: two samples the server marked unverified never read `consistent`", () => {
    const t = uptimeText(uptimeTwoUnverified);
    expect(t).toMatchObject({ kind: "estimate", basis: "2 samples, unverified" });
    expect(JSON.stringify(t)).not.toContain("consistent");
  });

  it.each([
    ["null", null],
    ["NaN", Number.NaN],
    ["Infinity", Number.POSITIVE_INFINITY],
  ])("WR-04: [FIXTURE-ONLY] an estimate whose uptime_s is %s is not reported, never a zero", (_l, s) => {
    const t = uptimeText(uptimeOf({ uptime_s: s }));
    expect(t).toEqual({
      kind: "unknown",
      cause: "not reported",
      title: "the server returned an estimate without a figure",
      state: "estimate",
    });
    expect(JSON.stringify(t)).not.toMatch(/<1m|under 1 minute|\b0 s\b/);
  });

  it("[FIXTURE-ONLY] an estimate with samples 0 says basis not reported", () => {
    expect(uptimeText(uptimeOf({ samples: 0 }))).toMatchObject({
      kind: "estimate",
      basis: "basis not reported",
      basisTitle: "the server returned an estimate without a sample count",
    });
  });

  it("D-144: the builder takes ONLY the uptime, so no RSN fact can reach it", () => {
    expect(uptimeText.length).toBe(1);
    const withExtra = { ...uptimeOf(), rsn: null } as unknown as Uptime;
    expect(uptimeText(withExtra)).toEqual(uptimeText(uptimeOf()));
  });
});

describe("uptimeText: the Kismet n/a arm (D-630)", () => {
  it("serves n/a (not captured by Kismet) with the Uptime n/a title, never an unknown", () => {
    expect(uptimeText(uptimeOf({ state: "na", uptime_s: null, samples: 0, readings: [] }))).toEqual(
      {
        kind: "na",
        text: notCapturedText("kismet"),
        title: NA_TITLE_UPTIME,
        collector: "kismet",
        state: "na",
      },
    );
    expect(notCapturedText("kismet")).toBe("n/a (not captured by Kismet)");
    expect(NA_TITLE_UPTIME).toBe(
      "Uptime is read from beacon timestamps, which are not part of a Kismet capture.",
    );
  });

  it("leaves every other state's kind unchanged", () => {
    expect(uptimeText(uptimeOf()).kind).toBe("estimate");
    for (const u of [uptimeNotParsed, uptimeNoBeacon, uptimeImplausibleCorrupt, uptimeDisagree]) {
      expect(uptimeText(u).kind).toBe("unknown");
    }
  });
});

describe("uptimeText: the four unknown states (D-143, amended)", () => {
  it("not_parsed names the backfill command from the one constant", () => {
    const t = unknownOf(uptimeNotParsed);
    expect(t.cause).toBe("not parsed");
    expect(t.title).toBe(NOT_PARSED_TITLE);
    expect(t.title).toContain(BACKFILL_COMMAND);
    expect(t.state).toBe("not_parsed");
  });

  it("no_beacon without a netxml reading is the base sentence only", () => {
    const t = unknownOf(uptimeNoBeacon);
    expect(t.cause).toBe("no beacon captured");
    expect(t.title).toBe(NO_BEACON_TITLE);
  });

  it("no_beacon with a netxml reading adds the Kismet sentence", () => {
    expect(unknownOf(uptimeNoBeaconWithNetxml).title).toBe(
      NO_BEACON_TITLE + NETXML_SENTENCE,
    );
  });

  it("implausible branch A (verdict null) says likely a corrupt frame", () => {
    const t = unknownOf(uptimeImplausibleCorrupt);
    expect(t.cause).toBe("implausible reading");
    const hex = uptimeImplausibleCorrupt.readings[0]!.tsf_hex;
    expect(t.title).toBe(
      `TSF reads 1,902.4 years, above the 5-year bound, so it is not read as uptime. No second sample advanced with it, so this is likely a corrupt frame. Raw TSF 0x${hex}.`,
    );
  });

  it("implausible branch B (verdict consistent) never says corrupt", () => {
    const t = unknownOf(uptimeImplausibleCounter);
    expect(t.cause).toBe("implausible reading");
    expect(t.title).not.toContain("corrupt");
    expect(t.title).toContain(
      "the counter is running normally but did not start from zero",
    );
    expect(t.title).toContain("TSF reads 7.8 years, above the 5-year bound");
  });

  it("the bound comes from bound_s, never a frontend literal (D-126)", () => {
    const t = implausibleTitle({ ...uptimeImplausibleCorrupt, bound_s: 315_576_000 });
    expect(t).toContain("above the 10-year bound");
  });

  it("[FIXTURE-ONLY] a TSF with the top bit set computes years from tsf_hex with BigInt", () => {
    const t = unknownOf(uptimeImplausibleOverflow).title;
    const tenths =
      (BigInt("0x8000000000000005") * 10n) / (1_000_000n * 31_557_600n);
    const whole = (tenths / 10n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    const shown = `${whole}.${tenths % 10n}`;
    expect(t).toContain(`TSF reads ${shown} years`);
    expect(t).not.toContain("NaN");
    expect(t).toContain("Raw TSF 0x8000000000000005.");
  });

  it("implausible prefers the .cap reading over a netxml one listed first", () => {
    const u = {
      ...uptimeImplausibleCorrupt,
      readings: [
        readingOf({ source: "netxml", run: null, tsf_hex: tsfHex(1n) }),
        ...uptimeImplausibleCorrupt.readings,
      ],
    };
    expect(implausibleTitle(u)).toContain("1,902.4 years");
  });

  it("disagree lists the readings in time order with UTC times", () => {
    const t = unknownOf(uptimeDisagree);
    expect(t.cause).toBe("samples disagree");
    expect(t.title).toBe(
      "2 TSF samples do not advance with the clock: " +
        ".cap run 1 at 2025-09-23 12:45:30 UTC read ~12d (1,036,812 s); " +
        "Kismet netxml at 2025-09-23 12:47:02 UTC read ~3h (11,204 s)" +
        DISAGREE_END,
    );
    expect(disagreeTitle(uptimeDisagree)).toBe(t.title);
  });

  it("disagree prints an unknown source verbatim", () => {
    const u = {
      ...uptimeDisagree,
      readings: [readingOf({ source: "pcapng" }), ...uptimeDisagree.readings],
    };
    expect(disagreeTitle(u)).toContain("pcapng at ");
    expect(disagreeTitle(u)).toMatch(/^3 TSF samples/);
  });

  it("the four causes are four different words, and none carries a figure", () => {
    const causes = [
      uptimeNotParsed,
      uptimeNoBeacon,
      uptimeImplausibleCorrupt,
      uptimeDisagree,
    ].map((u) => unknownOf(u).cause);
    expect(causes).toEqual([
      "not parsed",
      "no beacon captured",
      "implausible reading",
      "samples disagree",
    ]);
    expect(new Set(causes).size).toBe(4);
    for (const c of causes) expect(c).not.toMatch(/\d/);
  });

  it("[FIXTURE-ONLY] an unrecognised state renders verbatim", () => {
    expect(uptimeText(uptimeOf({ state: "rebooted" }))).toEqual({
      kind: "unknown",
      cause: "rebooted",
      title: "uptime state: rebooted",
      state: "rebooted",
    });
  });

  it.each([[null], [undefined]])(
    "[FIXTURE-ONLY] uptime %s is not reported",
    (u) => {
      expect(unknownOf(u)).toMatchObject({
        cause: "not reported",
        title: "the server returned no uptime for this row",
      });
    },
  );
});

/* ---------------------------------------------------------------------------------- *
 * Phase 07.2 -- the PQ bits and ≈ NIST level cells (D-154..D-158, UI-SPEC §§ 3-4).
 *
 * Every expected string below is a LITERAL copied from 07.2-UI-SPEC.md, never built from
 * the module's own constants, so a drift in the module's copy goes RED here.
 * FIXTURE-ONLY rows (ref-drive 0): pqcWeakened128, pqcSafeFixture, pqcWeakenedNullBits,
 * pqcUnrecognisedBucket, pqcUnknownWpaNoCipherFlip, the constructed L3 / approximate-128
 * payloads.
 * ---------------------------------------------------------------------------------- */

const PQC_FIXTURES: Record<string, PqcDetail> = {
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakened128,
  pqcVulnerableTransition,
  pqcVulnerableEnterpriseOpen,
  pqcBrokenOpen,
  pqcBrokenOpenIeNone,
  pqcBrokenWep,
  pqcBrokenTkipOnly,
  pqcBrokenWpaNoCipher,
  pqcBrokenMultiPath,
  pqcSafeFixture,
  pqcUnknownNoEvidence,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownCmac,
  pqcUnknownWpaNoCipherFlip,
  pqcResolvedByIe,
  pqcConflict,
  pqcIeNoneConflict,
  pqcUnrecognisedBucket,
  pqcWeakenedNullBits,
};
const PQC_FIXTURE_ROWS = Object.entries(PQC_FIXTURES);

const INTERP =
  "This is an interpretation: NIST defined its levels for candidate post-quantum algorithms, benchmarked against AES key search, and no network was assessed against a NIST process.";

describe("pqcBitsCell (D-154, D-155, D-156; UI-SPEC § 3)", () => {
  it("exact 64 (ref-drive 2,199): figure, spoken, detail suffix and the exact-row title", () => {
    expect(pqcBitsCell(pqcWeakenedBeacon)).toEqual({
      kind: "figure",
      figure: "64",
      spoken: "64 bits",
      detailSuffix: " bits",
      title:
        "Read from this session's beacon: the weakest cipher a client can negotiate has a 128-bit key, which an idealised Grover search reduces to 64 bits. This describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, which can be cracked today without a quantum computer.",
    });
  });

  it("approximate 64 from the CSV (ref-drive 114): ≈64, about 64 bits, the approximate title", () => {
    expect(pqcBitsCell(pqcWeakenedCsv)).toEqual({
      kind: "figure",
      figure: "≈64",
      spoken: "about 64 bits",
      detailSuffix: " bits, approximate",
      title:
        "Approximate: the cipher's key size was not captured in a beacon. airodump's CSV names the cipher without its key size, so a 128-bit key is assumed, which an idealised Grover search reduces to 64 bits. This describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, which can be cracked today without a quantum computer.",
    });
  });

  it("exact 128 (FIXTURE-ONLY): the title reads a 256-bit key reduced to 128 bits", () => {
    const cell = pqcBitsCell(pqcWeakened128);
    expect(cell).toMatchObject({ kind: "figure", figure: "128", spoken: "128 bits" });
    expect(cell.title).toBe(
      "Read from this session's beacon: the weakest cipher a client can negotiate has a 256-bit key, which an idealised Grover search reduces to 128 bits. This describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, which can be cracked today without a quantum computer.",
    );
  });

  it("approximate with N != 64 (constructed): exact-row arithmetic, first sentence replaced", () => {
    const cell = pqcBitsCell(pqcOf({ bits: 128, bits_exact: false, nist: "L5" }));
    expect(cell).toMatchObject({
      kind: "figure",
      figure: "≈128",
      spoken: "about 128 bits",
      detailSuffix: " bits, approximate",
    });
    expect(cell.title).toBe(
      "Approximate: the cipher's key size was not captured in a beacon. The weakest cipher a client can negotiate has a 256-bit key, which an idealised Grover search reduces to 128 bits. This describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, which can be cracked today without a quantum computer.",
    );
  });

  it("quantum_vulnerable: no figure, falls to Shor", () => {
    expect(pqcBitsCell(pqcVulnerableTransition)).toEqual({
      kind: "none",
      cause: "falls to Shor",
      title:
        "No figure: this network's key establishment is public-key, which Shor's algorithm breaks, so there is no post-quantum strength to quote.",
    });
  });

  it.each([
    ["open", pqcBrokenOpen],
    ["wep", pqcBrokenWep],
    ["tkip_only", pqcBrokenTkipOnly],
    ["open + tkip", pqcBrokenMultiPath],
  ])("broken_today, cause %s (ref-drive 284): the generic broken title", (_n, pqc) => {
    expect(pqcBitsCell(pqc)).toEqual({
      kind: "none",
      cause: "broken today",
      title:
        "No figure: this network is broken without a quantum computer, so there is no strength to quote.",
    });
  });

  it("broken_today, cause wpa_no_cipher: the worst-case title", () => {
    expect(pqcBitsCell(pqcBrokenWpaNoCipher)).toEqual({
      kind: "none",
      cause: "broken today",
      title:
        "No figure: PROWL treats this network as broken today (worst case), because no beacon advertised a cipher.",
    });
  });

  it("unknown: not classified, followed by the § 5 basis for its cause", () => {
    expect(pqcBitsCell(pqcUnknownNoEvidence)).toEqual({
      kind: "none",
      cause: "not classified",
      title:
        "No figure: this network could not be classified, so no strength is quoted. Not classified: no security evidence was captured. airodump's privacy, cipher and auth fields are all empty, and no beacon was parsed for this network.",
    });
    expect(pqcBitsCell(pqcUnknownAkmNotCaptured).title).toBe(
      "No figure: this network could not be classified, so no strength is quoted. Not classified: a non-broken cipher is offered (CCMP), but the key establishment was not captured, so PROWL does not guess between Shor and Grover.",
    );
  });

  it("symmetric-only with null bits (defensive, FIXTURE-ONLY): not reported", () => {
    expect(pqcBitsCell(pqcWeakenedNullBits)).toEqual({
      kind: "none",
      cause: "not reported",
      title: "the server returned no bit figure for a symmetric-only verdict",
    });
  });

  it.each([null, undefined])("absent payload (%s): not reported", (absent) => {
    expect(pqcBitsCell(absent)).toEqual({
      kind: "none",
      cause: "not reported",
      title: "the server returned no bit figure for a symmetric-only verdict",
    });
  });

  it("the row surface and the detail surface give the same cell", () => {
    // pqcUnknownAkmUnrecognised is the one exception (ref-drive 0): the row surface carries
    // akm_selectors but not their kinds, so it cannot name WHICH selector is
    // unrecognised, and the basis drops the parenthetical rather than guess (D-149).
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      if (name === "pqcUnknownAkmUnrecognised") continue;
      expect(pqcBitsCell(pqcRowView(pqc)), name).toEqual(pqcBitsCell(pqc));
    }
    expect(pqcBitsCell(pqcRowView(pqcUnknownAkmUnrecognised)).title).toBe(
      "No figure: this network could not be classified, so no strength is quoted. Not classified: the beacon advertises a key establishment PROWL does not recognise, so it is not guessed into a bucket.",
    );
    expect(pqcBitsCell(pqcUnknownAkmUnrecognised).title).toBe(
      "No figure: this network could not be classified, so no strength is quoted. Not classified: the beacon advertises a key establishment PROWL does not recognise (00-0F-AC:31), so it is not guessed into a bucket.",
    );
  });

  it("census: never a 0 figure, never `0 bits` in a title, no figure on a figure-less bucket", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      const cell = pqcBitsCell(pqc);
      if (cell.kind === "figure") {
        expect(cell.figure, name).not.toBe("0");
        expect(["quantum_vulnerable", "broken_today", "unknown"], name).not.toContain(
          pqc.bucket,
        );
      }
      expect(cell.title, name).not.toMatch(/\b0 bits/);
    }
    // A constructed zero from a broken server is still a figure of the server's, but a
    // figure-less bucket never shows one even if the server sent bits.
    expect(pqcBitsCell(pqcDetailOf({ bucket: "quantum_vulnerable", bits: 64 })).kind).toBe(
      "none",
    );
  });
});

describe("pqcNistCell (D-157, D-158; UI-SPEC § 4)", () => {
  const L1_TITLE =
    "Roughly NIST level 1: the weakest cipher a client can negotiate has a 128-bit key, the AES-128 key search that defines level 1. The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer.";
  const L5_TITLE =
    "Roughly NIST level 5: the weakest cipher a client can negotiate has a 256-bit key, the AES-256 key search that defines level 5. The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer.";
  const CSV =
    " The cipher's key size was not captured in a beacon, so a 128-bit key is assumed.";

  it("L1 from a beacon (with the CSV rows): ≈ L1 + title + interpretation", () => {
    expect(pqcNistCell(pqcWeakenedBeacon)).toEqual({
      kind: "level",
      visible: "≈ L1",
      spoken: "roughly NIST level 1",
      title: `${L1_TITLE} ${INTERP}`,
    });
  });

  it("L1 approximate: the { CSV} sentence sits before the interpretation", () => {
    expect(pqcNistCell(pqcWeakenedCsv)).toEqual({
      kind: "level",
      visible: "≈ L1",
      spoken: "roughly NIST level 1",
      title: `${L1_TITLE}${CSV} ${INTERP}`,
    });
  });

  it("L5 (FIXTURE-ONLY): level 5, 256-bit key, AES-256", () => {
    expect(pqcNistCell(pqcWeakened128)).toEqual({
      kind: "level",
      visible: "≈ L5",
      spoken: "roughly NIST level 5",
      title: `${L5_TITLE} ${INTERP}`,
    });
  });

  const VULNERABLE =
    "No NIST equivalent: the key exchange is public-key and falls to Shor's algorithm, so no key search stands between an attacker and the session keys.";
  const BROKEN = "No NIST equivalent: this network is broken without a quantum computer.";
  const WORST =
    "No NIST equivalent: PROWL treats this network as broken today (worst case), because no beacon advertised a cipher.";

  it("quantum_vulnerable: — (none), the Shor title", () => {
    expect(pqcNistCell(pqcVulnerableTransition)).toEqual({
      kind: "none",
      visible: "— (none)",
      spoken: "no NIST equivalent",
      title: `${VULNERABLE} ${INTERP}`,
    });
  });

  it("broken_today: — (none), the broken title", () => {
    expect(pqcNistCell(pqcBrokenOpen)).toEqual({
      kind: "none",
      visible: "— (none)",
      spoken: "no NIST equivalent",
      title: `${BROKEN} ${INTERP}`,
    });
  });

  it("broken_today, wpa_no_cipher: — (none), the worst-case title", () => {
    expect(pqcNistCell(pqcBrokenWpaNoCipher)).toEqual({
      kind: "none",
      visible: "— (none)",
      spoken: "no NIST equivalent",
      title: `${WORST} ${INTERP}`,
    });
  });

  it("the vulnerable and broken titles are different facts", () => {
    const vulnerable = pqcNistCell(pqcVulnerableTransition).title;
    const broken = pqcNistCell(pqcBrokenOpen).title;
    const worst = pqcNistCell(pqcBrokenWpaNoCipher).title;
    expect(vulnerable).not.toBe(broken);
    expect(vulnerable).not.toBe(worst);
    expect(broken).not.toBe(worst);
  });

  it("unknown: no level, could not be classified", () => {
    expect(pqcNistCell(pqcUnknownNoEvidence)).toEqual({
      kind: "unknown",
      title: `No level: this network could not be classified. ${INTERP}`,
    });
  });

  it("symmetric-only with null nist (defensive): the defensive title", () => {
    expect(pqcNistCell(pqcWeakenedNullBits)).toEqual({
      kind: "unknown",
      title: `the server returned no NIST level for a symmetric-only verdict. ${INTERP}`,
    });
  });

  it.each([null, undefined])("absent payload (%s): the defensive title", (absent) => {
    expect(pqcNistCell(absent)).toEqual({
      kind: "unknown",
      title: `the server returned no NIST level for a symmetric-only verdict. ${INTERP}`,
    });
  });

  it("any other nist string (defensive): ≈ {raw}, roughly {raw}, nist: {raw}", () => {
    expect(pqcNistCell(pqcOf({ nist: "L3" }))).toEqual({
      kind: "level",
      visible: "≈ L3",
      spoken: "roughly L3",
      title: `nist: L3 ${INTERP}`,
    });
  });

  it("census over every fixture: always ≈, never Level, every title ends with the interpretation", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      const cell = pqcNistCell(pqc);
      expect(cell.title.endsWith(INTERP), name).toBe(true);
      if (cell.kind === "level") {
        expect(cell.visible.startsWith("≈ "), name).toBe(true);
        expect(cell.title, name).toContain("describes the cipher, not the deployment");
      }
      if (cell.kind !== "unknown") {
        expect(cell.visible, name).not.toMatch(/^L\d/);
        expect(cell.visible, name).not.toContain("Level");
        expect(cell.visible, name).not.toBe("0");
      }
    }
  });

  it("the row surface and the detail surface give the same cell", () => {
    for (const [, pqc] of PQC_FIXTURE_ROWS) {
      expect(pqcNistCell(pqcRowView(pqc))).toEqual(pqcNistCell(pqc));
    }
  });
});

/* ---------------------------------------------------------------------------------- *
 * Phase 07.2 -- pqcText: basis, fact list, notes N1-N9, raw line (UI-SPEC §§ 5-8).
 * ---------------------------------------------------------------------------------- */

describe("pqcBasis (UI-SPEC § 5, D-163, PQC-03): one sentence per cause", () => {
  it.each<[string, PqcDetail, string]>([
    [
      "open",
      pqcBrokenOpen,
      "Broken today, no quantum computer needed: the network is open, so its traffic is not encrypted.",
    ],
    [
      "wep",
      pqcBrokenWep,
      "Broken today, no quantum computer needed: its only protection is WEP, whose key can be recovered from captured traffic.",
    ],
    [
      "tkip_only",
      pqcBrokenTkipOnly,
      "Broken today, no quantum computer needed: the only cipher it offers is TKIP, which is deprecated and has practical attacks today.",
    ],
    [
      "wpa_no_cipher",
      pqcBrokenWpaNoCipher,
      "Only encrypted data frames were heard: airodump recorded WPA, but no beacon advertised a cipher or key establishment. PROWL treats this as the worst case, broken today. It does not mean TKIP was observed.",
    ],
    [
      "shor (public-key names only)",
      pqcVulnerableTransition,
      "Shor's algorithm breaks the public-key key exchange this network advertises (SAE). A quantum computer able to run it defeats this exchange outright, which is why it is more exposed here than a PSK network.",
    ],
    [
      "shor from the CSV",
      pqcVulnerableEnterpriseOpen,
      "Shor's algorithm breaks the public-key key exchange this network advertises (802.1X/EAP). A quantum computer able to run it defeats this exchange outright, which is why it is more exposed here than a PSK network.",
    ],
    [
      "grover",
      pqcWeakenedBeacon,
      "Grover's algorithm halves the strength of the symmetric key. Key establishment here is PSK only (PSK), so there is no public-key exchange for Shor's algorithm to break.",
    ],
    [
      "grover, two AKMs",
      pqcResolvedByIe,
      "Grover's algorithm halves the strength of the symmetric key. Key establishment here is PSK only (PSK, PSK-SHA256), so there is no public-key exchange for Shor's algorithm to break.",
    ],
    [
      "allowlisted",
      pqcSafeFixture,
      "Key establishment uses an AKM on PROWL's post-quantum allowlist (FIXTURE-PQ-AKM).",
    ],
    [
      "no_evidence",
      pqcUnknownNoEvidence,
      "Not classified: no security evidence was captured. airodump's privacy, cipher and auth fields are all empty, and no beacon was parsed for this network.",
    ],
    [
      "akm_not_captured",
      pqcUnknownAkmNotCaptured,
      "Not classified: a non-broken cipher is offered (CCMP), but the key establishment was not captured, so PROWL does not guess between Shor and Grover.",
    ],
    [
      "akm_unrecognised",
      pqcUnknownAkmUnrecognised,
      "Not classified: the beacon advertises a key establishment PROWL does not recognise (00-0F-AC:31), so it is not guessed into a bucket.",
    ],
    [
      "akm_unrecognised beside a PSK AKM (only the unrecognised selector is named)",
      pqcDetailOf({
        ...pqcUnknownAkmUnrecognised,
        akms: [
          { selector: "00-0F-AC:2", token: null, name: "PSK", kind: "psk" },
          { selector: "00-0F-AC:31", token: null, name: null, kind: "unrecognised" },
        ],
      }),
      "Not classified: the beacon advertises a key establishment PROWL does not recognise (00-0F-AC:31), so it is not guessed into a bucket.",
    ],
    [
      "cmac_ambiguous",
      pqcUnknownCmac,
      "Not classified: airodump's auth field says CMAC, which it writes for two different key establishments, PSK-SHA256 (symmetric) and FT-802.1X-SHA384 (public-key), and no beacon was parsed to tell them apart.",
    ],
    [
      "wpa_no_cipher_unknown (the flip row)",
      pqcUnknownWpaNoCipherFlip,
      "Not classified: only encrypted data frames were heard. airodump recorded WPA, but no beacon advertised a cipher or key establishment.",
    ],
    [
      "csv_unclassified (defensive)",
      pqcDetailOf({ bucket: "unknown", cause: "csv_unclassified" }),
      "Verdict basis: csv_unclassified.",
    ],
    [
      "cipher_unrecognised (defensive)",
      pqcDetailOf({ bucket: "unknown", cause: "cipher_unrecognised" }),
      "Verdict basis: cipher_unrecognised.",
    ],
    [
      "cause null",
      pqcDetailOf({ cause: null }),
      "The server returned no basis for this verdict.",
    ],
  ])("%s", (_name, pqc, expected) => {
    expect(pqcBasis(pqc)).toBe(expected);
  });

  /*
   * CR-01 (code review 2026-10-01): the basis must name the source that actually
   * decided. Each shape below is a constructed `pqc.classify` output (ref-drive 0 for the
   * first two; the third, `akm_not_captured` from the CSV, is ref-drive's 1 row).
   */
  it("CR-01: akm_unrecognised from the CSV credits airodump's auth field, not a beacon", () => {
    // classify("WPA2", "CCMP", "PSK FOO") -> unknown / akm_unrecognised, source csv.
    const csvUnrecognised = pqcDetailOf({
      ie_kind: null,
      akm_selectors: null,
      pairwise_selectors: null,
      rsn_raw_hex: null,
      wpa1_raw_hex: null,
      bits: null,
      bits_exact: null,
      nist: null,
      bucket: "unknown",
      cause: "akm_unrecognised",
      source: "csv",
      auth_raw: "PSK FOO",
      akms: [
        { selector: null, token: "PSK", name: "PSK", kind: "psk" },
        { selector: null, token: "FOO", name: null, kind: "unrecognised" },
      ],
      pairwise: [{ selector: null, token: "CCMP", name: "CCMP", broken: false }],
    });
    const expected =
      "Not classified: airodump's auth field lists a key establishment PROWL does not recognise (FOO), so it is not guessed into a bucket.";
    expect(pqcBasis(csvUnrecognised)).toBe(expected);
    // The row surface (no `akms`) must not claim a beacon either.
    const row = pqcBasis(pqcRowView(csvUnrecognised));
    expect(row).not.toMatch(/beacon/);
    expect(row).toBe(
      "Not classified: airodump's auth field lists a key establishment PROWL does not recognise, so it is not guessed into a bucket.",
    );
  });

  it("CR-01: akm_not_captured from a beacon names the beacon's pairwise ciphers, not the CSV field", () => {
    // RSN with pairwise 00-0F-AC:4 and no AKM list; the CSV cipher field disagrees.
    const beaconNoAkm = pqcDetailOf({
      bits: null,
      bits_exact: null,
      nist: null,
      bucket: "unknown",
      cause: "akm_not_captured",
      source: "beacon_ie",
      privacy_raw: "WPA2",
      cipher_raw: "",
      auth_raw: "",
      akm_selectors: [],
      pairwise_selectors: ["00-0F-AC:4"],
      akms: [],
      pairwise: [{ selector: "00-0F-AC:4", token: null, name: "CCMP-128", broken: false }],
    });
    const detail = pqcBasis(beaconNoAkm);
    expect(detail).toBe(
      "Not classified: a non-broken cipher is offered (CCMP-128), but the key establishment was not captured, so PROWL does not guess between Shor and Grover.",
    );
    expect(detail).not.toContain("()");
    // Row surface: the beacon's verbatim selectors, still never the CSV field.
    expect(pqcBasis(pqcRowView(beaconNoAkm))).toBe(
      "Not classified: a non-broken cipher is offered (00-0F-AC:4), but the key establishment was not captured, so PROWL does not guess between Shor and Grover.",
    );
  });

  it("CR-01: akm_not_captured never renders an empty `()`", () => {
    const empty = pqcDetailOf({ ...pqcUnknownAkmNotCaptured, cipher_raw: null });
    expect(pqcBasis(empty)).toBe(
      "Not classified: a non-broken cipher is offered, but the key establishment was not captured, so PROWL does not guess between Shor and Grover.",
    );
  });

  it("the wpa_no_cipher basis never names TKIP outside its denial", () => {
    const basis = pqcBasis(pqcBrokenWpaNoCipher);
    expect(basis.replace("It does not mean TKIP was observed.", "")).not.toMatch(/TKIP/);
  });
});

describe("pqcText: the fact list (UI-SPEC § 6)", () => {
  it.each([null, undefined])("absent payload (%s)", (absent) => {
    expect(pqcText(absent)).toEqual({
      absent: true,
      title: "the server returned no post-quantum verdict for this observation",
    });
  });

  function present(pqc: PqcDetail) {
    const t = pqcText(pqc);
    if ("absent" in t) throw new Error("expected a present verdict");
    return t;
  }

  it("beacon source: AKM and cipher items carry selectors", () => {
    const t = present(pqcVulnerableTransition);
    expect(t.bucket).toBe("quantum_vulnerable");
    expect(t.source).toBe("beacon_ie");
    expect(t.akms).toEqual([
      { name: "SAE", selector: "00-0F-AC:8", token: null, unrecognised: false },
      { name: "PSK", selector: "00-0F-AC:2", token: null, unrecognised: false },
    ]);
    expect(t.akmsAbsentTitle).toBeNull();
    expect(t.ciphers).toEqual([
      { name: "CCMP-128", selector: "00-0F-AC:4", token: null, unrecognised: false },
    ]);
    expect(t.ciphersCsv).toBeNull();
    expect(t.ciphersAbsentTitle).toBeNull();
    expect(t.evidence).toBe("this session's beacon");
    expect(t.evidenceTitle).toBe(
      "Decided from this session's beacon (rsn information element). Raw: RSN 0100000fac040100000fac040200000fac08000fac02c000",
    );
  });

  it("beacon with both elements: RSN and WPA1 raw, joined by `; `", () => {
    const t = present(
      pqcDetailOf({ ie_kind: "both", rsn_raw_hex: "aa", wpa1_raw_hex: "bb" }),
    );
    expect(t.evidenceTitle).toBe(
      "Decided from this session's beacon (both information element). Raw: RSN aa; WPA1 bb",
    );
  });

  it("CSV source: AKM items carry tokens, ciphers are cipher_raw verbatim", () => {
    const t = present(pqcWeakenedCsv);
    expect(t.akms).toEqual([{ name: "PSK", selector: null, token: "PSK", unrecognised: false }]);
    expect(t.ciphers).toEqual([]);
    expect(t.ciphersCsv).toBe("CCMP TKIP");
    expect(t.ciphersAbsentTitle).toBeNull();
    expect(t.evidence).toBe("airodump's CSV summary");
    expect(t.evidenceTitle).toBe(
      "Decided from airodump's CSV fields, because no beacon with an RSN or WPA information element was parsed for this network in this session.",
    );
  });

  it("an unrecognised AKM: name null, selector kept, unrecognised true", () => {
    expect(present(pqcUnknownAkmUnrecognised).akms).toEqual([
      { name: null, selector: "00-0F-AC:31", token: null, unrecognised: true },
    ]);
  });

  it("no evidence: absent titles and `none captured`", () => {
    const t = present(pqcUnknownNoEvidence);
    expect(t.akms).toEqual([]);
    expect(t.akmsAbsentTitle).toBe("no key establishment was captured for this network");
    expect(t.ciphers).toEqual([]);
    expect(t.ciphersCsv).toBeNull();
    expect(t.ciphersAbsentTitle).toBe("no cipher was captured for this network");
    expect(t.evidence).toBe("none captured");
    expect(t.evidenceTitle).toBe(
      "No beacon was parsed and airodump's CSV security fields are empty.",
    );
  });

  it.each([
    ["pqcBrokenOpenIeNone", pqcBrokenOpenIeNone],
    ["pqcIeNoneConflict", pqcIeNoneConflict],
  ])("ie_kind none (%s, P-3): the dedicated Evidence title", (_n, pqc) => {
    const t = present(pqc);
    expect(t.evidence).toBe("this session's beacon");
    expect(t.evidenceTitle).toBe(
      "Decided from this session's beacon: it carried no RSN or WPA information element, so the privacy bit decides.",
    );
  });

  /*
   * WR-01 (code review 2026-10-01): a beacon_ie row whose suites were never decoded is
   * no evidence, so the server lets the CSV decide (or reports no evidence) while still
   * sending the row's `ie_kind`. The copy must not then claim "no beacon was parsed".
   * ref-drive: 0 rows. FIXTURE-ONLY.
   */
  it("WR-01: a CSV verdict beside an undecoded beacon element says the beacon could not decide", () => {
    const t = present(
      pqcDetailOf({ ...pqcWeakenedCsv, ie_kind: "rsn", akm_selectors: [], pairwise_selectors: [] }),
    );
    expect(t.evidence).toBe("airodump's CSV summary");
    expect(t.evidenceTitle).toBe(
      "Decided from airodump's CSV fields: this session's beacon was parsed, but its security fields could not be decoded, so the beacon cannot decide.",
    );
    expect(t.evidenceTitle).not.toMatch(/no beacon/);
  });

  it("WR-01: no evidence beside an undecoded beacon element never claims no beacon was parsed", () => {
    const undecoded = pqcDetailOf({
      ...pqcUnknownNoEvidence,
      ie_kind: "none",
      akm_selectors: [],
      pairwise_selectors: [],
    });
    const t = present(undecoded);
    expect(t.evidence).toBe("none captured");
    expect(t.evidenceTitle).toBe(
      "This session's beacon was parsed, but its security fields could not be decoded, and airodump's CSV security fields are empty.",
    );
    expect(pqcBasis(undecoded)).toBe(
      "Not classified: no security evidence was captured. airodump's privacy, cipher and auth fields are all empty, and this session's beacon was parsed but its security fields could not be decoded.",
    );
    expect(pqcBasis(pqcRowView(undecoded))).toBe(pqcBasis(undecoded));
  });

  it("census: no Evidence title reads `(none information element)` or ends with `Raw: `", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      const t = present(pqc);
      expect(t.evidenceTitle, name).not.toContain("(none information element)");
      expect(t.evidenceTitle.endsWith("Raw: "), name).toBe(false);
    }
  });

  it("bits and nist are the table cells' builders, deep-equal", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      const t = present(pqc);
      expect(t.bits, name).toEqual(pqcBitsCell(pqc));
      expect(t.nist, name).toEqual(pqcNistCell(pqc));
      expect(t.basis, name).toBe(pqcBasis(pqc));
      expect(t.notes, name).toEqual(pqcNotes(pqc));
      expect(t.raw, name).toEqual(pqcRawLine(pqc));
    }
  });
});

describe("pqcNotes (UI-SPEC § 7): N1-N9, in order, each only when its condition holds", () => {
  const N1 =
    "Also offers PSK (PSK), so it is exposed on both paths: Shor's algorithm on the public-key exchange, and a downgrade to the PSK path, which has no forward secrecy.";
  const N2 =
    "No forward secrecy: anyone who recorded a handshake and later learns the passphrase can decrypt that past traffic. No quantum computer is needed.";
  const N3_ONE =
    "Also offers TKIP, which is broken today. The bucket follows the non-broken cipher a client can negotiate, but a client that settles on TKIP is exposed now.";
  const N3_MANY =
    "Also offers TKIP and WEP-40, which are broken today. The bucket follows the non-broken cipher a client can negotiate, but a client that settles on one of them is exposed now.";
  const N4 =
    "Also advertises an open path with no encryption. The bucket follows the secured path, but a client that joins the open path is exposed now.";
  const N6 =
    "The bits and NIST level describe the cipher, not the deployment. A PSK network is only as strong as its passphrase: PBKDF2 over a weak passphrase can be cracked today, without a quantum computer. The NIST level is an interpretation: NIST defined its levels for candidate post-quantum algorithms, benchmarked against AES key search, and this network was not assessed against a NIST process.";
  const N6_NO_PSK =
    "The bits and NIST level describe the cipher, not the deployment. The NIST level is an interpretation: NIST defined its levels for candidate post-quantum algorithms, benchmarked against AES key search, and this network was not assessed against a NIST process.";
  const N7 =
    "airodump's CSV summary could not classify this network; this session's beacon names its key establishment, so the beacon decides.";
  const N8 =
    "airodump's summary says Quantum-weakened; the beacon advertises Quantum-vulnerable. The beacon decides, because it is the frame itself and the CSV is airodump's summary of it.";
  const N9 =
    "This session's beacon carried no RSN or WPA information element, but airodump's summary says WPA2. The beacon decides.";

  it("weakened from a beacon: N2 then N6", () => {
    expect(pqcNotes(pqcWeakenedBeacon)).toEqual([N2, N6]);
  });

  it("N1 for the transition network (vulnerable + a PSK-family AKM), and no N2", () => {
    expect(pqcNotes(pqcVulnerableTransition)).toEqual([N1]);
  });

  it("no N1 for a vulnerable network without a PSK-family AKM", () => {
    expect(pqcNotes(pqcConflict)).not.toContain(N1);
  });

  it("N3, one legacy cipher: weakened CSV gives N2, N3, N6", () => {
    expect(pqcNotes(pqcWeakenedCsv)).toEqual([N2, N3_ONE, N6]);
  });

  it("N3, several legacy ciphers: the plural form", () => {
    expect(pqcNotes(pqcDetailOf({ legacy_ciphers: ["TKIP", "WEP-40"] }))).toEqual([
      N2,
      N3_MANY,
      N6,
    ]);
  });

  it("N3 is not shown on a broken_today verdict", () => {
    const notes = pqcNotes(pqcDetailOf({ ...pqcBrokenTkipOnly, legacy_ciphers: ["TKIP"] }));
    expect(notes.some((n) => n.includes("which is broken today. The bucket"))).toBe(false);
  });

  it("N4 for an open path beside a secured one (ref-drive 1)", () => {
    expect(pqcNotes(pqcVulnerableEnterpriseOpen)).toEqual([N4]);
  });

  it("N4 is not shown on a broken_today verdict", () => {
    expect(pqcNotes(pqcBrokenOpen)).toEqual([]);
  });

  it("N5: the other broken path, primary excluded", () => {
    expect(pqcNotes(pqcBrokenMultiPath)).toEqual([
      "Also offers TKIP, which is also broken today.",
    ]);
  });

  it("N5: `an open path` wording when open is the secondary path", () => {
    expect(
      pqcNotes(pqcDetailOf({ ...pqcBrokenTkipOnly, cause: "tkip_only", broken_paths: ["open", "tkip"] })),
    ).toEqual(["Also offers an open path, which is also broken today."]);
  });

  it("N5: an unknown path token prints verbatim (closed table, no prototype lookup)", () => {
    expect(
      pqcNotes(pqcDetailOf({ ...pqcBrokenWep, broken_paths: ["wep", "constructor"] })),
    ).toEqual(["Also offers constructor, which is also broken today."]);
  });

  it("N5 is absent with a single broken path", () => {
    expect(pqcNotes(pqcBrokenWep)).toEqual([]);
  });

  it("N6 drops its PSK sentence when no AKM is PSK-family (pqcSafeFixture), N7 follows", () => {
    expect(pqcNotes(pqcSafeFixture)).toEqual([N6_NO_PSK, N7]);
  });

  it("N7 when the beacon resolves a CSV that could not classify (ref-drive 20)", () => {
    expect(pqcNotes(pqcResolvedByIe)).toEqual([N2, N6, N7]);
  });

  it("N8 for a conflict, using the D-165 labels", () => {
    expect(pqcNotes(pqcConflict)).toEqual([N8]);
  });

  it("N9 replaces N8 when the beacon carried no element", () => {
    expect(pqcNotes(pqcIeNoneConflict)).toEqual([N9]);
  });

  it("CR-01: a beacon with no RSN/WPA element never 'names its key establishment' (N9, not N7)", () => {
    // classify("WPA2", "CCMP", "", ie={ie_kind: none, capability: 0}): CSV unknown,
    // beacon broken_today / open with no AKMs.
    const ieNoneOverBlankCsv = pqcDetailOf({
      ...pqcBrokenOpenIeNone,
      privacy_raw: "WPA2",
      cipher_raw: "CCMP",
      auth_raw: "",
      disagreement: { csv_bucket: "unknown", ie_bucket: "broken_today" },
    });
    const notes = pqcNotes(ieNoneOverBlankCsv);
    expect(notes).not.toContain(N7);
    expect(notes).toEqual([N9]);
  });

  it("CR-01: N7 needs AKMs from the beacon; without them the disagreement is stated by label (N8 form)", () => {
    // A beacon offering only TKIP and no AKM list, over a CSV airodump could not classify.
    const noAkms = pqcDetailOf({
      ...pqcBrokenTkipOnly,
      source: "beacon_ie",
      ie_kind: "rsn",
      akms: [],
      disagreement: { csv_bucket: "unknown", ie_bucket: "broken_today" },
    });
    const notes = pqcNotes(noAkms);
    expect(notes).not.toContain(N7);
    expect(notes).toContain(
      "airodump's summary says Unknown; the beacon advertises Broken today. The beacon decides, because it is the frame itself and the CSV is airodump's summary of it.",
    );
  });

  it("CR-01: N9 never quotes an empty privacy field", () => {
    const blankPrivacy = pqcDetailOf({
      ...pqcBrokenOpenIeNone,
      privacy_raw: "",
      cipher_raw: "CCMP",
      auth_raw: "PSK",
      disagreement: { csv_bucket: "quantum_weakened", ie_bucket: "broken_today" },
    });
    const notes = pqcNotes(blankPrivacy);
    expect(notes.some((n) => n.includes("says ."))).toBe(false);
    expect(notes).toContain(
      "airodump's summary says Quantum-weakened; the beacon advertises Broken today. The beacon decides, because it is the frame itself and the CSV is airodump's summary of it.",
    );
  });

  /*
   * WR-02 (code review 2026-10-01): the server quotes no bit figure or level when an
   * unrecognised pairwise cipher is on offer beside a recognised one. The note says
   * why, from the server's `pairwise[].broken === null`. ref-drive: 0 rows. FIXTURE-ONLY.
   */
  const N10_BEACON =
    "Also offers a cipher PROWL does not recognise (00-0F-AC:99), so no bit figure or NIST level is quoted: the weakest cipher a client can negotiate is not known.";

  it("WR-02: an unrecognised cipher beside CCMP gives N2 then the no-figure note, never N6", () => {
    const unknownCipher = pqcDetailOf({
      bits: null,
      bits_exact: null,
      nist: null,
      pairwise_selectors: ["00-0F-AC:4", "00-0F-AC:99"],
      pairwise: [
        { selector: "00-0F-AC:4", token: null, name: "CCMP-128", broken: false },
        { selector: "00-0F-AC:99", token: null, name: null, broken: null },
      ],
    });
    expect(pqcNotes(unknownCipher)).toEqual([N2, N10_BEACON]);
    expect(pqcBitsCell(unknownCipher).kind).toBe("none");
  });

  it("WR-02: the CSV form names the airodump token, plural when several", () => {
    const csvTwo = pqcDetailOf({
      ...pqcWeakenedCsv,
      bits: null,
      bits_exact: null,
      nist: null,
      legacy_ciphers: [],
      broken_paths: [],
      pairwise: [
        { selector: null, token: "CCMP", name: "CCMP", broken: false },
        { selector: null, token: "GMAC", name: null, broken: null },
        { selector: null, token: "XYZ", name: null, broken: null },
      ],
    });
    expect(pqcNotes(csvTwo)).toContain(
      "Also offers ciphers PROWL does not recognise (GMAC, XYZ), so no bit figure or NIST level is quoted: the weakest cipher a client can negotiate is not known.",
    );
  });

  it("WR-02: no such note on an unknown verdict (the basis already says why)", () => {
    const onlyUnknown = pqcDetailOf({
      bits: null,
      bits_exact: null,
      nist: null,
      bucket: "unknown",
      cause: "cipher_unrecognised",
      pairwise: [{ selector: "00-0F-AC:99", token: null, name: null, broken: null }],
    });
    expect(pqcNotes(onlyUnknown).some((n) => n.includes("does not recognise"))).toBe(false);
  });

  it("no notes at all for a plain broken or unknown verdict", () => {
    expect(pqcNotes(pqcBrokenWpaNoCipher)).toEqual([]);
    expect(pqcNotes(pqcUnknownNoEvidence)).toEqual([]);
  });

  it("census: N2 only for quantum_weakened; N6 exactly when nist is set", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      const notes = pqcNotes(pqc);
      expect(notes.includes(N2), name).toBe(pqc.bucket === "quantum_weakened");
      expect(
        notes.some((n) => n.startsWith("The bits and NIST level describe the cipher")),
        name,
      ).toBe(pqc.nist !== null);
    }
  });

  it("census: no note or basis calls anything secure, good, recommended or best practice", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      for (const text of [pqcBasis(pqc), ...pqcNotes(pqc)]) {
        expect(text, name).not.toMatch(/\b(secure|good|recommended|best practice)\b/i);
      }
    }
  });

  it("D-164: no note mentions PMF or a group cipher", () => {
    for (const [name, pqc] of PQC_FIXTURE_ROWS) {
      for (const text of pqcNotes(pqc)) {
        expect(text, name).not.toMatch(/PMF|group cipher/);
      }
    }
  });
});

describe("pqcRawLine (UI-SPEC § 8, D-150)", () => {
  it("values verbatim, internal spaces kept", () => {
    expect(pqcRawLine(pqcVulnerableTransition)).toEqual({
      privacy: { kind: "value", text: "WPA3 WPA2" },
      cipher: { kind: "value", text: "CCMP" },
      auth: { kind: "value", text: "SAE PSK" },
    });
  });

  it("an empty string is a recorded `(empty)`", () => {
    expect(pqcRawLine(pqcUnknownNoEvidence)).toEqual({
      privacy: { kind: "empty" },
      cipher: { kind: "empty" },
      auth: { kind: "empty" },
    });
  });

  it("null is not recorded, with a per-field title", () => {
    expect(
      pqcRawLine(pqcOf({ privacy_raw: null, cipher_raw: null, auth_raw: null })),
    ).toEqual({
      privacy: { kind: "null", title: "no privacy field is recorded for this row" },
      cipher: { kind: "null", title: "no cipher field is recorded for this row" },
      auth: { kind: "null", title: "no auth field is recorded for this row" },
    });
  });
});

describe("Kismet PQC copy (D-580, D-597, UI-SPEC Component 10)", () => {
  const kismet = (o: Partial<PqcDetail> = {}): PqcDetail =>
    pqcDetailOf({
      source: "kismet",
      bits_exact: true,
      ie_kind: null,
      akm_selectors: null,
      pairwise_selectors: null,
      rsn_raw_hex: null,
      wpa1_raw_hex: null,
      privacy_raw: "WPA2-PSK",
      cipher_raw: null,
      auth_raw: null,
      ...o,
    });
  const noFigure = { bits: null, bits_exact: null, nist: null } as const;

  it("the evidence fact names Kismet's security record, with the locked title", () => {
    const t = pqcText(kismet());
    if ("absent" in t) throw new Error("absent");
    expect(t.evidence).toBe("Kismet's security record");
    expect(t.evidenceTitle).toBe(
      "Decided from Kismet's per-network security record (its crypt bitfield), which separates CCMP-128 from CCMP-256.",
    );
    expect(PQC_KISMET_EVIDENCE).toBe(t.evidence);
    expect(PQC_KISMET_EVIDENCE_TITLE).toBe(t.evidenceTitle);
    expect(t.rawFamily).toBe("kismet");
  });

  it("no_evidence on a Kismet row reads the Kismet sentence", () => {
    const p = kismet({ ...noFigure, bucket: "unknown", cause: "no_evidence", akms: [], pairwise: [] });
    expect(pqcBasis(p)).toBe(
      "Not classified: Kismet kept no security record for this network, so there is no evidence to classify.",
    );
    expect(pqcBasis(p)).toBe(PQC_KISMET_NO_EVIDENCE_BASIS);
  });

  it("kismet_unclassified reads the D-597 sentence", () => {
    const p = kismet({ ...noFigure, bucket: "unknown", cause: "kismet_unclassified" });
    expect(pqcBasis(p)).toBe(
      "Not classified: Kismet recorded only group or management protection for this network and no pairwise cipher PROWL recognises, so it is not guessed into a bucket.",
    );
    expect(pqcBasis(p)).toBe(PQC_KISMET_UNCLASSIFIED_BASIS);
  });

  it("akm_unrecognised names Kismet's security record as the place it lists", () => {
    const row = kismet({ ...noFigure, bucket: "unknown", cause: "akm_unrecognised" });
    expect(PQC_KISMET_AKM_WHERE).toBe("Kismet's security record lists");
    expect(pqcBasis({ ...row, akms: undefined })).toBe(
      "Not classified: Kismet's security record lists a key establishment PROWL does not recognise, so it is not guessed into a bucket.",
    );
    expect(
      pqcBasis(
        kismet({
          ...noFigure,
          bucket: "unknown",
          cause: "akm_unrecognised",
          akms: [{ selector: null, token: "X", name: null, kind: "unrecognised" }],
        }),
      ),
    ).toContain("Kismet's security record lists a key establishment");
  });

  it("FE-WR-04: akm_unrecognised with no identifier drops the parenthesis; an identifier keeps it", () => {
    const noId = "Not classified: Kismet's security record lists a key establishment PROWL does not recognise, so it is not guessed into a bucket.";
    const withPsk = kismet({
      ...noFigure,
      bucket: "unknown",
      cause: "akm_unrecognised",
      akms: [
        { selector: null, token: null, name: null, kind: "unrecognised" },
        { selector: null, token: null, name: "PSK", kind: "psk" },
      ],
    });
    expect(pqcBasis(withPsk)).toBe(noId);
    expect(pqcBasis(withPsk)).not.toContain("()");
    expect(pqcBasis(kismet({ ...noFigure, bucket: "unknown", cause: "akm_unrecognised", akms: [] }))).toBe(noId);
    expect(
      pqcBasis(
        kismet({
          ...noFigure,
          bucket: "unknown",
          cause: "akm_unrecognised",
          akms: [{ selector: null, token: "X", name: null, kind: "unrecognised" }],
        }),
      ),
    ).toBe(
      "Not classified: Kismet's security record lists a key establishment PROWL does not recognise (X), so it is not guessed into a bucket.",
    );
  });

  it("FE-WR-04: an AKM with no name and no identifier reads 'unrecognised' with no trailing space", () => {
    const allow = kismet({
      bucket: "pqc_safe",
      cause: "allowlisted",
      akms: [{ selector: null, token: null, name: null, kind: "unrecognised" }],
    });
    expect(pqcBasis(allow)).toBe("Key establishment uses an AKM on PROWL's post-quantum allowlist (unrecognised).");
    const vuln = kismet({
      ...noFigure,
      bucket: "quantum_vulnerable",
      cause: "shor",
      akms: [
        { selector: null, token: null, name: "SAE", kind: "public_key" },
        { selector: null, token: null, name: null, kind: "psk" },
      ],
    });
    const words = JSON.stringify([pqcBasis(vuln), pqcNotes(vuln)]);
    expect(pqcNotes(vuln)[0]).toContain("Also offers PSK (unrecognised), so");
    expect(words).not.toMatch(/unrecognised [),]/);
  });

  it("the shared causes keep their existing sentences", () => {
    for (const cause of ["open", "wep", "tkip_only", "shor", "grover", "allowlisted"]) {
      const base = pqcDetailOf({ cause, akms: [], pairwise: [] });
      expect(pqcBasis(kismet({ cause, akms: [], pairwise: [] }))).toBe(pqcBasis(base));
    }
  });

  it("the raw line is the stored security string, led by Kismet's name", () => {
    expect(PQC_KISMET_RAW_LEAD).toBe("Kismet security string: ");
    expect(pqcRawLine(kismet()).privacy).toEqual({ kind: "value", text: "WPA2-PSK" });
    const csv = pqcText(pqcWeakenedCsv);
    if ("absent" in csv) throw new Error("absent");
    expect(csv.rawFamily).toBe("airodump");
  });

  it("no Kismet-source output names airodump or a beacon", () => {
    const fixtures: PqcDetail[] = [
      kismet(),
      kismet({ bits: 64, nist: "L1" }),
      kismet({ ...noFigure, bucket: "unknown", cause: "no_evidence", akms: [], pairwise: [] }),
      kismet({ ...noFigure, bucket: "unknown", cause: "kismet_unclassified" }),
      kismet({ ...noFigure, bucket: "unknown", cause: "akm_unrecognised", akms: [] }),
      kismet({ ...noFigure, bucket: "broken_today", cause: "open" }),
      kismet({ ...noFigure, bucket: "broken_today", cause: "wep" }),
      kismet({ ...noFigure, bucket: "broken_today", cause: "tkip_only" }),
      kismet({ bucket: "quantum_vulnerable", cause: "shor", ...noFigure }),
      kismet({ bucket: "pqc_safe", cause: "allowlisted" }),
    ];
    let checked = 0;
    for (const f of fixtures) {
      const t = pqcText(f);
      if ("absent" in t) throw new Error("absent");
      const words = JSON.stringify([
        t.basis,
        t.evidence,
        t.evidenceTitle,
        t.bits,
        t.nist,
        t.notes,
      ]);
      expect(words).not.toMatch(/airodump|beacon/i);
      checked += 1;
    }
    expect(checked).toBe(fixtures.length);
    expect(fixtures.length).toBeGreaterThan(5);
  });
});
