/**
 * `IntegrityBadge` -- UI-SPEC section 4 (D-11, D-20). **Four states, and the order of
 * evaluation is load-bearing.**
 *
 * | # | State       | Condition                                          | Text                        | Glyph |
 * |---|-------------|----------------------------------------------------|-----------------------------|-------|
 * | 1 | No manifest | `by_integrity.no_manifest > 0` OR `verifiable === 0`| `no manifest`              | `⊘`   |
 * | 2 | Mismatch    | `verified < verifiable`                            | `6/7 verified`              | `✕`   |
 * | 3 | Not listed  | `verified === verifiable`, other `by_integrity` key| `7/7 verified · 1 not listed` | `!`  |
 * | 4 | Verified    | `verified === verifiable`, no other key            | `7/7 verified`              | `✓`   |
 *
 * WHY ARM 1 EXISTS AND WHY IT MUST COME FIRST (D-20). Research measured a session with
 * no `.sha256` manifest: `{by_integrity: {}, verified: 0, verifiable: 0, files: 0}`. Run
 * that through arm 4 and it satisfies EVERY condition -- `0 === 0`, no other key -- and
 * the badge renders a green `✓ 0/0 verified`. That is the badge **asserting verification
 * for a session where nothing was verified and nothing could be**, which is D-09's
 * invented-value failure wearing a checkmark. It is the phase's headline honesty defect
 * (T-05-34).
 *
 * WHY ARM 1'S CONDITION IS NOT `verifiable === 0` (CR-01, measured 2026-09-29). The
 * research shape above is the ZERO-SOURCE-FILE case, not the no-manifest case, and the
 * two are not the same payload. A real `prowl ingest` of `fixtures/` with the `.sha256`
 * deleted yields `{by_integrity: {no_manifest: 7}, verified: 0, verifiable: 7, files: 7}`
 * -- `verifiable` is SEVEN. `verifiable === 0` never fired, arm 2 did, and the badge
 * rendered a red `✕ 0/7 verified` accusing seven files of a hash failure that could not
 * have occurred. Arm 1 therefore keys on the engine's own `no_manifest` literal as well,
 * and the fixtures below carry BOTH shapes because both reach the operator.
 *
 * The guard is a SEPARATE, EARLIER ARM and is deliberately NOT folded into arm 4's
 * condition. Those two spellings are behaviourally identical today and are not
 * equivalent over time: as an added clause inside arm 4, a future edit that rewrites
 * arm 4's condition -- to add a state, to simplify it, to "tidy" it -- silently deletes
 * the guard and restores the defect with no test-visible signal that anything was
 * removed. As its own arm it has to be deleted on purpose, and `IntegrityBadge.test.tsx`
 * demonstrates BOTH the deletion and the reordering going red. Ordering is the
 * mechanism here, not a style preference.
 *
 * ARM 1 IS NEUTRAL, NOT WARNING. A missing manifest is a property of the capture -- the
 * operator's collector did not write one -- not a failure of verification. Colouring it
 * amber would accuse the session of a defect it does not have.
 *
 * ARM 1 RENDERS NO RATIO AT ALL. Not `0/0`. A ratio implies a denominator of things that
 * could have been checked, and there were none. This is also what satisfies the Never
 * Hue Alone rule for this badge: `⊘ no manifest` is the only arm whose text contains no
 * `verified`, so the four states are separable by TEXT ALONE with every colour removed.
 *
 * WHAT THIS BADGE CANNOT SEE -- recorded rather than papered over. 05-04 measured a
 * `.meta`-less folder whose `.sha256` lists NINE entries while only eight files exist on
 * disk: `{by_integrity: {verified: 8, not_listed: 1}, verified: 8, verifiable: 8,
 * files: 9}`. `engine/ingest.py:133-146` writes one `source_file` row per file found by
 * globbing the DISK, so the manifest entry with no file behind it produces no row and
 * leaves the tally entirely. The badge renders arm 3 -- `! 8/8 verified · 1 not listed`
 * -- and the unaccounted-for manifest entry is invisible in it. That shape is
 * BYTE-INDISTINGUISHABLE from the ordinary self-not-listing case (`cardNotListed`:
 * verifiable 7, files 8, `not_listed: 1`), where `files - verifiable === 1` for an
 * entirely benign reason. Nothing in `{by_integrity, verified, verifiable, files}`
 * carries the manifest's own entry count, so this component CANNOT honestly detect it
 * from the data it receives, and no heuristic on `files` vs `verifiable` would be doing
 * anything but guessing. Closing it needs a new figure on the wire -- a count of
 * manifest entries with no file behind them -- which is a backend change outside this
 * plan. Flagged for the phase verifier; not invented here.
 */

