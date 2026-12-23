"""Syntax of the C subset: tokens to a small tree, checked and typed later by `lower`.

Every construction outside the subset stops the parse with the code that names it, so a file is
never translated in part.
"""

from __future__ import annotations

from typing import Any, NoReturn

from .lexer import Token
from .types import CType, scalar

# Type keywords and the standard names the subset knows (stdint.h, stddef.h, stdbool.h).
TYPE_WORDS = frozenset({"void", "char", "short", "int", "long", "signed", "unsigned", "float", "double", "_Bool", "bool"})
STANDARD_TYPES = {
    "int8_t": ("i8", "stdint.h"), "uint8_t": ("u8", "stdint.h"), "int16_t": ("i16", "stdint.h"),
    "uint16_t": ("u16", "stdint.h"), "int32_t": ("i32", "stdint.h"), "uint32_t": ("u32", "stdint.h"),
    "int64_t": ("i64", "stdint.h"), "uint64_t": ("u64", "stdint.h"), "size_t": ("usize", ""),
}
_QUALIFIERS = frozenset({"const", "volatile", "static", "extern", "inline", "register", "auto", "restrict"})
_REFUSED_TYPES = {
    "struct": ("STRUCT_UNSUPPORTED", "Les structures (struct) ne sont pas encore prises en charge."),
    "union": ("STRUCT_UNSUPPORTED", "Les unions ne sont pas prises en charge."),
    "enum": ("ENUM_UNSUPPORTED", "Les énumérations (enum) ne sont pas encore prises en charge."),
    "typedef": ("TYPEDEF_UNSUPPORTED", "typedef n'est pas encore pris en charge."),
    "_Complex": ("UNSUPPORTED_CONSTRUCT", "Les nombres complexes ne sont pas pris en charge."),
    "_Atomic": ("UNSUPPORTED_CONSTRUCT", "_Atomic n'est pas pris en charge."),
    "_Thread_local": ("UNSUPPORTED_CONSTRUCT", "_Thread_local n'est pas pris en charge."),
}
_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", "&=", "|=", "^="})
_BINARY = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
    "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10,
}


