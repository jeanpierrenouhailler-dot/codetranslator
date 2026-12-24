"""Tokens of the PHP subset (PHP 8.4).

A file starts with `<?php`; text outside the PHP tags (inline HTML) is refused. A double-quoted string
is cut into its parts here: literal text and the variables it interpolates ($x, $a[0], $a[key], {$expr}),
which the parser reads again as expressions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

_IDENT_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
_IDENT = _IDENT_START + "0123456789"
# Longest first.
_OPERATORS = (
    "<<=", ">>=", "**=", "...", "<=>", "===", "!==", "??=", "?->",
    "**", "++", "--", "->", "=>", "::", "==", "!=", "<>", "<=", ">=", "&&", "||", "??", "+=", "-=", "*=", "/=", ".=", "%=",
    "&=", "|=", "^=", "<<", ">>",
    "+", "-", "*", "/", "%", "=", "<", ">", "!", "~", "?", ":", ".", ",", ";", "(", ")", "[", "]", "{", "}", "&", "|", "^", "@",
    "$", "`", "\\",
)
CASTS = {"int": "int", "integer": "int", "float": "float", "double": "float", "string": "string", "bool": "bool", "boolean": "bool",
         "array": "array", "object": "object", "unset": "unset", "binary": "string"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "v": "\v", "e": "\x1b", "f": "\f", "\\": "\\", "$": "$", '"': '"'}


class LexError(Exception):
    def __init__(self, code: str, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col = code, message, line, col


@dataclass
class Token:
    kind: str  # int | float | str | interp | var | ident | op | cast | eof
    value: str
    line: int
    col: int
    # interp: the parts of the string, text (str) or (source of an expression, line, col, simple?)
    parts: list[object] = field(default_factory=list)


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

    def fail(self, code: str, message: str, line: int | None = None, col: int | None = None) -> LexError:
        return LexError(code, message, line or self.line, col or self.col)

    def add(self, kind: str, value: str, line: int, col: int, parts: list[object] | None = None) -> None:
        self.tokens.append(Token(kind, value, line, col, parts or []))

    # -- the file --------------------------------------------------------------------------------
    def run(self) -> tuple[list[Token], list[tuple[int, str]]]:
        start = self.src.find("<?php")
        if start < 0:
            raise self.fail("SYNTAX_ERROR", "Le fichier ne commence pas par la balise <?php.", 1, 1)
        before = self.src[:start]
        if before.startswith("#!") and "\n" in before:  # the CLI skips a first line #!
            before = before.split("\n", 1)[1]
        if before:
            raise self.fail("INLINE_HTML_UNSUPPORTED", "Du texte avant <?php est écrit tel quel par PHP (HTML en ligne) : non pris en charge.", 1, 1)
        self.advance(start + 5)
        if self.peek() not in " \t\n\r\0":
            raise self.fail("SYNTAX_ERROR", "<?php doit être suivi d'un espace ou d'un saut de ligne.")
        while True:
            self.skip_space()
            if self.i >= len(self.src):
                break
            if self.src.startswith("?>", self.i):
                line, col = self.line, self.col
                self.advance(2)
                rest = self.src[self.i:]
                if rest not in ("", "\n", "\r\n"):
                    raise self.fail("INLINE_HTML_UNSUPPORTED", "Du texte après ?> (HTML en ligne) n'est pas pris en charge.", line, col)
                self.add("op", ";", line, col)
                self.i = len(self.src)
                break
            self.token()
        self.add("eof", "", self.line, self.col)
        return self.tokens, self.comments

    def skip_space(self) -> None:
        while self.i < len(self.src):
            char = self.peek()
            if char in " \t\r\n":
                self.advance()
            elif char == "#" and self.peek(1) == "[":
                raise self.fail("ATTRIBUTE_UNSUPPORTED", "Les attributs (#[...]) ne sont pas pris en charge.")
            elif char == "#" or (char == "/" and self.peek(1) == "/"):
                line = self.line
                begin = self.i + (1 if char == "#" else 2)
                while self.i < len(self.src) and self.peek() != "\n" and not self.src.startswith("?>", self.i):
                    self.advance()
                self.comments.append((line, self.src[begin:self.i].strip()))
            elif char == "/" and self.peek(1) == "*":
                line, col = self.line, self.col
                end = self.src.find("*/", self.i + 2)
                if end < 0:
                    raise self.fail("SYNTAX_ERROR", "Commentaire /* non fermé.", line, col)
                body = self.src[self.i + 2:end]
                self.advance(end + 2 - self.i)
                for offset, text in enumerate(body.split("\n")):
                    cleaned = text.strip().lstrip("*").strip()
                    if cleaned or offset:
                        self.comments.append((line + offset, cleaned))
            else:
                return

    def token(self) -> None:
        line, col = self.line, self.col
        char = self.peek()
        if char == "$" and (self.peek(1) in _IDENT_START or ord(self.peek(1)) >= 0x80):
            self.advance()
            self.add("var", self.ident(), line, col)
            return
        if char in _IDENT_START or ord(char) >= 0x80:
            word = self.ident()
            if self.peek() == "\\" and self.peek(1) in _IDENT_START:
                raise self.fail("NAMESPACE_UNSUPPORTED", "Les noms qualifiés (espaces de noms) ne sont pas pris en charge.", line, col)
            self.add("ident", word, line, col)
            return
        if char.isdigit() or (char == "." and self.peek(1).isdigit()):
            self.number(line, col)
            return
        if char == "'":
            self.add("str", self.single_quoted(), line, col)
            return
        if char == '"':
            parts = self.double_quoted()
            if all(isinstance(p, str) for p in parts):
                self.add("str", "".join(p for p in parts if isinstance(p, str)), line, col)
            else:
                self.add("interp", "", line, col, parts)
            return
        if char == "<" and self.src.startswith("<<<", self.i):
            raise self.fail("HEREDOC_UNSUPPORTED", "Les heredocs et nowdocs (<<<) ne sont pas pris en charge.")
        if char == "(":
            cast = self.cast()
            if cast:
                self.add("cast", cast, line, col)
                return
        for op in _OPERATORS:
            if self.src.startswith(op, self.i):
                if op == "`":
                    raise self.fail("UNSUPPORTED_CONSTRUCT", "L'opérateur d'exécution (`...`) n'est pas pris en charge.")
                if op == "\\":
                    if self.peek(1) in _IDENT_START:  # \strlen, \Exception: a name of the global namespace, the only one
                        self.advance()
                        word = self.ident()
                        if self.peek() == "\\":
                            raise self.fail("NAMESPACE_UNSUPPORTED", "Les noms qualifiés (espaces de noms) ne sont pas pris en charge.", line, col)
                        self.add("ident", word, line, col)
                        return
                    raise self.fail("NAMESPACE_UNSUPPORTED", "Les noms qualifiés (\\Nom) ne sont pas pris en charge.")
                self.advance(len(op))
                self.add("op", op, line, col)
                return
        raise self.fail("SYNTAX_ERROR", f"Caractère inattendu : {char!r}.")

    def ident(self) -> str:
        begin = self.i
        while self.peek() in _IDENT or ord(self.peek()) >= 0x80 and self.peek() != "\0":
            self.advance()
        word = self.src[begin:self.i]
        if not word.isascii():
            raise self.fail("SYNTAX_ERROR", f"Nom non ASCII ({word}) : non pris en charge.")
        return word

    def cast(self) -> str | None:
        j = self.i + 1
        while j < len(self.src) and self.src[j] in " \t":
            j += 1
        k = j
        while k < len(self.src) and self.src[k].isalpha():
            k += 1
        word = self.src[j:k].lower()
        m = k
        while m < len(self.src) and self.src[m] in " \t":
            m += 1
        if word in CASTS and m < len(self.src) and self.src[m] == ")":
            self.advance(m + 1 - self.i)
            return CASTS[word]
        return None

    def number(self, line: int, col: int) -> None:
        begin = self.i
        if self.peek() == "0" and self.peek(1) in "xXbBoO":
            base = {"x": 16, "b": 2, "o": 8}[self.peek(1).lower()]
            self.advance(2)
            digits_begin = self.i
            while self.peek().isalnum() or self.peek() == "_":
                self.advance()
            digits = self.src[digits_begin:self.i].replace("_", "")
            try:
                value = int(digits, base)
            except ValueError:
                raise self.fail("SYNTAX_ERROR", f"Nombre invalide : {self.src[begin:self.i]}.", line, col) from None
            self.add_int(value, line, col)
            return
        while self.peek().isdigit() or (self.peek() == "_" and self.peek(1).isdigit()):
            self.advance()
        is_float = False
        if self.peek() == "." and not (self.peek(1) in "." + _IDENT_START or self.peek(1) == "="):
            is_float = True
            self.advance()
            while self.peek().isdigit() or (self.peek() == "_" and self.peek(1).isdigit()):
                self.advance()
        if self.peek() in "eE" and (self.peek(1).isdigit() or self.peek(1) in "+-" and self.peek(2).isdigit()):
            is_float = True
            self.advance(2)
            while self.peek().isdigit():
                self.advance()
        text = self.src[begin:self.i].replace("_", "")
        if self.peek() in _IDENT:
            raise self.fail("SYNTAX_ERROR", f"Nombre invalide : {self.src[begin:self.i + 1]}.", line, col)
        if is_float:
            self.add("float", repr(float(text)), line, col)
        elif len(text) > 1 and text.startswith("0"):  # 0755: octal
            try:
                self.add_int(int(text, 8), line, col)
            except ValueError:
                raise self.fail("SYNTAX_ERROR", f"Nombre octal invalide : {text}.", line, col) from None
        else:
            self.add_int(int(text), line, col)

    def add_int(self, value: int, line: int, col: int) -> None:
        if value > 2 ** 63 - 1:  # PHP reads an integer literal too large as a float
            self.add("float", repr(float(value)), line, col)
        else:
            self.add("int", str(value), line, col)

    def single_quoted(self) -> str:
        line, col = self.line, self.col
        self.advance()
        out: list[str] = []
        while True:
            if self.i >= len(self.src):
                raise self.fail("SYNTAX_ERROR", "Chaîne non fermée.", line, col)
            char = self.advance()
            if char == "'":
                return "".join(out)
            if char == "\\" and self.peek() in "'\\":
                out.append(self.advance())
            else:
                out.append(char)

    def double_quoted(self) -> list[object]:
        line, col = self.line, self.col
        self.advance()
        parts: list[object] = []
        text: list[str] = []

        def flush() -> None:
            if text:
                parts.append("".join(text))
                text.clear()

        while True:
            if self.i >= len(self.src):
                raise self.fail("SYNTAX_ERROR", "Chaîne non fermée.", line, col)
            char = self.peek()
            if char == '"':
                self.advance()
                flush()
                return parts
            if char == "\\":
                text.append(self.escape())
                continue
            if char == "$" and (self.peek(1) in _IDENT_START):
                flush()
                parts.append(self.simple_interpolation())
                continue
            if char == "{" and self.peek(1) == "$":
                flush()
                parts.append(self.complex_interpolation())
                continue
            if char == "$" and self.peek(1) == "{":
                raise self.fail("UNSUPPORTED_CONSTRUCT", "L'interpolation ${...} est obsolète : écrivez {$...}.")
            text.append(self.advance())

    def escape(self) -> str:
        self.advance()
        char = self.peek()
        if char in _ESCAPES:
            self.advance()
            return _ESCAPES[char]
        if char in "01234567":
            digits = ""
            while len(digits) < 3 and self.peek() in "01234567":
                digits += self.advance()
            return chr(int(digits, 8) & 0xFF)
        if char == "x" and self.peek(1) in "0123456789abcdefABCDEF":
            self.advance()
            digits = ""
            while len(digits) < 2 and self.peek() in "0123456789abcdefABCDEF":
                digits += self.advance()
            return chr(int(digits, 16))
        if char == "u" and self.peek(1) == "{":
            self.advance(2)
            digits = ""
            while self.peek() != "}":
                if self.i >= len(self.src):
                    raise self.fail("SYNTAX_ERROR", "Échappement \\u{ non fermé.")
                digits += self.advance()
            self.advance()
            try:
                point = int(digits, 16)
                # The bytes of the character in UTF-8, one character each, as PHP stores them.
                return chr(point).encode("utf-8").decode("latin-1")
            except (ValueError, OverflowError):
                raise self.fail("SYNTAX_ERROR", f"Échappement \\u{{{digits}}} invalide.") from None
        return "\\"

    def simple_interpolation(self) -> tuple[str, int, int, bool]:
        """`$name`, `$name[0]`, `$name[key]`, `$name[$i]` or `$name->prop` inside a string."""
        line, col = self.line, self.col
        begin = self.i
        self.advance()
        self.ident()
        if self.peek() == "[":
            self.advance()
            if self.peek() == "$":
                self.advance()
                self.ident()
            elif self.peek() == "-" and self.peek(1).isdigit() or self.peek().isdigit():
                self.advance()
                while self.peek().isdigit():
                    self.advance()
            elif self.peek() in _IDENT_START:
                key_begin = self.i
                self.ident()
                key = self.src[key_begin:self.i]
                if self.peek() != "]":
                    raise self.fail("SYNTAX_ERROR", "Indice de tableau invalide dans une chaîne.")
                self.advance()
                # $a[key] in a string: the key is the string 'key'.
                return (self.src[begin:key_begin] + "'" + key + "']", line, col, True)
            else:
                raise self.fail("SYNTAX_ERROR", "Indice de tableau invalide dans une chaîne.")
            if self.peek() != "]":
                raise self.fail("SYNTAX_ERROR", "Indice de tableau invalide dans une chaîne.")
            self.advance()
        elif self.peek() == "-" and self.peek(1) == ">" and self.peek(2) in _IDENT_START:
            raise self.fail("OBJECT_UNSUPPORTED", "Les objets ($x->prop) ne sont pas pris en charge.")
        return (self.src[begin:self.i], line, col, True)

    def complex_interpolation(self) -> tuple[str, int, int, bool]:
        """`{$expr}`: the expression up to the matching brace."""
        line, col = self.line, self.col
        self.advance()
        begin = self.i
        depth = 0
        while True:
            if self.i >= len(self.src):
                raise self.fail("SYNTAX_ERROR", "Interpolation {$ non fermée.", line, col)
            char = self.peek()
            if char in "'\"":
                quote = char
                self.advance()
                while self.peek() != quote:
                    if self.i >= len(self.src):
                        raise self.fail("SYNTAX_ERROR", "Chaîne non fermée.", line, col)
                    if self.peek() == "\\":
                        self.advance()
                    self.advance()
                self.advance()
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                if depth == 0:
                    text = self.src[begin:self.i]
                    self.advance()
                    return (text, line, col + 1, False)
                depth -= 1
            self.advance()


def tokenize(src: str) -> tuple[list[Token], list[tuple[int, str]]]:
    """A PHP string is a string of bytes: the source is read as the bytes of its UTF-8, one character each
    ("é" has a length of 2), and the comments are given back as text."""
    tokens, comments = Lexer(src.encode("utf-8", "surrogateescape").decode("latin-1")).run()
    return tokens, [(line, text.encode("latin-1").decode("utf-8", "replace")) for line, text in comments]
