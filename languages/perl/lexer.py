"""Tokens of the Perl subset.

Perl's grammar depends on what came before: `/` divides after a value and starts a pattern
elsewhere, `%` is the modulus after a value and a hash elsewhere, `<` compares or reads a file.
The lexer keeps that one piece of state (does the next token start a term?).
"""

from __future__ import annotations

from dataclasses import dataclass, field

_IDENT_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
_IDENT = _IDENT_START + "0123456789"
_PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">"}
# Longest first.
_OPERATORS = (
    "<<=", ">>=", "**=", "||=", "&&=", "//=", "<=>", "...",
    "=>", "->", "++", "--", "**", "=~", "!~", "==", "!=", "<=", ">=", "&&", "||", "//", "..", "::",
    "+=", "-=", "*=", "/=", ".=", "%=", "x=", "|=", "&=", "^=", "<<", ">>",
    "+", "-", "*", "/", "%", "=", "<", ">", "!", "~", "\\", "?", ":", ".", ",", ";", "(", ")", "[", "]", "{", "}", "&", "|", "^",
)
# After these words a term follows: `/` starts a pattern there.
_TERM_WORDS = {
    "if", "unless", "while", "until", "and", "or", "not", "xor", "return", "split", "grep", "map", "join", "push", "unshift",
    "print", "say", "lt", "gt", "le", "ge", "eq", "ne", "cmp", "x", "when", "die", "warn", "foreach", "for", "elsif", "else",
}


