import { describe, expect, it } from "vitest";

import * as mapModule from "./map.ts";
import {
  CLUSTER_LEAD,
  CLUSTER_TIER_ROW,
  clusterNote,
  BAND_6_VALUE,
  BAND_TERM,
  NO_READING_SUFFIX,
  NULL_BAND_TEXT,
  NULL_BAND_TITLE,
  NULL_POWER_TEXT,
  NULL_POWER_TITLE,
  NULL_SECURITY_TEXT,
  POWER_TERM,
  SECURITY_TERM,
  powerValue,
  HIDE_SELF_LABEL,
  HIDE_SELF_TITLE,
  LENS_GROUP_LABEL,
  LEGEND_TOGGLE,
  SIGNAL_NOTE,
  WHOLE_SESSION_LABEL,
  hiddenSelfLine,
  lensButtonLabel,
  lensRow,
  lensSectionLabel,
  vendorNote,
  noticeNotConfigured,
  noticeTilesFailed,
  stackPopupNote,
  legendRow,
  legendSentence,
  fixesBody,
  noTrackBody,
  NO_TRACK_LINE_HEADING,
  NOTICE_STALE,
  positionsLine,
  stackHeading,
  stackLinkSuffix,
  stackRegionLabel,
  trackRow,
} from "./map.ts";
import type { LegendRowKind } from "./map.ts";
import { NATIVE_GLYPH } from "./networkDetail.ts";
import type { Lens, LensKey } from "../map/lens.ts";

const LENS_LIST: Lens[] = ["security", "band", "vendor", "signal"];
const LENS_KEYS: Record<Lens, LensKey[]> = {
  security: ["wep", "open", "wpa", "wpa2", "wpa3", "wpa3_transition", "enterprise", "unknown", "none"],
  band: ["2.4", "5", "6", "unknown"],
  vendor: ["v0", "v1", "v7", "other", "rand", "none"],
  signal: ["s1", "s2", "s3", "s4", "s5", "none"],
};

const join = (s: { text: string }[]) => s.map((x) => x.text).join("");

describe("positionsLine", () => {
  it("renders figures mono with plain words between", () => {
    expect(positionsLine(3426, 1194)).toEqual([
      { text: "3,426", mono: true },
      { text: " networks on the map at ", mono: false },
      { text: "1,194", mono: true },
      { text: " positions", mono: false },
    ]);
  });
  it("uses singulars and zeros", () => {
    expect(join(positionsLine(1, 1))).toBe("1 network on the map at 1 position");
    expect(join(positionsLine(0, 0))).toBe("0 networks on the map at 0 positions");
  });
});

import { CROSSCHECK_FLOOR_M } from "./crossCheck.ts";

