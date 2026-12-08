/**
 * `/networks/:bssid` -- the null-BSSID pseudo-AP page (Phase 13, D-341, D-342, D-344,
 * D-352, D-354; 13-UI-SPEC § 3). The session-card note links here.
 *
 * It explains why the BSSID is not a network and lists the stations airodump-ng filed
 * under it, captioned `not associated (null BSSID) · N`. It renders NO network field for
 * the pseudo-AP (R-13-2). The page renders the SERVER's `bssid`, never the URL param.
 *
 * Probe redaction (D-354): the request carries the shared disclosure preference
 * (`useProbeDisclosure`, one storage key) under the `["network", bssid, disclosure]`
 * key, so `purgeRevealed` covers it; the station cells read the RESPONSE's tally.
 *
 * Session names, MACs and vendors are React text children only (D-120).
 */

import { useEffect } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { usePlaceholderDetail } from "../api/queries.ts";
import type { PlaceholderDetail as PlaceholderDetailData } from "../api/types.ts";
import { ClientsTable } from "../components/ClientsTable.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { PROBE_DISCLOSURE_NOTE } from "../components/FilterBar.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import {
  NOT_A_PLACEHOLDER_BODY_PREFIX,
  NOT_A_PLACEHOLDER_BODY_SUFFIX,
  NOT_A_PLACEHOLDER_HEADING,
  PLACEHOLDER_DB_EMPTY,
  PLACEHOLDER_EXPLANATION,
  PLACEHOLDER_GROUP_EMPTY,
  PLACEHOLDER_HEADING,
  PLACEHOLDER_LOADING_LABEL,
  placeholderCaption,
} from "../format/placeholder.ts";
import { useProbeDisclosure } from "../hooks/useProbeDisclosure.ts";
import "../components/Button.css";
import "../components/FilterBar.css";
import "../components/NetworkDetail.css";
import "./NetworkTable.css";
import "./PlaceholderDetail.css";
import { CaptureText } from "../components/CaptureText.tsx";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

/** Only a positive integer is forwarded as the arrival state (UI-SPEC § 3.5). */
function arrivalSession(state: unknown): number | null {
  if (typeof state !== "object" || state === null) return null;
  const value = (state as { fromSession?: unknown }).fromSession;
  return typeof value === "number" && Number.isInteger(value) && value > 0 ? value : null;
}

export function PlaceholderDetail() {
  useEffect(() => {
    document.title = pageTitle("placeholder");
  }, []);
  const { bssid = "" } = useParams();
  const [disclosure, changeDisclosure] = useProbeDisclosure();
  const query = usePlaceholderDetail(bssid, disclosure);
  const from = arrivalSession(useLocation().state);

  return (
    <div className="placeholder-detail" data-testid="placeholder-detail">
      <h1 className="visually-hidden">{VIEW_LABEL.placeholder}</h1>
      <Link
        className="btn btn--secondary"
        to="/sessions"
        state={from === null ? undefined : { fromSession: from }}
      >
        ← Back to sessions
      </Link>
      <Body
        query={query}
        revealed={disclosure === "revealed"}
        onChange={(revealed) => changeDisclosure(revealed ? "revealed" : "redacted")}
      />
    </div>
  );
}

function Body({
  query,
  revealed,
  onChange,
}: {
  query: ReturnType<typeof usePlaceholderDetail>;
  revealed: boolean;
  onChange: (revealed: boolean) => void;
}) {
  // A background refetch error with data in hand keeps the data (D-311 idiom).
  if (query.data === undefined) {
    if (query.isError) {
      // NO RETRY: the identical request cannot succeed.
      return <Refusal error={query.error} />;
    }
    return <Skeleton variant="rows" count={3} label={PLACEHOLDER_LOADING_LABEL} />;
  }

  const detail = query.data;
  if (detail.placeholder !== true) {
    return (
      <EmptyState
        heading={NOT_A_PLACEHOLDER_HEADING}
        body={
          <>
            {NOT_A_PLACEHOLDER_BODY_PREFIX}
            <span className="placeholder-detail__mono">{detail.bssid}</span>
            {NOT_A_PLACEHOLDER_BODY_SUFFIX}
          </>
        }
      />
    );
  }
  return <Page detail={detail} revealed={revealed} onChange={onChange} />;
}

function Page({
  detail,
  revealed,
  onChange,
}: {
  detail: PlaceholderDetailData;
  revealed: boolean;
  onChange: (revealed: boolean) => void;
}) {
  return (
    <>
      <header className="network-table__header">
        <h2 className="network-table__heading">{PLACEHOLDER_HEADING}</h2>
        <p className="network-table__subline placeholder-detail__mono">{detail.bssid}</p>
      </header>
      <div className="placeholder-detail__panel">
        {PLACEHOLDER_EXPLANATION.map((paragraph) => (
          <p key={paragraph} className="placeholder-detail__explanation">
            {paragraph}
          </p>
        ))}
        <label className="filter-bar__toggle" data-testid="probe-disclosure">
          <input
            type="checkbox"
            className="filter-bar__checkbox"
            data-testid="probe-disclosure-input"
            aria-describedby="probe-disclosure-note"
            checked={revealed}
            onChange={(event) => onChange(event.target.checked)}
          />
          Show probed SSIDs
        </label>
        <p id="probe-disclosure-note" className="filter-bar__note">
          {PROBE_DISCLOSURE_NOTE}
        </p>
        {detail.sessions.length === 0 ? (
          <div>
            <p className="network-detail__caption-line">{placeholderCaption(0)}</p>
            <p className="network-detail__muted">{PLACEHOLDER_DB_EMPTY}</p>
          </div>
        ) : (
          detail.sessions.map((session) => (
            <section key={session.session_id} className="placeholder-detail__session">
              {/* D-370: session name is capture text. */}
              <h3 className="placeholder-detail__session-name">
                <CaptureText text={session.session_name} />
              </h3>
              <ClientsTable
                clients={session.stations}
                caption={placeholderCaption(session.stations.length)}
                emptyCaption={placeholderCaption(0)}
                emptyText={PLACEHOLDER_GROUP_EMPTY}
              />
            </section>
          ))
        )}
      </div>
    </>
  );
}
