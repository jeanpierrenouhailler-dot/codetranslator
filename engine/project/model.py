"""In-memory view of an imported project, shared by analysis and translation."""

from __future__ import annotations

import json
import posixpath
import re
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from engine.analysis import AnalysisRequest, AnalysisResult
from engine.analysis.outline import ModuleOutline
from engine.core import TranslationEngine
from engine.diagnostics.errors import ProjectError
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.project import IRProject, IRSymbol, symbol_id

from .dependencies import ExternalDependency, normalize, package_name, read_declared
from .elements import Element, Supplement, hide, insert_supplement, split_elements, visible_outline
from .graph import DependencyGraph, ModuleResolver, build_graph, is_test_file
from .importer import decode_source
from .linker import LinkedModule, ProjectIndex, link_project
from .naming import TargetLayout, plan_layout

# Targets of each source language, the default first.
TARGETS = {
    "python": ("typescript", "javascript", "java", "cpp", "rust"), "typescript": ("python",), "javascript": ("typescript",),
    "c": ("rust",), "cpp": ("rust",), "ruby": ("python",), "perl": ("python",), "java": ("kotlin", "python"),
    "php": ("python",), "r": ("python",), "matlab": ("python",), "csharp": ("java", "python"),
}
# Headers of C and C++: read with the files that include them, never translated on their own.
HEADER_EXTENSIONS = {"c": (".h",), "cpp": (".h", ".hpp", ".hh")}
BLOCKING = (DiagnosticSeverity.ERROR, DiagnosticSeverity.FATAL)


def is_blocking(diagnostic: Diagnostic) -> bool:
    return diagnostic.severity in BLOCKING


@dataclass
class ProjectModel:
    engine: TranslationEngine
    files: list[dict[str, Any]]
    source_language: str
    target_language: str
    texts: dict[str, str] = field(default_factory=dict)
    outlines: dict[str, ModuleOutline] = field(default_factory=dict)
    analyses: dict[str, AnalysisResult] = field(default_factory=dict)
    configs: dict[str, str] = field(default_factory=dict)
    diagnostics: dict[str, list[Diagnostic]] = field(default_factory=dict)
    project_diagnostics: list[Diagnostic] = field(default_factory=list)
    layout: TargetLayout = field(default_factory=TargetLayout)
    linked: dict[str, LinkedModule] = field(default_factory=dict)
    target_cycles: list[list[str]] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    dependencies: list[dict[str, Any]] = field(default_factory=list)
    launch_scripts: list[dict[str, Any]] = field(default_factory=list)
    supplements: dict[str, Supplement] = field(default_factory=dict)
    elements: dict[str, list[Element]] = field(default_factory=dict)
    graph: DependencyGraph = field(init=False)

    @property
    def modules(self) -> list[str]:
        """Translated files. A C or C++ header is not one: its declarations go into each file that includes it."""
        headers = HEADER_EXTENSIONS.get(self.source_language, ())
        return [
            f["path"] for f in self.files if f["category"] == "source" and f["language"] == self.source_language
            and not f["path"].endswith(headers)
        ]

    @property
    def headers(self) -> dict[str, str]:
        """C and C++ headers of the project, with their text."""
        headers = HEADER_EXTENSIONS.get(self.source_language)
        if not headers:
            return {}
        return {p: t for p, t in self.texts.items() if p.endswith(headers)}

    def rust_generator(self) -> Any:
        """Python -> Rust in a project: every module of the crate, by its path (crate::pkg::m), for the signatures."""
        from languages.rust.from_python import PythonRustGenerator
        from languages.rust.generator import module_path

        peers = {"crate::" + module_path(self.layout.paths[p]): linked.module for p, linked in self.linked.items() if p in self.layout.paths}
        return PythonRustGenerator(standalone=False, peers=peers)

    def report(self, path: str, code: str, message: str, severity: DiagnosticSeverity, hint: str | None = None) -> None:
        self.diagnostics.setdefault(path, []).append(Diagnostic(code, message, severity, "project", hint=hint))

    def generate(self, path: str) -> tuple[str | None, list[Diagnostic]]:
        """Generate the target code of one module, with every diagnostic concerning it."""
        diagnostics = list(self.diagnostics.get(path, []))
        linked = self.linked.get(path)
        if linked is None:
            return None, diagnostics
        diagnostics += [*linked.module.diagnostics, *linked.diagnostics]
        module = linked.module
        if self.target_language == "java" and self.source_language == "python" and path in self.layout.paths:  # the class takes the name of its file
            module = replace(module, name=posixpath.basename(self.layout.paths[path]).removesuffix(".java"))
        if any(is_blocking(d) for d in diagnostics):
            # Still run the equivalence rules, so one pass reports every problem.
            _, more = self.engine.generate_module(module, self.target_language, self._provided(path))
            return None, diagnostics + more
        code, more = self.engine.generate_module(module, self.target_language, self._provided(path))
        if code is not None and self.target_language == "cpp":
            # In a project, main() belongs to the launchers: the header is generated again without it.
            from languages.cpp.generator import CppGenerator

            code = CppGenerator(program=False).generate(module)[0]
        if code is not None and self.target_language == "rust" and self.source_language == "python":
            # In a project, the modules share src/pyrt.rs instead of each carrying its own, and a call to a function
            # of another module gives the default values it omits: the generator reads that module's signatures.
            code, found = self.rust_generator().generate(module)
            known = {(d.code, d.message) for d in more}
            more = [*more, *(d for d in found if (d.code, d.message) not in known)]
            if any(is_blocking(d) for d in more):
                return None, diagnostics + more
        supplement = self.supplements.get(path)
        if code is not None and supplement is not None and supplement.code:
            code = insert_supplement(self.target_language, code, supplement)
        return code, diagnostics + more

    def _provided(self, path: str) -> frozenset[str]:
        """Names a supplement defines. Classes are left out: calling one needs `new` in TypeScript only."""
        supplement = self.supplements.get(path)
        return frozenset(
            e.name for e in self.elements.get(path, []) if supplement and e.name in supplement.elements and e.kind in ("function", "constant", "variable")
        )

    def ir_index(self) -> IRProject:
        return IRProject(
            source_language=self.source_language,
            target_language=self.target_language,
            module_paths=tuple(self.modules),
            symbols=tuple(
                IRSymbol(symbol_id(p, s.name), s.name, s.kind, p, s.line, s.exported)
                for p, o in sorted(self.outlines.items())
                for s in o.symbols
            ),
            relations=tuple(r for p in sorted(self.linked) for r in self.linked[p].relations),
        )


