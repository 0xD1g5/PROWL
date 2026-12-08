/**
 * `ReportEditor` -- the report editor (D-274, D-275, D-276, D-287, D-288; 10.2-UI-SPEC § 2).
 * The query hooks are mocked; every expected string is a literal.
 */

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client.ts";
import type { ReportDefinition, ReportDetail, SessionCard } from "../api/types.ts";

const state = vi.hoisted(() => ({
  report: {} as Record<string, unknown>,
  reportCalls: [] as { id: number; enabled: boolean | undefined }[],
  limits: {} as Record<string, unknown>,
  saved: {} as Record<string, unknown>,
  sessions: {} as Record<string, unknown>,
  create: vi.fn(),
  overwrite: vi.fn(),
  rename: vi.fn(),
}));

vi.mock("../api/queries.ts", () => ({
  useReport: (id: number, enabled?: boolean) => {
    state.reportCalls.push({ id, enabled });
    return state.report;
  },
  useReportLimits: () => state.limits,
  useSavedQueries: () => state.saved,
  useSessions: () => state.sessions,
  useCreateReport: () => ({ mutateAsync: state.create }),
  useOverwriteReport: () => ({ mutateAsync: state.overwrite }),
  useRenameReport: () => ({ mutateAsync: state.rename }),
}));

import { ReportEditor } from "./ReportEditor.tsx";
import editorCss from "./ReportEditor.css?raw";

const session = (key: string, name: string, localStart: string): SessionCard =>
  ({ session_key: key, name, local_start: localStart, ingested_utc: null }) as SessionCard;

const SESSIONS = [
  session("k-a", "Drive A", "2026-01-01T10:00:00"),
  session("k-b", "Drive B", "2026-03-01T10:00:00"),
  session("k-c", "Drive C", "2026-02-01T10:00:00"),
];

const SAVED = [
  { id: 4, name: "WEP and open", updated_utc: "2026-10-01T00:00:00Z" },
  { id: 9, name: "Strong signal", updated_utc: "2026-10-01T00:00:00Z" },
];

function detail(
  def: Partial<ReportDefinition> & Pick<ReportDefinition, "sections">,
  over: Partial<ReportDetail> = {},
): ReportDetail {
  const definition: ReportDefinition = {
    v: 1,
    default_scope: { kind: "sessions", sessions: ["k-a"] },
    ...def,
  };
  return {
    id: 3,
    name: "Route audit",
    definition: JSON.stringify(definition),
    created_utc: "2026-10-01T00:00:00Z",
    updated_utc: "2026-10-02T00:00:00Z",
    valid: true,
    refusal: null,
    ...over,
  };
}

const THREE = detail({
  sections: [
    { type: "query", saved_query_id: 4, heading: null },
    { type: "pqc" },
    { type: "text", text: "Notes" },
  ],
});

function setReport(data: unknown, over: Record<string, unknown> = {}) {
  state.report = {
    data,
    error: null,
    isPending: data === undefined,
    refetch: vi.fn(),
    ...over,
  };
}

function Where() {
  const loc = useLocation();
  return <p data-testid="loc">{loc.pathname}</p>;
}

function mount(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/reports/new" element={<ReportEditor mode="create" />} />
        <Route path="/reports/:id/edit" element={<ReportEditor mode="edit" />} />
        <Route path="/reports/:id" element={<p>report page</p>} />
        <Route path="/reports" element={<p>report list</p>} />
        <Route path="/query" element={<p>query page</p>} />
      </Routes>
      <Where />
    </MemoryRouter>,
  );
}

const LIMITS = { max_sections: 20, max_text_chars: 4000, max_name_chars: 100 };

beforeEach(() => {
  state.reportCalls = [];
  state.create = vi.fn();
  state.overwrite = vi.fn();
  state.rename = vi.fn();
  state.limits = { data: LIMITS, isPending: false, error: null };
  state.saved = {
    data: SAVED,
    isPending: false,
    isSuccess: true,
    isError: false,
    error: null,
    refetch: vi.fn(),
  };
  state.sessions = { data: SESSIONS, isPending: false };
  setReport(THREE);
});
afterEach(() => vi.restoreAllMocks());

const button = (name: string) => screen.getByRole("button", { name });
const legends = () =>
  Array.from(document.querySelectorAll("legend")).map((l) => l.textContent?.replace(/\s+/g, " ").trim());

