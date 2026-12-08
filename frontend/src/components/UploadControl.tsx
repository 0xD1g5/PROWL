/**
 * `UploadControl` — UI-SPEC § 6, D-14 and D-15.
 *
 * **The two phases look different because only one of them is measurable.** That is
 * the entire shape of this component and it is not a styling choice:
 *
 *  - **Phase A** is driven by `XMLHttpRequest.upload.onprogress`, which reports real
 *    bytes on the wire. A determinate bar and a percentage are both earned.
 *  - **Phase B** begins at the last byte. `post_ingest` is synchronous by design
 *    (D-53) — a plain `def` on a threadpool with no job store — so there is nothing
 *    on the server publishing ingest progress and nothing here to poll. The indicator
 *    is indeterminate and the only honest liveness signal is elapsed time.
 *
 * **The client precheck is advisory and nothing more (D-15, T-05-47).** It warns; it
 * never disables the submit. The server is the authority — `validate_session_name`,
 * `validate_folder`, `confine_to_capture_root`, the 413 byte ceiling and the
 * free-space check all live there, and their refusals are surfaced verbatim through
 * `ErrorPanel` so the operator reads the real reason rather than this component's
 * guess at one. A precheck that blocked would be the client granting itself an
 * authority it does not have, and would refuse uploads the server would have accepted.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import type { RefObject } from "react";
import { useUploadSession } from "../api/queries.ts";
import { UploadError } from "../api/upload.ts";
import { escapeCapture } from "../format/captureText.ts";
import { Button } from "./Button.tsx";
import { CaptureText } from "./CaptureText.tsx";
import { ErrorPanel } from "./ErrorPanel.tsx";
import "./UploadControl.css";

/**
 * Bytes at SI scale, matching the `412 MB` the wireframe writes.
 *
 * Decimal rather than binary deliberately: `MB` means 10^6 and a file picker's own
 * reported size is decimal on every platform this runs on, so a binary figure here
 * would disagree with the number the operator just saw in their file manager.
 */
function formatBytes(bytes: number): string {
  if (bytes >= 1_000_000_000) return `${(bytes / 1_000_000_000).toFixed(1)} GB`;
  if (bytes >= 1_000_000) return `${Math.round(bytes / 1_000_000)} MB`;
  if (bytes >= 1_000) return `${Math.round(bytes / 1_000)} KB`;
  return `${bytes} bytes`;
}

