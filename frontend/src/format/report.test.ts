import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { render } from "@testing-library/react";
import * as reportModule from "./report.ts";
import { escapeCapture } from "./captureText.ts";
import { remainderTitle } from "./collector.ts";
import { IntegrityBadge } from "../components/IntegrityBadge.tsx";
import { brokenCard } from "./posture.ts";
import {
  cardHappy,
  cardKismet,
  cardMismatch,
  cardNoManifest,
  cardNoMeta,
  cardNoTrack,
  cardNotListed,
  postureRef,
} from "../test/fixtures.ts";
import type { ReportDelta, SessionCard } from "../api/types.ts";
import {
  AMBIGUOUS_SENTENCE,
  BROKEN_CAUSE_LABELS,
  EMPTY_SCOPE_CHANGE,
  EMPTY_SCOPE_CHANGE_TITLE,
  EMPTY_SCOPE_DELTA,
  EXPORT_NOTE,
  MULTI_SESSION_DELTA_NOTE,
  NOT_A_COUNT_TITLE,
  NA_CHANGE_TITLE,
  NO_ROUTE_REASON,
  REDACTION_LINE,
  SECTION_NOT_COMPUTED,
  SNAPSHOT_STATEMENT,
  UNKNOWN_CHANGE_TITLE,
  computedLine,
  deleteConfirm,
  deltaRows,
  deltaSpoken,
  exportDone,
  formatDelta,
  integrityText,
  movedStatus,
  parseStateNote,
  runSettled,
  savedStatus,
  sectionCount,
  sectionLimitReason,
  summaryRows,
  textCounter,
} from "./report.ts";
import {
  MULTI_SESSION_NOTE,
  REPORTS_NAV_LABEL,
  asOfLine,
  asOfText,
  capLine,
  decodeScope,
  encodeScope,
  ofText,
  queryArmText,
  queryReadout,
  scopeDescription,
  sectionHeading,
  sortSentence,
  undatableDisclosure,
} from "./report.ts";
import type { ReportAsOf, ReportScopeOut, ReportSide } from "../api/types.ts";

const A: ReportAsOf = { session_key: "ka", name: "Drive A", local_start: "2021-04-17T09:30:00" };
const B: ReportAsOf = { session_key: "kb", name: "Drive B", local_start: "2026-09-30T08:45:17" };
const HTML = "<img src=x>";

const side = (over: Partial<ReportSide>): ReportSide => ({
  status: "ok",
  as_of: [A],
  outside_scope: false,
  refusal: null,
  query: null,
  posture: null,
  summary: null,
  cross_session: null,
  ...over,
});

const scopeOut = (over: Partial<ReportScopeOut>): ReportScopeOut => ({
  kind: "sessions",
  from: null,
  to: null,
  sessions: [A],
  undatable: [],
  ...over,
});

describe("as-of", () => {
  it("names the session and its local date, or the name alone", () => {
    expect(asOfText(A)).toBe("Drive A · Sat 17 Apr 2021, 9:30 AM");
    expect(asOfText({ ...A, local_start: null })).toBe("Drive A");
    expect(asOfText({ ...A, local_start: "garbage" })).toBe("Drive A");
  });

  it("asOfLine names one session or k sessions", () => {
    expect(asOfLine([A])).toBe("As of Drive A · Sat 17 Apr 2021, 9:30 AM");
    expect(asOfLine([A, B])).toBe(
      "As of 2 sessions: Drive A · Sat 17 Apr 2021, 9:30 AM; Drive B · Wed 30 Sep 2026, 8:45 AM",
    );
    expect(asOfLine([])).toBeNull();
  });

  it("ofText is `N of D`", () => {
    expect(ofText(280, 3706)).toBe("280 of 3,706");
  });
});

describe("scope description", () => {
  it("one session, several, and no sessions", () => {
    expect(scopeDescription(scopeOut({}))).toBe("Drive A · Sat 17 Apr 2021, 9:30 AM");
    expect(scopeDescription(scopeOut({ sessions: [A, B] }))).toBe(
      "2 sessions: Drive A · Sat 17 Apr 2021, 9:30 AM; Drive B · Wed 30 Sep 2026, 8:45 AM",
    );
    expect(scopeDescription(scopeOut({ sessions: [] }))).toBe("No sessions");
  });

  it("a date range names its dates and its session count", () => {
    const dates = { kind: "dates" as const, from: "2026-09-12", to: "2026-09-30" };
    expect(scopeDescription(scopeOut({ ...dates, sessions: [A, B] }))).toBe(
      "Sessions starting 2026-09-12 to 2026-09-30 (2 sessions)",
    );
    expect(scopeDescription(scopeOut({ ...dates, sessions: [A] }))).toBe(
      "Sessions starting 2026-09-12 to 2026-09-30 (1 session)",
    );
    expect(scopeDescription(scopeOut({ ...dates, sessions: [] }))).toBe(
      "Sessions starting 2026-09-12 to 2026-09-30 (no sessions)",
    );
  });

  it("discloses sessions a date range cannot place", () => {
    const u = (name: string): ReportAsOf => ({ session_key: name, name, local_start: null });
    expect(undatableDisclosure([])).toBeNull();
    expect(undatableDisclosure([u("uat-no-meta")])).toBe(
      "1 session has no recorded start date and cannot be placed in a date range: uat-no-meta.",
    );
    expect(undatableDisclosure([u("a"), u("b")])).toBe(
      "2 sessions have no recorded start date and cannot be placed in a date range: a, b.",
    );
  });
});

