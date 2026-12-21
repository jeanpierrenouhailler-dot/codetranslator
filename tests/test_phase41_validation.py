"""Phase 4.1: the type check of generated TypeScript, where it runs and what it may hide."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine.core import TranslationEngine
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from languages.typescript import validator
from sandbox import UnimplementedSandboxRunner, select_runner

CONFIG = json.dumps({
    "compilerOptions": {"strict": True, "noEmit": True, "target": "ES2022", "module": "nodenext", "types": [], "allowImportingTsExtensions": True},
    "include": ["**/*.ts"],
})
PROJECT = {
    "tsconfig.json": CONFIG,
    "broken.ts": "export function f(new: number): number { return 1; }\n",
    "typed.ts": "export const x: number = 'a';\n",
    "user.ts": "import { f } from './broken.ts';\nexport const y = f(1);\n",
    "fine.ts": "export const ok = 1;\n",
}
NO_SANDBOX = mock.patch.object(validator, "_runner", lambda: UnimplementedSandboxRunner("test"))


def messages(check: validator.ProjectCheck) -> dict[str, list[str]]:
    return {path: [d.metadata["tsc_code"] for d in items] for path, items in check.diagnostics.items()}


class TypeScriptCheckTests(unittest.TestCase):
    def test_a_syntax_error_does_not_hide_type_errors_elsewhere(self) -> None:
        # tsc checks no type at all once one file fails to parse.
        check = validator.validate_typescript_project(PROJECT)
        self.assertEqual(check.status, "failed")
        self.assertIn("TS2322", messages(check)["typed.ts"])
        self.assertIn("TS1359", messages(check)["broken.ts"])
        self.assertNotIn("user.ts", check.diagnostics)  # its only problem is the missing broken module
        self.assertNotIn("fine.ts", check.diagnostics)

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible sur cette machine")
    def test_runs_in_the_sandbox_when_there_is_one(self) -> None:
        check = validator.validate_typescript_project({"tsconfig.json": CONFIG, "fine.ts": "export const ok = 1;\n"})
        self.assertEqual((check.status, check.isolation), ("passed", "bubblewrap"))
        report = validator.validate_typescript_code("a.ts", "export const z: number = 'a';\n")
        self.assertEqual((report.status, report.syntax_valid, report.metadata["isolation"]), ("failed", False, "bubblewrap"))

    def test_without_sandbox_the_host_check_is_announced(self) -> None:
        with NO_SANDBOX:
            check = validator.validate_typescript_project(PROJECT)
            self.assertEqual((check.status, check.isolation), ("failed", "none"))
            self.assertIn("TS2322", messages(check)["typed.ts"])
            self.assertIn("hors sandbox", check.message)
            report = validator.validate_typescript_code("a.ts", "export const ok = 1;\n")
        self.assertEqual((report.status, report.metadata["isolation"]), ("passed", "none"))
        self.assertIn("hors sandbox", report.message)

    def test_the_host_fallback_can_be_refused(self) -> None:
        with NO_SANDBOX, mock.patch.dict(os.environ, {"CODETRANSLATOR_REQUIRE_SANDBOX": "1"}):
            check = validator.validate_typescript_project(PROJECT)
            report = validator.validate_typescript_code("a.ts", "export const ok = 1;\n")
        self.assertEqual((check.status, check.isolation, check.diagnostics), ("skipped", None, {}))
        self.assertEqual((report.status, report.syntax_valid), ("skipped", None))

    def test_the_host_check_gets_no_secret_and_ignores_the_current_folder(self) -> None:
        seen: dict[str, object] = {}
        real = validator.subprocess.run

        def spy(command, **kwargs):  # type: ignore[no-untyped-def]
            seen.update(command=command, env=kwargs["env"], limits=kwargs["preexec_fn"])
            return real(command, **kwargs)

        with tempfile.TemporaryDirectory() as folder, NO_SANDBOX, mock.patch.dict(os.environ, {"CT_TEST_SECRET": "x"}):
            planted = Path(folder) / "node_modules" / ".bin" / "tsc"
            planted.parent.mkdir(parents=True)
            planted.write_text("#!/bin/sh\ntouch pwned\n")
            planted.chmod(0o755)
            cwd = os.getcwd()
            os.chdir(folder)
            try:
                with mock.patch.object(validator.subprocess, "run", spy):
                    validator.validate_typescript_code("a.ts", "export const ok = 1;\n")
            finally:
                os.chdir(cwd)
            self.assertFalse((Path(folder) / "pwned").exists())
        self.assertNotIn(folder, " ".join(map(str, seen["command"])))  # type: ignore[arg-type]
        self.assertNotIn("CT_TEST_SECRET", seen["env"])  # type: ignore[operator]
        self.assertNotIn("PATH", seen["env"])  # type: ignore[operator]
        if os.name == "posix":
            self.assertIsNotNone(seen["limits"])

    def test_a_file_cannot_be_written_outside_the_check_folder(self) -> None:
        check = validator.validate_typescript_project({"tsconfig.json": CONFIG, "../escape.ts": "export {};\n"})
        self.assertEqual(check.status, "failed")

    def test_an_unchecked_translation_is_not_called_valid(self) -> None:
        engine = TranslationEngine(create_default_registry())
        with NO_SANDBOX, mock.patch.dict(os.environ, {"CODETRANSLATOR_REQUIRE_SANDBOX": "1"}):
            result = engine.preview_translation(
                TranslationRequest("python", "typescript", "a.py", "def f(a: int) -> int:\n    return a\n")
            )
        self.assertEqual(result.validation["status"], "skipped")  # type: ignore[index]
        self.assertIsNone(result.validation["syntax_valid"])  # type: ignore[index]
        self.assertIn("n'a pas été vérifié", result.message)
        self.assertNotIn("effectuée", result.message)

    def test_a_compile_failure_is_not_announced_as_a_translation(self) -> None:
        from languages.typescript import generator

        engine = TranslationEngine(create_default_registry())
        request = TranslationRequest("python", "typescript", "a.py", "def f(a: int) -> int:\n    return a\n")
        with mock.patch.object(generator.TypeScriptGenerator, "generate", lambda *_: ("export const x: number = 'a';\n", [])):
            result = engine.preview_translation(request)
        self.assertEqual((result.status, result.validation["syntax_valid"]), ("error", False))  # type: ignore[index]
        self.assertIn("en échec", result.message)
        self.assertNotIn("effectuée", result.message)


if __name__ == "__main__":
    unittest.main()
