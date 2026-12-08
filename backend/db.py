"""WAL on the database file, and the non-blocking ingest lock. Nothing else.

Two coordination points on one SQLite file whose other owner, ``engine/ingest.py:96``,
is FROZEN (spec sections 4 and 6, the D-37 pin) and so can be neither configured nor
coordinated with from inside. ``set_wal`` makes a property of the FILE that the frozen
engine's own ``sqlite3.connect`` then inherits without an engine edit; ``ingest_lock``
refuses a concurrent ingest outright rather than letting it gamble against that
connection's un-raisable 5.0 s busy ceiling. Both are measured in their own docstrings.

**No SQLAlchemy ``Engine`` exists in this process, and this module builds none.** It
used to. Task ``260928-e4r`` deleted ``engine_url``, ``get_engine`` and the
``_set_sqlite_pragmas`` connect-event listener, because the Phase 03 verifier measured
``get_engine`` at ZERO callers repo-wide (``03-VERIFICATION.md`` RV-01): the pool it
built was never drawn from, so the listener never fired for an application connection
and 03-05's "``foreign_keys`` is ON for every pooled connection the app hands out"
was true over an EMPTY set. The app's real connection path is
``backend/config.startup_db_path()`` -> one ``app.state.db_path`` -> a raw
``sqlite3.connect`` in ``backend/queries.py:116`` (``_open``), and that chain is what
satisfies API-01's one-connection-string clause. A second engine appearing under
``backend/`` would be a second connection authority beside it, which
``tests/test_backend_db.py::test_no_second_engine_is_constructed_anywhere_under_backend``
now refuses in both the direct and the aliased-import shape.

**``PRAGMA foreign_keys`` is therefore the responsibility of any future WRITER, and
that is enforced rather than remembered.** The pragma is PER-CONNECTION, defaults to
OFF, and is a silent no-op inside a transaction; the ``PRAGMA`` at the head of
``engine/schema.sql`` applies to whichever connection ran the script -- the ENGINE's --
and never to ours. With the listener gone, nothing under ``backend/`` issues it. That
is safe only because ``backend/queries.py`` READS, and that premise is asserted by
``tests/test_backend_queries.py::test_the_queries_module_issues_no_write_statement``,
which goes red on a write literal there and names this obligation. The precedent for a
writer setting the pragma on its own connection before the transaction opens is
``cli.py:568``, guarded by ``tests/test_cli_ingest.py:1589``.

Schema is not this module's business either: ``engine/schema.sql`` is the definition of
record (D-19) and ``backend/models.py`` is the declared test-only mirror of it.
"""

import contextlib
import sqlite3
import threading


def set_wal(db_path):
    """Set ``journal_mode=WAL`` on the database FILE, and read the result back.

    Measured, not assumed: ``journal_mode`` is a persistent property of the file, so a
    later plain ``sqlite3.connect()`` -- including the one the FROZEN engine opens for
    itself -- reports ``wal`` with nothing passed to it, and
    ``con.executescript(engine/schema.sql)`` leaves it at ``wal``. That persistence is
    the entire mechanism by which a frozen engine participates in WAL with no engine
    edit.

    Measured payoff, during a real 1.86 s ref-drive ingest with a 10 ms-interval reader:
    under the default rollback journal, 21 reads succeeded and 4 got ``database is
    locked``; under WAL, 121 succeeded and 0 were locked. The read path staying
    available while an ingest runs is the whole of it.

    The mode is read back from a SECOND, FRESH connection rather than trusted from the
    first statement's return value, because those are different claims: the statement's
    return says what that connection now sees, and only a connection that did not set
    it can show that the mode reached the file. The setting connection is closed in a
    ``finally`` first, so the check cannot read a mode belonging to a still-open handle.

    Raises ``RuntimeError`` when the mode did not take. A refusal is realistic on a
    network filesystem, where WAL's shared-memory index is unavailable, and a server
    that came up believing it had WAL while running on a rollback journal would present
    exactly the intermittent unavailability this call exists to remove. Failing at
    startup, naming the observed mode, is the honest outcome.

    Returns the persisted mode, so a caller can log what was actually observed.
    """
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA journal_mode=WAL")
    finally:
        con.close()

    verify = sqlite3.connect(db_path)
    try:
        persisted = verify.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        verify.close()

    if persisted != "wal":
        raise RuntimeError(
            f"journal_mode is {persisted!r}, not 'wal', on {db_path!r} after setting"
            " it: WAL did not reach the database file, so a read would intermittently"
            " fail with 'database is locked' while an ingest runs. A filesystem that"
            " cannot host WAL's shared-memory index (commonly a network mount) is the"
            " usual cause -- put the database on local storage"
        )
    return persisted


INGEST_LOCK = threading.Lock()
"""Process-wide serialisation of ingests. NOT an optimisation -- read the numbers.

``engine/ingest.py:96`` opens its connection with sqlite3's DEFAULT busy-wait ceiling
of 5.0 seconds, set by omission, on a line inside spec sections 4 and 6 and the D-37
SHA-256 pin. It cannot be raised, and it must not be worked around by lengthening a
wait somewhere else -- that only moves the same gamble.

Measured, three ways:

* against a writer holding an ``IMMEDIATE`` transaction for 8 s,
  ``engine.ingest_session`` raised ``sqlite3.OperationalError: database is locked``
  after 5.48 s and left ZERO rows in all five tables;
* two DISTINCT overlapping ref-drive ingests both landed, but one took 6.71 s against the
  other's 1.87 s -- 4.84 s of pure busy-waiting, 0.16 s short of the ceiling, on the
  SMALLEST real capture this project has;
* ``anyio``'s default threadpool limiter is 40, so without this lock up to 40
  synchronous ingest handlers can be in flight at once.

WAL does not help here: it makes readers concurrent with a writer, not writers with
each other. The application is therefore the only place the wait can be REFUSED
instead of gambled, which is what ``ingest_lock`` does and what the route's 409
reports.
"""


@contextlib.contextmanager
def ingest_lock():
    """Try ``INGEST_LOCK`` WITHOUT waiting; yield whether it was taken.

    Yields ``True`` when this caller owns the lock and ``False`` when another ingest is
    already in flight. The refusal is a VALUE, surfaced to the caller, because the
    route has to answer 409 with it -- swallowing it here would leave the route unable
    to tell "ingested" from "declined".

    **Non-blocking, and with no wait ceiling of any kind.** A blocking acquire converts
    a bounded refusal into an unbounded request; a timed acquire re-invents the 5 s
    gamble this lock exists to remove, one layer up from the engine that cannot be
    fixed.

    The release is in a ``finally``, never an ``except`` over enumerated exception
    classes. That is CR-03's measured lesson: a class-enumerated handler had three
    escapes, including ``KeyboardInterrupt`` -- not an ``Exception`` subclass, and the
    ROUTINE D-31 interruption for this tool. A lock leaked on Ctrl-C would refuse every
    subsequent ingest for the life of the process. Naming no class also means ruff's
    blind-except rule has nothing to object to and no ``noqa`` is needed.

    ``acquired`` is initialised at the TOP LEVEL of the function, before the ``try``,
    for the reason ``cli.py`` records against its own durability ``finally``: with only
    the flag initialisation removed, the ``finally`` raised ``UnboundLocalError`` and
    MASKED the in-flight error -- reproducing the whole harm inside the fix for it.
    Here it also guarantees the release is conditional on having taken the lock, so a
    refused caller can never release the owner's lock.
    """
    acquired = INGEST_LOCK.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            INGEST_LOCK.release()
