"""JavaScript (ES2022 modules) -> IR: the TypeScript parser without type syntax, plus JSDoc.

JavaScript is TypeScript without types, so the same recursive-descent parser reads it. What
differs is handled by the hooks of `_TSParser`:

- a type annotation (`a: number`) is a syntax error in JavaScript;
- `var` keeps its function scope (recorded as scope "function", generated as `var`);
- `x++` and `x--` stay increments: `x += 1` would concatenate when `x` holds a string;
- JSDoc comments (`/** @param {number} a */`) declare the types of parameters, results and
  declarations, and their description becomes the function's documentation.

Types that JSDoc does not give are inferred afterwards by `languages.javascript.types`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import replace

from engine.analysis import AnalysisResult
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRFunction, IRModule, IRType
from languages.typescript.parser import _ParseFailure, _Token, _TSParser, parse_with

from .types import infer_project, infer_types

PARSER_LABEL = "js-recursive-descent (dialecte JavaScript du parseur TypeScript)"

# Words the TypeScript tokenizer reserves but JavaScript modules accept as names.
_CONTEXTUAL = {"type"}

_PRIMITIVES = {"number": "number", "string": "string", "boolean": "bool"}


class JSDoc:
    """The parts of a JSDoc comment that the translation uses."""

    def __init__(self, raw: str) -> None:
        self.description: list[str] = []
        self.params: dict[str, str] = {}  # name -> type text
        self.returns: str | None = None
        self.type: str | None = None
        self.others: list[str] = []  # tags kept as text
        lines = [re.sub(r"^\s*\*?\s?", "", line).rstrip() for line in raw.removeprefix("*").splitlines()]
        tag: str | None = None
        for line in lines:
            if line.startswith("@"):
                tag = line
                name, _, rest = line.partition(" ")
                kind, rest = _braced(rest.strip())
                if name == "@param" and kind is not None:
                    label, _, text = rest.strip().partition(" ")
                    param = label.strip("[]").split("=", 1)[0]
                    self.params[param] = kind
                    if text.strip():  # the type moves to the signature, the explanation stays
                        self.others.append(f"@param {param} {text.strip().removeprefix('- ')}")
                elif name in ("@returns", "@return") and kind is not None:
                    self.returns = kind
                    if rest.strip():
                        self.others.append(f"@returns {rest.strip()}")
                elif name == "@type" and kind is not None:
                    self.type = kind
                else:
                    self.others.append(line)
            elif tag is None:
                self.description.append(line)
        while self.description and not self.description[-1]:
            self.description.pop()
        while self.description and not self.description[0]:
            self.description.pop(0)


def _braced(text: str) -> tuple[str | None, str]:
    """('number', rest) for '{number} rest'; (None, text) without braces."""
    if not text.startswith("{"):
        return None, text
    depth = 0
    for index, char in enumerate(text):
        depth += (char == "{") - (char == "}")
        if depth == 0:
            return text[1:index].strip(), text[index + 1 :]
    return None, text


class _JSParser(_TSParser):
    language = "javascript"

    def __init__(self, file_path: str, tokens: list[_Token], blocks: list[tuple[int, int, str, int | None]] | None = None) -> None:
        tokens = [_Token("IDENT", t.value, t.line, t.col) if t.kind == "KW" and t.value in _CONTEXTUAL else t for t in tokens]
        super().__init__(file_path, tokens, blocks)
        self.used: set[int] = set()  # comments consumed as documentation

    # -- dialect hooks ----------------------------------------------------------------------
    def parse_type(self) -> IRType:
        tok = self.peek()
        raise _ParseFailure(
            "Annotation de type : c'est de la syntaxe TypeScript, invalide en JavaScript. "
            "Donnez le type dans un commentaire JSDoc (/** @param {number} a */).",
            tok.line, tok.col,
        )

    def _scope(self, keyword: str, default: str) -> str:
        return "function" if keyword == "var" else default

    def _step(self, operator: str) -> str:
        return operator

    def _module_comments(self, comments: list[str]) -> list[str]:
        return [c for n, c in enumerate(comments) if n not in self.used]

    def _doc(self, line: int) -> tuple[JSDoc, int | None] | None:
        """The JSDoc comment ending on the line before `line`, or on that line."""
        for first, last, raw, index in reversed(self.blocks):
            if last in (line - 1, line) and raw.startswith("*") and last <= line:
                return JSDoc(raw), index
            if last < line - 1:
                break
        return None

    def _declared_type(self, line: int) -> IRType | None:
        found = self._doc(line)
        if found is None or found[0].type is None:
            return None
        doc, index = found
        if index is not None and not doc.description and not doc.others:
            self.used.add(index)
        return self._jsdoc_type(doc.type or "", line, "@type")

    def _documented(self, fn: IRFunction, line: int) -> IRFunction:
        found = self._doc(line)
        if found is None:
            return fn
        doc, index = found
        if index is not None:
            self.used.add(index)
        names = {p.name for p in fn.parameters}
        for name in doc.params:
            if name not in names:
                self._note(
                    "JSDOC_MISMATCH", f"@param '{name}' ne correspond à aucun paramètre de {fn.name}() : ignoré.",
                    DiagnosticSeverity.WARNING, fn,
                )
        parameters = tuple(
            replace(p, type_ref=self._jsdoc_type(doc.params[p.name], line, f"@param {p.name}"))
            if p.type_ref is None and p.name in doc.params else p
            for p in fn.parameters
        )
        returns = fn.return_type
        if returns is None and doc.returns is not None:
            returns = self._jsdoc_type(doc.returns, line, "@returns", allow_void=True)
        text = "\n".join([*doc.description, *(([""] if doc.description else []) + doc.others if doc.others else [])]).strip()
        return replace(fn, parameters=parameters, return_type=returns, docstring=text or fn.docstring)

    # -- JSDoc types ----------------------------------------------------------------------------
    def _jsdoc_type(self, text: str, line: int, tag: str, allow_void: bool = False) -> IRType | None:
        parsed = self._type_from_text(text.strip(), allow_void)
        if parsed is None:
            self._note(
                "JSDOC_TYPE_UNSUPPORTED",
                f"Type JSDoc '{{{text}}}' ({tag}) non pris en charge : seuls number, string, boolean, "
                "les tableaux de ces types (T[] ou Array<T>) et void sont traduits.",
                DiagnosticSeverity.ERROR, None, line,
            )
        return parsed

    def _type_from_text(self, text: str, allow_void: bool) -> IRType | None:
        if text in _PRIMITIVES:
            return IRType(id=self.next_id("type"), name=_PRIMITIVES[text], kind="primitive")
        if allow_void and text in ("void", "undefined"):
            return IRType(id=self.next_id("type"), name="void", kind="primitive")
        match = re.fullmatch(r"(.+)\[\]|Array\.?<(.+)>", text)
        if match:
            inner = self._type_from_text((match.group(1) or match.group(2)).strip(), False)
            if inner is not None:
                return IRType(id=self.next_id("type"), name="array", kind="generic", type_args=(inner,))
        return None

    def _note(self, code: str, message: str, severity: DiagnosticSeverity, fn: IRFunction | None, line: int = 0) -> None:
        if severity == DiagnosticSeverity.ERROR:
            self.blocked = True
        location = fn.location if fn is not None else self.loc(_Token("OP", "", max(1, line), 1))
        self.diagnostics.append(Diagnostic(code, message, severity, "javascript", location))


def parse_javascript_to_ir(file_path: str, source: str) -> AnalysisResult:
    """Parse a JavaScript module into IR, then infer the types JSDoc does not give."""
    result = _parse(file_path, source)
    if result.ir_module is None or result.metadata.get("blocked"):
        return result
    return _typed(result, *infer_types(result.ir_module))


def parse_javascript_project(
    sources: Mapping[str, str], resolve: Callable[[str, str], str | None],
) -> dict[str, AnalysisResult]:
    """Parse the modules of one project; the calls between them help infer their types.

    `resolve(importer, specifier)` gives the project path of an imported module, or None.
    """
    results = {path: _parse(path, text) for path, text in sources.items()}
    modules = {p: r.ir_module for p, r in results.items() if r.ir_module is not None and not r.metadata.get("blocked")}
    imports: dict[str, dict[str, tuple[str, str]]] = {}
    for path, module in modules.items():
        for imp in module.imports:
            target = resolve(path, imp.source) if imp.import_kind == "symbols" else None
            if target in modules:
                imports.setdefault(path, {}).update({b.local_name: (target, b.name) for b in imp.bindings})
    for path, (module, found) in infer_project(modules, imports).items():
        results[path] = _typed(results[path], module, found)
    return results


def _parse(file_path: str, source: str) -> AnalysisResult:
    return parse_with(_JSParser, file_path, source, PARSER_LABEL, "JavaScript", (".js", ".mjs"))


def _typed(result: AnalysisResult, module: IRModule, found: list[Diagnostic]) -> AnalysisResult:
    diagnostics = (*result.diagnostics, *found)
    blocked = any(d.severity in (DiagnosticSeverity.ERROR, DiagnosticSeverity.FATAL) for d in found)
    return replace(
        result,
        status="error" if blocked else result.status,
        message="Traduction bloquée : types non établis ou opérations refusées par TypeScript, voir les diagnostics." if blocked else result.message,
        ir_module=module,
        diagnostics=diagnostics,
        metadata={**result.metadata, "blocked": blocked},
    )
