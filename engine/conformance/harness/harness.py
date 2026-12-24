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


def encode(value, depth=0):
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
            args = [php_value(a) for a in case["args"]] if PHP else case["args"]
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
    {"compile": compile_all, "calls": calls, "tests": tests}[sys.argv[1]](PLAN)
    emit(id="", state="end")
