"""Split a source file into top-level elements, and hide some of them from the engine.

When a module is blocked by one function, the rest can still be translated. The
hidden elements are then provided by a supplement: target code that does not come
from the deterministic generator (see `ProjectModel.supplements`).
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field, replace

from engine.analysis.outline import ModuleOutline
from languages.typescript.outline import _scan as scan_typescript


@dataclass(frozen=True)
class Element:
    """One top-level declaration, with its exact lines (1-based, inclusive)."""

    name: str
    kind: str  # function | class | constant | variable | interface | type | enum | import | code
    start: int
    end: int
    exported: bool = True


@dataclass(frozen=True)
class Supplement:
    """Target code for elements the engine does not translate."""

    elements: tuple[str, ...]
    code: str
    label: str = "complément"
    details: dict[str, object] = field(default_factory=dict, compare=False)


_TS_START = {"import", "export", "function", "class", "const", "let", "var", "interface", "type", "enum", "async", "abstract", "declare", "namespace"}


def split_elements(language: str, text: str, outline: ModuleOutline) -> list[Element]:
    spans = (_python_spans(text) if language == "python" else _ruby_spans(text) if language == "ruby" else
             _perl_spans(text) if language == "perl" else _php_spans(text) if language == "php" else _r_spans(text) if language == "r" else
             _matlab_spans(text) if language == "matlab" else
             _typescript_spans(text))
    elements = []
    for start, end, is_import in spans:
        symbols = [s for s in outline.symbols if start <= s.line <= end]
        if is_import:
            found = next((i for i in outline.imports if start <= i.line <= end), None)
            elements.append(Element(f"import {found.display}" if found else "import", "import", start, end))
        elif symbols:
            for symbol in symbols[:1]:
                elements.append(Element(symbol.name, symbol.kind, start, end, symbol.exported))
        else:
            elements.append(Element(f"(lignes {start}-{end})", "code", start, end))
    return elements


def _python_spans(text: str) -> list[tuple[int, int, bool]]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    spans = []
    for node in tree.body:
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        spans.append((first, node.end_lineno or node.lineno, isinstance(node, (ast.Import, ast.ImportFrom))))
    return spans


_RUBY_OPENER = re.compile(r"(def|class|module|if|unless|while|until|case|begin|for)\b")
_RUBY_ONE_LINE = re.compile(r".*\bend\s*(#.*)?$|def\s[^=]*\)\s*=[^=~>]")


def _ruby_spans(text: str) -> list[tuple[int, int, bool]]:
    """Top-level statements of a Ruby file, by their layout: what opens at the first column ends with the next `end`
    at the first column; the indented lines that follow a statement belong to it. Read without the parser, so that a
    file the subset refuses can still be split."""
    lines = text.split("\n")
    spans: list[tuple[int, int, bool]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.startswith("#") or line[0].isspace():
            index += 1
            continue
        end = index
        if _RUBY_OPENER.match(line) and not _RUBY_ONE_LINE.match(line):
            while end + 1 < len(lines) and not re.match(r"end\b", lines[end + 1]):
                end += 1
            end = min(end + 1, len(lines) - 1)
        else:
            while end + 1 < len(lines) and (lines[end + 1][:1].isspace() and lines[end + 1].strip() or re.match(r"(end\b|[}\])])", lines[end + 1])):
                end += 1
        spans.append((index + 1, end + 1, line.startswith(("require_relative", "require "))))
        index = end + 1
    return spans


def _perl_spans(text: str) -> list[tuple[int, int, bool]]:
    """Top-level statements of a Perl file, by their layout: a statement starts at the first column; the indented lines
    and the closing lines (`}`, `)`) that follow belong to it. POD and what follows __END__ are skipped."""
    lines = text.split("\n")
    spans: list[tuple[int, int, bool]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith(("__END__", "__DATA__")):
            break
        if line.startswith("=") and line[1:2].isalpha():  # POD, up to =cut
            while index < len(lines) and not lines[index].startswith("=cut"):
                index += 1
            index += 1
            continue
        if not line.strip() or line.startswith("#") or line[0].isspace():
            index += 1
            continue
        end = index
        while end + 1 < len(lines) and (lines[end + 1][:1].isspace() and lines[end + 1].strip() or re.match(r"[}\])]", lines[end + 1])):
            end += 1
        spans.append((index + 1, end + 1, line.startswith(("use ", "no ", "require "))))
        index = end + 1
    return spans


def _php_spans(text: str) -> list[tuple[int, int, bool]]:
    """Top-level statements of a PHP file, by their layout: a statement starts at the first column; the indented lines
    and the closing lines (`}`, `)`, `]`) that follow belong to it. <?php, ?> and comments are skipped."""
    lines = text.split("\n")
    spans: list[tuple[int, int, bool]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or line[0].isspace() or stripped.startswith(("<?php", "?>", "//", "#", "/*", "*")):
            index += 1
            continue
        end = index
        while end + 1 < len(lines) and (lines[end + 1][:1].isspace() and lines[end + 1].strip() or re.match(r"[}\])]", lines[end + 1])):
            end += 1
        spans.append((index + 1, end + 1, line.startswith(("require", "include"))))
        index = end + 1
    return spans


def _r_spans(text: str) -> list[tuple[int, int, bool]]:
    """Top-level expressions of an R file, from its tree: each runs from its first line to the line before the next one,
    blank lines and comments at its end left out. A file R cannot read is cut by its layout, as PHP."""
    from languages.r.lexer import LexError, tokenize
    from languages.r.parser import ParseFailure, parse

    try:
        tree = parse(tokenize(text)[0])
    except (LexError, ParseFailure):
        return _php_spans(text)
    lines = text.split("\n")
    spans: list[tuple[int, int, bool]] = []
    for index, node in enumerate(tree):
        start = node.line
        end = tree[index + 1].line - 1 if index + 1 < len(tree) else len(lines)
        while end > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
            end -= 1
        if spans and start <= spans[-1][1]:  # two expressions on one line (a; b): one element
            spans[-1] = (spans[-1][0], max(end, spans[-1][1]), spans[-1][2])
            continue
        first = lines[start - 1].lstrip()
        spans.append((start, end, first.startswith(("source(", "library(", "require(", "suppressPackageStartupMessages("))))
    return spans


def _matlab_spans(text: str) -> list[tuple[int, int, bool]]:
    """The statements of a MATLAB script, or the functions of a function file, from its tree: each runs from its first
    line to the line before the next one, blank lines and comments at its end left out. A file Octave cannot read is
    cut by its layout, as PHP. MATLAB has no import: no span is one."""
    from languages.matlab.lexer import LexError, tokenize
    from languages.matlab.parser import ParseFailure, parse

    try:
        tree = parse(tokenize(text)[0])
    except (LexError, ParseFailure):
        return _php_spans(text)
    lines = text.split("\n")
    starts = sorted({node.line for node in (tree.script or [])} | {fn.line for fn in tree.functions})
    spans: list[tuple[int, int, bool]] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] - 1 if index + 1 < len(starts) else len(lines)
        while end > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("%")):
            end -= 1
        spans.append((start, end, False))
    return spans


def _typescript_spans(text: str) -> list[tuple[int, int, bool]]:
    tokens = scan_typescript(text)
    starts: list[int] = []
    last_line: list[int] = []
    depth = 0
    for i, tok in enumerate(tokens):
        previous = tokens[i - 1] if i else None
        first_on_line = previous is None or previous.line != tok.line
        ended = previous is not None and previous.value in (";", "}")
        if depth == 0 and first_on_line and (i == 0 or ended or tok.kind == "word" and tok.value in _TS_START):
            starts.append(i)
            last_line.append(tok.line)
        if starts:
            last_line[-1] = max(last_line[-1], tok.line + tok.value.count("\n"))
        if tok.kind == "punct":
            depth += tok.value in "([{"
            depth -= tok.value in ")]}"
    return [(tokens[i].line, end, tokens[i].value == "import") for i, end in zip(starts, last_line, strict=True)]


def hide(text: str, elements: list[Element]) -> str:
    """Blank the lines of these elements; the other lines keep their number."""
    lines = text.split("\n")
    for element in elements:
        for number in range(element.start - 1, min(element.end, len(lines))):
            lines[number] = ""
    return "\n".join(lines)


def visible_outline(original: ModuleOutline, reduced: ModuleOutline) -> ModuleOutline:
    """Importers still see every symbol; the imports are those that remain."""
    return replace(reduced, symbols=original.symbols, has_dynamic_import=reduced.has_dynamic_import)


def insert_supplement(language: str, code: str, supplement: Supplement) -> str:
    """Place the supplement after the leading imports, between two markers."""
    mark = "#" if language == "python" else "//"
    label = re.sub(r"\s+", " ", supplement.label)
    block = [f"{mark} >>> {label}", *supplement.code.strip("\n").split("\n"), f"{mark} <<< {label}"]
    lines = code.rstrip("\n").split("\n") if code.strip() else []
    position = _after_imports(language, lines)
    gap = ["", ""] if language == "python" else [""]
    head, tail = lines[:position], lines[position:]
    while tail and not tail[0].strip():
        tail.pop(0)
    return "\n".join([*head, *(gap if head else []), *block, *(gap if tail else []), *tail]) + "\n"


def _after_imports(language: str, lines: list[str]) -> int:
    if language == "python":
        try:
            tree = ast.parse("\n".join(lines))
        except SyntaxError:
            return 0
        end = 0
        for index, node in enumerate(tree.body):
            docstring = index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            if not docstring and not isinstance(node, (ast.Import, ast.ImportFrom)):
                break
            end = node.end_lineno or end
        return end
    end = 0
    for number, line in enumerate(lines, 1):
        if line.startswith("import "):
            end = number
        elif line.strip() and not line.lstrip().startswith(("//", "/*", "*")):
            break
    return end
