/**
 * The table's twelve columns as a module-scope `ColumnDef<NetworkRow>` array and nothing
 * else: the six BUILD-SPEC 8.2 fixes (06-UI-SPEC section 7, TBL-03, TBL-04, D-84, D-85,
 * D-86, D-88), the three post-quantum columns 07.2 adds (07.2-UI-SPEC § Page Layout,
 * PQC-02, PQC-06, PQC-07, D-159), the State column 07.3 adds (07.3-UI-SPEC § Page
 * Layout, GEO-01, GEO-02, D-179, A-07.3-1), and the Collector and Kismet type columns
 * Phase 24 adds (24-UI-SPEC section 8, KIS-02, D-581).
 *
 * **SUPERSEDED, KEPT AS THE RECORD:** Phase 6 wrote "**THERE IS NO SEVENTH COLUMN.**"
 * here. 07.2 amendment A-07.2-1 supersedes it: the PQC columns are a second, independent
 * classification (D-150) and sit beside Security. 07.3 adds State after the PQC block.
 * Phase 24 adds Collector and Kismet type after State and before Power (operator
 * decision 2026-10-17). Of the twelve, **eight show on a fresh table** -- `pqc_bits`,
 * `pqc_nist`, `collector` and `kismet_type` are opt-in through the Columns control,
 * hidden by `tableState.ts`'s `DEFAULT_HIDE` (D-159, D-160; 24-UI-SPEC section 8, where
 * every row of a session table has one collector); State is visible by default (D-180).
 * Order is the contract:
 *
 * | # | Header         | Sort id          | Width token              | Align | Default | Cell |
 * |---|----------------|------------------|--------------------------|-------|---------|------|
 * | 1 | `SSID`         | `essid`          | `--table-ssid-min` (min) | left  | shown, not hideable | `SsidCell` |
 * | 2 | `Vendor`       | `vendor`         | `--table-col-vendor`     | left  | shown   | text, truncated, full value in `title` |
 * | 3 | `Channel`      | `channel`        | `--table-col-channel`    | right | shown   | bare integer, mono + tabular |
 * | 4 | `Band`         | `band`           | `--table-col-band`       | left  | shown   | `bandLabel` |
 * | 5 | `Security`     | `security_class` | `--table-col-security`   | left  | shown   | `SecurityChip` |
 * | 6 | `PQC`          | `pqc`            | `--table-col-pqc`        | left  | shown   | `PqcChip` |
 * | 7 | `PQ bits`      | `pqc_bits`       | `--table-col-pqc-bits`   | right | hidden  | `pqcBitsCell`: `64` / `≈64`, mono + tabular |
 * | 8 | `≈ NIST level` | `pqc_nist`       | `--table-col-pqc-nist`   | left  | hidden  | `pqcNistCell`: `≈ L1` / `— (none)` |
 * | 9 | `State`        | `state`          | `--table-col-state`      | left  | shown   | `stateCell`: `KS` / `! KS / MO` / `outside US` / dash |
 * | 10 | `Collector`   | `collector`      | `--table-col-collector`  | left  | hidden  | `airodump` / `Kismet`, plain text |
 * | 11 | `Kismet type` | `kismet_type`    | `--table-col-kismet-type` | left | hidden  | `CaptureText`; airodump rows `n/a (not captured by airodump)` |
 * | +  | `PMF`         | `pmf`            | `--table-col-pmf`        | left  | hidden  | `FieldStateValue` over `PMF_LABEL`; after `pqc_nist` (Phase 25, D-607) |
 * | +  | `Mobile`      | `mobile`         | `--table-col-mobile`     | left  | hidden  | `Yes` / `No` / n/a / dash; after `kismet_type` (Phase 25, D-619) |
 * | 12 | `Power`       | `best_power`     | `--table-col-power`      | right | shown   | `-42 dBm`, mono + tabular |
 *
 * **POWER STAYS LAST.** D-100's kept column is the LAST entry of `HIDEABLE_COLUMN_IDS`,
 * which is derived from this order, so inserting the PQC columns after Security, State
 * after the PQC block and the two Phase 24 columns after State (not appending any of
 * them) keeps `best_power` as the parse-time survivor.
 *
 * The twelve sort ids are exactly `SORTABLE_IN_UI`, and that is ENFORCED rather than merely
 * claimed here: `columns.test.tsx` asserts `networkColumns.map(c => c.id)` against
 * `SORTABLE_IN_UI` as an ORDERED array, and `vocabulary.test.ts` proves
 * `SORTABLE_IN_UI` is a subset of the API's own 422 `accepted` array. That
 * completes the chain from a rendered header button to the server's allowlist, so renaming
 * one of the ids below reddens rather than 422-ing in the browser (WR-04: measured —
 * renaming `security_class` to `security` fails two tests). `pqc`, `pqc_bits` and
 * `pqc_nist` are three server sort aliases of one ordinal (D-156, D-158), so
 * `column id == sort id` keeps holding for them too, and for the two derived Phase 24
 * keys `collector` and `kismet_type` that plan 24-10 serves.
 *
 * The API accepts fifteen; `bssid`,
 * `first_seen` and `last_seen` have no header here, and a header button is the only way
 * to reach a sort key in this view. `bssid` is SEARCHABLE (TBL-01) and is DISCLOSED in
 * spec 8.2's expanded row, which is Phase 7's -- so it gets no column and, deliberately,
 * no empty leading affordance column either: a blank column reads as a broken table
 * rather than as a reserved one. The SSID cell is the designated host for Phase 7's
 * disclosure trigger.
 *
 * 07.2 -- THE PQC CELLS LAY OUT SERVER DECISIONS AND NOTHING ELSE (D-149). The bucket,
 * the figure and the level come from `backend/pqc.py` on `row.pqc`; the copy comes from
 * `format/networkDetail.ts`'s `pqcBitsCell` / `pqcNistCell`, the same builders the
 * expanded row uses. Nothing in this module maps a security class or a suite selector to
 * a bucket. The three header titles (UI-SPEC § 2) ride on `meta.headerTitle`; the route
 * renders them on each header's sort button.
 *
 * 07.3 -- THE STATE CELL LAYS OUT SERVER DECISIONS AND NOTHING ELSE (D-182). The verdict,
 * the candidates, the radius and the cause come from `backend/geo.py` on `row.geo`; the
 * copy comes from `format/geo.ts`'s `stateCell`, which reads `row.est_method` only to word
 * the position-basis clause. Nothing in this module maps a coordinate, a code or a
 * candidate list to a verdict. D-179 fixes the visible forms and the 96px width; D-180
 * makes the column visible by default; D-181 makes it sortable (server-side, whole
 * session) and hideable, with no filter. Wire `kind` / `cause` reach the DOM only as text
 * children and `data-geo` / `data-geo-cause` attribute VALUES; the modifier class comes
 * from the fixed `GEO_CLASS` lookup through `Object.hasOwn` (T-06-24, T-07.3-27).
 *
 * WHY MODULE SCOPE, AND WHY THAT IS NOT A STYLE PREFERENCE. TanStack Table
 * identity-compares `columns` (06-RESEARCH Pitfall 2). An array built inside a component
 * is a new array on every render, which invalidates the row model on every render. This
 * `const` is evaluated once, at module load.
 *
 * WHAT THIS MODULE DOES NOT CONTAIN: no state, no hook, no fetch, no table instance. The
 * header cell's `<button>`, the sort caret and `aria-sort` belong to the route
 * (plan 06-13); this module supplies the `id`, the header LABEL, the accessor, the cell
 * renderer, and -- through `meta` -- the width token, the alignment and the one row-header
 * flag, so the route reads its geometry from the column definition instead of keeping a
 * second copy of it.
 *
 * **`<th scope="row">` FOR THE SSID CELL IS EXPRESSED IN THE ROUTE, NOT HERE.** A
 * `ColumnDef` renders the cell's CONTENTS; the element that wraps them is emitted by
 * whatever maps over `row.getVisibleCells()`. What lives here is the machine-readable
 * signal -- `meta.rowHeader === true` on the SSID column and on no other -- so 06-13 does
 * not have to re-derive "the first column is the row header" from its position.
 *
 * D-84 -- THE TWO NULL TITLES ARE DIFFERENT SENTENCES NAMING TWO UNRELATED FACTS, and
 * that is the rule most easily lost in this phase. A null `channel` (85 ref-drive rows) means
 * airodump reported channel `-1`: data frames only, no beacon carrying a channel. A null
 * `vendor` (45 ref-drive rows) means the offline OUI table had no entry for the prefix. Those
 * are two unrelated facts about a capture, and an operator triaging a row needs to know
 * WHICH ONE they are looking at. A single generic "unknown" in either slot is a contract
 * violation, and the sentences below are verbatim from the UI-SPEC's copywriting contract
 * -- a paraphrase is a defect.
 *
 * `unknown` IS A VALUE; `null` IS AN ABSENCE. THEY NEVER RENDER THE SAME. `band` carries
 * the literal string `unknown` on 85 ref-drive rows -- a measured classification, which
 * renders the WORD `Unknown` -- while `band: null` is the absence of one and renders
 * `UnknownValue`'s dimmed dash. `backend/queries.py::networks_page`'s docstring warns
 * about this collapse by name; merging them would report 85 measured rows as unmeasured.
 * The same split holds for `security_class` (`unknown` on 145 rows), which `SecurityChip`
 * already implements as its ninth arm.
 *
 * D-85 -- POWER IS dBm AND CARRIES NO SIGNAL-BAR GLYPH. dBm is what the capture recorded;
 * bars would quantise it into buckets nobody chose, and a null power must read as an
 * absence rather than as a zero -- `0 dBm` is a very strong signal, not a missing one.
 *
 * D-86 -- `locally_admin` HAS NO COLUMN AND IS DESTRUCTURED NOWHERE. It is the first half
 * of the randomized-MAC disclosure (the `rand` tag, the "randomized" vendor, the
 * suppressed probes) that spec 8.2 places in the expanded row, which is Phase 7's.
 * Shipping the tag alone would ship half a disclosure. `SsidCell` takes three named props
 * rather than a whole row for the same reason, and this module preserves that property.
 *
 * T-06-32 (S-6) -- **NOTHING HERE SERIALISES A ROW.** `est_lat`, `est_lon`, `est_method`,
 * `err_m`, `first_seen_utc`, `last_seen_utc` and `locally_admin` -- all SEVEN -- arrive on
 * every `NetworkRow` and are deliberately NOT rendered in Phase 6: the per-row disclosure
 * is Phase 7's and the map is Phases 8-10's. A later reader who finds them in the wire
 * types and not on screen is looking at a DECISION, not a gap. They are safe in JS memory;
 * they become a disclosure the moment a whole row is turned into a string and parked in a
 * `data-*` attribute, so no cell below does either, and each `<tr>` carries `data-bssid`
 * ONLY (set by the route). This matters because a leaked coordinate arrives with no
 * position tier and no error radius beside it, which is the one thing this project exists
 * to prevent. (This comment deliberately does not spell out the whole-row stringify call's
 * name, following `client.ts`, `ErrorPanel.tsx` and `SsidCell.tsx`: the text documenting a
 * rule must not trip the check enforcing it.)
 *
 * T-06-33 (S-1) -- `vendor` and `essid` are CAPTURE-AUTHORED and both reach a text node
 * and a `title`. Both are React text children, escaped by default; `SsidCell`'s XSS arm
 * (plan 06-09) is the proving test and the vendor column uses the identical mechanism. No
 * class name and no selector is built from either value. *
 * 06.1 (TBL-07) -- TWO DERIVED EXPORTS, computed ONCE from `networkColumns` below:
 *   - `HIDEABLE_COLUMN_IDS`: every column whose `meta.rowHeader` is not `true`, in
 *     column-definition order. It is the allowlist `tableState.ts` filters `?hide=` by
 *     (D-98, D-99), and its LAST entry is the column D-100 keeps visible. It is derived
 *     from the row-header flag, NOT from `SORTABLE_IN_UI`: the two lists coincide today,
 *     but 07.2's columns may be hideable without being server-sortable.
 *   - `COLUMN_LABELS`: column id -> header string, as a `Map`. A Map and never an object
 *     literal, so a URL-supplied key such as `__proto__` or `constructor` reaches no
 *     inherited member (WR-01 precedent, T-06.1-02).
 * The SSID column also carries `enableHiding: false`. That is a DECLARATIVE signal only:
 * TanStack 8.21.3 does not consult it when visibility arrives as controlled state
 * (06.1-RESEARCH F-2d, measured), so the parser allowlist is the real guard.
 */

