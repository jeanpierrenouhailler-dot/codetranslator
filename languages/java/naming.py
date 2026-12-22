"""Java names derived from Python module paths."""

from __future__ import annotations

import posixpath
import re

# Java keywords and literals, plus `_`: none can name a variable, a parameter or a method.
JAVA_KEYWORDS = frozenset({
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class", "const", "continue", "default",
    "do", "double", "else", "enum", "extends", "final", "finally", "float", "for", "goto", "if", "implements", "import",
    "instanceof", "int", "interface", "long", "native", "new", "package", "private", "protected", "public", "return",
    "short", "static", "strictfp", "super", "switch", "synchronized", "this", "throw", "throws", "transient", "try",
    "void", "volatile", "while", "true", "false", "null", "_", "record", "yield", "sealed", "permits", "non-sealed",
})
# Classes the generated code names: a declaration with one of these names would hide it.
JAVA_CLASSES = frozenset({
    "Math", "List", "ArrayList", "String", "System", "Object", "Long", "Double", "Boolean", "Integer", "Character",
    "Iterable", "Iterator", "Arrays", "Objects", "Collection", "StringBuilder", "BigDecimal", "Number",
    "IllegalArgumentException", "ArithmeticException", "IndexOutOfBoundsException", "ClassCastException",
    "IllegalStateException", "UnsupportedOperationException", "RuntimeException", "AssertionError", "NoSuchElementException",
})


def class_name(module: str) -> str:
    """PascalCase class name of a module: `test_operations` -> `TestOperations`. Idempotent."""
    parts = [p for p in re.split(r"[^\w]|_", module) if p]
    name = "".join(p[0].upper() + p[1:] for p in parts) or "Module"
    if name[0].isdigit():
        name = f"M{name}"
    return f"{name}Module" if name in JAVA_CLASSES else name


def module_class(path: str) -> str:
    """Class of a Python module path: `pkg/__init__.py` is named after its package."""
    stem = posixpath.splitext(posixpath.basename(path))[0]
    if stem in ("__init__", "__main__"):
        parent = posixpath.basename(posixpath.dirname(path)) or "package"
        stem = parent if stem == "__init__" else f"{parent}_main"
    return class_name(stem)
