/**
 * ComparePopupBlock (19-13, D-469): status, source drive, tier, per-drive marks, reason, link.
 */

import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import type { CompareMapApFeature, CompareMapApProperties, MapApFeature } from "../api/types.ts";
import { driveRefs } from "../format/compare.ts";
import { compareExplainedRowSample, compareKeys, compareMapSample, compareSessions, hostileRlo } from "../test/fixtures.ts";
import { ComparePopupBlock, compareEntryLink } from "./ComparePopupBlock.tsx";
import blockCss from "./ComparePopupBlock.css?raw";
import markCss from "./SecurityChangeMark.css?raw";
import { SecurityChangeMark } from "./SecurityChangeMark.tsx";

afterEach(cleanup);

const aps = compareMapSample().features.filter(
  (f) => f.properties.kind === "ap",
) as CompareMapApFeature[];
const byStatus = (s: string) => aps.find((f) => f.properties.status === s)!.properties;
const drives = driveRefs(compareSessions);
const keys = [...compareKeys];

function show(p: CompareMapApProperties, ds = drives) {
  return render(
    <MemoryRouter>
      <ComparePopupBlock props={p} drives={ds} radiusM={150} />
    </MemoryRouter>,
  ).container;
}

describe("ComparePopupBlock", () => {
  it("gone: status word, meaning, source drive, tier, per-drive row, reason", () => {
    const p = byStatus("gone");
    const c = show(p);
    expect(c.querySelector(".map-popup__compare-word")!.textContent).toBe("Gone");
    expect(c.querySelector(".map-popup__compare-meaning")!.textContent).toContain(
      "In the baseline, not seen later",
    );
    expect(c.querySelector('svg[data-status="gone"]')).not.toBeNull();
    const src = c.querySelector(".map-popup__compare-source")!;
    expect(src.textContent!.startsWith("Position from: ")).toBe(true);
    expect(src.textContent).toContain(compareSessions[0]!.label ?? compareKeys[0]);
    expect(src.querySelector("[data-est-method]")!.textContent).toBe("measured");
    const items = Array.from(c.querySelectorAll(".map-popup__compare-drive"));
    expect(items.length).toBe(3);
    expect(items[0]!.textContent).toContain("B");
    expect(items[0]!.querySelector(".visually-hidden")!.textContent).toMatch(/^seen in /);
    expect(items[1]!.querySelector(".visually-hidden")!.textContent).toMatch(/^not seen in /);
    expect(items[0]!.querySelector('[aria-hidden="true"]')!.textContent).toBe("✓");
    expect(items[1]!.querySelector('[aria-hidden="true"]')!.textContent).toBe("·");
    expect(c.querySelector(".map-popup__compare-reason")!.textContent).toContain("150");
  });

  // XCK-03 supersedes D-571: a native position with an unknown basis shows an explicit unknown
  // in the radius slot, never an empty one.
  it("native observation (D-570; XCK-03 supersedes D-571): Position from: <drive>, glyph, word, unknown radius", () => {
    const p = { ...byStatus("gone"), est_method: "native_peak", err_m: null, err_basis: { state: "unknown" as const, value: null, reason: "not_cross_checked" } };
    const src = show(p).querySelector(".map-popup__compare-source")!;
    const tier = src.querySelector<HTMLElement>("[data-est-method]")!;
    expect(tier.dataset.estMethod).toBe("native_peak");
    expect(tier.textContent).toBe(`${String.fromCodePoint(0x25c6)} native —`);
    expect(tier.querySelector('[role="img"]')).not.toBeNull();
    expect(tier.querySelector('.tier-line__glyph[aria-hidden="true"]')).not.toBeNull();
    expect(src.textContent).not.toContain("±");
  });

  it("persisting and changed show no reason sentence", () => {
    for (const s of ["persisting", "changed"]) {
      const c = show(byStatus(s));
      expect(c.querySelector(".map-popup__compare-reason")).toBeNull();
      cleanup();
    }
    const c = show(byStatus("changed"));
    expect(c.querySelector(".map-popup__compare-word")!.textContent).toBe("Changed");
  });

  it("changed shows the served security change line after the status; others do not", () => {
    const p = { ...byStatus("changed"), security_from: "wpa2", security_to: "open", security_direction: "downgrade" as const };
    const c = show(p);
    const line = c.querySelector(".map-popup__compare-change")!;
    expect(line.previousElementSibling!.className).toBe("map-popup__compare-status");
    expect(line.querySelector(".visually-hidden")!.textContent).toBe("Security changed: WPA2 to Open, downgrade");
    cleanup();
    for (const s of ["gone", "persisting", "new"]) {
      expect(show(byStatus(s)).querySelector(".map-popup__compare-change"), s).toBeNull();
      cleanup();
    }
  });

  it("a changed feature with a null direction shows chips and no direction word", () => {
    const c = show({ ...byStatus("changed"), security_from: "wpa2", security_to: "open", security_direction: null });
    const line = c.querySelector(".map-popup__compare-change")!;
    expect(line.querySelectorAll(".security-chip").length).toBe(2);
    expect(line.querySelector(".security-change__direction")).toBeNull();
  });

  it("new, not re-surveyed and first observed show a reason", () => {
    for (const s of ["new", "not_re_surveyed", "first_observed"]) {
      const c = show(byStatus(s));
      expect(c.querySelector(".map-popup__compare-reason"), s).not.toBeNull();
      cleanup();
    }
  });

  it("an interpolated feature shows the radius, a measured one does not", () => {
    const interp = aps.find((f) => f.properties.err_m === 16)!.properties;
    expect(show(interp).querySelector("[data-est-method]")!.textContent).toBe("interpolated ±16m");
    cleanup();
    expect(show(byStatus("gone")).textContent).not.toContain("±");
  });

  it("a hostile drive label renders through CaptureText", () => {
    const hostile = driveRefs(
      compareSessions.map((s, i) => (i === 0 ? { ...s, label: hostileRlo } : s)),
    );
    const c = show(byStatus("gone"), hostile);
    expect(c.textContent).not.toContain(String.fromCodePoint(0x202e));
    expect(c.querySelector(".capture-text__esc")).not.toBeNull();
  });

  it("shows the not-comparable sentence in its own line, absent when none (D-625)", () => {
    const p = byStatus("gone");
    const c = show({
      ...p,
      not_comparable: [
        { field: "mobile", reason: "airodump", session_key: compareKeys[0] },
        { field: "pmf", reason: "no_beacon", session_key: compareKeys[1] },
      ],
    });
    expect(c.querySelector(".map-popup__compare-notcomparable")!.textContent).toBe(
      "Not comparable: Mobile flag not captured by airodump on ref-drive run (Thu); PMF unknown on ref-drive return (no beacon parsed).",
    );
    cleanup();
    expect(show({ ...p, not_comparable: [] }).querySelector(".map-popup__compare-notcomparable")).toBeNull();
  });

  it("an explained row shows the security clause and no change mark (D-656)", () => {
    const p = byStatus("gone");
    const c = show({ ...p, not_comparable: compareExplainedRowSample().not_comparable });
    expect(c.querySelector(".map-popup__compare-notcomparable")!.textContent).toBe(
      "Not comparable: Mobile flag not captured by airodump on ref-drive run (Thu); Security, because Kismet recorded SAE only on ref-drive return, while airodump recorded both WPA3 and WPA2.",
    );
    expect(c.querySelector(".security-change")).toBeNull();
  });

  it("a hostile drive label in the not-comparable line is escaped once", () => {
    const hostile = driveRefs(compareSessions.map((s, i) => (i === 0 ? { ...s, label: hostileRlo } : s)));
    const c = show(
      { ...byStatus("gone"), not_comparable: [{ field: "mobile", reason: "airodump", session_key: compareKeys[0] }] },
      hostile,
    );
    const line = c.querySelector(".map-popup__compare-notcomparable")!;
    expect(line.textContent).not.toContain(String.fromCodePoint(0x202e));
    expect(line.querySelectorAll(".capture-text__esc").length).toBe(1);
  });

  it("a drive with no label shows its key", () => {
    const unlabelled = driveRefs(compareSessions.map((s) => ({ ...s, label: null })));
    const c = show(byStatus("gone"), unlabelled);
    expect(c.querySelector(".map-popup__compare-source code")!.textContent).toBe(compareKeys[0]);
  });
});