describe("query readout and arms", () => {
  it("states N of D with the denominator named", () => {
    expect(queryReadout(280, 3706, [A])).toBe("280 of 3,706 networks in Drive A match this query");
    expect(queryReadout(1, 3706, [A])).toBe("1 of 3,706 networks in Drive A matches this query");
    expect(queryReadout(557, 7403, [A, B])).toBe(
      "557 of 7,403 network observations across 2 sessions match this query",
    );
    expect(MULTI_SESSION_NOTE).toBe(
      "A network seen in more than one session is counted once for each session.",
    );
  });

  it("returns null for ok and refused", () => {
    expect(queryArmText(side({ status: "ok" }), "WEP")).toBeNull();
    expect(queryArmText(side({ status: "refused" }), "WEP")).toBeNull();
  });

  it("no sessions in scope, with and without the outside-scope variant", () => {
    expect(queryArmText(side({ status: "no_sessions", as_of: [] }), "WEP and open")).toBe(
      "No sessions in scope for this section.",
    );
    expect(
      queryArmText(side({ status: "no_sessions", as_of: [], outside_scope: true }), "WEP and open"),
    ).toBe(
      'No sessions in scope for this section. The saved query "WEP and open" names only sessions outside this run\'s scope.',
    );
  });

  it("an empty scope is never `0 of 0`", () => {
    expect(queryArmText(side({ status: "empty_scope", as_of: [B] }), "WEP")).toBe(
      "There are no networks in Drive B.",
    );
    expect(queryArmText(side({ status: "empty_scope", as_of: [A, B] }), "WEP")).toBe(
      "There are no networks in these 2 sessions.",
    );
  });

  it("no match names the saved query and the denominator", () => {
    const query = { rows: [], total: 0, scope_total: 3700, capped: false, disclosure: null };
    expect(queryArmText(side({ status: "no_match", as_of: [B], query }), "WEP")).toBe(
      'No networks in Drive B match "WEP" (0 of 3,700).',
    );
    const q2 = { ...query, scope_total: 7403 };
    expect(queryArmText(side({ status: "no_match", as_of: [A, B], query: q2 }), "WEP")).toBe(
      'No network observations across 2 sessions match "WEP" (0 of 7,403).',
    );
  });

  it("the cap line", () => {
    expect(capLine(7403)).toBe("Showing 5,000 of 7,403; export the query as CSV for all rows.");
  });
});

describe("headings and sort sentence", () => {
  it("section headings", () => {
    const saved = { id: 1, name: "WEP and open", canonical: "", hide: [], sort: "best_power", dir: "desc" as const };
    expect(sectionHeading({ type: "query", heading: null, saved_query: saved })).toBe("WEP and open");
    expect(sectionHeading({ type: "query", heading: "Mine", saved_query: saved })).toBe("Mine");
    expect(sectionHeading({ type: "query", heading: null, saved_query: null })).toBe("Saved query not found");
    expect(sectionHeading({ type: "pqc", heading: null, saved_query: null })).toBe("PQC posture");
    expect(sectionHeading({ type: "summary", heading: null, saved_query: null })).toBe("Session summary");
    expect(sectionHeading({ type: "text", heading: null, saved_query: null })).toBeNull();
  });

  it("sort sentences by column kind", () => {
    expect(sortSentence("best_power", "desc")).toBe("Sorted by Power, strongest first, as saved.");
    expect(sortSentence("best_power", "asc")).toBe("Sorted by Power, weakest first, as saved.");
    expect(sortSentence("channel", "desc")).toBe("Sorted by Channel, highest first, as saved.");
    expect(sortSentence("first_seen", "asc")).toBe("Sorted by First seen, oldest first, as saved.");
    expect(sortSentence("last_seen", "desc")).toBe("Sorted by Last seen, newest first, as saved.");
    expect(sortSentence("essid", "asc")).toBe("Sorted by SSID, A to Z, as saved.");
    expect(sortSentence("essid", "desc")).toBe("Sorted by SSID, Z to A, as saved.");
  });

  it("PMF and Mobile sort sentences follow their server order (review WR-02)", () => {
    // Ascending PMF: Required, Capable, Not offered, malformed; Mobile: Yes before No.
    expect(sortSentence("pmf", "asc")).toBe("Sorted by PMF, required first, as saved.");
    expect(sortSentence("pmf", "desc")).toBe("Sorted by PMF, required last, as saved.");
    expect(sortSentence("mobile", "asc")).toBe("Sorted by Mobile, mobile first, as saved.");
    expect(sortSentence("mobile", "desc")).toBe("Sorted by Mobile, not mobile first, as saved.");
  });

  it("an unknown sort key renders as itself, a prototype key too", () => {
    expect(sortSentence("toString", "asc")).toBe("Sorted by toString, A to Z, as saved.");
    expect(sortSentence("__proto__", "desc")).toBe("Sorted by __proto__, Z to A, as saved.");
  });

  it("the nav label", () => {
    expect(REPORTS_NAV_LABEL).toBe("Reports");
  });
});

