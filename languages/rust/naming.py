"""Paths of the Rust modules of a translated C, C++ or Python project: src/<folders>/<file>.rs, inside one library crate.

A segment must be a Rust identifier. Names that would mean something else in the crate are renamed with
a `_c` suffix: a keyword, `lib` (the root of the crate), `main` (src/main.rs is a program for Cargo), `std`, `core` and `alloc` (crates of the
standard library), a top-level folder `bin` (the folder of the programs), and a file whose name is
also the name of a folder (both would be the same module). From Python, a top-level file `pyrt` is
renamed too: src/pyrt.rs is the module that reproduces Python's semantics.
"""

from __future__ import annotations

import posixpath
import re

from .generator import KEYWORDS, RESERVED

_CLASHES = frozenset({"std", "core", "alloc", "lib", "main"})


def _segment(name: str) -> str:
    segment = re.sub(r"\W", "_", name)
    if not segment or segment[0].isdigit():
        segment = f"m_{segment}"
    if segment in KEYWORDS or segment in RESERVED or segment in _CLASHES:
        segment += "_c"
    return segment


def rust_paths(paths: list[str], python: bool = False) -> tuple[dict[str, str], dict[str, str]]:
    """Source path -> target path, and source path -> reason of a renaming."""
    directories = {posixpath.dirname(p) for p in paths}
    directories |= {d for p in directories for d in _parents(p)}
    targets: dict[str, str] = {}
    renamed: dict[str, str] = {}
    for path in sorted(paths):
        stem = posixpath.splitext(path)[0]
        original = stem.split("/")
        segments = [_segment(s) for s in original]
        if len(segments) > 1 and segments[0] == "bin":
            segments[0] = "bin_c"
        if python and segments[0] == "pyrt":
            segments[0] = "pyrt_c"
        if stem in directories:
            segments[-1] += "_c"
        if segments != original:
            renamed[path] = "Nom de module invalide en Rust, réservé, ou identique à celui d'un dossier"
        targets[path] = "src/" + "/".join(segments) + ".rs"
    return targets, renamed


def _parents(path: str) -> list[str]:
    found = []
    while path:
        found.append(path)
        path = posixpath.dirname(path)
    return found
