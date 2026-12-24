"""Entry points of the PHP front end: one file, a whole project, and the outline of a file."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .lower import PARSER_LABEL, ClassInfo, FunctionInfo, Lowerer, Param, Refused, _declared
from .names import EXCEPTION_CLASSES, python_function_name
from .parser import N, ParseFailure, parse

_PASSES = 6  # the types of the variables are found again until they no longer change


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "php")
    return AnalysisResult(
        status="error", source_language="php", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "php", location, hint),),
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


def require_specifier(node: N) -> tuple[str, bool] | None:
    """The file a require names: ('lib/x.php', False) for a literal path, ('x.php', True) for __DIR__ . '/x.php'."""
    path = node.path
    if path.kind == "str":
        return path.value, False
    if path.kind == "binary" and path.op == "." and path.left.kind == "magic" and path.left.name == "__dir__" and path.right.kind == "str":
        return path.right.value.lstrip("/"), True
    return None


def requires(tree: list[N]) -> list[N]:
    return [n.expr for n in tree if n.kind == "expr" and n.expr.kind == "require"]


def resolve_require(paths: set[str] | Mapping[str, str], importer: str, specifier: str, from_dir: bool) -> str | None:
    """The project file a require names: __DIR__ . '/x.php' from the folder of the file; a literal path from the folder
    where the program runs (the root of the project), then from the folder of the file, as PHP's include_path does."""
    folder = posixpath.dirname(importer)
    candidates = [posixpath.join(folder, specifier)] if from_dir else [specifier, posixpath.join(folder, specifier)]
    for candidate in candidates:
        normal = posixpath.normpath(candidate)
        if normal in paths and normal.endswith(".php") and not normal.startswith(".."):
            return normal
    return None


def _value_type(node: N) -> str:
    return {"int": "int", "float": "float", "str": "str", "bool": "bool", "null": "null", "array": "array", "interp": "str"}.get(node.kind, "any")


def _declarations(path: str, tree: list[N]) -> tuple[dict[str, FunctionInfo], dict[str, ClassInfo], dict[str, tuple[str, str]], list[N]]:
    """The functions, exception classes and constants a file declares, with the classes whose parent is not yet known."""
    strict = any(n.kind == "declare" and n.strict for n in tree)
    functions: dict[str, FunctionInfo] = {}
    classes: dict[str, ClassInfo] = {}
    constants: dict[str, tuple[str, str]] = {}
    pending: list[N] = []
    for node in tree:
        if node.kind == "function":
            lowered = node.name.lower()
            if lowered in functions:
                raise Refused("DUPLICATE_FUNCTION", f"La fonction {node.name}() est déclarée deux fois.", node.line, node.col)
            params = [Param(p.name, p.type, p.default is not None, p.variadic) for p in node.params]
            returns = _declared(node.rtype) if node.rtype not in (None, "void", "mixed") else ("null" if node.rtype == "void" else "any")
            functions[lowered] = FunctionInfo(node.name, python_function_name(node.name), path, params, node.rtype, returns, strict)
        elif node.kind == "class":
            if node.parent is None:
                raise Refused("CLASS_UNSUPPORTED", "Seules les classes d'exception (class X extends Exception {}) sont prises en charge.",
                              node.line, node.col)
            pending.append(node)
        elif node.kind == "const":
            for name, value, _at in node.items:
                constants[name] = (path, _value_type(value))
        elif node.kind == "expr" and node.expr.kind == "call" and node.expr.name.lower() == "define" and node.expr.args \
                and node.expr.args[0].kind == "str" and len(node.expr.args) == 2:
            constants[node.expr.args[0].value] = (path, _value_type(node.expr.args[1]))
    return functions, classes, constants, pending


def _exception_classes(pending: list[tuple[str, N]]) -> dict[str, ClassInfo]:
    """The exception classes of the program: each extends an exception of PHP or another class of the program."""
    classes: dict[str, ClassInfo] = {}
    builtin = {name.lower(): python for name, python in EXCEPTION_CLASSES.items()}
    todo = list(pending)
    while todo:
        progress = False
        for item in list(todo):
            path, node = item
            parent = node.parent.lower()
            if parent in builtin:
                python_parent = builtin[parent]
            elif parent in classes:
                python_parent = classes[parent].python
            else:
                continue
            lowered = node.name.lower()
            if lowered in classes or lowered in builtin:
                raise Refused("DUPLICATE_CLASS", f"La classe {node.name} est déjà déclarée.", node.line, node.col)
            classes[lowered] = ClassInfo(node.name, python_function_name(node.name), path, python_parent)
            todo.remove(item)
            progress = True
        if not progress:
            path, node = todo[0]
            raise Refused("CLASS_UNSUPPORTED", f"La classe {node.name} étend {node.parent}, qui n'est ni une exception de PHP ni une classe "
                          "du programme.", node.line, node.col)
    return classes


