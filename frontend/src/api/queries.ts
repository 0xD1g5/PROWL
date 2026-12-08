/**
 * The TanStack Query layer: four reads and one upload mutation.
 *
 * Query keys are literal arrays declared here and nowhere else — `["sessions"]`,
 * `["session", id, sessionKey]`, `["summary"]`, `["networks", id, sessionKey, params]`,
 * `["network", bssid, disclosure]`, `["pqc", id, sessionKey]` and `["map", id, sessionKey]`. They are the contract between the reads and the
 * invalidation the upload performs (it invalidates `["sessions"]`, `["summary"]` and the
 * `["map"]` prefix), so a second declaration elsewhere would be a
 * second copy of that contract.
 *
 * `["network", …]` is the SINGULAR noun on purpose: it shares no first element with
 * `["networks", …]`, so a prefix invalidation of the table pages never reaches a
 * detail entry, and the purge of revealed detail entries never reaches a page.
 *
 * Phase 10.1 adds five more first elements, each shared with no other key and none a
 * prefix of another: `"query-fields"`, `"query-results"`, `"saved-queries"` (plural,
 * the list) and `"saved-query"` (singular, one detail). None begins with `"sessions"`,
 * `"session"`, `"networks"`, `"network"`, `"map"`, `"pqc"` or `"summary"`; a successful
 * upload also invalidates `["query-results"]` and `["query-fields"]`.
 *
 * Phase 17 adds `"session-link"` (`["session-link", id, k]`, never cached across mounts) and
 * `"session-impact"` (`["session-impact", ...[id, session_key]]`), each a first element shared with no
 * other key.
 *
 * The per-id reads carry the `session_key` the gate resolved (`api/sessionIdentity.ts`), or
 * null outside a gate (CR-01): an entry cached for one drive can never answer a read for
 * another drive that reused the id, which matters most for the map's `staleTime: Infinity`
 * payload. Prefix invalidations (`["map"]`, `["session", id]`) still reach these keys.
 *

 * **The reveal parameter is sent only while the disclosure is revealed (D-125).** A
 * redacted detail request carries no query string at all, and the disclosure is part
 * of the key, so a redacted read can never be answered from a revealed entry.
 */

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type {
  QueryClient,
  UseMutationResult,
  UseQueryResult,
} from "@tanstack/react-query";
import { useRef, useState } from "react";
import { getBlob, getJson, sendJson } from "./client.ts";
import type {
  CompareMap,
  ComparePage,
  IngestReport,
  NetworkDetail,
  NetworkDetailResponse,
  NetworkPage,
  PqcPosture,
  QueryFields,
  QueryPage,
  ReportDetail,
  ReportLimits,
  ReportRun,
  ReportSummary,
  SavedQueryDetail,
  SavedQuerySummary,
  SavedQueryView,
  SessionCard,
  SessionDeleteResult,
  SessionDetail,
  SessionImpact,
  SessionLabelResult,
  SessionLink,
  SessionMap,
  SessionRef,
  Summary,
} from "./types.ts";
import { useSessionIdentityKey } from "./sessionIdentity.ts";
import { uploadSession } from "./upload.ts";

/** The session cards behind SESS-02's list. Key: `["sessions"]`. */
export function useSessions(): UseQueryResult<SessionCard[]> {
  return useQuery({
    queryKey: ["sessions"],
    queryFn: () => getJson<SessionCard[]>("/sessions"),
  });
}

/**
 * One session's detail. Key: `["session", id, sessionKey]`.
 *
 * Added for WR-06. `PlaceholderPane` told the operator `The session loaded fine.`
 * without ever loading the session — `/app/sessions/999999/map` printed that sentence
 * for a session that does not exist. This is what makes the sentence true.
 *
 * The key is NOT `["sessions", id]`. `invalidateQueries({queryKey: ["sessions"]})`
 * matches by PREFIX, so that spelling would make every post-upload invalidation also
 * refetch every individual session detail in the cache. `["session", id]` is a
 * distinct key, and the singular/plural distinction is the only thing keeping them
 * apart — which is why it is written down here rather than left to be noticed.
 *
 * `enabled` is false for a non-finite id, so a junk path segment produces no request
 * at all rather than a `GET /sessions/NaN`.
 */
export function useSession(id: number): UseQueryResult<SessionDetail> {
  const sessionKey = useSessionIdentityKey(id);
  return useQuery({
    queryKey: ["session", id, sessionKey],
    queryFn: () => getJson<SessionDetail>(`/sessions/${id}`),
    enabled: Number.isFinite(id),
    retry: false,
  });
}

