/**
 * Phase 19 capture-text sinks (Phase 14 D-370 extended; Pitfall 9, T-19-59/60): drive labels,
 * session keys and ESSIDs reach every compare sink only as isolated, escaped capture text, and
 * a copied compare URL reproduces the same request in the full App (CMP-01, D-456).
 *
 * Every hostile string is built by code point in fixtures.ts; no raw bidi or control character
 * appears in this file.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App.tsx";
import { ApiError } from "../api/client.ts";
import type {
  CompareMapApFeature,
  ComparePage,
  CompareSession,
  SessionCard,
} from "../api/types.ts";
import { CompareRowDetail } from "../components/CompareRowDetail.tsx";
import { ComparePopupBlock } from "../components/ComparePopupBlock.tsx";
import { CompareRefusal } from "../components/CompareRefusal.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { driveRefs } from "../format/compare.ts";
import { CompareMap } from "../routes/CompareMap.tsx";
import { CompareTable } from "../routes/CompareTable.tsx";
import { expectCaptureRendered, hasLiveCaptureChar } from "./captureAssertions.ts";
import {
  cardHappy,
  compareDeletedRefusalBody,
  compareKeys,
  compareMapSample,
  compareNotFoundBody,
  detailOf,
  observationOf,
  comparePageSample,
  hostileCaptureName,
  hostileEsc,
  hostileRlo,
  mapBssid,
} from "./fixtures.ts";
import { stubContainerSize } from "./leafletSize.ts";

const [A, B, C] = compareKeys;
/** A session key holding a bidi override, as a capture-derived key can. */
const hostileKey = "key" + hostileRlo;

