/**
 * `UploadControl` — V-17, V-18, and D-15's advisory precheck.
 *
 * **These tests drive the REAL transport.** `UploadControl` calls `useUploadSession`,
 * which calls `uploadSession`, which constructs an `XMLHttpRequest`. Only the global
 * constructor is replaced, by {@link FakeXhr}, so every callback boundary in
 * `api/upload.ts` is genuinely exercised — the phase transitions being asserted are
 * the ones the production code performs, not ones a mocked hook was told to report.
 *
 * **What these tests CANNOT reach, recorded so nothing here is mistaken for it:**
 *  - **H-1** — a real multi-hundred-MB upload showing a moving bar that then flips to
 *    the indeterminate band. jsdom's `XMLHttpRequest` emits no `upload.onprogress`
 *    over real bytes; these tests fire the event by hand, which proves the WIRING and
 *    not the behaviour.
 *  - **H-3** — `webkitdirectory` actually selecting a folder. Measured: jsdom does not
 *    define `webkitdirectory` on `HTMLInputElement.prototype` at all. Only the
 *    graceful-degradation arm is automatable, and the supported arm below is STAGED
 *    (the property is defined by the test) — which is precisely why it is staged: with
 *    jsdom's default the "button is absent" assertion would be true because the
 *    feature is never detected, and would pass over a component that never renders the
 *    button under any condition.
 *  - **H-7** — a person seeing the new session card appear. `api/queries.test.ts`
 *    proves the invalidation wiring; only a human sees the card.
 * All three are routed to `05-UAT.md`.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { UploadControl } from "./UploadControl.tsx";
import uploadCss from "./UploadControl.css?raw";

/** `backend/limits.py`'s real 413, generated from the module's own resolved ceiling. */
const BODY_413 = {
  detail:
    "request body is 5368709120 bytes, above the 4294967296 this server accepts -- upload one session at a time, or ingest the folder in place with the folder route",
  measured_bytes: 5368709120,
  max_bytes: 4294967296,
};

type UploadHandlers = {
  onprogress?: (event: ProgressEvent) => void;
  onload?: () => void;
};

/** A hand-drivable `XMLHttpRequest`. Every boundary `api/upload.ts` uses is here. */
class FakeXhr {
  static last: FakeXhr | null = null;

  upload: UploadHandlers = {};
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;
  responseType = "";
  status = 0;
  response: unknown = null;
  sent: FormData | null = null;
  aborted = false;
  opened: [string, string] | null = null;

  constructor() {
    FakeXhr.last = this;
  }

  open(method: string, url: string) {
    this.opened = [method, url];
  }

  send(body: FormData) {
    this.sent = body;
  }

  abort() {
    this.aborted = true;
    this.onabort?.();
  }
}

const OriginalXhr = globalThis.XMLHttpRequest;

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function renderControl() {
  return render(<UploadControl />, { wrapper });
}

function makeFile(name: string, bytes: number): File {
  const file = new File(["x"], name);
  // jsdom computes `size` from the blob parts; the fixtures here are about the
  // SUMMARY LINE's arithmetic, so the size is overridden to a realistic figure
  // rather than shipping hundreds of megabytes into the test runner.
  Object.defineProperty(file, "size", { value: bytes });
  return file;
}

/** Put files on the hidden input the way a native picker would. */
function choose(testId: string, files: File[]) {
  const input = screen.getByTestId(testId) as HTMLInputElement;
  fireEvent.change(input, { target: { files } });
}

/**
 * The canonical ref-drive selection, with the REAL basenames from `fixtures/`.
 *
 * **These are not decorative (CR-02).** The previous fixture was
 * `session.meta` / `track.gpsjson` / `capture-01.csv`, which follows the collector's
 * naming not at all — no `-YYYYmmdd-HHMMSS` stamp, no shared `{name}-` prefix. Over
 * those names any derivation rule looks as good as any other, which is the second
 * reason the name assertion below could not fail before: the selection could not
 * exhibit the prefix relationship `backend/staging.py::_require_allowed` enforces.
 * These eight are `sorted(FIXTURES.iterdir())` verbatim.
 */
const REF_BASENAMES = [
  "ref-drive-01.cap",
  "ref-drive-01.csv",
  "ref-drive-01.gps",
  "ref-drive-01_kismet.netxml",
  "ref-drive-01_log.csv",
  "ref-drive-20210417-093000.gpsjson",
  "ref-drive-20210417-093000.meta",
  "ref-drive-20210417-093000.sha256",
];

