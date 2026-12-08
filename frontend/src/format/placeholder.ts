/**
 * Every user-facing placeholder string, in one place (Phase 13).
 *
 * D-344: the station caption is `not associated (null BSSID) · N`.
 * D-345: that caption is THE rule for any surface that shows a station whose
 *        assoc_bssid is a placeholder.
 * D-347: the session-card note is `N null-BSSID pseudo-AP excluded · M stations`.
 * D-349: the report reason is `(N null-BSSID pseudo-AP excluded)`; the map legend
 *        shows no pseudo-AP text at all.
 * R-13-3: one term covers both placeholder BSSIDs (all-zero and broadcast).
 *
 * Every figure goes through `count()`. The strings are consumed as React text
 * children, never as HTML.
 */
import { count } from "./count";

const apWord = (n: number): string => (n === 1 ? "pseudo-AP" : "pseudo-APs");
const stationWord = (n: number): string => (n === 1 ? "station" : "stations");

export const PLACEHOLDER_CLAUSE_SEPARATOR = " · ";

/** The prose after the count figure in the pager clause. */
export function placeholderClauseText(n: number): string {
  return ` null-BSSID ${apWord(n)} excluded`;
}

export function placeholderNote(aps: number, stations: number): string {
  return `${count(aps)}${placeholderClauseText(aps)}${PLACEHOLDER_CLAUSE_SEPARATOR}${count(stations)} ${stationWord(stations)}`;
}

/**
 * WR-01 (13-REVIEW): the link text when one session holds more than one placeholder
 * BSSID. The note's sentence stays one aggregate figure; each BSSID gets its own link
 * so every counted station is reachable. The BSSID is the server's value, a text child.
 */
export function placeholderLinkLabel(bssid: string): string {
  return `stations under ${bssid}`;
}

export function placeholderReason(n: number): string | null {
  if (n <= 0) return null;
  return `(${count(n)} null-BSSID ${apWord(n)} excluded)`;
}

export function placeholderCaption(n: number): string {
  return `not associated (null BSSID)${PLACEHOLDER_CLAUSE_SEPARATOR}${count(n)}`;
}

export const PLACEHOLDER_HEADING = "Null-BSSID pseudo-AP";

export const PLACEHOLDER_EXPLANATION = [
  "airodump-ng wrote this BSSID into its access-point list, but it is a null BSSID, not a network. No access point is behind it.",
  "PROWL leaves it out of every network count and list: the network table, session cards, the map, PQC posture, queries and reports. The stations airodump-ng filed under it are listed below as not associated (null BSSID), and they still count as clients.",
] as const;

export const PLACEHOLDER_GROUP_EMPTY = "No stations were filed under this BSSID in this session.";
export const PLACEHOLDER_DB_EMPTY =
  "No session in this database holds this BSSID, so no stations are listed.";

export const NOT_A_PLACEHOLDER_HEADING = "Not a null-BSSID pseudo-AP";
export const NOT_A_PLACEHOLDER_BODY_PREFIX = "This page lists stations filed under a null BSSID. ";
export const NOT_A_PLACEHOLDER_BODY_SUFFIX = " is a network: open it from its session's network table.";

export const PLACEHOLDER_LOADING_LABEL = "Loading pseudo-AP detail";
