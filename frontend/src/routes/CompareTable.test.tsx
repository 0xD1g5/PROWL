/**
 * `CompareTable` -- the comparison route (CMP-01, CMP-02) and the table arms of CMP-11.
 *
 * The query layer is NOT mocked: `fetch` is stubbed and a real `QueryClient` drives the real
 * `useCompareNetworks`, so "a click issues a new request" is a claim about a request.
 *
 * **Arm A (structural).** `useReactTable` is wrapped in a spy that records the options object
 * and delegates, so the real table renders underneath. The core row model is asserted present
 * before the three absence claims, and `data-bssid` is asserted found before anything is
 * asserted absent from a row.
 *
 * **Arm C (jsdom proxy, labelled as one).** jsdom does no layout, paint or style resolution.
 * The arm renders 200 distinct rows with row and cell count assertions FIRST, then reads the
 * clock. To stay robust under full-suite parallel load (the v1.0 proxy is not: see
 * `deferred-items.md`) it takes the MINIMUM of several warm renders, so a single scheduler
 * stall in another worker cannot fail it, and its budget carries a wide margin over the
 * measured figure (recorded beside the constant).
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { TableOptions } from "@tanstack/react-table";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApiRefusal, CompareRow, ComparePage, SessionCard } from "../api/types.ts";
import { recordingStorage } from "../test/recordingStorage.ts";
import tableCss from "./CompareTable.css?raw";
import networkTableCss from "./NetworkTable.css?raw";
import compareColumnsCss from "../table/compareColumns.css?raw";
import tableSource from "./CompareTable.tsx?raw";
import {
  cardHappy,
  compareDeletedRefusalBody,
  compareKeys,
  compareNotFoundBody,
  comparePageSample,
  hostileRlo,
  mapBssid,
} from "../test/fixtures.ts";

/* --------------------------------------------------------------- the spy */

const seen = vi.hoisted(() => ({ options: [] as unknown[] }));

vi.mock("@tanstack/react-table", async () => {
  const actual =
    await vi.importActual<typeof import("@tanstack/react-table")>("@tanstack/react-table");
  return {
    ...actual,
    useReactTable: (options: unknown) => {
      seen.options.push(options);
      return (actual.useReactTable as (o: unknown) => unknown)(options);
    },
  };
});

const { CompareTable } = await import("./CompareTable.tsx");

const [A, B, C] = compareKeys;
const EN_DASH = "–";
const MIDDLE_DOT = "·";
const RLO = String.fromCodePoint(0x202e);

afterEach(() => {
  vi.unstubAllGlobals();
  seen.options.length = 0;
});

/* ------------------------------------------------------------- the harness */

type Responder = (params: URLSearchParams, path: string) => { status: number; body: unknown } | Promise<{ status: number; body: unknown }>;

const PAGE_PATH = /^\/compare\/networks/;
const EXPORT_PATH = /^\/compare\/export/;
const SESSIONS_PATH = /^\/sessions$/;
const DETAIL_PATH = /^\/networks\//;

function respondWith({ status, body }: { status: number; body: unknown }) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

function cardFor(key: string, i: number, localStart: string | null): SessionCard {
  return {
    ...cardHappy,
    session_id: i + 1,
    session_key: key,
    local_start: localStart,
    start_utc: "2025-09-25T23:42:00Z",
  };
}

const CARDS: SessionCard[] = [
  cardFor(A, 0, "2025-09-25T17:42:00"),
  cardFor(B, 1, "2025-09-26T06:10:00"),
  cardFor(C, 2, "2025-09-30T15:05:00"),
];

