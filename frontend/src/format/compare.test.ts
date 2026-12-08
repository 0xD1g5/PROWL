import { describe, expect, it } from "vitest";
import * as m from "./compare.ts";

describe("status rank", () => {
  it("STATUS_ORDER and BADGED_STATUSES", () => {
    expect([...m.STATUS_ORDER]).toEqual([
      "gone", "new", "changed", "not_re_surveyed", "first_observed", "persisting",
    ]);
    expect([...m.BADGED_STATUSES]).toEqual(["gone", "new", "changed", "not_re_surveyed", "first_observed"]);
    expect(m.BADGED_STATUSES).not.toContain("persisting");
  });
  it("status words and meanings", () => {
    expect(m.statusWord("not_re_surveyed")).toBe("not re-surveyed");
    expect(m.statusWord("first_observed")).toBe("first observed");
    expect(m.statusWord("gone")).toBe("gone");
    for (const s of m.STATUS_ORDER) expect(m.statusMeaning(s).endsWith(".")).toBe(true);
    expect(m.statusMeaning("gone")).toBe("In the baseline, not seen later where a later track passed.");
    expect(m.statusMeaning("persisting")).toBe("Seen in the baseline and again later.");
  });
  it("an unknown or prototype token never leaks", () => {
    expect(m.statusWord("constructor")).toBe("unclassified");
    expect(m.statusWord("__proto__")).toBe("unclassified");
    expect(m.statusMeaning("toString")).toBe("");
  });
});

describe("drives", () => {
  it("letters", () => {
    expect(m.driveLetter(0)).toBe("B");
    expect(m.driveLetter(1)).toBe("2");
    expect(m.driveLetter(7)).toBe("8");
  });
  it("driveRefs keeps served order and nulls empty labels", () => {
    const refs = m.driveRefs([
      { session_key: "a", label: "Run", role: "baseline" },
      { session_key: "b", label: "", role: "comparison" },
      { session_key: "c", label: null, role: "comparison" },
    ]);
    expect(refs.map((r) => [r.index, r.key, r.label, r.letter, r.role])).toEqual([
      [0, "a", "Run", "B", "baseline"],
      [1, "b", null, "2", "comparison"],
      [2, "c", null, "3", "comparison"],
    ]);
  });
});

describe("per-drive reasons", () => {
  it("the five sentences", () => {
    expect(m.perDriveReason("covered", 150)).toBe("not seen; its GPS track passed within 150 m");
    expect(m.perDriveReason("track_gap", 150)).toBe("not seen; GPS gap here, so not checked");
    expect(m.perDriveReason("out_of_radius", 150)).toBe(
      "not seen; its track didn't pass within 150 m, so not checked",
    );
    expect(m.perDriveReason("band_not_captured", 150, "5")).toBe(
      "not seen; this drive didn't capture 5 GHz, so not checked",
    );
    expect(m.perDriveReason("no_track", 150)).toBe("not seen; no GPS track, so not checked");
  });
  it("absent and unknown codes give the fixed fallback, never the code", () => {
    expect(m.perDriveReason(undefined, 150)).toBe("not seen; this status doesn't depend on this drive");
    for (const code of ["bogus", "constructor", "__proto__", "band_unknown"]) {
      const s = m.perDriveReason(code, 150);
      expect(s).toBe(m.PER_DRIVE_FALLBACK);
      expect(s).not.toContain(code);
    }
  });
});

describe("row reasons", () => {
  const codes = [
    "covered", "track_gap", "out_of_radius", "band_not_captured",
    "no_track", "no_position", "position_uncertain", "band_unknown",
  ];
  it("eight distinct sentences", () => {
    const all = codes.map((c) => m.rowReason(c, 150, "2.4"));
    expect(all.every((s) => typeof s === "string")).toBe(true);
    expect(new Set(all).size).toBe(8);
    expect(m.rowReason("covered", 150)).toBe(
      "Checked: the track of the drive that missed it passed within 150 m.",
    );
    expect(m.rowReason("band_not_captured", 150, "2.4")).toBe("Not checked: a drive didn't capture 2.4 GHz.");
  });
  it("a covered reason tested at a native Kismet position says so (D-582)", () => {
    expect(m.rowReason("covered", 40, "2.4", "native_peak")).toBe(
      "Checked at a native Kismet position: the track of the drive that missed it passed within 40 m.",
    );
    for (const method of [undefined, null, "strongest_sighting", "strongest_interp"])
      expect(m.rowReason("covered", 40, "2.4", method)).toBe(
        "Checked: the track of the drive that missed it passed within 40 m.",
      );
    expect(m.rowReason("track_gap", 40, "2.4", "native_peak")).toBe("Not checked: GPS gap near this position.");
  });
  it("an unknown code yields null", () => {
    expect(m.rowReason("nope", 150)).toBeNull();
    expect(m.rowReason("constructor", 150)).toBeNull();
  });
});