/**
 * One session's post-quantum posture (PQC-04 / PQC-05, Phase 07.4). Key: `["pqc", id, sessionKey]`.
 *
 * Modelled on `useSession`. The first element `"pqc"` is shared with no other key, so
 * no prefix invalidation of the session or network keys reaches it by accident. Every
 * figure in the payload is the server's (D-193); this hook only fetches it.
 *
 * `enabled` is false for a non-finite id, so a junk path segment produces no request.
 */
export function usePqcPosture(id: number): UseQueryResult<PqcPosture> {
  const sessionKey = useSessionIdentityKey(id);
  return useQuery({
    queryKey: ["pqc", id, sessionKey],
    queryFn: () => getJson<PqcPosture>(`/sessions/${id}/pqc`),
    enabled: Number.isFinite(id),
    retry: false,
  });
}

/**
 * One session's route map (MAP-01, MAP-02, Phase 08). Key: `["map", id, sessionKey]`; its first element
 * is shared with no other key. `enabled` is false for a non-finite id (no
 * `GET /sessions/NaN/map`) and while the caller says so: the route waits for the session
 * read, so a refused session makes no map request (UI-SPEC Every State). `staleTime:
 * Infinity`: the payload is about 1.3 MB raw, and a focus refetch would re-download it
 * (RESEARCH Pitfall 9). The payload DOES change after an ingest, because `ingest_service.py`
 * re-runs interpolation across every tracked session, so a successful upload invalidates
 * the `["map"]` prefix (an invalidated query is stale regardless of staleTime and refetches
 * on its next mount, WR-05). The view is fitted once per session id regardless.
 */
export function useSessionMap(id: number, enabled = true): UseQueryResult<SessionMap> {
  const sessionKey = useSessionIdentityKey(id);
  return useQuery({
    queryKey: ["map", id, sessionKey],
    queryFn: () => getJson<SessionMap>(`/sessions/${id}/map`),
    enabled: Number.isFinite(id) && enabled,
    retry: false,
    staleTime: Infinity,
  });
}

/**
 * The parameter component of the networks key: one canonical string per logical
 * parameter set.
 *
 * **A string, not an object, and sorted.** TanStack Query hashes keys structurally, so
 * an object would in principle work — but the caller rebuilds its parameters on every
 * render, and RESEARCH Pitfall 2 names the consequence: a fresh literal per render is
 * a fresh key per render, and a key that changes every render defeats the cache
 * entirely. A string is stable BY VALUE, so two renders that mean the same thing
 * produce the same key no matter how the caller assembled it. Sorting the entries is
 * what makes `?a=1&b=2` and `?b=2&a=1` one cache entry instead of two; duplicate keys
 * keep their relative order by value, so a repeated parameter cannot collide with a
 * different one.
 *
 * The canonical ordering has to live somewhere, and the module docstring above says
 * where: keys are declared here and nowhere else, so this is not inlined at the call
 * site.
 */
function canonicalParams(params: URLSearchParams | string): string {
  const entries = [...new URLSearchParams(params).entries()];
  entries.sort(([leftKey, leftValue], [rightKey, rightValue]) =>
    leftKey === rightKey
      ? leftValue.localeCompare(rightValue)
      : leftKey.localeCompare(rightKey),
  );
  const canonical = new URLSearchParams();
  for (const [key, value] of entries) canonical.append(key, value);
  return canonical.toString();
}

/**
 * One page of TBL-06's network table. Key: `["networks", id, sessionKey, <canonical params>]`.
 *
 * **The key shares no prefix with the session list's.** `invalidateQueries` matches by
 * PREFIX — the reason `useSession` above is `["session", id]` and not the plural — so
 * a networks key beginning with the plural noun of the session list would make every
 * post-upload invalidation also refetch every table page cached under every filter
 * combination. `"networks"` is its own first element, which keeps the two independent
 * (T-06-23), and the plural-noun-first shape matches the rest of this module.
 *
 * **The third element is canonically ordered** — see `canonicalParams`. Unordered
 * parameters rebuilt per render produce a different key per render and the cache stops
 * existing (Pitfall 2, T-06-22).
 *
 * **`enabled` is false for a non-finite id** (T-06-20), copied from `useSession`.
 * `useParams()` hands back an arbitrary string from the URL; a junk `:id` segment
 * becomes `NaN` and produces no request at all rather than a `GET /sessions/NaN/
 * networks`. The request path interpolates the NUMBER, never the raw segment — a
 * segment like `../../ingest` in a template literal builds a request to a different
 * endpoint entirely.
 *
 * **`placeholderData: keepPreviousData`** keeps the outgoing page's rows mounted while
 * the next page is in flight, which is UI-SPEC § B: without it the table blanks on
 * every page click. The v4 top-level boolean spelling of this option no longer exists
 * in Query v5 and is not what is written here — the literal is deliberately not spelled
 * out in this comment, for the reason `client.ts` and `ErrorPanel.tsx` both record: a
 * criterion its own explanation can fail is not a criterion.
 *
 * **Why the server pages, filters and sorts at all (D-79) — and it is NOT speed.**
 * RESEARCH measured the 19-request client-side walk of all 3,706 rows at 0.42 s /
 * 1.26 MiB, which REFUTES the performance argument (F-3). D-79 stands on CORRECTNESS:
 * the API is the one authority for the filter and sort semantics — the literal-needle
 * substring rule (D-76), the Unicode casefold, `unknown` as a real stored value, and
 * the unconditional `a.bssid` tie-break (D-64) that is the only reason an ordering is
 * total across pages. Two implementations of one contract is how they drift.
 */
