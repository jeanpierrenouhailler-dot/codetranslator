"""TypeScript Lexer + Recursive-Descent AST -> IR parser.

Uses Tree-sitter when `tree_sitter` + `tree_sitter_typescript` are installed in Python,
and otherwise runs this deterministic structured parser covering the documented
Phase 1 subset (never executing analyzed code and never using regex replacements).
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.analysis import AnalysisResult
from engine.analysis.treesitter import create_typescript_parser
from engine.diagnostics.models import (
    Diagnostic,
    DiagnosticSeverity,
    SourceLocation,
    SourcePosition,
)
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRConstant,
    IRCondition,
    IRDependency,
    IRException,
    IRExpression,
    IRFunction,
    IRImport,
    IRImportBinding,
    IRLoop,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRType,
    IRVariable,
    ProvenanceMetadata,
    generate_stable_id,
)

PROVEN_TS_IMPORTS = {"math"}

_KEYWORDS = {
    "function",
    "export",
    "const",
    "let",
    "var",
    "return",
    "if",
    "else",
    "for",
    "of",
    "in",
    "while",
    "break",
    "continue",
    "try",
    "catch",
    "finally",
    "throw",
    "new",
    "true",
    "false",
    "null",
    "undefined",
    "import",
    "from",
    "class",
    "interface",
    "type",
    "enum",
    "async",
    "await",
    "switch",
    "case",
}

_MULTI_OPS = (
    "===",
    "!==",
    "<=",
    ">=",
    "==",
    "!=",
    "&&",
    "||",
    "**",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "++",
    "--",
    "=>",
    "...",
)

_SINGLE_TOKENS = set("+-*/%<>!=()[]{},;:.?@")


@dataclass(frozen=True)
class _Token:
    kind: str  # IDENT | KW | NUMBER | STRING | OP | EOF
    value: str
    line: int
    col: int


class _ParseFailure(Exception):
    def __init__(self, message: str, line: int, col: int, code: str = "PARSE_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col
        self.code = code


def _tokenize(source: str, blocks: list[tuple[int, int, str, int | None]] | None = None) -> tuple[list[_Token], list[str]]:
    """`blocks` receives each block comment: (first line, last line, raw text, index in the comment list)."""
    tokens: list[_Token] = []
    comments: list[str] = []
    i = 0
    n = len(source)
    line = 1
    col = 1

    while i < n:
        ch = source[i]
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "\n":
            i += 1
            line += 1
            col = 1
            continue
        # Line comment
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            start = i + 2
            while i < n and source[i] != "\n":
                i += 1
                col += 1
            comments.append(source[start:i].strip())
            continue
        # Block comment
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            i += 2
            col += 2
            start = i
            first_line = line
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                if source[i] == "\n":
                    line += 1
                    col = 1
                else:
                    col += 1
                i += 1
            if i + 1 >= n:
                raise _ParseFailure("Commentaire bloc non fermé.", line, col)
            text = source[start:i].strip().lstrip("*").strip()
            if blocks is not None:
                blocks.append((first_line, line, source[start:i], len(comments) if text else None))
            if text:
                comments.append(text)
            i += 2
            col += 2
            continue
        # String literals
        if ch in ('"', "'"):
            quote = ch
            start_line, start_col = line, col
            i += 1
            col += 1
            chars: list[str] = []
            closed = False
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    nxt = source[i + 1]
                    if nxt in ("u", "x"):
                        width = 4 if nxt == "u" else 2
                        digits = source[i + 2 : i + 2 + width]
                        if len(digits) == width and all(d in "0123456789abcdefABCDEF" for d in digits):
                            chars.append(chr(int(digits, 16)))
                            i += 2 + width
                            col += 2 + width
                            continue
                    if nxt.isalnum() and nxt not in "ntr" or nxt == "\n":
                        raise _ParseFailure(
                            f"Séquence d'échappement non prise en charge : \\{nxt!s}.", line, col, "UNSUPPORTED_CONSTRUCT"
                        )
                    escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'"}
                    chars.append(escapes.get(nxt, nxt))
                    i += 2
                    col += 2
                    continue
                if c == quote:
                    i += 1
                    col += 1
                    closed = True
                    break
                if c == "\n":
                    line += 1
                    col = 1
                else:
                    col += 1
                chars.append(c)
                i += 1
            if not closed:
                raise _ParseFailure("Chaîne de caractères non fermée.", start_line, start_col)
            tokens.append(_Token("STRING", "".join(chars), start_line, start_col))
            continue
        if ch == "`":
            raise _ParseFailure(
                "Les template literals (`...`) ne sont pas pris en charge en Phase 1.",
                line,
                col,
                code="UNSUPPORTED_CONSTRUCT",
            )
        # Numbers
        if ch.isdigit():
            start_col = col
            start = i
            seen_dot = False
            while i < n and (source[i].isdigit() or (source[i] == "." and not seen_dot)):
                if source[i] == ".":
                    seen_dot = True
                i += 1
                col += 1
            if i < n and (source[i].isalnum() or source[i] in "_$"):
                raise _ParseFailure(
                    "Littéral numérique non pris en charge (exposant, hexadécimal, séparateur ou BigInt).",
                    line,
                    start_col,
                    "UNSUPPORTED_CONSTRUCT",
                )
            tokens.append(_Token("NUMBER", source[start:i], line, start_col))
            continue
        # Identifiers / Keywords
        if ch.isalpha() or ch in ("_", "$"):
            start_col = col
            start = i
            while i < n and (source[i].isalnum() or source[i] in ("_", "$")):
                i += 1
                col += 1
            word = source[start:i]
            kind = "KW" if word in _KEYWORDS else "IDENT"
            tokens.append(_Token(kind, word, line, start_col))
            continue
        # Multi-character operators
        matched = False
        for op in _MULTI_OPS:
            if source.startswith(op, i):
                tokens.append(_Token("OP", op, line, col))
                i += len(op)
                col += len(op)
                matched = True
                break
        if matched:
            continue
        # Single-character tokens
        if ch in _SINGLE_TOKENS:
            tokens.append(_Token("OP", ch, line, col))
            i += 1
            col += 1
            continue
        raise _ParseFailure(f"Caractère inattendu : {ch!r}", line, col)

    tokens.append(_Token("EOF", "", line, col))
    return tokens, comments


class _TSParser:
    language = "typescript"

    def __init__(self, file_path: str, tokens: list[_Token], blocks: list[tuple[int, int, str, int | None]] | None = None) -> None:
        self.file_path = file_path
        self.tokens = tokens
        self.blocks = blocks or []  # block comments, see _tokenize
        self.pos = 0
        self.id_count = 0
        self.diagnostics: list[Diagnostic] = []
        self.blocked = False

    def next_id(self, kind: str) -> str:
        self.id_count += 1
        return generate_stable_id(kind, f"ts:{self.id_count}", self.file_path)

    def loc(self, tok: _Token, end_tok: _Token | None = None) -> SourceLocation:
        e = end_tok or tok
        end_line = max(tok.line, e.line)
        end_col = max(tok.col + 1, e.col + len(e.value)) if end_line == tok.line else max(1, e.col + len(e.value))
        return SourceLocation(
            file_path=self.file_path,
            start=SourcePosition(line=max(1, tok.line), column=max(1, tok.col)),
            end=SourcePosition(line=end_line, column=end_col),
            language_id=self.language,
        )

    def diag(
        self,
        code: str,
        message: str,
        severity: DiagnosticSeverity,
        tok: _Token,
        blocking: bool = False,
        hint: str | None = None,
    ) -> None:
        if blocking:
            self.blocked = True
        self.diagnostics.append(
            Diagnostic(
                code=code,
                message=message,
                severity=severity,
                source=self.language,
                location=self.loc(tok),
                hint=hint,
            )
        )

    def peek(self, offset: int = 0) -> _Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> _Token:
        tok = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def op(self, offset: int = 0) -> str:
        """The punctuation at `offset`, or "" for any other token: a string "-" is not an operator."""
        tok = self.peek(offset)
        return tok.value if tok.kind == "OP" else ""

    def match(self, kind: str, value: str | None = None) -> _Token | None:
        tok = self.peek()
        if tok.kind == kind and (value is None or tok.value == value):
            return self.advance()
        return None

    def expect(self, kind: str, value: str | None = None) -> _Token:
        tok = self.peek()
        if tok.kind == kind and (value is None or tok.value == value):
            return self.advance()
        expected = f"'{value}'" if value else kind
        found = f"'{tok.value}'" if tok.value else tok.kind
        raise _ParseFailure(f"Attendu {expected}, trouvé {found}.", tok.line, tok.col)

    def skip_semi(self) -> None:
        while self.match("OP", ";"):
            pass

    def end_statement(self) -> None:
        """A statement ends with ';', before '}', at the end of the file, or at a line break (ASI).

        Without this rule `x = a as number` would read as three statements.
        """
        previous = self.tokens[self.pos - 1] if self.pos else None
        nxt = self.peek()
        if nxt.value == ";" and nxt.kind == "OP":
            self.skip_semi()
        elif not (nxt.kind == "EOF" or nxt.kind == "OP" and nxt.value == "}" or previous is not None and nxt.line > previous.line):
            raise _ParseFailure(f"Fin d'instruction attendue avant '{nxt.value}'.", nxt.line, nxt.col)

    # Hooks of the JavaScript dialect (languages/javascript/parser.py); TypeScript keeps these defaults.
    def _scope(self, keyword: str, default: str) -> str:
        """Scope recorded for a declaration made with `keyword`."""
        return default

    def _step(self, operator: str) -> str:
        """Operator recorded for `x++` / `x--`."""
        return "+=" if operator == "++" else "-="

    def _declared_type(self, line: int) -> IRType | None:
        """Type documented just before a declaration starting at `line`."""
        return None

    def _documented(self, fn: IRFunction, line: int) -> IRFunction:
        """Function completed by the documentation just before `line`."""
        return fn

    def _module_comments(self, comments: list[str]) -> list[str]:
        return comments

    def parse_type(self) -> IRType:
        tok = self.peek()
        if tok.kind == "IDENT" and tok.value == "Array" and self.op(1) == "<":
            self.advance()
            self.advance()  # <
            inner = self.parse_type()
            self.expect("OP", ">")
            return IRType(id=self.next_id("type"), name="array", kind="generic", type_args=(inner,), location=self.loc(tok))
        if tok.kind in ("IDENT", "KW") and tok.value in ("number", "string", "boolean", "void", "null", "any", "unknown"):
            self.advance()
            canonical = {
                "number": "number",
                "string": "string",
                "boolean": "bool",
                "void": "void",
                "null": "null",
                "any": "any",
                "unknown": "unknown",
            }[tok.value]
            base = IRType(id=self.next_id("type"), name=canonical, kind="primitive" if canonical in ("number", "string", "bool", "void", "null") else "unknown", location=self.loc(tok))
        elif tok.kind == "IDENT":
            self.advance()
            self.diag(
                "TYPE_MAPPING_UNCERTAIN",
                f"Type TypeScript '{tok.value}' sans équivalence primitive garantie.",
                DiagnosticSeverity.WARNING,
                tok,
            )
            base = IRType(id=self.next_id("type"), name=tok.value, kind="named", location=self.loc(tok))
        else:
            raise _ParseFailure(f"Annotation de type invalide près de '{tok.value}'.", tok.line, tok.col)

        while self.op() == "[" and self.op(1) == "]":
            self.advance()
            self.advance()
            base = IRType(id=self.next_id("type"), name="array", kind="generic", type_args=(base,), location=self.loc(tok))
        return base

    def parse_module(self, module_name: str, comments: list[str], parser_label: str) -> IRModule:
        imports: list[IRImport] = []
        dependencies: list[IRDependency] = []
        constants: list[IRConstant] = []
        variables: list[IRVariable] = []
        functions: list[IRFunction] = []
        statements: list[IRStatement] = []

        while self.peek().kind != "EOF":
            self.skip_semi()
            if self.peek().kind == "EOF":
                break
            tok = self.peek()

            if tok.kind == "OP" and tok.value == "@":
                raise _ParseFailure("Les décorateurs TypeScript ne sont pas pris en charge en Phase 1.", tok.line, tok.col, "UNSUPPORTED_CONSTRUCT")

            if tok.kind == "KW" and tok.value in ("class", "interface", "type", "enum", "async"):
                raise _ParseFailure(f"Construction TypeScript '{tok.value}' hors sous-ensemble Phase 1.", tok.line, tok.col, "UNSUPPORTED_CONSTRUCT")

            if tok.kind == "KW" and tok.value == "import":
                imp, dep = self.parse_import()
                imports.append(imp)
                dependencies.append(dep)
                continue

            exported = False
            if self.match("KW", "export"):
                exported = True
                if self.peek().kind == "KW" and self.peek().value in ("class", "interface", "type", "enum", "async", "default"):
                    nxt = self.peek()
                    raise _ParseFailure(f"Export '{nxt.value}' hors sous-ensemble Phase 1.", nxt.line, nxt.col, "UNSUPPORTED_CONSTRUCT")

            if self.peek().kind == "KW" and self.peek().value == "function":
                functions.append(self._documented(self.parse_function(exported=exported), tok.line))
                continue

            if self.peek().kind == "KW" and self.peek().value in ("const", "let", "var"):
                decl_kw = self.advance()
                name_tok = self.expect("IDENT")
                t_ref: IRType | None = None
                if self.match("OP", ":"):
                    t_ref = self.parse_type()
                t_ref = t_ref or self._declared_type(tok.line)
                self.expect("OP", "=")
                init_expr = self.parse_expr()
                self.end_statement()
                if decl_kw.value == "const":
                    constants.append(
                        IRConstant(
                            id=self.next_id("const"),
                            name=name_tok.value,
                            value=init_expr,
                            type_ref=t_ref,
                            exported=exported,
                            location=self.loc(decl_kw, name_tok),
                        )
                    )
                else:
                    variables.append(
                        IRVariable(
                            id=self.next_id("var"),
                            name=name_tok.value,
                            type_ref=t_ref,
                            initializer=init_expr,
                            mutable=True,
                            scope=self._scope(decl_kw.value, "module"),
                            exported=exported,
                            location=self.loc(decl_kw, name_tok),
                        )
                    )
                continue

            stmt = self.parse_stmt()
            statements.append(stmt)

        return IRModule(
            schema_version=CURRENT_IR_VERSION,
            id=generate_stable_id("module", module_name, self.file_path),
            name=module_name,
            path=self.file_path,
            provenance=ProvenanceMetadata(
                source_language=self.language,
                adapter_id=self.language,
                adapter_version="0.2.0-phase1",
                parser=parser_label,
                confidence=0.95 if not self.blocked else 0.0,
            ),
            imports=tuple(imports),
            dependencies=tuple(dependencies),
            constants=tuple(constants),
            variables=tuple(variables),
            functions=tuple(functions),
            statements=tuple(statements),
            comments=tuple(self._module_comments(comments)),
            diagnostics=tuple(self.diagnostics),
        )

    def parse_import(self) -> tuple[IRImport, IRDependency]:
        start_tok = self.expect("KW", "import")
        symbols: list[str] = []
        bindings: list[IRImportBinding] = []
        kind = "side_effect"
        alias: str | None = None
        if self.match("OP", "{"):
            kind = "symbols"
            while self.op() != "}":
                sym = self.expect("IDENT")
                local = sym.value
                if self.match("IDENT", "as"):
                    local = self.expect("IDENT").value
                symbols.append(sym.value)
                bindings.append(IRImportBinding(name=sym.value, local_name=local))
                if not self.match("OP", ","):
                    break
            self.expect("OP", "}")
            self.expect("KW", "from")
        elif self.match("OP", "*"):
            kind = "namespace"
            self.expect("IDENT", "as")
            alias = self.expect("IDENT").value
            self.expect("KW", "from")
        elif self.peek().kind == "IDENT":
            kind = "default"
            symbols.append(self.advance().value)
            bindings.append(IRImportBinding(name="default", local_name=symbols[0]))
            self.expect("KW", "from")
        src_tok = self.expect("STRING")
        self.end_statement()
        dep_id = self.next_id("dep")
        if src_tok.value not in PROVEN_TS_IMPORTS:
            self.diag(
                "IMPORT_NOT_RESOLVED",
                f"L'import TypeScript '{src_tok.value}' n'a pas d'équivalence Python démontrée.",
                DiagnosticSeverity.WARNING,
                src_tok,
            )
        dep = IRDependency(id=dep_id, name=src_tok.value, scope="runtime", location=self.loc(start_tok, src_tok))
        imp = IRImport(
            id=self.next_id("imp"),
            source=src_tok.value,
            symbols=tuple(symbols),
            alias=alias,
            import_kind=kind,
            bindings=tuple(bindings),
            is_relative=src_tok.value.startswith("."),
            dependency_ref=dep_id,
            location=self.loc(start_tok, src_tok),
        )
        return imp, dep

    def parse_function(self, exported: bool) -> IRFunction:
        fn_tok = self.expect("KW", "function")
        name_tok = self.expect("IDENT")
        self.expect("OP", "(")
        params: list[IRParameter] = []
        while self.op() != ")":
            if self.op() == "...":
                raise _ParseFailure("Les paramètres rest (...args) ne sont pas pris en charge en Phase 1.", self.peek().line, self.peek().col, "UNSUPPORTED_CONSTRUCT")
            p_tok = self.expect("IDENT")
            p_type: IRType | None = None
            if self.match("OP", ":"):
                p_type = self.parse_type()
            default_expr: IRExpression | None = None
            if self.match("OP", "="):
                default_expr = self.parse_expr()
            params.append(
                IRParameter(
                    id=self.next_id("param"),
                    name=p_tok.value,
                    type_ref=p_type,
                    default_value=default_expr,
                    location=self.loc(p_tok),
                )
            )
            if not self.match("OP", ","):
                break
        self.expect("OP", ")")
        ret_type: IRType | None = None
        if self.match("OP", ":"):
            ret_type = self.parse_type()
        body = self.parse_block()
        return IRFunction(
            id=self.next_id("fn"),
            name=name_tok.value,
            parameters=tuple(params),
            return_type=ret_type,
            body=tuple(body),
            exported=exported,
            location=self.loc(fn_tok, name_tok),
        )

    def parse_block(self) -> list[IRStatement]:
        self.expect("OP", "{")
        stmts: list[IRStatement] = []
        while self.op() != "}":
            self.skip_semi()
            if self.op() == "}":
                break
            if self.peek().kind == "EOF":
                raise _ParseFailure("Accolade fermante '}' manquante.", self.peek().line, self.peek().col)
            stmts.append(self.parse_stmt())
        self.expect("OP", "}")
        return stmts

    def parse_stmt(self) -> IRStatement:
        tok = self.peek()

        if tok.kind == "KW" and tok.value in ("class", "interface", "type", "enum", "async", "switch"):
            raise _ParseFailure(f"Instruction TypeScript '{tok.value}' hors sous-ensemble Phase 1.", tok.line, tok.col, "UNSUPPORTED_CONSTRUCT")

        if tok.kind == "KW" and tok.value in ("const", "let", "var"):
            kw = self.advance()
            name_tok = self.expect("IDENT")
            t_ref: IRType | None = None
            if self.match("OP", ":"):
                t_ref = self.parse_type()
            t_ref = t_ref or self._declared_type(kw.line)
            init_expr: IRExpression | None = None
            if self.match("OP", "="):
                init_expr = self.parse_expr()
            self.end_statement()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="declaration",
                variable_decl=IRVariable(
                    id=self.next_id("var"),
                    name=name_tok.value,
                    type_ref=t_ref,
                    initializer=init_expr,
                    mutable=kw.value != "const",
                    scope=self._scope(kw.value, "local"),
                    location=self.loc(kw, name_tok),
                ),
                location=self.loc(kw, name_tok),
            )

        if tok.kind == "KW" and tok.value == "return":
            ret_tok = self.advance()
            if self.op() in (";", "}") or self.peek().kind == "EOF" or self.peek().line > ret_tok.line:
                self.skip_semi()
                return IRStatement(
                    id=self.next_id("stmt"),
                    kind="return",
                    return_stmt=IRReturn(id=self.next_id("ret"), value=None, location=self.loc(ret_tok)),
                    location=self.loc(ret_tok),
                )
            val = self.parse_expr()
            self.end_statement()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="return",
                return_stmt=IRReturn(id=self.next_id("ret"), value=val, location=self.loc(ret_tok)),
                location=self.loc(ret_tok),
            )

        if tok.kind == "KW" and tok.value == "if":
            return self.parse_if()

        if tok.kind == "KW" and tok.value == "while":
            w_tok = self.advance()
            self.expect("OP", "(")
            cond = self.parse_expr()
            self.expect("OP", ")")
            body = self.parse_block()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="loop",
                loop_stmt=IRLoop(
                    id=self.next_id("loop"),
                    loop_kind="while",
                    condition=cond,
                    body=tuple(body),
                    location=self.loc(w_tok),
                ),
                location=self.loc(w_tok),
            )

        if tok.kind == "KW" and tok.value == "for":
            return self.parse_for()

        if tok.kind == "KW" and tok.value == "try":
            return self.parse_try()

        if tok.kind == "KW" and tok.value == "throw":
            t_tok = self.advance()
            if self.match("KW", "new"):
                err_tok = self.expect("IDENT")
                self.expect("OP", "(")
                msg_expr = self.parse_expr() if self.op() != ")" else None
                self.expect("OP", ")")
                self.end_statement()
                return IRStatement(
                    id=self.next_id("stmt"),
                    kind="exception",
                    exception_stmt=IRException(
                        id=self.next_id("exc"),
                        action="raise",
                        error_type=IRType(id=self.next_id("type"), name=err_tok.value, kind="named"),
                        message_expr=msg_expr,
                        location=self.loc(t_tok),
                    ),
                    location=self.loc(t_tok),
                )
            msg_expr = self.parse_expr()
            self.end_statement()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="exception",
                exception_stmt=IRException(
                    id=self.next_id("exc"),
                    action="raise",
                    message_expr=msg_expr,
                    location=self.loc(t_tok),
                ),
                location=self.loc(t_tok),
            )

        if tok.kind == "KW" and tok.value == "break":
            self.advance()
            self.end_statement()
            return IRStatement(id=self.next_id("stmt"), kind="break", location=self.loc(tok))

        if tok.kind == "KW" and tok.value == "continue":
            self.advance()
            self.end_statement()
            return IRStatement(id=self.next_id("stmt"), kind="continue", location=self.loc(tok))

        expr = self.parse_expr()
        # Handle postfix ++ / --
        if self.op() in ("++", "--"):
            op_tok = self.advance()
            self.end_statement()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="assignment",
                target=expr,
                operator=self._step(op_tok.value),
                expression=IRExpression(id=self.next_id("expr"), kind="literal", raw="1", literal_type="int"),
                location=self.loc(tok, op_tok),
            )
        # Handle assignments
        if self.op() in ("=", "+=", "-=", "*=", "/=", "%="):
            op_tok = self.advance()
            rhs = self.parse_expr()
            self.end_statement()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="assignment",
                target=expr,
                operator=op_tok.value,
                expression=rhs,
                location=self.loc(tok, op_tok),
            )
        self.end_statement()
        return IRStatement(id=self.next_id("stmt"), kind="expression", expression=expr, location=self.loc(tok))

    def parse_if(self) -> IRStatement:
        if_tok = self.expect("KW", "if")
        self.expect("OP", "(")
        test = self.parse_expr()
        self.expect("OP", ")")
        consequent = self.parse_block()
        alternate: list[IRStatement] = []
        if self.match("KW", "else"):
            if self.peek().kind == "KW" and self.peek().value == "if":
                alternate = [self.parse_if()]
            else:
                alternate = self.parse_block()
        return IRStatement(
            id=self.next_id("stmt"),
            kind="condition",
            condition_stmt=IRCondition(
                id=self.next_id("cond"),
                test=test,
                consequent=tuple(consequent),
                alternate=tuple(alternate),
                location=self.loc(if_tok),
            ),
            location=self.loc(if_tok),
        )

    def parse_for(self) -> IRStatement:
        for_tok = self.expect("KW", "for")
        self.expect("OP", "(")
        # for (const x of arr)
        if self.peek().kind == "KW" and self.peek().value in ("const", "let", "var") and self.peek(2).value == "of":
            self.advance()  # const/let/var
            bind_tok = self.expect("IDENT")
            self.expect("KW", "of")
            iterable = self.parse_expr()
            self.expect("OP", ")")
            body = self.parse_block()
            return IRStatement(
                id=self.next_id("stmt"),
                kind="loop",
                loop_stmt=IRLoop(
                    id=self.next_id("loop"),
                    loop_kind="foreach",
                    binding_name=bind_tok.value,
                    iterable=iterable,
                    body=tuple(body),
                    location=self.loc(for_tok),
                ),
                location=self.loc(for_tok),
            )
        # C-style for (let i = 0; i < n; i++)
        kw = self.expect("KW")
        if kw.value not in ("let", "var"):
            raise _ParseFailure("Seules les boucles 'for (let i = ...; ...; ...)' ou 'for (const x of ...)' sont prises en charge.", kw.line, kw.col, "UNSUPPORTED_CONSTRUCT")
        bind_tok = self.expect("IDENT")
        t_ref = self.parse_type() if self.match("OP", ":") else None
        self.expect("OP", "=")
        init_val = self.parse_expr()
        self.expect("OP", ";")
        cond = self.parse_expr()
        self.expect("OP", ";")
        upd_target = self.parse_expr()
        if self.op() in ("++", "--"):
            op_tok = self.advance()
            upd_stmt = IRStatement(
                id=self.next_id("stmt"),
                kind="assignment",
                target=upd_target,
                operator=self._step(op_tok.value),
                expression=IRExpression(id=self.next_id("expr"), kind="literal", raw="1", literal_type="int"),
            )
        else:
            op_tok = self.expect("OP")
            rhs = self.parse_expr()
            upd_stmt = IRStatement(
                id=self.next_id("stmt"),
                kind="assignment",
                target=upd_target,
                operator=op_tok.value,
                expression=rhs,
            )
        self.expect("OP", ")")
        body = self.parse_block()
        init_stmt = IRStatement(
            id=self.next_id("stmt"),
            kind="declaration",
            variable_decl=IRVariable(
                id=self.next_id("var"),
                name=bind_tok.value,
                type_ref=t_ref,
                initializer=init_val,
                mutable=True,
                scope="local",
            ),
        )
        return IRStatement(
            id=self.next_id("stmt"),
            kind="loop",
            loop_stmt=IRLoop(
                id=self.next_id("loop"),
                loop_kind="for",
                binding_name=bind_tok.value,
                init_stmt=init_stmt,
                condition=cond,
                update_stmt=upd_stmt,
                body=tuple(body),
                location=self.loc(for_tok),
            ),
            location=self.loc(for_tok),
        )

    def parse_try(self) -> IRStatement:
        t_tok = self.expect("KW", "try")
        try_body = self.parse_block()
        catch_body: list[IRStatement] = []
        finally_body: list[IRStatement] = []
        binding_name: str | None = None
        if self.match("KW", "catch"):
            if self.match("OP", "("):
                if self.peek().kind == "IDENT":
                    binding_name = self.advance().value
                if self.match("OP", ":"):
                    self.parse_type()
                self.expect("OP", ")")
            catch_body = self.parse_block()
        if self.match("KW", "finally"):
            finally_body = self.parse_block()
        return IRStatement(
            id=self.next_id("stmt"),
            kind="exception",
            exception_stmt=IRException(
                id=self.next_id("exc"),
                action="try_catch",
                binding_name=binding_name or "err",
                try_body=tuple(try_body),
                catch_body=tuple(catch_body),
                finally_body=tuple(finally_body),
                location=self.loc(t_tok),
            ),
            location=self.loc(t_tok),
        )

    # Precedence climbing expression parser
    def parse_expr(self) -> IRExpression:
        return self.parse_or()

    def parse_or(self) -> IRExpression:
        expr = self.parse_and()
        while self.op() == "||":
            op = self.advance()
            rhs = self.parse_and()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator="||", operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_and(self) -> IRExpression:
        expr = self.parse_equality()
        while self.op() == "&&":
            op = self.advance()
            rhs = self.parse_equality()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator="&&", operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_equality(self) -> IRExpression:
        expr = self.parse_rel()
        while self.op() in ("===", "!==", "==", "!="):
            op = self.advance()
            rhs = self.parse_rel()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator=op.value, operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_rel(self) -> IRExpression:
        expr = self.parse_add()
        while self.op() in ("<", "<=", ">", ">="):
            op = self.advance()
            rhs = self.parse_add()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator=op.value, operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_add(self) -> IRExpression:
        expr = self.parse_mul()
        while self.op() in ("+", "-"):
            op = self.advance()
            rhs = self.parse_mul()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator=op.value, operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_mul(self) -> IRExpression:
        expr = self.parse_pow()
        while self.op() in ("*", "/", "%"):
            op = self.advance()
            rhs = self.parse_pow()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator=op.value, operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_pow(self) -> IRExpression:
        expr = self.parse_unary()
        if self.op() == "**":
            op = self.advance()
            rhs = self.parse_pow()
            expr = IRExpression(id=self.next_id("expr"), kind="binary", operator="**", operands=(expr, rhs), location=self.loc(op))
        return expr

    def parse_unary(self) -> IRExpression:
        if self.op() in ("-", "+", "!"):
            op = self.advance()
            operand = self.parse_unary()
            return IRExpression(id=self.next_id("expr"), kind="unary", operator=op.value, operands=(operand,), location=self.loc(op))
        if self.peek().kind == "KW" and self.peek().value == "await":
            raise _ParseFailure("async/await n'est pas pris en charge en Phase 1.", self.peek().line, self.peek().col, "UNSUPPORTED_CONSTRUCT")
        return self.parse_postfix()

    def parse_postfix(self) -> IRExpression:
        expr = self.parse_primary()
        while True:
            if self.match("OP", "."):
                prop = self.expect("IDENT")
                expr = IRExpression(id=self.next_id("expr"), kind="member", raw=prop.value, operands=(expr,), location=self.loc(prop))
            elif self.match("OP", "("):
                args: list[IRExpression] = []
                while self.op() != ")":
                    if self.op() == "=>":
                        raise _ParseFailure("Les fonctions fléchées (arrow functions) ne sont pas prises en charge en Phase 1.", self.peek().line, self.peek().col, "UNSUPPORTED_CONSTRUCT")
                    args.append(self.parse_expr())
                    if not self.match("OP", ","):
                        break
                self.expect("OP", ")")
                callee_str = _expr_name(expr)
                expr = IRExpression(
                    id=self.next_id("expr"),
                    kind="call",
                    callee=callee_str,
                    operands=(expr, *args),
                    location=expr.location,
                )
            elif self.match("OP", "["):
                idx_expr = self.parse_expr()
                self.expect("OP", "]")
                expr = IRExpression(id=self.next_id("expr"), kind="index", operands=(expr, idx_expr), location=expr.location)
            elif self.op() == "=>":
                raise _ParseFailure("Les fonctions fléchées (arrow functions) ne sont pas prises en charge en Phase 1.", self.peek().line, self.peek().col, "UNSUPPORTED_CONSTRUCT")
            else:
                break
        return expr

    def parse_primary(self) -> IRExpression:
        tok = self.peek()
        if tok.kind == "NUMBER":
            self.advance()
            ltype = "float" if "." in tok.value else "int"
            return IRExpression(id=self.next_id("expr"), kind="literal", raw=tok.value, literal_type=ltype, location=self.loc(tok))
        if tok.kind == "STRING":
            self.advance()
            return IRExpression(id=self.next_id("expr"), kind="literal", raw=tok.value, literal_type="string", location=self.loc(tok))
        if tok.kind == "KW" and tok.value in ("true", "false"):
            self.advance()
            return IRExpression(id=self.next_id("expr"), kind="literal", raw=tok.value, literal_type="bool", location=self.loc(tok))
        if tok.kind == "KW" and tok.value == "null":
            self.advance()
            return IRExpression(id=self.next_id("expr"), kind="literal", raw="null", literal_type="null", location=self.loc(tok))
        if tok.kind == "IDENT":
            self.advance()
            return IRExpression(id=self.next_id("expr"), kind="identifier", raw=tok.value, location=self.loc(tok))
        if self.match("OP", "("):
            if self.op() == ")" or (self.peek().kind == "IDENT" and self.op(1) == ":"):
                raise _ParseFailure("Les fonctions fléchées ne sont pas prises en charge en Phase 1.", tok.line, tok.col, "UNSUPPORTED_CONSTRUCT")
            expr = self.parse_expr()
            self.expect("OP", ")")
            return expr
        if self.match("OP", "["):
            elems: list[IRExpression] = []
            while self.op() != "]":
                elems.append(self.parse_expr())
                if not self.match("OP", ","):
                    break
            self.expect("OP", "]")
            return IRExpression(id=self.next_id("expr"), kind="array", operands=tuple(elems), location=self.loc(tok))
        raise _ParseFailure(f"Expression inattendue près de '{tok.value or tok.kind}'.", tok.line, tok.col)


def _expr_name(expr: IRExpression) -> str:
    if expr.kind == "identifier":
        return expr.raw
    if expr.kind == "member" and len(expr.operands) == 1:
        return f"{_expr_name(expr.operands[0])}.{expr.raw}"
    return expr.raw


def parse_typescript_to_ir(file_path: str, source: str) -> AnalysisResult:
    """Parse TypeScript source into a validated IRModule without executing code."""
    ts_parser = create_typescript_parser()
    parser_label = (
        "tree-sitter-typescript (available)"
        if ts_parser is not None
        else "ts-recursive-descent (tree-sitter non installé)"
    )
    return parse_with(_TSParser, file_path, source, parser_label, "TypeScript", (".ts",))


def parse_with(
    parser_class: type[_TSParser], file_path: str, source: str, parser_label: str, label: str, suffixes: tuple[str, ...],
    blocks: list[tuple[int, int, str, int | None]] | None = None,
) -> AnalysisResult:
    """Run `parser_class` (TypeScript, or its JavaScript dialect) on `source`."""
    language = parser_class.language
    try:
        blocks = [] if blocks is None else blocks
        tokens, comments = _tokenize(source, blocks)
        parser = parser_class(file_path, tokens, blocks)
        name = file_path.rsplit("/", 1)[-1]
        for suffix in suffixes:
            name = name.removesuffix(suffix)
        module = parser.parse_module(name or "module", comments, parser_label)
    except _ParseFailure as exc:
        return AnalysisResult(
            status="error",
            source_language=language,
            file_path=file_path,
            message=f"{exc.code} ligne {exc.line}, colonne {exc.col} : {exc.message}",
            diagnostics=(
                Diagnostic(
                    code=exc.code,
                    message=exc.message,
                    severity=DiagnosticSeverity.ERROR,
                    source=language,
                    location=SourceLocation(
                        file_path=file_path,
                        start=SourcePosition(line=max(1, exc.line), column=max(1, exc.col)),
                        end=SourcePosition(line=max(1, exc.line), column=max(1, exc.col) + 1),
                        language_id=language,
                    ),
                ),
            ),
            metadata={"parser_backend": parser_label, "blocked": True},
        )

    return AnalysisResult(
        status="error" if parser.blocked else "completed",
        source_language=language,
        file_path=file_path,
        message=(
            "Constructions non prises en charge détectées — traduction bloquée."
            if parser.blocked
            else f"Analyse {label} vers IR v{CURRENT_IR_VERSION} réussie."
        ),
        ir_module=module,
        diagnostics=tuple(parser.diagnostics),
        metadata={"parser_backend": parser_label, "blocked": parser.blocked},
    )
