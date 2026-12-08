/**
 * SESS-04's final clause — "see the new session card when ingest completes" — proved
 * behaviourally.
 *
 * **Why this is a test and not a grep, recorded because the grep was tried first.**
 * The original criterion was
 * `grep -c 'queryKey: ["summary"]' src/api/queries.ts`, expecting ≥ 1. That criterion
 * passes against an implementation whose `onSuccess` body is EMPTY, because
 * `useSummary()` declares the very same key a few lines above in the very same file.
 * A grep sees a token; it cannot see which call site the token sits in. The measured
 * output of that grep against an emptied `onSuccess` is pasted in `05-10-SUMMARY.md`
 * beside this test's RED, as the record of why it was retired.
 *
 * Nothing downstream closes the gap either: plan 05-12's `SessionList.test.tsx` mocks
 * the query layer and drives `isFetching` directly, so the
 * mutation -> invalidation -> refetch path is exercised in no other file. H-1 and H-3
 * cover upload progress and the folder picker, not the list updating.
 *
 * The file is `.ts` rather than `.tsx` deliberately: the only markup needed is the
 * provider wrapper, and `createElement` keeps the module in the same extension as the
 * code it tests.
 */

import { createElement } from "react";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider, focusManager, useQuery } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./client.ts";
import {
  exportQuery,
  exportReport,
  reportRunParams,
  useCreateReport,
  useDeleteReport,
  useOverwriteReport,
  useRenameReport,
  useReport,
  useReportLimits,
  useReportRun,
  useReports,
  purgeRevealed,
  useCreateSavedQuery,
  useDeleteSavedQuery,
  useOverwriteSavedQuery,
  purgeSessions,
  useDeleteSessions,
  useRenameSession,
  useSessionImpact,
  useSessionLink,
  useQueryFields,
  useQueryResults,
  useRenameSavedQuery,
  useNetworkDetail,
  useNetworks,
  usePqcPosture,
  useSession,
  useSessionMap,
  useCompareMap,
  useCompareNetworks,
  useUploadSession,
} from "./queries.ts";
import { SessionIdentityContext, type SessionIdentity } from "./sessionIdentity.ts";
import { uploadSession } from "./upload.ts";
import type { IngestReport, NetworkPage } from "./types.ts";
import { detailOf, mapSample, syntheticMac } from "../test/fixtures.ts";

vi.mock("./upload.ts", () => ({ uploadSession: vi.fn() }));

const uploadSessionMock = vi.mocked(uploadSession);

/** Nothing under test reads the report body; only its arrival matters here. */
const report = {} as IngestReport;

function harness() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(QueryClientProvider, { client: queryClient }, children);
  return { queryClient, invalidate, wrapper };
}

/** The `queryKey` of every invalidation performed, in call order, as JSON. */
function invalidatedKeys(invalidate: {
  mock: { calls: unknown[][] };
}): string[] {
  return invalidate.mock.calls.map((call) =>
    JSON.stringify((call[0] as { queryKey?: unknown } | undefined)?.queryKey),
  );
}

const file = () => new File(["x"], "capture-01.csv", { type: "text/csv" });

/** A promise the test settles by hand, so the mutation can be observed in flight. */
function deferred() {
  let resolve!: (value: IngestReport) => void;
  const promise = new Promise<IngestReport>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

describe("useUploadSession", () => {
  beforeEach(() => {
    uploadSessionMock.mockReset();
  });

  it("invalidates BOTH ['sessions'] and ['summary'] on a successful upload", async () => {
    uploadSessionMock.mockResolvedValue(report);
    const { invalidate, wrapper } = harness();

    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ name: "ref-drive", files: [file()] });
    });

    const keys = invalidatedKeys(invalidate);

    // Anti-vacuity: if the spy saw nothing at all, say so once rather than letting
    // both assertions below fail with the same uninformative empty array.
    expect(
      keys.length,
      "invalidateQueries was never called — onSuccess did nothing",
    ).toBeGreaterThan(0);

    // Two separate assertions, each naming the key it is about, so a single missing
    // invalidation reports WHICH one is missing rather than "arrays differ".
    expect(
      keys,
      'the ["sessions"] key was not invalidated — the new session card cannot appear without a reload (SESS-04)',
    ).toContain('["sessions"]');
    expect(
      keys,
      'the ["summary"] key was not invalidated — the DB-wide metric row would keep its pre-ingest figures (D-05)',
    ).toContain('["summary"]');
    expect(
      keys,
      'the ["map"] prefix was not invalidated (WR-05): ingest re-runs interpolation over every tracked session, so a cached map could show positions the table no longer shows',
    ).toContain('["map"]');
  });

  it("marks every cached ['map', id] invalidated after a successful upload (WR-05)", async () => {
    uploadSessionMock.mockResolvedValue(report);
    const { queryClient, wrapper } = harness();
    queryClient.setQueryData(["map", 1], {});
    queryClient.setQueryData(["map", 2], {});
    expect(queryClient.getQueryState(["map", 1])!.isInvalidated).toBe(false);

    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ name: "ref-drive", files: [file()] });
    });

    expect(queryClient.getQueryState(["map", 1])!.isInvalidated).toBe(true);
    expect(queryClient.getQueryState(["map", 2])!.isInvalidated).toBe(true);
  });

  it("invalidates nothing when the upload is refused (T-05-50)", async () => {
    uploadSessionMock.mockRejectedValue(new Error("refused"));
    const { invalidate, wrapper } = harness();

    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current
        .mutateAsync({ name: "ref-drive", files: [file()] })
        .catch(() => undefined);
    });

    // A refused upload changed nothing server-side. Refetching here would present a
    // re-read of unchanged data as though something had landed.
    expect(invalidatedKeys(invalidate)).toEqual([]);
  });

  it("leaves cached maps valid when the upload is refused (WR-05)", async () => {
    uploadSessionMock.mockRejectedValue(new Error("refused"));
    const { queryClient, wrapper } = harness();
    queryClient.setQueryData(["map", 1], {});
    queryClient.setQueryData(["map", 2], {});

    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current
        .mutateAsync({ name: "ref-drive", files: [file()] })
        .catch(() => undefined);
    });

    expect(queryClient.getQueryState(["map", 1])!.isInvalidated).toBe(false);
    expect(queryClient.getQueryState(["map", 2])!.isInvalidated).toBe(false);
  });

  it("reports the two phases and the bytes sent", async () => {
    // The transport must stay IN FLIGHT while the phases are observed. A mock that
    // resolves immediately runs `onSettled` first, resetting the phase to idle before
    // the test can drive a single callback — measured: both this test and the cancel
    // test below went red for that one reason on the first run.
    const inflight = deferred();
    let advance: (() => void) | undefined;
    uploadSessionMock.mockImplementation(({ onProgress, onSent }) => {
      advance = () => {
        onProgress(120, 400);
        onSent();
      };
      return inflight.promise;
    });

    const { wrapper } = harness();
    const { result } = renderHook(() => useUploadSession(), { wrapper });

    expect(result.current.phase).toBe("idle");

    act(() => {
      result.current.mutate({ name: "ref-drive", files: [file()] });
    });
    await waitFor(() => expect(advance).toBeTypeOf("function"));

    act(() => {
      advance?.();
    });

    // Phase A reported real bytes; Phase B was entered at the last byte.
    expect(result.current.sent).toEqual({ loaded: 120, total: 400 });
    expect(result.current.phase).toBe("ingesting");

    // ...and settles back to idle once the report lands.
    await act(async () => {
      inflight.resolve(report);
      await inflight.promise;
    });
    await waitFor(() => expect(result.current.phase).toBe("idle"));
  });

  it("gives the transport an AbortSignal the caller can fire", async () => {
    const inflight = deferred();
    let seen: AbortSignal | undefined;
    uploadSessionMock.mockImplementation(({ signal }) => {
      seen = signal;
      return inflight.promise;
    });

    const { wrapper } = harness();
    const { result } = renderHook(() => useUploadSession(), { wrapper });
    act(() => {
      result.current.mutate({ name: "ref-drive", files: [file()] });
    });
    await waitFor(() => expect(seen).toBeDefined());

    // TanStack Query v5 hands an AbortSignal to QUERIES, not mutations, so the hook
    // owns the controller. Proving the signal actually fires is what distinguishes a
    // wired controller from one constructed and dropped.
    expect(seen?.aborted).toBe(false);
    act(() => {
      result.current.cancel();
    });
    expect(seen?.aborted).toBe(true);

    await act(async () => {
      inflight.resolve(report);
      await inflight.promise;
    });
  });
});

