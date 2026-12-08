"""The real-capture split is censused (D-776, D-783).

**Why this module exists.** The public tree ships ``tests/`` without ``tests/real/``. A
published test that still reaches the real captures fails in a fresh clone, so two claims
are scanned over every ``tests/*.py`` file (never ``tests/real/``):

* no published test uses the real module (arms 1 to 3): a real-module name, an import of
  ``real`` or one of its submodules, or a parameter (or ``getfixturevalue`` /
  ``use`` mark string) naming a real session fixture;
* no published test or builder reads the capture folder (arm 4): a path whose segment names
  that folder and whose root is this repository (``__file__``, a repo anchor, the cwd or a
  bare cwd-relative literal), or any use of the folder constants. A path rooted in
  ``tmp_path``, ``tmp_path_factory``, ``tmpdir``, ``basetemp`` or a ``tempfile`` call is a
  plant and passes by definition. A root that resolves to nothing known is reported: the
  scan fails closed.

A third claim (D-824, live since 30-20): no published module evaluates a field of a real
drive record at import (a module-level statement, class body, decorator, default value or
annotation), so every published module imports in a tree without the local identity file.

The arm-4 whole-tree scan is live since 30-19. The arms 1 to 3 scan is live since 30-23, when
the real fixtures moved to the private tests/real/conftest.py. Every planted control is live.

**No needle is written here.** Every name the census looks for, and the folder segment, is
assembled from fragments at run time, so this file is never its own hit and no text grep
finds those words in it. Hits are reported as (file, line, arm), never values.
"""

import ast
import pathlib

TESTS = pathlib.Path(__file__).resolve().parent

#: The capture folder's path segment and its two constants.
SEG = "fix" + "tures"
FOLDER_CONSTANTS = frozenset({SEG.upper(), SEG.upper() + "_ROOT"})

_R = "re" + "f"
_B = "drive" + "_b"
_C = "drive" + "_c"

#: Arm 1: names that live in the real module (new names, R15), plus the pre-rename drive
#: records until 30-11.
REAL_NAMES = frozenset(
    {
        "require" + "_fixture",
        "manifest" + "_entries",
        "Real" + "Drive",
        _R.upper(),
        _B.upper(),
        _C.upper(),
        "LO" + "GAN",
        "N" + "H",
        "H" + "AM",
    }
)

#: Arm 2: the real package.
REAL_PACKAGE = "re" + "al"

#: Arm 3: the real session fixture names (R15).
REAL_SESSIONS = frozenset(
    {
        _R + "_drive",
        _R + "_con",
        _B,
        _B + "_con",
        _C,
        _C + "_con",
        "mixed" + "_real",
        "mixed" + "_b",
        _C + "_no_route",
        _C + "_no_route_db",
        _C + "_served",
        "linked_" + _C,
        "hostile_" + _R,
        "hostile_named_" + _R,
    }
)

_GETVALUE = "getfixturevalue"
_USE = "use" + SEG

#: Arm 4 roots.
_TMP_PARAMS = frozenset({"tmp_path", "tmp_path_factory", "tmpdir", "basetemp"})
_REPO_IMPORT_SOURCES = frozenset({"conftest"})
_PATH_CALLS = frozenset({"Path", "PurePath", "PosixPath"})
_PASS_THROUGH = frozenset(
    {"str", "fspath", "abspath", "realpath", "dirname", "normpath", "expanduser", "resolve"}
)

TMP, REPO_ROOTED, UNRESOLVED = "tmp", "repo", "unresolved"


# --- shared walking ------------------------------------------------------------------


def _parse(sources):
    """``{rel: tree}`` from ``{rel: source text}``."""
    return {rel: ast.parse(text) for rel, text in sources.items()}


