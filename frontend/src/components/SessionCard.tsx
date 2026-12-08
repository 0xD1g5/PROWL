/**
 * `SessionCard` -- SESS-02, SESS-03, SESS-05 (UI-SPEC section 3; D-09, D-10, D-12,
 * D-16 as amended by D-18).
 *
 * Four regions in the wireframe's order: (a) identity, (b) badges, (c) stat strip,
 * (d) actions.
 *
 * **This card is deliberately NOT a focal point.** UI-SPEC's Focal Point section: the
 * cards are "a scannable list of equals -- no card is featured, elevated, or given an
 * accent, including the newest one". The summary metric row above owns the eye. There
 * is therefore no shadow, no elevation, no accent and no hover translate anywhere in
 * `SessionCard.css`, and the stylesheet is asserted on for their absence rather than
 * left to review.
 *
 * **Where the zeros are.** Three of this card's figures can be zero and they do not
 * all mean the same thing, which is the whole reason this file exists rather than a
 * generic key/value renderer:
 *
 *   | Field | `0` means | `null` means | Rendered |
 *   |---|---|---|---|
 *   | `distance_driven_m` | a haversine sum over <2 fixes -- MEASURED | not computable | `0.0 mi` for the zero (D-10) |
 *   | `airodump_restarts` | the collector restarted zero times -- MEASURED | no `.meta` was present (D-19) | `0` / `UnknownValue` (D-09) |
 *   | `gps_gaps` | the track had no gaps -- MEASURED | no `.meta` was present | `0` / `UnknownValue` |
 *
 * and `% located` has a third case that is neither: `has_track === false` is a known
 * STATE, rendered `⊘ no GPS track`, never `0%` and never `—` (D-12).
 */

import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode, Ref } from "react";
import { Link } from "react-router-dom";

import { useRenameSession } from "../api/queries.ts";
import type { SessionCard as SessionCardData, SessionLabelResult } from "../api/types.ts";
import { sessionViewHref } from "../format/crossView.ts";
import {
  DELETE,
  RENAME,
  RENAME_HINT,
  RENAME_KEEP,
  RENAME_LABEL,
  RENAME_SAVE,
  deleteName,
  keyTitle,
  renameName,
  selectName,
} from "../format/session.ts";
import { Button } from "./Button.tsx";
import { Refusal } from "./Refusal.tsx";
import { count, percent } from "../format/count.ts";
import {
  CROSSCHECK_NA_TEXT,
  CROSSCHECK_UNKNOWN_TEXT,
  CROSSCHECK_UNKNOWN_TITLE,
  crossCheckTitle,
  figuresSegments,
  timingSegments,
  timingTitle,
  verdictLead,
} from "../format/crossCheck.ts";
import type { CrossCheckSegment } from "../format/crossCheck.ts";
import { duration } from "../format/duration.ts";
import { localDateTime } from "../format/localDateTime.ts";
import { miles, rawMetres } from "../format/miles.ts";
import { placeholderLinkLabel, placeholderNote } from "../format/placeholder.ts";
import {
  ALERTS_AIRODUMP_REASON,
  ALERTS_NO_TABLE_REASON,
  ALERTS_PRE_V3_REASON,
  GAPS_NO_ROUTE_TITLE,
  GAPS_ROUTE_TITLE,
  META_OFFSET_UNUSABLE,
  META_WITHOUT_START,
  NA,
  RESTARTS_NA_TITLE,
  alertSrText,
  alertSystemLine,
  alertTitle,
  denominatorSegments,
  remainderSegments,
  remainderTitle,
  tierSplitTitle,
} from "../format/collector.ts";
import { CollectorBadge } from "./CollectorBadge.tsx";
import { CollectorFamilyBadge } from "./CollectorFamilyBadge.tsx";
import { IntegrityBadge } from "./IntegrityBadge.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
// The action links reuse the Button variant classes rather than re-declaring them, so
// the two card actions are visually and behaviourally the same control as every other
// secondary button -- including its focus ring, which lives in Button.css.
import "./Button.css";
import "./SessionCard.css";
import { CaptureText } from "./CaptureText.tsx";
import { escapeCapture } from "../format/captureText.ts";

