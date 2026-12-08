/**
 * The client sub-table renderers, extracted from NetworkDetail (Phase 13, D-344/D-345) so
 * the null-BSSID pseudo-AP page reuses them instead of forking. Every wire string is a
 * React TEXT child (D-120); no id, class or selector is built from wire text.
 */

import type { ClientObservation } from "../api/types.ts";
import {
  NA_TITLE_MOBILE,
  mobileCause,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
} from "../format/fieldState.ts";
import { NO_READING_REASON, probesCell, sortClients } from "../format/networkDetail.ts";
import { CaptureText } from "./CaptureText.tsx";
import { FieldStateValue } from "./FieldStateValue.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
import "./NetworkDetail.css";

/** The sub-table's header strings, shared with the phone-width term spans (D-304). */
const CLIENT_MAC_HEADER = "Client MAC";
const VENDOR_HEADER = "Vendor";
const POWER_HEADER = "Power";
const MOBILE_HEADER = "Mobile";
const PROBES_HEADER = "Probed SSIDs";

/*
 * D-304: each non-MAC cell leads with a `network-detail__term` span that labels its value
 * when the row is a stacked block below 640px. It repeats the column header verbatim, is
 * `aria-hidden` at every width (the header already names the cell for assistive tech), and
 * is `display: none` at 640px and wider.
 */

export interface ClientsTableProps {
  clients: ClientObservation[];
  /** The visible caption; supplied by the caller (no default copy lives here). */
  caption: string;
  /** The caption line shown above the empty-state sentence. */
  emptyCaption: string;
  /** The sentence shown when there are no clients. */
  emptyText: string;
}

/**
 * A real nested table: visible caption, `<th scope="col">`, no sort, no hover, no click.
 * Shared by the associated-clients sub-table and the null-BSSID pseudo-AP page.
 */
export function ClientsTable({ clients, caption, emptyCaption, emptyText }: ClientsTableProps) {
  if (clients.length === 0) {
    return (
      <div>
        <p className="network-detail__caption-line">{emptyCaption}</p>
        <p className="network-detail__muted">{emptyText}</p>
      </div>
    );
  }

  const ordered = sortClients(clients);

  return (
    // D-304: explicit roles at every width. Below 640 the CSS restyles this one DOM as
    // stacked blocks (`display: block`), which can drop the implicit table semantics.
    <table className="network-detail__clients" role="table">
      <caption>{caption}</caption>
      <colgroup>
        <col className="network-detail__col-mac" />
        <col className="network-detail__col-vendor" />
        <col className="network-detail__col-power" />
        <col className="network-detail__col-mobile" />
        <col />
      </colgroup>
      <thead role="rowgroup">
        <tr role="row">
          <th scope="col" role="columnheader">
            {CLIENT_MAC_HEADER}
          </th>
          <th scope="col" role="columnheader">
            {VENDOR_HEADER}
          </th>
          <th scope="col" role="columnheader" className="network-detail__power">
            {POWER_HEADER}
          </th>
          <th scope="col" role="columnheader">
            {MOBILE_HEADER}
          </th>
          <th scope="col" role="columnheader">
            {PROBES_HEADER}
          </th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {ordered.map((client, index) => (
          // A React key is not a DOM attribute, so a wire MAC in it builds no id, class
          // or selector (T-07-20). The index keeps it unique if a MAC ever repeats.
          <ClientRow key={`${index}-${client.mac}`} client={client} />
        ))}
      </tbody>
    </table>
  );
}

function ClientRow({ client }: { client: ClientObservation }) {
  return (
    <tr role="row">
      <td role="cell">
        <span className="network-detail__id">
          <span className="network-detail__mono">{client.mac}</span>
          {client.randomized ? (
            <span
              className="network-detail__tag"
              data-randomized="true"
              title="this client's MAC is randomized (locally administered)"
            >
              rand
            </span>
          ) : null}
        </span>
      </td>
      <td role="cell" className="network-detail__vendor">
        <span className="network-detail__term" aria-hidden="true">
          {VENDOR_HEADER}
        </span>
        <ClientVendor client={client} />
      </td>
      <td role="cell" className="network-detail__power">
        <span className="network-detail__term" aria-hidden="true">
          {POWER_HEADER}
        </span>
        {client.best_power === null ? (
          <UnknownValue title="no signal level is recorded for this client" />
        ) : client.best_power === -1 ? (
          <UnknownValue title={NO_READING_REASON} />
        ) : (
          <span className="network-detail__mono">{`${client.best_power} dBm`}</span>
        )}
      </td>
      <td role="cell" className="network-detail__mobile">
        <span className="network-detail__term" aria-hidden="true">
          {MOBILE_HEADER}
        </span>
        <ClientMobile client={client} />
      </td>
      <td role="cell" className="network-detail__probes">
        <span className="network-detail__term" aria-hidden="true">
          {PROBES_HEADER}
        </span>
        <ProbesCell client={client} />
      </td>
    </tr>
  );
}

/**
 * The Mobile cell (Phase 25, NAT-03, PAR-02; UI-SPEC 3b): the served state through the one
 * renderer. The span rides in the title; a span that is not a value leaves it at 0, which
 * only the value arm reads (a value state always comes with its span).
 */
function ClientMobile({ client }: { client: ClientObservation }) {
  const span = client.span_m;
  const spanM = span !== undefined && span.state === "value" ? span.value : 0;
  return (
    <FieldStateValue
      state={client.mobile}
      variant="cell"
      renderValue={(v) => mobileWord(v)}
      valueTitle={(v) => mobileTitle(v, spanM)}
      naTitle={NA_TITLE_MOBILE}
      unknownTitle={mobileUnknownTitle}
      unknownCause={mobileCause}
    />
  );
}

/**
 * D-119 (amended): a randomized MAC gets NO vendor lookup, and says so in a word. The
 * arm is chosen by the `randomized` FLAG, never by matching the engine's vendor string,
 * and it is not `UnknownValue`: nothing is unknown, no lookup was attempted.
 */
function ClientVendor({ client }: { client: ClientObservation }) {
  if (client.randomized) {
    return (
      <span
        className="network-detail__muted"
        title="no vendor lookup is attempted for a randomized MAC"
      >
        randomized
      </span>
    );
  }
  if (client.vendor === null) {
    return <UnknownValue title="no OUI match in the offline vendor table" />;
  }
  // The vendor's own `title` is the one wire string in an attribute; React escapes it.
  return <span title={client.vendor}>{client.vendor}</span>;
}

/**
 * The Probed SSIDs cell, decided by ONE builder over `(randomized, the response's
 * tally)` -- never by the Show probed SSIDs switch (D-125).
 *
 * Each ESSID is attacker-authored and is a React TEXT child in its own `<li>`, uncapped
 * and untruncated (D-120). No `∅` glyph and no `<hidden>` placeholder: those are AP
 * broadcast meanings and do not belong to a client's probe.
 */
function ProbesCell({ client }: { client: ClientObservation }) {
  const cell = probesCell(client.randomized, client.probes);

  if (cell.kind !== "list") {
    return (
      <span className="network-detail__muted" title={cell.title}>
        {cell.text}
      </span>
    );
  }

  return (
    <ul className="probe-list">
      {cell.essids.map((essid, index) => (
        <li key={index}>
          {essid === "" ? (
            <span
              className="network-detail__muted"
              title="this client sent a probe with an empty ESSID"
            >
              {"<empty>"}
            </span>
          ) : (
            // D-370: a probed name is attacker-authored; isolate and escape it.
            <CaptureText text={essid} />
          )}
        </li>
      ))}
    </ul>
  );
}