import type { IntegritySummary } from "../api/types.ts";
import "./IntegrityBadge.css";

/** `--color-*` tone suffix; drives the modifier class only, never the fact. */
type Tone = "neutral" | "danger" | "warning" | "success";

function Badge({
  tone,
  glyph,
  title,
  ratio,
  clause,
}: {
  tone: Tone;
  glyph: string;
  title: string;
  /** Omitted entirely by arm 1 -- see the no-ratio rule above. */
  ratio?: string;
  clause?: string;
}) {
  return (
    <span className={`integrity-badge integrity-badge--${tone}`} title={title}>
      {/* Every glyph is aria-hidden; the fact lives in the adjacent text, so a screen
          reader hears `7/7 verified` and not `check 7/7 verified`. */}
      <span className="integrity-badge__glyph" aria-hidden="true">
        {glyph}
      </span>
      {ratio === undefined ? null : (
        <span className="integrity-badge__ratio">{ratio}</span>
      )}
      <span className="integrity-badge__text">
        {ratio === undefined ? "no manifest" : " verified"}
      </span>
      {clause === undefined ? null : (
        <span className="integrity-badge__clause">{clause}</span>
      )}
    </span>
  );
}

/** `not_listed` -> `not listed`. Any unexpected key falls through the same rule. */
function stateLabel(key: string): string {
  return key.replace(/_/g, " ");
}