export function useNetworks(
  id: number,
  params: URLSearchParams | string,
): UseQueryResult<NetworkPage> {
  const sessionKey = useSessionIdentityKey(id);
  const query = canonicalParams(params);
  return useQuery({
    queryKey: ["networks", id, sessionKey, query],
    queryFn: () =>
      getJson<NetworkPage>(
        query
          ? `/sessions/${id}/networks?${query}`
          : `/sessions/${id}/networks`,
      ),
    enabled: Number.isFinite(id),
    retry: false,
    placeholderData: keepPreviousData,
  });
}

/**
 * One page of the cross-session comparison table (Phase 19, D-473 Arm A).
 * Key: `["compare", "networks", keys, <canonical params>]`.
 *
 * **The `"compare"` family shares no prefix with any per-session family**, so a per-id
 * purge or a `["networks"]` invalidation never reaches it, and its own purge is the
 * wholesale `removeQueries(["compare"])` in {@link purgeSessions}. **`keys` stay in URL
 * order inside the key**: the server re-orders them, but a different link is a different
 * entry. `params` is the output of `buildCompareNetworksQuery` and already carries the
 * scope; this hook never constructs scope itself.
 *
 * **No `enabled` guard, deliberately.** A bare `/app/compare` link has no keys; the server
 * is the one judge of a bad key list and answers 422, which reaches the page's refusal
 * panel. A disabled query would sit pending forever with no refusal (D-457, D-483).
 *
 * `placeholderData: keepPreviousData` keeps the outgoing page mounted across a sort, page
 * or status click (Pattern 9). `retry: false`: a 422/404 is a fact, not a transient (D-457).
 */
export function useCompareNetworks(
  keys: readonly string[],
  params: URLSearchParams,
): UseQueryResult<ComparePage> {
  const query = canonicalParams(params);
  return useQuery({
    queryKey: ["compare", "networks", keys, query],
    queryFn: () =>
      getJson<ComparePage>(query ? `/compare/networks?${query}` : "/compare/networks"),
    retry: false,
    placeholderData: keepPreviousData,
  });
}

/**
 * The cross-session comparison map payload (Phase 19, D-473).
 * Key: `["compare", "map", keys, <canonical params>]`.
 *
 * Same key family and ordering rules as {@link useCompareNetworks}, and likewise no
 * `enabled` guard. `staleTime: Infinity` and `retry: false` follow {@link useSessionMap}:
 * the payload is never paged and can be 1-3 MB, so neither a focus refetch nor a retry
 * after a refusal may re-download it. Upload and rename invalidate `["compare"]`, which
 * makes it stale regardless of `staleTime`.
 *
 * WR-02: the previous payload is kept as placeholder while a `randomized` or `hide_self`
 * change loads, so the canvas stays mounted (no refit, the operator's pan and zoom kept) and
 * the header and toolbar keep focus. Only for the SAME ordered key set: a different drive set
 * is a different comparison, and borrowing its payload would fit the new fit key to the old
 * tracks.
 */
function sameKeyList(a: unknown, b: readonly string[]): boolean {
  return Array.isArray(a) && a.length === b.length && a.every((k, i) => k === b[i]);
}

export function useCompareMap(
  keys: readonly string[],
  params: URLSearchParams,
): UseQueryResult<CompareMap> {
  const query = canonicalParams(params);
  return useQuery({
    queryKey: ["compare", "map", keys, query],
    queryFn: () => getJson<CompareMap>(query ? `/compare/map?${query}` : "/compare/map"),
    retry: false,
    staleTime: Infinity,
    placeholderData: (previous, previousQuery) =>
      previousQuery !== undefined && sameKeyList(previousQuery.queryKey[2], keys)
        ? previous
        : undefined,
  });
}

