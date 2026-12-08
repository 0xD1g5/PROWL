"""D-44's entry-point x guard matrix: the census, the declared table, the cross product.

**Begun in plan 03-02 with the census MACHINERY; COMPLETED in plan 03-16 with the
declared entry-point table, the AST census that fails on an undeclared caller, the
cross-product behaviour rows and the per-call-site ordering criteria.** The first
third of this module (down to ``--- the declared entry-point table ---``) pins
``codescan.source_files`` and ``codescan.scoped_calls``; everything below it is the
matrix those two functions exist to make possible.

**Why this is a census and not a list.** A purely enumerative table of entry points is
the same SHAPE as the defect D-44 exists to prevent: it is correct on the day it is
written and silently incomplete on the day a fifth entry point is added. The census
below equates the DISCOVERED caller set with the DECLARED one in both directions, so a
fifth caller breaks the build until somebody declares it with its guard obligations.

**The trap this file exists to close (T-03-23).** The only call to
``ingest_session`` inside ``engine/ingest.py`` is at line 304, inside the
``if __name__ == "__main__":`` block -- which is MODULE scope, not a function
body. A census that walked ``FunctionDef`` bodies would report zero callers in
that file, so D-44's matrix would pass while being blind to the engine's own
direct entry point: the one that still carries the open ``AR-2-11`` residual.
That is the Phase 02 defect class -- a gate invalidated by the very thing it was
built to catch -- pointed at the gate itself. The measurement below asserts the
``<module>`` scope by exact string equality, and asserts a FUNCTION scope in the
same module, so a mutation that hardcodes either answer cannot satisfy both.

**Anti-vacuity, ahead of every emptiness-shaped claim.** The precedent is stated
three times in this suite (``test_cli_ingest.py:2403-2407``,
``test_readme_documents_the_cli.py:33-38``): an emptiness claim over an empty
derivation passes while measuring nothing. Every ``not in`` / ``== []`` / ``== 0``
assertion here is preceded by an assertion that the derivation it reads is
non-empty, with a message naming what would otherwise be vacuous.

No capture-derived value appears anywhere in this file.
"""

import ast
import collections
import itertools
import json
import pathlib
import sqlite3
import subprocess
import sys

import codescan
import pytest
from conftest import (
    build_capture_root,
    build_client,
    build_kismet_folder,
    build_synthetic_folder,
    run_prowl,
)

import backend
import cli
from backend import config, staging
from engine.ingest import session_key_for
from prowl_guards import GuardError, validate_folder, validate_session_name

# The engine's own direct entry point. ``engine/ingest.py`` is one of the four
# D-37 byte-identity pins, so this line number is a FROZEN fact about a frozen
# file, not a moving target: if it ever moves, a frozen-file hash in
# ``tests/test_engine_frozen.py`` goes red first and this line is revised
# consciously alongside it -- never nudged to match whatever the file now says.
ENGINE_ENTRY_POINT = "engine/ingest.py"
ENGINE_ENTRY_LINE = 304


def test_module_scope_is_a_first_class_scope_in_the_census():
    """``engine/ingest.py``'s line-304 ``ingest_session`` call is attributed to ``<module>``.

    Asserted by exact string equality against the literal, NOT against
    ``codescan.MODULE_SCOPE``. Comparing the constant to itself would be a
    tautology that a rename of the constant's value could never fail, and the
    whole point is that the reported scope is a stable, greppable token every
    later criterion in this phase can bind to.
    """
    calls = codescan.scoped_calls(ENGINE_ENTRY_POINT)
    # Anti-vacuity: an "exactly one record" claim over an empty census would be
    # satisfied by a scoped_calls that returned nothing at all for every file.
    assert calls, (
        f"codescan.scoped_calls found no call whatever in {ENGINE_ENTRY_POINT}:"
        " every assertion below would be measuring an empty derivation"
    )

    sites = [c for c in calls if c.name == "ingest_session"]
    assert len(sites) == 1, (
        f"expected exactly one ingest_session call site in {ENGINE_ENTRY_POINT},"
        f" found {[(c.scope, c.lineno) for c in sites]}."
        " Zero means the census is blind to module scope (T-03-23) and D-44's"
        " matrix would silently stop seeing the engine's own entry point"
    )

    site = sites[0]
    assert site.scope == "<module>", (
        f"the {ENGINE_ENTRY_POINT} ingest_session call at line {site.lineno} is"
        f" attributed to scope {site.scope!r}, not '<module>'. It sits inside"
        " `if __name__ == \"__main__\":`, which is module scope; a census that"
        " reports anything else there cannot see the one entry point carrying"
        " the open AR-2-11 residual"
    )
    assert site.lineno == ENGINE_ENTRY_LINE, (
        f"the ingest_session call site moved to line {site.lineno}."
        f" {ENGINE_ENTRY_POINT} is a D-37 byte-identity pin: revise this"
        " expectation consciously alongside the frozen-file hash, never to turn"
        " a red assertion green"
    )


def test_function_scope_attribution_is_not_a_blanket_module_answer():
    """``cli.py``'s ``engine.ingest_session`` call is attributed to ``cmd_ingest``.

    Deliberately in the SAME module as the ``<module>`` assertion above. A
    mutation that hardcodes one answer -- always ``<module>``, or always the
    enclosing file -- fails one of these two tests whichever way it goes. Only
    real enclosing-scope attribution satisfies both.

    No line number is pinned: ``cli.py`` is live code that later plans in this
    phase edit, and a pin there would be a maintenance tax that measures nothing
    this test is about.
    """
    calls = codescan.scoped_calls("cli.py")
    assert calls, (
        "codescan.scoped_calls found no call whatever in cli.py:"
        " the scope assertion below would be measuring an empty derivation"
    )

    sites = [c for c in calls if c.name == "engine.ingest_session"]
    assert len(sites) == 1, (
        f"expected exactly one engine.ingest_session call site in cli.py,"
        f" found {[(c.scope, c.lineno) for c in sites]}"
    )
    assert sites[0].scope == "cmd_ingest", (
        f"cli.py's engine.ingest_session call at line {sites[0].lineno} is"
        f" attributed to scope {sites[0].scope!r}, not 'cmd_ingest'."
        " Function-scope attribution has regressed, or '<module>' has become a"
        " blanket answer the trap test above would not catch on its own"
    )


def test_calls_are_returned_in_source_order():
    """``scoped_calls`` is sorted by ``(lineno, col_offset)``.

    The sort is mandatory rather than tidy, for the reason ``call_order``'s
    docstring records: ``ast.walk`` is breadth-first and its yield order is NOT
    source order, so an unsorted list would make every ordering criterion built
    on this census quietly meaningless -- passing or failing on tree shape
    instead of on statement sequence.
    """
    calls = codescan.scoped_calls("cli.py")
    # Anti-vacuity: a zero- or one-element list is sorted trivially, so the
    # claim below would hold over a census that had stopped finding anything.
    assert len(calls) > 1, (
        f"codescan.scoped_calls returned {len(calls)} call(s) for cli.py:"
        " a list of fewer than two elements is sorted trivially and the"
        " ordering claim below would measure nothing"
    )
    positions = [(c.lineno, c.col_offset) for c in calls]
    assert positions == sorted(positions), (
        "codescan.scoped_calls returned cli.py's call sites out of source order;"
        " ast.walk is breadth-first, so the (lineno, col_offset) sort is what"
        " makes this a source-order census at all"
    )


def test_source_files_enumerates_the_project_and_excludes_the_test_tree():
    """``source_files`` is non-empty, contains ``cli.py``, and holds no test helper.

    This is the anti-vacuity guard that every later emptiness-shaped census
    assertion in this phase depends on: a census over an empty file list reports
    no violation for the same reason a clean tree does, and the two are
    indistinguishable from the assertion's point of view.
    """
    files = codescan.source_files()
    assert files, (
        "codescan.source_files() enumerated nothing: every later census over"
        " this list would report zero violations for a tree it never read"
    )

    names = {p.name for p in files}
    assert "cli.py" in names, (
        f"codescan.source_files() does not include cli.py, only {sorted(names)}."
        " cli.py is the CLI entry point D-44's matrix is built around"
    )
    assert "ingest.py" in names, (
        f"codescan.source_files() does not include engine/ingest.py, only"
        f" {sorted(names)}; the engine surface would be outside every census"
    )

    excluded = sorted(
        str(p.relative_to(codescan.REPO))
        for p in files
        if "tests" in p.parts or "scripts" in p.parts
    )
    assert excluded == [], (
        f"codescan.source_files() reached the test or script tree: {excluded}."
        " It enumerates the code under test, never the code doing the testing"
    )


def test_a_callee_that_is_not_a_dotted_name_is_reported_as_absent():
    """A call on a call, a subscript or a lambda contributes no record.

    ``_dotted``'s recorded rule -- report as absent rather than guess -- applied
    to the census. Measured against ``cli.py``, whose tree really does contain
    such callees (``super().__init__(...)``, ``', '.join(...)``): the count of
    records returned equals the count of ``ast.Call`` nodes that DO have a dotted
    name, so nothing was invented for the ones that do not, and nothing that had
    a name was dropped.
    """
    tree = codescan._module("cli.py")
    all_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    nameless = [n for n in all_calls if codescan._dotted(n.func) is None]
    named = [n for n in all_calls if codescan._dotted(n.func) is not None]

    # Anti-vacuity: if cli.py ever stopped containing a non-name callee, the
    # equality below would hold for a census that guessed at every one of them.
    assert nameless, (
        "cli.py's tree contains no call on a non-name callee, so this test can"
        " no longer prove that such a callee is reported as absent rather than"
        " guessed at; point it at a file that does, or delete it consciously"
    )

    records = codescan.scoped_calls("cli.py")
    assert len(records) == len(named), (
        f"codescan.scoped_calls returned {len(records)} records for cli.py's"
        f" {len(named)} dotted-name calls ({len(nameless)} callees are not"
        " names). A larger count means a non-name callee was guessed at; a"
        " smaller one means a real call site was dropped from the census"
    )


def test_a_name_that_occurs_only_in_prose_is_absent_from_the_census():
    """A call name written only in a comment or a docstring is never a call site.

    T-03-24, asserted rather than argued. ``parser.error`` occurs in ``cli.py``
    three times -- once inside a docstring and twice inside comments -- and is
    called nowhere. ``ast`` cannot see a comment at all, and a docstring is an
    ``Expr``/``Constant`` holding no ``Call`` node, so the census gets this
    property for free from reading the tree. That is precisely why
    ``scoped_calls`` reads the AST and NOT ``code_only``, whose output does not
    parse, and why ``grep -v '^\\s*#'`` is forbidden here: it strips comments
    only and would still see the docstring occurrence.
    """
    source = (codescan.REPO / "cli.py").read_text(encoding="utf-8")
    prose_only = "parser.error"

    # Anti-vacuity, both directions. The name must really be in the file's prose,
    # or "absent from the census" is true of any string at all; and the census
    # must really have found calls, or it is absent from an empty list.
    assert prose_only in source, (
        f"{prose_only!r} no longer occurs in cli.py's prose, so its absence"
        " from the census below proves nothing about comments or docstrings"
    )
    assert codescan.count_code_occurrences("cli.py", prose_only) == 0, (
        f"{prose_only!r} now occurs in cli.py as CODE, so it is no longer a"
        " prose-only name and this test must be pointed at a different one"
    )
    names = {c.name for c in codescan.scoped_calls("cli.py")}
    assert names, (
        "codescan.scoped_calls found no call in cli.py: the absence claim below"
        " would hold over an empty set"
    )

    assert prose_only not in names, (
        f"codescan.scoped_calls reported {prose_only!r} as a call site in"
        " cli.py, where it occurs only in a docstring and two comments. The"
        " census is reading prose as code (T-03-24)"
    )