/** The name `cli.derive_name` computes for that folder, and the server's prefix. */
const REF_NAME = "ref-drive";

const completeSelection = () =>
  REF_BASENAMES.map((base, i) => makeFile(base, i === 0 ? 34_000_000 : 1_024));

/** Increments only — no `.gpsjson`, which is what the precheck warns about. */
const noTrackSelection = () =>
  REF_BASENAMES.filter((b) => !b.endsWith(".gpsjson")).map((base, i) =>
    makeFile(base, i === 0 ? 34_000_000 : 1_024),
  );

/** No stamped `.meta` at all: the legacy path where the CLI demands `--name`. */
const unstampedSelection = () => [
  makeFile("session.meta", 1_024),
  makeFile("capture-01.csv", 34_000_000),
];

/** Start an upload and return the fake XHR now in flight. */
async function startUpload(files: File[]) {
  renderControl();
  choose("upload-file-input", files);
  fireEvent.click(screen.getByTestId("upload-submit"));
  await waitFor(() => expect(FakeXhr.last).not.toBeNull());
  return FakeXhr.last!;
}

beforeEach(() => {
  FakeXhr.last = null;
  globalThis.XMLHttpRequest = FakeXhr as unknown as typeof XMLHttpRequest;
});

afterEach(() => {
  globalThis.XMLHttpRequest = OriginalXhr;
  vi.useRealTimers();
});

