"""Phase 5: PHP -> Python. PHP's rules (byte strings, numeric strings, 64-bit integers that become floats, loose
comparisons, ordered arrays copied on assignment, float display, TypeError messages) are kept by the _php_ helpers;
the `php` of the machine checks them, the sandbox compares both programs."""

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
from engine.conformance.cases import automatic_inputs
from engine.conformance.compare import compare_calls
from engine.core import TranslationEngine
from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.php.frontend import outline_php, parse_php_project, parse_php_to_ir
from languages.php.names import python_function_name
from languages.python import phprt
from languages.python.from_php import _RUNTIME
from languages.python.from_ruby import runtime_code
from languages.registry import create_default_registry
from sandbox import select_runner

PHP = shutil.which("php")

SAMPLE = '''\
<?php
// Notes d'une classe
declare(strict_types=1);

const SEUIL = 10;

function moyenne(array $notes): float {
    if (count($notes) === 0) {
        throw new InvalidArgumentException("aucune note");
    }
    $total = 0;
    foreach ($notes as $n) {
        $total += $n;
    }
    return $total / count($notes);
}

function mention(float $m): string {
    return match (true) {
        $m >= 16 => "très bien",
        $m >= 12 => "bien",
        $m >= SEUIL => "passable",
        default => "insuffisant",
    };
}

function compte(array $mots): array {
    $c = [];
    foreach ($mots as $mot) {
        $c[$mot] = ($c[$mot] ?? 0) + 1;
    }
    arsort($c);
    return $c;
}

$classe = ["Ana" => [12, 17, 8.5], "Léo" => [18, 16], "Zoé" => []];
foreach ($classe as $nom => $notes) {
    try {
        $m = moyenne($notes);
        printf("%-4s %5.2f %s\\n", $nom, $m, mention($m));
    } catch (InvalidArgumentException $e) {
        echo "$nom : ", $e->getMessage(), "\\n";
    }
}
print_r(compte(explode(" ", "le chat et le chien")));
for ($i = 0; $i < 3; $i++) {
    echo $i, ";";
}
echo "\\n", strlen("été"), " ", 7 / 2, " ", 8 / 2, " ", PHP_INT_MAX + 1, " ", 0.1 + 0.2, " ", "10" == "1e1" ? "oui" : "non", "\\n";
$copie = $classe;
$copie["Ana"][] = 20;
echo count($classe["Ana"]), " ", count($copie["Ana"]), "\\n";
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "m.php") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("php", "python", path, code))


def python(code: str) -> str:
    result = translate(code)
    assert result.translated_code is not None, [d.message for d in result.diagnostics]
    return str(result.translated_code)


def codes(code: str) -> set[str]:
    return {d.code for d in parse_php_to_ir("m.php", code).diagnostics}


def user_code(code: str) -> str:
    """The translated module without the helpers it carries."""
    return code.split("# --- Fin de la sémantique de PHP ---")[-1]


def run_php(script: str, stdin: str = "") -> str:
    """The output of a PHP script, one character per byte (PHP writes the bytes of its strings)."""
    assert PHP is not None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "t.php"
        path.write_text(script, encoding="utf-8")
        done = subprocess.run([PHP, "-n", str(path)], input=stdin.encode(), capture_output=True, check=True, timeout=120)
    return done.stdout.decode("latin-1")


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        ast.parse(code)
        mine = user_code(code)
        self.assertIn("def moyenne(notes):", mine)
        self.assertIn("SEUIL = 10", mine)
        self.assertIn("for n in notes.values():", mine)
        self.assertIn("for nom, notes in classe.items():", mine)
        self.assertIn("except InvalidArgumentException as e:", mine)
        # A for loop whose counter stays an int: Python's operators, without helpers.
        self.assertIn("while i < 3:", mine)
        self.assertIn("i += 1", mine)
        # Only the helpers that the module uses are copied, before the user's code.
        self.assertNotIn("def _php_array_chunk(", code)
        self.assertIn("def _php_div(a, b):", code)

    @unittest.skipUnless(PHP, "php absent")
    def test_php_and_python_print_the_same_thing(self) -> None:
        code = python(SAMPLE)
        assert PHP is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "m.php").write_text(SAMPLE, encoding="utf-8")
            (root / "m.py").write_text(code, encoding="utf-8")
            expected = subprocess.run([PHP, "-n", "m.php"], cwd=root, capture_output=True, check=True)
            observed = subprocess.run([sys.executable, "m.py"], cwd=root, capture_output=True, check=True)
        self.assertEqual(observed.stdout, expected.stdout)
        text = observed.stdout.decode("utf-8")
        self.assertIn("Ana  12.50 bien", text)
        self.assertIn("Zoé : aucune note", text)
        self.assertIn("5 3.5 4 9.2233720368548E+18 0.3 oui", text)  # strlen("été") counts the bytes of its UTF-8
        self.assertIn("3 4", text)  # the copy of an array is another array

    def test_known_types_let_the_translation_use_python_directly(self) -> None:
        mine = user_code(python("<?php\nfunction f(array $t) {\n    $n = count($t);\n    return $n > 2 ? $t[0] : 'court';\n}\n"))
        self.assertIn("n = len(t)", mine)
        self.assertIn("return t[0] if n > 2 else \"court\"", mine)
        # Between integers, + becomes a float past 2**63: the helper stays.
        mine = user_code(python("<?php\nfunction f(int $a, int $b) {\n    return $a + $b;\n}\n"))
        self.assertIn("return _php_add(a, b)", mine)
        mine = user_code(python("<?php\nfunction f(float $a) {\n    return $a * 2 + 0.5;\n}\n"))
        self.assertIn("return a * 2 + 0.5", mine)

    def test_php_values_are_kept(self) -> None:
        # PHP's truth ("0" is false), loose ==, the copy of an array assigned to another variable.
        mine = user_code(python("<?php\nfunction f($x) {\n    return $x ? 1 : 2;\n}\n"))
        self.assertIn("1 if _php_t(x) else 2", mine)
        mine = user_code(python("<?php\nfunction f($a, $b) {\n    return $a == $b;\n}\n"))
        self.assertIn("return _php_eq(a, b)", mine)
        mine = user_code(python("<?php\nfunction f(array $a) {\n    $b = $a;\n    $b[] = 1;\n    return $b;\n}\n"))
        self.assertIn("b = a.copy()", mine)
        self.assertIn("b.append(1)", mine)
        # $a = $b = [...]: the two variables hold two arrays.
        mine = user_code(python("<?php\nfunction f() {\n    $a = $b = [1];\n    $a[] = 2;\n    return $b;\n}\n"))
        self.assertIn("a = (b := _PhpArray([1])).copy()", mine)

    def test_what_python_cannot_express_is_refused(self) -> None:
        self.assertIn("CLASS_UNSUPPORTED", codes("<?php\nclass P { public $x; }\n"))
        self.assertIn("REFERENCE_UNSUPPORTED", codes("<?php\nfunction f(&$x) { $x = 1; }\n"))
        self.assertIn("GLOBAL_UNSUPPORTED", codes("<?php\nfunction f() { global $x; return $x; }\n"))
        self.assertIn("NAMESPACE_UNSUPPORTED", codes("<?php\nnamespace A;\n"))
        self.assertIn("INLINE_HTML_UNSUPPORTED", codes("<p>x</p>\n<?php echo 1;\n"))
        self.assertIn("HEREDOC_UNSUPPORTED", codes("<?php\n$s = <<<T\nx\nT;\n"))
        self.assertIn("SWITCH_FALLTHROUGH", codes("<?php\nswitch (1) {\n    case 1:\n        echo 1;\n    case 2:\n        echo 2;\n}\n"))
        self.assertIn("ARGUMENT_COUNT", codes("<?php\nfunction g($a) { return $a; }\necho g();\n"))
        self.assertIn("UNDEFINED_FUNCTION", codes("<?php\necho inconnue(1);\n"))
        self.assertIn("FUNCTION_UNSUPPORTED", codes("<?php\necho rand(1, 6);\n"))
        self.assertIn("EXIT_UNSUPPORTED", codes("<?php\nfunction f() { exit(1); }\n"))
        self.assertIn("STRING_OFFSET_UNSUPPORTED", codes("<?php\n$s = 'abc';\n$s[0] = 'x';\n"))
        self.assertIn("IMPORT_UNRESOLVED", codes("<?php\nrequire_once 'autre.php';\n"))

    def test_names_follow_python(self) -> None:
        self.assertEqual(python_function_name("len"), "len_")
        self.assertEqual(python_function_name("lambda"), "lambda_")
        self.assertEqual(python_function_name("_php_s"), "_php_s_")
        self.assertEqual(python_function_name("moyenne"), "moyenne")
        mine = user_code(python("<?php\nfunction len($x) { return strlen($x); }\necho len('ab');\n"))
        self.assertIn("def len_(x):", mine)
        self.assertIn('_php_echo(len_("ab"))', mine)

    def test_only_php_to_python_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("php", "python")], "unavailable")
        self.assertEqual(matrix[("php", "typescript")], "unavailable")
        self.assertEqual(matrix[("python", "php")], "unavailable")

    def test_typed_parameters_get_values_of_their_type(self) -> None:
        module = parse_php_to_ir("m.php", "<?php\nfunction f(int $n, ?string $s, $x, float|bool $y) { return 1; }\n").ir_module
        assert module is not None
        rows, reason = automatic_inputs(module.functions[0])
        self.assertEqual(reason, "")
        self.assertTrue(all(type(r[0]) is int for r in rows))
        self.assertTrue(all(r[1] is None or type(r[1]) is str for r in rows))
        self.assertTrue(all(type(r[3]) in (float, bool) for r in rows))


@unittest.skipUnless(PHP, "php absent")
class RuntimeTests(unittest.TestCase):
    """The helpers of phprt.py against the php of the machine: same values, same displays, same errors."""

    VALUES: list[tuple[str, Any]] = [
        ("null", None), ("true", True), ("false", False), ("0", 0), ("1", 1), ("-7", -7), ("PHP_INT_MAX", 2 ** 63 - 1),
        ("PHP_INT_MIN", -(2 ** 63)), ("0.0", 0.0), ("-0.0", -0.0), ("2.5", 2.5), ("0.1", 0.1), ("1e20", 1e20), ('""', ""), ('"0"', "0"),
        ('"10"', "10"), ('"1e1"', "1e1"), ('"abc"', "abc"), ('"12abc"', "12abc"), ('" 12"', " 12"), ('"12 "', "12 "), ('"-3.5"', "-3.5"),
        ("[]", "[]"), ("[1, 2]", "[1, 2]"), ('["a" => 1]', '["a" => 1]'), ("NAN", math.nan), ("INF", math.inf),
    ]
    OPERATORS = {"+": "_php_add", "-": "_php_sub", "*": "_php_mul", "/": "_php_div", "%": "_php_mod", "**": "_php_pow", ".": "_php_cat",
                 "==": "_php_eq", "===": "_php_same", "<": "_php_lt", "<=": "_php_le", ">": "_php_gt", "<=>": "_php_spaceship"}

    @staticmethod
    def value(literal: str, value: Any) -> Any:
        arrays = {"[]": phprt._PhpArray(), "[1, 2]": phprt._PhpArray([1, 2]), '["a" => 1]': phprt._PhpArray({"a": 1})}
        return arrays.get(literal, value) if isinstance(value, str) and literal == value else value

    @staticmethod
    def observe(function: Any, *args: Any) -> str:
        try:
            result = function(*args)
        except phprt.Throwable as exc:
            return f"ERR {type(exc).__name__}: {exc.message}"
        return str(phprt._php_var_export_text(result, 0)).replace("\n", " ")

    PHP_OBSERVE = (
        "<?php\nerror_reporting(0);\n"
        "function run($f) { try { $v = $f(); echo str_replace(\"\\n\", ' ', var_export($v, true)), \"\\n\"; } "
        "catch (Throwable $e) { echo 'ERR ', get_class($e), ': ', $e->getMessage(), \"\\n\"; } }\n"
    )

    def test_operators_behave_as_in_php(self) -> None:
        lines, expected = [], []
        for op, helper in self.OPERATORS.items():
            function = getattr(phprt, helper)
            for left, a in self.VALUES:
                for right, b in self.VALUES:
                    lines.append(f"run(fn() => ({left}) {op} ({right}));")
                    expected.append(self.observe(function, self.value(left, a), self.value(right, b)))
        observed = run_php(self.PHP_OBSERVE + "\n".join(lines)).splitlines()
        self.assertEqual(len(observed), len(expected))
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches[:10], [])

    def test_functions_behave_as_in_php(self) -> None:
        functions = {"intval": "_php_int", "floatval": "_php_float", "boolval": "_php_t", "strval": "_php_s", "strlen": "_php_strlen",
                     "strtoupper": "_php_strtoupper", "ucfirst": "_php_ucfirst", "trim": "_php_trim", "strrev": "_php_strrev",
                     "abs": "_php_abs", "floor": "_php_floor", "ceil": "_php_ceil", "round": "_php_round_fn", "sqrt": "_php_sqrt",
                     "is_numeric": "_php_is_numeric", "count": "_php_count", "gettype": "_php_gettype", "array_sum": "_php_array_sum",
                     "print_r": None}
        lines, expected = [], []
        for name, helper in functions.items():
            if helper is None:
                continue
            function = getattr(phprt, helper)
            for literal, value in self.VALUES:
                lines.append(f"run(fn() => {name}({literal}));")
                expected.append(self.observe(function, self.value(literal, value)))
        observed = run_php(self.PHP_OBSERVE + "\n".join(lines)).splitlines()
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches[:10], [])

    def test_sprintf_and_number_format_behave_as_in_php(self) -> None:
        formats = ["%d", "%5d", "%-5d|", "%05d", "%+d", "%x", "%X", "%o", "%b", "%e", "%.3e", "%g", "%f", "%.2f", "%8.3f", "%s", "%5s",
                   "%-5s|", "%.2s", "%%", "%u", "%'*8s", "%.0f", "%1$s"]
        values = [("0", 0), ("42", 42), ("-42", -42), ("3.14159", 3.14159), ("2.5", 2.5), ("-0.5", -0.5), ("1e20", 1e20), ('"12abc"', "12abc"),
                  ('"abc"', "abc"), ("null", None), ("1e-5", 1e-5), ("PHP_INT_MAX", 2 ** 63 - 1), ("true", True), ("-0.0", -0.0)]
        lines, expected = [], []
        for fmt in formats:
            for literal, value in values:
                quoted = "'" + fmt.replace("\\", "\\\\").replace("'", "\\'") + "'"
                lines.append(f"run(fn() => sprintf({quoted}, {literal}));")
                expected.append(self.observe(phprt._php_sprintf, fmt, value))
        for literal, value in values[:9]:
            for args in ((), (2,), (2, ",", " ")):
                text = ", ".join([literal, *(json.dumps(a) for a in args)])
                lines.append(f"run(fn() => number_format({text}));")
                expected.append(self.observe(phprt._php_number_format, value, *args))
        observed = run_php(self.PHP_OBSERVE + "\n".join(lines)).splitlines()
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches[:10], [])

    def test_floats_are_shown_as_php_shows_them(self) -> None:
        generator = random.Random(20261224)
        floats = [generator.uniform(-1, 1) * 10.0 ** generator.randint(-30, 30) for _ in range(400)]
        floats += [0.1, 1e14, 1e15, 1e21, 9007199254740993.0, -0.0, 1.5e-7, 123456789012345678.0, math.inf, -math.inf, 0.00001, 1e-4]
        hexes = "\n".join(struct.pack(">d", f).hex() for f in floats)
        script = ("<?php\nwhile (($l = fgets(STDIN)) !== false) { $f = unpack('E', hex2bin(trim($l)))[1]; "
                  "echo $f, ' ', var_export($f, true), ' ', round($f, 2), \"\\n\"; }")
        observed = run_php(script, hexes).splitlines()
        expected = [f"{phprt._php_s(f)} {phprt._php_var_export_text(f, 0)} {phprt._php_s(phprt._php_round(f, 2))}" for f in floats]
        self.assertEqual([(f, o, e) for f, o, e in zip(floats, observed, expected, strict=True) if o != e], [])

    def test_each_helper_comes_with_what_it_uses(self) -> None:
        code = runtime_code({"_php_echo"}, _RUNTIME)
        namespace: dict[str, Any] = {}
        exec(compile(code, "<runtime>", "exec"), namespace)  # noqa: S102 - the file of this repository
        self.assertIn("_php_s", namespace)
        self.assertNotIn("_php_usort", namespace)

    def test_arrays_and_exceptions_are_shared_by_every_module(self) -> None:
        first: dict[str, Any] = {}
        second: dict[str, Any] = {}
        code = runtime_code({"_php_count", "_PhpArray", "RuntimeException"}, _RUNTIME)
        exec(compile(code, "<a>", "exec"), first)  # noqa: S102
        exec(compile(code, "<b>", "exec"), second)  # noqa: S102
        self.assertIs(first["_PhpArray"], second["_PhpArray"])
        self.assertIs(first["RuntimeException"], second["RuntimeException"])
        self.assertEqual(second["_php_count"](first["_PhpArray"]([1, 2])), 2)


class HarnessTests(unittest.TestCase):
    def test_php_arrays_with_keys_are_compared_as_ordered_pairs(self) -> None:
        def pairs(*items: tuple[Any, Any]) -> dict[str, Any]:
            return {"stdout": "", "args_after": [], "value": {"t": "map", "v": [[k, v] for k, v in items]}}

        one, two = {"t": "int", "v": "0x1"}, {"t": "int", "v": "0x2"}
        a, b = {"t": "string", "v": "a"}, {"t": "string", "v": "b"}
        self.assertEqual(compare_calls(pairs((a, one), (b, two)), pairs((a, one), (b, two)), strict=True)["outcome"], "identical")
        self.assertEqual(compare_calls(pairs((a, one), (b, two)), pairs((b, two), (a, one)), strict=True)["differences"], ["value"])
        # 5 and 5.0 are different PHP values: no normalization.
        five = {"stdout": "", "args_after": [], "value": {"t": "int", "v": "0x5"}}
        five_float = {"stdout": "", "args_after": [], "value": {"t": "float", "v": "5", "integral": True}}
        self.assertEqual(compare_calls(five_float, five, strict=True)["differences"], ["value"])


class ProjectTests(unittest.TestCase):
    FILES = {
        "lib/calcul.php": "<?php\ndeclare(strict_types=1);\n\nconst TVA = 0.2;\n\nclass Negatif extends DomainException {}\n\n"
                          "function ttc(float $ht): float {\n    if ($ht < 0) {\n        throw new Negatif(\"négatif : $ht\");\n    }\n"
                          "    return round($ht * (1 + TVA), 2);\n}\n",
        "lib/outils.php": "<?php\nrequire_once __DIR__ . '/calcul.php';\n\nfunction total(array $prix): float {\n    $t = 0.0;\n"
                          "    foreach ($prix as $p) {\n        $t += ttc($p);\n    }\n    return $t;\n}\n",
        "main.php": "<?php\nrequire_once 'lib/outils.php';\n\necho total([10, 20.5]), \"\\n\";\ntry {\n    echo ttc(-2), \"\\n\";\n"
                    "} catch (Negatif $e) {\n    echo \"refusé : \", $e->getMessage(), \"\\n\";\n}\n",
    }

    def test_functions_are_imported_from_where_they_are_defined(self) -> None:
        results = parse_php_project(self.FILES)
        main = results["main.php"].ir_module
        assert main is not None, [d.message for d in results["main.php"].diagnostics]
        found = sorted((i.source, i.import_kind, tuple(b.name for b in i.bindings)) for i in main.imports)
        self.assertEqual(found, [("lib/calcul.php", "symbols", ("Negatif", "ttc")), ("lib/outils.php", "symbols", ("total",))])

    def test_require_resolves_from_the_root_then_from_the_folder(self) -> None:
        resolver = ModuleResolver("php", set(self.FILES))
        self.assertEqual(resolver.resolve("main.php", "lib/outils.php").path, "lib/outils.php")
        self.assertEqual(resolver.resolve("lib/outils.php", "calcul.php").path, "lib/calcul.php")
        self.assertEqual(resolver.resolve("main.php", "absent.php").status, "unresolved")
        outline = outline_php("lib/outils.php", self.FILES["lib/outils.php"])
        self.assertEqual([i.specifier for i in outline.imports], ["lib/calcul.php"])

    def test_the_layout_gives_python_module_names(self) -> None:
        layout = plan_layout(["lib/outils.php", "main.php", "my-tool.php", "json.php"], "php", set(), "python")
        self.assertEqual(layout.paths["lib/outils.php"], "lib/outils.py")
        self.assertEqual(layout.paths["my-tool.php"], "my_tool.py")
        self.assertEqual(layout.paths["json.php"], "json_mod.py")  # it would hide the json module of Python

    def test_a_php_file_is_split_into_its_top_level_elements(self) -> None:
        text = self.FILES["main.php"] + "\nfunction f($x) {\n    return $x;\n}\n"
        elements = split_elements("php", text, outline_php("main.php", text))
        self.assertEqual([(e.name, e.kind) for e in elements],
                         [("import lib/outils.php", "import"), ("(lignes 4-4)", "code"), ("(lignes 5-9)", "code"), ("f", "function")])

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
        self.assertEqual(statuses["main.php"], ("translated", "main.py"))
        self.assertEqual(statuses["lib/calcul.php"], ("translated", "lib/calcul.py"))
        self.assertIn("run.py", translation["generated"])
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py main"])
        # The exception of lib/calcul.py is caught in main.py: one class for the whole program.
        self.assertEqual(output.decode("utf-8"), "36.6\nrefusé : négatif : -2\n")

    @unittest.skipUnless(select_runner().is_isolation_available and PHP, "sandbox ou php indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertIn(report["verdict"], ("no_difference",), report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], "36.6\nrefusé : négatif : -2\n")
        functions = report["behaviour"]["functions"]
        self.assertTrue(functions and all(f["outcome"] == "identical" for f in functions))
        self.assertTrue(any("error" in f["source"] for f in functions))  # ttc(-2.25): the exception is compared too
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "php"})
        self.assertEqual(json.loads(json.dumps(report["syntax"]["source"]))["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_php_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("php->python")
        self.assertTrue(all(p.endswith(".php") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))


if __name__ == "__main__":
    unittest.main()
