"""`values[i]` and division: the generated accessors keep the source behaviour, or the difference is reported."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from engine.core import TranslationEngine
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from sandbox import BubblewrapRunner
from tests.test_phase2_projects import ProjectCase

AVAILABLE = BubblewrapRunner().status().available

PYTHON = '''\
def read(values: list[int], i: int) -> int:
    return values[i]


def last(values: list[int]) -> int:
    return values[-1]


def char(text: str, i: int) -> str:
    return text[i]


def cell(rows: list[list[int]], i: int, j: int) -> int:
    return rows[i][j]


def store(values: list[int], i: int, value: int) -> list[int]:
    values[i] = value
    return values


def store_late(values: list[int], i: int) -> list[int]:
    values[i] = grow(values)
    return values


def grow(values: list[int]) -> int:
    values.append(0)
    return len(values)


def add(values: list[int], i: int, value: int) -> list[int]:
    values[i] += value
    return values


def add_cell(rows: list[list[int]], i: int, j: int) -> list[list[int]]:
    rows[i][j] *= 2
    return rows
'''
PYTHON_CALLS: list[tuple[str, list[Any]]] = [
    *(("read", [[10, 20, 30], i]) for i in (0, 2, -1, -3, 3, -4)),
    ("read", [[], 0]), ("last", [[1, 2]]), ("last", [[]]),
    *(("char", ["a😀b", i]) for i in (1, 2, -1, 3)),
    *(("cell", [[[1], [2, 3]], i, j]) for i, j in ((-1, -1), (0, 1), (2, 0))),
    *(("store", [[1, 2], i, 9]) for i in (0, -1, 2, -3)),
    ("store_late", [[1], 1]), ("store_late", [[], -1]),
    *(("add", [[1, 2], i, 5]) for i in (1, -2, 2, -3)),
    *(("add_cell", [[[1], [2, 3]], i, j]) for i, j in ((-1, -1), (0, 1), (2, 0))),
]

TYPESCRIPT = '''\
export function read(values: string[], i: number): string {
  return values[i];
}

export function same(values: string[], i: number, wanted: string): boolean {
  return values[i] === wanted;
}

export function indirect(values: string[], order: number[], i: number): string {
  return values[order[i]];
}

export function half(values: string[], n: number): string {
  return values[n / 2];
}

export function store(values: string[], i: number, value: string): string[] {
  values[i] = value;
  return values;
}

export function add(values: number[], i: number): number[] {
  values[i] += 1;
  return values;
}
'''


def translate(source: str, code: str) -> Any:
    target = "typescript" if source == "python" else "python"
    name = "main.py" if source == "python" else "main.ts"
    return TranslationEngine(create_default_registry()).preview_translation(
        TranslationRequest(source_language=source, target_language=target, file_path=name, content=code)
    )


def python_calls(code: str, calls: list[tuple[str, list[Any]]]) -> list[Any]:
    """Run our own trusted samples; an exception is recorded by its message."""
    namespace: dict[str, Any] = {}
    exec(compile(code, "main.py", "exec"), namespace)  # noqa: S102
    results: list[Any] = []
    for name, args in json.loads(json.dumps(calls)):
        try:
            results.append([namespace[name](*args), args])
        except Exception as exc:
            results.append([str(exc), args])
    return results


def node_calls(code: str, calls: list[tuple[str, list[Any]]]) -> list[Any]:
    names = ", ".join(sorted({name for name, _ in calls}))
    runner = (
        f"\nconst samples: Array<[string, any[]]> = {json.dumps(calls)};\nconst known: Record<string, any> = {{ {names} }};\n"
        "console.log(JSON.stringify(samples.map(([name, args]) => {\n"
        "  try { return [known[name](...args), args]; } catch (e: any) { return [e.message, args]; }\n})));\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "main.ts"
        path.write_text(code + runner, encoding="utf-8")
        proc = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30, check=False)
    if proc.returncode:
        raise AssertionError(proc.stderr)
    results: list[Any] = json.loads(proc.stdout)
    return results


class DivisionTests(unittest.TestCase):
    def test_zero_divisor_raises_in_typescript(self) -> None:
        source = (
            "def quotient(a: int, b: int) -> float:\n    return a / b\n\n\n"
            "def floor(a: int, b: int) -> int:\n    return a // (b + 0)\n\n\n"
            "def mod(a: int, b: int) -> int:\n    return a % b\n\n\n"
            "def divides(a: int, b: int) -> bool:\n    return a % b == 0\n\n\n"
            "def update(a: float, b: int) -> float:\n    a /= b\n    return a\n\n\n"
            "def item(values: list[int], b: int) -> list[int]:\n    values[-1] %= b\n    return values\n\n\n"
            "def literal(a: int) -> int:\n    return a // 0\n"
        )
        result = translate("python", source)
        self.assertEqual((result.status, result.validation["status"]), ("completed", "passed"), result.diagnostics)
        calls: list[tuple[str, list[Any]]] = [
            *((name, [6, b]) for name in ("quotient", "floor", "mod", "divides", "update") for b in (0, 3, 4)),
            *(("item", [[5, 7], b]) for b in (0, 4)), ("literal", [1]),
        ]
        expected = python_calls(source, calls)
        self.assertEqual(sum(isinstance(r[0], str) for r in expected), 7)
        self.assertEqual(len(expected), len(calls))
        for call, a, b in zip(calls, expected, node_calls(result.translated_code, calls), strict=True):
            with self.subTest(call=call):
                if isinstance(a[0], str):  # the exact wording depends on the Python version
                    self.assertIsInstance(b[0], str)
                    self.assertIn("by zero", b[0])
                    self.assertEqual(a[1], b[1])
                else:
                    self.assertEqual(a, b)

    def test_nonzero_literal_needs_no_check_and_python_target_warns(self) -> None:
        code = translate("python", "def f(a: int) -> float:\n    return a / 2 + a // -3 + a % 4\n").translated_code
        self.assertNotIn("__pyDivisor", code)  # a literal divisor cannot be zero
        # Since Phase 4.1 the modulo keeps the sign of Python (-7 % 4 == 1), hence its own helper.
        self.assertIn("__pyMod(a, 4,", code)
        for body, expected in (("return a / b;", True), ("return a % b;", True), ("a /= b;\n  return a;", True), ("return a / 2;", False)):
            with self.subTest(body=body):
                result = translate("typescript", f"function f(a: number, b: number): number {{\n  {body}\n}}\n")
                self.assertEqual(result.status, "completed")
                self.assertEqual("DIVISION_BY_ZERO" in {d.code for d in result.diagnostics}, expected)


class ListIndexTests(unittest.TestCase):
    def codes(self, source: str, code: str) -> set[str]:
        return {d.code for d in translate(source, code).diagnostics}

    def test_python_indexing_is_reproduced_in_typescript(self) -> None:
        result = translate("python", PYTHON)
        self.assertEqual((result.status, result.validation["status"]), ("completed", "passed"), result.diagnostics)
        expected, actual = python_calls(PYTHON, PYTHON_CALLS), node_calls(result.translated_code, PYTHON_CALLS)
        for call, a, b in zip(PYTHON_CALLS, expected, actual, strict=True):
            with self.subTest(call=call):
                self.assertEqual(a, b)

    def test_typescript_reads_never_count_from_the_end_in_python(self) -> None:
        result = translate("typescript", TYPESCRIPT)
        self.assertEqual(result.status, "completed", result.diagnostics)
        calls: list[tuple[str, list[Any]]] = [
            *(("read", [["a", "b"], i]) for i in (0, 1, -1, 2, 0.5, 1.0)),
            *(("same", [["a", "b"], i, "b"]) for i in (1, -1, 2)),
            *(("indirect", [["a", "b"], [1, 7], i]) for i in (0, 1, 2)),
            *(("half", [["a", "b"], n]) for n in (2, 1, 4, -2)),
            *(("store", [["a", "b"], i, "z"]) for i in (0, 1)),
            *(("add", [[1, 2], i]) for i in (0, 1)),
        ]
        self.assertEqual(python_calls(result.translated_code, calls), node_calls(TYPESCRIPT, calls))

    def test_typescript_writes_outside_the_bounds_fail_loudly_in_python(self) -> None:
        code = translate("typescript", TYPESCRIPT).translated_code
        for name, args in (("store", [["a"], -1, "z"]), ("store", [["a"], 1, "z"]), ("add", [[1], -1]), ("add", [[1], 1])):
            with self.subTest(call=(name, args)):
                message, after = python_calls(code, [(name, args)])[0]
                self.assertIn("hors des limites", message)
                self.assertEqual(after, args)

    def test_remaining_typescript_differences_are_reported(self) -> None:
        for body in ("return a[i];", "a[i] = 1;\n  return 0;", "a[i] += 1;\n  return 0;"):
            with self.subTest(body=body):
                self.assertIn("INDEX_OUT_OF_RANGE", self.codes("typescript", f"function f(a: number[], i: number): number {{\n  {body}\n}}\n"))
        self.assertIn("STRING_INDEX_UNITS", self.codes("typescript", "function f(a: string, i: number): string {\n  return a[i];\n}\n"))

    def test_what_cannot_be_reproduced_is_blocked(self) -> None:
        samples = {
            "negative literal": ("typescript", "function f(a: number[]): number {\n  return a[-1];\n}\n", "NEGATIVE_INDEX"),
            "text key": ("typescript", "function f(a: any, k: string): number {\n  return a[k];\n}\n", "UNSUPPORTED_CONSTRUCT"),
            "base evaluated twice": ("python", "def g() -> list[int]:\n    return [1]\n\n\ndef f() -> None:\n    g()[0] += 1\n", "UNSUPPORTED_CONSTRUCT"),
            "accessor name taken": ("python", "def __pyItem(a: list[int]) -> int:\n    return a[0]\n", "NAME_COLLISION"),
            "accessor dependency hidden": ("typescript", "function len(a: number[]): number {\n  return a[0];\n}\n", "NAME_COLLISION"),
        }
        for name, (source, code, expected) in samples.items():
            with self.subTest(name):
                result = translate(source, code)
                self.assertEqual(result.status, "blocked")
                self.assertIn(expected, {d.code for d in result.diagnostics})

    def test_accessors_work_at_load_time_and_only_where_needed(self) -> None:
        source = "PRICES: list[int] = [1, 2]\nLAST: int = PRICES[-1]\n\n\ndef get() -> int:\n    return LAST\n"
        self.assertEqual(node_calls(translate("python", source).translated_code, [("get", [])]), [[2, []]])
        source = "const prices: number[] = [1, 2];\nconst first: number = prices[0];\nexport function get(): number {\n  return first;\n}\n"
        self.assertEqual(python_calls(translate("typescript", source).translated_code, [("get", [])]), [[1, []]])
        self.assertNotIn("__py", translate("python", "def f(n: int) -> int:\n    return n\n").translated_code)
        self.assertNotIn("_ts_", translate("typescript", "function f(n: number): number {\n  return n;\n}\n").translated_code)


@unittest.skipUnless(AVAILABLE, "no secure sandbox on this machine")
class DemoConformanceTests(ProjectCase):
    def test_demos_no_longer_differ(self) -> None:
        for demo in ("01-calcul", "02-utilisateurs", "03-commerce"):
            with self.subTest(demo=demo):
                project, _ = self.load(kind="demo", demo=demo)
                self.service.translate(project, {})
                self.service.validate(project, {"confirm_execution": True})
                report = self.service.validation(project, {})["report"]
                self.assertEqual((report["verdict"], report["behaviour"]["summary"]["different"]), ("no_difference", 0), report["message"])


if __name__ == "__main__":
    unittest.main()
