"""Phase 5: Python -> Rust (pyrt::Result for exceptions, a Cargo library, rustc as validator)."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from engine.conformance import suite
from engine.conformance.pyrt_driver import driver
from engine.core import TranslationEngine
from engine.project.naming import plan_layout
from engine.project.service import DEMO_ROOT, ProjectService
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from languages.rust.from_python import reserved_reason, rust_name
from languages.rust.pyrt import BLOCKS, closure, inline_module, runtime
from sandbox import select_runner

SAMPLE = '''\
"""Calculs."""
LIMIT: int = 3
LABEL = "total"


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


def count(values: list[int]) -> int:
    n = 0
    for v in values:
        try:
            if v == 3:
                break
            n += 12 // v
        except ZeroDivisionError:
            continue
        finally:
            n += 1
    return n


if __name__ == "__main__":
    print(LABEL, total([1, -5, 8]), total([4], 2), first(-1), round(2.5), 7 / 2, -7 // 2, "é😀"[1], len("é😀"), 0.1 + 0.2, 1e16)
    print(show("a", 1) + show("b", 2), safe(0), safe(5), [1.5, 2.0], int(" ١٢ "), 1 == 1.0, count([1, 0, 3, 4]))
    shared = [1, 2]
    alias = shared
    alias.append(3)
    print(shared, len(shared), shared[-1])
'''
RUSTC = shutil.which("rustc") or (str(Path.home() / ".cargo" / "bin" / "rustc") if (Path.home() / ".cargo" / "bin" / "rustc").exists() else None)


def translate(code: str, target: str = "rust", source: str = "python", path: str = "math_utils.py"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest(source, target, path, code))


def run_python(code: str, folder: Path) -> subprocess.CompletedProcess[str]:
    (folder / "m.py").write_text(code, encoding="utf-8")
    return subprocess.run([sys.executable, str(folder / "m.py")], capture_output=True, text=True, timeout=60, check=False)


def run_rust(code: str, folder: Path) -> subprocess.CompletedProcess[str]:
    """The generated file as the module `m` of a program whose main() runs its __main__ block."""
    (folder / "m.rs").write_text(code, encoding="utf-8")
    (folder / "main.rs").write_text("mod m;\n\nfn main() {\n    m::pyrt::run_program(m::run_main);\n}\n", encoding="utf-8")
    compiled = subprocess.run(
        [RUSTC or "rustc", "--edition", "2021", "-C", "overflow-checks=on", "-D", "warnings", "-o", str(folder / "program"), str(folder / "main.rs")],
        capture_output=True, text=True, timeout=300, check=False,
    )
    if compiled.returncode != 0:
        raise AssertionError(compiled.stderr)
    return subprocess.run([str(folder / "program")], capture_output=True, text=True, timeout=60, check=False)


class SingleFileTests(unittest.TestCase):
    def test_a_module_returns_results_and_carries_its_pyrt(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", result.message)
        code = result.translated_code or ""
        self.assertIn("pub const LIMIT: i64 = 3;", code)
        self.assertIn('pub const LABEL: &str = "total";', code)
        self.assertIn("pub fn total(values: pyrt::List<i64>, start: i64) -> pyrt::Result<i64> {", code)
        self.assertIn("pub fn first(a: i64) -> pyrt::Result<Option<i64>> {", code)  # None at the end
        self.assertIn("pub fn run_main() -> pyrt::Result<()> {", code)
        self.assertIn("total(pyrt::list(vec![4]), 2)?", code)  # an omitted default is given by the call
        self.assertIn("pyrt::Flow::Break", code)  # break out of a try block
        self.assertIn("/// Somme des restes.", code)
        self.assertIn("pub mod pyrt {", code)  # a single file carries the blocks of pyrt it uses

    @unittest.skipUnless(RUSTC, "rustc absent : le code Rust n'est pas exécuté")
    def test_rust_prints_what_python_prints(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        with tempfile.TemporaryDirectory() as folder:
            rust = run_rust(code, Path(folder))
            python = run_python(SAMPLE, Path(folder))
        self.assertEqual(rust.stdout, python.stdout, rust.stderr)
        self.assertEqual(rust.returncode, python.returncode)

    @unittest.skipUnless(RUSTC, "rustc absent : le code Rust n'est pas exécuté")
    def test_an_uncaught_exception_ends_the_program_as_in_python(self) -> None:
        code = 'def f(a: int) -> int:\n    return 10 // a\n\n\nif __name__ == "__main__":\n    print("avant")\n    print(f(0))\n'
        with tempfile.TemporaryDirectory() as folder:
            rust = run_rust(translate(code).translated_code or "", Path(folder))
            python = run_python(code, Path(folder))
        self.assertEqual((rust.stdout, rust.returncode), (python.stdout, python.returncode))
        self.assertEqual(rust.stderr.strip().splitlines()[-1], python.stderr.strip().splitlines()[-1])

    @unittest.skipUnless(RUSTC, "rustc absent : le code Rust n'est pas exécuté")
    def test_an_integer_overflow_stops_the_program(self) -> None:
        code = 'def f(n: int) -> int:\n    return n * n\n\n\nif __name__ == "__main__":\n    print(f(3037000500))\n'
        result = translate(code)
        self.assertIn("INTEGER_PRECISION", {d.code for d in result.diagnostics})
        with tempfile.TemporaryDirectory() as folder:
            rust = run_rust(result.translated_code or "", Path(folder))
        self.assertEqual(rust.returncode, 101)  # a panic, never a wrong number
        self.assertIn("overflow", rust.stderr)

    def test_what_rust_cannot_express_is_reported(self) -> None:
        blocked = {
            "def f(self: int) -> int:\n    return self\n": "RESERVED_NAME",
            "def f(a: int) -> int:\n    Ok = a\n    return Ok\n": "RESERVED_NAME",
            "def f(n: int) -> int:\n    return n + 9223372036854775808\n": "LITERAL_PRECISION",
            "def f(n):\n    return n\n": "TYPE_REQUIRED",
            "def f(values: list[int] = []) -> int:\n    return len(values)\n": "UNSUPPORTED_CONSTRUCT",
            'print("x")\ndef f(a: int) -> int:\n    return a\n': "UNSUPPORTED_CONSTRUCT",
            "VALUES = [1]\ndef f(a: int) -> int:\n    return a\n": "UNSUPPORTED_CONSTRUCT",
            "LIMIT = 3\ndef f(a: int) -> int:\n    LIMIT = a\n    return LIMIT\n": "NAME_COLLISION",
        }
        for code, expected in blocked.items():
            result = translate(code)
            self.assertNotEqual(result.status, "completed", code)
            self.assertIn(expected, {d.code for d in result.diagnostics}, code)
        # A keyword of Rust is a raw identifier; a name of C++ or TypeScript is free.
        result = translate("def f(fn: int, new: int, this: int) -> int:\n    loop = fn + new\n    return loop + this\n")
        self.assertEqual(result.status, "completed", result.message)
        self.assertIn("pub fn f(r#fn: i64, new: i64, this: i64)", result.translated_code or "")
        # Exact through pyrt: no TypeScript or Java warning applies.
        exact = translate(
            "def f(a: str, b: float, c: list[int]) -> str:\n    if c and a == 1:\n        return str(len(a)) + str(round(b)) + str(b % 0.5)\n    return str(c == [1])\n"
        )
        self.assertEqual(exact.status, "completed", exact.message)
        self.assertEqual({d.code for d in exact.diagnostics if d.severity.value == "warning"}, set())

    def test_rustc_errors_are_reported(self) -> None:
        report = create_default_registry().get("rust").validate("m.rs", 'pub fn f() -> i64 {\n    "x"\n}\n')
        if report.status == "skipped":
            self.skipTest(report.message)
        self.assertEqual(report.status, "failed")
        self.assertEqual(report.diagnostics[0].location.start.line if report.diagnostics[0].location else None, 2)

    def test_rust_is_offered_from_python(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertEqual(matrix["python", "rust"], "experimental")
        self.assertEqual(matrix["typescript", "rust"], "unavailable")
        self.assertEqual(matrix["rust", "python"], "unavailable")


class RuntimeTests(unittest.TestCase):
    def test_blocks_come_with_what_they_need(self) -> None:
        self.assertEqual(closure(set()), ["core"])
        self.assertEqual(closure({"convert"}), ["core", "list", "unicode", "value", "convert"])
        self.assertIn("#[allow(dead_code, clippy::all)]\npub mod pyrt {", inline_module({"core"}))
        whole = runtime()  # src/pyrt.rs of a project: every block
        self.assertEqual(closure(set(BLOCKS)), list(BLOCKS))
        for needed in ("pub struct Exception", "pub fn run_program", "pub struct List<T>", "pub fn float_of_str", "pub fn floordiv"):
            self.assertIn(needed, whole)

    @unittest.skipUnless(RUSTC, "rustc absent : pyrt n'est pas exécuté")
    def test_pyrt_writes_and_reads_numbers_as_python(self) -> None:
        values = [0.1, 1e16, 1.5e-05, -0.0, 5e-324, 1e22, 123456789012345680.0, 0.0001, 2.5, 1 / 3, 1.7976931348623157e308]
        texts = ["12", " 7 ", "١٢", "1_000", "_1", "abc", "1e400", "-InFiNiTy", ".5", "0x10", "it's", "a\x00\u200b😀"]
        lines = [f'    println!("{{}}", pyrt::float_repr(f64::from_bits(0x{struct.unpack(">Q", struct.pack(">d", v))[0]:016x})));' for v in values]
        for text in texts:
            literal = "".join(f"\\u{{{ord(c):x}}}" for c in text)
            lines.append(f'    match pyrt::float_of_str("{literal}") {{ Ok(x) => println!("{{}}", pyrt::repr(&x)), '
                         'Err(e) => println!("{} {}", e.name, e.message) }')
            lines.append(f'    println!("{{}}", pyrt::repr(&String::from("{literal}")));')
        program = inline_module(set(BLOCKS)) + "\n\nfn main() {\n" + "\n".join(lines) + "\n}\n"
        expected = [repr(v) for v in values]
        for text in texts:
            try:
                expected.append(repr(float(text)))
            except ValueError as error:
                expected.append(f"ValueError {error}")
            expected.append(repr(text))
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "t.rs").write_text(program, encoding="utf-8")
            subprocess.run([RUSTC or "rustc", "--edition", "2021", "-o", str(Path(folder) / "t"), str(Path(folder) / "t.rs")],
                           check=True, timeout=300, capture_output=True)
            out = subprocess.run([str(Path(folder) / "t")], capture_output=True, text=True, timeout=60, check=True).stdout
        self.assertEqual(out.splitlines(), expected)


class NamingTests(unittest.TestCase):
    def test_names_and_modules(self) -> None:
        self.assertEqual(rust_name("fn"), "r#fn")
        self.assertEqual(rust_name("total"), "total")
        self.assertIsNotNone(reserved_reason("self"))
        self.assertIsNotNone(reserved_reason("pyrt"))
        self.assertIsNone(reserved_reason("new"))

    def test_modules_keep_the_layout_and_leave_pyrt_free(self) -> None:
        layout = plan_layout(["utils.py", "pkg/utils.py", "pkg/__init__.py", "main.py", "pyrt.py"], "python", set(), "rust")
        self.assertEqual(layout.paths["pkg/utils.py"], "src/pkg/utils.rs")
        self.assertEqual(layout.paths["main.py"], "src/main_c.rs")  # src/main.rs would be a program of Cargo
        self.assertNotEqual(layout.paths["pyrt.py"], "src/pyrt.rs")  # the runtime of the project

    def test_the_driver_calls_each_function_through_its_module(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "src" / "pkg").mkdir(parents=True)
            (Path(folder) / "src" / "pkg" / "m.rs").write_text("pub fn f(a: i64, b: i64) -> pyrt::Result<i64> {\n    Ok(a + b)\n}\n")
            plan = {"crate": "translated", "cases": [
                {"id": "0", "module": "src/pkg/m.rs", "function": "f", "args": [1], "defaults": ["2"]},
                {"id": "1", "module": "src/pkg/m.rs", "function": "g", "args": []},
            ]}
            text, planned = driver("calls", plan, Path(folder))
        self.assertIn("translated::pkg::m::f(ct_share(&a0), 2)", text)  # the omitted argument takes its default value
        self.assertEqual(planned["cases"][1]["unavailable"]["message"], "Fonction g absente de src/pkg/m.rs")


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="ct-pyrs-"))
        self.service = ProjectService(self.folder / "ws", [self.folder, DEMO_ROOT])

    def tearDown(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def migrate(self, demo: str = "01-calcul") -> tuple[str, dict]:
        project = str(uuid.uuid4())
        self.service.import_project(project, {"kind": "demo", "demo": demo, "demo_id": demo, "target_language": "rust"})
        self.service.translate(project, {})
        return project, self.service.overview(project, {})["translation"]

    def test_a_project_migrates_to_a_cargo_library(self) -> None:
        project, translation = self.migrate()
        self.assertEqual(translation["target_language"], "rust")
        target = self.folder / "ws" / project / "target"
        written = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
        expected = {"Cargo.toml", "src/lib.rs", "src/pyrt.rs", "src/main_c.rs", "src/operations.rs", "src/bin/main.rs", "BUILD-rust.md"}
        self.assertTrue(expected <= written, written)
        self.assertIn("pub mod pyrt;", (target / "src" / "lib.rs").read_text(encoding="utf-8"))
        self.assertIn("::pyrt::run_program(", (target / "src" / "bin" / "main.rs").read_text(encoding="utf-8"))
        commands = {s["name"]: s["target_command"] for s in translation["launch_scripts"]}
        self.assertEqual(commands["main.py"], "cargo run --release --bin main")
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet Rust n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        project, _ = self.migrate()
        self.service.validate(project, {"confirm_execution": True})
        report = self.service.validation(project, {})["report"]
        self.assertEqual(report["compilation"]["target"]["status"], "passed")
        self.assertEqual(report["tests"]["target"]["status"], "passed")
        self.assertEqual(report["tests"]["comparison"]["different"], [])
        self.assertGreater(report["tests"]["comparison"]["compared"], 0)
        self.assertEqual({f["outcome"] for f in report["behaviour"]["functions"]}, {"identical"})
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])


class CatalogueTests(unittest.TestCase):
    def test_rust_runs_the_python_and_cpp_catalogues_with_its_own_expectations(self) -> None:
        cpp = {c.id: c for c in suite.load_catalog("python->cpp")}
        rust = {c.id: c for c in suite.load_catalog("python->rust")}
        self.assertTrue(set(cpp) < set(rust))
        for case_id, case in cpp.items():
            self.assertEqual(rust[case_id].files, case.files, case_id)  # same code, only the expectation may change
        self.assertEqual(rust["reserved_target_names"].expect, "same")
        self.assertEqual(rust["cpp_keyword_name"].expect, "same")
        self.assertEqual(rust["cpp_literal_beyond_2_63"].expect, "blocked")
        self.assertEqual(rust["rust_generated_name"].codes, ("RESERVED_NAME",))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    unittest.main()
