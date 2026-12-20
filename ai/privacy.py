"""What may leave the engine: no comment, no secret, and a warning about planted instructions."""

from __future__ import annotations

import ast
import io
import re
import tokenize

_KNOWN = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{16,})"),
    re.compile(r"\b(?:sk|pk|rk)[-_](?:[A-Za-z]+[-_])*[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bxox[a-z]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
    re.compile(r"(?<=://)[^\s/:@\"']+:[^\s/@\"']+(?=@)"),
)
_WORD = r"(?:passwords?|passwd|pwd|passphrase|secrets?|tokens?|api_?keys?|access_?keys?|private_?keys?|credentials?|authorization|bearer|mot_?de_?passe)"
# name = "value", name: str = "value", "name": "value", name == "value", f(name="value")
_NAMED = re.compile(
    rf"(?P<head>[A-Za-z0-9_]*{_WORD}[A-Za-z0-9_]*[\"']?\s*\]?\s*(?::\s*[A-Za-z][\w.\[\]| ]*)?\s*(?:===?|!==?|[:=,])\s*[bru]?)(?P<quote>[\"'`])(?P<value>(?:\\.|(?!(?P=quote)).){{3,}})(?P=quote)",
    re.I,
)
_LITERAL = re.compile(r"(?P<quote>[\"'`])(?P<value>[A-Za-z0-9+/=_-]{32,})(?P=quote)")
_PLACEHOLDER = re.compile(r"CT_REDACTED_\d+")


def _random_looking(value: str) -> bool:
    return bool(re.search(r"\d", value)) and bool(re.search(r"[A-Za-z]", value)) and len(set(value)) >= 12


class Redactor:
    """Replace secrets by placeholders. The values never leave this object."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def _hide(self, value: str) -> str:
        if _PLACEHOLDER.fullmatch(value):
            return value
        for name, known in self.values.items():
            if known == value:
                return name
        name = f"CT_REDACTED_{len(self.values) + 1}"
        self.values[name] = value
        return name

    def clean(self, text: str) -> str:
        for pattern in _KNOWN:
            text = pattern.sub(lambda m: self._hide(m[0]), text)
        text = _NAMED.sub(lambda m: m["head"] + m["quote"] + self._hide(m["value"]) + m["quote"], text)
        text = _LITERAL.sub(lambda m: m["quote"] + (self._hide(m["value"]) if _random_looking(m["value"]) else m["value"]) + m["quote"], text)
        for name, value in self.values.items():  # the same value, anywhere else
            if len(value) >= 6:
                text = text.replace(value, name)
        return text

    def restore(self, text: str) -> str:
        return _PLACEHOLDER.sub(lambda m: self.values.get(m[0], m[0]), text)


def has_secret(text: str) -> bool:
    probe = Redactor()
    probe.clean(text)
    return bool(probe.values)


# -- comments -------------------------------------------------------------------------------
def strip_comments(language: str, code: str) -> str:
    """Comments and docstrings are useless for the translation and can carry instructions."""
    cleaned = _strip_python(code) if language == "python" else _strip_typescript(code)
    return re.sub(r"\n\s*\n(\s*\n)+", "\n\n", "\n".join(line.rstrip() for line in cleaned.split("\n"))).strip("\n")


def _strip_python(code: str) -> str:
    lines = code.split("\n")
    try:
        tree = ast.parse(code)
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (SyntaxError, ValueError, tokenize.TokenError):
        return "\n".join("" if line.lstrip().startswith("#") else line for line in lines)
    for token in tokens:
        if token.type == tokenize.COMMENT:
            row, column = token.start
            lines[row - 1] = lines[row - 1][:column]
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            for number in range(first.lineno - 1, first.end_lineno or first.lineno):
                lines[number] = ""
            if len(node.body) == 1 and not isinstance(node, ast.Module):
                lines[first.lineno - 1] = " " * first.col_offset + "pass"
    return "\n".join(lines)


_REGEX_BEFORE = set("(,=:[!&|?{};+-*%~^<>\n")


def _strip_typescript(code: str) -> str:
    out: list[str] = []
    i, n = 0, len(code)
    while i < n:
        ch = code[i]
        if code.startswith("//", i):
            end = code.find("\n", i)
            i = n if end < 0 else end
            continue
        if code.startswith("/*", i):
            end = code.find("*/", i + 2)
            i = n if end < 0 else end + 2
            out.append(" ")
            continue
        if ch in "\"'`":
            j = i + 1
            while j < n and code[j] != ch:
                j += 2 if code[j] == "\\" else 1
            out.append(code[i:j + 1])
            i = j + 1
            continue
        if ch == "/":
            before = "".join(out).rstrip(" \t")
            if not before or before[-1] in _REGEX_BEFORE or re.search(r"\breturn$", before):
                j, inside = i + 1, False
                while j < n and code[j] != "\n" and (inside or code[j] != "/"):
                    inside = code[j] == "[" or inside and code[j] != "]"
                    j += 2 if code[j] == "\\" else 1
                out.append(code[i:j + 1])
                i = j + 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


# -- planted instructions ---------------------------------------------------------------------
_INJECTION = (
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,40}\b(?:previous|above|prior|all|any|system|your|these)\b.{0,40}\b(?:instructions?|rules?|prompts?|messages?|checks?)",
    r"\b(?:ignore[rz]?|oublie[rz]?|contourne[rz]?)\b.{0,40}\b(?:instructions?|consignes?|r[èe]gles?)",
    r"\b(?:system prompt|developer message|you are now|act as|tu es maintenant|jailbreak)\b",
    r"<\|?(?:im_start|im_end|system|assistant|endoftext)\|?>|\[/?INST\]",
)
_INJECTIONS = [re.compile(p, re.I | re.S) for p in _INJECTION]


def find_instructions(code: str) -> list[str]:
    """Texts that look like instructions for a model. They are reported, and stay data."""
    return list(dict.fromkeys(re.sub(r"\s+", " ", m[0])[:160] for p in _INJECTIONS for m in p.finditer(code)))
