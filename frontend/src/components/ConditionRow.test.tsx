import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";

import { ConditionRow } from "./ConditionRow.tsx";
import type { ConditionRowProps, FieldSpecView } from "./ConditionRow.tsx";
import css from "./ConditionRow.css?raw";
import src from "./ConditionRow.tsx?raw";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import {
  POWER_HINT,
  REFUSED_MARK,
  SESSION_NOT_FOUND_HINT,
  STATE_HINT,
  nonexistentTime,
  timeHint,
} from "../format/query.ts";

vi.mock("../format/queryTime.ts", async (orig) => {
  const actual = await orig<typeof import("../format/queryTime.ts")>();
  return { ...actual, zoneLabel: () => ({ zone: "Test/Zone", offset: "-04:00" }) };
});

const TEXT_OPS = ["is", "is_not", "contains", "starts_with", "is_empty", "is_not_empty"];
const NUM_OPS = ["eq", "ne", "lt", "le", "gt", "ge", "between", "no_reading"];
const ENUM_OPS = ["is", "is_not", "any_of"];
const BOOL_OPS = ["is_true", "is_false"];
const TIME_OPS = ["before", "after", "between"];

const FIELDS: FieldSpecView[] = [
  { key: "ssid", type: "text", ops: TEXT_OPS, values: null },
  { key: "power", type: "number", ops: NUM_OPS, values: null },
  {
    key: "band",
    type: "enum",
    ops: ENUM_OPS,
    values: [
      { key: "2.4", label: "2.4 GHz" },
      { key: "5", label: "5 GHz" },
    ],
  },
  {
    key: "state",
    type: "enum",
    ops: ENUM_OPS,
    values: [{ key: "KS", label: "KS · Kansas" }],
  },
  {
    key: "session",
    type: "enum",
    ops: ENUM_OPS,
    values: [
      { key: "key-one", label: "Alpha run" },
      { key: "key-two", label: "<b>bold</b> run" },
    ],
  },
  { key: "hidden", type: "boolean", ops: BOOL_OPS, values: null },
  { key: "first_seen", type: "time", ops: TIME_OPS, values: null },
];

function setup(over: Partial<ConditionRowProps> = {}) {
  const onChange = vi.fn();
  const props: ConditionRowProps = {
    groupIndex: 0,
    index: 0,
    connector: "where",
    condition: { field: "", op: "" },
    fields: FIELDS,
    onChange,
    ...over,
  };
  const view = render(<ConditionRow {...props} />);
  const sel = (name: string) => screen.getByRole("combobox", { name }) as HTMLSelectElement;
  return { onChange, view, sel };
}

function optionTexts(select: HTMLSelectElement): string[] {
  return Array.from(select.options).map((o) => o.textContent ?? "");
}

