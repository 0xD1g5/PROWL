import { describe, expect, it } from "vitest";

import * as copy from "./collector.ts";
import {
  FAMILY_UNKNOWN_TITLE,
  GAPS_NO_ROUTE_TITLE,
  GAPS_ROUTE_TITLE,
  META_OFFSET_UNUSABLE,
  META_WITHOUT_START,
  ALERTS_AIRODUMP_REASON,
  ALERTS_NO_TABLE_REASON,
  ALERTS_PRE_V3_REASON,
  NA,
  RESTARTS_NA_TITLE,
  alertEntry,
  alertList,
  alertSummaryValue,
  alertTitle,
  ALERTS_FIGURE_NOTE,
  denominatorSegments,
  denominatorText,
  familyLabel,
  familyTitle,
  remainderByType,
  remainderSegments,
  remainderText,
  remainderTitle,
  tierSplitTitle,
} from "./collector.ts";
import { cardHappy, cardKismet } from "../test/fixtures.ts";
import { escapeCapture } from "./captureText.ts";
import type { CardAlertItem, CardKismetAlerts, CardKismetBlock } from "../api/types.ts";

const kismet = cardKismet.kismet as CardKismetBlock;

describe("family copy", () => {
  it("labels and title", () => {
    expect(familyLabel("airodump")).toBe("airodump");
    expect(familyLabel("kismet")).toBe("Kismet");
    expect(familyTitle("kismet")).toBe(
      "Collector: Kismet. Read from the kind of capture file ingested, not from the version badge.",
    );
    expect(familyTitle("airodump")).toContain("Collector: airodump.");
  });
});

describe("denominator", () => {
  it("states the unit per collector with the figure mono", () => {
    expect(denominatorText("airodump", 18463)).toBe("of 18,463 sightings");
    expect(denominatorText("kismet", 17532)).toBe("of 17,532 logged packets");
    expect(denominatorText("airodump", 1)).toBe("of 1 sighting");
    expect(denominatorText("kismet", 1)).toBe("of 1 logged packet");
    const segs = denominatorSegments("kismet", 17532);
    expect(segs.filter((s) => s.mono).map((s) => s.text)).toEqual(["17,532"]);
  });
});

describe("tier split title", () => {
  it("names native as its own tier on airodump", () => {
    const p = {
      ...cardHappy.positioning,
      pct_track: 91.5,
      pct_interp: 0.9,
      pct_native: 0.0,
      pct_none: 7.6,
    };
    expect(tierSplitTitle(p, "airodump", null)).toBe(
      "91.5% track, 0.9% interpolated, 0.0% native, 7.6% unlocated",
    );
  });

  it("appends the placed-natively sentence on Kismet", () => {
    const t = tierSplitTitle(cardKismet.positioning, "kismet", kismet);
    expect(t).toBe(
      "0.0% track, 0.0% interpolated, 100.0% native, 0.0% unlocated. 4,356 of 4,571 APs placed natively.",
    );
    const one = tierSplitTitle(cardKismet.positioning, "kismet", {
      ...kismet,
      aps_located: 1,
      aps_total: 1,
    });
    expect(one.endsWith("1 of 1 AP placed natively.")).toBe(true);
  });
});

describe("remainder", () => {
  it("renders the descending type list", () => {
    expect(remainderText(kismet)).toBe("939 devices not ingested (752 Bridged, 187 Device)");
    const caps = remainderSegments(kismet).filter((s) => s.capture);
    expect(caps.map((s) => s.text)).toEqual(["Bridged", "Device"]);
  });

  it("singular and zero forms", () => {
    const one: CardKismetBlock = {
      ...kismet,
      remainder: [{ kismet_type: "Wi-Fi Bridged", label: "Bridged", devices: 1, reason: "r" }],
      remainder_total: 1,
    };
    expect(remainderText(one)).toBe("1 device not ingested (1 Bridged)");
    expect(remainderText({ ...kismet, remainder: [], remainder_total: 0 })).toBe(
      "0 devices not ingested",
    );
  });

  it("title carries the stored reasons", () => {
    expect(remainderTitle(kismet)).toBe(
      "Kismet logged these devices, but PROWL ingests only access points and clients. Bridged (752): wired, never transmitted. Device (187): unclassified.",
    );
  });

  it("title omits the reason clause when none is stored", () => {
    const t = remainderTitle({
      ...kismet,
      remainder: [{ kismet_type: "x", label: "Odd", devices: 4, reason: null }],
      remainder_total: 4,
    });
    expect(t.endsWith("Odd (4).")).toBe(true);
  });

  it("title escapes a hostile label and reason", () => {
    const rlo = String.fromCodePoint(0x202e);
    const t = remainderTitle({
      ...kismet,
      remainder: [{ kismet_type: "x", label: `a${rlo}b`, devices: 2, reason: `r${rlo}s` }],
      remainder_total: 2,
    });
    expect(t).not.toContain(rlo);
  });
});