def choose_languages(files: list[dict[str, Any]], target: str | None) -> tuple[str, str]:
    headers = (".h", ".hpp", ".hh")  # a header is not a module: it does not choose the language of the project
    counts = {lang: sum(1 for f in files if f["category"] == "source" and f["language"] == lang and not f["path"].endswith(headers))
              for lang in TARGETS}
    if target:
        sources = [lang for lang, targets in TARGETS.items() if target in targets]
        if not sources:
            raise ProjectError(f"Langage cible non pris en charge : {target}", code="TARGET_UNSUPPORTED")
        return max(sources, key=lambda lang: counts[lang]), target
    source = max(counts, key=lambda lang: (counts[lang], lang == "python"))
    return source, TARGETS[source][0]


def build_model(
    engine: TranslationEngine, source_dir: Path, files: list[dict[str, Any]], target: str | None,
    supplements: dict[str, Supplement] | None = None,
) -> ProjectModel:
    source_language, target_language = choose_languages(files, target)
    model = ProjectModel(engine, files, source_language, target_language, supplements=dict(supplements or {}))
    adapter = engine.registry.get(source_language)
    _load(model, source_dir)
    analyzed: dict[str, str] = {}

    for path in model.modules:
        if path not in model.texts:
            model.outlines[path] = ModuleOutline(path=path, parse_error="fichier non lisible")
            continue
        outline = adapter.outline(path, model.texts[path])
        assert outline is not None
        text = model.texts[path]
        model.elements[path] = split_elements(source_language, text, outline)
        if path in model.supplements:
            hidden = [e for e in model.elements[path] if e.name in model.supplements[path].elements]
            text = hide(text, hidden)
            reduced = adapter.outline(path, text)
            assert reduced is not None
            outline = visible_outline(outline, reduced)
        model.outlines[path] = outline
        analyzed[path] = text
        model.analyses[path] = engine.analyze(AnalysisRequest(source_language, path, text))

    if source_language == "cpp":
        _header_structures(model, adapter)
    resolver = ModuleResolver(source_language, set(model.modules), _tsconfig_aliases(model.configs), frozenset(model.headers))
    if source_language == "csharp":  # a class is found by its namespace, whatever the file that declares it
        from languages.csharp.frontend import symbol_index

        resolver.symbols = symbol_index({p: model.texts[p] for p in model.modules if p in model.texts})
    together = getattr(adapter, "parse_project_to_ir", None)
    if callable(together):  # a language whose modules are typed together (JavaScript: calls between modules)
        def internal(importer: str, specifier: str) -> str | None:
            found = resolver.resolve(importer, specifier)
            return found.path if found.status == "internal" else None
        if source_language in ("c", "cpp"):
            model.analyses.update(together(analyzed, internal, headers=model.headers))
        elif source_language == "csharp":  # the classes another namespace may use depend on the target language
            model.analyses.update(together(analyzed, internal, target=target_language))
        else:
            model.analyses.update(together(analyzed, internal))
    for path, result in model.analyses.items():
        if result.ir_module is None or result.metadata.get("blocked"):
            model.diagnostics.setdefault(path, []).extend(
                d for d in result.diagnostics if d.code != "IMPORT_NOT_RESOLVED"
            )

    entries = _launch_scripts(model, resolver)
    model.graph = build_graph(model.outlines, resolver, entries)
    occupied = {f["path"] for f in files if f["sha256"] and (f["category"] == "asset" or f["language"] == target_language)}
    names = {p: r.ir_module.name for p, r in model.analyses.items() if r.ir_module is not None}
    model.layout = plan_layout(model.modules, source_language, occupied, target_language, names)
    for path, other in model.layout.collisions.items():
        model.report(path, "TARGET_PATH_COLLISION", f"Le fichier cible entrerait en conflit avec celui de '{other}'.",
                     DiagnosticSeverity.ERROR, "Renommez l'un des deux fichiers source.")
    for path, reason in model.layout.renamed.items():
        if path in model.layout.paths:
            model.report(path, "MODULE_RENAMED", f"{reason} : devient '{model.layout.paths[path]}'.", DiagnosticSeverity.INFO)

    parsed = {
        p: r.ir_module for p, r in model.analyses.items() if r.ir_module is not None and not r.metadata.get("blocked")
    }
    index = ProjectIndex(model.outlines, resolver)
    model.linked, model.target_cycles, _ = link_project(parsed, index, model.layout.paths, source_language, target_language)
    model.order = model.graph.order
    _dependencies(model, resolver)
    _package_side_effects(model)
    return model


