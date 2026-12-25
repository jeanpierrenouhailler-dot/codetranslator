"""Phase 5: R -> Python. R's rules (vectors recycled, NA of each type, integer and double, names, lists, coercions,
print and cat displays, error and warning messages) are kept by the _r_ helpers; the Rscript of the machine checks them,
the sandbox compares both programs."""

from __future__ import annotations

import ast
import json
import math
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
from engine.conformance.compare import compare_calls
from engine.core import TranslationEngine
from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.python import rrt
from languages.python.from_r import _RUNTIME
from languages.python.from_ruby import runtime_code
from languages.r.frontend import outline_r, parse_r_project, parse_r_to_ir
from languages.r.lower import _BINARY
from languages.r.names import python_function_name
from languages.registry import create_default_registry
from sandbox import select_runner

RSCRIPT = shutil.which("Rscript")
# R writes its messages in the language of the system: English, and the C collation, as the sandbox runs it.
R_ENV = {k: v for k, v in os.environ.items() if k != "LC_ALL"} | {"LANG": "C.UTF-8", "LC_COLLATE": "C", "LANGUAGE": "en"}

SAMPLE = '''\
# Notes d'une classe
SEUIL <- 10

moyenne <- function(notes) {
  if (length(notes) == 0) stop("aucune note")
  mean(notes, na.rm = TRUE)
}

mention <- function(m) {
  if (m >= 16) "très bien"
  else if (m >= 12) "bien"
  else if (m >= SEUIL) "passable"
  else "insuffisant"
}

compte <- function(mots) {
  n <- integer(0)
  for (m in mots) {
    n[m] <- if (is.na(n[m])) 1L else n[m] + 1L
  }
  n[order(-n, names(n))]
}

classe <- list(Ana = c(12, 17, 8.5), Leo = c(18, NA, 16), Zoe = numeric(0))
for (nom in names(classe)) {
  res <- tryCatch({
    m <- moyenne(classe[[nom]])
    sprintf("%-4s %5.2f %s", nom, m, mention(m))
  }, error = function(e) paste(nom, ":", conditionMessage(e)))
  cat(res, "\\n")
}
print(compte(c("a", "b", "a", "c", "b", "a")))
x <- c(a = 1, b = 2, c = 3)
print(x * 2)
print(sapply(1:5, function(i) i^2))
print(c(5 %/% 2, -5 %% 3, 7 / 2))
print(1:3 + 0.5)
print(paste0("n", 1:3, collapse = "+"))
print(seq(0, 1, by = 0.25))
print(list(a = 1, b = "x"))
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "m.R") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("r", "python", path, code))


def python(code: str) -> str:
    result = translate(code)
    assert result.translated_code is not None, [d.message for d in result.diagnostics]
    return str(result.translated_code)


def codes(code: str) -> set[str]:
    return {d.code for d in parse_r_to_ir("m.R", code).diagnostics}


def user_code(code: str) -> str:
    """The translated module without the helpers it carries."""
    return code.split("# --- Fin de la sémantique de R ---")[-1]


def run_r(script: str) -> str:
    assert RSCRIPT is not None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "t.R"
        path.write_text(script, encoding="utf-8")
        done = subprocess.run([RSCRIPT, "--vanilla", str(path)], capture_output=True, check=True, timeout=300, env=R_ENV)
    return done.stdout.decode("utf-8")


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        ast.parse(code)
        mine = user_code(code)
        self.assertIn("def moyenne(notes):", mine)
        self.assertIn("SEUIL = 10.0", mine)
        self.assertIn("except _RError as erreur1:", mine)
        # Only the helpers that the module uses are copied, before the user's code.
        self.assertNotIn("def _r_bitwAnd(", code)
        self.assertIn("def _r_mean(", code)

    @unittest.skipUnless(RSCRIPT, "Rscript absent")
    def test_r_and_python_print_the_same_thing(self) -> None:
        code = python(SAMPLE)
        assert RSCRIPT is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "m.R").write_text(SAMPLE, encoding="utf-8")
            (root / "m.py").write_text(code, encoding="utf-8")
            expected = subprocess.run([RSCRIPT, "--vanilla", "m.R"], cwd=root, capture_output=True, check=True, env=R_ENV)
            observed = subprocess.run([sys.executable, "m.py"], cwd=root, capture_output=True, check=True)
        self.assertEqual(observed.stdout.decode("utf-8"), expected.stdout.decode("utf-8"))
        text = observed.stdout.decode("utf-8")
        self.assertIn("Ana  12.50 bien", text)
        self.assertIn("Zoe : aucune note", text)

    @unittest.skipUnless(RSCRIPT, "Rscript absent")
    def test_an_uncaught_error_stops_both_programs_the_same_way(self) -> None:
        source = 'f <- function(x) {\n  if (x > 1) stop("trop grand : ", x)\n  x\n}\ncat(f(1), "\\n")\ncat(f(3), "\\n")\ncat("jamais\\n")\n'
        code = python(source)
        assert RSCRIPT is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "m.R").write_text(source, encoding="utf-8")
            (root / "m.py").write_text(code, encoding="utf-8")
            expected = subprocess.run([RSCRIPT, "--vanilla", "m.R"], cwd=root, capture_output=True, env=R_ENV)
            observed = subprocess.run([sys.executable, "m.py"], cwd=root, capture_output=True)
        self.assertEqual((observed.stdout, observed.returncode), (expected.stdout, expected.returncode))
        self.assertEqual(observed.returncode, 1)
        self.assertIn("trop grand : 3", observed.stderr.decode("utf-8"))

    def test_r_values_are_kept(self) -> None:
        # 5 is a double, 5L an integer, NA keeps its type, names follow the values.
        mine = user_code(python("x <- c(a = 5, b = NA)\ny <- 5L\nprint(x)\nprint(y / 2L)\n"))
        self.assertIn("5.0", mine)
        self.assertIn("y = 5", mine)
        self.assertIn("_r_div(", mine)

    def test_what_python_cannot_express_is_refused(self) -> None:
        self.assertIn("UNSUPPORTED_CONSTRUCT", codes("x <- 1i\n"))
        self.assertIn("MATRIX_UNSUPPORTED", codes("m <- matrix(1:4, 2)\n"))
        self.assertIn("DATAFRAME_UNSUPPORTED", codes("d <- data.frame(a = 1)\n"))
        self.assertIn("FACTOR_UNSUPPORTED", codes("f <- factor(c('a', 'b'))\n"))
        self.assertIn("METAPROGRAMMING_UNSUPPORTED", codes("eval(parse(text = '1'))\n"))
        self.assertIn("UNDEFINED_VARIABLE", codes("f <- function() y\n"))
        # R evaluates an argument only when the function uses it: an effectful argument is refused when it might not be.
        self.assertIn("LAZY_ARGUMENT", codes('f <- function(a, b) if (a) 1 else b\nf(TRUE, stop("non"))\n'))
        self.assertIn("IMPORT_UNRESOLVED", codes('source("autre.R")\n'))

    def test_names_follow_python(self) -> None:
        self.assertEqual(python_function_name("is.ok"), "is_ok")
        self.assertEqual(python_function_name("class"), "class_")
        mine = user_code(python("is.ok <- function(x) x > 0\nprint(is.ok(2))\n"))
        self.assertIn("def is_ok(x):", mine)

    def test_only_r_to_python_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("r", "python")], "unavailable")
        self.assertEqual(matrix[("r", "typescript")], "unavailable")


def r_observed(value: Any) -> str:
    """The text that the R side of RuntimeTests writes for a value: type, names and items."""
    t, items, names = rrt._r_v(value)
    if t == "NULL":
        return "NULL"
    if t == "list":
        return "list(" + ",".join(r_observed(v) for v in items) + ")"

    def item(v: Any) -> str:
        if v is None:
            return "NA"
        if t == "logical":
            return "TRUE" if v else "FALSE"
        if t == "double":
            return "NaN" if v != v else ("Inf" if v > 0 else "-Inf") if math.isinf(v) else "%.17g" % v
        return str(v)

    return f"{t}:{','.join('NA' if n is None else n for n in names or [])}:{','.join(item(v) for v in items)}"


def observe(function: Any, *args: Any) -> str:
    try:
        with rrt._r_catch_warnings():
            value = function(*args)
    except rrt._RError as exc:
        return f"ERR {exc.message}".replace("\n", " ")
    except rrt._RWarning as exc:
        return f"WARN {exc.message}".replace("\n", " ")
    return r_observed(value)


R_OBSERVE = r'''
enc <- function(r) {
  if (is.null(r)) return("NULL")
  if (is.list(r)) return(paste0("list(", paste(vapply(r, enc, ""), collapse = ","), ")"))
  items <- if (is.double(r)) ifelse(is.na(r) & !is.nan(r), "NA", sprintf("%.17g", r)) else ifelse(is.na(r), "NA", as.character(r))
  paste0(typeof(r), ":", paste(ifelse(is.na(names(r)), "NA", names(r)), collapse = ","), ":", paste(items, collapse = ","))
}
run <- function(f) {
  out <- tryCatch(enc(f()), error = function(e) paste("ERR", conditionMessage(e)),
                  warning = function(w) paste("WARN", conditionMessage(w)))
  cat(gsub("\n", " ", out), "\n", sep = "")
}
'''


@unittest.skipUnless(RSCRIPT, "Rscript absent")
class RuntimeTests(unittest.TestCase):
    """The helpers of rrt.py against the Rscript of the machine: same values, same displays, same errors."""

    VALUES: list[tuple[str, Any]] = [
        ("NULL", None), ("TRUE", True), ("FALSE", False), ("NA", rrt._NA), ("0L", 0), ("7L", 7), ("-3L", -3), ("2147483647L", 2147483647),
        ("NA_integer_", rrt._NA_int), ("0", 0.0), ("-0", -0.0), ("2.5", 2.5), ("0.1", 0.1), ("-7", -7.0), ("1e300", 1e300),
        ("NA_real_", rrt._NA_real), ("NaN", math.nan), ("Inf", math.inf), ('""', ""), ('"a"', "a"), ('"10"', "10"),
        ("NA_character_", rrt._NA_chr), ("c(1, 2, 3)", rrt._RVec("double", [1.0, 2.0, 3.0], None)),
        ("c(a = 1, b = NA)", rrt._RVec("double", [1.0, None], ["a", "b"])), ("1:4", rrt._RVec("integer", [1, 2, 3, 4], None)),
        ("c(TRUE, NA)", rrt._RVec("logical", [True, None], None)), ('c("x", "y")', rrt._RVec("character", ["x", "y"], None)),
        ("integer(0)", rrt._RVec("integer", [], None)), ('list(1, "a")', rrt._RList([1.0, "a"], None)),
    ]
    MISSING = {literal: ({"NaN"} if literal == "NaN" else {"NA"} if "NA" in literal else set()) for literal, _v in VALUES}
    FUNCTIONS = {
        "length": "_r_length", "sum": "_r_sum", "prod": "_r_prod", "max": "_r_max", "min": "_r_min", "mean": "_r_mean",
        "rev": "_r_rev", "sort": "_r_sort", "unique": "_r_unique", "cumsum": "_r_cumsum", "abs": "_r_abs", "sqrt": "_r_sqrt",
        "floor": "_r_floor", "round": "_r_round", "is.na": "_r_is_na", "as.integer": "_r_as_integer", "as.numeric": "_r_as_numeric",
        "as.character": "_r_as_character", "as.logical": "_r_as_logical", "nchar": "_r_nchar", "toupper": "_r_toupper",
        "which": "_r_which", "any": "_r_any", "all": "_r_all", "seq_along": "_r_seq_along", "names": "_r_names",
        "paste": "_r_paste", "median": "_r_median", "order": "_r_order", "duplicated": "_r_duplicated", "is.numeric": "_r_is_numeric",
        "!": "_r_not", "-": "_r_neg",
    }

    def check(self, lines: list[str], expected: list[str]) -> None:
        observed = run_r(R_OBSERVE + "\n".join(lines)).splitlines()
        self.assertEqual(len(observed), len(expected))
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches[:10], [])

    def test_operators_behave_as_in_r(self) -> None:
        lines, expected = [], []
        for op, helper in _BINARY.items():
            if op == ":":
                continue
            function = getattr(rrt, helper)
            for left, a in self.VALUES:
                for right, b in self.VALUES:
                    if op in ("+", "*") and {"NaN", "NA"} <= {*self.MISSING[left], *self.MISSING[right]}:
                        continue  # NA with NaN: NA or NaN, "not guaranteed" by R (it depends on the code path)
                    lines.append(f"run(function() ({left}) {op} ({right}))")
                    expected.append(observe(function, a, b))
        self.check(lines, expected)

    def test_functions_behave_as_in_r(self) -> None:
        lines, expected = [], []
        for name, helper in self.FUNCTIONS.items():
            function = getattr(rrt, helper)
            for literal, value in self.VALUES:
                lines.append(f"run(function() {name}({literal}))")
                expected.append(observe(function, value))
        self.check(lines, expected)

    def test_sprintf_and_formatc_behave_as_in_r(self) -> None:
        formats = ["%d", "%5d", "%-5d|", "%05d", "%+d", "%x", "%X", "%o", "%e", "%.3e", "%g", "%f", "%.2f", "%8.3f", "%s", "%5s",
                   "%-5s|", "%.2s", "%%", "%5.1f%%"]
        values = [("0L", 0), ("42L", 42), ("-42L", -42), ("3.14159", 3.14159), ("2.5", 2.5), ("-0.5", -0.5), ("1e20", 1e20),
                  ('"abc"', "abc"), ("NA", rrt._NA), ("1e-5", 1e-5), ("TRUE", True), ("c(1.5, 2)", rrt._RVec("double", [1.5, 2.0], None)),
                  ('"é"', "é")]
        lines, expected = [], []
        for fmt in formats:
            for literal, value in values:
                lines.append(f"run(function() sprintf({json.dumps(fmt)}, {literal}))")
                expected.append(observe(rrt._r_sprintf, fmt, value))
        self.check(lines, expected)

    def test_print_and_cat_write_what_r_writes(self) -> None:
        printed = ["1:20", "c(1.5, NA, 3)", 'c(a = 1, bb = 22.25)', '"é"', "c(TRUE, NA)", "list(1, b = \"x\", list(2))", "NULL",
                   "character(0)", "c(0.1 + 0.2, 1/3, 1e-20)", "123456789012", "-0.5", "100000", "1e5 + 0.1", "c(x = NA_character_)"]
        script = "\n".join(f"print({p})\ncat({p if 'list' not in p else '1'}, '\\n')" for p in printed)
        code = python(script)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "m.py").write_text(code, encoding="utf-8")
            observed = subprocess.run([sys.executable, "m.py"], cwd=folder, capture_output=True, check=True).stdout.decode("utf-8")
        self.assertEqual(observed, run_r(script))

    def test_each_helper_comes_with_what_it_uses(self) -> None:
        code = runtime_code({"_r_print"}, _RUNTIME)
        namespace: dict[str, Any] = {}
        exec(compile(code, "<runtime>", "exec"), namespace)  # noqa: S102 - the file of this repository
        self.assertIn("_r_print_value", namespace)
        self.assertNotIn("_r_bitwAnd", namespace)

    def test_values_and_errors_are_shared_by_every_module(self) -> None:
        first: dict[str, Any] = {}
        second: dict[str, Any] = {}
        code = runtime_code({"_r_length", "_RVec", "_RError"}, _RUNTIME)
        exec(compile(code, "<a>", "exec"), first)  # noqa: S102
        exec(compile(code, "<b>", "exec"), second)  # noqa: S102
        self.assertIs(first["_RVec"], second["_RVec"])
        self.assertIs(first["_RError"], second["_RError"])
        self.assertEqual(second["_r_length"](first["_RVec"]("double", [1.0, 2.0], None)), 2)


class HarnessTests(unittest.TestCase):
    def test_r_values_are_compared_with_their_type_and_names(self) -> None:
        def result(value: dict[str, Any]) -> dict[str, Any]:
            return {"stdout": "", "args_after": [], "value": value}

        five = {"t": "rvec", "v": {"type": "double", "items": ["5"]}}
        five_int = {"t": "rvec", "v": {"type": "integer", "items": ["5"]}}
        named = {"t": "rvec", "v": {"type": "double", "items": ["5"], "names": ["a"]}}
        self.assertEqual(compare_calls(result(five), result(five), strict=True)["outcome"], "identical")
        # 5 and 5L are different R values; names count.
        self.assertEqual(compare_calls(result(five), result(five_int), strict=True)["differences"], ["value"])
        self.assertEqual(compare_calls(result(five), result(named), strict=True)["differences"], ["value"])
        listed = {"t": "rlist", "v": [five, five_int], "names": ["a", ""]}
        self.assertEqual(compare_calls(result(listed), result(listed), strict=True)["outcome"], "identical")
        self.assertEqual(compare_calls(result(listed), result({"t": "rlist", "v": [five, five_int]}), strict=True)["differences"], ["value"])


class ProjectTests(unittest.TestCase):
    FILES = {
        "lib/outils.R": "# Outils de calcul\ncarre <- function(x) x^2\n\nresume <- function(v) {\n"
                        "  list(n = length(v), moyenne = mean(v), max = max(v))\n}\n\nSEUIL <- 10\n",
        "main.R": 'source("lib/outils.R")\n\nclasser <- function(x, seuil = SEUIL) {\n  if (carre(x) > seuil) "grand" else "petit"\n}\n\n'
                  'valeurs <- c(1, 2, 3.5, 4)\nprint(sapply(valeurs, classer))\nr <- resume(valeurs)\n'
                  'cat("n =", r$n, "moyenne =", r$moyenne, "\\n")\n',
    }
    OUTPUT = '[1] "petit" "petit" "grand" "grand"\nn = 4 moyenne = 2.625 \n'

    def test_functions_are_imported_from_where_they_are_defined(self) -> None:
        results = parse_r_project(self.FILES)
        main = results["main.R"].ir_module
        assert main is not None, [d.message for d in results["main.R"].diagnostics]
        found = sorted((i.source, tuple(sorted(b.name for b in i.bindings))) for i in main.imports)
        self.assertEqual(found, [("lib/outils.R", ("SEUIL", "carre", "resume"))])

    def test_source_resolves_from_the_root(self) -> None:
        resolver = ModuleResolver("r", set(self.FILES))
        self.assertEqual(resolver.resolve("main.R", "lib/outils.R").path, "lib/outils.R")
        self.assertEqual(resolver.resolve("main.R", "absent.R").status, "unresolved")
        outline = outline_r("main.R", self.FILES["main.R"])
        self.assertEqual([i.specifier for i in outline.imports], ["lib/outils.R"])

    def test_a_source_cycle_is_refused(self) -> None:
        results = parse_r_project({"a.R": 'source("b.R")\nf <- function() 1\n', "b.R": 'source("a.R")\ng <- function() 2\n'})
        self.assertIn("IMPORT_CYCLE", {d.code for r in results.values() for d in r.diagnostics})

    def test_the_layout_gives_python_module_names(self) -> None:
        layout = plan_layout(["lib/outils.R", "main.R", "my-tool.r", "json.R"], "r", set(), "python")
        self.assertEqual(layout.paths["lib/outils.R"], "lib/outils.py")
        self.assertEqual(layout.paths["my-tool.r"], "my_tool.py")
        self.assertEqual(layout.paths["json.R"], "json_mod.py")  # it would hide the json module of Python

    def test_an_r_file_is_split_into_its_top_level_elements(self) -> None:
        elements = split_elements("r", self.FILES["lib/outils.R"], outline_r("lib/outils.R", self.FILES["lib/outils.R"]))
        self.assertEqual([(e.name, e.kind) for e in elements if e.kind == "function"], [("carre", "function"), ("resume", "function")])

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
        self.assertEqual(statuses["main.R"], ("translated", "main.py"))
        self.assertEqual(statuses["lib/outils.R"], ("translated", "lib/outils.py"))
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py main"])
        self.assertEqual(output.decode("utf-8"), self.OUTPUT)

    @unittest.skipUnless(select_runner().is_isolation_available and RSCRIPT, "sandbox ou Rscript indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertIn(report["verdict"], ("no_difference",), report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], self.OUTPUT)
        functions = report["behaviour"]["functions"]
        self.assertTrue(functions and all(f["outcome"] == "identical" for f in functions))
        self.assertTrue(any("error" in f["source"] for f in functions))  # carre("abc"): the error is compared too
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "rscript"})


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_r_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("r->python")
        self.assertTrue(all(p.endswith(".R") for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))


if __name__ == "__main__":
    unittest.main()
