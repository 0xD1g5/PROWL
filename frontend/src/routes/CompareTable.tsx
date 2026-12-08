/**
 * `CompareTable` -- the cross-session comparison table (CMP-01, CMP-02, CMP-11 Arms A and C).
 *
 * Order: header (baseline stated, comparability block), headline strips, toolbar, readout,
 * the server-paged table, the pager.
 *
 * ---------------------------------------------------------------------------
 * **THE URL IS THE SINGLE SOURCE OF TRUTH (D-456), exactly as the network table's.**
 *
 *     useSearchParams -> parseCompareTableState -> buildCompareNetworksQuery
 *            ^                                              |
 *            |                                      useCompareNetworks
 *            └────────── writeState (the one write path) ───┘
 *
 * Reloading the same URL reproduces the same comparison. `hide_self` is sent to the server
 * and never filtered here (D-464); the request always carries `sort` and `dir` (D-460).
 *
 * **The table computes no rows (D-473, Arm A).** The options object installs the core row
 * model and nothing else, all three manual flags are true, and a header or page click writes
 * the URL, which issues a new request. `keepPreviousData` holds the outgoing page mounted,
 * faded and `aria-busy`, until the new one lands.
 *
 * **Every figure is served.** The readout never presents `total` as the union (Pitfall 4):
 * in Hide mode it says how many randomized networks are counted apart. The headline, the
 * counts and the comparability block are the server's words (D-431).
 *
 * **Refusals.** Any 4xx goes to `CompareRefusal` (deleted drive, unknown drive, fewer than two
 * keys); a 5xx or a transport failure gets `ErrorPanel` with a retry. There is no `enabled`
 * guard in the hook (19-07), so a bare `/compare` link reaches the server and is refused
 * there, and the page never sits on a skeleton.
 *
 * **The BSSID chip (D-478, T-19-51).** The chip shows the SERVED row's BSSID through
 * `CaptureText`, only after a settled 200 with exactly one row. The URL param's own text is
 * never rendered.
 *
 * **Per-drive dates (D-484)** come from `useSessions()` joined by `session_key`, never from
 * the compare payload's `start_utc`.
 * ---------------------------------------------------------------------------
 */

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type PaginationState,
  type Row,
  type SortingState,
  type Updater,
  type VisibilityState,
  type ColumnDef,
} from "@tanstack/react-table";
import {
  Fragment,
  memo,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { exportCompare, useCompareNetworks, useSessions } from "../api/queries.ts";
import type { CompareRow } from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { CaptureText } from "../components/CaptureText.tsx";
import { ColumnPicker } from "../components/ColumnPicker.tsx";
import { CompareHeader } from "../components/CompareHeader.tsx";
import { CompareHeadline, RandomizedControl } from "../components/CompareHeadline.tsx";
import { CompareRefusal } from "../components/CompareRefusal.tsx";
import { CompareRowDetail } from "../components/CompareRowDetail.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { ErrorPanel } from "../components/ErrorPanel.tsx";
import { Pager } from "../components/Pager.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import {
  CHIP_BARE,
  CHIP_PREFIX,
  EMPTY_ALL_BODY,
  EMPTY_ALL_HEADING,
  EMPTY_BSSID_HEADING,
  EMPTY_ONLY_BODY,
  EMPTY_ONLY_HEADING,
  EMPTY_STATUS_BODY,
  ERROR_COPY,
  EXPORT_CSV,
  EXPORT_FAILED,
  EXPORTING,
  HIDE_SELF,
  SEEN_IN_COLUMN,
  SESSION_LIST,
  SHOW_ALL_NETWORKS,
  SHOW_ALL_STATUSES,
  driveRefs,
  emptyBssidBody,
  emptyStatusHeading,
  exportDone,
  exportScope,
  notSeenInName,
  readout as readoutFor,
  seenInName,
  seenOfCell,
  statusAnnounce,
  titleFor,
  countsUpdatedAt,
  recomputingAt,
  type DriveRef,
  type RandomizedMode,
} from "../format/compare.ts";
import {
  COMPARE_HIDEABLE_COLUMN_IDS,
  DEFAULT_COMPARE_DIR,
  DEFAULT_COMPARE_HIDE,
  DRIVES_GROUP_ID,
  buildCompareExportQuery,
  buildCompareNetworksQuery,
  defaultSortFor,
  compareTableUrlParams,
  parseCompareTableState,
  type CompareTableState,
} from "../format/compareState.ts";
import { DEFAULT_RADIUS_M } from "../format/compareRadius.ts";
import { escapeCapture } from "../format/captureText.ts";
import { localDateTime } from "../format/localDateTime.ts";
import { pageFromIndex, pageIndexOf } from "../format/tableState.ts";
import {
  compareColumnLabels,
  compareColumns,
  driveColumnIds,
} from "../table/compareColumns.tsx";
import "../components/Button.css";
import "../components/FilterBar.css";
import "./NetworkTable.css";
import "./CompareTable.css";

