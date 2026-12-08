/**
 * The cross-language compare copy golden (D-503).
 *
 * The compare section of the report run view renders from the TypeScript builders in
 * `compare.ts`; the exported HTML renders the same sentences from `backend/compare_copy.py`.
 * The compare section's copy has its own golden, not a place in `report-copy-golden.json`,
 * because the D-442 wording guards forbid the status words "new" and "gone" in that file.
 * The sentences are frozen into `src/test/compare-copy-golden.json`: vitest fails here when
 * the TypeScript output differs from it, and `tests/test_compare_copy_golden.py` fails when
 * the Python port differs from it.
 *
 * REGENERATING. The file is written by vitest itself (`toMatchFileSnapshot`), never by hand
 * and never by a Node file-system call (`@types/node` is not a dependency; see
 * `src/vite-env.d.ts`). To regenerate after an intended copy change:
 *   `(cd frontend && ./node_modules/.bin/vitest --run -u src/format/compareGolden.test.ts)`.
 *
 * Inputs are synthetic: no MAC-shaped text, no coordinates, no URL, no capture identifier.
 */

import { describe, expect, it } from "vitest";
import * as compareModule from "./compare.ts";
import {
  ARROW,
  CHANGES_HEADERS,
  EARLIEST,
  NO_SECURITY_CHANGES,
  SECURITY_CHANGES_HEADING,
  UNORDERED_PREFIX,
  UNORDERED_SUFFIX,
  WARNING_GLYPH,
  changedClause,
  changesMore,
  comparabilitySentence,
  directionGlyph,
  directionWord,
  driveCountUnavailable,
  headlineLeadIn,
  nameSeparators,
  notComparableLine,
  radiusLine,
  randomizedLine,
  rowReason,
  securityExplainedLine,
  statusWord,
  stripText,
} from "./compare.ts";

/** Constants the exported file uses; the `constant` group holds exactly these. */
export const EXPORT_CONSTANTS = [
  "EARLIEST",
  "WARNING_GLYPH",
  "ARROW",
  "SECURITY_CHANGES_HEADING",
  "CHANGES_HEADERS",
  "NO_SECURITY_CHANGES",
  "UNORDERED_PREFIX",
  "UNORDERED_SUFFIX",
] as const;

/** Builders the exported file uses; the `compare` group uses only these. */
export const EXPORT_BUILDERS = [
  "radiusLine",
  "headlineLeadIn",
  "statusWord",
  "stripText",
  "changedClause",
  "randomizedLine",
  "comparabilitySentence",
  "nameSeparators",
  "directionWord",
  "directionGlyph",
  "driveCountUnavailable",
  "changesMore",
  "rowReason",
  "notComparableLine",
  "securityExplainedLine",
] as const;

type Group = "meta" | "constant" | "compare";
interface Case {
  group: Group;
  builder: string;
  args: unknown[];
}

const CONSTANTS: Readonly<Record<string, unknown>> = {
  EARLIEST,
  WARNING_GLYPH,
  ARROW,
  SECURITY_CHANGES_HEADING,
  CHANGES_HEADERS,
  NO_SECURITY_CHANGES,
  UNORDERED_PREFIX,
  UNORDERED_SUFFIX,
};

type Fn = (...a: never[]) => unknown;
const BUILDERS: Readonly<Record<string, Fn>> = {
  radiusLine,
  headlineLeadIn,
  statusWord,
  stripText,
  changedClause,
  randomizedLine,
  comparabilitySentence,
  nameSeparators,
  directionWord,
  directionGlyph,
  driveCountUnavailable,
  changesMore,
  rowReason,
  notComparableLine,
  securityExplainedLine,
} as unknown as Record<string, Fn>;

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