describe("remainder with several reasons per type (BE-WR-04)", () => {
  // The server serves one row per (type, reason), a type's rows adjacent. The visible
  // line lists each type once with its total; the title lists every stored reason.
  const multi: CardKismetBlock = {
    ...kismet,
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
  };

  it("the visible line lists each type once with its total", () => {
    expect(remainderText(multi)).toBe("4 devices not ingested (3 AP, 1 Device)");
    const caps = remainderSegments(multi).filter((s) => s.capture);
    expect(caps.map((s) => s.text)).toEqual(["AP", "Device"]);
  });

  it("the title lists one entry per stored reason", () => {
    expect(remainderTitle(multi)).toBe(
      "Kismet logged these devices, but PROWL ingests only access points and clients. AP (2): duplicate device address. AP (1): invalid first or last seen time. Device (1): unclassified.",
    );
  });

  it("groups by kismet_type, not by label", () => {
    const sameLabel: CardKismetBlock = {
      ...kismet,
      remainder: [
        { kismet_type: "Wi-Fi Odd", label: "Odd", devices: 2, reason: "r" },
        { kismet_type: "Odd", label: "Odd", devices: 1, reason: "r" },
      ],
      remainder_total: 3,
    };
    expect(remainderText(sameLabel)).toBe("3 devices not ingested (2 Odd, 1 Odd)");
    expect(remainderByType(sameLabel.remainder)).toEqual([
      { kismet_type: "Wi-Fi Odd", label: "Odd", devices: 2 },
      { kismet_type: "Odd", label: "Odd", devices: 1 },
    ]);
  });

  it("remainderByType sums adjacent rows of one type in first-appearance order", () => {
    expect(remainderByType(multi.remainder)).toEqual([
      { kismet_type: "Wi-Fi AP", label: "AP", devices: 3 },
      { kismet_type: "Wi-Fi Device", label: "Device", devices: 1 },
    ]);
  });

  it("is a no-op on a one-reason-per-type payload", () => {
    expect(remainderByType(kismet.remainder)).toEqual([
      { kismet_type: "Wi-Fi Bridged", label: "Bridged", devices: 752 },
      { kismet_type: "Wi-Fi Device", label: "Device", devices: 187 },
    ]);
  });
});

describe("constants", () => {
  it("are the locked strings", () => {
    expect(RESTARTS_NA_TITLE).toBe("not captured by Kismet");
    expect(GAPS_ROUTE_TITLE).toBe("counted over the GPS route ingested with this capture");
    expect(GAPS_NO_ROUTE_TITLE).toBe("no GPS route was ingested for this session");
    expect(META_WITHOUT_START).toBe(
      "the .meta records no start= time, so the local start time is unknown",
    );
    expect(META_OFFSET_UNUSABLE).toBe(
      "the UTC offset could not be worked out from the .meta name and its start= time, so the local start time is unknown",
    );
    expect(NA).toBe("n/a");
    expect(FAMILY_UNKNOWN_TITLE).toBe("no collector kind recorded for this session");
  });
});