describe("comparability", () => {
  it("names and verbs", () => {
    const one = m.comparabilitySentence("no_track", ["A"]);
    expect(one?.text).toBe(" has no GPS track, so it can't confirm anything gone or new.");
    const two = m.comparabilitySentence("no_track", ["A", "B"]);
    expect(two?.text).toBe(" have no GPS track, so they can't confirm anything gone or new.");
    expect(two?.separators).toEqual([" and "]);
    expect(m.comparabilitySentence("band_differs", ["A", "B", "C"])?.separators).toEqual([", ", " and "]);
    expect(m.comparabilitySentence("setup_differs", ["A"])?.text).toContain("different capture setup");
    expect(m.comparabilitySentence("tz_default", ["A"])?.text.startsWith(": the time zone")).toBe(true);
    expect(m.comparabilitySentence("band_differs", ["A"])?.text).toContain("different bands");
  });
  it("a Kismet drive with no GPS route has its own sentence (NB-02)", () => {
    expect(m.comparabilitySentence("no_route", ["A"])?.text).toBe(
      " has no GPS route, so it can't confirm anything gone or new. Its networks are still placed at Kismet's own GPS fixes.",
    );
    const two = m.comparabilitySentence("no_route", ["A", "B"]);
    expect(two?.text).toBe(
      " have no GPS route, so they can't confirm anything gone or new. Their networks are still placed at Kismet's own GPS fixes.",
    );
    expect(two?.separators).toEqual([" and "]);
    expect(m.comparabilitySentence("no_track", ["A"])?.text).toBe(" has no GPS track, so it can't confirm anything gone or new.");
  });
  it("new kinds and the setup detail (D-534, D-539)", () => {
    expect(m.comparabilitySentence("bands_from_channels", ["A"])?.text).toBe(
      " recorded a channel list instead of a band setting, so its bands were worked out from the channels.",
    );
    expect(m.comparabilitySentence("bands_from_channels", ["A", "B"])?.text).toContain("channel lists");
    expect(m.comparabilitySentence("bands_not_recorded", ["A"])?.text).toBe(
      " didn't record which bands it captured, so a network it missed there can't be called gone or new.",
    );
    expect(m.comparabilitySentence("bands_not_recorded", ["A", "B"])?.text).toContain("they captured");
    const d = "hop interval: 250 ms in the baseline, 200 ms in A";
    expect(m.comparabilitySentence("setup_differs", ["A"], d)?.text).toContain(`(${d}).`);
    const plain = m.comparabilitySentence("setup_differs", ["A"])?.text;
    expect(plain).toBe(" used a different capture setup from the baseline. Some differences may come from the setup, not the area.");
    expect(m.comparabilitySentence("setup_differs", ["A"], "")?.text).toBe(plain);
    expect(m.comparabilitySentence("band_differs", ["A"], "x")?.text).toBe(m.comparabilitySentence("band_differs", ["A"])?.text);
    expect(m.comparabilitySentence("constructor", ["A"], d)).toBeNull();
    expect(m.comparabilitySentence("__proto__", ["A"], d)).toBeNull();
    expect(m.comparabilitySentence("unknown_kind", ["A"], d)).toBeNull();
  });
  it("collector_differs names the served collector-only fields (D-578, D-632)", () => {
    const tail =
      " PMF is compared only where both drives hold a value, and security only by its normalised class. A security difference that one collector's record explains is not compared. Gone and new across collectors can reflect what each collector could hear, not only what changed.";
    const head = " used a different collector from the baseline.";
    const both = `${head} Fields only one collector captures are not compared across them: Mobile flag and Kismet type.${tail}`;
    expect(m.comparabilitySentence("collector_differs", ["drive-c"], undefined, ["mobile", "kismet_type"])?.text).toBe(both);
    const two = m.comparabilitySentence("collector_differs", ["A", "B"], "ignored", ["mobile", "kismet_type"]);
    expect(two?.text).toBe(both);
    expect(two?.separators).toEqual([" and "]);
    expect(m.comparabilitySentence("collector_differs", ["A"], null, ["pmf", "mobile", "kismet_type"])?.text).toBe(
      `${head} Fields only one collector captures are not compared across them: PMF, Mobile flag and Kismet type.${tail}`,
    );
    expect(m.comparabilitySentence("collector_differs", ["A"], null, ["kismet_type"])?.text).toBe(
      `${head} Fields only one collector captures are not compared across them: Kismet type.${tail}`,
    );
    // The builder never invents a field: none served drops the list clause, an unknown token is skipped.
    expect(m.comparabilitySentence("collector_differs", ["A"])?.text).toBe(`${head}${tail}`);
    expect(m.comparabilitySentence("collector_differs", ["A"], null, [])?.text).toBe(`${head}${tail}`);
    expect(m.comparabilitySentence("collector_differs", ["A"], null, ["constructor", "mobile"])?.text).toBe(
      `${head} Fields only one collector captures are not compared across them: Mobile flag.${tail}`,
    );
  });
  it("fields are ignored by every other kind", () => {
    expect(m.comparabilitySentence("band_differs", ["A"], null, ["mobile"])?.text).toBe(
      m.comparabilitySentence("band_differs", ["A"])?.text,
    );
  });
  it("coverage_radius and unknown kinds render nothing", () => {
    expect(m.comparabilitySentence("coverage_radius", ["A"])).toBeNull();
    expect(m.comparabilitySentence("future_kind", ["A"])).toBeNull();
    expect(m.comparabilitySentence("constructor", ["A"])).toBeNull();
    expect(m.comparabilitySentence("__proto__", ["A"])).toBeNull();
  });
  it("radius line default and chosen", () => {
    expect(m.radiusLine(150, true)).toBe(
      "Coverage radius 150 m (default). Gone and new need the other drive's GPS track within 150 m.",
    );
    expect(m.radiusLine(1500, false)).toBe(
      "Coverage radius 1,500 m (default 150 m). Gone and new need the other drive's GPS track within 1,500 m.",
    );
    expect(m.radiusLine(200, false)).toBe(
      "Coverage radius 200 m (default 150 m). Gone and new need the other drive's GPS track within 200 m.",
    );
  });
});

