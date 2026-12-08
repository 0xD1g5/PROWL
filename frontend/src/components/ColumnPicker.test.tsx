/**
 * `ColumnPicker` -- the `Columns` disclosure (06.1-UI-SPEC § 11; D-100, D-103, D-104,
 * D-105; TBL-07).
 *
 * Rules this file keeps, each one learned by a measured failure in Phase 6:
 *
 * - **`user-event` runs on REAL timers only, and never beside `vi.useFakeTimers`.**
 *   user-event 14.6.7 deadlocks against vitest's fake clock in every configuration tried
 *   (plan 06-11). Keyboard, mousedown and focusout events below go through `fireEvent`,
 *   which issues no internal waits. The disabled-SSID click also uses `fireEvent`,
 *   because `user-event` refuses to dispatch to a disabled target and would make the
 *   "emits nothing" row pass without the click ever reaching the component.
 * - **No `>` combinator in any selector.** Measured in plan 06-10: `[data-x] > *` returns
 *   the node for the first render in a test and `null` for every later one.
 * - **Every absence claim is preceded, in the same `it`, by a guard proving its subject
 *   rendered.** An absent panel is only evidence when the picker root is present.
 * - **Every expected string is a LITERAL written out here.** The component keeps its
 *   reason copy in module constants; importing them would make the expectation read
 *   itself from the code under test, and a relabel would move both sides together.
 * - **CSS is checked on comment-STRIPPED text.** A comment explaining why the accent
 *   token is forbidden would otherwise trip the census that forbids it.
 * - **The disabled-row reason is reached through `aria-describedby`, never through
 *   `getByRole({ description })`.** 06.1-RESEARCH measured that a bare `title` satisfies
 *   the description query, so that query cannot tell a reason carried by visible text
 *   from one carried only by a tooltip.
 */

import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ColumnPicker as ColumnPickerBase } from "./ColumnPicker.tsx";
import type { ColumnPickerProps } from "./ColumnPicker.tsx";
import { DEFAULT_HIDE, EMPTY_HIDE } from "../format/tableState.ts";
import {
  COLUMN_LABELS,
  HIDEABLE_COLUMN_IDS,
  networkColumns,
} from "../table/columns.tsx";
// The stylesheets as text. jsdom applies no stylesheet, so paint and token use are only
// checkable on the declarations themselves. `vite.config.ts` sets `test.css: true`;
// without it these import as "" and `cssBlock` below fails by name rather than passing
// over an empty string.
import pickerCssRaw from "./ColumnPicker.css?raw";
import filterBarCssRaw from "./FilterBar.css?raw";
import tokensCssRaw from "../styles/tokens.css?raw";

/** The picker over the network table's column model (10.1 A-10.1-5): one place supplies it. */
function ColumnPicker(
  props: Pick<ColumnPickerProps, "hide" | "onChange">,
) {
  return (
    <ColumnPickerBase
      {...props}
      columns={networkColumns}
      labels={COLUMN_LABELS}
      hideable={HIDEABLE_COLUMN_IDS}
      defaultHide={DEFAULT_HIDE}
    />
  );
}

/** The ten checkbox test ids in column-definition order, written out by hand (07.3 A-07.3-1). */
const OPTION_IDS = [
  "columns-option-essid",
  "columns-option-vendor",
  "columns-option-channel",
  "columns-option-band",
  "columns-option-security_class",
  "columns-option-pqc",
  "columns-option-pqc_bits",
  "columns-option-pqc_nist",
  "columns-option-pmf",
  "columns-option-state",
  "columns-option-collector",
  "columns-option-kismet_type",
  "columns-option-mobile",
  "columns-option-best_power",
];

/** The labels the operator reads, hand-written from the Copywriting Contract. */
const OPTION_LABELS = [
  "SSID",
  "Vendor",
  "Channel",
  "Band",
  "Security",
  "PQC",
  "PQ bits",
  "≈ NIST level",
  "PMF",
  "State",
  "Collector",
  "Kismet type",
  "Mobile",
  "Power",
];

/**
 * The PQC-only hide list (07.2 D-160's original default), written out by hand, not
 * imported. Since 24 a fresh session table also hides Collector and Kismet type
 * (`DEFAULT_HIDE`); these picker rows are about the two PQC figure columns.
 */
const PQC_ONLY_HIDE: readonly string[] = ["pqc_bits", "pqc_nist"];