/**
 * Whether probed SSIDs are shown (D-122). The operator's choice, owned by
 * `hooks/useProbeDisclosure.ts`; this module only keys and requests by it.
 */
export type Disclosure = "revealed" | "redacted";

/** The ONE frontend spelling of the backend's opt-in parameter (07-09 census). */
const REVEAL_PARAM = "reveal_probes";

/**
 * One network's detail, fetched lazily when its row is expanded (D-113).
 * Key: `["network", bssid, disclosure]`.
 *
 * **The disclosure is in the key (D-125, T-07-15).** Without it one entry would serve
 * both modes, and a redacted render could be answered with revealed names cached
 * earlier. **The parameter is appended only when revealed (T-07-14)** — the redacted
 * request is the bare path, so the server's own default does the redacting.
 *
 * The BSSID is `encodeURIComponent`-ed: it is a path segment built from data, and a
 * raw colon-separated value is not the only thing that could arrive here.
 *
 * `retry: false`, copied from `useSession`: a 404 for a BSSID is a fact, not a
 * transient. `refetchOnWindowFocus: false` (D-311): a focus never refetches an open detail. No stand-in data option: a different network's detail must never stand in
 * for this one while it loads (UI-SPEC § 16). TanStack's `signal` is threaded into
 * `getJson` so that {@link purgeRevealed} aborts a revealed request in flight.
 */
export function useNetworkDetail(
  bssid: string,
  disclosure: Disclosure,
): UseQueryResult<NetworkDetail> {
  const base = `/networks/${encodeURIComponent(bssid)}`;
  const path = disclosure === "revealed" ? `${base}?${REVEAL_PARAM}=true` : base;
  return useQuery({
    queryKey: ["network", bssid, disclosure],
    queryFn: ({ signal }) => getJson<NetworkDetail>(path, { signal }),
    retry: false,
    // D-311: an open detail is never refetched behind the operator's back on window
    // focus. The freshness window is deliberately NOT raised: the upload path does not invalidate
    // `["network"]`, so a collapse-and-reopen (a remount) must still re-request.
    refetchOnWindowFocus: false,
  });
}

/**
 * The same read as {@link useNetworkDetail}, typed for the union a placeholder BSSID
 * returns (Phase 13, D-341). SAME path construction and SAME query key
 * `["network", bssid, disclosure]`, so {@link purgeRevealed} covers it (D-354).
 */
