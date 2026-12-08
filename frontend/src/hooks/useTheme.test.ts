/**
 * G1-2 / D-675: the theme preference store. Storage is reached through
 * `vi.stubGlobal("localStorage", ...)` only (see useProbeDisclosure.test.ts for why).
 */

import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { THEME_KEY, applyTheme, readTheme, useTheme } from "./useTheme.ts";
import { recordingStorage, throwingStorage } from "../test/recordingStorage.ts";

afterEach(() => {
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.theme;
});

describe("readTheme (G1-2)", () => {
  it("returns system when storage is absent (localStorage undefined here)", () => {
    // Anti-vacuity: the measured environment fact this row stands on.
    expect(globalThis.localStorage).toBeUndefined();
    expect(readTheme()).toBe("system");
  });

  it("returns system when every storage member throws", () => {
    vi.stubGlobal("localStorage", throwingStorage());
    expect(readTheme()).toBe("system");
  });

  it.each(["light", "dark"] as const)("returns %s for that exact string", (v) => {
    vi.stubGlobal("localStorage", recordingStorage("localStorage", [], { [THEME_KEY]: v }));
    expect(readTheme()).toBe(v);
  });

  it.each(["DARK", "Light", "", "{}", "system", "dark "])(
    "returns system for the stored value %j (only the exact strings are recognised)",
    (stored) => {
      vi.stubGlobal(
        "localStorage",
        recordingStorage("localStorage", [], { [THEME_KEY]: stored }),
      );
      expect(readTheme()).toBe("system");
    },
  );
});

describe("applyTheme", () => {
  it("sets data-theme for dark and removes it for system", () => {
    applyTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    applyTheme("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    applyTheme("system");
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe("useTheme (G1-2)", () => {
  it("writes nothing on mount and starts at the read value", () => {
    const writes: string[] = [];
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", writes, { [THEME_KEY]: "dark" }),
    );
    const { result } = renderHook(() => useTheme());
    expect(result.current[0]).toBe("dark");
    expect(writes, "the theme was written on mount").toEqual([]);
  });

  it("writes setItem for light, removeItem for system, and applies the attribute", () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    const { result } = renderHook(() => useTheme());

    act(() => result.current[1]("light"));
    expect(result.current[0]).toBe("light");
    expect(writes).toEqual(["localStorage.setItem(prowl.theme)"]);
    expect(document.documentElement.dataset.theme).toBe("light");

    act(() => result.current[1]("system"));
    expect(result.current[0]).toBe("system");
    expect(writes).toEqual([
      "localStorage.setItem(prowl.theme)",
      "localStorage.removeItem(prowl.theme)",
    ]);
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it("keeps working in memory and on the attribute when storage throws", () => {
    vi.stubGlobal("localStorage", throwingStorage());
    const { result } = renderHook(() => useTheme());
    expect(() => act(() => result.current[1]("dark"))).not.toThrow();
    expect(result.current[0]).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});
