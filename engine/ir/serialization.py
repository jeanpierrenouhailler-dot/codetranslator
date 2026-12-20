"""Deterministic JSON serialization, deserialization, and schema migration for IR."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from engine.diagnostics.errors import IRValidationError

from .schema import CURRENT_IR_VERSION, IRModule
from .validation import validate_module

MigrationFn = Callable[[dict[str, Any]], dict[str, Any]]
_MIGRATIONS: dict[tuple[str, str], MigrationFn] = {}


def register_migration(from_version: str, to_version: str, fn: MigrationFn) -> None:
    """Register a forward migration step between two IR schema versions."""
    _MIGRATIONS[(from_version, to_version)] = fn


def _migrate_0_1_0_to_0_2_0(payload: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(payload)
    migrated.setdefault("statements", [])
    migrated.setdefault("comments", [])
    return migrated


register_migration("0.1.0", "0.2.0", _migrate_0_1_0_to_0_2_0)


def _migrate_0_2_0_to_0_3_0(payload: dict[str, Any]) -> dict[str, Any]:
    """Rebuild import bindings from the plain symbol list; other additions default."""
    migrated = dict(payload)
    migrated.setdefault("entry_statements", [])
    imports = []
    for imp in migrated.get("imports", []) or []:
        imp = dict(imp)
        symbols = imp.get("symbols", []) or []
        imp.setdefault("import_kind", "symbols" if symbols else "namespace")
        imp.setdefault("bindings", [{"name": s, "local_name": s, "symbol_ref": None} for s in symbols])
        imports.append(imp)
    migrated["imports"] = imports
    return migrated


register_migration("0.2.0", "0.3.0", _migrate_0_2_0_to_0_3_0)


def migrate_ir_dict(payload: dict[str, Any], target_version: str = CURRENT_IR_VERSION) -> dict[str, Any]:
    """Apply registered schema migrations until reaching target_version."""
    current = dict(payload)
    version = str(current.get("schema_version", ""))
    visited: set[str] = set()

    while version != target_version:
        if version in visited:
            raise IRValidationError(f"Cyclic migration detected at version '{version}'")
        visited.add(version)
        next_step = next(
            ((to_v, fn) for (from_v, to_v), fn in _MIGRATIONS.items() if from_v == version),
            None,
        )
        if next_step is None:
            raise IRValidationError(
                f"No migration path from IR version '{version}' to '{target_version}'"
            )
        next_version, fn = next_step
        current = fn(current)
        current["schema_version"] = next_version
        version = next_version

    return current


def serialize_module(module: IRModule, *, validate: bool = True, indent: int = 2) -> str:
    """Serialize an IRModule into deterministic JSON."""
    if validate:
        bag = validate_module(module)
        if bag.has_errors:
            issues = [d.message for d in bag.items]
            raise IRValidationError("Cannot serialize invalid IRModule", issues=issues)
    return json.dumps(module.to_dict(), indent=indent, sort_keys=True, ensure_ascii=False)


def deserialize_module(raw_json: str, *, migrate: bool = True, validate: bool = True) -> IRModule:
    """Deserialize JSON into a validated IRModule."""
    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise IRValidationError(f"Invalid IR JSON: {exc}", issues=[str(exc)]) from exc

    if not isinstance(payload, dict):
        raise IRValidationError("IR JSON root must be an object")

    if migrate and payload.get("schema_version") != CURRENT_IR_VERSION:
        payload = migrate_ir_dict(payload, CURRENT_IR_VERSION)

    try:
        module = IRModule.from_dict(payload)
    except (KeyError, TypeError, ValueError) as exc:
        raise IRValidationError(f"Malformed IR payload: {exc}", issues=[str(exc)]) from exc

    if validate:
        bag = validate_module(module)
        if bag.has_errors:
            issues = [d.message for d in bag.items]
            raise IRValidationError("Deserialized IRModule failed validation", issues=issues)

    return module
