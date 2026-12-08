/**
 * The State cell and the track-set heading line, one pure builder each (Phase 07.3,
 * GEO-01/02; 07.3-UI-SPEC § 1-3, Component Inventory 19a).
 *
 * **It lays out server decisions only.** `backend/geo.py` decides the verdict, the
 * candidates, the radius and the track set (D-171, D-172, D-177, D-182). Nothing here maps
 * a coordinate, a code or a candidate list to a verdict (D-149): `stateCell` reads
 * `geo.kind` and prints what came with it, and reads `row.est_method` only to choose the
 * wording of the position-basis clause. Every radius is the server's figure; the
 * interpolated error is already ceiling-rounded server-side, so it equals the expanded
 * row's `interpolated ±Nm` and this module never rounds a figure itself.
 *
 * **Every string is UI-SPEC § 1-3 VERBATIM.** A paraphrase is a defect. A clause whose
 * figure the server did not send is DROPPED, never printed as `null m`, `NaN` or `0`
 * (D-182, the `tierText` ARM 3 precedent).
 *
 * Decisions honoured: D-171 (uncertain names every candidate, never one code), D-175 /
 * D-176 (the unknown arm names its cause; never a nearest-state guess), D-169 (DC and the
 * territories are titled by name, never "this state"), D-177 / D-178 (the heading line is
 * the track's set, in server order), D-179 (the cell's visible forms).
 *
 * Wire text is rendered by the caller as React TEXT. Keyed lookups go through
 * `Object.hasOwn`, so a wire value can never reach a prototype member (T-07.3-24).
 */

import type { GeoAttribution, TrackStates } from "../api/types.ts";
import { count } from "./count.ts";

/** § 1: the State header's `title`, exact. */
export const STATE_HEADER_TITLE =
  "The US state or territory this network's position falls in, decided offline against a " +
  "Census boundary file bundled with PROWL. No geocoding service is used. ! marks an " +
  "uncertain attribution: the position's error radius, plus the boundary file's tolerance, " +
  "reaches more than one place, and every candidate is named. outside US means no US state " +
  "or territory's land is within that radius; open water inside a state can read outside " +
  "US, because the file follows the shoreline. A dash means the network has no position. " +
  "Sorts A to Z, then uncertain, then outside US; networks with no position sort last.";

/**
 * § 2 `never_sighted`. RAISED ITEM R-07.3-8, pending operator sign-off at UAT (07.3-10):
 * this deliberately replaces D-175's quoted "never sighted in this session", because 8 of
 * the 762 BSSIDs were heard in the session, but only as clients (RESEARCH M4). Kept as ONE
 * constant so a different wording at sign-off is a one-line edit.
 */
export const NEVER_SIGHTED_TITLE =
  "not located: no access-point sighting in this session, so there is no position to attribute to a state";

/** § 2 `not_placed`. */
export const NOT_PLACED_TITLE =
  "not located: sighted in this session, but no sighting could be placed on the GPS track, so there is no position to attribute to a state";

/**
 * § 2 `not_placed` for a Kismet device (D-598, with D-573). A Kismet device is placed only
 * by its peak fix (KIS-06 / D-559), never from the GPS track, so `NOT_PLACED_TITLE`'s
 * track sentence would be false for it.
 */
export const KISMET_NOT_PLACED_TITLE =
  "not located: Kismet recorded no strongest-signal fix for this device, and its packets are not used to place it, so there is no position to attribute to a state";

/** § 2 `no_track` (the cell's title; the heading line has its own). */
export const NO_TRACK_CELL_TITLE =
  "not located: this session has no GPS track, so no network has a position to attribute to a state";

/** § 2 unknown with a null cause (defensive). */
export const NULL_CAUSE_TITLE = "not located: the server returned no position and no reason";

/** § 2 `geo` absent or null (defensive). */
export const ABSENT_GEO_TITLE = "the server returned no state attribution for this row";

/** § 2: the glyph marking an uncertain verdict (a marker, not punctuation). */
export const UNCERTAIN_GLYPH = "!";

