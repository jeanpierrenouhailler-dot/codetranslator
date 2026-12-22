"""Phase 5: Python -> JavaScript, the TypeScript generator without type syntax."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from engine.conformance import suite
from engine.core import TranslationEngine
from engine.families import runtime
from engine.project.service import DEMO_ROOT, ProjectService
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from sandbox import select_runner

SAMPLE = '''\
LIMIT: int = 3


def total(values: list[int], start: int = 0) -> int:
    """Somme des restes."""
    result: int = start
    for value in values:
        result += value % LIMIT
    return result // 2


if __name__ == "__main__":
    print(total([1, -5, 8]))
'''


def translate(code: str, target: str = "javascript", source: str = "python"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest(source, target, "m.py" if source == "python" else "m.ts", code))


class SingleFileTests(unittest.TestCase):
    def test_the_types_move_to_jsdoc_and_the_code_stays_the_same(self) -> None:
        result = translate(SAMPLE)
        typed = translate(SAMPLE, "typescript")
        self.assertEqual(result.status, "completed", result.message)
        code = result.translated_code or ""
        self.assertIn("/** @type {number} */\nexport const LIMIT = 3;", code)
        self.assertIn("@param {number[]} values", code)
        self.assertIn("@param {number} [start]", code)
        self.assertIn("@returns {number}", code)
        self.assertIn("export function total(values, start = 0) {", code)
        self.assertNotIn(": number", code)
        # Same statements as TypeScript once the annotations are gone: one generator, two outputs.
        self.assertIn("result += __pyMod(value, LIMIT,", code)
        self.assertIn("result += __pyMod(value, LIMIT,", typed.translated_code or "")
        self.assertEqual({d.code for d in result.diagnostics}, {d.code for d in typed.diagnostics})

    @unittest.skipUnless(shutil.which("node"), "node absent : le code JavaScript n'est pas exécuté")
    def test_node_runs_the_output_as_plain_javascript(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "m.mjs"
            path.write_text(code + "\n__runMain();\n", encoding="utf-8")
            done = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "2"), done.stderr)

    def test_a_type_error_in_jsdoc_is_reported_by_tsc(self) -> None:
        engine = TranslationEngine(create_default_registry())
        report = engine.registry.get("javascript").validate(
            "m.js", "/** @param {number} a @returns {number} */\nexport function f(a) { return a; }\nf('x');\n"
        )
        if report.status == "skipped":
            self.skipTest(report.message)
        self.assertEqual(report.status, "failed")
        self.assertIn("tsc --checkJs --strict", report.message)
        self.assertTrue(any(d.message.startswith("TS2345") for d in report.diagnostics), report.diagnostics)

    def test_only_the_tested_directions_are_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertEqual(matrix["python", "javascript"], "experimental")
        self.assertEqual(matrix["typescript", "javascript"], "unavailable")
        self.assertEqual(matrix["javascript", "python"], "unavailable")
        self.assertEqual(translate("export const a = 1;\n", "javascript", "typescript").status, "unavailable")

    def test_javascript_shares_the_runtime_rules_of_typescript(self) -> None:
        self.assertEqual(runtime("javascript"), "typescript")
        self.assertEqual(runtime("python"), "python")
        self.assertIn("python->javascript", suite.DIRECTIONS)


class ProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="ct-js-"))
        self.service = ProjectService(self.folder / "ws", [self.folder, DEMO_ROOT])

    def tearDown(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def migrate(self, target: str) -> tuple[str, dict]:
        project = str(uuid.uuid4())
        self.service.import_project(project, {"kind": "demo", "demo": "01-calcul", "demo_id": "01-calcul", "target_language": target})
        self.service.translate(project, {})
        return project, self.service.overview(project, {})["translation"]

    def test_a_project_migrates_to_javascript_like_to_typescript(self) -> None:
        project, translation = self.migrate("javascript")
        _, typed = self.migrate("typescript")
        self.assertEqual(translation["target_language"], "javascript")
        self.assertEqual({f["path"]: f["status"] for f in translation["files"]}, {f["path"]: f["status"] for f in typed["files"]})
        target = self.folder / "ws" / project / "target"
        written = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
        self.assertTrue({"main.js", "operations.js", "geometry.js", "run_tests.js", "tsconfig.json"} <= written, written)
        self.assertFalse(any(p.endswith(".ts") for p in written), written)
        self.assertIn('from "./operations.js"', (target / "main.js").read_text(encoding="utf-8"))
        self.assertIn('"checkJs": true', (target / "tsconfig.json").read_text(encoding="utf-8"))

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet JavaScript n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        project, _ = self.migrate("javascript")
        self.service.validate(project, {"confirm_execution": True})
        report = self.service.validation(project, {})["report"]
        self.assertEqual(report["compilation"]["target"]["status"], "passed")
        self.assertIn("checkJs", report["compilation"]["target"]["message"])
        self.assertEqual(report["tests"]["target"]["status"], "passed")
        self.assertEqual(report["tests"]["comparison"]["different"], [])
        self.assertGreater(report["tests"]["comparison"]["compared"], 0)
        self.assertNotIn("different", {f["outcome"] for f in report["behaviour"]["functions"]})


if __name__ == "__main__":
    unittest.main()
