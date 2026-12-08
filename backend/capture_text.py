"""The one escape vocabulary for capture-derived text (D-359, D-360, D-372).

ESSIDs, probed ESSIDs and session names come from radio range and capture files, so
they are untrusted wherever a human reads them. D-355: storage is never touched; this
module is applied only at an output boundary (CSV cell, log argument, CLI line, report).

The vocabulary, with ``<bs>`` standing for one backslash:

* a backslash becomes two backslashes, so every token is unambiguous and reversible;
* every control character (category Cc: C0, DEL, C1) becomes ``<bs>xNN``;
* every format character (Cf) plus line and paragraph separators (Zl, Zp) and lone
  surrogates (Cs) becomes ``<bs>uNNNN``, or ``<bs>UNNNNNNNN`` above the BMP.

Hex is lowercase. Anything else, including Latin, Hebrew, CJK and emoji text, passes
through unchanged, and an ordinary name is returned as the very same object.

The format set is an explicit range table, not a ``unicodedata`` lookup at runtime:
Python 3.14 ships Unicode 16.0 and Node 26.10 ships 17.0, so category lookups could
drift between the two languages. ``tests/test_capture_text.py`` uses ``unicodedata``
only to assert that this table equals the categories exactly, which goes red when the
Unicode tables change. ``frontend/src/format/captureText.ts`` is the TypeScript twin and
both are pinned by ``frontend/src/test/capture-escape-golden.json``.

Known costs, accepted like D-360's doubled backslash. ZWJ (U+200D) and ZWNJ (U+200C) are
escaped: emoji ZWJ sequences and some Persian and Indic names show visible tokens,
because a ZWJ can be inserted invisibly between Latin letters to spoof a name. Hangul
fillers (U+115F, U+1160, U+3164, U+FFA0) are category Lo, render blank, and are out of
scope here. Full-width formula characters are not touched by this escape; the CSV
formula guard handles them.

Relation to ``backend.saved_queries._REFUSED_INVISIBLE`` (Cf, Zl, Zp, Cs): an
operator-typed name is REFUSED if it holds those categories, while capture text cannot be
refused, so the same family plus Cc is ESCAPED. Stdlib only (``re``): ``cli.py`` and
``backend/*`` both import this, so it must stay a leaf.
"""

import re

BS = chr(92)

#: Cf + Zl + Zp + Cs as of Unicode 16.0. (0x2028, 0x202E) merges Zl U+2028, Zp U+2029
#: and the Cf run U+202A..U+202E; (0xD800, 0xDFFF) is the surrogate block (Cs).
FORMAT_RANGES = (
    (0x00AD, 0x00AD),
    (0x0600, 0x0605),
    (0x061C, 0x061C),
    (0x06DD, 0x06DD),
    (0x070F, 0x070F),
    (0x0890, 0x0891),
    (0x08E2, 0x08E2),
    (0x180E, 0x180E),
    (0x200B, 0x200F),
    (0x2028, 0x202E),
    (0x2060, 0x2064),
    (0x2066, 0x206F),
    (0xD800, 0xDFFF),
    (0xFEFF, 0xFEFF),
    (0xFFF9, 0xFFFB),
    (0x110BD, 0x110BD),
    (0x110CD, 0x110CD),
    (0x13430, 0x1343F),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0001, 0xE0001),
    (0xE0020, 0xE007F),
)

_NEEDS = re.compile(
    "["
    + re.escape(BS)
    + "".join(
        re.escape(chr(lo)) + "-" + re.escape(chr(hi))
        for lo, hi in ((0x00, 0x1F), (0x7F, 0x9F), *FORMAT_RANGES)
    )
    + "]"
)


def _is_cc(cp):
    return cp <= 0x1F or 0x7F <= cp <= 0x9F


def _is_format(cp):
    return any(lo <= cp <= hi for lo, hi in FORMAT_RANGES)


def escape_capture(text):
    """Visible, reversible escape of capture text (see the module docstring)."""
    if not _NEEDS.search(text):
        return text
    out = []
    for ch in text:
        cp = ord(ch)
        if cp == 0x5C:
            out.append(BS + BS)
        elif _is_cc(cp):
            out.append(BS + "x" + format(cp, "02x"))
        elif _is_format(cp):
            if cp <= 0xFFFF:
                out.append(BS + "u" + format(cp, "04x"))
            else:
                out.append(BS + "U" + format(cp, "08x"))
        else:
            out.append(ch)
    return "".join(out)
