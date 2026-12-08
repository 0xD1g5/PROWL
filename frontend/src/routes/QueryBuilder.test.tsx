/**
 * The `/query` route: URL state, the draft builder, Run / Clear, refusal marking, export.
 *
 * `fetch` is stubbed and a real `QueryClient` drives the real hooks, so every claim about a
 * REQUEST is read from the calls the stub received. A `LocationProbe` publishes the router's
 * search string and navigation type, because a pushed write and a replaced one look the same
 * from the page. Test MAC addresses are built from fragments at runtime.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { QueryFields, QueryPage, QueryRow } from "../api/types.ts";
import {
  CLEAR_QUERY,
  EDITED_NOTICE,
  EXPORTING,
  EXPORT_CSV,
  NO_QUERY_BODY,
  NO_QUERY_HEADING,
  NOT_A_FIELD,
  REFUSED_MARK,
  RUN_QUERY,
  SAVE_QUERY,
  SERVER_500_PARAGRAPH,
  exportDone,
  groupLimitReason,
  savedQueriesLabel,
} from "../format/query.ts";
import { selectorOption } from "../format/posture.ts";
import { parseDraftLenient } from "../format/queryState.ts";
import { rowNamed } from "../test/fixtures.ts";
import { QueryBuilder } from "./QueryBuilder.tsx";
import builderCss from "./QueryBuilder.css?raw";

declare const process: { env: Record<string, string | undefined> };

/* ------------------------------------------------------------------ fixtures */

const NUM_OPS = ["eq", "ne", "lt", "le", "gt", "ge", "between", "no_reading"];
const TEXT_OPS = ["is", "is_not", "contains", "starts_with", "is_empty", "is_not_empty"];
const ENUM_OPS = ["is", "is_not", "any_of"];

const SESSION_CARD = { name: "Drive A", local_start: "2025-09-16T19:42:00-04:00" };

function fieldsFixture(over: Partial<QueryFields["limits"]> = {}): QueryFields {
  return {
    version: 1,
    fields: [
      { key: "ssid", type: "text", ops: TEXT_OPS, values: null },
      { key: "power", type: "number", ops: NUM_OPS, values: null },
      { key: "band", type: "enum", ops: ENUM_OPS, values: ["2.4", "5", "unknown"] },
      { key: "session", type: "enum", ops: ENUM_OPS, values: null },
      { key: "hidden", type: "boolean", ops: ["is_true", "is_false"], values: null },
      { key: "first_seen", type: "time", ops: ["before", "after", "between"], values: null },
    ],
    sessions: [{ session_key: "key-a", ...SESSION_CARD }],
    state_names: {},
    limits: {
      max_groups: 2,
      max_conditions: 4,
      max_value_chars: 200,
      max_query_bytes: 4000,
      max_name_chars: 80,
      ...over,
    },
    columns: [
      { id: "essid", sortable: true },
      { id: "session", sortable: true },
      { id: "best_power", sortable: true },
      { id: "channel", sortable: true },
    ],
    sort_keys: ["essid", "session", "best_power", "channel"],
    default_sort: "best_power",
    default_dir: "desc",
    deleted_sessions: [],
  };
}

function mac(i: number): string {
  return ["a4", "2b", "b0", "00", "00", i.toString(16).padStart(2, "0")].join(":");
}

function pageOf(n: number, total: number, scopeTotal = 3706): QueryPage {
  const rows: QueryRow[] = Array.from({ length: n }, (_, i) => ({
    ...rowNamed,
    bssid: mac(i),
    essid: `net-${i}`,
    session_id: 1,
    session_key: "key-a",
    session_name: "Drive A",
  }));
  return { rows, total, scope_total: scopeTotal, limit: 50, offset: 0, disclosure: null };
}

/** A tree whose conditions are given as `[field, op, value?]` triples, one list per group. */
function treeOf(groups: [string, string, unknown?][][], match = "all"): string {
  return JSON.stringify({
    v: 1,
    match,
    groups: groups.map((g) => ({
      match: "all",
      conditions: g.map(([field, op, value]) =>
        value === undefined ? { field, op } : { field, op, value },
      ),
    })),
  });
}

/* --------------------------------------------------------------------- stub */

interface Reply {
  status: number;
  body: unknown;
}

function reply({ status, body }: Reply) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

interface Stub {
  fields?: () => Promise<Reply> | Reply;
  query?: (search: URLSearchParams) => Reply;
  exported?: (search: URLSearchParams) => Reply | { csv: string; filename: string };
  saved?: (method: string, path: string, body: unknown) => Reply;
}

