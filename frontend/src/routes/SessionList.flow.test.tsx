/**
 * `SessionList` select mode, delete and rename flows -- plan 17-17.
 *
 * The sibling `SessionList.test.tsx` mocks the query module, which cannot drive a real
 * delete. This file runs the REAL hooks under a QueryClient against a stateful `fetch`
 * stub, so a card leaving the page is the refetch's doing and nothing else's.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SessionCard as SessionCardData } from "../api/types.ts";
import { cardHappy, cardNoMeta, summaryRef } from "../test/fixtures.ts";
import { SessionList } from "./SessionList.tsx";

const A: SessionCardData = { ...cardHappy, session_id: 1, session_key: "key-a", name: "Alpha" };
const B: SessionCardData = { ...cardNoMeta, session_id: 2, session_key: "key-b", name: "Bravo" };
const C: SessionCardData = {
  ...cardNoMeta,
  session_id: 3,
  session_key: "key-c",
  name: "Charlie",
  ingested_utc: "2026-09-28T16:00:00+00:00",
};
// Sorted newest first by sortKey: C, B, A.

function stub(initial: SessionCardData[], opts: { impact?: "pending" } = {}) {
  let rows = [...initial];
  const paths: string[] = [];
  const mock = vi.fn((path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    paths.push(`${method} ${path}`);
    const reply = (status: number, body?: unknown) =>
      Promise.resolve({
        ok: status < 300,
        status,
        json: async () => body,
        text: async () => (body === undefined ? "" : JSON.stringify(body)),
      });
    if (method === "GET" && path.endsWith("/summary")) return reply(200, summaryRef);
    if (method === "GET" && path.endsWith("/sessions")) return reply(200, rows);
    if (method === "POST" && path.endsWith("/sessions/impact")) {
      if (opts.impact === "pending") return new Promise(() => {});
      const sent = JSON.parse(String(init?.body)).sessions as { id: number; session_key: string }[];
      return reply(200, {
        sessions: sent.map((s) => ({
          session_id: s.id,
          session_key: s.session_key,
          display_name: rows.find((r) => r.session_id === s.id)?.name ?? "",
        })),
        networks: { total: 10, removed: 5, kept: 5 },
        clients: { total: 4, removed: 2, kept: 2 },
        references: { reports: [], saved_queries: [] },
        snapshots_kept: 5,
      });
    }
    if (method === "POST" && path.endsWith("/sessions/delete")) {
      const sent = JSON.parse(String(init?.body)).sessions as { id: number; session_key: string }[];
      const deleted = sent.map((s) => ({
        session_id: s.id,
        session_key: s.session_key,
        display_name: rows.find((r) => r.session_id === s.id)?.name ?? "",
      }));
      rows = rows.filter((r) => !sent.some((s) => s.id === r.session_id));
      return reply(200, { deleted, snapshot: "snap", snapshots_kept: 5 });
    }
    if (method === "PATCH" && /\/sessions\/\d+$/.test(path)) {
      const id = Number(path.split("/").pop());
      const label = JSON.parse(String(init?.body)).label as string;
      rows = rows.map((r) =>
        r.session_id === id
          ? { ...r, session_label: label === "" ? null : label, name: label === "" ? r.session_key : label }
          : r,
      );
      const row = rows.find((r) => r.session_id === id)!;
      return reply(200, {
        session_id: id,
        session_key: row.session_key,
        name: row.name,
        session_label: row.session_label,
      });
    }
    return reply(404);
  });
  vi.stubGlobal("fetch", mock);
  return {
    paths,
    mock,
    drop: (id: number) => {
      rows = rows.filter((r) => r.session_id !== id);
    },
    replace: (next: SessionCardData[]) => {
      rows = [...next];
    },
  };
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SessionList />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { client, ...view };
}

/** Click a dialog's confirm button once the impact has arrived and enabled it. */
async function confirm(name: string) {
  const button = (await screen.findByRole("button", { name })) as HTMLButtonElement;
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
}

const names = () =>
  screen.queryAllByRole("heading", { level: 3 }).map((h) => h.textContent);