describe("legendRow", () => {
  it("measured", () => {
    expect(legendRow("measured", 3373)).toEqual({
      fig: "3,373",
      glyph: null,
      text: "measured, placed from a GPS track fix",
      title: "est_method: strongest_sighting. Placed at its strongest sighting from a GPS track fix.",
    });
  });
  it("interpolated", () => {
    expect(legendRow("interpolated", 53)).toEqual({
      fig: "53",
      glyph: null,
      text: "interpolated across a GPS gap, drawn with its error radius",
      title:
        "est_method: strongest_interp. Placed by gated interpolation across a GPS gap. The faint circle is drawn at the served error radius in metres.",
    });
  });
  it("other", () => {
    const r = legendRow("other", 2);
    expect(r.text).toBe("placed by a method this version does not recognise, drawn as a ring");
    expect(r.title).toBeNull();
  });
  it("unpositioned has a singular", () => {
    expect(legendRow("unpositioned", 255).text).toBe("networks have no position (not on the map)");
    expect(legendRow("unpositioned", 1).text).toBe("network has no position (not on the map)");
  });
  it("unplaced sightings has a singular", () => {
    expect(legendRow("unplaced-sightings", 1382)).toMatchObject({
      fig: "1,382",
      text: "sightings could not be placed",
    });
    expect(legendRow("unplaced-sightings", 1).text).toBe("sighting could not be placed");
  });
  it("ambiguous has a singular and a title", () => {
    const r = legendRow("ambiguous", 0);
    expect(r.fig).toBe("0");
    expect(r.text).toBe("networks not placed because their position error is ambiguous");
    expect(r.title).toBe(
      "These networks have an interpolated position whose error radius cannot be derived uniquely, so PROWL does not place them rather than guess a radius.",
    );
    expect(legendRow("ambiguous", 1).text).toBe(
      "network not placed because its position error is ambiguous",
    );
  });
  it("native (D-570): its glyph, text and title", () => {
    expect(legendRow("native", 4356)).toEqual({
      fig: "4,356",
      glyph: String.fromCodePoint(0x25c6),
      text: "native, placed at Kismet's own GPS fix",
      title:
        "est_method: native_peak. Placed at Kismet's own GPS fix for the device's strongest packet. Its error radius comes from the track cross-check, never below 1 m, and is given as text; no circle is drawn.",
    });
    expect(legendRow("native", 4356).glyph).toBe(NATIVE_GLYPH);
  });
  it("native title names the served floor (XCK-03), falling back to the twin when none is served", () => {
    expect(legendRow("native", 3, null, 2).title).toContain("never below 2 m,");
    expect(legendRow("native", 3, null, null).title).toContain(`never below ${CROSSCHECK_FLOOR_M} m,`);
    expect(legendRow("native", 3, null, 2).text).toBe("native, placed at Kismet's own GPS fix");
    expect(legendRow("measured", 3, null, 2)).toEqual(legendRow("measured", 3));
    expect(legendRow("native", 3, null, 2).title).not.toMatch(/accuracy|accurate|GPS error|precision/i);
  });
  it("every other kind has no glyph", () => {
    const kinds: LegendRowKind[] = ["measured", "interpolated", "other", "unpositioned", "unplaced-sightings", "ambiguous"];
    for (const k of kinds) expect(legendRow(k, 2).glyph, k).toBeNull();
  });
  it("legendSentence drops the glyph where it is read aloud", () => {
    expect(legendSentence("native", 4356)).toBe("4,356 native, placed at Kismet's own GPS fix.");
    expect(legendSentence("native", 4356)).not.toContain(String.fromCodePoint(0x25c6));
  });
  it("D-598: the unplaced row follows the collector family", () => {
    expect(legendRow("unplaced-sightings", 1, "kismet").text).toBe("logged packet could not be placed");
    expect(legendRow("unplaced-sightings", 5, "kismet").text).toBe("logged packets could not be placed");
    expect(legendRow("unplaced-sightings", 5, "mixed").text).toBe(
      "sightings or logged packets could not be placed",
    );
    expect(legendRow("unplaced-sightings", 1, "mixed").text).toBe(
      "sighting or logged packet could not be placed",
    );
    for (const n of [0, 1, 5, 1382]) {
      expect(legendRow("unplaced-sightings", n, "airodump")).toEqual(legendRow("unplaced-sightings", n));
      expect(legendRow("unplaced-sightings", n, null)).toEqual(legendRow("unplaced-sightings", n));
    }
    expect(legendRow("unplaced-sightings", 5, "airodump").text).toBe("sightings could not be placed");
    expect(legendSentence("unplaced-sightings", 5, "kismet")).toBe("5 logged packets could not be placed.");
    expect(legendSentence("unplaced-sightings", 5, "airodump")).toBe("5 sightings could not be placed.");
  });
  it("the family reaches only the unplaced row", () => {
    const kinds: LegendRowKind[] = ["measured", "interpolated", "native", "other", "unpositioned", "ambiguous"];
    for (const k of kinds) {
      for (const f of ["airodump", "kismet", "mixed", null] as const) {
        expect(legendRow(k, 3, f), `${k} ${f}`).toEqual(legendRow(k, 3));
      }
    }
  });
  it("keeps networks and sightings in distinct sentences", () => {
    expect(legendSentence("unpositioned", 3)).not.toBe(legendSentence("unplaced-sightings", 3));
  });
});

