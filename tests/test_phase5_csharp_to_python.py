"""Phase 5: C# -> Python. The same C# subset as towards Java (languages/csharp) becomes Python classes; the helpers of
languages/python/jrt.py keep the rules C# shares with Java (32- and 64-bit integers, UTF-16 strings), those of
languages/python/dnrt.py what .NET defines (the text of numbers, formats, parsing, the messages of exceptions). csc and
dotnet of the machine run the C# side."""

from __future__ import annotations

import ast
import os
import random
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.project.model import TARGETS
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.csharp.frontend import parse_csharp_project, parse_csharp_to_ir
from languages.python.from_csharp import CSharpPythonGenerator
from languages.python.from_ruby import runtime_code
from languages.registry import TRANSLATION_PAIRS, create_default_registry
from sandbox import select_runner
from tests.test_phase5_csharp_to_java import _DOTNET_PROBE, DOTNET, DOTNET_ENV, DOTNET_ROOT, SAMPLE, _bits, _csc

_ENGINE = TranslationEngine(create_default_registry())
_RUNTIME_FILES = tuple(Path(__file__).resolve().parents[1] / "languages" / "python" / name for name in ("jrt.py", "dnrt.py"))


def translate(code: str, path: str = "Notes.cs") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("csharp", "python", path, code))


def python(code: str, path: str = "M.cs") -> tuple[str, list[Any]]:
    result = parse_csharp_to_ir(path, code)
    assert result.ir_module is not None, result.message
    return CSharpPythonGenerator().generate(result.ir_module)


def runtime() -> dict[str, Any]:
    """Every definition of jrt.py and dnrt.py, as a translated module carries them."""
    names = set()
    for path in _RUNTIME_FILES:
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    namespace: dict[str, Any] = {"__name__": "dnrt_test"}
    exec(compile(runtime_code(names, _RUNTIME_FILES), "dnrt", "exec"), namespace)  # noqa: S102 - the runtime of the repository
    return namespace