function stubFetch(page: Responder, cards: SessionCard[] = CARDS) {
  const fetchMock = vi.fn(async (path: string) => {
    if (PAGE_PATH.test(path)) {
      const params = new URLSearchParams(path.split("?")[1] ?? "");
      return respondWith(await page(params, path));
    }
    if (SESSIONS_PATH.test(path)) return respondWith({ status: 200, body: cards });
    if (DETAIL_PATH.test(path)) {
      return respondWith({ status: 404, body: { error: "no detail in this test", tier: 2 } });
    }
    return respondWith({ status: 404, body: { error: "unexpected", tier: 2 } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** Every compare request's parameters, in call order. */
function pageRequests(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams[] {
  return fetchMock.mock.calls
    .map((call) => call[0] as string)
    .filter((path) => PAGE_PATH.test(path))
    .map((path) => new URLSearchParams(path.split("?")[1] ?? ""));
}

const ok = (body: ComparePage) => ({ status: 200, body });
const defaultPage: Responder = () => ok(comparePageSample());

function Probe() {
  const location = useLocation();
  return <span data-testid="url-search">{location.search}</span>;
}

const KEYS_URL = `k=${A}&k=${B}&k=${C}`;

function mount(url = `/app/compare?${KEYS_URL}`, client?: QueryClient) {
  const queryClient = client ?? new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter basename="/app" initialEntries={[url]}>
        <Routes>
          <Route path="/compare" element={<CompareTable />} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, queryClient };
}

async function mountLoaded(url?: string, page: Responder = defaultPage) {
  const fetchMock = stubFetch(page);
  const view = mount(url);
  await waitFor(() => expect(screen.getByTestId("compare-rows")).toBeTruthy());
  return { ...view, fetchMock };
}

const urlSearch = () => screen.getByTestId("url-search").textContent ?? "";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

function lastOptions(): TableOptions<CompareRow> {
  const options = seen.options.at(-1);
  expect(options, "useReactTable was never called, so every absence assertion would be vacuous").toBeDefined();
  return options as TableOptions<CompareRow>;
}

function rowFor(container: HTMLElement, bssid: string): HTMLElement {
  const row = container.querySelector<HTMLElement>(`tr[data-bssid="${bssid}"]`);
  if (row === null) throw new Error(`no row for ${bssid}`);
  return row;
}

/* ===================================================================== state */

describe("CompareTable state: URL, request, one write path", () => {
  it("issues one request with the scope, sort=status and dir=asc and nothing else", async () => {
    const { fetchMock } = await mountLoaded();
    const requests = pageRequests(fetchMock);
    expect(requests).toHaveLength(1);
    const p = requests[0]!;
    expect(JSON.parse(p.get("scope")!)).toEqual({ kind: "sessions", sessions: [A, B, C] });
    expect(p.get("sort")).toBe("status");
    expect(p.get("dir")).toBe("asc");
    for (const absent of ["randomized", "hide_self", "baseline", "k", "limit", "offset", "status", "bssid"]) {
      expect(p.has(absent), absent).toBe(false);
    }
  });

  it("renders the header, comparability block, headline, toolbar, readout, table and pager", async () => {
    await mountLoaded();
    expect(screen.getByRole("heading", { name: "Comparing 3 drives" })).toBeTruthy();
    expect(screen.getByText(/Baseline/)).toBeTruthy();
    expect(screen.getByTestId("compare-headline")).toBeTruthy();
    expect(screen.getByTestId("compare-toolbar")).toBeTruthy();
    expect(screen.getByTestId("compare-readout")).toBeTruthy();
    expect(screen.getByTestId("pager")).toBeTruthy();
    expect(document.querySelectorAll("tbody tr[data-bssid]").length).toBe(7);
  });

  it("sets the document title and focuses the heading on mount", async () => {
    await mountLoaded();
    expect(document.title).toBe(`Compare 3 drives ${MIDDLE_DOT} Table`);
    const h1 = screen.getByRole("heading", { name: "Comparing 3 drives" });
    await waitFor(() => expect(document.activeElement).toBe(h1));
  });

  it("randomized Include writes the URL and the request; Hide removes both", async () => {
    const { fetchMock } = await mountLoaded();
    fireEvent.click(screen.getByRole("button", { name: "Include" }));
    await waitFor(() => expect(urlSearch()).toContain("randomized=include"));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("randomized")).toBe("include"));
    fireEvent.click(screen.getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(urlSearch()).not.toContain("randomized"));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.has("randomized")).toBe(false));
  });

  it("Hide my own APs is sent to the server as hide_self=true and never filtered client-side", async () => {
    const { fetchMock } = await mountLoaded();
    const rowsBefore = document.querySelectorAll("tbody tr[data-bssid]").length;
    fireEvent.click(screen.getByLabelText("Hide my own APs"));
    await waitFor(() => expect(urlSearch()).toContain("hide_self=true"));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("hide_self")).toBe("true"));
    // The server answered the same rows: nothing was dropped by the client.
    await waitFor(() => expect(screen.getByTestId("compare-rows").getAttribute("aria-busy")).toBe("false"));
    expect(document.querySelectorAll("tbody tr[data-bssid]").length).toBe(rowsBefore);
  });

  it("reloading the same URL reproduces the same request", async () => {
    const url = `/app/compare?${KEYS_URL}&status=gone&randomized=only&sort=channel&dir=desc&page=2&size=25`;
    const first = await mountLoaded(url);
    const a = pageRequests(first.fetchMock)[0]!.toString();
    first.unmount();
    const second = await mountLoaded(url);
    expect(pageRequests(second.fetchMock)[0]!.toString()).toBe(a);
    expect(a).toContain("status=gone");
    expect(a).toContain("offset=25");
    expect(a).toContain("limit=25");
  });

  it("shows 'Show all statuses' inside the empty state for an empty status filter", async () => {
    const fetchMock = stubFetch((params) =>
      params.get("status") === "gone"
        ? ok(comparePageSample({ rows: [], total: 0 }))
        : ok(comparePageSample()),
    );
    mount(`/app/compare?${KEYS_URL}&status=gone`);
    const empty = await screen.findByTestId("compare-empty");
    expect(within(empty).getByText("No gone networks in this comparison")).toBeTruthy();
    fireEvent.click(within(empty).getByRole("button", { name: "Show all statuses" }));
    await waitFor(() => expect(urlSearch()).not.toContain("status="));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.has("status")).toBe(false));
  });
});

/* ================================================================= headline */

