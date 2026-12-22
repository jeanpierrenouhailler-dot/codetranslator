"""Phase 5: Python -> C++20, one header per module in its namespace, checked by g++."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from engine.conformance import suite
from engine.conformance.cpp_driver import driver
from engine.core import TranslationEngine
from engine.project.naming import plan_layout
from engine.project.service import DEMO_ROOT, ProjectService
from engine.translation import TranslationRequest
from languages.cpp.naming import namespace, reserved_reason
from languages.cpp.runtime import BLOCKS, block, closure
from languages.registry import create_default_registry
from sandbox import select_runner

SAMPLE = '''\
"""Calculs."""
LIMIT: int = 3


def total(values: list[int], start: int = 0) -> int:
    """Somme des restes."""
    result: int = start
    for value in values:
        result += value % LIMIT
    return result // 2


def first(a: int):
    if a > 0:
        return a


def show(label: str, value: int) -> int:
    print(label, value)
    return value


def safe(a: int) -> str:
    try:
        return str(10 // a)
    except ZeroDivisionError as err:
        return "erreur : " + str(err)
    finally:
        print("fin", a)


if __name__ == "__main__":
    print(total([1, -5, 8]), first(-1), round(2.5), 7 / 2, -7 // 2, "é😀"[1], len("é😀"), 0.1 + 0.2, 1e16)
    print(show("a", 1) + show("b", 2), safe(0), safe(5), [1.5, 2.0], int(" ١٢ "), 1 == 1.0)
'''
GXX = shutil.which("g++")


def translate(code: str, target: str = "cpp", source: str = "python", path: str = "math_utils.py"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest(source, target, path, code))


def run_python(code: str, folder: Path) -> subprocess.CompletedProcess[str]:
    (folder / "m.py").write_text(code, encoding="utf-8")
    return subprocess.run([sys.executable, str(folder / "m.py")], capture_output=True, text=True, timeout=60, check=False)


class SingleFileTests(unittest.TestCase):
    def test_a_module_becomes_a_header_in_its_namespace(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", result.message)
        code = result.translated_code or ""
        self.assertIn("#ifndef CODETRANSLATOR_MATH_UTILS_HPP", code)
        self.assertIn("namespace math_utils {", code)
        self.assertIn("inline const std::int64_t LIMIT = 3;", code)
        self.assertIn("inline std::int64_t total(pyrt::list<std::int64_t> values, std::int64_t start = 0);", code)  # default value
        self.assertIn("inline std::optional<std::int64_t> first(std::int64_t a) {", code)  # None at the end
        self.assertIn("return std::nullopt;", code)
        self.assertIn("pyrt::finally_guard", code)
        self.assertIn("int main() {\n    return pyrt::run_program(math_utils::run_main);\n}", code)
        self.assertIn("/** Somme des restes. */", code)
        # Two calls that print: evaluated one after the other, as in Python, not in an unspecified order.
        self.assertIn("const std::int64_t arg_", code)

    @unittest.skipUnless(GXX, "g++ absent : le code C++ n'est pas exécuté")
    def test_cpp_prints_what_python_prints(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "math_utils.cpp"
            source.write_text(code, encoding="utf-8")
            compiled = subprocess.run(
                [GXX or "g++", "-std=c++20", "-fwrapv", "-Wall", "-Wextra", "-Werror", "-o", str(Path(folder) / "program"), str(source)],
                capture_output=True, text=True, timeout=180, check=False,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            cpp = subprocess.run([str(Path(folder) / "program")], capture_output=True, text=True, timeout=60, check=False)
            python = run_python(SAMPLE, Path(folder))
        self.assertEqual(cpp.stdout, python.stdout, cpp.stderr)
        self.assertEqual(cpp.returncode, python.returncode)

    @unittest.skipUnless(GXX, "g++ absent : le code C++ n'est pas exécuté")
    def test_an_uncaught_exception_ends_the_program_as_in_python(self) -> None:
        code = 'def f(a: int) -> int:\n    return 10 // a\n\n\nif __name__ == "__main__":\n    print("avant")\n    print(f(0))\n'
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "m.cpp"
            source.write_text(translate(code).translated_code or "", encoding="utf-8")
            subprocess.run([GXX or "g++", "-std=c++20", "-fwrapv", "-o", str(Path(folder) / "p"), str(source)], check=True, timeout=180)
            cpp = subprocess.run([str(Path(folder) / "p")], capture_output=True, text=True, timeout=60, check=False)
            python = run_python(code, Path(folder))
        self.assertEqual((cpp.stdout, cpp.returncode), (python.stdout, python.returncode))
        self.assertEqual(cpp.stderr.strip().splitlines()[-1], python.stderr.strip().splitlines()[-1])

    def test_gxx_errors_are_reported(self) -> None:
        report = create_default_registry().get("cpp").validate("m.cpp", 'int f() {\n    return "x";\n}\n')
        if report.status == "skipped":
            self.skipTest(report.message)
        self.assertEqual(report.status, "failed")
        self.assertTrue(any("invalid conversion" in d.message for d in report.diagnostics), report.diagnostics)
        self.assertEqual(report.diagnostics[0].location.start.line if report.diagnostics[0].location else None, 2)

    def test_what_cpp_cannot_hide_is_reported(self) -> None:
        blocked = {
            "def f(new: int) -> int:\n    return new\n": "RESERVED_NAME",
            "def f(a: int) -> int:\n    errno = a\n    return errno\n": "RESERVED_NAME",
            "def f(a: int) -> int:\n    arg_1_ = a\n    return arg_1_\n": "RESERVED_NAME",
            "def f(n: int) -> int:\n    return n + 9223372036854775808\n": "LITERAL_PRECISION",
            "def f(n):\n    return n\n": "TYPE_REQUIRED",
            "def f(values: list[int] = []) -> int:\n    return len(values)\n": "UNSUPPORTED_CONSTRUCT",
        }
        for code, expected in blocked.items():
            result = translate(code)
            self.assertNotEqual(result.status, "completed", code)
            self.assertIn(expected, {d.code for d in result.diagnostics}, code)
        warned = {
            "def f(n: int) -> int:\n    return n * n\n": "INTEGER_PRECISION",
            "def f(a: float, b: float) -> float:\n    return a ** b\n": "MATH_DOMAIN",
        }
        for code, expected in warned.items():
            result = translate(code)
            self.assertEqual(result.status, "completed", code)
            self.assertIn(expected, {d.code for d in result.diagnostics}, code)
        # Exact through pyrt: no TypeScript or Java warning applies.
        exact = translate(
            "def f(a: str, b: float, c: list[int]) -> str:\n    if c and a == 1:\n        return str(len(a)) + str(round(b)) + str(b % 0.5)\n    return str(c == [1])\n"
        )
        self.assertEqual(exact.status, "completed", exact.message)
        self.assertEqual({d.code for d in exact.diagnostics if d.severity.value == "warning"}, set())

    def test_only_python_to_cpp_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertEqual(matrix["python", "cpp"], "experimental")
        self.assertEqual(matrix["typescript", "cpp"], "unavailable")
        self.assertEqual(matrix["cpp", "python"], "unavailable")


class RuntimeTests(unittest.TestCase):
    def test_blocks_come_with_what_they_need(self) -> None:
        self.assertEqual(closure({"show"}), ["core", "text", "unicode", "show"])
        self.assertEqual(closure(set()), ["core"])
        for name in BLOCKS:
            text = block(name)
            guard = f"CODETRANSLATOR_PYRT_{name.upper()}_V1"
            self.assertTrue(text.startswith(f"#ifndef {guard}\n#define {guard}\n"), name)

    @unittest.skipUnless(GXX, "g++ absent : pyrt n'est pas exécuté")
    def test_pyrt_writes_and_reads_numbers_as_python(self) -> None:
        values = [0.1, 1e16, 1.5e-05, -0.0, 5e-324, 1e22, 123456789012345680.0, 0.0001, 2.5, 1 / 3, float("inf"), 1.7976931348623157e308]
        texts = ["12", " 7 ", "١٢", "1_000", "_1", "abc", "1e400", "-InFiNiTy", ".5", "0x10", "it's", "a\x00\u200b😀"]
        lines = [f"    pyrt::print(pyrt::float_repr({v!r}));" for v in values if v == v and abs(v) != float("inf")]
        for text in texts:
            literal = '"' + "".join(f"\\x{b:02x}" for b in text.encode()) + f'", {len(text.encode())}'
            lines.append(
                f"    try {{ pyrt::print(pyrt::repr(pyrt::to_float(std::string({literal})))); }}"
                ' catch (const pyrt::BaseException& e) { pyrt::print(std::string(e.name()), std::string(e.what())); }'
            )
            lines.append(f"    pyrt::print(pyrt::repr(std::string({literal})));")
        program = "\n".join([*(block(b) for b in closure(set(BLOCKS))), "int main() {", *lines, "}"])
        expected = [repr(v) for v in values if v == v and abs(v) != float("inf")]
        for text in texts:
            try:
                expected.append(repr(float(text)))
            except ValueError as error:
                expected.append(f"ValueError {error}")
            expected.append(repr(text))
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "t.cpp").write_text(program, encoding="utf-8")
            subprocess.run([GXX or "g++", "-std=c++20", "-o", str(Path(folder) / "t"), str(Path(folder) / "t.cpp")], check=True, timeout=180)
            out = subprocess.run([str(Path(folder) / "t")], capture_output=True, text=True, timeout=60, check=True).stdout
        self.assertEqual(out.splitlines(), expected)


class NamingTests(unittest.TestCase):
    def test_namespaces_follow_module_paths(self) -> None:
        self.assertEqual(namespace("pkg/utils.py"), "pkg::utils")
        self.assertEqual(namespace("pkg/__init__.py"), "pkg")
        self.assertEqual(namespace("main.py"), "main_")  # the launchers define the global main()
        self.assertEqual(namespace("a/new.hpp"), "a::new_")  # a keyword
        self.assertEqual(namespace("2d.py"), "m_2d")
        self.assertIsNone(reserved_reason("main"))  # a function main() lives in its namespace
        self.assertIsNotNone(reserved_reason("INT64_MAX"))

    def test_headers_keep_the_layout(self) -> None:
        layout = plan_layout(["utils.py", "pkg/utils.py", "pkg/__init__.py", "main.py"], "python", set(), "cpp")
        self.assertEqual(
            layout.paths,
            {"main.py": "main.hpp", "utils.py": "utils.hpp", "pkg/__init__.py": "pkg/__init__.hpp", "pkg/utils.py": "pkg/utils.hpp"},
        )

    def test_the_driver_calls_each_function_through_its_namespace(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "pkg").mkdir()
            (Path(folder) / "pkg" / "m.hpp").write_text("namespace pkg::m {\n    inline std::int64_t f(std::int64_t a) {\n    }\n}\n")
            plan = {"cases": [{"id": "0", "module": "pkg/m.hpp", "function": "f", "args": [1]},
                              {"id": "1", "module": "pkg/m.hpp", "function": "g", "args": []}]}
            text = driver("calls", plan, Path(folder))
        self.assertIn('#include "pkg/m.hpp"', text)
        self.assertIn("harness::call<1>(out, cases[0], [](auto&... a) -> decltype(::pkg::m::f(a...))", text)
        self.assertIn("Fonction g absente de pkg/m.hpp", text)


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="ct-cpp-"))
        self.service = ProjectService(self.folder / "ws", [self.folder, DEMO_ROOT])

    def tearDown(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def migrate(self, demo: str = "01-calcul") -> tuple[str, dict]:
        project = str(uuid.uuid4())
        self.service.import_project(project, {"kind": "demo", "demo": demo, "demo_id": demo, "target_language": "cpp"})
        self.service.translate(project, {})
        return project, self.service.overview(project, {})["translation"]

    def test_a_project_migrates_to_cpp_headers(self) -> None:
        project, translation = self.migrate()
        self.assertEqual(translation["target_language"], "cpp")
        target = self.folder / "ws" / project / "target"
        written = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
        expected = {"main.hpp", "operations.hpp", "geometry.hpp", "tests/test_operations.hpp", "launch/main.cpp", "launch/run_tests.cpp", "BUILD-cpp.md"}
        self.assertTrue(expected <= written, written)
        self.assertNotIn("int main()", (target / "main.hpp").read_text(encoding="utf-8"))  # main() belongs to the launcher
        self.assertIn("pyrt::run_program(main_::run_main)", (target / "launch" / "main.cpp").read_text(encoding="utf-8"))
        commands = {s["name"]: s["target_command"] for s in translation["launch_scripts"]}
        self.assertEqual(commands["main.py"], "g++ -std=c++20 -O2 -fwrapv -I . -o build/main launch/main.cpp && ./build/main")
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet C++ n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        project, _ = self.migrate()
        self.service.validate(project, {"confirm_execution": True})
        report = self.service.validation(project, {})["report"]
        self.assertEqual(report["compilation"]["target"]["status"], "passed")
        self.assertIn("g++", report["compilation"]["target"]["message"])
        self.assertEqual(report["tests"]["target"]["status"], "passed")
        self.assertEqual(report["tests"]["comparison"]["different"], [])
        self.assertGreater(report["tests"]["comparison"]["compared"], 0)
        self.assertEqual({f["outcome"] for f in report["behaviour"]["functions"]}, {"identical"})
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])


class CatalogueTests(unittest.TestCase):
    def test_cpp_runs_the_python_catalogue_with_its_own_expectations(self) -> None:
        base = {c.id: c for c in suite.load_catalog("python->typescript")}
        cpp = {c.id: c for c in suite.load_catalog("python->cpp")}
        self.assertTrue(set(base) < set(cpp))
        for case_id, case in base.items():
            self.assertEqual(cpp[case_id].files, case.files, case_id)  # same code, only the expectation may change
        self.assertEqual(cpp["truthy_list"].expect, "same")
        self.assertEqual(cpp["first_assignment_in_block"].codes, ("UNDEFINED_SYMBOL",))
        self.assertEqual(cpp["cpp_literal_beyond_2_63"].expect, "blocked")


if __name__ == "__main__":
    unittest.main()
