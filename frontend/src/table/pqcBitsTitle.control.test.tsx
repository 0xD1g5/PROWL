/**
 * Control for pqcBitsTitle.test.tsx (folded todo O1): with escapeCapture mocked to the
 * identity, the same render carries a live U+202E, so the main assertions are known able
 * to fail. No source file is edited. The character is built with String.fromCodePoint.
 */
import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import type { CellContext, ColumnDef } from "@tanstack/react-table";
import type { ReactNode } from "react";

vi.mock("../format/captureText.ts", () => ({
  escapeCapture: (s: string) => s,
}));

import { networkColumns } from "./columns.tsx";
import type { NetworkRow } from "../api/types.ts";
import { rowNamed, pqcOf } from "../test/fixtures.ts";
import { hasLiveCaptureChar } from "../test/captureAssertions.ts";

const RLO = String.fromCodePoint(0x202e);

function titleOf(row: NetworkRow): string {
  const column = networkColumns.find((c) => c.id === "pqc_bits") as ColumnDef<NetworkRow>;
  const template = column.cell as (ctx: unknown) => ReactNode;
  const { container } = render(
    <div>{template({ row: { original: row } } as unknown as CellContext<NetworkRow, unknown>)}</div>,
  );
  return (container.querySelector("[title]") as Element).getAttribute("title") ?? "";
}

describe("control: identity escapeCapture leaks the bidi override", () => {
  it("CSV basis title holds a live U+202E", () => {
    const title = titleOf({
      ...rowNamed,
      pqc: pqcOf({
        bucket: "unknown",
        bits: null,
        bits_exact: null,
        nist: null,
        source: "csv",
        cause: "akm_not_captured",
        cipher_raw: "CCMP" + RLO + "x",
        pairwise_selectors: null,
      }),
    });
    expect(title.includes(RLO)).toBe(true);
    expect(hasLiveCaptureChar(title)).toBe(true);
  });
});