def _dotted(node):
    """``a.b.c`` for a Name/Attribute chain, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _walk_with_scopes(tree):
    """Yield ``(node, scopes)``; ``scopes`` is the enclosing function stack, outermost first."""

    def visit(node, scopes):
        yield node, scopes
        inner = scopes
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            inner = (*scopes, node)
        for child in ast.iter_child_nodes(node):
            yield from visit(child, inner)

    yield from visit(tree, ())


def _params(func):
    a = func.args
    names = [p.arg for p in (*a.posonlyargs, *a.args, *a.kwonlyargs)]
    names += [p.arg for p in (a.vararg, a.kwarg) if p is not None]
    return names


# --- arms 1 to 3: the real module ----------------------------------------------------


def _parametrized_strings(func, name):
    """String values a ``parametrize`` decorator on ``func`` binds to ``name``, or None."""
    for deco in getattr(func, "decorator_list", ()):
        if not isinstance(deco, ast.Call) or not deco.args:
            continue
        if not (_dotted(deco.func) or "").endswith("parametrize"):
            continue
        names = deco.args[0]
        if isinstance(names, ast.Constant) and isinstance(names.value, str):
            argnames = [n.strip() for n in names.value.split(",")]
        elif isinstance(names, (ast.Tuple, ast.List)):
            argnames = [n.value for n in names.elts if isinstance(n, ast.Constant)]
        else:
            continue
        if name in argnames and len(deco.args) > 1:
            return {
                n.value
                for n in ast.walk(deco.args[1])
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            }
    return None


def _named_session_fixture(arg, scopes):
    """True when a ``getfixturevalue`` argument names a real fixture or cannot be read."""
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value in REAL_SESSIONS
    if isinstance(arg, ast.Name):
        for func in reversed(scopes):
            values = _parametrized_strings(func, arg.id)
            if values is not None:
                return bool(values & REAL_SESSIONS)
    return True  # fail closed: an argument the census cannot read is reported


def real_use_sites(sources, names=REAL_NAMES):
    """``[(file, line, arm)]`` for every use of the real module in ``{rel: source}``.

    ``names`` is the arm-1 name set: ``REAL_NAMES`` by default, widened by the whole-tree
    test with the private conftest's real helpers (``_real_helper_names``, D-828).
    """
    found = set()
    for rel, tree in _parse(sources).items():
        for node, scopes in _walk_with_scopes(tree):
            if _named(node, names):
                found.add((rel, node.lineno, 1))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == REAL_PACKAGE or alias.name.startswith(REAL_PACKAGE + "."):
                        found.add((rel, node.lineno, 2))
                    if {alias.name.rsplit(".", 1)[-1], alias.asname} & names:
                        found.add((rel, node.lineno, 1))
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level == 0 and (
                    module == REAL_PACKAGE or module.startswith(REAL_PACKAGE + ".")
                ):
                    found.add((rel, node.lineno, 2))
                if any({a.name, a.asname} & names for a in node.names):
                    found.add((rel, node.lineno, 1))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                if set(_params(node)) & REAL_SESSIONS:
                    found.add((rel, node.lineno, 3))
            elif isinstance(node, ast.Call):
                called = _dotted(node.func) or ""
                if called.endswith("." + _GETVALUE) and node.args:
                    if _named_session_fixture(node.args[0], scopes):
                        found.add((rel, node.lineno, 3))
                elif called.endswith(_USE) and any(
                    isinstance(a, ast.Constant) and a.value in REAL_SESSIONS for a in node.args
                ):
                    found.add((rel, node.lineno, 3))
    return sorted(found)


# --- arm 4: reads of the capture folder ----------------------------------------------


def _named(node, names):
    """True for a Name or Attribute whose identifier is in ``names``."""
    return (isinstance(node, ast.Name) and node.id in names) or (
        isinstance(node, ast.Attribute) and node.attr in names
    )


def _carries_segment(node):
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and SEG in node.value.split("/")
    )


def _bare_leading_segment(node):
    """True for a literal (or ``+``/f-string built from one) whose first segment is SEG."""
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        node = node.left
    if isinstance(node, ast.JoinedStr) and node.values:
        node = node.values[0]
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.split("/", 1)[0] == SEG
    )


def _function_bindings(func):
    """Simple Name bindings anywhere in ``func``: ``{name: [value nodes]}``."""
    out = {}
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out.setdefault(target.id, []).append(node.value)
        elif (
            isinstance(node, (ast.AnnAssign, ast.NamedExpr))
            and node.value
            and isinstance(node.target, ast.Name)
        ):
            out.setdefault(node.target.id, []).append(node.value)
    return out


def _module_assignments(tree):
    out = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    out.setdefault(target.id, []).append(stmt.value)
        elif isinstance(stmt, ast.AnnAssign) and stmt.value and isinstance(stmt.target, ast.Name):
            out.setdefault(stmt.target.id, []).append(stmt.value)
    return out


def _combine(kinds):
    kinds = set(kinds)
    if not kinds:
        return UNRESOLVED
    if REPO_ROOTED in kinds:
        return REPO_ROOTED
    if UNRESOLVED in kinds:
        return UNRESOLVED
    return TMP


class _Resolver:
    def __init__(self, tree):
        self.module = _module_assignments(tree)
        self.imports = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    self.imports[alias.asname or alias.name] = node.module or ""
        self._func_cache = {}

    def _function_bindings(self, func):
        key = id(func)
        if key not in self._func_cache:
            self._func_cache[key] = _function_bindings(func)
        return self._func_cache[key]

    def root(self, node, scopes, depth=0):
        """TMP, REPO_ROOTED or UNRESOLVED for the root of a path expression."""
        if depth > 25:
            return UNRESOLVED
        nxt = depth + 1
        if isinstance(node, ast.Name):
            return self._name(node.id, scopes, nxt)
        if isinstance(node, ast.Attribute):
            return self.root(node.value, scopes, nxt)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            return self.root(node.left, scopes, nxt)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return REPO_ROOTED  # a bare literal path is relative to the cwd
        if isinstance(node, ast.Call):
            return self._call(node, scopes, nxt)
        return UNRESOLVED

    def _name(self, name, scopes, depth):
        if name == "__file__":
            return REPO_ROOTED
        for i in range(len(scopes) - 1, -1, -1):
            func = scopes[i]
            bound = self._function_bindings(func).get(name)
            if bound:
                return _combine(self.root(v, scopes[: i + 1], depth) for v in bound)
            if name in _params(func):
                return TMP if name in _TMP_PARAMS else UNRESOLVED
        if name in self.module:
            return _combine(self.root(v, (), depth) for v in self.module[name])
        if self.imports.get(name) in _REPO_IMPORT_SOURCES:
            return REPO_ROOTED
        return UNRESOLVED

    def _call(self, node, scopes, depth):
        called = _dotted(node.func) or ""
        last = called.rsplit(".", 1)[-1]
        head = called.split(".", 1)[0]
        if head == "tempfile":
            return TMP
        if called in {"os.getcwd", "Path.cwd", "pathlib.Path.cwd"} or last == "cwd":
            return REPO_ROOTED
        if last in _PATH_CALLS and (head in _PATH_CALLS or head == "pathlib"):
            return self.root(node.args[0], scopes, depth) if node.args else REPO_ROOTED
        if called in {"os.path.join"} or (last in _PASS_THROUGH and "." not in called):
            return self.root(node.args[0], scopes, depth) if node.args else UNRESOLVED
        if called.startswith("os.") and last in _PASS_THROUGH:
            return self.root(node.args[0], scopes, depth) if node.args else UNRESOLVED
        if isinstance(node.func, ast.Attribute):
            # a method on a path-like value: tmp_path_factory.mktemp(...), REPO.resolve(),
            # tmp_path.joinpath(...)
            return self.root(node.func.value, scopes, depth)
        return UNRESOLVED


def _path_call_target(called):
    last = called.rsplit(".", 1)[-1]
    head = called.split(".", 1)[0]
    return (
        called in {"open", "io.open"}
        or (last in _PATH_CALLS and (head in _PATH_CALLS or head == "pathlib"))
        or head in {"os", "glob", "shutil"}
    )


def fixtures_reads(sources):
    """``[(file, line, 4)]`` for every repo-rooted read of the capture folder."""
    found = set()
    for rel, tree in _parse(sources).items():
        resolver = _Resolver(tree)
        for node, scopes in _walk_with_scopes(tree):
            line = getattr(node, "lineno", None)
            # (c) the folder constants, by any use
            if _named(node, FOLDER_CONSTANTS):
                found.add((rel, line, 4))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                if any({a.name, a.asname} & FOLDER_CONSTANTS for a in node.names):
                    found.add((rel, line, 4))
            # (a) a `/` chain carrying the segment, rooted in the repo
            elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                if _carries_segment(node.right) and resolver.root(node, scopes) != TMP:
                    found.add((rel, line, 4))
            elif isinstance(node, ast.Call):
                called = _dotted(node.func) or ""
                last = called.rsplit(".", 1)[-1]
                head = called.split(".", 1)[0]
                if isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
                    root, segments = node.func.value, node.args
                elif called == "os.path.join" or (
                    last in _PATH_CALLS and (head in _PATH_CALLS or head == "pathlib")
                ):
                    root, segments = (node.args[0] if node.args else None), node.args[1:]
                else:
                    root, segments = None, []
                if (
                    root is not None
                    and any(_carries_segment(a) for a in segments)
                    and resolver.root(root, scopes) != TMP
                ):
                    found.add((rel, line, 4))
                # (b) a bare cwd-relative literal passed as the path
                if _path_call_target(called) and any(
                    _bare_leading_segment(a) for a in node.args
                ):
                    found.add((rel, line, 4))
                if head == "subprocess" and any(
                    k.arg == "cwd" and _bare_leading_segment(k.value) for k in node.keywords
                ):
                    found.add((rel, line, 4))
    return sorted(found)


# --- D-824: no import-time real drive reads ------------------------------------------

#: The three drive records (R15), assembled at run time like every other needle here.
DRIVE_RECORDS = frozenset({_R.upper(), _B.upper(), _C.upper()})


def _is_record(node):
    return isinstance(node, ast.Name) and node.id in DRIVE_RECORDS


def _import_time_lines(node, out):
    """Collect lines where ``node`` evaluates a drive-record field while the module imports.

    A function or lambda body runs only when called, so it is skipped. Everything else
    at module level runs on import: plain statements, class bodies, decorators, default
    values and annotations.
    """
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        args = node.args
        evaluated = [*node.decorator_list, *args.defaults, *args.kw_defaults]
        evaluated += [a.annotation for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
        evaluated += [args.vararg and args.vararg.annotation, args.kwarg and args.kwarg.annotation]
        evaluated.append(node.returns)
        for child in evaluated:
            if child is not None:
                _import_time_lines(child, out)
        return
    if isinstance(node, ast.Lambda):
        for child in (*node.args.defaults, *node.args.kw_defaults):
            if child is not None:
                _import_time_lines(child, out)
        return
    read = (
        (isinstance(node, (ast.Attribute, ast.Subscript)) and _is_record(node.value))
        or (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and node.args
            and _is_record(node.args[0])
        )
    )
    if read:
        out.append(node.lineno)
    for child in ast.iter_child_nodes(node):
        _import_time_lines(child, out)


def import_time_reads(sources):
    """``[(file, line)]`` for every drive-record field read that runs at import (D-824)."""
    hits = []
    for rel, tree in _parse(sources).items():
        lines = []
        for statement in tree.body:
            _import_time_lines(statement, lines)
        hits.extend((rel, line) for line in sorted(set(lines)))
    return hits


# --- planted controls ----------------------------------------------------------------


def _one(source):
    return {"planted.py": source}


def test_arm_1_reports_a_real_module_name():
    guard = "require" + "_fixture"
    record = _R.upper()
    old = "LO" + "GAN"
    planted = _one(
        f"from conftest import {guard}\n"
        "def test_x():\n"
        f"    {guard}({record})\n"
        f"    return mod.{old}\n"
    )
    assert real_use_sites(planted) == [
        ("planted.py", 1, 1),
        ("planted.py", 3, 1),
        ("planted.py", 4, 1),
    ]


def test_arm_2_reports_an_import_of_the_real_package():
    pkg = REAL_PACKAGE
    planted = _one(
        f"import {pkg}.drives\n"
        f"from {pkg}.conftest import x\n"
        f"from {pkg} import drives\n"
        f"import {pkg}\n"
        "import realtime\n"
    )
    assert real_use_sites(planted) == [
        ("planted.py", 1, 2),
        ("planted.py", 2, 2),
        ("planted.py", 3, 2),
        ("planted.py", 4, 2),
    ]


def test_arm_3_reports_a_real_session_parameter():
    name = _R + "_con"
    planted = _one(f"def test_x(tmp_path, {name}):\n    return {name}\n")
    assert real_use_sites(planted) == [("planted.py", 1, 3)]


def test_arm_3_reports_a_getfixturevalue_string_literal_and_parametrized():
    planted = _one(
        "import pytest\n"
        "def test_a(request):\n"
        f"    return request.{_GETVALUE}({_B!r})\n"
        f"@pytest.mark.parametrize('which', ['synthetic', {_C!r}])\n"
        "def test_b(request, which):\n"
        f"    return request.{_GETVALUE}(which)\n"
        "def test_c(request, name):\n"
        f"    return request.{_GETVALUE}(name)\n"
        "@pytest.mark.parametrize('which', ['two_session_db'])\n"
        "def test_d(request, which):\n"
        f"    return request.{_GETVALUE}(which)\n"
    )
    # test_c's argument cannot be read, so it is reported (fail closed); test_d is synthetic
    assert real_use_sites(planted) == [
        ("planted.py", 3, 3),
        ("planted.py", 6, 3),
        ("planted.py", 8, 3),
    ]


def test_arm_3_reports_a_use_mark_string():
    planted = _one(
        "import pytest\n"
        f"@pytest.mark.{_USE}({_C!r})\n"
        "def test_x():\n"
        "    pass\n"
    )
    assert real_use_sites(planted) == [("planted.py", 2, 3)]


def test_arm_4_reports_repo_rooted_paths():
    planted = _one(
        "from pathlib import Path\n"
        "from conftest import REPO\n"
        f"A = REPO / {SEG!r}\n"
        f"B = Path(__file__).parent.parent / {SEG!r} / 'x'\n"
        "def read():\n"
        f"    return open({SEG!r} + '/x')\n"
        "def local():\n"
        "    root = REPO\n"
        f"    return root / {SEG!r}\n"
        "def cwd():\n"
        f"    return Path.cwd() / {SEG!r}\n"
        "def unknown(where):\n"
        f"    return where / {SEG!r}\n"
        f"C = Path({(SEG + '/x')!r})\n"
    )
    assert [line for _, line, _ in fixtures_reads(planted)] == [3, 4, 6, 9, 11, 13, 14]


def test_arm_4_reports_the_folder_constants():
    constant = SEG.upper()
    planted = _one(
        f"from conftest import {constant}\n"
        f"def test_x():\n"
        f"    return {constant}.exists()\n"
    )
    assert fixtures_reads(planted) == [("planted.py", 1, 4), ("planted.py", 3, 4)]


def test_arm_4_passes_tmp_rooted_plants():
    planted = _one(
        "import tempfile\n"
        "from pathlib import Path\n"
        "def test_a(tmp_path):\n"
        f"    return tmp_path / {SEG!r}\n"
        "def test_b(tmp_path):\n"
        "    repo = tmp_path / 'src'\n"
        f"    return repo / {SEG!r} / 'a.cap'\n"
        "def test_c(tmp_path_factory):\n"
        f"    return tmp_path_factory.mktemp('x') / {SEG!r}\n"
        "def test_d():\n"
        f"    return Path(tempfile.mkdtemp()) / {SEG!r}\n"
        "def test_e(tmpdir):\n"
        f"    return tmpdir.joinpath({SEG!r})\n"
    )
    assert fixtures_reads(planted) == []


def test_import_time_reads_reports_every_import_time_shape():
    ref, drive_b, drive_c = _R.upper(), _B.upper(), _C.upper()
    planted = _one(
        f"STAMP = {ref}.stamp\n"
        f"FOLDER = {drive_b}[0]\n"
        f"NAME = getattr({drive_c}, 'name')\n"
        f"@pytest.mark.parametrize('x', [{ref}.dir])\n"
        "def test_x(x):\n"
        "    return x\n"
        f"def helper(name={ref}.name):\n"
        "    return name\n"
        "class Pins:\n"
        f"    WHEN = {drive_b}.stamp\n"
        f"ROWS = [{drive_c}.name for _ in range(2)]\n"
    )
    assert import_time_reads(planted) == [
        ("planted.py", 1),
        ("planted.py", 2),
        ("planted.py", 3),
        ("planted.py", 4),
        ("planted.py", 7),
        ("planted.py", 10),
        ("planted.py", 11),
    ]


def test_import_time_reads_passes_reads_that_run_only_when_called():
    ref, drive_b = _R.upper(), _B.upper()
    planted = _one(
        "def stamp():\n"
        f"    return {ref}.stamp\n"
        "async def name():\n"
        f"    return {drive_b}.name\n"
        f"folder = lambda: {ref}.dir\n"
        "class Pins:\n"
        "    def when(self):\n"
        f"        return {drive_b}.stamp\n"
        f"RECORDS = ({ref}, {drive_b})\n"
    )
    assert import_time_reads(planted) == []


def test_a_synthetic_test_is_reported_by_no_arm():
    planted = _one(
        "from conftest import synthetic_bssid\n"
        "def test_synthetic(tmp_path):\n"
        "    out = tmp_path / 'session'\n"
        "    out.mkdir()\n"
        "    (out / 'a.csv').write_text(synthetic_bssid(1))\n"
        "    return out\n"
    )
    assert real_use_sites(planted) == []
    assert fixtures_reads(planted) == []


# --- the whole tree ------------------------------------------------------------------

#: The private conftest (D-775). Absent from the public export, which excludes tests/real/.
PRIVATE_CONFTEST = TESTS / REAL_PACKAGE / "conftest.py"


def _real_helper_names(path=PRIVATE_CONFTEST):
    """The private conftest's real helpers: its top-level functions named ``real_*`` or
    ``load_real_*`` (D-828). Derived at run time, so no helper name is written here.

    Empty when the file is absent, as in the public tree, where no published module can
    import those names anyway. The exactly-three check and the planted control live in the
    private ``tests/real/test_real_split_census_real.py``, which always has the file.
    """
    if not path.is_file():
        return frozenset()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    prefixes = (REAL_PACKAGE + "_", "load_" + REAL_PACKAGE + "_")
    return frozenset(
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith(prefixes)
    )



def _published_sources():
    """``{rel: source}`` for ``tests/*.py`` (``tests/conftest.py`` included, never ``tests/real/``)."""
    sources = {
        f"tests/{p.name}": p.read_text(encoding="utf-8") for p in sorted(TESTS.glob("*.py"))
    }
    assert "tests/conftest.py" in sources
    assert len(sources) > 100, f"census is blind: only {len(sources)} files read"
    return sources


def test_this_census_is_not_its_own_hit():
    me = {"tests/test_real_split_census.py": pathlib.Path(__file__).read_text(encoding="utf-8")}
    assert real_use_sites(me) == []
    assert fixtures_reads(me) == []
    assert import_time_reads(me) == []


def test_no_published_test_reads_fixtures():
    hits = fixtures_reads(_published_sources())
    assert not hits, f"{len(hits)} repo-rooted capture-folder reads: {[h[:2] for h in hits]}"


def test_no_published_module_reads_a_drive_record_at_import():
    hits = import_time_reads(_published_sources())
    assert not hits, f"{len(hits)} import-time drive-record reads (D-824): {hits}"


def test_no_published_test_uses_the_real_module():
    hits = real_use_sites(_published_sources(), REAL_NAMES | _real_helper_names())
    assert not hits, f"{len(hits)} real-module uses: {hits}"
