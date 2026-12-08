"""Read `cli.py` and `engine/` as CODE, never as prose (T-02-37).

Every verification criterion in this phase that counts a token, or asserts that one
call happens before another, or asserts the shape of an exception handler, is a claim
about the *code*. The idiom those criteria were first written with -- piping source
through ``grep -v '^\\s*#'`` -- strips COMMENTS ONLY. It never strips a docstring. So
a criterion of the form "this token appears exactly N times" is falsified the moment
the same task is also told to write that token into a docstring, and a criterion of
the form "call A precedes call B" is *satisfied* by a comment that merely mentions B.
That is not hypothetical: as first drafted, plan 02-08's tier test was guaranteed to
fail on the very commit that introduced it, and the executor's only escapes were to
drop a mandated docstring sentence or to edit the expected integer -- the one thing
the same task forbade. This module exists so no criterion in plans 02-07 through
02-12 can be satisfied, or falsified, by the prose that documents it.

**Why ``tests/test_engine_frozen.py``'s ``_schema_code_lines`` was not extended, and
is not redundant against this module.** ``_schema_code_lines`` is a LINE filter over
``engine/schema.sql`` that drops lines beginning with SQL's ``--`` comment marker. It
carries the SAME rationale as this module, and its docstring states it in the same
words ("counting DDL without filtering comments first would let the file's own prose
satisfy the count -- a self-invalidating gate"). It could not be reused here because
it is a different LANGUAGE: a different comment marker, no string-literal concept in
common, and line-based filtering cannot see a triple-quoted Python docstring at all.
The two are one control applied to two languages, not two mechanisms for one job.
Deleting either leaves that language's counts self-invalidating.

**Why this is a plain module and not a fixture in ``conftest.py``.** Two reasons.
First, ``conftest`` is not importable from a ``python -c`` one-liner, and a number of
acceptance criteria in plans 02-07 through 02-12 run exactly that way
(``sys.path.insert(0, 'tests'); import codescan``). Second, a helper that asserts
things about the tree is a tool, not a test fixture: nothing here is per-test state.

The module holds no test function and no assertion. It is a library, and its filename
carries no ``test_`` prefix, so pytest collects nothing from it.
"""

import ast
import collections
import io
import pathlib
import re
import tokenize

REPO = pathlib.Path(__file__).resolve().parent.parent

# The scope name reported for a call that is not inside any ``def``/``class``.
# A literal string rather than ``None`` so a criterion can assert it by exact
# equality, and so a caller that forgot to handle module scope gets a visible
# ``'<module>'`` in a diff instead of a ``None`` that reads as "unknown".
# ``<module>`` matches what CPython itself calls the module frame in a traceback.
MODULE_SCOPE = "<module>"

# The f-string component token names. They exist from CPython 3.12 onward and the set
# is version-dependent, so they are resolved by NAME with a fallback rather than as
# attributes: a bare `tokenize.FSTRING_MIDDLE` would raise AttributeError on an older
# interpreter, surfacing a version difference as an obscure import-time crash inside a
# verification one-liner. A missing name simply contributes nothing to the set.
_FSTRING_TOKENS = frozenset(
    tok
    for tok in (
        getattr(tokenize, part, None)
        for part in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END")
    )
    if tok is not None
)

_STRING_TOKENS = frozenset({tokenize.STRING}) | _FSTRING_TOKENS


def _resolve(path):
    """Accept ``"cli.py"`` or ``REPO / "cli.py"`` and return an absolute path.

    Criteria pass a repo-relative string from a ``python -c`` one-liner; tests pass a
    ``pathlib.Path`` already rooted at ``REPO``. Both must mean the same file, and
    neither may depend on the process's working directory.
    """
    p = pathlib.Path(path)
    return p if p.is_absolute() else REPO / p


def _read(path):
    return _resolve(path).read_text(encoding="utf-8")


