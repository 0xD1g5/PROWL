/**
 * CR-01 regression (SESS-10, core value): a view the gate resolved as `live` for the
 * CURRENT holder of an id never renders cached data that belongs to the PREVIOUS holder.
 *
 * The real `SessionLinkGate` wraps the real `RouteMap`, `NetworkTable` and `PqcPosture`
 * under one QueryClient with the default gcTime (the bug lives in the 5-minute window).
 * `fetch` is stubbed by URL and by a mutable `holder` ("B" then "C"). Drive B held id 2,
 * was deleted, and drive C reused id 2. B's payloads are NEVER hidden from a stub
 * response: the test proves B is not RENDERED, not that it was never served.
 *
 * "Never rendered" is a MutationObserver on document.body, because a point-in-time query
 * cannot prove "never". The selected option of the PQC Session select is also read
 * directly, since an option label can change without a node being added.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";

import type { PqcPosture as PqcPostureT, SessionCard, SessionLink } from "../api/types.ts";
import { SessionLinkGate } from "../components/SessionLinkGate.tsx";
import { buildNetworksQuery, DEFAULT_TABLE_STATE } from "../format/tableState.ts";
import {
  cardHappy,
  fixtureMac,
  mapApOf,
  mapBssid,
  mapPosition,
  mapTrackOf,
  pageOf,
  postureOf,
  rowNamed,
  sessionMapOf,
  trackStatesOne,
} from "../test/fixtures.ts";
import { stubContainerSize } from "../test/leafletSize.ts";
import { NetworkTable } from "./NetworkTable.tsx";
import { PqcPosture } from "./PqcPosture.tsx";
import { RouteMap } from "./RouteMap.tsx";

const A_NAME = "Alpha drive unrelated";
const B_NAME = "Bravo drive old holder";
const C_NAME = "Charlie drive new holder";
const KEY_A = "keyA";
const KEY_B = "keyB";
const KEY_C = "keyC";
const B_ESSID = "bravo-only-essid";

type Holder = "B" | "C";
let holder: Holder = "B";

const fetchMock = vi.fn();
globalThis.fetch = fetchMock as unknown as typeof fetch;

/* ----------------------------------------------------------------- payloads */

const cardOf = (id: number, key: string, name: string, localStart: string): SessionCard => ({
  ...cardHappy,
  session_id: id,
  session_key: key,
  name,
  local_start: localStart,
});
const CARD_A = cardOf(1, KEY_A, A_NAME, "2025-09-16T19:42:00");
const CARD_B = cardOf(2, KEY_B, B_NAME, "2025-09-18T08:05:00");
const CARD_C = cardOf(2, KEY_C, C_NAME, "2025-09-20T09:00:00");

const cardFor = (h: Holder): SessionCard => (h === "B" ? CARD_B : CARD_C);
const listFor = (h: Holder): SessionCard[] => [CARD_A, cardFor(h)];
const detailFor = (h: Holder) => ({ card: cardFor(h), track_states: trackStatesOne });
const postureFor = (h: Holder): PqcPostureT =>
  postureOf({
    session_id: 2,
    name: h === "B" ? B_NAME : C_NAME,
    local_start: cardFor(h).local_start,
  });
const pageFor = (h: Holder) =>
  pageOf(
    [
      {
        ...rowNamed,
        bssid: fixtureMac(h === "B" ? "33" : "44"),
        essid: h === "B" ? B_ESSID : "charlie-only-essid",
      },
    ],
    { total: 1, limit: 50, offset: 0 },
  );
const mapFor = (h: Holder) =>
  sessionMapOf({
    aps: [
      mapApOf(
        { bssid: mapBssid(h === "B" ? 1 : 2), essid: h === "B" ? B_ESSID : "charlie-only-essid" },
        mapPosition(100),
      ),
      mapApOf({ bssid: mapBssid(h === "B" ? 3 : 4), essid: "second" }, mapPosition(160)),
    ],
    track: mapTrackOf([[mapPosition(90), mapPosition(92)]]),
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
  });
const linkFor = (h: Holder): SessionLink => ({
  state: "live",
  session: {
    session_id: 2,
    session_key: h === "B" ? KEY_B : KEY_C,
    display_name: h === "B" ? B_NAME : C_NAME,
    ingested_utc: "2026-10-01T12:00:00Z",
  },
  tombstone: null,
  db: "/data/prowl.db",
});

/* --------------------------------------------------------------------- stub */

let switched = false;
let linkGetsAfterSwitch = 0;
let mapGetsAfterSwitch = 0;
let sessionsAnsweredAfterSwitch = 0;

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

