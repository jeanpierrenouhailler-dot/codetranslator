"""Python from the IR of an R program (languages/r): R's semantics kept by the helpers of rrt.py.

The front end (languages/r/lower.py) has already written every operation of R as a call to the helper that does it
(operator "r" of the IR); this generator writes the Python of those calls, of the statements and of the functions, and
copies into the module the helpers it uses, so that the module runs without codetranslator.
"""

from __future__ import annotations

from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRImport, IRModule, IRStatement

from .from_ruby import python_string, runtime_code

_RUNTIME = Path(__file__).with_name("rrt.py")
_HELPER_PREFIXES = ("_r_", "_R", "_NA")
# Precedences of the Python written here.
_LAMBDA, _COND, _OR, _AND, _NOT, _COMPARE, _ATOM = 1, 2, 3, 4, 5, 6, 20


def _form(e: IRExpression) -> str | None:
    return e.raw if e.kind == "call" and e.operator == "form" else None


class RPythonGenerator:
    def __init__(self) -> None:
        self.helpers: set[str] = set()
        self.diagnostics: list[Diagnostic] = []
        self.nested: dict[str, IRFunction] = {}

    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        self.helpers = set()
        self.nested = {fn.id: fn for fn in module.functions if not fn.exported}
        lines: list[str] = []
        for comment in module.comments:
            lines.append(f"# {comment}".rstrip() if comment else "#")
        if module.comments:
            lines.append("")
        imports = []
        for imp in module.imports:
            if imp.target_specifier is None:
                self.diagnostics.append(Diagnostic("IMPORT_NOT_RESOLVED", f"source() : fichier {imp.source} non résolu.",
                                                   DiagnosticSeverity.ERROR, "python-gen", imp.location))
                continue
            imports.append(self.emit_import(imp))
        functions: list[str] = []
        for fn in module.functions:
            if fn.exported:
                functions.extend(["", "", *self.function(fn, 0)])
        program: list[str] = []
        for stmt in module.statements:
            program.extend(self.statement(stmt, 0))
        if program:
            # An uncaught error: « Error: … » and « Execution halted » on the error stream, then the exit status 1, as Rscript.
            program.insert(0, f"{self.helper('_r_sys')}.excepthook = {self.helper('_r_uncaught')}")
        if functions or program:
            self.helper("_RVec")  # the conformance harness builds R's values with the classes of the program
            self.helper("_RList")
            self.helper("_NA")
        runtime: list[str] = []
        std: list[str] = []
        if self.helpers:
            code = runtime_code(self.helpers, _RUNTIME)
            std = [line for line in code.splitlines() if line.startswith(("import ", "from "))]
            body = "\n".join(line for line in code.splitlines() if not line.startswith(("import ", "from "))).strip("\n")
            runtime = ["", "", "# --- Sémantique de R 4.5, reproduite par la traduction (codetranslator) ---", "", "", body,
                       "", "", "# --- Fin de la sémantique de R ---"]
        header = std + ([""] if std and imports else []) + imports
        tail = functions
        if program:
            tail += ["", "", *program]
        text = "\n".join(lines + header + runtime + tail).strip("\n")
        return text + "\n" if text else "", self.diagnostics

    def emit_import(self, imp: IRImport) -> str:
        spec = imp.target_specifier or ""
        if not imp.bindings:
            return f"import {spec}  # noqa: F401 (source() : ses définitions sont chargées)"
        return f"from {spec} import {', '.join(b.local_name for b in imp.bindings)}"  # the Python names of the R names

    def helper(self, name: str) -> str:
        self.helpers.add(name)
        return name

    # -- functions ------------------------------------------------------------------------------------
    def function(self, fn: IRFunction, indent: int) -> list[str]:
        pad = "    " * indent
        params = []
        for p in fn.parameters:
            if p.is_variadic:
                params.append(f"*{p.name}")
            elif p.default_value is not None:
                params.append(f"{p.name}={self.expr(p.default_value)}")
            else:
                params.append(p.name)
        body: list[str] = []
        for stmt in fn.body:
            body.extend(self.statement(stmt, indent + 1))
        return [f"{pad}def {fn.name}({', '.join(params)}):", *(body or [f"{pad}    pass"])]

    # -- statements -----------------------------------------------------------------------------------
    def block(self, stmts: tuple[IRStatement, ...] | list[IRStatement], indent: int) -> list[str]:
        out: list[str] = []
        for stmt in stmts:
            out.extend(self.statement(stmt, indent))
        return out or ["    " * indent + "pass"]

    def statement(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        kind = stmt.kind
        if kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            return [f"{pad}{stmt.target.raw} = {self.expr(stmt.expression)}"]
        if kind == "expression" and stmt.expression is not None:
            e = stmt.expression
            if _form(e) == "def":
                fn = self.nested[e.operands[1].raw]
                return self.function(fn, indent)
            return [f"{pad}{self.expr(e)}"]
        if kind == "return" and stmt.return_stmt is not None:
            value = stmt.return_stmt.value
            return [f"{pad}return" if value is None else f"{pad}return {self.expr(value)}"]
        if kind == "break":
            return [f"{pad}break"]
        if kind == "continue":
            return [f"{pad}continue"]
        if kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if {self.expr(c.test)}:", *self.block(c.consequent, indent + 1)]
            alternate = c.alternate
            while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None:
                nested = alternate[0].condition_stmt
                lines += [f"{pad}elif {self.expr(nested.test)}:", *self.block(nested.consequent, indent + 1)]
                alternate = nested.alternate
            if alternate:
                lines += [f"{pad}else:", *self.block(alternate, indent + 1)]
            return lines
        if kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            if lp.loop_kind == "foreach" and lp.iterable is not None:
                return [f"{pad}for {lp.binding_name} in {self.expr(lp.iterable)}:", *self.block(lp.body, indent + 1)]
            assert lp.condition is not None
            test = "True" if lp.condition.kind == "literal" and lp.condition.raw == "true" else self.expr(lp.condition)
            return [f"{pad}while {test}:", *self.block(lp.body, indent + 1)]
        if kind == "exception" and stmt.exception_stmt is not None:
            return self.exception(stmt, indent)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Instruction IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", stmt.location))
        return [f"{pad}# UNSUPPORTED: {kind}"]

    def exception(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        ex = stmt.exception_stmt
        assert ex is not None
        caught = []
        for clause in ex.catch_body:
            handler = clause.exception_stmt
            assert handler is not None and handler.error_type is not None
            caught.append(handler.error_type.type_args[0].name)
        body = self.block(ex.try_body, indent + 1)
        if "_RWarning" in caught:
            # tryCatch(…, warning = …): a warning stops the protected expression, which runs inside this with.
            body = [f"{pad}    with {self.helper('_r_catch_warnings')}():", *("    " + line for line in body)]
        lines = [f"{pad}try:", *body]
        for clause in ex.catch_body:
            handler = clause.exception_stmt
            assert handler is not None and handler.error_type is not None
            name = self.helper(handler.error_type.type_args[0].name)
            binding = f" as {handler.binding_name}" if handler.binding_name else ""
            lines += [f"{pad}except {name}{binding}:", *self.block(handler.catch_body, indent + 1)]
        if ex.finally_body:
            lines += [f"{pad}finally:", *self.block(ex.finally_body, indent + 1)]
        return lines

    # -- expressions ----------------------------------------------------------------------------------
    def operand(self, e: IRExpression, outer: int) -> str:
        text, level = self.emit(e)
        return f"({text})" if level < outer else text

    def expr(self, e: IRExpression) -> str:
        return self.emit(e)[0]

    def emit(self, e: IRExpression) -> tuple[str, int]:
        kind = e.kind
        if kind == "literal":
            return self.literal(e), _ATOM
        if kind == "identifier":
            if e.raw.startswith(_HELPER_PREFIXES):
                self.helper(e.raw)
            return e.raw, _ATOM
        if kind == "binary":
            left, right = e.operands
            return f"{self.operand(left, _COMPARE + 1)} {e.operator} {self.operand(right, _COMPARE + 1)}", _COMPARE
        if kind == "conditional":
            test, then, otherwise = e.operands
            return f"{self.operand(then, _COND + 1)} if {self.operand(test, _COND + 1)} else {self.operand(otherwise, _COND)}", _COND
        if kind == "call" and e.operator == "r":
            args = [self.argument(a) for a in e.operands[1:]]
            return f"{self.helper(e.raw)}({', '.join(args)})", _ATOM
        if kind == "call" and e.operator == "fn":
            callee, *rest = e.operands
            return f"{self.operand(callee, _ATOM)}({', '.join(self.argument(a) for a in rest)})", _ATOM
        if kind == "call" and e.operator == "form":
            return self.form(e)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Expression IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def argument(self, e: IRExpression) -> str:
        form = _form(e)
        if form == "kw":
            return f"{e.operands[1].raw}={self.expr(e.operands[2])}"
        if form == "star":
            return f"*{self.operand(e.operands[1], _ATOM)}"
        return self.expr(e)

    def form(self, e: IRExpression) -> tuple[str, int]:
        form = e.raw
        args = e.operands[1:]
        if form == "lambda":
            count = int(args[-1].raw)
            params = []
            for p in args[:count]:
                if _form(p) == "default":
                    params.append(f"{p.operands[1].raw}={self.expr(p.operands[2])}")
                else:
                    params.append(p.raw)
            body = self.expr(args[-2])
            return (f"lambda {', '.join(params)}: {body}" if params else f"lambda: {body}"), _LAMBDA
        if form == "tuple":
            items = [self.expr(a) for a in args]
            return "(" + ", ".join(items) + ("," if len(items) == 1 else "") + ")", _ATOM
        if form == "list":
            return "[" + ", ".join(self.expr(a) for a in args) + "]", _ATOM
        if form == "walrus":
            return f"({args[0].raw} := {self.expr(args[1])})", _ATOM
        if form in ("kw", "star"):
            return self.argument(e), _ATOM
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Forme IR non générée en Python : {form}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def literal(self, e: IRExpression) -> str:
        kind = e.literal_type
        if kind == "null":
            return "None"
        if kind == "bool":
            return "True" if e.raw == "true" else "False"
        if kind == "int":
            return e.raw
        if kind == "float":
            return e.raw
        return python_string(e.raw)


def generate_python_from_r(module: IRModule) -> tuple[str, list[Diagnostic]]:
    return RPythonGenerator().generate(module)
