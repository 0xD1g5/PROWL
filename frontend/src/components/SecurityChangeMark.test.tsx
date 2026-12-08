import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";

import { SecurityChangeMark } from "./SecurityChangeMark.tsx";
import css from "./SecurityChangeMark.css?raw";

afterEach(cleanup);

const mark = (from: string | null, to: string | null, direction: string | null, prefix?: string) =>
  render(<SecurityChangeMark from={from} to={to} direction={direction} prefix={prefix} />).container;

const hidden = (c: HTMLElement) => c.querySelector(".visually-hidden")!.textContent;

describe("SecurityChangeMark", () => {
  it("downgrade: two chips, glyph, word, full sentence", () => {
    const c = mark("wpa2", "open", "downgrade");
    expect(c.querySelectorAll(".security-chip").length).toBe(2);
    expect(hidden(c)).toBe("WPA2 to Open, downgrade");
    const dir = c.querySelector(".security-change__direction")!;
    expect(dir.textContent).toContain("↓");
    expect(dir.textContent).toContain("Downgrade");
    expect(c.querySelector(".security-change__run")!.getAttribute("aria-hidden")).toBe("true");
  });

  it("upgrade reads upgrade with the up arrow", () => {
    const c = mark("open", "wpa2", "upgrade");
    expect(hidden(c)).toBe("Open to WPA2, upgrade");
    expect(c.querySelector(".security-change__glyph")!.textContent).toBe("↑");
  });

  it("same_tier reads same tier", () => {
    const c = mark("enterprise", "wpa3", "same_tier");
    expect(hidden(c)).toMatch(/, same tier$/);
  });

  it("null direction renders chips and no direction", () => {
    const c = mark("wpa2", "open", null);
    expect(c.querySelectorAll(".security-chip").length).toBe(2);
    expect(c.querySelector(".security-change__direction")).toBeNull();
    expect(hidden(c)).toBe("WPA2 to Open");
  });

  it("an unknown direction token is no direction", () => {
    const c = mark("wpa2", "open", "constructor");
    expect(c.querySelector(".security-change__direction")).toBeNull();
    expect(hidden(c)).toBe("WPA2 to Open");
  });

  it("prefix leads the hidden sentence", () => {
    const c = mark("wpa2", "open", "downgrade", "Security changed: ");
    expect(hidden(c)).toBe("Security changed: WPA2 to Open, downgrade");
  });

  it("the mark's own elements carry no colour class, style or palette token", () => {
    const c = mark("wpa2", "open", "downgrade");
    for (const el of Array.from(c.querySelectorAll(".security-change, .security-change *"))) {
      if (el.closest(".security-chip")) continue;
      expect(el.getAttribute("style")).toBeNull();
    }
    expect(css).not.toMatch(/accent|--sec-|--status-|brand-fix/);
  });
});