def _header_structures(model: ProjectModel, adapter: Any) -> None:
    """C++: a structure of a header is defined, in Rust, by the .cpp file of the same name; other files import it from there."""
    for header, text in model.headers.items():
        stem = posixpath.splitext(header)[0]
        owner = next((stem + e for e in (".cpp", ".cc", ".cxx") if stem + e in model.outlines), None)
        if owner is None:
            continue
        found = [s for s in adapter.outline(header, text).symbols if s.kind == "class"]
        known = {s.name for s in model.outlines[owner].symbols}
        added = tuple(s for s in found if s.name not in known)
        if added:
            model.outlines[owner] = replace(model.outlines[owner], symbols=(*model.outlines[owner].symbols, *added))


def _load(model: ProjectModel, source_dir: Path) -> None:
    for record in model.files:
        path, language = record["path"], record["language"]
        if record["category"] not in ("source", "config") or not record["sha256"]:
            if record["category"] == "oversized" and language == model.source_language:
                record["category"] = "source"  # keep it in the graph as an unreadable module
                model.report(path, "FILE_TOO_LARGE", record["note"], DiagnosticSeverity.ERROR)
            continue
        try:
            text, encoding = decode_source((source_dir / path).read_bytes(), language)
        except (UnicodeDecodeError, LookupError) as exc:
            model.report(
                path, "ENCODING_UNSUPPORTED", f"Texte illisible : {exc}.",
                DiagnosticSeverity.ERROR if record["category"] == "source" else DiagnosticSeverity.WARNING,
                "Convertissez le fichier en UTF-8 ou déclarez son encodage.",
            )
            continue
        if record["category"] == "config":
            model.configs[path] = text
            continue
        if language == model.source_language or language == "c" and path.endswith(HEADER_EXTENSIONS.get(model.source_language, ())):
            model.texts[path] = text  # a C++ project may include a C-style header (.h)
            if encoding not in ("utf-8", "utf-8-sig"):
                model.report(path, "ENCODING_CONVERTED", f"Encodage {encoding} converti en UTF-8.", DiagnosticSeverity.INFO)
        elif language != model.target_language:
            model.report(path, "LANGUAGE_UNSUPPORTED", f"Langage '{language}' hors du périmètre de la migration.",
                         DiagnosticSeverity.WARNING)


def _tsconfig_aliases(configs: dict[str, str]) -> tuple[str, ...]:
    aliases: list[str] = []
    for path, text in configs.items():
        if not path.rsplit("/", 1)[-1].startswith("tsconfig"):
            continue
        # tsconfig allows comments, so only the keys of `paths` are extracted.
        block = re.search(r'"paths"\s*:\s*\{(.*?)\}', text, re.S)
        if block:
            aliases += [k.rstrip("*") for k in re.findall(r'"([^"]+)"\s*:', block.group(1))]
    return tuple(aliases)


