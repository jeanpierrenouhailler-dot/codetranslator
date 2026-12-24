"""Analysis report and resumable multi-file translation."""

from __future__ import annotations

import ast
import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from engine.analysis.outline import ModuleOutline
from engine.core import ENGINE_VERSION
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from languages.python.outline import outline_python
from engine.families import ECMASCRIPT
from languages.typescript.validator import ProjectCheck, validate_typescript_project

from .graph import ModuleResolver, is_test_file
from .model import ProjectModel, is_blocking
from .scaffold import scaffold
from .workspace import Workspace

REPORT_DIR = "_codetranslator"


def _dependents(model: ProjectModel, broken: set[str]) -> set[str]:
    """Modules that need a broken module, directly or through other modules."""
    reverse: dict[str, set[str]] = {}
    for path, linked in model.linked.items():
        for target in linked.targets:
            reverse.setdefault(target, set()).add(path)
    found: set[str] = set()
    pending = list(broken)
    while pending:
        for path in reverse.get(pending.pop(), set()) - found - broken:
            found.add(path)
            pending.append(path)
    return found


def analysis_report(model: ProjectModel) -> dict[str, Any]:
    """Describe the project before translating it. Counts only, never a success rate."""
    generated = {path: model.generate(path) for path in model.modules}
    blocked = {p for p, (code, _) in generated.items() if code is None}
    waiting = _dependents(model, blocked)
    inventory = []
    for record in model.files:
        path = record["path"]
        item = dict(record)
        if path in generated:
            item["status"] = "blocked" if path in blocked else "depends_on_blocked" if path in waiting else "translatable"
            item["target_path"] = model.layout.paths.get(path)
        elif record["category"] == "source" and path in model.headers:
            item["status"] = "merged"  # a C or C++ header: its declarations go into each file that includes it
        elif record["category"] == "source":
            item["status"] = "already_target" if record["language"] == model.target_language else "unsupported_language"
        else:
            item["status"] = {"config": "replaced", "asset": "copied"}.get(record["category"], "excluded")
        diagnostics = generated[path][1] if path in generated else model.diagnostics.get(path, [])
        item["diagnostics"] = [d.to_dict() for d in diagnostics]
        outline = model.outlines.get(path)
        item["symbols"] = [s.to_dict() for s in outline.symbols] if outline else []
        item["test"] = path in generated and is_test_file(path)
        inventory.append(item)

    edges = model.graph.edges
    statuses = Counter(i["status"] for i in inventory)
    incompatible = Counter(
        (d["code"], d["message"]) for i in inventory for d in i["diagnostics"] if d["severity"] in ("error", "fatal")
    )
    index = model.ir_index()
    return {
        "source_language": model.source_language,
        "target_language": model.target_language,
        "engine_version": ENGINE_VERSION,
        "files": inventory,
        "languages": dict(Counter(f["language"] for f in model.files if f["language"])),
        "graph": model.graph.to_dict(),
        "dependencies": model.dependencies,
        "incompatibilities": [
            {"code": code, "message": message, "count": count} for (code, message), count in incompatible.most_common()
        ],
        "launch_scripts": model.launch_scripts,
        "diagnostics": [d.to_dict() for d in model.project_diagnostics],
        "ir": {
            "schema_version": index.schema_version, "modules": len(model.linked), "symbols": len(index.symbols),
            "relations": len(index.relations), "broken_references": index.broken_references(),
        },
        "summary": {
            "files_total": len(model.files),
            "modules": len(model.modules),
            "translatable": statuses["translatable"],
            "depends_on_blocked": statuses["depends_on_blocked"],
            "needs_intervention": statuses["blocked"],
            "imports_internal": sum(1 for e in edges if e.kind == "internal"),
            "imports_external": sum(1 for e in edges if e.kind in ("stdlib", "external")),
            "imports_unresolved": sum(1 for e in edges if e.kind == "unresolved"),
            "cycles": len(model.graph.cycles),
        },
        "operations": {
            "files_to_translate": statuses["translatable"] + statuses["depends_on_blocked"],
            "imports_to_rewrite": sum(1 for e in edges if e.kind == "internal"),
            "dependencies_to_review": sum(1 for d in model.dependencies if d["status"] in ("unresolved", "partial")),
            "files_to_fix_first": statuses["blocked"],
            "files_to_copy": statuses["copied"] + statuses["already_target"],
            "launch_scripts_to_adapt": len(model.launch_scripts),
        },
        "note": "« Traduisible » signifie : aucune construction bloquante connue. La validation du code cible reste à faire.",
    }


class TranslationCancelled(Exception):
    """Raised between two files when the user asked to stop."""


