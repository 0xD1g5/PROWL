/**
 * `ErrorPanel` — UI-SPEC § 7, D-17. The ONE component that renders an API refusal.
 *
 * **There is no generic fallback here, and that is the whole design.** The server is
 * the only party that knows what it refused: it names the guard, the operand, the
 * measured size and the ceiling. Replacing that with a house apology would swap a
 * specific, actionable sentence for a shrug, and this project's core value is not
 * lying about what it knows. The two stock apology phrases are enforced absent from
 * `frontend/src` by grep, and are therefore not written in this docstring either — a
 * criterion its own explanation can fail is not a criterion.
 *
 * **T-05-45 — "verbatim" means AS TEXT, never as HTML.** The `error` string is
 * server-controlled data arriving over the wire. It is rendered as a React text
 * child, which React escapes, so markup inside a refusal appears as the characters it
 * is made of and creates no element. The React escape hatch that would inject a
 * string as markup is FORBIDDEN in this component and in this frontend, and a
 * repo-wide grep enforces its absence. `ErrorPanel.test.tsx` feeds a script-bearing
 * refusal and asserts both halves: the literal text is present, and no element was
 * created.
 *
 * "Verbatim" also rules out the quieter mutations. The string is not sentence-cased,
 * not truncated to a width, not stripped of its trailing clause, and not wrapped in
 * prose of this component's own. It is printed.
 */

import type { SurfacedRefusal } from "../api/upload.ts";
import { Button } from "./Button.tsx";
import "./ErrorPanel.css";

export interface ErrorPanelProps {
  /** The HTTP status, which the body does not always carry. */
  status: number;

  /**
   * What the server said. `tier` is optional because `backend/limits.py`'s 413 is
   * written by an ASGI middleware that never reaches `_error_body` and assigns none;
   * the heading simply omits it rather than printing a number nobody assigned.
   */
  refusal: SurfacedRefusal;

  /**
   * Supplied ONLY where retrying can succeed — a GET that failed transiently.
   *
   * A `413` or a `GuardError` from an upload gets no retry. The identical request
   * cannot succeed the second time: the body is still over the ceiling, the fields
   * are still the ones the guard refused. Offering the button anyway would be a lie
   * about what the operator can do, and would spend their next minute proving it.
   */
  onRetry?: () => void;

  /**
   * The panel's DOM id, for a control whose `aria-describedby` names this refusal (the
   * query view's refused row). Owned by React, so it exists in the same commit as the
   * reference to it (review WR-08).
   */
  id?: string;
}

export function ErrorPanel({ status, refusal, onRetry, id }: ErrorPanelProps) {
  return (
    <div id={id} className="error-panel" role="alert" data-testid="error-panel">
      <p className="error-panel__heading" data-testid="error-panel-heading">
        <span className="error-panel__glyph" aria-hidden="true">
          ✕
        </span>
        {`Refused · ${status}`}
        {refusal.tier === undefined ? null : ` · tier: ${refusal.tier}`}
      </p>

      {/* The server's own sentence. A text child, and nothing else. */}
      <p className="error-panel__message" data-testid="error-panel-message">
        {refusal.error}
      </p>

      {refusal.operand === undefined ? null : (
        <p className="error-panel__operand" data-testid="error-panel-operand">
          {`operand: ${refusal.operand}`}
        </p>
      )}

      {onRetry === undefined ? null : (
        <div className="error-panel__actions">
          <Button variant="secondary" onClick={onRetry}>
            Try again
          </Button>
        </div>
      )}
    </div>
  );
}
