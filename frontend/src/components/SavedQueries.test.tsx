/**
 * `SavedQueries` -- the inline saved-query panel (10.1-UI-SPEC § 13; D-261, R-10.1-12).
 *
 * `fetch` is stubbed and a real `QueryClient` drives the real rename and delete hooks, so
 * every claim about a REQUEST is read from the calls the stub received. Every expected
 * string is written out as a literal. The HTML-shaped name is a `<b>` tag: it must render
 * as its own characters and create no element.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client.ts";
import type { SavedQuerySummary } from "../api/types.ts";
import { SavedQueries } from "./SavedQueries.tsx";
import type { SavedQueriesProps } from "./SavedQueries.tsx";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";

const ENTRIES: SavedQuerySummary[] = [
  { id: 3, name: "Open networks", updated_utc: "2026-10-03T13:12:00Z" },
  { id: 2, name: "Strasse", updated_utc: "2026-10-02T08:00:00Z" },
  { id: 1, name: "Old one", updated_utc: "2026-09-01T08:00:00Z" },
];

interface Reply {
  status: number;
  body?: unknown;
}

function stubFetch(handler: (method: string, path: string, body: unknown) => Reply) {
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    const r = handler(method, path, body);
    return {
      ok: r.status >= 200 && r.status < 300,
      status: r.status,
      json: async () => r.body,
      text: async () => (r.body === undefined ? "" : JSON.stringify(r.body)),
    };
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function mount(over: Partial<SavedQueriesProps> = {}) {
  const props: SavedQueriesProps = {
    id: "saved-queries-panel",
    open: true,
    entries: ENTRIES,
    isPending: false,
    error: null,
    onRetry: vi.fn(),
    onOpen: vi.fn(),
    onEmptied: vi.fn(),
    ...over,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <SavedQueries {...props} />
    </QueryClientProvider>,
  );
  return { props, ...view };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("SavedQueries: the list", () => {
  it("renders nothing when closed", () => {
    mount({ open: false });
    expect(screen.queryByTestId("saved-queries-panel")).toBeNull();
  });

  it("renders the rows in the given order with name, title, local time and named actions", () => {
    mount();
    const rows = screen.getAllByTestId("saved-row");
    expect(rows).toHaveLength(3);
    const names = rows.map((r) => within(r).getAllByRole("button")[0].textContent);
    expect(names).toEqual(["Open networks", "Strasse", "Old one"]);

    const first = rows[0];
    const nameButton = within(first).getByRole("button", { name: "Open networks" });
    expect(nameButton.getAttribute("title")).toBe("Open networks");
    expect(first.textContent).toContain(
      `Updated ${utcIsoToLocalDisplay("2026-10-03T13:12:00Z")}`,
    );
    expect(within(first).getByRole("button", { name: 'Rename saved query "Open networks"' }).textContent).toBe("Rename");
    expect(within(first).getByRole("button", { name: 'Delete saved query "Open networks"' }).textContent).toBe("Delete");
  });

  it("renders the one muted line and no action for an empty list", () => {
    mount({ entries: [] });
    expect(
      screen.getByText("No saved queries yet. Run a query, then select Save query to keep it here."),
    ).toBeTruthy();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });

  it("renders the refusal with a retry when the list read is refused", () => {
    const onRetry = vi.fn();
    mount({
      entries: undefined,
      error: new ApiError(500, { error: "list exploded", tier: 2 }, ""),
      onRetry,
    });
    expect(screen.getByText("list exploded")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("shows neither the empty line nor rows while the first read is pending", () => {
    mount({ entries: undefined, isPending: true });
    expect(screen.getByTestId("saved-queries-panel")).toBeTruthy();
    expect(screen.queryByText(/No saved queries yet/)).toBeNull();
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });

  it("calls onOpen with the id when a name is clicked", () => {
    const { props } = mount();
    fireEvent.click(screen.getByRole("button", { name: "Strasse" }));
    expect(props.onOpen).toHaveBeenCalledWith(2);
  });

  it("renders an HTML-shaped name literally everywhere it appears", () => {
    const evil = "<b>bold</b>";
    const { container } = mount({
      entries: [{ id: 9, name: evil, updated_utc: "2026-10-03T13:12:00Z" }],
    });
    expect(screen.getByRole("button", { name: evil }).textContent).toBe(evil);
    expect(screen.getByRole("button", { name: `Rename saved query "${evil}"` })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: `Delete saved query "${evil}"` }));
    expect(screen.getByText(`Delete "${evil}"? This cannot be undone.`)).toBeTruthy();
    expect(container.querySelector("b")).toBeNull();
  });
});

describe("SavedQueries: rename", () => {
  it("turns the row into a labelled, prefilled, focused, fully selected input", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Strasse"' }));
    const input = screen.getByLabelText("New name") as HTMLInputElement;
    expect(input.value).toBe("Strasse");
    await waitFor(() => expect(document.activeElement).toBe(input));
    expect(input.selectionStart).toBe(0);
    expect(input.selectionEnd).toBe("Strasse".length);
    expect(screen.getByRole("button", { name: "Save name" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Keep current name" })).toBeTruthy();
  });

  it("saves on Enter through PATCH with the name exactly as typed", async () => {
    const mock = stubFetch(() => ({ status: 200, body: { id: 2, name: "  New  " } }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Strasse"' }));
    const input = screen.getByLabelText("New name") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "  New  " } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    await waitFor(() => expect(screen.queryByLabelText("New name")).toBeNull());
    const call = mock.mock.calls.find((c) => (c[1] as RequestInit).method === "PATCH");
    expect(call?.[0]).toBe("/saved-queries/2");
    expect(JSON.parse((call?.[1] as RequestInit).body as string)).toEqual({ name: "  New  " });
    expect((call?.[1] as RequestInit).headers).toMatchObject({
      "Content-Type": "application/json",
    });
  });

  it("restores the row and focuses Rename on Escape, sending nothing", async () => {
    const mock = stubFetch(() => ({ status: 200, body: {} }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Strasse"' }));
    fireEvent.keyDown(screen.getByLabelText("New name"), { key: "Escape" });
    expect(screen.queryByLabelText("New name")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(
      screen.getByRole("button", { name: 'Rename saved query "Strasse"' }),
    ));
    expect(mock).not.toHaveBeenCalled();
  });

  it("restores the row and focuses Rename on Keep current name", async () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Old one"' }));
    fireEvent.click(screen.getByRole("button", { name: "Keep current name" }));
    expect(screen.queryByLabelText("New name")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(
      screen.getByRole("button", { name: 'Rename saved query "Old one"' }),
    ));
  });

  it("shows a 422 verbatim under the row and keeps the input", async () => {
    stubFetch(() => ({
      status: 422,
      body: { error: "that name is taken", tier: 2, operand: "name" },
    }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Strasse"' }));
    fireEvent.submit(screen.getByLabelText("New name").closest("form") as HTMLFormElement);
    expect(await screen.findByText("that name is taken")).toBeTruthy();
    expect(screen.getByLabelText("New name")).toBeTruthy();
  });

  it("keeps one row in a non-default state at a time", () => {
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Rename saved query "Strasse"' }));
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Old one"' }));
    expect(screen.queryByLabelText("New name")).toBeNull();
    expect(screen.getByText('Delete "Old one"? This cannot be undone.')).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /^Rename saved query/ })).toHaveLength(2);
  });
});

describe("SavedQueries: delete", () => {
  it("asks first, with the danger button and Keep query focused", async () => {
    const mock = stubFetch(() => ({ status: 204 }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Strasse"' }));
    expect(screen.getByText('Delete "Strasse"? This cannot be undone.')).toBeTruthy();
    const danger = screen.getByRole("button", { name: "Delete query" });
    expect(danger.className).toContain("btn--danger");
    const keep = screen.getByRole("button", { name: "Keep query" });
    await waitFor(() => expect(document.activeElement).toBe(keep));
    expect(document.activeElement).not.toBe(danger);
    expect(mock).not.toHaveBeenCalled();
  });

  it("keeps the entry on Escape and on Keep query, sending nothing", async () => {
    const mock = stubFetch(() => ({ status: 204 }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Strasse"' }));
    fireEvent.keyDown(screen.getByRole("button", { name: "Keep query" }), { key: "Escape" });
    expect(screen.queryByRole("button", { name: "Delete query" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(
      screen.getByRole("button", { name: 'Delete saved query "Strasse"' }),
    ));

    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Strasse"' }));
    fireEvent.click(screen.getByRole("button", { name: "Keep query" }));
    expect(screen.queryByRole("button", { name: "Delete query" })).toBeNull();
    expect(screen.getByRole("button", { name: "Strasse" })).toBeTruthy();
    expect(mock).not.toHaveBeenCalled();
  });

  it("deletes through DELETE, announces it, removes the row and focuses the next name", async () => {
    const mock = stubFetch(() => ({ status: 204 }));
    const { props } = mount();
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Strasse"' }));
    fireEvent.click(screen.getByRole("button", { name: "Delete query" }));

    await waitFor(() => expect(screen.queryByRole("button", { name: "Strasse" })).toBeNull());
    const call = mock.mock.calls.find((c) => (c[1] as RequestInit).method === "DELETE");
    expect(call?.[0]).toBe("/saved-queries/2");
    expect(screen.getByRole("status").textContent).toBe('Deleted "Strasse".');
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Old one" })));
    expect(props.onEmptied).not.toHaveBeenCalled();
  });

  it("focuses the previous name when the last row is deleted", async () => {
    stubFetch(() => ({ status: 204 }));
    mount();
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Old one"' }));
    fireEvent.click(screen.getByRole("button", { name: "Delete query" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Old one" })).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Strasse" })));
  });

  it("shows an entry the server issues under a deleted id once a new list arrives (review CR-01)", async () => {
    stubFetch(() => ({ status: 204 }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const props: SavedQueriesProps = {
      id: "saved-queries-panel",
      open: true,
      entries: ENTRIES,
      isPending: false,
      error: null,
      onRetry: vi.fn(),
      onOpen: vi.fn(),
      onEmptied: vi.fn(),
    };
    const view = render(
      <QueryClientProvider client={client}>
        <SavedQueries {...props} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Open networks"' }));
    fireEvent.click(screen.getByRole("button", { name: "Delete query" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Open networks" })).toBeNull(),
    );
    const next: SavedQuerySummary[] = [
      { id: 3, name: "Newer entry", updated_utc: "2026-10-04T08:00:00Z" },
      ENTRIES[1],
      ENTRIES[2],
    ];
    view.rerender(
      <QueryClientProvider client={client}>
        <SavedQueries {...props} entries={next} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: "Newer entry" })).toBeTruthy();
    expect(screen.getAllByTestId("saved-row")).toHaveLength(3);
  });

  it("calls onEmptied and shows the empty line when none remain", async () => {
    stubFetch(() => ({ status: 204 }));
    const { props } = mount({
      entries: [{ id: 5, name: "Only", updated_utc: "2026-10-03T13:12:00Z" }],
    });
    fireEvent.click(screen.getByRole("button", { name: 'Delete saved query "Only"' }));
    fireEvent.click(screen.getByRole("button", { name: "Delete query" }));
    await waitFor(() => expect(props.onEmptied).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("status").textContent).toBe('Deleted "Only".');
    expect(screen.getByText(/No saved queries yet/)).toBeTruthy();
  });
});
