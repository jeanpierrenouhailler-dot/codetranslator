"""IR lowered from Ruby -> Python that behaves like the Ruby program.

The IR keeps Ruby's operations (languages/ruby/lower.py). Where the types proven by the lowering make
Ruby and Python agree (integers added, strings compared, a counter in a range), this generator writes
plain Python; everywhere else it calls the helpers of languages/python/rbrt.py, copied into the module
(only those it uses), which reproduce Ruby's results and error messages.
"""

from __future__ import annotations

import ast
import json
from functools import lru_cache
from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRImport, IRModule, IRStatement
from languages.ruby.names import RESERVED, python_function_name

_RUNTIME = Path(__file__).with_name("rbrt.py")
# Python precedence, low to high.
_LAMBDA, _TERNARY, _OR, _AND, _NOT, _COMPARE, _ADD, _MUL, _UNARY, _POWER, _ATOM = 0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 15
_RAISE = {"Exception": "Exception"}
_RESCUE = {"StandardError": "Exception", "Exception": "Exception", "Math::DomainError": "_RbDomainError"}
_NUMERIC = ("int", "float")
_HELPED_METHODS = {
    "to_i": "_rb_to_i", "to_f": "_rb_to_f", "abs": "_rb_abs", "even?": "_rb_even", "odd?": "_rb_odd", "zero?": "_rb_zero",
    "positive?": "_rb_positive", "negative?": "_rb_negative", "floor": "_rb_floor", "ceil": "_rb_ceil", "upcase": "_rb_upcase",
    "downcase": "_rb_downcase", "capitalize": "_rb_capitalize", "strip": "_rb_strip", "reverse": "_rb_reverse", "chars": "_rb_chars",
    "split": "_rb_split", "include?": "_rb_include", "start_with?": "_rb_start_with", "end_with?": "_rb_end_with", "first": "_rb_first",
    "last": "_rb_last", "push": "_rb_push", "append": "_rb_append", "pop": "_rb_pop", "shift": "_rb_shift", "sort": "_rb_sort",
    "max": "_rb_max", "min": "_rb_min", "sum": "_rb_sum", "uniq": "_rb_uniq", "join": "_rb_join", "message": "_rb_message",
    "dup": "_rb_dup", "to_a": "_rb_to_a", "inspect": "_rb_inspect", "count": "_rb_count", "round": "_rb_round", "<<": "_rb_shovel",
    "[]": "_rb_index", "[]=": "_rb_store", "===": "_rb_case_eq", "length": "_rb_length", "size": "_rb_size", "empty?": "_rb_empty",
    "class": "_rb_class", "fetch": "_rb_fetch",
}
_OPERATORS = {"+": "_rb_add", "-": "_rb_sub", "*": "_rb_mul", "/": "_rb_div", "%": "_rb_mod", "**": "_rb_pow",
              "<": "_rb_lt", "<=": "_rb_le", ">": "_rb_gt", ">=": "_rb_ge", "==": "_rb_eq"}


