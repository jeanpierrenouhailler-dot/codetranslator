"""Link IR modules: resolve imports to symbols and rewrite them for the target layout."""

from __future__ import annotations

import posixpath
from collections.abc import Callable
from dataclasses import dataclass, field, fields, is_dataclass, replace
from typing import Any

from engine.analysis.outline import ModuleOutline
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation
from engine.ir.project import IRModuleRelation, symbol_id
from engine.ir.schema import IRExpression, IRImport, IRImportBinding, IRModule, generate_stable_id
from engine.validation.semantics import executable, has_call, identifiers, walk

from engine.families import runtime

from .dependencies import DEMONSTRATED
from .graph import ModuleResolver, strongly_connected


@dataclass(frozen=True)
class SymbolTarget:
    """Where an imported name is really defined."""

    path: str
    name: str | None = None  # None: the module itself
    via: str | None = None


class ProjectIndex:
    """Symbol lookup across modules, following re-exports."""

    def __init__(self, outlines: dict[str, ModuleOutline], resolver: ModuleResolver) -> None:
        self.outlines = outlines
        self.resolver = resolver

    def lookup(self, path: str, name: str, seen: frozenset[tuple[str, str]] = frozenset()) -> SymbolTarget | None:
        if (path, name) in seen or path not in self.outlines:
            return None
        outline = self.outlines[path]
        symbol = outline.symbol(name)
        if symbol and (symbol.exported or self.resolver.language == "python"):
            return SymbolTarget(path, name)
        seen = seen | {(path, name)}
        if self.resolver.language == "python":
            for imp in outline.imports:
                res = self.resolver.resolve(path, imp.specifier, imp.level)
                if imp.kind == "namespace" and (imp.alias or imp.specifier) == name and res.status == "internal" and res.path:
                    return SymbolTarget(res.path, None, path)
                for original, local in imp.names:
                    if local == name and res.path is not None and res.status in ("internal", "package"):
                        found = self.member(res.path, res.status, original, seen)
                        return replace(found, via=path) if found else None
            module = self.resolver.submodule(path, name)
            if module:
                return SymbolTarget(module)
        if outline.parse_error:
            return SymbolTarget(path, name)  # unreadable file: keep the link, the file itself is reported
        return None

    def member(self, path: str, status: str, name: str, seen: frozenset[tuple[str, str]] = frozenset()) -> SymbolTarget | None:
        if status == "internal":
            return self.lookup(path, name, seen)
        module = self.resolver.submodule(path, name)
        return SymbolTarget(module) if module else None


@dataclass
class LinkedModule:
    path: str
    module: IRModule
    diagnostics: list[Diagnostic] = field(default_factory=list)
    targets: set[str] = field(default_factory=set)  # source paths this module needs
    rewrites: list[dict[str, Any]] = field(default_factory=list)
    relations: list[IRModuleRelation] = field(default_factory=list)


def _rebuild(node: Any, visit: Callable[[IRExpression], IRExpression | None]) -> Any:
    """Copy an IR tree, replacing the expressions for which `visit` returns a node."""
    if isinstance(node, tuple):
        return tuple(_rebuild(item, visit) for item in node)
    if isinstance(node, IRExpression):
        replaced = visit(node)
        if replaced is not None:
            return replaced
    if not is_dataclass(node):
        return node
    changes = {}
    for f in fields(node):
        value = getattr(node, f.name)
        if isinstance(value, tuple) or is_dataclass(value):
            new = _rebuild(value, visit)
            if new is not value:
                changes[f.name] = new
    if isinstance(node, IRExpression) and node.kind == "call" and "operands" in changes:
        changes["callee"] = ".".join(_chain(changes["operands"][0])) or node.callee
    return replace(node, **changes) if changes else node


def _chain(expr: IRExpression) -> tuple[str, ...]:
    """('app', 'utils', 'f') for `app.utils.f`, empty when not a plain dotted name."""
    if expr.kind == "identifier":
        return (expr.raw,)
    if expr.kind == "member" and len(expr.operands) == 1:
        base = _chain(expr.operands[0])
        return (*base, expr.raw) if base else ()
    return ()


