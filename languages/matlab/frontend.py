"""Entry points of the MATLAB front end: one file, a whole project (function files called by their name), and the
outline of a file."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .builtins import BUILTINS, CONSTANTS, REFUSED
from .lower import PARSER_LABEL, FnInfo, Lowerer, Refused, assigned_names, walk
from .names import python_name
from .parser import File, ParseFailure, parse


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "matlab")
    return AnalysisResult(
        status="error", source_language="matlab", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "matlab", location, hint),),
        metadata={"parser_backend": PARSER_LABEL, "blocked": True},
    )


def _tree(path: str, source: str) -> tuple[File, list[tuple[int, str]]] | AnalysisResult:
    try:
        tokens, comments = tokenize(source)
        return parse(tokens), comments
    except LexError as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)
    except ParseFailure as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)


def _stem(path: str) -> str:
    return posixpath.splitext(posixpath.basename(path))[0]


def _calls(tree: File) -> set[str]:
    """The names a file uses that may be functions (called, or named by @)."""
    names: set[str] = set()
    for node in walk([tree.script or [], [fn.body for fn in tree.functions]]):
        if node.kind == "name":
            names.add(node.id)
        elif node.kind == "handle":
            names.add(str(node.name))
        elif node.kind == "str":
            names.add(str(node.value))  # feval('name', …)
    return names


def _recurses(trees: Mapping[str, File]) -> bool:
    """Whether a function of the program may call itself, directly or through others (a cycle of calls by name)."""
    graph: dict[str, set[str]] = {}
    files = {_stem(path): tree for path, tree in trees.items() if tree.script is None}
    for path, tree in trees.items():
        local = {fn.name for fn in tree.functions}
        for fn in tree.functions:
            key = f"{path}:{fn.name}"
            targets = set()
            for node in walk(fn.body):
                name = node.id if node.kind == "name" else str(node.name) if node.kind == "handle" else None
                if name is None:
                    continue
                if name in local:
                    targets.add(f"{path}:{name}")
                elif name in files:
                    other = next(p for p, t in trees.items() if t is files[name])
                    targets.add(f"{other}:{name}")
            graph[key] = targets
    state: dict[str, int] = {}

    def cyclic(node: str) -> bool:
        state[node] = 1
        for nxt in graph.get(node, ()):
            if state.get(nxt) == 1 or (state.get(nxt) is None and cyclic(nxt)):
                return True
        state[node] = 2
        return False

    return any(state.get(n) is None and cyclic(n) for n in graph)


def _main_info(path: str, tree: File) -> FnInfo:
    fn = tree.functions[0]
    optional = any(n.kind == "name" and n.id == "nargin" for n in walk(fn.body))
    return FnInfo(fn.name, python_name(fn.name), path, list(fn.params), list(fn.outputs), "varargin" in fn.params,
                  "varargout" in fn.outputs, optional, fn, True)


def _lower(path: str, tree: File, comments: list[tuple[int, str]], project: dict[str, FnInfo], counted: bool,
           program: bool) -> AnalysisResult:
    lowerer = Lowerer(path, tree, comments, project, counted, program)
    try:
        module = lowerer.lower_module()
    except Refused as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
    return AnalysisResult(
        status="completed", source_language="matlab", file_path=path, message=f"Analyse MATLAB vers IR v{CURRENT_IR_VERSION} réussie.",
        ir_module=module, diagnostics=module.diagnostics, metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    )


def parse_matlab_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One MATLAB file on its own: every function it calls must be defined in it or be a function of MATLAB."""
    parsed = _tree(file_path, source)
    if isinstance(parsed, AnalysisResult):
        return parsed
    tree, comments = parsed
    return _lower(file_path, tree, comments, {}, _recurses({file_path: tree}), True)


