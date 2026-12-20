"""Project-level IR: symbols and relations shared by several IRModule documents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .schema import CURRENT_IR_VERSION, generate_stable_id


def symbol_id(module_path: str, name: str) -> str:
    """Stable identifier of a top-level symbol, independent of its position in the file."""
    return generate_stable_id("symbol", name, module_path)


@dataclass(frozen=True)
class IRSymbol:
    id: str
    name: str
    kind: str
    module_path: str
    line: int
    exported: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "kind": self.kind, "module_path": self.module_path,
            "line": self.line, "exported": self.exported,
        }


@dataclass(frozen=True)
class IRModuleRelation:
    """`source` uses `symbol_ref` (or the whole module) from `target`."""

    source: str
    target: str
    symbol_ref: str | None = None
    via: str | None = None  # re-exporting module crossed to reach the definition

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source, "target": self.target, "symbol_ref": self.symbol_ref, "via": self.via}


@dataclass(frozen=True)
class IRProject:
    """Index linking the IR modules of one project."""

    source_language: str
    target_language: str
    module_paths: tuple[str, ...]
    symbols: tuple[IRSymbol, ...]
    relations: tuple[IRModuleRelation, ...]
    schema_version: str = CURRENT_IR_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "module_paths": list(self.module_paths),
            "symbols": [s.to_dict() for s in self.symbols],
            "relations": [r.to_dict() for r in self.relations],
        }

    def broken_references(self) -> list[str]:
        """Relations pointing at a symbol or module missing from the index."""
        known = {s.id for s in self.symbols}
        paths = set(self.module_paths)
        return [
            f"{r.source} -> {r.target}"
            for r in self.relations
            if r.target not in paths or r.symbol_ref is not None and r.symbol_ref not in known
        ]