function stubFetch(stub: Stub = {}) {
  const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => {
    if (path.startsWith("/saved-queries")) {
      const body = typeof _init?.body === "string" ? JSON.parse(_init.body) : undefined;
      return reply(stub.saved?.(_init?.method ?? "GET", path, body) ?? { status: 200, body: [] });
    }
    if (path === "/query/fields") {
      const r = stub.fields ? await stub.fields() : { status: 200, body: fieldsFixture() };
      return reply(r);
    }
    if (path.startsWith("/query/export")) {
      const search = new URLSearchParams(path.split("?")[1] ?? "");
      const r = stub.exported?.(search) ?? { csv: "a,b\n", filename: "query-2026-10-03.csv" };
      if ("csv" in r) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => `attachment; filename="${r.filename}"` },
          blob: async () => new Blob([r.csv]),
          text: async () => r.csv,
        };
      }
      return reply(r);
    }
    if (path.startsWith("/query?")) {
      const search = new URLSearchParams(path.split("?")[1]);
      return reply(stub.query?.(search) ?? { status: 200, body: pageOf(3, 3) });
    }
    return reply({ status: 404, body: { error: `unplanned request ${path}`, tier: 2 } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function resultsRequests(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls.map((c) => c[0]).filter((p) => p.startsWith("/query?"));
}

function fieldRequests(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls.map((c) => c[0]).filter((p) => p === "/query/fields");
}

function exportRequests(fetchMock: ReturnType<typeof stubFetch>): string[] {
  return fetchMock.mock.calls.map((c) => c[0]).filter((p) => p.startsWith("/query/export"));
}

/* ------------------------------------------------------------------ harness */

function LocationProbe() {
  const location = useLocation();
  const navigationType = useNavigationType();
  const navigate = useNavigate();
  return (
    <>
      <span data-testid="url-search">{location.search}</span>
      <span data-testid="url-navtype">{navigationType}</span>
      <button type="button" data-testid="history-back" onClick={() => navigate(-1)}>
        Back
      </button>
    </>
  );
}

function renderQuery(url = "/app/query") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return Object.assign(
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter basename="/app" initialEntries={[url]}>
          <LocationProbe />
          <Routes>
            <Route path="/query" element={<QueryBuilder />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
    { queryClient },
  );
}

const search = () => screen.getByTestId("url-search").textContent ?? "";
const navtype = () => screen.getByTestId("url-navtype").textContent ?? "";
const urlParams = () => new URLSearchParams(search());

function runButton(): HTMLElement {
  return screen.getByRole("button", { name: RUN_QUERY });
}

async function ready(url?: string, stub?: Stub) {
  const fetchMock = stubFetch(stub);
  const view = renderQuery(url);
  await screen.findByRole("button", { name: RUN_QUERY });
  return { fetchMock, ...view };
}

const fieldSelects = () => screen.getAllByRole("combobox", { name: "Field" }) as HTMLSelectElement[];

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/* ------------------------------------------------------------------ Task 1 */

describe("QueryBuilder: the empty route", () => {
  it("with no q reads /query/fields once, sends no results request, shows the empty builder", async () => {
    const { fetchMock } = await ready();
    expect(fieldRequests(fetchMock)).toHaveLength(1);
    expect(resultsRequests(fetchMock)).toHaveLength(0);

    expect(fieldSelects()).toHaveLength(1);
    expect(fieldSelects()[0].value).toBe("");
    expect(screen.queryByRole("button", { name: /^Remove(?! group)/ })).toBeNull();

    const zero = screen.getByTestId("zero-no-query");
    expect(within(zero).getByText(NO_QUERY_HEADING)).toBeTruthy();
    expect(within(zero).getByText(NO_QUERY_BODY)).toBeTruthy();
    expect(within(zero).queryAllByRole("button")).toHaveLength(0);
    expect(runButton().className).toContain("btn--secondary");
    expect(screen.queryByTestId("query-edited")).toBeNull();
  });

  it("shows the labelled skeleton and no commands while the fields are pending", async () => {
    let release: (r: Reply) => void = () => undefined;
    const held = new Promise<Reply>((resolve) => {
      release = resolve;
    });
    stubFetch({ fields: () => held });
    renderQuery();
    expect(await screen.findByLabelText("Loading query fields")).toBeTruthy();
    expect(screen.queryByRole("button", { name: RUN_QUERY })).toBeNull();
    expect(screen.queryByTestId("zero-no-query")).toBeNull();

    await act(async () => {
      release({ status: 200, body: fieldsFixture() });
    });
    expect(await screen.findByRole("button", { name: RUN_QUERY })).toBeTruthy();
  });

  it("renders a refusal with a retry, and no results region, when the fields are refused", async () => {
    stubFetch({
      fields: () => ({ status: 500, body: { error: "fields exploded", tier: 2 } }),
    });
    renderQuery();
    expect(await screen.findByText("fields exploded")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByTestId("zero-no-query")).toBeNull();
    expect(screen.queryByRole("button", { name: RUN_QUERY })).toBeNull();
  });
});

describe("QueryBuilder: editing and running", () => {
  it("requests nothing on an edit; Run turns primary and the edited notice appears", async () => {
    const { fetchMock } = await ready();
    expect(runButton().className).toContain("btn--secondary");

    fireEvent.change(fieldSelects()[0], { target: { value: "ssid" } });
    const value = screen.getByRole("textbox", { name: "Value" });
    fireEvent.change(value, { target: { value: "cafe" } });

    expect(resultsRequests(fetchMock)).toHaveLength(0);
    expect(runButton().className).toContain("btn--primary");
    expect(runButton().className).not.toContain("btn--secondary");
    expect(screen.getByTestId("query-edited").textContent).toBe(EDITED_NOTICE);
  });

  it("Run pushes the URL with q and no page, requests once, and Back rebuilds the draft", async () => {
    const { fetchMock } = await ready();
    fireEvent.change(fieldSelects()[0], { target: { value: "ssid" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Value" }), {
      target: { value: "cafe" },
    });
    fireEvent.click(runButton());

    await waitFor(() => expect(resultsRequests(fetchMock)).toHaveLength(1));
    expect(navtype()).toBe("PUSH");
    const q = urlParams().get("q");
    expect(q).not.toBeNull();
    expect(JSON.parse(q as string).groups[0].conditions[0]).toEqual({
      field: "ssid",
      op: "is",
      value: "cafe",
    });
    expect(urlParams().has("page")).toBe(false);
    expect(runButton().className).toContain("btn--secondary");

    fireEvent.click(screen.getByTestId("history-back"));
    await waitFor(() => expect(navtype()).toBe("POP"));
    expect(urlParams().has("q")).toBe(false);
    await waitFor(() => expect(fieldSelects()[0].value).toBe(""));
    expect(screen.getByTestId("zero-no-query")).toBeTruthy();
  });

  it("Run on an unedited draft pushes the URL's own q, byte for byte (review WR-01)", async () => {
    const raw = JSON.stringify({
      v: 2,
      match: "all",
      extra: "x",
      groups: [{ match: "all", conditions: [{ field: "ssid", op: "is_empty", value: "stray" }] }],
    });
    const { fetchMock } = await ready(`/app/query?${new URLSearchParams({ q: raw, page: "3" })}`);
    await waitFor(() => expect(resultsRequests(fetchMock)).toHaveLength(1));
    expect(runButton().className).toContain("btn--secondary");
    fireEvent.click(runButton());
    await waitFor(() => expect(urlParams().has("page")).toBe(false));
    expect(navtype()).toBe("PUSH");
    expect(urlParams().get("q")).toBe(raw);
    await waitFor(() => expect(resultsRequests(fetchMock)).toHaveLength(2));
    for (const sent of resultsRequests(fetchMock)) {
      expect(new URLSearchParams(sent.split("?")[1]).get("q")).toBe(raw);
    }
  });

  it("submits on Enter in a text input, and a button inside the form never submits", async () => {
    const user = userEvent.setup();
    const { fetchMock } = await ready();
    fireEvent.change(fieldSelects()[0], { target: { value: "ssid" } });
    await user.click(screen.getByRole("textbox", { name: "Value" }));
    await user.keyboard("cafe{Enter}");
    await waitFor(() => expect(resultsRequests(fetchMock)).toHaveLength(1));

    const before = search();
    await user.click(screen.getByRole("button", { name: "Add condition" }));
    await user.click(screen.getByRole("button", { name: "Add group" }));
    expect(search()).toBe(before);
    expect(resultsRequests(fetchMock)).toHaveLength(1);
  });

  it("shows the top-level switch only with two or more groups and focuses a new group", async () => {
    await ready();
    expect(screen.queryByRole("group", { name: "Match across groups" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add group" }));
    expect(screen.getByRole("group", { name: "Match across groups" })).toBeTruthy();
    expect(fieldSelects()).toHaveLength(2);
    await waitFor(() => expect(document.activeElement).toBe(fieldSelects()[1]));
    expect(fieldSelects()[1].value).toBe("");
  });

  it("disables Add group at the server's group limit with a linked visible reason", async () => {
    await ready();
    const add = screen.getByRole("button", { name: "Add group" });
    fireEvent.click(add);
    const disabled = screen.getByRole("button", { name: "Add group" }) as HTMLButtonElement;
    expect(disabled.disabled).toBe(true);
    const reason = screen.getByText(groupLimitReason(2));
    expect(disabled.getAttribute("aria-describedby")).toBe(reason.id);
  });

  it("Clear query pushes /query keeping hide, sort, dir and size, and empties the builder", async () => {
    const q = treeOf([[["ssid", "is", "cafe"]]]);
    const url = `/app/query?${new URLSearchParams({
      q,
      sort: "essid",
      dir: "asc",
      size: "25",
      hide: "",
      page: "2",
    }).toString()}`;
    stubFetch();
    renderQuery(url);
    await screen.findByRole("button", { name: RUN_QUERY });
    await waitFor(() => expect(fieldSelects()[0].value).toBe("ssid"));

    fireEvent.click(screen.getAllByRole("button", { name: CLEAR_QUERY })[0]);
    await waitFor(() => expect(urlParams().has("q")).toBe(false));
    expect(navtype()).toBe("PUSH");
    expect(urlParams().has("page")).toBe(false);
    expect(urlParams().get("sort")).toBe("essid");
    expect(urlParams().get("dir")).toBe("asc");
    expect(urlParams().get("size")).toBe("25");
    expect(urlParams().get("hide")).toBe("");
    await waitFor(() => expect(fieldSelects()[0].value).toBe(""));
  });

  it("sort and page push, size replaces", async () => {
    const q = treeOf([[["ssid", "is", "cafe"]]]);
    const rows = pageOf(50, 120);
    const { fetchMock } = await ready(`/app/query?${new URLSearchParams({ q })}`, {
      query: () => ({ status: 200, body: rows }),
    });
    await screen.findByTestId("query-rows");

    fireEvent.click(screen.getByTestId("sort-essid"));
    await waitFor(() => expect(urlParams().get("sort")).toBe("essid"));
    expect(navtype()).toBe("PUSH");

    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    await waitFor(() => expect(urlParams().get("page")).toBe("2"));
    expect(navtype()).toBe("PUSH");

    fireEvent.change(screen.getByRole("combobox", { name: /Rows per page/ }), {
      target: { value: "100" },
    });
    await waitFor(() => expect(urlParams().get("size")).toBe("100"));
    expect(navtype()).toBe("REPLACE");
    expect(resultsRequests(fetchMock).length).toBeGreaterThan(1);
  });

  it("blocks Run with no request on a nonexistent local time and marks that input", async () => {
    const previous = process.env.TZ;
    process.env.TZ = "America/New_York";
    try {
      const { fetchMock } = await ready();
      fireEvent.change(fieldSelects()[0], { target: { value: "first_seen" } });
      const input = screen.getByLabelText("Value") as HTMLInputElement;
      fireEvent.change(input, { target: { value: "2026-03-08T02:30" } });
      fireEvent.click(runButton());

      await waitFor(() =>
        expect(screen.getByLabelText("Value").getAttribute("aria-invalid")).toBe("true"),
      );
      expect(resultsRequests(fetchMock)).toHaveLength(0);
      expect(urlParams().has("q")).toBe(false);
    } finally {
      process.env.TZ = previous;
    }
  });

  it("labels session values with selectorOption and values them with session_key", async () => {
    await ready();
    fireEvent.change(fieldSelects()[0], { target: { value: "session" } });
    const select = screen.getByRole("combobox", { name: "Value" });
    const option = within(select).getByRole("option", {
      name: selectorOption(SESSION_CARD),
    }) as HTMLOptionElement;
    expect(option.value).toBe("key-a");
  });

  it("derives a time condition only after the fields resolve and does not mark it edited", async () => {
    const previous = process.env.TZ;
    process.env.TZ = "America/New_York";
    try {
      let release: (r: Reply) => void = () => undefined;
      const held = new Promise<Reply>((resolve) => {
        release = resolve;
      });
      const q = treeOf([[["first_seen", "after", "2025-09-16T23:42:00Z"]]]);
      const fetchMock = stubFetch({ fields: () => held });
      const view = renderQuery(`/app/query?${new URLSearchParams({ q })}`);
      // Results load from the URL while the builder waits for the fields.
      await waitFor(() => expect(resultsRequests(fetchMock)).toHaveLength(1));
      expect(screen.queryByRole("button", { name: RUN_QUERY })).toBeNull();

      await act(async () => {
        release({ status: 200, body: fieldsFixture() });
      });
      await screen.findByRole("button", { name: RUN_QUERY });

      const types = new Map([["first_seen", "time"]]);
      const expected = (parseDraftLenient(q, types).groups[0].conditions[0].value ??
        "") as string;
      expect(expected).toBe("2025-09-16T19:42");
      expect((screen.getByLabelText("Value") as HTMLInputElement).value).toBe(expected);
      expect(runButton().className).toContain("btn--secondary");
      expect(screen.queryByTestId("query-edited")).toBeNull();

      // A background refetch with equal data leaves a later edit in place.
      fireEvent.change(screen.getByLabelText("Value"), { target: { value: "2025-09-17T01:00" } });
      await act(async () => {
        await view.queryClient.invalidateQueries({ queryKey: ["query-fields"] });
      });
      await waitFor(() => expect(fieldRequests(fetchMock).length).toBeGreaterThan(1));
      expect((screen.getByLabelText("Value") as HTMLInputElement).value).toBe(
        "2025-09-17T01:00",
      );
      expect(runButton().className).toContain("btn--primary");
    } finally {
      process.env.TZ = previous;
    }
  });
});

/* ------------------------------------------------------------------ Task 2 */

function refusal(error: string, operand?: string, status = 422): Reply {
  return { status, body: operand === undefined ? { error, tier: 2 } : { error, operand, tier: 2 } };
}

describe("QueryBuilder: a refused query", () => {
  const badQ = treeOf([
    [["ssid", "is", "cafe"]],
    [
      ["no_such_field", "is", "x"],
      ["power", "gt", -60],
    ],
  ]);
  const badUrl = `/app/query?${new URLSearchParams({ q: badQ })}`;
  const words = "the field is not one the query can use";

  it("sends the q, shows the verbatim text, marks the named row and does not move focus", async () => {
    const { fetchMock } = await ready(badUrl, {
      query: () => refusal(words, "groups[1].conditions[0].field"),
    });
    const text = await screen.findByText(words);
    expect(resultsRequests(fetchMock)).toHaveLength(1);
    expect(new URLSearchParams(resultsRequests(fetchMock)[0].split("?")[1]).get("q")).toBe(badQ);

    expect(fieldSelects()).toHaveLength(3);
    const select = fieldSelects()[1];
    expect(within(select).getByRole("option", { name: NOT_A_FIELD })).toBeTruthy();
    expect(select.getAttribute("aria-invalid")).toBe("true");
    const panel = text.closest('[data-testid="error-panel"]') as HTMLElement;
    expect(panel.id).not.toBe("");
    expect(select.getAttribute("aria-describedby")).toContain(panel.id);

    const marked = select.closest('[role="group"]') as HTMLElement;
    expect(marked.textContent).toContain(REFUSED_MARK.slice(2));
    expect(document.querySelectorAll(".condition-row--refused")).toHaveLength(1);
    expect(marked.classList.contains("condition-row--refused")).toBe(true);
    expect(marked.querySelector(".condition-row__refused")?.textContent).toBe(REFUSED_MARK);
    expect(fieldSelects()[0].getAttribute("aria-invalid")).toBeNull();
    expect(document.activeElement === select).toBe(false);
  });

  it("marks nothing for a group-match operand or for q, v, match and limit operands", async () => {
    for (const operand of [
      "groups[0].match",
      "q",
      "v",
      "match",
      "groups",
      "groups[0].conditions",
    ]) {
      const { unmount } = await ready(badUrl, { query: () => refusal(words, operand) });
      await screen.findByText(words);
      expect(document.querySelector('[aria-invalid="true"]')).toBeNull();
      expect(document.querySelector(".condition-row--refused")).toBeNull();
      unmount();
      vi.unstubAllGlobals();
    }
  });

  it("clears the mark as soon as the draft is edited", async () => {
    await ready(badUrl, { query: () => refusal(words, "groups[1].conditions[0].field") });
    await screen.findByText(words);
    expect(fieldSelects()[1].getAttribute("aria-invalid")).toBe("true");

    fireEvent.change(screen.getAllByRole("textbox", { name: "Value" })[0], {
      target: { value: "changed" },
    });
    expect(fieldSelects()[1].getAttribute("aria-invalid")).toBeNull();
    expect(document.querySelector(".condition-row--refused")).toBeNull();
  });

  it("loads the empty builder for a q that is not JSON and still sends the request", async () => {
    const { fetchMock } = await ready(
      `/app/query?${new URLSearchParams({ q: "this is not json" })}`,
      { query: () => refusal("q is not valid JSON", "q") },
    );
    expect(await screen.findByText("q is not valid JSON")).toBeTruthy();
    expect(resultsRequests(fetchMock)).toHaveLength(1);
    expect(new URLSearchParams(resultsRequests(fetchMock)[0].split("?")[1]).get("q")).toBe(
      "this is not json",
    );
    expect(fieldSelects()).toHaveLength(1);
    expect(fieldSelects()[0].value).toBe("");
  });

  it("renders a 500 verbatim with the whole-result paragraph and no retry", async () => {
    await ready(badUrl, { query: () => refusal("could not place an AP", undefined, 500) });
    expect(await screen.findByText("could not place an AP")).toBeTruthy();
    expect(screen.getByTestId("blast-radius").textContent).toBe(SERVER_500_PARAGRAPH);
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("renders a transport failure with a retry that refetches", async () => {
    const fetchMock = stubFetch();
    let fail = true;
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/query/fields") return reply({ status: 200, body: fieldsFixture() });
      if (fail) throw new TypeError("network down");
      return reply({ status: 200, body: pageOf(2, 2) });
    });
    renderQuery(badUrl);
    await screen.findByRole("button", { name: RUN_QUERY });
    expect(await screen.findByText(/network down/)).toBeTruthy();
    const before = resultsRequests(fetchMock).length;
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(resultsRequests(fetchMock).length).toBe(before + 1));
    expect(await screen.findByTestId("query-rows")).toBeTruthy();
  });
});

/* ------------------------------------------------------------------ Task 3 */

describe("QueryBuilder: Export CSV", () => {
  const q = treeOf([[["ssid", "is", "cafe"]]]);
  const url = (extra: Record<string, string> = {}) =>
    `/app/query?${new URLSearchParams({ q, ...extra })}`;

  function stubDownload() {
    const created = vi.fn(() => "blob:fake");
    const revoked = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }));
    const clicks: { download: string; href: string }[] = [];
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        clicks.push({ download: this.download, href: this.href });
      });
    return { created, revoked, clicks, click };
  }

  it("revokes the object URL only after the click's task has ended (review WR-09)", async () => {
    const dl = stubDownload();
    const revokedByMicrotask: number[] = [];
    dl.click.mockImplementation(function (this: HTMLAnchorElement) {
      dl.clicks.push({ download: this.download, href: this.href });
      queueMicrotask(() => revokedByMicrotask.push(dl.revoked.mock.calls.length));
    });
    await ready(url());
    await screen.findByTestId("query-rows");
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(dl.clicks).toHaveLength(1));
    expect(revokedByMicrotask).toEqual([0]);
    await waitFor(() => expect(dl.revoked).toHaveBeenCalledTimes(1));
    expect(dl.revoked).toHaveBeenCalledWith("blob:fake");
  });

  it("is absent without q and present with it", async () => {
    await ready();
    expect(screen.queryByRole("button", { name: EXPORT_CSV })).toBeNull();
  });

  it("exports the URL's query, not the unrun draft, and saves the server's filename", async () => {
    const dl = stubDownload();
    const { fetchMock } = await ready(url({ sort: "essid", dir: "asc" }));
    await screen.findByTestId("query-rows");

    // An unrun edit must not travel.
    fireEvent.change(screen.getAllByRole("textbox", { name: "Value" })[0], {
      target: { value: "different" },
    });
    expect(screen.getByTestId("query-edited")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(fetchMock)).toHaveLength(1));
    const sent = new URLSearchParams(exportRequests(fetchMock)[0].split("?")[1]);
    expect(sent.get("q")).toBe(q);
    expect(sent.get("sort")).toBe("essid");
    expect(sent.get("dir")).toBe("asc");

    await waitFor(() => expect(dl.clicks).toHaveLength(1));
    expect(dl.clicks[0].download).toBe("query-2026-10-03.csv");
    expect(dl.revoked).toHaveBeenCalledTimes(1);
    expect(document.querySelector("a[download]")).toBeNull();
    expect((await screen.findByTestId("export-status")).textContent).toBe(
      exportDone(3, "query-2026-10-03.csv"),
    );
  });

  it("sends hide present and empty for show-all, and the eleven defaults when the URL has none", async () => {
    stubDownload();
    const showAll = await ready(url({ hide: "" }));
    await screen.findByTestId("query-rows");
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(showAll.fetchMock)).toHaveLength(1));
    const sentAll = new URLSearchParams(exportRequests(showAll.fetchMock)[0].split("?")[1]);
    expect(sentAll.has("hide")).toBe(true);
    expect(sentAll.get("hide")).toBe("");
    showAll.unmount();

    const defaults = await ready(url());
    await screen.findByTestId("query-rows");
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(defaults.fetchMock)).toHaveLength(1));
    const sentDefault = new URLSearchParams(
      exportRequests(defaults.fetchMock)[0].split("?")[1],
    );
    expect((sentDefault.get("hide") ?? "").split(",")).toEqual([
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
    ]);
  });

  it("reads Exporting…, disabled and aria-busy while in flight", async () => {
    stubDownload();
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const fetchMock = stubFetch();
    const base = fetchMock.getMockImplementation();
    fetchMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path.startsWith("/query/export")) await gate;
      return (base as (p: string, i?: RequestInit) => Promise<unknown>)(path, init) as never;
    });
    renderQuery(url());
    await screen.findByTestId("query-rows");

    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    const busy = (await screen.findByRole("button", { name: EXPORTING })) as HTMLButtonElement;
    expect(busy.disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");
    await act(async () => {
      release();
    });
    await screen.findByRole("button", { name: EXPORT_CSV });
  });

  it("renders a refusal in the results slot and creates no file on a 422", async () => {
    const dl = stubDownload();
    await ready(url(), {
      exported: () => refusal("the query changed under you", "q"),
    });
    await screen.findByTestId("query-rows");
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    expect(await screen.findByText("the query changed under you")).toBeTruthy();
    expect(screen.getByTestId("export-refused")).toBeTruthy();
    expect(dl.created).not.toHaveBeenCalled();
    expect(dl.clicks).toHaveLength(0);
    expect(document.querySelector("a[download]")).toBeNull();
  });
});