/**
 * The single reason string for everything a missing `.meta` leaves unrecorded. D-09
 * requires the reason to be SPECIFIC -- "unknown" would tell the operator nothing they
 * could act on, while this names the file to go and look for.
 */
const NO_META = "no .meta in this session folder";

/**
 * The seven stat-strip labels, in UI-SPEC section 3(c)'s wireframe order (V-15).
 *
 * **The order is part of the contract.** `Restarts` and `GPS gaps` are adjacent, are
 * both integers of similar magnitude, and are both capable of rendering the unknown
 * marker -- swapping them puts a figure under the wrong name with no other visible
 * symptom on screen. `SessionCard.test.tsx` compares the rendered label nodes as an
 * ORDERED array for exactly that reason.
 */
const STAT_LABELS = {
  aps: "APs",
  aps_5ghz: "5 GHz",
  clients: "Clients",
  airodump_restarts: "Restarts",
  gps_gaps: "GPS gaps",
  located: "% located",
  kismet_alerts: "Alerts",
} as const;

export interface SessionCardProps {
  card: SessionCardData;
  /**
   * The name heading, which `SessionList` focuses on arrival from `← Back to sessions`
   * (D-296). A ref rather than a selector: the id comes from router state, which is
   * crafted input (T-11-18), so it never reaches a query string.
   */
  headingRef?: Ref<HTMLHeadingElement>;
  /** Delete was clicked; `opener` is the button itself so focus can return to it (UI-SPEC 3). */
  onDelete?: (card: SessionCardData, opener: HTMLButtonElement) => void;
  /** Select mode (D-418): a checkbox replaces Rename and Delete. */
  selectMode?: boolean;
  selected?: boolean;
  onToggleSelect?: (card: SessionCardData) => void;
  renameButtonRef?: Ref<HTMLButtonElement>;
  /** The select checkbox, so the list can focus the first one on entering select mode. */
  checkboxRef?: Ref<HTMLInputElement>;
  onRenamed?: (result: SessionLabelResult) => void;
}

/**
 * `localDateTime`, caught at the ONE call site (WR-03).
 *
 * `localDateTime` throws on any string its pattern does not match, and that refusal is
 * correct -- a formatter returning `"Invalid Date"` or `""` would put a renderable but
 * wrong value on a card. What was wrong is that nothing caught it. `SessionList`
 * renders every card in one tree and there is no error boundary in `main.tsx` or
 * `App.tsx`, so ONE session row with a malformed non-null `local_start` unmounted the
 * whole list and the operator saw a blank page -- precisely the outcome D-03 spends a
 * whole diagnostic page avoiding on the server side.
 *
 * `format/sortKey.ts:38` already reached this conclusion for the same field: it falls
 * through on a malformed value "rather than throwing: a list must still render when one
 * card's metadata is bad." That reasoning applies verbatim one component over, and the
 * two consumers of `local_start` should not disagree about it.
 *
 * MALFORMED IS NOT ABSENT, and this branch says so. The null case above renders
 * `no .meta in this session folder`; this one renders the raw bytes that arrived, so
 * the operator can see WHAT is wrong rather than being told the field is missing when
 * it is present and unreadable. Neither case invents a plausible time.
 */
function SafeWhen({ value }: { value: string }) {
  try {
    return <span className="session-card__when">{localDateTime(value)}</span>;
  } catch {
    return <UnknownValue title={`unreadable local_start: ${value}`} />;
  }
}

function crossCheckSpans(segs: CrossCheckSegment[]): ReactNode {
  return segs.map((seg, i) => (
    <span key={i} className={seg.mono ? "stat__figure" : undefined}>
      {seg.text}
    </span>
  ));
}