describe("other builders", () => {
  it("trackRow", () => {
    expect(trackRow(8).text).toBe("GPS track, 8 segments, not joined across gaps");
    expect(trackRow(1).text).toBe("GPS track, 1 segment, not joined across gaps");
  });
  it("stack copy", () => {
    expect(stackHeading(37)).toBe("37 networks at this position");
    expect(stackRegionLabel(37)).toBe("37 networks at this position, scrolls");
    expect(stackLinkSuffix(3, 37)).toBe(" (network 3 of 37)");
  });
  it("noTrackBody", () => {
    const lead = "PROWL places networks only from a session's GPS track, so nothing in this session can be drawn on a map. ";
    const tail = " The network table still lists every network heard.";
    expect(noTrackBody(3, 4, 2)).toBe(
      `${lead}3 networks have no position (not on the map). 4 sightings could not be placed. 2 networks not placed because their position error is ambiguous.${tail}`,
    );
    expect(noTrackBody(0, 0, 0)).not.toContain("networks not placed");
    expect(noTrackBody(0, 0, 0)).toBe(
      `${lead}0 networks have no position (not on the map). 0 sightings could not be placed.${tail}`,
    );
    expect(noTrackBody(3, 4, 2)).toContain("2 networks not placed because their position error is ambiguous.");
    expect(noTrackBody(1, 1, 1)).toBe(
      `${lead}1 network has no position (not on the map). 1 sighting could not be placed. 1 network not placed because its position error is ambiguous.${tail}`,
    );
  });
  it("fixesBody and the line heading", () => {
    expect(NO_TRACK_LINE_HEADING).toBe("No GPS track line could be drawn for this session");
    expect(fixesBody(5, 0, 0, 2)).toBe(
      "This session recorded 5 GPS fixes, but each one is cut off from the next by a gap, so they form no track line and no network could be placed from them. 0 networks have no position (not on the map). 0 sightings could not be placed. 2 networks not placed because their position error is ambiguous. The network table still lists every network heard.",
    );
    expect(
      fixesBody(1, 0, 0, 0).startsWith(
        "This session recorded 1 GPS fix, but a single fix forms no track line, so no network could be placed from it.",
      ),
    ).toBe(true);
    expect(fixesBody(1234, 0, 0, 0)).toContain("1,234 GPS fixes");
  });
  it("tile notices by family (NAT-01): airodump is today's text byte for byte", () => {
    expect(noticeNotConfigured("airodump")).toBe(
      "Base map tiles are not configured, so the map is drawn on a plain background. Positions come from the GPS track and are unaffected. To show street tiles, set VITE_CARTO_API_KEY in frontend/.env.local and rebuild, as the README describes.",
    );
    expect(noticeTilesFailed("airodump")).toBe(
      "Base map tiles could not be loaded. They need a network connection. Positions come from the GPS track and are unaffected.",
    );
    expect(noticeNotConfigured(null)).toBe(noticeNotConfigured("airodump"));
    expect(noticeTilesFailed(null)).toBe(noticeTilesFailed("airodump"));
    const swap = (s: string, to: string) =>
      s.replace("Positions come from the GPS track and are unaffected.", to);
    const K = "Positions come from Kismet's own GPS fixes and are unaffected.";
    const M = "Positions come from the GPS track and Kismet's own GPS fixes and are unaffected.";
    expect(noticeNotConfigured("kismet")).toBe(swap(noticeNotConfigured("airodump"), K));
    expect(noticeTilesFailed("kismet")).toBe(swap(noticeTilesFailed("airodump"), K));
    expect(noticeNotConfigured("mixed")).toBe(swap(noticeNotConfigured("airodump"), M));
    expect(noticeTilesFailed("mixed")).toBe(swap(noticeTilesFailed("airodump"), M));
    expect(noticeTilesFailed("kismet")).toBe(
      "Base map tiles could not be loaded. They need a network connection. Positions come from Kismet's own GPS fixes and are unaffected.",
    );
    for (const s of [noticeNotConfigured("kismet"), noticeTilesFailed("kismet")]) {
      expect(s).not.toContain("GPS track");
    }
  });
  it("stackPopupNote by family", () => {
    expect(stackPopupNote("airodump")).toBe("All were placed at this same position from the GPS track.");
    expect(stackPopupNote(null)).toBe(stackPopupNote("airodump"));
    expect(stackPopupNote("kismet")).toBe("All were placed at this same position from Kismet's own GPS fix.");
    expect(stackPopupNote("mixed")).toBe(
      "All were placed at this same position from the GPS track or Kismet's own GPS fixes.",
    );
  });
  it("Kismet no-route copy (Pitfall 4; operator decision 2026-10-17)", () => {
    expect(mapModule.KISMET_NO_ROUTE_NOTE).toBe(
      "No GPS route was ingested for this session, so no track line is drawn. Kismet's own GPS fixes place its networks.",
    );
    expect(mapModule.KISMET_NO_ROUTE_EMPTY_BODY).toBe(
      "No GPS route was ingested and Kismet recorded no GPS fix for any network in this session, so there is nothing to place on the map.",
    );
  });
  it("fixesBody: Kismet lead and logged-packets wording; airodump and null unchanged (D-598, FE-WR-02)", () => {
    for (const f of ["airodump", null] as const) {
      expect(fixesBody(5, 0, 3, 2, f)).toBe(fixesBody(5, 0, 3, 2));
      expect(fixesBody(1, 0, 1, 0, f)).toBe(fixesBody(1, 0, 1, 0));
    }
    expect(fixesBody(5, 0, 3, 2)).toContain("3 sightings could not be placed.");
    expect(fixesBody(1, 0, 1, 0)).toBe(
      "This session recorded 1 GPS fix, but a single fix forms no track line, so no network could be placed from it. 0 networks have no position (not on the map). 1 sighting could not be placed. 0 networks not placed because their position error is ambiguous. The network table still lists every network heard.",
    );
    expect(fixesBody(5, 0, 3, 2, "kismet")).toBe(
      "This session recorded 5 GPS fixes, but they form no track line, and Kismet recorded no GPS fix for any network, so there is nothing to place on the map. 0 networks have no position (not on the map). 3 logged packets could not be placed. 2 networks not placed because their position error is ambiguous. The network table still lists every network heard.",
    );
    expect(
      fixesBody(1, 0, 1, 0, "kismet").startsWith(
        "This session recorded 1 GPS fix, which forms no track line, and Kismet recorded no GPS fix for any network, so there is nothing to place on the map.",
      ),
    ).toBe(true);
    expect(fixesBody(1, 0, 1, 0, "kismet")).toContain("1 logged packet could not be placed.");
    for (const n of [1, 5]) {
      const k = fixesBody(n, 0, n, 0, "kismet");
      expect(k).not.toContain("could be placed from them");
      expect(k).not.toContain("could be placed from it");
    }
  });
  it("NOTICE_STALE", () => {
    expect(NOTICE_STALE).toBe(
      "PROWL could not reach its server to refresh this map, so it shows the copy loaded earlier. Reload the page once the server is running again.",
    );
  });
  it("constants", () => {
    expect(LEGEND_TOGGLE).toBe("Legend");
    expect(mapModule.NULL_VENDOR_TEXT).toBe(" no match in the offline vendor table");
    expect(mapModule.MAP_ARIA_LABEL).toBe("Route map. Arrow keys pan, plus and minus zoom.");
  });
});

