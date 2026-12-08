/**
 * `CaptureText` -- the one renderer for capture-derived text (ESS-03; D-368, D-369,
 * D-370, D-371).
 *
 * React already escapes markup, but bidi and control characters stay LIVE in the DOM, so
 * a name carrying a right-to-left override can reorder the cell around it. The text is
 * therefore wrapped in a `bdi` (bidi isolation) and every control, format and backslash
 * character is shown as a visible token (`escapeCaptureParts`) in the muted ink, using
 * the same vocabulary as the CSV. An ordinary name renders exactly as before: one text
 * node, no token spans.
 *
 * Attributes (`title`, `aria-label`) and option labels cannot hold elements, so callers
 * pass `escapeCapture(text)` there (D-369).
 *
 * T-06-28 -- children are React text nodes only; the raw-HTML injection prop is never
 * used (grep-enforced under `frontend/src`, so this comment does not spell it out).
 *
 * READING A SPOOFED NAME. After a U+202E token the tail may look reversed. That is the
 * spoof being revealed in stored order, not a rendering bug.
 */

import { escapeCaptureParts } from "../format/captureText.ts";
import "./CaptureText.css";

export interface CaptureTextProps {
  text: string;
}

export function CaptureText({ text }: CaptureTextProps) {
  return (
    <bdi className="capture-text">
      {escapeCaptureParts(text).map((part, i) =>
        part.esc ? (
          <span key={i} className="capture-text__esc">
            {part.text}
          </span>
        ) : (
          part.text
        ),
      )}
    </bdi>
  );
}
