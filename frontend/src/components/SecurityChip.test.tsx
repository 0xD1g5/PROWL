/**
 * `SecurityChip` -- all nine arms, both glyphs, both D-88 hooks and the greyscale claim
 * (TBL-04, D-87, D-88, D-89, D-90).
 *
 * WHICH ARMS ARE REF-DRIVE-BACKED AND WHICH ARE FIXTURE-ONLY, stated here so no reader takes
 * a green row for evidence the capture exhibits the case. Measured 2026-09-29:
 *
 *   ref-drive-backed: `wpa2` 1005 · `wpa3_transition` 937 · `enterprise` 869 · `open` 648 ·
 *                 `unknown` 135 · `wpa` 111 · `wep` 1
 *   FIXTURE-ONLY: **`wpa3` -- 0 rows** (`rowWpa3`) and the **`null` arm -- 0 rows**
 *                 (`rowNullSecurity`).
 *
 * A test claiming to exercise the plain-`wpa3` arm against the ref-drive database would be
 * the phase's standing hazard in its structurally-unachievable shape: green while
 * examining nothing. It is reachable only through the fixture, and the fixture is used.
 *
 * ON THE EXPECTED-LABEL TABLE BELOW. The eight class arms are DRIVEN from
 * `SECURITY_CLASSES`, so the matrix cannot silently lose a class -- but the expected
 * label of each is written out INDEPENDENTLY here, not read from the vocabulary module's
 * label map. A matrix derived from the same map it is checking is two consistently-blind
 * sets: Phase 3's census recorded exactly that, where a table derived from the census
 * would have kept a set-equality green over two equally-wrong sets.
 *
 * ON COLOUR. jsdom applies no imported stylesheet, so a test reading
 * `getComputedStyle().color` would report nothing either way -- the standing hazard in
 * its blind-by-environment shape. The tone is therefore asserted as the MODIFIER CLASS on
 * the element, and the stylesheet's own declarations are asserted against its text
 * through Vite's `?raw` query, guarded against the empty-string CSS stub.
 *
 * ON ABSENCE ASSERTIONS. Every one below is scoped to the `data-security-class`
 * attribute or to a specific element, never to the rendered text of the whole container:
 * a text-wide absence assertion is reddened by an innocent neighbour, which Phase 5
 * recorded happening four times. And each absence claim is preceded by a positive render
 * proving its selector matches when the subject IS present (RESEARCH Q-2).
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { SecurityChip, securityGlyph } from "./SecurityChip.tsx";
import chipCss from "./SecurityChip.css?raw";
import { SECURITY_CLASSES } from "../table/vocabulary.ts";
import { rowNullSecurity, rowWpa3 } from "../test/fixtures.ts";

/**
 * The eight expected renderings, written out by hand from `06-UI-SPEC.md` § "The eight
 * chips -- the complete table". Independent of the mapping under test, on purpose.
 */
const EXPECTED: Record<
  string,
  { label: string; tone: string; glyph: string | null; provenance: string }
> = {
  wep: { label: "WEP", tone: "danger", glyph: "✕", provenance: "ref-drive 1" },
  open: { label: "Open", tone: "warning", glyph: "!", provenance: "ref-drive 648" },
  wpa: { label: "WPA", tone: "success", glyph: null, provenance: "ref-drive 111" },
  wpa2: { label: "WPA2", tone: "success", glyph: null, provenance: "ref-drive 1005" },
  wpa3: { label: "WPA3", tone: "success", glyph: null, provenance: "FIXTURE-ONLY, ref-drive 0" },
  wpa3_transition: {
    label: "WPA3-transition",
    tone: "data-blue",
    glyph: null,
    provenance: "ref-drive 937",
  },
  enterprise: {
    label: "Enterprise",
    tone: "data-blue",
    glyph: null,
    provenance: "ref-drive 869",
  },
  unknown: { label: "Unknown", tone: "neutral", glyph: null, provenance: "ref-drive 135" },
};

/** Renders and returns the chip element, failing by name when no chip was drawn. */
function renderChip(value: string) {
  const { container } = render(<SecurityChip value={value} />);
  const chip = container.querySelector("[data-security-class]");
  if (chip === null) {
    throw new Error(`SecurityChip rendered no chip element for value ${value}`);
  }
  return { container, chip };
}

