/**
 * `networkColumns` -- the ten-column contract (six from BUILD-SPEC 8.2, three PQC
 * columns from 07.2 A-07.2-1, the State column from 07.3 A-07.3-1), the State cell's
 * layout and class-safety rows (D-179, D-182, T-07.3-27), the PQC cells' honesty rows (never `0`, never `Level 0`,
 * never a bare `L1`; T-07.2-30), D-84's two cause-naming titles, the
 * `unknown`/`null` split, D-85's dBm-without-bars, and the S-6 no-coordinates census
 * (TBL-03, TBL-04, T-06-32, T-06-33, T-06-34, T-06-35).
 *
 * **WHY THE HEADER AND SORT-ID ASSERTIONS COMPARE ORDERED ARRAYS.** This is the standing
 * rule `SessionList.test.tsx` records for D-12's ordering and it transfers verbatim: an
 * unordered `toContain` per name passes against EVERY permutation, and a permutation is
 * the defect. BUILD-SPEC 8.2 fixes the ORDER, so the order is what the assertion has to
 * see. The length assertion comes FIRST, before any absence claim, so "none of `bssid`,
 * `first_seen`, `last_seen` is present" cannot be satisfied by an empty array.
 *
 * **WHY THE TWO-TITLES TEST MAKES THREE ASSERTIONS AND NOT ONE.** D-84 is the rule most
 * easily lost in this phase, and each single assertion is separately insufficient:
 *   - the INEQUALITY alone passes over two equally-wrong sentences ("unknown A" vs
 *     "unknown B"), which names no cause at all;
 *   - the two EXACT-STRING checks alone would both pass against a uniformly-broken
 *     implementation only if the implementation were broken identically -- which is
 *     exactly the collapse being guarded, so they are kept AND the inequality is kept.
 * That pairing is the phase's hazard shape 4 (a criterion satisfied by a uniformly-broken
 * implementation) closed by a contrast arm.
 *
 * **WHY `rowNullBand` AND NOT AN INLINE `{...rowNamed, band: null}`.** 06-02 Task 2 added
 * the named fixture and 06-02 Task 3 guards the fixture set for distinctness. An inline
 * override is INVISIBLE to that guard, which exists precisely to stop two fixtures
 * silently collapsing onto the same branch. The inline spread below in the S-6 census is
 * NOT a branch fixture -- it perturbs two fields the renderer must never read at all --
 * so it is outside the guard's subject by construction.
 *
 * **NO ASSERTION HERE READS `container.textContent` AT THE WHOLE-CONTAINER LEVEL**, and
 * none greps the repository. Every absence claim names a specific node or attribute set
 * and is preceded by a positive assertion proving that subject is live.
 *
 * WHAT THIS FILE DOES NOT COVER. It builds no table instance. `manualSorting` /
 * `manualFiltering` / `manualPagination`, the header `<button>`, `aria-sort` and the
 * `<th scope="row">` wrapper are plan 06-13's subject; this file's subject is the column
 * DEFINITIONS.
 *
 * REF-DRIVE BACKING, per arm -- so nobody mistakes a fixture-only branch for a measured one:
 *   `channel: null` 85 rows (REF-DRIVE-BACKED) - `vendor: null` 45 rows (REF-DRIVE-BACKED) -
 *   `band: "unknown"` 85 rows (REF-DRIVE-BACKED) - `band: null` 0 rows (FIXTURE-ONLY;
 *   `band_of()` never returns `None`) - `best_power: null` 0 rows (FIXTURE-ONLY).
 */

import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { CellContext, ColumnDef } from "@tanstack/react-table";

import { COLUMN_LABELS, HIDEABLE_COLUMN_IDS, networkColumns } from "./columns.tsx";
import { SORTABLE_IN_UI } from "./vocabulary.ts";
import type { NetworkRow } from "../api/types.ts";
import { NO_READING_REASON, pqcBitsCell, pqcNistCell } from "../format/networkDetail.ts";
import { queryColumns } from "./queryColumns.tsx";
import type { QueryRow } from "../api/types.ts";
import tokensCss from "../styles/tokens.css?raw";
import pqcChipCss from "../components/PqcChip.css?raw";
import geoCellCss from "../components/GeoCell.css?raw";
import globalCss from "../styles/global.css?raw";
import type { GeoAttribution, PqcDetail } from "../api/types.ts";
import { ABSENT_GEO_TITLE, STATE_HEADER_TITLE, stateCell } from "../format/geo.ts";
import {
  geoOf,
  geoOtherKind,
  geoOutside,
  geoStateMeasured,
  geoUncertainOutside,
  geoUncertainTwo,
  geoUnknownNeverSighted,
  geoUnknownNotPlaced,
  geoUnknownNullCause,
  pqcBrokenMultiPath,
  pqcBrokenOpen,
  pqcBrokenOpenIeNone,
  pqcBrokenTkipOnly,
  pqcBrokenWep,
  pqcBrokenWpaNoCipher,
  pqcConflict,
  pqcIeNoneConflict,
  pqcResolvedByIe,
  pqcRowView,
  pqcSafeFixture,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownCmac,
  pqcUnknownNoEvidence,
  pqcUnknownWpaNoCipherFlip,
  pqcUnrecognisedBucket,
  pqcVulnerableEnterpriseOpen,
  pqcVulnerableTransition,
  pqcWeakened128,
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakenedNullBits,
  notLocatedKismetRow,
  rowNamed,
  rowNullBand,
  rowNullChannel,
  rowNullPower,
  rowNullVendor,
} from "../test/fixtures.ts";

/* ------------------------------------------------------------------ helpers */

/** The column with this `id`, or a loud failure -- never `undefined` flowing on. */
function columnById(id: string): ColumnDef<NetworkRow> {
  const found = networkColumns.find((column) => column.id === id);
  if (found === undefined) throw new Error(`no column with id ${id}`);
  return found;
}

/**
 * Invoke one column's cell renderer against a fixture row.
 *
 * The cast is to the library's own `CellContext`, and the object carries only what the
 * renderers read (`row.original`). Building a real table instance to reach ten pure
 * functions would make this file a test of TanStack rather than of the definitions.
 */
function cellOf(column: ColumnDef<NetworkRow>, row: NetworkRow): ReactNode {
  const template = column.cell;
  if (typeof template !== "function") {
    throw new Error(`column ${String(column.id)} has no cell renderer`);
  }
  return template({ row: { original: row } } as unknown as CellContext<NetworkRow, unknown>);
}

/** Render one column's cell and hand back its container. */
function renderCell(id: string, row: NetworkRow): HTMLElement {
  const { container } = render(<div data-col={id}>{cellOf(columnById(id), row)}</div>);
  return container;
}