/** `Elapsed 1m 14s`. Minutes and seconds, because the wait is minutes-scale (D-14). */
function formatElapsed(seconds: number): string {
  return `Elapsed ${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

/**
 * `true` when the browser implements the folder picker.
 *
 * Read at render rather than at module load so a test can stage either arm. Measured:
 * jsdom does not define this property at all, so the unsupported arm is jsdom's real
 * default and the SUPPORTED arm is the one a test has to stage.
 */
function folderPickerSupported(): boolean {
  return (
    typeof HTMLInputElement !== "undefined" &&
    "webkitdirectory" in HTMLInputElement.prototype
  );
}

/**
 * A stamped collector `.meta` basename, and the session name inside it.
 *
 * **This is `cli.py`'s `META_STAMP` from the other side of the wire (D-32), and the
 * duplication is deliberate and pinned.** `tests/test_api_ingest.py` extracts THIS
 * literal out of THIS file, applies it to the real fixture basenames, and asserts it
 * derives the same name `cli.derive_name` does — so the two spellings cannot drift
 * apart silently. It is not re-derived here from a guess at the collector's format.
 */
const META_STAMP = /^(?<name>.+)-\d{8}-\d{6}\.meta$/;

/**
 * WR-02: the lead of the line shown under the name box when the name holds a control,
 * bidi/format or backslash character. A text box cannot isolate or reveal those, so a
 * U+202E could make the box read as a different name from the one submitted; this line
 * shows the name as stored, through CaptureText.
 */
export const NAME_ESCAPED_LEAD =
  "This name holds characters the box cannot show as stored. As stored:";

/**
 * The session name the SERVER will discover files by — never the folder the operator
 * happened to pick, and never the first file's stem (CR-02).
 *
 * **Why the old rule could not work.** `backend/staging.py::_require_allowed` refuses
 * every part whose basename does not start with `` `${name}-` ``. The previous rule
 * returned the first file's stem when there was no folder information — which is the
 * WHOLE `<input type="file" multiple>` path, D-15's primary affordance. For the
 * canonical selection `files[0]` is `ref-drive-01.cap`, so the derived name was
 * `ref-drive-01` and the server then refused every part, INCLUDING the very file
 * the name came from (it lacks the trailing `-`). Measured: `POST /ingest` → 400.
 * Browser upload did not work at all. The folder rule was only accidentally correct —
 * it succeeds exactly when the directory happens to be named like the capture prefix.
 *
 * **The rule used instead is the CLI's proven one (D-32, `cli.py::derive_name`):**
 * find the `.meta` in the selection and strip its `-YYYYmmdd-HHMMSS` stamp, so
 * `ref-drive-20210417-093000.meta` → `ref-drive`. That is exactly what the
 * server's prefix rule expects, and it is what makes the browser and CLI routes name
 * the same capture the same thing — Phase 3 measured the two routes producing
 * row-identical results across all 11 tables, and a browser path that named sessions
 * differently would break that property.
 *
 * Returns `""` — never a guess — in the two cases `derive_name` raises on:
 *
 *  - no stamped `.meta` in the selection (the legacy single-file session; the CLI
 *    demands `--name` here);
 *  - more than one session's `.meta` (the operator must pick which).
 *
 * The CLI answers both by demanding `--name`. The browser has no `--name`, so it has
 * a name FIELD, and `""` leaves it empty and required. A fabricated name would be this
 * component inventing an identifier for the operator's capture, which is D-09's error
 * with a filename in it.
 */
export function deriveName(files: File[]): string {
  // `File.name` is the basename on every browser, including under `webkitdirectory`
  // (the path lives in `webkitRelativePath`), which is also the shape the server sees
  // after `os.path.basename`.
  const names = new Set<string>();
  for (const file of files) {
    const match = META_STAMP.exec(file.name);
    if (match?.groups?.name) names.add(match.groups.name);
  }
  return names.size === 1 ? [...names][0] : "";
}

export interface UploadControlProps {
  /**
   * Somewhere for this control to publish its "open the file picker" function.
   *
   * `EmptyState` (D-08) restates the `Upload session` affordance inside its panel and
   * must reach THIS control rather than own a second picker of its own — two pickers
   * on one page would be two upload paths, and only one of them would have the
   * precheck, the progress and the verbatim refusals. The alternative considered was
   * for the caller to find the button in the DOM and click it, which couples the
   * route to this component's markup instead of to a typed function.
   */
  openPickerRef?: RefObject<(() => void) | null>;
}

export function UploadControl({ openPickerRef }: UploadControlProps = {}) {
  const upload = useUploadSession();
  const [files, setFiles] = useState<File[]>([]);
  // The name that will actually be POSTed. Seeded from `deriveName` on every new
  // selection and EDITABLE thereafter: a derived name is a guess about the operator's
  // capture, and D-15 keeps the server as the authority, so the operator must be able
  // to correct it. Before CR-02 there was no name field anywhere in the UI, so a wrong
  // derivation was uncorrectable and the primary picker could not succeed at all.
  const [name, setName] = useState("");
  const [elapsed, setElapsed] = useState(0);

  const fileInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);

  const supportsFolders = folderPickerSupported();

  // `webkitdirectory` is not a React-recognised prop, so it is set through the DOM.
  // That also keeps the attribute off the element entirely where it is unsupported,
  // rather than shipping an attribute the browser ignores.
  useEffect(() => {
    if (supportsFolders) folderInput.current?.setAttribute("webkitdirectory", "");
  }, [supportsFolders]);

  // Published on mount and withdrawn on unmount, so a caller holding the ref after
  // this control has gone calls nothing rather than a picker that no longer exists.
  useEffect(() => {
    if (!openPickerRef) return;
    openPickerRef.current = () => fileInput.current?.click();
    return () => {
      openPickerRef.current = null;
    };
  }, [openPickerRef]);

  // Phase B's clock. Started at the transition, torn down when the phase leaves, so
  // no interval outlives the wait it is timing.
  useEffect(() => {
    if (upload.phase !== "ingesting") {
      setElapsed(0);
      return;
    }
    const started = Date.now();
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [upload.phase]);

  /*
   * WR-02: THE CONTROL RESETS ON SUCCESS, which UI-SPEC section 6 requires ("On success:
   * TanStack Query invalidates /sessions and /summary, the control resets, and the new
   * card appears in place") and which it did not do. `onSettled` cleared `phase` and the
   * controller, but `files` was only ever set from `accept`, so after a successful
   * upload the operator saw the same `7 files selected · 412 MB` line, no confirmation
   * at all, and a live `Upload session` button. Pressing it re-posted the identical
   * selection and earned `UNIQUE constraint failed: session.session_key` -- observed
   * live in 05-VERIFICATION section 4 -- for a session that had in fact landed. That
   * refusal, surfaced verbatim as D-15 requires, reads as a failure of the upload the
   * operator had just completed.
   *
   * Keyed on `upload.data` rather than on `isSuccess` alone so a SECOND successful
   * upload clears the selection too; `isSuccess` is already true at that point and
   * would not re-fire.
   */
  useEffect(() => {
    if (!upload.isSuccess) return;
    setFiles([]);
    setName("");
  }, [upload.isSuccess, upload.data]);

  const totalBytes = useMemo(
    () => files.reduce((sum, file) => sum + file.size, 0),
    [files],
  );

  const hasTrack = files.some((file) => file.name.endsWith(".gpsjson"));
  const hasMeta = files.some((file) => file.name.endsWith(".meta"));
  const precheckWarns = files.length > 0 && (!hasTrack || !hasMeta);

  const busy = upload.phase !== "idle";

  function accept(list: FileList | null) {
    if (!list) return;
    upload.reset();
    const chosen = Array.from(list);
    setFiles(chosen);
    // Re-seeded on every selection rather than only when empty: after picking a
    // different session the stale name would otherwise still be in the box, and the
    // server would refuse every part of the NEW selection against the OLD prefix --
    // the same class of failure CR-02 fixed, arrived at by a different route.
    setName(deriveName(chosen));
  }

  // Empty is not submittable. The CLI's equivalent of this state is `derive_name`
  // raising and demanding `--name`; here it is a required, empty field.
  const nameMissing = name.trim() === "";
  const nameEscapable = escapeCapture(name) !== name;

  function submit() {
    if (files.length === 0) {
      fileInput.current?.click();
      return;
    }
    if (nameMissing) {
      nameInput.current?.focus();
      return;
    }
    upload.mutate({ name: name.trim(), files });
  }

  const pct =
    upload.sent.total > 0
      ? Math.round((upload.sent.loaded / upload.sent.total) * 100)
      : 0;

  const refusal =
    upload.error instanceof UploadError ? upload.error.refusal : null;
  const transportFailure =
    upload.error && !(upload.error instanceof UploadError)
      ? upload.error.message
      : upload.error instanceof UploadError && refusal === null
        ? upload.error.message
        : null;

  return (
    <div className="upload" data-testid="upload-control">
      <input
        ref={fileInput}
        data-testid="upload-file-input"
        className="upload__input"
        type="file"
        multiple
        onChange={(event) => accept(event.target.files)}
      />
      {/* Rendered only where the feature exists. A folder button that opens a
          single-file picker is worse than no folder button: it silently produces an
          incomplete session, which is the exact failure the precheck below warns
          about. Real folder selection is H-3 in 05-UAT.md and is not automatable. */}
      {supportsFolders ? (
        <input
          ref={folderInput}
          data-testid="upload-folder-input"
          className="upload__input"
          type="file"
          multiple
          onChange={(event) => accept(event.target.files)}
        />
      ) : null}

      <div className="upload__actions">
        <Button
          variant="primary"
          data-testid="upload-submit"
          onClick={submit}
          // Disabled only while busy, or when there IS a selection and no name to
          // send with it. With no selection at all the button still opens the picker,
          // which is what it is for at that point.
          disabled={busy || (files.length > 0 && nameMissing)}
        >
          Upload session
        </Button>
        {supportsFolders ? (
          <button
            type="button"
            className="upload__link"
            data-testid="upload-folder-button"
            onClick={() => folderInput.current?.click()}
            disabled={busy}
          >
            Pick a folder instead
          </button>
        ) : null}
        {files.length > 0 && !busy ? (
          <button
            type="button"
            className="upload__link"
            data-testid="upload-repick"
            onClick={() => fileInput.current?.click()}
          >
            Pick different files
          </button>
        ) : null}
      </div>

      {files.length > 0 ? (
        <p className="upload__summary" data-testid="upload-summary">
          {`${files.length} ${files.length === 1 ? "file" : "files"} selected · ${formatBytes(totalBytes)}`}
        </p>
      ) : null}

      {/*
       * THE NAME FIELD (CR-02). Shown once there is a selection to name.
       *
       * `backend/staging.py::_require_allowed` discovers this session's files by the
       * prefix `${name}-`, so this string decides whether the upload can succeed at
       * all. It is PREFILLED from the `.meta` stamp and left EDITABLE: prefilled
       * because the operator should not be asked for something the selection already
       * states, editable because it is a derivation and D-15 keeps the server as the
       * authority over what a valid session name is. When nothing was derivable the
       * box is empty and required -- which is this UI's answer to `derive_name`
       * raising and demanding `--name`.
       */}
      {files.length > 0 ? (
        <div className="upload__name">
          <label className="upload__name-label" htmlFor="upload-session-name">
            Session name
          </label>
          <input
            ref={nameInput}
            id="upload-session-name"
            data-testid="upload-name-input"
            className="upload__name-input"
            type="text"
            /* Exempt from D-369 escaping: this is the editable form value, submitted to a server
               that validates it (validate_session_name refuses path/glob/NUL), and the files
               really are named with it, so escaping would change the submitted name. It can be
               seeded from a capture-derived .meta stem, so when it holds a control or bidi
               character the escaped form is shown beside it (WR-02, below). */
            value={name}
            required
            disabled={busy}
            aria-describedby={nameEscapable ? "upload-name-escaped upload-name-help" : "upload-name-help"}
            onChange={(event) => setName(event.target.value)}
          />
          {nameEscapable ? (
            <p
              className="upload__name-help"
              id="upload-name-escaped"
              data-testid="upload-name-escaped"
            >
              {NAME_ESCAPED_LEAD} <CaptureText text={name} />
            </p>
          ) : null}
          <p className="upload__name-help" id="upload-name-help">
            {nameMissing
              ? "No .meta with a -YYYYmmdd-HHMMSS stamp was found in this selection, or it holds more than one session. Type the name the collector wrote these files under: every file this session accepts begins with that name followed by a hyphen."
              : `Every selected file must begin with ${escapeCapture(name)}- for the server to accept it.`}
          </p>
        </div>
      ) : null}

      {precheckWarns ? (
        <div className="upload__precheck" data-testid="upload-precheck">
          <p className="upload__precheck-heading">
            This may not be a complete session
          </p>
          {/* The `.gpsjson` sentence is UI-SPEC § 6's contract copy. The `.meta`
              sentence is its parallel: printing the track sentence when a track WAS
              selected would be the control telling the operator something untrue
              about their own selection. */}
          {!hasTrack ? (
            <p className="upload__precheck-body">
              No .gpsjson was selected. Without a GPS track, nothing in this
              session can be positioned. Upload anyway, or pick the whole session
              folder.
            </p>
          ) : null}
          {!hasMeta ? (
            <p className="upload__precheck-body">
              No .meta was selected. Without it the collector and the session&apos;s
              wall-clock times are unknown. Upload anyway, or pick the whole session
              folder.
            </p>
          ) : null}
        </div>
      ) : null}

      {/*
       * WR-04: THE UPLOAD PROGRESS LIVE REGION. UI-SPEC's Accessibility Floor
       * requires one, and neither `role="status"` nor `aria-live` appeared anywhere
       * in this component -- so a screen-reader user got no announcement that the
       * multi-minute Phase B had begun, and Phase B is the phase whose entire
       * justification is that the only honest signal available is a liveness one.
       *
       * IT IS A SEPARATE REGION, not an attribute on the visible status line, and
       * that is what satisfies the SECOND half of the requirement: "the Phase-A->B
       * transition is announced once, not on every progress tick." The visible line
       * restates the byte count on every `onprogress` event, so making IT the live
       * region would read a running number aloud several times a second. This node's
       * text changes exactly twice per upload -- at idle->uploading and at
       * uploading->ingesting -- so each phase is announced once and only once.
       *
       * Rendered unconditionally: a live region has to be in the DOM BEFORE its
       * content changes, or assistive technology has nothing to observe.
       */}
      <p
        className="upload__announce visually-hidden"
        data-testid="upload-announce"
        role="status"
        aria-live="polite"
      >
        {upload.phase === "uploading"
          ? "Uploading"
          : upload.phase === "ingesting"
            ? "Ingesting — this can take several minutes"
            : ""}
      </p>

      {upload.phase === "uploading" ? (
        <div className="upload__progress">
          <div className="upload__bar">
            <div
              className="upload__bar-fill"
              data-testid="upload-bar-fill"
              style={{ width: `${pct}%` }}
            />
          </div>
          {/* `aria-live="off"`: this text changes on EVERY `upload.onprogress`
              event, so a live region here would read the byte count aloud several
              times a second. UI-SPEC's Accessibility Floor requires the A->B
              transition to be "announced once, not on every progress tick" -- the
              announcement lives in the one dedicated region below. */}
          <p
            className="upload__status"
            data-testid="upload-status"
            aria-live="off"
          >
            {`Uploading — ${formatBytes(upload.sent.loaded)} of ${formatBytes(upload.sent.total)} (${pct}%)`}
          </p>
          {/* Cancel is offered HERE and only here. Aborting the XHR stops the browser
              sending, which genuinely prevents the ingest while bytes are still in
              flight. Past the last byte the server finishes regardless (D-53), so the
              same control in Phase B would claim an effect it does not have. */}
          <button
            type="button"
            className="upload__link"
            data-testid="upload-cancel"
            onClick={() => upload.cancel()}
          >
            Cancel upload
          </button>
        </div>
      ) : null}

      {upload.phase === "ingesting" ? (
        <div className="upload__progress">
          <div className="upload__bar">
            <div className="upload__bar-band" />
          </div>
          {/* NO PERCENTAGE ON THIS BRANCH, EVER. There is no ingest progress to read:
              post_ingest is synchronous with no job store (D-53). A figure here would
              be invented, which is D-09's error wearing different clothes. V-17
              asserts its absence and a mutation adding one is demonstrated red. */}
          <p
            className="upload__status"
            data-testid="upload-status"
            aria-live="off"
          >
            Ingesting — this can take several minutes
          </p>
          {/* Ticks once a second. Announcing it would bury every other message on
              the page under a running clock. */}
          <p
            className="upload__elapsed"
            data-testid="upload-elapsed"
            aria-live="off"
          >
            {formatElapsed(elapsed)}
          </p>
        </div>
      ) : null}

      {/*
       * The confirmation (WR-02). `role="status"` so it is announced once, and it names
       * the `session_key` the SERVER returned rather than the name that was submitted --
       * what landed is the server's answer, not the client's request.
       */}
      {upload.isSuccess && upload.data ? (
        (upload.data.warnings ?? []).length === 0 ? (
          <p
            className="upload__success"
            data-testid="upload-success"
            role="status"
            aria-live="polite"
          >
            {`Ingested — ${escapeCapture(upload.data.session_key)} is in the session list below.`}
          </p>
        ) : (
          /*
           * INT-1. These are the same sentences the CLI prints. A non-empty list is tier 1:
           * the rows landed but positioning may be degraded (a tz-offset fallback means the
           * sightings will not join the track), so this must never read as plain success.
           * The whole region is the live region so the warnings are announced with the
           * confirmation. Warnings can embed ESSID/filename text: rendered as TEXT only.
           */
          <div
            className="upload__warned"
            data-testid="upload-success"
            role="status"
            aria-live="polite"
          >
            <p className="upload__warned-heading">
              <span aria-hidden="true" className="upload__warned-glyph">
                !
              </span>
              {`Ingested with ${upload.data.warnings.length} warning${
                upload.data.warnings.length === 1 ? "" : "s"
              } — ${escapeCapture(upload.data.session_key)} is in the session list below.`}
            </p>
            <ul className="upload__warned-list" data-testid="upload-warnings">
              {upload.data.warnings.map((w, i) => (
                <li key={`${i}:${w}`}>{w}</li>
              ))}
            </ul>
          </div>
        )
      ) : null}

      {refusal ? (
        // No `onRetry`. A 413 or a GuardError cannot succeed on a retry of the
        // identical request, and the button would be a lie about what can be done.
        <div className="upload__error">
          <ErrorPanel status={upload.error instanceof UploadError ? upload.error.status : 0} refusal={refusal} />
        </div>
      ) : null}

      {transportFailure ? (
        // Not a refusal: no answer arrived, so there is no server sentence to carry.
        // The transport fact is stated and nothing is added to it.
        <p className="upload__transport-error" data-testid="upload-transport-error">
          {transportFailure}
        </p>
      ) : null}
    </div>
  );
}