function parseHref(href: string): { pathname: string; searchParams: URLSearchParams } {
  const [pathname = "", query = ""] = href.split("?");
  return { pathname, searchParams: new URLSearchParams(query) };
}

describe("compareEntryLink", () => {
  const render1 = (stacked: boolean, carry: { randomized: "exclude" | "include" | "only"; hideSelf: boolean; radiusM?: string | null } = { randomized: "exclude", hideSelf: false }) => {
    const f = aps[0]! as unknown as MapApFeature;
    return render(
      <MemoryRouter>{compareEntryLink(keys, carry)(f, 0, stacked, stacked ? 2 : 1)}</MemoryRouter>,
    ).container;
  };

  it("links to the comparison table with the bssid", () => {
    const a = render1(false).querySelector("a")!;
    expect(a.textContent).toBe("Show in comparison table");
    const url = parseHref(a.getAttribute("href")!);
    expect(url.pathname).toBe("/compare");
    expect(url.searchParams.getAll("k")).toEqual(keys);
    expect(url.searchParams.get("bssid")).toBe(aps[0]!.properties.bssid);
    expect(url.searchParams.has("randomized")).toBe(false);
    expect(url.searchParams.has("hide_self")).toBe(false);
  });

  it("carries radius_m when given, and none when null or omitted (D-508)", () => {
    const withRadius = parseHref(
      render1(false, { randomized: "exclude", hideSelf: false, radiusM: "200" })
        .querySelector("a")!
        .getAttribute("href")!,
    );
    expect(withRadius.searchParams.get("radius_m")).toBe("200");
    for (const radiusM of [null, undefined]) {
      const url = parseHref(
        render1(false, { randomized: "exclude", hideSelf: false, radiusM })
          .querySelector("a")!
          .getAttribute("href")!,
      );
      expect(url.searchParams.has("radius_m")).toBe(false);
    }
  });

  it("carries randomized and hide_self; stacked adds the hidden suffix", () => {
    const c = render1(true, { randomized: "include", hideSelf: true });
    const a = c.querySelector("a")!;
    const sp = parseHref(a.getAttribute("href")!).searchParams;
    expect(sp.get("randomized")).toBe("include");
    expect(sp.get("hide_self")).toBe("true");
    expect(a.querySelector(".visually-hidden")!.textContent).toContain("1 of 2");
  });
});

