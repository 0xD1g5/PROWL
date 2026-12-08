/**
 * `ComparePopupBlock` (D-469, CMP-05, CMP-06): the evidence block a comparison-map popup
 * entry shows after today's facts. It states the status (glyph, word, one-line meaning),
 * which drive positioned the marker and at what tier and radius, which drives saw the
 * network, and, for the doubtful statuses, the row-level reason sentence.
 *
 * Untrusted text: drive labels render through `CaptureText` (a drive with no label shows its
 * key, also through `CaptureText`). The only attribute holding wire text is the link href,
 * built by `crossView.compareUrl` (URLSearchParams-encoded). "Position from" names the drive
 * whose key equals the served `session_key`, the D-438 observation, never an inferred one
 * (T-19-40).
 *
 * Glyph characters come from the copy constants: U+2713 (check mark) is `CELL_SEEN` and
 * U+00B7 (middle dot) is `CELL_NOT_SEEN`.
 */

import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CompareMapApProperties, MapApFeature } from "../api/types.ts";
import {
  CELL_NOT_SEEN,
  CELL_SEEN,
  POSITION_FROM,
  ROW_REASON_STATUSES,
  SECURITY_CHANGED,
  SHOW_IN_TABLE,
  notSeenInName,
  rowReason,
  seenInName,
  statusMeaning,
  statusWord,
  type CompareStatusToken,
  type DriveRef,
} from "../format/compare.ts";
import { compareUrl } from "../format/crossView.ts";
import { stackLinkSuffix } from "../format/map.ts";
import { CaptureText } from "./CaptureText.tsx";
import { NotComparableLine } from "./NotComparableLine.tsx";
import { SecurityChangeMark } from "./SecurityChangeMark.tsx";
import { StatusGlyph } from "./StatusGlyph.tsx";
import { basisOf } from "../format/networkDetail.ts";
import { TierLine } from "./TierLine.tsx";
import "./ComparePopupBlock.css";

const SEEN_PREFIX = seenInName("");
const NOT_SEEN_PREFIX = notSeenInName("");

function DriveName({ drive }: { drive: DriveRef }) {
  return drive.label !== null ? (
    <CaptureText text={drive.label} />
  ) : (
    <code>
      <CaptureText text={drive.key} />
    </code>
  );
}

const capitalise = (s: string): string => (s === "" ? s : s.charAt(0).toUpperCase() + s.slice(1));

export function ComparePopupBlock({
  props,
  drives,
}: {
  /** Undefined when the feature is not in the current payload (CR-01): render nothing. */
  props: CompareMapApProperties | undefined;
  drives: DriveRef[];
  /** The comparison radius; the served coverage carries its own, kept for callers' symmetry. */
  radiusM?: number;
}) {
  if (props === undefined) return null;
  const source = drives.find((d) => d.key === props.session_key) ?? null;
  const reason =
    ROW_REASON_STATUSES.has(props.status) && props.coverage !== null
      ? rowReason(
          props.coverage.reason,
          props.coverage.radius_m,
          props.band ?? undefined,
          props.coverage.tested_at?.est_method,
        )
      : null;
  const meaning = statusMeaning(props.status);
  return (
    <div className="map-popup__compare">
      <p className="map-popup__compare-status">
        <StatusGlyph status={props.status as CompareStatusToken} />
        <span className="map-popup__compare-word">{capitalise(statusWord(props.status))}</span>
        {meaning !== "" ? <span className="map-popup__compare-meaning"> {meaning}</span> : null}
      </p>
      {props.status === "changed" ? (
        <p className="map-popup__compare-change">
          <SecurityChangeMark
            prefix={SECURITY_CHANGED}
            from={props.security_from}
            to={props.security_to}
            direction={props.security_direction}
          />
        </p>
      ) : null}
      <p className="map-popup__compare-source">
        {POSITION_FROM}
        {source !== null ? <DriveName drive={source} /> : <CaptureText text={props.session_key} />}
        {", "}
        {/* collectorKind null: a map popup lists only placed APs, so the not-located arm
            cannot fire here. Plan 24-18 threads the map's collector_kind into MapPopup. */}
        <TierLine estMethod={props.est_method} errM={props.err_m} collectorKind={null} errBasis={basisOf(props)} />
      </p>
      <ul className="map-popup__compare-drives">
        {drives.map((d) => {
          const seen = props.seen_in.includes(d.key);
          return (
            <li key={d.key} className="map-popup__compare-drive">
              <span className="map-popup__compare-letter">{d.letter}</span>{" "}
              <span
                className={
                  seen ? "map-popup__compare-seen" : "map-popup__compare-notseen"
                }
                aria-hidden="true"
              >
                {seen ? CELL_SEEN : CELL_NOT_SEEN}
              </span>
              <span className="visually-hidden">
                {seen ? SEEN_PREFIX : NOT_SEEN_PREFIX}
                <DriveName drive={d} />
              </span>
            </li>
          );
        })}
      </ul>
      {reason !== null ? <p className="map-popup__compare-reason">{reason}</p> : null}
      <NotComparableLine
        entries={props.not_comparable}
        drives={drives}
        className="map-popup__compare-notcomparable"
      />
    </div>
  );
}

/**
 * A `MapPopup` `renderEntryLink` that links back to the comparison table row (D-469, D-478).
 * The href is built by the serializer; the visible text is the fixed copy constant.
 */
export function compareEntryLink(
  keys: readonly string[],
  carry: {
    randomized: "exclude" | "include" | "only";
    hideSelf: boolean;
    radiusM?: string | null;
  },
): (ap: MapApFeature, index: number, stacked: boolean, n: number) => ReactNode {
  return (ap, index, stacked, n) => (
    <Link
      className="map-popup__link"
      to={compareUrl("table", keys, { ...carry, bssid: ap.properties.bssid })}
    >
      {SHOW_IN_TABLE}
      {stacked ? <span className="visually-hidden">{stackLinkSuffix(index + 1, n)}</span> : null}
    </Link>
  );
}
