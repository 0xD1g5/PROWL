/**
 * Every word the Phase 17 session rename and delete surfaces show, as a named constant or
 * builder.
 *
 * Source: 17-UI-SPEC.md § Copywriting Contract. A component imports a string from here and
 * never writes one. `session.test.ts` runs a banned-phrase census over every export.
 *
 * Session names and labels are untrusted capture text. They appear only inside the fixed
 * straight double quotes these builders supply, and a component renders them through
 * `CaptureText` (or `escapeCapture` for status text). Plurals are explicit; there is no
 * "(s)" anywhere. Figures go through `count()`.
 *
 * Where a label is rendered as a `CaptureText` element, the sentence is also offered as
 * fragments (prefix / suffix constants or a parts builder) so the component can put the
 * element between them without re-typing words. The test asserts that fragments around a
 * label equal the plain builder's output.
 */

import { count } from "./count.ts";

// --- Rename ---

export const RENAME = "Rename";
export const DELETE = "Delete";
export const RENAME_LABEL = "Session label";
export const RENAME_SAVE = "Save label";
export const RENAME_KEEP = "Keep current label";
export const RENAME_HINT = "Leave empty to go back to the original name.";
export const renamed = (label: string): string => `Renamed to "${label}".`;
export const LABEL_CLEARED = "Label cleared. Showing the original name.";
export const renameName = (name: string): string => `Rename session "${name}"`;
export const deleteName = (name: string): string => `Delete session "${name}"`;

// --- Selection ---

export const SELECT = "Select";
export const selectedCount = (n: number): string => `${count(n)} selected`;
export const SELECT_DELETE = "Delete…";
export const SELECT_CANCEL = "Cancel";
export const selectName = (name: string): string => `Select "${name}"`;

// --- Delete dialog ---

export const DIALOG_TITLE_PREFIX = 'Delete "';
export const DIALOG_TITLE_SUFFIX = '"?';
export const dialogTitleSingle = (label: string): string =>
  `${DIALOG_TITLE_PREFIX}${label}${DIALOG_TITLE_SUFFIX}`;
export const dialogTitleMulti = (n: number): string => `Delete ${count(n)} sessions?`;

export const NETWORKS = "Networks";
export const CLIENTS = "Clients";

export const impactRemoved = (n: number, sessions: number): string =>
  `${count(n)} seen only in ${sessions === 1 ? "this session" : "these sessions"}: removed`;
export const impactKept = (n: number): string => `${count(n)} also seen in other sessions: kept`;
export const IMPACT_LOADING = "Counting what this delete removes…";

const plural = (n: number, one: string, many: string): string =>
  `${count(n)} ${n === 1 ? one : many}`;

export const referencedBy = (reports: number, savedQueries: number, sessions: number): string => {
  if (reports === 0 && savedQueries === 0) {
    return `No reports or saved queries use ${sessions === 1 ? "this session" : "these sessions"}.`;
  }
  const clauses: string[] = [];
  if (reports > 0) clauses.push(plural(reports, "report", "reports"));
  if (savedQueries > 0) clauses.push(plural(savedQueries, "saved query", "saved queries"));
  return `Referenced by ${clauses.join(" and ")}. They will refuse to run until you edit their scope.`;
};
export const reportRef = (name: string): string => `Report "${name}"`;
export const savedQueryRef = (name: string): string => `Saved query "${name}"`;

export const footnote = (n: number | null): string =>
  "Capture files on disk are not touched. A snapshot of the database from just before this delete is kept" +
  (n === null ? "" : ` (the newest ${count(n)} are kept)`) +
  ". It still holds the deleted data until it is pruned.";

export const DELETING = "Deleting…";
export const deleteConfirmLabel = (n: number): string => `Delete ${count(n)} ${n === 1 ? "session" : "sessions"}`;
export const deletedOne = (label: string): string => `Deleted "${label}". A snapshot was kept.`;
export const deletedMany = (n: number): string => `Deleted ${count(n)} sessions. A snapshot was kept.`;

// --- Deleted page, interstitial, unknown link ---

export const SESSION_DELETED = "Session deleted";
export const DELETED_ON_PREFIX = '"';
export const DELETED_ON_MIDDLE = '" was deleted on ';
export const DELETED_ON_SUFFIX = ".";
export const deletedOn = (label: string, date: string): string =>
  `${DELETED_ON_PREFIX}${label}${DELETED_ON_MIDDLE}${date}${DELETED_ON_SUFFIX}`;

export const RESTORE_HINT = "A snapshot was taken before the delete. To restore it, stop PROWL and run";

/** Quote a path for a POSIX shell: wrap in single quotes, escaping each embedded single quote. */
const shellQuote = (path: string): string => `'${path.replace(/'/g, `'\\''`)}'`;
export const restoreCommand = (path: string): string => `prowl restore --latest --db ${shellQuote(path)}`;

export const BACK_TO_SESSIONS = "Back to sessions";
export const INTERSTITIAL_HEADING = "This link predates a delete";
export const NOW_IS_SUFFIX = '".';
export const NOW_IS_PREFIX = (id: number): string => `Session ${id} is now "`;
export const nowIs = (id: number, label: string): string => `${NOW_IS_PREFIX(id)}${label}${NOW_IS_SUFFIX}`;
export const OPEN_IT = "Open it";
export const openSession = (id: number, label: string): string => `Open session ${id}, "${label}"`;
export const SESSION_LIST = "Session list";

export const LINK_UNKNOWN_HEADING = "Session not found";
export const LINK_UNKNOWN_BODY =
  "This link names a session that is not in this database. It may come from another database, or from before a restore.";
export const reingested = (date: string): string => `Re-ingested ${date}; old link updated.`;

// --- Reports and saved-query scope ---

export const reportDeletedParts = (
  reportName: string,
  date: string,
): { before: string; after: string } => ({
  before: `Report "${reportName}" can't run. Its session "`,
  after: `" was deleted on ${date}.`,
});
export const reportDeleted = (reportName: string, label: string, date: string): string => {
  const p = reportDeletedParts(reportName, date);
  return `${p.before}${label}${p.after}`;
};

export const EDIT_SCOPE = "Edit scope";
export const conditionDeletedParts = (date: string): { before: string; after: string } => ({
  before: '"',
  after: `" was deleted on ${date}. Choose a session, or remove this condition.`,
});
export const conditionDeletedHint = (label: string, date: string): string => {
  const p = conditionDeletedParts(date);
  return `${p.before}${label}${p.after}`;
};
export const SESSION_DELETED_CONDITION = "Session deleted";

/** The tooltip on a label: callers escape the key before display. */
export const keyTitle = (key: string): string => `session_key: ${key}`;
