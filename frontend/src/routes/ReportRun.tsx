/**
 * `ReportRun` -- the run view at `/reports/:id` (10.2-UI-SPEC § 3; D-277, D-279, D-280,
 * D-283, D-287, D-288, R-10.2-9).
 *
 * **The URL is the run; the scope panel edits a draft.** Opening the view runs the report
 * once with the URL's `scope` / `compare_to` (raw text, sent untouched: the server is the
 * one validator, T-10.2-81) or, when the URL names none, with the server's stored default.
 * `decodeScope` only seeds the draft the pickers show. A draft change requests nothing
 * (T-10.2-85); `Run report` pushes the URL and the run follows it, so Back / Forward
 * rebuild the draft from the URL.
 *
 * **Sections render through `ReportSection`**, in the model's order; the browser never
 * filters, sorts, counts, subtracts or rounds a figure. There is no reveal control for
 * probed SSIDs (D-283): the redaction line is always shown.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { exportReport, reportRunParams, useReport, useReportRun, useSessions } from "../api/queries.ts";
import type { ReportScope } from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { CaptureText } from "../components/CaptureText.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { ReportSection } from "../components/ReportSection.tsx";
import { ScopePicker } from "../components/ScopePicker.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import { EDIT_SCOPE, keyTitle, reportDeletedParts } from "../format/session.ts";
import {
  BACK_TO_REPORTS,
  COMPARE_LABEL,
  EDIT_REPORT,
  EXPORT_HTML,
  EXPORTING,
  EXPORT_NOTE,
  GO_TO_REPORTS,
  INVALID_ID_BODY,
  INVALID_ID_HEADING,
  NOT_FOUND_BODY,
  NOT_FOUND_HEADING,
  NO_SESSIONS_MATCH,
  REDACTION_LINE,
  RUN_EDITED_NOTICE,
  RUN_REPORT,
  SCOPE_LABEL,
  SKELETON_REPORT,
  SKELETON_RUN,
  comparedWithLine,
  computedLine,
  decodeScope,
  encodeScope,
  exportDone,
  runSettled,
  runSubline,
  updatedLabel,
  scopeDescription,
  scopeLine,
  undatableDisclosure,
} from "../format/report.ts";
import "./ReportRun.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

const EMPTY_SCOPE: ReportScope = { kind: "sessions", sessions: [] };

interface Draft {
  /** The URL state this draft was seeded from. */
  key: string;
  a: ReportScope;
  /** `null` = not comparing. */
  b: ReportScope | null;
}

/** The report's stored default scope, read out of the canonical definition text. */
function storedScope(definition: string | undefined): ReportScope {
  if (definition === undefined) return EMPTY_SCOPE;
  try {
    const parsed: unknown = JSON.parse(definition);
    if (parsed !== null && typeof parsed === "object" && "default_scope" in parsed) {
      const scope = decodeScope(JSON.stringify((parsed as { default_scope: unknown }).default_scope));
      if (scope !== null) return scope;
    }
  } catch {
    // fall through to the empty scope; the server judges the definition
  }
  return EMPTY_SCOPE;
}

/**
 * The stored definition's section count, or `null` when it cannot be read (WR-08). The
 * sub-line uses it until a run settles, so a pending or refused run never reads as
 * "0 sections"; an unreadable definition states no count at all.
 */
function storedSectionCount(definition: string | undefined): number | null {
  if (definition === undefined) return null;
  try {
    const parsed: unknown = JSON.parse(definition);
    if (parsed !== null && typeof parsed === "object" && "sections" in parsed) {
      const sections = (parsed as { sections: unknown }).sections;
      if (Array.isArray(sections)) return sections.length;
    }
  } catch {
    // fall through: no count is stated rather than a made-up one
  }
  return null;
}

/** A draft's identity for the edited test: the wire text of what a run would send. */
const draftText = (a: ReportScope, b: ReportScope | null): string =>
  JSON.stringify([encodeScope(a), b === null ? null : encodeScope(b)]);

