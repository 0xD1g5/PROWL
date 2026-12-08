import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import refusalCss from "./ReportRefusal.css?raw";
import { ReportRefusal } from "./ReportRefusal.tsx";
import { AMBIGUOUS_SENTENCE } from "../format/report.ts";
import type { ReportSectionRefusal } from "../api/types.ts";

const refusal = (over: Partial<ReportSectionRefusal> = {}): ReportSectionRefusal => ({
  error: "saved query 7 no longer exists",
  operand: "7",
  kind: "missing",
  ...over,
});

const view = (r: ReportSectionRefusal, editHref?: string) =>
  render(
    <MemoryRouter>
      <ReportRefusal refusal={r} editHref={editHref} />
    </MemoryRouter>,
  );

describe("ReportRefusal", () => {
  it("renders the title with an aria-hidden glyph and the server reason verbatim", () => {
    const { container } = view(refusal());
    const block = screen.getByTestId("section-refused");
    expect(block.textContent).toContain("✕ Section not computed");
    expect(block.textContent).toContain("saved query 7 no longer exists");
    expect(container.querySelector('[aria-hidden="true"]')?.textContent).toBe("✕");
    expect(block.textContent).not.toContain(AMBIGUOUS_SENTENCE);
  });

  it("an ambiguous kind adds the fixed sentence", () => {
    view(refusal({ kind: "ambiguous" }));
    expect(screen.getByTestId("section-refused").textContent).toContain(AMBIGUOUS_SENTENCE);
  });

  it("editHref renders an Edit report link; absent renders none", () => {
    const { unmount } = view(refusal(), "/reports/3/edit");
    expect(screen.getByRole("link", { name: "Edit report" }).getAttribute("href")).toBe(
      "/reports/3/edit",
    );
    unmount();
    view(refusal());
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("is not an alert or a live region", () => {
    const { container } = view(refusal({ kind: "ambiguous" }), "/x");
    expect(container.querySelector('[role="alert"],[aria-live]')).toBeNull();
  });

  it("renders hostile text as text", () => {
    const { container } = view(refusal({ error: "<img src=x onerror=alert(1)>" }));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByTestId("section-refused").textContent).toContain("<img src=x");
  });
});

describe("ReportRefusal edit link colour (G1-10)", () => {
  it("reads --color-text-accent, not the accent fill token", () => {
    const block = /\.report-refusal__edit\s*\{[^}]*\}/.exec(refusalCss)?.[0] ?? "";
    expect(block).toContain("color: var(--color-text-accent)");
    expect(block).not.toMatch(/color: var\(--color-accent\)/);
  });
});
