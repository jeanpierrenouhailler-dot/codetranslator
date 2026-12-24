"""Python names of Ruby names. Pure functions: the validator applies them too, to call a translated method."""

from __future__ import annotations

import builtins
import keyword
import unicodedata

# The names a translated module defines for itself (languages/python/rbrt.py) or that Python reserves.
RUNTIME_CLASSES = frozenset({"StandardError", "ArgumentError", "NoMethodError", "RangeError", "FloatDomainError"})
RESERVED = frozenset(keyword.kwlist) | frozenset(keyword.softkwlist) - {"_"} | frozenset(dir(builtins)) | RUNTIME_CLASSES


def python_function_name(name: str) -> str:
    """`valid?` -> `is_valid` (`is_even?` -> `is_even`); a name Python reserves gets a final `_`."""
    if name.endswith("?"):
        stem = name[:-1]
        name = stem if stem.startswith(("is_", "has_", "can_")) else f"is_{stem}"
    return f"{name}_" if name in RESERVED else name


def python_identifier_ok(name: str) -> bool:
    """Python reads identifiers in NFKC form: two different Ruby names must not become one."""
    return unicodedata.normalize("NFKC", name) == name and name.isidentifier()


def free_name(name: str, taken: set[str]) -> str:
    """`name`, or `name_`, `name__`… : the first one that is neither reserved nor taken."""
    candidate = f"user{name}" if name.startswith("_rb_") else name
    while candidate in RESERVED or candidate in taken or candidate.startswith("_rb_"):
        candidate += "_"
    return candidate
