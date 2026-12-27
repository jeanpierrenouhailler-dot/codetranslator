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


# MATLAB mode (a program translated from MATLAB): the values are those of mrt.py (sys.modules["_m_values"]): a 1x1
# double is a float, a 1x1 logical a bool, a char row a str, any other array an MArray, a cell an MCell, a structure an
# MStruct, a handle an MFunc. The arguments are built from the JSON values as harness.m builds them (cases.matlab_literal).
M = False


def m_shared():
    return sys.modules.get("_m_values")


def m_value(value):
    shared = m_shared()
    if isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if value is None or value == []:
        return shared.MArray("double", 0, 0, [])
    if isinstance(value, dict):
        return shared.MStruct({k: m_value(v) for k, v in value.items()})
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
        return float(value[0]) if len(value) == 1 else shared.MArray("double", 1, len(value), [float(v) for v in value])
    if all(isinstance(v, bool) for v in value):
        return value[0] if len(value) == 1 else shared.MArray("logical", 1, len(value), list(value))
    rows = value
    if all(isinstance(r, list) and r and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r) for r in rows) \
            and len({len(r) for r in rows}) == 1:
        r, c = len(rows), len(rows[0])
        if r * c == 1:
            return float(rows[0][0])
        return shared.MArray("double", r, c, [float(rows[i][j]) for j in range(c) for i in range(r)])
    return shared.MCell(1, len(value), [m_value(v) for v in value])


def m_double(value):
    if value != value:
        return "nan"
    if value in (math.inf, -math.inf):
        return "inf" if value > 0 else "-inf"
    if value == 0 and math.copysign(1, value) < 0:
        return "-0"
    return "%.17g" % value


def m_encode(value, depth=0):
    shared = m_shared()
    if type(value) is float:
        value = shared.MArray("double", 1, 1, [value])
    elif type(value) is bool:
        value = shared.MArray("logical", 1, 1, [value])
    elif type(value) is str:
        value = shared.MArray("char", 1, len(value), list(value)) if value else shared.MArray("char", 0, 0, [])
    if shared is None:
        return {"t": "opaque", "v": type(value).__name__}
    kind = type(value)
    size = [getattr(value, "r", 1), getattr(value, "c", 1)]
    count = len(value.d) if kind in (shared.MArray, shared.MCell) else 1
    if count > LIMIT or depth >= 20:
        return {"t": "opaque", "v": "array"}
    if kind is shared.MArray:
        if value.cls == "char":
            codes = [ord(ch) for ch in value.d]
            if all(32 <= c <= 126 for c in codes):
                return {"t": "mval", "v": {"class": "char", "size": size, "text": "".join(value.d)}}
            return {"t": "mval", "v": {"class": "char", "size": size, "items": [str(c) for c in codes]}}
        if value.cls == "logical":
            return {"t": "mval", "v": {"class": "logical", "size": size, "items": [bool(v) for v in value.d]}}
        return {"t": "mval", "v": {"class": "double", "size": size, "items": [m_double(float(v)) for v in value.d]}}
    if kind is shared.MCell:
        return {"t": "mval", "v": {"class": "cell", "size": size, "items": [m_encode(v, depth + 1) for v in value.d]}}
    if kind is shared.MStruct:
        return {"t": "mval", "v": {"class": "struct", "size": [1, 1], "fields": list(value.f),
                                   "items": [m_encode(v, depth + 1) for v in value.f.values()]}}
    if kind is shared.MFunc:
        return {"t": "mval", "v": {"class": "function_handle", "text": value.text}}
    return {"t": "opaque", "v": kind.__name__}


# Java mode (a program translated from Java, plan "raw_names"): a function is a static method of the class the plan
# names; a string is made of UTF-16 units; an array is a list (List.of a tuple, Arrays.asList a list); a
# RecursionError is Java's StackOverflowError.
JAVA = False
# C# mode (translated from C#, plan "csharp"): Java mode, but an error has the name and the message .NET gives it (read
# from the translation's runtime, dnrt.py), and a RecursionError aborts the process, as a stack overflow aborts .NET.
CSHARP = False


def net_error(exc):
    if isinstance(exc, RecursionError):
        sys.stdout.flush()
        sys.stderr.write("Stack overflow.\n")
        sys.stderr.flush()
        os._exit(134)
    shared = sys.modules.get("_java_lang")
    if shared is None or not hasattr(shared, "net_name"):
        return {"name": type(exc).__name__, "message": str(exc)[:LIMIT]}
    return {"name": shared.net_name(exc), "message": shared.net_message(exc)[:LIMIT]}


def java_owner(module, qualified):
    """The class that holds the static methods of a Java class (its name, or its name and _ if Python reserves it)."""
    simple = qualified.rsplit(".", 1)[-1]
    found = vars(module).get(simple)
    return found if isinstance(found, type) else getattr(module, simple + "_")


def java_member(owner, name):
    found = vars(owner).get(name)
    return getattr(owner, name if found is not None else name + "_")


