/**
 * `ReportSection` -- one section of a run, drawn for the run view (D-276, D-279, D-280,
 * D-281, D-289, A-10.2-2, A-10.2-3, R-10.2-3).
 *
 * Dispatches on the section type and each side's status. The 07.4 posture pieces and the
 * 10.1 cells are imported, never copied: `cardCopy(key, p, { report: true })` yields
 * cards with no links, so the run view and the exported file read alike. Nothing here
 * derives a figure; the deltas, denominators and counts are the server's.
 *
 * In comparison mode the deltas table comes first, then the parse-state note when
 * served, then the sides: posture cards interleave A1, B1, A2, B2 when each side is one
 * session with the same card order, query tables stack A then B. Every wire string
 * (names, ESSIDs, text bodies) reaches the DOM as React text.
 */

import { Fragment, type ReactNode } from "react";

import type {
  PqcPosture,
  ReportCrossSession,
  ReportAsOf,
  ReportPostureEntry,
  ReportSavedQueryRef,
  ReportSectionOut,
  ReportSide,
} from "../api/types.ts";
import {
  CAPTURED_HEADING,
  CAPTURED_LEAD,
  EXPOSURE_HEADING,
  exposureLead,
  notParsedNotice,
  cardCopy,
  capturedCard,
  contextLine,
  methodNote,
} from "../format/posture.ts";
import {
  NO_SESSIONS_SENTENCE,
  QUERY_ASKED,
  REPORT_ZERO_AP_BODY,
  ZERO_AP_HEADING,
  asOfLine,
  asOfText,
  parseStateNote,
  sectionHeading,
  sideHeading,
  sideTag,
  textSectionName,
} from "../format/report.ts";
import {
  CHANGES_HEADERS,
  EARLIEST,
  NO_SECURITY_CHANGES,
  OPEN_IN_COMPARISON_TABLE,
  SECURITY_CHANGES_HEADING,
  WARNING_GLYPH,
  changesMore,
  comparabilitySentence,
  directionGlyph,
  directionWord,
  driveCountUnavailable,
  driveLetter,
  headlineLeadIn,
  radiusLine,
  randomizedLine,
  securityExplainedLine,
  stripText,
  UNORDERED_PREFIX,
  UNORDERED_SUFFIX,
} from "../format/compare.ts";
import { DEFAULT_RADIUS_M } from "../format/compareRadius.ts";
import { compareUrl } from "../format/crossView.ts";
import { SCOPE_ONLY_NOTE } from "../format/report.ts";
import { CaptureText } from "./CaptureText.tsx";
import { DriveName } from "./ComparabilityBlock.tsx";
import { SecurityChangeMark } from "./SecurityChangeMark.tsx";
import { SsidCell } from "./SsidCell.tsx";
import { PostureCard } from "./PostureCard.tsx";
import { ReportDeltas } from "./ReportDeltas.tsx";
import { ReportQueryTable } from "./ReportQueryTable.tsx";
import { ReportRefusal } from "./ReportRefusal.tsx";
import { ReportSummaryTable } from "./ReportSummaryTable.tsx";
import "./ReportSection.css";

export interface ReportSectionProps {
  section: ReportSectionOut;
  reportId: number;
  scopeLabels: { a: string; b: string | null };
}

const REPORT = { report: true } as const;

function ZeroAp() {
  return (
    <div className="report-section__zero" data-testid="section-pqc-zero">
      <p className="report-section__zero-heading">{ZERO_AP_HEADING}</p>
      <p className="report-section__muted">{REPORT_ZERO_AP_BODY}</p>
    </div>
  );
}

/** The context line, method note and not-parsed notice of one posture. */
function PostureLead({ p }: { p: PqcPosture }) {
  const context = contextLine(p);
  const method = methodNote(p);
  return (
    <>
      <p className="report-section__muted" title={context.title} data-testid="report-pqc-context">
        {context.text}
      </p>
      <p className="report-section__muted" title={method.title ?? undefined}>
        {method.text}
      </p>
      {p.beacons === "not_parsed" ? (
        <p className="report-section__notice" data-testid="pqc-not-parsed-notice">
          {notParsedNotice(p)}
        </p>
      ) : null}
    </>
  );
}