/**
 * A `NetworkPage`-shaped response for any request. The subject of every test below is
 * the CACHE and the KEY, never the network, so the body is the smallest thing that
 * satisfies the type.
 */
const emptyPage: NetworkPage = {
  rows: [],
  total: 0,
  limit: 50,
  offset: 0,
  pqc_safe_allowlist_size: 0,
};

/** Stub `fetch` so `getJson` resolves; returns the spy the assertions read. */
function stubFetch() {
  // The parameters are declared even though nothing reads them: `vi.fn(async () =>
  // ...)` types its calls as the empty tuple `[]`, so `mock.calls[i][0]` is TS2493
  // and the URL assertions below cannot be written. Measured — vitest was green
  // while `npm run typecheck` was not (the caution 06-05 recorded).
  const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => ({
    ok: true,
    json: async () => emptyPage,
  }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("useNetworks", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("fetches the page and caches it under ['networks', id, <canonical params>]", async () => {
    const fetchMock = stubFetch();
    const { queryClient, wrapper } = harness();

    const { result } = renderHook(
      () => useNetworks(1, "sort=best_power&dir=desc"),
      {
        wrapper,
      },
    );
    await waitFor(() => expect(result.current.data).toEqual(emptyPage));

    expect(fetchMock).toHaveBeenCalledWith(
      "/sessions/1/networks?dir=desc&sort=best_power",
      expect.anything(),
    );

    const keys = queryClient
      .getQueryCache()
      .getAll()
      .map((query) => query.queryKey);
    expect(keys).toEqual([["networks", 1, null, "dir=desc&sort=best_power"]]);
  });
  it("collapses the same parameters in a different order into ONE cache entry", async () => {
    // The subject is the CACHE, not a string this test built: the key contract is
    // that two renders MEANING the same thing share one entry, and only the cache
    // can answer that.
    const fetchMock = stubFetch();
    const { queryClient, wrapper } = harness();

    const first = renderHook(
      () => useNetworks(1, "sort=essid&dir=asc&q=cafe"),
      {
        wrapper,
      },
    );
    await waitFor(() => expect(first.result.current.data).toEqual(emptyPage));

    const second = renderHook(
      () => useNetworks(1, "q=cafe&dir=asc&sort=essid"),
      {
        wrapper,
      },
    );
    await waitFor(() => expect(second.result.current.data).toEqual(emptyPage));

    const networks = queryClient
      .getQueryCache()
      .getAll()
      .filter((query) => query.queryKey[0] === "networks");

    // Anti-vacuity: a length-1 claim is satisfied by a cache holding nothing at all
    // only if the count is read WITHOUT this floor. Assert something is there first.
    expect(
      networks.length,
      "no ['networks', ...] entry was cached — the hook never ran",
    ).toBeGreaterThan(0);
    expect(
      networks.map((query) => query.queryKey),
      "the two orderings produced two keys — the params component is not canonical",
    ).toEqual([["networks", 1, null, "dir=asc&q=cafe&sort=essid"]]);

    // ...and both renders asked the server the SAME question, so the canonical
    // ordering reached the request and not merely the key.
    //
    // MEASURED, and the reason this is not a call-COUNT assertion: the second
    // `renderHook` mounts a SECOND observer on the entry, and with the default
    // `staleTime: 0` a newly-mounted observer refetches a stale entry by design. Two
    // calls here is TanStack behaviour, not a second cache entry — the `toEqual`
    // above is what proves the keys collapsed. The count claim belongs to the
    // re-render test below, where no observer is added.
    const urls = fetchMock.mock.calls.map((call) => call[0]);
    expect(urls.length).toBeGreaterThan(0);
    expect(new Set(urls)).toEqual(
      new Set(["/sessions/1/networks?dir=asc&q=cafe&sort=essid"]),
    );
  });

  it("is untouched by invalidateQueries({queryKey: ['sessions']}) (T-06-23)", async () => {
    const fetchMock = stubFetch();
    const { queryClient, wrapper } = harness();

    const { result } = renderHook(
      () => useNetworks(1, "sort=best_power&dir=desc"),
      {
        wrapper,
      },
    );
    await waitFor(() => expect(result.current.data).toEqual(emptyPage));

    // ARM 1 — NON-EMPTY SUBJECT. An absence claim over an empty cache is trivially
    // true; STATE.md records that shape more than twenty times in Phase 5. Prove the
    // networks entry EXISTS and was fetched before claiming an invalidation missed it.
    //
    // Found by PREDICATE, not by the key literal. Measured: with `find({queryKey:
    // ["networks", 1, ...]})` the colliding-key falsification reddens HERE, on the
    // existence arm — which proves only that the key changed, not that the
    // invalidation reached it. A predicate keeps the entry findable under the
    // mutation so arms 2 and 3 are the ones that fire, which is the claim.
    const entry = queryClient
      .getQueryCache()
      .getAll()
      .find((query) => query.queryKey.includes("networks"));
    expect(
      entry,
      "the networks entry is not in the cache — the arm below would pass vacuously",
    ).toBeDefined();
    const fetchesBefore = fetchMock.mock.calls.length;
    expect(fetchesBefore).toBeGreaterThan(0);

    // ARM 2 — the upload's real post-success invalidation, spelled exactly as
    // `useUploadSession` spells it.
    await act(async () => {
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
    });

    // MEASURED, and the reason the fetch-count arm below is the load-bearing one:
    // under the colliding key `["sessions", "networks", id, ...]` this assertion
    // STAYS GREEN. `invalidateQueries` resolves only after the refetch it triggers,
    // and a completed refetch clears `isInvalidated` again — so awaiting it hides the
    // very flag it set. Kept because it names the mechanism; it is not the proof.
    expect(
      entry?.state.isInvalidated,
      "the session-list invalidation marked the networks page stale — the key shares a prefix with ['sessions']",
    ).toBe(false);
    expect(
      fetchMock.mock.calls.length,
      "the networks page was REFETCHED by a session-list invalidation — every cached table page under every filter would refetch on upload",
    ).toBe(fetchesBefore);
  });

  it("issues no request for a junk :id path segment (T-06-20)", async () => {
    const fetchMock = stubFetch();
    const { wrapper } = harness();

    // What `useParams()` actually hands back: an arbitrary string from the URL.
    const id = Number("../../ingest");
    expect(Number.isNaN(id)).toBe(true);

    const { result } = renderHook(() => useNetworks(id, "sort=best_power"), {
      wrapper,
    });

    // The query is disabled, so nothing is in flight and nothing ever will be.
    expect(result.current.fetchStatus).toBe("idle");
    expect(result.current.data).toBeUndefined();
    expect(
      fetchMock,
      "a request was built from a non-finite id — `enabled` is not guarding it",
    ).not.toHaveBeenCalled();

    // Anti-vacuity for the line above: the same harness DOES fetch for a real id, so
    // the spy is wired and the absence means the guard fired.
    const live = renderHook(() => useNetworks(1, "sort=best_power"), {
      wrapper,
    });
    await waitFor(() => expect(live.result.current.data).toEqual(emptyPage));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does not re-issue the fetch when the same hook re-renders", async () => {
    const fetchMock = stubFetch();
    const { wrapper } = harness();

    const { result, rerender } = renderHook(
      () => useNetworks(1, new URLSearchParams("sort=channel&dir=asc")),
      { wrapper },
    );
    await waitFor(() => expect(result.current.data).toEqual(emptyPage));
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // A fresh `URLSearchParams` every render — exactly what a real call site does.
    // Pitfall 2's failure mode is that this line fetches again.
    rerender();
    rerender();
    await waitFor(() => expect(result.current.isFetching).toBe(false));
    expect(
      fetchMock,
      "a re-render re-fetched — the key is not stable across renders",
    ).toHaveBeenCalledTimes(1);
  });
});

/**
 * D-113 / D-125: the lazy detail read, its disclosure-carrying key, and the purge that
 * makes "no probed SSID stays in the browser in redacted mode" a cache property.
 *
 * The BSSID is assembled at runtime by `syntheticMac` (T-07-09) — no capture identifier
 * appears in this file's source text.
 */
describe("useNetworkDetail and purgeRevealed (D-113, D-125)", () => {
  const bssidA = syntheticMac(0xa0);
  const bssidB = syntheticMac(0xa1);

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  /** Stub `fetch` to answer every request with one detail body (or a 404 refusal). */
  function stubDetailFetch(status = 200) {
    const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => {
      if (status !== 200) {
        const body = JSON.stringify({ error: "network not found", tier: 1 });
        return { ok: false, status, text: async () => body };
      }
      return { ok: true, status, json: async () => detailOf() };
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("redacted: requests the bare path with no query string at all (M7)", async () => {
    const fetchMock = stubDetailFetch();
    const { wrapper } = harness();

    const { result } = renderHook(
      () => useNetworkDetail(bssidA, "redacted"),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = fetchMock.mock.calls[0]?.[0] ?? "";
    expect(url).toBe(`/networks/${encodeURIComponent(bssidA)}`);
    expect(
      url.includes("?"),
      "the redacted request carries a query string — the reveal parameter must be absent, not false",
    ).toBe(false);
  });

  it("revealed: requests the path with ?reveal_probes=true", async () => {
    const fetchMock = stubDetailFetch();
    const { wrapper } = harness();

    const { result } = renderHook(
      () => useNetworkDetail(bssidA, "revealed"),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(fetchMock).toHaveBeenCalledWith(
      `/networks/${encodeURIComponent(bssidA)}?reveal_probes=true`,
      expect.anything(),
    );
  });

  it("caches the two disclosures under two distinct keys (M6)", async () => {
    stubDetailFetch();
    const { queryClient, wrapper } = harness();

    const redacted = renderHook(() => useNetworkDetail(bssidA, "redacted"), {
      wrapper,
    });
    const revealed = renderHook(() => useNetworkDetail(bssidA, "revealed"), {
      wrapper,
    });
    await waitFor(() => {
      expect(redacted.result.current.isSuccess).toBe(true);
      expect(revealed.result.current.isSuccess).toBe(true);
    });

    const keys = queryClient
      .getQueryCache()
      .getAll()
      .map((query) => JSON.stringify(query.queryKey));
    expect(keys).toContain(JSON.stringify(["network", bssidA, "redacted"]));
    expect(keys).toContain(JSON.stringify(["network", bssidA, "revealed"]));
    expect(
      new Set(keys).size,
      "one cache entry serves both disclosures — revealed names would answer a redacted read",
    ).toBe(2);
  });

  it("purgeRevealed removes every revealed entry and nothing else (M8)", () => {
    const { queryClient } = harness();
    queryClient.setQueryData(["network", bssidA, "revealed"], detailOf());
    queryClient.setQueryData(["network", bssidA, "redacted"], detailOf());
    queryClient.setQueryData(["network", bssidB, "revealed"], detailOf());
    queryClient.setQueryData(["networks", 1, ""], emptyPage);

    // Anti-vacuity: all four entries exist before the purge.
    expect(queryClient.getQueryCache().getAll()).toHaveLength(4);

    purgeRevealed(queryClient);

    const keys = queryClient
      .getQueryCache()
      .getAll()
      .map((query) => JSON.stringify(query.queryKey));
    expect(new Set(keys)).toEqual(
      new Set([
        JSON.stringify(["network", bssidA, "redacted"]),
        JSON.stringify(["networks", 1, ""]),
      ]),
    );
  });

  it("is untouched by invalidateQueries({queryKey: ['networks']}) — no shared prefix", async () => {
    stubDetailFetch();
    const { queryClient, wrapper } = harness();

    const { result } = renderHook(
      () => useNetworkDetail(bssidA, "redacted"),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const entry = queryClient
      .getQueryCache()
      .find({ queryKey: ["network", bssidA, "redacted"] });
    expect(entry, "the detail entry is not cached — the arm below would pass vacuously").toBeDefined();

    // Not awaited: an awaited invalidation completes its refetch and clears the flag.
    void queryClient.invalidateQueries({ queryKey: ["networks"] });
    expect(entry?.state.isInvalidated).toBe(false);
  });

  it("surfaces a 404 as an ApiError with status 404 and does not retry", async () => {
    const fetchMock = stubDetailFetch(404);
    // A client whose default WOULD retry: the hook's own `retry: false` is the subject.
    const queryClient = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client: queryClient }, children);

    const { result } = renderHook(
      () => useNetworkDetail(bssidA, "redacted"),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(result.current.error).toBeInstanceOf(ApiError);
    expect((result.current.error as ApiError).status).toBe(404);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("D-311: a window focus never refetches an open detail; staleTime stays 0", async () => {
    const fetchMock = stubDetailFetch();
    const { queryClient, wrapper } = harness();
    const toggle = async () => {
      act(() => {
        window.dispatchEvent(new Event("visibilitychange"));
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      await new Promise((r) => setTimeout(r, 0));
    };

    try {
      const { result } = renderHook(() => useNetworkDetail(bssidA, "redacted"), { wrapper });
      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      // Stale at once (staleTime not raised), so only the focus option can hold it back.
      expect(result.current.isStale).toBe(true);
      await toggle();
      expect(fetchMock, "the open detail refetched on window focus").toHaveBeenCalledTimes(1);

      // Positive control: the same toggle refetches a default-stale query in this client.
      const control = vi.fn(async () => "ok");
      const live = renderHook(() => useQuery({ queryKey: ["control"], queryFn: control }), {
        wrapper,
      });
      await waitFor(() => expect(live.result.current.isSuccess).toBe(true));
      await toggle();
      await waitFor(() => expect(control).toHaveBeenCalledTimes(2));
      void queryClient;
    } finally {
      focusManager.setFocused(undefined);
    }
  });

  it("passes TanStack's AbortSignal through to fetch", async () => {
    const fetchMock = stubDetailFetch();
    const { wrapper } = harness();

    const { result } = renderHook(
      () => useNetworkDetail(bssidA, "revealed"),
      { wrapper },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    const init = fetchMock.mock.calls[0]?.[1];
    expect(init?.signal).toBeInstanceOf(AbortSignal);
  });
});

describe("useSessionMap", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function stubPayload(payload: unknown) {
    const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => ({
      ok: true,
      json: async () => payload,
    }));
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("fetches /sessions/{id}/map once and caches it under [\"map\", id]", async () => {
    const payload = mapSample();
    const fetchMock = stubPayload(payload);
    const { queryClient, wrapper } = harness();

    const { result } = renderHook(() => useSessionMap(1), { wrapper });
    await waitFor(() => expect(result.current.data).toEqual(payload));

    expect(fetchMock.mock.calls[0]?.[0]).toBe("/sessions/1/map");
    expect(queryClient.getQueryData(["map", 1, null])).toEqual(result.current.data);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("issues no request for a junk id or while disabled", async () => {
    const payload = mapSample();
    const fetchMock = stubPayload(payload);
    const { wrapper } = harness();

    const junk = renderHook(() => useSessionMap(Number("abc")), { wrapper });
    expect(junk.result.current.fetchStatus).toBe("idle");
    const off = renderHook(() => useSessionMap(1, false), { wrapper });
    expect(off.result.current.fetchStatus).toBe("idle");
    expect(
      fetchMock,
      "a map request was made for a junk id or a disabled hook",
    ).not.toHaveBeenCalled();

    // Anti-vacuity: the same harness fetches for an enabled real id.
    const live = renderHook(() => useSessionMap(1), { wrapper });
    await waitFor(() => expect(live.result.current.data).toEqual(payload));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("a window refocus does not refetch the map (staleTime Infinity)", async () => {
    const fetchMock = stubPayload(mapSample());
    const { wrapper } = harness();
    const toggle = async () => {
      act(() => {
        focusManager.setFocused(false);
        focusManager.setFocused(true);
      });
      await new Promise((r) => setTimeout(r, 0));
    };

    try {
      const { result } = renderHook(() => useSessionMap(1), { wrapper });
      await waitFor(() => expect(result.current.data).toBeDefined());
      await toggle();
      expect(fetchMock, "the map payload was refetched on window focus").toHaveBeenCalledTimes(1);

      // Positive control: the toggle reaches TanStack Query, a default-stale read refetches.
      const control = stubPayload({ session_id: 1 });
      const other = harness();
      const live = renderHook(() => useSession(1), { wrapper: other.wrapper });
      await waitFor(() => expect(live.result.current.data).toBeDefined());
      await toggle();
      await waitFor(() => expect(control).toHaveBeenCalledTimes(2));
    } finally {
      focusManager.setFocused(undefined);
    }
  });
});

describe("query and saved-query hooks (Phase 10.1)", () => {
  const view = { hide: [], sort: "last_seen", dir: "desc" };
  let fetchMock: ReturnType<typeof vi.fn>;

  function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json", ...headers },
    });
  }

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("useQueryResults sends no request without q", async () => {
    const { wrapper } = harness();
    renderHook(() => useQueryResults(new URLSearchParams("sort=band")), { wrapper });
    renderHook(() => useQueryResults(null), { wrapper });
    await new Promise((r) => setTimeout(r, 20));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("useQueryResults fetches once and shares one entry across param order", async () => {
    fetchMock.mockImplementation(async () =>
      json({ rows: [], total: 0, scope_total: 0, limit: 50, offset: 0 }),
    );
    const { queryClient, wrapper } = harness();
    const a = renderHook(
      () => useQueryResults(new URLSearchParams("q=x&sort=band")),
      { wrapper },
    );
    await waitFor(() => expect(a.result.current.isSuccess).toBe(true));
    const b = renderHook(
      () => useQueryResults(new URLSearchParams("sort=band&q=x")),
      { wrapper },
    );
    await waitFor(() => expect(b.result.current.isSuccess).toBe(true));
    // One cache entry (a remount of a stale entry may refetch, so count entries, not calls).
    expect(queryClient.getQueryCache().getAll()).toHaveLength(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/query?q=x&sort=band");
  });

  it("useQueryFields reads /query/fields", async () => {
    fetchMock.mockImplementation(async () => json({ version: 1, fields: [] }));
    const { wrapper } = harness();
    const { result } = renderHook(() => useQueryFields(), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(fetchMock.mock.calls[0][0]).toBe("/query/fields");
  });

  it("create posts JSON and invalidates on success", async () => {
    fetchMock.mockImplementation(async () => json({ id: 1 }, 201));
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useCreateSavedQuery(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ name: "n", query: "{}", view });
    });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(fetchMock.mock.calls[0][0]).toBe("/saved-queries");
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe(
      "application/json",
    );
    expect(JSON.parse(init.body as string)).toEqual({ name: "n", query: "{}", view });
    expect(invalidatedKeys(invalidate)).toContain('["saved-queries"]');
  });

  it("a duplicate-name 422 rejects with the server refusal and invalidates nothing", async () => {
    fetchMock.mockImplementation(async () =>
      json(
        { error: "taken", tier: 1, operand: "name", existing_id: 7, existing_name: "n" },
        422,
      ),
    );
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useCreateSavedQuery(), { wrapper });
    let caught: unknown;
    await act(async () => {
      try {
        await result.current.mutateAsync({ name: "n", query: "{}", view });
      } catch (e) {
        caught = e;
      }
    });
    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).refusal?.existing_id).toBe(7);
    expect((caught as ApiError).message).toBe("taken");
    expect(invalidatedKeys(invalidate)).toEqual([]);
  });

  it("a successful delete drops the cached detail of that id (review CR-01)", async () => {
    const { queryClient, wrapper } = harness();
    fetchMock.mockImplementation(async () => new Response(null, { status: 204 }));
    queryClient.setQueryData(["saved-query", 3], { id: 3, name: "deleted" });
    queryClient.setQueryData(["saved-query", 4], { id: 4, name: "kept" });
    const del = renderHook(() => useDeleteSavedQuery(), { wrapper });
    await act(async () => {
      await del.result.current.mutateAsync(3);
    });
    expect(queryClient.getQueryData(["saved-query", 3])).toBeUndefined();
    expect(queryClient.getQueryData(["saved-query", 4])).toEqual({ id: 4, name: "kept" });
  });

  it("overwrite, rename and delete invalidate both saved keys on success only", async () => {
    const { invalidate, wrapper } = harness();
    fetchMock.mockImplementation(async (_p: string, init: RequestInit) =>
      init.method === "DELETE" ? new Response(null, { status: 204 }) : json({ id: 3 }),
    );
    const put = renderHook(() => useOverwriteSavedQuery(), { wrapper });
    const patch = renderHook(() => useRenameSavedQuery(), { wrapper });
    const del = renderHook(() => useDeleteSavedQuery(), { wrapper });
    await act(async () => {
      await put.result.current.mutateAsync({ id: 3, query: "{}", view });
      await patch.result.current.mutateAsync({ id: 3, name: "m" });
      await del.result.current.mutateAsync(3);
    });
    expect(fetchMock.mock.calls.map((c) => (c[1] as RequestInit).method)).toEqual([
      "PUT",
      "PATCH",
      "DELETE",
    ]);
    const keys = invalidatedKeys(invalidate);
    expect(keys.filter((k) => k === '["saved-queries"]')).toHaveLength(3);
    expect(keys.filter((k) => k === '["saved-query",3]')).toHaveLength(3);

    invalidate.mockClear();
    fetchMock.mockImplementation(async () => json({ error: "no", tier: 1 }, 422));
    await act(async () => {
      await put.result.current.mutateAsync({ id: 3, query: "{}", view }).catch(() => {});
      await del.result.current.mutateAsync(3).catch(() => {});
    });
    expect(invalidatedKeys(invalidate)).toEqual([]);
  });

  it("exportQuery returns the server's filename and rejects a refusal", async () => {
    fetchMock.mockImplementationOnce(async () =>
      new Response("a,b\n", {
        status: 200,
        headers: {
          "Content-Type": "text/csv",
          "Content-Disposition": 'attachment; filename="prowl-query.csv"',
        },
      }),
    );
    const ok = await exportQuery(new URLSearchParams("q=x"));
    expect(ok.filename).toBe("prowl-query.csv");
    expect(await ok.blob.text()).toBe("a,b\n");
    expect(fetchMock.mock.calls[0][0]).toBe("/query/export?q=x");

    fetchMock.mockImplementationOnce(async () => json({ error: "bad", tier: 1 }, 422));
    await expect(exportQuery(new URLSearchParams("q=x"))).rejects.toMatchObject({
      status: 422,
      refusal: { error: "bad" },
    });
  });

  it("a successful upload also invalidates query-results and query-fields", async () => {
    uploadSessionMock.mockResolvedValue(report);
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ name: "ref-drive", files: [file()] });
    });
    const keys = invalidatedKeys(invalidate);
    expect(keys).toContain('["query-results"]');
    expect(keys).toContain('["query-fields"]');
  });
});

describe("report hooks (Phase 10.2, D-287)", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  function json(body: unknown, status = 200) {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }
  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("reportRunParams encodes each value and omits absent ones", () => {
    expect(reportRunParams({})).toBe("");
    expect(reportRunParams({ scope: null, compareTo: "" })).toBe("");
    expect(reportRunParams({ scope: "a" })).toBe("?scope=a");
    expect(reportRunParams({ compareTo: "b" })).toBe("?compare_to=b");
    const both = reportRunParams({ scope: "k&x#y", compareTo: '{"a":1}' });
    expect(both).toBe("?scope=k%26x%23y&compare_to=%7B%22a%22%3A1%7D");
    const parsed = new URLSearchParams(both);
    expect(parsed.get("scope")).toBe("k&x#y");
    expect(parsed.get("compare_to")).toBe('{"a":1}');
  });

  it("list, limits and detail read their routes under their keys", async () => {
    fetchMock.mockImplementation(async () => json([]));
    const { queryClient, wrapper } = harness();
    const list = renderHook(() => useReports(), { wrapper });
    const limits = renderHook(() => useReportLimits(), { wrapper });
    const one = renderHook(() => useReport(7), { wrapper });
    await waitFor(() => expect(list.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(limits.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(one.result.current.isSuccess).toBe(true));
    const urls = fetchMock.mock.calls.map((c) => c[0]);
    expect(urls).toContain("/reports");
    expect(urls).toContain("/reports/limits");
    expect(urls).toContain("/reports/7");
    expect(queryClient.getQueryData(["reports"])).toEqual([]);
    expect(queryClient.getQueryData(["report-limits"])).toEqual([]);
    expect(queryClient.getQueryData(["report", 7])).toEqual([]);
  });

  it("useReport with a non-finite id or enabled=false sends no request", async () => {
    const { wrapper } = harness();
    renderHook(() => useReport(Number.NaN), { wrapper });
    renderHook(() => useReport(3, false), { wrapper });
    renderHook(() => useReportRun(Number.NaN, ""), { wrapper });
    await new Promise((r) => setTimeout(r, 20));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("useReportRun keys on params so two scopes are two cache entries", async () => {
    fetchMock.mockImplementation(async () => json({ sections: [] }));
    const { queryClient, wrapper } = harness();
    const a = renderHook(() => useReportRun(5, "?scope=a"), { wrapper });
    await waitFor(() => expect(a.result.current.isSuccess).toBe(true));
    const b = renderHook(() => useReportRun(5, "?scope=b"), { wrapper });
    await waitFor(() => expect(b.result.current.isSuccess).toBe(true));
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "/reports/5/run?scope=a",
      "/reports/5/run?scope=b",
    ]);
    expect(queryClient.getQueryData(["report-run", 5, "?scope=a"])).toBeDefined();
    expect(queryClient.getQueryData(["report-run", 5, "?scope=b"])).toBeDefined();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(2);
  });

  it("useReportRun keeps the previous run while the next params load", async () => {
    let release: (r: Response) => void = () => {};
    fetchMock.mockImplementationOnce(async () => json({ marker: "first" }));
    fetchMock.mockImplementationOnce(
      () => new Promise<Response>((r) => (release = r)),
    );
    const { wrapper } = harness();
    const { result, rerender } = renderHook(
      ({ p }: { p: string }) => useReportRun(5, p),
      { wrapper, initialProps: { p: "?scope=a" } },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    rerender({ p: "?scope=b" });
    await waitFor(() => expect(result.current.isPlaceholderData).toBe(true));
    expect(result.current.data).toEqual({ marker: "first" });
    release(json({ marker: "second" }));
    await waitFor(() => expect(result.current.data).toEqual({ marker: "second" }));
  });

  it("create posts, overwrite puts, rename patches, each invalidating on success", async () => {
    fetchMock.mockImplementation(async () => json({ id: 3 }));
    const { invalidate, wrapper } = harness();
    const create = renderHook(() => useCreateReport(), { wrapper });
    const put = renderHook(() => useOverwriteReport(), { wrapper });
    const patch = renderHook(() => useRenameReport(), { wrapper });
    await act(async () => {
      await create.result.current.mutateAsync({ name: "n", definition: "{}" });
      await put.result.current.mutateAsync({ id: 3, definition: "{\"v\":1}" });
      await patch.result.current.mutateAsync({ id: 3, name: "m" });
    });
    const calls = fetchMock.mock.calls.map((c) => [
      c[0],
      (c[1] as RequestInit).method,
      JSON.parse((c[1] as RequestInit).body as string),
    ]);
    expect(calls).toEqual([
      ["/reports", "POST", { name: "n", definition: "{}" }],
      ["/reports/3", "PUT", { definition: '{"v":1}' }],
      ["/reports/3", "PATCH", { name: "m" }],
    ]);
    const keys = invalidatedKeys(invalidate);
    expect(keys.filter((k) => k === '["reports"]')).toHaveLength(3);
    expect(keys.filter((k) => k === '["report",3]')).toHaveLength(2);
  });

  it("a refused write (422) invalidates nothing", async () => {
    fetchMock.mockImplementation(async () => json({ error: "no", operand: "x", tier: 1 }, 422));
    const { invalidate, wrapper } = harness();
    const create = renderHook(() => useCreateReport(), { wrapper });
    const put = renderHook(() => useOverwriteReport(), { wrapper });
    const patch = renderHook(() => useRenameReport(), { wrapper });
    const del = renderHook(() => useDeleteReport(), { wrapper });
    invalidate.mockClear();
    await act(async () => {
      await create.result.current.mutateAsync({ name: "n", definition: "{}" }).catch(() => {});
      await put.result.current.mutateAsync({ id: 3, definition: "{}" }).catch(() => {});
      await patch.result.current.mutateAsync({ id: 3, name: "m" }).catch(() => {});
      await del.result.current.mutateAsync(3).catch(() => {});
    });
    expect(invalidatedKeys(invalidate)).toEqual([]);
  });

  it("delete drops that report's detail and every run, keeping other reports", async () => {
    fetchMock.mockImplementation(async () => new Response(null, { status: 204 }));
    const { invalidate, queryClient, wrapper } = harness();
    queryClient.setQueryData(["report", 3], { id: 3 });
    queryClient.setQueryData(["report", 4], { id: 4 });
    queryClient.setQueryData(["report-run", 3, ""], { r: 1 });
    queryClient.setQueryData(["report-run", 3, "?scope=a"], { r: 2 });
    queryClient.setQueryData(["report-run", 4, ""], { r: 3 });
    const del = renderHook(() => useDeleteReport(), { wrapper });
    await act(async () => {
      await del.result.current.mutateAsync(3);
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/reports/3");
    expect((fetchMock.mock.calls[0][1] as RequestInit).method).toBe("DELETE");
    expect(queryClient.getQueryData(["report", 3])).toBeUndefined();
    expect(queryClient.getQueryData(["report-run", 3, ""])).toBeUndefined();
    expect(queryClient.getQueryData(["report-run", 3, "?scope=a"])).toBeUndefined();
    expect(queryClient.getQueryData(["report", 4])).toEqual({ id: 4 });
    expect(queryClient.getQueryData(["report-run", 4, ""])).toEqual({ r: 3 });
    expect(invalidatedKeys(invalidate)).toContain('["reports"]');
  });

  it("exportReport returns the server's filename and rejects a refusal", async () => {
    fetchMock.mockImplementationOnce(async () =>
      new Response("# r\n", {
        status: 200,
        headers: {
          "Content-Type": "text/markdown",
          "Content-Disposition": 'attachment; filename="prowl-report-x.md"',
        },
      }),
    );
    const ok = await exportReport(9, "?scope=a");
    expect(ok.filename).toBe("prowl-report-x.md");
    expect(await ok.blob.text()).toBe("# r\n");
    expect(fetchMock.mock.calls[0][0]).toBe("/reports/9/export?scope=a");
    fetchMock.mockImplementationOnce(async () => json({ error: "bad", operand: "o", tier: 1 }, 422));
    await expect(exportReport(9, "")).rejects.toMatchObject({
      status: 422,
      refusal: { error: "bad" },
    });
  });

  it("a successful upload invalidates the report list and every run", async () => {
    uploadSessionMock.mockResolvedValue(report);
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ name: "ref-drive", files: [file()] });
    });
    const keys = invalidatedKeys(invalidate);
    expect(keys).toContain('["reports"]');
    expect(keys).toContain('["report-run"]');
  });
});

// ---------------------------------------------------------------------------
// Phase 17: rename, impact, delete, link resolution (17-12).
// ---------------------------------------------------------------------------

function jsonRes(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubJson(body: unknown, status = 200) {
  const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => jsonRes(body, status));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** Entries for two session ids, in every per-id key family plus network details. */
function seedTwoSessions(queryClient: QueryClient) {
  for (const id of [1, 2]) {
    queryClient.setQueryData(["session", id, "keyB"], { id });
    queryClient.setQueryData(["pqc", id, "keyB"], {});
    queryClient.setQueryData(["map", id, "keyB"], {});
    queryClient.setQueryData(["networks", id, "keyB", "q"], {});
    queryClient.setQueryData(["session-link", id, "k"], {});
  }
  queryClient.setQueryData(["network", "aa", "redacted"], {});
  queryClient.setQueryData(["sessions"], []);
}

describe("purgeSessions (D-407)", () => {
  it("removes the deleted ids' entries and nothing for other ids", () => {
    const { queryClient } = harness();
    seedTwoSessions(queryClient);
    purgeSessions(queryClient, [1]);
    for (const family of ["session", "pqc", "map", "session-link"]) {
      const tail = family === "session-link" ? "k" : "keyB";
      expect(queryClient.getQueryData([family, 1, tail])).toBeUndefined();
      expect(queryClient.getQueryData([family, 2, tail])).toBeDefined();
    }
    expect(queryClient.getQueryData(["networks", 1, "keyB", "q"])).toBeUndefined();
    expect(queryClient.getQueryData(["networks", 2, "keyB", "q"])).toBeDefined();
    expect(queryClient.getQueryData(["network", "aa", "redacted"])).toBeUndefined();
  });

  it("removes every session-impact entry (WR-06)", () => {
    const { queryClient } = harness();
    queryClient.setQueryData(["session-impact", [2, "keyB"]], { x: 1 });
    queryClient.setQueryData(["session-impact", 2], { x: 2 });
    purgeSessions(queryClient, [2]);
    expect(queryClient.getQueryCache().findAll({ queryKey: ["session-impact"] })).toEqual([]);
  });

  it("invalidates the lists", () => {
    const { queryClient, invalidate } = harness();
    purgeSessions(queryClient, [1]);
    const keys = invalidatedKeys(invalidate);
    for (const k of [
      "sessions", "summary", "query-results", "query-fields", "reports", "report",
      "report-run", "saved-queries", "saved-query",
    ]) {
      expect(keys).toContain(JSON.stringify([k]));
    }
  });
});

describe("useDeleteSessions", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("posts the pairs and purges only on success", async () => {
    const result200 = { deleted: [{ session_id: 1, session_key: "a", display_name: "A" }], snapshot: null, snapshots_kept: 5 };
    const fetchMock = stubJson(result200);
    const { queryClient, wrapper } = harness();
    seedTwoSessions(queryClient);
    const { result } = renderHook(() => useDeleteSessions(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync([{ id: 1, session_key: "a" }]);
    });
    const [path, init] = fetchMock.mock.calls[0];
    expect(path).toBe("/sessions/delete");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ sessions: [{ id: 1, session_key: "a" }] });
    expect(queryClient.getQueryData(["session", 1, "keyB"])).toBeUndefined();
    expect(queryClient.getQueryData(["session", 2, "keyB"])).toBeDefined();
  });

  it("purges nothing on error", async () => {
    stubJson({ error: "no", operand: "o", tier: 1 }, 409);
    const { queryClient, wrapper } = harness();
    seedTwoSessions(queryClient);
    const { result } = renderHook(() => useDeleteSessions(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync([{ id: 1, session_key: "a" }]).catch(() => undefined);
    });
    expect(queryClient.getQueryData(["session", 1, "keyB"])).toBeDefined();
    expect(queryClient.getQueryData(["network", "aa", "redacted"])).toBeDefined();
  });
});

describe("useRenameSession (D-416)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends exactly {session_key, label} verbatim and invalidates the label readers", async () => {
    const fetchMock = stubJson({ session_id: 3, session_key: "k", name: "n", session_label: " x " });
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useRenameSession(3), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ session_key: "k", label: " x " });
    });
    const [path, init] = fetchMock.mock.calls[0];
    expect(path).toBe("/sessions/3");
    expect(init?.method).toBe("PATCH");
    expect(JSON.parse(String(init?.body))).toEqual({ session_key: "k", label: " x " });
    const keys = invalidatedKeys(invalidate);
    for (const k of [
      ["sessions"], ["session", 3], ["pqc", 3], ["network"], ["query-results"],
      ["query-fields"], ["report-run"],
    ]) {
      expect(keys).toContain(JSON.stringify(k));
    }
  });

  it("invalidates nothing on error", async () => {
    stubJson({ error: "no", operand: "o", tier: 1 }, 422);
    const { invalidate, wrapper } = harness();
    const { result } = renderHook(() => useRenameSession(3), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ session_key: "k", label: "x" }).catch(() => undefined);
    });
    expect(invalidate).not.toHaveBeenCalled();
  });
});

