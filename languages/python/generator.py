"""Structured IR -> Python code generator."""

from __future__ import annotations

import json

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import (
    IRExpression,
    IRFunction,
    IRImport,
    IRLoop,
    IRModule,
    IRStatement,
    IRType,
)

_TS_TO_PY_OP = {
    "===": "==",
    "!==": "!=",
    "&&": "and",
    "||": "or",
    "!": "not",
}


# Accessors reproducing TypeScript indexing. Each one is emitted only in the modules that use it.
_HELPERS = {
    "_ts_item": '''\
def _ts_item(values, index):
    """Lecture TypeScript values[index] : None (pour undefined) hors des limites, jamais depuis la fin."""
    size = len(values)
    if index is not None and 0 <= index < size and index == int(index):
        return values[int(index)]
    return None''',
    "_ts_index": '''\
def _ts_index(values, index):
    """Index d'un élément existant ; écrire ailleurs agrandirait le tableau en TypeScript, donc c'est refusé ici."""
    if 0 <= index < len(values) and index == int(index):
        return int(index)
    raise IndexError("écriture hors des limites : sans équivalent Python établi")''',
    "_ts_store_item": '''\
def _ts_store_item(values, index, value):
    """Écriture TypeScript values[index] = value ; la valeur est évaluée en dernier, comme en TypeScript."""
    values[_ts_index(values, index)] = value''',
}


def emit_python_import(imp: IRImport) -> str:
    """Emit a resolved internal import as an absolute Python import."""
    spec = imp.target_specifier or ""
    if imp.import_kind == "side_effect":
        return f"import {spec}"
    if imp.import_kind == "namespace":
        package, _, name = spec.rpartition(".")
        suffix = "" if imp.alias == name else f" as {imp.alias}"
        return f"from {package} import {name}{suffix}" if package else f"import {name}{suffix}"
    names = ", ".join(
        b.name if b.name == b.local_name else f"{b.name} as {b.local_name}" for b in imp.bindings
    )
    return f"from {spec} import {names}"


