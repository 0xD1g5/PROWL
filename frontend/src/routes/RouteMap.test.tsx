/**
 * RouteMap (08-08): every state of the map page, the notice precedence, the toolbar, and a
 * census of the token-only stylesheet. Key hygiene (D-224): every row runs under a stubbed
 * VITE_CARTO_API_KEY; keyed rows use a fake key; assertions about keys and URLs are booleans.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useNavigate, useNavigationType } from "react-router-dom";

import type { SessionMap } from "../api/types.ts";
import {
  MAP_INVALID_ID_BODY,
  NO_TRACK_HEADING,
  KISMET_NO_ROUTE_EMPTY_BODY,
  KISMET_NO_ROUTE_NOTE,
  fixesBody,
  noTrackBody,
  NO_TRACK_LINE_HEADING,
  NOTICE_STALE,
  noticeNotConfigured,
  noticeTilesFailed,
  stackPopupNote,
  HIDE_SELF_TITLE,
  clusterNote,
  WHOLE_SESSION_LABEL,
} from "../format/map.ts";
import { CLUSTER_OFF_ZOOM } from "../map/cluster.ts";
import { INVALID_ID_HEADING } from "../format/posture.ts";
import {
  cardHappy,
  kismetMapPayload,
  nativeApFeature,
  mapLensDiverse,
  mapApOf,
  mapPosition,
  mapSample,
  mapTrackless,
  mapTrackOf,
  mapTrackOnly,
  sessionMapOf,
} from "../test/fixtures.ts";
import { stubContainerSize } from "../test/leafletSize.ts";
import tokensCss from "../styles/tokens.css?raw";
import { RouteMap } from "./RouteMap.tsx";
import type { RouteMapCanvasProps } from "../map/RouteMapCanvas.tsx";
import pageCss from "./RouteMap.css?raw";
import filterCss from "../components/FilterBar.css?raw";
import routeSource from "./RouteMap.tsx?raw";

// Invented outlier-line origin for the position-check fixtures.
const OUT_LAT = 38.25;
const OUT_LON = -98.5;

// 26 review IN-04: records the props each RouteMapCanvas render receives, then delegates to the
// real component so every other test in this file still exercises the real canvas.
const canvasRenders = vi.hoisted(() => ({
  calls: [] as { sessionId: number | undefined; outlierLines: boolean }[],
}));

vi.mock("../map/RouteMapCanvas.tsx", async () => {
  const actual = await vi.importActual<typeof import("../map/RouteMapCanvas.tsx")>(
    "../map/RouteMapCanvas.tsx",
  );
  return {
    ...actual,
    RouteMapCanvas: (props: RouteMapCanvasProps) => {
      canvasRenders.calls.push({
        sessionId: props.sessionId,
        outlierLines: (props as { outlierLines?: boolean }).outlierLines === true,
      });
      return actual.RouteMapCanvas(props);
    },
  };
});

const fetchMock = vi.fn();
globalThis.fetch = fetchMock as unknown as typeof fetch;

const REFUSAL_404 = {
  error: "no session with id 999999 in this database",
  operand: "session_id",
  tier: 2,
};

type Reply = { status: number; body: unknown } | "pending";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const sessionOk: Reply = {
  status: 200,
  body: { card: { ...cardHappy, session_id: 7, name: "ref-drive", gps_fixes: 0 }, track_states: null },
};

function serve({ session, map }: { session: Reply; map?: Reply }) {
  fetchMock.mockImplementation((url: string) => {
    const reply = url.endsWith("/map")
      ? map
      : /\/sessions\/\d+$/.test(url)
        ? session
        : undefined;
    if (reply === undefined) return Promise.reject(new Error(`unexpected GET ${url}`));
    if (reply === "pending") return new Promise<Response>(() => {});
    return Promise.resolve(json(reply.status, reply.body));
  });
}

const ok = (body: unknown): Reply => ({ status: 200, body });

function LocationProbe() {
  const location = useLocation();
  const navigationType = useNavigationType();
  const navigate = useNavigate();
  return (
    <>
      <span data-testid="url-search">{location.search}</span>
      <span data-testid="url-path">{location.pathname}</span>
      <span data-testid="url-state">{JSON.stringify(location.state ?? null)}</span>
      <span data-testid="url-navtype">{navigationType}</span>
      <button type="button" data-testid="history-back" onClick={() => navigate(-1)}>
        Back
      </button>
    </>
  );
}

function renderAt(
  path: string,
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  return {
    client,
    ...render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[path]}>
        <Routes>
          <Route path="/sessions/:id/map" element={<RouteMap />} />
          <Route path="*" element={null} />
        </Routes>
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
    ),
  };
}

let restoreSize: () => void;
beforeEach(() => {
  restoreSize = stubContainerSize(1024, 700);
  vi.stubEnv("VITE_CARTO_API_KEY", "");
});
afterEach(() => {
  // Unmount first: resetting focus while a page is mounted would refetch an errored
  // session into the next test's fetch mock.
  cleanup();
  restoreSize();
  focusManager.setFocused(undefined);
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  fetchMock.mockReset();
});

async function drawn(map: SessionMap = mapSample(), query = "") {
  serve({ session: sessionOk, map: ok(map) });
  const utils = renderAt(`/app/sessions/7/map${query}`);
  await waitFor(() => expect(utils.container.querySelector(".leaflet-container")).toBeTruthy());
  lastClient = utils.client;
  return utils.container;
}

let lastClient: QueryClient;

/**
 * Phase 10: zoom the drawn map from its fit zoom (at most 16, for these
 * fixtures) up to CLUSTER_OFF_ZOOM (18), where clustering is off. The route has no map
 * handle, so the zoom control is clicked; it is not driven to maxZoom (20) because the
 * viewport then holds only part of the data and Leaflet leaves off-screen markers as
 * "M0 0" until a popup auto-pan, which breaks identity snapshots. Marker-level rows call
 * this after drawn() and before reading paths; never before a fit assertion.
 */
function unclusteredRoute(c: HTMLElement): void {
  const zoomIn = c.querySelector(".leaflet-control-zoom-in")!;
  // A fixture whose bounds are wide fits below FIT_MAX_ZOOM, so keep zooming until no
  // cluster mark remains on the map (bounded; the cut-off is zoom 18). The legend swatch
  // also carries .ap-cluster, so look inside the marker pane only.
  for (let i = 0; i < CLUSTER_OFF_ZOOM; i += 1) {
    if (c.querySelector(".leaflet-marker-pane .ap-cluster") === null) break;
    act(() => {
      fireEvent.click(zoomIn);
    });
  }
  expect(zoomIn.classList.contains("leaflet-disabled")).toBe(false);
}

/**
 * The view position, read from the map pane. A pan moves only the map pane, never a
 * path's layer-point d, so "the view did not move" is asserted here. Leaflet's
 * DomUtil.setPosition writes style.transform when Browser.any3d and style.left/top
 * otherwise; jsdom reports any3d false, so all three are read and the row works either way.
 * An animated pan or zoom moves the pane over later frames, but Leaflet marks the pane
 * leaflet-pan-anim / leaflet-zoom-anim synchronously when it starts, so that is read too.
 */
function mapPanePos(c: HTMLElement): string {
  const el = c.querySelector(".leaflet-map-pane") as HTMLElement;
  const s = el.style;
  const anim = ["leaflet-pan-anim", "leaflet-zoom-anim"].filter((k) => el.classList.contains(k));
  return `${s.transform}|${s.left}|${s.top}${anim.length ? `|${anim.join(" ")}` : ""}`;
}

function refocus() {
  act(() => {
    focusManager.setFocused(false);
    focusManager.setFocused(true);
  });
}
const fail: Reply = { status: 500, body: { error: "boom" } };

const urls = () => fetchMock.mock.calls.map((c) => String(c[0]));
const notices = (c: HTMLElement) => c.querySelectorAll("[data-notice]");

describe("RouteMap cross-view (D-290, D-292, D-293, D-296)", () => {
  const linkHrefs = (c: HTMLElement) =>
    Array.from(c.querySelectorAll(".route-map__links a")).map((a) => a.getAttribute("href"));

  it("hide_self=true with a lens: siblings carry hide_self only, never the lens", () => {
    serve({ session: "pending" });
    const { container } = renderAt("/app/sessions/7/map?hide_self=true&lens=band");
    expect(linkHrefs(container)).toEqual([
      "/app/sessions",
      "/app/sessions/7/networks?hide_self=true",
      "/app/sessions/7/pqc?hide_self=true",
    ]);
    expect(linkHrefs(container).some((h) => (h ?? "").includes("lens"))).toBe(false);
  });

  it("lens only: sibling hrefs carry no query", () => {
    serve({ session: "pending" });
    const { container } = renderAt("/app/sessions/7/map?lens=band");
    expect(linkHrefs(container)).toEqual([
      "/app/sessions",
      "/app/sessions/7/networks",
      "/app/sessions/7/pqc",
    ]);
  });

  it("Back to sessions passes { fromSession: 7 } in router state", () => {
    serve({ session: "pending" });
    const { container } = renderAt("/app/sessions/7/map");
    fireEvent.click(container.querySelector(".route-map__links a")!);
    expect(screen.getByTestId("url-path").textContent).toBe("/sessions");
    expect(JSON.parse(screen.getByTestId("url-state").textContent!)).toEqual({ fromSession: 7 });
  });

  it("junk id: Back carries no state and no href contains NaN", () => {
    serve({ session: sessionOk, map: ok(mapSample()) });
    const { container } = renderAt("/app/sessions/abc/map");
    expect(Array.from(container.querySelectorAll("a")).some((a) => (a.getAttribute("href") ?? "").includes("NaN"))).toBe(false);
    fireEvent.click(container.querySelector(".route-map__links a")!);
    expect(screen.getByTestId("url-path").textContent).toBe("/sessions");
    expect(screen.getByTestId("url-state").textContent).toBe("null");
  });
});

