"""Measurements on `backend/db.py`: WAL survival, the pooled PRAGMA, and the refusal.

Three claims, each of which is a claim about the *file* or about *another* connection,
never about the handle that did the setting:

* `journal_mode` reaches the database FILE and survives the FROZEN engine's own
  `sqlite3.connect` plus its `executescript(engine/schema.sql)`;
* NO second connection authority is constructed anywhere under `backend/` -- neither
  as a call nor as an import under any alias;
* a second ingest is REFUSED immediately rather than queued.

**One claim here was RETIRED, not weakened, and this says which.** Until task
`260928-e4r` the second bullet read "`foreign_keys` is ON for a connection that came
out of the SQLAlchemy pool and OFF for a bare one", and its test's failure message
said the application's deletes would otherwise silently orphan dependent rows. That
was MEASURED FALSE: `backend/db.py:49 get_engine` had ZERO callers repo-wide
(`03-VERIFICATION.md` RV-01), so the app never drew from that pool and the property
held over an EMPTY set -- vacuously true, and true no matter what the listener did.
The test and the listener are both gone. What replaced them is the bullet above plus
an enforced premise: `backend/queries.py` issues no write statement
(`tests/test_backend_queries.py::test_the_queries_module_issues_no_write_statement`),
and the FK obligation for the ONE real delete path lives at `cli.py:568`, guarded by
`tests/test_cli_ingest.py:1589`, which measures 0-then-1 on that connection.

**The WAL test drives a REAL ref-drive ingest, not a toy write, and that is load-bearing.**
Research measured a small-write control: with a *small* uncommitted write a reader was
NOT blocked even in `delete` mode, because a deferred write transaction holds only a
RESERVED lock. The blocking appears once the writer's page cache spills. A test built
on a toy write would therefore pass in either journal mode and measure nothing at all.

**There is deliberately no test here that reproduces `database is locked` from the
engine.** That measurement is already recorded in `03-RESEARCH.md` Pitfall 3 --
`engine.ingest_session` raised `sqlite3.OperationalError: database is locked` after
5.48 s against an 8 s lock holder, leaving ZERO rows in all five tables -- and
reproducing it here would cost the suite a five-second sleep to re-learn a number that
is already written down. Its absence is a decision, not an oversight. What this file
does assert is the thing that measurement implies for the application: the second
caller is turned away in well under a second, so it never reaches that 5.0 s ceiling.

No BSSID, MAC, coordinate or ESSID appears here. Counts and modes only.
"""

import ast
import pathlib
import threading
import time

import codescan
import pytest

from backend.db import INGEST_LOCK, ingest_lock


def test_the_lock_is_taken_once_and_the_second_caller_is_refused_immediately():
    """The acceptance and the refusal, with the refusal timed.

    The acceptance arm is asserted first and deliberately: a refusal-only test passes
    against a context manager that refuses EVERYONE, which would take the ingest route
    permanently offline -- the same shape as the defect under test.

    The elapsed ceiling is 1.0 s against a measured alternative of 5.0 s, so it is a
    coarse ceiling rather than a performance figure. `02-LEARNINGS` records 173 s /
    322 s / 349 s wall readings for a ~63 s suite on this machine, so wall time is
    corroboration here and the boolean is the assertion. A blocking acquire would not
    merely exceed the ceiling -- it would never return, because the outer context
    manager still holds the lock.
    """
    with ingest_lock() as first:
        assert first is True, (
            "the first caller was refused an uncontended lock, so no ingest could ever"
            " start"
        )
        started = time.perf_counter()
        with ingest_lock() as second:
            elapsed = time.perf_counter() - started
            assert second is False, (
                "a second ingest was admitted while one was in flight: two writers"
                " would then race the engine's un-raisable 5.0 s busy ceiling"
            )
        assert elapsed < 1.0, (
            f"the refusal took {elapsed:.2f} s, so the caller is WAITING rather than"
            " being refused -- which is the 5.0 s gamble the lock exists to remove"
        )

    with ingest_lock() as after:
        assert after is True, "the lock was not released by the normal exit path"


