import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { ReportDeltas } from "./ReportDeltas.tsx";
import css from "./ReportDeltas.css?raw";
import type { ReportDelta, ReportSectionOut } from "../api/types.ts";

const d = (over: Partial<ReportDelta>): ReportDelta => ({
  key: "matching",
  a: 280,
  a_of: 3706,
  b: 277,
  b_of: 3700,
  change: -3,
  reason: null,
  ...over,
});

const sec = (
  deltas: ReportDelta[] | null,
  delta_note: ReportSectionOut["delta_note"] = null,
): Pick<ReportSectionOut, "deltas" | "delta_note"> => ({ deltas, delta_note });

const row = (c: HTMLElement, key: string) => {
  const r = c.querySelector(`tr[data-row="${key}"]`);
  if (r === null) throw new Error(`no row ${key}`);
  return r;
};

describe("ReportDeltas", () => {
  it("renders a signed count row with a spoken expansion", () => {
    const { container } = render(<ReportDeltas section={sec([d({})])} />);
    expect(
      Array.from(container.querySelectorAll("thead th")).map((t) => t.textContent),
    ).toEqual(["Figure", "Scope A", "Scope B", "Change (B − A)"]);
    const cells = Array.from(row(container, "matching").children).map((c) => c.textContent);
    expect(cells[0]).toBe("Matching networks");
    expect(cells[1]).toBe("280 of 3,706");
    expect(cells[2]).toBe("277 of 3,700");
    expect(cells[3]).toContain("−3");
    expect(cells[3]).toContain("minus 3");
    expect(row(container, "matching").querySelector(".visually-hidden")?.textContent).toBe(
      "minus 3",
    );
  });

  it("an empty scope reads No networks in scope, never 0 of 0", () => {
    const { container } = render(
      <ReportDeltas
        section={sec([d({ b: 0, b_of: 0, change: null, reason: "empty_scope" })])}
      />,
    );
    const r = row(container, "matching");
    expect(r.textContent).toContain("280 of 3,706");
    expect(r.textContent).toContain("No networks in scope");
    expect(r.textContent).toContain("not computed");
    expect(container.textContent).not.toContain("0 of 0");
    expect(r.lastElementChild?.getAttribute("title")).toBe(
      "A change is not computed when either scope holds no networks.",
    );
  });

  it("an unknown figure is a dash with the unknown title", () => {
    const { container } = render(
      <ReportDeltas
        section={sec([
          d({ key: "gps_gaps", a: 7, a_of: null, b: null, b_of: null, change: null, reason: "unknown" }),
        ])}
      />,
    );
    const r = row(container, "gps_gaps");
    expect(r.children[2].textContent).toBe("—");
    expect(r.lastElementChild?.textContent).toContain("—");
    expect(r.lastElementChild?.getAttribute("title")).toBe(
      "A change is not computed when either figure is unknown.",
    );
  });

  it("a zero-AP B integrity row with no reason renders its served figures", () => {
    const { container } = render(
      <ReportDeltas
        section={sec([
          d({ key: "integrity_verified", a: 6, a_of: 6, b: 0, b_of: 6, change: -6, reason: null }),
        ])}
      />,
    );
    const r = row(container, "integrity_verified");
    expect(r.children[2].textContent).toBe("0 of 6");
    expect(r.lastElementChild?.textContent).toContain("−6");
  });

  it("a measurement reads not a count with its title", () => {
    const { container } = render(
      <ReportDeltas
        section={sec([
          d({ key: "duration_s", a: 3600, a_of: null, b: 4000, b_of: null, change: null, reason: "not_a_count" }),
        ])}
      />,
    );
    const last = row(container, "duration_s").lastElementChild as HTMLElement;
    expect(last.textContent).toContain("not a count");
    expect(last.getAttribute("title")).toBe(
      "Changes are computed for counts only. Percentages and measurements are shown side by side.",
    );
  });

  it("multi-session deltas null shows the sentence and no table", () => {
    const { container } = render(<ReportDeltas section={sec(null, "multi_session")} />);
    expect(container.textContent).toBe(
      "Changes are shown only when each scope holds exactly one session. Each session's figures are listed below.",
    );
    expect(container.querySelector("table")).toBeNull();
  });

  it("nothing renders when both are null", () => {
    const { container } = render(<ReportDeltas section={sec(null)} />);
    expect(container.innerHTML).toBe("");
  });

  it("renders the served change even when it disagrees with b - a (planted)", () => {
    const { container } = render(
      <ReportDeltas section={sec([d({ a: 10, a_of: null, b: 20, b_of: null, change: 5 })])} />,
    );
    const last = row(container, "matching").lastElementChild as HTMLElement;
    expect(last.textContent).toContain("+5");
    expect(last.textContent).not.toContain("+10");
  });

  it("the table sits in a focusable named region", () => {
    render(<ReportDeltas section={sec([d({})])} />);
    const region = screen.getByRole("region");
    expect(region.getAttribute("tabindex")).toBe("0");
    expect(region.getAttribute("aria-label")).toBeTruthy();
  });

  it("no verdict colour in the stylesheet or the cells", () => {
    const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(stripped.length).toBeGreaterThan(200);
    expect(stripped).not.toMatch(/color-danger|color-success|color-warning/);
    const { container } = render(<ReportDeltas section={sec([d({}), d({ key: "x", change: 4 })])} />);
    expect(container.innerHTML).not.toMatch(/danger|success|warning/);
  });
});
