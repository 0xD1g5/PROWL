/**
 * The posture page's wire fixtures and page-level copy (07.4-05, UI-SPEC § Percent rule,
 * § Page header, § Every State, § Copywriting Contract).
 *
 * The fixture block re-derives every served pct from its card's stated denominator, so
 * a hand-edited figure in `test/fixtures.ts` cannot drift from what the server sends
 * (D-193). The one deliberate exception is `postureServedPctDiffers`, which exists to
 * prove the browser renders the SERVED value.
 */

import { describe, expect, it } from "vitest";

import type { PqcPosture } from "../api/types.ts";
import { PQC_BUCKETS } from "../table/pqcVocabulary.ts";

/** Live-mode card options (17-19): the key is required, so every call names one. */
const LIVE = { sessionKey: "k1" } as const;
import { count } from "./count.ts";
import { CROSSCHECK_FLOOR_M } from "./crossCheck.ts";
import { localDateTime } from "./localDateTime.ts";
import { notCapturedText } from "./fieldState.ts";
import { BACKFILL_COMMAND } from "./networkDetail.ts";
import {
  CAPTURED_HEADING,
  CAPTURED_LEAD,
  CONTEXT_TITLE,
  EXPOSURE_HEADING,
  EXPOSURE_LEAD,
  GO_TO_SESSIONS,
  KISMET_CAPTURED_NA,
  KISMET_PMF_NOTICE,
  PMF_LABEL,
  KISMET_DOWNGRADE_NOTE,
  KISMET_EXPOSURE_LEAD,
  KISMET_LEGACY_NOTE,
  KISMET_NOT_PARSED_NOTICE,
  KISMET_NOT_PLACED_LABEL,
  KISMET_NOT_PLACED_TITLE,
  KISMET_NO_TRACK_ROW_LABEL,
  KISMET_NO_TRACK_ROW_TITLE,
  KISMET_PMF_NOT_PARSED,
  KISMET_STATES_NOTE,
  KISMET_STATES_NOTE_NO_ROUTE,
  exposureLead,
  notParsedNotice,
  INVALID_ID_BODY,
  INVALID_ID_HEADING,
  NAV_LABEL,
  NO_SESSIONS_BODY,
  NO_SESSIONS_HEADING,
  NOT_PARSED_NOTICE,
  SESSION_LABEL,
  TRUNCATED_NOTE,
  UNREAD_NOTE,
  VIEW_POSTURE_LINK,
  VIEW_TABLE_LINK,
  ZERO_AP_BODY,
  REPORT_ZERO_AP_BODY,
  ZERO_AP_HEADING,
  BUCKET_TONE,
  brokenCard,
  bucketsCard,
  capturedCard,
  cardCopy,
  contextLine,
  downgradeCard,
  keyEstablishmentCard,
  legacyCard,
  methodNote,
  pctCell,
  pmfCard,
  selectorOption,
  statesCard,
  subline,
  vendorsCard,
} from "./posture.ts";
import * as postureModule from "./posture.ts";
import { trackStatesLine } from "./geo.ts";
import {
  cardHappy,
  posturePre71,
  postureAllowlistOne,
  postureFlipped,
  postureKismet,
  postureKismetPreV3,
  postureKismetNoRoute,
  postureRef,
  postureOf,
  postureServedPctDiffers,
  postureTrackless,
  postureTruncated,
  postureUnread,
  postureZeroAp,
} from "../test/fixtures.ts";

const ALL_POSTURES: Record<string, PqcPosture> = {
  postureRef,
  posturePre71,
  postureZeroAp,
  postureTrackless,
  postureTruncated,
  postureUnread,
  postureFlipped,
  postureAllowlistOne,
  postureServedPctDiffers,
};

/** The pct rule: 100 x count / denominator to one place; a 0 denominator -> null (D-204). */
function rule(count: number, denominator: number): number | null {
  return denominator === 0 ? null : Math.round((1000 * count) / denominator) / 10;
}

/** Every [label, served pct, expected pct] in one payload, card by card. */
function pctTriples(p: PqcPosture): [string, number | null, number | null][] {
  const out: [string, number | null, number | null][] = [];
  const all = p.aps;
  for (const r of p.buckets) out.push([`buckets.${r.bucket}`, r.pct, rule(r.count, all)]);
  for (const r of p.key_establishment.rows) out.push([`axis.${r.key}`, r.pct, rule(r.count, all)]);
  for (const r of p.key_establishment.families) {
    out.push([`families.${r.key}`, r.pct, rule(r.count, all)]);
  }
  out.push(["downgrade.sae", p.downgrade.sae_pct_of_all, rule(p.downgrade.sae, all)]);
  for (const r of p.downgrade.rows) {
    out.push([`downgrade.${r.key}.subset`, r.pct_of_subset, rule(r.count ?? 0, p.downgrade.sae)]);
    out.push([`downgrade.${r.key}.all`, r.pct_of_all, rule(r.count ?? 0, all)]);
  }
  for (const r of p.legacy_ciphers.rows) out.push([`legacy.${r.key}`, r.pct, rule(r.count, all)]);
  out.push(["broken.total", p.broken.pct_of_all, rule(p.broken.total, all)]);
  for (const r of p.broken.rows) {
    out.push([`broken.${r.key}.subset`, r.pct_of_subset, rule(r.count ?? 0, p.broken.total)]);
    out.push([`broken.${r.key}.all`, r.pct_of_all, rule(r.count ?? 0, all)]);
  }
  const v = p.vendors;
  out.push(["vendors.total", v.pct_of_all, rule(v.total, all)]);
  for (const r of v.named) out.push([`vendors.${r.manufacturer}`, r.pct, rule(r.count, v.total)]);
  out.push(["vendors.other", v.other.pct, rule(v.other.count, v.total)]);
  out.push(["vendors.unknown", v.unknown_vendor.pct, rule(v.unknown_vendor.count, v.total)]);
  out.push([
    "vendors.laa",
    v.locally_administered.pct,
    rule(v.locally_administered.count, v.total),
  ]);
  const pmf = p.pmf;
  if (pmf.rsn === null) {
    out.push(["pmf.rsn", pmf.rsn_pct_of_all, null]);
    for (const r of pmf.rows) {
      out.push([`pmf.${r.key}.count`, r.count, null]);
      out.push([`pmf.${r.key}.subset`, r.pct_of_subset, null]);
      out.push([`pmf.${r.key}.all`, r.pct_of_all, null]);
    }
  } else {
    out.push(["pmf.rsn", pmf.rsn_pct_of_all, rule(pmf.rsn, all)]);
    for (const r of pmf.rows) {
      const inSubset = r.key !== "no_rsn_element" && r.key !== "no_beacon";
      out.push([
        `pmf.${r.key}.subset`,
        r.pct_of_subset,
        inSubset ? rule(r.count ?? 0, pmf.rsn) : null,
      ]);
      out.push([`pmf.${r.key}.all`, r.pct_of_all, rule(r.count ?? 0, all)]);
    }
  }
  for (const r of p.states.rows) out.push([`states.${r.key}`, r.pct, rule(r.count, all)]);
  return out;
}

describe("fixtures", () => {
  it("postureRef carries the measured ref-drive figures", () => {
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(postureRef.buckets.map((r) => r.count)).toEqual([542, 837, 2176, 0, 150]);
    expect(postureRef.aps).toBe(3705);
    expect(postureRef.self_aps).toBe(8);
    expect(postureRef.key_establishment.families.map((r) => r.pct)).toEqual([
      10.3, 2.2, 10.0, 0.1, 0.0,
    ]);
  });

  it("posturePre71 is not parsed, with null (never 0) PMF and captured figures", () => {
    expect(posturePre71.beacons).toBe("not_parsed");
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(posturePre71.buckets.map((r) => r.count)).toEqual([542, 835, 2138, 0, 190]);
    expect(posturePre71.downgrade.rows[0].count).toBe(365);
    expect(posturePre71.pmf.rows.every((r) => r.count === null)).toBe(true);
    expect(posturePre71.captured.eapol_key.frames).toBeNull();
    expect(posturePre71.captured.sae_commit.frames).toBeNull();
  });

  it("the named variants each carry their one distinguishing fact", () => {
    expect(postureZeroAp.aps).toBe(0);
    expect(postureZeroAp.buckets.every((r) => r.count === 0 && r.pct === null)).toBe(true);
    expect(postureTrackless.states.track_states.kind).toBe("no_track");
    expect(postureTrackless.states.rows.map((r) => r.key)).toEqual(["no_track"]);
    expect(postureTruncated.truncated).toBe(true);
    expect(postureFlipped.wpa_without_cipher_is_broken).toBe(false);
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(postureFlipped.buckets.map((r) => r.count)).toEqual([445, 837, 2176, 0, 247]);
    expect(postureFlipped.broken.rows.map((r) => r.key)).not.toContain("wpa_no_cipher");
    expect(postureAllowlistOne.pqc_safe_allowlist_size).toBe(1);
  });

  it("postureServedPctDiffers serves a pct the rule would never produce", () => {
    const row = postureServedPctDiffers.buckets[1];
    expect(row.bucket).toBe("quantum_vulnerable");
    expect(row.pct).toBe(100.0);
    expect(row.pct).not.toBe(rule(row.count, postureServedPctDiffers.aps));
  });

  it("every served pct equals the rule against its card's denominator (D-193)", () => {
    for (const [name, p] of Object.entries(ALL_POSTURES)) {
      for (const [label, served, expected] of pctTriples(p)) {
        if (name === "postureServedPctDiffers" && label === "buckets.quantum_vulnerable") {
          continue;
        }
        expect([name, label, served]).toEqual([name, label, expected]);
      }
    }
  });

  it("on ref-drive the uncertain state row is the one <0.1% cell: 1 AP, served 0.0", () => {
    const row = postureRef.states.rows.find((r) => r.key === "uncertain");
    expect(row?.count).toBe(1);
    expect(row?.pct).toBe(0);
  });

  it("no posture fixture carries a MAC-shaped string (D-199)", () => {
    const mac = /\b[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}\b/;
    for (const [name, p] of Object.entries(ALL_POSTURES)) {
      expect([name, mac.test(JSON.stringify(p))]).toEqual([name, false]);
    }
  });
});

