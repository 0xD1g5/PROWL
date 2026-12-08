/**
 * Phase 24 capture-text sinks in the network detail's Post-quantum section (T-24-38,
 * quick task 261018-px9). The raw security line prints the capture's own strings
 * verbatim: on the Kismet arm the `.kismet` file's privacy string, on the airodump arm
 * the CSV's privacy, cipher and auth fields. A crafted capture can put a bidi override
 * there, so each value must render as isolated, escaped capture text, never live.
 *
 * The second block (261018-px9) covers the adjacent sinks of the same raw fields: the N9
 * note's sentence (privacy_raw, escaped once in the sentence builder) and the CSV
 * "Ciphers offered" span (cipher_raw, escaped once at the JSX sink). The third block covers
 * every remaining in-panel sentence that names a capture-derived id (the basis, notes N1
 * and N10, the PQ bits title that embeds the basis; escaped once in the builder) and the
 * PqcItems unrecognised arm (escaped once at the JSX sink).
 *
 * Every hostile string is built by code point (`String.fromCodePoint`, or `hostileRlo`
 * from fixtures.ts); no raw bidi or control character appears in this file.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PqcDetail } from "../api/types.ts";
import { NetworkDetail } from "../components/NetworkDetail.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { PQC_KISMET_RAW_LEAD, pqcBasis, pqcNotes } from "../format/networkDetail.ts";
import { expectCaptureRendered, hasLiveCaptureChar } from "./captureAssertions.ts";
import {
  detailOf,
  hostileRlo,
  observationOf,
  pqcDetailOf,
  pqcIeNoneConflict,
  pqcRowView,
  pqcWeakenedCsv,
} from "./fixtures.ts";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Render one observation carrying `pqc` and wait for the Post-quantum section. */
async function pqcSection(pqc: PqcDetail): Promise<HTMLElement> {
  const body = detailOf({ observations: [{ ...observationOf(), pqc }] });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, status: 200, json: async () => body })),
  );
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  render(
    <NetworkDetail
      bssid={body.bssid}
      sessionId={1}
      disclosure="revealed"
      regionId="network-detail-7"
    />,
    { wrapper },
  );
  return waitFor(() => {
    const el = document.querySelector<HTMLElement>(".network-detail__pqc");
    expect(el, "the Post-quantum section never rendered").not.toBeNull();
    return el as HTMLElement;
  });
}

/** One fact's value cell, found by its term (NetworkDetail.test.tsx's factValue). */
function factValue(section: HTMLElement, term: string): HTMLElement {
  const dt = [...section.querySelectorAll("dt")].find((d) => d.textContent === term);
  expect(dt, `no fact term ${term}`).toBeDefined();
  const dd = dt?.parentElement?.querySelector("dd");
  expect(dd, `no value for ${term}`).not.toBeNull();
  return dd as HTMLElement;
}

function rawLine(section: HTMLElement): HTMLElement {
  const p = section.querySelector<HTMLElement>("p.network-detail__pqc-raw");
  expect(p, "no raw security line").not.toBeNull();
  return p as HTMLElement;
}

/** A Kismet-sourced detail (networkDetail.test.ts's Kismet PQC copy shape). */
function kismetDetail(privacy: string): PqcDetail {
  return pqcDetailOf({
    source: "kismet",
    bits_exact: true,
    ie_kind: null,
    akm_selectors: null,
    pairwise_selectors: null,
    rsn_raw_hex: null,
    wpa1_raw_hex: null,
    privacy_raw: privacy,
    cipher_raw: null,
    auth_raw: null,
  });
}

