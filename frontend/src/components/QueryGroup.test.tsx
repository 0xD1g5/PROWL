import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within, waitFor } from "@testing-library/react";

import { QueryGroup } from "./QueryGroup.tsx";
import type { QueryGroupProps } from "./QueryGroup.tsx";
import type { FieldSpecView } from "./ConditionRow.tsx";
import type { DraftGroup } from "../format/queryState.ts";

const FIELDS: FieldSpecView[] = [
  { key: "ssid", type: "text", ops: ["is", "contains"], values: null },
  { key: "hidden", type: "boolean", ops: ["is_true", "is_false"], values: null },
];

type Over = Partial<Omit<QueryGroupProps, "group" | "onChange">>;

function Harness({
  initial,
  onGroup,
  ...over
}: { initial: DraftGroup; onGroup?: (g: DraftGroup) => void } & Over) {
  const [group, setGroup] = useState(initial);
  return (
    <QueryGroup
      index={0}
      group={group}
      fields={FIELDS}
      canRemoveGroup={false}
      totalConditions={group.conditions.length}
      maxConditions={4}
      {...over}
      onChange={(next) => {
        setGroup(next);
        onGroup?.(next);
      }}
    />
  );
}

const THREE: DraftGroup = {
  match: "all",
  conditions: [
    { field: "ssid", op: "is", value: "a" },
    { field: "ssid", op: "is", value: "b" },
    { field: "ssid", op: "is", value: "c" },
  ],
};

function fieldSelects(): HTMLSelectElement[] {
  return screen.getAllByRole("combobox", { name: "Field" }) as HTMLSelectElement[];
}

describe("QueryGroup", () => {
  it("is a fieldset with a legend, the sentence and a switch", () => {
    const { container } = render(<Harness initial={THREE} index={1} />);
    const set = container.querySelector("fieldset") as HTMLFieldSetElement;
    expect(set.querySelector("legend")?.textContent).toBe("Group 2");
    expect(set.textContent).toContain("Networks matching");
    expect(set.textContent).toContain("of these conditions");
    expect(screen.getByRole("group", { name: "Group 2 match" })).toBeTruthy();
    expect(fieldSelects()).toHaveLength(3);
  });

  it("connectors: where, then and under all", () => {
    const { container } = render(<Harness initial={THREE} />);
    const words = Array.from(
      container.querySelectorAll(".condition-row__connector"),
    ).map((n) => n.textContent);
    expect(words).toEqual(["where", "and", "and"]);
  });

  it("connectors: or under any", () => {
    const { container } = render(<Harness initial={{ ...THREE, match: "any" }} />);
    const words = Array.from(
      container.querySelectorAll(".condition-row__connector"),
    ).map((n) => n.textContent);
    expect(words).toEqual(["where", "or", "or"]);
  });

  it("the match switch changes only the match", () => {
    const seen: DraftGroup[] = [];
    render(<Harness initial={THREE} onGroup={(g) => seen.push(g)} />);
    fireEvent.click(screen.getByRole("button", { name: "any" }));
    expect(seen).toHaveLength(1);
    expect(seen[0]).toEqual({ ...THREE, match: "any" });
  });

  it("Add condition appends an empty row and focuses its Field select", async () => {
    const seen: DraftGroup[] = [];
    render(<Harness initial={THREE} onGroup={(g) => seen.push(g)} />);
    fireEvent.click(screen.getByRole("button", { name: "Add condition" }));
    expect(seen[0].conditions[3]).toEqual({ field: "", op: "" });
    const selects = fieldSelects();
    expect(selects).toHaveLength(4);
    await waitFor(() => expect(document.activeElement).toBe(selects[3]));
  });

  it("Add condition is disabled at the limit with a visible linked reason", () => {
    render(<Harness initial={THREE} totalConditions={7} maxConditions={7} />);
    const add = screen.getByRole("button", { name: "Add condition" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);
    const reason = screen.getByText("A query holds at most 7 conditions.");
    expect(add.getAttribute("aria-describedby")).toBe(reason.id);
  });

  it("Add condition is enabled below the limit and shows no reason", () => {
    render(<Harness initial={THREE} totalConditions={2} maxConditions={3} />);
    const add = screen.getByRole("button", { name: "Add condition" }) as HTMLButtonElement;
    expect(add.disabled).toBe(false);
    expect(screen.queryByText(/A query holds at most/)).toBeNull();
  });

  it("removing a middle row focuses the previous row's Field select", async () => {
    render(<Harness initial={THREE} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove condition 2 of group 1" }));
    const selects = fieldSelects();
    expect(selects).toHaveLength(2);
    await waitFor(() => expect(document.activeElement).toBe(selects[0]));
  });

  it("removing the first row focuses the next row's Field select", async () => {
    render(<Harness initial={THREE} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove condition 1 of group 1" }));
    const selects = fieldSelects();
    expect(selects).toHaveLength(2);
    await waitFor(() => expect(document.activeElement).toBe(selects[0]));
  });

  it("the sole row of the sole group has no Remove button", () => {
    render(<Harness initial={{ match: "all", conditions: [{ field: "", op: "" }] }} />);
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
  });

  it("removing the last row of a removable group removes the group instead", () => {
    const onRemoveGroup = vi.fn();
    const seen: DraftGroup[] = [];
    render(
      <Harness
        initial={{ match: "all", conditions: [{ field: "", op: "" }] }}
        canRemoveGroup
        onRemoveGroup={onRemoveGroup}
        onGroup={(g) => seen.push(g)}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Remove condition 1 of group 1" }));
    expect(onRemoveGroup).toHaveBeenCalledTimes(1);
    expect(seen).toHaveLength(0);
  });

  it("Remove group renders only when canRemoveGroup is true", () => {
    const onRemoveGroup = vi.fn();
    const a = render(<Harness initial={THREE} />);
    expect(screen.queryByRole("button", { name: "Remove group" })).toBeNull();
    a.unmount();
    render(<Harness initial={THREE} canRemoveGroup onRemoveGroup={onRemoveGroup} />);
    fireEvent.click(screen.getByRole("button", { name: "Remove group" }));
    expect(onRemoveGroup).toHaveBeenCalledTimes(1);
  });

  it("the refused marker reaches only the named row", () => {
    const { container } = render(
      <Harness initial={THREE} refused={{ condition: 1, part: "value" }} errorId="err-x" />,
    );
    const rows = Array.from(container.querySelectorAll(".condition-row"));
    expect(rows.map((r) => r.classList.contains("condition-row--refused"))).toEqual([
      false,
      true,
      false,
    ]);
    const inputs = within(rows[1] as HTMLElement).getAllByRole("textbox");
    expect(inputs[0].getAttribute("aria-invalid")).toBe("true");
    expect(inputs[0].getAttribute("aria-describedby")).toContain("err-x");
  });

  it("editing a row reports the new group", () => {
    const seen: DraftGroup[] = [];
    render(<Harness initial={THREE} onGroup={(g) => seen.push(g)} />);
    fireEvent.change(fieldSelects()[1], { target: { value: "hidden" } });
    expect(seen[0].conditions[1]).toEqual({ field: "hidden", op: "is_true" });
    expect(seen[0].conditions[0]).toEqual(THREE.conditions[0]);
  });

  it("hands the first row's Field select to firstFieldRef", () => {
    const ref = { current: null as HTMLSelectElement | null };
    render(<Harness initial={THREE} firstFieldRef={ref} />);
    expect(ref.current).toBe(fieldSelects()[0]);
  });
});
