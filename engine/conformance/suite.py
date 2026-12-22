"""Conformance suite of every translation direction: the catalogue, run for real.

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
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FORMAT = "codetranslator-conformance-suite/1"
ROOT = Path(__file__).resolve().parents[2]
CATALOG = Path(__file__).with_name("catalog")
RESULTS = Path(__file__).with_name("results") / "conformance.json"
# "source->target": (source, target, catalogue). A catalogue belongs to a source language: the Python one
# serves TypeScript and JavaScript, which share their runtime, and each direction is run and recorded apart.
DIRECTIONS = {
    "python->typescript": ("python", "typescript", "python_to_typescript.txt"),
    "typescript->python": ("typescript", "python", "typescript_to_python.txt"),
    "python->javascript": ("python", "javascript", "python_to_typescript.txt"),
}
_EXTENSION = {"python": ".py", "typescript": ".ts"}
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


def load_catalog(direction: str) -> list[Case]:
    source, _, name = DIRECTIONS[direction]
    extension = _EXTENSION[source]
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


def _run_project(cases: list[Case], target: str, service: Any, folder: Path) -> dict[str, dict[str, Any]]:
    """Import, translate and validate a folder holding the files of `cases`."""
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


def _run_direction(direction: str, folder: Path, log: Any) -> dict[str, Any]:
    from engine.project.service import ProjectService

    source, target, _ = DIRECTIONS[direction]
    folder.mkdir()
    service = ProjectService(folder / "workspaces", [folder])
    cases = load_catalog(direction)
    single = [c for c in cases if len(c.files) == 1]
    observed = _run_project(single, target, service, folder) if single else {}
    for case in cases:
        if len(case.files) > 1:
            observed.update(_run_project([case], target, service, folder))
    results = []
    for case in cases:
        passed, reason = judge(case, observed[case.id])
        results.append({
            "id": case.id, "construct": case.construct, "expect": case.expect, "expected_codes": list(case.codes),
            "passed": passed, "reason": reason, **observed[case.id],
        })
        if log:
            log(f"{'ok ' if passed else 'ÉCHEC'} {direction} {case.id} {reason}")
    return {"source": source, "target": target, "cases": results}


def run(log: Any = None) -> dict[str, Any]:
    """Run the whole catalogue in every direction, the directions side by side. Requires the sandbox."""
    from sandbox import select_runner

    runner = select_runner()
    if not runner.is_isolation_available:
        raise RuntimeError(f"Suite non exécutable : aucune sandbox ({runner.status().reason}).")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ct-suite-") as tmp:
        folder = Path(tmp)
        # One process per direction, each with its own projects: they share nothing but the machine.
        with ProcessPoolExecutor(len(DIRECTIONS)) as pool:
            found = {key: pool.submit(_run_direction, key, folder / key.replace(">", ""), log) for key in DIRECTIONS}
            directions = {key: future.result() for key, future in found.items()}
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
