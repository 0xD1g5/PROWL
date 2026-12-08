/**
 * MapPopup (08-UI-SPEC § Popup; D-213, D-214, D-215, D-221).
 *
 * Untrusted-text rule (as NetworkDetail.tsx): every ESSID and vendor is a React TEXT child.
 * No id, class, selector or attribute is built from wire text. `data-bssid-index` carries
 * the INDEX, never the BSSID; the only attribute holding a BSSID is the link's href, built
 * by the one serializer. One popup lists every AP at one exact coordinate. Entries appear
 * in the order the server sent them; the browser never re-sorts (R-08-6).
 *
 * Phase 9 (D-233, R-09-15): each entry gains ONE lens fact, first in its facts list. Vendor
 * adds none because vendor is already a fact. Every value is React text or a shared renderer
 * (SecurityChip, UnknownValue); absences are visible text, never colour alone (D-229, D-232).
 *
 * Phase 19 (D-469): two optional extension points let the comparison map reuse this popup.
 * `renderEntryExtra` renders after an entry's facts; `renderEntryLink` replaces the default
 * "View in network table" link (and then sessionId/sessionKey/hideSelf are not needed).
 * Without them the popup renders exactly as before.
 */

import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { MapApFeature } from "../api/types.ts";
import {
  BAND_6_VALUE,
  BAND_TERM,
  NO_READING_SUFFIX,
  NULL_BAND_TEXT,
  NULL_BAND_TITLE,
  NULL_POWER_TEXT,
  NULL_POWER_TITLE,
  NULL_SECURITY_TEXT,
  NULL_VENDOR_TEXT,
  NULL_VENDOR_TITLE,
  MOBILE_TERM,
  PMF_TERM,
  POWER_TERM,
  SECURITY_TERM,
  TIER_TERM,
  VENDOR_TERM,
  VIEW_IN_TABLE_LINK,
  stackHeading,
  stackLinkSuffix,
  powerValue,
  stackRegionLabel,
  stackPopupNote,
  type MapFamily,
} from "../format/map.ts";
import {
  NA_TITLE_MOBILE,
  NA_TITLE_PMF,
  mobileCause,
  mobilePopupText,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
  pmfCause,
  pmfLabel,
  pmfUnknownTitle,
  pmfValueTitle,
} from "../format/fieldState.ts";
import { sessionUrl } from "../format/crossView.ts";
import { DEFAULT_TABLE_STATE, tableUrlParams } from "../format/tableState.ts";
import type { Lens } from "../map/lens.ts";
import { bandLabel } from "../table/vocabulary.ts";
import { SecurityChip } from "./SecurityChip.tsx";
import { FieldStateValue } from "./FieldStateValue.tsx";
import { SsidCell } from "./SsidCell.tsx";
import { basisOf } from "../format/networkDetail.ts";
import { TierLine } from "./TierLine.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
import "./MapPopup.css";

function LensFact({ p, lens }: { p: MapApFeature["properties"]; lens: Lens }) {
  if (lens === "vendor") return null;
  if (lens === "security") {
    return (
      <div>
        <dt>{SECURITY_TERM}</dt>
        <dd>
          <SecurityChip value={p.security_class} />
          {p.security_class === null ? (
            <span className="map-popup__muted">{NULL_SECURITY_TEXT}</span>
          ) : null}
        </dd>
      </div>
    );
  }
  if (lens === "band") {
    return (
      <div>
        <dt>{BAND_TERM}</dt>
        <dd>
          {p.band === null ? (
            <>
              <UnknownValue title={NULL_BAND_TITLE} />
              <span className="map-popup__muted">{NULL_BAND_TEXT}</span>
            </>
          ) : p.band === "6" ? (
            BAND_6_VALUE
          ) : (
            bandLabel(p.band)
          )}
        </dd>
      </div>
    );
  }
  return (
    <div>
      <dt>{POWER_TERM}</dt>
      <dd>
        {p.best_power === null ? (
          <>
            <UnknownValue title={NULL_POWER_TITLE} />
            <span className="map-popup__muted">{NULL_POWER_TEXT}</span>
          </>
        ) : p.best_power === -1 ? (
          <>
            <span className="map-popup__mono">{powerValue(-1)}</span>
            <span className="map-popup__muted">{NO_READING_SUFFIX}</span>
          </>
        ) : (
          <span className="map-popup__mono">{powerValue(p.best_power)}</span>
        )}
      </dd>
    </div>
  );
}

type CollectorKind = "airodump" | "kismet" | null;

/**
 * The PMF and Mobile facts (Phase 25, NAT-03, NAT-04, PAR-02; UI-SPEC 2d, 3c), after Tier.
 * The server chose each state; `FieldStateValue` draws it (fact variant: an unknown is the
 * dash plus its visible cause). A property the payload did not serve (the comparison map's
 * adapter cannot supply them) omits its fact; it is never drawn as a value or as unknown.
 * A Mobile value with no served span states the word alone, never an invented figure.
 */
