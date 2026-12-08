/**
 * `DeleteSessionsDialog` -- 17-UI-SPEC section 3 (D-417, D-410).
 *
 * `fetch` is stubbed per method and path; a real QueryClient drives the real hooks.
 * Every expected string is a literal.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SessionDeleteResult, SessionIdentity, SessionImpact } from "../api/types.ts";
import { DeleteSessionsDialog } from "./DeleteSessionsDialog.tsx";
import dialogCss from "./DeleteSessionsDialog.css?raw";
import tokensCss from "../styles/tokens.css?raw";
import tokensDarkCss from "../styles/tokens-dark.css?raw";

const S1: SessionIdentity = { session_id: 1, session_key: "k-one", display_name: "ref-drive run" };
const S2: SessionIdentity = { session_id: 2, session_key: "k-two", display_name: "Second" };
const S3: SessionIdentity = { session_id: 3, session_key: "k-three", display_name: "Third" };

function impactFor(sessions: SessionIdentity[], over: Partial<SessionImpact> = {}): SessionImpact {
  return {
    sessions,
    networks: { total: 12345, removed: 1200, kept: 11145 },
    clients: { total: 300, removed: 20, kept: 280 },
    references: {
      reports: [{ id: 1, name: "Weekly handoff", via_saved_query: null }],
      saved_queries: [
        { id: 1, name: "Open nets" },
        { id: 2, name: "Strong" },
      ],
    },
    snapshots_kept: 5,
    ...over,
  };
}

interface Reply {
  status: number;
  body?: unknown;
}

function stubFetch(handler: (method: string, path: string) => Reply | "pending") {
  const mock = vi.fn((path: string, init?: RequestInit) => {
    const r = handler(init?.method ?? "GET", path);
    if (r === "pending") return new Promise(() => {});
    return Promise.resolve({
      ok: r.status >= 200 && r.status < 300,
      status: r.status,
      json: async () => r.body,
      text: async () => (r.body === undefined ? "" : JSON.stringify(r.body)),
    });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

function mount(sessions: SessionIdentity[], over: Record<string, unknown> = {}) {
  const props = {
    sessions,
    snapshotsKept: 7 as number | null,
    onClose: vi.fn(),
    onDeleted: vi.fn(),
    onStale: vi.fn(),
    ...over,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <DeleteSessionsDialog {...props} />
    </QueryClientProvider>,
  );
  return { props, ...view };
}

const okHandler =
  (sessions: SessionIdentity[], over: Partial<SessionImpact> = {}) =>
  (method: string, path: string): Reply => {
    if (path.endsWith("/sessions/impact")) return { status: 200, body: impactFor(sessions, over) };
    if (path.endsWith("/sessions/delete") && method === "POST")
      return { status: 200, body: { deleted: sessions, snapshot: "x", snapshots_kept: 5 } };
    return { status: 404 };
  };

const dialog = () => document.querySelector("dialog") as HTMLDialogElement;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("DeleteSessionsDialog", () => {
  it("opens modal, labels itself and focuses Cancel", async () => {
    stubFetch(okHandler([S1]));
    mount([S1]);
    const d = dialog();
    expect(d.hasAttribute("open")).toBe(true);
    const title = document.getElementById(d.getAttribute("aria-labelledby")!);
    expect(title?.tagName).toBe("H2");
    expect(document.getElementById(d.getAttribute("aria-describedby")!)).not.toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancel" }));
  });

  it("single title wraps the label in CaptureText", () => {
    stubFetch(okHandler([S1]));
    mount([S1]);
    const title = screen.getByRole("heading", { level: 2 });
    expect(title.textContent).toBe('Delete "ref-drive run"?');
    expect(title.querySelector("bdi.capture-text")?.textContent).toBe("ref-drive run");
  });

  it("multi title and selected list", () => {
    stubFetch(okHandler([S1, S2, S3]));
    mount([S1, S2, S3]);
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Delete 3 sessions?");
    const list = dialog().querySelector(".delete-dialog__list") as HTMLElement;
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "ref-drive run",
      "Second",
      "Third",
    ]);
  });

  it("loading: status line, no references, confirm disabled, footnote in full from the prop", () => {
    stubFetch(() => "pending");
    mount([S1], { snapshotsKept: 7 });
    expect(screen.getByRole("status").textContent).toBe("Counting what this delete removes…");
    expect(screen.queryByText(/Referenced by/)).toBeNull();
    expect((screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement).disabled).toBe(true);
    expect(dialog().textContent).toContain("the newest 7 are kept");
  });

  it("ready: impact lines with separators, single wording", async () => {
    stubFetch(okHandler([S1]));
    mount([S1]);
    await screen.findByText("1,200 seen only in this session: removed");
    expect(screen.getByText("11,145 also seen in other sessions: kept")).not.toBeNull();
    expect(screen.getByText("12,345")).not.toBeNull();
    expect(screen.getByText("20 seen only in this session: removed")).not.toBeNull();
    expect(screen.getByText("280 also seen in other sessions: kept")).not.toBeNull();
  });

  it("ready: multi uses 'these sessions'", async () => {
    stubFetch(okHandler([S1, S2]));
    mount([S1, S2]);
    await screen.findByText("1,200 seen only in these sessions: removed");
  });

  it("references sentence and items", async () => {
    stubFetch(okHandler([S1]));
    mount([S1]);
    await screen.findByText(
      "Referenced by 1 report and 2 saved queries. They will refuse to run until you edit their scope.",
    );
    expect(screen.getByText('Report "Weekly handoff"')).not.toBeNull();
    expect(screen.getByText('Saved query "Open nets"')).not.toBeNull();
  });

  it("zero references", async () => {
    stubFetch(okHandler([S1], { references: { reports: [], saved_queries: [] } }));
    mount([S1]);
    await screen.findByText("No reports or saved queries use this session.");
  });

  it("footnote falls back to the impact count only when the prop is null", async () => {
    stubFetch(okHandler([S1]));
    mount([S1], { snapshotsKept: null });
    expect(dialog().textContent).not.toContain("the newest");
    await waitFor(() => expect(dialog().textContent).toContain("the newest 5 are kept"));
  });

  it("confirm label and the only danger button", async () => {
    stubFetch(okHandler([S1, S2, S3]));
    mount([S1, S2, S3]);
    const confirm = await screen.findByRole("button", { name: "Delete 3 sessions" });
    expect(confirm.className).toContain("btn--danger");
    expect(dialog().querySelectorAll(".btn--danger").length).toBe(1);
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
  });

  it("impact refused: sentence, retry refetches, confirm disabled", async () => {
    let calls = 0;
    stubFetch((_m, path) => {
      if (path.endsWith("/sessions/impact")) {
        calls += 1;
        return { status: 409, body: { error: "An ingest is running.", tier: 4 } };
      }
      return { status: 404 };
    });
    mount([S1]);
    await screen.findByText("An ingest is running.");
    expect((screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls).toBe(2));
  });

  it("deleting: label, both buttons disabled, cancel event prevented", async () => {
    stubFetch((m, p) => (m === "POST" && p.endsWith("/sessions/delete") ? "pending" : okHandler([S1])(m, p)));
    const { props } = mount([S1]);
    const confirm = await screen.findByRole("button", { name: "Delete 1 session" });
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(confirm);
    await screen.findByRole("button", { name: "Deleting…" });
    expect((screen.getByRole("button", { name: "Deleting…" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement).disabled).toBe(true);
    const ev = new Event("cancel", { cancelable: true });
    act(() => {
      dialog().dispatchEvent(ev);
    });
    expect(ev.defaultPrevented).toBe(true);
    expect(props.onClose).not.toHaveBeenCalled();
  });

  it("delete refused 409: sentence shown, buttons back, Cancel focused, stale pair calls onStale", async () => {
    stubFetch((m, p) =>
      m === "POST" && p.endsWith("/sessions/delete")
        ? { status: 409, body: { error: "That session changed.", tier: 4, operand: "session_key" } }
        : okHandler([S1])(m, p),
    );
    const { props } = mount([S1]);
    const confirm = await screen.findByRole("button", { name: "Delete 1 session" });
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(confirm);
    await screen.findByText("That session changed.");
    const cancel = screen.getByRole("button", { name: "Cancel" }) as HTMLButtonElement;
    expect(cancel.disabled).toBe(false);
    await waitFor(() => expect(document.activeElement).toBe(cancel));
    expect((screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement).disabled).toBe(false);
    expect(props.onStale).toHaveBeenCalledTimes(1);
  });

  it("success hands the result to onDeleted", async () => {
    stubFetch(okHandler([S1]));
    const { props } = mount([S1]);
    const confirm = await screen.findByRole("button", { name: "Delete 1 session" });
    await waitFor(() => expect((confirm as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(confirm);
    await waitFor(() => expect(props.onDeleted).toHaveBeenCalled());
    const result = props.onDeleted.mock.calls[0][0] as SessionDeleteResult;
    expect(result.deleted).toEqual([S1]);
  });

  it("Escape and Cancel both call onClose when idle", async () => {
    stubFetch(okHandler([S1]));
    const { props } = mount([S1]);
    act(() => {
      dialog().dispatchEvent(new Event("cancel", { cancelable: true }));
    });
    expect(props.onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(props.onClose).toHaveBeenCalledTimes(2);
  });

  it("a hostile label only appears inside CaptureText", () => {
    const hostile = `a${String.fromCodePoint(0x202e)}b`;
    const H: SessionIdentity = { ...S1, display_name: hostile };
    stubFetch(okHandler([H]));
    mount([H]);
    const title = screen.getByRole("heading", { level: 2 });
    expect(title.querySelector("bdi.capture-text")).not.toBeNull();
    for (const node of Array.from(title.childNodes)) {
      if (node.nodeType === Node.TEXT_NODE) expect(node.textContent).not.toContain(String.fromCodePoint(0x202e));
    }
    expect(title.textContent).not.toContain(String.fromCodePoint(0x202e));
  });

  it("document order: title, list, impact, references, footnote, buttons", async () => {
    stubFetch(okHandler([S1, S2]));
    mount([S1, S2]);
    await screen.findByText(/Referenced by/);
    const d = dialog();
    const els = [
      d.querySelector("h2"),
      d.querySelector(".delete-dialog__list"),
      d.querySelector(".delete-dialog__impact"),
      d.querySelector(".delete-dialog__refs"),
      d.querySelector(".delete-dialog__footnote"),
      d.querySelector(".delete-dialog__buttons"),
    ] as HTMLElement[];
    els.forEach((e) => expect(e).not.toBeNull());
    for (let i = 0; i < els.length - 1; i++) {
      expect(els[i].compareDocumentPosition(els[i + 1]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
  });

  it("CSS contract: no shadow, transform or accent; backdrop uses color-mix", () => {
    const css = dialogCss;
    expect(css).not.toMatch(/box-shadow/);
    expect(css).not.toMatch(/transform/);
    expect(css).not.toMatch(/--color-accent/);
    expect(css).toMatch(/::backdrop\s*{[^}]*color-mix/);
  });
});

describe("impact identity (WR-06)", () => {
  const B: SessionIdentity = { session_id: 2, session_key: "keyB", display_name: "Bravo" };
  const C: SessionIdentity = { session_id: 2, session_key: "keyC", display_name: "Charlie" };
  const bImpact = impactFor([B], {
    networks: { total: 99, removed: 37, kept: 62 },
    references: { reports: [{ id: 9, name: "Bravo-only report", via_saved_query: null }], saved_queries: [] },
  });

  function renderWith(client: QueryClient, sessions: SessionIdentity[]) {
    return render(
      <QueryClientProvider client={client}>
        <DeleteSessionsDialog
          sessions={sessions}
          snapshotsKept={7}
          onClose={vi.fn()}
          onDeleted={vi.fn()}
          onStale={vi.fn()}
        />
      </QueryClientProvider>,
    );
  }

  const confirmBtn = () => screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement;

  function watchBody() {
    const leaks: string[] = [];
    const enabled: boolean[] = [];
    const check = () => {
      const t = document.body.textContent ?? "";
      if (t.includes("37 seen only") || t.includes("Bravo-only report")) leaks.push(t);
      const btn = document.querySelector("dialog .btn--danger, dialog button.btn-danger, dialog [class*='danger']");
      if (btn instanceof HTMLButtonElement && !btn.disabled) enabled.push(true);
    };
    const obs = new MutationObserver(check);
    obs.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true });
    return { leaks, enabled, check, stop: () => obs.disconnect() };
  }

  it("a reused id never shows the previous holder's impact (organic)", async () => {
    stubFetch((_method, path) => {
      if (path.endsWith("/sessions/impact")) return { status: 200, body: bImpact };
      return { status: 404 };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const first = renderWith(client, [B]);
    await screen.findByText("37 seen only in this session: removed");
    first.unmount();

    stubFetch(() => "pending");
    const w = watchBody();
    renderWith(client, [C]);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 30));
    });
    w.check();
    w.stop();
    expect(w.leaks).toEqual([]);
    expect(document.body.textContent).not.toContain("Bravo-only report");
    expect(document.body.textContent).not.toContain("37 seen only");
    expect(confirmBtn().disabled).toBe(true);
  });

  it("a legacy id-only cache entry is never served to a reused id (seeded)", async () => {
    stubFetch(() => "pending");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["session-impact", 2], bImpact);
    const w = watchBody();
    renderWith(client, [C]);
    await act(async () => {
      await new Promise((r) => setTimeout(r, 30));
    });
    w.check();
    w.stop();
    expect(w.leaks).toEqual([]);
    expect(document.body.textContent).not.toContain("Bravo-only report");
    expect(confirmBtn().disabled).toBe(true);
  });

  it("confirm is disabled while the impact refetches (WR-06)", async () => {
    let calls = 0;
    stubFetch((_m, path) => {
      if (path.endsWith("/sessions/impact")) {
        calls += 1;
        return calls === 1 ? { status: 200, body: impactFor([S1]) } : "pending";
      }
      return { status: 404 };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderWith(client, [S1]);
    await waitFor(() => {
      expect((screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement).disabled).toBe(false);
    });
    await act(async () => {
      void client.invalidateQueries({ queryKey: ["session-impact"] });
    });
    await waitFor(() => {
      expect(calls).toBe(2);
      expect(client.isFetching({ queryKey: ["session-impact"] })).toBe(1);
    });
    expect((screen.getByRole("button", { name: "Delete 1 session" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

/*
 * D-774 (29-26 F1). ::backdrop inherits the dialog's color-scheme, so a light-dark() argument
 * resolves per theme. These rows resolve the backdrop's mixed colour from the two token files:
 * tokens.css holds every light value, tokens-dark.css the light-dark(<light>, <dark>) pairs. In
 * dark the scrim must be no lighter than the dark ground and surfaces it sits over, so the page
 * dims instead of washing light.
 */
