/**
 * `CompareHeader` (D-455, D-456, D-458): the shared heading, view switch, drive list and
 * comparability block of the comparison table and map.
 *
 * The baseline is stated, never chosen: the first served drive, captioned "Baseline". Drive
 * start times are the card's own naive local string (`localDateTime`, the SessionCard
 * formatter), joined from `useSessions()` by key (D-484); a drive the list cannot resolve gets
 * no links and no guessed id. Labels render through `CaptureText`; the key rides in a `title`
 * through `escapeCapture` (D-416).
 */

import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";

import { useSessions } from "../api/queries.ts";
import type { CompareComparability, CompareSession } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import {
  BASELINE,
  BASELINE_REASON,
  DRIVE_LINK_MAP,
  DRIVE_LINK_NETWORKS,
  DRIVE_SEPARATOR,
  EARLIEST,
  THEN,
  VIEW_MAP,
  VIEW_TABLE,
  driveRefs,
  headingFor,
  openMapName,
  openNetworksName,
} from "../format/compare.ts";
import { compareUrl, sessionUrl } from "../format/crossView.ts";
import { localDateTime } from "../format/localDateTime.ts";
import { keyTitle } from "../format/session.ts";
import { ComparabilityBlock, DriveName } from "./ComparabilityBlock.tsx";
import "./Button.css";
import "./SessionCard.css";
import "./CompareHeader.css";

export interface CompareHeaderProps {
  sessions: CompareSession[];
  view: "table" | "map";
  keys: string[];
  carry: {
    randomized: "exclude" | "include" | "only";
    hideSelf: boolean;
    radiusM?: string | null;
  };
  comparability: CompareComparability[];
  radiusM: number;
  radiusIsDefault: boolean;
  requestedRadius?: string | null;
  recomputing?: boolean;
  onRadius?: (next: string | null) => void;
}

function when(local: string | null | undefined): string | null {
  if (local === null || local === undefined) return null;
  try {
    return localDateTime(local);
  } catch {
    return null;
  }
}

export function CompareHeader({
  sessions,
  view,
  keys,
  carry,
  comparability,
  radiusM,
  radiusIsDefault,
  requestedRadius,
  recomputing,
  onRadius,
}: CompareHeaderProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  // WR-02: focus arrives on the heading once per key set (the first data for a comparison),
  // never on a refetch of the same comparison, so a toolbar control keeps the focus.
  const keySet = keys.join("\n");
  useEffect(() => {
    headingRef.current?.focus();
  }, [keySet]);
  const cards = useSessions().data;
  const cardByKey = new Map((cards ?? []).map((c) => [c.session_key, c] as const));
  const drives = driveRefs(sessions);
  const otherView = view === "table" ? "map" : "table";

  return (
    <section className="compare-header" aria-label="Compared drives">
      <div className="compare-header__top">
        <h1 ref={headingRef} tabIndex={-1} className="compare-header__heading">
          {headingFor(sessions.length)}
        </h1>
        <Link className="btn btn--secondary" to={compareUrl(otherView, keys, carry)}>
          {view === "table" ? VIEW_MAP : VIEW_TABLE}
        </Link>
      </div>
      <ol className="compare-header__drives">
        {drives.map((d) => {
          const card = cardByKey.get(d.key);
          const start = when(card?.local_start);
          const name = d.label ?? d.key;
          const title = escapeCapture(keyTitle(d.key));
          return (
            <li key={d.index} className="compare-header__drive">
              <span className="compare-header__caption">
                {d.index === 0 ? BASELINE : d.index === 1 ? THEN : ""}
              </span>
              <span className="compare-header__letter">{d.letter}</span>
              <span className="compare-header__what" title={title}>
                <DriveName label={d.label} sessionKey={d.key} />
                {start === null ? null : (
                  <>
                    {DRIVE_SEPARATOR}
                    <span className="compare-header__when">{start}</span>
                  </>
                )}
                {d.index === 0 ? EARLIEST : ""}
              </span>
              {card === undefined ? null : (
                <span className="compare-header__links">
                  <Link
                    className="session-card__quiet"
                    to={sessionUrl(card.session_id, "networks", new URLSearchParams(), d.key)}
                    aria-label={openNetworksName(escapeCapture(name))}
                  >
                    {DRIVE_LINK_NETWORKS}
                  </Link>
                  <Link
                    className="session-card__quiet"
                    to={sessionUrl(card.session_id, "map", new URLSearchParams(), d.key)}
                    aria-label={openMapName(escapeCapture(name))}
                  >
                    {DRIVE_LINK_MAP}
                  </Link>
                </span>
              )}
              {d.index === 0 ? <p className="compare-header__reason">{BASELINE_REASON}</p> : null}
            </li>
          );
        })}
      </ol>
      <ComparabilityBlock
        comparability={comparability}
        radiusM={radiusM}
        radiusIsDefault={radiusIsDefault}
        sessions={sessions}
        requestedRadius={requestedRadius}
        recomputing={recomputing}
        onRadius={onRadius}
      />
    </section>
  );
}

