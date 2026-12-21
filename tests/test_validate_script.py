"""The local validation must never report as successful something that did not run."""

from __future__ import annotations

import unittest
from unittest import mock

from scripts.validate import Check, checks, judge, verdict


def judged(kind: str, code: int, output: str) -> Check:
    check = Check("x", [], kind)
    judge(check, code, output)
    return check


class VerdictTests(unittest.TestCase):
    def test_unittest_output(self) -> None:
        ok = judged("unittest", 0, "Ran 5 tests in 0.1s\n\nOK\n")
        self.assertEqual((ok.status, ok.counts), ("ok", (5, 0)))
        partial = judged("unittest", 0, "test_a (x) ... skipped 'sandbox indisponible'\nRan 5 tests in 0.1s\n\nOK (skipped=2)\n")
        self.assertEqual((partial.status, partial.counts, partial.skipped), ("incomplet", (5, 2), ["sandbox indisponible"]))
        self.assertEqual(judged("unittest", 1, "Ran 5 tests in 0.1s\n\nFAILED (failures=1, skipped=2)\n").status, "échec")
        self.assertEqual(judged("unittest", 0, "Ran 0 tests in 0.0s\n\nOK\n").status, "échec")
        self.assertEqual(judged("unittest", 0, "").status, "échec")

    def test_node_output(self) -> None:
        self.assertEqual(judged("node", 0, "# tests 10\n# pass 10\n# skipped 0\n").status, "ok")
        partial = judged("node", 0, "ok 1 - lan # SKIP aucune interface\n# tests 10\n# skipped 1\n")
        self.assertEqual((partial.status, partial.skipped), ("incomplet", ["aucune interface"]))
        self.assertEqual(judged("node", 1, "# tests 10\n# skipped 0\n").status, "échec")

    def test_verdict_keeps_the_worst_result(self) -> None:
        ok, partial = judged("", 0, ""), judged("node", 0, "# tests 2\n# skipped 1\n")
        self.assertEqual(verdict([ok]), ("VALIDÉ", 0))
        self.assertEqual(verdict([ok, partial]), ("INCOMPLET", 2))
        self.assertEqual(verdict([partial, judged("", 1, ""), ok]), ("ÉCHEC", 1))
        self.assertEqual(verdict([]), ("ÉCHEC", 1))

    def test_every_test_file_is_run(self) -> None:
        names = {c.name for c in checks()}
        self.assertIn("tests Python : test_validate_script", names)
        self.assertIn("tests du serveur local", names)

    def test_optional_tools_run_only_when_installed(self) -> None:
        tools = {"lint Python (ruff)", "types Python (mypy)"}
        for found, expected in (("/usr/bin/tool", tools), (None, set())):
            with mock.patch("scripts.validate.shutil.which", return_value=found):
                self.assertEqual({c.name for c in checks()} & tools, expected)


if __name__ == "__main__":
    unittest.main()