/** § 2: the standalone outside value, and the abbreviated candidate word inside a list. */
export const OUTSIDE_US = "outside US";
export const OUTSIDE_CANDIDATE = "outside";

/** § 3 prefixes: singular for exactly one entry (counting outside US), plural otherwise. */
export const TRACK_PREFIX_ONE = "State on the GPS track: ";
export const TRACK_PREFIX_MANY = "States on the GPS track: ";

/** § 3 `no_track`: the D-12 phrase, its aria-hidden glyph, and the line title. */
export const NO_TRACK_GLYPH = "⊘";
export const NO_TRACK_LINE_TEXT = "no GPS track, so no state is attributed";
export const NO_TRACK_LINE_TITLE =
  "This session has no GPS track, so PROWL places no network in it and attributes no state. Every network's State reads not located.";

/**
 * § 3 `no_track`, Kismet variant (24-15 addendum): a Kismet AP is placed at Kismet's own
 * strongest-signal fix, so a session with no ingested GPS route still attributes states.
 */
export const KISMET_NO_TRACK_LINE_TEXT = "no GPS route was ingested, so the line lists no states";
export const KISMET_NO_TRACK_LINE_TITLE =
  "No GPS route was ingested for this session, so there is no track to list states for. Access points Kismet placed natively are still attributed to a state.";

/** § 3 defensive dash titles. */
export const TRACK_EMPTY_TITLE = "the server returned no states for this GPS track";
export const TRACK_ABSENT_TITLE = "the server returned no track state set for this session";

/** The three known unknown-causes and their titles; read via `Object.hasOwn` only. */
const UNKNOWN_CAUSE_TITLES: Readonly<Record<string, string>> = Object.freeze({
  never_sighted: NEVER_SIGHTED_TITLE,
  not_placed: NOT_PLACED_TITLE,
  no_track: NO_TRACK_CELL_TITLE,
});

export interface StateCellView {
  kind: "state" | "uncertain" | "outside_us" | "unknown" | "other" | "absent";
  /** `!` for uncertain, null otherwise; rendered in its own aria-hidden span. */
  glyph: string | null;
  /** The visible text WITHOUT the glyph; `""` where the cell renders `UnknownValue`. */
  visible: string;
  /** The visually-hidden spoken form (for unknown / absent: the dash's aria-label). */
  spoken: string;
  title: string;
  tone: "ink" | "warning" | "muted";
  /** The server's cause verbatim (unknown only), for `data-geo-cause`. */
  cause: string | null;
}

export interface TrackStatesEntryView {
  code: string | null;
  text: string;
  near: boolean;
  outside: boolean;
}

export interface TrackStatesLineView {
  kind: "states" | "no_track" | "empty" | "absent" | "other";
  /** `⊘` for no_track, null otherwise; rendered in its own aria-hidden span. */
  glyph: string | null;
  prefix: string;
  entries: TrackStatesEntryView[];
  title: string;
}

/**
 * § 2 `{basis}`: how the radius was built. `{e}` = `position_err_m`, `{t}` =
 * `tolerance_m`; a null `{t}` drops the tolerance tail, a null `{e}` takes the
 * "error radius was not returned" wording. A measured position never prints `{e}`.
 */
function basisClause(est_method: string | null, geo: GeoAttribution): string {
  const t = geo.tolerance_m;
  const e = geo.position_err_m;
  const tail = t === null ? "" : ` plus the boundary file's ${count(t)} m tolerance`;
  if (est_method === "strongest_sighting") return `a measured position${tail}`;
  // D-572: a Kismet-native position is a point plus the tolerance, worded as native,
  // never as measured (T-24-16).
  if (est_method === "native_peak") return `a native Kismet position${tail}`;
  if (est_method === "strongest_interp") {
    return e === null
      ? `an interpolated position (its error radius was not returned)${tail}`
      : `an interpolated position's ±${count(e)} m error${tail}`;
  }
  return e === null
    ? `a position (its error radius was not returned)${tail}`
    : `a position error of ${count(e)} m${tail}`;
}