def code_only(path):
    """Return the source of ``path`` with all comment and string CONTENT blanked.

    Every ``COMMENT`` token and every string token -- ``STRING`` plus the f-string
    component tokens -- has its characters replaced by spaces, in place. Line and
    column structure is preserved, so a line number or an offset read off the result
    still points at the same place in the real file. A docstring needs no special
    case: a docstring IS a ``STRING`` token, which is the whole point, and is the one
    thing a comment-only filter could never remove.

    **Boundary, stated because it is easy to misuse.** This also blanks load-bearing
    string literals: SQL fragments, message text, flag names, regex patterns. A
    criterion that needs to FIND a string literal, or that treats a comment as the
    deliverable under test, must scan the RAW source and say so. That is not a defect
    in this function; it is why the module also exposes the ast readers below, which
    answer structural questions without any text scan at all.
    """
    src = _read(path)
    lines = src.splitlines(keepends=True)
    grid = [list(line) for line in lines]
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type != tokenize.COMMENT and tok.type not in _STRING_TOKENS:
            continue
        (srow, scol), (erow, ecol) = tok.start, tok.end
        for row in range(srow, erow + 1):
            if row - 1 >= len(grid):
                continue
            chars = grid[row - 1]
            start = scol if row == srow else 0
            stop = ecol if row == erow else len(chars)
            for i in range(start, min(stop, len(chars))):
                if chars[i] not in ("\n", "\r"):
                    chars[i] = " "
    return "".join("".join(chars) for chars in grid)


def count_code_occurrences(path, needle):
    """Count occurrences of ``needle`` in ``code_only(path)``.

    This is the ONE function every "this token appears exactly N times" criterion in
    plans 02-07 through 02-12 calls, so that all of them share a single definition of
    what counts as code.

    An exact expected integer in a criterion is a deliberate contract, measured
    against a known tree, and is to be revised consciously and recorded -- never
    nudged to turn a red assertion green. That is the D-37 rule for the engine hashes,
    applied to counts: a count that is edited to match whatever the code now does
    pins nothing.
    """
    return code_only(path).count(needle)


def _dotted(node):
    """The dotted source name of a call target, or ``None`` if it is neither shape.

    ``Name`` resolves to its ``id``; an ``Attribute`` chain resolves to its dotted
    form (``os.path.isdir``). Anything else -- a call on a subscript, a lambda, a
    call on a call -- is not a name and is reported as absent rather than guessed at.
    """
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _module(path):
    return ast.parse(_read(path), filename=str(_resolve(path)))


def _function(path, funcname):
    """The top-level ``def``/``async def`` named ``funcname``.

    Raises ``LookupError`` when it is absent. Returning an empty result instead would
    make every ordering criterion over a renamed or deleted function pass silently,
    which is precisely the vacuous-gate failure this module exists to prevent.
    """
    for node in _module(path).body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == funcname
        ):
            return node
    raise LookupError(f"no top-level function {funcname!r} in {_resolve(path)}")


def call_order(path, funcname):
    """Dotted names of every call inside ``funcname``, in SOURCE order.

    Sorted by ``(lineno, col_offset)``, and the sort is mandatory rather than tidy:
    ``ast.walk`` is breadth-first and its yield order is NOT source order, so an
    unsorted list would make every ordering criterion in this phase quietly
    meaningless -- passing or failing on tree shape instead of on statement sequence.

    This replaces the ``inspect.getsource(...).index(...)`` offset comparisons the
    plan-checker invalidated: ``getsource`` returns comments and docstrings verbatim,
    so an offset comparison is satisfiable by prose that merely MENTIONS the callee,
    with the call absent or in the wrong place. Calls are all this sees.
    """
    found = []
    for node in ast.walk(_function(path, funcname)):
        if isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name is not None:
                found.append((node.lineno, node.col_offset, name))
    return [name for _, _, name in sorted(found)]