/* ------------------------------------------------------------------ Task 3 (10.1-16): saved queries */

describe("QueryBuilder: saved queries", () => {
  const q = treeOf([[["ssid", "is", "cafe"]]]);
  const savedQ = treeOf([[["ssid", "contains", "pier"]]]);
  const url = (extra: Record<string, string> = {}) =>
    `/app/query?${new URLSearchParams({ q, ...extra })}`;
  const DEFAULTS = [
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
  // A view stored before Phase 25 names none of pmf, mobile, span_m (D-630).
  const STORED_BEFORE_PHASE_25 = DEFAULTS.filter((c) => !["mobile", "span_m", "pmf"].includes(c));

  const LIST = [
    { id: 3, name: "Pier sweep", updated_utc: "2026-10-03T13:12:00Z" },
    { id: 2, name: "Other", updated_utc: "2026-10-02T13:12:00Z" },
  ];

  function detail(over: Record<string, unknown> = {}) {
    return {
      id: 3,
      name: "Pier sweep",
      query: savedQ,
      view: { hide: DEFAULTS, sort: "essid", dir: "asc" },
      created_utc: "2026-10-01T00:00:00Z",
      updated_utc: "2026-10-03T13:12:00Z",
      valid: true,
      refusal: null,
      ...over,
    };
  }

  function savedStub(entry: Record<string, unknown> = detail()): Stub["saved"] {
    return (method, path) => {
      if (method === "GET" && path === "/saved-queries") return { status: 200, body: LIST };
      if (method === "GET" && path === "/saved-queries/3") return { status: 200, body: entry };
      return { status: 404, body: { error: `unplanned ${method} ${path}`, tier: 2 } };
    };
  }

  const savedRequests = (m: ReturnType<typeof stubFetch>) =>
    m.mock.calls.map((c) => c[0]).filter((p) => p.startsWith("/saved-queries"));

  function stubDownload() {
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: vi.fn(() => "blob:fake"), revokeObjectURL: vi.fn() }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  }

  async function openPanel() {
    fireEvent.click(screen.getByRole("button", { name: /^Saved queries/ }));
    await screen.findByRole("button", { name: "Pier sweep" });
  }

  it("fetches the list only once the panel is opened, and a fresh database shows the empty line", async () => {
    const { fetchMock } = await ready(undefined, { saved: () => ({ status: 200, body: [] }) });
    const button = screen.getByRole("button", { name: "Saved queries" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(button.getAttribute("aria-controls")).toBe("saved-queries-panel");
    expect(savedRequests(fetchMock)).toHaveLength(0);

    fireEvent.click(button);
    expect(
      await screen.findByText(
        "No saved queries yet. Run a query, then select Save query to keep it here.",
      ),
    ).toBeTruthy();
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(savedRequests(fetchMock)).toEqual(["/saved-queries"]);
    expect(fetchMock.mock.calls.every((c) => ((c[1] as RequestInit | undefined)?.method ?? "GET") === "GET")).toBe(true);
  });

  it("shows the count in the button once the list is known", async () => {
    await ready(undefined, { saved: savedStub() });
    await openPanel();
    expect(screen.getByRole("button", { name: savedQueriesLabel(2) })).toBeTruthy();
  });

  it("opens an entry: pushes q, hide, sort and dir with page 1 and size kept, closes the panel, focuses Results", async () => {
    const { fetchMock } = await ready(url({ size: "100", page: "2" }), { saved: savedStub() });
    await screen.findByTestId("query-rows");
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));

    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(navtype()).toBe("PUSH");
    expect(urlParams().get("sort")).toBe("essid");
    expect(urlParams().get("dir")).toBe("asc");
    expect(urlParams().get("size")).toBe("100");
    expect(urlParams().has("page")).toBe(false);
    expect(urlParams().has("hide")).toBe(false);
    expect(savedRequests(fetchMock)).toContain("/saved-queries/3");
    expect(screen.queryByTestId("saved-queries-panel")).toBeNull();
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Results"));
    expect(document.activeElement?.tagName).toBe("H3");
  });

  it("pushes hide= (present, empty) for an entry that shows every column", async () => {
    await ready(url(), {
      saved: savedStub(detail({ view: { hide: [], sort: "essid", dir: "asc" } })),
    });
    await screen.findByTestId("query-rows");
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(urlParams().has("hide")).toBe(true);
    expect(urlParams().get("hide")).toBe("");
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns");
  });

  it("pushes no hide key for an entry whose hide is the default set, and the readout matches", async () => {
    await ready(url({ hide: "bssid" }), { saved: savedStub() });
    await screen.findByTestId("query-rows");
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(urlParams().has("hide")).toBe(false);
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns · 11 hidden");
  });

  it("opens a view stored before Phase 25 with PMF, Mobile and Span visible (D-630)", async () => {
    await ready(url(), {
      saved: savedStub(
        detail({ view: { hide: STORED_BEFORE_PHASE_25, sort: "essid", dir: "asc" } }),
      ),
    });
    await screen.findByTestId("query-rows");
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(urlParams().get("hide")).toBe(STORED_BEFORE_PHASE_25.join(","));
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns · 8 hidden");
  });

  it("still opens an entry that no longer validates, and renders the server's refusal for the run", async () => {
    const { fetchMock } = await ready(undefined, {
      saved: savedStub(
        detail({ valid: false, refusal: { error: "unknown field", operand: "groups[0].conditions[0].field" } }),
      ),
      query: () => refusal("unknown field", "groups[0].conditions[0].field"),
    });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(await screen.findByText("unknown field")).toBeTruthy();
    expect(resultsRequests(fetchMock).length).toBeGreaterThanOrEqual(1);
  });

  it("never opens a cached detail of the same id; it waits for this selection's read (review CR-01)", async () => {
    const staleQ = treeOf([[["ssid", "is", "deleted-entry"]]]);
    const { queryClient } = await ready(undefined, { saved: savedStub() });
    queryClient.setQueryData(["saved-query", 3], detail({ name: "Deleted", query: staleQ }));
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    expect(navtype()).toBe("PUSH");
  });

  it("renders a refused read of the entry instead of navigating", async () => {
    await ready(undefined, {
      saved: (_method, path) =>
        path === "/saved-queries" ? { status: 200, body: LIST } : refusal("no such saved query", undefined, 404),
    });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    expect(await screen.findByText("no such saved query")).toBeTruthy();
    expect(urlParams().has("q")).toBe(false);
  });

  it("shows Save query only with q, between Run query and Export CSV", async () => {
    const bare = await ready();
    expect(screen.queryByRole("button", { name: SAVE_QUERY })).toBeNull();
    bare.unmount();

    const { unmount } = await ready(url());
    await screen.findByTestId("query-rows");
    const names = screen
      .getAllByRole("button")
      .map((b) => b.textContent)
      .filter((t) => t === RUN_QUERY || t === SAVE_QUERY || t === EXPORT_CSV);
    expect(names).toEqual([RUN_QUERY, SAVE_QUERY, EXPORT_CSV]);
    unmount();
  });

  it("saves the URL's q and view, never the unrun draft, then reports it and returns focus", async () => {
    const posts: unknown[] = [];
    await ready(url({ sort: "essid", dir: "asc", hide: "" }), {
      saved: (method, _path, body) => {
        if (method === "POST") {
          posts.push(body);
          return { status: 201, body: detail({ id: 9, name: "Mine" }) };
        }
        return { status: 200, body: [] };
      },
    });
    await screen.findByTestId("query-rows");
    fireEvent.change(screen.getAllByRole("textbox", { name: "Value" })[0], {
      target: { value: "unrun edit" },
    });
    expect(screen.getByTestId("query-edited")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: SAVE_QUERY }));
    const input = (await screen.findByLabelText("Name")) as HTMLInputElement;
    await waitFor(() => expect(document.activeElement).toBe(input));
    fireEvent.change(input, { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("button", { name: "Save named query" }));

    expect((await screen.findByTestId("save-status")).textContent).toBe('Saved as "Mine".');
    expect(posts).toEqual([
      { name: "Mine", query: q, view: { hide: [], sort: "essid", dir: "asc" } },
    ]);
    expect(screen.queryByTestId("save-query-form")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: SAVE_QUERY })));
  });

  it("sends the saved name on Export CSV after an unedited open, and no name after an edit or a new Run", async () => {
    stubDownload();
    const { fetchMock } = await ready(undefined, { saved: savedStub() });
    await openPanel();
    fireEvent.click(screen.getByRole("button", { name: "Pier sweep" }));
    await waitFor(() => expect(urlParams().get("q")).toBe(savedQ));
    await screen.findByTestId("query-rows");

    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(fetchMock)).toHaveLength(1));
    expect(new URLSearchParams(exportRequests(fetchMock)[0].split("?")[1]).get("name")).toBe(
      "Pier sweep",
    );

    // An edit drops the name, even though the URL's q is still the saved one.
    fireEvent.change(screen.getAllByRole("textbox", { name: "Value" })[0], {
      target: { value: "edited" },
    });
    await screen.findByRole("button", { name: EXPORT_CSV });
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(fetchMock)).toHaveLength(2));
    expect(new URLSearchParams(exportRequests(fetchMock)[1].split("?")[1]).has("name")).toBe(false);

    // A new Run sends none either.
    fireEvent.click(runButton());
    await waitFor(() => expect(urlParams().get("q")).not.toBe(savedQ));
    await screen.findByRole("button", { name: EXPORT_CSV });
    fireEvent.click(screen.getByRole("button", { name: EXPORT_CSV }));
    await waitFor(() => expect(exportRequests(fetchMock)).toHaveLength(3));
    expect(new URLSearchParams(exportRequests(fetchMock)[2].split("?")[1]).has("name")).toBe(false);
  });
});

