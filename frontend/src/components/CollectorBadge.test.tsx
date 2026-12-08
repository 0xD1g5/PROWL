/**
 * CollectorBadge -- three ordered variants (D-21, UI-SPEC section 3(b)).
 *
 * ON THE MONOCHROME ASSERTION. UI-SPEC's rule is that the version and non-version
 * variants are distinguishable **with colour removed**. A test that only asserts two
 * different class names proves the classes differ, not that the STYLES behind them
 * differ on a non-colour property -- and jsdom does not apply the imported stylesheet,
 * so `getComputedStyle` here would report nothing either way and would be a check that
 * ran and examined nothing. The last test therefore imports the stylesheet with Vite's
 * `?raw` query and asserts on the declarations themselves. That is the only place in
 * this file where the monochrome claim is actually tested.
 *
 * That import needs `test.css: true` in vite.config.ts. Vitest stubs CSS imports to an
 * EMPTY STRING by default -- measured here: `collectorCss.length` was 0 before the flag
 * and 1785 after -- so without it every assertion in the last test would have passed
 * over `""` and proved nothing. `cssBlock` therefore fails by NAME on an absent
 * selector rather than returning an empty slice, so a regression in that config shows
 * up as a red test and not as a green one examining nothing.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { CollectorBadge } from "./CollectorBadge.tsx";
import collectorCss from "./CollectorBadge.css?raw";
import { cardHappy, cardNoMeta } from "../test/fixtures.ts";

function renderCollector(collector: string | null) {
  const { container } = render(<CollectorBadge collector={collector} />);
  const el = container.firstElementChild;
  if (el === null) {
    throw new Error("CollectorBadge rendered nothing");
  }
  return { el, text: container.textContent ?? "" };
}

/**
 * The two rule blocks, as written on disk. Imported with Vite's `?raw` query so the
 * bundler resolves the path relative to THIS module -- it cannot drift with the
 * runner's working directory, and a rename that breaks it is a build error rather than
 * a silently empty string that would make every assertion below vacuous.
 */
function cssBlock(selector: string): string {
  const css = collectorCss;
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared in CollectorBadge.css`).toBeGreaterThan(-1);
  return css.slice(start, css.indexOf("}", start));
}

describe("CollectorBadge", () => {
  it("variant 1 -- a null collector is the unknown state, with a reason", () => {
    // UNREACHABLE against the real API today: engine/ingest.py:105 writes the literal
    // 'legacy airodump' when there is no .meta, so `collector` is never null. The branch
    // is defensive code and this test is what keeps it honest rather than merely
    // present -- the field is typed `str | None` on the wire, and a future collector, a
    // migration, or a hand-edited database can all produce it.
    const { el, text } = renderCollector(null);
    expect(text).toContain("—");
    expect(el.getAttribute("title")).toBe("no collector recorded for this session");
    expect(el.className).toBe("unknown");
  });

  it("variant 2 -- 'legacy airodump' is a classification, not a version, and not unknown", () => {
    // The fixture, not a hand-typed literal: this is what the engine really writes.
    expect(cardNoMeta.collector).toBe("legacy airodump");

    const { el, text } = renderCollector(cardNoMeta.collector);
    expect(text).toContain("legacy airodump");

    // It is NOT the unknown state. Mapping it to an em-dash would discard a real
    // classification -- the format IS legacy airodump output. This assertion is what
    // the D-21 falsification reddens.
    expect(text).not.toContain("—");

    expect(el.className).toContain("collector-badge--classification");
    expect(el.className).not.toContain("collector-badge--version");
    expect(el.getAttribute("title")).toBe(
      "no .meta was present; the capture was classified by format",
    );
  });

  it("variant 3 -- any other string is a real collector version (the catch-all, last)", () => {
    expect(cardHappy.collector).toBe("airodump-ng 1.7");

    const { el, text } = renderCollector(cardHappy.collector);
    expect(text).toContain("airodump-ng 1.7");
    expect(el.className).toContain("collector-badge--version");
    expect(el.className).not.toContain("collector-badge--classification");
  });

  it("the two rendered variants are distinguishable with all colour removed", () => {
    const classification = cssBlock(".collector-badge--classification");
    const version = cssBlock(".collector-badge--version");

    // Border STYLE, not border colour.
    expect(classification).toMatch(/border:[^;]*dashed/);
    expect(version).toMatch(/border:[^;]*solid/);

    // Typeface. Mono is this system's signal for "a figure you can compare"; a
    // classification is not one, so the non-version variant is sans, with font synthesis off (G1-13: no synthesized italic).
    expect(classification).toContain("var(--font-sans)");
    expect(classification).toMatch(/font-synthesis:\s*none/);
    expect(version).toContain("var(--font-mono)");

    // Fill: none versus tinted -- also a non-colour distinction, because `transparent`
    // is the absence of a fill rather than a different one.
    expect(classification).toMatch(/background:\s*transparent/);
    expect(version).toContain("var(--color-neutral-tint)");

    // And the negative: neither variant may rely on colour alone. If every declaration
    // that differs between the two blocks were a --color-* token, this rule would be
    // violated no matter what the two blocks looked like individually.
    const nonColourDiff = [/dashed/, /font-synthesis:\s*none/, /var\(--font-sans\)/].some((re) =>
      re.test(classification),
    );
    expect(nonColourDiff).toBe(true);
  });
});
