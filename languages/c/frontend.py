"""Entry points of the C front end: one file, a whole project, and the outline of a file."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import CURRENT_IR_VERSION

from .lexer import LexError, tokenize
from .lower import PARSER_LABEL, Header, Lowerer, Refused, Shared, Signature, parse_tree
from .parser import N, ParseFailure, Parser

_MAX_PASSES = 50


def _failure(path: str, code: str, message: str, line: int, col: int, hint: str | None = None, language: str = "c",
             label: str = PARSER_LABEL) -> AnalysisResult:
    position = SourcePosition(max(1, line), max(1, col))
    location = SourceLocation(path, position, SourcePosition(position.line, position.column + 1), language)
    return AnalysisResult(
        status="error", source_language=language, file_path=path, message=f"{code} ligne {line} : {message}",
        diagnostics=(Diagnostic(code, message, DiagnosticSeverity.ERROR, language, location, hint),),
        metadata={"parser_backend": label, "blocked": True},
    )


def read_header(path: str, source: str, parse: Callable[[str], tuple[list[N], list]] | None = None) -> Header:
    """Prototypes and constants of a project header (C++: and structures); anything else is recorded as its problem."""
    header = Header(path)
    try:
        if parse is None:
            tokens, directives, _ = tokenize(source)
            items = Parser(tokens).unit()
        else:
            items, directives = parse(source)
    except LexError as exc:
        header.problem = ("PARSE_ERROR", exc.message, exc.line)
        return header
    except ParseFailure as exc:
        header.problem = (exc.code, exc.message, exc.line)
        return header
    guard = None
    if len(directives) >= 3 and directives[0].name == "ifndef" and directives[1].name == "define" and directives[-1].name == "endif":
        name = directives[0].rest.strip()
        if directives[1].rest.strip() == name:
            guard = name
            directives = directives[2:-1]
    for directive in directives:
        if directive.name == "include":
            match = re.fullmatch(r'\s*(?:<([^>]+)>|"([^"]+)")\s*', directive.rest)
            if not match:
                header.problem = ("PREPROCESSOR_UNSUPPORTED", f"#include illisible : {directive.rest}", directive.line)
                return header
            header.includes.append((match.group(1) or match.group(2), bool(match.group(1)), directive.line))
        elif directive.name == "define":
            header.macros.append(directive)
        elif directive.name == "pragma" and directive.rest.strip() == "once":
            continue
        else:
            header.problem = ("PREPROCESSOR_UNSUPPORTED", f"#{directive.name} n'est pas pris en charge dans un en-tête "
                              f"(seuls la garde d'inclusion{' ' + guard if guard else ''}, #include, #define et #pragma once le sont).", directive.line)
            return header
    for item in items:
        if item.kind == "struct":
            header.structs.append(item)
            continue
        if item.kind == "using":
            header.using = True
            continue
        if item.kind != "prototype":
            what = "une définition de fonction" if item.kind == "function" else "une variable"
            header.problem = ("HEADER_UNSUPPORTED", f"{what} dans un en-tête : seuls les prototypes et les #define y sont pris en charge.", item.line)
            return header
        header.prototypes.append(item)
    return header


def _trees(sources: Mapping[str, str]) -> tuple[dict[str, tuple], dict[str, AnalysisResult]]:
    trees: dict[str, tuple] = {}
    failed: dict[str, AnalysisResult] = {}
    for path, text in sources.items():
        try:
            trees[path] = parse_tree(text)
        except LexError as exc:
            failed[path] = _failure(path, "PARSE_ERROR", exc.message, exc.line, exc.col)
        except ParseFailure as exc:
            failed[path] = _failure(path, exc.code, exc.message, exc.line, exc.col)
    return trees, failed


def _lower_all(trees: dict[str, tuple], headers: dict[str, Header], shared: Shared, project: bool,
               lowerer_class: type[Lowerer] = Lowerer) -> dict[str, AnalysisResult]:
    results: dict[str, AnalysisResult] = {}
    language = lowerer_class.language
    shown = {"c": "C", "cpp": "C++"}.get(language, language)
    for _ in range(_MAX_PASSES):
        shared.changed = False
        results = {}
        for path, (items, directives, comments, used) in trees.items():
            lowerer = lowerer_class(path, items, directives, comments, set(used), headers, shared, project)
            label = lowerer.parser_label()
            try:
                module = lowerer.module()
            except Refused as exc:
                at = exc.at
                results[path] = _failure(path, exc.code, exc.message, at.line if at else 1, at.col if at else 1, exc.hint, language, label)
                continue
            blocked = any(d.severity in (DiagnosticSeverity.ERROR, DiagnosticSeverity.FATAL) for d in lowerer.diagnostics)
            results[path] = AnalysisResult(
                status="error" if blocked else "completed", source_language=language, file_path=path,
                message="Constructions non prises en charge détectées — traduction bloquée." if blocked
                else f"Analyse {shown} vers IR v{CURRENT_IR_VERSION} réussie.",
                ir_module=module, diagnostics=tuple(lowerer.diagnostics),
                metadata={"parser_backend": label, "blocked": blocked},
            )
        if not shared.changed:
            break
    return results


def parse_c_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One C file on its own: every function it calls must be defined in it."""
    trees, failed = _trees({file_path: source})
    if failed:
        return failed[file_path]
    return _lower_all(trees, {}, Shared(), False)[file_path]