describe("Kismet alert copy (NAT-05, D-616)", () => {
  const driveC = cardKismet.kismet_alerts as CardKismetAlerts;
  const items = driveC.items as CardAlertItem[];
  const synth = (n: number): CardAlertItem[] =>
    Array.from({ length: n }, (_, i) => ({ header: `H${i}`, alert_class: "SPOOF", t: 1789172087 + i }));

  it("an entry is header, class and a UTC clock time", () => {
    expect(alertEntry(items[0])).toBe("ROOTUSER, SYSTEM, 00:14:47 UTC");
    expect(alertEntry(items[1])).toBe("NOCLIENTMFP, SPOOF, 00:17:29 UTC");
  });

  it("the list joins entries with a semicolon and a space", () => {
    expect(alertList(items)).toBe(
      "ROOTUSER, SYSTEM, 00:14:47 UTC; NOCLIENTMFP, SPOOF, 00:17:29 UTC; NOCLIENTMFP, SPOOF, 00:17:42 UTC",
    );
    expect(alertList([])).toBe("");
  });

  it("ten alerts print in full, more than ten print the first ten then 'and <m> more'", () => {
    expect(alertList(synth(10)).split("; ")).toHaveLength(10);
    expect(alertList(synth(10))).not.toContain("more");
    const eleven = alertList(synth(11));
    expect(eleven.endsWith("; and 1 more")).toBe(true);
    expect(eleven).toContain("H9,");
    expect(eleven).not.toContain("H10");
    expect(alertList(synth(25)).endsWith("; and 15 more")).toBe(true);
  });

  it("header and class are escaped exactly once", () => {
    const rlo = String.fromCodePoint(0x202e);
    const planted = { header: `A${rlo}B`, alert_class: `C${rlo}D`, t: 1789172087 };
    const entry = alertEntry(planted);
    expect(entry).not.toContain(rlo);
    expect(entry).toBe(`${escapeCapture(planted.header)}, ${escapeCapture(planted.alert_class)}, 00:14:47 UTC`);
    expect(alertList([planted])).toBe(entry);
  });

  it("the summary value is the non-system count with the system count beside it", () => {
    expect(alertSummaryValue(driveC)).toBe("2 (+1 system)");
    expect(alertSummaryValue({ ...driveC, non_system: 0, system: 0, items: [] })).toBe("0 (+0 system)");
    expect(alertSummaryValue({ ...driveC, non_system: 1234, system: 0 })).toBe("1,234 (+0 system)");
  });

  it("the n/a and unknown reasons", () => {
    expect(ALERTS_AIRODUMP_REASON).toBe("not captured by airodump");
    expect(ALERTS_PRE_V3_REASON).toBe(
      "ingested before PROWL read this from Kismet; re-ingest with --replace",
    );
    expect(ALERTS_NO_TABLE_REASON).toBe(
      "this capture has no alerts table, so Kismet's alerts were not read",
    );
  });
});

describe("alertTitle (NAT-05)", () => {
  const driveC = cardKismet.kismet_alerts as CardKismetAlerts;
  const items = driveC.items as CardAlertItem[];
  it("the drive-c card title is the UI-SPEC example", () => {
    expect(alertTitle(driveC)).toBe(
      "2 Kismet alerts (+1 system). ROOTUSER, SYSTEM, 00:14:47 UTC; NOCLIENTMFP, SPOOF, 00:17:29 UTC; NOCLIENTMFP, SPOOF, 00:17:42 UTC. System alerts describe Kismet itself, not the air, so they are not in the figure.",
    );
  });
  it("singular, and no list segment when there are no items", () => {
    expect(alertTitle({ ...driveC, non_system: 1, system: 0, items: [] })).toBe(
      `1 Kismet alert (+0 system). ${ALERTS_FIGURE_NOTE}`,
    );
  });
  it("more than ten lists ten then counts the rest", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ ...items[0]!, t: 1789172087 + i }));
    const title = alertTitle({ ...driveC, non_system: 12, system: 0, items: many });
    expect(title).toContain("UTC; and 2 more. System alerts");
    expect(title.split(";").length).toBe(11);
  });
});

describe("banned-phrase census", () => {
  it("no exported string carries a banned phrase", () => {
    const strings: string[] = [];
    for (const v of Object.values(copy)) if (typeof v === "string") strings.push(v);
    strings.push(
      familyTitle("kismet"),
      familyTitle("airodump"),
      denominatorText("kismet", 5),
      denominatorText("airodump", 5),
      tierSplitTitle(cardKismet.positioning, "kismet", kismet),
      tierSplitTitle(cardHappy.positioning, "airodump", null),
      remainderText(kismet),
      remainderTitle(kismet),
    );
    const banned = [/!/, /—/, /Phase/i, /\bD-\d+/, /exact/i, /precise/i, /accurate/i];
    for (const s of strings) for (const re of banned) expect(s, s).not.toMatch(re);
  });
});
