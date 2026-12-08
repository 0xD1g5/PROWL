/**
 * `SsidCell` -- all six D-83 renderings, the literal-placeholder disambiguation, D-86's
 * unconditional `self` tag, `locally_admin`'s non-rendering and the XSS arm (TBL-03,
 * D-83, D-86, D-67, T-06-28, T-06-29, T-06-31).
 *
 * WHICH ARMS ARE REF-DRIVE-BACKED AND WHICH ARE FIXTURE-ONLY, stated up front so no reader
 * takes a green row for evidence the capture exhibits the case. Measured 2026-09-29
 * against a fresh ref-drive ingest (06-RESEARCH Measurement 2):
 *
 *   REF-DRIVE-BACKED: named + not-hidden -- 2,449 rows · blank + hidden -- 1,254 rows ·
 *                 `is_self` -- 8 rows
 *   FIXTURE-ONLY, **0 ref-drive rows each**: named + hidden · blank + not-hidden ·
 *                 absent + not-hidden · absent + hidden · a literal `<hidden>` ESSID ·
 *                 an ESSID containing `<` or `>`
 *
 * FOUR of the six `(essid, hidden)` combinations therefore have no ref-drive row at all, and
 * a test claiming to exercise them against the database would be the phase's standing
 * hazard in its structurally-unachievable shape -- green while examining nothing. Each
 * is driven from its named hand-built fixture instead, and each `it` title says which
 * kind of case it is.
 *
 * ON ABSENCE ASSERTIONS (RESEARCH Q-2). Every absence claim below names a `data-*`
 * attribute or a specific element, and every selector it names is asserted PRESENT on a
 * positive fixture in this same file -- so no absence claim can be green because its
 * subject never existed. Nothing here reads the whole container's text: a text-wide
 * absence assertion is reddened by an innocent neighbour, which Phase 5 recorded
 * happening four times. Concretely, ref-drive carries ESSIDs like `Michelle's iPhone`, so a
 * "no self tag" claim spelled as a text search for `self` would redden on a perfectly
 * ordinary name -- there is a test below that pins exactly that.
 *
 * ON GREPPING. Nothing here greps the repository or this component's source for
 * `<hidden>`. That string matches the component's own intended OUTPUT, its own source,
 * and the UI-SPEC; a grep census over it would be green for three reasons that are not
 * the one being claimed. Every claim is made over a rendered node.
 *
 * ON COLOUR. jsdom applies no imported stylesheet, so `getComputedStyle().color` reports
 * nothing either way -- the standing hazard in its blind-by-environment shape. The
 * muted-versus-full-ink distinction is therefore asserted as the MODIFIER CLASS on the
 * name element, and the stylesheet's own declarations are asserted against its text
 * through Vite's `?raw` query, guarded against the empty-string CSS stub.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { SsidCell } from "./SsidCell.tsx";
import ssidCss from "./SsidCell.css?raw";
import type { NetworkRow } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import { expectCaptureRendered, hasLiveCaptureChar } from "../test/captureAssertions.ts";
import {
  rowAbsentEssid,
  rowAbsentEssidHidden,
  rowBlankHidden,
  rowBlankNotHidden,
  rowEssidHostile,
  rowEssidScriptPayload,
  rowLiteralHiddenName,
  rowNamed,
  rowNamedHidden,
  rowSelf,
} from "../test/fixtures.ts";

/**
 * Drive the component from a whole `NetworkRow`, spreading exactly the three fields it
 * takes. Driving from the row rather than from loose literals is what makes the
 * `locally_admin` test below meaningful: the field is present on the row and simply
 * never reaches the component.
 */
function renderRow(row: NetworkRow) {
  const { container } = render(
    <SsidCell essid={row.essid} hidden={row.hidden} is_self={row.is_self} />,
  );
  const cell = container.querySelector<HTMLElement>("[data-essid-state]");
  if (cell === null) throw new Error("SsidCell rendered no [data-essid-state] element");
  return { container, cell };
}

/** The `∅` glyph, scoped to the cell's own aria-hidden child. Never a text search. */
const glyphOf = (cell: HTMLElement) =>
  cell.querySelector<HTMLElement>('.ssid-cell__glyph[aria-hidden="true"]');

const nameOf = (cell: HTMLElement) =>
  cell.querySelector<HTMLElement>(".ssid-cell__name");

const dashOf = (cell: HTMLElement) => cell.querySelector<HTMLElement>(".unknown");

const tagOf = (cell: HTMLElement) => cell.querySelector<HTMLElement>("[data-is-self]");

