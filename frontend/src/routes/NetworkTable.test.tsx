/**
 * TBL-06 **Arm A** — the STRUCTURAL proof that the network table is server-driven, plus
 * the ten-column, eight-default column contract (07.3 A-07.3-1: State joins the default
 * view) and the URL binding (D-79, D-82, D-94).
 *
 * ===========================================================================
 * **WHY A STRUCTURAL ARM EXISTS AT ALL, AND WHAT THIS FILE DOES AND DOES NOT PROVE.**
 *
 * A client-side table holding all 3,706 rows in memory and rendering 50 of them would
 * time IDENTICALLY to this one. Every stopwatch check in this phase is blind to the
 * exact defect D-79 and TBL-06 exist to prevent, so the discriminating measurement is
 * structural, and it is this file.
 *
 * Arm A proves two things and no others:
 *   1. the table is CONFIGURED to compute no rows — the core row model is installed and
 *      no client ordering, narrowing or slicing model is, and all three manual flags are
 *      true, asserted on the options object the library actually received; and
 *   2. a header click RE-ENTERS THE FETCH — it changes the URL and issues a new
 *      `GET /sessions/1/networks`, rather than re-ordering rows already in memory.
 *
 * It proves NOTHING about wall-clock speed. The other three arms live elsewhere and a
 * reader looking for timing evidence should go there:
 *   - **Arm B** — the server budget, `tests/test_api_networks.py` (pytest, plan 06-04):
 *     22 orderings measured at 14.3–40.5 ms against a 250 ms budget, over a real ingest.
 *   - **Arm C** — a jsdom render proxy, honestly labelled as one (plan 06-14): jsdom does
 *     no layout, no paint and no style resolution, so a jsdom millisecond is not a
 *     browser millisecond.
 *   - **Arm D** — a person, the UAT row.
 * ===========================================================================
 *
 * **D-79's justification is CORRECTNESS, NOT SPEED, and the speed premise is refuted by
 * this project's own measurement.** RESEARCH walked all 3,706 rows as 19 chained
 * requests in 0.42 s / 1.26 MiB — fast. A plan resting on "the client would be too slow"
 * rests on a premise its own evidence disproves. The reason the table computes no rows
 * is that `backend/queries.py::networks_page` is the ONE authority for the filter and
 * sort semantics: the literal-needle substring rule (D-76), the Unicode casefold,
 * `unknown` as a real stored value, and the unconditional `a.bssid` tie-break (D-64)
 * that is the only reason an ordering is total across pages. A second implementation in
 * the client is not a faster one, it is a disagreeing one.
 *
 * **ARM A ASSERTS THE OPTIONS OBJECT. IT NEVER GREPS THE SOURCE, and that is a recorded
 * and binding precedent, not a preference.** `api/queries.test.ts:5-12` retired a grep
 * for exactly this: the grep saw a token and could not see which call site the token sat
 * in — it would have passed against an implementation whose body was empty. Here the
 * failure would be worse: a `manualSorting` in a comment, or in a second table instance,
 * or in an options object assembled and then discarded, all satisfy a grep, and none of
 * them makes the table server-driven. So `useReactTable` is wrapped in a spy that RECORDS
 * the options argument and DELEGATES to the real implementation, which keeps the real
 * table rendering underneath — so the markup assertions further down still examine the
 * component the operator gets.
 *
 * **The absence claims are guarded.** The core row model is asserted PRESENT first, so
 * the three "this key is not here" assertions have a demonstrably non-empty subject: an
 * options object that never reached the library at all would satisfy every absence claim
 * on its own. Same rule for the markup: `data-bssid` is asserted FOUND before anything
 * is asserted absent from a `<tr>`.
 *
 * The query layer is NOT mocked here. `fetch` is stubbed and a real `QueryClient` drives
 * the real `useNetworks`, because A3's second half is a claim about a REQUEST being
 * issued — and a mocked hook can only show that a hook was called with new arguments,
 * which is one inference short of the thing being claimed.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { TableOptions } from "@tanstack/react-table";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NetworkRow } from "../api/types.ts";
import type { SsidCellProps } from "../components/SsidCell.tsx";
import { networkColumns } from "../table/columns.tsx";
import {
  cardHappy,
  cardWithPlaceholder,
  detailManyClients,
  detailThreeClients,
  pageOf,
  rowNamed,
  trackStatesEmpty,
  trackStatesMulti,
  trackStatesNoTrack,
  trackStatesOne,
  trackStatesOtherKind,
  trackStatesWithOutside,
  fixtureMac,
} from "../test/fixtures.ts";
import { STATE_HEADER_TITLE, trackStatesLine } from "../format/geo.ts";
import { recordingStorage, throwingStorage } from "../test/recordingStorage.ts";
import tokensCssRaw from "../styles/tokens.css?raw";
import networkTableCssRaw from "./NetworkTable.css?raw";
import columnPickerCssRaw from "../components/ColumnPicker.css?raw";
import valueAnyOfCssRaw from "../components/ValueAnyOf.css?raw";
import scopePickerCssRaw from "../components/ScopePicker.css?raw";
import networkTableTsxRaw from "./NetworkTable.tsx?raw";
import queryResultsTsxRaw from "../components/QueryResults.tsx?raw";
import compareTableTsxRaw from "./CompareTable.tsx?raw";
import reportQueryTableTsxRaw from "../components/ReportQueryTable.tsx?raw";

/* --------------------------------------------------------------- the spy */

/**
 * Every options object handed to `useReactTable`, in call order.
 *
 * `vi.hoisted` because `vi.mock`'s factory is hoisted above every declaration in this
 * file; a plain `const` would be read before initialisation if anything imported the
 * mocked module eagerly.
 */
const seen = vi.hoisted(() => ({ options: [] as unknown[] }));

vi.mock("@tanstack/react-table", async () => {
  const actual =
    await vi.importActual<typeof import("@tanstack/react-table")>(
      "@tanstack/react-table",
    );
  return {
    ...actual,
    // Records, then DELEGATES. The real table renders underneath, which is what keeps
    // the markup assertions in this same file meaningful — the behavioural equivalent of
    // `queries.test.ts`'s `vi.spyOn(queryClient, "invalidateQueries")`.
    useReactTable: (options: unknown) => {
      seen.options.push(options);
      return (actual.useReactTable as (o: unknown) => unknown)(options);
    },
  };
});

/**
 * 07-09: a render counter on the SSID cell, for TBL-06's `expands` Arm C. The same
 * spy-and-DELEGATE idiom as `useReactTable` above: the real cell renders underneath, so
 * every markup assertion in this file still reads the operator's component.
 *
 * The SSID cell renders exactly once per data-row render (one per row, from
 * `columns.tsx`), so this counts DATA-ROW renders. Its floor (`> 0` on first render) is
 * asserted in the Arm C row, which is what proves this mock reaches the module
 * `columns.tsx` imports (RESEARCH A1) rather than a copy nothing calls.
 */
const renders = vi.hoisted(() => ({ ssid: 0 }));

vi.mock("../components/SsidCell.tsx", async () => {
  const actual =
    await vi.importActual<typeof import("../components/SsidCell.tsx")>(
      "../components/SsidCell.tsx",
    );
  return {
    ...actual,
    SsidCell: (props: SsidCellProps) => {
      renders.ssid++;
      return actual.SsidCell(props);
    },
  };
});

const { NetworkTable } = await import("./NetworkTable.tsx");

/** The options object from the most recent render. */
function lastOptions(): TableOptions<NetworkRow> {
  const options = seen.options.at(-1);
  expect(
    options,
    "useReactTable was never called — every absence assertion below would be vacuous",
  ).toBeDefined();
  return options as TableOptions<NetworkRow>;
}

/* ----------------------------------------------------------- the fixtures */

/** The default page size, and therefore the length `data` must not exceed. */
const PAGE_SIZE = 50;

/** ref-drive's AP population. The figure a client-side table would hold in memory. */
const POPULATION = 3706;

/** `n` distinct rows. Distinct BSSIDs, because `data-bssid` is asserted per row. */
function rowsFor(n: number): NetworkRow[] {
  return Array.from({ length: n }, (_, i) => ({
    ...rowNamed,
    bssid: `A4:2B:B0:00:${String(Math.trunc(i / 100)).padStart(2, "0")}:${String(
      i % 100,
    ).padStart(2, "0")}`,
    essid: `ref-drive Net ${i}`,
  }));
}

/**
 * Stub `fetch` so both of the route's reads resolve, routed by path.
 *
 * The parameters are declared even though the session arm reads neither: `vi.fn(async
 * () => …)` types its calls as the empty tuple, so `mock.calls[i][0]` is a compile error
 * and the URL assertions below could not be written. Measured in 06-07 — vitest was
 * green while the typecheck was not.
 */
/**
 * PAGE vs DETAIL routing (07-03, RESEARCH Pitfall 1). Both paths contain `/networks`, so
 * a substring test answers a detail fetch with a PAGE payload and counts it as a page
 * request — which would make "expanding a row issues no page refetch" (TBL-06)
 * unprovable. Both regexes are ANCHORED at the start of the path.
 */
const PAGE_PATH = /^\/sessions\/\d+\/networks/;
const DETAIL_PATH = /^\/networks\//;

/** What a detail responder answers: an HTTP status and a JSON body. */
type DetailResponse = { status: number; body: unknown };

/**
 * The default detail responder: a 404 carrying the API's refusal shape, so a detail
 * request the test did not plan for is VISIBLE (an error panel, a refusal) rather than
 * silently answered with plausible data.
 */
function unexpectedDetail(bssid: string): DetailResponse {
  return {
    status: 404,
    body: { error: `unexpected detail request for ${bssid}`, operand: "bssid", tier: 2 },
  };
}

/**
 * A stubbed response. Non-ok responses carry `text()` as well as `json()` because
 * `api/client.ts::refusalFrom` reads the body with `response.text()` and parses it
 * itself; a stub offering only `json()` would throw inside the refusal path.
 */
function respondWith({ status, body }: DetailResponse) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

function stubFetch(
  rows: NetworkRow[],
  total = POPULATION,
  detail: (bssid: string, search: string) => DetailResponse = unexpectedDetail,
) {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
    if (PAGE_PATH.test(path)) {
      return {
        ok: true,
        json: async () => pageOf(rows, { total, limit: PAGE_SIZE, offset: 0 }),
      };
    }
    if (DETAIL_PATH.test(path)) {
      const [pathname, query = ""] = path.split("?", 2);
      const bssid = decodeURIComponent(pathname.slice("/networks/".length));
      return respondWith(detail(bssid, query === "" ? "" : `?${query}`));
    }
    return { ok: true, json: async () => ({ card: cardHappy, track_states: trackStatesOne }) };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** Every PAGE URL requested (`/sessions/{id}/networks…`), in call order. */
function networkRequests(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls
    .map((call) => call[0])
    .filter((path) => PAGE_PATH.test(path));
}

/** Every DETAIL URL requested (`/networks/{bssid}…`), in call order. */
function detailRequests(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls
    .map((call) => call[0])
    .filter((path) => DETAIL_PATH.test(path));
}

/* ------------------------------------------------------------- the harness */

/**
 * Publishes the router's own query string, so D-82 is read rather than assumed.
 *
 * 06.1 Wave 0: it also publishes the NAVIGATION TYPE (`POP` on the initial entry and after
 * Back, `PUSH` after a push, `REPLACE` after a replace) and carries a Back button, because
 * no test before this one could tell a pushed write from a replaced one. Both sit OUTSIDE
 * `<Routes>`, so every button query scoped to a route node is unaffected.
 */
function LocationProbe() {
  const location = useLocation();
  const navigationType = useNavigationType();
  const navigate = useNavigate();
  return (
    <>
      <span data-testid="url-search">{location.search}</span>
      <span data-testid="url-navtype">{navigationType}</span>
      <button type="button" data-testid="history-back" onClick={() => navigate(-1)}>
        Back
      </button>
    </>
  );
}

/**
 * Render the route at a real browser path through the real basename, inside a real
 * `QueryClient`. The `Route` is declared so `useParams` yields the `:id` the browser
 * would give it — rendering the component directly would prove it works and say nothing
 * about the path that reaches it.
 */
function renderTable(url = "/app/sessions/1/networks") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  // 07-09: the client is returned alongside the render result, so the D-125 purge rows
  // can census the cache the route actually used. Existing callers are unaffected.
  return Object.assign(
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter basename="/app" initialEntries={[url]}>
          <LocationProbe />
          <Routes>
            <Route path="/sessions/:id/networks" element={<NetworkTable />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
    { queryClient },
  );
}

/** Wait for the first page to land. */
async function renderPopulated(url?: string, rows = rowsFor(PAGE_SIZE)) {
  const fetchMock = stubFetch(rows);
  const view = renderTable(url);
  await waitFor(() => expect(screen.getByTestId("network-rows")).toBeTruthy());
  return { ...view, fetchMock };
}

/** The rendered header labels, as an ORDERED array. */
function renderedHeaders(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll(".network-table__label")).map(
    (node) => node.textContent ?? "",
  );
}

/** Every `<tr>` in the body, in document order. */
function bodyRows(container: HTMLElement): HTMLElement[] {
  // A plain attribute selector plus `children`, never a `>` combinator: a route test
  // renders more than once, and the child-combinator form returns the node for the
  // first render and null for every later one.
  const body = container.querySelector('[data-testid="network-rows"]');
  expect(body, "the table body is not mounted").not.toBeNull();
  return Array.from((body as HTMLElement).children) as HTMLElement[];
}

afterEach(() => {
  vi.unstubAllGlobals();
  seen.options.length = 0;
});

/* ============================================================== A1 */

/**
 * The stub's own regression check (07-03). Every later count assertion in this file —
 * and TBL-06's "expanding a row issues no page refetch" in 07-04 — trusts that a detail
 * request is never counted as a page. This proves it once, directly, without rendering.
 */
describe("the fetch stub routes pages apart from details (RESEARCH Pitfall 1)", () => {
  it("counts a detail fetch as a detail, never as a page, and answers it with the responder", async () => {
    const fetchMock = stubFetch([rowNamed], POPULATION, (bssid, search) => ({
      status: 200,
      body: { bssid, search },
    }));

    await fetch("/sessions/1/networks?sort=best_power&dir=desc");
    const detail = await fetch(`/networks/${encodeURIComponent("AA:BB")}?reveal_probes=true`);

    expect(networkRequests(fetchMock)).toHaveLength(1);
    expect(detailRequests(fetchMock)).toHaveLength(1);
    expect(await detail.json()).toEqual({ bssid: "AA:BB", search: "?reveal_probes=true" });
  });

  it("answers an UNPLANNED detail fetch with a visible refusal, not page data", async () => {
    stubFetch([rowNamed]);
    const response = await fetch("/networks/anything");
    expect(response.ok).toBe(false);
    expect(response.status).toBe(404);
    expect(JSON.parse(await response.text())).toMatchObject({ operand: "bssid", tier: 2 });
  });
});

describe("TBL-06 Arm A1 — the options object handed to useReactTable", () => {
  it("installs the core row model and NO client row model, with all three manual flags true", async () => {
    await renderPopulated();
    const options = lastOptions() as unknown as Record<string, unknown>;

    // GUARD FIRST. The three absence claims below are only meaningful over an options
    // object that really configured a table; this is the non-empty subject.
    expect(
      typeof options.getCoreRowModel,
      "the core row model is absent — the table computes nothing at all and every absence assertion below is vacuous",
    ).toBe("function");

    // The absences. `in` rather than a truthiness check, so a key present-but-undefined
    // is still caught: the contract is that the option is not passed, because a future
    // reader who finds one will wire it up rather than delete it.
    for (const model of [
      "getSortedRowModel",
      "getFilteredRowModel",
      "getPaginationRowModel",
    ]) {
      expect(
        model in options,
        `${model} is installed — it is a SECOND implementation of a semantic backend/queries.py owns, and the day someone flips a manual flag it becomes a silent second filter (D-79, T-06-49)`,
      ).toBe(false);
    }

    expect(options.manualSorting).toBe(true);
    expect(options.manualFiltering).toBe(true);
    expect(options.manualPagination).toBe(true);

    // The row-count option, not the page-count one: the latter is derived from this.
    expect(options.rowCount).toBe(POPULATION);
    // A shift-click must not be able to produce a two-element ordering the API cannot
    // express.
    expect(options.enableMultiSort).toBe(false);
  });
});

/* ============================================================== A2 */

describe("TBL-06 Arm A2 — the data handed in is a page, never the population", () => {
  it("hands the table one page of rows, never the 3,706-row population", async () => {
    await renderPopulated();
    const options = lastOptions();

    expect(
      options.data.length,
      "the table was handed no rows at all, so the length bound below proves nothing",
    ).toBeGreaterThan(0);
    expect(options.data).toHaveLength(PAGE_SIZE);
    expect(options.data.length).toBeLessThanOrEqual(PAGE_SIZE);
    // And the page is a page OF something bigger: a table handed 50 of 50 would satisfy
    // the bound above while holding the whole population.
    expect(options.rowCount).toBeGreaterThan(options.data.length);
  });

  it("renders exactly the rows it was handed, and not one row more", async () => {
    const { container } = await renderPopulated();
    expect(bodyRows(container)).toHaveLength(PAGE_SIZE);
  });

  it("hands the SAME empty array to every table with no page yet (Pitfall 2)", async () => {
    // Pitfall 2: TanStack identity-compares `data`. A `?? []` written at the call site
    // is a FRESH array every time, which invalidates the row model on every render — the
    // defect a module-level constant exists to prevent.
    //
    // Two independent mounts is what makes the property observable: a module-level
    // constant is ONE array shared by both, while a call-site literal is two. Neither
    // page resolves, so both renders take the no-data branch.
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderTable();
    renderTable();
    await waitFor(() => expect(seen.options.length).toBe(2));

    const [first, second] = seen.options as TableOptions<NetworkRow>[];
    // Guard: both really are the no-data branch, so the identity claim is about the
    // empty constant and not about two coincidentally-shared pages.
    expect(first.data).toHaveLength(0);
    expect(second.data).toHaveLength(0);

    expect(second.data).toBe(first.data);
    // And frozen, so nothing can push a row into the shared constant.
    expect(Object.isFrozen(first.data)).toBe(true);
  });
});

/* ============================================================== A3 */

describe("TBL-06 Arm A3 — a header click re-enters the fetch", () => {
  it("D-403: a sort and a filter clear keep the k the URL carried", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?q=x&k=other-key");
    await userEvent.setup().click(required(container, "filter-clear"));
    await waitFor(() => expect(screen.getByTestId("url-search").textContent).toBe("?k=other-key"));
    await userEvent.setup().click(screen.getByTestId("sort-vendor"));
    await waitFor(() =>
      expect(screen.getByTestId("url-search").textContent).toBe("?sort=vendor&dir=asc&k=other-key"),
    );
  });

  it("writes the clicked column's ordering to the URL", async () => {
    await renderPopulated();
    // A clean URL carries neither parameter, which is what makes the gain observable.
    expect(screen.getByTestId("url-search").textContent).toBe("");

    await userEvent.setup().click(screen.getByTestId("sort-vendor"));

    await waitFor(() =>
      expect(screen.getByTestId("url-search").textContent).toBe(
        "?sort=vendor&dir=asc&k=ref-drive-2025-09-16",
      ),
    );
  });

  it("issues a NEW request carrying that ordering", async () => {
    const { fetchMock } = await renderPopulated();
    const before = networkRequests(fetchMock);
    expect(
      before.length,
      "no networks request was issued at all, so a second one proves nothing",
    ).toBe(1);

    await userEvent.setup().click(screen.getByTestId("sort-vendor"));

    // THE DISCRIMINATOR. A client-side table re-orders the 50 rows it already holds and
    // dispatches nothing at all.
    await waitFor(() => expect(networkRequests(fetchMock)).toHaveLength(2));
    expect(networkRequests(fetchMock)[1]).toContain("dir=asc");
    expect(networkRequests(fetchMock)[1]).toContain("sort=vendor");
  });

  it("sorts the two numeric columns descending first and the four others ascending first", async () => {
    // `06-UI-SPEC.md` § 8's "most interesting first", asserted because the library's own
    // first-direction guess reads the first row's VALUE TYPE — which would make the
    // direction a property of the data rather than of the column.
    await renderPopulated();
    await userEvent.setup().click(screen.getByTestId("sort-channel"));
    await waitFor(() =>
      expect(screen.getByTestId("url-search").textContent).toBe("?sort=channel&k=ref-drive-2025-09-16"),
    );
    // `dir=desc` is the DEFAULT and therefore absent from the URL (D-82), which is why
    // the assertion is on the whole query string and not on a substring.
  });

  it("resets to page 1, so a new ordering does not open on page 7", async () => {
    await renderPopulated("/app/sessions/1/networks?page=7");
    await userEvent.setup().click(screen.getByTestId("sort-vendor"));
    await waitFor(() =>
      expect(screen.getByTestId("url-search").textContent).toBe(
        "?sort=vendor&dir=asc&k=ref-drive-2025-09-16",
      ),
    );
  });
});

/* ======================================= the ten-column / eight-default contract */

/*
 * 07.2 (A-07.2-1, A-07.2-8, D-159, D-160) and 07.3 (A-07.3-1, A-07.3-2, D-179, D-180):
 * the table defines ten columns and a fresh table shows eight, because PQ bits and
 * ≈ NIST level are hidden by default and State is visible. BUILD-SPEC 8.2's six keep
 * their relative order; PQC sits between Security and Power, and State between the PQC
 * block and Power.
 */
describe("the ten columns, eight shown by default (BUILD-SPEC 8.2 + A-07.2-1 + A-07.3-1)", () => {
  it("renders exactly these eight headers, in this order", async () => {
    const { container } = await renderPopulated();
    // An ORDERED array. A `toContain` per name would pass against every permutation,
    // and a permutation is the defect.
    expect(renderedHeaders(container)).toEqual([
      "SSID",
      "Vendor",
      "Channel",
      "Band",
      "Security",
      "PQC",
      "State",
      "Power",
    ]);
  });

  it("renders no ninth column by default, in the head or in a row", async () => {
    const { container } = await renderPopulated();
    expect(container.querySelectorAll(".network-table__th")).toHaveLength(8);
    expect(bodyRows(container)[0].children).toHaveLength(8);
  });

  it("puts the row header on the SSID cell and nowhere else", async () => {
    const { container } = await renderPopulated();
    const headers = bodyRows(container)[0].querySelectorAll('th[scope="row"]');
    expect(headers).toHaveLength(1);
    expect(headers[0].className).toContain("network-table__rowhead");
  });
});

/* ============================================ aria-sort, one and only one */

describe("the sorted-column indicator", () => {
  it("marks exactly one header sorted, and it is R-1's default on a clean URL", async () => {
    const { container } = await renderPopulated();
    const sorted = Array.from(
      container.querySelectorAll(".network-table__th"),
    ).filter((th) => th.getAttribute("aria-sort") !== "none");

    expect(sorted).toHaveLength(1);
    expect(sorted[0].getAttribute("data-sort-id")).toBe("best_power");
    expect(sorted[0].getAttribute("aria-sort")).toBe("descending");
  });

  it("follows the URL rather than any state of its own (D-82)", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?sort=channel&dir=asc",
    );
    const sorted = Array.from(
      container.querySelectorAll(".network-table__th"),
    ).filter((th) => th.getAttribute("aria-sort") !== "none");

    expect(sorted).toHaveLength(1);
    expect(sorted[0].getAttribute("data-sort-id")).toBe("channel");
    expect(sorted[0].getAttribute("aria-sort")).toBe("ascending");
  });
});

/* ======================================================= D-94 and T-06-46 */