/** C's map, networks and pqc stay pending forever; everything else answers. */
function installStub(): void {
  fetchMock.mockImplementation((url: string) => {
    const u = String(url);
    if (/\/sessions\/2\/link/.test(u)) {
      if (switched) linkGetsAfterSwitch += 1;
      return Promise.resolve(json(linkFor(holder)));
    }
    const pendingForC = holder === "C";
    if (/\/sessions\/2\/map$/.test(u)) {
      if (switched) mapGetsAfterSwitch += 1;
      return pendingForC ? new Promise<Response>(() => {}) : Promise.resolve(json(mapFor("B")));
    }
    if (/\/sessions\/2\/networks/.test(u)) {
      return pendingForC ? new Promise<Response>(() => {}) : Promise.resolve(json(pageFor("B")));
    }
    if (/\/sessions\/2\/pqc$/.test(u)) {
      return pendingForC ? new Promise<Response>(() => {}) : Promise.resolve(json(postureFor("B")));
    }
    if (/\/sessions\/2$/.test(u)) return Promise.resolve(json(detailFor(holder)));
    if (/\/sessions$/.test(u)) {
      const body = listFor(holder);
      if (switched) sessionsAnsweredAfterSwitch += 1;
      return Promise.resolve(json(body));
    }
    return Promise.reject(new Error(`unexpected GET ${u}`));
  });
}

/* ------------------------------------------------------------------ harness */

let navigateTo: (to: string) => void = () => {};
let currentUrl = "";
function NavProbe() {
  const navigate = useNavigate();
  const location = useLocation();
  currentUrl = location.pathname + location.search;
  navigateTo = (to) => navigate(to);
  return null;
}

function mountViews(client: QueryClient) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <NavProbe />
        <Routes>
          <Route path="/sessions" element={<p>placeholder list</p>} />
          <Route
            path="/sessions/:id/networks"
            element={
              <SessionLinkGate view="networks">
                <NetworkTable />
              </SessionLinkGate>
            }
          />
          <Route
            path="/sessions/:id/map"
            element={
              <SessionLinkGate view="map">
                <RouteMap />
              </SessionLinkGate>
            }
          />
          <Route
            path="/sessions/:id/pqc"
            element={
              <SessionLinkGate view="pqc">
                <PqcPosture />
              </SessionLinkGate>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const go = (to: string) =>
  act(() => {
    navigateTo(to);
  });

const MARKER_SELECTOR = ".leaflet-marker-pane .ap-cluster, path.ap-marker, path.map-track";

interface Watch {
  stop: () => { texts: string[]; markers: number };
}

/** Records B-owned text and any map feature element ever added to the DOM. */
function watch(forbidden: string[], markersCount: boolean): Watch {
  const texts: string[] = [];
  let markers = 0;
  const check = (text: string | null | undefined) => {
    if (text === null || text === undefined) return;
    for (const f of forbidden) if (text.includes(f)) texts.push(f);
  };
  const observer = new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "characterData") check(r.target.textContent);
      for (const n of Array.from(r.addedNodes)) {
        check(n.textContent);
        if (markersCount && n instanceof Element) {
          if (n.matches(MARKER_SELECTOR)) markers += 1;
          markers += n.querySelectorAll(MARKER_SELECTOR).length;
        }
      }
    }
  });
  observer.observe(document.body, { childList: true, characterData: true, subtree: true });
  return {
    stop: () => {
      const rest = observer.takeRecords();
      for (const r of rest) {
        if (r.type === "characterData") check(r.target.textContent);
        for (const n of Array.from(r.addedNodes)) {
          check(n.textContent);
          if (markersCount && n instanceof Element) {
            if (n.matches(MARKER_SELECTOR)) markers += 1;
            markers += n.querySelectorAll(MARKER_SELECTOR).length;
          }
        }
      }
      observer.disconnect();
      return { texts, markers };
    },
  };
}

function canonical(params: URLSearchParams): string {
  const entries = [...params.entries()];
  entries.sort(([lk, lv], [rk, rv]) => (lk === rk ? lv.localeCompare(rv) : lk.localeCompare(rk)));
  const out = new URLSearchParams();
  for (const [k, v] of entries) out.append(k, v);
  return out.toString();
}
const DEFAULT_NETWORKS_PARAMS = canonical(buildNetworksQuery(DEFAULT_TABLE_STATE));

const pqcSelect = () => document.querySelector<HTMLSelectElement>("#pqc-session");
const selectedText = () => pqcSelect()?.selectedOptions[0]?.textContent ?? null;
const bText = () => document.body.textContent ?? "";
const flush = () =>
  act(async () => {
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
  });

let restoreSize: () => void;
beforeEach(() => {
  restoreSize = stubContainerSize(1024, 700);
  vi.stubEnv("VITE_CARTO_API_KEY", "");
  holder = "B";
  switched = false;
  linkGetsAfterSwitch = 0;
  mapGetsAfterSwitch = 0;
  sessionsAnsweredAfterSwitch = 0;
  installStub();
});
afterEach(() => {
  cleanup();
  restoreSize();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
});

