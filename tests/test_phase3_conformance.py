"""Phase 3: behavioural validation. Real differences are reported, refusals are never hidden."""

from __future__ import annotations

import json
import unittest
from typing import Any

from engine.conformance.compare import compare_calls, same_text, same_value
from engine.diagnostics.errors import ProjectError
from engine.project.service import validate_snippet
from sandbox import BubblewrapRunner, UnimplementedSandboxRunner, select_runner
from tests.test_phase2_projects import ProjectCase

AVAILABLE = BubblewrapRunner().status().available


class RefusalTests(ProjectCase):
    """These run on every platform."""

    def test_refusal_is_reported_and_claims_nothing(self) -> None:
        project, _ = self.migrate({"main.py": "def f(n: int) -> int:\n    return n\n"}, "typescript")
        result = self.service.validate(project, {"confirm_execution": True}, UnimplementedSandboxRunner())
        self.assertEqual(result["verdict"], "refused")
        state = self.service.validation(project, {})
        report = state["report"]
        for section in ("syntax", "compilation", "tests"):
            self.assertEqual({report[section][side]["status"] for side in ("source", "target")}, {"not_run"})
        self.assertEqual((report["logs"], report["behaviour"]["functions"], report["environment"]["policies"]), ([], [], {}))
        self.assertTrue(report["security"] and report["unverified"])
        self.assertIn("Exécution refusée", state["markdown"])
        self.assertNotIn("Réussi ", state["markdown"])

    def test_execution_needs_a_confirmation(self) -> None:
        project, _ = self.migrate({"main.py": "def f(n: int) -> int:\n    return n\n"}, "typescript")
        for value in (None, False, "true", 1):
            with self.assertRaises(ProjectError) as caught:
                self.service.validate(project, {"confirm_execution": value})
            self.assertEqual(caught.exception.code, "EXECUTION_NOT_CONFIRMED")
        self.assertIsNone(self.service.validation(project, {})["report"])


class RuleTests(unittest.TestCase):
    def test_each_normalization_is_named(self) -> None:
        cases: list[tuple[dict[str, Any], dict[str, Any], set[str]]] = [
            ({"t": "float", "v": "5.0", "integral": True}, {"t": "float", "v": "5.0"}, {"INTEGRAL_FLOAT"}),
            ({"t": "null"}, {"t": "null", "undefined": True}, {"UNDEFINED_VALUE"}),
            ({"t": "string", "v": "a"}, {"t": "string", "v": "a"}, set()),
        ]
        for a, b, expected in cases:
            rules: set[str] = set()
            self.assertIs(same_value(a, b, rules), True)
            self.assertEqual(rules, expected)
        for left, right, expected in (("True 5.0\n", "true 5\n", {"BOOLEAN_TEXT", "INTEGRAL_FLOAT_TEXT"}), ("None", "null", {"NULL_TEXT"})):
            rules = set()
            self.assertTrue(same_text(left, right, rules))
            self.assertEqual(rules, expected)

    def test_normalization_never_hides_a_difference(self) -> None:
        for a, b in (("5.01", "5"), ("a  b", "a b"), ("x\n", "x"), ("1.0.0", "1.0"), ("Trueish", "trueish")):
            self.assertFalse(same_text(a, b, set()), (a, b))
        self.assertFalse(same_value({"t": "string", "v": "1"}, {"t": "float", "v": "1.0"}, set()))

    def test_same_exception_with_another_message_is_a_difference(self) -> None:
        def call(message: str) -> dict:
            return {"state": "done", "error": {"name": "ValueError", "message": message}, "stdout": "", "args_after": []}

        self.assertEqual(compare_calls(call("a"), call("b"))["differences"], ["exception_message"])


