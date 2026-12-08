/**
 * A committed positive control for the test harness itself.
 *
 * This is not a placeholder and it is not a one-time manual flip. STATE.md records this
 * project's recurring finding, hit and caught four times in Phase 4: a check can run,
 * return success, and have examined nothing. A brand-new test runner is exactly that
 * risk, and Pitfall 10 measured that `make test` -- `pytest` plus `ruff` -- will NOT
 * notice a broken or silent frontend suite. Nothing else in this repository gates it.
 *
 * So the two properties a runner must have are asserted here as tests, permanently:
 * that the jsdom environment really took effect, and that the runner can actually
 * report a failing assertion.
 */
import { describe, expect, it } from "vitest";

import {
  cardNoManifest,
  cardNoMeta,
  cardNoSourceFiles,
  cardNoTrack,
  pageOf,
  rowAbsentEssid,
  rowAbsentEssidHidden,
  rowBlankHidden,
  rowBlankNotHidden,
  rowEssidScriptPayload,
  rowLiteralHiddenName,
  rowNamed,
  rowNamedHidden,
  rowNullBand,
  rowNullChannel,
  rowNullPower,
  rowNullSecurity,
  rowNullVendor,
  rowSelf,
  rowWpa3,
} from "./fixtures";

describe("vitest harness", () => {
  it("runs in a jsdom environment", () => {
    // Under `environment: "node"` there is no `document` and no `window`, and these
    // lines throw a ReferenceError rather than failing an assertion. That is the
    // point: this test cannot pass unless vite.config.ts's `environment: "jsdom"`
    // actually took effect.
    expect(document.body).toBeDefined();
    expect(document.body.tagName).toBe("BODY");
    expect(window.location.href).toBeDefined();
  });

  /**
   * THE GUARD. An inverted assertion -- asserting that 1 is NOT 2 -- cannot fail, and
   * therefore proves nothing whatsoever about the runner. The failure-expecting form
   * used below inverts the RESULT instead of the assertion: this test passes only if
   * its body genuinely throws a failed assertion. If a later vite.config.ts edit silently
   * disabled the runner, stubbed `expect`, or made assertions no-ops, this test would
   * stop failing internally and vitest would report it as a FAILURE -- which is the
   * alarm. That makes "this runner can report failure" an enforced, committed property
   * rather than a paragraph in a SUMMARY.
   */
  it.fails("the runner reports a failing assertion", () => {
    expect(1).toBe(2);
  });
});

