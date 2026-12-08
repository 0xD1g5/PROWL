"""PROWL's web layer: the FastAPI application and the services behind it.

The package is named ``backend`` because spec section 4 and ``PROJECT.md`` name it
that, and a package whose name disagrees with the document that specifies it costs
more in every later reading than it saves here.

**The name is not the guard; the test is.** A PyPI distribution named ``backend``
EXISTS (measured: HTTP 200), and the editable install's ``_EditableFinder`` is
APPENDED to ``sys.meta_path`` -- the measured order is
``BuiltinImporter, FrozenImporter, PathFinder, _EditableFinder`` -- so ``PathFinder``
consults site-packages FIRST and a distribution owning this top-level name would WIN
the import, silently, with every test still green against someone else's code. That
is the same hazard ``prowl_guards`` renamed its way around; here the name is fixed by
the spec, so provenance is pinned by measurement instead:
``tests/test_backend_config.py::test_backend_resolves_inside_the_repo`` asserts
``backend.__file__`` resolves inside this repository, and it runs from a cwd that is
NOT the repository root, because the repo root is not on ``sys.path`` and a test run
from inside the tree would pass on the strength of ``''`` alone.

``pyproject.toml`` lists ``backend`` in ``[tool.setuptools] packages`` alongside
``engine``, which is what regenerates the editable finder's ``MAPPING`` and makes
``import backend`` resolve from any working directory. That list is STATIC: a
subpackage would have to be named explicitly, and at dev time the finder resolves
immediate children through ``PathFinder`` regardless -- so a missing entry would work
locally and be ABSENT from a built wheel. The layout here is therefore deliberately
FLAT: ``backend/*.py`` only, no subdirectories.

There is deliberately no lazy ``__getattr__`` and no ``__all__``. ``engine/__init__.py``
carries that machinery to solve a problem this package does not have (its
``interpolate`` submodule collided with an exported name, and the ``from . import sub``
form recursed through ``__getattr__`` on the cold path until the stack blew -- shipped
in ``ba5847``, corrected in ``42be648``). Copying the pattern would import the hazard
along with it. If an export is ever added here it must not equal a submodule name --
``app``, ``config``, ``db``, ``models``, ``queries``, ``schemas``, ``staging``,
``limits``, ``ingest_service`` -- which is the invariant
``test_no_export_name_shadows_a_submodule`` already pins for ``engine``, and which
holds vacuously while ``__all__`` is absent.
"""
