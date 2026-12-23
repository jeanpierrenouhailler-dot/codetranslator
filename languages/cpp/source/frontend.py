"""Entry points of the C++ front end: one file, a whole project, and the outline of a file."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping

from engine.analysis import AnalysisResult
from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport
from languages.c.frontend import _failure, _lower_all, _scan, read_header
from languages.c.lexer import LexError, tokenize
from languages.c.lower import Header, Refused, Shared, Signature
from languages.c.parser import N, ParseFailure

from .lower import PARSER_LABEL, CppLowerer, parse_tree
from .parser import CppParser

MODULE_EXTENSIONS = (".cpp", ".cc", ".cxx")
HEADER_EXTENSIONS = (".h", ".hpp", ".hh")


def _fail(path: str, code: str, message: str, line: int, col: int) -> AnalysisResult:
    return _failure(path, code, message, line, col, None, "cpp", PARSER_LABEL)


def _parse_header(source: str) -> tuple[list[N], list]:
    tokens, directives, _ = tokenize(source, cpp=True)
    return CppParser(tokens).unit(), directives


def read_cpp_header(path: str, source: str) -> Header:
    return read_header(path, source, _parse_header)


def _trees(sources: Mapping[str, str], types: frozenset[str] = frozenset()) -> tuple[dict[str, tuple], dict[str, AnalysisResult]]:
    trees: dict[str, tuple] = {}
    failed: dict[str, AnalysisResult] = {}
    for path, text in sources.items():
        try:
            trees[path] = parse_tree(text, types)
        except LexError as exc:
            failed[path] = _fail(path, "PARSE_ERROR", exc.message, exc.line, exc.col)
        except ParseFailure as exc:
            failed[path] = _fail(path, exc.code, exc.message, exc.line, exc.col)
    return trees, failed


def parse_cpp_to_ir(file_path: str, source: str) -> AnalysisResult:
    """One C++ file on its own: every function it calls must be defined in it."""
    trees, failed = _trees({file_path: source})
    if failed:
        return failed[file_path]
    shared = Shared(paths={file_path})
    return _lower_all(trees, {}, shared, False, CppLowerer)[file_path]


def parse_cpp_project(sources: Mapping[str, str], headers: Mapping[str, str]) -> dict[str, AnalysisResult]:
    """The .cpp files of a project, with the headers they include (prototypes, constants, structures)."""
    read = {path: read_cpp_header(path, text) for path, text in headers.items()}
    types = frozenset(s.name for h in read.values() for s in h.structs)
    trees, results = _trees(sources, types)
    shared = Shared(paths=set(sources))
    owners: dict[str, list[str]] = {}
    for path, (items, directives, comments, used) in trees.items():
        probe = CppLowerer(path, items, directives, comments, set(used), read, shared, True)
        try:
            probe.directives_of_module()
            probe.declare_types()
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
    results.update(_lower_all(trees, read, shared, True, CppLowerer))
    for name, paths in duplicated.items():
        for path in paths:
            results[path] = _fail(path, "PARSE_ERROR", f"La fonction '{name}' est définie dans plusieurs fichiers : {', '.join(sorted(paths))}.",
                                  shared.signatures[name].line if shared.signatures[name].module == path else 1, 1)
    _check_struct_owners(read, trees, results)
    return results


def _check_struct_owners(read: dict[str, Header], trees: dict[str, tuple], results: dict[str, AnalysisResult]) -> None:
    """A structure of a header is written in Rust by the .cpp file of the same name, which must include that header."""
    for header in read.values():
        if not header.structs:
            continue
        stem = posixpath.splitext(header.path)[0]
        owner = next((stem + e for e in MODULE_EXTENSIONS if stem + e in trees), None)
        if owner is None:
            continue
        directives = trees[owner][1]
        names = {re.sub(r'^\s*"|"\s*$', "", d.rest) for d in directives if d.name == "include"}
        if not any(posixpath.normpath(posixpath.join(posixpath.dirname(owner), n)) == header.path or n == header.path for n in names):
            results[owner] = _fail(owner, "HEADER_STRUCT_UNSUPPORTED", f"{owner} doit inclure {posixpath.basename(header.path)}, "
                                   "dont il définit les structures en Rust.", 1, 1)


# -- outline ---------------------------------------------------------------------------------------
def outline_cpp(file_path: str, content: str) -> ModuleOutline:
    """Includes, structures, functions and globals of a C++ file, read without the rules of the subset."""
    try:
        tokens, directives, _ = tokenize(content, cpp=True)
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
        items = CppParser(tokens).unit()
    except ParseFailure as exc:
        items, error = _scan(tokens), f"ligne {exc.line} : {exc.message}"
    for item in items:
        if item.kind == "function":
            has_main = has_main or item.name == "main"
            params = ", ".join(f"{'const ' if p.const or p.base.const else ''}{p.base.describe()}{'&' if p.ref else ''} {p.name}{'[]' * len(p.dims)}"
                               for p in item.params if p.kind == "param")
            symbols.append(OutlineSymbol(item.name, "function", item.line, not item.static and item.name != "main",
                                         f"{item.ret.describe()} {item.name}({params})"))
        elif item.kind == "struct":
            symbols.append(OutlineSymbol(item.name, "class", item.line, True, f"struct {item.name}"))
        elif item.kind == "global":
            decl = item.decl
            kind = "constant" if decl.base.const else "variable"
            symbols.append(OutlineSymbol(decl.name, kind, decl.line, not decl.flags["static"] and not decl.base.const))
    for directive in directives:
        if directive.name == "define":
            match = re.match(r"([A-Za-z_]\w*)", directive.rest)
            if match:
                symbols.append(OutlineSymbol(match.group(1), "constant", directive.line, False))
    return ModuleOutline(path=file_path, imports=tuple(imports), symbols=tuple(symbols), has_main_guard=has_main, parse_error=error)


def header_paths(paths: list[str]) -> list[str]:
    return [p for p in paths if posixpath.splitext(p)[1] in HEADER_EXTENSIONS]
