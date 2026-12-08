/**
 * The comparison table's expanded row (D-462, D-475): one line per selected drive saying what
 * that drive saw, or why it did not, plus the varies, security-change and position-source lines.
 *
 * **Lazy and redacted (T-19-45).** The per-drive facts come from the existing
 * `GET /networks/{bssid}` read, requested once on mount with the `"redacted"` disclosure. Clients
 * and probes are never read or rendered here. Observations are matched to drives by
 * `session_key`, never by `session_id` (a deleted-and-reimported drive reuses ids).
 *
 * **Untrusted text.** Drive labels are capture text: a `CaptureText` element, or the key in a
 * `<code>` when the label is absent. The link's accessible name escapes the label. Every
 * sentence comes from `format/compare.ts`; an absence reason is only ever a served by_session
 * code or the fixed fallback (T-19-47).
 */

import { Link } from "react-router-dom";

import { useNetworkDetail } from "../api/queries.ts";
import type { ApObservation, CompareObservation, CompareRow } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import {
  FACT_MOBILE,
  FACT_PMF,
  NOT_PLACED,
  OBSERVED_FROM_PREFIX,
  OPEN_IN_DRIVE,
  POSITION_FROM,
  ROW_REASON_STATUSES,
  SECURITY_CHANGED,
  SEEN,
  SEEN_SEPARATOR,
  openInDriveName,
  perDriveReason,
  rowReason,
  seenChannel,
  seenPower,
  variesLine,
} from "../format/compare.ts";
import type { DriveRef } from "../format/compare.ts";
import { sessionUrl } from "../format/crossView.ts";
import {
  mobileCause,
  mobileDetailLine,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
  NA_TITLE_MOBILE,
  NA_TITLE_PMF,
  pmfCause,
  pmfLabel,
  pmfUnknownTitle,
  pmfValueTitle,
} from "../format/fieldState.ts";
import { NO_READING_REASON, basisOf } from "../format/networkDetail.ts";
import { DEFAULT_TABLE_STATE, tableUrlParams } from "../format/tableState.ts";
import { CaptureText } from "./CaptureText.tsx";
import { FieldStateValue } from "./FieldStateValue.tsx";
import { NotComparableLine } from "./NotComparableLine.tsx";
import { Refusal } from "./Refusal.tsx";
import { SecurityChangeMark } from "./SecurityChangeMark.tsx";
import { SecurityChip } from "./SecurityChip.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { TierLine } from "./TierLine.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
import "./CompareRowDetail.css";

export interface CompareRowDetailProps {
  row: CompareRow;
  drives: readonly DriveRef[];
  /** The page's coverage radius, used when the row's own coverage is null. */
  radiusM: number;
  regionId: string;
}

function DriveName({ drive }: { drive: DriveRef }) {
  // The key is capture-derived text too (T-19-59): escaped and isolated like the label.
  return drive.label === null ? (
    <code>
      <CaptureText text={drive.key} />
    </code>
  ) : (
    <CaptureText text={drive.label} />
  );
}

function SeenEvidence({
  row,
  drive,
  observation,
}: {
  row: CompareRow;
  drive: DriveRef;
  observation: ApObservation | undefined;
}) {
  if (observation === undefined) return <span>{SEEN}</span>;
  const power = observation.best_power;
  return (
    <>
      <span>{SEEN}</span>
      {SEEN_SEPARATOR}
      {observation.channel === null ? (
        <UnknownValue title="no channel is recorded for this row" />
      ) : (
        <span className="compare-row-detail__mono">{seenChannel(String(observation.channel))}</span>
      )}
      {SEEN_SEPARATOR}
      <SecurityChip value={observation.security_class} />
      {SEEN_SEPARATOR}
      {power === null || power === -1 ? (
        <UnknownValue
          title={power === -1 ? NO_READING_REASON : "no signal level is recorded for this row"}
        />
      ) : (
        <span className="compare-row-detail__mono">{seenPower(String(power))}</span>
      )}{" "}
      <Link
        className="compare-row-detail__link"
        aria-label={openInDriveName(row.bssid, escapeCapture(drive.label ?? drive.key))}
        to={sessionUrl(
          observation.session_id,
          "networks",
          tableUrlParams({ ...DEFAULT_TABLE_STATE, q: row.bssid }),
          drive.key,
        )}
      >
        {OPEN_IN_DRIVE}
      </Link>
    </>
  );
}

/**
 * D-635, D-626: the chosen observation's own PMF and Mobile, three states each, through the
 * one renderer. The lead line names the observation's drive; values never come from another.
 */
