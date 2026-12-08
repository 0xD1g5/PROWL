/**
 * `CompareMap` -- the comparison map route (CMP-05, CMP-06).
 *
 * The query layer is NOT mocked: `fetch` is stubbed and a real `QueryClient` drives the real
 * `useCompareMap`, so "does not refetch" and "carries hide_self" are claims about requests.
 * Leaflet runs for real under jsdom with a stubbed container size and no tile key.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Map as LeafletMap } from "leaflet";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CompareMap as CompareMapPayload, SessionCard } from "../api/types.ts";
import { recordingStorage } from "../test/recordingStorage.ts";
import { cardHappy, compareDeletedRefusalBody, compareKeys, compareMapSample } from "../test/fixtures.ts";
import { stubContainerSize } from "../test/leafletSize.ts";
import { CompareMap } from "./CompareMap.tsx";
import { noticeNotConfigured, stackPopupNote } from "../format/map.ts";

const [A, B, C] = compareKeys;
const KEYS_URL = `k=${A}&k=${B}&k=${C}`;

type Reply = { status: number; body: unknown };
type Responder = (params: URLSearchParams) => Reply | Promise<Reply>;

function respondWith({ status, body }: Reply) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

const CARDS: SessionCard[] = [A, B, C].map((key, i) => ({
  ...cardHappy,
  session_id: i + 1,
  session_key: key,
  local_start: "2025-09-25T17:42:00",
}));

const MAP_PATH = /^\/compare\/map/;

function stubFetch(responder: Responder) {
  const fetchMock = vi.fn(async (path: string) => {
    if (MAP_PATH.test(path)) {
      return respondWith(await responder(new URLSearchParams(path.split("?")[1] ?? "")));
    }
    if (/^\/sessions$/.test(path)) return respondWith({ status: 200, body: CARDS });
    return respondWith({ status: 404, body: { error: "unexpected", tier: 2 } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function mapRequests(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams[] {
  return fetchMock.mock.calls
    .map((call) => call[0] as string)
    .filter((path) => MAP_PATH.test(path))
    .map((path) => new URLSearchParams(path.split("?")[1] ?? ""));
}

function Probe() {
  const location = useLocation();
  return <span data-testid="url-search">{location.search}</span>;
}

function mount(url = `/app/compare/map?${KEYS_URL}`) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[url]}>
        <Routes>
          <Route path="/compare/map" element={<CompareMap />} />
        </Routes>
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const ok = (body: CompareMapPayload): Reply => ({ status: 200, body });
const urlSearch = () => screen.getByTestId("url-search").textContent ?? "";

async function mountLoaded(payload: CompareMapPayload = compareMapSample(), url?: string) {
  const fetchMock = stubFetch(() => ok(payload));
  const view = mount(url);
  await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBeTruthy());
  return { ...view, fetchMock };
}

let restoreSize: () => void;
beforeEach(() => {
  restoreSize = stubContainerSize(1024, 700);
  vi.stubEnv("VITE_CARTO_API_KEY", "");
});
afterEach(() => {
  cleanup();
  restoreSize();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const glyphs = (container: HTMLElement): string[] =>
  [...container.querySelectorAll(".leaflet-compare-status-pane .status-badge__glyph")].map(
    (e) => (e.getAttribute("class") ?? "").match(/status-badge__glyph--(\w+)/)?.[1] ?? "",
  );
const badgeCount = (container: HTMLElement) => glyphs(container).length;

function noTrackPayload(): CompareMapPayload {
  const p = compareMapSample();
  p.features = p.features.map((f) =>
    f.properties.kind === "track" ? { ...f, geometry: null } : f,
  ) as CompareMapPayload["features"];
  return p;
}

/* ============================================================== url and state */