# --- the declared entry-point table (D-44) ----------------------------------

EP_CLI = "prowl-ingest"
EP_MODULE = "engine-module"
EP_FOLDER_ROUTE = "folder-route"
EP_UPLOAD_ROUTE = "upload-route"

ENTRY_POINTS = (EP_CLI, EP_MODULE, EP_FOLDER_ROUTE, EP_UPLOAD_ROUTE)
"""Every way a caller can reach ``engine.ingest_session`` in this project.

FOUR entry points, THREE call sites, and the mismatch is D-52 rather than a bug in
this table: both HTTP routes converge on ``backend.ingest_service`` by construction,
which is what makes "the upload route produces the same result as the folder route"
structural instead of a claim two code paths happen to share today. A census written
on a 1:1 assumption reads a CORRECT tree as a violation, which is why the mapping
below is many-to-one and is asserted as such.
"""

#: Which process kind an entry point is reached through. The cross product uses this
#: to decide what "agreement" means for a row: two process paths agree on an EXIT
#: CODE, two HTTP routes agree on a STATUS plus the echoed CLI tier (D-54's mapping
#: onto HTTP is non-injective, so a status cannot be inverted back into a tier).
KIND_PROCESS = "process"
KIND_HTTP = "http"

ENTRY_POINT_KIND = {
    EP_CLI: KIND_PROCESS,
    EP_MODULE: KIND_PROCESS,
    EP_FOLDER_ROUTE: KIND_HTTP,
    EP_UPLOAD_ROUTE: KIND_HTTP,
}

ENTRY_POINT_ENGINE_CALL_SITE = {
    EP_CLI: ("cli.py", "cmd_ingest"),
    EP_MODULE: ("engine/ingest.py", "<module>"),
    EP_FOLDER_ROUTE: ("backend/ingest_service.py", "ingest_confined_folder"),
    EP_UPLOAD_ROUTE: ("backend/ingest_service.py", "ingest_confined_folder"),
}
"""Entry point -> the ``(file, scope)`` where it reaches ``engine.ingest_session``.

``('engine/ingest.py', '<module>')`` is MODULE scope and that is not a curiosity: the
only ``ingest_session`` call in that file sits inside ``if __name__ == "__main__":``,
so a census walking ``FunctionDef`` bodies reports ZERO callers there. That is the one
entry point still carrying the open ``AR-2-11`` residual, so a matrix blind to it would
be invalidated by the same defect class it was built to catch (T-03-23).
"""

ROUTE_CONVERGENCE_CALL_SITE = ("backend/app.py", "post_ingest")
"""Where both HTTP entry points call the convergence function.

The census watches this name as well as ``ingest_session``, and the reason is the
realistic shape of a fifth entry point. Phase 04's routes and Phase 05's ``prowl
serve`` will not call the FROZEN engine directly -- D-52 exists precisely so they do
not. They will call ``backend.ingest_service.ingest_confined_folder``, and a census
watching only ``ingest_session`` would stay green while a new, unguarded HTTP surface
appeared above it. "The engine's ingest surface" therefore means both names.
"""

ENGINE_SURFACE_CALLERS = {
    "ingest_session": set(ENTRY_POINT_ENGINE_CALL_SITE.values()),
    "ingest_confined_folder": {ROUTE_CONVERGENCE_CALL_SITE},
}
"""The DECLARED caller set for each name in the engine's ingest surface.

Derived from the entry-point table for ``ingest_session`` rather than re-listed, so
the three call sites cannot drift from the four entry points that name them.
"""


# --- the three guard dimensions --------------------------------------------

DIM_FOLDER_OPERAND = "folder-glob-operand"
DIM_NAME_OPERAND = "session-name-operand"
DIM_CONFINEMENT = "capture-root-confinement"
DIM_IDENTITY = "identity-reconciliation"
DIM_COLLECTOR = "collector-detection"

DIMENSIONS = (
    DIM_FOLDER_OPERAND,
    DIM_NAME_OPERAND,
    DIM_CONFINEMENT,
    DIM_IDENTITY,
    DIM_COLLECTOR,
)
"""The guard dimensions every entry point must answer for.

**CAPTURE-ROOT CONFINEMENT is here, and its presence is the point of plan 03-16.**
An earlier draft of this matrix carried the two glob operands and identity only.
That has two consequences and both are the defect shape D-44 exists to close. A fifth
entry point added in Phase 04 or Phase 05 would be forced by the census to answer for
the globs and for identity but NOT for the newest guard in the phase -- the structural
gate would be blind to exactly the rule most likely to be missed. And the upload
route's confinement exemption, which is sound, would remain UNDECLARED, because the
dimension it is exempt from would not exist in the table. This phase's own rule is
that an exemption with no assertion behind it is how a residual becomes invisible.

Four names for three "dimensions" in the prose sense: both GLOB OPERANDS are separate
entries because they are separate guards with separate rules and separate dispositions
-- ``validate_folder`` deliberately permits ``/``, ``\\``, ``.`` and ``..`` while
``validate_session_name`` refuses all four -- and the upload route is EXEMPT from one
of them and LIVE on the other.

**COLLECTOR DETECTION is the fifth dimension (22-07, D-541 / D-545).** It is the
newest guard in the project and therefore the one a future entry point is most likely
to miss: a sixth way in that never calls ``prowl_collectors.detect`` would land an
empty v1.1-shaped phantom for a native Kismet capture. Putting it in the table forces
the census to make that entry point answer for it. The module entry point is the one
declared EXEMPT, with D-552's binding reason and an asserted consequence.
"""

DIMENSION_GUARD = {
    DIM_FOLDER_OPERAND: "prowl_guards.validate_folder",
    DIM_NAME_OPERAND: "prowl_guards.validate_session_name",
    DIM_CONFINEMENT: "backend.config.confine_to_capture_root",
    DIM_IDENTITY: "prowl_guards.reconcile_session_identity",
    DIM_COLLECTOR: "prowl_collectors.detect",
}
"""Dimension -> the fully qualified guard it names.

``confine_to_capture_root`` lives in ``backend/config.py`` and NOT in
``prowl_guards.py``: it cannot be evaluated without the capture root, the root is
``backend``-scoped configuration, and ``prowl_guards`` is the top-level module
``cli.py`` shares and must not be made to depend on ``backend``. It RAISES
``prowl_guards.GuardError``, and that single coupling must not be read as making the
definition site ambiguous.
"""

LIVE = "LIVE"
EXEMPT = "EXEMPT"

#: One cell of the matrix: the disposition, and -- for an exemption -- the BINDING
#: reason. A preference is not a reason; a reason names what would have to change for
#: the exemption to stop holding.
Disposition = collections.namedtuple("Disposition", "status reason")


def _live():
    return Disposition(LIVE, "")


GUARD_DISPOSITIONS = {
    # --- prowl ingest (the console script) ---------------------------------
    (EP_CLI, DIM_FOLDER_OPERAND): _live(),
    (EP_CLI, DIM_NAME_OPERAND): _live(),
    (EP_CLI, DIM_IDENTITY): _live(),
    (EP_CLI, DIM_COLLECTOR): _live(),
    (EP_CLI, DIM_CONFINEMENT): Disposition(
        EXEMPT,
        "D-43 scopes the capture root to the HTTP BOUNDARY. There is no capture root"
        " on the CLI at all -- `cli.py` neither reads $PROWL_CAPTURE_ROOT nor accepts"
        " a root flag -- and the operator owns the filesystem the command runs on, so"
        " confining an operator-typed path would refuse ordinary use while preventing"
        " nothing. DECLARED rather than omitted: a reader who finds confinement simply"
        " ABSENT for the CLI cannot tell a decision from an oversight, and that is the"
        " difference this row exists to record. It would stop holding the day `prowl"
        " serve` (Phase 05) makes the CLI process serve requests from a caller who is"
        " not the operator.",
    ),
    # --- python -m engine.ingest (the engine's own __main__) ---------------
    (EP_MODULE, DIM_FOLDER_OPERAND): _live(),
    (EP_MODULE, DIM_NAME_OPERAND): _live(),
    (EP_MODULE, DIM_CONFINEMENT): Disposition(
        EXEMPT,
        "D-43's own binding reason, identically: no capture root exists on this path"
        " either, and the operator owns the filesystem. Reaching one would mean"
        " importing `backend.config` from inside `engine/`, which inverts the"
        " dependency the whole project is built on (spec sections 4 and 6: `engine/`"
        " stays importable and runnable with no dependency on the wrapper) and would"
        " edit a file the four D-37 digests freeze byte for byte.",
    ),
    (EP_MODULE, DIM_IDENTITY): Disposition(
        EXEMPT,
        "AR-2-11 / OT-01-R, dispositioned ACCEPT, and this table is its fourth"
        " declaration site (02-SECURITY.md, `engine/ingest.py`'s __main__ comment,"
        " `backend/ingest_service.py`'s module docstring, here). Calling"
        " `reconcile_session_identity` needs `session_key_for`, which opens and parses"
        " a `.meta` off disk and then applies capture-data POLICY. D-41's exemption"
        " for this entry point covers the original script's ARGV PLUMBING only, and"
        " widening it to session-identity policy is a decision nobody has taken -- the"
        " residual is strictly narrower than OT-01 as found (both glob operands are"
        " closed at `:290` and `:298` by quick task 260927-qni) and carries no"
        " `--replace`, so no delete can follow it. The observable consequence is"
        " ASSERTED, not argued: see the exempt row below.",
    ),
    (EP_MODULE, DIM_COLLECTOR): Disposition(
        EXEMPT,
        "D-552, an operator-accepted MONITORED exception; the supported entry points"
        " are `prowl ingest`, the browser upload and PROWL.app, and no zero-runs"
        " warning is added. `python -m engine.ingest`'s __main__ lives in"
        " engine/ingest.py, a D-37-pinned file, and the engine may not import a root"
        " module (D-33), so it cannot call prowl_collectors.detect. The observable"
        " consequence (an empty v1.1-shaped phantom session at exit 0) is ASSERTED by"
        " the exempt row below and is exactly what `prowl doctor` (KIS-12, D-549)"
        " lists. It would stop holding the day the engine's __main__ is unpinned or"
        " removed.",
    ),
    # --- POST /ingest, the server-side folder branch -----------------------
    (EP_FOLDER_ROUTE, DIM_FOLDER_OPERAND): _live(),
    (EP_FOLDER_ROUTE, DIM_NAME_OPERAND): _live(),
    (EP_FOLDER_ROUTE, DIM_CONFINEMENT): _live(),
    (EP_FOLDER_ROUTE, DIM_IDENTITY): _live(),
    (EP_FOLDER_ROUTE, DIM_COLLECTOR): _live(),
    # --- POST /ingest, the upload branch -----------------------------------
    (EP_UPLOAD_ROUTE, DIM_NAME_OPERAND): _live(),
    (EP_UPLOAD_ROUTE, DIM_IDENTITY): _live(),
    (EP_UPLOAD_ROUTE, DIM_COLLECTOR): _live(),
    (EP_UPLOAD_ROUTE, DIM_CONFINEMENT): Disposition(
        EXEMPT,
        "EXEMPT BY CONSTRUCTION (D-50). The only path this route hands downstream is"
        " `<root>/.staging/<uuid4>/`, which the SERVER builds from its own configured"
        " root -- no caller-supplied path is ever confined, because none exists. The"
        " exemption's ASSERTION is 03-10's paired one,"
        " `tests/test_backend_staging.py::"
        "test_staging_is_inside_the_root_and_refused_to_the_folder_route`: the staged"
        " path resolves under `<root>/.staging` AND `confine_to_capture_root` REFUSES"
        " that same path to the folder route. The pairing is what makes the exemption"
        " safe rather than convenient -- staging inside the root is what lets"
        " confinement keep ONE unconditional signature with no bypass flag, and the"
        " refusal is what stops a caller naming another request's staging directory as"
        " a capture folder (T-03-04).",
    ),
    (EP_UPLOAD_ROUTE, DIM_FOLDER_OPERAND): Disposition(
        EXEMPT,
        "EXEMPT BY CONSTRUCTION: this route has NO folder operand at all. `folder` is"
        " MUTUALLY EXCLUSIVE with `files` (03-13), so a value supplied alongside an"
        " upload is refused by `backend.app.OPERAND_BOTH_SUPPLIED` before any glob"
        " operand exists, and the path the engine eventually globs is the"
        " server-constructed `<root>/.staging/<uuid4>/`. The route's own guard set is"
        " `validate_session_name` + `free_space_ok` + `stage_and_consume`. The"
        " exemption's ASSERTION is the same 03-10 test the confinement row cites, for"
        " the same reason: the globbed path is server-constructed. **This pair"
        " deliberately generates NO behavioural row** -- see NO_BEHAVIOUR_ROW for why"
        " one would be a FALSE GREEN.",
    ),
}
"""Every (entry point, dimension) PAIR, each LIVE or EXEMPT-with-a-binding-reason.

Neither a dimension nor a PAIR may be absent. A dimension the matrix does not know
about is a guard a fifth entry point will never be asked to answer for; a pair the
table omits is a row the generator either drops silently or invents with no
disposition to check it against. The key set is asserted EQUAL to the full cross
product below, so neither can happen by accident.

Read alongside ``NO_BEHAVIOUR_ROW``: a declared disposition is not the same claim as a
generated behaviour row, and exactly one pair has the first without the second.
"""

