"""JSON bridge for the assistance, kept apart from `engine.cli`: the engine never loads `ai`."""

from __future__ import annotations

import json
import signal
import sys
from typing import Any

from ai.orchestration import AIOrchestrator
from ai.pipeline import AIService
from ai.providers import create_provider
from engine.diagnostics.errors import AIProviderError, ProjectError
from engine.project.service import ProjectService

ACTIONS = {
    "ai_overview": "overview", "ai_prepare": "prepare", "ai_run": "run", "ai_accept": "accept", "ai_refuse": "refuse",
    "ai_rollback": "rollback", "ai_clear": "clear_history", "ai_record": "record",
}
_STATUS = {
    "AI_DISABLED": 409, "AI_INVALID_STATE": 409, "AI_DIFFERENCES_NOT_CONFIRMED": 409, "AI_REQUEST_NOT_FOUND": 404, "PROJECT_NOT_FOUND": 404,
    "AI_REMOTE_FORBIDDEN": 403, "AI_REMOTE_NOT_CONFIRMED": 403, "AI_UNAVAILABLE": 503, "AI_TIMEOUT": 504, "WORKSPACE_CORRUPT": 500,
}


def status(settings: dict[str, Any]) -> dict[str, Any]:
    """State of every provider. With the assistance off, nothing is contacted, not even locally."""
    if settings.get("ai_enabled") is not True:
        return {"enabled": False, "selected": "disabled", "ready": False, "reason": "L'assistance IA est désactivée.", "destination": None, "providers": []}
    selected = str(settings.get("ai_provider"))
    providers = []
    for name in ("ollama", "compatible"):
        mine = name == selected
        providers.append(create_provider(name, (settings.get("ai_endpoint") or None) if mine else None, (settings.get("ai_model") or None) if mine else None).status().to_dict())
    current = next((p for p in providers if p["provider_id"] == selected), None)
    result = {"enabled": True, "selected": selected, "ready": False, "reason": "Choisissez un fournisseur.", "destination": None, "providers": providers}
    if current:
        result.update(ready=current["available"], reason=current["reason"])
        if current["available"]:
            try:
                remote, host = AIOrchestrator.from_settings(settings).destination()
                result["destination"] = {"remote": remote, "host": host}
            except AIProviderError as exc:
                result.update(ready=False, reason=str(exc))
    return result


def dispatch(action: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    settings = payload.get("settings") or {}
    if action == "ai_status":
        return 200, status(settings)
    if action not in ACTIONS:
        return 400, {"error": f"Action IA inconnue : {action}"}
    try:
        projects = ProjectService(payload["workspace_root"], payload.get("allowed_roots"))
        service = AIService(projects, AIOrchestrator.from_settings(settings))
        return 200, getattr(service, ACTIONS[action])(str(payload.get("project_id") or ""), payload)
    except (AIProviderError, ProjectError) as exc:
        return _STATUS.get(exc.code, 422), {"error": exc.message, "code": exc.code}


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # unwind: save the state, close the connection
    code, body = dispatch(sys.argv[1] if len(sys.argv) > 1 else "", json.loads(sys.stdin.read() or "{}"))
    sys.stdout.write(json.dumps({"http_status": code, "body": body}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
