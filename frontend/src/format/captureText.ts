/**
 * The one escape vocabulary for capture-derived text, TypeScript twin of
 * `backend/capture_text.py` (D-368, D-369, D-372).
 *
 * A backslash becomes two backslashes, every control character (C0, DEL, C1) becomes a
 * backslash, `x` and two lowercase hex digits, and every format character (Cf, plus Zl, Zp
 * and lone surrogates) becomes a backslash, `u` and four hex digits, or `U` and eight above
 * the BMP. Both languages are pinned by `src/test/capture-escape-golden.json`.
 *
 * The format set is an explicit range table, never a Unicode property escape: Node 26.10
 * ships Unicode 17.0 and Python 3.14 ships 16.0, so property lookups could drift between
 * the two languages. The table is asserted equal to the golden's `ranges`.
 *
 * Nothing here types a hostile character; the backslash is built with `fromCharCode`.
 */

export const FORMAT_RANGES: ReadonlyArray<readonly [number, number]> = [
  [0x00ad, 0x00ad],
  [0x0600, 0x0605],
  [0x061c, 0x061c],
  [0x06dd, 0x06dd],
  [0x070f, 0x070f],
  [0x0890, 0x0891],
  [0x08e2, 0x08e2],
  [0x180e, 0x180e],
  [0x200b, 0x200f],
  [0x2028, 0x202e],
  [0x2060, 0x2064],
  [0x2066, 0x206f],
  [0xd800, 0xdfff],
  [0xfeff, 0xfeff],
  [0xfff9, 0xfffb],
  [0x110bd, 0x110bd],
  [0x110cd, 0x110cd],
  [0x13430, 0x1343f],
  [0x1bca0, 0x1bca3],
  [0x1d173, 0x1d17a],
  [0xe0001, 0xe0001],
  [0xe0020, 0xe007f],
];

const BS = String.fromCharCode(92);

function hex(cp: number, width: number): string {
  return cp.toString(16).padStart(width, "0");
}

/** The escape token for one code point, or null when it passes through unchanged. */
function token(cp: number): string | null {
  if (cp === 0x5c) return BS + BS;
  if (cp <= 0x1f || (cp >= 0x7f && cp <= 0x9f)) return BS + "x" + hex(cp, 2);
  for (const [lo, hi] of FORMAT_RANGES) {
    if (cp >= lo && cp <= hi) {
      return cp <= 0xffff ? BS + "u" + hex(cp, 4) : BS + "U" + hex(cp, 8);
    }
  }
  return null;
}

export function escapeCapture(s: string): string {
  let out = "";
  for (const ch of s) out += token(ch.codePointAt(0) as number) ?? ch;
  return out;
}

/** The escape split for rendering: ordinary runs merged, each token its own part. */
export function escapeCaptureParts(s: string): Array<{ esc: boolean; text: string }> {
  const parts: Array<{ esc: boolean; text: string }> = [];
  for (const ch of s) {
    const t = token(ch.codePointAt(0) as number);
    if (t !== null) {
      parts.push({ esc: true, text: t });
    } else {
      const last = parts[parts.length - 1];
      if (last !== undefined && !last.esc) last.text += ch;
      else parts.push({ esc: false, text: ch });
    }
  }
  return parts;
}
