import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import type { CompareStatusToken } from "../format/compare.ts";
import { GLYPH_D } from "../map/statusBadge.ts";
import { StatusGlyph } from "./StatusGlyph.tsx";

describe("StatusGlyph", () => {
  it("renders a decorative 14px svg with the shared path data", () => {
    const { container } = render(<StatusGlyph status="gone" />);
    const svg = container.querySelector("svg")!;
    expect(svg.getAttribute("aria-hidden")).toBe("true");
    expect(svg.getAttribute("focusable")).toBe("false");
    expect(svg.getAttribute("width")).toBe("14");
    expect(svg.getAttribute("height")).toBe("14");
    expect(svg.querySelector("path")!.getAttribute("d")).toBe(GLYPH_D.gone);
    expect(svg.querySelector("circle")).toBeNull();
  });

  it("persisting is an empty slot", () => {
    const { container } = render(<StatusGlyph status="persisting" />);
    const svg = container.querySelector("svg")!;
    expect(svg.getAttribute("width")).toBe("14");
    expect(svg.querySelector("path")).toBeNull();
  });

  it("plate adds the plate circle", () => {
    const { container } = render(<StatusGlyph status="new" plate />);
    expect(container.querySelector("circle.status-glyph__plate")).not.toBeNull();
    expect(container.querySelector("path")!.getAttribute("d")).toBe(GLYPH_D.new);
  });

  it("an unknown token renders nothing", () => {
    const { container } = render(<StatusGlyph status={"bogus" as CompareStatusToken} />);
    expect(container.innerHTML).toBe("");
  });

  it("carries no inline colour and no lens or security class", () => {
    for (const s of ["new", "gone", "changed", "not_re_surveyed", "first_observed"] as const) {
      const { container } = render(<StatusGlyph status={s} plate />);
      expect(container.innerHTML).not.toMatch(/style=|lens|security|--color-accent/);
    }
  });
});