NO_BEHAVIOUR_ROW = {
    (EP_UPLOAD_ROUTE, DIM_FOLDER_OPERAND): (
        "A behavioural row here would be a FALSE GREEN, which at the phase's central"
        " structural gate is worse than an absent row because it READS as coverage."
        " There is no folder operand to feed this route: supply one alongside an"
        " upload and `backend.app`'s mutual-exclusion check refuses it with"
        " OPERAND_BOTH_SUPPLIED -- a 4xx from a COMPLETELY DIFFERENT guard, and one"
        " whose echoed tier is still `cli.EXIT_USAGE`, so the parity arm would agree"
        " too. A row asserting `4xx and tier == EXIT_USAGE` would therefore pass"
        " whether or not `validate_folder` existed anywhere in this project. The"
        " disposition is STRUCTURAL instead: the pair is declared EXEMPT BY"
        " CONSTRUCTION, the key-set equality proves it was not dropped, and the"
        " evidence is 03-10's server-constructed-staging assertion cited by test name."
        " Do not 'fix' this gap by adding a row."
    ),
}
"""Declared-but-unrun pairs, each with the reason a behavioural row would prove nothing.

This mapping is the ONLY sanctioned way for a declared pair to have no generated row,
every key must be declared EXEMPT, and both facts are asserted below -- so the escape
hatch cannot quietly become the norm.
"""


# --- the AST census: an undeclared caller fails the build -------------------


def _tail(dotted):
    """The LAST component of a dotted call name.

    Matching on the tail rather than on the whole dotted string is deliberate, and the
    reason was measured in 03-04: an AST criterion written against one spelling stayed
    GREEN because the mutation somebody would actually ship used a different one. All
    three spellings of the same call must count here --
    ``engine.ingest_session(...)`` after ``import engine``,
    ``ingest.ingest_session(...)`` after ``from engine import ingest``, and a bare
    ``ingest_session(...)`` after ``from engine.ingest import ingest_session`` -- or
    the census would be evaded by an import style rather than by a decision.
    """
    return dotted.rsplit(".", 1)[-1]


def _census(surface_name):
    """Every ``(relative file, scope)`` in this project that CALLS ``surface_name``.

    Walks ``codescan.source_files()``, which is an allow-list of the project's own
    Python by construction -- the test tree is outside it, so this census cannot be
    satisfied or tripped by a test that mentions the name.

    The AST is the only reader. A substring scan was retired in 02-12 for being wrong
    in BOTH directions: it missed four real sinks (all four verified as passing it) and
    could be turned RED by a comment that merely NAMED a forbidden construct.
    """
    found = set()
    for path in codescan.source_files():
        rel = str(path.relative_to(codescan.REPO))
        for call in codescan.scoped_calls(path):
            if _tail(call.name) == surface_name:
                found.add((rel, call.scope))
    return found


def _census_failure(surface_name, undeclared, vanished):
    """The census's failure message: WHO offended, and WHAT to do about it.

    A census whose message only says "sets differ" is a gate that gets silenced rather
    than answered, so the two directions are reported separately and each carries its
    own remedy.
    """
    lines = [
        (
            f"the AST census of callers of {surface_name!r} disagrees with the"
            " declared entry-point table (D-44)."
        )
    ]
    if undeclared:
        lines.append(
            f"  UNDECLARED CALLER(S): {sorted(undeclared)}."
            " A new way to reach the engine's ingest surface exists and no row in"
            " GUARD_DISPOSITIONS says what guards it owes. Declare the entry point in"
            " ENTRY_POINTS, map it in ENTRY_POINT_ENGINE_CALL_SITE and"
            " ENTRY_POINT_KIND, and give it a disposition for EVERY dimension in"
            " DIMENSIONS -- LIVE, or EXEMPT with a binding reason and an assertion of"
            " the exemption's observable consequence. Do NOT add the call site here"
            " alone: that would record the caller while leaving it unguarded, which is"
            " the CR-01 shape this matrix exists to close."
        )
    if vanished:
        lines.append(
            f"  DECLARED BUT ABSENT: {sorted(vanished)}."
            " A call site this table promises exists is gone -- renamed, moved, or"
            " deleted. Every criterion written against it is now passing over an empty"
            " derivation. Update the table CONSCIOUSLY to the site's new home, or"
            " remove the entry point and its dispositions together."
        )
    return "\n".join(lines)


@pytest.mark.parametrize("surface_name", sorted(ENGINE_SURFACE_CALLERS))
def test_the_census_equals_the_declared_call_sites(surface_name):
    """Every caller of the engine's ingest surface is DECLARED, and vice versa.

    **Both directions, and the second one is not symmetry for its own sake.** An
    UNDECLARED caller is the fifth entry point D-44 exists to catch. A DECLARED caller
    that has VANISHED is the quieter failure: every ordering criterion and every
    behaviour row written against that site would then be measuring a derivation that
    no longer exists, and would pass.

    The surface is TWO names. ``ingest_session`` is the frozen engine itself;
    ``ingest_confined_folder`` is D-52's convergence function, and it is watched
    because that is what a fifth entry point will realistically call -- Phase 04's
    routes and Phase 05's ``prowl serve`` have no business calling the frozen engine
    directly, so a census watching only the engine name would stay green while a new
    unguarded HTTP surface appeared above it.
    """
    declared = ENGINE_SURFACE_CALLERS[surface_name]

    # Anti-vacuity, first and always: an emptiness-shaped claim over an empty
    # derivation passes while measuring nothing (test_cli_ingest.py:2403-2407).
    files = codescan.source_files()
    assert files, (
        "codescan.source_files() enumerated nothing, so the census below would find"
        " no caller for a tree it never read and would agree with an empty table"
    )
    found = _census(surface_name)
    assert found, (
        f"the census found NO caller of {surface_name!r} anywhere in"
        f" {len(files)} project source file(s). Either the name has been renamed --"
        " in which case this table names a surface that no longer exists -- or the"
        " census has stopped reading the tree, and every equality below would be"
        " comparing two empty sets"
    )

    undeclared = found - declared
    vanished = declared - found
    assert not undeclared, _census_failure(surface_name, undeclared, set())
    assert not vanished, _census_failure(surface_name, set(), vanished)
    assert found == declared, _census_failure(surface_name, undeclared, vanished)


def test_the_module_scope_call_site_is_in_the_census():
    """``('engine/ingest.py', '<module>')`` is in the census, asserted by name.

    Its own explicit claim, NOT left implied by the set equality above. The trap
    (T-03-23) is that a census blind to module scope looks IDENTICAL to a correct one
    from the outside: it reports zero callers in ``engine/ingest.py`` and, if the table
    were written from what the census found, the equality would hold. Naming the pair
    is what makes the two distinguishable.

    This is the entry point still carrying the open ``AR-2-11`` residual, so it is the
    single site the matrix most needs to see.
    """
    found = _census("ingest_session")
    assert found, (
        "the census found no ingest_session caller at all; the membership claim"
        " below would be false for a reason that has nothing to do with module scope"
    )
    assert (ENGINE_ENTRY_POINT, "<module>") in found, (
        f"the census does not contain ('{ENGINE_ENTRY_POINT}', '<module>'). Its"
        f" records for that file are"
        f" {sorted(s for f, s in found if f == ENGINE_ENTRY_POINT)}."
        " The only ingest_session call in that file is at line"
        f" {ENGINE_ENTRY_LINE}, inside `if __name__ == \"__main__\":`, which is MODULE"
        " scope -- a census restricted to FunctionDef bodies returns nothing there and"
        " D-44's matrix would pass while blind to the engine's own direct entry point"
        " (T-03-23)"
    )


def test_the_upload_route_still_calls_free_space_ok():
    """``limits.free_space_ok`` is CALLED from the upload branch, before staging.

    **A call-presence census row, and it is the only arm in this phase that can catch
    this loss.** 03-14 measured it precisely: deleting the ``free_space_ok`` CALL while
    leaving ``require_free_space`` in place turned NOTHING red -- 28 tests passed
    against a route that no longer checked disk space. Deleting the whole precheck DOES
    go red and shows real harm (the request proceeds onto a filesystem with one byte
    free and returns 200 tier 1 with a session row landed), but the PARTIAL deletion --
    exactly what a careless refactor produces -- is invisible to every behavioural test
    in the phase.

    It is deliberately a call-presence row and NOT a fourth matrix dimension. Free
    space is not a rule about a caller-supplied operand, so its exemptions at the three
    non-uploading entry points would have no observable consequence to assert, and the
    matrix's central gate would gain three rows asserting nothing. That is the failure
    shape NO_BEHAVIOUR_ROW exists to name.
    """
    order = codescan.call_order(*ROUTE_CONVERGENCE_CALL_SITE)
    assert order, (
        f"codescan.call_order found no call at all in"
        f" {ROUTE_CONVERGENCE_CALL_SITE}: every index claim below would be made over"
        " an empty list"
    )
    tails = [_tail(name) for name in order]
    assert "free_space_ok" in tails, (
        f"backend/app.py::post_ingest no longer CALLS free_space_ok; its calls are"
        f" {order}. `require_free_space` being defined is not the same claim: 03-14"
        " measured that deleting this call alone leaves 28 tests green while the"
        " route stops checking disk space entirely, and this assertion is the only"
        " thing in the phase that observes it"
    )
    assert "stage_and_consume" in tails, (
        f"backend/app.py::post_ingest no longer calls stage_and_consume; its calls"
        f" are {order}. The ordering claim below would be vacuous, and the upload"
        " route's declared guard set (validate_session_name + free_space_ok +"
        " stage_and_consume) would be wrong"
    )
    assert tails.index("free_space_ok") < tails.index("stage_and_consume"), (
        "free_space_ok is called AFTER stage_and_consume in"
        f" backend/app.py::post_ingest: {order}. The precheck must run before a single"
        " byte is staged, or it is a report about a disk that has already been filled"
    )