describe("SecurityChip -- the eight engine classes (D-87, D-88, D-89)", () => {
  // Guard the matrix itself: a truncated vocabulary would quietly shrink the loop below
  // and every remaining row would still pass.
  it("drives its matrix from all eight engine classes", () => {
    expect(SECURITY_CLASSES).toHaveLength(8);
    expect(Object.keys(EXPECTED).sort()).toEqual([...SECURITY_CLASSES].sort());
  });

  for (const value of SECURITY_CLASSES) {
    const expected = EXPECTED[value];

    it(`renders ${value} as "${expected.label}" with the ${expected.tone} tone and D-88's two verbatim hooks (${expected.provenance})`, () => {
      const { chip } = renderChip(value);

      // The presentation label the operator reads (D-88 half one).
      expect(chip.textContent).toContain(expected.label);

      // The engine's value, verbatim, in both hooks (D-88 half two, D-60).
      expect(chip.getAttribute("data-security-class")).toBe(value);
      expect(chip.getAttribute("title")).toBe(`security_class: ${value}`);

      // The tone, asserted as a class because jsdom loads no stylesheet.
      expect(chip.classList.contains(`security-chip--${expected.tone}`)).toBe(true);

      const glyphEl = chip.querySelector('[aria-hidden="true"]');
      if (expected.glyph === null) {
        // Absence, scoped to the chip's own aria-hidden child -- never to the whole
        // container's text, which an innocent neighbour would redden.
        expect(glyphEl).toBeNull();
      } else {
        expect(glyphEl).not.toBeNull();
        expect(glyphEl?.textContent).toBe(expected.glyph);
      }
    });
  }

  /**
   * D-87's green arm, reached through the fixture rather than through ref-drive. Kept as its
   * own case so the zero-row fact is asserted, not merely commented: if `rowWpa3` ever
   * stopped carrying `wpa3` the loop above would still cover the string literal and this
   * would be the only row that noticed.
   */
  it("reaches the wpa3 arm through rowWpa3, the only route ref-drive's zero rows leave open (D-87)", () => {
    expect(rowWpa3.security_class).toBe("wpa3");
    const { chip } = renderChip(rowWpa3.security_class as string);
    expect(chip.textContent).toBe("WPA3");
    expect(chip.classList.contains("security-chip--success")).toBe(true);
    // NOT the data-blue of transition mode: that blue marks a notable configuration
    // which still accepts WPA2 clients, not a better one.
    expect(chip.classList.contains("security-chip--data-blue")).toBe(false);
  });

  /**
   * The greyscale claim, as a falsifiable property. Strip every colour and no chip
   * becomes any other chip.
   */
  it("renders eight pairwise-distinct labels, so no chip survives greyscale as another (D-89)", () => {
    const labels = SECURITY_CLASSES.map((value) => {
      const { chip } = renderChip(value);
      return chip.textContent ?? "";
    });
    expect(labels).toHaveLength(8);
    expect(new Set(labels).size).toBe(8);
  });

  /**
   * An unrecognised value cannot arrive from a hand-edited URL today -- rows come from
   * the API -- but a wire change could produce one, and the honest rendering of an
   * unknown string is the string. Never `undefined`, never a crash, never an invented
   * class built from the value (T-06-24).
   */
  it("renders an unrecognised value as itself with the neutral tone, never undefined", () => {
    const { chip } = renderChip("sae_pk_only");
    expect(chip.textContent).toBe("sae_pk_only");
    expect(chip.textContent).not.toContain("undefined");
    expect(chip.classList.contains("security-chip--neutral")).toBe(true);
    expect(chip.className).not.toContain("sae_pk_only");
  });

  /**
   * WR-01's sharper tail, fixed in the same pass even though it is LATENT.
   *
   * `SECURITY_TONE` and `SECURITY_GLYPH` are object literals, so `MAP[value]` walks the
   * prototype chain and a `??` fallback never fires for an inherited member name. The
   * tone's tail is the worse one: `SECURITY_TONE["toString"]` is a FUNCTION, so
   * `` `security-chip--${tone}` `` interpolates
   * `security-chip--function toString() { [native code] }` into a `className` -- a class
   * name assembled from a wire value, which is the one thing T-06-24 forbids by name in
   * this file. `SECURITY_GLYPH["valueOf"]` is the other: it is not `undefined`, so the
   * glyph span mounts and React is handed a function as a child.
   *
   * NOT reachable from a URL today -- `value` comes from `row.original.security_class`,
   * which the engine writes from a closed vocabulary -- so this is pinned as the latent
   * path it is. A wire change is what would open it.
   */
  it("WR-01: an inherited `Object.prototype` name gets the neutral tone and no glyph", () => {
    for (const inherited of ["toString", "valueOf", "constructor", "__proto__"]) {
      const { chip } = renderChip(inherited);
      // The tone came from the fixed table's FALLBACK, not from the prototype.
      expect(chip.classList.contains("security-chip--neutral")).toBe(true);
      // The whole of T-06-24: nothing from the value reached the class attribute.
      expect(chip.className).toBe("security-chip security-chip--neutral");
      expect(chip.className).not.toContain("native code");
      expect(chip.className).not.toContain(inherited);
      // No glyph, because the glyph table has no own entry for it.
      expect(chip.querySelector(".security-chip__glyph")).toBeNull();
      // And the label is the value itself, through `securityLabel`'s own-property lookup.
      expect(chip.textContent).toBe(inherited);
    }
    // Non-empty subject: the glyph selector asserted absent above DOES match a real one.
    expect(
      renderChip("wep").chip.querySelector(".security-chip__glyph")?.textContent,
    ).toBe("✕");
  });
});

