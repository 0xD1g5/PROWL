import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import type { Table } from "@tanstack/react-table";

import type { CompareRow } from "../api/types.ts";
import { COMPARE_HIDEABLE_COLUMN_IDS as STATE_IDS } from "../format/compareState.ts";
import { driveRefs } from "../format/compare.ts";
import { comparePageSample, compareSessions, hostileRlo, hostileEsc } from "../test/fixtures.ts";
import {
  COMPARE_HIDEABLE_COLUMN_IDS,
  DRIVES_GROUP_ID,
  compareColumnLabels,
  compareColumns,
  driveColumnIds,
} from "./compareColumns.tsx";

const refs = () => driveRefs(compareSessions);
const dates = ["2025-09-25", "2025-09-26", "2025-09-30"];

function Harness({ row, columns }: { row: CompareRow; columns: ReturnType<typeof compareColumns> }) {
  const table = useReactTable({ data: [row], columns, getCoreRowModel: getCoreRowModel() });
  return (
    <table>
      <thead>
        {table.getHeaderGroups().map((g) => (
          <tr key={g.id}>
            {g.headers.map((h) => (
              <th key={h.id} data-col={h.id}>
                {flexRender(h.column.columnDef.header, h.getContext())}
              </th>
            ))}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.map((r) => (
          <tr key={r.id}>
            {r.getVisibleCells().map((c) => (
              <td key={c.id} data-col={c.column.id}>
                {flexRender(c.column.columnDef.cell, c.getContext())}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

describe("compareColumns", () => {
  it("orders ids and keeps a row header on bssid", () => {
    const cols = compareColumns(refs(), dates);
    expect(cols.map((c) => c.id)).toEqual([
      "bssid", "essid", "status", "security_class", "band", "channel", "best_power", "vendor",
      "drive_0", "drive_1", "drive_2",
    ]);
    expect(cols[0].meta?.rowHeader).toBe(true);
    expect(cols.filter((c) => c.meta?.rowHeader === true)).toHaveLength(1);
  });

  it("sorting flags", () => {
    const cols = compareColumns(refs(), dates);
    const sortable = cols.filter((c) => c.enableSorting !== false).map((c) => c.id);
    expect(sortable).toEqual(["bssid", "essid", "status", "security_class", "band", "channel", "best_power"]);
  });

  it("status cell has glyph and word; persisting word only; randomized tag on essid", () => {
    const page = comparePageSample();
    const cols = compareColumns(refs(), dates);
    const gone = page.rows.find((r) => r.status === "gone")!;
    const { container, unmount } = render(<Harness row={gone} columns={cols} />);
    const td = container.querySelector('td[data-col="status"]')!;
    expect(td.textContent).toBe("gone");
    expect(td.querySelector("svg path")).not.toBeNull();
    unmount();
    const rand = page.rows.find((r) => r.randomized)!;
    const r2 = render(<Harness row={rand} columns={cols} />);
    expect(r2.container.querySelector('td[data-col="essid"]')!.textContent).toContain("randomized");
    expect(r2.container.querySelector('td[data-col="status"] svg path')).toBeNull();
    r2.unmount();
    const plain = render(<Harness row={gone} columns={cols} />);
    expect(plain.container.querySelector(".compare-cell__tag")).toBeNull();
  });

  it("drive headers and cells", () => {
    const page = comparePageSample();
    const hostile = compareSessions.map((s, i) =>
      i === 1 ? { ...s, label: "Cafe" + hostileRlo + hostileEsc } : s,
    );
    const cols = compareColumns(driveRefs(hostile), dates);
    const row = page.rows.find((r) => r.status === "gone")!; // seen only in drive 0
    const { container } = render(<Harness row={row} columns={cols} />);
    const heads = Array.from(container.querySelectorAll("th")).slice(-3);
    expect(heads.map((h) => h.textContent)).toEqual(["B", "2", "3"]);
    const second = heads[1].querySelector("span")!;
    for (const attr of ["aria-label", "title"]) {
      const v = second.getAttribute(attr)!;
      expect(v).toContain(" · 2025-09-26");
      expect(/[\p{Cc}\p{Cf}]/u.test(v)).toBe(false);
    }
    expect(second.getAttribute("aria-label")).toBe(second.getAttribute("title"));
    const cells = Array.from(container.querySelectorAll('td[data-col^="drive_"]'));
    expect(cells.map((c) => c.querySelector("[aria-hidden]")!.textContent)).toEqual(["✓", "·", "·"]);
    expect(cells[0].querySelector(".visually-hidden")!.textContent).toBe("seen in ref-drive run (Thu)");
    expect(cells[2].querySelector(".visually-hidden")!.textContent).toBe("not seen in Airport loop");
    expect(/[\p{Cc}\p{Cf}]/u.test(cells[1].textContent ?? "")).toBe(false);
  });

  it("hideable ids are the compareState array, with one drives group", () => {
    expect(COMPARE_HIDEABLE_COLUMN_IDS).toBe(STATE_IDS);
    expect(DRIVES_GROUP_ID).toBe("drives");
    expect(COMPARE_HIDEABLE_COLUMN_IDS).not.toContain("bssid");
    expect(COMPARE_HIDEABLE_COLUMN_IDS.filter((i) => i === "drives")).toHaveLength(1);
    const ids = new Set(compareColumns(refs(), dates).map((c) => c.id));
    for (const id of COMPARE_HIDEABLE_COLUMN_IDS) if (id !== "drives") expect(ids.has(id)).toBe(true);
  });

  it("labels and drive ids", () => {
    const labels = compareColumnLabels(3);
    expect(labels).toBeInstanceOf(Map);
    expect(labels.get("drives")).toBe("Drives (B to 3)");
    expect(labels.get("essid")).toBe("ESSID");
    expect(driveColumnIds(3)).toEqual(["drive_0", "drive_1", "drive_2"]);
  });

  it("has no pqc, state or uptime column", () => {
    const ids = compareColumns(refs(), dates).map((c) => c.id as string);
    for (const banned of ["pqc", "pqc_bits", "pqc_nist", "state", "uptime"]) {
      expect(ids).not.toContain(banned);
    }
  });

  it("adds security_change after status only under the changed filter", () => {
    const ids = (st: string | null) => compareColumns(refs(), dates, st).map((c) => c.id);
    expect(ids("changed")).toEqual([
      "bssid", "essid", "status", "security_change", "security_class", "band", "channel",
      "best_power", "vendor", "drive_0", "drive_1", "drive_2",
    ]);
    expect(ids(null)).not.toContain("security_change");
    expect(ids("gone")).not.toContain("security_change");
  });

  it("keeps security_change while it is the active sort outside changed (WR-05)", () => {
    const ids = (st: string | null) =>
      compareColumns(refs(), dates, st, "security_change").map((c) => c.id);
    expect(ids(null).indexOf("security_change")).toBe(ids(null).indexOf("status") + 1);
    expect(ids("gone")).toContain("security_change");
    expect(compareColumns(refs(), dates, null, "essid").map((c) => c.id)).not.toContain(
      "security_change",
    );
    const row = comparePageSample().rows.find((r) => r.status !== "changed")!;
    const cols = compareColumns(refs(), dates, null, "security_change");
    const { container } = render(<Harness row={row} columns={cols} />);
    expect(container.querySelector('td[data-col="security_change"]')!.textContent).toBe("");
  });

  it("security_change is sortable, sized by its token, and never pickable or hideable", () => {
    const col = compareColumns(refs(), dates, "changed").find((c) => c.id === "security_change")!;
    expect(col.enableSorting).toBe(true);
    expect(col.header).toBe("Security change");
    expect(col.meta?.widthVar).toBe("--table-col-security-change");
    expect(compareColumnLabels(3).has("security_change")).toBe(false);
    expect(COMPARE_HIDEABLE_COLUMN_IDS).not.toContain("security_change");
  });

  it("the change cell names the served change and direction", () => {
    const page = comparePageSample();
    const row = page.rows.find((r) => r.status === "changed")!;
    const cols = compareColumns(refs(), dates, "changed");
    const { container } = render(<Harness row={row} columns={cols} />);
    const td = container.querySelector('td[data-col="security_change"]')!;
    expect(td.textContent).toContain("WPA2 to Open, downgrade");
  });
});

/*
 * N-07 / D-771. `enableSorting: true` is not enough: TanStack's getCanSort also needs an
 * accessor, so a column without one rendered the plain head (no button, no caret). Read the
 * flag from a real table instance, not from the column definition.
 */
describe("compareColumns sort capability (N-07, D-771)", () => {
  function canSortById(statusFilter: string | null) {
    const row = comparePageSample().rows.find((r) => r.status === "changed")!;
    const cols = compareColumns(refs(), dates, statusFilter);
    let table!: Table<CompareRow>;
    function Grab() {
      table = useReactTable({ data: [row], columns: cols, getCoreRowModel: getCoreRowModel() });
      return null;
    }
    render(<Grab />);
    return new Map(table.getAllLeafColumns().map((c) => [c.id, c.getCanSort()]));
  }

  it("security_change can sort in a real table instance; vendor and the drive columns cannot", () => {
    const can = canSortById("changed");
    expect(can.get("security_change")).toBe(true);
    expect(can.get("vendor")).toBe(false);
    expect(can.get("drive_0")).toBe(false);
    for (const id of ["essid", "status", "security_class", "band", "channel", "best_power"]) {
      expect(can.get(id), id).toBe(true);
    }
  });

  it("best_power keeps the network table's column but sizes its own width token (D-772)", () => {
    const col = compareColumns(refs(), dates, null).find((c) => c.id === "best_power")!;
    expect(col.header).toBe("Best power");
    expect(col.meta?.widthVar).toBe("--table-col-best-power");
    expect(col.meta?.align).toBe("right");
  });
});
