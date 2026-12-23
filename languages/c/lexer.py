"""Tokens of a C file, and its preprocessor lines kept apart.

The preprocessor is not run: its lines are handed to the parser, which accepts the few forms the
subset supports (#include, object-like #define, include guards) and refuses the others.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

KEYWORDS = frozenset({
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern", "float",
    "for", "goto", "if", "inline", "int", "long", "register", "restrict", "return", "short", "signed", "sizeof",
    "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "_Bool", "_Complex",
    "_Generic", "_Noreturn", "_Static_assert", "_Thread_local", "_Alignas", "_Alignof", "_Atomic", "bool", "true", "false",
})
# C++ keywords that are not C keywords; `and`, `or`... are spellings of operators.
CPP_KEYWORDS = frozenset({
    "alignas", "alignof", "asm", "catch", "char16_t", "char32_t", "char8_t", "class", "concept", "consteval", "constexpr",
    "constinit", "const_cast", "co_await", "co_return", "co_yield", "decltype", "delete", "dynamic_cast", "explicit",
    "export", "friend", "mutable", "namespace", "new", "noexcept", "nullptr", "operator", "private", "protected", "public",
    "reinterpret_cast", "requires", "static_assert", "static_cast", "template", "this", "thread_local", "throw", "try",
    "typeid", "typename", "using", "virtual", "wchar_t",
})
CPP_OPERATOR_WORDS = {
    "and": "&&", "or": "||", "not": "!", "not_eq": "!=", "bitand": "&", "bitor": "|", "xor": "^", "compl": "~",
    "and_eq": "&=", "or_eq": "|=", "xor_eq": "^=",
}
_PUNCTUATORS = (
    "<<=", ">>=", "...", "->", "++", "--", "<<", ">>", "<=", ">=", "==", "!=", "&&", "||", "+=", "-=", "*=", "/=", "%=",
    "&=", "|=", "^=", "##", "[", "]", "(", ")", "{", "}", ".", "&", "*", "+", "-", "~", "!", "/", "%", "<", ">", "^", "|",
    "?", ":", ";", "=", ",", "#",
)
_NUMBER = re.compile(
    r"(?:0[xX][0-9a-fA-F]+(?:\.[0-9a-fA-F]*)?(?:[pP][+-]?\d+)?|(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)[a-zA-Z]*"
)
_IDENT = re.compile(r"[A-Za-z_]\w*")


@dataclass(frozen=True)
class Token:
    kind: str  # ident | keyword | number | char | string | op | eof
    value: str
    line: int
    col: int


@dataclass(frozen=True)
class Directive:
    """One preprocessor line: `#name rest`."""

    name: str
    rest: str
    line: int


class LexError(Exception):
    def __init__(self, message: str, line: int, col: int) -> None:
        super().__init__(message)
        self.message, self.line, self.col = message, line, col


def tokenize(source: str, cpp: bool = False) -> tuple[list[Token], list[Directive], list[tuple[int, str]]]:
    """Return (tokens, directives, comments with their line). `cpp`: the words and the `::` of C++."""
    keywords = KEYWORDS | CPP_KEYWORDS if cpp else KEYWORDS
    tokens: list[Token] = []
    directives: list[Directive] = []
    comments: list[tuple[int, str]] = []
    i, line, start_of_line = 0, 1, 0
    at_line_start = True
    n = len(source)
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
        if c == "\\" and source.startswith("\n", i + 1):
            i += 2
            line += 1
            start_of_line = i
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
        if c == "#" and at_line_start:
            # A directive runs to the end of the line; a backslash continues it.
            first = line
            j, text = i + 1, ""
            while j < n and source[j] != "\n":
                if source[j] == "\\" and source.startswith("\n", j + 1):
                    j += 2
                    line += 1
                    text += " "
                    continue
                if source.startswith("//", j):
                    break
                if source.startswith("/*", j):
                    end = source.find("*/", j + 2)
                    if end < 0:
                        raise LexError("Commentaire /* non terminé.", line, col)
                    line += source[j:end].count("\n")
                    j = end + 2
                    text += " "
                    continue
                text += source[j]
                j += 1
            while j < n and source[j] != "\n":
                j += 1
            body = text.strip()
            match = _IDENT.match(body)
            name = match.group(0) if match else ""
            directives.append(Directive(name, body[len(name):].strip(), first))
            i = j
            continue
        at_line_start = False
        if c.isalpha() or c == "_":
            match = _IDENT.match(source, i)
            assert match
            word = match.group(0)
            if word in ("u8", "u", "U", "L") and source.startswith(("\"", "'"), match.end()):
                raise LexError(f"Préfixe de chaîne '{word}' non pris en charge.", line, col)
            if cpp and word in ("R", "u8R", "LR", "uR", "UR") and source.startswith('"', match.end()):
                raise LexError("Les chaînes brutes (R\"...\") ne sont pas prises en charge.", line, col)
            if cpp and word in CPP_OPERATOR_WORDS:
                tokens.append(Token("op", CPP_OPERATOR_WORDS[word], line, col))
                i = match.end()
                continue
            tokens.append(Token("keyword" if word in keywords else "ident", word, line, col))
            i = match.end()
            continue
        if c.isdigit() or c == "." and i + 1 < n and source[i + 1].isdigit():
            match = _NUMBER.match(source, i)
            assert match
            if cpp and source.startswith("'", match.end()) and match.end() + 1 < n and source[match.end() + 1].isalnum():
                raise LexError("Les séparateurs de chiffres (1'000) ne sont pas pris en charge.", line, col)
            tokens.append(Token("number", match.group(0), line, col))
            i = match.end()
            continue
        if c in "\"'":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n":
                    raise LexError("Littéral non terminé.", line, col)
                j += 2 if source[j] == "\\" else 1
            if j >= n:
                raise LexError("Littéral non terminé.", line, col)
            tokens.append(Token("string" if c == '"' else "char", source[i + 1:j], line, col))
            i = j + 1
            continue
        if cpp and source.startswith("::", i):
            tokens.append(Token("op", "::", line, col))
            i += 2
            continue
        for punct in _PUNCTUATORS:
            if source.startswith(punct, i):
                tokens.append(Token("op", punct, line, col))
                i += len(punct)
                break
        else:
            raise LexError(f"Caractère inattendu : {c!r}.", line, col)
    tokens.append(Token("eof", "", line, max(1, i - start_of_line + 1)))
    return tokens, directives, comments


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", "'": "'", '"': '"', "a": "\a", "b": "\b",
            "f": "\f", "v": "\v", "?": "?"}


def unescape(body: str) -> str:
    """The characters of a C literal body. Raises ValueError for escapes the subset refuses."""
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        nxt = body[i + 1] if i + 1 < len(body) else ""
        if nxt == "x":
            match = re.match(r"[0-9a-fA-F]{1,2}", body[i + 2:])
            if not match:
                raise ValueError("séquence \\x sans chiffre")
            out.append(chr(int(match.group(0), 16)))
            i += 2 + len(match.group(0))
        elif nxt in "01234567" and nxt:
            match = re.match(r"[0-7]{1,3}", body[i + 1:])
            assert match
            out.append(chr(int(match.group(0), 8)))
            i += 1 + len(match.group(0))
        elif nxt in _ESCAPES and nxt:
            out.append(_ESCAPES[nxt])
            i += 2
        else:
            raise ValueError(f"séquence d'échappement \\{nxt} inconnue")
    return "".join(out)