export function SessionCard({
  card,
  headingRef,
  onDelete,
  selectMode = false,
  selected = false,
  onToggleSelect,
  renameButtonRef,
  checkboxRef,
  onRenamed,
}: SessionCardProps) {
  const [renaming, setRenaming] = useState(false);
  const localRenameRef = useRef<HTMLButtonElement | null>(null);
  const wasRenaming = useRef(false);
  const exitedBySelect = useRef(false);

  // Entering select mode closes an open rename form (no focus return: the mode owns focus).
  useEffect(() => {
    if (selectMode && renaming) {
      exitedBySelect.current = true;
      setRenaming(false);
    }
  }, [selectMode, renaming]);

  // Focus returns to Rename when the form closes, unless select mode closed it.
  useEffect(() => {
    if (wasRenaming.current && !renaming) {
      if (!exitedBySelect.current) localRenameRef.current?.focus();
      exitedBySelect.current = false;
    }
    wasRenaming.current = renaming;
  }, [renaming]);

  function setRenameRef(node: HTMLButtonElement | null) {
    localRenameRef.current = node;
    if (typeof renameButtonRef === "function") renameButtonRef(node);
    else if (renameButtonRef) {
      (renameButtonRef as { current: HTMLButtonElement | null }).current = node;
    }
  }

  // D-574: the family comes from the served kind. A null kind keeps the airodump
  // arms, which is where a pre-Phase-24 payload was always rendered.
  const isKismet = card.collector_kind === "kismet";
  const kind = isKismet ? "kismet" : "airodump";
  // Pitfall 4: native positions do not need the route, so `no GPS track` is airodump-only.
  const noGpsTrackState = !isKismet && !card.has_track;
  const kismetNoRoute = isKismet && !card.has_track;

  const networksTo = sessionViewHref(card.session_id, "networks", {
    hideSelf: false,
    key: card.session_key,
  });
  const mapTo = sessionViewHref(card.session_id, "map", {
    hideSelf: false,
    key: card.session_key,
  });

  return (
    <article
      className={`session-card${selected ? " session-card--selected" : ""}`}
      data-testid={`session-card-${card.session_id}`}
    >
      {/* (a) Identity ------------------------------------------------------ */}
      {/* tabIndex -1: focusable by the arrival effect, never a tab stop (D-296). */}
      {/* D-370: the session name is capture text -- isolated child, escaped title. */}
      {renaming ? (
        <RenameForm
          card={card}
          onDone={(result) => {
            setRenaming(false);
            if (result !== undefined) onRenamed?.(result);
          }}
        />
      ) : (
        <div className="session-card__identity">
          {selectMode ? (
            <label className="session-card__select">
              <input
                type="checkbox"
                ref={checkboxRef}
                checked={selected}
                onChange={() => onToggleSelect?.(card)}
              />
              <span className="visually-hidden">
                {selectName(escapeCapture(card.name))}
              </span>
            </label>
          ) : null}
          <h3
            className="session-card__name"
            title={escapeCapture(card.name)}
            tabIndex={-1}
            ref={headingRef}
          >
            <CaptureText text={card.name} />
          </h3>
        </div>
      )}
      {card.session_label !== null && !renaming ? (
        <p className="session-card__key" title={escapeCapture(keyTitle(card.session_key))}>
          <CaptureText text={card.session_key} />
        </p>
      ) : null}
      <div className="session-card__meta">
        {/*
         * `localDateTime` reads the naive wall-clock string DIGIT BY DIGIT and never
         * constructs a Date from it, so the rendered time is the session's own clock
         * and not the viewer's. A null here is NOT back-filled from `start_utc`: that
         * would tell the operator they drove at a time they did not (T-03-36).
         */}
        {card.local_start === null ? (
          <UnknownValue
            title={
              card.local_start_reason === "meta_without_start"
                ? META_WITHOUT_START
                : card.local_start_reason === "meta_offset_unusable"
                  ? META_OFFSET_UNUSABLE
                  : NO_META
            }
          />
        ) : (
          <SafeWhen value={card.local_start} />
        )}
        {" · "}
        {/*
         * `duration`'s parameter is `number`, not `number | null`, so a null cannot
         * reach it and be coalesced into `0h 0m` -- the card asserting the drive took
         * no time. The branch below is what the type forces.
         */}
        {card.duration_s === null ? (
          <UnknownValue title={NO_META} />
        ) : (
          <span className="session-card__duration">{duration(card.duration_s)}</span>
        )}
        {" · "}
        {/*
         * THE ONE PLACE IN THIS FILE WHERE A ZERO IS HONEST. `distance_driven_m: 0.0`
         * is a DERIVED zero -- a haversine sum over fewer than two GPS fixes -- so
         * `0.0 mi` is the measurement, and an em-dash here would discard it by
         * claiming nobody worked the distance out. That is D-09 run backwards, and it
         * is a lie of the same size. The `null` branch below stays because the wire
         * type allows it and a future caller that genuinely cannot compute a distance
         * needs somewhere honest to say so.
         */}
        {card.distance_driven_m === null ? (
          <UnknownValue title="no distance was computed for this session" />
        ) : (
          <span
            className="session-card__distance"
            title={rawMetres(card.distance_driven_m)}
          >
            {miles(card.distance_driven_m)}
          </span>
        )}
      </div>

      {/* (b) Badges -------------------------------------------------------- */}
      <div className="session-card__badges">
        <CollectorFamilyBadge kind={card.collector_kind} />
        <IntegrityBadge integrity={card.integrity} />
        <CollectorBadge collector={card.collector} />
      </div>

      {/* (c) Stat strip ---------------------------------------------------- */}
      <div className="session-card__stats">
        <Stat id="aps" label={STAT_LABELS.aps} value={count(card.aps)} />
        <Stat id="aps_5ghz" label={STAT_LABELS.aps_5ghz} value={count(card.aps_5ghz)} />
        <Stat id="clients" label={STAT_LABELS.clients} value={count(card.clients)} />

        {/*
         * D-19 MADE THIS BRANCH LIVE. `engine/ingest.py:109` writes
         * `int(meta.get('airodump_restarts', 0) or 0)`, so a `.meta`-less session used
         * to arrive here as a measured-false `0`; `backend/queries.py::session_meta`
         * now returns `None` and the unknown marker actually renders, on
         * `--color-surface-sunken`, in `--color-ink-subtle`.
         *
         * **That pairing is 4.39:1 and clears AA only under the WCAG large-text rule,
         * which is satisfied because `.stat__value` is 20px at weight 600.** Reducing
         * the stat value's size or its weight breaks AA for a state the operator will
         * really see -- not for a theoretical one. It is a contract violation, not a
         * styling tweak. See UI-SPEC's "Load-bearing constraint" note.
         */}
        <Stat
          id="airodump_restarts"
          label={STAT_LABELS.airodump_restarts}
          state={isKismet}
          valueTitle={isKismet ? RESTARTS_NA_TITLE : undefined}
          value={
            isKismet ? (
              NA
            ) : card.airodump_restarts === null ? (
              <UnknownValue title={NO_META} />
            ) : (
              count(card.airodump_restarts)
            )
          }
        />
        <Stat
          id="gps_gaps"
          label={STAT_LABELS.gps_gaps}
          state={kismetNoRoute}
          valueTitle={
            isKismet ? (card.has_track ? GAPS_ROUTE_TITLE : GAPS_NO_ROUTE_TITLE) : undefined
          }
          value={
            kismetNoRoute ? (
              NA
            ) : card.gps_gaps === null ? (
              <UnknownValue title={NO_META} />
            ) : (
              count(card.gps_gaps)
            )
          }
        />
        <Stat
          id="located"
          label={STAT_LABELS.located}
          state={noGpsTrackState}
          /*
           * The title sits on the VALUE element, not on an inner span, so the tier
           * split is reachable by hovering the number itself rather than an invisible
           * sub-region of the cell.
           */
          valueTitle={
            noGpsTrackState ? undefined : tierSplitTitle(card.positioning, kind, card.kismet)
          }
          denominator={
            noGpsTrackState ? undefined : (
              <>
                {denominatorSegments(kind, card.positioning.sightings).map((seg, i) => (
                  <span key={i} className={seg.mono ? "stat__figure" : undefined}>
                    {seg.text}
                  </span>
                ))}
              </>
            )
          }
          value={
            /*
             * D-12 / V-16. `0% located` asserts that positioning was attempted across
             * every sighting and succeeded for none. For a session ingested with no
             * `.gpsjson` the truth is different in kind: there was no track to
             * position FROM. The two are separate facts and must not render alike, so
             * this arm renders different WORDS -- `no GPS track` -- and the
             * distinction survives with all colour removed.
             *
             * It is not the unknown marker either. Nothing is missing here; the
             * absence of a track is a recorded, known property of the session.
             */
            noGpsTrackState ? (
              <>
                <span aria-hidden="true">⊘</span> no GPS track
              </>
            ) : (
              percent(card.positioning.percent_located)
            )
          }
        />
        <Stat
          id="kismet_alerts"
          label={STAT_LABELS.kismet_alerts}
          state={card.kismet_alerts.state === "na"}
          valueTitle={
            card.kismet_alerts.state === "value"
              ? alertTitle(card.kismet_alerts)
              : card.kismet_alerts.state === "na"
                ? ALERTS_AIRODUMP_REASON
                : undefined
          }
          srText={
            card.kismet_alerts.state === "value" ? alertSrText(card.kismet_alerts) : undefined
          }
          denominator={
            card.kismet_alerts.state === "value" ? alertSystemLine(card.kismet_alerts) : undefined
          }
          value={
            card.kismet_alerts.state === "value" ? (
              count(card.kismet_alerts.non_system ?? 0)
            ) : card.kismet_alerts.state === "na" ? (
              NA
            ) : (
              <UnknownValue
                title={
                  card.kismet_alerts.reason === "no_alerts_table"
                    ? ALERTS_NO_TABLE_REASON
                    : ALERTS_PRE_V3_REASON
                }
              />
            )
          }
        />
      </div>

      {/* (c1) Remainder line (D-577): Kismet cards only, always shown, never warning paint. */}
      {card.kismet !== null ? (
        <p className="session-card__remainder" title={remainderTitle(card.kismet)}>
          {remainderSegments(card.kismet).map((seg, i) =>
            seg.capture ? (
              <CaptureText key={i} text={seg.text} />
            ) : (
              <span key={i} className={seg.mono ? "stat__figure" : undefined}>
                {seg.text}
              </span>
            ),
          )}
        </p>
      ) : null}

      {/* (c1b) Track cross-check (XCK-02, D-637, D-640): Kismet cards only; not a stat cell. */}
      {card.position_check.state !== "na" || card.position_check.reason === "no_route" ? (
        <div
          className="session-card__crosscheck"
          data-testid="session-card-crosscheck"
          data-state={card.position_check.state}
          data-verdict={
            card.position_check.state === "value" ? (card.position_check.verdict ?? undefined) : undefined
          }
        >
          {card.position_check.state === "value" ? (
            <>
              <p title={crossCheckTitle(card.position_check) ?? undefined}>
                <span className="session-card__crosscheck-lead">{verdictLead(card.position_check)}</span>{" "}
                {crossCheckSpans(figuresSegments(card.position_check))}
              </p>
              <p title={timingTitle(card.position_check) ?? undefined}>
                {crossCheckSpans(timingSegments(card.position_check))}
              </p>
            </>
          ) : card.position_check.state === "na" ? (
            <p>
              <span className="session-card__crosscheck-lead">{verdictLead(card.position_check)}</span>{" "}
              {CROSSCHECK_NA_TEXT}
            </p>
          ) : (
            <p>
              <span className="session-card__crosscheck-lead">{verdictLead(card.position_check)}</span>{" "}
              <UnknownValue title={CROSSCHECK_UNKNOWN_TITLE} /> {CROSSCHECK_UNKNOWN_TEXT}
            </p>
          )}
        </div>
      ) : null}

      {/* (c2) Data-quality note ------------------------------------------- */}
      {/*
       * D-347 / D-348 / D-352. Present only when the session excluded a null-BSSID
       * pseudo-AP; at zero nothing renders and no space is reserved. The whole sentence
       * is one link to the pseudo-AP's station list (the one route to those stations),
       * carrying `fromSession` router state. Wireframe 8.1 deviation approved by D-347.
       * The path is router-relative and the server BSSID is encoded (T-13-33); text is
       * a React child only (T-13-34). With no BSSID to link to (R-13-11) the sentence
       * is plain text.
       *
       * WR-01 (13-REVIEW): the note also renders when stations are filed under a
       * placeholder that has no AP row (placeholder_aps 0, placeholder_stations > 0),
       * and `placeholder_bssids` is the server's union of AP rows and station
       * assoc_bssids. With exactly one BSSID the whole sentence is the link (as
       * before); with two, the sentence is plain text followed by one link per BSSID,
       * so the stations under each placeholder are reachable from the card.
       */}
      {card.placeholder_aps > 0 || card.placeholder_stations > 0 ? (
        <p className="session-card__note" data-testid="session-card-note">
          {card.placeholder_bssids.length === 1 ? (
            <Link
              className="session-card__note-link"
              to={`/networks/${encodeURIComponent(card.placeholder_bssids[0]!)}`}
              state={{ fromSession: card.session_id }}
            >
              <span className="session-card__note-glyph" aria-hidden="true">
                !
              </span>
              {placeholderNote(card.placeholder_aps, card.placeholder_stations)}
            </Link>
          ) : (
            <>
              <span className="session-card__note-link">
                <span className="session-card__note-glyph" aria-hidden="true">
                  !
                </span>
                {placeholderNote(card.placeholder_aps, card.placeholder_stations)}
              </span>
              {card.placeholder_bssids.map((bssid) => (
                <Link
                  key={bssid}
                  className="session-card__note-link"
                  to={`/networks/${encodeURIComponent(bssid)}`}
                  state={{ fromSession: card.session_id }}
                >
                  {placeholderLinkLabel(bssid)}
                </Link>
              ))}
            </>
          )}
        </p>
      ) : null}

      {/* (d) Actions ------------------------------------------------------- */}
      {/*
       * D-16: both are ALWAYS enabled and never hidden, even though both destinations
       * are `PlaceholderPane`s this phase. A disabled control would say the view does
       * not exist; the placeholder says it is not built yet, which is the true
       * statement and the one an operator opening the app mid-build needs.
       *
       * D-18 -- why the prefix. The original route strings were byte-identical to the
       * API routes registered at `backend/app.py:957` and `:959`, so a browser
       * navigating to the un-prefixed map path received GeoJSON instead of the SPA.
       * The SPA was moved under `/app` rather than the API being moved, because D-02
       * pins the API paths. The prefix is not cosmetic and is grep-enforced.
       */}
      <div className="session-card__actions">
        {/*
         * The `to` values are ROUTER-RELATIVE and the `/app` prefix comes from the
         * router's `basename` (`main.tsx`), not from this string. MEASURED during
         * plan 05-12's integration: with `basename="/app"`, a `to="/app/sessions/1/map"`
         * renders `href="/app/app/sessions/1/map"` -- React Router prepends the
         * basename to an absolute `to` rather than noticing it is already there. The
         * rendered hrefs are unchanged by this: they are still `/app/sessions/:id/...`,
         * which is what D-18, V-20 and the tests below all check.
         */}
        <Link
          className="btn btn--secondary"
          to={networksTo}
        >
          View networks
        </Link>
        <Link
          className="btn btn--secondary"
          to={mapTo}
        >
          View map
        </Link>
        {selectMode ? null : (
          <>
            <button
              type="button"
              className="session-card__quiet session-card__quiet--first"
              ref={setRenameRef}
              aria-label={renameName(escapeCapture(card.name))}
              onClick={() => setRenaming(true)}
            >
              {RENAME}
            </button>
            <button
              type="button"
              className="session-card__quiet"
              aria-label={deleteName(escapeCapture(card.name))}
              onClick={(event) => onDelete?.(card, event.currentTarget)}
            >
              {DELETE}
            </button>
          </>
        )}
      </div>
    </article>
  );
}

