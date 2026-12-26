"""Tokens of a C# file, as the tokens of the Java front end (languages/java/source/lexer.py), which the C# parser extends.

Integer literals are written in decimal, their C# type made explicit (an unsuffixed literal too large for an int is a
long, or a uint that the subset refuses), so that the Java lowering reads them as Java literals of the same value.
An interpolated string is one token ("interp") holding its body; the parser reads its holes.
"""

from __future__ import annotations

import re

from languages.java.source.lexer import LexError, Token

KEYWORDS = frozenset({
    "abstract", "as", "base", "bool", "break", "byte", "case", "catch", "char", "checked", "class", "const", "continue",
    "decimal", "default", "delegate", "do", "double", "else", "enum", "event", "explicit", "extern", "false", "finally",
    "fixed", "float", "for", "foreach", "goto", "if", "implicit", "in", "int", "interface", "internal", "is", "lock",
    "long", "namespace", "new", "null", "object", "operator", "out", "override", "params", "private", "protected",
    "public", "readonly", "ref", "return", "sbyte", "sealed", "short", "sizeof", "stackalloc", "static", "string",
    "struct", "switch", "this", "throw", "true", "try", "typeof", "uint", "ulong", "unchecked", "unsafe", "ushort",
    "using", "virtual", "void", "volatile", "while",
})
_PUNCTUATORS = (
    ">>>=", "<<=", ">>=", "??=", "...", "->", "::", "??", "?.", "?[", "=>", "++", "--", "&&", "||", "==", "!=", "<=",
    ">=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<", "..", "(", ")", "{", "}", "[", "]", ";", ",", ".", "=",
    ">", "<", "!", "~", "?", ":", "+", "-", "*", "/", "&", "|", "^", "%", "@", "#",
)
_INTEGER = re.compile(r"0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d[\d_]*")
_REAL = re.compile(r"(?:\d[\d_]*)?\.\d[\d_]*(?:[eE][+-]?\d[\d_]*)?|\d[\d_]*[eE][+-]?\d[\d_]*")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ESCAPES = {"'": "'", '"': '"', "\\": "\\", "0": "\0", "a": "\a", "b": "\b", "e": "\x1b", "f": "\f", "n": "\n",
            "r": "\r", "t": "\t", "v": "\v"}
# Preprocessor lines that change nothing in the program; the others (#if, #define...) are refused.
_HARMLESS_DIRECTIVES = ("region", "endregion", "pragma", "nullable")
INT_MAX = 2**31 - 1
LONG_MAX = 2**63 - 1


def unescape(body: str, line: int, col: int) -> str:
    """The characters of a regular C# literal: \\x (1 to 4 digits), \\u, \\U and the simple escapes."""
    out: list[str] = []
    i = 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if nxt in _ESCAPES and nxt:
            out.append(_ESCAPES[nxt])
            i += 2
        elif nxt == "x":
            match = re.match(r"[0-9a-fA-F]{1,4}", body[i + 2:])
            if not match:
                raise LexError("Séquence \\x invalide.", line, col)
            out.append(chr(int(match.group(0), 16)))
            i += 2 + len(match.group(0))
        elif nxt in ("u", "U"):
            size = 4 if nxt == "u" else 8
            digits = body[i + 2:i + 2 + size]
            if not re.fullmatch(rf"[0-9a-fA-F]{{{size}}}", digits):
                raise LexError(f"Séquence \\{nxt} invalide.", line, col)
            value = int(digits, 16)
            if value > 0x10FFFF:
                raise LexError(f"Séquence \\{nxt} hors de l'Unicode.", line, col)
            if value > 0xFFFF:  # two UTF-16 units, as C# stores them
                value -= 0x10000
                out.append(chr(0xD800 + (value >> 10)) + chr(0xDC00 + (value & 0x3FF)))
            else:
                out.append(chr(value))
            i += 2 + size
        else:
            raise LexError(f"Séquence d'échappement \\{nxt} inconnue.", line, col)
    return "".join(out)


def _utf16(text: str) -> str:
    """A character outside the BMP is two UTF-16 units in C# and Java: the literal keeps them apart."""
    return "".join(chr(0xD800 + ((ord(c) - 0x10000) >> 10)) + chr(0xDC00 + ((ord(c) - 0x10000) & 0x3FF))
                   if ord(c) > 0xFFFF else c for c in text)


