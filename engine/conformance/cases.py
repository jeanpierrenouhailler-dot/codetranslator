"""Deterministic inputs for the functions of a translated project."""

from __future__ import annotations

import json
import re
from typing import Any

from engine.diagnostics.errors import ProjectError
from engine.ir.schema import IRExpression, IRFunction, IRParameter, IRType

MAX_ROWS = 8
MAX_USER_CASES = 200

_VALUES: dict[str, list[Any]] = {
    "int": [1, 0, -1, 7, 2, -8, 100],
    "float": [1.5, 0.0, -2.25, 3.0, 0.1, 100.0],
    "number": [1, 0, -1, 7, 2, 0.5, -8],
    "string": ["abc", "", "Été", "a b", "0"],
    "bool": [True, False],
    # A JavaScript parameter typed unknown accepts any value: several kinds are tried.
    "unknown": [1, "abc", True, 0, "", -2.5, [1, 2]],
    # A Ruby parameter: any value, nil included; the translation keeps Ruby's behaviour for each kind.
    "dynamic": [1, "abc", None, 0, "", -2.5, [1, 2], True, 7],
    # A Perl scalar: numbers, strings (numeric or not) and undef. Neither booleans nor arrays: in Perl they would be
    # objects (JSON::PP::Boolean) or references, not the values of a Perl program.
    "scalar": [1, "abc", None, 0, "", -2.5, "10", 7, "0"],
    # C (to Rust): fixed-size integers, each pool within its type; char values are letters and digits.
    "i8": [97, 65, 0, 48, -1, 122, 127], "u8": [97, 65, 0, 48, 255, 122],
    "i16": [1, 0, -1, 7, 2, -8, 1000], "u16": [1, 0, 7, 2, 100, 65535],
    "i32": [1, 0, -1, 7, 2, -8, 100], "u32": [1, 0, 7, 2, 100, 4294967295],
    "i64": [1, 0, -1, 7, 2, -8, 100, 3000000000], "u64": [1, 0, 7, 2, 100, 3000000000], "usize": [1, 0, 7, 2, 100],
    "f64": [1.5, 0.0, -2.25, 3.0, 0.1, 100.0], "f32": [1.5, 0.0, -2.25, 3.0, 0.5, 100.0],
    # Java (to Kotlin): a char is a string of one UTF-16 unit; letters, a digit, a space and an accented letter.
    "char": ["a", "Z", "0", " ", "é"],
    # PHP: a parameter without a type accepts any value: numbers, numeric strings or not, null, booleans, arrays
    # (lists and associative arrays).
    "php_value": [1, "abc", None, 0, "", -2.5, [1, 2], True, "12", 7, {"a": 1, "b": "x"}, "0"],
    "php_array": [[3, 1, 2], [], ["a"], {"x": 1, "y": 2}, [1.5, "2", None]],
    # R: a parameter accepts any value: numbers (doubles), strings, booleans, NULL, vectors, a named list.
    "r_value": [1, "abc", None, 0, "", -2.5, [1, 2], True, [3, 1, 2], ["a", "b"], 7, {"a": 1, "b": "x"}],
    # MATLAB: a parameter accepts any value: doubles (scalars, rows, a matrix), char rows, logicals, [], cells, a struct.
    "matlab_value": [3, "abc", [1, 2, 3], True, 0, -2.5, [], [[1, 2], [3, 4]], "", {"a": 1, "b": "x"}, ["a", "bc"], 7,
                     [True, False], [4, "x"]],
}
_PHP_KINDS = {"int": "int", "float": "float", "string": "string", "bool": "bool", "array": "php_array"}


