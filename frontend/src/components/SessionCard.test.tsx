/**
 * `SessionCard` -- SESS-02 / SESS-03 / SESS-05, and the home of **V-15** and **V-16**.
 *
 * ON SCOPING, AND A TRAP THIS FILE WALKED INTO. V-16's plain-language form is "the
 * card's text contains `no GPS track` and does not contain `0% located`". The presence
 * arm is safe against the whole card. **The absence arm is not**, and the reason is
 * measured rather than theoretical: `cardNoTrack` carries `gps_gaps: 0` -- a genuine,
 * recorded zero -- so the stat strip's concatenated `textContent` reads
 *
 *     ...Restarts0GPS gaps0% located⊘ no GPS track...
 *
 * and CONTAINS the substring `0% located` purely from the `GPS gaps` value running
 * into the next cell's label. A whole-card `not.toContain("0% located")` is therefore
 * RED against correct code -- a false alarm that an executor would "fix" by mangling a
 * correct render. The absence arm is scoped to the `% located` cell, where it means
 * what V-16 says it means, and it is checked to still discriminate: the mutation that
 * renders the percentage for a trackless session makes that cell read
 * `% located` + `0.0%`, which contains `0%`, and the test goes red on it.
 *
 * ON ORDER. V-15 compares an ORDERED ARRAY of the six label nodes. A per-label
 * `toContain` would pass against any permutation, and a permutation is exactly the
 * defect -- `Restarts` and `GPS gaps` swapped would put an unknown-capable figure
 * under the wrong name with no other visible symptom.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";

import { SessionCard } from "./SessionCard.tsx";
import cardCss from "./SessionCard.css?raw";
import { escapeCapture } from "../format/captureText.ts";
import {
  CROSSCHECK_NA_TEXT,
  CROSSCHECK_UNKNOWN_TEXT,
  CROSSCHECK_UNKNOWN_TITLE,
  crossCheckTitle,
  figuresText,
  timingText,
  timingTitle,
  verdictLead,
} from "../format/crossCheck.ts";
import { hostileRlo } from "../test/fixtures.ts";
import { hasLiveCaptureChar } from "../test/captureAssertions.ts";
import { ALERTS_AIRODUMP_REASON, ALERTS_NO_TABLE_REASON, ALERTS_PRE_V3_REASON, META_OFFSET_UNUSABLE } from "../format/collector.ts";
import type { SessionCard as SessionCardData } from "../api/types.ts";
import {
  cardHappy,
  cardKismet,
  cardKismetNoRoute,
  cardKismetNotCrossChecked,
  cardKismetPartly,
  cardKismetDisagrees,
  cardKismetTooFew,
  cardNoMeta,
  cardNoTrack,
  cardPlaceholderNoBssid,
  cardStationsOnlyPlaceholder,
  cardWithBothPlaceholders,
  cardWithBroadcastPlaceholder,
  cardWithPlaceholder,
} from "../test/fixtures.ts";

/** UI-SPEC section 3(c), wireframe order. Reordering two of these is the defect. */
const EXPECTED_STAT_LABELS = [
  "APs",
  "5 GHz",
  "Clients",
  "Restarts",
  "GPS gaps",
  "% located",
  "Alerts",
];

function renderCard(card: SessionCardData) {
  const { container } = render(
    // The basename matches the real mount (D-18, main.tsx). It is not decoration:
    // the card's `to` values are router-relative, so a bare MemoryRouter would
    // render `/sessions/1/map` -- the un-prefixed path that returns GeoJSON -- and
    // the href assertions below would be checking a link the browser never sees.
    <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
      <SessionCard card={card} />
    </MemoryRouter>,
  );
  const q = (sel: string): HTMLElement => {
    const el = container.querySelector(sel);
    if (el === null) throw new Error(`SessionCard rendered no ${sel}`);
    return el as HTMLElement;
  };
  return { container, q, text: container.textContent ?? "" };
}

function statLabels(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll(".stat__label")).map(
    (n) => n.textContent ?? "",
  );
}

describe("SessionCard stat strip (SESS-03)", () => {
  it("V-15: renders the six stat labels in document order", () => {
    const { container } = renderCard(cardHappy);
    expect(statLabels(container)).toEqual(EXPECTED_STAT_LABELS);
  });

  it("V-15: the order holds for every fixture, not only the happy path", () => {
    for (const card of [cardNoMeta, cardNoTrack]) {
      const { container } = render(
        <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
          <SessionCard card={card} />
        </MemoryRouter>,
      );
      expect(statLabels(container)).toEqual(EXPECTED_STAT_LABELS);
    }
  });

  it("renders the happy-path figures with thousands grouping", () => {
    const { q } = renderCard(cardHappy);
    expect(q('[data-testid="stat-aps"] .stat__value').textContent).toBe("3,706");
    expect(q('[data-testid="stat-aps_5ghz"] .stat__value').textContent).toBe("3,651");
    expect(q('[data-testid="stat-clients"] .stat__value').textContent).toBe("728");
    expect(q('[data-testid="stat-airodump_restarts"] .stat__value').textContent).toBe("2");
    expect(q('[data-testid="stat-gps_gaps"] .stat__value').textContent).toBe("7");
  });
});

