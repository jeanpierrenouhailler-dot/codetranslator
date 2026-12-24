"""Entry points of the Java front end: one file, a whole project (classes of other files are known), and the outline."""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION, IRImport, IRImportBinding

from .lexer import LexError, Token, tokenize
from .lower import (
    _UTIL_EXCEPTIONS,
    EXCEPTIONS,
    PARSER_LABEL,
    ClassInfo,
    FieldInfo,
    FileContext,
    Lowerer,
    MethodInfo,
    Project,
    Refused,
    _constant,
    _id,
    _is_exception_name,
    exception_type,
)
from .parser import N, ParseFailure, Parser
from .types import STRING, VOID, JT


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "java")
    return AnalysisResult(
        status="error", source_language="java", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "java", location, hint),),
        metadata={"parser_backend": PARSER_LABEL, "blocked": True},
    )


def _refused(path: str, exc: Refused) -> AnalysisResult:
    at = exc.at
    return _failure(path, exc.code, exc.message, at.line if at else 1, at.col if at else 1, exc.hint)


def _parse(path: str, source: str) -> tuple[N, list[tuple[int, str]]] | AnalysisResult:
    try:
        tokens, comments = tokenize(source)
        return Parser(tokens).unit(), comments
    except LexError as exc:
        return _failure(path, "PARSE_ERROR", exc.message, exc.line, exc.col)
    except ParseFailure as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)


def _context(path: str, unit: N, comments: list[tuple[int, str]], project: Project) -> FileContext:
    package = unit.package.name if unit.package is not None else ""
    imports = {item.name.rsplit(".", 1)[-1]: item.name for item in unit.imports if not item.star and not item.static}
    star = [item.name for item in unit.imports if item.star and not item.static]
    return FileContext(path, package, imports, star, unit, comments)


def _register(ctx: FileContext, project: Project) -> Refused | None:
    for node in ctx.unit.types:
        fqcn = f"{ctx.package}.{node.name}" if ctx.package else node.name
        if fqcn in project.classes:
            return Refused("NAME_CONFLICT", f"La classe {fqcn} est définie deux fois dans le projet.", node)
        if node.name in EXCEPTIONS or node.name in ("String", "Math", "System", "List", "ArrayList", "StringBuilder"):
            return Refused("NAME_CONFLICT", f"Une classe du projet porte le nom d'une classe de Java : {node.name}.", node)
        project.classes[fqcn] = ClassInfo(node.name, fqcn, ctx.package, ctx.path, node, "public" in node.mods)
    public = [n for n in ctx.unit.types if "public" in n.mods]
    stem = posixpath.splitext(posixpath.basename(ctx.path))[0]
    if len(public) > 1:
        return Refused("PARSE_ERROR", "Un fichier ne déclare qu'une classe public.", public[1])
    if public and public[0].name != stem:
        return Refused("PARSE_ERROR", f"La classe public {public[0].name} doit être dans le fichier {public[0].name}.java.", public[0])
    if not ctx.unit.types:
        return Refused("PARSE_ERROR", "Le fichier ne déclare aucune classe.", ctx.unit)
    return None


