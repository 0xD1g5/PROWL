import { describe, expect, it } from "vitest";
import * as queryModule from "./query.ts";
import { PMF_LABEL } from "./posture.ts";
import {
  EDITED_NOTICE,
  FIELD_LABEL,
  OP_LABEL,
  QUERY_NAV_LABEL,
  fieldLabel,
  opLabel,
  readout,
  stateValueLabel,
  valueLabel,
} from "./query.ts";

import { disclosureLine, disclosureTokens } from "./query.ts";
import {
  MIXED_PMF,
  NOTHING_ONE,
  NOTHING_THREE,
  NOTHING_TWO,
  NO_TYPE,
  PLURALS,
  SPEC_EXAMPLE,
} from "../test/disclosure.ts";

const PROTO_KEYS = ["__proto__", "constructor", "toString", "hasOwnProperty", "valueOf"];

describe("labels", () => {
  it("maps the twenty field keys to the section 6 labels", () => {
    expect(FIELD_LABEL.size).toBe(20);
    expect(fieldLabel("pmf")).toBe("PMF");
    expect(fieldLabel("mobile")).toBe("Mobile");
    expect(fieldLabel("collector")).toBe("Collector");
    expect(fieldLabel("kismet_type")).toBe("Kismet type");
    expect(fieldLabel("ssid")).toBe("SSID");
    expect(fieldLabel("tier")).toBe("Position tier");
    expect(fieldLabel("hidden")).toBe("Hidden SSID");
    expect(fieldLabel("self")).toBe("Own AP (self)");
    expect(fieldLabel("randomized")).toBe("Randomized MAC");
    expect(fieldLabel("first_seen")).toBe("First seen");
  });

  it("maps every operator key to the section 7 label", () => {
    expect(OP_LABEL.size).toBe(19);
    expect(opLabel("ne")).toBe("≠ does not equal");
    expect(opLabel("le")).toBe("≤ at most");
    expect(opLabel("ge")).toBe("≥ at least");
    expect(opLabel("any_of")).toBe("is any of");
    expect(opLabel("no_reading")).toBe("has no reading");
    expect(opLabel("starts_with")).toBe("starts with");
  });

  it.each(PROTO_KEYS)("returns the raw key for %s", (key) => {
    expect(fieldLabel(key)).toBe(key);
    expect(opLabel(key)).toBe(key);
    expect(valueLabel("band", key)).toBe(key);
    expect(valueLabel("security", key)).toBe(key);
    expect(valueLabel("pqc", key)).toBe(key);
    expect(valueLabel("tier", key)).toBe(key);
    expect(valueLabel("state", key)).toBe(key);
    expect(valueLabel("collector", key)).toBe(key);
    expect(valueLabel("pmf", key)).toBe(key);
    expect(valueLabel(key, key)).toBe(key);
    expect(stateValueLabel(key, {})).toBe(key);
  });

  it("labels tier and geo-kind values", () => {
    expect(valueLabel("collector", "airodump")).toBe("airodump");
    expect(valueLabel("collector", "kismet")).toBe("Kismet");
    expect(valueLabel("kismet_type", "Wi-Fi Ad-Hoc")).toBe("Wi-Fi Ad-Hoc");
    // D-611: PMF option labels are the posture card's, never re-declared.
    for (const k of ["required", "capable", "absent", "malformed"]) {
      expect(valueLabel("pmf", k)).toBe(PMF_LABEL[k]);
    }
    expect(valueLabel("pmf", "capable")).toBe("Capable, not required");
    expect(valueLabel("tier", "not_located")).toBe("not located");
    expect(valueLabel("tier", "measured")).toBe("measured");
    expect(valueLabel("state", "unknown")).toBe("no position");
    expect(valueLabel("state", "outside_us")).toBe("outside US");
    expect(valueLabel("state", "uncertain")).toBe("uncertain");
    expect(valueLabel("band", "5")).toBe("5 GHz");
    expect(valueLabel("security", "wep")).toBe("WEP");
    expect(valueLabel("pqc", "pqc_safe")).toBe("PQC-safe");
  });

  it("joins a served state code with its name", () => {
    expect(stateValueLabel("KS", { KS: "Kansas" })).toBe("KS · Kansas");
    expect(stateValueLabel("KS", {})).toBe("KS");
    expect(stateValueLabel("unknown", { unknown: "x" })).toBe("no position");
  });
});

