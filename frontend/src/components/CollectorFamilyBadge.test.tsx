import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { CollectorFamilyBadge } from "./CollectorFamilyBadge.tsx";
import familyCss from "./CollectorFamilyBadge.css?raw";
import collectorCss from "./CollectorBadge.css?raw";
import integrityCss from "./IntegrityBadge.css?raw";

function block(css: string, selector: string): string {
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared`).toBeGreaterThan(-1);
  return css.slice(start, css.indexOf("}", start));
}

describe("CollectorFamilyBadge", () => {
  it("renders Kismet with its title and a hidden Collector prefix", () => {
    const { container } = render(<CollectorFamilyBadge kind="kismet" />);
    const el = container.firstElementChild as HTMLElement;
    expect(el.className).toBe("collector-family");
    expect(el.textContent).toBe("Collector Kismet");
    expect(el.querySelector(".visually-hidden")?.textContent).toBe("Collector ");
    expect(el.getAttribute("title")).toBe(
      "Collector: Kismet. Read from the kind of capture file ingested, not from the version badge.",
    );
    // The visible word is exactly the family.
    expect(Array.from(el.childNodes).filter((n) => n.nodeType === 3)[0]?.textContent).toBe(
      "Kismet",
    );
  });

  it("renders airodump", () => {
    const { container } = render(<CollectorFamilyBadge kind="airodump" />);
    expect(container.textContent).toBe("Collector airodump");
  });

  it("null kind is the unknown state with a reason", () => {
    const { container } = render(<CollectorFamilyBadge kind={null} />);
    const el = container.firstElementChild as HTMLElement;
    expect(el.className).toBe("unknown");
    expect(el.getAttribute("title")).toBe("no collector kind recorded for this session");
  });

  it("is distinct from the other three badge kinds with colour removed", () => {
    const family = block(familyCss, ".collector-family");
    expect(family).toMatch(/background:\s*var\(--color-surface\)/);
    expect(family).toMatch(/border:\s*1px solid var\(--color-ink-muted\)/);
    expect(family).toMatch(/color:\s*var\(--color-ink\)/);
    expect(family).toMatch(/font-family:\s*var\(--font-sans\)/);
    expect(family).toMatch(/font-style:\s*normal/);
    // CollectorBadge base metrics.
    const base = block(collectorCss, ".collector-badge");
    for (const decl of [
      "font-size: var(--text-label)",
      "font-weight: var(--weight-semibold)",
      "line-height: var(--lh-label)",
      "padding: var(--space-xs) var(--space-sm)",
      "border-radius: var(--radius-sm)",
    ]) {
      expect(family).toContain(decl);
      expect(base).toContain(decl);
    }

    const classification = block(collectorCss, ".collector-badge--classification");
    const version = block(collectorCss, ".collector-badge--version");
    const integrity = block(integrityCss, ".integrity-badge--neutral");

    // version: mono + tinted fill; classification: dashed + font-synthesis none (G1-13); integrity: tinted fill.
    expect(version).toContain("var(--font-mono)");
    expect(family).not.toContain("var(--font-mono)");
    expect(classification).toMatch(/dashed/);
    expect(family).not.toMatch(/dashed/);
    expect(classification).toMatch(/font-synthesis:\s*none/);
    expect(family).not.toMatch(/italic/);
    expect(integrity).toContain("tint");
    expect(version).toContain("tint");
    expect(family).not.toContain("tint");
    expect(familyCss).not.toMatch(/--color-accent|--brand-fix|--color-warning/);
  });
});
