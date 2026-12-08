import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { MatchSwitch } from "./MatchSwitch.tsx";
import css from "./MatchSwitch.css?raw";

function stripCss(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "");
}

describe("MatchSwitch", () => {
  it("is a named group of two buttons with exactly one pressed", () => {
    render(<MatchSwitch label="Group 2 match" value="any" onChange={vi.fn()} />);
    const group = screen.getByRole("group", { name: "Group 2 match" });
    const buttons = group.querySelectorAll("button");
    expect(buttons).toHaveLength(2);
    expect(screen.getByRole("button", { name: "all" }).getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByRole("button", { name: "any" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("does nothing on the pressed option and reports the other once", () => {
    const onChange = vi.fn();
    render(<MatchSwitch label="Match across groups" value="all" onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "all" }));
    expect(onChange).toHaveBeenCalledTimes(0);
    fireEvent.click(screen.getByRole("button", { name: "any" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith("any");
  });

  it("never submits an enclosing form", () => {
    const submit = vi.fn((e: { preventDefault: () => void }) => e.preventDefault());
    render(
      <form onSubmit={submit}>
        <MatchSwitch label="Group 1 match" value="all" onChange={vi.fn()} />
      </form>,
    );
    for (const b of screen.getAllByRole("button")) {
      expect(b.getAttribute("type")).toBe("button");
      fireEvent.click(b);
    }
    expect(submit).not.toHaveBeenCalled();
  });

  it("CSS spends no accent token", () => {
    expect(stripCss(css)).not.toContain("--color-accent");
    expect(stripCss(css)).toContain('[aria-pressed="true"]');
  });

  it("D-732: inner joins stay square, outer corners use --radius-md", () => {
    const c = stripCss(css);
    expect(c).toContain("border-radius: 0;");
    expect(c).toContain("border-start-start-radius: var(--radius-md);");
    expect(c).toContain("border-end-end-radius: var(--radius-md);");
  });
});
