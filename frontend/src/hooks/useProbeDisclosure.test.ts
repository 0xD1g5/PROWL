/**
 * D-122 / D-124 / D-125: the disclosure preference store.
 *
 * Storage is reached through `vi.stubGlobal("localStorage", …)` only: under this
 * repo's vitest + jsdom `globalThis.localStorage` is `undefined` (measured, RESEARCH
 * Pitfall 2), so an un-stubbed test IS the "no storage" arm, and `afterEach`
 * `vi.unstubAllGlobals()` restores it.
 */

import { createElement } from "react";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  PROBE_DISCLOSURE_KEY,
  readDisclosure,
  useProbeDisclosure,
} from "./useProbeDisclosure.ts";
import { detailOf, syntheticMac } from "../test/fixtures.ts";
import { recordingStorage, throwingStorage } from "../test/recordingStorage.ts";

const bssidA = syntheticMac(0xa0);
const revealedKey = ["network", bssidA, "revealed"];
const redactedKey = ["network", bssidA, "redacted"];

function harness() {
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client }, children);
  return { client, wrapper };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("readDisclosure (D-122, D-124)", () => {
  it("returns revealed when storage is absent (localStorage undefined here)", () => {
    // Anti-vacuity: the measured environment fact this row stands on.
    expect(globalThis.localStorage).toBeUndefined();
    expect(readDisclosure()).toBe("revealed");
  });

  it("returns revealed when every storage member throws", () => {
    vi.stubGlobal("localStorage", throwingStorage());
    expect(readDisclosure()).toBe("revealed");
  });

  it("returns redacted for the stored string 'redacted'", () => {
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", [], {
        [PROBE_DISCLOSURE_KEY]: "redacted",
      }),
    );
    expect(readDisclosure()).toBe("redacted");
  });

  it.each(["revealed", "REDACTED", "0", "", "true", "{}"])(
    "returns revealed for the stored value %j (only the exact string is recognised)",
    (stored) => {
      vi.stubGlobal(
        "localStorage",
        recordingStorage("localStorage", [], { [PROBE_DISCLOSURE_KEY]: stored }),
      );
      expect(readDisclosure()).toBe("revealed");
    },
  );
});

describe("useProbeDisclosure (D-124, D-125)", () => {
  it("writes nothing on mount and starts at the read value (M13)", () => {
    const writes: string[] = [];
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", writes, {
        [PROBE_DISCLOSURE_KEY]: "redacted",
      }),
    );
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    const { wrapper } = harness();

    const { result } = renderHook(() => useProbeDisclosure(), { wrapper });

    expect(result.current[0]).toBe("redacted");
    expect(writes, "the preference was written on mount").toEqual([]);
  });

  it("writes exactly one key on each change, and only to localStorage", () => {
    const writes: string[] = [];
    vi.stubGlobal("localStorage", recordingStorage("localStorage", writes));
    vi.stubGlobal("sessionStorage", recordingStorage("sessionStorage", writes));
    const { wrapper } = harness();

    const { result } = renderHook(() => useProbeDisclosure(), { wrapper });
    expect(result.current[0]).toBe("revealed");

    act(() => result.current[1]("redacted"));
    expect(result.current[0]).toBe("redacted");
    expect(writes).toEqual(["localStorage.setItem(prowl.probeDisclosure)"]);

    act(() => result.current[1]("revealed"));
    expect(result.current[0]).toBe("revealed");
    expect(writes).toEqual([
      "localStorage.setItem(prowl.probeDisclosure)",
      "localStorage.setItem(prowl.probeDisclosure)",
    ]);
  });

  it("keeps working in memory when storage throws", () => {
    vi.stubGlobal("localStorage", throwingStorage());
    const { wrapper } = harness();

    const { result } = renderHook(() => useProbeDisclosure(), { wrapper });
    expect(result.current[0]).toBe("revealed");

    expect(() => act(() => result.current[1]("redacted"))).not.toThrow();
    expect(result.current[0]).toBe("redacted");
  });

  it("purges revealed entries BEFORE the redacted state renders", () => {
    const { client, wrapper } = harness();
    client.setQueryData(revealedKey, detailOf());

    // Each render records whether a revealed entry was still cached while the
    // state it rendered with was "redacted". A purge deferred past the state update
    // (an effect) leaves at least one such render.
    const leakedRenders: boolean[] = [];
    const { result } = renderHook(
      () => {
        const pair = useProbeDisclosure();
        if (pair[0] === "redacted") {
          leakedRenders.push(
            client.getQueryCache().find({ queryKey: revealedKey }) !== undefined,
          );
        }
        return pair;
      },
      { wrapper },
    );

    // Anti-vacuity: the revealed entry exists before the switch.
    expect(client.getQueryCache().find({ queryKey: revealedKey })).toBeDefined();

    act(() => result.current[1]("redacted"));

    expect(result.current[0]).toBe("redacted");
    expect(client.getQueryCache().find({ queryKey: revealedKey })).toBeUndefined();
    expect(leakedRenders.length).toBeGreaterThan(0);
    expect(
      leakedRenders.every((leaked) => !leaked),
      "a render in redacted state saw a revealed cache entry",
    ).toBe(true);
  });

  it("switching to revealed purges nothing", () => {
    const { client, wrapper } = harness();
    vi.stubGlobal(
      "localStorage",
      recordingStorage("localStorage", [], {
        [PROBE_DISCLOSURE_KEY]: "redacted",
      }),
    );
    client.setQueryData(revealedKey, detailOf());
    client.setQueryData(redactedKey, detailOf());

    const { result } = renderHook(() => useProbeDisclosure(), { wrapper });
    expect(result.current[0]).toBe("redacted");

    act(() => result.current[1]("revealed"));

    expect(result.current[0]).toBe("revealed");
    expect(client.getQueryCache().find({ queryKey: revealedKey })).toBeDefined();
    expect(client.getQueryCache().find({ queryKey: redactedKey })).toBeDefined();
  });
});
