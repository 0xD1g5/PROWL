/**
 * The query results' fifteen columns (10.1 D-263, UI-SPEC section 11).
 *
 * Ten of them ARE the network table's definitions, picked out of `networkColumns` by id
 * and never rewritten, so the SSID, Security, PQC, State and Power cells render
 * identically in both views. Five are new: Session, BSSID, Position, First seen and
 * Last seen. Power stays last (D-100).
 *
 * `QUERY_COLUMN_IDS` is one array literal because `tests/test_query_column_order.py`
 * parses it and compares it with the server's `RESULT_COLUMNS`: one list in two
 * languages, pinned.
 *
 * Every wire string (session name, BSSID) reaches the DOM as React text or an attribute
 * value; no class or id is built from one.
 */

import type { ColumnDef } from "@tanstack/react-table";
import { Link } from "react-router-dom";

import type { NetworkRow, QueryRow } from "../api/types.ts";
import { CaptureText } from "../components/CaptureText.tsx";
import { basisOf } from "../format/networkDetail.ts";
import { TierLine } from "../components/TierLine.tsx";
import { FieldStateValue } from "../components/FieldStateValue.tsx";
import { UnknownValue } from "../components/UnknownValue.tsx";
import {
  NA_TITLE_MOBILE,
  mobileCause,
  mobileTitle,
  mobileUnknownTitle,
  spanText,
} from "../format/fieldState.ts";
import {
  HEADER_BSSID,
  HEADER_FIRST_SEEN,
  HEADER_LAST_SEEN,
  HEADER_POSITION,
  HEADER_SESSION,
  HEADER_SPAN,
  SESSION_CELL_SUFFIX,
} from "../format/query.ts";
import { escapeCapture } from "../format/captureText.ts";
import { sessionUrl } from "../format/crossView.ts";
import { keyTitle } from "../format/session.ts";
import { epochToLocalDisplay } from "../format/queryTime.ts";
import { networkColumns } from "./columns.tsx";

export const QUERY_COLUMN_IDS = [
  "essid",
  "session",
  "collector",
  "kismet_type",
  "mobile",
  "span_m",
  "bssid",
  "vendor",
  "channel",
  "band",
  "security_class",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "pmf",
  "state",
  "tier",
  "first_seen",
  "last_seen",
  "best_power",
] as const;

const NETWORK_BY_ID: ReadonlyMap<string, ColumnDef<NetworkRow>> = new Map(
  networkColumns.map((c) => [c.id as string, c] as [string, ColumnDef<NetworkRow>]),
);

function timeCell(epoch: number | null, absence: string) {
  if (epoch === null) return <UnknownValue title={absence} />;
  const shown = epochToLocalDisplay(epoch);
  return (
    <span className="network-cell network-cell--num" title={shown.title}>
      {shown.text}
    </span>
  );
}

const NEW_COLUMNS: ReadonlyMap<string, ColumnDef<QueryRow>> = new Map<
  string,
  ColumnDef<QueryRow>
>([
  [
    "session",
    {
      id: "session",
      accessorFn: (r) => r.session_name,
      header: HEADER_SESSION,
      meta: { widthVar: "--table-col-session", widthMode: "fixed", align: "left" },
      cell: ({ row }) => (
        <Link
          className="query-results__session"
          to={sessionUrl(
            row.original.session_id,
            "networks",
            new URLSearchParams({ q: row.original.bssid }),
            row.original.session_key,
          )}
          title={escapeCapture(keyTitle(row.original.session_key))}
        >
          {/* D-370: session names are capture text. */}
          <span className="query-results__session-name">
            <CaptureText text={row.original.session_name} />
          </span>
          <span className="visually-hidden">{SESSION_CELL_SUFFIX}</span>
        </Link>
      ),
    },
  ],
  [
    "bssid",
    {
      id: "bssid",
      accessorKey: "bssid",
      header: HEADER_BSSID,
      meta: { widthVar: "--table-col-bssid", widthMode: "fixed", align: "left" },
      cell: ({ row }) => (
        <span className="network-cell network-cell--num">{row.original.bssid}</span>
      ),
    },
  ],
  [
    "tier",
    {
      id: "tier",
      accessorFn: (r) => r.est_method,
      header: HEADER_POSITION,
      meta: { widthVar: "--table-col-tier", widthMode: "fixed", align: "left" },
      cell: ({ row }) => (
        <TierLine estMethod={row.original.est_method} errM={row.original.err_m} collectorKind={row.original.collector_kind} errBasis={basisOf(row.original)} compact />
      ),
    },
  ],
  [
    // Span (25, NAT-03, D-619; query results only). The figure in mono, three states through
    // the one renderer; the title is the Mobile title, which carries the same span.
    "span_m",
    {
      id: "span_m",
      accessorFn: (r) => r.span_m,
      header: HEADER_SPAN,
      meta: { widthVar: "--table-col-span", widthMode: "fixed", align: "left" },
      cell: ({ row }) => {
        const mobile = row.original.mobile;
        return (
          <FieldStateValue
            state={row.original.span_m}
            variant="cell"
            renderValue={(m) => (
              <span className="network-cell network-cell--num">{spanText(m)}</span>
            )}
            valueTitle={(m) => mobileTitle(mobile.state === "value" && mobile.value, m)}
            naTitle={NA_TITLE_MOBILE}
            unknownTitle={mobileUnknownTitle}
            unknownCause={mobileCause}
          />
        );
      },
    },
  ],
  [
    "first_seen",
    {
      id: "first_seen",
      accessorFn: (r) => r.first_seen_utc,
      header: HEADER_FIRST_SEEN,
      meta: { widthVar: "--table-col-time", widthMode: "fixed", align: "left" },
      cell: ({ row }) =>
        timeCell(row.original.first_seen_utc, "no first-seen time is recorded for this row"),
    },
  ],
  [
    "last_seen",
    {
      id: "last_seen",
      accessorFn: (r) => r.last_seen_utc,
      header: HEADER_LAST_SEEN,
      meta: { widthVar: "--table-col-time", widthMode: "fixed", align: "left" },
      cell: ({ row }) =>
        timeCell(row.original.last_seen_utc, "no last-seen time is recorded for this row"),
    },
  ],
]);

export const queryColumns: ColumnDef<QueryRow>[] = QUERY_COLUMN_IDS.map((id) => {
  const fresh = NEW_COLUMNS.get(id);
  if (fresh !== undefined) return fresh;
  const reused = NETWORK_BY_ID.get(id);
  if (reused === undefined) throw new Error(`no network column for ${id}`);
  // QueryRow extends NetworkRow, so the definition is reused as is.
  return reused as unknown as ColumnDef<QueryRow>;
});

/** Every column but the row header, in column order. */
export const QUERY_HIDEABLE_COLUMN_IDS: readonly string[] = queryColumns
  .filter((c) => c.meta?.rowHeader !== true)
  .map((c) => c.id as string);

/** Column id to header label. A Map, so a URL-supplied key reaches no inherited member. */
export const QUERY_COLUMN_LABELS: ReadonlyMap<string, string> = new Map(
  queryColumns.flatMap((c) =>
    typeof c.header === "string" && c.id !== undefined
      ? [[c.id, c.header] as [string, string]]
      : [],
  ),
);
