"""Automated Phase 1 bidirectional translation, validation, and behavioral tests."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine.core import TranslationEngine
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from tests.corpus_phase1 import ALL_GOLDEN_CASES, PY_TO_TS_CASES, TS_TO_PY_CASES, UNSUPPORTED_SAMPLES


class TestPhase1BidirectionalTranslation(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = TranslationEngine(create_default_registry())

    def test_corpus_size_at_least_30(self) -> None:
        self.assertGreaterEqual(len(ALL_GOLDEN_CASES), 30)

    def test_python_to_typescript_corpus_and_behavior(self) -> None:
        for case in PY_TO_TS_CASES:
            with self.subTest(case=case.case_id):
                res = self.engine.preview_translation(
                    TranslationRequest(
                        source_language="python",
                        target_language="typescript",
                        file_path=f"{case.case_id}.py",
                        content=case.source_code,
                    )
                )
                self.assertEqual(res.status, "completed", msg=f"{case.case_id}: {res.message} {res.diagnostics}")
                self.assertFalse(res.ai_used)
                self.assertFalse(res.blocked)
                self.assertIsNotNone(res.ir_module)
                self.assertIsNotNone(res.translated_code)
                assert res.translated_code is not None
                for snippet in case.expected_contains:
                    self.assertIn(snippet, res.translated_code)
                self.assertIsNotNone(res.validation)
                assert res.validation is not None
                self.assertTrue(res.validation.get("syntax_valid"), msg=str(res.validation))

                # Behavioral check on our own trusted golden corpus via tsc -> node
                with tempfile.TemporaryDirectory() as tmp:
                    ts_file = Path(tmp) / f"{case.case_id}.ts"
                    runner = (
                        res.translated_code
                        + f"\nconsole.log(JSON.stringify({case.fn_name}(...{json.dumps(list(case.args))})));\n"
                    )
                    ts_file.write_text(runner, encoding="utf-8")
                    tsc_bin = Path("node_modules/.bin/tsc").resolve()
                    comp = subprocess.run(
                        [
                            str(tsc_bin),
                            "--ignoreConfig",
                            "--target",
                            "ES2022",
                            "--module",
                            "CommonJS",
                            "--outDir",
                            tmp,
                            str(ts_file),
                        ],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(comp.returncode, 0, msg=comp.stdout + comp.stderr)
                    js_file = Path(tmp) / f"{case.case_id}.js"
                    run = subprocess.run(
                        ["node", str(js_file)],
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=False,
                    )
                    self.assertEqual(run.returncode, 0, msg=run.stderr)
                    actual = json.loads(run.stdout.strip())
                    self.assertEqual(actual, case.expected_result)

    def test_typescript_to_python_corpus_and_behavior(self) -> None:
        for case in TS_TO_PY_CASES:
            with self.subTest(case=case.case_id):
                res = self.engine.preview_translation(
                    TranslationRequest(
                        source_language="typescript",
                        target_language="python",
                        file_path=f"{case.case_id}.ts",
                        content=case.source_code,
                    )
                )
                self.assertEqual(res.status, "completed", msg=f"{case.case_id}: {res.message} {res.diagnostics}")
                self.assertFalse(res.ai_used)
                self.assertFalse(res.blocked)
                self.assertIsNotNone(res.ir_module)
                self.assertIsNotNone(res.translated_code)
                assert res.translated_code is not None
                for snippet in case.expected_contains:
                    self.assertIn(snippet, res.translated_code)
                self.assertIsNotNone(res.validation)
                assert res.validation is not None
                self.assertTrue(res.validation.get("syntax_valid"), msg=str(res.validation))

                # Behavioral check on our own trusted golden corpus in isolated namespace
                ns: dict[str, object] = {}
                exec(compile(res.translated_code, f"{case.case_id}.py", "exec"), ns)  # noqa: S102
                fn = ns[case.fn_name]
                assert callable(fn)
                actual = fn(*case.args)
                self.assertEqual(actual, case.expected_result)

    def test_unsupported_and_syntax_errors_are_strictly_blocked(self) -> None:
        for sample_id, src_lang, code in UNSUPPORTED_SAMPLES:
            dst_lang = "typescript" if src_lang == "python" else "python"
            ext = ".py" if src_lang == "python" else ".ts"
            with self.subTest(sample=sample_id):
                res = self.engine.preview_translation(
                    TranslationRequest(
                        source_language=src_lang,
                        target_language=dst_lang,
                        file_path=f"{sample_id}{ext}",
                        content=code,
                    )
                )
                self.assertEqual(res.status, "blocked", msg=f"{sample_id} should be blocked")
                self.assertTrue(res.blocked)
                self.assertIsNone(res.translated_code)
                codes = {d.code for d in res.diagnostics}
                self.assertTrue(
                    codes & {"UNSUPPORTED_CONSTRUCT", "PARSE_ERROR"},
                    msg=f"Expected blocking diagnostic code, got {codes}",
                )


if __name__ == "__main__":
    unittest.main()
