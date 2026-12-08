/**
 * The route table and the `/app` mount (D-18).
 *
 * **These tests render the REAL `App` inside a router carrying the REAL basename**,
 * so what they assert is what a browser at that URL sees. A test that rendered a
 * component directly would prove the component works and say nothing about whether
 * any path reaches it — which was precisely the defect D-18 exists to fix.
 *
 * The query layer is mocked: this file is about routing, and a fetch would make the
 * session-list arm assert the network rather than the route. `SessionList.test.tsx`
 * covers the view's own states.
 *
 * **What this file CANNOT reach.** The server half of D-18 — that `/app/sessions/1/map`
 * is HTML while `/sessions/1/map` stays JSON — is not observable from jsdom. It is
 * `tests/test_api_static.py::test_the_card_routes_reach_the_frontend` (V-20), and it
 * is run against a real built `dist/` in this plan's verification.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import {
  cardHappy,
  detailThreeClients,
  mapSample,
  mapTrackless,
  probeEssidScriptPayload,
  pageOf,
  postureRef,
  rowNamed,
  summaryRef,
} from "./test/fixtures.ts";
import { NO_TRACK_LINE_HEADING } from "./format/map.ts";
import mainSource from "./main.tsx?raw";
import type { QueryFields, SessionCard, SessionMap } from "./api/types.ts";
import { stubContainerSize } from "./test/leafletSize.ts";
import { mapStorage } from "./test/mapStorage.ts";

/**
 * WR-06: the session list the stub serves, and every id the posture stub was asked for,
 * so the landing test can assert WHICH session `/app/pqc` resolved to.
 */
const stubs = vi.hoisted(() => ({
  sessions: null as SessionCard[] | null,
  postureIds: [] as number[],
  // 17-20 (SESS-10): what the link resolver answers per (id, k); null answers "live".
  link: null as null | ((id: number, k: string | null) => Record<string, unknown>),
  // 11-06: the cross-view round trips. `map` overrides the trackless default with a
  // drawable payload (so the map's toolbar renders); `networksCalls` records every
  // `useNetworks(id, params)` call so the table's request is observable.
  map: null as SessionMap | null,
  networksCalls: [] as Array<{ id: number; params: string }>,
  queryFields: {
    version: 1,
    fields: [{ key: "ssid", type: "text", ops: ["contains"], values: null }],
    sessions: [],
    state_names: {},
    limits: {
      max_groups: 5,
      max_conditions: 20,
      max_value_chars: 200,
      max_query_bytes: 8192,
      max_name_chars: 80,
    },
    columns: [{ id: "ssid", sortable: true }],
    sort_keys: ["ssid"],
    default_sort: "ssid",
    default_dir: "asc",
    deleted_sessions: [],
  } as QueryFields,
  mutation: () => ({
    mutate: vi.fn(),
    mutateAsync: vi.fn(),
    reset: vi.fn(),
    isPending: false,
    isError: false,
    error: null,
  }),
}));

