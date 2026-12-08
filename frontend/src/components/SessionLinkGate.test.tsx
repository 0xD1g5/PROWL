/**
 * `SessionLinkGate` -- 17-UI-SPEC section 6 (SESS-10, D-403 to D-405).
 *
 * `fetch` is stubbed per path; a real QueryClient drives the real `useSessionLink`.
 * The child is a render spy so "the view never mounted" is a count, not an inference.
 */

import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useNavigationType,
  useSearchParams,
} from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SessionLink } from "../api/types.ts";
import { withSessionKey } from "../format/crossView.ts";
import { SessionLinkGate } from "./SessionLinkGate.tsx";

const HOLDER_NAME = "Holder drive zeta";
const HOLDER_KEY = "key-holder-zeta";

function link(over: Partial<SessionLink>): SessionLink {
  return { state: "live", session: null, tombstone: null, db: "/data/prowl.db", ...over };
}

function stubFetch(handler: (path: string) => unknown | "pending") {
  const mock = vi.fn((path: string) => {
    const body = handler(path);
    if (body === "pending") return new Promise(() => {});
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => body,
      text: async () => JSON.stringify(body),
    });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function mount(path: string, spy: () => void, client?: QueryClient) {
  const qc = client ?? new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const Child = () => {
    spy();
    return <p data-testid="child">the view</p>;
  };
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <Routes>
          <Route path="/sessions" element={<p>session list</p>} />
          <Route
            path="/sessions/:id/networks"
            element={
              <SessionLinkGate view="networks">
                <Child />
              </SessionLinkGate>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("SessionLinkGate", () => {
  it("renders the child only after the resolver says live", async () => {
    const spy = vi.fn();
    stubFetch(() => link({ state: "live" }));
    mount("/sessions/7/networks?k=keyB", spy);
    expect(spy).not.toHaveBeenCalled();
    await screen.findByTestId("child");
  });

  it("never mounts the child from a stale cached live answer", async () => {
    const spy = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(["session-link", 7, "keyB"], link({ state: "live" }));
    stubFetch(() =>
      link({
        state: "deleted",
        tombstone: { id: 7, session_key: "keyB", label: "Gone drive", deleted_utc: "2026-10-01T12:00:00Z" },
      }),
    );
    mount("/sessions/7/networks?k=keyB", spy, qc);
    expect(spy).not.toHaveBeenCalled();
    await screen.findByRole("heading", { name: "Session deleted" });
    expect(spy).not.toHaveBeenCalled();
  });

  it("renders nothing for 300 ms, then a status line, never the child", async () => {
    vi.useFakeTimers();
    const spy = vi.fn();
    stubFetch(() => "pending");
    mount("/sessions/7/networks?k=keyB", spy);
    expect(screen.queryByRole("status")).toBeNull();
    await act(async () => {
      vi.advanceTimersByTime(299);
    });
    expect(screen.queryByRole("status")).toBeNull();
    await act(async () => {
      vi.advanceTimersByTime(2);
    });
    expect(screen.getByRole("status")).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it("shows the Deleted page without naming the session that holds the id", async () => {
    const spy = vi.fn();
    stubFetch(() =>
      link({
        state: "deleted",
        session: { session_id: 7, session_key: HOLDER_KEY, display_name: HOLDER_NAME, ingested_utc: null },
        tombstone: { id: 7, session_key: "keyB", label: "Gone drive", deleted_utc: "2026-10-01T12:00:00Z" },
        db: "/data/prowl.db",
      }),
    );
    const { container } = mount("/sessions/7/networks?k=keyB", spy);
    const heading = await screen.findByRole("heading", { name: "Session deleted" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(container.textContent).toContain("Gone drive");
    expect(container.textContent).toContain("was deleted on");
    const code = container.querySelector("code");
    expect(code?.textContent).toBe("prowl restore --latest --db '/data/prowl.db'");
    const back = screen.getByRole("link", { name: "Back to sessions" });
    expect(back.getAttribute("href")).toBe("/sessions");
    expect(back.className).toContain("btn btn--secondary");
    expect(container.textContent).not.toContain(HOLDER_NAME);
    expect(container.textContent).not.toContain(HOLDER_KEY);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(spy).not.toHaveBeenCalled();
  });

  it("shows the key in mono when the tombstone has no label", async () => {
    stubFetch(() =>
      link({
        state: "deleted",
        tombstone: { id: 7, session_key: "key-unlabelled", label: "", deleted_utc: "2026-10-01T12:00:00Z" },
      }),
    );
    const { container } = mount("/sessions/7/networks?k=key-unlabelled", vi.fn());
    await screen.findByRole("heading", { name: "Session deleted" });
    const mono = container.querySelector(".session-link__key");
    expect(mono?.textContent).toBe("key-unlabelled");
  });

  it("offers the interstitial choices and navigates nothing by itself", async () => {
    const spy = vi.fn();
    stubFetch(() =>
      link({
        state: "interstitial",
        session: { session_id: 7, session_key: "keyC", display_name: "Now here", ingested_utc: null },
      }),
    );
    mount("/sessions/7/networks?sort=ssid", spy);
    await screen.findByRole("heading", { name: "This link predates a delete" });
    expect(screen.getByText(/Session 7 is now/).textContent).toBe('Session 7 is now "Now here".');
    expect(screen.getByTestId("where").textContent).toBe("/sessions/7/networks?sort=ssid");
    const open = screen.getByRole("link", { name: 'Open session 7, "Now here"' });
    expect(screen.getByRole("link", { name: "Session list" }).getAttribute("href")).toBe("/sessions");
    await userEvent.click(open);
    expect(screen.getByTestId("where").textContent).toBe("/sessions/7/networks?sort=ssid&k=keyC");
    expect(spy).not.toHaveBeenCalled();
  });

  it("redirects a moved link with the same k and shows the re-ingested note once", async () => {
    stubFetch((path) =>
      path.startsWith("/sessions/7/link")
        ? link({
            state: "moved",
            session: { session_id: 9, session_key: "keyB", display_name: "B", ingested_utc: "2026-10-05T12:00:00Z" },
          })
        : link({ state: "live" }),
    );
    mount("/sessions/7/networks?sort=ssid&k=keyB", vi.fn());
    await screen.findByTestId("child");
    expect(screen.getByTestId("where").textContent).toBe("/sessions/9/networks?sort=ssid&k=keyB");
    const note = await screen.findByRole("status");
    expect(note.textContent).toMatch(/^Re-ingested .+; old link updated\.$/);
  });

  it("renders the child for a missing id", async () => {
    stubFetch(() => link({ state: "missing" }));
    mount("/sessions/7/networks?k=keyB", vi.fn());
    await screen.findByTestId("child");
  });

  it("renders the not-found panel for a mismatch and never mounts or names the holder", async () => {
    const spy = vi.fn();
    stubFetch(() => link({ state: "mismatch" }));
    const { container } = mount("/sessions/7/networks?k=keyC", spy);
    const heading = await screen.findByRole("heading", { name: "Session not found" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(screen.getByText(/not in this database/)).toBeTruthy();
    const back = screen.getByRole("link", { name: "Back to sessions" });
    expect(back.className).toContain("btn btn--secondary");
    expect(container.textContent).not.toContain(HOLDER_NAME);
    expect(container.textContent).not.toContain(HOLDER_KEY);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(spy).not.toHaveBeenCalled();
  });

  it("renders the server's sentence with a retry when the resolver fails", async () => {
    const spy = vi.fn();
    const mock = vi.fn(() =>
      Promise.resolve({
        ok: false,
        status: 500,
        json: async () => ({ error: "link resolver exploded" }),
        text: async () => JSON.stringify({ error: "link resolver exploded" }),
      }),
    );
    vi.stubGlobal("fetch", mock);
    mount("/sessions/7/networks?k=keyB", spy);
    await waitFor(() => expect(screen.getByText(/link resolver exploded/)).toBeTruthy());
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it("puts a hostile tombstone label only inside capture text", async () => {
    const rlo = String.fromCodePoint(0x202e);
    const label = `evil${rlo}name`;
    stubFetch(() =>
      link({
        state: "deleted",
        tombstone: { id: 7, session_key: "keyB", label, deleted_utc: "2026-10-01T12:00:00Z" },
      }),
    );
    const { container } = mount("/sessions/7/networks?k=keyB", vi.fn());
    await screen.findByRole("heading", { name: "Session deleted" });
    expect(container.textContent).not.toContain(rlo);
    const bdi = container.querySelector("bdi.capture-text");
    expect(bdi).not.toBeNull();
    expect(within(container).getByText(/was deleted on/)).toBeTruthy();
  });
});

describe("WR-01: a legacy k-less link is upgraded before the view mounts", () => {
  const live2 = () =>
    link({
      state: "live",
      session: {
        session_id: 2,
        session_key: "key-two",
        display_name: "Two",
        ingested_utc: "2026-10-01T12:00:00Z",
      },
    });

  function Probe() {
    const type = useNavigationType();
    const navigate = useNavigate();
    return (
      <>
        <p data-testid="navtype">{type}</p>
        <button type="button" onClick={() => navigate(-1)}>
          back
        </button>
      </>
    );
  }

  function mountLegacy(entries: string[], index: number, counters: { mounts: number; kLessRenders: number }) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const Child = () => {
      const [params, setParams] = useSearchParams();
      const loc = useLocation();
      if (!loc.search.includes("k=")) counters.kLessRenders += 1;
      return (
        <input
          aria-label="filter"
          value={params.get("q") ?? ""}
          onChange={(e) =>
            setParams(withSessionKey(new URLSearchParams({ q: e.target.value }), "key-two"), {
              replace: false,
            })
          }
          ref={(el) => {
            if (el && counters.mounts === 0) counters.mounts = 1;
          }}
        />
      );
    };
    return render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={entries} initialIndex={index}>
          <Where />
          <Probe />
          <Routes>
            <Route path="/sessions" element={<p>session list</p>} />
            <Route
              path="/sessions/:id/networks"
              element={
                <SessionLinkGate view="networks">
                  <Child />
                </SessionLinkGate>
              }
            />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  it("rewrites the URL to carry k by REPLACE and never mounts the child on the k-less URL", async () => {
    stubFetch(live2);
    const counters = { mounts: 0, kLessRenders: 0 };
    mountLegacy(["/sessions", "/sessions/2/networks"], 1, counters);
    await screen.findByLabelText("filter");
    expect(screen.getByTestId("where").textContent).toBe("/sessions/2/networks?k=key-two");
    expect(screen.getByTestId("navtype").textContent).toBe("REPLACE");
    expect(counters.kLessRenders).toBe(0);
  });

  it("mounts the view once; typing keeps its value and focus", async () => {
    stubFetch(live2);
    let mountEffects = 0;
    const MountCounter = () => {
      useEffect(() => {
        mountEffects += 1;
      }, []);
      return null;
    };
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    function Child() {
      const [params, setParams] = useSearchParams();
      return (
        <>
          <MountCounter />
          <input
            aria-label="filter"
            value={params.get("q") ?? ""}
            onChange={(e) =>
              setParams(withSessionKey(new URLSearchParams({ q: e.target.value }), "key-two"), {
                replace: false,
              })
            }
          />
        </>
      );
    }
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/sessions", "/sessions/2/networks"]} initialIndex={1}>
          <Routes>
            <Route
              path="/sessions/:id/networks"
              element={
                <SessionLinkGate view="networks">
                  <Child />
                </SessionLinkGate>
              }
            />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const input = (await screen.findByLabelText("filter")) as HTMLInputElement;
    await userEvent.click(input);
    await userEvent.keyboard("abc");
    const after = screen.getByLabelText("filter") as HTMLInputElement;
    expect(mountEffects).toBe(1);
    expect(after.value).toBe("abc");
    expect(document.activeElement).toBe(after);
  });

  it("Back from the upgraded page goes to the page before the link", async () => {
    stubFetch(live2);
    mountLegacy(["/sessions", "/sessions/2/networks"], 1, { mounts: 0, kLessRenders: 0 });
    await screen.findByLabelText("filter");
    await userEvent.click(screen.getByRole("button", { name: "back" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/sessions"));
  });

  it("never mounts the child when the k-pinned re-resolution says deleted (CR-01)", async () => {
    const spy = vi.fn();
    stubFetch((path) =>
      path.includes("k=key-two")
        ? link({
            state: "deleted",
            tombstone: { id: 2, session_key: "key-two", label: "Gone", deleted_utc: "2026-10-01T12:00:00Z" },
          })
        : live2(),
    );
    mount("/sessions/2/networks", spy);
    await screen.findByRole("heading", { name: "Session deleted" });
    expect(spy).not.toHaveBeenCalled();
  });

  it("carries the re-ingested note through the upgrade", async () => {
    const spy = vi.fn();
    stubFetch((path) => {
      if (path.startsWith("/sessions/7/link")) {
        return link({
          state: "moved",
          session: { session_id: 9, session_key: "key-nine", display_name: "Nine", ingested_utc: "2026-10-02T12:00:00Z" },
        });
      }
      return link({
        state: "live",
        session: { session_id: 9, session_key: "key-nine", display_name: "Nine", ingested_utc: "2026-10-02T12:00:00Z" },
      });
    });
    mount("/sessions/7/networks", spy);
    await screen.findByTestId("child");
    expect(screen.getByTestId("where").textContent).toBe("/sessions/9/networks?k=key-nine");
    expect(screen.getAllByText(/Re-ingested/i)).toHaveLength(1);
  });

  it("renders the child without navigating when a live answer carries no session", async () => {
    stubFetch(() => link({ state: "live", session: null }));
    mount("/sessions/2/networks", vi.fn());
    await screen.findByTestId("child");
    expect(screen.getByTestId("where").textContent).toBe("/sessions/2/networks");
  });
});