def run_both(csharp: dict[str, str], entry: str) -> tuple[tuple[str, int], tuple[str, int]]:
    """Compile and run the C# files, translate them and run the module of the file `entry`; (stdout, exit code) of each."""
    results = parse_csharp_project(csharp, lambda importer, specifier: None, "python")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in csharp.items():
            (root / "cs" / path).parent.mkdir(parents=True, exist_ok=True)
            (root / "cs" / path).write_text(text, encoding="utf-8")
            module = results[path].ir_module
            assert module is not None, results[path].message
            code, diagnostics = CSharpPythonGenerator().generate(module)
            assert not [d for d in diagnostics if d.severity.value in ("error", "fatal")], [d.message for d in diagnostics]
            target = root / "py" / (path.removesuffix(".cs") + ".py")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(code, encoding="utf-8")
        _csc(sorted((root / "cs").rglob("*.cs")), root / "program.dll", root / "cs")
        expected = subprocess.run([str(DOTNET_ROOT / "dotnet"), "program.dll"], cwd=root, capture_output=True,
                                  env={**os.environ, **DOTNET_ENV}, check=False)
        status = 128 + 6 if expected.returncode == -6 else expected.returncode  # SIGABRT, as a shell reports it
        observed = subprocess.run([sys.executable, "-c", f"import runpy; runpy.run_module({entry.removesuffix('.cs').replace('/', '.')!r}, "
                                   "run_name='__main__')"], cwd=root / "py", capture_output=True,
                                  env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}, check=False)
    return (expected.stdout.decode("utf-8"), status), (observed.stdout.decode("utf-8"), observed.returncode)


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        outcome = translate(SAMPLE)
        self.assertEqual(outcome.status, "completed", outcome.message)
        code = outcome.translated_code
        self.assertIn("class Notes:\n    Seuil = 10\n    appels = 0\n", code)
        self.assertIn("    @staticmethod\n    def Moyenne(notes: list[int]) -> float:\n", code)
        self.assertIn('raise IllegalArgumentException(_n_with_param("aucune note", "notes"))', code)
        self.assertIn("# --- Sémantique de .NET 10, reproduite par la traduction (codetranslator) ---", code)
        self.assertIn('if __name__ == "__main__":\n    _n_run(Notes.Main, _n_args(sys.argv[1:]))', code)

    @unittest.skipUnless(DOTNET, "SDK .NET absent")
    def test_dotnet_and_python_print_the_same_thing(self) -> None:
        expected, observed = run_both({"Notes.cs": SAMPLE}, "Notes.cs")
        self.assertEqual(observed, expected)
        self.assertEqual(expected[1], 134)  # the division by zero of the last line: unhandled, the process aborts

    def test_csharp_names_are_kept_and_python_names_escaped(self) -> None:
        code, _ = python("class M {\n    public static int Total;\n    static int lambda(int print) {\n"
                         "        int None = print + 1;\n        Total += None;\n        return Total;\n    }\n}\n")
        self.assertIn("def lambda_(print_: int) -> int:", code)
        self.assertIn("None_ = _j_int(print_ + 1)", code)
        self.assertIn("M.Total = _j_int(M.Total + None_)", code)

    def test_dotnet_rules_become_calls_of_the_runtime(self) -> None:
        code, diagnostics = python("using System;\nclass M {\n    public static string F(int a, int b, double x) {\n"
                                   "        return a / b + \"|\" + x + \"|\" + x.ToString(\"F2\") + \"|\" + Math.Round(x, 1) + \"|\" + int.Parse(\"7\")"
                                   " + $\"{x,8:E2}\" + (a > b);\n    }\n}\n")
        self.assertEqual([d.code for d in diagnostics], [])
        for helper in ("_n_div(a, b, 32)", "_n_dstr(x)", '_n_format(x, "F2", "double")', '_n_round(x, 1, "even")',
                       '_n_parse_int("7")', '_n_align(_n_format(x, "E2", "double"), 8)', "_n_bool(a > b)"):
            self.assertIn(helper, code)

    def test_exceptions_take_the_python_classes_of_their_java_translation(self) -> None:
        code, _ = python("using System;\nclass M {\n    static int F(string s) {\n        try {\n            return int.Parse(s);\n"
                         "        }\n        catch (FormatException) {\n            throw new InvalidOperationException(\"non\");\n"
                         "        }\n        catch (ArithmeticException) {\n            return -1;\n        }\n    }\n}\n")
        self.assertIn("except FormatException as ", code)
        self.assertIn('raise IllegalStateException("non")', code)
        self.assertIn("except (ArithmeticException, DotNetArithmeticException, NegativeArraySizeException) as ", code)

    def test_deep_recursion_is_announced(self) -> None:
        code, diagnostics = python("class M {\n    static int D(int n) {\n        return n == 0 ? 0 : 1 + D(n - 1);\n    }\n}\n")
        self.assertEqual([d.code for d in diagnostics], ["RECURSION_DEPTH"])
        self.assertIn("sys.setrecursionlimit(max(sys.getrecursionlimit(), 250000))", code)

    def test_what_the_front_end_refuses_stays_refused(self) -> None:
        outcome = translate("class M {\n    static string F() { return null; }\n}\n", "M.cs")
        self.assertNotEqual(outcome.status, "completed")
        self.assertIn("NULL_UNSUPPORTED", {d.code for d in outcome.diagnostics})

    def test_python_is_offered_from_csharp(self) -> None:
        self.assertIn(("csharp", "python"), TRANSLATION_PAIRS)
        self.assertEqual(TARGETS["csharp"], ("java", "python"))
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("csharp", "python")], "unavailable")
        self.assertNotEqual(matrix[("csharp", "java")], "unavailable")
        self.assertEqual(translate("public static class P {\n    public static int Twice(int n) => n * 2;\n}\n", "P.cs").status, "completed")