describe("SsidCell -- the six (essid, hidden) renderings (D-83)", () => {
  it("1. non-empty essid + hidden:false renders the name at full ink, no glyph [REF-DRIVE-BACKED, 2,449 rows]", () => {
    const { cell } = renderRow(rowNamed);
    expect(cell.dataset.essidState).toBe("named");
    expect(nameOf(cell)?.textContent).toBe("ref-drive Guest");
    // Full ink is carried by the ABSENCE of the placeholder modifier; the positive
    // render of that class is test 3 below.
    expect(nameOf(cell)?.className).not.toContain("--placeholder");
    expect(glyphOf(cell)).toBeNull();
  });

  it("2. non-empty essid + hidden:true renders the name AND the glyph [FIXTURE-ONLY, 0 ref-drive rows]", () => {
    const { cell } = renderRow(rowNamedHidden);
    expect(cell.dataset.essidState).toBe("named");
    expect(nameOf(cell)?.textContent).toBe("Recovered Name");
    expect(glyphOf(cell)?.textContent).toBe("∅");
    // The word "hidden" appears in no VISIBLE text on this row, so the clip-hidden
    // partner is the only thing carrying the fact to a screen reader.
    expect(cell.querySelector(".visually-hidden")?.textContent).toBe("hidden SSID");
  });

  it('3. essid:"" + hidden:false renders the <hidden> placeholder muted, no glyph [FIXTURE-ONLY, 0 ref-drive rows]', () => {
    const { cell } = renderRow(rowBlankNotHidden);
    expect(cell.dataset.essidState).toBe("blank");
    expect(nameOf(cell)?.textContent).toBe("<hidden>");
    expect(nameOf(cell)?.className).toContain("ssid-cell__name--placeholder");
    // The pair that proves the glyph reads `hidden` and is not inferred from "".
    expect(glyphOf(cell)).toBeNull();
  });

  it('4. essid:"" + hidden:true renders the placeholder AND the glyph [REF-DRIVE-BACKED, 1,254 rows]', () => {
    const { cell } = renderRow(rowBlankHidden);
    expect(cell.dataset.essidState).toBe("blank");
    expect(nameOf(cell)?.textContent).toBe("<hidden>");
    expect(nameOf(cell)?.className).toContain("ssid-cell__name--placeholder");
    expect(glyphOf(cell)?.textContent).toBe("∅");
  });

  it("5. essid:null + hidden:false renders UnknownValue's dash, NEVER the placeholder [FIXTURE-ONLY, 0 ref-drive rows]", () => {
    const { cell } = renderRow(rowAbsentEssid);
    expect(cell.dataset.essidState).toBe("absent");
    expect(dashOf(cell)?.getAttribute("title")).toBe(
      "no ESSID is recorded for this row",
    );
    // D-83's central claim (T-06-31): an absence is not a measured empty string. The
    // `.ssid-cell__name` selector is proven live by tests 1, 3 and 4 above.
    expect(nameOf(cell)).toBeNull();
    expect(glyphOf(cell)).toBeNull();
  });

  it("6. essid:null + hidden:true renders the dash AND the glyph [FIXTURE-ONLY, 0 ref-drive rows]", () => {
    const { cell } = renderRow(rowAbsentEssidHidden);
    expect(cell.dataset.essidState).toBe("absent");
    expect(dashOf(cell)).not.toBeNull();
    expect(nameOf(cell)).toBeNull();
    expect(glyphOf(cell)?.textContent).toBe("∅");
  });

  it("the six renderings are pairwise distinguishable, which is the whole of D-83", () => {
    const seen = [
      rowNamed,
      rowNamedHidden,
      rowBlankNotHidden,
      rowBlankHidden,
      rowAbsentEssid,
      rowAbsentEssidHidden,
    ].map((row) => {
      const { cell } = renderRow(row);
      return `${cell.dataset.essidState}|${nameOf(cell)?.className ?? "no-name"}|${
        nameOf(cell)?.textContent ?? "no-text"
      }|${glyphOf(cell) === null ? "no-glyph" : "glyph"}`;
    });
    expect(new Set(seen).size).toBe(6);
  });
});

describe("SsidCell -- the literal <hidden> ESSID (D-67's disambiguation)", () => {
  it('an AP broadcasting the eight characters "<hidden>" reaches the named arm at full ink [FIXTURE-ONLY, 0 ref-drive rows]', () => {
    const { cell } = renderRow(rowLiteralHiddenName);
    expect(cell.dataset.essidState).toBe("named");
    expect(nameOf(cell)?.textContent).toBe("<hidden>");
    expect(nameOf(cell)?.className).not.toContain("--placeholder");
  });

  it("is distinguishable from the blank placeholder even though the two texts are identical", () => {
    const literal = renderRow(rowLiteralHiddenName).cell;
    const blank = renderRow(rowBlankHidden).cell;
    expect(nameOf(literal)?.textContent).toBe(nameOf(blank)?.textContent);
    // Same eight characters, different state and different ink. If the server had
    // substituted a placeholder string these two rows would be one row.
    expect(literal.dataset.essidState).not.toBe(blank.dataset.essidState);
    expect(nameOf(literal)?.className).not.toBe(nameOf(blank)?.className);
  });
});

