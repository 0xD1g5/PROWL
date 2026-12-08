/**
 * `SaveQueryForm` -- name and save the URL's query, and the explicit duplicate-name Replace
 * (10.1-UI-SPEC § 14; D-261, D-262, R-10.1-8).
 *
 * `fetch` is stubbed and asserts method, path, Content-Type and JSON body. The default hide
 * list is written out as eleven literals rather than imported, so a change to it must be made
 * here too.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { QUERY_DEFAULT_HIDE } from "../format/queryState.ts";
import { SaveQueryForm } from "./SaveQueryForm.tsx";
import type { SaveQueryFormProps } from "./SaveQueryForm.tsx";

const Q = '{"v":1,"match":"all","groups":[]}';
const ELEVEN = [
  "kismet_type",
  "mobile",
  "span_m",
  "bssid",
  "vendor",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "pmf",
  "first_seen",
  "last_seen",
];

interface Reply {
  status: number;
  body?: unknown;
}

function stubFetch(handler: (method: string, path: string) => Reply) {
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    const r = handler(init?.method ?? "GET", path);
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

function bodyOf(call: unknown[]): unknown {
  return JSON.parse((call[1] as RequestInit).body as string);
}

function mount(over: Partial<SaveQueryFormProps> = {}) {
  const props: SaveQueryFormProps = {
    q: Q,
    view: { hide: ELEVEN, sort: "essid", dir: "asc" },
    initialName: "",
    onSaved: vi.fn(),
    onClose: vi.fn(),
    ...over,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <SaveQueryForm {...props} />
    </QueryClientProvider>,
  );
  return props;
}

const nameInput = () => screen.getByLabelText("Name") as HTMLInputElement;

function save(name: string) {
  fireEvent.change(nameInput(), { target: { value: name } });
  fireEvent.click(screen.getByRole("button", { name: "Save named query" }));
}

function duplicate(extra: Record<string, unknown>): Reply {
  return {
    status: 422,
    body: { error: "a saved query with that name exists", tier: 2, operand: "name", ...extra },
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("SaveQueryForm: the form", () => {
  it("renders a labelled Name input, prefilled, focused, and the two buttons", () => {
    mount({ initialName: "Drive notes" });
    expect(nameInput().value).toBe("Drive notes");
    expect(nameInput().getAttribute("maxlength")).toBeNull();
    expect(document.activeElement).toBe(nameInput());
    const submit = screen.getByRole("button", { name: "Save named query" });
    expect(submit.getAttribute("type")).toBe("submit");
    expect(screen.getByRole("button", { name: "Close without saving" })).toBeTruthy();
  });

  it("closes on Close without saving and on Escape, saving nothing", () => {
    const mock = stubFetch(() => ({ status: 201, body: {} }));
    const props = mount();
    fireEvent.click(screen.getByRole("button", { name: "Close without saving" }));
    expect(props.onClose).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(nameInput(), { key: "Escape" });
    expect(props.onClose).toHaveBeenCalledTimes(2);
    expect(mock).not.toHaveBeenCalled();
    expect(props.onSaved).not.toHaveBeenCalled();
  });
});

describe("SaveQueryForm: saving", () => {
  it("posts the name as typed with q and the view, then reports the name", async () => {
    const mock = stubFetch(() => ({ status: 201, body: { id: 4, name: "  Spaced  " } }));
    const props = mount();
    save("  Spaced  ");
    await waitFor(() => expect(props.onSaved).toHaveBeenCalledWith("  Spaced  "));

    expect(mock).toHaveBeenCalledTimes(1);
    const call = mock.mock.calls[0];
    expect(call[0]).toBe("/saved-queries");
    expect((call[1] as RequestInit).method).toBe("POST");
    expect((call[1] as RequestInit).headers).toMatchObject({
      "Content-Type": "application/json",
    });
    expect(bodyOf(call)).toEqual({
      name: "  Spaced  ",
      query: Q,
      view: { hide: ELEVEN, sort: "essid", dir: "asc" },
    });
  });

  it("sends an empty hide as [] and the default hide as the eleven ids, never omitted", async () => {
    const mock = stubFetch(() => ({ status: 201, body: { id: 4, name: "n" } }));
    const props = mount({ view: { hide: [], sort: "best_power", dir: "desc" } });
    save("n");
    await waitFor(() => expect(props.onSaved).toHaveBeenCalled());
    expect((bodyOf(mock.mock.calls[0]) as { view: { hide: string[] } }).view.hide).toEqual([]);

    const mock2 = stubFetch(() => ({ status: 201, body: { id: 5, name: "n" } }));
    const props2 = mount({ view: { hide: QUERY_DEFAULT_HIDE as string[], sort: "x", dir: "asc" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save named query" })[1]);
    await waitFor(() => expect(props2.onSaved).toHaveBeenCalled());
    expect((bodyOf(mock2.mock.calls[0]) as { view: { hide: string[] } }).view.hide).toEqual(ELEVEN);
  });
});

describe("SaveQueryForm: a duplicate name", () => {
  it("shows the server text, the overwrite sentence and a danger Replace for the stored name", async () => {
    stubFetch(() => duplicate({ existing_id: 7, existing_name: "Straße" }));
    mount();
    save("strasse");
    expect(await screen.findByText("a saved query with that name exists")).toBeTruthy();
    expect(
      screen.getByText(
        "A saved query already has this name. Replacing it swaps in this query and its columns; the previous query cannot be recovered.",
      ),
    ).toBeTruthy();
    const replace = screen.getByRole("button", { name: 'Replace "Straße"' });
    expect(replace.className).toContain("btn--danger");
    expect(screen.getByRole("button", { name: "Keep existing query" })).toBeTruthy();
  });

  it("Replace issues PUT to the id the server named, with the same q and view", async () => {
    const mock = stubFetch((method) =>
      method === "POST"
        ? duplicate({ existing_id: 7, existing_name: "Straße" })
        : { status: 200, body: { id: 7, name: "Straße" } },
    );
    const props = mount();
    save("strasse");
    fireEvent.click(await screen.findByRole("button", { name: 'Replace "Straße"' }));
    await waitFor(() => expect(props.onSaved).toHaveBeenCalledWith("Straße"));

    const put = mock.mock.calls.find((c) => (c[1] as RequestInit).method === "PUT");
    expect(put?.[0]).toBe("/saved-queries/7");
    expect((put?.[1] as RequestInit).headers).toMatchObject({
      "Content-Type": "application/json",
    });
    expect(bodyOf(put as unknown[])).toEqual({
      query: Q,
      view: { hide: ELEVEN, sort: "essid", dir: "asc" },
    });
  });

  it("renders the text and NO Replace when the refusal carries no existing_id", async () => {
    stubFetch(() => duplicate({ existing_name: "Straße" }));
    mount();
    save("strasse");
    expect(await screen.findByText("a saved query with that name exists")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
    expect(screen.queryByText(/already has this name/)).toBeNull();
  });

  it("renders any other refusal verbatim with no Replace", async () => {
    stubFetch(() => ({ status: 422, body: { error: "name is too long", tier: 2, operand: "name" } }));
    mount();
    save("x");
    expect(await screen.findByText("name is too long")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
  });

  it("Keep existing query removes the overwrite line, changes nothing, and focuses the input", async () => {
    const mock = stubFetch(() => duplicate({ existing_id: 7, existing_name: "Straße" }));
    mount();
    save("strasse");
    fireEvent.click(await screen.findByRole("button", { name: "Keep existing query" }));
    expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
    expect(screen.queryByTestId("save-overwrite")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(nameInput()));
    expect(mock.mock.calls.every((c) => (c[1] as RequestInit).method === "POST")).toBe(true);
  });

  it("Escape on the overwrite line keeps the existing query and does not close the form", async () => {
    stubFetch(() => duplicate({ existing_id: 7, existing_name: "Straße" }));
    const props = mount();
    save("strasse");
    await screen.findByRole("button", { name: 'Replace "Straße"' });
    fireEvent.keyDown(nameInput(), { key: "Escape" });
    expect(screen.queryByTestId("save-overwrite")).toBeNull();
    expect(props.onClose).not.toHaveBeenCalled();
    await waitFor(() => expect(document.activeElement).toBe(nameInput()));
  });

  it("renders an HTML-shaped stored name literally inside the Replace label", async () => {
    stubFetch(() => duplicate({ existing_id: 7, existing_name: "<b>bold</b>" }));
    mount();
    save("x");
    const replace = await screen.findByRole("button", { name: 'Replace "<b>bold</b>"' });
    expect(replace.textContent).toBe('Replace "<b>bold</b>"');
    expect(replace.querySelector("b")).toBeNull();
  });
});