export function usePlaceholderDetail(
  bssid: string,
  disclosure: Disclosure,
): UseQueryResult<NetworkDetailResponse> {
  const base = `/networks/${encodeURIComponent(bssid)}`;
  const path = disclosure === "revealed" ? `${base}?${REVEAL_PARAM}=true` : base;
  return useQuery({
    queryKey: ["network", bssid, disclosure],
    queryFn: ({ signal }) => getJson<NetworkDetailResponse>(path, { signal }),
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/**
 * Evict every revealed detail entry from the cache (D-125, T-07-16).
 *
 * `removeQueries` destroys each matched query, which cancels any request in flight
 * (and, through the signal, aborts its fetch). Redacted detail entries and the
 * `["networks", …]` pages are untouched: the predicate reads the third key element,
 * and the `["network"]` prefix cannot match the plural.
 */
export function purgeRevealed(client: QueryClient): void {
  client.removeQueries({
    queryKey: ["network"],
    predicate: (query) => query.queryKey[2] === "revealed",
  });
}

/** SESS-01's DB-wide metric row. Key: `["summary"]`. */
export function useSummary(): UseQueryResult<Summary> {
  return useQuery({
    queryKey: ["summary"],
    queryFn: () => getJson<Summary>("/summary"),
  });
}

/** Which half of the upload is running. Drives `UploadControl`'s two indicators. */
export type UploadPhase = "idle" | "uploading" | "ingesting";

/** Bytes on the wire so far, and the total the browser knows about. Phase A only. */
export interface UploadSent {
  loaded: number;
  total: number;
}

export interface UploadVariables {
  name: string;
  files: File[];
}

export type UseUploadSessionResult = UseMutationResult<
  IngestReport,
  Error,
  UploadVariables
> & {
  phase: UploadPhase;
  sent: UploadSent;
  cancel: () => void;
};

/**
 * The upload mutation, its two-phase state, and its cancellation.
 *
 * **The controller is owned here, not by the library.** TanStack Query v5 supplies an
 * `AbortSignal` to QUERIES, not to mutations — `mutationFn` receives the variables and
 * nothing else — so the caller owns the `AbortController` if cancellation is to exist
 * at all.
 *
 * **On success BOTH keys are invalidated, and both are load-bearing.** `["sessions"]`
 * is the obvious one: it is what makes the new card appear in place without a reload,
 * which is SESS-04's final clause. `["summary"]` is the one that is easy to forget and
 * would be silently wrong: the metric row is DB-WIDE (D-05/D-06) — distinct AP and
 * client counts across every session — so a new session changes every figure in it.
 * Leaving it stale would show a freshly-ingested database describing itself with the
 * numbers it had before the ingest.
 *
 * **On FAILURE nothing is invalidated** (T-05-50). `onSettled` resets the phase but
 * does not refetch: a refused upload changed nothing server-side, and a refetch there
 * would present a re-read of unchanged data as though something had landed.
 */
export function useUploadSession(): UseUploadSessionResult {
  const queryClient = useQueryClient();
  const [phase, setPhase] = useState<UploadPhase>("idle");
  const [sent, setSent] = useState<UploadSent>({ loaded: 0, total: 0 });
  const controller = useRef<AbortController | null>(null);

  const mutation = useMutation<IngestReport, Error, UploadVariables>({
    mutationFn: (variables: UploadVariables) => {
      const ownController = new AbortController();
      controller.current = ownController;
      setSent({ loaded: 0, total: 0 });
      setPhase("uploading");
      return uploadSession({
        ...variables,
        onProgress: (loaded, total) => setSent({ loaded, total }),
        onSent: () => setPhase("ingesting"),
        signal: ownController.signal,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sessions"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["map"] });
      // A new session changes scope totals and the session vocabulary (Phase 10.1).
      queryClient.invalidateQueries({ queryKey: ["query-results"] });
      queryClient.invalidateQueries({ queryKey: ["query-fields"] });
      // A new session changes what a report scope resolves to (D-273: a report is a
      // question, not a snapshot), so the list and every cached run are stale.
      queryClient.invalidateQueries({ queryKey: ["reports"] });
      queryClient.invalidateQueries({ queryKey: ["report-run"] });
      // An ingest re-walks interpolation across tracked sessions, so positions and err_m
      // can move (Phase 19).
      queryClient.invalidateQueries({ queryKey: ["compare"] });
    },
    onSettled: () => {
      setPhase("idle");
      controller.current = null;
    },
  });

  return {
    ...mutation,
    phase,
    sent,
    /**
     * Abort the request in flight.
     *
     * **Cancelling is not free, and the UI must not imply it is.** Aborting the XHR
     * stops the BROWSER sending; it does not stop the server. `post_ingest` is
     * synchronous on a threadpool with no job store (D-53), so a request already past
     * its last byte will finish ingesting regardless of what this function does — the
     * session lands, and the operator who pressed cancel was told otherwise.
     *
     * That is why `UploadControl` offers a cancel affordance ONLY during Phase A,
     * where aborting genuinely prevents the ingest. Offering one during Phase B would
     * be a control that claims an effect it does not have.
     */
    cancel: () => controller.current?.abort(),
  };
}

// ---------------------------------------------------------------------------
// Phase 10.1: the query builder and saved queries.
// ---------------------------------------------------------------------------

/** The server's field allowlist, limits and vocabulary (D-254). Key: `["query-fields"]`. */
export function useQueryFields(): UseQueryResult<QueryFields> {
  return useQuery({
    queryKey: ["query-fields"],
    queryFn: () => getJson<QueryFields>("/query/fields"),
    retry: false,
  });
}

/**
 * One page of query results (D-260). Key: `["query-results", <canonical params>]`.
 *
 * `enabled` only when the params hold `q`: a URL with no query sends no request.
 * `keepPreviousData` keeps the outgoing page mounted while the next loads.
 */
export function useQueryResults(
  params: URLSearchParams | null,
): UseQueryResult<QueryPage> {
  const query = params === null ? "" : canonicalParams(params);
  return useQuery({
    queryKey: ["query-results", query],
    queryFn: () => getJson<QueryPage>(`/query?${query}`),
    enabled: params !== null && params.has("q"),
    retry: false,
    placeholderData: keepPreviousData,
  });
}

/** The saved-query list. Key: `["saved-queries"]`. */
export function useSavedQueries(
  enabled: boolean,
): UseQueryResult<SavedQuerySummary[]> {
  return useQuery({
    queryKey: ["saved-queries"],
    queryFn: () => getJson<SavedQuerySummary[]>("/saved-queries"),
    enabled,
    retry: false,
  });
}

/** One saved query, re-validated by the server on read. Key: `["saved-query", id]`. */
export function useSavedQuery(
  id: number | null,
): UseQueryResult<SavedQueryDetail> {
  return useQuery({
    queryKey: ["saved-query", id],
    queryFn: () => getJson<SavedQueryDetail>(`/saved-queries/${id}`),
    enabled: id !== null && Number.isFinite(id),
    retry: false,
  });
}

export interface CreateSavedQueryVariables {
  name: string;
  query: string;
  view: SavedQueryView;
}

export interface OverwriteSavedQueryVariables {
  id: number;
  query: string;
  view: SavedQueryView;
}

export interface RenameSavedQueryVariables {
  id: number;
  name: string;
}

/**
 * Invalidate the saved-query keys. Called from `onSuccess` ONLY (T-10.1-53): a refused
 * write changed nothing server-side, and a refetch would present unchanged data as new.
 */
function invalidateSaved(client: QueryClient, id?: number): void {
  client.invalidateQueries({ queryKey: ["saved-queries"] });
  if (id !== undefined) {
    client.invalidateQueries({ queryKey: ["saved-query", id] });
  }
}

/** `POST /saved-queries`. A duplicate name rejects with the server's refusal (R-10.1-8). */
export function useCreateSavedQuery(): UseMutationResult<
  SavedQueryDetail | undefined,
  Error,
  CreateSavedQueryVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: CreateSavedQueryVariables) =>
      sendJson<SavedQueryDetail>("POST", "/saved-queries", v),
    onSuccess: () => invalidateSaved(client),
  });
}

/** `PUT /saved-queries/{id}`: the explicit overwrite. */
export function useOverwriteSavedQuery(): UseMutationResult<
  SavedQueryDetail | undefined,
  Error,
  OverwriteSavedQueryVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, query, view }: OverwriteSavedQueryVariables) =>
      sendJson<SavedQueryDetail>("PUT", `/saved-queries/${id}`, { query, view }),
    onSuccess: (_data, v) => invalidateSaved(client, v.id),
  });
}

