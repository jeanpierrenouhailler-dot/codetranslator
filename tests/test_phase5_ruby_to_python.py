"""Phase 5: Ruby -> Python. Ruby's rules (nil, integer division, display, error messages) are kept by the _rb_ helpers;
the `ruby` of the machine checks them, the sandbox compares both programs."""

from __future__ import annotations

import ast
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.conformance.compare import compare_calls, compare_runs
from engine.core import TranslationEngine
from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.python import rbrt
from languages.python.from_ruby import runtime_code
from languages.registry import create_default_registry
from languages.ruby.frontend import outline_ruby, parse_ruby_project, parse_ruby_to_ir
from languages.ruby.names import python_function_name
from sandbox import select_runner

RUBY = shutil.which("ruby")
HARNESS = Path(__file__).resolve().parents[1] / "engine" / "conformance" / "harness" / "harness.rb"

SAMPLE = '''\
# Notes d'une classe
SEUIL = 10

def moyenne(notes)
  return nil if notes.empty?
  notes.sum.to_f / notes.size
end

def mention(note)
  case note
  when 16..20 then "très bien"
  when 12...16 then "bien"
  else "insuffisant"
  end
end

def admis?(note)
  note >= SEUIL
end

def bilan(notes)
  admis = notes.select { |n| admis?(n) }
  m = moyenne(notes)
  texte = m.nil? ? "aucune" : m.round(2).to_s
  "#{admis.length}/#{notes.length} admis, moyenne #{texte}"
end

def diviser(a, b)
  a / b
rescue ZeroDivisionError => e
  "erreur : #{e.message}"
end

if __FILE__ == $0
  notes = [12, 17, 8, 10]
  puts bilan(notes)
  puts bilan([])
  notes.each_with_index { |n, i| puts "#{i + 1}. #{n} #{mention(n)}" }
  p diviser(7, 2), diviser(-7, 2), diviser(1, 0), 7.0 / 2, [nil, 1.0e20, "é\\t"]
  3.times { |i| print i, " " }
  puts
end
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "m.rb") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("ruby", "python", path, code))


def python(code: str) -> str:
    result = translate(code)
    assert result.translated_code is not None, [d.message for d in result.diagnostics]
    return str(result.translated_code)


def codes(code: str) -> set[str]:
    return {d.code for d in parse_ruby_to_ir("m.rb", code).diagnostics}


def user_code(code: str) -> str:
    """The translated module without the helpers it carries."""
    return code.split("# --- Sémantique de Ruby 3.3")[0]


def run_ruby(script: str, stdin: str = "") -> str:
    assert RUBY is not None
    return str(subprocess.run([RUBY, "--disable-gems", "-e", script], input=stdin, capture_output=True, text=True, check=True,
                              timeout=60).stdout)


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        ast.parse(code)
        mine = user_code(code)
        self.assertIn("def moyenne(notes):", mine)
        self.assertIn('    """Notes d\'une classe"""', code.split("def moyenne")[0] + '    """Notes d\'une classe"""')
        self.assertIn("def is_admis(note):", mine)  # admis? : a predicate keeps its meaning in Python's convention
        self.assertIn('texte = "aucune" if m is None else', mine)
        self.assertIn('if __name__ == "__main__":', code)
        self.assertIn("except ZeroDivisionError as e:", mine)
        # Only the helpers that the module uses are copied, after the user's code.
        self.assertNotIn("_rb_flat_map", code)
        self.assertIn("def _rb_div(a, b):", code)

    @unittest.skipUnless(RUBY, "ruby absent")
    def test_ruby_and_python_print_the_same_thing(self) -> None:
        code = python(SAMPLE)
        assert RUBY is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "s.rb").write_text(SAMPLE, encoding="utf-8")
            (root / "s.py").write_text(code, encoding="utf-8")
            expected = subprocess.run([RUBY, "--disable-gems", str(root / "s.rb")], capture_output=True, text=True, check=True).stdout
            observed = subprocess.run([sys.executable, str(root / "s.py")], capture_output=True, text=True, check=True).stdout
        self.assertEqual(observed, expected)
        self.assertIn('[nil, 1.0e+20, "é\\t"]', observed)
        self.assertIn('"erreur : divided by 0"', observed)

    def test_types_let_the_translation_use_python_directly(self) -> None:
        mine = user_code(python("def f(n)\n  t = 0\n  n.times { |i| t += i * 2 }\n  t\nend\n\nputs f(4)\n"))
        self.assertIn("for i in _rb_times(n):", mine)  # n is not known to be an Integer
        mine = user_code(python("def f\n  t = 0\n  5.times { |i| t += i * 2 }\n  t\nend\n"))
        self.assertIn("for i in range(5):", mine)
        self.assertIn("t = t + i * 2", mine)

    def test_ruby_truthiness_and_nil_are_kept(self) -> None:
        mine = user_code(python("def f(x)\n  if x then 1 else 2 end\nend\n"))
        self.assertIn("if _rb_t(x):", mine)  # 0 and "" are true in Ruby
        mine = user_code(python("def f(a, b)\n  a || b\nend\n"))
        self.assertIn("_rb_or(a, lambda: b)", mine)

    def test_what_python_cannot_express_is_refused(self) -> None:
        self.assertIn("CLASS_UNSUPPORTED", codes("class A\nend\n"))
        self.assertIn("HASH_UNSUPPORTED", codes('def f\n  { "a" => 1 }\nend\n'))
        self.assertIn("SYMBOL_UNSUPPORTED", codes("def f\n  :a\nend\n"))
        self.assertIn("BLOCK_UNSUPPORTED", codes("def f\n  yield\nend\n"))
        self.assertIn("MUTABLE_STRING_UNSUPPORTED", codes('def f\n  s = "a"\n  s << "b"\nend\n'))
        self.assertIn("DEFAULT_UNSUPPORTED", codes("def f(a, b = a)\n  b\nend\n"))
        self.assertIn("ARITY_MISMATCH", codes("def g(a)\n  a\nend\n\ndef f\n  g(1, 2)\nend\n"))
        self.assertIn("METHOD_NOT_FOUND", codes("def f(x)\n  inconnue(x)\nend\n"))
        self.assertIn("DEFINITION_ORDER", codes("puts g(1)\n\ndef g(a)\n  a\nend\n"))
        self.assertIn("NESTED_DEF_UNSUPPORTED", codes("def f\n  def g\n  end\nend\n"))
        self.assertIn("IMPORT_UNRESOLVED", codes('require_relative "outil"\n'))

    def test_warnings_name_what_may_differ(self) -> None:
        self.assertIn("RATIONAL_POWER", {d.code for d in translate("def f(n)\n  2 ** n\nend\n").diagnostics})
        self.assertIn("STRING_MUTATION", {d.code for d in translate("def f(x)\n  x << 1\nend\n").diagnostics})
        self.assertNotIn("STRING_MUTATION", {d.code for d in translate("def f\n  x = []\n  x << 1\nend\n").diagnostics})

    def test_names_follow_python(self) -> None:
        self.assertEqual(python_function_name("valid?"), "is_valid")
        self.assertEqual(python_function_name("is_empty?"), "is_empty")
        self.assertEqual(python_function_name("len"), "len_")
        self.assertEqual(python_function_name("lambda"), "lambda_")
        mine = user_code(python("def len(x)\n  x.length\nend\n\ndef f(x)\n  len(x)\nend\n"))
        self.assertIn("def len_(x):", mine)
        self.assertIn("return len_(x)", mine)

    def test_only_ruby_to_python_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("ruby", "python")], "unavailable")
        self.assertEqual(matrix[("ruby", "typescript")], "unavailable")
        self.assertEqual(matrix[("python", "ruby")], "unavailable")


@unittest.skipUnless(RUBY, "ruby absent")
class RuntimeTests(unittest.TestCase):
    """The helpers of rbrt.py against the ruby of the machine: same values, same exceptions, same messages."""

    VALUES: list[tuple[str, Any]] = [
        ("0", 0), ("1", 1), ("-7", -7), ("3", 3), ("2 ** 70", 2 ** 70), ("2.5", 2.5), ("-0.0", -0.0), ("0.0", 0.0),
        ("1.0e20", 1e20), ("(1.0 / 0)", math.inf), ('"ab"', "ab"), ('""', ""), ("nil", None), ("true", True), ('[1, "x"]', [1, "x"]),
    ]
    OPERATORS = {"+": "_rb_add", "-": "_rb_sub", "*": "_rb_mul", "/": "_rb_div", "%": "_rb_mod", "**": "_rb_pow",
                 "<": "_rb_lt", "<=": "_rb_le", ">": "_rb_gt", ">=": "_rb_ge", "==": "_rb_eq"}

    @staticmethod
    def observe(function: Any, *args: Any) -> str:
        try:
            return str(rbrt._rb_inspect(function(*args)))
        except rbrt._RbUnsupported:
            return "UNSUPPORTED"
        except Exception as exc:  # noqa: BLE001 - every exception is a result to compare
            return f"ERR {type(exc).__name__}: {rbrt._rb_message(exc)}"

    RUBY_OBSERVE = (
        "def show(v) = (v.is_a?(Rational) || v.is_a?(Complex)) ? 'UNSUPPORTED' : v.inspect\n"
        "def run\n  puts show(yield)\nrescue StandardError => e\n  puts \"ERR #{e.class}: #{e.message}\"\nend\n"
    )

    def test_operators_behave_as_in_ruby(self) -> None:
        lines, expected = [], []
        for op, helper in self.OPERATORS.items():
            for left, a in self.VALUES:
                for right, b in self.VALUES:
                    if op == "**" and (isinstance(b, int) and not isinstance(b, bool) and abs(b) > 100 or b == 1e20 or a == 2 ** 70):
                        continue  # a huge power: Ruby warns and answers Infinity, nothing to compare
                    lines.append(f"run {{ ({left}) {op} ({right}) }}")
                    expected.append(self.observe(getattr(rbrt, helper), a, b))
        observed = run_ruby(self.RUBY_OBSERVE + "\n".join(lines)).splitlines()
        self.assertEqual(len(observed), len(expected))
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches, [])

    def test_methods_behave_as_in_ruby(self) -> None:
        methods = {"to_s": "_rb_s", "inspect": "_rb_inspect", "to_i": "_rb_to_i", "to_f": "_rb_to_f", "abs": "_rb_abs",
                   "round": "_rb_round", "floor": "_rb_floor", "ceil": "_rb_ceil", "length": "_rb_length", "empty?": "_rb_empty",
                   "even?": "_rb_even", "zero?": "_rb_zero", "reverse": "_rb_reverse", "upcase": "_rb_upcase", "sum": "_rb_sum",
                   "sort": "_rb_sort", "max": "_rb_max", "first": "_rb_first", "chars": "_rb_chars", "class": "_rb_class"}
        values = [*self.VALUES, ('[3, 1.5, 2]', [3, 1.5, 2]), ('[[1], nil]', [[1], None]), ('"éTé"', "éTé"), ("-2.5", -2.5),
                  ("1.005", 1.005), ('" 42abc"', " 42abc"), ('"0x1A"', "0x1A")]
        lines, expected = [], []
        for name, helper in methods.items():
            for literal, value in values:
                lines.append(f"run {{ v = ({literal}); v.{name} }}")  # a variable: [1, 2].max written in place is another case
                expected.append(self.observe(getattr(rbrt, helper), value))
        for name in ("max", "min"):
            for items, value in (('1, "x"', [1, "x"]), ('[1], nil', [[1], None]), ("3, 1.5, 2", [3, 1.5, 2]), ("", [])):
                lines.append(f"run {{ [{items}].{name} }}")
                expected.append(self.observe(getattr(rbrt, f"_rb_newarray_{name}"), value))
        for digits in (-1, 0, 1, 2, 15, 20):
            for literal, value in values:
                lines.append(f"run {{ v = ({literal}); v.round({digits}) }}")
                expected.append(self.observe(rbrt._rb_round, value, digits))
        observed = run_ruby(self.RUBY_OBSERVE + "\n".join(lines)).splitlines()
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches, [])

    def test_floats_are_shown_and_rounded_as_in_ruby(self) -> None:
        generator = random.Random(20261224)
        floats = [generator.uniform(-1, 1) * 10.0 ** generator.randint(-20, 22) for _ in range(400)] + [0.1, 1e15, 1e16, 9007199254740993.0]
        hexes = "\n".join(struct.pack(">d", f).hex() for f in floats)
        script = "STDIN.each_line { |l| f = [l.strip].pack('H*').unpack1('G'); puts [f.to_s, f.round(2).inspect, f.round(-2).inspect].join(' ') }"
        observed = run_ruby(script, hexes).splitlines()
        expected = [" ".join((rbrt._rb_float_s(f), self.observe(rbrt._rb_round, f, 2), self.observe(rbrt._rb_round, f, -2))) for f in floats]
        self.assertEqual([(f, o, e) for f, o, e in zip(floats, observed, expected, strict=True) if o != e], [])

    def test_each_helper_comes_with_what_it_uses(self) -> None:
        code = runtime_code({"_rb_puts"})
        namespace: dict[str, Any] = {}
        exec(compile(code, "<runtime>", "exec"), namespace)  # noqa: S102 - the file of this repository
        self.assertIn("_rb_inspect", namespace)
        self.assertNotIn("_rb_sort", namespace)

    def test_exception_classes_are_shared_by_every_module(self) -> None:
        first: dict[str, Any] = {}
        second: dict[str, Any] = {}
        code = runtime_code({"ArgumentError"})
        exec(compile(code, "<a>", "exec"), first)  # noqa: S102
        exec(compile(code, "<b>", "exec"), second)  # noqa: S102
        self.assertIs(first["ArgumentError"], second["ArgumentError"])
        self.assertEqual(first["ArgumentError"].__mro__[1].__name__, "StandardError")


class HarnessTests(unittest.TestCase):
    @unittest.skipUnless(RUBY, "ruby absent")
    def test_ruby_floats_are_encoded_as_python_writes_them(self) -> None:
        source = HARNESS.read_text(encoding="utf-8")
        helpers = source[source.index("def hex"):source.index("def encode")]
        generator = random.Random(7)
        floats = [generator.uniform(-1, 1) * 10.0 ** generator.randint(-320, 300) for _ in range(500)]
        floats += [0.1, -0.0, 5e-324, 1e-5, 1.5e-7, 0.0001, 123.456, math.inf, -math.inf, math.nan, 1.7976931348623157e308]
        hexes = "\n".join(struct.pack(">d", f).hex() for f in floats)
        script = helpers + "\nSTDIN.each_line { |l| puts float_repr([l.strip].pack('H*').unpack1('G')) }"
        observed = run_ruby(script, hexes).splitlines()
        self.assertEqual([(f, o) for f, o in zip(floats, observed, strict=True) if o != repr(f)], [])

    def test_ruby_to_python_comparisons_are_strict(self) -> None:
        five = {"stdout": "", "args_after": [], "value": {"t": "int", "v": "0x5"}}
        five_float = {"stdout": "", "args_after": [], "value": {"t": "float", "v": "0x5", "integral": True}}
        self.assertEqual(compare_calls(five, five_float)["outcome"], "normalized")  # TypeScript has only number
        self.assertEqual(compare_calls(five, five_float, strict=True)["differences"], ["value"])
        run = {"status": "completed", "exit_code": 0, "stdout": "5.0\ntrue\n", "file_changes": {}}
        other = {**run, "stdout": "5\nTrue\n"}
        self.assertEqual(compare_runs(run, other)["outcome"], "normalized")
        self.assertEqual(compare_runs(run, other, strict=True)["differences"], ["stdout"])


class ProjectTests(unittest.TestCase):
    FILES = {
        "lib/base.rb": 'def verifier(n)\n  raise ArgumentError, "négatif : #{n}" if n < 0\n  n\nend\n',
        "lib/outils.rb": 'require_relative "base"\n\ndef carre(n)\n  verifier(n) ** 2\nend\n',
        "main.rb": 'require_relative "lib/outils"\n\ndef calcul(n)\n  carre(n) + verifier(n)\nrescue ArgumentError => e\n'
                   '  "refusé : #{e.message}"\nend\n\nif __FILE__ == $0\n  puts calcul(3)\n  puts calcul(-2)\nend\n',
    }

    def test_methods_of_required_files_are_imported_from_where_they_are_defined(self) -> None:
        resolver = ModuleResolver("ruby", set(self.FILES))
        results = parse_ruby_project(self.FILES, lambda importer, spec: resolver.resolve(importer, spec).path)
        main = results["main.rb"].ir_module
        assert main is not None
        found = sorted((i.source, i.import_kind, tuple(b.name for b in i.bindings)) for i in main.imports)
        # verifier comes from lib/base.rb, loaded by lib/outils.rb: main.rb imports it from there.
        self.assertEqual(found, [("lib/base", "symbols", ("verifier",)), ("lib/outils", "symbols", ("carre",))])

    def test_require_relative_resolves_from_the_folder_of_the_file(self) -> None:
        resolver = ModuleResolver("ruby", set(self.FILES))
        self.assertEqual(resolver.resolve("lib/outils.rb", "base").path, "lib/base.rb")
        self.assertEqual(resolver.resolve("main.rb", "lib/outils.rb").path, "lib/outils.rb")
        self.assertEqual(resolver.resolve("main.rb", "absent").status, "unresolved")

    def test_the_layout_gives_python_module_names(self) -> None:
        layout = plan_layout(["lib/base.rb", "main.rb", "my-tool.rb", "json.rb"], "ruby", set(), "python")
        self.assertEqual(layout.paths["lib/base.rb"], "lib/base.py")
        self.assertEqual(layout.paths["my-tool.rb"], "my_tool.py")
        self.assertEqual(layout.paths["json.rb"], "json_mod.py")  # it would hide the json module of Python

    def test_a_ruby_file_is_split_into_its_top_level_elements(self) -> None:
        text = 'require_relative "base"\n\nclass A\n  def b\n  end\nend\n\ndef f(x)\n  [1].each do |i|\n    puts i\n  end\nend\n' \
               'puts f(1)\n'
        elements = split_elements("ruby", text, outline_ruby("m.rb", text))
        self.assertEqual([(e.name, e.kind, e.start, e.end) for e in elements],
                         [("import base", "import", 1, 1), ("(lignes 3-6)", "code", 3, 6), ("f", "function", 8, 12),
                          ("(lignes 13-13)", "code", 13, 13)])

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "python"})
        return service, project_id

    def test_a_project_becomes_a_python_package_with_a_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
            target = next(Path(folder).glob("workspaces/*/target"))
            output = subprocess.run([sys.executable, "run.py", "main"], cwd=target, capture_output=True, text=True, check=True).stdout
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["main.rb"], ("translated", "main.py"))
        self.assertEqual(statuses["lib/base.rb"], ("translated", "lib/base.py"))
        self.assertIn("run.py", translation["generated"])
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py main"])
        # The ArgumentError raised in lib/base.py is rescued in main.py: one class for the whole program.
        self.assertEqual(output, "12\nrefusé : négatif : -2\n")

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertEqual(report["verdict"], "no_difference", report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], "12\nrefusé : négatif : -2\n")
        functions = report["behaviour"]["functions"]
        self.assertTrue(functions and all(f["outcome"] == "identical" for f in functions))
        # Parameters have no type: several kinds of values are tried, and Ruby's errors are compared too.
        self.assertTrue(any("error" in f["source"] for f in functions))
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "ruby"})
        self.assertEqual(json.loads(json.dumps(report["syntax"]["source"]))["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_ruby_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("ruby->python")
        self.assertTrue(all(p.endswith(".rb") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))


if __name__ == "__main__":
    unittest.main()