def call_guards(path, funcname, callname):
    """Enclosing ``if``/``while`` test expressions for each call to ``callname``.

    One list entry per call site, each the ``ast.unparse`` of a guarding test,
    outermost first. This is how a criterion states "this call is not gated on
    ``args.replace``" as structure, instead of comparing the source offset of the
    STRING ``args.replace`` -- an offset a mandated comment about not gating on that
    flag would have flipped.

    An unguarded call contributes nothing, so an empty result means either "always
    reached" or "never called": pair this with ``call_order`` when the distinction
    matters.
    """
    func = _function(path, funcname)
    guards = []

    def visit(node, tests):
        if isinstance(node, ast.Call) and _dotted(node.func) == callname:
            guards.extend(tests)
        if isinstance(node, (ast.If, ast.While)):
            # The test expression itself is evaluated unconditionally by this
            # statement, so a call inside it carries the OUTER guards, not this one.
            visit(node.test, tests)
            inner = [*tests, ast.unparse(node.test)]
            for stmt in [*node.body, *node.orelse]:
                visit(stmt, inner)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, tests)

    visit(func, [])
    return guards


def try_ancestors(path, funcname, callname):
    """Line numbers of every ``try`` statement enclosing a call to ``callname``.

    A call matches when its dotted name equals ``callname`` or ends with
    ``"." + callname``, so ``parse_session_beacons`` finds
    ``prowl_beacons.parse_session_beacons``. The result is one entry per enclosing
    ``ast.Try`` / ``ast.TryStar`` per matching call site, sorted, and an empty list
    means "no enclosing try" OR "never called": pair it with ``call_order`` when the
    distinction matters, exactly as ``call_guards`` must be paired.

    Why ``call_order`` cannot answer this on its own: it reports SEQUENCE, never
    NESTING. 02-08's mutation M3c slid a protected ``try`` below a call and every
    ordering criterion stayed green, because the calls were still in the same order.
    Whether a call sits inside a restore boundary is a question about its ancestors,
    so this walks a child-to-parent map built over the function's tree.
    """
    func = _function(path, funcname)
    parent = {}
    for node in ast.walk(func):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    try_types = tuple(t for t in (ast.Try, getattr(ast, "TryStar", None)) if t is not None)
    lines = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        if name is None or not (name == callname or name.endswith("." + callname)):
            continue
        up = parent.get(node)
        while up is not None:
            if isinstance(up, try_types):
                lines.append(up.lineno)
            up = parent.get(up)
    return sorted(lines)


def called_names(path):
    """Dotted names of every call anywhere in the module.

    Plan 02-12's ``FORBIDDEN_SINKS`` rewrite consumes this: a set of call targets
    read from the ast cannot be tripped by a comment that names a forbidden sink, and
    cannot be evaded by ``from subprocess import run`` the way a substring scan over
    source lines could (IN-03).
    """
    return {
        _dotted(node.func)
        for node in ast.walk(_module(path))
        if isinstance(node, ast.Call) and _dotted(node.func) is not None
    }