describe("CompareTable headline", () => {
  it("clicking gone writes status=gone, resets the page and sends status=gone", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&page=2`);
    fireEvent.click(screen.getByRole("button", { name: "Show only gone networks, 218" }));
    await waitFor(() => expect(urlSearch()).toContain("status=gone"));
    expect(urlSearch()).not.toContain("page=");
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("status")).toBe("gone"));
    expect(pageRequests(fetchMock).at(-1)!.has("offset")).toBe(false);
  });
});

/* ================================================================== readout */

describe("CompareTable readout", () => {
  it("Hide mode names the randomized count and never presents the total as the union", async () => {
    await mountLoaded();
    const text = screen.getByTestId("compare-readout").textContent;
    expect(text).toBe(`1${EN_DASH}7 of 7 networks. 1,521 randomized not shown, counted apart.`);
    // The union count (2,298) and the headline's 'of' figures are not the table total.
    expect(text).not.toContain("2,298");
  });

  it("Include and Only use their own clauses", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&randomized=include`);
    expect(screen.getByTestId("compare-readout").textContent).toBe(
      `1${EN_DASH}7 of 7 networks, randomized included.`,
    );
  });

  it("Only mode with a status names both", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&randomized=only&status=gone`);
    expect(screen.getByTestId("compare-readout").textContent).toBe(
      `1${EN_DASH}7 of 7 gone randomized networks.`,
    );
  });
});

/* ================================================================== refusal */

describe("CompareTable refusal", () => {
  const refusalBody = (body: ApiRefusal) => ({ status: 422, body });

  it("a 422 naming a deleted drive renders CompareRefusal's deleted arm", async () => {
    stubFetch(() => refusalBody(compareDeletedRefusalBody("Airport trip")));
    mount();
    expect(await screen.findByTestId("compare-deleted")).toBeTruthy();
    expect(screen.queryByTestId("compare-rows")).toBeNull();
  });

  it("a 404 renders 'Drive not found'", async () => {
    stubFetch(() => ({ status: 404, body: compareNotFoundBody(1) }));
    mount();
    expect(await screen.findByRole("heading", { name: "Drive not found" })).toBeTruthy();
  });

  it("a 500 renders ErrorPanel with Try again, and Try again requests again", async () => {
    const fetchMock = stubFetch(() => ({ status: 500, body: { error: "boom", tier: 2 } }));
    mount();
    const panel = await screen.findByTestId("error-panel");
    expect(panel.textContent).toContain("Couldn't load this comparison");
    fireEvent.click(within(panel).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(pageRequests(fetchMock).length).toBe(2));
  });

  it("a transport failure renders ErrorPanel with Try again", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) => {
        if (SESSIONS_PATH.test(path)) return respondWith({ status: 200, body: CARDS });
        throw new TypeError("Failed to fetch");
      }),
    );
    mount();
    const panel = await screen.findByTestId("error-panel");
    expect(within(panel).getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("a bare /compare link reaches the server and is refused; it never sits on the skeleton", async () => {
    const sentence = "A comparison needs at least two sessions.";
    const fetchMock = stubFetch(() => ({
      status: 422,
      body: { error: sentence, tier: 0, operand: "scope.sessions" },
    }));
    mount("/app/compare");
    await waitFor(() => expect(screen.getByText(sentence)).toBeTruthy());
    const requests = pageRequests(fetchMock);
    expect(requests).toHaveLength(1);
    expect(JSON.parse(requests[0]!.get("scope")!)).toEqual({ kind: "sessions", sessions: [] });
    expect(screen.queryByLabelText("Loading comparison")).toBeNull();
    expect(screen.getByRole("heading", { name: "This comparison can't be shown" })).toBeTruthy();
  });
});

/* ===================================================================== chip */

describe("CompareTable chip", () => {
  const served = mapBssid(9000);
  const oneRow = (): Responder => () =>
    ok(comparePageSample({ rows: [comparePageSample().rows[0]!], total: 1 }));

  it("shows the SERVED row's bssid, not the URL param's text, and Show all networks removes it", async () => {
    const urlParam = served.toLowerCase();
    expect(urlParam).not.toBe(served); // the fixture must differ in case
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&bssid=${urlParam}`, oneRow());
    const chip = screen.getByTestId("compare-chip");
    expect(chip.textContent).toContain(`1 network: ${served}`);
    expect(chip.textContent).not.toContain(urlParam);
    // The request carried the URL value as typed.
    expect(pageRequests(fetchMock)[0]!.get("bssid")).toBe(urlParam);
    fireEvent.click(within(chip).getByRole("button", { name: "Show all networks" }));
    await waitFor(() => expect(urlSearch()).not.toContain("bssid="));
  });

  it("WR-04: a zero-row answer under the chip says the network isn't in the view, names the filters, and offers Show all networks", async () => {
    const urlParam = served.toLowerCase();
    const fetchMock = stubFetch((params) =>
      params.has("bssid") ? ok(comparePageSample({ rows: [], total: 0 })) : ok(comparePageSample()),
    );
    mount(`/app/compare?${KEYS_URL}&bssid=${urlParam}&hide_self=true&randomized=only`);
    const empty = await screen.findByTestId("compare-empty");
    expect(within(empty).getByText("This network isn't in the current view")).toBeTruthy();
    const text = empty.textContent ?? "";
    expect(text).not.toContain("None of the selected drives recorded a network");
    expect(text).not.toContain("No randomized networks in these drives");
    expect(text).toContain("only randomized networks");
    expect(text).toContain("your own APs hidden");
    // Never echo the URL text (the server's never-echo rule, mirrored).
    expect(text).not.toContain(urlParam);
    expect(text.toLowerCase()).not.toContain(urlParam);
    fireEvent.click(within(empty).getByRole("button", { name: "Show all networks" }));
    await waitFor(() => expect(urlSearch()).not.toContain("bssid="));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.has("bssid")).toBe(false));
  });

  it("WR-04: the chip branch wins over a status filter's empty state", async () => {
    stubFetch(() => ok(comparePageSample({ rows: [], total: 0 })));
    mount(`/app/compare?${KEYS_URL}&bssid=${served.toLowerCase()}&status=gone`);
    const empty = await screen.findByTestId("compare-empty");
    expect(within(empty).getByText("This network isn't in the current view")).toBeTruthy();
    expect(empty.textContent).toContain("only gone networks");
  });

  it("reads '1 network' with no bssid text while loading and with more than one row", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    stubFetch(() => gate.promise);
    mount(`/app/compare?${KEYS_URL}&bssid=${served.toLowerCase()}`);
    // Header and toolbar wait for the answer, so there is no chip yet either.
    expect(screen.queryByTestId("compare-chip")).toBeNull();
    gate.resolve(ok(comparePageSample()));
    const chip = await screen.findByTestId("compare-chip");
    expect(chip.textContent).toContain("1 network");
    expect(chip.textContent).not.toContain(": ");
    expect(chip.textContent).not.toContain(served);
  });
});

/* =================================================================== arm A */

