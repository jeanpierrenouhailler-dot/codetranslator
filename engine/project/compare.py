"""Source/target comparison built from the last translation."""

from __future__ import annotations

import difflib
from typing import Any

from engine.core import TranslationEngine
from engine.diagnostics.errors import ProjectError

from .importer import decode_source, safe_relative_path
from .workspace import Workspace

MAX_DIFF_CHARS = 400_000


def _change(status: str) -> str:
    return {"translated": "modified", "incomplete": "modified", "copied": "unchanged"}.get(status, "removed")


def compare_project(engine: TranslationEngine, workspace: Workspace, analysis: dict[str, Any], translation: dict[str, Any]) -> dict[str, Any]:
    """`removed` lists source files without target counterpart, whatever the reason."""
    target_adapter = engine.registry.get(translation["target_language"])
    symbols = {f["path"]: f["symbols"] for f in analysis["files"]}
    files, functions, untranslated = [], [], []
    for item in translation["files"]:
        path, target = item["path"], item["target_path"]
        files.append({"source": path, "target": target, "change": _change(item["status"]), "status": item["status"]})
        if item["category"] != "source" or item["language"] != translation["source_language"]:
            if item["status"] in ("unsupported", "excluded"):
                untranslated.append({"path": path, "element": "fichier", "reason": item.get("note") or item["status"]})
            continue
        produced = {}
        if target:
            outline = target_adapter.outline(target, (workspace.target / target).read_text(encoding="utf-8"))
            produced = {s.name: s for s in outline.symbols} if outline else {}
        for symbol in symbols.get(path, []):
            match = produced.get(symbol["name"])
            record = {
                "path": path, "name": symbol["name"], "kind": symbol["kind"], "source_signature": symbol["signature"],
                "target_signature": match.signature if match else None, "status": "transformed" if match else "not_translated",
            }
            if symbol["kind"] in ("function", "class"):
                functions.append(record)
            if not match:
                untranslated.append({"path": path, "element": f"{symbol['kind']} {symbol['name']}", "reason": item["status"]})
        if not target and not symbols.get(path):
            untranslated.append({"path": path, "element": "fichier", "reason": item["status"]})
    files += [{"source": None, "target": g, "change": "added", "status": "generated"} for g in translation["generated"]]
    return {
        "files": files,
        "functions": functions,
        "dependencies": [d for d in translation["dependencies"] if d["status"] != "unused"],
        "untranslated": untranslated,
        "summary": {
            change: sum(1 for f in files if f["change"] == change) for change in ("added", "removed", "modified", "unchanged")
        },
    }


def file_diff(workspace: Workspace, translation: dict[str, Any], path: str) -> dict[str, Any]:
    """Unified diff of one file, looked up by source path or by generated target path."""
    path = safe_relative_path(path)
    item = next((f for f in translation["files"] if f["path"] == path), None)
    if item is None and path not in translation["generated"]:
        raise ProjectError(f"Fichier inconnu dans ce projet : {path}", code="FILE_NOT_FOUND")
    source = target = ""
    target_path = path if item is None else item["target_path"]
    if item is not None and (workspace.source / path).is_file():
        try:
            source, _ = decode_source((workspace.source / path).read_bytes(), item["language"])
        except (UnicodeDecodeError, LookupError):
            source = "(encodage non pris en charge)\n"
    if target_path:
        target = (workspace.target / target_path).read_bytes().decode("utf-8", "replace")
    if len(source) + len(target) > MAX_DIFF_CHARS:
        raise ProjectError("Fichier trop volumineux pour être comparé à l'écran.", code="DIFF_TOO_LARGE")
    diff = difflib.unified_diff(
        source.splitlines(), target.splitlines(), fromfile=f"source/{path}" if item else "/dev/null",
        tofile=f"cible/{target_path}" if target_path else "/dev/null", lineterm="",
    )
    return {
        "path": path, "target_path": target_path, "status": item["status"] if item else "generated",
        "source": source, "target": target, "diff": "\n".join(diff), "rejected_code": item.get("rejected_code") if item else None,
    }