/** Module-scope and frozen: TanStack identity-compares `data` (06-RESEARCH Pitfall 2). */
const EMPTY_ROWS: CompareRow[] = [];
Object.freeze(EMPTY_ROWS);

const EMPTY_SET: ReadonlySet<string> = new Set();

/** Eight skeleton rows on first load (UI-SPEC, Table states). */
const SKELETON_ROWS = 8;

/** Nothing is drawn for the first 300 ms of a first load (the existing rule). */
const LOADING_DELAY_MS = 300;

/** The columns whose first click sorts descending: most interesting first. */
const DESC_FIRST: ReadonlySet<string> = new Set(["best_power", "channel", "seen_count"]);

/** The phone breakpoint: below it the per-drive columns collapse to one (D-462). */
const PHONE_QUERY = "(max-width: 639px)";

/** The id of the phone-only collapsed column; it is also the server's sort key. */
const SEEN_COLUMN_ID = "seen_count";

function subscribePhone(callback: () => void): () => void {
  if (typeof window.matchMedia !== "function") return () => undefined;
  const list = window.matchMedia(PHONE_QUERY);
  list.addEventListener?.("change", callback);
  return () => list.removeEventListener?.("change", callback);
}

function isPhone(): boolean {
  return typeof window.matchMedia === "function" ? window.matchMedia(PHONE_QUERY).matches : false;
}

/** Whether the viewport is phone-sized. False where `matchMedia` does not exist. */
function usePhone(): boolean {
  return useSyncExternalStore(subscribePhone, isPhone, () => false);
}

/** True once `active` has been continuously true for `ms`. */
function useAfterDelay(active: boolean, ms: number): boolean {
  const [elapsed, setElapsed] = useState(false);
  useEffect(() => {
    if (!active) {
      setElapsed(false);
      return undefined;
    }
    const timer = setTimeout(() => setElapsed(true), ms);
    return () => clearTimeout(timer);
  }, [active, ms]);
  return active && elapsed;
}

/** `Seen in` on a phone: `<n> of <m>`, with the per-drive list for assistive technology. */
function seenColumn(drives: DriveRef[]): ColumnDef<CompareRow> {
  return {
    id: SEEN_COLUMN_ID,
    accessorKey: "seen_count",
    header: SEEN_IN_COLUMN,
    meta: { widthVar: "--table-col-tier", widthMode: "fixed", align: "left" },
    cell: ({ row }) => (
      <span className="compare-cell__seen-count">
        <span className="compare-cell__mono">{seenOfCell(row.original.seen_count, drives.length)}</span>
        <span className="visually-hidden">
          {drives
            .map((d) => {
              const name = escapeCapture(d.label === null ? d.key : d.label);
              return row.original.seen_in.includes(d.key) ? seenInName(name) : notSeenInName(name);
            })
            .join(", ")}
        </span>
      </span>
    ),
  } as ColumnDef<CompareRow>;
}

function when(local: string | null | undefined): string {
  if (local === null || local === undefined) return "";
  try {
    return localDateTime(local);
  } catch {
    return "";
  }
}

