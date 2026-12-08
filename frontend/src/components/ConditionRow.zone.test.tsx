/**
 * Review WR-06: the time hint's offset is the offset of the VALUE SHOWN (UI-SPEC § 8), not
 * of now. This file does not mock `queryTime.ts` (ConditionRow.test.tsx does), so the real
 * `zoneLabel` runs under a zone with DST, where January and July differ by an hour.
 */

import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { ConditionRow } from "./ConditionRow.tsx";
import type { FieldSpecView } from "./ConditionRow.tsx";
import { underTz } from "../test/tz.ts";

const FIELDS: FieldSpecView[] = [
  { key: "first_seen", type: "time", ops: ["before", "after", "between"], values: null },
];

function hintFor(op: string, value: string | [string, string]): string {
  return underTz("America/New_York", () => {
    const view = render(
      <ConditionRow
        groupIndex={0}
        index={0}
        connector="where"
        condition={{ field: "first_seen", op, value }}
        fields={FIELDS}
        onChange={() => undefined}
      />,
    );
    const text = screen.getByText(/^Times are in your browser's time zone/).textContent ?? "";
    view.unmount();
    return text;
  });
}

describe("ConditionRow time hint offset (review WR-06)", () => {
  it("is the offset of a winter value", () => {
    expect(hintFor("before", "2025-01-16T19:42")).toMatch(/\(UTC-05:00\)\.$/);
  });

  it("is the offset of a summer value", () => {
    expect(hintFor("before", "2025-07-16T19:42")).toMatch(/\(UTC-04:00\)\.$/);
  });

  it("is the offset of the first value of a pair", () => {
    expect(hintFor("between", ["2025-01-16T19:42", "2025-07-16T19:42"])).toMatch(
      /\(UTC-05:00\)\.$/,
    );
  });
});