def _declare(ctx: FileContext, project: Project) -> None:
    """Types of the fields, methods and constructors of the classes of one file."""
    lowerer = Lowerer(ctx, project)
    for node in ctx.unit.types:
        info = project.classes[f"{ctx.package}.{node.name}" if ctx.package else node.name]
        lowerer.cls = info
        if node.extends is not None:
            name = node.extends.name
            if node.extends.args or node.extends.dims:
                raise Refused("INHERITANCE_UNSUPPORTED", "L'héritage n'est pris en charge que depuis une exception.", node)
            if _is_exception_name(name):
                simple = name.rsplit(".", 1)[-1]
                if simple in ("Throwable", "Error", "StackOverflowError", "AssertionError"):
                    raise Refused("INHERITANCE_UNSUPPORTED", f"Une classe dérivée de {simple} n'est pas prise en charge.", node)
                info.base = exception_type(name).name
            else:
                parent = project.lookup(name, ctx)
                if parent is None or parent.node.extends is None:
                    raise Refused("INHERITANCE_UNSUPPORTED", "L'héritage n'est pris en charge que depuis une exception "
                                  "(extends RuntimeException, Exception...).", node)
                info.base = parent.fqcn
        for member in node.members:
            mods = member.mods
            private = "private" in mods
            if member.kind == "field":
                if member.name in info.fields:
                    raise Refused("PARSE_ERROR", f"Champ '{member.name}' déclaré deux fois.", member)
                t = lowerer.resolve(member.type, member)
                info.fields[member.name] = FieldInfo(member.name, t, "static" in mods, "final" in mods, private, member, info.fqcn)
            elif member.kind == "constructor":
                params = _params(lowerer, member)
                if any(len(c.params) == len(params) for c in info.ctors):
                    raise Refused("OVERLOAD_UNSUPPORTED", "Deux constructeurs ayant le même nombre de paramètres ne sont pas "
                                  "pris en charge.", member)
                info.ctors.append(MethodInfo("<init>", params, VOID, False, private, member, info.fqcn))
            else:
                params = _params(lowerer, member)
                ret = lowerer.resolve(member.ret, member) if member.ret is not None else VOID
                static = "static" in mods
                if any(len(m.params) == len(params) for m in info.methods.get(member.name, [])):
                    raise Refused("OVERLOAD_UNSUPPORTED", f"Deux méthodes {member.name} ayant le même nombre de paramètres "
                                  "ne sont pas prises en charge (Java choisit selon les types).", member)
                if not static and member.name in ("equals", "hashCode"):
                    raise Refused("EQUALS_UNSUPPORTED", f"La redéfinition de {member.name} n'est pas prise en charge.", member)
                if member.name == "toString" and not static and not params:
                    if ret != STRING or private:
                        raise Refused("PARSE_ERROR", "toString() est public et rend un String.", member)
                elif "Override" in member.notes:
                    raise Refused("INHERITANCE_UNSUPPORTED", f"@Override sur {member.name} : seule la redéfinition de toString() "
                                  "est prise en charge.", member)
                if info.base is not None and member.name in ("getMessage", "getLocalizedMessage", "getCause", "toString"):
                    raise Refused("INHERITANCE_UNSUPPORTED", f"La redéfinition de {member.name} dans une exception n'est pas "
                                  "prise en charge.", member)
                info.methods.setdefault(member.name, []).append(MethodInfo(member.name, params, ret, static, private, member, info.fqcn))
        if info.base is not None:
            for f in info.fields.values():
                if f.name in ("message", "cause", "stackTrace", "localizedMessage", "suppressed"):
                    raise Refused("NAME_CONFLICT", f"Le champ {f.name} cache une propriété des exceptions de Kotlin.", f.node)
    for node in ctx.unit.types:  # constants, once every field of the file has its type
        info = project.classes[f"{ctx.package}.{node.name}" if ctx.package else node.name]
        lowerer.cls = info
        for f in info.fields.values():
            if f.static and f.final and f.node.init is not None and (f.type.kind == "prim" or f.type == STRING):
                value = _constant(f.node.init, lowerer)
                if value is None and f.node.init.kind == "literal" or \
                        f.node.init.kind == "unary" and f.node.init.operand.kind == "literal":
                    value = f.node.init.value if f.node.init.kind == "literal" else f"-{f.node.init.operand.value}"
                if value is not None and (f.type.kind == "prim" or isinstance(value, str)):
                    f.const = value


def _params(lowerer: Lowerer, member: N) -> list[tuple[str, JT]]:
    params: list[tuple[str, JT]] = []
    for param in member.params:
        if any(name == param.name for name, _ in params):
            raise Refused("PARSE_ERROR", f"Paramètre '{param.name}' déclaré deux fois.", param)
        params.append((param.name, lowerer.resolve(param.type, param)))
    return params


def _lower(ctx: FileContext, project: Project) -> AnalysisResult:
    lowerer = Lowerer(ctx, project)
    try:
        module = lowerer.module()
    except Refused as exc:
        return _refused(ctx.path, exc)
    used = _used_classes(module, ctx, project)
    imports = []
    for path, names in sorted(used.items()):
        imports.append(IRImport(_id("imp"), path, tuple(sorted(names)), import_kind="symbols",
                                bindings=tuple(IRImportBinding(n, n) for n in sorted(names)), resolved_path=path))
    from dataclasses import replace

    module = replace(module, imports=tuple(imports))
    return AnalysisResult(
        status="completed", source_language="java", file_path=ctx.path,
        message=f"Analyse Java vers IR v{CURRENT_IR_VERSION} réussie.", ir_module=module, diagnostics=tuple(lowerer.diagnostics),
        metadata={"parser_backend": PARSER_LABEL, "blocked": False},
    )


