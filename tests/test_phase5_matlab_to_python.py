"""Phase 5, MATLAB -> Python: the subset of MATLAB that GNU Octave 9 runs, translated to Python with the semantics of
Octave (double values, column-major arrays, cells, structures, display, errors). Octave runs the source side."""

from __future__ import annotations

import ast
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.conformance.cases import matlab_literal
from engine.conformance.compare import compare_calls
from engine.core import TranslationEngine
from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.matlab.frontend import outline_matlab, parse_matlab_project, parse_matlab_to_ir
from languages.matlab.names import python_name
from languages.python import mrt
from languages.python.from_matlab import _RUNTIME
from languages.python.from_ruby import runtime_code
from languages.registry import create_default_registry
from sandbox import select_runner

OCTAVE = shutil.which("octave-cli")

SAMPLE = """\
% Exemple : MATLAB -> Python
noms = {'Ana', 'Leo', 'Zoe'};
notes = [12 17 8.5; 18 11 16; 9 7 10];
moyennes = mean(notes, 2)'
for k = 1:numel(noms)
  m = moyennes(k);
  if m >= 14
    texte = 'bien';
  elseif m >= 10
    texte = 'passable';
  else
    texte = 'insuffisant';
  end
  fprintf('%-4s %5.2f %s\\n', noms{k}, m, texte);
end
[meilleure, qui] = max(moyennes);
fprintf('Meilleure moyenne : %s (%.2f)\\n', noms{qui}, meilleure);
resultat = struct('nom', noms{qui}, 'notes', notes(qui, :))
carres = arrayfun(@(x) x^2, 1:5)
au_dessus = notes(notes > 10)'
A = [2 1; 1 3];
B = A * A'
B ^ 3
try
  notes(4, 1)
catch err
  disp(err.message)
end
"""

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "m.m") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("matlab", "python", path, code))


def python(code: str, path: str = "m.m") -> str:
    result = translate(code, path)
    assert result.translated_code is not None, [d.message for d in result.diagnostics]
    return str(result.translated_code)


def codes(code: str, path: str = "m.m") -> set[str]:
    return {d.code for d in parse_matlab_to_ir(path, code).diagnostics}


def user_code(code: str) -> str:
    """The translated module without the helpers it carries."""
    return code.split("# --- Fin de la sémantique de MATLAB ---")[-1]