describe("scope codec", () => {
  it("round-trips both kinds", () => {
    const s = { kind: "sessions" as const, sessions: ["a", "b"] };
    const d = { kind: "dates" as const, from: "2026-09-12", to: "2026-09-30" };
    expect(decodeScope(encodeScope(s))).toEqual(s);
    expect(decodeScope(encodeScope(d))).toEqual(d);
    expect(decodeScope(encodeScope({ kind: "sessions", sessions: [] }))).toEqual({
      kind: "sessions",
      sessions: [],
    });
  });

  it("declines hostile or malformed text without throwing", () => {
    for (const bad of [
      "not json",
      "",
      "null",
      "[]",
      "7",
      '{"kind":"x"}',
      '{"__proto__":1}',
      '{"kind":"sessions"}',
      '{"kind":"sessions","sessions":[1]}',
      '{"kind":"sessions","sessions":[],"extra":1}',
      '{"kind":"dates","from":"a"}',
      '{"kind":"dates","from":"a","to":2}',
      '{"kind":"dates","from":"a","to":"b","x":1}',
      '{"kind":"toString"}',
    ]) {
      expect(decodeScope(bad), bad).toBeNull();
    }
  });

  it("does not hand back the parsed object", () => {
    const out = decodeScope('{"kind":"sessions","sessions":["a"],"__proto__":{"x":1}}');
    expect(out).toBeNull();
  });
});

describe("a hostile name is returned literally", () => {
  const h: ReportAsOf = { session_key: "k", name: HTML, local_start: null };
  it("in every builder", () => {
    expect(asOfText(h)).toBe(HTML);
    expect(asOfLine([h])).toBe(`As of ${HTML}`);
    expect(scopeDescription(scopeOut({ sessions: [h] }))).toBe(HTML);
    expect(undatableDisclosure([h])).toContain(HTML);
    expect(queryReadout(1, 2, [h])).toContain(HTML);
    expect(queryArmText(side({ status: "empty_scope", as_of: [h] }), HTML)).toContain(HTML);
    expect(queryArmText(side({ status: "no_sessions", outside_scope: true }), HTML)).toContain(`"${HTML}"`);
    expect(
      sectionHeading({ type: "query", heading: HTML, saved_query: null }),
    ).toBe(HTML);
  });
});

// --- Task 2 ---

const rowOf = (card: SessionCard, key: string) => {
  const r = summaryRows(card).find((x) => x.key === key);
  if (r === undefined) throw new Error(`no row ${key}`);
  return r;
};

describe("summaryRows placeholder clause (D-349)", () => {
  it("is silent at zero placeholder APs", () => {
    expect(rowOf(cardHappy, "aps").reason).toBeNull();
  });
  it("states one excluded pseudo-AP", () => {
    expect(rowOf({ ...cardHappy, placeholder_aps: 1 }, "aps").reason).toBe(
      "(1 null-BSSID pseudo-AP excluded)",
    );
  });
  it("pluralises at two", () => {
    expect(rowOf({ ...cardHappy, placeholder_aps: 2 }, "aps").reason).toBe(
      "(2 null-BSSID pseudo-APs excluded)",
    );
  });
});

