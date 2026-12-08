/**
 * `ReportSummaryTable` -- one session's § 6 summary rows (D-281, A-10.2-9, D-12).
 *
 * Rows come from `summaryRows`; an unknown figure is the dash plus a VISIBLE reason
 * (not only a title), a trackless session says `⊘ no GPS track`, never a zero
 * (T-10.2-75). The session name is not rendered here: the as-of heading belongs to
 * the section.
 */

import type { SessionCard } from "../api/types.ts";
import { summaryRows } from "../format/report.ts";
import { IntegrityBadge } from "./IntegrityBadge.tsx";
import "./ReportSummaryTable.css";

export function ReportSummaryTable({ card }: { card: SessionCard }) {
  return (
    <div className="report-summary">
      <table className="report-summary__table">
        <tbody>
          {summaryRows(card).map((row) => (
            <tr key={row.key} data-row={row.key}>
              <th scope="row" className="report-summary__label">
                {row.label}
              </th>
              <td
                className={
                  row.mono ? "report-summary__value report-summary__value--mono" : "report-summary__value"
                }
                title={row.title ?? undefined}
              >
                {row.key === "integrity" ? (
                  <IntegrityBadge integrity={card.integrity} />
                ) : (
                  row.value
                )}
                {row.reason === null ? null : (
                  <span className="report-summary__reason">{row.reason}</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
