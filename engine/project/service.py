"""Project actions exposed to the CLI bridge. Each action reads and writes one workspace."""

from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.core import TranslationEngine
from engine.diagnostics.errors import ProjectError
from languages.registry import TRANSLATION_PAIRS, create_default_registry
from sandbox import SandboxRunner, evaluate_backends, all_policies, select_runner

from .compare import compare_project, file_diff
from .elements import Supplement
from .exporter import check_destination, export_project, migration_report, source_integrity, zip_export
from .importer import ImportOptions, check_local_path, check_ref, download_github, import_folder, import_git, import_zip
from .model import ProjectModel, build_model
from .translator import TranslationCancelled, analysis_report, translate_project
from .workspace import Workspace

DEMO_ROOT = Path(__file__).resolve().parents[2] / "examples" / "projects"
_HTTP_STATUS = {
    "PROJECT_NOT_FOUND": 404, "FILE_NOT_FOUND": 404, "DESTINATION_EXISTS": 409, "NOT_TRANSLATED": 409,
    "SANDBOX_REFUSED": 503, "PROJECT_TOO_LARGE": 413, "PATH_SECURITY_ERROR": 400, "GITHUB_DOWNLOAD_ERROR": 502, "WORKSPACE_CORRUPT": 500,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProjectService:
    def __init__(self, workspace_root: str | Path, allowed_roots: list[str | Path] | None = None) -> None:
        self.root = Path(workspace_root).resolve()
        self.allowed_roots = [Path(r) for r in allowed_roots] if allowed_roots is not None else [Path.home()]
        self.engine = TranslationEngine(create_default_registry())

    # -- import ------------------------------------------------------------------
    def import_project(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace = Workspace(self.root, project_id)
        if workspace.path.exists():
            raise ProjectError("Ce projet est déjà importé.", code="DESTINATION_EXISTS")
        options = ImportOptions.from_dict(payload.get("options"))
        self.root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=self.root, prefix=".import-"))
        try:
            source = staging / "source"
            source.mkdir()
            kind = payload.get("kind")
            if kind == "demo":
                demos = {d["id"] for d in list_demos()}
                if payload.get("demo") not in demos:
                    raise ProjectError("Projet de démonstration inconnu.", code="PROJECT_NOT_FOUND")
                root = DEMO_ROOT / payload["demo"]
                result = import_folder(root, source, options)
            elif kind in ("local", "git"):
                root = check_local_path(str(payload.get("path") or ""), self.allowed_roots, self.root)
                if kind == "local":
                    result = import_folder(root, source, options)
                else:
                    result = import_git(root, source, options, check_ref(str(payload.get("ref") or "HEAD")))
            elif kind == "zip":
                name = str(payload.get("archive_name") or "archive.zip")
                result = import_zip(Path(payload["archive_path"]), source, options, {"type": "zip", "location": name})
            elif kind == "github":
                archive = staging / "download.zip"
                origin = download_github(
                    str(payload.get("url") or ""), archive, confirmed=payload.get("confirm_download") is True, ref=payload.get("ref") or None
                )
                result = import_zip(archive, source, options, origin)
                archive.unlink()
            else:
                raise ProjectError("Type d'import inconnu.", code="PROJECT_ERROR")
            project = {
                "id": project_id, "name": str(payload.get("name") or "").strip() or _default_name(result.origin),
                "imported_at": _now(), "target_language": payload.get("target_language") or None,
                "options": {"excluded_dirs": list(options.excluded_dirs), "max_file_bytes": options.max_file_bytes},
                **result.to_dict(),
            }
            model = self.build(source, project)
            project["source_language"], project["target_language"] = model.source_language, model.target_language
            analysis = analysis_report(model)
            Workspace._write_json(staging / "project.json", project)
            Workspace._write_json(staging / "analysis.json", analysis)
            staging.chmod(0o755)
            staging.rename(workspace.path)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return {"project": project, "analysis": analysis}

    def build(self, source: Path, project: dict[str, Any], supplements: dict[str, Supplement] | None = None) -> ProjectModel:
        records = [dict(f) for f in project["files"]]
        model = build_model(self.engine, source, records, project["target_language"], supplements)
        if not model.modules:
            raise ProjectError(
                f"Aucun fichier {model.source_language} à traduire vers {model.target_language}.", code="NO_SOURCE_FILES"
            )
        return model

    @staticmethod
    def supplements(workspace: Workspace, project: dict[str, Any]) -> dict[str, Supplement]:
        """Accepted supplements, for the current translation direction only."""
        stored = (workspace.read("supplements") or {}).get("items", {})
        return {
            path: Supplement(tuple(s["elements"]), s["code"], s["label"], s["details"])
            for path, s in stored.items() if s["target_language"] == project["target_language"]
        }

    def open(self, project_id: str) -> tuple[Workspace, dict[str, Any]]:
        workspace = Workspace(self.root, project_id).require()
        project = workspace.read("project")
        assert project is not None
        return workspace, project

    # -- analysis and translation ---------------------------------------------------
    def analyze(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Analyze the snapshot again, optionally for another target language."""
        workspace, project = self.open(project_id)
        if payload.get("target_language"):
            project["target_language"] = payload["target_language"]
        model = self.build(workspace.source, project, self.supplements(workspace, project))
        changed = project["source_language"] != model.source_language
        project["source_language"], project["target_language"] = model.source_language, model.target_language
        analysis = analysis_report(model)
        workspace.write("project", project)
        workspace.write("analysis", analysis)
        if changed:  # the previous result concerns the other direction
            for name in ("translation", "progress", "validation", "validation_progress"):
                workspace.remove(name)
            shutil.rmtree(workspace.target, ignore_errors=True)
        return {"project": project, "analysis": analysis}

    def translate(self, project_id: str, payload: dict[str, Any], on_progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        workspace, project = self.open(project_id)
        started = _now()

        def report(state: str, **values: Any) -> None:
            workspace.write("progress", {"state": state, "started_at": started, "updated_at": _now(), **values})

        last: dict[str, Any] = {}

        def progress(values: dict[str, Any]) -> None:
            last.update(values)
            report("running", **values)
            if on_progress:
                on_progress(values)

        # A cancel request sent while this process starts must be honoured, so the
        # flag is cleared at the end of a run, never at the beginning.
        report("running", stage="analysis", done=0, total=0, current=None)
        try:
            model = self.build(workspace.source, project, self.supplements(workspace, project))
            translation = translate_project(
                model, workspace, name=project["name"], resume=payload.get("resume") is True,
                should_cancel=workspace.cancel_requested, on_progress=progress,
            )
        except TranslationCancelled:
            report("cancelled", **last)
            return {"state": "cancelled", **last}
        except Exception as exc:
            report("error", **{**last, "error": str(exc)})
            raise
        finally:
            workspace.clear_cancel()
        translation["finished_at"] = _now()
        for stale in ("validation", "validation_progress"):  # they describe the previous translation
            workspace.remove(stale)
        workspace.write("translation", translation)
        report("finished", **{**last, "done": last.get("total", 0), "current": None})
        return {"state": "finished", "status": translation["status"], "counts": translation["counts"]}

    def cancel(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _ = self.open(project_id)
        workspace.request_cancel()
        return {"state": "cancelling"}

    def _translated(self, project_id: str) -> tuple[Workspace, dict[str, Any], dict[str, Any], dict[str, Any]]:
        workspace, project = self.open(project_id)
        analysis, translation = workspace.read("analysis"), workspace.read("translation")
        if analysis is None or translation is None:
            raise ProjectError("Ce projet n'a pas encore été traduit.", code="NOT_TRANSLATED")
        return workspace, project, analysis, translation

    # -- sandboxed validation -----------------------------------------------------------
    def validate(self, project_id: str, payload: dict[str, Any], runner: SandboxRunner | None = None) -> dict[str, Any]:
        """Execute the source and the target in the sandbox, after an explicit confirmation."""
        from engine.conformance import ValidationCancelled, validate_translation  # it depends on this package

        if payload.get("confirm_execution") is not True:
            raise ProjectError("L'exécution du code importé doit être confirmée explicitement.", code="EXECUTION_NOT_CONFIRMED")
        workspace, project, _, translation = self._translated(project_id)
        started = _now()
        count = 0

        def progress(label: str) -> None:
            nonlocal count
            count += 1
            workspace.write("validation_progress", {"state": "running", "started_at": started, "updated_at": _now(), "step": count, "current": label})

        def finish(state: str, error: str | None = None) -> None:
            workspace.write("validation_progress", {"state": state, "started_at": started, "updated_at": _now(), "step": count, "error": error})

        progress("Préparation")
        try:
            model = self.build(workspace.source, project, self.supplements(workspace, project))
            report = validate_translation(
                model, translation, workspace.source, workspace.target, name=project["name"], runner=runner or select_runner(),
                user_cases=payload.get("cases"), should_cancel=workspace.cancel_requested, on_progress=progress,
            )
        except ValidationCancelled:
            finish("cancelled")
            return {"state": "cancelled"}
        except Exception as exc:
            finish("error", str(exc))
            raise
        finally:
            workspace.clear_cancel()
        report["translation_finished_at"] = translation.get("finished_at")
        workspace.write("validation", report)
        finish("finished")
        return {"state": "finished", "verdict": report["verdict"], "message": report["message"]}

    def validation(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _ = self.open(project_id)
        report = workspace.read("validation")
        markdown = None
        if report:
            from engine.conformance.report import conformance_markdown

            markdown = conformance_markdown(report)
        return {"report": report, "markdown": markdown, "progress": workspace.read("validation_progress")}

    # -- reading ---------------------------------------------------------------------
    def overview(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, project = self.open(project_id)
        translation = workspace.read("translation")
        if translation:
            translation.pop("ir_project", None)
        return {
            "project": {k: v for k, v in project.items() if k != "files"},
            "analysis": workspace.read("analysis"), "translation": translation,
            "progress": workspace.read("progress"), "last_export": workspace.read("last_export"),
        }

    def compare(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _, analysis, translation = self._translated(project_id)
        return compare_project(self.engine, workspace, analysis, translation)

    def diff(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _, _, translation = self._translated(project_id)
        return file_diff(workspace, translation, str(payload.get("path") or ""))

    def report(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, project, analysis, translation = self._translated(project_id)
        return {"markdown": migration_report(project, analysis, translation, source_integrity(workspace, project))}

    # -- export ------------------------------------------------------------------------
    def export(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace, project, analysis, translation = self._translated(project_id)
        raw = str(payload.get("destination") or "").strip()
        destination = check_destination(raw, self.allowed_roots, project, workspace) if raw else None
        reports = {}
        conformance = workspace.read("validation")
        if conformance:
            from engine.conformance.report import conformance_markdown

            reports = {
                "conformance.md": conformance_markdown(conformance),
                "conformance.json": json.dumps({k: v for k, v in conformance.items() if k != "logs"}, indent=2, ensure_ascii=False) + "\n",
            }
        result = export_project(workspace, project, analysis, translation, destination, reports)
        archive = workspace.path / "export.zip"
        zip_export(Path(result["path"]), archive)
        result["archive"] = str(archive)
        workspace.write("last_export", result)
        return result


def _default_name(origin: dict[str, Any]) -> str:
    return Path(str(origin["location"]).rstrip("/")).stem or "projet"


def list_demos() -> list[dict[str, str]]:
    demos = []
    for folder in sorted(DEMO_ROOT.iterdir()) if DEMO_ROOT.is_dir() else []:
        readme = folder / "README.md"
        if readme.is_file():
            lines = [line.strip() for line in readme.read_text(encoding="utf-8").splitlines() if line.strip()]
            demos.append({"id": folder.name, "title": lines[0].lstrip("# "), "description": lines[1] if len(lines) > 1 else ""})
    return demos


_ACTIONS = {
    "project_import": "import_project", "project_analyze": "analyze", "project_translate": "translate",
    "project_cancel": "cancel", "project_overview": "overview", "project_compare": "compare",
    "project_validate": "validate", "project_validation": "validation", "project_diff": "diff", "project_report": "report", "project_export": "export",
}


def sandbox_status() -> dict[str, Any]:
    runner = select_runner()
    return {
        "available": runner.is_isolation_available,
        "backends": [b.to_dict() for b in evaluate_backends(runner)],
        "policies": [p.to_dict() for p in all_policies()],
        "platforms": [
            {"name": "Linux x86-64", "supported": True, "note": "Bubblewrap, systemd utilisateur et cgroup v2 requis. Seule plateforme testée."},
            {"name": "Linux, autres architectures", "supported": False, "note": "Exécution refusée : filtre seccomp non écrit."},
            {"name": "macOS et Windows", "supported": False, "note": "Exécution refusée : aucun backend implémenté."},
        ],
    }


def validate_snippet(payload: dict[str, Any]) -> dict[str, Any]:
    """Translate and validate one file through a temporary project, removed afterwards."""
    source, target = payload.get("source_language"), payload.get("target_language")
    if (source, target) not in TRANSLATION_PAIRS:
        raise ProjectError("Langages non pris en charge.", code="PROJECT_ERROR")
    with tempfile.TemporaryDirectory(prefix="ct-snippet-") as folder:
        root = Path(folder).resolve()
        (root / "input").mkdir()
        name = {"python": "main.py", "javascript": "main.js", "c": "main.c", "cpp": "main.cpp", "ruby": "main.rb", "perl": "main.pl", "php": "main.php", "r": "main.R", "matlab": "main.m", "java": "Main.java", "csharp": "Program.cs"}.get(str(source), "main.ts")
        (root / "input" / name).write_text(str(payload.get("content") or ""), encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(root / "input"), "name": name, "target_language": target})
        outcome = service.translate(project_id, {})
        if outcome["status"] != "completed":
            raise ProjectError("Le fichier n'est pas traduit entièrement : corrigez d'abord les diagnostics.", code="NOT_TRANSLATED")
        service.validate(project_id, payload)
        return service.validation(project_id, {})


def dispatch_project(action: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if action == "project_demos":
        return 200, {"demos": list_demos()}
    if action == "project_sandbox":
        return 200, sandbox_status()
    if action not in _ACTIONS and action != "project_snippet":
        return 400, {"error": f"Action projet inconnue : {action}"}
    try:
        if action == "project_snippet":
            return 200, validate_snippet(payload)
        service = ProjectService(payload["workspace_root"], payload.get("allowed_roots"))
        return 200, getattr(service, _ACTIONS[action])(str(payload.get("project_id") or ""), payload)
    except ProjectError as exc:
        return _HTTP_STATUS.get(exc.code, 422), {"error": exc.message, "code": exc.code}