@unittest.skipUnless(AVAILABLE, "no secure sandbox on this machine")
class ValidationTests(ProjectCase):
    def check(self, files: dict[str, str], edit: tuple[str, str, str] | None = None, cases: list | None = None) -> dict:
        project, _ = self.migrate(files, "typescript")
        if edit:  # simulate a wrong translation
            path = self.tmp / "workspaces" / project / "target" / edit[0]
            text = path.read_text()
            self.assertIn(edit[1], text)
            path.write_text(text.replace(edit[1], edit[2]))
        self.project = project
        self.service.validate(project, {"confirm_execution": True, "cases": cases})
        report: dict = self.service.validation(project, {})["report"]
        return report

    @staticmethod
    def outcomes(report: dict) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for item in report["behaviour"]["functions"]:
            found.setdefault(item["function"], set()).add(item["outcome"])
        return found

    def test_faithful_translation_never_claims_equivalence(self) -> None:
        report = self.check({"main.py": "def double(n: int) -> int:\n    return n * 2\n"})
        self.assertEqual((report["verdict"], report["behaviour"]["summary"]["different"]), ("no_difference", 0))
        self.assertGreater(report["behaviour"]["summary"]["identical"], 0)
        self.assertIn("ne garantit pas", report["disclaimer"])
        self.assertNotIn("équivalence garantie", json.dumps(report, ensure_ascii=False).lower())

    def test_wrong_values_output_and_exit_are_reported(self) -> None:
        source = 'def double(n: int) -> int:\n    return n * 2\n\n\nif __name__ == "__main__":\n    print(double(4))\n'
        report = self.check({"main.py": source}, ("main.ts", "n * 2", "n * 3"))
        self.assertEqual(report["verdict"], "differences")
        self.assertIn("different", self.outcomes(report)["double"])
        self.assertEqual(report["behaviour"]["programs"][0]["differences"], ["stdout"])
        self.assertEqual(report["compilation"]["target"]["status"], "passed")  # compiling is not being right

    def test_compilation_failure_is_separate_from_syntax(self) -> None:
        report = self.check({"main.py": "def double(n: int) -> int:\n    return n * 2\n"}, ("main.ts", "n * 2", '"x"'))
        self.assertEqual(report["verdict"], "failed")
        self.assertEqual((report["syntax"]["target"]["status"], report["compilation"]["target"]["status"]), ("passed", "failed"))

    def test_a_hang_on_one_side_is_a_difference(self) -> None:
        report = self.check(
            {"main.py": "def f(n: int) -> int:\n    total: int = n\n    return total\n"},
            ("main.ts", "return total", "while (true) { total += 1; }\n  return total"),
        )
        self.assertEqual(report["verdict"], "differences")
        self.assertTrue(any(f["differences"] == ["limit"] for f in report["behaviour"]["functions"]))
        self.assertTrue(any(s["side"] == "target" and s["limit"] in ("cpu", "time") for s in report["security"]))

    def test_variable_results_are_not_compared(self) -> None:
        report = self.check({"main.py": "def f(n: int) -> int:\n    return n\n"}, ("main.ts", "return n", "return n + Math.random()"))
        self.assertEqual(self.outcomes(report)["f"], {"not_comparable"})
        self.assertEqual(report["verdict"], "inconclusive")

    def test_file_changes_are_compared(self) -> None:
        source = 'def f(n: int) -> int:\n    return n\n\n\nif __name__ == "__main__":\n    print(f(1))\n'
        report = self.check({"main.py": source}, ("main.ts", "export function f", 'import { writeFileSync } from "node:fs";\nwriteFileSync("trace.txt", "x");\nexport function f'))
        self.assertEqual(report["behaviour"]["programs"][0]["differences"], ["files"])
        self.assertFalse(list((self.tmp / "workspaces").rglob("trace.txt")))

    def test_user_cases(self) -> None:
        files = {"main.py": "def add(a: int, b: int) -> int:\n    return a + b\n"}
        report = self.check(files, cases=[{"path": "main.py", "function": "add", "args": [20, 22]}])
        mine = [f for f in report["behaviour"]["functions"] if f["origin"] == "user"]
        self.assertEqual([(f["args"], f["outcome"]) for f in mine], [([20, 22], "identical")])
        with self.assertRaises(ProjectError) as caught:
            self.service.validate(self.project, {"confirm_execution": True, "cases": [{"path": "main.py", "function": "absent", "args": []}]})
        self.assertEqual(caught.exception.code, "INVALID_CASES")

    def test_two_validations_agree(self) -> None:
        first = self.check({"main.py": "def half(n: float) -> float:\n    return n / 2\n"})
        self.service.validate(self.project, {"confirm_execution": True})
        second = self.service.validation(self.project, {})["report"]
        for key in ("subject", "syntax", "compilation", "tests", "behaviour", "unverified", "verdict", "message"):
            self.assertEqual(first[key], second[key], key)

    def test_missing_dependency_is_not_installed(self) -> None:
        report = self.check({"main.py": "import requests\n\n\ndef f(n: int) -> int:\n    return n\n", "ok.py": "def g(n: int) -> int:\n    return n\n"})
        self.assertNotIn("f", self.outcomes(report))
        self.assertIn("main.py", {u["path"] for u in report["unverified"]})

    def test_cancellation_keeps_no_result(self) -> None:
        project, _ = self.migrate({"main.py": "def f(n: int) -> int:\n    return n\n"}, "typescript")
        self.service.cancel(project, {})
        self.assertEqual(self.service.validate(project, {"confirm_execution": True}), {"state": "cancelled"})
        self.assertIsNone(self.service.validation(project, {})["report"])

    def test_new_translation_drops_the_old_report_and_export_embeds_it(self) -> None:
        self.check({"main.py": "def f(n: int) -> int:\n    return n\n"})
        export = self.service.export(self.project, {"destination": str(self.tmp / "out")})
        folder = self.tmp / "out"
        self.assertEqual(export["functional_equivalence"], "not_proven")
        self.assertTrue(list(folder.rglob("conformance.md")) and list(folder.rglob("conformance.json")))
        self.service.translate(self.project, {})
        self.assertIsNone(self.service.validation(self.project, {})["report"])

    def test_snippet_both_directions(self) -> None:
        self.assertTrue(select_runner().is_isolation_available)
        for source, target, content in (
            ("python", "typescript", "def f(n: int) -> int:\n    return n + 1\n"),
            ("typescript", "python", "export function f(n: number): number {\n  return n + 1;\n}\n"),
        ):
            result = validate_snippet({"source_language": source, "target_language": target, "content": content, "confirm_execution": True})
            self.assertEqual(result["report"]["verdict"], "no_difference", result["report"]["message"])
        with self.assertRaises(ProjectError):
            validate_snippet({"source_language": "python", "target_language": "typescript", "content": "class A: pass\n", "confirm_execution": True})


if __name__ == "__main__":
    unittest.main()