/**
 * The route's shape: the picker is handed `hide` and publishes a whole new array, which
 * the holder adopts. Without the adoption step a second toggle would compute from the
 * stale `hide` and the sequence rows below would prove nothing about accumulation.
 */
function Harness({
  initial = [],
  onEmit,
}: {
  initial?: readonly string[];
  onEmit: (next: readonly string[]) => void;
}) {
  const [hide, setHide] = useState<readonly string[]>(initial);
  return (
    <ColumnPicker
      hide={hide}
      onChange={(next) => {
        setHide(next);
        onEmit(next);
      }}
    />
  );
}

/** The last array the picker published. */
function lastEmit(emit: { mock: { calls: unknown[][] } }): readonly string[] {
  const calls = emit.mock.calls;
  expect(calls.length).toBeGreaterThan(0); // never read an emission that never happened
  return calls[calls.length - 1][0] as readonly string[];
}

function input(testId: string): HTMLInputElement {
  return screen.getByTestId(testId) as HTMLInputElement;
}

/** Open the panel and prove it opened. */
async function open(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByTestId("columns-button"));
  expect(screen.getByTestId("columns-panel")).not.toBeNull();
}

describe("ColumnPicker -- the button (D-103, D-105)", () => {
  it("is closed on mount, labelled `Columns`, and wired as a disclosure", () => {
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    expect(screen.getByTestId("column-picker")).not.toBeNull(); // guard
    expect(screen.queryByTestId("columns-panel")).toBeNull();
    const button = screen.getByTestId("columns-button");
    expect(button.textContent).toBe("Columns");
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(button.getAttribute("aria-controls")).toBe("column-picker-panel");
  });

  it("reads `Columns · 1 hidden` while one column is hidden", () => {
    render(<ColumnPicker hide={["vendor"]} onChange={vi.fn()} />);
    expect(screen.getByTestId("columns-button").textContent).toBe(
      "Columns · 1 hidden",
    );
  });

  it("reads `Columns · 2 hidden` while two columns are hidden", () => {
    render(<ColumnPicker hide={["vendor", "band"]} onChange={vi.fn()} />);
    expect(screen.getByTestId("columns-button").textContent).toBe(
      "Columns · 2 hidden",
    );
  });

  it("opens on click: aria-expanded follows and the legend reads `Show columns`", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    await open(user);
    expect(screen.getByTestId("columns-button").getAttribute("aria-expanded")).toBe(
      "true",
    );
    const legend = screen.getByTestId("columns-panel").querySelector("legend");
    expect(legend?.textContent).toBe("Show columns");
  });
});

describe("ColumnPicker -- rows and checkbox states (D-100, D-104)", () => {
  it("lists every column in column-definition order with its header verbatim", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    await open(user);
    const boxes = [
      ...screen.getByTestId("columns-panel").querySelectorAll('input[type="checkbox"]'),
    ];
    expect(boxes.map((b) => b.getAttribute("data-testid"))).toEqual(OPTION_IDS);
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual(OPTION_LABELS);
  });

  it("SSID is checked, natively disabled, and described by visible text", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    await open(user);
    const ssid = input("columns-option-essid");
    expect(ssid.checked).toBe(true);
    expect(ssid.disabled).toBe(true);
    expect(ssid.getAttribute("aria-describedby")).toBe("column-picker-reason-essid");
    const reason = document.getElementById("column-picker-reason-essid");
    expect(reason?.textContent).toBe("Always shown: identifies each row");
  });

  it("an enabled row carries no reason and no aria-describedby", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    await open(user);
    // Guard: reasons DO render in this panel, so their absence on vendor is evidence.
    expect(screen.getByTestId("columns-reason-essid")).not.toBeNull();
    const vendor = input("columns-option-vendor");
    expect(vendor.disabled).toBe(false);
    expect(vendor.hasAttribute("aria-describedby")).toBe(false);
    expect(screen.queryByTestId("columns-reason-vendor")).toBeNull();
  });

  it("D-100: the only visible hideable column (Power) is checked, disabled and explained", async () => {
    const user = userEvent.setup();
    render(
      <ColumnPicker
        hide={[
          "vendor",
          "channel",
          "band",
          "security_class",
          "pqc",
          "pqc_bits",
          "pqc_nist",
          "pmf",
          "state",
          "collector",
          "kismet_type",
          "mobile",
        ]}
        onChange={vi.fn()}
      />,
    );
    await open(user);
    const power = input("columns-option-best_power");
    expect(power.checked).toBe(true);
    expect(power.disabled).toBe(true);
    expect(power.getAttribute("aria-describedby")).toBe(
      "column-picker-reason-best_power",
    );
    expect(document.getElementById("column-picker-reason-best_power")?.textContent).toBe(
      "Stays shown: last visible data column",
    );
    const vendor = input("columns-option-vendor");
    expect(vendor.checked).toBe(false);
    expect(vendor.disabled).toBe(false);
  });

  it("D-100: the survivor is derived, not hard-coded -- Security when Power is hidden", async () => {
    const user = userEvent.setup();
    render(
      <ColumnPicker
        hide={[
          "vendor",
          "channel",
          "band",
          "pqc",
          "pqc_bits",
          "pqc_nist",
          "pmf",
          "state",
          "collector",
          "kismet_type",
          "mobile",
          "best_power",
        ]}
        onChange={vi.fn()}
      />,
    );
    await open(user);
    const security = input("columns-option-security_class");
    expect(security.checked).toBe(true);
    expect(security.disabled).toBe(true);
    expect(
      document.getElementById("column-picker-reason-security_class")?.textContent,
    ).toBe("Stays shown: last visible data column");
    const power = input("columns-option-best_power");
    expect(power.checked).toBe(false);
    expect(power.disabled).toBe(false);
  });
});

