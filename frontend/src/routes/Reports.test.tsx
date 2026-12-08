/**
 * `Reports` -- the report list (D-288, RPT-01, A-10.2-6; 10.2-UI-SPEC § 1).
 * The query hooks are mocked; every expected string is a literal.
 */

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client.ts";
import type { ReportSummary } from "../api/types.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import { underTz } from "../test/tz.ts";

const state = vi.hoisted(() => ({
  list: {} as Record<string, unknown>,
  remove: {} as Record<string, unknown>,
}));

vi.mock("../api/queries.ts", () => ({
  useReports: () => state.list,
  useDeleteReport: () => state.remove,
}));

import { Reports } from "./Reports.tsx";
import reportsCss from "./Reports.css?raw";

const ENTRIES: ReportSummary[] = [
  { id: 3, name: "Weekly sweep", sections: 4, updated_utc: "2026-10-03T13:12:00Z" },
  { id: 2, name: "Solo", sections: 1, updated_utc: "2026-10-02T08:00:00Z" },
  { id: 1, name: "Old one", sections: 2, updated_utc: "2026-09-01T08:00:00Z" },
];

let mutate: ReturnType<typeof vi.fn>;

function setList(over: Record<string, unknown>) {
  state.list = {
    data: ENTRIES,
    error: null,
    isPending: false,
    refetch: vi.fn(),
    ...over,
  };
}

function mount() {
  return render(
    <MemoryRouter initialEntries={["/reports"]}>
      <Reports />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  mutate = vi.fn();
  state.remove = { mutate, reset: vi.fn(), isPending: false, isError: false, error: null };
  setList({});
});
afterEach(() => vi.restoreAllMocks());