def _integer(text: str, line: int, col: int) -> Token:
    """An integer literal of C#: its type follows its value and its suffix (C# 12 specification, 6.4.5.3)."""
    digits = text.replace("_", "")
    suffix = ""
    while digits and digits[-1] in "uUlL":
        suffix = digits[-1].lower() + suffix
        digits = digits[:-1]
    if "u" in suffix:
        raise LexError("Les entiers non signés (suffixe u) ne sont pas pris en charge.", line, col)
    lower = digits.lower()
    radix = 16 if lower.startswith("0x") else 2 if lower.startswith("0b") else 10
    value = int(lower[2:] if radix != 10 else lower, radix)
    if suffix == "l":
        limit = LONG_MAX + (1 if radix == 10 else 0)  # 9223372036854775808 only after a minus sign
        if value > limit:
            raise LexError(f"Littéral trop grand pour un long : {text} (ulong n'est pas pris en charge).", line, col)
        return Token("long", str(value), line, col)
    if value <= INT_MAX + (1 if radix == 10 else 0):  # 2147483648: an int only after a minus sign (checked later)
        return Token("int", str(value), line, col)
    if value <= 2**32 - 1:
        raise LexError(f"Le littéral {text} est un uint en C#, type non pris en charge.", line, col)
    if value <= LONG_MAX + (1 if radix == 10 else 0):
        return Token("long", str(value), line, col)
    raise LexError(f"Le littéral {text} est un ulong en C#, type non pris en charge.", line, col)


def _real(text: str, suffix: str, line: int, col: int) -> Token:
    digits = text.replace("_", "")
    if suffix in ("m", "M"):
        raise LexError("Le type decimal (suffixe m) n'est pas pris en charge.", line, col)
    kind = "float" if suffix in ("f", "F") else "double"
    return Token(kind, digits, line, col)


def _interpolated(source: str, start: int, verbatim: bool, line: int, col: int) -> tuple[str, int, int]:
    """The body of $"..." or $@"...", up to its closing quote: (body, end, lines crossed). Holes may hold strings."""
    i = start
    depth = 0
    n = len(source)
    crossed = 0
    while i < n:
        c = source[i]
        if depth == 0:
            if c == '"':
                if verbatim and source.startswith('""', i):
                    i += 2
                    continue
                return source[start:i], i + 1, crossed
            if c == "\\" and not verbatim:
                i += 2
                continue
            if c in "{}":
                if source.startswith(c * 2, i):
                    i += 2
                    continue
                if c == "{":
                    depth = 1
                i += 1
                continue
            if c == "\n":
                if not verbatim:
                    raise LexError("Chaîne interpolée non terminée.", line, col)
                crossed += 1
            i += 1
            continue
        # inside a hole: braces nest, strings and characters are skipped whole
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c in "\"'":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n":
                    raise LexError("Littéral non terminé dans une chaîne interpolée.", line, col)
                j += 2 if source[j] == "\\" else 1
            i = j
        elif c == "@" and source.startswith('@"', i) or c == "$" and source.startswith('$"', i):
            raise LexError("Les chaînes imbriquées dans une interpolation ne sont prises en charge que sous leur forme "
                           "simple (\"...\").", line, col)
        elif c == "\n":
            crossed += 1
        i += 1
    raise LexError("Chaîne interpolée non terminée.", line, col)