describe("ColumnPicker -- the PQC-only hide list after 07.2 (D-159, D-160, D-161, R-07.2-2)", () => {
  it("reads `Columns · 2 hidden` on the PQC-only hide list: the two PQC figure columns are disclosed", () => {
    render(<ColumnPicker hide={PQC_ONLY_HIDE} onChange={vi.fn()} />);
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns · 2 hidden");
  });

  it("shows PQ bits and ≈ NIST level unchecked and PQC checked and enabled", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={PQC_ONLY_HIDE} onChange={vi.fn()} />);
    await open(user);
    expect(input("columns-option-pqc_bits").checked).toBe(false);
    expect(input("columns-option-pqc_nist").checked).toBe(false);
    // D-161: the chip column is hideable like any non-SSID column.
    const pqc = input("columns-option-pqc");
    expect(pqc.checked).toBe(true);
    expect(pqc.disabled).toBe(false);
    expect(screen.queryByTestId("columns-reason-pqc")).toBeNull();
  });

  it("Show all columns on the PQC-only hide list emits [] (the emitter writes `hide=`)", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={PQC_ONLY_HIDE} onEmit={emit} />);
    await open(user);
    await user.click(screen.getByTestId("columns-show-all"));
    expect(lastEmit(emit)).toEqual([]);
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns");
  });

  it("hiding Vendor on the PQC-only hide list emits `vendor, pqc_bits, pqc_nist`", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={PQC_ONLY_HIDE} onEmit={emit} />);
    await open(user);
    await user.click(input("columns-option-vendor"));
    expect(lastEmit(emit)).toEqual(["vendor", "pqc_bits", "pqc_nist"]);
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns · 3 hidden");
  });
});

describe("ColumnPicker -- the State column after 07.3 (D-180, D-181, A-07.3-2)", () => {
  it("lists State, checked and enabled, on the PQC-only hide list that still reads `Columns · 2 hidden`", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={PQC_ONLY_HIDE} onChange={vi.fn()} />);
    expect(screen.getByTestId("columns-button").textContent).toBe("Columns · 2 hidden");
    await open(user);
    const state = input("columns-option-state");
    expect(state.closest("label")?.textContent).toBe("State");
    expect(state.checked).toBe(true);
    expect(state.disabled).toBe(false);
    expect(screen.queryByTestId("columns-reason-state")).toBeNull();
  });

  it("with only State hidden, `Show all columns` renders and emits EMPTY_HIDE", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ColumnPicker hide={["state"]} onChange={onChange} />);
    await open(user);
    expect(input("columns-option-state").checked).toBe(false);
    await user.click(screen.getByTestId("columns-show-all"));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange.mock.calls[0][0]).toBe(EMPTY_HIDE);
  });

  it("re-showing State from `pqc_bits, pqc_nist, state` emits exactly the default set, in order", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ColumnPicker hide={["pqc_bits", "pqc_nist", "state"]} onChange={onChange} />);
    await open(user);
    await user.click(input("columns-option-state"));
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange.mock.calls[0][0]).toEqual(["pqc_bits", "pqc_nist"]);
  });
});