describe("SessionCard and the no-GPS-track state (V-16 / D-12)", () => {
  it("V-16: `has_track: false` renders `no GPS track`", () => {
    const { text } = renderCard(cardNoTrack);
    expect(text).toContain("no GPS track");
  });

  it("V-16: and the `% located` cell never says `0% located`", () => {
    // "there was no track to position from" and "nothing could be positioned" are
    // different facts. `0% located` asserts the second, which did not happen.
    const { q } = renderCard(cardNoTrack);
    const cell = q('[data-testid="stat-located"]');
    expect(cell.textContent).not.toContain("0%");
    expect(cell.textContent).toContain("no GPS track");
    // Nor is it the unknown marker: this is a KNOWN state, not a missing value.
    expect(cell.textContent).not.toContain("—");
  });

  it("the no-track cell is Body-sized, because it is a state and not a figure", () => {
    const { q } = renderCard(cardNoTrack);
    const value = q('[data-testid="stat-located"] .stat__value');
    expect(value.className).toContain("stat__value--state");
  });

  it("`has_track: true` renders the percentage with the tier split in its title", () => {
    const { q } = renderCard(cardHappy);
    const value = q('[data-testid="stat-located"] .stat__value');
    expect(value.textContent).toBe("91.2%");
    expect(value.getAttribute("title")).toBe(
      "84.8% track, 6.4% interpolated, 0.0% native, 8.8% unlocated",
    );
  });
});

describe("SessionCard and the missing .meta (D-09 / D-19)", () => {
  it("`Restarts` renders the unknown marker and NEVER a 0", () => {
    const { q } = renderCard(cardNoMeta);
    const cell = q('[data-testid="stat-airodump_restarts"]');
    expect(cell.textContent).toContain("—");
    expect(cell.textContent).not.toContain("0");
    expect(q('[data-testid="stat-airodump_restarts"] .unknown').getAttribute("title")).toBe(
      "no .meta in this session folder",
    );
  });

  it("`GPS gaps` renders the unknown marker and NEVER a 0", () => {
    const { q } = renderCard(cardNoMeta);
    const cell = q('[data-testid="stat-gps_gaps"]');
    expect(cell.textContent).toContain("—");
    expect(cell.textContent).not.toContain("0");
  });

  it("a REAL zero still renders as 0 -- the inverse error is also a lie", () => {
    // cardNoTrack recorded 0 restarts and 0 gaps. Routing those through the unknown
    // marker would discard a measurement, which is D-09 run backwards.
    const { q } = renderCard(cardNoTrack);
    expect(q('[data-testid="stat-airodump_restarts"] .stat__value').textContent).toBe("0");
    expect(q('[data-testid="stat-gps_gaps"] .stat__value').textContent).toBe("0");
  });

  it("the identity line's date and duration are unknown, not back-filled", () => {
    const { q } = renderCard(cardNoMeta);
    const meta = q(".session-card__meta");
    // A local_start derived from start_utc would tell the operator they drove at a
    // time they did not (T-03-36); both are null here and neither is invented.
    expect(meta.textContent).toBe("— · — · 0.0 mi");
    expect(
      Array.from(meta.querySelectorAll(".unknown")).map((n) => n.getAttribute("title")),
    ).toEqual([
      "no .meta in this session folder",
      "no .meta in this session folder",
    ]);
  });
});

describe("SessionCard identity row (SESS-02 / D-10)", () => {
  it("renders the wireframe's exact identity line", () => {
    const { q } = renderCard(cardHappy);
    expect(q(".session-card__name").textContent).toBe("ref-drive");
    expect(q(".session-card__meta").textContent).toBe(
      "Tue 16 Sep 2025, 7:42 PM · 1h 57m · 18.0 mi",
    );
  });

  it("carries the raw metre value in the distance title", () => {
    const { q } = renderCard(cardHappy);
    expect(q(".session-card__distance").getAttribute("title")).toBe("28,990 m");
  });

  it("D-10: `distance_driven_m: 0.0` is a DERIVED zero and renders `0.0 mi`", () => {
    // A haversine sum over fewer than two fixes. Rendering it as an em-dash would
    // claim nobody measured the distance, when the measurement happened and the answer
    // was zero.
    const { q } = renderCard({ ...cardHappy, distance_driven_m: 0 });
    const d = q(".session-card__distance");
    expect(d.textContent).toBe("0.0 mi");
    expect(d.textContent).not.toContain("—");
    expect(d.getAttribute("title")).toBe("0 m");
  });
});

describe("SessionCard action row (SESS-05 / D-16 / D-18)", () => {
  it("both links carry the /app prefix and are always enabled", () => {
    const { container } = renderCard(cardHappy);
    const links = Array.from(container.querySelectorAll(".session-card__actions a"));
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/app/sessions/1/networks?k=ref-drive-2025-09-16",
      "/app/sessions/1/map?k=ref-drive-2025-09-16",
    ]);
    expect(links.map((a) => a.textContent)).toEqual(["View networks", "View map"]);
    for (const a of links) {
      // D-16: the destinations are placeholders this phase, and the controls are still
      // live. A disabled button for a view that exists would be a lie about the app.
      expect(a.hasAttribute("disabled")).toBe(false);
      expect(a.getAttribute("aria-disabled")).toBeNull();
    }
  });

  it("the /app prefix survives on a card whose id is not 1", () => {
    // D-18: without the prefix these strings are byte-identical to the API routes at
    // backend/app.py:957 and :959, and a browser asking for the map view receives
    // GeoJSON. The prefix is the resolution to a measured collision, not a style.
    const { container } = renderCard(cardNoTrack);
    const hrefs = Array.from(container.querySelectorAll(".session-card__actions a")).map(
      (a) => a.getAttribute("href"),
    );
    expect(hrefs).toEqual([
      "/app/sessions/3/networks?k=trackless-drive",
      "/app/sessions/3/map?k=trackless-drive",
    ]);
    for (const h of hrefs) expect(h?.startsWith("/app/")).toBe(true);
  });
});