function CollectorFacts({ p, kind }: { p: MapApFeature["properties"]; kind: CollectorKind }) {
  const family = kind === "kismet" ? "kismet" : "airodump";
  const spanState = p.span_m;
  const spanM = spanState !== undefined && spanState.state === "value" ? spanState.value : null;
  return (
    <>
      {p.pmf !== undefined ? (
        <div>
          <dt>{PMF_TERM}</dt>
          <dd>
            <FieldStateValue
              state={p.pmf}
              variant="fact"
              renderValue={(v) => pmfLabel(v)}
              valueTitle={(v) => pmfValueTitle(v, family)}
              naTitle={NA_TITLE_PMF}
              unknownTitle={(reason) => pmfUnknownTitle(reason, family)}
              unknownCause={(reason) => pmfCause(reason, family)}
            />
          </dd>
        </div>
      ) : null}
      {p.mobile !== undefined ? (
        <div>
          <dt>{MOBILE_TERM}</dt>
          <dd>
            <FieldStateValue
              state={p.mobile}
              variant="fact"
              renderValue={(v) => (spanM !== null ? mobilePopupText(v, spanM) : mobileWord(v))}
              valueTitle={(v) => mobileTitle(v, spanM ?? 0)}
              naTitle={NA_TITLE_MOBILE}
              unknownTitle={mobileUnknownTitle}
              unknownCause={mobileCause}
            />
          </dd>
        </div>
      ) : null}
    </>
  );
}

/**
 * The stack's family (operator decision 2026-10-17): one family when every member shares
 * it, "mixed" when it holds both. null reads as airodump, today's wording.
 */
function stackFamily(kinds: readonly CollectorKind[]): MapFamily {
  const kismet = kinds.filter((k) => k === "kismet").length;
  if (kismet === 0) return "airodump";
  return kismet === kinds.length ? "kismet" : "mixed";
}

interface MapPopupShared {
  aps: MapApFeature[];
  lens: Lens;
  /**
   * NAT-01: the collector family, for the tier line and the stack note. The route map passes
   * its session's; the comparison map passes a lookup by each feature's own drive.
   */
  collectorKind: CollectorKind | ((ap: MapApFeature) => CollectorKind);
  /** D-469: rendered after the entry's facts list (the compare block). */
  renderEntryExtra?: (ap: MapApFeature, index: number) => ReactNode;
}

/** The single-drive popup: the default table link needs the session identity. */
interface MapPopupDefaultLink extends MapPopupShared {
  sessionId: number;
  sessionKey: string | null;
  /** D-290: carried onto the table link beside `q`; no other table state is (D-293). */
  hideSelf: boolean;
  renderEntryLink?: undefined;
}

/** The compare popup: the caller supplies the link, so no session identity is needed. */
interface MapPopupCustomLink extends MapPopupShared {
  sessionId?: number;
  sessionKey?: string | null;
  hideSelf?: boolean;
  renderEntryLink: (ap: MapApFeature, index: number, stacked: boolean, n: number) => ReactNode;
}

export type MapPopupProps = MapPopupDefaultLink | MapPopupCustomLink;

export function MapPopup(props: MapPopupProps) {
  const { aps, lens, renderEntryExtra, renderEntryLink, collectorKind } = props;
  const n = aps.length;
  const stacked = n >= 2;
  const kindOf = (ap: MapApFeature): CollectorKind =>
    typeof collectorKind === "function" ? collectorKind(ap) : collectorKind;
  const kinds = aps.map(kindOf);
  return (
    <div className="map-popup" data-stack={stacked ? String(n) : undefined}>
      {stacked ? <p className="map-popup__heading">{stackHeading(n)}</p> : null}
      {stacked ? <p className="map-popup__note">{stackPopupNote(stackFamily(kinds))}</p> : null}
      <ul
        className="map-popup__list"
        {...(stacked ? { tabIndex: 0, role: "region", "aria-label": stackRegionLabel(n) } : {})}
      >
        {aps.map((f, i) => {
          const p = f.properties;
          return (
            <li className="map-popup__entry" data-bssid-index={String(i)} key={i}>
              <div className="map-popup__ssid">
                <SsidCell essid={p.essid} hidden={p.hidden} is_self={p.is_self} />
              </div>
              <dl className="map-popup__facts">
                <LensFact p={p} lens={lens} />
                <div>
                  <dt>{VENDOR_TERM}</dt>
                  <dd>
                    {p.vendor !== null ? (
                      <span className="map-popup__vendor">{p.vendor}</span>
                    ) : (
                      <>
                        <UnknownValue title={NULL_VENDOR_TITLE} />
                        <span className="map-popup__vendor">{NULL_VENDOR_TEXT}</span>
                      </>
                    )}
                  </dd>
                </div>
                <div>
                  <dt>{TIER_TERM}</dt>
                  <dd>
                    <TierLine estMethod={p.est_method} errM={p.err_m} collectorKind={kinds[i]} errBasis={basisOf(p)} />
                  </dd>
                </div>
                <CollectorFacts p={p} kind={kinds[i]!} />
              </dl>
              {renderEntryExtra ? renderEntryExtra(f, i) : null}
              {renderEntryLink ? (
                renderEntryLink(f, i, stacked, n)
              ) : (
                <Link
                  className="map-popup__link"
                  to={sessionUrl(
                    props.sessionId!,
                    "networks",
                    tableUrlParams({ ...DEFAULT_TABLE_STATE, q: p.bssid, hideSelf: props.hideSelf === true }),
                    props.sessionKey ?? null,
                  )}
                >
                  {VIEW_IN_TABLE_LINK}
                  {stacked ? (
                    <span className="visually-hidden">{stackLinkSuffix(i + 1, n)}</span>
                  ) : null}
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