describe("backdrop dims in both themes (D-774)", () => {
  const lightValues = new Map<string, string>();
  for (const m of tokensCss.matchAll(/(--[\w-]+):\s*(#[0-9a-fA-F]{3,8})\s*;/g)) lightValues.set(m[1], m[2].toLowerCase());
  const darkValues = new Map<string, string>();
  for (const m of tokensDarkCss.matchAll(/(--[\w-]+):\s*light-dark\(\s*(#[0-9a-fA-F]{3,8})\s*,\s*(#[0-9a-fA-F]{3,8})\s*\)/g)) {
    darkValues.set(m[1], m[3].toLowerCase());
  }
  // A token never redeclared in dark keeps its light value in dark.
  const light = (name: string) => lightValues.get(name);
  const dark = (name: string) => darkValues.get(name) ?? lightValues.get(name);

  // D-793: one color-mix per theme inside light-dark(<light mix>, <dark mix>).
  function backdropMix(css: string) {
    const bare = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const rule = bare.match(/::backdrop\s*{([^}]*)}/);
    if (rule === null) return null;
    const one = /color-mix\(\s*in srgb\s*,\s*var\((--[\w-]+)\)\s+(\d+)%\s*,\s*([\w-]+)\s*\)/;
    const pair = rule[1].match(
      new RegExp(`background:\\s*light-dark\\(\\s*(${one.source})\\s*,\\s*(${one.source})\\s*\\)\\s*;`),
    );
    if (pair !== null) {
      const [, , lv, lp, lo, , dv, dp, dop] = pair;
      return { light: light(lv!), dark: dark(dv!), pct: Number(lp), darkPct: Number(dp), other: lo!, darkOther: dop! };
    }
    const single = rule[1].match(new RegExp(`background:\\s*${one.source}\\s*;`));
    if (single === null) return null;
    return { light: light(single[1]!), dark: dark(single[1]!), pct: Number(single[2]), darkPct: Number(single[2]), other: single[3]!, darkOther: single[3]! };
  }
  function luminance(hex: string) {
    const h = hex.replace("#", "");
    const ch = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
    const f = (v: number) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * f(ch[0]) + 0.7152 * f(ch[1]) + 0.0722 * f(ch[2]);
  }
  function dimsInDark(css: string) {
    const r = backdropMix(css);
    if (r === null || r.dark === undefined) return false;
    const under = ["--color-bg", "--color-surface", "--color-surface-sunken"].map((n) => dark(n)!);
    return under.every((u) => luminance(r.dark!) <= luminance(u));
  }

  it("light keeps the light ink at 40% with transparent", () => {
    const r = backdropMix(dialogCss);
    expect(r).not.toBeNull();
    expect(r!.light).toBe("#111827");
    expect(r!.pct).toBe(40);
    expect(r!.other).toBe("transparent");
  });

  it("dark mixes the ground at the pinned 75% with transparent (D-793)", () => {
    const r = backdropMix(dialogCss);
    expect(r).not.toBeNull();
    expect(r!.darkPct).toBe(75);
    expect(r!.darkOther).toBe("transparent");
    expect(r!.dark).toBe(dark("--color-bg"));
  });

  it("dark mixes a colour no lighter than the dark ground and surfaces", () => {
    expect(dimsInDark(dialogCss)).toBe(true);
  });

  it("planted control: the HEAD rule (var(--color-ink)) resolves paper in dark and fails", () => {
    const head = ".delete-dialog::backdrop {\n  background: color-mix(in srgb, var(--color-ink) 40%, transparent);\n}\n";
    expect(backdropMix(head)!.dark).toBe("#f4f5f9");
    expect(dimsInDark(head)).toBe(false);
  });
});