@lru_cache(maxsize=4)
def _chunks(runtime: Path = _RUNTIME) -> tuple[list[str], dict[str, int], list[tuple[str, set[str]]]]:
    """The top-level definitions of a runtime file (rbrt.py, plrt.py): their order, the names each defines, the names each uses."""
    source = runtime.read_text(encoding="utf-8")
    tree = ast.parse(source)
    lines = source.splitlines()
    chunks: list[tuple[str, set[str]]] = []
    owner: dict[str, int] = {}
    order: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # the docstring of the file
        decorators = getattr(node, "decorator_list", None) or []
        start = (decorators[0].lineno if decorators else node.lineno) - 1
        while start > 0 and lines[start - 1].startswith("#") and not lines[start - 1].startswith("# --") and not lines[start - 1].startswith("# ruff"):
            start -= 1
        text = "\n".join(lines[start:node.end_lineno])
        defined: set[str] = set()
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Import):
            defined.update(alias.asname or alias.name for alias in node.names)
        elif isinstance(node, ast.Assign):
            defined.update(t.id for t in node.targets if isinstance(t, ast.Name))
            if not defined:  # X.__name__ = …: part of the definition of X
                first = node.targets[0]
                assert isinstance(first, ast.Attribute) and isinstance(first.value, ast.Name)
                index = owner[first.value.id]
                chunks[index] = (chunks[index][0] + "\n" + text, chunks[index][1])
                continue
        uses = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | \
            {n.value.id for n in ast.walk(node) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
        for name in defined:
            owner[name] = len(chunks)
            order.append(name)
        chunks.append((text, uses))
    return order, owner, chunks


def runtime_code(needed: set[str], runtime: Path | tuple[Path, ...] = _RUNTIME) -> str:
    """The definitions of the runtime file that `needed` uses, directly or not, in the order of the file. Several
    files (jrt.py, then dnrt.py which builds on it) are read as one, in their order."""
    owner: dict[str, int] = {}
    chunks: list[tuple[str, set[str]]] = []
    for path in runtime if isinstance(runtime, tuple) else (runtime,):
        _, own, parts = _chunks(path)
        owner.update({name: index + len(chunks) for name, index in own.items()})
        chunks += parts
    wanted: set[int] = set()
    todo = [owner[n] for n in needed if n in owner]
    while todo:
        index = todo.pop()
        if index in wanted:
            continue
        wanted.add(index)
        todo.extend(owner[u] for u in chunks[index][1] if u in owner and owner[u] not in wanted)
    imports = [chunks[i][0] for i in sorted(wanted) if chunks[i][0].startswith("import ")]
    others = [chunks[i][0] for i in sorted(wanted) if not chunks[i][0].startswith("import ")]
    return "\n".join(imports) + ("\n\n\n" if imports and others else "") + "\n\n\n".join(others)


def python_string(text: str) -> str:
    """A Python string literal for any text; characters that are not printable become escapes."""
    return '"' + _escape(text, braces=False) + '"'


def _escape(text: str, braces: bool) -> str:
    out = []
    for char in text:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        elif char == "\r":
            out.append("\\r")
        elif braces and char in "{}":
            out.append(char * 2)
        elif not char.isprintable():
            point = ord(char)
            out.append(f"\\x{point:02x}" if point < 0x100 else f"\\u{point:04x}" if point < 0x10000 else f"\\U{point:08x}")
        else:
            out.append(char)
    return "".join(out)


def _type(e: IRExpression | None) -> str:
    return e.value_type.name if e is not None and e.value_type else "unknown"


class RubyPythonGenerator:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.helpers: set[str] = set()
        self.reads_outside: set[str] = set()

    # -- module ----------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        self.helpers = set()
        lines: list[str] = []
        for comment in module.comments:
            lines.append(f"# {comment}".rstrip() if comment else "#")
        if module.comments:
            lines.append("")
        imports = []
        for imp in module.imports:
            if imp.target_specifier is None:
                self.diagnostics.append(Diagnostic("IMPORT_NOT_RESOLVED", f"require_relative '{imp.source}' : fichier non résolu.",
                                                   DiagnosticSeverity.ERROR, "python-gen", imp.location))
                continue
            imports.append(self.emit_import(imp))
        functions: list[str] = []
        for fn in module.functions:
            functions.extend(["", "", *self.function(fn)])
        program: list[str] = []
        scope = (*module.statements, *module.entry_statements)
        for stmt in module.statements:
            program.extend(self.statement(stmt, 0, scope))
        if module.entry_statements:
            program.extend(["", "", 'if __name__ == "__main__":'])
            for stmt in module.entry_statements:
                program.extend(self.statement(stmt, 1, scope))
        # The user's code first; the helpers after it, before the code that runs when the module loads.
        runtime: list[str] = []
        if self.helpers:
            code = runtime_code(self.helpers)
            imported = [line for line in code.splitlines() if line.startswith("import ")]
            imports = imported + ([""] if imports else []) + imports  # the standard library first
            body = "\n".join(line for line in code.splitlines() if not line.startswith("import ")).strip("\n")
            runtime = ["", "", "# --- Sémantique de Ruby 3.3, reproduite par la traduction (codetranslator) ---", "", "", body]
        sections = lines + imports + functions + runtime + ((["", ""] + program) if program else [])
        text = "\n".join(sections).strip("\n")
        return text + "\n" if text else "", self.diagnostics

    def emit_import(self, imp: IRImport) -> str:
        spec = imp.target_specifier or ""
        if imp.import_kind == "side_effect" or not imp.bindings:
            return f"import {spec}  # noqa: F401 (son code s'exécute au chargement, comme require_relative)"
        names = ", ".join(python_function_name(b.name) for b in imp.bindings)
        return f"from {spec} import {names}"

    def helper(self, name: str) -> str:
        self.helpers.add(name)
        return name

    # -- functions -----------------------------------------------------------------------------------
    def function(self, fn: IRFunction) -> list[str]:
        params = []
        for p in fn.parameters:
            params.append(p.name if p.default_value is None else f"{p.name}={self.expr(p.default_value)}")
        lines = [f"def {python_function_name(fn.name)}({', '.join(params)}):"]
        if fn.docstring:
            doc = fn.docstring.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
            lines.append(f'    """{doc}"""' if "\n" not in doc else '    """' + doc.replace("\n", "\n    ") + '\n    """')
        body = []
        for stmt in fn.body:
            body.extend(self.statement(stmt, 1, fn.body))
        return lines + (body or ["    pass"])

    # -- statements ----------------------------------------------------------------------------------
    def block(self, stmts: tuple[IRStatement, ...] | list[IRStatement], indent: int, scope: tuple[IRStatement, ...]) -> list[str]:
        out: list[str] = []
        for stmt in stmts:
            out.extend(self.statement(stmt, indent, scope))
        return out or ["    " * indent + "pass"]

    def statement(self, stmt: IRStatement, indent: int, scope: tuple[IRStatement, ...]) -> list[str]:
        pad = "    " * indent
        kind = stmt.kind
        if kind == "comment":
            return [f"{pad}# {line}" for line in (stmt.text or "").splitlines()]
        if kind == "declaration" and stmt.variable_decl is not None:
            return [f"{pad}{stmt.variable_decl.name} = None"]
        if kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            target = stmt.target
            if target.kind == "array":
                names = ", ".join(self.name(t) for t in target.operands)
                values = ", ".join(self.expr(v) for v in stmt.expression.operands)
                return [f"{pad}{names} = {values}"]
            return [f"{pad}{self.name(target)} = {self.expr(stmt.expression)}"]
        if kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self.expression_statement(stmt.expression)}"]
        if kind == "return" and stmt.return_stmt is not None:
            value = stmt.return_stmt.value
            return [f"{pad}return" if value is None else f"{pad}return {self.expr(value)}"]
        if kind == "break":
            return [f"{pad}break"]
        if kind == "continue":
            return [f"{pad}continue"]
        if kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if {self.test(c.test)}:", *self.block(c.consequent, indent + 1, scope)]
            alternate = c.alternate
            while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None:
                nested = alternate[0].condition_stmt
                lines += [f"{pad}elif {self.test(nested.test)}:", *self.block(nested.consequent, indent + 1, scope)]
                alternate = nested.alternate
            if alternate:
                lines += [f"{pad}else:", *self.block(alternate, indent + 1, scope)]
            return lines
        if kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            if lp.loop_kind == "while" and lp.condition is not None:
                head = f"{pad}while {self.test(lp.condition)}:"
            elif lp.loop_kind == "foreach" and lp.iterable is not None:
                head = f"{pad}for {lp.binding_name} in {self.iteration(lp.iterable)}:"
            else:
                return self.unsupported(stmt, pad, "boucle")
            return [head, *self.block(lp.body, indent + 1, scope)]
        if kind == "exception" and stmt.exception_stmt is not None:
            return self.exception(stmt, indent, scope)
        return self.unsupported(stmt, pad, kind)

    def unsupported(self, stmt: IRStatement, pad: str, what: str) -> list[str]:
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Instruction IR non générée en Python : {what}.",
                                           DiagnosticSeverity.ERROR, "python-gen", stmt.location))
        return [f"{pad}# UNSUPPORTED: {what}"]

    def expression_statement(self, e: IRExpression) -> str:
        """A call whose value is not used: an array that grows in place is written list.append."""
        if e.kind == "call" and e.operands[0].kind == "member" and e.operands[0].operator == "rb":
            member = e.operands[0]
            receiver = member.operands[0]
            if member.raw in ("<<", "push", "append") and _type(receiver) == "array" and len(e.operands) == 2:
                return f"{self.operand(receiver, _ATOM)}.append({self.expr(e.operands[1])})"
        return self.expr(e)

    def exception(self, stmt: IRStatement, indent: int, scope: tuple[IRStatement, ...]) -> list[str]:
        pad = "    " * indent
        ex = stmt.exception_stmt
        assert ex is not None
        if ex.action == "raise":
            if ex.error_type is None:
                return [f"{pad}raise"]
            name = ex.error_type.name
            cls = {"Math::DomainError": "_RbDomainError"}.get(name, name)
            if cls in ("StandardError", "ArgumentError", "NoMethodError", "RangeError", "FloatDomainError", "_RbDomainError"):
                self.helper(cls)
            message = self.expr(ex.message_expr) if ex.message_expr is not None else python_string(name)
            return [f"{pad}raise {cls}({message})"]
        lines = [f"{pad}try:", *self.block(ex.try_body, indent + 1, scope)]
        chain = ex.catch_body
        binding = ex.binding_name or "_rb_exc"
        alias = binding != "_rb_exc" and self.read_elsewhere(binding, scope, ex.catch_body)
        while len(chain) == 1 and chain[0].kind == "condition" and chain[0].condition_stmt is not None:
            c = chain[0].condition_stmt
            classes = []
            for operand in c.test.operands[1:]:
                name = operand.raw
                cls = _RESCUE.get(name, name)
                if cls in ("ArgumentError", "NoMethodError", "RangeError", "FloatDomainError", "_RbDomainError"):
                    self.helper(cls)
                classes.append(cls)
            caught = classes[0] if len(classes) == 1 else "(" + ", ".join(dict.fromkeys(classes)) + ")"
            handler = self.block(c.consequent, indent + 1, scope)
            if alias:
                lines += [f"{pad}except {caught} as _rb_exc:", f"{pad}    {binding} = _rb_exc", *handler]
            else:
                lines += [f"{pad}except {caught} as {binding}:" if self.uses(binding, c.consequent) else f"{pad}except {caught}:", *handler]
            chain = c.alternate
        if ex.finally_body:
            lines += [f"{pad}finally:", *self.block(ex.finally_body, indent + 1, scope)]
        return lines

    def uses(self, name: str, stmts: tuple[IRStatement, ...]) -> bool:
        return name in _names_in(stmts)

    def read_elsewhere(self, name: str, scope: tuple[IRStatement, ...], handler: tuple[IRStatement, ...]) -> bool:
        """Python deletes `e` after `except … as e`; Ruby keeps the variable: read later, it needs a copy."""
        return name in _names_in(scope, exclude=handler)

    # -- expressions ------------------------------------------------------------------------------------
    def name(self, e: IRExpression) -> str:
        if e.operator == "const":
            return f"{e.raw}_" if e.raw in RESERVED else e.raw
        return e.raw

    def test(self, e: IRExpression) -> str:
        """A condition: Ruby's truth (only nil and false are false), written as plainly as the types allow."""
        return self.truth(e, _LAMBDA)

    def truth(self, e: IRExpression, outer: int) -> str:
        if e.kind == "unary" and e.operator == "!":
            return self.wrap(f"not {self.truth(e.operands[0], _NOT)}", _NOT, outer)
        if e.kind == "binary" and e.operator in ("&&", "||"):
            word, level = ("and", _AND) if e.operator == "&&" else ("or", _OR)
            return self.wrap(f"{self.truth(e.operands[0], level)} {word} {self.truth(e.operands[1], level + 1)}", level, outer)
        if _type(e) == "bool":
            return self.operand(e, outer)
        return f"{self.helper('_rb_t')}({self.expr(e)})"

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
            if e.operator == "fn":
                return python_function_name(e.raw), _ATOM
            if e.operator == "rb_const":
                constant = {"Math::PI": "pi", "Math::E": "e", "Float::INFINITY": "inf", "Float::NAN": "nan"}[e.raw]
                return f"{self.helper('_rb_math')}.{constant}", _ATOM
            return self.name(e), _ATOM
        if kind == "array":
            return "[" + ", ".join(self.expr(o) for o in e.operands) + "]", _ATOM
        if kind == "conditional":
            test, yes, no = e.operands
            return f"{self.operand(yes, _OR)} if {self.truth(test, _OR)} else {self.operand(no, _TERNARY)}", _TERNARY
        if kind == "unary":
            value = e.operands[0]
            if e.operator == "!":
                return f"not {self.truth(value, _NOT)}", _NOT
            if _type(value) in _NUMERIC:
                return f"-{self.operand(value, _UNARY)}", _UNARY
            return f"{self.helper('_rb_neg')}({self.expr(value)})", _ATOM
        if kind == "binary":
            return self.binary(e)
        if kind == "call":
            return self.call(e)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Expression IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def literal(self, e: IRExpression) -> tuple[str, int]:
        if e.literal_type == "null":
            return "None", _ATOM
        if e.literal_type == "bool":
            return ("True" if e.raw == "true" else "False"), _ATOM
        if e.literal_type == "string":
            return python_string(e.raw), _ATOM
        if e.raw in ("inf", "-inf", "nan"):
            return f"{'-' if e.raw.startswith('-') else ''}{self.helper('_rb_math')}.{e.raw.lstrip('-')}", _UNARY
        return e.raw, _UNARY if e.raw.startswith("-") else _ATOM

    def binary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        left, right = e.operands
        lt, rt = _type(left), _type(right)
        if op in ("&&", "||"):
            if lt == rt == "bool":
                word, level = ("and", _AND) if op == "&&" else ("or", _OR)
                return f"{self.operand(left, level)} {word} {self.operand(right, level + 1)}", level
            helper = self.helper("_rb_and" if op == "&&" else "_rb_or")
            return f"{helper}({self.expr(left)}, lambda: {self.expr(right)})", _ATOM
        plain_numbers = lt == rt and lt in _NUMERIC
        nonzero = right.kind == "literal" and right.literal_type in ("int", "float") and float(right.raw) != 0
        if op in ("+", "-", "*") and plain_numbers or op == "+" and lt == rt == "string":
            level = _ADD if op in ("+", "-") else _MUL
            return f"{self.operand(left, level)} {op} {self.operand(right, level + 1)}", level
        if op == "/" and plain_numbers and nonzero:
            return f"{self.operand(left, _MUL)} {'//' if lt == 'int' else '/'} {self.operand(right, _MUL + 1)}", _MUL
        if op == "%" and lt == rt == "int" and nonzero:
            return f"{self.operand(left, _MUL)} % {self.operand(right, _MUL + 1)}", _MUL
        if op in ("<", "<=", ">", ">=") and (lt in _NUMERIC and rt in _NUMERIC or lt == rt == "string"):
            return f"{self.operand(left, _COMPARE + 1)} {op} {self.operand(right, _COMPARE + 1)}", _COMPARE
        if op in ("==", "!=") and (lt in _NUMERIC and rt in _NUMERIC or lt == rt == "string"):
            return f"{self.operand(left, _COMPARE + 1)} {op} {self.operand(right, _COMPARE + 1)}", _COMPARE
        if op == "!=":
            return f"not {self.helper('_rb_eq')}({self.expr(left)}, {self.expr(right)})", _NOT
        if op in _OPERATORS:
            return f"{self.helper(_OPERATORS[op])}({self.expr(left)}, {self.expr(right)})", _ATOM
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Opérateur non traduit : {op}.", DiagnosticSeverity.ERROR,
                                           "python-gen", e.location))
        return "None", _ATOM

    def call(self, e: IRExpression) -> tuple[str, int]:
        callee, args = e.operands[0], list(e.operands[1:])
        if callee.kind == "identifier" and callee.operator == "fn":
            return f"{python_function_name(callee.raw)}({', '.join(self.expr(a) for a in args)})", _ATOM
        if callee.kind == "identifier" and callee.operator == "rb":
            return self.kernel(callee.raw, args, e)
        if callee.kind == "member" and callee.operator == "rb":
            return self.method(callee.raw, callee.operands[0], args, e)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", "Appel IR non générable en Python.", DiagnosticSeverity.ERROR,
                                           "python-gen", e.location))
        return "None", _ATOM

    def kernel(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        joined = ", ".join(self.expr(a) for a in args)
        if name == "puts":
            if not args:
                return "print()", _ATOM
            if len(args) == 1 and self.ends_without_newline(args[0]):
                return f"print({self.expr(args[0])})", _ATOM
            return f"{self.helper('_rb_puts')}({joined})", _ATOM
        if name == "print":
            return f"{self.helper('_rb_print')}({joined})", _ATOM
        if name == "p":
            return f"{self.helper('_rb_p')}({joined})", _ATOM
        if name in ("Integer", "Float"):
            return f"{self.helper('_rb_' + name)}({joined})", _ATOM
        if name == "String":
            return self.to_s(args[0]), _ATOM
        if name == "interpolate":
            return self.interpolation(args), _ATOM
        if name in ("..", "..."):
            return f"{self.helper('_rb_range')}({self.expr(args[0])}, {self.expr(args[1])}, {name == '...'})", _ATOM
        if name == "Math.sqrt":
            return f"{self.helper('_rb_sqrt')}({joined})", _ATOM
        if name == "raise_message":
            return f"{self.helper('_rb_raise_message')}({joined})", _ATOM
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Méthode Ruby non traduite : {name}.", DiagnosticSeverity.ERROR,
                                           "python-gen", e.location))
        return "None", _ATOM

    def ends_without_newline(self, e: IRExpression) -> bool:
        """puts adds a newline unless the text ends with one: print() is the same only when that is known."""
        if e.kind == "literal" and e.literal_type == "string":
            return not e.raw.endswith("\n")
        if e.kind == "call" and e.operands[0].kind == "identifier" and e.operands[0].raw == "interpolate":
            last = e.operands[-1]
            return last.kind == "literal" and last.literal_type == "string" and bool(last.raw) and not last.raw.endswith("\n")
        return False

    def to_s(self, e: IRExpression) -> str:
        return self.expr(e) if _type(e) == "string" else f"{self.helper('_rb_s')}({self.expr(e)})"

    def interpolation(self, parts: list[IRExpression]) -> str:
        pieces = []
        for part in parts:
            if part.kind == "literal" and part.literal_type == "string":
                pieces.append(_escape(part.raw, braces=True))
                continue
            code = self.to_s(part)
            if any(c in code for c in "\"'\\{}:!"):  # what an f-string expression of Python 3.11 cannot hold
                code = f"({code})" if ":" in code or "!" in code else code
                if any(c in code for c in "\"'\\{}"):
                    return " + ".join(self.to_s(p) if not (p.kind == "literal" and p.literal_type == "string") else python_string(p.raw)
                                      for p in parts)
            pieces.append("{" + code + "}")
        return 'f"' + "".join(pieces) + '"'

    def method(self, name: str, receiver: IRExpression, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        kind = _type(receiver)
        if args and args[-1].kind == "call" and args[-1].operator == "rb_block":
            return self.block_call(name, receiver, args[:-1], args[-1])
        rendered = [self.expr(a) for a in args]
        value = self.expr(receiver)
        if name == "to_s":
            return self.to_s(receiver), _ATOM
        if name == "nil?":
            return f"{self.operand(receiver, _COMPARE + 1)} is None", _COMPARE
        if name in ("length", "size") and kind in ("string", "array") or name == "count" and kind == "array":
            return f"len({value})", _ATOM
        if name == "empty?" and kind in ("string", "array"):
            return f"len({value}) == 0", _COMPARE
        if name == "abs" and kind in _NUMERIC:
            return f"abs({value})", _ATOM
        if name in ("even?", "odd?") and kind == "int":
            return f"{self.operand(receiver, _MUL)} % 2 == {0 if name == 'even?' else 1}", _COMPARE
        if name in ("zero?", "positive?", "negative?") and kind in _NUMERIC:
            return f"{self.operand(receiver, _COMPARE + 1)} {dict(zip(('zero?', 'positive?', 'negative?'), ('==', '>', '<')))[name]} 0", _COMPARE
        if name in ("floor", "ceil", "to_i", "round") and kind == "int" and not args:
            return value, self.emit(receiver)[1]
        if name == "to_f" and kind == "float":
            return value, self.emit(receiver)[1]
        if name in ("upcase", "downcase", "strip") and kind == "string":
            method = {"upcase": "upper", "downcase": "lower"}.get(name)
            if method:
                return f"{self.operand(receiver, _ATOM)}.{method}()", _ATOM
        if name in ("is_a?", "kind_of?"):
            return f"{self.helper('_rb_is_a')}({value}, {rendered[0]})", _ATOM
        if name == "instance_of?":
            return f"{self.helper('_rb_cls')}({value}) == {rendered[0]}", _COMPARE
        if name in ("max", "min") and receiver.kind == "array" and not args:  # [a, b].max: another order of comparison
            return f"{self.helper('_rb_newarray_' + name)}({value})", _ATOM
        if name in _HELPED_METHODS:
            return f"{self.helper(_HELPED_METHODS[name])}({', '.join([value, *rendered])})", _ATOM
        if name in ("each", "times", "upto", "downto", "each_with_index", "each_char"):
            return self.iteration(e), _ATOM
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Méthode Ruby non traduite : {name}.", DiagnosticSeverity.ERROR,
                                           "python-gen", e.location))
        return "None", _ATOM

    def iteration(self, e: IRExpression, name: str = "each") -> str:
        """What a Python `for` goes through for each, times, upto…; the call is the IR of the loop."""
        if not (e.kind == "call" and e.operands[0].kind == "member" and e.operands[0].operator == "rb"):
            return f"{self.helper('_rb_iter')}({self.expr(e)}, {python_string(name)})"
        member = e.operands[0]
        method, receiver, args = member.raw, member.operands[0], list(e.operands[1:])
        kind = _type(receiver)
        if method == "each":
            return self.collection(receiver, name)
        if method == "times":
            return f"range({self.expr(receiver)})" if kind == "int" else f"{self.helper('_rb_times')}({self.expr(receiver)})"
        if method in ("upto", "downto"):
            if kind == "int" and _type(args[0]) == "int":
                if method == "upto":
                    return f"range({self.expr(receiver)}, {self.plus_one(args[0])})"
                return f"range({self.expr(receiver)}, {self.plus_one(args[0], -1)}, -1)"
            return f"{self.helper('_rb_' + method)}({self.expr(receiver)}, {self.expr(args[0])})"
        if method == "each_with_index":
            if kind == "array":
                return f"enumerate({self.expr(receiver)})"
            return f"{self.helper('_rb_each_with_index')}({self.expr(receiver)})"
        if method == "each_char":
            return self.expr(receiver) if kind == "string" else f"{self.helper('_rb_each_char')}({self.expr(receiver)})"
        return f"{self.helper('_rb_iter')}({self.expr(e)}, {python_string(name)})"

    def plus_one(self, e: IRExpression, delta: int = 1) -> str:
        if e.kind == "literal" and e.literal_type == "int":
            return str(int(e.raw) + delta)
        return f"{self.operand(e, _ADD)} {'+' if delta > 0 else '-'} 1"

    def block_call(self, name: str, receiver: IRExpression, args: list[IRExpression], block: IRExpression) -> tuple[str, int]:
        *params, body = block.operands[1:]
        if receiver.kind == "call" and receiver.operands[0].kind == "member" and receiver.operands[0].operator == "rb" and \
                receiver.operands[0].raw in ("times", "each_with_index", "each", "each_char"):
            source = self.iteration(receiver, name)  # n.times.map, list.each_with_index.map
        else:
            source = self.collection(receiver, name)
        names = [self.name(p) for p in params]
        indexed = receiver.kind == "call" and receiver.operands[0].kind == "member" and receiver.operands[0].raw == "each_with_index"
        target = ", ".join(reversed(names)) if indexed and len(names) == 2 else ("_, " + names[0]) if indexed else ", ".join(names)
        value = self.expr(body)
        if name in ("map", "collect"):
            return f"[{value} for {target} in {source}]", _ATOM
        if name == "flat_map":
            return f"{self.helper('_rb_flat_map')}([{value} for {target} in {source}])", _ATOM
        if name in ("select", "filter", "reject"):
            if indexed:
                return self.refuse_block(name, block)
            test = self.truth(body, _NOT + (0 if name != "reject" else 1))
            condition = f"not {test}" if name == "reject" else test
            return f"[{target} for {target} in {source} if {condition}]", _ATOM
        if name == "count":
            return f"sum(1 for {target} in {source} if {self.truth(body, _OR)})", _ATOM
        if name in ("any?", "all?", "none?"):
            inner = f"{self.truth(body, _OR)} for {target} in {source}"
            if name == "none?":
                return f"not any({inner})", _NOT
            return f"{'any' if name == 'any?' else 'all'}({inner})", _ATOM
        if name in ("find", "detect"):
            return f"next(({target} for {target} in {source} if {self.truth(body, _OR)}), None)", _ATOM
        if name == "sum":
            return f"{self.helper('_rb_sum')}([{value} for {target} in {source}])", _ATOM
        if name in ("sort_by", "max_by", "min_by"):
            if indexed:
                return self.refuse_block(name, block)
            return f"{self.helper('_rb_' + name)}({source}, lambda {target}: {value})", _ATOM
        if name in ("inject", "reduce"):
            start = f", {self.expr(args[0])}" if args else ""
            return f"{self.helper('_rb_inject')}({source}, lambda {target}: {value}{start})", _ATOM
        return self.refuse_block(name, block)

    def collection(self, receiver: IRExpression, name: str) -> str:
        """What map, select… go through: an array as it is, a range of integers as range()."""
        if _type(receiver) == "array":
            return self.expr(receiver)
        bounds = self.int_range(receiver)
        if bounds is not None:
            return bounds
        return f"{self.helper('_rb_iter')}({self.expr(receiver)}, {python_string(name)})"

    def int_range(self, e: IRExpression) -> str | None:
        if e.kind == "call" and e.operands[0].kind == "identifier" and e.operands[0].raw in ("..", "...") \
                and all(_type(o) == "int" for o in e.operands[1:3]):
            low, high = e.operands[1:3]
            stop = self.expr(high) if e.operands[0].raw == "..." else self.plus_one(high)
            return f"range({self.expr(low)}, {stop})"
        return None

    def refuse_block(self, name: str, block: IRExpression) -> tuple[str, int]:
        self.diagnostics.append(Diagnostic("BLOCK_UNSUPPORTED", f"{name} avec ce bloc n'est pas traduit.", DiagnosticSeverity.ERROR,
                                           "python-gen", block.location))
        return "None", _ATOM