export function ReportRun() {
  useEffect(() => {
    document.title = pageTitle("reportRun");
  }, []);
  const params = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const idText = params.id;
  const idValid = idText !== undefined && /^\d+$/.test(idText);
  const id = idValid ? Number(idText) : Number.NaN;

  // Raw URL text: sent to the server exactly as written (T-10.2-81).
  const scopeParam = searchParams.get("scope");
  const compareParam = searchParams.get("compare_to");
  const runParams = reportRunParams({ scope: scopeParam, compareTo: compareParam });

  const report = useReport(id, idValid);
  const run = useReportRun(id, runParams, idValid);
  const sessions = useSessions();

  const definition = report.data?.definition;
  const seedKey = `${scopeParam ?? ""}\u0000${compareParam ?? ""}\u0000${scopeParam === null ? (definition ?? "") : ""}`;
  const seed: Draft = (() => {
    const stored = storedScope(definition);
    const a = (scopeParam === null ? null : decodeScope(scopeParam)) ?? stored;
    const b = compareParam === null ? null : (decodeScope(compareParam) ?? EMPTY_SCOPE);
    return { key: seedKey, a, b };
  })();

  const [held, setHeld] = useState<Draft>(seed);
  let draft = held;
  if (held.key !== seedKey) {
    draft = seed;
    setHeld(seed);
  }
  const edited = draftText(draft.a, draft.b) !== draftText(seed.a, seed.b);
  const comparing = draft.b !== null;

  const headingId = useId();
  const noticeId = useId();
  const refusalId = useId();
  const scopeBRef = useRef<HTMLDivElement>(null);
  const focusB = useRef(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<unknown>(null);
  const [exported, setExported] = useState<string | null>(null);

  useEffect(() => {
    if (!focusB.current) return;
    focusB.current = false;
    scopeBRef.current?.querySelector<HTMLButtonElement>(".scope-picker__kind")?.focus();
  });

  function setA(a: ReportScope) {
    setHeld({ ...draft, a });
  }
  function setB(b: ReportScope) {
    setHeld({ ...draft, b });
  }
  function toggleCompare(on: boolean) {
    if (on) focusB.current = true;
    setHeld({ ...draft, b: on ? EMPTY_SCOPE : null });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!edited && scopeParam !== null) {
      // The URL already is this run: run it again instead of pushing a duplicate entry.
      void run.refetch();
      return;
    }
    const next = new URLSearchParams();
    next.set("scope", encodeScope(draft.a));
    if (draft.b !== null) next.set("compare_to", encodeScope(draft.b));
    setExportError(null);
    setExported(null);
    setSearchParams(next);
  }

  async function exportHtml() {
    setExporting(true);
    setExportError(null);
    setExported(null);
    try {
      // The URL's run, never the unrun draft (D-287, T-10.2-82).
      const { blob, filename } = await exportReport(id, runParams);
      const name = filename ?? "report.html";
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
      setExported(exportDone(report.data?.name ?? "", name));
    } catch (err) {
      setExportError(err);
    } finally {
      setExporting(false);
    }
  }

  // --- Early states ---
  if (!idValid) {
    return (
      <section className="report-run" data-testid="report-invalid-id">
        <EmptyState
          heading={INVALID_ID_HEADING}
          body={INVALID_ID_BODY}
          action={{ label: GO_TO_REPORTS, onClick: () => void navigate("/reports") }}
        />
      </section>
    );
  }
  if (report.error !== null && report.error !== undefined) {
    if (report.error instanceof ApiError && report.error.status === 404) {
      return (
        <section className="report-run" data-testid="report-not-found">
          <EmptyState
            heading={NOT_FOUND_HEADING}
            body={NOT_FOUND_BODY}
            action={{ label: GO_TO_REPORTS, onClick: () => void navigate("/reports") }}
          />
        </section>
      );
    }
    return (
      <section className="report-run">
        <Refusal error={report.error} onRetry={() => void report.refetch()} />
      </section>
    );
  }
  if (report.data === undefined) {
    return (
      <section className="report-run">
        <Skeleton variant="rows" count={4} label={SKELETON_REPORT} />
      </section>
    );
  }

  // --- Run errors (R6-R9) ---
  const runError: unknown = run.error ?? null;
  const operand = runError instanceof ApiError ? (runError.refusal?.operand ?? "") : "";
  const scoped = runError instanceof ApiError && runError.status === 422;
  const markA = scoped && operand.startsWith("scope");
  const markB = scoped && operand.startsWith("compare_to");
  const definitionInvalid = scoped && !markA && !markB;
  const conflict = runError instanceof ApiError && runError.status === 409;
  const deletedRef = runError instanceof ApiError ? (runError.refusal?.deleted ?? null) : null;

  const data = run.data;
  const stale = data !== undefined && run.isFetching;
  const empty =
    data !== undefined &&
    data.scope.sessions.length === 0 &&
    (data.compare_to === null || data.compare_to.sessions.length === 0);
  const disclosures =
    data === undefined
      ? []
      : [undatableDisclosure(data.scope.undatable), data.compare_to === null ? null : undatableDisclosure(data.compare_to.undatable)].filter(
          (x): x is string => x !== null,
        );
  const settled = data !== undefined && run.isSuccess && !run.isFetching;
  const sectionTotal = data?.report.section_count ?? storedSectionCount(report.data.definition);

  return (
    <section className="report-run" aria-labelledby={headingId}>
      <h1 className="visually-hidden">{VIEW_LABEL.reportRun}</h1>
      <div className="report-run__toolbar">
        <Link to="/reports" className="btn btn--secondary">
          {BACK_TO_REPORTS}
        </Link>
        <Link to={`/reports/${id}/edit`} className="btn btn--secondary">
          {EDIT_REPORT}
        </Link>
      </div>
      <div className="report-run__title">
        <h2 id={headingId} className="report-run__heading">
          {report.data.name}
        </h2>
        <p className="report-run__muted">
          {sectionTotal === null
            ? updatedLabel(utcIsoToLocalDisplay(report.data.updated_utc))
            : runSubline(sectionTotal, utcIsoToLocalDisplay(report.data.updated_utc))}
        </p>
      </div>

      <form className="report-run__panel" aria-labelledby={`${headingId}-scope`} onSubmit={submit}>
        <h3 id={`${headingId}-scope`} className="visually-hidden">
          {SCOPE_LABEL}
        </h3>
        <div className="report-run__row">
          <span className="report-run__label" aria-hidden="true">
            {comparing ? `${SCOPE_LABEL} A` : SCOPE_LABEL}
          </span>
          <ScopePicker
            label={comparing ? `${SCOPE_LABEL} A` : SCOPE_LABEL}
            value={draft.a}
            sessions={sessions.data}
            invalid={markA}
            describedBy={markA ? refusalId : undefined}
            onChange={setA}
          />
        </div>
        <label className="report-run__compare">
          <input
            type="checkbox"
            className="report-run__checkbox"
            checked={comparing}
            onChange={(event) => toggleCompare(event.target.checked)}
          />
          {COMPARE_LABEL}
        </label>
        {draft.b !== null ? (
          <div className="report-run__row" ref={scopeBRef}>
            <span className="report-run__label" aria-hidden="true">
              {`${SCOPE_LABEL} B`}
            </span>
            <ScopePicker
              label={`${SCOPE_LABEL} B`}
              value={draft.b}
              sessions={sessions.data}
              invalid={markB}
              describedBy={markB ? refusalId : undefined}
              onChange={setB}
            />
          </div>
        ) : null}

        <div className="report-run__commands">
          <Button
            variant={edited ? "primary" : "secondary"}
            type="submit"
            aria-describedby={edited ? noticeId : undefined}
          >
            {RUN_REPORT}
          </Button>
          <Button
            variant="secondary"
            type="button"
            disabled={exporting}
            aria-busy={exporting}
            onClick={() => void exportHtml()}
          >
            {exporting ? EXPORTING : EXPORT_HTML}
          </Button>
        </div>
        {edited ? (
          <p id={noticeId} className="report-run__note" data-testid="report-run-edited">
            {RUN_EDITED_NOTICE}
          </p>
        ) : null}
        <p className="report-run__note">
          {EXPORT_NOTE} {REDACTION_LINE}
        </p>
        {exported !== null ? (
          <p className="report-run__note" role="status" data-testid="export-status">
            {exported}
          </p>
        ) : null}
        {exportError !== null ? (
          <div data-testid="report-export-refused">
            <Refusal error={exportError} />
          </div>
        ) : null}
      </form>

      <p className="visually-hidden" role="status" data-testid="report-run-status">
        {settled && data !== undefined ? runSettled(data.sections.length) : ""}
      </p>

      {runError !== null ? (
        <div className="report-run__refusal" data-testid={conflict ? "report-run-changed" : "report-run-refused"}>
          {deletedRef !== null ? (
            <p id={refusalId} className="report-run__deleted">
              {(() => {
                const parts = reportDeletedParts(report.data.name, utcIsoToLocalDisplay(deletedRef.deleted_utc));
                return (
                  <>
                    {parts.before}
                    <CaptureText text={deletedRef.label} />
                    {parts.after}
                  </>
                );
              })()}
            </p>
          ) : (
            <Refusal
              id={refusalId}
              error={runError}
              onRetry={scoped ? undefined : () => void run.refetch()}
            />
          )}
          {deletedRef !== null ? (
            <Link to={`/reports/${id}/edit`} className="btn btn--secondary">
              {EDIT_SCOPE}
            </Link>
          ) : null}
          {definitionInvalid && deletedRef === null ? (
            <Link to={`/reports/${id}/edit`} className="btn btn--secondary">
              {EDIT_REPORT}
            </Link>
          ) : null}
        </div>
      ) : data === undefined ? (
        <Skeleton variant="cards" count={3} label={SKELETON_RUN} />
      ) : (
        <div
          className={stale ? "report-run__result report-run__result--stale" : "report-run__result"}
          aria-busy={stale ? true : undefined}
          data-testid="report-run-result"
        >
          <div className="report-run__header">
            <p
              className="report-run__scope"
              title={data.scope.sessions.map((s) => escapeCapture(keyTitle(s.session_key))).join("\n") || undefined}>
              {scopeLine(scopeDescription(data.scope))}
            </p>
            {data.compare_to === null ? null : (
              <p className="report-run__scope">{comparedWithLine(scopeDescription(data.compare_to))}</p>
            )}
            {disclosures.map((text) => (
              <p key={text} className="report-run__muted">
                {text}
              </p>
            ))}
            {empty ? <p className="report-run__scope">{NO_SESSIONS_MATCH}</p> : null}
            <p className="report-run__muted" title={data.generated_utc}>
              {computedLine(utcIsoToLocalDisplay(data.generated_utc))}
            </p>
          </div>
          <div className="report-run__sections">
            {data.sections.map((section) => (
              <ReportSection
                key={section.index}
                section={section}
                reportId={id}
                scopeLabels={{
                  a: scopeDescription(data.scope),
                  b: data.compare_to === null ? null : scopeDescription(data.compare_to),
                }}
              />
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