const cases = (): Case[] => {
  const out: Case[] = [{ group: "meta", builder: "note", args: [] }];
  const add = (builder: string, ...args: unknown[]) => out.push({ group: "compare", builder, args });

  for (const name of EXPORT_CONSTANTS) out.push({ group: "constant", builder: name, args: [] });

  add("radiusLine", 150, true);
  for (const r of [50, 150, 200, 300, 175]) add("radiusLine", r, false);
  add("radiusLine", 1500, false);

  for (const s of ["persisting", "changed", "gone", "not_re_surveyed", "new", "first_observed", "bogus", "constructor"])
    add("statusWord", s);

  const strip1 = (d: number | undefined) => [
    { status: "persisting", count: 1476 },
    d === undefined ? { status: "changed", count: 141 } : { status: "changed", count: 141, downgrades: d },
    { status: "gone", count: 218 },
    { status: "not_re_surveyed", count: 23 },
  ];
  for (const d of [0, 1, 12, undefined]) add("stripText", strip1(d));
  add("stripText", [
    { status: "new", count: 106 },
    { status: "first_observed", count: 11 },
  ]);
  add("stripText", [{ status: "new", count: 0 }, { status: "first_observed", count: 1234 }]);
  add("stripText", []);

  for (const n of [0, 1, 2, 12, 1234]) add("changedClause", n);

  add("headlineLeadIn", 2087, "non-randomized networks in the baseline");
  add("headlineLeadIn", 211, "non-randomized networks seen only in comparison drives");
  add("headlineLeadIn", 1, "network");

  for (const mode of ["exclude", "include", "only", "bogus"])
    add("randomizedLine", 1521, 3496, "distinct networks across the selected drives", mode);
  add("randomizedLine", 0, 0, "distinct networks", "exclude");

  for (const kind of ["band_differs", "no_track", "no_route", "setup_differs", "bands_from_channels", "bands_not_recorded", "tz_default", "collector_differs", "coverage_radius", "unknown_kind", "constructor"])
    for (const labels of [["Alpha"], ["Alpha", "Bravo"], ["Alpha", "Bravo", "Charlie"]])
      add("comparabilitySentence", kind, labels);

  // D-539: setup_differs renders its detail; every other kind ignores it.
  const DETAILS = [
    "hop interval: 250 ms in the baseline, 200 ms in Alpha",
    "hop interval: 250 ms in the baseline, 200 ms in Alpha, 100 ms in Bravo; collector: wardrive-startup v2.1 in the baseline, wardrive-startup v2.3 in Alpha",
    "",
  ];
  for (const labels of [["Alpha"], ["Alpha", "Bravo"]])
    for (const detail of DETAILS) add("comparabilitySentence", "setup_differs", labels, detail);
  add("comparabilitySentence", "band_differs", ["Alpha"], DETAILS[0]);
  add("comparabilitySentence", "bands_not_recorded", ["Alpha"], DETAILS[0]);
  add("comparabilitySentence", "constructor", ["Alpha"], DETAILS[0]);

  for (const n of [0, 1, 2, 3, 4]) add("nameSeparators", n);

  for (const d of ["downgrade", "upgrade", "same_tier", null, "constructor", "bogus"]) {
    add("directionWord", d);
    add("directionGlyph", d);
  }

  for (const n of [0, 1, 2, 9]) add("driveCountUnavailable", n);
  for (const n of [1, 37, 1234]) add("changesMore", n);

  // D-582: the covered reason has a native arm; every other code ignores the method.
  add("comparabilitySentence", "collector_differs", ["Alpha"], DETAILS[0]);
  for (const code of ["covered", "track_gap", "out_of_radius", "band_not_captured", "no_track", "no_position", "position_uncertain", "band_unknown", "bogus", "constructor"])
    for (const method of [null, "strongest_sighting", "native_peak"])
      add("rowReason", code, 40, "5", method);
  add("rowReason", "covered", 1500, "2.4", "native_peak");
  add("rowReason", "band_not_captured", 150, "", null);

  // Phase 25 (D-625, D-632): the collector-differs fields and the not-comparable line.
  for (const fields of [["mobile", "kismet_type"], ["pmf", "mobile", "kismet_type"], ["kismet_type"], [], ["constructor", "mobile"]])
    for (const labels of [["Alpha"], ["Alpha", "Bravo"]])
      add("comparabilitySentence", "collector_differs", labels, "", fields);
  add("comparabilitySentence", "band_differs", ["Alpha"], "", ["mobile"]);
  add("notComparableLine", [
    { field: "mobile", reason: "airodump", drive: "drive-b", family: "airodump" },
    { field: "pmf", reason: "no_beacon", drive: "drive-c", family: "kismet" },
  ]);
  add("notComparableLine", []);
  add("notComparableLine", [{ field: "pmf", reason: "kismet", drive: "Alpha", family: "kismet" }]);
  for (const reason of ["undecoded", "no_rsn_element", "no_beacon", "beacons_not_parsed", "pre_v3", "bogus"])
    for (const family of ["airodump", "kismet", null])
      add("notComparableLine", [{ field: "pmf", reason, drive: "Alpha", family }]);
  for (const reason of ["no_location", "bad_box", "pre_v3", "bogus", "airodump"])
    add("notComparableLine", [{ field: "mobile", reason, drive: "Alpha", family: "kismet" }]);
  add("notComparableLine", [{ field: "constructor", reason: "airodump", drive: "Alpha", family: "airodump" }]);

  // Phase 27 (D-656, D-661, D-673): the security clause per category, the fallback, the disclosure line.
  for (const reason of ["airodump_no_beacon", "kismet_no_beacon", "kismet_sae_only", "kismet_owe", "kismet_group_cipher_only", "made_up_code"])
    add("notComparableLine", [{ field: "security_class", reason, drive: "Alpha", family: "kismet" }]);
  add("notComparableLine", [
    { field: "mobile", reason: "airodump", drive: "drive-b", family: "airodump" },
    { field: "security_class", reason: "airodump_no_beacon", drive: "drive-b", family: "airodump" },
  ]);
  add("notComparableLine", [{ field: "security_class", reason: "kismet_sae_only", drive: "drive-c" }]);
  for (const n of [0, 1, 2, 21, 1234]) add("securityExplainedLine", n);
  add("comparabilitySentence", "collector_differs", ["drive-c"], null, ["mobile", "kismet_type"]);
  add("comparabilitySentence", "collector_differs", ["drive-c"]);
  return out;
};

