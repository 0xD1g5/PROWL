import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { QueryRow } from "../api/types.ts";
import { QUERY_DEFAULT_HIDE } from "../format/queryState.ts";
import { nativeNetworkRow, notLocatedKismetRow, rowNamed } from "../test/fixtures.ts";
import { networkColumns } from "./columns.tsx";
import {
  QUERY_COLUMN_IDS,
  QUERY_COLUMN_LABELS,
  QUERY_HIDEABLE_COLUMN_IDS,
  queryColumns,
} from "./queryColumns.tsx";

const MAC = ["a4", "2b", "b0", "11", "22", "33"].join(":");

function queryRow(overrides: Partial<QueryRow> = {}): QueryRow {
  return {
    ...rowNamed,
    bssid: MAC,
    session_id: 7,
    session_key: "k7",
    session_name: "ref-drive run",
    ...overrides,
  };
}

function column(id: string): ColumnDef<QueryRow> {
  const found = queryColumns.find((c) => c.id === id);
  if (found === undefined) throw new Error(`no column ${id}`);
  return found;
}

function renderCell(id: string, row: QueryRow) {
  const def = column(id);
  const cell = def.cell as (ctx: { row: { original: QueryRow } }) => ReactNode;
  return render(
    <MemoryRouter basename="/app" initialEntries={["/app/query"]}>
      {cell({ row: { original: row } })}
    </MemoryRouter>,
  );
}

