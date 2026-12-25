"""Entry points of the R front end: one file, a whole project (files loaded with source()), and the outline of a file."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .lower import PARSER_LABEL, FnInfo, Imported, Lowerer, Refused, _call_name
from .parser import N, ParseFailure, parse


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "r")
    return AnalysisResult(
        status="error", source_language="r", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "r", location, hint),),
        metadata={"parser_backend": PARSER_LABEL, "blocked": True},
    )


def _tree(path: str, source: str) -> tuple[list[N], list[tuple[int, str]]] | AnalysisResult:
    try:
        tokens, comments = tokenize(source)
        return parse(tokens), comments
    except LexError as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)
    except ParseFailure as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)


def sources(tree: list[N]) -> list[N]:
    """The source("file.R") calls of the top level."""
    return [n for n in tree if _call_name(n) == "source"]


def source_specifier(node: N) -> str | None:
    """The path a source() names: a literal string, the only argument (or with local = FALSE, echo = FALSE)."""
    args = node.args
    if not args or args[0].value is None or args[0].value.kind != "str" or args[0].name not in (None, "file"):
        return None
    for arg in args[1:]:
        if arg.name not in ("local", "echo") or arg.value is None or arg.value.kind != "const" or arg.value.value != "FALSE":
            return None
    return str(args[0].value.value)


def resolve_source(paths: set[str] | Mapping[str, str], specifier: str) -> str | None:
    """The project file a source() names: a path from the folder where the program runs (the root of the project), as R."""
    normal = posixpath.normpath(specifier)
    if normal in paths and normal.lower().endswith(".r") and not normal.startswith(".."):
        return normal
    return None


def _lower(path: str, tree: list[N], comments: list[tuple[int, str]], imported: dict[str, Imported], resolve: Mapping[int, str | None],
           library: bool, available_by: dict[str, set[str]]) -> tuple[AnalysisResult, Lowerer | None]:
    lowerer = Lowerer(path, tree, comments, imported, lambda node: resolve.get(id(node)), library, available_by)
    try:
        module = lowerer.lower_module()
    except Refused as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint), None
    return AnalysisResult(
        status="completed", source_language="r", file_path=path, message=f"Analyse R vers IR v{CURRENT_IR_VERSION} réussie.",
        ir_module=module, diagnostics=module.diagnostics, metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    ), lowerer


def parse_r_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One R file on its own: every function it calls must be defined in it."""
    parsed = _tree(file_path, source)
    if isinstance(parsed, AnalysisResult):
        return parsed
    tree, comments = parsed
    if sources(tree):
        node = sources(tree)[0]
        return _failure(file_path, "IMPORT_UNRESOLVED", "Ce fichier charge d'autres fichiers (source()) : traduisez-le dans un projet.",
                        node.line, node.col, "Importez le dossier complet comme projet.")
    return _lower(file_path, tree, comments, {}, {}, False, {})[0]


