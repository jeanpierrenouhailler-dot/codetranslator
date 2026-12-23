"""Export the migrated project to a new folder, with traceable reports."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import ProjectError

from .translator import REPORT_DIR
from .workspace import Workspace

NOT_PROVEN = (
    "Ce projet a été exporté, pas prouvé équivalent. La validation porte sur la syntaxe, les imports et, pour "
    "TypeScript, les types. Les exécutions en sandbox, s'il y en a eu, figurent dans conformance.md."
)


_CHECKS = {
    "format": "format", "references": "noms", "security": "dépendances et appels", "syntax": "syntaxe", "compilation": "compilation",
    "tests": "tests", "behaviour": "comparaison avec la source",
}


def _checks(names: list[str] | None) -> str:
    return ", ".join(_CHECKS.get(n, n) for n in names or []) or "aucun"


def _sha256(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def source_integrity(workspace: Workspace, project: dict[str, Any]) -> dict[str, Any]:
    """Compare the snapshot, and the original folder when there is one, with the import hashes."""
    recorded = {f["path"]: f["sha256"] for f in project["files"] if f["sha256"]}

    def differences(root: Path) -> list[str]:
        changed = []
        for path, digest in recorded.items():
            file = root / path
            if file.is_symlink() or not file.is_file() or _sha256(file) != digest:
                changed.append(path)
        return changed

    copied = [p for p in recorded if (workspace.source / p).exists()]
    snapshot = [p for p in differences(workspace.source) if p in copied]
    origin = project["origin"]
    result: dict[str, Any] = {"snapshot": "intact" if not snapshot else "altered", "snapshot_changes": snapshot}
    if origin["type"] != "local":
        result.update(origin="not_applicable", origin_changes=[],
                      note="L'origine n'est jamais ouverte en écriture ; seule la copie de travail est vérifiable ici.")
        return result
    root = Path(origin["location"])
    changes = differences(root) if root.is_dir() else sorted(recorded)
    result.update(
        origin="intact" if not changes else "changed_since_import", origin_changes=changes,
        note="Fichiers d'origine identiques à l'import." if not changes
        else "Des fichiers d'origine ont changé depuis l'import ; CodeTranslator n'y écrit jamais.",
    )
    return result


def build_manifest(workspace: Workspace, project: dict[str, Any], translation: dict[str, Any], integrity: dict[str, Any]) -> dict[str, Any]:
    files = []
    for item in translation["files"]:
        target = item["target_path"]
        files.append({
            "source": item["path"], "source_sha256": item["source_sha256"], "source_encoding": item["encoding"],
            "target": target, "target_sha256": _sha256(workspace.target / target) if target else None,
            "status": item["status"], "imports": item.get("imports", []), "renamed": item.get("renamed"),
            "diagnostics": sorted({d["code"] for d in item["diagnostics"]}), "supplement": item.get("supplement"),
        })
    return {
        "format": "codetranslator-migration/1",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": project["name"],
        "origin": project["origin"],
        "source_fingerprint": project["fingerprint"],
        "engine_version": translation["engine_version"],
        "ir_schema_version": translation["ir_project"]["schema_version"],
        "source_language": translation["source_language"],
        "target_language": translation["target_language"],
        "status": translation["status"],
        "files": files,
        "generated": [{"target": g, "sha256": _sha256(workspace.target / g)} for g in translation["generated"]],
        "dependencies": translation["dependencies"],
        "launch_scripts": translation["launch_scripts"],
        "cycles": translation["cycles"],
        "validation": translation["validation"],
        "source_integrity": integrity,
        "functional_equivalence": "not_proven",
        "ai_used": any((f.get("supplement") or {}).get("origin") == "ai" for f in translation["files"]),
    }


def markdown_cell(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).replace("|", "\\|")


def markdown_table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    if not rows:
        return ["Aucun.", ""]
    return [
        f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}",
        *(f"| {' | '.join(markdown_cell(c) for c in row)} |" for row in rows), "",
    ]


STATUS_LABELS = {
    "translated": "Traduit", "incomplete": "Traduit, dépend d'un module bloqué", "blocked": "Bloqué",
    "invalid": "Rejeté par la validation", "copied": "Copié tel quel", "replaced": "Remplacé par une configuration générée",
    "unsupported": "Langage non pris en charge", "excluded": "Exclu", "merged": "En-tête C ou C++ intégré aux modules qui l'incluent",
}
LIMITATIONS = [
    "Sous-ensemble de la Phase 1 : fonctions, types primitifs, listes, conditions, boucles, exceptions simples. "
    "Classes, dictionnaires, fonctions fléchées, async et interfaces sont bloqués.",
    "Division par zéro, indices hors limites et débordement des entiers ne réagissent pas de la même façon dans les deux langages.",
    "Vers Python, les types ne sont pas vérifiés statiquement et `number` devient `float`.",
    "Les fichiers de CI, conteneurs et scripts shell doivent être adaptés manuellement.",
]


def migration_report(project: dict[str, Any], analysis: dict[str, Any], translation: dict[str, Any], integrity: dict[str, Any]) -> str:
    counts, graph = translation["counts"], analysis["graph"]
    dependencies = translation["dependencies"]
    labels = {"replaced": "Remplacée", "partial": "Partielle, intervention requise", "unresolved": "Non résolue, intervention requise", "unused": "Déclarée, non importée"}
    lines = [
        f"# Rapport de migration : {markdown_cell(project['name'])}", "",
        f"**{NOT_PROVEN}**", "",
        "## Synthèse", "",
        *markdown_table(["Élément", "Valeur"], [
            ["Sens", f"{translation['source_language']} → {translation['target_language']}"],
            ["Origine", f"{project['origin']['type']} : {project['origin']['location']}"],
            ["Résultat", {"completed": "Complet", "partial": "Partiel", "blocked": "Bloqué"}[translation["status"]]],
            ["Fichiers analysés", len(translation["files"])],
            ["Langages identifiés", ", ".join(f"{k} ({v})" for k, v in sorted(analysis["languages"].items())) or "aucun"],
            ["Fichiers traduits", counts.get("translated", 0)],
            ["Fichiers traduits mais dépendants d'un module bloqué", counts.get("incomplete", 0)],
            ["Fichiers bloqués ou rejetés", counts.get("blocked", 0) + counts.get("invalid", 0)],
            ["Dépendances externes résolues", sum(1 for d in dependencies if d["status"] == "replaced")],
            ["Dépendances externes non résolues", sum(1 for d in dependencies if d["status"] in ("partial", "unresolved"))],
            ["Imports internes non résolus", len(graph["unresolved"])],
            ["Validation cible", translation["validation"]["message"]],
            ["Équivalence fonctionnelle", "Non prouvée"],
            ["Source d'origine", integrity["note"]],
        ]),
        "## Fichiers", "",
        *markdown_table(["Source", "Cible", "État"], [
            [f["path"], f["target_path"] or "—", STATUS_LABELS.get(f["status"], f["status"]) + (", avec du code proposé par une IA" if f.get("supplement") else "")]
            for f in translation["files"]
        ]),
        "## Code proposé par une IA et accepté", "",
        "Ce code ne vient pas du moteur déterministe. Les contrôles indiqués sont les seuls réussis avant l'acceptation.", "",
        *markdown_table(["Fichier", "Éléments", "Modèle", "Contrôles réussis", "Contrôles en échec, acceptés ainsi", "Accepté le"], [
            [f["path"], ", ".join(f["supplement"]["elements"]), f["supplement"].get("model"), _checks(f["supplement"].get("passed")), _checks(f["supplement"].get("failed")),
             f["supplement"].get("accepted_at")]
            for f in translation["files"] if f.get("supplement")
        ]),
        "## Diagnostics", "",
        *markdown_table(["Fichier", "Ligne", "Gravité", "Code", "Message"], [
            [f["path"], (d.get("location") or {}).get("start", {}).get("line", "—"), d["severity"], d["code"], d["message"]]
            for f in translation["files"] for d in f["diagnostics"] if d["severity"] != "info"
        ] + [["(projet)", "—", d["severity"], d["code"], d["message"]] for d in translation["diagnostics"]]),
        "## Dépendances externes", "",
        *markdown_table(["Dépendance", "Membres utilisés", "État", "Remplacement", "Piste non vérifiée"], [
            [d["specifier"], ", ".join(d["members_used"]) or "—", labels[d["status"]],
             ", ".join(f"{k} → {v}" for k, v in d["replacements"].items()) or "—", d["candidate"] or "—"]
            for d in dependencies
        ]),
        "## Cycles d'imports", "",
        *([f"- {' ↔ '.join(c)}" for c in translation["cycles"]] or ["Aucun."]), "",
        "## Lancement", "",
        *markdown_table(["Origine", "Commande source", "Commande cible"], [
            [s["origin"], s["source_command"], s["target_command"] or f"À faire : {s['note']}"] for s in translation["launch_scripts"]
        ]),
        "## Limitations connues", "", *(f"- {item}" for item in LIMITATIONS), "",
    ]
    return "\n".join(lines)


def _dependencies_doc(translation: dict[str, Any]) -> str:
    lines = ["# Dépendances de la source", "", "Aucune bibliothèque n'a été ajoutée automatiquement au projet cible.", ""]
    for dep in translation["dependencies"]:
        lines += [f"## {dep['specifier']}", "", f"- Fichiers : {', '.join(dep['files']) or 'aucun import'}",
                  f"- Version déclarée : {dep['declared_version'] or 'non déclarée'}",
                  f"- Membres utilisés : {', '.join(dep['members_used']) or 'aucun relevé'}",
                  f"- État : {dep['status']}"]
        lines += [f"- Remplacé : `{k}` → `{v}`" for k, v in dep["replacements"].items()]
        if dep["unproven_members"]:
            lines.append(f"- Sans équivalent démontré : {', '.join(dep['unproven_members'])}")
        if dep["candidate"] and dep["status"] != "replaced":
            lines.append(f"- Piste à évaluer, non vérifiée : {dep['candidate']}")
        lines.append("")
    return "\n".join(lines)


def check_destination(raw: str, allowed_roots: list[Path], project: dict[str, Any], workspace: Workspace) -> Path:
    path = Path(raw).expanduser()
    if "\0" in raw or not path.is_absolute():
        raise ProjectError("Indiquez un chemin de destination absolu.", code="PATH_SECURITY_ERROR")
    if path.is_symlink() or path.exists():
        raise ProjectError("La destination existe déjà : choisissez un nouveau répertoire.", code="DESTINATION_EXISTS")
    path = path.resolve()
    if not path.parent.is_dir():
        raise ProjectError("Le dossier parent de la destination n'existe pas.", code="PATH_SECURITY_ERROR")
    if not any(path.is_relative_to(root.resolve()) for root in allowed_roots) or path.is_relative_to(workspace.root):
        raise ProjectError("Destination hors des emplacements autorisés.", code="PATH_SECURITY_ERROR")
    if project["origin"]["type"] in ("local", "git") and path.is_relative_to(Path(project["origin"]["location"])):
        raise ProjectError("La destination ne peut pas se trouver dans le projet source.", code="PATH_SECURITY_ERROR")
    return path


def export_project(
    workspace: Workspace, project: dict[str, Any], analysis: dict[str, Any], translation: dict[str, Any], destination: Path | None,
    extra_reports: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Write a brand new folder, never merging into an existing one."""
    if translation["status"] == "blocked":
        raise ProjectError("Aucun fichier n'a pu être traduit : il n'y a rien à exporter.", code="NOTHING_TO_EXPORT")
    integrity = source_integrity(workspace, project)
    manifest = build_manifest(workspace, project, translation, integrity)
    if destination is None:
        workspace.exports.mkdir(exist_ok=True)
        base = re.sub(r"[^A-Za-z0-9._-]+", "-", project["name"]).strip("-.") or "projet"
        number = 1
        while (workspace.exports / f"{base}-{translation['target_language']}-{number}").exists():
            number += 1
        destination = workspace.exports / f"{base}-{translation['target_language']}-{number}"
    staging = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".codetranslator-"))
    try:
        shutil.copytree(workspace.target, staging, dirs_exist_ok=True)
        reports = staging / REPORT_DIR
        reports.mkdir()
        (reports / "report.md").write_text(migration_report(project, analysis, translation, integrity), encoding="utf-8")
        (reports / "dependencies.md").write_text(_dependencies_doc(translation), encoding="utf-8")
        (reports / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        diagnostics = {
            "project": translation["diagnostics"],
            "files": {f["path"]: f["diagnostics"] for f in translation["files"] if f["diagnostics"]},
            "graph": analysis["graph"],
        }
        (reports / "diagnostics.json").write_text(json.dumps(diagnostics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for file_name, text in (extra_reports or {}).items():
            (reports / file_name).write_text(text, encoding="utf-8")
        if destination.exists():
            raise ProjectError("La destination existe déjà.", code="DESTINATION_EXISTS")
        staging.chmod(0o755)
        staging.rename(destination)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        "path": str(destination), "name": destination.name,
        "files": sum(1 for p in destination.rglob("*") if p.is_file()),
        "source_integrity": integrity, "status": translation["status"],
        "validation": translation["validation"], "functional_equivalence": "not_proven",
        "created_at": manifest["created_at"],
    }


def zip_export(folder: Path, archive: Path) -> None:
    """Write a deterministic ZIP: same content, same bytes."""
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
            info = zipfile.ZipInfo(f"{folder.name}/{path.relative_to(folder).as_posix()}", (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            output.writestr(info, path.read_bytes())