function ObservedFacts({
  observation,
  drive,
}: {
  observation: CompareObservation;
  drive: DriveRef | undefined;
}) {
  const kind = observation.collector_kind === "kismet" ? "kismet" : "airodump";
  const span = observation.span_m;
  const spanM = span.state === "value" ? span.value : null;
  return (
    <>
      <p className="compare-row-detail__line">
        {OBSERVED_FROM_PREFIX}
        {drive === undefined ? (
          <CaptureText text={observation.session_key} />
        ) : (
          <DriveName drive={drive} />
        )}
      </p>
      <dl className="compare-row-detail__facts">
        <div>
          <dt>{FACT_PMF}</dt>
          <dd>
            <FieldStateValue
              state={observation.pmf}
              variant="fact"
              renderValue={(v) => pmfLabel(v)}
              valueTitle={(v) => pmfValueTitle(v, kind)}
              naTitle={NA_TITLE_PMF}
              unknownTitle={(reason) => pmfUnknownTitle(reason, kind)}
              unknownCause={(reason) => pmfCause(reason, kind)}
            />
          </dd>
        </div>
        <div>
          <dt>{FACT_MOBILE}</dt>
          <dd>
            <FieldStateValue
              state={observation.mobile}
              variant="fact"
              renderValue={(v) => (
                <>
                  {mobileWord(v)}
                  {spanM !== null ? (
                    <span className="compare-row-detail__muted"> {mobileDetailLine(v, spanM)}</span>
                  ) : null}
                </>
              )}
              valueTitle={(v) => mobileTitle(v, spanM ?? 0)}
              naTitle={NA_TITLE_MOBILE}
              unknownTitle={mobileUnknownTitle}
              unknownCause={mobileCause}
            />
          </dd>
        </div>
      </dl>
    </>
  );
}

export function CompareRowDetail({ row, drives, radiusM, regionId }: CompareRowDetailProps) {
  const query = useNetworkDetail(row.bssid, "redacted");

  const driveKeys = new Set(drives.map((d) => d.key));
  const byKey = new Map<string, ApObservation>();
  if (query.data !== undefined) {
    for (const o of query.data.observations) {
      if (driveKeys.has(o.session_key) && !byKey.has(o.session_key)) byKey.set(o.session_key, o);
    }
  }

  let lines;
  if (query.isPending) {
    lines = <Skeleton variant="rows" count={drives.length} label="Loading drive detail" />;
  } else if (query.isError && query.data === undefined) {
    lines = <Refusal error={query.error} />;
  } else {
    lines = (
      <ul className="compare-row-detail__drives">
        {drives.map((drive) => {
          // WR-05: the comparison's seen_in is the verdict. A drive it names with no matching
          // detail observation (a re-ingest, a cached detail) still reads "seen", bare.
          const seen = row.seen_in.includes(drive.key);
          return (
            <li key={drive.key} className="compare-row-detail__drive">
              <span className="compare-row-detail__letter">{drive.letter}</span>
              <span className="compare-row-detail__name">
                <DriveName drive={drive} />
              </span>
              <span className="compare-row-detail__evidence">
                {seen ? (
                  <SeenEvidence row={row} drive={drive} observation={byKey.get(drive.key)} />
                ) : (
                  perDriveReason(
                    row.coverage?.by_session[drive.key],
                    row.coverage?.radius_m ?? radiusM,
                    row.band ?? undefined,
                  )
                )}
              </span>
            </li>
          );
        })}
      </ul>
    );
  }

  // WR-03: the row-level verdict, in the same words as the map popup. A row-level doubt
  // (position_uncertain, band_unknown) can override a drive whose own entry reads "covered",
  // so the per-drive lines alone could contradict the status.
  const reason =
    row.coverage !== null && ROW_REASON_STATUSES.has(row.status)
      ? rowReason(
          row.coverage.reason,
          row.coverage.radius_m,
          row.band ?? undefined,
          row.coverage.tested_at?.est_method,
        )
      : null;
  const varies = variesLine(row.varies);
  const positionDrive =
    row.observation === null
      ? undefined
      : drives.find((d) => d.key === row.observation?.session_key);

  return (
    <div
      id={regionId}
      role="group"
      aria-label={`Details for ${row.bssid}`}
      className="compare-row-detail"
      data-testid="compare-row-detail"
    >
      {lines}
      {reason === null ? null : <p className="compare-row-detail__line">{reason}</p>}
      {varies === null ? null : <p className="compare-row-detail__line">{varies}</p>}
      <NotComparableLine
        entries={row.not_comparable}
        drives={drives}
        className="compare-row-detail__line compare-row-detail__line--notcomparable"
      />
      {row.status === "changed" ? (
        <p className="compare-row-detail__line">
          <SecurityChangeMark
            prefix={SECURITY_CHANGED}
            from={row.security_from}
            to={row.security_to}
            direction={row.security_direction}
          />
        </p>
      ) : null}
      <p className="compare-row-detail__line">
        {row.observation === null ? (
          NOT_PLACED
        ) : (
          <>
            {POSITION_FROM}
            {positionDrive === undefined ? (
              <CaptureText text={row.observation.session_key} />
            ) : (
              <DriveName drive={positionDrive} />
            )}
            {", "}
            <TierLine estMethod={row.observation.est_method} errM={row.observation.err_m} collectorKind={row.observation.collector_kind} errBasis={basisOf(row.observation)} />
          </>
        )}
      </p>
      {row.observation === null ? null : (
        <ObservedFacts observation={row.observation} drive={positionDrive} />
      )}
    </div>
  );
}