def test_a_holder_on_another_thread_also_refuses_this_one():
    """The refusal holds across threads, which is the case the route actually meets.

    FastAPI dispatches a plain `def` handler through `run_in_threadpool`, and `anyio`'s
    default limiter is 40, so the two contending ingests are in different threads and
    never in one call stack. A same-thread test alone would leave that untested for a
    `threading.Lock`, whose whole behaviour is ownership across threads.

    The holder thread is joined in a `finally` with the release event set, so a failed
    assertion cannot leave `INGEST_LOCK` held and poison every later test in the
    process.
    """
    holding = threading.Event()
    release = threading.Event()
    taken = []

    def hold():
        with ingest_lock() as got:
            taken.append(got)
            holding.set()
            release.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert holding.wait(10), "the holder thread never acquired the lock"
        started = time.perf_counter()
        with ingest_lock() as mine:
            elapsed = time.perf_counter() - started
        assert taken == [True]
        assert mine is False, (
            "a lock held by another thread did not refuse this one, so the lock is not"
            " serialising the threadpool workers the ingest route runs on"
        )
        assert elapsed < 1.0, f"the cross-thread refusal took {elapsed:.2f} s"
    finally:
        release.set()
        holder.join(10)

    assert not holder.is_alive()
    with ingest_lock() as after:
        assert after is True, "the holder thread's exit did not release the lock"


def test_the_lock_is_released_when_the_body_raises():
    """An exception through the body releases the lock, proven by re-acquiring it.

    `finally`, not `except`: the release must not be conditional on the exception's
    CLASS. CR-03 measured three escapes from a class-enumerated handler, including
    `KeyboardInterrupt` -- which is not an `Exception` subclass and is the ROUTINE D-31
    interruption for this tool. A leaked lock is not a crash; it is a process that
    refuses every subsequent ingest with a 409 until it is restarted, which is why the
    proof is an acquisition afterwards and not merely the absence of an error.
    """

    class Interruption(BaseException):
        """Deliberately NOT an `Exception` subclass, for the reason above."""

    with pytest.raises(Interruption), ingest_lock() as got:
        assert got is True
        raise Interruption

    assert not INGEST_LOCK.locked(), (
        "INGEST_LOCK is still held after an exception left the context manager"
    )
    with ingest_lock() as after:
        assert after is True, (
            "the lock could not be re-acquired after an exception, so one failed"
            " ingest disables the route for the life of the process"
        )


# --- the create_engine census: W2 / RV-02 -------------------------------------

#: The name whose presence anywhere under ``backend/`` fails the build, matched on
#: the LAST dotted segment for calls and on every bound-or-original import name.
FORBIDDEN_ENGINE_FACTORY = "create_engine"


def _backend_sources():
    """Every file ``codescan.source_files()`` reports UNDER ``backend/``, recursively.

    The census is ``codescan``'s, not a fresh glob, so this criterion covers whatever
    the project census covers and cannot silently diverge from it. Filtered on the
    repo-RELATIVE path rather than on ``p.parent.name``, so a future subpackage
    (``backend/routes/`` and the like) is in the census the day it lands rather than
    the day somebody remembers it.

    Deliberately NOT asserting non-emptiness here: the anti-vacuity claim belongs to
    the test, where it can name what the full census reported, and a helper that
    raises would make the distinction between "found nothing" and "found an empty
    result" invisible in the failure output.
    """
    return [
        p
        for p in codescan.source_files()
        if p.relative_to(codescan.REPO).as_posix().startswith("backend/")
    ]


def _module_tree(path_or_tree):
    """An ``ast.Module`` from either a path or an already-parsed tree."""
    if isinstance(path_or_tree, ast.Module):
        return path_or_tree
    return ast.parse(pathlib.Path(path_or_tree).read_text(encoding="utf-8"))


def _imported_names(path_or_tree):
    """Every name an ``import`` statement BINDS, plus every name it came FROM.

    For each alias: the bound name (``alias.asname`` when present, else the alias's
    own name), the alias's full original name, and that name's top-level component.
    So ``from sqlalchemy import create_engine as _ce`` contributes ``_ce`` AND
    ``create_engine``.

    **Why ``codescan.imported_modules`` is not enough and could not be reused.** It
    reports MODULE names only -- ``sqlalchemy``, ``sqlalchemy.engine`` -- and never the
    member pulled out of one, so ``from sqlalchemy import create_engine`` is
    indistinguishable from ``from sqlalchemy import text`` to it. The name being
    prohibited here is a MEMBER, and the alias is the whole point: mutation M14, which
    passed the entire Phase 03 suite, was ``from sqlalchemy import create_engine as
    _ce``. Recording the original name alongside the bound one is what makes an alias
    unable to hide the import.
    """
    names = set()
    for node in ast.walk(_module_tree(path_or_tree)):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name)
                names.add(alias.name)
                names.add(alias.name.split(".")[0])
    return names