describe("ColumnPicker -- a supplied column model (A-10.1-5)", () => {
  it("lists only the columns it is given", async () => {
    const user = userEvent.setup();
    const columns = [
      { id: "name", meta: { rowHeader: true } },
      { id: "extra" },
    ] as unknown as ColumnPickerProps["columns"];
    render(
      <ColumnPickerBase
        hide={[]}
        onChange={vi.fn()}
        columns={columns}
        labels={new Map([["name", "Name"], ["extra", "Extra"]])}
        hideable={["extra"]}
        defaultHide={[]}
      />,
    );
    await open(user);
    const boxes = [
      ...screen.getByTestId("columns-panel").querySelectorAll('input[type="checkbox"]'),
    ];
    expect(boxes.map((b) => b.getAttribute("data-testid"))).toEqual([
      "columns-option-name",
      "columns-option-extra",
    ]);
    expect(boxes.map((b) => b.closest("label")?.textContent)).toEqual(["Name", "Extra"]);
  });
});

describe("ColumnPicker -- emissions (D-103, D-105)", () => {
  it("each toggle emits immediately, accumulates, and leaves the panel open", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);
    await open(user);

    await user.click(input("columns-option-vendor"));
    expect(emit).toHaveBeenCalledTimes(1);
    expect(lastEmit(emit)).toEqual(["vendor"]);
    expect(screen.getByTestId("columns-panel")).not.toBeNull();

    await user.click(input("columns-option-band"));
    expect(lastEmit(emit)).toEqual(["vendor", "band"]);

    await user.click(input("columns-option-vendor"));
    expect(lastEmit(emit)).toEqual(["band"]);
  });

  it("`Show all columns` is absent when nothing is hidden", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
    await open(user); // guard: the panel is mounted
    expect(screen.queryByTestId("columns-show-all")).toBeNull();
  });

  it("`Show all columns` is present while something is hidden and emits []", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={["vendor"]} onEmit={emit} />);
    await open(user);
    const showAll = screen.getByTestId("columns-show-all");
    expect(showAll.textContent).toBe("Show all columns");
    await user.click(showAll);
    expect(lastEmit(emit)).toEqual([]);
  });

  it("has no Apply button", async () => {
    const user = userEvent.setup();
    render(<ColumnPicker hide={["vendor"]} onChange={vi.fn()} />);
    await open(user); // guard: the panel is mounted
    expect(screen.queryByRole("button", { name: /apply/i })).toBeNull();
  });

  it("SSID emits nothing even when the click reaches it; a hideable row still emits", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);
    await open(user);
    // fireEvent, not user-event: user-event refuses a disabled target, which would make
    // this assertion pass without the click ever being dispatched.
    fireEvent.click(input("columns-option-essid"));
    expect(emit).not.toHaveBeenCalled();
    // Positive control, same render: the handler is live.
    fireEvent.click(input("columns-option-vendor"));
    expect(emit).toHaveBeenCalledTimes(1);
    expect(lastEmit(emit)).toEqual(["vendor"]);
  });
});