def _launch_scripts(model: ProjectModel, resolver: ModuleResolver) -> dict[str, str]:
    """Collect how the source project is started; returns entry modules."""
    entries: dict[str, str] = {}
    for path, text in sorted(model.configs.items()):
        name = path.rsplit("/", 1)[-1].lower()
        here = posixpath.dirname(path)
        try:
            if name == "pyproject.toml" and model.source_language == "python":
                for script, ref in (tomllib.loads(text).get("project", {}).get("scripts") or {}).items():
                    module, _, function = str(ref).partition(":")
                    found = resolver.resolve(posixpath.join(here, "pyproject.py"), module)
                    internal = found.path if found.status == "internal" else None
                    if internal:
                        entries[internal] = f"Script '{script}' de {path}"
                    model.launch_scripts.append(
                        {"name": str(script), "origin": path, "command": str(ref), "module": internal, "function": function or None}
                    )
            elif name == "package.json" and model.source_language in ("typescript", "javascript"):
                data = json.loads(text)
                commands = {**(data.get("scripts") or {})}
                if isinstance(data.get("main"), str):
                    commands["(main)"] = data["main"]
                for script, command in commands.items():
                    internal = _script_module(str(command), here, resolver)
                    if internal and not is_test_file(internal):
                        entries[internal] = f"Script '{script}' de {path}"
                    model.launch_scripts.append(
                        {"name": str(script), "origin": path, "command": str(command), "module": internal, "function": None}
                    )
            elif name in ("makefile", "dockerfile", "procfile", "docker-compose.yml", "docker-compose.yaml") or re.search(r"\.(sh|bat|ps1)$", name):
                model.launch_scripts.append(
                    {"name": path, "origin": path, "command": "(fichier)", "module": None, "function": None}
                )
        except (ValueError, AttributeError) as exc:
            model.report(path, "CONFIG_UNREADABLE", f"Configuration illisible : {exc}", DiagnosticSeverity.WARNING)
    return entries


def _script_module(command: str, here: str, resolver: ModuleResolver) -> str | None:
    for word in re.findall(r"[\w./@-]+\.(?:ts|js)\b", command):
        path = posixpath.normpath(posixpath.join(here, word))
        source = re.sub(r"\.js$", ".ts", path)
        options = [path, source, *(re.sub(r"(^|/)(dist|build|out|lib)/", rf"\1{d}", source, count=1) for d in ("src/", ""))]
        for option in options:
            if option in resolver.paths:
                return option
    return None


def _dependencies(model: ProjectModel, resolver: ModuleResolver) -> None:
    declared, problems = read_declared(model.source_language, model.configs)
    for problem in problems:
        model.project_diagnostics.append(
            Diagnostic("CONFIG_UNREADABLE", f"Manifeste de dépendances illisible : {problem}", DiagnosticSeverity.WARNING, "project")
        )
    found: dict[str, ExternalDependency] = {}
    for path, outline in sorted(model.outlines.items()):
        for imp in outline.imports:
            res = resolver.resolve(path, imp.specifier, imp.level)
            if res.status not in ("stdlib", "external"):
                continue
            name = package_name(model.source_language, imp.specifier)
            dep = found.setdefault(imp.specifier, ExternalDependency(name, imp.specifier, res.status))
            dep.files.add(path)
            dep.members |= {n for n, _ in imp.names if n != "default"}
            for local in [imp.alias or imp.specifier] + [local for n, local in imp.names if n == "default"]:
                if imp.kind in ("namespace", "default", "symbols"):
                    dep.members |= set(outline.used_members.get(local, ())) if imp.kind != "symbols" else set()
            key = normalize(name) if model.source_language == "python" else name
            if key in declared:
                dep.declared, dep.declared_version = True, declared[key]
    model.dependencies = [d.evaluate(model.source_language, model.target_language) for _, d in sorted(found.items())]
    used = {normalize(d["name"]) if model.source_language == "python" else d["name"] for d in model.dependencies}
    for entry in model.dependencies:
        if not entry["declared"]:
            model.project_diagnostics.append(
                Diagnostic(
                    "DEPENDENCY_UNDECLARED",
                    f"'{entry['name']}' est importé mais absent des manifestes : paquet non déclaré ou fichier manquant.",
                    DiagnosticSeverity.WARNING, "project",
                )
            )
    for name, version in sorted(declared.items()):
        if name not in used:
            model.dependencies.append(
                {"name": name, "specifier": name, "scope": "external", "members_used": [], "files": [], "declared": True,
                 "declared_version": version, "status": "unused", "replacements": {}, "unproven_members": [], "candidate": None}
            )


def _package_side_effects(model: ProjectModel) -> None:
    for path, outline in model.outlines.items():
        if path.endswith("__init__.py") and outline.has_top_level_code:
            model.report(
                path, "PACKAGE_INIT_SIDE_EFFECT",
                "Python exécute ce fichier à chaque import du paquet ; TypeScript ne le fera que s'il est importé explicitement.",
                DiagnosticSeverity.WARNING,
            )