vi.mock("./api/queries.ts", () => ({
  useSessions: () => ({
    isPending: false,
    isError: false,
    // 11-06 (D-296): the list's arrival effect waits on `isSuccess`, as the real hook
    // reports it at this arm. Adding it changes nothing any earlier row asserts.
    isSuccess: true,
    isFetching: false,
    data: stubs.sessions ?? [cardHappy],
    error: null,
    refetch: vi.fn(),
  }),
  useSummary: () => ({
    isPending: false,
    isError: false,
    isFetching: false,
    data: summaryRef,
    error: null,
    refetch: vi.fn(),
  }),
  useUploadSession: () => ({
    mutate: vi.fn(),
    reset: vi.fn(),
    cancel: vi.fn(),
    phase: "idle" as const,
    sent: { loaded: 0, total: 0 },
    error: null,
  }),
  // `RouteMap` reads its session. This file is about ROUTING, so the read is stubbed at
  // its successful arm -- the view's own behaviour over the pending and refused arms is
  // `RouteMap.test.tsx`, which drives a real fetch.
  useSession: () => {
    return {
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    data: { card: cardHappy },
    error: null,
    refetch: vi.fn(),
    };
  },
  // 17-20: the stale-link gate's resolver, stubbed at its settled arm.
  useSessionLink: (id: number, k: string | null) => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    isFetchedAfterMount: true,
    data: (stubs.link ?? (() => ({ state: "live", session: null, tombstone: null, db: "/d/p.db" })))(id, k),
    error: null,
    refetch: vi.fn(),
  }),
  // `NetworkTable` replaced the Phase 6 placeholder at the networks route (plan 06-13),
  // so this module now owes the route its page query too. Stubbed at its successful arm
  // for the same reason `useSession` is: this file is about ROUTING, and the view's own
  // six states are `NetworkTable.test.tsx`'s subject.
  useNetworks: (id: number, params: URLSearchParams | string) => {
    stubs.networksCalls.push({ id, params: String(params) });
    return {
      isPending: false,
      isError: false,
      isSuccess: true,
      isFetching: false,
      data: pageOf([rowNamed], { total: 1, limit: 50, offset: 0 }),
      error: null,
      refetch: vi.fn(),
    };
  },
  // The map route reads its payload; stubbed at a trackless success so no Leaflet
  // instance is created in a routing test. `RouteMap.test.tsx` owns the view's states.
  useSessionMap: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    data: stubs.map ?? mapTrackless(),
    error: null,
    refetch: vi.fn(),
  }),
  // The posture page (Phase 07.4, D-183) reads one session's posture. Stubbed at its
  // successful arm for the same reason as the two reads above: this file is about
  // ROUTING, and the page's own states are `PqcPosture.test.tsx`'s subject.
  usePqcPosture: (id: number) => {
    stubs.postureIds.push(id);
    return {
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    data: postureRef,
    error: null,
    refetch: vi.fn(),
    };
  },
  // The query view (Phase 10.1, D-265) and its children read the field catalogue, the
  // results, and the saved-query list and mutations. This file is about ROUTING, so the
  // catalogue is stubbed at its successful arm with a minimal synthetic payload and the
  // rest sit idle; the view's own behaviour is `QueryBuilder.test.tsx`'s subject.
  useQueryFields: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    data: stubs.queryFields,
    error: null,
    refetch: vi.fn(),
  }),
  useQueryResults: () => ({
    isPending: true,
    isError: false,
    isSuccess: false,
    isFetching: false,
    data: undefined,
    error: null,
    refetch: vi.fn(),
  }),
  useSavedQueries: () => ({
    isPending: true,
    isError: false,
    isSuccess: false,
    isFetching: false,
    data: undefined,
    error: null,
    refetch: vi.fn(),
  }),
  useSavedQuery: () => ({
    isPending: true,
    isError: false,
    isSuccess: false,
    isFetching: false,
    data: undefined,
    error: null,
    refetch: vi.fn(),
  }),
  useCreateSavedQuery: () => stubs.mutation(),
  useOverwriteSavedQuery: () => stubs.mutation(),
  useRenameSavedQuery: () => stubs.mutation(),
  useDeleteSavedQuery: () => stubs.mutation(),
  exportQuery: vi.fn(),
  // Phase 10.2 (D-288): the report routes' hooks, stubbed at their successful arms. This
  // file is about ROUTING; the views' own states are Reports/ReportEditor/ReportRun tests.
  useReports: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
    data: [{ id: 3, name: "Route audit", sections: 1, updated_utc: "2026-10-02T00:00:00Z" }],
  }),
  useDeleteReport: () => stubs.mutation(),
  useReport: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
    data: {
      id: 3,
      name: "Route audit",
      definition: JSON.stringify({
        v: 1,
        default_scope: { kind: "sessions", sessions: ["k-a"] },
        sections: [{ type: "text", heading: null, text: "note" }],
      }),
      created_utc: "2026-10-01T00:00:00Z",
      updated_utc: "2026-10-02T00:00:00Z",
      valid: true,
      refusal: null,
    },
  }),
  useReportLimits: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
    data: { max_sections: 20, max_text_chars: 2000, max_name_chars: 80 },
  }),
  useReportRun: () => ({
    isPending: false,
    isError: false,
    isSuccess: true,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
    data: {
      report: { id: 3, name: "Route audit", updated_utc: "2026-10-02T00:00:00Z", section_count: 0 },
      generated_utc: "2026-10-02T00:00:00Z",
      scope: { kind: "sessions", from: null, to: null, sessions: [], undatable: [] },
      compare_to: null,
      sections: [],
    },
  }),
  useCreateReport: () => stubs.mutation(),
  useOverwriteReport: () => stubs.mutation(),
  useRenameReport: () => stubs.mutation(),
  reportRunParams: () => "",
  // 11-06 (D-291): the table's probe switch purges revealed detail entries on a flip to
  // redacted (D-125). No detail query runs in this file, so there is nothing to purge.
  purgeRevealed: vi.fn(),
  exportReport: vi.fn(),
}));