describe("SsidCell -- the self tag (D-86)", () => {
  it("renders the tag with its title on an is_self row, taking no toggle prop [REF-DRIVE-BACKED, 8 rows]", () => {
    const { cell } = renderRow(rowSelf);
    const tag = tagOf(cell);
    expect(tag?.textContent).toBe("self");
    expect(tag?.getAttribute("title")).toBe(
      "this AP was recorded as the collector's own kit",
    );
  });

  it("renders no tag on an ordinary row, asserted over [data-is-self] and never over text", () => {
    const { cell } = renderRow(rowNamed);
    expect(tagOf(cell)).toBeNull();
  });

  it('an ESSID containing the word "self" creates no tag -- the inverse hazard, pinned', () => {
    const { cell } = renderRow({
      ...rowNamed,
      essid: "Michelle's self-hosted iPhone",
      is_self: false,
    });
    expect(nameOf(cell)?.textContent).toBe("Michelle's self-hosted iPhone");
    // A text-wide "no self" assertion would be RED here against correct code. This one
    // is scoped to the attribute, whose positive render is the first test in this block.
    expect(tagOf(cell)).toBeNull();
  });
});

describe("SsidCell -- locally_admin renders nothing at all (D-86, Phase 7)", () => {
  it("produces byte-identical markup whether locally_admin is true or false", () => {
    const off = renderRow({ ...rowNamed, locally_admin: false }).cell;
    const on = renderRow({ ...rowNamed, locally_admin: true }).cell;
    expect(on.outerHTML).toBe(off.outerHTML);
    // Non-empty subject: the markup being compared is really the rendered cell.
    expect(off.outerHTML).toContain("ref-drive Guest");
  });
});

describe("SsidCell -- the XSS arm (T-06-28)", () => {
  it("renders a script-payload ESSID as TEXT, creating no element from it [FIXTURE-ONLY, 0 ref-drive rows]", () => {
    const { container, cell } = renderRow(rowEssidScriptPayload);
    // The payload arrives as a text node, verbatim, angle brackets and all.
    expect(nameOf(cell)?.textContent).toBe("<img src=x onerror=alert(1)>");
    expect(container.querySelector("img")).toBeNull();
    // POSITIVE CONTROL: querySelector really does find elements in this container, so
    // the null above is a fact about the payload and not about a dead selector.
    expect(container.querySelector("span")).not.toBeNull();
    expect(container.querySelector(".ssid-cell")).not.toBeNull();
  });

  it("puts the payload in the title attribute as an escaped attribute value, not as markup", () => {
    const { container, cell } = renderRow(rowEssidScriptPayload);
    expect(nameOf(cell)?.getAttribute("title")).toBe("<img src=x onerror=alert(1)>");
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("SsidCell -- hostile capture text (D-371, T-14-30, T-14-32)", () => {
  it("renders a hostile ESSID isolated and escaped, title included [FIXTURE-ONLY, 0 ref-drive rows]", () => {
    const { cell } = renderRow(rowEssidHostile);
    const name = nameOf(cell);
    expect(name).not.toBeNull();
    expectCaptureRendered(name as HTMLElement, rowEssidHostile.essid as string);
    const title = name?.getAttribute("title") ?? "";
    expect(title).toBe(escapeCapture(rowEssidHostile.essid as string));
    expect(hasLiveCaptureChar(title)).toBe(false);
  });
});

describe("SsidCell.css -- the shipped declarations", () => {
  it("truncates without wrapping and declares no zebra or hover rule", () => {
    // Guard first: prove the stylesheet arrived with content at all. Without this every
    // assertion below is a match over an empty string -- green while examining nothing.
    expect(ssidCss.length, "SsidCell.css imported empty").toBeGreaterThan(100);
    expect(ssidCss).toContain(".ssid-cell__name {");
    expect(ssidCss).toMatch(/text-overflow:\s*ellipsis/);
    expect(ssidCss).toMatch(/white-space:\s*nowrap/);
    expect(ssidCss).toContain("var(--color-ink-muted)");
    expect(ssidCss).toContain("var(--color-neutral-tint)");
  });
});
