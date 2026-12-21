"""Tolerant TypeScript outline scanner.

The Phase 1 parser stops at the first unsupported construct. This scanner only
recognizes import/export directives and top-level declarations, so it also works
on files using classes, templates or arrow functions. It never executes code.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.analysis.outline import ModuleOutline, OutlineSymbol, RawImport


@dataclass(frozen=True)
class _Tok:
    kind: str  # word | string | punct
    value: str
    line: int
    pos: int


def _scan(source: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    i, n, line = 0, len(source), 1
    while i < n:
        ch = source[i]
        if ch == "\n":
            line += 1
            i += 1
        elif ch.isspace():
            i += 1
        elif source.startswith("//", i):
            end = source.find("\n", i)
            i = n if end < 0 else end
        elif source.startswith("/*", i):
            end = source.find("*/", i + 2)
            end = n if end < 0 else end + 2
            line += source.count("\n", i, end)
            i = end
        elif ch in "'\"`":
            start, start_line = i, line
            i += 1
            while i < n and source[i] != ch:
                if source[i] == "\n":
                    if ch != "`":
                        break  # unterminated: most likely a quote inside a regex literal
                    line += 1
                i += 2 if source[i] == "\\" else 1
            tokens.append(_Tok("string" if ch != "`" else "punct", source[start + 1 : i], start_line, start))
            i += 1
        elif ch.isalnum() or ch in "_$":
            start = i
            while i < n and (source[i].isalnum() or source[i] in "_$"):
                i += 1
            tokens.append(_Tok("word", source[start:i], line, start))
        else:
            tokens.append(_Tok("punct", ch, line, i))
            i += 1
    return tokens


_DECLARATIONS = {"function": "function", "class": "class", "interface": "interface", "type": "type", "enum": "enum"}


class _Outliner:
    def __init__(self, source: str) -> None:
        self.source = source
        self.toks = _scan(source)
        self.imports: list[RawImport] = []
        self.symbols: list[OutlineSymbol] = []
        self.members: dict[str, set[str]] = {}
        self.top_level = self.dynamic = False

    def at(self, i: int) -> _Tok:
        return self.toks[i] if 0 <= i < len(self.toks) else _Tok("punct", "", 0, len(self.source))

    def _names(self, i: int) -> tuple[tuple[tuple[str, str], ...], int]:
        """Parse `{ a, b as c }` starting at the opening brace."""
        names: list[tuple[str, str]] = []
        i += 1
        while i < len(self.toks) and self.at(i).value != "}":
            if self.at(i).kind == "word":
                if self.at(i).value == "type" and self.at(i + 1).kind == "word" and self.at(i + 1).value != "as":
                    i += 1
                name = local = self.at(i).value
                if self.at(i + 1).value == "as":
                    local = self.at(i + 2).value
                    i += 2
                names.append((name, local))
            i += 1
        return tuple(names), i + 1

    def _import(self, i: int) -> int:
        """Parse a static import or a re-export; returns the index after it."""
        line, is_export = self.at(i).line, self.at(i).value == "export"
        i += 1
        if self.at(i).value == "type" and self.at(i + 1).value != "from":
            i += 1
        kind, alias = "side_effect", None
        names: list[tuple[str, str]] = []
        while True:
            tok = self.at(i)
            if tok.value == "{":
                found, i = self._names(i)
                names += found
                kind = "symbols"
            elif tok.value == "*":
                kind = "wildcard" if is_export else "namespace"
                i += 1
                if self.at(i).value == "as":
                    alias = self.at(i + 1).value
                    i += 2
            elif tok.kind == "word" and tok.value != "from":
                kind = "default" if kind == "side_effect" else kind
                names.append(("default", tok.value))
                i += 1
            elif tok.value == ",":
                i += 1
            else:
                break
        if self.at(i).value == "from":
            i += 1
        if self.at(i).kind == "string":
            self.imports.append(RawImport(self.at(i).value, kind, line, names=tuple(names), alias=alias))
            return i + 1
        return i

    def run(self) -> None:
        depth, i, statement_start = 0, 0, True
        while i < len(self.toks):
            tok = self.at(i)
            nxt = self.at(i + 1)
            if tok.kind == "word" and nxt.value == "." and self.at(i + 2).kind == "word" and self.at(i - 1).value != ".":
                self.members.setdefault(tok.value, set()).add(self.at(i + 2).value)
            if tok.value in ("import", "require") and nxt.value == "(" and self.at(i - 1).value != ".":
                self.dynamic = True
                if self.at(i + 2).kind == "string":
                    self.imports.append(RawImport(self.at(i + 2).value, "dynamic", tok.line))
            if depth == 0 and statement_start and tok.kind == "word":
                reexport = tok.value == "export" and (nxt.value == "*" or nxt.value == "{" and self._is_reexport(i + 1))
                if tok.value == "import" and nxt.value not in ("(", ".") or reexport:
                    i = self._import(i)
                    if self.at(i).value == ";":
                        i += 1
                    continue
                i = self._declaration(i)
                statement_start = False
                tok = self.at(i)
            if tok.value in ("{", "(", "["):
                depth += 1
            elif tok.value in ("}", ")", "]"):
                depth = max(0, depth - 1)
            statement_start = depth == 0 and (tok.value in (";", "}") or self.at(i + 1).line > tok.line)
            i += 1

    def _is_reexport(self, i: int) -> bool:
        _, end = self._names(i)
        return self.at(end).value == "from"

    def _declaration(self, i: int) -> int:
        """Register a top-level declaration; returns the index of its last header word."""
        exported = False
        while self.at(i).value in ("export", "default", "async", "declare", "abstract"):
            exported = exported or self.at(i).value == "export"
            i += 1
        tok = self.at(i)
        if tok.value == "const" and self.at(i + 1).value == "enum":
            i, tok = i + 1, self.at(i + 1)
        if tok.value in _DECLARATIONS and self.at(i + 1).kind == "word":
            name = self.at(i + 1)
            self.symbols.append(
                OutlineSymbol(name.value, _DECLARATIONS[tok.value], tok.line, exported, self._header(tok.pos))
            )
            return i + 1
        if tok.value in ("const", "let", "var") and self.at(i + 1).kind == "word":
            kind = "constant" if tok.value == "const" else "variable"
            self.symbols.append(OutlineSymbol(self.at(i + 1).value, kind, tok.line, exported, self.at(i + 1).value))
            return i + 1
        if tok.value not in ("{", "}", ";", ""):
            self.top_level = True
        return i

    def _header(self, pos: int) -> str:
        line = self.source[pos:].split("\n", 1)[0].split("{", 1)[0]
        return line.removeprefix("function ").strip()


def outline_typescript(file_path: str, source: str) -> ModuleOutline:
    scan = _Outliner(source)
    scan.run()
    return ModuleOutline(
        path=file_path,
        imports=tuple(scan.imports),
        symbols=tuple(scan.symbols),
        has_top_level_code=scan.top_level,
        has_dynamic_import=scan.dynamic,
        used_members={k: tuple(sorted(v)) for k, v in scan.members.items()},
    )
