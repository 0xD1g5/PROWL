import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import detailCss from "./NetworkDetail.css?raw";
import detailTsx from "./NetworkDetail.tsx?raw";
import tierCss from "./TierLine.css?raw";
import tierTsx from "./TierLine.tsx?raw";
import { TierLine } from "./TierLine.tsx";
import type { NativeBasis } from "../format/networkDetail.ts";

const strip = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

function renderTier(est: string | null, err: number | null) {
  const { container } = render(<TierLine estMethod={est} errM={err} collectorKind="airodump" errBasis={null} />);
  return container;
}

describe("TierLine alone", () => {
  it("errBasis is a required prop (Pitfall 6, T-26-34): omitting it is a type error", () => {
    // @ts-expect-error errBasis is required
    const bad = <TierLine estMethod={null} errM={null} collectorKind="airodump" />;
    expect(bad).toBeTruthy();
  });
  it("interpolated: warning, ceiled mono radius, raw radius in the title", () => {
    const c = renderTier("strongest_interp", 466.5);
    expect(c.textContent).toBe("interpolated ±467m");
    const outer = c.querySelector<HTMLElement>("[data-est-method]");
    expect(outer?.classList.contains("network-detail__tier--warning")).toBe(true);
    expect(outer?.dataset.estMethod).toBe("strongest_interp");
    // UPDATED BECAUSE THE CONTRACT MOVED (D-308, A-11-8): the title prints the ceiled radius.
    expect(outer?.getAttribute("title")).toContain("Error radius 467 m.");
    expect(outer?.querySelector(".network-detail__mono")?.textContent).toBe("±467m");
  });
  it("ceils 812.3 to 813", () => {
    const c = renderTier("strongest_interp", 812.3);
    expect(c.querySelector(".network-detail__mono")?.textContent).toBe("±813m");
  });
  it("measured: plain word, no warning", () => {
    const c = renderTier("strongest_sighting", null);
    expect(c.textContent).toBe("measured");
    expect(c.querySelector(".network-detail__tier--warning")).toBeNull();
  });
  it("interpolated without radius: unknown marker, no mono span", () => {
    const c = renderTier("strongest_interp", null);
    expect(c.textContent?.startsWith("interpolated")).toBe(true);
    expect(c.querySelectorAll('[role="img"]')).toHaveLength(1);
    expect(c.querySelector(".network-detail__mono")).toBeNull();
  });
  it("unknown method prints verbatim", () => {
    const c = renderTier("future_method", null);
    expect(c.textContent).toBe("future_method");
    expect(c.querySelector<HTMLElement>("[data-est-method]")?.dataset.estMethod).toBe("future_method");
  });
});

describe("TierLine compact (A-10.1-4)", () => {
  it("not located: one span, the reason carried by the title, no reason span", () => {
    const { container } = render(<TierLine estMethod={null} errM={null} collectorKind="airodump" compact errBasis={null} />);
    expect(container.querySelectorAll("span")).toHaveLength(1);
    expect(container.querySelector(".network-detail__reason")).toBeNull();
    const outer = container.querySelector<HTMLElement>("[data-est-method]");
    expect(outer?.getAttribute("title")).toContain(
      "No sighting in this session could be placed from the GPS track.",
    );
    expect(container.textContent).toBe("not located");
  });
  it("not located, non-compact: still renders the reason span", () => {
    const c = renderTier(null, null);
    expect(c.querySelector(".network-detail__reason")?.textContent).toContain("No sighting");
  });
  it("measured and interpolated render identically compact or not", () => {
    for (const [est, err] of [["strongest_sighting", null], ["strongest_interp", 466.5]] as const) {
      const plain = render(<TierLine estMethod={est} errM={err} collectorKind="airodump" errBasis={null} />).container.innerHTML;
      const compact = render(<TierLine estMethod={est} errM={err} collectorKind="airodump" compact errBasis={null} />).container.innerHTML;
      expect(compact).toBe(plain);
    }
  });
});