def test_backend_resolves_inside_the_repository():
    """``import backend`` reaches the repository, not a shadowing site-packages copy.

    T-03-20, re-asserted here because this file is the phase's structural gate: every
    AST criterion in it reads files off disk by relative path while the behaviour rows
    below import and run the real modules, and if those are two different trees then
    each arm is green about something the other never measured.
    """
    resolved = pathlib.Path(backend.__file__).resolve()
    assert resolved.is_relative_to(codescan.REPO), (
        f"backend resolves to {resolved}, outside the repository"
        f" ({codescan.REPO}). An installed copy is shadowing the working tree, so"
        " every structural criterion here is reading one module while every"
        " behaviour row exercises another"
    )


# --- the declared table's own invariants ------------------------------------


def test_every_entry_point_x_dimension_pair_carries_a_disposition():
    """``GUARD_DISPOSITIONS``' key set EQUALS the full cross product. Twelve pairs.

    Asserted as a SET EQUALITY rather than verified by reading, because reading is
    exactly what fails the day a fifth entry point or a fourth guard is added. A
    MISSING pair is a row the generator drops silently; an EXTRA pair is a disposition
    for something no entry point owns, which reads as coverage and is not.
    """
    expected = set(itertools.product(ENTRY_POINTS, DIMENSIONS))
    assert expected, (
        "the cross product of ENTRY_POINTS x DIMENSIONS is empty, so the equality"
        " below would hold over two empty sets"
    )
    actual = set(GUARD_DISPOSITIONS)
    assert actual == expected, (
        f"GUARD_DISPOSITIONS is not the full cross product."
        f" MISSING: {sorted(expected - actual)}."
        f" UNEXPECTED: {sorted(actual - expected)}."
        " Every entry point must answer for every guard this phase introduces --"
        " LIVE, or EXEMPT with a binding reason. A pair with no disposition is a"
        " guard a future entry point will never be asked about"
    )


def test_the_declared_dimensions_include_capture_root_confinement():
    """Confinement (D-43) is a DIMENSION, not only a 03-14 behaviour test.

    Named explicitly rather than left to the cross-product equality, for the same
    reason the module-scope call site is named explicitly: a table that had quietly
    lost the newest guard in the phase would satisfy every equality written over
    itself. What the dimension buys is STRUCTURAL DURABILITY -- a fifth entry point
    inherits a confinement row automatically -- and the guard it names must be the one
    ``backend/config.py`` actually defines.
    """
    assert DIM_CONFINEMENT in DIMENSIONS, (
        "capture-root confinement is no longer a declared guard dimension. A fifth"
        " entry point added in Phase 04 or Phase 05 would then be forced to answer"
        " for the globs and for identity but NOT for the newest guard in the phase"
        " (T-03-61)"
    )
    assert (
        DIMENSION_GUARD[DIM_CONFINEMENT] == "backend.config.confine_to_capture_root"
    ), (
        "the confinement dimension names"
        f" {DIMENSION_GUARD[DIM_CONFINEMENT]!r}. The guard is defined in"
        " backend/config.py -- it needs the capture root, which is backend-scoped"
        " configuration -- and prowl_guards.py supplies only the GuardError it raises"
    )
    assert callable(config.confine_to_capture_root), (
        "backend.config.confine_to_capture_root is not callable, so the dimension"
        " names a guard that does not exist"
    )


def test_every_exemption_states_a_binding_reason():
    """No ``EXEMPT`` cell is silent, and every status is one of the two declared ones.

    An exemption with no assertion behind it is how a residual becomes invisible --
    the Phase 02 failure this whole matrix answers. The floor here is deliberately
    crude (a reason exists, and it is long enough to be a reason rather than a word),
    because the SUBSTANCE of each reason is checked by a human reading the table while
    its PRESENCE must be checked by something that cannot forget.
    """
    for pair, disposition in sorted(GUARD_DISPOSITIONS.items()):
        assert disposition.status in (LIVE, EXEMPT), (
            f"{pair} carries status {disposition.status!r}, which is neither LIVE nor"
            " EXEMPT. A third status would be a disposition nothing in the generator"
            " knows how to check"
        )
        if disposition.status == EXEMPT:
            assert len(disposition.reason) > 80, (
                f"{pair} is EXEMPT with reason {disposition.reason!r}, which is too"
                " short to be a binding reason. A binding reason names what would have"
                " to change for the exemption to stop holding; a preference does not"
            )
        else:
            assert disposition.reason == "", (
                f"{pair} is LIVE but carries a reason ({disposition.reason!r}). Only"
                " an exemption needs one, and a LIVE cell with prose attached reads"
                " like a half-declared exemption"
            )


def test_the_exempt_rows_that_run_no_behaviour_row_are_declared_as_such():
    """``NO_BEHAVIOUR_ROW`` is the only escape from a generated row, and it is bounded.

    Two properties, and both matter. Every key must be a pair that is actually
    declared EXEMPT -- a LIVE guard may never opt out of being measured. And every key
    must carry the reason a behavioural row would prove NOTHING, so a later reader who
    finds the gap does not close it by adding a false green.
    """
    assert NO_BEHAVIOUR_ROW, (
        "NO_BEHAVIOUR_ROW is empty, so the claims below hold over nothing. If the"
        " upload x folder-operand pair has genuinely gained a meaningful behavioural"
        " row, delete this test consciously rather than letting it pass vacuously"
    )
    for pair, reason in sorted(NO_BEHAVIOUR_ROW.items()):
        assert pair in GUARD_DISPOSITIONS, (
            f"{pair} is excused from a behavioural row but is not in the declared"
            " table at all, so nothing records what guards it owes"
        )
        assert GUARD_DISPOSITIONS[pair].status == EXEMPT, (
            f"{pair} is declared {GUARD_DISPOSITIONS[pair].status} yet runs no"
            " behavioural row. A LIVE guard that is never exercised at an entry point"
            " is precisely the CR-01 shape: a rule that exists while nothing fails if"
            " its call is deleted"
        )
        assert "FALSE GREEN" in reason, (
            f"{pair}'s exclusion reason does not say what a behavioural row would"
            " actually prove. State it plainly, or a later reader will 'fix' the gap"
            " by adding a row that passes on a refusal from an unrelated guard"
        )


# --- the cross product: every entry point x every guard ---------------------

FOREIGN_SESSION_ID = "foreign-20260101-000000"
"""A session identity belonging to no session this test ever creates.

Written here rather than taken from a fixture: it is the operand of the identity
dimension, and no capture-derived value appears in this file.
"""

GUARD_VALUES = {
    DIM_FOLDER_OPERAND: ("bracket-literal", "capture[0]"),
    DIM_NAME_OPERAND: ("bracket-literal", "probe[0]"),
    DIM_CONFINEMENT: ("out-of-root", "outside-the-root"),
    DIM_IDENTITY: ("foreign-session-id", FOREIGN_SESSION_ID),
    DIM_COLLECTOR: ("native-kismet", "kis"),
}
"""One declared operand VALUE per dimension, as ``(value id, value)``.

* ``folder`` -- a directory whose LITERAL name holds ``[``, created beside a populated
  ``capture0``. That is OT-01's shape rather than a decorative metacharacter: if the
  guard were absent, ``glob`` would resolve ``capture[0]`` to the sibling and ingest
  ANOTHER directory's bytes under the requested identity.
* ``name`` -- the other operand of the same six discovery globs. A ``name`` is not a
  path, so ``validate_session_name`` also refuses ``/``, ``\\`` and ``..`` while
  ``validate_folder`` must permit all three; the classes are deliberately different,
  which is why the two operands are separate dimensions here.
* ``confinement`` -- the NAME of a directory created OUTSIDE the configured capture
  root. The operand is a path the row constructs, because "outside the root" is a
  relation and not a literal.
* ``identity`` -- a ``session_id`` written into the folder's own ``.meta`` that belongs
  to no session under test.
* ``collector`` -- a tiny synthetic Kismet folder (db v9, tool=kismet, manifest) built
  by ``build_kismet_folder(..., tool="airodump")``, which ``detect`` still refuses (``tool_disagrees``: a real Kismet capture now ingests, so a refused folder must be refused for another reason).

**One value EXCLUDED, with its measured reason: the EMPTY name.** The module path
refuses it (exit 2) and ``prowl ingest`` ACCEPTS it (exit 0), because ``name`` is a
mandatory third positional there while ``--name`` is an optional flag that
``cli.py``'s ``args.name if args.name else derive_name(args.folder)`` reads as ABSENT
-- it derives the name from the folder's ``.meta`` and ingests. That is a difference
between a positional and a flag, not a difference in the validation RULE, so parity is
not claimed for it and it is pinned module-side only by
``test_guardrails.py::test_module_empty_name_operand_is_refused``. Measured, not
predicted: module 2, console script 0. This is the same shape of exclusion
``MODULE_OPERAND_REFUSALS`` and ``GATE_DISABLING`` each had to make.
"""

DIMENSION_OPERAND = {
    DIM_FOLDER_OPERAND: "folder",
    DIM_NAME_OPERAND: "name",
    DIM_CONFINEMENT: "folder",
    DIM_IDENTITY: "session_id",
    DIM_COLLECTOR: "collector",
}
"""Dimension -> the operand token its refusal must NAME.

**``folder`` appears twice, and that collision is exactly why every row below carries
an isolating setup.** ``validate_folder`` and ``confine_to_capture_root`` refuse the
same field for different reasons, both raise ``GuardError(operand='folder')``, and both
messages open with the words "capture folder". 03-14 measured the consequence: its
``folder-glob`` row had to create the bracketed directory INSIDE the capture root on
purpose, because with the directory outside it the 400 arrived from CONFINEMENT and
the row passed green while measuring the wrong guard. Each row below therefore asserts,
BEFORE it acts, that every other guard capable of refusing its operand accepts it.
"""

OBLIGATION_NOTHING_LANDED = "nothing-landed"
OBLIGATION_ROWS_LAND = "rows-land"
OBLIGATION_CITED_ASSERTION = "cited-assertion"

EXEMPT_OBLIGATION = {
    (EP_CLI, DIM_CONFINEMENT): OBLIGATION_ROWS_LAND,
    (EP_MODULE, DIM_CONFINEMENT): OBLIGATION_ROWS_LAND,
    (EP_MODULE, DIM_IDENTITY): OBLIGATION_ROWS_LAND,
    (EP_UPLOAD_ROUTE, DIM_CONFINEMENT): OBLIGATION_CITED_ASSERTION,
    (EP_MODULE, DIM_COLLECTOR): OBLIGATION_ROWS_LAND,
}
"""Which observable consequence each EXEMPT row asserts, named in its ``id``.

**The nothing-landed rule is scoped to LIVE rows, and the scoping is the point**
(T-03-66). An EXEMPT confinement row on a process path asserts the exemption's own
consequence -- that an out-of-root folder ingests SUCCESSFULLY -- so rows DO land
there. A blanket "every row asserts nothing landed" would make those rows assert two
contradictory things and go RED against a correct tree, which trains a reader to
ignore the matrix. Scoping it does NOT leave an exempt row free of both obligations:
every EXEMPT pair that generates a row appears here, and that is asserted.
"""

