/**
 * QueryResults -- the results region of the query view (10.1 D-263, D-55, D-262, D-268).
 *
 * A fully manual TanStack table over `queryColumns`: the server sorts, pages and counts;
 * the table computes the column model and renders. The markup and class names are the
 * network table's, so the two read alike; QueryResults.css holds only the differences.
 *
 * Arms, in order: refusal, first load, empty scope, no match, past the end, results.
 * Every string comes from `format/query.ts`; every wire string (SSID, vendor, session
 * name, refusal text) reaches the DOM as React text. A `<tr>` carries `data-session-id`
 * and `data-bssid` only, so no row is serialised into an attribute.
 */

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type PaginationState,
  type SortingState,
  type Updater,
  type VisibilityState,
} from "@tanstack/react-table";
import type { Ref } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import type { QueryDisclosure, QueryPage, QueryRow } from "../api/types.ts";
import { count } from "../format/count.ts";
import {
  CLEAR_QUERY,
  EMPTY_SCOPE_ACTION,
  EMPTY_SCOPE_BODY,
  EMPTY_SCOPE_HEADING,
  NO_MATCH_HEADING,
  PAST_END_ACTION,
  RESULTS_HEADING,
  SERVER_500_PARAGRAPH,
  SKELETON_RESULTS,
  caption,
  disclosureTokens,
  noMatchBody,
  pagerScopeClause,
  pastEndBody,
  pastEndHeading,
  readout,
} from "../format/query.ts";
import { QUERY_DEFAULT_HIDE, type QueryState } from "../format/queryState.ts";
import { pageIndexOf } from "../format/tableState.ts";
import {
  QUERY_COLUMN_LABELS,
  QUERY_HIDEABLE_COLUMN_IDS,
  queryColumns,
} from "../table/queryColumns.tsx";
import { Button } from "./Button.tsx";
import { ColumnPicker } from "./ColumnPicker.tsx";
import { EmptyState } from "./EmptyState.tsx";
import { Pager } from "./Pager.tsx";
import { Refusal } from "./Refusal.tsx";
import { Skeleton } from "./Skeleton.tsx";
import "../routes/NetworkTable.css";
import "./QueryResults.css";

const SKELETON_ROWS = 10;
const EMPTY_ROWS: QueryRow[] = [];

/** Columns whose first click sorts descending; every other column sorts ascending. */
const DESC_FIRST: ReadonlySet<string> = new Set([
  "best_power",
  "channel",
  "first_seen",
  "last_seen",
]);

/** Fixed table: the State column's tighter padding is keyed by id, never by wire text. */
function stateClass(base: string, id: string): string {
  return id === "state" ? ` ${base}--state` : "";
}

export interface QueryResultsProps {
  state: QueryState;
  data: QueryPage | undefined;
  isPending: boolean;
  isFetching: boolean;
  error: unknown;
  /** The column ids the server can sort by. */
  sortable: ReadonlySet<string>;
  onSort: (sort: string, dir: string) => void;
  onPage: (page: number) => void;
  onSize: (size: number) => void;
  onHide: (hide: readonly string[]) => void;
  onClear: () => void;
  onRetry: () => void;
  /** The refusal panel's id, named by the refused row's `aria-describedby` (review WR-08). */
  errorId?: string;
  /** The `Results` heading, which takes focus after a saved query is opened. */
  headingRef?: Ref<HTMLHeadingElement>;
}

/**
 * What a collector-specific condition could not test (PAR-05, D-624; UI-SPEC 5b). Ordinary
 * text in reading order (not aria-hidden), figures in mono, never warning paint.
 */
function Disclosure({ disclosure }: { disclosure: QueryDisclosure }) {
  return (
    <p className="query-results__disclosure" data-testid="query-disclosure">
      {disclosureTokens(disclosure).map((t, i) =>
        t.figure ? (
          <span key={i} className="query-results__figure">
            {t.text}
          </span>
        ) : (
          t.text
        ),
      )}
    </p>
  );
}

function Readout({
  total,
  scopeTotal,
  disclosure,
}: {
  total: number;
  scopeTotal: number;
  disclosure: QueryDisclosure | null;
}) {
  return (
    <>
      <p className="query-results__readout" data-testid="query-readout" aria-hidden="true">
        <span className="query-results__figure">{count(total)}</span>
        {total === 1 ? " network matches, of " : " networks match, of "}
        <span className="query-results__figure">{count(scopeTotal)}</span>
        {" in all sessions"}
      </p>
      {disclosure ? <Disclosure disclosure={disclosure} /> : null}
    </>
  );
}

