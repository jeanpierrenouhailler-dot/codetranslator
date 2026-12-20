"""FastAPI v1 application factory exposing /api/v1 endpoints with OpenAPI schemas."""

import os
from pathlib import Path
from typing import Any

from backend.application import ApplicationService
from engine.diagnostics.errors import PathSecurityError

API_PREFIX = "/api/v1"


def create_app(
    db_path: str | Path | None = None,
    workspace_root: str | Path | None = None,
) -> Any:
    """Create and configure the FastAPI application instance."""
    from fastapi import FastAPI, HTTPException, status
    from fastapi.middleware.trustedhost import TrustedHostMiddleware
    from pydantic import BaseModel, Field

    resolved_db = Path(db_path or os.getenv("CODETRANSLATOR_DB_PATH", "data/codetranslator.sqlite"))
    resolved_ws = Path(workspace_root or os.getenv("CODETRANSLATOR_WORKSPACE", "data/workspaces"))
    resolved_ws.mkdir(parents=True, exist_ok=True)
    service = ApplicationService(resolved_db, resolved_ws)

    class ProjectCreatePayload(BaseModel):
        name: str = Field(..., min_length=1, max_length=120)
        root_path: str = Field(..., min_length=1, max_length=500)
        source_language: str | None = None
        target_language: str | None = None
        description: str = Field(default="", max_length=1000)

    class AnalyzePayload(BaseModel):
        source_language: str = Field(..., min_length=1)
        file_path: str = Field(default="untitled", max_length=500)
        content: str = Field(default="", max_length=500_000)
        include_semantics: bool = True

    class TranslationPreviewPayload(BaseModel):
        source_language: str = Field(..., min_length=1)
        target_language: str = Field(..., min_length=1)
        file_path: str = Field(default="untitled", max_length=500)
        content: str = Field(default="", max_length=500_000)
        use_ai: bool = False
        project_id: str | None = None

    app = FastAPI(
        title="CodeTranslator API",
        version="0.1.0",
        description="API locale-first Phase 0 pour CodeTranslator (aucune traduction factice).",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
    )
    # This reference has no authentication: it only answers to local names (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get(f"{API_PREFIX}/health", tags=["system"])
    def get_health() -> dict[str, Any]:
        return service.health()

    @app.get(f"{API_PREFIX}/languages", tags=["languages"])
    def list_languages() -> dict[str, Any]:
        return {"languages": [a.to_dict() for a in service.registry.list_adapters()]}

    @app.get(f"{API_PREFIX}/languages/compatibility", tags=["languages"])
    def get_compatibility() -> dict[str, Any]:
        return {"matrix": service.registry.compatibility_matrix(with_verification=True).to_list()}

    @app.post(f"{API_PREFIX}/projects", status_code=status.HTTP_201_CREATED, tags=["projects"])
    def create_project(payload: ProjectCreatePayload) -> dict[str, Any]:
        try:
            return service.projects.create(**payload.model_dump())
        except PathSecurityError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get(f"{API_PREFIX}/projects", tags=["projects"])
    def list_projects() -> dict[str, Any]:
        return {"projects": service.projects.list_all()}

    @app.get(f"{API_PREFIX}/projects/{{project_id}}", tags=["projects"])
    def get_project(project_id: str) -> dict[str, Any]:
        project = service.projects.get(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    @app.delete(f"{API_PREFIX}/projects/{{project_id}}", tags=["projects"])
    def delete_project(project_id: str) -> dict[str, Any]:
        if not service.projects.delete(project_id):
            raise HTTPException(status_code=404, detail="Project not found")
        return {"deleted": True, "id": project_id}

    @app.get(f"{API_PREFIX}/translation/capabilities", tags=["translation"])
    def get_capabilities() -> dict[str, Any]:
        return service.engine.get_capabilities().to_dict()

    @app.post(f"{API_PREFIX}/translation/analyze", tags=["translation"])
    def analyze_code(payload: AnalyzePayload) -> dict[str, Any]:
        return service.analyze(payload.model_dump())

    @app.post(f"{API_PREFIX}/translation/preview", tags=["translation"])
    def preview_translation(payload: TranslationPreviewPayload) -> dict[str, Any]:
        return service.preview_translation(payload.model_dump())

    return app