describe("ReportEditor: create mode", () => {
  it("opens an empty draft with no report request", () => {
    mount("/reports/new");
    expect(screen.getByRole("heading", { level: 2, name: "New report" })).toBeTruthy();
    expect((screen.getByLabelText("Report name") as HTMLInputElement).value).toBe("");
    expect(legends()).toEqual([]);
    expect(state.reportCalls.every((c) => c.enabled === false || !Number.isFinite(c.id))).toBe(true);
  });

  it("defaults the scope to the newest session by sortKey, not served order", () => {
    mount("/reports/new");
    const group = screen.getByRole("group", { name: "Default scope" });
    expect(within(group).getByRole("button", { name: /Drive B/ })).toBeTruthy();
    expect(within(group).queryByRole("button", { name: /Drive A/ })).toBeNull();
    expect(within(group).queryByRole("button", { name: /Drive C/ })).toBeNull();
  });

  it("defaults to an empty selection when there are no sessions", () => {
    state.sessions = { data: [], isPending: false };
    mount("/reports/new");
    const group = screen.getByRole("group", { name: "Default scope" });
    expect(within(group).getByRole("button", { name: "Choose sessions" })).toBeTruthy();
  });
});

describe("ReportEditor: edit mode load states", () => {
  it("shows a skeleton while the report is pending", () => {
    setReport(undefined);
    mount("/reports/3/edit");
    expect(screen.getByLabelText("Loading report")).toBeTruthy();
  });

  it("loads the draft from the definition", () => {
    mount("/reports/3/edit");
    expect(screen.getByRole("heading", { level: 2, name: "Edit report" })).toBeTruthy();
    expect((screen.getByLabelText("Report name") as HTMLInputElement).value).toBe("Route audit");
    expect(legends()).toEqual([
      "Section 1 · Saved query",
      "Section 2 · PQC posture",
      "Section 3 · Text",
    ]);
    expect(state.reportCalls[0]).toEqual({ id: 3, enabled: true });
  });

  it("renders report-invalid-id for a non-numeric id and enables no request", () => {
    mount("/reports/abc/edit");
    expect(screen.getByTestId("report-invalid-id")).toBeTruthy();
    expect(screen.getByText("This address names no report")).toBeTruthy();
    expect(state.reportCalls.every((c) => c.enabled === false)).toBe(true);
  });

  it("renders report-not-found on a 404", () => {
    setReport(undefined, { error: new ApiError(404, { error: "no such report", tier: 1 }, ""), isPending: false });
    mount("/reports/3/edit");
    expect(screen.getByTestId("report-not-found")).toBeTruthy();
    expect(screen.getByText("This report no longer exists")).toBeTruthy();
  });

  it("announces stored content it cannot show and counts the draft as edited (WR-09)", () => {
    setReport({
      ...THREE,
      definition: JSON.stringify({
        v: 1,
        default_scope: { kind: "sessions", sessions: ["k-a"] },
        sections: [{ type: "pqc" }, { type: "chart" }, { type: "text", text: 5 }],
      }),
      valid: false,
      refusal: { error: "a section type is not recognised", operand: "sections[1].type" },
    });
    mount("/reports/3/edit");
    const notice = screen.getByTestId("report-lossy");
    expect(notice.textContent).toContain("cannot show");
    expect(notice.textContent).toContain("Saving the report replaces the stored definition without it.");
    // Nothing is dropped silently: the draft differs from the stored report, so Save is
    // the accent, the edited notice shows and Save is described by the lossy notice.
    expect(button("Save report").className).toContain("btn--primary");
    expect(screen.getByTestId("report-edited")).toBeTruthy();
    expect(button("Save report").getAttribute("aria-describedby")).toBe(notice.id);
  });

  it.each([
    ["a non-string session key", { default_scope: { kind: "sessions", sessions: ["k-a", 7] } }],
    ["a non-number saved query id", { sections: [{ type: "query", saved_query_id: "4", heading: null }] }],
    ["an unreadable definition", null],
  ])("treats %s as lossy too (WR-09)", (_name, over) => {
    const base = { v: 1, default_scope: { kind: "sessions", sessions: ["k-a"] }, sections: [{ type: "pqc" }] };
    setReport({ ...THREE, definition: over === null ? "{" : JSON.stringify({ ...base, ...over }) });
    mount("/reports/3/edit");
    expect(screen.getByTestId("report-lossy")).toBeTruthy();
  });

  it("a definition it can show in full has no lossy notice and Save at rest", () => {
    mount("/reports/3/edit");
    expect(screen.queryByTestId("report-lossy")).toBeNull();
    expect(button("Save report").className).toContain("btn--secondary");
    expect(button("Save report").getAttribute("aria-describedby")).toBeNull();
  });

  it("opens an invalid stored report with its refusal above and the block marked", () => {
    setReport(
      detail(
        { sections: [{ type: "pqc" }, { type: "text", text: "x" }] },
        { valid: false, refusal: { error: "text section is too long", operand: "sections[1].text" } },
      ),
    );
    mount("/reports/3/edit");
    expect(screen.getByText("text section is too long")).toBeTruthy();
    expect(screen.getByText("Refused")).toBeTruthy();
    expect(screen.getByLabelText("Text").getAttribute("aria-invalid")).toBe("true");
  });
});

