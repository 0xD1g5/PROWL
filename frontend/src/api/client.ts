/**
 * The fetch wrapper. Small on purpose: its whole job is to surface the API's ONE
 * refusal shape without inventing prose.
 *
 * **D-17: there is no generic message anywhere in this frontend.** When a request is
 * refused, the operator reads the server's own `error` string verbatim, because the
 * server is the only party that knows what was refused — it names the guard, the
 * operand and the tier. A generic apology would replace a specific, actionable
 * sentence with a shrug, and this project's core value is not lying about what it
 * knows. `ErrorPanel` (UI-SPEC § 7) renders `{error, operand, tier}` verbatim, as
 * TEXT and never as HTML (T-05-25).
 *
 * The two phrases this rule is enforced by grep against are deliberately NOT written
 * anywhere in this tree, not even inside a comment explaining them: a criterion a
 * docstring can fail is a criterion nobody can trust (the measured IN-03 failure
 * mode, recorded in `03-09-SUMMARY.md` and hit again here on the first draft of this
 * very paragraph). See `05-VALIDATION.md` V-21 for the scans themselves.
 *
 * **Paths are root-relative, always.** `/sessions`, `/summary`, `/ingest`. In dev
 * Vite's proxy forwards them to `127.0.0.1:8000` (`vite.config.ts`); in production
 * D-01 puts the bundle and the API in one uvicorn process on one port, so
 * same-origin resolves them with no configuration at all. No absolute URL appears in
 * this file — an absolute scheme-and-host here would be a remote fetch from an
 * application whose offline-capability is a hard constraint (T-05-27), and it would
 * also be a base URL
 * that has to be right in two environments instead of zero. The scheme literals the
 * V-21 scan greps for are not spelled out in this comment, for the reason `types.ts`
 * and the D-17 note above both record: a criterion its own explanation can fail is
 * not a criterion.
 */

import type { ApiRefusal } from "./types.ts";

/**
 * A refused request, carrying what the server actually said.
 *
 * `refusal` is `null` when the body was not parseable as the refusal shape — in which
 * case `body` holds the raw response text. Both forms are carried rather than
 * normalised into one, because "the server refused and explained itself" and "the
 * server returned something this client cannot read" are different facts and a
 * renderer that could not tell them apart would have to guess at prose.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly refusal: ApiRefusal | null;
  readonly body: string;

  constructor(status: number, refusal: ApiRefusal | null, body: string) {
    // The message is the server's own sentence when there is one. When there is not,
    // it states only what is known -- the status and the bytes received -- and
    // fabricates no explanation for them.
    super(refusal ? refusal.error : `HTTP ${status}: ${body}`);
    this.name = "ApiError";
    this.status = status;
    this.refusal = refusal;
    this.body = body;
  }
}

/**
 * `true` when a parsed JSON body is the API's refusal shape.
 *
 * Checked structurally rather than assumed: a non-2xx from something that is not this
 * API (a proxy, a gateway, an HTML error page) must not be presented as though the
 * API had refused with a tier it never assigned.
 */
function isApiRefusal(value: unknown): value is ApiRefusal {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.error === "string" && typeof candidate.tier === "number"
  );
}

/**
 * GET a root-relative path and parse it as `T`.
 *
 * On a non-2xx this rejects with an {@link ApiError} carrying the status and the
 * parsed refusal. It never substitutes a message of its own.
 *
 * `init.signal` is optional and exists for the detail read (07-05, D-125): TanStack
 * Query hands a query function an `AbortSignal`, and threading it through here is what
 * makes purging a revealed cache entry ABORT the request in flight rather than merely
 * discard its bytes on arrival. Callers that pass nothing behave exactly as before.
 */
export async function getJson<T>(
  path: string,
  init?: { signal?: AbortSignal },
): Promise<T> {
  const response = await fetch(path, {
    headers: { Accept: "application/json" },
    signal: init?.signal,
  });

  if (!response.ok) {
    throw await refusalFrom(response);
  }

  return (await response.json()) as T;
}

/**
 * POST a body and parse the response as `T`. Used by the upload path, whose refusals
 * (`413`, `GuardError`) are exactly the ones a generic message would destroy: they
 * name the limit that was exceeded or the guard that fired, and UI-SPEC § 7 offers no
 * retry button for them because retrying the identical request cannot succeed.
 */
export async function postJson<T>(path: string, body: BodyInit): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { Accept: "application/json" },
    body,
  });

  if (!response.ok) {
    throw await refusalFrom(response);
  }

  return (await response.json()) as T;
}

/**
 * Send a JSON request (POST, PUT, PATCH or DELETE) and parse the response as `T`.
 *
 * `Content-Type: application/json` is set only when a body is given. A refusal rejects
 * with the server's own body through {@link refusalFrom} (D-17). A 204 resolves
 * `undefined`. `postJson` is separate and unchanged: the upload relies on it setting
 * no content type.
 */
export async function sendJson<T>(
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T | undefined> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (!response.ok) {
    throw await refusalFrom(response);
  }
  if (response.status === 204) return undefined;
  return (await response.json()) as T;
}

/**
 * GET a file. The filename is the server's `Content-Disposition` filename, or null
 * when absent; it is never composed in the browser (D-264). A refusal rejects with the
 * JSON {@link ApiError} and yields no blob.
 */
export async function getBlob(
  path: string,
): Promise<{ blob: Blob; filename: string | null }> {
  const response = await fetch(path);
  if (!response.ok) {
    throw await refusalFrom(response);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /(?:^|;)\s*filename="([^"]*)"/.exec(disposition);
  return { blob: await response.blob(), filename: match ? match[1] : null };
}

/** Read a failed response into an {@link ApiError}, inventing nothing. */
async function refusalFrom(response: Response): Promise<ApiError> {
  const text = await response.text();
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    // Not JSON at all. Carry the status and the raw bytes; say nothing more.
    return new ApiError(response.status, null, text);
  }
  return new ApiError(
    response.status,
    isApiRefusal(parsed) ? withCheckedDeleted(parsed) : null,
    text,
  );
}

/**
 * Keep a refusal's `deleted` only when it has the three-string shape (T-17-74);
 * anything else is dropped so a view never renders a malformed tombstone.
 */
function withCheckedDeleted(refusal: ApiRefusal): ApiRefusal {
  const raw: unknown = refusal.deleted;
  if (raw === undefined) return refusal;
  const { deleted: _drop, ...rest } = refusal;
  void _drop;
  if (typeof raw === "object" && raw !== null) {
    const d = raw as Record<string, unknown>;
    if (
      typeof d.session_key === "string" &&
      typeof d.label === "string" &&
      typeof d.deleted_utc === "string"
    ) {
      return { ...rest, deleted: { session_key: d.session_key, label: d.label, deleted_utc: d.deleted_utc } };
    }
  }
  return rest;
}