describe("copy", () => {
  it("names the nav link", () => {
    expect(QUERY_NAV_LABEL).toBe("Query");
  });

  it("builds the readout with the singular form", () => {
    expect(readout(280, 3706)).toBe("280 networks match, of 3,706 in all sessions");
    expect(readout(1, 3706)).toBe("1 network matches, of 3,706 in all sessions");
    expect(readout(0, 3706)).toBe("0 networks match, of 3,706 in all sessions");
  });

  it("keeps the edited notice verbatim", () => {
    expect(EDITED_NOTICE).toBe(
      "Edited since the last run. Results, Save query and Export CSV use the last run until you select Run query.",
    );
  });

  it("builds the figure-bearing sentences through count()", () => {
    expect(queryModule.exportDone(1234, "query-2026-10-03.csv")).toBe(
      "Exported 1,234 networks to query-2026-10-03.csv.",
    );
    expect(queryModule.savedQueriesLabel(0)).toBe("Saved queries");
    expect(queryModule.savedQueriesLabel(3)).toBe("Saved queries · 3");
    expect(queryModule.groupLimitReason(8)).toBe("A query holds at most 8 groups.");
    expect(queryModule.conditionLimitReason(32)).toBe("A query holds at most 32 conditions.");
    expect(queryModule.pastEndHeading(76)).toBe("Page 76 is past the end of this result");
    expect(queryModule.caption(280, 3706, 1, 50)).toBe(
      "Query results. 280 networks match, of 3,706 in all sessions. Showing rows 1 to 50.",
    );
    expect(queryModule.timeHint("America/New_York", "-04:00")).toBe(
      "Times are in your browser's time zone, America/New_York (UTC-04:00).",
    );
  });

  it("puts untrusted names inside fixed straight quotes, literally", () => {
    const evil = "<b>x</b>";
    expect(queryModule.savedAs(evil)).toBe('Saved as "<b>x</b>".');
    expect(queryModule.replaceLabel(evil)).toBe('Replace "<b>x</b>"');
    expect(queryModule.deleteConfirm(evil)).toBe('Delete "<b>x</b>"? This cannot be undone.');
    expect(queryModule.renameName(evil)).toBe('Rename saved query "<b>x</b>"');
  });
});

describe("disclosureLine (PAR-05, D-624, UI-SPEC 5b)", () => {
  it("words the measured mixed-database case", () => {
    expect(disclosureLine(MIXED_PMF)).toBe(
      "Never matched, because the condition could not be tested: 1 airodump session: PMF unknown (beacons not parsed); 263 access points in 1 session: PMF unknown (no advertised SSID record); 251 access points in 1 session: PMF unknown (no RSN in Kismet's record).",
    );
  });

  it("words the UI-SPEC example exactly", () => {
    expect(disclosureLine(SPEC_EXAMPLE)).toBe(
      "Never matched, because the condition could not be tested: 3 airodump sessions: Mobile flag not captured; 1 Kismet session: PMF unknown (ingested before PROWL read it); 467 access points in 1 session: PMF unknown (no beacon parsed).",
    );
  });

  it("words a Kismet AP with no stored type", () => {
    expect(disclosureLine(NO_TYPE)).toContain(
      "1 access point in 1 session: Kismet type unknown (no type recorded)",
    );
  });

  it("uses explicit plurals", () => {
    const line = disclosureLine(PLURALS);
    expect(line).toContain("412 access points in 3 sessions: Mobile flag unknown (no location recorded)");
    expect(line).toContain("1 access point in 1 session: Mobile flag unknown (location box failed a check)");
    expect(line).toContain("1 airodump session: Kismet type not captured");
    expect(line).toContain("3 airodump sessions: PMF unknown (beacons not parsed)");
    expect(line).toContain("9 access points in 2 sessions: PMF unknown (bits not decoded)");
    expect(line).toContain("1 access point in 1 session: PMF unknown (no RSN element)");
  });

  it("says every session could test when nothing is unevaluable", () => {
    expect(disclosureLine(NOTHING_ONE)).toBe("Every session in scope could test PMF.");
    expect(disclosureLine(NOTHING_TWO)).toBe("Every session in scope could test PMF and Mobile flag.");
    expect(disclosureLine(NOTHING_THREE)).toBe(
      "Every session in scope could test PMF, Mobile flag and Kismet type.",
    );
  });

  it("the tokens join to the line and mark exactly the figures", () => {
    const tokens = disclosureTokens(MIXED_PMF);
    expect(tokens.map((t) => t.text).join("")).toBe(disclosureLine(MIXED_PMF));
    expect(tokens.filter((t) => t.figure).map((t) => t.text)).toEqual(["1", "263", "1", "251", "1"]);
  });

  it("passes the copy rules and echoes no capture value", () => {
    const texts = [MIXED_PMF, SPEC_EXAMPLE, NO_TYPE, PLURALS, NOTHING_ONE, NOTHING_TWO, NOTHING_THREE].map(
      disclosureLine,
    );
    expect(violations(texts)).toEqual([]);
    for (const t of texts) expect(t).not.toMatch(/([0-9A-F]{2}:){2}/i);
  });
});

