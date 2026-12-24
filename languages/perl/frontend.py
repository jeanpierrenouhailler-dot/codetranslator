"""Entry points of the Perl front end: one file, a whole project, and the outline of a file."""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Iterable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .lower import _PRAGMAS, PARSER_LABEL, Lowerer, ModuleInfo, Refused, _words
from .parser import N, ParseFailure, parse

_LIBRARIES = _PRAGMAS | {"Data::Dumper", "Scalar::Util", "Carp", "Getopt::Long", "FindBin", "File::Basename"}


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "perl")
    return AnalysisResult(
        status="error", source_language="perl", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "perl", location, hint),),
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


def libraries(tree: list[N]) -> list[str]:
    """The folders of `use lib '…';`, in order."""
    found: list[str] = []
    for node in tree:
        if node.kind == "use" and node.module == "lib" and not node.no and node.args is not None:
            found.extend(w.rstrip("/") or "." for w in _words(node.args))
    return found


def uses(tree: list[N]) -> list[N]:
    """The `use Module` of modules that are not pragmas or libraries the subset knows."""
    return [n for n in tree if n.kind == "use" and not n.no and n.version is None and n.module not in _LIBRARIES]


def module_file(module: str, folder: str) -> str:
    return posixpath.normpath(posixpath.join(folder, module.replace("::", "/") + ".pm"))


def _resolver(paths: set[str] | Mapping[str, str]) -> Callable[[str, list[str]], str | None]:
    def resolve(module: str, libs: list[str]) -> str | None:
        for folder in libs:
            candidate = module_file(module, folder)
            if candidate in paths and not candidate.startswith(".."):
                return candidate
        return None

    return resolve


def _lower(lowerer: Lowerer) -> AnalysisResult:
    path = lowerer.path
    try:
        module = lowerer.lower()
    except Refused as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
    return AnalysisResult(
        status="completed", source_language="perl", file_path=path, message=f"Analyse Perl vers IR v{CURRENT_IR_VERSION} réussie.",
        ir_module=module, diagnostics=module.diagnostics, metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    )


def _info(lowerer: Lowerer) -> ModuleInfo:
    return ModuleInfo(path=lowerer.path, package=lowerer.package, subs=dict(lowerer.subs), export=list(lowerer.export),
                      export_ok=list(lowerer.export_ok), constants=set(lowerer.constants))


def parse_perl_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One Perl file on its own: it may use only the pragmas and libraries of the subset, not a module of a project."""
    parsed = _tree(file_path, source)
    if isinstance(parsed, AnalysisResult):
        return parsed
    tree, comments = parsed
    lowerer = Lowerer(file_path, tree, comments, {}, lambda _module, _libs: None)
    return _lower(lowerer)


def _shared_libraries(trees: Iterable[list[N]]) -> list[str]:
    shared: list[str] = []
    for tree in trees:
        for folder in libraries(tree):
            if folder not in shared:
                shared.append(folder)
    return shared


def project_libraries(sources: Mapping[str, str]) -> list[str]:
    """The folders that the `use lib` of a project add to @INC: the conformance harness loads a module alone with them,
    as the program finds it after its main file ran `use lib`."""
    trees = [parsed[0] for parsed in (_tree(path, text) for path, text in sources.items()) if not isinstance(parsed, AnalysisResult)]
    return _shared_libraries(trees)


def parse_perl_project(sources: Mapping[str, str], resolve: Callable[[str, str], str | None] | None = None) -> dict[str, AnalysisResult]:
    """The files of a project: a module (.pm) is found with `use lib 'dossier';` then `use Module;`, from the root of the project.

    @INC is shared by the whole program: a module that has no `use lib` finds the others in the folders the
    other files of the project add.
    """
    results: dict[str, AnalysisResult] = {}
    trees: dict[str, tuple[list[N], list[tuple[int, str]]]] = {}
    for path, text in sources.items():
        parsed = _tree(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
        else:
            trees[path] = parsed
    shared = _shared_libraries(tree for tree, _ in trees.values())
    find = _resolver(set(sources))
    folders = {path: libraries(tree) or shared for path, (tree, _) in trees.items()}
    edges = {path: [find(n.module, folders[path]) for n in uses(tree)] for path, (tree, _) in trees.items()}
    # Modules first, each after those it uses: what a file imports is known when it is lowered.
    order: list[str] = []
    visiting: set[str] = set()

    def visit(path: str) -> None:
        if path in order or path in visiting or path not in trees:
            return
        visiting.add(path)
        for target in edges[path]:
            if target:
                visit(target)
        visiting.discard(path)
        order.append(path)

    for path in sorted(trees):
        visit(path)
    infos: dict[str, ModuleInfo] = {}
    for path in order:
        tree, comments = trees[path]
        lowerer = Lowerer(path, tree, comments, infos, find)
        lowerer.lib = []
        lowerer.default_lib = folders[path]
        result = _lower(lowerer)
        results[path] = result
        if result.status == "completed":
            infos[path] = _info(lowerer)
    return {path: results[path] for path in sources}


def outline_perl(file_path: str, content: str) -> ModuleOutline:
    """`use` of project modules and subs of a Perl file, read without the rules of the subset."""
    try:
        tokens, _comments = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    try:
        tree = parse(tokens)
    except ParseFailure as exc:
        return ModuleOutline(path=file_path, imports=_scan_uses(tokens), symbols=_scan_subs(tokens),
                             parse_error=f"ligne {exc.line} : {exc.message}")
    folders = libraries(tree) or ["lib", "."]
    imports = tuple(RawImport(";".join([*folders, n.module]), "side_effect", n.line) for n in uses(tree))
    found: list[OutlineSymbol] = []
    guard = top = False
    for node in tree:
        if node.kind == "sub":
            found.append(OutlineSymbol(node.name, "function", node.line, True, f"sub {node.name}"))
        elif node.kind == "use" and node.module == "constant" and node.args is not None:
            found.extend(OutlineSymbol(name.value, "constant", node.line, True) for name, _ in node.args.pairs)
        elif node.kind == "if" and node.modifier and node.negate and node.clauses[0][0].kind == "call" and node.clauses[0][0].name == "caller":
            guard = True
        elif node.kind in ("use", "package", "forward"):
            continue
        elif node.kind == "expr" and (node.expr.kind == "num" or node.expr.kind == "assign" and node.expr.target.kind == "my"
                                      and node.expr.target.our):
            continue
        else:
            top = True
    return ModuleOutline(path=file_path, imports=imports, symbols=tuple(found), has_main_guard=guard, has_top_level_code=top)


def _scan_uses(tokens: list) -> tuple[RawImport, ...]:
    found = []
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1]
        if token.kind == "ident" and token.value == "use" and token.col == 1 and following.kind == "ident" and following.value not in _LIBRARIES:
            found.append(RawImport(f"lib;.;{following.value}", "side_effect", token.line))
    return tuple(found)


def _scan_subs(tokens: list) -> tuple[OutlineSymbol, ...]:
    found = []
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1]
        if token.kind == "ident" and token.value == "sub" and token.col == 1 and following.kind == "ident":
            found.append(OutlineSymbol(following.value, "function", token.line, True))
    return tuple(found)
