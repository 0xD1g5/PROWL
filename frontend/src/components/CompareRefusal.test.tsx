/**
 * `CompareRefusal` (D-457, D-483): deleted, unknown and other refusals.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompareRefusal } from "./CompareRefusal.tsx";
import { ApiError } from "../api/client.ts";
import type { ApiRefusal, SessionCard } from "../api/types.ts";
import { compareUrl } from "../format/crossView.ts";
import {
  cardHappy,
  compareDeletedRefusalBody,
  compareKeys,
  compareNotFoundBody,
  hostileRlo,
} from "../test/fixtures.ts";

afterEach(() => {
  vi.unstubAllGlobals();
});

const [a, b, c] = compareKeys;
const carry = { randomized: "exclude" as const, hideSelf: false };

function card(key: string, startUtc: string, id: number): SessionCard {
  return { ...cardHappy, session_id: id, session_key: key, start_utc: startUtc };
}

function mount(
  error: unknown,
  urlKeys: string[],
  live: SessionCard[],
  carryOver: Parameters<typeof CompareRefusal>[0]["carry"] = carry,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, status: 200, json: async () => live })),
  );
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <CompareRefusal error={error} urlKeys={urlKeys} view="table" carry={carryOver} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

const err = (status: number, refusal: ApiRefusal) =>
  new ApiError(status, refusal, JSON.stringify(refusal));

describe("CompareRefusal deleted arm", () => {
  it("names the drive and offers the remaining live drives in start order", async () => {
    const live = [card(c, "2025-09-30T21:05:00Z", 3), card(a, "2025-09-25T23:42:00Z", 1)];
    mount(err(422, compareDeletedRefusalBody("Airport trip")), [a, b, c], live);
    const h = screen.getByRole("heading", { name: "A drive in this comparison was deleted" });
    expect(document.activeElement).toBe(h);
    expect(screen.getByTestId("compare-deleted").textContent).toContain(
      'This comparison includes "Airport trip", deleted ',
    );
    const link = await screen.findByRole("link", { name: "Compare the remaining 2" });
    expect(link.getAttribute("href")).toBe(compareUrl("table", [a, c], carry));
    expect(screen.getByText("2 of the drives in this link are still here.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Session list" }).getAttribute("href")).toBe("/sessions");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("never re-sends a deleted or unknown key and offers only the session list", async () => {
    mount(err(422, compareDeletedRefusalBody("Gone")), [a, b, "demo-unknown"], [
      card(a, "2025-09-25T23:42:00Z", 1),
    ]);
    await screen.findByText(/Fewer than two drives in this link are still here/);
    expect(screen.queryByRole("link", { name: /Compare the remaining/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Session list" })).toBeTruthy();
  });

  it("WR-06: a stale session cache still holding the deleted drive never re-sends its key", async () => {
    // The CLI or another tab deleted b; this tab's list still has it.
    const stale = [
      card(a, "2025-09-25T23:42:00Z", 1),
      card(b, "2025-09-26T08:10:00Z", 2),
      card(c, "2025-09-30T21:05:00Z", 3),
    ];
    mount(err(422, compareDeletedRefusalBody("Gone")), [a, b, c], stale);
    const link = await screen.findByRole("link", { name: "Compare the remaining 2" });
    expect(link.getAttribute("href")).toBe(compareUrl("table", [a, c], carry));
    expect(link.getAttribute("href")).not.toContain(`k=${b}`);
    expect(screen.queryByRole("link", { name: "Compare the remaining 3" })).toBeNull();
  });

  it("WR-06: holds Compare the remaining while the session list refetches", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    // A cached (stale) list from before the delete, now refetching in the background.
    queryClient.setQueryData(["sessions"], [
      card(a, "2025-09-25T23:42:00Z", 1),
      card(c, "2025-09-30T21:05:00Z", 3),
    ]);
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <CompareRefusal error={err(422, compareDeletedRefusalBody("Gone"))} urlKeys={[a, b, c]} view="table" carry={carry} />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(queryClient.isFetching({ queryKey: ["sessions"] })).toBe(1));
    expect(screen.queryByRole("link", { name: /Compare the remaining/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Session list" })).toBeTruthy();
  });

  it("shows the key in code for an empty label and no live bidi code point for a hostile one", () => {
    const { container, unmount } = mount(err(422, compareDeletedRefusalBody("")), [a, b], []);
    expect(container.querySelector("code")?.textContent).toBe(b);
    unmount();
    const hostile = mount(err(422, compareDeletedRefusalBody(hostileRlo)), [a, b], []);
    expect(hostile.container.textContent).not.toContain(String.fromCodePoint(0x202e));
  });
});

describe("CompareRefusal not-found and other arms", () => {
  it("names a 404 by ordinal and never shows URL text", async () => {
    const hostileKey = "demo-crafted-" + String.fromCodePoint(0x202e) + "key";
    const { container } = mount(
      err(404, compareNotFoundBody(1)),
      [a, hostileKey],
      [card(a, "2025-09-25T23:42:00Z", 1)],
    );
    expect(screen.getByRole("heading", { name: "Drive not found" })).toBeTruthy();
    expect(container.textContent).toContain("The second drive in this link isn't in this database.");
    expect(container.textContent).not.toContain("crafted");
    expect(container.textContent).not.toContain(a);
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() => expect(screen.getByRole("link", { name: "Session list" })).toBeTruthy());
  });

  it("shows the server sentence for any other 422", () => {
    mount(
      err(422, { error: "A drive with no start time can't be compared.", tier: 0, operand: "scope.sessions" }),
      [a, b],
      [],
    );
    expect(screen.getByRole("heading", { name: "This comparison can't be shown" })).toBeTruthy();
    expect(screen.getByText(/A drive with no start time can't be compared\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Session list" })).toBeTruthy();
  });

  it("a radius_m refusal offers the default radius, keeping every other carry", () => {
    const bad = "9" + "9" + "9";
    mount(
      err(422, { error: "Coverage radius must be between 50 and 300 m.", tier: 0, operand: "radius_m" }),
      [a, b],
      [],
      { randomized: "include", hideSelf: true, radiusM: bad },
    );
    const link = screen.getByRole("link", { name: "Use the default radius" });
    const href = link.getAttribute("href") ?? "";
    expect(href).toContain(`k=${a}`);
    expect(href).toContain(`k=${b}`);
    expect(href).toContain("randomized=include");
    expect(href).toContain("hide_self=true");
    expect(href).not.toContain("radius_m");
    expect(screen.getByText(/Coverage radius must be between 50 and 300 m\./)).toBeTruthy();
  });

  it("the cannot-show panel never prints tier: or operand: and says the setting in plain words (m11)", () => {
    const { container } = mount(
      err(422, { error: "Coverage radius must be between 50 and 300 m.", tier: 0, operand: "radius_m" }),
      [a, b],
      [],
    );
    expect(container.textContent).not.toContain("tier:");
    expect(container.textContent).not.toContain("operand:");
    expect(container.textContent).toContain("The coverage radius in this link is not one this comparison accepts.");
    expect(container.textContent).toContain("Coverage radius must be between 50 and 300 m.");
  });

  it("an operand the copy table does not know gets the generic sentence, never the raw operand (m11)", () => {
    const { container } = mount(
      err(422, { error: "Nope.", tier: 0, operand: "made_up_operand" }),
      [a, b],
      [],
    );
    expect(container.textContent).not.toContain("made_up_operand");
    expect(container.textContent).toContain(
      "One of the settings in this link is not one this comparison accepts.",
    );
  });

  it("another 422 operand has no default-radius action", () => {
    mount(err(422, { error: "Nope.", tier: 0, operand: "randomized" }), [a, b], []);
    expect(screen.queryByRole("link", { name: "Use the default radius" })).toBeNull();
  });

  it("the app's own copy never contains the refused value", () => {
    const { container } = mount(
      err(422, { error: "Coverage radius is out of range.", tier: 0, operand: "radius_m" }),
      [a, b],
      [],
      { ...carry, radiusM: "777" },
    );
    expect(container.textContent).not.toContain("777");
  });

  it("Compare the remaining carries radius_m", async () => {
    const live = [card(c, "2025-09-30T21:05:00Z", 3), card(a, "2025-09-25T23:42:00Z", 1)];
    mount(err(422, compareDeletedRefusalBody("Airport trip")), [a, b, c], live, {
      ...carry,
      radiusM: "200",
    });
    const link = await screen.findByRole("link", { name: "Compare the remaining 2" });
    expect(link.getAttribute("href")).toContain("radius_m=200");
  });
});
