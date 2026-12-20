"""Static checks on proposed code, before any tool reads it."""

from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass

from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from languages.python.outline import outline_python
from languages.typescript.outline import outline_typescript

from .privacy import strip_comments

_PYTHON_MODULES = {
    "abc", "bisect", "collections", "contextlib", "copy", "dataclasses", "datetime", "decimal", "enum", "fractions", "functools", "heapq",
    "itertools", "json", "math", "numbers", "operator", "random", "re", "statistics", "string", "textwrap", "time", "typing", "unicodedata", "uuid",
}
_NETWORK = {"urllib", "http"}
_FILES = {"pathlib", "os.path", "io", "csv", "tempfile"}
_NODE_MODULES = {"node:util", "node:path"}
_PYTHON_FORBIDDEN = {
    "eval", "exec", "compile", "__import__", "globals", "locals", "vars", "breakpoint", "input", "getattr", "setattr", "delattr", "memoryview",
    "__builtins__", "__loader__", "__spec__",
}
_PYTHON_ATTRIBUTES = {"__globals__", "__subclasses__", "__bases__", "__mro__", "__builtins__", "__code__", "__closure__", "__loader__", "__dict__",
    "__getattribute__", "__reduce__", "__reduce_ex__", "__import__", "__self__", "__func__", "__module__", "__wrapped__", "__spec__",
    "gi_frame", "cr_frame", "ag_frame", "tb_frame", "f_globals", "f_builtins", "f_locals", "f_back", "builtins", "sys", "os", "subprocess", "codecs", "importlib",
}
_TS_FORBIDDEN = re.compile(r"\b(eval|Function|require|process|globalThis|global|window|document|Deno|Bun|WebAssembly|Worker|Reflect|Proxy|navigator)\b(?!\s*:)")


@dataclass(frozen=True)
class Surface:
    """What the source elements already do: a proposal cannot do more."""

    network: bool
    files: bool

    @classmethod
    def of(cls, source: str) -> Surface:
        return cls(
            network=bool(re.search(r"\b(requests|urllib|http|https|httpx|aiohttp|socket|fetch|axios|XMLHttpRequest|WebSocket)\b", source)),
            files=bool(re.search(r"\b(open\s*\(|pathlib|shutil|fs\b|node:fs)", source)),
        )


def outline_of(language: str, code: str):  # type: ignore[no-untyped-def]
    return (outline_python if language == "python" else outline_typescript)("proposal", code)


def add_exports(language: str, code: str, wanted: set[str]) -> tuple[str, list[str]]:
    """Export the requested elements when only the keyword is missing. Nothing else is ever repaired."""
    if language != "typescript":
        return code, []
    lines, added = code.split("\n"), []
    for element in split_elements(language, code, outline_of(language, code)):
        first = lines[element.start - 1]
        if element.name in wanted and not element.exported and re.match(r"(async |abstract )?(function|class|const|interface|type|enum)\b", first):
            lines[element.start - 1] = f"export {first}"
            added.append(element.name)
    return "\n".join(lines), added


def check_references(language: str, code: str, answer: dict, expected: dict[str, str], taken: set[str]) -> list[str]:
    """The proposal covers the requested elements, all of them, and redefines nothing else."""
    problems = []
    named = set(answer["source_elements"])
    if unknown := named - set(expected):
        problems.append(f"Éléments source inconnus : {', '.join(sorted(unknown))}.")
    wanted = {name: kind for name, kind in expected.items() if kind != "import"}
    if absent := set(wanted) - named:
        problems.append(f"Éléments source non traités : {', '.join(sorted(absent))}.")
    defined = {s.name: s for s in outline_of(language, code).symbols}
    for name, kind in wanted.items():
        symbol = defined.get(name)
        if symbol is None:
            if kind not in ("interface", "type") or language == "typescript":
                problems.append(f"« {name} » n'est pas défini dans le code proposé.")
        elif kind == "function" and symbol.kind not in ("function", "constant"):
            problems.append(f"« {name} » devait rester une fonction.")
        elif language == "typescript" and not symbol.exported:
            problems.append(f"« {name} » doit être exporté.")
    if clash := taken & set(defined):
        problems.append(f"Le code proposé redéfinit des éléments déjà traduits : {', '.join(sorted(clash))}.")
    return problems


def reassigned(language: str, code: str, variables: set[str]) -> set[str]:
    """Module variables that the proposed functions change."""
    if language == "python":
        try:
            return {n for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Global) for n in node.names} & variables
        except (SyntaxError, ValueError, RecursionError):
            return set()
    bare = _without_strings(strip_comments(language, code))
    operator = r"(?:[-+*/%&|^]|\*\*|<<|>>>?|&&|\|\||\?\?)?=(?![=>])|\+\+|--"
    return {n for n in variables if re.search(rf"(?<![\w$.]){re.escape(n)}\s*(?:{operator})|(?:\+\+|--)\s*{re.escape(n)}(?![\w$])", bare)}