describe("network detail PQC raw line sinks (T-24-38)", () => {
  it("Kismet arm: a U+202E in privacy_raw renders escaped and isolated, never live", async () => {
    const p = rawLine(await pqcSection(kismetDetail(hostileRlo)));
    expect(p.textContent).toBe(PQC_KISMET_RAW_LEAD + escapeCapture(hostileRlo));
    expect(hasLiveCaptureChar(p.textContent ?? "")).toBe(false);
    expect(p.textContent).not.toContain(escapeCapture(escapeCapture(hostileRlo)));
    const span = p.querySelector(".network-detail__mono");
    expect(span, "no mono value span").not.toBeNull();
    expectCaptureRendered(span as Element, hostileRlo);
  });

  it("airodump arm: a U+202E in privacy, cipher and auth renders escaped and isolated", async () => {
    const hostileCipher = "x" + String.fromCodePoint(0x202e) + "y";
    const p = rawLine(
      await pqcSection(
        pqcDetailOf({ privacy_raw: hostileRlo, cipher_raw: hostileCipher, auth_raw: hostileRlo }),
      ),
    );
    const spans = [...p.querySelectorAll(".network-detail__mono")];
    expect(spans).toHaveLength(3);
    expectCaptureRendered(spans[0], hostileRlo);
    expectCaptureRendered(spans[1], hostileCipher);
    expectCaptureRendered(spans[2], hostileRlo);
    expect(hasLiveCaptureChar(p.textContent ?? "")).toBe(false);
    expect(p.textContent).not.toContain(escapeCapture(escapeCapture(hostileRlo)));
    expect(p.textContent).not.toContain(escapeCapture(escapeCapture(hostileCipher)));
  });

  it("Kismet arm, benign: the line text is unchanged and carries no escape token", async () => {
    const p = rawLine(await pqcSection(kismetDetail("WPA2-PSK")));
    expect(p.textContent).toBe("Kismet security string: WPA2-PSK");
    expect(p.querySelector(".capture-text__esc")).toBeNull();
  });

  it("airodump arm, benign: the default fixture carries no escape token", async () => {
    const p = rawLine(await pqcSection(pqcDetailOf()));
    expect(hasLiveCaptureChar(p.textContent ?? "")).toBe(false);
    expect(p.querySelector(".capture-text__esc")).toBeNull();
  });
});

describe("network detail PQC sentence and cipher sinks (261018-px9)", () => {
  const hostile = "WPA2" + String.fromCodePoint(0x202e) + "x";

  it("N9 unit: a U+202E in privacy_raw is escaped once in the note sentence", () => {
    const notes = pqcNotes({ ...pqcIeNoneConflict, privacy_raw: hostile });
    const n9 = notes.find((n) => n.startsWith("This session's beacon carried no RSN"));
    expect(n9, "no N9 note").toBeDefined();
    const note = n9 as string;
    expect(note).toContain(escapeCapture(hostile));
    expect(note).not.toContain(hostile);
    expect(hasLiveCaptureChar(note)).toBe(false);
    expect(note).not.toContain(escapeCapture(escapeCapture(hostile)));
  });

  it("N9 DOM: no note renders a live character, and the N9 note carries the escape once", async () => {
    const section = await pqcSection({ ...pqcIeNoneConflict, privacy_raw: hostile });
    const notes = [...section.querySelectorAll(".network-detail__pqc-notes p")].map(
      (p) => p.textContent ?? "",
    );
    expect(notes.length).toBeGreaterThan(0);
    for (const n of notes) {
      expect(hasLiveCaptureChar(n)).toBe(false);
      expect(n).not.toContain(escapeCapture(escapeCapture(hostile)));
    }
    expect(notes.some((n) => n.includes(escapeCapture(hostile)))).toBe(true);
  });

  it("CSV Ciphers offered: a U+202E in cipher_raw renders escaped and isolated", async () => {
    const dd = factValue(
      await pqcSection({ ...pqcWeakenedCsv, cipher_raw: hostileRlo }),
      "Ciphers offered",
    );
    const span = dd.querySelector(".network-detail__mono");
    expect(span, "no mono cipher span").not.toBeNull();
    expectCaptureRendered(span as Element, hostileRlo);
    expect(dd.textContent).not.toContain(escapeCapture(escapeCapture(hostileRlo)));
    expect(dd.querySelector(".network-detail__muted")?.textContent).toBe(
      " (key size not recorded)",
    );
  });

  it("benign: the N9 sentence and the CSV cipher fact are byte-identical", async () => {
    expect(pqcNotes(pqcIeNoneConflict)).toContain(
      "This session's beacon carried no RSN or WPA information element, but airodump's summary says WPA2. The beacon decides.",
    );
    const dd = factValue(await pqcSection(pqcWeakenedCsv), "Ciphers offered");
    expect(dd.textContent).toBe("CCMP TKIP (key size not recorded)");
    expect(dd.querySelector(".capture-text__esc")).toBeNull();
  });
});

