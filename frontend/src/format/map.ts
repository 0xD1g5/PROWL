/**
 * Every sentence the route map shows (08-UI-SPEC § The exact copy).
 *
 * Rules the census in map.test.ts enforces: every figure goes through `count()`;
 * sentence case; no exclamation mark, no em-dash aside, no decision number; no
 * sentence attributes a position to anything but the GPS track or, on a Kismet session,
 * Kismet's own GPS fix. Components lay out
 * what these return and write no copy of their own. The three links shared with the
 * posture view (view posture, view table, invalid-id heading) are imported from
 * posture.ts by consumers and never redeclared here.
 *
 * Phase 9 copy comes from 09-UI-SPEC § The exact copy. The WEP and Open glyphs come from
 * SecurityChip's `securityGlyph`, never this module, so the glyph table exists once and
 * this module stays free of the exclamation mark.
 *
 * Phase 10 cluster copy comes from 10-UI-SPEC § The exact copy.
 */

import type { Lens, LensKey } from "../map/lens.ts";
import { bandLabel, securityLabel } from "../table/vocabulary.ts";
import { count } from "./count.ts";
import { CROSSCHECK_FLOOR_M } from "./crossCheck.ts";
import { NATIVE_GLYPH } from "./networkDetail.ts";

export const MAP_ARIA_LABEL = "Route map. Arrow keys pan, plus and minus zoom.";
export const MAP_DESCRIPTION =
  "Markers and clusters respond only to a click or tap and cannot be reached with the keyboard. Every network on this map is also listed in the network table.";
export const LOADING_MAP = "Loading map";

/** The map's collector family: one session's, or a comparison's when its drives differ. */
export type MapFamily = "airodump" | "kismet" | "mixed" | null;

/**
 * NAT-01: the tile notices by family. A Kismet map never says its positions came from the
 * GPS track; null (an unknown session) keeps the airodump wording, which is today's text.
 * Every variant is written out in full so the user docs' quotes match source verbatim.
 */
export function noticeNotConfigured(kind: MapFamily): string {
  switch (kind) {
    case "kismet":
      return "Base map tiles are not configured, so the map is drawn on a plain background. Positions come from Kismet's own GPS fixes and are unaffected. To show street tiles, set VITE_CARTO_API_KEY in frontend/.env.local and rebuild, as the README describes.";
    case "mixed":
      return "Base map tiles are not configured, so the map is drawn on a plain background. Positions come from the GPS track and Kismet's own GPS fixes and are unaffected. To show street tiles, set VITE_CARTO_API_KEY in frontend/.env.local and rebuild, as the README describes.";
    case "airodump":
    case null:
      return "Base map tiles are not configured, so the map is drawn on a plain background. Positions come from the GPS track and are unaffected. To show street tiles, set VITE_CARTO_API_KEY in frontend/.env.local and rebuild, as the README describes.";
  }
}

export function noticeTilesFailed(kind: MapFamily): string {
  switch (kind) {
    case "kismet":
      return "Base map tiles could not be loaded. They need a network connection. Positions come from Kismet's own GPS fixes and are unaffected.";
    case "mixed":
      return "Base map tiles could not be loaded. They need a network connection. Positions come from the GPS track and Kismet's own GPS fixes and are unaffected.";
    case "airodump":
    case null:
      return "Base map tiles could not be loaded. They need a network connection. Positions come from the GPS track and are unaffected.";
  }
}

export const NOTICE_STALE =
  "PROWL could not reach its server to refresh this map, so it shows the copy loaded earlier. Reload the page once the server is running again.";
export const LEGEND_TOGGLE = "Legend";
export const STACK_NOTE =
  "Networks placed at the same position show as one marker. Click or tap it to list them all.";
export const PRIVACY_LINE =
  "Base map tiles are fetched from CARTO, which can see the area of the map you are viewing.";
export const MAP_INVALID_ID_BODY =
  "The session id in this address is not a number, so there is no map to show. Go back to the session list to choose a session.";
export const NO_TRACK_HEADING = "No GPS track was recorded for this session";
export const NO_TRACK_LINE_HEADING = "No GPS track line could be drawn for this session";
/**
 * Pitfall 4: a Kismet session with no ingested route (zero GPS fixes) still draws its native
 * markers; the legend says why there is no line (operator decision 2026-10-17: only when
 * the session has zero fixes, since a Kismet session's fixes come only from its route).
 */