describe("CompareTable arm A: the table is server-driven (CMP-11, D-473)", () => {
  it("installs the core row model and no client row model, with all three manual flags", async () => {
    await mountLoaded();
    const options = lastOptions() as unknown as Record<string, unknown>;
    expect(typeof options.getCoreRowModel, "the core row model is absent").toBe("function");
    for (const model of ["getSortedRowModel", "getFilteredRowModel", "getPaginationRowModel"]) {
      expect(model in options, `${model} is installed`).toBe(false);
    }
    expect(options.manualSorting).toBe(true);
    expect(options.manualFiltering).toBe(true);
    expect(options.manualPagination).toBe(true);
    expect(options.enableMultiSort).toBe(false);
    expect(options.rowCount).toBe(7);
  });

  it("hands the table one page, never more than the page size", async () => {
    const container = (await mountLoaded()).container;
    const options = lastOptions();
    expect(options.data.length, "no rows were handed in; the bound would be vacuous").toBeGreaterThan(0);
    expect(options.data.length).toBeLessThanOrEqual(50);
    expect(container.querySelectorAll("tbody tr[data-bssid]").length).toBeGreaterThan(0);
    expect(container.querySelectorAll("tbody tr[data-bssid]").length).toBeLessThanOrEqual(50);
  });

  it("a header click re-enters the fetch with the clicked sort and page reset", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&page=2`);
    expect(pageRequests(fetchMock)).toHaveLength(1);
    fireEvent.click(screen.getByTestId("sort-channel"));
    await waitFor(() => expect(pageRequests(fetchMock)).toHaveLength(2));
    const second = pageRequests(fetchMock)[1]!;
    expect(second.get("sort")).toBe("channel");
    expect(second.get("dir")).toBe("desc");
    expect(second.has("offset")).toBe(false);
    expect(urlSearch()).toContain("sort=channel");
    expect(urlSearch()).not.toContain("page=");
  });

  it("a page click issues offset=<size>", async () => {
    const { fetchMock } = await mountLoaded(undefined, () => ok(comparePageSample({ total: 120 })));
    fireEvent.click(screen.getByTestId("pager-next"));
    await waitFor(() => expect(pageRequests(fetchMock)).toHaveLength(2));
    expect(pageRequests(fetchMock)[1]!.get("offset")).toBe("50");
  });

  it("keeps the previous page mounted, stale and aria-busy, while the next one loads", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    let calls = 0;
    const { fetchMock } = await mountLoaded(undefined, () => {
      calls += 1;
      return calls === 1 ? ok(comparePageSample()) : gate.promise;
    });
    fireEvent.click(screen.getByTestId("sort-channel"));
    await waitFor(() => expect(pageRequests(fetchMock)).toHaveLength(2));
    const body = screen.getByTestId("compare-rows");
    expect(body.querySelectorAll("tr[data-bssid]").length, "the previous rows unmounted").toBe(7);
    expect(body.className).toContain("network-table__body--stale");
    expect(body.getAttribute("aria-busy")).toBe("true");
    await act(async () => {
      gate.resolve(ok(comparePageSample()));
    });
    await waitFor(() => expect(screen.getByTestId("compare-rows").getAttribute("aria-busy")).toBe("false"));
  });
});

/* =================================================================== arm C */

/**
 * The Arm C row count, the largest page the API serves.
 */
const ARM_C_ROWS = 200;

/**
 * The columns visible by default with three drives: BSSID (a row header), ESSID, Status,
 * Security, Band, Channel, Best power, Vendor and three drive columns. One cell per row is a
 * `<th scope="row">`, so the `<td>` count is rows x (columns - 1).
 */
const ARM_C_VISIBLE_COLUMNS = 11;
const ARM_C_TDS = ARM_C_ROWS * (ARM_C_VISIBLE_COLUMNS - 1);

/** The number of warm renders; the clock reads the fastest of them. */
const ARM_C_RUNS = 3;

/**
 * The render budget, jsdom proxy.
 *
 * MEASURED FIRST, then multiplied: the fastest of three warm 200-row renders measured
 * 90 ms to 95 ms across three isolated runs (individual renders 90 to 114 ms) and 207 ms inside
 * the full frontend suite (individual renders 207, 259 and 334 ms; budget temporarily 0). The
 * budget is 1200 ms: 5.8x the worst measured best-of-three. Taking the minimum of three renders removes a one-off stall; the wide margin
 * removes a sustained one. An O(n^2) pass over 200 rows is orders of magnitude slower, which
 * is the defect class this guards. It is a jsdom proxy and not a browser measurement.
 */
const ARM_C_BUDGET_MS = 1200;

describe("CompareTable arm C: the 200-row render, as a jsdom proxy (CMP-11, D-473)", () => {
  it("renders 200 rows and every cell, and only then reads the clock", async () => {
    const template = comparePageSample().rows[0]!;
    const rows: CompareRow[] = Array.from({ length: ARM_C_ROWS }, (_, i) => ({
      ...template,
      bssid: mapBssid(40000 + i),
      essid: `Compare Net ${i}`,
    }));
    expect(new Set(rows.map((r) => r.bssid)).size).toBe(ARM_C_ROWS);

    stubFetch(() => ok(comparePageSample({ rows, total: ARM_C_ROWS, limit: ARM_C_ROWS })));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const url = `/app/compare?${KEYS_URL}&size=${ARM_C_ROWS}`;

    // Warm the cache and the cards, so the measured renders read no wire.
    const warm = mount(url, client);
    await waitFor(() => expect(screen.getByTestId("compare-rows")).toBeTruthy());
    await waitFor(() => expect(warm.container.querySelectorAll('tbody tr[data-bssid]').length).toBe(ARM_C_ROWS));
    warm.unmount();

    const timings: number[] = [];
    let container: HTMLElement | null = null;
    for (let run = 0; run < ARM_C_RUNS; run += 1) {
      const started = performance.now();
      const view = mount(url, client);
      timings.push(performance.now() - started);
      container = view.container;
      // ---- ANTI-VACUITY, BEFORE THE CLOCK IS CONSULTED ----
      const body = within(container).getByTestId("compare-rows");
      expect(body.querySelectorAll("tr[data-bssid]")).toHaveLength(ARM_C_ROWS);
      expect(body.querySelectorAll('th[scope="row"]')).toHaveLength(ARM_C_ROWS);
      expect(body.querySelectorAll("td")).toHaveLength(ARM_C_TDS);
      if (run < ARM_C_RUNS - 1) view.unmount();
    }
    expect(container).not.toBeNull();

    const best = Math.min(...timings);
    expect(
      best,
      `the fastest 200-row render took ${best.toFixed(1)} ms of [${timings.map((t) => t.toFixed(0)).join(", ")}] against a ${ARM_C_BUDGET_MS} ms jsdom-proxy budget`,
    ).toBeLessThan(ARM_C_BUDGET_MS);
  });
});

/* ================================================================ per-drive */

describe("CompareTable per-drive columns", () => {
  it("headers are B, 2, 3 with escaped aria-labels, and cells show a check or a dot", async () => {
    const { container } = await mountLoaded();
    const heads = [...container.querySelectorAll<HTMLElement>(".compare-head__drive")];
    expect(heads.map((h) => h.textContent)).toEqual(["B", "2", "3"]);
    expect(heads[0]!.getAttribute("aria-label")).toContain("ref-drive run (Thu)");
    // persisting row: seen in the baseline and the second drive, not the third.
    const row = rowFor(container, mapBssid(9000));
    const cells = [...row.querySelectorAll<HTMLElement>(".compare-cell__seen")];
    expect(cells).toHaveLength(3);
    expect(cells.map((c) => c.querySelector('[aria-hidden="true"]')!.textContent)).toEqual([
      "✓",
      "✓",
      MIDDLE_DOT,
    ]);
    expect(cells[0]!.querySelector(".visually-hidden")!.textContent).toBe("seen in ref-drive run (Thu)");
    expect(cells[2]!.querySelector(".visually-hidden")!.textContent).toBe("not seen in Airport loop");
  });

  it("takes each header date from the session card's local_start, not the compare payload", async () => {
    const { container } = await mountLoaded();
    const head = container.querySelector<HTMLElement>(".compare-head__drive")!;
    await waitFor(() =>
      expect(container.querySelector<HTMLElement>(".compare-head__drive")!.getAttribute("aria-label")).toContain(
        "5:42 PM",
      ),
    );
    // start_utc 23:42Z would read 11:42 PM in a UTC browser; the card's own local clock wins.
    expect(head.getAttribute("aria-label")).not.toContain("11:42");
    expect(head.getAttribute("title")).toBe(head.getAttribute("aria-label"));
  });

  it("a drive with no card gets the escaped label alone", async () => {
    stubFetch(defaultPage, [CARDS[0]!]);
    const { container } = mount();
    await waitFor(() => expect(screen.getByTestId("compare-rows")).toBeTruthy());
    const third = container.querySelectorAll<HTMLElement>(".compare-head__drive")[2]!;
    expect(third.getAttribute("aria-label")).toBe("Airport loop");
  });

  it("puts no live bidi override in a header attribute for a hostile label", async () => {
    const page = comparePageSample();
    page.sessions[0] = { ...page.sessions[0]!, label: hostileRlo };
    stubFetch(() => ok(page));
    const { container } = mount();
    await waitFor(() => expect(screen.getByTestId("compare-rows")).toBeTruthy());
    const head = container.querySelector<HTMLElement>(".compare-head__drive")!;
    expect(head.getAttribute("aria-label")!.includes(RLO)).toBe(false);
    expect(head.getAttribute("title")!.includes(RLO)).toBe(false);
    expect(head.getAttribute("aria-label")).toContain("\\u202e");
  });

  it("ColumnPicker hiding the drives group hides every drive column and writes hide=drives", async () => {
    const { container } = await mountLoaded();
    expect(container.querySelectorAll(".compare-head__drive").length).toBe(3);
    fireEvent.click(screen.getByTestId("columns-button"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Drives (B to 3)" }));
    await waitFor(() => expect(urlSearch()).toContain("hide=drives"));
    await waitFor(() => expect(container.querySelectorAll(".compare-head__drive").length).toBe(0));
    expect(container.querySelectorAll(".compare-cell__seen").length).toBe(0);
  });
});

/* ===================================================================== expand */

describe("CompareTable row expand", () => {
  it("opens CompareRowDetail in a sibling detail row for that bssid", async () => {
    const { container } = await mountLoaded();
    const bssid = mapBssid(9000);
    const row = rowFor(container, bssid);
    expect(screen.queryByTestId("compare-row-detail")).toBeNull();
    fireEvent.click(within(row).getByRole("button", { name: `Details for ${bssid}` }));
    const detail = await screen.findByTestId("compare-row-detail");
    expect(detail.getAttribute("aria-label")).toBe(`Details for ${bssid}`);
    expect(row.nextElementSibling!.contains(detail)).toBe(true);
    expect(row.nextElementSibling!.tagName).toBe("TR");
  });

  it("a page change collapses open rows", async () => {
    const { container, fetchMock } = await mountLoaded(undefined, () =>
      ok(comparePageSample({ total: 120 })),
    );
    fireEvent.click(screen.getByTestId("expand-0"));
    await screen.findByTestId("compare-row-detail");
    fireEvent.click(screen.getByTestId("pager-next"));
    await waitFor(() => expect(pageRequests(fetchMock)).toHaveLength(2));
    await waitFor(() => expect(container.querySelector('[data-testid="compare-row-detail"]')).toBeNull());
  });

  it("placeholder rows' expand controls are inert while the next page loads", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    let calls = 0;
    const { fetchMock } = await mountLoaded(undefined, () => {
      calls += 1;
      return calls === 1 ? ok(comparePageSample({ total: 120 })) : gate.promise;
    });
    fireEvent.click(screen.getByTestId("pager-next"));
    await waitFor(() => expect(pageRequests(fetchMock)).toHaveLength(2));
    const button = screen.getByTestId("expand-1");
    expect(button.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button);
    expect(screen.queryByTestId("compare-row-detail")).toBeNull();
    expect(button.getAttribute("aria-expanded")).toBe("false");
    await act(async () => {
      gate.resolve(ok(comparePageSample({ total: 120 })));
    });
    await waitFor(() => expect(screen.getByTestId("expand-1").getAttribute("aria-disabled")).toBeNull());
    expect(screen.queryByTestId("compare-row-detail")).toBeNull();
  });
});

/* =================================================================== announce */

describe("CompareTable announce", () => {
  const byStatus: Responder = (params) => {
    const status = params.get("status");
    if (status === null) return ok(comparePageSample());
    const rows = comparePageSample().rows.filter((r) => r.status === status);
    return ok(comparePageSample({ rows, total: rows.length }));
  };

  it("announces nothing on first load, then the status after a filter lands, then all statuses", async () => {
    await mountLoaded(undefined, byStatus);
    const live = screen.getByTestId("compare-announce");
    expect(live.getAttribute("role")).toBe("status");
    expect(live.textContent).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Show only gone networks, 218" }));
    await waitFor(() => expect(live.textContent).toBe("Showing gone networks, 1."));
    fireEvent.click(screen.getByRole("button", { name: /Showing only gone networks/ }));
    await waitFor(() => expect(live.textContent).toBe("Showing all statuses."));
  });
});

/* ===================================================================== phone */

describe("CompareTable phone collapse", () => {
  it("replaces the per-drive columns with one 'Seen in' column showing '<n> of <m>'", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query === "(max-width: 639px)",
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const { container } = await mountLoaded();
    expect(container.querySelectorAll(".compare-head__drive").length).toBe(0);
    const head = [...container.querySelectorAll("thead th")].map((th) => th.textContent);
    expect(head.some((t) => t!.includes("Seen in"))).toBe(true);
    const row = rowFor(container, mapBssid(9000));
    const cell = row.querySelector(".compare-cell__seen-count")!;
    expect(cell.querySelector(".compare-cell__mono")!.textContent).toBe("2 of 3");
    expect(cell.querySelector(".visually-hidden")!.textContent).toBe(
      "seen in ref-drive run (Thu), seen in ref-drive return, not seen in Airport loop",
    );
  });
});

/* ================================================================== radius */

describe("CompareTable radius (CMP-10, D-490 to D-492, D-508)", () => {
  const at = (r: number) => comparePageSample({ coverage_radius_m: r, radius_is_default: r === 150 });
  const byRadius: Responder = (params) =>
    ok(at(params.has("radius_m") ? Number(params.get("radius_m")) : 150));

  it("choosing the 200 stop writes radius_m=200 with page reset, and 150 removes it", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&page=2&size=25&status=gone`, byRadius);
    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() => expect(urlSearch()).toContain("radius_m=200"));
    expect(urlSearch()).not.toContain("page=");
    expect(urlSearch()).toContain("status=gone");
    expect(urlSearch()).toContain("size=25");
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("radius_m")).toBe("200"));
    await waitFor(() => expect(screen.getByRole("radio", { name: "200 m" })).toBeTruthy());
    fireEvent.click(screen.getByRole("radio", { name: "150 m, default" }));
    await waitFor(() => expect(urlSearch()).not.toContain("radius_m"));
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.has("radius_m")).toBe(false));
  });

  it("keeps the previous counts dimmed and busy while the new radius loads, then swaps", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    await mountLoaded(undefined, (params) =>
      params.has("radius_m") ? gate.promise : ok(at(150)),
    );
    const rowsBefore = document.querySelectorAll("tbody tr[data-bssid]").length;
    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() =>
      expect(screen.getByTestId("compare-announce").textContent).toBe("Recomputing at 200 m…"),
    );
    const headline = screen.getByTestId("compare-headline");
    expect(headline.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByTestId("compare-rows").className).toContain("network-table__body--stale");
    expect(document.querySelectorAll("tbody tr[data-bssid]").length).toBe(rowsBefore);
    expect(document.querySelector(".compare-comparability__recomputing")?.textContent).toBe(
      "Recomputing at 200 m…",
    );
    expect(document.querySelector("[data-testid=skeleton]")).toBeNull();

    await act(async () => {
      gate.resolve(ok(at(200)));
    });
    await waitFor(() =>
      expect(screen.getByTestId("compare-announce").textContent).toBe("Counts updated at 200 m."),
    );
    expect(screen.getByTestId("compare-headline").getAttribute("aria-busy")).toBeNull();
    expect(document.querySelector(".compare-comparability__recomputing")).toBeNull();
  });

  it("a refused radius shows the server sentence and a default-radius link without radius_m", async () => {
    stubFetch(() => ({
      status: 422,
      body: { error: "Coverage radius must be between 50 and 300 m.", tier: 0, operand: "radius_m" },
    }));
    mount(`/app/compare?${KEYS_URL}&radius_m=301`);
    expect(await screen.findByText(/Coverage radius must be between 50 and 300 m\./)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Use the default radius" });
    expect(link.getAttribute("href")).not.toContain("radius_m");
    expect(link.getAttribute("href")).toContain(`k=${A}`);
  });

  it("the table to map link carries radius_m", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&radius_m=200`, byRadius);
    const link = document.querySelector<HTMLAnchorElement>(".compare-header__top a");
    expect(link?.getAttribute("href")).toContain("/compare/map");
    expect(link?.getAttribute("href")).toContain("radius_m=200");
  });

  it("a hand-edited radius is sent as-is, never clamped", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&radius_m=175`, byRadius);
    expect(pageRequests(fetchMock)[0]!.get("radius_m")).toBe("175");
  });

  it("D-492: a radius change writes nothing to browser storage and a fresh URL opens at 150", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    // Planted control: the stand-in really records a write made here.
    localStorage.setItem("planted", "x");
    expect(writes).toEqual(["localStorage.setItem(planted)"]);
    writes.length = 0;

    const first = await mountLoaded(undefined, byRadius);
    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() => expect(urlSearch()).toContain("radius_m=200"));
    await waitFor(() => expect(screen.getByRole("radio", { name: "200 m" })).toBeTruthy());
    fireEvent.click(screen.getByRole("radio", { name: "100 m" }));
    await waitFor(() => expect(urlSearch()).toContain("radius_m=100"));
    expect(writes).toEqual([]);
    first.unmount();

    const second = await mountLoaded(undefined, byRadius);
    expect(pageRequests(second.fetchMock)[0]!.has("radius_m")).toBe(false);
    expect((screen.getByRole("radio", { name: "150 m, default" }) as HTMLInputElement).checked).toBe(true);
    expect(writes).toEqual([]);
  });
});