describe("headline and readout", () => {
  it("lead-in and randomized line in three modes", () => {
    expect(m.headlineLeadIn(2087, "non-randomized networks in the baseline")).toBe(
      "Of 2,087 non-randomized networks in the baseline:",
    );
    expect(m.randomizedLine(1521, 3496, "distinct networks", "exclude")).toBe(
      "Randomized: 1,521 of 3,496 distinct networks, counted apart and not shown.",
    );
    expect(m.randomizedLine(1, 2, "x", "include")).toContain("shown with a randomized tag.");
    expect(m.randomizedLine(1, 2, "x", "only")).toContain("Only these are shown.");
    expect(m.randomizedLine(1, 2, "x", "bogus")).toContain("not shown.");
  });
  it("readout rows", () => {
    expect(m.readout(1, 50, 2298, "exclude", null, 1521)).toBe(
      "1–50 of 2,298 networks. 1,521 randomized not shown, counted apart.",
    );
    expect(m.readout(1, 50, 2298, "include", null, 0)).toBe("1–50 of 2,298 networks, randomized included.");
    expect(m.readout(1, 9, 9, "only", null, 0)).toBe("1–9 of 9 randomized networks.");
    expect(m.readout(1, 1, 1, "include", "gone", 0)).toBe("1–1 of 1 gone network, randomized included.");
    expect(m.readout(1, 20, 218, "exclude", "not_re_surveyed", 3)).toBe(
      "1–20 of 218 not re-surveyed networks. 3 randomized not shown, counted apart.",
    );
  });
  it("count button names", () => {
    expect(m.countButtonName("gone", 218, false)).toBe("Show only gone networks, 218");
    expect(m.countButtonName("gone", 218, true)).toBe(
      "Showing only gone networks, 218. Activate to show all",
    );
  });
});