/**
 * The `[data-col]` wrapper this file puts around each rendered cell.
 *
 * **Reached by `firstElementChild`, never by a `>` combinator.** MEASURED in this repo:
 * `container.querySelector("[data-col] > *")` returns the node for the FIRST such render
 * in a test and `null` for every later one, while `container.innerHTML` shows the node
 * plainly -- jsdom's selector engine, not a rendering fault. A helper that silently
 * returns `null` would turn every assertion built on it into a false RED, which is the
 * phase's standing hazard in its inverse shape.
 */
function cellWrapper(container: HTMLElement): HTMLElement {
  const wrapper = container.querySelector<HTMLElement>("[data-col]");
  expect(wrapper).not.toBeNull();
  return wrapper as HTMLElement;
}

/** The single element a cell renderer produced. */
function cellNode(container: HTMLElement): HTMLElement {
  const node = cellWrapper(container).firstElementChild;
  expect(node).not.toBeNull();
  return node as HTMLElement;
}

/** Render ALL TEN cells of one row, each under its own `data-col` wrapper. */
function renderRow(row: NetworkRow): HTMLElement {
  const { container } = render(
    <>
      {networkColumns.map((column) => (
        <div key={String(column.id)} data-col={String(column.id)}>
          {cellOf(column, row)}
        </div>
      ))}
    </>,
  );
  return container;
}

/** The `UnknownValue` node in a rendered cell, asserted present. */
function unknownIn(container: HTMLElement): HTMLElement {
  const node = container.querySelector<HTMLElement>("span.unknown");
  expect(node).not.toBeNull();
  return node as HTMLElement;
}

/* ------------------------------------------------- the ten-column contract */

describe("the ten-column contract (BUILD-SPEC 8.2 + 07.2 A-07.2-1 + 07.3 A-07.3-1, D-159, D-179)", () => {
  it("has exactly ten columns whose headers are the spec's, in the spec's order", () => {
    // Length FIRST: every absence claim below rests on the array being the right size.
    expect(networkColumns).toHaveLength(14);

    // ORDERED array, not ten `toContain`s -- a permutation is the defect. State sits
    // after the PQC block and before Power (07.3 § Page Layout), so Power stays last.
    expect(networkColumns.map((column) => column.header)).toEqual([
      "SSID",
      "Vendor",
      "Channel",
      "Band",
      "Security",
      "PQC",
      "PQ bits",
      "≈ NIST level",
      "PMF",
      "State",
      "Collector",
      "Kismet type",
      "Mobile",
      "Power",
    ]);
  });

  it("exposes exactly the ten SORTABLE_IN_UI sort ids, in order, and none of the API's other three", () => {
    const ids = networkColumns.map((column) => column.id);

    expect(ids).toHaveLength(14);
    // A LITERAL first, so the order is pinned even if SORTABLE_IN_UI drifts with it.
    expect(ids).toEqual([
      "essid",
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
      "best_power",
    ]);
    expect(ids).toEqual([...SORTABLE_IN_UI]);

    // The absence claim, guarded by the two assertions above: the API sorts thirteen
    // keys and these three have no header in this view.
    for (const absent of ["bssid", "first_seen", "last_seen"]) {
      expect(ids).not.toContain(absent);
    }
  });

  it("declares a width token and an alignment per column, with the three numeric columns right-aligned", () => {
    // jsdom loads NO stylesheet, so a width and an alignment are invisible here. The
    // token NAME and the alignment travel on `meta`, which is what makes both assertable.
    expect(networkColumns.map((column) => column.meta?.widthVar)).toEqual([
      "--table-ssid-min",
      "--table-col-vendor",
      "--table-col-channel",
      "--table-col-band",
      "--table-col-security",
      "--table-col-pqc",
      "--table-col-pqc-bits",
      "--table-col-pqc-nist",
      "--table-col-pmf",
      "--table-col-state",
      "--table-col-collector",
      "--table-col-kismet-type",
      "--table-col-mobile",
      "--table-col-power",
    ]);

    expect(networkColumns.map((column) => column.meta?.widthMode)).toEqual([
      "min",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
      "fixed",
    ]);

    expect(networkColumns.map((column) => column.meta?.align)).toEqual([
      "left",
      "left",
      "right",
      "left",
      "left",
      "left",
      "right",
      "left",
      "left",
      "left",
      "left",
      "left",
      "left",
      "right",
    ]);
  });

  it("marks the SSID column, and only it, as the row header", () => {
    const flagged = networkColumns.filter((column) => column.meta?.rowHeader === true);

    expect(flagged).toHaveLength(1);
    expect(flagged[0]?.id).toBe("essid");
  });
});

/* ------------------------------------------------ D-84: two different causes */

describe("D-84 -- a null channel and a null vendor name two unrelated causes", () => {
  it("renders two UnknownValues whose titles are different sentences", () => {
    const channelTitle = unknownIn(renderCell("channel", rowNullChannel)).getAttribute("title");
    const vendorTitle = unknownIn(renderCell("vendor", rowNullVendor)).getAttribute("title");

    // Non-empty subjects first: a pair of nulls would satisfy nothing below honestly.
    expect(channelTitle).toBeTruthy();
    expect(vendorTitle).toBeTruthy();

    // ARM 1 -- the inequality. Alone it passes over two equally-wrong sentences.
    expect(channelTitle).not.toBe(vendorTitle);

    // ARM 2 and 3 -- each exact sentence, verbatim from the copywriting contract.
    expect(channelTitle).toBe(
      "channel -1: data frames only, no beacon carried a channel",
    );
    expect(vendorTitle).toBe("no OUI match in the offline vendor table");

    // And neither is the generic word on its own, which is the collapse D-84 forbids.
    expect(channelTitle).not.toBe("unknown");
    expect(vendorTitle).not.toBe("unknown");
  });

  it("renders the bare integer and the vendor string when they are present", () => {
    // The contrast arm: without it the two title assertions above would have no proof
    // that the non-null path renders anything at all.
    const channelCell = cellNode(renderCell("channel", rowNamed));
    expect(channelCell.textContent).toBe("6");
    expect(channelCell.className).toContain("network-cell--num");

    const vendorCell = cellNode(renderCell("vendor", rowNamed));
    expect(vendorCell.textContent).toBe("NETGEAR");
    // The cell truncates, so the full value rides in `title` (T-06-30).
    expect(vendorCell.getAttribute("title")).toBe("NETGEAR");
  });
});

/* ---------------------------------------- `unknown` is a value, `null` is not */