/**
 * The State cell for one row. `geo` is the server's verdict; `est_method` only picks the
 * basis wording; `collector_kind` only picks the `not_placed` wording (D-598). Both are
 * required, so the compiler finds every caller.
 */
export function stateCell(
  geo: GeoAttribution | null | undefined,
  est_method: string | null,
  collector_kind: "airodump" | "kismet" | null,
): StateCellView {
  // Defensive: the server always sends geo. ref-drive: 0 rows.
  if (geo === null || geo === undefined) {
    return {
      kind: "absent",
      glyph: null,
      visible: "",
      spoken: ABSENT_GEO_TITLE,
      title: ABSENT_GEO_TITLE,
      tone: "muted",
      cause: null,
    };
  }

  const r = geo.radius_m;

  // ARM state -- squarely inside one state or territory.
  if (geo.kind === "state") {
    const name = geo.name ?? geo.code ?? "";
    const title =
      r === null
        ? `${name}. The position is inside ${name}.`
        : `${name}. The position is inside ${name}, and no other state, territory or ` +
          `non-US area is within ${count(r)} m of it (${basisClause(est_method, geo)}).`;
    return {
      kind: "state",
      glyph: null,
      visible: geo.code ?? "",
      spoken: name,
      title,
      tone: "ink",
      cause: null,
    };
  }

  // ARM uncertain -- the radius reaches more than one place; every candidate is named,
  // never a single code (D-171).
  if (geo.kind === "uncertain") {
    const codes = geo.candidates.map((c) => c.code);
    const names = geo.candidates.map((c) => c.name);
    if (geo.includes_outside) codes.push(OUTSIDE_CANDIDATE);
    const spokenParts = geo.includes_outside ? [...names, "outside the US"] : names;
    const outsideArea =
      "area outside every US state or territory's land in the boundary file (open water or another country)";
    let lie = names.join(", ");
    if (geo.includes_outside) lie = lie === "" ? outsideArea : `${lie}, and ${outsideArea}`;
    const near =
      r === null
        ? `Near this position lie ${lie}.`
        : `Within ${count(r)} m of this position (${basisClause(est_method, geo)}) lie ${lie}.`;
    // WR-01 (07.3 code review, amended 2026-10-01): containment is the server's
    // `position_in`, never inferred from a null `name` (null both in no entity and in
    // two). Absent on the wire, the sentence is dropped (D-182), never guessed.
    const inside = Array.isArray(geo.position_in) ? geo.position_in.map((c) => c.name) : null;
    let falls = "";
    if (inside !== null) {
      const where =
        inside.length === 0
          ? "outside every US state or territory in the boundary file"
          : inside.length === 1
            ? `in ${inside[0]}`
            : `in ${inside.join(" and ")} at once, where their boundaries meet or overlap ` +
              "in the boundary file";
      falls = ` The position itself falls ${where}.`;
    }
    // WR-03 (07.3 code review, amended 2026-10-01): an error the server did not return on
    // a row that is not measured is UNKNOWN, so the radius is only a lower bound and the
    // server never claims a state for it. Say so, with the server's figure or none.
    let unknownError = "";
    // A native row's position_err_m is ceil(cross-check radius), or null only when the cross-check
    // has not run; XCK-03 supersedes D-571.
    if (
      geo.position_err_m === null &&
      est_method !== "strongest_sighting" &&
      est_method !== "native_peak"
    ) {
      unknownError =
        r === null
          ? " The position's own error was not returned, so no state is claimed with confidence."
          : ` The position's own error was not returned, so the true radius may be larger ` +
            `than ${count(r)} m and no state is claimed with confidence.`;
    }
    return {
      kind: "uncertain",
      glyph: UNCERTAIN_GLYPH,
      visible: codes.join(" / "),
      spoken: `uncertain: ${spokenParts.join(" or ")}`,
      title: `Uncertain: no single state is claimed. ${near}${falls}${unknownError}`,
      tone: "warning",
      cause: null,
    };
  }

  // ARM outside_us -- on no US state or territory's land within the radius. ref-drive: 0
  // rows (constructed fixture only). The shore sentence mirrors A-07.3-CR-02's heading
  // copy (amendment A-07.3-UAT-01, 2026-10-01, operator-approved): the bridge example is
  // gone, because a bridge position is mostly within the tolerance of land and reads
  // uncertain. `{t}` is the server's figure (D-182), never a hardcoded 250.
  if (geo.kind === "outside_us") {
    const within =
      r === null ? "" : `, and none is within ${count(r)} m of it (${basisClause(est_method, geo)})`;
    const t = geo.tolerance_m;
    const tol =
      t === null ? "the boundary file's tolerance" : `the boundary file's ${count(t)} m tolerance`;
    return {
      kind: "outside_us",
      glyph: null,
      visible: OUTSIDE_US,
      spoken: OUTSIDE_US,
      title:
        "Outside US: this position is not on the land of any US state or territory in the " +
        `bundled Census boundary file${within}. That file follows the shoreline, so open ` +
        "water, such as a harbour or a bay, can read outside US just as another country " +
        `does; a position off the shore but within ${tol} of land reads uncertain instead.`,
      tone: "muted",
      cause: null,
    };
  }

  // ARM unknown -- no position; the cause is named, never a code or a guess (D-175,
  // D-176).
  if (geo.kind === "unknown") {
    const cause = geo.cause;
    let title: string;
    if (cause === null) title = NULL_CAUSE_TITLE;
    // D-598: a Kismet device with no peak fix is not a GPS-track failure.
    else if (cause === "not_placed" && collector_kind === "kismet") title = KISMET_NOT_PLACED_TITLE;
    else if (Object.hasOwn(UNKNOWN_CAUSE_TITLES, cause)) title = UNKNOWN_CAUSE_TITLES[cause];
    else title = `not located: ${cause}`;
    return {
      kind: "unknown",
      glyph: null,
      visible: "",
      spoken: title,
      title,
      tone: "muted",
      cause,
    };
  }

  // Defensive: a kind this build does not know, printed raw (`ownLabel`). ref-drive: 0.
  return {
    kind: "other",
    glyph: null,
    visible: geo.kind,
    spoken: geo.kind,
    title: `geo: ${geo.kind}`,
    tone: "muted",
    cause: null,
  };
}