describe("the view as the operator first receives it", () => {
  it("pairs the back link with `View route map` and `View PQC posture` in one row (D-185, A-07.4-3, 11 D-294)", async () => {
    const { container } = await renderPopulated("/app/sessions/3/networks");
    const anchors = Array.from(
      required(container, "network-table").querySelectorAll("a"),
    ).slice(0, 3);
    expect(anchors.map((a) => a.textContent)).toEqual([
      "← Back to sessions",
      "View route map",
      "View PQC posture",
    ]);
    expect(anchors.map((a) => a.getAttribute("href"))).toEqual([
      "/app/sessions",
      "/app/sessions/3/map?k=ref-drive-2025-09-16",
      "/app/sessions/3/pqc?k=ref-drive-2025-09-16",
    ]);
    for (const a of anchors) {
      expect(a.className).toBe("btn btn--secondary");
    }
    // One row element holds all three, so they wrap together rather than stacking apart.
    expect(anchors[0].parentElement).toBe(anchors[1].parentElement);
    expect(anchors[0].parentElement).toBe(anchors[2].parentElement);
    expect(anchors[0].parentElement?.className).toBe("network-table__links");
  });

  it("declares the link row as a wrapping flex row on the spacing scale", () => {
    const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
    const start = css.indexOf(".network-table__links {");
    expect(start).toBeGreaterThan(-1);
    const block = css.slice(start, css.indexOf("}", start));
    expect(block).toMatch(/display:\s*flex/);
    expect(block).toMatch(/flex-wrap:\s*wrap/);
    expect(block).toMatch(/gap:\s*var\(--space-md\)/);
  });

  it("leaves hide-self UNCHECKED on a clean URL (D-94)", async () => {
    await renderPopulated();
    // Read off the rendered checkbox, not off the state: 8 of ref-drive's 3,706 APs are the
    // operator's own kit, and a default-on filter means the first view of the table is
    // already silently incomplete.
    const box = screen.getByTestId("filter-hide-self-input") as HTMLInputElement;
    expect(box.checked).toBe(false);
  });

  it("names the session in the view header", async () => {
    await renderPopulated();
    const header = screen.getByTestId("network-table-header");
    expect(header.querySelector(".network-table__heading")?.textContent).toBe(
      cardHappy.name,
    );
  });

  it("carries data-bssid on every row and NOTHING ELSE (T-06-46)", async () => {
    const rows = rowsFor(PAGE_SIZE);
    const { container } = await renderPopulated(undefined, rows);
    const rendered = bodyRows(container);
    expect(rendered).toHaveLength(PAGE_SIZE);

    for (const [index, tr] of rendered.entries()) {
      // THE POSITIVE CONTROL for the same selector the absence claim uses. Without it
      // the loop below would pass against a `<tr>` carrying no attributes at all —
      // including against a table rendering nothing.
      expect(tr.getAttribute("data-bssid")).toBe(rows[index].bssid);
      // `est_lat`, `est_lon`, `est_method` and `err_m` arrive on every row. A leaked
      // estimate carries no position tier and no error radius with it, which is the one
      // thing this project exists to prevent.
      expect(Object.keys(tr.dataset)).toEqual(["bssid"]);
    }
  });

  it("serialises no row into any attribute anywhere in the table", async () => {
    const rows = rowsFor(PAGE_SIZE);
    const { container } = await renderPopulated(undefined, rows);
    // Scoped per attribute VALUE, never over the container's text: a whole-document text
    // assertion would be satisfied or broken by copy that has nothing to do with this.
    const leaked: string[] = [];
    for (const tr of bodyRows(container)) {
      for (const attribute of Array.from(tr.attributes)) {
        if (attribute.value.includes("est_lat") || attribute.value.includes("{")) {
          leaked.push(`${attribute.name}=${attribute.value}`);
        }
      }
    }
    expect(leaked).toEqual([]);
    // And the same positive control, so the emptiness above is a fact about the rows
    // rather than about an empty loop.
    expect(bodyRows(container)[0].getAttribute("data-bssid")).toBe(rows[0].bssid);
  });
});

/* ===========================================================================
 * THE FOUR ZERO AND FAILURE SURFACES, THE IN-FLIGHT BEHAVIOUR, AND ARM C.
 *
 * `06-UI-SPEC.md` § "Every State" A through F, plus R-2 — the fourth zero surface the
 * UI-SPEC raised and D-93 does not enumerate.
 *
 * **WHY C AND D ARE ASSERTED MUTUALLY EXCLUSIVE IN BOTH DIRECTIONS.** Four separate
 * "renders an empty-ish state" assertions are JOINTLY SATISFIED by a component that
 * renders the same state four times — the hazard shape this phase has measured twice
 * (06-04, 06-12). The exclusion is what separates them, so the C case asserts D's node
 * absent AND the D case asserts C's node absent, each scoped to that surface's own
 * `data-testid` and each with its positive control supplied by the other case in this
 * file. A one-directional pair would leave D's copy free to be C's, and D-93 arm 1's copy
 * is FALSE in state D: it would say the filters matched nothing where they matched 1,254
 * rows. That is R-2's entire content.
 *
 * **EVERY ERROR FIXTURE IS A MEASURED WIRE BODY, AND IT GOES THROUGH THE REAL CLIENT.**
 * The bodies below are 06-04's and 06-RESEARCH's, as the live server returned them. They
 * are handed to a stubbed `fetch` as `{ok: false, status, text}` and the REAL
 * `api/client.ts::refusalFrom` builds the `ApiError` — one step stronger than
 * constructing an `ApiError` by hand, because it also pins that this client parses those
 * bodies as refusals rather than as unreadable bytes. STATE.md's CR-01 was caused by a
 * fixture carrying a shape the real path never emits.
 *
 * **NO ASSERTION HERE READS `container.textContent`.** A table page is dense with prose
 * and figures; a document-wide text claim is satisfied or broken by copy that has nothing
 * to do with the surface under test — and every one of these four surfaces is English
 * prose that shares words with the other three.
 * =========================================================================== */

/* ----------------------------------------------- the measured refusal bodies */

/**
 * `GET /sessions/999999/networks` -> 404, exactly as `06-RESEARCH.md` line 386 recorded
 * it from the live server. `backend/app.py:516` is the source.
 */
const REFUSAL_404 = {
  error: "no session with id 999999 in this database",
  operand: "session_id",
  tier: 2,
};

/**
 * `GET /sessions/1/networks?sort=zz` -> 422, the body 06-04 pasted from the live server,
 * `accepted` array included.
 *
 * **Driven by `sort`, never by `security`.** 06-04 measured `security=bogus` and `band=6`
 * as `200` with `total: 0` — Pitfall 3. A 422 arm driven by a bad filter value would be
 * testing state C while claiming to test state E.
 */
const REFUSAL_422_SORT = {
  error: "unacceptable value for sort",
  tier: 2,
  operand: "sort",
  accepted: [
    "band",
    "best_power",
    "bssid",
    "channel",
    "essid",
    "first_seen",
    "last_seen",
    "security_class",
    "vendor",
  ],
};

/**
 * The D-78 structural failure, in the SHAPE `backend/app.py:126-139`'s `_error_body`
 * builds for `structural_failure_handler`: `{error, tier}`, no `operand`.
 *
 * The two messages differ on purpose and NEITHER is a measured string — ref-drive holds no
 * degenerate error-radius candidate set, so no `AmbiguousEstimateError` has ever been
 * observed over the wire. That is precisely why the blast-radius paragraph is not gated
 * on the message: there is no measured string to gate on, and inventing one here would
 * install a second, untested copy of the backend's exception taxonomy in a component.
 * The SHAPE is measured; the sentence is the server's to choose and to reword.
 */
const FAILURE_500_FIRST = {
  error: `ambiguous error radius for ap ${fixtureMac("33")} in session 1`,
  tier: 2,
};
const FAILURE_500_REWORDED = {
  error: "the position estimate for one access point could not be bounded",
  tier: 2,
};

/** § F's paragraph, retyped here on purpose: a reworded component reddens. */
const BLAST_RADIUS =
  "The server refused to build this page. Because the networks query derives an error " +
  "radius for every row it returns, a failure on a single access point refuses this " +
  "session's whole table — every page and every ordering — not only the row that " +
  "caused it. Retrying will not change the result.";

/* ------------------------------------------------------ the routing stub */

interface StubResponse {
  status: number;
  body: unknown;
}

/** A `Response`-shaped object carrying enough for `getJson` and `refusalFrom`. */
function respond(stub: StubResponse) {
  return {
    ok: stub.status >= 200 && stub.status < 300,
    status: stub.status,
    json: async () => stub.body,
    // `refusalFrom` reads `text()` and parses it itself, so the fixture travels as bytes.
    text: async () => JSON.stringify(stub.body),
  };
}

/** The happy session read, used by every arm that is not testing the 404. */
/** 07.3: the server always sends `track_states` beside `card` (07.3-05). */
const SESSION_OK: StubResponse = {
  status: 200,
  body: { card: cardHappy, track_states: trackStatesOne },
};

/**
 * Stub `fetch`, routing by path, with the networks arm answered from a QUEUE.
 *
 * A queue rather than one value because § B needs the first page to land and the second
 * to stay in flight; the last entry is reused once the queue runs down, so a single-entry
 * queue behaves like a constant.
 */
function stubStates(opts: {
  session?: StubResponse;
  networks: StubResponse[];
  hangAfter?: number;
  /**
   * Hold the SESSION read open until the returned `releaseSession` is called (CR-02).
   *
   * The two reads are independent requests issued in the same tick, so which one settles
   * first is a race — and the window in which the networks page has landed and the
   * session card has not is the window CR-02 lived in. `hangAfter` cannot express it: it
   * suspends the NETWORKS arm, which is the opposite order.
   */
  deferSession?: boolean;
}) {
  let served = 0;
  let release: () => void = () => {};
  const sessionGate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
    if (PAGE_PATH.test(path)) {
      const index = served;
      served += 1;
      if (opts.hangAfter !== undefined && index >= opts.hangAfter) {
        return await new Promise<ReturnType<typeof respond>>(() => {});
      }
      return respond(opts.networks[Math.min(index, opts.networks.length - 1)]);
    }
    if (opts.deferSession === true) await sessionGate;
    return respond(opts.session ?? SESSION_OK);
  });
  vi.stubGlobal("fetch", fetchMock);
  return Object.assign(fetchMock, { releaseSession: release });
}

/** A 200 page. `offset`/`limit` are the wire's, and the route reads the page from them. */
function page(opts: {
  rows: NetworkRow[];
  total: number;
  limit?: number;
  offset?: number;
  pqcSafeAllowlistSize?: number;
}): StubResponse {
  return {
    status: 200,
    body: pageOf(opts.rows, {
      total: opts.total,
      limit: opts.limit ?? PAGE_SIZE,
      offset: opts.offset ?? 0,
      pqcSafeAllowlistSize: opts.pqcSafeAllowlistSize,
    }),
  };
}

/* ------------------------------------------------- scoped node accessors
 * Every absence assertion below addresses ONE of these, and every one of them has a
 * positive assertion somewhere in this file. A plain attribute selector plus
 * `firstElementChild`, never a `>` combinator: these cases render the route several
 * times in one file, and the child-combinator form returns the node for the FIRST render
 * and `null` for every later one.
 */

function node(container: HTMLElement, testid: string): HTMLElement | null {
  return container.querySelector(`[data-testid="${testid}"]`);
}

function required(container: HTMLElement, testid: string): HTMLElement {
  const found = node(container, testid);
  expect(found, `[data-testid="${testid}"] is not mounted`).not.toBeNull();
  return found as HTMLElement;
}

/** The heading of whichever zero surface is mounted, scoped to that surface's node. */
function zeroHeading(container: HTMLElement, testid: string): string {
  return (
    required(container, testid).querySelector(".empty-state__heading")
      ?.textContent ?? ""
  );
}

function zeroBody(container: HTMLElement, testid: string): string {
  return (
    required(container, testid).querySelector(".empty-state__body")?.textContent ??
    ""
  );
}

/** The retry button, by the same query in every arm that claims one is absent. */
function retryButton(panel: HTMLElement): HTMLElement | null {
  return (
    Array.from(panel.querySelectorAll("button")).find(
      (button) => (button.textContent ?? "").trim() === "Try again",
    ) ?? null
  );
}

/** Every button label inside a node, for a scoped presence claim. */
function buttonLabels(scope: HTMLElement): string[] {
  return Array.from(scope.querySelectorAll("button")).map((button) =>
    (button.textContent ?? "").trim(),
  );
}

/* ============================================================== state A */

describe("state A — first load (Pitfall 7)", () => {
  it("draws the row skeleton while the first page is in flight, and keeps the filter bar live", async () => {
    stubStates({ networks: [], hangAfter: 0 });
    const { container } = renderTable();

    // THE POSITIVE CONTROL for the `skeleton` selector state B asserts absent.
    const skeleton = await waitFor(() => required(container, "skeleton"));
    expect(skeleton.getAttribute("aria-label")).toBe("Loading networks");
    expect(skeleton.className).toContain("skeleton--rows");

    // Filtering during the first load is legitimate, so the bar is mounted and enabled.
    required(container, "filter-bar");
    const search = required(container, "filter-search") as HTMLInputElement;
    expect(search.disabled).toBe(false);
  });
});

/* ============================================================== state B */

describe("state B — a page in flight never blanks the table (Pitfall 7)", () => {
  it("dims the tbody, leaves the rows mounted, renders NO skeleton, and does not move the readout", async () => {
    stubStates({
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
      // The first page lands; the second stays in flight for the rest of this test.
      hangAfter: 1,
    });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    const readoutBefore = required(container, "pager-readout").textContent;
    expect(readoutBefore, "the readout is empty, so 'unchanged' would prove nothing").toBe(
      "1–50 of 3,706",
    );

    await userEvent.setup().click(required(container, "pager-next"));

    const body = await waitFor(() => {
      const tbody = required(container, "network-rows");
      expect(tbody.getAttribute("aria-busy")).toBe("true");
      return tbody;
    });
    expect(body.className).toContain("network-table__body--stale");
    // The outgoing rows are still on screen.
    expect(body.children).toHaveLength(PAGE_SIZE);

    // THE DEFECT THIS EXISTS FOR: a refetch that renders the skeleton blanks the table on
    // every page click, at the exact moment the operator is reading it. Scoped to the
    // same selector state A asserts present.
    expect(node(container, "skeleton")).toBeNull();

    // § B: the readout does not change until the new page LANDS. A readout reading
    // `51–100` over rows still reading `1–50` is the table asserting something it has not
    // been told.
    expect(required(container, "pager-readout").textContent).toBe(readoutBefore);
  });
});

/* ============================================================== state C */

describe("state C — the filters match nothing (D-93 arm 1)", () => {
  const url = "/app/sessions/1/networks?q=cafe&security=open";

  async function renderNoMatch() {
    stubStates({ networks: [page({ rows: [], total: 0 })] });
    const view = renderTable(url);
    await waitFor(() => required(view.container, "zero-no-match"));
    return view;
  }

  it("names the active filters and offers a way out", async () => {
    const { container } = await renderNoMatch();
    expect(zeroHeading(container, "zero-no-match")).toBe(
      "No networks match these filters",
    );
    // The body embeds the clause from the ONE filter-clause builder, and the session's
    // own population beside it, so the zero is legible rather than merely stated.
    expect(zeroBody(container, "zero-no-match")).toBe(
      'This session holds 3,706 networks. None of them match Search "cafe" · Security = Open. ' +
        "Clear the filters to see the full table.",
    );
    expect(buttonLabels(required(container, "zero-no-match"))).toEqual([
      "Clear filters",
    ]);
  });

  it("wears NO error chrome — this is a 200, not a refusal (D-54 / D-71)", async () => {
    const { container } = await renderNoMatch();
    // Both absences are scoped to selectors the E and F cases below assert PRESENT, so
    // neither is a dead selector.
    expect(node(container, "error-panel")).toBeNull();
    expect(container.querySelector('[role="alert"]')).toBeNull();
    // Non-empty subject: the surface really is mounted, so the absences are facts about
    // its chrome and not about an empty container.
    expect(zeroHeading(container, "zero-no-match")).not.toBe("");
  });

  it("is NOT state D — the past-the-end surface is absent (R-2, one direction)", async () => {
    const { container } = await renderNoMatch();
    // Scoped to D's own node, whose positive control is the state-D case in this file.
    expect(node(container, "zero-past-end")).toBeNull();
    expect(zeroHeading(container, "zero-no-match")).toBe(
      "No networks match these filters",
    );
  });

  it("clears the four filters and keeps the ordering the operator chose", async () => {
    const { container } = await renderNoMatch();
    // Positive control: the box really does open on the URL's own term, so the absence
    // asserted after the click is a fact about the resync and not about an empty field.
    expect((required(container, "filter-search") as HTMLInputElement).value).toBe(
      "cafe",
    );

    await userEvent
      .setup()
      .click(
        required(container, "zero-no-match").querySelector(
          "button",
        ) as HTMLElement,
      );
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?k=ref-drive-2025-09-16"),
    );

    // CR-01. The URL alone is not the claim: this button is the ZERO surface's duplicate
    // of `FilterBar`'s own clear, and it cannot reach `FilterBar`'s `typed`. Asserting
    // only the query string passes against a search box still reading `cafe` over an
    // unfiltered table, with the active-filter line -- the one surface that would have
    // said the term was inert -- unmounted by the same click.
    await waitFor(() =>
      expect((required(container, "filter-search") as HTMLInputElement).value).toBe(
        "",
      ),
    );
  });
});

/* ============================================================= state C1 */

describe("state C1 — the session holds no networks at all (F-UAT-1)", () => {
  /**
   * The state UAT drove in a real browser: `uat.db` session 2 holds **0** APs, so
   * `total === 0` with NO filter active. § C's copy was rendered there and said, on screen,
   * "None of them match No filters active. Clear the filters to see the full table." —
   * ungrammatical, because a filter STATUS was substituted where a filter DESCRIPTION
   * belongs, and offering a control with no effect.
   *
   * The session card must carry `aps: 0` as well as the page carrying `total: 0`. They are
   * INDEPENDENT reads (CR-02), and a fixture that zeroed only the page would leave the body
   * reading "holds 3,706 networks" — a shape the ingest path never produces.
   */
  const SESSION_EMPTY: StubResponse = {
    status: 200,
    body: { card: { ...cardHappy, aps: 0 } },
  };

  async function renderEmptySession(url = "/app/sessions/2/networks") {
    stubStates({ session: SESSION_EMPTY, networks: [page({ rows: [], total: 0 })] });
    const view = renderTable(url);
    await waitFor(() => required(view.container, "zero-empty-session"));
    return view;
  }

  it("says what is true about the session and says nothing about filters", async () => {
    const { container } = await renderEmptySession();
    expect(zeroHeading(container, "zero-empty-session")).toBe(
      "This session holds no networks",
    );
    // The measured defect fragments, asserted absent against the surface that produced
    // them, and asserted BEFORE the body equality on purpose: placed after it, the equality
    // reddens first under the reintroduce-the-defect mutation and these two never execute --
    // present in the file, proven by nothing. Scoped to a mounted, non-empty node (the
    // heading above is its positive control), so these are claims about the copy and not
    // about an empty container.
    expect(required(container, "zero-empty-session").textContent).not.toContain(
      "No filters active",
    );
    expect(required(container, "zero-empty-session").textContent).not.toContain(
      "None of them match",
    );
    expect(zeroBody(container, "zero-empty-session")).toBe(
      "Nothing was captured in this session, so there is nothing to filter or sort.",
    );
  });

  it("offers NO action — there is nothing to clear and nothing to reset (D-14)", async () => {
    const { container } = await renderEmptySession();
    // `buttonLabels` is the same accessor states C and D use to assert their one button
    // PRESENT, so the empty array is a discriminating claim rather than a dead selector.
    expect(buttonLabels(required(container, "zero-empty-session"))).toEqual([]);
  });

  it("is NOT state C and NOT state D — both other zero surfaces are absent", async () => {
    const { container } = await renderEmptySession();
    // Scoped to each surface's own node; each has its positive control in this file.
    expect(node(container, "zero-no-match")).toBeNull();
    expect(node(container, "zero-past-end")).toBeNull();
    expect(zeroHeading(container, "zero-empty-session")).not.toBe("");
  });

  it("is absent whenever a filter IS active — the other direction (06-14's rule)", async () => {
    // A one-directional exclusivity assertion was a plan-check warning in Phase 6 and was
    // fixed there for arms C and D. Same session, same zero page, one filter added: § C
    // must come back and C1 must not be mounted.
    stubStates({ session: SESSION_EMPTY, networks: [page({ rows: [], total: 0 })] });
    const { container } = renderTable("/app/sessions/2/networks?q=cafe");
    await waitFor(() => required(container, "zero-no-match"));
    expect(node(container, "zero-empty-session")).toBeNull();
    // And § C's copy is byte-unchanged over a 0-AP session: the clause is the filter
    // DESCRIPTION the one builder produces, never the `No filters active` status.
    expect(zeroBody(container, "zero-no-match")).toBe(
      'This session holds 0 networks. None of them match Search "cafe". ' +
        "Clear the filters to see the full table.",
    );
  });

  it("announces `0 networks`, not the degenerate `1–0 of 0` (F-UAT-1's second half, D-312)", async () => {
    const { container } = await renderEmptySession();
    // The visible pager strip is hidden at zero rows, which is why `06-REVIEW.md` recorded
    // this range as unreachable. The clip-hidden live region is NOT gated on the row count
    // and reads the same builder, so the announcement is the surviving consumer — and the
    // one a sighted reviewer never sees.
    expect(node(container, "pager-readout")).toBeNull();
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-312, A-11-3): the
    // unfiltered empty session announces `0 networks`, no longer `0 of 0`.
    expect(required(container, "table-announce").textContent).toBe("0 networks");
    expect(zeroHeading(container, "zero-empty-session")).toBe("This session holds no networks");
    expect(buttonLabels(required(container, "zero-empty-session"))).toEqual([]);
  });
});

/* ======================================================= WR-03: the pager's ACTION */

describe("WR-03 — two page clicks inside one request window advance two pages", () => {
  /**
   * `Pager.test.tsx` pins the ARITHMETIC (step from `requestedPage`, not from the landed
   * page). This row pins the WIRING, and it exists because the wiring was pinned by
   * nothing: reverting the route to `requestedPage={figures.page}` left the whole suite at
   * 351 passed. A prop threaded correctly in one file and handed the wrong value in
   * another is green everywhere and broken on screen.
   *
   * `hangAfter: 1` holds every request after the first, so `keepPreviousData` keeps page
   * 1's rows mounted and `figures.page` stays 1 — which is the whole in-flight window the
   * defect lived in, reproduced deterministically rather than by racing a double-click.
   */
  it("reaches page 3 from page 1, with the readout still describing the landed page", async () => {
    stubStates({
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
      hangAfter: 1,
    });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    const user = userEvent.setup();
    const next = () => required(container, "pager-next");
    const url = () => required(container, "url-search").textContent;

    await user.click(next());
    await waitFor(() => expect(url()).toBe("?page=2&k=ref-drive-2025-09-16"));

    // § B holds throughout: the rows and the readout are still page 1's, because page 2
    // never landed. This is the state in which the second click used to be swallowed.
    expect(required(container, "pager-readout").textContent).toBe("1–50 of 3,706");

    await user.click(next());
    // 3. Emitting 2 again means one advance for two clicks, plus a DUPLICATE history
    // entry — so the operator's first press of Back appears to do nothing.
    await waitFor(() => expect(url()).toBe("?page=3&k=ref-drive-2025-09-16"));
  });
});

/* ==================================================== CR-02: the session total */