export const KISMET_NO_ROUTE_NOTE =
  "No GPS route was ingested for this session, so no track line is drawn. Kismet's own GPS fixes place its networks.";
/** The empty-state body of a Kismet session with zero fixes and nothing placed (operator decision 2026-10-17). */
export const KISMET_NO_ROUTE_EMPTY_BODY =
  "No GPS route was ingested and Kismet recorded no GPS fix for any network in this session, so there is nothing to place on the map.";
export const VENDOR_TERM = "Vendor";
export const TIER_TERM = "Location tier";
/** Phase 25 (UI-SPEC 2d, 3c): the popup terms for the collector facts, after the tier. */
export const PMF_TERM = "PMF";
export const MOBILE_TERM = "Mobile";
export const NULL_VENDOR_TITLE = "no OUI match in the offline vendor table";
export const NULL_VENDOR_TEXT = " no match in the offline vendor table";
export const VIEW_IN_TABLE_LINK = "View in network table";

/**
 * The stacked popup's note, by the stack's family (operator decision 2026-10-17): a stack
 * whose members share one family takes that family's sentence; a stack holding both takes
 * the mixed one. null keeps the airodump wording.
 */
export function stackPopupNote(kind: MapFamily): string {
  switch (kind) {
    case "kismet":
      return "All were placed at this same position from Kismet's own GPS fix.";
    case "mixed":
      return "All were placed at this same position from the GPS track or Kismet's own GPS fixes.";
    case "airodump":
    case null:
      return "All were placed at this same position from the GPS track.";
  }
}

export interface CopySegment {
  text: string;
  mono: boolean;
}

function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

/** "{n} networks on the map at {p} positions", figures mono. */
export function positionsLine(n: number, p: number): CopySegment[] {
  return [
    { text: count(n), mono: true },
    { text: ` ${plural(n, "network", "networks")} on the map at `, mono: false },
    { text: count(p), mono: true },
    { text: ` ${plural(p, "position", "positions")}`, mono: false },
  ];
}

export type LegendRowKind =
  | "measured"
  | "interpolated"
  | "native"
  | "other"
  | "unpositioned"
  | "unplaced-sightings"
  | "ambiguous";

/** One lens row's copy (lensRow). A tier row (legendRow) adds its glyph. */
export interface LensRowCopy {
  fig: string;
  text: string;
  title: string | null;
}

/** One tier or unplaced row's copy. `glyph` is shown aria-hidden before the text; null for every row but native. */
export interface LegendRowCopy extends LensRowCopy {
  glyph: string | null;
}

function unplacedSightingsText(n: number, family: MapFamily): string {
  if (family === "kismet") {
    return plural(n, "logged packet could not be placed", "logged packets could not be placed");
  }
  if (family === "mixed") {
    return plural(
      n,
      "sighting or logged packet could not be placed",
      "sightings or logged packets could not be placed",
    );
  }
  return plural(n, "sighting could not be placed", "sightings could not be placed");
}

export function legendRow(
  kind: LegendRowKind,
  n: number,
  family: MapFamily = null,
  floorM: number | null = null,
): LegendRowCopy {
  const fig = count(n);
  switch (kind) {
    case "measured":
      return {
        fig,
        glyph: null,
        text: "measured, placed from a GPS track fix",
        title: "est_method: strongest_sighting. Placed at its strongest sighting from a GPS track fix.",
      };
    case "interpolated":
      return {
        fig,
        glyph: null,
        text: "interpolated across a GPS gap, drawn with its error radius",
        title:
          "est_method: strongest_interp. Placed by gated interpolation across a GPS gap. The faint circle is drawn at the served error radius in metres.",
      };
    case "native":
      return {
        fig,
        glyph: NATIVE_GLYPH,
        text: "native, placed at Kismet's own GPS fix",
        title:
          `est_method: native_peak. Placed at Kismet's own GPS fix for the device's strongest packet. Its error radius comes from the track cross-check, never below ${floorM ?? CROSSCHECK_FLOOR_M} m, and is given as text; no circle is drawn.`,
      };
    case "other":
      return {
        fig,
        glyph: null,
        text: "placed by a method this version does not recognise, drawn as a ring",
        title: null,
      };
    case "unpositioned":
      return {
        fig,
        glyph: null,
        text: plural(
          n,
          "network has no position (not on the map)",
          "networks have no position (not on the map)",
        ),
        title: null,
      };
    case "unplaced-sightings":
      return {
        fig,
        glyph: null,
        text: unplacedSightingsText(n, family),
        title: null,
      };
    case "ambiguous":
      return {
        fig,
        glyph: null,
        text: plural(
          n,
          "network not placed because its position error is ambiguous",
          "networks not placed because their position error is ambiguous",
        ),
        title:
          "These networks have an interpolated position whose error radius cannot be derived uniquely, so PROWL does not place them rather than guess a radius.",
      };
  }
}