describe("the band column keeps the stored `unknown` and the absent `null` apart", () => {
  it("renders the WORD for band `unknown` and the DASH for band null, and they differ", () => {
    // `band: "unknown"` is a MEASURED classification on 85 ref-drive rows. The inline
    // spread here is the stored-value arm, whose named counterpart is `rowNamed`'s
    // `"2.4"`; the ABSENT arm below uses the named fixture, as the guard requires.
    const storedContainer = renderCell("band", { ...rowNamed, band: "unknown" });
    const storedCell = cellNode(storedContainer);
    expect(storedCell.textContent).toBe("Unknown");
    // It is NOT an `UnknownValue`: the row was classified, so it gets no dash.
    expect(storedContainer.querySelector("span.unknown")).toBeNull();

    // `band: null` -- `rowNullBand`, the NAMED fixture 06-02 added for exactly this.
    const absentContainer = renderCell("band", rowNullBand);

    // THE SPLIT ITSELF, ASSERTED FIRST AND OVER THE CELL'S TEXT rather than over the
    // dash node. The ordering is deliberate: read through `unknownIn` first and a
    // collapse reddens on "expected null not to be null" -- a true failure whose message
    // names the missing node instead of the collapse. Over the text, the same mutation
    // reddens as `expected 'Unknown' not to be 'Unknown'`, which says what went wrong.
    const absentText = cellWrapper(absentContainer).textContent;
    expect(absentText).not.toBe(storedCell.textContent);
    expect(absentText).not.toBe("Unknown");

    // ...and the absence renders `UnknownValue`'s dash, carrying its own cause.
    const absentNode = unknownIn(absentContainer);
    expect(absentNode.textContent).toBe("—");
    expect(absentNode.getAttribute("title")).toBe("no band is recorded for this row");
  });

  it("renders the two real bands with their units written out", () => {
    expect(cellNode(renderCell("band", rowNamed)).textContent).toBe("2.4 GHz");
    expect(cellNode(renderCell("band", { ...rowNamed, band: "5" })).textContent).toBe(
      "5 GHz",
    );
  });
});

/* ------------------------------------------------------ D-85: dBm, not bars */

describe("D-85 -- power reads dBm, carries no glyph, and a null is not a zero", () => {
  it("renders `-42 dBm` for a measured power", () => {
    const cell = cellNode(renderCell("best_power", rowNamed));

    expect(cell.textContent).toBe("-42 dBm");
    expect(cell.className).toContain("network-cell--num");
  });

  it("renders an absence for a null power, and never `0 dBm`", () => {
    // The live subject first -- the absence claim below needs a demonstrably real one.
    expect(cellNode(renderCell("best_power", rowNamed)).textContent).toBe("-42 dBm");

    const container = renderCell("best_power", rowNullPower);
    const node = unknownIn(container);
    expect(node.textContent).toBe("—");
    expect(node.getAttribute("title")).toBe("no signal level is recorded for this row");

    // `0 dBm` is an extraordinarily strong signal, not a missing one. Scoped to the
    // cell's own subtree, never to the whole container's text.
    const cellText = cellWrapper(container).textContent ?? "";
    expect(cellText).not.toContain("0 dBm");
    expect(cellText).not.toBe("0");
  });

  it("puts nothing but the figure in the power cell -- no signal-bar glyph", () => {
    const cell = cellNode(renderCell("best_power", rowNamed));

    // Positive control: the subject exists and holds the figure.
    expect(cell.textContent).toBe("-42 dBm");
    // ...and holds no child element at all. A bar, a meter or an svg would be one.
    expect(cell.querySelectorAll("*")).toHaveLength(0);
  });
});

/* ------------------------------------------- D-301: airodump -1 dBm is no reading */

describe("D-301 -- airodump's -1 dBm renders as no reading, never as the strongest signal", () => {
  const rowMinusOne: NetworkRow = { ...rowNamed, best_power: -1 };

  it("renders the UnknownValue dash titled with the no-reading reason", () => {
    // Live subject first: a real reading still renders its figure.
    expect(cellNode(renderCell("best_power", rowNamed)).textContent).toBe("-42 dBm");

    const container = renderCell("best_power", rowMinusOne);
    const node = unknownIn(container);
    expect(node.textContent).toBe("—");
    expect(node.getAttribute("title")).toBe(NO_READING_REASON);
    expect(NO_READING_REASON).toBe("airodump reported -1 dBm: no reading");
    expect(cellWrapper(container).textContent).not.toContain("-1 dBm");
  });

  it("keeps the null arm's own title (unchanged)", () => {
    const node = unknownIn(renderCell("best_power", rowNullPower));
    expect(node.getAttribute("title")).toBe("no signal level is recorded for this row");
  });

  it("the query results' Power column (and so the report run view) renders the same dash", () => {
    const def = queryColumns.find((c) => c.id === "best_power");
    expect(def).toBeDefined();
    const template = def?.cell as (ctx: { row: { original: QueryRow } }) => ReactNode;
    const row = { ...rowMinusOne, session_id: 7, session_key: "k7", session_name: "Run" } as QueryRow;
    const { container } = render(<div data-col="best_power">{template({ row: { original: row } })}</div>);
    const node = unknownIn(container);
    expect(node.textContent).toBe("—");
    expect(node.getAttribute("title")).toBe(NO_READING_REASON);
    expect(cellWrapper(container).textContent).not.toContain("-1 dBm");
  });
});

/* --------------------------------------------------- the mounted components */

describe("the SSID and Security cells mount the components that already own their rules", () => {
  it("renders `SsidCell` for the SSID column", () => {
    const container = renderCell("essid", rowNamed);

    expect(container.querySelector(".ssid-cell")).not.toBeNull();
    expect(container.querySelector("[data-essid-state]")?.getAttribute("data-essid-state")).toBe(
      "named",
    );
  });

  it("renders `SecurityChip`, with D-88's two hooks intact", () => {
    const chip = renderCell("security_class", rowNamed).querySelector(".security-chip");

    expect(chip).not.toBeNull();
    expect(chip?.getAttribute("data-security-class")).toBe("wpa2");
    expect(chip?.getAttribute("title")).toBe("security_class: wpa2");
  });
});

/* --------------------------------------------------- S-6: the coordinate census */

// Exact doubles built from an integer and a scale (a / 10 ** k is the same double as the
// decimal literal), so no coordinate-shaped literal appears in source.
const LAT_SENTINEL = 417355987 / 10 ** 7;
const LON_SENTINEL = 1118344123 / 10 ** 7;