/** `PATCH /saved-queries/{id}`: rename. */
export function useRenameSavedQuery(): UseMutationResult<
  SavedQueryDetail | undefined,
  Error,
  RenameSavedQueryVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: RenameSavedQueryVariables) =>
      sendJson<SavedQueryDetail>("PATCH", `/saved-queries/${id}`, { name }),
    onSuccess: (_data, v) => invalidateSaved(client, v.id),
  });
}

/** `DELETE /saved-queries/{id}` (204). */
export function useDeleteSavedQuery(): UseMutationResult<
  undefined,
  Error,
  number
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await sendJson<undefined>("DELETE", `/saved-queries/${id}`);
      return undefined;
    },
    onSuccess: (_data, id) => {
      // Review CR-01: a deleted entry's detail is DROPPED, not merely invalidated. An
      // inactive invalidated entry keeps its data for `gcTime`, and opening an id that
      // names a different entry later would show the deleted one before the refetch.
      client.removeQueries({ queryKey: ["saved-query", id], exact: true });
      invalidateSaved(client, id);
    },
  });
}

/**
 * Fetch the CSV export as a blob named by the server's `Content-Disposition` (D-264).
 * Not cached. A refusal rejects with the JSON {@link ApiError} and yields no file.
 */
export function exportQuery(
  params: URLSearchParams,
): Promise<{ blob: Blob; filename: string | null }> {
  return getBlob(`/query/export?${params.toString()}`);
}

/**
 * Fetch the comparison CSV, built and named by the server (D-493, D-494). Not cached; a
 * refusal rejects with the JSON {@link ApiError}. The browser never assembles the file.
 */
export function exportCompare(
  params: URLSearchParams,
): Promise<{ blob: Blob; filename: string | null }> {
  return getBlob(`/compare/export?${params.toString()}`);
}

// ---------------------------------------------------------------------------
// Phase 10.2: reports (D-287).
// ---------------------------------------------------------------------------

/** The report list. Key: `["reports"]`. */
export function useReports(): UseQueryResult<ReportSummary[]> {
  return useQuery({
    queryKey: ["reports"],
    queryFn: () => getJson<ReportSummary[]>("/reports"),
    retry: false,
  });
}

/** One stored report (D-287). Key: `["report", id]`; no request when `id` is not finite. */
export function useReport(
  id: number,
  enabled = true,
): UseQueryResult<ReportDetail> {
  return useQuery({
    queryKey: ["report", id],
    queryFn: () => getJson<ReportDetail>(`/reports/${id}`),
    enabled: enabled && Number.isFinite(id),
    retry: false,
  });
}