import type { ColumnDef, RowData } from "@tanstack/react-table";

import type { FieldState, NetworkRow } from "../api/types.ts";
import {
  KISMET_TYPE_NOT_CAPTURED_TITLE,
  NA_TITLE_MOBILE,
  NA_TITLE_PMF,
  mobileCause,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
  pmfCause,
  pmfLabel,
  pmfUnknownTitle,
  pmfValueTitle,
} from "../format/fieldState.ts";
import { FieldStateValue } from "../components/FieldStateValue.tsx";
import { STATE_HEADER_TITLE, stateCell } from "../format/geo.ts";
import { NO_READING_REASON, pqcBitsCell, pqcNistCell } from "../format/networkDetail.ts";
import { COLLECTOR_LABEL } from "../format/query.ts";
import { CaptureText } from "../components/CaptureText.tsx";
import { PqcChip } from "../components/PqcChip.tsx";
import { SecurityChip } from "../components/SecurityChip.tsx";
import { SsidCell } from "../components/SsidCell.tsx";
import { UnknownValue } from "../components/UnknownValue.tsx";
import "../components/GeoCell.css";
import { bandLabel } from "./vocabulary.ts";

/**
 * The geometry every column must declare, attached to the column rather than kept in a
 * second table the route could let drift.
 *
 * jsdom loads no stylesheet, so a test cannot see a width, an alignment or a tabular
 * figure. Carrying the TOKEN NAME and the alignment here is what makes both assertable
 * without a browser -- the phase's standing hazard, shape 1, closed by construction.
 */