/**
 * § 3 `{TRACK_TITLE}` with its two null rules. CR-01 (07.3 code review, amended
 * 2026-10-01): when a near-boundary entry is listed the opening reads "passed through or
 * came near", because the server marks a state near-boundary only when no track fix lay
 * inside it, so that state was not passed through.
 */
function trackTitle(ts: TrackStates, anyNear: boolean): string {
  const from = ts.fixes === null ? "from the track fixes " : `from ${count(ts.fixes)} track fixes `;
  const tolerance = ts.tolerance_m === null ? "" : ` with a ${count(ts.tolerance_m)} m tolerance`;
  const reach = anyNear ? "passed through or came near" : "passed through";
  return (
    `Every US state or territory the GPS track ${reach}, in order of first entry, ` +
    `${from}checked offline against the bundled Census boundary file${tolerance}. Each ` +
    "network's own State column comes from its position, not from this line."
  );
}

/**
 * § 3 `{NEAR}`: each figure's null rule applied independently. CR-01 (07.3 code review,
 * amended 2026-10-01): the server marks an entry near-boundary only when no track fix lay
 * inside that state (a state a fix lay inside is entered), so "without any track fix
 * inside it" is the server's fact, never a claim made about an entered state.
 */
function nearTitle(ts: TrackStates): string {
  const within =
    ts.tolerance_m === null ? "the boundary file's tolerance" : `${count(ts.tolerance_m)} m`;
  const fixes =
    ts.near_boundary_fixes === null
      ? ""
      : ` ${count(ts.near_boundary_fixes)} track fixes were within the tolerance of a boundary.`;
  return (
    `(near boundary) marks a state the track came within ${within} of without any track ` +
    `fix inside it.${fixes}`
  );
}