describe("ReportEditor: add, move and remove", () => {
  it("adds each type at the end and focuses the first control", async () => {
    setReport(detail({ sections: [] }));
    mount("/reports/3/edit");
    fireEvent.click(button("Add saved query"));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Saved query")));
    fireEvent.click(button("Add PQC posture"));
    await waitFor(() => expect(document.activeElement).toBe(button("Remove section 2")));
    fireEvent.click(button("Add session summary"));
    await waitFor(() => expect(document.activeElement).toBe(button("Remove section 3")));
    fireEvent.click(button("Add text"));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Text")));
    expect(legends()).toEqual([
      "Section 1 · Saved query",
      "Section 2 · PQC posture",
      "Section 3 · Session summary",
      "Section 4 · Text",
    ]);
  });

  it("moves a section down, keeps focus on the same button and announces it", async () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Move down section 1"));
    expect(legends()).toEqual([
      "Section 1 · PQC posture",
      "Section 2 · Saved query",
      "Section 3 · Text",
    ]);
    await waitFor(() => expect(document.activeElement).toBe(button("Move down section 2")));
    expect(screen.getByRole("status").textContent).toBe(
      'Moved section "Saved query" to position 2 of 3.',
    );
  });

  it("moves a section up", () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Move up section 3"));
    expect(legends()).toEqual([
      "Section 1 · Saved query",
      "Section 2 · Text",
      "Section 3 · PQC posture",
    ]);
    expect(screen.getByRole("status").textContent).toBe(
      'Moved section "Text" to position 2 of 3.',
    );
  });

  it("keeps the end buttons in place with visibility hidden, not disabled", () => {
    mount("/reports/3/edit");
    const blocks = document.querySelectorAll("fieldset.report-section-editor");
    const up = within(blocks[0] as HTMLElement).getAllByRole("button", { hidden: true })[0];
    const down = within(blocks[2] as HTMLElement).getAllByRole("button", { hidden: true })[1];
    expect(up.textContent).toContain("Move up");
    expect(down.textContent).toContain("Move down");
    expect(up.style.visibility).toBe("hidden");
    expect(down.style.visibility).toBe("hidden");
    expect((up as HTMLButtonElement).disabled).toBe(false);
    expect((down as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByRole("button", { name: "Move up section 1" })).toBeNull();
    expect(screen.getByRole("button", { name: "Move up section 2" }).style.visibility).toBe("");
  });

  it("moves focus to the other Move button when the pressed one became hidden", async () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Move up section 2"));
    // Section 2 is now first: its Move up is hidden, so focus lands on Move down.
    await waitFor(() => expect(document.activeElement).toBe(button("Move down section 1")));
    fireEvent.click(button("Move down section 1"));
    fireEvent.click(button("Move down section 2"));
    // Now last: Move down hidden, focus lands on Move up.
    await waitFor(() => expect(document.activeElement).toBe(button("Move up section 3")));
  });

  it("removes a section, focuses the next Remove and announces it", async () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    expect(legends()).toEqual(["Section 1 · Saved query", "Section 2 · Text"]);
    await waitFor(() => expect(document.activeElement).toBe(button("Remove section 2")));
    expect(screen.getByRole("status").textContent).toBe("Removed section 2.");
  });

  it("focuses the previous Remove when the last section is removed, then Add saved query", async () => {
    setReport(detail({ sections: [{ type: "pqc" }, { type: "summary" }] }));
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    await waitFor(() => expect(document.activeElement).toBe(button("Remove section 1")));
    fireEvent.click(button("Remove section 1"));
    await waitFor(() => expect(document.activeElement).toBe(button("Add saved query")));
  });

  it("has no drag handles", () => {
    const { container } = mount("/reports/3/edit");
    expect(container.querySelector("[draggable]")).toBeNull();
  });
});

