"""Perl patterns -> Python's `re`, for the constructions both engines treat the same way.

Both are backtracking engines with the same leftmost-first rule; the differences of the subset are
spelled out here (\\z, \\Z, \\h, \\v, POSIX classes, named groups). A construction Python does not have
(Unicode properties, \\G, recursion, code blocks, interpolated variables) is refused, never approximated.
"""

from __future__ import annotations

import re

_POSIX = {
    "alpha": "a-zA-Z", "digit": "0-9", "alnum": "a-zA-Z0-9", "upper": "A-Z", "lower": "a-z", "space": r" \t\n\r\f\v",
    "xdigit": "0-9a-fA-F", "word": "a-zA-Z0-9_", "punct": r"!-/:-@\[-`{-~", "blank": r" \t", "cntrl": r"\x00-\x1f\x7f",
    "print": r"\x20-\x7e", "graph": r"\x21-\x7e",
}
_FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL, "x": re.VERBOSE}


class RegexRefused(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def convert(pattern: str, flags: str, allowed: str) -> tuple[str, int]:
    """(Python pattern, re flags) for a Perl pattern and its modifiers. `allowed` lists the modifiers the operator accepts."""
    re_flags = re.ASCII  # Perl's \d, \w, \s on the strings of the subset (no `use utf8`): ASCII
    for flag in flags:
        if flag in _FLAGS:
            re_flags |= _FLAGS[flag]
        elif flag in allowed or flag == "o":
            continue
        elif flag == "e":
            raise RegexRefused("s///e (remplacement calculé) n'est pas pris en charge.")
        else:
            raise RegexRefused(f"Le modificateur /{flag} n'est pas pris en charge.")
    out: list[str] = []
    i = 0
    in_class = False
    while i < len(pattern):
        char = pattern[i]
        if char == "\\" and i + 1 < len(pattern):
            nxt = pattern[i + 1]
            if nxt == "z":
                out.append(r"\Z")
            elif nxt == "Z":
                out.append(r"(?=\n?\Z)")
            elif nxt == "h":
                out.append(r"[ \t]" if not in_class else r" \t")
            elif nxt == "v":
                out.append(r"[\n\x0b\f\r]" if not in_class else r"\n\x0b\f\r")
            elif nxt == "x" and i + 2 < len(pattern) and pattern[i + 2] == "{":
                end = pattern.find("}", i)
                code = int(pattern[i + 3:end].strip() or "0", 16)
                out.append(f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}")
                i = end + 1
                continue
            elif nxt == "g" and i + 2 < len(pattern):
                match = re.match(r"\\g(\{?)(\d+)(\}?)", pattern[i:])
                if not match:
                    raise RegexRefused("Les références relatives ou nommées \\g{…} ne sont pas prises en charge.")
                out.append(f"(?:\\{match.group(2)})")
                i += len(match.group(0))
                continue
            elif nxt == "k" and i + 2 < len(pattern) and pattern[i + 2] in "<{'":
                closer = {"<": ">", "{": "}", "'": "'"}[pattern[i + 2]]
                end = pattern.find(closer, i + 3)
                out.append(f"(?P={pattern[i + 3:end]})")
                i = end + 1
                continue
            elif nxt in "pPXRKGNCoQEluLU":
                raise RegexRefused(f"\\{nxt} n'est pas pris en charge dans un motif.")
            else:
                out.append(char + nxt)
            i += 2
            continue
        if in_class:
            if char == "[" and pattern.startswith("[:", i):
                end = pattern.find(":]", i)
                name = pattern[i + 2:end] if end > 0 else ""
                if name.startswith("^") or name not in _POSIX:
                    raise RegexRefused(f"La classe POSIX [:{name}:] n'est pas prise en charge.")
                out.append(_POSIX[name])
                i = end + 2
                continue
            if char == "]":
                in_class = False
            out.append(char)
            i += 1
            continue
        if char == "[":
            in_class = True
            out.append(char)
            i += 1
            if i < len(pattern) and pattern[i] == "^":
                out.append("^")
                i += 1
            if i < len(pattern) and pattern[i] == "]":
                out.append(r"\]")
                i += 1
            continue
        if char in "$@" and i + 1 < len(pattern) and (pattern[i + 1].isalnum() or pattern[i + 1] in "_{:"):
            raise RegexRefused("Les variables dans un motif ne sont pas prises en charge : écrivez le motif littéral.")
        if char == "(" and pattern.startswith("(?", i):
            rest = pattern[i + 2:]
            if rest.startswith("<") and not rest.startswith(("<=", "<!")):
                out.append("(?P<")
                i += 3
                continue
            if rest.startswith("'"):
                end = pattern.find("'", i + 3)
                out.append(f"(?P<{pattern[i + 3:end]}>")
                i = end + 1
                continue
            if rest[:1] in ("{", "?", "|", "^", "&", "R", "P", "(") or rest[:1].isdigit() or rest.startswith(("+", "-")) and rest[1:2].isdigit():
                raise RegexRefused("Cette construction de motif ((?{…}), (?|…), récursion, condition) n'est pas prise en charge.")
        if char == "*" and pattern.startswith("*", i) and i > 0 and pattern[i - 1] == "(":
            raise RegexRefused("Les verbes de contrôle (*…) ne sont pas pris en charge.")
        out.append(char)
        i += 1
    python = "".join(out)
    try:
        re.compile(python, re_flags)
    except re.error as exc:
        raise RegexRefused(f"Motif non traduisible en Python : {exc}.") from exc
    return python, re_flags


def flag_names(re_flags: int) -> list[str]:
    names = []
    for name in ("IGNORECASE", "MULTILINE", "DOTALL", "VERBOSE"):
        if re_flags & getattr(re, name):
            names.append(name)
    return names