describe("CR-02 — an unmeasured session population is never rendered as a zero", () => {
  /**
   * `figures.sessionTotal` used to read `session.data?.card.aps ?? 0`, and `figures` was
   * built the moment the NETWORKS query landed. The session read is an independent
   * request, so in the window between the two the view asserted, as a measured fact and
   * in three places, that a session holding 3,706 networks held none:
   *
   *   - § C's body   — "This session holds 0 networks. None of them match …"
   *   - the caption  — "… 3,706 matching, 0 in session"
   *   - the `role="status"` live region — announced aloud as "… · 0 in session"
   *
   * D-55 forbids that coalesce by name (`api/types.ts`: "Unknown is `null`, never `0`"),
   * and `columns.tsx` refuses the identical shortcut for `best_power` two files away. The
   * defect was a RACE, which makes it intermittent rather than absent — and `session.data`
   * is also undefined for the whole first paint of every load of this route.
   *
   * These rows drive the race deterministically: the networks page is answered at once and
   * the session read is held open.
   */
  const url = "/app/sessions/1/networks?q=cafe&security=open";

  it("renders no figure at all while the session read is still in flight", async () => {
    const fetchMock = stubStates({
      networks: [page({ rows: [], total: 0 })],
      deferSession: true,
    });
    const { container } = renderTable(url);

    // The networks read really did land, or every absence below is a fact about a
    // component that has not finished its first paint. Two requests were issued and the
    // networks one was answered.
    // `networkRequests` is typed against `stubFetch`'s narrower mock, not this one, so the
    // paths are read here directly rather than through a cast that would hide a drift.
    await waitFor(() =>
      expect(
        fetchMock.mock.calls
          .map((call) => call[0])
          .filter((path) => PAGE_PATH.test(path)).length,
      ).toBeGreaterThan(0),
    );
    await waitFor(() => expect(node(container, "filter-bar")).not.toBeNull());

    // THE DEFECT, by its exact words, first: this is the sentence the old code put on
    // screen for a session holding 3,706 networks.
    expect(container.textContent).not.toContain("This session holds 0 networks");
    expect(container.textContent).not.toContain("0 in session");
    // And the surface that carried it does not mount at all, because § C's copy is a
    // claim about a population that has not been measured.
    expect(node(container, "zero-no-match")).toBeNull();
    // Scoped to the two other consumers of the same figure, both of which are the whole
    // node's text, so neither claim is satisfied by a mis-scoped selector.
    expect(node(container, "table-caption")).toBeNull();
    expect(required(container, "table-announce").textContent).toBe("");

    // Then the card lands and the surface appears, with the real population.
    fetchMock.releaseSession();
    await waitFor(() => required(container, "zero-no-match"));
    expect(zeroBody(container, "zero-no-match")).toBe(
      'This session holds 3,706 networks. None of them match Search "cafe" · Security = Open. ' +
        "Clear the filters to see the full table.",
    );
  });

  it("holds the caption and the live region back too, then gives them the real figure", async () => {
    const fetchMock = stubStates({
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
      deferSession: true,
    });
    const { container } = renderTable();

    // The rows are ON SCREEN while the session card is not — which is exactly the state
    // the old code reported as `0 in session`.
    await waitFor(() => required(container, "network-rows"));
    expect(node(container, "table-caption")).toBeNull();
    expect(required(container, "table-announce").textContent).toBe("");

    fetchMock.releaseSession();
    await waitFor(() =>
      expect(required(container, "table-announce").textContent).not.toBe(""),
    );
    expect(required(container, "table-caption").textContent).toBe(
      "Networks in ref-drive. No filters active. Showing rows 1 to 50 of 3,706 matching, 3,706 in session.",
    );
    // IN-04, closed by the same gate: the caption can no longer be built with an empty
    // session name, so `Networks in . No filters active. …` is unreachable.
    expect(required(container, "table-caption").textContent).not.toContain(
      "Networks in .",
    );
  });
});

/* ============================================================== state D */

describe("state D — a page past the end (R-2, the fourth surface)", () => {
  // Reachable because D-82 puts `page` in an editable URL. `offset` 1950 at `limit` 50 is
  // page 40, and the route reads the page from the wire rather than from the URL.
  const url = "/app/sessions/1/networks?page=40";

  async function renderPastTheEnd() {
    stubStates({
      networks: [page({ rows: [], total: 1254, limit: 50, offset: 1950 })],
    });
    const view = renderTable(url);
    await waitFor(() => required(view.container, "zero-past-end"));
    return view;
  }

  it("says where the operator is standing, and names the MATCH count rather than zero", async () => {
    const { container } = await renderPastTheEnd();
    expect(zeroHeading(container, "zero-past-end")).toBe(
      "Page 40 is past the end of this result",
    );
    expect(zeroBody(container, "zero-past-end")).toBe(
      "1,254 networks match these filters, which is 26 pages at 50 rows per page.",
    );
    expect(buttonLabels(required(container, "zero-past-end"))).toEqual([
      "Go to the last page",
    ]);
  });

  it("is NOT state C — the no-match surface is absent (R-2, the other direction)", async () => {
    const { container } = await renderPastTheEnd();
    // THE ASSERTION R-2 EXISTS FOR. D-93 arm 1's copy is FALSE here: the filters matched
    // 1,254 rows and the operator is simply past the last one. Scoped to C's own node,
    // whose positive control is the state-C case above.
    expect(node(container, "zero-no-match")).toBeNull();
    expect(zeroHeading(container, "zero-past-end")).not.toBe("");
  });

  it("sends the operator to the last page that exists", async () => {
    const { container } = await renderPastTheEnd();
    await userEvent
      .setup()
      .click(
        required(container, "zero-past-end").querySelector("button") as HTMLElement,
      );
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?page=26&k=ref-drive-2025-09-16"),
    );
  });
});

/* ============================================================ state E 404 */

describe("state E — the session read refused with a 404 (D-93 arm 2, D-17)", () => {
  async function render404() {
    stubStates({
      session: { status: 404, body: REFUSAL_404 },
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
    });
    const view = renderTable("/app/sessions/999999/networks");
    await waitFor(() => required(view.container, "error-panel"));
    return view;
  }

  it("renders the server's own sentence, its operand and its tier, verbatim", async () => {
    const { container } = await render404();
    expect(required(container, "error-panel-message").textContent).toBe(
      REFUSAL_404.error,
    );
    expect(required(container, "error-panel-operand").textContent).toBe(
      "operand: session_id",
    );
    expect(required(container, "error-panel-heading").textContent).toContain(
      "Refused · 404 · tier: 2",
    );
  });

  it("offers NO retry — the identical request cannot succeed", async () => {
    const { container } = await render404();
    const panel = required(container, "error-panel");
    // Scoped to the same query the positive control below uses.
    expect(retryButton(panel)).toBeNull();
    // And the affordance that CAN change the outcome is there instead.
    expect(
      Array.from(
        required(container, "network-refused").querySelectorAll("a"),
      ).map((a) => a.textContent),
    ).toEqual(["← Back to sessions"]);
  });

  it("refuses the WHOLE view — no filter bar, no table, no pager", async () => {
    const { container } = await render404();
    // There is nothing to filter and nothing to page. Each absence is scoped to that
    // component's own testid, and each of the three is asserted PRESENT elsewhere in this
    // file (state A for the filter bar, Arm A2 for the rows, state B for the pager).
    expect(node(container, "filter-bar")).toBeNull();
    expect(node(container, "network-panel")).toBeNull();
    expect(node(container, "network-rows")).toBeNull();
    expect(node(container, "pager")).toBeNull();
    // Non-empty subject.
    expect(required(container, "error-panel-message").textContent).not.toBe("");
  });
});

/* ------------------------------ the positive control for `retryButton` ------
 * Without this, every "no retry button" assertion above and below would pass against a
 * selector that matches nothing anywhere — the vacuity shape this phase has measured
 * repeatedly. `ErrorPanel` is rendered directly, WITH an `onRetry`, and the same helper
 * must find the button.
 */
describe("the retry-button selector itself", () => {
  it("finds the button when ErrorPanel is given an onRetry", async () => {
    const { ErrorPanel } = await import("../components/ErrorPanel.tsx");
    const { container } = render(
      <ErrorPanel
        status={422}
        refusal={{ error: "unacceptable value for sort", tier: 2 }}
        onRetry={() => {}}
      />,
    );
    const found = retryButton(required(container, "error-panel"));
    expect(found, "the retry selector matches nothing — every absence claim is vacuous")
      .not.toBeNull();
  });
});

/* ============================================================ state E 422 */

describe("state E — the networks read refused with a 422 (D-93 arm 2)", () => {
  // Driven by `sort=essidd`. NEVER by a bad `security`, which 06-04 measured as 200/0.
  const url = "/app/sessions/1/networks?sort=essidd";

  async function render422() {
    stubStates({ networks: [{ status: 422, body: REFUSAL_422_SORT }] });
    const view = renderTable(url);
    await waitFor(() => required(view.container, "error-panel"));
    return view;
  }

  it("replaces the table panel and KEEPS the header and the filter bar", async () => {
    const { container } = await render422();
    // There is still something to filter, and the operator still needs to know which
    // session they are looking at.
    required(container, "network-table-header");
    required(container, "filter-bar");
    expect(node(container, "network-panel")).toBeNull();
    expect(node(container, "network-rows")).toBeNull();
  });

  it("names the refused parameter in the server's words, with one button that fixes it", async () => {
    const { container } = await render422();
    expect(required(container, "error-panel-message").textContent).toBe(
      REFUSAL_422_SORT.error,
    );
    expect(required(container, "error-panel-operand").textContent).toBe(
      "operand: sort",
    );
    expect(retryButton(required(container, "error-panel"))).toBeNull();
    expect(buttonLabels(required(container, "network-refused"))).toEqual([
      "Reset table settings",
    ]);
  });

  it("resets the URL to the defaults, which is a request the server has never refused", async () => {
    const { container } = await render422();
    expect(required(container, "url-search").textContent).toBe("?sort=essidd");
    await userEvent.setup().click(
      Array.from(
        required(container, "network-refused").querySelectorAll("button"),
      )[0],
    );
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?k=ref-drive-2025-09-16"),
    );
  });
});

/* ============================================================== state F */

describe("state F — the D-78 whole-view 500 (D-93 arm 3)", () => {
  async function render500(body: unknown) {
    stubStates({ networks: [{ status: 500, body }] });
    const view = renderTable();
    await waitFor(() => required(view.container, "blast-radius"));
    return view;
  }

  it("adds this view's paragraph BENEATH the server's sentence, and offers no retry", async () => {
    const { container } = await render500(FAILURE_500_FIRST);
    // D-17 is intact: the server's sentence is still there, verbatim, above.
    expect(required(container, "error-panel-message").textContent).toBe(
      FAILURE_500_FIRST.error,
    );
    expect(required(container, "blast-radius").textContent).toBe(BLAST_RADIUS);
    expect(retryButton(required(container, "error-panel"))).toBeNull();
    expect(
      Array.from(
        required(container, "network-refused").querySelectorAll("a"),
      ).map((a) => a.textContent),
    ).toEqual(["← Back to sessions"]);
    // No `Reset table settings` here: the parameters are fine and resetting them would
    // send the operator round a loop that cannot end.
    expect(buttonLabels(required(container, "network-refused"))).toEqual([]);
  });

  it("shows the SAME paragraph for a differently-worded 500 (T-06-53)", async () => {
    const { container } = await render500(FAILURE_500_REWORDED);
    // THE DISCRIMINATOR. A paragraph gated on `AmbiguousEstimate` appearing in the
    // server's string renders nothing at all here, and `blast-radius` never mounts.
    expect(required(container, "error-panel-message").textContent).toBe(
      FAILURE_500_REWORDED.error,
    );
    expect(required(container, "blast-radius").textContent).toBe(BLAST_RADIUS);
    // And the two messages really were different, or this proves nothing.
    expect(FAILURE_500_REWORDED.error).not.toBe(FAILURE_500_FIRST.error);
  });
});

/* ================================================ the accessibility scaffolding */

describe("what a screen-reader user is told", () => {
  it("carries the orientation in a clip-hidden caption", async () => {
    stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    const caption = required(container, "table-caption");
    expect(caption.tagName).toBe("CAPTION");
    // Clipped, NOT `display: none` — a hidden caption is removed from the accessibility
    // tree and would carry nothing at all. jsdom loads no stylesheet, so the CLASS is the
    // assertable artefact (the shared `.visually-hidden` utility in `global.css`).
    expect(caption.className).toContain("visually-hidden");
    expect(caption.textContent).toBe(
      "Networks in ref-drive. No filters active. Showing rows 1 to 50 of 3,706 matching, 3,706 in session.",
    );
  });

  it("announces the settled position from a SEPARATE node, not from the visible readout", async () => {
    stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    const announce = required(container, "table-announce");
    expect(announce.getAttribute("role")).toBe("status");
    expect(announce.getAttribute("aria-live")).toBe("polite");
    expect(announce.className).toContain("visually-hidden");
    expect(announce.textContent).toBe("1–50 of 3,706");

    // WR-04: it must be its OWN node. Putting these attributes on the visible readout
    // read a running number aloud several times a second.
    const readout = required(container, "pager-readout");
    expect(announce).not.toBe(readout);
    expect(readout.getAttribute("aria-live")).toBeNull();
    // Same words, one source (`Pager.readoutText`), so the two can never disagree.
    expect(announce.textContent).toBe(readout.textContent);
  });
});

/* ============================================================== TBL-06 Arm C
 * ===========================================================================
 * **A JSDOM RENDER PROXY, AND THAT IS ALL IT IS.** jsdom does no layout, no paint and no
 * style resolution, so a jsdom millisecond is not a browser millisecond. This arm cannot
 * tell a fast table from a slow one on a real screen; what it can do is fail if someone
 * makes the render pathologically expensive — an O(n²) pass over the page, a per-row
 * `getBoundingClientRect`, a re-sort inside the row loop.
 *
 * **It also cannot tell a server-driven table from a client-side one.** A client table
 * holding all 3,706 rows and rendering 200 would time identically. That discrimination is
 * Arm A's, structurally, at the top of this file. The four arms and what each is worth are
 * set out in `06-14-SUMMARY.md`; no single one of them carries TBL-06.
 *
 * **THE ANTI-VACUITY ASSERTIONS COME FIRST, BEFORE ANY CLOCK IS READ.** A budget that
 * passes over an empty table is the vacuity shape 06-04's Arm B was built to avoid, and it
 * is trivially reachable here: a render that throws away its rows is the FASTEST render
 * there is.
 * =========================================================================== */

/** The Arm C page size. `MAX_PAGE_SIZE`, so this is the largest page the API will serve. */
const ARM_C_ROWS = 200;

/**
 * The cell arithmetic, written out because the plan's stated figure needed adjusting.
 *
 * Eight default columns x 200 rows is 1,600 cells (07.2: six until PQC joined the
 * default, A-07.2-8; 07.3: seven until State joined it, A-07.3-1) — but one cell per row
 * is a `<th scope="row">` (the SSID column, plan 06-10's `meta.rowHeader`), so the `<td>`
 * count is 200 x 7 and the `<th>` count is 200. Both are asserted; 1,400 + 200 = 1,600
 * and a missing column would move one of them.
 */
const ARM_C_TDS = ARM_C_ROWS * 7;

/**
 * The render budget.
 *
 * **MEASURED FIRST, then multiplied (D-690, re-measured 2026-10-29, budget temporarily 0).**
 * Eight figures: isolated `-t` 69.6 / 69.4 / 64.5 / 65.3 / 66.2 ms, full-file 54.5 / 59.7 ms,
 * whole frontend suite (parallel workers) 142.7 ms. Worst 142.7 ms, median 65.75 ms. The
 * budget is **710 ms**: 5x the worst of eight, rounded (D-690, replacing the 07-09 5x-median
 * rule). 1-minute load average 3.35 before the batch, 4.0 to 4.7 during the isolated and
 * full-file runs, 4.12 at the start of the suite run and 17.94 at its end.
 *
 * **The 2x worst/median check (D-690) was waived by the operator on 2026-10-29.** The suite
 * figure is 2.17x the median, and it reproduced (144.0 ms in an earlier batch). A diagnostic
 * suite run with `--maxWorkers=1` (load 1.67 at start, 2.40 at end) measured 53.7 ms, below
 * the isolated median, so the excess is parallel-worker contention, not a render defect.
 *
 * **Why the isolated median rose from 07-09's 39.5 to 43.9 ms (WR-01, 28-REVIEW).**
 * Re-measured 2026-10-31, isolated `-t`, eight runs each, 1-minute load average 3.8 to 5.0:
 * HEAD measured a median of 66.45 ms (worst 78.1 ms), and the 07-09 commit 38e34c05, checked
 * out and run the same day, 51.65 ms (worst 52.3 ms). The 07-09 code itself now measures
 * about 20% above its own 07-09 figures, so part of the rise is the machine. The rest, 29%
 * (51.65 to 66.45 ms), is code, and it is in line with the default table growing from six
 * columns to eight (1,200 to 1,600 cells, 33% more). No vitest, jsdom, React or TanStack
 * version changed in the lockfile since 07-09.
 *
 * **Why it is not tighter.** STATE.md records four gates that failed against CORRECT code,
 * and a wall-clock budget on a shared machine is the classic instance: a CI box under load,
 * a laptop throttling, another vitest file's teardown in the same process. A budget that
 * reddens against correct code pressures the next person into damaging working code to
 * satisfy it. 5x leaves room for that and still catches the defect class this exists for —
 * an O(n²) pass over 200 rows is not 5x slower, it is orders of magnitude slower.
 *
 * **AND IT IS A JSDOM PROXY, NOT A BROWSER MEASUREMENT.** jsdom does no layout, no paint
 * and no style resolution. Arm D — a person, on a real ref-drive database, in a real browser —
 * is the only arm that can speak to what "perceptible" means, and it lives in `06-UAT.md`.
 */
const ARM_C_BUDGET_MS = 710;

/** The Arm C harness: one `QueryClient`, so a second render reads the cache and no wire. */
function renderWithClient(client: QueryClient, url: string) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[url]}>
        <Routes>
          <Route path="/sessions/:id/networks" element={<NetworkTable />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TBL-06 Arm C — the 200-row render, as a jsdom proxy", () => {
  it("renders 200 rows and all 1,600 cells, and only then reads the clock", async () => {
    const url = "/app/sessions/1/networks?size=200";
    // Distinct BSSIDs, so the row count cannot be satisfied by React collapsing duplicate
    // keys — 200 rows keyed identically would render as far fewer.
    const rows = rowsFor(ARM_C_ROWS);
    expect(new Set(rows.map((row) => row.bssid)).size).toBe(ARM_C_ROWS);

    stubStates({
      networks: [page({ rows, total: POPULATION, limit: ARM_C_ROWS, offset: 0 })],
    });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    // Warm the cache and throw the result away, so the MEASURED render below is a render
    // and not a round trip through a stubbed promise.
    //
    // NO ARTIFICIAL DELAY IS INTRODUCED ANYWHERE IN THIS BLOCK -- no deferred callback, no
    // padded wait, no clock advance. The three token names a grep would look for are
    // deliberately not written here, following `api/client.ts` and `ErrorPanel.tsx`: the
    // prose documenting a rule must not trip the check enforcing it, which is this phase's
    // dominant failure mode and which this very criterion hit on its first draft.
    const warm = renderWithClient(client, url);
    await waitFor(() => required(warm.container, "network-rows"));
    warm.unmount();

    // `render` is synchronous and the page is already in the cache, so the whole 200-row
    // table exists by the time this returns.
    const started = performance.now();
    const { container } = renderWithClient(client, url);
    const elapsed = performance.now() - started;

    // ---- ANTI-VACUITY, BEFORE THE CLOCK IS CONSULTED ----
    const body = required(container, "network-rows");
    expect(body.querySelectorAll("tr")).toHaveLength(ARM_C_ROWS);
    expect(body.querySelectorAll('th[scope="row"]')).toHaveLength(ARM_C_ROWS);
    expect(body.querySelectorAll("td")).toHaveLength(ARM_C_TDS);

    // ---- and only now the proxy ----
    expect(
      elapsed,
      `the 200-row render took ${elapsed.toFixed(1)} ms against a ${ARM_C_BUDGET_MS} ms jsdom-proxy budget`,
    ).toBeLessThan(ARM_C_BUDGET_MS);
  });
});

/* ============================================ 06.1: column visibility from the URL */

/** The ordered `data-column` ids of the `<colgroup>`'s `<col>`s. */
function colIds(container: HTMLElement): (string | null)[] {
  return Array.from(container.querySelectorAll("col[data-column]")).map((col) =>
    col.getAttribute("data-column"),
  );
}

/** The ordered `data-sort-id` ids of the rendered header cells. */
function headerIds(container: HTMLElement): (string | null)[] {
  return Array.from(container.querySelectorAll(".network-table__th")).map((th) =>
    th.getAttribute("data-sort-id"),
  );
}

/**
 * A fresh table's eight visible ids (07.2 D-159, D-160: PQ bits and ≈ NIST level hidden;
 * 07.3 D-180: State shown).
 */
const DEFAULT_IDS = [
  "essid",
  "vendor",
  "channel",
  "band",
  "security_class",
  "pqc",
  "state",
  "best_power",
];

describe("column visibility from the URL (TBL-07, D-98, F-3)", () => {
  it("?hide=channel drops the Channel header, every Channel cell and the Channel <col>", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=channel");
    // 07.2 D-160: an explicit list is exactly that set, so the default-hidden PQC (and,
    // since 24, collector) columns are shown here and only Channel is gone (twelve minus one).
    expect(renderedHeaders(container)).toEqual([
      "SSID",
      "Vendor",
      "Band",
      "Security",
      "PQC",
      "PQ bits",
      "≈ NIST level",
      "PMF",
      "State",
      "Collector",
      "Kismet type",
      "Mobile",
      "Power",
    ]);
    const rows = bodyRows(container);
    expect(rows.length, "no body rows, so the per-row count is vacuous").toBeGreaterThan(0);
    for (const row of rows) expect(row.children).toHaveLength(13);

    // Guard: the selector form really does find a column that is still shown.
    expect(container.querySelector('[data-column="vendor"]')).not.toBeNull();
    expect(container.querySelector('[data-column="channel"]')).toBeNull();
    expect(required(container, "sort-vendor")).not.toBeNull();
    expect(node(container, "sort-channel")).toBeNull();
  });

  it("the <col> ids equal the header ids, in order, at ?hide=vendor,band", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?hide=vendor,band",
    );
    // 07.2 D-160: the explicit list shows the PQC columns, in column-definition order.
    const expected = [
      "essid",
      "channel",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
      "best_power",
    ];
    expect(headerIds(container)).toEqual(expected);
    expect(colIds(container)).toEqual(headerIds(container));
    expect(colIds(container)).toEqual(expected);
  });

  it("the <col> ids equal the header ids, in order, at the default URL", async () => {
    const { container } = await renderPopulated();
    expect(headerIds(container)).toEqual(DEFAULT_IDS);
    expect(colIds(container)).toEqual(headerIds(container));
    expect(colIds(container)).toEqual(DEFAULT_IDS);
  });

  it("?hide=essid cannot remove the row header: one th[scope=row] per body row (T-06.1-01)", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=essid");
    const headers = renderedHeaders(container);
    // 07.2 D-160: the key is present, so the default set does not apply and essid is
    // refused: all twelve are shown.
    expect(headers).toHaveLength(14);
    expect(headers[0]).toBe("SSID");
    const rows = bodyRows(container);
    expect(rows.length, "no body rows, so the per-row count is vacuous").toBeGreaterThan(0);
    for (const row of rows) {
      expect(row.querySelectorAll('th[scope="row"]')).toHaveLength(1);
    }
  });

  it("hands TanStack a read-only columnVisibility derived from the URL (D-102)", async () => {
    await renderPopulated("/app/sessions/1/networks?hide=vendor");
    const options = lastOptions();
    expect(options.state?.columnVisibility).toEqual({ vendor: false });
    // Guard: the handler-bearing shape really is an options object with handlers.
    expect("onSortingChange" in options).toBe(true);
    expect("onColumnVisibilityChange" in options).toBe(false);
  });

  it("hands TanStack the D-160 default columnVisibility at the default URL, and an empty one at ?hide=", async () => {
    // 07.2 D-160: an absent `hide` now means the default hidden set; the empty
    // visibility map this row used to see at the default URL is now `?hide=`'s.
    const fresh = await renderPopulated();
    expect(lastOptions().state?.columnVisibility).toEqual({
      pqc_bits: false,
      pqc_nist: false,
      pmf: false,
      collector: false,
      kismet_type: false,
      mobile: false,
    });
    fresh.unmount();
    await renderPopulated("/app/sessions/1/networks?hide=");
    expect(lastOptions().state?.columnVisibility).toEqual({});
  });
});

/* ================================= 06.1: `hide` survives every other write */