/** One session's posture, the 07.4 body order, with no links. */
function PostureBody({ entry, idPrefix }: { entry: ReportPostureEntry; idPrefix: string }) {
  const p = entry.posture;
  if (p.aps === 0) return <ZeroAp />;
  return (
    <div className="report-section__posture" data-testid="report-posture">
      <PostureLead p={p} />
      <p className="report-section__subhead">{EXPOSURE_HEADING}</p>
      <p className="report-section__muted">{exposureLead(p)}</p>
      <div className="report-section__grid">
        {p.card_order.map((key) => {
          const view = cardCopy(key, p, REPORT);
          return view === null ? null : (
            <PostureCard key={key} view={view} headingLevel={5} idPrefix={idPrefix} />
          );
        })}
      </div>
      <p className="report-section__subhead">{CAPTURED_HEADING}</p>
      <p className="report-section__muted">{CAPTURED_LEAD}</p>
      <div className="report-section__grid report-section__grid--single">
        <PostureCard view={capturedCard(p, REPORT)} headingLevel={5} idPrefix={idPrefix} />
      </div>
    </div>
  );
}

function SideBlock({ heading, children }: { heading: string | null; children: ReactNode }) {
  return (
    <div className="report-section__side">
      {heading === null ? null : <h4 className="report-section__side-heading">{heading}</h4>}
      {children}
    </div>
  );
}

/** A side's non-ok, non-query arm: refused, or no sessions in scope. */
function NonOkArm({
  side,
  reportId,
}: {
  side: ReportSide;
  reportId: number;
}): ReactNode | null {
  if (side.status === "refused" && side.refusal !== null) {
    return <ReportRefusal refusal={side.refusal} editHref={`/reports/${reportId}/edit`} />;
  }
  if (side.status === "no_sessions") {
    return (
      <p className="report-section__muted" data-testid="section-no-sessions">
        {NO_SESSIONS_SENTENCE}
      </p>
    );
  }
  return null;
}

/** Everything one side of one section shows, by type. */
function SideBody({
  section,
  side,
  reportId,
  heading,
  nested,
  sideLetter,
}: {
  section: ReportSectionOut;
  side: ReportSide;
  reportId: number;
  heading: string;
  /** `a` or `b`: with the section index and session position it makes card ids unique. */
  sideLetter: "a" | "b";
  /** In a comparison side block the session headings drop a level under the side heading. */
  nested: boolean;
}) {
  const Session = nested ? "h5" : "h4";
  if (section.type === "query") {
    if (side.status === "refused" && side.refusal !== null) {
      return <ReportRefusal refusal={side.refusal} editHref={`/reports/${reportId}/edit`} />;
    }
    return <ReportQueryTable side={side} savedQuery={section.saved_query} heading={heading} />;
  }
  const arm = NonOkArm({ side, reportId });
  if (arm !== null) return <>{arm}</>;
  if (section.type === "pqc") {
    return (
      <>
        {(side.posture ?? []).map((entry, at) => (
          <div className="report-section__session" key={entry.as_of.session_key}>
            <Session className="report-section__session-heading">{asOfText(entry.as_of)}</Session>
            <PostureBody
              entry={entry}
              idPrefix={`report-section-${section.index}-${sideLetter}${at}`}
            />
          </div>
        ))}
      </>
    );
  }
  if (section.type === "summary") {
    return (
      <>
        {(side.summary ?? []).map((entry) => (
          <div className="report-section__session" key={entry.as_of.session_key}>
            <Session className="report-section__session-heading">{asOfText(entry.as_of)}</Session>
            <ReportSummaryTable card={entry.card} />
          </div>
        ))}
      </>
    );
  }
  return null;
}