CITED_STAGING_ASSERTION = (
    "tests/test_backend_staging.py",
    "test_staging_is_inside_the_root_and_refused_to_the_folder_route",
)
"""03-10's paired assertion, cited BY NAME as the upload route's exemption evidence.

Both of the upload route's by-construction exemptions -- confinement and the folder
glob operand -- rest on one fact: the path handed downstream is SERVER-CONSTRUCTED
inside the capture root, and is REFUSED to the folder route. That fact is asserted
there, not here, and citing it by name is what makes the exemption point at a real
assertion rather than at a paragraph. If the test is renamed or deleted, the citation
goes red rather than rotting into a reference to nothing.
"""


NOTHING_WRITTEN = "nothing was written to the database"
"""The sentence every collector refusal carries (D-542): the caller's reassurance."""


def _session_count(db):
    """``session`` rows in ``db``; ``0`` for a database the engine never created.

    A missing file IS zero rows and the zero is not vacuous: every guard below refuses
    before ``engine.ingest_session`` runs, and ``ingest_session`` is what applies
    ``schema.sql``, so on a refusal the file is never created at all. The table is
    looked up in ``sqlite_master`` rather than assumed, so a database that exists
    without a schema also reports zero instead of raising an ``OperationalError`` a
    reader might mistake for a swallowed query.
    """
    path = pathlib.Path(db)
    if not path.exists():
        return 0
    con = sqlite3.connect(path)
    try:
        present = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='session'"
        ).fetchone()
        if not present:
            return 0
        return con.execute("SELECT COUNT(*) FROM session").fetchone()[0]
    finally:
        con.close()


def _session_keys(db):
    """Every ``(session_key, name)`` pair in ``db``, or ``[]`` when there is no table."""
    if _session_count(db) == 0:
        return []
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT session_key, name FROM session").fetchall()
    finally:
        con.close()