/**
 * The router's query string, DECODED (R8): the address bar carries `%2C` for the comma,
 * so a raw substring comparison would disagree with the value the parser actually reads.
 */
function decodedUrl(container: HTMLElement): URLSearchParams {
  return new URLSearchParams(required(container, "url-search").textContent ?? "");
}

describe("the navigation probes (06.1 Wave 0)", () => {
  it("reads POP on entry, PUSH after a pager write, and POP again after Back", async () => {
    const { container } = await renderPopulated();
    expect(required(container, "url-navtype").textContent).toBe("POP");

    const user = userEvent.setup();
    await user.click(required(container, "pager-next"));
    await waitFor(() => expect(decodedUrl(container).get("page")).toBe("2"));
    expect(required(container, "url-navtype").textContent).toBe("PUSH");

    await user.click(required(container, "history-back"));
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe(""),
    );
    expect(required(container, "url-navtype").textContent).toBe("POP");
  });
});

describe("hide survives every other write (Pitfall 1, D-99, D-101, D-107)", () => {
  const HIDE_VENDOR = "/app/sessions/1/networks?hide=vendor";

  it("a pager write keeps hide", async () => {
    const { container } = await renderPopulated(HIDE_VENDOR);
    await userEvent.setup().click(required(container, "pager-next"));
    await waitFor(() => expect(decodedUrl(container).get("page")).toBe("2"));
    expect(decodedUrl(container).get("hide")).toBe("vendor");
  });

  it("a sort write keeps hide", async () => {
    const { container } = await renderPopulated(HIDE_VENDOR);
    await userEvent.setup().click(required(container, "sort-channel"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("channel"));
    expect(decodedUrl(container).get("hide")).toBe("vendor");
  });

  it("a filter write keeps hide", async () => {
    const { container } = await renderPopulated(HIDE_VENDOR);
    const select = required(container, "filter-band") as HTMLSelectElement;
    const value = Array.from(select.options)
      .map((option) => option.value)
      .find((v, index) => index > 0 && v !== "");
    expect(value, "the band select offers no non-default option").toBeDefined();
    fireEvent.change(select, { target: { value } });
    await waitFor(() => expect(decodedUrl(container).has("band")).toBe(true));
    expect(decodedUrl(container).get("hide")).toBe("vendor");
  });

  it("a bad hide value is folded quietly and NOT rewritten (D-99)", async () => {
    const raw = "bogus,,essid,VENDOR,vendor";
    const { container } = await renderPopulated(`/app/sessions/1/networks?hide=${raw}`);
    // Guard first: the table itself is mounted, so the absence below is about a refusal
    // surface and not about an empty container.
    required(container, "network-panel");
    expect(node(container, "network-refused")).toBeNull();
    expect(decodedUrl(container).get("hide")).toBe(raw);
    expect(required(container, "url-navtype").textContent).toBe("POP");
    const headers = renderedHeaders(container);
    // 07.2 D-160: the folded explicit set is {vendor}, so twelve minus one.
    expect(headers).toHaveLength(13);
    expect(headers).not.toContain("Vendor");
  });

  it("Reset table settings on the 422 surface keeps hide (D-107)", async () => {
    stubStates({ networks: [{ status: 422, body: REFUSAL_422_SORT }] });
    const { container } = renderTable("/app/sessions/1/networks?sort=essidd&hide=vendor");
    await waitFor(() => required(container, "error-panel"));
    const buttons = required(container, "network-refused").querySelectorAll("button");
    expect(buttons).toHaveLength(1);
    await userEvent.setup().click(buttons[0] as HTMLElement);
    await waitFor(() => expect(decodedUrl(container).has("sort")).toBe(false));
    expect(decodedUrl(container).get("hide")).toBe("vendor");
  });

  it("the zero-state Clear filters keeps hide (D-101)", async () => {
    stubStates({ networks: [page({ rows: [], total: 0 })] });
    const { container } = renderTable(
      "/app/sessions/1/networks?q=cafe&security=open&hide=vendor",
    );
    await waitFor(() => required(container, "zero-no-match"));
    await userEvent
      .setup()
      .click(required(container, "zero-no-match").querySelector("button") as HTMLElement);
    await waitFor(() => expect(decodedUrl(container).has("q")).toBe(false));
    expect(decodedUrl(container).has("security")).toBe(false);
    expect(decodedUrl(container).get("hide")).toBe("vendor");
  });
});

/* ============================= 06.1: the sort a header cannot show (D-96, D-106) */

describe("the sort a header cannot show (D-96, D-106)", () => {
  const BASE =
    "Networks in ref-drive. No filters active. Showing rows 1 to 50 of 3,706 matching, 3,706 in session.";
  const CASES: ReadonlyArray<{ search: string; caption: string; nonNone: number }> = [
    { search: "", caption: BASE, nonNone: 1 },
    {
      search: "?hide=best_power",
      caption: BASE + " Sorted by Power, descending (column hidden).",
      nonNone: 0,
    },
    {
      search: "?sort=vendor&dir=asc&hide=vendor",
      caption: BASE + " Sorted by Vendor, ascending (column hidden).",
      nonNone: 0,
    },
    { search: "?sort=vendor&dir=asc&hide=channel", caption: BASE, nonNone: 1 },
    {
      search: "?sort=bssid&dir=asc",
      caption: BASE + " Sorted by bssid, ascending (no column in this view).",
      nonNone: 0,
    },
    {
      search: "?sort=first_seen&dir=desc&hide=vendor",
      caption: BASE + " Sorted by first_seen, descending (no column in this view).",
      nonNone: 0,
    },
  ];

  it.each(CASES)(
    "$search: the caption carries the sort clause iff no <th> carries aria-sort",
    async ({ search, caption, nonNone }) => {
      stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
      const { container } = renderTable(`/app/sessions/1/networks${search}`);
      await waitFor(() => required(container, "network-rows"));

      const ths = Array.from(container.querySelectorAll(".network-table__th"));
      // Guard: a header row is mounted, so a zero count below is about aria-sort.
      expect(ths.length).toBeGreaterThan(0);
      const sortedCount = ths.filter((th) => th.getAttribute("aria-sort") !== "none").length;
      const text = required(container, "table-caption").textContent;

      // The exact sentence, never a pattern: the caption OPENS with the capture-authored
      // session name, so a loose match could be satisfied by the name alone.
      expect(text).toBe(caption);
      expect(sortedCount).toBe(nonNone);
      // The biconditional itself (D-96 as clarified by D-106).
      expect(sortedCount === 0).toBe(text !== BASE);
    },
  );

  it("?sort=essid&dir=asc&hide=essid: SSID cannot be hidden, so its sort is never disclosed (WR-03)", async () => {
    // The route-level home of the claim `sortDisclosure` could not test: the parser drops
    // `essid` from `hide`, so the SSID header stays mounted and carries the sort itself.
    stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
    const { container } = renderTable("/app/sessions/1/networks?sort=essid&dir=asc&hide=essid");
    await waitFor(() => required(container, "network-rows"));

    // Guard: the panel the disclosure line would live in is mounted.
    required(container, "network-panel");
    expect(node(container, "sort-disclosure")).toBeNull();

    const ths = Array.from(container.querySelectorAll(".network-table__th"));
    // Guard: a header row is mounted, so the count below is about aria-sort.
    expect(ths.length).toBeGreaterThan(0);
    const sorted = ths.filter((th) => th.getAttribute("aria-sort") !== "none");
    expect(sorted).toHaveLength(1);
    expect(sorted[0].getAttribute("aria-sort")).toBe("ascending");
    expect(sorted[0].textContent).toContain("SSID");

    expect(required(container, "table-caption").textContent).toBe(BASE);
  });
});

/* ================== 06.1: the sort disclosure line (D-95, D-97, D-108, D-109) */

describe("the sort disclosure line (D-95, D-97, D-108, D-109)", () => {
  async function renderAt(search: string) {
    stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
    const view = renderTable(`/app/sessions/1/networks${search}`);
    await waitFor(() => required(view.container, "network-rows"));
    return view;
  }

  function focusedTestid(): string | null {
    return document.activeElement?.getAttribute("data-testid") ?? null;
  }

  it("is absent at the default URL", async () => {
    const { container } = await renderAt("");
    // Guard: the panel it would live in is mounted.
    required(container, "network-panel");
    expect(node(container, "sort-disclosure")).toBeNull();
  });

  it("?hide=best_power: the line, Show column, no Clear sort, last child of the panel, not live", async () => {
    const { container } = await renderAt("?hide=best_power");
    const line = required(container, "sort-disclosure");
    expect(line.querySelector("p")?.textContent).toBe(
      "Sorted by Power, descending (column hidden)",
    );
    const show = required(container, "sort-disclosure-show");
    expect(show.textContent).toBe("Show column");
    expect(show.getAttribute("aria-describedby")).toBe("sort-disclosure-text");
    // D-97, asserted after the line is known to be present.
    expect(node(container, "sort-disclosure-clear")).toBeNull();
    // D-109: attached to the panel, not to the pager.
    expect(required(container, "network-panel").lastElementChild).toBe(line);
    // Not a live region: the caption carries it for assistive technology.
    expect(line.hasAttribute("role")).toBe(false);
    expect(line.hasAttribute("aria-live")).toBe(false);
  });

  it("Show column removes that id from hide, keeps page, pushes, and focuses the header (D-95)", async () => {
    const { container } = await renderAt("?hide=best_power&page=2");
    await userEvent.setup().click(required(container, "sort-disclosure-show"));
    // 07.2 D-160: removing the only id leaves an empty set, which is written `hide=`
    // (present, empty) because an absent key now means the default hidden set.
    await waitFor(() => expect(decodedUrl(container).get("hide")).toBe(""));
    expect(decodedUrl(container).get("page")).toBe("2");
    expect(required(container, "url-navtype").textContent).toBe("PUSH");
    required(container, "network-panel");
    expect(node(container, "sort-disclosure")).toBeNull();
    await waitFor(() => expect(focusedTestid()).toBe("sort-best_power"));
  });

  it("Clear sort drops sort, dir and page, keeps hide, pushes, and focuses the header (D-97, D-108)", async () => {
    const { container } = await renderAt("?sort=vendor&dir=asc&hide=vendor&page=3");
    required(container, "sort-disclosure-show");
    await userEvent.setup().click(required(container, "sort-disclosure-clear"));
    await waitFor(() => expect(decodedUrl(container).has("sort")).toBe(false));
    expect(decodedUrl(container).has("dir")).toBe(false);
    expect(decodedUrl(container).has("page")).toBe(false);
    expect(decodedUrl(container).get("hide")).toBe("vendor");
    expect(required(container, "url-navtype").textContent).toBe("PUSH");
    required(container, "network-panel");
    expect(node(container, "sort-disclosure")).toBeNull();
    await waitFor(() => expect(focusedTestid()).toBe("sort-best_power"));
  });

  it("Clear sort with the default column still hidden leaves Show column, and focuses it", async () => {
    const { container } = await renderAt("?sort=best_power&dir=asc&hide=best_power");
    await userEvent.setup().click(required(container, "sort-disclosure-clear"));
    await waitFor(() => expect(decodedUrl(container).has("dir")).toBe(false));
    required(container, "sort-disclosure");
    required(container, "sort-disclosure-show");
    expect(node(container, "sort-disclosure-clear")).toBeNull();
    await waitFor(() => expect(focusedTestid()).toBe("sort-disclosure-show"));
  });

  it("?sort=bssid: no column to show, Clear sort offered", async () => {
    const { container } = await renderAt("?sort=bssid&dir=asc");
    const line = required(container, "sort-disclosure");
    expect(line.querySelector("p")?.textContent).toBe(
      "Sorted by bssid, ascending (no column in this view)",
    );
    required(container, "sort-disclosure-clear");
    expect(node(container, "sort-disclosure-show")).toBeNull();
  });

  it("renders a hostile sort key as text only (T-06.1-04)", async () => {
    const { container } = await renderAt("?sort=%3Cimg%20src%3Dx%3E");
    const line = required(container, "sort-disclosure");
    expect(line.querySelector("p")?.textContent).toBe(
      "Sorted by <img src=x>, descending (no column in this view)",
    );
    expect(container.querySelector("img")).toBeNull();
  });
});

/* ======= 06.1: the Columns control in the route (TBL-07 criteria 1-3, D-98, D-101, D-103-D-105) */

describe("the Columns control in the route (TBL-07 criteria 1-3, D-98, D-101, D-103-D-105)", () => {
  /** Open the panel with a real click and return it. */
  async function openPanel(
    container: HTMLElement,
    user: ReturnType<typeof userEvent.setup>,
  ): Promise<HTMLElement> {
    await user.click(required(container, "columns-button"));
    return await waitFor(() => required(container, "columns-panel"));
  }

  it("C1 / D-103: a toggle removes the header, every row's cell and the <col>, with no reload and no Apply", async () => {
    const { container } = await renderPopulated();
    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-vendor"));

    // 07.2 D-160: the toggle adds vendor to the fresh table's default hidden set.
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    expect(renderedHeaders(container)).toEqual([
      "SSID",
      "Channel",
      "Band",
      "Security",
      "PQC",
      "State",
      "Power",
    ]);
    const rows = bodyRows(container);
    expect(rows.length, "no body rows, so the per-row count is vacuous").toBeGreaterThan(0);
    for (const row of rows) expect(row.children).toHaveLength(7);
    expect(colIds(container)).toEqual([
      "essid",
      "channel",
      "band",
      "security_class",
      "pqc",
      "state",
      "best_power",
    ]);

    // D-103: the toggle applied without closing the panel, and there is nothing to apply.
    required(container, "columns-panel");
    expect(screen.queryByRole("button", { name: /apply/i })).toBeNull();
  });

  it("D-105: the closed button reads `Columns · 7 hidden` after one toggle (07.2: two hidden from the start; 24: four)", async () => {
    const { container } = await renderPopulated();
    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-vendor"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );

    await user.click(required(container, "columns-button"));
    // Guard: the button itself is still mounted, so the panel's absence is about closing.
    const button = required(container, "columns-button");
    await waitFor(() => expect(node(container, "columns-panel")).toBeNull());
    // 07.2 D-160: a fresh table already hides PQ bits and ≈ NIST level, and since 24
    // Collector and Kismet type, so one toggle makes five.
    expect(button.textContent).toBe("Columns · 7 hidden");
  });

  it("C2 / D-101: a toggle PUSHES, leaves page, sort and dir alone, and Back restores the column", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?page=3&sort=vendor&dir=asc",
    );
    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-channel"));

    // 07.2 D-160: channel joins the default hidden set.
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("channel,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    expect(required(container, "url-navtype").textContent).toBe("PUSH");
    const after = decodedUrl(container);
    expect(after.get("page")).toBe("3");
    expect(after.get("sort")).toBe("vendor");
    expect(after.get("dir")).toBe("asc");
    expect(renderedHeaders(container)).not.toContain("Channel");

    await user.click(required(container, "history-back"));
    await waitFor(() => expect(decodedUrl(container).has("hide")).toBe(false));
    expect(required(container, "url-navtype").textContent).toBe("POP");
    await waitFor(() => expect(renderedHeaders(container)).toContain("Channel"));
  });

  it("D-98: two toggles emit hide in column-definition order, not click order", async () => {
    const { container } = await renderPopulated();
    const user = userEvent.setup();
    await openPanel(container, user);
    // 07.2 D-160: the default hidden set rides along, still in column-definition order.
    await user.click(required(container, "columns-option-band"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("band,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    await user.click(required(container, "columns-option-vendor"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,band,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
  });

  it("C3 / D-104: the SSID checkbox writes nothing, while a hideable one pushes", async () => {
    const { container } = await renderPopulated();
    const user = userEvent.setup();
    await openPanel(container, user);
    const before = required(container, "url-search").textContent;
    expect(required(container, "url-navtype").textContent).toBe("POP");

    // fireEvent, not user-event: user-event refuses pointer events on a disabled
    // element, which would make this row vacuous.
    fireEvent.click(required(container, "columns-option-essid"));
    expect(required(container, "url-search").textContent).toBe(before);
    expect(required(container, "url-navtype").textContent).toBe("POP");

    // Positive control: the same probe does see a write from a hideable column.
    await user.click(required(container, "columns-option-vendor"));
    await waitFor(() => expect(required(container, "url-navtype").textContent).toBe("PUSH"));
  });

  it("is mounted in the filter bar on the 422 surface", async () => {
    stubStates({ networks: [{ status: 422, body: REFUSAL_422_SORT }] });
    const { container } = renderTable("/app/sessions/1/networks?sort=essidd");
    await waitFor(() => required(container, "error-panel"));
    const bar = required(container, "filter-bar");
    expect(bar.querySelector('[data-testid="column-picker"]')).not.toBeNull();
  });

  it("is mounted in the filter bar on the no-match surface", async () => {
    stubStates({ networks: [page({ rows: [], total: 0 })] });
    const { container } = renderTable("/app/sessions/1/networks?q=cafe&security=open");
    await waitFor(() => required(container, "zero-no-match"));
    const bar = required(container, "filter-bar");
    expect(bar.querySelector('[data-testid="column-picker"]')).not.toBeNull();
  });

  it("is mounted in the filter bar on the populated surface", async () => {
    const { container } = await renderPopulated();
    const bar = required(container, "filter-bar");
    expect(bar.querySelector('[data-testid="column-picker"]')).not.toBeNull();
  });
});

/* ================== 06.1: hiding changes nothing but the display (D-79, D-95, D-102) */

describe("hiding changes nothing but the display (D-79, D-95, D-102)", () => {
  const SORTED_BY_VENDOR = "/app/sessions/1/networks?sort=vendor&dir=asc";

  function rowOrder(container: HTMLElement): (string | null)[] {
    const rows = bodyRows(container);
    expect(rows.length, "no body rows, so the order comparison is vacuous").toBeGreaterThan(0);
    return rows.map((tr) => tr.getAttribute("data-bssid"));
  }

  async function openPanel(container: HTMLElement, user: ReturnType<typeof userEvent.setup>) {
    await user.click(required(container, "columns-button"));
    await waitFor(() => required(container, "columns-panel"));
  }

  it("D-95: hiding the sorted column issues no request, sends no `hide`, keeps the order and discloses", async () => {
    const { container, fetchMock } = await renderPopulated(SORTED_BY_VENDOR);
    expect(networkRequests(fetchMock), "expected exactly the first page request").toHaveLength(1);
    const order = rowOrder(container);

    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-vendor"));
    // Proves the toggle landed before anything below claims nothing happened.
    // (07.2 D-160: vendor joins the default hidden set.)
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    await act(async () => {});

    expect(networkRequests(fetchMock)).toHaveLength(1);
    expect(networkRequests(fetchMock).some((u) => u.includes("hide"))).toBe(false);
    expect(rowOrder(container)).toEqual(order);
    expect(required(container, "sort-disclosure").querySelector("p")?.textContent).toBe(
      "Sorted by Vendor, ascending (column hidden)",
    );
    expect(decodedUrl(container).get("sort")).toBe("vendor");
    expect(decodedUrl(container).get("dir")).toBe("asc");
  });

  it("positive control: a filter write from the same start DOES issue a request", async () => {
    const { container, fetchMock } = await renderPopulated(SORTED_BY_VENDOR);
    expect(networkRequests(fetchMock)).toHaveLength(1);
    const select = required(container, "filter-band") as HTMLSelectElement;
    const value = Array.from(select.options)
      .map((option) => option.value)
      .find((v, index) => index > 0 && v !== "");
    expect(value, "the band select offers no non-default option").toBeDefined();
    fireEvent.change(select, { target: { value } });
    await waitFor(() => expect(networkRequests(fetchMock)).toHaveLength(2));
  });

  it("D-95 default sort: hiding Power issues no request, discloses without Clear sort, and Show column restores it", async () => {
    const { container, fetchMock } = await renderPopulated();
    expect(networkRequests(fetchMock)).toHaveLength(1);

    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-best_power"));
    // 07.2 D-160: Power joins the default hidden set; Show column below returns to
    // exactly the default set, which is written as no `hide` key.
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile,best_power"),
    );
    await act(async () => {});

    expect(networkRequests(fetchMock)).toHaveLength(1);
    const line = required(container, "sort-disclosure");
    expect(line.querySelector("p")?.textContent).toBe(
      "Sorted by Power, descending (column hidden)",
    );
    required(container, "sort-disclosure-show");
    expect(node(container, "sort-disclosure-clear")).toBeNull();

    await user.click(required(container, "sort-disclosure-show"));
    await waitFor(() => expect(decodedUrl(container).has("hide")).toBe(false));
  });

  it("D-102: no column toggle and no row expansion writes to browser storage", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    // Guard: the stand-ins really are what the application would reach, by either name.
    window.localStorage.setItem("probe", "1");
    sessionStorage.setItem("probe", "1");
    expect(writes).toEqual(["localStorage.setItem(probe)", "sessionStorage.setItem(probe)"]);
    writes.length = 0;

    // 07-09: the expandable harness, so the rows opened below answer their details.
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await openPanel(container, user);

    // 07.2 D-160: toggles add to the default hidden set, and Show all writes `hide=`.
    await user.click(required(container, "columns-option-vendor"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    await user.click(required(container, "columns-option-band"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,band,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    await user.click(required(container, "columns-show-all"));
    await waitFor(() => expect(decodedUrl(container).get("hide")).toBe(""));
    // Guard: the last URL assertion above ran, so the three writes all happened.
    expect(renderedHeaders(container)).toHaveLength(14);

    // 07-09 (D-102 extended to expansion): open two rows, close one. The open set is
    // component state and nothing else.
    await user.click(required(container, "expand-0"));
    await user.click(required(container, "expand-2"));
    await waitFor(() =>
      expect(required(container, "detail-2").querySelector("caption")?.textContent).toBe(
        "Associated clients · 3",
      ),
    );
    await user.click(required(container, "expand-0"));
    // Guard: the toggles landed, so "no writes" is about toggles that happened.
    expect(node(container, "detail-0")).toBeNull();
    expect(expanded(container, 2)).toBe("true");

    expect(writes).toEqual([]);
  });

  it("D-124: flipping the switch is the one sanctioned write, and open rows add nothing", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));
    await user.click(required(container, "expand-1"));
    await waitFor(() => required(container, "detail-1"));
    expect(writes).toEqual([]);

    await user.click(required(container, "probe-disclosure-input"));
    await act(async () => {});
    // Guard: the flip landed and the rows are still open.
    expect(probeChecked(container)).toBe(false);
    expect(expanded(container, 0)).toBe("true");
    expect(expanded(container, 1)).toBe("true");

    expect(writes).toEqual(["localStorage.setItem(prowl.probeDisclosure)"]);
  });
});

/* ================== 07-07: the probe disclosure switch (TBL-08, D-122..D-124) */

/** The checkbox's live `checked`, read through the one testid the route renders. */
function probeChecked(container: HTMLElement): boolean {
  return (required(container, "probe-disclosure-input") as HTMLInputElement).checked;
}

describe("the probe disclosure switch (TBL-08, D-122..D-124)", () => {
  it("D-122: a clean load with no storage renders it CHECKED (revealed)", async () => {
    const { container } = await renderPopulated();
    expect(probeChecked(container)).toBe(true);
    // The note travels with the bar on the populated surface.
    expect(container.querySelector("#probe-disclosure-note")).not.toBeNull();
  });

  it("D-124: a stored `redacted` renders it UNCHECKED on load", async () => {
    const writes: string[] = [];
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", writes, { "prowl.probeDisclosure": "redacted" }),
    );
    const { container } = await renderPopulated();
    expect(probeChecked(container)).toBe(false);
    expect(writes).toEqual([]); // reading on mount writes nothing
  });

  it("D-124: a stored garbage value falls back to CHECKED", async () => {
    const writes: string[] = [];
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", writes, { "prowl.probeDisclosure": "REDACTED " }),
    );
    const { container } = await renderPopulated();
    expect(probeChecked(container)).toBe(true);
  });

  it("D-124: a storage that throws falls back to CHECKED", async () => {
    vi.stubGlobal("localStorage", throwingStorage());
    const { container } = await renderPopulated();
    expect(probeChecked(container)).toBe(true);
  });

  it("a flip writes exactly one localStorage key, leaves the URL alone and fetches no page", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    const { container, fetchMock } = await renderPopulated();
    const searchBefore = required(container, "url-search").textContent;
    const pagesBefore = networkRequests(fetchMock).length;
    expect(pagesBefore).toBeGreaterThan(0); // the page DID load, so "unchanged" means something
    expect(writes).toEqual([]); // D-102: mounting wrote nothing

    await userEvent.setup().click(required(container, "probe-disclosure-input"));
    await act(async () => {});

    expect(probeChecked(container)).toBe(false);
    expect(writes).toEqual(["localStorage.setItem(prowl.probeDisclosure)"]);
    expect(required(container, "url-search").textContent).toBe(searchBefore);
    expect(required(container, "url-navtype").textContent).toBe("POP");
    expect(networkRequests(fetchMock)).toHaveLength(pagesBefore);
  });

  it("positive control: a real filter change DOES add a networks request", async () => {
    const { container, fetchMock } = await renderPopulated();
    const pagesBefore = networkRequests(fetchMock).length;
    await userEvent.setup().selectOptions(required(container, "filter-band"), "5");
    await waitFor(() =>
      expect(networkRequests(fetchMock).length).toBeGreaterThan(pagesBefore),
    );
  });

  it("a flip at ?page=3 leaves the page where it was (no commit)", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?page=3");
    expect(decodedUrl(container).get("page")).toBe("3");
    await userEvent.setup().click(required(container, "probe-disclosure-input"));
    await act(async () => {});
    expect(probeChecked(container)).toBe(false);
    expect(decodedUrl(container).get("page")).toBe("3");
  });

  it("A-07-10: Clear filters clears the band and leaves the switch OFF", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?band=5");
    const user = userEvent.setup();
    await user.click(required(container, "probe-disclosure-input"));
    expect(probeChecked(container)).toBe(false);

    await user.click(required(container, "filter-clear"));
    await waitFor(() => expect(decodedUrl(container).has("band")).toBe(false));
    expect(probeChecked(container)).toBe(false);
  });

  it("A-07-10: on the 422 surface the switch and note are present, and Reset table settings leaves it OFF", async () => {
    stubStates({
      networks: [
        { status: 422, body: REFUSAL_422_SORT },
        page({ rows: rowsFor(PAGE_SIZE), total: POPULATION }),
      ],
    });
    const { container } = renderTable("/app/sessions/1/networks?sort=essidd");
    await waitFor(() => required(container, "error-panel"));
    expect(container.querySelector("#probe-disclosure-note")).not.toBeNull();
    expect(probeChecked(container)).toBe(true);

    const user = userEvent.setup();
    await user.click(required(container, "probe-disclosure-input"));
    expect(probeChecked(container)).toBe(false);

    await user.click(
      Array.from(required(container, "network-refused").querySelectorAll("button"))[0],
    );
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?k=ref-drive-2025-09-16"),
    );
    expect(probeChecked(container)).toBe(false);
  });
});