describe("Phase 20 copy", () => {
  const DOT = String.fromCodePoint(0xb7);
  const ELL = String.fromCodePoint(0x2026);
  it("radius builders", () => {
    expect(m.radiusDefaultNote(true)).toBe("(default)");
    expect(m.radiusDefaultNote(false)).toBe("(default 150 m)");
    expect(m.radiusStopName(150, true)).toBe("150 m, default");
    expect(m.radiusStopName(50, false)).toBe("50 m");
    expect(m.customStopLabel(175)).toBe("175 (custom)");
    expect(m.customStopName(175)).toBe("175 m (custom)");
    expect(m.radiusNeed(200)).toBe("Gone and new need the other drive's GPS track within 200 m.");
    expect(m.recomputingAt(200)).toBe("Recomputing at 200 m" + ELL);
    expect(m.recomputingAt(NaN)).toBe("Recomputing" + ELL);
    expect(m.countsUpdatedAt(200)).toBe("Counts updated at 200 m.");
  });
  it("direction words and glyphs come from a map", () => {
    expect(m.directionWord("downgrade")).toBe("Downgrade");
    expect(m.directionWord("upgrade")).toBe("Upgrade");
    expect(m.directionWord("same_tier")).toBe("Same tier");
    expect(m.directionWord(null)).toBe("");
    expect(m.directionWord("constructor")).toBe("");
    expect(m.directionGlyph("downgrade")).toBe(String.fromCodePoint(0x2193));
    expect(m.directionGlyph("upgrade")).toBe(String.fromCodePoint(0x2191));
    expect(m.directionGlyph("same_tier")).toBe(String.fromCodePoint(0x2194));
    expect(m.directionGlyph(null)).toBe("");
    expect(m.directionGlyph("__proto__")).toBe("");
  });
  it("change name and clause", () => {
    expect(m.changeName("WPA2", "Open", "downgrade")).toBe("WPA2 to Open, downgrade");
    expect(m.changeName("Open", "WPA2", "same_tier")).toBe("Open to WPA2, same tier");
    expect(m.changeName("WPA2", "Open", null)).toBe("WPA2 to Open");
    expect(m.changedClause(1)).toBe("(1 downgrade)");
    expect(m.changedClause(0)).toBe("(0 downgrades)");
    expect(m.changedClause(12)).toBe("(12 downgrades)");
  });
  it("count button name with downgrades", () => {
    expect(m.countButtonName("changed", 141, false, 12)).toBe(
      "Show only changed networks, 141, of which 12 are downgrades",
    );
    expect(m.countButtonName("changed", 141, true, 12)).toBe(
      "Showing only changed networks, 141, of which 12 are downgrades. Activate to show all",
    );
    expect(m.countButtonName("changed", 3, false, 1)).toBe(
      "Show only changed networks, 3, of which 1 is a downgrade",
    );
    expect(m.countButtonName("changed", 3, false)).toBe("Show only changed networks, 3");
  });
  it("export lines", () => {
    expect(m.exportScope(412, 150)).toBe("412 rows " + DOT + " radius 150 m");
    expect(m.exportScope(1, 200)).toBe("1 row " + DOT + " radius 200 m");
    expect(m.exportDone(412, "f.csv")).toBe("Exported 412 rows to f.csv.");
    expect(m.exportDone(1, "f.csv")).toBe("Exported 1 row to f.csv.");
    expect(m.EXPORT_FAILED).toBe(
      "Couldn't export this comparison. Check that PROWL is still running, then try again.",
    );
    expect(m.EXPORTING).toBe("Exporting" + ELL);
    expect(m.EXPORT_CSV).toBe("Export CSV");
  });
  it("strip text", () => {
    expect(
      m.stripText([
        { status: "persisting", count: 1476 },
        { status: "changed", count: 141, downgrades: 12 },
        { status: "gone", count: 218 },
      ]),
    ).toBe(`persisting 1,476 ${DOT} changed 141 (12 downgrades) ${DOT} gone 218`);
    expect(m.stripText([])).toBe("");
  });
  it("report section sentences", () => {
    expect(m.driveCountUnavailable(1)).toBe("This section needs 2 to 8 drives; this scope has 1.");
    expect(m.driveCountUnavailable(0)).toBe("This section needs 2 to 8 drives; this scope has 0.");
    expect(m.unorderedSentence("Run")).toBe(
      m.UNORDERED_PREFIX + "Run" + m.UNORDERED_SUFFIX,
    );
    expect(m.unorderedSentence("Run")).toBe(`"Run" has no start time, so the drives can't be put in order.`);
    expect(m.changesMore(37)).toBe(
      "And 37 more. The comparison table filtered to changed lists every one and exports them as CSV.",
    );
    expect([...m.CHANGES_HEADERS]).toEqual(["ESSID", "BSSID", "Change", "Direction"]);
    expect(m.SECURITY_CHANGE_HEADER).toBe("Security change");
    expect(m.RADIUS_CAPTION).toBe("Coverage radius");
    expect(m.RADIUS_UNIT).toBe("m");
    expect(m.RESET_RADIUS).toBe("Reset to default");
    expect(m.USE_DEFAULT_RADIUS).toBe("Use the default radius");
    expect(m.COMPARE_SECTION_HINT).toBe(
      "Compares the drives in the run's scope, with the earliest as the baseline. It needs 2 to 8 drives.",
    );
    expect(m.RADIUS_SAVED_HINT).toBe("Saved with the report. Every run uses this radius.");
    expect(m.OPEN_IN_COMPARISON_TABLE).toBe("Open in comparison table");
    expect(m.SECURITY_CHANGES_HEADING).toBe("Security changes");
    expect(m.NO_SECURITY_CHANGES).toBe("No network changed security between these drives.");
  });
});