describe("CompareMap url, request and header", () => {
  it("issues one GET with the scope of the three keys and no other parameter", async () => {
    const { fetchMock } = await mountLoaded();
    const requests = mapRequests(fetchMock);
    expect(requests).toHaveLength(1);
    const p = requests[0]!;
    expect(JSON.parse(p.get("scope")!)).toEqual({ kind: "sessions", sessions: [A, B, C] });
    for (const absent of ["randomized", "hide_self", "hidden", "lens", "k"]) {
      expect(p.has(absent), absent).toBe(false);
    }
  });

  it("the lens switcher writes lens=band to the URL without a new request", async () => {
    const { fetchMock } = await mountLoaded();
    fireEvent.click(screen.getByRole("button", { name: /band/i }));
    expect(urlSearch()).toContain("lens=band");
    expect(screen.getByTestId("compare-map").getAttribute("data-lens")).toBe("band");
    expect(mapRequests(fetchMock)).toHaveLength(1);
  });

  it("randomized Include and Hide my own APs are written to the URL and sent to the server", async () => {
    const { fetchMock } = await mountLoaded();
    fireEvent.click(screen.getByRole("button", { name: /^include$/i }));
    expect(urlSearch()).toContain("randomized=include");
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(2));
    expect(mapRequests(fetchMock)[1]!.get("randomized")).toBe("include");

    fireEvent.click(screen.getByTestId("compare-map-hide-self-input"));
    expect(urlSearch()).toContain("hide_self=true");
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(3));
    expect(mapRequests(fetchMock)[2]!.get("hide_self")).toBe("true");
  });

  it("WR-02: a randomized or hide-self change keeps the map, its fit and the operator's focus", async () => {
    const fit = vi.spyOn(LeafletMap.prototype, "fitBounds");
    const { fetchMock } = await mountLoaded();
    const canvas = screen.getByTestId("route-map-canvas");
    const fitsBefore = fit.mock.calls.length;
    expect(fitsBefore).toBeGreaterThan(0);

    const include = screen.getByRole("button", { name: /^include$/i });
    include.focus();
    fireEvent.click(include);
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(2));
    // The previous comparison stays drawn while the new one loads: no "Loading map".
    expect(screen.queryByText("Loading map")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBe(canvas));
    expect(document.activeElement).toBe(include);

    const hideSelf = screen.getByTestId("compare-map-hide-self-input");
    hideSelf.focus();
    fireEvent.click(hideSelf);
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(3));
    expect(screen.queryByText("Loading map")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBe(canvas));
    expect(document.activeElement).toBe(hideSelf);
    expect(fit.mock.calls.length).toBe(fitsBefore);
  });

  it("WR-02: a different key set does not borrow the previous comparison while it loads", async () => {
    let release: (r: Reply) => void = () => undefined;
    let calls = 0;
    stubFetch(() => {
      calls += 1;
      if (calls === 1) return ok(compareMapSample());
      return new Promise<Reply>((resolve) => {
        release = resolve;
      });
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    function Jump() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => navigate(`/compare/map?k=${A}&k=${B}`)}>
          jump
        </button>
      );
    }
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={[`/app/compare/map?${KEYS_URL}`]}>
          <Routes>
            <Route path="/compare/map" element={<CompareMap />} />
          </Routes>
          <Jump />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "jump" }));
    expect(await screen.findByText("Loading map")).toBeTruthy();
    release(ok(compareMapSample()));
  });

  it("the header's view switch points at the table carrying only k, randomized and hide_self", async () => {
    await mountLoaded(compareMapSample(), `/app/compare/map?${KEYS_URL}&randomized=include&hide_self=true&lens=band&hidden=none`);
    const link = screen.getByRole("link", { name: "Comparison table" });
    const href = link.getAttribute("href")!;
    const [path, query] = href.split("?");
    expect(path).toBe("/app/compare");
    const q = new URLSearchParams(query);
    expect(q.getAll("k")).toEqual([A, B, C]);
    expect(q.get("randomized")).toBe("include");
    expect(q.get("hide_self")).toBe("true");
    expect(q.has("lens")).toBe(false);
    expect(q.has("hidden")).toBe(false);
  });

  it("sets document.title from the drive count", async () => {
    await mountLoaded();
    expect(document.title).toBe("Compare 3 drives · Map");
  });
});

/* ================================================================== refusals */

