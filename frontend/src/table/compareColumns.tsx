/**
 * The comparison table's column set (D-459, D-463, D-476).
 *
 * Reuses the network table's definitions by id and never rewrites them: ESSID, Security,
 * Band, Channel, Best power and Vendor come from `networkColumns` (cells, widths and the
 * D-301 sentinel rule unchanged). New here: BSSID (row header), Status (glyph + word) and
 * one narrow seen column per drive. There is no PQC, NIST, State or uptime column.
 *
 * The hideable ids and the drives group id are defined once in `format/compareState.ts`
 * (so `?hide=` parsing and the picker agree) and only re-exported here.
 *
 * Special characters, by code point: check mark U+2713 and middle dot U+00B7, both sourced
 * from `format/compare.ts` (CELL_SEEN, CELL_NOT_SEEN, DRIVE_SEPARATOR). Drive labels are
 * untrusted capture text: attributes and visually hidden strings take `escapeCapture`.
 */
import type { ColumnDef } from "@tanstack/react-table";

import type { CompareRow } from "../api/types.ts";
import { SsidCell } from "../components/SsidCell.tsx";
import { SecurityChangeMark } from "../components/SecurityChangeMark.tsx";
import { StatusGlyph } from "../components/StatusGlyph.tsx";
import {
  CELL_NOT_SEEN,
  CELL_SEEN,
  DRIVE_SEPARATOR,
  RANDOMIZED_TAG,
  SECURITY_CHANGE_HEADER,
  drivesColumnGroup,
  notSeenInName,
  seenInName,
  statusWord,
  type CompareStatusToken,
  type DriveRef,
} from "../format/compare.ts";
import {
  COMPARE_HIDEABLE_COLUMN_IDS,
  DRIVES_GROUP_ID,
  SECURITY_CHANGE_SORT,
} from "../format/compareState.ts";
import { escapeCapture } from "../format/captureText.ts";
import { networkColumns } from "./columns.tsx";
import "./compareColumns.css";

export { COMPARE_HIDEABLE_COLUMN_IDS, DRIVES_GROUP_ID };

const NETWORK_BY_ID: ReadonlyMap<string, ColumnDef<never>> = new Map(
  networkColumns.map((c) => [c.id as string, c as unknown as ColumnDef<never>] as [string, ColumnDef<never>]),
);

function reuse(id: string, over: Record<string, unknown> = {}): ColumnDef<CompareRow> {
  const base = NETWORK_BY_ID.get(id);
  if (base === undefined) throw new Error(`no network column for ${id}`);
  // CompareRow carries every NetworkRow field these cells read.
  return { ...(base as object), ...over } as unknown as ColumnDef<CompareRow>;
}

/** Ids of the per-drive columns, in drive order. */
export const driveColumnIds = (n: number): string[] =>
  Array.from({ length: n }, (_, i) => `drive_${i}`);

/** Column id to header label; a Map so URL text reaches no inherited member. */
export function compareColumnLabels(n: number): ReadonlyMap<string, string> {
  return new Map<string, string>([
    ["essid", "ESSID"],
    ["status", "Status"],
    ["security_class", "Security"],
    ["band", "Band"],
    ["channel", "Channel"],
    ["best_power", "Best power"],
    ["vendor", "Vendor"],
    [DRIVES_GROUP_ID, drivesColumnGroup(n)],
  ]);
}

function driveName(d: DriveRef): string {
  return d.label === null ? d.key : d.label;
}