/* ================== 07-08: row expansion (TBL-05, D-110, D-111, D-113) */

/**
 * A detail responder answering every BSSID with `detailThreeClients`, in the disclosure
 * the REQUEST asked for (the query string is the only thing that says which).
 */
function answerDetail(bssid: string, search: string): DetailResponse {
  const disclosure = search.includes("reveal_probes=true") ? "revealed" : "redacted";
  return { status: 200, body: { ...detailThreeClients(disclosure), bssid } };
}

/** Render a populated table whose detail requests are answered. */
async function renderExpandable(url?: string, rows = rowsFor(PAGE_SIZE)) {
  const fetchMock = stubFetch(rows, POPULATION, answerDetail);
  const view = renderTable(url);
  await waitFor(() => expect(screen.getByTestId("network-rows")).toBeTruthy());
  return { ...view, fetchMock, rows };
}

/** The data row (`tr[data-bssid]`) carrying body row index `i`. */
function dataRow(container: HTMLElement, i: number): HTMLElement {
  const rows = bodyRows(container).filter((tr) => tr.hasAttribute("data-bssid"));
  const row = rows[i];
  expect(row, `no data row ${i}`).toBeDefined();
  return row;
}

function expanded(container: HTMLElement, i: number): string | null {
  return required(container, `expand-${i}`).getAttribute("aria-expanded");
}

describe("row expansion (TBL-05, D-110, D-111, D-113)", () => {
  it("D-110: each row header starts with a real disclosure button, and no column is added", async () => {
    const { container, rows } = await renderExpandable();
    // 07.3: eight by default (A-07.3-1); the disclosure adds none on top of them.
    expect(renderedHeaders(container)).toHaveLength(8);
    const body = bodyRows(container);
    expect(body.length).toBe(PAGE_SIZE);
    body.forEach((tr, i) => {
      const th = tr.querySelector('th[scope="row"]');
      expect(th, `row ${i} has no row header`).not.toBeNull();
      const button = th?.querySelector("button");
      expect(button, `row ${i}'s row header holds no button`).not.toBeNull();
      // The FIRST element in the header cell's content, in document order, looking
      // through the layout wrapper (a flex <th> would leave table-cell layout).
      const first = Array.from(th?.querySelectorAll("*") ?? []).find(
        (el) => el.tagName !== "DIV",
      );
      expect(first).toBe(button);
      expect(button?.getAttribute("type")).toBe("button");
      expect(button?.getAttribute("data-testid")).toBe(`expand-${i}`);
      expect(button?.getAttribute("aria-expanded")).toBe("false");
      expect(button?.getAttribute("aria-controls")).toBe(`network-detail-${i}`);
      const chevron = button?.querySelector('[aria-hidden="true"]');
      expect(chevron?.textContent).toBe("›");
      expect(button?.querySelector(".visually-hidden")?.textContent).toBe(
        `Details for ${rows[i].bssid}`,
      );
      // Guard 3: the row itself is not an interactive control.
      expect(tr.hasAttribute("tabindex")).toBe(false);
      expect(tr.hasAttribute("role")).toBe(false);
      expect(tr.getAttribute("onkeydown")).toBeNull();
    });
    // The accessible name, read the way assistive technology would.
    screen.getByRole("button", { name: `Details for ${rows[0].bssid}` });
  });

  it("D-113: opening mounts one detail row beneath its data row and fetches ONE detail, no page", async () => {
    const { container, fetchMock, rows } = await renderExpandable();
    const pagesBefore = networkRequests(fetchMock).length;
    expect(pagesBefore).toBe(1);
    expect(node(container, "detail-0")).toBeNull();

    await userEvent.setup().click(required(container, "expand-0"));
    await waitFor(() => required(container, "detail-0"));

    expect(expanded(container, 0)).toBe("true");
    const detail = required(container, "detail-0");
    expect(dataRow(container, 0).nextElementSibling).toBe(detail);
    expect(detail.tagName).toBe("TR");
    expect(detail.children).toHaveLength(1);
    // 07.3: spans the eight default columns (A-07.3-1).
    expect((detail.children[0] as HTMLTableCellElement).colSpan).toBe(8);
    const region = detail.querySelector("#network-detail-0");
    expect(region?.getAttribute("role")).toBe("group");

    await waitFor(() => expect(detailRequests(fetchMock)).toHaveLength(1));
    // Revealed is the default (D-122), so the request carries the opt-in.
    expect(detailRequests(fetchMock)[0]).toBe(
      `/networks/${encodeURIComponent(rows[0].bssid)}?reveal_probes=true`,
    );
    await act(async () => {});
    expect(networkRequests(fetchMock)).toHaveLength(pagesBefore);
  });

  it("D-113: with the switch OFF the detail request carries NO query string", async () => {
    const writes: string[] = [];
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", writes, { "prowl.probeDisclosure": "redacted" }),
    );
    const { container, fetchMock, rows } = await renderExpandable();
    await userEvent.setup().click(required(container, "expand-0"));
    await waitFor(() => expect(detailRequests(fetchMock)).toHaveLength(1));
    expect(detailRequests(fetchMock)[0]).toBe(`/networks/${encodeURIComponent(rows[0].bssid)}`);
  });

  it("closing removes the detail row from the DOM (conditionally rendered, not hidden)", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));
    await waitFor(() => required(container, "detail-0"));
    await user.click(required(container, "expand-0"));
    expect(node(container, "detail-0")).toBeNull();
    expect(expanded(container, 0)).toBe("false");
    expect(bodyRows(container)).toHaveLength(PAGE_SIZE);
  });

  it("D-111: several rows open at once and each toggles independently", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));
    await user.click(required(container, "expand-2"));
    await waitFor(() => required(container, "detail-2"));
    required(container, "detail-0");
    expect(dataRow(container, 2).nextElementSibling).toBe(required(container, "detail-2"));

    await user.click(required(container, "expand-0"));
    expect(node(container, "detail-0")).toBeNull();
    required(container, "detail-2");
    expect(expanded(container, 0)).toBe("false");
    expect(expanded(container, 2)).toBe("true");
  });

  it("Enter and Space on the focused button toggle it (native button, no key handler)", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    const button = required(container, "expand-1");
    button.focus();
    expect(document.activeElement).toBe(button);
    await user.keyboard("{Enter}");
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");
    await user.keyboard(" ");
    await waitFor(() => expect(node(container, "detail-1")).toBeNull());
    expect(expanded(container, 1)).toBe("false");
  });

  it("mounts NetworkDetail end to end: the region lists the three associated clients", async () => {
    const { container } = await renderExpandable();
    await userEvent.setup().click(required(container, "expand-0"));
    await waitFor(() =>
      expect(required(container, "detail-0").textContent).toContain("Associated clients · 3"),
    );
  });
});

/* ================== 07-08: expansion reset and row-click guards (D-110, D-112) */

describe("expansion reset and row-click guards (D-110, D-112)", () => {
  /** Open rows 0 and 1 and prove both are open before any trigger runs. */
  async function openTwo(container: HTMLElement, user: ReturnType<typeof userEvent.setup>) {
    await user.click(required(container, "expand-0"));
    await user.click(required(container, "expand-1"));
    await waitFor(() => required(container, "detail-1"));
    required(container, "detail-0");
    expect(expanded(container, 0)).toBe("true");
    expect(expanded(container, 1)).toBe("true");
  }

  /** No detail row anywhere, and every expand button reads collapsed. */
  function allCollapsed(container: HTMLElement) {
    expect(container.querySelector('[data-testid^="detail-"]')).toBeNull();
    const buttons = Array.from(container.querySelectorAll('[data-testid^="expand-"]'));
    expect(buttons.length, "no expand buttons, so the collapse check is vacuous").toBeGreaterThan(0);
    for (const button of buttons) expect(button.getAttribute("aria-expanded")).toBe("false");
  }

  it("D-112: a page change collapses every open row, and returning does not reopen them (M14)", async () => {
    const { container, fetchMock } = await renderExpandable();
    const user = userEvent.setup();
    await openTwo(container, user);

    await user.click(required(container, "pager-next"));
    await waitFor(() => expect(decodedUrl(container).get("page")).toBe("2"));
    await waitFor(() => expect(networkRequests(fetchMock).length).toBe(2));
    allCollapsed(container);

    // The set was DROPPED, not merely hidden under another key. Back, not the pager's
    // Previous: the stub answers every page at offset 0, so the pager believes it is on
    // page 1 and disables Previous.
    await user.click(required(container, "history-back"));
    await waitFor(() => expect(decodedUrl(container).has("page")).toBe(false));
    allCollapsed(container);
  });

  it("D-112: a sort header click collapses every open row", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await openTwo(container, user);
    await user.click(required(container, "sort-channel"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("channel"));
    allCollapsed(container);
  });

  it("D-112: a rows-per-page change collapses every open row", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await openTwo(container, user);
    const select = required(container, "pager-size") as HTMLSelectElement;
    const other = Array.from(select.options)
      .map((option) => option.value)
      .find((value) => value !== String(PAGE_SIZE));
    expect(other, "the size select offers no other size").toBeDefined();
    await user.selectOptions(select, other as string);
    await waitFor(() => expect(decodedUrl(container).get("size")).toBe(other));
    allCollapsed(container);
  });

  it("D-112: a band filter change collapses every open row", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await openTwo(container, user);
    await user.selectOptions(required(container, "filter-band"), "5");
    await waitFor(() => expect(decodedUrl(container).get("band")).toBe("5"));
    allCollapsed(container);
  });

  it("D-112: a debounced search change collapses every open row", async () => {
    const { container } = await renderExpandable();
    const user = userEvent.setup();
    await openTwo(container, user);
    await user.type(required(container, "filter-search"), "cafe");
    await waitFor(() => expect(decodedUrl(container).get("q")).toBe("cafe"));
    allCollapsed(container);
  });

  it("D-112 / WR-02: a click on a stale placeholder row while a new sort loads opens nothing", async () => {
    // The page after the first is HELD until `release`, so the outgoing rows stay on
    // screen as `keepPreviousData` placeholders. The held page carries the SAME BSSIDs,
    // which is the case the defect lived in: a stale click recorded under the NEW key
    // would arrive already open.
    const rows = rowsFor(PAGE_SIZE);
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let pages = 0;
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
      if (PAGE_PATH.test(path)) {
        pages += 1;
        if (pages > 1) await gate;
        return respondWith({
          status: 200,
          body: pageOf(rows, { total: POPULATION, limit: PAGE_SIZE, offset: 0 }),
        });
      }
      if (DETAIL_PATH.test(path)) {
        const [pathname, query = ""] = path.split("?", 2);
        const bssid = decodeURIComponent(pathname.slice("/networks/".length));
        return respondWith(answerDetail(bssid, query === "" ? "" : `?${query}`));
      }
      return respondWith({ status: 200, body: { card: cardHappy } });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    await userEvent.setup().click(required(container, "sort-channel"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("channel"));
    // Guard: the new page really is in flight and the stale rows are on screen, so the
    // clicks below land on placeholder data rather than on the new page.
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    expect(bodyRows(container)).toHaveLength(PAGE_SIZE);

    fireEvent.click(dataRow(container, 1).children[1]);
    fireEvent.click(required(container, "expand-2"));
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();
    expect(node(container, "detail-2")).toBeNull();
    expect(detailRequests(fetchMock)).toHaveLength(0);

    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    allCollapsed(container);
    expect(detailRequests(fetchMock)).toHaveLength(0);

    // Positive control: once the new page has landed, the same click opens the row.
    fireEvent.click(dataRow(container, 1).children[1]);
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");
  });

  it("D-112 / WR-02 (iteration 2): a double-click straddling the page swap opens nothing on the incoming page", async () => {
    // Click 1 lands on a stale placeholder row (a no-op); the new page lands; click 2
    // (detail 2) lands on the SAME index, which now holds a DIFFERENT AP. The second
    // click of a double-click only undoes a toggle its first click really made, so
    // nothing opens and no detail request fires.
    const before = rowsFor(PAGE_SIZE);
    const after = [...before].reverse();
    expect(after[1].bssid, "index 1 must change AP across the swap").not.toBe(before[1].bssid);
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let pages = 0;
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
      if (PAGE_PATH.test(path)) {
        pages += 1;
        if (pages > 1) await gate;
        return respondWith({
          status: 200,
          body: pageOf(pages > 1 ? after : before, {
            total: POPULATION,
            limit: PAGE_SIZE,
            offset: 0,
          }),
        });
      }
      if (DETAIL_PATH.test(path)) {
        const [pathname, query = ""] = path.split("?", 2);
        const bssid = decodeURIComponent(pathname.slice("/networks/".length));
        return respondWith(answerDetail(bssid, query === "" ? "" : `?${query}`));
      }
      return respondWith({ status: 200, body: { card: cardHappy } });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    await userEvent.setup().click(required(container, "sort-channel"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("channel"));
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    expect(dataRow(container, 1).getAttribute("data-bssid")).toBe(before[1].bssid);

    fireEvent.click(dataRow(container, 1).children[1], { detail: 1 });
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();

    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    // Guard: the incoming page really put a different AP at index 1.
    expect(dataRow(container, 1).getAttribute("data-bssid")).toBe(after[1].bssid);

    fireEvent.click(dataRow(container, 1).children[1], { detail: 2 });
    await act(async () => {});
    allCollapsed(container);
    expect(detailRequests(fetchMock)).toHaveLength(0);

    // Positive control: a fresh single click on the landed page opens the row.
    fireEvent.click(dataRow(container, 1).children[1], { detail: 1 });
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");
  });

  it("D-112 / WR-01 (iteration 3): a straddling double-click does not re-open a row the operator opened earlier", async () => {
    // The reviewer's reproduction. Rows are keyed by BSSID, so the AP that lands at
    // index 1 after the swap keeps its row instance. If that AP was opened by a single
    // click earlier, a PER-ROW "first click toggled me" marker still names it, and click
    // 2 of a straddling double-click "undoes" a toggle this burst never made — opening it
    // on the incoming page. The burst marker is per TABLE, cleared by every click.
    const before = rowsFor(PAGE_SIZE);
    const after = [...before].reverse();
    const earlier = PAGE_SIZE - 2;
    expect(after[1].bssid, "the AP opened earlier must land at index 1").toBe(
      before[earlier].bssid,
    );
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let pages = 0;
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
      if (PAGE_PATH.test(path)) {
        pages += 1;
        if (pages > 1) await gate;
        return respondWith({
          status: 200,
          body: pageOf(pages > 1 ? after : before, {
            total: POPULATION,
            limit: PAGE_SIZE,
            offset: 0,
          }),
        });
      }
      if (DETAIL_PATH.test(path)) {
        const [pathname, query = ""] = path.split("?", 2);
        const bssid = decodeURIComponent(pathname.slice("/networks/".length));
        return respondWith(answerDetail(bssid, query === "" ? "" : `?${query}`));
      }
      return respondWith({ status: 200, body: { card: cardHappy } });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    // (1) An ordinary single click opens the AP that will later land at index 1.
    fireEvent.click(dataRow(container, earlier).children[1], { detail: 1 });
    await waitFor(() => required(container, `detail-${earlier}`));
    const detailsBefore = detailRequests(fetchMock).length;

    // (2) A sort: D-112 closes it, and the outgoing rows stay as placeholders.
    await userEvent.setup().click(required(container, "sort-channel"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("channel"));
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    allCollapsed(container);

    // (3) Click 1 of a double-click lands on the stale row at index 1 (a no-op).
    fireEvent.click(dataRow(container, 1).children[1], { detail: 1 });
    await act(async () => {});

    // (4) The sorted page lands, putting the earlier-opened AP at index 1.
    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    expect(dataRow(container, 1).getAttribute("data-bssid")).toBe(before[earlier].bssid);

    // (5) Click 2 lands on it. Nothing opens and no detail request fires.
    fireEvent.click(dataRow(container, 1).children[1], { detail: 2 });
    await act(async () => {});
    allCollapsed(container);
    expect(detailRequests(fetchMock)).toHaveLength(detailsBefore);
  });

  it("WR-01 (iteration 3): closing through the chevron ends the row's click burst", async () => {
    // A row opened by a single click and closed through its button must not be
    // re-opened by a lone detail-2 click: the button click clears the burst marker.
    const { container } = await renderExpandable();
    fireEvent.click(dataRow(container, 1).children[1], { detail: 1 });
    await waitFor(() => required(container, "detail-1"));
    fireEvent.click(required(container, "expand-1"));
    await waitFor(() => expect(node(container, "detail-1")).toBeNull());

    fireEvent.click(dataRow(container, 1).children[1], { detail: 2 });
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();
    expect(expanded(container, 1)).toBe("false");
  });

  it("D-112: hiding a column keeps rows open and the detail cell follows the visible count", async () => {
    const { container, fetchMock } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));
    await waitFor(() => required(container, "detail-0"));
    const cell = () => required(container, "detail-0").children[0] as HTMLTableCellElement;
    // 07.3: eight by default (A-07.3-1).
    expect(cell().colSpan).toBe(8);

    await user.click(required(container, "columns-button"));
    await waitFor(() => required(container, "columns-panel"));
    await user.click(required(container, "columns-option-vendor"));
    await waitFor(() =>
      expect(decodedUrl(container).get("hide")).toBe("vendor,pqc_bits,pqc_nist,pmf,collector,kismet_type,mobile"),
    );
    expect(cell().colSpan).toBe(7);
    expect(expanded(container, 0)).toBe("true");
    // The data row really did lose its cell (the memoized row saw the visibility change).
    expect(dataRow(container, 0).children).toHaveLength(7);

    // 07.2 D-160: Show all writes `hide=` and shows all twelve (07.3 A-07.3-1, 24 D-581).
    await user.click(required(container, "columns-show-all"));
    await waitFor(() => expect(decodedUrl(container).get("hide")).toBe(""));
    expect(cell().colSpan).toBe(14);
    expect(dataRow(container, 0).children).toHaveLength(14);
    expect(networkRequests(fetchMock)).toHaveLength(1);
  });

  it("flipping the probe switch keeps rows open and refetches the detail WITHOUT the opt-in", async () => {
    const { container, fetchMock, rows } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));
    await waitFor(() => expect(detailRequests(fetchMock)).toHaveLength(1));
    expect(detailRequests(fetchMock)[0]).toContain("?reveal_probes=true");

    await user.click(required(container, "probe-disclosure-input"));
    await waitFor(() => expect(detailRequests(fetchMock)).toHaveLength(2));
    required(container, "detail-0");
    expect(expanded(container, 0)).toBe("true");
    expect(detailRequests(fetchMock)[1]).toBe(`/networks/${encodeURIComponent(rows[0].bssid)}`);
    expect(networkRequests(fetchMock)).toHaveLength(1);
  });

  it("D-110: a click on a non-button cell toggles the row, open then closed", async () => {
    const { container } = await renderExpandable();
    const vendorCell = () => dataRow(container, 1).children[1] as HTMLElement;
    expect(vendorCell().tagName).toBe("TD");
    fireEvent.click(vendorCell());
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");
    fireEvent.click(vendorCell());
    expect(node(container, "detail-1")).toBeNull();
    expect(expanded(container, 1)).toBe("false");
  });

  it("D-110 guard 1 (M12): a click on the button toggles exactly once", async () => {
    const { container, fetchMock } = await renderExpandable();
    await userEvent.setup().click(required(container, "expand-1"));
    await waitFor(() => expect(detailRequests(fetchMock)).toHaveLength(1));
    await act(async () => {});
    expect(expanded(container, 1)).toBe("true");
    required(container, "detail-1");
    expect(detailRequests(fetchMock)).toHaveLength(1);
  });

  it("D-110 guard 2: a click ending a text selection inside the row does not toggle", async () => {
    const { container } = await renderExpandable();
    const row = dataRow(container, 1);
    const ssidCell = row.querySelector('th[scope="row"]') as HTMLElement;
    const range = document.createRange();
    range.selectNodeContents(ssidCell);
    const selection = window.getSelection();
    expect(selection).not.toBeNull();
    selection?.removeAllRanges();
    selection?.addRange(range);
    // Guard: the selection is really there and non-empty, so "stays closed" means something.
    expect(selection?.isCollapsed).toBe(false);
    expect(selection?.toString()).toContain("ref-drive Net 1");

    // fireEvent, not user-event: user-event moves the selection on pointerdown.
    fireEvent.click(row.children[1]);
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();
    expect(expanded(container, 1)).toBe("false");

    // Positive control: with the selection collapsed the same click opens the row.
    selection?.removeAllRanges();
    fireEvent.click(row.children[1]);
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");
  });

  it("D-110 / WR-03: a double- or triple-click to select text leaves the row as it was", async () => {
    const { container } = await renderExpandable();
    const cell = () => dataRow(container, 1).children[1] as HTMLElement;

    // Double-click on a CLOSED row: the first click's toggle is undone by the second.
    fireEvent.click(cell(), { detail: 1 });
    fireEvent.click(cell(), { detail: 2 });
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();
    expect(expanded(container, 1)).toBe("false");

    // Triple-click (select the line): still closed.
    fireEvent.click(cell(), { detail: 1 });
    fireEvent.click(cell(), { detail: 2 });
    fireEvent.click(cell(), { detail: 3 });
    await act(async () => {});
    expect(node(container, "detail-1")).toBeNull();
    expect(expanded(container, 1)).toBe("false");

    // Positive control: a single click opens it.
    fireEvent.click(cell(), { detail: 1 });
    await waitFor(() => required(container, "detail-1"));
    expect(expanded(container, 1)).toBe("true");

    // Double-click on an OPEN row: it stays open.
    fireEvent.click(cell(), { detail: 1 });
    fireEvent.click(cell(), { detail: 2 });
    await act(async () => {});
    required(container, "detail-1");
    expect(expanded(container, 1)).toBe("true");
  });

  it("D-110: a click inside the detail row does nothing", async () => {
    const { container } = await renderExpandable();
    await userEvent.setup().click(required(container, "expand-0"));
    const facts = await waitFor(() => {
      const found = required(container, "detail-0").querySelector("dl dd");
      expect(found, "the fact strip has not rendered").not.toBeNull();
      return found as HTMLElement;
    });
    fireEvent.click(facts);
    fireEvent.click(required(container, "detail-0").children[0]);
    await act(async () => {});
    required(container, "detail-0");
    expect(expanded(container, 0)).toBe("true");
  });
});

