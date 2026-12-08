/**
 * V-13 and the rest of the IntegrityBadge arm coverage (D-11, D-20, UI-SPEC section 4).
 *
 * ON ASSERTION DISCRIMINATION. Seventeen instances of "a check that ran, returned
 * success, and examined nothing" have been caught in this phase, and a DOM assertion on
 * a string that also appears in the component's OTHER states is exactly that failure in
 * a new costume. Each assertion below therefore names a string unique to the arm it
 * claims, and where a string is NOT unique -- `7/7 verified` is a prefix of BOTH arm 3's
 * and arm 4's text -- the test carries a second assertion that separates them.
 *
 * The assertions read `container.textContent`, deliberately, not `innerHTML`. Arm 1's
 * `title` ends with the words "nothing could be verified", so an innerHTML-based absence
 * assertion on the substring `verified` would fail for a reason that has nothing to do
 * with the defect D-20 fixes. What must contain no `verified` is the text the operator
 * READS.
 */

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { IntegrityBadge } from "./IntegrityBadge.tsx";
import {
  cardHappy,
  cardMismatch,
  cardNoManifest,
  cardNoSourceFiles,
  cardNotListed,
} from "../test/fixtures.ts";
import type { IntegritySummary } from "../api/types.ts";

function renderBadge(integrity: IntegritySummary) {
  const { container } = render(<IntegrityBadge integrity={integrity} />);
  const badge = container.querySelector(".integrity-badge");
  if (badge === null) {
    throw new Error("IntegrityBadge rendered no .integrity-badge element");
  }
  return { badge, text: badge.textContent ?? "" };
}