/** The server's report limits (D-287). Key: `["report-limits"]`. */
export function useReportLimits(): UseQueryResult<ReportLimits> {
  return useQuery({
    queryKey: ["report-limits"],
    queryFn: () => getJson<ReportLimits>("/reports/limits"),
    retry: false,
  });
}

export interface ReportRunInput {
  /** The scope text as `encodeScope` produced it. */
  scope?: string | null;
  compareTo?: string | null;
}

/**
 * The run/export search string: `scope` and `compare_to` each present only when given,
 * both percent-encoded (T-10.2-61), so `&` or `#` inside a key cannot split the query.
 */
export function reportRunParams({ scope, compareTo }: ReportRunInput): string {
  const parts: string[] = [];
  if (scope) parts.push(`scope=${encodeURIComponent(scope)}`);
  if (compareTo) parts.push(`compare_to=${encodeURIComponent(compareTo)}`);
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

/**
 * A report run (D-287). Key: `["report-run", id, params]`. The key carries the canonical
 * params string so Back / Forward reuse cache entries; `keepPreviousData` keeps the
 * outgoing run mounted while a new scope loads.
 */
export function useReportRun(
  id: number,
  params: string,
  enabled = true,
): UseQueryResult<ReportRun> {
  return useQuery({
    queryKey: ["report-run", id, params],
    queryFn: () => getJson<ReportRun>(`/reports/${id}/run${params}`),
    enabled: enabled && Number.isFinite(id),
    retry: false,
    placeholderData: keepPreviousData,
  });
}

export interface CreateReportVariables {
  name: string;
  /** The definition's canonical JSON text. */
  definition: string;
}

export interface OverwriteReportVariables {
  id: number;
  definition: string;
}

export interface RenameReportVariables {
  id: number;
  name: string;
}

/** Invalidate report keys; called from `onSuccess` ONLY (a refused write changed nothing). */
function invalidateReports(client: QueryClient, id?: number): void {
  client.invalidateQueries({ queryKey: ["reports"] });
  if (id !== undefined) {
    client.invalidateQueries({ queryKey: ["report", id] });
  }
}

/** `POST /reports`. */
export function useCreateReport(): UseMutationResult<
  ReportDetail | undefined,
  Error,
  CreateReportVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: CreateReportVariables) =>
      sendJson<ReportDetail>("POST", "/reports", v),
    onSuccess: () => invalidateReports(client),
  });
}

/** `PUT /reports/{id}`: the explicit overwrite of the definition. */
export function useOverwriteReport(): UseMutationResult<
  ReportDetail | undefined,
  Error,
  OverwriteReportVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, definition }: OverwriteReportVariables) =>
      sendJson<ReportDetail>("PUT", `/reports/${id}`, { definition }),
    onSuccess: (_data, v) => {
      // The definition changed, so any cached run of it is stale too.
      client.invalidateQueries({ queryKey: ["report-run", v.id] });
      invalidateReports(client, v.id);
    },
  });
}

/** `PATCH /reports/{id}`: rename. */
export function useRenameReport(): UseMutationResult<
  ReportDetail | undefined,
  Error,
  RenameReportVariables
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: RenameReportVariables) =>
      sendJson<ReportDetail>("PATCH", `/reports/${id}`, { name }),
    onSuccess: (_data, v) => invalidateReports(client, v.id),
  });
}

/** `DELETE /reports/{id}` (204). */
export function useDeleteReport(): UseMutationResult<undefined, Error, number> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await sendJson<undefined>("DELETE", `/reports/${id}`);
      return undefined;
    },
    onSuccess: (_data, id) => {
      // 10.1 CR-01 precedent: a deleted report's detail and runs are DROPPED.
      client.removeQueries({ queryKey: ["report", id], exact: true });
      client.removeQueries({ queryKey: ["report-run", id] });
      invalidateReports(client, id);
    },
  });
}

/**
 * Fetch the report export as a blob named by the server's `Content-Disposition`
 * (D-287, D-264 precedent). Not cached. A refusal rejects with the JSON ApiError.
 */
export function exportReport(
  id: number,
  params: string,
): Promise<{ blob: Blob; filename: string | null }> {
  return getBlob(`/reports/${id}/export${params}`);
}

// ---------------------------------------------------------------------------
// Phase 17: session rename and delete (D-407, D-416).
// ---------------------------------------------------------------------------