def parse_r_project(files: Mapping[str, str]) -> dict[str, AnalysisResult]:
    """The files of a project: a function or a value may come from a file loaded with source() (and the files that one loads).

    A file loaded by source() is translated first; it must hold only definitions, since Python runs its code once, when it is
    first imported, where R runs it at every source()."""
    results: dict[str, AnalysisResult] = {}
    trees: dict[str, tuple[list[N], list[tuple[int, str]]]] = {}
    for path, text in files.items():
        parsed = _tree(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
        else:
            trees[path] = parsed
    resolved: dict[str, dict[int, str | None]] = {}
    edges: dict[str, list[str]] = {}
    loaded: set[str] = set()
    for path, (tree, _comments) in trees.items():
        resolved[path] = {}
        edges[path] = []
        for node in sources(tree):
            spec = source_specifier(node)
            target = resolve_source(files, spec) if spec is not None else None
            resolved[path][id(node)] = target
            if target is not None:
                edges[path].append(target)
                loaded.add(target)
    order: list[str] = []
    state: dict[str, int] = {}

    def visit(path: str) -> bool:
        if state.get(path) == 2:
            return True
        if state.get(path) == 1:
            return False  # a cycle of source()
        state[path] = 1
        for target in edges.get(path, []):
            if target in trees and not visit(target):
                return False
        state[path] = 2
        order.append(path)
        return True

    cyclic: set[str] = set()
    for path in trees:
        if not visit(path):
            cyclic.add(path)
    defined: dict[str, dict[str, Imported]] = {}  # path -> the names it defines (functions and values)
    for path in order + [p for p in trees if p not in order]:
        if path in results:
            continue
        tree, comments = trees[path]
        if path in cyclic or any(t in cyclic for t in edges.get(path, [])):
            results[path] = _failure(path, "IMPORT_CYCLE", "Ces fichiers se chargent l'un l'autre avec source() : R ne s'arrêterait jamais.",
                                     1, 1)
            continue
        missing = next((n for n in sources(tree) if resolved[path].get(id(n)) is None), None)
        if missing is not None:
            results[path] = _failure(path, "IMPORT_UNRESOLVED", "source() : le fichier n'est pas un fichier R du projet (chemin littéral, "
                                     "relatif au dossier du projet).", missing.line, missing.col, "Importez le dossier complet comme projet.")
            continue
        available_by: dict[str, set[str]] = {}
        imported: dict[str, Imported] = {}
        failed = None
        for target in edges.get(path, []):
            if target not in defined:
                failed = target
                break
            reach = _reachable(target, edges)
            names: set[str] = set()
            for other in reach:
                for name, item in defined.get(other, {}).items():
                    if name in imported and imported[name].path != item.path:
                        failed = other
                    imported[name] = item
                    names.add(name)
            available_by[target] = names
        if failed is not None:
            results[path] = _failure(path, "IMPORT_UNRESOLVED", f"{failed} n'a pas pu être traduit, ou définit un nom déjà défini ailleurs.",
                                     1, 1)
            continue
        result, lowerer = _lower(path, tree, comments, imported, resolved[path], path in loaded, available_by)
        results[path] = result
        if lowerer is not None:
            own: dict[str, Imported] = {}
            for name, info in lowerer.top_functions.items():
                own[name] = Imported(path, "function", info.python, info)
            for name, python in lowerer.module.names.items():
                if name not in lowerer.top_functions and not name.startswith("\x00"):
                    own[name] = Imported(path, "value", python)
            defined[path] = own
    return {path: results[path] for path in files}


def _reachable(start: str, edges: dict[str, list[str]]) -> list[str]:
    seen: list[str] = []
    todo = [start]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.append(current)
        todo.extend(edges.get(current, []))
    return seen


def outline_r(file_path: str, content: str) -> ModuleOutline:
    """source() calls and functions of an R file, read without the rules of the subset."""
    try:
        tokens, _comments = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    try:
        tree = parse(tokens)
    except ParseFailure as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    imports = []
    for node in sources(tree):
        spec = source_specifier(node)
        if spec is not None:
            imports.append(RawImport(posixpath.normpath(spec), "side_effect", node.line))
    found: list[OutlineSymbol] = []
    seen: set[str] = set()
    top = False
    for node in tree:
        if node.kind == "assign" and node.op == "<-" and node.target.kind in ("name", "str"):
            name = node.target.id if node.target.kind == "name" else node.target.value
            if name in seen:
                top = True
                continue
            seen.add(name)
            if node.value.kind == "function":
                params = ", ".join(p + (" = …" if d is not None else "") for p, d, _t in node.value.params)
                found.append(OutlineSymbol(name, "function", node.line, True, f"{name} <- function({params})"))
            else:
                found.append(OutlineSymbol(name, "variable", node.line, True, f"{name} <- …"))
        elif _call_name(node) in ("source", "library", "require"):
            continue
        else:
            top = True
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(found), has_top_level_code=top)


__all__ = ["FnInfo", "outline_r", "parse_r_project", "parse_r_to_ir"]
