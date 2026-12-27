"""Phase 5: Java -> Python. The same Java subset as towards Kotlin (languages/java/source) becomes Python classes;
the helpers of languages/python/jrt.py keep Java's semantics (32- and 64-bit integers, UTF-16 strings, the text of
numbers, String.format, the messages of exceptions). The java and javac of the machine run the Java side."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.java.source.frontend import parse_java_project, parse_java_to_ir
from languages.python import jrt
from languages.python.from_java import JavaPythonGenerator, python_member_name, python_name
from languages.registry import create_default_registry
from sandbox import select_runner
from tests.test_phase5_java_to_kotlin import SAMPLE, _random_program

JAVA, JAVAC = shutil.which("java"), shutil.which("javac")
TOOLS = bool(JAVA and JAVAC)

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "Notes.java") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("java", "python", path, code))


def python(code: str, path: str = "M.java") -> tuple[str, list[Any]]:
    result = parse_java_to_ir(path, code)
    assert result.ir_module is not None, result.message
    return JavaPythonGenerator().generate(result.ir_module)


def run_both(java: dict[str, str], main: str) -> tuple[str, str]:
    """Compile and run the Java files, translate them and run the module of `main`; returns both outputs."""
    assert JAVA and JAVAC
    results = parse_java_project(java, lambda importer, specifier: None)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in java.items():
            (root / "java" / path).parent.mkdir(parents=True, exist_ok=True)
            (root / "java" / path).write_text(text, encoding="utf-8")
            module = results[path].ir_module
            assert module is not None, results[path].message
            code, diagnostics = JavaPythonGenerator().generate(module)
            assert not [d for d in diagnostics if d.severity.value in ("error", "fatal")], [d.message for d in diagnostics]
            target = root / "py" / (path.removesuffix(".java") + ".py")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
            for parent in target.relative_to(root / "py").parents:
                if str(parent) != ".":
                    (root / "py" / parent / "__init__.py").touch()
        environment = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}
        subprocess.run([JAVAC, "-encoding", "UTF-8", "-d", "../jout", *java], cwd=root / "java", check=True, env=environment)
        expected = subprocess.run([JAVA, "-Xss8m", "-cp", "jout", main], cwd=root, capture_output=True, env=environment)
        entry = next(p for p in java if p.removesuffix(".java").replace("/", ".").endswith(main.rsplit(".", 1)[-1]))
        observed = subprocess.run([sys.executable, "-c", f"import runpy; runpy.run_module({entry.removesuffix('.java').replace('/', '.')!r}, "
                                   "run_name='__main__')"], cwd=root / "py", capture_output=True, env=environment)
    return expected.stdout.decode("utf-8"), observed.stdout.decode("utf-8")


# One line per operation of the library: its value, or the class and message of the exception it throws.
LIBRARY = """\
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

public class Library {
    static int calls = 0;

    static String parse(String s) {
        try {
            return "" + Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return e.toString();
        }
    }

    static String at(int[] a, int i) {
        try {
            return "" + a[i];
        } catch (ArrayIndexOutOfBoundsException e) {
            return e.toString();
        }
    }

    static String text(String s, int i, int j) {
        try {
            return s.charAt(i) + s.substring(i, j);
        } catch (StringIndexOutOfBoundsException e) {
            return e.toString();
        }
    }

    static String list(int i) {
        List<Integer> l = new ArrayList<>();
        l.add(4);
        l.add(5);
        try {
            l.add(i, 9);
            return l + " " + l.get(i) + " " + l.indexOf(9) + " " + Collections.max(l);
        } catch (IndexOutOfBoundsException e) {
            return e.toString();
        }
    }

    static String fixed(int i) {
        List<Integer> of = List.of(1, 2);
        List<Integer> as = Arrays.asList(3, 4);
        try {
            as.set(0, 7);
            return as + " " + of.get(i);
        } catch (IndexOutOfBoundsException e) {
            return e.toString();
        }
    }

    static String unsupported() {
        try {
            List.of(1).add(2);
            return "ajouté";
        } catch (UnsupportedOperationException e) {
            return e.toString();
        }
    }

    static String exact(int a, int b) {
        try {
            return Math.addExact(a, b) + " " + Math.multiplyExact((long) a, b) + " " + Math.floorMod(a, b) + " " + Math.floorDiv(a, b);
        } catch (ArithmeticException e) {
            return e.toString();
        }
    }

