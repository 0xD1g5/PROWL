/**
 * Shared comment stripper for the source censuses (phase7Census, captureTextCensus).
 * Lives in its own module because importing from a `.test.ts` re-registers its describe blocks.
 */

type ScanState = "code" | "single" | "double" | "template" | "line" | "block";

/**
 * Remove `//` line comments and block comments (which covers JSX `{/* ... *\/}`), keeping
 * every string literal verbatim. One left-to-right pass over six states.
 *
 * - Comment openers are recognised ONLY in the code state, so a string holding the glob
 *   pattern or a URL can never open a false comment.
 * - In a string or template, a backslash consumes the next character, and the matching
 *   quote closes it.
 * - A single- or double-quoted string also ends at a newline. JS strings cannot span a
 *   line unescaped, and JSX TEXT is scanned as code, so an apostrophe in prose ("don't")
 *   opens a false string; ending it at the newline bounds that mis-read to one line.
 * - APPROXIMATION: template `${...}` interpolation is treated as template text. It cannot
 *   open a false comment, because a comment opener inside a template is not recognised.
 * - APPROXIMATION: regex literals are not tracked; a regex holding two slashes can drop the
 *   rest of ITS line. Row (6) bounds how much any such mis-read can remove.
 */
export function stripComments(text: string): string {
  let out = "";
  let state: ScanState = "code";
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    const next = text[i + 1];
    switch (state) {
      case "code":
        if (c === "/" && next === "/") {
          state = "line";
          i++;
        } else if (c === "/" && next === "*") {
          state = "block";
          i++;
        } else {
          if (c === "'") state = "single";
          else if (c === '"') state = "double";
          else if (c === "`") state = "template";
          out += c;
        }
        break;
      case "single":
      case "double":
      case "template": {
        out += c;
        const quote = state === "single" ? "'" : state === "double" ? '"' : "`";
        if (c === "\\" && next !== undefined) {
          out += next;
          i++;
        } else if (c === quote || (c === "\n" && state !== "template")) {
          state = "code";
        }
        break;
      }
      case "line":
        if (c === "\n") {
          out += c;
          state = "code";
        }
        break;
      case "block":
        if (c === "*" && next === "/") {
          state = "code";
          i++;
        }
        break;
    }
  }
  return out;
}