/*
 * N-12 / D-771 (card). jsdom does no layout: the card top within 2 px of the artboard is the
 * rendered measurement on the built bundle (29-25 SUMMARY). The closed Saved-queries panel
 * rendered null but its classless wrapper stayed a flex item and took a --space-lg gap. This
 * row pins the resolved cascade: the empty wrapper is display none, and it shows once it holds
 * the open panel.
 */
describe("QueryBuilder empty wrapper (N-12, D-771)", () => {
  it("the closed saved-queries wrapper resolves display none; the open one does not", async () => {
    const sheet = document.createElement("style");
    sheet.textContent = builderCss;
    document.head.appendChild(sheet);
    try {
      stubFetch({
        saved: (method, path) =>
          method === "GET" && path === "/saved-queries"
            ? { status: 200, body: [{ id: 3, name: "Pier sweep", updated_utc: "2026-10-03T13:12:00Z" }] }
            : { status: 404, body: { error: "unplanned", tier: 2 } },
      });
      const { container } = renderQuery();
      await screen.findByRole("button", { name: /^Saved queries/ });
      const builder = container.querySelector(".query-builder") as HTMLElement;
      const wrapper = Array.from(builder.children).find(
        (c) => c.tagName === "DIV" && c.className === "",
      ) as HTMLElement;
      expect(wrapper.childElementCount).toBe(0);
      expect(getComputedStyle(wrapper).display).toBe("none");
      fireEvent.click(screen.getByRole("button", { name: /^Saved queries/ }));
      await screen.findByRole("button", { name: "Pier sweep" });
      expect(wrapper.childElementCount).toBeGreaterThan(0);
      expect(getComputedStyle(wrapper).display).not.toBe("none");
    } finally {
      sheet.remove();
    }
  });
});