describe("S-6 -- no coordinate and no serialised row reaches the DOM", () => {
  /** Distinctive digits nothing else in the row can produce. */
  const probe: NetworkRow = {
    ...rowNamed,
    est_lat: LAT_SENTINEL,
    est_lon: -LON_SENTINEL,
    est_method: "trilateration_sentinel",
    err_m: 987654,
  };

  it("renders the row's ten cells without any of its position fields", () => {
    const container = renderRow(probe);
    const markup = container.innerHTML;

    // POSITIVE CONTROL, first: the search is looking at real markup. If this fails,
    // every absence claim below is vacuous.
    expect(markup).toContain("ref-drive Guest");
    expect(markup.length).toBeGreaterThan(100);

    for (const leak of [
      String(LAT_SENTINEL),
      String(LON_SENTINEL),
      "trilateration_sentinel",
      "987654",
    ]) {
      expect(markup).not.toContain(leak);
    }
  });

  it("parks no serialised row in any `data-*` attribute of any rendered cell", () => {
    const container = renderRow(probe);

    // Every element the TEN CELL RENDERERS produced -- the `[data-col]` wrappers are
    // this test's own scaffolding and are deliberately outside the subject.
    const nodes = Array.from(container.querySelectorAll("[data-col]")).flatMap(
      (wrapper) => Array.from(wrapper.querySelectorAll("*")),
    );
    const dataValues = nodes.flatMap((node) =>
      Array.from(node.attributes)
        .filter((attribute) => attribute.name.startsWith("data-"))
        .map((attribute) => attribute.value),
    );

    // POSITIVE CONTROL: there ARE `data-*` attributes here (`data-essid-state`,
    // `data-security-class`), so the census below has a live subject rather than an
    // empty list that would pass for the wrong reason.
    expect(nodes.length).toBeGreaterThan(0);
    expect(dataValues.length).toBeGreaterThan(0);
    expect(dataValues).toContain("named");

    for (const value of dataValues) {
      expect(value).not.toContain("{");
      expect(value).not.toContain("est_lat");
      expect(value).not.toContain(String(LAT_SENTINEL));
    }
  });

  it("renders nothing for `locally_admin`, `bssid` or the two timestamps", () => {
    const markup = renderRow({ ...probe, locally_admin: true }).innerHTML;

    // POSITIVE CONTROL again, over the same markup.
    expect(markup).toContain("NETGEAR");

    // D-86: the `rand` tag is Phase 7's, with the rest of its disclosure.
    expect(markup).not.toContain("rand");
    // `bssid` is searchable and is Phase 7's expanded row; it has no column here.
    expect(markup).not.toContain(rowNamed.bssid);
    expect(markup).not.toContain("1758074520");
  });
});

describe("the hideable allowlist and header labels (06.1 D-98, T-06.1-01, T-06.1-02)", () => {
  // Every expected value below is a LITERAL. Recomputing it from `networkColumns` would
  // make the test agree with whatever the code under test does, which proves nothing.

  it("HIDEABLE_COLUMN_IDS is the nine non-row-header ids, in column-definition order, Power last", () => {
    // Length FIRST, so the essid absence claim below cannot pass over an empty list.
    expect(HIDEABLE_COLUMN_IDS).toHaveLength(13);
    expect([...HIDEABLE_COLUMN_IDS]).toEqual([
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
      "best_power",
    ]);
    // D-100's survivor is the LAST entry: Power stays last (UI-SPEC § Page Layout).
    expect(HIDEABLE_COLUMN_IDS[HIDEABLE_COLUMN_IDS.length - 1]).toBe("best_power");
    expect(HIDEABLE_COLUMN_IDS).not.toContain("essid");
  });

  it("COLUMN_LABELS maps every column id to its header, in order, as a Map", () => {
    expect(COLUMN_LABELS).toBeInstanceOf(Map);
    expect([...COLUMN_LABELS.entries()]).toEqual([
      ["essid", "SSID"],
      ["vendor", "Vendor"],
      ["channel", "Channel"],
      ["band", "Band"],
      ["security_class", "Security"],
      ["pqc", "PQC"],
      ["pqc_bits", "PQ bits"],
      ["pqc_nist", "≈ NIST level"],
      ["pmf", "PMF"],
      ["state", "State"],
      ["collector", "Collector"],
      ["kismet_type", "Kismet type"],
      ["mobile", "Mobile"],
      ["best_power", "Power"],
    ]);
  });

  it("COLUMN_LABELS is prototype-inert: a URL-supplied key reaches no inherited member", () => {
    // Guard: the Map is live, so the two absence claims below are not vacuous.
    expect(COLUMN_LABELS.get("vendor")).toBe("Vendor");
    expect(COLUMN_LABELS.get("__proto__")).toBeUndefined();
    expect(COLUMN_LABELS.has("constructor")).toBe(false);
  });

  it("gives EVERY column an explicit string id and a string header (06.1 review WR-01)", () => {
    // Column-model membership (the id) and a printable label (the header) are two facts;
    // this pins both for every column, whatever the count, so a column added with no
    // `id` (TanStack would key it by `accessorKey`, the allowlist by `undefined`) or with
    // a JSX / render-function header (no `COLUMN_LABELS` entry, raw id shown as its label)
    // fails here rather than surfacing as wrong copy in the picker or the disclosure.
    // Guard: the column list is non-empty, so `every` below is not vacuously true.
    expect(networkColumns.length).toBeGreaterThan(0);
    const bad = networkColumns
      .filter((column) => typeof column.id !== "string" || typeof column.header !== "string")
      .map((column) => String(column.id));
    expect(bad).toEqual([]);
    expect([...COLUMN_LABELS.keys()]).toEqual(networkColumns.map((column) => column.id));
  });

  it("marks SSID enableHiding:false and leaves every other column unset", () => {
    expect(networkColumns).toHaveLength(14);
    expect(networkColumns.map((column) => column.enableHiding)).toEqual([
      false,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
    ]);
  });
});

/* ------------------------------------------------- 07.2: the three PQC columns */

/** A row carrying this verdict's ROW surface (`backend/pqc.py::row_view`). */
function rowWithPqc(detail: PqcDetail): NetworkRow {
  return { ...rowNamed, pqc: pqcRowView(detail) };
}

/**
 * Every PQC fixture, by name. The census rows below walk ALL of them, so a figure-less
 * bucket added later without an arm here still reaches the "never 0 / never Level" claim.
 */