/* ============================================== changed filter (CMP-07, D-507) */

describe("CompareTable changed filter (CMP-07, D-485, D-487, D-507)", () => {
  const changedButton = () =>
    document.querySelector<HTMLButtonElement>('.compare-headline__btn[data-status="changed"]')!;

  it("clicking changed from an unfiltered URL keeps sort out of the URL and requests security_change", async () => {
    const { fetchMock } = await mountLoaded();
    fireEvent.click(changedButton());
    await waitFor(() => expect(urlSearch()).toContain("status=changed"));
    expect(urlSearch()).not.toContain("sort=");
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("sort")).toBe("security_change"));
    expect(pageRequests(fetchMock).at(-1)!.get("dir")).toBe("asc");
    const heads = [...document.querySelectorAll("th[data-sort-id]")].map((th) =>
      th.getAttribute("data-sort-id"),
    );
    expect(heads).toContain("security_change");
    expect(heads.indexOf("security_change")).toBe(heads.indexOf("status") + 1);
  });

  it("an explicit header sort survives clearing the filter", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
    fireEvent.click(screen.getByTestId("sort-best_power"));
    await waitFor(() => expect(urlSearch()).toContain("sort=best_power"));
    await waitFor(() => expect(changedButton().getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(changedButton());
    await waitFor(() => expect(urlSearch()).not.toContain("status="));
    expect(urlSearch()).toContain("sort=best_power");
  });

  it("an explicit security_change sort keeps its column after the filter clears (WR-05, D-507)", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&status=changed&dir=desc`);
    fireEvent.click(changedButton());
    await waitFor(() => expect(urlSearch()).not.toContain("status="));
    // D-507: the operator chose this sort, so it is kept; the column stays so it is visible.
    expect(urlSearch()).toContain("sort=security_change");
    const th = document.querySelector('th[data-sort-id="security_change"]');
    expect(th, "the active sort has no header").not.toBeNull();
    expect(th!.getAttribute("aria-sort")).toBe("descending");
  });

  it("clearing the filter under the implicit sort returns to the status default", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
    expect(pageRequests(fetchMock)[0]!.get("sort")).toBe("security_change");
    fireEvent.click(changedButton());
    await waitFor(() => expect(urlSearch()).not.toContain("status="));
    expect(urlSearch()).not.toContain("sort=");
    await waitFor(() => expect(pageRequests(fetchMock).at(-1)!.get("sort")).toBe("status"));
  });

  it("an explicit sort=essid is kept when changed is chosen", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&sort=essid`);
    fireEvent.click(changedButton());
    await waitFor(() => expect(urlSearch()).toContain("status=changed"));
    expect(urlSearch()).toContain("sort=essid");
  });

  it("the picker never lists Security change, and gone has no such column", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
    fireEvent.click(screen.getByTestId("columns-button"));
    expect(screen.queryByRole("checkbox", { name: /Security change/ })).toBeNull();
    cleanup();
    await mountLoaded(`/app/compare?${KEYS_URL}&status=gone`);
    expect(document.querySelector('th[data-sort-id="security_change"]')).toBeNull();
  });
});

