/**
 * `FieldStateValue` behaviour (PAR-02; D-622, T-25-18, T-25-19): three states, two variants.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { FieldStateValue } from "./FieldStateValue.tsx";
import type { FieldState } from "../api/types.ts";
import css from "./FieldStateValue.css?raw";

const NA_TITLE = "the field's n/a title";

function draw(state: FieldState<boolean>, variant: "cell" | "fact") {
  return render(
    <FieldStateValue
      state={state}
      variant={variant}
      renderValue={(v) => (v ? "Yes" : "No")}
      valueTitle={(v) => `value title ${String(v)}`}
      naTitle={NA_TITLE}
      unknownTitle={(r) => `unknown title ${r}`}
      unknownCause={(r) => `cause ${r}`}
    />,
  );
}

const VALUE_TRUE: FieldState<boolean> = { state: "value", value: true, reason: null };
const VALUE_FALSE: FieldState<boolean> = { state: "value", value: false, reason: null };
const NA_AIRODUMP: FieldState<boolean> = { state: "na", value: null, reason: "airodump" };
const NA_KISMET: FieldState<boolean> = { state: "na", value: null, reason: "kismet" };
const UNKNOWN: FieldState<boolean> = { state: "unknown", value: null, reason: "bad_box" };

describe.each(["cell", "fact"] as const)("%s variant", (variant) => {
  it("value renders the value with its title", () => {
    const { container } = draw(VALUE_TRUE, variant);
    expect(container.textContent).toBe("Yes");
    expect(container.querySelector("[title]")?.getAttribute("title")).toBe("value title true");
    expect(container.querySelector(".unknown")).toBeNull();
  });

  it("a false value renders No, not a dash", () => {
    const { container } = draw(VALUE_FALSE, variant);
    expect(container.textContent).toBe("No");
    expect(container.querySelector(".unknown")).toBeNull();
  });

  it("na renders the sentence in the not-captured cell, never an UnknownValue", () => {
    for (const [s, word] of [
      [NA_AIRODUMP, "airodump"],
      [NA_KISMET, "Kismet"],
    ] as const) {
      const { container, unmount } = draw(s, variant);
      const cell = container.querySelector("span.network-cell.network-cell--not-captured");
      expect(cell).not.toBeNull();
      expect(cell?.textContent).toBe(`n/a (not captured by ${word})`);
      expect(cell?.getAttribute("data-not-captured")).toBe(s.reason);
      expect(cell?.getAttribute("title")).toBe(NA_TITLE);
      expect(container.querySelector(".unknown")).toBeNull();
      unmount();
    }
  });

  it("unknown renders the dash with the reason title", () => {
    const { container } = draw(UNKNOWN, variant);
    const dash = container.querySelector(".unknown");
    expect(dash?.getAttribute("title")).toBe("unknown title bad_box");
    expect(dash?.textContent).toBe("—");
    expect(container.textContent).not.toContain("No");
    expect(container.textContent).not.toContain("0");
  });
});

describe("variant differences", () => {
  it("cell unknown is the dash only", () => {
    const { container } = draw(UNKNOWN, "cell");
    expect(container.textContent).toBe("—");
    expect(container.querySelector(".field-state-value__cause")).toBeNull();
  });

  it("fact unknown adds a visible cause carrying the same title", () => {
    const { container } = draw(UNKNOWN, "fact");
    const cause = container.querySelector(".field-state-value__cause");
    expect(cause?.textContent).toBe("cause bad_box");
    expect(cause?.getAttribute("title")).toBe("unknown title bad_box");
  });
});

describe("closed union", () => {
  it("rejects a state outside the three", () => {
    // @ts-expect-error -- "other" is not a FieldState
    const bad: FieldState<boolean> = { state: "other", value: null, reason: null };
    expect(bad.state).toBe("other");
  });
});

describe("stylesheet", () => {
  it("uses only inherited tokens, no hue", () => {
    expect(css).toContain("var(--color-ink-muted)");
    expect(css).toContain("var(--space-xs)");
    expect(css).not.toMatch(/--brand-fix|--color-accent|--color-success|--color-danger|--color-warning/);
  });
});
