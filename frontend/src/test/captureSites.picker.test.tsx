/**
 * Phase 14 (ESS-03): option labels, picker titles, the posture heading and upload messages
 * show escaped session names and keys (D-369, D-370). The upload name input stays raw, with
 * an escaped CaptureText line beside it when the name holds an escapable character (WR-02).
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PqcPosture as PqcPostureT, ReportScope, SessionCard } from "../api/types.ts";
import { ScopePicker } from "../components/ScopePicker.tsx";
import { UploadControl } from "../components/UploadControl.tsx";
import { selectorOption } from "../format/posture.ts";
import { PqcPosture } from "../routes/PqcPosture.tsx";
import { expectCaptureRendered, hasLiveCaptureChar } from "./captureAssertions.ts";
import { cardHappy, hostileCaptureName, hostileRlo, postureRef } from "./fixtures.ts";

const BS = String.fromCharCode(92);

afterEach(cleanup);

describe("selectorOption", () => {
  it("hostile name without a start is escaped", () => {
    const out = selectorOption({ name: hostileCaptureName, local_start: null });
    expect(hasLiveCaptureChar(out)).toBe(false);
    expect(out).toContain(BS + "x1b");
  });

  it("hostile name with a start is escaped", () => {
    const out = selectorOption({ name: hostileCaptureName, local_start: "2025-09-16T19:42:00" });
    expect(hasLiveCaptureChar(out)).toBe(false);
    expect(out).toContain(BS + "x1b");
  });
});

describe("ScopePicker", () => {
  it("hostile unlisted key has an escaped label and title", () => {
    const value: ReportScope = { kind: "sessions", sessions: [hostileCaptureName] };
    render(
      <ScopePicker label="Scope A" value={value} sessions={undefined} onChange={vi.fn()} />,
    );
    const trigger = document.querySelector("button.scope-picker__button") as HTMLButtonElement;
    expect(hasLiveCaptureChar(trigger.textContent ?? "")).toBe(false);
    fireEvent.click(trigger);
    const label = document.querySelector("label.scope-picker__option") as HTMLElement;
    expect(label).not.toBeNull();
    expect(hasLiveCaptureChar(label.textContent ?? "")).toBe(false);
    expect(hasLiveCaptureChar(label.getAttribute("title") ?? "")).toBe(false);
    expect(label.getAttribute("title")).toContain(BS + "x1b");
  });
});

const fetchMock = vi.fn();

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

describe("PqcPosture", () => {
  beforeEach(() => {
    globalThis.fetch = fetchMock as unknown as typeof fetch;
  });
  afterEach(() => fetchMock.mockReset());

  async function renderHostile() {
    const cards: SessionCard[] = [
      { ...cardHappy, session_id: 1, name: hostileCaptureName, local_start: null },
    ];
    const posture: PqcPostureT = { ...postureRef, session_id: 1, name: hostileCaptureName };
    fetchMock.mockImplementation((url: string) =>
      Promise.resolve(json(url.endsWith("/pqc") ? posture : cards)),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={["/app/sessions/1/pqc"]}>
          <Routes>
            <Route path="/sessions/:id/pqc" element={<PqcPosture />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getByTestId("pqc-posture-header")).toBeTruthy());
    return view;
  }

  it("hostile name heading renders as capture text", async () => {
    await renderHostile();
    const h = screen.getByTestId("pqc-posture-header").querySelector("h2") as HTMLElement;
    expectCaptureRendered(h, hostileCaptureName);
  });

  it("hostile name option text has no live character", async () => {
    await renderHostile();
    const options = Array.from(document.querySelectorAll("option"));
    expect(options.length).toBeGreaterThan(0);
    for (const o of options) expect(hasLiveCaptureChar(o.textContent ?? "")).toBe(false);
  });
});

class FakeXhr {
  static last: FakeXhr | null = null;
  upload: Record<string, unknown> = {};
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;
  responseType = "";
  status = 0;
  response: unknown = null;
  constructor() {
    FakeXhr.last = this;
  }
  open() {}
  send() {}
  abort() {}
}

const OriginalXhr = globalThis.XMLHttpRequest;

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const selection = () =>
  [
    "ref-drive-01.csv",
    "ref-drive-20210417-093000.gpsjson",
    "ref-drive-20210417-093000.meta",
  ].map((n) => new File(["x"], n));

describe("UploadControl", () => {
  beforeEach(() => {
    FakeXhr.last = null;
    globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest;
  });
  afterEach(() => {
    globalThis.XMLHttpRequest = OriginalXhr;
  });

  function pick() {
    render(<UploadControl />, { wrapper });
    const input = screen.getByTestId("upload-file-input") as HTMLInputElement;
    fireEvent.change(input, { target: { files: selection() } });
  }

  it("hostile session_key in the success message is escaped", async () => {
    pick();
    fireEvent.click(screen.getByTestId("upload-submit"));
    await waitFor(() => expect(FakeXhr.last).not.toBeNull());
    const xhr = FakeXhr.last!;
    act(() => {
      xhr.status = 200;
      xhr.response = { session_key: hostileRlo, tier: 0, warnings: [] };
      xhr.onload?.();
    });
    const el = await screen.findByTestId("upload-success");
    expect(hasLiveCaptureChar(el.textContent ?? "")).toBe(false);
    expect(el.textContent).toContain(BS + "u202e");
  });

  it("the name input keeps the raw derived name (recorded exemption)", () => {
    pick();
    const input = screen.getByTestId("upload-name-input") as HTMLInputElement;
    expect(input.value).toBe("ref-drive");
    expect(screen.queryByTestId("upload-name-escaped")).toBeNull();
  });

  it("a hostile derived name stays raw in the box and is shown escaped beside it (WR-02)", () => {
    // Built from code points so no live character is typed in this file.
    const stem = "a" + String.fromCodePoint(0x1b) + "c" + String.fromCodePoint(0x202e) + "eman";
    render(<UploadControl />, { wrapper });
    const files = [`${stem}-01.csv`, `${stem}-20210417-093000.meta`].map((n) => new File(["x"], n));
    fireEvent.change(screen.getByTestId("upload-file-input"), { target: { files } });
    const input = screen.getByTestId("upload-name-input") as HTMLInputElement;
    expect(input.value).toBe(stem);
    const line = screen.getByTestId("upload-name-escaped");
    expect(input.getAttribute("aria-describedby")).toContain("upload-name-escaped");
    const bdi = line.querySelector("bdi");
    expect(bdi).not.toBeNull();
    expectCaptureRendered(bdi!, stem);
    expect(line.textContent).toContain(BS + "u202e");
  });
});