const hiddenStatus = () => screen.getByTestId("session-list-status").textContent;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("SessionList select mode", () => {
  it("shows Select only when sessions exist", async () => {
    stub([]);
    mount();
    await screen.findByText("No sessions yet");
    expect(screen.queryByRole("button", { name: "Select" })).toBeNull();
  });

  it("Select focuses the first checkbox, selects nothing; toggling shows the count", async () => {
    stub([A, B, C]);
    mount();
    await screen.findByText("Charlie");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes).toHaveLength(3);
    await waitFor(() => expect(document.activeElement).toBe(boxes[0]));
    expect(screen.getByText("0 selected")).not.toBeNull();
    fireEvent.click(boxes[0]);
    fireEvent.click(boxes[2]);
    expect(screen.getByText("2 selected")).not.toBeNull();
  });

  it("Delete… opens one dialog listing the selection in list order", async () => {
    stub([A, B, C]);
    mount();
    await screen.findByText("Charlie");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    const boxes = screen.getAllByRole("checkbox");
    fireEvent.click(boxes[2]);
    fireEvent.click(boxes[0]);
    fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Delete 2 sessions?");
    const list = document.querySelector(".delete-dialog__list") as HTMLElement;
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Charlie",
      "Alpha",
    ]);
  });

  it("Cancel and Escape leave select mode and focus Select", async () => {
    stub([A, B]);
    mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Select" })));

    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(screen.getByText("0 selected")).not.toBeNull();
    fireEvent.keyDown(screen.getAllByRole("checkbox")[0], { key: "Escape" });
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Select" })));
  });

  it("a refetch that drops a selected id removes it from the selection", async () => {
    const s = stub([A, B]);
    const { client } = mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    expect(screen.getByText("2 selected")).not.toBeNull();
    // Another tab deletes Bravo; the next list no longer holds it.
    s.drop(B.session_id);
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["sessions"] });
    });
    await waitFor(() => expect(names()).toEqual(["Alpha"]));
    expect(screen.getByText("1 selected")).not.toBeNull();
  });
});

describe("SessionList delete and rename", () => {
  it("per-card Delete: dialog for one, card gone after confirm, status and focus on the neighbour", async () => {
    const s = stub([A, B, C]);
    mount();
    await screen.findByText("Charlie");
    expect(names()).toEqual(["Charlie", "Bravo", "Alpha"]);
    fireEvent.click(screen.getByRole("button", { name: 'Delete session "Bravo"' }));
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe('Delete "Bravo"?');
    await confirm("Delete 1 session");
    await waitFor(() => expect(names()).toEqual(["Charlie", "Alpha"]));
    expect(hiddenStatus()).toBe('Deleted "Bravo". A snapshot was kept.');
    expect(document.querySelector("dialog")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Alpha" })),
    );
    expect(s.paths.some((p) => p.startsWith("POST") && p.endsWith("/sessions/delete"))).toBe(true);
  });

  it("deleting the last card focuses the previous one", async () => {
    stub([A, B]);
    mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: 'Delete session "Alpha"' }));
    await confirm("Delete 1 session");
    await waitFor(() => expect(names()).toEqual(["Bravo"]));
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Bravo" })),
    );
  });

  it("deleting every session shows the empty state and focuses Upload session", async () => {
    stub([A]);
    mount();
    await screen.findByText("Alpha");
    fireEvent.click(screen.getByRole("button", { name: 'Delete session "Alpha"' }));
    await confirm("Delete 1 session");
    await screen.findByText("No sessions yet");
    await waitFor(() =>
      expect(document.activeElement).toBe(
        within(screen.getByTestId("empty-state")).getByRole("button", { name: "Upload session" }),
      ),
    );
  });

  it("batch delete: select mode off and the count status", async () => {
    stub([A, B, C]);
    mount();
    await screen.findByText("Charlie");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    await confirm("Delete 2 sessions");
    await waitFor(() => expect(names()).toEqual(["Alpha"]));
    expect(hiddenStatus()).toBe("Deleted 2 sessions. A snapshot was kept.");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Select" })).not.toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Alpha" })),
    );
  });

  it("closing the dialog with Cancel returns focus to the card's Delete", async () => {
    stub([A, B]);
    mount();
    await screen.findByText("Bravo");
    const del = screen.getByRole("button", { name: 'Delete session "Alpha"' });
    del.focus();
    fireEvent.click(del);
    fireEvent.click(within(document.querySelector("dialog") as HTMLElement).getByRole("button", { name: "Cancel" }));
    expect(document.querySelector("dialog")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(del));
  });

  it("closing a bar-opened dialog returns focus to Delete…", async () => {
    stub([A, B]);
    mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    const del = screen.getByRole("button", { name: "Delete…" });
    fireEvent.click(del);
    fireEvent.click(within(document.querySelector("dialog") as HTMLElement).getByRole("button", { name: "Cancel" }));
    expect(document.querySelector("dialog")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(del));
  });

  it("the dialog shows the retention from GET /summary while the impact is pending", async () => {
    stub([A, B], { impact: "pending" });
    mount();
    await screen.findByText("Bravo");
    await waitFor(() => expect(screen.queryByText("sessions")).toBeNull());
    // Let GET /summary settle before opening.
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: 'Delete session "Alpha"' }));
    expect(document.querySelector("dialog")?.textContent).toContain("the newest 5 are kept");
  });

  it("rename then clear sets the status line", async () => {
    stub([A]);
    mount();
    await screen.findByText("Alpha");
    fireEvent.click(screen.getByRole("button", { name: 'Rename session "Alpha"' }));
    fireEvent.change(screen.getByLabelText("Session label"), { target: { value: "Night run" } });
    fireEvent.click(screen.getByRole("button", { name: "Save label" }));
    await waitFor(() => expect(hiddenStatus()).toBe('Renamed to "Night run".'));
    await screen.findByRole("heading", { name: "Night run" });
    fireEvent.click(screen.getByRole("button", { name: 'Rename session "Night run"' }));
    fireEvent.change(screen.getByLabelText("Session label"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save label" }));
    await waitFor(() =>
      expect(hiddenStatus()).toBe("Label cleared. Showing the original name."),
    );
  });

  it("the status line exists from the first render", () => {
    stub([]);
    mount();
    expect(screen.getByTestId("session-list-status").getAttribute("role")).toBe("status");
  });

  it("phase gate: rename, select both, delete, empty state, API paths only", async () => {
    const s = stub([A, B]);
    mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: 'Rename session "Alpha"' }));
    fireEvent.change(screen.getByLabelText("Session label"), { target: { value: "Night run" } });
    fireEvent.click(screen.getByRole("button", { name: "Save label" }));
    await screen.findByRole("heading", { name: "Night run" });
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    for (const box of screen.getAllByRole("checkbox")) fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    await confirm("Delete 2 sessions");
    await screen.findByText("No sessions yet");
    expect(names()).toEqual([]);
    expect(window.location.pathname).toBe("/");
    for (const p of s.paths) {
      const path = p.split(" ")[1];
      expect(path.startsWith("/"), p).toBe(true);
      expect(/^\/(sessions|summary)/.test(path), p).toBe(true);
    }
  });
});