export function trackRow(segments: number): { fig: ""; text: string } {
  return {
    fig: "",
    text: `GPS track, ${count(segments)} ${plural(segments, "segment", "segments")}, not joined across gaps`,
  };
}

/**
 * The row as one sentence, for contexts that read it aloud (aria-label, live region, body
 * text): the glyph is dropped, so a screen reader hears "native", never the glyph's name.
 */
export function legendSentence(
  kind: LegendRowKind,
  n: number,
  family: MapFamily = null,
  floorM: number | null = null,
): string {
  const row = legendRow(kind, n, family, floorM);
  return `${row.fig} ${row.text}.`;
}

export function stackHeading(n: number): string {
  return `${count(n)} networks at this position`;
}

export function stackRegionLabel(n: number): string {
  return `${stackHeading(n)}, scrolls`;
}

export function stackLinkSuffix(i: number, n: number): string {
  return ` (network ${count(i)} of ${count(n)})`;
}

const TABLE_TAIL = "The network table still lists every network heard.";

function unplacedSentences(
  unpositioned: number,
  sightings: number,
  ambiguous: number,
  family: MapFamily = null,
): string {
  return `${legendSentence("unpositioned", unpositioned)} ${legendSentence("unplaced-sightings", sightings, family)} ${legendSentence("ambiguous", ambiguous)}`;
}

export function noTrackBody(unpositioned: number, sightings: number, ambiguous: number): string {
  // m7 (D-781, narrowed by D-802): a zero ambiguous count contributes no sentence here.
  // unplacedSentences stays shared and byte-unchanged for fixesBody and the legend.
  const sentences = [legendSentence("unpositioned", unpositioned), legendSentence("unplaced-sightings", sightings, null)];
  if (ambiguous > 0) sentences.push(legendSentence("ambiguous", ambiguous));
  return `PROWL places networks only from a session's GPS track, so nothing in this session can be drawn on a map. ${sentences.join(" ")} ${TABLE_TAIL}`;
}

/**
 * FE-WR-02: a Kismet network is never placed from the track, so a Kismet session's
 * fixes-but-no-line lead says Kismet recorded no fix for any network (operator-locked
 * copy, 2026-10-18).
 */
function kismetFixesLead(fixes: number): string {
  return fixes === 1
    ? "This session recorded 1 GPS fix, which forms no track line, and Kismet recorded no GPS fix for any network, so there is nothing to place on the map."
    : `This session recorded ${count(fixes)} GPS fixes, but they form no track line, and Kismet recorded no GPS fix for any network, so there is nothing to place on the map.`;
}

export function fixesBody(
  fixes: number,
  unpositioned: number,
  sightings: number,
  ambiguous: number,
  family: MapFamily = null,
): string {
  const lead =
    fixes === 1
      ? "This session recorded 1 GPS fix, but a single fix forms no track line, so no network could be placed from it."
      : `This session recorded ${count(fixes)} GPS fixes, but each one is cut off from the next by a gap, so they form no track line and no network could be placed from them.`;
  return `${family === "kismet" ? kismetFixesLead(fixes) : lead} ${unplacedSentences(unpositioned, sightings, ambiguous, family)} ${TABLE_TAIL}`;
}

export const LENS_GROUP_LABEL = "Colour by";

export function lensButtonLabel(lens: Lens): string {
  switch (lens) {
    case "security":
      return "Security";
    case "band":
      return "Band";
    case "vendor":
      return "Vendor";
    case "signal":
      return "Signal";
  }
}

export function lensSectionLabel(lens: Lens): string {
  switch (lens) {
    case "security":
      return "Colour by security";
    case "band":
      return "Colour by band";
    case "vendor":
      return "Colour by vendor";
    case "signal":
      return "Colour by signal";
  }
}

export const CLUSTER_LEAD =
  "Zoomed out, nearby networks merge into numbered clusters. Click or tap one to zoom in.";
export const CLUSTER_TIER_ROW =
  "A dashed cluster outline means at least one position inside is estimated; solid means all were measured or native.";