declare module "@tanstack/react-table" {
  interface ColumnMeta<TData extends RowData, TValue> {
    /** The `--table-*` custom property the route applies to this column's `<col>`. */
    widthVar: string;
    /** `fixed` = `width`; `min` = the flexing SSID column's `min-width`. */
    widthMode: "fixed" | "min";
    /** Right for the two numeric columns, and their HEADERS align with them too. */
    align: "left" | "right";
    /** True on the SSID column alone: the route emits `<th scope="row">` for it. */
    rowHeader?: boolean;
    /**
     * The header sort button's `title` (07.2-UI-SPEC § 2, 07.3-UI-SPEC § 1), on the three
     * PQC columns and State.
     * Kept on the definition so the route reads it rather than holding a second copy.
     */
    headerTitle?: string;
  }
}

/**
 * Shared class for the three right-aligned numeric columns: mono face, `tabular-nums`,
 * text-align right. The DECLARATIONS live in the table stylesheet (plan 06-13) -- jsdom
 * loads no stylesheet, so the class name is the assertable artefact here.
 */
const NUM_CELL = "network-cell network-cell--num";

/*
 * The three header titles, verbatim from 07.2-UI-SPEC § 2 (a paraphrase is a defect).
 * The NIST title OPENS with the interpretation framing D-158 requires.
 */