describe("RouteMap states", () => {
  it("junk id: empty state, no request, one link, no NaN", () => {
    serve({ session: sessionOk, map: ok(mapSample()) });
    const { container } = renderAt("/app/sessions/abc/map");
    expect(screen.getByText(INVALID_ID_HEADING)).toBeTruthy();
    expect(screen.getByText(MAP_INVALID_ID_BODY)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
    const links = container.querySelectorAll(".route-map__toolbar a");
    expect(links.length).toBe(1);
    expect(links[0]!.getAttribute("href")).toBe("/app/sessions");
    expect(Array.from(container.querySelectorAll("a")).some((a) => (a.getAttribute("href") ?? "").includes("NaN"))).toBe(false);
    expect(container.querySelector(".leaflet-container")).toBeNull();
  });

  it("session pending: three links, no h2, loading status, no map request", () => {
    serve({ session: "pending" });
    const { container } = renderAt("/app/sessions/7/map");
    const hrefs = Array.from(container.querySelectorAll(".route-map__links a")).map((a) =>
      a.getAttribute("href"),
    );
    expect(hrefs).toEqual(["/app/sessions", "/app/sessions/7/networks", "/app/sessions/7/pqc"]);
    expect(container.querySelector("h2")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Loading map");
    expect(urls().some((u) => u.endsWith("/map"))).toBe(false);
  });

  it("session 404: back link only, refusal text, no button, no map request", async () => {
    serve({ session: { status: 404, body: REFUSAL_404 } });
    const { container } = renderAt("/app/sessions/999999/map");
    await waitFor(() =>
      expect(container.textContent!.includes("no session with id 999999 in this database")).toBe(true),
    );
    expect(container.querySelectorAll(".route-map__toolbar a").length).toBe(1);
    expect(container.querySelector(".route-map__stage button")).toBeNull();
    expect(urls().some((u) => u.endsWith("/map"))).toBe(false);
  });

  it("map 500 with a refusal body: links, name and the server's text", async () => {
    serve({ session: sessionOk, map: { status: 500, body: { error: "map exploded", operand: "x", tier: 3 } } });
    const { container } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(container.textContent!.includes("map exploded")).toBe(true));
    expect(container.querySelectorAll(".route-map__links a").length).toBe(3);
    expect(container.querySelector("h2")!.textContent).toBe("ref-drive");
  });

  it("trackless: no-track empty state, no leaflet, no notice, no legend", async () => {
    serve({ session: sessionOk, map: ok(mapTrackless()) });
    const { container } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_HEADING)).toBeTruthy());
    expect(container.textContent!.includes(noTrackBody(0, 0, 0))).toBe(true);
    expect(container.querySelector(".leaflet-container")).toBeNull();
    expect(container.querySelector("[data-notice]")).toBeNull();
    expect(container.querySelector(".map-legend")).toBeNull();
  });

  it("trackless, gps_fixes 0: no-track heading and the ambiguous count", async () => {
    serve({
      session: sessionOk,
      map: ok(sessionMapOf({ aps: [], track: mapTrackOf(null), unlocated_sightings: 0, unpositioned_aps: 0, ambiguous_aps: 2 })),
    });
    const { container } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_HEADING)).toBeTruthy());
    expect(container.textContent!.includes(noTrackBody(0, 0, 2))).toBe(true);
    expect(container.querySelector(".leaflet-container")).toBeNull();
  });

  it("trackless, gps_fixes 5: line heading, never the no-track claim", async () => {
    serve({
      session: ok({ card: { ...cardHappy, session_id: 7, name: "ref-drive", gps_fixes: 5 }, track_states: null }),
      map: ok(sessionMapOf({ aps: [], track: mapTrackOf(null), unlocated_sightings: 0, unpositioned_aps: 0, ambiguous_aps: 2 })),
    });
    const { container } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_LINE_HEADING)).toBeTruthy());
    expect(screen.queryByText(NO_TRACK_HEADING)).toBeNull();
    expect(container.textContent!.includes(fixesBody(5, 0, 0, 2))).toBe(true);
    expect(container.querySelector(".leaflet-container")).toBeNull();
  });

  it("track only, no key: canvas and legend rows", async () => {
    const c = await drawn(mapTrackOnly());
    expect(c.querySelector(".map-legend__summary")!.textContent).toBe(
      "0 networks on the map at 0 positions",
    );
    expect(c.querySelector('[data-row="unpositioned"]')!.textContent!.includes("4 networks")).toBe(true);
    expect(c.querySelector('[data-row="unplaced-sightings"]')!.textContent!.includes("9 sightings")).toBe(true);
    expect(c.querySelector('[data-row="ambiguous"]')!.textContent!.includes("0 networks")).toBe(true);
  });
});

