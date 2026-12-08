/**
 * One view-label table for the visually-hidden h1 and `document.title` on every non-compare
 * route (D-781 W5/W6, D-792). Fixed UI nouns only: no session name or capture text ever
 * enters a title (T-30-01-01). The compare routes build their own titles in `compare.ts`.
 */
const DOT = String.fromCodePoint(0x00b7);

export const VIEW_LABEL = {
  sessions: "Sessions",
  networks: "Networks",
  map: "Route map",
  pqc: "PQC posture",
  query: "Query builder",
  reports: "Saved reports",
  reportRun: "Report",
  reportEditor: "Report editor",
  placeholder: "Pseudo-AP detail",
} as const;

export function pageTitle(view: keyof typeof VIEW_LABEL): string {
  return `${VIEW_LABEL[view]} ${DOT} PROWL`;
}