/** The assertions both cases share, once C's views are being opened. */
async function openCViews(client: QueryClient, seeded: boolean) {
  const w = watch([B_NAME, B_ESSID], true);

  go(`/sessions/2/map?k=${KEY_C}`);
  await waitFor(() => expect(linkGetsAfterSwitch).toBeGreaterThanOrEqual(1));
  await waitFor(() => expect(mapGetsAfterSwitch).toBeGreaterThanOrEqual(1));
  await flush();

  go(`/sessions/2/networks?k=${KEY_C}`);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.filter((c) => /\/sessions\/2\/networks/.test(String(c[0]))).length,
    ).toBeGreaterThanOrEqual(1),
  );
  await flush();
  if (seeded) {
    const active = client
      .getQueryCache()
      .findAll({ queryKey: ["networks", 2] })
      .filter((q) => q.getObserversCount() > 0);
    expect(active).toHaveLength(1);
    expect(
      active[0].queryKey.at(-1),
      `seeded params "${DEFAULT_NETWORKS_PARAMS}" are not the params the mounted NetworkTable observes ("${String(active[0].queryKey.at(-1))}")`,
    ).toBe(DEFAULT_NETWORKS_PARAMS);
  }

  go(`/sessions/2/pqc?k=${KEY_C}`);
  await waitFor(() => expect(sessionsAnsweredAfterSwitch).toBeGreaterThanOrEqual(1));
  await waitFor(() => expect(pqcSelect()).not.toBeNull());
  await flush();
  await flush();

  const select = pqcSelect()!;
  expect(select.value).toBe("2");
  expect(selectedText(), "displayed option must be empty while the posture is pending").toBe("");
  const other = Array.from(select.options).find((o) => o.value === "1");
  expect(other?.textContent ?? "").toContain(A_NAME);
  expect(bText()).not.toContain(B_NAME);
  expect(bText()).not.toContain(B_ESSID);

  const seen = w.stop();
  expect(seen.texts, "B's name or rows were rendered for C").toEqual([]);
  expect(seen.markers, "B's AP markers or track were drawn for C").toBe(0);
}

describe("CR-01: id reuse never renders the previous holder's cached data", () => {
  it("organic: B is viewed, unmounted, C reuses id 2", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    mountViews(client);

    // Phase 1: holder B renders in all three views (anti-vacuity).
    go(`/sessions/2/map?k=${KEY_B}`);
    await waitFor(() =>
      expect(document.querySelectorAll(MARKER_SELECTOR).length).toBeGreaterThan(0),
    );
    go(`/sessions/2/networks?k=${KEY_B}`);
    await waitFor(() => expect(bText()).toContain(B_ESSID));
    go(`/sessions/2/pqc?k=${KEY_B}`);
    await waitFor(() => expect(selectedText() ?? "").toContain(B_NAME));

    go("/sessions");
    await flush();

    holder = "C";
    switched = true;
    await openCViews(client, false);
  });

  it("seeded: the cache already holds B's entries for id 2", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const B = "B" as const;
    // The legacy (identity-less) keys, the ungated null-bucket keys and the keyB-shaped
    // keys, all holding B's payloads.
    for (const id of [[2], [2, null], [2, KEY_B]]) {
      client.setQueryData(["session", ...id], detailFor(B));
      client.setQueryData(["map", ...id], mapFor(B));
      client.setQueryData(["pqc", ...id], postureFor(B));
    }
    client.setQueryData(["networks", 2, DEFAULT_NETWORKS_PARAMS], pageFor(B));
    client.setQueryData(["networks", 2, null, DEFAULT_NETWORKS_PARAMS], pageFor(B));
    client.setQueryData(["networks", 2, KEY_B, DEFAULT_NETWORKS_PARAMS], pageFor(B));
    client.setQueryData(["sessions"], listFor(B));

    holder = "C";
    switched = true;
    mountViews(client);
    await openCViews(client, true);
  });
});

describe("WR-01: a legacy k-less link keeps the view alive while the operator types", () => {
  it("NetworkTable on /sessions/2/networks (no k) is upgraded, then keeps value and focus", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    holder = "C";
    switched = true;
    mountViews(client);
    go("/sessions/2/networks");
    await waitFor(() => expect(document.querySelector("#filter-search")).not.toBeNull());
    await waitFor(() => expect(currentUrl).toContain(`k=${KEY_C}`));
    await flush();
    const input = document.querySelector<HTMLInputElement>("#filter-search")!;
    const linkGetsBefore = linkGetsAfterSwitch;
    const user = userEvent.setup();
    await user.click(input);
    await user.keyboard("abcde");
    // Past the 250 ms debounce, so the URL write has happened.
    await act(async () => {
      await new Promise((r) => setTimeout(r, 500));
    });
    await waitFor(() => expect(currentUrl).toContain("q=abcde"));
    const after = document.querySelector<HTMLInputElement>("#filter-search")!;
    expect(after).toBe(input);
    expect(after.value).toBe("abcde");
    expect(document.activeElement).toBe(after);
    expect(linkGetsAfterSwitch).toBe(linkGetsBefore);
  });
});
