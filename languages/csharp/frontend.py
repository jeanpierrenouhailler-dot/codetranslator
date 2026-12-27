"""Entry points of the C# front end: one file, a whole project (classes of other files are known), and the outline.

The project model is the one of the Java front end (languages/java/source/frontend.py), which this one reuses through
its extension points: a namespace is a Java package, a class is known by its qualified name, `_declare` and `_lower`
run with the C# lowering. What differs is the registration (C# puts no rule on file names; a `using` brings a
namespace) and the lookup of a simple name (the enclosing namespaces, then the usings, then the global namespace).
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Mapping
from dataclasses import replace

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION
from languages.java.source.frontend import _declare, _lower
from languages.java.source.lexer import LexError
from languages.java.source.lower import ClassInfo, FileContext, Project, Refused
from languages.java.source.parser import N, ParseFailure

from .lexer import tokenize
from .names import java_field, java_method
from .lower import _REFUSED_EXCEPTIONS, CS_EXCEPTIONS, PARSER_LABEL, CsLowerer, CsPythonLowerer, cs_exception
from .parser import LIBRARY_NAMESPACES, CsParser

# Names a class of the project may not take: the generated Java uses these classes of java.lang and java.util, and
# C# programs these classes of .NET.
RESERVED_CLASS_NAMES = frozenset({
    "String", "Math", "System", "Integer", "Long", "Double", "Float", "Short", "Byte", "Boolean", "Character", "Object",
    "Number", "Void", "Class", "Thread", "Runtime", "Process", "Record", "Enum", "Override", "Iterable", "Comparable",
    "CharSequence", "StringBuilder", "StrictMath", "Throwable", "Error", "RuntimeException", "IllegalArgumentException",
    "IllegalStateException", "ArithmeticException", "ArrayIndexOutOfBoundsException", "StringIndexOutOfBoundsException",
    "IndexOutOfBoundsException", "UnsupportedOperationException", "NegativeArraySizeException",
    "ConcurrentModificationException", "List", "ArrayList", "Arrays", "Collections", "Objects", "DotNet", "Console",
    "Convert", "Array", "Environment", "Char", "Int32", "Int64", "Int16", "Single", "SByte", "MidpointRounding",
    *CS_EXCEPTIONS, *_REFUSED_EXCEPTIONS,
})


class CsProject(Project):
    """Lookup of a simple name as C# does it: the namespace of the file and its parents, the usings, the global one."""

    def lookup(self, name: str, ctx: FileContext) -> ClassInfo | None:
        if "." in name:
            return self.classes.get(name)
        namespaces: list[str] = []
        current = ctx.package
        while current:
            namespaces.append(current)
            current = current.rpartition(".")[0]
        namespaces += [n for n in ctx.star if n not in namespaces]
        namespaces.append("")
        for namespace in namespaces:
            found = self.classes.get(f"{namespace}.{name}" if namespace else name)
            if found is not None:
                return found
        return None


def _location(path: str, line: int, col: int) -> SourceLocation:
    position = SourcePosition(max(1, line), max(1, col))
    return SourceLocation(path, position, SourcePosition(position.line, position.column + 1), "csharp")


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None) -> AnalysisResult:
    return AnalysisResult(
        status="error", source_language="csharp", file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, "csharp", _location(path, line, col), hint),),
        metadata={"parser_backend": PARSER_LABEL, "blocked": True},
    )


def _refused(path: str, exc: Refused) -> AnalysisResult:
    at = exc.at
    return _failure(path, exc.code, exc.message, at.line if at else 1, at.col if at else 1, exc.hint)


def _as_csharp(result: AnalysisResult) -> AnalysisResult:
    """A result of the shared Java lowering, labelled with the C# language."""
    diagnostics = tuple(replace(d, source="csharp" if d.source == "java" else d.source,
                                location=replace(d.location, language_id="csharp") if d.location else None)
                        for d in result.diagnostics)
    message = result.message
    if result.status == "completed":
        message = f"Analyse C# vers IR v{CURRENT_IR_VERSION} réussie."
    return replace(result, source_language="csharp", message=message, diagnostics=diagnostics,
                   metadata={**result.metadata, "parser_backend": PARSER_LABEL})


