"""Project management and strict path security validation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from backend.persistence import SQLiteDatabase
from engine.diagnostics.errors import PathSecurityError


def validate_relative_project_path(base_dir: str | Path, candidate: str) -> Path:
    """Resolve candidate path and strictly reject traversal outside base_dir."""
    if not candidate or "\x00" in candidate:
        raise PathSecurityError(candidate)
    if candidate.startswith(("/", "\\")) or (len(candidate) >= 2 and candidate[1] == ":"):
        raise PathSecurityError(candidate)

    normalized_parts = Path(candidate).parts
    if any(part == ".." for part in normalized_parts):
        raise PathSecurityError(candidate)

    root = Path(base_dir).resolve()
    resolved = (root / candidate).resolve()
    root_prefix = str(root) + os.sep
    if resolved != root and not str(resolved).startswith(root_prefix):
        raise PathSecurityError(candidate)
    return resolved


class ProjectService:
    """Handles local project metadata without duplicating raw source contents unnecessarily."""

    def __init__(self, db: SQLiteDatabase, allowed_workspace_root: str | Path) -> None:
        self._db = db
        self._allowed_root = Path(allowed_workspace_root).resolve()

    def create(
        self,
        *,
        name: str,
        root_path: str,
        source_language: str | None = None,
        target_language: str | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValueError("Project name must not be empty")
        validated_path = validate_relative_project_path(self._allowed_root, root_path)
        return self._db.create_project(
            name=cleaned_name,
            root_path=str(validated_path.relative_to(self._allowed_root)),
            source_language=source_language,
            target_language=target_language,
            description=description.strip(),
        )

    def list_all(self) -> list[dict[str, Any]]:
        return self._db.list_projects()

    def get(self, project_id: str) -> dict[str, Any] | None:
        return self._db.get_project(project_id)

    def delete(self, project_id: str) -> bool:
        return self._db.delete_project(project_id)