describe("lens copy", () => {
  it("toolbar and section labels", () => {
    expect(LENS_GROUP_LABEL).toBe("Colour by");
    expect(LENS_LIST.map(lensButtonLabel)).toEqual(["Security", "Band", "Vendor", "Signal"]);
    expect(LENS_LIST.map(lensSectionLabel)).toEqual([
      "Colour by security",
      "Colour by band",
      "Colour by vendor",
      "Colour by signal",
    ]);
  });
  it("hide-self and notes", () => {
    expect(HIDE_SELF_LABEL).toBe("Hide my own APs");
    expect(HIDE_SELF_TITLE).toBe(
      "Hides APs the collector recorded as its own kit. When shown, their popup entries still carry the self tag.",
    );
    expect(SIGNAL_NOTE).toBe(
      "Best power heard for each network, in fixed bands that are the same for every session.",
    );
    expect(WHOLE_SESSION_LABEL).toBe("Whole-session counts, self networks included");
  });
  it("vendorNote arms", () => {
    expect(vendorNote(8)).toBe(
      "The 8 vendors with the most placed networks in this session each get a colour. Randomized MACs are never ranked.",
    );
    expect(vendorNote(2)).toContain("The 2 vendors");
    expect(vendorNote(1)).toBe(
      "The vendor with the most placed networks in this session gets a colour. Randomized MACs are never ranked.",
    );
    expect(vendorNote(0)).toBe(
      "No named vendor has a placed network in this session. Randomized MACs are never ranked.",
    );
  });
  it("lensRow security", () => {
    expect(lensRow("security", "wep", 3)).toEqual({ fig: "3", text: "WEP", title: "security_class: wep" });
    expect(lensRow("security", "wpa3_transition", 1).text).toBe("WPA3-transition");
    expect(lensRow("security", "none", 1)).toEqual({
      fig: "1",
      text: "No security class recorded",
      title: "no security class is recorded for these networks",
    });
    expect(lensRow("security", "wpa2", 2270).fig).toBe("2,270");
    for (const k of LENS_KEYS.security) {
      expect(lensRow("security", k, 1).text).not.toMatch(/[✕!]/);
    }
  });
  it("lensRow band", () => {
    expect(lensRow("band", "2.4", 1)).toMatchObject({ text: "2.4 GHz", title: "band: 2.4" });
    expect(lensRow("band", "5", 1).text).toBe("5 GHz");
    expect(lensRow("band", "6", 2)).toMatchObject({ fig: "2", text: "6 GHz", title: "band: 6" });
    expect(lensRow("band", "unknown", 1)).toMatchObject({ text: "Unknown", title: "band: unknown" });
  });
  it("lensRow vendor: the name is text, the title is null", () => {
    expect(lensRow("vendor", "v0", 279, "Acme Networks")).toEqual({
      fig: "279",
      text: "Acme Networks",
      title: null,
    });
    expect(lensRow("vendor", "other", 1)).toMatchObject({
      text: "Other vendors",
      title: "Named vendors outside this session's most common, all drawn in one colour.",
    });
    expect(lensRow("vendor", "rand", 1)).toMatchObject({
      text: "Randomized (locally administered)",
      title: "Locally administered (randomized) MACs. PROWL never looks up a vendor for these.",
    });
    expect(lensRow("vendor", "none", 1)).toMatchObject({
      text: "No vendor match",
      title: mapModule.NULL_VENDOR_TITLE,
    });
  });
  it("lensRow signal", () => {
    expect(
      (["s5", "s4", "s3", "s2", "s1"] as const).map((k) => lensRow("signal", k, 1).text),
    ).toEqual([
      "-60 dBm or stronger",
      "-61 to -70 dBm",
      "-71 to -80 dBm",
      "-81 to -90 dBm",
      "Weaker than -90 dBm",
    ]);
    expect(lensRow("signal", "s3", 1).title).toBeNull();
    expect(lensRow("signal", "none", 1)).toMatchObject({
      text: "No reading",
      title: "No power reading was recorded, or the capture reported -1 dBm, which means no reading.",
    });
  });
  it("hiddenSelfLine", () => {
    expect(hiddenSelfLine(8)).toEqual([
      { text: "8", mono: true },
      { text: " self networks hidden and left out of the counts below", mono: false },
    ]);
    expect(hiddenSelfLine(1)[1].text).toBe(" self network hidden and left out of the counts below");
    expect(hiddenSelfLine(0)[0].text).toBe("0");
  });
});

