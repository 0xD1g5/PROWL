/**
 * Phase 14 (ESS-03, inventory row 10): session names, collector strings and the URL
 * echo reach the DOM only as isolated, escaped capture text (D-368 to D-370).
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CollectorBadge } from "../components/CollectorBadge.tsx";
import { SessionCard } from "../components/SessionCard.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { buildNetworksQuery, filterClause, parseTableState } from "../format/tableState.ts";
import { NetworkTable } from "../routes/NetworkTable.tsx";
import { PlaceholderDetail } from "../routes/PlaceholderDetail.tsx";
import { RouteMap } from "../routes/RouteMap.tsx";
import { expectCaptureRendered, hasLiveCaptureChar } from "./captureAssertions.ts";
import { stubContainerSize } from "./leafletSize.ts";
import {
  cardHappy,
  cardKismet,
  hostileCaptureName,
  hostileEsc,
  hostileRlo,
  mapSample,
  pageOf,
  placeholderDetail,
  rowNamed,
  trackStatesOne,
} from "./fixtures.ts";

const hostileCard = { ...cardHappy, session_id: 7, name: hostileCaptureName };

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

function withProviders(path: string, route: string, element: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[path]}>
        <Routes>
          <Route path={route} element={element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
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

describe("session card and collector", () => {
  it("hostile session name renders isolated and escaped on the card", () => {
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard card={hostileCard} />
      </MemoryRouter>,
    );
    const h3 = container.querySelector("h3.session-card__name") as HTMLElement;
    expectCaptureRendered(h3, hostileCaptureName);
    expect(h3.getAttribute("title")).toBe(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(h3.getAttribute("title") ?? "")).toBe(false);
  });

  it("hostile collector version renders through CaptureText; the classification is unchanged", () => {
    const { container } = render(<CollectorBadge collector={hostileEsc} />);
    expectCaptureRendered(container.firstElementChild as Element, hostileEsc);
    cleanup();
    const legacy = render(<CollectorBadge collector="legacy airodump" />);
    expect(legacy.container.textContent).toBe("legacy airodump");
  });

  it("hostile Kismet remainder label and reason render isolated and escaped", () => {
    const hostile = {
      ...cardKismet,
      kismet: {
        ...cardKismet.kismet!,
        remainder: [{ kismet_type: "x", label: hostileRlo, devices: 2, reason: hostileRlo }],
        remainder_total: 2,
      },
    };
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard card={hostile} />
      </MemoryRouter>,
    );
    const line = container.querySelector(".session-card__remainder") as HTMLElement;
    expect(line.querySelector("bdi")?.textContent).toBe(escapeCapture(hostileRlo));
    expect(hasLiveCaptureChar(line.textContent ?? "")).toBe(false);
    expect(line.getAttribute("title")).toContain(escapeCapture(hostileRlo));
    expect(hasLiveCaptureChar(line.getAttribute("title") ?? "")).toBe(false);
  });

  it("benign names render with no escape token", () => {
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard card={{ ...cardHappy, name: "Coffee Shop" }} />
      </MemoryRouter>,
    );
    expect(container.querySelector(".capture-text__esc")).toBeNull();
    expect(container.querySelector("h3")?.textContent).toBe("Coffee Shop");
  });
});

describe("session routes", () => {
  it("hostile session name renders isolated on the route map heading", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        Promise.resolve(
          json(
            url.endsWith("/map")
              ? mapSample()
              : { card: hostileCard, track_states: null },
          ),
        ),
      ),
    );
    const { container } = withProviders("/app/sessions/7/map", "/sessions/:id/map", <RouteMap />);
    await waitFor(() => expect(container.querySelector("h2.route-map__name")).toBeTruthy());
    const h2 = container.querySelector("h2.route-map__name") as HTMLElement;
    expectCaptureRendered(h2, hostileCaptureName);
    // 17-15 / UI-SPEC 7: the title is the escaped session_key line, no longer the name.
    expect(h2.getAttribute("title")).toBe(escapeCapture(`session_key: ${hostileCard.session_key}`));
  });

  it("hostile session name renders isolated in the network table heading and caption", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) => {
        if (/^\/sessions\/\d+\/networks/.test(path)) {
          return { ok: true, json: async () => pageOf([rowNamed], { total: 1, limit: 50, offset: 0 }) };
        }
        return { ok: true, json: async () => ({ card: hostileCard, track_states: trackStatesOne }) };
      }),
    );
    const { container } = withProviders(
      "/app/sessions/7/networks",
      "/sessions/:id/networks",
      <NetworkTable />,
    );
    await waitFor(() => expect(screen.getByTestId("network-rows")).toBeTruthy());
    await waitFor(() => expect(container.querySelector("h2.network-table__heading")).toBeTruthy());
    expectCaptureRendered(
      container.querySelector("h2.network-table__heading") as Element,
      hostileCaptureName,
    );
    const caption = container.querySelector("caption");
    expect(caption).not.toBeNull();
    expect(caption?.textContent).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(caption?.textContent ?? "")).toBe(false);
  });

  it("hostile session name renders isolated in the placeholder detail heading", async () => {
    const detail = {
      ...placeholderDetail,
      sessions: placeholderDetail.sessions.map((s) => ({ ...s, session_name: hostileCaptureName })),
    };
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(json(detail))));
    const { container } = withProviders(
      "/app/networks/00:00:00:00:00:00",
      "/networks/:bssid",
      <PlaceholderDetail />,
    );
    await waitFor(() =>
      expect(container.querySelector("h3.placeholder-detail__session-name")).toBeTruthy(),
    );
    expectCaptureRendered(
      container.querySelector("h3.placeholder-detail__session-name") as Element,
      hostileCaptureName,
    );
  });
});

describe("URL echo", () => {
  it("hostile search text is escaped in the filter clause and the built query is percent-encoded", () => {
    const sp = new URLSearchParams("q=" + encodeURIComponent(hostileRlo));
    const state = parseTableState(sp);
    const clause = filterClause(state) ?? "";
    expect(clause).toContain(String.fromCharCode(92) + "u202e");
    expect(hasLiveCaptureChar(clause)).toBe(false);
    expect(hasLiveCaptureChar(buildNetworksQuery(state).toString())).toBe(false);
  });
});