describe("stale refetch (WR-03) and integer ids (IN-04)", () => {
  it("a failed session refetch keeps the same map and shows only stale", async () => {
    const c = await drawn();
    const el = c.querySelector(".leaflet-container");
    serve({ session: fail, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(c.querySelector(".leaflet-container")).toBe(el);
    expect(c.textContent!.includes("boom")).toBe(false);
    expect(notices(c).length).toBe(1);
    expect(c.querySelector('[data-notice="stale"]')!.textContent).toBe(NOTICE_STALE);
    expect(c.querySelector("h2")!.textContent).toBe("ref-drive");
    expect(c.querySelectorAll(".route-map__links a").length).toBe(3);
  });

  it("a failed map refetch keeps the map and shows stale", async () => {
    const c = await drawn();
    const el = c.querySelector(".leaflet-container");
    serve({ session: sessionOk, map: fail });
    await act(async () => {
      await lastClient.invalidateQueries({ queryKey: ["map"] });
    });
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(c.querySelector(".leaflet-container")).toBe(el);
    expect(c.textContent!.includes("boom")).toBe(false);
  });

  it("recovers: stale clears and not-configured returns", async () => {
    const c = await drawn();
    serve({ session: fail, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    serve({ session: sessionOk, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="not-configured"]')).toBeTruthy());
    expect(c.querySelector('[data-notice="stale"]')).toBeNull();
  });

  it("keyed and healthy: a session refetch failure shows only stale", async () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    const c = await drawn();
    serve({ session: fail, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(notices(c).length).toBe(1);
  });

  it("no cached data: a map 500 on first load is still a Refusal", async () => {
    serve({ session: sessionOk, map: fail });
    const { container } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(container.textContent!.includes("boom")).toBe(true));
    expect(container.querySelector(".leaflet-container")).toBeNull();
  });

  // CR-01: the session is cached (the operator came from the network table), the server
  // has since stopped, and a refetch there already failed, so the session query arrives in
  // status `error` WITH data. The map was never loaded. The map read must still run and end
  // refused (or drawn), never "Loading map" forever.
  async function erroredCachedSession() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["session", 7, null], (sessionOk as { body: unknown }).body);
    await client
      .fetchQuery({ queryKey: ["session", 7, null], queryFn: () => Promise.reject(new TypeError("Failed to fetch")) })
      .catch(() => undefined);
    const state = client.getQueryState(["session", 7, null])!;
    expect(state.status).toBe("error");
    expect(state.data).toBeDefined();
    return client;
  }

  it("CR-01: errored cached session, server unreachable: a Refusal, never endless loading", async () => {
    const client = await erroredCachedSession();
    fetchMock.mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")));
    const { container } = renderAt("/app/sessions/7/map", client);
    await waitFor(() => expect(container.querySelector('[data-testid="transport-failure"]')).toBeTruthy());
    expect(urls().some((u) => u.endsWith("/sessions/7"))).toBe(true);
    expect(urls().some((u) => u.endsWith("/sessions/7/map"))).toBe(true);
    expect(container.querySelector(".route-map__loading")).toBeNull();
    expect(container.querySelector(".leaflet-container")).toBeNull();
    expect(container.querySelector("[data-notice]")).toBeNull();
    expect(container.querySelector("[data-lens-option]")).toBeNull();
  });

  it("CR-01: errored cached session whose refetch fails still loads and draws the map, with stale", async () => {
    const client = await erroredCachedSession();
    serve({ session: fail, map: ok(mapSample()) });
    const { container } = renderAt("/app/sessions/7/map", client);
    await waitFor(() => expect(container.querySelector(".leaflet-container")).toBeTruthy());
    await waitFor(() => expect(container.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(container.querySelector(".route-map__loading")).toBeNull();
    expect(notices(container).length).toBe(1);
  });

  // WR-02: a 4xx on refetch is the server's definitive answer. It shows the Refusal with the
  // server's text, never the "could not reach its server" stale notice over the old map.
  it("WR-02: a session 404 on refetch replaces the drawn map with the server's refusal", async () => {
    const c = await drawn();
    serve({ session: { status: 404, body: REFUSAL_404 }, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.textContent!.includes(REFUSAL_404.error)).toBe(true));
    expect(c.querySelector('[data-notice="stale"]')).toBeNull();
    expect(c.textContent!.includes(NOTICE_STALE)).toBe(false);
    expect(notices(c).length).toBe(0);
    expect(c.querySelector(".leaflet-container")).toBeNull();
    expect(c.querySelector("[data-lens-option]")).toBeNull();
    expect(c.querySelector("h2")).toBeNull();
    expect(c.querySelectorAll(".route-map__toolbar a").length).toBe(1);
    expect(c.querySelector(".route-map__stage button")).toBeNull();
  });

  it("WR-02: a map 404 on refetch replaces the drawn map with the server's refusal", async () => {
    const c = await drawn();
    const gone = { error: "no map for session 7 in this database", operand: "session_id", tier: 2 };
    serve({ session: sessionOk, map: { status: 404, body: gone } });
    await act(async () => {
      await lastClient.invalidateQueries({ queryKey: ["map"] });
    });
    await waitFor(() => expect(c.textContent!.includes(gone.error)).toBe(true));
    expect(c.querySelector('[data-notice="stale"]')).toBeNull();
    expect(c.querySelector(".leaflet-container")).toBeNull();
    expect(c.querySelector("[data-lens-option]")).toBeNull();
    expect(c.querySelector("h2")!.textContent).toBe("ref-drive");
  });

  it("WR-02: a transport failure on refetch still keeps the map with stale", async () => {
    const c = await drawn();
    const el = c.querySelector(".leaflet-container");
    fetchMock.mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")));
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(c.querySelector(".leaflet-container")).toBe(el);
    expect(c.querySelector('[data-testid="transport-failure"]')).toBeNull();
  });

  it.each(["1.5", "-3", "1e3", "0x10"])("id %s: not-a-number state, no request", (bad) => {
    serve({ session: sessionOk, map: ok(mapSample()) });
    renderAt(`/app/sessions/${bad}/map`);
    expect(screen.getByText(INVALID_ID_HEADING)).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("collector family reaches the legend (D-570, D-598)", () => {
  it("a Kismet map: 0 measured, 0 interpolated, its native count, logged packets", async () => {
    const payload = { ...kismetMapPayload(), unlocated_sightings: 4 };
    const c = await drawn(payload);
    const fig = (k: string) => c.querySelector(`[data-row="${k}"] .map-legend__fig`)!.textContent;
    expect(fig("measured")).toBe("0");
    expect(fig("interpolated")).toBe("0");
    expect(fig("native")).toBe("3");
    expect(c.querySelector('[data-row="unplaced-sightings"]')!.textContent).toContain(
      "4 logged packets could not be placed",
    );
  });

  it("an airodump map: no native row, sightings wording unchanged", async () => {
    const c = await drawn(mapTrackOnly());
    expect(c.querySelector('[data-row="native"]')).toBeNull();
    expect(c.querySelector('[data-row="unplaced-sightings"]')!.textContent).toContain("9 sightings could not be placed");
  });
});

describe("collector family reaches the notices and the popup (NAT-01)", () => {
  it("a Kismet map shows the Kismet not-configured notice", async () => {
    const c = await drawn(kismetMapPayload());
    expect(c.querySelector('[data-notice="not-configured"]')!.textContent).toBe(
      noticeNotConfigured("kismet"),
    );
    expect(c.querySelector('[data-notice="not-configured"]')!.textContent).not.toContain("GPS track");
  });

  it("a Kismet map shows the Kismet tiles-failed notice", async () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const c = await drawn(kismetMapPayload());
    await waitFor(() => expect(c.querySelector('[data-notice="tiles-failed"]')).toBeTruthy());
    expect(c.querySelector('[data-notice="tiles-failed"]')!.textContent).toBe(noticeTilesFailed("kismet"));
  });

  it("a Kismet stack's popup says Kismet's own GPS fix", async () => {
    const payload = sessionMapOf({
      aps: [nativeApFeature(901, 200), nativeApFeature(902, 200)],
      track: mapTrackOf([[mapPosition(200), mapPosition(201)]]),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
      collector_kind: "kismet",
    });
    const c = await drawn(payload);
    unclusteredRoute(c);
    fireEvent.click(c.querySelector("path.ap-marker")!);
    await waitFor(() => expect(document.querySelector(".map-popup__note")).toBeTruthy());
    expect(document.querySelector(".map-popup__note")!.textContent).toBe(stackPopupNote("kismet"));
  });
});

describe("Kismet session without a drawable route (Pitfall 4; operator decision 2026-10-17)", () => {
  const sessionWith = (gps_fixes: number): Reply =>
    ok({ card: { ...cardHappy, session_id: 7, name: "kismet-drive", gps_fixes }, track_states: null });
  const kismetMap = (withAps: boolean, collector_kind: "airodump" | "kismet" = "kismet") =>
    sessionMapOf({
      aps: withAps ? [nativeApFeature(901, 200), nativeApFeature(902, 201)] : [],
      track: mapTrackOf(null),
      unlocated_sightings: 3,
      unpositioned_aps: 4,
      ambiguous_aps: 0,
      collector_kind,
    });
  const noRouteNotes = (c: HTMLElement) => c.querySelectorAll('[data-line="no-route"]');

  it("zero fixes, placed APs: draws the markers, no track row, one no-route note", async () => {
    serve({ session: sessionWith(0), map: ok(kismetMap(true)) });
    const { container: c } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(c.querySelector(".leaflet-container")).toBeTruthy());
    expect(screen.queryByText(NO_TRACK_HEADING)).toBeNull();
    unclusteredRoute(c);
    expect(c.querySelectorAll("path.ap-marker").length).toBe(2);
    expect(c.querySelector('[data-row="track"]')).toBeNull();
    expect(noRouteNotes(c).length).toBe(1);
    expect(noRouteNotes(c)[0]!.textContent).toBe(KISMET_NO_ROUTE_NOTE);
  });

  it("zero fixes, nothing placed: the empty state with the Kismet body", async () => {
    serve({ session: sessionWith(0), map: ok(kismetMap(false)) });
    const { container: c } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_HEADING)).toBeTruthy());
    expect(c.textContent).toContain(KISMET_NO_ROUTE_EMPTY_BODY);
    expect(c.textContent).not.toContain(noTrackBody(4, 3, 0));
    expect(c.querySelector(".leaflet-container")).toBeNull();
  });

  it("fixes but no line, placed APs: draws the map with no note", async () => {
    serve({ session: sessionWith(5), map: ok(kismetMap(true)) });
    const { container: c } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(c.querySelector(".leaflet-container")).toBeTruthy());
    expect(c.querySelector('[data-row="track"]')).toBeNull();
    expect(noRouteNotes(c).length).toBe(0);
    expect(c.textContent).not.toContain(KISMET_NO_ROUTE_NOTE);
  });

  it("fixes but no line, nothing placed: the line heading and the logged-packets fixesBody", async () => {
    serve({ session: sessionWith(5), map: ok(kismetMap(false)) });
    const { container: c } = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_LINE_HEADING)).toBeTruthy());
    expect(c.textContent).toContain(fixesBody(5, 4, 3, 0, "kismet"));
    expect(c.textContent).toContain("3 logged packets could not be placed.");
    expect(c.textContent).not.toContain(KISMET_NO_ROUTE_EMPTY_BODY);
    // FE-WR-02: a Kismet empty state never credits the fixes or the track with placing networks.
    expect(c.textContent).not.toContain("no network could be placed from them");
    expect(c.textContent).not.toContain("from the GPS track");
  });

  it("airodump is unchanged: zero fixes keep noTrackBody, fixes keep the sightings fixesBody, no note", async () => {
    serve({ session: sessionWith(0), map: ok(kismetMap(false, "airodump")) });
    let c = renderAt("/app/sessions/7/map").container;
    await waitFor(() => expect(screen.getByText(NO_TRACK_HEADING)).toBeTruthy());
    expect(c.textContent).toContain(noTrackBody(4, 3, 0));
    expect(c.textContent).not.toContain(KISMET_NO_ROUTE_EMPTY_BODY);
    cleanup();
    fetchMock.mockReset();
    serve({ session: sessionWith(5), map: ok(kismetMap(false, "airodump")) });
    c = renderAt("/app/sessions/7/map").container;
    await waitFor(() => expect(screen.getByText(NO_TRACK_LINE_HEADING)).toBeTruthy());
    expect(c.textContent).toContain(fixesBody(5, 4, 3, 0));
    expect(c.textContent).toContain("3 sightings could not be placed.");
    cleanup();
    fetchMock.mockReset();
    serve({ session: sessionWith(0), map: ok(kismetMap(true, "airodump")) });
    c = renderAt("/app/sessions/7/map").container;
    await waitFor(() => expect(c.querySelector(".leaflet-container")).toBeTruthy());
    expect(noRouteNotes(c).length).toBe(0);
  });
});

describe("notices and tiles", () => {
  it("no key: not-configured notice, markers, no tile layer, no privacy line", async () => {
    const c = await drawn();
    unclusteredRoute(c);
    const n = c.querySelector('[data-notice="not-configured"]')!;
    expect(n.getAttribute("role")).toBe("status");
    expect(n.textContent).toBe(noticeNotConfigured("airodump"));
    expect(c.querySelectorAll("path.ap-marker").length).toBe(9);
    expect(c.querySelectorAll(".leaflet-tile-pane .leaflet-layer").length).toBe(0);
    expect(c.querySelector(".map-legend__privacy")).toBeNull();
  });

  it("keyed: no notice, privacy line, one tile layer", async () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    const c = await drawn();
    expect(notices(c).length).toBe(0);
    expect(c.querySelector(".map-legend__privacy")).toBeTruthy();
    expect(c.querySelectorAll(".leaflet-tile-pane .leaflet-layer").length).toBe(1);
  });

  it("keyed and offline at mount: tiles-failed, everything still drawn", async () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const c = await drawn();
    unclusteredRoute(c);
    await waitFor(() => expect(c.querySelector('[data-notice="tiles-failed"]')).toBeTruthy());
    expect(c.querySelector('[data-notice="tiles-failed"]')!.textContent).toBe(noticeTilesFailed("airodump"));
    expect(c.querySelectorAll("path.ap-marker").length).toBe(9);
    expect(c.querySelectorAll("path.map-track").length).toBe(1);
    expect(c.querySelector(".map-legend__privacy")).toBeTruthy();
  });

  it("keyed: a tile error event after mount shows tiles-failed", async () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    const c = await drawn();
    expect(notices(c).length).toBe(0);
    const img = c.querySelector("img.leaflet-tile") as HTMLImageElement;
    act(() => {
      img.dispatchEvent(new Event("error"));
    });
    await waitFor(() => expect(c.querySelector('[data-notice="tiles-failed"]')).toBeTruthy());
  });

  it("no key and offline: exactly the not-configured notice", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const c = await drawn();
    expect(notices(c).length).toBe(1);
    expect(c.querySelector('[data-notice="not-configured"]')).toBeTruthy();
  });
});

describe("drawn page", () => {
  it("ambiguous count reaches the legend; all markers drawn", async () => {
    const base = mapSample();
    const aps = base.features.filter((f) => f.properties.kind !== "track");
    const c = await drawn(
      sessionMapOf({
        aps: aps as Parameters<typeof sessionMapOf>[0]["aps"],
        track: mapTrackOf([[mapPosition(1), mapPosition(2)]]),
        unlocated_sightings: 0,
        unpositioned_aps: 0,
        ambiguous_aps: 2,
      }),
    );
    expect(c.querySelector('[data-row="ambiguous"]')!.textContent).toBe(
      "2 networks not placed because their position error is ambiguous",
    );
    unclusteredRoute(c);
    expect(c.querySelectorAll("path.ap-marker").length).toBe(9);
  });

  it("toolbar links are secondary buttons; heading idiom and DOM order", async () => {
    const c = await drawn();
    for (const a of c.querySelectorAll(".route-map__links a")) {
      expect(a.className).toBe("btn btn--secondary");
    }
    const h2 = c.querySelector("h2")!;
    expect(h2.className).toBe("network-table__heading route-map__name");
    expect(h2.textContent).toBe("ref-drive");
    expect(h2.getAttribute("title")).toBe("session_key: ref-drive-2025-09-16");
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-299, A-11-11): the name
    // sits after the links so it can fold into their row below 640; >= 640 grid areas still
    // place it beside the controls.
    const toolbar = c.querySelector(".route-map__toolbar")!;
    expect((toolbar.children[0] as HTMLElement).className).toBe("route-map__links");
    expect(toolbar.children[1]).toBe(h2);
    expect((toolbar.children[2] as HTMLElement).className).toBe("route-map__controls");
    expect(toolbar.children.length).toBe(3);
    expect(screen.getByRole("heading", { level: 2 })).toBe(h2);
    const stage = c.querySelector(".route-map__stage")!;
    expect((stage.children[0] as HTMLElement).classList.contains("map-legend")).toBe(true);
    expect((stage.children[1] as HTMLElement).classList.contains("route-map__canvas")).toBe(true);
  });

  it("the legend toggle collapses it and the canvas stays", async () => {
    const c = await drawn();
    const toggle = screen.getByRole("button", { name: /Legend/ });
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(c.querySelector(".route-map__canvas")).toBeTruthy();
  });

  it("imports leaflet.css before RouteMap.css", () => {
    expect(routeSource.indexOf('import "leaflet/dist/leaflet.css"')).toBeGreaterThan(-1);
    expect(routeSource.indexOf('import "leaflet/dist/leaflet.css"')).toBeLessThan(
      routeSource.indexOf('import "./RouteMap.css"'),
    );
  });
});