describe("summaryRows on a Kismet card (D-575..D-577)", () => {
  const kismetCard: typeof cardHappy = {
    ...cardHappy,
    collector_kind: "kismet",
    airodump_restarts: null,
    gps_gaps: 0,
    positioning: {
      ...cardHappy.positioning,
      sightings: 17532,
      located: 17532,
      native: 17532,
      pct_track: 0,
      pct_interp: 0,
      pct_native: 100,
      pct_none: 0,
      percent_located: 100,
    },
    kismet: {
      logged_packets: 17532,
      aps_located: 4356,
      aps_total: 4571,
      remainder: [
        { kismet_type: "Wi-Fi Bridged", label: "Bridged", devices: 752, reason: "wired, never transmitted" },
        { kismet_type: "Wi-Fi Device", label: "Device", devices: 187, reason: "unclassified" },
      ],
      remainder_total: 939,
    },
  };
  const noRoute: typeof cardHappy = { ...kismetCard, has_track: false, gps_fixes: 0 };

  it("labels the located row Logged packets located with the native split title", () => {
    expect(rowOf(kismetCard, "logged_packets_located")).toMatchObject({
      label: "Logged packets located",
      value: "17,532 of 17,532 (100.0%)",
      title: "0.0% track, 0.0% interpolated, 100.0% native, 0.0% unlocated",
    });
    expect(summaryRows(kismetCard).some((r) => r.key === "sightings_located")).toBe(false);
  });

  it("Restarts is n/a with its reason, never a zero", () => {
    expect(rowOf(kismetCard, "airodump_restarts")).toMatchObject({
      value: "n/a",
      reason: "not captured by Kismet",
    });
  });

  it("fix and gap counts need a route; without one they are n/a, never the no-track glyph", () => {
    expect(rowOf(kismetCard, "gps_fixes").value).toBe("6,418");
    expect(rowOf(kismetCard, "gps_gaps").value).toBe("0");
    for (const key of ["gps_fixes", "gps_gaps"]) {
      expect(rowOf(noRoute, key)).toMatchObject({
        value: "n/a",
        reason: "no GPS route was ingested for this session",
      });
    }
    expect(summaryRows(noRoute).map((r) => r.value)).not.toContain("⊘ no GPS track");
    expect(rowOf(noRoute, "logged_packets_located").value).toBe("17,532 of 17,532 (100.0%)");
  });

  it("carries one remainder row whose title is the reasons sentence", () => {
    expect(rowOf(kismetCard, "kismet_remainder")).toMatchObject({
      label: "Not ingested",
      value: "939 devices not ingested (752 Bridged, 187 Device)",
      title:
        "Kismet logged these devices, but PROWL ingests only access points and clients. " +
        "Bridged (752): wired, never transmitted. Device (187): unclassified.",
    });
    expect(summaryRows(cardHappy).some((r) => r.key === "kismet_remainder")).toBe(false);
  });

  it("lists each type once in the value and every stored reason in the title (BE-WR-04)", () => {
    const multi: typeof cardHappy = {
      ...kismetCard,
      kismet: {
        ...kismetCard.kismet!,
        remainder: [
          { kismet_type: "Wi-Fi AP", label: "AP", devices: 2, reason: "duplicate device address" },
          {
            kismet_type: "Wi-Fi AP",
            label: "AP",
            devices: 1,
            reason: "invalid first or last seen time",
          },
          { kismet_type: "Wi-Fi Device", label: "Device", devices: 1, reason: "unclassified" },
        ],
        remainder_total: 4,
      },
    };
    expect(rowOf(multi, "kismet_remainder")).toMatchObject({
      value: "4 devices not ingested (3 AP, 1 Device)",
      title:
        "Kismet logged these devices, but PROWL ingests only access points and clients. " +
        "AP (2): duplicate device address. AP (1): invalid first or last seen time. " +
        "Device (1): unclassified.",
    });
  });

  it("escapes a raw remainder label exactly once in the row and the card title (T-24-20)", () => {
    // The payload serves the type label raw, like card.name; each sink escapes it
    // once. Code points built, never typed: U+005C backslash, U+202E RLO.
    const raw = `X${String.fromCodePoint(0x5c)}Y${String.fromCodePoint(0x202e)}Z`;
    const once = escapeCapture(raw);
    const twice = escapeCapture(once);
    expect(once).not.toBe(raw);
    const k = kismetCard.kismet!;
    const hostile: typeof cardHappy = {
      ...kismetCard,
      kismet: {
        ...k,
        remainder: [{ ...k.remainder[0], kismet_type: `Wi-Fi ${raw}`, label: raw }],
        remainder_total: k.remainder[0].devices,
      },
    };
    const row = rowOf(hostile, "kismet_remainder");
    for (const text of [row.value, row.title ?? "", remainderTitle(hostile.kismet!)]) {
      expect(text).toContain(once);
      expect(text).not.toContain(twice);
      expect(text).not.toContain(String.fromCodePoint(0x202e));
    }
  });

  it("gives the card's reason for an unknown local start (NB-01)", () => {
    // Literal expectations, string for string with tests/test_kismet_report_summary.py.
    const reasons: [SessionCard["local_start_reason"], string][] = [
      [
        "meta_offset_unusable",
        "the UTC offset could not be worked out from the .meta name and its start= time, so the local start time is unknown",
      ],
      ["meta_without_start", "the .meta records no start= time, so the local start time is unknown"],
      ["no_meta", "no .meta in this session folder"],
      [null, "no .meta in this session folder"],
    ];
    for (const [token, reason] of reasons) {
      const card = { ...kismetCard, local_start: null, local_start_reason: token };
      expect(rowOf(card, "local_start")).toMatchObject({ value: "—", reason });
    }
  });
});

describe("summaryRows Kismet alerts row (NAT-05, D-616, D-617)", () => {
  const alerts = (over: Partial<SessionCard["kismet_alerts"]>): SessionCard["kismet_alerts"] => ({
    state: "unknown",
    reason: null,
    non_system: null,
    system: null,
    items: null,
    ...over,
  });

  it("sits right after Restarts in the row order", () => {
    const keys = summaryRows(cardKismet).map((r) => r.key);
    expect(keys.indexOf("kismet_alerts")).toBe(keys.indexOf("airodump_restarts") + 1);
    expect(reportModule.SUMMARY_ROW_LABELS.get("kismet_alerts")).toBe("Kismet alerts");
  });

  it("a read Kismet card prints the count and every alert as the visible reason", () => {
    expect(rowOf(cardKismet, "kismet_alerts")).toMatchObject({
      label: "Kismet alerts",
      value: "2 (+1 system)",
      reason:
        "ROOTUSER, SYSTEM, 00:14:47 UTC; NOCLIENTMFP, SPOOF, 00:17:29 UTC; NOCLIENTMFP, SPOOF, 00:17:42 UTC",
      mono: true,
    });
  });

  it("a real zero is a figure with no list", () => {
    const zero = { ...cardKismet, kismet_alerts: alerts({ state: "value", non_system: 0, system: 0, items: [] }) };
    expect(rowOf(zero, "kismet_alerts")).toMatchObject({ value: "0 (+0 system)", reason: null });
  });

  it("airodump is n/a with its reason", () => {
    expect(rowOf(cardHappy, "kismet_alerts")).toMatchObject({
      value: "n/a",
      reason: "not captured by airodump",
      mono: false,
    });
  });

  it("pre-v3 and no-alerts-table are the unknown glyph with their reasons", () => {
    const pre = { ...cardKismet, kismet_alerts: alerts({ reason: "pre_v3" }) };
    expect(rowOf(pre, "kismet_alerts")).toMatchObject({
      value: "\u2014",
      reason: "ingested before PROWL read this from Kismet; re-ingest with --replace",
      mono: false,
    });
    const none = { ...cardKismet, kismet_alerts: alerts({ reason: "no_alerts_table" }) };
    expect(rowOf(none, "kismet_alerts")).toMatchObject({
      value: "\u2014",
      reason: "this capture has no alerts table, so Kismet's alerts were not read",
    });
  });

  it("a planted bidi character in a header is escaped in the row reason", () => {
    const rlo = String.fromCodePoint(0x202e);
    const card = {
      ...cardKismet,
      kismet_alerts: alerts({
        state: "value",
        non_system: 1,
        system: 0,
        items: [{ header: `X${rlo}Y`, alert_class: "SPOOF", t: 1789172087 }],
      }),
    };
    const reason = rowOf(card, "kismet_alerts").reason as string;
    expect(reason).not.toContain(rlo);
    expect(reason).toContain(escapeCapture(`X${rlo}Y`));
  });
});

