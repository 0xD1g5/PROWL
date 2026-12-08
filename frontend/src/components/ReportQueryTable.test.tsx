import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { QueryRow, ReportAsOf, ReportSavedQueryRef, ReportSide } from "../api/types.ts";
import { disclosureLine } from "../format/query.ts";
import { MIXED_PMF } from "../test/disclosure.ts";
import { rowEssidScriptPayload, rowNamed } from "../test/fixtures.ts";
import { ReportQueryTable } from "./ReportQueryTable.tsx";

const asOf = (name: string, key = "k1"): ReportAsOf => ({
  session_key: key,
  name,
  local_start: "2026-03-01T10:00:00",
});

function rowAt(i: number): QueryRow {
  const hex = i.toString(16).padStart(2, "0");
  return {
    ...rowNamed,
    bssid: ["a4", "2b", "b0", "00", "01", hex].join(":"),
    essid: `net-${i}`,
    session_id: 1,
    session_key: "k1",
    session_name: "run one",
  };
}

const saved = (over: Partial<ReportSavedQueryRef> = {}): ReportSavedQueryRef => ({
  id: 1,
  name: "Strong open",
  canonical: "security = open",
  hide: [],
  sort: "best_power",
  dir: "desc",
  ...over,
});

function sideOf(over: Partial<ReportSide> = {}, n = 280, total = 280, d = 3706): ReportSide {
  return {
    status: "ok",
    as_of: [asOf("run one")],
    outside_scope: false,
    refusal: null,
    query: {
      rows: Array.from({ length: n }, (_, i) => rowAt(i)),
      total,
      scope_total: d,
      capped: false,
      disclosure: null,
    },
    posture: null,
    summary: null,
    cross_session: null,
    ...over,
  };
}

function setup(side: ReportSide, savedQuery: ReportSavedQueryRef | null = saved()) {
  const ui = (s: ReportSide) => (
    <MemoryRouter basename="/app" initialEntries={["/app/reports/1/run"]}>
      <ReportQueryTable side={s} savedQuery={savedQuery} heading="Strong open" />
    </MemoryRouter>
  );
  const view = render(ui(side));
  return { ...view, rerenderSide: (s: ReportSide) => view.rerender(ui(s)) };
}