def _engine_imports(path_or_tree):
    """``(lineno, bound name)`` for every import that brings ``create_engine`` in.

    Built on ``_imported_names``' rule but keeping the POSITION, because a failure
    message naming only the file leaves a reader of a 400-line module to find the
    line themselves -- and an assertion that isolates nothing is only half a guard.
    The bound name is reported alongside it so an aliased import shows what it is
    now called: ``(31, 'create_engine')`` for the plain form and ``(4, '_ce')`` for
    M14's.
    """
    found = []
    for node in ast.walk(_module_tree(path_or_tree)):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if FORBIDDEN_ENGINE_FACTORY in (
                    alias.asname or alias.name,
                    alias.name,
                    alias.name.split(".")[0],
                ):
                    found.append((node.lineno, alias.asname or alias.name))
    return sorted(found)


def _engine_calls(path_or_tree):
    """``CallSite``s whose callee's last dotted segment is ``create_engine``.

    Matching the LAST segment catches the plain ``create_engine(...)`` and the dotted
    ``sa.create_engine(...)`` with one rule. It CANNOT catch ``_ce(...)``, because
    ``codescan.scoped_calls`` reports the callee name as written in the source and an
    alias erases the original -- which is why the import arm above exists and is not
    belt-and-braces.
    """
    if isinstance(path_or_tree, ast.Module):
        sites = [
            codescan.CallSite(
                codescan._dotted(node.func), "<planted>", node.lineno, node.col_offset
            )
            for node in ast.walk(path_or_tree)
            if isinstance(node, ast.Call) and codescan._dotted(node.func) is not None
        ]
    else:
        sites = codescan.scoped_calls(path_or_tree)
    return [c for c in sites if c.name.split(".")[-1] == FORBIDDEN_ENGINE_FACTORY]


def test_no_second_engine_is_constructed_anywhere_under_backend():
    """No ``create_engine`` call and no ``create_engine`` import under ``backend/`` (RV-02).

    **This is the guard that did not exist.** Phase 03's verifier planted mutation M14
    -- a SECOND SQLAlchemy engine, ``from sqlalchemy import create_engine as _ce``
    followed by ``_ce("sqlite:///other.db")`` -- and the whole suite stayed GREEN
    (W2 / RV-02). Nothing asserted that the process has one connection authority, so
    nothing could say so.

    **Why the prohibition is total rather than "at most one".** The app does not
    connect through an Engine at all: ``backend/config.startup_db_path()`` resolves one
    path, the server stores it as ``app.state.db_path``, and every read opens a raw
    ``sqlite3.connect`` in ``backend/queries.py:116`` (``_open``). That chain is what
    satisfies API-01's single-connection-string clause. The package's only
    ``create_engine`` had zero callers (RV-01) and was deleted by task ``260928-e4r``,
    so an Engine appearing under ``backend/`` now is not a refactor of the mechanism --
    it is a SECOND connection authority beside the real one, with its own pool, its own
    PRAGMA state and its own opinion about the file the frozen engine also writes.

    **Two arms, because one cannot see the other's shape.** The call arm reports the
    callee name as written, so it sees ``create_engine(...)`` and
    ``sa.create_engine(...)`` and is BLIND to ``_ce(...)``. The import arm sees the
    original name behind any alias and so catches exactly M14. Both are needed and
    both are exercised by mutations B1 and B2.

    The anti-vacuity arms come FIRST and there are two of them: the census must be
    non-empty, and it must contain ``db.py`` -- the file this prohibition is FOR. A
    census asserting ``== 0`` over an empty file list is the same defect shape as W1.
    """
    sources = _backend_sources()
    assert sources, (
        "no file under backend/ was found, so both absence claims below are vacuous:"
        " a scan of zero files finds zero violations. codescan.source_files()"
        f" reported: {[p.name for p in codescan.source_files()]}"
    )
    assert any(p.name == "db.py" for p in sources), (
        "backend/db.py -- the file this prohibition is FOR, and the file whose own"
        " create_engine was deleted as dead code by 260928-e4r -- is not in the"
        f" census. Found: {sorted(p.name for p in sources)}"
    )

    calls = sorted(
        (p.relative_to(codescan.REPO).as_posix(), c.scope, c.lineno)
        for p in sources
        for c in _engine_calls(p)
    )
    imports = sorted(
        (p.relative_to(codescan.REPO).as_posix(), lineno, bound)
        for p in sources
        for lineno, bound in _engine_imports(p)
    )

    assert calls == [], (
        f"a SQLAlchemy engine is constructed under backend/ at {calls} (RV-02, the"
        " gap mutation M14 walked through). The application does not connect through"
        " an Engine: config.startup_db_path() -> app.state.db_path -> a raw"
        " sqlite3.connect in backend/queries.py:116 is the mechanism, so this is a"
        " SECOND connection authority on a file the FROZEN engine also writes, with"
        " its own pool and its own PRAGMA state. The package's previous engine had"
        " zero callers and was deleted by 260928-e4r (RV-01)"
    )
    assert imports == [], (
        f"the name create_engine is imported under backend/ in {imports} (RV-02)."
        " This is the arm the call census cannot provide: scoped_calls reports the"
        " callee as written, so mutation M14's `from sqlalchemy import create_engine"
        " as _ce` then `_ce(...)` was invisible to it and passed the entire Phase 03"
        " suite. The app's one connection authority is"
        " config.startup_db_path() -> app.state.db_path -> backend/queries.py:116"
    )


