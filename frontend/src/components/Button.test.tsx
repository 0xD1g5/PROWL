import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Button } from "./Button.tsx";
import buttonCssRaw from "./Button.css?raw";

const buttonCss = buttonCssRaw.replace(/\/\*[\s\S]*?\*\//g, "");

describe("Button variants", () => {
  it("danger renders class `btn btn--danger`", () => {
    render(<Button variant="danger">Delete query</Button>);
    expect(screen.getByRole("button", { name: "Delete query" }).className).toBe(
      "btn btn--danger",
    );
  });

  it("secondary still renders `btn btn--secondary` (positive control)", () => {
    render(<Button variant="secondary">Cancel</Button>);
    expect(screen.getByRole("button", { name: "Cancel" }).className).toBe(
      "btn btn--secondary",
    );
  });

  it("danger is built from the danger tokens and never the accent", () => {
    const start = buttonCss.indexOf(".btn--danger {");
    expect(start).toBeGreaterThan(-1);
    const block = buttonCss.slice(start, buttonCss.indexOf("}", start));
    expect(block).toContain("var(--color-danger)");
    expect(block).not.toContain("--color-accent");
    expect(buttonCss).toContain(".btn--danger:hover:not(:disabled)");
    expect(buttonCss).toContain("var(--color-danger-tint)");
  });
});

describe("Button primary and secondary tokens (D-696, D-677)", () => {
  const block = (sel: string) => {
    const start = buttonCss.indexOf(`${sel} {`);
    expect(start).toBeGreaterThan(-1);
    return buttonCss.slice(start, buttonCss.indexOf("}", start));
  };

  it("primary fills with the accent and labels with --color-on-accent, never a literal", () => {
    const b = block(".btn--primary");
    expect(b).toContain("background: var(--color-accent)");
    expect(b).toContain("color: var(--color-on-accent)");
    expect(buttonCss).toContain("var(--color-accent-hover)");
    expect(buttonCss).not.toMatch(/color:\s*(#fff|white)/i);
  });

  it("keeps the 40 px visual height and 44 px hit target", () => {
    const b = block(".btn");
    expect(b).toContain("height: var(--control-h)");
    expect(b).toContain("min-height: var(--touch-min)");
  });

  it("secondary reads no accent token and uses the strong hairline", () => {
    const b = block(".btn--secondary");
    expect(b).not.toContain("--color-accent");
    expect(b).toContain("var(--color-border-strong)");
    expect(b).toContain("var(--color-ink)");
  });
});

describe("Button ref (review WR-08)", () => {
  it("hands its ref to the underlying button element", () => {
    const ref = { current: null as HTMLButtonElement | null };
    render(
      <Button variant="secondary" ref={ref}>
        Focus me
      </Button>,
    );
    expect(ref.current).toBe(screen.getByRole("button", { name: "Focus me" }));
  });
});

describe("Button link buttons follow D-750 (D-768)", () => {
  // jsdom has no hover, focus-visible or paint, so the underline states are measured on the
  // built bundle (29-24 SUMMARY); these rows pin the rule shape and that it reaches no non-link.
  const flat = (s: string) => s.replace(/\s+/g, " ").trim();

  it("a.btn is bare at rest; a.btn:hover and a.btn:focus-visible underline", () => {
    const rest = buttonCss.match(/(?:^|\})\s*(a\.btn)\s*\{([^}]*)\}/);
    expect(rest).not.toBeNull();
    expect(flat(rest![2]!)).toBe("text-decoration: none;");
    const live = buttonCss.match(/(a\.btn:hover,\s*a\.btn:focus-visible)\s*\{([^}]*)\}/);
    expect(live).not.toBeNull();
    expect(flat(live![2]!)).toBe("text-decoration: underline;");
  });

  it("no underline selector matches a non-anchor button element", () => {
    render(<Button variant="secondary">Columns</Button>);
    const b = screen.getByRole("button", { name: "Columns" });
    for (const sel of ["a.btn", "a.btn:hover", "a.btn:focus-visible"]) {
      expect(b.matches(sel.replace(/:(hover|focus-visible)$/, "")), sel).toBe(false);
    }
  });

  it("the .btn base rule still holds the visual height and the hit area", () => {
    const start = buttonCss.indexOf(".btn {");
    const b = buttonCss.slice(start, buttonCss.indexOf("}", start));
    expect(b).toContain("height: var(--control-h)");
    expect(b).toContain("min-height: var(--touch-min)");
  });
});