def run_both(source: str, path: str = "m.m") -> tuple[subprocess.CompletedProcess[bytes], subprocess.CompletedProcess[bytes]]:
    """The program run by Octave and its translation run by Python, in the same folder."""
    assert OCTAVE is not None
    code = python(source, path)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / path).write_text(source, encoding="utf-8")
        (root / "traduit.py").write_text(code, encoding="utf-8")
        expected = subprocess.run([OCTAVE, "--norc", "--quiet", "--no-history", path], cwd=root, capture_output=True, timeout=300)
        observed = subprocess.run([sys.executable, "traduit.py"], cwd=root, capture_output=True, timeout=300)
    return expected, observed


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        ast.parse(code)
        mine = user_code(code)
        self.assertIn('noms = _m_cellarray([["Ana", "Leo", "Zoe"]])', mine)
        self.assertIn('_m_show("moyennes", moyennes)', mine)  # no semicolon: the value is shown, as Octave shows it
        self.assertIn("for k in _m_iter(_m_range(1.0, None, _m_numel_b(noms))):", mine)
        self.assertIn("except (_MError, RecursionError) as erreur2:", mine)
        # Only the helpers that the module uses are copied, before the user's code.
        self.assertNotIn("def _m_regexprep(", code)
        self.assertIn("def _m_mean(", code)

    @unittest.skipUnless(OCTAVE, "octave-cli absent")
    def test_octave_and_python_print_the_same_thing(self) -> None:
        expected, observed = run_both(SAMPLE)
        self.assertEqual((observed.stdout, observed.returncode), (expected.stdout, expected.returncode), observed.stderr)
        text = observed.stdout.decode("utf-8")
        self.assertIn("Leo  15.00 bien", text)
        self.assertIn("notes(4,_): out of bound 3 (dimensions are 3x3)", text)
        self.assertIn("    625   1000\n", text)

    @unittest.skipUnless(OCTAVE, "octave-cli absent")
    def test_an_uncaught_error_stops_both_programs_the_same_way(self) -> None:
        source = "x = [1 2 3];\ndisp('avant')\ny = x(5);\ndisp('jamais')\n"
        expected, observed = run_both(source)
        self.assertEqual((observed.stdout, observed.returncode), (expected.stdout, expected.returncode))
        self.assertEqual(observed.returncode, 1)
        self.assertEqual(observed.stderr.decode("utf-8"), "error: x(5): out of bound 3 (dimensions are 1x3)\n")

    @unittest.skipUnless(OCTAVE, "octave-cli absent")
    def test_octave_type_rules_are_kept(self) -> None:
        # Characters joined to numbers wrap modulo 256, [] stays double, logical arrays stay logical, mpower squares.
        source = "\n".join([
            "x = double(['a' 300 66.5])", "p = []; p(end+1) = 'a'; disp(class(p))", "c = true(1, 2); c(3) = 1; disp(class(c))",
            "try, sqrt('a'), catch e, disp(e.message), end", "try, mod(true, 2), catch e, disp(e.message), end",
            "[m, i] = max([false true])", "u = union([3 1], [2; 1])", "v = [zeros(1, 0) 4; 5]", "w = [1 2; 3 4] ^ 5",
            "try, isletter('a'), strcmp(1, {'a', 'b'}), catch e, disp(e.message), end",
        ]) + "\n"
        expected, observed = run_both(source)
        self.assertEqual((observed.stdout, observed.returncode), (expected.stdout, expected.returncode), observed.stderr)
        self.assertIn("sqrt: argument must be numeric", observed.stdout.decode("utf-8"))

    @unittest.skipUnless(OCTAVE, "octave-cli absent")
    def test_assert_fails_with_the_message_of_octave(self) -> None:
        source = "x = 3;\ntry, assert(x==4 ), catch e, disp(e.message), end\nassert(x == 3);\nassert([1 0 1])\n"
        expected, observed = run_both(source)
        self.assertEqual((observed.stdout, observed.returncode), (expected.stdout, expected.returncode))
        self.assertEqual(observed.stdout.decode("utf-8"), "assert (x == 4) failed\n")
        self.assertEqual(observed.stderr.decode("utf-8"), "error: assert ([1, 0, 1]) failed\n")

    def test_a_function_file_runs_its_main_only_as_a_program(self) -> None:
        code = python("function r = aire(c)\n  r = c ^ 2;\nend\n", "aire.m")
        self.assertIn('if __name__ == "__main__":', code)
        namespace: dict[str, Any] = {"__name__": "aire"}
        exec(compile(code, "aire.py", "exec"), namespace)  # noqa: S102 - the translation of a file of this test
        self.assertEqual(namespace["aire"](3.0), 9.0)

    def test_what_python_cannot_express_is_refused(self) -> None:
        self.assertIn("COMPLEX_UNSUPPORTED", codes("x = 3 + 2i;\n"))
        self.assertIn("CLASS_UNSUPPORTED", codes("classdef P\nend\n"))
        self.assertIn("GLOBAL_UNSUPPORTED", codes("function f()\n  global g\n  g = 1;\nend\n", "f.m"))
        self.assertIn("NESTED_FUNCTION", codes("function f()\n  function g()\n  end\nend\n", "f.m"))
        self.assertIn("STRING_OBJECT", codes('x = "texte";\n'))
        self.assertIn("UNKNOWN_NAME", codes("y = absente(2);\n"))
        self.assertIn("UNSUPPORTED_FUNCTION", codes("eval('x = 1;');\n"))
        self.assertIn("UNSUPPORTED_FUNCTION", codes("z = zeros(2, 2, 2);\n"))
        self.assertIn("COMMAND_SYNTAX", codes("format long\n"))
        self.assertIn("NON_ASCII_TEXT", codes("x = 'été';\n"))

    def test_names_follow_python(self) -> None:
        self.assertEqual(python_name("lambda"), "lambda_")
        self.assertEqual(python_name("carre"), "carre")
        mine = user_code(python("function y = class_test(x)\n  y = x;\nend\n", "class_test.m"))
        self.assertIn("def class_test(x", mine)

    def test_only_matlab_to_python_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("matlab", "python")], "unavailable")
        self.assertEqual(matrix[("matlab", "javascript")], "unavailable")