describe("legend and rows", () => {
  it("lines", () => {
    expect(m.notDrawnLine(12, 3, 0)).toBe("12 unpositioned · 3 ambiguous · 0 placeholder");
    expect(m.placedElsewhereLine(6)).toBe("6 ambiguous here placed from another drive");
    expect(m.drivesColumnGroup(3)).toBe("Drives (B to 3)");
    expect(m.seenOfCell(2, 3)).toBe("2 of 3");
    expect(m.variesLine(["channel", "security_class"])).toBe("Varies across drives: channel, security");
    expect(m.variesLine([])).toBeNull();
    expect(m.variesLine(["constructor"])).toBeNull();
  });
  it("heading and refusal copy", () => {
    expect(m.headingFor(3)).toBe("Comparing 3 drives");
    expect(m.stillHere(3)).toBe("3 of the drives in this link are still here.");
    expect(m.compareRemaining(2)).toBe("Compare the remaining 2");
    expect(m.notFoundBody(m.ordinal(1))).toBe(
      "The second drive in this link isn't in this database. The link may come from another PROWL database.",
    );
    expect(m.ordinal(9)).toBe("10th");
  });
});

describe("fragments equal the plain builders", () => {
  it("pairs", () => {
    const label = "L";
    expect(`${m.DELETED_INCLUDES_PREFIX}${label}${m.DELETED_INCLUDES_MIDDLE}D${m.DELETED_INCLUDES_SUFFIX}`).toBe(
      m.deletedIncludes(label, "D"),
    );
    expect(`${m.HIGHLIGHT_PREFIX}${label}${m.HIGHLIGHT_SUFFIX}`).toBe(m.highlighting(label));
    expect(m.deletedIncludes("Run", "5 Oct")).toBe('This comparison includes "Run", deleted 5 Oct.');
    expect(m.highlighting("Run")).toBe("Highlighting Run's track.");
  });
});

function stringsOf(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) for (const v of value) stringsOf(v, out);
  else if (value !== null && typeof value === "object") for (const v of Object.values(value)) stringsOf(v, out);
  return out;
}

const BANNED = new RegExp(
  ["Oo" + "ps", "Uh " + "oh", "Something went " + "wrong", "—", "\\bD-\\d+", "\\(s\\)", "[‘’“”]"].join("|"),
  "i",
);
const BANNED_WORDS = /\b(safe|secure|weak|strong)\b/i;