export function compareColumns(
  drives: DriveRef[],
  dates: string[],
  statusFilter: string | null = null,
  sort: string | null = null,
): ColumnDef<CompareRow>[] {
  const bestPowerBase = NETWORK_BY_ID.get("best_power");
  const essidBase = NETWORK_BY_ID.get("essid");
  if (essidBase === undefined) throw new Error("no network column for essid");

  const bssid: ColumnDef<CompareRow> = {
    id: "bssid",
    accessorKey: "bssid",
    header: "BSSID",
    enableHiding: false,
    meta: { widthVar: "--table-col-bssid", widthMode: "fixed", align: "left", rowHeader: true },
    cell: ({ row }) => <span className="compare-cell__bssid">{row.original.bssid}</span>,
  };

  const essid: ColumnDef<CompareRow> = {
    ...(essidBase as unknown as ColumnDef<CompareRow>),
    id: "essid",
    header: "ESSID",
    enableHiding: true,
    meta: { widthVar: "--table-ssid-min", widthMode: "min", align: "left" },
    cell: ({ row }) => (
      // The same SsidCell the network table's cell renders; the tag follows it.
      <>
        <SsidCell
          essid={row.original.essid}
          hidden={row.original.hidden === true}
          is_self={row.original.is_self}
        />
        {row.original.randomized ? (
          <span className="compare-cell__tag" data-randomized="true">
            {RANDOMIZED_TAG}
          </span>
        ) : null}
      </>
    ),
  };

  const status: ColumnDef<CompareRow> = {
    id: "status",
    accessorKey: "status",
    header: "Status",
    meta: { widthVar: "--table-col-tier", widthMode: "fixed", align: "left" },
    cell: ({ row }) => (
      <span className="compare-cell__status" data-status={row.original.status}>
        <StatusGlyph status={row.original.status as CompareStatusToken} />
        {statusWord(row.original.status)}
      </span>
    ),
  };

  // Only under the changed filter (D-485, D-507); never pickable or hideable. The id is the
  // server-side sort key. The accessor exists only because TanStack's getCanSort needs one:
  // without it the header rendered no sort button and no caret (N-07, D-771). The table is
  // fully manual (manualSorting), so the accessor orders nothing.
  const securityChange: ColumnDef<CompareRow> = {
    id: "security_change",
    header: SECURITY_CHANGE_HEADER,
    accessorFn: (r) => r.security_direction,
    enableSorting: true,
    enableHiding: false,
    meta: { widthVar: "--table-col-security-change", widthMode: "fixed", align: "left" },
    // Outside `changed` the column only shows as the active sort (WR-05); other rows have
    // no change to name, so their cell is empty, never an unknown-to-unknown mark.
    cell: ({ row }) =>
      row.original.status !== "changed" ? null : (
        <SecurityChangeMark
          from={row.original.security_from}
          to={row.original.security_to}
          direction={row.original.security_direction}
        />
      ),
  };

  const driveCols: ColumnDef<CompareRow>[] = drives.map((d, i) => {
    const name = driveName(d);
    const date = dates[i] ?? "";
    const full = date === "" ? escapeCapture(name) : `${escapeCapture(name)}${DRIVE_SEPARATOR}${date}`;
    return {
      id: `drive_${i}`,
      header: () => (
        <span className="compare-head__drive" aria-label={full} title={full}>
          {d.letter}
        </span>
      ),
      enableSorting: false,
      meta: { widthVar: "--table-col-drive", widthMode: "fixed", align: "left" },
      cell: ({ row }) => {
        const seen = row.original.seen_in.includes(d.key);
        return (
          <span className={`compare-cell__seen compare-cell__seen--${seen ? "yes" : "no"}`}>
            <span aria-hidden="true">{seen ? CELL_SEEN : CELL_NOT_SEEN}</span>
            <span className="visually-hidden">
              {seen ? seenInName(escapeCapture(name)) : notSeenInName(escapeCapture(name))}
            </span>
          </span>
        );
      },
    } as ColumnDef<CompareRow>;
  });

  return [
    bssid,
    essid,
    status,
    // D-485 under `changed`; WR-05 also while it is the active sort, so a kept explicit sort
    // (D-507) is never a key with no header and no indicator.
    ...(statusFilter === "changed" || sort === SECURITY_CHANGE_SORT ? [securityChange] : []),
    reuse("security_class", { enableSorting: true }),
    reuse("band", { enableSorting: true }),
    reuse("channel", { enableSorting: true }),
    // D-772: the network table's Power column, relabelled "Best power" and given its own
    // width token, so BEST POWER (G1-6 mono eyebrow) and its caret show whole. The network
    // table's column keeps --table-col-power.
    reuse("best_power", {
      enableSorting: true,
      header: "Best power",
      meta: { ...bestPowerBase?.meta, widthVar: "--table-col-best-power" },
    }),
    reuse("vendor", { enableSorting: false }),
    ...driveCols,
  ];
}