def check_dependencies(language: str, code: str, answer: dict, module: str, targets: set[str], surface: Surface) -> list[str]:
    """Only the project itself and a short list of standard modules. Nothing is ever installed."""
    allowed = set(_PYTHON_MODULES if language == "python" else _NODE_MODULES)
    if surface.network and language == "python":
        allowed |= _NETWORK
    if surface.files:
        allowed |= _FILES if language == "python" else {"node:fs"}
    problems = [
        f"Dépendance non autorisée : {name}. Elle n'est pas installée ; le choix d'une bibliothèque vous revient."
        for name in answer["dependencies"] if name not in allowed and name.split(".")[0] not in allowed | sys.stdlib_module_names
    ]
    resolver = ModuleResolver(language, targets)
    for item in outline_of(language, code).imports:
        if item.specifier == "__future__":
            problems.append("Les imports « __future__ » ne peuvent pas être ajoutés par une proposition.")
        elif item.specifier in allowed or language == "python" and not item.level and item.specifier.split(".")[0] in allowed:
            continue
        elif resolver.resolve(module, item.specifier, item.level).status != "internal":
            problems.append(f"Import non autorisé : {item.display}.")
    return list(dict.fromkeys(problems))


def check_safety(language: str, code: str, surface: Surface) -> list[str]:
    if "\0" in code or re.search(r"[\u202a-\u202e\u2066-\u2069\u200b\ufeff]", code):
        return ["Caractères invisibles ou de contrôle dans le code proposé."]
    return _python_safety(code, surface) if language == "python" else _typescript_safety(code, surface)


def _python_safety(code: str, surface: Surface) -> list[str]:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return []  # reported by the syntax check
    problems = []
    allowed = (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign)
    for node in tree.body:
        constant = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        if not isinstance(node, allowed) and not constant and type(node).__name__ != "TypeAlias":
            problems.append(f"Ligne {node.lineno} : code exécuté dès l'import du module.")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and (node.id in _PYTHON_FORBIDDEN or node.id == "open" and not surface.files):
            problems.append(f"Ligne {node.lineno} : « {node.id} » interdit.")
        elif isinstance(node, ast.Attribute) and node.attr in _PYTHON_ATTRIBUTES:
            problems.append(f"Ligne {node.lineno} : accès interdit à « {node.attr} ».")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r"\{[^{}]*__", node.value):
            problems.append(f"Ligne {node.lineno} : format de texte qui lit un attribut interne.")
        elif isinstance(node, ast.ClassDef) and any(isinstance(b, ast.Expr) and not isinstance(b.value, ast.Constant) for b in node.body):
            problems.append(f"Ligne {node.lineno} : code exécuté dès l'import du module.")
    return list(dict.fromkeys(problems))


def _typescript_safety(code: str, surface: Surface) -> list[str]:
    problems = []
    if re.search(r"@ts-(ignore|nocheck|expect-error)", code):
        problems.append("Une directive @ts- désactive la vérification des types.")
    bare = _without_strings(strip_comments("typescript", code))
    problems += [f"« {m[1]} » interdit." for m in _TS_FORBIDDEN.finditer(bare)]
    if re.search(r"\bimport\s*\(", bare):
        problems.append("Import dynamique interdit.")
    if re.search(r"\.\s*(constructor|prototype|__proto__|caller|callee)\b|\bimport\s*\.\s*meta\b", bare):
        problems.append("Accès interdit aux constructeurs, aux prototypes ou au module lui-même.")
    if re.search(r"\[\s*(['\"`])(constructor|prototype|__proto__)\1|\[\s*(\"[^\"\n]*\"|'[^'\n]*'|`[^`\n]*`)\s*\+", strip_comments("typescript", code)):
        problems.append("Accès détourné à une propriété.")
    if re.search(r"\\u", bare.replace('""', "")) and not re.search(r"/[^/\n]*\\u[^/\n]*/|`[^`]*\\u[^`]*`", bare):
        problems.append("Nom écrit avec un échappement Unicode.")
    if not surface.network and re.search(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource)\b", bare):
        problems.append("Accès réseau absent de la source.")
    for element in split_elements("typescript", code, outline_typescript("proposal", code)):
        if element.kind == "code":
            problems.append(f"Ligne {element.start} : code exécuté dès l'import du module.")
    return list(dict.fromkeys(problems))


def _without_strings(code: str) -> str:
    # Template literals stay: their ${...} parts are code.
    return re.sub(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", '""', code)


def weak_points(language: str, code: str) -> list[str]:
    """Not refused, but shown: the type checker learns nothing from these."""
    found = []
    if re.search(r"not.{0,3}implemented|placeholder|\bTODO\b|\bstub\b", code, re.I):
        found.append("Le code proposé ressemble à une version factice ou inachevée.")
    if language == "typescript" and re.search(r"\bany\b", _without_strings(strip_comments(language, code))):
        found.append("Le code proposé utilise « any » : les types de ces valeurs ne sont pas vérifiés.")
    if language == "python" and re.search(r"\bexcept\s*(Exception\s*)?:", code):
        found.append("Le code proposé intercepte toutes les exceptions.")
    return found
