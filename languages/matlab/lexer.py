"""Tokens of the MATLAB subset.

MATLAB's lexer depends on its context, and so does this one:
- `'` is a transpose after a value (a name, a number, a closing bracket, a transpose) written against it, and starts a
  character vector anywhere else;
- inside [ ] and { }, a space between two values separates two elements ([1 -2] has two, [1 - 2] one) and a newline
  ends a row; this lexer writes those separators as "," and ";" tokens, so that the parser sees no layout;
- `end` inside the brackets of an index is the last index ("endidx"), elsewhere the end of a block.
What only Octave accepts (# comments, "…" as a character vector, !, !=, ++, +=, endif…) stops the lexer with
OCTAVE_SYNTAX: the source is MATLAB, and MATLAB would refuse it.
"""

from __future__ import annotations

from dataclasses import dataclass

KEYWORDS = frozenset({
    "break", "case", "catch", "classdef", "continue", "else", "elseif", "end", "for", "function", "global", "if",
    "otherwise", "parfor", "persistent", "return", "spmd", "switch", "try", "while",
})
_OCTAVE_KEYWORDS = frozenset({
    "endfunction", "endif", "endwhile", "endfor", "endswitch", "end_try_catch", "unwind_protect",
    "unwind_protect_cleanup", "end_unwind_protect", "do", "until", "endparfor",
})
# Longest first.
_OPERATORS = (
    ".^", ".*", "./", ".\\", ".'", "==", "~=", "<=", ">=", "&&", "||",
    "+", "-", "*", "/", "\\", "^", "<", ">", "=", "&", "|", "~", ":", "(", ")", "[", "]", "{", "}", ",", ";", ".", "@",
)
_OCTAVE_OPERATORS = ("!=", "**", "++", "--", "+=", "-=", "*=", "/=", "^=", "|=", "&=")
_VALUE_END = frozenset({"name", "num", "str", "endidx"})
_CLOSERS = frozenset({")", "]", "}", "'", ".'"})


