"""IR lowered from Perl -> Python that behaves like the Perl program.

The IR keeps Perl's operations (languages/perl/lower.py): a call with the operator "pl" is an operation of
Perl, written here as plain Python where the types proven by the lowering make Perl and Python agree
(a comparison of numbers, an array's length, a string known to be one), and everywhere else as a call to
the helpers of languages/python/plrt.py, copied into the module (only those it uses), which reproduce
Perl's conversions, numbers, built-in functions and error messages.
"""

from __future__ import annotations

from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRImport, IRModule, IRStatement
from languages.perl.names import python_function_name
from languages.perl.regex import flag_names
from languages.python.from_ruby import _escape, python_string, runtime_code

_RUNTIME = Path(__file__).with_name("plrt.py")
# Python precedence, low to high.
_LAMBDA, _TERNARY, _OR, _AND, _NOT, _COMPARE, _ADD, _MUL, _UNARY, _POWER, _ATOM = 0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 15
_NUMBERS = ("int", "num", "bool")
_PLAIN_COMPARE = {"num_eq": "==", "num_ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
# Operations that build a new list: `[*x]` around one of them copies for nothing.
_FRESH = {"sort", "map", "map_list", "grep", "grep_match", "split", "reverse", "splice", "uniq", "match_list", "match_all",
          "repeat_list", "assign_list", "list"}
# Helpers that read a list without keeping or changing it: `[*a]` can be `a`.
_READERS = {"sort", "join", "reverse", "reduce", "grep_match", "interp_list", "range"}
_STRING_COMPARE = {"str_eq": "==", "str_ne": "!=", "str_lt": "<", "str_le": "<=", "str_gt": ">", "str_ge": ">="}


def _type(e: IRExpression | None) -> str:
    return e.value_type.name if e is not None and e.value_type else "any"


def _is(e: IRExpression, op: str) -> bool:
    return e.kind == "call" and e.operator == "pl" and e.raw == op


class PerlPythonGenerator:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.helpers: set[str] = set()
        self.updates: list[list[str] | None] = []  # for each enclosing loop: what `continue` runs first (C-style for)
        self.file_used = False

    # -- module ----------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        self.helpers = set()
        self.file_used = False
        lines: list[str] = []
        for comment in module.comments:
            lines.append(f"# {comment}".rstrip() if comment else "#")
        if module.comments:
            lines.append("")
        imports = []
        for imp in module.imports:
            if imp.target_specifier is None:
                self.diagnostics.append(Diagnostic("IMPORT_NOT_RESOLVED", f"use : module {imp.source} non résolu.",
                                                   DiagnosticSeverity.ERROR, "python-gen", imp.location))
                continue
            imports.append(self.emit_import(imp))
        functions: list[str] = []
        for fn in module.functions:
            functions.extend(["", "", *self.function(fn)])
        constants = [f"{c.name} = {self.expr(c.value)}" for c in module.constants]
        program: list[str] = []
        for variable in module.variables:  # the file's variables that subs read: they exist before any sub is called
            program.append(f"{variable.name} = {'[]' if variable.type_ref and variable.type_ref.name == 'list' else 'None'}")
        for stmt in module.statements:
            program.extend(self.statement(stmt, 0))
        entry: list[str] = []
        if module.entry_statements:
            entry = ["", "", 'if __name__ == "__main__":']
            for stmt in module.entry_statements:
                entry.extend(self.statement(stmt, 1))
        if program or entry:
            # An uncaught die: its message, then the exit status 255, as Perl's.
            program.insert(0, f"{self.helper('_pl_sys')}.excepthook = {self.helper('_pl_uncaught')}")
        runtime: list[str] = []
        std: list[str] = []
        if self.helpers:
            code = runtime_code(self.helpers, _RUNTIME)
            std = [line for line in code.splitlines() if line.startswith("import ")]
            body = "\n".join(line for line in code.splitlines() if not line.startswith("import ")).strip("\n")
            runtime = ["", "", "# --- Sémantique de Perl 5, reproduite par la traduction (codetranslator) ---", "", "", body]
        header = std + ([""] if std and imports else []) + imports
        if self.file_used:
            header += ["", f"_PL_FILE = {python_string(module.path)}  # le fichier Perl d'origine, pour les messages d'erreur"]
        tail = ((["", ""] + constants) if constants else []) + ((["", ""] + program) if program else []) + entry
        text = "\n".join(lines + header + functions + runtime + tail).strip("\n")
        return text + "\n" if text else "", self.diagnostics

    def emit_import(self, imp: IRImport) -> str:
        spec = imp.target_specifier or ""
        if imp.import_kind == "namespace":
            return f"import {spec} as {imp.alias}"
        if imp.import_kind == "side_effect" or not imp.bindings:
            return f"import {spec}  # noqa: F401 (son code s'exécute au chargement, comme use)"
        names = ", ".join(python_function_name(b.name) for b in imp.bindings)
        return f"from {spec} import {names}"

    def helper(self, name: str) -> str:
        self.helpers.add(name)
        return name

    # -- functions -----------------------------------------------------------------------------------
    def function(self, fn: IRFunction) -> list[str]:
        params = []
        for p in fn.parameters:
            if p.is_variadic:
                params.append(f"*{p.name}")
            elif p.default_value is not None:
                params.append(f"{p.name}={self.expr(p.default_value)}")
            else:
                params.append(p.name)
        lines = [f"def {fn.name}({', '.join(params)}):"]
        body = []
        for stmt in fn.body:
            body.extend(self.statement(stmt, 1))
        return lines + (body or ["    pass"])

    # -- statements ----------------------------------------------------------------------------------
    def block(self, stmts: tuple[IRStatement, ...] | list[IRStatement], indent: int) -> list[str]:
        out: list[str] = []
        for stmt in stmts:
            out.extend(self.statement(stmt, indent))
        return out or ["    " * indent + "pass"]

    def statement(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        kind = stmt.kind
        if kind == "declaration" and stmt.variable_decl is not None:
            return [f"{pad}global {stmt.variable_decl.name}"]
        if kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            return [f"{pad}{self.assignment(stmt.target, stmt.expression)}"]
        if kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self.expression_statement(stmt.expression)}"]
        if kind == "return" and stmt.return_stmt is not None:
            value = stmt.return_stmt.value
            return [f"{pad}return" if value is None else f"{pad}return {self.expr(value)}"]
        if kind == "break":
            return [f"{pad}break"]
        if kind == "continue":
            update = self.updates[-1] if self.updates else None
            return [*(f"{pad}{line}" for line in update or []), f"{pad}continue"]
        if kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if {self.test(c.test)}:", *self.block(c.consequent, indent + 1)]
            alternate = c.alternate
            while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None:
                nested = alternate[0].condition_stmt
                lines += [f"{pad}elif {self.test(nested.test)}:", *self.block(nested.consequent, indent + 1)]
                alternate = nested.alternate
            if alternate:
                lines += [f"{pad}else:", *self.block(alternate, indent + 1)]
            return lines
        if kind == "loop" and stmt.loop_stmt is not None:
            return self.loop(stmt, indent)
        if kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            die = self.helper("_PlDie")
            lines = [f"{pad}try:", *self.block(ex.try_body, indent + 1), f"{pad}except {die} as _pl_error:"]
            lines.append(f"{pad}    {ex.binding_name} = _pl_error.value")
            if ex.catch_body:
                lines += self.block(ex.catch_body, indent + 1)
            return lines
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Instruction IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", stmt.location))
        return [f"{pad}# UNSUPPORTED: {kind}"]

    def loop(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        lp = stmt.loop_stmt
        assert lp is not None
        if lp.loop_kind == "foreach" and lp.iterable is not None:
            self.updates.append(None)
            try:
                return [f"{pad}for {lp.binding_name} in {self.iterable(lp.iterable)}:", *self.block(lp.body, indent + 1)]
            finally:
                self.updates.pop()
        if lp.condition is None:
            return [f"{pad}# UNSUPPORTED: boucle"]
        head = f"{pad}while {self.test(lp.condition)}:"
        update = [self.statement(lp.update_stmt, 0)[0]] if lp.update_stmt is not None else None
        self.updates.append(update)
        try:
            body = [line for s in lp.body for line in self.statement(s, indent + 1)]
        finally:
            self.updates.pop()
        if update:
            ends = lp.body and lp.body[-1].kind in ("break", "continue", "return")
            if not ends:
                body += [f"{pad}    {line}" for line in update]
        return [head, *(body or [f"{pad}    pass"])]

    def assignment(self, target: IRExpression, value: IRExpression) -> str:
        if target.kind == "array":
            names = [f"*{o.operands[1].raw}" if _is(o, "spread") else o.raw for o in target.operands]
            left = names[0] + "," if len(names) == 1 else ", ".join(names)
            right = ", ".join(self.expr(v) for v in value.operands) if value.kind == "array" else self.expr(value)
            return f"{left} = {right}"
        return f"{target.raw} = {self.expr(value)}"

    def expression_statement(self, e: IRExpression) -> str:
        """An operation whose value is not used: an array that grows is list.append."""
        if _is(e, "push") and len(e.operands) == 3:
            array, value = e.operands[1], e.operands[2]
            if _is(value, "spread"):
                return f"{self.operand(array, _ATOM)}.extend({self.expr(value.operands[1])})"
            return f"{self.operand(array, _ATOM)}.append({self.expr(value)})"
        if _is(e, "push") and len(e.operands) > 3:
            return f"{self.operand(e.operands[1], _ATOM)}.extend([{self.arguments(list(e.operands[2:]))}])"
        if _is(e, "clear"):
            return f"{self.operand(e.operands[1], _ATOM)}.clear()"
        return self.expr(e)

    def iterable(self, e: IRExpression) -> str:
        """What a for or a comprehension goes through: an array as it is, a range of integer literals as range()."""
        if _is(e, "list") and len(e.operands) == 2 and _is(e.operands[1], "spread"):
            return self.iterable(e.operands[1].operands[1])
        if _is(e, "range"):
            low, high = e.operands[1], e.operands[2]
            if all(o.kind == "literal" and o.literal_type == "int" for o in (low, high)):
                return f"range({low.raw}, {int(high.raw) + 1})"
        return self.expr(e)

    # -- expressions ------------------------------------------------------------------------------------
    def test(self, e: IRExpression) -> str:
        return self.truth(e, _LAMBDA)

    def truth(self, e: IRExpression, outer: int) -> str:
        """A condition: Perl's truth (undef, 0, "" and "0" are false), written as plainly as the types allow."""
        if _is(e, "not"):
            return self.wrap(f"not {self.truth(e.operands[1], _NOT)}", _NOT, outer)
        if _is(e, "and") or _is(e, "or"):
            word, level = ("and", _AND) if e.raw == "and" else ("or", _OR)
            return self.wrap(f"{self.truth(e.operands[1], level)} {word} {self.truth(e.operands[2], level + 1)}", level, outer)
        if _is(e, "walrus"):
            assign = f"({e.operands[1].raw} := {self.expr(e.operands[2])})"
            return assign if _type(e.operands[2]) == "bool" else f"{self.helper('_pl_t')}{assign}"
        if _type(e) == "bool":
            return self.operand(e, outer)
        if e.kind == "literal" and e.literal_type == "int":
            return "True" if int(e.raw) else "False"
        if _is(e, "len"):
            return self.operand(e.operands[1], outer)  # a non-empty list is true
        return f"{self.helper('_pl_t')}({self.expr(e)})"

    def wrap(self, text: str, level: int, outer: int) -> str:
        return f"({text})" if level < outer else text

    def operand(self, e: IRExpression, outer: int) -> str:
        text, level = self.emit(e)
        return f"({text})" if level < outer else text

    def expr(self, e: IRExpression) -> str:
        return self.emit(e)[0]

    def emit(self, e: IRExpression) -> tuple[str, int]:
        kind = e.kind
        if kind == "literal":
            return self.literal(e)
        if kind == "identifier":
            if e.operator == "plfile":
                self.file_used = True
                return "_PL_FILE", _ATOM
            return e.raw, _ATOM
        if kind == "array":
            return "[" + ", ".join(self.expr(o) for o in e.operands) + "]", _ATOM
        if kind == "conditional":
            test, yes, no = e.operands
            return f"{self.operand(yes, _OR)} if {self.truth(test, _OR)} else {self.operand(no, _TERNARY)}", _TERNARY
        if kind == "call" and e.operator == "fn":
            return f"{e.operands[0].raw}({self.arguments(list(e.operands[1:]))})", _ATOM
        if kind == "call" and e.operator == "pl":
            return self.operation(e.raw, list(e.operands[1:]), e)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Expression IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def literal(self, e: IRExpression) -> tuple[str, int]:
        if e.literal_type == "null":
            return "None", _ATOM
        if e.literal_type == "bool":
            return ("True" if e.raw == "true" else "False"), _ATOM
        if e.literal_type == "string" and e.operator == "bytes":  # the bytes of a UTF-8 text, as Perl reads them
            return f"{self.helper('_pl_b')}({python_string(e.raw.encode('latin-1').decode('utf-8', 'surrogateescape'))})", _ATOM
        if e.literal_type == "string":
            return python_string(e.raw), _ATOM
        if e.raw in ("inf", "-inf", "nan"):
            return f"{'-' if e.raw.startswith('-') else ''}{self.helper('_pl_math')}.{e.raw.lstrip('-')}", _UNARY
        return e.raw, _UNARY if e.raw.startswith("-") else _ATOM

    def arguments(self, args: list[IRExpression]) -> str:
        return ", ".join(self.argument(a) for a in args)

    def argument(self, a: IRExpression) -> str:
        if _is(a, "spread"):
            return f"*{self.operand(a.operands[1], _ATOM)}"
        return self.expr(a)

    def call_helper(self, name: str, args: list[IRExpression]) -> tuple[str, int]:
        if name in _READERS:
            args = [self.unwrapped(a) for a in args]
        return f"{self.helper('_pl_' + name)}({self.arguments(args)})", _ATOM

    def unwrapped(self, e: IRExpression) -> IRExpression:
        """[*x], read only: x itself."""
        if _is(e, "list") and len(e.operands) == 2 and _is(e.operands[1], "spread"):
            return e.operands[1].operands[1]
        return e

    def operation(self, op: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        if op == "list":
            if len(args) == 1 and _is(args[0], "spread") and args[0].operands[1].kind == "call" and args[0].operands[1].operator == "pl" \
                    and args[0].operands[1].raw in _FRESH:
                return self.emit(args[0].operands[1])
            return "[" + self.arguments(args) + "]", _ATOM
        if op == "spread":  # outside a list or a call: the list itself
            return self.emit(args[0])
        if op == "len":
            return f"len({self.expr(args[0])})", _ATOM
        if op == "last_index":
            return f"len({self.expr(args[0])}) - 1", _ADD
        if op == "is_defined":
            return f"{self.operand(args[0], _COMPARE + 1)} is not None", _COMPARE
        if op == "not":
            return f"not {self.truth(args[0], _NOT)}", _NOT
        if op in ("and", "or", "dor"):
            left, right = args
            if op != "dor" and _type(left) == _type(right) == "bool":
                word, level = ("and", _AND) if op == "and" else ("or", _OR)
                return f"{self.operand(left, level)} {word} {self.operand(right, level + 1)}", level
            return f"{self.helper('_pl_' + op)}({self.expr(left)}, lambda: {self.expr(right)})", _ATOM
        if op in _PLAIN_COMPARE:
            if all(_type(a) in _NUMBERS for a in args):
                return f"{self.operand(args[0], _COMPARE + 1)} {_PLAIN_COMPARE[op]} {self.operand(args[1], _COMPARE + 1)}", _COMPARE
            return self.call_helper(op, args)
        if op in _STRING_COMPARE:
            if all(_type(a) == "str" for a in args):
                return f"{self.operand(args[0], _COMPARE + 1)} {_STRING_COMPARE[op]} {self.operand(args[1], _COMPARE + 1)}", _COMPARE
            return self.call_helper(op, args)
        if op == "cat":
            if all(_type(a) == "str" for a in args):
                return " + ".join(self.operand(a, _ADD + 1) for a in args), _ADD
            return self.call_helper(op, args)
        if op == "interp":
            return self.interpolation(args), _ATOM
        if op == "regex":
            pattern, flags = args
            names = " | ".join(f"{self.helper('_pl_re')}.{n}" for n in ["ASCII", *flag_names(int(flags.raw))])
            return f"{self.helper('_pl_re')}.compile({self.expr(pattern)}, {names})", _ATOM
        if op == "lambda":
            *params, body = args
            return f"lambda {', '.join(p.raw for p in params)}: {self.expr(body)}", _LAMBDA
        if op in ("map", "map_list", "grep", "first", "any", "all", "none"):
            return self.comprehension(op, args)
        if op == "item0":
            return f"{self.operand(args[0], _ATOM)}[0]", _ATOM
        if op == "to_list":
            return f"list({self.expr(args[0])})", _ATOM
        if op == "clear":
            return f"{self.operand(args[0], _ATOM)}.clear()", _ATOM
        if op == "walrus":
            return f"({args[0].raw} := {self.expr(args[1])})", _ATOM
        if op == "range":
            return self.call_helper("range", args)
        return self.call_helper(op, args)

    def comprehension(self, op: str, args: list[IRExpression]) -> tuple[str, int]:
        fn, items = args
        *params, body = fn.operands[1:]
        name = params[0].raw
        source = self.iterable(items)
        if op == "map":
            return f"[{self.expr(body)} for {name} in {source}]", _ATOM
        if op == "map_list":
            return f"[_pl_item for {name} in {source} for _pl_item in {self.operand(body, _OR)}]", _ATOM
        if op == "grep":
            return f"[{name} for {name} in {source} if {self.truth(body, _OR)}]", _ATOM
        if op == "first":
            return f"next(({name} for {name} in {source} if {self.truth(body, _OR)}), None)", _ATOM
        inner = f"{self.truth(body, _OR)} for {name} in {source}"
        if op == "none":
            return f"not any({inner})", _NOT
        return f"{op}({inner})", _ATOM

    def to_s(self, e: IRExpression) -> str:
        return self.expr(e) if _type(e) == "str" else f"{self.helper('_pl_s')}({self.expr(e)})"

    def interpolation(self, parts: list[IRExpression]) -> str:
        pieces = []
        for part in parts:
            if part.kind == "literal" and part.literal_type == "string" and part.operator != "bytes":
                pieces.append(_escape(part.raw, braces=True))
                continue
            if part.operator == "bytes":
                return f"{self.helper('_pl_cat')}({', '.join(self.expr(p) for p in parts)})"
            code = self.to_s(part)
            if any(c in code for c in "\"'\\{}:!"):  # what an f-string expression of Python 3.11 cannot hold
                return f"{self.helper('_pl_cat')}({', '.join(self.expr(p) for p in parts)})"
            pieces.append("{" + code + "}")
        return 'f"' + "".join(pieces) + '"'


__all__ = ["PerlPythonGenerator"]
