from importlib.util import find_spec

from .lark import (
    linetrig_parser,
    nquads_parser,
    ntriples_parser,
    turtle_parser,
)

__all__ = ["ntriples_parser", "nquads_parser", "linetrig_parser", "turtle_parser"]

_JSONLD_EXPORTS = (
    "Diagnostic",
    "JSONLDError",
    "JSONLDParser",
    "Location",
    "jsonld_parser",
    "requests_loader",
    "soup_elements",
)
if find_spec("jiter") is not None:
    __all__.extend(_JSONLD_EXPORTS)


def __getattr__(name):
    if name in _JSONLD_EXPORTS:
        from . import jsonld

        return getattr(jsonld, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
