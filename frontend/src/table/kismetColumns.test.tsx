/**
 * The Collector and Kismet type network-table columns (24-UI-SPEC section 8, D-581,
 * KIS-02; T-24-48, T-24-49).
 *
 * - Collector reads `airodump` or `Kismet` as plain text; a null kind is an absence with
 *   its cause.
 * - Kismet type renders the stored type through `CaptureText` on a Kismet row, reads the
 *   locked `n/a (not captured by airodump)` sentence on an airodump row (never blank,
 *   never the unknown dash), and is an absence with its cause on a Kismet row with no type.
 * - Both columns size from their own Phase 24 tokens.
 *
 * Every control or bidi character here is built with `String.fromCodePoint`; none is typed.
 */

import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { CellContext, ColumnDef } from "@tanstack/react-table";

import { networkColumns } from "./columns.tsx";
import type { NetworkRow } from "../api/types.ts";
import tokensCss from "../styles/tokens.css?raw";
import networkTableCss from "../routes/NetworkTable.css?raw";
import { nativeNetworkRow, notLocatedKismetRow, rowNamed } from "../test/fixtures.ts";

const NA_TEXT = "n/a (not captured by airodump)";
const NA_TITLE = "airodump does not record a Kismet device type.";
const NO_TYPE_TITLE = "Kismet recorded no device type for this network";
const NO_COLLECTOR_TITLE = "no collector kind recorded for this session";

function columnById(id: string): ColumnDef<NetworkRow> {
  const found = networkColumns.find((column) => column.id === id);
  if (found === undefined) throw new Error(`no column with id ${id}`);
  return found;
}

function cellOf(id: string, row: NetworkRow): ReactNode {
  const template = columnById(id).cell;
  if (typeof template !== "function") throw new Error(`column ${id} has no cell renderer`);
  return template({ row: { original: row } } as unknown as CellContext<NetworkRow, unknown>);
}

/** The single element the cell renderer produced, asserted present. */
function renderCellNode(id: string, row: NetworkRow): HTMLElement {
  const { container } = render(<div data-col={id}>{cellOf(id, row)}</div>);
  const wrapper = container.querySelector<HTMLElement>("[data-col]");
  expect(wrapper).not.toBeNull();
  const node = (wrapper as HTMLElement).firstElementChild;
  expect(node).not.toBeNull();
  return node as HTMLElement;
}

describe("the Collector and Kismet type column definitions (D-581)", () => {
  it("declares both columns with their locked headers, own width tokens and left alignment", () => {
    const collector = columnById("collector");
    const kismetType = columnById("kismet_type");
    expect(collector.header).toBe("Collector");
    expect(kismetType.header).toBe("Kismet type");
    expect(collector.meta).toEqual({
      widthVar: "--table-col-collector",
      widthMode: "fixed",
      align: "left",
    });
    expect(kismetType.meta).toEqual({
      widthVar: "--table-col-kismet-type",
      widthMode: "fixed",
      align: "left",
    });
  });

  it("places both after State and before Power, so Power stays last (operator 2026-10-17, D-100)", () => {
    const ids = networkColumns.map((column) => column.id);
    expect(ids.slice(-5)).toEqual(["state", "collector", "kismet_type", "mobile", "best_power"]);
  });

  it("leaves both sortable (server-side keys from plan 24-10)", () => {
    for (const id of ["collector", "kismet_type"]) {
      expect(columnById(id).enableSorting, id).not.toBe(false);
    }
  });
});

describe("the Collector cell", () => {
  it("reads Kismet on a Kismet row and airodump on an airodump row, as plain text", () => {
    const kismet = renderCellNode("collector", nativeNetworkRow);
    expect(kismet.textContent).toBe("Kismet");
    expect(kismet.className).toBe("network-cell");
    const airodump = renderCellNode("collector", rowNamed);
    expect(airodump.textContent).toBe("airodump");
    expect(airodump.querySelector("span.unknown")).toBeNull();
  });

  it("renders UnknownValue with its cause when the collector kind is null", () => {
    const node = renderCellNode("collector", { ...rowNamed, collector_kind: null });
    expect(node.className).toBe("unknown");
    expect(node.getAttribute("title")).toBe(NO_COLLECTOR_TITLE);
  });
});

describe("the Kismet type cell", () => {
  it("renders a Kismet row's stored type verbatim through CaptureText", () => {
    const node = renderCellNode("kismet_type", notLocatedKismetRow);
    expect(node.textContent).toBe("Wi-Fi Ad-Hoc");
    expect(node.querySelector("bdi.capture-text")).not.toBeNull();
    expect(node.querySelector("span.unknown")).toBeNull();
  });

  it("escapes a bidi override in a Kismet type (T-24-48)", () => {
    const rlo = String.fromCodePoint(0x202e);
    const node = renderCellNode("kismet_type", {
      ...nativeNetworkRow,
      kismet_type: `Wi-Fi ${rlo}PA`,
    });
    const bdi = node.querySelector("bdi.capture-text");
    expect(bdi).not.toBeNull();
    // Live subject first: the cell rendered the type around a visible escape token.
    expect(node.textContent).toContain("Wi-Fi ");
    expect(node.querySelectorAll(".capture-text__esc").length).toBe(1);
    expect(node.textContent).not.toContain(rlo);
  });

  it("reads the locked n/a sentence on an airodump row, muted, never the unknown dash (T-24-49)", () => {
    const node = renderCellNode("kismet_type", rowNamed);
    expect(node.textContent).toBe(NA_TEXT);
    expect(node.getAttribute("data-not-captured")).toBe("airodump");
    expect(node.getAttribute("title")).toBe(NA_TITLE);
    expect(node.className).toBe("network-cell network-cell--not-captured");
    expect(node.querySelector("span.unknown")).toBeNull();
    expect(node.className).not.toContain("unknown");
  });

  it("renders UnknownValue with its own cause on a Kismet row with no stored type", () => {
    const node = renderCellNode("kismet_type", { ...nativeNetworkRow, kismet_type: null });
    expect(node.className).toBe("unknown");
    expect(node.getAttribute("title")).toBe(NO_TYPE_TITLE);
  });
});

describe("Phase 24 sizing tokens and the not-captured style", () => {
  it("declares both tokens once, inside a fenced Phase 24 section, and no colour token there", () => {
    const fence = tokensCss.indexOf("Phase 24 collector columns");
    expect(fence).toBeGreaterThan(-1);
    const section = tokensCss.slice(fence);
    const stripped = tokensCss.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const decl of ["--table-col-collector: 120px;", "--table-col-kismet-type: 240px;"]) {
      expect(stripped.split(decl).length - 1, decl).toBe(1);
      expect(section, decl).toContain(decl);
    }
    expect(section.replace(/\/\*[\s\S]*?\*\//g, "")).not.toMatch(/--color-/);
  });

  it("styles the n/a cell as muted upright sans", () => {
    const rule = /\.network-cell--not-captured\s*\{([^}]*)\}/.exec(networkTableCss);
    expect(rule).not.toBeNull();
    const body = (rule as RegExpExecArray)[1];
    expect(body).toContain("color: var(--color-ink-muted);");
    expect(body).toContain("font-style: normal;");
    expect(body).toContain("font-family: var(--font-sans);");
  });
});