/**
 * § 3 `{OUTSIDE}`: each figure's null rule applied independently. CR-02 (07.3 code
 * review, amended 2026-10-01): the server's `outside_fixes` counts fixes on no US land
 * AND more than the tolerance from all of it; an off-shore fix within the tolerance is
 * near-boundary instead. The title says exactly that, so the figure is never read as
 * every fix off US land, and it no longer claims a bridge reads outside US (most bridge
 * fixes are within the tolerance of land, so they read near boundary).
 */
function outsideTitle(ts: TrackStates): string {
  const fixes =
    ts.outside_fixes === null ? "track fixes" : `${count(ts.outside_fixes)} track fixes`;
  const tolerance =
    ts.tolerance_m === null ? "the boundary file's tolerance" : `${count(ts.tolerance_m)} m`;
  return (
    `outside US marks ${fixes} on no US state or territory's land in the boundary file ` +
    `and more than ${tolerance} from any of it. That file follows the shoreline, so open ` +
    "water such as a ferry crossing can read outside US; a fix off the shore but within " +
    `${tolerance} of land counts as near boundary instead.`
  );
}

/** The heading line under the network table's title, from `SessionDetail.track_states`. */
export function trackStatesLine(
  ts: TrackStates | null | undefined,
  collectorKind?: "airodump" | "kismet" | null,
): TrackStatesLineView {
  // Defensive: the server always sends a set. ref-drive: 0.
  if (ts === null || ts === undefined) {
    return {
      kind: "absent",
      glyph: null,
      prefix: TRACK_PREFIX_MANY,
      entries: [],
      title: TRACK_ABSENT_TITLE,
    };
  }

  // ARM no_track -- a trackless session (D-176). ref-drive: 0 (uat.db sessions 2 and 3).
  if (ts.kind === "no_track") {
    return {
      kind: "no_track",
      glyph: NO_TRACK_GLYPH,
      prefix: collectorKind === "kismet" ? KISMET_NO_TRACK_LINE_TEXT : NO_TRACK_LINE_TEXT,
      entries: [],
      title: collectorKind === "kismet" ? KISMET_NO_TRACK_LINE_TITLE : NO_TRACK_LINE_TITLE,
    };
  }

  // ARM states -- the track's set in server order (D-177). ref-drive: one entry.
  if (ts.kind === "states") {
    if (ts.entries.length === 0) {
      // Defensive: a states set with no entries. ref-drive: 0.
      return {
        kind: "empty",
        glyph: null,
        prefix: TRACK_PREFIX_MANY,
        entries: [],
        title: TRACK_EMPTY_TITLE,
      };
    }
    const entries: TrackStatesEntryView[] = ts.entries.map((e) => {
      if (e.outside) return { code: null, text: OUTSIDE_US, near: false, outside: true };
      const name = e.name ?? e.code ?? "";
      return e.near_boundary
        ? { code: e.code, text: `${name} (near boundary)`, near: true, outside: false }
        : { code: e.code, text: name, near: false, outside: false };
    });
    const anyNear = entries.some((e) => e.near);
    let title = trackTitle(ts, anyNear);
    if (anyNear) title += ` ${nearTitle(ts)}`;
    if (entries.some((e) => e.outside)) title += ` ${outsideTitle(ts)}`;
    return {
      kind: "states",
      glyph: null,
      prefix: entries.length === 1 ? TRACK_PREFIX_ONE : TRACK_PREFIX_MANY,
      entries,
      title,
    };
  }

  // Defensive: a kind this build does not know, printed raw. ref-drive: 0.
  return {
    kind: "other",
    glyph: null,
    prefix: TRACK_PREFIX_MANY,
    entries: [{ code: null, text: ts.kind, near: false, outside: false }],
    title: `track_states: ${ts.kind}`,
  };
}
