"""Tokens of the Ruby subset.

Ruby ends a statement at the end of a line unless the line obviously continues (an operator, a comma, an open
parenthesis or bracket, a next line that starts with `.method`). The lexer emits a `nl` token only where a
statement can end, and records whether a space precedes each token: `foo -1` (an argument) and `foo - 1` (a
subtraction) differ only by that.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

KEYWORDS = frozenset({
    "alias", "and", "begin", "break", "case", "class", "def", "defined?", "do", "else", "elsif", "end", "ensure", "false",
    "for", "if", "in", "module", "next", "nil", "not", "or", "redo", "rescue", "retry", "return", "self", "super", "then",
    "true", "undef", "unless", "until", "when", "while", "yield", "__FILE__", "__LINE__", "__method__", "BEGIN", "END",
})
# Longest first: the lexer takes the first one that matches.
OPERATORS = (
    "**=", "<=>", "===", "...", "<<=", ">>=", "&&=", "||=", "&.",
    "**", "==", "!=", ">=", "<=", "&&", "||", "<<", ">>", "+=", "-=", "*=", "/=", "%=", "|=", "&=", "^=", "=~", "!~",
    "..", "::", "->", "=>",
    "+", "-", "*", "/", "%", "=", "<", ">", "!", "&", "|", "^", "~", "?", ":", ",", ".", ";", "(", ")", "[", "]", "{", "}",
)
# After these, a line break does not end the statement.
_CONTINUES = frozenset(OPERATORS) - {")", "]", "}", "?"} | {"and", "or", "not"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "f": "\f", "v": "\v", "a": "\a", "b": "\b", "e": "\x1b", "s": " ", "0": "\0"}


class LexError(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


@dataclass
class Token:
    kind: str  # ident | const | keyword | int | float | string | symbol | op | nl | eof | ivar | gvar
    value: str
    line: int
    col: int
    space: bool = False  # a space or a line start precedes the token
    # A double-quoted string: its pieces, text (str) or the tokens of an interpolation (list).
    parts: list[str | list[Token]] = field(default_factory=list)


def tokenize(source: str) -> tuple[list[Token], list[tuple[int, str]]]:
    """Return (tokens, comments with their line)."""
    lexer = _Lexer(source)
    lexer.run()
    return lexer.tokens, lexer.comments


class _Lexer:
    def __init__(self, source: str, line: int = 1, col: int = 1, nested: bool = False) -> None:
        self.src, self.i, self.line, self.col = source, 0, line, col
        self.tokens: list[Token] = []
        self.comments: list[tuple[int, str]] = []
        self.depth = 0  # open ( and [: a line break inside does not end a statement
        self.nested = nested

    def fail(self, code: str, message: str) -> LexError:
        return LexError(code, message, self.line, self.col)

    def advance(self, n: int = 1) -> str:
        text = self.src[self.i:self.i + n]
        for char in text:
            if char == "\n":
                self.line, self.col = self.line + 1, 1
            else:
                self.col += 1
        self.i += n
        return text

    def add(self, kind: str, value: str, line: int, col: int, space: bool, parts: list[str | list[Token]] | None = None) -> None:
        self.tokens.append(Token(kind, value, line, col, space, parts or []))

    def newline(self, line: int, col: int) -> None:
        last = self.tokens[-1] if self.tokens else None
        if self.depth or last is None or last.kind == "nl":
            return
        if last.kind in ("op", "keyword") and last.value in _CONTINUES:
            return
        # A next line that starts with .method (not ..) continues the expression.
        rest = self.src[self.i:]
        match = re.match(r"[ \t]*(?:#[^\n]*\n[ \t]*)*(&?\.)(?!\.)", rest)
        if match:
            return
        self.add("nl", "\n", line, col, True)

    def run(self) -> None:
        src = self.src
        space = True
        while self.i < len(src):
            char = src[self.i]
            line, col = self.line, self.col
            if char in " \t\r":
                self.advance()
                space = True
                continue
            if char == "\\" and src.startswith("\\\n", self.i):
                self.advance(2)
                space = True
                continue
            if char == "\n":
                self.advance()
                self.newline(line, col)
                space = True
                continue
            if char == "#":
                end = src.find("\n", self.i)
                end = len(src) if end < 0 else end
                self.comments.append((line, src[self.i + 1:end]))
                self.advance(end - self.i)
                continue
            if col == 1 and src.startswith("=begin", self.i):
                end = src.find("\n=end", self.i)
                if end < 0:
                    raise self.fail("PARSE_ERROR", "Commentaire =begin sans =end.")
                stop = src.find("\n", end + 1)
                self.advance((len(src) if stop < 0 else stop) - self.i)
                continue
            if col == 1 and src.startswith("__END__", self.i) and src[self.i + 7:self.i + 8] in ("", "\n", "\r"):
                break
            if char.isdigit():
                self.number(space)
            elif char.isalpha() or char == "_" or ord(char) > 127:
                self.word(space)
            elif char == "@":
                match = re.match(r"@@?\w+", src[self.i:])
                text = self.advance(len(match[0])) if match else self.advance()
                self.add("ivar", text, line, col, space)
            elif char == "$":
                match = re.match(r"\$(?:\w+|[!@&`'+~=/\\,;.<>_*$?:\"0])", src[self.i:])
                text = self.advance(len(match[0])) if match else self.advance()
                self.add("gvar", text, line, col, space)
            elif char == '"':
                self.advance()
                self.add("string", "", line, col, space, self.double('"'))
            elif char == "'":
                self.advance()
                self.add("string", "", line, col, space, [self.single("'")])
            elif char == "`":
                raise self.fail("UNSUPPORTED_CONSTRUCT", "Les commandes du système (`…`) ne sont pas prises en charge.")
            elif char == "%" and re.match(r"%[wWiIqQ]?[\[({<|!/]", src[self.i:]) and (space or not self.tokens) and not self.value_before():
                self.percent(space)
            elif char == ":" and re.match(r":(?:[A-Za-z_]\w*[?!=]?|\"|')", src[self.i:]) and not src.startswith("::", self.i) and (space or self.after_open()):
                self.symbol(space)
            elif char == "?" and re.match(r"\?\w(?!\w)", src[self.i:]) and space and not src[self.i + 2:self.i + 3].isspace() and src[self.i + 2:self.i + 3] not in ("", ":"):
                raise self.fail("UNSUPPORTED_CONSTRUCT", "Les littéraux de caractère (?a) ne sont pas pris en charge.")
            elif char == "<" and re.match(r"<<[~-]?(?:[A-Z_]+|'[A-Z_]+'|\"[A-Z_]+\")", src[self.i:]) and space and self.value_before() is False:
                raise self.fail("HEREDOC_UNSUPPORTED", "Les heredocs (<<~TEXTE) ne sont pas pris en charge.")
            else:
                for op in OPERATORS:
                    if src.startswith(op, self.i):
                        break
                else:
                    raise self.fail("PARSE_ERROR", f"Caractère inattendu : {char!r}.")
                self.advance(len(op))
                if op in ("(", "["):
                    self.depth += 1
                elif op in (")", "]"):
                    self.depth = max(0, self.depth - 1)
                self.add("op", op, line, col, space)
                if op == ";":
                    self.tokens[-1] = Token("nl", ";", line, col, space)
            space = False
        if not self.nested:
            self.newline(self.line, self.col)
            self.add("eof", "", self.line, self.col, True)

    def value_before(self) -> bool:
        """The previous token ends a value: `a % b`, `a [i]` then read as operators."""
        if not self.tokens:
            return False
        last = self.tokens[-1]
        return last.kind in ("int", "float", "string", "symbol", "const", "ivar", "gvar") or last.kind == "op" and last.value in (")", "]", "}") \
            or last.kind == "keyword" and last.value in ("end", "self", "nil", "true", "false")

    def after_open(self) -> bool:
        return bool(self.tokens) and self.tokens[-1].kind == "op" and self.tokens[-1].value in ("(", "[", ",", "{", "|")

    def number(self, space: bool) -> None:
        line, col = self.line, self.col
        rest = self.src[self.i:]
        match = re.match(r"0[xX][0-9a-fA-F](?:_?[0-9a-fA-F])*|0[bB][01](?:_?[01])*|0[oO]?[0-7](?:_?[0-7])*(?![\d.])|"
                         r"\d(?:_?\d)*(?:\.\d(?:_?\d)*)?(?:[eE][+-]?\d+)?", rest)
        assert match
        text = match[0]
        if re.match(r"[a-zA-Z_]", rest[len(text):len(text) + 1]) and not rest[len(text):].startswith(("e", "E")):
            if rest[len(text)] in "ri":
                raise self.fail("UNSUPPORTED_CONSTRUCT", "Les nombres rationnels (3r) et complexes (2i) ne sont pas pris en charge.")
        self.advance(len(text))
        clean = text.replace("_", "")
        if re.fullmatch(r"0[xX].*", clean):
            value = str(int(clean, 16))
        elif re.fullmatch(r"0[bB].*", clean):
            value = str(int(clean[2:], 2))
        elif re.fullmatch(r"0[oO]?[0-7]+", clean) and len(clean) > 1:
            value = str(int(clean.lstrip("0oO") or "0", 8))
        elif re.search(r"[.eE]", clean):
            self.add("float", repr(float(clean)), line, col, space)
            return
        else:
            value = str(int(clean))
        self.add("int", value, line, col, space)

    def word(self, space: bool) -> None:
        line, col = self.line, self.col
        match = re.match(r"[^\W\d]\w*", self.src[self.i:])
        assert match
        text = match[0]
        after = self.src[self.i + len(text):self.i + len(text) + 2]
        # `even?`, `save!` are names; `a ? b : c`, `a != b`, `a?b:c` are not.
        if after[:1] in ("?", "!") and after[1:2] != "=" and not (after[:1] == "?" and after[1:2] in (":",)) \
                and not (self.tokens and self.tokens[-1].kind == "op" and self.tokens[-1].value == "." and False):
            if not (after[:1] == "?" and text[0].isupper()):
                text += after[0]
        if text == "defined" and after.startswith("?"):
            text = "defined?"
        self.advance(len(text))
        after_dot = bool(self.tokens) and self.tokens[-1].kind == "op" and self.tokens[-1].value in (".", "&.") and not space
        if self.src[self.i:self.i + 1] == ":" and self.src[self.i + 1:self.i + 2] != ":" and not after_dot and (
                self.after_open() or self.tokens and self.tokens[-1].kind in ("ident",)):
            raise self.fail("HASH_UNSUPPORTED", "Les arguments nommés et les hachages ({clé: valeur}) ne sont pas pris en charge.")
        if text in KEYWORDS and not after_dot:
            self.add("keyword", text, line, col, space)
        elif text[0].isupper():
            self.add("const", text, line, col, space)
        else:
            self.add("ident", text, line, col, space)

    def single(self, close: str) -> str:
        out: list[str] = []
        while True:
            if self.i >= len(self.src):
                raise self.fail("PARSE_ERROR", "Chaîne non terminée.")
            char = self.advance()
            if char == close:
                return "".join(out)
            if char == "\\" and self.src[self.i:self.i + 1] in (close, "\\"):
                out.append(self.advance())
            else:
                out.append(char)

    def double(self, close: str) -> list[str | list[Token]]:
        parts: list[str | list[Token]] = []
        text: list[str] = []
        while True:
            if self.i >= len(self.src):
                raise self.fail("PARSE_ERROR", "Chaîne non terminée.")
            char = self.src[self.i]
            if char == close:
                self.advance()
                break
            if char == "\\":
                text.append(self.escape())
                continue
            if char == "#" and self.src[self.i + 1:self.i + 2] in ("@", "$"):
                raise self.fail("UNSUPPORTED_CONSTRUCT", "L'interpolation #@variable ou #$variable n'est pas prise en charge.")
            if char == "#" and self.src[self.i + 1:self.i + 2] == "{":
                if text:
                    parts.append("".join(text))
                    text = []
                self.advance(2)
                start, line, col, depth = self.i, self.line, self.col, 1
                while depth:
                    if self.i >= len(self.src):
                        raise self.fail("PARSE_ERROR", "Interpolation #{…} non terminée.")
                    c = self.src[self.i]
                    if c in "\"'":
                        raise self.fail("UNSUPPORTED_CONSTRUCT", "Une chaîne à l'intérieur d'une interpolation #{…} n'est pas prise en charge.")
                    depth += (c == "{") - (c == "}")
                    self.advance()
                inner = _Lexer(self.src[start:self.i - 1], line, col, nested=True)
                inner.run()
                if not inner.tokens:
                    raise self.fail("PARSE_ERROR", "Interpolation #{} vide.")
                parts.append(inner.tokens)
                continue
            text.append(self.advance())
        if text or not parts:
            parts.append("".join(text))
        return parts

    def escape(self) -> str:
        self.advance()
        char = self.src[self.i:self.i + 1]
        if char in _ESCAPES and not (char == "0" and self.src[self.i + 1:self.i + 2].isdigit()):
            self.advance()
            return _ESCAPES[char]
        if char == "u":
            match = re.match(r"u(?:\{([0-9a-fA-F]{1,6})\}|([0-9a-fA-F]{4}))", self.src[self.i:])
            if not match:
                raise self.fail("PARSE_ERROR", "Échappement \\u invalide.")
            self.advance(len(match[0]))
            return chr(int(match[1] or match[2], 16))
        if char == "x":
            match = re.match(r"x([0-9a-fA-F]{1,2})", self.src[self.i:])
            if not match or int(match[1], 16) > 127:
                raise self.fail("UNSUPPORTED_CONSTRUCT", "Échappement \\x hors de l'ASCII : non pris en charge.")
            self.advance(len(match[0]))
            return chr(int(match[1], 16))
        if char.isdigit() or char in ("c", "C", "M"):
            raise self.fail("UNSUPPORTED_CONSTRUCT", f"Échappement \\{char} non pris en charge.")
        if char == "\n":
            self.advance()
            return ""
        return self.advance()

    def percent(self, space: bool) -> None:
        line, col = self.line, self.col
        kind = self.src[self.i + 1]
        if kind not in "wq" and kind not in "[({<|!/":
            raise self.fail("UNSUPPORTED_CONSTRUCT", f"Le littéral %{kind} n'est pas pris en charge.")
        self.advance(2 if kind in "wWiIqQ" else 1)
        opening = self.advance()
        close = {"[": "]", "(": ")", "{": "}", "<": ">"}.get(opening, opening)
        if kind != "w":
            raise self.fail("UNSUPPORTED_CONSTRUCT", "Seul le littéral %w[…] (tableau de mots) est pris en charge.")
        end = self.src.find(close, self.i)
        if end < 0 or "\\" in self.src[self.i:end]:
            raise self.fail("PARSE_ERROR", "Littéral %w non terminé ou avec échappement.")
        words = self.advance(end - self.i).split()
        self.advance()
        self.add("words", " ".join(words), line, col, space, list(words))

    def symbol(self, space: bool) -> None:
        raise self.fail("SYMBOL_UNSUPPORTED", "Les symboles (:nom) ne sont pas pris en charge : utilisez une chaîne.")