describe("ReportEditor: saved query section", () => {
  it("lists the saved queries by name with ids as values", () => {
    mount("/reports/3/edit");
    const select = screen.getByLabelText("Saved query") as HTMLSelectElement;
    const options = Array.from(select.options).map((o) => [o.value, o.textContent]);
    expect(options).toEqual([
      ["", "Choose a saved query"],
      ["4", "WEP and open"],
      ["9", "Strong signal"],
    ]);
    expect(select.value).toBe("4");
  });

  it("shows a deleted stored id as Saved query not found with its hint", () => {
    setReport(detail({ sections: [{ type: "query", saved_query_id: 77, heading: null }] }));
    mount("/reports/3/edit");
    const select = screen.getByLabelText("Saved query") as HTMLSelectElement;
    expect(select.options[select.selectedIndex].textContent).toBe("Saved query not found");
    expect(select.options[select.selectedIndex].getAttribute("title")).toBe("saved query id 77");
    expect(screen.getByText(/names a saved query that has been deleted/)).toBeTruthy();
  });

  it("disables the select with the reason and a Go to Query link when none are saved", () => {
    state.saved = { ...state.saved, data: [] };
    mount("/reports/3/edit");
    expect((screen.getByLabelText("Saved query") as HTMLSelectElement).disabled).toBe(true);
    expect(
      screen.getByText(/No saved queries yet. Save a query on the Query page first./),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Query" }).getAttribute("href")).toBe("/query");
  });

  it("disables the selects with a refusal when the saved list is refused", () => {
    state.saved = {
      data: undefined,
      isPending: false,
      isSuccess: false,
      isError: true,
      error: new ApiError(500, { error: "saved list failed", tier: 2 }, ""),
      refetch: vi.fn(),
    };
    mount("/reports/3/edit");
    expect(screen.getByText("saved list failed")).toBeTruthy();
    expect((screen.getByLabelText("Saved query") as HTMLSelectElement).disabled).toBe(true);
    expect(screen.getByLabelText("Text")).toBeTruthy();
  });
});

describe("ReportEditor: text counter", () => {
  beforeEach(() => {
    state.limits = { data: { ...LIMITS, max_text_chars: 5 }, isPending: false, error: null };
    setReport(detail({ sections: [{ type: "text", text: "" }] }));
  });

  it("counts code points, not UTF-16 units", () => {
    mount("/reports/3/edit");
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "😀😀" } });
    expect(screen.getByText("2 of 5 characters")).toBeTruthy();
  });

  it("turns danger and marks the textarea invalid over the cap, with no maxlength", () => {
    mount("/reports/3/edit");
    const area = screen.getByLabelText("Text");
    fireEvent.change(area, { target: { value: "abcde" } });
    expect(area.getAttribute("aria-invalid")).toBeNull();
    fireEvent.change(area, { target: { value: "abcdef" } });
    const counter = screen.getByText("6 of 5 characters");
    expect(counter.className).toContain("report-section-editor__counter--over");
    expect(area.getAttribute("aria-invalid")).toBe("true");
    expect(area.hasAttribute("maxlength")).toBe(false);
    expect((area as HTMLTextAreaElement).value).toBe("abcdef");
    expect(area.getAttribute("aria-describedby")).toBe(counter.id);
  });
});