describe("IntegrityBadge", () => {
  /**
   * V-13's shared body. Arm 1 has TWO reachable input shapes (CR-01) and the row is
   * only non-vacuous if it is driven by both, so the assertions live here and the two
   * cases below supply the payload rather than the assertions being written once
   * against whichever shape happened to be in the fixture file.
   */
  function expectArmOne(integrity: IntegritySummary, expectedTitle: string) {
    const { badge, text } = renderBadge(integrity);

    // Presence: the copy is unique to arm 1 -- no other arm's text contains it.
    expect(text).toContain("no manifest");

    // ABSENCE -- the assertion that matters. `no manifest` is the only integrity text
    // with no `verified` in it, which is what makes arm 1 distinguishable from the other
    // three by TEXT ALONE, with no colour (the Never Hue Alone rule). Removing arm 1, or
    // moving it below arm 4, makes this line fail.
    expect(text).not.toContain("verified");

    // Arm 1 renders NO RATIO AT ALL -- not `0/0`, and not the `0/7` the no-manifest
    // payload produced before CR-01 was fixed. A ratio implies a denominator of things
    // that could have been checked, and there were none.
    expect(text).not.toContain("0/0");
    expect(text).not.toMatch(/\d+\s*\/\s*\d+/);

    // Neutral, not warning, and above all NOT DANGER: a missing manifest is a property
    // of the capture, not a failure of verification. Amber would accuse the session of a
    // defect it does not have; red would accuse it of corruption it does not have.
    expect(badge.className).toContain("integrity-badge--neutral");
    expect(badge.className).not.toContain("integrity-badge--warning");
    expect(badge.className).not.toContain("integrity-badge--danger");
    expect(badge.getAttribute("title")).toBe(expectedTitle);
  }

  it("V-13: arm 1 -- the REAL no-manifest payload (no_manifest rows, verifiable 7)", () => {
    // MEASURED by re-ingesting `fixtures/` with the `.sha256` deleted. This is the shape
    // the ingest path actually emits for a manifest-less session, and `verifiable` is
    // SEVEN -- so the old `verifiable === 0` gate never saw it, arm 2 fired, and the card
    // rendered a red `✕ 0/7 verified` accusing seven files of a hash failure against a
    // manifest that does not exist (CR-01).
    expect(cardNoManifest.integrity).toEqual({
      by_integrity: { no_manifest: 7 },
      verified: 0,
      verifiable: 7,
      files: 7,
    });
    // Guard the guard: if this ever became 0 the row would silently collapse back into
    // the zero-source-file case below and stop measuring the defect it exists for.
    expect(cardNoManifest.integrity.verifiable).toBeGreaterThan(0);

    expectArmOne(
      cardNoManifest.integrity,
      "no .sha256 manifest was present for this session, so nothing could be verified",
    );
  });

  it("V-13: arm 1 -- the zero-source-file payload still never claims verification", () => {
    // The shape research measured, reached via a name-prefix mismatch rather than via an
    // absent manifest. Run through the green arm it satisfies every condition
    // (0 == 0, no other key), which is the original reason arm 1 exists and is first.
    expect(cardNoSourceFiles.integrity).toEqual({
      by_integrity: {},
      verified: 0,
      verifiable: 0,
      files: 0,
    });

    expectArmOne(
      cardNoSourceFiles.integrity,
      "no file in this session could be verified against a .sha256 manifest",
    );
  });

  it("arm 2 -- a mismatch renders the danger ratio, and the ratio itself carries the fact", () => {
    const { badge, text } = renderBadge(cardMismatch.integrity);
    // `6/7` is produced by no other fixture in this file, so this string is unique to
    // the arm under test.
    expect(text).toContain("6/7 verified");
    expect(badge.className).toContain("integrity-badge--danger");
  });

  it("arm 3 -- not listed keeps the clean ratio and adds a clause, never rounding it away", () => {
    const { badge, text } = renderBadge(cardNotListed.integrity);
    // `1 not listed` is unique to arm 3.
    expect(text).toContain("7/7 verified · 1 not listed");
    expect(badge.className).toContain("integrity-badge--warning");
  });

  it("arm 4 -- fully verified, and separated from arm 3 by more than a shared prefix", () => {
    const { badge, text } = renderBadge(cardHappy.integrity);
    expect(text).toContain("7/7 verified");
    // `7/7 verified` alone does NOT discriminate: it is a prefix of arm 3's text too.
    // These two lines are what make this test about arm 4 rather than about either arm.
    expect(text).not.toContain("not listed");
    expect(badge.className).toContain("integrity-badge--success");
  });

  it("WR-01: arm 2 keeps the `not listed` clause on a MIXED tally", () => {
    // A session carrying BOTH a mismatch and an unlisted file. `otherStates` used to be
    // computed after arm 2 returned, so this rendered a bare `✕ 6/7 verified` and the
    // `not listed` fact was removed from the badge entirely -- D-11 requires the badge
    // to "never round a discrepancy away", and that rounded one INTO another.
    const { badge, text } = renderBadge({
      by_integrity: { verified: 6, mismatch: 1, not_listed: 1 },
      verified: 6,
      verifiable: 7,
      files: 8,
    });

    expect(badge.className).toContain("integrity-badge--danger");
    expect(text).toContain("6/7 verified");
    // THE ASSERTION THAT MATTERS: the second discrepancy survives.
    expect(text).toContain("1 not listed");
    // ...and the ratio is not restated as a clause, which would say it twice.
    expect(text).not.toContain("1 mismatch");
  });

  it("WR-01: arm 2's title counts MISMATCHES, not every non-verified file", () => {
    const { badge } = renderBadge({
      by_integrity: { verified: 6, mismatch: 1, not_listed: 1 },
      verified: 6,
      verifiable: 7,
      files: 8,
    });
    const title = badge.getAttribute("title") ?? "";

    // `verifiable - verified` is 1 here too, so a count alone cannot discriminate.
    // What does: the sentence must attribute the hash failure to the `mismatch` tally
    // and must NOT silently fold the unlisted file into it.
    expect(title).toContain(
      "1 of 7 verifiable files did not match the hash recorded in the .sha256 manifest",
    );
    expect(title).toContain("1 not listed");

    // The discriminating case: a tally where `verifiable - verified` and the mismatch
    // count DIFFER. Two mismatches, one verified, one unknown state counting toward
    // verifiable. The old subtraction would have said "3 of 4"; only the tally says 2.
    const { badge: other } = renderBadge({
      by_integrity: { verified: 1, mismatch: 2, quarantined: 1 },
      verified: 1,
      verifiable: 4,
      files: 4,
    });
    const otherTitle = other.getAttribute("title") ?? "";
    expect(otherTitle).toContain("2 of 4 verifiable files did not match the hash");
    expect(otherTitle).not.toContain("3 of 4");
    // The unknown state is NAMED rather than absorbed into the hash-failure claim.
    expect(otherTitle).toContain("1 quarantined");
  });

  it("the denominator is `verifiable`, never `files`", () => {
    // cardNotListed is the eighth-file case: verifiable 7, files 8. `verified/files`
    // renders `7/8`, which reads as a file having FAILED verification -- a failure that
    // did not occur. `backend/schemas.py::IntegritySummary`'s docstring is explicit
    // about this.
    expect(cardNotListed.integrity.files).toBe(8);
    expect(cardNotListed.integrity.verifiable).toBe(7);

    const { text } = renderBadge(cardNotListed.integrity);
    expect(text).toContain("7/7");
    expect(text).not.toContain("7/8");
  });
});