def _local_names(node: Any) -> set[str]:
    """Names bound inside a function body, which hide module-level imports."""
    names: set[str] = set()
    for item in walk(node):
        kind = type(item).__name__
        if kind in ("IRParameter", "IRVariable"):
            names.add(item.name)
        elif kind in ("IRLoop", "IRException") and item.binding_name:
            names.add(item.binding_name)
        elif kind == "IRStatement" and item.kind == "assignment" and item.target and item.target.kind == "identifier":
            names.add(item.target.raw)
    return names


class ModuleLinker:
    def __init__(self, index: ProjectIndex, layout: dict[str, str], source: str, target: str) -> None:
        self.index = index
        self.layout = layout
        self.source = source
        self.target = target

    # -- helpers -----------------------------------------------------------
    def specifier(self, importer: str, imported: str) -> str:
        target = self.layout.get(imported, imported)
        if self.target == "python":
            return target.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        if self.target == "rust":  # a path from the root of the crate
            from languages.rust.generator import module_path

            return "crate::" + module_path(target)
        relative = posixpath.relpath(target, posixpath.dirname(self.layout.get(importer, importer)) or ".")
        return relative if relative.startswith(".") else f"./{relative}"

    def link(self, path: str, module: IRModule) -> LinkedModule:
        linked = LinkedModule(path=path, module=module)
        # The single-file adapters warn on every import; the linker decides instead.
        kept = [d for d in module.diagnostics if d.code != "IMPORT_NOT_RESOLVED"]
        outline = self.index.outlines[path]
        imports: dict[tuple[str, str, str | None], IRImport] = {}
        symbol_refs: dict[str, str] = {
            s.name: symbol_id(path, s.name) for s in outline.symbols
        }
        namespaces: dict[tuple[str, ...], tuple[str, str]] = {}  # dotted name -> (alias, module path)
        math_names: dict[str, str] = {}  # local name -> math member
        math_aliases: set[str] = set()
        proven = DEMONSTRATED.get((self.source, runtime(self.target)), {})  # JavaScript: same runtime as TypeScript
        taken = {n for n in _local_names(module)} | set(symbol_refs) | {
            b.local_name for i in module.imports for b in i.bindings
        }

        def error(code: str, message: str, location: SourceLocation | None, hint: str | None = None) -> None:
            linked.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.ERROR, "linker", location, hint))

        def add(kind: str, target_path: str, imp: IRImport, binding: IRImportBinding | None, alias: str | None, via: str | None) -> None:
            linked.targets.add(target_path)
            linked.relations.append(
                IRModuleRelation(path, target_path, binding.symbol_ref if binding else None, via)
            )
            key = (kind, target_path, alias)
            current = imports.get(key)
            if current is None:
                current = IRImport(
                    id=generate_stable_id("imp", f"{kind}:{target_path}:{alias}", path),
                    source=imp.source, alias=alias, import_kind=kind, is_relative=imp.is_relative, level=imp.level,
                    location=imp.location, resolved_path=target_path, target_specifier=self.specifier(path, target_path),
                )
            if binding is not None and binding not in current.bindings:
                current = replace(
                    current, bindings=(*current.bindings, binding), symbols=(*current.symbols, binding.name)
                )
            imports[key] = current

        for imp in module.imports:
            res = self.index.resolver.resolve(path, imp.source, imp.level)
            shown = "." * imp.level + imp.source
            before = set(imports)
            if res.status in ("stdlib", "external"):
                members = {b.name for b in imp.bindings}
                if imp.import_kind == "namespace":
                    members |= set(outline.used_members.get(imp.alias or imp.source, ()))
                known = proven.get(imp.source)
                missing = sorted(members - set(known or {}))
                if known is None or missing:
                    what = f"{shown} ({', '.join(missing)})" if known is not None else shown
                    error(
                        "DEPENDENCY_NO_EQUIVALENT",
                        f"La dépendance '{what}' n'a pas d'équivalent {self.target} démontré.",
                        imp.location,
                        "Intervention humaine requise : aucune bibliothèque n'est substituée automatiquement.",
                    )
                elif imp.source == "math":
                    if imp.import_kind == "namespace":
                        math_aliases.add(imp.alias or "math")
                    math_names.update({b.local_name: b.name for b in imp.bindings})
                linked.rewrites.append(
                    {"source": shown, "line": imp.location.start.line if imp.location else 0, "kind": res.status,
                     "target": None if known is None or missing else "remplacé par les primitives du langage cible"}
                )
                continue
            if res.status == "unresolved" or res.path is None or res.status == "package" and not imp.bindings:
                error("IMPORT_UNRESOLVED", f"L'import '{shown}' ne correspond à aucun fichier du projet.", imp.location)
                continue
            if imp.import_kind == "default":
                error("UNSUPPORTED_CONSTRUCT", "Les exports par défaut ne sont pas pris en charge.", imp.location)
                continue
            if imp.import_kind == "side_effect":
                add("side_effect", res.path, imp, None, None, None)
            elif imp.import_kind == "namespace":
                dotted = tuple((imp.alias or imp.source).split("."))
                alias = dotted[0] if len(dotted) == 1 else "_".join(dotted)
                while len(dotted) > 1 and alias in taken:
                    alias += "_"
                namespaces[dotted] = (alias, res.path)
                symbol_refs[alias] = generate_stable_id("module", "", res.path)
                add("namespace", res.path, imp, None, alias, None)
            for binding in imp.bindings:
                if binding.name == "*":
                    error("UNSUPPORTED_CONSTRUCT", f"'from {shown} import *' : les noms importés ne sont pas établis.", imp.location)
                    continue
                found = self.index.member(res.path, res.status, binding.name)
                if found is None:
                    error("SYMBOL_NOT_FOUND", f"'{binding.name}' est introuvable dans '{shown}'.", imp.location)
                elif found.name is None:
                    namespaces[(binding.local_name,)] = (binding.local_name, found.path)
                    symbol_refs[binding.local_name] = generate_stable_id("module", "", found.path)
                    add("namespace", found.path, imp, None, binding.local_name, found.via)
                else:
                    ref = symbol_id(found.path, found.name)
                    symbol_refs[binding.local_name] = ref
                    add("symbols", found.path, imp, IRImportBinding(found.name, binding.local_name, ref), None, found.via)
            for key in set(imports) - before:
                linked.rewrites.append(
                    {"source": shown, "line": imp.location.start.line if imp.location else 0, "kind": "internal",
                     "target": imports[key].target_specifier}
                )

        used_namespace_members: dict[str, set[tuple[str, SourceLocation | None]]] = {}

        def rewriter(hidden: set[str]) -> Callable[[IRExpression], IRExpression | None]:
            def visit(expr: IRExpression) -> IRExpression | None:
                chain = _chain(expr)
                if not chain or chain[0] in hidden:
                    return expr if chain else None
                if chain[0] in math_names and len(chain) == 1:
                    return _member(expr, "math", math_names[chain[0]])
                if chain[0] in math_aliases and len(chain) == 2:
                    return _member(expr, "math", chain[1])
                for size in range(len(chain), 0, -1):
                    if chain[:size] in namespaces:
                        alias, _ = namespaces[chain[:size]]
                        rebuilt = replace(expr, kind="identifier", raw=alias, operands=(), target_ref=symbol_refs[alias])
                        for depth, part in enumerate(chain[size:]):
                            if depth == 0:
                                used_namespace_members.setdefault(alias, set()).add((part, expr.location))
                            rebuilt = replace(expr, kind="member", raw=part, operands=(rebuilt,))
                        return rebuilt
                if len(chain) == 1:
                    return replace(expr, target_ref=symbol_refs.get(chain[0]))
                return None

            return visit

        def _member(expr: IRExpression, base: str, name: str) -> IRExpression:
            root = IRExpression(id=f"{expr.id}_base", kind="identifier", raw=base, location=expr.location)
            return replace(expr, kind="member", raw=name, operands=(root,))

        top = rewriter(set())
        entry_visit = rewriter(_local_names(module.entry_statements))
        if self.source in ("java", "csharp"):  # the front end resolved every class itself; its calls name their callee, not an operand
            top = entry_visit = lambda expr: expr
        new_imports = list(imports.values())
        if math_names or math_aliases:
            new_imports.append(IRImport(id=generate_stable_id("imp", "math", path), source="math", import_kind="namespace"))
        functions = module.functions if self.source in ("java", "csharp") else tuple(_rebuild(fn, rewriter(_local_names(fn))) for fn in module.functions)
        module = replace(
            module,
            dependencies=(),
            functions=functions,
            constants=_rebuild(module.constants, top),
            variables=_rebuild(module.variables, top),
            statements=_rebuild(module.statements, top),
            entry_statements=_rebuild(module.entry_statements, entry_visit),
            diagnostics=tuple(kept),
        )

        by_alias = {alias: target for alias, target in namespaces.values()}
        for alias, used in used_namespace_members.items():
            for name, location in sorted(used, key=lambda m: m[0]):
                found = self.index.lookup(by_alias[alias], name)
                if found is None:
                    error("SYMBOL_NOT_FOUND", f"'{name}' est introuvable dans le module '{alias}'.", location)
                elif found.path != by_alias[alias] or found.name is None:
                    error(
                        "REEXPORT_UNSUPPORTED",
                        f"'{alias}.{name}' passe par un module qui réexporte ce nom.",
                        location,
                        f"Importez '{name}' directement depuis le module qui le définit.",
                    )
                else:
                    linked.relations.append(IRModuleRelation(path, found.path, symbol_id(found.path, name)))
        linked.module = replace(module, imports=tuple(new_imports))
        return linked


