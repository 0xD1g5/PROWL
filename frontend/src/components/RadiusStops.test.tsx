import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { RadiusStops } from "./RadiusStops.tsx";

describe("RadiusStops", () => {
  it("is a fieldset with the caption and six radios, the default named as such", () => {
    const { container } = render(<RadiusStops value={150} onChange={vi.fn()} showCustom={false} />);
    expect(container.querySelector("fieldset legend")?.textContent).toBe("Coverage radius");
    expect(screen.getAllByRole("radio")).toHaveLength(6);
    expect((screen.getByRole("radio", { name: "150 m, default" }) as HTMLInputElement).checked).toBe(true);
  });

  it("checks the served stop and reports a click", () => {
    const onChange = vi.fn();
    render(<RadiusStops value={200} onChange={onChange} showCustom={false} />);
    expect((screen.getByRole("radio", { name: "200 m" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "250 m" }));
    expect(onChange).toHaveBeenCalledWith(250);
  });

  it("inserts a checked custom stop at its numeric position", () => {
    const onChange = vi.fn();
    render(<RadiusStops value={175} onChange={onChange} showCustom />);
    const names = screen.getAllByRole("radio").map((r) => r.getAttribute("aria-label"));
    expect(names).toEqual(["50 m", "100 m", "150 m, default", "175 m (custom)", "200 m", "250 m", "300 m"]);
    expect((screen.getByRole("radio", { name: "175 m (custom)" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "150 m, default" }));
    expect(onChange).toHaveBeenCalledWith(150);
  });

  it("omits the custom stop when showCustom is false", () => {
    render(<RadiusStops value={175} onChange={vi.fn()} showCustom={false} />);
    expect(screen.getAllByRole("radio")).toHaveLength(6);
  });

  it("moves and selects with the arrow keys", async () => {
    function Harness() {
      const [v, setV] = useState(150);
      return <RadiusStops value={v} onChange={setV} showCustom={false} />;
    }
    render(<Harness />);
    const user = userEvent.setup();
    screen.getByRole("radio", { name: "150 m, default" }).focus();
    await user.keyboard("{ArrowRight}");
    expect((screen.getByRole("radio", { name: "200 m" }) as HTMLInputElement).checked).toBe(true);
  });

  it("gives each instance its own radio group name", () => {
    render(
      <>
        <RadiusStops value={150} onChange={vi.fn()} showCustom={false} />
        <RadiusStops value={100} onChange={vi.fn()} showCustom={false} />
      </>,
    );
    const names = new Set(screen.getAllByRole("radio").map((r) => r.getAttribute("name")));
    expect(names.size).toBe(2);
  });
});
