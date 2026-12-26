"""Python names of MATLAB names. Pure functions: the validator applies them too, to call a translated function."""

from __future__ import annotations

import builtins
import keyword

RESERVED = frozenset(keyword.kwlist) | frozenset(keyword.softkwlist) - {"_"} | frozenset(dir(builtins)) | {"nargout", "varargin"}


def python_name(name: str) -> str:
    """A MATLAB variable or function's Python name: itself, or with a final `_` when Python reserves it (sum, print…)."""
    return f"{name}_" if name in RESERVED else name


def free_name(name: str, taken: set[str]) -> str:
    """`name`, or `name_2`, `name_3`… : the first one neither reserved nor taken."""
    base = python_name(name)
    candidate, number = base, 1
    while candidate in taken or candidate in RESERVED:
        number += 1
        candidate = f"{base}_{number}"
    return candidate