describe("summaryRows", () => {
  it("the fixed section 6 order and labels", () => {
    expect(summaryRows(cardHappy).map((r) => r.label)).toEqual([
      "Local start",
      "Duration",
      "Distance",
      "Access points",
      "5 GHz access points",
      "Clients",
      "GPS fixes",
      "GPS gaps",
      "Restarts",
      "Kismet alerts",
      "Sightings located",
      "Integrity",
    ]);
  });

  it("formats a full session from the served figures", () => {
    expect(rowOf(cardHappy, "local_start").value).toBe("Tue 16 Sep 2025, 7:42 PM");
    expect(rowOf(cardHappy, "duration_s").value).toBe("1h 57m");
    expect(rowOf(cardHappy, "distance_driven_m")).toMatchObject({ value: "18.0 mi", title: "28,990 m" });
    expect(rowOf(cardHappy, "aps").value).toBe("3,706");
    expect(rowOf(cardHappy, "gps_fixes").value).toBe("6,418");
    expect(rowOf(cardHappy, "sightings_located")).toMatchObject({
      value: "3,727 of 4,076 (91.2%)",
      title: "84.8% track, 6.4% interpolated, 0.0% native, 8.8% unlocated",
    });
    expect(rowOf(cardHappy, "integrity")).toMatchObject({ value: "✓ 7/7 verified", mono: false });
    expect(rowOf(cardHappy, "aps").reason).toBeNull();
  });

  it("an unknown value is the dash with its reason as a field", () => {
    for (const key of ["local_start", "duration_s", "gps_gaps", "airodump_restarts"]) {
      expect(rowOf(cardNoMeta, key)).toMatchObject({
        value: "—",
        reason: "no .meta in this session folder",
      });
    }
    expect(rowOf({ ...cardHappy, distance_driven_m: null }, "distance_driven_m")).toMatchObject({
      value: "—",
      reason: "no distance was computed for this session",
    });
    // A measured zero stays a figure (D-10).
    expect(rowOf(cardNoMeta, "distance_driven_m").value).toBe("0.0 mi");
  });

  it("a trackless session says so, never 0%", () => {
    // UPDATED BECAUSE THE CONTRACT MOVED (CR-01): `gps_gaps` is served as 0 for a trackless
    // session (gaps are counted over zero fixes), so its row keys on `has_track` too (D-281).
    for (const key of ["gps_fixes", "gps_gaps", "sightings_located"]) {
      expect(rowOf(cardNoTrack, key).value).toBe("⊘ no GPS track");
      expect(rowOf(cardNoTrack, key).reason).toBeNull();
    }
    expect(summaryRows(cardNoTrack).map((r) => r.value).join("|")).not.toContain("0%");
  });
});

describe("integrityText", () => {
  it("the four arms", () => {
    expect(integrityText(cardHappy.integrity)).toBe("✓ 7/7 verified");
    expect(integrityText(cardMismatch.integrity)).toBe("✕ 6/7 verified");
    expect(integrityText(cardNotListed.integrity)).toBe("! 7/7 verified · 1 not listed");
    expect(integrityText(cardNoManifest.integrity)).toBe("no manifest");
  });

  it("equals what IntegrityBadge renders, glyph aside", () => {
    for (const card of [cardHappy, cardMismatch, cardNotListed, cardNoManifest]) {
      const { container } = render(createElement(IntegrityBadge, { integrity: card.integrity }));
      const glyph = container.querySelector(".integrity-badge__glyph")?.textContent ?? "";
      const rest = (container.querySelector(".integrity-badge")?.textContent ?? "").slice(glyph.length);
      const text = integrityText(card.integrity);
      // The component draws the glyph in its own span; the text twin spells it out.
      expect(text === rest ? text : text.slice(glyph.length + 1)).toBe(rest);
      if (text !== rest) expect(text.startsWith(`${glyph} `)).toBe(true);
    }
  });
});

