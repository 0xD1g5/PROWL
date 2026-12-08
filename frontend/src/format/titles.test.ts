import { describe, expect, it } from "vitest";
import { pageTitle, VIEW_LABEL } from "./titles.ts";

describe("format/titles", () => {
  it("pins every view label exactly", () => {
    expect(VIEW_LABEL).toEqual({
      sessions: "Sessions",
      networks: "Networks",
      map: "Route map",
      pqc: "PQC posture",
      query: "Query builder",
      reports: "Saved reports",
      reportRun: "Report",
      reportEditor: "Report editor",
      placeholder: "Pseudo-AP detail",
    });
  });

  it("has non-empty, trimmed labels", () => {
    for (const label of Object.values(VIEW_LABEL)) {
      expect(label.length).toBeGreaterThan(0);
      expect(label).toBe(label.trim());
    }
  });

  it("joins label and product name with U+00B7 and one space either side", () => {
    expect(pageTitle("sessions")).toBe(`Sessions ${String.fromCodePoint(0x00b7)} PROWL`);
    expect(pageTitle("map")).toBe(`Route map ${String.fromCodePoint(0x00b7)} PROWL`);
  });
});