describe("cluster copy", () => {
  it("lead, tier row and description", () => {
    expect(CLUSTER_LEAD).toBe(
      "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in.",
    );
    expect(CLUSTER_TIER_ROW).toBe(
      "A dashed cluster outline means at least one position inside is estimated; solid means all were measured or native.",
    );
    expect(mapModule.MAP_DESCRIPTION).toBe(
      "Markers and clusters respond only to a click or tap and cannot be reached with the keyboard. Every network on this map is also listed in the network table.",
    );
  });
  it("clusterNote per lens", () => {
    expect(clusterNote("security")).toBe(
      "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in. Each takes the most severe class inside it, in the order above, never the most common. A WEP or Open cluster also shows its glyph.",
    );
    expect(clusterNote("band")).toBe(
      "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in. Each takes the colour of its band, or is striped, one stripe per band, when it holds more than one band.",
    );
    expect(clusterNote("vendor")).toBe(
      "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in. Each takes the colour of its row above when all its networks share one row, and has an uncoloured ring when they mix rows.",
    );
    expect(clusterNote("signal")).toBe(
      "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in. Each takes the colour of its network with the best power reading. No reading ranks lowest.",
    );
  });
  it("every note starts with the lead and a space", () => {
    for (const lens of LENS_LIST) expect(clusterNote(lens).startsWith(`${CLUSTER_LEAD} `)).toBe(true);
  });
});