describe("formatDelta", () => {
  it("signs come from the server's change", () => {
    expect(formatDelta(-3)).toBe("\u22123");
    expect(formatDelta(3)).toBe("+3");
    expect(formatDelta(0)).toBe("0");
    expect(formatDelta(-1234)).toBe("\u22121,234");
    expect(formatDelta(null, "not_a_count")).toBe("not a count");
    expect(formatDelta(null, "empty_scope")).toBe("not computed");
    expect(formatDelta(null, "unknown")).toBe("—");
    expect(deltaSpoken(-3)).toBe("minus 3");
    expect(deltaSpoken(3)).toBe("plus 3");
  });
});

const delta = (over: Partial<ReportDelta> & { key: string }): ReportDelta => ({
  a: null,
  a_of: null,
  b: null,
  b_of: null,
  change: null,
  reason: null,
  ...over,
});
const rowsFor = (...ds: ReportDelta[]) => deltaRows({ deltas: ds });

describe("deltaRows n/a (a side's collector cannot capture the field)", () => {
  const NA_B = "n/a (not captured by Kismet)";
  it("airodump vs Kismet: the Kismet side reads n/a, the change is n/a, not unknown", () => {
    const [r] = rowsFor(
      delta({ key: "airodump_restarts", a: 2, b: null, b_na: "kismet", reason: "na" }),
    );
    expect(r).toMatchObject({
      label: "Restarts",
      a: "2",
      b: NA_B,
      change: "n/a",
      spoken: "not computed",
      notCount: false,
      reason: "na",
      changeTitle: NA_CHANGE_TITLE,
    });
  });

  it("Kismet vs Kismet: both sides read n/a", () => {
    const [r] = rowsFor(
      delta({ key: "airodump_restarts", a_na: "kismet", b_na: "kismet", reason: "na" }),
    );
    expect(r).toMatchObject({ a: NA_B, b: NA_B, change: "n/a", reason: "na" });
  });

  it("an unknown airodump side stays the dash beside a Kismet n/a", () => {
    const [r] = rowsFor(
      delta({ key: "airodump_restarts", a: null, b_na: "kismet", reason: "na" }),
    );
    expect(r).toMatchObject({ a: "\u2014", b: NA_B, change: "n/a" });
  });

  it("a side with no ingested route reads n/a with the summary row's reason wording", () => {
    const cell = `n/a (${NO_ROUTE_REASON})`;
    const [fixes, gaps] = rowsFor(
      delta({ key: "gps_fixes", a: 6418, b_na: "no_route", reason: "na" }),
      delta({ key: "gps_gaps", a_na: "no_route", b_na: "no_route", reason: "na" }),
    );
    expect(fixes).toMatchObject({ a: "6,418", b: cell, change: "n/a", reason: "na" });
    expect(gaps).toMatchObject({ a: cell, b: cell, change: "n/a" });
  });

  it("route-bearing and airodump no-track rows are unchanged", () => {
    const [ok, unk] = rowsFor(
      delta({ key: "gps_fixes", a: 10, b: 12, change: 2 }),
      delta({ key: "gps_fixes", a: null, b: null, reason: "unknown" }),
    );
    expect(ok).toMatchObject({ a: "10", b: "12", change: "+2" });
    expect(unk).toMatchObject({ a: "\u2014", b: "\u2014", change: "\u2014" });
  });

  it("formatDelta reads n/a for the na reason only", () => {
    expect(formatDelta(null, "na")).toBe("n/a");
    expect(formatDelta(null, "unknown")).toBe("\u2014");
  });
});