    static String builder(int i) {
        StringBuilder sb = new StringBuilder("ab");
        try {
            sb.insert(1, 2.5).append(true).append('c').reverse();
            return sb + " " + sb.charAt(i);
        } catch (StringIndexOutOfBoundsException e) {
            return e.toString();
        }
    }

    static String doubles(double d) {
        float f = (float) d;
        return d + " " + f + " " + (d * 1e7) + " " + (d / 1e4) + " " + Math.round(d) + " " + Math.floor(-d) + " " + Math.sqrt(d)
            + " " + Double.compare(d, -d) + " " + (long) (d * 1e19) + " " + (int) Math.signum(-d);
    }

    static String formats(double d, int n) {
        return String.format("%.2f|%8.3e|%-6d|%06d|%x|%,d|%s|%10s|%b|%c|%%", d, d, n, n, n, n * 1000, d, "ok", n > 0, 'z');
    }

    static String chars(char c) {
        return Character.isLetter(c) + " " + Character.isDigit(c) + " " + Character.toUpperCase(c) + " " + (int) c + " "
            + Character.getNumericValue(c) + " " + (char) (c + 1) + " " + Integer.toBinaryString(c) + " " + Integer.toHexString(-c);
    }

    static String strings(String s) {
        return s.length() + " " + s.toUpperCase() + " " + s.trim() + "|" + s.indexOf("a") + " " + s.lastIndexOf('a') + " "
            + s.hashCode() + " " + s.compareTo("abc") + " " + String.join("-", s.split(",")) + " " + s.replace('a', 'o')
            + " " + s.isEmpty() + " " + s.repeat(2) + " " + s.contains("b") + " " + s.equalsIgnoreCase("ABC");
    }

