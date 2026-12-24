"""Names in Kotlin: hard keywords are written between backticks."""

from __future__ import annotations

HARD_KEYWORDS = frozenset({
    "as", "break", "class", "continue", "do", "else", "false", "for", "fun", "if", "in", "interface", "is", "null",
    "object", "package", "return", "super", "this", "throw", "true", "try", "typealias", "typeof", "val", "var", "when",
    "while",
})


def kotlin_name(name: str) -> str:
    return f"`{name}`" if name in HARD_KEYWORDS else name