class LexError(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


@dataclass
class Token:
    kind: str  # num | str | name | kw | endidx | op | nl | eof
    value: str
    line: int
    col: int
    space: bool = False  # a space (or a continuation ...) right before the token
    number: float = 0.0


def ends_value(token: Token | None) -> bool:
    if token is None:
        return False
    return token.kind in _VALUE_END or (token.kind == "op" and token.value in _CLOSERS)


class Lexer:
    def __init__(self, src: str) -> None:
        self.src = src.replace("\r\n", "\n").replace("\r", "\n")
        self.i = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Token] = []
        self.comments: list[tuple[int, str]] = []
        self.stack: list[str] = []  # open brackets: "(", "[", "{", and "@(" for the parameters of an anonymous function
        self.space = False
        self.after_params = False  # just after the ) of @(x): the body of the function follows, without a separator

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

    def last(self) -> Token | None:
        return self.tokens[-1] if self.tokens else None

    def in_brackets(self) -> bool:
        return bool(self.stack) and self.stack[-1] in ("[", "{")

    def add(self, kind: str, value: str, line: int, col: int, number: float = 0.0) -> None:
        token = Token(kind, value, line, col, self.space, number)
        if self.in_brackets() and self.space and not self.after_params and self.starts_element(token) and ends_value(self.last()):
            self.tokens.append(Token("op", ",", line, col, True))  # [1 2]: two elements
        self.after_params = False
        self.tokens.append(token)
        self.space = False

    def starts_element(self, token: Token) -> bool:
        """Inside [ ] or { }, after a space: does this token start a new element?"""
        if token.kind in ("name", "num", "str", "endidx"):
            return True
        if token.kind != "op":
            return False
        if token.value in ("(", "[", "{", "@", "~"):
            return True
        if token.value in ("+", "-"):  # [1 -2]: a sign; [1 - 2]: a subtraction
            return self.peek() not in (" ", "\t", "\n")
        return False

    def row_end(self, line: int, col: int) -> None:
        last = self.last()
        if last is not None and not (last.kind == "op" and last.value in ("[", "{", ";", ",")):
            self.tokens.append(Token("op", ";", line, col, True))
        elif last is not None and last.kind == "op" and last.value == ",":
            last.value = ";"
        self.space = False

    def run(self) -> tuple[list[Token], list[tuple[int, str]]]:
        while self.i < len(self.src):
            char = self.peek()
            line, col = self.line, self.col
            if char in " \t":
                self.advance()
                self.space = True
                continue
            if char == "." and self.src.startswith("...", self.i):
                end = self.src.find("\n", self.i)
                self.advance((len(self.src) if end < 0 else end + 1) - self.i)  # the rest of the line is a comment
                self.space = True
                continue
            if char == "%":
                if self.block_comment():
                    continue
                end = self.src.find("\n", self.i)
                end = len(self.src) if end < 0 else end
                text = self.advance(end - self.i)
                self.comments.append((line, text[1:].strip()))
                continue
            if char == "#":
                raise self.fail("Commentaire # : syntaxe propre à Octave, MATLAB ne l'accepte pas (écrivez %).", "OCTAVE_SYNTAX")
            if char == "\n":
                self.advance()
                if self.stack and self.stack[-1] in ("(", "@("):
                    raise LexError("SYNTAX_ERROR", "Parenthèse non fermée en fin de ligne (MATLAB demande ... pour continuer).",
                                   line, col)
                if self.in_brackets():
                    self.row_end(line, col)
                else:
                    self.add("nl", "\n", line, col)
                continue
            if char == '"':
                raise self.fail("Chaîne entre guillemets doubles : un objet string pour MATLAB, un tableau de caractères pour Octave ; "
                                "écrivez-la entre apostrophes ('…').", "STRING_OBJECT")
            if char == "'":
                last = self.last()
                if ends_value(last) and not (self.space and self.in_brackets()) and not (self.space and last is not None and last.kind == "name"
                                                                                          and self.command_start()):
                    self.advance()
                    self.add("op", "'", line, col)
                else:
                    self.string(line, col)
                continue
            if char.isdigit() or (char == "." and self.peek(1).isdigit()):
                self.number(line, col)
                continue
            if char.isalpha():
                start = self.i
                while self.peek().isalnum() or self.peek() == "_":
                    self.advance()
                word = self.src[start:self.i]
                if word in _OCTAVE_KEYWORDS:
                    raise LexError("OCTAVE_SYNTAX", f"« {word} » : mot-clé propre à Octave, MATLAB ne l'accepte pas (écrivez end).",
                                   line, col)
                if word == "end" and self.stack:
                    self.add("endidx", word, line, col)
                elif word in KEYWORDS:
                    self.add("kw", word, line, col)
                else:
                    self.add("name", word, line, col)
                continue
            if char == "!":
                raise self.fail("« ! » : opérateur propre à Octave (écrivez ~ ou ~=).", "OCTAVE_SYNTAX")
            for op in _OCTAVE_OPERATORS:
                if self.src.startswith(op, self.i) and (op not in ("++", "--") or self.octave_decrement()):
                    raise self.fail(f"« {op} » : opérateur propre à Octave, MATLAB ne l'accepte pas.", "OCTAVE_SYNTAX")
            for op in _OPERATORS:
                if self.src.startswith(op, self.i):
                    self.advance(len(op))
                    self.operator(op, line, col)
                    break
            else:
                raise self.fail(f"Caractère inattendu : {char!r}.")
        if self.stack:
            raise LexError("SYNTAX_ERROR", f"« {self.stack[-1][-1]} » non fermé en fin de fichier.", self.line, self.col)
        self.add("nl", "\n", self.line, self.col)
        self.add("eof", "", self.line, self.col)
        return self.tokens, self.comments

    def octave_decrement(self) -> bool:
        """x++ or x-- (Octave): after a value, followed by the end of the statement. a--b is a - (-b) in MATLAB."""
        j = self.i + 2
        while j < len(self.src) and self.src[j] in " \t":
            j += 1
        return ends_value(self.last()) and (j >= len(self.src) or self.src[j] in ";,\n%")

    def command_start(self) -> bool:
        """The last token is a name that starts a statement: disp 'x' is the command syntax (refused by the parser)."""
        before = self.tokens[-2] if len(self.tokens) > 1 else None
        return before is None or before.kind == "nl" or (before.kind == "op" and before.value in (";", ","))

    def block_comment(self) -> bool:
        """%{ … %} on lines of their own (they may be nested)."""
        line_start = self.src.rfind("\n", 0, self.i) + 1
        line_end = self.src.find("\n", self.i)
        line_end = len(self.src) if line_end < 0 else line_end
        if self.src[line_start:line_end].strip() != "%{":
            return False
        depth = 0
        pos = line_start
        while pos < len(self.src):
            end = self.src.find("\n", pos)
            end = len(self.src) if end < 0 else end
            text = self.src[pos:end].strip()
            if text == "%{":
                depth += 1
            elif text == "%}":
                depth -= 1
                if depth == 0:
                    self.advance(end - self.i)
                    return True
            pos = end + 1
        raise self.fail("Commentaire %{ non fermé (%} manquant).")

    def string(self, line: int, col: int) -> None:
        self.advance()
        out = []
        while True:
            char = self.peek()
            if char in ("\n", "\0"):
                raise LexError("SYNTAX_ERROR", "Chaîne non terminée (apostrophe fermante manquante).", line, col)
            self.advance()
            if char == "'":
                if self.peek() == "'":
                    self.advance()
                    out.append("'")
                    continue
                break
            out.append(char)
        self.add("str", "".join(out), line, col)

    def number(self, line: int, col: int) -> None:
        start = self.i
        if self.peek() == "0" and self.peek(1) in "xXbB" and (self.peek(2).isalnum()):
            raise self.fail("Littéral hexadécimal ou binaire (0x…, 0b…) : un entier typé pour MATLAB, non pris en charge.",
                            "INTEGER_TYPE")
        while self.peek().isdigit():
            self.advance()
        if self.peek() == "." and not (self.peek(1) in ("*", "/", "\\", "^", "'") or self.src.startswith("...", self.i)):
            self.advance()
            while self.peek().isdigit():
                self.advance()
        if self.peek() in "eEdD" and (self.peek(1).isdigit() or (self.peek(1) in "+-" and self.peek(2).isdigit())):
            if self.peek() in "dD":
                raise self.fail("Exposant écrit d (1d3) : propre à Octave, écrivez 1e3.", "OCTAVE_SYNTAX")
            self.advance(2)
            while self.peek().isdigit():
                self.advance()
        text = self.src[start:self.i]
        if self.peek() in "ijIJ" and not (self.peek(1).isalnum() or self.peek(1) == "_"):
            raise self.fail("Nombre imaginaire (3i, 2j) : les nombres complexes ne sont pas pris en charge.", "COMPLEX_UNSUPPORTED")
        if self.peek().isalpha() or self.peek() == "_":
            raise self.fail(f"Nombre mal formé : {text}{self.peek()}.")
        self.add("num", text, line, col, float(text))

    def operator(self, op: str, line: int, col: int) -> None:
        if op in ("(", "[", "{"):
            last = self.last()
            opener = "@(" if op == "(" and last is not None and last.kind == "op" and last.value == "@" else op
            self.add("op", op, line, col)
            self.stack.append(opener)
            return
        if op in (")", "]", "}"):
            if not self.stack or self.stack[-1][-1] != {")": "(", "]": "[", "}": "{"}[op]:
                raise LexError("SYNTAX_ERROR", f"« {op} » inattendu.", line, col)
            opener = self.stack.pop()
            if op in ("]", "}"):
                last = self.last()
                if last is not None and last.kind == "op" and last.value in (",", ";") and last.space:
                    self.tokens.pop()  # [1 2 ] or a newline before ]
            self.space = False
            self.add("op", op, line, col)
            self.after_params = opener == "@("
            return
        if op == ";" and self.in_brackets():
            self.row_end(line, col)
            return
        self.add("op", op, line, col)


def tokenize(src: str) -> tuple[list[Token], list[tuple[int, str]]]:
    return Lexer(src).run()
