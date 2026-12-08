/**
 * `ReportQueryTable` -- a query section's result in the run view (D-280, D-281, D-286,
 * R-10.2-2, A-10.2-7).
 *
 * The 10.1 result cells for the saved view's visible columns, with a STATIC header (the
 * saved sort is stated, not offered), client pages of 50 over the served rows (no request,
 * no Rows per page select) and the cap line above the table when the result was capped.
 * Every honest-zero arm renders its sentence and never an empty table (D-281).
 *
 * Every figure is served: N, D and the row count come from the run model and go through
 * `count()`. Wire strings (ESSIDs, session names) reach the DOM as React text only.
 */

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import { useState } from "react";

import type {
  QueryDisclosure,
  QueryRow,
  ReportSavedQueryRef,
  ReportSide,
} from "../api/types.ts";
import { count } from "../format/count.ts";
import {
  MULTI_SESSION_NOTE,
  capLine,
  ofText,
  queryArmText,
  queryReadout,
  sortSentence,
} from "../format/report.ts";
import { disclosureTokens } from "../format/query.ts";
import { queryColumns } from "../table/queryColumns.tsx";
import { Pager } from "./Pager.tsx";
import "../routes/NetworkTable.css";
import "./QueryResults.css";
import "./ReportQueryTable.css";

/** R-10.2-2: the report's client pages are a fixed 50 rows. */
const PAGE_SIZE = 50;
const EMPTY_ROWS: QueryRow[] = [];
const NOOP = () => undefined;

const ARM_TESTID: Readonly<Record<string, string>> = {
  no_sessions: "section-no-sessions",
  empty_scope: "section-empty-scope",
  no_match: "section-no-match",
};

function stateClass(base: string, id: string): string {
  return id === "state" ? ` ${base}--state` : "";
}

/** The could-not-evaluate line (PAR-05, D-624): the 25-11 markup, ordinary text, figures mono. */
function Disclosure({ disclosure }: { disclosure: QueryDisclosure }) {
  return (
    <p className="query-results__disclosure" data-testid="report-query-disclosure">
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

export interface ReportQueryTableProps {
  side: ReportSide;
  savedQuery: ReportSavedQueryRef | null;
  heading: string;
}

export function ReportQueryTable({ side, savedQuery, heading }: ReportQueryTableProps) {
  // Page 1 again whenever a new run hands in a new side object.
  const [paged, setPaged] = useState<{ side: ReportSide; page: number }>({ side, page: 1 });
  const page = paged.side === side ? paged.page : 1;

  const result = side.status === "ok" ? side.query : null;
  const rows = result?.rows ?? EMPTY_ROWS;
  const offset = (page - 1) * PAGE_SIZE;
  const pageRows = rows.slice(offset, offset + PAGE_SIZE);

  const sorting: SortingState =
    savedQuery === null ? [] : [{ id: savedQuery.sort, desc: savedQuery.dir === "desc" }];
  const columnVisibility: VisibilityState = Object.fromEntries(
    (savedQuery?.hide ?? []).map((id) => [id, false]),
  );

  const table = useReactTable<QueryRow>({
    data: pageRows,
    columns: queryColumns,
    getCoreRowModel: getCoreRowModel(),
    manualSorting: true,
    manualFiltering: true,
    manualPagination: true,
    enableMultiSort: false,
    state: { sorting, columnVisibility },
  });

  const arm = queryArmText(side, savedQuery?.name ?? "");
  if (arm !== null) {
    const armDisclosure = side.query?.disclosure ?? null;
    return (
      <>
        <p className="report-query__arm" data-testid={ARM_TESTID[side.status] ?? "section-arm"}>
          {arm}
        </p>
        {armDisclosure ? <Disclosure disclosure={armDisclosure} /> : null}
      </>
    );
  }
  if (result === null) return null;

  const readoutText = queryReadout(result.total, result.scope_total, side.as_of);
  const figure = ofText(result.total, result.scope_total);
  const rest = readoutText.startsWith(figure) ? readoutText.slice(figure.length) : readoutText;
  const multi = side.as_of.length > 1;
  const from = pageRows.length === 0 ? 0 : offset + 1;
  const to = offset + pageRows.length;

  return (
    <div className="report-query" data-testid="section-query-table">
      <p className="report-query__readout" data-testid="report-query-readout">
        <span className="report-query__figure">{count(result.total)}</span>
        {" of "}
        <span className="report-query__figure">{count(result.scope_total)}</span>
        {rest}
      </p>
      {result.disclosure ? <Disclosure disclosure={result.disclosure} /> : null}
      {multi ? <p className="report-query__note">{MULTI_SESSION_NOTE}</p> : null}
      {result.capped ? (
        <p className="report-query__cap" data-testid="report-cap-line">
          {capLine(result.total)}
        </p>
      ) : null}
      <div className="network-table__panel">
        <div className="network-table__scroll" role="region" aria-label={heading} tabIndex={0}>
          <table className="network-table__grid">
            <caption className="visually-hidden">
              {`${heading}. ${readoutText}. Showing rows ${count(from)} to ${count(to)}.`}
            </caption>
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
                    return (
                      <th
                        key={header.id}
                        scope="col"
                        className={`network-table__th network-table__th--${align}${stateClass("network-table__th", id)}`}
                        {...(sorted === false
                          ? {}
                          : { "aria-sort": sorted === "desc" ? "descending" : "ascending" })}
                        data-sort-id={id}
                      >
                        <span className="network-table__sort query-results__plain-head">
                          <span className="network-table__label">
                            {flexRender(header.column.columnDef.header, header.getContext())}
                          </span>
                        </span>
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody className="network-table__body" data-testid="report-query-rows">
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
          </table>
        </div>
      </div>
      {savedQuery === null ? null : (
        <p className="report-query__sort" data-testid="report-sort-sentence">
          {sortSentence(savedQuery.sort, savedQuery.dir)}
        </p>
      )}
      {pageRows.length === 0 ? null : (
        <Pager
          page={page}
          size={PAGE_SIZE}
          rowsOnPage={pageRows.length}
          total={rows.length}
          sessionTotal={result.scope_total}
          // WR-03: on a capped result `rows.length` is the display cap, not a match count,
          // so the pager states the rows shown and leaves the "matching · in scope" figures
          // to the readout and the cap line above (D-280, D-286).
          activeFilters={result?.capped === true ? null : "query"}
          scopeClause=" in scope"
          hideSize
          requestedPage={page}
          onPageChange={(next) => setPaged({ side, page: next })}
          onSizeChange={NOOP}
        />
      )}
    </div>
  );
}