class RuntimeTests(unittest.TestCase):
    def test_values_follow_octave(self) -> None:
        a = mrt._m_matrix([[1.0, 2.0], [3.0, 4.0]]) if hasattr(mrt, "_m_matrix") else mrt._MArray("double", 2, 2, [1.0, 3.0, 2.0, 4.0])
        self.assertEqual(mrt._m_class(a), "double")
        self.assertEqual(mrt._m_dims(a), (2, 2))
        self.assertEqual(mrt._m_class(True), "logical")
        self.assertEqual(mrt._m_class("ab"), "char")
        # Column-major order: a(2) is 3.
        self.assertEqual(mrt._m_index(a, "a", (2.0,)), 3.0)

    def test_errors_carry_octave_messages(self) -> None:
        with self.assertRaises(mrt._MError) as caught:
            mrt._m_index(mrt._MArray("double", 1, 3, [1.0, 2.0, 3.0]), "x", (5.0,))
        self.assertEqual(caught.exception.message, "x(5): out of bound 3 (dimensions are 1x3)")
        with self.assertRaises(mrt._MError) as caught:
            mrt._m_mod("abc", 2.0)
        self.assertEqual(caught.exception.message, "mod: wrong type argument 'sq_string'")
        with self.assertRaises(mrt._MError) as caught:
            mrt._m_mpower(mrt._MArray("double", 1, 2, [1.0, 2.0]), mrt._MArray("double", 1, 2, [1.0, 2.0]))
        self.assertEqual(caught.exception.message, "can't do A ^ B for A and B both matrices")

    def test_what_is_not_reproduced_says_so(self) -> None:
        with self.assertRaises(mrt._MUnsupported) as caught, contextlib.redirect_stderr(io.StringIO()) as warned:
            mrt._m_hcat(["a", -2.5])  # Octave makes the character 254 of it: such characters are not translated
        self.assertEqual(warned.getvalue(), "warning: implicit conversion from numeric to char\n")
        self.assertTrue(caught.exception.message.startswith("codetranslator : "))
        with self.assertRaises(mrt._MUnsupported) as caught:
            mrt._m_sqrt(-4.0)
        self.assertIn("complexe", caught.exception.message)
        self.assertFalse(issubclass(mrt._MUnsupported, mrt._MError))  # a catch of the program never takes it

    def test_a_catch_of_the_program_does_not_hide_what_is_not_reproduced(self) -> None:
        program = python("f = 'sqrt';\ntry\n  feval(f, 4)\ncatch e\n  disp('rattrape')\nend\n")
        run = subprocess.run([sys.executable, "-c", program], capture_output=True)
        self.assertEqual((run.stdout, run.returncode), (b"", 2))
        self.assertIn("feval('sqrt', …)", run.stderr.decode("utf-8"))

    def test_sprintf_follows_octave(self) -> None:
        self.assertEqual(mrt._m_sprintf("%d,", mrt._MArray("double", 1, 3, [1.0, 2.0, 3.0])), "1,2,3,")
        self.assertEqual(mrt._m_sprintf("%5.2f|", 3.14159), " 3.14|")
        self.assertEqual(mrt._m_sprintf("%s|", 65.0), "A|")
        self.assertEqual(mrt._m_sprintf("%d", 2.5), "2.5")

    def test_each_helper_comes_with_what_it_uses(self) -> None:
        code = runtime_code({"_m_display"}, _RUNTIME)
        namespace: dict[str, Any] = {}
        exec(compile(code, "<runtime>", "exec"), namespace)  # noqa: S102 - the file of this repository
        self.assertIn("_m_matrix_lines", namespace)
        self.assertNotIn("_m_regexprep", namespace)

    def test_values_and_errors_are_shared_by_every_module(self) -> None:
        first: dict[str, Any] = {}
        second: dict[str, Any] = {}
        code = runtime_code({"_m_numel", "_MArray", "_MError"}, _RUNTIME)
        exec(compile(code, "<a>", "exec"), first)  # noqa: S102
        exec(compile(code, "<b>", "exec"), second)  # noqa: S102
        self.assertIs(first["_MArray"], second["_MArray"])
        self.assertIs(first["_MError"], second["_MError"])
        self.assertEqual(second["_m_numel"](first["_MArray"]("double", 1, 2, [1.0, 2.0])), 2.0)


class HarnessTests(unittest.TestCase):
    def test_matlab_values_are_compared_with_their_class_and_size(self) -> None:
        def result(value: dict[str, Any]) -> dict[str, Any]:
            return {"stdout": "", "args_after": [], "value": value}

        row = {"t": "mval", "v": {"class": "double", "size": [1, 2], "items": ["1", "2"]}}
        column = {"t": "mval", "v": {"class": "double", "size": [2, 1], "items": ["1", "2"]}}
        logical = {"t": "mval", "v": {"class": "logical", "size": [1, 2], "items": [True, False]}}
        ones = {"t": "mval", "v": {"class": "double", "size": [1, 2], "items": ["1", "0"]}}
        self.assertEqual(compare_calls(result(row), result(row), strict="matlab")["outcome"], "identical")
        self.assertEqual(compare_calls(result(row), result(column), strict="matlab")["differences"], ["value"])
        self.assertEqual(compare_calls(result(logical), result(ones), strict="matlab")["differences"], ["value"])

    def test_arguments_are_written_as_matlab_literals(self) -> None:
        self.assertEqual(matlab_literal([[1, 2], [3, 4]]), "[1 2; 3 4]")
        self.assertEqual(matlab_literal(["a", "bc"]), "{'a', 'bc'}")
        self.assertEqual(matlab_literal({"a": 1, "b": "x"}), "struct('a', {1}, 'b', {'x'})")
        self.assertEqual(matlab_literal("l'eau"), "'l''eau'")
        self.assertEqual(matlab_literal([]), "[]")


