/**
 * `Reports` -- the report list at `/app/reports` (D-288, RPT-01; 10.2-UI-SPEC § 1).
 *
 * **Report names are untrusted text.** A name is rendered only as a React text child (and in
 * `title` / `aria-label` attribute values); no id, class or selector is built from one.
 *
 * **Delete is two steps.** `Delete` swaps the row's actions for an inline confirmation with
 * focus on `Keep report`, the safe default; Escape keeps (A-10.2-6, T-10.2-68). Links are
 * router-relative: no `/app` prefix and no absolute URL (D-18, T-10.2-69).
 *
 * Accent budget (R-10.2-13): the header `New report` is secondary; the empty state's own
 * `New report` is the one accent fill.
 */

import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useDeleteReport, useReports } from "../api/queries.ts";
import type { ReportSummary } from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import {
  DELETE,
  DELETE_REPORT,
  EDIT,
  KEEP_REPORT,
  LIST_EMPTY_BODY,
  LIST_EMPTY_HEADING,
  NEW_REPORT,
  REPORTS_HEADING,
  REPORTS_SUBLINE,
  SKELETON_LIST,
  deleteConfirm,
  deleteReportName,
  deleted,
  editReportName,
  sectionCount,
  updatedLabel,
} from "../format/report.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import "./Reports.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

interface RowProps {
  entry: ReportSummary;
  confirming: boolean;
  setConfirming: (on: boolean) => void;
  onDeleted: (entry: ReportSummary) => void;
  registerName: (id: number, node: HTMLAnchorElement | null) => void;
}

function Row({ entry, confirming, setConfirming, onDeleted, registerName }: RowProps) {
  const remove = useDeleteReport();
  const keepRef = useRef<HTMLButtonElement>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const previous = useRef(false);

  // Focus follows the mode: onto the safe default, or back to the action that opened it.
  useEffect(() => {
    const was = previous.current;
    previous.current = confirming;
    if (was === confirming) return;
    if (confirming) keepRef.current?.focus();
    else deleteRef.current?.focus();
  }, [confirming]);

  function cancel() {
    remove.reset();
    setConfirming(false);
  }

  function escape(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    cancel();
  }

  return (
    <li className="reports__row" data-testid="report-row">
      <Link
        to={`/reports/${entry.id}`}
        className="reports__name"
        title={entry.name}
        ref={(node) => registerName(entry.id, node)}
      >
        {entry.name}
      </Link>
      <span className="reports__meta">{sectionCount(entry.sections)}</span>
      <span className="reports__meta">{updatedLabel(utcIsoToLocalDisplay(entry.updated_utc))}</span>
      {confirming ? (
        <div className="reports__confirm" onKeyDown={escape}>
          <p className="reports__sentence">{deleteConfirm(entry.name)}</p>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate(entry.id, { onSuccess: () => onDeleted(entry) })}
          >
            {DELETE_REPORT}
          </Button>
          <button type="button" ref={keepRef} className="btn btn--secondary" onClick={cancel}>
            {KEEP_REPORT}
          </button>
        </div>
      ) : (
        <span className="reports__actions">
          <Link
            to={`/reports/${entry.id}/edit`}
            className="btn btn--secondary"
            aria-label={editReportName(entry.name)}
          >
            {EDIT}
          </Link>
          <Button
            variant="secondary"
            ref={deleteRef}
            aria-label={deleteReportName(entry.name)}
            onClick={() => {
              remove.reset();
              setConfirming(true);
            }}
          >
            {DELETE}
          </Button>
        </span>
      )}
      {remove.isError && confirming ? (
        <div className="reports__refusal">
          <Refusal error={remove.error} />
        </div>
      ) : null}
    </li>
  );
}

export function Reports() {
  useEffect(() => {
    document.title = pageTitle("reports");
  }, []);
  const reports = useReports();
  const navigate = useNavigate();
  const entries = reports.data;
  const [activeId, setActiveId] = useState<number | null>(null);
  // Ids removed from THIS list, hidden at once; the set lapses when a new list arrives
  // (10.1 CR-01), so an id the server issues again is never hidden.
  const [gone, setGone] = useState<{ of: ReportSummary[] | undefined; ids: ReadonlySet<number> }>({
    of: undefined,
    ids: new Set(),
  });
  const [status, setStatus] = useState("");
  const names = useRef(new Map<number, HTMLAnchorElement>());
  const focusNext = useRef<number | null>(null);
  const newRef = useRef<HTMLAnchorElement>(null);
  const focusNew = useRef(false);

  const goneIds = gone.of === entries ? gone.ids : null;
  const visible = (entries ?? []).filter((e) => goneIds === null || !goneIds.has(e.id));

  useEffect(() => {
    if (focusNew.current && newRef.current !== null) {
      focusNew.current = false;
      newRef.current.focus();
      return;
    }
    const at = focusNext.current;
    if (at === null) return;
    const node = names.current.get(at);
    if (node === undefined) return;
    focusNext.current = null;
    node.focus();
  });

  function registerName(id: number, node: HTMLAnchorElement | null) {
    if (node === null) names.current.delete(id);
    else names.current.set(id, node);
  }

  function onDeleted(entry: ReportSummary) {
    const at = visible.findIndex((e) => e.id === entry.id);
    const neighbour = visible[at + 1] ?? visible[at - 1];
    setGone((was) => ({
      of: entries,
      ids: new Set(was.of === entries ? was.ids : []).add(entry.id),
    }));
    setActiveId(null);
    setStatus(deleted(entry.name));
    if (neighbour === undefined) focusNew.current = true;
    else focusNext.current = neighbour.id;
  }

  if (reports.error !== null && reports.error !== undefined) {
    return (
      <section className="reports">
        <Refusal error={reports.error} onRetry={() => void reports.refetch()} />
      </section>
    );
  }
  if (reports.isPending && entries === undefined) {
    return (
      <section className="reports">
        <Skeleton variant="rows" count={3} label={SKELETON_LIST} />
      </section>
    );
  }
  if (visible.length === 0 && status === "") {
    return (
      <section className="reports">
        <h1 className="visually-hidden">{VIEW_LABEL.reports}</h1>
        <div data-testid="reports-empty">
          <EmptyState
            heading={LIST_EMPTY_HEADING}
            body={LIST_EMPTY_BODY}
            action={{ label: NEW_REPORT, onClick: () => void navigate("/reports/new") }}
          />
        </div>
      </section>
    );
  }

  return (
    <section className="reports">
      <h1 className="visually-hidden">{VIEW_LABEL.reports}</h1>
      <header className="reports__header">
        <div>
          <h2 className="reports__heading">{REPORTS_HEADING}</h2>
          <p className="reports__subline">{REPORTS_SUBLINE}</p>
        </div>
        <Link to="/reports/new" ref={newRef} className="btn btn--secondary">
          {NEW_REPORT}
        </Link>
      </header>
      <div className="reports__panel">
        <ul className="reports__list">
          {visible.map((entry) => (
            <Row
              key={entry.id}
              entry={entry}
              confirming={activeId === entry.id}
              setConfirming={(on) => setActiveId(on ? entry.id : null)}
              onDeleted={onDeleted}
              registerName={registerName}
            />
          ))}
        </ul>
      </div>
      <p className="reports__status" role="status" data-testid="reports-status">
        {status}
      </p>
    </section>
  );
}