const NOTE =
  "Generated by frontend/src/format/compareGolden.test.ts via vitest -u (toMatchFileSnapshot); do not edit by hand.";

function run(c: Case): unknown {
  if (c.group === "meta") return NOTE;
  if (c.group === "constant") {
    if (!Object.hasOwn(CONSTANTS, c.builder)) throw new Error(`unknown constant ${c.builder}`);
    return CONSTANTS[c.builder];
  }
  if (!Object.hasOwn(BUILDERS, c.builder)) throw new Error(`unknown builder ${c.builder}`);
  const result = (BUILDERS[c.builder] as (...a: unknown[]) => unknown)(...clone(c.args));
  return result === undefined ? null : result;
}

export function compute(): { version: number; cases: Record<string, unknown>[] } {
  return {
    version: 1,
    cases: cases().map((c) => ({ group: c.group, builder: c.builder, args: c.args, out: run(c) })),
  };
}

describe("compare copy golden (D-503)", () => {
  it("the TypeScript builders still produce the checked-in golden", async () => {
    await expect(JSON.stringify(compute(), null, 2) + "\n").toMatchFileSnapshot(
      "../test/compare-copy-golden.json",
    );
  });

  it("the constant group is exactly EXPORT_CONSTANTS and every compare case uses an export builder", () => {
    const all = cases();
    const constants = all.filter((c) => c.group === "constant").map((c) => c.builder);
    expect([...constants].sort()).toEqual([...EXPORT_CONSTANTS].sort());
    const used = new Set(all.filter((c) => c.group === "compare").map((c) => c.builder));
    for (const name of used) expect(EXPORT_BUILDERS as readonly string[]).toContain(name);
    for (const name of EXPORT_BUILDERS) expect(used.has(name)).toBe(true);
    const exported = new Set(Object.keys(compareModule));
    for (const name of EXPORT_BUILDERS) expect(exported.has(name)).toBe(true);
    for (const name of EXPORT_CONSTANTS) expect(exported.has(name)).toBe(true);
  });
});
