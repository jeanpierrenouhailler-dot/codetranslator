"""Guest program (Python side). Runs in the sandbox, next to the code it observes.

Usage: harness.py compile|calls|tests, with the plan in /opt/ct/plan.json.
Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
"""

import ast
import contextlib
import importlib
import io
import json
import math
import os
import re
import sys
import unittest

LIMIT = 10_000
OUT = open("/out/result", "a", encoding="utf-8", errors="backslashreplace")


def emit(**event):
    OUT.write(json.dumps(event) + "\n")
    OUT.flush()


# PHP mode (a program translated from PHP): a string is its bytes, one character each; an array is a _PhpArray,
# the class every translated module shares (sys.modules["_php_errors"].array).
PHP = False
_PHP_KEY = re.compile(r"(?:0|-?[1-9][0-9]*)\Z")


def php_array_class():
    shared = sys.modules.get("_php_errors")
    return getattr(shared, "array", None)


def php_value(value):
    """A value of the plan (JSON) as the translation holds it, as PHP's json_decode(…, true) gives it to the source."""
    if isinstance(value, str):
        return value.encode("utf-8").decode("latin-1")
    array = php_array_class()
    if isinstance(value, list) and array is not None:
        return array([php_value(v) for v in value])
    if isinstance(value, dict) and array is not None:
        items = array()
        for key, item in value.items():
            number = int(key) if _PHP_KEY.match(key) and -(2 ** 63) <= int(key) < 2 ** 63 else None
            items[number if number is not None else php_value(key)] = php_value(item)
        return items
    return value


# R mode (a program translated from R): the values are those of rrt.py (sys.modules["_r_values"]): a vector of
# length 1 without names is a Python bool, int, float or str, a longer one an RVec, a list an RList, NA an RNA.
R = False


def r_shared():
    return sys.modules.get("_r_values")


def r_value(value):
    """A value of the plan (JSON) as harness.R gives it to the source: a number is a double, an array of numbers
    (strings, booleans) a vector, any other array a list, an object a named list."""
    shared = r_shared()
    if isinstance(value, bool) or isinstance(value, str) or value is None:
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        return shared.RList([r_value(v) for v in value.values()], list(value.keys()))
    if not value:
        return shared.RList([], None)
    kinds = {bool if isinstance(v, bool) else float if isinstance(v, (int, float)) else str if isinstance(v, str) else None for v in value}
    if len(kinds) == 1 and None not in kinds:
        items = [r_value(v) for v in value]
        if len(items) == 1:
            return items[0]
        kind = kinds.pop()
        return shared.RVec({bool: "logical", float: "double", str: "character"}[kind], items, None)
    return shared.RList([r_value(v) for v in value], None)


def r_double(value):
    if value != value:
        return "nan"
    if value in (math.inf, -math.inf):
        return "inf" if value > 0 else "-inf"
    if value == 0 and math.copysign(1, value) < 0:
        return "-0"
    return "%.17g" % value


def r_item(value, kind):
    if value is None:
        return None
    if kind == "integer":
        return str(value)
    if kind == "double":
        return r_double(value)
    if kind == "character":
        return value[:LIMIT]
    return value


def r_encode(value, depth=0):
    shared = r_shared()
    if value is None:
        return {"t": "null"}
    kinds = {bool: "logical", int: "integer", float: "double", str: "character"}
    if type(value) in kinds:
        kind = kinds[type(value)]
        return {"t": "rvec", "v": {"type": kind, "items": [r_item(value, kind)]}}
    if shared is not None and type(value) is shared.RNA:
        return {"t": "rvec", "v": {"type": value.type, "items": [None]}}
    if shared is not None and type(value) is shared.RVec:
        if len(value.items) > LIMIT:
            return {"t": "opaque", "v": value.type}
        out = {"type": value.type, "items": [r_item(v, value.type) for v in value.items]}
        if value.names is not None:
            out["names"] = list(value.names)
        return {"t": "rvec", "v": out}
    if shared is not None and type(value) is shared.RList:
        if len(value.items) > LIMIT or depth >= 20:
            return {"t": "opaque", "v": "list"}
        result = {"t": "rlist", "v": [r_encode(v, depth + 1) for v in value.items]}
        if value.names is not None:
            result["names"] = list(value.names)
        return result
    if callable(value):
        return {"t": "opaque", "v": "closure"}
    return {"t": "opaque", "v": type(value).__name__}


