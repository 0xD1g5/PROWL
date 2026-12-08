/**
 * `ReportRun` -- the run view (D-277, D-279, D-280, D-283, D-287, D-288; 10.2-UI-SPEC § 3).
 * The query hooks are mocked; every expected string is a literal.
 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client.ts";
import type {
  ReportAsOf,
  ReportDetail,
  ReportRun as RunModel,
  ReportScopeOut,
  ReportSide,
  SessionCard,
} from "../api/types.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import { postureRef } from "../test/fixtures.ts";
import { underTz } from "../test/tz.ts";

const state = vi.hoisted(() => ({
  report: {} as Record<string, unknown>,
  reportCalls: [] as { id: number; enabled: boolean | undefined }[],
  run: {} as Record<string, unknown>,
  runCalls: [] as { id: number; params: string; enabled: boolean | undefined }[],
  sessions: {} as Record<string, unknown>,
  exportReport: vi.fn(),
}));

vi.mock("../api/queries.ts", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api/queries.ts")>();
  return {
    reportRunParams: real.reportRunParams,
    useReport: (id: number, enabled?: boolean) => {
      state.reportCalls.push({ id, enabled });
      return state.report;
    },
    useReportRun: (id: number, params: string, enabled?: boolean) => {
      state.runCalls.push({ id, params, enabled });
      return state.run;
    },
    useSessions: () => state.sessions,
    exportReport: (...args: unknown[]) => state.exportReport(...args),
  };
});

import { ReportRun } from "./ReportRun.tsx";
import runCss from "./ReportRun.css?raw";

const session = (key: string, name: string, localStart: string): SessionCard =>
  ({ session_key: key, name, local_start: localStart, ingested_utc: null }) as SessionCard;

const SESSIONS = [
  session("k-a", "Drive A", "2026-01-01T10:00:00"),
  session("k-b", "Drive B", "2026-03-01T10:00:00"),
];

const DEFAULT_SCOPE = { kind: "sessions", sessions: ["k-a"] };

function detail(over: Partial<ReportDetail> = {}): ReportDetail {
  return {
    id: 3,
    name: "Route audit",
    definition: JSON.stringify({ v: 1, default_scope: DEFAULT_SCOPE, sections: [] }),
    created_utc: "2026-10-01T00:00:00Z",
    updated_utc: "2026-10-02T00:00:00Z",
    valid: true,
    refusal: null,
    ...over,
  };
}

const scopeOut = (names: string[], over: Partial<ReportScopeOut> = {}): ReportScopeOut => ({
  kind: "sessions",
  from: null,
  to: null,
  sessions: names.map((name) => ({ session_key: `k-${name}`, name, local_start: "2026-01-01T10:00:00" })),
  undatable: [],
  ...over,
});

function runModel(over: Partial<RunModel> = {}): RunModel {
  return {
    report: { id: 3, name: "Route audit", updated_utc: "2026-10-02T00:00:00Z", section_count: 2 },
    generated_utc: "2026-10-03T09:20:00Z",
    scope: scopeOut(["Drive A"]),
    compare_to: null,
    sections: [
      {
        index: 1,
        type: "text",
        heading: null,
        text: "First note",
        saved_query_id: null,
        radius_m: null,
        saved_query: null,
        a: null,
        b: null,
        deltas: null,
        delta_note: null,
        parse_note: null,
      },
      {
        index: 2,
        type: "text",
        heading: null,
        text: "Second note",
        saved_query_id: null,
        radius_m: null,
        saved_query: null,
        a: null,
        b: null,
        deltas: null,
        delta_note: null,
        parse_note: null,
      },
    ],
    ...over,
  };
}

function setReport(data: unknown, over: Record<string, unknown> = {}) {
  state.report = { data, error: null, isPending: data === undefined, refetch: vi.fn(), ...over };
}

function setRun(data: unknown, over: Record<string, unknown> = {}) {
  state.run = {
    data,
    error: null,
    isPending: data === undefined,
    isSuccess: data !== undefined,
    isFetching: false,
    refetch: vi.fn(),
    ...over,
  };
}

function Where() {
  const loc = useLocation();
  const navigate = useNavigate();
  return (
    <div>
      <p data-testid="loc">{loc.pathname + loc.search}</p>
      <button type="button" onClick={() => void navigate(-1)}>
        history-back
      </button>
    </div>
  );
}

function mount(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/reports/:id" element={<ReportRun />} />
        <Route path="/reports/:id/edit" element={<p>editor page</p>} />
        <Route path="/reports" element={<p>report list</p>} />
      </Routes>
      <Where />
    </MemoryRouter>,
  );
}

const refusal = (status: number, operand: string, error = "the server says no") =>
  new ApiError(status, { error, tier: 1, operand }, "");

const enc = (o: unknown) => encodeURIComponent(JSON.stringify(o));
const loc = () => screen.getByTestId("loc").textContent;
const runButton = () => screen.getByRole("button", { name: "Run report" });
const exportButton = () => screen.getByRole("button", { name: /^(Export HTML|Exporting…)$/ });

beforeEach(() => {
  state.reportCalls = [];
  state.runCalls = [];
  state.exportReport = vi.fn();
  state.sessions = { data: SESSIONS, isPending: false };
  setReport(detail());
  setRun(runModel());
});
afterEach(() => vi.restoreAllMocks());

describe("ReportRun: early states", () => {
  it("renders the invalid-address state and requests nothing for a non-numeric id", () => {
    mount("/reports/abc");
    expect(screen.getByText("This address names no report")).toBeTruthy();
    expect(state.reportCalls.every((c) => c.enabled === false)).toBe(true);
    expect(state.runCalls.every((c) => c.enabled === false)).toBe(true);
  });

  it("shows the Loading report skeleton while the report is pending", () => {
    setReport(undefined);
    mount("/reports/3");
    expect(screen.getByLabelText("Loading report")).toBeTruthy();
  });

  it("renders the not-found state on a 404", () => {
    setReport(undefined, { error: refusal(404, "id") });
    mount("/reports/3");
    expect(screen.getByTestId("report-not-found")).toBeTruthy();
  });

  it("shows the Running report skeleton while the first run is pending", () => {
    setRun(undefined);
    mount("/reports/3");
    expect(screen.getByLabelText("Running report")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run report" })).toBeTruthy();
  });
});

describe("ReportRun: sessions not loaded (WR-07)", () => {
  it.each([
    ["pending", { data: undefined, isPending: true, isError: false }],
    ["refused", { data: undefined, isPending: false, isError: true, error: new Error("x") }],
  ])("never calls a chosen key 'Session not found' while the list is %s", (_arm, sessions) => {
    state.sessions = sessions;
    mount("/reports/3");
    expect(screen.queryByText(/Session not found/)).toBeNull();
    expect(screen.queryByText(/no longer in the database/)).toBeNull();
    const trigger = document.querySelector("button.scope-picker__button") as HTMLButtonElement;
    expect(trigger.textContent).toBe("k-a");
    expect(trigger.getAttribute("aria-describedby")).toBeNull();
  });
});

describe("ReportRun: the sub-line before a run settles (WR-08)", () => {
  const three = JSON.stringify({
    v: 1,
    default_scope: DEFAULT_SCOPE,
    sections: [{ type: "pqc" }, { type: "summary" }, { type: "pqc" }],
  });
  const subline = () => screen.getByText(/Updated /).textContent ?? "";

  it("counts the stored definition's sections while the run is pending", () => {
    setReport(detail({ definition: three }));
    setRun(undefined);
    mount("/reports/3");
    expect(subline()).toMatch(/^3 sections · Updated /);
  });

  it("counts the stored definition's sections when the run is refused", () => {
    setReport(detail({ definition: three }));
    setRun(undefined, {
      isPending: false,
      error: refusal(409, "report", "the database changed while the report ran; run it again"),
    });
    mount("/reports/3");
    expect(subline()).toMatch(/^3 sections · Updated /);
  });

  it("omits the count, never 0, when the stored definition cannot be read", () => {
    setReport(detail({ definition: "not json" }));
    setRun(undefined);
    mount("/reports/3");
    expect(subline()).toMatch(/^Updated /);
    expect(subline()).not.toContain("0 sections");
  });
});

describe("ReportRun: the URL is the run", () => {
  it("runs once with no scope parameter and seeds the draft from the stored default", () => {
    mount("/reports/3");
    expect(new Set(state.runCalls.map((c) => c.params))).toEqual(new Set([""]));
    expect(screen.getByRole("button", { name: "Drive A · Thu 1 Jan 2026, 10:00 AM" })).toBeTruthy();
    expect(screen.queryByTestId("report-run-edited")).toBeNull();
  });

  it("sends the URL's scope untouched and decodes it into the draft", () => {
    const scope = { kind: "sessions", sessions: ["k-b"] };
    mount(`/reports/3?scope=${enc(scope)}`);
    expect(state.runCalls.at(-1)?.params).toBe(`?scope=${enc(scope)}`);
    expect(screen.getByRole("group", { name: "Scope" }).textContent).toContain("Drive B");
  });

  it("passes a malformed scope to the server verbatim and renders its refusal", () => {
    const raw = '{"kind":"sessions","sessions":[1]';
    setRun(undefined, { error: refusal(422, "scope.sessions[0]", "scope is not valid JSON") });
    mount(`/reports/3?scope=${encodeURIComponent(raw)}`);
    expect(state.runCalls.at(-1)?.params).toBe(`?scope=${encodeURIComponent(raw)}`);
    expect(screen.getByText("scope is not valid JSON")).toBeTruthy();
    // The draft falls back to the stored default; the raw text was not re-encoded.
    expect(screen.getByRole("group", { name: "Scope" }).textContent).toContain("Drive A");
  });

  it("requests nothing on a draft change and turns Run report primary", () => {
    mount("/reports/3");
    const before = new Set(state.runCalls.map((c) => c.params)).size;
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    expect(runButton().className).toContain("btn--primary");
    expect(screen.getByTestId("report-run-edited").textContent).toContain("Scope edited.");
    expect(new Set(state.runCalls.map((c) => c.params)).size).toBe(before);
    expect(loc()).toBe("/reports/3");
  });

  it("Run report pushes the scope into the URL and keeps focus on the button", async () => {
    mount("/reports/3");
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    const from = screen.getByLabelText("From");
    const to = screen.getByLabelText("To");
    fireEvent.change(from, { target: { value: "2026-01-01" } });
    fireEvent.change(to, { target: { value: "2026-02-01" } });
    runButton().focus();
    fireEvent.submit(runButton().closest("form") as HTMLFormElement);
    expect(loc()).toBe(`/reports/3?scope=${enc({ kind: "dates", from: "2026-01-01", to: "2026-02-01" })}`);
    expect(state.runCalls.at(-1)?.params).toBe(
      `?scope=${enc({ kind: "dates", from: "2026-01-01", to: "2026-02-01" })}`,
    );
    await waitFor(() => expect(document.activeElement).toBe(runButton()));
  });

  it("re-runs the same URL in place when the draft is unedited", () => {
    const refetch = vi.fn();
    setRun(runModel(), { refetch });
    mount(`/reports/3?scope=${enc(DEFAULT_SCOPE)}`);
    fireEvent.submit(runButton().closest("form") as HTMLFormElement);
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(loc()).toBe(`/reports/3?scope=${enc(DEFAULT_SCOPE)}`);
  });

  it("Back rebuilds the draft and the run from the previous URL", async () => {
    const first = { kind: "sessions", sessions: ["k-a"] };
    mount(`/reports/3?scope=${enc(first)}`);
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-01-01" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-02-01" } });
    fireEvent.submit(runButton().closest("form") as HTMLFormElement);
    expect(loc()).toContain("dates");
    fireEvent.click(screen.getByRole("button", { name: "history-back" }));
    await waitFor(() => expect(loc()).toBe(`/reports/3?scope=${enc(first)}`));
    expect(state.runCalls.at(-1)?.params).toBe(`?scope=${enc(first)}`);
    expect(screen.getByRole("group", { name: "Scope" }).textContent).toContain("Drive A");
    expect(runButton().className).not.toContain("btn--primary");
  });

  it("announces the settled run in a status node", () => {
    mount("/reports/3");
    expect(screen.getByTestId("report-run-status").textContent).toBe("Report computed: 2 sections.");
  });
});

describe("ReportRun: compare", () => {
  it("checking Compare reveals Scope B, relabels Scope A and focuses the B kind switch", async () => {
    mount("/reports/3");
    expect(screen.queryByRole("group", { name: "Scope B" })).toBeNull();
    fireEvent.click(screen.getByLabelText("Compare with a second scope"));
    expect(screen.getByRole("group", { name: "Scope A" })).toBeTruthy();
    const b = screen.getByRole("group", { name: "Scope B" });
    expect(b).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(b.querySelector(".scope-picker__kind")));
    expect(runButton().className).toContain("btn--primary");
  });

  it("unchecking removes compare_to from the draft and the pushed URL", () => {
    const scope = { kind: "sessions", sessions: ["k-a"] };
    const other = { kind: "sessions", sessions: ["k-b"] };
    mount(`/reports/3?scope=${enc(scope)}&compare_to=${enc(other)}`);
    expect(screen.getByRole("group", { name: "Scope B" }).textContent).toContain("Drive B");
    fireEvent.click(screen.getByLabelText("Compare with a second scope"));
    expect(screen.queryByRole("group", { name: "Scope B" })).toBeNull();
    fireEvent.submit(runButton().closest("form") as HTMLFormElement);
    expect(loc()).toBe(`/reports/3?scope=${enc(scope)}`);
  });

  it("a compared Run pushes both scopes", () => {
    mount("/reports/3");
    fireEvent.click(screen.getByLabelText("Compare with a second scope"));
    fireEvent.submit(runButton().closest("form") as HTMLFormElement);
    expect(loc()).toBe(
      `/reports/3?scope=${enc(DEFAULT_SCOPE)}&compare_to=${enc({ kind: "sessions", sessions: [] })}`,
    );
  });
});

describe("ReportRun: the run header and sections", () => {
  it("states the scope, the compared scope, the disclosure and the computed time", () => {
    setRun(
      runModel({
        scope: scopeOut(["Drive A"], {
          undatable: [{ session_key: "k-x", name: "Old drive", local_start: null }],
        }),
        compare_to: scopeOut(["Drive B"]),
      }),
    );
    mount("/reports/3");
    expect(screen.getByText(/^Scope: Drive A/)).toBeTruthy();
    expect(screen.getByText(/^Compared with: Drive B/)).toBeTruthy();
    expect(screen.getByText(/1 session has no recorded start date/)).toBeTruthy();
    const computed = screen.getByText(/^Computed /);
    expect(computed.getAttribute("title")).toBe("2026-10-03T09:20:00Z");
  });

  it("shows the updated and computed instants in the browser's zone (CR-02)", () => {
    underTz("America/New_York", () => {
      mount("/reports/3");
      // 2026-10-02T00:00Z is 8:00 PM on 1 Oct in New York; 09:20Z is 5:20 AM.
      expect(screen.getByText(/Updated Thu 1 Oct 2026, 8:00 PM$/)).toBeTruthy();
      const computed = screen.getByText(/^Computed /);
      expect(computed.textContent).toBe("Computed Sat 3 Oct 2026, 5:20 AM");
      expect(computed.getAttribute("title")).toBe("2026-10-03T09:20:00Z");
    });
  });

  it("renders every section in the model's order", () => {
    mount("/reports/3");
    const sections = screen.getAllByTestId(/^report-section-\d+$/);
    expect(sections.map((s) => s.textContent)).toEqual([
      expect.stringContaining("First note"),
      expect.stringContaining("Second note"),
    ]);
  });

  it("states that no sessions match when every scope is empty", () => {
    setRun(runModel({ scope: scopeOut([]) }));
    mount("/reports/3");
    expect(screen.getByText("No sessions match this scope.")).toBeTruthy();
  });

  it("keeps the previous sections mounted, dimmed and busy during a re-run", () => {
    setRun(runModel(), { isFetching: true });
    mount("/reports/3");
    const result = screen.getByTestId("report-run-result");
    expect(result.getAttribute("aria-busy")).toBe("true");
    expect(result.className).toContain("report-run__result--stale");
    expect(screen.getByText("First note")).toBeTruthy();
  });
});

describe("ReportRun: accent budget", () => {
  it("has no primary button at rest, exactly one when edited, and Export HTML is never primary", () => {
    mount("/reports/3");
    expect(document.querySelectorAll(".btn--primary").length).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    const primary = document.querySelectorAll(".btn--primary");
    expect(primary.length).toBe(1);
    expect(primary[0].textContent).toBe("Run report");
    expect(exportButton().className).toContain("btn--secondary");
  });

  it("has no reveal control and always shows the redaction line", () => {
    mount("/reports/3");
    expect(screen.queryByText(/reveal/i)).toBeNull();
    expect(
      screen.getByText(/Probed SSIDs: redacted \(no section in this report includes probes\)\./),
    ).toBeTruthy();
  });
});

describe("ReportRun: Export HTML", () => {
  let click: ReturnType<typeof vi.spyOn>;
  let createUrl: ReturnType<typeof vi.fn>;
  let revoke: ReturnType<typeof vi.fn>;
  let anchors: HTMLAnchorElement[];

  beforeEach(() => {
    anchors = [];
    createUrl = vi.fn(() => "blob:report");
    revoke = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createUrl, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revoke, configurable: true });
    click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      anchors.push(this);
    });
  });

  it("exports the URL's scope even when the draft differs, under the server's filename", async () => {
    const scope = { kind: "sessions", sessions: ["k-b"] };
    state.exportReport.mockResolvedValue({ blob: new Blob(["x"]), filename: "route-audit-2026.html" });
    mount(`/reports/3?scope=${enc(scope)}&compare_to=${enc(DEFAULT_SCOPE)}`);
    fireEvent.click(screen.getAllByRole("button", { name: "Date range" })[0]);
    expect(runButton().className).toContain("btn--primary");
    fireEvent.click(exportButton());
    await waitFor(() => expect(state.exportReport).toHaveBeenCalled());
    expect(state.exportReport).toHaveBeenCalledWith(3, `?scope=${enc(scope)}&compare_to=${enc(DEFAULT_SCOPE)}`);
    await waitFor(() => expect(anchors.length).toBe(1));
    expect(anchors[0].download).toBe("route-audit-2026.html");
    expect(click).toHaveBeenCalledTimes(1);
    expect(document.querySelector('a[download]')).toBeNull();
    await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:report"));
    expect((await screen.findByTestId("export-status")).textContent).toBe(
      'Exported "Route audit" to route-audit-2026.html.',
    );
  });

  it("uses the server's filename and never builds one in the browser", async () => {
    state.exportReport.mockResolvedValue({ blob: new Blob(["x"]), filename: "server-chose-this.html" });
    mount("/reports/3");
    fireEvent.click(exportButton());
    await waitFor(() => expect(anchors.length).toBe(1));
    expect(anchors[0].download).toBe("server-chose-this.html");
    expect(anchors[0].download).not.toContain("Route");
  });

  it("falls back to report.html only when the header is absent", async () => {
    state.exportReport.mockResolvedValue({ blob: new Blob(["x"]), filename: null });
    mount("/reports/3");
    fireEvent.click(exportButton());
    await waitFor(() => expect(anchors.length).toBe(1));
    expect(anchors[0].download).toBe("report.html");
  });

  it("reads Exporting… and is disabled and busy while in flight", async () => {
    let resolve: (v: { blob: Blob; filename: string | null }) => void = () => {};
    state.exportReport.mockReturnValue(new Promise((r) => (resolve = r)));
    mount("/reports/3");
    fireEvent.click(exportButton());
    const busy = await screen.findByRole("button", { name: "Exporting…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");
    await act(async () => resolve({ blob: new Blob(["x"]), filename: "a.html" }));
    expect((await screen.findByRole("button", { name: "Export HTML" })).getAttribute("aria-busy")).toBe(
      "false",
    );
  });

  it("renders an export refusal verbatim and creates no anchor", async () => {
    state.exportReport.mockRejectedValue(refusal(422, "scope.from", "from is after to"));
    mount("/reports/3");
    fireEvent.click(exportButton());
    expect(await screen.findByText("from is after to")).toBeTruthy();
    expect(anchors.length).toBe(0);
    expect(createUrl).not.toHaveBeenCalled();
    expect(screen.queryByTestId("export-status")).toBeNull();
  });
});

describe("ReportRun: run refusal and error states", () => {
  it("marks Scope A on a scope refusal, with no retry and no sections", () => {
    setRun(undefined, { error: refusal(422, "scope.sessions[0]", "no such session") });
    mount("/reports/3");
    expect(screen.getByText("no such session")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /try again/i })).toBeNull();
    const a = screen.getByRole("group", { name: "Scope" });
    expect(a.className).toContain("scope-picker--invalid");
    expect(screen.queryByTestId("report-run-result")).toBeNull();
  });

  it("marks Scope B when the operand names compare_to", () => {
    const other = { kind: "sessions", sessions: ["k-b"] };
    setRun(undefined, { error: refusal(422, "compare_to.from", "bad date") });
    mount(`/reports/3?scope=${enc(DEFAULT_SCOPE)}&compare_to=${enc(other)}`);
    expect(screen.getByRole("group", { name: "Scope B" }).className).toContain("scope-picker--invalid");
    expect(screen.getByRole("group", { name: "Scope A" }).className).not.toContain("scope-picker--invalid");
  });

  it("offers Edit report when the stored definition is invalid", () => {
    setRun(undefined, { error: refusal(422, "default_scope.sessions[0]", "stored scope is invalid") });
    mount("/reports/3");
    expect(screen.getByText("stored scope is invalid")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /try again/i })).toBeNull();
    const links = screen.getAllByRole("link", { name: "Edit report" });
    expect(links.length).toBe(2);
    expect(screen.getByRole("group", { name: "Scope" }).className).not.toContain("scope-picker--invalid");
  });

  it("shows the 409 text with a Retry that refetches the run", () => {
    const refetch = vi.fn();
    setRun(undefined, { error: refusal(409, "database", "the database changed during the run"), refetch });
    mount("/reports/3");
    const panel = screen.getByTestId("report-run-changed");
    expect(panel.textContent).toContain("the database changed during the run");
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("offers Retry on a transport failure or 500", () => {
    const refetch = vi.fn();
    setRun(undefined, { error: new ApiError(500, null, "boom"), refetch });
    mount("/reports/3");
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });
});

describe("ReportRun: unique element ids in a posture section", () => {
  const asOf = (name: string, key: string): ReportAsOf => ({
    session_key: key,
    name,
    local_start: "2026-03-01T10:00:00",
  });
  const side = (entries: ReportAsOf[]): ReportSide => ({
    status: "ok",
    as_of: entries,
    outside_scope: false,
    refusal: null,
    query: null,
    posture: entries.map((a) => ({ as_of: a, posture: postureRef })),
    summary: null,
    cross_session: null,
  });
  const pqc = (a: ReportAsOf[], b: ReportAsOf[]): RunModel["sections"][number] => ({
    index: 1,
    type: "pqc",
    heading: null,
    text: null,
    saved_query_id: null,
    radius_m: null,
    saved_query: null,
    a: side(a),
    b: side(b),
    deltas: null,
    delta_note: null,
    parse_note: null,
  });

  function duplicateIds(): string[] {
    const seen = new Map<string, number>();
    document.querySelectorAll("[id]").forEach((el) => {
      seen.set(el.id, (seen.get(el.id) ?? 0) + 1);
    });
    return [...seen].filter(([, n]) => n > 1).map(([id]) => id);
  }

  it("a compared run, one session per side, repeats no id", () => {
    setRun(
      runModel({
        scope: scopeOut(["Drive A"]),
        compare_to: scopeOut(["Drive B"]),
        sections: [pqc([asOf("Drive A", "k1")], [asOf("Drive B", "k2")])],
      }),
    );
    mount("/reports/3");
    expect(document.querySelectorAll('[id^="report-section-1-"][id$="posture-buckets-title"]').length).toBe(2);
    expect(duplicateIds()).toEqual([]);
  });

  it("a compared run with several sessions per side repeats no id", () => {
    setRun(
      runModel({
        scope: scopeOut(["Drive A"]),
        compare_to: scopeOut(["Drive B"]),
        sections: [
          pqc(
            [asOf("Drive A", "k1"), asOf("Drive C", "k3")],
            [asOf("Drive B", "k2"), asOf("Drive D", "k4")],
          ),
        ],
      }),
    );
    mount("/reports/3");
    expect(document.querySelectorAll('[id$="posture-buckets-title"]').length).toBe(4);
    expect(duplicateIds()).toEqual([]);
  });

  it("each card group is labelled by a title that exists", () => {
    setRun(
      runModel({
        scope: scopeOut(["Drive A"]),
        compare_to: scopeOut(["Drive B"]),
        sections: [pqc([asOf("Drive A", "k1")], [asOf("Drive B", "k2")])],
      }),
    );
    mount("/reports/3");
    const groups = document.querySelectorAll(".posture-card[aria-labelledby]");
    expect(groups.length).toBeGreaterThan(0);
    groups.forEach((g) => {
      const target = document.getElementById(g.getAttribute("aria-labelledby") ?? "");
      expect(target).not.toBeNull();
      expect(g.contains(target)).toBe(true);
    });
  });
});

describe("ReportRun: deletion-naming refusal (D-406, D-416)", () => {
  const DELETED = { session_key: "k-gone", label: "Gone drive", deleted_utc: "2026-10-05T14:30:00Z" };
  const deletedError = (label = DELETED.label) =>
    new ApiError(
      422,
      { error: "scope names a deleted session", tier: 1, operand: "scope.sessions[0]", deleted: { ...DELETED, label } },
      "",
    );

  it("names the report, the session and the local date, with an Edit scope link", () => {
    setRun(undefined, { error: deletedError() });
    const { container } = mount("/reports/3");
    const refused = screen.getByTestId("report-run-refused");
    const date = utcIsoToLocalDisplay(DELETED.deleted_utc);
    expect(refused.textContent).toContain(`Report "Route audit" can't run. Its session "Gone drive" was deleted on ${date}.`);
    expect(container.querySelector(".capture-text")?.textContent).toBe("Gone drive");
    const link = screen.getByRole("link", { name: "Edit scope" });
    expect(link.getAttribute("href")).toBe("/reports/3/edit");
  });

  it("keeps a hostile label inside CaptureText only", () => {
    const rlo = String.fromCodePoint(0x202e);
    setRun(undefined, { error: deletedError(`a${rlo}b`) });
    const { container } = mount("/reports/3");
    const refused = screen.getByTestId("report-run-refused");
    expect(refused.textContent).not.toContain(rlo);
    expect(container.querySelector(".capture-text")).not.toBeNull();
  });

  it("renders the ordinary Refusal when there is no deleted field", () => {
    setRun(undefined, { error: refusal(422, "scope.sessions[0]", "no such session") });
    mount("/reports/3");
    expect(screen.getByText("no such session")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Edit scope" })).toBeNull();
  });

  it("titles the scope line with each scoped session key", () => {
    setRun(runModel());
    mount("/reports/3");
    const line = screen.getByTestId("report-run-result").querySelector(".report-run__scope");
    expect(line?.getAttribute("title")).toBe("session_key: k-Drive A");
  });
});

describe("ReportRun link buttons (D-750)", () => {
  it("draw bare at rest and underline on hover and focus", () => {
    expect(runCss).toContain(".report-run__toolbar a.btn");
    expect(runCss).toContain(".report-run__toolbar a.btn:hover");
    expect(runCss).toContain(".report-run__toolbar a.btn:focus-visible");
    expect(runCss).toContain(".report-run__refusal a.btn");
    expect(runCss).toContain(".report-run__refusal a.btn:hover");
    expect(runCss).toContain(".report-run__refusal a.btn:focus-visible");
  });
});