describe("UploadControl — pickers and the advisory precheck (D-15)", () => {
  it("does not render the folder button where webkitdirectory is unsupported", () => {
    // jsdom's real default. No staging: the feature genuinely is not there.
    expect("webkitdirectory" in HTMLInputElement.prototype).toBe(false);
    renderControl();
    expect(screen.queryByTestId("upload-folder-button")).toBeNull();
    expect(screen.queryByText("Pick a folder instead")).toBeNull();
  });

  it("renders the folder button where webkitdirectory IS supported", () => {
    // STAGED, and the staging is the point: without this arm the assertion above is
    // true of a component that never renders the button under any condition.
    Object.defineProperty(HTMLInputElement.prototype, "webkitdirectory", {
      value: false,
      configurable: true,
      writable: true,
    });
    try {
      renderControl();
      expect(screen.getByTestId("upload-folder-button").textContent).toBe(
        "Pick a folder instead",
      );
      // ...and the input it drives carries the attribute, set through the DOM rather
      // than through a JSX prop React would not recognise.
      const input = screen.getByTestId("upload-folder-input");
      expect(input.hasAttribute("webkitdirectory")).toBe(true);
    } finally {
      delete (HTMLInputElement.prototype as unknown as Record<string, unknown>)
        .webkitdirectory;
    }
  });

  it("summarises the selection", () => {
    renderControl();
    choose("upload-file-input", completeSelection());
    expect(screen.getByTestId("upload-summary").textContent).toBe(
      "8 files selected · 34 MB",
    );
  });

  it("warns when no .gpsjson is selected, and does NOT block the upload", () => {
    renderControl();
    choose("upload-file-input", noTrackSelection());

    const notice = screen.getByTestId("upload-precheck");
    expect(notice.textContent).toContain("This may not be a complete session");
    expect(notice.textContent).toContain(
      "No .gpsjson was selected. Without a GPS track, nothing in this session can be positioned. Upload anyway, or pick the whole session folder.",
    );

    // D-15 / T-05-47: advisory ONLY. The server is the authority; a client precheck
    // that disabled submit would be the client granting itself authorisation.
    const submit = screen.getByTestId("upload-submit") as HTMLButtonElement;
    expect(submit.disabled).toBeFalsy();
  });

  it("shows no warning for a complete selection", () => {
    renderControl();
    choose("upload-file-input", completeSelection());
    expect(screen.queryByTestId("upload-precheck")).toBeNull();
  });

  it("posts V-19's pinned multipart shape, and the name the SERVER can accept", async () => {
    const xhr = await startUpload(completeSelection());
    expect(xhr.opened).toEqual(["POST", "/ingest"]);
    const body = xhr.sent!;
    expect(body.getAll("files")).toHaveLength(8);

    // THE VALUE, not its type (CR-02 / WR-05a). The assertion here was
    // `expect(typeof body.get("name")).toBe("string")`, which passes for every string
    // including the one the server always refuses -- and it did: the old rule derived
    // `ref-drive-01` from the first file's stem, and `POST /ingest` answered 400.
    expect(body.get("name")).toBe(REF_NAME);

    // The server's OWN rule, restated as the discriminator. `_require_allowed` refuses
    // any part whose basename does not begin with `${name}-`, so this is the property
    // that decides whether the upload can succeed at all -- and note it is checked
    // against the name actually in the body, not against the literal, so a wrong name
    // cannot satisfy it.
    const posted = body.get("name") as string;
    const parts = body.getAll("files") as File[];
    expect(parts.length).toBeGreaterThan(0);
    for (const file of parts) {
      expect(file.name.startsWith(`${posted}-`)).toBe(true);
    }

    // The browser never sends `folder` — that names a path the SERVER can see.
    expect(body.get("folder")).toBeNull();
  });

  it("prefills the name field from the .meta stamp, and it stays editable (D-15)", () => {
    renderControl();
    choose("upload-file-input", completeSelection());
    const field = screen.getByTestId("upload-name-input") as HTMLInputElement;
    expect(field.value).toBe(REF_NAME);
    // Editable even when prefilled: the derivation is a guess and the server is the
    // authority, so the operator must be able to correct it.
    expect(field.disabled).toBe(false);
    expect(field.readOnly).toBe(false);
  });

  it("posts the operator's edit, not the derivation", async () => {
    renderControl();
    choose("upload-file-input", completeSelection());
    fireEvent.change(screen.getByTestId("upload-name-input"), {
      target: { value: "renamed-by-hand" },
    });
    fireEvent.click(screen.getByTestId("upload-submit"));
    await waitFor(() => expect(FakeXhr.last).not.toBeNull());
    expect(FakeXhr.last!.sent!.get("name")).toBe("renamed-by-hand");
  });

  it("leaves the name empty and refuses to submit when nothing is derivable", () => {
    // The CLI raises here and demands `--name`; the browser has no `--name`, so the
    // field is empty and required. It must NOT guess: a fabricated name would be this
    // component inventing an identifier for the operator's capture.
    renderControl();
    choose("upload-file-input", unstampedSelection());
    expect(
      (screen.getByTestId("upload-name-input") as HTMLInputElement).value,
    ).toBe("");
    const submit = screen.getByTestId("upload-submit") as HTMLButtonElement;
    expect(submit.disabled).toBe(true);

    // ...and it becomes submittable once the operator supplies one, so the assertion
    // above is about the missing name and not about a button that is never enabled.
    fireEvent.change(screen.getByTestId("upload-name-input"), {
      target: { value: "typed-by-hand" },
    });
    expect(
      (screen.getByTestId("upload-submit") as HTMLButtonElement).disabled,
    ).toBe(false);
  });

  it("leaves the name empty when the selection holds more than one session", () => {
    renderControl();
    choose("upload-file-input", [
      makeFile("ref-drive-20210417-093000.meta", 1_024),
      makeFile("drive-to-ogden-20310417-101500.meta", 1_024),
    ]);
    expect(
      (screen.getByTestId("upload-name-input") as HTMLInputElement).value,
    ).toBe("");
  });

  it("re-derives the name when a different session is picked", () => {
    renderControl();
    choose("upload-file-input", completeSelection());
    expect(
      (screen.getByTestId("upload-name-input") as HTMLInputElement).value,
    ).toBe(REF_NAME);

    // A stale name here would have the server refuse every part of the NEW selection
    // against the OLD prefix -- CR-02's failure reached by a different route.
    choose("upload-file-input", [
      makeFile("drive-to-ogden-20310417-101500.meta", 1_024),
      makeFile("drive-to-ogden-01.cap", 2_048),
    ]);
    expect(
      (screen.getByTestId("upload-name-input") as HTMLInputElement).value,
    ).toBe("drive-to-ogden");
  });
});