class ProjectTests(unittest.TestCase):
    FILES = {
        "carre.m": "function y = carre(x)\n  % le carre\n  y = x .^ 2;\nend\n",
        "stats.m": "function [m, s] = stats(v)\n  m = mean(v);\n  s = sum(carre(v - m));\nend\n",
        "main.m": "v = [1 2 3 4];\n[m, s] = stats(v)\nfprintf('%g\\n', carre(3));\n",
    }
    OUTPUT = "m = 2.5000\ns = 5\n9\n"

    def test_functions_are_imported_from_their_files(self) -> None:
        results = parse_matlab_project(self.FILES)
        main = results["main.m"].ir_module
        assert main is not None, [d.message for d in results["main.m"].diagnostics]
        found = sorted((i.source, tuple(sorted(b.name for b in i.bindings))) for i in main.imports)
        self.assertEqual(found, [("carre.m", ("carre",)), ("stats.m", ("stats",))])

    def test_calls_resolve_to_files_and_builtins(self) -> None:
        resolver = ModuleResolver("matlab", set(self.FILES))
        # A call names a file: stats(v) is stats.m, in the root folder of the project.
        self.assertEqual(resolver.resolve("main.m", "stats.m").path, "stats.m")
        self.assertEqual(resolver.resolve("main.m", "fprintf.m").status, "builtin")  # no dependency: the translation carries it
        self.assertEqual(resolver.resolve("main.m", "absente.m").status, "unresolved")
        outline = outline_matlab("main.m", self.FILES["main.m"])
        self.assertEqual(sorted(i.specifier for i in outline.imports), ["carre.m", "fprintf.m", "stats.m"])

    def test_a_cycle_between_files_is_refused(self) -> None:
        results = parse_matlab_project({"a.m": "function r = a(n)\n  r = b(n);\nend\n", "b.m": "function r = b(n)\n  r = a(n);\nend\n"})
        self.assertIn("IMPORT_CYCLE", {d.code for r in results.values() for d in r.diagnostics})

    def test_the_layout_gives_python_module_names(self) -> None:
        layout = plan_layout(["lib/outils.m", "main.m", "json.m"], "matlab", set(), "python")
        self.assertEqual(layout.paths["lib/outils.m"], "lib/outils.py")
        self.assertEqual(layout.paths["json.m"], "json_mod.py")  # it would hide the json module of Python

    def test_a_matlab_file_is_split_into_its_functions(self) -> None:
        text = "function r = principale(x)\n  r = aide(x) + 1;\nend\n\nfunction y = aide(x)\n  y = 2 * x;\nend\n"
        elements = split_elements("matlab", text, outline_matlab("principale.m", text))
        self.assertEqual([e.name for e in elements if e.kind == "function"], ["principale", "aide"])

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
            output = subprocess.run([sys.executable, "run.py", "main"], cwd=target, capture_output=True, check=True).stdout
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["main.m"], ("translated", "main.py"))
        self.assertEqual(statuses["carre.m"], ("translated", "carre.py"))
        self.assertIn("python run.py main", [s["target_command"] for s in translation["launch_scripts"]])
        self.assertEqual(output.decode("utf-8"), self.OUTPUT)

    @unittest.skipUnless(select_runner().is_isolation_available and OCTAVE, "sandbox ou octave-cli indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            case = {"path": "carre.m", "function": "carre", "args": [{"a": 1}]}  # a structure squared: an error in Octave
            service.validate(project_id, {"confirm_execution": True, "cases": [case]})
            report = service.validation(project_id, {})["report"]
        self.assertIn(report["verdict"], ("no_difference",), report["message"])
        programs = {p["path"]: p for p in report["behaviour"]["programs"]}
        self.assertEqual(programs["main.m"]["outcome"], "identical")
        self.assertEqual(programs["main.m"]["source"]["stdout"], self.OUTPUT)
        functions = report["behaviour"]["functions"]
        self.assertTrue(functions and all(f["outcome"] in ("identical", "normalized") for f in functions))
        failed = [f for f in functions if "error" in f["source"]]  # the error is compared too, by its message
        self.assertEqual([f["source"]["error"]["message"] for f in failed], ["binary operator '.^' not implemented for 'scalar struct' by 'scalar' operations"])
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "octave"})


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_matlab_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("matlab->python")
        self.assertTrue(all(p.endswith(".m") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))


if __name__ == "__main__":
    unittest.main()