/**
 * Drop every cache entry keyed to the deleted ids, then invalidate what lists them.
 *
 * Per-id entries (`session`, `pqc`, `map`, `networks`, `session-link`) are REMOVED, not
 * invalidated: an inactive invalidated entry keeps its data for `gcTime`, and SQLite may
 * hand the freed id to a later session, so the old payload must not be servable. Other
 * ids are untouched. Network details are removed wholesale (a BSSID may have lost its
 * only session). Runs only from a mutation's `onSuccess`.
 */
export function purgeSessions(client: QueryClient, ids: number[]): void {
  const gone = new Set(ids);
  const perId = new Set(["session", "pqc", "map", "networks", "session-link"]);
  client.removeQueries({
    predicate: (query) => {
      const [family, id] = query.queryKey;
      return typeof family === "string" && perId.has(family) && typeof id === "number" && gone.has(id);
    },
  });
  client.removeQueries({ queryKey: ["network"] });
  // Phase 19 (D-407 precedent): a comparison naming a deleted drive must not stay servable;
  // wholesale removal is safe because compare keys are links, not ids.
  client.removeQueries({ queryKey: ["compare"] });
  // WR-06: after a delete every cached impact is wrong (shared-vs-only-here counts moved).
  client.removeQueries({ queryKey: ["session-impact"] });
  for (const key of [
    "sessions", "summary", "query-results", "query-fields", "reports", "report",
    "report-run", "saved-queries", "saved-query",
  ]) {
    client.invalidateQueries({ queryKey: [key] });
  }
}

export interface RenameSessionVariables {
  session_key: string;
  /** Sent verbatim; the empty string clears the label. */
  label: string;
}

/** `PATCH /sessions/{id}`: set or clear the display label. */
export function useRenameSession(
  id: number,
): UseMutationResult<SessionLabelResult | undefined, Error, RenameSessionVariables> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ session_key, label }: RenameSessionVariables) =>
      sendJson<SessionLabelResult>("PATCH", `/sessions/${id}`, { session_key, label }),
    onSuccess: () => {
      // D-416: the label shows wherever a session name does, without a reload.
      for (const queryKey of [
        ["sessions"], ["session", id], ["pqc", id], ["network"],
        ["query-results"], ["query-fields"], ["report-run"],
      ]) {
        client.invalidateQueries({ queryKey });
      }
      // Labels appear in compare sessions (Phase 19).
      client.invalidateQueries({ queryKey: ["compare"] });
    },
  });
}

/**
 * `POST /sessions/impact`: what deleting these sessions would remove. Always fresh.
 *
 * WR-06: the impact on screen must be the impact of the exact pairs being deleted. The key
 * carries each (id, session_key) pair, so a reused id is a different entry, and gcTime 0
 * drops it when the dialog closes.
 */
export function useSessionImpact(
  pairs: SessionRef[],
  enabled: boolean,
): UseQueryResult<SessionImpact> {
  return useQuery({
    queryKey: ["session-impact", ...pairs.map((p) => [p.id, p.session_key])],
    queryFn: async () => (await sendJson<SessionImpact>("POST", "/sessions/impact", { sessions: pairs }))!,
    enabled: enabled && pairs.length > 0,
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });
}

/** `POST /sessions/delete`. The cache is purged in `onSuccess` only. */
export function useDeleteSessions(): UseMutationResult<
  SessionDeleteResult | undefined,
  Error,
  SessionRef[]
> {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (pairs: SessionRef[]) =>
      sendJson<SessionDeleteResult>("POST", "/sessions/delete", { sessions: pairs }),
    onSuccess: (_data, pairs) => purgeSessions(client, pairs.map((p) => p.id)),
  });
}

/**
 * `GET /sessions/{id}/link?k=`: who holds this id right now. Key: `["session-link", id, k]`.
 *
 * `staleTime: 0, gcTime: 0, refetchOnMount: "always", retry: false`: a link resolution is
 * never served from cache to a fresh mount, because another tab or a terminal
 * `prowl ingest` can hand the id to a different drive between mounts and `purgeSessions`
 * only sees same-tab deletes (SESS-10).
 */
export function useSessionLink(id: number, k: string | null): UseQueryResult<SessionLink> {
  return useQuery({
    queryKey: ["session-link", id, k ?? null],
    queryFn: () => {
      const query = k ? `?${new URLSearchParams({ k }).toString()}` : "";
      return getJson<SessionLink>(`/sessions/${id}/link${query}`);
    },
    enabled: Number.isFinite(id),
    staleTime: 0,
    gcTime: 0,
    refetchOnMount: "always",
    retry: false,
  });
}
