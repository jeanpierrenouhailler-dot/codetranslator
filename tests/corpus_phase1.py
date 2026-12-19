"""Permanent Phase 1 golden reference corpus (34 bidirectional test cases + negative cases)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GoldenCase:
    case_id: str
    direction: str  # py2ts | ts2py
    source_code: str
    fn_name: str
    args: tuple[Any, ...]
    expected_result: Any
    expected_contains: tuple[str, ...] = ()
    notes: str = ""


PY_TO_TS_CASES: tuple[GoldenCase, ...] = (
    GoldenCase("py2ts_01_add", "py2ts", "def add(a: int, b: int) -> int:\n    return a + b\n", "add", (3, 4), 7, ("function add", "return a + b")),
    GoldenCase("py2ts_02_sub_mul", "py2ts", "def calc(a: int, b: int) -> int:\n    return (a - b) * 3\n", "calc", (10, 4), 18, ("* 3",)),
    GoldenCase("py2ts_03_floor_div", "py2ts", "def q(a: int, b: int) -> int:\n    return a // b\n", "q", (7, 2), 3, ("Math.floor",)),
    GoldenCase("py2ts_04_neg_floor_div", "py2ts", "def qneg(a: int, b: int) -> int:\n    return a // b\n", "qneg", (-7, 2), -4, ("Math.floor",)),
    GoldenCase("py2ts_05_power", "py2ts", "def sq(x: float) -> float:\n    return x ** 2\n", "sq", (5,), 25, ("**",)),
    GoldenCase("py2ts_06_modulo", "py2ts", "def is_even(n: int) -> bool:\n    return n % 2 == 0\n", "is_even", (8,), True, ("===",)),
    GoldenCase("py2ts_07_bool_ops", "py2ts", "def in_range(x: int) -> bool:\n    return x >= 1 and x <= 10 and not (x == 5)\n", "in_range", (4,), True, ("&&", "!")),
    GoldenCase("py2ts_08_bool_or", "py2ts", "def flag(a: bool, b: bool) -> bool:\n    return a or b\n", "flag", (False, True), True, ("||",)),
    GoldenCase("py2ts_09_if_elif_else", "py2ts", "def sign(n: int) -> int:\n    if n > 0:\n        return 1\n    elif n < 0:\n        return -1\n    else:\n        return 0\n", "sign", (-9,), -1, ("else if", "else")),
    GoldenCase("py2ts_10_for_range", "py2ts", "def sum_to(n: int) -> int:\n    total: int = 0\n    for i in range(n):\n        total += i\n    return total\n", "sum_to", (5,), 10, ("for (let i", "total +=")),
    GoldenCase("py2ts_11_for_range_step", "py2ts", "def sum_even(n: int) -> int:\n    total: int = 0\n    for i in range(0, n, 2):\n        total += i\n    return total\n", "sum_even", (7,), 12, ("i += 2",)),
    GoldenCase("py2ts_12_foreach_list", "py2ts", "def sum_list(items: list[int]) -> int:\n    total: int = 0\n    for x in items:\n        total += x\n    return total\n", "sum_list", ([2, 3, 5],), 10, ("for (const x of items)",)),
    GoldenCase("py2ts_13_while_loop", "py2ts", "def countdown(n: int) -> int:\n    acc: int = 0\n    while n > 0:\n        acc += n\n        n -= 1\n    return acc\n", "countdown", (4,), 10, ("while (n > 0)",)),
    GoldenCase("py2ts_14_list_len_append", "py2ts", "def push_and_len(items: list[int], val: int) -> int:\n    items.append(val)\n    return len(items)\n", "push_and_len", ([1, 2], 3), 3, (".push(val)", ".length")),
    GoldenCase("py2ts_15_string_concat", "py2ts", "def greet(name: str) -> str:\n    return \"Bonjour, \" + name\n", "greet", ("Alice",), "Bonjour, Alice", ("string",)),
    GoldenCase("py2ts_16_math_import", "py2ts", "import math\ndef hyp(a: float, b: float) -> float:\n    return math.sqrt(a * a + b * b)\n", "hyp", (3, 4), 5, ("Math.sqrt",)),
    GoldenCase("py2ts_17_try_raise", "py2ts", "def safe_pos(x: int) -> int:\n    try:\n        if x < 0:\n            raise ValueError(\"negatif\")\n        return x\n    except ValueError as err:\n        return -1\n", "safe_pos", (-3,), -1, ("try {", "catch (err)", "throw new Error")),
)

TS_TO_PY_CASES: tuple[GoldenCase, ...] = (
    GoldenCase("ts2py_01_add", "ts2py", "export function add(a: number, b: number): number {\n  return a + b;\n}\n", "add", (3, 4), 7, ("def add", "return a + b")),
    GoldenCase("ts2py_02_sub_mul", "ts2py", "function calc(a: number, b: number): number {\n  return (a - b) * 3;\n}\n", "calc", (10, 4), 18, ("* 3",)),
    GoldenCase("ts2py_03_modulo", "ts2py", "function isEven(n: number): boolean {\n  return n % 2 === 0;\n}\n", "isEven", (6,), True, ("==",)),
    GoldenCase("ts2py_04_neq", "ts2py", "function notZero(n: number): boolean {\n  return n !== 0;\n}\n", "notZero", (2,), True, ("!=",)),
    GoldenCase("ts2py_05_bool_and", "ts2py", "function inRange(x: number): boolean {\n  return x >= 1 && x <= 10;\n}\n", "inRange", (5,), True, ("and",)),
    GoldenCase("ts2py_06_bool_or_not", "ts2py", "function either(a: boolean, b: boolean): boolean {\n  return !a || b;\n}\n", "either", (False, False), True, ("not", "or")),
    GoldenCase("ts2py_07_if_else_if", "ts2py", "function sign(n: number): number {\n  if (n > 0) {\n    return 1;\n  } else if (n < 0) {\n    return -1;\n  } else {\n    return 0;\n  }\n}\n", "sign", (0,), 0, ("elif", "else:")),
    GoldenCase("ts2py_08_for_c_style", "ts2py", "function sumTo(n: number): number {\n  let total: number = 0;\n  for (let i = 0; i < n; i++) {\n    total += i;\n  }\n  return total;\n}\n", "sumTo", (5,), 10, ("for i in range(n):",)),
    GoldenCase("ts2py_09_for_step", "ts2py", "function sumStep(n: number): number {\n  let total: number = 0;\n  for (let i = 0; i < n; i += 2) {\n    total += i;\n  }\n  return total;\n}\n", "sumStep", (7,), 12, ("range(0, n, 2)",)),
    GoldenCase("ts2py_10_for_of", "ts2py", "function sumArr(items: number[]): number {\n  let total: number = 0;\n  for (const x of items) {\n    total += x;\n  }\n  return total;\n}\n", "sumArr", ([1, 4, 5],), 10, ("for x in items:",)),
    GoldenCase("ts2py_11_while", "ts2py", "function countdown(n: number): number {\n  let acc: number = 0;\n  while (n > 0) {\n    acc += n;\n    n -= 1;\n  }\n  return acc;\n}\n", "countdown", (4,), 10, ("while n > 0:",)),
    GoldenCase("ts2py_12_array_push_len", "ts2py", "function pushAndLen(items: number[], val: number): number {\n  items.push(val);\n  return items.length;\n}\n", "pushAndLen", ([1, 2], 9), 3, (".append(val)", "len(items)")),
    GoldenCase("ts2py_13_string_concat", "ts2py", "function greet(name: string): string {\n  return \"Hello, \" + name;\n}\n", "greet", ("Bob",), "Hello, Bob", ("str",)),
    GoldenCase("ts2py_14_math_sqrt", "ts2py", "function hyp(a: number, b: number): number {\n  return Math.sqrt(a * a + b * b);\n}\n", "hyp", (3, 4), 5.0, ("import math", "math.sqrt")),
    GoldenCase("ts2py_15_math_abs_max", "ts2py", "function peak(a: number, b: number): number {\n  return Math.max(Math.abs(a), Math.abs(b));\n}\n", "peak", (-8, 3), 8, ("max(", "abs(")),
    GoldenCase("ts2py_16_default_param", "ts2py", "function inc(x: number, step: number = 1): number {\n  return x + step;\n}\n", "inc", (4,), 5, ("step: float = 1",)),
    GoldenCase("ts2py_17_try_throw", "ts2py", "function safePos(x: number): number {\n  try {\n    if (x < 0) {\n      throw new Error(\"negatif\");\n    }\n    return x;\n  } catch (err) {\n    return -1;\n  }\n}\n", "safePos", (-2,), -1, ("try:", "except Exception as err:", "raise ValueError")),
)

ALL_GOLDEN_CASES: tuple[GoldenCase, ...] = PY_TO_TS_CASES + TS_TO_PY_CASES

UNSUPPORTED_SAMPLES: tuple[tuple[str, str, str], ...] = (
    ("py_class", "python", "class Foo:\n    pass\n"),
    ("py_async", "python", "async def f():\n    return 1\n"),
    ("py_decorator", "python", "@dec\ndef f():\n    return 1\n"),
    ("py_lambda", "python", "def f():\n    return lambda x: x + 1\n"),
    ("py_listcomp", "python", "def f(xs):\n    return [x * 2 for x in xs]\n"),
    ("py_syntax_error", "python", "def broken(:\n    return 1\n"),
    ("ts_class", "typescript", "class Foo {}\n"),
    ("ts_interface", "typescript", "interface User { id: number; }\n"),
    ("ts_arrow", "typescript", "const add = (a: number, b: number) => a + b;\n"),
    ("ts_template", "typescript", "function g(n: string): string { return `hi ${n}`; }\n"),
    ("ts_syntax_error", "typescript", "function broken(a: number { return a; }\n"),
)
