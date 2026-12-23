"""Assistance pipeline: prepare a request, ask, verify, then let the user decide.

Nothing here changes a translation without `accept`, and `rollback` undoes it.
Each request is one JSON record in the project's own folder.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from typing import Any

from ai.contract import ContractError, parse_answer, schema_for
from ai.orchestration import AIOrchestrator
from ai.safety import add_exports, outline_of
from engine.diagnostics.errors import AIProviderError, ProjectError
from engine.project.elements import Supplement, split_elements
from engine.project.service import ProjectService
from engine.project.translator import TranslationCancelled
from engine.project.workspace import Workspace
from sandbox import SandboxRunner, select_runner

from .context import build_context, source_code
from .targets import Isolation, isolate
from .verify import REQUIRED, check_in_project, check_static, level_of, new_checks, recommended_cases, weak_points

KINDS = ("translate", "fix", "explain")
# The contract, the safety checks and the prompts are written and tested for these directions only.
AI_PAIRS = (("python", "typescript"), ("typescript", "python"))
_ID = re.compile(r"^[0-9a-f]{32}$")
_OPEN = ("prepared", "proposed")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class AIService:
    def __init__(self, projects: ProjectService, orchestrator: AIOrchestrator, runner: SandboxRunner | None = None) -> None:
        self.projects, self.orchestrator, self._runner = projects, orchestrator, runner

    # -- records -----------------------------------------------------------------------
    @staticmethod
    def _load(workspace: Workspace, record_id: Any) -> dict[str, Any]:
        record = workspace.read(f"ai/{record_id}") if isinstance(record_id, str) and _ID.match(record_id) else None
        if record is None:
            raise ProjectError("Demande IA introuvable.", code="AI_REQUEST_NOT_FOUND")
        return record

    @staticmethod
    def _save(workspace: Workspace, record: dict[str, Any]) -> None:
        record["updated_at"] = _now()
        workspace.write(f"ai/{record['id']}", record)

    @staticmethod
    def _records(workspace: Workspace) -> list[dict[str, Any]]:
        folder = workspace.path / "ai"
        found = [workspace.read(f"ai/{p.stem}") for p in folder.glob("*.json") if _ID.match(p.stem)] if folder.is_dir() else []
        return sorted((r for r in found if r), key=lambda r: r["created_at"], reverse=True)

    @staticmethod
    def _journal(workspace: Workspace, record: dict[str, Any], event: str) -> None:
        """Which service was used, when, and whether data left. Never any code."""
        journal = workspace.read("ai_journal") or {"items": []}
        trace = record.get("trace") or {}
        journal["items"].append({
            "at": _now(), "event": event, "request_id": record["id"], "kind": record["kind"], "path": record["path"],
            "provider": record["destination"]["provider"], "model": record["destination"]["model"], "remote": record["destination"]["remote"],
            "host": record["destination"]["host"], "input_tokens": trace.get("input_tokens"), "output_tokens": trace.get("output_tokens"),
        })
        journal["items"] = journal["items"][-1000:]
        workspace.write("ai_journal", journal)

    def _forget(self, workspace: Workspace, keep: str | None = None) -> None:
        """Without history, only what is in use stays."""
        if self.orchestrator.config.history_enabled:
            return
        for record in self._records(workspace):
            if record["id"] == keep:
                continue
            if record["state"] == "accepted":
                for private in ("system", "prompt", "answer_text"):
                    record.pop(private, None)
                self._save(workspace, record)
            else:
                (workspace.path / "ai" / f"{record['id']}.json").unlink(missing_ok=True)

    # -- reading -------------------------------------------------------------------------
    @staticmethod
    def _applicable(project: dict[str, Any]) -> bool:
        return (project.get("source_language"), project["target_language"]) in AI_PAIRS

    def overview(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        workspace, project = self.projects.open(project_id)
        translation = workspace.read("translation") or {"files": []}
        report = workspace.read("validation") or {"behaviour": {"functions": []}}
        differing: dict[str, list[str]] = {}
        for item in report["behaviour"]["functions"]:
            if item["outcome"] == "different" and item["function"] not in differing.setdefault(item["path"], []):
                differing[item["path"]].append(item["function"])
        targets = []
        for file in translation["files"]:
            problems = [d["message"] for d in file["diagnostics"] if d["severity"] in ("error", "fatal")]
            if file["status"] in ("blocked", "invalid"):
                targets.append({"path": file["path"], "kind": "translate" if file["status"] == "blocked" else "fix", "messages": problems[:10]})
            elif differing.get(file["path"]):
                targets.append({
                    "path": file["path"], "kind": "fix", "messages": [f"Comportement différent en sandbox : {', '.join(differing[file['path']])}."],
                })
        accepted = [
            {"path": p, "elements": s["elements"], **s["details"]} for p, s in (workspace.read("supplements") or {"items": {}})["items"].items()
            if s["target_language"] == project["target_language"]
        ]
        return {
            "targets": targets if self._applicable(project) else [], "accepted": accepted,
            "available": self._applicable(project), "records": [_public(r) for r in self._records(workspace)],
            "journal": list(reversed((workspace.read("ai_journal") or {"items": []})["items"]))[:200],
        }

    # -- steps 1 to 4 -----------------------------------------------------------------------
    def prepare(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Build the request and return it, exactly as it would be sent. Nothing is sent."""
        kind, path = payload.get("kind"), payload.get("path")
        if kind not in KINDS or not isinstance(path, str):
            raise ProjectError("Demande IA invalide.", code="AI_INVALID_REQUEST")
        remote, host = self.orchestrator.destination()
        workspace, project = self.projects.open(project_id)
        if not self._applicable(project):
            raise ProjectError(
                f"L'assistance IA n'existe pas encore pour {project.get('source_language')} → {project['target_language']} : "
                "seuls Python → TypeScript et TypeScript → Python sont pris en charge.",
                code="AI_NOT_APPLICABLE",
            )
        translation = workspace.read("translation")
        item = next((f for f in (translation or {"files": []})["files"] if f["path"] == path), None)
        if item is None:
            raise ProjectError("Traduisez d'abord le projet.", code="NOT_TRANSLATED")
        base = self._load(workspace, payload["based_on"]) if payload.get("based_on") else None
        if base and base["path"] != path:
            raise ProjectError("Demande IA invalide.", code="AI_INVALID_REQUEST")

        isolation, extra = self._subject(workspace, project, item, base, kind)
        record_id = uuid.uuid4().hex
        assert isolation.model is not None
        source, target = isolation.model.source_language, isolation.model.target_language
        context = build_context(kind, record_id, isolation, extra)
        contract = "explanation" if kind == "explain" else "proposal"
        schema = schema_for(contract, {
            "request_id": record_id, "source_language": source, "target_language": target, "source_elements": isolation.names,
        })
        destination = {
            "provider": self.orchestrator.provider.provider_id, "model": self.orchestrator.config.model_name, "remote": remote, "host": host,
        }
        record = {
            "id": record_id, "kind": kind, "path": path, "created_at": _now(), "state": "prepared", "based_on": base["id"] if base else None,
            "source_language": source, "target_language": target, "elements": isolation.to_dict()["elements"],
            "destination": destination, "system": context.system, "prompt": context.prompt, "schema": schema,
            "digest": _digest(destination, context.system, context.prompt, schema),
            "removed_secrets": context.removed, "warnings": context.warnings,
            "source_code": source_code(isolation), "level": "unverified",
        }
        self._forget(workspace)
        self._save(workspace, record)
        return _public(record, full=True)

    def _subject(
        self, workspace: Workspace, project: dict[str, Any], item: dict[str, Any], base: dict[str, Any] | None, kind: str
    ) -> tuple[Isolation, dict[str, Any]]:
        accepted = self.projects.supplements(workspace, project)
        path = item["path"]
        current = accepted.get(path)
        initial: list[str] = list(current.elements) if current else []
        extra: dict[str, Any] = {}
        if base:
            initial = [e["name"] for e in base["elements"]]
            if base.get("proposal"):
                extra["previous_attempt"] = {
                    "code": base["proposal"]["code"],
                    "problems": [m for c in base["checks"].values() if c["status"] == "failed" for m in c["messages"]][:20],
                    "differences": base.get("differences", [])[:8],
                }
            elif base.get("error"):
                extra["previous_attempt"] = {"problems": [base["error"]]}
        elif item["status"] == "invalid":
            initial += self._invalid_elements(workspace, project, item)
            extra["compiler_messages"] = [d["message"] for d in item["diagnostics"] if d["severity"] == "error"][:20]
        else:
            report = workspace.read("validation") or {"behaviour": {"functions": []}}
            wrong = [f for f in report["behaviour"]["functions"] if f["path"] == path and f["outcome"] == "different"]
            initial += [f["function"] for f in wrong]
            if wrong:
                extra["observed_differences"] = [
                    {"function": f["function"], "args": f["args"], "source": f["source"], "target": f["target"]} for f in wrong[:8]
                ]
        if current and not base:
            extra["current_code"] = current.code
        isolation = isolate(lambda s: self.projects.build(workspace.source, project, s), accepted, path, tuple(dict.fromkeys(initial)))
        if isolation.reason and (kind != "explain" or not isolation.elements):
            if kind != "explain" or not isolation.diagnostics or isolation.model is None:
                raise ProjectError(f"L'IA ne peut pas aider ici. {isolation.reason}", code="AI_NOT_APPLICABLE")
        return isolation, extra

    def _invalid_elements(self, workspace: Workspace, project: dict[str, Any], item: dict[str, Any]) -> list[str]:
        """Map compiler errors, which concern the generated code, to the source elements."""
        code, language = item.get("rejected_code") or "", project["target_language"]
        elements = split_elements(language, code, outline_of(language, code))
        lines = [(d.get("location") or {}).get("start", {}).get("line") for d in item["diagnostics"] if d["severity"] == "error"]
        lines += [int(m[1]) for d in item["diagnostics"] if (m := re.match(r"Ligne (\d+)", d["message"]))]
        return [e.name for e in elements if e.kind not in ("import", "code") and any(n and e.start <= n <= e.end for n in lines)]

    # -- steps 5 to 12 -------------------------------------------------------------------------
    def run(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Send exactly what was prepared, then verify the answer."""
        workspace, project = self.projects.open(project_id)
        record = self._load(workspace, payload.get("request_id"))
        if record["state"] != "prepared":
            raise ProjectError("Cette demande a déjà été traitée.", code="AI_INVALID_STATE")
        if record["target_language"] != project["target_language"]:
            raise ProjectError("La direction de traduction a changé : préparez une nouvelle demande.", code="AI_INVALID_STATE")
        remote, host = self.orchestrator.destination()
        destination = {
            "provider": self.orchestrator.provider.provider_id, "model": self.orchestrator.config.model_name, "remote": remote, "host": host,
        }
        if destination != record["destination"] or record["digest"] != _digest(destination, record["system"], record["prompt"], record["schema"]):
            raise ProjectError("Le fournisseur ou la demande a changé depuis l'aperçu : préparez une nouvelle demande.", code="AI_INVALID_STATE")
        if remote and payload.get("confirm_remote") != record["digest"]:
            raise AIProviderError(f"L'envoi à {host} doit être confirmé pour cette demande.", code="AI_REMOTE_NOT_CONFIRMED")

        count = 0

        def progress(label: str) -> None:
            nonlocal count
            count += 1
            workspace.write("ai_progress", {"state": "running", "request_id": record["id"], "step": count, "current": label, "updated_at": _now()})

        error: str | None
        state, error = "cancelled", "Demande annulée."  # also the outcome if this process is stopped
        sent = False
        try:
            progress(f"Le modèle {destination['model']} prépare sa réponse")
            if workspace.cancel_requested():
                raise AIProviderError("Demande annulée.", code="AI_CANCELLED")
            sent = True
            response = self.orchestrator.request_structured(
                record["prompt"], system=record["system"], schema=record["schema"], user_confirmed_remote=remote, should_cancel=workspace.cancel_requested,
            )
            record["trace"] = response.trace.to_dict() if response.trace else None
            record["answer_text"] = (response.content or "")[:200_000]
            state, error = self._examine(workspace, project, record, progress)
        except AIProviderError as exc:
            state, error = ("cancelled" if exc.code == "AI_CANCELLED" else "failed"), str(exc)
        except (TranslationCancelled, _ValidationCancelled()):
            state, error = "cancelled", "Demande annulée."
        except Exception as exc:
            state, error = "failed", f"Erreur interne : {exc}"
            raise
        finally:
            record["state"], record["error"] = state, error
            self._save(workspace, record)
            if sent:
                self._journal(workspace, record, f"request_{state}")
            workspace.write("ai_progress", {"state": state, "request_id": record["id"], "step": count, "error": error, "updated_at": _now()})
            workspace.clear_cancel()
        return {"state": state, "level": record["level"], "error": error}

    def _examine(self, workspace: Workspace, project: dict[str, Any], record: dict[str, Any], progress: Any) -> tuple[str, str | None]:
        checks = record["checks"] = new_checks()
        try:
            answer = parse_answer(record["answer_text"], record["schema"])
        except ContractError as exc:
            checks["format"] = {"status": "failed", "messages": [str(exc)]}
            return "rejected", f"Réponse rejetée : {exc}"
        checks["format"]["status"] = "passed"
        if record["kind"] == "explain":
            record["explanation"] = answer
            return "explained", None
        record["proposal"] = answer
        answer["code"], exported = add_exports(record["target_language"], answer["code"], {e["name"] for e in record["elements"]})
        record["adjustments"] = [f"Mot « export » ajouté par CodeTranslator : {', '.join(exported)}."] if exported else []

        progress("Vérification de la proposition")
        supplements = self.projects.supplements(workspace, project)
        path, names = record["path"], tuple(e["name"] for e in record["elements"])

        def build(items: dict[str, Supplement]) -> Any:
            return self.projects.build(workspace.source, project, items)

        isolation = isolate(build, supplements, path, names)
        if isolation.reason or isolation.names != names:
            return "failed", "Le projet a changé : préparez une nouvelle demande."
        source = source_code(isolation)
        safe = check_static(isolation, answer, source, checks)
        record["uncertain"] = [*answer["uncertainties"], *weak_points(record["target_language"], answer["code"])]
        if not safe:
            return "rejected", "La proposition ne respecte pas les règles : elle ne peut pas être intégrée."
        # The placeholders of the removed secrets get their value back here, on this computer.
        secrets = build_context(record["kind"], record["id"], isolation, self._extra_of(record)).secrets
        record["code"] = secrets.restore(answer["code"])
        if "CT_REDACTED_" in record["code"]:
            checks["references"] = {"status": "failed", "messages": ["Un secret masqué n'a pas pu être remis à sa place."]}
            return "rejected", "La proposition ne respecte pas les règles : elle ne peut pas être intégrée."
        current = workspace.target / str(next((f["target_path"] for f in (workspace.read("translation") or {"files": []})["files"] if f["path"] == path), None))
        record["before"] = current.read_text(encoding="utf-8") if current.is_file() else None
        found = check_in_project(
            build, {**supplements, path: Supplement(names, record["code"], self._label(record), {"origin": "ai"})}, path,
            workspace=workspace, name=project["name"], runner=self._runner or select_runner(), checks=checks,
            cases=recommended_cases(isolation, answer), should_cancel=workspace.cancel_requested, on_progress=progress,
        )
        record.update(found)
        record["level"] = level_of(checks)
        if any(checks[name]["status"] == "failed" for name in REQUIRED):
            return "rejected", "Le code proposé ne compile pas dans le projet : il ne peut pas être intégré."
        if checks["compilation"]["status"] != "passed":
            return "rejected", "Le code proposé n'a pas pu être compilé : il ne peut pas être intégré."
        return "proposed", None

    @staticmethod
    def _extra_of(record: dict[str, Any]) -> dict[str, Any]:
        """The parts of the stored prompt that do not come from the isolated elements."""
        known = {"request_id", "schema_version", "source_language", "target_language", "elements", "why_not_translated", "already_available"}
        return {k: v for k, v in json.loads(record["prompt"]).items() if k not in known}

    @staticmethod
    def _label(record: dict[str, Any]) -> str:
        return f"Code proposé par une IA ({record['destination']['model']}), demande {record['id'][:8]}"

    # -- decision -------------------------------------------------------------------------------
    def accept(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace, project = self.projects.open(project_id)
        record = self._load(workspace, payload.get("request_id"))
        if record["state"] != "proposed" or record["kind"] == "explain":
            raise ProjectError("Cette proposition ne peut pas être acceptée.", code="AI_INVALID_STATE")
        checks = record["checks"]
        if any(checks[name]["status"] != "passed" for name in REQUIRED):
            raise ProjectError("Cette proposition n'a pas réussi les contrôles obligatoires.", code="AI_INVALID_STATE")
        failed = [name for name in ("tests", "behaviour") if checks[name]["status"] == "failed"]
        if failed and payload.get("accept_differences") is not True:
            raise ProjectError("Cette proposition change le comportement : confirmez que vous l'acceptez malgré cela.", code="AI_DIFFERENCES_NOT_CONFIRMED")
        stored = workspace.read("supplements") or {"items": {}}
        before = json.loads(json.dumps(stored))
        path = record["path"]
        names = [e["name"] for e in record["elements"]]
        previous = stored["items"].get(path)
        stored["items"][path] = {
            "target_language": record["target_language"], "elements": names, "code": record["code"], "label": self._label(record),
            "details": {
                "origin": "ai", "request_id": record["id"], "provider": record["destination"]["provider"], "model": record["destination"]["model"],
                "remote": record["destination"]["remote"], "accepted_at": _now(), "level": record["level"],
                "passed": [n for n, c in checks.items() if c["status"] == "passed"], "failed": failed,
            },
            "previous": previous,
        }
        self._replace(workspace, project_id, stored, before, path)
        record["state"], record["accepted_at"], record["accepted_differences"] = "accepted", _now(), bool(failed)
        if previous:
            self._mark(workspace, previous, "replaced")
        self._save(workspace, record)
        self._journal(workspace, record, "accepted")
        self._forget(workspace)
        return _public(record, full=True)

    def _replace(self, workspace: Workspace, project_id: str, stored: dict[str, Any], before: dict[str, Any], path: str | None) -> None:
        """Translate again with the new set; on any problem, put the old one back."""
        workspace.write("supplements", stored)
        try:
            outcome = self.projects.translate(project_id, {"resume": True})
            files = (workspace.read("translation") or {"files": []})["files"]
            status = next((f["status"] for f in files if f["path"] == path), None)
            if outcome["state"] != "finished" or path and status not in ("translated", "incomplete"):
                raise ProjectError("Le projet ne se traduit plus avec cette proposition : rien n'a été changé.", code="AI_INVALID_STATE")
        except BaseException:
            workspace.write("supplements", before)
            workspace.clear_cancel()
            self.projects.translate(project_id, {"resume": True})
            raise

    def refuse(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _ = self.projects.open(project_id)
        record = self._load(workspace, payload.get("request_id"))
        if record["state"] not in _OPEN:
            raise ProjectError("Cette demande est déjà close.", code="AI_INVALID_STATE")
        record["state"] = "refused"
        self._save(workspace, record)
        self._journal(workspace, record, "refused")
        self._forget(workspace)
        return _public(record)

    def rollback(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Remove the accepted code of one module, or return to the one accepted before."""
        workspace, _ = self.projects.open(project_id)
        stored = workspace.read("supplements") or {"items": {}}
        path = payload.get("path")
        if path not in stored["items"]:
            raise ProjectError("Aucun code accepté pour ce fichier.", code="AI_REQUEST_NOT_FOUND")
        before = json.loads(json.dumps(stored))
        removed = stored["items"].pop(path)
        if removed.get("previous"):
            stored["items"][path] = removed["previous"]
            self._mark(workspace, removed["previous"], "accepted")
        self._replace(workspace, project_id, stored, before, None)
        self._mark(workspace, removed, "rolled_back")
        return {"path": path, "state": "rolled_back"}

    def _mark(self, workspace: Workspace, supplement: dict[str, Any], state: str) -> None:
        record = workspace.read(f"ai/{supplement['details']['request_id']}")
        if record:
            record["state"] = state
            self._save(workspace, record)
            self._journal(workspace, record, state)

    def clear_history(self, project_id: str, _payload: dict[str, Any]) -> dict[str, Any]:
        """Delete every request. The accepted code stays, with its origin."""
        workspace, _ = self.projects.open(project_id)
        shutil.rmtree(workspace.path / "ai", ignore_errors=True)
        for name in ("ai_journal", "ai_progress"):
            workspace.remove(name)
        return {"state": "cleared"}

    def record(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        workspace, _ = self.projects.open(project_id)
        return _public(self._load(workspace, payload.get("request_id")), full=True)


def _ValidationCancelled() -> type[Exception]:
    from engine.conformance import ValidationCancelled

    return ValidationCancelled


def _digest(destination: dict[str, Any], system: str, prompt: str, schema: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([destination, system, prompt, schema], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


_SUMMARY = ("id", "kind", "path", "state", "created_at", "updated_at", "destination", "level", "error", "elements", "trace", "accepted_differences", "based_on")


def _public(record: dict[str, Any], full: bool = False) -> dict[str, Any]:
    if full:
        return {k: v for k, v in record.items() if k != "schema"}
    return {k: record.get(k) for k in _SUMMARY}
