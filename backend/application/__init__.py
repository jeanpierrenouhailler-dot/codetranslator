"""Application service layer coordinating engine, persistence, AI, and sandbox."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai.orchestration import AIOrchestrator
from backend.persistence import SQLiteDatabase
from backend.projects import ProjectService
from engine.analysis import AnalysisRequest
from engine.core import ENGINE_VERSION, TranslationEngine
from engine.ir.schema import CURRENT_IR_VERSION
from engine.translation import TranslationRequest
from languages.registry import create_default_registry
from sandbox import UnimplementedSandboxRunner


class ApplicationService:
    """High-level facade invoked by the FastAPI API layer."""

    def __init__(self, db_path: str | Path, workspace_root: str | Path) -> None:
        self.db = SQLiteDatabase(db_path)
        self.registry = create_default_registry()
        self.engine = TranslationEngine(self.registry)
        self.projects = ProjectService(self.db, workspace_root)
        self.ai = AIOrchestrator()
        self.sandbox = UnimplementedSandboxRunner()

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "codetranslator-api",
            "engine_version": ENGINE_VERSION,
            "ir_schema_version": CURRENT_IR_VERSION,
            "ai_enabled": self.ai.is_enabled,
            "sandbox_isolation_available": self.sandbox.is_isolation_available,
            "phase": "0",
        }

    def analyze(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = AnalysisRequest(
            source_language=str(payload["source_language"]),
            file_path=str(payload.get("file_path", "untitled")),
            content=str(payload.get("content", "")),
            include_semantics=bool(payload.get("include_semantics", True)),
        )
        result = self.engine.analyze(req)
        return result.to_dict()

    def preview_translation(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = TranslationRequest(
            source_language=str(payload["source_language"]),
            target_language=str(payload["target_language"]),
            file_path=str(payload.get("file_path", "untitled")),
            content=str(payload.get("content", "")),
            use_ai=bool(payload.get("use_ai", False)),
        )
        result = self.engine.preview_translation(req)
        self.db.record_job(
            project_id=payload.get("project_id"),
            source_language=req.source_language,
            target_language=req.target_language,
            file_path=req.file_path,
            status=result.status,
            ai_enabled=False,
            error_message=None if result.status != "error" else result.message,
        )
        return result.to_dict()