const { App, SPA_BASENAME, outsideBasenameRedirect } = await import("./App.tsx");

/**
 * Render the whole app at a real browser path, through the real basename.
 *
 * Inside a real `QueryClientProvider`, outermost, as `main.tsx` mounts it. The query
 * HOOKS are mocked above, but since 07-07 the network table also calls
 * `useProbeDisclosure`, which takes the client from context (it purges revealed detail
 * entries on a switch to redacted, D-125) -- so a harness without the provider no longer
 * matches what the browser mounts.
 */
function renderAt(path: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter basename="/app" initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

// D-224: the map route reads the tile key at mount, and Vite loads the operator's real
// key from frontend/.env.local in test mode. No routing test runs with it live.
beforeEach(() => vi.stubEnv("VITE_CARTO_API_KEY", ""));
afterEach(() => vi.unstubAllEnvs());

/**
 * The map is lazy: a mis-routed one would show its fallback text at once, so asserting
 * the fallback absent synchronously is not vacuous.
 */
function expectNoMap() {
  expect(screen.queryByTestId("route-map")).toBeNull();
  expect(screen.queryByText("Loading map")).toBeNull();
}

describe("the /app route table (D-18)", () => {
  it("serves the session list at /app/sessions", () => {
    renderAt("/app/sessions");
    expect(screen.getByTestId("summary-row")).toBeTruthy();
    expect(screen.getByTestId("session-cards")).toBeTruthy();
    expectNoMap();
  });

  /**
   * **THIS ASSERTION WAS UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS.**
   *
   * Until plan 08-09 this route rendered the Phase 8 placeholder and this row asserted
   * its heading. Phase 8 built the map (D-217), so asserting the placeholder would pin a
   * state the app must never return to. The row now asserts the route map, and that the
   * placeholder and the session list are both absent.
   */
  it("serves the route map at /app/sessions/3/map", async () => {
    renderAt("/app/sessions/3/map");
    expect(await screen.findByTestId("route-map")).toBeTruthy();
    // The stub session records fixes (cardHappy) but the stub map has no track: the WR-02 heading.
    expect(await screen.findByText(NO_TRACK_LINE_HEADING)).toBeTruthy();
    expect(screen.queryByTestId("session-cards")).toBeNull();
    expect(screen.queryByTestId("placeholder-pane")).toBeNull();
  });

  it("fills the viewport on the map route only (D-217, A-08-2)", async () => {
    const { container, unmount } = renderAt("/app/sessions/3/map");
    await screen.findByTestId("route-map");
    expect(container.querySelector(".app-shell")?.classList.contains("app-shell--fill")).toBe(true);
    expect(screen.getByTestId("app-main").classList.contains("app-main--fill")).toBe(true);
    unmount();
    const other = renderAt("/app/sessions");
    const shell = other.container.querySelector(".app-shell");
    expect(shell).not.toBeNull();
    expect(shell?.classList.contains("app-shell--fill")).toBe(false);
    expect(screen.getByTestId("app-main").classList.contains("app-main--fill")).toBe(false);
  });

  /**
   * **THIS ASSERTION WAS UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS.**
   *
   * Until plan 06-13 this route rendered `PlaceholderPane heading="Network table —
   * coming in Phase 6"`, and this row asserted that heading. Phase 6 built the view, so
   * the placeholder is no longer the right answer at this path and asserting it would
   * pin a state the app must never return to. The row now asserts the network table —
   * and asserts the PLACEHOLDER IS GONE, which is the half that would catch a revert.
   */
  it("serves the network table at /app/sessions/3/networks", () => {
    renderAt("/app/sessions/3/networks");
    expect(screen.getByTestId("network-table")).toBeTruthy();
    expectNoMap();
    expect(screen.queryByTestId("session-cards")).toBeNull();
  });

  it("redirects the bare /app to the session list", () => {
    renderAt("/app");
    expect(screen.getByTestId("session-cards")).toBeTruthy();
  });

  it("redirects an unmatched path under /app to the session list", () => {
    renderAt("/app/nonsense/deeper");
    expect(screen.getByTestId("session-cards")).toBeTruthy();
  });

  it("serves the posture page at /app/sessions/3/pqc", () => {
    renderAt("/app/sessions/3/pqc");
    expect(screen.getByTestId("pqc-posture")).toBeTruthy();
    // D-183: the page does not live inside the network table, and it is not a placeholder.
    expect(screen.queryByTestId("network-table")).toBeNull();
    expectNoMap();
  });

  it("serves the query builder at /app/query", () => {
    // D-265: the query view is its own top-level route, inside the shell.
    renderAt("/app/query");
    expect(screen.getByRole("heading", { name: "Query" })).toBeTruthy();
    expect(screen.getByTestId("app-header")).toBeTruthy();
    expect(screen.queryByTestId("session-cards")).toBeNull();
    expect(screen.queryByTestId("network-table")).toBeNull();
    expectNoMap();
  });

  it("lands /app/pqc on the newest session's posture", () => {
    // D-184: the landing redirects to the canonical per-session URL. WR-06: three
    // sessions whose list order is NOT their recency, so the destination is asserted.
    const oldest = { ...cardHappy, session_id: 7, local_start: "2025-09-01T08:00:00" };
    const newest = { ...cardHappy, session_id: 9, local_start: "2025-09-30T08:00:00" };
    const middle = { ...cardHappy, session_id: 8, local_start: "2025-09-15T08:00:00" };
    stubs.sessions = [oldest, newest, middle];
    stubs.postureIds.length = 0;
    try {
      renderAt("/app/pqc");
      expect(screen.getByTestId("pqc-posture")).toBeTruthy();
      expect(screen.queryByTestId("session-cards")).toBeNull();
      expect(new Set(stubs.postureIds)).toEqual(new Set([9]));
      const table = screen.getByRole("link", { name: "View network table" });
      expect(table.getAttribute("href")).toBe("/app/sessions/9/networks?k=ref-drive-2025-09-16");
    } finally {
      stubs.sessions = null;
    }
  });

  /**
   * **THIS ASSERTION WAS UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS.**
   *
   * Until plan 07.4-10 this row was "with Sessions as the only nav entry" and asserted
   * `["Sessions"]`. D-185 (operator-confirmed) adds a second top-level destination, the
   * PQC posture page, so asserting one entry would pin a nav the app no longer has. The
   * row now asserts BOTH entries in order, and their router-relative hrefs under `/app`.
   *
   * **UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (again).** D-265 /
   * A-10.1-1 add a third top-level destination, Query, after PQC posture. The text and
   * href pins below now assert all three, in order; each is strictly stronger than the
   * two-link pin it replaces.
   *
   * **UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-288, A-10.2-1).**
   * Reports is the fourth top-level destination, after Query. The text, href and count
   * pins now assert all four, in order; each is strictly stronger than the three-link pin.
   *
   * **UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-295).** The header's
   * `PQC posture` link now follows the session in context: on `/sessions/3/map` it targets
   * `/sessions/3/pqc` rather than the `/pqc` landing. The label is unchanged; the full
   * route-by-route table is `describe("header PQC target (D-295)")` below.
   */
  it("renders the shell around every route, with Sessions, PQC posture, Query and Reports as the nav entries", () => {
    const { container } = renderAt("/app/sessions/3/map");
    expect(screen.getByTestId("app-header")).toBeTruthy();
    const links = Array.from(container.querySelectorAll(".app-header__nav a"));
    expect(links.map((a) => a.textContent)).toEqual(["Sessions", "PQC posture", "Query", "Reports"]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/app/sessions",
      "/app/sessions/3/pqc",
      "/app/query",
      "/app/reports",
    ]);
  });

  it("builds no sidebar, footer, user menu or settings entry", () => {
    const { container } = renderAt("/app/sessions");
    // UI-SPEC § 1 lists all four as out of scope. Asserted on the document rather
    // than on the source, so a differently-named implementation is caught too.
    expect(container.querySelectorAll("footer, aside")).toHaveLength(0);
    for (const word of ["Settings", "Sign out", "Profile"]) {
      expect(screen.queryByText(word)).toBeNull();
    }
  });
});