describe("shared fixtures", () => {
  // The fixtures are imported and asserted here, rather than only being exported, so
  // that a typo or a bad edit in fixtures.ts surfaces in Wave 0 instead of as a
  // confusing failure inside a Wave 1 component test that is actually fine.
  //
  // That reasoning is sharper still for the NetworkRow set below: TEN of those fifteen
  // fixtures represent branches with ZERO rows on the ref-drive capture, spanning NINE
  // distinct branches, so nothing downstream can cross-check them against real data.
  // This file is the only place a typo in them can be caught cheaply, and a wrong
  // fixture there would make a Wave 2 or Wave 3 component test fail (or, worse, pass)
  // for a reason that has nothing to do with the component under test.
  it("carries the honesty cases the phase's contract depends on", () => {
    // D-09 / D-19: unknown, never a measured-false zero.
    expect(cardNoMeta.airodump_restarts).toBeNull();
    expect(cardNoMeta.gps_gaps).toBeNull();
    expect(cardNoMeta.local_start).toBeNull();
    expect(cardNoMeta.duration_s).toBeNull();
    // D-21: the engine writes this literal, so `collector` is never null.
    expect(cardNoMeta.collector).toBe("legacy airodump");

    // D-12: no track is a different fact from nothing located.
    expect(cardNoTrack.has_track).toBe(false);
    expect(cardNoTrack.positioning.has_track).toBe(false);
    expect(cardNoTrack.positioning.percent_located).toBe(0.0);
    expect(cardNoTrack.positioning.located).toBe(0);

    // D-20: the case that renders a green "0/0 verified" if the fourth arm is missing.
    expect(cardNoSourceFiles.integrity.verifiable).toBe(0);
    expect(cardNoSourceFiles.integrity.verified).toBe(0);
    expect(Object.keys(cardNoSourceFiles.integrity.by_integrity)).toHaveLength(
      0,
    );

    // CR-01: the REAL no-manifest payload, which `verifiable === 0` cannot see. The
    // `no_manifest` rows count toward `verifiable`, so this fixture's denominator is
    // non-zero and arm 1 must be reached by the engine's literal instead.
    expect(cardNoManifest.integrity.by_integrity.no_manifest).toBe(7);
    expect(cardNoManifest.integrity.verifiable).toBe(7);
    expect(cardNoManifest.integrity.verified).toBe(0);
  });

  // ---------------------------------------------------------------------------
  // NETWORK ROWS. One assertion per fixture that it carries the property its NAME
  // claims. A fixture whose name lies is worse than no fixture: it makes a green
  // component test evidence for a branch that was never exercised.
  // ---------------------------------------------------------------------------

  it("gives each NetworkRow fixture the property its name claims", () => {
    // D-83, the three essid wire states. `null`, `""` and a real name are three
    // different facts and the fixtures must keep them apart.
    expect(rowNamed.essid).toBe("ref-drive Guest");
    expect(rowNamed.hidden).toBe(false);

    expect(rowNamedHidden.essid).not.toBe("");
    expect(rowNamedHidden.essid).not.toBeNull();
    expect(typeof rowNamedHidden.essid).toBe("string");
    expect(rowNamedHidden.hidden).toBe(true);

    expect(rowBlankHidden.essid).toBe("");
    expect(rowBlankHidden.hidden).toBe(true);

    expect(rowBlankNotHidden.essid).toBe("");
    expect(rowBlankNotHidden.hidden).toBe(false);

    expect(rowAbsentEssid.essid).toBeNull();
    expect(rowAbsentEssid.hidden).toBe(false);

    expect(rowAbsentEssidHidden.essid).toBeNull();
    expect(rowAbsentEssidHidden.hidden).toBe(true);

    // D-67's disambiguation case: a real name that happens to be the placeholder text.
    // `hidden` is false, which is what makes it distinguishable from rowBlankHidden.
    expect(rowLiteralHiddenName.essid).toBe("<hidden>");
    expect(rowLiteralHiddenName.hidden).toBe(false);

    // D-87: the green arm, and the null that must NOT become a ninth chip.
    expect(rowWpa3.security_class).toBe("wpa3");
    expect(rowNullSecurity.security_class).toBeNull();

    // D-85 / D-84: the three unknown-value columns.
    expect(rowNullPower.best_power).toBeNull();
    expect(rowNullChannel.channel).toBeNull();
    expect(rowNullVendor.vendor).toBeNull();

    // `band: null` is a legal wire state the capture never produces. The paired
    // assertion on rowNamed gives the null claim a live subject: it proves the field is
    // populated on the base row, so `toBeNull()` here is a real difference rather than a
    // fixture set in which `band` is simply never set at all.
    expect(rowNullBand.band).toBeNull();
    expect(rowNamed.band).toBe("2.4");
    expect(rowNamed.band).not.toBe("");

    // D-86: the self tag says what the row IS, independent of the toggle.
    expect(rowSelf.is_self).toBe(true);
    expect(rowNamed.is_self).toBe(false);

    // T-06-04 / S-1: ref-drive holds zero ESSIDs containing angle brackets, so this fixture
    // is the only subject the escaping assertion in 06-09 can have.
    expect(rowEssidScriptPayload.essid).toContain("<");
    expect(rowEssidScriptPayload.essid).toContain(">");
    expect(rowEssidScriptPayload.essid).toBe("<img src=x onerror=alert(1)>");
  });

  /**
   * D-83 has SIX renderings and they must be six DISTINCT `(essid, hidden)` pairs.
   *
   * The per-field assertions above cannot catch a copy-paste that made two fixtures
   * identical -- each would still satisfy its own field check while two supposedly
   * different branches silently became the same one, and every downstream test of the
   * collapsed branch would then pass while examining a branch it was not aiming at.
   * Asserting the SET SIZE is what catches that, and it is the reason this assertion
   * exists separately rather than as one more `expect` above.
   */
  it("keeps D-83's six (essid, hidden) renderings distinct", () => {
    const six = [
      rowNamed,
      rowNamedHidden,
      rowBlankHidden,
      rowBlankNotHidden,
      rowAbsentEssid,
      rowAbsentEssidHidden,
    ];
    const pairs = new Set(
      six.map((r) => JSON.stringify([r.essid, r.hidden])),
    );
    expect(pairs.size).toBe(6);
  });

  /**
   * R-2's fourth zero surface: an offset past the end of a NON-EMPTY filter returns no
   * rows while `total` still reports what the filter matched. `pageOf` takes `total`
   * with no default precisely so this shape can be stated; a `total` defaulted to
   * `rows.length` would make it unconstructible and the empty-state copy would have no
   * way to tell "nothing matched" from "you have paged past the end".
   */
  it("can construct a past-the-end page whose total is non-zero", () => {
    const page = pageOf([], { total: 1254, limit: 50, offset: 3750 });
    expect(page.rows).toHaveLength(0);
    expect(page.total).toBe(1254);
    expect(page.limit).toBe(50);
    expect(page.offset).toBe(3750);
  });
});