describe("UploadControl — the two phases (D-14)", () => {
  it("Phase A renders a determinate bar with real bytes and a percentage", async () => {
    const xhr = await startUpload(completeSelection());

    act(() => {
      xhr.upload.onprogress?.({
        lengthComputable: true,
        loaded: 214_000_000,
        total: 412_000_000,
      } as ProgressEvent);
    });

    expect(screen.getByTestId("upload-status").textContent).toBe(
      "Uploading — 214 MB of 412 MB (52%)",
    );
    const bar = screen.getByTestId("upload-bar-fill");
    expect(bar.getAttribute("style")).toContain("52%");
  });

  it("V-17: Phase B says Ingesting and shows NO percentage", async () => {
    const xhr = await startUpload(completeSelection());

    // Phase A first, so the percentage genuinely existed and then went away. Without
    // this the absence claim could hold over a component that never shows one at all.
    act(() => {
      xhr.upload.onprogress?.({
        lengthComputable: true,
        loaded: 214_000_000,
        total: 412_000_000,
      } as ProgressEvent);
    });
    expect(screen.getByTestId("upload-status").textContent).toMatch(/%/);

    // Last byte sent -> Phase B.
    act(() => {
      xhr.upload.onload?.();
    });

    const status = screen.getByTestId("upload-status");
    expect(status.textContent).toMatch(/Ingesting/);

    // SCOPED arm first, so a failure names the element it is about (05-09's measured
    // lesson: a container-wide absence assertion goes red on a neighbouring cell).
    expect(status.textContent).not.toMatch(/%/);

    // WHOLE-CONTROL arm, on `textContent` and deliberately not on `innerHTML`: the
    // indeterminate band is positioned with a CSS percentage in a `style` ATTRIBUTE,
    // which `innerHTML` would surface and `textContent` correctly ignores. The point
    // is what the operator READS.
    expect(screen.getByTestId("upload-control").textContent).not.toMatch(/%/);

    // WR-04: the Phase-B transition is ANNOUNCED. Neither `role="status"` nor
    // `aria-live` appeared anywhere in this component, so a screen-reader user got no
    // signal that the multi-minute wait had begun -- and Phase B is the phase whose
    // whole justification is that liveness is the only honest signal available.
    const announce = screen.getByTestId("upload-announce");
    expect(announce.getAttribute("role")).toBe("status");
    expect(announce.getAttribute("aria-live")).toBe("polite");
    expect(announce.textContent).toBe("Ingesting — this can take several minutes");

    // The live region is hidden by the SHARED `.visually-hidden` utility in
    // global.css, not by declarations of its own -- the clip technique exists in
    // exactly one place in the tree. jsdom loads no stylesheet, so every other
    // assertion in this file stays green whether that class is present or not:
    // drop it and the region renders as visible body text next to the phase line
    // it duplicates, and nothing else in the suite would notice. This is the only
    // arm that would. It asserts the CLASS, which is the part this component owns;
    // that the class still clips is global.css's property, guarded by the
    // one-copy census over frontend/src.
    expect(announce.classList.contains("visually-hidden")).toBe(true);
  });

  it("WR-04: the announcement changes ONCE per phase, not on every progress tick", async () => {
    const xhr = await startUpload(completeSelection());
    const announce = screen.getByTestId("upload-announce");

    // The live region is in the DOM before Phase A even reports, which is what lets
    // assistive technology observe the change at all.
    expect(announce.textContent).toBe("Uploading");

    // Three progress events at different byte counts. The VISIBLE line must move --
    // otherwise this proves nothing about ticking -- and the ANNOUNCED text must not.
    const seenVisible = new Set<string>();
    for (const loaded of [100_000_000, 214_000_000, 330_000_000]) {
      act(() => {
        xhr.upload.onprogress?.({
          lengthComputable: true,
          loaded,
          total: 412_000_000,
        } as ProgressEvent);
      });
      seenVisible.add(screen.getByTestId("upload-status").textContent ?? "");
      expect(screen.getByTestId("upload-announce").textContent).toBe("Uploading");
    }
    expect(seenVisible.size).toBe(3);

    // The visible ticking text is explicitly NOT a live region, which is the other
    // half of the requirement.
    expect(screen.getByTestId("upload-status").getAttribute("aria-live")).toBe(
      "off",
    );

    act(() => {
      xhr.upload.onload?.();
    });
    expect(screen.getByTestId("upload-announce").textContent).toBe(
      "Ingesting — this can take several minutes",
    );
    expect(screen.getByTestId("upload-elapsed").getAttribute("aria-live")).toBe(
      "off",
    );
  });

  it("Phase B ticks an elapsed time, which is the only honest liveness signal", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const xhr = await startUpload(completeSelection());

    act(() => {
      xhr.upload.onload?.();
    });
    expect(screen.getByTestId("upload-elapsed").textContent).toBe("Elapsed 0m 0s");

    act(() => {
      vi.advanceTimersByTime(74_000);
    });
    expect(screen.getByTestId("upload-elapsed").textContent).toBe("Elapsed 1m 14s");

    // And still no percentage after a minute of waiting.
    expect(screen.getByTestId("upload-control").textContent).not.toMatch(/%/);
  });

  it("offers cancel during Phase A only, because that is where it is truthful", async () => {
    const xhr = await startUpload(completeSelection());

    act(() => {
      xhr.upload.onprogress?.({
        lengthComputable: true,
        loaded: 1,
        total: 412_000_000,
      } as ProgressEvent);
    });
    expect(screen.getByTestId("upload-cancel")).toBeTruthy();

    act(() => {
      xhr.upload.onload?.();
    });
    // Past the last byte the server finishes ingesting regardless (D-53), so a cancel
    // control here would claim an effect it does not have.
    expect(screen.queryByTestId("upload-cancel")).toBeNull();
  });
});

