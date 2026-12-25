"""Syntax of the R subset: tokens to a small tree, checked and lowered later by `lower`.

The precedences are those of R's ?Syntax. Every construction outside the subset stops the parse with the code that
names it, so a file is never translated in part.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn

from .lexer import Token

# Binary operators: (precedence, right-associative). Higher binds tighter.
_BINARY: dict[str, tuple[int, bool]] = {
    "<-": (3, True), "<<-": (3, True),
    "->": (4, False), "->>": (4, False),
    "||": (6, False), "|": (6, False),
    "&&": (7, False), "&": (7, False),
    "==": (9, False), "!=": (9, False), "<": (9, False), ">": (9, False), "<=": (9, False), ">=": (9, False),
    "+": (10, False), "-": (10, False),
    "*": (11, False), "/": (11, False),
    "%%": (12, False), "|>": (12, False),
    ":": (13, False),
    "^": (15, True),
}
_EQUALS = 2  # x = value, at the level of a statement
_NOT = 8
_UNARY = 14
_COMPARE = 9
_CONSTANTS = frozenset({"TRUE", "FALSE", "NULL", "Inf", "NaN", "NA", "NA_integer_", "NA_real_", "NA_character_"})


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
        fields = {k: v for k, v in self.__dict__.items() if k not in ("kind", "line", "col")}
        return f"N({self.kind}, {fields})"


@dataclass
class Arg:
    """An argument of a call or of an index: its name (or None) and its value (None when empty, as in switch(x, a = , b = 1))."""

    name: str | None
    value: N | None
    line: int
    col: int


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.braces = 0  # depth of braces: a newline before `else` is allowed only inside braces

    # -- tokens ---------------------------------------------------------------------------------
    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def next(self) -> Token:
        token = self.tokens[self.pos]
        if token.kind != "eof":
            self.pos += 1
        return token

    def at(self, value: str, kind: str = "op") -> bool:
        return self.tok.kind == kind and self.tok.value == value

    def accept(self, value: str, kind: str = "op") -> bool:
        if self.at(value, kind):
            self.next()
            return True
        return False

    def expect(self, value: str, kind: str = "op") -> Token:
        if not self.at(value, kind):
            self.fail(f"« {value} » attendu, trouvé {self.describe(self.tok)}.")
        return self.next()

    def describe(self, token: Token) -> str:
        if token.kind == "eof":
            return "la fin du fichier"
        if token.kind == "newline":
            return "une fin de ligne"
        return f"« {token.value} »"

    def fail(self, message: str, code: str = "SYNTAX_ERROR", at: Token | N | None = None) -> NoReturn:
        where = at or self.tok
        raise ParseFailure(code, message, where.line, where.col)

    def skip_newlines(self) -> None:
        while self.tok.kind == "newline":
            self.next()

    # -- program --------------------------------------------------------------------------------
    def program(self) -> list[N]:
        body: list[N] = []
        while True:
            while self.tok.kind == "newline" or self.at(";"):
                self.next()
            if self.tok.kind == "eof":
                return body
            body.append(self.statement())
            if not (self.tok.kind in ("newline", "eof") or self.at(";")):
                self.fail(f"{self.describe(self.tok)} inattendu : une instruction se termine par une fin de ligne ou « ; ».")

    def statement(self) -> N:
        return self.expr(_EQUALS)

    def block(self, start: Token) -> N:
        self.braces += 1
        body: list[N] = []
        try:
            while True:
                while self.tok.kind == "newline" or self.at(";"):
                    self.next()
                if self.accept("}"):
                    return N("block", start, body=body)
                if self.tok.kind == "eof":
                    self.fail("« } » manquante.", at=start)
                body.append(self.statement())
                if not (self.tok.kind == "newline" or self.at(";") or self.at("}")):
                    self.fail(f"{self.describe(self.tok)} inattendu : une instruction se termine par une fin de ligne ou « ; ».")
        finally:
            self.braces -= 1

    # -- expressions ------------------------------------------------------------------------------
    def expr(self, min_prec: int) -> N:
        left = self.prefix()
        while True:
            token = self.tok
            op = token.value
            if token.kind == "special":
                prec, right_assoc = 12, False
            elif token.kind == "op" and op == "=" and min_prec <= _EQUALS:
                prec, right_assoc = _EQUALS, True
            elif token.kind == "op" and op in _BINARY:
                prec, right_assoc = _BINARY[op]
            elif token.kind == "op" and op == "**":
                prec, right_assoc, op = 15, True, "^"
            elif token.kind == "op" and op in ("~", "?"):
                self.fail(f"L'opérateur {op} (formules, aide) n'est pas pris en charge.", "UNSUPPORTED_CONSTRUCT")
            else:
                return left
            if prec < min_prec:
                return left
            self.next()
            self.skip_newlines()
            right = self.expr(prec if right_assoc else prec + 1) if op != "^" else self.power_operand()
            if prec == _COMPARE and self.tok.kind == "op" and self.tok.value in ("==", "!=", "<", ">", "<=", ">="):
                self.fail(f"« {self.tok.value} » inattendu : R n'enchaîne pas les comparaisons (a < b < c).")
            left = self.binary(op, token, left, right)

    def power_operand(self) -> N:
        """The right side of ^: a unary minus is allowed there (2^-1), and ^ is right-associative."""
        token = self.tok
        if self.at("-") or self.at("+"):
            self.next()
            operand = self.power_operand()
            return N("unary", token, op=token.value, x=operand)
        return self.expr(15)

    def binary(self, op: str, token: Token, left: N, right: N) -> N:
        if op in ("<-", "=", "<<-"):
            return N("assign", token, op="<<-" if op == "<<-" else "<-", target=left, value=right)
        if op in ("->", "->>"):
            return N("assign", token, op="<<-" if op == "->>" else "<-", target=right, value=left)
        if op == "|>":
            if right.kind != "call":
                self.fail("La partie droite de |> doit être un appel de fonction : x |> f(y).", at=token)
            return N("call", right, fn=right.fn, args=[Arg(None, left, left.line, left.col), *right.args])
        return N("binary", token, op=op, left=left, right=right)

    def prefix(self) -> N:
        token = self.tok
        if token.kind == "op" and token.value in ("-", "+"):
            self.next()
            operand = self.expr(_UNARY)
            return N("unary", token, op=token.value, x=operand)
        if token.kind == "op" and token.value == "!":
            self.next()
            operand = self.expr(_NOT + 1)
            return N("unary", token, op="!", x=operand)
        if token.kind == "op" and token.value == "~":
            self.fail("Les formules (~) ne sont pas prises en charge.", "UNSUPPORTED_CONSTRUCT")
        return self.postfix(self.primary())

    def primary(self) -> N:
        token = self.next()
        kind, value = token.kind, token.value
        if kind == "num":
            return N("num", token, value=token.number, text=value)
        if kind == "int":
            return N("int", token, value=token.number, text=value)
        if kind == "str":
            return N("str", token, value=value)
        if kind == "name":
            if self.at("::") or self.at(":::"):
                sep = self.next()
                if sep.value == ":::":
                    self.fail("L'opérateur ::: n'est pas pris en charge.", "UNSUPPORTED_CONSTRUCT", at=sep)
                name = self.next()
                if name.kind not in ("name", "str"):
                    self.fail("Nom attendu après ::.", at=name)
                return N("name", token, id=name.value, namespace=value, quoted=name.quoted)
            return N("name", token, id=value, namespace=None, quoted=token.quoted)
        if kind == "keyword":
            if value in _CONSTANTS:
                return N("const", token, value=value)
            if value == "function":
                return self.function(token)
            if value == "if":
                return self.if_(token)
            if value == "for":
                return self.for_(token)
            if value == "while":
                self.expect("(")
                cond = self.inner()
                self.expect(")")
                self.skip_newlines()
                return N("while", token, cond=cond, body=self.expr(_EQUALS))
            if value == "repeat":
                self.skip_newlines()
                return N("repeat", token, body=self.expr(_EQUALS))
            if value == "break":
                return N("break", token)
            if value == "next":
                return N("next", token)
            self.fail(f"« {value} » inattendu.", at=token)
        if kind == "op":
            if value == "(":
                inner = self.inner()
                self.expect(")")
                return N("paren", token, x=inner)
            if value == "{":
                return self.block(token)
            if value == "\\":
                return self.function(token)
        if kind == "special":
            self.fail(f"« {value} » inattendu.", at=token)
        self.fail(f"{self.describe(token)} inattendu.", at=token)

    def inner(self) -> N:
        """An expression between parentheses: newlines do not end it (the lexer drops them), = assigns."""
        return self.expr(_EQUALS)

    def postfix(self, node: N) -> N:
        while True:
            token = self.tok
            if self.at("("):
                self.next()
                node = N("call", token, fn=node, args=self.arguments(")"))
            elif self.at("[["):
                self.next()
                args = self.arguments("]")
                self.expect("]")
                node = N("index2", token, x=node, args=args)
            elif self.at("["):
                self.next()
                node = N("index", token, x=node, args=self.arguments("]"))
            elif self.at("$") or self.at("@"):
                if token.value == "@":
                    self.fail("Les slots (@) des objets S4 ne sont pas pris en charge.", "UNSUPPORTED_CONSTRUCT")
                self.next()
                name = self.next()
                if name.kind not in ("name", "str") and not (name.kind == "keyword" and name.value not in _CONSTANTS):
                    self.fail("Nom attendu après $.", at=name)
                node = N("dollar", token, x=node, name=name.value)
            else:
                return node

    def arguments(self, close: str) -> list[Arg]:
        args: list[Arg] = []
        if self.accept(close):
            return args
        while True:
            token = self.tok
            name = None
            if token.kind in ("name", "str") or token.kind == "keyword" and token.value in ("NULL", "NA", "TRUE", "FALSE", "Inf", "NaN"):
                following = self.peek()
                if following.kind == "op" and following.value == "=":
                    name = token.value
                    self.next()
                    self.next()
            if self.at(",") or self.at(close):
                value = None
            else:
                value = self.expr(_EQUALS + 1)
            args.append(Arg(name, value, token.line, token.col))
            if self.accept(close):
                return args
            self.expect(",")

    def function(self, token: Token) -> N:
        self.expect("(")
        params: list[tuple[str, N | None, Token]] = []
        if not self.accept(")"):
            while True:
                name = self.next()
                if name.kind != "name":
                    self.fail(f"Nom de paramètre attendu, trouvé {self.describe(name)}.", at=name)
                default = None
                if self.accept("="):
                    default = self.expr(_EQUALS + 1)
                if any(p[0] == name.value for p in params):
                    self.fail(f"Le paramètre {name.value} apparaît deux fois.", at=name)
                params.append((name.value, default, name))
                if self.accept(")"):
                    break
                self.expect(",")
        self.skip_newlines()
        body = self.expr(_EQUALS)
        return N("function", token, params=params, body=body)

    def if_(self, token: Token) -> N:
        self.expect("(")
        cond = self.inner()
        self.expect(")")
        self.skip_newlines()
        then = self.expr(_EQUALS)
        otherwise = None
        if self.at("else", "keyword"):
            self.next()
            self.skip_newlines()
            otherwise = self.expr(_EQUALS)
        elif self.tok.kind == "newline" and self.braces > 0:
            mark = self.pos
            self.skip_newlines()
            if self.at("else", "keyword"):
                self.next()
                self.skip_newlines()
                otherwise = self.expr(_EQUALS)
            else:
                self.pos = mark
        return N("if", token, cond=cond, then=then, otherwise=otherwise)

    def for_(self, token: Token) -> N:
        self.expect("(")
        var = self.next()
        if var.kind != "name":
            self.fail("Nom de variable attendu après for (.", at=var)
        self.expect("in", "keyword")
        seq = self.inner()
        self.expect(")")
        self.skip_newlines()
        return N("for", token, var=var.value, seq=seq, body=self.expr(_EQUALS))


def parse(tokens: list[Token]) -> list[N]:
    return Parser(tokens).program()
