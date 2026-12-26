"""Java names of C# members: methods and fields in camelCase (Java's convention), locals kept, keywords escaped.

The rule depends on the name alone, so that every file of a project names a member of another file the same way;
the front end refuses a class whose members would take the same Java name.
"""

from __future__ import annotations

import re

from languages.java.naming import JAVA_KEYWORDS

# Methods of java.lang.Object and java.lang.Throwable a translated method must not redefine by accident: the C# name
# is kept as it is written (Wait stays Wait).
RESERVED_METHODS = frozenset({
    "wait", "notify", "notifyAll", "getClass", "clone", "finalize", "hashCode", "equals", "toString", "main",
    "getMessage", "getLocalizedMessage", "getCause", "initCause", "fillInStackTrace", "printStackTrace", "getStackTrace",
    "setStackTrace", "addSuppressed", "getSuppressed",
})


def camel(name: str) -> str:
    """`Count` -> `count`, `HTMLText` -> `htmlText`, `IO` -> `IO` (an acronym alone stays), `_x` -> `_x`."""
    if not name or not name[0].isupper():
        return name
    if re.fullmatch(r"[A-Z0-9_]+", name):
        return name if len(name) > 1 else name.lower()
    run = re.match(r"[A-Z]+", name)
    assert run is not None
    upper = run.group(0)
    if len(upper) == 1:
        return name[0].lower() + name[1:]
    if len(upper) == len(name):
        return name.lower()
    return upper[:-1].lower() + name[len(upper) - 1:]


def java_local(name: str) -> str:
    return name + "_" if name in JAVA_KEYWORDS else name


def java_method(name: str) -> str:
    """The Java name of a C# method (Main and toString keep theirs)."""
    if name in ("Main", "toString", "<init>"):
        return name
    result = camel(name)
    if result in RESERVED_METHODS:
        return name
    return java_local(result)


def java_field(name: str) -> str:
    return java_local(camel(name))
