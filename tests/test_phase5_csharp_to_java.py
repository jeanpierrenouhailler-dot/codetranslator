"""Phase 5: C# -> Java. The subset of C# is read by the Java front end (subclasses of its parser and lowering); the Java
produced keeps the behaviours of .NET through the runtime class dotnet.DotNet (text of numbers, formats, parsing,
exceptions). csc and dotnet of the machine run the C# side, javac and java the Java side, the sandbox compares them."""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import struct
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
from languages.csharp.frontend import outline_csharp, parse_csharp_project, parse_csharp_to_ir, resolve_csharp, symbol_index
from languages.csharp.names import camel, java_field, java_method
from languages.java.dotnet import RUNTIME_PATH, runtime_source
from languages.java.from_csharp import CSharpToJava
from languages.registry import create_default_registry
from sandbox import select_runner

JAVA, JAVAC = shutil.which("java"), shutil.which("javac")
DOTNET_ROOT = Path("/usr/share/dotnet")
CSC = sorted(DOTNET_ROOT.glob("sdk/*/Roslyn/bincore/csc.dll"))
REFERENCES = sorted(DOTNET_ROOT.glob("packs/Microsoft.NETCore.App.Ref/*/ref/net*"))
RUNTIMES = sorted(DOTNET_ROOT.glob("shared/Microsoft.NETCore.App/*"))
DOTNET = bool(CSC and REFERENCES and RUNTIMES and (DOTNET_ROOT / "dotnet").is_file())
TOOLS = bool(JAVA and JAVAC and DOTNET)
# .NET without telemetry, in the invariant culture, with its messages in English.
DOTNET_ENV = {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_UI_LANGUAGE": "en",
              "DOTNET_SYSTEM_GLOBALIZATION_INVARIANT": "1", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1"}

SAMPLE = '''\
// Notes d'une classe
using System;
using System.Collections.Generic;
using System.Text;

namespace Ecole
{
    public static class Notes
    {
        public const int Seuil = 10;
        private static int appels;

        public static double Moyenne(int[] notes)
        {
            appels++;
            if (notes.Length == 0)
            {
                throw new ArgumentException("aucune note", nameof(notes));
            }
            long somme = 0;
            foreach (int n in notes)
            {
                somme += n;
            }
            return (double)somme / notes.Length;
        }

        public static string Mention(int note) => (note / 4) switch
        {
            4 or 5 => "très bien",
            3 => "bien",
            _ => "insuffisant",
        };

        public static string Resume(List<int> notes)
        {
            var sb = new StringBuilder();
            foreach (int n in notes)
            {
                sb.Append($"{n,3}:{Mention(n)}|");
            }
            return sb.ToString() + $" {Moyenne(notes.ToArray()):F2} {1e20} {0.1 + 0.2} {true}";
        }

        public static void Main(string[] args)
        {
            var notes = new List<int> { 12, 17, 9 };
            Console.WriteLine(Resume(notes));
            Console.WriteLine($"{int.Parse(" 42 ") / 8} {Math.Round(2.5)} {7 % -3} {(char)('a' + 2)}");
            try
            {
                Moyenne(new int[0]);
            }
            catch (ArgumentException e)
            {
                Console.WriteLine($"erreur : {e.Message} {appels}");
            }
            int zero = notes.Count - 3;
            Console.WriteLine(notes[0] / zero);
        }
    }
}
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "Notes.cs") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("csharp", "java", path, code))


def java(code: str, path: str = "M.cs") -> str:
    result = parse_csharp_to_ir(path, code)
    assert result.ir_module is not None, result.message
    text, diagnostics = CSharpToJava().generate(result.ir_module)
    assert not diagnostics, [d.message for d in diagnostics]
    return text


def codes(code: str, path: str = "M.cs") -> set[str]:
    return {d.code for d in parse_csharp_to_ir(path, code).diagnostics}


def _csc(sources: list[Path], output: Path, folder: Path) -> None:
    references = [f"-r:{r}" for r in sorted(REFERENCES[-1].glob("*.dll"))]
    subprocess.run([str(DOTNET_ROOT / "dotnet"), str(CSC[-1]), "-nologo", "-warn:0", "-langversion:latest", f"-out:{output}",
                    *references, *map(str, sources)], cwd=folder, check=True, capture_output=True, env={**os.environ, **DOTNET_ENV})
    version = RUNTIMES[-1].name
    output.with_suffix(".runtimeconfig.json").write_text(json.dumps({"runtimeOptions": {
        "tfm": "net" + ".".join(version.split(".")[:2]), "framework": {"name": "Microsoft.NETCore.App", "version": version},
        "configProperties": {"System.Globalization.Invariant": True}}}), encoding="utf-8")


def run_both(csharp: dict[str, str], main: str) -> tuple[tuple[str, int], tuple[str, int]]:
    """Compile the C# files and their translation on the host, run both programs; returns (stdout, exit code) of each."""
    results = parse_csharp_project(csharp, lambda importer, specifier: None)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in csharp.items():
            (root / "cs" / path).parent.mkdir(parents=True, exist_ok=True)
            (root / "cs" / path).write_text(text, encoding="utf-8")
            module = results[path].ir_module
            assert module is not None, results[path].message
            code, diagnostics = CSharpToJava().generate(module)
            package, _, name = module.name.rpartition(".")
            target = root / "java" / package.replace(".", "/") / f"{name}.java"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
        (root / "java" / RUNTIME_PATH).parent.mkdir(parents=True, exist_ok=True)
        (root / "java" / RUNTIME_PATH).write_text(runtime_source(), encoding="utf-8")
        _csc(sorted((root / "cs").rglob("*.cs")), root / "program.dll", root / "cs")
        expected = subprocess.run([str(DOTNET_ROOT / "dotnet"), "program.dll"], cwd=root, capture_output=True,
                                  env={**os.environ, **DOTNET_ENV}, check=False)
        # .NET aborts on an unhandled exception (SIGABRT, which a shell reports as 134); the Java side exits with 134.
        status = 128 + 6 if expected.returncode == -6 else expected.returncode
        sources = sorted(str(p.relative_to(root / "java")) for p in (root / "java").rglob("*.java"))
        environment = {"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}
        subprocess.run([JAVAC, "-encoding", "UTF-8", "-d", "../jout", *sources], cwd=root / "java", check=True, env=environment)  # type: ignore[list-item]
        observed = subprocess.run([JAVA, "-cp", "jout", main], cwd=root, capture_output=True, env=environment, check=False)  # type: ignore[list-item]
    return (expected.stdout.decode("utf-8"), status), (observed.stdout.decode("utf-8"), observed.returncode)


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_java(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        self.assertIn("package Ecole;\n\nimport dotnet.DotNet;\n", code)
        self.assertIn("public class Notes {", code)
        self.assertIn("public static final int seuil = 10;", code)
        self.assertIn("private static int appels = 0;", code)
        self.assertIn("public static double moyenne(int[] notes) {", code)
        self.assertIn("throw new IllegalArgumentException(DotNet.withParam(\"aucune note\", \"notes\"));", code)
        self.assertIn("case 4, 5 -> \"tr\\u00e8s bien\";", code)
        self.assertIn("DotNet.align(String.valueOf(n), 3)", code)
        self.assertIn("DotNet.format(moyenne(DotNet.toIntArray(notes)), \"F2\")", code)
        self.assertIn("DotNet.str(Math.rint(2.5))", code)  # Math.Round rounds half to even
        self.assertIn("DotNet.div((int) DotNet.get(notes, 0), zero)", code)  # int.MinValue / -1 overflows in .NET
        self.assertIn("public static void main(String[] args) {\n        DotNet.run(() -> Main(args));\n    }", code)
        self.assertEqual(result.validation["status"], "passed", result.validation)

    @unittest.skipUnless(TOOLS, "dotnet, java ou javac absent")
    def test_dotnet_and_java_print_the_same_thing(self) -> None:
        expected, observed = run_both({"Notes.cs": SAMPLE}, "Ecole.Notes")
        self.assertEqual(observed, expected)
        self.assertEqual(expected[1], 134)  # the division by zero is not caught: .NET aborts
        self.assertIn(" 12:bien| 17:très bien|  9:insuffisant| 12.67 1E+20 0.30000000000000004 True", observed[0])
        self.assertIn("5 2 1 c", observed[0])
        self.assertIn("erreur : aucune note (Parameter 'notes') 2", observed[0])

    def test_members_take_the_case_of_java(self) -> None:
        self.assertEqual([camel(n) for n in ("Count", "HTMLText", "IO", "X", "_x", "x2", "MAX_SIZE")],
                         ["count", "htmlText", "IO", "x", "_x", "x2", "MAX_SIZE"])
        self.assertEqual(java_method("Wait"), "Wait")  # java.lang.Object.wait would be redefined
        self.assertEqual(java_method("Main"), "Main")
        self.assertEqual(java_field("Class"), "class_")
        code = java("class M {\n    static int Count;\n    static int Add(int a) { Count += a; return Count; }\n"
                    "    static void Main() { System.Console.WriteLine(Add(2)); }\n}\n")
        self.assertIn("private static int count = 0;", code)
        self.assertIn("private static int add(int a) {", code)
        self.assertIn("System.out.println(add(2));", code)

    def test_dotnet_rules_become_calls_of_the_runtime_class(self) -> None:
        code = java("using System;\nclass M {\n    public static string F(int a, int b, double x) {\n"
                    "        return (a / b) + \" \" + (a % 3) + \" \" + x + \" \" + (x > 1) + \" \" + x.ToString(\"N2\");\n"
                    "    }\n    static void Main() { }\n}\n")
        self.assertIn("DotNet.div(a, b)", code)  # int.MinValue / -1 raises OverflowException in .NET
        self.assertIn("a % 3", code)  # a constant divisor other than -1: Java's operator gives the same result
        self.assertIn("DotNet.str(x)", code)
        self.assertIn("DotNet.str(x > 1.0)", code)
        self.assertIn("DotNet.format(x, \"N2\")", code)

    def test_what_java_cannot_express_is_refused(self) -> None:
        self.assertIn("NULL_UNSUPPORTED", codes("class M {\n    static string F() { return null; }\n}\n"))
        self.assertIn("GENERICS_UNSUPPORTED", codes("class M {\n    static T F<T>(T x) => x;\n}\n"))
        self.assertIn("LAMBDA_UNSUPPORTED", codes("using System;\nclass M {\n    static int F() { Func<int> f = () => 1; return f(); }\n}\n"))
        self.assertIn("INHERITANCE_UNSUPPORTED", codes("class A {\n    public virtual int F() => 1;\n}\n"))
        self.assertIn("STRUCT_UNSUPPORTED", codes("struct P {\n    public int X;\n}\n"))
        self.assertIn("MAP_UNSUPPORTED", codes("using System.Collections.Generic;\nclass M {\n"
                                               "    static int F() { var d = new Dictionary<int, int>(); return d.Count; }\n}\n"))
        self.assertIn("CULTURE_UNSUPPORTED", codes("class M {\n    static int F(string a) => a.CompareTo(\"b\");\n}\n"))
        self.assertIn("LIST_MODIFIED_IN_FOREACH", codes("using System.Collections.Generic;\nclass M {\n    static void F(List<int> l) {\n"
                                                        "        foreach (int x in l) l.Add(x);\n    }\n}\n"))
        # C# refuses to compile an overflowing constant expression (CS0220) or a division by the constant zero.
        self.assertIn("PARSE_ERROR", codes("class M {\n    static int F() => int.MaxValue + 1;\n}\n"))
        self.assertIn("PARSE_ERROR", codes("class M {\n    static int F() { const int K = 2000000000; return K + K; }\n}\n"))
        self.assertIn("PARSE_ERROR", codes("class M {\n    static int F() => 5 / 0;\n}\n"))
        self.assertNotIn("PARSE_ERROR", codes("class M {\n    static int F(int a) => a / 0;\n}\n"))  # csc accepts it
        self.assertNotIn("PARSE_ERROR", codes("class M {\n    static long F() => int.MaxValue + 1L;\n}\n"))
        # Two members whose Java names would be the same.
        self.assertIn("NAME_CONFLICT", codes("class M {\n    static int count;\n    static int Count;\n}\n"))

    def test_approximations_and_culture_are_announced(self) -> None:
        self.assertIn("FLOAT_PRECISION_DIFFERENCE", codes("using System;\nclass M {\n    static double F(double x) => Math.Sin(x);\n}\n"))
        self.assertIn("CULTURE_SENSITIVE_COMPARISON", codes("class M {\n    static bool F(string s) => s.StartsWith(\"a\");\n}\n"))

    def test_only_csharp_to_java_is_offered(self) -> None:
        registry = create_default_registry()
        adapter = registry.get("csharp")
        self.assertEqual(adapter.file_extensions, (".cs",))
        self.assertFalse(adapter.capabilities.from_ir)
        with self.assertRaises(NotImplementedError):
            adapter.generate_from_ir(parse_csharp_to_ir("M.cs", "class M {\n}\n").ir_module)  # type: ignore[arg-type]


def _bits(value: float) -> str:
    return format(struct.unpack("<Q", struct.pack("<d", value))[0], "x")


@unittest.skipUnless(TOOLS, "dotnet, java ou javac absent")
class DifferentialTests(unittest.TestCase):
    """DotNet.java against .NET itself: the text of doubles and floats, the standard formats, the parsing of numbers."""

    def test_numbers_are_written_and_read_as_dotnet_does(self) -> None:
        rng = random.Random(18)
        lines = []
        for _ in range(600):
            value = struct.unpack("<d", struct.pack("<Q", rng.getrandbits(64)))[0]
            if value == value:
                lines.append(f"d\t{_bits(value)}")
        for value in (0.1, 1e15, 1e16, 1e17, 1e-4, 1e-5, 5e-324, 123456789012.345, -0.0, 2.5, 0.125, 1 / 3):
            lines.append(f"d\t{_bits(value)}")
        for _ in range(300):
            bits = rng.getrandbits(32)
            if struct.unpack("<f", struct.pack("<I", bits))[0] == struct.unpack("<f", struct.pack("<I", bits))[0]:
                lines.append(f"f\t{bits:x}")
        for _ in range(400):
            value = rng.choice([rng.uniform(-1e7, 1e7), rng.randint(-1000, 1000) / 8, rng.uniform(-1, 1) * 10 ** rng.randint(-6, 20)])
            lines.append(f"fmt\t{_bits(value)}\t{rng.choice(['F', 'F0', 'F2', 'F3', 'N', 'N0', 'E', 'E2', 'e3', 'P1', 'P0'])}")
        for _ in range(200):
            value = rng.choice([0, 1, -1, 255, -255, 2**31 - 1, -2**31, rng.randint(-10**9, 10**9)])
            lines.append(f"ifmt\t{value}\t{rng.choice(['D', 'D5', 'X', 'x4', 'N0', 'F2', 'E2', 'P0'])}")
        for text in (" 42 ", "-0", "+7", "2147483648", "1_000", "", "1,000.5", "1e400", "-nan", ".5", "5.", "1.2.3", "Infinity",
                     "0x10", "1 2", "\t8\n", "9223372036854775808", "1,,2", "e5", "-.5"):
            lines.append("p\t" + text.encode("unicode_escape").decode())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "in.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (root / "P.cs").write_text(_DOTNET_PROBE, encoding="utf-8")
            (root / "J.java").write_text(_JAVA_PROBE, encoding="utf-8")
            (root / "dotnet").mkdir()
            (root / "dotnet" / "DotNet.java").write_text(runtime_source(), encoding="utf-8")
            _csc([root / "P.cs"], root / "p.dll", root)
            expected = subprocess.run([str(DOTNET_ROOT / "dotnet"), "p.dll", "in.txt"], cwd=root, capture_output=True,
                                      env={**os.environ, **DOTNET_ENV}, check=True).stdout.decode("utf-8").split("\n")
            subprocess.run([JAVAC, "-d", "out", "J.java", "dotnet/DotNet.java"], cwd=root, check=True)  # type: ignore[list-item]
            observed = subprocess.run([JAVA, "-cp", "out", "J", "in.txt"], cwd=root, capture_output=True,  # type: ignore[list-item]
                                      check=True).stdout.decode("utf-8").split("\n")
        self.assertEqual(len(observed), len(expected))
        different = [(line, e, o) for line, e, o in zip(lines, expected, observed) if e != o]
        self.assertEqual(different, [])


_DOTNET_PROBE = r'''
using System;
using System.IO;
using System.Text.RegularExpressions;
class P {
  static string Try(Func<string> f) { try { return f(); } catch (Exception e) { return e.GetType().Name + ":" + e.Message; } }
  static void Main(string[] a) {
    var o = new StreamWriter(Console.OpenStandardOutput()); o.NewLine = "\n";
    foreach (var line in File.ReadAllLines(a[0])) {
      var p = line.Split('\t');
      switch (p[0]) {
        case "d": o.WriteLine(BitConverter.Int64BitsToDouble(Convert.ToInt64(p[1], 16)).ToString()); break;
        case "f": o.WriteLine(BitConverter.Int32BitsToSingle((int)Convert.ToUInt32(p[1], 16)).ToString()); break;
        case "fmt": o.WriteLine(BitConverter.Int64BitsToDouble(Convert.ToInt64(p[1], 16)).ToString(p[2])); break;
        case "ifmt": o.WriteLine(int.Parse(p[1]).ToString(p[2])); break;
        case "p": { string s = Regex.Unescape(p.Length > 1 ? p[1] : ""); o.WriteLine(Try(() => int.Parse(s).ToString()) + " | "
            + Try(() => long.Parse(s).ToString()) + " | " + Try(() => double.Parse(s).ToString())); break; }
      }
    }
    o.Flush();
  }
}
'''

_JAVA_PROBE = r'''
import java.nio.file.*;
import dotnet.DotNet;
public class J {
  interface S { String get(); }
  static String tryit(S f) { try { return f.get(); } catch (RuntimeException e) { return DotNet.netName(e) + ":" + DotNet.message(e); } }
  static String un(String s) {
    StringBuilder b = new StringBuilder();
    for (int i = 0; i < s.length(); i++) { char c = s.charAt(i);
      if (c == '\\' && i + 1 < s.length()) { char n = s.charAt(++i);
        switch (n) { case 'n': b.append('\n'); break; case 't': b.append('\t'); break; case 'x': b.append((char) Integer.parseInt(s.substring(i + 1, i + 3), 16)); i += 2; break;
          default: b.append('\\').append(n); }
      } else b.append(c); }
    return b.toString();
  }
  public static void main(String[] a) throws Exception {
    StringBuilder o = new StringBuilder();
    for (String line : Files.readAllLines(Path.of(a[0]))) {
      String[] p = line.split("\t", -1);
      switch (p[0]) {
        case "d": o.append(DotNet.str(Double.longBitsToDouble(Long.parseUnsignedLong(p[1], 16)))); break;
        case "f": o.append(DotNet.str(Float.intBitsToFloat((int) Long.parseLong(p[1], 16)))); break;
        case "fmt": o.append(DotNet.format(Double.longBitsToDouble(Long.parseUnsignedLong(p[1], 16)), p[2])); break;
        case "ifmt": o.append(DotNet.format(Integer.parseInt(p[1]), p[2])); break;
        case "p": { String s = un(p.length > 1 ? p[1] : ""); o.append(tryit(() -> String.valueOf(DotNet.parseInt(s)))).append(" | ")
            .append(tryit(() -> String.valueOf(DotNet.parseLong(s)))).append(" | ").append(tryit(() -> DotNet.str(DotNet.parseDouble(s)))); break; }
      }
      o.append('\n');
    }
    System.out.print(o);
  }
}
'''


class ProjectTests(unittest.TestCase):
    FILES = {
        "Geo/OutOfBounds.cs": "using System;\n\nnamespace Geo\n{\n    public class OutOfBounds : Exception\n    {\n"
                              "        public OutOfBounds(string message) : base(message) { }\n    }\n}\n",
        "Geo/Point.cs": "namespace Geo;\n\npublic class Point\n{\n    public int X { get; }\n\n    public Point(int x)\n    {\n"
                        "        if (x < 0) throw new OutOfBounds(\"négatif : \" + x);\n        X = x;\n    }\n\n"
                        "    public static int Square(int n) => n * n;\n}\n",
        "Program.cs": "using System;\nusing Geo;\n\nnamespace App\n{\n    public static class Program\n    {\n"
                      "        public static void Main()\n        {\n            Console.WriteLine(new Point(3).X + Point.Square(4));\n"
                      "            try\n            {\n                new Point(-2);\n            }\n            catch (OutOfBounds e)\n"
                      "            {\n                Console.WriteLine(\"refusé : \" + e.Message);\n            }\n        }\n    }\n}\n",
    }

    def test_classes_are_found_by_their_namespace(self) -> None:
        index = symbol_index(self.FILES)
        self.assertEqual(index, {"Geo.OutOfBounds": "Geo/OutOfBounds.cs", "Geo.Point": "Geo/Point.cs", "App.Program": "Program.cs"})
        self.assertEqual(resolve_csharp(index, "Program.cs", "App|Geo|;Point"), ("internal", "Geo/Point.cs"))
        self.assertEqual(resolve_csharp(index, "Program.cs", "System"), ("stdlib", None))
        self.assertEqual(resolve_csharp(index, "Program.cs", "Geo"), ("builtin", None))
        resolver = ModuleResolver("csharp", set(self.FILES))
        resolver.symbols = index
        self.assertEqual(resolver.resolve("Program.cs", "Geo.cs;Point").status, "header")
        self.assertEqual(resolver.resolve("Program.cs", "Geo/Point.cs").path, "Geo/Point.cs")
        outline = outline_csharp("Program.cs", self.FILES["Program.cs"])
        self.assertTrue(outline.has_main_guard)
        results = parse_csharp_project(self.FILES, lambda importer, specifier: None)
        imports = results["Program.cs"].ir_module.imports  # type: ignore[union-attr]
        self.assertEqual(sorted(i.source for i in imports), ["Geo/OutOfBounds.cs", "Geo/Point.cs"])

    def test_a_file_that_uses_a_blocked_class_is_blocked(self) -> None:
        files = {**self.FILES, "Geo/Point.cs": self.FILES["Geo/Point.cs"].replace("n * n", "n * n + (null == null ? 0 : 1)")}
        results = parse_csharp_project(files, lambda importer, specifier: None)
        self.assertEqual(results["Geo/Point.cs"].diagnostics[0].code, "NULL_UNSUPPORTED")
        self.assertEqual(results["Program.cs"].diagnostics[0].code, "DEPENDENCY_BLOCKED")
        self.assertIsNotNone(results["Geo/OutOfBounds.cs"].ir_module)

    def test_the_layout_follows_the_namespaces(self) -> None:
        names = {"Geo/Point.cs": "Geo.Point", "Program.cs": "App.Program"}
        layout = plan_layout(sorted(self.FILES), "csharp", set(), "java", names)
        self.assertEqual(layout.paths["Geo/Point.cs"], "Geo/Point.java")
        self.assertEqual(layout.paths["Program.cs"], "App/Program.java")
        self.assertEqual(layout.paths["Geo/OutOfBounds.cs"], "OutOfBounds.java")  # no module name given: the file stem

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "java"})
        return service, project_id

    def test_a_project_becomes_java_packages_with_the_runtime_class(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
            target = next(Path(folder).glob("workspaces/*/target"))
            main = (target / "App" / "Program.java").read_text(encoding="utf-8")
            runtime = (target / RUNTIME_PATH).read_text(encoding="utf-8")
            build = (target / "BUILD-java.md").read_text(encoding="utf-8")
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["Program.cs"], ("translated", "App/Program.java"))
        self.assertEqual(statuses["Geo/OutOfBounds.cs"], ("translated", "Geo/OutOfBounds.java"))
        self.assertIn("package App;\n\nimport dotnet.DotNet;\nimport Geo.OutOfBounds;\nimport Geo.Point;\n", main)
        self.assertIn("System.out.println(new Point(3).x + Point.square(4));", main)  # a get-only auto-property is a field
        self.assertEqual(runtime, runtime_source())
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["java -cp out App.Program"])
        self.assertIn("javac -encoding UTF-8 -d out $(find . -name '*.java')", build)
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available and "csharp" in getattr(select_runner(), "tools", {}),
                         "sandbox ou SDK .NET indisponible : le projet n'est pas exécuté")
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
        self.assertEqual({f["function"] for f in functions}, {"Square"})
        self.assertTrue(all(f["outcome"] == "identical" for f in functions))
        self.assertIn("Point.constructeur", {u["element"] for u in report["unverified"]})
        self.assertEqual(set(report["environment"]["runtimes"]), {"java", "csharp"})
        self.assertEqual(report["compilation"]["source"]["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_csharp_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("csharp->java")
        self.assertTrue(all(p.endswith(".cs") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))
        declared = re.compile(r"^(?:\w+ )*(?:class|interface|enum|record|struct) (\w+)", re.M)
        names = [n for c in cases if len(c.files) == 1 for code in c.files.values() for n in declared.findall(code)]
        self.assertEqual(len(names), len(set(names)), "deux cas d'un même groupe déclareraient la même classe")


if __name__ == "__main__":
    unittest.main()