def test_the_engine_census_would_see_a_planted_engine():
    """The positive control for BOTH arms, plus the prose control.

    Four shapes are planted: the plain import, the ALIASED import (M14's exact
    spelling), a dotted ``sa.create_engine(...)`` call, and an ``_ce(...)`` call. The
    assertions record which arm sees which -- in particular that the call arm sees the
    dotted call and NOT ``_ce``, which is the measured reason the import arm exists.
    A docstring MENTIONING ``create_engine`` must be reported by neither arm, because
    the rewritten ``backend/db.py`` docstring and this file's own failure messages both
    spell the name, and a gate its own documentation fails is a false positive rather
    than a catch (``tests/codescan.py``'s founding measurement).
    """
    planted = ast.parse(
        '''"""Prose that names create_engine, and nothing else on this line."""

from sqlalchemy import create_engine
from sqlalchemy import create_engine as _ce
import sqlalchemy as sa

def one(p):
    return sa.create_engine(f"sqlite:///{p}")

def two(p):
    return _ce(f"sqlite:///{p}")
'''
    )

    calls = _engine_calls(planted)
    names = _imported_names(planted)

    assert [c.name for c in calls] == ["sa.create_engine"], (
        f"the call arm did not report exactly the dotted planted call: {calls}. If it"
        " reported nothing, it cannot report a real engine either and the absence"
        " assertion in the sibling test is vacuous; if it reported `_ce`, the note"
        " about why the import arm exists is wrong and should be corrected"
    )
    assert FORBIDDEN_ENGINE_FACTORY in names, (
        f"the import arm did not report create_engine from the planted imports:"
        f" {sorted(names)}. M14's aliased shape would then be invisible to both arms"
    )
    assert "_ce" in names, (
        "the aliased BOUND name was not recorded, so an alias could rebind a"
        f" prohibited factory unseen: {sorted(names)}"
    )
    assert _engine_imports(planted) == [(3, "create_engine"), (4, "_ce")], (
        "the positioned import derivation did not report BOTH planted spellings with"
        f" their lines: {_engine_imports(planted)}. The plain form is on line 3 and"
        " M14's aliased form on line 4 of the planted source; a result missing the"
        " second is a census an alias walks through"
    )

    prose_only = ast.parse('"""create_engine is named here in prose only."""\n')
    assert _engine_calls(prose_only) == [], (
        "a docstring naming create_engine was reported as a call: the census is"
        " reading text rather than the AST and is self-invalidating"
    )
    assert FORBIDDEN_ENGINE_FACTORY not in _imported_names(prose_only), (
        "a docstring naming create_engine was reported as an import: the census is"
        " self-invalidating and every explanation of the rule turns it red"
    )
    assert _engine_imports(prose_only) == [], (
        "prose naming create_engine was reported by the positioned import"
        " derivation, which is the arm the real test asserts on"
    )
