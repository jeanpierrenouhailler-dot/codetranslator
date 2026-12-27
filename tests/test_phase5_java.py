"""Phase 5: Python -> Java, one class of static methods per module, checked by javac."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.project.naming import plan_layout
from engine.project.service import DEMO_ROOT, ProjectService
from engine.translation import TranslationRequest
from languages.java.naming import class_name, module_class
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


if __name__ == "__main__":
    print(total([1, -5, 8]), first(-1), round(2.5), 7 / 2, -7 // 2, "é😀"[1], len("é😀"))
'''


def translate(code: str, target: str = "java", source: str = "python", path: str = "math_utils.py"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest(source, target, path, code))


class SingleFileTests(unittest.TestCase):
    def test_a_module_becomes_a_class_of_static_methods(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", result.message)
        code = result.translated_code or ""
        self.assertIn("public final class MathUtils {", code)
        self.assertIn("public static final long LIMIT = 3;", code)
        self.assertIn("public static long total(List<Long> values, long start) {", code)
        self.assertIn("public static long total(List<Long> values) {\n        return total(values, 0);", code)  # default value
        self.assertIn("public static Long first(long a) {", code)  # None at the end: an object type
        self.assertIn("return null;", code)
        self.assertIn("public static void main(String[] args) {", code)
        self.assertIn("/** Somme des restes. */", code)

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK absent : le code Java n'est pas exécuté")
    def test_java_prints_what_python_prints(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "MathUtils.java").write_text(code, encoding="utf-8")
            compiled = subprocess.run(
                ["javac", "-Xlint:all", "-Werror", "-encoding", "UTF-8", "-d", folder, str(Path(folder) / "MathUtils.java")],
                capture_output=True, text=True, timeout=120, check=False,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            java = subprocess.run(["java", "-cp", folder, "MathUtils"], capture_output=True, text=True, timeout=60, check=False)
            (Path(folder) / "m.py").write_text(SAMPLE, encoding="utf-8")
            python = subprocess.run([sys.executable, str(Path(folder) / "m.py")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(java.stdout, python.stdout, java.stderr)

    def test_javac_errors_are_reported(self) -> None:
        report = create_default_registry().get("java").validate("M.java", 'public final class M {\n    static long f() { return "x"; }\n}\n')
        if report.status == "skipped":
            self.skipTest(report.message)
        self.assertEqual(report.status, "failed")
        self.assertTrue(any("incompatible types" in d.message for d in report.diagnostics), report.diagnostics)
        self.assertEqual(report.diagnostics[0].location.start.line if report.diagnostics[0].location else None, 2)

    def test_what_java_cannot_hide_is_reported(self) -> None:
        blocked = {
            "def f(static: int) -> int:\n    return static\n": "RESERVED_NAME",
            "def f(a: int) -> int:\n    String = a\n    return String\n": "RESERVED_NAME",
            "def f(n: int) -> int:\n    return n + 9223372036854775808\n": "LITERAL_PRECISION",
            "def f(n):\n    return n\n": "TYPE_REQUIRED",
        }
        for code, expected in blocked.items():
            result = translate(code)
            self.assertNotEqual(result.status, "completed", code)
            self.assertIn(expected, {d.code for d in result.diagnostics}, code)
        warned = {
            "def f(n: int) -> int:\n    return n * n\n": "INTEGER_PRECISION",
            "def f(a: float) -> float:\n    return a ** 2\n": "MATH_DOMAIN",
        }
        for code, expected in warned.items():
            result = translate(code)
            self.assertEqual(result.status, "completed", code)
            self.assertIn(expected, {d.code for d in result.diagnostics}, code)
        # Exact through the helpers: no TypeScript warning applies.
        exact = translate("def f(a: str, b: float) -> str:\n    return str(len(a)) + str(round(b)) + str(b % 0.5)\n")
        self.assertEqual({d.code for d in exact.diagnostics if d.severity.value == "warning"}, set())

    def test_only_python_to_java_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertEqual(matrix["python", "java"], "experimental")
        self.assertEqual(matrix["typescript", "java"], "unavailable")
        # Java is a source towards Kotlin and Python (0.20.0), not towards TypeScript.
        self.assertEqual(matrix["java", "typescript"], "unavailable")
        self.assertEqual(translate("public class A {}\n", "typescript", "java", "A.java").status, "unavailable")


class NamingTests(unittest.TestCase):
    def test_class_names(self) -> None:
        self.assertEqual(class_name("math_utils"), "MathUtils")
        self.assertEqual(class_name("MathUtils"), "MathUtils")
        self.assertEqual(class_name("2d"), "M2d")
        self.assertEqual(class_name("list"), "ListModule")  # would hide java.util.List
        self.assertEqual(module_class("pkg/__init__.py"), "Pkg")

    def test_classes_of_the_default_package_get_unique_names(self) -> None:
        layout = plan_layout(["utils.py", "pkg/utils.py", "pkg/__init__.py", "main.py"], "python", set(), "java")
        self.assertEqual(
            layout.paths,
            {"main.py": "Main.java", "utils.py": "Utils.java", "pkg/__init__.py": "pkg/Pkg.java", "pkg/utils.py": "pkg/PkgUtils.java"},
        )
        self.assertIn("pkg/utils.py", layout.renamed)


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="ct-java-"))
        self.service = ProjectService(self.folder / "ws", [self.folder, DEMO_ROOT])

    def tearDown(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def migrate(self) -> tuple[str, dict]:
        project = str(uuid.uuid4())
        self.service.import_project(project, {"kind": "demo", "demo": "01-calcul", "demo_id": "01-calcul", "target_language": "java"})
        self.service.translate(project, {})
        return project, self.service.overview(project, {})["translation"]

    def test_a_project_migrates_to_java_classes(self) -> None:
        project, translation = self.migrate()
        self.assertEqual(translation["target_language"], "java")
        target = self.folder / "ws" / project / "target"
        written = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
        self.assertTrue({"Main.java", "Operations.java", "Geometry.java", "tests/TestOperations.java", "RunTests.java", "BUILD-java.md"} <= written, written)
        self.assertIn("Operations.add(", (target / "Main.java").read_text(encoding="utf-8"))
        commands = {s["name"]: s["target_command"] for s in translation["launch_scripts"]}
        self.assertEqual(commands["main.py"], "java -cp out Main")
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet Java n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        project, _ = self.migrate()
        self.service.validate(project, {"confirm_execution": True})
        report = self.service.validation(project, {})["report"]
        self.assertEqual(report["compilation"]["target"]["status"], "passed")
        self.assertIn("javac", report["compilation"]["target"]["message"])
        self.assertEqual(report["tests"]["target"]["status"], "passed")
        self.assertEqual(report["tests"]["comparison"]["different"], [])
        self.assertGreater(report["tests"]["comparison"]["compared"], 0)
        self.assertEqual({f["outcome"] for f in report["behaviour"]["functions"]}, {"identical"})
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])


class CatalogueTests(unittest.TestCase):
    def test_java_runs_the_python_catalogue_with_its_own_expectations(self) -> None:
        base = {c.id: c for c in suite.load_catalog("python->typescript")}
        java = {c.id: c for c in suite.load_catalog("python->java")}
        self.assertTrue(set(base) < set(java))
        for case_id, case in base.items():
            self.assertEqual(java[case_id].files, case.files, case_id)  # same code, only the expectation may change
        self.assertEqual(java["truthy_list"].expect, "same")
        self.assertEqual(java["literal_beyond_2_53"].expect, "same")
        self.assertEqual(java["java_literal_beyond_2_63"].expect, "blocked")


if __name__ == "__main__":
    unittest.main()
