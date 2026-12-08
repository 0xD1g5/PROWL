import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { ValueAnyOf } from "./ValueAnyOf.tsx";

const HTML_LABEL = "<b>x</b>";
const OPTIONS = [
  { key: "a", label: "Alpha" },
  { key: "b", label: "Beta" },
  { key: "c", label: HTML_LABEL },
];

function setup(selected: string[] = [], onChange = vi.fn()) {
  render(
    <div>
      <ValueAnyOf options={OPTIONS} selected={selected} onChange={onChange} />
      <button type="button">outside</button>
    </div>,
  );
  const trigger = () => screen.getAllByRole("button")[0] as HTMLButtonElement;
  return { onChange, trigger };
}

describe("ValueAnyOf", () => {
  it("closed: placeholder when nothing selected, no panel", () => {
    const { trigger } = setup();
    expect(trigger().textContent).toBe("Choose values");
    expect(trigger().getAttribute("aria-expanded")).toBe("false");
    expect(trigger().getAttribute("type")).toBe("button");
    expect(trigger().classList.contains("btn--secondary")).toBe(true);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("closed: selected labels in vocabulary order, mirrored in the title", () => {
    const { trigger } = setup(["b", "a"]);
    expect(trigger().textContent).toBe("Alpha, Beta");
    expect(trigger().getAttribute("title")).toBe("Alpha, Beta");
  });

  it("open: one checkbox per option, checked for selected, HTML label literal", () => {
    const { trigger } = setup(["b"]);
    fireEvent.click(trigger());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([false, true, false]);
    expect(screen.getByText(HTML_LABEL)).toBeTruthy();
    expect(document.querySelector("b")).toBeNull();
    for (const b of boxes) expect(b.id).not.toMatch(/(^|-)(a|b|c)$/);
    expect(new Set(boxes.map((b) => b.id)).size).toBe(3);
  });

  it("toggling publishes the selection in vocabulary order", () => {
    const { trigger, onChange } = setup(["c"]);
    fireEvent.click(trigger());
    fireEvent.click(screen.getByLabelText("Alpha"));
    expect(onChange).toHaveBeenLastCalledWith(["a", "c"]);
  });

  it("Escape closes and returns focus to the trigger", async () => {
    const { trigger } = setup();
    fireEvent.click(trigger());
    screen.getAllByRole("checkbox")[0].focus();
    fireEvent.keyDown(screen.getAllByRole("checkbox")[0], { key: "Escape" });
    expect(screen.queryByRole("checkbox")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(trigger()));
  });

  it("mousedown outside closes", () => {
    const { trigger } = setup();
    fireEvent.click(trigger());
    fireEvent.mouseDown(screen.getByText("outside"));
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("blur to an outside element closes; blur to nowhere does not", () => {
    const { trigger } = setup();
    fireEvent.click(trigger());
    const box = screen.getAllByRole("checkbox")[0];
    fireEvent.blur(box, { relatedTarget: null });
    expect(screen.queryAllByRole("checkbox")).toHaveLength(3);
    fireEvent.blur(box, { relatedTarget: screen.getByText("outside") });
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("invalid marks the trigger", () => {
    render(<ValueAnyOf options={OPTIONS} selected={[]} onChange={vi.fn()} invalid />);
    expect(screen.getByRole("button").getAttribute("aria-invalid")).toBe("true");
  });
});

describe("ValueAnyOf: a selected key outside the vocabulary (review WR-02)", () => {
  it("is named in the trigger and listed checked with its key as title", () => {
    const { trigger } = setup(["zz", "a"]);
    expect(trigger().textContent).toBe("Alpha, Not a value for this field");
    fireEvent.click(trigger());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([true, false, false, true]);
    expect(boxes[3].closest("label")?.getAttribute("title")).toBe("zz");
  });

  it("reads as chosen when every selected key is unknown", () => {
    const { trigger } = setup(["zz"]);
    expect(trigger().textContent).toBe("Not a value for this field");
  });

  it("is kept when another option is toggled, and removed only when unchecked itself", () => {
    const { trigger, onChange } = setup(["zz", "a"]);
    fireEvent.click(trigger());
    fireEvent.click(screen.getByLabelText("Beta"));
    expect(onChange).toHaveBeenLastCalledWith(["a", "b", "zz"]);
    fireEvent.click(screen.getByLabelText("Alpha"));
    expect(onChange).toHaveBeenLastCalledWith(["zz"]);
    fireEvent.click(screen.getByLabelText("Not a value for this field"));
    expect(onChange).toHaveBeenLastCalledWith(["a"]);
  });

  it("uses the label and title it is given (Session not found)", () => {
    render(
      <ValueAnyOf
        options={OPTIONS}
        selected={["gone-key"]}
        onChange={vi.fn()}
        unknownLabel="Session not found"
        unknownTitle={(k) => `session_key: ${k}`}
      />,
    );
    const button = screen.getByRole("button");
    expect(button.textContent).toBe("Session not found");
    fireEvent.click(button);
    expect(screen.getByLabelText("Session not found").closest("label")?.getAttribute("title")).toBe(
      "session_key: gone-key",
    );
  });
});
