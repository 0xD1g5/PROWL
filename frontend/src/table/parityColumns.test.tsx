/**
 * The PMF and Mobile network-table columns (Phase 25 plan 09; NAT-03, NAT-04, PAR-02;
 * D-607, D-619, D-620, D-622). Three states on both collectors; never blank, "0" or "false".
 */

import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import type { CellContext, ColumnDef } from "@tanstack/react-table";

import { networkColumns } from "./columns.tsx";
import type { MobileState, NetworkRow, PmfState, SpanState } from "../api/types.ts";
import { mobileUnknownTitle, pmfUnknownTitle, pmfValueTitle } from "../format/fieldState.ts";
import { PMF_LABEL } from "../format/posture.ts";
import { nativeNetworkRow, rowNamed } from "../test/fixtures.ts";

function columnById(id: string): ColumnDef<NetworkRow> {
  const found = networkColumns.find((column) => column.id === id);
  if (found === undefined) throw new Error(`no column with id ${id}`);
  return found;
}

function renderCell(id: string, row: NetworkRow): HTMLElement {
  const template = columnById(id).cell;
  if (typeof template !== "function") throw new Error(`column ${id} has no cell renderer`);
  const node: ReactNode = template({ row: { original: row } } as unknown as CellContext<
    NetworkRow,
    unknown
  >);
  const { container } = render(<div>{node}</div>);
  const first = (container.firstElementChild as HTMLElement).firstElementChild;
  expect(first).not.toBeNull();
  return first as HTMLElement;
}

const val = <T,>(value: T) => ({ state: "value", value, reason: null }) as const;
const unk = (reason: string) => ({ state: "unknown", value: null, reason }) as const;
const naAirodump = { state: "na", value: null, reason: "airodump" } as const;

function withPmf(base: NetworkRow, pmf: PmfState): NetworkRow {
  return { ...base, pmf };
}
function withMobile(base: NetworkRow, mobile: MobileState, span_m: SpanState): NetworkRow {
  return { ...base, mobile, span_m };
}

describe("column definitions", () => {
  it("places pmf after pqc_nist and mobile after kismet_type, Power last", () => {
    const ids = networkColumns.map((c) => c.id);
    expect(ids.indexOf("pmf")).toBe(ids.indexOf("pqc_nist") + 1);
    expect(ids.indexOf("mobile")).toBe(ids.indexOf("kismet_type") + 1);
    expect(ids[ids.length - 1]).toBe("best_power");
  });
  it("declares headers and width tokens", () => {
    expect(columnById("pmf").header).toBe("PMF");
    expect(columnById("pmf").meta).toEqual({
      widthVar: "--table-col-pmf",
      widthMode: "fixed",
      align: "left",
    });
    expect(columnById("mobile").header).toBe("Mobile");
    expect(columnById("mobile").meta).toEqual({
      widthVar: "--table-col-mobile",
      widthMode: "fixed",
      align: "left",
    });
  });
});

describe("the PMF cell", () => {
  it("airodump value: PMF_LABEL word, value title plus beacon source clause", () => {
    const node = renderCell("pmf", withPmf(rowNamed, val("capable")));
    expect(node.textContent).toBe(PMF_LABEL.capable);
    expect(node.getAttribute("title")).toBe(pmfValueTitle("capable", "airodump"));
    expect(node.getAttribute("title")).toMatch(/ Read from the beacon's RSN element\.$/);
  });
  it("Kismet value: source clause names the advertised SSID record", () => {
    const node = renderCell("pmf", withPmf(nativeNetworkRow, val("required")));
    expect(node.textContent).toBe(PMF_LABEL.required);
    expect(node.getAttribute("title")).toMatch(/ Read from Kismet's advertised SSID record\.$/);
  });
  it("unknown reasons render UnknownValue with the per-collector title", () => {
    for (const [base, collector] of [
      [rowNamed, "airodump"],
      [nativeNetworkRow, "kismet"],
    ] as const) {
      for (const reason of ["beacons_not_parsed", "pre_v3", "no_rsn_element", "no_beacon", "undecoded"]) {
        const node = renderCell("pmf", withPmf(base, unk(reason)));
        expect(node.className).toBe("unknown");
        expect(node.getAttribute("title")).toBe(pmfUnknownTitle(reason, collector));
      }
    }
  });
  it("never renders blank, 0 or false, and never a Kismet-only marker", () => {
    for (const s of [val("absent"), unk("no_beacon"), unk("pre_v3")]) {
      const node = renderCell("pmf", withPmf(nativeNetworkRow, s as PmfState));
      expect(node.textContent).not.toBe("");
      expect(node.textContent).not.toBe("0");
      expect(node.textContent?.toLowerCase()).not.toContain("kismet only");
    }
  });
});

describe("the Mobile cell", () => {
  it("true with a 3,200 m span reads Yes with the km title", () => {
    const node = renderCell("mobile", withMobile(nativeNetworkRow, val(true), val(3200)));
    expect(node.textContent).toBe("Yes");
    expect(node.getAttribute("title")).toBe(
      "Mobile device: heard across 3.2 km of this drive; flagged above 1 km. Its native position is one strongest-signal point on a moving device.",
    );
  });
  it("false with a 174 m span reads No", () => {
    const node = renderCell("mobile", withMobile(nativeNetworkRow, val(false), val(174)));
    expect(node.textContent).toBe("No");
    expect(node.getAttribute("title")).toBe("Heard across 174 m of this drive; flagged above 1 km.");
  });
  it("airodump row reads the n/a sentence, not the unknown dash", () => {
    const node = renderCell("mobile", withMobile(rowNamed, naAirodump, naAirodump));
    expect(node.textContent).toBe("n/a (not captured by airodump)");
    expect(node.getAttribute("data-not-captured")).toBe("airodump");
    expect(node.className).toBe("network-cell network-cell--not-captured");
  });
  it("unknown reasons render UnknownValue with the 3a titles", () => {
    for (const reason of ["no_location", "bad_box", "pre_v3"]) {
      const node = renderCell("mobile", withMobile(nativeNetworkRow, unk(reason), unk(reason)));
      expect(node.className).toBe("unknown");
      expect(node.getAttribute("title")).toBe(mobileUnknownTitle(reason));
      expect(node.textContent).not.toBe("No");
    }
  });
});
