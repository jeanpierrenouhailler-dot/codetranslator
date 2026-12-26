"""Python from the IR of a MATLAB program (languages/matlab): MATLAB's semantics, as GNU Octave 9 runs it, kept by mrt.py.

The front end (languages/matlab/lower.py) has already written every operation of MATLAB as a call to the helper that
does it (operator "r" of the IR); this generator writes the Python of those calls, of the statements and of the
functions, and copies into the module the helpers it uses, so that the module runs without codetranslator.
"""

from __future__ import annotations

from pathlib import Path

from engine.diagnostics.models import Diagnostic
from engine.ir.schema import IRExpression, IRFunction, IRModule, IRStatement

from .from_r import RPythonGenerator
from .from_ruby import runtime_code

_RUNTIME = Path(__file__).with_name("mrt.py")
_HELPER_PREFIXES = ("_m_", "_M")
_ATOM = 20


class MatlabPythonGenerator(RPythonGenerator):
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        self.helpers = set()
        self.nested = {}
        lines: list[str] = []
        for comment in module.comments:
            lines.append(f"# {comment}".rstrip() if comment else "#")
        if module.comments:
            lines.append("")
        imports = [self.emit_import(imp) for imp in module.imports]
        functions: list[str] = []
        for fn in module.functions:
            functions.extend(["", "", *self.function(fn, 0)])
        program: list[str] = []
        for stmt in module.statements:
            program.extend(self.statement(stmt, 0))
        entry: list[str] = []
        for stmt in module.entry_statements:
            entry.extend(self.statement(stmt, 1))
        # An uncaught error: « error: … » on the error stream, then the exit status 1, as octave-cli.
        hook = f"{self.helper('_m_main')}()" if program or entry else ""
        if program and not entry:  # a script; a function file sets the hook only when it runs as the program
            program.insert(0, hook)
        if entry:
            program += ([""] if program else []) + ['if __name__ == "__main__":', "    " + hook, *entry]
        if functions or program:
            for name in ("_MArray", "_MCell", "_MStruct", "_MFunc", "_MError"):
                self.helper(name)  # the conformance harness builds MATLAB's values with the classes of the program
        runtime: list[str] = []
        std: list[str] = []
        if self.helpers:
            code = runtime_code(self.helpers, _RUNTIME)
            std = [line for line in code.splitlines() if line.startswith(("import ", "from "))]
            body = "\n".join(line for line in code.splitlines() if not line.startswith(("import ", "from "))).strip("\n")
            runtime = ["", "", "# --- Sémantique de MATLAB (comme GNU Octave 9), reproduite par la traduction (codetranslator) ---", "",
                       "", body, "", "", "# --- Fin de la sémantique de MATLAB ---"]
        header = std + ([""] if std and imports else []) + imports
        tail = functions
        if program:
            tail += ["", "", *program]
        text = "\n".join(lines + header + runtime + tail).strip("\n")
        return text + "\n" if text else "", self.diagnostics

    def function(self, fn: IRFunction, indent: int) -> list[str]:
        pad = "    " * indent
        params = []
        variadic = any(p.is_variadic for p in fn.parameters)
        for p in fn.parameters:
            if p.is_variadic:
                params.append(f"*{p.name}")
            elif p.name == "nargout" and not variadic:
                params.append("*")
                params.append(f"nargout={self.expr(p.default_value)}" if p.default_value is not None else "nargout")
            elif p.default_value is not None:
                params.append(f"{p.name}={self.expr(p.default_value)}")
            else:
                params.append(p.name)
        body: list[str] = []
        for stmt in fn.body:
            body.extend(self.statement(stmt, indent + 1))
        decorator = []
        if fn.return_type is not None and fn.return_type.name == "_m_frame":
            decorator = [f"{pad}@{self.helper('_m_frame')}"]
        return [*decorator, f"{pad}def {fn.name}({', '.join(params)}):", *(body or [f"{pad}    pass"])]

    def exception(self, stmt: IRStatement, indent: int) -> list[str]:
        """try … catch err: an error of MATLAB, or Python's RecursionError (Octave's max_recursion_depth)."""
        pad = "    " * indent
        ex = stmt.exception_stmt
        assert ex is not None
        lines = [f"{pad}try:", *self.block(ex.try_body, indent + 1)]
        for clause in ex.catch_body:
            handler = clause.exception_stmt
            assert handler is not None
            error = self.helper("_MError")
            binding = f" as {handler.binding_name}" if handler.binding_name else ""
            lines += [f"{pad}except ({error}, RecursionError){binding}:", *self.block(handler.catch_body, indent + 1)]
        return lines

    def emit(self, e: IRExpression) -> tuple[str, int]:
        if e.kind == "identifier":
            if e.raw.startswith(_HELPER_PREFIXES):
                self.helper(e.raw)
            return e.raw, _ATOM
        return super().emit(e)


def generate_python_from_matlab(module: IRModule) -> tuple[str, list[Diagnostic]]:
    return MatlabPythonGenerator().generate(module)