def _lower(path: str, tree: list[N], comments: list[tuple[int, str]], functions: dict[str, FunctionInfo], classes: dict[str, ClassInfo],
           constants: dict[str, tuple[str, str]], resolve: Mapping[int, str | None]) -> AnalysisResult:
    def find(node: N) -> str | None:
        return resolve.get(id(node))

    try:
        types: dict[str, dict[str, str]] = {}
        for attempt in range(_PASSES + 1):
            lowerer = Lowerer(path, tree, comments, functions, classes, constants, find, types)
            module = lowerer.module()
            if lowerer.found_types == types:
                break
            if attempt == _PASSES - 1:  # no fixed point: no variable has a proven type
                types = {scope: dict.fromkeys(found, "any") for scope, found in lowerer.found_types.items()}
            else:
                types = lowerer.found_types
    except Refused as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
    return AnalysisResult(
        status="completed", source_language="php", file_path=path, message=f"Analyse PHP vers IR v{CURRENT_IR_VERSION} réussie.",
        ir_module=module, diagnostics=module.diagnostics, metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    )


def parse_php_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One PHP file on its own: every function it calls must be declared in it."""
    parsed = _tree(file_path, source)
    if isinstance(parsed, AnalysisResult):
        return parsed
    tree, comments = parsed
    if requires(tree):
        node = requires(tree)[0]
        return _failure(file_path, "IMPORT_UNRESOLVED", "Ce fichier charge d'autres fichiers (require_once) : traduisez-le dans un projet.",
                        node.line, node.col, "Importez le dossier complet comme projet.")
    try:
        functions, _classes, constants, pending = _declarations(file_path, tree)
        classes = _exception_classes([(file_path, n) for n in pending])
    except Refused as exc:
        return _failure(file_path, exc.code, exc.message, exc.line, exc.col, exc.hint)
    return _lower(file_path, tree, comments, functions, classes, constants, {})


def parse_php_project(sources: Mapping[str, str]) -> dict[str, AnalysisResult]:
    """The files of a project: a function, a constant or an exception class may come from a file loaded with
    require_once (and the files that one loads)."""
    results: dict[str, AnalysisResult] = {}
    trees: dict[str, tuple[list[N], list[tuple[int, str]]]] = {}
    for path, text in sources.items():
        parsed = _tree(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
        else:
            trees[path] = parsed
    declared: dict[str, tuple[dict[str, FunctionInfo], dict[str, tuple[str, str]]]] = {}
    pending: dict[str, list[N]] = {}
    for path, (tree, _comments) in trees.items():
        try:
            functions, _classes, constants, waiting = _declarations(path, tree)
        except Refused as exc:
            results[path] = _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
            continue
        declared[path] = (functions, constants)
        pending[path] = waiting
    resolved: dict[str, dict[int, str | None]] = {}
    edges: dict[str, list[str]] = {}
    plain_requires: dict[str, list[str]] = {}
    for path in declared:
        tree = trees[path][0]
        resolved[path] = {}
        edges[path] = []
        for node in requires(tree):
            spec = require_specifier(node)
            target = resolve_require(sources, path, spec[0], spec[1]) if spec else None
            resolved[path][id(node)] = target
            if target:
                edges[path].append(target)
                if not node.once:
                    plain_requires.setdefault(target, []).append(path)
    for path in list(declared):
        reachable: list[str] = []
        todo = [path]
        while todo:
            current = todo.pop()
            if current in reachable or current not in declared:
                continue
            reachable.append(current)
            todo.extend(edges.get(current, []))
        visible_functions: dict[str, FunctionInfo] = {}
        visible_constants: dict[str, tuple[str, str]] = {}
        clash = None
        for other in reachable:
            own_functions, own_constants = declared[other]
            for name, info in own_functions.items():
                if name in visible_functions and visible_functions[name].path != info.path:
                    clash = (f"La fonction {info.name}()", visible_functions[name].path, info.path)
                visible_functions.setdefault(name, info)
            for name, value in own_constants.items():
                if name in visible_constants and visible_constants[name][0] != value[0]:
                    clash = (f"La constante {name}", visible_constants[name][0], value[0])
                visible_constants.setdefault(name, value)
        tree, comments = trees[path]
        if clash:
            what, first, second = clash
            results[path] = _failure(path, "DUPLICATE_FUNCTION", f"{what} est déclarée dans {first} et dans {second} : PHP s'arrêterait "
                                     "(Cannot redeclare).", 1, 1)
            continue
        twice = next((target for target, by in plain_requires.items() if len(by) > 1 and target in reachable), None)
        if twice:
            results[path] = _failure(path, "REQUIRE_TWICE", f"{twice} est chargé par require (sans _once) depuis plusieurs fichiers : PHP "
                                     "l'exécuterait plusieurs fois. Utilisez require_once.", 1, 1)
            continue
        missing = next((n for n in requires(tree) if resolved[path].get(id(n)) is None), None)
        if missing is not None:
            results[path] = _failure(path, "IMPORT_UNRESOLVED", "require_once : le fichier n'est pas un fichier PHP du projet (chemin "
                                     "littéral, éventuellement __DIR__ . '/fichier.php').", missing.line, missing.col,
                                     "Importez le dossier complet comme projet.")
            continue
        try:
            classes = _exception_classes([(other, node) for other in reachable for node in pending.get(other, [])])
        except Refused as exc:
            results[path] = _failure(path, exc.code, exc.message, exc.line, exc.col, exc.hint)
            continue
        results[path] = _lower(path, tree, comments, visible_functions, classes, visible_constants, resolved[path])
    return {path: results[path] for path in sources}


def outline_php(file_path: str, content: str) -> ModuleOutline:
    """require_once and functions of a PHP file, read without the rules of the subset."""
    try:
        tokens, _comments = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    try:
        tree = parse(tokens)
    except ParseFailure as exc:
        return ModuleOutline(path=file_path, imports=_scan_requires(file_path, tokens), symbols=_scan_functions(tokens),
                             parse_error=f"ligne {exc.line} : {exc.message}")
    imports = []
    for node in requires(tree):
        spec = require_specifier(node)
        if spec is not None:
            imports.append(RawImport(_outline_specifier(file_path, *spec), "side_effect", node.line))
    found: list[OutlineSymbol] = []
    top = False
    for node in tree:
        if node.kind == "function":
            params = ", ".join(("..." if p.variadic else "") + "$" + p.name + (" = …" if p.default is not None else "") for p in node.params)
            found.append(OutlineSymbol(node.name, "function", node.line, True, f"function {node.name}({params})"))
        elif node.kind == "const":
            found.extend(OutlineSymbol(name, "constant", at.line, True, f"const {name}") for name, _value, at in node.items)
        elif node.kind == "class":
            found.append(OutlineSymbol(node.name, "class", node.line, True, f"class {node.name}"))
        elif node.kind == "declare" or node.kind == "expr" and node.expr.kind == "require":
            continue
        else:
            top = True
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(found), has_top_level_code=top)


def _outline_specifier(importer: str, specifier: str, from_dir: bool) -> str:
    """__DIR__ . '/x.php' is a path from the folder of the file: it becomes a path from the root of the project."""
    if from_dir:
        return posixpath.normpath(posixpath.join(posixpath.dirname(importer), specifier))
    return specifier


def _scan_requires(path: str, tokens: list) -> tuple[RawImport, ...]:
    found = []
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1]
        if token.kind == "ident" and token.value.lower() in ("require", "require_once") and following.kind == "str":
            found.append(RawImport(following.value, "side_effect", token.line))
    return tuple(found)


def _scan_functions(tokens: list) -> tuple[OutlineSymbol, ...]:
    found = []
    for index, token in enumerate(tokens[:-1]):
        following = tokens[index + 1]
        if token.kind == "ident" and token.value.lower() == "function" and token.col == 1 and following.kind == "ident":
            found.append(OutlineSymbol(following.value, "function", token.line, True))
    return tuple(found)