def parse_c_project(sources: Mapping[str, str], headers: Mapping[str, str]) -> dict[str, AnalysisResult]:
    """The .c files of a project, with the headers they include. A function may be defined in another file."""
    trees, results = _trees(sources)
    read = {path: read_header(path, text) for path, text in headers.items()}
    shared = Shared()
    owners: dict[str, list[str]] = {}
    for path, (items, directives, comments, used) in trees.items():
        probe = Lowerer(path, items, directives, comments, set(used), read, shared, True)
        try:
            probe.directives_of_module()
            for item in items:
                if item.kind == "function" and not item.static and item.name != "main":
                    probe.declare(item, None)
        except Refused:
            pass  # reported when the module itself is lowered
        for name, signature in probe.functions.items():
            if signature.defined:
                owners.setdefault(name, []).append(path)
                shared.signatures[name] = Signature(name, signature.ret, signature.params, False, path, signature.line, True, True)
    duplicated = {name: paths for name, paths in owners.items() if len(paths) > 1}
    results.update(_lower_all(trees, read, shared, True))
    for name, paths in duplicated.items():
        for path in paths:
            results[path] = _failure(path, "PARSE_ERROR", f"La fonction '{name}' est définie dans plusieurs fichiers : {', '.join(sorted(paths))}.",
                                     shared.signatures[name].line if shared.signatures[name].module == path else 1, 1)
    return results


# -- outline ---------------------------------------------------------------------------------------
def outline_c(file_path: str, content: str) -> ModuleOutline:
    """Includes, functions and globals of a C file, read without the rules of the subset."""
    try:
        tokens, directives, _ = tokenize(content)
    except LexError as exc:
        return ModuleOutline(path=file_path, parse_error=f"ligne {exc.line} : {exc.message}")
    imports = []
    for directive in directives:
        if directive.name != "include":
            continue
        match = re.fullmatch(r'\s*(?:<([^>]+)>|"([^"]+)")\s*', directive.rest)
        if match:
            specifier = f"<{match.group(1)}>" if match.group(1) else match.group(2)
            imports.append(RawImport(specifier, "side_effect" if match.group(1) else "symbols", directive.line))
    symbols: list[OutlineSymbol] = []
    has_main = False
    error = None
    try:
        items = Parser(tokens).unit()
    except ParseFailure as exc:
        items, error = _scan(tokens), f"ligne {exc.line} : {exc.message}"
    for item in items:
        if item.kind == "function":
            has_main = has_main or item.name == "main"
            params = ", ".join(f"{p.base.describe()} {p.name}{'[]' * len(p.dims)}" for p in item.params if p.kind == "param")
            symbols.append(OutlineSymbol(item.name, "function", item.line, not item.static and item.name != "main",
                                         f"{item.ret.describe()} {item.name}({params or 'void'})"))
        elif item.kind == "global":
            decl = item.decl
            kind = "constant" if decl.base.const else "variable"
            symbols.append(OutlineSymbol(decl.name, kind, decl.line, not decl.flags["static"]))
    for directive in directives:
        if directive.name == "define":
            match = re.match(r"([A-Za-z_]\w*)", directive.rest)
            if match:
                symbols.append(OutlineSymbol(match.group(1), "constant", directive.line, False))
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(symbols), has_main_guard=has_main, parse_error=error)


def _scan(tokens: list) -> list[N]:
    """Function definitions found by their shape, for a file outside the subset."""
    found: list[N] = []
    depth = 0
    for number, token in enumerate(tokens[:-2]):
        if token.kind == "op" and token.value == "{":
            depth += 1
        elif token.kind == "op" and token.value == "}":
            depth -= 1
        elif depth == 0 and token.kind == "ident" and tokens[number + 1].kind == "op" and tokens[number + 1].value == "(":
            close = number + 1
            level = 0
            while close < len(tokens) - 1:
                if tokens[close].value == "(":
                    level += 1
                elif tokens[close].value == ")":
                    level -= 1
                    if level == 0:
                        break
                close += 1
            if close + 1 < len(tokens) and tokens[close + 1].value == "{":
                static = number > 0 and any(t.value == "static" for t in tokens[max(0, number - 3):number])
                from .types import I32

                found.append(N("function", token, name=token.value, ret=I32, params=[], static=static))
    return found


def header_paths(paths: list[str]) -> list[str]:
    return [p for p in paths if posixpath.splitext(p)[1] == ".h"]