/* ============================================== export CSV (CMP-08, D-493..D-496) */

describe("CompareTable export CSV", () => {
  const FILE = "compare-3-drives-r200-test.csv";

  function stubExport(
    page: Responder,
    exportResponse: () => Promise<unknown> | unknown,
  ) {
    const fetchMock = vi.fn(async (path: string) => {
      if (EXPORT_PATH.test(path)) return exportResponse();
      if (PAGE_PATH.test(path)) {
        const params = new URLSearchParams(path.split("?")[1] ?? "");
        return respondWith(await page(params, path));
      }
      if (SESSIONS_PATH.test(path)) return respondWith({ status: 200, body: CARDS });
      return respondWith({ status: 404, body: { error: "unexpected", tier: 2 } });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  const csvOk = () => ({
    ok: true,
    status: 200,
    headers: new Headers({ "Content-Disposition": `attachment; filename="${FILE}"` }),
    blob: async () => new Blob(["x"]),
  });

  function stubDownload() {
    const created = vi.fn(() => "blob:fake");
    const revoked = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const clicks: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicks.push(this.download);
    });
    return { created, revoked, clicks };
  }

  const exportPaths = (m: ReturnType<typeof vi.fn>) =>
    m.mock.calls.map((c) => c[0] as string).filter((p) => EXPORT_PATH.test(p));

  async function loaded(url: string, page: Responder, exp: () => Promise<unknown> | unknown) {
    const fetchMock = stubExport(page, exp);
    mount(url);
    await waitFor(() => expect(screen.getByTestId("compare-toolbar")).toBeTruthy());
    return fetchMock;
  }

  const button = () => screen.getByRole("button", { name: /^Export/ });
  const total = comparePageSample().total;

  it("sits after Columns, shows the scope line, and precedes the bssid chip", async () => {
    await loaded(`/app/compare?${KEYS_URL}&bssid=x`, () => ok(comparePageSample()), csvOk);
    const toolbar = screen.getByTestId("compare-toolbar");
    const order = [...toolbar.querySelectorAll("[data-testid=columns-button], [data-testid=compare-export], [data-testid=compare-chip]")].map(
      (el) => el.getAttribute("data-testid"),
    );
    expect(order).toEqual(["columns-button", "compare-export", "compare-chip"]);
    expect(screen.getByTestId("compare-export").textContent).toContain(
      `${total} rows ${MIDDLE_DOT} radius 150 m`,
    );
  });

  it("requests /compare/export with the URL params, no paging, and downloads the served name", async () => {
    const dl = stubDownload();
    const fetchMock = await loaded(
      `/app/compare?${KEYS_URL}&radius_m=200&status=gone&sort=essid&dir=desc&hide_self=true&page=2&size=25`,
      (p) => ok(comparePageSample({ coverage_radius_m: Number(p.get("radius_m") ?? 150) })),
      csvOk,
    );
    fireEvent.click(button());
    const status = await screen.findByTestId("compare-export-status");
    const paths = exportPaths(fetchMock);
    expect(paths).toHaveLength(1);
    const p = new URLSearchParams(paths[0]!.split("?")[1]);
    expect(p.get("radius_m")).toBe("200");
    expect(p.get("status")).toBe("gone");
    expect(p.get("sort")).toBe("essid");
    expect(p.get("dir")).toBe("desc");
    expect(p.get("hide_self")).toBe("true");
    expect(p.has("hide")).toBe(true);
    expect(JSON.parse(p.get("scope")!)).toEqual({ kind: "sessions", sessions: [A, B, C] });
    expect(p.has("limit")).toBe(false);
    expect(p.has("offset")).toBe(false);
    expect(dl.clicks).toEqual([FILE]);
    expect(status.getAttribute("role")).toBe("status");
    expect(status.textContent).toBe(`Exported ${total} rows to ${FILE}.`);
    await waitFor(() => expect(dl.revoked).toHaveBeenCalledTimes(1));
  });

  it("reads Exporting with aria-busy and disabled while in flight", async () => {
    stubDownload();
    const gate = deferred<unknown>();
    await loaded(`/app/compare?${KEYS_URL}`, defaultPage, () => gate.promise);
    fireEvent.click(button());
    const busy = await screen.findByRole("button", { name: "Exporting…" });
    expect(busy.getAttribute("aria-busy")).toBe("true");
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    await act(async () => {
      gate.resolve(csvOk());
    });
    await screen.findByTestId("compare-export-status");
    expect(button().getAttribute("aria-busy")).toBeNull();
  });

  it("is aria-disabled at zero rows and a click does not fetch", async () => {
    const fetchMock = await loaded(
      `/app/compare?${KEYS_URL}`,
      () => ok(comparePageSample({ rows: [], total: 0 })),
      csvOk,
    );
    expect(button().getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button());
    await Promise.resolve();
    expect(exportPaths(fetchMock)).toHaveLength(0);
  });

  it("is aria-disabled while recomputing and a click does not fetch", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    const fetchMock = await loaded(
      `/app/compare?${KEYS_URL}`,
      (p) => (p.has("radius_m") ? gate.promise : ok(comparePageSample())),
      csvOk,
    );
    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() => expect(button().getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(button());
    await Promise.resolve();
    expect(exportPaths(fetchMock)).toHaveLength(0);
    await act(async () => {
      gate.resolve(ok(comparePageSample({ coverage_radius_m: 200, radius_is_default: false })));
    });
    await waitFor(() => expect(button().getAttribute("aria-disabled")).toBeNull());
  });

  it("is aria-disabled with a dimmed scope line while a status change is in flight (WR-01)", async () => {
    const gate = deferred<{ status: number; body: unknown }>();
    const fetchMock = await loaded(
      `/app/compare?${KEYS_URL}`,
      (p) => (p.has("status") ? gate.promise : ok(comparePageSample())),
      csvOk,
    );
    const scope = () => screen.getByTestId("compare-export").querySelector(".compare-table__export-scope")!;
    expect(button().getAttribute("aria-disabled")).toBeNull();
    fireEvent.click(document.querySelector<HTMLButtonElement>('.compare-headline__btn[data-status="gone"]')!);
    await waitFor(() => expect(urlSearch()).toContain("status=gone"));
    // Same radius, so this is not a recompute: the shown total is still the old view's.
    await waitFor(() => expect(button().getAttribute("aria-disabled")).toBe("true"));
    expect(scope().classList.contains("compare-table__export-scope--stale")).toBe(true);
    fireEvent.click(button());
    await Promise.resolve();
    expect(exportPaths(fetchMock)).toHaveLength(0);
    await act(async () => {
      gate.resolve(ok(comparePageSample({ total: 37 })));
    });
    await waitFor(() => expect(button().getAttribute("aria-disabled")).toBeNull());
    expect(scope().classList.contains("compare-table__export-scope--stale")).toBe(false);
  });

  it("a 422 shows the server sentence and the table stays mounted", async () => {
    const sentence = "Hidden columns must be known column ids.";
    await loaded(`/app/compare?${KEYS_URL}`, defaultPage, () =>
      respondWith({ status: 422, body: { error: sentence, tier: 0 } }),
    );
    fireEvent.click(button());
    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.getByTestId("compare-rows")).toBeTruthy();
  });

  it("a network failure shows the fixed sentence and the table stays mounted", async () => {
    await loaded(`/app/compare?${KEYS_URL}`, defaultPage, () => {
      throw new TypeError("network down");
    });
    fireEvent.click(button());
    const line = await screen.findByTestId("compare-export-error");
    expect(line.textContent).toBe(
      "Couldn't export this comparison. Check that PROWL is still running, then try again.",
    );
    expect(screen.getByTestId("compare-rows")).toBeTruthy();
  });

  it("clears the done line on the next URL change", async () => {
    stubDownload();
    await loaded(`/app/compare?${KEYS_URL}`, defaultPage, csvOk);
    fireEvent.click(button());
    await screen.findByTestId("compare-export-status");
    fireEvent.click(screen.getByTestId("sort-channel"));
    await waitFor(() => expect(screen.queryByTestId("compare-export-status")).toBeNull());
  });
});

