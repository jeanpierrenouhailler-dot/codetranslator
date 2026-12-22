"""C++ names: keywords, and the namespace of each module (one namespace per Python module path)."""

from __future__ import annotations

import errno
import posixpath
import re

CPP_KEYWORDS = frozenset(
    """alignas alignof and and_eq asm auto bitand bitor bool break case catch char char8_t char16_t char32_t class
    compl concept const consteval constexpr constinit const_cast continue co_await co_return co_yield decltype default
    delete do double dynamic_cast else enum explicit export extern false float for friend goto if inline int long
    mutable namespace new noexcept not not_eq nullptr operator or or_eq private protected public register
    reinterpret_cast requires return short signed sizeof static static_assert static_cast struct switch template this
    thread_local throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while xor
    xor_eq final override import module""".split()
)
# Names the generated code uses in a module namespace: a module cannot define them.
CPP_RESERVED = frozenset({"std", "pyrt", "run_main", "module_init_"})
# Global names a namespace cannot take: the launchers' main(), the conformance harness.
_GLOBAL = frozenset({"main", "harness"})
# Macros of the C library headers the generated code includes: a name equal to one would be replaced.
CPP_MACROS = frozenset(
    """NULL EOF BUFSIZ FILENAME_MAX FOPEN_MAX L_tmpnam SEEK_CUR SEEK_END SEEK_SET TMP_MAX stdin stdout stderr errno
    HUGE_VAL HUGE_VALF HUGE_VALL INFINITY NAN FP_INFINITE FP_NAN FP_NORMAL FP_SUBNORMAL FP_ZERO FP_FAST_FMA FP_FAST_FMAF
    FP_FAST_FMAL FP_ILOGB0 FP_ILOGBNAN MATH_ERRNO MATH_ERREXCEPT math_errhandling EXIT_SUCCESS EXIT_FAILURE RAND_MAX
    MB_CUR_MAX assert offsetof SIZE_MAX""".split()
) | frozenset(errno.errorcode.values())
_MACRO_PATTERN = re.compile(
    r"U?INT(?:_LEAST|_FAST)?\d+_(?:MAX|MIN|C)|U?INTMAX_(?:MAX|MIN|C)|U?INTPTR_(?:MAX|MIN)|PTRDIFF_(?:MAX|MIN)"
    r"|SIG_ATOMIC_(?:MAX|MIN)|WCHAR_(?:MAX|MIN)|WINT_(?:MAX|MIN)|(?:PRI|SCN)\w+"
)
# Temporaries of the generated code: stem_<number>_
_TEMPORARY = re.compile(r"\w+_\d+_")


def reserved_reason(name: str) -> str | None:
    """Why `name` cannot be declared in the generated C++, or None."""
    if name in CPP_KEYWORDS:
        return "un mot réservé en C++"
    if name in CPP_RESERVED:
        return "un nom utilisé par le code C++ généré"
    if name in CPP_MACROS or _MACRO_PATTERN.fullmatch(name):
        return "le nom d'une macro de la bibliothèque C"
    if _TEMPORARY.fullmatch(name):
        return "de la forme des variables temporaires du code C++ généré (nom_1_)"
    return None


def segment(name: str) -> str:
    """A path segment as a namespace name: valid, and clear of keywords and of the global `main`."""
    name = re.sub(r"\W", "_", name)
    if name == "__main__":
        name = "main_"
    if not name or name[0].isdigit():
        name = f"m_{name}"
    return f"{name}_" if reserved_reason(name) or name in _GLOBAL or name.startswith("__") else name


def namespace(path: str) -> str:
    """`pkg/utils.py` or `pkg/utils.hpp` -> `pkg::utils`; `pkg/__init__.py` -> `pkg`."""
    stem = posixpath.splitext(path)[0]
    parts = [p for p in stem.split("/") if p and p != "."]
    if parts and parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    return "::".join(segment(p) for p in parts) or "module_"


def header(path: str) -> str:
    """Target path of a Python module: the same folders, .hpp."""
    return posixpath.splitext(path)[0] + ".hpp"
