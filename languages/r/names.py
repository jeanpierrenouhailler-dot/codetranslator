"""Python names of R names. Pure functions: the validator applies them too, to call a translated function."""

from __future__ import annotations

import builtins
import keyword

RESERVED = frozenset(keyword.kwlist) | frozenset(keyword.softkwlist) - {"_"} | frozenset(dir(builtins))


def _plain(name: str) -> str:
    text = name.replace(".", "_")
    if not text or text[0].isdigit():
        text = "v" + text
    if not text.isidentifier():
        text = "".join(c if c.isalnum() or c == "_" else "_" for c in text)
        if not text.isidentifier():
            text = "v_" + text
    if text.startswith(("_r_", "_R", "_NA")):
        text = "v" + text
    return text


def python_function_name(name: str) -> str:
    """An R function's Python name: `.` becomes `_`; a name Python reserves (sum, print…) gets a final `_`."""
    text = _plain(name)
    return f"{text}_" if text in RESERVED else text


def python_argument_name(name: str) -> str:
    """The Python keyword of an R argument name (na.rm → na_rm, from → from_), as the helpers of rrt.py spell them."""
    text = name.replace(".", "_")
    if text.startswith(("_r_", "_R", "_NA")):
        text = "v" + text
    return f"{text}_" if keyword.iskeyword(text) or keyword.issoftkeyword(text) and text != "_" else text


def free_name(name: str, taken: set[str]) -> str:
    """The Python name of an R variable: `name`, or `name_2`, `name_3`… : the first one neither reserved nor taken."""
    base = _plain(name)
    if base in RESERVED:
        base += "_"
    candidate, number = base, 1
    while candidate in taken or candidate in RESERVED:
        number += 1
        candidate = f"{base}_{number}"
    return candidate
