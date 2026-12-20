"""Markdown rendering of a conformance report."""

from __future__ import annotations

import json
from typing import Any

from engine.project.exporter import markdown_cell, markdown_table

VERDICTS = {
    "refused": "Exécution refusée", "failed": "Échec côté cible", "differences": "Différences observées",
    "inconclusive": "Non concluant", "no_difference": "Aucune différence observée",
}
_STATUS = {"passed": "Réussi", "failed": "Échec", "not_run": "Non exécuté"}
_OUTCOME = {"identical": "Identique", "normalized": "Identique après normalisation", "different": "Différent", "not_comparable": "Non comparable"}
_DIFFERENCE = {
    "value": "valeur retournée", "exception": "une seule version lève une exception", "exception_message": "message d'exception", "stdout": "sortie standard",
    "arguments": "arguments modifiés", "exit_code": "code de sortie", "files": "fichiers écrits", "status": "arrêt par une limite", "limit": "arrêt par une limite",
}


def conformance_markdown(report: dict[str, Any]) -> str:
    environment, behaviour = report["environment"], report["behaviour"]
    sides = (("source", "Source"), ("target", "Cible"))

    def checks(section: str) -> list[str]:
        rows = [[name, _STATUS[report[section][side]["status"]], report[section][side]["message"]] for side, name in sides]
        errors = [[name, e["path"], e["message"]] for side, name in sides for e in report[section][side].get("errors", [])]
        return [*markdown_table(["Version", "État", "Méthode"], rows), *(markdown_table(["Version", "Fichier", "Erreur"], errors) if errors else [])]

    tests = [
        [name, _STATUS[t["status"]], t.get("passed", 0), t.get("failed", 0)] for side, name in sides for t in [report["tests"][side]]
    ]
    used = {rule for item in behaviour["functions"] + behaviour["programs"] for rule in item["rules"]}
    detail = [
        [i["path"], i.get("function", "(programme)"), json.dumps(i["args"], ensure_ascii=False) if "args" in i else "—",
         _OUTCOME[i["outcome"]], ", ".join(_DIFFERENCE[d] for d in i["differences"]) or ", ".join(i["rules"]) or i["reason"]]
        for i in behaviour["programs"] + behaviour["functions"] if i["outcome"] != "identical"
    ]
    lines = [
        f"# Rapport de conformité : {markdown_cell(report['subject']['name'])}", "",
        f"**{VERDICTS[report['verdict']]}.** {markdown_cell(report['message'])}", "",
        *([] if report["verdict"] == "refused" else [f"**{report['disclaimer']}**", ""]), f"Établi le {report['created_at']}.", "",
        "## Environnement", "",
        *markdown_table(["Élément", "Valeur"], [
            ["Sandbox", f"{environment['backend']['name']} : {environment['backend']['reason']}"],
            *[[k, v] for k, v in environment["backend"]["details"].items() if k != "tools"],
            *[[f"Outil {k}", v] for k, v in environment["runtimes"].items()],
            ["Empreinte source", report["subject"]["source_sha256"]], ["Empreinte cible", report["subject"]["target_sha256"]],
        ]),
        "## Politiques appliquées", "", "Valeurs relues dans le noyau pendant l'exécution.", "",
        *markdown_table(["Politique", "Mémoire", "Processus", "Temps CPU", "Durée", "Réseau"], [
            [name, f"{p['applied']['memory_max_bytes'] // 2**20} Mo", p["applied"]["pids_max"], f"{p['applied']['cpu_seconds']} s", f"{p['applied']['wall_seconds']} s", "interdit"]
            for name, p in environment["policies"].items()
        ]),
        "## Syntaxe", "", *checks("syntax"), "## Compilation", "", *checks("compilation"),
        "## Tests", "", *markdown_table(["Version", "État", "Réussis", "Échoués"], tests),
        "## Comportement", "",
        *markdown_table(["Résultat", "Cas"], [[_OUTCOME[k], v] for k, v in behaviour["summary"].items()]),
        "Cas qui ne sont pas strictement identiques :", "",
        *markdown_table(["Fichier", "Fonction", "Arguments", "Résultat", "Détail"], detail),
        "## Normalisations utilisées", "", *([f"- {r} : {report['normalization_rules'][r]}" for r in sorted(used)] or ["Aucune."]), "",
        "## Éléments non vérifiés", "", *markdown_table(["Fichier", "Élément", "Raison"], [[u["path"], u["element"], u["reason"]] for u in report["unverified"]]),
        "## Diagnostics de sécurité", "", *markdown_table(["Version", "Étape", "Diagnostic"], [[{"source": "Source", "target": "Cible"}.get(s["side"], "—"), s["label"], s["message"]] for s in report["security"]]),
        "## Restrictions de l'environnement", "", *(f"- {r}" for r in report["restrictions"]), "",
    ]
    return "\n".join(lines)