function reply(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

function cardFor(key: string, i: number): SessionCard {
  return {
    ...cardHappy,
    session_id: i + 1,
    session_key: key,
    local_start: "2025-09-25T17:42:00",
    start_utc: "2025-09-25T23:42:00Z",
  };
}

/** Labels: drive 0 hostile, drive 1 hostile with the RLO fixture, drive 2 plain. */
function hostileSessions(): CompareSession[] {
  return [
    { session_key: A, label: hostileCaptureName, start_utc: "2025-09-25T23:42:00Z", role: "baseline", collector_kind: "airodump" },
    { session_key: hostileKey, label: hostileRlo, start_utc: "2025-09-26T12:10:00Z", role: "comparison", collector_kind: "airodump" },
    { session_key: C, label: "Plain drive", start_utc: "2025-09-30T21:05:00Z", role: "comparison", collector_kind: "airodump" },
  ];
}

function hostilePage(): ComparePage {
  const base = comparePageSample();
  const sessions = hostileSessions();
  const rows = base.rows.map((r, i) => ({
    ...r,
    essid: i === 0 ? hostileCaptureName : r.essid,
    seen_in: r.seen_in.map((k) => (k === B ? hostileKey : k)),
  }));
  return {
    ...base,
    rows,
    sessions,
    comparability: base.comparability.map((c) => ({
      ...c,
      session_keys: c.session_keys.map((k) => (k === B ? hostileKey : k)),
    })),
  };
}

function stubFetch(routes: Record<string, () => ReturnType<typeof reply>>) {
  const fetchMock = vi.fn(async (path: string) => {
    for (const [prefix, make] of Object.entries(routes)) {
      if (path.startsWith(prefix)) return make();
    }
    return reply(404, { error: "unexpected", tier: 2 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const cards = () => [cardFor(A, 0), cardFor(hostileKey, 1), cardFor(C, 2)];
const keysUrl = (keys: string[]) => keys.map((k) => `k=${encodeURIComponent(k)}`).join("&");

function mount(path: string, route: string, element: React.ReactElement) {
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

function everyAttributeClean(root: Element): void {
  for (const el of [root, ...root.querySelectorAll("*")]) {
    for (const attr of Array.from(el.attributes)) {
      expect(hasLiveCaptureChar(attr.value), `${el.tagName} ${attr.name}`).toBe(false);
    }
  }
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

describe("compare table sinks", () => {
  async function loaded() {
    stubFetch({
      "/compare/networks": () => reply(200, hostilePage()),
      "/sessions": () => reply(200, cards()),
      "/networks/": () => reply(404, { error: "no detail", tier: 2 }),
    });
    const view = mount(`/app/compare?${keysUrl([A, hostileKey, C])}`, "/compare", <CompareTable />);
    await waitFor(() => expect(view.container.querySelector("[data-bssid]")).toBeTruthy());
    return view;
  }

  it("header drive names and title attributes are escaped and isolated", async () => {
    const { container } = await loaded();
    const whats = container.querySelectorAll(".compare-header__what");
    expect(whats.length).toBe(3);
    expectCaptureRendered(whats[0]!.querySelector("bdi")!, hostileCaptureName);
    expect(whats[1]!.querySelector("bdi")!.textContent).toBe(escapeCapture(hostileRlo));
    expect(whats[1]!.getAttribute("title")).toContain(escapeCapture(hostileKey));
    const header = container.querySelector(".compare-header")!;
    everyAttributeClean(header);
    expect(hasLiveCaptureChar(header.textContent ?? "")).toBe(false);
    const links = header.querySelectorAll("a[aria-label]");
    expect(links.length).toBeGreaterThan(0);
    expect(links[0]!.getAttribute("aria-label")).toContain(escapeCapture(hostileCaptureName));
  });

  it("comparability rows name the hostile drive escaped", async () => {
    const { container } = await loaded();
    // band_differs / setup_differs name the hostile-label drive (served keys are B -> hostileKey).
    expect(container.textContent).toContain(escapeCapture(hostileRlo));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
  });

  it("per-drive column headers, hidden seen text and ESSID cells are escaped", async () => {
    const { container } = await loaded();
    const heads = container.querySelectorAll(".compare-head__drive");
    expect(heads.length).toBe(3);
    expect(heads[0]!.getAttribute("title")).toContain(escapeCapture(hostileCaptureName));
    expect(heads[0]!.getAttribute("aria-label")).toContain(escapeCapture(hostileCaptureName));
    const hidden = Array.from(container.querySelectorAll("tbody .visually-hidden"))
      .map((e) => e.textContent ?? "")
      .join("|");
    expect(hidden).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(hidden)).toBe(false);
    const row = container.querySelector(`[data-bssid="${mapBssid(9000)}"]`)!;
    expect(row.textContent).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
    everyAttributeClean(container);
  });

  it("row detail drive lines escape the label", async () => {
    const { container } = await loaded();
    const bssid = mapBssid(9000);
    const row = container.querySelector(`[data-bssid="${bssid}"]`) as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: `Details for ${bssid}` }));
    const detail = await screen.findByTestId("compare-row-detail");
    await waitFor(() => expect(detail.textContent).toContain(escapeCapture(hostileCaptureName)));
    expect(hasLiveCaptureChar(detail.textContent ?? "")).toBe(false);
    everyAttributeClean(detail);
  });
});

describe("a drive with no label shows its key escaped", () => {
  it("row detail drive lines never render a raw bidi key", async () => {
    const sessions = hostileSessions().map((x) => ({ ...x, label: null }));
    const row = comparePageSample().rows[0]!;
    const seenKey = hostileKey;
    const body = detailOf({
      bssid: row.bssid,
      observations: [observationOf({ session_id: 5, session_key: seenKey, channel: 6 })],
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, status: 200, json: async () => body })),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <MemoryRouter>
        <QueryClientProvider client={client}>
          <CompareRowDetail
            row={{ ...row, seen_in: [seenKey] }}
            drives={driveRefs(sessions)}
            radiusM={150}
            regionId="cap-detail"
          />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(container.textContent).toContain("seen"));
    await waitFor(() => expect(container.querySelector(".compare-row-detail__evidence a")).toBeTruthy());
    expect(container.textContent).toContain(escapeCapture(hostileKey));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
    everyAttributeClean(container);
  });
});

describe("compare map sinks", () => {
  it("legend drive rows escape the label", async () => {
    const payload = compareMapSample();
    payload.sessions = hostileSessions();
    stubFetch({
      "/compare/map": () => reply(200, payload),
      "/sessions": () => reply(200, cards()),
    });
    const { container } = mount(
      `/app/compare/map?${keysUrl([A, hostileKey, C])}`,
      "/compare/map",
      <CompareMap />,
    );
    await waitFor(() => expect(screen.getByTestId("route-map-canvas")).toBeTruthy());
    const legend = screen.getByRole("region", { name: "Legend" });
    expect(legend.textContent).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(legend.textContent ?? "")).toBe(false);
    everyAttributeClean(legend);
    expect(hasLiveCaptureChar(container.querySelector(".compare-header")?.textContent ?? "")).toBe(false);
  });

  it("popup block 'Position from' label is escaped", () => {
    const sessions = hostileSessions();
    const ap = compareMapSample().features.find(
      (f) => f.properties.kind === "ap" && f.properties.session_key === A,
    ) as CompareMapApFeature;
    const { container } = render(
      <MemoryRouter>
        <ComparePopupBlock props={ap.properties} drives={driveRefs(sessions)} radiusM={150} />
      </MemoryRouter>,
    );
    const src = container.querySelector(".map-popup__compare-source")!;
    expect(src.textContent).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
    everyAttributeClean(container);
  });
});

describe("compare refusal sinks", () => {
  const carry = { randomized: "exclude" as const, hideSelf: false };
  function refuse(error: unknown, urlKeys: string[]) {
    stubFetch({ "/sessions": () => reply(200, [cardFor(A, 0)]) });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <MemoryRouter>
        <QueryClientProvider client={client}>
          <CompareRefusal error={error} urlKeys={urlKeys} view="table" carry={carry} />
        </QueryClientProvider>
      </MemoryRouter>,
    );
  }

  it("a deleted drive's hostile label renders escaped", () => {
    const body = compareDeletedRefusalBody(hostileCaptureName);
    const { container } = refuse(new ApiError(422, body, JSON.stringify(body)), [A, B]);
    const note = screen.getByTestId("compare-deleted");
    expect(note.textContent).toContain(escapeCapture(hostileCaptureName));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
    expect(container.querySelector("bdi")).not.toBeNull();
  });

  it("an unknown-drive 404 never shows the hostile URL key", () => {
    const body = compareNotFoundBody(1);
    const { container } = refuse(new ApiError(404, body, JSON.stringify(body)), [A, hostileKey]);
    expect(container.textContent).not.toContain(hostileKey);
    expect(container.textContent).not.toContain(escapeCapture(hostileKey));
    expect(hasLiveCaptureChar(container.textContent ?? "")).toBe(false);
  });
});

