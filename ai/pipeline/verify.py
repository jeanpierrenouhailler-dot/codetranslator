"""Steps 7 to 12: an answer is worth nothing until these checks have passed."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai.safety import Surface, check_dependencies, check_references, check_safety, outline_of, reassigned, weak_points
from engine.conformance import validate_translation
from engine.conformance.cases import automatic_inputs, declared_function
from engine.diagnostics.errors import ProjectError
from engine.ir.schema import IRType
from engine.project.elements import Supplement
from engine.project.model import ProjectModel
from engine.project.translator import translate_project
from engine.project.workspace import Workspace
from sandbox import SandboxRunner

from .targets import Isolation

# Order matters: each stage is reached only if the previous ones did not fail.
CHECKS = ("format", "references", "security", "syntax", "compilation", "tests", "behaviour")
REQUIRED = CHECKS[:5]
_LEVELS = {"syntax": "syntax_valid", "compilation": "compiles", "tests": "tests_passed", "behaviour": "behaviour_matched"}


def new_checks() -> dict[str, dict[str, Any]]:
    return {name: {"status": "not_run", "messages": []} for name in CHECKS}


def level_of(checks: dict[str, dict[str, Any]]) -> str:
    """The furthest stage really reached. A stage that did not run gives nothing."""
    level = "unverified"
    for name in CHECKS:
        if checks[name]["status"] == "failed":
            break
        if checks[name]["status"] == "passed" and name in _LEVELS:
            level = _LEVELS[name]
    return level


def check_static(isolation: Isolation, answer: dict[str, Any], source: str, checks: dict[str, dict[str, Any]]) -> bool:
    model = isolation.model
    assert model is not None
    language, code = model.target_language, answer["code"]
    surface = Surface.of(source)
    taken = {s.name for s in outline_of(language, isolation.rest).symbols}
    module = model.layout.paths[isolation.path]

    def settle(name: str, problems: list[str]) -> bool:
        checks[name] = {"status": "failed" if problems else "passed", "messages": problems}
        return not problems

    # Every static problem is reported at once: they do not depend on each other.
    references = settle("references", [
        *check_references(language, code, answer, {e.name: e.kind for e in isolation.elements}, taken), *_shared_variables(isolation, code),
    ])
    security = settle("security", [
        *check_dependencies(language, code, answer, module, set(model.layout.paths.values()), surface), *check_safety(language, code, surface),
    ])
    return references and security


def _shared_variables(isolation: Isolation, code: str) -> list[str]:
    """Python copies an imported name; TypeScript keeps following the variable. No generated code can hide that."""
    model = isolation.model
    assert model is not None
    changed = reassigned(model.target_language, code, {s.name for s in model.outlines[isolation.path].symbols if s.kind == "variable"})
    problems = []
    for other, linked in model.linked.items():
        if isolation.path in linked.targets:
            imported = {name for i in model.outlines[other].imports for name, _ in i.names}
            problems += [
                f"« {name} » change pendant l'exécution et {other} l'importe : Python garde la valeur du moment de l'import, TypeScript suit la variable."
                for name in sorted(changed & imported)
            ]
    return problems


def check_in_project(
    build: Callable[[dict[str, Supplement]], ProjectModel], supplements: dict[str, Supplement], path: str, *, workspace: Workspace, name: str,
    runner: SandboxRunner, cases: list[dict[str, Any]], checks: dict[str, dict[str, Any]],
    should_cancel: Callable[[], bool], on_progress: Callable[[str], None],
) -> dict[str, Any]:
    """Translate the whole project aside with the proposal, compile it, then run it in the sandbox."""
    model = build(supplements)
    found: dict[str, Any] = {"after": None, "differences": [], "unverified": [], "environment": None}
    with tempfile.TemporaryDirectory(prefix="ct-ai-") as folder:
        trial = Workspace(Path(folder), workspace.path.name)
        trial.path.mkdir()
        trial.source = workspace.source  # only read
        on_progress("Compilation du projet avec la proposition")
        translation = translate_project(model, trial, name=name, resume=False, should_cancel=should_cancel, on_progress=lambda _: None)
        item = next(f for f in translation["files"] if f["path"] == path)
        found["after"] = item.get("rejected_code") or ((trial.target / item["target_path"]).read_text(encoding="utf-8") if item["target_path"] else None)
        problems = [d for d in item["diagnostics"] if d["severity"] in ("error", "fatal")]
        syntax = [d["message"] for d in problems if _is_syntax(d)]
        others = [d["message"] for d in problems if not _is_syntax(d)]
        checks["syntax"] = {"status": "failed" if syntax else "passed", "messages": syntax[:20]}
        if syntax:
            return found
        if translation["validation"]["status"] == "skipped":
            checks["compilation"] = {"status": "not_run", "messages": [translation["validation"]["message"]]}
            return found
        checks["compilation"] = {"status": "failed" if others or item["status"] in ("blocked", "invalid") else "passed", "messages": others[:20]}
        if checks["compilation"]["status"] == "failed":
            return found
        if item["status"] == "incomplete":
            reason = "Un module dont celui-ci dépend n'est pas encore traduit : rien ne peut être exécuté."
            checks["tests"]["messages"] = checks["behaviour"]["messages"] = [reason]
            return found
        _run(model, translation, trial, path, name, runner, cases, checks, found, should_cancel, on_progress)
    return found


def _is_syntax(diagnostic: dict[str, Any]) -> bool:
    code = str((diagnostic.get("metadata") or {}).get("tsc_code", ""))
    if code:
        return len(code) == 6 and code.startswith("TS1")
    return diagnostic["source"] == "python-validator" and "introuvable" not in diagnostic["message"] and "absent de" not in diagnostic["message"]


def _run(
    model: ProjectModel, translation: dict[str, Any], trial: Workspace, path: str, name: str, runner: SandboxRunner, cases: list[dict[str, Any]],
    checks: dict[str, dict[str, Any]], found: dict[str, Any], should_cancel: Callable[[], bool], on_progress: Callable[[str], None],
) -> None:
    try:
        report = validate_translation(
            model, translation, trial.source, trial.target, name=name, runner=runner, user_cases=cases, only=path,
            should_cancel=should_cancel, on_progress=on_progress,
        )
    except ProjectError as exc:
        checks["tests"]["messages"] = checks["behaviour"]["messages"] = [str(exc)]
        return
    found["environment"] = {"sandbox": report["environment"]["backend"]["name"], "runtimes": report["environment"]["runtimes"], "security": report["security"]}
    if report["verdict"] == "refused":
        checks["tests"]["messages"] = checks["behaviour"]["messages"] = [report["message"]]
        return
    concerned = _dependents(model, path) | {path}
    elements = set(model.supplements[path].elements)

    tested = {side: [c for c in report["tests"][side].get("cases", []) if c["name"].split("::")[0] in concerned] for side in ("source", "target")}
    source_state = {c["name"]: c["state"] for c in tested["source"]}
    broken = [f"{c['name']} : {c['message']}" for c in tested["target"] if c["state"] == "failed" and source_state.get(c["name"]) != "failed"]
    good = sum(c["state"] == "passed" for c in tested["target"])
    checks["tests"] = {
        "status": "failed" if broken else "passed" if good else "not_run",
        "messages": broken[:20] or [f"{good} test(s) du projet réussi(s)." if good else "Aucun test du projet n'utilise ces éléments."],
    }
    functions = [f for f in report["behaviour"]["functions"] if f["function"] in elements]
    programs = [p for p in report["behaviour"]["programs"] if p["path"] in concerned]
    different = [i for i in functions + programs if i["outcome"] == "different"]
    equal = [i for i in functions + programs if i["outcome"] in ("identical", "normalized")]
    same = [i for i in equal if _tells_something(i)]
    found["differences"] = [
        {"function": i.get("function", "(programme)"), "args": i.get("args"), "differences": i["differences"], "source": _seen(i["source"]), "target": _seen(i["target"])}
        for i in different[:20]
    ]
    found["unverified"] = [u for u in report["unverified"] if u["path"] == path]
    observed = {i.get("function") for i in different + same}
    found["unverified"] += [
        {"path": path, "element": name, "reason": "Ne renvoie et n'affiche rien : son effet n'a pas pu être comparé."}
        for name in sorted({i["function"] for i in equal if "function" in i} - observed)
    ]
    checks["behaviour"] = {
        "status": "failed" if different else "passed" if same else "not_run",
        "messages": [f"{len(same)} cas identique(s), {len(different)} différent(s)." if same or different else "Aucun appel n'a pu être comparé."],
    }


def _tells_something(item: dict[str, Any]) -> bool:
    """Two calls that return, print and change nothing are alike whatever the code does."""
    source = item["source"]
    if "function" not in item:
        return bool(source["stdout"] or source["file_changes"])
    return bool("error" in source or source["stdout"] or source["value"]["t"] != "null" or any(a["t"] in ("array", "object") for a in source["args_after"]))


def _seen(side: dict[str, Any]) -> dict[str, Any]:
    if "error" in side:
        return {"error": side["error"]}
    kept = {k: side[k] for k in ("value", "state", "stdout", "exit_code") if side.get(k) not in (None, "")}
    if side.get("exit_code") and side.get("stderr"):
        kept["stderr"] = side["stderr"][-1500:]
    return kept if len(json.dumps(kept)) <= 4000 else {"state": "résultat trop long"}


def _dependents(model: ProjectModel, path: str) -> set[str]:
    found: set[str] = set()
    pending = [path]
    while pending:
        current = pending.pop()
        for other, linked in model.linked.items():
            if current in linked.targets and other not in found:
                found.add(other)
                pending.append(other)
    return found


def _matches(value: Any, declared: IRType | None) -> bool:
    """A call that breaks the declared types says nothing about the translation. Unknown types are accepted."""
    if declared is None:
        return True
    if value is None:
        return declared.nullable
    if declared.name == "array":
        return isinstance(value, list) and all(_matches(v, declared.type_args[0] if declared.type_args else None) for v in value)
    if declared.name == "bool":
        return isinstance(value, bool)
    kinds: dict[str, type | tuple[type, ...]] = {"int": int, "float": (int, float), "number": (int, float), "string": str}
    expected = kinds.get(declared.name)
    return expected is None or isinstance(value, expected) and not isinstance(value, bool)


def recommended_cases(isolation: Isolation, answer: dict[str, Any]) -> list[dict[str, Any]]:
    """Calls suggested by the model: only their inputs are used, the source decides the result."""
    assert isolation.model is not None
    symbols = isolation.model.outlines[isolation.path].symbols
    functions = {s.name: declared_function(s.name, s.signature) for s in symbols if s.kind == "function" and s.exported and s.name in isolation.names}
    known = {json.dumps([name, row]) for name, f in functions.items() for row in automatic_inputs(f)[0]}
    cases = []
    for test in answer["recommended_tests"]:
        try:
            args = json.loads(test["arguments"])
        except ValueError:
            continue
        function = functions.get(test["function"])
        if function is None or not isinstance(args, list) or len(json.dumps(args)) > 20_000:
            continue
        required = sum(p.default_value is None and not p.is_variadic for p in function.parameters)
        fits = len(args) >= required and (len(args) <= len(function.parameters) or any(p.is_variadic for p in function.parameters))
        fits = fits and all(p.is_variadic or _matches(v, p.type_ref) for v, p in zip(args, function.parameters))
        key = json.dumps([test["function"], args])
        if fits and key not in known:
            known.add(key)
            cases.append({"path": isolation.path, "function": test["function"], "args": args})
    return cases


__all__ = ["CHECKS", "REQUIRED", "check_in_project", "check_static", "level_of", "new_checks", "recommended_cases", "weak_points"]
