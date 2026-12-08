/**
 * Wordmark.css and brand tokens census (15-02, D-03, D-05). jsdom has no layout, so the
 * stylesheets are parsed from their raw text.
 */

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Wordmark } from "./Wordmark";

import wordmarkCss from "./Wordmark.css?raw";
import tokensCss from "../styles/tokens.css?raw";

const strip = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "");
const css = strip(wordmarkCss);

const decls = (body: string) =>
  body.split(";").map((d) => d.replace(/\s+/g, " ").trim()).filter(Boolean);

function mediaBlock(prelude: string): { start: number; body: string } | null {
  const start = css.indexOf(`@media ${prelude} {`);
  if (start < 0) return null;
  let depth = 0;
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}" && --depth === 0) {
      return { start, body: css.slice(css.indexOf("{", start) + 1, i) };
    }
  }
  return null;
}

function rulesOf(src: string) {
  return Array.from(src.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
    selector: m[1]!.trim(),
    body: m[2]!,
  }));
}

const count = (hay: string, needle: string) => hay.split(needle).length - 1;

describe("Wordmark.css and brand tokens (D-03, D-05)", () => {
  it("tokens.css declares each brand token exactly once after the Phase 15 brand fence", () => {
    const fence = tokensCss.indexOf("Phase 15 brand");
    expect(fence).toBeGreaterThan(0);
    const after = tokensCss.slice(fence);
    for (const decl of [
      "--brand-ink: #0D0124;",
      "--brand-fix: #24CDE0;",
      "--brand-wordmark-h: 32px;",
      "--brand-wordmark-h-wide: 40px;",
    ]) {
      expect(count(tokensCss, decl)).toBe(1);
      expect(after).toContain(decl);
    }
  });

  it("no other token references the Fix token and --color-accent is unchanged", () => {
    const lines = tokensCss.split("\n").filter((l) => l.includes("var(--brand-fix)"));
    expect(lines).toEqual([]);
    expect(tokensCss).toMatch(/--color-accent:\s*#3B6FE0;/);
  });

  it("sizes the wordmark by token, mobile-first", () => {
    const top = rulesOf(css.replace(/@media[^{]*\{[\s\S]*?\}\s*\}/g, ""));
    const base = top.find((r) => r.selector === ".wordmark");
    expect(base).toBeDefined();
    expect(decls(base!.body)).toEqual([
      "display: block",
      "height: var(--brand-wordmark-h)",
      "width: auto",
    ]);
    const wide = mediaBlock("(min-width: 640px)");
    expect(wide).not.toBeNull();
    const rules = rulesOf(wide!.body);
    expect(rules.map((r) => r.selector)).toEqual([".wordmark"]);
    expect(decls(rules[0]!.body)).toEqual(["height: var(--brand-wordmark-h-wide)"]);
  });

  it("colours only through the brand tokens, by class", () => {
    const rules = rulesOf(css);
    const ink = rules.find((r) => r.selector === ".wordmark__ink");
    const fix = rules.find((r) => r.selector === ".wordmark__fix");
    expect(decls(ink!.body)).toEqual(["stroke: var(--brand-ink)"]);
    expect(decls(fix!.body)).toEqual(["fill: var(--brand-fix)"]);
  });

  it("holds no hex or px literal in a declaration value", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}/);
    const values = rulesOf(css).flatMap((r) => decls(r.body));
    for (const d of values) expect(d).not.toMatch(/\d+px/);
  });

  it("names the Fix token exactly once, comments included", () => {
    expect(count(wordmarkCss, "--brand-fix")).toBe(1);
  });
});

describe("Wordmark (D-01, D-02, D-04, D-06)", () => {
  it("is an svg named PROWL with the brand viewBox and no namespace, size, title or desc", () => {
    render(<Wordmark />);
    const svg = screen.getByRole("img", { name: "PROWL" });
    expect(svg.tagName.toLowerCase()).toBe("svg");
    expect(svg.getAttribute("class")).toBe("wordmark");
    expect(svg.getAttribute("viewBox")).toBe("0 0 716.54 210");
    expect(svg.hasAttribute("xmlns")).toBe(false);
    expect(svg.hasAttribute("width")).toBe(false);
    expect(svg.hasAttribute("height")).toBe(false);
    expect(svg.querySelector("title")).toBeNull();
    expect(svg.querySelector("desc")).toBeNull();
  });

  it("is not interactive", () => {
    render(<Wordmark />);
    const svg = screen.getByRole("img", { name: "PROWL" });
    expect(svg.closest("a,button")).toBeNull();
    expect(svg.hasAttribute("tabindex")).toBe(false);
    expect(svg.hasAttribute("onclick")).toBe(false);
  });

  it("holds 60 mask fixes and exactly one Fix element at the brand coordinates", () => {
    const { container } = render(<Wordmark />);
    expect(container.querySelectorAll("mask circle")).toHaveLength(60);
    const fix = container.querySelectorAll(".wordmark__fix");
    expect(fix).toHaveLength(1);
    expect(fix[0]!.tagName.toLowerCase()).toBe("circle");
    expect(fix[0]!.getAttribute("cx")).toBe("106");
    expect(fix[0]!.getAttribute("cy")).toBe("80.5");
    expect(fix[0]!.getAttribute("r")).toBe("6");
  });

  it("keeps ids unique across instances and every url ref resolves in its own svg", () => {
    const { container } = render(
      <>
        <Wordmark />
        <Wordmark />
      </>,
    );
    const ids = Array.from(container.querySelectorAll("[id]")).map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
    for (const bare of ["fixes", "cap40", "t"]) expect(ids).not.toContain(bare);
    for (const svg of Array.from(container.querySelectorAll("svg"))) {
      const refs = Array.from(svg.querySelectorAll("[mask],[clip-path]")).flatMap((e) =>
        [e.getAttribute("mask"), e.getAttribute("clip-path")].filter(
          (v): v is string => v !== null,
        ),
      );
      expect(refs.length).toBe(2);
      for (const ref of refs) {
        const m = /^url\(#(.+)\)$/.exec(ref);
        expect(m).not.toBeNull();
        expect(svg.querySelector(`[id="${m![1]}"]`)).not.toBeNull();
      }
    }
  });

  it("puts no var() or Fix hex in any paint attribute", () => {
    const { container } = render(<Wordmark />);
    const hexes: string[] = [];
    for (const el of Array.from(container.querySelectorAll("*"))) {
      for (const name of ["fill", "stroke"]) {
        const v = el.getAttribute(name);
        if (v === null) continue;
        expect(v).not.toContain("var(");
        expect(v.toLowerCase()).not.toContain("24cde0");
        if (v.startsWith("#")) hexes.push(v);
      }
    }
    expect(Array.from(new Set(hexes)).sort()).toEqual(["#000", "#fff"]);
  });

  it("keeps the dashed error ring and the half-opacity ghost point", () => {
    const { container } = render(<Wordmark />);
    expect(container.querySelector('circle[stroke-dasharray="4.2 3.0"]')).not.toBeNull();
    expect(container.querySelector('circle[opacity=".5"]')).not.toBeNull();
  });
});