def _module_ingest(db, folder, name, cwd):
    """``python -m engine.ingest <db> <folder> <name>`` as a subprocess.

    An argv LIST with no shell (T-01-16 / AR-07): a folder path carrying ``[`` has no
    quoting boundary to cross, so the metacharacter reaches the module as the literal
    operand byte the guard is about and not as something a shell already expanded.
    """
    return subprocess.run(
        [sys.executable, "-m", "engine.ingest", str(db), str(folder), str(name)],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _declare_foreign_identity(folder, name):
    """Rewrite ``folder``'s ``.meta`` so it declares ``FOREIGN_SESSION_ID``.

    This is CR-04's shape: ``session_key_for`` returns whatever follows
    ``session_id=`` in the folder's own ``.meta``, and that value becomes
    ``session.session_key`` -- capture data deciding an identity that was never
    compared to the operator's intent.
    """
    meta = next(pathlib.Path(folder).glob(f"{name}-*.meta"))
    rewritten = [
        f"session_id={FOREIGN_SESSION_ID}" if line.startswith("session_id=") else line
        for line in meta.read_text(encoding="utf-8").splitlines()
    ]
    meta.write_text("\n".join(rewritten) + "\n", encoding="utf-8")
    assert session_key_for(str(folder), name) == FOREIGN_SESSION_ID, (
        "the rewritten .meta does not declare the foreign session_id, so every"
        " identity row below would be measuring a folder whose identity is already"
        " consistent and would prove nothing about reconcile_session_identity"
    )


def _workspace(tmp_path, tag):
    """A fresh subdirectory of this test's ``tmp_path``, for one entry point's run.

    **Every row that MUTATES gets its own workspace and its own database, and that is
    not tidiness** (T-03-66). The two process-path confinement exemptions both ingest a
    synthetic folder built to the same name, so they derive the same ``session_key``;
    a shared database would fail the second on ``schema.sql``'s ``session_key`` UNIQUE
    constraint -- a collision with nothing to do with confinement that would read as a
    confinement failure. This is the recorded builder-versus-fixture rule: a test that
    mutates calls the builder with its own ``tmp_path``.
    """
    work = pathlib.Path(tmp_path) / tag
    work.mkdir(parents=True, exist_ok=True)
    return work


def _process_operands(dimension, work):
    """Build the on-disk operands one process entry point needs. ``(folder, name)``."""
    if dimension == DIM_FOLDER_OPERAND:
        # The populated sibling the bracket pattern would resolve TO if the guard
        # were absent -- the harm, not a decorative metacharacter.
        build_synthetic_folder(work / "capture0", name="capture0")
        literal = work / GUARD_VALUES[DIM_FOLDER_OPERAND][1]
        literal.mkdir(exist_ok=True)
        return str(literal), "capture0"
    if dimension == DIM_NAME_OPERAND:
        folder = build_synthetic_folder(work / "probe", name="probe")
        return str(folder), GUARD_VALUES[DIM_NAME_OPERAND][1]
    if dimension == DIM_IDENTITY:
        folder = build_synthetic_folder(work / "probe", name="probe")
        _declare_foreign_identity(folder, "probe")
        return str(folder), "probe"
    if dimension == DIM_COLLECTOR:
        name = GUARD_VALUES[DIM_COLLECTOR][1]
        folder = build_kismet_folder(work / name, name, tool="airodump")
        # Isolation: every OTHER guard accepts this folder, so the refusal that
        # arrives is collector detection's and not an operand guard's.
        validate_folder(str(folder))
        validate_session_name(name)
        cli.check_increment_spellings(str(folder), name)
        return str(folder), name
    raise AssertionError(
        f"no process operand builder for dimension {dimension!r}; a dimension was"
        " added to DIMENSIONS and this generator was not taught how to feed it, so"
        " its rows would be invented rather than measured"
    )


def _run_process_entry_point(entry_point, folder, name, work):
    """Invoke one process entry point and return ``{'code', 'db'}``."""
    db = work / f"{entry_point}.db"
    if entry_point == EP_CLI:
        result = run_prowl(
            "ingest", folder, "--db", db, "--name", name, cwd=work
        )
        return {"code": result["returncode"], "db": db, "detail": result["stderr"]}
    if entry_point == EP_MODULE:
        proc = _module_ingest(db, folder, name, cwd=work)
        return {"code": proc.returncode, "db": db, "detail": proc.stderr}
    raise AssertionError(
        f"{entry_point!r} has no process runner. Every entry point declared with kind"
        f" {KIND_PROCESS!r} must have one, or its generated rows would silently not run"
    )


def _run_http_entry_point(entry_point, dimension, work):
    """Invoke one HTTP entry point and return ``{'status', 'tier', 'operand', 'db'}``.

    Each row's setup asserts that every OTHER guard able to refuse its operand ACCEPTS
    it first, so the refusal that arrives is the one the row names. Without that,
    ``validate_folder`` and ``confine_to_capture_root`` are indistinguishable by status
    and by operand alike (03-14's measured ``folder-glob`` finding).
    """
    with build_client(work) as client:
        root = pathlib.Path(client.app.state.capture_root)
        db = client.app.state.db_path
        data = {}
        files = None

        if dimension == DIM_FOLDER_OPERAND:
            globbed = root / GUARD_VALUES[DIM_FOLDER_OPERAND][1]
            globbed.mkdir(exist_ok=True)
            # Isolation: confinement must ACCEPT this path, or the 400 below would be
            # the confinement refusal wearing the same operand and the same opening
            # words, and the row would be green while measuring the wrong guard.
            assert config.confine_to_capture_root(str(globbed), str(root)), (
                "confinement refused the bracketed folder, so the refusal this row"
                " measures would not be validate_folder's"
            )
            data = {"name": "capture0", "folder": str(globbed)}
        elif dimension == DIM_NAME_OPERAND:
            folder = root / "ordinary"
            folder.mkdir(exist_ok=True)
            assert config.confine_to_capture_root(str(folder), str(root))
            validate_folder(str(folder))  # isolation: the folder operand is clean
            data = {"name": GUARD_VALUES[DIM_NAME_OPERAND][1]}
            if entry_point == EP_FOLDER_ROUTE:
                data["folder"] = str(folder)
            else:
                files = [("files", ("probe-01.cap", b"probe", "application/octet-stream"))]
        elif dimension == DIM_CONFINEMENT:
            outside = work / GUARD_VALUES[DIM_CONFINEMENT][1]
            outside.mkdir(parents=True, exist_ok=True)
            # Isolation: the glob guard must ACCEPT this path, so the only rule left
            # that can refuse it is confinement.
            validate_folder(str(outside))
            data = {"name": "probe", "folder": str(outside)}
        elif dimension == DIM_IDENTITY:
            if entry_point == EP_FOLDER_ROUTE:
                folder = build_synthetic_folder(root / "probe", name="probe")
                _declare_foreign_identity(folder, "probe")
                validate_folder(str(folder))  # isolation
                assert config.confine_to_capture_root(str(folder), str(root))
                data = {"name": "probe", "folder": str(folder)}
            else:
                # An uploaded `.meta` declaring a foreign identity. The staged path is
                # server-constructed, so confinement and validate_folder are not in
                # play at all here -- which is exactly the pair of exemptions the
                # table declares for this route.
                data = {"name": "probe"}
                files = [
                    (
                        "files",
                        (
                            "probe-20260101-000000.meta",
                            f"session_id={FOREIGN_SESSION_ID}\n".encode(),
                            "application/octet-stream",
                        ),
                    )
                ]
        elif dimension == DIM_COLLECTOR:
            name = GUARD_VALUES[DIM_COLLECTOR][1]
            if entry_point == EP_FOLDER_ROUTE:
                folder = build_kismet_folder(root / name, name, tool="airodump")
                validate_folder(str(folder))  # isolation
                assert config.confine_to_capture_root(str(folder), str(root))
                data = {"name": name, "folder": str(folder)}
            else:
                folder = build_kismet_folder(work / "kis-src", name, tool="airodump")
                validate_folder(str(folder))  # isolation
                cli.check_increment_spellings(str(folder), name)
                files = []
                for part in sorted(folder.iterdir()):
                    # Staging's own allowlist accepts every part, so the 400 is
                    # detect's and not the upload filename guard's.
                    staging._require_allowed(part.name, name)
                    files.append(
                        ("files", (part.name, part.read_bytes(), "application/octet-stream"))
                    )
                data = {"name": name}
            validate_session_name(name)  # isolation
        else:
            raise AssertionError(
                f"no HTTP operand builder for dimension {dimension!r}; a dimension was"
                " added and this generator was not taught how to feed it"
            )

        response = client.post("/ingest", data=data, files=files)
        body = response.json()
        return {
            "status": response.status_code,
            "tier": body.get("tier"),
            "operand": body.get("operand"),
            "db": db,
            "body": body,
        }


def _live_peers(entry_point, dimension):
    """Other entry points of the SAME kind where ``dimension`` is also LIVE.

    Derived from the declared table rather than listed, which is what makes the
    agreement arm follow the dispositions automatically: ``prowl ingest`` has no peer
    on the identity dimension because the module path is declared EXEMPT there, and
    that DISAGREEMENT is itself asserted -- by the exempt row, as AR-2-11's measured
    consequence.
    """
    kind = ENTRY_POINT_KIND[entry_point]
    return tuple(
        other
        for other in ENTRY_POINTS
        if other != entry_point
        and ENTRY_POINT_KIND[other] == kind
        and GUARD_DISPOSITIONS[(other, dimension)].status == LIVE
    )


def _matrix_rows():
    """Generate ``(id, entry point, dimension)`` for the whole cross product.

    GENERATED from ``GUARD_DISPOSITIONS``, never written out: adding an entry point to
    the declared table adds its rows with no edit here, which is what makes this a
    matrix rather than a list somebody remembers to extend. The single documented
    exclusion is ``NO_BEHAVIOUR_ROW``, whose membership is itself asserted.
    """
    for entry_point in ENTRY_POINTS:
        for dimension in DIMENSIONS:
            pair = (entry_point, dimension)
            if pair in NO_BEHAVIOUR_ROW:
                continue
            disposition = GUARD_DISPOSITIONS[pair]
            if disposition.status == LIVE:
                obligation = OBLIGATION_NOTHING_LANDED
                value_id = GUARD_VALUES[dimension][0]
            else:
                obligation = EXEMPT_OBLIGATION[pair]
                value_id = "EXEMPT"
            yield (
                f"{entry_point}|{dimension}|{value_id}|{obligation}",
                entry_point,
                dimension,
            )


MATRIX_ROWS = tuple(_matrix_rows())


def test_every_declared_pair_is_either_a_generated_row_or_a_declared_exclusion():
    """The generator drops nothing silently.

    Anti-vacuity for the whole cross product: ``MATRIX_ROWS`` plus
    ``NO_BEHAVIOUR_ROW`` must reconstitute the declared key set EXACTLY. A generator
    that quietly skipped a pair -- because a runner was missing, or a dimension was
    added without a value -- would shrink the matrix while every remaining row stayed
    green, which is the failure mode this gate exists to prevent at every other layer.
    """
    assert MATRIX_ROWS, (
        "the cross-product generator produced no row at all, so every parametrized"
        " assertion below would be collected zero times and the matrix would be"
        " green because it is empty"
    )
    covered = {(ep, dim) for _, ep, dim in MATRIX_ROWS} | set(NO_BEHAVIOUR_ROW)
    assert covered == set(GUARD_DISPOSITIONS), (
        f"MISSING from the generated matrix: {sorted(set(GUARD_DISPOSITIONS) - covered)}."
        f" INVENTED by the generator: {sorted(covered - set(GUARD_DISPOSITIONS))}."
        " Every declared pair must produce a row or appear in NO_BEHAVIOUR_ROW with"
        " the reason a row would prove nothing"
    )


def test_every_exempt_row_declares_which_obligation_it_carries():
    """No EXEMPT row is free of BOTH obligations.

    The nothing-landed rule is scoped to LIVE rows so an exempt confinement row can
    assert a SUCCESSFUL ingest without contradicting itself. The price of that scoping
    is that an exempt row could otherwise assert nothing at all, so every exempt pair
    that generates a row must name its obligation here -- and the name appears in the
    row's ``id``, where a reader of a pytest report can see it.
    """
    exempt_rows = {
        (ep, dim)
        for _, ep, dim in MATRIX_ROWS
        if GUARD_DISPOSITIONS[(ep, dim)].status == EXEMPT
    }
    assert exempt_rows, (
        "no EXEMPT pair generates a row, so this claim holds over an empty set"
    )
    assert exempt_rows == set(EXEMPT_OBLIGATION), (
        f"EXEMPT rows with no declared obligation:"
        f" {sorted(exempt_rows - set(EXEMPT_OBLIGATION))}."
        f" Declared obligations for pairs that run no row:"
        f" {sorted(set(EXEMPT_OBLIGATION) - exempt_rows)}."
        " An exemption with no assertion behind it is how a residual becomes"
        " invisible -- the Phase 02 failure this matrix answers"
    )


@pytest.mark.parametrize(
    ("entry_point", "dimension"),
    [row[1:] for row in MATRIX_ROWS],
    ids=[row[0] for row in MATRIX_ROWS],
)
def test_the_entry_point_guard_matrix(entry_point, dimension, tmp_path):
    """One cell of D-44's cross product: this entry point, this guard.

    **LIVE rows** assert three things in this order: the entry points AGREE (an
    EQUALITY against every same-kind peer where the dimension is also LIVE, never two
    independent "is non-zero" facts), the refusal is the ABSOLUTE contracted one
    (``cli.EXIT_USAGE`` for a process, a 4xx plus the echoed ``cli.EXIT_USAGE`` tier
    for HTTP, which is how D-54's deliberately non-injective mapping keeps parity
    assertable across two presentations), and NOTHING LANDED -- established by QUERY,
    because a status is what the caller was told and a row count is what happened.

    The equality is load-bearing rather than stylistic, and the reason was measured in
    02-10: with both refusals changed to the WRONG code the weak two-independent-
    non-zero form passes every row while the equality fails every one. A usage error
    reported as 1 collides with ``EXIT_DATA_QUALITY``, which under D-35 means "landed,
    with warnings" -- a wrapper script would read a refused ingest as a session that
    landed.

    **EXEMPT rows** assert the exemption's own OBSERVABLE CONSEQUENCE instead, and the
    row's ``id`` names which obligation it carries. They do not assert nothing landed;
    two of them assert the opposite, because that is what "no capture root exists on
    this path" means at runtime.
    """
    disposition = GUARD_DISPOSITIONS[(entry_point, dimension)]
    if disposition.status == EXEMPT:
        _EXEMPT_ROWS[(entry_point, dimension)](tmp_path)
        return

    kind = ENTRY_POINT_KIND[entry_point]
    peers = _live_peers(entry_point, dimension)

    if kind == KIND_PROCESS:
        outcomes = {}
        for ep in (entry_point, *peers):
            work = _workspace(tmp_path, ep)
            folder, name = _process_operands(dimension, work)
            outcomes[ep] = _run_process_entry_point(ep, folder, name, work)
        mine = outcomes[entry_point]
        for peer in peers:
            assert mine["code"] == outcomes[peer]["code"], (
                f"entry points disagree on {dimension} ="
                f" {GUARD_VALUES[dimension][1]!r}: {entry_point} exited"
                f" {mine['code']}, {peer} exited {outcomes[peer]['code']}."
                " Stated as an equality and never as two independent non-zero facts:"
                " with both refusals changed to the wrong code the weak form passes"
                " every row while this fails every one (02-10)"
            )
        assert mine["code"] == cli.EXIT_USAGE, (
            f"{entry_point} exited {mine['code']} on {dimension} ="
            f" {GUARD_VALUES[dimension][1]!r}, not cli.EXIT_USAGE"
            f" ({cli.EXIT_USAGE}). stderr: {mine['detail']!r}"
        )
        if dimension == DIM_COLLECTOR:
            assert NOTHING_WRITTEN in mine["detail"], (
                f"{entry_point} refused a Kismet folder without saying that nothing"
                f" was written to the database. stderr: {mine['detail']!r}"
            )
        for ep, outcome in outcomes.items():
            landed = _session_count(outcome["db"])
            assert landed == 0, (
                f"{landed} session row(s) landed at {ep} despite a refusal on"
                f" {dimension}. The code the caller was told and the rows that were"
                " written are different claims, and only the second is about the"
                " record"
            )
        return

    outcomes = {
        ep: _run_http_entry_point(ep, dimension, _workspace(tmp_path, ep))
        for ep in (entry_point, *peers)
    }
    mine = outcomes[entry_point]
    for peer in peers:
        assert (mine["status"], mine["tier"]) == (
            outcomes[peer]["status"],
            outcomes[peer]["tier"],
        ), (
            f"HTTP entry points disagree on {dimension}: {entry_point} answered"
            f" {mine['status']} tier {mine['tier']}, {peer} answered"
            f" {outcomes[peer]['status']} tier {outcomes[peer]['tier']}."
            " The STATUS carries the blame and the echoed tier carries the parity;"
            " D-54's mapping is non-injective, so a status alone cannot be inverted"
            " back into a tier and both must agree"
        )
    assert 400 <= mine["status"] < 500, (
        f"{entry_point} answered {mine['status']} on {dimension}, not a 4xx."
        f" Body: {mine['body']!r}"
    )
    assert mine["tier"] == cli.EXIT_USAGE, (
        f"{entry_point} echoed tier {mine['tier']!r} on {dimension}, not"
        f" cli.EXIT_USAGE ({cli.EXIT_USAGE}). Every response echoes the CLI tier as a"
        " FIELD precisely so parity survives D-54's non-injective mapping"
    )
    assert mine["operand"] == DIMENSION_OPERAND[dimension], (
        f"{entry_point} named operand {mine['operand']!r} on {dimension}, not"
        f" {DIMENSION_OPERAND[dimension]!r}. Two guards refusing the same field for"
        " different reasons are indistinguishable by status alone, so the operand is"
        " what proves this row measured the guard it names"
    )
    if dimension == DIM_COLLECTOR:
        assert NOTHING_WRITTEN in str(mine["body"].get("error")), (
            f"{entry_point} refused a Kismet folder without saying that nothing was"
            f" written to the database. Body: {mine['body']!r}"
        )
    for ep, outcome in outcomes.items():
        landed = _session_count(outcome["db"])
        assert landed == 0, (
            f"{landed} session row(s) landed at {ep} despite a"
            f" {outcome['status']} refusal on {dimension}"
        )


# --- the EXEMPT rows: each asserts its exemption's observable consequence ----


def _exempt_process_confinement(entry_point, tmp_path):
    """An out-of-root folder ingests SUCCESSFULLY on a process path.

    That is what "no capture root exists here" MEANS at runtime, and asserting it is
    what stops a future confinement leaking into a process path unnoticed in either
    direction -- an unasserted exemption is indistinguishable from an oversight.

    The folder is proven out-of-root by the SAME guard the folder route uses, against a
    root built for the purpose, so the row is not merely ingesting an arbitrary
    directory and calling it out-of-root.

    Obligation: ``rows-land``. The nothing-landed rule does not apply here and must not
    be added: this row asserts the OPPOSITE, and its own database is built under its
    own workspace so the ``session_key`` UNIQUE constraint is never reached.
    """
    work = _workspace(tmp_path, f"{entry_point}-confinement-exempt")
    root = build_capture_root(work)
    outside = build_synthetic_folder(work / "outside-the-root", name="probe")

    with pytest.raises(GuardError) as excinfo:
        config.confine_to_capture_root(str(outside), str(root))
    assert excinfo.value.operand == "folder", (
        "the folder this row calls out-of-root is not refused by confinement, so the"
        " successful ingest below would prove nothing about the exemption"
    )

    outcome = _run_process_entry_point(entry_point, str(outside), "probe", work)
    assert outcome["code"] == cli.EXIT_OK, (
        f"{entry_point} exited {outcome['code']} on a folder outside a capture root."
        " D-43 scopes confinement to the HTTP boundary; a process path that refuses"
        " an out-of-root folder has grown a capture root nobody declared."
        f" stderr: {outcome['detail']!r}"
    )
    landed = _session_count(outcome["db"])
    assert landed == 1, (
        f"{landed} session row(s) landed on a successful out-of-root ingest at"
        f" {entry_point}; the exemption's observable consequence is that the ingest"
        " actually happens, not merely that it reported success"
    )


def _exempt_cli_confinement(tmp_path):
    """``prowl ingest`` is EXEMPT from confinement: an out-of-root folder ingests."""
    _exempt_process_confinement(EP_CLI, tmp_path)


def _exempt_module_confinement(tmp_path):
    """``python -m engine.ingest`` is EXEMPT from confinement, for D-43's own reason."""
    _exempt_process_confinement(EP_MODULE, tmp_path)


def _exempt_upload_confinement(tmp_path):
    """The upload route's confinement exemption CITES 03-10's paired assertion.

    Obligation: ``cited-assertion``. There is no caller-supplied path on this route to
    feed a behavioural row -- the staged path is server-constructed from the server's
    own configured root -- so the exemption's evidence lives where the property is
    actually asserted, and this row proves the citation still points at a real test
    rather than at a name that was renamed out from under it.

    The check reads the cited file's AST, so a docstring or a comment MENTIONING the
    test name cannot satisfy it.
    """
    path, funcname = CITED_STAGING_ASSERTION
    tree = ast.parse(
        (codescan.REPO / path).read_text(encoding="utf-8"), filename=path
    )
    names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert names, (
        f"{path} defines no function at all, so the membership claim below would be"
        " false for a reason unrelated to the citation"
    )
    assert funcname in names, (
        f"the upload route's by-construction confinement exemption cites"
        f" {path}::{funcname}, which no longer exists. The exemption is sound only"
        " while that assertion holds -- the staged path resolves under"
        " <root>/.staging AND confine_to_capture_root REFUSES it to the folder route"
        " -- so a citation pointing at nothing turns a declared exemption back into"
        " the undeclared residual D-44 exists to prevent (T-03-62). Re-point the"
        " citation at the assertion's new home, or re-open the exemption"
    )


def _exempt_module_identity(tmp_path):
    """AR-2-11's MEASURED consequence, asserted rather than argued.

    A folder whose ``.meta`` declares another session's key ingests at exit 0 through
    ``python -m engine.ingest`` -- landing a row whose ``session_key`` does not belong
    to its ``name`` -- while ``prowl ingest`` on an IDENTICAL folder exits 2. That
    divergence is the residual, and it is the reason the two process entry points have
    no agreement arm on this dimension: they are declared to disagree, so the
    disagreement is what gets asserted.

    Obligation: ``rows-land`` on the module path. Each path gets its own workspace and
    its own database, so the two never meet the ``session_key`` UNIQUE constraint.
    """
    module_work = _workspace(tmp_path, "module-identity-exempt")
    module_folder = build_synthetic_folder(module_work / "probe", name="probe")
    _declare_foreign_identity(module_folder, "probe")
    module = _run_process_entry_point(
        EP_MODULE, str(module_folder), "probe", module_work
    )
    assert module["code"] == cli.EXIT_OK, (
        f"python -m engine.ingest exited {module['code']} on a mislabeled folder."
        " AR-2-11 is an ACCEPTED, DECLARED residual measured at exit 0: if this path"
        " has started refusing, the residual is closed and the table's exemption --"
        " together with its three other declaration sites -- must be revised"
        f" consciously. stderr: {module['detail']!r}"
    )
    rows = _session_keys(module["db"])
    assert rows == [(FOREIGN_SESSION_ID, "probe")], (
        f"the module path landed {rows!r}. The residual's whole shape is a row whose"
        f" session_key ({FOREIGN_SESSION_ID!r}) does not belong to its name"
        " ('probe') -- which this phase's GET /sessions and Phase 04's map render"
    )

    cli_work = _workspace(tmp_path, "cli-identity-peer")
    cli_folder = build_synthetic_folder(cli_work / "probe", name="probe")
    _declare_foreign_identity(cli_folder, "probe")
    script = _run_process_entry_point(EP_CLI, str(cli_folder), "probe", cli_work)
    assert script["code"] == cli.EXIT_USAGE, (
        f"prowl ingest exited {script['code']} on an IDENTICAL mislabeled folder, not"
        f" cli.EXIT_USAGE ({cli.EXIT_USAGE}). The exemption is only meaningful while"
        " the guarded path still refuses -- if both paths now agree, either D-46's"
        " check has been lost from the CLI or the residual has been closed, and this"
        f" row must be revised consciously. stderr: {script['detail']!r}"
    )
    assert _session_count(script["db"]) == 0, (
        "prowl ingest refused the mislabeled folder and a session row landed anyway"
    )


def _exempt_module_collector(tmp_path):
    """D-552's MEASURED consequence: the module path lands a phantom; doctor lists it.

    A native Kismet folder ingests at exit 0 through ``python -m engine.ingest`` -- the
    engine has no collector awareness and its ``__main__`` (a D-37-pinned file) cannot
    call ``prowl_collectors.detect`` -- landing one session with ZERO runs: the
    v1.1-shaped phantom. ``prowl doctor`` (KIS-12, D-549) must list it, and
    ``prowl ingest`` on an IDENTICAL folder must refuse with exit 2 and land nothing.

    Obligation: ``rows-land`` on the module path; each path has its own workspace and
    database so the ``session_key`` UNIQUE constraint is never reached.
    """
    name = GUARD_VALUES[DIM_COLLECTOR][1]
    module_work = _workspace(tmp_path, "module-collector-exempt")
    module_folder = build_kismet_folder(module_work / name, name, tool="airodump")
    module = _run_process_entry_point(EP_MODULE, str(module_folder), name, module_work)
    assert module["code"] == cli.EXIT_OK, (
        f"python -m engine.ingest exited {module['code']} on a native Kismet folder."
        " D-552 is an ACCEPTED, MONITORED residual measured at exit 0: if this path"
        " now refuses, the engine's __main__ has gained a collector gate and the"
        " table's exemption must be revised consciously."
        f" stderr: {module['detail']!r}"
    )
    assert _session_count(module["db"]) == 1, (
        "the module path did not land exactly one session for a Kismet folder; the"
        " residual's shape is an empty session row, and this row asserts that shape"
    )
    con = sqlite3.connect(module["db"])
    try:
        runs = con.execute("SELECT COUNT(*) FROM run").fetchone()[0]
    finally:
        con.close()
    assert runs == 0, (
        f"the module path landed {runs} run(s) for a Kismet folder. The v1.1 phantom"
        " has ZERO runs; a session with runs is not what `prowl doctor` lists, so"
        " the residual has changed shape and this exemption must be revised"
    )

    doctor = run_prowl(
        "doctor", "--db", module["db"], "--json", cwd=module_work, timeout=60
    )
    assert doctor["returncode"] == cli.EXIT_OK, (
        f"prowl doctor exited {doctor['returncode']}; it must exit 0 when it finds"
        f" phantoms. stderr: {doctor['stderr']!r}"
    )
    report = json.loads(doctor["stdout"])
    phantoms = report["kismet_phantoms"]
    assert len(phantoms) == 1 and phantoms[0]["name"] == name, (
        f"prowl doctor lists {phantoms!r}, not the one module-path phantom named"
        f" {name!r}. D-552 accepts the residual ONLY while doctor monitors it (KIS-12)"
    )
    assert any(f.endswith(".kismet") for f in phantoms[0]["files"]), (
        f"the phantom's files {phantoms[0]['files']!r} do not include the .kismet"
        " name, so the operator could not tell which capture the empty session"
        " stands for"
    )

    cli_work = _workspace(tmp_path, "cli-collector-peer")
    cli_folder = build_kismet_folder(cli_work / name, name, tool="airodump")
    script = _run_process_entry_point(EP_CLI, str(cli_folder), name, cli_work)
    assert script["code"] == cli.EXIT_USAGE, (
        f"prowl ingest exited {script['code']} on an IDENTICAL Kismet folder, not"
        f" cli.EXIT_USAGE ({cli.EXIT_USAGE}). The exemption is only meaningful while"
        " the guarded path still refuses -- if both paths now agree, either the CLI"
        " lost its collector gate or the residual is closed, and this row must be"
        f" revised consciously. stderr: {script['detail']!r}"
    )
    assert _session_count(script["db"]) == 0, (
        "prowl ingest refused the Kismet folder and a session row landed anyway"
    )


_EXEMPT_ROWS = {
    (EP_MODULE, DIM_COLLECTOR): _exempt_module_collector,
    (EP_CLI, DIM_CONFINEMENT): _exempt_cli_confinement,
    (EP_MODULE, DIM_CONFINEMENT): _exempt_module_confinement,
    (EP_MODULE, DIM_IDENTITY): _exempt_module_identity,
    (EP_UPLOAD_ROUTE, DIM_CONFINEMENT): _exempt_upload_confinement,
}


def test_every_exempt_row_has_a_runner():
    """Each exempt pair that generates a row has an assertion behind it.

    Otherwise the dispatch in the matrix test would raise ``KeyError`` on one row and
    pass on the rest, which is a worse signal than a named failure here.
    """
    assert set(_EXEMPT_ROWS) == set(EXEMPT_OBLIGATION), (
        f"exempt pairs with an obligation but no runner:"
        f" {sorted(set(EXEMPT_OBLIGATION) - set(_EXEMPT_ROWS))}."
        f" Runners for pairs with no declared obligation:"
        f" {sorted(set(_EXEMPT_ROWS) - set(EXEMPT_OBLIGATION))}"
    )


# --- the guards run BEFORE the engine call, at every declared call site ------

CALL_ORDER_CHAINS = {
    ("cli.py", "cmd_ingest"): (
        "validate_folder",
        "validate_session_name",
        "detect",
        "reconcile_session_identity",
        "ingest_session",
    ),
    ("backend/ingest_service.py", "ingest_confined_folder"): (
        "detect",
        "reconcile_session_identity",
        "ingest_session",
    ),
    ("backend/app.py", "post_ingest"): (
        "validate_session_name",
        "validate_folder",
        "confine_to_capture_root",
        "ingest_confined_folder",
    ),
}
"""Every declared call site inside a FUNCTION, and the chain its guards must satisfy.

``cli.py::cmd_ingest`` was measured as ``validate_folder 3 < validate_session_name 4 <
detect (22-05, after check_increment_spellings) < reconcile_session_identity 11 <
engine.ingest_session 24``; the convergence function and
the route must produce the same SHAPE under the same tool. The route's chain is the
two-guard split D-43 describes -- ``validate_folder`` closes the glob operand and
deliberately permits ``/``, ``\\`` and ``..``, so confinement is the half that closes
traversal -- and both must precede the convergence call.

Structural and not behavioural on purpose: mutation M3c slid a protected ``try`` below
a call and passed BOTH behaviour tests, and was caught only by an AST criterion.
"""


@pytest.mark.parametrize(
    "call_site",
    sorted(CALL_ORDER_CHAINS),
    ids=[f"{f}::{s}" for f, s in sorted(CALL_ORDER_CHAINS)],
)
def test_the_guards_precede_the_engine_call(call_site):
    """A chain of ``<`` comparisons over ``codescan.call_order``'s index mapping."""
    chain = CALL_ORDER_CHAINS[call_site]
    order = codescan.call_order(*call_site)
    assert order, (
        f"codescan.call_order found no call in {call_site}, so every index"
        " comparison below would be made over an empty mapping"
    )
    tails = [_tail(name) for name in order]
    # First occurrence per name: `ingest_confined_folder` is called twice in
    # `post_ingest`, once per branch, and the guards must precede the FIRST of them.
    index = {}
    for position, tail in enumerate(tails):
        index.setdefault(tail, position)

    missing = [name for name in chain if name not in index]
    assert not missing, (
        f"{call_site} no longer calls {missing}; its calls are {order}."
        " A guard with no call site fails nothing when it is deleted, which is"
        " exactly the shape CR-01 took in the record"
    )
    positions = [index[name] for name in chain]
    assert positions == sorted(positions) and len(set(positions)) == len(positions), (
        f"{call_site} runs its guards out of order. Expected {list(chain)},"
        f" measured indices {dict(zip(chain, positions))} in {order}."
        " Every guard must precede the engine call: a check that runs after the"
        " engine has written is a report, not a guard"
    )


def test_the_module_entry_point_guards_precede_its_engine_call_by_line():
    """``engine/ingest.py:<module>`` has no enclosing function, so ordering is by LINE.

    Its two operand guards are ``re.search`` calls MIRRORED from ``cli.py`` rather than
    imported -- ``engine/`` must stay importable and runnable with no dependency on the
    CLI wrapper (spec section 4, D-33) -- so there is no guard NAME to chain on. What
    is asserted instead is the shape: exactly two module-scope ``re.search`` calls, both
    above the ``ingest_session`` call, each followed by its own ``SystemExit``.

    Read only. ``engine/ingest.py`` is one of the four D-37 byte-identity pins and this
    plan never edits it.
    """
    module_calls = [
        call
        for call in codescan.scoped_calls(ENGINE_ENTRY_POINT)
        if call.scope == codescan.MODULE_SCOPE
    ]
    assert module_calls, (
        f"no module-scope call found in {ENGINE_ENTRY_POINT}: every line comparison"
        " below would be made over an empty list, and the census would be blind to"
        " the one entry point carrying the open AR-2-11 residual"
    )
    engine_calls = [c for c in module_calls if c.name == "ingest_session"]
    assert len(engine_calls) == 1, (
        f"expected one module-scope ingest_session call, found {engine_calls}"
    )
    engine_line = engine_calls[0].lineno

    guards = [c.lineno for c in module_calls if c.name == "re.search"]
    assert len(guards) == 2, (
        f"expected TWO module-scope re.search operand guards in"
        f" {ENGINE_ENTRY_POINT} (the folder operand at :290 and the name operand at"
        f" :298, closed by quick task 260927-qni), found {guards}. Both glob operands"
        " are declared LIVE at this entry point"
    )
    assert max(guards) < engine_line, (
        f"a module-scope operand guard at line {max(guards)} sits BELOW the"
        f" ingest_session call at line {engine_line}. A guard that runs after the six"
        " discovery globs have resolved is a report about bytes already read"
    )

    exits = [c.lineno for c in module_calls if c.name == "SystemExit"]
    assert len([line for line in exits if line < engine_line]) >= len(guards), (
        f"only {sorted(line for line in exits if line < engine_line)} SystemExit"
        f" call(s) precede the engine call while {len(guards)} operand guards do."
        " A guard whose refusal does not exit is a warning: the metacharacter would"
        " still reach the globs"
    )


def test_every_declared_call_site_carries_an_ordering_criterion():
    """No declared call site is left without an ordering proof.

    The union of the function-scope chains and the module-scope criterion must equal
    the declared call-site set -- otherwise a site could be censused (so its existence
    is proven) while nothing asserts that its guards run first, which is the M3c shape
    at the one place D-44 is meant to close it.
    """
    declared = set(ENTRY_POINT_ENGINE_CALL_SITE.values()) | {
        ROUTE_CONVERGENCE_CALL_SITE
    }
    assert declared, "the declared call-site set is empty"
    covered = set(CALL_ORDER_CHAINS) | {(ENGINE_ENTRY_POINT, codescan.MODULE_SCOPE)}
    assert covered == declared, (
        f"call sites with no ordering criterion: {sorted(declared - covered)}."
        f" Ordering criteria for sites nothing declares: {sorted(covered - declared)}"
    )


# --- ADDED by plan 17-08: the destructive surface (D-398) --------------------

#: Every caller of the destructive calls, by scope. D-398: "a third caller fails the build".
#: ``delete_session_rows`` is the ONE engine delete body; only ``cli.replace_session``
#: (``prowl ingest --replace``) and ``backend/session_admin.delete_sessions`` (the API
#: delete) may reach it. ``restore_database`` is CLI-only: the API snapshots, never swaps
#: files (D-401). Scopes measured with ``_census`` before being declared; none sits in a
#: helper, each is the named function itself.
DESTRUCTIVE_SURFACE_CALLERS = {
    "delete_session_rows": {
        ("cli.py", "replace_session"),
        ("backend/session_admin.py", "delete_sessions"),
    },
    "backup_database": {
        ("cli.py", "cmd_ingest"),
        ("cli.py", "cmd_restore"),
        ("backend/session_admin.py", "delete_sessions"),
    },
    "restore_database": {
        ("cli.py", "cmd_ingest"),
        ("cli.py", "cmd_restore"),
    },
    "prune_snapshots": {
        ("cli.py", "cmd_ingest"),
        ("cli.py", "cmd_restore"),
        ("backend/session_admin.py", "delete_sessions"),
    },
}


@pytest.mark.parametrize("surface_name", sorted(DESTRUCTIVE_SURFACE_CALLERS))
def test_the_destructive_census_equals_the_declared_callers(surface_name):
    """Both directions, with anti-vacuity: a third caller of a destructive call fails the build."""
    declared = DESTRUCTIVE_SURFACE_CALLERS[surface_name]
    assert declared, f"the declared caller set for {surface_name!r} is empty"
    found = _census(surface_name)
    assert found, f"the census found no caller of {surface_name!r}; it has stopped reading the tree"
    undeclared = found - declared
    vanished = declared - found
    assert not undeclared and not vanished, (
        f"destructive caller set for {surface_name!r} drifted (D-398): UNDECLARED"
        f" {sorted(undeclared)}, DECLARED BUT ABSENT {sorted(vanished)}. A new caller of a"
        " destructive call must be a conscious, reviewed decision: declare it here."
    )


# --- 22-07: the collector detect call sites, their order, and the naming trap ---

DETECT_CALLERS = {
    ("cli.py", "cmd_ingest"),
    ("backend/ingest_service.py", "ingest_confined_folder"),
}
"""D-545: the ONLY scopes that call ``prowl_collectors.detect``.

``prowl ingest`` and the convergence function both HTTP routes call. The frozen engine's
``__main__`` cannot (D-37 / D-33) and is the declared D-552 exemption in the matrix.
"""


def _detect_calls():
    """Every ``(relative file, scope)`` call whose dotted name is ``prowl_collectors.detect``.

    The dotted name is matched, not just the tail: an unrelated ``.detect`` method (a
    future ``codec.detect``) must not satisfy or trip the census.
    """
    found = []
    for path in codescan.source_files():
        rel = str(path.relative_to(codescan.REPO))
        for call in codescan.scoped_calls(path):
            if _tail(call.name) == "detect" and call.name == "prowl_collectors.detect":
                found.append((rel, call.scope))
    return found


def test_detect_census_equals_the_declared_call_sites():
    """Every caller of ``prowl_collectors.detect`` is declared, and vice versa (D-545)."""
    files = codescan.source_files()
    assert files, (
        "codescan.source_files() enumerated nothing, so the census below would agree"
        " with an empty table over a tree it never read"
    )
    found = _detect_calls()
    assert found, (
        f"no call to prowl_collectors.detect anywhere in {len(files)} project source"
        " file(s): either it was renamed or the census stopped reading the tree"
    )
    found_set = set(found)
    undeclared = found_set - DETECT_CALLERS
    vanished = DETECT_CALLERS - found_set
    assert not undeclared, _census_failure("detect", undeclared, set())
    assert not vanished, _census_failure("detect", set(), vanished)


def test_detect_is_called_once_per_scope():
    """Exactly one ``prowl_collectors.detect`` call in each declared scope (D-545)."""
    found = _detect_calls()
    assert found, "no detect call found; the per-scope count below would be vacuous"
    counts = collections.Counter(found)
    for scope in sorted(DETECT_CALLERS):
        assert counts[scope] == 1, (
            f"{scope} calls prowl_collectors.detect {counts[scope]} time(s), not once."
            " A second call is a second place the gate can drift; zero is an"
            " unguarded entry point"
        )


@pytest.mark.parametrize(
    ("call_site", "later"),
    [
        (
            ("cli.py", "cmd_ingest"),
            (
                "resolve_db_path",
                "check_schema_version",
                "find_session_id",
                "backup_database",
            ),
        ),
        (("backend/ingest_service.py", "ingest_confined_folder"), ("check_schema_version",)),
    ],
    ids=["cmd_ingest", "ingest_confined_folder"],
)
def test_detect_precedes_every_database_touch(call_site, later):
    """D-540: a refused Kismet folder must touch no database, even under --replace."""
    order = codescan.call_order(*call_site)
    assert order, f"codescan.call_order found no call in {call_site}"
    index = {}
    for position, name in enumerate(order):
        index.setdefault(_tail(name), position)
    assert "detect" in index, f"{call_site} no longer calls detect; calls: {order}"
    for name in later:
        assert name in index, (
            f"{call_site} no longer calls {name}, so its ordering against detect is"
            f" unmeasured; calls: {order}"
        )
        assert index["detect"] < index[name], (
            f"D-540: in {call_site} detect (index {index['detect']}) does not precede"
            f" {name} (index {index[name]}). A refused Kismet folder must touch no"
            " database, even under --replace: no snapshot, no delete, no created file"
        )


def _land_trap(entry_point, spelling, tmp_path):
    """Run an airodump folder holding a netxml of ``spelling`` through ``entry_point``.

    Returns ``(accepted, runs landed)``.
    """
    work = _workspace(tmp_path, f"{entry_point}-{spelling}")
    name = "trap"
    if entry_point == EP_FOLDER_ROUTE:
        client_ctx = build_client(work)
    else:
        client_ctx = None

    def prepare(dest):
        folder = build_synthetic_folder(dest, name=name)
        if spelling == "dot":
            for netxml in sorted(folder.glob("*_kismet.netxml")):
                netxml.rename(netxml.with_name(netxml.name.replace("_kismet.netxml", ".kismet.netxml")))
        assert list(folder.glob("*kismet.netxml")), "the trap folder holds no netxml"
        assert not list(folder.glob("*.kismet")), "the trap folder holds a real .kismet"
        return folder

    def runs(db):
        con = sqlite3.connect(db)
        try:
            return con.execute("SELECT COUNT(*) FROM run").fetchone()[0]
        finally:
            con.close()

    if entry_point == EP_CLI:
        folder = prepare(work / name)
        db = work / "cli.db"
        result = run_prowl("ingest", str(folder), "--db", db, "--name", name, cwd=work)
        return result["returncode"] in (cli.EXIT_OK, cli.EXIT_DATA_QUALITY), runs(db)
    with client_ctx if client_ctx is not None else build_client(work) as client:
        root = pathlib.Path(client.app.state.capture_root)
        if entry_point == EP_FOLDER_ROUTE:
            folder = prepare(root / name)
            response = client.post("/ingest", data={"name": name, "folder": str(folder)})
        else:
            folder = prepare(work / "src")
            parts = [
                ("files", (f.name, f.read_bytes(), "application/octet-stream"))
                for f in sorted(folder.iterdir())
            ]
            response = client.post("/ingest", data={"name": name}, files=parts)
        return response.status_code == 200, runs(client.app.state.db_path)


@pytest.mark.parametrize("spelling", ["underscore", "dot"])
@pytest.mark.parametrize("entry_point", [EP_CLI, EP_FOLDER_ROUTE, EP_UPLOAD_ROUTE])
def test_netxml_trap_lands_airodump_on_every_entry_point(entry_point, spelling, tmp_path):
    """D-546: an airodump ``*_kismet.netxml`` / ``*.kismet.netxml`` is NOT a Kismet capture.

    The name contains ``kismet`` and that is the trap. A substring rule would refuse an
    ordinary airodump session at every entry point, so each LIVE route is proven to land
    airodump rows for both spellings.
    """
    accepted, runs = _land_trap(entry_point, spelling, tmp_path)
    assert accepted, (
        f"{entry_point} refused an airodump folder carrying a {spelling}-spelled"
        " kismet.netxml: collector detection is matching the NAME, not the content"
    )
    assert runs >= 1, (
        f"{entry_point} accepted the {spelling} folder but no run row landed, so the"
        " airodump ingest did not actually happen"
    )