describe("deltaRows", () => {
  it("a matching row reads N of D on both sides and the served change", () => {
    const [r] = rowsFor(delta({ key: "matching", a: 280, a_of: 3706, b: 277, b_of: 3700, change: -3 }));
    expect(r).toMatchObject({
      label: "Matching networks",
      a: "280 of 3,706",
      b: "277 of 3,700",
      change: "\u22123",
      spoken: "minus 3",
      notCount: false,
      changeTitle: null,
    });
  });

  it("a denominator-less row has no `of`; a bucket takes the 07.4 label", () => {
    const [aps, bucket] = rowsFor(
      delta({ key: "aps", a: 3706, b: 3700, change: -6 }),
      delta({ key: "bucket.broken_today", a: 2, a_of: 10, b: 3, b_of: 12, change: 1 }),
    );
    expect(aps).toMatchObject({ label: "Access points", a: "3,706", b: "3,700" });
    expect(bucket).toMatchObject({ label: "Broken today", a: "2 of 10", change: "+1" });
  });

  it("measurements sit side by side with `not a count`", () => {
    const [r] = rowsFor(
      delta({ key: "duration_s", a: 4260, b: 4260, reason: "not_a_count" }),
      delta({ key: "distance_driven_m", a: 28990, b: 100, reason: "not_a_count" }),
    );
    expect(r).toMatchObject({
      label: "Duration",
      a: "1h 11m",
      b: "1h 11m",
      change: "not a count",
      notCount: true,
      changeTitle: NOT_A_COUNT_TITLE,
    });
    expect(rowsFor(delta({ key: "distance_driven_m", a: 28990, b: 100, reason: "not_a_count" }))[0].a).toBe(
      "18.0 mi",
    );
  });

  it("the zero-denominator rule never renders `0 of 0`", () => {
    const [r] = rowsFor(
      delta({ key: "matching", a: 280, a_of: 3706, b: 0, b_of: 0, reason: "empty_scope" }),
    );
    expect(r).toMatchObject({
      a: "280 of 3,706",
      b: EMPTY_SCOPE_DELTA,
      change: EMPTY_SCOPE_CHANGE,
      changeTitle: EMPTY_SCOPE_CHANGE_TITLE,
    });
    expect(r.b).toBe("No networks in scope");
    expect(r.changeTitle).toBe("A change is not computed when either scope holds no networks.");
    const both = rowsFor(
      delta({ key: "aps", a: 0, b: 0, reason: "empty_scope" }),
      delta({ key: "bucket.unknown", a: 0, a_of: 0, b: 0, b_of: 0, reason: "empty_scope" }),
    );
    for (const x of both) {
      expect(`${x.a} ${x.b} ${x.change}`).not.toContain("0 of 0");
      expect(x.a).toBe(EMPTY_SCOPE_DELTA);
      expect(x.b).toBe(EMPTY_SCOPE_DELTA);
    }
  });

  it("a denominator-less row on a zero-AP side is served normally", () => {
    const [r] = rowsFor(delta({ key: "integrity_verified", a: 7, a_of: 7, b: 0, b_of: 6, change: -7 }));
    expect(r).toMatchObject({ label: "Integrity", a: "7 of 7", b: "0 of 6", change: "\u22127" });
  });

  it("an unknown figure shows the dash with the unknown title", () => {
    const [r] = rowsFor(delta({ key: "gps_gaps", a: 3, b: null, reason: "unknown" }));
    expect(r).toMatchObject({
      a: "3",
      b: "—",
      change: "—",
      changeTitle: UNKNOWN_CHANGE_TITLE,
      reason: "unknown",
    });
    expect(UNKNOWN_CHANGE_TITLE).toBe("A change is not computed when either figure is unknown.");
  });

  it("an unknown key, a prototype key and a null list", () => {
    const rows = rowsFor(
      delta({ key: "mystery", a: 1, b: 2, change: 1 }),
      delta({ key: "__proto__", a: 1, b: 1, change: 0 }),
      delta({ key: "bucket.toString", a: 1, b: 1, change: 0 }),
      delta({ key: "broken.constructor", a: 1, b: 1, change: 0 }),
    );
    expect(rows.map((x) => x.label)).toEqual(["mystery", "__proto__", "toString", "constructor"]);
    expect(deltaRows({ deltas: null })).toEqual([]);
  });

  it("broken-cause labels match the labels brokenCard renders", () => {
    const served = brokenCard(postureRef).rows;
    expect(served.length).toBeGreaterThan(0);
    for (const r of served) expect(BROKEN_CAUSE_LABELS.get(r.key)).toBe(r.label);
    expect(rowsFor(delta({ key: "broken.wep", a: 1, a_of: 5, b: 1, b_of: 5, change: 0 }))[0].label).toBe("WEP");
  });

  it("never subtracts: the change is the served one even when it disagrees", () => {
    const [r] = rowsFor(delta({ key: "clients", a: 10, b: 20, change: 99 }));
    expect(r.change).toBe("+99");
  });
});

describe("constants", () => {
  it("the locked wording", () => {
    expect(REDACTION_LINE).toBe("Probed SSIDs: redacted (no section in this report includes probes).");
    expect(SNAPSHOT_STATEMENT).toBe(
      "This file is a snapshot of a report computed at the time above; re-run the report in PROWL for current figures.",
    );
    expect(SECTION_NOT_COMPUTED).toBe("✕ Section not computed");
    expect(AMBIGUOUS_SENTENCE).toBe(
      "A network in this result has an ambiguous error radius, so this section cannot be computed. The other sections are not affected.",
    );
    expect(MULTI_SESSION_DELTA_NOTE).toBe(
      "Changes are shown only when each scope holds exactly one session. Each session's figures are listed below.",
    );
    expect(EXPORT_NOTE).toContain("no scripts");
    expect(parseStateNote("A", "B")).toBe(
      "! Scope A was classified from airodump's CSV summary only and scope B from parsed beacon frames, so some bucket counts can differ for that reason alone.",
    );
  });

  it("builders", () => {
    expect(sectionCount(4)).toBe("4 sections");
    expect(sectionCount(1)).toBe("1 section");
    expect(deleteConfirm("R")).toBe('Delete "R"? This cannot be undone. Saved queries it uses are not deleted.');
    expect(savedStatus("R")).toBe('Saved "R".');
    expect(movedStatus("Saved query", 2, 5)).toBe('Moved section "Saved query" to position 2 of 5.');
    expect(exportDone("R", "r-2026-10-03.html")).toBe('Exported "R" to r-2026-10-03.html.');
    expect(textCounter(12, 4000)).toBe("12 of 4,000 characters");
    expect(sectionLimitReason(32)).toBe("A report holds at most 32 sections.");
    expect(computedLine("Sat 3 Oct 2026, 9:12 AM")).toBe("Computed Sat 3 Oct 2026, 9:12 AM");
    expect(runSettled(4)).toBe("Report computed: 4 sections.");
    expect(runSettled(1)).toBe("Report computed: 1 section.");
  });
});