/* ================== 07-08: the paint (D-117, A-07-1, A-07-9) */

/**
 * jsdom loads no stylesheet, so these rows read the SOURCE, comment-stripped (a census
 * that matched its own comments would be vacuous — RESEARCH Pitfall 10). The real paint
 * check is 07-UAT.md. The token census is what catches a typo'd `var(--x)`, which
 * `vite build` passes (Pitfall 11).
 */
describe("NetworkTable.css — Phase 7 rules (D-117, A-07-1, A-07-9)", () => {
  const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");

  /** One rule block, failing BY NAME when the selector is absent. */
  function cssBlock(selector: string): string {
    const start = css.indexOf(`${selector} {`);
    expect(start, `${selector} is not declared`).toBeGreaterThan(-1);
    return css.slice(start, css.indexOf("}", start));
  }

  function occurrences(needle: string): number {
    return css.split(needle).length - 1;
  }

  it("every var(--x) it uses is declared in tokens.css", () => {
    const names = [...new Set([...css.matchAll(/var\(--([a-z0-9-]+)\)/g)].map((m) => m[1]))];
    expect(names.length).toBeGreaterThanOrEqual(20);
    const undeclared = names.filter(
      (name) => !new RegExp(`^\\s*--${name}:`, "m").test(tokensCssRaw),
    );
    expect(undeclared).toEqual([]);
  });

  it("A-07-1: the data-row hover wash is exactly --color-bg, and never reaches the detail row", () => {
    const selector = ".network-table__row:hover > th,\n.network-table__row:hover > td";
    const block = cssBlock(selector);
    expect(block).toContain("background: var(--color-bg);");
    expect(block.match(/background:/g)).toHaveLength(1);
    expect(selector).not.toContain("detail");
    // No hover rule anywhere names the detail row.
    expect(css).not.toMatch(/detail[^{]*:hover/);
  });

  it("D-117: the open detail cell has a 2px accent left rule and no accent wash", () => {
    const block = cssBlock(".network-table__detail-row > td");
    expect(block).toContain("border-left: 2px solid var(--color-accent);");
    expect(block).not.toContain("background: var(--color-accent-tint)");
    expect(block).toContain("background: var(--color-surface);");
    expect(occurrences("--color-accent-tint")).toBe(0);
  });

  /** Every rule block (selector list, body) whose body sets position: sticky. */
  function stickyRules(): { selector: string; body: string }[] {
    return [...css.matchAll(/([^{}]+)\{([^}]*)\}/g)]
      .map((m) => ({ selector: m[1].trim(), body: m[2] }))
      .filter((r) => /position:\s*sticky;/.test(r.body));
  }

  it("D-694/D-727: the pinned body cell is the rowhead class, never :first-child or the detail row", () => {
    const rules = stickyRules();
    const body = rules.find((r) => r.selector === ".network-table__rowhead");
    expect(body, "the sticky rowhead rule is absent").toBeDefined();
    expect(body?.body).toContain("left: 0;");
    expect(body?.body).toMatch(/z-index:\s*1;/);
    expect(body?.body).toContain("background: var(--color-surface);");
    expect(body?.body).not.toMatch(/(?<!inset )(?<!inset -?\d?px )box-shadow:\s*\d/);
    for (const r of rules) {
      expect(r.selector).not.toContain("detail");
      if (!r.selector.includes("thead")) expect(r.selector).not.toContain(":first-child");
    }
  });

  it("D-746/D-747: no vertical hairline on the pinned column, and its text ends in an ellipsis", () => {
    const rules = stickyRules();
    const body = rules.find((r) => r.selector === ".network-table__rowhead")!.body;
    expect(body).toContain("box-shadow: inset 0 -1px 0 var(--color-border);");
    expect(body).toContain("overflow: hidden;");
    expect(body).toContain("text-overflow: ellipsis;");
    const corner = css.match(/thead > tr > \.network-table__th:first-child \{[^}]*\}/)?.[0] ?? "";
    expect(corner).toContain("box-shadow: inset 0 -1px 0 var(--color-border);");
    expect(css).not.toMatch(/inset -1px 0 0/);
    expect(cssBlock(".network-table__rowhead-inner > .ssid-cell")).toContain("min-width: 0;");
  });

  it("D-694: the header corner is pinned top and left above the body cell and the header row", () => {
    const headRow = cssBlock(".network-table__th");
    const cornerBlock = css.match(/thead > tr > \.network-table__th:first-child \{[^}]*\}/)?.[0] ?? "";
    expect(cornerBlock).toContain("left: 0;");
    const z = (b: string) => Number(b.match(/z-index:\s*(\d+);/)?.[1]);
    expect(headRow).toContain("top: 0;");
    expect(z(cornerBlock)).toBeGreaterThan(z(headRow));
    expect(z(headRow)).toBeGreaterThan(z(stickyRules().find((r) => r.selector === ".network-table__rowhead")!.body));
  });

  /*
   * 29-REVIEW WR-01: the sticky header (2) and its corner (3) tied with or sat above the
   * page popovers (ColumnPicker, ValueAnyOf, ScopePicker, all 2) in one root stacking
   * context, and the header band painted over the open Columns panel on the built bundle.
   * The panel isolates, so the table's layers compete only with each other and every
   * popover (any positive z-index) paints above the whole table.
   */
  function popoversAboveHeader(panelCss: string, popoverCss: Record<string, string>): string[] {
    const stripped = panelCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const start = stripped.indexOf(".network-table__panel {");
    const panel = start < 0 ? "" : stripped.slice(start, stripped.indexOf("}", start));
    const failures: string[] = [];
    if (!/isolation:\s*isolate;/.test(panel)) failures.push(".network-table__panel does not isolate");
    for (const [name, raw] of Object.entries(popoverCss)) {
      const body = raw.replace(/\/\*[\s\S]*?\*\//g, "").match(/__panel \{([^}]*)\}/)?.[1] ?? "";
      const z = Number(body.match(/z-index:\s*(\d+);/)?.[1] ?? 0);
      if (!(z > 0)) failures.push(`${name} has no positive z-index`);
    }
    return failures;
  }

  it("29-REVIEW WR-01: the table panel isolates its sticky layers, so every popover paints above the header", () => {
    const popovers = {
      "ColumnPicker.css": columnPickerCssRaw,
      "ValueAnyOf.css": valueAnyOfCssRaw,
      "ScopePicker.css": scopePickerCssRaw,
    };
    expect(popoversAboveHeader(networkTableCssRaw, popovers)).toEqual([]);
    // Planted controls: an unisolated panel and a popover at z auto both fail the helper.
    expect(popoversAboveHeader(".network-table__panel { overflow: hidden; }", popovers)).toEqual([
      ".network-table__panel does not isolate",
    ]);
    expect(
      popoversAboveHeader(networkTableCssRaw, { "Planted.css": ".planted__panel { position: absolute; }" }),
    ).toEqual(["Planted.css has no positive z-index"]);
  });

  it("D-727: all four shared-grid tables carry the rowhead class (planted control fails the helper)", () => {
    const has = (raw: string) => raw.includes("network-table__rowhead");
    expect(has(networkTableTsxRaw)).toBe(true);
    expect(has(queryResultsTsxRaw)).toBe(true);
    expect(has(compareTableTsxRaw)).toBe(true);
    expect(has(reportQueryTableTsxRaw)).toBe(true);
    expect(has("<th className=\"network-table__td\">")).toBe(false);
  });

  it("G1-6 / G1-10: headers are mono uppercase eyebrows and the sorted caret is the accent text colour", () => {
    const sort = css.match(/\n\.network-table__sort \{[^}]*\}/)?.[0] ?? "";
    expect(sort).toContain("font-family: var(--font-mono);");
    expect(sort).toContain("font-size: var(--text-eyebrow);");
    expect(sort).toContain("letter-spacing: var(--tracking-table-head);");
    expect(sort).toContain("text-transform: uppercase;");
    expect(cssBlock(".network-table__caret--on")).toContain("color: var(--color-text-accent);");
  });

  it("the chevron rotates 90° when open, is muted, and never takes the accent", () => {
    expect(
      cssBlock('.network-table__expand[aria-expanded="true"] .network-table__chevron'),
    ).toContain("transform: rotate(90deg);");
    const chevron = cssBlock(".network-table__chevron");
    expect(chevron).toContain("color: var(--color-ink-muted);");
    expect(chevron).toContain("font-size: var(--text-head);");
    expect(chevron).not.toContain("accent");
  });

  it("the expand button is --touch-min by --table-row-h with a -2px ring offset", () => {
    // F-UAT7-1: an offset on the plain `.network-table__expand` rule (0,1,0) ties global.css's
    // `:focus-visible` (0,1,0) on specificity and loses on bundle order (global.css loads later),
    // so the computed offset was 2px and the cell's overflow clip cut the ring. The
    // `:focus-visible`-qualified selector is 0,2,0 and wins regardless of import order.
    const button = cssBlock(".network-table__expand");
    expect(button).toContain("width: var(--touch-min);");
    expect(button).toContain("height: var(--table-row-h);");
    expect(button).not.toContain("outline-offset");
    const ring = cssBlock(".network-table__expand:focus-visible");
    expect(ring).toContain("outline-offset: -2px;");
    expect(ring).not.toContain("calc(");
    expect(ring).not.toContain("outline:");
  });

  it("adds no motion: the only transition is Phase 6's stale-page opacity", () => {
    // Guard: the census has a subject (the inherited pair is present).
    expect(occurrences("transition")).toBe(2);
    const stale = cssBlock(".network-table__body--stale");
    expect(stale).toContain("transition: opacity 120ms ease-out;");
    for (const selector of [
      ".network-table__row",
      ".network-table__expand",
      ".network-table__chevron",
      ".network-table__detail-row > td",
      ".network-table__rowhead-inner",
    ]) {
      expect(cssBlock(selector), selector).not.toContain("transition");
    }
  });

  it("A-07-9: the outer table has min-width var(--table-min-w)", () => {
    expect(cssBlock(".network-table__grid")).toContain("min-width: var(--table-min-w);");
  });
});

/* ================== 07-09: TBL-06 `expands` — Arms A and C (D-113, T-07-35) */

/** The ten rows the 200-row expansion rows open. Row 3 is the heavy (99-client) one. */
const TEN_OPEN = [0, 3, 7, 12, 25, 50, 99, 120, 150, 199];
const HEAVY_ROW = 3;
const HEAVY_CLIENTS = 99;

/**
 * A detail responder for the 200-row arms: the heavy BSSID answers `detailManyClients(99)`,
 * every other BSSID the three-client detail in the requested disclosure.
 */
function heavyResponder(heavyBssid: string) {
  return (bssid: string, search: string): DetailResponse =>
    bssid === heavyBssid
      ? { status: 200, body: { ...detailManyClients(HEAVY_CLIENTS), bssid } }
      : answerDetail(bssid, search);
}

/** Every open detail row shows its caption, i.e. its NetworkDetail has data. */
function captionsShown(container: HTMLElement, indices: number[]): void {
  for (const i of indices) {
    expect(
      required(container, `detail-${i}`).querySelector("caption")?.textContent,
      `detail-${i} has not rendered its client table`,
    ).toMatch(/^Associated clients · /);
  }
}

describe("TBL-06 expands — Arm A (structural)", () => {
  it("the options object carries no expansion machinery, and state has no `expanded`", async () => {
    await renderExpandable();
    const options = lastOptions() as unknown as Record<string, unknown>;
    // Non-empty subject first: this is a real, configured options object.
    expect(options.getCoreRowModel).toBeDefined();
    expect(options.columns).toBe(networkColumns);
    for (const key of ["getExpandedRowModel", "getRowCanExpand", "onExpandedChange", "getRowId"]) {
      expect(key in options, `${key} was handed to useReactTable`).toBe(false);
    }
    const state = options.state as Record<string, unknown>;
    expect(Object.keys(state).length, "state is empty, so the absence is vacuous").toBeGreaterThan(0);
    expect("expanded" in state).toBe(false);
  });

  it("the column model keeps module identity across open and close toggles", async () => {
    const { container } = await renderExpandable();
    const before = seen.options.length;
    const user = userEvent.setup();
    for (const i of [0, 4, 9]) {
      await user.click(required(container, `expand-${i}`));
      await waitFor(() => required(container, `detail-${i}`));
    }
    for (const i of [0, 4, 9]) {
      await user.click(required(container, `expand-${i}`));
      expect(node(container, `detail-${i}`)).toBeNull();
    }
    // Guard: the toggles really re-rendered the route, so there is something to check.
    expect(seen.options.length).toBeGreaterThan(before);
    for (const options of seen.options) {
      expect((options as TableOptions<NetworkRow>).columns).toBe(networkColumns);
    }
  });

  it("D-113: opening ten rows at ?size=200 (one of them 99 clients) issues ten details and ZERO page requests", async () => {
    const rows = rowsFor(200);
    const fetchMock = stubFetch(rows, POPULATION, heavyResponder(rows[HEAVY_ROW].bssid));
    const { container } = renderTable("/app/sessions/1/networks?size=200");
    await waitFor(() => expect(bodyRows(container)).toHaveLength(200));
    const pagesBefore = networkRequests(fetchMock).length;
    expect(pagesBefore, "the page did load, so 'unchanged' means something").toBe(1);

    const user = userEvent.setup();
    for (const i of TEN_OPEN) await user.click(required(container, `expand-${i}`));
    await waitFor(() => captionsShown(container, TEN_OPEN));
    expect(
      required(container, `detail-${HEAVY_ROW}`).querySelector("caption")?.textContent,
    ).toBe(`Associated clients · ${HEAVY_CLIENTS}`);
    await act(async () => {});

    expect(networkRequests(fetchMock)).toHaveLength(pagesBefore);
    expect(detailRequests(fetchMock)).toHaveLength(10);
  });
});

/**
 * The expansion budget, jsdom proxy (same caveats as the 200-row Arm C above: no layout,
 * no paint, a jsdom millisecond is not a browser millisecond).
 *
 * MEASURED FIRST, then multiplied (D-690, re-measured 2026-10-29, budget temporarily 0).
 * Eight figures: opening the ten warm rows measured, isolated `-t`, 157.4 / 150.1 / 150.2 /
 * 212.3 / 147.9 ms, full-file 148.6 / 152.5 ms, whole frontend suite (parallel workers)
 * 305.2 ms. Worst 305.2 ms, median 151.35 ms. The budget is 1530 ms: 5x the worst of eight,
 * rounded (D-690, replacing the 07-09 5x-median rule). 1-minute load average 3.35 before
 * the batch, 4.0 to 4.7 during the isolated and full-file runs, 4.12 at the start of the
 * suite run and 17.94 at its end.
 *
 * The 2x worst/median check (D-690) was waived by the operator on 2026-10-29: the suite
 * figure is 2.02x the median (it reproduced, 304.5 ms earlier). A diagnostic suite run with
 * `--maxWorkers=1` (load 1.67 at start, 2.40 at end) measured 124.7 ms, below the isolated
 * median, which confirmed parallel-worker contention rather than a render defect.
 *
 * Why the isolated median doubled from 07-09's ~72 ms (WR-01, 28-REVIEW). Re-measured
 * 2026-10-31, isolated `-t`, eight runs each, 1-minute load average 3.8 to 5.0: HEAD measured
 * a median of 154.1 ms (worst 160.8 ms), and the 07-09 commit 38e34c05, checked out and run
 * the same day, 77.85 ms (worst 80.3 ms). So the machine accounts for about 8% and the rest
 * is code. No vitest, jsdom, React or TanStack version changed in the lockfile since 07-09.
 * A `git bisect` over frontend commits (three runs a step, 110 ms threshold) shows gradual
 * growth to about 100 ms through phases 09 and 10, then one step of about 28 ms at 87d07df2
 * (11-08), which gave every cell of the clients sub-table an explicit role and an aria-hidden
 * term span (the heavy row opens 99 clients); later work took it the rest of the way. The
 * measured DOM grew; no render defect was found.
 *
 * What this budget does NOT guard. With `DataRow` un-memoized (a temporary local edit,
 * reverted), this test measured a median of 334.8 ms (worst 359.8 ms) over eight runs, far
 * inside 1530 ms, so the wall clock cannot catch the T-07-35 defect. The guard for T-07-35 is
 * the structural test in the describe block below, "toggling one row re-renders at most one
 * data row", which failed against the same un-memoized edit (50 data rows re-rendered against
 * a limit of 1). This budget only bounds gross slowdowns of the jsdom proxy.
 */
const EXPAND_BUDGET_MS = 1530;

describe("TBL-06 expands — Arm C (jsdom proxy, labelled as one)", () => {
  it("toggling one row re-renders at most one data row (memoized DataRow, T-07-35)", async () => {
    const { container } = await renderExpandable();
    // ANTI-VACUITY FLOOR: the counter reaches the cell `columns.tsx` renders. If this
    // read 0 the mock would be a copy nothing calls and `<= 1` below would be vacuous.
    expect(renders.ssid).toBeGreaterThanOrEqual(PAGE_SIZE);
    renders.ssid = 0;

    await userEvent.setup().click(required(container, "expand-7"));
    await waitFor(() =>
      expect(required(container, "detail-7").querySelector("caption")?.textContent).toBe(
        "Associated clients · 3",
      ),
    );
    expect(renders.ssid, "a toggle re-rendered more than the toggled row").toBeLessThanOrEqual(1);
  });

  it("opening ten warm rows at ?size=200, one of them 99 clients, stays inside the budget", async () => {
    const url = "/app/sessions/1/networks?size=200";
    const rows = rowsFor(200);
    stubFetch(rows, POPULATION, heavyResponder(rows[HEAVY_ROW].bssid));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    // Warm the page AND the ten details, then throw the render away: the measured opens
    // below read the cache and are renders, not round trips.
    const warm = renderWithClient(client, url);
    await waitFor(() => expect(bodyRows(warm.container)).toHaveLength(200));
    for (const i of TEN_OPEN) fireEvent.click(required(warm.container, `expand-${i}`));
    await waitFor(() => captionsShown(warm.container, TEN_OPEN));
    warm.unmount();

    const { container } = renderWithClient(client, url);
    expect(bodyRows(container)).toHaveLength(200);

    const started = performance.now();
    for (const i of TEN_OPEN) fireEvent.click(required(container, `expand-${i}`));
    const elapsed = performance.now() - started;

    // ---- ANTI-VACUITY, BEFORE THE CLOCK IS CONSULTED ----
    const body = required(container, "network-rows");
    expect(body.querySelectorAll(":scope > tr[data-bssid]")).toHaveLength(200);
    expect(body.querySelectorAll(':scope > tr[data-testid^="detail-"]')).toHaveLength(10);
    captionsShown(container, TEN_OPEN);
    expect(
      required(container, `detail-${HEAVY_ROW}`).querySelectorAll(
        ".network-detail__clients tbody tr",
      ),
    ).toHaveLength(HEAVY_CLIENTS);

    // ---- and only now the proxy ----
    expect(
      elapsed,
      `opening ten rows took ${elapsed.toFixed(1)} ms against a ${EXPAND_BUDGET_MS} ms jsdom-proxy budget`,
    ).toBeLessThan(EXPAND_BUDGET_MS);
    await act(async () => {});
  });
});

/* ================== 07-09: D-125 end to end — redacting purges revealed names (T-07-31) */

describe("D-125 end to end — redacting purges revealed names", () => {
  /** The `["network", *, "revealed"]` entries in the route's own cache. */
  function revealedEntries(queryClient: QueryClient) {
    return queryClient
      .getQueryCache()
      .findAll({ queryKey: ["network"] })
      .filter((query) => query.queryKey[2] === "revealed");
  }

  it("unchecking the switch removes every name from DOM and cache, and the next request carries no opt-in", async () => {
    const { container, fetchMock, rows, queryClient } = await renderExpandable();
    const user = userEvent.setup();
    await user.click(required(container, "expand-0"));

    // The revealed names, recorded from the DOM once they are on screen.
    const names = await waitFor(() => {
      const found = Array.from(required(container, "detail-0").querySelectorAll("li")).map(
        (li) => li.textContent ?? "",
      );
      expect(found, "no probed SSID is listed yet").toContain("Office-Guest");
      return found;
    });
    expect(names.length).toBeGreaterThan(0);
    for (const name of names) expect(container.textContent).toContain(name);
    // Guard: the census below has a subject — the revealed entry IS in the cache now.
    expect(revealedEntries(queryClient)).toHaveLength(1);
    const detailsBefore = detailRequests(fetchMock).length;

    await user.click(required(container, "probe-disclosure-input"));
    expect(probeChecked(container)).toBe(false);

    // (1) Synchronously after the click's act: no revealed entry survives in the cache.
    expect(revealedEntries(queryClient)).toEqual([]);

    // (2) The DOM carries none of the names, and the cell reads the redacted count.
    await waitFor(() => {
      const cells = Array.from(
        required(container, "detail-0").querySelectorAll(".network-detail__clients tbody tr"),
        // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell leads with an aria-hidden term
        // span (the stacked-block label below 640); read the value without it.
      ).map((tr) => {
        const cell = (tr as HTMLTableRowElement).cells[4]?.cloneNode(true) as HTMLElement | undefined;
        cell?.querySelectorAll(".network-detail__term").forEach((t) => t.remove());
        return cell?.textContent;
      });
      expect(cells).toContain("redacted (2 probed SSIDs)");
    });
    for (const name of names) expect(container.textContent).not.toContain(name);

    // (3) The request that replaced it carries no query string at all.
    const details = detailRequests(fetchMock);
    expect(details.length).toBeGreaterThan(detailsBefore);
    expect(details.at(-1)).toBe(`/networks/${encodeURIComponent(rows[0].bssid)}`);
    expect(details.at(-1)).not.toContain("?");

    // (4) The row is still open.
    expect(expanded(container, 0)).toBe("true");
    expect(revealedEntries(queryClient)).toEqual([]);

    // POSITIVE CONTROL: re-checking brings the names back through a fresh opt-in request.
    const revealsBefore = details.filter((u) => u.includes("?reveal_probes=true")).length;
    await user.click(required(container, "probe-disclosure-input"));
    expect(probeChecked(container)).toBe(true);
    await waitFor(() => {
      for (const name of names) expect(container.textContent).toContain(name);
    });
    expect(
      detailRequests(fetchMock).filter((u) => u.includes("?reveal_probes=true")).length,
    ).toBe(revealsBefore + 1);
  });
});

/* ======================== 07.2 D-162: the PQC filter in the route (Plan 06) */

/** UI-SPEC § Every State, verbatim: the one sentence the `pqc_safe` zero adds. */
const PQC_SAFE_SENTENCE =
  "No network can be PQC-safe yet: PROWL's allowlist of post-quantum key establishments " +
  "is empty, because no deployed Wi-Fi key establishment qualifies today.";