/** One posture per side, same card order: A1, B1, A2, B2. Null when it cannot interleave. */
function interleaved(n: number, a: ReportSide, b: ReportSide): ReactNode | null {
  if (a.status !== "ok" || b.status !== "ok") return null;
  if (a.posture?.length !== 1 || b.posture?.length !== 1) return null;
  const pa = a.posture[0];
  const pb = b.posture[0];
  if (pa.posture.aps === 0 || pb.posture.aps === 0) return null;
  const orderA = pa.posture.card_order;
  const orderB = pb.posture.card_order;
  if (orderA.length !== orderB.length || orderA.some((k, i) => k !== orderB[i])) return null;

  const tagFor = (side: "A" | "B", asOf: ReportAsOf) => sideTag(side, asOfText(asOf));
  const pair = (key: string, a1: PqcPosture, b1: PqcPosture, captured: boolean) =>
    [
      ["A", a1, pa.as_of] as const,
      ["B", b1, pb.as_of] as const,
    ].map(([side, p, asOf]) => {
      const view = captured ? capturedCard(p, REPORT) : cardCopy(key, p, REPORT);
      return view === null ? null : (
        <div className="report-section__cell" key={`${side}-${key}`} data-side={side}>
          <p className="report-section__side-tag">{tagFor(side, asOf)}</p>
          <PostureCard
            view={view}
            headingLevel={5}
            idPrefix={`report-section-${n}-${side.toLowerCase()}0`}
          />
        </div>
      );
    });

  return (
    <div className="report-section__posture" data-testid="report-posture-compared">
      <div className="report-section__grid">
        {(
          [
            ["A", pa],
            ["B", pb],
          ] as const
        ).map(([side, entry]) => (
          <div className="report-section__cell" key={side} data-side={side}>
            <p className="report-section__side-tag">{tagFor(side, entry.as_of)}</p>
            <PostureLead p={entry.posture} />
          </div>
        ))}
      </div>
      <h4 className="report-section__side-heading">{EXPOSURE_HEADING}</h4>
      <p className="report-section__muted">{exposureLead(pa.posture, pb.posture)}</p>
      <div className="report-section__grid">
        {orderA.map((key) => (
          <Fragment key={key}>{pair(key, pa.posture, pb.posture, false)}</Fragment>
        ))}
      </div>
      <h4 className="report-section__side-heading">{CAPTURED_HEADING}</h4>
      <p className="report-section__muted">{CAPTURED_LEAD}</p>
      <div className="report-section__grid">{pair("captured", pa.posture, pb.posture, true)}</div>
    </div>
  );
}

function QueryAsked({ saved }: { saved: ReportSavedQueryRef }) {
  return (
    <details className="report-section__asked">
      <summary>{QUERY_ASKED}</summary>
      <p className="report-section__muted">{saved.name}</p>
      {/* The canonical text can carry a session key (capture text, D-370), so it goes
          through CaptureText at this display boundary; the stored text is unchanged
          (D-355, CR-01). */}
      <pre className="report-section__canonical">
        <CaptureText text={saved.canonical} />
      </pre>
    </details>
  );
}