const css = pageCss.replace(/\/\*[\s\S]*?\*\//g, "");
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1]!.trim(),
  body: m[2]!,
}));
const count = (s: string, token: string) => s.split(token).length - 1;
const bounded = (s: string, token: string) =>
  (s.match(new RegExp(`${token}(?![a-z0-9-])`, "g")) ?? []).length;

// 09-UI-SPEC § Lens colour map (binding): (lens, key, token).
const LENS_MAP: Array<[string, string, string]> = [
  ["security", "wep", "--color-danger"],
  ["security", "open", "--color-warning"],
  ["security", "wpa", "--color-success"],
  ["security", "wpa2", "--color-success"],
  ["security", "wpa3", "--color-success"],
  ["security", "wpa3_transition", "--color-data-blue"],
  ["security", "enterprise", "--color-data-blue"],
  ["security", "unknown", "--color-neutral"],
  ["security", "none", "--color-ink-subtle"],
  ["band", "2.4", "--color-cat-1"],
  ["band", "5", "--color-cat-2"],
  ["band", "6", "--color-cat-5"],
  ["band", "unknown", "--color-neutral"],
  ...[0, 1, 2, 3, 4, 5, 6, 7].map((i): [string, string, string] => ["vendor", `v${i}`, `--color-cat-${i + 1}`]),
  ["vendor", "other", "--color-neutral"],
  ["vendor", "rand", "--color-ink-subtle"],
  ["vendor", "none", "--color-ink"],
  ...[5, 4, 3, 2, 1].map((i): [string, string, string] => ["signal", `s${i}`, `--color-signal-${i}`]),
  ["signal", "none", "--color-neutral"],
];

