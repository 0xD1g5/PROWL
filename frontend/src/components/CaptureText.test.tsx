/**
 * `CaptureText` behaviour (ESS-03; D-368, T-14-30, T-14-31). Hostile inputs come from
 * fixtures built with `String.fromCodePoint`; nothing hostile is typed here.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { CaptureText } from "./CaptureText.tsx";
import captureCss from "./CaptureText.css?raw";
import { escapeCapture } from "../format/captureText.ts";
import {
  hasLiveCaptureChar,
  expectCaptureRendered,
} from "../test/captureAssertions.ts";
import {
  hostileBackslash,
  hostileEsc,
  hostileLf,
  hostileNuls,
  hostileRlo,
} from "../test/fixtures.ts";

const BS = String.fromCharCode(92);

function renderText(text: string) {
  const { container } = render(<CaptureText text={text} />);
  const bdi = container.querySelector("bdi.capture-text");
  if (bdi === null) throw new Error("CaptureText rendered no bdi.capture-text");
  return { container, bdi };
}

const tokens = (el: Element) => Array.from(el.querySelectorAll(".capture-text__esc"));

describe("CaptureText", () => {
  it("isolates an RLO name and shows one visible token", () => {
    const { container, bdi } = renderText(hostileRlo);
    expect(container.querySelectorAll("bdi")).toHaveLength(1);
    expect(bdi.textContent).toBe("Cafe" + BS + "u202eresu");
    const t = tokens(bdi);
    expect(t).toHaveLength(1);
    expect(t[0]?.textContent).toBe(BS + "u202e");
    expect(hasLiveCaptureChar(bdi.textContent ?? "")).toBe(false);
    expectCaptureRendered(bdi, hostileRlo);
  });

  it("shows each ESC as a token", () => {
    const { bdi } = renderText(hostileEsc);
    expect(tokens(bdi)).toHaveLength(2);
    expectCaptureRendered(bdi, hostileEsc);
  });

  it("shows 32 NULs as 32 tokens", () => {
    const { bdi } = renderText(hostileNuls);
    expect(tokens(bdi)).toHaveLength(32);
    expectCaptureRendered(bdi, hostileNuls);
  });

  it("doubles a backslash in one token", () => {
    const { bdi } = renderText(hostileBackslash);
    const t = tokens(bdi);
    expect(t).toHaveLength(1);
    expect(t[0]?.textContent).toBe(BS + BS);
  });

  it("shows a line feed as a token with no line break left", () => {
    const { bdi } = renderText(hostileLf);
    const t = tokens(bdi);
    expect(t).toHaveLength(1);
    expect(t[0]?.textContent).toBe(BS + "x0a");
    expect(bdi.textContent).not.toContain(String.fromCodePoint(0x0a));
  });

  it("renders a markup payload as text and creates no element", () => {
    const payload = "<img src=x onerror=alert(1)>";
    const { container, bdi } = renderText(payload);
    expect(bdi).not.toBeNull(); // positive control: selectors find elements here
    expect(container.querySelector("img")).toBeNull();
    expect(bdi.textContent).toBe(payload);
  });

  it("renders ordinary names unchanged with no token spans", () => {
    const hebrew = String.fromCodePoint(0x5e9, 0x5dc, 0x5d5, 0x5dd);
    for (const name of ["Coffee Shop", hebrew]) {
      const { bdi } = renderText(name);
      expect(bdi.textContent).toBe(name);
      expect(tokens(bdi)).toHaveLength(0);
      expect(escapeCapture(name)).toBe(name);
    }
  });
});

describe("CaptureText.css", () => {
  it("styles the token with the muted ink token and no colour literal", () => {
    expect(captureCss.length, "CaptureText.css imported empty").toBeGreaterThan(0);
    expect(captureCss).toContain("var(--color-ink-muted)");
    const noComments = captureCss.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(noComments).not.toContain("#");
  });
});
