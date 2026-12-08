/**
 * `ClientsTable` -- the Mobile column (Phase 25, NAT-03, PAR-02; UI-SPEC 3b).
 * Rendered directly: the table takes its clients as props and makes no request.
 */

import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ClientsTable } from "./ClientsTable.tsx";
import { mobileTitle, mobileUnknownTitle } from "../format/fieldState.ts";
import { clientOf, syntheticMac } from "../test/fixtures.ts";

function renderTable(clients: ReturnType<typeof clientOf>[]) {
  const view = render(
    <ClientsTable
      clients={clients}
      caption="Associated clients"
      emptyCaption="Associated clients · 0"
      emptyText="none"
    />,
  );
  const table = view.container.querySelector("table") as HTMLTableElement;
  return { table, rows: [...table.querySelectorAll<HTMLTableRowElement>("tbody tr")] };
}

describe("ClientsTable Mobile column", () => {
  it("headers read Client MAC, Vendor, Power, Mobile, Probed SSIDs in that order", () => {
    const { table } = renderTable([clientOf()]);
    expect([...table.querySelectorAll("thead th")].map((th) => th.textContent)).toEqual([
      "Client MAC",
      "Vendor",
      "Power",
      "Mobile",
      "Probed SSIDs",
    ]);
    expect(table.querySelectorAll("colgroup col")).toHaveLength(5);
  });

  it("the Mobile td carries the visually hidden term span, like Power", () => {
    const { rows } = renderTable([clientOf()]);
    const cell = rows[0].cells[3];
    const term = cell.querySelector(".network-detail__term");
    expect(term?.textContent).toBe("Mobile");
    expect(term?.getAttribute("aria-hidden")).toBe("true");
  });

  it("Kismet client Yes / No carry the 3a titles", () => {
    const { rows } = renderTable([
      clientOf({
        mac: syntheticMac(1),
        mobile: { state: "value", value: true, reason: null },
        span_m: { state: "value", value: 3200, reason: null },
      }),
      clientOf({
        mac: syntheticMac(2),
        mobile: { state: "value", value: false, reason: null },
        span_m: { state: "value", value: 174, reason: null },
      }),
    ]);
    const texts = rows.map((r) => r.cells[3].textContent);
    expect(texts.join("|")).toContain("Yes");
    expect(texts.join("|")).toContain("No");
    const titles = rows.map((r) =>
      r.cells[3].querySelector("span[title]")?.getAttribute("title"),
    );
    expect(titles).toContain(mobileTitle(true, 3200));
    expect(titles).toContain(mobileTitle(false, 174));
  });

  it("Kismet client unknown: UnknownValue with the reason title, never No", () => {
    const { rows } = renderTable([
      clientOf({
        mobile: { state: "unknown", value: null, reason: "no_location" },
        span_m: { state: "unknown", value: null, reason: "no_location" },
      }),
    ]);
    const cell = rows[0].cells[3];
    const img = cell.querySelector('[role="img"]');
    expect(img?.getAttribute("title")).toBe(mobileUnknownTitle("no_location"));
    expect(cell.textContent).not.toMatch(/\bNo\b/);
  });

  it("airodump clients: every row reads the n/a sentence, never blank", () => {
    const { rows } = renderTable([
      clientOf({ mac: syntheticMac(1) }),
      clientOf({ mac: syntheticMac(2) }),
    ]);
    for (const row of rows) {
      const na = row.cells[3].querySelector("[data-not-captured]");
      expect(na?.getAttribute("data-not-captured")).toBe("airodump");
      expect(na?.textContent).toBe("n/a (not captured by airodump)");
    }
  });
});