const PQC_FIXTURES: Record<string, PqcDetail> = {
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakened128,
  pqcVulnerableTransition,
  pqcVulnerableEnterpriseOpen,
  pqcBrokenOpen,
  pqcBrokenOpenIeNone,
  pqcBrokenWep,
  pqcBrokenTkipOnly,
  pqcBrokenWpaNoCipher,
  pqcBrokenMultiPath,
  pqcSafeFixture,
  pqcUnknownNoEvidence,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownCmac,
  pqcUnknownWpaNoCipherFlip,
  pqcResolvedByIe,
  pqcConflict,
  pqcIeNoneConflict,
  pqcUnrecognisedBucket,
  pqcWeakenedNullBits,
};
const PQC_FIXTURE_ROWS = Object.entries(PQC_FIXTURES);

describe("07.2 header titles live on the column definitions (UI-SPEC § 2, D-156, D-158)", () => {
  it("carries the exact UI-SPEC § 2 title on PQC, PQ bits and ≈ NIST level", () => {
    expect(columnById("pqc").meta?.headerTitle).toBe(
      "Post-quantum risk, decided from the key establishment this network advertises. Public-key exchanges (WPA3-SAE, OWE, 802.1X/Enterprise) fall to Shor's algorithm, so they are more exposed here than WPA2-PSK, whose symmetric key Grover's algorithm only weakens.",
    );
    expect(columnById("pqc_bits").meta?.headerTitle).toBe(
      "Effective post-quantum strength in bits: the weakest cipher a client can negotiate, with its key length halved by an idealised Grover search. Shown only where key establishment is symmetric (PSK). A public-key exchange falls to Shor's algorithm and a broken network has no strength to quote, so neither gets a figure. ≈ marks a figure read from airodump's CSV, where the cipher's key size was not captured. Sorts weakest first; unknown sorts last.",
    );
    // D-158: the interpretation framing opens the NIST title.
    expect(columnById("pqc_nist").meta?.headerTitle).toBe(
      "An interpretation, not an assessment. NIST defined its security levels for candidate post-quantum algorithms, benchmarked against AES key search (L1 = AES-128, L5 = AES-256). No network here was assessed against a NIST process. The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer. — (none) means the key exchange falls to Shor's algorithm, or the network is broken today.",
    );
  });

  it("gives the six pre-07.2 columns no headerTitle", () => {
    const titled = networkColumns
      .filter((column) => column.meta?.headerTitle !== undefined)
      .map((column) => column.id);
    // Positive and exact: the three PQC columns and 07.3's State, and only them.
    expect(titled).toEqual(["pqc", "pqc_bits", "pqc_nist", "state"]);
  });
});

describe("07.2 PQC column -- mounts PqcChip (PQC-02)", () => {
  it("renders the chip with data-pqc = bucket and the bucket/source title", () => {
    const chip = renderCell("pqc", rowWithPqc(pqcVulnerableTransition)).querySelector(
      ".pqc-chip",
    );
    expect(chip).not.toBeNull();
    expect(chip?.getAttribute("data-pqc")).toBe("quantum_vulnerable");
    expect(chip?.getAttribute("title")).toBe(
      `pqc: quantum_vulnerable; source: ${pqcVulnerableTransition.source}`,
    );
  });

  it("renders the default row's beacon-sourced weakened chip", () => {
    const chip = renderCell("pqc", rowNamed).querySelector(".pqc-chip");
    expect(chip?.getAttribute("data-pqc")).toBe("quantum_weakened");
    expect(chip?.getAttribute("title")).toBe("pqc: quantum_weakened; source: beacon_ie");
  });

  it("renders the chip's UnknownValue, not a chip, for a row with no verdict", () => {
    const row = { ...rowNamed, pqc: undefined } as unknown as NetworkRow;
    const container = renderCell("pqc", row);
    expect(container.querySelector(".pqc-chip")).toBeNull();
    expect(unknownIn(container).getAttribute("title")).toBe(
      "the server returned no post-quantum bucket for this row",
    );
  });
});

describe("07.2 PQ bits column -- the builder's figure, never a zero (PQC-06, D-154)", () => {
  it("renders `64` aria-hidden in a mono cell, `64 bits` spoken, with the builder's title", () => {
    const container = renderCell("pqc_bits", rowWithPqc(pqcWeakenedBeacon));
    const built = pqcBitsCell(pqcRowView(pqcWeakenedBeacon));
    expect(built.kind).toBe("figure");

    const visible = container.querySelector<HTMLElement>('[aria-hidden="true"]');
    expect(visible?.textContent).toBe("64");
    expect(visible?.className).toContain("network-cell--num");
    expect(container.querySelector(".visually-hidden")?.textContent).toBe("64 bits");
    expect(cellNode(container).getAttribute("title")).toBe(built.title);
    expect(container.querySelector("span.unknown")).toBeNull();
  });

  it("renders `≈64` / `about 64 bits` for a CSV-approximate figure", () => {
    const container = renderCell("pqc_bits", rowWithPqc(pqcWeakenedCsv));
    expect(container.querySelector('[aria-hidden="true"]')?.textContent).toBe("≈64");
    expect(container.querySelector(".visually-hidden")?.textContent).toBe("about 64 bits");
    expect(cellNode(container).getAttribute("title")).toBe(
      pqcBitsCell(pqcRowView(pqcWeakenedCsv)).title,
    );
  });

  it.each([
    ["quantum_vulnerable", pqcVulnerableTransition],
    ["broken_today", pqcBrokenOpen],
    ["broken_today (wpa_no_cipher)", pqcBrokenWpaNoCipher],
    ["unknown", pqcUnknownNoEvidence],
    ["weakened with null bits", pqcWeakenedNullBits],
  ])("renders an UnknownValue carrying the builder's title for %s", (_name, detail) => {
    const container = renderCell("pqc_bits", rowWithPqc(detail));
    const built = pqcBitsCell(pqcRowView(detail));
    expect(built.kind).toBe("none");
    expect(unknownIn(container).getAttribute("title")).toBe(built.title);
    expect(container.querySelector(".visually-hidden")).toBeNull();
  });

  it("census: no PQ bits cell over any PQC fixture reads `0`", () => {
    expect(PQC_FIXTURE_ROWS.length).toBeGreaterThanOrEqual(22);
    let figures = 0;
    for (const [name, detail] of PQC_FIXTURE_ROWS) {
      const container = renderCell("pqc_bits", rowWithPqc(detail));
      const text = cellWrapper(container).textContent ?? "";
      expect(text, name).not.toBe("0");
      expect(text, name).not.toContain("0 bits");
      if (container.querySelector('[aria-hidden="true"]') !== null) figures += 1;
    }
    // Live subject: the census saw real figures as well as absences.
    expect(figures).toBeGreaterThan(0);
  });
});