describe("pctCell (§ Percent rule)", () => {
  it("a served pct above 0.0 renders through percent()", () => {
    expect(pctCell(22.6, 837, 3706)).toEqual({ kind: "pct", visible: "22.6%" });
  });

  it("a measured zero renders 0.0%", () => {
    expect(pctCell(0.0, 0, 3706)).toEqual({ kind: "pct", visible: "0.0%" });
  });

  it("a count above zero served as 0.0 renders <0.1% with a spoken form and a title", () => {
    expect(pctCell(0.0, 1, 3706)).toEqual({
      kind: "lt",
      visible: "<0.1%",
      spoken: "less than 0.1 percent",
      title: "1 of 3,706: more than zero, less than 0.1% after rounding",
    });
  });

  it("a zero denominator renders UnknownValue, never 0.0% of 0", () => {
    expect(pctCell(0.0, 0, 0)).toEqual({
      kind: "unknown",
      visible: "—",
      title: "no share: the denominator for this column is 0 in this session",
    });
  });

  it("the served null for a zero denominator says why: no share, not a missing figure (D-204)", () => {
    expect(pctCell(null, 0, 0)).toEqual({
      kind: "unknown",
      visible: "—",
      title: "no share: the denominator for this column is 0 in this session",
    });
  });

  it("a 0-AP payload renders every bucket share as no share (D-204)", () => {
    for (const r of bucketsCard(postureZeroAp, LIVE).rows) {
      expect(r.cells[1]).toEqual({
        kind: "unknown",
        visible: "—",
        title: "no share: the denominator for this column is 0 in this session",
      });
    }
  });

  it("a null pct renders UnknownValue with the no-percentage title", () => {
    expect(pctCell(null, 5, 10)).toEqual({
      kind: "unknown",
      visible: "—",
      title: "the server returned no percentage for this row",
    });
  });

  it("renders the SERVED pct even when it disagrees with count / denominator (D-193)", () => {
    const row = postureServedPctDiffers.buckets[1];
    expect(pctCell(row.pct, row.count, postureServedPctDiffers.aps).visible).toBe("100.0%");
  });
});

describe("contextLine", () => {
  const TITLE =
    "Every card counts every access point heard in this session, your own included, so two " +
    "sessions of the same route can be compared card by card.";

  it("names N and the operator's own APs (D-201)", () => {
    expect(contextLine(postureRef)).toEqual({
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      text: "3,705 access points in this session · includes 8 of your own APs",
      title: TITLE,
    });
    expect(CONTEXT_TITLE).toBe(TITLE);
  });

  it("is singular for one access point", () => {
    expect(contextLine({ ...postureRef, aps: 1, self_aps: 1 }).text).toBe(
      "1 access point in this session · includes 1 of your own APs",
    );
  });

  it("drops the own-APs clause when self_aps is null, never printing null", () => {
    const bare = { ...postureRef, self_aps: null } as unknown as PqcPosture;
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(contextLine(bare).text).toBe("3,705 access points in this session");
  });

  it("drops the own-APs clause when self_aps is absent, never printing NaN (IN-05)", () => {
    const { self_aps: _dropped, ...rest } = postureRef;
    const absent = rest as unknown as PqcPosture;
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(contextLine(absent).text).toBe("3,705 access points in this session");
  });

  it("shows a measured zero of own APs", () => {
    expect(contextLine(postureZeroAp).text).toBe(
      "0 access points in this session · includes 0 of your own APs",
    );
  });
});

describe("subline", () => {
  it("is PQC posture · the local start", () => {
    expect(subline("2025-09-16T19:42:00")).toBe(
      `PQC posture · ${localDateTime("2025-09-16T19:42:00")}`,
    );
  });

  it("drops the clause when local_start is null (D-09)", () => {
    expect(subline(null)).toBe("PQC posture");
  });
});

describe("methodNote", () => {
  const LEAD =
    "Percentages are computed by the server: each count divided by the denominator its card " +
    "states, rounded to one decimal place. They are not adjusted to add up to 100, and a count " +
    "above zero that rounds below 0.1% shows as <0.1%. Computed under PROWL's current rule:";

  it("ref-drive: the WPA rule is broken today and the allowlist holds 0", () => {
    expect(methodNote(postureRef)).toEqual({
      text:
        `${LEAD} WPA with no advertised cipher counts as broken today. ` +
        "PROWL's post-quantum allowlist holds 0 key establishments.",
      title: `Rounding: ${postureRef.rounding}`,
    });
  });

  it("the flipped constant reads counts as unknown", () => {
    expect(methodNote(postureFlipped).text).toContain(
      "WPA with no advertised cipher counts as unknown.",
    );
    expect(methodNote(postureFlipped).text).not.toContain("broken today");
  });

  it("an allowlist of 1 is singular", () => {
    expect(methodNote(postureAllowlistOne).text).toContain(
      "PROWL's post-quantum allowlist holds 1 key establishment.",
    );
  });

  it("drops the WPA sentence and the allowlist sentence when either is null", () => {
    const bare = {
      ...postureRef,
      wpa_without_cipher_is_broken: null,
      pqc_safe_allowlist_size: null,
    } as unknown as PqcPosture;
    const text = methodNote(bare).text;
    expect(text).not.toContain("WPA with no advertised cipher");
    expect(text).not.toContain("allowlist");
    expect(text).not.toMatch(/null|NaN|undefined/);
  });

  it("drops the title when the rounding sentence is absent", () => {
    const bare = { ...postureRef, rounding: null } as unknown as PqcPosture;
    expect(methodNote(bare).title).toBeNull();
  });
});

describe("notices and constants (UI-SPEC verbatim)", () => {
  it("the pre-7.1 notice names the pinned BACKFILL_COMMAND", () => {
    expect(NOT_PARSED_NOTICE).toBe(
      "This session's beacon frames were not parsed, so every verdict here comes from " +
        "airodump's CSV summary, and the PMF and captured-frame cards show not parsed. Run " +
        "prowl backfill-beacons with this session's folder to read them; some counts may " +
        "change when they are.",
    );
    expect(NOT_PARSED_NOTICE).toContain(BACKFILL_COMMAND);
  });

  it("UNREAD_NOTE is A-07.4-9's sentence (CR-01)", () => {
    expect(UNREAD_NOTE).toBe(
      "Some of this session's beacon capture files could not be read, so these figures " +
        "come only from the files that were read and may be partial.",
    );
  });

  it("TRUNCATED_NOTE is D-202's sentence", () => {
    expect(TRUNCATED_NOTE).toBe(
      "This session's beacon capture file ends early (truncated), so these figures come " +
        "only from what was read before it ends and may be partial.",
    );
  });

  it("the non-numeric-id state (WR-04, A-07.4-13)", () => {
    expect(INVALID_ID_HEADING).toBe("This address names no session");
    expect(INVALID_ID_BODY).toBe(
      "The session id in this address is not a number, so there is no posture to show. Go " +
        "back to the session list to choose a session.",
    );
  });

  it("every page-level constant", () => {
    expect(NO_SESSIONS_HEADING).toBe("No sessions to assess yet");
    expect(NO_SESSIONS_BODY).toBe(
      "PQC posture is worked out per session from its capture. Upload a session on the " +
        "Sessions page to see its posture here.",
    );
    expect(GO_TO_SESSIONS).toBe("Go to sessions");
    expect(ZERO_AP_HEADING).toBe("This session holds no access points");
    expect(ZERO_AP_BODY).toBe(
      "Nothing was captured in this session, so there is no posture to show. Choose another " +
        "session above.",
    );
    expect(NAV_LABEL).toBe("PQC posture");
    expect(VIEW_POSTURE_LINK).toBe("View PQC posture");
    expect(VIEW_TABLE_LINK).toBe("View network table");
    expect(SESSION_LABEL).toBe("Session");
    expect(EXPOSURE_HEADING).toBe("Advertised exposure");
    expect(EXPOSURE_LEAD).toBe(
      "What the access points in this session advertised in their beacons and in airodump's " +
        "summary of them. Advertised exposure is a property of each network's configuration, " +
        "not of any traffic that was captured.",
    );
    expect(CAPTURED_HEADING).toBe("Captured key-exchange material");
    expect(CAPTURED_LEAD).toBe(
      "What this session's capture file actually holds, counted frame by frame. This is a " +
        "different question from the cards above: advertised exposure is not evidence that " +
        "any traffic was harvested.",
    );
  });
});

describe("selectorOption", () => {
  it("is name · local start", () => {
    expect(selectorOption(cardHappy)).toBe(
      `${cardHappy.name} · ${localDateTime(cardHappy.local_start as string)}`,
    );
  });

  it("is the name alone when local_start is null (D-09)", () => {
    expect(selectorOption({ ...cardHappy, local_start: null })).toBe(cardHappy.name);
  });
});

// --- 07.4-06: cards 1 and 2 (UI-SPEC § Card 1, § Card 2) ---

const ALLOWLIST_EMPTY_NOTE =
  "No access point can be PQC-safe yet: PROWL's allowlist of post-quantum key " +
  "establishments is empty, because no deployed Wi-Fi key establishment qualifies today.";
const BUCKETS_NOTE_B =
  "Each count opens the network table filtered to that bucket. The buckets come from the " +
  "same rule as the table's PQC column.";

