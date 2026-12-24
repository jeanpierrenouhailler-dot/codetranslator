"""Language-neutral outline of a source file: imports, symbols, entry points.

Outlines are extracted independently from the IR, so files that cannot be
translated still take part in the dependency graph and the project report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RawImport:
    """One import directive exactly as written in the source."""

    specifier: str
    kind: str  # symbols | namespace | default | side_effect | wildcard | dynamic
    line: int
    level: int = 0
    names: tuple[tuple[str, str], ...] = ()  # (imported name, local name)
    alias: str | None = None

    @property
    def display(self) -> str:
        # Perl: "lib;.;Outils" (the folders of use lib, then the module) is shown as the module.
        return "." * self.level + self.specifier.rsplit(";", 1)[-1]


@dataclass(frozen=True)
class OutlineSymbol:
    """Top-level declaration."""

    name: str
    kind: str  # function | class | constant | variable | interface | type | enum
    line: int
    exported: bool = True
    signature: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "line": self.line, "exported": self.exported, "signature": self.signature}


@dataclass(frozen=True)
class ModuleOutline:
    path: str
    imports: tuple[RawImport, ...] = ()
    symbols: tuple[OutlineSymbol, ...] = ()
    has_main_guard: bool = False
    has_top_level_code: bool = False
    has_dynamic_import: bool = False
    used_members: dict[str, tuple[str, ...]] = field(default_factory=dict)  # local name -> members
    parse_error: str | None = None

    def symbol(self, name: str) -> OutlineSymbol | None:
        return next((s for s in self.symbols if s.name == name), None)