describe("a copied compare URL reproduces the request (CMP-01, D-456)", () => {
  function compareRequests(fetchMock: ReturnType<typeof stubFetch>): URLSearchParams[] {
    return fetchMock.mock.calls
      .map((call) => call[0] as string)
      .filter((p) => p.startsWith("/compare/networks"))
      .map((p) => new URLSearchParams(p.split("?")[1] ?? ""));
  }

  async function mountApp(url: string, fetchMock: ReturnType<typeof stubFetch>) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={[url]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(compareRequests(fetchMock).length).toBeGreaterThan(0));
    return view;
  }

  it("scope keys keep URL order and the params match across a fresh mount", async () => {
    const fetchMock = stubFetch({
      "/compare/networks": () => reply(200, comparePageSample()),
      "/sessions": () => reply(200, cards()),
    });
    const url = "/app/compare?k=x&k=y&k=z&randomized=include";
    const first = await mountApp(url, fetchMock);
    const one = compareRequests(fetchMock)[0]!;
    expect(JSON.parse(one.get("scope")!).sessions).toEqual(["x", "y", "z"]);
    expect(one.get("randomized")).toBe("include");
    expect(one.get("sort")).toBe("status");
    first.unmount();
    cleanup();

    fetchMock.mockClear();
    await mountApp(url, fetchMock);
    const two = compareRequests(fetchMock)[0]!;
    expect(two.toString()).toBe(one.toString());
  });
});

// hostileEsc is the ESC-bearing collector string; keep the import honest by exercising it.
it("an ESC-bearing ESSID renders escaped in a compare cell", async () => {
  const page = comparePageSample();
  page.rows[0] = { ...page.rows[0]!, essid: hostileEsc };
  stubFetch({
    "/compare/networks": () => reply(200, page),
    "/sessions": () => reply(200, cards()),
  });
  const { container } = mount(`/app/compare?${keysUrl([A, B, C])}`, "/compare", <CompareTable />);
  await waitFor(() => expect(container.querySelector("[data-bssid]")).toBeTruthy());
  const row = container.querySelector(`[data-bssid="${mapBssid(9000)}"]`)!;
  expect(row.textContent).toContain(escapeCapture(hostileEsc));
  expect(hasLiveCaptureChar(row.textContent ?? "")).toBe(false);
});
