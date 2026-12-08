/**
 * The expanded row's content (07-UI-SPEC § 14, § 15, § 16, "Every State of the Detail
 * Region"). Self-contained: it fetches lazily by `(bssid, disclosure)`, picks THIS
 * session's observation, and renders every state of the region. The route (07-08) only
 * mounts it inside its detail `<td>`, which owns the accent left rule.
 *
 * **Untrusted text (D-120, T-07-19/T-07-20).** ESSIDs, vendors and MACs arrive from the
 * air: anyone can broadcast or probe any name. Every wire string below is a React TEXT
 * child. No id, class or selector is built from wire text -- `regionId` comes from the
 * caller (the table's `row.id`), and the only attribute carrying wire text is the
 * vendor's own `title`, which React escapes as an attribute value.
 */

import type { ReactNode } from "react";

import { useNetworkDetail } from "../api/queries.ts";
import type { Disclosure } from "../api/queries.ts";
import type {
  ApObservation,
  NetworkDetail as NetworkDetailBody,
  Uptime as UptimeWire,
} from "../api/types.ts";
import { count } from "../format/count.ts";
import {
  NA_TITLE_MOBILE,
  NA_TITLE_PMF,
  mobileCause,
  mobileDetailLine,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
  pmfCause,
  pmfLabel,
  pmfUnknownTitle,
  pmfValueTitle,
} from "../format/fieldState.ts";
import {
  NO_READING_REASON,
  PQC_KISMET_RAW_LEAD,
  pqcText,
  uptimeText, basisOf } from "../format/networkDetail.ts";
import type { PqcItem, PqcRawValue } from "../format/networkDetail.ts";
import { bandLabel } from "../table/vocabulary.ts";
import { CaptureText } from "./CaptureText.tsx";
import { ClientsTable } from "./ClientsTable.tsx";
import { FieldStateValue } from "./FieldStateValue.tsx";
import { PqcChip } from "./PqcChip.tsx";
import { Refusal } from "./Refusal.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { TierLine } from "./TierLine.tsx";
import { basisLine } from "../format/crossCheck.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./NetworkDetail.css";

export interface NetworkDetailProps {
  /** The row's BSSID; the path key of `GET /networks/{bssid}`. */
  bssid: string;
  /** The route's session. Only the observation with this `session_id` is shown (D-56). */
  sessionId: number;
  /** What to request (D-125). The cells read the RESPONSE, never this value. */
  disclosure: Disclosure;
  /** The region's DOM id, built by the caller from `row.id` -- never from wire text. */
  regionId: string;
}

export function NetworkDetail({
  bssid,
  sessionId,
  disclosure,
  regionId,
}: NetworkDetailProps) {
  const query = useNetworkDetail(bssid, disclosure);

  return (
    <div
      id={regionId}
      role="group"
      aria-label={`Details for ${bssid}`}
      className="network-detail"
      data-testid="network-detail"
    >
      <DetailBody query={query} sessionId={sessionId} regionId={regionId} />
    </div>
  );
}

/**
 * The region as an ordered state machine: pending FIRST, then an error with no rendered
 * data, then data: a failed background refetch keeps the last good data (D-311).
 *
 * Pending before error because a key change (the probe switch flipped) returns the query
 * to pending with no stand-in data (UI-SPEC § 16), and nothing from the previous key may
 * stay on screen meanwhile. An error with data still in hand is a failed REFETCH: TanStack
 * retains the last good `data`, and the open row must not blank or downgrade to a refusal.
 */
function DetailBody({
  query,
  sessionId,
  regionId,
}: {
  query: ReturnType<typeof useNetworkDetail>;
  sessionId: number;
  regionId: string;
}) {
  if (query.isPending) {
    return <Skeleton variant="rows" count={3} label="Loading network detail" />;
  }

  if (query.isError && query.data === undefined) {
    // NO retry handler is passed: for an HTTP refusal the identical request cannot succeed, and the
    // recovery path -- collapse and re-open, which remounts and re-requests -- is named
    // in the muted line instead (Refusal's shipped rule, UI-SPEC "Every State").
    return (
      <>
        <Refusal error={query.error} />
        <p className="network-detail__muted">
          Close and reopen this row to request it again.
        </p>
      </>
    );
  }

  const detail = query.data;
  // D-56: THIS session's observation, never the first one and never a blend. A match on
  // `session_id` is the only selector; the row came from this session's page, so a miss
  // is defensive.
  const observation = detail.observations.find((o) => o.session_id === sessionId);
  if (observation === undefined) {
    return (
      <p className="network-detail__muted">This AP has no record in this session.</p>
    );
  }

  return (
    <>
      <FactStrip detail={detail} observation={observation} />
      <CollectorFacts observation={observation} />
      <PostQuantum observation={observation} regionId={regionId} />
      <ClientsSection observation={observation} />
    </>
  );
}