def translate_project(
    model: ProjectModel,
    workspace: Workspace,
    *,
    name: str,
    resume: bool,
    should_cancel: Callable[[], bool],
    on_progress: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Translate every module, then validate the project as a whole.

    Each generated file is cached as soon as it is ready, so a cancelled run
    resumes where it stopped. The previous target stays in place until the end.
    """
    if not resume:
        workspace.clear_results()
    order = model.order
    codes: dict[str, str | None] = {}
    diagnostics: dict[str, list[Diagnostic]] = {}
    reused = 0

    def step(stage: str, done: int, current: str | None) -> None:
        on_progress({"stage": stage, "done": done, "total": len(order), "current": current, "reused": reused})
        if should_cancel():
            raise TranslationCancelled

    supplements = repr(sorted(model.supplements.items()))
    fingerprint = "|".join(f"{f['path']}:{f['sha256']}" for f in model.files)
    for done, path in enumerate(order):
        step("translation", done, path)
        key = hashlib.sha256(f"{ENGINE_VERSION}|{model.target_language}|{path}|{fingerprint}|{supplements}".encode()).hexdigest()
        cached = workspace.read_result(key)
        if cached is not None:
            codes[path] = cached["code"]
            diagnostics[path] = [Diagnostic.from_dict(d) for d in cached["diagnostics"]]
            reused += 1
            continue
        codes[path], diagnostics[path] = model.generate(path)
        workspace.write_result(key, {"code": codes[path], "diagnostics": [d.to_dict() for d in diagnostics[path]]})
    step("validation", len(order), None)

    blocked = {p for p, code in codes.items() if code is None}
    incomplete = _dependents(model, blocked)
    passthrough = [
        f for f in model.files
        if f["sha256"] and (f["category"] == "asset" or f["category"] == "source" and f["language"] == model.target_language)
        and not f["path"].startswith(f"{REPORT_DIR}/")
    ]
    taken = {f["path"] for f in passthrough}
    targets = {p: model.layout.paths[p] for p, code in codes.items() if code is not None}
    modules = {targets[p]: codes[p] or _empty(model.target_language) for p in targets}
    ready = set(targets) - incomplete
    generated, launches = scaffold(model, ready, taken | set(modules), name)
    check = _validate(model, {**modules, **generated}, {targets[p] for p in incomplete})
    status, message, found = check.status, check.message, check.diagnostics

    owners = {t: p for p, t in targets.items()}
    invalid: set[str] = set()
    for target, problems in found.items():
        owner = owners.get(target)
        if owner is None:
            model.project_diagnostics.extend(problems)
            continue
        diagnostics[owner].extend(problems)
        if any(is_blocking(d) for d in problems):
            invalid.add(owner)
    if invalid:
        incomplete = _dependents(model, blocked | invalid)
        ready = set(targets) - incomplete - invalid
        generated, launches = scaffold(model, ready, taken | set(modules), name)
    for path in sorted(incomplete):
        missing = sorted(model.linked[path].targets & (blocked | invalid | incomplete))
        diagnostics[path].append(
            Diagnostic(
                "DEPENDS_ON_BLOCKED",
                f"Code généré, mais inutilisable tant que {', '.join(missing)} n'est pas migré.",
                DiagnosticSeverity.WARNING,
                "project",
            )
        )

    def state(path: str) -> str:
        if path in blocked:
            return "blocked"
        if path in invalid:
            return "invalid"
        return "incomplete" if path in incomplete else "translated"

    files = []
    contents: dict[str, str] = dict(generated)
    for record in model.files:
        path = record["path"]
        item: dict[str, Any] = {
            "path": path, "language": record["language"], "category": record["category"], "source_sha256": record["sha256"],
            "encoding": record["encoding"], "target_path": None, "diagnostics": [],
        }
        if path in codes:
            item["status"] = state(path)
            item["test"] = is_test_file(path)
            item["diagnostics"] = [d.to_dict() for d in diagnostics[path]]
            item["imports"] = model.linked[path].rewrites if path in model.linked else []
            item["renamed"] = model.layout.renamed.get(path)
            if path in model.supplements:
                item["supplement"] = {"elements": list(model.supplements[path].elements), **model.supplements[path].details}
            if item["status"] in ("translated", "incomplete"):
                item["target_path"] = targets[path]
                contents[targets[path]] = modules[targets[path]]
            elif item["status"] == "invalid":
                item["rejected_code"] = modules[targets[path]]
        elif path in taken:
            item.update(status="copied", target_path=path)
        elif path in model.headers:
            item["status"] = "merged"
            item["diagnostics"] = [d.to_dict() for d in model.diagnostics.get(path, [])]
        else:
            item["status"] = "replaced" if record["category"] == "config" else (
                "unsupported" if record["category"] == "source" else "excluded"
            )
            item["diagnostics"] = [d.to_dict() for d in model.diagnostics.get(path, [])]
            item["note"] = record["note"]
        files.append(item)
    workspace.replace_target(contents, {f["path"] for f in passthrough})

    counts = Counter(f["status"] for f in files)
    if not counts["translated"]:
        outcome = "blocked"
    elif counts["blocked"] or counts["invalid"] or counts["incomplete"] or counts["unsupported"] or status != "passed":
        outcome = "partial"
    else:
        outcome = "completed"
    return {
        "status": outcome,
        "source_language": model.source_language,
        "target_language": model.target_language,
        "engine_version": ENGINE_VERSION,
        "files": files,
        "generated": sorted(generated),
        "launch_scripts": launches,
        "dependencies": model.dependencies,
        "cycles": model.target_cycles,
        "diagnostics": [d.to_dict() for d in model.project_diagnostics],
        "ir_project": model.ir_index().to_dict(),
        "counts": dict(counts),
        "reused": reused,
        "validation": {
            "status": status, "message": message, "syntax_valid": {"passed": True, "failed": False}.get(status),
            "isolation": check.isolation,
            "functional_valid": None,
            "functional_note": "Équivalence fonctionnelle non prouvée : la traduction n'exécute aucun code.",
        },
    }


def _empty(language: str) -> str:
    return "export {};\n" if language in ECMASCRIPT else ""


def _validate(
    model: ProjectModel, files: dict[str, str], incomplete: set[str]
) -> ProjectCheck:
    if model.target_language == "java":
        from languages.java.validator import validate_java_project

        check = validate_java_project(files)
        found = dict(check.diagnostics)
        expected = 0
        for target in incomplete & set(found):  # classes of blocked modules are missing: already reported
            missing = [d for d in found[target] if d.metadata.get("symbol")]
            expected += len(missing)
            found[target] = [d for d in found[target] if d not in missing]
        found = {k: v for k, v in found.items() if v}
        if check.status == "failed" and not found and expected:
            return ProjectCheck("passed", f"Code valide, hormis {expected} référence(s) vers des modules bloqués.", {}, check.isolation)
        return replace(check, diagnostics=found)
    if model.target_language == "cpp":
        from languages.cpp.validator import validate_cpp_project

        check = validate_cpp_project(files)
        found = {k: v for k, v in check.diagnostics.items() if k not in incomplete}
        expected = sum(len(v) for k, v in check.diagnostics.items() if k in incomplete)
        if check.status == "failed" and not found and expected:
            # A header that includes a blocked module's header cannot compile: already reported.
            return ProjectCheck("passed", f"Code valide, hormis {expected} erreur(s) dues à des modules bloqués.", {}, check.isolation)
        return replace(check, diagnostics=found)
    if model.target_language == "kotlin":
        from languages.kotlin.validator import validate_kotlin_project

        # A file that uses a class of a blocked file is blocked too: the files compiled are complete.
        check = validate_kotlin_project(files)
        return replace(check, diagnostics={k: v for k, v in check.diagnostics.items() if k not in incomplete})
    if model.target_language == "rust":
        from languages.rust.validator import validate_rust_project

        # Only the modules listed in src/lib.rs are compiled: those of blocked modules are left out.
        check = validate_rust_project(files)
        return replace(check, diagnostics={k: v for k, v in check.diagnostics.items() if k not in incomplete})
    if model.target_language in ECMASCRIPT:
        check = validate_typescript_project(files, model.target_language)
        found = dict(check.diagnostics)
        expected = 0
        for target in incomplete & set(found):
            kept = []
            for item in found[target]:
                if item.metadata.get("tsc_code") == "TS2307":
                    expected += 1  # the blocked module is missing, which is already reported
                else:
                    kept.append(item)
            found[target] = kept
        found = {k: v for k, v in found.items() if v}
        if check.status == "failed" and not found and expected:
            return ProjectCheck("passed", f"Types valides, hormis {expected} import(s) vers des modules bloqués.", {}, check.isolation)
        return replace(check, diagnostics=found)
    return _validate_python(files, incomplete)


def _validate_python(files: dict[str, str], incomplete: set[str]) -> ProjectCheck:
    """Check syntax, then that each internal import names an existing symbol."""
    sources = {p: t for p, t in files.items() if p.endswith(".py")}
    found: dict[str, list[Diagnostic]] = {}

    def problem(path: str, message: str) -> None:
        found.setdefault(path, []).append(
            Diagnostic("TARGET_VALIDATION_ERROR", message, DiagnosticSeverity.ERROR, "python-validator")
        )

    outlines: dict[str, ModuleOutline] = {}
    for path, text in sources.items():
        try:
            ast.parse(text, filename=path)
        except SyntaxError as exc:
            problem(path, f"Ligne {exc.lineno} : {exc.msg}")
            continue
        outlines[path] = outline_python(path, text)
    resolver = ModuleResolver("python", set(sources))
    for path, outline in outlines.items():
        if path in incomplete:
            continue
        for imp in outline.imports:
            res = resolver.resolve(path, imp.specifier, imp.level)
            if res.status in ("unresolved", "external"):
                problem(path, f"Ligne {imp.line} : module '{imp.display}' introuvable.")
            elif res.status == "internal" and res.path in outlines:
                for name, _ in imp.names:
                    if outlines[res.path].symbol(name) is None and resolver.submodule(res.path, name) is None:
                        problem(path, f"Ligne {imp.line} : '{name}' absent de '{imp.display}'.")
    if found:
        return ProjectCheck("failed", f"{sum(map(len, found.values()))} erreur(s) de syntaxe ou d'import.", found)
    return ProjectCheck("passed", "Syntaxe et imports internes vérifiés (aucune exécution, types non vérifiés).", {})
