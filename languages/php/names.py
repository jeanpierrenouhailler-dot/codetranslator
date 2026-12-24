"""Python names of PHP names. Pure functions: the validator applies them too, to call a translated function."""

from __future__ import annotations

import builtins
import keyword

# The names Python reserves, and those the helpers of a translated module use (languages/python/phprt.py).
RUNTIME_NAMES = frozenset({
    "Throwable", "PhpException", "PhpError", "PhpTypeError", "PhpValueError", "PhpArithmeticError", "DivisionByZeroError",
    "ArgumentCountError", "UnhandledMatchError", "ErrorException", "RuntimeException", "LogicException", "JsonException",
    "OutOfBoundsException", "OverflowException", "RangeException", "UnderflowException", "UnexpectedValueException",
    "BadFunctionCallException", "BadMethodCallException", "DomainException", "InvalidArgumentException", "LengthException",
    "OutOfRangeException", "PhpAssertionError",
})
RESERVED = frozenset(keyword.kwlist) | frozenset(keyword.softkwlist) - {"_"} | frozenset(dir(builtins)) | RUNTIME_NAMES
# The Python classes of PHP's exceptions whose name is taken by Python (Exception, TypeError…).
EXCEPTION_CLASSES = {
    "Throwable": "Throwable", "Exception": "PhpException", "Error": "PhpError", "TypeError": "PhpTypeError",
    "ValueError": "PhpValueError", "ArithmeticError": "PhpArithmeticError", "AssertionError": "PhpAssertionError",
    **{name: name for name in RUNTIME_NAMES if not name.startswith("Php") and name != "Throwable"},
}


def python_function_name(name: str) -> str:
    """A function keeps its name; a name Python reserves (sum, filter, print…) gets a final `_`."""
    return f"{name}_" if name in RESERVED or name.startswith("_php") or name.startswith("_Php") else name


def free_name(name: str, taken: set[str]) -> str:
    """`name`, or `name_2`, `name_3`… : the first one that is neither reserved nor taken."""
    base = f"v{name}" if name.startswith(("_php", "_Php")) else name
    if base in RESERVED:
        base += "_"
    candidate, number = base, 1
    while candidate in taken or candidate in RESERVED:
        number += 1
        candidate = f"{base}_{number}"
    return candidate
