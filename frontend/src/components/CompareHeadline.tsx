/**
 * `CompareHeadline` and `RandomizedControl` (D-461, D-464, CMP-02).
 *
 * Two strips, each saying its denominator once, then the quieter randomized line. Every
 * figure and every `of_label` is the served headline value, rendered through `count()` and
 * verbatim; this file adds and sums nothing (D-431). Each status count is an aria-pressed
 * button: activating it sets the status filter, activating the pressed one clears it, and
 * "Show all statuses" is the way back while a filter is set. Copy comes from
 * `format/compare.ts`; pressed state is ink, never a hue.
 */
import type { CompareHeadline as Headline } from "../api/types.ts";
import { count } from "../format/count.ts";
import {
  RANDOMIZED_CAPTION,
  RANDOMIZED_CONTROL,
  RANDOMIZED_GROUP_NAME,
  SHOW_ALL_STATUSES,
  changedClauseParts,
  countButtonName,
  randomizedLine,
  securityExplainedLine,
  statusWord,
  type CompareStatusToken,
  type RandomizedMode,
} from "../format/compare.ts";
import { StatusGlyph } from "./StatusGlyph.tsx";
import "./CompareHeadline.css";

export interface CompareHeadlineProps {
  headline: Headline;
  /** The status token filtering the table, or null. */
  status: string | null;
  randomized: RandomizedMode;
  /** Set the status filter to a token, or clear it with null (the caller resets the page). */
  onStatus: (status: string | null) => void;
  /** A recompute at another radius is in flight: the counts shown are the previous ones (D-491). */
  recomputing?: boolean;
}

type Counted = "persisting" | "changed" | "gone" | "not_re_surveyed" | "new" | "first_observed";

const STRIP_ONE: readonly Counted[] = ["persisting", "changed", "gone", "not_re_surveyed"];
const STRIP_TWO: readonly Counted[] = ["new", "first_observed"];

export function CompareHeadline({
  headline,
  status,
  randomized,
  onStatus,
  recomputing = false,
}: CompareHeadlineProps) {
  const clause = (downgrades: number) => {
    const { figure, tail } = changedClauseParts(downgrades);
    return (
      <span className="compare-headline__clause">
        {"("}
        <span className="compare-headline__clause-figure">{figure}</span>
        {` ${tail})`}
      </span>
    );
  };
  const strip = (tokens: readonly Counted[], testid: string) => {
    const first = headline[tokens[0]];
    return (
      <div className="compare-headline__strip" data-testid={testid}>
        <span className="compare-headline__lead">
          Of <span className="compare-headline__figure">{count(first.of)}</span> {first.of_label}:
        </span>
        <span className="compare-headline__buttons">
          {tokens.map((token) => {
            const figure = headline[token].count;
            const pressed = status === token;
            return (
              <button
                key={token}
                type="button"
                className="compare-headline__btn"
                data-status={token}
                aria-pressed={pressed}
                aria-label={countButtonName(
                  token,
                  figure,
                  pressed,
                  token === "changed" ? headline.changed.downgrades : undefined,
                )}
                onClick={() => onStatus(pressed ? null : token)}
              >
                {token === "persisting" ? null : (
                  <StatusGlyph status={token as CompareStatusToken} />
                )}
                <span className="compare-headline__word">{statusWord(token)}</span>{" "}
                <span className="compare-headline__figure">{count(figure)}</span>
                {token === "changed" ? <>{" "}{clause(headline.changed.downgrades)}</> : null}
              </button>
            );
          })}
          {tokens === STRIP_TWO && status !== null ? (
            <button
              type="button"
              className="compare-headline__btn compare-headline__btn--quiet"
              onClick={() => onStatus(null)}
            >
              {SHOW_ALL_STATUSES}
            </button>
          ) : null}
        </span>
      </div>
    );
  };

  const r = headline.randomized;
  const explained = securityExplainedLine(headline.security_explained.count);
  return (
    <section
      className={`compare-headline${recomputing ? " compare-headline--stale network-table__body--stale" : ""}`}
      data-testid="compare-headline"
      aria-busy={recomputing || undefined}
    >
      {strip(STRIP_ONE, "compare-strip-baseline")}
      {strip(STRIP_TWO, "compare-strip-new")}
      {explained === null ? null : (
        <p className="compare-headline__explained" data-testid="compare-explained-line">
          {explained}
        </p>
      )}
      <p className="compare-headline__randomized" data-testid="compare-randomized-line">
        {randomizedLine(r.count, r.of, r.of_label, randomized)}
      </p>
    </section>
  );
}

export interface RandomizedControlProps {
  value: RandomizedMode;
  onChange: (mode: RandomizedMode) => void;
}

export function RandomizedControl({ value, onChange }: RandomizedControlProps) {
  return (
    <div className="randomized-control">
      <span id="randomized-control-label" className="randomized-control__label">
        {RANDOMIZED_CAPTION}
      </span>
      <div className="randomized-control__group" role="group" aria-label={RANDOMIZED_GROUP_NAME}>
        {RANDOMIZED_CONTROL.map(({ mode, label }) => (
          <button
            key={mode}
            type="button"
            className="randomized-control__btn"
            data-randomized={mode}
            aria-pressed={mode === value}
            onClick={() => {
              if (mode !== value) onChange(mode);
            }}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
