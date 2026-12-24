"""Tokens of a Java file (Java 21), for the subset translated to Kotlin.

Unicode escapes (\\uXXXX) are read inside character and string literals only: elsewhere they
would change the program before it is parsed, and are refused. Text blocks are refused.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

KEYWORDS = frozenset({
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class", "const", "continue", "default",
    "do", "double", "else", "enum", "extends", "final", "finally", "float", "for", "goto", "if", "implements", "import",
    "instanceof", "int", "interface", "long", "native", "new", "package", "private", "protected", "public", "return",
    "short", "static", "strictfp", "super", "switch", "synchronized", "this", "throw", "throws", "transient", "try",
    "void", "volatile", "while", "true", "false", "null",
})
_PUNCTUATORS = (
    ">>>=", "<<=", ">>=", "...", "->", "::", "++", "--", "&&", "||", "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=",
    "%=", "&=", "|=", "^=", "<<", "(", ")", "{", "}", "[", "]", ";", ",", ".", "@", "=", ">", "<", "!", "~", "?", ":",
    "+", "-", "*", "/", "&", "|", "^", "%",
)
# `>>` and `>>>` are read as single `>` tokens marked `joined`: a generic type closes with them (List<List<Integer>>).
_NUMBER = re.compile(
    r"0[xX][0-9a-fA-F_]*(?:\.[0-9a-fA-F_]*)?(?:[pP][+-]?\d+)?[lLfFdD]?"
    r"|0[bB][01_]+[lL]?"
    r"|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?[lLfFdD]?"
)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class Token:
    kind: str  # ident | keyword | int | long | float | double | char | string | op | eof
    value: str
    line: int
    col: int
    joined: bool = False  # an op `>` written right after another `>` (no space): `>>` or `>>>`


class LexError(Exception):
    def __init__(self, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.message, self.line, self.col = message, line, col


_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", "s": " ", '"': '"', "'": "'", "\\": "\\"}


def unescape(body: str, line: int, col: int) -> str:
    """The characters of a literal body, Java escapes applied (octal and \\uXXXX included)."""
    out: list[str] = []
    i = 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if nxt == "u":
            j = i + 1
            while j < len(body) and body[j] == "u":
                j += 1
            digits = body[j:j + 4]
            if not re.fullmatch(r"[0-9a-fA-F]{4}", digits):
                raise LexError("Séquence \\u invalide.", line, col)
            out.append(chr(int(digits, 16)))
            i = j + 4
        elif nxt in "01234567" and nxt:
            limit = 3 if nxt in "0123" else 2
            match = re.match(rf"[0-7]{{1,{limit}}}", body[i + 1:])
            assert match
            out.append(chr(int(match.group(0), 8)))
            i += 1 + len(match.group(0))
        elif nxt in _ESCAPES and nxt:
            out.append(_ESCAPES[nxt])
            i += 2
        else:
            raise LexError(f"Séquence d'échappement \\{nxt} inconnue.", line, col)
    return "".join(out)


def _number_kind(text: str) -> str:
    lower = text.lower()
    if lower.startswith("0x"):
        if "." in lower or "p" in lower:
            return "hexfloat"
        return "long" if lower.endswith("l") else "int"
    if lower.startswith("0b"):
        return "long" if lower.endswith("l") else "int"
    if lower.endswith("l"):
        return "long"
    if lower.endswith("f"):
        return "float"
    if lower.endswith("d") or "." in lower or "e" in lower:
        return "double"
    return "int"


def tokenize(source: str) -> tuple[list[Token], list[tuple[int, str]]]:
    """Return (tokens, comments with their line)."""
    tokens: list[Token] = []
    comments: list[tuple[int, str]] = []
    i, line, start_of_line = 0, 1, 0
    n = len(source)
    if source.startswith("\ufeff"):
        i = 1
    while i < n:
        c = source[i]
        if c == "\n":
            i += 1
            line += 1
            start_of_line = i
            continue
        if c in " \t\r\f":
            i += 1
            continue
        col = i - start_of_line + 1
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
            comments.append((line, source[i + 2:end].strip()))
            i = end
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end < 0:
                raise LexError("Commentaire /* non terminé.", line, col)
            text = source[i + 2:end]
            comments.append((line, text.strip()))
            line += text.count("\n")
            if "\n" in text:
                start_of_line = i + 2 + text.rfind("\n") + 1
            i = end + 2
            continue
        if c == "\\" and source.startswith("\\u", i):
            raise LexError("Les séquences \\u hors des littéraux ne sont pas prises en charge.", line, col)
        if c.isalpha() or c == "_" or c == "$":
            match = _IDENT.match(source, i)
            if c == "$" or (match and source.startswith("$", match.end())):
                raise LexError("Les identifiants contenant '$' ne sont pas pris en charge.", line, col)
            if not match:
                raise LexError(f"Caractère inattendu : {c!r}.", line, col)
            word = match.group(0)
            if not word.isascii():
                raise LexError("Les identifiants non ASCII ne sont pas pris en charge.", line, col)
            tokens.append(Token("keyword" if word in KEYWORDS else "ident", word, line, col))
            i = match.end()
            continue
        if ord(c) > 127 and c.isidentifier():
            raise LexError("Les identifiants non ASCII ne sont pas pris en charge.", line, col)
        if c.isdigit() or c == "." and i + 1 < n and source[i + 1].isdigit():
            match = _NUMBER.match(source, i)
            assert match
            text = match.group(0)
            if match.end() < n and (source[match.end()].isalnum() or source[match.end()] == "_"):
                raise LexError(f"Littéral numérique invalide : {text}{source[match.end()]}.", line, col)
            kind = _number_kind(text)
            if kind == "hexfloat":
                raise LexError("Les littéraux flottants hexadécimaux ne sont pas pris en charge.", line, col)
            tokens.append(Token(kind, text, line, col))
            i = match.end()
            continue
        if source.startswith('"""', i):
            raise LexError("Les blocs de texte (\"\"\") ne sont pas pris en charge.", line, col)
        if c in "\"'":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n":
                    raise LexError("Littéral non terminé.", line, col)
                j += 2 if source[j] == "\\" else 1
            if j >= n:
                raise LexError("Littéral non terminé.", line, col)
            body = unescape(source[i + 1:j], line, col)
            if c == "'" and len(body) != 1:
                raise LexError("Un littéral caractère contient un seul caractère.", line, col)
            tokens.append(Token("string" if c == '"' else "char", body, line, col))
            i = j + 1
            continue
        if c == ">":
            # `>`, `>=`, `>>`, `>>=`, `>>>`, `>>>=`: one `>` at a time, the parser joins them back.
            if source.startswith((">>>=", ">>="), i):
                op = ">>>=" if source.startswith(">>>=", i) else ">>="
                tokens.append(Token("op", op, line, col))
                i += len(op)
                continue
            if source.startswith(">=", i):
                tokens.append(Token("op", ">=", line, col))
                i += 2
                continue
            joined = bool(tokens) and tokens[-1].value == ">" and tokens[-1].line == line \
                and tokens[-1].col == col - 1
            tokens.append(Token("op", ">", line, col, joined))
            i += 1
            continue
        for punct in _PUNCTUATORS:
            if source.startswith(punct, i):
                tokens.append(Token("op", punct, line, col))
                i += len(punct)
                break
        else:
            raise LexError(f"Caractère inattendu : {c!r}.", line, col)
    tokens.append(Token("eof", "", line, max(1, i - start_of_line + 1)))
    return tokens, comments