class ParseFailure(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


class N:
    """A node of the tree: `kind`, its position, and the fields of that kind."""

    def __init__(self, kind: str, at: Token | N, **fields: Any) -> None:
        self.kind = kind
        self.line: int = at.line
        self.col: int = at.col
        self.__dict__.update(fields)

    def __getattr__(self, name: str) -> Any:  # fields differ by kind
        raise AttributeError(name)

    def __repr__(self) -> str:
        return f"N({self.kind}, {self.line})"


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.used_types: set[str] = set()  # standard type names met (their header is checked later)

    # -- helpers -----------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def advance(self) -> Token:
        token = self.tokens[self.pos]
        if token.kind != "eof":
            self.pos += 1
        return token

    def at(self, value: str, offset: int = 0) -> bool:
        token = self.peek(offset) if offset else self.tok
        return token.kind in ("op", "keyword") and token.value == value

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.advance()
            return True
        return False

    def expect(self, value: str) -> Token:
        if not self.at(value):
            self.fail("PARSE_ERROR", f"'{value}' attendu, trouvé '{self.tok.value or 'fin du fichier'}'.")
        return self.advance()

    def fail(self, code: str, message: str, at: Token | N | None = None) -> NoReturn:
        where = at or self.tok
        raise ParseFailure(code, message, where.line, where.col)

    def ident(self) -> Token:
        if self.tok.kind != "ident":
            self.fail("PARSE_ERROR", f"Identifiant attendu, trouvé '{self.tok.value or 'fin du fichier'}'.")
        return self.advance()

    # -- types -------------------------------------------------------------------------
    def starts_type(self, offset: int = 0) -> bool:
        token = self.peek(offset) if offset else self.tok
        if token.kind == "keyword":
            return token.value in TYPE_WORDS or token.value in _QUALIFIERS or token.value in _REFUSED_TYPES
        return token.kind == "ident" and token.value in STANDARD_TYPES

    def specifiers(self) -> tuple[CType, dict[str, bool], Token]:
        """Declaration specifiers: (type, storage flags, first token)."""
        first = self.tok
        words: list[str] = []
        flags = {"static": False, "extern": False, "const": False, "inline": False}
        standard: str | None = None
        while True:
            token = self.tok
            if token.kind == "keyword" and token.value in _REFUSED_TYPES:
                code, message = _REFUSED_TYPES[token.value]
                self.fail(code, message)
            if token.kind == "keyword" and token.value in _QUALIFIERS:
                if token.value == "volatile":
                    self.fail("UNSUPPORTED_CONSTRUCT", "volatile n'est pas pris en charge.")
                if token.value in flags:
                    flags[token.value] = True
                self.advance()
            elif token.kind == "keyword" and token.value in TYPE_WORDS:
                words.append(token.value)
                self.advance()
            elif token.kind == "ident" and token.value in STANDARD_TYPES and not words and standard is None:
                standard = token.value
                self.used_types.add(token.value)
                self.advance()
            else:
                break
        if standard is not None:
            if words:
                self.fail("PARSE_ERROR", f"Type invalide : {standard} {' '.join(words)}.", first)
            name = STANDARD_TYPES[standard][0]
        else:
            name = _combine(words, first, self)
        if name in ("bool",) and "bool" in words:
            self.used_types.add("bool")
        return CType(name, const=flags["const"]), flags, first

    def declarator(self, base: CType) -> tuple[Token, list[N | None]]:
        """`name` followed by its array dimensions (a size expression, or None for `[]`)."""
        if self.at("*"):
            self.fail("POINTER_UNSUPPORTED", "Les pointeurs ne sont pas encore pris en charge (seuls les tableaux le sont).")
        if self.at("("):
            self.fail("FUNCTION_POINTER_UNSUPPORTED", "Les déclarateurs entre parenthèses (pointeurs de fonction) ne sont pas pris en charge.")
        name = self.ident()
        dims: list[N | None] = []
        while self.accept("["):
            if self.accept("]"):
                dims.append(None)
                continue
            if self.at("static") or self.at("const"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Qualificatifs dans une dimension de tableau non pris en charge.")
            dims.append(self.conditional())
            self.expect("]")
        return name, dims

    # -- top level ---------------------------------------------------------------------
    def unit(self) -> list[N]:
        items: list[N] = []
        while self.tok.kind != "eof":
            if self.accept(";"):
                continue
            items.extend(self.external())
        return items

    def external(self) -> list[N]:
        if not self.starts_type():
            if self.tok.kind == "ident" and self.peek().kind == "op" and self.peek().value == "(":
                self.fail("PARSE_ERROR", f"Fonction '{self.tok.value}' déclarée sans type de retour (int implicite refusé).")
            self.fail("PARSE_ERROR", f"Déclaration attendue, trouvé '{self.tok.value}'.")
        base, flags, first = self.specifiers()
        name, dims = self.declarator(base)
        if self.at("("):
            if dims:
                self.fail("PARSE_ERROR", "Une fonction ne peut pas retourner un tableau.", name)
            params, variadic = self.parameters()
            if self.at("{"):
                body = self.block()
                return [N("function", name, name=name.value, ret=base, params=params, body=body, static=flags["static"],
                          variadic=variadic, flags=flags, start=first)]
            self.expect(";")
            return [N("prototype", name, name=name.value, ret=base, params=params, static=flags["static"], variadic=variadic,
                      flags=flags)]
        declarations = [self.finish_declarator(base, flags, name, dims)]
        while self.accept(","):
            other, more = self.declarator(base)
            declarations.append(self.finish_declarator(base, flags, other, more))
        self.expect(";")
        return [N("global", d, decl=d) for d in declarations]

    def finish_declarator(self, base: CType, flags: dict[str, bool], name: Token, dims: list[N | None]) -> N:
        init = None
        if self.accept("="):
            init = self.initializer()
        return N("declarator", name, name=name.value, base=base, dims=dims, init=init, flags=flags)

    def parameters(self) -> tuple[list[N], bool]:
        self.expect("(")
        params: list[N] = []
        if self.at("void") and self.peek().kind == "op" and self.peek().value == ")":
            self.advance()
            self.advance()
            return params, False
        if self.accept(")"):
            # f() declares a function without a prototype in C17: its arguments are not checked.
            return [N("unprototyped", self.tokens[self.pos - 1])], False
        variadic = False
        while True:
            if self.accept("..."):
                variadic = True
                break
            base, flags, first = self.specifiers()
            if self.tok.kind == "ident" or self.at("*") or self.at("("):
                name, dims = self.declarator(base)
            else:
                self.fail("PARSE_ERROR", "Paramètre sans nom non pris en charge.")
            params.append(N("param", name, name=name.value, base=base, dims=dims, const=flags["const"]))
            if not self.accept(","):
                break
        self.expect(")")
        return params, variadic

    def initializer(self) -> N:
        if self.at("{"):
            start = self.advance()
            items: list[N] = []
            while not self.at("}"):
                if self.at("[") or self.at("."):
                    self.fail("UNSUPPORTED_CONSTRUCT", "Les initialiseurs désignés ([i] = v, .champ = v) ne sont pas pris en charge.")
                items.append(self.initializer())
                if not self.accept(","):
                    break
            self.expect("}")
            return N("init_list", start, items=items)
        return self.assignment()

    # -- statements --------------------------------------------------------------------
    def block(self) -> N:
        start = self.expect("{")
        items: list[N] = []
        while not self.at("}"):
            if self.tok.kind == "eof":
                self.fail("PARSE_ERROR", "'}' attendu avant la fin du fichier.")
            items.extend(self.block_item())
        self.expect("}")
        return N("block", start, items=items)

    def block_item(self) -> list[N]:
        if self.starts_type():
            return [self.declaration()]
        return [self.statement()]

    def declaration(self) -> N:
        base, flags, first = self.specifiers()
        if flags["static"]:
            self.fail("STATIC_LOCAL_UNSUPPORTED", "Les variables locales static (qui gardent leur valeur entre deux appels) ne sont pas prises en charge.", first)
        if flags["extern"]:
            self.fail("UNSUPPORTED_CONSTRUCT", "Les déclarations extern locales ne sont pas prises en charge.", first)
        declarators = []
        while True:
            name, dims = self.declarator(base)
            if self.at("("):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les déclarations de fonctions locales ne sont pas prises en charge.", name)
            declarators.append(self.finish_declarator(base, flags, name, dims))
            if not self.accept(","):
                break
        self.expect(";")
        return N("decl", first, declarators=declarators)

    def statement(self) -> N:
        token = self.tok
        if token.kind == "op" and token.value == "{":
            return self.block()
        if token.kind == "op" and token.value == ";":
            self.advance()
            return N("empty", token)
        if token.kind == "keyword":
            word = token.value
            if word == "if":
                self.advance()
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                then = self.statement()
                other = self.statement() if self.accept("else") else None
                return N("if", token, cond=cond, then=then, other=other)
            if word == "while":
                self.advance()
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                return N("while", token, cond=cond, body=self.statement())
            if word == "do":
                self.advance()
                body = self.statement()
                self.expect("while")
                self.expect("(")
                cond = self.expression()
                self.expect(")")
                self.expect(";")
                return N("do", token, cond=cond, body=body)
            if word == "for":
                self.advance()
                self.expect("(")
                init: N | None = None
                if self.starts_type():
                    init = self.declaration()
                else:
                    if not self.at(";"):
                        init = N("expr", self.tok, expr=self.expression())
                    self.expect(";")
                test: N | None = None if self.at(";") else self.expression()
                self.expect(";")
                update = None if self.at(")") else self.expression()
                self.expect(")")
                return N("for", token, init=init, cond=test, update=update, body=self.statement())
            if word == "return":
                self.advance()
                value = None if self.at(";") else self.expression()
                self.expect(";")
                return N("return", token, value=value)
            if word in ("break", "continue"):
                self.advance()
                self.expect(";")
                return N(word, token)
            if word == "switch":
                return self.switch()
            if word in ("case", "default"):
                self.fail("PARSE_ERROR", f"'{word}' en dehors d'un switch.")
            if word == "goto":
                self.fail("GOTO_UNSUPPORTED", "goto n'a pas d'équivalent en Rust et n'est pas pris en charge.")
            if word in ("_Static_assert", "_Generic", "_Alignas", "_Alignof"):
                self.fail("UNSUPPORTED_CONSTRUCT", f"{word} n'est pas pris en charge.")
        if token.kind == "ident" and self.peek().kind == "op" and self.peek().value == ":":
            self.fail("GOTO_UNSUPPORTED", "Les étiquettes (pour goto) ne sont pas prises en charge.")
        expr = self.expression()
        self.expect(";")
        return N("expr", token, expr=expr)

    def switch(self) -> N:
        token = self.advance()
        self.expect("(")
        subject = self.expression()
        self.expect(")")
        self.expect("{")
        groups: list[N] = []  # each: labels (None = default) and the statements that follow them
        while not self.at("}"):
            if self.tok.kind == "eof":
                self.fail("PARSE_ERROR", "'}' attendu avant la fin du fichier.")
            if self.at("case") or self.at("default"):
                label_token = self.tok
                labels: list[N | None] = []
                while self.at("case") or self.at("default"):
                    if self.accept("default"):
                        labels.append(None)
                    else:
                        self.advance()
                        labels.append(self.conditional())
                    self.expect(":")
                groups.append(N("case", label_token, labels=labels, items=[]))
                continue
            if not groups:
                self.fail("SWITCH_UNSUPPORTED", "Instruction avant le premier case d'un switch.")
            groups[-1].items.extend(self.block_item())
        self.expect("}")
        return N("switch", token, subject=subject, groups=groups)

    # -- expressions -------------------------------------------------------------------
    def expression(self) -> N:
        expr = self.assignment()
        while self.at(","):
            token = self.advance()
            expr = N("comma", token, left=expr, right=self.assignment())
        return expr

    def assignment(self) -> N:
        left = self.conditional()
        if self.tok.kind == "op" and self.tok.value in _ASSIGN:
            token = self.advance()
            return N("assign", token, op=token.value, target=left, value=self.assignment())
        return left

    def conditional(self) -> N:
        cond = self.binary(1)
        if self.at("?"):
            token = self.advance()
            then = self.expression()
            self.expect(":")
            return N("ternary", token, cond=cond, then=then, other=self.conditional())
        return cond

    def binary(self, level: int) -> N:
        left = self.unary()
        while self.tok.kind == "op" and _BINARY.get(self.tok.value, 0) >= level:
            token = self.advance()
            right = self.binary(_BINARY[token.value] + 1)
            left = N("binary", token, op=token.value, left=left, right=right)
        return left

    def unary(self) -> N:
        token = self.tok
        if token.kind == "op" and token.value in ("++", "--"):
            self.advance()
            return N("prefix", token, op=token.value, operand=self.unary())
        if token.kind == "op" and token.value in ("+", "-", "!", "~"):
            self.advance()
            return N("unary", token, op=token.value, operand=self.unary())
        if token.kind == "op" and token.value in ("&", "*"):
            self.fail("POINTER_UNSUPPORTED", f"L'opérateur {token.value} (adresse ou indirection) n'est pas pris en charge : pas de pointeurs.")
        if token.kind == "keyword" and token.value == "sizeof":
            self.advance()
            if self.at("(") and self.starts_type(1):
                self.advance()
                ctype = self.type_name()
                self.expect(")")
                return N("sizeof_type", token, ctype=ctype)
            return N("sizeof_expr", token, operand=self.unary())
        if token.kind == "op" and token.value == "(" and self.starts_type(1):
            self.advance()
            ctype = self.type_name()
            self.expect(")")
            if self.at("{"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les littéraux composés ne sont pas pris en charge.")
            return N("cast", token, ctype=ctype, operand=self.unary())
        return self.postfix()

    def type_name(self) -> CType:
        base, flags, first = self.specifiers()
        if flags["static"] or flags["extern"]:
            self.fail("PARSE_ERROR", "Classe de stockage dans un nom de type.", first)
        if self.at("*"):
            self.fail("POINTER_UNSUPPORTED", "Les pointeurs ne sont pas encore pris en charge.")
        if self.at("["):
            self.fail("UNSUPPORTED_CONSTRUCT", "Conversion vers un type tableau non prise en charge.")
        return base

    def postfix(self) -> N:
        expr = self.primary()
        while True:
            token = self.tok
            if token.kind != "op":
                return expr
            if token.value == "[":
                self.advance()
                index = self.expression()
                self.expect("]")
                expr = N("index", token, base=expr, index=index)
            elif token.value == "(":
                self.advance()
                args: list[N] = []
                while not self.at(")"):
                    args.append(self.assignment())
                    if not self.accept(","):
                        break
                self.expect(")")
                expr = N("call", token, callee=expr, args=args)
            elif token.value in ("++", "--"):
                self.advance()
                expr = N("postfix", token, op=token.value, operand=expr)
            elif token.value in (".", "->"):
                self.fail("STRUCT_UNSUPPORTED", "L'accès aux champs (. et ->) n'est pas pris en charge : pas de structures.")
            else:
                return expr

    def primary(self) -> N:
        token = self.tok
        if token.kind == "number":
            self.advance()
            return N("number", token, text=token.value)
        if token.kind == "char":
            self.advance()
            return N("char", token, text=token.value)
        if token.kind == "string":
            self.advance()
            parts = [token.value]
            while self.tok.kind == "string":
                parts.append(self.advance().value)
            return N("string", token, parts=parts)
        if token.kind == "ident":
            self.advance()
            return N("ident", token, name=token.value)
        if token.kind == "keyword" and token.value in ("true", "false"):
            self.advance()
            self.used_types.add("bool")
            return N("bool", token, value=token.value == "true")
        if token.kind == "op" and token.value == "(":
            self.advance()
            if self.at("{"):
                self.fail("UNSUPPORTED_CONSTRUCT", "Les expressions-instructions ({ ... }) ne sont pas prises en charge.")
            expr = self.expression()
            self.expect(")")
            return N("paren", token, operand=expr)
        return self.fail("PARSE_ERROR", f"Expression attendue, trouvé '{token.value or 'fin du fichier'}'.")


def _combine(words: list[str], first: Token, parser: Parser) -> str:
    """The type named by a list of type keywords (6.7.2)."""
    counts = {w: words.count(w) for w in set(words)}
    longs = counts.pop("long", 0)
    signed = counts.pop("signed", 0)
    unsigned = counts.pop("unsigned", 0)
    if signed and unsigned or signed > 1 or unsigned > 1 or longs > 2 or any(v > 1 for v in counts.values()):
        parser.fail("PARSE_ERROR", f"Type invalide : {' '.join(words) or '(aucun)'}.", first)
    rest = set(counts)
    if not words:
        return parser.fail("PARSE_ERROR", "Type attendu (int implicite refusé).", first)
    if rest <= {"int"} and not (rest == set() and not (longs or signed or unsigned)):
        if longs:
            return "u64" if unsigned else "i64"
        return "u32" if unsigned else "i32"
    if rest == {"char"} and not longs:
        return "u8" if unsigned else "i8"
    if rest <= {"short", "int"} and "short" in rest and not longs:
        return "u16" if unsigned else "i16"
    if rest == {"double"} and not signed and not unsigned:
        if longs:
            return parser.fail("LONG_DOUBLE_UNSUPPORTED", "long double n'a pas d'équivalent en Rust.", first)
        return "f64"
    if rest == {"float"} and not (longs or signed or unsigned):
        return "f32"
    if rest in ({"_Bool"}, {"bool"}) and not (longs or signed or unsigned):
        return "bool"
    if rest == {"void"} and not (longs or signed or unsigned):
        return "void"
    return parser.fail("PARSE_ERROR", f"Type invalide : {' '.join(words)}.", first)


def scalar_type(name: str) -> CType:
    return scalar(name)