describe("card identity (WR-07)", () => {
  it("a reused id remounts the card: the open rename draft is gone and no PATCH is sent", async () => {
    const s = stub([A, B]);
    const { client } = mount();
    await screen.findByText("Bravo");
    fireEvent.click(screen.getByRole("button", { name: 'Rename session "Bravo"' }));
    fireEvent.change(screen.getByLabelText("Session label"), { target: { value: "typed for bravo" } });
    expect((screen.getByLabelText("Session label") as HTMLInputElement).value).toBe("typed for bravo");

    s.replace([A, { ...B, session_key: "key-reused", name: "Delta reused" }]);
    await act(async () => {
      await client.invalidateQueries({ queryKey: ["sessions"] });
    });
    await screen.findByText("Delta reused");

    expect(screen.queryByDisplayValue("typed for bravo")).toBeNull();
    expect(screen.queryByLabelText("Session label")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save label" })).toBeNull();
    expect(s.paths).not.toContain("PATCH /sessions/2");
  });
});

describe("SessionList Compare… navigation (D-454, D-455, D-483)", () => {
  function Where() {
    const loc = useLocation();
    return <p data-testid="where">{`${loc.pathname}${loc.search}`}</p>;
  }

  function mountRouted() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/compare" element={<Where />} />
            <Route path="*" element={<SessionList />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  const mk = (id: number, key: string, name: string, start: string | null): SessionCardData => ({
    ...cardHappy,
    session_id: id,
    session_key: key,
    name,
    start_utc: start,
    ingested_utc: `2026-09-28T1${id}:00:00+00:00`,
  });

  async function pick(names: string[]) {
    await screen.findByText(names[0]);
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    for (const n of names) {
      const card = screen.getByText(n).closest("article") as HTMLElement;
      fireEvent.click(within(card).getByRole("checkbox"));
    }
    fireEvent.click(screen.getByRole("button", { name: "Compare…" }));
  }

  it("orders keys by start_utc ascending, with no id and no baseline", async () => {
    stub([
      mk(1, "k-late", "Late", "2025-09-20T00:00:00+00:00"),
      mk(2, "k-early", "Early", "2025-09-10T00:00:00+00:00"),
      mk(3, "k-mid", "Mid", "2025-09-15T00:00:00+00:00"),
    ]);
    mountRouted();
    await pick(["Late", "Early", "Mid"]);
    expect((await screen.findByTestId("where")).textContent).toBe(
      "/compare?k=k-early&k=k-mid&k=k-late",
    );
  });

  it("breaks identical start_utc ties by session_key", async () => {
    const t = "2025-09-10T00:00:00+00:00";
    stub([mk(1, "k-b", "Bee", t), mk(2, "k-a", "Aye", t)]);
    mountRouted();
    await pick(["Bee", "Aye"]);
    expect((await screen.findByTestId("where")).textContent).toBe("/compare?k=k-a&k=k-b");
  });

  it("does not filter a null start_utc; it sorts last", async () => {
    stub([mk(1, "k-null", "Nul", null), mk(2, "k-ok", "Okay", "2025-09-10T00:00:00+00:00")]);
    mountRouted();
    await pick(["Nul", "Okay"]);
    expect((await screen.findByTestId("where")).textContent).toBe("/compare?k=k-ok&k=k-null");
  });

  it("does nothing with one card selected", async () => {
    stub([mk(1, "k-a", "Aye", "2025-09-10T00:00:00+00:00"), mk(2, "k-b", "Bee", null)]);
    mountRouted();
    await pick(["Aye"]);
    expect(screen.queryByTestId("where")).toBeNull();
    expect(screen.getByText("1 selected")).not.toBeNull();
  });
});