describe("07.2 ≈ NIST level column -- `≈ L1`, `— (none)`, or an absence (PQC-07, D-157)", () => {
  it("renders `≈ L1` aria-hidden with `roughly NIST level 1` spoken, and the builder's title", () => {
    const container = renderCell("pqc_nist", rowWithPqc(pqcWeakenedBeacon));
    const built = pqcNistCell(pqcRowView(pqcWeakenedBeacon));
    expect(built.kind).toBe("level");

    const node = cellNode(container);
    expect(node.className).toContain("pqc-nist");
    expect(node.className).not.toContain("pqc-nist--none");
    expect(node.getAttribute("title")).toBe(built.title);
    expect(node.querySelector('[aria-hidden="true"]')?.textContent).toBe("≈ L1");
    expect(node.querySelector(".visually-hidden")?.textContent).toBe("roughly NIST level 1");
  });

  it("renders `— (none)` as a known answer, NOT an UnknownValue, with distinct titles per bucket", () => {
    const vuln = renderCell("pqc_nist", rowWithPqc(pqcVulnerableTransition));
    const broken = renderCell("pqc_nist", rowWithPqc(pqcBrokenOpen));
    const titles: (string | null)[] = [];

    for (const container of [vuln, broken]) {
      const node = container.querySelector<HTMLElement>(".pqc-nist.pqc-nist--none");
      expect(node).not.toBeNull();
      expect(node?.querySelector('[aria-hidden="true"]')?.textContent).toBe("— (none)");
      expect(node?.querySelector(".visually-hidden")?.textContent).toBe("no NIST equivalent");
      expect(container.querySelector("span.unknown")).toBeNull();
      titles.push(node?.getAttribute("title") ?? null);
    }
    expect(titles[0]).toBe(pqcNistCell(pqcRowView(pqcVulnerableTransition)).title);
    expect(titles[1]).toBe(pqcNistCell(pqcRowView(pqcBrokenOpen)).title);
    expect(titles[0]).toBeTruthy();
    expect(titles[0]).not.toBe(titles[1]);
  });

  it("renders an UnknownValue with the builder's title for an unclassified network", () => {
    const container = renderCell("pqc_nist", rowWithPqc(pqcUnknownNoEvidence));
    const built = pqcNistCell(pqcRowView(pqcUnknownNoEvidence));
    expect(built.kind).toBe("unknown");
    expect(unknownIn(container).getAttribute("title")).toBe(built.title);
    expect(container.querySelector(".pqc-nist")).toBeNull();
  });

  it("census: no NIST cell over any PQC fixture says `Level`, `0`, or a bare `L1` / `L5`", () => {
    expect(PQC_FIXTURE_ROWS.length).toBeGreaterThanOrEqual(22);
    const seen = new Set<string>();
    for (const [name, detail] of PQC_FIXTURE_ROWS) {
      const container = renderCell("pqc_nist", rowWithPqc(detail));
      const wrapper = cellWrapper(container);
      const visible = wrapper.querySelector('[aria-hidden="true"]')?.textContent ?? "";
      const text = wrapper.textContent ?? "";
      expect(text, name).not.toContain("Level");
      expect(text, name).not.toBe("0");
      for (const bare of ["L1", "L5"]) {
        expect(visible, name).not.toBe(bare);
      }
      seen.add(visible);
    }
    // Live subject: both a level and a `— (none)` were rendered.
    expect(seen.has("≈ L1")).toBe(true);
    expect(seen.has("— (none)")).toBe(true);
  });
});

describe("07.2 sizing tokens and the `— (none)` colour rule (UI-SPEC § New sizing tokens, § Color)", () => {
  /** tokens.css with comments stripped, so a token named in a comment does not count. */
  const tokens = tokensCss.replace(/\/\*[\s\S]*?\*\//g, "");

  it("defines the three PQC column widths exactly once each", () => {
    for (const [name, value] of [
      ["--table-col-pqc", "200px"],
      ["--table-col-pqc-bits", "104px"],
      ["--table-col-pqc-nist", "144px"],
    ]) {
      const defs = tokens.match(new RegExp(`${name}:\\s*([^;]+);`, "g")) ?? [];
      expect(defs, name).toHaveLength(1);
      expect(defs[0], name).toBe(`${name}: ${value};`);
    }
  });

  it("defines the comparison table's Best power width once, at 112px (D-772, D-736)", () => {
    // The one table-width token Phase 29 adds beyond the plans' named colour and type tokens. No
    // census below counts --table-col-* tokens, so the colour (38) and radius/space/type (25)
    // pins stay where they are; this row pins the new token's name, value and uniqueness.
    const defs = tokens.match(/--table-col-best-power:\s*([^;]+);/g) ?? [];
    expect(defs).toHaveLength(1);
    expect(defs[0]).toBe("--table-col-best-power: 112px;");
  });

  it("adds no colour, radius, spacing or type token (counts pinned at their pre-07.2-09 values)", () => {
    // Floors measured before this plan: 22 colour definitions, 23 radius/space/type ones.
    // Phase 09 (09-UI-SPEC § New tokens) adds exactly thirteen colour tokens (cat-1..8,
    // signal-1..5), pinned individually in map/markerStyle.test.ts: 22 + 13 = 35.
    // Phase 29 (D-736, plan 29-01) raises the pins for exactly the tokens the plan names:
    // colour +3 = 38 (--color-text-accent, --color-on-accent, --color-legend-plate) and
    // radius/space/text/weight/lh/font +2 = 25 (--radius-bar, --text-eyebrow).
    expect(tokens.match(/^\s*--color-[a-z0-9-]+:/gm) ?? []).toHaveLength(38);
    expect(
      tokens.match(/^\s*--(radius|space|text|weight|lh|font)-[a-z0-9-]*:/gm) ?? [],
    ).toHaveLength(25);
  });

  it("amends the --table-min-w comment from the six-column 840px figure to the eight-column 1,136px (07.3 A-07.3-4)", () => {
    expect(tokensCss).toContain("1,136px for 07.3's eight-column default");
    expect(tokensCss).not.toContain("840px");
    expect(tokensCss).not.toContain("1,040px for 07.2's seven-column default");
  });

  it("colours `— (none)` ink-muted in PqcChip.css, with no blue, accent or success", () => {
    const css = pqcChipCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const rule = css.match(/\.pqc-nist--none\s*\{([^}]*)\}/);
    expect(rule).not.toBeNull();
    expect(rule?.[1]).toContain("color: var(--color-ink-muted);");
    expect(rule?.[1]).not.toMatch(/data-blue|accent|success/);
  });
});