def link_project(
    modules: dict[str, IRModule], index: ProjectIndex, layout: dict[str, str], source: str, target: str
) -> tuple[dict[str, LinkedModule], list[list[str]], list[str]]:
    """Link every module; returns modules, target-side cycles and a dependency-first order."""
    linker = ModuleLinker(index, layout, source, target)
    linked = {path: linker.link(path, module) for path, module in modules.items()}
    edges = {path: m.targets & set(linked) for path, m in linked.items()}
    components = strongly_connected(sorted(linked), edges)
    cycles = [c for c in components if len(c) > 1 or c[0] in edges[c[0]]]

    needed: dict[str, set[str]] = {}
    ids = {symbol_id(p, s.name): (p, s.name) for p, o in index.outlines.items() for s in o.symbols}
    for item in linked.values():
        for relation in item.relations:
            if relation.symbol_ref in ids:
                owner, name = ids[relation.symbol_ref]
                needed.setdefault(owner, set()).add(name)
    for path, item in linked.items():
        names = needed.get(path, set())
        module = item.module
        item.module = replace(
            module,
            functions=tuple(replace(f, exported=True) if f.name in names else f for f in module.functions),
            constants=tuple(replace(c, exported=True) if c.name in names else c for c in module.constants),
            variables=tuple(replace(v, exported=True) if v.name in names else v for v in module.variables),
        )
    for cycle in cycles:
        for path in cycle:
            _secure_cycle(linked[path], set(cycle), target)
    return linked, cycles, [n for c in components for n in c]


