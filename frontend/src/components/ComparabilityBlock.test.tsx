/**
 * ComparabilityBlock collector_differs row (D-578, D-625, D-632): the served field list is
 * named in the sentence; the glyph, the tint and the first-warning-row position are unchanged.
 */

import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, within } from "@testing-library/react";

import type { CompareComparability } from "../api/types.ts";
import { compareKeys, compareSessions } from "../test/fixtures.ts";
import { ComparabilityBlock } from "./ComparabilityBlock.tsx";

afterEach(cleanup);

const TAIL =
  " PMF is compared only where both drives hold a value, and security only by its normalised class. A security difference that one collector's record explains is not compared. Gone and new across collectors can reflect what each collector could hear, not only what changed.";

function show(fields: string[]) {
  const comparability: CompareComparability[] = [
    { kind: "collector_differs", session_keys: [compareKeys[1]], detail: "", fields },
    { kind: "band_differs", session_keys: [compareKeys[2]], detail: "", fields: [] },
  ];
  return render(
    <ComparabilityBlock
      comparability={comparability}
      radiusM={150}
      radiusIsDefault
      sessions={compareSessions}
    />,
  ).container;
}

describe("ComparabilityBlock collector_differs", () => {
  it("names Mobile flag and Kismet type when the server omits pmf", () => {
    const c = show(["mobile", "kismet_type"]);
    const first = c.querySelectorAll("li")[0]!;
    expect(first.textContent).toBe(
      `⚠ref-drive return used a different collector from the baseline. Fields only one collector captures are not compared across them: Mobile flag and Kismet type.${TAIL}`,
    );
  });

  it("names PMF first when the server serves it", () => {
    const c = show(["pmf", "mobile", "kismet_type"]);
    expect(c.querySelectorAll("li")[0]!.textContent).toContain(
      "across them: PMF, Mobile flag and Kismet type.",
    );
  });

  it("keeps the glyph (aria-hidden), the warning-row class and the first position", () => {
    const c = show(["mobile"]);
    const items = c.querySelectorAll("li");
    expect(items).toHaveLength(2);
    expect(items[0]!.className).toBe("compare-comparability__row");
    expect(within(items[0] as HTMLElement).getByText("⚠").getAttribute("aria-hidden")).toBe("true");
    expect(items[1]!.textContent).toContain("captured different bands");
  });
});