describe("ReportEditor: section limit", () => {
  it("disables every Add button at the limit with the visible reason", () => {
    state.limits = { data: { ...LIMITS, max_sections: 2 }, isPending: false, error: null };
    setReport(detail({ sections: [{ type: "pqc" }, { type: "summary" }] }));
    mount("/reports/3/edit");
    const reason = screen.getByText("A report holds at most 2 sections.");
    for (const name of ["Add saved query", "Add PQC posture", "Add session summary", "Add cross-session comparison", "Add text"]) {
      const b = button(name) as HTMLButtonElement;
      expect(b.disabled).toBe(true);
      expect(b.getAttribute("aria-describedby")).toBe(reason.id);
    }
  });

  it("leaves Add enabled under the limit", () => {
    mount("/reports/3/edit");
    expect((button("Add text") as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText(/A report holds at most/)).toBeNull();
  });
});

describe("ReportEditor: edited state", () => {
  it("is secondary at rest, primary with the notice when edited, secondary on revert", () => {
    mount("/reports/3/edit");
    expect(button("Save report").className).toContain("btn--secondary");
    expect(screen.queryByTestId("report-edited")).toBeNull();
    expect(document.querySelectorAll(".btn--primary").length).toBe(0);
    const name = screen.getByLabelText("Report name");
    fireEvent.change(name, { target: { value: "Route audit 2" } });
    expect(button("Save report").className).toContain("btn--primary");
    expect(document.querySelectorAll(".btn--primary").length).toBe(1);
    expect(screen.getByTestId("report-edited").textContent).toBe(
      "Edited since the last save. Save the report to keep these changes and to run it with them.",
    );
    fireEvent.change(name, { target: { value: "Route audit" } });
    expect(button("Save report").className).toContain("btn--secondary");
    expect(screen.queryByTestId("report-edited")).toBeNull();
  });
});

const refusal = (operand: string, error = "the server refused", extra: object = {}) =>
  new ApiError(422, { error, tier: 1, operand, ...extra }, "");

function defOf(call: { definition: string }): ReportDefinition {
  return JSON.parse(call.definition) as ReportDefinition;
}

describe("ReportEditor: save in create mode", () => {
  it("POSTs the draft, replaces the route, focuses Save and announces", async () => {
    state.create.mockResolvedValue({ id: 7, name: "Fresh" });
    setReport(detail({ sections: [{ type: "pqc" }] }, { id: 7, name: "Fresh" }));
    mount("/reports/new");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "Fresh" } });
    fireEvent.click(button("Add PQC posture"));
    fireEvent.click(button("Add saved query"));
    fireEvent.change(screen.getByLabelText("Saved query"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Heading"), { target: { value: "Hot ones" } });
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/reports/7/edit"));
    expect(state.create).toHaveBeenCalledTimes(1);
    const sent = state.create.mock.calls[0][0] as { name: string; definition: string };
    expect(sent.name).toBe("Fresh");
    expect(JSON.parse(sent.definition)).toEqual({
      v: 1,
      default_scope: { kind: "sessions", sessions: ["k-b"] },
      sections: [
        { type: "pqc" },
        { type: "query", saved_query_id: 9, heading: "Hot ones" },
      ],
    });
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe('Saved "Fresh".'),
    );
    await waitFor(() => expect(document.activeElement).toBe(button("Save report")));
    expect(button("Save report").className).toContain("btn--secondary");
  });

  it("sends an empty heading as null", async () => {
    state.create.mockResolvedValue({ id: 7, name: "N" });
    mount("/reports/new");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "N" } });
    fireEvent.click(button("Add saved query"));
    fireEvent.change(screen.getByLabelText("Saved query"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Heading"), { target: { value: "x" } });
    fireEvent.change(screen.getByLabelText("Heading"), { target: { value: "" } });
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.create).toHaveBeenCalled());
    expect(defOf(state.create.mock.calls[0][0]).sections).toEqual([
      { type: "query", saved_query_id: 4, heading: null },
    ]);
  });

  it("sends over-cap text in full: refusal, never truncation", async () => {
    state.limits = { data: { ...LIMITS, max_text_chars: 5 }, isPending: false, error: null };
    state.create.mockRejectedValue(refusal("sections[0].text", "text is too long"));
    mount("/reports/new");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "N" } });
    fireEvent.click(button("Add text"));
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "abcdefghij" } });
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.create).toHaveBeenCalled());
    expect(defOf(state.create.mock.calls[0][0]).sections).toEqual([
      { type: "text", text: "abcdefghij" },
    ]);
    expect((screen.getByLabelText("Text") as HTMLTextAreaElement).value).toBe("abcdefghij");
  });
});

describe("ReportEditor: arriving from a create", () => {
  it("shows the saved status and focuses Save when mounted fresh with the router state", async () => {
    render(
      <MemoryRouter initialEntries={[{ pathname: "/reports/3/edit", state: { savedName: "Fresh" } }]}>
        <Routes>
          <Route path="/reports/:id/edit" element={<ReportEditor mode="edit" />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByRole("status").textContent).toBe('Saved "Fresh".');
    await waitFor(() => expect(document.activeElement).toBe(button("Save report")));
  });
});

describe("ReportEditor: save in edit mode", () => {
  it("renames first, then overwrites, and shows the status without navigating", async () => {
    const order: string[] = [];
    state.rename.mockImplementation(async () => void order.push("patch"));
    state.overwrite.mockImplementation(async () => void order.push("put"));
    mount("/reports/3/edit");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "Renamed" } });
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe('Saved "Renamed".'));
    expect(order).toEqual(["patch", "put"]);
    expect(state.rename).toHaveBeenCalledWith({ id: 3, name: "Renamed" });
    expect(state.overwrite.mock.calls[0][0].id).toBe(3);
    expect(screen.getByTestId("loc").textContent).toBe("/reports/3/edit");
    expect(button("Save report").className).toContain("btn--secondary");
  });

  it("PATCHes only when only the name changed, PUTs only when only the definition changed", async () => {
    state.rename.mockResolvedValue(undefined);
    state.overwrite.mockResolvedValue(undefined);
    mount("/reports/3/edit");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "Only name" } });
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.rename).toHaveBeenCalledTimes(1));
    expect(state.overwrite).not.toHaveBeenCalled();
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.overwrite).toHaveBeenCalledTimes(1));
    expect(state.rename).toHaveBeenCalledTimes(1);
  });

  it("stops after a refused PATCH: no PUT, and a duplicate rename offers no Replace", async () => {
    state.rename.mockRejectedValue(
      refusal("name", "a report already has this name", { existing_id: 7, existing_name: "Other" }),
    );
    mount("/reports/3/edit");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "Other" } });
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await screen.findByText("a report already has this name");
    expect(state.overwrite).not.toHaveBeenCalled();
    expect(screen.queryByTestId("report-overwrite")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
  });

  it("keeps a stale saved query id on save", async () => {
    setReport(detail({ sections: [{ type: "query", saved_query_id: 77, heading: null }] }));
    state.overwrite.mockResolvedValue(undefined);
    mount("/reports/3/edit");
    fireEvent.click(button("Add PQC posture"));
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.overwrite).toHaveBeenCalled());
    expect(defOf(state.overwrite.mock.calls[0][0]).sections[0]).toEqual({
      type: "query",
      saved_query_id: 77,
      heading: null,
    });
  });
});