describe("UploadControl — the control resets on success (WR-02, UI-SPEC section 6)", () => {
  /** A minimal but REAL-SHAPED 200 body: `uploadSession` resolves `xhr.response`. */
  const REPORT_200 = { session_key: "ref-drive-2025-09-16", tier: 0 };

  async function succeed() {
    const xhr = await startUpload(completeSelection());
    act(() => {
      xhr.status = 200;
      xhr.response = REPORT_200;
      xhr.onload?.();
    });
    return xhr;
  }

  it("clears the selection, so a second click cannot re-post the same session", async () => {
    await succeed();

    // THE ASSERTION WR-02 NAMES. `files` was only ever set from `accept`, so this line
    // survived a successful upload and the operator still saw `8 files selected · …`
    // above a live button. Pressing it re-posted the identical selection and earned
    // `UNIQUE constraint failed: session.session_key` for a session that had landed.
    await waitFor(() =>
      expect(screen.queryByTestId("upload-summary")).toBeNull(),
    );
    expect(screen.queryByTestId("upload-name-input")).toBeNull();
  });

  it("confirms what landed, naming the key the SERVER returned", async () => {
    await succeed();
    const line = await screen.findByTestId("upload-success");
    expect(line.textContent).toContain(REPORT_200.session_key);
    // Announced once, not silently: the operator otherwise has no signal at all that
    // the multi-minute Phase B ended in success.
    expect(line.getAttribute("role")).toBe("status");
    expect(line.getAttribute("aria-live")).toBe("polite");
  });

  it("clearing is driven by SUCCESS, not by the request merely settling", async () => {
    // The discriminator: a refused upload must NOT clear the selection, or the reset
    // above would pass over a control that throws the operator's selection away
    // whenever anything finishes.
    const xhr = await startUpload(completeSelection());
    act(() => {
      xhr.status = 413;
      xhr.response = BODY_413;
      xhr.onload?.();
    });
    await screen.findByTestId("error-panel-message");
    expect(screen.getByTestId("upload-summary")).not.toBeNull();
    expect(screen.queryByTestId("upload-success")).toBeNull();
  });
});