describe("the PQC filter in the route (07.2 D-162, criterion 4)", () => {
  async function renderZero(url: string) {
    const fetchMock = stubStates({ networks: [page({ rows: [], total: 0 })] });
    const view = renderTable(url);
    await waitFor(() => required(view.container, "zero-no-match"));
    return { ...view, fetchMock };
  }

  it("sends `pqc` to the API as `pqc`", async () => {
    const { fetchMock } = await renderZero("/app/sessions/1/networks?pqc=unknown");
    const sent = networkRequests(fetchMock);
    expect(sent.length).toBeGreaterThan(0);
    const query = new URLSearchParams(sent[sent.length - 1].split("?")[1] ?? "");
    expect(query.getAll("pqc")).toEqual(["unknown"]);
  });

  it("pqc=pqc_safe with zero matches: the § C body adds the allowlist sentence", async () => {
    const { container } = await renderZero("/app/sessions/1/networks?pqc=pqc_safe");
    expect(zeroHeading(container, "zero-no-match")).toBe("No networks match these filters");
    expect(zeroBody(container, "zero-no-match")).toBe(
      "This session holds 3,706 networks. None of them match PQC = PQC-safe. " +
        `${PQC_SAFE_SENTENCE} Clear the filters to see the full table.`,
    );
  });

  it("the sentence holds whatever other filters are active", async () => {
    const { container } = await renderZero(
      "/app/sessions/1/networks?security=wep&pqc=pqc_safe",
    );
    expect(zeroBody(container, "zero-no-match")).toBe(
      "This session holds 3,706 networks. None of them match Security = WEP · PQC = PQC-safe. " +
        `${PQC_SAFE_SENTENCE} Clear the filters to see the full table.`,
    );
  });

  it("WR-04: the sentence is the SERVER's fact -- a non-empty allowlist drops it", async () => {
    stubStates({ networks: [page({ rows: [], total: 0, pqcSafeAllowlistSize: 1 })] });
    const { container } = renderTable("/app/sessions/1/networks?pqc=pqc_safe");
    await waitFor(() => required(container, "zero-no-match"));
    expect(zeroBody(container, "zero-no-match")).toBe(
      "This session holds 3,706 networks. None of them match PQC = PQC-safe. " +
        "Clear the filters to see the full table.",
    );
    expect(container.textContent).not.toContain("allowlist");
  });

  it("any other zero-match body is byte-unchanged (pqc=unknown)", async () => {
    const { container } = await renderZero("/app/sessions/1/networks?pqc=unknown");
    expect(zeroBody(container, "zero-no-match")).toBe(
      "This session holds 3,706 networks. None of them match PQC = Unknown. " +
        "Clear the filters to see the full table.",
    );
  });

  it("the empty state's Clear filters drops pqc and keeps hide, sort, dir and size", async () => {
    const { container } = await renderZero(
      "/app/sessions/1/networks?pqc=pqc_safe&hide=vendor&sort=essid&dir=asc&size=100",
    );
    // Positive control: the key really was in the URL before the click.
    expect(decodedUrl(container).get("pqc")).toBe("pqc_safe");
    await userEvent
      .setup()
      .click(required(container, "zero-no-match").querySelector("button") as HTMLElement);
    await waitFor(() => expect(decodedUrl(container).has("pqc")).toBe(false));
    const url = decodedUrl(container);
    expect(url.get("hide")).toBe("vendor");
    expect(url.get("sort")).toBe("essid");
    expect(url.get("dir")).toBe("asc");
    expect(url.get("size")).toBe("100");
    for (const key of ["q", "security", "band", "hide_self", "page"]) {
      expect(url.has(key), key).toBe(false);
    }
  });

  it("a FilterBar emission that changes q AND pqc PUSHES, so Back returns to it", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?q=abc&pqc=unknown");
    expect(required(container, "url-navtype").textContent).toBe("POP");
    const user = userEvent.setup();
    await user.click(required(container, "filter-clear"));
    await waitFor(() => expect(required(container, "url-search").textContent).toBe("?k=ref-drive-2025-09-16"));
    expect(required(container, "url-navtype").textContent).toBe("PUSH");

    await user.click(required(container, "history-back"));
    await waitFor(() => expect(decodedUrl(container).get("pqc")).toBe("unknown"));
    expect(decodedUrl(container).get("q")).toBe("abc");
    expect(required(container, "url-navtype").textContent).toBe("POP");
  });

  it("a plain search keystroke under a pqc filter still REPLACES", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?pqc=unknown");
    fireEvent.change(required(container, "filter-search"), { target: { value: "cafe" } });
    await waitFor(() => expect(decodedUrl(container).get("q")).toBe("cafe"));
    expect(required(container, "url-navtype").textContent).toBe("REPLACE");
    expect(decodedUrl(container).get("pqc")).toBe("unknown");
  });
});

/* ================================ 07.2: the PQC headers (D-156, D-158, D-159-D-161) */

describe("07.2 PQC headers", () => {
  /** UI-SPEC § 2, exact. Literals here, so a drifted column definition goes RED. */
  const PQC_TITLE =
    "Post-quantum risk, decided from the key establishment this network advertises. Public-key exchanges (WPA3-SAE, OWE, 802.1X/Enterprise) fall to Shor's algorithm, so they are more exposed here than WPA2-PSK, whose symmetric key Grover's algorithm only weakens.";
  const PQC_BITS_TITLE =
    "Effective post-quantum strength in bits: the weakest cipher a client can negotiate, with its key length halved by an idealised Grover search. Shown only where key establishment is symmetric (PSK). A public-key exchange falls to Shor's algorithm and a broken network has no strength to quote, so neither gets a figure. ≈ marks a figure read from airodump's CSV, where the cipher's key size was not captured. Sorts weakest first; unknown sorts last.";
  const PQC_NIST_TITLE =
    "An interpretation, not an assessment. NIST defined its security levels for candidate post-quantum algorithms, benchmarked against AES key search (L1 = AES-128, L5 = AES-256). No network here was assessed against a NIST process. The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer. — (none) means the key exchange falls to Shor's algorithm, or the network is broken today.";

  const TWELVE_IDS = [
    "essid",
    "vendor",
    "channel",
    "band",
    "security_class",
    "pqc",
    "pqc_bits",
    "pqc_nist",
    "pmf",
    "state",
    "collector",
    "kismet_type",
    "mobile",
    "best_power",
  ];

  it("the three PQC sort buttons carry their UI-SPEC § 2 titles; the six original buttons carry none (D-158)", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=");
    expect(required(container, "sort-pqc").getAttribute("title")).toBe(PQC_TITLE);
    expect(required(container, "sort-pqc_bits").getAttribute("title")).toBe(PQC_BITS_TITLE);
    expect(required(container, "sort-pqc_nist").getAttribute("title")).toBe(PQC_NIST_TITLE);
    // D-158's interpretation framing leads the NIST title.
    expect(required(container, "sort-pqc_nist").getAttribute("title")).toMatch(
      /^An interpretation, not an assessment\./,
    );
    for (const id of ["essid", "vendor", "channel", "band", "security_class", "best_power"]) {
      expect(required(container, `sort-${id}`).hasAttribute("title"), id).toBe(false);
    }
  });

  it("an unsorted click on PQC sorts asc (weakest first); a second click sorts desc (D-156, UI-SPEC 18k)", async () => {
    const { container, fetchMock } = await renderPopulated();
    const user = userEvent.setup();
    await user.click(required(container, "sort-pqc"));
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?sort=pqc&dir=asc&k=ref-drive-2025-09-16"),
    );
    await waitFor(() =>
      expect(networkRequests(fetchMock).some((u) => u.includes("sort=pqc"))).toBe(true),
    );
    await user.click(required(container, "sort-pqc"));
    // `dir=desc` is the default, so it is absent from the URL (D-82).
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?sort=pqc&k=ref-drive-2025-09-16"),
    );
  });

  it("sorting by the hidden PQ bits column shows the hidden-sort disclosure with Show column (D-161)", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?sort=pqc_bits&dir=asc",
    );
    // Guard: the fresh default really hides the bits column.
    expect(node(container, "sort-pqc_bits")).toBeNull();
    const line = required(container, "sort-disclosure");
    expect(line.querySelector("p")?.textContent).toBe(
      "Sorted by PQ bits, ascending (column hidden)",
    );
    expect(required(container, "sort-disclosure-show").textContent).toBe("Show column");
  });

  it("?hide= renders all twelve headers in column order (D-160, A-07.3-1, 24 D-581)", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=");
    expect(headerIds(container)).toEqual(TWELVE_IDS);
    expect(colIds(container)).toEqual(TWELVE_IDS);
    expect(renderedHeaders(container)).toEqual([
      "SSID",
      "Vendor",
      "Channel",
      "Band",
      "Security",
      "PQC",
      "PQ bits",
      "≈ NIST level",
      "PMF",
      "State",
      "Collector",
      "Kismet type",
      "Mobile",
      "Power",
    ]);
    for (const row of bodyRows(container)) expect(row.children).toHaveLength(14);
  });

  it("?hide=vendor renders nine headers, with PQ bits and ≈ NIST level shown (D-160)", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=vendor");
    expect(headerIds(container)).toEqual(TWELVE_IDS.filter((id) => id !== "vendor"));
    expect(required(container, "sort-pqc_bits")).not.toBeNull();
    expect(required(container, "sort-pqc_nist")).not.toBeNull();
  });
});

describe("07.3 State is sortable and hideable only -- no filter key (D-181, CONTEXT Deferred)", () => {
  it("test_state_has_no_filter_key: `?state=KS` sends no state parameter and renders the default table", async () => {
    const { container, fetchMock } = await renderPopulated("/app/sessions/1/networks?state=KS");
    const requests = networkRequests(fetchMock);
    // Guard: the page request was made, so the absence claim below has a live subject.
    expect(requests).toHaveLength(1);
    expect(requests[0]).toContain("sort=best_power");
    const params = new URLSearchParams(requests[0].split("?")[1] ?? "");
    expect(params.has("state")).toBe(false);
    expect(requests[0]).not.toContain("KS");
    // The unrecognised key changes nothing on screen: the eight default headers.
    expect(headerIds(container)).toEqual(DEFAULT_IDS);
    expect(node(container, "network-refused")).toBeNull();
  });
});

/* ============== 07.3: the track-state heading line (D-177, D-178, A-07.3-7) */

describe("07.3 the track-state heading line under the table heading (D-178)", () => {
  /** Render with a given session body; wait for the header to land. */
  async function renderWithTrack(trackStates: unknown, omit = false) {
    const body = omit ? { card: cardHappy } : { card: cardHappy, track_states: trackStates };
    stubStates({
      session: { status: 200, body },
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
    });
    const view = renderTable();
    await waitFor(() => required(view.container, "network-table-header"));
    return view;
  }

  function line(container: HTMLElement): HTMLElement {
    return required(container, "track-states");
  }

  it("one entry: the third header child, a <p> with the subline classes, singular prefix, full name", async () => {
    const { container } = await renderWithTrack(trackStatesOne);
    const header = required(container, "network-table-header");
    expect(header.children).toHaveLength(3);
    const p = line(container);
    expect(header.children[2]).toBe(p);
    expect(p.tagName).toBe("P");
    expect(p.className).toBe("network-table__subline network-table__states");
    expect(p.getAttribute("data-track-states")).toBe("states");
    expect(p.textContent).toBe("State on the GPS track: Utah");
    expect(p.getAttribute("title")).toBe(trackStatesLine(trackStatesOne).title);
    expect(p.getAttribute("title")).toBe(
      "Every US state or territory the GPS track passed through, in order of first entry, " +
        "from 1,200 track fixes checked offline against the bundled Census boundary file " +
        "with a 250 m tolerance. Each network's own State column comes from its position, " +
        "not from this line.",
    );
    const spans = Array.from(p.querySelectorAll("span[data-code]"));
    expect(spans.map((s) => s.getAttribute("data-code"))).toEqual(["UT"]);
    // Adds no tab stop and no role.
    expect(p.hasAttribute("tabindex")).toBe(false);
    expect(p.hasAttribute("role")).toBe(false);
    expect(p.querySelectorAll("button, a, [tabindex]")).toHaveLength(0);
  });

  it("multi: plural prefix, entries in SERVER order, the near entry in warning tone with (near boundary)", async () => {
    const { container } = await renderWithTrack(trackStatesMulti);
    const p = line(container);
    expect(p.textContent).toBe("States on the GPS track: Utah, Idaho, Wyoming (near boundary)");
    const spans = Array.from(p.querySelectorAll("span[data-code]"));
    expect(spans.map((s) => s.getAttribute("data-code"))).toEqual(["UT", "ID", "WY"]);
    expect(spans.map((s) => s.textContent)).toEqual(["Utah", "Idaho", "Wyoming (near boundary)"]);
    const near = spans[2];
    expect(near.className).toBe("network-table__states-near");
    expect(near.getAttribute("data-near-boundary")).toBe("true");
    for (const plain of spans.slice(0, 2)) {
      expect(plain.hasAttribute("class")).toBe(false);
      expect(plain.hasAttribute("data-near-boundary")).toBe(false);
    }
    expect(p.getAttribute("title")).toBe(trackStatesLine(trackStatesMulti).title);
    expect(p.getAttribute("title")).toContain(
      "(near boundary) marks a state the track came within 250 m of without any track " +
        "fix inside it. 14 track fixes were within the tolerance of a boundary.",
    );
  });

  it("an outside entry reads `outside US` in its server position, with an empty data-code", async () => {
    const { container } = await renderWithTrack(trackStatesWithOutside);
    const p = line(container);
    expect(p.textContent).toBe("States on the GPS track: Utah, outside US, Idaho");
    const spans = Array.from(p.querySelectorAll("span[data-code]"));
    expect(spans.map((s) => s.getAttribute("data-code"))).toEqual(["UT", "", "ID"]);
    expect(spans[1].textContent).toBe("outside US");
    expect(spans[1].hasAttribute("class")).toBe(false);
    expect(p.getAttribute("title")).toBe(trackStatesLine(trackStatesWithOutside).title);
    expect(p.getAttribute("title")).toContain(
      "outside US marks 9 track fixes on no US state or territory's land in the boundary " +
        "file and more than 250 m from any of it. That file follows the shoreline, so open " +
        "water such as a ferry crossing can read outside US; a fix off the shore but within " +
        "250 m of land counts as near boundary instead.",
    );
  });

  it("no_track: an aria-hidden ⊘, the D-12 phrase, and the § 3 no_track title", async () => {
    const { container } = await renderWithTrack(trackStatesNoTrack);
    const p = line(container);
    expect(p.getAttribute("data-track-states")).toBe("no_track");
    const glyph = p.querySelector('span[aria-hidden="true"]');
    expect(glyph?.textContent).toBe("⊘");
    expect(p.textContent).toBe("⊘ no GPS track, so no state is attributed");
    expect(p.getAttribute("title")).toBe(
      "This session has no GPS track, so PROWL places no network in it and attributes no " +
        "state. Every network's State reads not located.",
    );
    expect(p.querySelectorAll("span[data-code]")).toHaveLength(0);
    expect(p.querySelector(".unknown")).toBeNull();
  });

  it.each([
    ["null", null, false, "absent", "the server returned no track state set for this session"],
    ["absent", undefined, true, "absent", "the server returned no track state set for this session"],
    ["empty", trackStatesEmpty, false, "empty", "the server returned no states for this GPS track"],
  ] as const)(
    "defensive (%s): plural prefix then an UnknownValue carrying the § 3 title",
    async (_label, value, omit, kind, title) => {
      const { container } = await renderWithTrack(value, omit);
      const p = line(container);
      expect(p.getAttribute("data-track-states")).toBe(kind);
      expect(p.textContent).toBe("States on the GPS track: —");
      const dash = p.querySelector(".unknown");
      expect(dash).not.toBeNull();
      expect(dash?.getAttribute("title")).toBe(title);
      expect(dash?.getAttribute("role")).toBe("img");
      expect(p.querySelectorAll("span[data-code]")).toHaveLength(0);
    },
  );

  it("an unknown kind prints the server's word raw, titled `track_states: {kind}`, never as a class", async () => {
    const { container } = await renderWithTrack(trackStatesOtherKind);
    const p = line(container);
    expect(p.textContent).toBe("States on the GPS track: future_kind");
    expect(p.getAttribute("title")).toBe("track_states: future_kind");
    expect(p.getAttribute("data-track-states")).toBe("other");
    expect(p.className).toBe("network-table__subline network-table__states");
    expect(container.innerHTML).not.toContain('class="future_kind');
  });

  it("while the session read is in flight, no header and so no heading line renders", async () => {
    const fetchMock = stubStates({
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
      deferSession: true,
    });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));
    expect(node(container, "network-table-header")).toBeNull();
    expect(node(container, "track-states")).toBeNull();
    await act(async () => fetchMock.releaseSession());
    await waitFor(() => required(container, "track-states"));
    expect(line(container).textContent).toBe("State on the GPS track: Utah");
  });

  describe("NetworkTable.css -- the heading line rules (tokens only)", () => {
    const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
    function rule(selector: string): string {
      const at = css.indexOf(`${selector} {`);
      expect(at, `no rule for ${selector}`).toBeGreaterThanOrEqual(0);
      return css.slice(at, css.indexOf("}", at) + 1);
    }

    it(".network-table__states-near is warning-toned; every entry is nowrap; no px literal", () => {
      const near = rule(".network-table__states-near");
      expect(near).toContain("color: var(--color-warning)");
      const entry = rule(".network-table__states [data-code]");
      expect(entry).toContain("white-space: nowrap");
      expect(near).not.toMatch(/\dpx/);
      expect(entry).not.toMatch(/\dpx/);
    });
  });
});

/* ====== 07.3: the State column in the route (E-07.3-1, D-179..D-181, Interaction Contract) */

describe("07.3 the State column in the route (E-07.3-1, D-181)", () => {
  function focusedTestid(): string | null {
    return document.activeElement?.getAttribute("data-testid") ?? null;
  }

  async function openPanel(
    container: HTMLElement,
    user: ReturnType<typeof userEvent.setup>,
  ): Promise<HTMLElement> {
    await user.click(required(container, "columns-button"));
    return await waitFor(() => required(container, "columns-panel"));
  }

  function lastQuery(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams {
    const sent = networkRequests(fetchMock);
    expect(sent.length).toBeGreaterThan(0);
    return new URLSearchParams(sent[sent.length - 1].split("?")[1] ?? "");
  }

  it("only the State th and the State tds carry the --state padding class", async () => {
    const { container } = await renderPopulated("/app/sessions/1/networks?hide=");
    const ths = Array.from(container.querySelectorAll<HTMLElement>(".network-table__th"));
    expect(ths).toHaveLength(14);
    for (const th of ths) {
      const id = th.getAttribute("data-sort-id");
      expect(th.classList.contains("network-table__th--state"), `th ${id}`).toBe(id === "state");
    }
    const stateIndex = ths.findIndex((th) => th.getAttribute("data-sort-id") === "state");
    expect(stateIndex).toBe(9);
    const rows = bodyRows(container);
    expect(rows).toHaveLength(PAGE_SIZE);
    for (const tr of rows) {
      const cells = Array.from(tr.children);
      expect(cells).toHaveLength(14);
      cells.forEach((cell, index) => {
        expect(cell.classList.contains("network-table__td--state"), `cell ${index}`).toBe(
          index === stateIndex,
        );
      });
    }
  });

  it("source census: the column class comes from a fixed Object.hasOwn lookup, never wire text (T-07.3-30)", () => {
    const src = networkTableTsxRaw.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    expect(src).toContain("Object.hasOwn(COLUMN_CLASS");
    // Every template literal building a class: no interpolation reads a geo, track_states
    // or row field.
    const templates = src.match(/`[^`]*network-table__[^`]*`/g) ?? [];
    expect(templates.length).toBeGreaterThan(0);
    for (const t of templates) {
      for (const [, expr] of t.matchAll(/\$\{([^}]*)\}/g)) {
        expect(expr, t).not.toMatch(/geo|track|row\.original|getValue|original\./);
      }
    }
    // The raw-HTML prop itself is censused across src by phase7Census (named there only).
  });

  it("CSS: the State th sort button and the State td pad inline at --space-sm; every other td keeps --space-md", () => {
    const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
    // Anchored at a line start, so `.network-table__sort` cannot match the descendant
    // selector `.network-table__th--right .network-table__sort`.
    function rule(selector: string): string {
      const at = css.indexOf(`\n${selector} {`);
      expect(at, `no rule for ${selector}`).toBeGreaterThanOrEqual(0);
      return css.slice(at, css.indexOf("}", at) + 1);
    }
    expect(rule(".network-table__th--state .network-table__sort")).toContain(
      "padding-inline: var(--space-sm)",
    );
    expect(rule(".network-table__td--state")).toContain("padding-inline: var(--space-sm)");
    expect(css.match(/padding-inline: var\(--space-sm\)/g)).toHaveLength(2);
    expect(rule(".network-table__td,\n.network-table__rowhead")).toContain(
      "padding: var(--space-sm) var(--space-md)",
    );
    expect(rule(".network-table__sort")).toContain("padding: 0 var(--space-md)");
  });

  it("the State sort button carries STATE_HEADER_TITLE; the six original buttons carry none", async () => {
    const { container } = await renderPopulated();
    const title = required(container, "sort-state").getAttribute("title");
    expect(title).toBe(STATE_HEADER_TITLE);
    expect(title).toMatch(
      /^The US state or territory this network's position falls in, decided offline against a Census boundary file bundled with PROWL\. No geocoding service is used\./,
    );
    expect(title).toMatch(
      /Sorts A to Z, then uncertain, then outside US; networks with no position sort last\.$/,
    );
    for (const id of ["essid", "vendor", "channel", "band", "security_class", "best_power"]) {
      expect(required(container, `sort-${id}`).hasAttribute("title"), id).toBe(false);
    }
  });

  it("an unsorted State click sorts asc (page to 1, caret on State only); a second click sorts desc", async () => {
    const { container, fetchMock } = await renderPopulated("/app/sessions/1/networks?page=2");
    const user = userEvent.setup();
    await user.click(required(container, "sort-state"));
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?sort=state&dir=asc&k=ref-drive-2025-09-16"),
    );
    await waitFor(() => expect(lastQuery(fetchMock).get("sort")).toBe("state"));
    expect(lastQuery(fetchMock).get("dir")).toBe("asc");
    const sorted = Array.from(container.querySelectorAll(".network-table__th")).filter(
      (th) => th.getAttribute("aria-sort") !== "none",
    );
    expect(sorted.map((th) => th.getAttribute("data-sort-id"))).toEqual(["state"]);
    expect(sorted[0].getAttribute("aria-sort")).toBe("ascending");

    await user.click(required(container, "sort-state"));
    // `dir=desc` is the default, so it is absent from the URL (D-82).
    await waitFor(() =>
      expect(required(container, "url-search").textContent).toBe("?sort=state&k=ref-drive-2025-09-16"),
    );
    await waitFor(() => expect(lastQuery(fetchMock).get("dir")).toBe("desc"));
    expect(lastQuery(fetchMock).get("sort")).toBe("state");
  });

  it.each([
    ["?sort=state&dir=asc&hide=state", "Sorted by State, ascending (column hidden)"],
    ["?sort=state&dir=desc&hide=state", "Sorted by State, descending (column hidden)"],
  ])("%s discloses the hidden sort with Show column", async (search, copy) => {
    const { container } = await renderPopulated(`/app/sessions/1/networks${search}`);
    expect(node(container, "sort-state")).toBeNull();
    expect(required(container, "sort-disclosure").querySelector("p")?.textContent).toBe(copy);
    expect(required(container, "sort-disclosure-show").textContent).toBe("Show column");
  });

  it("test_state_disclosure_show_column: writes hide= (empty), keeps sort and dir and page, focuses the State header", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?sort=state&dir=desc&hide=state&page=2",
    );
    await userEvent.setup().click(required(container, "sort-disclosure-show"));
    await waitFor(() => expect(decodedUrl(container).get("hide")).toBe(""));
    const url = decodedUrl(container);
    expect(url.get("sort")).toBe("state");
    // desc is the default direction, written as an absent `dir` (D-82).
    expect(url.get("dir") ?? "desc").toBe("desc");
    expect(url.get("page")).toBe("2");
    expect(required(container, "url-navtype").textContent).toBe("PUSH");
    const th = required(container, "sort-state").closest("th");
    expect(th?.getAttribute("aria-sort")).toBe("descending");
    expect(node(container, "sort-disclosure")).toBeNull();
    await waitFor(() => expect(focusedTestid()).toBe("sort-state"));
  });

  it("test_state_disclosure_clear_sort: drops sort, dir and page, keeps hide=state, and the next request carries no sort=state", async () => {
    const { container, fetchMock } = await renderPopulated(
      "/app/sessions/1/networks?sort=state&hide=state&page=3",
    );
    expect(lastQuery(fetchMock).get("sort")).toBe("state");
    await userEvent.setup().click(required(container, "sort-disclosure-clear"));
    await waitFor(() => expect(decodedUrl(container).has("sort")).toBe(false));
    const url = decodedUrl(container);
    expect(url.has("dir")).toBe(false);
    expect(url.has("page")).toBe(false);
    expect(url.get("hide")).toBe("state");
    await waitFor(() => expect(lastQuery(fetchMock).get("sort")).toBe("best_power"));
    expect(node(container, "sort-disclosure")).toBeNull();
    expect(node(container, "sort-state")).toBeNull();
  });

  it("test_state_show_all_columns_with_state_hidden: Show all columns writes hide= and renders twelve headers", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?hide=pqc_bits,pqc_nist,pmf,state,collector,kismet_type,mobile",
    );
    expect(headerIds(container)).not.toContain("state");
    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-show-all"));
    await waitFor(() => expect(decodedUrl(container).get("hide")).toBe(""));
    expect(headerIds(container)).toHaveLength(14);
    expect(headerIds(container)).toContain("state");
    expect(required(container, "columns-button").textContent).toBe("Columns");
  });

  it("test_state_toggle_back_to_default_omits_hide: showing State again from the default-plus-state set writes NO hide", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?hide=pqc_bits,pqc_nist,pmf,state,collector,kismet_type,mobile",
    );
    // Positive control: the key really was present.
    expect(decodedUrl(container).has("hide")).toBe(true);
    const user = userEvent.setup();
    await openPanel(container, user);
    await user.click(required(container, "columns-option-state"));
    await waitFor(() => expect(decodedUrl(container).has("hide")).toBe(false));
    expect(required(container, "url-search").textContent).toBe("?k=ref-drive-2025-09-16");
    expect(headerIds(container)).toEqual(DEFAULT_IDS);
    expect(required(container, "columns-button").textContent).toBe("Columns · 6 hidden");
  });

  it("test_state_clear_filters_keeps_sort_and_hide: the FilterBar Clear filters drops q only", async () => {
    const { container } = await renderPopulated(
      "/app/sessions/1/networks?q=abc&sort=state&dir=desc&hide=state",
    );
    await userEvent.setup().click(required(container, "filter-clear"));
    await waitFor(() => expect(decodedUrl(container).has("q")).toBe(false));
    const url = decodedUrl(container);
    expect(url.get("sort")).toBe("state");
    expect(url.get("dir") ?? "desc").toBe("desc");
    expect(url.get("hide")).toBe("state");
  });

  it("test_state_clear_filters_keeps_sort_and_hide: the empty state's Clear filters keeps sort=state, dir and hide", async () => {
    stubStates({ networks: [page({ rows: [], total: 0 })] });
    const { container } = renderTable(
      "/app/sessions/1/networks?q=abc&sort=state&dir=asc&hide=state",
    );
    await waitFor(() => required(container, "zero-no-match"));
    await userEvent
      .setup()
      .click(required(container, "zero-no-match").querySelector("button") as HTMLElement);
    await waitFor(() => expect(decodedUrl(container).has("q")).toBe(false));
    const url = decodedUrl(container);
    expect(url.get("sort")).toBe("state");
    expect(url.get("dir")).toBe("asc");
    expect(url.get("hide")).toBe("state");
  });

  it("test_state_reset_table_settings_clears_the_state_sort: on a 422 refusal, Reset drops sort and dir (hide kept, D-107)", async () => {
    const fetchMock = stubStates({
      networks: [
        { status: 422, body: REFUSAL_422_SORT },
        page({ rows: rowsFor(PAGE_SIZE), total: POPULATION }),
      ],
    });
    const { container } = renderTable("/app/sessions/1/networks?sort=state&hide=state");
    await waitFor(() => required(container, "error-panel"));
    expect(buttonLabels(required(container, "network-refused"))).toEqual([
      "Reset table settings",
    ]);
    expect(node(container, "blast-radius")).toBeNull();
    const before = networkRequests(fetchMock);
    expect(new URLSearchParams(before[0].split("?")[1] ?? "").get("sort")).toBe("state");
    await userEvent.setup().click(
      required(container, "network-refused").querySelector("button") as HTMLElement,
    );
    await waitFor(() => expect(decodedUrl(container).has("sort")).toBe(false));
    const url = decodedUrl(container);
    expect(url.has("dir")).toBe(false);
    // UI-SPEC Interaction Contract + D-107: Reset never touches hide.
    expect(url.get("hide")).toBe("state");
    await waitFor(() => expect(networkRequests(fetchMock).length).toBeGreaterThan(before.length));
    const sent = networkRequests(fetchMock);
    const last = new URLSearchParams(sent[sent.length - 1].split("?")[1] ?? "");
    expect(last.get("sort")).not.toBe("state");
  });

  it("negative control: a 500 on the same URL renders no Reset table settings button", async () => {
    stubStates({ networks: [{ status: 500, body: FAILURE_500_FIRST }] });
    const { container } = renderTable("/app/sessions/1/networks?sort=state&hide=state");
    await waitFor(() => required(container, "blast-radius"));
    expect(buttonLabels(required(container, "network-refused"))).toEqual([]);
  });

  it("test_state_is_not_a_search_keystroke_field: a sort change to State PUSHES, like every sort change", async () => {
    const { container } = await renderPopulated();
    expect(required(container, "url-navtype").textContent).toBe("POP");
    await userEvent.setup().click(required(container, "sort-state"));
    await waitFor(() => expect(decodedUrl(container).get("sort")).toBe("state"));
    expect(required(container, "url-navtype").textContent).toBe("PUSH");
  });
});