describe("useSessionImpact", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("posts the pairs under ['session-impact', ...[id, session_key]]", async () => {
    const fetchMock = stubJson({ sessions: [] });
    const { queryClient, wrapper } = harness();
    const pairs = [{ id: 4, session_key: "a" }, { id: 5, session_key: "b" }];
    renderHook(() => useSessionImpact(pairs, true), { wrapper });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [path, init] = fetchMock.mock.calls[0];
    expect(path).toBe("/sessions/impact");
    expect(JSON.parse(String(init?.body))).toEqual({ sessions: pairs });
    expect(queryClient.getQueryCache().find({ queryKey: ["session-impact", [4, "a"], [5, "b"]] })).toBeDefined();
  });

  it("does not fetch while disabled", async () => {
    const fetchMock = stubJson({});
    const { wrapper } = harness();
    renderHook(() => useSessionImpact([{ id: 4, session_key: "a" }], false), { wrapper });
    await new Promise((r) => setTimeout(r, 20));
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("useSessionLink (SESS-10)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("encodes k and keys by (id, k)", async () => {
    const fetchMock = stubJson({ state: "live", session: null, tombstone: null, db: "d" });
    const { queryClient, wrapper } = harness();
    renderHook(() => useSessionLink(7, "a b&c"), { wrapper });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock.mock.calls[0][0]).toBe("/sessions/7/link?k=a+b%26c");
    expect(queryClient.getQueryCache().find({ queryKey: ["session-link", 7, "a b&c"] })).toBeDefined();
  });

  it("sends no query string without a key and no request for a junk id", async () => {
    const fetchMock = stubJson({ state: "live", session: null, tombstone: null, db: "d" });
    const { wrapper } = harness();
    renderHook(() => useSessionLink(7, null), { wrapper });
    renderHook(() => useSessionLink(Number.NaN, null), { wrapper });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock.mock.calls[0][0]).toBe("/sessions/7/link");
  });

  it("refetches on mount over a pre-seeded cache (isFetchedAfterMount gates the answer)", async () => {
    const fetchMock = stubJson({ state: "deleted", session: null, tombstone: null, db: "d" });
    const { queryClient, wrapper } = harness();
    queryClient.setQueryData(["session-link", 7, "k1"], { state: "live", session: null, tombstone: null, db: "d" });
    const { result } = renderHook(() => useSessionLink(7, "k1"), { wrapper });
    expect(result.current.isFetchedAfterMount).toBe(false);
    await waitFor(() => expect(result.current.isFetchedAfterMount).toBe(true));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(result.current.data?.state).toBe("deleted");
  });

  it("drops the entry once the last observer unmounts (gcTime 0)", async () => {
    stubJson({ state: "live", session: null, tombstone: null, db: "d" });
    const { queryClient, wrapper } = harness();
    const { result, unmount } = renderHook(() => useSessionLink(7, "k2"), { wrapper });
    await waitFor(() => expect(result.current.isFetchedAfterMount).toBe(true));
    unmount();
    await waitFor(() =>
      expect(queryClient.getQueryCache().find({ queryKey: ["session-link", 7, "k2"] })).toBeUndefined(),
    );
  });
});