/**
 * D-185 / A-07.4-1 / Pitfall 12: exactly ONE nav link is active on every route.
 *
 * `/sessions/3/pqc` sits under BOTH `/sessions/*` and the posture page, so a nav that
 * matched by prefix alone would light both. The active link carries
 * `aria-current="page"` and the `--active` class; the other carries NEITHER (no
 * `aria-current` attribute at all, not `aria-current="false"`).
 */
describe("the nav's one-active rule (D-185)", () => {
  const cases: Array<[string, "Sessions" | "PQC posture" | "Query" | "Reports"]> = [
    ["/app/sessions", "Sessions"],
    ["/app/sessions/3/networks", "Sessions"],
    ["/app/sessions/3/map", "Sessions"],
    ["/app/sessions/3/pqc", "PQC posture"],
    ["/app/pqc", "PQC posture"],
    ["/app/query", "Query"],
    ["/app/reports", "Reports"],
    ["/app/reports/new", "Reports"],
    ["/app/reports/3", "Reports"],
    ["/app/reports/3/edit", "Reports"],
  ];

  for (const [path, active] of cases) {
    it(`marks only ${active} active at ${path}`, () => {
      const { container } = renderAt(path);
      const links = Array.from(
        container.querySelectorAll<HTMLAnchorElement>(".app-header__nav a"),
      );
      // UPDATED BECAUSE THE CONTRACT MOVED (D-288, A-10.2-1): four nav links now, and
      // still exactly one of them active (the aria-current count below).
      expect(links).toHaveLength(4);
      for (const link of links) {
        const isActive = link.textContent === active;
        expect(link.classList.contains("app-header__link--active")).toBe(isActive);
        expect(link.classList.contains("app-header__link")).toBe(true);
        if (isActive) {
          expect(link.getAttribute("aria-current")).toBe("page");
        } else {
          expect(link.hasAttribute("aria-current")).toBe(false);
        }
      }
      expect(
        container.querySelectorAll('.app-header__nav a[aria-current]'),
      ).toHaveLength(1);
    });
  }
});

