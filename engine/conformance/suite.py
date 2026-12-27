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
import os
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
    # Java: the Python catalogue, with the expectations and cases of python_to_java.txt on top.
    "python->java": ("python", "java", "python_to_typescript.txt+python_to_java.txt"),
    # C++: the Python catalogue, with the expectations and cases of python_to_cpp.txt on top.
    "python->cpp": ("python", "cpp", "python_to_typescript.txt+python_to_cpp.txt"),
    # Rust: the Python catalogue, the cases of python_to_cpp.txt (same pyrt semantics), then python_to_rust.txt on top.
    "python->rust": ("python", "rust", "python_to_typescript.txt+python_to_cpp.txt+python_to_rust.txt"),
    "javascript->typescript": ("javascript", "typescript", "javascript_to_typescript.txt"),
    "c->rust": ("c", "rust", "c_to_rust.txt"),
    "cpp->rust": ("cpp", "rust", "cpp_to_rust.txt"),
    "ruby->python": ("ruby", "python", "ruby_to_python.txt"),
    "perl->python": ("perl", "python", "perl_to_python.txt"),
    "java->kotlin": ("java", "kotlin", "java_to_kotlin.txt"),
    # Python: the Java catalogue, with the expectations and cases of java_to_python.txt on top.
    "java->python": ("java", "python", "java_to_kotlin.txt+java_to_python.txt"),
    # Python: the C# catalogue of C# -> Java, with the expectations and cases of csharp_to_python.txt on top.
    "csharp->python": ("csharp", "python", "csharp_to_java.txt+csharp_to_python.txt"),
    "php->python": ("php", "python", "php_to_python.txt"),
    "r->python": ("r", "python", "r_to_python.txt"),
    "matlab->python": ("matlab", "python", "matlab_to_python.txt"),
    "csharp->java": ("csharp", "java", "csharp_to_java.txt"),
}
_EXTENSION = {"python": ".py", "typescript": ".ts", "javascript": ".js", "c": ".c", "cpp": ".cpp", "ruby": ".rb", "perl": ".pl", "java": ".java", "php": ".php", "r": ".R", "matlab": ".m", "csharp": ".cs"}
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
    "languages/base.py", "languages/registry.py", "languages/python", "languages/typescript", "languages/javascript",
    "languages/java", "languages/cpp", "languages/c", "languages/rust", "languages/ruby", "languages/perl", "languages/kotlin", "languages/php", "languages/r", "languages/matlab", "languages/csharp", "engine/families.py", "engine/ir", "engine/validation",
    "engine/core", "engine/project", "engine/analysis", "engine/translation", "engine/conformance/catalog",
    "engine/conformance/harness", "engine/conformance/cases.py", "engine/conformance/compare.py",
    "engine/conformance/validator.py", "engine/conformance/suite.py", "engine/conformance/native_driver.py",
    "engine/conformance/cpp_driver.py", "sandbox",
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
    source, _, names = DIRECTIONS[direction]
    base, *layers = names.split("+")
    cases = _parse_catalog(base, _EXTENSION[source])
    for layer in layers:
        known = {c.id: n for n, c in enumerate(cases)}
        for case in _parse_catalog(layer, _EXTENSION[source], allow_empty=True):
            if case.id in known:  # a header alone: the same code, another expectation for this target
                old = cases[known[case.id]]
                if case.construct != old.construct or any(code.strip() for code in case.files.values()):
                    raise ValueError(f"{layer} : {case.id} redéfini avec du code ou sous une autre construction.")
                cases[known[case.id]] = Case(old.id, old.direction, old.construct, case.expect, case.codes, old.files, case.calls or old.calls)
            elif not any(code.strip() for code in case.files.values()):
                raise ValueError(f"{layer} : {case.id} n'existe pas dans {base}.")
            else:
                cases.append(case)
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("Identifiants de cas en double.")
    return cases


def _parse_catalog(name: str, extension: str, allow_empty: bool = False) -> list[Case]:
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
        if not body.strip() and not allow_empty:
            raise ValueError(f"{case_id} : cas sans code.")
        language = next(lang for lang, ext in _EXTENSION.items() if ext == extension)
        cases.append(Case(case_id, language, construct, expect, tuple(c for c in codes.split(",") if c), files, tuple((f, a) for f, a in calls)))
    if len({c.id for c in cases}) != len(cases):
        raise ValueError(f"{name} : identifiants de cas en double.")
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
        # A program of the case (a script, a main) is compared too: its output and its exit status.
        behaviour += [{**p, "function": "(programme)", "args": []} for p in report["behaviour"].get("programs", []) if p["path"] in case.files]
        diagnostics = [d for f in files for d in f["diagnostics"]]
        outcomes = Counter(f["outcome"] for f in behaviour)
        observed[case.id] = {
            # A C header is not translated on its own: it goes into the files that include it.
            "status": "translated" if all(f["status"] in ("translated", "merged") for f in files) else
            next(f["status"] for f in files if f["status"] not in ("translated", "merged")),
            "errors": sorted({d["code"] for d in diagnostics if d["severity"] in ("error", "fatal")}),
            "warnings": sorted({d["code"] for d in diagnostics if d["severity"] == "warning"}),
            "compared": sum(outcomes[k] for k in ("identical", "normalized", "different")),
            **{k: outcomes[k] for k in ("identical", "normalized", "different", "not_comparable")},
            "differences": [
                {"function": f["function"], "args": f["args"], "differences": f["differences"]} for f in behaviour if f["outcome"] == "different"
            ][:5],
            "target_checks": {k: report[k]["target"]["status"] for k in ("syntax", "compilation")},
        }
        if observed[case.id]["not_comparable"] or not observed[case.id]["compared"]:
            observed[case.id]["not_compared"] = _why_not_compared(case, behaviour, report)
    return observed