describe("RouteMap.css census", () => {
  it("is not empty and uses real tokens only", () => {
    expect(css.length).toBeGreaterThan(500);
    expect(/#[0-9a-fA-F]{3,8}\b/.test(css)).toBe(false);
    const used = Array.from(css.matchAll(/var\((--[a-z0-9-]+)\)/g)).map((m) => m[1]!);
    expect(used.length).toBeGreaterThan(0);
    for (const t of used) expect(tokensCss.includes(`${t}:`), t).toBe(true);
  });

  it("every px literal outside @media preludes is 1px", () => {
    const noPreludes = css.replace(/@media[^{]*\{/g, "{");
    const px = noPreludes.match(/\d+(\.\d+)?px/g) ?? [];
    expect(px.filter((v) => v !== "1px")).toEqual([]);
  });

  // A-09-1 (09-UI-SPEC): amends the Phase 8 census. D-230 puts the security colours on the
  // markers at rest, so the old "no reserved palette" and "exactly neutral and surface" rows
  // cannot hold. The replacement pins the same split: the semantic and category tokens live
  // ONLY inside `--lens-c` rule bodies, and the circles and track never see them.
  it("A-09-1: no accent, no strong blue, no tint; every lens token present", () => {
    expect(count(css, "--color-accent"), "accent prefix").toBe(0);
    expect(count(css, "--color-data-blue-strong")).toBe(0);
    expect(count(css, "-tint")).toBe(0);
    const names = [
      "danger", "warning", "success", "data-blue", "neutral", "ink-subtle", "ink",
      "cat-1", "cat-2", "cat-3", "cat-4", "cat-5", "cat-6", "cat-7", "cat-8",
      "signal-1", "signal-2", "signal-3", "signal-4", "signal-5",
    ];
    for (const n of names) {
      expect(bounded(css, `--color-${n}`), n).toBeGreaterThan(0);
    }
  });

  it("A-09-1: lens-only tokens occur only inside --lens-c rule bodies", () => {
    const lensOnly = ["danger", "warning", "success", "data-blue", "cat-[1-8]", "signal-[1-5]"];
    const outside = rules.filter((r) => !/^\s*--lens-c:/.test(r.body.trim()));
    for (const n of lensOnly) {
      const re = new RegExp(`--color-${n}(?![a-z0-9-])`);
      for (const r of outside) expect(re.test(r.body), `${n} in ${r.selector}`).toBe(false);
    }
  });

  it("measured dot fills and ring strokes from --lens-c; circles and track do not", () => {
    const dot = rules.find((r) => /^\.ap-marker--measured,\s*\.ap-marker--native$/.test(r.selector))!;
    for (const d of [
      "fill: var(--lens-c, var(--color-neutral))",
      "fill-opacity: 1",
      "stroke: var(--color-surface)",
      "stroke-width: var(--map-dot-halo-w)",
    ]) expect(dot.body.includes(d), d).toBe(true);
    const ring = rules.find((r) => /^\.ap-marker--interpolated,\s*\.ap-marker--other$/.test(r.selector))!;
    for (const d of [
      "stroke: var(--lens-c, var(--color-neutral))",
      "stroke-width: var(--map-ring-w)",
      "stroke-dasharray: var(--map-ring-dash)",
      "fill-opacity: 0",
    ]) expect(ring.body.includes(d), d).toBe(true);
    const radius = rules.find((r) => r.selector === ".ap-radius")!;
    const track = rules.find((r) => r.selector === ".map-track")!;
    expect(radius.body.includes("--lens-c")).toBe(false);
    expect(track.body.includes("--lens-c")).toBe(false);
    const colours = (b: string) => Array.from(new Set(Array.from(b.matchAll(/--color-[a-z0-9-]+/g)).map((m) => m[0]))).sort();
    expect(colours(radius.body)).toEqual(["--color-neutral"]);
    expect(colours(track.body)).toEqual(["--color-ink-subtle"]);
  });

  it("the 30-row lens mapping table: exactly one rule per (lens, key), exactly its token", () => {
    expect(LENS_MAP.length).toBe(30);
    for (const [lens, key, token] of LENS_MAP) {
      const sel = `.route-map[data-lens="${lens}"] [data-lens-${lens}="${key}"]`;
      const hits = rules.filter((r) => r.selector === sel);
      expect(hits.length, sel).toBe(1);
      expect(hits[0]!.body.replace(/\s+/g, " ").trim(), sel).toBe(`--lens-c: var(${token});`);
    }
  });

  it("--lens-c is declared only under the closed-vocabulary selector shape", () => {
    const decl = rules.filter((r) => r.body.includes("--lens-c:"));
    expect(decl.length).toBe(30);
    for (const r of decl) {
      expect(
        /^\.route-map\[data-lens="(security|band|vendor|signal)"\] \[data-lens-\1="[a-z0-9_.]+"\]$/.test(r.selector),
        r.selector,
      ).toBe(true);
    }
  });

  it("every .leaflet- rule is scoped under the canvas; close button is the specific selector", () => {
    for (const r of rules.filter((x) => x.selector.includes(".leaflet-"))) {
      for (const sel of r.selector.split(",")) expect(sel.includes(".route-map__canvas"), sel).toBe(true);
    }
    const close = rules.filter((r) => r.selector.includes("leaflet-popup-close-button"));
    expect(close.some((r) => r.selector === ".route-map__canvas.leaflet-container a.leaflet-popup-close-button")).toBe(true);
  });

  // D-678 / D-728 (mechanism B): the map panes and the no-tiles ground pin color-scheme: light so
  // their light-dark() tokens resolve to the light values on Positron; chrome is never listed.
  it("D-728: exactly the map panes and the ground declare color-scheme: light", () => {
    const lit = rules
      .filter((r) => /color-scheme:\s*light\s*;/.test(r.body))
      .flatMap((r) => r.selector.split(",").map((s) => s.replace(/\s+/g, " ").trim()))
      .sort();
    expect(lit).toEqual(
      [
        ".route-map__canvas .leaflet-compare-status-pane",
        ".route-map__canvas .leaflet-marker-pane",
        ".route-map__canvas .leaflet-overlay-pane",
        ".route-map__canvas .leaflet-shadow-pane",
        ".route-map__canvas.leaflet-container::before",
      ].sort(),
    );
    expect(/color-scheme:\s*dark/.test(css)).toBe(false);
    expect(/\bfilter\s*:/.test(css)).toBe(false);
    const ground = rules.find((r) => r.selector === ".route-map__canvas.leaflet-container::before")!;
    expect(ground.body.includes("background: var(--color-surface-sunken)")).toBe(true);
  });

  it("D-750: toolbar link buttons are bare at rest and underline on hover and focus", () => {
    const rest = rules.find((r) => r.selector === ".route-map__links a.btn")!;
    expect(rest.body.replace(/\s+/g, " ").trim()).toBe("text-decoration: none;");
    const live = rules.find((r) => r.selector.startsWith(".route-map__links a.btn:hover"))!;
    expect(live.selector.replace(/\s+/g, " ")).toBe(
      ".route-map__links a.btn:hover, .route-map__links a.btn:focus-visible",
    );
    expect(live.body.replace(/\s+/g, " ").trim()).toBe("text-decoration: underline;");
  });

  it("D-732: lens inner joins stay border-radius: 0 with 6px outer corners and an ink pressed state", () => {
    const btn = rules.find((r) => r.selector === ".route-map__lens-btn")!;
    expect(btn.body.includes("border-radius: 0;")).toBe(true);
    expect(pageCss.includes("D-732")).toBe(true);
    const pressed = rules.find((r) => r.selector === '.route-map__lens-btn[aria-pressed="true"]')!;
    expect(pressed.body.includes("background: var(--color-ink)")).toBe(true);
    expect(pressed.body.includes("--color-accent")).toBe(false);
  });

  it("the canvas rule isolates and sits at z-index 0", () => {
    const r = rules.find((x) => x.selector === ".route-map__canvas")!;
    expect(r.body.includes("z-index: 0")).toBe(true);
    expect(r.body.includes("isolation: isolate")).toBe(true);
  });

  it("the route source holds no url scheme", () => {
    expect(/https?:\/\//.test(routeSource)).toBe(false);
  });
});

describe("RouteMap.css toolbar census (D-225, A-09-3, A-09-4, E-09-1, E-09-2)", () => {
  const decls = (body: string) =>
    body.split(";").map((d) => d.replace(/\s+/g, " ").trim()).filter(Boolean);
  const one = (sel: string, src = css) => {
    const rs = Array.from(src.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g))
      .map((m) => ({ selector: m[1]!.trim(), body: m[2]! }))
      .filter((r) => r.selector === sel);
    return rs;
  };
  const has = (sel: string, ds: string[]) => {
    const rs = one(sel);
    expect(rs.length, sel).toBeGreaterThan(0);
    const all = rs.flatMap((r) => decls(r.body));
    for (const d of ds) expect(all.includes(d), `${sel} { ${d} }`).toBe(true);
  };

  it("one grid with three areas; two rows from 640px; no 1024 toolbar block", () => {
    const first = one(".route-map__toolbar")[0]!;
    const d = decls(first.body);
    for (const x of [
      "display: grid",
      'grid-template-areas: "links" "controls" "name"',
      "row-gap: var(--space-sm)",
    ]) expect(d.includes(x), x).toBe(true);
    const at640 = css.match(/@media \(min-width: 640px\) \{([\s\S]*?\n\})\n/)![1]!;
    expect(at640.includes("grid-template-columns: auto minmax(0, 1fr)")).toBe(true);
    expect(at640.includes('grid-template-areas: "links links" "controls name"')).toBe(true);
    expect(at640.includes("column-gap: var(--space-lg)")).toBe(true);
    expect(css.includes("min-width: 1024px")).toBe(false);
    has(".route-map__links", ["grid-area: links"]);
    has(".route-map__controls", ["grid-area: controls"]);
    has(".route-map__name", ["grid-area: name", "align-self: center"]);
  });

  it("below 640 the name folds into the links row; >= 640 grid untouched (D-299, R-11-12, A-11-11)", () => {
    const narrow = css.match(/@media \(max-width: 639px\) \{([\s\S]*?\n\})\n/);
    expect(narrow, "@media (max-width: 639px)").not.toBeNull();
    const inNarrow = (sel: string) => {
      const rs = one(sel, narrow![1]!);
      expect(rs.length, `${sel} below 640`).toBe(1);
      return decls(rs[0]!.body);
    };
    const tb = inNarrow(".route-map__toolbar");
    for (const x of [
      "display: flex", "flex-wrap: wrap", "column-gap: var(--space-md)", "row-gap: var(--space-sm)",
    ]) expect(tb.includes(x), x).toBe(true);
    expect(inNarrow(".route-map__links")).toEqual(["display: contents"]);
    const nm = inNarrow(".route-map__name");
    // UPDATED BECAUSE THE CONTRACT MOVED (11-13, 11-09 note): Chrome measured the folded name
    // at 37.5 px wide at 600x667 (under 64 between the two-row and one-row link layouts), so the
    // permitted floor `min-width: var(--space-3xl)` replaces `min-width: 0`: a name that would
    // shrink below 64 px wraps onto its own row instead.
    for (const x of ["flex: 1 1 0", "min-width: var(--space-3xl)", "align-self: center"]) expect(nm.includes(x), x).toBe(true);
    expect(nm.includes("min-width: 0"), "narrow name min-width: 0").toBe(false);
    expect(inNarrow(".route-map__controls")).toEqual(["flex: 1 1 100%"]);
    // the ellipsis survives the fold: it lives on the base rule and the narrow rule never undoes it
    has(".route-map__name", ["white-space: nowrap", "overflow: hidden", "text-overflow: ellipsis", "min-width: 0"]);
    expect(/white-space|overflow|text-overflow/.test(nm.join(";"))).toBe(false);
    // the >= 640 grid is the only toolbar layout at laptop widths
    const at640 = css.match(/@media \(min-width: 640px\) \{([\s\S]*?\n\})\n/)![1]!;
    expect(at640.includes('grid-template-areas: "links links" "controls name"')).toBe(true);
    expect(css.includes("display: contents")).toBe(true);
    expect((css.match(/display: contents/g) ?? []).length).toBe(1);
  });

  // D-774 (29-26 F2): S3 draws the session name flush right on the toolbar at laptop widths. The
  // 640 block alone right-aligns it; the base rule and the phone fold keep start alignment.
  const nameAlignedEndFrom640 = (src: string) => {
    const at640 = src.match(/@media \(min-width: 640px\) \{([\s\S]*?\n\})\n/);
    const narrow = src.match(/@media \(max-width: 639px\) \{([\s\S]*?\n\})\n/);
    if (at640 === null || narrow === null) return false;
    const inWide = one(".route-map__name", at640[1]!).flatMap((r) => decls(r.body));
    const inNarrow = one(".route-map__name", narrow[1]!).flatMap((r) => decls(r.body));
    const outside = src.replace(at640[0], "").replace(narrow[0], "");
    const base = one(".route-map__name", outside).flatMap((r) => decls(r.body));
    const aligns = (ds: string[]) => ds.some((d) => d.startsWith("text-align"));
    return inWide.includes("text-align: end") && !aligns(inNarrow) && !aligns(base);
  };

  it("D-774: the session name is flush right at 640 px and up only", () => {
    expect(nameAlignedEndFrom640(css)).toBe(true);
    // Planted control: the 640 block without the rule (the HEAD stylesheet) fails.
    const head = css.replace(/\n  \.route-map__name \{\s*text-align: end;\s*\}\n/, "\n");
    expect(nameAlignedEndFrom640(head)).toBe(false);
  });

  it("the stage floor stays 200px; its comment no longer cites the 249px toolbar (A-11-11)", () => {
    has(".route-map__stage", ["min-height: var(--map-min-h)"]);
    expect(tokensCss.includes("--map-min-h: 200px;")).toBe(true);
    const comment = tokensCss.slice(0, tokensCss.indexOf("--map-min-h: 200px;"));
    const last = comment.slice(comment.lastIndexOf("/*"));
    expect(last.includes("D-299")).toBe(true);
    expect(last.includes("249")).toBe(false);
    expect(last.includes("217")).toBe(true);
  });

  it("controls, lens, label and group layout", () => {
    has(".route-map__controls", [
      "display: flex", "flex-wrap: wrap", "align-items: center",
      "column-gap: var(--space-md)", "row-gap: var(--space-sm)",
    ]);
    has(".route-map__lens", ["display: flex", "flex-wrap: wrap", "align-items: center", "gap: var(--space-sm)"]);
    has(".route-map__lens-label", [
      "font-size: var(--text-label)", "font-weight: var(--weight-semibold)",
      "color: var(--color-ink-muted)", "white-space: nowrap",
    ]);
    has(".route-map__lens-group", ["display: inline-flex"]);
  });

  it("lens buttons: 44px, E-09-1 padding, shared hairline, ink-pressed", () => {
    has(".route-map__lens-btn", [
      "min-height: var(--touch-min)", "min-width: var(--touch-min)", "padding: 0 var(--space-sm)",
      "font-size: var(--text-body)", "font-weight: var(--weight-semibold)",
      "border: 1px solid var(--color-border-strong)", "border-radius: 0",
      "background: var(--color-surface)", "color: var(--color-ink)", "cursor: pointer",
    ]);
    has(".route-map__lens-btn + .route-map__lens-btn", ["margin-inline-start: -1px"]);
    expect(one(".route-map__lens-btn:first-child").length).toBeGreaterThan(0);
    expect(one(".route-map__lens-btn:last-child").length).toBeGreaterThan(0);
    has(".route-map__lens-btn:hover:not([aria-pressed=\"true\"])", ["background: var(--color-surface-sunken)"]);
    has(".route-map__lens-btn[aria-pressed=\"true\"]", [
      "background: var(--color-ink)", "color: var(--color-surface)",
      "border-color: var(--color-ink)", "position: relative", "z-index: 1",
    ]);
  });

  it("focus-visible lifts the button and declares no outline (global ring kept)", () => {
    has(".route-map__lens-btn:focus-visible", ["position: relative", "z-index: 2"]);
    for (const r of rules.filter((x) => x.selector.includes(":focus-visible"))) {
      expect(/outline/.test(r.body), r.selector).toBe(false);
    }
  });

  it("toggle and checkbox mirror the FilterBar toggle declaration by declaration", () => {
    const map = [
      [".route-map__toggle", ".filter-bar__toggle"],
      [".route-map__checkbox", ".filter-bar__checkbox"],
    ] as const;
    for (const [mine, theirs] of map) {
      const a = one(mine);
      const b = one(theirs, filterCss);
      expect(a.length, mine).toBe(1);
      expect(b.length, theirs).toBe(1);
      expect(decls(a[0]!.body), mine).toEqual(decls(b[0]!.body));
    }
  });

  it("toolbar control colours are a subset of the ink/surface/border tokens", () => {
    const allowed = new Set([
      "--color-ink", "--color-surface", "--color-surface-sunken", "--color-border-strong", "--color-ink-muted",
    ]);
    const mine = rules.filter((r) =>
      /\.route-map__(lens|controls|toggle|checkbox)/.test(r.selector),
    );
    expect(mine.length).toBeGreaterThan(0);
    for (const r of mine) {
      for (const m of r.body.matchAll(/--color-[a-z0-9-]+/g)) {
        expect(allowed.has(m[0]), `${m[0]} in ${r.selector}`).toBe(true);
      }
    }
  });
});

describe("RouteMap.css cluster census (A-10-12)", () => {
  const decls = (body: string) =>
    body.split(";").map((d) => d.replace(/\s+/g, " ").trim()).filter(Boolean);
  const one = (sel: string) => rules.filter((r) => r.selector === sel);
  const has = (sel: string, ds: string[]) => {
    const rs = one(sel);
    expect(rs.length, sel).toBeGreaterThan(0);
    const all = rs.flatMap((r) => decls(r.body));
    for (const d of ds) expect(all.includes(d), `${sel} { ${d} }`).toBe(true);
  };

  it("icon wrapper and base mark rules carry the binding declarations", () => {
    has(".ap-cluster-icon", ["display: flex", "align-items: center", "justify-content: center"]);
    has(".ap-cluster", [
      "position: relative", "flex: none", "box-sizing: border-box", "padding: 1px",
      "background: var(--color-surface)",
      "border: var(--map-cluster-stroke-w) solid var(--color-ink)",
      "border-radius: var(--map-cluster-round)",
    ]);
  });

  it("the five size rules map s, m, l, xl, xxl to their tokens", () => {
    for (const k of ["s", "m", "l", "xl", "xxl"]) {
      has(`.ap-cluster[data-cluster-size="${k}"]`, [
        `width: var(--map-cluster-d-${k})`, `height: var(--map-cluster-d-${k})`,
      ]);
    }
  });

  it("the outline is dashed only for the estimated tier, solid otherwise", () => {
    const est = one('.ap-cluster[data-cluster-tier="estimated"]');
    expect(est.length).toBe(1);
    expect(decls(est[0]!.body)).toEqual(["border-style: dashed"]);
    const dashed = rules.filter((r) => /border-style:\s*dashed|dashed/.test(r.body) && r.selector.includes(".ap-cluster"));
    expect(dashed.map((r) => r.selector)).toEqual(['.ap-cluster[data-cluster-tier="estimated"]']);
    const base = one(".ap-cluster")[0]!;
    expect(base.body.includes("dashed")).toBe(false);
    expect(decls(base.body)).toContain("border: var(--map-cluster-stroke-w) solid var(--color-ink)");
  });

  it("the ring background is exactly the lens colour with a surface fallback", () => {
    has(".ap-cluster__ring", [
      "position: relative", "width: 100%", "height: 100%",
      "border-radius: var(--map-cluster-round)",
      "background: var(--lens-c, var(--color-surface))",
    ]);
  });

  it("the count is an ink-on-surface mono disc inside the ring", () => {
    has(".ap-cluster__count", [
      "position: absolute", "inset: var(--map-cluster-ring-w)", "display: flex",
      "align-items: center", "justify-content: center",
      "border-radius: var(--map-cluster-round)", "background: var(--color-surface)",
      "color: var(--color-ink)", "font-family: var(--font-mono)",
      "font-size: var(--text-label)", "font-weight: var(--weight-semibold)",
      "line-height: 1", "font-variant-numeric: tabular-nums", "white-space: nowrap",
    ]);
  });

  it("cluster rules name only ink, surface and neutral colour tokens", () => {
    const allowed = new Set(["--color-ink", "--color-surface", "--color-neutral"]);
    const mine = rules.filter((r) => r.selector.includes(".ap-cluster"));
    expect(mine.length).toBeGreaterThanOrEqual(10);
    for (const r of mine) {
      for (const m of r.body.matchAll(/--color-[a-z0-9-]+/g)) {
        expect(allowed.has(m[0]), `${m[0]} in ${r.selector}`).toBe(true);
      }
      expect(/--cat-|--signal-/.test(r.body), r.selector).toBe(false);
    }
  });

  it("no cluster rule declares --lens-c", () => {
    for (const r of rules.filter((x) => x.selector.includes(".ap-cluster"))) {
      expect(r.body.includes("--lens-c:"), r.selector).toBe(false);
    }
  });

  it("stripes are hidden by default and shown by exactly one band-and-mixed rule", () => {
    has(".ap-cluster__stripes", [
      "position: absolute", "inset: 0", "display: none", "gap: 1px",
      "background: var(--color-surface)", "border-radius: var(--map-cluster-round)",
      "overflow: hidden", "transform: rotate(45deg)",
    ]);
    const shown = rules.filter((r) => r.selector.endsWith(".ap-cluster__stripes") && r.selector !== ".ap-cluster__stripes");
    expect(shown.map((r) => r.selector)).toEqual([
      '.route-map[data-lens="band"] .ap-cluster[data-lens-band="mixed"] .ap-cluster__stripes',
    ]);
    expect(decls(shown[0]!.body)).toEqual(["display: flex"]);
    has(".ap-cluster__stripe", ["flex: 1", "background: var(--lens-c, var(--color-neutral))"]);
  });

  it("the badge is hidden by default and shown by exactly one security rule", () => {
    has(".ap-cluster__badge", [
      "display: none", "color: var(--color-surface)", "border: 1px solid var(--color-surface)",
      "background: var(--lens-c, var(--color-neutral))",
      "width: var(--map-cluster-badge-d)", "height: var(--map-cluster-badge-d)",
    ]);
    const shown = rules.filter((r) => r.selector.includes(".ap-cluster__badge") && r.selector !== ".ap-cluster__badge");
    expect(shown.map((r) => r.selector)).toEqual(['.route-map[data-lens="security"] .ap-cluster__badge']);
    expect(decls(shown[0]!.body)).toEqual(["display: flex"]);
  });

  it("the legend swatch sizes to --map-swatch", () => {
    has(".ap-cluster--swatch", ["width: var(--map-swatch)", "height: var(--map-swatch)"]);
  });

  it("mixed keys never carry --lens-c, and the lens rule count stays 30", () => {
    for (const r of rules.filter((x) => /data-lens-(vendor|band)="mixed"/.test(x.selector))) {
      expect(r.body.includes("--lens-c:"), r.selector).toBe(false);
    }
    expect(rules.filter((r) => r.body.includes("--lens-c:")).length).toBe(30);
  });
});

describe("lens switch and toolbar controls (D-225, D-226, D-227)", () => {
  const search = () => screen.getByTestId("url-search").textContent;
  const navtype = () => screen.getByTestId("url-navtype").textContent;
  const root = (c: HTMLElement) => c.querySelector(".route-map")!;
  const btn = (c: HTMLElement, o: string) =>
    c.querySelector(`button[data-lens-option="${o}"]`) as HTMLButtonElement;
  const pressed = (c: HTMLElement) =>
    Array.from(c.querySelectorAll("button[data-lens-option]"))
      .filter((b) => b.getAttribute("aria-pressed") === "true")
      .map((b) => b.getAttribute("data-lens-option"));

  it("default: group, four buttons in order, security pressed, checkbox off", async () => {
    const c = await drawn();
    expect(root(c).getAttribute("data-lens")).toBe("security");
    const group = c.querySelector('[role="group"][aria-labelledby="map-lens-label"]')!;
    expect(group).toBeTruthy();
    expect(c.querySelector("#map-lens-label")!.textContent).toBe("Colour by");
    const buttons = Array.from(group.querySelectorAll("button[data-lens-option]"));
    expect(buttons.map((b) => b.getAttribute("data-lens-option"))).toEqual(["security", "band", "vendor", "signal"]);
    expect(buttons.map((b) => b.textContent)).toEqual(["Security", "Band", "Vendor", "Signal"]);
    for (const b of buttons) expect(b.getAttribute("type")).toBe("button");
    expect(pressed(c)).toEqual(["security"]);
    expect(c.querySelector(".route-map__controls")!.outerHTML.includes("accent")).toBe(false);
    const box = c.querySelector('[data-testid="map-hide-self-input"]') as HTMLInputElement;
    expect(box.checked).toBe(false);
    const label = c.querySelector('[data-testid="map-hide-self"]')!;
    expect(label.textContent).toBe("Hide my own APs");
    expect(label.getAttribute("title")).toBe(HIDE_SELF_TITLE);
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-299, A-11-11).
    const toolbar = c.querySelector(".route-map__toolbar")!;
    expect((toolbar.children[0] as HTMLElement).className).toBe("route-map__links");
    expect(toolbar.children[1]!.tagName).toBe("H2");
    expect((toolbar.children[2] as HTMLElement).className).toBe("route-map__controls");
  });

  it("controls are absent unless the map is drawn; present when stale", async () => {
    const none = (c: HTMLElement) => {
      expect(c.querySelector("[data-lens-option]")).toBeNull();
      expect(c.querySelector('[data-testid="map-hide-self-input"]')).toBeNull();
    };
    none(renderAt("/app/sessions/abc/map").container);
    cleanup();
    serve({ session: "pending" });
    none(renderAt("/app/sessions/7/map").container);
    cleanup();
    serve({ session: { status: 404, body: REFUSAL_404 } });
    const refused = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(refused.container.textContent!.includes("no session with id")).toBe(true));
    none(refused.container);
    cleanup();
    serve({ session: sessionOk, map: "pending" });
    none(renderAt("/app/sessions/7/map").container);
    cleanup();
    serve({ session: sessionOk, map: ok(mapTrackless()) });
    const empty = renderAt("/app/sessions/7/map");
    await waitFor(() => expect(screen.getByText(NO_TRACK_HEADING)).toBeTruthy());
    none(empty.container);
    cleanup();
    const c = await drawn();
    serve({ session: fail, map: ok(mapSample()) });
    refocus();
    await waitFor(() => expect(c.querySelector('[data-notice="stale"]')).toBeTruthy());
    expect(c.querySelectorAll("[data-lens-option]").length).toBe(4);
  });

  it("?lens=band is read; the legend follows", async () => {
    const c = await drawn(mapSample(), "?lens=band");
    expect(pressed(c)).toEqual(["band"]);
    expect(root(c).getAttribute("data-lens")).toBe("band");
    expect(c.querySelector('[data-section="lens"] .map-legend__section')!.textContent).toBe("Colour by band");
  });

  it.each(["__proto__", "foo", "constructor", ""])("?lens=%s falls back to security, URL kept", async (v) => {
    const c = await drawn(mapSample(), `?lens=${v}`);
    expect(pressed(c)).toEqual(["security"]);
    expect(root(c).getAttribute("data-lens")).toBe("security");
    expect(search()).toBe(`?lens=${v}`);
    expect(navtype()).toBe("POP");
  });

  it("D-403: the URL's k wins over the card's and survives a lens click", async () => {
    const c = await drawn(mapSample(), "?k=other-key");
    fireEvent.click(btn(c, "band"));
    expect(search()).toBe("?lens=band&k=other-key");
    const hrefs = Array.from(c.querySelectorAll(".route-map__links a")).map((a) => a.getAttribute("href")!);
    expect(hrefs[1]!.endsWith("/sessions/7/networks?k=other-key")).toBe(true);
    expect(hrefs[2]!.endsWith("/sessions/7/pqc?k=other-key")).toBe(true);
  });

  it("clicks push, the pressed button is inert, Back and Forward restore", async () => {
    const c = await drawn();
    fireEvent.click(btn(c, "band"));
    expect(search()).toBe("?lens=band&k=ref-drive-2025-09-16");
    expect(navtype()).toBe("PUSH");
    expect(pressed(c)).toEqual(["band"]);
    expect(root(c).getAttribute("data-lens")).toBe("band");
    fireEvent.click(btn(c, "band"));
    expect(search()).toBe("?lens=band&k=ref-drive-2025-09-16");
    fireEvent.click(btn(c, "security"));
    expect(search()).toBe("?k=ref-drive-2025-09-16");
    expect(navtype()).toBe("PUSH");
    fireEvent.click(btn(c, "security"));
    expect(navtype()).toBe("PUSH");
    fireEvent.click(screen.getByTestId("history-back"));
    expect(pressed(c)).toEqual(["band"]);
    expect(root(c).getAttribute("data-lens")).toBe("band");
    expect(navtype()).toBe("POP");
    fireEvent.click(screen.getByTestId("history-back"));
    expect(pressed(c)).toEqual(["security"]);
    expect(root(c).getAttribute("data-lens")).toBe("security");
  });

  it("a lens click keeps every marker node, its geometry and the open popup (D-227)", async () => {
    const c = await drawn(mapLensDiverse());
    unclusteredRoute(c);
    const paths = Array.from(c.querySelectorAll("path.ap-marker"));
    expect(paths.length).toBe(47);
    paths.forEach((p, i) => ((p as unknown as { __k: number }).__k = i));
    const keyOf = (p: Element) => (p as unknown as { __k: number }).__k;
    // A path's d is in layer-point space, which a pan never changes; a pan only moves the
    // map pane. So the view is judged by the pane position, and d is compared strictly,
    // "M0 0" (clipped) included, so a marker leaving or entering the screen also fails.
    const pane = () => mapPanePos(c);
    const snapshot = () => {
      const ds: (string | null)[] = [];
      for (const p of Array.from(c.querySelectorAll("path.ap-marker"))) ds[keyOf(p)] = p.getAttribute("d");
      return ds;
    };
    let ds = snapshot();
    let t0 = pane();
    expect(t0).not.toBe("||");
    const check = () => {
      const now = Array.from(c.querySelectorAll("path.ap-marker"));
      expect(now.length).toBe(47);
      let compared = 0;
      // Draw order may change with the lens (D-228), so identity is matched by expando.
      for (const p of now) {
        const k = (p as unknown as { __k?: number }).__k;
        expect(k).toBeDefined();
        expect(p.getAttribute("d")).toBe(ds[k!]);
        if (ds[k!] !== "M0 0") compared += 1;
      }
      // Anti-vacuity: at least one drawn (not clipped) marker was actually compared.
      expect(compared).toBeGreaterThan(0);
      expect(pane()).toBe(t0);
      expect(new Set(now.map(keyOf)).size).toBe(47);
    };
    for (const o of ["band", "vendor", "signal", "security"]) {
      fireEvent.click(btn(c, o));
      check();
    }
    const first = c.querySelector('path.ap-marker[data-stack-index="0"]')!;
    act(() => {
      first.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    // Re-baseline after the popup's auto-pan: the popup, not the lens, moved the view.
    ds = snapshot();
    t0 = pane();
    fireEvent.click(btn(c, "band"));
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    expect(document.querySelector(".map-popup__entry dt")!.textContent).toBe("Band");
    check();
  });

  // Phase 11 D-290 supersedes the Phase 9 "no hide_self" half of this row: hide-self now
  // rides every sibling and popup link; the lens still never does (D-292).
  it("toolbar and popup links carry hide_self but never the lens", async () => {
    const c = await drawn(mapSample(), "?lens=band&hide_self=true");
    unclusteredRoute(c);
    const hrefs = Array.from(c.querySelectorAll(".route-map__links a")).map((a) => a.getAttribute("href")!);
    expect(hrefs[1]!.endsWith("/sessions/7/networks?hide_self=true&k=ref-drive-2025-09-16")).toBe(true);
    expect(hrefs[2]!.endsWith("/sessions/7/pqc?hide_self=true&k=ref-drive-2025-09-16")).toBe(true);
    for (const h of hrefs) expect(/lens/.test(h)).toBe(false);
    const first = c.querySelector('path.ap-marker[data-stack-index="0"]')!;
    act(() => {
      first.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });
    const link = document.querySelector(".map-popup__link")!.getAttribute("href")!;
    expect(/lens/.test(link)).toBe(false);
    const sp = new URLSearchParams(link.split("?")[1] ?? "");
    expect(Array.from(sp.keys()).sort()).toEqual(["hide_self", "k", "q"]);
    expect(sp.get("hide_self")).toBe("true");
  });

  it("the route reads URL state only through parseMapState and mapUrlParams", () => {
    expect(routeSource.includes("parseMapState(")).toBe(true);
    expect(routeSource.includes("mapUrlParams(")).toBe(true);
    expect(routeSource.includes("TRUE_TOKENS")).toBe(false);
  });
});

describe("hide my own APs (D-235, R-09-16, R-09-17)", () => {
  const search = () => screen.getByTestId("url-search").textContent;
  const navtype = () => screen.getByTestId("url-navtype").textContent;
  const markers = (c: HTMLElement) => c.querySelectorAll("path.ap-marker").length;
  const hiddenLine = (c: HTMLElement) => c.querySelector('[data-line="hidden-self"]');
  const summary = (c: HTMLElement) => c.querySelector(".map-legend__summary")!.textContent;
  const group2 = (c: HTMLElement) =>
    ["unpositioned", "unplaced-sightings", "ambiguous"].map((r) =>
      /\d+/.exec(c.querySelector(`[data-row="${r}"]`)!.textContent!)![0],
    );
  const lensRows = (c: HTMLElement) =>
    Array.from(c.querySelectorAll('[data-row="lens"]')).map((r) => r.textContent!);
  const openStack = (c: HTMLElement, i: number) =>
    act(() => {
      c.querySelector(`path.ap-marker[data-stack-index="${i}"]`)!.dispatchEvent(
        new MouseEvent("click", { bubbles: true, cancelable: true }),
      );
    });

  it("mapSample: self marker not drawn, stack heading counts drawn, hidden line, group 2 whole", async () => {
    const c = await drawn(mapSample(), "?hide_self=true");
    unclusteredRoute(c);
    expect(markers(c)).toBe(8);
    openStack(c, 1);
    const pop = document.querySelector(".leaflet-popup-content")!.textContent!;
    expect(pop.includes("2 networks at this position")).toBe(true);
    expect(pop.includes("Home 5G")).toBe(false);
    expect(c.querySelector(".map-legend")!.textContent!.includes("1 self network hidden and left out of the counts below")).toBe(true);
    expect(c.querySelector(".map-legend")!.textContent!.includes(WHOLE_SESSION_LABEL)).toBe(true);
    expect(c.querySelector('[data-row="unpositioned"]')!.textContent!.includes("4 networks")).toBe(true);
    expect(c.querySelector('[data-row="unplaced-sightings"]')!.textContent!.includes("9 sightings")).toBe(true);
  });

  it("mapLensDiverse: drawn set, circles, summary, hidden line, group 2, ranking and sums", async () => {
    const c = await drawn(mapLensDiverse(), "?lens=vendor&hide_self=true");
    unclusteredRoute(c);
    expect(markers(c)).toBe(43);
    expect(c.querySelectorAll("path.ap-radius").length).toBe(1);
    expect(summary(c)).toBe("43 networks on the map at 14 positions");
    expect(c.querySelector(".map-legend")!.textContent!.includes("4 self networks hidden and left out of the counts below")).toBe(true);
    expect(group2(c)).toEqual(["3", "5", "2"]);
    const names = [
      "Vendor A", "Vendor B", "__proto__", "constructor", "Vendor C", "Vendor D", "Vendor H", "Vendor E",
    ];
    const rows = lensRows(c);
    names.forEach((n, i) => expect(rows[i]!.includes(n), `${n} at ${i}`).toBe(true));
    expect(rows[6]).toBe("1 Vendor H");
    for (const o of ["security", "band", "vendor", "signal"]) {
      fireEvent.click(c.querySelector(`button[data-lens-option="${o}"]`)!);
      const total = Array.from(c.querySelectorAll('[data-row="lens"]')).reduce(
        (a, r) => a + Number(/^(\d+)/.exec(r.textContent!)![1]),
        0,
      );
      expect(total, o).toBe(43);
    }
  });

  it.each([["1", true], ["yes", true], ["maybe", false], ["", false]])(
    "?hide_self=%s parses as %s",
    async (v, on) => {
      const c = await drawn(mapLensDiverse(), `?hide_self=${v}`);
      unclusteredRoute(c);
      expect(markers(c)).toBe(on ? 43 : 47);
      expect(hiddenLine(c) !== null || c.textContent!.includes("self networks hidden")).toBe(on);
    },
  );

  it("toggle pushes, closes the popup, never moves the view, and unchecking restores", async () => {
    const c = await drawn(mapLensDiverse());
    unclusteredRoute(c);
    const box = () => c.querySelector('[data-testid="map-hide-self-input"]') as HTMLInputElement;
    openStack(c, 0);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    // The popup's auto-pan is not the toggle's doing, so the geometry baseline is taken
    // after it, from the last marker that is actually drawn (off-screen ones read "M0 0").
    const drawnPaths = Array.from(c.querySelectorAll("path.ap-marker")).filter(
      (p) => p.getAttribute("d") !== "M0 0",
    );
    const idx = drawnPaths[drawnPaths.length - 1]!.getAttribute("data-stack-index");
    const d = () => c.querySelector(`path.ap-marker[data-stack-index="${idx}"]`)!.getAttribute("d");
    const before = d();
    // The probe's d cannot see a pan (layer points survive panBy), so the view itself is
    // asserted through the map pane position, also taken after the popup's auto-pan.
    const t0 = mapPanePos(c);
    expect(t0).not.toBe("||");
    fireEvent.click(box());
    expect(search()).toBe("?hide_self=true&k=ref-drive-2025-09-16");
    expect(navtype()).toBe("PUSH");
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(0);
    expect(markers(c)).toBe(43);
    expect(mapPanePos(c)).toBe(t0);
    expect(d()).toBe(before);
    fireEvent.click(box());
    expect(search()).toBe("?k=ref-drive-2025-09-16");
    expect(markers(c)).toBe(47);
    expect(mapPanePos(c)).toBe(t0);
    expect(d()).toBe(before);
  });

  it("keeps the lens key when toggling", async () => {
    const c = await drawn(mapLensDiverse(), "?lens=band");
    fireEvent.click(c.querySelector('[data-testid="map-hide-self-input"]')!);
    expect(search()).toBe("?lens=band&hide_self=true&k=ref-drive-2025-09-16");
  });

  it("R-09-17: an all-self trackless session never becomes the empty state", async () => {
    const aps = [mapApOf({ is_self: true }, mapPosition(1)), mapApOf({ is_self: true, bssid: ["00", "00", "0C", "00", "00", "09"].join(":") }, mapPosition(2))];
    const payload = () =>
      sessionMapOf({ aps, track: mapTrackOf(null), unlocated_sightings: 0, unpositioned_aps: 0, ambiguous_aps: 0 });
    const c = await drawn(payload(), "?hide_self=true");
    unclusteredRoute(c);
    expect(c.querySelector(".leaflet-container")).toBeTruthy();
    expect(summary(c)).toBe("0 networks on the map at 0 positions");
    expect(markers(c)).toBe(0);
    fireEvent.click(c.querySelector('[data-testid="map-hide-self-input"]')!);
    unclusteredRoute(c);
    expect(markers(c)).toBe(2);
  });

  it("the route builds the ranking from the full model and the drawn model through withoutSelf", () => {
    expect(routeSource.split("vendorRanking(full.aps)").length - 1).toBe(1);
    expect(routeSource.split("withoutSelf(").length - 1).toBe(1);
  });
});

describe("clusters on the route (D-239, D-246, D-251)", () => {
  const markSum = (c: HTMLElement) =>
    Array.from(c.querySelectorAll(".leaflet-marker-pane .ap-cluster")).reduce(
      (a, mk) =>
        a + Number((mk.querySelector(".ap-cluster__count")!.textContent ?? "0").replace(/,/g, "")),
      0,
    ) + Array.from(c.querySelectorAll("path.ap-marker")).filter((n) => n.isConnected).length;
  const group2 = (c: HTMLElement) =>
    ["unpositioned", "unplaced-sightings", "ambiguous"].map(
      (r) => c.querySelector(`[data-row="${r}"]`)!.textContent,
    );

  it("lens clicks keep every mark and the legend follows; hide-self rebuilds without a refit", async () => {
    const c = await drawn(mapLensDiverse());
    expect(c.querySelectorAll(".leaflet-marker-pane .ap-cluster").length).toBeGreaterThan(0);
    expect(markSum(c)).toBe(47);
    const marks = Array.from(c.querySelectorAll(".leaflet-marker-pane .ap-cluster"));
    marks.forEach((n, i) => ((n as unknown as { __m: number }).__m = i));
    for (const o of ["band", "vendor", "signal", "security"]) {
      fireEvent.click(c.querySelector(`button[data-lens-option="${o}"]`)!);
      const now = Array.from(c.querySelectorAll(".leaflet-marker-pane .ap-cluster"));
      expect(now.length, o).toBe(marks.length);
      for (const n of now) expect((n as unknown as { __m?: number }).__m, o).toBeDefined();
      expect(c.querySelector('[data-line="cluster-rule"]')!.textContent, o).toBe(
        clusterNote(o as "security" | "band" | "vendor" | "signal"),
      );
    }
    act(() => {
      fireEvent.click(c.querySelector(".leaflet-control-zoom-in")!);
    });
    const radius = () => c.querySelector("path.ap-radius")!.getAttribute("d");
    const d = radius();
    // radius() reads a layer-point d, which a pan never changes; the pane position is the view.
    const t0 = mapPanePos(c);
    expect(t0).not.toBe("||");
    const g2 = group2(c);
    const box = () => c.querySelector('[data-testid="map-hide-self-input"]') as HTMLInputElement;
    fireEvent.click(box());
    expect(markSum(c)).toBe(43);
    expect(mapPanePos(c)).toBe(t0);
    expect(radius()).toBe(d);
    expect(group2(c)).toEqual(g2);
    fireEvent.click(box());
    expect(markSum(c)).toBe(47);
    expect(mapPanePos(c)).toBe(t0);
    expect(radius()).toBe(d);
  });
});


describe("RouteMap outlier lines toggle (XCK-04, D-646)", () => {
  const outlierMap = (): SessionMap => ({
    ...kismetMapPayload(),
    position_check_state: { state: "value", reason: null },
    position_outlier_count: 2,
    position_outliers: [
      { from: [OUT_LON, OUT_LAT], to: [OUT_LON - 0.01, OUT_LAT + 0.01], residual_m: 20 },
      { from: [OUT_LON - 0.1, OUT_LAT + 0.02], to: [OUT_LON - 0.11, OUT_LAT + 0.03], residual_m: 30 },
    ],
    outlier_m: 10,
  });
  const lines = (c: HTMLElement) => c.querySelectorAll("path.map-outlier").length;
  const toggle = (c: HTMLElement) =>
    c.querySelector<HTMLInputElement>(".map-legend__outlier-row input[type=checkbox]")!;

  it("is off on mount, on after the toggle, and never writes the URL", async () => {
    const c = await drawn(outlierMap());
    expect(toggle(c).checked).toBe(false);
    expect(lines(c)).toBe(0);
    const before = c.ownerDocument.querySelector('[data-testid="url-search"]')!.textContent;
    fireEvent.click(toggle(c));
    expect(toggle(c).checked).toBe(true);
    expect(lines(c)).toBe(2);
    const after = c.ownerDocument.querySelector('[data-testid="url-search"]')!.textContent;
    expect(after).toBe(before);
    expect(after ?? "").not.toMatch(/outlier/i);
  });

  it("keeps the toggle state through a legend collapse and expand", async () => {
    const c = await drawn(outlierMap());
    fireEvent.click(toggle(c));
    const button = c.querySelector<HTMLButtonElement>(".map-legend__toggle")!;
    fireEvent.click(button);
    fireEvent.click(c.querySelector<HTMLButtonElement>(".map-legend__toggle")!);
    expect(toggle(c).checked).toBe(true);
    expect(lines(c)).toBe(2);
  });

  it("resets to off when the session changes", async () => {
    serve({ session: sessionOk, map: ok(outlierMap()) });
    function Hop() {
      const navigate = useNavigate();
      return (
        <button type="button" data-testid="hop" onClick={() => navigate("/sessions/8/map")}>
          hop
        </button>
      );
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/map"]}>
          <Routes>
            <Route path="/sessions/:id/map" element={<RouteMap />} />
            <Route path="*" element={null} />
          </Routes>
          <Hop />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(container.querySelector(".leaflet-container")).toBeTruthy());
    fireEvent.click(toggle(container));
    expect(lines(container)).toBe(2);
    fireEvent.click(container.ownerDocument.querySelector('[data-testid="hop"]')!);
    await waitFor(() => expect(toggle(container)).toBeTruthy());
    await waitFor(() => expect(toggle(container).checked).toBe(false));
    expect(lines(container)).toBe(0);
  });

  function HopTo({ to }: { to: number }) {
    const navigate = useNavigate();
    return (
      <button type="button" data-testid={`hop-${to}`} onClick={() => navigate(`/sessions/${to}/map`)}>
        hop
      </button>
    );
  }
  const mountAt = (start: number) => {
    serve({ session: sessionOk, map: ok(outlierMap()) });
    canvasRenders.calls.length = 0;
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={[`/app/sessions/${start}/map`]}>
          <Routes>
            <Route path="/sessions/:id/map" element={<RouteMap />} />
            <Route path="*" element={null} />
          </Routes>
          <HopTo to={7} />
          <HopTo to={8} />
        </MemoryRouter>
      </QueryClientProvider>,
    ).container;
  };
  const hop = (c: HTMLElement, to: number) =>
    fireEvent.click(c.ownerDocument.querySelector(`[data-testid="hop-${to}"]`)!);
  const mapUp = (c: HTMLElement) =>
    waitFor(() => expect(c.querySelector(".leaflet-container")).toBeTruthy());

  it("never renders the new session with the old session's outlier lines (IN-04)", async () => {
    const c = mountAt(8);
    await mapUp(c);
    hop(c, 7);
    await waitFor(() => expect(canvasRenders.calls.some((r) => r.sessionId === 7)).toBe(true));
    await mapUp(c);
    fireEvent.click(toggle(c));
    expect(lines(c)).toBe(2);
    expect(canvasRenders.calls.some((r) => r.sessionId === 7 && r.outlierLines)).toBe(true);
    const from = canvasRenders.calls.length;
    hop(c, 8);
    expect(lines(c)).toBe(0);
    await waitFor(() => expect(toggle(c).checked).toBe(false));
    const after = canvasRenders.calls.slice(from);
    expect(after.some((r) => r.sessionId === 8)).toBe(true);
    expect(after.filter((r) => r.sessionId === 8 && r.outlierLines)).toEqual([]);
  });

  it("is off again after a return to the earlier session (A->B->A, D-646)", async () => {
    const c = mountAt(7);
    await mapUp(c);
    fireEvent.click(toggle(c));
    expect(lines(c)).toBeGreaterThan(0);
    expect(toggle(c).checked).toBe(true);
    hop(c, 8);
    await waitFor(() => expect(toggle(c).checked).toBe(false));
    await mapUp(c);
    const from = canvasRenders.calls.length;
    hop(c, 7);
    await waitFor(() => expect(canvasRenders.calls.slice(from).some((r) => r.sessionId === 7)).toBe(true));
    await mapUp(c);
    expect(toggle(c).checked).toBe(false);
    expect(lines(c)).toBe(0);
    expect(canvasRenders.calls.slice(from).filter((r) => r.sessionId === 7 && r.outlierLines)).toEqual([]);
  });
});