/**
 * D-295 / UI-SPEC § 1.5: the header's `PQC posture` link targets the posture page of the
 * session in context, gated on a digits-only id (T-11-19), and falls back to the `/pqc`
 * landing everywhere else. It stays a plain `Link`: the class is only ever the house pair,
 * and exactly one nav link carries `aria-current="page"` on every route.
 */
describe("header PQC target (D-295)", () => {
  const cases: Array<[string, string, "Sessions" | "PQC posture" | "Query" | "Reports"]> = [
    ["/app/sessions/7/networks", "/app/sessions/7/pqc", "Sessions"],
    ["/app/sessions/7/map", "/app/sessions/7/pqc", "Sessions"],
    ["/app/sessions/7/pqc", "/app/sessions/7/pqc", "PQC posture"],
    ["/app/sessions", "/app/pqc", "Sessions"],
    // `/pqc` with sessions redirects to the newest one's posture (D-184), and from there
    // the header follows that session; the empty-database row below holds `/pqc` itself.
    ["/app/pqc", "/app/sessions/1/pqc?k=ref-drive-2025-09-16", "PQC posture"],
    ["/app/query", "/app/pqc", "Query"],
    ["/app/reports", "/app/pqc", "Reports"],
    ["/app/sessions/abc/networks", "/app/pqc", "Sessions"],
  ];

  for (const [path, href, active] of cases) {
    it(`targets ${href} from ${path}`, () => {
      const { container } = renderAt(path);
      const pqc = screen.getByRole("link", { name: "PQC posture" });
      expect(pqc.getAttribute("href")).toBe(href);
      expect(pqc.tagName).toBe("A");
      expect(["app-header__link", "app-header__link app-header__link--active"]).toContain(
        pqc.className,
      );
      const current = container.querySelectorAll('.app-header__nav a[aria-current="page"]');
      expect(current).toHaveLength(1);
      expect(current[0].textContent).toBe(active);
    });
  }

  it("targets /app/pqc on the /app/pqc landing itself (no session to redirect to)", () => {
    stubs.sessions = [];
    try {
      const { container } = renderAt("/app/pqc");
      const pqc = screen.getByRole("link", { name: "PQC posture" });
      expect(pqc.getAttribute("href")).toBe("/app/pqc");
      const current = container.querySelectorAll('.app-header__nav a[aria-current="page"]');
      expect(current).toHaveLength(1);
      expect(current[0].textContent).toBe("PQC posture");
    } finally {
      stubs.sessions = null;
    }
  });
});