def _names_in(stmts: tuple[IRStatement, ...] | list[IRStatement], exclude: tuple[IRStatement, ...] = ()) -> set[str]:
    """Names of the variables read or written in statements (identifiers of the IR), outside `exclude`."""
    found: set[str] = set()
    skip = {id(s) for s in exclude}

    def expr(e: IRExpression | None) -> None:
        if e is None:
            return
        if e.kind == "identifier":
            found.add(e.raw)
        for operand in e.operands:
            expr(operand)

    def walk(items: tuple[IRStatement, ...] | list[IRStatement]) -> None:
        for s in items:
            if id(s) in skip:
                continue
            expr(s.expression)
            expr(s.target)
            if s.return_stmt:
                expr(s.return_stmt.value)
            if s.variable_decl:
                found.add(s.variable_decl.name)
            if s.condition_stmt:
                expr(s.condition_stmt.test)
                walk(s.condition_stmt.consequent)
                walk(s.condition_stmt.alternate)
            if s.loop_stmt:
                expr(s.loop_stmt.condition)
                expr(s.loop_stmt.iterable)
                walk(s.loop_stmt.body)
            if s.exception_stmt:
                ex = s.exception_stmt
                expr(ex.message_expr)
                walk(ex.try_body)
                walk(ex.catch_body)
                walk(ex.finally_body)

    walk(stmts)
    return found


__all__ = ["RubyPythonGenerator", "json", "python_string", "runtime_code"]