def encode(value, depth=0):
    if R:
        return r_encode(value, depth)
    if PHP and type(value).__name__ == "_PhpArray" and type(value) is php_array_class():
        if len(value) > LIMIT or depth >= 20:
            return {"t": "opaque", "v": "array"}
        if list(value.keys()) == list(range(len(value))):
            return {"t": "array", "v": [encode(v, depth + 1) for v in value.values()]}
        return {"t": "map", "v": [[encode(k), encode(v, depth + 1)] for k, v in value.items()]}
    if value is None:
        return {"t": "null"}
    if isinstance(value, bool):
        return {"t": "bool", "v": value}
    if type(value) is int:
        return {"t": "int", "v": hex(value)}
    if type(value) is float:
        if math.isfinite(value) and value == int(value) and not (value == 0 and math.copysign(1, value) < 0):
            return {"t": "float", "v": hex(int(value)), "integral": True}
        return {"t": "float", "v": repr(value)}
    if type(value) is str and len(value) <= LIMIT:
        return {"t": "string", "v": value}
    if type(value) in (list, tuple) and len(value) <= LIMIT and depth < 20:
        return {"t": "array", "v": [encode(v, depth + 1) for v in value]}
    if type(value) is dict and len(value) <= LIMIT and depth < 20 and all(type(k) is str for k in value):
        return {"t": "object", "v": {k: encode(v, depth + 1) for k, v in value.items()}}
    return {"t": "opaque", "v": type(value).__name__}


def load(path):
    name = path.removesuffix(".py").replace("/", ".")
    return importlib.import_module(name.removesuffix(".__init__"))


def error(exc):
    shared = r_shared() if R else None
    if shared is not None and type(exc) in (shared.RError, shared.RWarning):  # the classes of R's conditions
        return {"name": "simpleError" if type(exc) is shared.RError else "simpleWarning", "message": exc.message[:LIMIT]}
    return {"name": type(exc).__name__, "message": str(exc)[:LIMIT]}


def compile_all(plan):
    for path in plan["files"]:
        event = {"path": path, "syntax": None, "compile": None}
        try:
            with open(path, "rb") as handle:
                source = handle.read()
            tree = ast.parse(source, path)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
            event["syntax"] = event["compile"] = f"Ligne {getattr(exc, 'lineno', None) or '?'} : {getattr(exc, 'msg', None) or exc}"
        else:
            try:
                compile(tree, path, "exec")
            except (SyntaxError, ValueError, RecursionError) as exc:
                event["compile"] = f"Ligne {getattr(exc, 'lineno', None) or '?'} : {getattr(exc, 'msg', None) or exc}"
        emit(**event)


def calls(plan):
    for case in plan["cases"]:
        emit(id=case["id"], state="start")
        printed = io.StringIO()
        result = {}
        with contextlib.redirect_stdout(printed):
            try:
                function = getattr(load(case["module"]), case["function"])
            except BaseException as exc:
                emit(id=case["id"], state="unavailable", error=error(exc))
                continue
            args = [php_value(a) for a in case["args"]] if PHP else [r_value(a) for a in case["args"]] if R else case["args"]
            try:
                result["value"] = encode(function(*args))
            except BaseException as exc:
                result["error"] = error(exc)
        emit(id=case["id"], state="done", stdout=printed.getvalue()[:LIMIT], args_after=[encode(a) for a in args], **result)


def tests(plan):
    for item in plan["modules"]:
        key = item["key"]
        try:
            module = load(item["module"])
        except BaseException as exc:
            emit(id=key, state="unavailable", error=error(exc))
            continue
        for name, value in list(vars(module).items()):
            if getattr(value, "__module__", None) != module.__name__:
                continue
            if isinstance(value, type) and issubclass(value, unittest.TestCase):
                for test in unittest.defaultTestLoader.loadTestsFromTestCase(value):
                    test_id = f"{key}::{name}.{test._testMethodName}"
                    emit(id=test_id, state="start")
                    outcome = unittest.TestResult()
                    test.run(outcome)
                    problems = outcome.failures + outcome.errors
                    state = "skipped" if outcome.skipped else "failed" if problems else "passed"
                    emit(id=test_id, state=state, message=problems[0][1].strip().splitlines()[-1][:LIMIT] if problems else "")
            elif name.lower().startswith("test") and callable(value) and not isinstance(value, type):
                test_id = f"{key}::{name}"
                if value.__code__.co_argcount:
                    emit(id=test_id, state="unsupported", message="Test avec paramètres (fixtures) non pris en charge.")
                    continue
                emit(id=test_id, state="start")
                try:
                    value()
                except BaseException as exc:
                    emit(id=test_id, state="failed", message=f"{type(exc).__name__}: {exc}"[:LIMIT])
                else:
                    emit(id=test_id, state="passed", message="")


if __name__ == "__main__":
    with open("/opt/ct/plan.json", encoding="utf-8") as handle:
        PLAN = json.load(handle)
    sys.path[0] = os.getcwd()
    PHP = bool(PLAN.get("php"))
    R = bool(PLAN.get("r"))
    {"compile": compile_all, "calls": calls, "tests": tests}[sys.argv[1]](PLAN)
    emit(id="", state="end")