describe("bucketsCard (card 1)", () => {
  const card = bucketsCard(postureRef, LIVE);

  it("title, D-186 denominator and the two Display stats", () => {
    expect(card.key).toBe("buckets");
    expect(card.title).toBe("Post-quantum buckets");
    expect(card.denominator).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "Every one of the 3,705 access points in this session is in exactly one bucket. " +
        "Unknown is counted, never dropped.",
    );
    expect(card.stats).toEqual([
      { label: "Quantum-vulnerable", value: "837", sub: "22.6% of all access points", display: true },
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      { label: "Broken today", value: "542", sub: "14.6% of all access points", display: true },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual(["Bucket", "Access points", "% of all"]);
    expect(card.columns.some((c) => c.bar)).toBe(false);
  });

  it("five rows in vocabulary order, chip, served count and served pct", () => {
    expect(card.rows.map((r) => r.key)).toEqual([...PQC_BUCKETS]);
    expect(card.rows.map((r) => r.chipBucket)).toEqual([...PQC_BUCKETS]);
    expect(card.rows.map((r) => r.cells.map((c) => c.visible))).toEqual([
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["542", "14.6%"],
      ["837", "22.6%"],
      ["2,176", "58.7%"],
      ["0", "0.0%"],
      ["150", "4.0%"],
    ]);
    expect(card.rows.every((r) => r.bar === null)).toBe(true);
  });

  it("each count drills into the network table under the 07.2 pqc key, router-relative", () => {
    const qv = card.rows[1];
    expect(qv.link).toEqual({
      to: "/sessions/1/networks?pqc=quantum_vulnerable&k=k1",
      srSuffix:
        " Quantum-vulnerable access points: open the network table filtered to this bucket",
      title: "Open the network table filtered to Quantum-vulnerable",
    });
    for (const row of card.rows) {
      expect(row.link?.to).toBe(`/sessions/1/networks?pqc=${row.key}&k=k1`);
      expect(row.link?.to.startsWith("/app")).toBe(false);
    }
  });

  it("a null key builds the keyless link and report mode builds none", () => {
    const keyless = bucketsCard(postureRef, { sessionKey: null });
    for (const row of keyless.rows) {
      expect(row.link?.to).toBe(`/sessions/1/networks?pqc=${row.key}`);
    }
    expect(bucketsCard(postureRef, { report: true }).rows.every((r) => r.link === null)).toBe(true);
  });

  it("the composite draws four segments: a zero-count bucket draws none", () => {
    expect(card.composite).toEqual([
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      { bucket: "broken_today", tone: "danger", count: 542 },
      { bucket: "quantum_vulnerable", tone: "warning", count: 837 },
      { bucket: "quantum_weakened", tone: "outline", count: 2176 },
      { bucket: "unknown", tone: "neutral", count: 150 },
    ]);
  });

  it("BUCKET_TONE names PqcChip's five tones", () => {
    expect(BUCKET_TONE).toEqual({
      broken_today: "danger",
      quantum_vulnerable: "warning",
      quantum_weakened: "outline",
      pqc_safe: "success",
      unknown: "neutral",
    });
  });

  it("notes: the WR-04 allowlist note only when the allowlist is empty, then note B", () => {
    expect(card.notes).toEqual([ALLOWLIST_EMPTY_NOTE, BUCKETS_NOTE_B]);
    expect(bucketsCard(postureAllowlistOne, LIVE).notes).toEqual([BUCKETS_NOTE_B]);
  });

  it("renders the SERVED pct when it disagrees with the rule (D-193)", () => {
    const rows = bucketsCard(postureServedPctDiffers, LIVE).rows;
    expect(rows[1].cells[1].visible).toBe("100.0%");
    expect(bucketsCard(postureServedPctDiffers, LIVE).stats[0].sub).toBe("100.0% of all access points");
  });

  it("a 0-AP session renders every pct cell unknown, never 0.0% of 0", () => {
    const zero = bucketsCard(postureZeroAp, LIVE);
    for (const row of zero.rows) {
      expect(row.cells[1].kind).toBe("unknown");
      expect(row.cells[1].visible).not.toContain("%");
    }
    expect(zero.stats.every((s) => s.sub === null)).toBe(true);
    expect(zero.composite).toEqual([]);
  });

  it("an unknown served bucket renders its key as the label rather than throwing", () => {
    const odd = bucketsCard(
      postureOf({ buckets: [{ bucket: "__proto__", count: 1, pct: 0.0 }] }),
      LIVE,
    );
    expect(odd.rows[0].label).toBe("__proto__");
  });
});

const KE_DENOMINATOR =
  // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
  "How each of the 3,705 access points in this session establishes its keys. Shor's " +
  "algorithm breaks a public-key exchange outright; Grover's algorithm only halves the " +
  "strength of a symmetric key.";
const KE_NOTE_A =
  "Public-key access points are split by family in the order shown, each counted once: one " +
  "advertising SAE and PSK is counted under SAE and PSK only.";
const KE_NOTE_B =
  "An access point that is broken today is counted under Already broken, whatever key " +
  "establishment it also advertises.";

describe("keyEstablishmentCard (card 2)", () => {
  const card = keyEstablishmentCard(postureRef);

  it("title, Shor/Grover denominator and the Heading stat", () => {
    expect(card.key).toBe("key_establishment");
    expect(card.title).toBe("Key establishment");
    expect(card.denominator).toBe(KE_DENOMINATOR);
    expect(card.stats).toEqual([
      {
        label: "Public-key key establishment",
        value: "837",
        sub: "22.6% of all access points",
        display: false,
      },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual([
      "Key establishment",
      "Access points",
      "% of all",
      "",
    ]);
    expect(card.columns[3].bar).toBe(true);
    expect(card.composite).toBeNull();
  });

  it("five axis rows with the five family sub-rows indented under public-key", () => {
    expect(card.rows.map((r) => [r.label, r.indent, r.cells.map((c) => c.visible)])).toEqual([
      ["Public-key: Shor's algorithm applies", false, ["837", "22.6%"]],
      ["SAE and PSK (transition)", true, ["381", "10.3%"]],
      ["SAE only", true, ["82", "2.2%"]],
      ["802.1X (Enterprise)", true, ["372", "10.0%"]],
      ["OWE", true, ["2", "0.1%"]],
      ["Other public-key (DPP, FILS and others)", true, ["0", "0.0%"]],
      ["Symmetric only (PSK): Grover's algorithm halves the key", false, ["2,176", "58.7%"]],
      ["Post-quantum (on PROWL's allowlist)", false, ["0", "0.0%"]],
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["Already broken today", false, ["542", "14.6%"]],
      ["Not established (unknown)", false, ["150", "4.0%"]],
    ]);
    expect(card.rows.every((r) => r.chipBucket === null && r.link === null)).toBe(true);
  });

  it("OWE's 2 of 3,706 is served 0.1, a pct cell, not <0.1%", () => {
    const owe = card.rows.find((r) => r.label === "OWE");
    expect(owe?.cells[1].kind).toBe("pct");
  });

  it("row bars: bucket tones, warning sub-rows, none on a zero count", () => {
    expect(card.rows.map((r) => r.bar?.tone ?? null)).toEqual([
      "warning",
      "warning",
      "warning",
      "warning",
      "warning",
      null,
      "outline",
      null,
      "danger",
      "neutral",
    ]);
    expect(card.rows[0].bar).toEqual({ tone: "warning", pct: 22.6, count: 837 });
  });

  it("notes A and B, and C (card 1 note A) only when the allowlist is empty", () => {
    expect(card.notes).toEqual([KE_NOTE_A, KE_NOTE_B, ALLOWLIST_EMPTY_NOTE]);
    expect(keyEstablishmentCard(postureAllowlistOne).notes).toEqual([KE_NOTE_A, KE_NOTE_B]);
  });

  it("an unknown served axis or family key renders as itself", () => {
    const odd = keyEstablishmentCard(
      postureOf({
        key_establishment: {
          rows: [{ key: "constructor", count: 1, pct: 0.0 }],
          families: [{ key: "toString", count: 1, pct: 0.0 }],
        },
      }),
    );
    expect(odd.rows.map((r) => r.label)).toEqual(["constructor", "toString"]);
  });
});

// --- 07.4-06: cards 3, 4 and 5 (UI-SPEC § Card 3, § Card 4, § Card 5) ---

const TRANSITION_NOTE =
  "A transition network accepts both SAE (WPA3) and PSK (WPA2) clients, so a client can join " +
  "on the PSK path, which has no forward secrecy. Every access point that advertises SAE is " +
  "counted here, whatever its bucket on the first card. SAE is a public-key exchange, so such " +
  "an access point is quantum-vulnerable unless it offers no recognised cipher that is not " +
  "already broken, in which case it is counted as broken today or unknown.";
const DOWNGRADE_NOT_PARSED =
  "This session's beacons were not parsed, so this count comes from airodump's CSV summary alone.";

const visibleRows = (rows: { label: string; indent: boolean; foot: boolean; cells: { visible: string }[] }[]) =>
  rows.map((r) => [r.label, r.indent, r.foot, r.cells.map((c) => c.visible)]);

describe("downgradeCard (card 3)", () => {
  const card = downgradeCard(postureRef);

  it("states its SAE subset denominator and that subset's share of all (D-186)", () => {
    expect(card.key).toBe("downgrade");
    expect(card.title).toBe("Downgrade surface (WPA3 transition)");
    expect(card.denominator).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "Counted among the 463 access points that advertise SAE, which are 12.5% of the 3,705 " +
        "in this session.",
    );
    expect(card.stats).toEqual([
      {
        label: "Advertise SAE and PSK",
        value: "381",
        sub: "82.3% of SAE-advertising · 10.3% of all access points",
        display: false,
      },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual([
      "Access points",
      "Count",
      "% of SAE-advertising",
      "% of all",
    ]);
    expect(card.columns.some((c) => c.bar)).toBe(false);
    expect(card.composite).toBeNull();
  });

  it("two rows and the All SAE-advertising foot row, no bars (R-07.4-3)", () => {
    expect(visibleRows(card.rows)).toEqual([
      ["SAE and PSK (transition)", false, false, ["381", "82.3%", "10.3%"]],
      ["SAE without PSK", false, false, ["82", "17.7%", "2.2%"]],
      ["All SAE-advertising", false, true, ["463", "n/a", "12.5%"]],
    ]);
    expect(card.rows.every((r) => r.bar === null)).toBe(true);
    // IN-02: the foot row IS the SAE-advertising denominator; its share of itself is not
    // missing data, so it is a known `n/a`, not an UnknownValue blaming the server.
    expect(card.rows[2].cells[1]).toEqual({
      kind: "na",
      visible: "n/a",
      spoken: "not applicable",
      title: "this row is the SAE-advertising denominator itself",
    });
  });

  it("the transition note, plus the CSV note when beacons were not parsed", () => {
    expect(card.notes).toEqual([TRANSITION_NOTE]);
    expect(downgradeCard(posturePre71).notes).toEqual([TRANSITION_NOTE, DOWNGRADE_NOT_PARSED]);
    expect(downgradeCard(posturePre71).rows[0].cells[0].visible).toBe("365");
  });

  it("SAE count 0: the zero sentence and every % of SAE-advertising cell unknown", () => {
    const zero = downgradeCard(postureZeroAp);
    expect(zero.denominator).toBe(
      "No access point in this session advertises SAE, so there is no transition network to count.",
    );
    for (const r of zero.rows) {
      expect(r.cells[1].kind).toBe("unknown");
      expect(r.cells[1].visible).not.toContain("%");
    }
  });
});

const LEGACY_NOTE_A =
  "TKIP and WEP are broken today, without a quantum computer. An access point offering TKIP " +
  "beside a stronger cipher keeps the stronger cipher's bucket, but a client that settles on " +
  "TKIP is exposed now.";
const LEGACY_NOTE_B = "WEP is counted on its own row and is not part of the TKIP rows.";
const LEGACY_NOT_PARSED =
  "This session's beacons were not parsed, so group ciphers are not known and TKIP is counted " +
  "from airodump's CSV summary alone.";

describe("legacyCard (card 4)", () => {
  const card = legacyCard(postureRef);

  it("title, denominator over all APs and the two stats", () => {
    expect(card.key).toBe("legacy_ciphers");
    expect(card.title).toBe("Legacy ciphers (TKIP and WEP)");
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
    expect(card.denominator).toBe("Out of all 3,705 access points in this session.");
    expect(card.stats).toEqual([
      { label: "Offer TKIP", value: "158", sub: "4.3% of all access points", display: false },
      { label: "Offer WEP", value: "3", sub: "0.1% of all access points", display: false },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual([
      "Cipher offered",
      "Access points",
      "% of all",
      "",
    ]);
    expect(card.columns[3].bar).toBe(true);
  });

  it("TKIP anywhere with three indented sub-rows, then WEP on its own row", () => {
    expect(visibleRows(card.rows)).toEqual([
      ["TKIP, anywhere (pairwise or group)", false, false, ["158", "4.3%"]],
      ["TKIP only: broken today", true, false, ["4", "0.1%"]],
      ["TKIP beside a stronger cipher", true, false, ["154", "4.2%"]],
      ["TKIP as the group cipher only", true, false, ["0", "0.0%"]],
      ["WEP", false, false, ["3", "0.1%"]],
    ]);
  });

  it("ink-muted row bars on non-zero rows only (UI-SPEC § Non-bucket fills)", () => {
    expect(card.rows.map((r) => r.bar?.tone ?? null)).toEqual([
      "ink-muted",
      "ink-muted",
      "ink-muted",
      null,
      "ink-muted",
    ]);
  });

  it("notes A and B, plus the group-ciphers note when beacons were not parsed", () => {
    expect(card.notes).toEqual([LEGACY_NOTE_A, LEGACY_NOTE_B]);
    expect(legacyCard(posturePre71).notes).toEqual([
      LEGACY_NOTE_A,
      LEGACY_NOTE_B,
      LEGACY_NOT_PARSED,
    ]);
  });
});

const WORST_CASE_NOTE =
  "WPA with no cipher advertised: only encrypted data frames were heard. airodump recorded " +
  "WPA, but no beacon advertised a cipher or key establishment. PROWL treats this as the worst " +
  "case, broken today. It does not mean TKIP was observed.";
const FLIPPED_NOTE =
  "PROWL is set to count WPA with no advertised cipher as unknown, so those access points are " +
  "under Unknown on the first card, not here.";
const BROKEN_NOTE_A =
  "Each access point is counted under one cause, the one the rule decides first, so the rows " +
  "add up to the broken total.";

describe("brokenCard (card 5)", () => {
  const card = brokenCard(postureRef);

  it("states its broken-subset denominator and its share of all", () => {
    expect(card.key).toBe("broken");
    expect(card.title).toBe("Already broken today");
    expect(card.denominator).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "Counted among the 542 access points that are broken without a quantum computer, which " +
        "are 14.6% of the 3,705 in this session.",
    );
    expect(card.stats).toEqual([
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      { label: "Broken today", value: "542", sub: "14.6% of all access points", display: false },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual([
      "Cause",
      "Access points",
      "% of broken",
      "% of all",
    ]);
    expect(card.columns.some((c) => c.bar)).toBe(false);
  });

  it("cause rows in served order with % of broken and % of all, no bars", () => {
    expect(visibleRows(card.rows)).toEqual([
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["Open: no encryption", false, false, ["438", "80.8%", "11.8%"]],
      ["WEP", false, false, ["3", "0.6%", "0.1%"]],
      ["TKIP only", false, false, ["4", "0.7%", "0.1%"]],
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["WPA with no cipher advertised (worst case)", false, false, ["97", "17.9%", "2.6%"]],
    ]);
    expect(card.rows.every((r) => r.bar === null)).toBe(true);
  });

  it("never re-sorts: a reversed served order renders reversed", () => {
    const reversed = brokenCard(
      postureOf({ broken: { ...postureRef.broken, rows: [...postureRef.broken.rows].reverse() } }),
    );
    expect(reversed.rows.map((r) => r.key)).toEqual(["wpa_no_cipher", "tkip_only", "wep", "open"]);
  });

  it("the worst-case note when the wpa_no_cipher row was served, then note A", () => {
    expect(card.notes).toEqual([WORST_CASE_NOTE, BROKEN_NOTE_A]);
    expect(card.notes[0]).toContain("It does not mean TKIP was observed.");
  });

  it("flipped constant: no wpa_no_cipher row, the unknown note and not the worst-case note", () => {
    const flipped = brokenCard(postureFlipped);
    expect(flipped.rows.map((r) => r.key)).not.toContain("wpa_no_cipher");
    expect(flipped.notes).toContain(FLIPPED_NOTE);
    expect(flipped.notes).not.toContain(WORST_CASE_NOTE);
    expect(flipped.notes).toEqual([FLIPPED_NOTE, BROKEN_NOTE_A]);
  });

  it("broken total 0: the zero sentence and unknown % of broken cells", () => {
    const zero = brokenCard(postureZeroAp);
    expect(zero.denominator).toBe("No access point in this session is broken today.");
    for (const r of zero.rows) expect(r.cells[1].kind).toBe("unknown");
  });

  it("an unknown served cause renders its key as the label", () => {
    const odd = brokenCard(
      postureOf({
        broken: {
          total: 1,
          pct_of_all: 0.0,
          rows: [{ key: "hasOwnProperty", count: 1, pct_of_subset: 100.0, pct_of_all: 0.0 }],
        },
      }),
    );
    expect(odd.rows[0].label).toBe("hasOwnProperty");
  });
});

// --- Cards 6 and 7 (07.4-07; UI-SPEC § Card 6, § Card 7) ---

const VENDOR_NOTE_A =
  "Vendors come from PROWL's offline OUI database. A locally administered BSSID is usually " +
  "randomised, so no vendor is looked up for it and it is never counted under a vendor.";
const VENDOR_NOTE_B =
  "The ranking reflects the access points heard on this drive, not any manufacturer's " +
  "product range. Ties are ordered by vendor name.";

describe("vendorsCard (card 6)", () => {
  const card = vendorsCard(postureRef);

  it("title, the vulnerable-subset denominator and its share of all (D-186, D-190)", () => {
    expect(card.key).toBe("vendors");
    expect(card.title).toBe("Vendors among quantum-vulnerable access points");
    expect(card.denominator).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "Counted among the 837 quantum-vulnerable access points, which are 22.6% of the 3,705 " +
        "in this session.",
    );
    expect(card.columns.map((c) => c.label)).toEqual([
      "Vendor",
      "Access points",
      "% of quantum-vulnerable",
      "",
    ]);
    expect(card.columns[3].bar).toBe(true);
    expect(card.context).toBeNull();
    expect(card.notParsed).toBeNull();
  });

  it("the named rows verbatim in served order, then the three fixed rows", () => {
    expect(card.rows.map((r) => r.label)).toEqual([
      "eero inc.",
      "Arcadyan Corporation",
      "Vantiva USA LLC",
      "Hewlett Packard Enterprise",
      "Extreme Networks, Inc.",
      "LG Innotek",
      "Cisco Systems, Inc",
      "Sercomm Philippines Inc",
      "Ubiquiti Inc",
      "TP-Link Systems Inc.",
      "Other vendors (34 manufacturers)",
      "Unknown vendor (not in the offline OUI database)",
      "Locally administered BSSID — no vendor lookup",
    ]);
    expect(card.rows.map((r) => r.cells.map((c) => c.visible))).toEqual([
      ["61", "7.3%"],
      ["50", "6.0%"],
      ["40", "4.8%"],
      ["27", "3.2%"],
      ["21", "2.5%"],
      ["18", "2.2%"],
      ["17", "2.0%"],
      ["17", "2.0%"],
      ["17", "2.0%"],
      ["11", "1.3%"],
      ["87", "10.4%"],
      ["7", "0.8%"],
      ["464", "55.4%"],
    ]);
    for (const r of card.rows) {
      expect(r.chipBucket).toBeNull();
      expect(r.bar?.tone).toBe("ink-muted");
    }
    expect(card.rows.some((r) => r.label === "Locally administered (randomized)")).toBe(false);
    expect(card.notes).toEqual([VENDOR_NOTE_A, VENDOR_NOTE_B]);
  });

  it("never re-sorts: a reversed served order renders reversed", () => {
    const named = [...postureRef.vendors.named].reverse();
    const r = vendorsCard(postureOf({ vendors: { ...postureRef.vendors, named } }));
    expect(r.rows.slice(0, 10).map((x) => x.label)).toEqual(named.map((n) => n.manufacturer));
  });

  it("fewer named vendors: only those rows, then the three fixed rows always present", () => {
    const r = vendorsCard(
      postureOf({
        vendors: {
          ...postureRef.vendors,
          named: postureRef.vendors.named.slice(0, 2),
          other: { count: 4, manufacturers: 1, pct: 0.5 },
        },
      }),
    );
    expect(r.rows.map((x) => x.label)).toEqual([
      "eero inc.",
      "Arcadyan Corporation",
      "Other vendors (1 manufacturer)",
      "Unknown vendor (not in the offline OUI database)",
      "Locally administered BSSID — no vendor lookup",
    ]);
  });

  it("no other manufacturer: Other vendors (none)", () => {
    const r = vendorsCard(
      postureOf({
        vendors: { ...postureRef.vendors, other: { count: 0, manufacturers: 0, pct: 0.0 } },
      }),
    );
    expect(r.rows[10].label).toBe("Other vendors (none)");
    expect(r.rows[10].bar).toBeNull();
  });

  it("vulnerable total 0: the zero sentence", () => {
    expect(vendorsCard(postureZeroAp).denominator).toBe(
      "No access point in this session is quantum-vulnerable, so there is no vendor to rank.",
    );
  });

  it("a vendor string is passed through as plain text, never interpreted", () => {
    const named = [{ manufacturer: "Acme <b>Corp</b>", count: 1, pct: 0.1 }];
    const r = vendorsCard(postureOf({ vendors: { ...postureRef.vendors, named } }));
    expect(r.rows[0].label).toBe("Acme <b>Corp</b>");
  });
});

const PMF_NOTE_A =
  "PMF (802.11w) is read from the RSN element's capability bits. Open and WEP beacons carry " +
  "no RSN element and WPA1-only beacons carry no PMF bits, so those access points are listed " +
  "as unknown here rather than counted as not offered.";

describe("pmfCard (card 7)", () => {
  const card = pmfCard(postureRef);

  it("title, the RSN-subset denominator and its share of all", () => {
    expect(card.key).toBe("pmf");
    expect(card.title).toBe("Management-frame protection (PMF)");
    expect(card.denominator).toBe(
      "Counted among the 2,981 access points whose beacon carried an RSN element in this " +
        // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
        "session, which are 80.5% of the 3,705. The rest are listed as unknown, never as " +
        "not offered.",
    );
    expect(card.columns.map((c) => c.label)).toEqual([
      "PMF",
      "Access points",
      "% of RSN beacons",
      "% of all",
    ]);
    expect(card.columns.some((c) => c.bar)).toBe(false);
  });

  it("five RSN rows in group 1 and two not-captured rows in group 2", () => {
    expect(card.rows.map((r) => [r.label, r.group, ...r.cells.map((c) => c.visible)])).toEqual([
      ["Required", 1, "95", "3.2%", "2.6%"],
      ["Capable, not required", 1, "531", "17.8%", "14.3%"],
      ["Not offered", 1, "2,355", "79.0%", "63.6%"],
      ["Required without capable (malformed)", 1, "0", "0.0%", "0.0%"],
      ["RSN element present, PMF bits not decoded", 1, "0", "0.0%", "0.0%"],
      ["Unknown: beacon had no RSN element", 2, "234", "n/a", "6.3%"],
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["Unknown: no beacon parsed for this access point", 2, "490", "n/a", "13.2%"],
    ]);
    for (const r of card.rows) expect(r.bar).toBeNull();
  });

  it("the unknown rows' % of RSN beacons cell is n/a, never not offered (D-187.7)", () => {
    for (const r of card.rows.filter((x) => x.group === 2)) {
      expect(r.cells[1]).toEqual({
        kind: "na",
        visible: "n/a",
        spoken: "not applicable",
        title: "not part of the RSN-element denominator",
      });
      expect(r.label).not.toMatch(/absent|not offered/i);
    }
  });

  it("note A, and no truncation note unless truncated (D-202)", () => {
    expect(card.notes).toEqual([PMF_NOTE_A]);
    expect(pmfCard(postureTruncated).notes).toEqual([PMF_NOTE_A, TRUNCATED_NOTE]);
  });

  it("caps not read: the unread note, beside the truncation note when both hold (CR-01)", () => {
    expect(card.notes).not.toContain(UNREAD_NOTE);
    expect(pmfCard(postureUnread).notes).toEqual([PMF_NOTE_A, UNREAD_NOTE]);
    expect(pmfCard(postureOf({ truncated: true, unread_caps: true })).notes).toEqual([
      PMF_NOTE_A,
      TRUNCATED_NOTE,
      UNREAD_NOTE,
    ]);
  });

  it("not parsed: the paragraph replaces the body, and no zero renders (D-194)", () => {
    const np = pmfCard(posturePre71);
    expect(np.title).toBe("Management-frame protection (PMF)");
    expect(np.notParsed).toEqual({
      title: "PMF not parsed for this session",
      text:
        "This session's beacon frames were not read, so PMF is unknown for every access " +
        `point here, not zero. Run ${BACKFILL_COMMAND} with this session's folder to read them.`,
    });
    expect(np.rows).toEqual([]);
    expect(np.stats).toEqual([]);
    expect(np.notes).toEqual([]);
    expect(np.denominator).toBe("");
    expect(JSON.stringify(np)).not.toMatch(/"0"|0\.0%/);
  });

  it("RSN count 0 while parsed: the zero sentence", () => {
    const r = pmfCard(
      postureOf({ pmf: { ...postureRef.pmf, rsn: 0, rsn_pct_of_all: 0.0 } }),
    );
    expect(r.denominator).toBe(
      "No beacon in this session carried an RSN element, so PMF is unknown for every " +
        "access point.",
    );
  });

  it("an unknown served PMF key renders as itself", () => {
    const r = pmfCard(
      postureOf({
        pmf: {
          ...postureRef.pmf,
          rows: [{ key: "constructor", count: 1, pct_of_subset: 0.0, pct_of_all: 0.0 }],
        },
      }),
    );
    expect(r.rows[0].label).toBe("constructor");
  });
});

// --- Card 8 (07.4-07; UI-SPEC § Card 8) ---

const STATES_NOTE_A =
  "States are decided offline against the Census boundary file bundled with PROWL, from " +
  "each access point's estimated position and its error radius. The line above lists the " +
  "states the GPS track itself crossed.";

const GROUP_TITLES = {
  uncertain:
    "The position's error radius reaches more than one state, territory or non-US area, so " +
    "no single one is claimed.",
  outside_us:
    "The position is not on the land of any US state or territory in the bundled Census " +
    "boundary file, and none is within its error radius; open water can read outside US.",
  ambiguous:
    "These access points have an interpolated position whose error radius cannot be derived " +
    "unambiguously, so PROWL claims no state for them rather than guess.",
  never_sighted:
    "No access-point sighting in this session, so there is no position to attribute.",
  not_placed:
    "Sighted in this session, but no sighting could be placed on the GPS track, so there is " +
    "no position to attribute.",
};

describe("statesCard (card 8)", () => {
  const card = statesCard(postureRef);

  it("a state row with no name is labelled by its code alone, never `KS (KS)` (IN-05)", () => {
    const named = postureRef.states.rows.find((r) => r.key === "state")!;
    const nameless = statesCard(
      postureOf({
        states: {
          ...postureRef.states,
          rows: postureRef.states.rows.map((r) => (r === named ? { ...r, name: null } : r)),
        },
      }),
    );
    const label = nameless.rows.find((r) => r.key === `state:${named.code}`)?.label;
    expect(label).toBe(named.code);
    expect(card.rows.find((r) => r.key === `state:${named.code}`)?.label).toBe(
      `${named.name} (${named.code})`,
    );
  });

  it("title, the 07.3 track-states line as context, denominator and columns", () => {
    expect(card.key).toBe("states");
    expect(card.title).toBe("By state or territory");
    expect(card.context).toEqual(trackStatesLine(postureRef.states.track_states));
    expect(card.denominator).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "Every one of the 3,705 access points in this session, by where its estimated " +
        "position falls. An access point without a position is counted on its own row, " +
        "never placed in the nearest state.",
    );
    expect(card.columns.map((c) => c.label)).toEqual([
      "Attribution",
      "Access points",
      "% of all",
      "Broken today",
      "Quantum-vulnerable",
      "Quantum-weakened",
      "PQC-safe",
      "Unknown",
    ]);
    expect(card.columns.slice(1).every((c) => c.numeric)).toBe(true);
    expect(card.scrolls).toBe(true);
    expect(card.notes).toEqual([STATES_NOTE_A]);
  });

  it("the state row, then the five always-present group rows with their titles", () => {
    expect(card.rows.map((r) => [r.label, r.group, ...r.cells.map((c) => c.visible)])).toEqual([
      ["Kansas (KS)", 1, "3,403", "91.8%", "428", "798", "2,134", "0", "43"],
      ["Uncertain — no single state claimed", 2, "1", "<0.1%", "0", "0", "1", "0", "0"],
      ["Outside US", 2, "0", "0.0%", "0", "0", "0", "0", "0"],
      ["Position error ambiguous — not attributed", 2, "0", "0.0%", "0", "0", "0", "0", "0"],
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      ["Not located: no access-point sighting", 2, "214", "5.8%", "107", "0", "0", "0", "107"],
      [
        "Not located: sighted, not placed on the GPS track",
        2,
        "87",
        "2.3%",
        "7",
        "39",
        "41",
        "0",
        "0",
      ],
    ]);
    expect(card.rows[0].title).toBeUndefined();
    expect(card.rows.slice(1).map((r) => r.title)).toEqual(Object.values(GROUP_TITLES));
    for (const r of card.rows) {
      expect(r.bar).toBeNull();
      expect(r.chipBucket).toBeNull();
    }
  });

  it("bucket cells follow the column order by bucket name, whatever the served order", () => {
    const rows = postureRef.states.rows.map((r) => ({ ...r, buckets: [...r.buckets].reverse() }));
    const r = statesCard(postureOf({ states: { ...postureRef.states, rows } }));
    expect(r.rows[0].cells.slice(2).map((c) => c.visible)).toEqual([
      "428",
      "798",
      "2,134",
      "0",
      "43",
    ]);
  });

  it("trackless: no state row and the single no-track row with its split (D-191)", () => {
    const t = statesCard(postureTrackless);
    expect(t.context?.kind).toBe("no_track");
    expect(t.rows.filter((r) => r.group === 1)).toEqual([]);
    expect(t.rows).toHaveLength(1);
    expect(t.rows[0].group).toBe(2);
    expect(t.rows[0].label).toBe("Not located: this session has no GPS track");
    expect(t.rows[0].cells.map((c) => c.visible)).toEqual([
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "3,705",
      "100.0%",
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "542",
      "837",
      "2,176",
      "0",
      "150",
    ]);
    expect(t.rows[0].title).toBe(
      "This session has no GPS track, so PROWL places no access point in it and attributes " +
        "no state. Every access point is still counted on the other cards.",
    );
  });
});

// --- The captured card (07.4-07; UI-SPEC § Captured card) ---

const NO_EAPOL_KEY_NOTE =
  "No EAPOL-Key frames were captured, so this capture holds no WPA2 4-way-handshake material.";
/** CR-01 (A-07.4-9): the zero, stated only of the files that were read. */
const PARTIAL_NO_EAPOL_KEY_NOTE =
  "No EAPOL-Key frames were counted in the capture files that were read.";
const OTHER_EAPOL_NOTE =
  "Other EAPOL frames are 802.1X EAP authentication traffic, not WPA key exchange.";

function capturedOf(
  frames: Partial<Record<"eapol_key" | "eapol_other" | "sae_commit" | "sae_confirm", number>>,
): PqcPosture {
  const f = (k: "eapol_key" | "eapol_other" | "sae_commit" | "sae_confirm") =>
    frames[k] === undefined
      ? { frames: 0, bssids: 0 }
      : { frames: frames[k], bssids: frames[k] === 0 ? 0 : 1 };
  return postureOf({
    captured: {
      state: "parsed",
      eapol_key: f("eapol_key"),
      eapol_other: f("eapol_other"),
      sae_commit: f("sae_commit"),
      sae_confirm: f("sae_confirm"),
    },
  });
}

describe("capturedCard (D-188, PQC-05)", () => {
  const card = capturedCard(postureRef, LIVE);

  it("title, the frames denominator, the stat and three columns, no share", () => {
    expect(card.key).toBe("captured");
    expect(card.title).toBe("Frames in this capture");
    expect(card.denominator).toBe(
      "Counted in frames heard, and in the BSSIDs those frames involve, not in access " +
        "points. No share of the access points above is given, because a frame count is not " +
        "an exposure figure.",
    );
    expect(card.stats).toEqual([
      { label: "EAPOL-Key frames", value: "0", sub: null, display: false },
    ]);
    expect(card.columns.map((c) => c.label)).toEqual(["Frame type", "Frames", "BSSIDs"]);
    expect(card.composite).toBeNull();
    expect(card.context).toBeNull();
  });

  it("all four frame rows with frames and BSSIDs, no % and no bar", () => {
    expect(card.rows.map((r) => [r.label, ...r.cells.map((c) => c.visible)])).toEqual([
      ["EAPOL-Key (WPA key exchange)", "0", "0"],
      ["Other EAPOL (802.1X EAP)", "27", "1"],
      ["SAE Commit", "2", "1"],
      ["SAE Confirm", "0", "0"],
    ]);
    for (const r of card.rows) {
      expect(r.bar).toBeNull();
      for (const c of r.cells) expect(c.kind).toBe("count");
    }
  });

  it("ref-drive notes: no-EAPOL-Key, Commit-without-Confirm, other-EAPOL, in that order", () => {
    expect(card.notes).toEqual([
      NO_EAPOL_KEY_NOTE,
      "SAE Commit without Confirm: the capture holds 2 SAE Commit frames and no SAE Confirm frame.",
      OTHER_EAPOL_NOTE,
    ]);
  });

  it("EAPOL-Key frames heard: the counted-not-reassembled note, singular and plural", () => {
    expect(capturedCard(capturedOf({ eapol_key: 1 }), LIVE).notes).toEqual([
      "The capture holds 1 EAPOL-Key frame involving 1 BSSID. PROWL counts these frames one " +
        "by one and does not reassemble them, so this is not a count of finished key exchanges.",
    ]);
    const many = postureOf({
      captured: {
        ...postureRef.captured,
        eapol_key: { frames: 2322, bssids: 3 },
        eapol_other: { frames: 0, bssids: 0 },
        sae_commit: { frames: 0, bssids: 0 },
      },
    });
    expect(capturedCard(many, LIVE).notes).toEqual([
      "The capture holds 2,322 EAPOL-Key frames involving 3 BSSIDs. PROWL counts these frames " +
        "one by one and does not reassemble them, so this is not a count of finished key " +
        "exchanges.",
    ]);
  });

  it("SAE Confirm frames heard: the Confirm note and not the Commit-without-Confirm note", () => {
    expect(capturedCard(capturedOf({ sae_commit: 4, sae_confirm: 3 }), LIVE).notes).toEqual([
      NO_EAPOL_KEY_NOTE,
      "The capture holds 3 SAE Confirm frames. PROWL counts them and does not pair them with " +
        "Commit frames.",
    ]);
  });

  it("a session with no frames of any kind has only the no-EAPOL-Key note", () => {
    expect(capturedCard(capturedOf({}), LIVE).notes).toEqual([NO_EAPOL_KEY_NOTE]);
  });

  it("truncated: the notes end with TRUNCATED_NOTE (D-202)", () => {
    const t = capturedCard(postureTruncated, LIVE);
    expect(t.notes[t.notes.length - 1]).toBe(TRUNCATED_NOTE);
    expect(card.notes).not.toContain(TRUNCATED_NOTE);
  });

  it("D-203: the zero sentence claims no WPA2 handshake material, not no key exchange at all", () => {
    // ref-drive reports 2 SAE Commit frames (WPA3 key exchange) beside 0 EAPOL-Key frames.
    expect(card.notes[0]).toBe(NO_EAPOL_KEY_NOTE);
    expect(card.notes.join(" ")).not.toMatch(/no WPA key-exchange material/);
    expect(card.notes.join(" ")).toContain("2 SAE Commit frames");
  });

  it("caps not read: no absolute no-EAPOL-Key claim, and the unread note (CR-01)", () => {
    const u = capturedCard(postureUnread, LIVE);
    expect(u.notes).not.toContain(NO_EAPOL_KEY_NOTE);
    expect(u.notes.join(" ")).not.toMatch(/this capture holds no/);
    expect(u.notes[0]).toBe(PARTIAL_NO_EAPOL_KEY_NOTE);
    expect(u.notes[u.notes.length - 1]).toBe(UNREAD_NOTE);
    // The measured zero is still shown in the table; only the absolute sentence goes.
    expect(u.rows[0].cells[0]).toEqual({ kind: "count", visible: "0" });
    expect(card.notes).not.toContain(UNREAD_NOTE);
    expect(card.notes).not.toContain(PARTIAL_NO_EAPOL_KEY_NOTE);
  });

  it("not parsed: the paragraph replaces stat, table and notes, and no zero renders (D-194)", () => {
    const np = capturedCard(posturePre71, LIVE);
    expect(np.title).toBe("Frames in this capture");
    expect(np.notParsed).toEqual({
      title: "capture frames not parsed for this session",
      text:
        "This session's capture file was not read for key-exchange frames, so nothing is " +
        `counted here, not even zero. Run ${BACKFILL_COMMAND} with this session's folder to ` +
        "read them.",
    });
    expect(np.stats).toEqual([]);
    expect(np.rows).toEqual([]);
    expect(np.notes).toEqual([]);
    expect(JSON.stringify(np)).not.toMatch(/"0"/);
  });
});

// --- cardCopy: the served card order (D-186, D-195) ---

describe("cardCopy", () => {
  const BUILDERS = {
    buckets: bucketsCard,
    key_establishment: keyEstablishmentCard,
    downgrade: downgradeCard,
    legacy_ciphers: legacyCard,
    broken: brokenCard,
    vendors: vendorsCard,
    pmf: pmfCard,
    states: statesCard,
  };

  it("dispatches every served card key to its builder", () => {
    expect(postureRef.card_order).toHaveLength(8);
    for (const key of postureRef.card_order) {
      expect(Object.hasOwn(BUILDERS, key), key).toBe(true);
      const built = BUILDERS[key as keyof typeof BUILDERS](postureRef, LIVE);
      expect(cardCopy(key, postureRef, LIVE), key).toEqual(built);
      expect(built.key).toBe(key);
    }
  });

  it("an unknown key, a prototype member or the captured block returns null", () => {
    for (const key of ["nope", "__proto__", "constructor", "toString", "captured", ""]) {
      expect(cardCopy(key, postureRef, LIVE), key).toBeNull();
    }
  });
});

// --- The page-wide banned-phrase census (D-188, D-189, Pitfalls 6-7) ---

const BANNED = /decrypt|complete handshake|handshakes? captured|\bsecure\b|\bgood\b|\brecommended\b|best practice/i;

/** Every string reachable from a value, recursively. */
function stringsOf(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) for (const v of value) stringsOf(v, out);
  else if (value !== null && typeof value === "object") {
    for (const v of Object.values(value)) stringsOf(v, out);
  }
  return out;
}

/** The census rules, each violation as `{rule}: {text}`. */
function censusViolations(texts: string[]): string[] {
  const bad: string[] = [];
  for (const t of texts) {
    if (BANNED.test(t)) bad.push(`banned: ${t}`);
    if (/harvest/i.test(t) && t !== CAPTURED_LEAD) bad.push(`harvest: ${t}`);
    if (/\bsafe\b/i.test(t.replace(/PQC-safe/g, ""))) bad.push(`safe: ${t}`);
  }
  return bad;
}

/** Captured strings carry no % and no access-point total (D-188). */
function capturedViolations(p: PqcPosture): string[] {
  const texts = stringsOf(capturedCard(p, LIVE));
  const total = String(p.aps);
  const figures = Object.values(p.captured).flatMap((f) =>
    typeof f === "object" && f !== null ? [f.frames, f.bssids] : [],
  );
  const checkTotal = p.aps > 0 && !figures.some((n) => n !== null && String(n) === total);
  const formatted = postureModule.contextLine(p).text.split(" ")[0];
  return texts.flatMap((t) => [
    ...(t.includes("%") ? [`%: ${t}`] : []),
    ...(checkTotal && t.includes(formatted) ? [`aps total: ${t}`] : []),
  ]);
}

const CARD_BUILDERS = [
  bucketsCard,
  keyEstablishmentCard,
  downgradeCard,
  legacyCard,
  brokenCard,
  vendorsCard,
  pmfCard,
  statesCard,
  capturedCard,
];

function pageStrings(): string[] {
  const texts = stringsOf(
    Object.values(postureModule).filter((v) => typeof v === "string" || typeof v === "object"),
  );
  for (const p of Object.values(ALL_POSTURES)) {
    for (const build of CARD_BUILDERS) stringsOf(build(p, LIVE), texts);
    stringsOf(contextLine(p), texts);
    stringsOf(methodNote(p), texts);
  }
  return texts;
}

describe("banned-phrase census (D-188, D-189)", () => {
  it("no exported string and no card string over any fixture breaks the vocabulary rules", () => {
    expect(censusViolations(pageStrings())).toEqual([]);
  });

  it("is not vacuous: it inspects every card and catches a planted phrase", () => {
    const texts = pageStrings();
    expect(texts.length).toBeGreaterThan(200);
    expect(texts).toContain(CAPTURED_LEAD);
    expect(texts).toContain(TRUNCATED_NOTE);
    expect(texts).toContain("Position error ambiguous — not attributed");
    expect(censusViolations(["Advertised exposure makes it decryptable."])).toHaveLength(1);
    expect(censusViolations(["a complete handshake"])).toHaveLength(1);
    expect(censusViolations(["traffic was harvested"])).toHaveLength(1);
    expect(censusViolations(["this network is safe"])).toHaveLength(1);
    expect(censusViolations(["PQC-safe"])).toEqual([]);
  });

  it("no captured-card string carries a % or the access-point total, on any fixture", () => {
    for (const [name, p] of Object.entries(ALL_POSTURES)) {
      expect(capturedViolations(p), name).toEqual([]);
    }
    expect(stringsOf(capturedCard(postureRef, LIVE)).length).toBeGreaterThan(10);
  });
});

// --- Default-path pin (10.2-05): measured at PLAN_BASE, unchanged by the report option ---

describe("default path pin (10.2-05)", () => {
  const FULL_BUCKETS_NOTE =
    "Each count opens the network table filtered to that bucket. The buckets come from the " +
    "same rule as the table's PQC column.";

  function linkCount(p: PqcPosture): number {
    let n = 0;
    for (const key of p.card_order) {
      const c = cardCopy(key, p, LIVE);
      if (c === null) continue;
      n += c.rows.filter((r) => r.link !== null).length;
    }
    return n;
  }

  it("counts the non-null links per fixture", () => {
    const counts = Object.fromEntries(
      Object.entries(ALL_POSTURES).map(([k, p]) => [k, linkCount(p)]),
    );
    expect(counts).toEqual({
      postureRef: 5,
      posturePre71: 5,
      postureZeroAp: 5,
      postureTrackless: 5,
      postureTruncated: 5,
      postureUnread: 5,
      postureFlipped: 5,
      postureAllowlistOne: 5,
      postureServedPctDiffers: 5,
    });
  });

  it("card 1 carries the full two-sentence note", () => {
    const notes = bucketsCard(postureRef, LIVE).notes;
    expect(notes[notes.length - 1]).toBe(FULL_BUCKETS_NOTE);
  });
});

describe("report option (A-10.2-2, A-10.2-3, R-10.2-7)", () => {
  it("live forms deep-equal each other (a null key is keyless, a real key adds ?k)", () => {
    for (const p of Object.values(ALL_POSTURES)) {
      for (const key of p.card_order) {
        const d = cardCopy(key, p, LIVE);
        expect(cardCopy(key, p, { report: false, sessionKey: "k1" }), key).toEqual(d);
      }
    }
  });

  it("report: every link is null, and only card 1's notes differ", () => {
    for (const p of Object.values(ALL_POSTURES)) {
      for (const key of p.card_order) {
        const d = cardCopy(key, p, LIVE);
        const r = cardCopy(key, p, { report: true });
        if (d === null || r === null) continue;
        expect(r.rows.every((x) => x.link === null), key).toBe(true);
        const rest = (c: typeof d) => ({
          ...c,
          rows: c.rows.map((x) => ({ ...x, link: null })),
          notes: key === "buckets" ? [] : c.notes,
        });
        expect(rest(r), key).toEqual(rest(d));
      }
    }
  });

  it("card 1 report note drops the drill-down sentence and keeps the rule sentence", () => {
    const joined = bucketsCard(postureRef, { report: true }).notes.join(" ");
    expect(joined).not.toContain("Each count opens the network table filtered to that bucket.");
    expect(joined).toContain("The buckets come from the same rule as the table's PQC column.");
  });

  it("capturedCard has no links under report", () => {
    const c = capturedCard(postureRef, { report: true });
    expect(c.rows.every((x) => x.link === null)).toBe(true);
  });

  it("report zero-AP body is the exact string and the page body is unchanged", () => {
    expect(REPORT_ZERO_AP_BODY).toBe(
      "Nothing was captured in this session, so there is no posture to show.",
    );
    expect(ZERO_AP_BODY).toMatch(/Choose another session above\.$/);
  });
});

describe("Kismet posture copy (D-580, D-598, UI-SPEC Component 10)", () => {
  const KEYS = [
    "buckets",
    "key_establishment",
    "downgrade",
    "legacy_ciphers",
    "broken",
    "vendors",
    "pmf",
    "states",
  ];

  it("the fixture is a Kismet session with unparsed beacon detail and a non-zero not_placed row", () => {
    expect(postureKismet.collector_kind).toBe("kismet");
    expect(postureKismet.beacons).toBe("not_parsed");
    const row = postureKismet.states.rows.find((r) => r.key === "not_placed");
    expect(row?.count).toBeGreaterThan(0);
  });

  it("the notice and lead are chosen by collector_kind; airodump stays byte-identical", () => {
    expect(notParsedNotice(postureKismet)).toBe(KISMET_PMF_NOTICE);
    expect(notParsedNotice(postureKismetPreV3)).toBe(KISMET_NOT_PARSED_NOTICE);
    expect(notParsedNotice(posturePre71)).toBe(NOT_PARSED_NOTICE);
    expect(exposureLead(postureKismet)).toBe(KISMET_EXPOSURE_LEAD);
    expect(exposureLead(postureRef)).toBe(EXPOSURE_LEAD);
    // A side-by-side report shares one lead: Kismet only when every side is Kismet.
    expect(exposureLead(postureKismet, postureKismet)).toBe(KISMET_EXPOSURE_LEAD);
    expect(exposureLead(postureKismet, postureRef)).toBe(EXPOSURE_LEAD);
  });

  it("the downgrade, legacy, PMF and captured arms use the Kismet sentences", () => {
    expect(downgradeCard(postureKismet).notes).toContain(KISMET_DOWNGRADE_NOTE);
    expect(legacyCard(postureKismet).notes).toContain(KISMET_LEGACY_NOTE);
    expect(pmfCard(postureKismetPreV3).notParsed?.text).toBe(KISMET_PMF_NOT_PARSED);
    expect(capturedCard(postureKismet, LIVE).notParsed?.text).toBe(KISMET_CAPTURED_NA);
  });

  it("the airodump worst-case note is not shown on a Kismet session, even with the zero row", () => {
    expect(postureKismet.broken.rows.some((r) => r.key === "wpa_no_cipher")).toBe(true);
    expect(brokenCard(postureKismet).notes.join(" ")).not.toContain("airodump");
    expect(brokenCard(posturePre71).notes.join(" ")).toContain("airodump recorded");
  });

  it("the Kismet states card uses the native-placement wording (24-15 addendum)", () => {
    const card = statesCard(postureKismet);
    expect(card.denominator).toBe(
      `Every one of the ${count(postureKismet.aps)} access points in this session, by where its position falls (Kismet's strongest-signal fix; its accuracy is unknown). An access point without a position is counted on its own row, never placed in the nearest state.`,
    );
    // plan 26-12: the geo verdict now uses the cross-check radius (XCK-03 supersedes D-571's no-radius note)
    expect(card.notes).toEqual([
      "States are decided offline against the Census boundary file bundled with PROWL, from each access point's native Kismet position and a small tolerance, widened by the access point's track cross-check radius: how far Kismet's fixes sat from the independent track recorder, never less than 1 m. The line above lists the states the GPS track itself crossed.",
    ]);
    // With a route the line is the true "States on the GPS track" arm, unchanged.
    expect(card.context).toEqual(trackStatesLine(postureKismet.states.track_states));
  });

  it("a Kismet session with no GPS route does not claim its networks are unplaced", () => {
    const ctx = statesCard(postureKismetNoRoute).context;
    expect(ctx?.kind).toBe("no_track");
    expect(ctx?.glyph).toBe("\u2298");
    expect(ctx?.prefix).toBe("no GPS route was ingested, so the line lists no states");
    expect(ctx?.title).toBe(
      "No GPS route was ingested for this session, so there is no track to list states for. Access points Kismet placed natively are still attributed to a state.",
    );
  });

  // FE-CR-01 (24-26): the locked no-route note and the defensive no_track row copy.
  // plan 26-12: the geo verdict now uses the cross-check radius (XCK-03 supersedes D-571's no-radius note)
  const LOCKED_NOTE_NO_ROUTE =
    "States are decided offline against the Census boundary file bundled with PROWL, from each access point's native Kismet position and a small tolerance, widened by the 1 m floor radius. No GPS route was ingested, so no position was cross-checked against a track and the line above lists no states.";
  const LOCKED_NO_TRACK_ROW_LABEL = "Not attributed: no state was served for these access points";
  const LOCKED_NO_TRACK_ROW_TITLE =
    "No state was served for these access points. Kismet places an access point at its own GPS fix, not from a GPS route, so a missing route does not mean it was not placed. Every access point is still counted on the other cards.";

  it("the FE-CR-01 constants are the locked copy", () => {
    expect(KISMET_STATES_NOTE_NO_ROUTE).toBe(LOCKED_NOTE_NO_ROUTE);
    expect(KISMET_NO_TRACK_ROW_LABEL).toBe(LOCKED_NO_TRACK_ROW_LABEL);
    expect(KISMET_NO_TRACK_ROW_TITLE).toBe(LOCKED_NO_TRACK_ROW_TITLE);
  });

  it("a Kismet card that still receives a no_track row never says no access point was placed (FE-CR-01)", () => {
    const card = statesCard({ ...postureKismet, states: postureTrackless.states });
    const row = card.rows.find((r) => r.key === "no_track");
    expect(row?.label).toBe(LOCKED_NO_TRACK_ROW_LABEL);
    expect(row?.title).toBe(LOCKED_NO_TRACK_ROW_TITLE);
    const text = JSON.stringify(card);
    expect(text).not.toContain("PROWL places no access point");
    expect(text).not.toContain("this session has no GPS track");
    expect(card.notes).toEqual([LOCKED_NOTE_NO_ROUTE]);
  });

  it("a Kismet card with a route keeps KISMET_STATES_NOTE (FE-CR-01)", () => {
    expect(statesCard(postureKismet).notes).toEqual([KISMET_STATES_NOTE]);
    // plan 26-12: the geo verdict now uses the cross-check radius (XCK-03 supersedes D-571's no-radius note)
    expect(KISMET_STATES_NOTE).toBe(
      "States are decided offline against the Census boundary file bundled with PROWL, from each access point's native Kismet position and a small tolerance, widened by the access point's track cross-check radius: how far Kismet's fixes sat from the independent track recorder, never less than 1 m. The line above lists the states the GPS track itself crossed.",
    );
  });

  it("the Kismet states notes name the floor from the twin and use no forbidden word (plan 26-12)", () => {
    for (const note of [KISMET_STATES_NOTE, KISMET_STATES_NOTE_NO_ROUTE]) {
      expect(note).toContain(`${CROSSCHECK_FLOOR_M} m`);
      expect(note).not.toContain("records no error radius");
      const lowered = note.toLowerCase();
      for (const word of ["accuracy", "accurate", "gps error", "precise", "precision", "safe", "wrong"]) {
        expect(lowered).not.toContain(word);
      }
      expect(note).not.toMatch(/\b(?:D-\d+|phase \d+|plan \d+)/i);
    }
  });

  it("the airodump no_track row and note are unchanged (FE-CR-01)", () => {
    const card = statesCard(postureTrackless);
    const row = card.rows.find((r) => r.key === "no_track");
    expect(row?.label).toBe("Not located: this session has no GPS track");
    expect(row?.title).toBe(
      "This session has no GPS track, so PROWL places no access point in it and attributes no state. Every access point is still counted on the other cards.",
    );
    expect(card.notes).toEqual([
      "States are decided offline against the Census boundary file bundled with PROWL, from each access point's estimated position and its error radius. The line above lists the states the GPS track itself crossed.",
    ]);
  });

  it("the airodump states card is unchanged (24-15 addendum)", () => {
    const card = statesCard(postureTrackless);
    expect(card.denominator).toContain("by where its estimated position falls.");
    expect(card.notes[0]).toContain("from each access point's estimated position and its error radius.");
    expect(card.context?.prefix).toBe("no GPS track, so no state is attributed");
  });

  it("the Kismet not_placed row carries the D-598 label and title, never the GPS track", () => {
    const row = statesCard(postureKismet).rows.find((r) => r.key === "not_placed");
    expect(row?.label).toBe("Not located: Kismet recorded no strongest-signal fix");
    expect(row?.title).toBe(
      "Kismet recorded no strongest-signal fix for these access points, so there is no position to attribute. Their packets are not used to place them.",
    );
    expect(KISMET_NOT_PLACED_LABEL).toBe(row?.label);
    expect(KISMET_NOT_PLACED_TITLE).toBe(row?.title);
    expect(`${row?.label} ${row?.title}`).not.toContain("GPS track");
  });

  it("the airodump not_placed row is unchanged", () => {
    const row = statesCard(postureRef).rows.find((r) => r.key === "not_placed");
    expect(row?.label).toBe("Not located: sighted, not placed on the GPS track");
  });

  it("no Kismet-session sentence names airodump or a CSV summary", () => {
    const views = [
      ...KEYS.map((k) => cardCopy(k, postureKismet, LIVE)),
      capturedCard(postureKismet, LIVE),
    ];
    const words = JSON.stringify([
      views,
      notParsedNotice(postureKismet),
      exposureLead(postureKismet),
    ]);
    expect(views.length).toBe(KEYS.length + 1);
    expect(words).not.toMatch(/airodump|CSV|Phase [0-9]/i);
  });
});

describe("one PMF vocabulary on card 7 (D-608, D-630)", () => {
  it("PMF_LABEL carries the shared labels", () => {
    expect(PMF_LABEL).toEqual({
      required: "Required",
      capable: "Capable, not required",
      absent: "Not offered",
      malformed: "Required without capable (malformed)",
      undecoded: "RSN element present, PMF bits not decoded",
      no_rsn_element: "Unknown: beacon had no RSN element",
      no_beacon: "Unknown: no beacon parsed for this access point",
    });
  });

  const kismet = pmfCard(postureKismet);

  it("a Kismet card read with PMF: denominator, columns, Kismet row labels and basis note", () => {
    expect(kismet.notParsed).toBeNull();
    expect(kismet.denominator).toBe(
      "Counted among the 2,981 access points whose Kismet SSID record shows RSN in this " +
        "session, which are 80.5% of the 3,705. The rest are listed as unknown, never as " +
        "not offered.",
    );
    expect(kismet.columns.map((c) => c.label)).toEqual([
      "PMF",
      "Access points",
      "% of RSN networks",
      "% of all",
    ]);
    expect(kismet.rows.map((r) => r.label)).toEqual([
      "Required",
      "Capable, not required",
      "Not offered",
      "Required without capable (malformed)",
      "RSN element present, PMF bits not decoded",
      "Unknown: Kismet's SSID record shows no RSN",
      "Unknown: Kismet kept no advertised SSID record",
    ]);
    expect(kismet.notes[0]).toBe(
      "These figures come from Kismet's advertised SSID record for each access point (its " +
        "MFP required and supported flags), not from a beacon. Open, WEP and WPA1-only " +
        "networks carry no PMF, so they are listed as unknown rather than counted as not " +
        "offered.",
    );
    expect(kismet.notes.join(" ")).not.toMatch(/beacon had|beacon carried/);
  });

  it("a Kismet card read before PROWL read PMF is the not-read paragraph, never a zero", () => {
    const card = pmfCard(postureKismetPreV3);
    expect(card.rows).toEqual([]);
    expect(card.notParsed).toEqual({
      title: "PMF not read for this session",
      text:
        "This Kismet session was ingested before PROWL read PMF from Kismet, so PMF is " +
        "unknown for every access point here, not zero. Re-ingest it with --replace to read it.",
    });
  });

  it("the arm is chosen by the served source, not by the collector alone", () => {
    const airodumpLike = { ...postureKismet, pmf: { ...postureKismet.pmf, source: "beacon" } };
    expect(pmfCard(airodumpLike).columns[2].label).toBe("% of RSN beacons");
  });

  it("the Kismet posture notice on a session read with PMF names the SSID record", () => {
    expect(KISMET_PMF_NOTICE).toBe(
      "This is a Kismet session, so every verdict here comes from Kismet's security record " +
        "for each network, and PMF comes from its advertised SSID record. Key-exchange frames " +
        "are not part of a Kismet capture, so the captured-frame card reads n/a.",
    );
  });

  it("the Kismet captured-frame card reads n/a (not captured by Kismet), keyed on the collector", () => {
    const card = capturedCard(postureKismet, LIVE);
    expect(postureKismet.captured.state).toBe("not_parsed");
    expect(card.notParsed).toEqual({
      title: "n/a (not captured by Kismet)",
      lead: notCapturedText("kismet"),
      text:
        "Key-exchange frames are not part of a Kismet capture, so this card does not apply " +
        "to a Kismet session. It is not a zero.",
    });
    // airodump keeps the not-parsed paragraph, with no lead
    const air = capturedCard(posturePre71, LIVE);
    expect(air.notParsed?.title).toBe("capture frames not parsed for this session");
    expect(air.notParsed).not.toHaveProperty("lead");
  });

  it("no card-7 or captured-frame Kismet string carries a phase number or decision id", () => {
    const all = JSON.stringify([kismet, pmfCard(postureKismetPreV3), capturedCard(postureKismet, LIVE)]);
    expect(all).not.toMatch(/\bD-\d+|\bphase \d|\bsafe\b|\bsecure\b|\bweak\b|\bstrong\b/i);
  });
});
