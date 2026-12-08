/**
 * `PostureCard` -- the ONE component that lays out every posture card (Phase 07.4,
 * PQC-04 / PQC-05; 07.4-UI-SPEC § Card anatomy, § Accessibility).
 *
 * R-07.4-2: all nine cards (eight exposure cards and the captured card) render here. This
 * file is layout only; what differs between cards is data and copy, and that lives in
 * `format/posture.ts`'s builders. It renders, in order, only what the `CardView` holds:
 * title, denominator sentence, optional context line, optional stats, optional composite
 * bar, the table, notes -- or, for a not-parsed card, the not-parsed paragraph instead of
 * stats, bar and table (D-194: `not parsed` is never a zero).
 *
 * D-197: CSS bars, no chart library. The composite bar and every row-bar cell are
 * `aria-hidden`; every figure a bar draws is also in the table as text. A segment's
 * `flex-grow` and a fill's `width` are served figures used as layout weights; no number
 * is displayed from them (D-193).
 *
 * D-198 / T-06-24: a tone NAME from the view never becomes a class directly. Composite
 * segments resolve their bucket through `PqcChip`'s exported `PQC_TONE` (the single
 * palette source); every tone then resolves to a class through the fixed `FILL_CLASS`
 * table below, both via `Object.hasOwn`, so `__proto__` or any unrecognised string gets
 * no fill at all. Every wire string (vendor names, state names, titles) is a React text
 * node or an attribute value: no raw-HTML prop anywhere.
 */

import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CardView, CellView, RowView } from "../format/posture.ts";
import type { TrackStatesLineView } from "../format/geo.ts";
import { PQC_TONE, PqcChip } from "./PqcChip.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
import "./PostureCard.css";

/** Tone name -> fill class. The ONLY place a fill class is chosen. */
const FILL_CLASS: Record<string, string> = {
  danger: "posture-fill--danger",
  warning: "posture-fill--warning",
  outline: "posture-fill--outline",
  success: "posture-fill--success",
  neutral: "posture-fill--neutral",
  "ink-muted": "posture-fill--ink-muted",
};

/** The nine card keys (backend `posture.CARD_ORDER` plus the captured card). */
const CARD_KEYS: ReadonlySet<string> = new Set([
  "buckets",
  "key_establishment",
  "downgrade",
  "legacy_ciphers",
  "broken",
  "vendors",
  "pmf",
  "states",
  "captured",
]);

function fillClass(tone: string): string | null {
  return Object.hasOwn(FILL_CLASS, tone) ? FILL_CLASS[tone] : null;
}

/** A bucket segment's tone: the chip's palette first, the view's tone name otherwise. */
function segmentTone(bucket: string, tone: string): string {
  return Object.hasOwn(PQC_TONE, bucket) ? PQC_TONE[bucket] : tone;
}

/** One cell's content (not its `<td>`). */
function CellContent({ cell }: { cell: CellView }) {
  switch (cell.kind) {
    case "unknown":
      return <UnknownValue title={cell.title ?? "the server returned no figure for this cell"} />;
    case "lt":
      return (
        <span title={cell.title}>
          <span aria-hidden="true">{cell.visible}</span>
          <span className="visually-hidden">{cell.spoken ?? "less than 0.1 percent"}</span>
        </span>
      );
    case "na":
      return (
        <span className="posture-cell--na" title={cell.title}>
          <span aria-hidden="true">{cell.visible}</span>
          <span className="visually-hidden">{cell.spoken ?? "not applicable"}</span>
        </span>
      );
    default:
      return <>{cell.visible}</>;
  }
}