/* ------------------------------------------------------ 07.3: the State column */

/** A row carrying this attribution (`backend/geo.py` ROW_KEYS shape). */
function rowWithGeo(geo: GeoAttribution | undefined): NetworkRow {
  return { ...rowNamed, geo } as NetworkRow;
}

describe("07.3 State column -- definition (D-179, D-180, D-181, UI-SPEC Component Inventory 19c)", () => {
  it("declares the fixed 96px token, left alignment and the exact § 1 header title", () => {
    expect(columnById("state").meta).toEqual({
      widthVar: "--table-col-state",
      widthMode: "fixed",
      align: "left",
      headerTitle: STATE_HEADER_TITLE,
    });
    expect(columnById("state").header).toBe("State");
    // The title is UI-SPEC § 1 verbatim (spot-checked at both ends; the constant is
    // pinned whole in format/geo.test.ts).
    expect(STATE_HEADER_TITLE.startsWith("The US state or territory this network's position")).toBe(true);
    expect(STATE_HEADER_TITLE.endsWith("networks with no position sort last.")).toBe(true);
  });

  it("accesses row.geo.kind, and null when geo is absent", () => {
    const accessor = (columnById("state") as { accessorFn?: (r: NetworkRow, i: number) => unknown })
      .accessorFn;
    expect(typeof accessor).toBe("function");
    expect(accessor!(rowWithGeo(geoUncertainTwo), 0)).toBe("uncertain");
    expect(accessor!(rowWithGeo(geoStateMeasured), 0)).toBe("state");
    expect(accessor!(rowWithGeo(undefined), 0)).toBeNull();
  });
});

describe("07.3 State cell -- lays out stateCell() and nothing else (D-179, D-182, T-07.3-27)", () => {
  it("state: the code aria-hidden, the name visually hidden, the builder's title, data-geo", () => {
    const container = renderCell("state", rowWithGeo(geoStateMeasured));
    const view = stateCell(geoStateMeasured, rowNamed.est_method, rowNamed.collector_kind);
    const node = cellNode(container);
    expect(node.tagName).toBe("SPAN");
    expect(node.className).toBe("geo-cell");
    expect(node.getAttribute("data-geo")).toBe("state");
    expect(node.getAttribute("title")).toBe(view.title);
    const code = node.querySelector('[aria-hidden="true"]');
    expect(code?.textContent).toBe("UT");
    expect(node.querySelector(".visually-hidden")?.textContent).toBe("Utah");
    // No unknown dash in a known state.
    expect(container.querySelector("span.unknown")).toBeNull();
  });

  it("uncertain: warning modifier, the `!` glyph and the list aria-hidden, the spoken form hidden", () => {
    const view = stateCell(geoUncertainTwo, rowNamed.est_method, rowNamed.collector_kind);
    const node = cellNode(renderCell("state", rowWithGeo(geoUncertainTwo)));
    expect(node.className).toBe("geo-cell geo-cell--uncertain");
    expect(node.getAttribute("data-geo")).toBe("uncertain");
    expect(node.getAttribute("title")).toBe(view.title);
    const glyph = node.querySelector(".geo-cell__glyph");
    expect(glyph?.textContent).toBe("!");
    expect(glyph?.getAttribute("aria-hidden")).toBe("true");
    const text = node.querySelector(".geo-cell__text");
    expect(text?.textContent).toBe("UT / ID");
    expect(text?.getAttribute("aria-hidden")).toBe("true");
    expect(node.querySelector(".visually-hidden")?.textContent).toBe("uncertain: Utah or Idaho");
    // No chip: the uncertain verdict is warning-toned text, never a pill (D-179).
    expect(node.querySelector(".pqc-chip, .security-chip")).toBeNull();
  });

  it("uncertain with outside: `outside` closes the visible list, every candidate is spoken", () => {
    const node = cellNode(renderCell("state", rowWithGeo(geoUncertainOutside)));
    expect(node.querySelector(".geo-cell__text")?.textContent).toBe("UT / outside");
    expect(node.querySelector(".visually-hidden")?.textContent).toBe(
      "uncertain: Utah or outside the US",
    );
  });

  it("outside_us: the muted modifier reading `outside US`, with the builder's title", () => {
    const view = stateCell(geoOutside, rowNamed.est_method, rowNamed.collector_kind);
    const node = cellNode(renderCell("state", rowWithGeo(geoOutside)));
    expect(node.className).toBe("geo-cell geo-cell--outside");
    expect(node.getAttribute("data-geo")).toBe("outside_us");
    expect(node.textContent).toBe("outside US");
    expect(node.getAttribute("title")).toBe(view.title);
  });

  it("unknown: an UnknownValue titled with the cause, wrapped with data-geo and data-geo-cause", () => {
    for (const geo of [geoUnknownNeverSighted, geoUnknownNotPlaced]) {
      const container = renderCell("state", rowWithGeo(geo));
      const wrapper = cellNode(container);
      expect(wrapper.getAttribute("data-geo")).toBe("unknown");
      expect(wrapper.getAttribute("data-geo-cause")).toBe(geo.cause);
      const dash = unknownIn(container);
      expect(dash.textContent).toBe("—");
      expect(dash.getAttribute("title")).toBe(stateCell(geo, rowNamed.est_method, rowNamed.collector_kind).title);
      // Never a nearest-state guess: no code in an unknown cell.
      expect(cellWrapper(container).textContent).not.toMatch(/\b[A-Z]{2}\b/);
    }
  });

  it("a Kismet not_placed row reads the D-598 Kismet title, never the GPS-track sentence", () => {
    const row = { ...notLocatedKismetRow, geo: geoUnknownNotPlaced } as NetworkRow;
    const container = renderCell("state", row);
    expect(cellNode(container).getAttribute("data-geo-cause")).toBe("not_placed");
    const title = unknownIn(container).getAttribute("title");
    expect(title).toBe(
      "not located: Kismet recorded no strongest-signal fix for this device, and its packets are not used to place it, so there is no position to attribute to a state",
    );
    expect(title).not.toContain("GPS track");
    // The same geo on an airodump row keeps the track sentence.
    const airodump = renderCell("state", rowWithGeo(geoUnknownNotPlaced));
    expect(unknownIn(airodump).getAttribute("title")).toBe(
      "not located: sighted in this session, but no sighting could be placed on the GPS track, so there is no position to attribute to a state",
    );
  });

  it("unknown with a null cause: data-geo-cause is the empty string", () => {
    const container = renderCell("state", rowWithGeo(geoUnknownNullCause));
    const wrapper = cellNode(container);
    expect(wrapper.getAttribute("data-geo")).toBe("unknown");
    expect(wrapper.getAttribute("data-geo-cause")).toBe("");
    expect(unknownIn(container).getAttribute("title")).toBe(
      "not located: the server returned no position and no reason",
    );
  });

  it("an unrecognised kind: raw text, muted, its own fixed class -- not one built from the kind", () => {
    const node = cellNode(renderCell("state", rowWithGeo(geoOtherKind)));
    expect(node.textContent).toBe("nearest");
    expect(node.getAttribute("data-geo")).toBe("nearest");
    expect(node.getAttribute("title")).toBe("geo: nearest");
    expect(node.className).toBe("geo-cell geo-cell--other");
    expect(node.className).not.toContain("nearest");
  });

  it("row.geo undefined: an UnknownValue with the absent title", () => {
    const container = renderCell("state", rowWithGeo(undefined));
    expect(unknownIn(container).getAttribute("title")).toBe(ABSENT_GEO_TITLE);
  });

  it("test_state_cell_never_puts_wire_text_in_a_class", () => {
    const hostile = [
      geoOf({ kind: "x y", cause: "z" }),
      geoOf({ kind: "unknown", code: null, name: null, cause: "x y z" }),
    ];
    for (const geo of hostile) {
      const container = renderCell("state", rowWithGeo(geo));
      const nodes = Array.from(cellWrapper(container).querySelectorAll("*"));
      // Positive control: the cell rendered elements, and the wire text did arrive (as
      // an attribute VALUE), so the class census below has a live subject.
      expect(nodes.length).toBeGreaterThan(0);
      expect(cellNode(container).getAttribute("data-geo")).toBe(geo.kind);
      for (const node of nodes) {
        const cls = node.getAttribute("class") ?? "";
        for (const token of ["x", "y", "z"]) {
          expect(cls, `class "${cls}" carries wire text`).not.toContain(token);
        }
      }
    }
  });
});

