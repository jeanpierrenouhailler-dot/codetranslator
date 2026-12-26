"""Dependency graph between project modules and external packages."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import Any

from engine.analysis.outline import ModuleOutline, RawImport

from .dependencies import is_stdlib, package_name


@dataclass(frozen=True)
class Resolution:
    status: str  # internal | package | stdlib | external | unresolved | header (C: a header of the project, no module)
    path: str | None = None  # internal module path, or directory for a bare package


class ModuleResolver:
    """Resolve import specifiers to project files without running the project."""

    def __init__(self, language: str, paths: set[str], aliases: tuple[str, ...] = (), headers: frozenset[str] = frozenset()) -> None:
        self.language = language
        self.paths = paths
        self.headers = headers  # C: headers (.h) of the project, which are not modules
        self.aliases = aliases  # tsconfig `paths` prefixes, which are recognized but not followed
        self.dirs = {"" if d == "." else d for p in paths for d in _ancestors(p)}
        self.symbols: dict[str, str] = {}  # C#: qualified class name -> file (languages/csharp/frontend.symbol_index)

    def resolve(self, importer: str, specifier: str, level: int = 0) -> Resolution:
        if self.language == "python":
            return self._python(importer, specifier, level)
        if self.language in ("c", "cpp"):
            return self._c(importer, specifier)
        if self.language == "ruby":
            return self._ruby(importer, specifier)
        if self.language == "perl":
            return self._perl(specifier)
        if self.language == "php":
            return self._php(importer, specifier)
        if self.language == "r":  # source("lib/x.R"): from the folder where the program runs, the root of the project
            from languages.r.frontend import resolve_source

            path = resolve_source(self.paths, specifier)
            return Resolution("internal", path) if path else Resolution("unresolved")
        if self.language == "matlab":  # a name called: name.m in the root folder of the project, or a function of MATLAB
            from languages.matlab.frontend import resolve_function

            status, path = resolve_function(self.paths, specifier)
            return Resolution(status, path)
        if self.language == "csharp":
            from languages.csharp.frontend import resolve_csharp

            status, path = resolve_csharp(self.symbols, importer, specifier)
            return Resolution(status, path)
        if self.language == "java":
            from languages.java.source.frontend import resolve_java

            status, path = resolve_java(self.paths, importer, specifier)
            return Resolution(status, path)
        return self._typescript(importer, specifier)

    def _ruby(self, importer: str, specifier: str) -> Resolution:
        """`require_relative "util"`: util.rb, from the folder of the file that requires it."""
        base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), specifier))
        if base.startswith(".."):
            return Resolution("unresolved")
        for candidate in (base, base + ".rb"):
            if candidate in self.paths and candidate.endswith(".rb"):
                return Resolution("internal", candidate)
        return Resolution("unresolved")

    def _perl(self, specifier: str) -> Resolution:
        """A module of a Perl project: its path (from the IR), or `lib;.;Name::Sub` (the folders of use lib, then the package),
        from the root of the project as perl finds it in @INC."""
        if specifier in self.paths and specifier.endswith(".pm"):
            return Resolution("internal", specifier)
        *folders, module = specifier.split(";")
        relative = module.replace("::", "/") + ".pm"
        for folder in folders:
            candidate = posixpath.normpath(posixpath.join(folder, relative))
            if candidate in self.paths and not candidate.startswith(".."):
                return Resolution("internal", candidate)
        return Resolution("unresolved")

    def _php(self, importer: str, specifier: str) -> Resolution:
        """require_once 'lib/x.php': from the root of the project (where the program runs), then from the folder of the file;
        the IR and the outline give __DIR__ . '/x.php' as a path from the root."""
        for candidate in (specifier, posixpath.join(posixpath.dirname(importer), specifier)):
            normal = posixpath.normpath(candidate)
            if normal in self.paths and normal.endswith(".php") and not normal.startswith(".."):
                return Resolution("internal", normal)
        return Resolution("unresolved")

    def _c(self, importer: str, specifier: str) -> Resolution:
        """`<stdio.h>`: a system header. `"util.h"`: from the folder of the file, then from the root (-I .).

        A header is paired with the .c file of the same name, which defines what it declares. The
        IR of a C file imports the .c files whose functions it calls (`util.c`).
        """
        if specifier.startswith("<"):
            return Resolution("stdlib" if is_stdlib(self.language, specifier) else "external")
        sources = (".c",) if self.language == "c" else (".cpp", ".cc", ".cxx")
        headers = (".h",) if self.language == "c" else (".h", ".hpp", ".hh")
        for base in (posixpath.join(posixpath.dirname(importer), specifier), specifier):
            path = posixpath.normpath(base)
            if path.startswith(".."):
                continue
            if path in self.paths:
                return Resolution("internal", path)
            if path.endswith(headers):
                stem = posixpath.splitext(path)[0]
                for paired in (stem + e for e in sources):
                    if paired in self.paths and paired != importer:
                        return Resolution("internal", paired)
                if path in self.headers:
                    return Resolution("header", path)
        return Resolution("unresolved")

    def _python_module(self, base: str) -> Resolution | None:
        for candidate in (f"{base}/__init__.py" if base else "__init__.py", f"{base}.py"):
            if candidate in self.paths:
                return Resolution("internal", candidate)
        return Resolution("package", base) if base in self.dirs and base else None

    def _python(self, importer: str, specifier: str, level: int) -> Resolution:
        here = posixpath.dirname(importer)
        dotted = specifier.replace(".", "/")
        if level:
            base = here
            for _ in range(level - 1):
                if not base:
                    return Resolution("unresolved")
                base = posixpath.dirname(base)
            full = posixpath.join(base, dotted) if dotted else base
            if not full:
                return Resolution("internal", "__init__.py") if "__init__.py" in self.paths else Resolution("package", "")
            return self._python_module(full) or Resolution("unresolved")
        # sys.path candidates: project root, src layout, then the script's own folder.
        roots = ["", "src"] + ([here] if f"{here}/__init__.py" not in self.paths else [])
        top = dotted.split("/")[0]
        owned = False
        for root in dict.fromkeys(roots):
            found = self._python_module(posixpath.join(root, dotted))
            if found:
                return found
            owned = owned or self._python_module(posixpath.join(root, top)) is not None
        if owned:
            return Resolution("unresolved")  # the package is ours but this submodule is missing
        return Resolution("stdlib" if is_stdlib("python", specifier) else "external")

    def _typescript(self, importer: str, specifier: str) -> Resolution:
        if not specifier.startswith("."):
            if any(specifier == a or a.endswith("/") and specifier.startswith(a) for a in self.aliases):
                return Resolution("unresolved")
            return Resolution("stdlib" if is_stdlib("typescript", specifier) else "external")
        base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), specifier))
        if base.startswith(".."):
            return Resolution("unresolved")
        base = "" if base == "." else base
        stem = re.sub(r"\.js$", "", base)
        ext = ".js" if self.language == "javascript" else ".ts"  # a JavaScript module imports './x.js', TypeScript './x.ts' or './x.js'
        for candidate in (base, f"{base}{ext}", f"{stem}{ext}", f"{base}/index{ext}" if base else f"index{ext}"):
            if candidate in self.paths:
                return Resolution("internal", candidate)
        return Resolution("unresolved")

    def submodule(self, package_path: str, name: str) -> str | None:
        """Python only: module `name` inside a package directory or its __init__.py."""
        if self.language != "python":
            return None
        if package_path.endswith(".py") and not package_path.endswith("__init__.py"):
            return None
        directory = posixpath.dirname(package_path) if package_path.endswith(".py") else package_path
        found = self._python_module(posixpath.join(directory, name))
        return found.path if found and found.status == "internal" else None


def _ancestors(path: str) -> list[str]:
    result = []
    current = posixpath.dirname(path)
    while current:
        result.append(current)
        current = posixpath.dirname(current)
    return result + [""]


def strongly_connected(nodes: list[str], edges: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan's algorithm, iterative. Components come out dependencies first."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(sorted(edges.get(root, ()))))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, successors = work[-1]
            advanced = False
            for nxt in successors:
                if nxt not in index:
                    index[nxt] = low[nxt] = len(index)
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(sorted(edges.get(nxt, ())))))
                    advanced = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(sorted(component))
    return components


_TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.(py|m)|[^/]*_test\.(py|m)|[^/]*\.(test|spec)\.ts)$|(^|/)(tests?|__tests__)/")


def is_test_file(path: str) -> bool:
    return bool(_TEST_FILE.search(path))


@dataclass(frozen=True)
class GraphEdge:
    source: str
    target: str
    kind: str  # internal | stdlib | external | unresolved
    specifier: str
    line: int
    symbols: tuple[str, ...] = ()
    import_kind: str = "symbols"

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source, "target": self.target, "kind": self.kind, "specifier": self.specifier,
            "line": self.line, "symbols": list(self.symbols), "import_kind": self.import_kind,
        }


@dataclass
class DependencyGraph:
    """Structured, serializable dependency graph."""

    nodes: list[str]
    externals: dict[str, str]  # package name -> stdlib | external
    edges: list[GraphEdge]
    cycles: list[list[str]]
    order: list[str]  # dependencies first; members of a cycle are contiguous
    entry_points: list[dict[str, str]]
    unused: list[str]
    unused_certainty: str  # established | undetermined
    unused_reason: str

    @property
    def unresolved(self) -> list[GraphEdge]:
        return [e for e in self.edges if e.kind == "unresolved"]

    def to_dict(self) -> dict[str, Any]:
        cyclic = {n for c in self.cycles for n in c}
        unused = set(self.unused)
        entries = {e["path"] for e in self.entry_points}
        return {
            "nodes": [
                {
                    "id": n, "kind": "module", "in_cycle": n in cyclic, "entry_point": n in entries,
                    "unused": n in unused, "test": is_test_file(n),
                }
                for n in self.nodes
            ]
            + [{"id": name, "kind": scope} for name, scope in sorted(self.externals.items())],
            "edges": [e.to_dict() for e in self.edges],
            "cycles": self.cycles,
            "order": self.order,
            "entry_points": self.entry_points,
            "unresolved": [e.to_dict() for e in self.unresolved],
            "unused": self.unused,
            "unused_certainty": self.unused_certainty,
            "unused_reason": self.unused_reason,
        }


def _import_targets(resolver: ModuleResolver, importer: str, imp: RawImport) -> list[tuple[str, str, tuple[str, ...]]]:
    """Return (kind, target, symbols) for one import; `from pkg import mod` may fan out."""
    res = resolver.resolve(importer, imp.specifier, imp.level)
    names = tuple(n for n, _ in imp.names)
    if res.status in ("stdlib", "external"):
        return [(res.status, package_name(resolver.language, imp.specifier), names)]
    if res.status == "header":  # its prototypes are defined elsewhere: the IR imports name the files
        return []
    if res.status == "builtin":  # a function of the language itself (MATLAB): no edge, no dependency
        return []
    if res.status == "unresolved" or res.path is None:
        return [("unresolved", imp.display, names)]
    targets: list[tuple[str, str, tuple[str, ...]]] = []
    plain = []
    for name in names:
        module = resolver.submodule(res.path, name)
        if module:
            targets.append(("internal", module, ()))
        elif res.status == "package":
            targets.append(("unresolved", f"{imp.display}.{name}".replace("..", ".") if not imp.level else f"{imp.display}{name}", (name,)))
        else:
            plain.append(name)
    if res.status == "internal" and (plain or not names):
        targets.append(("internal", res.path, tuple(plain)))
    return targets


def build_graph(
    outlines: dict[str, ModuleOutline],
    resolver: ModuleResolver,
    declared_entries: dict[str, str] | None = None,
) -> DependencyGraph:
    """`declared_entries` maps a module path to the manifest entry that starts it."""
    nodes = sorted(outlines)
    edges: list[GraphEdge] = []
    externals: dict[str, str] = {}
    internal: dict[str, set[str]] = {n: set() for n in nodes}
    for path in nodes:
        for imp in outlines[path].imports:
            for kind, target, symbols in _import_targets(resolver, path, imp):
                edges.append(GraphEdge(path, target, kind, imp.display, imp.line, symbols, imp.kind))
                if kind == "internal":
                    internal[path].add(target)
                elif kind in ("stdlib", "external"):
                    externals[target] = kind

    components = strongly_connected(nodes, internal)
    cycles = [c for c in components if len(c) > 1 or c[0] in internal[c[0]]]
    imported = {t for source, targets in internal.items() for t in targets if t != source}

    entries: list[dict[str, str]] = []
    for path in nodes:
        outline = outlines[path]
        if declared_entries and path in declared_entries:
            entries.append({"path": path, "reason": declared_entries[path]})
        elif outline.has_main_guard:
            reason = ("Fonction main()" if resolver.language in ("c", "cpp") else "Méthode public static void main(String[])"
                      if resolver.language == "java" else "Méthode static Main ou instructions de premier niveau"
                      if resolver.language == "csharp" else 'Bloc if __name__ == "__main__"')
            entries.append({"path": path, "reason": reason})
        elif path.endswith("__main__.py"):
            entries.append({"path": path, "reason": "Module __main__.py"})
        elif outline.has_top_level_code and path not in imported and not is_test_file(path):
            entries.append({"path": path, "reason": "Instructions exécutées au chargement, module importé par aucun autre"})

    reachable: set[str] = set()
    pending = [e["path"] for e in entries] + [n for n in nodes if is_test_file(n)]
    while pending:
        node = pending.pop()
        if node in reachable:
            continue
        reachable.add(node)
        pending.extend(internal[node])
        if node.endswith(".py"):  # importing a module runs the __init__ of its packages
            pending.extend(p for d in _ancestors(node) if (p := f"{d}/__init__.py" if d else "__init__.py") in internal)
    candidates = [n for n in nodes if n not in reachable and not n.endswith("__init__.py")]
    if not entries:
        certainty, reason = "undetermined", "Aucun point d'entrée identifié : le projet peut être une bibliothèque."
        candidates = []
    elif any(outlines[n].has_dynamic_import for n in nodes):
        certainty, reason = "undetermined", "Des imports dynamiques empêchent de conclure."
        candidates = []
    elif any(o.parse_error for o in outlines.values()) or any(e.kind == "unresolved" for e in edges):
        certainty, reason = "undetermined", "Des fichiers illisibles ou des imports non résolus empêchent de conclure."
        candidates = []
    else:
        certainty, reason = "established", "Inaccessible depuis tous les points d'entrée et tous les tests."
    return DependencyGraph(
        nodes=nodes, externals=externals, edges=edges, cycles=cycles, order=[n for c in components for n in c],
        entry_points=entries, unused=candidates, unused_certainty=certainty, unused_reason=reason,
    )