/** Strip CSS comments, so a comment naming a forbidden declaration cannot trip a census. */
function stripCss(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

const pickerCss = stripCss(pickerCssRaw);
const filterBarCss = stripCss(filterBarCssRaw);

/** One rule block, failing BY NAME when the selector is absent (never an empty slice). */
function cssBlock(css: string, selector: string): string {
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared`).toBeGreaterThan(-1);
  return css.slice(start, css.indexOf("}", start));
}

function occurrences(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

/** Render the picker beside a control that is OUTSIDE its root, and open it. */
function renderOpenBesideOutside(hide: readonly string[] = []) {
  render(
    <div>
      <ColumnPicker hide={hide} onChange={vi.fn()} />
      <button type="button" data-testid="outside">
        Outside
      </button>
    </div>,
  );
  fireEvent.click(screen.getByTestId("columns-button"));
  expect(screen.getByTestId("columns-panel")).not.toBeNull();
}

describe("ColumnPicker -- dismissal and focus (APG disclosure)", () => {
  it("mousedown inside keeps it open; mousedown outside closes it", () => {
    renderOpenBesideOutside();
    // Positive control first: a mousedown that lands INSIDE must not close.
    const legend = screen.getByTestId("columns-panel").querySelector("legend");
    expect(legend).not.toBeNull();
    fireEvent.mouseDown(legend as HTMLElement);
    expect(screen.getByTestId("columns-panel")).not.toBeNull();
    fireEvent.mouseDown(document.body);
    expect(screen.getByTestId("column-picker")).not.toBeNull(); // guard
    expect(screen.queryByTestId("columns-panel")).toBeNull();
  });

  it("Escape closes and returns focus to the `Columns` button", async () => {
    renderOpenBesideOutside();
    const vendor = input("columns-option-vendor");
    vendor.focus();
    expect(document.activeElement).toBe(vendor);
    fireEvent.keyDown(vendor, { key: "Escape" });
    expect(screen.getByTestId("column-picker")).not.toBeNull(); // guard
    expect(screen.queryByTestId("columns-panel")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("columns-button")));
  });

  it("focus leaving the root for an outside control closes it", () => {
    renderOpenBesideOutside();
    fireEvent.focusOut(input("columns-option-vendor"), {
      relatedTarget: screen.getByTestId("outside"),
    });
    expect(screen.getByTestId("column-picker")).not.toBeNull(); // guard
    expect(screen.queryByTestId("columns-panel")).toBeNull();
  });

  it("a focusout with no relatedTarget leaves it open (a disabled row's label was clicked)", () => {
    renderOpenBesideOutside();
    fireEvent.focusOut(input("columns-option-vendor"), { relatedTarget: null });
    expect(screen.getByTestId("columns-panel")).not.toBeNull();
  });

  it("registers the document mousedown listener only while open, and removes it", () => {
    const add = vi.spyOn(document, "addEventListener");
    const remove = vi.spyOn(document, "removeEventListener");
    try {
      const mousedowns = (spy: typeof add | typeof remove) =>
        spy.mock.calls.filter((call) => call[0] === "mousedown").length;
      render(<ColumnPicker hide={[]} onChange={vi.fn()} />);
      expect(screen.getByTestId("column-picker")).not.toBeNull(); // guard
      expect(mousedowns(add)).toBe(0);
      fireEvent.click(screen.getByTestId("columns-button"));
      expect(screen.getByTestId("columns-panel")).not.toBeNull();
      expect(mousedowns(add)).toBe(1);
      expect(mousedowns(remove)).toBe(0);
      fireEvent.click(screen.getByTestId("columns-button"));
      expect(screen.queryByTestId("columns-panel")).toBeNull();
      expect(mousedowns(remove)).toBe(1);
    } finally {
      add.mockRestore();
      remove.mockRestore();
    }
  });

  it("`Show all columns` keeps the panel open and moves focus to the first enabled checkbox", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={["vendor", "band"]} onEmit={emit} />);
    await open(user);
    await user.click(screen.getByTestId("columns-show-all"));
    expect(lastEmit(emit)).toEqual([]);
    expect(screen.getByTestId("columns-panel")).not.toBeNull();
    expect(screen.queryByTestId("columns-show-all")).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
    await waitFor(() => expect(document.activeElement).toBe(input("columns-option-vendor")));
  });
});

describe("ColumnPicker.css -- paint and tokens (census on comment-stripped text)", () => {
  it("is non-empty and declares the checkbox rule", () => {
    expect(pickerCss.length).toBeGreaterThan(300);
    expect(pickerCss).toContain(".column-picker__checkbox");
  });

  it("paints no checkbox with the accent, here or in FilterBar.css", () => {
    expect(filterBarCss).toContain("accent-color"); // guard: the census has a subject
    expect(occurrences(pickerCss, "accent-color: var(--color-accent)")).toBe(0);
    expect(occurrences(filterBarCss, "accent-color: var(--color-accent)")).toBe(0);
    expect(cssBlock(pickerCss, ".column-picker__checkbox")).toContain(
      "accent-color: var(--color-ink)",
    );
  });

  it("the panel floats at z-index 2 and is --popover-w wide", () => {
    const panel = cssBlock(pickerCss, ".column-picker__panel");
    expect(panel).toContain("z-index: 2");
    expect(panel).toContain("width: var(--popover-w)");
  });

  it("every var(--x) it uses is declared in tokens.css", () => {
    const names = [...new Set([...pickerCss.matchAll(/var\(--([a-z0-9-]+)\)/g)].map((m) => m[1]))];
    expect(names.length).toBeGreaterThanOrEqual(10);
    const undeclared = names.filter(
      (name) => !new RegExp(`^\\s*--${name}:`, "m").test(tokensCssRaw),
    );
    expect(undeclared).toEqual([]);
  });
});