def matlab_literal(value: Any) -> str:
    """A JSON value as the MATLAB expression harness.m evaluates: the value harness.py builds from the same JSON
    (a number is a double, an array of numbers a row, of rows a matrix, of strings or of mixed values a cell row,
    an object a scalar structure, null and [] the empty matrix)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return "%.17g" % value
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    if value is None or value == []:
        return "[]"
    if isinstance(value, dict):
        return "struct(" + ", ".join(f"{matlab_literal(k)}, {{{matlab_literal(v)}}}" for k, v in value.items()) + ")"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
        return "[" + " ".join(matlab_literal(v) for v in value) + "]"
    if all(isinstance(v, bool) for v in value):
        return "[" + " ".join(matlab_literal(v) for v in value) + "]"
    if all(isinstance(r, list) and r and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r) for r in value) \
            and len({len(r) for r in value}) == 1:
        return "[" + "; ".join(" ".join(matlab_literal(v) for v in r) for r in value) + "]"
    return "{" + ", ".join(matlab_literal(v) for v in value) + "}"


def _php_pool(declared: str) -> list[Any] | None:
    """The values of a typed PHP parameter: those of its type only (int, ?string, int|float…), so that PHP converts
    none of them and raises no TypeError (the translation checks the types where the function is called)."""
    if declared in ("", "mixed"):
        return _VALUES["php_value"]
    kinds = declared.lstrip("?").split("|")
    pools: list[list[Any]] = [[None]] if declared.startswith("?") or "null" in kinds else []
    for kind in kinds:
        if kind == "null":
            continue
        if kind == "false" or kind == "true":
            pools.append([kind == "true"])
        elif kind in _PHP_KINDS:
            pools.append(_VALUES[_PHP_KINDS[kind]])
        else:
            return None  # callable, iterable, a class: no predefined values
    values: list[Any] = []
    for row in range(max(len(p) for p in pools)):  # interleaved: each kind is tried in the first rows
        values.extend(p[row] for p in pools if row < len(p))
    return values


def _pool(type_ref: IRType | None) -> list[Any] | None:
    if type_ref is None or type_ref.nullable:
        return None
    if type_ref.name in _VALUES:
        return _VALUES[type_ref.name]
    if type_ref.name.startswith("php:"):
        return _php_pool(type_ref.name[4:])
    if type_ref.name in ("array", "vec", "java.list") and len(type_ref.type_args) == 1:  # a slice (C), a std::vector (C++), a List (Java)
        items = _pool(type_ref.type_args[0])
        if items:
            return [items[:3], [], items[:1], items[::-1]]
    if type_ref.name == "ref" and len(type_ref.type_args) == 1:  # C++: the variable a reference designates
        return _pool(type_ref.type_args[0])
    return None


_TYPES = {"int": "int", "float": "float", "number": "number", "str": "string", "string": "string", "bool": "bool", "boolean": "bool"}


def _type(text: str) -> IRType | None:
    text = text.strip()
    if text in _TYPES:
        return IRType(f"type:{text}", _TYPES[text], "primitive")
    match = re.fullmatch(r"(?:list|List)\[(.+)\]|(?:Array|ReadonlyArray)<(.+)>|(.+)\[\]", text)
    item = _type(next(g for g in match.groups() if g)) if match else None
    return IRType(f"type:{text}", "array", "generic", (item,)) if item else None


def declared_function(name: str, signature: str) -> IRFunction:
    """Describe a function the engine does not translate, from its declaration alone."""
    inside, depth, parts = "", 0, []
    for char in signature[signature.find("(") + 1:] if "(" in signature else "":
        if char in ")]}>" and depth == 0:
            break
        depth += (char in "([{<") - (char in ")]}>")
        if char == "," and depth == 0:
            parts.append(inside)
            inside = ""
        else:
            inside += char
    parameters = []
    for part in [p for p in [*parts, inside] if p.strip()]:
        declared, _, default = part.partition("=")
        label, _, annotation = declared.partition(":")
        label = label.strip()
        optional = bool(default) or label.endswith("?")
        parameters.append(IRParameter(
            f"parameter:{label}", label.strip("?*. "), None if label in ("*", "/") else _type(annotation),
            None if not optional else IRExpression(f"default:{label}", "raw", default.strip()), label.startswith(("*", "...")),
        ))
    return IRFunction(f"function:{name}", name, tuple(parameters), exported=True)


def automatic_inputs(function: IRFunction) -> tuple[list[list[Any]], str]:
    """Return (argument lists, reason when none can be built)."""
    pools = []
    slurpy: list[Any] | None = None
    for parameter in function.parameters:
        if parameter.type_ref is not None and parameter.type_ref.name == "matlab_nargout":
            continue  # MATLAB: the number of outputs asked for, given by the harness of each side
        if parameter.is_variadic and parameter.type_ref is not None and parameter.type_ref.name == "rest":
            continue  # Perl: the extra arguments a sub accepts, as Perl does, without using them
        if parameter.is_variadic and parameter.type_ref is not None and parameter.type_ref.name == "scalar" and slurpy is None:
            slurpy = _VALUES["scalar"]  # Perl: my @n = @_; the lists tried are made of scalars, the empty list included
            continue
        if parameter.is_variadic or slurpy is not None:
            return [], f"le paramètre '{parameter.name}' est variadique"
        pool = _pool(parameter.type_ref)
        if pool is None:
            return [], f"le type du paramètre '{parameter.name}' n'a pas de valeurs de test prédéfinies"
        pools.append(pool)
    if slurpy is not None:
        tails = [[], slurpy[:1], slurpy[1:3], slurpy[3:6], [slurpy[6], slurpy[0], slurpy[7]], slurpy[2:3]]
        if not pools:
            return json.loads(json.dumps(tails)), ""
    if not pools:
        return [[]], ""
    rows: list[list[Any]] = []
    for row in range(MAX_ROWS):
        # A different stride per parameter pairs the values without the full product.
        values = [pool[(row * (2 * index + 1) + index) % len(pool)] for index, pool in enumerate(pools)]
        if not any(_same(values, known) for known in rows):
            rows.append(values)
    required = sum(1 for p in function.parameters if p.default_value is None and not p.is_variadic)
    if required < len(pools):
        rows.append(rows[0][:required])
    if slurpy is not None:
        rows = [row + tails[index % len(tails)] for index, row in enumerate(rows)]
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