/** Card 8's track-states line: the network table's TrackStatesHeading idiom. */
function ContextLine({ view }: { view: TrackStatesLineView }) {
  const dash = view.kind === "empty" || view.kind === "absent";
  return (
    <p
      className="network-table__subline posture-card__context"
      data-track-states={view.kind}
      title={view.title}
    >
      {view.glyph === null ? null : (
        <>
          <span aria-hidden="true">{view.glyph}</span>{" "}
        </>
      )}
      {view.prefix}
      {dash ? (
        <UnknownValue title={view.title} />
      ) : (
        view.entries.map((entry, index) => (
          <Fragment key={index}>
            {index === 0 ? null : ", "}
            <span
              className={entry.near ? "network-table__states-near" : undefined}
              data-code={entry.code ?? ""}
              data-near-boundary={entry.near ? "true" : undefined}
            >
              {entry.text}
            </span>
          </Fragment>
        ))
      )}
    </p>
  );
}

function Row({ row, view }: { row: RowView; view: CardView }) {
  const hasBar = view.columns.some((c) => c.bar);
  const headClass = row.indent ? "posture-table__indent" : undefined;
  const fill = row.bar !== null && row.bar.count > 0 ? fillClass(row.bar.tone) : null;
  return (
    <tr>
      <th scope="row" className={headClass} title={row.title}>
        {row.chipBucket === null ? row.label : <PqcChip bucket={row.chipBucket} source={null} />}
      </th>
      {row.cells.map((cell, i) => {
        const numeric = view.columns[i + 1]?.numeric ?? false;
        const linked = i === 0 && row.link !== null;
        return (
          <td key={i} className={numeric ? "posture-table__num" : undefined}>
            {linked && row.link !== null ? (
              <Link className="posture-table__link" to={row.link.to} title={row.link.title}>
                {cell.visible}
                <span className="visually-hidden">{row.link.srSuffix}</span>
              </Link>
            ) : (
              <CellContent cell={cell} />
            )}
          </td>
        );
      })}
      {hasBar ? (
        <td className="posture-table__bar" aria-hidden="true">
          <span className="posture-rowbar">
            {row.bar !== null && fill !== null ? (
              <span
                className={`posture-rowbar__fill ${fill}`}
                style={{ width: `${row.bar.pct}%` }}
              />
            ) : null}
          </span>
        </td>
      ) : null}
    </tr>
  );
}

