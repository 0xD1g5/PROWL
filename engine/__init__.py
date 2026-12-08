"""PROWL ingest engine. Exports are lazy because an eager import here re-triggers runpy's double-import warning under `python -m engine.ingest`."""
import importlib

__all__ = ["ingest_session", "interpolate_positions"]


def __getattr__(name):
    # Invariant: no exported name may equal a submodule name. This hook runs only
    # when an attribute is ABSENT, and importing a submodule binds it onto the
    # package, so caching cannot rescue a colliding export -- the name must differ.
    # That invariant is guarded by test_no_export_name_shadows_a_submodule.
    #
    # `engine.interpolate` is the SUBMODULE, under every import order: import it
    # for MAX_GAP_S, MAX_IMPLIED_MPH and STRAIGHT_RATIO. The interpolation entry
    # point is `engine.interpolate_positions`. This hook deliberately makes no
    # promise about a pointed error on the retired call site -- it cannot keep
    # one, because resolving the export binds the submodule onto the package and
    # the hook is then never consulted for that name again.
    if name == "ingest_session":
        from .ingest import ingest_session
        globals()["ingest_session"] = ingest_session
        return ingest_session
    if name == "interpolate_positions":
        from .interpolate import interpolate
        globals()["interpolate_positions"] = interpolate
        return interpolate
    if name == "interpolate":
        # NOT `from . import interpolate`: that form resolves through getattr on
        # the package, which on the COLD path re-enters this very function and
        # recurses until the stack blows. import_module registers the submodule
        # in sys.modules and binds it onto the parent directly, with no getattr
        # round trip, so it is correct cold, warm and submodule-first alike.
        return importlib.import_module(".interpolate", __name__)
    raise AttributeError(f"module 'engine' has no attribute {name!r}")
