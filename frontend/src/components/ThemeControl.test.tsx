import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { ThemeControl } from "./ThemeControl.tsx";
import css from "./ThemeControl.css?raw";
import globalCss from "../styles/global.css?raw";

const bare = css.replace(/\/\*[\s\S]*?\*\//g, "");

describe("ThemeControl (D-675, D-737)", () => {
  it("is a named group of System, Light, Dark with only the current value pressed", () => {
    render(<ThemeControl value="light" onChange={vi.fn()} />);
    const group = screen.getByRole("group", { name: "Theme" });
    const buttons = Array.from(group.querySelectorAll("button"));
    expect(buttons.map((b) => b.textContent)).toEqual(["System", "Light", "Dark"]);
    expect(buttons.map((b) => b.getAttribute("aria-pressed"))).toEqual([
      "false",
      "true",
      "false",
    ]);
    for (const b of buttons) expect(b.getAttribute("type")).toBe("button");
  });

  it("reports only a change", () => {
    const onChange = vi.fn();
    render(<ThemeControl value="system" onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "System" }));
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Dark" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith("dark");
  });

  it("the stylesheet meets the touch floor, uses tokens only and spends no accent", () => {
    expect(bare).toContain("min-height: var(--touch-min)");
    expect(bare).toContain("min-width: var(--touch-min)");
    // D-738: the desktop exception sits in the 640px block only.
    expect(bare.indexOf("min-height: 0")).toBeGreaterThan(bare.indexOf("@media (min-width: 640px)"));
    expect(bare).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    // D-738: only the 1px hairline and 2px focus-ring literals, as AppShell.css has them;
    // no token exists for either. The 640px breakpoint is the app's existing one
    // (AppShell.css) and may appear only inside the @media condition, where custom
    // properties cannot be used (D-740).
    expect(bare.replace(/\b[12]px\b/g, "").replace("(min-width: 640px)", "")).not.toMatch(/\d+px/);
    expect(css).not.toContain("--color-accent");
  });

  /*
   * D-774 (29-26 F4): the keyboard focus ring is global.css's accent ring, a reserved accent
   * use (D-677), the same as every other control. This stylesheet declares no outline at all,
   * so nothing here outranks the global :focus-visible rule.
   */
  it("the focus ring is global.css's accent ring (D-774)", () => {
    const stripped = (text: string) => text.replace(/\/\*[\s\S]*?\*\//g, "");
    const declaresNoOutline = (text: string) => !/\boutline(-[a-z]+)?\s*:/.test(stripped(text));
    expect(declaresNoOutline(css)).toBe(true);
    const ring = stripped(globalCss).match(/(?:^|\})\s*:focus-visible\s*\{([^}]*)\}/);
    expect(ring).not.toBeNull();
    expect(ring![1]).toMatch(/outline:\s*2px solid var\(--color-accent\);/);
    expect(ring![1]).toMatch(/outline-offset:\s*2px;/);
    // Planted control: the HEAD stylesheet's ink ring fails the check.
    const head = ".theme-control__btn:focus-visible {\n  outline: 2px solid var(--color-ink);\n  outline-offset: 2px;\n}\n";
    expect(declaresNoOutline(head)).toBe(false);
  });
});