export function clusterNote(lens: Lens): string {
  switch (lens) {
    case "security":
      return `${CLUSTER_LEAD} Each takes the most severe class inside it, in the order above, never the most common. A WEP or Open cluster also shows its glyph.`;
    case "band":
      return `${CLUSTER_LEAD} Each takes the colour of its band, or is striped, one stripe per band, when it holds more than one band.`;
    case "vendor":
      return `${CLUSTER_LEAD} Each takes the colour of its row above when all its networks share one row, and has an uncoloured ring when they mix rows.`;
    case "signal":
      return `${CLUSTER_LEAD} Each takes the colour of its network with the best power reading. No reading ranks lowest.`;
  }
}

export const HIDE_SELF_LABEL = "Hide my own APs";
export const HIDE_SELF_TITLE =
  "Hides APs the collector recorded as its own kit. When shown, their popup entries still carry the self tag.";
export const SIGNAL_NOTE =
  "Best power heard for each network, in fixed bands that are the same for every session.";
export const WHOLE_SESSION_LABEL = "Whole-session counts, self networks included";

export function vendorNote(k: number): string {
  const tail = "Randomized MACs are never ranked.";
  if (k === 0) return `No named vendor has a placed network in this session. ${tail}`;
  if (k === 1) {
    return `The vendor with the most placed networks in this session gets a colour. ${tail}`;
  }
  return `The ${count(k)} vendors with the most placed networks in this session each get a colour. ${tail}`;
}

const SIGNAL_TEXT: Record<string, string> = {
  s5: "-60 dBm or stronger",
  s4: "-61 to -70 dBm",
  s3: "-71 to -80 dBm",
  s2: "-81 to -90 dBm",
  s1: "Weaker than -90 dBm",
};

/**
 * One legend row of the lens section. A vendor name is returned only as TEXT, never in a
 * title: titles are attributes and the vendor is wire text.
 */
export function lensRow(
  lens: Lens,
  key: LensKey,
  n: number,
  vendorName?: string,
): LensRowCopy {
  const fig = count(n);
  switch (lens) {
    case "security":
      if (key === "none") {
        return {
          fig,
          text: "No security class recorded",
          title: "no security class is recorded for these networks",
        };
      }
      return { fig, text: securityLabel(key), title: `security_class: ${key}` };
    case "band":
      return { fig, text: key === "6" ? BAND_6_VALUE : bandLabel(key), title: `band: ${key}` };
    case "vendor":
      if (key === "other") {
        return {
          fig,
          text: "Other vendors",
          title: "Named vendors outside this session's most common, all drawn in one colour.",
        };
      }
      if (key === "rand") {
        return {
          fig,
          text: "Randomized (locally administered)",
          title: "Locally administered (randomized) MACs. PROWL never looks up a vendor for these.",
        };
      }
      if (key === "none") {
        return { fig, text: "No vendor match", title: NULL_VENDOR_TITLE };
      }
      return { fig, text: vendorName ?? "", title: null };
    case "signal":
      if (key === "none") {
        return {
          fig,
          text: "No reading",
          title:
            "No power reading was recorded, or the capture reported -1 dBm, which means no reading.",
        };
      }
      return { fig, text: Object.hasOwn(SIGNAL_TEXT, key) ? SIGNAL_TEXT[key] : "", title: null };
  }
}

/** "{n} self networks hidden and left out of the counts below", figure mono. */
export function hiddenSelfLine(n: number): CopySegment[] {
  return [
    { text: count(n), mono: true },
    {
      text: ` ${plural(n, "self network", "self networks")} hidden and left out of the counts below`,
      mono: false,
    },
  ];
}

export const SECURITY_TERM = "Security";
export const BAND_TERM = "Band";
export const POWER_TERM = "Power";
export const NO_READING_SUFFIX = " (counted as no reading)";
export const NULL_POWER_TITLE = "no power reading was recorded";
export const NULL_POWER_TEXT = " no reading recorded";
export const NULL_BAND_TITLE = "no band is recorded for this network";
export const NULL_BAND_TEXT = " no band recorded";
export const NULL_SECURITY_TEXT = " no security class recorded";
export const BAND_6_VALUE = "6 GHz";

/**
 * The popup's Power value. best_power is an integer on the wire and `count()` renders
 * integers exactly as the table's `${power} dBm` template does, so the popup is
 * byte-identical to the table and NetworkDetail (R-09-13).
 */
export function powerValue(p: number): string {
  return `${count(p)} dBm`;
}
