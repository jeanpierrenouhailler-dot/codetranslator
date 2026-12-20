"""Deterministic inputs for the functions of a translated project."""

from __future__ import annotations

import json
from typing import Any

from engine.diagnostics.errors import ProjectError
from engine.ir.schema import IRFunction, IRType

MAX_ROWS = 8
MAX_USER_CASES = 200

_VALUES: dict[str, list[Any]] = {
    "int": [1, 0, -1, 7, 2, -8, 100],
    "float": [1.5, 0.0, -2.25, 3.0, 0.1, 100.0],
    "number": [1, 0, -1, 7, 2, 0.5, -8],
    "string": ["abc", "", "Été", "a b", "0"],
    "bool": [True, False],
}


def _pool(type_ref: IRType | None) -> list[Any] | None:
    if type_ref is None or type_ref.nullable:
        return None
    if type_ref.name in _VALUES:
        return _VALUES[type_ref.name]
    if type_ref.name == "array" and len(type_ref.type_args) == 1:
        items = _pool(type_ref.type_args[0])
        if items:
            return [items[:3], [], items[:1], items[::-1]]
    return None


def automatic_inputs(function: IRFunction) -> tuple[list[list[Any]], str]:
    """Return (argument lists, reason when none can be built)."""
    pools = []
    for parameter in function.parameters:
        if parameter.is_variadic:
            return [], f"le paramètre '{parameter.name}' est variadique"
        pool = _pool(parameter.type_ref)
        if pool is None:
            return [], f"le type du paramètre '{parameter.name}' n'a pas de valeurs de test prédéfinies"
        pools.append(pool)
    if not pools:
        return [[]], ""
    rows: list[list[Any]] = []
    for row in range(MAX_ROWS):
        # A different stride per parameter pairs the values without the full product.
        values = [pool[(row * (2 * index + 1) + index) % len(pool)] for index, pool in enumerate(pools)]
        if not any(_same(values, known) for known in rows):
            rows.append(values)
    required = sum(1 for p in function.parameters if p.default_value is None)
    if required < len(pools):
        rows.append(rows[0][:required])
    return json.loads(json.dumps(rows)), ""


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a) == json.dumps(b)


def check_user_cases(raw: Any, functions: dict[str, set[str]]) -> list[dict[str, Any]]:
    """Validate user inputs: [{path, function, args}] naming translated functions."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_USER_CASES:
        raise ProjectError(f"« cases » doit être une liste d'au plus {MAX_USER_CASES} appels.", code="INVALID_CASES")
    cases = []
    for number, item in enumerate(raw, 1):
        if not isinstance(item, dict) or not isinstance(item.get("args"), list):
            raise ProjectError(f"Appel {number} : attendu {{path, function, args: [...]}}.", code="INVALID_CASES")
        path, function = item.get("path"), item.get("function")
        if path is None and len(functions) == 1:
            path = next(iter(functions))
        if not isinstance(path, str) or not isinstance(function, str) or function not in functions.get(path, set()):
            raise ProjectError(f"Appel {number} : fonction traduite introuvable ({path} / {function}).", code="INVALID_CASES")
        if len(json.dumps(item["args"])) > 20_000:
            raise ProjectError(f"Appel {number} : arguments trop volumineux.", code="INVALID_CASES")
        cases.append({"path": path, "function": function, "args": item["args"], "origin": "user"})
    return cases
