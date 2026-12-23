"""Structured IR -> TypeScript code generator."""

from __future__ import annotations

import json

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import (
    IRConstant,
    IRExpression,
    IRFunction,
    IRImport,
    IRModule,
    IRStatement,
    IRType,
    IRVariable,
)
from engine.validation.semantics import nonzero_literal, walk

_PY_TO_TS_OP = {
    "==": "===",
    "!=": "!==",
    "and": "&&",
    "or": "||",
    "not": "!",
}


ENTRY_FUNCTION_NAME = "__runMain"


_JS_PRECEDENCE = {
    "||": 1, "&&": 2, "==": 6, "!=": 6, "===": 6, "!==": 6, "<": 7, "<=": 7, ">": 7, ">=": 7,
    "+": 9, "-": 9, "*": 10, "/": 10, "%": 10, "**": 11,
}


def _start_line(node: IRConstant | IRVariable | IRFunction | IRStatement) -> int:
    return node.location.start.line if node.location is not None else 0


# Python 3.13 messages for integers; the wording for floats differs slightly.
_ZERO_DIVISION = {"/": "division by zero", "//": "integer division or modulo by zero", "%": "integer modulo by zero"}

# Functions reproducing Python indexing and division. Each one is emitted only in the modules that use it.
_HELPERS = {
    "__pyIndex": """\
/** Index Python : négatif depuis la fin, exception hors des limites. */
function __pyIndex(length: number, index: number, message: string = "list index out of range"): number {
  const position = index < 0 ? index + length : index;
  if (!Number.isInteger(position)) {
    throw new TypeError("list indices must be integers or slices, not float");
  }
  if (position < 0 || position >= length) {
    throw new RangeError(message);
  }
  return position;
}""",
    "__pyItem": """\
/** Lecture Python values[index] ; une chaîne est indexée par caractère, pas par unité UTF-16. */
function __pyItem<T>(values: ArrayLike<T>, index: number): T {
  if (typeof values === "string") {
    const characters: ArrayLike<T> = Array.from<T>(values);
    return characters[__pyIndex(characters.length, index, "string index out of range")];
  }
  return values[__pyIndex(values.length, index)];
}""",
    "__pyStoreItem": """\
/** Écriture Python values[index] = value ; la valeur est évaluée en premier, comme en Python. */
function __pyStoreItem<T>(value: T, values: T[], index: number): void {
  values[__pyIndex(values.length, index, "list assignment index out of range")] = value;
}""",
    "__pyMod": """\
/** Modulo Python : le résultat a le signe du diviseur (même calcul que CPython), zéro lève une exception. */
function __pyMod(value: number, divisor: number, message: string): number {
  if (divisor === 0) {
    throw new RangeError(message);
  }
  const rest = value % divisor;
  return rest !== 0 && rest < 0 !== divisor < 0 ? rest + divisor : rest;
}""",
    "__pyDivisor": """\
/** Diviseur Python : zéro lève une exception au lieu de donner Infinity ou NaN. */
function __pyDivisor(value: number, message: string): number {
  if (value === 0) {
    throw new RangeError(message);
  }
  return value;
}""",
}


def emit_ts_import(imp: IRImport) -> str:
    """Emit a resolved internal import as a TypeScript statement."""
    if imp.import_kind == "namespace":
        return f'import * as {imp.alias} from "{imp.target_specifier}";'
    if imp.import_kind == "side_effect":
        return f'import "{imp.target_specifier}";'
    names = ", ".join(
        b.name if b.name == b.local_name else f"{b.name} as {b.local_name}" for b in imp.bindings
    )
    return f'import {{ {names} }} from "{imp.target_specifier}";'


