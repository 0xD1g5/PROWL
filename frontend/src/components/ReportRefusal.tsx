/**
 * `ReportRefusal` -- a refused report section, rendered in place (D-276, R-10.2-4).
 *
 * A plain block, deliberately NOT role="alert" and not a live region: a report with
 * several refused sections must not announce each one. The run's settle status
 * announces once (T-10.2-76). The server's reason is React text, verbatim (T-10.2-77).
 */

import { Link } from "react-router-dom";

import type { ReportSectionRefusal } from "../api/types.ts";
import { AMBIGUOUS_SENTENCE, EDIT_REPORT, SECTION_NOT_COMPUTED } from "../format/report.ts";
import "./ReportRefusal.css";

export interface ReportRefusalProps {
  refusal: ReportSectionRefusal;
  /** The report editor's URL; no link renders without it (the exported file has none). */
  editHref?: string;
}

export function ReportRefusal({ refusal, editHref }: ReportRefusalProps) {
  return (
    <div className="report-refusal" data-testid="section-refused">
      <p className="report-refusal__title">
        <span aria-hidden="true">✕</span> {SECTION_NOT_COMPUTED.replace(/^✕\s*/, "")}
      </p>
      <p className="report-refusal__reason">{refusal.error}</p>
      {refusal.kind === "ambiguous" ? (
        <p className="report-refusal__reason">{AMBIGUOUS_SENTENCE}</p>
      ) : null}
      {editHref === undefined ? null : (
        <Link className="report-refusal__edit" to={editHref}>
          {EDIT_REPORT}
        </Link>
      )}
    </div>
  );
}