class RuntimeTests(unittest.TestCase):
    """dnrt.py on its own: values .NET 10 gives (read from dotnet on this machine when it was written)."""

    rt = runtime()

    def test_numbers_are_written_as_dotnet_writes_them(self) -> None:
        dstr, fstr = self.rt["_n_dstr"], self.rt["_n_fstr"]
        self.assertEqual([dstr(x) for x in (1e15, 1e16, 1e17, 0.1 + 0.2, -0.0, 1e-5, 1e-4, 5e-324)],
                         ["1000000000000000", "10000000000000000", "1E+17", "0.30000000000000004", "-0", "1E-05", "0.0001", "5E-324"])
        self.assertEqual([dstr(x) for x in (1234567890123456.0, 12345678901234567.0)], ["1234567890123456", "12345678901234568"])
        self.assertEqual([fstr(x) for x in (16777216.0, 123456790.0, 1e10, 0.1)], ["16777216", "123456790", "1E+10", "0.1"])
        self.assertEqual(self.rt["_n_bool"](True), "True")

    def test_formats_follow_dotnet(self) -> None:
        fmt = self.rt["_n_format"]
        self.assertEqual(fmt(2.5, "F0", "double"), "2")
        self.assertEqual(fmt(1234567.891, "N2", "double"), "1,234,567.89")
        self.assertEqual(fmt(0.125, "P1", "double"), "12.5 %")
        self.assertEqual(fmt(-1, "X", 32), "FFFFFFFF")
        self.assertEqual(fmt(255, "x8", 32), "000000ff")
        self.assertEqual(fmt(1e20, "E3", "double"), "1.000E+020")
        with self.assertRaises(self.rt["FormatException"]):
            fmt(1.0, "Q", "double")

    def test_parsing_and_rounding_follow_dotnet(self) -> None:
        rt = self.rt
        self.assertEqual(rt["_n_parse_int"](" 42 "), 42)
        with self.assertRaises(rt["OverflowException"]):
            rt["_n_parse_int"]("2147483648")
        with self.assertRaises(rt["FormatException"]):
            rt["_n_parse_int"]("1_000")
        self.assertEqual(rt["_n_to_integer"](2.5, 32), 2)
        self.assertEqual(rt["_n_to_integer"](3.5, 32), 4)
        self.assertEqual(rt["_n_round"](2.675, 2, "away"), 2.68)
        self.assertEqual(rt["_n_round"](-2.5, 0, "floor"), -3.0)

    def test_integers_divide_as_in_dotnet(self) -> None:
        rt = self.rt
        with self.assertRaises(rt["OverflowException"]):
            rt["_n_div"](-2**31, -1, 32)
        with self.assertRaises(rt["OverflowException"]):
            rt["_n_abs"](-2**31, 32)
        self.assertEqual(rt["_n_rem"](-7, 2, 32), -1)

    def test_exceptions_have_dotnet_names_and_messages(self) -> None:
        rt = self.rt
        for action, name, message in (
            (lambda: rt["_n_get"]([1, 2], 2), "ArgumentOutOfRangeException",
             "Index was out of range. Must be non-negative and less than the size of the collection. (Parameter 'index')"),
            (lambda: rt["_n_substring"]("abc", 2, 5), "ArgumentOutOfRangeException",
             "Index and length must refer to a location within the string. (Parameter 'length')"),
            (lambda: rt["_n_parse_double"]("1.2.3"), "FormatException", "The input string '1.2.3' was not in a correct format."),
            (lambda: rt["_n_div"](1, 0, 32), "DivideByZeroException", "Attempted to divide by zero."),
        ):
            with self.assertRaises(Exception) as caught:
                action()
            self.assertEqual((rt["_n_net_name"](caught.exception), rt["_n_message"](caught.exception)), (name, message))
        self.assertEqual(rt["_n_full_name"](rt["IllegalStateException"]()), "System.InvalidOperationException")
        self.assertEqual(rt["_n_message"](rt["IllegalStateException"]()), "Operation is not valid due to the current state of the object.")

    def test_strings_are_utf16_units_and_the_console_writes_utf8(self) -> None:
        rt = self.rt
        units = rt["_j_utf16"]("a😀")
        self.assertEqual(len(units), 3)
        self.assertEqual(rt["_n_out"](units[:2]), "a\ufffd")
        self.assertEqual(rt["_n_to_upper"](rt["_j_utf16"]("ß𐐨ǆ")), rt["_j_utf16"]("ß𐐀Ǆ"))