def parse_matlab_project(files: Mapping[str, str]) -> dict[str, AnalysisResult]:
    """The files of a project: a function file of the project's root folder is called by its name from the others.

    Python imports a function file before the file that calls it: two function files that call each other are refused."""
    results: dict[str, AnalysisResult] = {}
    trees: dict[str, tuple[File, list[tuple[int, str]]]] = {}
    for path, text in files.items():
        parsed = _tree(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
        else:
            trees[path] = parsed
    functions: dict[str, FnInfo] = {}
    owner: dict[str, str] = {}
    for path, (tree, _comments) in sorted(trees.items()):
        if tree.script is None and tree.functions and posixpath.dirname(path) == "":
            stem = _stem(path)
            if tree.functions[0].name == stem:
                functions[stem] = _main_info(path, tree)
                owner[stem] = path
    edges: dict[str, set[str]] = {}
    for path, (tree, _comments) in trees.items():
        local = {fn.name for fn in tree.functions}
        edges[path] = {owner[name] for name in _calls(tree) if name in owner and owner[name] != path and name not in local}
    state: dict[str, int] = {}
    cyclic: set[str] = set()

    def visit(path: str, stack: list[str]) -> None:
        state[path] = 1
        for target in sorted(edges.get(path, ())):
            if state.get(target) == 1:
                cyclic.update(stack[stack.index(target):] if target in stack else [target])
                cyclic.add(path)
            elif state.get(target) is None:
                visit(target, stack + [target])
        state[path] = 2

    for path in sorted(trees):
        if state.get(path) is None:
            visit(path, [path])
    counted = _recurses({path: tree for path, (tree, _c) in trees.items()}) or bool(cyclic)
    for path, (tree, comments) in trees.items():
        if path in cyclic:
            results[path] = _failure(path, "IMPORT_CYCLE", "Ces fichiers de fonctions s'appellent l'un l'autre : Python ne peut pas "
                                     "importer deux modules l'un dans l'autre avant leur définition.", 1, 1,
                                     "Regroupez les fonctions qui s'appellent dans un même fichier.")
            continue
        project = {name: info for name, info in functions.items() if owner[name] != path}
        results[path] = _lower(path, tree, comments, project, counted, True)
    return {path: results[path] for path in files}


def outline_matlab(file_path: str, content: str) -> ModuleOutline:
    """The functions of a MATLAB file and the function files of the project it calls, read without the rules of the subset."""
    try:
        tokens, _comments = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    try:
        tree = parse(tokens)
    except ParseFailure as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    imports = []
    local = {fn.name for fn in tree.functions}
    seen: set[str] = set()
    implicit = {"ans", "nargin", "nargout", "varargin", "varargout"}
    scopes = [(tree.script, assigned_names(tree.script))] if tree.script is not None else []
    scopes += [(fn.body, assigned_names(fn.body) | set(fn.params) | set(fn.outputs)) for fn in tree.functions]
    for body, variables in scopes:
        params = {p for n in walk(body) if n.kind == "lambda" for p in n.params}
        for node in walk(body):
            name = node.id if node.kind == "name" else str(node.name) if node.kind == "handle" else None
            if not name or name in local or name in seen or name in implicit or name in variables or name in params:
                continue
            seen.add(name)  # a function of the project (name.m), of MATLAB or unknown: the graph decides
            imports.append(RawImport(f"{name}.m", "symbols", node.line))
    symbols = []
    for index, fn in enumerate(tree.functions):
        outs = fn.outputs
        head = (f"[{', '.join(outs)}] = " if len(outs) > 1 else f"{outs[0]} = " if outs else "")
        symbols.append(OutlineSymbol(fn.name, "function", fn.line, index == 0, f"function {head}{fn.name}({', '.join(fn.params)})"))
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(symbols), has_top_level_code=tree.script is not None)


def resolve_function(paths: set[str] | Mapping[str, str], specifier: str) -> tuple[str, str | None]:
    """A name a MATLAB file calls (name.m): a function file of the project's root folder ("internal"), a function of MATLAB
    ("builtin"), or neither ("unresolved")."""
    if specifier in paths:
        return "internal", specifier
    name = specifier[:-2] if specifier.endswith(".m") else specifier
    if name in BUILTINS or name in CONSTANTS or name in REFUSED:
        return "builtin", None  # a function of MATLAB itself: the translation carries it, it is no dependency
    return "unresolved", None


__all__ = ["outline_matlab", "parse_matlab_project", "parse_matlab_to_ir", "resolve_function"]