// --- The banned-phrase census (UI-SPEC § Copywriting Contract) ---

/** Every string reachable from a value, recursively (Maps by value). */
function stringsOf(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (value instanceof Map) for (const v of value.values()) stringsOf(v, out);
  else if (Array.isArray(value)) for (const v of value) stringsOf(v, out);
  else if (value !== null && typeof value === "object") {
    for (const v of Object.values(value)) stringsOf(v, out);
  }
  return out;
}

// Built from fragments: Refusal.test.tsx greps frontend/src for the stock apology literals.
const BANNED_PHRASES = new RegExp(["Oo" + "ps", "Uh " + "oh", "Something went " + "wrong", "\u2014", "\\bD-\\d+"].join("|"), "i");
const BANNED_WORDS = /\b(safe|secure|weak|strong)\b/i;

function violations(texts: string[]): string[] {
  const bad: string[] = [];
  for (const t of texts) {
    if (t.includes("!")) bad.push(`exclamation: ${t}`);
    if (BANNED_PHRASES.test(t)) bad.push(`phrase: ${t}`);
    // `PQC-safe` is a fixed vocabulary label.
    if (BANNED_WORDS.test(t.replace(/PQC-safe/g, ""))) bad.push(`word: ${t}`);
  }
  return bad;
}

/** Each builder called with representative arguments, including an HTML-shaped name. */
function builtStrings(): string[] {
  const m = queryModule;
  const html = '<img src=x onerror=alert(1)>';
  return [
    m.savedQueriesLabel(0),
    m.savedQueriesLabel(3),
    m.groupLegend(2),
    m.groupSwitchLabel(2),
    m.conditionLabel(2, 1),
    m.removeConditionName(2, 1),
    m.timeHint("America/New_York", "-04:00"),
    m.nonexistentTime("2025-03-09 02:30", "America/New_York"),
    m.sessionNotFoundTitle(html),
    m.groupLimitReason(8),
    m.conditionLimitReason(32),
    m.exportDone(280, "query-2026-10-03.csv"),
    m.exportDone(1, html),
    m.readout(280, 3706),
    m.disclosureLine(MIXED_PMF),
    m.disclosureLine(PLURALS),
    m.disclosureLine(NOTHING_TWO),
    m.DISCLOSURE_LEAD,
    m.readout(1, 3706),
    m.caption(280, 3706, 1, 50),
    m.noMatchBody(3706),
    m.pastEndHeading(76),
    m.pastEndBody(280, 6, 50),
    m.savedAs(html),
    m.replaceLabel(html),
    m.updatedLabel("Sat 3 Oct 2026, 9:12 AM"),
    m.renameName(html),
    m.deleteName(html),
    m.deleteConfirm(html),
    m.deleted(html),
    m.stateValueLabel("KS", { KS: "Kansas" }),
    ...["required", "capable", "absent", "malformed"].map((k) => m.valueLabel("pmf", k)),
    ...["band", "security", "pqc", "tier", "state"].flatMap((f) =>
      ["2.4", "5", "wep", "open", "unknown", "pqc_safe", "not_located", "outside_us"].map((k) =>
        m.valueLabel(f, k),
      ),
    ),
  ];
}

describe("banned-phrase census", () => {
  it("no exported string, label map or built string breaks the copy rules", () => {
    const exported = stringsOf(
      Object.values(queryModule).filter((v) => typeof v === "string" || typeof v === "object"),
    );
    // The built strings are checked apart from the HTML-shaped fixture, which is untrusted
    // input and not copy.
    expect(exported.length).toBeGreaterThan(80);
    const copy = builtStrings().filter((s) => !s.includes("onerror"));
    expect(violations([...exported, ...copy])).toEqual([]);
  });

  it("the census flags what it should", () => {
    expect(violations(["Oo" + "ps", "Saved!", "a \u2014 b", "see D-260", "weak", "secure", "ok"])).toHaveLength(6);
    expect(violations(["PQC-safe", "a stronger reading"])).toEqual([]);
  });
});