describe("CompareMap refusal and error states", () => {
  it("a deleted-drive 422 renders CompareRefusal", async () => {
    stubFetch(() => ({ status: 422, body: compareDeletedRefusalBody("Gone drive") }));
    mount();
    expect(await screen.findByTestId("compare-deleted")).toBeTruthy();
  });

  it("a bare /compare/map reaches the server and its 422 renders the cannot-show arm", async () => {
    const fetchMock = stubFetch(() => ({
      status: 422,
      body: { error: "Pick at least two drives.", tier: 0, operand: "scope.sessions" },
    }));
    mount("/app/compare/map");
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(1));
    expect(await screen.findByText(/can't be shown/i)).toBeTruthy();
    expect(screen.queryByText("Loading map")).toBeNull();
  });

  it("a transport error renders ErrorPanel with Try again", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) => {
        if (MAP_PATH.test(path)) throw new TypeError("network down");
        return respondWith({ status: 200, body: CARDS });
      }),
    );
    mount();
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });

  it("shows the Loading map treatment while the request is pending", async () => {
    stubFetch(() => new Promise<Reply>(() => undefined));
    mount();
    expect(await screen.findByText("Loading map")).toBeTruthy();
  });
});

/* =================================================================== notices */

describe("CompareMap notices", () => {
  it("every track null shows the no-tracks notice and still draws markers", async () => {
    const { container } = await mountLoaded(noTrackPayload());
    expect(container.querySelector('[data-notice="no-tracks"]')).toBeTruthy();
    expect(container.querySelectorAll("path.map-track").length).toBe(0);
    expect(container.querySelectorAll("path.ap-dot, path.ap-ring, path[data-stack-index]").length).toBeGreaterThan(0);
  });

  it("nothing drawable shows the empty state with the legend open", async () => {
    const p = compareMapSample();
    p.features = [];
    stubFetch(() => ok(p));
    mount();
    expect(await screen.findByText("Nothing in this comparison could be placed on the map")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Legend" })).toBeTruthy();
    expect(document.querySelector('[data-expanded="true"]')).toBeTruthy();
  });

  it("all statuses hidden shows the tracks and the all-hidden announcement", async () => {
    const hidden = "gone,new,changed,persisting,first_observed,not_re_surveyed";
    const { container } = await mountLoaded(compareMapSample(), `/app/compare/map?${KEYS_URL}&hidden=${hidden}`);
    expect(container.querySelector('[data-notice="all-hidden"]')?.textContent).toBe(
      "All statuses are hidden. Tick one in the legend to show markers.",
    );
    expect(container.querySelectorAll("path.map-track").length).toBe(2);
    expect(badgeCount(container)).toBe(0);
  });

  it("the not-configured tile notice is inherited when no key is set", async () => {
    const { container } = await mountLoaded();
    expect(container.querySelector('[data-notice="not-configured"]')).toBeTruthy();
  });
});

/* ============================================ canvas, legend and popup wiring */

describe("collector family (NAT-01, D-570; operator decision 2026-10-17)", () => {
  function withKinds(...kinds: ("airodump" | "kismet" | null)[]): CompareMapPayload {
    const p = compareMapSample();
    p.sessions = p.sessions.map((sess, i) => ({ ...sess, collector_kind: kinds[i] ?? null }));
    return p;
  }
  async function stackNote(container: HTMLElement): Promise<string> {
    // Zoom in until the clusters open so stack 0 (drives A and B at one point) is a marker.
    const zoomIn = container.querySelector(".leaflet-control-zoom-in")!;
    for (let i = 0; i < 20; i += 1) {
      if (container.querySelector('[data-stack-index="0"]') !== null) break;
      act(() => {
        fireEvent.click(zoomIn);
      });
    }
    const marker = container.querySelector<SVGElement>('[data-stack-index="0"]')!;
    fireEvent.click(marker);
    const popup = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(".leaflet-popup");
      if (el === null) throw new Error("no popup yet");
      return el;
    });
    expect(popup.querySelectorAll("li.map-popup__entry").length).toBe(2);
    return popup.querySelector(".map-popup__note")!.textContent!;
  }
  const notice = (c: HTMLElement) => c.querySelector('[data-notice="not-configured"]')!.textContent;

  it("every drive airodump: today's notice, today's stack note, no native row", async () => {
    const { container } = await mountLoaded(withKinds("airodump", "airodump", "airodump"));
    expect(notice(container)).toBe(noticeNotConfigured("airodump"));
    expect(container.querySelector('[data-row="native"]')).toBeNull();
    expect(await stackNote(container)).toBe(stackPopupNote("airodump"));
  });

  it("every drive Kismet: the Kismet notice and the Kismet stack note", async () => {
    const { container } = await mountLoaded(withKinds("kismet", "kismet", "kismet"));
    expect(notice(container)).toBe(noticeNotConfigured("kismet"));
    expect(container.querySelector('[data-row="native"]')).not.toBeNull();
    expect(await stackNote(container)).toBe(stackPopupNote("kismet"));
  });

  it("mixed drives: the mixed notice; a stack holding both families takes the mixed note", async () => {
    // Stack 0 holds one AP from drive A and one from drive B.
    const { container } = await mountLoaded(withKinds("airodump", "kismet", "airodump"));
    expect(notice(container)).toBe(noticeNotConfigured("mixed"));
    expect(container.querySelector('[data-row="native"]')).not.toBeNull();
    expect(await stackNote(container)).toBe(
      "All were placed at this same position from the GPS track or Kismet's own GPS fixes.",
    );
  });

  it("mixed drives: a stack whose members share one family takes that family's note", async () => {
    // Stack 0's drives (A and B) are both Kismet; drive C is airodump.
    const { container } = await mountLoaded(withKinds("kismet", "kismet", "airodump"));
    expect(notice(container)).toBe(noticeNotConfigured("mixed"));
    expect(await stackNote(container)).toBe(stackPopupNote("kismet"));
  });

  it("an unknown drive among airodump drives reads as airodump: no Kismet notice, no native row (FE-WR-01)", async () => {
    const { container } = await mountLoaded(withKinds("airodump", null, "airodump"));
    expect(notice(container)).toBe(noticeNotConfigured("airodump"));
    expect(container.querySelector('[data-row="native"]')).toBeNull();
    expect(await stackNote(container)).toBe(stackPopupNote("airodump"));
  });

  it("an unknown drive among Kismet drives makes the comparison mixed (FE-WR-01)", async () => {
    const { container } = await mountLoaded(withKinds("kismet", null, "kismet"));
    expect(notice(container)).toBe(noticeNotConfigured("mixed"));
    expect(container.querySelector('[data-row="native"]')).not.toBeNull();
  });

  it("every drive unknown reads as airodump (FE-WR-01)", async () => {
    const { container } = await mountLoaded(withKinds(null, null, null));
    expect(notice(container)).toBe(noticeNotConfigured("airodump"));
    expect(container.querySelector('[data-row="native"]')).toBeNull();
  });
});


