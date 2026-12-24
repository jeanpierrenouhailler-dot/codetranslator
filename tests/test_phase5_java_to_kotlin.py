"""Phase 5: Java -> Kotlin. Java's implicit rules (promotions, narrowing compound assignments, integer overflow, char
arithmetic, == on objects, for loops) become explicit Kotlin of the same JVM; javac and kotlinc of the machine check
both programs, the sandbox compares them."""

from __future__ import annotations

import os
import random
import re
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.java.source.frontend import outline_java, parse_java_project, parse_java_to_ir, resolve_java
from languages.kotlin.generator import KotlinGenerator
from languages.kotlin.naming import kotlin_name
from languages.kotlin.validator import parse as parse_kotlinc
from languages.registry import create_default_registry
from sandbox import select_runner
from sandbox.bubblewrap import KOTLIN_COMPILER, KOTLIN_JARS, kotlin_home

JAVA, JAVAC, KOTLIN = shutil.which("java"), shutil.which("javac"), kotlin_home()
TOOLS = bool(JAVA and JAVAC and KOTLIN)

SAMPLE = '''\
// Notes d'une classe
import java.util.ArrayList;
import java.util.List;

public class Notes {
    static final int SEUIL = 10;
    private static int appels = 0;

    static double moyenne(int[] notes) {
        appels++;
        if (notes.length == 0) {
            throw new IllegalArgumentException("aucune note");
        }
        long somme = 0;
        for (int n : notes) {
            somme += n;
        }
        return (double) somme / notes.length;
    }

    static String mention(int note) {
        return switch (note / 4) {
            case 4, 5 -> "très bien";
            case 3 -> "bien";
            default -> "insuffisant";
        };
    }

    static String motif(int n) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0, k = n; i < k; i += 2, k--) {
            if (i == 2) continue;
            sb.append(i).append(':').append(k).append(' ');
        }
        char c = 'x';
        c += 1;
        byte b = (byte) 200;
        return sb.toString() + c + b + " " + (long) n * n;
    }

    static long carre(int n) {
        return (long) n * n;
    }

    public static void main(String[] args) {
        int[] notes = {12, 17, 8, 10};
        List<Integer> admis = new ArrayList<>();
        for (int i = 0; i < notes.length; i++) {
            if (notes[i] >= SEUIL) {
                admis.add(notes[i]);
            }
            System.out.println((i + 1) + ". " + notes[i] + " " + mention(notes[i]));
        }
        System.out.println("moyenne " + moyenne(notes) + ", admis " + admis + " " + motif(9) + " " + carre(70000));
        try {
            moyenne(new int[0]);
        } catch (IllegalArgumentException e) {
            System.out.println("erreur : " + e.getMessage() + " " + appels);
        }
    }
}
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "Notes.java") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("java", "kotlin", path, code))


def kotlin(code: str, path: str = "M.java") -> str:
    result = parse_java_to_ir(path, code)
    assert result.ir_module is not None, result.message
    text, diagnostics = KotlinGenerator().generate(result.ir_module)
    assert not diagnostics, [d.message for d in diagnostics]
    return text


def codes(code: str, path: str = "M.java") -> set[str]:
    return {d.code for d in parse_java_to_ir(path, code).diagnostics}


def run_both(java: dict[str, str], main: str) -> tuple[str, str]:
    """Compile the Java files and their translation on the host, run `main` on both sides; returns both outputs."""
    assert JAVA and JAVAC and KOTLIN
    results = parse_java_project(java, lambda importer, specifier: None)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in java.items():
            (root / "java" / path).parent.mkdir(parents=True, exist_ok=True)
            (root / "java" / path).write_text(text, encoding="utf-8")
            module = results[path].ir_module
            assert module is not None, results[path].message
            code, diagnostics = KotlinGenerator().generate(module)
            assert not diagnostics, [d.message for d in diagnostics]
            target = root / "kotlin" / (path.removesuffix(".java") + ".kt")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
        environment = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}
        subprocess.run([JAVAC, "-encoding", "UTF-8", "-d", "../jout", *java], cwd=root / "java", check=True, env=environment)
        expected = subprocess.run([JAVA, "-Xss8m", "-cp", "jout", main], cwd=root, capture_output=True, check=True, env=environment)
        classpath = os.pathsep.join(str(Path(KOTLIN) / jar) for jar in KOTLIN_JARS)
        sources = sorted(str(p.relative_to(root / "kotlin")) for p in (root / "kotlin").rglob("*.kt"))
        subprocess.run([JAVA, f"-Dkotlin.home={KOTLIN}", "-cp", classpath, KOTLIN_COMPILER, "-no-reflect", "-nowarn",
                        "-jvm-target", "21", "-d", "../kout", *sources], cwd=root / "kotlin", check=True, capture_output=True,
                       env=environment)
        stdlib = str(Path(KOTLIN) / "lib" / "kotlin-stdlib.jar")
        observed = subprocess.run([JAVA, "-Xss8m", "-cp", f"kout{os.pathsep}{stdlib}", main], cwd=root, capture_output=True,
                                  check=True, env=environment)
    return expected.stdout.decode("utf-8"), observed.stdout.decode("utf-8")


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_kotlin(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        self.assertIn("object Notes {", code)
        self.assertIn("const val SEUIL = 10", code)
        self.assertIn("private var appels: Int = 0", code)
        self.assertIn("@JvmStatic\n    fun moyenne(notes: IntArray): Double {", code)
        self.assertIn("for (n in notes) {", code)
        self.assertIn("4, 5 -> \"très bien\"", code)
        self.assertIn("for (i in 0 until notes.size) {", code)
        self.assertIn("@JvmStatic\n    fun main(args: Array<String>) {", code)
        self.assertIn("println(\"erreur : ${e.message} $appels\")", code)
        # The for loop with two counters is a while whose update also runs before the continue.
        self.assertIn("i += 2\n                k--\n                continue", code)
        self.assertIn("c = (c.code + 1).toChar()", code)
        self.assertIn("val b: Byte = 200.toByte()", code)

    @unittest.skipUnless(TOOLS, "java, javac ou kotlinc absent")
    def test_java_and_kotlin_print_the_same_thing(self) -> None:
        expected, observed = run_both({"Notes.java": SAMPLE}, "Notes")
        self.assertEqual(observed, expected)
        self.assertIn("2. 17 très bien", observed)
        self.assertIn("0:9 4:7 y-56 81", observed)
        self.assertIn("4900000000", observed)  # (long) n * n: a Long product, not an Int one that overflows
        self.assertIn("erreur : aucune note 2", observed)

    def test_implicit_conversions_become_explicit(self) -> None:
        code = kotlin("class M {\n    static long f(int a, long b, char c, byte y) {\n        long l = (long) a * a;\n"
                      "        int code = c + 1;\n        short s = (short) (y * 3);\n        y += 100;\n"
                      "        return l + b * a + code + s + (a << b) + y;\n    }\n}\n")
        self.assertIn("val l = a.toLong() * a", code)  # the cast stays: a * a would be an Int product
        self.assertIn("val code = c.code + 1", code)
        self.assertIn("val s: Short = (y * 3).toShort()", code)
        self.assertIn("y = (y + 100).toByte()", code)  # Java's += narrows implicitly
        self.assertIn("l + b * a + code + s + (a shl b.toInt()) + y", code)  # Long * Int is a Long in Kotlin too

    def test_objects_are_compared_by_identity(self) -> None:
        code = kotlin("class M {\n    static boolean f() {\n        Box a = new Box();\n        return a == new Box();\n    }\n}\n"
                      "class Box {\n    int v;\n}\n")
        self.assertIn("return a === Box()", code)

    def test_classes_become_objects_or_classes_with_a_companion(self) -> None:
        code = kotlin("public class M {\n    private final int x;\n    static int made = 0;\n\n    M(int x) {\n        this.x = x;\n"
                      "        made++;\n    }\n\n    M() {\n        this(3);\n    }\n\n    int get() {\n        return x;\n    }\n\n"
                      "    static int twice(int n) {\n        return new M(n).get() * 2;\n    }\n\n    @Override\n"
                      "    public String toString() {\n        return \"M\" + x;\n    }\n}\n")
        self.assertIn("class M {\n    private val x: Int\n", code)
        self.assertIn("constructor() : this(3)", code)
        self.assertIn("override fun toString(): String {", code)
        self.assertIn("companion object {\n        var made: Int = 0\n\n        @JvmStatic\n        fun twice(n: Int): Int {", code)

    def test_loops_become_ranges_when_the_body_keeps_the_counter_and_bound(self) -> None:
        code = kotlin("class M {\n    static int f(int n) {\n        int s = 0;\n        for (int i = n; i >= 0; i -= 3) s += i;\n"
                      "        for (int i = 0; i <= n; i++) s++;\n        for (int i = 0; i < n; i++) {\n            if (s > 100) n--;\n"
                      "        }\n        return s;\n    }\n}\n")
        self.assertIn("for (i in n downTo 0 step 3) {", code)
        self.assertIn("for (i in 0..n) {", code)
        self.assertIn("var i = 0\n        while (i < n) {", code)  # n changes in the body: a while

    def test_what_kotlin_cannot_express_is_refused(self) -> None:
        self.assertIn("NULL_UNSUPPORTED", codes("class M {\n    static String f() {\n        return null;\n    }\n}\n"))
        self.assertIn("GENERICS_UNSUPPORTED", codes("class M<T> {\n}\n"))
        self.assertIn("LAMBDA_UNSUPPORTED", codes("class M {\n    static Runnable f() {\n        return () -> {};\n    }\n}\n"))
        self.assertIn("INTERFACE_UNSUPPORTED", codes("interface M {\n}\n"))
        self.assertIn("INHERITANCE_UNSUPPORTED", codes("class M extends N {\n}\nclass N {\n}\n"))
        self.assertIn("OVERLOAD_UNSUPPORTED", codes("class M {\n    static int f(int a) {\n        return a;\n    }\n\n"
                                                    "    static long f(long a) {\n        return a;\n    }\n}\n"))
        self.assertIn("STRING_IDENTITY_UNSUPPORTED", codes("class M {\n    static boolean f(String a) {\n        return a == \"x\";\n    }\n}\n"))
        self.assertIn("SWITCH_FALLTHROUGH_UNSUPPORTED", codes("class M {\n    static int f(int a) {\n        switch (a) {\n"
                                                              "            case 1:\n                a++;\n            default:\n"
                                                              "                a--;\n        }\n        return a;\n    }\n}\n"))
        self.assertIn("SWITCH_BREAK_UNSUPPORTED", codes("class M {\n    static int f(int a) {\n        switch (a) {\n"
                                                        "            case 1:\n                if (a > 0) break;\n                a++;\n"
                                                        "                break;\n            default:\n                a--;\n"
                                                        "        }\n        return a;\n    }\n}\n"))
        self.assertIn("MAP_UNSUPPORTED", codes("import java.util.HashMap;\nclass M {\n}\n"))
        self.assertIn("STATIC_IMPORT_UNSUPPORTED", codes("import static java.lang.Math.max;\nclass M {\n}\n"))
        self.assertIn("PARSE_ERROR", codes("public class N {\n}\n"))  # a public class lives in the file of its name

    def test_kotlin_keywords_are_escaped(self) -> None:
        self.assertEqual(kotlin_name("object"), "`object`")
        self.assertEqual(kotlin_name("value"), "value")
        code = kotlin("class M {\n    static int when(int in) {\n        int is = in * 2;\n        return is;\n    }\n}\n")
        self.assertIn("fun `when`(`in`: Int): Int {", code)
        self.assertIn("val `is` = `in` * 2", code)

    def test_only_java_to_kotlin_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("java", "kotlin")], "unavailable")
        self.assertNotEqual(matrix[("python", "java")], "unavailable")
        self.assertEqual(matrix[("java", "python")], "unavailable")
        self.assertEqual(matrix[("kotlin", "java")], "unavailable")

    def test_kotlinc_messages_are_read(self) -> None:
        found, other = parse_kotlinc("a/B.kt:2:15: error: syntax error: Expecting an element.\n"
                                     "a/B.kt:4:19: error: return type mismatch: expected 'String', actual 'Int'.\n"
                                     "error: no source files\n")
        self.assertEqual([d.metadata["syntax"] for d in found["a/B.kt"]], [True, False])
        self.assertEqual(found["a/B.kt"][1].location.start.column, 19)  # type: ignore[union-attr]
        self.assertEqual(other, ["error: no source files"])


# -- random expressions ----------------------------------------------------------------------
_NUMERIC = ["byte", "short", "char", "int", "long", "float", "double"]
_INTEGRAL = ["byte", "short", "char", "int", "long"]
_VARIABLES = {"int": "a", "long": "b", "double": "d", "float": "g", "char": "c", "byte": "y", "short": "s", "boolean": "p"}
_LITERALS = {"int": ["0", "3", "-7", "33", "2147483647"], "long": ["3L", "4000000000L"], "double": ["0.5", "-1.25", "1e10"],
             "float": ["0.5f", "-2.5f"], "char": ["'a'", "'0'"], "byte": ["y"], "short": ["s"], "boolean": ["true", "p"]}


def _promoted(t: str) -> str:
    return "int" if t in ("byte", "short", "char") else t


def _binary(x: str, y: str) -> str:
    return next((t for t in ("double", "float", "long") if t in (_promoted(x), _promoted(y))), "int")


def _expression(r: random.Random, depth: int, want: str | None = None) -> tuple[str, str]:
    """A random Java expression and its type, by Java's rules of promotion."""
    if depth == 0 or r.random() < 0.25:
        t = want or r.choice([*_NUMERIC, "boolean"])
        return (_VARIABLES[t] if r.random() < 0.6 else r.choice(_LITERALS[t])), t
    if want == "boolean":
        x, tx = _expression(r, depth - 1, r.choice(_NUMERIC))
        y, ty = _expression(r, depth - 1, r.choice(_NUMERIC))
        return f"({x} {r.choice(['<', '<=', '==', '!='])} {y})", "boolean"
    kind = "cast" if want else r.choice(["arith", "arith", "shift", "bit", "cast", "cast", "unary", "ternary"])
    if kind == "cast":
        x, _ = _expression(r, depth - 1, r.choice(_NUMERIC))
        target = want or r.choice(_NUMERIC)
        return f"(({target}) {x})", target
    if kind == "unary":
        x, tx = _expression(r, depth - 1, r.choice(_NUMERIC))
        return (f"(~{x})" if tx in _INTEGRAL and r.random() < 0.4 else f"(- {x})"), _promoted(tx)
    if kind == "ternary":
        t = r.choice(_NUMERIC)
        test, _ = _expression(r, depth - 1, "boolean")
        return f"({test} ? {_expression(r, depth - 1, t)[0]} : {_expression(r, depth - 1, t)[0]})", t
    pool = _NUMERIC if kind == "arith" else _INTEGRAL
    x, tx = _expression(r, depth - 1, r.choice(pool))
    y, ty = _expression(r, depth - 1, r.choice(pool))
    op = r.choice({"arith": ["+", "-", "*", "/", "%"], "shift": ["<<", ">>", ">>>"], "bit": ["&", "|", "^"]}[kind])
    return f"({x} {op} {y})", _promoted(tx) if kind == "shift" else _binary(tx, ty)


def _random_program(seed: int, count: int) -> str:
    r = random.Random(seed)
    lines = []
    for i in range(count):
        if i % 2:
            expression, _ = _expression(r, 4)
            line = f'System.out.println("{i} " + {expression});'
        else:  # a compound assignment narrows its result to the type of the variable
            t = r.choice(_NUMERIC)
            ops = ["+=", "-=", "*=", "/=", "%="] + (["<<=", ">>>=", "&=", "^="] if t not in ("float", "double") else [])
            op = r.choice(ops)
            value, _ = _expression(r, 2, r.choice(_INTEGRAL if op in ("<<=", ">>>=", "&=", "^=") else _NUMERIC))
            start, _ = _expression(r, 2, t)
            line = f'{t} v = {start}; v {op} {value}; v++; System.out.println("{i} " + v);'
        lines.append(f"        try {{ {line} }} catch (ArithmeticException e) {{ System.out.println(\"{i} \" + e.getMessage()); }}")
    body = "\n".join(lines)
    return (
        "public class Fuzz {\n    static void run(int a, long b, double d, float g, char c, byte y, short s, boolean p) {\n"
        f"{body}\n    }}\n\n    public static void main(String[] args) {{\n"
        "        run(7, -3000000000L, 2.5, -0.75f, 'q', (byte) -100, (short) 30000, true);\n"
        "        run(-2147483648, 9223372036854775807L, -1e-3, 1e20f, '\\u00e9', (byte) 127, (short) -32768, false);\n    }\n}\n"
    )


@unittest.skipUnless(TOOLS, "java, javac ou kotlinc absent")
class DifferentialTests(unittest.TestCase):
    """Random expressions of every primitive type: Java's promotions and narrowing, written out by the translation."""

    def test_random_expressions_and_assignments_give_the_same_values(self) -> None:
        source = _random_program(20261224, 300)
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
                         "            System.out.println(\"refusé : \" + e.getMessage());\n        }\n    }\n}\n",
    }

    def test_classes_are_found_by_their_package(self) -> None:
        paths = set(self.FILES)
        self.assertEqual(resolve_java(paths, "app/Main.java", "geo.Point"), ("internal", "geo/Point.java"))
        self.assertEqual(resolve_java(paths, "app/Main.java", "java.util.List"), ("stdlib", None))
        self.assertEqual(resolve_java(paths, "geo/Point.java", "geo;HorsLimite"), ("internal", "geo/HorsLimite.java"))
        self.assertEqual(resolve_java(paths, "geo/Point.java", "geo;Inconnue")[0], "header")
        self.assertEqual(ModuleResolver("java", paths).resolve("app/Main.java", "geo.Point").path, "geo/Point.java")
        outline = outline_java("app/Main.java", self.FILES["app/Main.java"])
        self.assertTrue(outline.has_main_guard)
        self.assertEqual([i.specifier for i in outline.imports], ["geo.HorsLimite", "geo.Point"])
        results = parse_java_project(self.FILES, lambda importer, specifier: None)
        imports = results["app/Main.java"].ir_module.imports  # type: ignore[union-attr]
        self.assertEqual(sorted(i.resolved_path for i in imports), ["geo/HorsLimite.java", "geo/Point.java"])

    def test_a_file_that_uses_a_blocked_class_is_blocked(self) -> None:
        files = {**self.FILES, "geo/Point.java": self.FILES["geo/Point.java"].replace("return n * n;", "return null;")}
        results = parse_java_project(files, lambda importer, specifier: None)
        self.assertEqual(results["geo/Point.java"].diagnostics[0].code, "NULL_UNSUPPORTED")
        self.assertEqual(results["app/Main.java"].diagnostics[0].code, "DEPENDENCY_BLOCKED")
        self.assertIsNotNone(results["geo/HorsLimite.java"].ir_module)

    def test_the_layout_keeps_the_packages(self) -> None:
        layout = plan_layout(sorted(self.FILES), "java", set(), "kotlin")
        self.assertEqual(layout.paths["geo/Point.java"], "geo/Point.kt")
        self.assertEqual(layout.paths["app/Main.java"], "app/Main.kt")

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "kotlin"})
        return service, project_id

    def test_a_project_becomes_kotlin_files_with_a_build_note(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
            target = next(Path(folder).glob("workspaces/*/target"))
            main = (target / "app" / "Main.kt").read_text(encoding="utf-8")
            build = (target / "BUILD-kotlin.md").read_text(encoding="utf-8")
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["app/Main.java"], ("translated", "app/Main.kt"))
        self.assertEqual(statuses["geo/HorsLimite.java"], ("translated", "geo/HorsLimite.kt"))
        self.assertIn("package app\n\nimport geo.HorsLimite\nimport geo.Point\n", main)
        self.assertIn("println(Point(3).getX() + Point.carre(4))", main)
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["kotlin -cp out app.Main"])
        self.assertIn("kotlinc -jvm-target 21 -d out $(find . -name '*.kt')", build)
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available and "kotlin" in getattr(select_runner(), "tools", {}),
                         "sandbox ou Kotlin indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertEqual(report["verdict"], "no_difference", report["message"])
        programs = report["behaviour"]["programs"]
        self.assertEqual([p["outcome"] for p in programs], ["identical"])
        self.assertEqual(programs[0]["source"]["stdout"], "19\nrefusé : négatif : -2\n")
        functions = report["behaviour"]["functions"]
        self.assertEqual({f["function"] for f in functions}, {"carre"})
        self.assertTrue(all(f["outcome"] == "identical" for f in functions))
        # Instance methods are only exercised through the code that calls them: the report says so.
        self.assertIn("Point.getX", {u["element"] for u in report["unverified"]})
        self.assertEqual(set(report["environment"]["runtimes"]), {"java", "kotlinc"})
        self.assertEqual(report["syntax"]["target"]["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_java_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("java->kotlin")
        self.assertTrue(all(p.endswith(".java") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))
        declared = re.compile(r"^(?:\w+ )*(?:class|interface|enum|record) (\w+)", re.M)
        names = [n for c in cases if len(c.files) == 1 for code in c.files.values() for n in declared.findall(code)]
        self.assertEqual(len(names), len(set(names)), "deux cas d'un même groupe déclareraient la même classe")


if __name__ == "__main__":
    unittest.main()