    public static void main(String[] args) {
        for (String s : new String[] {"12", "-0", "+7", " 3", "abc", "99999999999", ""}) {
            System.out.println(parse(s));
        }
        int[] a = {1, 2, 3};
        System.out.println(at(a, 2) + " " + at(a, 3) + " " + at(a, -1));
        System.out.println(text("héllo", 1, 3) + " " + text("héllo", 5, 5) + " " + text("abc", 1, 0));
        System.out.println(list(1) + " " + list(3));
        System.out.println(fixed(1) + " " + fixed(2) + " " + unsupported());
        System.out.println(exact(7, -2) + " " + exact(2147483647, 1) + " " + exact(5, 0));
        System.out.println(builder(2) + " " + builder(9));
        for (double d : new double[] {0.1, 2.5, -1e-5, 1e21, 123456789.125, 3.0, 1.0 / 3}) {
            System.out.println(doubles(d));
            System.out.println(formats(d, (int) (d * 7)));
        }
        for (char c : new char[] {'a', 'Z', '7', 'é', ' ', '\\u0663'}) {
            System.out.println(chars(c));
        }
        for (String s : new String[] {"abc", " a,b,,c ", "Été", ""}) {
            System.out.println(strings(s));
        }
        double[] ds = {3.5, -0.0, 0.0, Double.NaN, -2};
        Arrays.sort(ds);
        int[] copy = Arrays.copyOfRange(a, 1, 5);
        System.out.println(Arrays.toString(ds) + " " + Arrays.toString(copy) + " " + Arrays.equals(a, new int[] {1, 2, 3}));
        System.out.println(10 / 3 + " " + -7 / 2 + " " + -7 % 3 + " " + 7.5 % -2 + " " + (1 << 33) + " " + (-8 >>> 28) + " "
            + (-8L >>> 60) + " " + (byte) 300 + " " + (short) -40000 + " " + (char) 66 + " " + Integer.MAX_VALUE * 2);
        try {
            System.out.println(1 / (calls - calls));
        } catch (ArithmeticException e) {
            System.out.println("attrapée : " + e.getMessage());
        }
    }
}
"""


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        outcome = translate(SAMPLE)
        self.assertEqual(outcome.status, "completed", outcome.message)
        code = outcome.translated_code
        self.assertIn("class Notes:\n    SEUIL = 10\n    appels = 0\n", code)
        self.assertIn("    @staticmethod\n    def moyenne(notes: list[int]) -> float:\n", code)
        self.assertIn("somme = _j_long(somme + n)", code)  # long stays on 64 bits
        self.assertIn('if __name__ == "__main__":\n    _j_main(Notes.main, sys.argv[1:])\n', code)
        self.assertIn("# --- Sémantique de Java 21, reproduite par la traduction (codetranslator) ---", code)
        self.assertNotIn("def _j_parse_double", code)  # only what the module uses is copied

    @unittest.skipUnless(TOOLS, "java ou javac absent")
    def test_java_and_python_print_the_same_thing(self) -> None:
        expected, observed = run_both({"Notes.java": SAMPLE}, "Notes")
        self.assertIn("moyenne 11.75", expected)
        self.assertEqual(observed, expected)

    @unittest.skipUnless(TOOLS, "java ou javac absent")
    def test_the_library_keeps_the_values_and_messages_of_java(self) -> None:
        expected, observed = run_both({"Library.java": LIBRARY}, "Library")
        self.assertIn('java.lang.NumberFormatException: For input string: "abc"', expected)
        self.assertIn("java.lang.UnsupportedOperationException", expected)
        self.assertEqual(observed.splitlines(), expected.splitlines())

    def test_overloads_are_chosen_by_their_number_of_arguments(self) -> None:
        code, diagnostics = python(
            "class M {\n    private final int v;\n    M() { this(1); }\n    M(int v) { this.v = v; }\n"
            "    static int f(int a) { return a; }\n    static int f(int a, int b) { return a + b; }\n"
            "    static int g() { return f(1) + f(2, 3) + new M().v; }\n}\n")
        self.assertEqual(diagnostics, [])
        self.assertIn("    def __init__(self, *args):\n", code)
        self.assertIn("    def _init_0(self):\n        self._init_1(1)\n", code)
        self.assertIn("    @staticmethod\n    def f_1(a: int) -> int:\n", code)
        self.assertIn("    @staticmethod\n    def f(*args):\n", code)
        namespace: dict[str, Any] = {}
        exec(compile(code, "M.py", "exec"), namespace)
        self.assertEqual(namespace["M"].g(), 7)

    def test_python_names_are_escaped(self) -> None:
        self.assertEqual([python_name(n) for n in ("def", "print", "len", "self", "sys", "value", "Exception", "List")],
                         ["def_", "print_", "len_", "self_", "sys_", "value", "Exception_", "List"])
        self.assertEqual([python_member_name(n) for n in ("print", "lambda", "_j_x", "count")], ["print", "lambda_", "_j_x_", "count"])
        code, _ = python("class M {\n    static int lambda(int print) {\n        int None = print + 1;\n        return None;\n    }\n}\n")
        self.assertIn("    def lambda_(print_: int) -> int:\n        None_ = _j_int(print_ + 1)\n        return None_\n", code)

    def test_a_format_that_java_would_reject_is_refused(self) -> None:
        _, diagnostics = python('class M {\n    static String f(double d) {\n        return String.format("%d", d);\n    }\n}\n')
        self.assertEqual([d.code for d in diagnostics], ["API_UNSUPPORTED"])
        self.assertIn("IllegalFormatConversionException", diagnostics[0].message)

    def test_deep_recursion_is_announced(self) -> None:
        code, diagnostics = python("class M {\n    static int d(int n) {\n        return n == 0 ? 0 : 1 + d(n - 1);\n    }\n}\n")
        self.assertEqual([d.code for d in diagnostics], ["RECURSION_DEPTH"])
        self.assertIn("sys.setrecursionlimit(max(sys.getrecursionlimit(), 100000))", code)

    def test_what_the_front_end_refuses_stays_refused(self) -> None:
        outcome = translate("class M {\n    static String f() {\n        return null;\n    }\n}\n", "M.java")
        self.assertNotEqual(outcome.status, "completed")
        self.assertIn("NULL_UNSUPPORTED", {d.code for d in outcome.diagnostics})

    def test_python_is_offered_from_java(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("java", "python")], "unavailable")
        self.assertNotEqual(matrix[("java", "kotlin")], "unavailable")
        self.assertEqual(matrix[("kotlin", "python")], "unavailable")


class RuntimeTests(unittest.TestCase):
    """The helpers alone, with the values Java 21 gives (measured with the java of the machine, C.UTF-8)."""

    def test_numbers_are_written_as_java_writes_them(self) -> None:
        doubles = [1e7, 1e-3, 9999999.0, 1e-4, 123456789.0, 1e23, 2e-323, 0.1 + 0.2, 100.0, -0.0, 5e-324, float("nan"), float("-inf")]
        self.assertEqual([jrt._j_dstr(d) for d in doubles],
                         ["1.0E7", "0.001", "9999999.0", "1.0E-4", "1.23456789E8", "1.0E23", "2.0E-323", "0.30000000000000004",
                          "100.0", "-0.0", "4.9E-324", "NaN", "-Infinity"])
        floats = [1e7, 0.1, 1 / 3, 16777217.0, 3.4e38, 1.1 * 1.1, 1.4e-45, 123456.7]
        self.assertEqual([jrt._j_fstr(jrt._j_f32(f)) for f in floats],
                         ["1.0E7", "0.1", "0.33333334", "1.6777216E7", "3.4E38", "1.21", "1.4E-45", "123456.7"])

    def test_format_follows_java(self) -> None:
        self.assertEqual(
            jrt._j_format("%.2f|%5d|%-4s|%x|%08.3f|%s|%c|%b|%e|%,d|%.0f|%.1f|%10.2e|%X|%o|%S|%+d|%s", 1.005, 3, "ab",
                          -255 & 0xFFFFFFFF, -2.5, "1.0E10", "z", True, 12345.678, 1234567, 2.5, 0.05, 0.000123, 255, 8, "abc", 5, "7"),
            "1.01|    3|ab  |ffffff01|-002.500|1.0E10|z|true|1.234568e+04|1,234,567|3|0.1|  1.23e-04|FF|10|ABC|+5|7")
        self.assertEqual(jrt._j_format("%.2f %.2f %.3f %.1f", 0.125, 0.135, 2.0005, 0.25), "0.13 0.14 2.001 0.3")

    def test_integers_wrap_and_divide_as_in_java(self) -> None:
        self.assertEqual(jrt._j_int(2**31), -(2**31))
        self.assertEqual(jrt._j_long(2**63 + 5), -(2**63) + 5)
        self.assertEqual((jrt._j_idiv(-7, 2), jrt._j_rem(-7, 3), jrt._j_idiv(-(2**31), -1)), (-3, -1, -(2**31)))
        self.assertEqual((jrt._j_iushr(-8, 28), jrt._j_ishl(1, 33), jrt._j_byte(200), jrt._j_short(-40000)), (15, 2, -56, 25536))
        self.assertEqual((jrt._j_d2i(1e20), jrt._j_d2i(float("nan")), jrt._j_d2l(-1e30), jrt._j_round(-2.5, 64)),
                         (2147483647, 0, -(2**63), -2))
        with self.assertRaises(jrt.ArithmeticException) as caught:
            jrt._j_idiv(1, 0)
        self.assertEqual(caught.exception.toString(), "java.lang.ArithmeticException: / by zero")

    def test_strings_are_utf16_units(self) -> None:
        self.assertEqual(jrt._j_utf16("a😀"), "a\ud83d\ude00")
        self.assertEqual(jrt._j_out("a\ud83d\ude00\ud800"), "a😀?")
        self.assertEqual((jrt._j_hash("Été"), jrt._j_hash("abcdefghijklmnop")), (196990, -2093879032))
        self.assertEqual(jrt.StringBuilder("a\ud83d\ude00b").reverse().toString(), "b\ud83d\ude00a")
        self.assertEqual((jrt._j_split("a,b,,c,,", ","), jrt._j_split("", ","), jrt._j_split(",", ",")), (["a", "b", "", "c"], [""], []))

    def test_exceptions_have_java_names(self) -> None:
        self.assertEqual(jrt.JavaException.__name__, "Exception")
        self.assertEqual(jrt.JavaAssertionError.__name__, "AssertionError")
        self.assertTrue(issubclass(jrt.NumberFormatException, jrt.IllegalArgumentException))
        self.assertEqual(jrt.IllegalStateException().toString(), "java.lang.IllegalStateException")
        self.assertEqual(str(jrt.IllegalStateException()), "")
        with self.assertRaises(jrt.NumberFormatException) as caught:
            jrt._j_parse_int("zz", 16)
        self.assertEqual(caught.exception.getMessage(), 'For input string: "zz" under radix 16')


@unittest.skipUnless(TOOLS, "java ou javac absent")
class DifferentialTests(unittest.TestCase):
    """Random expressions of every primitive type (the generator of the Java -> Kotlin tests): Java's promotions,
    narrowing and overflows, reproduced by Python."""

    def test_random_expressions_and_assignments_give_the_same_values(self) -> None:
        source = _random_program(20261227, 300)
        expected, observed = run_both({"Fuzz.java": source}, "Fuzz")
        self.assertEqual(len(expected.splitlines()), 600)
        self.assertEqual(observed.splitlines(), expected.splitlines())


class ProjectTests(unittest.TestCase):
    FILES = {
        "geo/HorsLimite.java": "package geo;\n\npublic class HorsLimite extends RuntimeException {\n"
                               "    public HorsLimite(String message) {\n        super(message);\n    }\n}\n",
        "geo/Point.java": "package geo;\n\npublic class Point {\n    private final int x;\n\n    public Point(int x) {\n"
                          "        if (x < 0) throw new HorsLimite(\"négatif : \" + x);\n        this.x = x;\n    }\n\n"
                          "    public int getX() {\n        return x;\n    }\n\n    public static int carre(int n) {\n"
                          "        return n * n;\n    }\n}\n",
        "app/Main.java": "package app;\n\nimport geo.HorsLimite;\nimport geo.Point;\n\npublic class Main {\n"
                         "    public static void main(String[] args) {\n        System.out.println(new Point(3).getX() + Point.carre(4));\n"
                         "        try {\n            new Point(-2);\n        } catch (HorsLimite e) {\n"
                         "            System.out.println(\"refusé : \" + e.getMessage() + \" / \" + e);\n        }\n    }\n}\n",
    }

    def test_the_layout_keeps_the_packages(self) -> None:
        layout = plan_layout(sorted(self.FILES), "java", set(), "python")
        self.assertEqual(layout.paths["geo/Point.java"], "geo/Point.py")
        self.assertEqual(layout.paths["app/Main.java"], "app/Main.py")

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "python"})
        return service, project_id

    def test_a_project_becomes_python_packages_with_a_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
            target = next(Path(folder).glob("workspaces/*/target"))
            main = (target / "app" / "Main.py").read_text(encoding="utf-8")
            point = (target / "geo" / "Point.py").read_text(encoding="utf-8")
            error = (target / "geo" / "HorsLimite.py").read_text(encoding="utf-8")
            launcher = (target / "run.py").read_text(encoding="utf-8")
            packages = sorted(str(p.relative_to(target)) for p in target.rglob("__init__.py"))
            run = subprocess.run([sys.executable, "run.py", "app/Main"], cwd=target, capture_output=True, text=True,
                                 env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"})
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["app/Main.java"], ("translated", "app/Main.py"))
        self.assertEqual(statuses["geo/HorsLimite.java"], ("translated", "geo/HorsLimite.py"))
        self.assertIn("from geo.HorsLimite import HorsLimite\nfrom geo.Point import Point\n", main)
        self.assertIn('class HorsLimite(RuntimeException):\n    _java_name = "geo.HorsLimite"\n', error)
        self.assertIn('raise HorsLimite(f"négatif : {x}")', point)
        self.assertIn('"app/Main": "app.Main"', launcher)
        self.assertEqual(packages, ["app/__init__.py", "geo/__init__.py"])
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py app/Main"])
        self.assertEqual([s["source_command"] for s in translation["launch_scripts"]],
                         ["javac -d out app/Main.java geo/HorsLimite.java geo/Point.java && java -cp out app.Main"])
        self.assertEqual(run.stdout, "19\nrefusé : négatif : -2 / geo.HorsLimite: négatif : -2\n", run.stderr)

    @unittest.skipUnless(select_runner().is_isolation_available and "java" in getattr(select_runner(), "tools", {}),
                         "sandbox ou Java indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertEqual(report["verdict"], "no_difference", report["message"])
        programs = report["behaviour"]["programs"]
        self.assertEqual([p["outcome"] for p in programs], ["identical"])
        self.assertEqual(programs[0]["target"]["stdout"], "19\nrefusé : négatif : -2 / geo.HorsLimite: négatif : -2\n")
        functions = report["behaviour"]["functions"]
        self.assertEqual({f["function"] for f in functions}, {"carre"})
        self.assertTrue(all(f["outcome"] == "identical" for f in functions))
        self.assertIn("Point.getX", {u["element"] for u in report["unverified"]})
        self.assertEqual(report["syntax"]["target"]["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_python_layer_adds_cases_written_in_java(self) -> None:
        kotlin = {c.id for c in suite.load_catalog("java->kotlin")}
        cases = suite.load_catalog("java->python")
        self.assertTrue(kotlin < {c.id for c in cases})
        added = [c for c in cases if c.id not in kotlin]
        self.assertGreaterEqual(len(added), 10)
        self.assertTrue(all(p.endswith(".java") for c in added for p in c.files))
        self.assertEqual(suite.DIRECTIONS["java->python"][:2], ("java", "python"))


if __name__ == "__main__":
    unittest.main()
