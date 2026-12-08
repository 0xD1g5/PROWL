/**
 * PlaceholderDetail -- the null-BSSID pseudo-AP page (Phase 13, D-341/D-342/D-344/D-354,
 * 13-UI-SPEC § 3). Every state of the ladder, the station caption rule, the probe
 * disclosure request, and the Back-link arrival state.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import {
  NOT_A_PLACEHOLDER_HEADING,
  PLACEHOLDER_DB_EMPTY,
  PLACEHOLDER_EXPLANATION,
  PLACEHOLDER_GROUP_EMPTY,
  PLACEHOLDER_HEADING,
  PLACEHOLDER_LOADING_LABEL,
  placeholderCaption,
} from "../format/placeholder.ts";
import {
  networkDetailNotPlaceholder,
  placeholderDetail,
  placeholderDetailNoRow,
  placeholderDetailZeroStations,
} from "../test/fixtures.ts";
import { PROBE_DISCLOSURE_KEY } from "../hooks/useProbeDisclosure.ts";
import { PlaceholderDetail } from "./PlaceholderDetail.tsx";

const fetchMock = vi.fn();
globalThis.fetch = fetchMock as unknown as typeof fetch;

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  globalThis.localStorage?.removeItem?.(PROBE_DISCLOSURE_KEY);
});

type Reply = { status: number; body: unknown } | "pending";

function serve(reply: Reply) {
  fetchMock.mockImplementation(() => {
    if (reply === "pending") return new Promise<Response>(() => {});
    return Promise.resolve(
      new Response(JSON.stringify(reply.body), {
        status: reply.status,
        headers: { "content-type": "application/json" },
      }),
    );
  });
}

function LocationProbe() {
  const location = useLocation();
  return (
    <p data-testid="location" data-state={JSON.stringify(location.state ?? null)}>
      {location.pathname}
    </p>
  );
}

function renderAt(path: string, state?: unknown) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[{ pathname: path, state }]}>
        <Routes>
          <Route path="/networks/:bssid" element={<PlaceholderDetail />} />
          <Route path="*" element={null} />
        </Routes>
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const PATH = "/app/networks/00:00:00:00:00:00";

describe("PlaceholderDetail", () => {
  it("renders the pseudo-AP page with the not-associated caption and no network fields", async () => {
    serve({ status: 200, body: placeholderDetail });
    const { container } = renderAt(PATH);
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_HEADING)).toBeTruthy());
    expect(screen.getByText("00:00:00:00:00:00")).toBeTruthy();
    for (const paragraph of PLACEHOLDER_EXPLANATION) {
      expect(screen.getByText(paragraph)).toBeTruthy();
    }
    expect(screen.getByText(placeholderCaption(3))).toBeTruthy();
    expect(container.textContent).not.toContain("Associated clients");
    expect(screen.getByText("Show probed SSIDs")).toBeTruthy();
    expect(screen.getByText("ref-drive")).toBeTruthy();
    // The randomized station reads `randomized`, never a vendor lookup.
    expect(screen.getByText("randomized")).toBeTruthy();
    for (const absent of ["Security", "Channel", "Band", "First seen", "Last seen", "Uptime"]) {
      expect(container.textContent).not.toContain(absent);
    }
  });

  it("re-requests with the reveal parameter when the control is on, bare when redacted", async () => {
    serve({ status: 200, body: placeholderDetail });
    renderAt(PATH);
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_HEADING)).toBeTruthy());
    const urls = () => fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls().some((u) => u.includes("reveal_probes=true"))).toBe(true);
    fireEvent.click(screen.getByLabelText("Show probed SSIDs"));
    await waitFor(() =>
      expect(urls().some((u) => u.endsWith("/networks/00%3A00%3A00%3A00%3A00%3A00"))).toBe(true),
    );
  });

  it("shows the db-empty sentence when no session holds the BSSID", async () => {
    serve({ status: 200, body: placeholderDetailNoRow });
    renderAt("/app/networks/FF:FF:FF:FF:FF:FF");
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_DB_EMPTY)).toBeTruthy());
    expect(screen.getByText(placeholderCaption(0))).toBeTruthy();
    expect(screen.getByText("FF:FF:FF:FF:FF:FF")).toBeTruthy();
  });

  it("shows the group-empty sentence for a zero-station group", async () => {
    serve({ status: 200, body: placeholderDetailZeroStations });
    renderAt(PATH);
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_GROUP_EMPTY)).toBeTruthy());
    expect(screen.getByText(placeholderCaption(0))).toBeTruthy();
  });

  it("explains that a real network is not a pseudo-AP, with the server's bssid", async () => {
    serve({ status: 200, body: networkDetailNotPlaceholder });
    renderAt(`/app/networks/${"0A:00:0C:11:22:33".toLowerCase()}`);
    await waitFor(() => expect(screen.getByText(NOT_A_PLACEHOLDER_HEADING)).toBeTruthy());
    expect(screen.getByText(networkDetailNotPlaceholder.bssid)).toBeTruthy();
    expect(screen.queryByText(PLACEHOLDER_HEADING)).toBeNull();
  });

  it("shows the server sentence for a 404 and a 422", async () => {
    for (const [status, error] of [
      [404, "no network with the requested bssid is in this database"],
      [422, "bssid must be six colon-separated hex pairs"],
    ] as const) {
      serve({ status, body: { error, operand: "bssid", tier: 2 } });
      renderAt("/app/networks/nope");
      await waitFor(() => expect(screen.getByText(error)).toBeTruthy());
      expect(screen.getByText("← Back to sessions")).toBeTruthy();
      cleanup();
    }
  });

  it("shows a labelled skeleton and the back link while pending", () => {
    serve("pending");
    renderAt(PATH);
    expect(screen.getByLabelText(PLACEHOLDER_LOADING_LABEL)).toBeTruthy();
    expect(screen.getByText("← Back to sessions")).toBeTruthy();
    expect(screen.queryByText(PLACEHOLDER_HEADING)).toBeNull();
  });

  it("forwards a positive-integer fromSession on the back link and nothing else", async () => {
    serve({ status: 200, body: placeholderDetail });
    renderAt(PATH, { fromSession: 4 });
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_HEADING)).toBeTruthy());
    fireEvent.click(screen.getByText("← Back to sessions"));
    await waitFor(() =>
      expect(screen.getByTestId("location").getAttribute("data-state")).toBe('{"fromSession":4}'),
    );
    cleanup();

    for (const bad of [undefined, { fromSession: 1.5 }, { fromSession: -2 }, { fromSession: "4" }]) {
      serve({ status: 200, body: placeholderDetail });
      renderAt(PATH, bad);
      await waitFor(() => expect(screen.getByText(PLACEHOLDER_HEADING)).toBeTruthy());
      fireEvent.click(screen.getByText("← Back to sessions"));
      await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/sessions"));
      expect(screen.getByTestId("location").getAttribute("data-state")).toBe("null");
      cleanup();
    }
  });

  it("keeps the station table inside the network-detail clients table", async () => {
    serve({ status: 200, body: placeholderDetail });
    renderAt(PATH);
    await waitFor(() => expect(screen.getByText(PLACEHOLDER_HEADING)).toBeTruthy());
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(4);
  });
});
