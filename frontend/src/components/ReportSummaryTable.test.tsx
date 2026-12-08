import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";

import { ReportSummaryTable } from "./ReportSummaryTable.tsx";
import summaryCss from "./ReportSummaryTable.css?raw";
import { cardHappy, cardNoMeta, cardNoTrack } from "../test/fixtures.ts";

const cell = (c: HTMLElement, key: string) => {
  const row = c.querySelector(`tr[data-row="${key}"]`);
  if (row === null) throw new Error(`no row ${key}`);
  return row;
};

describe("ReportSummaryTable", () => {
  it("renders the section 6 rows in order with formatted values", () => {
    const { container } = render(<ReportSummaryTable card={cardHappy} />);
    const heads = Array.from(container.querySelectorAll("th[scope=row]")).map((t) => t.textContent);
    expect(heads).toEqual([
      "Local start",
      "Duration",
      "Distance",
      "Access points",
      "5 GHz access points",
      "Clients",
      "GPS fixes",
      "GPS gaps",
      "Restarts",
      "Kismet alerts",
      "Sightings located",
      "Integrity",
    ]);
    expect(cell(container, "duration_s").textContent).toContain("1h 57m");
    expect(cell(container, "aps").textContent).toContain("3,706");
  });

  it("distance carries raw metres and located carries the tier split as titles", () => {
    const { container } = render(<ReportSummaryTable card={cardHappy} />);
    expect(cell(container, "distance_driven_m").querySelector("td")?.getAttribute("title")).toBe(
      "28,990 m",
    );
    expect(cell(container, "sightings_located").textContent).toContain("3,727 of 4,076 (91.2%)");
    expect(cell(container, "sightings_located").querySelector("td")?.getAttribute("title")).toBe(
      "84.8% track, 6.4% interpolated, 0.0% native, 8.8% unlocated",
    );
  });

  it("integrity renders the badge", () => {
    const { container } = render(<ReportSummaryTable card={cardHappy} />);
    expect(cell(container, "integrity").textContent).toContain("7/7 verified");
  });

  it("a no-meta card shows the dash and the visible reason, never 0", () => {
    const { container } = render(<ReportSummaryTable card={cardNoMeta} />);
    for (const key of ["duration_s", "gps_gaps", "airodump_restarts", "local_start"]) {
      const text = cell(container, key).querySelector("td")?.textContent ?? "";
      expect(text).toContain("—");
      expect(text).toContain("no .meta in this session folder");
      expect(text).not.toMatch(/\b0\b/);
    }
  });

  it("a trackless card says no GPS track", () => {
    const { container } = render(<ReportSummaryTable card={cardNoTrack} />);
    for (const key of ["gps_fixes", "sightings_located"]) {
      expect(cell(container, key).textContent).toContain("⊘ no GPS track");
    }
  });

  it("does not render the session name", () => {
    const hostile = { ...cardHappy, name: "<b>EVIL-NAME</b>" };
    const { container } = render(<ReportSummaryTable card={hostile} />);
    expect(container.textContent).not.toContain("EVIL-NAME");
  });
});

/*
 * N-14 / D-771. jsdom does no layout: "one line at 1440, no overflow at 390" is the rendered
 * measurement on the built bundle (29-25 SUMMARY). This row pins the resolved cascade.
 */
describe("ReportSummaryTable label column (N-14, D-771)", () => {
  it("the labels are no-wrap from 640px up only; the base rule and the value cells keep wrapping", () => {
    // jsdom evaluates no media query, so the base cascade must NOT hold nowrap, and the no-wrap
    // rule is read from its @media (min-width: 640px) block. 29-25 measured 390 overflowing
    // (scrollWidth 383 against 356) with an unscoped rule.
    const sheet = document.createElement("style");
    sheet.textContent = summaryCss;
    document.head.appendChild(sheet);
    try {
      const { container } = render(<ReportSummaryTable card={cardHappy} />);
      const label = container.querySelector(".report-summary__label") as HTMLElement;
      expect(getComputedStyle(label).whiteSpace).not.toBe("nowrap");
      const value = container.querySelector(".report-summary__value") as HTMLElement;
      expect(getComputedStyle(value).whiteSpace).not.toBe("nowrap");
    } finally {
      sheet.remove();
    }
    const stripped = summaryCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const media = /@media \(min-width: 640px\) \{\s*\.report-summary__label \{([^}]*)\}\s*\}/.exec(stripped);
    expect(media).not.toBeNull();
    expect(media![1]).toContain("white-space: nowrap");
  });
});