describe("identity-keyed per-id reads (CR-01)", () => {
  afterEach(() => vi.unstubAllGlobals());

  const providerFor = (client: QueryClient, value: SessionIdentity | null) =>
    ({ children }: { children: ReactNode }) =>
      createElement(
        QueryClientProvider,
        { client },
        createElement(SessionIdentityContext.Provider, { value }, children),
      );

  it("with no provider the map caches under a null identity", async () => {
    stubJson(mapSample());
    const { queryClient, wrapper } = harness();
    const { result } = renderHook(() => useSessionMap(1), { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(queryClient.getQueryData(["map", 1, null])).toBeDefined();
  });

  it("inside a provider all four families carry the gate-resolved key", async () => {
    stubJson({});
    const { queryClient } = harness();
    const wrapper = providerFor(queryClient, { id: 1, sessionKey: "keyB" });
    renderHook(
      () => [useSessionMap(1), useNetworks(1, "b=2&a=1"), useSession(1), usePqcPosture(1)],
      { wrapper },
    );
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(4));
    const keys = queryClient.getQueryCache().getAll().map((q) => JSON.stringify(q.queryKey));
    expect(new Set(keys)).toEqual(
      new Set([
        JSON.stringify(["map", 1, "keyB"]),
        JSON.stringify(["networks", 1, "keyB", "a=1&b=2"]),
        JSON.stringify(["session", 1, "keyB"]),
        JSON.stringify(["pqc", 1, "keyB"]),
      ]),
    );
  });

  it("a read of another id than the gate resolved keys with null", async () => {
    stubJson({});
    const { queryClient } = harness();
    const wrapper = providerFor(queryClient, { id: 1, sessionKey: "keyB" });
    renderHook(() => useSession(5), { wrapper });
    await waitFor(() => expect(queryClient.getQueryData(["session", 5, null])).toBeDefined());
  });

  it("purgeSessions and prefix invalidations still reach the identity-keyed entries", () => {
    const { queryClient, invalidate } = harness();
    queryClient.setQueryData(["map", 1, "keyB"], {});
    queryClient.setQueryData(["networks", 1, "keyB", "q"], {});
    queryClient.setQueryData(["map", 2, "keyB"], {});
    purgeSessions(queryClient, [1]);
    expect(queryClient.getQueryData(["map", 1, "keyB"])).toBeUndefined();
    expect(queryClient.getQueryData(["networks", 1, "keyB", "q"])).toBeUndefined();
    expect(queryClient.getQueryData(["map", 2, "keyB"])).toBeDefined();
    void invalidate;
    void queryClient.invalidateQueries({ queryKey: ["map"] });
    expect(queryClient.getQueryState(["map", 2, "keyB"])!.isInvalidated).toBe(true);
  });
});

describe("compare hooks (Phase 19, D-473)", () => {
  afterEach(() => vi.unstubAllGlobals());

  function stubCompare(status = 200) {
    const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => ({
      ok: status < 400,
      status,
      text: async () => JSON.stringify({ error: "needs two", operand: "keys", tier: 1 }),
      json: async () =>
        status < 400 ? { rows: [], total: 0 } : { error: "needs two", operand: "keys", tier: 1 },
    }));
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("useCompareNetworks fetches once per (keys, params) and keys on the ordered array", async () => {
    const fetchMock = stubCompare();
    const { queryClient, wrapper } = harness();
    const params = new URLSearchParams("sessions=a,b&sort=ssid");
    const { result, rerender } = renderHook(() => useCompareNetworks(["b", "a"], params), { wrapper });
    await waitFor(() => expect(result.current.data).toBeDefined());
    rerender();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toMatch(/^\/compare\/networks\?/);
    renderHook(() => useCompareNetworks(["a", "b"], params), { wrapper });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const keys = queryClient.getQueryCache().getAll().map((q) => JSON.stringify(q.queryKey));
    expect(new Set(keys).size).toBe(2);
    expect(keys.every((k) => k.startsWith('["compare","networks",'))).toBe(true);
  });

  it("useCompareNetworks keeps the previous page while the next params load", async () => {
    stubCompare();
    const { wrapper } = harness();
    const { result, rerender } = renderHook(
      ({ q }: { q: string }) => useCompareNetworks(["a", "b"], new URLSearchParams(q)),
      { wrapper, initialProps: { q: "offset=0" } },
    );
    await waitFor(() => expect(result.current.data).toBeDefined());
    rerender({ q: "offset=50" });
    expect(result.current.data).toBeDefined();
    expect(result.current.isPlaceholderData).toBe(true);
    await waitFor(() => expect(result.current.isPlaceholderData).toBe(false));
  });

  it("a 422 is not retried and surfaces an ApiError, even with no keys", async () => {
    const fetchMock = stubCompare(422);
    const { wrapper } = harness();
    const { result } = renderHook(() => useCompareNetworks([], new URLSearchParams()), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect((result.current.error as ApiError).refusal).not.toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("useCompareMap fetches once and is not refetched on remount", async () => {
    const fetchMock = stubCompare();
    const { wrapper } = harness();
    const params = new URLSearchParams("sessions=a,b");
    const first = renderHook(() => useCompareMap(["a", "b"], params), { wrapper });
    await waitFor(() => expect(first.result.current.data).toBeDefined());
    first.unmount();
    const second = renderHook(() => useCompareMap(["a", "b"], params), { wrapper });
    expect(second.result.current.data).toBeDefined();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toMatch(/^\/compare\/map\?/);
  });

  it("useCompareMap does not retry a refusal", async () => {
    const fetchMock = stubCompare(422);
    const { wrapper } = harness();
    const { result } = renderHook(() => useCompareMap([], new URLSearchParams()), { wrapper });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("purgeSessions removes every compare entry and keeps unrelated ones", () => {
    const { queryClient } = harness();
    queryClient.setQueryData(["compare", "networks", ["a", "b"], "x"], {});
    queryClient.setQueryData(["compare", "map", ["a", "b"], "x"], {});
    queryClient.setQueryData(["unrelated", 1], {});
    purgeSessions(queryClient, [9]);
    expect(queryClient.getQueryCache().findAll({ queryKey: ["compare"] })).toEqual([]);
    expect(queryClient.getQueryData(["unrelated", 1])).toBeDefined();
  });

  it("upload success invalidates ['compare']", async () => {
    uploadSessionMock.mockResolvedValue(report);
    const { queryClient, wrapper } = harness();
    queryClient.setQueryData(["compare", "map", ["a", "b"], "x"], {});
    const { result } = renderHook(() => useUploadSession(), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ files: [file()] } as never);
    });
    expect(queryClient.getQueryState(["compare", "map", ["a", "b"], "x"])?.isInvalidated).toBe(true);
  });

  it("rename success invalidates ['compare']", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => ({}), text: async () => "{}" })));
    const { queryClient, wrapper } = harness();
    queryClient.setQueryData(["compare", "networks", ["a", "b"], "x"], {});
    const { result } = renderHook(() => useRenameSession(3), { wrapper });
    await act(async () => {
      await result.current.mutateAsync({ session_key: "k", label: "x" });
    });
    expect(queryClient.getQueryState(["compare", "networks", ["a", "b"], "x"])?.isInvalidated).toBe(true);
  });
});
