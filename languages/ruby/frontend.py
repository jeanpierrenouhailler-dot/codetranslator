"""Entry points of the Ruby front end: one file, a whole project, and the outline of a file."""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .lower import PARSER_LABEL, Refused, Signature, bind_imports, collect_signatures, lower_module
from .parser import N, ParseFailure, parse


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "ruby")
    return AnalysisResult(
        status="error", source_language="ruby", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "ruby", location, hint),),
        metadata={"parser_backend": PARSER_LABEL, "blocked": True},
    )


def _tree(path: str, source: str) -> tuple[list[N], list[tuple[int, str]]] | AnalysisResult:
    try:
        tokens, comments = tokenize(source)
        return parse(tokens, comments), comments
    except LexError as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)
    except ParseFailure as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)


def requires(tree: list[N]) -> list[str]:
    """The files named by the require_relative of the top level, as written."""
    found = []
    for node in tree:
        if node.kind == "call" and node.receiver is None and node.name == "require_relative" and len(node.args) == 1:
            arg = node.args[0]
            if arg.kind == "string" and all(isinstance(p, str) for p in arg.parts):
                found.append("".join(arg.parts))
    return found


def _lower(path: str, tree: list[N], comments: list[tuple[int, str]], visible: dict[str, Signature],
           resolve: Callable[[str], str | None]) -> AnalysisResult:
    try:
        module, used = lower_module(path, tree, comments, visible)
    except Refused as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
    module = bind_imports(module, used, resolve)
    return AnalysisResult(
        status="completed", source_language="ruby", file_path=path, message=f"Analyse Ruby vers IR v{CURRENT_IR_VERSION} réussie.",
        ir_module=module, diagnostics=module.diagnostics, metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    )


def parse_ruby_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One Ruby file on its own: every method it calls must be defined in it."""
    parsed = _tree(file_path, source)
    if isinstance(parsed, AnalysisResult):
        return parsed
    tree, comments = parsed
    if requires(tree):
        return _failure(file_path, "IMPORT_UNRESOLVED", "Ce fichier charge d'autres fichiers (require_relative) : traduisez-le dans un projet.",
                        1, 1, "Importez le dossier complet comme projet.")
    return _lower(file_path, tree, comments, collect_signatures(file_path, tree), lambda _: None)


def parse_ruby_project(sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
    """The files of a project: a method may come from a file loaded with require_relative (and the files that one loads)."""
    results: dict[str, AnalysisResult] = {}
    trees: dict[str, tuple[list[N], list[tuple[int, str]]]] = {}
    for path, text in sources.items():
        parsed = _tree(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
        else:
            trees[path] = parsed
    own = {path: collect_signatures(path, tree) for path, (tree, _) in trees.items()}
    edges = {path: [resolve(path, spec) for spec in requires(tree)] for path, (tree, _) in trees.items()}
    for path, (tree, comments) in trees.items():
        reachable: list[str] = []
        todo = [path]
        while todo:
            current = todo.pop()
            if current in reachable or current not in own:
                continue
            reachable.append(current)
            todo.extend(p for p in edges.get(current, []) if p)
        visible: dict[str, Signature] = {}
        clash = None
        for other in reachable:
            for name, signature in own[other].items():
                if name in visible and visible[name].path != signature.path:
                    clash = (name, visible[name].path, signature.path)
                visible.setdefault(name, signature)
        if clash:
            name, first, second = clash
            results[path] = _failure(path, "DUPLICATE_METHOD", f"La méthode '{name}' est définie dans {first} et dans {second} : "
                                     "Ruby garderait la dernière chargée.", 1, 1)
            continue
        missing = [spec for spec in requires(tree) if resolve(path, spec) is None]
        if missing:
            results[path] = _failure(path, "IMPORT_UNRESOLVED", f"require_relative '{missing[0]}' ne correspond à aucun fichier du projet.", 1, 1)
            continue
        results[path] = _lower(path, tree, comments, visible, lambda spec, path=path: resolve(path, spec))  # type: ignore[misc]
    return results


def outline_ruby(file_path: str, content: str) -> ModuleOutline:
    """require_relative and methods of a Ruby file, read without the rules of the subset."""
    try:
        tokens, comments = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    try:
        tree = parse(tokens, comments)
    except ParseFailure as exc:
        imports, symbols = _scan(tokens)
        return ModuleOutline(path=file_path, imports=imports, symbols=symbols, parse_error=f"ligne {exc.line} : {exc.message}")
    imports = tuple(RawImport(spec, "side_effect", n.line) for n, spec in
                    ((n, "".join(n.args[0].parts)) for n in tree if n.kind == "call" and n.receiver is None and n.name == "require_relative"
                     and len(n.args) == 1 and n.args[0].kind == "string" and all(isinstance(p, str) for p in n.args[0].parts)))
    found: list[OutlineSymbol] = []
    guard = False
    top = False
    for node in tree:
        if node.kind == "def":
            params = ", ".join(p.name if p.default is None else f"{p.name} = …" for p in node.params)
            found.append(OutlineSymbol(node.name, "function", node.line, True, f"def {node.name}({params})"))
        elif node.kind == "constant":
            found.append(OutlineSymbol(node.name, "constant", node.line, True))
        elif node.kind == "if" and node.test.kind == "binary" and {node.test.left.kind, node.test.right.kind} == {"file", "gvar"}:
            guard = True
        elif not (node.kind == "call" and node.receiver is None and node.name == "require_relative"):
            top = True
    return ModuleOutline(path=file_path, imports=imports, symbols=tuple(found), has_main_guard=guard, has_top_level_code=top)


def _scan(tokens: list) -> tuple[tuple[RawImport, ...], tuple[OutlineSymbol, ...]]:
    """Without a tree: the `def name` and `require_relative "x"` of the top level, read from the tokens."""
    imports, symbols = [], []
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1]
        if token.kind == "keyword" and token.value == "def" and token.col == 1 and following.kind == "ident":
            symbols.append(OutlineSymbol(following.value, "function", token.line, True))
        if token.kind == "ident" and token.value == "require_relative" and token.col == 1 and following.kind == "string" and \
                all(isinstance(p, str) for p in following.parts):
            imports.append(RawImport("".join(following.parts), "side_effect", token.line))
    return tuple(imports), tuple(symbols)


def module_path(importer: str, specifier: str) -> str:
    """The project path that `require_relative specifier` names from `importer`."""
    base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), specifier))
    return base if base.endswith(".rb") else base + ".rb"