def _used_classes(module: object, ctx: FileContext, project: Project) -> dict[str, set[str]]:
    """The classes of other files that a module uses, by file: the IR imports name those files."""
    found: dict[str, set[str]] = {}

    def visit(value: object) -> None:
        if isinstance(value, (list, tuple)):
            for item in value:
                visit(item)
            return
        if not hasattr(value, "__dataclass_fields__"):
            if isinstance(value, str):
                for candidate in (value.removeprefix("type:class:").split("#")[0],):
                    info = project.classes.get(candidate)
                    if info is not None and info.path != ctx.path:
                        found.setdefault(info.path, set()).add(info.name)
            return
        for name in value.__dataclass_fields__:  # type: ignore[attr-defined]
            if name in ("location", "provenance", "diagnostics", "comments"):
                continue
            visit(getattr(value, name))

    visit([module.functions, module.classes, module.constants, module.variables])  # type: ignore[attr-defined]
    return found


def _build(sources: Mapping[str, str]) -> tuple[Project, dict[str, FileContext], dict[str, AnalysisResult]]:
    project = Project()
    contexts: dict[str, FileContext] = {}
    results: dict[str, AnalysisResult] = {}
    for path, text in sources.items():
        parsed = _parse(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
            continue
        unit, comments = parsed
        ctx = _context(path, unit, comments, project)
        problem = _register(ctx, project)
        if problem is not None:
            results[path] = _refused(path, problem)
            continue
        contexts[path] = ctx
    for path, ctx in contexts.items():
        try:
            _declare(ctx, project)
        except Refused as exc:
            results[path] = _refused(path, exc)
    return project, contexts, results


def parse_java_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One Java file on its own: the classes it uses are its own."""
    return parse_java_project({file_path: source}, lambda importer, specifier: None)[file_path]


def parse_java_project(sources: Mapping[str, str], resolve: Callable[[str, str], str | None]) -> dict[str, AnalysisResult]:
    """The .java files of a project, typed together: a class may use the classes of the other files."""
    project, contexts, results = _build(sources)
    for path, ctx in contexts.items():
        if path in results:
            continue
        results[path] = _lower(ctx, project)
    blocked = {p for p, r in results.items() if r.metadata.get("blocked")}
    changed = True
    while changed:  # a file that uses a class of a blocked file is blocked in its turn
        changed = False
        for path, result in list(results.items()):
            if path in blocked or result.ir_module is None:
                continue
            needs = {i.source for i in result.ir_module.imports} & blocked
            if needs:
                other = sorted(needs)[0]
                results[path] = _failure(path, "DEPENDENCY_BLOCKED", f"Ce fichier utilise une classe de {other}, dont la "
                                         "traduction est bloquée.", 1, 1)
                blocked.add(path)
                changed = True
    return results


# -- outline -----------------------------------------------------------------------------------
_KNOWN = {"String", "Math", "System", "Integer", "Long", "Double", "Float", "Short", "Byte", "Boolean", "Character",
          "List", "ArrayList", "Arrays", "Collections", "StringBuilder", "Object", "Override", "SuppressWarnings",
          *EXCEPTIONS, *_UTIL_EXCEPTIONS}


def outline_java(file_path: str, content: str) -> ModuleOutline:
    """Package, imports, classes and static methods of a Java file, read without the rules of the subset."""
    try:
        tokens, _ = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    package = ""
    imports: list[RawImport] = []
    for index, token in enumerate(tokens):
        if token.kind == "keyword" and token.value == "package" and index == 0:
            package = _dotted(tokens, index + 1)
        if token.kind == "keyword" and token.value == "import" and (index == 0 or tokens[index - 1].value in (";", "}")):
            static = tokens[index + 1].value == "static"
            name = _dotted(tokens, index + 2 if static else index + 1)
            end = index + (2 if static else 1) + 2 * name.count(".") + 1
            star = tokens[end].value == "." and tokens[end + 1].value == "*" if end + 1 < len(tokens) else False
            if not static:
                simple = name.rsplit(".", 1)[-1]
                imports.append(RawImport(name + (".*" if star else ""), "wildcard" if star else "symbols", token.line,
                                         names=() if star else ((simple, simple),)))
    symbols: list[OutlineSymbol] = []
    has_main = False
    error = None
    try:
        unit = Parser(tokens).unit()
        for node in unit.types:
            symbols.append(OutlineSymbol(node.name, "class", node.line, True, f"class {node.name}"))
            for member in node.members:
                if member.kind == "method" and "static" in member.mods:
                    params = ", ".join(f"{p.type!r} {p.name}" for p in member.params)
                    ret = repr(member.ret) if member.ret is not None else "void"
                    if member.name == "main" and ret == "void" and len(member.params) == 1 and repr(member.params[0].type) == "String[]":
                        has_main = True
                    symbols.append(OutlineSymbol(member.name, "function", member.line, "private" not in member.mods,
                                                 f"{ret} {member.name}({params})"))
    except ParseFailure as exc:
        error = f"ligne {exc.line} : {exc.message}"
        has_main = _scan_main(tokens)
        symbols = [OutlineSymbol(tokens[i + 1].value, "class", tokens[i].line, True, f"class {tokens[i + 1].value}")
                   for i, t in enumerate(tokens[:-1]) if t.value == "class" and t.kind == "keyword" and tokens[i + 1].kind == "ident"]
    known = {s.name for s in symbols if s.kind == "class"}
    explicit = {i.specifier.rsplit(".", 1)[-1] for i in imports if i.kind == "symbols"}
    stars = [i.specifier[:-2] for i in imports if i.kind == "wildcard"]
    seen: set[str] = set()
    for index, token in enumerate(tokens):
        if token.kind != "ident" or not token.value[:1].isupper() or token.value in known or token.value in _KNOWN:
            continue
        before = tokens[index - 1] if index else token
        if before.value == "." or before.value in ("package", "import"):
            continue
        name = token.value
        if name in seen or name in explicit or name.isupper():
            continue
        seen.add(name)
        imports.append(RawImport("|".join([package, *stars]) + ";" + name, "symbols", token.line, names=((name, name),)))
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(symbols), has_main_guard=has_main, parse_error=error)


def _dotted(tokens: list[Token], start: int) -> str:
    parts = []
    index = start
    while index < len(tokens) and tokens[index].kind == "ident":
        parts.append(tokens[index].value)
        if index + 1 < len(tokens) and tokens[index + 1].value == "." and index + 2 < len(tokens) and tokens[index + 2].kind == "ident":
            index += 2
        else:
            break
    return ".".join(parts)


def _scan_main(tokens: list[Token]) -> bool:
    for i in range(len(tokens) - 4):
        if [t.value for t in tokens[i:i + 4]] == ["static", "void", "main", "("]:
            return True
    return False


def resolve_java(paths: set[str], importer: str, specifier: str) -> tuple[str, str | None]:
    """A class used by a Java file: its file, by the convention of Java (pkg/Name.java).

    `pkg.Name` (an import) or `pkgA|pkgB;Name` (a class of the file's package or of a package imported with .*).
    Returns (status, path): internal, stdlib, external, or header (a name that is not a class of the project)."""
    if specifier in paths and specifier.endswith(".java"):
        return "internal", specifier
    if ";" in specifier:
        packages, name = specifier.rsplit(";", 1)
        candidates = [p for p in packages.split("|")]
    elif specifier.endswith(".*"):
        if specifier.startswith(("java.", "javax.")):
            return "stdlib", None
        return "header", None
    else:
        if specifier.startswith(("java.", "javax.")):
            return "stdlib", None
        package, _, name = specifier.rpartition(".")
        candidates = [package]
    for package in candidates:
        tail = (package.replace(".", "/") + "/" if package else "") + name + ".java"
        matches = sorted(p for p in paths if (p == tail or p.endswith("/" + tail)) and p != importer)
        if not package:  # the default package: next to the file that uses it
            here = posixpath.dirname(importer)
            matches = [p for p in matches if posixpath.dirname(p) == here]
        if matches:
            return "internal", matches[0]
    return ("header", None) if ";" in specifier else ("external", None)