describe("popup lens-fact copy", () => {
  it("terms and null renderings", () => {
    expect([SECURITY_TERM, BAND_TERM, POWER_TERM]).toEqual(["Security", "Band", "Power"]);
    expect(NO_READING_SUFFIX).toBe(" (counted as no reading)");
    expect(NULL_POWER_TITLE).toBe("no power reading was recorded");
    expect(NULL_POWER_TEXT).toBe(" no reading recorded");
    expect(NULL_BAND_TITLE).toBe("no band is recorded for this network");
    expect(NULL_BAND_TEXT).toBe(" no band recorded");
    expect(NULL_SECURITY_TEXT).toBe(" no security class recorded");
    expect(BAND_6_VALUE).toBe("6 GHz");
  });
  it("powerValue", () => {
    expect(powerValue(-74)).toBe("-74 dBm");
    expect(powerValue(-1)).toBe("-1 dBm");
    expect(powerValue(-34)).toBe("-34 dBm");
  });
  it("powerValue equals the table form for every integer in -120..0", () => {
    for (let p = -120; p <= 0; p++) expect(powerValue(p)).toBe(`${p} dBm`);
  });
});

const BANNED =
  /\bexact|\bprecise|\baccurate|GPS position of the network|located at|airodump|approximate|\bsecure\b|\bsafe\b|Oops|!|—|\bD-\d/i;

function stringsOf(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) for (const v of value) stringsOf(v, out);
  else if (value !== null && typeof value === "object") {
    for (const v of Object.values(value)) stringsOf(v, out);
  }
  return out;
}

const violations = (texts: string[]) => texts.filter((t) => BANNED.test(t));

function allStrings(): string[] {
  const texts = stringsOf(Object.values(mapModule).filter((v) => typeof v === "string"));
  const kinds: LegendRowKind[] = [
    "measured",
    "interpolated",
    "native",
    "other",
    "unpositioned",
    "unplaced-sightings",
    "ambiguous",
  ];
  for (const n of [0, 1, 2, 53, 1194, 1382, 3426]) {
    for (const k of kinds) {
      for (const f of ["airodump", "kismet", "mixed", null] as const) {
        stringsOf(legendRow(k, n, f), texts);
        stringsOf(legendRow(k, n, f, 2), texts);
        texts.push(legendSentence(k, n, f));
      }
    }
    stringsOf(positionsLine(n, n), texts);
    stringsOf(trackRow(n), texts);
    texts.push(stackHeading(n), stackRegionLabel(n), stackLinkSuffix(1, n), noTrackBody(n, n, n), fixesBody(n, n, n, n));
    texts.push(fixesBody(n, n, n, n, "kismet"));
  }
  for (const lens of LENS_LIST) {
    texts.push(lensButtonLabel(lens), lensSectionLabel(lens), clusterNote(lens));
    for (const key of LENS_KEYS[lens]) {
      for (const n of [0, 1, 2, 53, 1194, 1382, 3426]) {
        stringsOf(lensRow(lens, key, n, "Synthetic Vendor"), texts);
      }
    }
  }
  for (const f of ["airodump", "kismet", "mixed", null] as const) {
    texts.push(noticeNotConfigured(f), noticeTilesFailed(f), stackPopupNote(f));
  }
  for (const k of [0, 1, 2, 8]) texts.push(vendorNote(k));
  for (const p of [0, 1, 2, 53, 1194, 1382, 3426, -1, -74]) texts.push(powerValue(p));
  for (const n of [0, 1, 2, 53, 1194, 1382, 3426]) stringsOf(hiddenSelfLine(n), texts);
  return texts;
}

describe("banned-phrase census", () => {
  it("no map string breaks the vocabulary rules", () => {
    expect(violations(allStrings())).toEqual([]);
  });
  it("is not vacuous and catches planted phrases", () => {
    expect(allStrings().length).toBeGreaterThanOrEqual(300);
    expect(allStrings()).toContain(noticeTilesFailed("airodump"));
    expect(allStrings()).toContain(noticeNotConfigured("kismet"));
    expect(allStrings()).toContain(stackPopupNote("mixed"));
    for (const p of [
      "Positions are exact.",
      "Oops, tiles failed",
      "Tiles failed!",
      "Placed — roughly",
      "Per D-219 this row",
      "From airodump",
    ]) {
      expect(violations([p]), p).toHaveLength(1);
    }
  });
});