/* ===================================================== 11 cross-view links */

/**
 * Publishes the router's location STATE on the session list's route, so D-296's
 * `{ fromSession }` is read rather than assumed. `null` is what React Router reports for a
 * navigation that passed no state.
 */
function SessionsStateProbe() {
  const location = useLocation();
  return (
    <span data-testid="sessions-landed">{JSON.stringify(location.state ?? null)}</span>
  );
}

function renderCrossView(url: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter basename="/app" initialEntries={[url]}>
        <Routes>
          <Route path="/sessions/:id/networks" element={<NetworkTable />} />
          <Route path="/sessions" element={<SessionsStateProbe />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function linksRow(container: HTMLElement): HTMLAnchorElement[] {
  const row = container.querySelector(".network-table__links");
  expect(row).not.toBeNull();
  return Array.from(row!.querySelectorAll("a"));
}

function allHrefs(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("a")).map((a) => a.getAttribute("href") ?? "");
}

function hrefOf(container: HTMLElement, label: string): string | null {
  const a = Array.from(container.querySelectorAll("a")).find((x) => x.textContent === label);
  return a === undefined ? null : a.getAttribute("href");
}

async function clickBack(container: HTMLElement): Promise<string> {
  const back = Array.from(container.querySelectorAll("a")).find(
    (a) => a.textContent === "← Back to sessions",
  );
  expect(back).toBeDefined();
  await userEvent.setup().click(back!);
  const landed = await screen.findByTestId("sessions-landed");
  return landed.textContent ?? "";
}

describe("cross-view (D-290, D-294, D-296)", () => {
  async function populated(url: string) {
    const fetchMock = stubFetch(rowsFor(PAGE_SIZE));
    const view = renderCrossView(url);
    await waitFor(() => expect(screen.getByTestId("network-rows")).toBeTruthy());
    return { ...view, fetchMock };
  }

  it("the toolbar reads Back · View route map · View PQC posture, all secondary buttons", async () => {
    const { container } = await populated("/app/sessions/7/networks");
    const links = linksRow(container);
    expect(links.map((a) => a.textContent)).toEqual([
      "← Back to sessions",
      "View route map",
      "View PQC posture",
    ]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/app/sessions",
      "/app/sessions/7/map?k=ref-drive-2025-09-16",
      "/app/sessions/7/pqc?k=ref-drive-2025-09-16",
    ]);
    for (const a of links) expect(a.className).toBe("btn btn--secondary");
  });

  it("carries hide_self=true to both siblings when the table's URL has it", async () => {
    const { container } = await populated("/app/sessions/7/networks?hide_self=true");
    expect(hrefOf(container, "View route map")).toBe("/app/sessions/7/map?hide_self=true&k=ref-drive-2025-09-16");
    expect(hrefOf(container, "View PQC posture")).toBe("/app/sessions/7/pqc?hide_self=true&k=ref-drive-2025-09-16");
  });

  it("carries hide-self and NOTHING else: no q, sort, page or lens (D-292, D-293)", async () => {
    const { container } = await populated(
      "/app/sessions/7/networks?q=x&sort=ssid&page=2&hide_self=true",
    );
    expect(hrefOf(container, "View route map")).toBe("/app/sessions/7/map?hide_self=true&k=ref-drive-2025-09-16");
    expect(hrefOf(container, "View PQC posture")).toBe("/app/sessions/7/pqc?hide_self=true&k=ref-drive-2025-09-16");
  });

  it("an unrecognised hide_self token (`maybe`) folds off and carries nothing", async () => {
    const { container } = await populated("/app/sessions/7/networks?hide_self=maybe");
    expect(hrefOf(container, "View route map")).toBe("/app/sessions/7/map?k=ref-drive-2025-09-16");
    expect(hrefOf(container, "View PQC posture")).toBe("/app/sessions/7/pqc?k=ref-drive-2025-09-16");
  });

  it("D-403: the URL's k wins over the card's and rides the links", async () => {
    const { container } = await populated("/app/sessions/7/networks?k=other-key");
    expect(hrefOf(container, "View route map")).toBe("/app/sessions/7/map?k=other-key");
    expect(hrefOf(container, "View PQC posture")).toBe("/app/sessions/7/pqc?k=other-key");
  });

  it("D-416: the heading shows the display name and titles itself with the session key", async () => {
    const { container } = await populated("/app/sessions/7/networks");
    const h2 = required(container, "network-table-header").querySelector("h2")!;
    expect(h2.getAttribute("title")).toBe("session_key: ref-drive-2025-09-16");
  });

  it("Back to sessions lands on /sessions with { fromSession: 7 } in location state", async () => {
    const { container } = await populated("/app/sessions/7/networks");
    expect(await clickBack(container)).toBe(JSON.stringify({ fromSession: 7 }));
  });

  it("refused (404): only the back link, no state, no NaN or /app/app href", async () => {
    stubStates({
      session: { status: 404, body: REFUSAL_404 },
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
    });
    const { container } = renderCrossView("/app/sessions/999999/networks");
    await waitFor(() => required(container, "error-panel"));
    expect(Array.from(container.querySelectorAll("a")).map((a) => a.textContent)).toEqual([
      "← Back to sessions",
    ]);
    for (const href of allHrefs(container)) {
      expect(href).not.toContain("NaN");
      expect(href).not.toContain("/app/app");
    }
    expect(await clickBack(container)).toBe("null");
  });

  it.each(["abc", "1.5", "-1"])(
    "invalid id %s: no sibling link, Back carries no state, no junk href, no fetch",
    async (junk) => {
      const fetchMock = stubFetch(rowsFor(PAGE_SIZE));
      const { container } = renderCrossView(`/app/sessions/${junk}/networks`);
      await waitFor(() => expect(hrefOf(container, "← Back to sessions")).toBe("/app/sessions"));
      expect(hrefOf(container, "View route map")).toBeNull();
      expect(hrefOf(container, "View PQC posture")).toBeNull();
      const hrefs = allHrefs(container);
      expect(hrefs.length).toBeGreaterThan(0);
      for (const href of hrefs) {
        for (const bad of ["NaN", "/app/app", "1.5", "-1"]) expect(href).not.toContain(bad);
      }
      const sessionCalls = fetchMock.mock.calls
        .map((call) => String(call[0]))
        .filter((path) => path.includes("/sessions/"));
      expect(sessionCalls).toEqual([]);
      expect(await clickBack(container)).toBe("null");
    },
  );
});

describe("sticky header and 44 px sort headers (D-300, D-302, R-11-5, R-11-11, A-11-1, A-11-2)", () => {
  const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
  const STICKY_MEDIA = "@media (min-width: 640px) and (min-height: 480px)";

  /** The body of a top-level rule (the first `selector {` at a rule start). */
  function topRule(selector: string): string {
    const re = new RegExp(`(^|\\})\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{([^{}]*)\\}`);
    const m = css.match(re);
    expect(m, `${selector} is not declared at top level`).not.toBeNull();
    return m![2]!;
  }

  /** Every @media block as { prelude, inner } by brace matching. */
  function mediaBlocks(): { prelude: string; inner: string }[] {
    const out: { prelude: string; inner: string }[] = [];
    let at = css.indexOf("@media");
    while (at !== -1) {
      const open = css.indexOf("{", at);
      let depth = 1;
      let i = open + 1;
      while (depth > 0 && i < css.length) {
        if (css[i] === "{") depth++;
        else if (css[i] === "}") depth--;
        i++;
      }
      out.push({ prelude: css.slice(at, open).trim(), inner: css.slice(open + 1, i - 1) });
      at = css.indexOf("@media", i);
    }
    return out;
  }

  it("the header rule is a static inset shadow, not a collapsed border, and the cell stays sticky", () => {
    const th = topRule(".network-table__th");
    expect(th).toMatch(/border-bottom:\s*0\s*;/);
    expect(th).toContain("box-shadow: inset 0 -1px 0 var(--color-border);");
    expect(th).not.toMatch(/border-bottom:\s*1px/);
    expect(th).toMatch(/position:\s*sticky\s*;/);
    expect(th).toMatch(/top:\s*0\s*;/);
  });

  it("the sticky modifier bounds the scroller only at >= 640 wide and >= 480 tall", () => {
    const hits = mediaBlocks().filter((b) => b.inner.includes(".network-table__scroll--sticky"));
    expect(hits).toHaveLength(1);
    expect(hits[0]!.prelude).toBe(STICKY_MEDIA);
    const body = hits[0]!.inner.match(/\.network-table__scroll--sticky\s*\{([^{}]*)\}/)![1]!;
    expect(body).toContain("max-height: calc(100dvh - var(--touch-min) - 4 * var(--space-md));");
    expect(body).toMatch(/overflow:\s*auto\s*;/);
    expect(body).not.toContain("min-height");
    // Outside that one media block the modifier is never declared.
    const outside = mediaBlocks().reduce((acc, b) => acc.replace(b.inner, ""), css);
    expect(outside).not.toContain("network-table__scroll--sticky");
    expect(css).not.toContain("overscroll-behavior");
    // The base region stays unbounded (the report view must never become a nested scroller).
    expect(topRule(".network-table__scroll")).not.toContain("max-height");
  });

  it("the bounded scroller is the containing block for its clip-hidden spans (11-12 Chrome finding)", () => {
    // Measured in Chrome at 1280x800 on the rebuilt bundle: the rows' absolutely positioned
    // `.visually-hidden` spans took the page (not the bounded scroller) as their containing
    // block, so they escaped its clip and the page scrolled about 1,300 px of blank space below
    // the pager. `position: relative` on the modifier keeps them inside the scroller.
    const hits = mediaBlocks().filter((b) => b.inner.includes(".network-table__scroll--sticky"));
    const body = hits[0]!.inner.match(/\.network-table__scroll--sticky\s*\{([^{}]*)\}/)![1]!;
    expect(body).toMatch(/position:\s*relative\s*;/);
  });

  it("the network table's scroll region carries the sticky modifier", async () => {
    await renderPopulated();
    const region = screen.getByRole("region", { name: "Networks" });
    expect(region.className).toBe("network-table__scroll network-table__scroll--sticky");
  });
});

describe("stale-row cue (D-310, R-11-15)", () => {
  it("placeholder rows' expand buttons are aria-disabled, focusable and inert; the attribute clears on landing", async () => {
    const rows = rowsFor(PAGE_SIZE);
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    let pages = 0;
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
      if (PAGE_PATH.test(path)) {
        pages += 1;
        if (pages > 1) await gate;
        return respondWith({
          status: 200,
          body: pageOf(rows, { total: POPULATION, limit: PAGE_SIZE, offset: 0 }),
        });
      }
      if (DETAIL_PATH.test(path)) {
        const [pathname, query = ""] = path.split("?", 2);
        const bssid = decodeURIComponent(pathname.slice("/networks/".length));
        return respondWith(answerDetail(bssid, query === "" ? "" : `?${query}`));
      }
      return respondWith({ status: 200, body: { card: cardHappy } });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));
    // Positive control: a settled page carries no aria-disabled.
    expect(required(container, "expand-0").hasAttribute("aria-disabled")).toBe(false);

    const user = userEvent.setup();
    await user.click(required(container, "sort-channel"));
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    const buttons = Array.from(
      container.querySelectorAll<HTMLButtonElement>(".network-table__expand"),
    );
    expect(buttons).toHaveLength(PAGE_SIZE);
    for (const b of buttons) {
      expect(b.getAttribute("aria-disabled")).toBe("true");
      expect(b.hasAttribute("disabled")).toBe(false);
    }
    const first = required(container, "expand-0");
    first.focus();
    expect(document.activeElement).toBe(first);
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    fireEvent.click(required(container, "expand-1"));
    await act(async () => {});
    expect(node(container, "detail-0")).toBeNull();
    expect(node(container, "detail-1")).toBeNull();
    expect(detailRequests(fetchMock)).toHaveLength(0);

    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    for (const b of container.querySelectorAll(".network-table__expand")) {
      expect(b.hasAttribute("aria-disabled")).toBe(false);
    }
  });

  it("CSS: the superseded body, its rows and its expand buttons show cursor: progress; the stale body does not", () => {
    // UPDATED BECAUSE THE CONTRACT MOVED (11-REVIEW WR-01): UI-SPEC § 6.5 scopes the
    // cursor to placeholder rows (`isPlaceholderData`), not to every fetch. The cursor
    // moved from `--stale` (isFetching) to `--superseded` (isPlaceholderRows); `--stale`
    // keeps only the 0.6 opacity. The row/expand descendants stay pinned because the
    // row's own `cursor: pointer` would otherwise win over the body cursor (C-11-9).
    const css = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
    const block = (selector: string) => {
      const re = new RegExp(
        `(^|\\})\\s*${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{([^{}]*)\\}`,
      );
      const m = css.match(re);
      expect(m, `${selector} is not declared at top level`).not.toBeNull();
      return m![2]!;
    };
    for (const selector of [
      ".network-table__body--superseded",
      ".network-table__body--superseded .network-table__row",
      ".network-table__body--superseded .network-table__expand",
    ]) {
      expect(block(selector), selector).toMatch(/cursor:\s*progress\s*;/);
    }
    expect(block(".network-table__body--stale")).not.toContain("cursor");
    // No stale-scoped rule anywhere carries the cursor.
    expect(css).not.toMatch(/\.network-table__body--stale[^{}]*\{[^{}]*cursor/);
  });

  it("WR-01: a same-page background refetch is stale but NOT superseded; a placeholder page is both", async () => {
    const rows = rowsFor(PAGE_SIZE);
    let release: () => void = () => {};
    let gated = false;
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
      if (PAGE_PATH.test(path)) {
        if (gated) {
          await new Promise<void>((resolve) => {
            release = resolve;
          });
        }
        return respondWith({
          status: 200,
          body: pageOf(rows, { total: POPULATION, limit: PAGE_SIZE, offset: 0 }),
        });
      }
      if (DETAIL_PATH.test(path)) {
        const [pathname, query = ""] = path.split("?", 2);
        const bssid = decodeURIComponent(pathname.slice("/networks/".length));
        return respondWith(answerDetail(bssid, query === "" ? "" : `?${query}`));
      }
      return respondWith({ status: 200, body: { card: cardHappy } });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { container, queryClient } = renderTable();
    await waitFor(() => required(container, "network-rows"));

    // (1) The same key refetches (window focus / upload invalidation): real data stays.
    gated = true;
    await act(async () => {
      void queryClient.invalidateQueries({ queryKey: ["networks"] });
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    const body = required(container, "network-rows");
    expect(body.className).toContain("network-table__body--stale");
    expect(body.className).not.toContain("network-table__body--superseded");
    expect(required(container, "expand-0").hasAttribute("aria-disabled")).toBe(false);
    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    expect(required(container, "network-rows").className).not.toContain("--superseded");

    // (2) A new key (sort) shows the superseded page as placeholders: the cue is on.
    const user = userEvent.setup();
    await user.click(required(container, "sort-channel"));
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("true"),
    );
    const placeholder = required(container, "network-rows");
    expect(placeholder.className).toContain("network-table__body--stale");
    expect(placeholder.className).toContain("network-table__body--superseded");
    expect(required(container, "expand-0").getAttribute("aria-disabled")).toBe("true");
    await act(async () => {
      release();
    });
    await waitFor(() =>
      expect(required(container, "network-rows").getAttribute("aria-busy")).toBe("false"),
    );
    expect(required(container, "network-rows").className).not.toContain("--superseded");
  });
});

describe("D-349 — the pager states the excluded null-BSSID pseudo-AP", () => {
  const CLAUSE = " · 1 null-BSSID pseudo-AP excluded";

  it("appends the clause to the visible readout and the live region", async () => {
    stubStates({
      session: {
        status: 200,
        body: { card: cardWithPlaceholder, track_states: trackStatesOne },
      },
      networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })],
    });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));
    expect(required(container, "pager-readout").textContent).toBe(`1–50 of 3,706${CLAUSE}`);
    expect(required(container, "table-announce").textContent).toBe(`1–50 of 3,706${CLAUSE}`);
  });

  it("states nothing when the session excluded none", async () => {
    stubStates({ networks: [page({ rows: rowsFor(PAGE_SIZE), total: POPULATION })] });
    const { container } = renderTable();
    await waitFor(() => required(container, "network-rows"));
    expect(required(container, "pager-readout").textContent).toBe("1–50 of 3,706");
    expect(required(container, "table-announce").textContent).not.toContain("pseudo-AP");
  });
});

describe("toolbar link buttons follow D-750 (D-768)", () => {
  // jsdom has no hover, focus-visible or paint, so the underline states are measured on the
  // built bundle (29-24 SUMMARY); these rows pin the rule shape and the anchors it targets.
  const sheet = networkTableCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");
  const flat = (s: string) => s.replace(/\s+/g, " ");

  it("`.network-table__links a.btn` is bare at rest and underlines on hover and focus-visible", () => {
    const rest = sheet.match(/\.network-table__links a\.btn\s*\{([^}]*)\}/);
    expect(rest).not.toBeNull();
    expect(flat(rest![1]!).trim()).toBe("text-decoration: none;");
    const live = sheet.match(
      /(\.network-table__links a\.btn:hover,\s*\.network-table__links a\.btn:focus-visible)\s*\{([^}]*)\}/,
    );
    expect(live).not.toBeNull();
    expect(flat(live![2]!).trim()).toBe("text-decoration: underline;");
  });

  it("the three toolbar links are anchors carrying btn inside .network-table__links", async () => {
    const fetchMock = stubFetch(rowsFor(PAGE_SIZE));
    void fetchMock;
    const { container } = renderCrossView("/app/sessions/7/networks");
    await waitFor(() => expect(screen.getByTestId("network-rows")).toBeTruthy());
    const row = container.querySelector(".network-table__links")!;
    const anchors = Array.from(row.children);
    expect(anchors).toHaveLength(3);
    for (const a of anchors) {
      expect(a.tagName).toBe("A");
      expect(a.classList.contains("btn")).toBe(true);
    }
  });
});
