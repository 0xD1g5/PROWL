/**
 * `PqcChip` -- the five D-165 buckets, the defensive arms, both D-88 hooks and the
 * palette census (PQC-02, UI-SPEC § Color rules 1-2, § 1, § Accessibility).
 *
 * REF-DRIVE-BACKED AND FIXTURE-ONLY. ref-drive holds `broken_today`, `quantum_vulnerable`,
 * `quantum_weakened` and `unknown` rows, and **no `pqc_safe` row**: the `PQC-safe`
 * row below is FIXTURE-ONLY, as are the unrecognised-bucket, `__proto__` and null arms.
 *
 * The expected labels and tones are written out by hand from UI-SPEC's palette table,
 * not read from `PQC_LABEL`, so the matrix cannot agree with a wrong map by construction.
 *
 * ON COLOUR. jsdom paints nothing, so the tone is asserted as the modifier class and the
 * palette rules as a census over the comment-stripped stylesheet text (`?raw`), guarded
 * by a non-empty floor so the census cannot pass over an empty stub.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { PqcChip } from "./PqcChip.tsx";
import chipCss from "./PqcChip.css?raw";
import { PQC_BUCKETS } from "../table/pqcVocabulary.ts";

const EXPECTED: Record<string, { label: string; tone: string; glyph: string | null }> = {
  broken_today: { label: "Broken today", tone: "danger", glyph: "✕" },
  quantum_vulnerable: { label: "Quantum-vulnerable", tone: "warning", glyph: "!" },
  quantum_weakened: { label: "Quantum-weakened", tone: "outline", glyph: null },
  pqc_safe: { label: "PQC-safe", tone: "success", glyph: null },
  unknown: { label: "Unknown", tone: "neutral", glyph: null },
};

const TONES = ["danger", "warning", "outline", "success", "neutral"];

function chipOf(bucket: string | null, source: string | null) {
  const { container } = render(<PqcChip bucket={bucket} source={source} />);
  return container;
}

describe("PqcChip -- the five buckets", () => {
  it("covers every server bucket", () => {
    expect(PQC_BUCKETS.length).toBe(5);
    expect(Object.keys(EXPECTED).sort()).toEqual([...PQC_BUCKETS].sort());
  });

  it.each([...PQC_BUCKETS])("%s renders its label, tone, glyph and hooks", (bucket) => {
    const want = EXPECTED[bucket];
    const el = chipOf(bucket, "beacon_ie").querySelector<HTMLElement>(".pqc-chip");
    expect(el).not.toBeNull();
    expect(el!.classList.contains(`pqc-chip--${want.tone}`)).toBe(true);
    for (const other of TONES.filter((t) => t !== want.tone)) {
      expect(el!.classList.contains(`pqc-chip--${other}`)).toBe(false);
    }
    expect(el!.dataset.pqc).toBe(bucket);
    expect(el!.title).toBe(`pqc: ${bucket}; source: beacon_ie`);
    expect(el!.querySelector(".pqc-chip__text")?.textContent).toBe(want.label);
    const glyph = el!.querySelector(".pqc-chip__glyph");
    if (want.glyph === null) {
      expect(glyph).toBeNull();
    } else {
      expect(glyph?.textContent).toBe(want.glyph);
      expect(glyph?.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("broken_today from the CSV: danger, cross glyph, verbatim title", () => {
    const el = chipOf("broken_today", "csv").querySelector<HTMLElement>(".pqc-chip");
    expect(el!.className).toBe("pqc-chip pqc-chip--danger");
    expect(el!.querySelector(".pqc-chip__glyph")?.textContent).toBe("✕");
    expect(el!.querySelector(".pqc-chip__text")?.textContent).toBe("Broken today");
    expect(el!.title).toBe("pqc: broken_today; source: csv");
  });

  it("the accessible text is the label alone (the glyph is aria-hidden)", () => {
    const el = chipOf("quantum_vulnerable", "csv").querySelector<HTMLElement>(".pqc-chip")!;
    const spoken = Array.from(el.querySelectorAll("span"))
      .filter((s) => s.getAttribute("aria-hidden") !== "true" && s.children.length === 0)
      .map((s) => s.textContent)
      .join("");
    expect(spoken).toBe("Quantum-vulnerable");
  });
});

describe("PqcChip -- defensive arms", () => {
  it("source null drops the source clause from the title", () => {
    const el = chipOf("unknown", null).querySelector<HTMLElement>(".pqc-chip");
    expect(el!.title).toBe("pqc: unknown");
  });

  it("an unrecognised bucket renders itself in neutral tone", () => {
    const el = chipOf("future_bucket", null).querySelector<HTMLElement>(".pqc-chip");
    expect(el!.className).toBe("pqc-chip pqc-chip--neutral");
    expect(el!.querySelector(".pqc-chip__text")?.textContent).toBe("future_bucket");
    expect(el!.title).toBe("pqc: future_bucket");
    expect(el!.querySelector(".pqc-chip__glyph")).toBeNull();
  });

  it.each(["__proto__", "constructor", "toString", "valueOf"])(
    "an inherited prototype name %s is neutral, labelled itself, never in a class name",
    (bucket) => {
      const el = chipOf(bucket, null).querySelector<HTMLElement>(".pqc-chip");
      expect(el).not.toBeNull();
      expect(el!.className).toBe("pqc-chip pqc-chip--neutral");
      expect(el!.className).not.toContain(bucket);
      expect(el!.querySelector(".pqc-chip__text")?.textContent).toBe(bucket);
      expect(el!.querySelector(".pqc-chip__glyph")).toBeNull();
    },
  );

  it("a null bucket renders UnknownValue with the UI-SPEC title and no chip", () => {
    // Positive control first: the selector does match a chip when one is present.
    expect(chipOf("unknown", null).querySelector(".pqc-chip")).not.toBeNull();
    const c = chipOf(null, null);
    expect(c.querySelector(".pqc-chip")).toBeNull();
    const dash = c.querySelector(".unknown");
    expect(dash).not.toBeNull();
    expect(dash!.getAttribute("title")).toBe(
      "the server returned no post-quantum bucket for this row",
    );
  });
});

/** The stylesheet with every comment removed, so a token named in a comment cannot count. */
const css = chipCss.replace(/\/\*[\s\S]*?\*\//g, "");

/** Every `selector { body }` rule in the stripped stylesheet. */
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1].trim(),
  body: m[2],
}));