export function CompareTable() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseCompareTableState(searchParams);
  const query = buildCompareNetworksQuery(state);
  const result = useCompareNetworks(state.keys, query);
  const cards = useSessions().data;
  const phone = usePhone();

  const data = result.data;
  const settled = data !== undefined && !result.isPlaceholderData;
  const sessions = data?.sessions;

  /** The one write path. Everything that changes the view comes through here. */
  function writeState(next: CompareTableState, replace: boolean) {
    setSearchParams(compareTableUrlParams(next), { replace });
  }

  // Drives, in served (start) order, and their dates from the session cards (D-484).
  const drives = useMemo(() => driveRefs(sessions ?? []), [sessions]);
  const dates = useMemo(() => {
    const byKey = new Map((cards ?? []).map((c) => [c.session_key, c.local_start] as const));
    return drives.map((d) => when(byKey.get(d.key)));
  }, [cards, drives]);

  const columns = useMemo(() => {
    const all = compareColumns(drives, dates, state.status, state.sort);
    if (!phone) return all;
    const base = all.filter((c) => !String(c.id).startsWith("drive_"));
    return [...base, seenColumn(drives)];
  }, [drives, dates, phone, state.status, state.sort]);

  // The picker lists the column set with the drives as ONE entry (D-463).
  const pickerColumns = useMemo(
    () => [
      ...compareColumns(drives, dates).filter((c) => !String(c.id).startsWith("drive_")),
      { id: DRIVES_GROUP_ID } as ColumnDef<CompareRow>,
    ],
    [drives, dates],
  );
  const labels = useMemo(() => compareColumnLabels(drives.length), [drives.length]);

  /*
   * Row expansion (D-459), OUTSIDE TanStack. The open set is tagged with the request it was
   * opened under, and a render whose key differs reads it as empty: a page, sort or filter
   * change collapses every row with no effect. Keyed by BSSID, not by `row.id`.
   */
  const requestKey = `${JSON.stringify(state.keys)}?${query.toString()}`;
  const [expanded, setExpanded] = useState<{ key: string; open: ReadonlySet<string> }>(() => ({
    key: requestKey,
    open: EMPTY_SET,
  }));
  if (expanded.key !== requestKey) setExpanded({ key: requestKey, open: EMPTY_SET });
  const open = expanded.key === requestKey ? expanded.open : EMPTY_SET;
  // While the new key's page loads, the outgoing rows stay mounted: they toggle nothing.
  const isPlaceholderRows = result.isPlaceholderData;
  const toggle = useCallback(
    (bssid: string) => {
      if (isPlaceholderRows) return;
      setExpanded((prev) => {
        const base = prev.key === requestKey ? prev.open : EMPTY_SET;
        const next = new Set(base);
        if (next.has(bssid)) next.delete(bssid);
        else next.add(bssid);
        return { key: requestKey, open: next };
      });
    },
    [requestKey, isPlaceholderRows],
  );

  const sorting: SortingState = [{ id: state.sort, desc: state.dir === "desc" }];
  const pagination: PaginationState = { pageIndex: pageIndexOf(state), pageSize: state.size };
  const hiddenIds = new Set(state.hide);
  const columnVisibility: VisibilityState = {};
  for (const id of state.hide) {
    if (id === DRIVES_GROUP_ID) {
      for (const driveId of driveColumnIds(drives.length)) columnVisibility[driveId] = false;
      columnVisibility[SEEN_COLUMN_ID] = false;
    } else {
      columnVisibility[id] = false;
    }
  }

  const table = useReactTable<CompareRow>({
    data: data?.rows ?? EMPTY_ROWS,
    columns,
    getCoreRowModel: getCoreRowModel(),

    // Fully manual: the table computes the column model and renders. It computes no rows.
    manualSorting: true,
    manualFiltering: true,
    manualPagination: true,
    rowCount: data?.total ?? 0,
    enableMultiSort: false,

    state: { sorting, pagination, columnVisibility },

    // Both Updater branches, and both write the URL.
    onSortingChange: (updater: Updater<SortingState>) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      const column = next[0];
      if (column === undefined) return;
      writeState({ ...state, sort: column.id, dir: column.desc ? "desc" : "asc", page: 1 }, false);
    },
    onPaginationChange: (updater: Updater<PaginationState>) => {
      const next = typeof updater === "function" ? updater(pagination) : updater;
      writeState({ ...state, page: pageFromIndex(next.pageIndex), size: next.pageSize }, false);
    },
  });

  // document.title from the copy module.
  const titleCount = sessions?.length ?? state.keys.length;
  useEffect(() => {
    document.title = titleFor(titleCount, "table");
  }, [titleCount]);

  // Settled readout and announcement: they change when a fetch SETTLES and at no other moment.
  const readoutNow =
    settled && data !== undefined
      ? readoutFor(
          data.rows.length === 0 ? 0 : data.offset + 1,
          data.offset + data.rows.length,
          data.total,
          state.randomized,
          state.status,
          data.headline.randomized.count,
        )
      : null;
  const [settledReadout, setSettledReadout] = useState("");
  if (readoutNow !== null && readoutNow !== settledReadout) setSettledReadout(readoutNow);
  const readoutText = readoutNow ?? settledReadout;

  // D-491: the radius the URL asks for against the radius the shown answer was computed at.
  const requested = state.radiusM ?? String(DEFAULT_RADIUS_M);
  const recomputing =
    result.isPlaceholderData && data !== undefined && String(data.coverage_radius_m) !== requested;

  const [announced, setAnnounced] = useState<{
    status: string | null | undefined;
    radius: number | undefined;
    text: string;
  }>({ status: undefined, radius: undefined, text: "" });
  if (
    settled &&
    data !== undefined &&
    (announced.status !== state.status || announced.radius !== data.coverage_radius_m)
  ) {
    const statusChanged = announced.status !== undefined && announced.status !== state.status;
    const radiusChanged =
      announced.radius !== undefined && announced.radius !== data.coverage_radius_m;
    setAnnounced({
      status: state.status,
      radius: data.coverage_radius_m,
      // The first landing announces nothing: the operator did not change anything.
      text: statusChanged
        ? statusAnnounce(state.status, data.total)
        : radiusChanged
          ? countsUpdatedAt(data.coverage_radius_m)
          : "",
    });
  }
  // --- Export CSV (D-493, D-494): the server builds the file; the done and error lines are
  // keyed on the URL's query string so they clear on the next URL change. ---
  const scopeId = useId();
  const search = searchParams.toString();
  const [exporting, setExporting] = useState(false);
  const [exportOutcome, setExportOutcome] = useState<{
    search: string;
    done: string | null;
    error: unknown;
  } | null>(null);
  const exportShown = exportOutcome !== null && exportOutcome.search === search ? exportOutcome : null;
  // WR-01 (D-461, D-496): any placeholder answer (radius, status, filters, bssid) holds the
  // export, so the scope line and "Exported N rows" never state a stale total as current.
  const exportHeld = data === undefined || !settled || data.total === 0;

  async function exportCsv() {
    if (exportHeld || exporting || data === undefined) return;
    const at = search;
    setExporting(true);
    setExportOutcome(null);
    try {
      const { blob, filename } = await exportCompare(buildCompareExportQuery(state));
      const name = filename ?? "compare.csv";
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      // WR-09: revoke after the click's task has ended.
      setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
      setExportOutcome({ search: at, done: exportDone(data.total, name), error: null });
    } catch (err) {
      setExportOutcome({ search: at, done: null, error: err });
    } finally {
      setExporting(false);
    }
  }

  const announceText = recomputing ? recomputingAt(Number(requested)) : announced.text;

  const showSkeleton = useAfterDelay(result.isPending && !result.isError, LOADING_DELAY_MS);

  const carry = {
    randomized: state.randomized,
    hideSelf: state.hideSelf,
    radiusM: state.radiusM,
  };

  if (result.isError) {
    const error = result.error;
    if (error instanceof ApiError && error.status < 500) {
      return (
        <section className="network-table compare-table" data-testid="compare-table">
          <CompareRefusal error={error} urlKeys={state.keys} view="table" carry={carry} />
        </section>
      );
    }
    return (
      <section className="network-table compare-table" data-testid="compare-table">
        <ErrorPanel
          status={error instanceof ApiError ? error.status : 0}
          refusal={{ error: ERROR_COPY }}
          onRetry={() => void result.refetch()}
        />
      </section>
    );
  }

  const chipBssid = settled && data.rows.length === 1 ? data.rows[0]!.bssid : null;
  const visibleIds = table.getVisibleLeafColumns().map((column) => column.id);
  const colSpan = visibleIds.length;

  const emptyState =
    settled && data.total === 0 ? (
      <div className="network-table__panel network-table__zero" data-testid="compare-empty">
        {state.bssid !== null ? (
          // WR-04: under the chip a zero-row answer means the filters hide this one network,
          // not that the drives recorded nothing.
          <EmptyState
            heading={EMPTY_BSSID_HEADING}
            body={emptyBssidBody(state)}
            action={{
              label: SHOW_ALL_NETWORKS,
              variant: "secondary",
              onClick: () => writeState({ ...state, bssid: null, page: 1 }, false),
            }}
          />
        ) : state.status !== null ? (
          <EmptyState
            heading={emptyStatusHeading(state.status)}
            body={EMPTY_STATUS_BODY}
            action={{
              label: SHOW_ALL_STATUSES,
              variant: "secondary",
              onClick: () => writeState({ ...state, status: null, page: 1 }, false),
            }}
          />
        ) : state.randomized === "only" ? (
          <EmptyState heading={EMPTY_ONLY_HEADING} body={EMPTY_ONLY_BODY} />
        ) : (
          <>
            <EmptyState heading={EMPTY_ALL_HEADING} body={EMPTY_ALL_BODY} />
            <div className="compare-table__empty-link">
              <Link className="btn btn--secondary" to="/sessions">
                {SESSION_LIST}
              </Link>
            </div>
          </>
        )}
      </div>
    ) : null;

  return (
    <section className="network-table compare-table" data-testid="compare-table">
      <p className="visually-hidden" role="status" aria-live="polite" data-testid="compare-announce">
        {announceText}
      </p>

      {data === undefined || sessions === undefined ? null : (
        <CompareHeader
          sessions={sessions}
          view="table"
          keys={state.keys}
          carry={carry}
          comparability={data.comparability}
          radiusM={data.coverage_radius_m}
          radiusIsDefault={data.radius_is_default}
          requestedRadius={state.radiusM}
          recomputing={recomputing}
          onRadius={(next) => writeState({ ...state, radiusM: next, page: 1 }, false)}
        />
      )}

      {data === undefined ? null : (
        <CompareHeadline
          headline={data.headline}
          status={state.status}
          randomized={state.randomized}
          recomputing={recomputing}
          onStatus={(status) => {
            // D-507: follow the status default only if the operator had not chosen a sort.
            const followDefault =
              state.sort === defaultSortFor(state.status) && state.dir === DEFAULT_COMPARE_DIR;
            writeState(
              { ...state, status, sort: followDefault ? defaultSortFor(status) : state.sort, page: 1 },
              false,
            );
          }}
        />
      )}

      {data === undefined ? null : (
        <div className="compare-table__toolbar" data-testid="compare-toolbar">
          <RandomizedControl
            value={state.randomized as RandomizedMode}
            onChange={(randomized) => writeState({ ...state, randomized, page: 1 }, false)}
          />
          <label className="filter-bar__toggle" data-testid="compare-hide-self">
            <input
              type="checkbox"
              className="filter-bar__checkbox"
              checked={state.hideSelf}
              onChange={(event) =>
                writeState({ ...state, hideSelf: event.target.checked, page: 1 }, false)
              }
            />
            {HIDE_SELF}
          </label>
          <ColumnPicker
            columns={pickerColumns}
            labels={labels}
            hideable={COMPARE_HIDEABLE_COLUMN_IDS}
            defaultHide={DEFAULT_COMPARE_HIDE}
            hide={[...hiddenIds]}
            onChange={(hide) => writeState({ ...state, hide }, false)}
          />
          <span className="compare-table__export" data-testid="compare-export">
            <Button
              variant="secondary"
              aria-disabled={exportHeld || undefined}
              disabled={exporting}
              aria-busy={exporting || undefined}
              aria-describedby={scopeId}
              onClick={() => void exportCsv()}
            >
              {exporting ? EXPORTING : EXPORT_CSV}
            </Button>
            <span
              id={scopeId}
              className={`compare-table__export-scope${!settled ? " compare-table__export-scope--stale" : ""}`}
            >
              {exportScope(data.total, data.coverage_radius_m)}
            </span>
          </span>
          {state.bssid === null ? null : (
            <span className="compare-table__chip" data-testid="compare-chip">
              {chipBssid === null ? (
                CHIP_BARE
              ) : (
                <>
                  {CHIP_PREFIX}
                  <span className="compare-cell__mono">
                    <CaptureText text={chipBssid} />
                  </span>
                </>
              )}
              <Button
                variant="secondary"
                onClick={() => writeState({ ...state, bssid: null, page: 1 }, false)}
              >
                {SHOW_ALL_NETWORKS}
              </Button>
            </span>
          )}
        </div>
      )}

      {exportShown?.done != null ? (
        <p className="compare-table__export-done" role="status" data-testid="compare-export-status">
          {exportShown.done}
        </p>
      ) : null}
      {exportShown !== null && exportShown.error !== null ? (
        exportShown.error instanceof ApiError && exportShown.error.status < 500 ? (
          <Refusal error={exportShown.error} />
        ) : (
          <p className="compare-table__export-error" role="alert" data-testid="compare-export-error">
            {EXPORT_FAILED}
          </p>
        )
      ) : null}

      {data === undefined ? null : (
        <p className="compare-table__readout" data-testid="compare-readout">
          {readoutText}
        </p>
      )}

      {emptyState ?? (
        <div className="network-table__panel" data-testid="compare-panel">
          <div
            className="network-table__scroll network-table__scroll--sticky"
            role="region"
            aria-label="Networks"
            tabIndex={0}
          >
            <table className="network-table__grid">
              <colgroup>
                {table.getVisibleLeafColumns().map((column) => {
                  const meta = column.columnDef.meta;
                  const width = `var(${meta?.widthVar ?? ""})`;
                  return (
                    <col
                      key={column.id}
                      data-column={column.id}
                      style={meta?.widthMode === "min" ? { minWidth: width } : { width }}
                    />
                  );
                })}
              </colgroup>

              <thead className="network-table__head">
                {table.getHeaderGroups().map((group) => (
                  <tr key={group.id}>
                    {group.headers.map((header) => {
                      const sorted = header.column.getIsSorted();
                      const align = header.column.columnDef.meta?.align ?? "left";
                      const hintDesc = DESC_FIRST.has(header.column.id);
                      const content = flexRender(header.column.columnDef.header, header.getContext());
                      return (
                        <th
                          key={header.id}
                          scope="col"
                          className={`network-table__th network-table__th--${align}`}
                          aria-sort={
                            sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"
                          }
                          data-sort-id={header.column.id}
                        >
                          {header.column.getCanSort() ? (
                            <button
                              type="button"
                              className="network-table__sort"
                              data-testid={`sort-${header.column.id}`}
                              onClick={() =>
                                header.column.toggleSorting(
                                  sorted === false ? hintDesc : sorted !== "desc",
                                )
                              }
                            >
                              <span className="network-table__label">{content}</span>
                              <span
                                className={`network-table__caret network-table__caret--${
                                  sorted === false ? "hint" : "on"
                                }`}
                                aria-hidden="true"
                              >
                                {sorted === false ? (hintDesc ? "▼" : "▲") : sorted === "desc" ? "▼" : "▲"}
                              </span>
                            </button>
                          ) : (
                            // N-07 / D-771: the QueryResults precedent. The G1-6 header type is
                            // declared on .network-table__sort, so an unsortable header wears the
                            // same class (cursor default, below) and reads as its neighbours do.
                            <span className="network-table__sort compare-table__plain-head">
                              <span className="network-table__label">{content}</span>
                            </span>
                          )}
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>

              {result.isPending ? null : (
                <tbody
                  className={`network-table__body${
                    result.isFetching ? " network-table__body--stale" : ""
                  }${isPlaceholderRows ? " network-table__body--superseded" : ""}`}
                  data-testid="compare-rows"
                  aria-busy={result.isFetching}
                >
                  {table.getRowModel().rows.map((row) => {
                    const isOpen = open.has(row.original.bssid);
                    return (
                      <Fragment key={row.original.bssid}>
                        <CompareDataRow
                          row={row}
                          isOpen={isOpen}
                          isPlaceholderRows={isPlaceholderRows}
                          onToggle={toggle}
                          visibleKey={visibleIds.join(",")}
                        />
                        {isOpen ? (
                          <tr
                            className="network-table__detail-row"
                            data-testid={`compare-detail-${row.id}`}
                          >
                            <td colSpan={colSpan} className="network-table__detail-cell">
                              <CompareRowDetail
                                row={row.original}
                                drives={drives}
                                radiusM={data?.coverage_radius_m ?? 0}
                                regionId={`compare-detail-region-${row.id}`}
                              />
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              )}
            </table>
          </div>

          {showSkeleton ? (
            <Skeleton count={SKELETON_ROWS} label="Loading comparison" variant="rows" />
          ) : null}
        </div>
      )}

      {data === undefined || data.total === 0 ? null : (
        <Pager
          page={data.limit <= 0 ? 1 : Math.floor(data.offset / data.limit) + 1}
          size={data.limit}
          rowsOnPage={data.rows.length}
          total={data.total}
          sessionTotal={data.total}
          activeFilters={null}
          hideReadout
          requestedPage={state.page}
          onPageChange={(page) => table.setPageIndex(pageIndexOf({ page }))}
          onSizeChange={(size) => writeState({ ...state, size }, false)}
        />
      )}
    </section>
  );
}

/**
 * One data row, memoized so a toggle re-renders only the row whose `isOpen` changed.
 * `visibleKey` is read by nothing in the body and is NOT dead: `row.getVisibleCells()` reads
 * column visibility at call time, and without a prop that changes with it `memo` would keep
 * the old cells on screen after a column is hidden.
 *
 * Each `<tr>` carries `data-bssid` only (T-06-46): no estimate is serialised into an attribute.
 */
const CompareDataRow = memo(function CompareDataRow({
  row,
  isOpen,
  isPlaceholderRows,
  onToggle,
  visibleKey: _visibleKey,
}: {
  row: Row<CompareRow>;
  isOpen: boolean;
  isPlaceholderRows: boolean;
  onToggle: (bssid: string) => void;
  visibleKey: string;
}) {
  const bssid = row.original.bssid;
  return (
    <tr
      className="network-table__row"
      data-bssid={bssid}
      data-status={row.original.status}
      data-open={isOpen || undefined}
    >
      {row.getVisibleCells().map((cell) => {
        const meta = cell.column.columnDef.meta;
        const align = meta?.align ?? "left";
        const className = `network-table__td network-table__td--${align}`;
        const content = flexRender(cell.column.columnDef.cell, cell.getContext());
        return meta?.rowHeader === true ? (
          <th key={cell.id} scope="row" className={`${className} network-table__rowhead`}>
            <div className="network-table__rowhead-inner">
              <button
                type="button"
                className="network-table__expand"
                aria-expanded={isOpen}
                aria-controls={`compare-detail-region-${row.id}`}
                // A superseded page's rows stay focusable but inert (never `disabled`).
                aria-disabled={isPlaceholderRows || undefined}
                data-testid={`expand-${row.id}`}
                onClick={() => onToggle(bssid)}
              >
                <span aria-hidden="true" className="network-table__chevron">
                  ›
                </span>
                <span className="visually-hidden">{`Details for ${bssid}`}</span>
              </button>
              {content}
            </div>
          </th>
        ) : (
          <td key={cell.id} className={className}>
            {content}
          </td>
        );
      })}
    </tr>
  );
});