def java_text(value):
    if isinstance(value, str):
        return "".join(c if ord(c) < 0x10000 else chr(0xD800 + ((ord(c) - 0x10000) >> 10)) + chr(0xDC00 + ((ord(c) - 0x10000) & 0x3FF))
                       for c in value)
    if isinstance(value, list):
        return [java_text(v) for v in value]
    return value


def java_args(owner, name, args):
    """The arguments of a Java call: a whole number given for a double parameter becomes a float, as Java's harness
    converts it (the annotations of the translated method say the Java types)."""
    function = vars(owner).get(f"{name}_{len(args)}") or vars(owner).get(name) or vars(owner).get(name + "_")
    function = getattr(function, "__func__", function)
    hints = list(getattr(function, "__annotations__", {}).values())[:len(args)]

    def convert(value, hint):
        if hint == "float" and type(value) is int:
            return float(value)
        if isinstance(hint, str) and hint.startswith("list[") and isinstance(value, list):
            return [convert(v, hint[5:-1]) for v in value]
        return value

    return [convert(java_text(a), hints[i] if i < len(hints) else None) for i, a in enumerate(args)]


def encode(value, depth=0):
    if JAVA and isinstance(value, (list, tuple)) and type(value) not in (list, tuple) and len(value) <= LIMIT and depth < 20:
        return {"t": "array", "v": [encode(v, depth + 1) for v in value]}  # Arrays.asList
    if M:
        return m_encode(value, depth)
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
    if M:  # an error of MATLAB: only its message is compared (harness.m names every error "error")
        message = "max_recursion_depth exceeded" if isinstance(exc, RecursionError) else getattr(exc, "message", str(exc))
        return {"name": "error", "message": message[:LIMIT]}
    if CSHARP:
        return net_error(exc)
    if JAVA and isinstance(exc, RecursionError):
        return {"name": "StackOverflowError", "message": ""}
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
        # MATLAB: Octave's evalc keeps the warnings (written on the error stream) with the output, in their order.
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed if M else sys.stderr):
            try:
                module = load(case["module"])
                if JAVA:
                    owner = java_owner(module, case["class"])
                    function = java_member(owner, case["function"])
                else:
                    function = getattr(module, case["function"])
            except BaseException as exc:
                emit(id=case["id"], state="unavailable", error=error(exc))
                continue
            args = (java_args(owner, case["function"], case["args"]) if JAVA else [php_value(a) for a in case["args"]] if PHP else [r_value(a) for a in case["args"]] if R else
                    [m_value(a) for a in case["args"]] if M else case["args"])
            try:
                if M:  # nargout: 0 for a function without outputs, as harness.m calls it
                    value = function(*args, nargout=case["nargout"])
                    result["value"] = {"t": "null"} if case["nargout"] == 0 else encode(value)
                else:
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
        if JAVA:
            java_tests(key, module, item["class"])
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
                if M and name != module.__name__.rsplit(".", 1)[-1]:
                    continue  # MATLAB: a test file runs its own function; its subfunctions are not tests
                test_id = f"{key}::{name}"
                if value.__code__.co_argcount:
                    emit(id=test_id, state="unsupported", message="Test avec paramètres (fixtures) non pris en charge.")
                    continue
                emit(id=test_id, state="start")
                try:
                    value(nargout=0) if M else value()
                except BaseException as exc:
                    emit(id=test_id, state="failed", message=(f"error: {error(exc)['message']}" if M else f"{type(exc).__name__}: {exc}")[:LIMIT])
                else:
                    emit(id=test_id, state="passed", message="")


def java_tests(key, module, qualified):
    """The static methods whose name starts with test, in the order of their names (as Harness.java runs them)."""
    try:
        owner = java_owner(module, qualified)
    except BaseException as exc:
        emit(id=key, state="unavailable", error=error(exc))
        return
    for name in sorted(vars(owner)):
        value = vars(owner)[name]
        if not name.lower().startswith("test") or not isinstance(value, staticmethod):
            continue
        test_id = f"{key}::{name}"
        if value.__func__.__code__.co_argcount:
            emit(id=test_id, state="unsupported", message="Test avec paramètres non pris en charge.")
            continue
        emit(id=test_id, state="start")
        try:
            value.__func__()
        except BaseException as exc:
            problem = error(exc)
            emit(id=test_id, state="failed", message=f"{problem['name']}: {problem['message']}"[:LIMIT])
        else:
            emit(id=test_id, state="passed", message="")


if __name__ == "__main__":
    with open("/opt/ct/plan.json", encoding="utf-8") as handle:
        PLAN = json.load(handle)
    sys.path[0] = os.getcwd()
    PHP = bool(PLAN.get("php"))
    R = bool(PLAN.get("r"))
    M = bool(PLAN.get("matlab"))
    CSHARP = bool(PLAN.get("csharp"))
    JAVA = bool(PLAN.get("raw_names")) or CSHARP
    {"compile": compile_all, "calls": calls, "tests": tests}[sys.argv[1]](PLAN)
    emit(id="", state="end")