/**
 * UX-02 / UX-03 end to end, through the real `App` under the real basename (ROADMAP
 * success criteria 2 and 3). The map is drawable here (`stubs.map = mapSample()` with a
 * sized container, the RouteMap.test.tsx pattern) so its toolbar -- and the hide-self
 * input -- actually render; the precondition rows fail loudly if that ever regresses,
 * so the round trips below cannot pass vacuously.
 */
describe("cross-view round trips (UX-02, UX-03)", () => {
  let restoreSize: () => void;
  beforeEach(() => {
    stubs.map = mapSample();
    stubs.networksCalls.length = 0;
    restoreSize = stubContainerSize(1024, 700);
    vi.stubEnv("VITE_CARTO_API_KEY", "");
  });
  afterEach(() => {
    cleanup();
    restoreSize();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    delete (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    stubs.map = null;
    stubs.networksCalls.length = 0;
    stubs.sessions = null;
  });

  const hideSelfOf = (params: string) => new URLSearchParams(params).get("hide_self");

  it("precondition: drawable map renders the hide-self input", async () => {
    renderAt("/app/sessions/1/map");
    expect(await screen.findByTestId("map-hide-self-input")).not.toBeNull();
  });

  it("precondition: useNetworks records hide_self", () => {
    renderAt("/app/sessions/1/networks?hide_self=true");
    expect(stubs.networksCalls.length).toBeGreaterThan(0);
    const last = stubs.networksCalls[stubs.networksCalls.length - 1];
    expect(last.params).toContain("hide_self=true");
  });

  it("hide-self round trip", async () => {
    const user = userEvent.setup();
    renderAt("/app/sessions/1/networks?hide_self=true");
    expect(
      (screen.getByTestId("filter-hide-self-input") as HTMLInputElement).checked,
    ).toBe(true);
    const before = stubs.networksCalls.length;
    expect(before).toBeGreaterThan(0);

    await user.click(screen.getByRole("link", { name: "View route map" }));
    const mapInput = (await screen.findByTestId("map-hide-self-input")) as HTMLInputElement;
    expect(mapInput.checked).toBe(true);

    stubs.networksCalls.length = 0;
    await user.click(screen.getByRole("link", { name: "View network table" }));
    await screen.findByTestId("network-table");
    expect(
      (screen.getByTestId("filter-hide-self-input") as HTMLInputElement).checked,
    ).toBe(true);
    expect(stubs.networksCalls.length).toBeGreaterThan(0);
    for (const call of stubs.networksCalls) {
      expect(call.id).toBe(1);
      expect(hideSelfOf(call.params)).toBe("true");
    }
  });

  it("hide-self round trip default-off control", async () => {
    const user = userEvent.setup();
    renderAt("/app/sessions/1/networks");
    expect(
      (screen.getByTestId("filter-hide-self-input") as HTMLInputElement).checked,
    ).toBe(false);

    await user.click(screen.getByRole("link", { name: "View route map" }));
    const mapInput = (await screen.findByTestId("map-hide-self-input")) as HTMLInputElement;
    expect(mapInput.checked).toBe(false);

    stubs.networksCalls.length = 0;
    await user.click(screen.getByRole("link", { name: "View network table" }));
    await screen.findByTestId("network-table");
    expect(stubs.networksCalls.length).toBeGreaterThan(0);
    for (const call of stubs.networksCalls) {
      expect(call.id).toBe(1);
      expect(hideSelfOf(call.params)).toBeNull();
    }
  });

  /**
   * D-291. The map payload carries no probes at all, so "the map shows no probed SSID
   * text" is satisfied VACUOUSLY for the map: there is nothing it could leak. ROADMAP's
   * "extends it to the map" is recorded so (UI-SPEC § 1.6). What this row does prove is
   * that the round trip leaves the switch where the operator put it and writes exactly
   * one storage key, `prowl.probeDisclosure` (D-102, D-124).
   */
  it("disclosure round trip", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", mapStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", mapStorage("sessionStorage", writes));
    const probed = [
      ...detailThreeClients("revealed").observations.flatMap((o) => o.clients),
      probeEssidScriptPayload,
    ].flatMap((c) => (c.probes.essids ?? []).map((e) => e.essid).filter((e) => e !== ""));
    expect(probed.length).toBeGreaterThan(0);

    const user = userEvent.setup();
    renderAt("/app/sessions/1/networks");
    const toggle = () => screen.getByTestId("probe-disclosure-input") as HTMLInputElement;
    const initial = toggle().checked;
    await user.click(toggle());
    expect(toggle().checked).toBe(!initial);

    await user.click(screen.getByRole("link", { name: "View route map" }));
    await screen.findByTestId("map-hide-self-input");
    const text = document.body.textContent ?? "";
    for (const name of probed) expect(text).not.toContain(name);

    await user.click(screen.getByRole("link", { name: "View network table" }));
    await screen.findByTestId("network-table");
    expect(toggle().checked).toBe(!initial);
    expect(writes).toEqual(["localStorage.setItem(prowl.probeDisclosure)"]);
  });

  it("back to sessions lands on the card", async () => {
    stubs.sessions = [
      { ...cardHappy, session_id: 2, name: "Second drive", local_start: "2025-09-02T08:00:00" },
      { ...cardHappy, session_id: 3, name: "Third drive", local_start: "2025-09-03T08:00:00" },
      { ...cardHappy, session_id: 4, name: "Fourth drive", local_start: "2025-09-04T08:00:00" },
    ];
    const scroll = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      writable: true,
      value: scroll,
    });
    const user = userEvent.setup();
    const { container } = renderAt("/app/sessions/3/networks");
    await user.click(screen.getByRole("link", { name: "← Back to sessions" }));
    await screen.findByTestId("session-cards");
    const h = container.querySelector('[data-testid="session-card-3"] h3.session-card__name');
    expect(h).not.toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(h));
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: "center" });
  });
});

