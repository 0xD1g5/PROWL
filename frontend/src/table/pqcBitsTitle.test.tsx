/**
 * The network table's PQ bits cell title escapes capture text exactly once.
 *
 * Folded todo O1 (2026-10-18-pqc-capture-text-outside-the-panel) on top of quick task
 * 261018-px9. The title of an unclassified row quotes the offered ciphers (CSV
 * `cipher_raw`, or the beacon's `pairwise_selectors`); both are capture text, so a bidi
 * override planted there must reach the title as the escape, once, never as the live
 * character and never double-escaped.
 *
 * The hostile character is built with String.fromCodePoint(0x202e); it is never typed.
 * The control (pqcBitsTitle.control.test.tsx) replaces escapeCapture with the identity and
 * shows the same assertions failing, so they are known able to fail.
 */
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { CellContext, ColumnDef } from "@tanstack/react-table";
import type { ReactNode } from "react";

import { networkColumns } from "./columns.tsx";
import type { NetworkRow } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import { rowNamed, pqcOf } from "../test/fixtures.ts";
import { hasLiveCaptureChar } from "../test/captureAssertions.ts";

const RLO = String.fromCodePoint(0x202e);
const BS = String.fromCharCode(92);
const ESC = escapeCapture(RLO);

function pqcBitsTitleOf(row: NetworkRow): string {
  const column = networkColumns.find((c) => c.id === "pqc_bits") as ColumnDef<NetworkRow>;
  const template = column.cell as (ctx: unknown) => ReactNode;
  const { container } = render(
    <div>{template({ row: { original: row } } as unknown as CellContext<NetworkRow, unknown>)}</div>,
  );
  const titled = container.querySelector("[title]");
  expect(titled).not.toBeNull();
  return (titled as Element).getAttribute("title") ?? "";
}

function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

function csvRow(): NetworkRow {
  return {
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
  };
}

function beaconRow(): NetworkRow {
  return {
    ...rowNamed,
    pqc: pqcOf({
      bucket: "unknown",
      bits: null,
      bits_exact: null,
      nist: null,
      source: "beacon_ie",
      cause: "akm_not_captured",
      pairwise_selectors: ["00-0F-AC:4" + RLO],
    }),
  };
}

function assertEscapedOnce(title: string): void {
  expect(ESC).toBe(BS + "u202e");
  expect(count(title, ESC)).toBe(1);
  expect(title.includes(RLO)).toBe(false);
  expect(hasLiveCaptureChar(title)).toBe(false);
  // no double escape: the escape's own backslash is not escaped again
  expect(title.includes(BS + BS + "u202e")).toBe(false);
}

describe("pqc_bits title escapes capture text once", () => {
  it("CSV basis: cipher_raw", () => {
    assertEscapedOnce(pqcBitsTitleOf(csvRow()));
  });

  it("beacon basis: pairwise_selectors", () => {
    assertEscapedOnce(pqcBitsTitleOf(beaconRow()));
  });
});