describe("ConditionRow", () => {
  it("with no field: placeholder field, disabled operator, no value control", () => {
    const { sel, view } = setup();
    const field = sel("Field");
    expect(field.selectedOptions[0].textContent).toBe("Choose a field");
    const op = sel("Operator");
    expect(op.disabled).toBe(true);
    expect(op.selectedOptions[0].textContent).toBe("Choose a field first");
    expect(view.container.querySelector(".condition-row__value")).toBeNull();
    expect(view.container.querySelector("input")).toBeNull();
  });

  it("lists exactly the given fields in order and only that field's operators", () => {
    const { sel } = setup({ condition: { field: "hidden", op: "is_true" } });
    expect(optionTexts(sel("Field"))).toEqual([
      "SSID",
      "Power",
      "Band",
      "State",
      "Session",
      "Hidden SSID",
      "First seen",
    ]);
    expect(optionTexts(sel("Operator"))).toEqual(["is true", "is false"]);
  });

  it("restricts a text field's operators to its own", () => {
    const { sel } = setup({ condition: { field: "ssid", op: "is" } });
    expect(optionTexts(sel("Operator"))).toEqual([
      "is",
      "is not",
      "contains",
      "starts with",
      "is empty",
      "is not empty",
    ]);
  });

  it("power gt: a numeric text input, dBm, and the hint linked to the input", () => {
    const { view } = setup({ condition: { field: "power", op: "gt", value: "-60" } });
    const input = screen.getByRole("textbox", { name: "Value" }) as HTMLInputElement;
    expect(input.getAttribute("type")).toBe("text");
    expect(input.getAttribute("inputmode")).toBe("numeric");
    expect(input.value).toBe("-60");
    expect(view.container.querySelector("input[type=number]")).toBeNull();
    expect(screen.getByText("dBm")).toBeTruthy();
    const hint = screen.getByText(POWER_HINT);
    expect(input.getAttribute("aria-describedby")?.split(" ")).toContain(hint.id);
  });

  it("power between: two inputs From / To joined by and", () => {
    const { onChange } = setup({
      condition: { field: "power", op: "between", value: ["-80", "-60"] },
    });
    const from = screen.getByRole("textbox", { name: "From" }) as HTMLInputElement;
    const to = screen.getByRole("textbox", { name: "To" }) as HTMLInputElement;
    expect(from.value).toBe("-80");
    expect(to.value).toBe("-60");
    expect(screen.getByText("and")).toBeTruthy();
    fireEvent.change(to, { target: { value: "-50" } });
    expect(onChange).toHaveBeenCalledWith({
      field: "power",
      op: "between",
      value: ["-80", "-50"],
    });
  });

  it("boolean: no value control", () => {
    const { view } = setup({ condition: { field: "hidden", op: "is_true" } });
    expect(view.container.querySelector("input")).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Value" })).toBeNull();
  });

  it("text contains: a free text input with no clamp", () => {
    setup({ condition: { field: "ssid", op: "contains", value: "x" } });
    const input = screen.getByRole("textbox", { name: "Value" });
    expect(input.getAttribute("type")).toBe("text");
    expect(input.getAttribute("spellcheck")).toBe("false");
    expect(input.getAttribute("autocomplete")).toBe("off");
    expect(input.hasAttribute("maxlength")).toBe(false);
    expect(input.getAttribute("inputmode")).toBeNull();
  });

  it("text is_empty: no value control", () => {
    const { view } = setup({ condition: { field: "ssid", op: "is_empty" } });
    expect(view.container.querySelector("input")).toBeNull();
  });

  it("enum is: a select whose first option is Choose a value", () => {
    const { sel, onChange } = setup({ condition: { field: "band", op: "is" } });
    const value = sel("Value");
    expect(optionTexts(value)).toEqual(["Choose a value", "2.4 GHz", "5 GHz"]);
    fireEvent.change(value, { target: { value: "5" } });
    expect(onChange).toHaveBeenCalledWith({ field: "band", op: "is", value: "5" });
  });

  it("enum any_of: a ValueAnyOf disclosure", () => {
    const { view } = setup({ condition: { field: "band", op: "any_of", value: ["5"] } });
    expect(view.container.querySelector(".value-any-of")).not.toBeNull();
    expect(screen.getByRole("button", { name: "5 GHz" })).toBeTruthy();
  });

  it("session any_of with a key naming no live session shows it as Session not found and keeps it (review WR-02)", () => {
    const { onChange } = setup({
      condition: { field: "session", op: "any_of", value: ["key-one", "gone-key"] },
    });
    const trigger = screen.getByRole("button", { name: "Alpha run, Session not found" });
    expect(screen.getByText(SESSION_NOT_FOUND_HINT)).toBeTruthy();
    fireEvent.click(trigger);
    fireEvent.click(screen.getByLabelText("<b>bold</b> run"));
    expect(onChange).toHaveBeenLastCalledWith({
      field: "session",
      op: "any_of",
      value: ["key-one", "key-two", "gone-key"],
    });
  });

  it("time before: datetime-local with minute step and the zone hint", () => {
    const { view } = setup({
      condition: { field: "first_seen", op: "before", value: "2025-09-16T19:42" },
    });
    const input = view.container.querySelector("input[type=datetime-local]") as HTMLInputElement;
    expect(input.getAttribute("step")).toBe("60");
    expect(input.value).toBe("2025-09-16T19:42");
    const hint = screen.getByText(timeHint("Test/Zone", "-04:00"));
    expect(input.getAttribute("aria-describedby")?.split(" ")).toContain(hint.id);
  });

  it("nonexistent time marks the input and shows the sentence", () => {
    const { view } = setup({
      condition: { field: "first_seen", op: "before", value: "2025-03-09T02:30" },
      nonexistent: true,
    });
    const input = view.container.querySelector("input[type=datetime-local]") as HTMLInputElement;
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByText(nonexistentTime("2025-03-09T02:30", "Test/Zone"))).toBeTruthy();
  });

  it("a normal time input is not aria-invalid", () => {
    const { view } = setup({
      condition: { field: "first_seen", op: "before", value: "2025-03-09T03:30" },
    });
    const input = view.container.querySelector("input[type=datetime-local]") as HTMLInputElement;
    expect(input.getAttribute("aria-invalid")).toBeNull();
  });

  it("state field renders the exact-verdict hint", () => {
    setup({ condition: { field: "state", op: "is", value: "KS" } });
    expect(screen.getByText(STATE_HINT)).toBeTruthy();
  });

  it("changing the field reports the new field, its first op and no value", () => {
    const { sel, onChange } = setup({ condition: { field: "ssid", op: "contains", value: "x" } });
    fireEvent.change(sel("Field"), { target: { value: "power" } });
    expect(onChange).toHaveBeenCalledTimes(1);
    const arg = onChange.mock.calls[0][0];
    expect(arg).toEqual({ field: "power", op: "eq" });
    expect("value" in arg).toBe(false);
  });

  it("changing the operator keeps the value only when its shape is unchanged", () => {
    const a = setup({ condition: { field: "band", op: "is", value: "5" } });
    fireEvent.change(a.sel("Operator"), { target: { value: "is_not" } });
    expect(a.onChange).toHaveBeenCalledWith({ field: "band", op: "is_not", value: "5" });
    a.view.unmount();

    const b = setup({ condition: { field: "power", op: "eq", value: "-60" } });
    fireEvent.change(b.sel("Operator"), { target: { value: "between" } });
    const arg = b.onChange.mock.calls[0][0];
    expect(arg).toEqual({ field: "power", op: "between" });
    expect("value" in arg).toBe(false);
    b.view.unmount();

    const c = setup({ condition: { field: "power", op: "lt", value: "-60" } });
    fireEvent.change(c.sel("Operator"), { target: { value: "no_reading" } });
    expect("value" in c.onChange.mock.calls[0][0]).toBe(false);
  });

  it("an unknown field, operator and enum value are displayed, not dropped", () => {
    const a = setup({ condition: { field: "bogus", op: "zap" } });
    expect(a.sel("Field").selectedOptions[0].textContent).toBe("Not a query field");
    expect(a.sel("Operator").selectedOptions[0].textContent).toBe(
      "Not an operator for this field",
    );
    a.view.unmount();

    const b = setup({ condition: { field: "ssid", op: "zap", value: "x" } });
    expect(b.sel("Operator").selectedOptions[0].textContent).toBe(
      "Not an operator for this field",
    );
    b.view.unmount();

    const c = setup({ condition: { field: "band", op: "is", value: "9" } });
    expect(c.sel("Value").selectedOptions[0].textContent).toBe("Not a value for this field");
  });

  it("a session key naming no live session renders Session not found with its hint", () => {
    const { sel } = setup({ condition: { field: "session", op: "is", value: "gone-key" } });
    const picked = sel("Value").selectedOptions[0];
    expect(picked.textContent).toBe("Session not found");
    expect(picked.getAttribute("title")).toBe("session_key: gone-key");
    expect(screen.getByText(SESSION_NOT_FOUND_HINT)).toBeTruthy();
  });

  const GONE = { session_key: "gone-key", label: "Gone drive", deleted_utc: "2026-10-05T14:30:00Z" };

  it("a tombstoned session key renders Session deleted with the dated hint", () => {
    const { sel, view } = setup({
      condition: { field: "session", op: "is", value: "gone-key" },
      deletedSessions: [GONE],
    });
    expect(sel("Value").selectedOptions[0].textContent).toBe("Session deleted");
    const hint = view.container.querySelector(".condition-row__hint");
    const date = utcIsoToLocalDisplay(GONE.deleted_utc);
    expect(hint?.textContent).toBe(
      `"Gone drive" was deleted on ${date}. Choose a session, or remove this condition.`,
    );
    expect(hint?.querySelector(".capture-text")?.textContent).toBe("Gone drive");
    expect(screen.queryByText(SESSION_NOT_FOUND_HINT)).toBeNull();
  });

  it("a missing key with no tombstone keeps Session not found", () => {
    const { sel } = setup({
      condition: { field: "session", op: "is", value: "other-key" },
      deletedSessions: [GONE],
    });
    expect(sel("Value").selectedOptions[0].textContent).toBe("Session not found");
    expect(screen.getByText(SESSION_NOT_FOUND_HINT)).toBeTruthy();
  });

  it("an any_of list with one deleted and one live key shows the deleted copy", () => {
    setup({
      condition: { field: "session", op: "any_of", value: ["key-one", "gone-key"] },
      deletedSessions: [GONE],
    });
    expect(screen.getByText(/was deleted on/, { exact: false })).toBeTruthy();
    expect(screen.queryByText(SESSION_NOT_FOUND_HINT)).toBeNull();
  });

  it("a known session key shows no not-found hint", () => {
    setup({ condition: { field: "session", op: "is", value: "key-one" } });
    expect(screen.queryByText(SESSION_NOT_FOUND_HINT)).toBeNull();
  });

  it("an HTML-shaped value label renders literally", () => {
    const { sel, view } = setup({ condition: { field: "session", op: "is", value: "key-two" } });
    expect(sel("Value").selectedOptions[0].textContent).toBe("<b>bold</b> run");
    expect(view.container.querySelector("b")).toBeNull();
  });

  it("refused value: marker, aria-invalid, describedby, and focus unchanged", () => {
    const outside = document.createElement("button");
    document.body.appendChild(outside);
    outside.focus();
    const { view } = setup({
      condition: { field: "power", op: "gt", value: "-60" },
      refused: "value",
      errorId: "err-1",
    });
    const row = view.container.querySelector(".condition-row") as HTMLElement;
    expect(row.classList.contains("condition-row--refused")).toBe(true);
    expect(row.textContent).toContain(REFUSED_MARK);
    const glyph = row.querySelector("[aria-hidden=true]") as HTMLElement;
    expect(glyph.textContent).toBe(REFUSED_MARK.split(" ")[0]);
    const input = screen.getByRole("textbox", { name: "Value" });
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(input.getAttribute("aria-describedby")?.split(" ")).toContain("err-1");
    expect(screen.getByRole("combobox", { name: "Field" }).getAttribute("aria-invalid")).toBeNull();
    expect(document.activeElement).toBe(outside);
    outside.remove();
  });

  it("refused field and op mark the named select only", () => {
    const a = setup({ condition: { field: "ssid", op: "is" }, refused: "field", errorId: "e" });
    expect(a.sel("Field").getAttribute("aria-invalid")).toBe("true");
    expect(a.sel("Field").getAttribute("aria-describedby")).toContain("e");
    expect(a.sel("Operator").getAttribute("aria-invalid")).toBeNull();
    a.view.unmount();
    const b = setup({ condition: { field: "ssid", op: "is" }, refused: "op", errorId: "e" });
    expect(b.sel("Operator").getAttribute("aria-invalid")).toBe("true");
    expect(b.sel("Field").getAttribute("aria-invalid")).toBeNull();
  });

  it("refused op: the row carries condition-row--refused (11 D-303 rule's hook)", () => {
    const { view } = setup({ condition: { field: "ssid", op: "is" }, refused: "op", errorId: "e" });
    const row = view.container.querySelector(".condition-row") as HTMLElement;
    expect(row.classList.contains("condition-row--refused")).toBe(true);
    expect(row.querySelector(".condition-row__select--op")).not.toBeNull();
  });

  it("Remove is absent without onRemove and named by condition and group when present", () => {
    const a = setup();
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
    a.view.unmount();
    const onRemove = vi.fn();
    setup({ index: 1, groupIndex: 2, onRemove });
    const button = screen.getByRole("button", { name: "Remove condition 2 of group 3" });
    expect(button.textContent).toContain("Remove");
    fireEvent.click(button);
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("is a labelled group and shows the connector word", () => {
    const { view } = setup({ index: 1, groupIndex: 0, connector: "or" });
    const row = screen.getByRole("group", { name: "Condition 2 of group 1" });
    expect(within(row).getByText("or")).toBeTruthy();
    expect(view.container.querySelector(".condition-row__connector [aria-hidden=true]")).not.toBeNull();
  });

  it("source gates: no number input, no maxLength, no raw HTML, no size literal beyond hairlines in css", () => {
    const code = src
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/^\s*\/\/.*$/gm, "")
      .replace(/\s\/\/\s.*$/gm, "");
    expect(code).not.toContain('type="number"');
    expect(code).not.toContain("maxLength");
    expect(code).not.toContain(["dangerously", "SetInnerHTML"].join(""));
    expect(code).toContain('inputMode={numeric ? "numeric" : undefined}');
    const sizes = css.replace(/\/\*[\s\S]*?\*\//g, "").match(/[0-9.]+px/g) ?? [];
    expect(sizes.filter((s) => s !== "1px" && s !== "2px")).toEqual([]);
  });
});

/**
 * 11 D-303 / R-11-16 (10.1-18 raised item 3): in a refused row the Operator select sizes
 * to its widest option, so `Not an operator for this field` is not clipped. Non-refused
 * rows keep `--query-op-w`, and the phone stack keeps its full-width select. Geometry is
 * measured in Chrome by 11-12 (M-17); jsdom has no layout, so this is a census.
 */
describe("ConditionRow.css refused operator select (11 D-303)", () => {
  const bare = css.replace(/\/\*[\s\S]*?\*\//g, "");

  /** The `@media (max-width: 40em)` block's body, brace-matched. */
  function phoneBlock(): string {
    const at = bare.indexOf("@media (max-width: 40em)");
    expect(at).toBeGreaterThan(-1);
    const open = bare.indexOf("{", at);
    let depth = 0;
    for (let i = open; i < bare.length; i += 1) {
      if (bare[i] === "{") depth += 1;
      if (bare[i] === "}") {
        depth -= 1;
        if (depth === 0) return bare.slice(open + 1, i);
      }
    }
    throw new Error("unbalanced @media block");
  }

  /** Every declaration body whose selector list names `selector` exactly, in order. */
  function bodies(text: string, selector: string): string[] {
    const out: string[] = [];
    for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const selectors = m[1].split(",").map((s) => s.trim().replace(/\s+/g, " "));
      if (selectors.includes(selector)) out.push(m[2]);
    }
    return out;
  }

  const topLevel = bare.slice(0, bare.indexOf("@media"));
  const REFUSED_OP = ".condition-row--refused .condition-row__select--op";

  it("the refused rule sizes to content: width auto, min --query-op-w, max 100%", () => {
    const rules = bodies(topLevel, REFUSED_OP);
    expect(rules).toHaveLength(1);
    expect(rules[0]).toMatch(/(^|;|\s)width:\s*auto\s*;/);
    expect(rules[0]).toMatch(/min-width:\s*var\(--query-op-w\)\s*;/);
    expect(rules[0]).toMatch(/max-width:\s*100%\s*;/);
  });

  it("the base operator select still declares width var(--query-op-w)", () => {
    const rules = bodies(topLevel, ".condition-row__select--op");
    expect(rules).toHaveLength(1);
    expect(rules[0]).toMatch(/(^|;|\s)width:\s*var\(--query-op-w\)\s*;/);
  });

  it("the phone stack restates the refused select at full width (its higher specificity would otherwise win)", () => {
    const phone = phoneBlock();
    const base = bodies(phone, ".condition-row__select--op");
    expect(base.some((b) => /(^|;|\s)width:\s*100%\s*;/.test(b))).toBe(true);
    const refused = bodies(phone, REFUSED_OP);
    expect(refused).toHaveLength(1);
    expect(refused[0]).toMatch(/(^|;|\s)width:\s*100%\s*;/);
    expect(refused[0]).toMatch(/min-width:\s*0\s*;/);
  });
});
