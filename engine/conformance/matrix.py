"""Compatibility of the Python <-> TypeScript pair, read from the recorded suite results.

Nothing here is declared: every status comes from `results/python-typescript.json`, and only
while those results match the current code (same fingerprint). Otherwise the pair is
experimental and every construction is NOT_VERIFIED.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from .suite import CONSTRUCTS, DIRECTIONS, RESULTS, fingerprint, load_catalog

LEVELS = {
    "verified_subset": "Vérifié pour un sous-ensemble défini",
    "partially_verified": "Partiellement vérifié",
    "experimental": "Connecteur expérimental",
}
STATUSES = {
    "SUPPORTED": "Pris en charge : tous les cas du catalogue donnent le même comportement sur les entrées testées.",
    "PARTIAL": "Partiel : certains cas sont refusés, ou traduits avec un avertissement de différence.",
    "UNSUPPORTED": "Non pris en charge : refusé avec un diagnostic.",
    "NOT_VERIFIED": "Non vérifié : aucun résultat à jour, ou un cas ne se comporte pas comme attendu.",
}
_UNIVERSAL = "Aucun des deux langages n'est conforme dans son ensemble : seules les constructions du catalogue ont été testées."


def _load() -> tuple[dict[str, Any] | None, str]:
    if not RESULTS.is_file():
        return None, "Aucun résultat enregistré : lancez python3 -m engine.conformance.suite --write."
    try:
        data = json.loads(RESULTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "Fichier de résultats illisible."
    if data.get("fingerprint") != fingerprint():
        return None, "Résultats périmés : le moteur ou le catalogue a changé depuis la dernière exécution de la suite."
    return data, ""


def _construct(identifier: str, cases: list[dict[str, Any]]) -> dict[str, Any]:
    kinds = {c["expect"] for c in cases}
    if not cases or any(not c["passed"] for c in cases):
        status = "NOT_VERIFIED"
    elif kinds == {"same"}:
        status = "SUPPORTED"
    elif kinds == {"blocked"}:
        status = "UNSUPPORTED"
    else:
        status = "PARTIAL"
    return {
        "id": identifier, "label": CONSTRUCTS[identifier], "status": status,
        "cases": len(cases), "same": sum(c["expect"] == "same" for c in cases),
        "warned": sorted({code for c in cases if c["expect"] == "warned" for code in c["expected_codes"]}),
        "blocked": sorted({c["id"] for c in cases if c["expect"] == "blocked"}),
        "failed": [{"id": c["id"], "reason": c["reason"]} for c in cases if not c["passed"]],
    }


def verification(source: str, target: str) -> dict[str, Any] | None:
    """What the suite established for one direction; None for a pair it does not cover."""
    if DIRECTIONS.get(source, (None,))[0] != target:
        return None
    data, problem = _load()
    recorded = data["directions"].get(f"{source}->{target}") if data else None
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if recorded:
        for case in recorded["cases"]:
            grouped[case["construct"]].append(case)
    else:
        problem = problem or "Aucun résultat pour ce sens de traduction."
        for case in load_catalog(source):
            grouped[case.construct]  # listed, without results
    constructs = [_construct(key, grouped.get(key, [])) if recorded else {**_construct(key, []), "cases": 0} for key in CONSTRUCTS]
    cases = recorded["cases"] if recorded else []
    failed = sum(not c["passed"] for c in cases)
    level = "experimental" if not recorded else "partially_verified" if failed else "verified_subset"
    return {
        "level": level,
        "label": LEVELS[level],
        "reason": problem or (f"{failed} cas ne se comportent pas comme attendu." if failed else ""),
        "results_current": recorded is not None,
        "recorded_at": data["created_at"] if data and recorded else None,
        "environment": data["environment"] if data and recorded else None,
        "command": "python3 -m engine.conformance.suite --write",
        "cases": {"total": len(cases), "passed": len(cases) - failed, "failed": failed},
        "constructs": constructs,
        "statuses": STATUSES,
        "scope": _UNIVERSAL,
    }
