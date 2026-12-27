"""Single-source-of-truth CLI bridge for the Python TranslationEngine.

Invoked by the local Express gateway (`server.ts`) via `python3 -m engine.cli <action>`
using JSON on stdin/stdout so all parsing, IR, generation, validation, capabilities,
and compatibility logic lives in exactly ONE place (Python).
"""

from __future__ import annotations

import json
import signal
import sys
from typing import Any

from engine.analysis import AnalysisRequest
from engine.core import TranslationEngine
from engine.ir.schema import CURRENT_IR_VERSION
from engine.ir.serialization import migrate_ir_dict
from engine.ir.validation import validate_module_dict
from engine.project.service import dispatch_project
from engine.translation import TranslationRequest
from languages.registry import create_default_registry


def _dispatch(action: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if action.startswith("project_"):
        return dispatch_project(action, payload)
    registry = create_default_registry()
    engine = TranslationEngine(registry)

    if action == "capabilities":
        return 200, engine.get_capabilities().to_dict()

    if action == "languages":
        return 200, {
            "languages": [a.to_dict() for a in registry.list_adapters()],
            "note": "Seul le sous-ensemble documenté (Python ↔ TypeScript, fichiers isolés et projets) est actif. Aucun langage n'est déclaré universellement conforme.",
        }

    if action == "compatibility":
        return 200, {"matrix": registry.compatibility_matrix(with_verification=True).to_list()}

    if action == "analyze":
        req = AnalysisRequest(
            source_language=str(payload.get("source_language", "")),
            file_path=str(payload.get("file_path", "untitled")),
            content=str(payload.get("content", "")),
            include_semantics=bool(payload.get("include_semantics", True)),
        )
        res = engine.analyze(req)
        code = 200 if res.status in ("completed", "experimental") else (501 if res.status == "unavailable" else 422)
        return code, res.to_dict()

    if action == "translate":
        request = TranslationRequest(
            source_language=str(payload.get("source_language", "")),
            target_language=str(payload.get("target_language", "")),
            file_path=str(payload.get("file_path", "untitled")),
            content=str(payload.get("content", "")),
            use_ai=False,
        )
        preview = engine.preview_translation(request)
        if preview.status == "unavailable":
            code = 501
        elif preview.status in ("blocked", "error"):
            code = 422
        else:
            code = 200
        return code, preview.to_dict()

    if action == "translation_mapping":
        from engine.explain import translation_mapping

        return translation_mapping(
            registry,
            TranslationRequest(
                source_language=str(payload.get("source_language", "")),
                target_language=str(payload.get("target_language", "")),
                file_path=str(payload.get("file_path", "untitled")),
                content=str(payload.get("content", "")),
                use_ai=False,
            ),
        )

    if action == "validate_ir":
        doc = payload.get("document", payload)
        if not isinstance(doc, dict):
            return 422, {
                "schema_version": CURRENT_IR_VERSION,
                "valid": False,
                "diagnostics": [
                    {
                        "code": "IR_ROOT_NOT_OBJECT",
                        "severity": "error",
                        "source": "ir",
                        "message": "La racine du document IR doit être un objet JSON.",
                    }
                ],
                "summary": {
                    "dependencies": 0,
                    "imports": 0,
                    "types": 0,
                    "constants": 0,
                    "variables": 0,
                    "functions": 0,
                    "classes": 0,
                },
            }
        migrated_from: str | None = None
        if doc.get("schema_version") in ("0.1.0", "0.2.0"):
            migrated_from = str(doc["schema_version"])
            doc = migrate_ir_dict(doc, CURRENT_IR_VERSION)
        try:
            bag = validate_module_dict(doc)
        except Exception as exc:
            return 422, {
                "schema_version": CURRENT_IR_VERSION,
                "valid": False,
                "diagnostics": [
                    {
                        "code": "IR_VALIDATION_ERROR",
                        "severity": "error",
                        "source": "ir",
                        "message": str(exc),
                    }
                ],
                "summary": {
                    "dependencies": 0,
                    "imports": 0,
                    "types": 0,
                    "constants": 0,
                    "variables": 0,
                    "functions": 0,
                    "classes": 0,
                },
            }
        summary = {
            "dependencies": len(doc.get("dependencies", [])) if isinstance(doc.get("dependencies"), list) else 0,
            "imports": len(doc.get("imports", [])) if isinstance(doc.get("imports"), list) else 0,
            "types": len(doc.get("types", [])) if isinstance(doc.get("types"), list) else 0,
            "constants": len(doc.get("constants", [])) if isinstance(doc.get("constants"), list) else 0,
            "variables": len(doc.get("variables", [])) if isinstance(doc.get("variables"), list) else 0,
            "functions": len(doc.get("functions", [])) if isinstance(doc.get("functions"), list) else 0,
            "classes": len(doc.get("classes", [])) if isinstance(doc.get("classes"), list) else 0,
        }
        valid = not bag.has_errors
        out: dict[str, Any] = {
            "schema_version": CURRENT_IR_VERSION,
            "valid": valid,
            "diagnostics": bag.to_list(),
            "summary": summary,
        }
        if migrated_from:
            out["migrated_from"] = migrated_from
        return (200 if valid else 422), out

    return 400, {"error": f"Action moteur inconnue : {action}"}


def main() -> int:
    # A stop request must unwind normally, so that temporary copies are removed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if len(sys.argv) < 2:
        sys.stdout.write(json.dumps({"http_status": 400, "body": {"error": "Action manquante"}}))
        return 1
    action = sys.argv[1]
    raw = sys.stdin.read().strip()
    payload: dict[str, Any] = {}
    if raw:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                payload = loaded
        except json.JSONDecodeError as exc:
            sys.stdout.write(
                json.dumps({"http_status": 400, "body": {"error": f"JSON invalide : {exc}"}})
            )
            return 0
    status_code, body = _dispatch(action, payload)
    sys.stdout.write(json.dumps({"http_status": status_code, "body": body}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