function ResultsRefused({
  error,
  onClear,
  onRetry,
  errorId,
}: {
  error: unknown;
  onClear: () => void;
  onRetry: () => void;
  errorId?: string;
}) {
  const status = error instanceof ApiError ? error.status : 0;
  // Transport failure: the request may succeed if sent again.
  if (status === 0) {
    // `Refusal` draws its own retry only inside an `ErrorPanel`; the bare transport
    // message has none, so the button is drawn here for that arm.
    const panel = error instanceof ApiError && (error.refusal !== null || error.body !== "");
    return (
      <div className="query-results__refused" data-testid="query-refused">
        <Refusal id={errorId} error={error} onRetry={panel ? onRetry : undefined} />
        {panel ? null : (
          <Button variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
    );
  }
  // A structural failure refuses every page of this result, so retrying cannot help. That
  // is only claimed for the API's own 500 (D-268 / D-78). A busy database (`retryable`),
  // a proxy's 502 or an unreadable 5xx body may pass on a retry, so it gets one (WR-11).
  const apiRefusal = error instanceof ApiError ? error.refusal : null;
  const whole = status === 500 && apiRefusal !== null && apiRefusal.retryable !== true;
  if (status >= 500 && !whole) {
    return (
      <div className="query-results__refused" data-testid="query-refused">
        <Refusal id={errorId} error={error} onRetry={onRetry} />
      </div>
    );
  }
  return (
    <div className="query-results__refused" data-testid="query-refused">
      <Refusal id={errorId} error={error} />
      {whole ? (
        <p className="query-results__blast" data-testid="blast-radius">
          {SERVER_500_PARAGRAPH}
        </p>
      ) : (
        <Button variant="secondary" onClick={onClear}>
          {CLEAR_QUERY}
        </Button>
      )}
    </div>
  );
}

export function QueryResults({
  state,
  data,
  isPending,
  isFetching,
  error,
  sortable,
  onSort,
  onPage,
  onSize,
  onHide,
  onClear,
  onRetry,
  errorId,
  headingRef,
}: QueryResultsProps) {
  const navigate = useNavigate();

  const sorting: SortingState = [{ id: state.sort, desc: state.dir === "desc" }];
  const pagination: PaginationState = {
    pageIndex: pageIndexOf(state),
    pageSize: state.size,
  };
  const columnVisibility: VisibilityState = Object.fromEntries(
    state.hide.map((id) => [id, false]),
  );

  const table = useReactTable<QueryRow>({
    data: data?.rows ?? EMPTY_ROWS,
    columns: queryColumns,
    getCoreRowModel: getCoreRowModel(),
    manualSorting: true,
    manualFiltering: true,
    manualPagination: true,
    rowCount: data?.total ?? 0,
    enableMultiSort: false,
    state: { sorting, pagination, columnVisibility },
    onSortingChange: (updater: Updater<SortingState>) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      const column = next[0];
      if (column === undefined) return;
      onSort(column.id, column.desc ? "desc" : "asc");
    },
  });

  const rowsOnPage = data?.rows.length ?? 0;
  const lastPage = data === undefined ? 1 : Math.max(1, Math.ceil(data.total / state.size));
  const offset = (state.page - 1) * state.size;

  const header = (
    <div className="query-results__header">
      <h3 className="query-results__heading" tabIndex={-1} ref={headingRef}>
        {RESULTS_HEADING}
      </h3>
      <ColumnPicker
        hide={state.hide}
        onChange={onHide}
        columns={queryColumns}
        labels={QUERY_COLUMN_LABELS}
        hideable={QUERY_HIDEABLE_COLUMN_IDS}
        defaultHide={QUERY_DEFAULT_HIDE}
      />
    </div>
  );

  if (error !== null && error !== undefined) {
    return (
      <section className="query-results" aria-label={RESULTS_HEADING}>
        {header}
        <ResultsRefused
          error={error}
          onClear={onClear}
          onRetry={onRetry}
          errorId={errorId}
        />
      </section>
    );
  }

  const firstLoad = data === undefined && isPending;

  if (data !== undefined && data.scope_total === 0) {
    return (
      <section className="query-results" aria-label={RESULTS_HEADING}>
        {header}
        <div className="network-table__panel network-table__zero" data-testid="zero-empty-scope">
          <EmptyState
            heading={EMPTY_SCOPE_HEADING}
            body={EMPTY_SCOPE_BODY}
            action={{ label: EMPTY_SCOPE_ACTION, onClick: () => navigate("/sessions") }}
          />
        </div>
      </section>
    );
  }

  if (data !== undefined && data.total === 0) {
    return (
      <section className="query-results" aria-label={RESULTS_HEADING}>
        {header}
        <Readout total={data.total} scopeTotal={data.scope_total} disclosure={data.disclosure} />
        <div className="network-table__panel network-table__zero" data-testid="zero-no-match">
          <EmptyState heading={NO_MATCH_HEADING} body={noMatchBody(data.scope_total)} />
        </div>
      </section>
    );
  }

  if (data !== undefined && rowsOnPage === 0) {
    return (
      <section className="query-results" aria-label={RESULTS_HEADING}>
        {header}
        <Readout total={data.total} scopeTotal={data.scope_total} disclosure={data.disclosure} />
        <div className="network-table__panel network-table__zero" data-testid="zero-past-end">
          <EmptyState
            heading={pastEndHeading(state.page)}
            body={pastEndBody(data.total, lastPage, state.size)}
            action={{
              label: PAST_END_ACTION,
              onClick: () => onPage(lastPage),
              variant: "secondary",
            }}
          />
        </div>
      </section>
    );
  }

  return (
    <section className="query-results" aria-label={RESULTS_HEADING}>
      {header}
      {data === undefined ? null : (
        <>
          <Readout total={data.total} scopeTotal={data.scope_total} disclosure={data.disclosure} />
          <p className="visually-hidden" role="status" data-testid="query-status">
            {readout(data.total, data.scope_total)}
          </p>
        </>
      )}
      <div className="network-table__panel" data-testid="query-panel">
        <div
          className="network-table__scroll network-table__scroll--sticky"
          role="region"
          aria-label={RESULTS_HEADING}
          tabIndex={0}
        >
          <table className="network-table__grid">
            {data === undefined ? null : (
              <caption className="visually-hidden" data-testid="query-caption">
                {caption(data.total, data.scope_total, offset + 1, offset + rowsOnPage)}
              </caption>
            )}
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
                    const id = header.column.id;
                    const sorted = header.column.getIsSorted();
                    const align = header.column.columnDef.meta?.align ?? "left";
                    const hintDesc = DESC_FIRST.has(id);
                    const label = flexRender(header.column.columnDef.header, header.getContext());
                    return (
                      <th
                        key={header.id}
                        scope="col"
                        className={`network-table__th network-table__th--${align}${stateClass("network-table__th", id)}`}
                        aria-sort={
                          sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"
                        }
                        data-sort-id={id}
                      >
                        {sortable.has(id) ? (
                          <button
                            type="button"
                            className="network-table__sort"
                            data-testid={`sort-${id}`}
                            title={header.column.columnDef.meta?.headerTitle}
                            onClick={() =>
                              header.column.toggleSorting(
                                sorted === false ? hintDesc : sorted !== "desc",
                              )
                            }
                          >
                            <span className="network-table__label">{label}</span>
                            <span
                              className={`network-table__caret ${
                                sorted === false
                                  ? "network-table__caret--hint"
                                  : "network-table__caret--on"
                              }`}
                              aria-hidden="true"
                            >
                              {sorted === false
                                ? hintDesc
                                  ? "▼"
                                  : "▲"
                                : sorted === "desc"
                                  ? "▼"
                                  : "▲"}
                            </span>
                          </button>
                        ) : (
                          <span className="network-table__sort query-results__plain-head">
                            <span className="network-table__label">{label}</span>
                          </span>
                        )}
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            {firstLoad ? null : (
              <tbody
                className={`network-table__body${isFetching ? " network-table__body--stale" : ""}`}
                data-testid="query-rows"
                aria-busy={isFetching}
              >
                {table.getRowModel().rows.map((row) => (
                  <tr
                    key={`${row.original.session_id}:${row.original.bssid}`}
                    className="network-table__row query-results__row"
                    data-session-id={row.original.session_id}
                    data-bssid={row.original.bssid}
                  >
                    {row.getVisibleCells().map((cell) => {
                      const meta = cell.column.columnDef.meta;
                      const align = meta?.align ?? "left";
                      const className = `network-table__td network-table__td--${align}${stateClass("network-table__td", cell.column.id)}`;
                      const content = flexRender(cell.column.columnDef.cell, cell.getContext());
                      return meta?.rowHeader === true ? (
                        <th
                          key={cell.id}
                          scope="row"
                          className={`${className} network-table__rowhead`}
                        >
                          <div className="network-table__rowhead-inner">{content}</div>
                        </th>
                      ) : (
                        <td key={cell.id} className={className}>
                          {content}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
        {firstLoad ? (
          <Skeleton count={SKELETON_ROWS} label={SKELETON_RESULTS} variant="rows" />
        ) : null}
      </div>
      {data === undefined || rowsOnPage === 0 ? null : (
        <Pager
          page={state.page}
          size={state.size}
          rowsOnPage={rowsOnPage}
          total={data.total}
          sessionTotal={data.scope_total}
          activeFilters="query"
          scopeClause={pagerScopeClause}
          requestedPage={state.page}
          onPageChange={onPage}
          onSizeChange={onSize}
        />
      )}
    </section>
  );
}