@unittest.skipUnless(DOTNET, "SDK .NET absent")
class DifferentialTests(unittest.TestCase):
    """dnrt.py against .NET itself: the probe of C# -> Java (the text of doubles and floats, the standard formats, the
    parsing of numbers), then the operations on strings, StringBuilder and List with their exceptions."""

    def test_numbers_are_written_and_read_as_dotnet_does(self) -> None:
        rng = random.Random(21)
        lines = []
        for _ in range(600):
            value = struct.unpack("<d", struct.pack("<Q", rng.getrandbits(64)))[0]
            if value == value:
                lines.append(f"d\t{_bits(value)}")
        for value in (0.1, 1e15, 1e16, 1e17, 1e-4, 1e-5, 5e-324, 123456789012.345, -0.0, 2.5, 0.125, 1 / 3, 9.999999999999999e16):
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
        expected = self._dotnet(_DOTNET_PROBE, lines)
        rt = runtime()

        def attempt(compute) -> str:
            try:
                value: str = compute()
                return value
            except Exception as exc:  # noqa: BLE001 - the probe writes any exception of .NET
                return f"{rt['_n_net_name'](exc)}:{rt['_n_message'](exc)}"

        observed = []
        for line in lines:
            parts = line.split("\t")
            if parts[0] == "d":
                observed.append(rt["_n_dstr"](struct.unpack("<d", struct.pack("<Q", int(parts[1], 16)))[0]))
            elif parts[0] == "f":
                observed.append(rt["_n_fstr"](struct.unpack("<f", struct.pack("<I", int(parts[1], 16)))[0]))
            elif parts[0] == "fmt":
                observed.append(rt["_n_format"](struct.unpack("<d", struct.pack("<Q", int(parts[1], 16)))[0], parts[2], "double"))
            elif parts[0] == "ifmt":
                observed.append(rt["_n_format"](int(parts[1]), parts[2], 32))
            else:
                s = parts[1].encode().decode("unicode_escape")
                observed.append(" | ".join((attempt(lambda: str(rt["_n_parse_int"](s))), attempt(lambda: str(rt["_n_parse_int"](s, 64))),
                                            attempt(lambda: rt["_n_dstr"](rt["_n_parse_double"](s))))))
        different = [(line, e, o) for line, e, o in zip(lines, expected, observed) if e != o]
        self.assertEqual(len(observed), len(lines))
        self.assertEqual(different, [])

    def test_strings_lists_and_builders_fail_as_dotnet_does(self) -> None:
        rt = runtime()
        checks: list[tuple[str, Any]] = [
            ('"Hello".Substring(2, 9)', lambda: rt["_n_substring"]("Hello", 2, 9)),
            ('"Hello".Substring(-1)', lambda: rt["_n_substring"]("Hello", -1)),
            ('"Hello".Remove(-1)', lambda: rt["_n_remove"]("Hello", -1)),
            ('"Hello".Remove(2, 9)', lambda: rt["_n_remove"]("Hello", 2, 9)),
            ('"Hello".Insert(-1, "x")', lambda: rt["_n_insert"]("Hello", -1, "x")),
            ('"Hello".PadLeft(-1)', lambda: rt["_n_pad_left"]("Hello", -1)),
            ('"Hello".IndexOf("l", 9)', lambda: str(rt["_n_index_of"]("Hello", "l", 9))),
            ('new System.Text.StringBuilder("abc").Remove(-1, 1).ToString()', lambda: rt["_n_sb_remove"](rt["StringBuilder"]("abc"), -1, 1).toString()),
            ('new System.Text.StringBuilder("abc").Insert(4, "x").ToString()', lambda: rt["_n_sb_insert"](rt["StringBuilder"]("abc"), 4, "x").toString()),
            ("new List<int> { 1, 2 }[2].ToString()", lambda: str(rt["_n_get"]([1, 2], 2))),
            ("L(l => l.RemoveAt(-1))", lambda: rt["_n_remove_at"]([1, 2], -1)),
            ("L(l => l.Insert(3, 0))", lambda: rt["_n_list_insert"]([1, 2], 3, 0)),
            ("Convert.ToInt32(3e10).ToString()", lambda: str(rt["_n_to_integer"](3e10, 32))),
            ("Convert.ToInt64(1e19).ToString()", lambda: str(rt["_n_to_integer"](1e19, 64))),
            ("bool.Parse(\" true \").ToString()", lambda: rt["_n_bool"](rt["_n_parse_bool"](" true "))),
            ("bool.Parse(\"oui\").ToString()", lambda: rt["_n_bool"](rt["_n_parse_bool"]("oui"))),
            ("Math.Sign(double.NaN).ToString()", lambda: str(rt["_n_sign"](float("nan")))),
            ("Math.Log(8, 2).ToString()", lambda: rt["_n_dstr"](rt["_n_log"](8.0, 2.0))),
            ('Show("straße ǆ 𐐨 ᾳ ı".ToUpperInvariant())', lambda: show(rt["_n_to_upper"](rt["_j_utf16"]("straße ǆ 𐐨 ᾳ ı")))),
            ('Show("ΣΑΣ İ".ToLowerInvariant())', lambda: show(rt["_n_to_lower"](rt["_j_utf16"]("ΣΑΣ İ")))),
            ('Show(" \\u2003a b\\u0085 ".Trim())', lambda: show(rt["_n_trim"](" \u2003a b\x85 "))),
            ('string.Join("|", "a,,b,".Split(\',\'))', lambda: "|".join(rt["_n_split_chars"]("a,,b,", ","))),
        ]
        for name, function in (("IsLetter", "_n_is_letter"), ("IsDigit", "_n_is_digit"), ("IsWhiteSpace", "_n_is_white_space"),
                               ("IsPunctuation", "_n_is_punctuation"), ("IsUpper", "_n_is_upper"), ("IsSymbol", "_n_is_symbol")):
            checks.append((f"Sum(c => char.{name}(c))", lambda function=function: str(sum(i for i in range(65536) if rt[function](chr(i))))))
        body = "\n".join(f"        P(() => {expression});" for expression, _ in checks)
        program = _STRING_PROBE.replace("// CHECKS", body)
        expected = self._dotnet(program, [])
        observed = []
        for _, compute in checks:
            try:
                value = compute()
                observed.append(value if isinstance(value, str) else "")
            except Exception as exc:  # noqa: BLE001 - the probe writes any exception of .NET
                observed.append(f"{rt['_n_net_name'](exc)}: {rt['_n_message'](exc)}".replace("\n", "\\n"))
        self.assertEqual(list(zip([c for c, _ in checks], observed)), list(zip([c for c, _ in checks], expected[:len(checks)])))

    @staticmethod
    def _dotnet(program: str, lines: list[str]) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "in.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (root / "P.cs").write_text(program, encoding="utf-8")
            _csc([root / "P.cs"], root / "p.dll", root)
            return subprocess.run([str(DOTNET_ROOT / "dotnet"), "p.dll", "in.txt"], cwd=root, capture_output=True,
                                  env={**os.environ, **DOTNET_ENV}, check=True).stdout.decode("utf-8").split("\n")


