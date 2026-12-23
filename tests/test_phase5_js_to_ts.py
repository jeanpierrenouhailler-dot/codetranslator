"""Phase 5: JavaScript -> TypeScript. The code stays the JavaScript code; types are added, then checked by tsc."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.javascript.parser import parse_javascript_project, parse_javascript_to_ir
from languages.registry import create_default_registry
from sandbox import select_runner

SAMPLE = '''\
/**
 * Calculs.
 * @param {number[]} values les valeurs
 */
export function total(values, start = 0) {
  let result = start;
  for (const value of values) {
    result += value % 3;
  }
  return result;
}

export function first(a) {
  if (a > 0) {
    return a;
  }
}

function label(n) {
  const parts = [];
  for (let i = 0; i < n; i++) {
    parts.push("x" + i);
  }
  return parts.join("-");
}

export function safe(a) {
  try {
    if (a === 0) {
      throw new RangeError("zéro");
    }
    return 10 / a;
  } catch (err) {
    return err.message;
  } finally {
    console.log("fin", a);
  }
}

var counter = 0;
console.log(total([1, 2, 3]), first(-1), label(3), safe(0), safe(4), counter == 0, 0.1 + 0.2);
counter++;
console.log(counter, [1, 2], null);
'''
NODE = shutil.which("node")


def translate(code: str, path: str = "sample.js"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest("javascript", "typescript", path, code))


def types_of(code: str) -> dict[str, str]:
    """Inferred parameter and return types, as TypeScript writes them."""
    result = parse_javascript_to_ir("m.js", code)
    assert result.ir_module is not None
    out = {}
    for fn in result.ir_module.functions:
        for p in fn.parameters:
            out[f"{fn.name}.{p.name}"] = p.type_ref.name if p.type_ref else "?"
        out[f"{fn.name}()"] = fn.return_type.name if fn.return_type else "?"
    return out


def codes(code: str) -> set[str]:
    return {d.code for d in parse_javascript_to_ir("m.js", code).diagnostics if d.severity.value in ("error", "fatal")}


class SingleFileTests(unittest.TestCase):
    def test_the_javascript_stays_and_gets_types(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", result.message)
        code = result.translated_code or ""
        self.assertIn("export function total(values: number[], start: number = 0): number {", code)
        self.assertIn("export function first(a: number): number | undefined {", code)
        self.assertIn("function label(n: number): string {", code)
        self.assertIn("const parts: string[] = [];", code)
        self.assertIn("} catch (err: any) {", code)  # JavaScript can throw anything: err.message stays readable
        self.assertIn('throw new RangeError("zéro");', code)
        self.assertIn("var counter = 0;", code)  # var keeps its function scope
        self.assertIn("counter == 0", code)  # loose equality is kept, never made strict
        self.assertIn("counter++;", code)
        self.assertIn(" * @param values les valeurs", code)  # the JSDoc text stays, its type moves to the signature
        self.assertNotIn("__py", code)  # no Python rule is imported

    @unittest.skipUnless(NODE, "node absent")
    def test_node_prints_the_same_thing(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        assert NODE is not None
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.js").write_text(SAMPLE, encoding="utf-8")
            (Path(folder) / "a.ts").write_text(code, encoding="utf-8")
            runs = [subprocess.run([NODE, str(Path(folder) / name)], capture_output=True, text=True, timeout=60, check=False)
                    for name in ("a.js", "a.ts")]
        self.assertEqual(runs[0].returncode, 0, runs[0].stderr)
        self.assertEqual((runs[1].stdout, runs[1].returncode), (runs[0].stdout, 0))

    def test_types_come_from_jsdoc_defaults_uses_and_calls(self) -> None:
        found = types_of(
            "/** @param {string} s */\nfunction a(s, n = 2) { return s + n; }\n"
            "function b(x) { return x * 2; }\n"
            "function c(v) { return v; }\n"
            "export function d(w) { return c(w.length) + b(1); }\n"
        )
        self.assertEqual(found["a.s"], "string")
        self.assertEqual(found["a.n"], "number")  # default value
        self.assertEqual(found["b.x"], "number")  # used by *
        self.assertEqual(found["c.v"], "number")  # called with a number
        self.assertEqual(found["c()"], "number")

    def test_what_cannot_be_typed_is_blocked_with_a_hint(self) -> None:
        self.assertIn("TYPE_REQUIRED", codes("export function f(a, b) { return a + b; }"))
        self.assertIn("TYPE_REQUIRED", codes("function show(x) { return x; }\nexport function f() { show(1); show('a'); }"))
        self.assertIn("MIXED_TYPE_EQUALITY", codes("export function f(a) { return a * 2 == '4'; }"))
        self.assertIn("JSDOC_TYPE_UNSUPPORTED", codes("/** @param {Object} o */\nexport function f(o) { return o; }"))
        self.assertIn("PARSE_ERROR", codes("export function f(a: number) { return a; }"))
        result = translate("export function f(a, b) { return a + b; }")
        self.assertEqual(result.status, "blocked")
        self.assertIsNone(result.translated_code)  # never a guessed translation
        hint = next(d.hint for d in result.diagnostics if d.code == "TYPE_REQUIRED")
        self.assertIn("@param", hint or "")

    def test_a_parameter_used_nowhere_typed_becomes_unknown(self) -> None:
        self.assertEqual(types_of("export function f(a) { console.log(a); return a; }")["f.a"], "unknown")
        result = translate("export function f(a, b) { return a == b; }")
        self.assertEqual(result.status, "completed", result.message)
        self.assertIn("export function f(a: unknown, b: unknown): boolean {", result.translated_code or "")

    def test_recursion_gets_its_return_type(self) -> None:
        found = types_of(
            "function even(n) { if (n === 0) { return true; } return odd(n - 1); }\n"
            "function odd(n) { if (n === 0) { return false; } return even(n - 1); }\n"
        )
        self.assertEqual((found["even()"], found["odd()"]), ("bool", "bool"))

    def test_a_return_on_its_own_line_returns_nothing(self) -> None:
        # Automatic semicolon insertion: `return` then a line break returns undefined, in both parsers.
        result = parse_javascript_to_ir("m.js", "export function f() {\n  return\n  1;\n}\n")
        assert result.ir_module is not None
        ret = result.ir_module.functions[0].body[0]
        self.assertEqual(ret.kind, "return")
        self.assertIsNone(ret.return_stmt.value if ret.return_stmt else 0)

    def test_only_javascript_to_typescript_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertEqual(matrix["javascript", "typescript"], "experimental")
        self.assertEqual(matrix["javascript", "python"], "unavailable")
        self.assertEqual(matrix["typescript", "javascript"], "unavailable")


class ProjectTests(unittest.TestCase):
    FILES = {
        "src/lib/stats.js": (
            "export function sum(values) {\n  let total = 0;\n  for (const v of values) {\n    total += v;\n  }\n  return total;\n}\n\n"
            "export function mean(values) {\n  return sum(values) / values.length;\n}\n"
        ),
        "src/main.js": 'import { mean } from "./lib/stats.js";\n\nconsole.log(mean([1, 2, 4]));\n',
        "package.json": '{ "name": "demo", "type": "module", "scripts": { "start": "node src/main.js" } }\n',
    }

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)
        self.source = self.folder / "src-project"
        for path, text in self.FILES.items():
            (self.source / path).parent.mkdir(parents=True, exist_ok=True)
            (self.source / path).write_text(text, encoding="utf-8")
        self.service = ProjectService(self.folder / "ws", [self.folder])

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def migrate(self) -> tuple[str, dict]:
        project = str(uuid.uuid4())
        self.service.import_project(project, {"kind": "local", "path": str(self.source)})
        self.service.translate(project, {})
        return project, self.service.overview(project, {})["translation"]

    def test_types_flow_between_modules(self) -> None:
        sources = {p: t for p, t in self.FILES.items() if p.endswith(".js")}
        results = parse_javascript_project(sources, lambda importer, spec: "src/lib/stats.js" if spec.endswith("stats.js") else None)
        stats = results["src/lib/stats.js"].ir_module
        assert stats is not None
        self.assertEqual([p.type_ref.name if p.type_ref else None for f in stats.functions for p in f.parameters], ["array", "array"])
        alone = parse_javascript_to_ir("src/lib/stats.js", self.FILES["src/lib/stats.js"])
        self.assertIn("TYPE_REQUIRED", {d.code for d in alone.diagnostics})  # the calls are in another module

    def test_the_layout_only_changes_extensions(self) -> None:
        layout = plan_layout(["src/main.js", "src/lib/stats.js", "tools/x.mjs"], "javascript", set(), "typescript")
        self.assertEqual(layout.paths, {"src/main.js": "src/main.ts", "src/lib/stats.js": "src/lib/stats.ts", "tools/x.mjs": "tools/x.ts"})

    def test_a_project_migrates_to_typescript(self) -> None:
        project, translation = self.migrate()
        self.assertEqual((translation["source_language"], translation["target_language"]), ("javascript", "typescript"))
        self.assertEqual({f["path"]: f["status"] for f in translation["files"] if f["path"].endswith(".js")},
                         {"src/lib/stats.js": "translated", "src/main.js": "translated"})
        target = self.folder / "ws" / project / "target"
        self.assertIn('from "./lib/stats.ts"', (target / "src" / "main.ts").read_text(encoding="utf-8"))
        self.assertIn("export function mean(values: number[]): number {", (target / "src/lib/stats.ts").read_text(encoding="utf-8"))
        commands = {s["name"]: s["target_command"] for s in translation["launch_scripts"]}
        self.assertEqual(commands["start"], "node src/main.ts")
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        project, _ = self.migrate()
        self.service.validate(project, {"confirm_execution": True})
        report = self.service.validation(project, {})["report"]
        self.assertEqual(report["compilation"]["target"]["status"], "passed")
        self.assertIn("--strict", report["compilation"]["target"]["message"])
        self.assertEqual({f["outcome"] for f in report["behaviour"]["functions"]}, {"identical"})
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_javascript(self) -> None:
        cases = suite.load_catalog("javascript->typescript")
        self.assertEqual({c.direction for c in cases}, {"javascript"})
        self.assertTrue(all(path.endswith(".js") for c in cases for path in c.files))
        self.assertGreaterEqual(sum(c.expect == "blocked" for c in cases), 20)  # what stays outside is listed too


if __name__ == "__main__":
    unittest.main()
