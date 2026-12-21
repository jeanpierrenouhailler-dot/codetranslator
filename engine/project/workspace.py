"""On-disk state of one imported project, entirely inside the application's data folder."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import ProjectError

_ID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


class Workspace:
    """`source/` is the read-only snapshot, `target/` the latest complete result."""

    def __init__(self, root: Path, project_id: str) -> None:
        if not _ID.match(project_id):
            raise ProjectError("Identifiant de projet invalide.", code="PROJECT_NOT_FOUND")
        self.root = root.resolve()
        self.path = self.root / project_id
        self.source = self.path / "source"
        self.target = self.path / "target"
        self.exports = self.path / "exports"
        self._results = self.path / "results"
        self._cancel = self.path / "cancel"

    def require(self) -> Workspace:
        if not (self.path / "project.json").exists():
            raise ProjectError("Projet importé introuvable.", code="PROJECT_NOT_FOUND")
        return self

    def read(self, name: str) -> dict[str, Any] | None:
        try:
            data: dict[str, Any] = json.loads((self.path / f"{name}.json").read_text(encoding="utf-8"))
            return data
        except FileNotFoundError:
            return None
        except ValueError as exc:
            raise ProjectError(f"État du projet illisible : {name}.json", code="WORKSPACE_CORRUPT") from exc

    def write(self, name: str, data: dict[str, Any]) -> None:
        self._write_json(self.path / f"{name}.json", data)

    def remove(self, name: str) -> None:
        (self.path / f"{name}.json").unlink(missing_ok=True)

    @staticmethod
    def _write_json(path: Path, data: dict[str, Any]) -> None:
        """Write atomically: a reader or a crash never sees half a file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(temporary, path)

    # -- cancellation and resume -------------------------------------------------
    def request_cancel(self) -> None:
        self._cancel.touch()

    def clear_cancel(self) -> None:
        self._cancel.unlink(missing_ok=True)

    def cancel_requested(self) -> bool:
        return self._cancel.exists()

    def read_result(self, key: str) -> dict[str, Any] | None:
        try:
            data: dict[str, Any] = json.loads((self._results / f"{key}.json").read_text(encoding="utf-8"))
            return data
        except (FileNotFoundError, ValueError):
            return None

    def write_result(self, key: str, data: dict[str, Any]) -> None:
        self._write_json(self._results / f"{key}.json", data)

    def clear_results(self) -> None:
        shutil.rmtree(self._results, ignore_errors=True)

    # -- target tree ---------------------------------------------------------------
    def replace_target(self, texts: dict[str, str], copied: set[str]) -> None:
        """Build the new target aside, then swap it in."""
        staging = Path(tempfile.mkdtemp(dir=self.path, prefix=".target-"))
        for path, text in texts.items():
            destination = staging / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            with open(destination, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        for path in copied:
            destination = staging / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise ProjectError(f"Conflit de fichier cible : {path}", code="TARGET_PATH_COLLISION")
            shutil.copyfile(self.source / path, destination)
        shutil.rmtree(self.target, ignore_errors=True)
        staging.rename(self.target)
        self.target.chmod(0o755)