/* ---------------------------------------------------------------------------------- *
 * § 14. The fact strip (D-114, D-115)
 * ---------------------------------------------------------------------------------- */

function Fact({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div>
      <dt>{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/**
 * Five facts from the session's observation (D-140: `Uptime` is the fifth, after
 * `Location tier`). The BSSID is the path key and the `rand` tag reads `locally_admin`,
 * a property of the address itself -- neither blends a per-session figure from another
 * drive. Uptime is read from THIS session's observation only (D-56): another drive's
 * beacon says nothing about this one.
 */
function FactStrip({
  detail,
  observation,
}: {
  detail: NetworkDetailBody;
  observation: ApObservation;
}) {
  return (
    <dl className="network-detail__facts">
      <Fact term="BSSID">
        <span className="network-detail__id">
          <span className="network-detail__mono">{detail.bssid}</span>
          {detail.locally_admin ? (
            <span
              className="network-detail__tag"
              data-randomized="true"
              title="this AP's BSSID is locally administered (randomized), so no vendor lookup was attempted"
            >
              rand
            </span>
          ) : null}
        </span>
      </Fact>

      <Fact term="Band">
        {observation.band === null ? (
          <UnknownValue title="no band is recorded for this row" />
        ) : (
          // `unknown` is a stored VALUE and renders the word, muted (the Phase 6 rule);
          // `null` above is an absence. The two are never substituted.
          <span
            className={observation.band === "unknown" ? "network-detail__muted" : undefined}
          >
            {bandLabel(observation.band)}
          </span>
        )}
      </Fact>

      <Fact term="Best power">
        {observation.best_power === null ? (
          <UnknownValue title="no signal level is recorded for this row" />
        ) : observation.best_power === -1 ? (
          <UnknownValue title={NO_READING_REASON} />
        ) : (
          <span className="network-detail__mono">{`${observation.best_power} dBm`}</span>
        )}
      </Fact>

      <Fact term="Location tier">
        <TierLine estMethod={observation.est_method} errM={observation.err_m} collectorKind={observation.collector_kind} errBasis={basisOf(observation)} />
        {observation.est_method === "native_peak" ? <NativeBasisLine observation={observation} /> : null}
      </Fact>

      <Fact term="Uptime">
        <Uptime uptime={observation.uptime} />
      </Fact>
    </dl>
  );
}

/**
 * A figure with its unit in the cross-check sentence: a residual ("15 m", "0.4 m", "1,234 m")
 * or the track window ("30 s"); the formatter joins number and unit with a plain space. A
 * radius ("is \u00b114m", U+00B1 written as an escape) is held with the word before it, as
 * D-770 holds the closing one, for the outlier sentence that runs on past it.
 */
const BASIS_FIGURE = /\S+ \u00b1[\d,]+m|\d[\d,.]* (?:m|s)(?=[\s.,]|$)/g;

/** The device's own basis sentence under the tier value (D-637); the popup does not repeat it. */
function NativeBasisLine({ observation }: { observation: ApObservation }) {
  const line = basisLine(basisOf(observation));
  if (line === null) return null;
  // D-770: the last two words stay together, so the closing value never sits alone on a wrapped
  // line. 29-REVIEW WR-03: every figure also keeps its number with its unit, and when the
  // two-word tail would start at a unit ("m floor.") it starts at that figure instead. The
  // text content is the formatter's sentence unchanged; only spans are added.
  const figures = [...line.matchAll(BASIS_FIGURE)].map((m) => [m.index, m.index + m[0].length]);
  const last = line.lastIndexOf(" ");
  const prev = last > 0 ? line.lastIndexOf(" ", last - 1) : -1;
  let tailStart = prev < 0 ? line.length : prev + 1;
  for (const [start, end] of figures) {
    if (start < tailStart && tailStart < end) tailStart = start;
  }
  const head: ReactNode[] = [];
  let at = 0;
  for (const [start, end] of figures) {
    if (end > tailStart) break;
    if (start > at) head.push(line.slice(at, start));
    head.push(
      <span key={start} className="network-detail__basis-figure">
        {line.slice(start, end)}
      </span>,
    );
    at = end;
  }
  if (at < tailStart) head.push(line.slice(at, tailStart));
  return (
    <span className="tier-line__basis">
      {head}
      {tailStart < line.length ? (
        <span className="network-detail__basis-tail">{line.slice(tailStart)}</span>
      ) : null}
    </span>
  );
}

/**
 * The collector-fields row (Phase 25, NAT-03, NAT-04, PAR-02; UI-SPEC 2c, 3c): PMF and
 * Mobile in a second `dl` directly under the five-fact strip, so the strip measured in 07.1
 * is untouched (D-163, D-630). The server chose each state; `FieldStateValue` draws it, in
 * the `fact` variant (an unknown is the dash plus its visible cause). The Mobile detail
 * line needs a served span; a span that is not a value omits the line rather than invent one.
 */
function CollectorFacts({ observation }: { observation: ApObservation }) {
  const kind = observation.collector_kind === "kismet" ? "kismet" : "airodump";
  const span = observation.span_m;
  const spanM = span !== undefined && span.state === "value" ? span.value : null;

  return (
    <dl className="network-detail__facts network-detail__collector-facts">
      <Fact term="PMF">
        <FieldStateValue
          state={observation.pmf}
          variant="fact"
          renderValue={(v) => pmfLabel(v)}
          valueTitle={(v) => pmfValueTitle(v, kind)}
          naTitle={NA_TITLE_PMF}
          unknownTitle={(reason) => pmfUnknownTitle(reason, kind)}
          unknownCause={(reason) => pmfCause(reason, kind)}
        />
      </Fact>

      <Fact term="Mobile">
        <FieldStateValue
          state={observation.mobile}
          variant="fact"
          renderValue={(v) => (
            <>
              {mobileWord(v)}
              {spanM !== null ? (
                <span className="network-detail__reason network-detail__muted">
                  {mobileDetailLine(v, spanM)}
                </span>
              ) : null}
            </>
          )}
          valueTitle={(v) => mobileTitle(v, spanM ?? 0)}
          naTitle={NA_TITLE_MOBILE}
          unknownTitle={mobileUnknownTitle}
          unknownCause={mobileCause}
        />
      </Fact>
    </dl>
  );
}

/**
 * The uptime fact (D-140..D-143, 07.1-UI-SPEC): layout only. `uptimeText` chose every
 * word; this switches on its `kind`. The raw server state travels in
 * `data-uptime-state`, as the tier's `est_method` does.
 *
 * An estimate is NEVER a bare figure (CAP-02): the basis span always follows, and
 * `~363d at capture` sits in a nowrap span so it never splits. The visible figure is
 * `aria-hidden` and a visually hidden spoken form stands in for it, so a screen reader
 * hears "about 363 days", not "tilde 363 d". An unknown is the `UnknownValue` dash plus
 * its visible cause, both carrying the same title, and never a figure (D-143 amended).
 */
function Uptime({ uptime }: { uptime: UptimeWire | null | undefined }) {
  const u = uptimeText(uptime);

  if (u.kind === "estimate") {
    return (
      <span className="network-detail__uptime" data-uptime-state={u.state} title={u.title}>
        <span className="network-detail__uptime-when">
          <span className="network-detail__mono" aria-hidden="true">
            {u.figure}
          </span>
          <span className="visually-hidden">{u.spoken}</span>
          {" at capture"}
        </span>
        <span className="network-detail__muted" title={u.basisTitle ?? undefined}>
          {` · ${u.basis}`}
        </span>
      </span>
    );
  }

  if (u.kind === "na") {
    return (
      <span className="network-detail__uptime" data-uptime-state={u.state}>
        <span
          className="network-cell network-cell--not-captured"
          data-not-captured="kismet"
          title={u.title}
        >
          {u.text}
        </span>
      </span>
    );
  }

  return (
    <span className="network-detail__uptime" data-uptime-state={u.state}>
      <UnknownValue title={u.title} />{" "}
      <span className="network-detail__muted" title={u.title}>
        {u.cause}
      </span>
    </span>
  );
}

/* ---------------------------------------------------------------------------------- *
 * 07.2 The Post-quantum section (D-163, D-164, PQC-03; 07.2-UI-SPEC § The expanded row)
 * ---------------------------------------------------------------------------------- */

/**
 * Why the row's PQC chip says what it says: the chip and its Shor-or-Grover basis, the
 * AKM and cipher facts, the evidence, the bits and NIST facts, the notes, and airodump's
 * raw line. It sits BELOW the five-fact strip, not inside it (D-163): the strip was
 * measured at five widths in 07.1 and stays untouched.
 *
 * LAYOUT ONLY (D-149). `pqcText` -- one call per open row -- chose every word, every
 * figure and every note from `observation.pqc`, the route session's own verdict (D-56).
 * Nothing here branches on a bucket string. The group id is built from `regionId` (the
 * caller's `row.id`, T-06-29), never from wire text; the bucket and source travel only in
 * `data-*` VALUES and titles, React-escaped (T-07.2-31). PMF and Mobile are not part of this section: they sit in the
 * collector-fields row above it (D-607, D-630). No group-management cipher or handshake
 * fact is rendered here even if the payload carries one (D-164). Nothing in
 * the section is focusable and it makes no request (D-113).
 */
function PostQuantum({
  observation,
  regionId,
}: {
  observation: ApObservation;
  regionId: string;
}) {
  const p = pqcText(observation.pqc);
  const titleId = `${regionId}-pqc`;
  const title = (
    <p id={titleId} className="network-detail__caption-line">
      Post-quantum
    </p>
  );

  if ("absent" in p) {
    return (
      <div className="network-detail__pqc" role="group" aria-labelledby={titleId}>
        {title}
        <p className="network-detail__muted">
          <UnknownValue title={p.title} />{" "}
          <span className="network-detail__muted" title={p.title}>
            not reported
          </span>
        </p>
      </div>
    );
  }

  return (
    <div
      className="network-detail__pqc"
      role="group"
      aria-labelledby={titleId}
      data-pqc={p.bucket ?? ""}
      data-pqc-source={p.source ?? ""}
    >
      {title}
      <p className="network-detail__pqc-lead">
        <PqcChip bucket={p.bucket} source={p.source} />
        <span>{p.basis}</span>
      </p>
      <dl className="network-detail__facts network-detail__pqc-facts">
        <Fact term="Key establishment">
          {p.akmsAbsentTitle !== null ? (
            <NotCaptured title={p.akmsAbsentTitle} />
          ) : (
            <PqcItems items={p.akms} />
          )}
        </Fact>
        <Fact term="Ciphers offered">
          {p.ciphersCsv !== null ? (
            <>
              <span className="network-detail__mono">
                <CaptureText text={p.ciphersCsv} />
              </span>
              <span className="network-detail__muted"> (key size not recorded)</span>
            </>
          ) : p.ciphersAbsentTitle !== null ? (
            <NotCaptured title={p.ciphersAbsentTitle} />
          ) : (
            <PqcItems items={p.ciphers} />
          )}
        </Fact>
        <Fact term="Evidence">
          <span
            className={p.source === null ? "network-detail__muted" : undefined}
            title={p.evidenceTitle}
          >
            {p.evidence}
          </span>
        </Fact>
        <Fact term="PQ bits">
          {p.bits.kind === "figure" ? (
            <span title={p.bits.title}>
              <span className="network-detail__mono" aria-hidden="true">
                {p.bits.figure}
              </span>
              <span className="network-detail__muted" aria-hidden="true">
                {p.bits.detailSuffix}
              </span>
              <span className="visually-hidden">{p.bits.spoken}</span>
            </span>
          ) : (
            <>
              <UnknownValue title={p.bits.title} />{" "}
              <span className="network-detail__muted" title={p.bits.title}>
                {p.bits.cause}
              </span>
            </>
          )}
        </Fact>
        <Fact term="≈ NIST level">
          {p.nist.kind === "unknown" ? (
            <UnknownValue title={p.nist.title} />
          ) : (
            <span
              className={p.nist.kind === "none" ? "pqc-nist pqc-nist--none" : "pqc-nist"}
              title={p.nist.title}
            >
              <span aria-hidden="true">{p.nist.visible}</span>
              <span className="visually-hidden">{p.nist.spoken}</span>
            </span>
          )}
        </Fact>
      </dl>
      {p.notes.length > 0 ? (
        <div className="network-detail__pqc-notes">
          {p.notes.map((note, index) => (
            <p key={index} className="network-detail__muted">
              {note}
            </p>
          ))}
        </div>
      ) : null}
      {p.rawFamily === "kismet" ? (
        <p className="network-detail__muted network-detail__pqc-raw">
          {PQC_KISMET_RAW_LEAD}
          <RawValue value={p.raw.privacy} />
        </p>
      ) : (
        <p className="network-detail__muted network-detail__pqc-raw">
          {"airodump CSV: privacy "}
          <RawValue value={p.raw.privacy} />
          {" · cipher "}
          <RawValue value={p.raw.cipher} />
          {" · auth "}
          <RawValue value={p.raw.auth} />
        </p>
      )}
    </div>
  );
}

/** An absent AKM or cipher list: the dash plus its visible cause, both titled (07.1). */
function NotCaptured({ title }: { title: string }) {
  return (
    <>
      <UnknownValue title={title} />{" "}
      <span className="network-detail__muted" title={title}>
        not captured
      </span>
    </>
  );
}

/**
 * AKM or cipher items (UI-SPEC § 6): `{name} {selector}`, `{name} ({token})` or
 * `unrecognised {selector}`. Each item is a nowrap span, and the ` · ` separators are
 * plain text, so a long list wraps between items, never inside one.
 */
function PqcItems({ items }: { items: PqcItem[] }) {
  return (
    <>
      {items.map((item, index) => (
        <span key={index}>
          {index > 0 ? " · " : null}
          <span className="network-detail__pqc-item">
            {item.unrecognised ? (
              <>
                <span className="network-detail__muted">unrecognised</span>{" "}
                <span className="network-detail__mono network-detail__muted">
                  <CaptureText text={item.selector ?? item.token ?? ""} />
                </span>
              </>
            ) : item.selector !== null ? (
              <>
                {item.name}{" "}
                <span className="network-detail__mono network-detail__muted">
                  {item.selector}
                </span>
              </>
            ) : (
              <>
                {item.name}
                {item.token ? (
                  <>
                    {" "}
                    <span className="network-detail__muted">{`(${item.token})`}</span>
                  </>
                ) : null}
              </>
            )}
          </span>
        </span>
      ))}
    </>
  );
}

/**
 * One raw-line value (UI-SPEC § 8): verbatim in mono, `(empty)`, or not recorded. The
 * verbatim value is capture text, so it goes through CaptureText (T-24-38, 261018-px9):
 * a bidi or control character shows as a visible token, never live.
 */
function RawValue({ value }: { value: PqcRawValue }) {
  if (value.kind === "value") {
    return (
      <span className="network-detail__mono">
        <CaptureText text={value.text} />
      </span>
    );
  }
  if (value.kind === "empty") {
    return <span className="network-detail__muted">(empty)</span>;
  }
  return <UnknownValue title={value.title} />;
}

/* ---------------------------------------------------------------------------------- *
 * § 15. The associated-clients sub-table (D-118..D-121)
 * ---------------------------------------------------------------------------------- */

const CLIENTS_EMPTY = "No clients were seen associated with this AP in this session.";

/**
 * Every client associated with this AP in THIS session, uncapped (D-121), in D-118's
 * order.
 */
function ClientsSection({ observation }: { observation: ApObservation }) {
  return (
    <ClientsTable
      clients={observation.clients}
      caption={`Associated clients · ${count(observation.clients.length)}`}
      emptyCaption="Associated clients · 0"
      emptyText={CLIENTS_EMPTY}
    />
  );
}
