"""Phase UI 2: source → target correspondences observed while the real generator writes the target code
(engine/explain/mapping.py, contract translation-mapping 1.0.0). The translation itself must never change."""

from __future__ import annotations

import inspect
import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from engine.core import TranslationEngine
from engine.explain import mapping
from engine.explain.mapping import _generator_classes, _id_map, translation_mapping
from engine.translation import TranslationRequest
from languages.registry import create_default_registry

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = create_default_registry()

AREA = "def aire(l: float, h: float) -> float:\n    return l * h\n\nfor i in range(3):\n    if i > 1:\n        print(aire(i, 2.0))\n"
TWICE = "def deux(x: int) -> int:\n    x = x + 1\n    x = x + 1\n    return x\n"
REFUSED = "class Tache:\n    async def lancer(self) -> None:\n        pass\n"


def run(code: str, source: str = "python", target: str = "typescript", path: str = "demo.py") -> tuple[int, dict[str, Any]]:
    return translation_mapping(REGISTRY, TranslationRequest(source, target, path, code))


def lines_of(body: dict[str, Any], target: dict[str, int]) -> list[str]:
    code: str = body["translated_code"]
    return code.split("\n")[target["start_line"] - 1 : target["end_line"]]


class MappingTest(unittest.TestCase):
    def test_exact_correspondences_of_a_small_program(self) -> None:
        status, body = run(AREA)
        self.assertEqual((status, body["status"], body["contract"], body["version"]), (200, "available", "translation-mapping", "1.0.0"))
        by_kind = {(e["node_type"], e["source"]["start"]["line"]): e for e in body["entries"] if e["node_type"] in ("function", "statement")}
        function = by_kind[("function", 1)]
        self.assertEqual((function["state"], function["name"]), ("exact", "aire"))
        self.assertEqual(lines_of(body, function["targets"][0])[0], "export function aire(l: number, h: number): number {")
        ret = by_kind[("statement", 2)]
        self.assertEqual((ret["state"], ret["parent"]), ("exact", function["ir_id"]))
        self.assertEqual(lines_of(body, ret["targets"][0]), ["  return l * h;"])
        loop = by_kind[("statement", 4)]
        self.assertEqual(lines_of(body, loop["targets"][0])[0], "for (let i: number = 0; i < 3; i++) {")
        product = next(e for e in body["entries"] if e["node_type"] == "expression" and e["source"]["start"] == {"line": 2, "column": 12})
        target = product["targets"][0]
        self.assertEqual(lines_of(body, target)[0][target["start_column"] - 1 : target["end_column"] - 1], "l * h")

    def test_the_ids_are_those_of_the_translation(self) -> None:
        preview = TranslationEngine(REGISTRY).preview_translation(TranslationRequest("python", "typescript", "demo.py", AREA)).to_dict()
        ids = set()

        def walk(value: Any) -> None:
            if isinstance(value, dict):
                if isinstance(value.get("id"), str):
                    ids.add(value["id"])
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(preview["ir_module"])
        _, body = run(AREA)
        self.assertTrue(body["entries"])
        self.assertTrue(all(e["ir_id"] in ids for e in body["entries"]))
        self.assertEqual(body["translated_code"], preview["translated_code"])

    def test_ids_renumbered_by_a_second_analysis_are_paired_back(self) -> None:
        # The Java parser numbers its nodes with a counter that runs on within one process: the traced
        # analysis gets other ids, which must be brought back to those of the translation.
        java = "public class Calc {\n    static int carre(int x) {\n        return x * x;\n    }\n}\n"
        payload = json.dumps({"source_language": "java", "target_language": "python", "file_path": "Calc.java", "content": java})

        def cli(action: str) -> dict[str, Any]:
            done = subprocess.run([sys.executable, "-m", "engine.cli", action], input=payload, capture_output=True, text=True, cwd=ROOT, check=True)
            body: dict[str, Any] = json.loads(done.stdout)["body"]
            return body

        translated, body = cli("translate"), cli("translation_mapping")
        ids = json.dumps(translated["ir_module"])
        self.assertEqual(body["status"], "available", body["reason"])
        self.assertTrue(body["entries"])
        for entry in body["entries"]:
            self.assertIn(f'"{entry["ir_id"]}"', ids)
            if entry["parent"] is not None:
                self.assertIn(f'"{entry["parent"]}"', ids)

    def test_the_pairing_of_ids_refuses_two_different_irs(self) -> None:
        reference = {"id": "m_1", "functions": [{"id": "f_2", "name": "a"}]}
        self.assertEqual(_id_map(reference, {"id": "m_7", "functions": [{"id": "f_8", "name": "a"}]}), {"m_7": "m_1", "f_8": "f_2"})
        self.assertIsNone(_id_map(reference, {"id": "m_7", "functions": [{"id": "f_8", "name": "b"}]}))
        self.assertIsNone(_id_map(reference, {"id": "m_7", "functions": []}))

    def test_fragments_are_shown_only_when_pinned_to_one_place(self) -> None:
        for code in (AREA, TWICE):
            _, body = run(code)
            fragments = [e for e in body["entries"] if e["node_type"] in ("expression", "parameter")]
            self.assertTrue(all(e["state"] == "exact" and len(e["targets"]) == 1 for e in fragments))

    def test_targets_stay_inside_the_code_and_inside_their_parent(self) -> None:
        _, body = run(AREA)
        count = len(body["translated_code"].split("\n"))
        entries = {e["ir_id"]: e for e in body["entries"]}
        for entry in body["entries"]:
            for target in entry["targets"]:
                self.assertTrue(1 <= target["start_line"] <= target["end_line"] <= count, entry)
                parent = entries.get(entry["parent"] or "")
                if parent and parent["state"] == "exact":
                    outer = parent["targets"][0]
                    self.assertTrue(outer["start_line"] <= target["start_line"] and target["end_line"] <= outer["end_line"], entry)

    def test_identical_text_twice_is_never_pinned_to_one_place(self) -> None:
        _, body = run(TWICE)
        steps = [e for e in body["entries"] if e["node_type"] == "statement" and e["kind"] == "assignment"]
        self.assertEqual(len(steps), 2)
        for step in steps:
            # Both statements write "x = x + 1;": the place of each is unknown, only the enclosing function is.
            self.assertEqual(step["state"], "partial")
            self.assertEqual(lines_of(body, step["targets"][0])[0], "export function deux(x: number): number {")

    def test_no_target_code_no_correspondence(self) -> None:
        status, body = run(REFUSED)
        self.assertEqual((status, body["status"], body["entries"], body["translated_code"]), (200, "not_translated", [], None))
        self.assertEqual(body["translation_status"], "blocked")
        status, body = run("x = 1\n", "python", "kotlin")
        self.assertEqual((status, body["status"]), (501, "not_translated"))

    def test_a_different_traced_code_gives_no_correspondence(self) -> None:
        real = TranslationEngine.generate_module
        calls = {"n": 0}

        def second_differs(self: TranslationEngine, *args: Any, **kwargs: Any) -> Any:
            calls["n"] += 1
            code, diags = real(self, *args, **kwargs)
            return ((code or "") + "// autre\n" if calls["n"] == 2 else code), diags

        with mock.patch.object(TranslationEngine, "generate_module", second_differs):
            _, body = run(AREA)
        self.assertEqual((body["status"], body["entries"]), ("unavailable", []))
        self.assertIn("diffère", body["reason"])
        self.assertIsNotNone(body["translated_code"])

    def test_a_failing_trace_keeps_the_translation_and_restores_the_generators(self) -> None:
        before = {(cls, name): value for cls in _generator_classes() for name, value in vars(cls).items() if inspect.isfunction(value)}

        with mock.patch.object(mapping, "_entries", side_effect=RuntimeError("panne")):
            _, body = run(AREA)
        self.assertEqual((body["status"], body["entries"]), ("unavailable", []))
        self.assertIsNotNone(body["translated_code"])
        with mock.patch.object(mapping, "_text_of", side_effect=RuntimeError("panne")):
            _, body = run(AREA)
        self.assertEqual((body["status"], body["entries"]), ("unavailable", []))
        self.assertIn("RuntimeError", body["reason"])
        after = {(cls, name): value for cls in _generator_classes() for name, value in vars(cls).items() if inspect.isfunction(value)}
        self.assertEqual(before, after)

    def test_translations_are_unchanged_by_the_trace(self) -> None:
        engine = TranslationEngine(REGISTRY)
        request = TranslationRequest("python", "typescript", "demo.py", AREA)
        first = engine.preview_translation(request).to_dict()
        run(AREA)
        self.assertEqual(engine.preview_translation(request).to_dict(), first)

    def test_cli_and_schema(self) -> None:
        payload = json.dumps({"source_language": "python", "target_language": "typescript", "file_path": "demo.py", "content": AREA})
        out = subprocess.run([sys.executable, "-m", "engine.cli", "translation_mapping"], input=payload, capture_output=True, text=True, cwd=ROOT, check=True)
        reply = json.loads(out.stdout)
        self.assertEqual(reply["http_status"], 200)
        schema = json.loads((ROOT / "shared/schemas/translation-mapping.v1.0.0.schema.json").read_text(encoding="utf-8"))
        body = reply["body"]
        self.assertEqual(set(schema["required"]) - set(body), set())
        item = schema["properties"]["entries"]["items"]
        states = set(item["properties"]["state"]["enum"])
        types = set(item["properties"]["node_type"]["enum"])
        for entry in body["entries"]:
            self.assertEqual(set(item["required"]) - set(entry), set())
            self.assertIn(entry["state"], states)
            self.assertIn(entry["node_type"], types)
        endpoints = json.loads((ROOT / "shared/schemas/api.v1.schema.json").read_text(encoding="utf-8"))["properties"]["endpoints"]["default"]
        self.assertIn("POST /api/v1/translation/mapping", endpoints)


if __name__ == "__main__":
    unittest.main()