describe("queryColumns", () => {
  it("has the twenty ids in order, best_power last, essid the only row header", () => {
    expect(queryColumns.map((c) => c.id)).toEqual([...QUERY_COLUMN_IDS]);
    expect(QUERY_COLUMN_IDS).toHaveLength(20);
    expect(QUERY_COLUMN_IDS[19]).toBe("best_power");
    // D-611 / D-621: mobile and span_m after kismet_type, pmf after pqc_nist.
    expect(QUERY_COLUMN_IDS.indexOf("mobile")).toBe(QUERY_COLUMN_IDS.indexOf("kismet_type") + 1);
    expect(QUERY_COLUMN_IDS.indexOf("span_m")).toBe(QUERY_COLUMN_IDS.indexOf("mobile") + 1);
    expect(QUERY_COLUMN_IDS.indexOf("pmf")).toBe(QUERY_COLUMN_IDS.indexOf("pqc_nist") + 1);
    expect(queryColumns.filter((c) => c.meta?.rowHeader === true).map((c) => c.id)).toEqual([
      "essid",
    ]);
  });

  it("reuses the network table's cells by identity", () => {
    for (const id of [
      "essid",
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "state",
      "best_power",
      "pmf",
      "mobile",
    ]) {
      const network = networkColumns.find((c) => c.id === id);
      expect(network).toBeDefined();
      expect(column(id).cell).toBe(network?.cell);
    }
  });

  it("links the session cell to that session's table filtered to the BSSID", () => {
    const { container } = renderCell("session", queryRow());
    const link = container.querySelector("a");
    expect(link).not.toBeNull();
    expect(link?.getAttribute("href")).toBe(
      `/app/sessions/7/networks?q=${encodeURIComponent(MAC)}&k=k7`,
    );
    expect(link?.querySelector(".query-results__session-name")?.textContent).toBe("ref-drive run");
    expect(link?.textContent).toBe(
      "ref-drive run: open this network in that session's network table",
    );
  });

  it("renders an HTML-shaped session name literally", () => {
    const name = ["<img src=x ", "onerror=alert(1)>"].join("");
    const { container } = renderCell("session", queryRow({ session_name: name }));
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector(".query-results__session-name")?.textContent).toBe(name);
  });

  it("renders the bssid in mono verbatim", () => {
    const { container } = renderCell("bssid", queryRow());
    const span = container.querySelector("span");
    expect(span?.textContent).toBe(MAC);
    expect(span?.className).toContain("network-cell--num");
  });

  it("renders the tier compact: no reason span for a not-located row", () => {
    const { container } = renderCell("tier", queryRow({ est_method: null, err_m: null }));
    expect(container.querySelector(".network-detail__reason")).toBeNull();
    expect(container.querySelector("[data-est-method]")).not.toBeNull();
  });

  // XCK-03 supersedes D-571: the native fixture row now serves a tested radius of 1 m.
  it("renders a native row's tier as the aria-hidden glyph, the word native and its radius (D-570; XCK-03 supersedes D-571)", () => {
    const { container } = renderCell("tier", queryRow({ ...nativeNetworkRow, bssid: MAC }));
    const tier = container.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.dataset.estMethod).toBe("native_peak");
    expect(tier?.textContent).toBe(`${String.fromCodePoint(0x25c6)} native ±1m`);
    expect(tier?.querySelector('.tier-line__glyph[aria-hidden="true"]')).not.toBeNull();
  });

  it("folds the Kismet not-located reason into a compact tier title (D-573)", () => {
    const { container } = renderCell("tier", queryRow({ ...notLocatedKismetRow, bssid: MAC }));
    const title = container.querySelector("[data-est-method]")?.getAttribute("title") ?? "";
    expect(title).toContain("Kismet recorded no strongest-signal fix for this device");
    expect(title).not.toContain("GPS track");
    const airodump = renderCell("tier", queryRow({ est_method: null, err_m: null }));
    expect(airodump.container.querySelector("[data-est-method]")?.getAttribute("title")).toContain(
      "No sighting in this session could be placed from the GPS track.",
    );
  });

  it("renders times as local minutes with an ISO title, and null as an absence", () => {
    const { container } = renderCell("first_seen", queryRow());
    const span = container.querySelector("span.network-cell");
    expect(span?.textContent).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(span?.getAttribute("title")).toMatch(/^\d{4}-\d{2}-\d{2}T.*(Z|[+-]\d{2}:\d{2})$/);

    const absent = renderCell("last_seen", queryRow({ last_seen_utc: null }));
    expect(absent.container.querySelector("span.network-cell")).toBeNull();
    expect(absent.container.textContent).not.toContain("0");
    expect(absent.container.querySelector("[title]")).not.toBeNull();
  });

  it("declares the width tokens", () => {
    expect(column("session").meta?.widthVar).toBe("--table-col-session");
    expect(column("bssid").meta?.widthVar).toBe("--table-col-bssid");
    expect(column("tier").meta?.widthVar).toBe("--table-col-tier");
    expect(column("first_seen").meta?.widthVar).toBe("--table-col-time");
    expect(column("last_seen").meta?.widthVar).toBe("--table-col-time");
    expect(column("pmf").meta?.widthVar).toBe("--table-col-pmf");
    expect(column("mobile").meta?.widthVar).toBe("--table-col-mobile");
    expect(column("span_m").meta?.widthVar).toBe("--table-col-span");
  });

  it("labels the three new columns PMF, Mobile and Span", () => {
    expect(QUERY_COLUMN_LABELS.get("pmf")).toBe("PMF");
    expect(QUERY_COLUMN_LABELS.get("mobile")).toBe("Mobile");
    expect(QUERY_COLUMN_LABELS.get("span_m")).toBe("Span");
  });

  describe("Span cell (D-619, UI-SPEC 3a)", () => {
    it("shows the figure in mono with the Mobile title for a value", () => {
      const row = queryRow({
        mobile: { state: "value", value: true, reason: null },
        span_m: { state: "value", value: 4321.5, reason: null },
      });
      const { container } = renderCell("span_m", row);
      const cell = container.querySelector("span.network-cell");
      expect(cell?.textContent).toBe("4.4 km");
      expect(cell?.className).toContain("network-cell--num");
      const titled = container.querySelector("[title]");
      expect(titled?.getAttribute("title")).toContain("Mobile device: heard across 4.4 km");
    });

    it("rounds a span at or below 1 km down to whole metres", () => {
      const row = queryRow({
        mobile: { state: "value", value: false, reason: null },
        span_m: { state: "value", value: 999.9, reason: null },
      });
      expect(renderCell("span_m", row).container.textContent).toBe("999 m");
    });

    it("reads the full n/a sentence for an airodump row", () => {
      const row = queryRow({
        mobile: { state: "na", value: null, reason: "airodump" },
        span_m: { state: "na", value: null, reason: "airodump" },
      });
      const { container } = renderCell("span_m", row);
      expect(container.textContent).toBe("n/a (not captured by airodump)");
      expect(container.querySelector("[data-not-captured]")).not.toBeNull();
    });

    it("is a dash with the reason as its title for unknown, never a zero or blank", () => {
      const row = queryRow({
        mobile: { state: "unknown", value: null, reason: "no_location" },
        span_m: { state: "unknown", value: null, reason: "no_location" },
      });
      const { container } = renderCell("span_m", row);
      expect(container.textContent).not.toContain("0");
      expect(container.textContent?.trim()).not.toBe("");
      expect(container.querySelector("[title]")?.getAttribute("title")).toContain(
        "Mobile unknown",
      );
    });
  });

  it("derives hideable ids and labels; the default hide is hideable", () => {
    expect(QUERY_HIDEABLE_COLUMN_IDS).not.toContain("essid");
    expect(QUERY_HIDEABLE_COLUMN_IDS).toHaveLength(19);
    for (const id of QUERY_DEFAULT_HIDE) expect(QUERY_HIDEABLE_COLUMN_IDS).toContain(id);
    expect(QUERY_COLUMN_LABELS.get("tier")).toBe("Position");
    expect(QUERY_COLUMN_LABELS.get("session")).toBe("Session");
    expect(QUERY_COLUMN_LABELS.get("__proto__")).toBeUndefined();
  });
});
