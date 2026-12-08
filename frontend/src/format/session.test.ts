import { describe, expect, it } from "vitest";
import * as sessionModule from "./session.ts";
import {
  DELETED_ON_MIDDLE,
  DELETED_ON_PREFIX,
  DELETED_ON_SUFFIX,
  DIALOG_TITLE_PREFIX,
  DIALOG_TITLE_SUFFIX,
  NOW_IS_PREFIX,
  NOW_IS_SUFFIX,
  conditionDeletedHint,
  conditionDeletedParts,
  deleteConfirmLabel,
  deletedMany,
  deletedOn,
  deletedOne,
  dialogTitleMulti,
  dialogTitleSingle,
  footnote,
  impactKept,
  impactRemoved,
  keyTitle,
  nowIs,
  referencedBy,
  reingested,
  renamed,
  reportDeleted,
  reportDeletedParts,
  restoreCommand,
} from "./session.ts";

describe("counted copy", () => {
  it("impactRemoved groups figures and picks the session noun", () => {
    expect(impactRemoved(1234, 1)).toBe("1,234 seen only in this session: removed");
    expect(impactRemoved(5, 3)).toBe("5 seen only in these sessions: removed");
    expect(impactKept(1200)).toBe("1,200 also seen in other sessions: kept");
  });

  it("referencedBy omits zero clauses and pluralises explicitly", () => {
    expect(referencedBy(1, 2, 1)).toBe(
      "Referenced by 1 report and 2 saved queries. They will refuse to run until you edit their scope.",
    );
    expect(referencedBy(0, 1, 1)).toBe(
      "Referenced by 1 saved query. They will refuse to run until you edit their scope.",
    );
    expect(referencedBy(2, 0, 2)).toBe(
      "Referenced by 2 reports. They will refuse to run until you edit their scope.",
    );
    expect(referencedBy(0, 0, 1)).toBe("No reports or saved queries use this session.");
    expect(referencedBy(0, 0, 4)).toBe("No reports or saved queries use these sessions.");
  });

  it("delete labels", () => {
    expect(deleteConfirmLabel(1)).toBe("Delete 1 session");
    expect(deleteConfirmLabel(3)).toBe("Delete 3 sessions");
    expect(dialogTitleMulti(3)).toBe("Delete 3 sessions?");
    expect(deletedMany(3)).toBe("Deleted 3 sessions. A snapshot was kept.");
    expect(deletedOne("Run")).toBe('Deleted "Run". A snapshot was kept.');
    expect(renamed("Run")).toBe('Renamed to "Run".');
  });
});

describe("restoreCommand", () => {
  it("quotes the path for a POSIX shell", () => {
    expect(restoreCommand("/a/b c.db")).toBe("prowl restore --latest --db '/a/b c.db'");
    expect(restoreCommand("/a/it's.db")).toBe(`prowl restore --latest --db '/a/it'\\''s.db'`);
  });
});

describe("footnote", () => {
  it("uses the server count and never invents one", () => {
    expect(footnote(5)).toContain("the newest 5 are kept");
    expect(footnote(7)).toContain("the newest 7 are kept");
    expect(footnote(null)).not.toContain("newest");
    expect(footnote(null)).not.toContain("(");
    expect(footnote(null)).toContain("A snapshot of the database from just before this delete is kept.");
  });
});

describe("fragments equal the plain builders", () => {
  const label = "L";
  it("pairs", () => {
    expect(`${DIALOG_TITLE_PREFIX}${label}${DIALOG_TITLE_SUFFIX}`).toBe(dialogTitleSingle(label));
    expect(`${DELETED_ON_PREFIX}${label}${DELETED_ON_MIDDLE}D${DELETED_ON_SUFFIX}`).toBe(
      deletedOn(label, "D"),
    );
    expect(`${NOW_IS_PREFIX(4)}${label}${NOW_IS_SUFFIX}`).toBe(nowIs(4, label));
    const r = reportDeletedParts("R", "D");
    expect(`${r.before}${label}${r.after}`).toBe(reportDeleted("R", label, "D"));
    const c = conditionDeletedParts("D");
    expect(`${c.before}${label}${c.after}`).toBe(conditionDeletedHint(label, "D"));
  });
  it("spec sentences", () => {
    expect(nowIs(4, "X")).toBe('Session 4 is now "X".');
    expect(reportDeleted("R", "X", "D")).toBe(`Report "R" can't run. Its session "X" was deleted on D.`);
    expect(reingested("D")).toBe("Re-ingested D; old link updated.");
    expect(keyTitle("k")).toBe("session_key: k");
  });
});

// --- The banned-phrase census ---

function stringsOf(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (Array.isArray(value)) for (const v of value) stringsOf(v, out);
  else if (value !== null && typeof value === "object") {
    for (const v of Object.values(value)) stringsOf(v, out);
  }
  return out;
}

const BANNED_PHRASES = new RegExp(
  ["Oo" + "ps", "Uh " + "oh", "Something went " + "wrong", "—", "\\bD-\\d+", "\\(s\\)", "[‘’“”]"].join("|"),
  "i",
);
const BANNED_WORDS = /\b(safe|secure|weak|strong)\b/i;

describe("banned-phrase census", () => {
  it("no exported string or built string breaks the copy rules", () => {
    const m = sessionModule;
    const exported = stringsOf(Object.values(m).filter((v) => typeof v === "string"));
    const built = [
      m.renamed("x"), m.renameName("x"), m.deleteName("x"), m.selectedCount(3), m.selectName("x"),
      m.dialogTitleSingle("x"), m.dialogTitleMulti(3), m.impactRemoved(1, 1), m.impactRemoved(2, 2),
      m.impactKept(0), m.referencedBy(1, 1, 1), m.referencedBy(2, 3, 2), m.referencedBy(0, 0, 1),
      m.referencedBy(0, 0, 2), m.reportRef("x"), m.savedQueryRef("x"), m.footnote(5), m.footnote(null),
      m.deleteConfirmLabel(1), m.deleteConfirmLabel(2), m.deletedOne("x"), m.deletedMany(2),
      m.deletedOn("x", "d"), m.restoreCommand("/p"), m.nowIs(1, "x"), m.NOW_IS_PREFIX(1),
      m.openSession(1, "x"), m.reingested("d"), m.reportDeleted("r", "x", "d"),
      m.conditionDeletedHint("x", "d"), m.keyTitle("k"),
      ...Object.values(m.reportDeletedParts("r", "d")), ...Object.values(m.conditionDeletedParts("d")),
    ];
    expect(exported.length).toBeGreaterThan(25);
    const bad: string[] = [];
    for (const t of [...exported, ...built]) {
      if (t.includes("!")) bad.push(`exclamation: ${t}`);
      if (BANNED_PHRASES.test(t)) bad.push(`phrase: ${t}`);
      if (BANNED_WORDS.test(t)) bad.push(`word: ${t}`);
    }
    expect(bad).toEqual([]);
  });
});
