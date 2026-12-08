/**
 * Phase 14 (ESS-03): probe ESSIDs, query-result session names, the map popup ESSID and the
 * not-found title reach the DOM only as isolated, escaped capture text (D-369, D-370).
 */

import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ClientsTable } from "../components/ClientsTable.tsx";
import { MapPopup } from "../components/MapPopup.tsx";
import { QueryResults } from "../components/QueryResults.tsx";
import { DEFAULT_QUERY_STATE } from "../format/queryState.ts";
import { sessionNotFoundTitle } from "../format/query.ts";
import { expectCaptureRendered, hasLiveCaptureChar } from "./captureAssertions.ts";
import {
  clientEmptyEssidProbe,
  clientOf,
  hostileCaptureName,
  hostileRlo,
  mapApOf,
  mapPosition,
  rowEssidHostile,
  rowNamed,
  syntheticMac,
} from "./fixtures.ts";

afterEach(cleanup);

function probeClient(essid: string) {
  const mac = syntheticMac(0x40);
  return clientOf({
    mac,
    probes: { redacted: false, probes: 1, essids: [{ mac, essid }] },
  });
}

function clients(list: ReturnType<typeof clientOf>[]) {
  return render(
    <ClientsTable clients={list} caption="c" emptyCaption="e" emptyText="none" />,
  );
}

describe("probe list", () => {
  it("hostile probe ESSID renders isolated and escaped in the list item", () => {
    const { container } = clients([probeClient(hostileCaptureName)]);
    const li = container.querySelector("ul.probe-list li") as HTMLElement;
    expectCaptureRendered(li, hostileCaptureName);
  });

  it("the empty-ESSID placeholder is unchanged", () => {
    const { container } = clients([clientEmptyEssidProbe]);
    const li = container.querySelector("ul.probe-list li");
    expect(li?.textContent).toBe("<empty>");
  });

  it("a benign probe renders with no escape token", () => {
    const { container } = clients([probeClient("HomeNet")]);
    expect(container.querySelector(".capture-text__esc")).toBeNull();
    expect(container.querySelector("ul.probe-list li")?.textContent).toBe("HomeNet");
  });
});

describe("query results", () => {
  function results(sessionName: string) {
    return render(
      <MemoryRouter basename="/app" initialEntries={["/app/query"]}>
        <QueryResults
          state={{ ...DEFAULT_QUERY_STATE, q: "x" }}
          data={{
            rows: [{ ...rowNamed, session_id: 1, session_key: "k", session_name: sessionName }],
            total: 1,
            scope_total: 1,
            limit: 50,
            offset: 0,
            disclosure: null,
          }}
          isPending={false}
          isFetching={false}
          error={null}
          sortable={new Set(["session"])}
          onSort={vi.fn()}
          onPage={vi.fn()}
          onSize={vi.fn()}
          onHide={vi.fn()}
          onClear={vi.fn()}
          onRetry={vi.fn()}
        />
      </MemoryRouter>,
    );
  }

  it("hostile session name renders isolated and escaped in the results table", () => {
    const { container } = results(hostileCaptureName);
    const span = container.querySelector(".query-results__session-name") as HTMLElement;
    expectCaptureRendered(span, hostileCaptureName);
  });

  it("a benign session name renders with no escape token", () => {
    const { container } = results("run 1");
    expect(container.querySelector(".capture-text__esc")).toBeNull();
    expect(container.querySelector(".query-results__session-name")?.textContent).toBe("run 1");
  });
});

describe("map popup", () => {
  it("hostile popup ESSID renders isolated and escaped (regression control)", () => {
    const ap = mapApOf({ essid: rowEssidHostile.essid }, mapPosition(1));
    const { container } = render(
      <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/map"]}>
        <MapPopup sessionId={7} sessionKey={null} aps={[ap]} lens="security" hideSelf={false} collectorKind="airodump" />
      </MemoryRouter>,
    );
    const el = container.querySelector(".map-popup__ssid") as HTMLElement;
    expectCaptureRendered(el, hostileCaptureName);
  });
});

describe("not-found title", () => {
  it("hostile key is escaped in the title", () => {
    const title = sessionNotFoundTitle(hostileRlo);
    expect(hasLiveCaptureChar(title)).toBe(false);
    expect(title).toContain(String.fromCharCode(92) + "u202e");
  });

  it("a benign key is unchanged", () => {
    expect(sessionNotFoundTitle("abc")).toBe("session_key: abc");
  });
});