describe("TierLine native (D-570; XCK-03 supersedes D-571)", () => {
  const BLACK_DIAMOND = String.fromCodePoint(0x25c6);
  /** The text a screen reader hears: textContent with every aria-hidden subtree removed. */
  const spoken = (el: Element): string => {
    const clone = el.cloneNode(true) as Element;
    clone.querySelectorAll('[aria-hidden="true"]').forEach((n) => n.remove());
    return (clone.textContent ?? "").trim();
  };
  const basis = (key: "tested" | "session_p95" | "floor_untested" | "floor_no_route"): NativeBasis => ({
    err_basis: { state: "value", value: key, reason: null },
    crosscheck_reason: null,
    radius_source_m: 0.08,
  });
  const UNKNOWN: NativeBasis = {
    err_basis: { state: "unknown", value: null, reason: "not_cross_checked" },
    crosscheck_reason: null,
    radius_source_m: null,
  };
  const UNKNOWN_TITLE = "radius not computed yet; restart PROWL to run the track cross-check";

  it("tested: aria-hidden U+25C6 span, the word, a mono radius, in ink, data-err-basis", () => {
    const { container } = render(
      <TierLine estMethod="native_peak" errM={1} collectorKind="kismet" errBasis={basis("tested")} />,
    );
    const outer = container.querySelector<HTMLElement>("[data-est-method]");
    expect(outer?.dataset.estMethod).toBe("native_peak");
    expect(outer?.dataset.errBasis).toBe("tested");
    const glyph = outer?.querySelector<HTMLElement>(".tier-line__glyph");
    expect(glyph?.getAttribute("aria-hidden")).toBe("true");
    expect(glyph?.textContent).toBe(BLACK_DIAMOND);
    expect(outer?.firstElementChild).toBe(glyph);
    expect(container.textContent).toBe(`${BLACK_DIAMOND} native ±1m`);
    expect(spoken(container)).toBe("native ±1m");
    expect(outer?.classList.contains("network-detail__tier--warning")).toBe(false);
    expect(container.querySelector(".network-detail__mono")?.textContent).toBe("±1m");
    expect(container.querySelector(".tier-line__untested")).toBeNull();
    expect(container.querySelector(".network-detail__reason")).toBeNull();
    expect(outer?.getAttribute("title")).toContain("Track cross-check:");
  });

  it.each(["session_p95", "floor_untested", "floor_no_route"] as const)(
    "%s: non-compact shows the muted (untested) tag; compact keeps it in the title only",
    (key) => {
      const plain = render(
        <TierLine estMethod="native_peak" errM={1} collectorKind="kismet" errBasis={basis(key)} />,
      ).container;
      expect(plain.textContent).toBe(`${BLACK_DIAMOND} native ±1m (untested)`);
      expect(plain.querySelector(".tier-line__untested")?.textContent).toBe(" (untested)");
      expect(plain.querySelector<HTMLElement>("[data-est-method]")?.dataset.errBasis).toBe(key);
      const compact = render(
        <TierLine estMethod="native_peak" errM={1} collectorKind="kismet" compact errBasis={basis(key)} />,
      ).container;
      expect(compact.textContent).toBe(`${BLACK_DIAMOND} native ±1m`);
      expect(compact.querySelector(".tier-line__untested")).toBeNull();
      expect(compact.querySelector("[data-est-method]")?.getAttribute("title")).toContain("(untested)");
    },
  );

  it("unknown basis (or null basis, or null err_m): UnknownValue in the radius slot, compact and not", () => {
    for (const [errM, b] of [
      [1, UNKNOWN],
      [1, null],
      [null, basis("tested")],
    ] as const) {
      for (const compact of [false, true]) {
        const { container } = render(
          <TierLine estMethod="native_peak" errM={errM} collectorKind="kismet" compact={compact} errBasis={b} />,
        );
        const outer = container.querySelector<HTMLElement>("[data-est-method]");
        expect(container.textContent).not.toContain("±");
        expect(outer?.querySelector('[role="img"]')).not.toBeNull();
        expect(outer?.querySelector('[role="img"]')?.getAttribute("title")).toBe(UNKNOWN_TITLE);
        expect(container.querySelector(".tier-line__untested")).toBeNull();
      }
    }
    const { container } = render(
      <TierLine estMethod="native_peak" errM={1} collectorKind="kismet" errBasis={UNKNOWN} />,
    );
    expect(container.querySelector<HTMLElement>("[data-est-method]")?.dataset.errBasis).toBe("unknown");
  });

  it("only a native tier carries data-err-basis", () => {
    const { container } = render(
      <TierLine estMethod="strongest_interp" errM={5} collectorKind="airodump" errBasis={null} />,
    );
    expect(container.querySelector("[data-err-basis]")).toBeNull();
  });

  it("no other tier renders a glyph span", () => {
    for (const [est, err] of [
      ["strongest_sighting", null],
      ["strongest_interp", 466.5],
      [null, null],
      ["future_method", null],
    ] as const) {
      const { container } = render(
        <TierLine estMethod={est} errM={err} collectorKind="kismet" errBasis={null} />,
      );
      expect(container.querySelector(".tier-line__glyph")).toBeNull();
    }
  });
});

