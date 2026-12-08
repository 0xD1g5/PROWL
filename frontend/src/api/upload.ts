/**
 * The upload transport: one `XMLHttpRequest`, two phases, and the server's own words.
 *
 * **Why XHR and not the modern request API (D-14).** The modern one still exposes no
 * upload-progress event, and the streaming-request-body workaround
 * (`ReadableStream` body + `duplex: "half"`) is doubly unavailable here: Chrome
 * implements it only over HTTP/2, Firefox not at all — and uvicorn 0.54.0 serves
 * HTTP/1.1 only. `XMLHttpRequest` is the only tier where upload progress exists,
 * which is why this one module reaches past `api/client.ts` for its transport.
 *
 * **The two phases, and why they look different (D-14).**
 *   - Phase A is MEASURABLE: `xhr.upload.onprogress` reports real bytes on the wire.
 *   - Phase B begins at the last byte and is NOT measurable: `post_ingest` is
 *     synchronous by design (D-53) — a plain `def` on a threadpool with no job store —
 *     so nothing on the server publishes ingest progress. A percentage during Phase B
 *     would be INVENTED, which is D-09's error wearing different clothes.
 *
 * **D-15 / D-17: the server's refusal reaches the operator unaltered.** Nothing in
 * this file rewrites, truncates or sentence-cases a server-supplied string. The only
 * transformation performed is a KEY rename on the 413 body (see `refusalFromBody`),
 * and the string itself is carried through byte-for-byte.
 */

import type { ApiRefusal, IngestReport } from "./types.ts";

/**
 * A refusal as this frontend is prepared to render it.
 *
 * Structurally a widened {@link ApiRefusal}: `tier` is optional here, and that is a
 * MEASURED correction rather than laxity. `backend/app.py::_error_body` always emits
 * `{error, tier, ...}`, so every handler-produced refusal has a tier. But the 413
 * ceiling is enforced one tier BELOW the framework — `backend/limits.py`'s
 * `RequestSizeLimitMiddleware._refuse` writes its own `JSONResponse` and never reaches
 * `_error_body`, so its body is `{detail, measured_bytes, max_bytes}` with no `error`
 * key and no `tier` at all. Declaring `tier` required and filling in a number would be
 * fabricating a tier the server never assigned, on the exact payload D-15 names as the
 * one that must arrive unaltered. So the type says what is true: sometimes there is no
 * tier, and `ErrorPanel` renders the heading without one.
 */
export interface SurfacedRefusal {
  error: string;
  tier?: number;
  operand?: string;
  session_key?: string;
}

/** An {@link ApiRefusal} is always a valid {@link SurfacedRefusal}; this pins it. */
const _apiRefusalIsSurfaceable: (r: ApiRefusal) => SurfacedRefusal = (r) => r;
void _apiRefusalIsSurfaceable;

/**
 * A refused upload, carrying the status and what the server actually said.
 *
 * `refusal` is `null` when the response body was not readable as either refusal shape
 * — a proxy's HTML page, a truncated body — because "the server refused and explained
 * itself" and "something answered and this client cannot read it" are different facts.
 */
export class UploadError extends Error {
  readonly status: number;
  readonly refusal: SurfacedRefusal | null;

  constructor(status: number, refusal: SurfacedRefusal | null) {
    // The message IS the server's sentence when there is one. When there is not, it
    // states only the status, which is the only thing known.
    super(refusal ? refusal.error : `HTTP ${status}`);
    this.name = "UploadError";
    this.status = status;
    this.refusal = refusal;
  }
}

/**
 * Read a response body into a {@link SurfacedRefusal}, inventing nothing.
 *
 * Two shapes are accepted, and the second is not a convenience — it is the 413 the
 * upload path is most likely to meet:
 *
 *  1. `{error, tier, operand?, session_key?}` — the API's ONE handler-produced shape
 *     (`backend/app.py::_error_body`, restated at `get_session`'s 404 arm: a caller
 *     parses one payload shape from this API, not two).
 *  2. `{detail, ...}` — `backend/limits.py`'s size ceiling, which is an ASGI
 *     middleware writing its own response, plus any framework `HTTPException`. Its
 *     sentence lives under `detail`.
 *
 * The second arm renames the KEY and copies the VALUE unchanged. That distinction is
 * the whole of D-15 here: `detail` and `error` are two names for the same sentence,
 * and re-keying it is not paraphrasing it. No case is changed, no text is truncated,
 * and no clause is added — the operator reads the ceiling's own measured byte counts.
 */