describe("ComparePopupBlock.css", () => {
  it("uses no hue or lens tokens", () => {
    expect(blockCss).not.toMatch(/lens-c|brand-fix|color-accent|#[0-9a-fA-F]{3,8}\b/);
    expect(blockCss).not.toContain("z-index");
  });

  it("wraps the Security changed line inside the popup column (D-693)", () => {
    const m = blockCss.match(/\.map-popup \.map-popup__compare-change \.security-change\s*\{([^}]*)\}/);
    expect(m).not.toBeNull();
    expect(m![1]).toMatch(/white-space:\s*normal/);
    expect(m![1]).toMatch(/flex-wrap:\s*wrap/);
  });

  it("mutes the not-comparable clause (D-693)", () => {
    const m = blockCss.match(/\.map-popup__compare-notcomparable\s*\{([^}]*)\}/);
    expect(m).not.toBeNull();
    expect(m![1]).toMatch(/color:\s*var\(--color-ink-muted\)/);
  });
});

/*
 * H-S8-01 (D-768). jsdom does no layout, so no row can measure 224 px; the geometry acceptance
 * is the rendered measurement on the built bundle (29-24 SUMMARY). These rows pin the resolved
 * cascade of the injected sheets: the run wraps between its flex items inside the popup only,
 * and the direction (glyph plus word) is kept whole.
 */
describe("ComparePopupBlock security-change wrap (H-S8-01, resolved cascade)", () => {
  const sheets: HTMLStyleElement[] = [];
  const inject = (css: string) => {
    const el = document.createElement("style");
    el.textContent = css;
    document.head.appendChild(el);
    sheets.push(el);
  };
  afterEach(() => {
    for (const el of sheets.splice(0)) el.remove();
  });

  const changed = {
    ...byStatus("changed"),
    security_from: "wpa2",
    security_to: "open",
    security_direction: "downgrade" as const,
  };

  it("inside .map-popup the run wraps and the direction stays on one line", () => {
    inject(markCss);
    inject(blockCss);
    const host = document.createElement("div");
    host.className = "map-popup";
    document.body.appendChild(host);
    const r = render(
      <MemoryRouter>
        <ComparePopupBlock props={changed} drives={drives} radiusM={150} />
      </MemoryRouter>,
      { container: host },
    );
    const run = r.container.querySelector(".map-popup__compare-change .security-change__run")!;
    const dir = r.container.querySelector(".map-popup__compare-change .security-change__direction")!;
    expect(getComputedStyle(run).flexWrap).toBe("wrap");
    expect(getComputedStyle(dir).whiteSpace).toBe("nowrap");
    host.remove();
  });

  it("outside the popup the mark keeps its one-line run (planted control)", () => {
    inject(markCss);
    inject(blockCss);
    const r = render(
      <SecurityChangeMark from="wpa2" to="open" direction="downgrade" prefix="Security changed: " />,
    );
    const run = r.container.querySelector(".security-change__run")!;
    expect(getComputedStyle(run).flexWrap).not.toBe("wrap");
    expect(getComputedStyle(r.container.querySelector(".security-change")!).whiteSpace).toBe("nowrap");
  });

  it("the glyph and its word share the one direction element", () => {
    const c = show(changed);
    const dir = c.querySelector(".map-popup__compare-change .security-change__direction")!;
    expect(dir.querySelector(".security-change__glyph")).not.toBeNull();
    expect(dir.textContent).toMatch(/\S\s+\S/);
    expect(c.querySelectorAll(".security-change__direction")).toHaveLength(1);
  });
});