describe("not comparable line (D-625)", () => {
  it("reproduces the UI-SPEC example", () => {
    expect(
      m.notComparableLine([
        { field: "mobile", reason: "airodump", drive: "drive-b", family: "airodump" },
        { field: "pmf", reason: "no_beacon", drive: "drive-c", family: "kismet" },
      ]),
    ).toBe(
      "Not comparable: Mobile flag not captured by airodump on drive-b; PMF unknown on drive-c (no advertised SSID record).",
    );
  });
  it("an empty list is null; a Kismet n/a words Kismet", () => {
    expect(m.notComparableLine([])).toBeNull();
    expect(m.notComparableLine([{ field: "pmf", reason: "kismet", drive: "d", family: "kismet" }])).toBe(
      "Not comparable: PMF not captured by Kismet on d.",
    );
  });
  it("mobile causes, a missing collector and an unknown field", () => {
    expect(m.notComparableLine([{ field: "mobile", reason: "no_location", drive: "d", family: "kismet" }])).toBe(
      "Not comparable: Mobile flag unknown on d (no location recorded).",
    );
    expect(m.notComparableLine([{ field: "pmf", reason: "no_beacon", drive: "d" }])).toBe(
      "Not comparable: PMF unknown on d (no beacon parsed).",
    );
    expect(m.notComparableLine([{ field: "pmf", reason: "bogus", drive: "d", family: "kismet" }])).toBe(
      "Not comparable: PMF unknown on d (evidence missing).",
    );
    expect(m.notComparableLine([{ field: "constructor", reason: "airodump", drive: "d" }])).toBeNull();
  });
  it("parts put the drive between lead and tail and rebuild the plain line", () => {
    const items = [
      { field: "mobile", reason: "airodump", drive: "A", family: "airodump" as const },
      { field: "pmf", reason: "no_beacon", drive: "B", family: "kismet" as const },
    ];
    const parts = m.notComparableParts(items);
    expect(parts).toEqual([
      { lead: "Mobile flag not captured by airodump on ", index: 0, tail: "" },
      { lead: "PMF unknown on ", index: 1, tail: " (no advertised SSID record)" },
    ]);
    expect(`${m.NOT_COMPARABLE_PREFIX}${parts.map((p) => `${p.lead}${items[p.index]?.drive}${p.tail}`).join("; ")}.`).toBe(
      m.notComparableLine(items),
    );
  });
  it("FIELD_WORDS name the new fields in the varies line", () => {
    expect(m.variesLine(["pmf", "mobile"])).toBe("Varies across drives: PMF, Mobile flag");
    expect(m.variesLine(["kismet_type"])).toBe("Varies across drives: Kismet type");
  });
});