def _parse(path: str, source: str) -> tuple[N, list[tuple[int, str]]] | AnalysisResult:
    try:
        tokens, comments = tokenize(source)
        return CsParser(tokens).unit(), comments
    except LexError as exc:
        return _failure(path, "PARSE_ERROR", exc.message, exc.line, exc.col)
    except ParseFailure as exc:
        return _failure(path, exc.code, exc.message, exc.line, exc.col)


def _context(path: str, unit: N, comments: list[tuple[int, str]]) -> FileContext:
    namespace = unit.namespace.name if unit.namespace is not None else ""
    usings = [u.name for u in unit.usings]
    return FileContext(path, namespace, {}, usings, unit, comments)


def _register(ctx: FileContext, project: Project) -> Refused | None:
    unit = ctx.unit
    namespace = ctx.package
    if namespace:
        head = namespace.split(".")[0]
        if head in ("System", "Microsoft") or head.lower() in ("java", "javax", "jdk", "dotnet", "sun", "com.sun"):
            return Refused("NAMESPACE_UNSUPPORTED", f"L'espace de noms {namespace} est réservé (.NET ou Java).", unit.namespace)
    if not unit.types:
        return Refused("PARSE_ERROR", "Le fichier ne déclare aucune classe ni instruction.", unit)
    for node in unit.types:
        fqcn = f"{namespace}.{node.name}" if namespace else node.name
        if fqcn in project.classes:
            return Refused("NAME_CONFLICT", f"La classe {fqcn} est définie deux fois dans le projet.", node)
        if node.name in RESERVED_CLASS_NAMES:
            return Refused("NAME_CONFLICT", f"Une classe du projet porte le nom d'une classe de .NET ou de Java : {node.name}.", node)
        project.classes[fqcn] = ClassInfo(node.name, fqcn, namespace, ctx.path, node, False)
    return None


def _primary(ctx: FileContext, project: Project) -> None:
    """The primary class of a file (the one with Main, else the one named as the file, else the first) is the public
    Java class that gives the Java file its name."""
    infos = [project.classes[f"{ctx.package}.{n.name}" if ctx.package else n.name] for n in ctx.unit.types]
    primary = CsLowerer(ctx, project).primary(infos)
    if primary is not None:
        primary.public = True


def _check_usings(ctx: FileContext, project: Project) -> None:
    namespaces = {c.package for c in project.classes.values()}
    for using in ctx.unit.usings:
        if using.name in LIBRARY_NAMESPACES or using.name in namespaces:
            continue
        prefixes = {n.rsplit(".", i)[0] for n in namespaces for i in range(n.count(".") + 1)}
        if using.name in prefixes:
            continue
        raise Refused("USING_UNSUPPORTED", f"using {using.name} : espace de noms inconnu (seuls System, "
                      "System.Collections.Generic, System.Text et les espaces de noms du projet sont pris en charge).", using)


def _check_members(ctx: FileContext, project: Project) -> None:
    """Rules of C# that the shared declaration does not check."""
    mains = []
    for node in ctx.unit.types:
        info = project.classes[f"{ctx.package}.{node.name}" if ctx.package else node.name]
        if info.base is not None:
            for name in ("Message", "getMessage", "getCause", "getStackTrace", "printStackTrace", "getLocalizedMessage"):
                if name in info.fields or name in info.methods or ("get" + name) in info.methods:
                    raise Refused("NAME_CONFLICT", f"Le membre {name} cache un membre des exceptions.", node)
        for kind, names, rename in (("méthodes", info.methods, java_method), ("champs", info.fields, java_field)):
            taken: dict[str, str] = {}
            for name in names:
                other = taken.setdefault(rename(name), name)
                if other != name:
                    raise Refused("NAME_CONFLICT", f"Les {kind} {other} et {name} de {node.name} porteraient le même nom "
                                  f"en Java ({rename(name)}).", node)
        for name, methods in info.methods.items():
            for m in methods:
                if name == "Main" and m.static:
                    mains.append(m)
                if name in ("main",) and m.static:
                    raise Refused("NAME_CONFLICT", "Une méthode static nommée main entrerait en conflit avec le point "
                                  "d'entrée de Java.", m.node)
                if name in ("Equals", "GetHashCode") and not m.static:
                    raise Refused("EQUALS_UNSUPPORTED", f"La définition de {name} n'est pas prise en charge.", m.node)
    if len(mains) > 1:
        raise Refused("PARSE_ERROR", "Plusieurs méthodes Main dans le fichier.", mains[1].node)