// --- The banned-phrase census (UI-SPEC § Copywriting Contract), copied from 10.1 ---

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
const BANNED_PHRASES = new RegExp(
  ["Oo" + "ps", "Uh " + "oh", "Something went " + "wrong", "\u2014", "\\bD-\\d+"].join("|"),
  "i",
);
const BANNED_WORDS = /\b(safe|secure|weak|strong|improved|worse|better)\b/i;

function violations(texts: string[]): string[] {
  const bad: string[] = [];
  for (const raw of texts) {
    // The lone unknown glyph is allowlisted by name; a leading `! ` is the warning marker.
    if (raw === reportModule.UNKNOWN_GLYPH) continue;
    const t = raw.replace(/^! /, "");
    if (t.includes("!")) bad.push(`exclamation: ${raw}`);
    if (BANNED_PHRASES.test(t)) bad.push(`phrase: ${raw}`);
    // `PQC-safe` is a fixed vocabulary label.
    if (BANNED_WORDS.test(t.replace(/PQC-safe/g, ""))) bad.push(`word: ${raw}`);
  }
  return bad;
}

function builtStrings(): string[] {
  const m = reportModule;
  const sess = [A, B];
  const query = { rows: [], total: 0, scope_total: 3700, capped: false, disclosure: null };
  const sides: ReportSide[] = (
    ["ok", "refused", "no_sessions", "empty_scope", "no_match"] as const
  ).flatMap((status) => [
    side({ status, as_of: [A], query, outside_scope: status === "no_sessions" }),
    side({ status, as_of: sess, query, outside_scope: false }),
    side({ status, as_of: [], query, outside_scope: true }),
  ]);
  const deltas: ReportDelta[] = [
    delta({ key: "matching", a: 1, a_of: 4, b: 0, b_of: 0, reason: "empty_scope" }),
    delta({ key: "duration_s", a: 1, b: 2, reason: "not_a_count" }),
    delta({ key: "gps_gaps", a: 1, b: null, reason: "unknown" }),
    delta({ key: "bucket.pqc_safe", a: 1, a_of: 2, b: 1, b_of: 2, change: 0 }),
    delta({ key: "broken.open", a: 1, a_of: 2, b: 3, b_of: 4, change: -2 }),
  ];
  return [
    ...[cardHappy, cardNoMeta, cardNoTrack, cardNoManifest, cardMismatch, cardNotListed].flatMap((c) =>
      summaryRows(c).flatMap((r) => [r.label, r.value, r.reason ?? "", r.title ?? ""]),
    ),
    ...deltaRows({ deltas }).flatMap((r) => [r.label, r.a, r.b, r.change, r.spoken, r.changeTitle ?? ""]),
    ...sides.map((s) => m.queryArmText(s, "WEP and open") ?? ""),
    m.asOfLine(sess) ?? "",
    m.scopeDescription(scopeOut({ sessions: sess })),
    m.scopeDescription(scopeOut({ kind: "dates", from: "2026-09-12", to: "2026-09-30", sessions: [] })),
    m.undatableDisclosure([A, B]) ?? "",
    m.queryReadout(1, 2, [A]),
    m.queryReadout(3, 4, sess),
    m.capLine(7403),
    m.sortSentence("best_power", "desc"),
    m.sortSentence("best_power", "asc"),
    m.sortSentence("first_seen", "asc"),
    m.sectionHeading({ type: "pqc", heading: null, saved_query: null }) ?? "",
    m.parseStateNote("A", "B"),
    m.sectionCount(1),
    m.sectionCount(4),
    m.updatedLabel("t"),
    m.editReportName("n"),
    m.deleteReportName("n"),
    m.deleteConfirm("n"),
    m.deleted("n"),
    m.movedStatus("Saved query", 1, 2),
    m.removedStatus(1),
    m.savedStatus("n"),
    m.replaceLabel("n"),
    m.exportDone("n", "f.html"),
    m.textCounter(1, 2),
    m.sectionLimitReason(32),
    m.sectionLegend(1, "query"),
    m.sectionLegend(2, "text"),
    m.runSubline(2, "t"),
    m.scopeLine("d"),
    m.comparedWithLine("d"),
    m.computedLine("t"),
    m.sideTag("A", "x"),
    m.sideHeading("B", "x"),
    m.runSettled(3),
    m.deltaSpoken(-1),
    m.deltaSpoken(1),
    m.deltaSpoken(0),
    m.formatDelta(null, "unknown"),
    integrityText(cardNotListed.integrity),
    integrityText(cardMismatch.integrity),
  ];
}

describe("banned-phrase census", () => {
  it("no exported string, label map or built string breaks the copy rules", () => {
    const exported = stringsOf(
      Object.values(reportModule).filter((v) => typeof v === "string" || typeof v === "object"),
    );
    expect(exported.length).toBeGreaterThan(100);
    const built = builtStrings();
    expect(built.length).toBeGreaterThan(100);
    expect(violations([...exported, ...built])).toEqual([]);
  });

  it("the census flags what it should", () => {
    expect(
      violations(["Oo" + "ps", "Saved!", "a \u2014 b", "see D-260", "weak", "secure", "improved", "worse", "better", "ok"]),
    ).toHaveLength(9);
    expect(violations(["PQC-safe", "a stronger reading", "! Scope A", "—", "weakest first"])).toEqual([]);
  });
});