describe("07.3 GeoCell.css and the State width token (UI-SPEC § Color, § New sizing token)", () => {
  /** GeoCell.css with comments stripped, so a token named in a comment cannot count. */
  const css = geoCellCss.replace(/\/\*[\s\S]*?\*\//g, "");
  const rule = (selector: string): string => {
    const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const hit = css.match(new RegExp(`(?:^|\\})\\s*${escaped}\\s*\\{([^}]*)\\}`));
    expect(hit, `missing rule ${selector}`).not.toBeNull();
    return hit?.[1] ?? "";
  };
  const tokens = tokensCss.replace(/\/\*[\s\S]*?\*\//g, "");

  it("is not empty (jsdom cannot see paint)", () => {
    expect(css.trim().length, "GeoCell.css imported empty").toBeGreaterThan(100);
  });

  it("uses no success, danger, data-blue or accent token", () => {
    expect(css.trim().length).toBeGreaterThan(100);
    for (const forbidden of ["--color-success", "--color-danger", "--color-data-blue", "--color-accent"]) {
      expect((css.match(new RegExp(forbidden, "g")) ?? []).length, forbidden).toBe(0);
    }
  });

  it("contains no px literal (tokens only)", () => {
    expect(css.trim().length).toBeGreaterThan(100);
    expect(css).not.toMatch(/\d(\.\d+)?px/);
  });

  it("paints uncertain warning with a --space-xs gap, outside muted, and ellipsises the list text", () => {
    const uncertain = rule(".geo-cell--uncertain");
    expect(uncertain).toContain("color: var(--color-warning)");
    expect(uncertain).toContain("gap: var(--space-xs)");
    expect(rule(".geo-cell--outside")).toContain("color: var(--color-ink-muted)");
    expect(rule(".geo-cell--other")).toContain("color: var(--color-ink-muted)");
    expect(rule(".geo-cell__text")).toContain("text-overflow: ellipsis");
  });

  it("defines --table-col-state: 96px exactly once", () => {
    const defs = tokens.match(/--table-col-state:\s*([^;]+);/g) ?? [];
    expect(defs).toHaveLength(1);
    expect(defs[0]).toBe("--table-col-state: 96px;");
  });
});

describe("visually-hidden containment (UAT 07.3: page overflow)", () => {
  /*
   * `.visually-hidden` is `position: absolute`. A spoken form whose nearest positioned
   * ancestor is outside `.network-table__scroll` is not clipped by the region's
   * `overflow-x: auto`: it sits at its static position at the column's x and the PAGE
   * scrolls sideways (UAT 07.3, 2026-10-01: 990 px of page at a 375 px viewport). The
   * State, PQ bits and NIST wrappers are each the containing block for their own span.
   * jsdom cannot see layout, so these rows read the stylesheets (comments stripped, so a
   * commented-out rule cannot pass).
   */
  const strip = (css: string): string => css.replace(/\/\*[\s\S]*?\*\//g, "");
  /** Every rule body whose selector list names `selector` exactly (one or many). */
  const bodiesFor = (css: string, selector: string): string[] => {
    const out: string[] = [];
    for (const m of strip(css).matchAll(/([^{}]+)\{([^}]*)\}/g)) {
      const selectors = m[1].split(",").map((s) => s.trim());
      if (selectors.includes(selector)) out.push(m[2]);
    }
    return out;
  };
  const declares = (bodies: string[], decl: RegExp): boolean => bodies.some((b) => decl.test(b));
  const RELATIVE = /(?:^|;|\s)position:\s*relative\s*(?:;|$)/;

  it("guard: global .visually-hidden is still position: absolute (the rows below have a subject)", () => {
    const bodies = bodiesFor(globalCss, ".visually-hidden");
    expect(bodies.length, "no .visually-hidden rule in global.css").toBeGreaterThan(0);
    expect(declares(bodies, /(?:^|;|\s)position:\s*absolute\s*(?:;|$)/)).toBe(true);
  });

  it("GeoCell.css: .geo-cell is position: relative (the State cell's spoken form)", () => {
    const bodies = bodiesFor(geoCellCss, ".geo-cell");
    expect(bodies.length, "no .geo-cell rule").toBeGreaterThan(0);
    expect(declares(bodies, RELATIVE)).toBe(true);
  });

  it("PqcChip.css: .pqc-bits is position: relative (the PQ bits cell's spoken form)", () => {
    expect(declares(bodiesFor(pqcChipCss, ".pqc-bits"), RELATIVE)).toBe(true);
  });

  it("PqcChip.css: .pqc-nist is position: relative (the ≈ NIST level cell's spoken form)", () => {
    expect(declares(bodiesFor(pqcChipCss, ".pqc-nist"), RELATIVE)).toBe(true);
  });
});