describe("ReportQueryTable", () => {
  it("renders the N of D readout, the first 50 rows and the pager without a size select", () => {
    const { container } = setup(sideOf());
    expect(screen.getByTestId("report-query-readout").textContent).toBe(
      "280 of 3,706 networks in run one match this query",
    );
    expect(container.querySelectorAll("tbody tr").length).toBe(50);
    expect(screen.getByTestId("pager-readout").textContent).toBe("1–50 of 280 matching · 3,706 in scope");
    expect(screen.queryByTestId("pager-size")).toBeNull();
    expect(screen.queryByText("Rows per page")).toBeNull();
  });

  it("figures in the readout are mono spans", () => {
    setup(sideOf());
    const figs = screen.getByTestId("report-query-readout").querySelectorAll(".report-query__figure");
    expect(Array.from(figs).map((f) => f.textContent)).toEqual(["280", "3,706"]);
  });

  it("Next shows rows 51-100 locally", () => {
    const { container } = setup(sideOf());
    fireEvent.click(screen.getByTestId("pager-next"));
    expect(screen.getByTestId("pager-readout").textContent).toBe("51–100 of 280 matching · 3,706 in scope");
    expect(container.querySelectorAll("tbody tr").length).toBe(50);
    expect(container.textContent).toContain("net-50");
    expect(container.textContent).not.toContain("net-49 ");
  });

  it("renders the saved visible columns only, in display order", () => {
    const { container } = setup(sideOf(), saved({ hide: ["vendor", "channel"] }));
    const ids = Array.from(container.querySelectorAll("th[data-sort-id]")).map((t) =>
      t.getAttribute("data-sort-id"),
    );
    expect(ids).not.toContain("vendor");
    expect(ids).not.toContain("channel");
    expect(ids).toContain("essid");
    expect(ids[ids.length - 1]).toBe("best_power");
  });

  it("header cells have no sort button and the saved sort column carries aria-sort", () => {
    const { container } = setup(sideOf());
    expect(container.querySelectorAll("thead button").length).toBe(0);
    const th = container.querySelector('th[data-sort-id="best_power"]');
    expect(th?.getAttribute("aria-sort")).toBe("descending");
    expect(container.querySelectorAll("th[aria-sort]").length).toBe(1);
  });

  it("ascending saved sort is aria-sort ascending", () => {
    const { container } = setup(sideOf(), saved({ sort: "channel", dir: "asc" }));
    expect(container.querySelector('th[data-sort-id="channel"]')?.getAttribute("aria-sort")).toBe(
      "ascending",
    );
  });

  it("renders the sort sentence under the table", () => {
    setup(sideOf());
    expect(screen.getByTestId("report-sort-sentence").textContent).toBe(
      "Sorted by Power, strongest first, as saved.",
    );
  });

  it("several sessions render the multi-session readout and note", () => {
    setup(sideOf({ as_of: [asOf("run one"), asOf("run two", "k2")] }, 10, 10, 20));
    expect(screen.getByTestId("report-query-readout").textContent).toBe(
      "10 of 20 network observations across 2 sessions match this query",
    );
    expect(
      screen.getByText("A network seen in more than one session is counted once for each session."),
    ).toBeTruthy();
  });

  it("a capped result shows the cap line above the table and pages over the served rows", () => {
    const side = sideOf({}, 120, 7403, 9000);
    side.query!.capped = true;
    const { container } = setup(side);
    const cap = screen.getByTestId("report-cap-line");
    expect(cap.textContent).toBe("Showing 5,000 of 7,403; export the query as CSV for all rows.");
    const table = container.querySelector("table")!;
    expect(cap.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByTestId("report-query-readout").textContent).toContain("7,403");
    // UPDATED BECAUSE THE CONTRACT MOVED (WR-03): on a capped result the served row count is
    // the display cap, not a match count, so the pager states the rows shown and drops the
    // "matching · in scope" clause; the readout and the cap line above carry the real figures.
    expect(screen.getByTestId("pager-readout").textContent).toBe("1–50 of 120");
    expect(screen.getByTestId("pager-readout").textContent).not.toContain("matching");
  });

  it.each([
    ["no_sessions", "section-no-sessions", false, "No sessions in scope for this section."],
    ["empty_scope", "section-empty-scope", false, "There are no networks in run one."],
    ["no_match", "section-no-match", false, 'No networks in run one match "Strong open" (0 of 3,706).'],
  ] as const)("the %s arm renders its sentence and no table", (status, testid, outside, text) => {
    const side = sideOf({ status, outside_scope: outside, query: null });
    if (status === "no_match") {
      side.query = { rows: [], total: 0, scope_total: 3706, capped: false, disclosure: null };
    }
    const { container } = setup(side);
    expect(screen.getByTestId(testid).textContent).toBe(text);
    expect(container.querySelector("table")).toBeNull();
  });

  it("outside_scope names the saved query", () => {
    const { container } = setup(sideOf({ status: "no_sessions", outside_scope: true, query: null, as_of: [] }));
    expect(screen.getByTestId("section-no-sessions").textContent).toContain(
      'The saved query "Strong open" names only sessions outside this run\'s scope.',
    );
    expect(container.querySelector("table")).toBeNull();
  });

  it("page resets to 1 when the side object changes", () => {
    const { rerenderSide } = setup(sideOf());
    fireEvent.click(screen.getByTestId("pager-next"));
    expect(screen.getByTestId("pager-readout").textContent).toContain("51–100");
    rerenderSide(sideOf());
    expect(screen.getByTestId("pager-readout").textContent).toContain("1–50");
  });

  it("an ESSID carrying markup renders as text", () => {
    const side = sideOf({}, 1, 1, 1);
    side.query!.rows = [{ ...rowEssidScriptPayload, session_id: 1, session_key: "k1", session_name: "run one" }];
    const { container } = setup(side);
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<script>");
  });
});

describe("ReportQueryTable: never a nested scroller (D-300, T-11-23)", () => {
  it("the report table's region is the plain scroll region, without the sticky modifier", () => {
    const { container } = setup(sideOf());
    const region = container.querySelector('[role="region"]');
    expect(region?.classList.contains("network-table__scroll")).toBe(true);
    expect(region?.classList.contains("network-table__scroll--sticky")).toBe(false);
  });

  it("shows the disclosure line under the readout and above the table (PAR-05, D-624)", () => {
    const base = sideOf();
    const side = sideOf({ query: { ...base.query!, disclosure: MIXED_PMF } });
    const { container } = setup(side);
    const line = screen.getByTestId("report-query-disclosure");
    expect(line.textContent).toBe(disclosureLine(MIXED_PMF));
    expect(line.getAttribute("aria-hidden")).toBeNull();
    expect(line.className).toContain("query-results__disclosure");
    const readout = screen.getByTestId("report-query-readout");
    const table = container.querySelector("table")!;
    expect(readout.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(line.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(line.querySelectorAll(".query-results__figure").length).toBeGreaterThan(0);
  });

  it("renders no disclosure element when the section has none", () => {
    setup(sideOf());
    expect(screen.queryByTestId("report-query-disclosure")).toBeNull();
  });

  it("a no-match section keeps its disclosure line", () => {
    const side = sideOf({ status: "no_match" });
    side.query = { rows: [], total: 0, scope_total: 3706, capped: false, disclosure: MIXED_PMF };
    setup(side);
    expect(screen.getByTestId("report-query-disclosure").textContent).toBe(
      disclosureLine(MIXED_PMF),
    );
  });
});