class LexError(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


@dataclass
class Token:
    kind: str  # num | str | interp | words | var | ident | op | regex | subst | eof
    value: str
    line: int
    col: int
    space_before: bool = False
    extra: dict[str, str] = field(default_factory=dict)  # regex: flags; subst: replacement; var: sigil


class Lexer:
    def __init__(self, src: str) -> None:
        self.src = src
        self.i = 0
        self.line = 1
        self.col = 1
        self.tokens: list[Token] = []
        self.comments: list[tuple[int, str]] = []

    # -- characters -----------------------------------------------------------------------------
    def peek(self, offset: int = 0) -> str:
        j = self.i + offset
        return self.src[j] if j < len(self.src) else "\0"  # never in a set of characters, unlike ""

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

    def fail(self, code: str, message: str) -> LexError:
        return LexError(code, message, self.line, self.col)

    def term_expected(self) -> bool:
        """Does the next token start a term (a value), rather than continue one with an operator?"""
        if not self.tokens:
            return True
        last = self.tokens[-1]
        if last.kind in ("num", "str", "interp", "words", "var", "regex", "subst"):
            return False
        if last.kind == "ident":
            return last.value in _TERM_WORDS
        return last.value not in (")", "]", "++", "--")

    # -- tokens ---------------------------------------------------------------------------------
    def tokenize(self) -> list[Token]:
        at_line_start = True
        while True:
            space = False
            while self.i < len(self.src):
                char = self.peek()
                if char == "\n":
                    self.advance()
                    at_line_start = True
                    space = True
                elif char in " \t\r\f":
                    self.advance()
                    space = True
                elif char == "#":
                    start = self.line
                    j = self.src.find("\n", self.i)
                    j = len(self.src) if j < 0 else j
                    text = self.src[self.i + 1:j]
                    if at_line_start or not self.tokens or self.tokens[-1].line != start:
                        self.comments.append((start, text[1:] if text.startswith(" ") else text))
                    self.advance(j - self.i)
                    space = True
                elif char == "=" and at_line_start and self.peek(1).isalpha():
                    self.pod()
                    space = True
                else:
                    break
            if self.i >= len(self.src):
                self.tokens.append(Token("eof", "", self.line, self.col, space))
                return self.tokens
            at_line_start = False
            line, col = self.line, self.col
            token = self.next_token()
            token.line, token.col, token.space_before = line, col, space
            if token.kind == "ident" and token.value in ("__END__", "__DATA__"):
                self.tokens.append(Token("eof", "", line, col, space))
                return self.tokens
            self.tokens.append(token)

    def pod(self) -> None:
        """POD documentation: from a line starting with =word to the line =cut."""
        while self.i < len(self.src):
            j = self.src.find("\n", self.i)
            j = len(self.src) if j < 0 else j + 1
            text = self.src[self.i:j]
            self.advance(j - self.i)
            if text.startswith("=cut"):
                return

    def next_token(self) -> Token:
        char = self.peek()
        term = self.term_expected()
        if char.isdigit() or char == "." and self.peek(1).isdigit() and term:
            return self.number()
        if char in _IDENT_START:
            return self.word(term)
        if char == "'":
            self.advance()
            return Token("str", self.delimited("'", raw=True), 0, 0)
        if char == '"':
            self.advance()
            return Token("interp", self.delimited('"', raw=False), 0, 0)
        if char == "`":
            raise self.fail("UNSUPPORTED_CONSTRUCT", "Les commandes du système (`…`) ne sont pas prises en charge.")
        if char in "$@" or char == "%" and term and (self.peek(1) in _IDENT_START or self.peek(1) in "{$"):
            return self.variable()
        if char == "&" and term and (self.peek(1) in _IDENT_START or self.peek(1) in "{$"):
            raise self.fail("UNSUPPORTED_CONSTRUCT", "L'appel avec & (&nom) n'est pas pris en charge : appelez nom(…).")
        if char == "/" and term:
            self.advance()
            return self.pattern("/", "m")
        if char == "<" and term and self.peek(1) != "<" and self.peek(1) != "=":
            end = self.src.find(">", self.i)
            if end > 0 and all(c in _IDENT + "$" for c in self.src[self.i + 1:end]):
                raise self.fail("UNSUPPORTED_CONSTRUCT", "La lecture d'un fichier ou de l'entrée (<…>) n'est pas prise en charge.")
        if char == "<" and self.peek(1) == "<" and term and (self.peek(2) in "\"'~" + _IDENT_START):
            raise self.fail("HEREDOC_UNSUPPORTED", "Les documents « ici » (<<FIN) ne sont pas encore pris en charge : écrivez une chaîne.")
        for op in _OPERATORS:
            if self.src.startswith(op, self.i):
                if op == "x=" or op == "::":
                    continue
                self.advance(len(op))
                return Token("op", op, 0, 0)
        raise self.fail("PARSE_ERROR", f"Caractère inattendu : {char!r}.")

    def number(self) -> Token:
        start = self.i
        src = self.src
        if self.peek() == "0" and self.peek(1) in "xXbBoO":
            base = {"x": 16, "b": 2, "o": 8}[self.peek(1).lower()]
            self.advance(2)
            digits = "0123456789abcdefABCDEF_" if base == 16 else "01_" if base == 2 else "01234567_"
            while self.peek() and self.peek() in digits:
                self.advance()
            text = src[start + 2:self.i].replace("_", "")
            if not text:
                raise self.fail("PARSE_ERROR", "Nombre incomplet.")
            return Token("num", str(int(text, base)), 0, 0, extra={"kind": "int"})
        while self.peek().isdigit() or self.peek() == "_":
            self.advance()
        is_float = False
        if self.peek() == "." and self.peek(1) != ".":
            if not (self.peek(1).isalpha() or self.peek(1) == "_") or self.peek(1) in "eE":
                is_float = True
                self.advance()
                while self.peek().isdigit() or self.peek() == "_":
                    self.advance()
        if self.peek() in "eE" and (self.peek(1).isdigit() or self.peek(1) in "+-" and self.peek(2).isdigit()):
            is_float = True
            self.advance(2)
            while self.peek().isdigit() or self.peek() == "_":
                self.advance()
        text = src[start:self.i].replace("_", "")
        if not is_float and len(text) > 1 and text.startswith("0"):
            if any(c not in "01234567" for c in text):
                raise self.fail("PARSE_ERROR", f"Chiffre invalide dans le nombre octal {text}.")
            return Token("num", str(int(text, 8)), 0, 0, extra={"kind": "int"})
        if self.peek() in _IDENT_START and not is_float:
            raise self.fail("PARSE_ERROR", f"Nombre mal formé : {text}{self.peek()}.")
        return Token("num", text, 0, 0, extra={"kind": "float" if is_float else "int"})

    def word(self, term: bool) -> Token:
        start = self.i
        while self.peek() and self.peek() in _IDENT or self.peek() == ":" and self.peek(1) == ":" and self.peek(2) in _IDENT_START:
            self.advance(2 if self.peek() == ":" else 1)
        word = self.src[start:self.i]
        quote_like = word in ("q", "qq", "qw", "m", "s", "tr", "y", "qr")
        if quote_like and not (self.peek() == "=" and self.peek(1) == ">") and not (self.tokens and self.tokens[-1].value == "->"):
            j = self.i
            while j < len(self.src) and self.src[j] in " \t":
                j += 1
            opener = self.src[j] if j < len(self.src) else ""
            if opener and not opener.isalnum() and opener not in "_,;)" and not opener.isspace() and not (opener == "=" and word != "s"):
                self.advance(j - self.i + 1)
                if word == "q":
                    return Token("str", self.delimited(opener, raw=True), 0, 0)
                if word == "qq":
                    return Token("interp", self.delimited(opener, raw=False), 0, 0)
                if word == "qw":
                    return Token("words", self.delimited(opener, raw=True), 0, 0)
                if word == "m":
                    return self.pattern(opener, "m")
                if word == "s":
                    return self.pattern(opener, "s")
                if word == "qr":
                    raise self.fail("UNSUPPORTED_CONSTRUCT", "Les motifs compilés (qr//) ne sont pas pris en charge.")
                raise self.fail("UNSUPPORTED_CONSTRUCT", "La translittération (tr/// ou y///) n'est pas prise en charge.")
        if word == "x" and not term and self.peek() == "=" and self.peek(1) not in "=~":
            self.advance()
            return Token("op", "x=", 0, 0)
        if word == "x" and not term:
            return Token("op", "x", 0, 0)
        if word.startswith("x") and not term and word[1:].isdigit():
            raise self.fail("PARSE_ERROR", f"Écrivez « x {word[1:]} » avec une espace : {word} n'est pas pris en charge.")
        return Token("ident", word, 0, 0)

    def delimited(self, opener: str, raw: bool) -> str:
        """The text up to the closing delimiter (nested brackets counted). Escapes are kept for the parser,
        except in single quotes where only \\\\ and the delimiter are escapes."""
        closer = _PAIRS.get(opener, opener)
        depth = 1
        out: list[str] = []
        while True:
            if self.i >= len(self.src):
                raise self.fail("PARSE_ERROR", "Chaîne non terminée.")
            char = self.advance()
            if char == "\\":
                nxt = self.advance()
                if raw:
                    out.append(nxt if nxt in ("\\", opener, closer) else "\\" + nxt)
                else:
                    out.append("\\" + nxt)
                continue
            if char == opener and closer != opener:
                depth += 1
            elif char == closer:
                depth -= 1
                if depth == 0:
                    return "".join(out)
            out.append(char)

    def pattern(self, opener: str, kind: str) -> Token:
        body = self.delimited(opener, raw=False)
        replacement = ""
        if kind == "s":
            if opener in _PAIRS:
                while self.peek() in " \t\n":
                    self.advance()
                second = self.advance()
                replacement = self.delimited(second, raw=False)
            else:
                replacement = self.delimited(opener, raw=False)
        flags = ""
        while self.peek().isalpha():
            flags += self.advance()
        return Token("regex" if kind == "m" else "subst", body, 0, 0,
                     extra={"flags": flags, "replacement": replacement, "single": "1" if opener == "'" else ""})

    def variable(self) -> Token:
        sigil = self.advance()
        if sigil == "$" and self.peek() == "#":
            if self.peek(1) in _IDENT_START:
                self.advance()
                sigil = "$#"
            elif self.peek(1) in "{$":
                raise self.fail("UNSUPPORTED_CONSTRUCT", "Les références ($#{…}, $#$x) ne sont pas prises en charge.")
        char = self.peek()
        if char == "{":
            j = self.src.find("}", self.i)
            name = self.src[self.i + 1:j].strip() if j > 0 else ""
            if name and all(c in _IDENT for c in name) and name[0] in _IDENT_START:
                self.advance(j - self.i + 1)
                return Token("var", name, 0, 0, extra={"sigil": sigil})
            raise self.fail("UNSUPPORTED_CONSTRUCT", "Les déréférencements (${…}, @{…}) ne sont pas pris en charge.")
        if char == "$" and sigil in "$@%":
            raise self.fail("UNSUPPORTED_CONSTRUCT", "Les références ($$x, @$x) ne sont pas prises en charge.")
        if char in _IDENT_START:
            start = self.i
            while self.peek() and self.peek() in _IDENT or self.peek() == ":" and self.peek(1) == ":" and self.peek(2) in _IDENT_START:
                self.advance(2 if self.peek() == ":" else 1)
            return Token("var", self.src[start:self.i], 0, 0, extra={"sigil": sigil})
        if char.isdigit() and sigil == "$":
            start = self.i
            while self.peek().isdigit():
                self.advance()
            return Token("var", self.src[start:self.i], 0, 0, extra={"sigil": sigil})
        if sigil == "$" and char and char in "@!,/\\;&`'+^|0":
            self.advance()
            return Token("var", char, 0, 0, extra={"sigil": sigil})
        if sigil == "$" and char == "^" :
            raise self.fail("UNSUPPORTED_CONSTRUCT", "Les variables spéciales $^X ne sont pas prises en charge.")
        if sigil == "%":
            raise self.fail("PARSE_ERROR", "Hachage mal formé.")
        raise self.fail("PARSE_ERROR", f"Variable mal formée après {sigil}.")


def tokenize(src: str) -> tuple[list[Token], list[tuple[int, str]]]:
    lexer = Lexer(src)
    return lexer.tokenize(), lexer.comments
