/**
 * `ReportDeltas` -- the comparison table (D-279, D-280, R-10.2-16, R-10.2-18).
 *
 * Every figure is the SERVER's: `deltaRows` only formats. This component never
 * subtracts (T-10.2-74). The change cell is signed text with a spoken expansion, never
 * coloured: a rise or a fall is not good or bad news.
 */

import type { ReportSectionOut } from "../api/types.ts";
import {
  COLUMN_CHANGE,
  COLUMN_FIGURE,
  COLUMN_SCOPE_A,
  COLUMN_SCOPE_B,
  MULTI_SESSION_DELTA_NOTE,
  deltaRows,
} from "../format/report.ts";
import "./ReportDeltas.css";

export function ReportDeltas({
  section,
}: {
  section: Pick<ReportSectionOut, "deltas" | "delta_note">;
}) {
  if (section.deltas === null) {
    if (section.delta_note === "multi_session") {
      return <p className="report-deltas__note">{MULTI_SESSION_DELTA_NOTE}</p>;
    }
    return null;
  }
  const rows = deltaRows(section);
  return (
    <div
      className="report-deltas"
      role="region"
      aria-label="Changes between the two scopes"
      tabIndex={0}
    >
      <table className="report-deltas__table">
        <thead>
          <tr>
            <th scope="col">{COLUMN_FIGURE}</th>
            <th scope="col" className="report-deltas__num">
              {COLUMN_SCOPE_A}
            </th>
            <th scope="col" className="report-deltas__num">
              {COLUMN_SCOPE_B}
            </th>
            <th scope="col" className="report-deltas__num">
              {COLUMN_CHANGE}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} data-row={r.key}>
              <th scope="row" className="report-deltas__label">
                {r.label}
              </th>
              <td className="report-deltas__num report-deltas__fig">{r.a}</td>
              <td className="report-deltas__num report-deltas__fig">{r.b}</td>
              <td
                className="report-deltas__num report-deltas__fig report-deltas__change"
                title={r.changeTitle ?? undefined}
              >
                <span aria-hidden={r.reason === null ? "true" : undefined}>{r.change}</span>
                {r.reason === null ? (
                  <span className="visually-hidden">{r.spoken}</span>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