describe("Reports: states", () => {
  it("shows a labelled skeleton while pending", () => {
    setList({ data: undefined, isPending: true });
    mount();
    expect(screen.getByLabelText("Loading reports")).toBeTruthy();
    expect(screen.queryByTestId("reports-empty")).toBeNull();
  });

  it("shows a refusal whose retry refetches", () => {
    const refetch = vi.fn();
    setList({
      data: undefined,
      error: new ApiError(500, { error: "list exploded", tier: 2 }, ""),
      refetch,
    });
    mount();
    expect(screen.getByText("list exploded")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("shows the empty state with one accent New report to /reports/new", () => {
    setList({ data: [] });
    const { container } = mount();
    const empty = screen.getByTestId("reports-empty");
    expect(within(empty).getByText("No reports yet")).toBeTruthy();
    expect(empty.textContent).toContain("Create one to start.");
    expect(container.querySelectorAll(".btn--primary")).toHaveLength(1);
    expect(within(empty).getByRole("button", { name: "New report" })).toBeTruthy();
  });

  it("shows the updated instant in the browser's zone, not the UTC digits (CR-02)", () => {
    underTz("America/New_York", () => {
      mount();
      const first = screen.getAllByTestId("report-row")[0];
      // 13:12Z is 9:12 AM in New York (UTC-04:00 in October).
      expect(first.textContent).toContain("Updated Sat 3 Oct 2026, 9:12 AM");
      expect(first.textContent).not.toContain("1:12 PM");
    });
  });

  it("lists rows in served order with name link, count, local time and actions", () => {
    mount();
    expect(screen.getByRole("heading", { name: "Reports" })).toBeTruthy();
    const rows = screen.getAllByTestId("report-row");
    expect(rows).toHaveLength(3);
    const first = rows[0];
    const link = within(first).getByRole("link", { name: "Weekly sweep" });
    expect(link.getAttribute("href")).toBe("/reports/3");
    expect(link.getAttribute("title")).toBe("Weekly sweep");
    expect(first.textContent).toContain("4 sections");
    expect(rows[1].textContent).toContain("1 section");
    expect(rows[1].textContent).not.toContain("1 sections");
    // UPDATED BECAUSE THE CONTRACT MOVED (CR-02): `updated_utc` is a UTC instant, shown in
    // browser local time (UI-SPEC § 1). The old pin fed it to `localDateTime`, which prints
    // the UTC digits unconverted, so the defect was locked in rather than caught.
    expect(first.textContent).toContain(`Updated ${utcIsoToLocalDisplay("2026-10-03T13:12:00Z")}`);
    const edit = within(first).getByRole("link", { name: 'Edit report "Weekly sweep"' });
    expect(edit.getAttribute("href")).toBe("/reports/3/edit");
    expect(edit.className).toContain("btn btn--secondary");
    expect(edit.textContent).toBe("Edit");
    expect(
      within(first).getByRole("button", { name: 'Delete report "Weekly sweep"' }).textContent,
    ).toBe("Delete");
  });

  it("links the header New report to /reports/new as secondary, with no accent", () => {
    const { container } = mount();
    const link = screen.getByRole("link", { name: "New report" });
    expect(link.getAttribute("href")).toBe("/reports/new");
    expect(link.className).toContain("btn--secondary");
    expect(container.querySelectorAll(".btn--primary")).toHaveLength(0);
  });

  it("renders a hostile name as text and creates no element", () => {
    setList({
      data: [{ id: 9, name: "<img src=x onerror=y>", sections: 0, updated_utc: "2026-10-03T13:12:00Z" }],
    });
    const { container } = mount();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=y>")).toBeTruthy();
  });

  it("uses only router-relative links", () => {
    const { container } = mount();
    for (const a of Array.from(container.querySelectorAll("a"))) {
      expect(a.getAttribute("href")).toMatch(/^\/reports/);
      expect(a.getAttribute("href")).not.toContain("/app");
    }
  });
});

describe("Reports: delete", () => {
  function openDelete(name: string) {
    fireEvent.click(screen.getByRole("button", { name: `Delete report "${name}"` }));
  }

  it("opens the inline confirmation with Keep report focused", async () => {
    mount();
    openDelete("Weekly sweep");
    expect(
      screen.getByText(
        'Delete "Weekly sweep"? This cannot be undone. Saved queries it uses are not deleted.',
      ),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete report" }).className).toContain("btn--danger");
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Keep report" })));
    expect(mutate).not.toHaveBeenCalled();
  });

  it("Escape keeps the report and returns focus to that row's Delete", async () => {
    mount();
    openDelete("Solo");
    fireEvent.keyDown(screen.getByRole("button", { name: "Keep report" }), { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Delete report" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: 'Delete report "Solo"' })));
  });

  it("Keep report restores the actions and the focus", async () => {
    mount();
    openDelete("Solo");
    fireEvent.click(screen.getByRole("button", { name: "Keep report" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: 'Delete report "Solo"' })));
    expect(mutate).not.toHaveBeenCalled();
  });

  it("confirming deletes once, hides the row, announces, and focuses the next name", async () => {
    mutate.mockImplementation((_id: number, opts: { onSuccess: () => void }) => opts.onSuccess());
    mount();
    openDelete("Weekly sweep");
    fireEvent.click(screen.getByRole("button", { name: "Delete report" }));
    expect(mutate).toHaveBeenCalledTimes(1);
    expect(mutate.mock.calls[0][0]).toBe(3);
    expect(screen.queryByText("Weekly sweep")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe('Deleted "Weekly sweep".');
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "Solo" })),
    );
  });

  it("focuses the previous name when the last row is deleted", async () => {
    mutate.mockImplementation((_id: number, opts: { onSuccess: () => void }) => opts.onSuccess());
    mount();
    openDelete("Old one");
    fireEvent.click(screen.getByRole("button", { name: "Delete report" }));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "Solo" })),
    );
  });

  it("focuses the header New report when the only report is deleted", async () => {
    setList({ data: [ENTRIES[0]] });
    mutate.mockImplementation((_id: number, opts: { onSuccess: () => void }) => opts.onSuccess());
    mount();
    openDelete("Weekly sweep");
    fireEvent.click(screen.getByRole("button", { name: "Delete report" }));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("link", { name: "New report" })),
    );
  });

  it("disables Delete report while the request is pending", () => {
    state.remove = { ...state.remove, isPending: true };
    mount();
    openDelete("Solo");
    expect((screen.getByRole("button", { name: "Delete report" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows a failed delete's refusal verbatim and keeps the row", () => {
    state.remove = {
      ...state.remove,
      isError: true,
      error: new ApiError(409, { error: "report is locked", tier: 2 }, ""),
    };
    mount();
    openDelete("Solo");
    expect(screen.getByText("report is locked")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Solo" })).toBeTruthy();
  });
});

describe("Reports link buttons (D-750)", () => {
  it("draw bare at rest and underline on hover and focus", () => {
    expect(reportsCss).toContain(".reports__header a.btn");
    expect(reportsCss).toContain(".reports__header a.btn:hover");
    expect(reportsCss).toContain(".reports__header a.btn:focus-visible");
    expect(reportsCss).toContain(".reports__actions a.btn");
    expect(reportsCss).toContain(".reports__actions a.btn:hover");
    expect(reportsCss).toContain(".reports__actions a.btn:focus-visible");
  });
});
