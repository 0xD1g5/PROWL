"""The one read-and-classify sequence for every caller of the classifier.

D-441, D-502, D-506: ``/compare/networks``, ``/compare/map``, ``/compare/export`` and the
report ``compare`` section all reach ``compare.classify`` through ``classify_keys`` and
nowhere else, so "new" and "gone" are never computed a second time.

This module holds no SQL text and issues no database execute call: the reads are in
``backend/queries.py``. It lives outside ``queries.py`` because ``compare`` imports
``queries`` (``GPS_GAP_S``), so a helper in ``queries`` would be an import cycle.
"""

from backend import compare, queries


def classify_keys(db, sessions, *, radius_m, baseline_key=None, hide_self=False):
    """Read presence, fixes and meta files for ``sessions`` and classify them.

    ``sessions`` are the rows from ``queries.compare_sessions``. ``compare.CompareRefusal``
    is not caught here: the app maps it to 422, the report arm to an unavailable sentence.
    """
    ids = [s["id"] for s in sessions]
    presence, session_pmf = queries.compare_presence_and_pmf(db, ids)  # D-632, D-672
    fixes = queries.compare_fixes(db, ids)
    meta_files = queries.compare_meta_files(db, ids)
    return compare.classify(
        sessions,
        presence,
        fixes,
        meta_files,
        radius_m=radius_m,
        baseline_key=baseline_key,
        hide_self=hide_self,
        session_pmf=session_pmf,
    )