def tokenize(source: str) -> tuple[list[Token], list[tuple[int, str]]]:
    """Return (tokens, comments with their line)."""
    tokens: list[Token] = []
    comments: list[tuple[int, str]] = []
    i, line, start_of_line = 0, 1, 0
    n = len(source)
    if source.startswith("\ufeff"):
        i = 1
    at_line_start = True
    while i < n:
        c = source[i]
        if c == "\n":
            i += 1
            line += 1
            start_of_line = i
            at_line_start = True
            continue
        if c in " \t\r\f\v":
            i += 1
            continue
        col = i - start_of_line + 1
        if c == "#" and at_line_start:
            end = source.find("\n", i)
            end = n if end < 0 else end
            word = re.match(r"#\s*([a-z]*)", source[i:end])
            name = word.group(1) if word else ""
            if name not in _HARMLESS_DIRECTIVES:
                raise LexError(f"La directive #{name} du préprocesseur n'est pas prise en charge.", line, col)
            i = end
            continue
        at_line_start = False
        if source.startswith("//", i):
            end = source.find("\n", i)
            end = n if end < 0 else end
            comments.append((line, source[i + 2:end].lstrip("/").strip()))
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
        if source.startswith('"""', i) or source.startswith('$"""', i) or source.startswith('$$', i):
            raise LexError("Les chaînes brutes (\"\"\") ne sont pas prises en charge.", line, col)
        if source.startswith(('$@"', '@$"', '$"'), i):
            verbatim = source[i + 1] == "@" or source[i] == "@"
            start = i + (3 if verbatim else 2)
            body, end, crossed = _interpolated(source, start, verbatim, line, col)
            tokens.append(Token("vinterp" if verbatim else "interp", body, line, col))
            line += crossed
            if crossed:
                start_of_line = source.rfind("\n", 0, end) + 1
            i = end
            continue
        if source.startswith('@"', i):
            j = i + 2
            parts: list[str] = []
            while True:
                end = source.find('"', j)
                if end < 0:
                    raise LexError("Chaîne @\"...\" non terminée.", line, col)
                parts.append(source[j:end])
                if source.startswith('""', end):
                    parts.append('"')
                    j = end + 2
                    continue
                break
            text = "".join(parts)
            tokens.append(Token("string", _utf16(text), line, col))
            crossed = source.count("\n", i, end)
            line += crossed
            if crossed:
                start_of_line = source.rfind("\n", 0, end) + 1
            i = end + 1
            continue
        if c == "@" and i + 1 < n and (source[i + 1].isalpha() or source[i + 1] == "_"):
            match = _IDENT.match(source, i + 1)
            assert match
            tokens.append(Token("ident", match.group(0), line, col))  # @class: the name class
            i = match.end()
            continue
        if c.isalpha() or c == "_":
            ident = _IDENT.match(source, i)
            if not ident or (ident.end() < n and ord(source[ident.end()]) > 127 and source[ident.end()].isalnum()):
                raise LexError("Les identifiants non ASCII ne sont pas pris en charge.", line, col)
            name = ident.group(0)
            tokens.append(Token("keyword" if name in KEYWORDS else "ident", name, line, col))
            i = ident.end()
            continue
        if ord(c) > 127 and c.isidentifier():
            raise LexError("Les identifiants non ASCII ne sont pas pris en charge.", line, col)
        if c.isdigit() or c == "." and i + 1 < n and source[i + 1].isdigit():
            real = _REAL.match(source, i)
            integer = _INTEGER.match(source, i)
            if real and (not integer or real.end() > integer.end()) and not (integer and integer.group(0)[:2].lower() in ("0x", "0b")):
                end = real.end()
                suffix = source[end] if end < n and source[end] in "fFdDmM" else ""
                token = _real(real.group(0), suffix, line, col)
                end += len(suffix)
            else:
                assert integer
                end = integer.end()
                text = integer.group(0)
                if end < n and source[end] in "fFdDmM" and text[:2].lower() not in ("0x", "0b"):
                    suffix = source[end]
                    token = _real(text, suffix, line, col)
                    end += 1
                else:
                    while end < n and source[end] in "uUlL" and end - integer.end() < 2:
                        end += 1
                    token = _integer(source[i:end], line, col)
            if end < n and (source[end].isalnum() or source[end] == "_"):
                raise LexError(f"Littéral numérique invalide : {source[i:end + 1]}.", line, col)
            tokens.append(token)
            i = end
            continue
        if c in "\"'":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n":
                    raise LexError("Littéral non terminé.", line, col)
                j += 2 if source[j] == "\\" else 1
            if j >= n:
                raise LexError("Littéral non terminé.", line, col)
            body = unescape(source[i + 1:j], line, col)
            if c == "'":
                if len(body) != 1:
                    raise LexError("Un littéral caractère contient un seul caractère (UTF-16).", line, col)
                tokens.append(Token("char", body, line, col))
            else:
                tokens.append(Token("string", _utf16(body), line, col))
            i = j + 1
            continue
        if c == ">":
            # `>`, `>=`, `>>=`, `>>>=` and single `>` tokens marked `joined`: a generic type closes with `>>`.
            if source.startswith((">>>=", ">>="), i):
                op = ">>>=" if source.startswith(">>>=", i) else ">>="
                tokens.append(Token("op", op, line, col))
                i += len(op)
                continue
            if source.startswith(">=", i):
                tokens.append(Token("op", ">=", line, col))
                i += 2
                continue
            joined = bool(tokens) and tokens[-1].value == ">" and tokens[-1].line == line and tokens[-1].col == col - 1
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
