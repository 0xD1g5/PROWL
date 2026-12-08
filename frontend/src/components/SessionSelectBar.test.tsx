/** `SessionSelectBar` -- 17-UI-SPEC section 4. */

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SessionSelectBar } from "./SessionSelectBar.tsx";
import barCss from "./SessionSelectBar.css?raw";

function mount(over: Partial<Parameters<typeof SessionSelectBar>[0]> = {}) {
  const props = {
    on: false,
    count: 0,
    onEnter: vi.fn(),
    onExit: vi.fn(),
    onDelete: vi.fn(),
    onCompare: vi.fn(),
    ...over,
  };
  render(<SessionSelectBar {...props} />);
  return props;
}

describe("SessionSelectBar", () => {
  it("off: one Select button that calls onEnter", () => {
    const p = mount();
    expect(screen.getAllByRole("button")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(p.onEnter).toHaveBeenCalledTimes(1);
  });

  it("on: count, Delete… and Cancel", () => {
    const p = mount({ on: true, count: 2 });
    const count = screen.getByText("2 selected");
    expect(count.getAttribute("aria-live")).toBe("polite");
    fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    expect(p.onDelete).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(p.onExit).toHaveBeenCalledTimes(1);
  });

  it("Delete… is disabled at 0 selected", () => {
    const p = mount({ on: true, count: 0 });
    const del = screen.getByRole("button", { name: "Delete…" }) as HTMLButtonElement;
    expect(del.disabled).toBe(true);
    fireEvent.click(del);
    expect(p.onDelete).not.toHaveBeenCalled();
  });

  it("Compare… is enabled for 3 selected and shows no reason", () => {
    const p = mount({ on: true, count: 3 });
    const btn = screen.getByRole("button", { name: "Compare…" }) as HTMLButtonElement;
    expect(btn.hasAttribute("aria-disabled")).toBe(false);
    expect(btn.disabled).toBe(false);
    fireEvent.click(btn);
    expect(p.onCompare).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Select 2 to 8 drives to compare.")).toBeNull();
  });

  it.each([1, 9])("Compare… is aria-disabled and described at %i selected", (n) => {
    const p = mount({ on: true, count: n });
    const btn = screen.getByRole("button", { name: "Compare…" }) as HTMLButtonElement;
    expect(btn.getAttribute("aria-disabled")).toBe("true");
    expect(btn.disabled).toBe(false);
    btn.focus();
    expect(document.activeElement).toBe(btn);
    fireEvent.click(btn);
    expect(p.onCompare).not.toHaveBeenCalled();
    const reason = document.getElementById(btn.getAttribute("aria-describedby") ?? "");
    expect(reason?.textContent).toBe("Select 2 to 8 drives to compare.");
    expect(reason?.className).toContain("session-select-bar__reason");
  });

  it("action order is Compare…, Delete…, Cancel", () => {
    mount({ on: true, count: 3 });
    const names = screen.getAllByRole("button").map((b) => b.textContent);
    expect(names).toEqual(["Compare…", "Delete…", "Cancel"]);
  });

  it("Escape inside the bar calls onExit", () => {
    const p = mount({ on: true, count: 1 });
    fireEvent.keyDown(screen.getByRole("button", { name: "Cancel" }), { key: "Escape" });
    expect(p.onExit).toHaveBeenCalledTimes(1);
  });

  it("the bar is sticky with no shadow and no accent", () => {
    expect(barCss.length).toBeGreaterThan(100);
    const start = barCss.indexOf(".session-select-bar--on {");
    expect(start).toBeGreaterThan(-1);
    const block = barCss.slice(start, barCss.indexOf("}", start));
    expect(block).toMatch(/position:\s*sticky/);
    expect(block).toMatch(/top:\s*0/);
    expect(block).toMatch(/z-index:\s*1;/);
    expect(barCss).not.toMatch(/box-shadow/);
    expect(barCss).not.toMatch(/--color-accent/);
  });
});