export function PostureCard({
  view,
  headingLevel = 4,
  idPrefix,
}: {
  view: CardView;
  headingLevel?: 4 | 5;
  /**
   * Prefixes every generated element id. A page that shows several postures (a report
   * section over several sessions, or both sides of a comparison) passes a unique one so
   * `aria-labelledby` / `aria-describedby` targets stay unique. Omitted: ids are
   * unchanged, so `/pqc` renders exactly as before.
   */
  idPrefix?: string;
}) {
  // A fixed two-value mapping, never a tag name taken from data (T-10.2-20).
  const Heading = headingLevel === 5 ? "h5" : "h4";
  const idHead = idPrefix === undefined || idPrefix === "" ? "" : `${idPrefix}-`;
  const titleId = `${idHead}posture-${view.key}-title`;
  const denomId = `${idHead}posture-${view.key}-denom`;
  // IN-03: a card with no denominator sentence (card 7 not parsed) renders no empty
  // paragraph, and nothing points aria-describedby at an element that is not there.
  const hasDenominator = view.denominator !== "";
  const dataCard = CARD_KEYS.has(view.key) ? view.key : undefined;

  const group1 = view.rows.filter((r) => !r.foot && r.group === 1);
  const group2 = view.rows.filter((r) => !r.foot && r.group === 2);
  const foot = view.rows.filter((r) => r.foot);

  const table = (
    <table className="posture-table" aria-describedby={hasDenominator ? denomId : undefined}>
      <caption className="visually-hidden">{view.title}</caption>
      <thead>
        <tr>
          {view.columns.map((col, i) =>
            col.bar ? (
              <td key={i} className="posture-table__bar" aria-hidden="true" />
            ) : (
              <th key={i} scope="col" className={col.numeric ? "posture-table__num" : undefined}>
                {col.label}
              </th>
            ),
          )}
        </tr>
      </thead>
      <tbody>
        {group1.map((row) => (
          <Row key={row.key} row={row} view={view} />
        ))}
      </tbody>
      {group2.length === 0 ? null : (
        <tbody className="posture-table__group">
          {group2.map((row) => (
            <Row key={row.key} row={row} view={view} />
          ))}
        </tbody>
      )}
      {foot.length === 0 ? null : (
        <tfoot>
          {foot.map((row) => (
            <Row key={row.key} row={row} view={view} />
          ))}
        </tfoot>
      )}
    </table>
  );

  return (
    <div className="posture-card" role="group" aria-labelledby={titleId} data-card={dataCard}>
      <div className="posture-card__head">
        <Heading id={titleId} className="posture-card__title">
          {view.title}
        </Heading>
        {hasDenominator ? (
          <p id={denomId} className="posture-card__denominator">
            {view.denominator}
          </p>
        ) : null}
        {view.context === null ? null : <ContextLine view={view.context} />}
      </div>

      {view.notParsed !== null ? (
        <p className="posture-card__not-parsed">
          {view.notParsed.lead === undefined ? (
            <>
              <UnknownValue title={view.notParsed.title} />
              {" not parsed: "}
            </>
          ) : (
            <>
              <span title={view.notParsed.title}>{view.notParsed.lead}</span>
              {": "}
            </>
          )}
          {view.notParsed.text}
        </p>
      ) : (
        <>
          {view.stats.length === 0 ? null : (
            <dl className="posture-card__stats">
              {view.stats.map((stat, i) => (
                <div key={i} className="posture-stat">
                  <dt className="posture-stat__label">{stat.label}</dt>
                  <dd
                    className={
                      stat.display
                        ? "posture-stat__value posture-stat__value--display"
                        : "posture-stat__value"
                    }
                  >
                    {stat.value}
                  </dd>
                  {stat.sub === null ? null : <dd className="posture-stat__sub">{stat.sub}</dd>}
                </div>
              ))}
            </dl>
          )}

          {view.composite === null || view.composite.length === 0 ? null : (
            <div className="posture-bar" aria-hidden="true">
              {view.composite
                .filter((seg) => seg.count > 0)
                .map((seg) => {
                  const fill = fillClass(segmentTone(seg.bucket, seg.tone));
                  return (
                    <span
                      key={seg.bucket}
                      className={fill === null ? "posture-bar__seg" : `posture-bar__seg ${fill}`}
                      style={{ flexGrow: seg.count }}
                      data-bucket={seg.bucket}
                    />
                  );
                })}
            </div>
          )}

          {view.scrolls ? (
            <ScrollingTableWrap label={`${view.title} table, scrolls sideways`}>{table}</ScrollingTableWrap>
          ) : (
            <div className="posture-card__table-wrap">{table}</div>
          )}
        </>
      )}

      {view.notes.length === 0 ? null : (
        <div className="posture-card__notes">
          {view.notes.map((note, i) => (
            <p key={i}>{note}</p>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * Card 8's table wrap (D-306 items 2 and 4, A-11-10): a labelled region and a tab stop
 * ONLY while its content actually overflows (`scrollWidth > clientWidth`), so keyboard
 * users never meet a stop with nothing to scroll. No width breakpoint: the wrap is
 * measured once on mount and, where ResizeObserver exists, on every resize of the wrap
 * or its table. One observer per mounted card, disconnected on unmount (T-11-31); the
 * state only changes when the boolean does, so a resize cannot loop.
 */
function ScrollingTableWrap({ label, children }: { label: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [overflowing, setOverflowing] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;
    const measure = () => {
      const next = el.scrollWidth > el.clientWidth;
      setOverflowing((prev) => (prev === next ? prev : next));
    };
    measure();
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(measure);
      observer.observe(el);
      const inner = el.firstElementChild;
      if (inner !== null) observer.observe(inner);
    }
    return () => observer?.disconnect();
  }, []);

  const regionProps = overflowing
    ? { role: "region", tabIndex: 0, "aria-label": label }
    : {};
  return (
    <div ref={ref} className="posture-card__table-wrap" {...regionProps}>
      {children}
    </div>
  );
}