/**
 * The stylesheet read as text, for the reason CollectorBadge.test.tsx records: jsdom
 * does not apply an imported stylesheet, so getComputedStyle would report nothing
 * either way. `cssBlock` fails by NAME on an absent selector so the check cannot go
 * vacuous if the rule is renamed, and `test.css: true` in vite.config.ts is what stops
 * the import itself arriving as an empty string.
 */
function cssBlock(selector: string): string {
  const start = cardCss.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared in SessionCard.css`).toBeGreaterThan(-1);
  return cardCss.slice(start, cardCss.indexOf("}", start));
}

describe("SessionCard is not the focal point", () => {
  it("hover changes only the border -- no shadow lift and no translate", () => {
    expect(cardCss.length, "SessionCard.css imported empty").toBeGreaterThan(100);
    const hover = cssBlock(".session-card:hover");
    expect(hover).toMatch(/border-color:\s*var\(--color-border-strong\)/);
    expect(hover).not.toMatch(/box-shadow/);
    expect(hover).not.toMatch(/transform/);
  });

  it("no card is elevated or accented in any state", () => {
    // UI-SPEC: "a scannable list of equals -- no card is featured, elevated, or given
    // an accent, including the newest one". The metric row owns the focal point.
    expect(cardCss).not.toMatch(/box-shadow/);
    expect(cardCss).not.toMatch(/--color-accent(?!-)/);
  });
});

/**
 * D-296 / UI-SPEC § 1.4: the card heading is the arrival target of `← Back to sessions`.
 * It takes programmatic focus only (`tabIndex=-1`, the QueryResults.tsx precedent) and
 * reaches the list through a ref, never through a selector built from router state.
 */
describe("SessionCard heading as the Back-to-sessions target (D-296)", () => {
  it("is programmatically focusable and not a tab stop", () => {
    const { q } = renderCard(cardHappy);
    expect(q("h3.session-card__name").getAttribute("tabindex")).toBe("-1");
  });

  it("hands its heading element to headingRef", () => {
    const seen: Array<HTMLHeadingElement | null> = [];
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard card={cardHappy} headingRef={(el) => void seen.push(el)} />
      </MemoryRouter>,
    );
    const h = container.querySelector("h3.session-card__name");
    expect(h).not.toBeNull();
    expect(seen).toContain(h);
  });
});

describe("SessionCard data-quality note (D-347, D-348, D-352)", () => {
  const SENTENCE = "1 null-BSSID pseudo-AP excluded · 23 stations";

  it("links the sentence to the pseudo-AP station list", () => {
    const { q } = renderCard(cardWithPlaceholder);
    const note = q('[data-testid="session-card-note"]');
    expect(note.textContent).toBe(`!${SENTENCE}`);
    const link = q(".session-card__note-link");
    expect(link.getAttribute("href")).toBe("/app/networks/00%3A00%3A00%3A00%3A00%3A00");
    expect(link.textContent?.replace(/^!/, "")).toBe(SENTENCE);
    expect(q(".session-card__note-glyph").getAttribute("aria-hidden")).toBe("true");
  });

  it("links the broadcast placeholder when that is the one excluded", () => {
    const { q } = renderCard(cardWithBroadcastPlaceholder);
    expect(q(".session-card__note-link").getAttribute("href")).toBe(
      "/app/networks/FF%3AFF%3AFF%3AFF%3AFF%3AFF",
    );
  });

  it("WR-01: links every placeholder BSSID when the session holds both", () => {
    const { q } = renderCard(cardWithBothPlaceholders);
    const note = q('[data-testid="session-card-note"]');
    const links = Array.from(note.querySelectorAll("a.session-card__note-link"));
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/app/networks/00%3A00%3A00%3A00%3A00%3A00",
      "/app/networks/FF%3AFF%3AFF%3AFF%3AFF%3AFF",
    ]);
    expect(links.map((a) => a.textContent)).toEqual([
      "stations under 00:00:00:00:00:00",
      "stations under FF:FF:FF:FF:FF:FF",
    ]);
    // The aggregate sentence is plain text, not a link to one of the two pages.
    expect(note.textContent).toContain("2 null-BSSID pseudo-APs excluded · 5 stations");
    for (const a of links) {
      expect(a.textContent).not.toContain("excluded");
    }
  });

  it("WR-01: renders the note for stations under a placeholder with no AP row", () => {
    const { q } = renderCard(cardStationsOnlyPlaceholder);
    const note = q('[data-testid="session-card-note"]');
    expect(note.textContent).toBe("!0 null-BSSID pseudo-APs excluded · 3 stations");
    expect(q(".session-card__note-link").getAttribute("href")).toBe(
      "/app/networks/FF%3AFF%3AFF%3AFF%3AFF%3AFF",
    );
  });

  it("renders no note and reserves no space at zero", () => {
    const { container } = renderCard(cardHappy);
    expect(container.querySelector('[data-testid="session-card-note"]')).toBeNull();
  });

  it("renders plain text with no link when no BSSID is listed (R-13-11)", () => {
    const { q } = renderCard(cardPlaceholderNoBssid);
    const note = q('[data-testid="session-card-note"]');
    expect(note.textContent).toContain(SENTENCE);
    expect(note.querySelector("a")).toBeNull();
  });

  it("carries fromSession router state on click", () => {
    let seen: unknown = null;
    function Probe() {
      seen = useLocation();
      return null;
    }
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard card={cardWithPlaceholder} />
        <Probe />
      </MemoryRouter>,
    );
    fireEvent.click(container.querySelector("a.session-card__note-link") as HTMLElement);
    const loc = seen as { pathname: string; state: { fromSession: number } };
    expect(loc.pathname).toBe("/networks/00%3A00%3A00%3A00%3A00%3A00");
    expect(loc.state.fromSession).toBe(cardWithPlaceholder.session_id);
  });
});


// --- Phase 17 plan 13: identity, quiet controls, select mode, inline rename ---

const BIDI = String.fromCodePoint(0x202e);

function renderWith(props: Partial<React.ComponentProps<typeof SessionCard>> & { card: SessionCardData }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
        <SessionCard {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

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

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const labelled: SessionCardData = { ...cardHappy, name: "Morning run", session_label: "Morning run" };

describe("SessionCard identity and key line (D-416)", () => {
  it("an unlabelled card renders no key line", () => {
    const { q, container } = renderCard(cardHappy);
    expect(container.querySelector(".session-card__key")).toBeNull();
    expect(q(".session-card__name").textContent).toBe("ref-drive");
  });

  it("a labelled card shows the label and the key beneath it", () => {
    const { q } = renderCard(labelled);
    expect(q(".session-card__name").textContent).toBe("Morning run");
    const key = q(".session-card__key");
    expect(key.textContent).toBe("ref-drive-2025-09-16");
    expect(key.getAttribute("title")).toBe("session_key: ref-drive-2025-09-16");
  });

  it("a hostile key is isolated and its title holds no live bidi control", () => {
    const hostile = `ab${BIDI}cd`;
    const { q } = renderCard({ ...labelled, session_key: hostile });
    const key = q(".session-card__key");
    expect(key.querySelector("bdi, span, [dir]")).not.toBeNull();
    expect(key.getAttribute("title")).not.toContain(BIDI);
  });
});

describe("SessionCard quiet controls (D-415)", () => {
  it("Rename and Delete follow the view links with scoped accessible names", () => {
    const { container } = renderCard(cardHappy);
    const kids = Array.from(container.querySelector(".session-card__actions")!.children);
    expect(kids.map((k) => k.textContent)).toEqual(["View networks", "View map", "Rename", "Delete"]);
    const quiet = Array.from(container.querySelectorAll("button.session-card__quiet"));
    expect(quiet.map((b) => b.getAttribute("aria-label"))).toEqual([
      'Rename session "ref-drive"',
      'Delete session "ref-drive"',
    ]);
  });

  it(".session-card__quiet declares neither danger nor accent", () => {
    const block = cssBlock(".session-card__quiet");
    expect(block).not.toMatch(/--color-danger/);
    expect(block).not.toMatch(/--color-accent(?!-)/);
    expect(block).not.toMatch(/box-shadow|transform/);
  });

  it("Delete passes the card and the clicked button itself", () => {
    const onDelete = vi.fn();
    const { container } = renderWith({ card: cardHappy, onDelete });
    const btn = container.querySelectorAll("button.session-card__quiet")[1] as HTMLButtonElement;
    fireEvent.click(btn);
    expect(onDelete).toHaveBeenCalledTimes(1);
    expect(onDelete.mock.calls[0]![0]).toBe(cardHappy);
    expect(onDelete.mock.calls[0]![1]).toBe(btn);
  });
});

describe("SessionCard select mode (D-418)", () => {
  it("renders a labelled checkbox before the heading and hides Rename and Delete", () => {
    const onToggle = vi.fn();
    const { container } = renderWith({
      card: cardHappy,
      selectMode: true,
      selected: true,
      onToggleSelect: onToggle,
    });
    const box = screen.getByRole("checkbox", { name: 'Select "ref-drive"' });
    const heading = container.querySelector(".session-card__name")!;
    expect(box.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(container.querySelector(".session-card__quiet")).toBeNull();
    expect(container.querySelector(".session-card--selected")).not.toBeNull();
    fireEvent.click(box);
    expect(onToggle).toHaveBeenCalledWith(cardHappy);
  });

  it("outside select mode there is no checkbox", () => {
    renderWith({ card: cardHappy });
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

describe("SessionCard inline rename (SESS-06, D-397)", () => {
  it("opens prefilled, selected, focused, with no maxLength and a linked hint", async () => {
    renderWith({ card: cardHappy });
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    const input = screen.getByRole("textbox", { name: "Session label" }) as HTMLInputElement;
    expect(input.value).toBe("ref-drive");
    await waitFor(() => expect(document.activeElement).toBe(input));
    expect(input.selectionStart).toBe(0);
    expect(input.selectionEnd).toBe(input.value.length);
    expect(input.hasAttribute("maxlength")).toBe(false);
    const hint = document.getElementById(input.getAttribute("aria-describedby")!)!;
    expect(hint.textContent).toBe("Leave empty to go back to the original name.");
  });

  it("Enter sends the typed text verbatim, closes, reports and returns focus to Rename", async () => {
    const result = { session_id: 1, session_key: "ref-drive-2025-09-16", name: "  Hi  ", session_label: "  Hi  " };
    const mock = stubFetch(() => ({ status: 200, body: result }));
    const onRenamed = vi.fn();
    renderWith({ card: cardHappy, onRenamed });
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    const input = screen.getByRole("textbox", { name: "Session label" });
    await userEvent.clear(input);
    await userEvent.type(input, "  Hi  {Enter}");
    await waitFor(() => expect(onRenamed).toHaveBeenCalledWith(result));
    const call = mock.mock.calls.find((c) => (c[1] as RequestInit | undefined)?.method === "PATCH")!;
    expect(call[0]).toBe("/sessions/1");
    expect(JSON.parse((call[1] as RequestInit).body as string)).toEqual({
      session_key: "ref-drive-2025-09-16",
      label: "  Hi  ",
    });
    expect(screen.queryByRole("textbox")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: 'Rename session "ref-drive"' })),
    );
  });

  it("an empty input submits label empty string", async () => {
    const mock = stubFetch(() => ({
      status: 200,
      body: { session_id: 1, session_key: "ref-drive-2025-09-16", name: "ref-drive", session_label: null },
    }));
    renderWith({ card: cardHappy });
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    await userEvent.clear(screen.getByRole("textbox", { name: "Session label" }));
    await userEvent.click(screen.getByRole("button", { name: "Save label" }));
    await waitFor(() => expect(mock).toHaveBeenCalled());
    const body = JSON.parse((mock.mock.calls[0]![1] as RequestInit).body as string);
    expect(body.label).toBe("");
  });

  it("Escape and Keep current label close without a request and return focus", async () => {
    const mock = stubFetch(() => ({ status: 200, body: {} }));
    renderWith({ card: cardHappy });
    const open = () => userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    await open();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("textbox")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: 'Rename session "ref-drive"' })),
    );
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Keep current label" }));
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(mock).not.toHaveBeenCalled();
  });

  it("a 422 refusal renders verbatim under the form and keeps the typed value", async () => {
    stubFetch(() => ({
      status: 422,
      body: { error: "label_invalid", message: "That label is not allowed in this test." },
    }));
    renderWith({ card: cardHappy });
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    const input = screen.getByRole("textbox", { name: "Session label" }) as HTMLInputElement;
    await userEvent.clear(input);
    await userEvent.type(input, "bad{Enter}");
    expect(await screen.findByText(/That label is not allowed in this test\./)).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Session label" })).toBe(input);
    expect(input.value).toBe("bad");
  });

  it("Save label is disabled while in flight and the input stays editable", async () => {
    let release: (v: unknown) => void = () => {};
    const gate = new Promise((r) => (release = r));
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        await gate;
        return {
          ok: true,
          status: 200,
          json: async () => ({ session_id: 1, session_key: "k", name: "x", session_label: "x" }),
          text: async () => "",
        };
      }),
    );
    renderWith({ card: cardHappy });
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    await userEvent.type(screen.getByRole("textbox", { name: "Session label" }), "{Enter}");
    await waitFor(() =>
      expect((screen.getByRole("button", { name: "Save label" }) as HTMLButtonElement).disabled).toBe(true),
    );
    expect((screen.getByRole("textbox", { name: "Session label" }) as HTMLInputElement).disabled).toBe(false);
    await act(async () => release(undefined));
  });

  it("entering select mode closes the form", async () => {
    const client = new QueryClient();
    const tree = (selectMode: boolean) => (
      <QueryClientProvider client={client}>
        <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
          <SessionCard card={cardHappy} selectMode={selectMode} />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const view = render(tree(false));
    await userEvent.click(screen.getByRole("button", { name: 'Rename session "ref-drive"' }));
    expect(screen.queryByRole("textbox")).not.toBeNull();
    view.rerender(tree(true));
    await waitFor(() => expect(screen.queryByRole("textbox")).toBeNull());
  });
});

describe("SessionCard collector family (NAT-02; D-574 to D-577, D-587, D-593)", () => {
  const badges = (container: HTMLElement) =>
    Array.from(container.querySelector(".session-card__badges")?.children ?? []);

  it("the family badge is first, then integrity, then the version badge", () => {
    const k = renderCard(cardKismet).container;
    const kb = badges(k);
    expect(kb[0]?.className).toBe("collector-family");
    expect(kb[0]?.textContent).toBe("Collector Kismet");
    expect(kb[1]?.className).toContain("integrity-badge");
    expect(kb[2]?.className).toContain("collector-badge");
    expect(badges(renderCard(cardHappy).container)[0]?.textContent).toBe("Collector airodump");
  });

  it("the six labels keep one order for both collectors", () => {
    for (const card of [cardHappy, cardKismet, cardKismetNoRoute]) {
      const { container } = renderCard(card);
      expect(statLabels(container)).toEqual(EXPECTED_STAT_LABELS);
    }
  });

  it("a Kismet card says n/a for Restarts, never 0 or the unknown marker", () => {
    const { q } = renderCard(cardKismet);
    const v = q('[data-testid="stat-airodump_restarts"] .stat__value');
    expect(v.textContent).toBe("n/a");
    expect(v.getAttribute("title")).toBe("not captured by Kismet");
    expect(v.className).toContain("stat__value--state");
    expect(q('[data-testid="stat-airodump_restarts"]').querySelector(".unknown")).toBeNull();
  });

  it("GPS gaps is the route count with a route and n/a without one", () => {
    const withRoute = renderCard(cardKismet).q('[data-testid="stat-gps_gaps"] .stat__value');
    expect(withRoute.textContent).toBe("0");
    expect(withRoute.getAttribute("title")).toBe(
      "counted over the GPS route ingested with this capture",
    );
    expect(withRoute.className).not.toContain("stat__value--state");
    const { q } = renderCard(cardKismetNoRoute);
    const v = q('[data-testid="stat-gps_gaps"] .stat__value');
    expect(v.textContent).toBe("n/a");
    expect(v.getAttribute("title")).toBe("no GPS route was ingested for this session");
    expect(v.className).toContain("stat__value--state");
  });

  it("% located states its denominator and the native tier on Kismet", () => {
    const { q } = renderCard(cardKismet);
    const cell = q('[data-testid="stat-located"]');
    expect(cell.querySelector(".stat__value")?.textContent).toBe("100.0%");
    expect(cell.querySelector(".stat__denominator")?.textContent).toBe(
      "of 17,532 logged packets",
    );
    expect(cell.querySelector(".stat__value")?.getAttribute("title")).toMatch(
      /100\.0% native, 0\.0% unlocated\. 4,356 of 4,571 APs placed natively\.$/,
    );
  });

  it("a Kismet card with no route still shows its value and denominator", () => {
    const { q } = renderCard(cardKismetNoRoute);
    const cell = q('[data-testid="stat-located"]');
    expect(cell.textContent).not.toContain("no GPS track");
    expect(cell.querySelector(".stat__value")?.textContent).toBe("100.0%");
    expect(cell.querySelector(".stat__denominator")?.textContent).toBe(
      "of 17,532 logged packets",
    );
  });

  it("an airodump card states sightings, names native and has no remainder line", () => {
    const { q, container } = renderCard(cardHappy);
    expect(q('[data-testid="stat-located"] .stat__denominator').textContent).toBe(
      `of ${cardHappy.positioning.sightings.toLocaleString("en-US")} sightings`,
    );
    expect(q('[data-testid="stat-located"] .stat__value').getAttribute("title")).toContain(
      "0.0% native",
    );
    expect(container.querySelector(".session-card__remainder")).toBeNull();
  });

  it("the no-track airodump card shows the state and no denominator", () => {
    const { q } = renderCard(cardNoTrack);
    expect(q('[data-testid="stat-located"]').textContent).toContain("no GPS track");
    expect(q('[data-testid="stat-located"]').querySelector(".stat__denominator")).toBeNull();
  });

  it("the remainder line and its title", () => {
    const { q } = renderCard(cardKismet);
    const line = q(".session-card__remainder");
    expect(line.textContent).toBe("939 devices not ingested (752 Bridged, 187 Device)");
    expect(line.getAttribute("title")).toBe(
      "Kismet logged these devices, but PROWL ingests only access points and clients. Bridged (752): wired, never transmitted. Device (187): unclassified.",
    );
  });

  it("the remainder labels and title are capture sinks", () => {
    const hostile = {
      ...cardKismet,
      kismet: {
        ...cardKismet.kismet!,
        remainder: [
          { kismet_type: "x", label: hostileRlo, devices: 2, reason: hostileRlo },
        ],
        remainder_total: 2,
      },
    };
    const { q } = renderCard(hostile);
    const line = q(".session-card__remainder");
    expect(line.querySelector("bdi")).not.toBeNull();
    expect(hasLiveCaptureChar(line.textContent ?? "")).toBe(false);
    expect(hasLiveCaptureChar(line.getAttribute("title") ?? "")).toBe(false);
  });

  it("the local start title names the real cause (D-587)", () => {
    const noStart = { ...cardKismet, local_start: null, local_start_reason: "meta_without_start" as const };
    const a = renderCard(noStart).q(".session-card__meta .unknown");
    expect(a.getAttribute("title")).toBe(
      "the .meta records no start= time, so the local start time is unknown",
    );
    const b = renderCard({ ...noStart, local_start_reason: "no_meta" as const }).q(
      ".session-card__meta .unknown",
    );
    expect(b.getAttribute("title")).toBe("no .meta in this session folder");
  });

  it("the local start title says when the .meta offset was unusable (BE-WR-07)", () => {
    const unusable = {
      ...cardKismet,
      local_start: null,
      local_start_reason: "meta_offset_unusable" as const,
    };
    const el = renderCard(unusable).q(".session-card__meta .unknown");
    expect(el.getAttribute("title")).toBe(META_OFFSET_UNUSABLE);
    expect(el.getAttribute("title")).toBe(
      "the UTC offset could not be worked out from the .meta name and its start= time, so the local start time is unknown",
    );
  });

  it("the new lines use the muted ink and never the subtle ink or a warning token", () => {
    for (const sel of [".stat__denominator", ".session-card__remainder"]) {
      const b = cssBlock(sel);
      expect(b).toContain("var(--color-ink-muted)");
      expect(b).not.toContain("--color-ink-subtle");
      expect(b).not.toMatch(/--color-warning|--color-accent|border:|background:/);
      expect(b).toMatch(/font-weight:\s*var\(--weight-normal\)/);
    }
  });
});

describe("Alerts stat (NAT-05)", () => {
  const alertsCell = (card: SessionCardData) => {
    const { container } = renderCard(card);
    return {
      container,
      cell: container.querySelector('[data-testid="stat-kismet_alerts"]') as HTMLElement,
    };
  };

  it("drive-c reads 2 with +1 system, the spec title and a spoken form", () => {
    const { cell } = alertsCell(cardKismet);
    const value = cell.querySelector(".stat__value") as HTMLElement;
    expect(value.textContent).toBe("2");
    expect(cell.querySelector(".stat__denominator")?.textContent).toBe("+1 system");
    expect(value.getAttribute("title")).toContain("2 Kismet alerts (+1 system). ROOTUSER, SYSTEM, 00:14:47 UTC;");
    expect(cell.querySelector(".visually-hidden")?.textContent).toBe(
      "Alerts: 2 Kismet alerts, plus 1 system",
    );
  });

  it("a measured zero is 0 with +0 system", () => {
    const card = {
      ...cardKismet,
      kismet_alerts: { ...cardKismet.kismet_alerts, non_system: 0, system: 0, items: [] },
    };
    const { cell } = alertsCell(card);
    expect(cell.querySelector(".stat__value")?.textContent).toBe("0");
    expect(cell.querySelector(".stat__denominator")?.textContent).toBe("+0 system");
    expect(cell.querySelector(".visually-hidden")?.textContent).toBe(
      "Alerts: 0 Kismet alerts, plus 0 system",
    );
  });

  it("an airodump card reads n/a as a state, titled", () => {
    const { cell } = alertsCell(cardHappy);
    const value = cell.querySelector(".stat__value") as HTMLElement;
    expect(value.textContent).toBe("n/a");
    expect(value.className).toContain("stat__value--state");
    expect(value.getAttribute("title")).toBe(ALERTS_AIRODUMP_REASON);
    expect(cell.querySelector(".stat__denominator")).toBeNull();
  });

  it("pre-v3 and a missing alerts table read UnknownValue with their reasons", () => {
    for (const [reason, title] of [
      ["pre_v3", ALERTS_PRE_V3_REASON],
      ["no_alerts_table", ALERTS_NO_TABLE_REASON],
    ] as const) {
      const card = {
        ...cardKismet,
        kismet_alerts: { state: "unknown" as const, reason, non_system: null, system: null, items: null },
      };
      const { cell } = alertsCell(card);
      const value = cell.querySelector(".stat__value") as HTMLElement;
      expect(value.className).not.toContain("stat__value--state");
      expect(value.querySelector('[role="img"]')?.getAttribute("title")).toBe(title);
      expect(cell.querySelector(".stat__denominator")).toBeNull();
    }
  });

  it("T-25-44: a planted bidi override is escaped once in the title", () => {
    const rlo = String.fromCodePoint(0x202e);
    const card = {
      ...cardKismet,
      kismet_alerts: {
        ...cardKismet.kismet_alerts,
        items: [{ header: `A${rlo}B`, alert_class: "C", t: 1789172087 }],
      },
    };
    const { cell, container } = alertsCell(card);
    const title = cell.querySelector(".stat__value")?.getAttribute("title") ?? "";
    expect(title).not.toContain(rlo);
    expect(title).toContain(escapeCapture(`A${rlo}B`));
    expect(hasLiveCaptureChar(container.innerHTML)).toBe(false);
  });

  it("T-25-45: no MAC-shaped string is rendered on a Kismet card", () => {
    const { container } = alertsCell(cardKismet);
    expect(container.innerHTML).not.toMatch(/[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}/);
  });
});

describe("stat strip grid (D-630)", () => {
  /** The body of the `@media (min-width: <px>px)` block, braces balanced. */
  function mediaBody(px: number): string {
    const start = cardCss.indexOf(`@media (min-width: ${px}px) {`);
    expect(start, `no min-width ${px}px media query`).toBeGreaterThan(-1);
    let depth = 0;
    for (let i = cardCss.indexOf("{", start); i < cardCss.length; i++) {
      if (cardCss[i] === "{") depth++;
      if (cardCss[i] === "}" && --depth === 0) return cardCss.slice(start, i);
    }
    throw new Error("unbalanced media block");
  }
  const stats = (css: string) => {
    const at = css.indexOf(".session-card__stats {");
    expect(at, "no .session-card__stats rule").toBeGreaterThan(-1);
    return css.slice(at, css.indexOf("}", at));
  };

  it("is 3 columns by default, 4 from 640px and 7 from 1024px, with --space-sm gaps", () => {
    const base = cssBlock(".session-card__stats");
    expect(base).toMatch(/grid-template-columns:\s*repeat\(3,\s*1fr\)/);
    expect(base).toMatch(/gap:\s*var\(--space-sm\)/);
    const mid = stats(mediaBody(640));
    expect(mid).toMatch(/grid-template-columns:\s*repeat\(4,\s*1fr\)/);
    expect(mid).toMatch(/gap:\s*var\(--space-sm\)/);
    expect(stats(mediaBody(1024))).toMatch(/grid-template-columns:\s*repeat\(7,\s*1fr\)/);
    expect(cardCss).not.toMatch(/repeat\(6,/);
  });

  it(".stat__value keeps 20px / 600 and the denominator stays on the muted ink", () => {
    const value = cssBlock(".stat__value");
    expect(value).toMatch(/font-size:\s*var\(--text-head\)/);
    expect(value).toMatch(/font-weight:\s*var\(--weight-semibold\)/);
    const denom = cssBlock(".stat__denominator");
    expect(denom).toMatch(/color:\s*var\(--color-ink-muted\)/);
    expect(denom).not.toMatch(/ink-subtle/);
  });
});

describe("SessionCard track cross-check block (XCK-02, D-637, D-640)", () => {
  const CC = '[data-testid="session-card-crosscheck"]';

  it("value arm: verdict line then timing line, titles from the copy module", () => {
    const { container } = renderCard(cardKismet);
    const el = container.querySelector(CC) as HTMLElement;
    expect(el).not.toBeNull();
    expect(el.getAttribute("data-state")).toBe("value");
    expect(el.getAttribute("data-verdict")).toBe("agrees");
    const [l1, l2] = Array.from(el.querySelectorAll("p"));
    const pc = cardKismet.position_check;
    expect(l1!.textContent).toBe(`Agrees with the track recorder: ${figuresText(pc)}`);
    expect(l1!.getAttribute("title")).toBe(crossCheckTitle(pc));
    expect(l2!.textContent).toBe(timingText(pc));
    expect(l2!.getAttribute("title")).toBe(timingTitle(pc));
    expect(l2!.textContent).not.toContain("not used");
    expect(timingTitle(pc)).toMatch(/fixes were not used for timing: the car was stopped or slower than 3 m\/s\.$/);
  });

  it("sits after the remainder paragraph and before the data-quality note", () => {
    const { container } = renderCard({ ...cardKismet, placeholder_aps: 1, placeholder_bssids: ["02:00:00:00:00"] });
    const rem = container.querySelector(".session-card__remainder")!;
    const cc = container.querySelector(CC)!;
    const note = container.querySelector('[data-testid="session-card-note"]')!;
    expect(rem.compareDocumentPosition(cc) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(cc.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("every verdict renders its lead; too_few still shows figures; one paint", () => {
    const classes = new Set<string>();
    for (const [card, v] of [
      [cardKismetPartly, "partly"],
      [cardKismetDisagrees, "disagrees"],
      [cardKismetTooFew, "too_few"],
    ] as const) {
      const { container } = renderCard(card);
      const el = container.querySelector(CC) as HTMLElement;
      expect(el.getAttribute("data-verdict")).toBe(v);
      const lead = el.querySelector(".session-card__crosscheck-lead") as HTMLElement;
      expect(lead.textContent).toBe(verdictLead(card.position_check));
      classes.add(lead.className);
      expect(el.querySelector("p")!.textContent).toContain(figuresText(card.position_check));
      expect(figuresText(card.position_check).length).toBeGreaterThan(0);
      expect(el.querySelectorAll(".stat__figure").length).toBeGreaterThan(0);
      cleanup();
    }
    expect(classes.size).toBe(1);
  });

  it("no-route arm: n/a text, no verdict, no second line", () => {
    const { container } = renderCard(cardKismetNoRoute);
    const el = container.querySelector(CC) as HTMLElement;
    expect(el.getAttribute("data-state")).toBe("na");
    expect(el.hasAttribute("data-verdict")).toBe(false);
    expect(el.textContent).toBe(`Track recorder cross-check: ${CROSSCHECK_NA_TEXT}`);
    expect(el.textContent).toBe(
      "Track recorder cross-check: n/a (no GPS route was ingested for this session)",
    );
    expect(el.querySelectorAll("p").length).toBe(1);
  });

  it("unknown arm: lead, UnknownValue with title, restart text", () => {
    const { container } = renderCard(cardKismetNotCrossChecked);
    const el = container.querySelector(CC) as HTMLElement;
    expect(el.getAttribute("data-state")).toBe("unknown");
    expect(el.hasAttribute("data-verdict")).toBe(false);
    expect(el.querySelector(`[title="${CROSSCHECK_UNKNOWN_TITLE}"]`)).not.toBeNull();
    expect(CROSSCHECK_UNKNOWN_TITLE).toBe("not computed yet; restart PROWL to run the track cross-check");
    expect(el.textContent).toContain(CROSSCHECK_UNKNOWN_TEXT);
    expect(el.querySelectorAll("p").length).toBe(1);
  });

  it("an airodump card renders nothing for the cross-check", () => {
    for (const card of [cardHappy, cardNoMeta, cardNoTrack]) {
      const { container } = renderCard(card);
      expect(container.querySelector(CC)).toBeNull();
      cleanup();
    }
  });

  it("never words the cross-check as GPS accuracy", () => {
    for (const card of [cardKismet, cardKismetPartly, cardKismetDisagrees, cardKismetTooFew, cardKismetNoRoute, cardKismetNotCrossChecked]) {
      const { container } = renderCard(card);
      expect(container.querySelector(CC)!.textContent).not.toMatch(/accuracy|accurate|GPS error|precision/i);
      cleanup();
    }
  });

  it("the stat grid labels are unchanged on a Kismet card", () => {
    const { container } = renderCard(cardKismet);
    expect(statLabels(container).length).toBeGreaterThan(0);
    expect(container.querySelector(CC)!.closest(".stat")).toBeNull();
  });

  it("the cross-check CSS uses one ink pair and no status or accent colour", () => {
    const block = cssBlock(".session-card__crosscheck");
    expect(block).toMatch(/color:\s*var\(--color-ink-muted\)/);
    expect(block).not.toMatch(/overflow|text-overflow/);
    expect(cssBlock(".session-card__crosscheck-lead")).toMatch(/color:\s*var\(--color-ink\);/);
    const all = [".session-card__crosscheck", ".session-card__crosscheck-lead"].map(cssBlock).join("");
    expect(all).not.toMatch(/accent|success|warning|danger|brand-fix|24CDE0/i);
  });

  it("G1-6: the stat labels are eyebrows and the key line uses --text-label", () => {
    const block = cssBlock(".stat__label");
    expect(block).toMatch(/font-size:\s*var\(--text-eyebrow\)/);
    expect(block).toMatch(/letter-spacing:\s*var\(--tracking-eyebrow\)/);
    expect(block).toMatch(/text-transform:\s*uppercase/);
    expect(block).toMatch(/font-family:\s*var\(--font-mono\)/);
    expect(cardCss).not.toContain("13px");
  });
});
