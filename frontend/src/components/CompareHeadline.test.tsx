import { describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { count } from "../format/count.ts";
import { randomizedLine, type RandomizedMode } from "../format/compare.ts";
import { compareHeadlineSample } from "../test/fixtures.ts";
import { CompareHeadline, RandomizedControl } from "./CompareHeadline.tsx";
import headlineCss from "./CompareHeadline.css?raw";

const noop = () => undefined;

describe("CompareHeadline", () => {
  it("strip one states its denominator once, then four buttons in order", () => {
    const h = compareHeadlineSample();
    render(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    const strip = screen.getByTestId("compare-strip-baseline");
    expect(strip.textContent).toContain(`Of ${count(h.persisting.of)} ${h.persisting.of_label}:`);
    const buttons = Array.from(strip.querySelectorAll("button")).map((b) => b.getAttribute("data-status"));
    expect(buttons).toEqual(["persisting", "changed", "gone", "not_re_surveyed"]);
    const text = Array.from(strip.querySelectorAll("button")).map((b) => b.textContent);
    expect(text[0]).toContain(count(h.persisting.count));
    expect(text[3]).toContain("not re-surveyed");
    expect(text[3]).toContain(count(h.not_re_surveyed.count));
  });

  it("strip two has its own denominator with new and first observed", () => {
    const h = compareHeadlineSample();
    render(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    const strip = screen.getByTestId("compare-strip-new");
    expect(strip.textContent).toContain(`Of ${count(h.new.of)} ${h.new.of_label}:`);
    const buttons = Array.from(strip.querySelectorAll("button")).map((b) => b.getAttribute("data-status"));
    expect(buttons).toEqual(["new", "first_observed"]);
  });

  it("states the explained count between strip two and the randomized line (D-656)", () => {
    for (const [n, text] of [
      [21, "21 security differences explained by the collector, not compared."],
      [1, "1 security difference explained by the collector, not compared."],
    ] as const) {
      const { unmount } = render(
        <CompareHeadline headline={compareHeadlineSample(n)} status={null} randomized="exclude" onStatus={noop} />,
      );
      const line = screen.getByTestId("compare-explained-line");
      expect(line.textContent).toBe(text);
      const strip = screen.getByTestId("compare-strip-new");
      const rand = screen.getByTestId("compare-randomized-line");
      expect(strip.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(line.compareDocumentPosition(rand) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      unmount();
    }
  });

  it("renders no explained element at zero and leaves the changed tile alone", () => {
    const withN = compareHeadlineSample(21);
    const zero = compareHeadlineSample(0);
    render(<CompareHeadline headline={zero} status={null} randomized="exclude" onStatus={noop} />);
    expect(screen.queryByTestId("compare-explained-line")).toBeNull();
    const nameZero = screen.getByRole("button", { name: /changed/ }).getAttribute("aria-label");
    cleanup();
    render(<CompareHeadline headline={withN} status={null} randomized="exclude" onStatus={noop} />);
    expect(screen.getByRole("button", { name: /changed/ }).getAttribute("aria-label")).toBe(nameZero);
  });

  it("the randomized line follows the mode and the served figures", () => {
    const h = compareHeadlineSample();
    for (const mode of ["exclude", "include", "only"] as RandomizedMode[]) {
      const { unmount } = render(
        <CompareHeadline headline={h} status={null} randomized={mode} onStatus={noop} />,
      );
      expect(screen.getByTestId("compare-randomized-line").textContent).toBe(
        randomizedLine(h.randomized.count, h.randomized.of, h.randomized.of_label, mode),
      );
      unmount();
    }
  });

  it("renders served figures verbatim and computes none", () => {
    const h = compareHeadlineSample();
    h.gone.count = 7;
    h.persisting.of = 12345;
    render(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    const gone = screen.getByRole("button", { name: /gone/ });
    expect(gone.textContent).toContain("7");
    expect(screen.getByTestId("compare-strip-baseline").textContent).toContain("Of 12,345");
    // No sum of the counts is rendered anywhere.
    const sum = h.persisting.count + h.changed.count + h.gone.count + h.not_re_surveyed.count;
    expect(document.body.textContent).not.toContain(count(sum));
  });

  it("the changed button states the served downgrade clause", () => {
    const h = compareHeadlineSample();
    h.changed = { ...h.changed, count: 141, downgrades: 12 };
    render(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    const btn = screen.getByRole("button", {
      name: "Show only changed networks, 141, of which 12 are downgrades",
    });
    expect(btn.textContent).toContain("changed 141 (12 downgrades)");
    const gone = screen.getByRole("button", { name: /^Show only gone/ });
    expect(gone.textContent).not.toContain("downgrade");
  });

  it("downgrade plurals: one and zero", () => {
    const h = compareHeadlineSample();
    h.changed = { ...h.changed, downgrades: 1 };
    const { unmount } = render(
      <CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />,
    );
    const one = screen.getByRole("button", { name: /^Show only changed/ });
    expect(one.textContent).toContain("(1 downgrade)");
    expect(one.getAttribute("aria-label")).toContain("of which 1 is a downgrade");
    unmount();
    h.changed = { ...h.changed, downgrades: 0 };
    render(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    expect(screen.getByRole("button", { name: /^Show only changed/ }).textContent).toContain(
      "(0 downgrades)",
    );
  });

  it("the pressed changed button keeps the clause in its name", () => {
    const h = compareHeadlineSample();
    h.changed = { ...h.changed, count: 141, downgrades: 12 };
    render(<CompareHeadline headline={h} status="changed" randomized="exclude" onStatus={noop} />);
    expect(
      screen.getByRole("button", {
        name: "Showing only changed networks, 141, of which 12 are downgrades. Activate to show all",
      }),
    ).toBeTruthy();
  });

  it("clicking a count sets the status; the pressed one clears it", () => {
    const onStatus = vi.fn();
    const h = compareHeadlineSample();
    const { rerender } = render(
      <CompareHeadline headline={h} status={null} randomized="exclude" onStatus={onStatus} />,
    );
    fireEvent.click(screen.getByRole("button", { name: `Show only gone networks, ${count(h.gone.count)}` }));
    expect(onStatus).toHaveBeenLastCalledWith("gone");
    rerender(<CompareHeadline headline={h} status="gone" randomized="exclude" onStatus={onStatus} />);
    const pressed = screen.getByRole("button", {
      name: `Showing only gone networks, ${count(h.gone.count)}. Activate to show all`,
    });
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(pressed);
    expect(onStatus).toHaveBeenLastCalledWith(null);
  });

  it("Show all statuses appears only while a status is set", () => {
    const onStatus = vi.fn();
    const h = compareHeadlineSample();
    const { rerender } = render(
      <CompareHeadline headline={h} status={null} randomized="exclude" onStatus={onStatus} />,
    );
    expect(screen.queryByRole("button", { name: "Show all statuses" })).toBeNull();
    rerender(<CompareHeadline headline={h} status="new" randomized="exclude" onStatus={onStatus} />);
    fireEvent.click(screen.getByRole("button", { name: "Show all statuses" }));
    expect(onStatus).toHaveBeenLastCalledWith(null);
  });

  it("every count button but persisting carries a status glyph", () => {
    const h = compareHeadlineSample();
    const { container } = render(
      <CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />,
    );
    for (const b of Array.from(container.querySelectorAll("button[data-status]"))) {
      const has = b.querySelector("svg") !== null;
      expect(has).toBe(b.getAttribute("data-status") !== "persisting");
    }
  });
});

describe("RandomizedControl", () => {
  it("is a named group of three aria-pressed buttons", () => {
    const onChange = vi.fn();
    render(<RandomizedControl value="exclude" onChange={onChange} />);
    const group = screen.getByRole("group", { name: "Randomized networks" });
    const buttons = Array.from(group.querySelectorAll("button"));
    expect(buttons.map((b) => b.textContent)).toEqual(["Hide", "Include", "Only"]);
    expect(buttons.map((b) => b.getAttribute("aria-pressed"))).toEqual(["true", "false", "false"]);
    fireEvent.click(screen.getByRole("button", { name: "Include" }));
    expect(onChange).toHaveBeenCalledWith("include");
    fireEvent.click(screen.getByRole("button", { name: "Only" }));
    expect(onChange).toHaveBeenLastCalledWith("only");
  });
});

describe("CompareHeadline busy state", () => {
  it("sets aria-busy and the stale class while recomputing", () => {
    const h = compareHeadlineSample();
    const { rerender } = render(
      <CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} recomputing />,
    );
    const section = screen.getByTestId("compare-headline");
    expect(section.getAttribute("aria-busy")).toBe("true");
    expect(section.className).toContain("compare-headline--stale");
    rerender(<CompareHeadline headline={h} status={null} randomized="exclude" onStatus={noop} />);
    expect(screen.getByTestId("compare-headline").hasAttribute("aria-busy")).toBe(false);
  });
});

describe("CompareHeadline.css quiet button (D-693)", () => {
  it("styles Show all statuses quiet: no fill, muted ink, no accent", () => {
    const m = headlineCss.match(/\.compare-headline__btn--quiet\s*\{([^}]*)\}/);
    expect(m).not.toBeNull();
    expect(m![1]).toMatch(/background:\s*transparent/);
    expect(m![1]).toMatch(/color:\s*var\(--color-ink-muted\)/);
    expect(m![1]).not.toMatch(/accent/);
  });
});