const PQC_HEADER_TITLE =
  "Post-quantum risk, decided from the key establishment this network advertises. Public-key exchanges (WPA3-SAE, OWE, 802.1X/Enterprise) fall to Shor's algorithm, so they are more exposed here than WPA2-PSK, whose symmetric key Grover's algorithm only weakens.";
const PQC_BITS_HEADER_TITLE =
  "Effective post-quantum strength in bits: the weakest cipher a client can negotiate, with its key length halved by an idealised Grover search. Shown only where key establishment is symmetric (PSK). A public-key exchange falls to Shor's algorithm and a broken network has no strength to quote, so neither gets a figure. ≈ marks a figure read from airodump's CSV, where the cipher's key size was not captured. Sorts weakest first; unknown sorts last.";
const PQC_NIST_HEADER_TITLE =
  "An interpretation, not an assessment. NIST defined its security levels for candidate post-quantum algorithms, benchmarked against AES key search (L1 = AES-128, L5 = AES-256). No network here was assessed against a NIST process. The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer. — (none) means the key exchange falls to Shor's algorithm, or the network is broken today.";

/**
 * Wire `geo.kind` -> the State cell's modifier class. A FIXED table read through
 * `Object.hasOwn`, so the class is never built from wire text (T-06-24, T-07.3-27);
 * `state` and `unknown` take no modifier, and any kind not listed takes the fixed
 * `geo-cell--other`.
 */