describe("ReportEditor: duplicate name on create", () => {
  const dup = () =>
    refusal("name", "a report already has this name", {
      existing_id: 7,
      existing_name: "Route audit",
    });

  async function offered() {
    state.create.mockRejectedValue(dup());
    mount("/reports/new");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "route audit" } });
    fireEvent.click(button("Save report"));
    await screen.findByTestId("report-overwrite");
  }

  it("shows the refusal under the name, the sentence, Replace and Keep", async () => {
    await offered();
    expect(screen.getByText("a report already has this name")).toBeTruthy();
    expect(
      screen.getByText(
        "A report already has this name. Replacing it swaps in these sections and this default scope; the previous report cannot be recovered.",
      ),
    ).toBeTruthy();
    expect(button('Replace "Route audit"').className).toContain("btn--danger");
    expect(button("Keep existing report")).toBeTruthy();
    expect(screen.getByLabelText("Report name").getAttribute("aria-invalid")).toBe("true");
  });

  it("Replace PUTs the server's existing id and moves to that report", async () => {
    await offered();
    setReport(detail({ sections: [] }, { id: 7, name: "Route audit" }));
    state.overwrite.mockResolvedValue({ id: 7, name: "Route audit" });
    fireEvent.click(button('Replace "Route audit"'));
    await waitFor(() => expect(screen.getByTestId("loc").textContent).toBe("/reports/7/edit"));
    expect(state.overwrite).toHaveBeenCalledTimes(1);
    expect(state.overwrite.mock.calls[0][0].id).toBe(7);
    expect(screen.getByRole("status").textContent).toBe('Saved "Route audit".');
  });

  it("Keep existing report removes the offer and focuses the name input", async () => {
    await offered();
    fireEvent.click(button("Keep existing report"));
    expect(screen.queryByTestId("report-overwrite")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Report name")));
    expect(state.overwrite).not.toHaveBeenCalled();
  });

  it("Escape keeps the existing report too", async () => {
    await offered();
    fireEvent.keyDown(button("Keep existing report"), { key: "Escape" });
    expect(screen.queryByTestId("report-overwrite")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("Report name")));
  });

  it("renders no Replace when the refusal carries no existing id", async () => {
    state.create.mockRejectedValue(refusal("name", "a report already has this name"));
    mount("/reports/new");
    fireEvent.change(screen.getByLabelText("Report name"), { target: { value: "x" } });
    fireEvent.click(button("Save report"));
    await screen.findByText("a report already has this name");
    expect(screen.queryByTestId("report-overwrite")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
  });
});