describe("SecurityChip -- the null arm (FIXTURE-ONLY, ref-drive 0 rows)", () => {
  /**
   * The positive control. The absence claim below is worth nothing unless this selector
   * matches when a chip IS present, so it is proven live first, in the same file and
   * against the same query.
   */
  it("proves the data-security-class selector matches a real chip before any absence is claimed", () => {
    const { container } = render(<SecurityChip value="wpa2" />);
    expect(container.querySelector("[data-security-class]")).not.toBeNull();
  });

  it("renders UnknownValue and NO chip element for a null class -- an absence is not a ninth class", () => {
    expect(rowNullSecurity.security_class).toBeNull();
    const { container } = render(
      <SecurityChip value={rowNullSecurity.security_class} />,
    );

    const dash = container.querySelector('[role="img"]');
    expect(dash).not.toBeNull();
    expect(dash?.getAttribute("title")).toBe(
      "no security class is recorded for this row",
    );
    expect(dash?.textContent).toBe("—");

    // The absence, over the selector proven live in the case above.
    expect(container.querySelector("[data-security-class]")).toBeNull();
    // And the word the grey `unknown` chip carries never appears for an absence: 145
    // measured rows against 0 is the distinction this phase is most likely to lose.
    expect(dash?.textContent).not.toContain("Unknown");
  });
});

describe("SecurityChip.css -- the shipped declarations (D-90)", () => {
  it("declares the shared chip rule with IntegrityBadge's geometry plus nowrap", () => {
    // Guard first: prove the stylesheet arrived with content at all. Without this, every
    // assertion below is a match over an empty string -- green while examining nothing.
    expect(chipCss.length, "SecurityChip.css imported empty").toBeGreaterThan(100);
    expect(chipCss).toContain(".security-chip {");
    expect(chipCss).toMatch(/white-space:\s*nowrap/);
    expect(chipCss).toMatch(/padding:\s*var\(--space-xs\) var\(--space-sm\)/);
    expect(chipCss).toMatch(/border-radius:\s*var\(--radius-sm\)/);
  });

  it("declares five tone modifiers and never reaches for the interactive accent", () => {
    expect(chipCss.length, "SecurityChip.css imported empty").toBeGreaterThan(100);
    for (const tone of ["danger", "warning", "success", "data-blue", "neutral"]) {
      expect(chipCss, `missing .security-chip--${tone}`).toContain(
        `.security-chip--${tone} {`,
      );
    }
    // --color-accent means "you can act on this"; a security chip is not actionable.
    expect(chipCss).not.toContain("var(--color-accent");
    // Text on a tint takes the -strong variant, never the fill-floor token.
    expect(chipCss).toContain("var(--color-data-blue-strong)");
    expect(chipCss).not.toMatch(/var\(--color-data-blue\)/);
  });
});

describe("securityGlyph", () => {
  it("returns the glyph for wep and open only", () => {
    expect(securityGlyph("wep")).toBe("✕");
    expect(securityGlyph("open")).toBe("!");
    expect(securityGlyph("wpa2")).toBeUndefined();
  });
  it("returns undefined for inherited names", () => {
    expect(securityGlyph("toString")).toBeUndefined();
    expect(securityGlyph("__proto__")).toBeUndefined();
  });
});