describe("UploadControl — refusals reach the operator unaltered (V-18, D-17)", () => {
  it("V-18: a real 413 body renders its exact sentence in the DOM", async () => {
    const xhr = await startUpload(completeSelection());

    act(() => {
      xhr.status = 413;
      xhr.response = BODY_413;
      xhr.onload?.();
    });

    const message = await screen.findByTestId("error-panel-message");
    // Strict equality against the FULL server string. Not a prefix, not a case
    // variant, not a truncation.
    expect(message.textContent).toBe(BODY_413.detail);
  });

  it("offers no retry on a refused upload", async () => {
    const xhr = await startUpload(completeSelection());
    act(() => {
      xhr.status = 413;
      xhr.response = BODY_413;
      xhr.onload?.();
    });
    await screen.findByTestId("error-panel-message");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("states the transport fact when no answer arrived at all", async () => {
    const xhr = await startUpload(completeSelection());
    act(() => {
      xhr.onerror?.();
    });
    const node = await screen.findByTestId("upload-transport-error");
    expect(node.textContent).toBe(
      "the connection to the PROWL server was lost",
    );
  });
});

describe("UploadControl — ingest warnings reach the operator (INT-1)", () => {
  const KEY = "ref-drive-2025-09-16";
  const TZ_WARN =
    "session.meta has no tz offset; fell back to the default offset, so sightings may not join the GPS track";
  const BEACON_WARN = "capture-01.csv: could not parse 3 beacon rows";

  async function succeedWith(report: Record<string, unknown>) {
    const xhr = await startUpload(completeSelection());
    act(() => {
      xhr.status = 200;
      xhr.response = report;
      xhr.onload?.();
    });
    return screen.findByTestId("upload-success");
  }

  it("shows the unchanged line and no list when there are no warnings", async () => {
    const el = await succeedWith({ session_key: KEY, tier: 0, warnings: [] });
    expect(el.textContent).toBe(
      `Ingested — ${KEY} is in the session list below.`,
    );
    expect(screen.queryByTestId("upload-warnings")).toBeNull();
    expect(el.textContent).not.toContain("warning");
    expect(el.querySelector(".upload__warned-glyph")).toBeNull();
  });

  it("lists every warning verbatim inside the live region", async () => {
    const el = await succeedWith({
      session_key: KEY,
      tier: 1,
      warnings: [TZ_WARN, BEACON_WARN],
    });
    expect(el.textContent).toContain("Ingested with 2 warnings");
    expect(el.textContent).toContain(KEY);
    const list = screen.getByTestId("upload-warnings");
    const items = Array.from(list.querySelectorAll("li"));
    expect(items.map((li) => li.textContent)).toEqual([TZ_WARN, BEACON_WARN]);
    expect(el.getAttribute("role")).toBe("status");
    expect(el.getAttribute("aria-live")).toBe("polite");
    expect(el.contains(list)).toBe(true);
    const glyph = el.querySelector(".upload__warned-glyph");
    expect(glyph?.textContent).toBe("!");
    expect(glyph?.getAttribute("aria-hidden")).toBe("true");
  });

  it("uses the singular for one warning", async () => {
    const el = await succeedWith({
      session_key: KEY,
      tier: 1,
      warnings: [TZ_WARN],
    });
    expect(el.textContent).toContain("Ingested with 1 warning ");
    expect(el.textContent).not.toContain("1 warnings");
  });

  it("renders HTML-looking warnings as literal text", async () => {
    const evil = "<b>bold</b> & <img src=x onerror=alert(1)>";
    await succeedWith({ session_key: KEY, tier: 1, warnings: [evil] });
    const li = screen.getByTestId("upload-warnings").querySelector("li")!;
    expect(li.textContent).toBe(evil);
    expect(li.querySelector("b")).toBeNull();
    expect(li.querySelector("img")).toBeNull();
  });
});

describe("UploadControl.css", () => {
  // vitest stubs CSS imports to "" unless `test.css: true` is set; `cssBlock` fails by
  // NAME on an absent selector so neither check can go vacuous over an empty string.
  function cssBlock(selector: string): string {
    const start = uploadCss.indexOf(`${selector} {`);
    expect(
      start,
      `${selector} is not declared in UploadControl.css`,
    ).toBeGreaterThan(-1);
    return uploadCss.slice(start, uploadCss.indexOf("}", start));
  }

  it("styles the warned confirmation with the warning tokens", () => {
    expect(cssBlock(".upload__warned")).toContain("--color-warning-tint");
    expect(cssBlock(".upload__warned-heading")).toContain("--color-warning");
  });

  it("replaces the translating band under prefers-reduced-motion: reduce", () => {
    expect(uploadCss.length, "UploadControl.css imported empty").toBeGreaterThan(
      100,
    );
    // The band genuinely animates outside the query, so the override turns something
    // off rather than being the only declaration in the file.
    expect(cssBlock(".upload__bar-band")).toMatch(/animation:/);

    expect(uploadCss).toContain("@media (prefers-reduced-motion: reduce)");
    const reduced = uploadCss.slice(
      uploadCss.indexOf("@media (prefers-reduced-motion: reduce)"),
    );
    expect(reduced).toMatch(/animation:\s*none/);
    // ...and the static replacement the spec asks for is in that same block.
    expect(reduced).toContain("--color-accent-tint");
  });

  it("D-722: the progress track, fill and band are square (--radius-bar), not --radius-xs", () => {
    for (const sel of [".upload__bar", ".upload__bar-fill", ".upload__bar-band"]) {
      const block = cssBlock(sel);
      expect(block, sel).toMatch(/border-radius:\s*var\(--radius-bar\)/);
    }
    expect(uploadCss).not.toContain("--radius-xs");
  });

  it("G1-10: the link reads --color-text-accent; the fill keeps the reserved --color-accent", () => {
    expect(cssBlock(".upload__link")).toMatch(
      /color:\s*var\(--color-text-accent\)/,
    );
    expect(cssBlock(".upload__bar-fill")).toMatch(
      /background:\s*var\(--color-accent\)/,
    );
  });

  it("S1 artboard: the text button is bare at rest and underlines on hover", () => {
    expect(cssBlock(".upload__link")).toMatch(/text-decoration:\s*none/);
    expect(cssBlock(".upload__link:hover")).toMatch(/text-decoration:\s*underline/);
  });
});
