import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import type { ReportScope, SessionCard } from "../api/types.ts";
import { cardHappy, cardNoMeta, cardNoTrack } from "../test/fixtures.ts";
import { DATE_HINT } from "../format/report.ts";
import scopeCss from "./ScopePicker.css?raw";
import { ScopePicker } from "./ScopePicker.tsx";

const SESSIONS: SessionCard[] = [cardHappy, cardNoMeta, cardNoTrack];

function setup(
  value: ReportScope,
  opts: { invalid?: boolean; sessions?: SessionCard[] | "unloaded" } = {},
) {
  const onChange = vi.fn();
  const view = render(
    <div>
      <ScopePicker
        label="Scope A"
        value={value}
        sessions={opts.sessions === "unloaded" ? undefined : (opts.sessions ?? SESSIONS)}
        onChange={onChange}
        invalid={opts.invalid}
      />
      <button type="button">outside</button>
    </div>,
  );
  const trigger = () => document.querySelector("button.scope-picker__button") as HTMLButtonElement;
  return { onChange, trigger, ...view };
}

describe("ScopePicker kind switch and checklist", () => {
  it("renders a named group with Sessions / Date range buttons, no accent", () => {
    setup({ kind: "sessions", sessions: [] });
    expect(screen.getByRole("group", { name: "Scope A" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Scope kind" })).toBeTruthy();
    const sessions = screen.getByRole("button", { name: "Sessions" });
    const dates = screen.getByRole("button", { name: "Date range" });
    expect(sessions.getAttribute("aria-pressed")).toBe("true");
    expect(dates.getAttribute("aria-pressed")).toBe("false");
    expect(document.querySelector("[class*=accent]")).toBeNull();
  });

  it("pressing the pressed kind does nothing; the other kind reports a change", () => {
    const { onChange } = setup({ kind: "sessions", sessions: ["x"] });
    fireEvent.click(screen.getByRole("button", { name: "Sessions" }));
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    expect(onChange).toHaveBeenCalledWith({ kind: "dates", from: "", to: "" });
  });

  it("shows Choose sessions when empty and no panel in the DOM", () => {
    const { trigger } = setup({ kind: "sessions", sessions: [] });
    expect(trigger().textContent).toBe("Choose sessions");
    expect(trigger().classList.contains("btn--secondary")).toBe(true);
    expect(trigger().getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("names chosen sessions joined by comma, title is the full list", () => {
    const { trigger } = setup({ kind: "sessions", sessions: ["trackless-drive", "ref-drive-2025-09-16"] });
    expect(trigger().textContent).toContain("ref-drive");
    expect(trigger().textContent).toContain(", ");
    expect(trigger().getAttribute("title")).toBe(trigger().textContent);
  });

  it("open lists one checkbox per session in the given order", () => {
    const { trigger } = setup({ kind: "sessions", sessions: ["no-meta-folder"] });
    fireEvent.click(trigger());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([false, true, false]);
    expect(new Set(boxes.map((b) => b.id)).size).toBe(3);
    for (const b of boxes) expect(b.id).not.toContain("ref-drive");
  });

  it("toggling publishes session_keys in session list order", () => {
    const { trigger, onChange } = setup({ kind: "sessions", sessions: ["trackless-drive"] });
    fireEvent.click(trigger());
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(onChange).toHaveBeenLastCalledWith({
      kind: "sessions",
      sessions: ["ref-drive-2025-09-16", "trackless-drive"],
    });
  });

  it("unchecking the last session emits an empty list, never all sessions", () => {
    const { trigger, onChange } = setup({ kind: "sessions", sessions: ["ref-drive-2025-09-16"] });
    fireEvent.click(trigger());
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(onChange).toHaveBeenLastCalledWith({ kind: "sessions", sessions: [] });
  });

  it("Escape closes and returns focus; outside mousedown closes", async () => {
    const { trigger } = setup({ kind: "sessions", sessions: [] });
    fireEvent.click(trigger());
    fireEvent.keyDown(screen.getAllByRole("checkbox")[0], { key: "Escape" });
    expect(screen.queryByRole("checkbox")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(trigger()));
    fireEvent.click(trigger());
    fireEvent.mouseDown(screen.getByText("outside"));
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("a missing key is a checked Session not found row with a title and a hint", () => {
    const { trigger, onChange } = setup({ kind: "sessions", sessions: ["gone-<b>"] });
    expect(trigger().textContent).toContain("Session not found");
    expect(screen.getByText(/no longer in the database/)).toBeTruthy();
    fireEvent.click(trigger());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes[0].checked).toBe(true);
    expect(boxes[0].closest("label")?.getAttribute("title")).toBe("session_key: gone-<b>");
    expect(document.querySelector("b")).toBeNull();
    fireEvent.click(boxes[0]);
    expect(onChange).toHaveBeenLastCalledWith({ kind: "sessions", sessions: [] });
  });

  it("with the session list not loaded, chosen keys show verbatim and none is 'not found' (WR-07)", () => {
    const { trigger } = setup(
      { kind: "sessions", sessions: ["k-1", "k-2"] },
      { sessions: "unloaded" },
    );
    expect(trigger().textContent).toBe("k-1, k-2");
    expect(trigger().getAttribute("aria-describedby")).toBeNull();
    expect(screen.queryByText(/no longer in the database/)).toBeNull();
    fireEvent.click(trigger());
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([true, true]);
    expect(boxes[0].closest("label")?.getAttribute("title")).toBe("session_key: k-1");
    expect(screen.queryByText("Session not found")).toBeNull();
  });

  it("live options carry the session_key title; a hostile key is escaped (D-416)", () => {
    const rlo = String.fromCodePoint(0x202e);
    const hostile: SessionCard = { ...cardHappy, session_key: `bad${rlo}key` };
    setup({ kind: "sessions", sessions: [] }, { sessions: [cardHappy, hostile] });
    fireEvent.click(document.querySelector("button.scope-picker__button") as HTMLButtonElement);
    const labels = screen.getAllByRole("checkbox").map((b) => b.closest("label"));
    expect(labels[0]?.getAttribute("title")).toBe(`session_key: ${cardHappy.session_key}`);
    const t = labels[1]?.getAttribute("title") ?? "";
    expect(t.startsWith("session_key: bad")).toBe(true);
    expect(t.includes(rlo)).toBe(false);
  });

  it("invalid marks the trigger and the group", () => {
    const { trigger } = setup({ kind: "sessions", sessions: [] }, { invalid: true });
    expect(trigger().getAttribute("aria-invalid")).toBe("true");
    expect(document.querySelector(".scope-picker--invalid")).not.toBeNull();
  });
});

function Harness({ initial, onSeen }: { initial: ReportScope; onSeen?: (v: ReportScope) => void }) {
  const [v, setV] = useState<ReportScope>(initial);
  return (
    <ScopePicker
      label="Scope"
      value={v}
      sessions={SESSIONS}
      onChange={(n) => {
        onSeen?.(n);
        setV(n);
      }}
    />
  );
}

describe("ScopePicker dates and drafts", () => {
  it("date kind: two labelled date inputs described by the hint", () => {
    setup({ kind: "dates", from: "2025-09-01", to: "2025-09-30" });
    const from = screen.getByLabelText("From") as HTMLInputElement;
    const to = screen.getByLabelText("To") as HTMLInputElement;
    expect(from.type).toBe("date");
    expect(from.value).toBe("2025-09-01");
    expect(to.value).toBe("2025-09-30");
    expect(screen.getByRole("button", { name: "Date range" }).getAttribute("aria-pressed")).toBe("true");
    const hint = screen.getByText(DATE_HINT);
    expect(from.getAttribute("aria-describedby")).toContain(hint.id);
    expect(to.getAttribute("aria-describedby")).toContain(hint.id);
  });

  it("editing a date publishes dates, from > to passes through untouched", () => {
    const { onChange } = setup({ kind: "dates", from: "2025-09-30", to: "2025-09-01" });
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2025-10-05" } });
    expect(onChange).toHaveBeenLastCalledWith({ kind: "dates", from: "2025-10-05", to: "2025-09-01" });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2025-08-01" } });
    expect(onChange).toHaveBeenLastCalledWith({ kind: "dates", from: "2025-09-30", to: "2025-08-01" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("Sessions -> Date range -> Sessions restores the keys", () => {
    render(<Harness initial={{ kind: "sessions", sessions: ["no-meta-folder"] }} />);
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    fireEvent.click(screen.getByRole("button", { name: "Sessions" }));
    const seen = document.querySelector("button.scope-picker__button") as HTMLButtonElement;
    fireEvent.click(seen);
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes.map((b) => b.checked)).toEqual([false, true, false]);
  });

  it("Date range -> Sessions -> Date range restores the dates", () => {
    render(<Harness initial={{ kind: "dates", from: "2025-09-01", to: "2025-09-30" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Sessions" }));
    fireEvent.click(screen.getByRole("button", { name: "Date range" }));
    expect((screen.getByLabelText("From") as HTMLInputElement).value).toBe("2025-09-01");
    expect((screen.getByLabelText("To") as HTMLInputElement).value).toBe("2025-09-30");
  });

  it("every interactive control declares the touch minimum in CSS", () => {
    const css = scopeCss;
    for (const sel of [".scope-picker__kind", ".scope-picker__button", ".scope-picker__option", ".scope-picker__input"]) {
      const block = css.split("}").find((b) => b.includes(`${sel} {`) || b.trimStart().startsWith(`${sel} {`));
      expect(block, sel).toBeTruthy();
      expect(block).toContain("--touch-min");
    }
  });
});

describe("ScopePicker segmented joins (D-732)", () => {
  it("keeps inner joins square with --radius-md outer corners, and no warning colour", () => {
    const kind = /\.scope-picker__kind\s*\{[^}]*\}/.exec(scopeCss)?.[0] ?? "";
    expect(kind).toContain("border-radius: 0");
    expect(scopeCss).toContain("border-start-start-radius: var(--radius-md)");
    expect(scopeCss).toContain("border-end-end-radius: var(--radius-md)");
    expect(scopeCss).not.toContain("--color-warning");
  });
});