def _build(sources: Mapping[str, str], lowerer: type[CsLowerer] = CsLowerer) -> tuple[Project, dict[str, FileContext], dict[str, AnalysisResult]]:
    project = CsProject()
    contexts: dict[str, FileContext] = {}
    results: dict[str, AnalysisResult] = {}
    for path, text in sources.items():
        parsed = _parse(path, text)
        if isinstance(parsed, AnalysisResult):
            results[path] = parsed
            continue
        unit, comments = parsed
        ctx = _context(path, unit, comments)
        problem = _register(ctx, project)
        if problem is not None:
            results[path] = _refused(path, problem)
            continue
        _primary(ctx, project)
        contexts[path] = ctx
    for path, ctx in contexts.items():
        try:
            _check_usings(ctx, project)
            _declare(ctx, project, lowerer)
            _check_members(ctx, project)
        except Refused as exc:
            results[path] = _refused(path, exc)
    mains = [(p, m) for p, c in contexts.items() if p not in results
             for info in project.classes.values() if info.path == p for m in info.methods.get("Main", []) if m.static]
    if len(mains) > 1:
        for path, m in mains[1:]:
            results[path] = _failure(path, "PARSE_ERROR", "Le projet a plusieurs méthodes Main (point d'entrée ambigu).",
                                     m.node.line, m.node.col)
    return project, contexts, results


def parse_csharp_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One C# file on its own: the classes it uses are its own."""
    return parse_csharp_project({file_path: source}, lambda importer, specifier: None)[file_path]


def parse_csharp_project(sources: Mapping[str, str], resolve: Callable[[str, str], str | None], target: str = "java") -> dict[str, AnalysisResult]:
    """The .cs files of a project, typed together: a class may use the classes of the other files. Towards Python,
    a class of another namespace may be any class of its file (towards Java, only the class that names the file)."""
    lowerer = CsPythonLowerer if target == "python" else CsLowerer
    project, contexts, results = _build(sources, lowerer)
    for path, ctx in contexts.items():
        if path in results:
            continue
        results[path] = _as_csharp(_lower(ctx, project, lowerer))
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
_KNOWN = {"Console", "Math", "Convert", "Array", "Environment", "String", "List", "StringBuilder", "Int32", "Int64",
          "Double", "Boolean", "Char", "MidpointRounding", "System", *CS_EXCEPTIONS}