def imported_modules(path):
    """Every imported module name in ``path``, plus each one's top-level package.

    ``import os.path`` contributes both ``os.path`` and ``os``;
    ``from engine.ingest import x`` contributes ``engine.ingest`` and ``engine``. A
    caller can therefore ask "does this module import anything from ``cli``" without
    a substring match that ``# not imported from cli`` would answer wrongly.

    A relative import is tolerated: ``node.level > 0`` with ``node.module`` possibly
    ``None`` contributes nothing rather than raising.
    """
    mods = set()

    def add(dotted):
        if dotted:
            mods.add(dotted)
            mods.add(dotted.split(".")[0])

    for node in ast.walk(_module(path)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            # `node.level > 0` is a relative import, whose `module` may be None; it
            # names no absolute module and contributes nothing rather than raising.
            add(node.module)
    return mods


def except_handler_types(path, funcname):
    """The exception classes each ``except`` clause in ``funcname`` names.

    One tuple per handler, in source order: the dotted class names it catches, and
    the EMPTY tuple for a bare ``except:``. This is how a criterion states "``main``
    has a handler for exactly ``sqlite3.Error``", or "no handler anywhere is bare or
    names ``Exception``", as structure rather than as a grep a comment could flip in
    either direction.
    """
    func = _function(path, funcname)
    handlers = []
    for node in ast.walk(func):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if node.type is None:
            names = ()
        elif isinstance(node.type, ast.Tuple):
            names = tuple(
                _dotted(elt) or ast.unparse(elt) for elt in node.type.elts
            )
        else:
            names = (_dotted(node.type) or ast.unparse(node.type),)
        handlers.append((node.lineno, node.col_offset, names))
    return [names for _, _, names in sorted(handlers, key=lambda h: (h[0], h[1]))]


# --- tree enumeration and scope-attributed calls (D-44's census machinery) ---

# The project's own Python sources, relative to ``REPO``. Two shapes: single
# files at the repository root, and directories walked recursively. ``tests/``
# and ``scripts/`` are absent BY CONSTRUCTION rather than by an exclusion list --
# an allow-list cannot be defeated by a new directory nobody remembered to
# exclude, which is the failure mode D-44's census exists to prevent.
_SOURCE_FILES = ("cli.py", "prowl_guards.py", "prowl_beacons.py", "prowl_collectors.py")
_SOURCE_DIRS = ("engine", "backend")

_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

#: One call site: the dotted callee name, the name of its enclosing scope
#: (``MODULE_SCOPE`` at module level), and its source position.
CallSite = collections.namedtuple("CallSite", "name scope lineno col_offset")


def source_files():
    """Every Python source file this project owns, sorted, as absolute paths.

    ``cli.py``, ``prowl_guards.py``, ``prowl_beacons.py`` (Phase 07.1) and ``prowl_collectors.py`` (Phase 22) at the
    root, plus every ``*.py`` under
    ``engine/`` and ``backend/``, anchored on ``REPO`` and NEVER on the process
    working directory: several acceptance criteria in this phase run as a
    ``python -c`` one-liner from an arbitrary cwd, and a census whose membership
    depended on where it was invoked would silently shrink to nothing there.

    **A listed path that does not exist yet is not an error.** Phase 03 creates
    ``prowl_guards.py`` and the whole of ``backend/`` as it goes, so between plans
    this returns a smaller tree, and raising would make every earlier plan's suite
    red for a file a later plan owns. The distinction ``_function`` insists on --
    "found nothing" must differ from "found an empty result" -- is kept by the
    CONSUMER here rather than by this function: the result is never empty on any
    checkout of this repository (``cli.py`` and ``engine/`` have existed since
    Phase 01), so a caller asserts non-emptiness as its anti-vacuity guard before
    reading anything out of it. ``scoped_calls`` on a path that does not exist
    still raises ``FileNotFoundError``, because there a missing file IS the answer
    being asked for.

    ``tests/`` and ``scripts/`` are excluded: this enumerates the code under test,
    not the code doing the testing.
    """
    found = set()
    for name in _SOURCE_FILES:
        candidate = REPO / name
        if candidate.is_file():
            found.add(candidate)
    for dirname in _SOURCE_DIRS:
        directory = REPO / dirname
        if not directory.is_dir():
            continue
        found.update(p for p in directory.rglob("*.py") if p.is_file())
    return sorted(found)


def _annotated_args(args):
    """Every ``ast.arg`` of an argument list, in no particular order."""
    for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs):
        yield arg
    for arg in (args.vararg, args.kwarg):
        if arg is not None:
            yield arg