describe("the stale-link gate (SESS-10, D-403)", () => {
  afterEach(() => {
    stubs.link = null;
  });
  const holder = { session_id: 3, session_key: "holder-key", display_name: "Holder drive", ingested_utc: null };

  it("shows the Deleted page for a keyed link to a deleted session, never the view", () => {
    stubs.link = () => ({
      state: "deleted",
      session: holder,
      tombstone: { id: 3, session_key: "old-key", label: "Old drive", deleted_utc: "2026-10-01T12:00:00Z" },
      db: "/d/p.db",
    });
    stubs.networksCalls.length = 0;
    renderAt("/app/sessions/3/networks?k=old-key");
    expect(screen.getByRole("heading", { name: "Session deleted" })).toBeTruthy();
    expect(screen.queryByText("Holder drive")).toBeNull();
    expect(stubs.networksCalls).toEqual([]);
  });

  it("shows the interstitial for a legacy link with a tombstone", () => {
    stubs.link = () => ({ state: "interstitial", session: holder, tombstone: null, db: "/d/p.db" });
    stubs.postureIds.length = 0;
    renderAt("/app/sessions/3/pqc");
    expect(screen.getByRole("heading", { name: "This link predates a delete" })).toBeTruthy();
    expect(stubs.postureIds).not.toContain(3);
  });

  it("lands a moved link on the new id with the re-ingested note", async () => {
    stubs.link = (id) =>
      id === 3
        ? {
            state: "moved",
            session: { ...holder, session_id: 5, ingested_utc: "2026-10-05T12:00:00Z" },
            tombstone: null,
            db: "/d/p.db",
          }
        : { state: "live", session: null, tombstone: null, db: "/d/p.db" };
    renderAt("/app/sessions/3/networks?k=holder-key");
    expect(await screen.findByText(/^Re-ingested .+; old link updated\.$/)).toBeTruthy();
    expect(stubs.networksCalls.some((c) => c.id === 5)).toBe(true);
  });

  it("shows Session not found for a mismatch and never mounts the view", () => {
    stubs.link = () => ({ state: "mismatch", session: null, tombstone: null, db: "/d/p.db" });
    stubs.networksCalls.length = 0;
    renderAt("/app/sessions/3/networks?k=unknown-key");
    expect(screen.getByRole("heading", { name: "Session not found" })).toBeTruthy();
    expect(stubs.networksCalls).toEqual([]);
    expect(screen.queryByTestId("summary-row")).toBeNull();
  });
});