def outline_csharp(file_path: str, content: str) -> ModuleOutline:
    """Namespace, usings, classes and static methods of a C# file, read without the rules of the subset.

    A class name used by the file is an import `ns1|ns2|...;Name` (the namespaces where C# looks for it)."""
    try:
        tokens, _ = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    imports: list[RawImport] = []
    symbols: list[OutlineSymbol] = []
    has_main = False
    error = None
    namespace = ""
    usings: list[str] = []
    try:
        unit = CsParser(tokens).unit()
        namespace = unit.namespace.name if unit.namespace is not None else ""
        usings = [u.name for u in unit.usings]
        for node in unit.types:
            symbols.append(OutlineSymbol(node.name, "class", node.line, True, f"class {node.name}"))
            for member in node.members:
                if member.kind == "method" and "static" in member.mods:
                    params = ", ".join(f"{p.type!r} {p.name}" for p in member.params)
                    ret = repr(member.ret) if member.ret is not None else "void"
                    if member.name == "Main":
                        has_main = True
                    symbols.append(OutlineSymbol(member.name, "function", member.line, "private" not in member.mods,
                                                 f"{ret} {member.name}({params})"))
    except ParseFailure as exc:
        error = f"ligne {exc.line} : {exc.message}"
        has_main = any(t.kind == "ident" and t.value == "Main" and i + 1 < len(tokens) and tokens[i + 1].value == "("
                       for i, t in enumerate(tokens))
        symbols = [OutlineSymbol(tokens[i + 1].value, "class", tokens[i].line, True, f"class {tokens[i + 1].value}")
                   for i, t in enumerate(tokens[:-1]) if t.value == "class" and t.kind == "keyword" and tokens[i + 1].kind == "ident"]
        for i, t in enumerate(tokens):
            if t.kind == "keyword" and t.value == "namespace" and i + 1 < len(tokens) and tokens[i + 1].kind == "ident":
                namespace = tokens[i + 1].value
    for using in usings:
        imports.append(RawImport(using, "wildcard", 1, names=()))
    known = {s.name for s in symbols if s.kind == "class"}
    scopes = []
    current = namespace
    while current:
        scopes.append(current)
        current = current.rpartition(".")[0]
    scopes += [u for u in usings if u not in scopes]
    seen: set[str] = set()
    for index, token in enumerate(tokens):
        if token.kind != "ident" or not token.value[:1].isupper() or token.value in known or token.value in _KNOWN:
            continue
        before = tokens[index - 1] if index else token
        if before.value in (".", "namespace", "using") or token.value in seen:
            continue
        seen.add(token.value)
        imports.append(RawImport("|".join([*scopes, ""]) + ";" + token.value, "symbols", token.line,
                                 names=((token.value, token.value),)))
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(symbols), has_main_guard=has_main,
                         parse_error=error)


def symbol_index(sources: Mapping[str, str]) -> dict[str, str]:
    """Qualified class name -> file, for the .cs files of a project (classes declared by files that parse)."""
    index: dict[str, str] = {}
    for path, text in sources.items():
        parsed = _parse(path, text)
        if isinstance(parsed, AnalysisResult):
            continue
        unit, _ = parsed
        namespace = unit.namespace.name if unit.namespace is not None else ""
        for node in unit.types:
            index.setdefault(f"{namespace}.{node.name}" if namespace else node.name, path)
    return index


def resolve_csharp(index: Mapping[str, str], importer: str, specifier: str) -> tuple[str, str | None]:
    """A name used by a C# file (`ns1|ns2|;Name`, as outline_csharp writes it): the file that declares it.

    A `using` names a namespace: `stdlib` for those of .NET, `builtin` (no file) for one of the project. The IR
    imports name the file itself."""
    if specifier.endswith(".cs") and specifier in index.values():
        return "internal", specifier
    if ";" not in specifier:
        if specifier in LIBRARY_NAMESPACES or specifier.startswith(("System.", "Microsoft.")) or specifier == "System":
            return "stdlib", None
        if any(name.startswith(specifier + ".") for name in index):
            return "builtin", None
        return "external", None
    scopes, name = specifier.rsplit(";", 1)
    for namespace in scopes.split("|"):
        found = index.get(f"{namespace}.{name}" if namespace else name)
        if found is not None and found != importer:
            return "internal", found
        if found == importer:
            return "builtin", None
    if cs_exception(name) is not None:
        return "stdlib", None
    return "header", None


def java_path(module_name: str, path: str) -> str:
    """The path of the Java file of a C# file: the folders of its namespace, then its primary class."""
    package, _, simple = module_name.rpartition(".")
    folder = package.replace(".", "/")
    return posixpath.join(folder, f"{simple}.java") if folder else f"{simple}.java"


__all__ = ["outline_csharp", "parse_csharp_project", "parse_csharp_to_ir", "resolve_csharp", "symbol_index", "java_path"]
