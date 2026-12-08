/** Synthetic disclosure objects shared by the copy, golden and component tests (PAR-05). */

import type { QueryDisclosure, QueryDisclosureSegment } from "../api/types.ts";

export function seg(
  field: QueryDisclosureSegment["field"],
  scope: QueryDisclosureSegment["scope"],
  collector: QueryDisclosureSegment["collector"],
  reason: string,
  sessions: number,
  rows: number | null = null,
): QueryDisclosureSegment {
  return { field, scope, collector, reason, sessions, rows };
}

/** Mixed database, "pmf is required" (measured on ref-drive unparsed + drive-c). */
export const MIXED_PMF: QueryDisclosure = {
  fields: ["pmf"],
  segments: [
    seg("pmf", "session", "airodump", "beacons_not_parsed", 1),
    seg("pmf", "row", "kismet", "no_beacon", 1, 263),
    seg("pmf", "row", "kismet", "no_rsn_element", 1, 251),
  ],
};

/** The UI-SPEC 5b example. */
export const SPEC_EXAMPLE: QueryDisclosure = {
  fields: ["mobile", "pmf"],
  segments: [
    seg("mobile", "session", "airodump", "airodump", 3),
    seg("pmf", "session", "kismet", "pre_v3", 1),
    seg("pmf", "row", "airodump", "no_beacon", 1, 467),
  ],
};

export const NO_TYPE: QueryDisclosure = {
  fields: ["kismet_type"],
  segments: [seg("kismet_type", "row", "kismet", "no_type", 1, 1)],
};

export const PLURALS: QueryDisclosure = {
  fields: ["mobile", "kismet_type", "pmf"],
  segments: [
    seg("mobile", "row", "kismet", "no_location", 3, 412),
    seg("mobile", "row", "kismet", "bad_box", 1, 1),
    seg("kismet_type", "session", "airodump", "airodump", 1),
    seg("pmf", "session", "airodump", "beacons_not_parsed", 3),
    seg("pmf", "row", "airodump", "undecoded", 2, 9),
    seg("pmf", "row", "airodump", "no_rsn_element", 1, 1),
  ],
};

export const NOTHING_ONE: QueryDisclosure = { fields: ["pmf"], segments: [] };
export const NOTHING_TWO: QueryDisclosure = { fields: ["pmf", "mobile"], segments: [] };
export const NOTHING_THREE: QueryDisclosure = {
  fields: ["pmf", "mobile", "kismet_type"],
  segments: [],
};