describe("banned-phrase census", () => {
  it("no exported or built string breaks the copy rules", () => {
    const exported = stringsOf(Object.values(m).filter((v) => typeof v !== "function"));
    const built: string[] = [];
    for (const mode of ["exclude", "include", "only"]) {
      built.push(m.randomizedLine(3, 9, "networks", mode), m.readout(1, 2, 3, mode, null, 1), m.readout(1, 1, 1, mode, "new", 0));
    }
    for (const s of m.STATUS_ORDER) {
      built.push(m.statusWord(s), m.statusMeaning(s), m.countButtonName(s, 4, true), m.countButtonName(s, 1, false), m.emptyStatusHeading(s), m.statusAnnounce(s, 2));
    }
    built.push(m.statusAnnounce(null, 0));
    for (const { lead, tail } of m.SECURITY_NOT_COMPARED_CLAUSES.values()) built.push(`${lead}x${tail}`);
    built.push(m.SECURITY_NOT_COMPARED_FALLBACK_LEAD, m.securityExplainedLine(1) ?? "", m.securityExplainedLine(21) ?? "");
    for (const c of ["covered", "track_gap", "out_of_radius", "band_not_captured", "no_track", "no_position", "position_uncertain", "band_unknown"]) {
      built.push(m.perDriveReason(c, 150, "5"), m.rowReason(c, 150, "5") ?? "", m.rowReason(c, 150) ?? "", m.rowReason(c, 150, "5", "native_peak") ?? "");
    }
    built.push(m.perDriveReason(undefined, 150));
    for (const k of ["band_differs", "no_track", "no_route", "setup_differs", "bands_from_channels", "bands_not_recorded", "tz_default", "collector_differs"]) {
      for (const n of [1, 2, 3]) {
        const p = m.comparabilitySentence(k, Array.from({ length: n }, () => "x"), null, ["pmf", "mobile", "kismet_type"]);
        if (p) built.push(p.text, ...p.separators);
      }
    }
    built.push(
      m.radiusLine(150, true), m.radiusLine(150, false), m.headlineLeadIn(1, "x"), m.headingFor(1), m.headingFor(3),
      m.titleFor(3, "table"), m.titleFor(3, "map"), m.openNetworksName("x"), m.openMapName("x"),
      m.seenOfCell(1, 2), m.seenInName("x"), m.notSeenInName("x"), m.openInDriveName("b", "x"),
      m.notDrawnLine(1, 2, 3), m.placedElsewhereLine(1), m.clusterChangesText(3), m.clusterChangesName(3),
      m.highlighting("x"), m.deletedIncludes("x", "d"), m.stillHere(1), m.stillHere(4), m.compareRemaining(2),
      m.notFoundBody(m.ordinal(0)), m.drivesColumnGroup(4), m.variesLine(["essid", "band"]) ?? "",
      m.seenChannel("6"), m.seenPower("-60"),
      m.radiusDefaultNote(true), m.radiusDefaultNote(false), m.radiusStopName(150, true), m.radiusStopName(50, false),
      m.customStopLabel(175), m.customStopName(175), m.radiusNeed(200), m.recomputingAt(200), m.recomputingAt(NaN),
      m.countsUpdatedAt(200), m.radiusLine(200, false), m.directionWord("downgrade"), m.directionWord("upgrade"),
      m.directionWord("same_tier"), m.changeName("WPA2", "Open", "downgrade"), m.changedClause(0), m.changedClause(1),
      m.countButtonName("changed", 3, true, 1), m.countButtonName("changed", 3, false, 2),
      m.exportScope(1, 150), m.exportScope(412, 150), m.exportDone(1, "f.csv"), m.exportDone(2, "f.csv"),
      m.stripText([{ status: "changed", count: 2, downgrades: 1 }, { status: "gone", count: 1 }]),
      m.driveCountUnavailable(1), m.unorderedSentence("x"), m.changesMore(37),
      m.notComparableLine([
        { field: "mobile", reason: "airodump", drive: "x", family: "airodump" },
        { field: "pmf", reason: "kismet", drive: "x", family: "kismet" },
        { field: "pmf", reason: "no_beacon", drive: "x", family: "kismet" },
        { field: "mobile", reason: "bad_box", drive: "x", family: "kismet" },
      ]) ?? "",
      m.OBSERVED_FROM_PREFIX,
    );
    expect(exported.length).toBeGreaterThan(60);
    const bad: string[] = [];
    for (const t of [...exported, ...built]) {
      if (t.includes("!")) bad.push(`exclamation: ${t}`);
      if (BANNED.test(t)) bad.push(`phrase: ${t}`);
      if (BANNED_WORDS.test(t)) bad.push(`word: ${t}`);
    }
    expect(bad).toEqual([]);
  });
});

describe("explained security copy", () => {
  it("the clause map has exactly the five reviewed codes", () => {
    expect([...m.SECURITY_NOT_COMPARED_CLAUSES.keys()].sort()).toEqual(
      ["airodump_no_beacon", "kismet_group_cipher_only", "kismet_no_beacon", "kismet_owe", "kismet_sae_only"],
    );
  });
  it("the security clause follows the Mobile clause and the fallback never blanks", () => {
    expect(
      m.notComparableLine([
        { field: "mobile", reason: "airodump", drive: "drive-b" },
        { field: "security_class", reason: "airodump_no_beacon", drive: "drive-b" },
      ]),
    ).toBe(
      "Not comparable: Mobile flag not captured by airodump on drive-b; Security, because airodump heard no beacon from this network on drive-b, so it recorded no cipher or authentication.",
    );
    expect(m.notComparableLine([{ field: "security_class", reason: "made_up_code", drive: "d" }])).toBe(
      "Not comparable: Security, explained by the collector on d.",
    );
  });
  it("the disclosure line", () => {
    expect(m.securityExplainedLine(0)).toBeNull();
    expect(m.securityExplainedLine(1)).toBe("1 security difference explained by the collector, not compared.");
    expect(m.securityExplainedLine(1234)).toBe("1,234 security differences explained by the collector, not compared.");
  });
});

describe("changedClauseParts", () => {
  it("is the single source for changedClause", () => {
    expect(m.changedClauseParts(12)).toEqual({ figure: "12", tail: "downgrades" });
    expect(m.changedClauseParts(1).tail).toBe("downgrade");
    expect(m.changedClause(12)).toBe("(12 downgrades)");
  });
});