def show(units: str) -> str:
    """The UTF-16 units of a string, as the probe Show writes them."""
    return "".join(c if 32 <= ord(c) <= 126 else f"\\u{ord(c):04x}" for c in units)


_STRING_PROBE = r'''
using System;
using System.Collections.Generic;
class Probe {
    static void P(Func<object> f) {
        string text;
        try { var v = f(); text = v as string ?? ""; } catch (Exception e) { text = e.GetType().Name + ": " + e.Message; }
        Console.WriteLine(text.Replace("\n", "\\n"));
    }
    static string Show(string s) { var b = new System.Text.StringBuilder(); foreach (char c in s) b.Append(c >= 32 && c <= 126 ? c.ToString() : "\\u" + ((int)c).ToString("x4")); return b.ToString(); }
    static string Sum(Func<char, bool> p) { long s = 0; for (int i = 0; i < 65536; i++) if (p((char)i)) s += i; return s.ToString(); }
    static string L(Action<List<int>> a) { var l = new List<int> { 1, 2 }; a(l); return ""; }
    static void Main(string[] args) {
// CHECKS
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
                      "            {\n                Console.WriteLine(\"refusé : \" + e.Message + \" / \" + e.GetType().Name);\n"
                      "            }\n            new Point(-5);\n        }\n    }\n}\n",
    }
    OUTPUT = "19\nrefusé : négatif : -2 / OutOfBounds\n"

    def test_any_class_of_a_file_is_usable_from_another_namespace(self) -> None:
        """Java's rule (one public class per file) does not hold towards Python: a module exports all its classes."""
        files = {"Geo/Shapes.cs": "namespace Geo\n{\n    public class Square\n    {\n        public static int Area(int a) => a * a;\n"
                                  "    }\n\n    public class Side\n    {\n        public static int Twice(int a) => a * 2;\n    }\n}\n",
                 "Program.cs": "using System;\nusing Geo;\n\nnamespace App\n{\n    public static class Program\n    {\n"
                               "        public static void Main()\n        {\n            Console.WriteLine(Side.Twice(Square.Area(3)));\n"
                               "        }\n    }\n}\n"}
        towards_java = parse_csharp_project(files, lambda importer, specifier: None)
        self.assertEqual([d.code for d in towards_java["Program.cs"].diagnostics], ["CLASS_ACCESS_UNSUPPORTED"])
        towards_python = parse_csharp_project(files, lambda importer, specifier: None, "python")
        module = towards_python["Program.cs"].ir_module
        assert module is not None
        self.assertEqual(sorted(b.name for i in module.imports for b in i.bindings), ["Side", "Square"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for path, text in files.items():
                (root / "input" / path).parent.mkdir(parents=True, exist_ok=True)
                (root / "input" / path).write_text(text, encoding="utf-8")
            service = ProjectService(root / "workspaces", [root])
            project_id = str(uuid.uuid4())
            service.import_project(project_id, {"kind": "local", "path": str(root / "input"), "target_language": "python"})
            service.translate(project_id, {})
            statuses = {f["path"]: f["status"] for f in service.overview(project_id, {})["translation"]["files"]}
            target = next(root.glob("workspaces/*/target"))
            run = subprocess.run([sys.executable, "run.py", "Program"], cwd=target, capture_output=True, text=True,
                                 env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"})
        self.assertEqual(statuses, {"Geo/Shapes.cs": "translated", "Program.cs": "translated"})
        self.assertEqual((run.stdout, run.returncode), ("18\n", 0), run.stderr)

    def test_the_layout_keeps_the_folders(self) -> None:
        layout = plan_layout(sorted(self.FILES), "csharp", set(), "python")
        self.assertEqual(layout.paths["Geo/Point.cs"], "Geo/Point.py")
        self.assertEqual(layout.paths["Program.cs"], "Program.py")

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
            main = (target / "Program.py").read_text(encoding="utf-8")
            error = (target / "Geo" / "OutOfBounds.py").read_text(encoding="utf-8")
            run = subprocess.run([sys.executable, "run.py", "Program", "extra"], cwd=target, capture_output=True, text=True,
                                 env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"})
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["Program.cs"], ("translated", "Program.py"))
        self.assertEqual(statuses["Geo/OutOfBounds.cs"], ("translated", "Geo/OutOfBounds.py"))
        self.assertIn("from Geo.OutOfBounds import OutOfBounds\nfrom Geo.Point import Point\n", main)
        self.assertIn('class OutOfBounds(RuntimeException):\n    _java_name = "Geo.OutOfBounds"\n', error)
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py Program"])
        self.assertEqual([s["source_command"] for s in translation["launch_scripts"]], ["dotnet run (Program.cs)"])
        self.assertEqual(run.stdout, self.OUTPUT, run.stderr)
        self.assertEqual(run.stderr, "Unhandled exception. Geo.OutOfBounds: négatif : -5\n")
        self.assertEqual(run.returncode, 134)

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
        self.assertEqual(programs[0]["source"]["stdout"], self.OUTPUT)
        functions = report["behaviour"]["functions"]
        self.assertEqual({f["function"] for f in functions}, {"Square"})
        self.assertTrue(all(f["outcome"] == "identical" for f in functions))
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "csharp"})


class CatalogueTests(unittest.TestCase):
    def test_the_python_layer_adds_cases_written_in_csharp(self) -> None:
        java = {c.id for c in suite.load_catalog("csharp->java")}
        cases = suite.load_catalog("csharp->python")
        self.assertTrue(java < {c.id for c in cases})
        added = [c for c in cases if c.id not in java]
        self.assertGreaterEqual(len(added), 9)
        self.assertTrue(all(p.endswith(".cs") for c in added for p in c.files))
        self.assertEqual(suite.DIRECTIONS["csharp->python"][:2], ("csharp", "python"))
        declared = re.compile(r"^(?:\w+ )*(?:class|interface|enum|record|struct) (\w+)", re.M)
        names = [n for c in cases if len(c.files) == 1 for code in c.files.values() for n in declared.findall(code)]
        self.assertEqual(len(names), len(set(names)), "deux cas d'un même groupe déclareraient la même classe")


if __name__ == "__main__":
    unittest.main()