describe("TierLine not located, by collector (D-573)", () => {
  const KISMET_REASON =
    "Kismet recorded no strongest-signal fix for this device, so it has no position. Its individual packets are not used to place it.";

  it("compact Kismet row folds the Kismet reason into the title", () => {
    const { container } = render(
      <TierLine estMethod={null} errM={null} collectorKind="kismet" compact errBasis={null} />,
    );
    const outer = container.querySelector<HTMLElement>("[data-est-method]");
    expect(outer?.getAttribute("title")).toBe(`est_method: null. ${KISMET_REASON}`);
    expect(outer?.getAttribute("title")).not.toContain("GPS track");
    expect(container.querySelector(".network-detail__reason")).toBeNull();
    expect(container.textContent).toBe("not located");
  });

  it("non-compact Kismet row renders the Kismet reason span", () => {
    const { container } = render(
      <TierLine estMethod={null} errM={null} collectorKind="kismet" errBasis={null} />,
    );
    expect(container.querySelector(".network-detail__reason")?.textContent).toBe(KISMET_REASON);
  });

  it("an airodump row keeps the GPS-track reason", () => {
    const { container } = render(
      <TierLine estMethod={null} errM={null} collectorKind="airodump" errBasis={null} />,
    );
    expect(container.querySelector(".network-detail__reason")?.textContent).toBe(
      "No sighting in this session could be placed from the GPS track.",
    );
  });
});

describe("TierLine owns its paint", () => {
  it("stylesheet ownership", () => {
    expect(strip(tierTsx)).toContain('import "./TierLine.css";');
    const css = strip(tierCss);
    expect(css).toMatch(/\.network-detail__mono\s*\{[^}]*font-family:\s*var\(--font-mono\)/);
    expect(css).toMatch(/\.network-detail__tier--warning\s*\{[^}]*color:\s*var\(--color-warning\)/);
    // The native glyph inherits the word's font and is painted ink, never warning (D-570).
    expect(css).toMatch(/\.tier-line__glyph\s*\{[^}]*font:\s*inherit/);
    expect(css).toMatch(/\.tier-line__glyph\s*\{[^}]*color:\s*var\(--color-ink\)/);
    expect(css).toMatch(/\.tier-line__untested\s*\{[^}]*color:\s*var\(--color-ink-muted\)/);
    const detail = strip(detailCss);
    expect(detail).not.toContain(".network-detail__mono");
    expect(detail).not.toContain(".network-detail__tier--warning");
    expect(strip(detailTsx)).not.toContain("function Tier(");
    expect(strip(detailTsx)).toContain("<TierLine ");
  });
});