describe("ReportEditor: refusal marking", () => {
  it("marks the named block and its control, and clears the mark on the next edit", async () => {
    state.overwrite.mockRejectedValue(refusal("sections[2].text", "text is too long"));
    mount("/reports/3/edit");
    fireEvent.click(button("Add PQC posture"));
    fireEvent.click(button("Save report"));
    await screen.findByText("text is too long");
    expect(screen.getByText("Refused")).toBeTruthy();
    const blocks = document.querySelectorAll("fieldset.report-section-editor");
    expect(blocks[2].className).toContain("report-section-editor--refused");
    expect(blocks[0].className).not.toContain("refused");
    const area = screen.getByLabelText("Text");
    expect(area.getAttribute("aria-invalid")).toBe("true");
    expect(area.getAttribute("aria-describedby")).toContain(
      screen.getByTestId("error-panel").id,
    );
    fireEvent.change(area, { target: { value: "Notes!" } });
    expect(screen.queryByText("Refused")).toBeNull();
    expect(screen.queryByText("text is too long")).toBeNull();
  });

  it("marks the saved query select and the heading input by suffix", async () => {
    state.overwrite.mockRejectedValue(refusal("sections[0].saved_query_id", "no such saved query"));
    mount("/reports/3/edit");
    fireEvent.click(button("Add PQC posture"));
    fireEvent.click(button("Save report"));
    await screen.findByText("no such saved query");
    expect(screen.getByLabelText("Saved query").getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByLabelText("Heading").getAttribute("aria-invalid")).toBeNull();
  });

  it("marks the name input for operand name", async () => {
    state.overwrite.mockRejectedValue(refusal("name", "the name is empty"));
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await screen.findByText("the name is empty");
    expect(screen.getByLabelText("Report name").getAttribute("aria-invalid")).toBe("true");
  });

  it("marks the scope picker for operand default_scope", async () => {
    state.overwrite.mockRejectedValue(refusal("default_scope.from", "dates are out of order"));
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await screen.findByText("dates are out of order");
    expect(screen.getByRole("group", { name: "Default scope" }).className).toContain(
      "scope-picker--invalid",
    );
  });

  it("ignores an operand that names no block in the draft", async () => {
    state.overwrite.mockRejectedValue(refusal("sections[9].text", "elsewhere"));
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await screen.findByText("elsewhere");
    expect(screen.queryByText("Refused")).toBeNull();
  });

  it("renders a hostile operand as text and builds no selector from it", async () => {
    state.overwrite.mockRejectedValue(refusal('sections[0]"><img src=x>', "bad <b>operand</b>"));
    const { container } = mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await screen.findByText("bad <b>operand</b>");
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
  });
});

describe("ReportEditor: command bar", () => {
  it("renders Run report as a link to the report while unedited", () => {
    mount("/reports/3/edit");
    expect(screen.getByRole("link", { name: "Run report" }).getAttribute("href")).toBe("/reports/3");
  });

  it("renders Run report as a disabled button described by the notice while edited", () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    expect(screen.queryByRole("link", { name: "Run report" })).toBeNull();
    const run = button("Run report") as HTMLButtonElement;
    expect(run.disabled).toBe(true);
    expect(run.getAttribute("aria-describedby")).toBe(screen.getByTestId("report-edited").id);
  });

  it("has no Run report in create mode", () => {
    mount("/reports/new");
    expect(screen.queryByText("Run report")).toBeNull();
  });

  it("closes without a prompt when nothing is edited", () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Close editor"));
    expect(screen.getByTestId("loc").textContent).toBe("/reports/3");
  });

  it("closes to the list from create mode", () => {
    mount("/reports/new");
    fireEvent.click(button("Close editor"));
    expect(screen.getByTestId("loc").textContent).toBe("/reports");
  });

  it("confirms a discard when edited, focusing Keep editing", async () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Close editor"));
    expect(
      screen.getByText("Discard the changes made since the last save? This cannot be undone."),
    ).toBeTruthy();
    expect(button("Discard changes").className).toContain("btn--danger");
    await waitFor(() => expect(document.activeElement).toBe(button("Keep editing")));
    expect(screen.getByTestId("loc").textContent).toBe("/reports/3/edit");
  });

  it("Escape and Keep editing keep the draft", () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Close editor"));
    fireEvent.keyDown(button("Keep editing"), { key: "Escape" });
    expect(screen.queryByTestId("report-discard")).toBeNull();
    expect(legends()).toHaveLength(2);
    fireEvent.click(button("Close editor"));
    fireEvent.click(button("Keep editing"));
    expect(screen.queryByTestId("report-discard")).toBeNull();
  });

  it("Discard changes leaves for the report", () => {
    mount("/reports/3/edit");
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Close editor"));
    fireEvent.click(button("Discard changes"));
    expect(screen.getByTestId("loc").textContent).toBe("/reports/3");
  });
});

void act;