const GEO_CLASS: Readonly<Record<string, string>> = Object.freeze({
  state: "geo-cell",
  uncertain: "geo-cell geo-cell--uncertain",
  outside_us: "geo-cell geo-cell--outside",
  unknown: "geo-cell",
});
const GEO_CLASS_OTHER = "geo-cell geo-cell--other";

/*
 * 24 (D-581, 24-UI-SPEC section 8) -- the Collector and Kismet type copy, verbatim. The
 * n/a cell text is LOCKED D-581; it is not `UnknownValue`, because the dimmed dash means
 * "the value exists but is unknown" and here the collector cannot capture it.
 */
const COLLECTOR_HEADER = "Collector";
const KISMET_TYPE_HEADER = "Kismet type";
const NO_COLLECTOR_TITLE = "no collector kind recorded for this session";
const KISMET_TYPE_NONE_TITLE = "Kismet recorded no device type for this network";

export const networkColumns: ColumnDef<NetworkRow>[] = [
  {
    // 1 -- SSID. The cell keeps all six D-83 renderings apart; see `SsidCell`.
    id: "essid",
    accessorKey: "essid",
    header: "SSID",
    // Declarative only. TanStack 8.21.3 checks this in `toggleVisibility()` but NOT in
    // `getIsVisible()`, so controlled `columnVisibility` state ignores it (06.1-RESEARCH
    // F-2d, measured). What actually keeps the row header on screen is the allowlist
    // below, which `tableState.ts` filters `?hide=` through.
    enableHiding: false,
    meta: {
      widthVar: "--table-ssid-min",
      widthMode: "min",
      align: "left",
      rowHeader: true,
    },
    cell: ({ row }) => (
      <SsidCell
        essid={row.original.essid}
        hidden={row.original.hidden}
        is_self={row.original.is_self}
      />
    ),
  },
  {
    // 2 -- Vendor. Sorted server-side by `p.manufacturer`.
    id: "vendor",
    accessorKey: "vendor",
    header: "Vendor",
    meta: { widthVar: "--table-col-vendor", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const vendor: string | null = row.original.vendor;
      // D-84, fact one of two. 45 ref-drive rows. The sentence names the OUI table.
      if (vendor === null) {
        return <UnknownValue title="no OUI match in the offline vendor table" />;
      }
      // The cell truncates with an ellipsis, so `title` carries the full value. It
      // discloses nothing the cell is not already showing (T-06-30).
      return (
        <span className="network-cell network-cell--vendor" title={vendor}>
          {vendor}
        </span>
      );
    },
  },
  {
    // 3 -- Channel. A bare integer: not grouped, so `format/count.ts` is not involved.
    id: "channel",
    accessorKey: "channel",
    header: "Channel",
    meta: { widthVar: "--table-col-channel", widthMode: "fixed", align: "right" },
    cell: ({ row }) => {
      const channel: number | null = row.original.channel;
      // D-84, fact two of two, and a DIFFERENT sentence naming a DIFFERENT cause. 85
      // ref-drive rows. Never `-1` -- the guardrail stored NULL rather than a false channel
      // -- and never a `0`, which is a channel nobody is on.
      if (channel === null) {
        return (
          <UnknownValue title="channel -1: data frames only, no beacon carried a channel" />
        );
      }
      return <span className={NUM_CELL}>{channel}</span>;
    },
  },
  {
    // 4 -- Band.
    id: "band",
    accessorKey: "band",
    header: "Band",
    meta: { widthVar: "--table-col-band", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const band: string | null = row.original.band;
      // The ABSENCE arm, FIRST and separate. `band: null` is 0 ref-drive rows and is NOT the
      // stored string `unknown`, which 85 rows carry and which falls through to
      // `bandLabel` below and renders the WORD. The two are never substituted.
      if (band === null) {
        return <UnknownValue title="no band is recorded for this row" />;
      }
      return <span className="network-cell network-cell--band">{bandLabel(band)}</span>;
    },
  },
  {
    // 5 -- Security. Nine arms including the absence, all inside `SecurityChip` (D-87,
    // D-88): the label is what the operator reads, the engine's own value travels in
    // `title` and `data-security-class`. Not reimplemented here.
    id: "security_class",
    accessorKey: "security_class",
    header: "Security",
    meta: { widthVar: "--table-col-security", widthMode: "fixed", align: "left" },
    cell: ({ row }) => <SecurityChip value={row.original.security_class} />,
  },
  {
    // 6 -- PQC (07.2, PQC-02). The chip owns its tone table, its label and its absence
    // arm (D-165); the bucket and source travel verbatim in `data-pqc` and `title`.
    id: "pqc",
    accessorFn: (r) => r.pqc?.bucket ?? null,
    header: "PQC",
    meta: {
      widthVar: "--table-col-pqc",
      widthMode: "fixed",
      align: "left",
      headerTitle: PQC_HEADER_TITLE,
    },
    cell: ({ row }) => {
      const pqc = row.original.pqc as NetworkRow["pqc"] | undefined;
      return <PqcChip bucket={pqc?.bucket ?? null} source={pqc?.source ?? null} />;
    },
  },
  {
    // 7 -- PQ bits (07.2, PQC-06, D-154). Hidden by default (D-159). The figure-less
    // buckets get an UnknownValue carrying the builder's cause -- never a `0`.
    id: "pqc_bits",
    accessorFn: (r) => r.pqc?.bits ?? null,
    header: "PQ bits",
    meta: {
      widthVar: "--table-col-pqc-bits",
      widthMode: "fixed",
      align: "right",
      headerTitle: PQC_BITS_HEADER_TITLE,
    },
    cell: ({ row }) => {
      const built = pqcBitsCell(row.original.pqc);
      if (built.kind === "none") {
        return <UnknownValue title={built.title} />;
      }
      return (
        <span className="pqc-bits" title={built.title}>
          <span className={NUM_CELL} aria-hidden="true">
            {built.figure}
          </span>
          <span className="visually-hidden">{built.spoken}</span>
        </span>
      );
    },
  },
  {
    // 8 -- ≈ NIST level (07.2, PQC-07, D-157, D-158). Hidden by default (D-159).
    // `— (none)` is a KNOWN answer (Shor, or broken today) and is not an UnknownValue;
    // only an unclassified or unreported level is an absence.
    id: "pqc_nist",
    accessorFn: (r) => r.pqc?.nist ?? null,
    header: "≈ NIST level",
    meta: {
      widthVar: "--table-col-pqc-nist",
      widthMode: "fixed",
      align: "left",
      headerTitle: PQC_NIST_HEADER_TITLE,
    },
    cell: ({ row }) => {
      const built = pqcNistCell(row.original.pqc);
      if (built.kind === "unknown") {
        return <UnknownValue title={built.title} />;
      }
      const className = built.kind === "none" ? "pqc-nist pqc-nist--none" : "pqc-nist";
      return (
        <span className={className} title={built.title}>
          <span aria-hidden="true">{built.visible}</span>
          <span className="visually-hidden">{built.spoken}</span>
        </span>
      );
    },
  },
  {
    // PMF (25, NAT-04, D-607). Hidden by default. Never n/a for a parsed or unparsed
    // airodump or Kismet row (D-609); the na arm is defensive only.
    id: "pmf",
    accessorFn: (r) => r.pmf,
    header: "PMF",
    meta: { widthVar: "--table-col-pmf", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const kind = row.original.collector_kind === "kismet" ? "kismet" : "airodump";
      return (
        <FieldStateValue
          state={row.original.pmf}
          variant="cell"
          renderValue={(v) => <span className="network-cell">{pmfLabel(v)}</span>}
          valueTitle={(v) => pmfValueTitle(v, kind)}
          naTitle={NA_TITLE_PMF}
          unknownTitle={(reason) => pmfUnknownTitle(reason, kind)}
          unknownCause={(reason) => pmfCause(reason, kind)}
        />
      );
    },
  },
  {
    // 9 -- State (07.3, GEO-01/02, D-179..D-182). Visible by default (D-180), fixed at
    // 96px, hideable and server-sorted (D-181). Lays out `stateCell` only.
    id: "state",
    accessorFn: (r) => (r.geo as NetworkRow["geo"] | undefined)?.kind ?? null,
    header: "State",
    meta: {
      widthVar: "--table-col-state",
      widthMode: "fixed",
      align: "left",
      headerTitle: STATE_HEADER_TITLE,
    },
    cell: ({ row }) => {
      const geo = row.original.geo as NetworkRow["geo"] | undefined;
      const view = stateCell(geo, row.original.est_method, row.original.collector_kind);
      // Defensive: no `geo` on the row. ref-drive: 0.
      if (geo === undefined || geo === null) {
        return <UnknownValue title={view.title} />;
      }
      const className = Object.hasOwn(GEO_CLASS, geo.kind) ? GEO_CLASS[geo.kind] : GEO_CLASS_OTHER;
      // Unknown: the dash with its cause; the cause travels as an attribute VALUE only.
      if (view.kind === "unknown") {
        return (
          <span className={className} data-geo={geo.kind} data-geo-cause={view.cause ?? ""}>
            <UnknownValue title={view.title} />
          </span>
        );
      }
      if (view.kind === "state") {
        return (
          <span className={className} data-geo={geo.kind} title={view.title}>
            <span aria-hidden="true">{view.visible}</span>
            <span className="visually-hidden">{view.spoken}</span>
          </span>
        );
      }
      if (view.kind === "uncertain") {
        return (
          <span className={className} data-geo={geo.kind} title={view.title}>
            <span className="geo-cell__glyph" aria-hidden="true">
              {view.glyph}
            </span>
            <span className="geo-cell__text" aria-hidden="true">
              {view.visible}
            </span>
            <span className="visually-hidden">{view.spoken}</span>
          </span>
        );
      }
      // outside_us and an unrecognised kind: the visible text is read as is.
      return (
        <span className={className} data-geo={geo.kind} title={view.title}>
          {view.visible}
        </span>
      );
    },
  },
  {
    // 10 -- Collector (24, D-581). Hidden by default in the session table (DEFAULT_HIDE),
    // server-sorted by the derived key plan 24-10 serves. Plain Body text: the family badge
    // is a card element and is not repeated in a row. The label comes from the closed
    // COLLECTOR_LABEL map; a null or unmapped kind is an absence with its cause.
    id: "collector",
    accessorFn: (r) => r.collector_kind ?? null,
    header: COLLECTOR_HEADER,
    meta: { widthVar: "--table-col-collector", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const kind = row.original.collector_kind ?? null;
      const label = kind === null ? undefined : COLLECTOR_LABEL.get(kind);
      if (label === undefined) return <UnknownValue title={NO_COLLECTOR_TITLE} />;
      return <span className="network-cell">{label}</span>;
    },
  },
  {
    // 11 -- Kismet type (24, D-581). Hidden by default in the session table, server-sorted
    // (NULL last). Capture-authored text, so it renders through CaptureText (T-24-48). An
    // airodump row reads the locked n/a sentence, never blank and never the unknown dash
    // (T-24-49); a Kismet row with no stored type is an absence with its cause.
    id: "kismet_type",
    accessorFn: (r) => r.kismet_type ?? null,
    header: KISMET_TYPE_HEADER,
    meta: { widthVar: "--table-col-kismet-type", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const kind = row.original.collector_kind ?? null;
      const type = row.original.kismet_type ?? null;
      // Adapt the legacy wire shape into a FieldState (RESEARCH Pattern 2).
      const state: FieldState<string> =
        kind === "airodump"
          ? { state: "na", value: null, reason: "airodump" }
          : type === null
            ? { state: "unknown", value: null, reason: kind === "kismet" ? "none" : "no_collector" }
            : { state: "value", value: type, reason: null };
      return (
        <FieldStateValue
          state={state}
          variant="cell"
          renderValue={(v) => (
            <span className="network-cell">
              <CaptureText text={v} />
            </span>
          )}
          naTitle={KISMET_TYPE_NOT_CAPTURED_TITLE}
          unknownTitle={(reason) => (reason === "none" ? KISMET_TYPE_NONE_TITLE : NO_COLLECTOR_TITLE)}
          unknownCause={() => ""}
        />
      );
    },
  },
  {
    // Mobile (25, NAT-03, D-619, D-620). Hidden by default; airodump rows read the n/a
    // sentence. The title carries the span from the served span_m state.
    id: "mobile",
    accessorFn: (r) => r.mobile,
    header: "Mobile",
    meta: { widthVar: "--table-col-mobile", widthMode: "fixed", align: "left" },
    cell: ({ row }) => {
      const span = row.original.span_m;
      const spanM = span.state === "value" ? span.value : 0;
      return (
        <FieldStateValue
          state={row.original.mobile}
          variant="cell"
          renderValue={(v) => <span className="network-cell">{mobileWord(v)}</span>}
          valueTitle={(v) => mobileTitle(v, spanM)}
          naTitle={NA_TITLE_MOBILE}
          unknownTitle={mobileUnknownTitle}
          unknownCause={mobileCause}
        />
      );
    },
  },
  {
    // 12 -- Power. D-85: dBm, no bars. Stays LAST: D-100's survivor (07.2 § Page Layout).
    id: "best_power",
    accessorKey: "best_power",
    header: "Power",
    meta: { widthVar: "--table-col-power", widthMode: "fixed", align: "right" },
    cell: ({ row }) => {
      const power: number | null = row.original.best_power;
      // An absence, never a zero: `0 dBm` is an extraordinarily strong signal, so
      // coalescing here would state the loudest possible measurement for a row that
      // carries none. 0 ref-drive rows; `rowNullPower` is the only way to reach this.
      if (power === null) {
        return <UnknownValue title="no signal level is recorded for this row" />;
      }
      // D-301: airodump writes -1 when it has no level. Rendering `-1 dBm` would read as
      // the strongest signal in the table, so it is the same dash with its own cause.
      // The query results and the report run view reuse this cell by id.
      if (power === -1) return <UnknownValue title={NO_READING_REASON} />;
      // The unit is part of the figure and the cell holds NOTHING ELSE -- no glyph, no
      // bar, no second element (D-85).
      return <span className={NUM_CELL}>{`${power} dBm`}</span>;
    },
  },
];

/**
 * The columns the operator may hide (06.1 D-98): every column that is not the row
 * header, in column-definition order. Derived from `meta.rowHeader`, never from a
 * hard-coded id and never from `SORTABLE_IN_UI`. `tableState.ts` filters `?hide=` by
 * this list, which is what keeps `?hide=essid` from removing `<th scope="row">`.
 */
export const HIDEABLE_COLUMN_IDS: readonly string[] = networkColumns
  .filter((c) => c.meta?.rowHeader !== true)
  .map((c) => c.id as string);

/**
 * Column id -> header label, for copy that names a column (the picker, the disclosure).
 * A `Map`, so a lookup keyed by URL text cannot walk the prototype chain (T-06.1-02).
 */
export const COLUMN_LABELS: ReadonlyMap<string, string> = new Map(
  networkColumns.flatMap((c) =>
    typeof c.header === "string" && c.id !== undefined
      ? [[c.id, c.header] as [string, string]]
      : [],
  ),
);