export function refusalFromBody(body: unknown): SurfacedRefusal | null {
  if (typeof body !== "object" || body === null) return null;
  const candidate = body as Record<string, unknown>;

  if (typeof candidate.error === "string") {
    const refusal: SurfacedRefusal = { error: candidate.error };
    if (typeof candidate.tier === "number") refusal.tier = candidate.tier;
    if (typeof candidate.operand === "string") refusal.operand = candidate.operand;
    if (typeof candidate.session_key === "string") {
      refusal.session_key = candidate.session_key;
    }
    return refusal;
  }

  if (typeof candidate.detail === "string") {
    // Key renamed, sentence untouched. No tier: the middleware assigned none.
    return { error: candidate.detail };
  }

  return null;
}

export interface UploadSessionArgs {
  name: string;
  files: File[];
  /** Phase A only. Called with real bytes when the length is computable. */
  onProgress: (sent: number, total: number) => void;
  /** Phase A -> Phase B. The last byte is on the wire; ingest is now unobservable. */
  onSent: () => void;
  signal?: AbortSignal;
}

/**
 * POST one session to `/ingest` and resolve its report.
 *
 * The multipart field names are PINNED by V-19 (`tests/test_api_ingest.py`) against
 * the real route: a required `name` field plus one repeated part per file. Renaming
 * the repeated part to the singular yields 400 with operand `OPERAND_NEITHER_SUPPLIED`
 * — `post_ingest` accepts exactly one of `folder` and `files`, and the browser never
 * sends `folder` (that names a path the SERVER can see, not one the browser has).
 */
export function uploadSession({
  name,
  files,
  onProgress,
  onSent,
  signal,
}: UploadSessionArgs): Promise<IngestReport> {
  return new Promise<IngestReport>((resolve, reject) => {
    const body = new FormData();
    body.append("name", name);
    for (const file of files) body.append("files", file, file.name);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/ingest");
    xhr.responseType = "json";

    // ---- PHASE A boundary: the only measurable phase. ------------------------
    xhr.upload.onprogress = (event: ProgressEvent) => {
      // `lengthComputable` is false for a chunked body; reporting a fraction of an
      // unknown total would be the invented percentage in a different place.
      if (event.lengthComputable) onProgress(event.loaded, event.total);
    };

    // ---- PHASE A -> PHASE B boundary: the last byte is sent. -----------------
    // Everything after this line is server-side ingest with NO readable progress,
    // because `post_ingest` is synchronous by design (D-53) and there is no job
    // store to poll. Phase B is therefore indeterminate and MUST NOT show a
    // percentage; the only honest liveness signal is elapsed time.
    xhr.upload.onload = () => onSent();

    // ---- Completion boundary: the server's answer, verbatim. -----------------
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as IngestReport);
        return;
      }
      // D-15 / D-17: surface the server's own words. Never paraphrase, never
      // substitute, never supply a message of this module's own for a request the
      // server DID answer — it is the only party that knows what it refused.
      reject(new UploadError(xhr.status, refusalFromBody(xhr.response)));
    };

    // Three distinct transport failures, three distinct honest sentences. None of
    // these is a server refusal: no answer arrived, so there is no server string to
    // carry and stating the transport fact is the most that is known.
    xhr.onerror = () =>
      reject(new Error("the connection to the PROWL server was lost"));
    xhr.ontimeout = () => reject(new Error("the upload timed out"));
    xhr.onabort = () =>
      reject(new DOMException("the upload was cancelled", "AbortError"));

    signal?.addEventListener("abort", () => xhr.abort(), { once: true });

    xhr.send(body);
  });
}
