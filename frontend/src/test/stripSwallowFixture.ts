/**
 * The swallow fixture for `phase7Census.test.ts` rows (5) and (6). Test support only;
 * nothing imports it except as raw text through the census's glob.
 *
 * It holds the one shape a comment stripper can get catastrophically wrong: a string
 * containing a block-comment opener, then a statement, then a real block comment. A
 * string-aware stripper keeps the statement. A naive non-greedy block-comment regex opens
 * a comment at the string and closes it at the real comment, deleting the statement --
 * which is exactly how an absence census silently narrows.
 *
 * WHY IT IS A SEPARATE FILE. MEASURED at 07-09: no application file holds this shape (a
 * naive strip loses 0 of ~9,300 statement lines across the tree), the glob literal alone
 * cannot show it (to a naive strip its `/**` + `/` run is a complete, empty comment, so the
 * literal is mangled rather than swallowed), and Vite's `import.meta.glob` excludes the
 * importing module, so the census cannot carry the shape in its own source. This file is
 * scanned like any other.
 */

export const OPENER_IN_STRING = "a /* not a comment";
export const SURVIVES_STRIPPING = "the statement between must survive";
/* a real block comment, closing the naive strip's false one */