/** The cross-session section of a run (UI-SPEC 7). Every figure and sentence is served or built by compare.ts. */
function CrossSessionBody({ cs }: { cs: ReportCrossSession }) {
  const un = cs.unavailable;
  if (un !== null) {
    return (
      <p className="report-section__notice" data-testid="cross-unavailable">
        {un.reason === "unordered" ? (
          <>
            {UNORDERED_PREFIX}
            <DriveName label={un.label} sessionKey={un.session_key ?? ""} />
            {UNORDERED_SUFFIX}
          </>
        ) : (
          driveCountUnavailable(un.drive_count ?? 0)
        )}
      </p>
    );
  }
  const radius = cs.coverage_radius_m ?? DEFAULT_RADIUS_M;
  const isDefault = cs.radius_is_default ?? radius === DEFAULT_RADIUS_M;
  const h = cs.headline;
  const labelOf = new Map(cs.sessions.map((d) => [d.session_key, d.label] as const));
  const href = compareUrl(
    "table",
    cs.sessions.map((d) => d.session_key),
    {
      randomized: "exclude",
      hideSelf: false,
      status: "changed",
      radiusM: String(radius),
    },
  );
  const explainedLine = h === null ? null : securityExplainedLine(h.security_explained.count);
  return (
    <div className="report-section__cross" data-testid="cross-session">
      <ol className="report-section__drives">
        {cs.sessions.map((d, i) => (
          <li key={d.session_key} className="report-section__drive">
            <span className="report-section__drive-letter">{driveLetter(i)}</span>
            <span>
              <DriveName label={d.label} sessionKey={d.session_key} />
              {d.role === "baseline" ? EARLIEST : ""}
            </span>
          </li>
        ))}
      </ol>
      <a className="report-section__link" href={href} data-testid="cross-open-table">
        {OPEN_IN_COMPARISON_TABLE}
      </a>
      <p className="report-section__muted">{radiusLine(radius, isDefault)}</p>
      {h === null ? null : (
        <>
          <p data-testid="cross-strip-baseline">
            {`${headlineLeadIn(h.persisting.of, h.persisting.of_label)} ${stripText([
              { status: "persisting", count: h.persisting.count },
              { status: "changed", count: h.changed.count, downgrades: h.changed.downgrades },
              { status: "gone", count: h.gone.count },
              { status: "not_re_surveyed", count: h.not_re_surveyed.count },
            ])}`}
          </p>
          <p data-testid="cross-strip-new">
            {`${headlineLeadIn(h.new.of, h.new.of_label)} ${stripText([
              { status: "new", count: h.new.count },
              { status: "first_observed", count: h.first_observed.count },
            ])}`}
          </p>
          <p data-testid="cross-randomized">
            {randomizedLine(
              h.randomized.count,
              h.randomized.of,
              h.randomized.of_label,
              "exclude",
            )}
          </p>
        </>
      )}
      {(cs.comparability ?? []).flatMap((entry, i) => {
        if (entry.kind === "coverage_radius") return [];
        const parts = comparabilitySentence(
          entry.kind,
          entry.session_keys.map((k) => labelOf.get(k) ?? ""),
          entry.detail,
          entry.fields,
        );
        if (parts === null) return [];
        return [
          <p className="report-section__warning" key={i} data-testid="cross-warning">
            <span className="report-section__warning-glyph" aria-hidden="true">
              {WARNING_GLYPH}
            </span>{" "}
            {entry.session_keys.map((k, n) => (
              <Fragment key={k}>
                <DriveName label={labelOf.get(k) ?? null} sessionKey={k} />
                {n < parts.separators.length ? parts.separators[n] : ""}
              </Fragment>
            ))}
            {parts.text}
          </p>,
        ];
      })}
      <p className="report-section__subhead">{SECURITY_CHANGES_HEADING}</p>
      {cs.changes.length === 0 ? (
        <p className="report-section__muted">{NO_SECURITY_CHANGES}</p>
      ) : (
        <div className="report-summary">
          <table className="report-summary__table" data-testid="cross-changes">
            <thead>
              <tr>
                {CHANGES_HEADERS.map((hd) => (
                  <th key={hd} scope="col" className="report-section__th">
                    {hd}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {cs.changes.map((c, i) => (
                <tr key={i}>
                  <td>
                    <SsidCell essid={c.essid} hidden={c.hidden === true} is_self={false} />
                  </td>
                  <td className="report-summary__value--mono">
                    <CaptureText text={c.bssid} />
                  </td>
                  <td>
                    <SecurityChangeMark
                      from={c.security_from}
                      to={c.security_to}
                      direction={c.security_direction}
                      showDirection={false}
                    />
                  </td>
                  <td>
                    {directionWord(c.security_direction) === "" ? null : (
                      <>
                        <span aria-hidden="true">{directionGlyph(c.security_direction)}</span>{" "}
                        {directionWord(c.security_direction)}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cs.capped ? <p className="report-section__muted">{changesMore(cs.changes_more)}</p> : null}
      {explainedLine === null ? null : (
        <p className="report-section__muted" data-testid="cross-explained">
          {explainedLine}
        </p>
      )}
    </div>
  );
}

const statusId = (s: ReportSide | null) => (s === null ? "none" : s.status);

export function ReportSection({ section, reportId, scopeLabels }: ReportSectionProps) {
  const n = section.index;
  const titleId = `report-section-${n}-title`;
  const heading = sectionHeading(section);
  const a = section.a;
  const b = section.b;
  const comparing = b !== null;

  let asOf: ReactNode = null;
  if (section.type !== "text" && a !== null) {
    if (b === null || section.type === "compare") {
      const line = asOfLine(a.as_of);
      asOf = line === null ? null : <p className="report-section__asof">{line}</p>;
    } else {
      const la = asOfLine(a.as_of);
      const lb = asOfLine(b.as_of);
      asOf = (
        <>
          {la === null ? null : (
            <p className="report-section__asof">{`Scope A · ${la}`}</p>
          )}
          {lb === null ? null : (
            <p className="report-section__asof">{`Scope B · ${lb}`}</p>
          )}
        </>
      );
    }
  }

  let body: ReactNode;
  if (section.type === "text") {
    body = (
      <p className="report-section__text" data-testid="report-text">
        {section.text}
      </p>
    );
  } else if (a === null) {
    body = null;
  } else if (section.type === "compare") {
    body = (
      <>
        {section.delta_note === "scope_only" ? (
          <p className="report-section__notice" data-testid="report-scope-only-note">
            {SCOPE_ONLY_NOTE}
          </p>
        ) : null}
        {a.cross_session === null ? null : <CrossSessionBody cs={a.cross_session} />}
      </>
    );
  } else if (!comparing) {
    body = (
      <SideBody
        section={section}
        side={a}
        reportId={reportId}
        heading={heading ?? ""}
        nested={false}
        sideLetter="a"
      />
    );
  } else {
    const note = section.parse_note;
    const joined = section.type === "pqc" ? interleaved(n, a, b) : null;
    // UI-SPEC section 7: the Scope A / Scope B columns ARE the summary when each scope
    // is one session and the deltas were served.
    const summaryInDeltas =
      section.type === "summary" &&
      section.deltas !== null &&
      a.summary?.length === 1 &&
      b.summary?.length === 1;
    body = (
      <>
        <ReportDeltas section={section} />
        {note === null ? null : (
          <p className="report-section__notice" data-testid="report-parse-note">
            {parseStateNote(note.csv_side, note.ie_side)}
          </p>
        )}
        {joined !== null ? (
          joined
        ) : summaryInDeltas ? null : (
          <>
            <SideBlock heading={sideHeading("A", scopeLabels.a)}>
              <SideBody
                section={section}
                side={a}
                reportId={reportId}
                heading={heading ?? ""}
                nested
                sideLetter="a"
              />
            </SideBlock>
            <SideBlock heading={sideHeading("B", scopeLabels.b ?? "")}>
              <SideBody
                section={section}
                side={b}
                reportId={reportId}
                heading={heading ?? ""}
                nested
                sideLetter="b"
              />
            </SideBlock>
          </>
        )}
      </>
    );
  }

  const statusTag = statusId(a);
  return (
    <div
      className="report-section"
      role="group"
      aria-labelledby={titleId}
      data-section-type={section.type}
      data-section-status={statusTag}
      data-testid={`report-section-${n}`}
    >
      <h3
        id={titleId}
        className={section.type === "text" ? "visually-hidden" : "report-section__heading"}
      >
        {section.type === "text" ? textSectionName(n) : heading}
      </h3>
      {asOf}
      {section.type === "query" && section.saved_query !== null ? (
        <QueryAsked saved={section.saved_query} />
      ) : null}
      {body}
    </div>
  );
}