describe("ReportEditor: cross-session comparison section (CMP-09)", () => {
  const withCompare = (radius: unknown) =>
    detail({ sections: [{ type: "compare", radius_m: radius as number }] });

  it.each([200, 175])("round-trips radius_m %s byte-identically with no lossy notice", async (r) => {
    const stored = detail({
      sections: [{ type: "compare", radius_m: r }, { type: "text", text: "x" }],
    });
    const expected = withCompare(r).definition;
    setReport(stored);
    state.overwrite.mockResolvedValue({ id: 3, name: "Route audit" });
    mount("/reports/3/edit");
    expect(screen.queryByTestId("report-lossy")).toBeNull();
    fireEvent.click(button("Remove section 2"));
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.overwrite).toHaveBeenCalled());
    const sent = state.overwrite.mock.calls[0][0] as { definition: string };
    expect(sent.definition).toBe(expected);
  });

  it("shows an off-stop radius as the checked custom stop", () => {
    setReport(withCompare(175));
    mount("/reports/3/edit");
    expect((screen.getByLabelText("175 m (custom)") as HTMLInputElement).checked).toBe(true);
  });

  it.each([["a string", "200"], ["missing", undefined], ["out of range", 400], ["a fraction", 150.5]])(
    "treats a stored radius that is %s as lossy",
    (_n, r) => {
      setReport(withCompare(r));
      mount("/reports/3/edit");
      expect(screen.getByTestId("report-lossy")).toBeTruthy();
    },
  );

  it("adds the section after Add session summary with the default checked and focus on it", async () => {
    setReport(detail({ sections: [] }));
    mount("/reports/3/edit");
    const names = Array.from(
      screen.getByRole("group", { name: "Add a section" }).querySelectorAll("button"),
    ).map((b) => b.textContent);
    expect(names).toEqual([
      "Add saved query",
      "Add PQC posture",
      "Add session summary",
      "Add cross-session comparison",
      "Add text",
    ]);
    fireEvent.click(button("Add cross-session comparison"));
    expect(screen.getByText("Section 1 \u00b7 Cross-session comparison")).toBeTruthy();
    expect(screen.getByText(/It needs 2 to 8 drives\./)).toBeTruthy();
    expect(screen.getByText("(default)")).toBeTruthy();
    expect(screen.getByText("Saved with the report. Every run uses this radius.")).toBeTruthy();
    const def = screen.getByLabelText("150 m, default") as HTMLInputElement;
    expect(def.checked).toBe(true);
    await waitFor(() => expect(document.activeElement).toBe(def));
    expect(screen.queryByRole("button", { name: /Reset/ })).toBeNull();
  });

  it("choosing 200 saves radius_m 200 and the note names the default", async () => {
    setReport(detail({ sections: [] }));
    state.overwrite.mockResolvedValue({ id: 3, name: "Route audit" });
    mount("/reports/3/edit");
    fireEvent.click(button("Add cross-session comparison"));
    fireEvent.click(screen.getByLabelText("200 m"));
    expect(screen.getByText("(default 150 m)")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("150 m, default"));
    expect(screen.getByText("(default)")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("200 m"));
    fireEvent.click(button("Save report"));
    await waitFor(() => expect(state.overwrite).toHaveBeenCalled());
    expect(defOf(state.overwrite.mock.calls[0][0]).sections).toEqual([
      { type: "compare", radius_m: 200 },
    ]);
  });

  it("marks the fieldset and links the refusal for operand sections[0].radius_m", async () => {
    state.overwrite.mockRejectedValue(refusal("sections[0].radius_m", "radius must be 50 to 300"));
    setReport(withCompare(200));
    mount("/reports/3/edit");
    fireEvent.click(screen.getByLabelText("250 m"));
    fireEvent.click(button("Save report"));
    const sentence = await screen.findByText("radius must be 50 to 300");
    const group = screen.getByRole("group", { name: "Coverage radius" });
    expect(group.getAttribute("aria-invalid")).toBe("true");
    expect(group.getAttribute("aria-describedby")).toBe(sentence.closest("[id]")?.id);
  });

  it("disables the new button at the limit", () => {
    state.limits = { data: { ...LIMITS, max_sections: 1 }, isPending: false, error: null };
    setReport(withCompare(150));
    mount("/reports/3/edit");
    expect((button("Add cross-session comparison") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("ReportEditor link buttons (D-750)", () => {
  it("draw bare at rest and underline on hover and focus", () => {
    expect(editorCss).toContain(".report-editor__commands a.btn {\n  text-decoration: none;");
    expect(editorCss).toContain(".report-editor__commands a.btn:hover");
    expect(editorCss).toContain(".report-editor__commands a.btn:focus-visible");
  });
});

describe("ReportEditor back link follows D-759 (D-750 rule)", () => {
  // jsdom has no hover or focus-visible, so the live states are measured on the built bundle.
  it("is bare at rest and underlines on hover and focus-visible", () => {
    const rest = editorCss.match(/\.report-editor__back\s*\{([^}]*)\}/)!;
    expect(rest[1]).toMatch(/text-decoration:\s*none/);
    const live = editorCss.match(
      /(\.report-editor__back:hover,\s*\.report-editor__back:focus-visible)\s*\{([^}]*)\}/,
    );
    expect(live).not.toBeNull();
    expect(live![2]).toMatch(/text-decoration:\s*underline/);
  });
});