def _why_not_compared(case: Case, behaviour: list[dict[str, Any]], report: dict[str, Any]) -> str:
    """What the report says about a case that was not compared: kept so that a failure can be understood afterwards."""
    reasons = [f"{f['function']} : {f.get('reason') or 'non comparable'}" for f in behaviour if f["outcome"] == "not_comparable"]
    reasons += [f"{u['element']} : {u['reason']}" for u in report.get("unverified", []) if u.get("path") in case.files]
    reasons += [
        f"{log['label']} : {log['status']}" + (f", limites {', '.join(log['limits_hit'])}" if log.get("limits_hit") else "")
        + (f", {log['message']}" if log.get("message") else "") + (f", code {log['exit_code']}" if log.get("exit_code") else "")
        for log in report.get("logs", []) if log.get("status") != "completed" or log.get("limits_hit") or log.get("exit_code")
    ]
    if not behaviour:
        reasons.append("aucun appel de fonction dans le rapport")
    return " ; ".join(dict.fromkeys(reasons))[:800]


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
        why = seen.get("not_compared")
        return False, "Comportement non comparé." + (f" {why}" if why else "")
    return True, ""


_CHUNK = 12  # single-file cases per project: projects run side by side, one process each


def _units(direction: str) -> list[list[str]]:
    """Split a direction into projects: single-file cases together by chunks, each multi-file case alone.

    C and C++ cases are always alone: their functions (f, main) would be defined twice in one program.
    """
    cases = load_catalog(direction)
    if DIRECTIONS[direction][0] in ("c", "cpp"):
        return [[c.id] for c in cases]
    single = [c.id for c in cases if len(c.files) == 1]
    return [single[i : i + _CHUNK] for i in range(0, len(single), _CHUNK)] + [[c.id] for c in cases if len(c.files) > 1]


def _run_unit(direction: str, ids: list[str], folder: Path) -> dict[str, dict[str, Any]]:
    from engine.project.service import ProjectService

    _, target, _ = DIRECTIONS[direction]
    folder.mkdir(parents=True)
    service = ProjectService(folder / "workspaces", [folder])
    wanted = set(ids)
    return _run_project([c for c in load_catalog(direction) if c.id in wanted], target, service, folder)


def _judged(direction: str, observed: dict[str, dict[str, Any]], log: Any) -> dict[str, Any]:
    source, target, _ = DIRECTIONS[direction]
    results = []
    for case in load_catalog(direction):
        passed, reason = judge(case, observed[case.id])
        results.append({
            "id": case.id, "construct": case.construct, "expect": case.expect, "expected_codes": list(case.codes),
            "passed": passed, "reason": reason, **observed[case.id],
        })
        if log:
            log(f"{'ok ' if passed else 'ÉCHEC'} {direction} {case.id} {reason}")
    return {"source": source, "target": target, "cases": results}


def run(log: Any = None, directions: tuple[str, ...] = ()) -> dict[str, Any]:
    """Run the catalogue in every direction (or those named). Requires the sandbox.

    Each project runs in its own process: they share nothing but the machine. The outcome of a
    case does not depend on the cases translated with it, so the split only changes the duration.
    """
    from sandbox import select_runner

    runner = select_runner()
    if not runner.is_isolation_available:
        raise RuntimeError(f"Suite non exécutable : aucune sandbox ({runner.status().reason}).")
    started = time.monotonic()
    chosen = directions or tuple(DIRECTIONS)
    units = [(d, ids) for d in chosen for ids in _units(d)]
    observed: dict[str, dict[str, dict[str, Any]]] = {d: {} for d in chosen}
    with tempfile.TemporaryDirectory(prefix="ct-suite-") as tmp:
        folder = Path(tmp)
        with ProcessPoolExecutor(max(1, min(len(units), (os.cpu_count() or 2) - 1))) as pool:
            futures = [(d, pool.submit(_run_unit, d, ids, folder / f"{d.replace('>', '')}-{n}")) for n, (d, ids) in enumerate(units)]
            for d, future in futures:
                observed[d].update(future.result())
        results = {d: _judged(d, observed[d], log) for d in chosen}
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
        "directions": results,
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