describe("CompareMap badges, hidden statuses and track focus", () => {
  it("badge: default hidden draws the gone/new stack badge and hides not re-surveyed with its count", async () => {
    const { container } = await mountLoaded();
    // Stacks with a badged top status: A (gone+new), B (gone+new+changed), first_observed, interp gone.
    expect(badgeCount(container)).toBeGreaterThanOrEqual(1);
    const legend = screen.getByRole("region", { name: "Legend" });
    expect(within(legend).getAllByText(/hidden/i).length).toBeGreaterThan(0);
    // Persisting-only earns no badge and not-re-surveyed is not drawn: no such glyph exists.
    expect(glyphs(container)).not.toContain("persisting");
    expect(glyphs(container)).not.toContain("not_re_surveyed");
    expect(glyphs(container)).toContain("gone");
  });

  it("unchecking gone writes hidden=gone,not_re_surveyed, without a refetch or a refit", async () => {
    const fit = vi.spyOn(LeafletMap.prototype, "fitBounds");
    const { fetchMock, container } = await mountLoaded();
    const fitsBefore = fit.mock.calls.length;
    expect(fitsBefore).toBeGreaterThan(0);
    expect(glyphs(container)).toContain("gone");
    fireEvent.click(screen.getByRole("checkbox", { name: /gone/i }));
    expect(urlSearch()).toContain("hidden=gone%2Cnot_re_surveyed");
    expect(mapRequests(fetchMock)).toHaveLength(1);
    // The mixed stack's top badge falls to "new" once gone is hidden.
    await waitFor(() => expect(glyphs(container)).toContain("new"));
    expect(glyphs(container)).not.toContain("gone");
    expect(fit.mock.calls.length).toBe(fitsBefore);
  });

  it("checking not re-surveyed when it is the only hidden status writes hidden=none", async () => {
    await mountLoaded();
    fireEvent.click(screen.getByRole("checkbox", { name: /not re-surveyed/i }));
    expect(urlSearch()).toContain("hidden=none");
  });

  it("the track overlay has one path per non-null track and the legend marks drive 3 as untracked", async () => {
    const { container } = await mountLoaded();
    expect(container.querySelectorAll("path.map-track--d0").length).toBe(1);
    expect(container.querySelectorAll("path.map-track--d1").length).toBe(1);
    expect(container.querySelectorAll("path.map-track--d2").length).toBe(0);
    expect(screen.getByText("no GPS track")).toBeTruthy();
  });

  it("legend drive 2 focuses its track, announces it, and a second press releases it", async () => {
    await mountLoaded();
    const root = screen.getByTestId("compare-map");
    const announce = screen.getByTestId("compare-map-announce");
    expect(announce.getAttribute("role")).toBe("status");
    const button = screen.getAllByRole("button", { name: /ref-drive return/ })[0]!;
    fireEvent.click(button);
    expect(root.getAttribute("data-track-focus")).toBe("1");
    expect(announce.textContent).toBe("Highlighting ref-drive return's track.");
    fireEvent.click(button);
    expect(root.hasAttribute("data-track-focus")).toBe(false);
    expect(announce.textContent).toBe("Showing all tracks.");
  });

  it("clicking a marker opens a popup with the compare block and a table link, not the network-table link", async () => {
    const { container } = await mountLoaded();
    const marker = container.querySelector<SVGElement>("[data-stack-index]")!;
    fireEvent.click(marker);
    const popup = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(".leaflet-popup");
      if (el === null) throw new Error("no popup yet");
      return el;
    });
    expect(within(popup).getByText(/Position from:/)).toBeTruthy();
    const link = within(popup).getByRole("link", { name: /Show in comparison table/ });
    const q = new URLSearchParams(link.getAttribute("href")!.split("?")[1]);
    expect(q.get("bssid")).not.toBeNull();
    expect(q.getAll("k")).toEqual([A, B, C]);
    expect(within(popup).queryByRole("link", { name: /View in network table/ })).toBeNull();
  });

  async function openFirstPopup(container: HTMLElement): Promise<HTMLElement> {
    const marker = container.querySelector<SVGElement>("[data-stack-index]")!;
    fireEvent.click(marker);
    return waitFor(() => {
      const el = document.querySelector<HTMLElement>(".leaflet-popup");
      if (el === null) throw new Error("no popup yet");
      return el;
    });
  }

  it("CR-01: toggling a legend status while a popup is open never throws and keeps the page", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { container } = await mountLoaded();
    await openFirstPopup(container);
    expect(() => fireEvent.click(screen.getByRole("checkbox", { name: /gone/i }))).not.toThrow();
    expect(urlSearch()).toContain("hidden=gone%2Cnot_re_surveyed");
    // The route is still mounted and redrawn from the new model.
    expect(screen.getByTestId("compare-map")).toBeTruthy();
    await waitFor(() => expect(glyphs(container)).toContain("new"));
    expect(
      errors.mock.calls.some((c) => String(c[0]).includes("compareOf") || String(c[1] ?? "").includes("compareOf")),
    ).toBe(false);
    // A second toggle with the canvas still alive is fine too.
    fireEvent.click(screen.getByRole("checkbox", { name: /gone/i }));
    expect(screen.getByTestId("compare-map")).toBeTruthy();
  });

  it("WR-01: with a non-default hidden, a legend collapse and a track focus neither rebuild the layers nor close the popup", async () => {
    const { container } = await mountLoaded(compareMapSample(), `/app/compare/map?${KEYS_URL}&hidden=gone`);
    const before = container.querySelectorAll("[data-stack-index]");
    expect(before.length).toBeGreaterThan(0);
    const first = before[0]!;
    await openFirstPopup(container);
    fireEvent.click(screen.getAllByRole("button", { name: /ref-drive return/ })[0]!);
    fireEvent.click(screen.getByRole("button", { name: /^Legend/ }));
    const after = container.querySelectorAll("[data-stack-index]");
    expect(after.length).toBe(before.length);
    // The same node: the layers effect did not tear down and re-add every marker.
    expect(after[0]).toBe(first);
    expect(first.isConnected).toBe(true);
    expect(document.querySelector(".leaflet-popup")).not.toBeNull();
  });

  it("the Signal lens gives markers with a best_power a signal key other than none", async () => {
    const { container } = await mountLoaded(compareMapSample(), `/app/compare/map?${KEYS_URL}&lens=signal`);
    const values = [...container.querySelectorAll("[data-lens-signal]")].map((e) =>
      e.getAttribute("data-lens-signal"),
    );
    expect(values.length).toBeGreaterThan(0);
    expect(values.some((v) => v !== "none")).toBe(true);
  });
});