export function IntegrityBadge({ integrity }: { integrity: IntegritySummary }) {
  const { verified, verifiable, by_integrity } = integrity;

  // ARM 1 -- no manifest. FIRST, and its own arm. See the doc comment: the measured
  // `0/0` case satisfies arm 4 exactly, so evaluation order is what closes D-20.
  //
  // TWO SHAPES REACH THIS STATE AND BOTH MUST LAND HERE. `verifiable === 0` alone
  // sees only the second of them, which is the defect CR-01 measured:
  //
  //  * `no_manifest` ROWS -- the engine's own literal (`engine/ingest.py:142` writes
  //    `'no_manifest' if not manifest` for EVERY discovered file when the folder
  //    carries no `.sha256`). `BADGE_EXCLUDED_INTEGRITY` in `backend/queries.py:140`
  //    excludes only `not_listed`, so these rows COUNT toward `verifiable`.
  //    MEASURED, by re-ingesting `fixtures/` with the `.sha256` deleted:
  //    `{by_integrity: {no_manifest: 7}, verified: 0, verifiable: 7, files: 7}`.
  //    Under the old `verifiable === 0` gate that fell through to ARM 2 and rendered
  //    a red `✕ 0/7 verified` whose title accused seven files of failing a hash check
  //    against a manifest THAT DOES NOT EXIST. D-20 exists to stop the badge asserting
  //    a verification that never happened; that was it asserting a FAILURE that never
  //    happened, which is the same lie with the sign flipped and strictly worse,
  //    because it accuses the operator's capture of corruption.
  //  * `verifiable === 0` -- no file this session could verify at all. The original
  //    gate, kept: the zero-source-file case (a name-prefix mismatch stages nothing)
  //    still reaches the operator and still must not render `✓ 0/0 verified`.
  //
  // `no_manifest` is ALL-OR-NOTHING per session -- `manifest` is read once per
  // ingest, so either every file is `no_manifest` or none is -- which is what makes
  // `> 0` an exact discriminator rather than a heuristic. Keying on the engine's own
  // vocabulary is D-60: the fact travels verbatim, and a derived count that does not
  // carry it is not a substitute for it.
  const noManifestRows = by_integrity.no_manifest ?? 0;
  if (noManifestRows > 0 || verifiable === 0) {
    return (
      <Badge
        tone="neutral"
        glyph="⊘"
        // The text is identical for both shapes -- UI-SPEC pins it, and text-alone
        // separability from the other three arms is the Never Hue Alone rule. Only
        // the `title` distinguishes them, because they are different facts.
        //
        // "in this session folder" was struck: 05-VERIFICATION recorded that a
        // manifest can be PRESENT in the folder and still not belong to the session
        // by prefix, in which case that wording is false.
        title={
          noManifestRows > 0
            ? "no .sha256 manifest was present for this session, so nothing could be verified"
            : "no file in this session could be verified against a .sha256 manifest"
        }
      />
    );
  }

  // The denominator is `verifiable`, NEVER `files`. `backend/schemas.py`'s
  // `IntegritySummary` docstring is explicit that `verified/files` renders `7/8` for the
  // ref-drive eighth-file case and reads as a file having FAILED verification -- a failure
  // that did not occur (T-03-37). `files` counts every source_file row; `verifiable`
  // counts the ones the manifest actually claimed a hash for.
  const ratio = `${verified}/${verifiable}`;

  // Every `by_integrity` state that is NOT `verified`. Arm 3 fires on ANY of them, not
  // only on `not_listed`: UI-SPEC's arm 4 is worded "and `by_integrity` holds no other
  // key", so a state this phase has not seen must land in the warning arm and be NAMED,
  // rather than being rounded into the clean case because the code only knew one key.
  //
  // HOISTED ABOVE ARM 2 (WR-01). This was computed AFTER arm 2 returned, so a session
  // carrying both a mismatch and an unlisted file -- `{verified: 6, mismatch: 1,
  // not_listed: 1}`, `verified 6 / verifiable 7` -- rendered a bare `✕ 6/7 verified`
  // with the `not listed` fact removed from the badge entirely. D-11 requires the badge
  // to "never round a discrepancy away"; that rounded one INTO another.
  const otherStates = Object.entries(by_integrity).filter(
    ([key, count]) => key !== "verified" && count > 0,
  );

  /** ` · 1 not listed`, or `""` when there is nothing further to name. */
  function clauseFor(states: [string, number][]): string | undefined {
    const text = states
      .map(([key, count]) => ` · ${count} ${stateLabel(key)}`)
      .join("");
    return text === "" ? undefined : text;
  }

  // ARM 2 -- mismatch. The ratio itself differs, so the fact survives with no colour.
  if (verified < verifiable) {
    // `mismatch` is EXCLUDED from arm 2's clause because the ratio already carries it:
    // `6/7 verified · 1 mismatch` states the same fact twice. What the ratio does NOT
    // carry is every other state, so those are appended.
    const mismatched = by_integrity.mismatch ?? 0;
    const alsoPresent = otherStates.filter(([key]) => key !== "mismatch");

    // The title is built from the TALLY, not from `verifiable - verified` (WR-01).
    // That subtraction is the count of all non-verified, non-`not_listed` states, so
    // the old sentence attributed to a hash failure whatever else `by_integrity`
    // happened to hold -- asserting a CAUSE it had not established, in a badge whose
    // entire contract is not doing that.
    const named = alsoPresent
      .map(([key, count]) => `${count} ${stateLabel(key)}`)
      .join(", ");
    const title =
      mismatched > 0
        ? `${mismatched} of ${verifiable} verifiable files did not match the hash recorded in the .sha256 manifest` +
          (named === "" ? "" : `; the session also holds ${named}`)
        : // Reachable when some state other than `mismatch` counts toward `verifiable`
          // -- a state this phase has not seen. Naming what IS known beats asserting a
          // hash failure the tally does not record.
          `${verified} of ${verifiable} verifiable files matched the hash recorded in the .sha256 manifest; none of the remainder is recorded as a mismatch` +
          (named === "" ? "" : `, and the session holds ${named}`);

    return (
      <Badge
        tone="danger"
        glyph="✕"
        ratio={ratio}
        clause={clauseFor(alsoPresent)}
        title={title}
      />
    );
  }

  // ARM 3 -- not listed (or any other non-verified state).
  if (verified === verifiable && otherStates.length > 0) {
    const clause = clauseFor(otherStates);
    return (
      <Badge
        tone="warning"
        glyph="!"
        ratio={ratio}
        clause={clause}
        title="every file the .sha256 manifest listed verified, but the session contains files the manifest does not account for"
      />
    );
  }

  // ARM 4 -- fully verified. The `else`, reached only when `verified === verifiable` and
  // `by_integrity` holds no other key, because arms 1-3 have removed every other case.
  return (
    <Badge
      tone="success"
      glyph="✓"
      ratio={ratio}
      title={`all ${verifiable} files listed in the .sha256 manifest matched their recorded hash`}
    />
  );
}