/**
 * The inline rename form (D-415, D-397). The typed text is sent exactly as typed: no
 * trim and no length cap here, the server validates and its sentence renders verbatim.
 * Mounted only while renaming so the mutation hook exists only then.
 */
function RenameForm({
  card,
  onDone,
}: {
  card: SessionCardData;
  onDone: (result: SessionLabelResult | undefined) => void;
}) {
  const rename = useRenameSession(card.session_id);
  const inputRef = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(card.name);
  const uid = useId();
  const inputId = `${uid}-input`;
  const hintId = `${uid}-hint`;

  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  function keep() {
    rename.reset();
    onDone(undefined);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const sent = { session_key: card.session_key, label: value };
    rename.mutate(sent, { onSuccess: (result) => onDone(result) });
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    keep();
  }

  return (
    <form
      className="session-card__rename"
      onSubmit={submit}
      onKeyDown={onKeyDown}
    >
      <label className="visually-hidden" htmlFor={inputId}>
        {RENAME_LABEL}
      </label>
      <input
        id={inputId}
        ref={inputRef}
        className="session-card__rename-input"
        type="text"
        value={value}
        aria-describedby={hintId}
        onChange={(event) => setValue(event.target.value)}
      />
      <Button variant="secondary" type="submit" disabled={rename.isPending}>
        {RENAME_SAVE}
      </Button>
      <Button variant="secondary" onClick={keep}>
        {RENAME_KEEP}
      </Button>
      <p id={hintId} className="session-card__hint">
        {RENAME_HINT}
      </p>
      {rename.isError ? (
        <div className="session-card__refusal">
          <Refusal error={rename.error} />
        </div>
      ) : null}
    </form>
  );
}

function Stat({
  id,
  label,
  value,
  state = false,
  valueTitle,
  denominator,
  srText,
}: {
  id: string;
  label: string;
  value: ReactNode;
  /** Renders the value at Body size: it is a STATE, not a figure to compare. */
  state?: boolean;
  valueTitle?: string;
  /** The line under the value that names what the figure is a share of (D-575). */
  denominator?: ReactNode;
  /** Spoken form; the visible parts are then hidden from assistive technology. */
  srText?: string;
}) {
  const hide = srText === undefined ? undefined : true;
  return (
    <div className="stat" data-testid={`stat-${id}`}>
      {srText === undefined ? null : <span className="visually-hidden">{srText}</span>}
      <div className="stat__label" aria-hidden={hide}>
        {label}
      </div>
      <div
        className={`stat__value${state ? " stat__value--state" : ""}`}
        title={valueTitle}
        aria-hidden={hide}
      >
        {value}
      </div>
      {denominator === undefined ? null : (
        <div className="stat__denominator" aria-hidden={hide}>
          {denominator}
        </div>
      )}
    </div>
  );
}