def scoped_calls(path):
    """Every call in ``path`` as a ``CallSite``, in SOURCE order.

    **Why ``<module>`` is a first-class scope, and not an edge case.** The ONLY
    call to ``ingest_session`` inside ``engine/ingest.py`` is at line 304, inside
    the ``if __name__ == "__main__":`` block -- which is MODULE scope, not a
    function body. That site is the engine's own direct entry point, and it is the
    one that still carries the open ``AR-2-11`` residual. A census that walked
    ``FunctionDef`` bodies would report zero callers in that file, so D-44's
    entry-point matrix would pass while being blind to the single entry point it
    most needs to see -- a gate invalidated by the same defect class it was built
    to catch. Reporting ``MODULE_SCOPE`` is therefore the point of this function,
    not a fallback within it.

    **The sort is mandatory, not tidy**, for the reason ``call_order`` states:
    ``ast.walk`` is breadth-first and its yield order is NOT source order, so an
    unsorted list would make every ordering criterion in this phase quietly
    meaningless. Ordering here is by ``(lineno, col_offset)``.

    **Scope is the nearest enclosing ``def`` / ``async def`` / ``class``**, by
    NAME. Three expressions are deliberately attributed to the ENCLOSING scope
    instead, because that is where Python evaluates them: a decorator, a parameter
    default, and an annotation. So a module-level ``@app.post("/ingest")`` is
    reported at ``<module>`` -- which is what a reader checking "where is this
    route registered" means, and what keeps a route decorator from being
    mis-attributed to the handler it decorates.

    A callee that is neither a plain ``Name`` nor a dotted ``Attribute`` chain --
    a call on a subscript, on a lambda, on another call -- is reported as ABSENT
    rather than guessed at, exactly as ``_dotted`` and ``called_names`` already
    do. It is better for a census to under-report a shape it cannot name than to
    invent a name that no later criterion could match against the source.

    **No text stripping is involved and none is needed.** ``ast`` cannot see a
    comment at all, and a docstring is an ``Expr``/``Constant`` holding no
    ``Call`` node, so a name that occurs only in prose is absent from this result
    for free -- the property ``call_order`` and ``called_names`` already have.
    ``code_only`` is NOT used here and must not be: it blanks each string token
    across its whole span INCLUDING the quotes, so ``x = "a"`` becomes ``x =``
    plus spaces, and the result does not parse. Measured on this tree,
    ``ast.parse(code_only('cli.py'))`` raises ``SyntaxError``.

    A ``path`` that does not exist raises ``FileNotFoundError`` rather than
    returning ``[]``: an empty list must mean "this file contains no call", never
    "this file is missing", or every census assertion over a renamed file would
    pass silently (``_function``'s recorded rule, applied to a module).
    """
    found = []

    def visit(node, scope):
        if isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name is not None:
                found.append(CallSite(name, scope, node.lineno, node.col_offset))
        if isinstance(node, _SCOPE_NODES):
            # Decorators, bases, defaults and annotations are evaluated by the
            # ENCLOSING scope, so they keep it; only the body opens a new one.
            for decorator in node.decorator_list:
                visit(decorator, scope)
            if isinstance(node, ast.ClassDef):
                for expr in (*node.bases, *node.keywords):
                    visit(expr, scope)
            else:
                defaults = [
                    *node.args.defaults,
                    *(d for d in node.args.kw_defaults if d is not None),
                ]
                for expr in defaults:
                    visit(expr, scope)
                for arg in _annotated_args(node.args):
                    if arg.annotation is not None:
                        visit(arg.annotation, scope)
                if node.returns is not None:
                    visit(node.returns, scope)
            for stmt in node.body:
                visit(stmt, node.name)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(_module(path), MODULE_SCOPE)
    return sorted(found, key=lambda c: (c.lineno, c.col_offset))


# --- SQL text as data (10.1-02) ----------------------------------------------

_SQL_HEAD = re.compile(
    r"\s*(select|with|insert|update|delete|replace|create|drop|alter|pragma)\b",
    re.IGNORECASE,
)


def sql_literals(path):
    """``(lineno, text)`` of every non-docstring string constant that is SQL.

    ``code_only`` blanks SQL text together with prose, so a criterion about what a SQL
    literal NAMES (a table, a column) cannot use it, and a raw grep over the file is
    satisfied or tripped by the docstrings that document the module. This helper
    returns the literals with the prose removed: a constant counts when its text begins,
    after leading whitespace, with a statement head (select, with, insert, update,
    delete, replace, create, drop, alter, pragma; whole word, any case). Docstrings are
    identified exactly as ``tests/test_backend_queries.py::_docstring_nodes`` does: the
    first-statement ``Expr`` ``Constant`` of a Module, ClassDef, FunctionDef or
    AsyncFunctionDef. Comments are not string constants and never appear.
    """
    tree = _module(path)
    scopes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, scopes) and node.body:
            first = node.body[0]
            if (
                ast.get_docstring(node, clean=False) is not None
                and isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
            ):
                docstrings.add(id(first.value))
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and _SQL_HEAD.match(node.value)
        ):
            found.append((node.lineno, node.value))
    return sorted(found)