function ruleBody(selector: string): string {
  const hit = rules.filter((r) => r.selector === selector);
  expect(hit.length, `missing rule ${selector}`).toBe(1);
  return hit[0].body;
}

describe("PqcChip.css -- palette census (UI-SPEC rules 1-2)", () => {
  it("is not empty (jsdom cannot see paint)", () => {
    expect(chipCss.length, "PqcChip.css imported empty").toBeGreaterThan(100);
    expect(rules.length).toBeGreaterThan(0);
  });

  it("declares the geometry and all five tone rules", () => {
    expect(rules.length).toBeGreaterThan(0);
    const base = ruleBody(".pqc-chip");
    expect(base).toMatch(/padding:\s*var\(--space-xs\) var\(--space-sm\)/);
    expect(base).toMatch(/border-radius:\s*var\(--radius-sm\)/);
    expect(base).toMatch(/white-space:\s*nowrap/);
    for (const tone of TONES) ruleBody(`.pqc-chip--${tone}`);
  });

  it("rule 1: no --color-data-blue anywhere", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect((css.match(/--color-data-blue/g) ?? []).length).toBe(0);
  });

  it("no --color-accent anywhere", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect((css.match(/--color-accent/g) ?? []).length).toBe(0);
  });

  it("rule 2: --color-success appears only inside .pqc-chip--success", () => {
    const success = rules.filter((r) => r.body.includes("--color-success"));
    expect(success.length).toBeGreaterThan(0);
    expect(success.map((r) => r.selector)).toEqual([".pqc-chip--success"]);
  });

  it("the outline tone is ink on surface with an inset 1px border-strong edge", () => {
    const body = ruleBody(".pqc-chip--outline");
    expect(body).toContain("box-shadow: inset 0 0 0 1px var(--color-border-strong)");
    expect(body).toContain("background: var(--color-surface)");
    expect(body).toContain("color: var(--color-ink)");
  });

  it("uses tokens only: no hex colour literal", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });
});
