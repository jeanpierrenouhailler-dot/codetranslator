"""Python names of Perl names. Pure functions: the validator applies them too, to call a translated sub."""

from __future__ import annotations

import builtins
import keyword

# The names Python reserves, and those of the helpers a translated module defines (languages/python/plrt.py).
RESERVED = frozenset(keyword.kwlist) | frozenset(keyword.softkwlist) - {"_"} | frozenset(dir(builtins))


def python_function_name(name: str) -> str:
    """A sub keeps its name; a name Python reserves (print, max, sum…) gets a final `_`."""
    return f"{name}_" if name in RESERVED or name.startswith("_pl_") else name


def free_name(name: str, taken: set[str]) -> str:
    """`name`, or `name_2`, `name_3`… : the first one that is neither reserved nor taken."""
    base = f"user{name}" if name.startswith("_pl_") else name
    if base in RESERVED:
        base += "_"
    candidate, number = base, 1
    while candidate in taken or candidate in RESERVED:
        number += 1
        candidate = f"{base}_{number}"
    return candidate


def module_alias(package: str) -> str:
    """The Python name of a Perl package used with its full name (Text::Util::f -> Text_Util.f)."""
    return package.replace("::", "_")
