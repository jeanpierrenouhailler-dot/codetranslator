"""Structured IR v0.2.0 -> TypeScript code generator."""

from __future__ import annotations

import json

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import (
    IRExpression,
    IRFunction,
    IRModule,
    IRStatement,
    IRType,
)

_PY_TO_TS_OP = {
    "==": "===",
    "!=": "!==",
    "and": "&&",
    "or": "||",
    "not": "!",
}


class TypeScriptGenerator:
    """Deterministic structured generator from IRModule to strict TypeScript."""

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []

    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        lines: list[str] = []

        for comment in module.comments:
            if comment.strip():
                lines.append(f"// {comment.strip()}")
        if module.comments and (module.constants or module.variables or module.functions or module.statements):
            lines.append("")

        for imp in module.imports:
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

        for const in module.constants:
            export_kw = "export " if const.exported else ""
            t_ann = f": {self._emit_type(const.type_ref)}" if const.type_ref else ""
            lines.append(f"{export_kw}const {const.name}{t_ann} = {self._emit_expr(const.value)};")

        for var in module.variables:
            t_ann = f": {self._emit_type(var.type_ref)}" if var.type_ref else ""
            init = self._emit_expr(var.initializer) if var.initializer is not None else "undefined"
            lines.append(f"let {var.name}{t_ann} = {init};")

        if (module.constants or module.variables) and module.functions:
            lines.append("")

        for idx, fn in enumerate(module.functions):
            if idx > 0:
                lines.append("")
            lines.extend(self._emit_function(fn))

        if module.statements:
            if module.functions:
                lines.append("")
            for stmt in module.statements:
                lines.extend(self._emit_stmt(stmt, indent=0))

        return ("\n".join(lines).rstrip() + "\n") if lines else "", self.diagnostics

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
        }
        if ir_type.name in mapping:
            return mapping[ir_type.name]
        if ir_type.name == "array":
            if ir_type.type_args:
                return f"{self._emit_type(ir_type.type_args[0])}[]"
            return "unknown[]"
        return ir_type.name

    def _emit_function(self, fn: IRFunction) -> list[str]:
        lines: list[str] = []
        if fn.docstring:
            lines.append(f"/** {fn.docstring} */")
        params: list[str] = []
        for p in fn.parameters:
            t_ann = f": {self._emit_type(p.type_ref)}" if p.type_ref else ""
            default = f" = {self._emit_expr(p.default_value)}" if p.default_value is not None else ""
            params.append(f"{p.name}{t_ann}{default}")
        ret_type = ""
        if fn.return_type is not None:
            mapped_ret = "void" if fn.return_type.name in ("null", "void") else self._emit_type(fn.return_type)
            ret_type = f": {mapped_ret}"
        export_kw = "export " if fn.exported else ""
        lines.append(f"{export_kw}function {fn.name}({', '.join(params)}){ret_type} {{")
        for stmt in fn.body:
            lines.extend(self._emit_stmt(stmt, indent=1))
        lines.append("}")
        return lines

    def _emit_stmt(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "  " * indent
        if stmt.kind == "comment":
            return [f"{pad}// {stmt.text or ''}"]

        if stmt.kind == "return" and stmt.return_stmt is not None:
            if stmt.return_stmt.value is None:
                return [f"{pad}return;"]
            return [f"{pad}return {self._emit_expr(stmt.return_stmt.value)};"]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            kw = "let" if v.mutable else "const"
            t_ann = f": {self._emit_type(v.type_ref)}" if v.type_ref else ""
            init = self._emit_expr(v.initializer) if v.initializer is not None else "undefined"
            return [f"{pad}{kw} {v.name}{t_ann} = {init};"]

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            op = stmt.operator or "="
            return [f"{pad}{self._emit_expr(stmt.target)} {op} {self._emit_expr(stmt.expression)};"]

        if stmt.kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self._emit_expr(stmt.expression)};"]

        if stmt.kind == "break":
            return [f"{pad}break;"]

        if stmt.kind == "continue":
            return [f"{pad}continue;"]

        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if ({self._emit_expr(c.test)}) {{"]
            for sub in c.consequent:
                lines.extend(self._emit_stmt(sub, indent + 1))
            if c.alternate:
                if len(c.alternate) == 1 and c.alternate[0].kind == "condition" and c.alternate[0].condition_stmt is not None:
                    nested = c.alternate[0].condition_stmt
                    lines.append(f"{pad}}} else if ({self._emit_expr(nested.test)}) {{")
                    for sub in nested.consequent:
                        lines.extend(self._emit_stmt(sub, indent + 1))
                    if nested.alternate:
                        lines.append(f"{pad}}} else {{")
                        for sub in nested.alternate:
                            lines.extend(self._emit_stmt(sub, indent + 1))
                else:
                    lines.append(f"{pad}}} else {{")
                    for sub in c.alternate:
                        lines.extend(self._emit_stmt(sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if stmt.kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            if lp.loop_kind == "while" and lp.condition is not None:
                lines = [f"{pad}while ({self._emit_expr(lp.condition)}) {{"]
            elif lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
                lines = [f"{pad}for (const {lp.binding_name} of {self._emit_expr(lp.iterable)}) {{"]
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
                t_ann = f": {self._emit_type(v.type_ref)}" if v.type_ref else ""
                init_val = self._emit_expr(v.initializer) if v.initializer else "0"
                upd_target = self._emit_expr(lp.update_stmt.target)
                upd_op = lp.update_stmt.operator or "+="
                upd_val = self._emit_expr(lp.update_stmt.expression)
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
            for sub in lp.body:
                lines.extend(self._emit_stmt(sub, indent + 1))
            lines.append(f"{pad}}}")
            return lines

        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if ex.action == "raise":
                msg = self._emit_expr(ex.message_expr) if ex.message_expr is not None else '""'
                return [f"{pad}throw new Error({msg});"]
            lines = [f"{pad}try {{"]
            for sub in ex.try_body:
                lines.extend(self._emit_stmt(sub, indent + 1))
            if ex.catch_body or not ex.finally_body:
                binding = ex.binding_name or "err"
                lines.append(f"{pad}}} catch ({binding}) {{")
                for sub in ex.catch_body:
                    lines.extend(self._emit_stmt(sub, indent + 1))
            if ex.finally_body:
                lines.append(f"{pad}}} finally {{")
                for sub in ex.finally_body:
                    lines.extend(self._emit_stmt(sub, indent + 1))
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
            return f"{self._emit_expr(expr.operands[0])}[{self._emit_expr(expr.operands[1])}]"

        if expr.kind == "member" and len(expr.operands) == 1:
            return f"{self._emit_expr(expr.operands[0])}.{expr.raw}"

        if expr.kind == "unary" and len(expr.operands) == 1:
            op = _PY_TO_TS_OP.get(expr.operator or "", expr.operator or "")
            operand = self._emit_expr(expr.operands[0])
            if expr.operands[0].kind == "binary":
                return f"{op}({operand})"
            return f"{op}{operand}"

        if expr.kind == "binary" and len(expr.operands) == 2:
            raw_op = expr.operator or ""
            if raw_op == "//":
                return f"Math.floor({self._emit_expr(expr.operands[0])} / {self._emit_expr(expr.operands[1])})"
            op = _PY_TO_TS_OP.get(raw_op, raw_op)
            left = self._emit_expr(expr.operands[0])
            right = self._emit_expr(expr.operands[1])
            if expr.operands[0].kind == "binary":
                left = f"({left})"
            if expr.operands[1].kind == "binary":
                right = f"({right})"
            return f"{left} {op} {right}"

        if expr.kind == "call" and len(expr.operands) >= 1:
            callee = expr.callee or self._emit_expr(expr.operands[0])
            args = [self._emit_expr(a) for a in expr.operands[1:]]

            if callee == "len" and len(args) == 1:
                return f"{args[0]}.length"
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