class PythonGenerator:
    """Deterministic structured generator from IRModule to PEP 8 Python."""

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self._needs_math = False
        self._typescript_indexing = False
        self._helpers: set[str] = set()

    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        self._needs_math = False
        self._typescript_indexing = module.provenance.source_language == "typescript"
        self._helpers = set()
        body_lines: list[str] = []

        # Emit preserved non-trivial top-level comments
        for comment in module.comments:
            body_lines.extend(
                f"# {part.strip().lstrip('*').strip()}".rstrip()
                for part in comment.strip().splitlines()
                if part.strip().strip("*").strip()
            )
        if module.comments and (module.constants or module.variables or module.functions or module.statements):
            body_lines.append("")

        resolved = [imp for imp in module.imports if imp.target_specifier is not None]
        for imp in module.imports:
            if imp.target_specifier is not None:
                if not imp.deferred:
                    body_lines.append(emit_python_import(imp))
            elif imp.source == "math":
                self._needs_math = True
            else:
                self.diagnostics.append(
                    Diagnostic(
                        code="IMPORT_NOT_RESOLVED",
                        message=f"Import '{imp.source}' non résolu automatiquement en Python.",
                        severity=DiagnosticSeverity.WARNING,
                        source="python-gen",
                    )
                )
                body_lines.append(f"# TODO(import): from '{imp.source}' import {', '.join(imp.symbols) or '*'}")

        if any(not imp.deferred for imp in resolved):
            body_lines.append("")

        helpers_at = len(body_lines)  # helpers go before any code that may run at load time
        for const in module.constants:
            t_ann = f": {self._emit_type(const.type_ref)}" if const.type_ref else ""
            body_lines.append(f"{const.name}{t_ann} = {self._emit_expr(const.value)}")

        for var in module.variables:
            t_ann = f": {self._emit_type(var.type_ref)}" if var.type_ref else ""
            init = self._emit_expr(var.initializer) if var.initializer is not None else "None"
            body_lines.append(f"{var.name}{t_ann} = {init}")

        if (module.constants or module.variables) and module.functions:
            body_lines.append("")

        for idx, fn in enumerate(module.functions):
            if idx > 0:
                body_lines.append("")
                body_lines.append("")
            body_lines.extend(self._emit_function(fn))

        deferred = [imp for imp in resolved if imp.deferred]
        if deferred:
            body_lines.extend(["", "", "# Import circulaire : placé après les définitions pour que le module soit initialisé."])
            body_lines.extend(f"{emit_python_import(imp)}  # noqa: E402" for imp in deferred)

        if module.statements:
            if module.functions:
                body_lines.append("")
                body_lines.append("")
            for stmt in module.statements:
                body_lines.extend(self._emit_stmt(stmt, indent=0))

        if module.entry_statements:
            body_lines.extend(["", "", 'if __name__ == "__main__":'])
            for stmt in module.entry_statements:
                body_lines.extend(self._emit_stmt(stmt, indent=1))

        helper_lines: list[str] = []
        for name, code in _HELPERS.items():
            if name in self._helpers:
                helper_lines.extend([*code.splitlines(), "", ""])
        body_lines[helpers_at:helpers_at] = helper_lines

        header_lines: list[str] = []
        if self._needs_math:
            header_lines.append("import math")
            header_lines.append("")

        full_lines = header_lines + body_lines
        return ("\n".join(full_lines).rstrip() + "\n") if full_lines else "", self.diagnostics

    def _helper(self, name: str) -> str:
        self._helpers |= {name, "_ts_index"} if name == "_ts_store_item" else {name}
        return name

    def _emit_type(self, ir_type: IRType | None) -> str:
        if ir_type is None:
            return "object"
        mapping = {
            "int": "int",
            "float": "float",
            "number": "float",
            "string": "str",
            "bool": "bool",
            "null": "None",
            "void": "None",
        }
        if ir_type.name == "number":
            self.diagnostics.append(
                Diagnostic(
                    code="TYPE_MAPPING_UNCERTAIN",
                    message="Type TypeScript 'number' mappé vers 'float' en Python (peut représenter un entier).",
                    severity=DiagnosticSeverity.INFO,
                    source="python-gen",
                )
            )
            return "float"
        if ir_type.name in mapping:
            return mapping[ir_type.name]
        if ir_type.name == "array":
            if ir_type.type_args:
                return f"list[{self._emit_type(ir_type.type_args[0])}]"
            return "list"
        return ir_type.name

    def _emit_function(self, fn: IRFunction) -> list[str]:
        params: list[str] = []
        for p in fn.parameters:
            t_ann = f": {self._emit_type(p.type_ref)}" if p.type_ref else ""
            default = f" = {self._emit_expr(p.default_value)}" if p.default_value is not None else ""
            params.append(f"{p.name}{t_ann}{default}")
        ret_ann = f" -> {self._emit_type(fn.return_type)}" if fn.return_type else ""
        lines = [f"def {fn.name}({', '.join(params)}){ret_ann}:"]
        if fn.docstring:
            lines.append(f'    """{fn.docstring}"""')
        if not fn.body:
            lines.append("    pass")
            return lines
        for stmt in fn.body:
            lines.extend(self._emit_stmt(stmt, indent=1))
        return lines

    def _emit_stmt(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        if stmt.kind == "comment":
            text = stmt.text or ""
            if text == "pass":
                return [f"{pad}pass"]
            return [f"{pad}# {part.strip()}" for part in text.splitlines() if part.strip()]

        if stmt.kind == "return" and stmt.return_stmt is not None:
            if stmt.return_stmt.value is None:
                return [f"{pad}return"]
            return [f"{pad}return {self._emit_expr(stmt.return_stmt.value)}"]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            t_ann = f": {self._emit_type(v.type_ref)}" if v.type_ref else ""
            init = self._emit_expr(v.initializer) if v.initializer is not None else "None"
            return [f"{pad}{v.name}{t_ann} = {init}"]

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            op = stmt.operator or "="
            if self._typescript_indexing and stmt.target.kind == "index" and len(stmt.target.operands) == 2:
                values, index = stmt.target.operands
                value = self._emit_expr(stmt.expression)
                if op == "=":
                    return [f"{pad}{self._helper('_ts_store_item')}({self._emit_expr(values)}, {self._emit_expr(index)}, {value})"]
                target = self._emit_operand(values)
                return [f"{pad}{target}[{self._helper('_ts_index')}({target}, {self._emit_expr(index)})] {op} {value}"]
            return [f"{pad}{self._emit_expr(stmt.target)} {op} {self._emit_expr(stmt.expression)}"]

        if stmt.kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self._emit_expr(stmt.expression)}"]

        if stmt.kind == "break":
            return [f"{pad}break"]

        if stmt.kind == "continue":
            return [f"{pad}continue"]

        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if {self._emit_expr(c.test)}:"]
            if c.consequent:
                for sub in c.consequent:
                    lines.extend(self._emit_stmt(sub, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            if c.alternate:
                # Flatten single nested condition into elif
                if len(c.alternate) == 1 and c.alternate[0].kind == "condition" and c.alternate[0].condition_stmt is not None:
                    nested = c.alternate[0].condition_stmt
                    lines.append(f"{pad}elif {self._emit_expr(nested.test)}:")
                    if nested.consequent:
                        for sub in nested.consequent:
                            lines.extend(self._emit_stmt(sub, indent + 1))
                    else:
                        lines.append(f"{pad}    pass")
                    if nested.alternate:
                        lines.append(f"{pad}else:")
                        for sub in nested.alternate:
                            lines.extend(self._emit_stmt(sub, indent + 1))
                else:
                    lines.append(f"{pad}else:")
                    for sub in c.alternate:
                        lines.extend(self._emit_stmt(sub, indent + 1))
            return lines

        if stmt.kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            if lp.loop_kind == "while" and lp.condition is not None:
                lines = [f"{pad}while {self._emit_expr(lp.condition)}:"]
            elif lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
                lines = [f"{pad}for {lp.binding_name} in {self._emit_expr(lp.iterable)}:"]
            elif (
                lp.loop_kind == "for"
                and lp.binding_name
                and lp.init_stmt is not None
                and lp.init_stmt.variable_decl is not None
                and lp.condition is not None
                and lp.condition.kind == "binary"
                and len(lp.condition.operands) == 2
            ):
                bounds = self._range_bounds(lp)
                if bounds is None:
                    self.diagnostics.append(
                        Diagnostic(
                            code="UNSUPPORTED_CONSTRUCT",
                            message=(
                                "Boucle 'for' non convertible en range() : seules les formes i < n, i <= n (pas entier "
                                "positif) et i > n, i >= n (pas entier négatif) ont une équivalence établie."
                            ),
                            severity=DiagnosticSeverity.ERROR,
                            source="python-gen",
                            location=stmt.location,
                        )
                    )
                    return [f"{pad}# UNSUPPORTED_LOOP"]
                start, stop, step_str = bounds
                if start == "0" and step_str == "1":
                    range_call = f"range({stop})"
                elif step_str == "1":
                    range_call = f"range({start}, {stop})"
                else:
                    range_call = f"range({start}, {stop}, {step_str})"
                lines = [f"{pad}for {lp.binding_name} in {range_call}:"]
            else:
                self.diagnostics.append(
                    Diagnostic(
                        code="UNSUPPORTED_CONSTRUCT",
                        message="Forme de boucle non convertible proprement vers Python.",
                        severity=DiagnosticSeverity.ERROR,
                        source="python-gen",
                    )
                )
                return [f"{pad}# UNSUPPORTED_LOOP"]

            if lp.body:
                for sub in lp.body:
                    lines.extend(self._emit_stmt(sub, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            return lines

        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if ex.action == "raise":
                err_name = ex.error_type.name if ex.error_type else "ValueError"
                if err_name == "Error":
                    err_name = "ValueError"
                msg = self._emit_expr(ex.message_expr) if ex.message_expr is not None else '""'
                return [f"{pad}raise {err_name}({msg})"]
            lines = [f"{pad}try:"]
            if ex.try_body:
                for sub in ex.try_body:
                    lines.extend(self._emit_stmt(sub, indent + 1))
            else:
                lines.append(f"{pad}    pass")
            if ex.catch_body or not ex.finally_body:
                binding = ex.binding_name or "err"
                lines.append(f"{pad}except Exception as {binding}:")
                if ex.catch_body:
                    for sub in ex.catch_body:
                        lines.extend(self._emit_stmt(sub, indent + 1))
                else:
                    lines.append(f"{pad}    pass")
            if ex.finally_body:
                lines.append(f"{pad}finally:")
                for sub in ex.finally_body:
                    lines.extend(self._emit_stmt(sub, indent + 1))
            return lines

        self.diagnostics.append(
            Diagnostic(
                code="UNSUPPORTED_CONSTRUCT",
                message=f"Instruction IR non générée en Python : {stmt.kind}",
                severity=DiagnosticSeverity.ERROR,
                source="python-gen",
            )
        )
        return [f"{pad}# UNSUPPORTED_STMT: {stmt.kind}"]

    def _range_bounds(self, lp: IRLoop) -> tuple[str, str, str] | None:
        """Translate a counting loop to range() arguments, or None when not equivalent."""
        assert lp.condition is not None and lp.init_stmt is not None and lp.init_stmt.variable_decl is not None
        var, stop_expr = lp.condition.operands
        update = lp.update_stmt
        if (
            var.kind != "identifier"
            or var.raw != lp.binding_name
            or update is None
            or update.target is None
            or update.target.raw != lp.binding_name
            or update.expression is None
            or update.operator not in ("+=", "-=")
        ):
            return None
        step = update.expression
        negative = update.operator == "-="
        if step.kind == "unary" and step.operator == "-":
            step, negative = step.operands[0], not negative
        if step.kind != "literal" or step.literal_type != "int" or int(step.raw) == 0:
            return None
        if (lp.condition.operator in ("<", "<=")) == negative or lp.condition.operator not in ("<", "<=", ">", ">="):
            return None
        init = lp.init_stmt.variable_decl.initializer
        start = self._emit_expr(init) if init else "0"
        stop = self._emit_expr(stop_expr)
        if lp.condition.operator in ("<=", ">="):
            # The inclusive bound only equals stop ± 1 for integers; range() itself
            # refuses non-integers, so a wrong assumption fails loudly.
            stop = f"{self._emit_operand(stop_expr)} {'-' if negative else '+'} 1"
        return start, stop, f"-{step.raw}" if negative else step.raw

    def _emit_operand(self, expr: IRExpression, unary: bool = False) -> str:
        """Emit a sub-expression, parenthesized when precedence could change its meaning."""
        text = self._emit_expr(expr)
        is_not = expr.kind == "unary" and expr.operator in ("!", "not")
        if expr.kind == "binary" or is_not or unary and expr.kind == "unary":
            return f"({text})"
        return text

    def _emit_expr(self, expr: IRExpression) -> str:
        if expr.kind == "literal":
            if expr.literal_type == "bool":
                return "True" if expr.raw == "true" else "False"
            if expr.literal_type == "null":
                return "None"
            if expr.literal_type == "string":
                return json.dumps(expr.raw, ensure_ascii=False)
            return expr.raw

        if expr.kind == "identifier":
            return expr.raw

        if expr.kind == "array":
            return "[" + ", ".join(self._emit_expr(op) for op in expr.operands) + "]"

        if expr.kind == "index" and len(expr.operands) == 2:
            if self._typescript_indexing:
                return f"{self._helper('_ts_item')}({self._emit_expr(expr.operands[0])}, {self._emit_expr(expr.operands[1])})"
            return f"{self._emit_operand(expr.operands[0])}[{self._emit_expr(expr.operands[1])}]"

        if expr.kind == "member" and len(expr.operands) == 1:
            obj = self._emit_expr(expr.operands[0])
            if expr.raw == "length":
                return f"len({obj})"
            return f"{self._emit_operand(expr.operands[0])}.{expr.raw}"

        if expr.kind == "unary" and len(expr.operands) == 1:
            op = _TS_TO_PY_OP.get(expr.operator or "", expr.operator or "")
            operand = self._emit_expr(expr.operands[0])
            if op == "not":
                return f"not ({operand})" if expr.operands[0].kind == "binary" else f"not {operand}"
            return f"{op}({operand})" if expr.operands[0].kind in ("binary", "unary") else f"{op}{operand}"

        if expr.kind == "binary" and len(expr.operands) == 2:
            raw_op = expr.operator or ""
            op = _TS_TO_PY_OP.get(raw_op, raw_op)
            left = self._emit_operand(expr.operands[0], unary=op == "**")
            right = self._emit_operand(expr.operands[1])
            return f"{left} {op} {right}"

        if expr.kind == "call" and len(expr.operands) >= 1:
            callee = expr.callee or self._emit_expr(expr.operands[0])
            args = [self._emit_expr(a) for a in expr.operands[1:]]

            if callee == "console.log":
                return f"print({', '.join(args)})"
            if callee == "String" and len(args) == 1:
                return f"str({args[0]})"
            if callee == "Number" and len(args) == 1:
                return f"float({args[0]})"
            if callee == "Math.abs":
                return f"abs({', '.join(args)})"
            if callee == "Math.min":
                return f"min({', '.join(args)})"
            if callee == "Math.max":
                return f"max({', '.join(args)})"
            if callee == "Math.round":
                return f"round({', '.join(args)})"
            if callee == "Math.trunc":
                return f"int({', '.join(args)})"
            if callee in ("Math.sqrt", "Math.floor", "Math.ceil"):
                self._needs_math = True
                fn_name = callee.split(".", 1)[1]
                return f"math.{fn_name}({', '.join(args)})"
            if expr.operands[0].kind == "member" and expr.operands[0].raw == "push" and len(expr.operands[0].operands) == 1:
                target_obj = self._emit_expr(expr.operands[0].operands[0])
                return f"{target_obj}.append({', '.join(args)})"
            return f"{self._emit_expr(expr.operands[0])}({', '.join(args)})"

        return expr.raw or "None"