describe("CompareTable overflow and link buttons (D-694, D-750)", () => {
  it("the table stays inside the sticky horizontal scroll region and no column is squeezed or hidden", () => {
    expect(tableSource).toContain('className="network-table__scroll network-table__scroll--sticky"');
    expect(tableCss).not.toMatch(/^\s+(min-|max-)?width\s*:/m);
    expect(tableCss).not.toMatch(/display:\s*none|visibility:\s*hidden/);
  });

  it("the Back to sessions link button is bare at rest and underlined on hover and focus (D-750)", () => {
    expect(tableCss).toMatch(/\.compare-table__empty-link a\.btn\s*\{[^}]*text-decoration:\s*none/);
    expect(tableCss).toMatch(
      /\.compare-table__empty-link a\.btn:hover,\s*\.compare-table__empty-link a\.btn:focus-visible\s*\{[^}]*text-decoration:\s*underline/,
    );
  });
});

/*
 * N-07 / D-771. jsdom does no layout, so the header geometry (the Best power label unclipped,
 * the table's width) is the rendered measurement on the built bundle (29-25 SUMMARY). These rows
 * pin the DOM and the resolved cascade of the injected sheets: an unsortable header is the sort
 * button's type (the QueryResults precedent), Security change is a real sort button with the
 * accent caret while it is the active sort, and a drive header keeps its own rule.
 */