describe("network detail PQC basis, note and item sinks (261018-px9)", () => {
  const h = "X" + String.fromCodePoint(0x202e) + "Y";

  /** Escaped once, nothing live, never escaped twice. */
  function expectEscapedOnce(text: string): void {
    expect(text).toContain(escapeCapture(h));
    expect(hasLiveCaptureChar(text)).toBe(false);
    expect(text).not.toContain(escapeCapture(escapeCapture(h)));
  }

  const unknownNoFigure = {
    bucket: "unknown",
    bits: null,
    bits_exact: null,
    nist: null,
    ie_kind: null,
    akm_selectors: null,
    pairwise_selectors: null,
    rsn_raw_hex: null,
    wpa1_raw_hex: null,
  } as const;

  /** Sweep row 6: an unrecognised CSV auth token. */
  const akmUnrecognised = (token: string): PqcDetail =>
    pqcDetailOf({
      ...unknownNoFigure,
      source: "csv",
      cause: "akm_unrecognised",
      akms: [{ selector: null, token, name: null, kind: "unrecognised" }],
    });

  it("row 5, CSV: akm_not_captured names cipher_raw escaped once", () => {
    expectEscapedOnce(
      pqcBasis(
        pqcDetailOf({
          ...unknownNoFigure,
          source: "csv",
          cause: "akm_not_captured",
          akms: [],
          cipher_raw: h,
        }),
      ),
    );
  });

  it("row 5, beacon: akm_not_captured names an unrecognised pairwise token escaped once", () => {
    expectEscapedOnce(
      pqcBasis(
        pqcDetailOf({
          ...unknownNoFigure,
          source: "beacon_ie",
          cause: "akm_not_captured",
          akms: [],
          pairwise: [{ selector: null, token: h, name: null, broken: null }],
        }),
      ),
    );
  });

  it("row 5, row surface: akm_not_captured names pairwise_selectors escaped once", () => {
    expectEscapedOnce(
      pqcBasis(
        pqcRowView(
          pqcDetailOf({
            ...unknownNoFigure,
            source: "beacon_ie",
            cause: "akm_not_captured",
            pairwise_selectors: [h],
          }),
        ),
      ),
    );
  });

  it("row 6: akm_unrecognised names the unrecognised token escaped once", () => {
    expectEscapedOnce(pqcBasis(akmUnrecognised(h)));
  });

  it("row 7: grover names an unnamed PSK-family AKM through akmName, escaped once", () => {
    expectEscapedOnce(
      pqcBasis(
        pqcDetailOf({
          cause: "grover",
          akms: [{ selector: null, token: h, name: null, kind: "psk" }],
        }),
      ),
    );
  });

  it("row 8: the N1 PSK list names an unnamed AKM escaped once", () => {
    const notes = pqcNotes(
      pqcDetailOf({
        bucket: "quantum_vulnerable",
        akms: [
          { selector: null, token: "SAE", name: "SAE", kind: "public_key" },
          { selector: null, token: h, name: null, kind: "psk" },
        ],
      }),
    );
    const n1 = notes.find((n) => n.startsWith("Also offers PSK ("));
    expect(n1, "no N1 note").toBeDefined();
    expectEscapedOnce(n1 as string);
    for (const n of notes) expect(hasLiveCaptureChar(n)).toBe(false);
  });

  it("row 9: the N10 note names an unrecognised pairwise token escaped once", () => {
    const notes = pqcNotes(
      pqcDetailOf({
        bucket: "quantum_weakened",
        pairwise: [
          { selector: null, token: "CCMP", name: "CCMP-128", broken: false },
          { selector: null, token: h, name: null, broken: null },
        ],
      }),
    );
    const n10 = notes.find((n) => n.includes("PROWL does not recognise ("));
    expect(n10, "no N10 note").toBeDefined();
    expectEscapedOnce(n10 as string);
    for (const n of notes) expect(hasLiveCaptureChar(n)).toBe(false);
  });

  it("rows 10 and 11 (DOM): lead, PQ bits title and the unrecognised item, each escaped once", async () => {
    const section = await pqcSection(akmUnrecognised(h));
    const lead = section.querySelector(".network-detail__pqc-lead");
    expect(lead, "no lead line").not.toBeNull();
    expectEscapedOnce(lead?.textContent ?? "");
    const bits = factValue(section, "PQ bits");
    const titled = [...bits.querySelectorAll("[title]")];
    expect(titled.length).toBeGreaterThan(0);
    for (const el of titled) expectEscapedOnce(el.getAttribute("title") ?? "");
    const key = factValue(section, "Key establishment");
    const span = key.querySelector(".network-detail__pqc-item .network-detail__mono");
    expect(span, "no unrecognised item span").not.toBeNull();
    expectCaptureRendered(span as Element, h);
    expect(key.textContent).not.toContain(escapeCapture(escapeCapture(h)));
  });

  it("benign: the akm_unrecognised basis and the unrecognised item are byte-identical", async () => {
    expect(pqcBasis(akmUnrecognised("FOO"))).toBe(
      "Not classified: airodump's auth field lists a key establishment PROWL does not recognise (FOO), so it is not guessed into a bucket.",
    );
    const key = factValue(await pqcSection(akmUnrecognised("FOO")), "Key establishment");
    expect(key.textContent).toBe("unrecognised FOO");
    expect(key.querySelector(".capture-text__esc")).toBeNull();
  });
});