def _secure_cycle(item: LinkedModule, cycle: set[str], target: str) -> None:
    """Keep a cycle only when no member needs another one while it is being loaded."""
    module = item.module
    cyclic = [i for i in module.imports if i.resolved_path in cycle]
    names = {b.local_name for i in cyclic for b in i.bindings} | {i.alias for i in cyclic if i.alias}
    eager = [c.value for c in module.constants] + [v.initializer for v in module.variables if v.initializer]
    eager += [p.default_value for f in module.functions for p in f.parameters if p.default_value]
    reason = None
    if executable(module.statements):
        reason = "il exécute des instructions à son chargement"
    elif any(identifiers(e) & names or has_call(e) for e in eager):
        reason = "une de ses valeurs initiales dépend d'un autre module du cycle"
    elif any(i.import_kind == "side_effect" for i in cyclic):
        reason = "il importe un module du cycle pour ses effets de bord"
    if reason:
        item.diagnostics.append(
            Diagnostic(
                "CYCLE_UNSAFE",
                f"Ce module appartient à un cycle d'imports ({' ↔ '.join(sorted(cycle))}) et {reason} : "
                "l'ordre d'initialisation cible n'est pas garanti.",
                DiagnosticSeverity.ERROR,
                "linker",
                hint="Extrayez les éléments partagés dans un module indépendant.",
            )
        )
        return
    item.diagnostics.append(
        Diagnostic(
            "CIRCULAR_IMPORT",
            f"Cycle d'imports conservé : {' ↔ '.join(sorted(cycle))}.",
            DiagnosticSeverity.WARNING,
            "linker",
        )
    )
    if target == "python":
        item.module = replace(
            module, imports=tuple(replace(i, deferred=True) if i in cyclic else i for i in module.imports)
        )