describe("CompareTable headers (N-07, D-771)", () => {
  it("under status=changed Security change is a sort button carrying the accent caret", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
    const th = document.querySelector('th[data-sort-id="security_change"]')!;
    const btn = th.querySelector("button.network-table__sort");
    expect(btn, "Security change renders no sort button").not.toBeNull();
    expect(btn!.querySelector(".network-table__caret--on")).not.toBeNull();
    expect(th.getAttribute("aria-sort")).toBe("ascending");
  });

  it("29-REVIEW IN-01: clicking Security change requests sort=security_change, asc first, then desc", async () => {
    const { fetchMock } = await mountLoaded(`/app/compare?${KEYS_URL}&status=changed&sort=essid`);
    expect(pageRequests(fetchMock).at(-1)!.get("sort")).toBe("essid");
    const before = pageRequests(fetchMock).length;
    fireEvent.click(screen.getByTestId("sort-security_change"));
    await waitFor(() => expect(pageRequests(fetchMock).length).toBe(before + 1));
    const first = pageRequests(fetchMock).at(-1)!;
    expect(first.get("sort")).toBe("security_change");
    // Not in DESC_FIRST: a text-like key opens ascending, as the hint caret draws.
    expect(first.get("dir")).toBe("asc");
    // Under changed, security_change asc is the implicit sort, so the URL carries no sort key.
    expect(urlSearch()).not.toContain("sort=");
    fireEvent.click(screen.getByTestId("sort-security_change"));
    await waitFor(() => expect(pageRequests(fetchMock).length).toBe(before + 2));
    expect(pageRequests(fetchMock).at(-1)!.get("sort")).toBe("security_change");
    expect(pageRequests(fetchMock).at(-1)!.get("dir")).toBe("desc");
  });

  it("the Vendor header is span.network-table__sort.compare-table__plain-head around the label", async () => {
    await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
    const th = document.querySelector('th[data-sort-id="vendor"]')!;
    const plain = th.querySelector("span.network-table__sort.compare-table__plain-head");
    expect(plain).not.toBeNull();
    expect(plain!.querySelector(":scope > span.network-table__label")!.textContent).toBe("Vendor");
    expect(th.querySelector("button")).toBeNull();
  });

  it("resolved cascade: the Vendor head computes the sort button's type and a default cursor", async () => {
    const sheets = [networkTableCss, tableCss, compareColumnsCss].map((css) => {
      const el = document.createElement("style");
      el.textContent = css;
      document.head.appendChild(el);
      return el;
    });
    try {
      await mountLoaded(`/app/compare?${KEYS_URL}&status=changed`);
      const head = document.querySelector<HTMLElement>(
        'th[data-sort-id="vendor"] .compare-table__plain-head',
      )!;
      const button = document.querySelector<HTMLElement>(
        'th[data-sort-id="security_class"] button.network-table__sort',
      )!;
      const hs = getComputedStyle(head);
      const bs = getComputedStyle(button);
      expect(hs.fontFamily).toBe(bs.fontFamily);
      expect(hs.fontSize).toBe(bs.fontSize);
      expect(hs.letterSpacing).toBe(bs.letterSpacing);
      expect(hs.textTransform).toBe("uppercase");
      expect(hs.color).toBe(bs.color);
      expect(hs.cursor).toBe("default");
      expect(bs.cursor).toBe("pointer");
      // D-772: Best power takes --space-sm inline padding, inside the comparison table only.
      const bp = document.querySelector<HTMLElement>('th[data-sort-id="best_power"] .network-table__sort')!;
      expect(getComputedStyle(bp).getPropertyValue("padding-inline")).toBe("var(--space-sm)");
      expect(getComputedStyle(button).getPropertyValue("padding-inline")).not.toBe("var(--space-sm)");
      // Control: the network table's own Power header (outside .compare-table) is untouched.
      const outside = document.createElement("section");
      outside.className = "network-table";
      outside.innerHTML =
        '<table><thead><tr><th class="network-table__th" data-sort-id="best_power"><button class="network-table__sort"></button></th></tr></thead></table>';
      document.body.appendChild(outside);
      expect(
        getComputedStyle(outside.querySelector(".network-table__sort")!).getPropertyValue("padding-inline"),
      ).not.toBe("var(--space-sm)");
      outside.remove();
      // Control: a drive header keeps its own block, centred rule.
      const drive = document.querySelector<HTMLElement>(".compare-head__drive")!;
      expect(getComputedStyle(drive).display).toBe("block");
      expect(getComputedStyle(drive).textAlign).toBe("center");
    } finally {
      for (const el of sheets) el.remove();
    }
  });
});
