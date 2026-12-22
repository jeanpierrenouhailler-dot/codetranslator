"""Phase 4.1: the conformance suite and the matrix built from its results."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from engine.conformance import matrix, suite
from engine.core import TranslationEngine
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from sandbox import select_runner


class CatalogueTests(unittest.TestCase):
    def test_both_directions_cover_every_construction_of_the_specification(self) -> None:
        for direction in suite.DIRECTIONS:
            cases = suite.load_catalog(direction)
            self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS), direction)
            self.assertTrue(all(c.expect == "same" or c.codes for c in cases))

    def test_recorded_results_match_the_current_code(self) -> None:
        # Fails when the engine or the catalogue changed without running the suite again.
        data = json.loads(suite.RESULTS.read_text(encoding="utf-8"))
        self.assertEqual(data["fingerprint"], suite.fingerprint(), "Relancez : python3 -m engine.conformance.suite --write")
        self.assertEqual(list(data["directions"]), list(suite.DIRECTIONS))
        for direction, recorded in data["directions"].items():
            self.assertEqual([c["id"] for c in recorded["cases"]], [c.id for c in suite.load_catalog(direction)], direction)
            self.assertEqual([c["id"] for c in recorded["cases"] if not c["passed"]], [], direction)


class MatrixTests(unittest.TestCase):
    def matrix(self) -> dict[tuple[str, str], dict]:
        return {(e["source"], e["target"]): e for e in create_default_registry().compatibility_matrix(with_verification=True).to_list()}

    def test_the_pair_is_never_declared_conformant_as_a_whole(self) -> None:
        for (source, target), entry in self.matrix().items():
            self.assertNotEqual(entry["status"], "conformant")
            if f"{source}->{target}" in suite.DIRECTIONS:
                verification = entry["verification"]
                self.assertEqual(verification["level"], "verified_subset")
                self.assertIn("seules les constructions du catalogue", verification["scope"])
                statuses = {c["status"] for c in verification["constructs"]}
                self.assertIn("UNSUPPORTED", statuses)
                self.assertIn("PARTIAL", statuses)
            else:
                self.assertNotIn("verification", entry)

    def test_stale_results_verify_nothing(self) -> None:
        with mock.patch.object(matrix, "fingerprint", lambda: "autre code"):
            entry = self.matrix()[("python", "typescript")]
        verification = entry["verification"]
        self.assertEqual((verification["level"], entry["conformance_tests_passed"]), ("experimental", False))
        self.assertIn("périmés", verification["reason"])
        self.assertEqual({c["status"] for c in verification["constructs"]}, {"NOT_VERIFIED"})

    def test_construct_status_comes_from_results_only(self) -> None:
        def case(expect: str, passed: bool = True) -> dict:
            return {"id": expect, "expect": expect, "expected_codes": ["X"], "passed": passed, "reason": ""}

        self.assertEqual(matrix._construct("boucles", [case("same")])["status"], "SUPPORTED")
        self.assertEqual(matrix._construct("boucles", [case("same"), case("blocked")])["status"], "PARTIAL")
        self.assertEqual(matrix._construct("boucles", [case("warned")])["status"], "PARTIAL")
        self.assertEqual(matrix._construct("boucles", [case("blocked")])["status"], "UNSUPPORTED")
        self.assertEqual(matrix._construct("boucles", [case("same"), case("same", passed=False)])["status"], "NOT_VERIFIED")
        self.assertEqual(matrix._construct("boucles", [])["status"], "NOT_VERIFIED")

    def test_judging_never_turns_a_silent_difference_into_a_success(self) -> None:
        same = suite.Case("x", "python", "boucles", "same", (), {"x.py": ""})
        warned = suite.Case("x", "python", "boucles", "warned", ("MODULO_SIGN",), {"x.py": ""})
        blocked = suite.Case("x", "python", "boucles", "blocked", ("UNSUPPORTED_CONSTRUCT",), {"x.py": ""})
        seen = {"status": "translated", "errors": [], "warnings": [], "compared": 3, "different": 1, "not_comparable": 0}
        self.assertFalse(suite.judge(same, seen)[0])
        self.assertFalse(suite.judge(same, {**seen, "different": 0, "compared": 0})[0])
        self.assertTrue(suite.judge(same, {**seen, "different": 0})[0])
        self.assertFalse(suite.judge(warned, seen)[0])
        self.assertTrue(suite.judge(warned, {**seen, "warnings": ["MODULO_SIGN"]})[0])
        self.assertFalse(suite.judge(blocked, seen)[0])
        self.assertFalse(suite.judge(blocked, {**seen, "status": "blocked", "errors": ["PARSE_ERROR"]})[0])
        self.assertTrue(suite.judge(blocked, {**seen, "status": "blocked", "errors": ["UNSUPPORTED_CONSTRUCT"]})[0])


@unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : la suite de conformité n'est pas exécutée")
class SuiteRunTests(unittest.TestCase):
    def test_the_catalogue_behaves_as_recorded(self) -> None:
        recorded = json.loads(suite.RESULTS.read_text(encoding="utf-8"))
        fresh = suite.run()
        for direction, data in fresh["directions"].items():
            before = {c["id"]: c for c in recorded["directions"][direction]["cases"]}
            for case in data["cases"]:
                with self.subTest(direction=direction, case=case["id"]):
                    self.assertTrue(case["passed"], case["reason"])
                    self.assertEqual(case["status"], before[case["id"]]["status"])


class NewRulesTests(unittest.TestCase):
    """Defects found by the Phase 4.1 audit: each one is now blocked or announced."""

    def translate(self, source: str, code: str) -> tuple[str, set[str], str | None]:
        target = "typescript" if source == "python" else "python"
        result = TranslationEngine(create_default_registry()).preview_translation(
            TranslationRequest(source, target, "a.py" if source == "python" else "a.ts", code)
        )
        return result.status, {d.code for d in result.diagnostics}, result.translated_code

    def test_python_modulo_is_reproduced_exactly(self) -> None:
        status, codes, code = self.translate("python", "def f(a: int, b: int) -> int:\n    a %= b\n    return a % b\n")
        self.assertEqual(status, "completed")
        self.assertNotIn("MODULO_SIGN", codes)
        self.assertIn("a = __pyMod(a, b,", code or "")
        status, codes, _ = self.translate("python", "def f(a: list[int], b: int) -> int:\n    a[0] %= b\n    return a[0]\n")
        self.assertIn("MODULO_SIGN", codes)

    def test_statements_end_at_a_semicolon_or_a_line_break(self) -> None:
        status, codes, _ = self.translate("typescript", "export function f(a: number): number { const x = a as number; return x; }\n")
        self.assertEqual((status, codes & {"PARSE_ERROR"}), ("blocked", {"PARSE_ERROR"}))
        status, _, _ = self.translate("typescript", "export function f(a: number): number {\n  const x = a\n  return x\n}\n")
        self.assertEqual(status, "completed")


if __name__ == "__main__":
    unittest.main()
