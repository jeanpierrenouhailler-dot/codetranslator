"""Conformance suite of the Python <-> TypeScript pair: the catalogue, run for real.

Each case of `catalog/` is translated by the engine, then its source and its translation are
run in the sandbox with the same inputs. The recorded results are the only basis of the
compatibility matrix: a construction is never declared supported because code exists for it.

    python3 -m engine.conformance.suite            # run, compare with the expectations
    python3 -m engine.conformance.suite --write    # run and record the results
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import sys
import tempfile
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FORMAT = "codetranslator-conformance-suite/1"
ROOT = Path(__file__).resolve().parents[2]
CATALOG = Path(__file__).with_name("catalog")
RESULTS = Path(__file__).with_name("results") / "python-typescript.json"
DIRECTIONS = {"python": ("typescript", ".py", "python_to_typescript.txt"), "typescript": ("python", ".ts", "typescript_to_python.txt")}
CONSTRUCTS = {
    "variables": "Variables et constantes",
    "primitifs": "Types primitifs et opérateurs",
    "chaines": "Chaînes de caractères",
    "conversions": "Conversions et affichage",
    "fonctions": "Fonctions",
    "parametres_defaut": "Paramètres par défaut",
    "fonctions_anonymes": "Fonctions anonymes",
    "conditions": "Conditions",
    "boucles": "Boucles",
    "listes": "Listes et tableaux",
    "dictionnaires": "Dictionnaires et objets",
    "classes": "Classes",
    "heritage": "Héritage",
    "exceptions": "Exceptions",
    "modules": "Modules et imports",
    "async": "Async",
    "generateurs": "Générateurs et itérateurs",
    "comprehensions": "Compréhensions",
    "decorateurs": "Décorateurs",
    "types_complexes": "Interfaces et types complexes",
}
# Everything whose change can change a result. Line endings are normalized.
_FINGERPRINTED = (
    "languages/base.py", "languages/registry.py", "languages/python", "languages/typescript", "engine/ir", "engine/validation",
    "engine/core", "engine/project", "engine/analysis", "engine/translation", "engine/conformance/catalog",
    "engine/conformance/harness", "engine/conformance/cases.py", "engine/conformance/compare.py",
    "engine/conformance/validator.py", "engine/conformance/suite.py",
)


@dataclass(frozen=True)
class Case:
    id: str
    direction: str  # source language
    construct: str
    expect: str  # same | warned | blocked
    codes: tuple[str, ...]
    files: dict[str, str]
    calls: tuple[tuple[str, list[Any]], ...] = field(default=())


def load_catalog(source: str) -> list[Case]:
    _, extension, name = DIRECTIONS[source]
    cases = []
    text = (CATALOG / name).read_text(encoding="utf-8")
    for block in re.split(r"^#### ", text, flags=re.M)[1:]:
        header, _, body = block.partition("\n")
        parts = [p.strip() for p in header.split("|")]
        case_id, construct, expect, codes = parts[:4]
        calls = json.loads(parts[4]) if len(parts) > 4 and parts[4] else []
        if construct not in CONSTRUCTS or expect not in ("same", "warned", "blocked") or not re.fullmatch(r"[a-z0-9_]+", case_id):
            raise ValueError(f"Cas mal formé : {header}")
        if expect != "same" and not codes:
            raise ValueError(f"{case_id} : un cas {expect} doit nommer ses codes.")
        if "\n--- " in "\n" + body:
            files = {}
            for chunk in re.split(r"^--- ", body, flags=re.M)[1:]:
                path, _, code = chunk.partition("\n")
                files[path.strip()] = code.strip("\n") + "\n"
        else:
            files = {f"{case_id}{extension}": body.strip("\n") + "\n"}
        cases.append(Case(case_id, source, construct, expect, tuple(c for c in codes.split(",") if c), files, tuple((f, a) for f, a in calls)))
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("Identifiants de cas en double.")
    return cases


def fingerprint() -> str:
    digest = hashlib.sha256()
    for entry in _FINGERPRINTED:
        path = ROOT / entry
        files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        for item in files:
            data = item.read_bytes().replace(b"\r\n", b"\n")
            digest.update(f"{item.relative_to(ROOT).as_posix()}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return digest.hexdigest()


def _run_project(cases: list[Case], service: Any, folder: Path) -> dict[str, dict[str, Any]]:
    """Import, translate and validate a folder holding the files of `cases`."""
    source, target = cases[0].direction, DIRECTIONS[cases[0].direction][0]
    project = folder / uuid.uuid4().hex[:8]
    for case in cases:
        for path, code in case.files.items():
            (project / path).parent.mkdir(parents=True, exist_ok=True)
            (project / path).write_text(code, encoding="utf-8")
    pid = str(uuid.uuid4())
    service.import_project(pid, {"kind": "local", "path": str(project), "target_language": target})
    service.translate(pid, {})
    calls = [{"path": path, "function": fn, "args": args} for case in cases for fn, args in case.calls for path in list(case.files)[-1:]]
    service.validate(pid, {"confirm_execution": True, "cases": calls})
    report = service.validation(pid, {})["report"]
    translation = {f["path"]: f for f in service.overview(pid, {})["translation"]["files"]}
    observed: dict[str, dict[str, Any]] = {}
    for case in cases:
        files = [translation[p] for p in case.files]
        behaviour = [f for f in report["behaviour"]["functions"] if f["path"] in case.files]
        diagnostics = [d for f in files for d in f["diagnostics"]]
        outcomes = Counter(f["outcome"] for f in behaviour)
        observed[case.id] = {
            "status": "translated" if all(f["status"] == "translated" for f in files) else
            next(f["status"] for f in files if f["status"] != "translated"),
            "errors": sorted({d["code"] for d in diagnostics if d["severity"] in ("error", "fatal")}),
            "warnings": sorted({d["code"] for d in diagnostics if d["severity"] == "warning"}),
            "compared": sum(outcomes[k] for k in ("identical", "normalized", "different")),
            **{k: outcomes[k] for k in ("identical", "normalized", "different", "not_comparable")},
            "differences": [
                {"function": f["function"], "args": f["args"], "differences": f["differences"]} for f in behaviour if f["outcome"] == "different"
            ][:5],
            "target_checks": {k: report[k]["target"]["status"] for k in ("syntax", "compilation")},
        }
    return observed


def judge(case: Case, seen: dict[str, Any]) -> tuple[bool, str]:
    """Compare one observation with what the catalogue expects."""
    codes = set(seen["errors"]) | set(seen["warnings"])
    if case.expect == "blocked":
        if seen["status"] == "translated":
            return False, "Traduit alors que le cas devait être bloqué."
        if not codes & set(case.codes):
            return False, f"Bloqué sans le diagnostic attendu ({', '.join(case.codes)}) ; obtenu : {', '.join(sorted(codes)) or 'aucun'}."
        return True, ""
    if seen["status"] != "translated":
        return False, f"Non traduit ({seen['status']}) : {', '.join(seen['errors']) or 'sans diagnostic'}."
    if case.expect == "warned":
        missing = set(case.codes) - codes
        if missing:
            return False, f"Avertissement attendu absent : {', '.join(sorted(missing))}."
        return True, ""
    if seen["different"]:
        return False, f"{seen['different']} différence(s) observée(s) sans avertissement attendu."
    if seen["not_comparable"] or not seen["compared"]:
        return False, "Comportement non comparé."
    return True, ""


def run(log: Any = None) -> dict[str, Any]:
    """Run the whole catalogue in both directions. Requires the sandbox."""
    from engine.project.service import ProjectService
    from sandbox import select_runner

    runner = select_runner()
    if not runner.is_isolation_available:
        raise RuntimeError(f"Suite non exécutable : aucune sandbox ({runner.status().reason}).")
    started = time.monotonic()
    directions = {}
    with tempfile.TemporaryDirectory(prefix="ct-suite-") as tmp:
        folder = Path(tmp)
        service = ProjectService(folder / "workspaces", [folder])
        for source, (target, _, _) in DIRECTIONS.items():
            cases = load_catalog(source)
            single = [c for c in cases if len(c.files) == 1]
            observed = _run_project(single, service, folder) if single else {}
            for case in cases:
                if len(case.files) > 1:
                    observed.update(_run_project([case], service, folder))
            results = []
            for case in cases:
                passed, reason = judge(case, observed[case.id])
                results.append({
                    "id": case.id, "construct": case.construct, "expect": case.expect, "expected_codes": list(case.codes),
                    "passed": passed, "reason": reason, **observed[case.id],
                })
                if log:
                    log(f"{'ok ' if passed else 'ÉCHEC'} {source}->{target} {case.id} {reason}")
            directions[f"{source}->{target}"] = {"source": source, "target": target, "cases": results}
    shutil.rmtree(folder, ignore_errors=True)
    return {
        "format": FORMAT,
        "fingerprint": fingerprint(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - started, 1),
        "command": "python3 -m engine.conformance.suite --write",
        "environment": {
            "platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
            "sandbox": runner.status().name, "tools": runner.tool_versions(),
        },
        "directions": directions,
    }


def main() -> int:
    write = "--write" in sys.argv[1:]
    results = run(log=print)
    failed = [(d, c["id"]) for d, data in results["directions"].items() for c in data["cases"] if not c["passed"]]
    total = sum(len(d["cases"]) for d in results["directions"].values())
    print(f"{total - len(failed)}/{total} cas conformes à l'attendu en {results['duration_s']} s.")
    if write:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Résultats enregistrés : {RESULTS.relative_to(ROOT)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