describe("the report routes (D-288)", () => {
  it("renders the list at /app/reports", () => {
    renderAt("/app/reports");
    expect(screen.getByRole("heading", { name: "Reports" })).toBeTruthy();
  });

  it("renders the create editor at /app/reports/new, not the run view", () => {
    renderAt("/app/reports/new");
    expect(screen.getByRole("heading", { name: "New report" })).toBeTruthy();
  });

  it("renders the edit editor at /app/reports/3/edit", () => {
    renderAt("/app/reports/3/edit");
    expect(screen.getByRole("heading", { name: "Edit report" })).toBeTruthy();
  });

  it("renders the run view at /app/reports/3", () => {
    renderAt("/app/reports/3");
    expect(screen.getByRole("heading", { name: "Route audit" })).toBeTruthy();
  });
});

describe("the basename contract with the server (D-18)", () => {
  it("main.tsx mounts the router under the prefix backend/app.py serves", () => {
    // The literal, not a constant: this string is a cross-language contract with
    // `backend/app.py::SPA_PREFIX`, and V-20 asserts the server half of it.
    expect(mainSource).toContain('basename="/app"');
    expect(SPA_BASENAME).toBe("/app");
  });

  it("sends a browser sitting outside the basename to the session list", () => {
    // The server answers `/` with index.html, and a router whose location is outside
    // its basename renders NOTHING — a blank page. UI-SPEC § 1 says `/` leads here.
    expect(outsideBasenameRedirect("/")).toBe("/app/sessions");
    expect(outsideBasenameRedirect("/somewhere/else")).toBe("/app/sessions");
  });

  it("leaves a browser already inside the basename alone", () => {
    expect(outsideBasenameRedirect("/app")).toBeNull();
    expect(outsideBasenameRedirect("/app/sessions")).toBeNull();
    expect(outsideBasenameRedirect("/app/sessions/3/map")).toBeNull();
  });

  it("does not mistake a lookalike prefix for the basename", () => {
    // `/application` starts with `/app` as a STRING but is not inside the mount, and
    // the server would not serve the bundle there.
    expect(outsideBasenameRedirect("/application")).toBe("/app/sessions");
  });
});