class TypeScriptGenerator:
    """Deterministic structured generator from IRModule to strict TypeScript.

    With `typed = False` (JavaScriptGenerator), the same code is written without type syntax:
    the types move to JSDoc comments, which `tsc --checkJs --strict` checks the same way.
    """

    typed = True
    helpers = _HELPERS

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        # Names visible in the enclosing blocks; None disables Python scoping rules.
        self._declared: set[str] | None = None
        self._python_source = False
        self._helpers: set[str] = set()

    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        python_source = module.provenance.source_language == "python"
        self._python_source = python_source
        self._helpers = set()
        lines: list[str] = []

        for comment in module.comments:
            lines.extend(f"// {part.strip()}" for part in comment.strip().splitlines() if part.strip())
        if module.comments and (module.constants or module.variables or module.functions or module.statements):
            lines.append("")

        for imp in module.imports:
            if imp.target_specifier is not None:
                lines.append(emit_ts_import(imp))
                continue
            if imp.source == "math":
                # Proven built-in mapping to global Math.*
                continue
            self.diagnostics.append(
                Diagnostic(
                    code="IMPORT_NOT_RESOLVED",
                    message=f"Import '{imp.source}' non résolu automatiquement en TypeScript.",
                    severity=DiagnosticSeverity.WARNING,
                    source="typescript-gen",
                )
            )
            syms = ", ".join(imp.symbols) if imp.symbols else "*"
            lines.append(f'// TODO(import): import {{ {syms} }} from "{imp.source}";')

        if not python_source:
            # JavaScript and TypeScript run a module from top to bottom: keep the source order, so
            # initializations and statements have their effects in the same order.
            body = self._emit_in_order(module)
            if lines and lines[-1] and body:
                lines.append("")
            lines.extend(body)
        else:
            for const in module.constants:
                lines.extend(self._emit_constant(const))

            for var in module.variables:
                lines.extend(self._emit_variable(var))

            if (module.constants or module.variables) and module.functions:
                lines.append("")

            for idx, fn in enumerate(module.functions):
                if idx > 0:
                    lines.append("")
                self._declared = set()
                lines.extend(self._emit_function(fn))

            if module.statements:
                if module.functions:
                    lines.append("")
                self._declared = {c.name for c in module.constants} | {v.name for v in module.variables}
                for stmt in module.statements:
                    lines.extend(self._emit_stmt(stmt, indent=0))

        if module.entry_statements:
            # The guarded block becomes an exported function: importing the module
            # still has no side effect, exactly as with `if __name__ == "__main__"`.
            self._declared = set() if python_source else None
            lines.extend(["", f"export function {ENTRY_FUNCTION_NAME}(){': void' if self.typed else ''} {{"])
            for stmt in module.entry_statements:
                lines.extend(self._emit_stmt(stmt, indent=1))
            lines.append("}")
            self.diagnostics.append(
                Diagnostic(
                    code="ENTRY_POINT_EXTRACTED",
                    message=(
                        f"Le bloc __main__ est traduit en fonction exportée {ENTRY_FUNCTION_NAME}() ; "
                        "elle doit être appelée par un lanceur (généré lors d'une migration de projet)."
                    ),
                    severity=DiagnosticSeverity.INFO,
                    source="typescript-gen",
                )
            )

        # Function declarations are hoisted: at the end they stay out of the reader's way.
        for name, code in self.helpers.items():
            if name in self._helpers:
                lines.extend(["", *code.splitlines()])

        return ("\n".join(lines).rstrip() + "\n") if lines else "", self.diagnostics

    def _emit_constant(self, const: IRConstant) -> list[str]:
        export_kw = "export " if const.exported else ""
        return self._declare(f"{export_kw}const", const.name, const.type_ref, self._emit_expr(const.value), "")

    def _emit_variable(self, var: IRVariable) -> list[str]:
        init = self._emit_expr(var.initializer) if var.initializer is not None else "undefined"
        export_kw = "export " if var.exported else ""
        keyword = "var" if var.scope == "function" else "let"  # JavaScript `var` keeps its scope rules
        return self._declare(f"{export_kw}{keyword}", var.name, var.type_ref, init, "")

    def _emit_in_order(self, module: IRModule) -> list[str]:
        self._declared = None  # JavaScript scoping: declarations stay where they are written
        items: list[tuple[int, int, IRConstant | IRVariable | IRFunction | IRStatement]] = []
        for group in (module.constants, module.variables, module.functions, module.statements):
            items += [(_start_line(item), len(items), item) for item in group]
        lines: list[str] = []
        previous: str | None = None
        for _, _, item in sorted(items, key=lambda entry: (entry[0], entry[1])):
            kind = type(item).__name__
            if lines and (kind == "IRFunction" or previous == "IRFunction"):
                lines.append("")
            if isinstance(item, IRConstant):
                lines.extend(self._emit_constant(item))
            elif isinstance(item, IRVariable):
                lines.extend(self._emit_variable(item))
            elif isinstance(item, IRFunction):
                lines.extend(self._emit_function(item))
            else:
                lines.extend(self._emit_stmt(item, indent=0))
            previous = kind
        return lines

    def _helper(self, name: str) -> str:
        self._helpers |= {name, "__pyIndex"} if name in ("__pyItem", "__pyStoreItem") else {name}
        return name

    def _emit_divisor(self, op: str, expr: IRExpression) -> str | None:
        """Checked divisor, or None when the operation needs no check."""
        if not self._python_source or op not in _ZERO_DIVISION or nonzero_literal(expr):
            return None
        return f'{self._helper("__pyDivisor")}({self._emit_expr(expr)}, "{_ZERO_DIVISION[op]}")'

    def _emit_type(self, ir_type: IRType | None) -> str:
        if ir_type is None:
            return "unknown"
        mapping = {
            "int": "number",
            "float": "number",
            "number": "number",
            "string": "string",
            "bool": "boolean",
            "null": "null",
            "void": "void",
            "any": "any",
            "unknown": "unknown",
            "undefined": "undefined",
        }
        if ir_type.kind == "union" and ir_type.type_args:
            return " | ".join(self._emit_type(t) for t in ir_type.type_args)
        if ir_type.name in mapping:
            return mapping[ir_type.name]
        if ir_type.name == "array":
            if ir_type.type_args:
                return f"{self._emit_type(ir_type.type_args[0])}[]"
            return "unknown[]"
        return ir_type.name

    def _annotation(self, ir_type: IRType | None) -> str:
        """`: T` after a name in TypeScript; nothing in JavaScript, where JSDoc carries the type."""
        return f": {self._emit_type(ir_type)}" if self.typed and ir_type is not None else ""

    def _declare(self, keyword: str, name: str, ir_type: IRType | None, value: str, pad: str) -> list[str]:
        if self.typed or ir_type is None:
            return [f"{pad}{keyword} {name}{self._annotation(ir_type)} = {value};"]
        return [f"{pad}/** @type {{{self._emit_type(ir_type)}}} */", f"{pad}{keyword} {name} = {value};"]

    def _emit_function(self, fn: IRFunction) -> list[str]:
        lines: list[str] = []
        if self._declared is not None:
            self._declared = {p.name for p in fn.parameters}
        doc = fn.docstring.replace("*/", "*\\/").splitlines() if fn.docstring else []
        returns = None
        if fn.return_type is not None:
            none = ("null", "void") if self._python_source else ("void",)  # Python None; JavaScript null is a value
            returns = "void" if fn.return_type.name in none else self._emit_type(fn.return_type)
        if not self.typed:
            tags = [
                f"@param {{{self._emit_type(p.type_ref)}}} {f'[{p.name}]' if p.default_value is not None else p.name}"
                for p in fn.parameters if p.type_ref is not None
            ]
            doc = [*doc, *tags, *([f"@returns {{{returns}}}"] if returns else [])]
        if len(doc) == 1:
            lines.append(f"/** {doc[0]} */")
        elif doc:
            lines.extend(["/**", *(f" * {part}".rstrip() for part in doc), " */"])
        params: list[str] = []
        for p in fn.parameters:
            default = f" = {self._emit_expr(p.default_value)}" if p.default_value is not None else ""
            params.append(f"{p.name}{self._annotation(p.type_ref)}{default}")
        ret_type = f": {returns}" if returns and self.typed else ""
        export_kw = "export " if fn.exported else ""
        lines.append(f"{export_kw}function {fn.name}({', '.join(params)}){ret_type} {{")
        for stmt in fn.body:
            lines.extend(self._emit_stmt(stmt, indent=1))
        lines.append("}")
        return lines

    def _emit_block(self, stmts: tuple[IRStatement, ...], indent: int, *names: str) -> list[str]:
        """Emit a nested block; declarations made inside it do not leak outside."""
        outer = self._declared
        if outer is not None:
            self._declared = outer | set(names)
        lines: list[str] = []
        for sub in stmts:
            lines.extend(self._emit_stmt(sub, indent))
        self._declared = outer
        return lines

    def _unsupported(self, message: str, stmt: IRStatement) -> None:
        self.diagnostics.append(
            Diagnostic(
                code="UNSUPPORTED_CONSTRUCT",
                message=message,
                severity=DiagnosticSeverity.ERROR,
                source="typescript-gen",
                location=stmt.location,
            )
        )

    def _emit_stmt(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "  " * indent
        if stmt.kind == "comment":
            return [f"{pad}// {part.strip()}" for part in (stmt.text or "").splitlines() if part.strip()]

        if stmt.kind == "return" and stmt.return_stmt is not None:
            if stmt.return_stmt.value is None:
                return [f"{pad}return;"]
            return [f"{pad}return {self._emit_expr(stmt.return_stmt.value)};"]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            kw = "var" if v.scope == "function" else "let" if v.mutable else "const"
            init = self._emit_expr(v.initializer) if v.initializer is not None else "undefined"
            if self._declared is not None:
                if v.name in self._declared:
                    # Python scopes are per function: re-annotating is an assignment,
                    # whereas `let` in a nested block would silently shadow.
                    return [f"{pad}{v.name} = {init};"]
                self._declared.add(v.name)
            return self._declare(kw, v.name, v.type_ref, init, pad)

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            op = stmt.operator or "="
            if op in ("++", "--"):  # JavaScript increments, kept as such
                return [f"{pad}{self._emit_expr(stmt.target)}{op};"]
            if op == "%=" and self._python_source and stmt.target.kind == "identifier":
                name = stmt.target.raw
                modulo = f'{self._helper("__pyMod")}({name}, {self._emit_expr(stmt.expression)}, "{_ZERO_DIVISION["%"]}")'
                return [f"{pad}{name} = {modulo};"]
            value = self._emit_divisor(op[:-1], stmt.expression) or self._emit_expr(stmt.expression)
            if self._declared is not None and stmt.target.kind == "identifier" and stmt.target.raw not in self._declared:
                if op == "=" and indent == 1:
                    # First assignment in the function's own block dominates every later use.
                    self._declared.add(stmt.target.raw)
                    return [f"{pad}let {stmt.target.raw} = {value};"]
                self._unsupported(
                    f"'{stmt.target.raw}' est affectée pour la première fois dans un bloc imbriqué : "
                    "sa portée TypeScript ne peut pas être établie. Initialisez-la au début de la fonction.",
                    stmt,
                )
            if self._python_source and stmt.target.kind == "index" and len(stmt.target.operands) == 2:
                values, index = stmt.target.operands
                if op == "=":
                    return [f"{pad}{self._helper('__pyStoreItem')}({value}, {self._emit_expr(values)}, {self._emit_expr(index)});"]
                target = self._emit_operand(values)
                return [f"{pad}{target}[{self._helper('__pyIndex')}({target}.length, {self._emit_expr(index)})] {op} {value};"]
            return [f"{pad}{self._emit_expr(stmt.target)} {op} {value};"]

        if stmt.kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self._emit_expr(stmt.expression)};"]

        if stmt.kind == "break":
            return [f"{pad}break;"]

        if stmt.kind == "continue":
            return [f"{pad}continue;"]

        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if ({self._emit_expr(c.test)}) {{"]
            lines.extend(self._emit_block(c.consequent, indent + 1))
            if c.alternate:
                if len(c.alternate) == 1 and c.alternate[0].kind == "condition" and c.alternate[0].condition_stmt is not None:
                    nested = c.alternate[0].condition_stmt
                    lines.append(f"{pad}}} else if ({self._emit_expr(nested.test)}) {{")
                    lines.extend(self._emit_block(nested.consequent, indent + 1))
                    if nested.alternate:
                        lines.append(f"{pad}}} else {{")
                        lines.extend(self._emit_block(nested.alternate, indent + 1))
                else:
                    lines.append(f"{pad}}} else {{")
                    lines.extend(self._emit_block(c.alternate, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if stmt.kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            if lp.loop_kind == "while" and lp.condition is not None:
                lines = [f"{pad}while ({self._emit_expr(lp.condition)}) {{"]
            elif lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
                kw = "let" if not self._python_source and lp.binding_name in _assigned(lp.body) else "const"
                lines = [f"{pad}for ({kw} {lp.binding_name} of {self._emit_expr(lp.iterable)}) {{"]
            elif (
                lp.loop_kind == "for"
                and lp.init_stmt is not None
                and lp.init_stmt.variable_decl is not None
                and lp.condition is not None
                and lp.update_stmt is not None
                and lp.update_stmt.target is not None
                and lp.update_stmt.expression is not None
            ):
                v = lp.init_stmt.variable_decl
                t_ann = self._annotation(v.type_ref)
                init_val = self._emit_expr(v.initializer) if v.initializer else "0"
                upd_target = self._emit_expr(lp.update_stmt.target)
                upd_op = lp.update_stmt.operator or "+="
                upd_val = self._emit_expr(lp.update_stmt.expression)
                if not self._python_source:  # the source's own update, unchanged
                    upd_str = f"{upd_target}{upd_op}" if upd_op in ("++", "--") else f"{upd_target} {upd_op} {upd_val}"
                else:
                    if upd_op == "+=" and upd_val.startswith("-"):
                        upd_op, upd_val = "-=", upd_val[1:]
                    upd_str = f"{upd_target}++" if upd_op == "+=" and upd_val == "1" else f"{upd_target} {upd_op} {upd_val}"
                lines = [f"{pad}for (let {v.name}{t_ann} = {init_val}; {self._emit_expr(lp.condition)}; {upd_str}) {{"]
            else:
                self.diagnostics.append(
                    Diagnostic(
                        code="UNSUPPORTED_CONSTRUCT",
                        message="Forme de boucle non convertible proprement vers TypeScript.",
                        severity=DiagnosticSeverity.ERROR,
                        source="typescript-gen",
                    )
                )
                return [f"{pad}// UNSUPPORTED_LOOP"]
            lines.extend(self._emit_block(lp.body, indent + 1, *([lp.binding_name] if lp.binding_name else [])))
            lines.append(f"{pad}}}")
            return lines

        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if ex.action == "raise":
                if not self._python_source:  # the JavaScript statement as written: throw value, or throw new Type(...)
                    if ex.error_type is None:
                        return [f"{pad}throw {self._emit_expr(ex.message_expr) if ex.message_expr is not None else 'undefined'};"]
                    args = self._emit_expr(ex.message_expr) if ex.message_expr is not None else ""
                    return [f"{pad}throw new {ex.error_type.name}({args});"]
                msg = self._emit_expr(ex.message_expr) if ex.message_expr is not None else '""'
                return [f"{pad}throw new Error({msg});"]
            lines = [f"{pad}try {{"]
            lines.extend(self._emit_block(ex.try_body, indent + 1))
            if ex.catch_body or not ex.finally_body:
                binding = ex.binding_name or "err"
                annotation = ""
                if not self._python_source and self.typed and binding in _read_members(ex.catch_body):
                    # JavaScript lets any value be thrown; strict TypeScript types it unknown, which forbids
                    # reading err.message. `any` is the type JavaScript gives it.
                    annotation = ": any"
                lines.append(f"{pad}}} catch ({binding}{annotation}) {{")
                lines.extend(self._emit_block(ex.catch_body, indent + 1, binding))
            if ex.finally_body:
                lines.append(f"{pad}}} finally {{")
                lines.extend(self._emit_block(ex.finally_body, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        self.diagnostics.append(
            Diagnostic(
                code="UNSUPPORTED_CONSTRUCT",
                message=f"Instruction IR non générée en TypeScript : {stmt.kind}",
                severity=DiagnosticSeverity.ERROR,
                source="typescript-gen",
            )
        )
        return [f"{pad}// UNSUPPORTED_STMT: {stmt.kind}"]

    def _grouped(self, expr: IRExpression, parent: str, is_right: bool) -> str:
        """A JavaScript operand, parenthesized only where precedence or associativity requires it."""
        text = self._emit_expr(expr)
        if expr.kind == "binary":
            mine, theirs = _JS_PRECEDENCE.get(expr.operator or "", 0), _JS_PRECEDENCE.get(parent, 0)
            # `a - (b - c)` keeps its parentheses; `**` groups from the right: `(a ** b) ** c` keeps them.
            if mine < theirs or mine == theirs and is_right != (parent == "**") or (parent, expr.operator) == ("||", "&&"):
                return f"({text})"
        elif expr.kind == "unary" and parent == "**" and not is_right:
            return f"({text})"  # -a ** 2 is a syntax error
        return text

    def _operator(self, op: str) -> str:
        """Python operators become their TypeScript form; a JavaScript operator stays itself (== too)."""
        return _PY_TO_TS_OP.get(op, op) if self._python_source else op

    def _emit_operand(self, expr: IRExpression, unary: bool = False) -> str:
        """Emit a sub-expression, parenthesized when precedence could change its meaning."""
        text = self._emit_expr(expr)
        if expr.kind == "binary" and expr.operator != "//" or unary and expr.kind == "unary":
            return f"({text})"
        return text

    def _emit_expr(self, expr: IRExpression) -> str:
        if expr.kind == "literal":
            if expr.literal_type == "bool":
                return "true" if expr.raw == "true" else "false"
            if expr.literal_type == "null":
                return "null"
            if expr.literal_type == "string":
                return json.dumps(expr.raw, ensure_ascii=False)
            return expr.raw

        if expr.kind == "identifier":
            return expr.raw

        if expr.kind == "array":
            return "[" + ", ".join(self._emit_expr(op) for op in expr.operands) + "]"

        if expr.kind == "index" and len(expr.operands) == 2:
            if self._python_source:
                return f"{self._helper('__pyItem')}({self._emit_expr(expr.operands[0])}, {self._emit_expr(expr.operands[1])})"
            return f"{self._emit_operand(expr.operands[0])}[{self._emit_expr(expr.operands[1])}]"

        if expr.kind == "member" and len(expr.operands) == 1:
            return f"{self._emit_operand(expr.operands[0])}.{expr.raw}"

        if expr.kind == "unary" and len(expr.operands) == 1:
            op = self._operator(expr.operator or "")
            operand = self._emit_expr(expr.operands[0])
            if expr.operands[0].kind in ("binary", "unary"):
                return f"{op}({operand})"
            return f"{op}{operand}"

        if expr.kind == "binary" and len(expr.operands) == 2:
            raw_op = expr.operator or ""
            if raw_op == "%" and self._python_source:
                operands = ", ".join(self._emit_expr(e) for e in expr.operands)
                return f'{self._helper("__pyMod")}({operands}, "{_ZERO_DIVISION["%"]}")'
            right = self._emit_divisor(raw_op, expr.operands[1]) or self._emit_operand(expr.operands[1])
            if raw_op == "//" and self._python_source:
                return f"Math.floor({self._emit_operand(expr.operands[0])} / {right})"
            op = self._operator(raw_op)
            if not self._python_source:  # the source's own grouping, with only the parentheses it needs
                return f"{self._grouped(expr.operands[0], op, False)} {op} {self._grouped(expr.operands[1], op, True)}"
            left = self._emit_operand(expr.operands[0], unary=op == "**")
            return f"{left} {op} {right}"

        if expr.kind == "call" and len(expr.operands) >= 1:
            callee = expr.callee or self._emit_expr(expr.operands[0])
            args = [self._emit_expr(a) for a in expr.operands[1:]]
            if not self._python_source:  # a JavaScript call is already one
                return f"{self._emit_operand(expr.operands[0])}({', '.join(args)})"

            if callee == "len" and len(args) == 1:
                return f"{self._emit_operand(expr.operands[1], unary=True)}.length"
            if callee == "print":
                return f"console.log({', '.join(args)})"
            if callee == "str" and len(args) == 1:
                return f"String({args[0]})"
            if callee == "int" and len(args) == 1:
                return f"Math.trunc(Number({args[0]}))"
            if callee == "float" and len(args) == 1:
                return f"Number({args[0]})"
            if callee == "abs":
                return f"Math.abs({', '.join(args)})"
            if callee == "min":
                return f"Math.min({', '.join(args)})"
            if callee == "max":
                return f"Math.max({', '.join(args)})"
            if callee == "round":
                return f"Math.round({', '.join(args)})"
            if callee in ("math.sqrt", "sqrt"):
                return f"Math.sqrt({', '.join(args)})"
            if callee in ("math.floor", "floor"):
                return f"Math.floor({', '.join(args)})"
            if callee in ("math.ceil", "ceil"):
                return f"Math.ceil({', '.join(args)})"
            if expr.operands[0].kind == "member" and expr.operands[0].raw == "append" and len(expr.operands[0].operands) == 1:
                target_obj = self._emit_expr(expr.operands[0].operands[0])
                return f"{target_obj}.push({', '.join(args)})"
            return f"{self._emit_expr(expr.operands[0])}({', '.join(args)})"

        return expr.raw or "undefined"


def _assigned(stmts: tuple[IRStatement, ...]) -> set[str]:
    """Names assigned anywhere in `stmts`."""
    return {
        node.target.raw for node in walk(stmts)
        if isinstance(node, IRStatement) and node.kind == "assignment" and node.target is not None and node.target.kind == "identifier"
    }


def _read_members(stmts: tuple[IRStatement, ...]) -> set[str]:
    """Names whose members or items are read in `stmts` (err.message, err[0])."""
    return {
        node.operands[0].raw for node in walk(stmts)
        if isinstance(node, IRExpression) and node.kind in ("member", "index") and node.operands and node.operands[0].kind == "identifier"
    }
