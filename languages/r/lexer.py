"""Tokens of the R subset (R 4.5).

A newline ends an expression only where R's own lexer says so: at the top level and directly inside braces, not
inside parentheses or brackets. The parser skips the newlines R allows elsewhere (after a binary operator, an
`if (…)`, an `else`…).
"""

from __future__ import annotations

from dataclasses import dataclass

# Longest first.
_OPERATORS = (
    "<<-", "->>", ":::", "|>",
    "<-", "->", "<=", ">=", "==", "!=", "&&", "||", "::", "[[", "**",
    "+", "-", "*", "/", "^", "<", ">", "!", "&", "|", "~", "?", ":", "=", "$", "@", "(", ")", "{", "}", "[", "]", ",", ";", "\\",
)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "a": "\a", "b": "\b", "f": "\f", "v": "\v", "\\": "\\", '"': '"', "'": "'",
            "`": "`", " ": " ", "\n": "\n"}
KEYWORDS = frozenset({"if", "else", "repeat", "while", "function", "for", "next", "break", "in", "TRUE", "FALSE", "NULL", "Inf", "NaN",
                      "NA", "NA_integer_", "NA_real_", "NA_character_"})


class LexError(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


@dataclass
class Token:
    kind: str  # num | int | str | name | keyword | op | special (%…%) | newline | eof
    value: str
    line: int
    col: int
    quoted: bool = False  # a name written between backquotes
    number: float | int | None = None


def _is_name_start(char: str) -> bool:
    return char.isalpha() or char == "."


def _is_name_char(char: str) -> bool:
    return char.isalnum() or char in "._"


class Lexer:
    def __init__(self, src: str) -> None:
        self.src = src
        self.i = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Token] = []
        self.comments: list[tuple[int, str]] = []
        self.stack: list[str] = []  # the open brackets: "(", "[", "{"

    def peek(self, offset: int = 0) -> str:
        j = self.i + offset
        return self.src[j] if j < len(self.src) else "\0"

    def advance(self, count: int = 1) -> str:
        text = self.src[self.i:self.i + count]
        for char in text:
            if char == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1
        self.i += count
        return text

    def fail(self, message: str, code: str = "SYNTAX_ERROR") -> LexError:
        return LexError(code, message, self.line, self.col)

    def add(self, kind: str, value: str, line: int, col: int, **extra: object) -> None:
        self.tokens.append(Token(kind, value, line, col, **extra))  # type: ignore[arg-type]

    def run(self) -> tuple[list[Token], list[tuple[int, str]]]:
        while self.i < len(self.src):
            char = self.peek()
            line, col = self.line, self.col
            if char == "\n":
                self.advance()
                if (not self.stack or self.stack[-1] == "{") and self.tokens and self.tokens[-1].kind != "newline":
                    self.add("newline", "\n", line, col)
                continue
            if char in " \t\r\f":
                self.advance()
                continue
            if char == "#":
                start = self.i
                while self.i < len(self.src) and self.peek() != "\n":
                    self.advance()
                self.comments.append((line, self.src[start + 1:self.i].strip()))
                continue
            if char in "rR" and self.peek(1) in "\"'" and self.raw_string():
                continue
            if char in "\"'":
                self.add("str", self.string(char), line, col)
                continue
            if char == "`":
                self.advance()
                start = self.i
                while self.peek() != "`":
                    if self.i >= len(self.src) or self.peek() == "\n":
                        raise self.fail("Nom entre accents graves (`…`) non terminé.")
                    self.advance()
                name = self.src[start:self.i]
                self.advance()
                self.add("name", name, line, col, quoted=True)
                continue
            if char.isdigit() or char == "." and self.peek(1).isdigit():
                self.number(line, col)
                continue
            if _is_name_start(char):
                start = self.i
                while self.i < len(self.src) and _is_name_char(self.peek()):
                    self.advance()
                word = self.src[start:self.i]
                self.add("keyword" if word in KEYWORDS else "name", word, line, col)
                continue
            if char == "%":
                end = self.src.find("%", self.i + 1)
                newline = self.src.find("\n", self.i + 1)
                if end < 0 or 0 <= newline < end:
                    raise self.fail("Opérateur %…% non terminé.")
                self.add("special", self.advance(end + 1 - self.i), line, col)
                continue
            for op in _OPERATORS:
                if self.src.startswith(op, self.i):
                    self.advance(len(op))
                    self.bracket(op)
                    self.add("op", op, line, col)
                    break
            else:
                raise self.fail(f"Caractère inattendu : {char!r}.")
        self.add("eof", "", self.line, self.col)
        return self.tokens, self.comments

    def bracket(self, op: str) -> None:
        if op in ("(", "[", "{"):
            self.stack.append(op)
        elif op == "[[":
            self.stack += ["[", "["]
        elif op in (")", "]", "}"):
            if self.stack:
                self.stack.pop()

    def number(self, line: int, col: int) -> None:
        start = self.i
        if self.peek() == "0" and self.peek(1) in "xX":
            self.advance(2)
            while self.peek() in "0123456789abcdefABCDEF" and self.i < len(self.src):
                self.advance()
            digits = self.src[start + 2:self.i]
            if not digits:
                raise self.fail("Nombre hexadécimal sans chiffres.")
            if self.peek() in "pP.":
                raise self.fail("Les nombres hexadécimaux à virgule ne sont pas pris en charge.", "UNSUPPORTED_CONSTRUCT")
            value: float | int = float(int(digits, 16))
        else:
            while self.peek().isdigit():
                self.advance()
            if self.peek() == ".":
                self.advance()
                while self.peek().isdigit():
                    self.advance()
            if self.peek() in "eE" and (self.peek(1).isdigit() or self.peek(1) in "+-" and self.peek(2).isdigit()):
                self.advance(2)
                while self.peek().isdigit():
                    self.advance()
            value = float(self.src[start:self.i])
        text = self.src[start:self.i]
        if self.peek() == "i":
            raise self.fail("Les nombres complexes ne sont pas pris en charge.", "UNSUPPORTED_CONSTRUCT")
        if self.peek() == "L":
            self.advance()
            if value != int(value) or abs(value) > 2147483647:
                raise self.fail(f"{text}L n'est pas un entier de R : écrivez {text} (un double).", "UNSUPPORTED_CONSTRUCT")
            self.add("int", text + "L", line, col, number=int(value))
            return
        self.add("num", text, line, col, number=value)

    def string(self, quote: str) -> str:
        self.advance()
        out: list[str] = []
        while True:
            if self.i >= len(self.src):
                raise self.fail("Chaîne non terminée.")
            char = self.peek()
            if char == quote:
                self.advance()
                return "".join(out)
            if char != "\\":
                out.append(self.advance())
                continue
            self.advance()
            esc = self.peek()
            if esc in _ESCAPES:
                self.advance()
                out.append(_ESCAPES[esc])
            elif esc == "x":
                self.advance()
                digits = self.hex_digits(2)
                if not digits:
                    raise self.fail("'\\x' sans chiffres hexadécimaux.")
                out.append(chr(int(digits, 16)))
            elif esc in "uU":
                self.advance()
                braced = self.peek() == "{"
                if braced:
                    self.advance()
                digits = self.hex_digits(4 if esc == "u" else 8)
                if braced:
                    if self.peek() != "}":
                        raise self.fail("'\\u{…}' non terminé.")
                    self.advance()
                if not digits:
                    raise self.fail(f"'\\{esc}' sans chiffres hexadécimaux.")
                point = int(digits, 16)
                if point == 0 or 0xD800 <= point <= 0xDFFF or point > 0x10FFFF:
                    raise self.fail(f"\\{esc}{digits} n'est pas un caractère valide.")
                out.append(chr(point))
            elif esc in "01234567":
                digits = ""
                while len(digits) < 3 and self.peek() in "01234567":
                    digits += self.advance()
                point = int(digits, 8)
                if point == 0:
                    raise self.fail("Le caractère nul (\\0) n'est pas permis dans une chaîne de R.")
                out.append(chr(point))
            else:
                raise self.fail(f"'\\{esc}' est un échappement inconnu de R.")

    def hex_digits(self, most: int) -> str:
        digits = ""
        while len(digits) < most and self.peek() in "0123456789abcdefABCDEF" and self.i < len(self.src):
            digits += self.advance()
        return digits

    def raw_string(self) -> bool:
        """r"(…)", r"[…]", r"{…}", with any number of dashes: R 4.0's raw strings."""
        line, col = self.line, self.col
        quote = self.peek(1)
        j = self.i + 2
        dashes = 0
        while j < len(self.src) and self.src[j] == "-":
            dashes += 1
            j += 1
        if j >= len(self.src) or self.src[j] not in "([{":
            return False
        closing = {"(": ")", "[": "]", "{": "}"}[self.src[j]] + "-" * dashes + quote
        end = self.src.find(closing, j + 1)
        if end < 0:
            raise self.fail("Chaîne brute r\"(…)\" non terminée.")
        text = self.src[j + 1:end]
        self.advance(end + len(closing) - self.i)
        self.add("str", text, line, col)
        return True


def tokenize(src: str) -> tuple[list[Token], list[tuple[int, str]]]:
    return Lexer(src).run()