/* ====================================================================== radius */

describe("CompareMap radius (CMP-10, D-491, D-492, D-508)", () => {
  const at = (r: number): CompareMapPayload => ({
    ...compareMapSample(),
    coverage_radius_m: r,
    radius_is_default: r === 150,
  });

  it("recomputes in place: previous markers dimmed, legend busy, no refit, then the swap announces", async () => {
    const fit = vi.spyOn(LeafletMap.prototype, "fitBounds");
    let release: (r: Reply) => void = () => undefined;
    const fetchMock = stubFetch((params) =>
      params.has("radius_m")
        ? new Promise<Reply>((resolve) => {
            release = resolve;
          })
        : ok(at(150)),
    );
    mount();
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBeTruthy());
    const canvas = screen.getByTestId("route-map-canvas");
    const fitsBefore = fit.mock.calls.length;

    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() => expect(mapRequests(fetchMock).at(-1)!.get("radius_m")).toBe("200"));
    expect(urlSearch()).toContain("radius_m=200");
    const root = screen.getByTestId("compare-map");
    expect(root.hasAttribute("data-recomputing")).toBe(true);
    expect(document.querySelector("[data-section=status]")!.getAttribute("aria-busy")).toBe("true");
    expect(screen.getByTestId("compare-map-announce").textContent).toBe("Recomputing at 200 m…");
    expect(screen.queryByText("Loading map")).toBeNull();
    expect(screen.getByTestId("route-map-canvas")).toBe(canvas);

    release(ok(at(200)));
    await waitFor(() => expect(root.hasAttribute("data-recomputing")).toBe(false));
    expect(document.querySelector("[data-section=status]")!.hasAttribute("aria-busy")).toBe(false);
    expect(screen.getByTestId("compare-map-announce").textContent).toBe("Counts updated at 200 m.");
    expect(fit.mock.calls.length).toBe(fitsBefore);
  });

  it("the popup link and the header link carry radius_m=200", async () => {
    const { container } = await mountLoaded(at(200), `/app/compare/map?${KEYS_URL}&radius_m=200`);
    const header = document.querySelector<HTMLAnchorElement>(".compare-header__top a");
    expect(header?.getAttribute("href")).toContain("radius_m=200");
    fireEvent.click(container.querySelector<SVGElement>("[data-stack-index]")!);
    const popup = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(".leaflet-popup");
      if (el === null) throw new Error("no popup yet");
      return el;
    });
    const link = within(popup).getByRole("link", { name: /Show in comparison table/ });
    expect(link.getAttribute("href")).toContain("radius_m=200");
  });

  it("a refused radius carries radiusM into the refusal: Use the default radius drops it", async () => {
    stubFetch(() => ({
      status: 422,
      body: { error: "Coverage radius must be between 50 and 300 m.", tier: 0, operand: "radius_m" },
    }));
    mount(`/app/compare/map?${KEYS_URL}&radius_m=301`);
    expect(await screen.findByText(/Coverage radius must be between 50 and 300 m\./)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Use the default radius" });
    expect(link.getAttribute("href")).not.toContain("radius_m");
  });

  it("D-492: a stop change writes nothing to browser storage", async () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    const fetchMock = stubFetch((params) =>
      ok(at(params.has("radius_m") ? Number(params.get("radius_m")) : 150)),
    );
    mount();
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBeTruthy());
    writes.length = 0;
    fireEvent.click(screen.getByRole("radio", { name: "200 m" }));
    await waitFor(() => expect(mapRequests(fetchMock)).toHaveLength(2));
    expect(urlSearch()).toContain("radius_m=200");
    expect(writes).toEqual([]);
  });
});

describe("CompareMap has no export (D-496)", () => {
  it("renders no Export CSV control", async () => {
    await mountLoaded();
    expect(screen.queryByRole("button", { name: /Export/ })).toBeNull();
  });
});
