import { describe, expect, it } from "vitest";
import * as mod from "./placeholder";
import {
  placeholderCaption,
  placeholderClauseText,
  placeholderLinkLabel,
  placeholderNote,
  placeholderReason,
} from "./placeholder";

describe("placeholder copy", () => {
  it.each([
    [1, 23, "1 null-BSSID pseudo-AP excluded · 23 stations"],
    [1, 1, "1 null-BSSID pseudo-AP excluded · 1 station"],
    [2, 0, "2 null-BSSID pseudo-APs excluded · 0 stations"],
  ])("note(%i, %i)", (a, s, want) => {
    expect(placeholderNote(a, s)).toBe(want);
  });

  it("clause text pluralises", () => {
    expect(placeholderClauseText(1)).toBe(" null-BSSID pseudo-AP excluded");
    expect(placeholderClauseText(2)).toBe(" null-BSSID pseudo-APs excluded");
  });

  it("reason", () => {
    expect(placeholderReason(0)).toBeNull();
    expect(placeholderReason(1)).toBe("(1 null-BSSID pseudo-AP excluded)");
    expect(placeholderReason(2)).toBe("(2 null-BSSID pseudo-APs excluded)");
    expect(placeholderReason(1234)).toMatch(/^\(1.234 null-BSSID pseudo-APs excluded\)$|^\(1,234 /);
  });

  it("link label names the BSSID (WR-01)", () => {
    expect(placeholderLinkLabel("FF:FF:FF:FF:FF:FF")).toBe("stations under FF:FF:FF:FF:FF:FF");
  });

  it("caption", () => {
    expect(placeholderCaption(23)).toBe("not associated (null BSSID) · 23");
    expect(placeholderCaption(0)).toBe("not associated (null BSSID) · 0");
  });

  it("never uses the retired terms", () => {
    const all = JSON.stringify(Object.values(mod).filter((v) => typeof v !== "function"));
    expect(all).not.toContain("Associated clients");
    expect(all).not.toContain("not-associated bucket");
  });
});
