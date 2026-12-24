"""IR lowered from PHP -> Python that behaves like the PHP program.

The IR keeps PHP's operations (languages/php/lower.py): a call with the operator "php" is an operation
of PHP, written here as plain Python where the types proven by the lowering make PHP and Python agree
(a comparison of numbers, the length of an array, strings joined), and everywhere else as a call to
the helpers of languages/python/phprt.py, copied into the module (only those it uses), which reproduce
PHP's conversions, arithmetic, comparisons, arrays, built-in functions and error messages.
"""

from __future__ import annotations

from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRImport, IRModule, IRStatement
from languages.php.names import python_function_name
from languages.python.from_ruby import _escape, python_string, runtime_code

_RUNTIME = Path(__file__).with_name("phprt.py")
# Python precedence, low to high.
_LAMBDA, _TERNARY, _OR, _AND, _NOT, _COMPARE, _ADD, _MUL, _UNARY, _POWER, _ATOM = 0, 1, 2, 3, 4, 5, 10, 11, 12, 13, 15
_NUMBERS = ("int", "float")
_PLAIN = {"+": _ADD, "-": _ADD, "*": _MUL, "/": _MUL}
_HELPERS = {"add": "_php_add", "sub": "_php_sub", "mul": "_php_mul", "div": "_php_div", "mod": "_php_mod", "pow": "_php_pow",
            "neg": "_php_neg", "plus": "_php_plus", "inc": "_php_inc", "dec": "_php_dec", "spaceship": "_php_spaceship",
            "s": "_php_s", "int": "_php_int", "cast_array": "_php_cast_array", "match_error": "_php_match_error", "print": "_php_print",
            "exit": "_php_exit", "throw": "_php_throw", "unpack": "_php_unpack", "str_offset": "_php_str_offset", "get": "_php_get",
            "key": "_php_key", "dim": "_php_dim", "vivify": "_php_vivify", "isset": "_php_isset"}
_COMPARE_OPS = {"lt": "<", "le": "<=", "gt": ">", "ge": ">="}
_TYPE_TESTS = {"int": "int", "float": "float", "str": "str", "bool": "bool"}


def _type(e: IRExpression | None) -> str:
    return e.value_type.name if e is not None and e.value_type else "any"


def _is(e: IRExpression, op: str) -> bool:
    return e.kind == "call" and e.operator == "php" and e.raw == op


def _numeric_like(text: str) -> bool:
    """Could PHP read this string as a number (then == and < compare numbers)? Leading whitespace, a sign, a digit or a dot."""
    stripped = text.lstrip(" \t\n\r\v\f")
    return stripped[:1] in ("+", "-", ".") or stripped[:1].isdigit() or stripped.lower().startswith(("inf", "nan"))


def _literal_string(raw: str) -> bool:
    return raw.isascii()


class PhpPythonGenerator:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.helpers: set[str] = set()
        self.loops: list[tuple[str, list[str] | None]] = []  # for each enclosing loop: its kind, and what `continue` runs first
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
                self.diagnostics.append(Diagnostic("IMPORT_NOT_RESOLVED", f"require_once : fichier {imp.source} non résolu.",
                                                   DiagnosticSeverity.ERROR, "python-gen", imp.location))
                continue
            imports.append(self.emit_import(imp))
        constants = [f"{c.name} = {self.expr(c.value)}" for c in module.constants]
        classes: list[str] = []
        for cls in module.classes:
            parent = cls.base_types[0].name if cls.base_types else "PhpException"
            self.helper(parent)
            classes.extend(["", "", f"class {cls.name}({parent}):", "    pass"])
        functions: list[str] = []
        if module.functions:
            self.helper("_PhpArray")  # the conformance harness builds the arrays it passes with the class of the program
        for fn in module.functions:
            functions.extend(["", "", *self.function(fn)])
        program: list[str] = []
        for stmt in module.statements:
            program.extend(self.statement(stmt, 0))
        if program:
            # An uncaught exception: « PHP Fatal error: Uncaught … », then the exit status 255, as PHP's.
            program.insert(0, f"{self.helper('_php_sys')}.excepthook = {self.helper('_php_uncaught')}")
        if self.file_used:
            self.helper("_php_source_file")
        runtime: list[str] = []
        std: list[str] = []
        if self.helpers:
            code = runtime_code(self.helpers, _RUNTIME)
            std = [line for line in code.splitlines() if line.startswith("import ")]
            body = "\n".join(line for line in code.splitlines() if not line.startswith("import ")).strip("\n")
            runtime = ["", "", "# --- Sémantique de PHP 8.4, reproduite par la traduction (codetranslator) ---", "", "", body,
                       "", "", "# --- Fin de la sémantique de PHP ---"]
        header = std + ([""] if std and imports else []) + imports
        tail: list[str] = []
        if self.file_used:
            source = module.path.rsplit("/", 1)[-1]
            tail += ["", "", f"_PHP_FILE = _php_source_file(__file__, {python_string(source)})  # le fichier PHP d'origine, pour les messages"]
        if constants:
            tail += ["", "", *constants]
        tail += classes + functions
        if program:
            tail += ["", "", *program]
        text = "\n".join(lines + header + runtime + tail).strip("\n")
        return text + "\n" if text else "", self.diagnostics

    def emit_import(self, imp: IRImport) -> str:
        spec = imp.target_specifier or ""
        if not imp.bindings:
            return f"import {spec}  # noqa: F401 (son code s'exécute au chargement, comme require_once)"
        names = ", ".join(python_function_name(b.name) if not b.name.isupper() else b.name for b in imp.bindings)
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
            return self.continue_(pad)
        if kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            if c.test.kind == "literal" and c.test.raw == "true" and not c.alternate:
                return self.block(c.consequent, indent)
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
            return self.exception(stmt, indent)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Instruction IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", stmt.location))
        return [f"{pad}# UNSUPPORTED: {kind}"]

    def continue_(self, pad: str) -> list[str]:
        kind, update = self.loops[-1] if self.loops else ("while", None)
        if kind == "do_while" and update:
            return [f"{pad}if {update[0]}:", f"{pad}    continue", f"{pad}break"]
        return [*(f"{pad}{line}" for line in update or []), f"{pad}continue"]

    def exception(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        ex = stmt.exception_stmt
        assert ex is not None
        if ex.action == "raise" and ex.message_expr is not None:
            return [f"{pad}raise {self.expr(ex.message_expr)}"]
        lines = [f"{pad}try:", *self.block(ex.try_body, indent + 1)]
        for clause in ex.catch_body:
            handler = clause.exception_stmt
            assert handler is not None and handler.error_type is not None
            names = [self.helper(t.name) if t.name in _RUNTIME_CLASSES else t.name for t in handler.error_type.type_args]
            caught = names[0] if len(names) == 1 else f"({', '.join(names)})"
            binding = f" as {handler.binding_name}" if handler.binding_name else ""
            lines += [f"{pad}except {caught}{binding}:", *self.block(handler.catch_body, indent + 1)]
        if ex.finally_body:
            lines += [f"{pad}finally:", *self.block(ex.finally_body, indent + 1)]
        return lines

    def loop(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = "    " * indent
        lp = stmt.loop_stmt
        assert lp is not None
        if lp.loop_kind == "foreach" and lp.iterable is not None:
            self.loops.append(("foreach", None))
            try:
                return [f"{pad}for {lp.binding_name} in {self.iterable(lp.iterable)}:", *self.block(lp.body, indent + 1)]
            finally:
                self.loops.pop()
        if lp.condition is None:
            return [f"{pad}# UNSUPPORTED: boucle"]
        if lp.loop_kind == "do_while":
            test = self.test(lp.condition)
            self.loops.append(("do_while", [test]))
            try:
                body = [line for s in lp.body for line in self.statement(s, indent + 1)]
            finally:
                self.loops.pop()
            ends = lp.body and lp.body[-1].kind in ("break", "continue", "return")
            tail = [] if ends else [f"{pad}    if not ({test}):" if " " in test else f"{pad}    if not {test}:", f"{pad}        break"]
            return [f"{pad}while True:", *body, *tail]
        head = f"{pad}while {self.test(lp.condition)}:"
        update = [line.lstrip() for line in self.statement(lp.update_stmt, 0)] if lp.update_stmt is not None else None
        self.loops.append(("for" if update else "while", update))
        try:
            body = [line for s in lp.body for line in self.statement(s, indent + 1)]
        finally:
            self.loops.pop()
        if update:
            ends = lp.body and lp.body[-1].kind in ("break", "continue", "return")
            if not ends:
                body += [f"{pad}    {line}" for line in update]
        return [head, *(body or [f"{pad}    pass"])]

    def assignment(self, target: IRExpression, value: IRExpression) -> str:
        if target.kind == "array":
            names = [o.raw for o in target.operands]
            left = names[0] + "," if len(names) == 1 else ", ".join(names)
            right = ", ".join(self.expr(v) for v in value.operands) if value.kind == "array" else self.expr(value)
            return f"{left} = {right}"
        if _is(target, "index"):
            container, key = target.operands[1], target.operands[2]
            return f"{self.operand(container, _ATOM)}[{self.expr(key)}] = {self.expr(value)}"
        if target.kind == "identifier" and value.kind == "binary" and value.operands[0].kind == "identifier" \
                and value.operands[0].raw == target.raw and value.operator in ("+", "-", "*", "/"):
            return f"{target.raw} {value.operator}= {self.operand(value.operands[1], _PLAIN[value.operator or '+'] + 1)}"
        return f"{target.raw} = {self.expr(value)}"

    def expression_statement(self, e: IRExpression) -> str:
        if _is(e, "push"):
            container, value = e.operands[1], e.operands[2]
            return f"{self.operand(container, _ATOM)}.append({self.expr(value)})"
        if _is(e, "unset"):
            container, key = e.operands[1], e.operands[2]
            if _type(container) == "array":
                return f"{self.operand(container, _ATOM)}.pop({self.expr(key)}, None)"
            return f"{self.helper('_php_unset')}({self.expr(container)}, {self.expr(key)})"
        return self.expr(e)

    def iterable(self, e: IRExpression) -> str:
        """What a foreach goes through: the values (or pairs) of an array; a list of them when the loop changes the array."""
        subject, snapshot = e.operands[1], e.operands[2].raw == "true"
        method = e.raw
        if method == "values" and _is(subject, "builtin") and subject.operands[-1].raw == "range" and len(subject.operands) == 4:
            low, high = subject.operands[2], subject.operands[3]
            if all(o.kind == "literal" and o.literal_type == "int" for o in (low, high)) and int(low.raw) <= int(high.raw):
                return f"range({low.raw}, {int(high.raw) + 1})"
        if _type(subject) == "array":
            text = f"{self.operand(subject, _ATOM)}.{method}()"
        else:
            text = f"{self.helper('_php_iter')}({self.expr(subject)}).{method}()"
        return f"list({text})" if snapshot else text

    # -- expressions ------------------------------------------------------------------------------------
    def test(self, e: IRExpression) -> str:
        return self.truth(e, _LAMBDA, plain=True)

    def truth(self, e: IRExpression, outer: int, plain: bool = False) -> str:
        """A condition: PHP's truth (null, 0, "", "0" and [] are false), written as plainly as the types allow.
        plain: the condition of an if or a while, where Python's truth of a number or an array is enough."""
        if _is(e, "not"):
            return self.wrap(f"not {self.truth(e.operands[1], _NOT, plain=True)}", _NOT, outer)
        if _is(e, "and") or _is(e, "or"):
            word, level = ("and", _AND) if e.raw == "and" else ("or", _OR)
            return self.wrap(f"{self.truth(e.operands[1], level, plain)} {word} {self.truth(e.operands[2], level + 1, plain)}", level, outer)
        typ = _type(e)
        if typ == "bool":
            return self.operand(e, outer)
        if typ in ("int", "float", "array", "fn", "exception") or typ == "null":
            if typ == "null":
                return "False"
            return self.operand(e, outer) if plain else f"bool({self.expr(e)})"
        return f"{self.helper('_php_t')}({self.expr(e)})"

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
            if e.raw in _RUNTIME_CLASSES or e.raw.startswith("_php_"):
                self.helper(e.raw)
            return e.raw, _ATOM
        if kind == "binary":
            op = e.operator or e.raw
            level = _PLAIN.get(op, _COMPARE)
            left, right = e.operands
            return f"{self.operand(left, level)} {op} {self.operand(right, level + 1)}", level
        if kind == "unary":
            return f"-{self.operand(e.operands[0], _UNARY)}", _UNARY
        if kind == "array":
            return "(" + ", ".join(self.expr(o) for o in e.operands) + ")", _ATOM
        if kind == "conditional":
            test, yes, no = e.operands
            return f"{self.operand(yes, _OR)} if {self.truth(test, _OR, plain=True)} else {self.operand(no, _TERNARY)}", _TERNARY
        if kind == "call" and e.operator == "fn":
            return f"{e.operands[0].raw}({self.arguments(list(e.operands[1:]))})", _ATOM
        if kind == "call" and e.operator == "php":
            return self.operation(e.raw, list(e.operands[1:]), e)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Expression IR non générée en Python : {kind}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def literal(self, e: IRExpression) -> tuple[str, int]:
        if e.literal_type == "null":
            return "None", _ATOM
        if e.literal_type == "bool":
            return ("True" if e.raw == "true" else "False"), _ATOM
        if e.literal_type == "string":
            return self.string(e.raw), _ATOM
        if e.raw in ("inf", "-inf", "nan"):
            return f"{'-' if e.raw.startswith('-') else ''}{self.helper('_php_math')}.{e.raw.lstrip('-')}", _UNARY
        return e.raw, _UNARY if e.raw.startswith("-") else _ATOM

    def string(self, raw: str) -> str:
        """A PHP string (its bytes, one character each) as a Python literal: _php_b("é") for the bytes of a UTF-8 text."""
        if _literal_string(raw):
            return python_string(raw)
        try:
            text = raw.encode("latin-1").decode("utf-8")
        except UnicodeDecodeError:
            return '"' + "".join(f"\\x{ord(c):02x}" if ord(c) > 127 else _escape(c, braces=False) for c in raw) + '"'
        return f"{self.helper('_php_b')}({python_string(text)})"

    def arguments(self, args: list[IRExpression]) -> str:
        return ", ".join(self.argument(a) for a in args)

    def argument(self, a: IRExpression) -> str:
        if _is(a, "spread"):
            inner = a.operands[1]
            return f"*{self.helper('_php_spread')}({self.expr(inner)})"
        return self.expr(a)

    def call(self, name: str, args: list[IRExpression]) -> tuple[str, int]:
        return f"{self.helper(name)}({self.arguments(args)})", _ATOM

    def operation(self, op: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        if op == "echo":
            return self.call("_php_echo", args)
        if op == "cp":
            value = args[0]
            if _type(value) == "array":
                return f"{self.operand(value, _ATOM)}.copy()", _ATOM
            return self.call("_php_cp", args)
        if op == "variadic":
            return f"{self.helper('_PhpArray')}({self.expr(args[0])})", _ATOM
        if op == "array":
            return self.array(args[:-1], args[-1].raw == "true")
        if op == "index":
            return f"{self.operand(args[0], _ATOM)}[{self.expr(args[1])}]", _ATOM
        if op == "push":
            return f"{self.operand(args[0], _ATOM)}.append({self.expr(args[1])})", _ATOM
        if op == "is_null":
            return f"{self.operand(args[0], _COMPARE + 1)} is None", _COMPARE
        if op == "is_set":
            return f"{self.operand(args[0], _COMPARE + 1)} is not None", _COMPARE
        if op == "coalesce":
            left, right, simple = args
            if simple.raw == "true":
                return f"{self.operand(left, _OR)} if {self.operand(left, _COMPARE + 1)} is not None else {self.operand(right, _TERNARY)}", _TERNARY
            return f"{self.helper('_php_coalesce')}({self.expr(left)}, lambda: {self.expr(right)})", _ATOM
        if op == "elvis":
            left, right, simple = args
            if simple.raw == "true":
                return f"{self.operand(left, _OR)} if {self.truth(left, _OR, plain=True)} else {self.operand(right, _TERNARY)}", _TERNARY
            return f"{self.helper('_php_elvis')}({self.expr(left)}, lambda: {self.expr(right)})", _ATOM
        if op == "interp":
            return self.interpolation(args), _ATOM
        if op == "cat":
            parts = self.flatten_cat(e)
            if all(_type(p) == "str" for p in parts):
                return " + ".join(self.operand(p, _ADD + 1) for p in parts), _ADD
            return self.call("_php_cat", parts)
        if op == "str_int":
            return f"str({self.expr(args[0])})", _ATOM
        if op in ("not",):
            inner = args[0]
            if _is(inner, "same") or _is(inner, "eq"):
                text, level = self.emit(inner)
                if level == _COMPARE and " is None" in text and text.endswith(" is None"):
                    return text[: -len(" is None")] + " is not None", _COMPARE
                if level == _COMPARE and text.count(" == ") == 1:
                    return text.replace(" == ", " != "), _COMPARE
            return f"not {self.truth(inner, _NOT, plain=True)}", _NOT
        if op in ("and", "or"):
            word, level = ("and", _AND) if op == "and" else ("or", _OR)
            return f"{self.truth(args[0], level)} {word} {self.truth(args[1], level + 1)}", level
        if op == "xor":
            return f"{self.truth(args[0], _COMPARE + 1)} != {self.truth(args[1], _COMPARE + 1)}", _COMPARE
        if op == "truth":
            return self.truth(args[0], _ATOM), _ATOM if _type(args[0]) == "bool" else _ATOM
        if op == "eq":
            return self.equality(args[0], args[1])
        if op == "same":
            return self.identity(args[0], args[1])
        if op in _COMPARE_OPS:
            if all(_type(a) in _NUMBERS for a in args) or all(_type(a) == "str" for a in args) and self.plain_strings(args):
                return f"{self.operand(args[0], _COMPARE + 1)} {_COMPARE_OPS[op]} {self.operand(args[1], _COMPARE + 1)}", _COMPARE
            return self.call(f"_php_{op}", args)
        if op == "float":
            if _type(args[0]) == "int":
                return f"float({self.expr(args[0])})", _ATOM
            return self.call("_php_float", args)
        if op == "walrus":
            return f"({args[0].raw} := {self.expr(args[1])})", _ATOM
        if op == "return_check":
            value, declared, name, strict = args
            return f"{self.helper('_php_return')}({self.expr(value)}, {self.expr(declared)}, {self.expr(name)}, {strict.raw.capitalize()})", _ATOM
        if op == "check":
            value, declared, function, position, name, strict, line = args
            self.file_used = True
            where = f'", called in " + _PHP_FILE + " on line {line.raw}"'
            return (f"{self.helper('_php_check')}({self.expr(value)}, {self.expr(declared)}, {self.expr(function)}, {position.raw}, "
                    f"{self.expr(name)}, {strict.raw.capitalize()}, {where})"), _ATOM
        if op == "new":
            cls, *rest = args
            return f"{self.expr(cls)}({self.arguments(rest)})", _ATOM
        if op == "instanceof":
            return f"isinstance({self.expr(args[0])}, {self.expr(args[1])})", _ATOM
        if op == "method":
            return f"{self.operand(args[0], _ATOM)}.{args[1].raw}()", _ATOM
        if op == "match_default":
            return f"({self.expr(args[0])}, {self.expr(args[1])})[1]", _ATOM
        if op == "lambda":
            count = int(args[-1].raw)
            params = [f"{p.operands[1].raw}={self.expr(p.operands[2])}" if _is(p, "default") else p.raw for p in args[:count]]
            captures = [c.operands[1] for c in args[count:-2]]
            body = args[-2]
            for capture in captures:
                copied = f"{self.helper('_php_cp')}({capture.raw})" if _type(capture) not in ("int", "float", "str", "bool", "null", "fn") else capture.raw
                params.append(f"{capture.raw}={copied}")
            return f"lambda {', '.join(params)}: {self.expr(body)}", _LAMBDA
        if op == "call_value":
            callee, *rest = args
            if _type(callee) == "fn":
                return f"{self.operand(callee, _ATOM)}({self.arguments(rest)})", _ATOM
            return f"{self.helper('_php_call')}({self.arguments([callee, *rest])})", _ATOM
        if op == "builtin":
            return self.builtin(args[-1].raw, args[0].raw, args[1:-1])
        if op == "is_type":
            value, kind = args
            if kind.raw == "null":
                return f"{self.operand(value, _COMPARE + 1)} is None", _COMPARE
            if kind.raw == "array":
                return f"type({self.expr(value)}) is {self.helper('_PhpArray')}", _COMPARE
            return f"type({self.expr(value)}) is {_TYPE_TESTS[kind.raw]}", _COMPARE
        if op == "checked":
            function, specs, name, strict, variadic = args
            return (f"{self.helper('_php_checked')}({function.raw}, {self.expr(specs)}, {self.expr(name)}, {strict.raw.capitalize()}, "
                    f"{variadic.raw.capitalize()})"), _ATOM
        if op == "param_array":
            value, name = args
            return f"{self.helper('_php_param_array')}({self.expr(value)}, {self.expr(name)}, 1, \"array\")", _ATOM
        if op == "spread":
            return f"{self.helper('_php_spread')}({self.expr(args[0])})", _ATOM
        if op in _HELPERS:
            return self.call(_HELPERS[op], args)
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", f"Opération PHP non générée en Python : {op}.",
                                           DiagnosticSeverity.ERROR, "python-gen", e.location))
        return "None", _ATOM

    def flatten_cat(self, e: IRExpression) -> list[IRExpression]:
        parts: list[IRExpression] = []
        for operand in e.operands[1:]:
            if _is(operand, "cat"):
                parts.extend(self.flatten_cat(operand))
            else:
                parts.append(operand)
        return parts

    def plain_strings(self, args: list[IRExpression]) -> bool:
        """Two strings compare as Python's when one of them is a literal that is not numeric (then PHP compares the bytes)."""
        return any(a.kind == "literal" and a.literal_type == "string" and not _numeric_like(a.raw) for a in args)

    def equality(self, left: IRExpression, right: IRExpression) -> tuple[str, int]:
        lt, rt = _type(left), _type(right)
        plain = lt == rt and lt in ("int", "bool") or lt in _NUMBERS and rt in _NUMBERS
        if lt == rt == "str" and self.plain_strings([left, right]):
            plain = True
        if plain:
            return f"{self.operand(left, _COMPARE + 1)} == {self.operand(right, _COMPARE + 1)}", _COMPARE
        return self.call("_php_eq", [left, right])

    def identity(self, left: IRExpression, right: IRExpression) -> tuple[str, int]:
        lt, rt = _type(left), _type(right)
        for a, b in ((left, right), (right, left)):
            if b.kind == "literal" and b.literal_type == "null":
                return f"{self.operand(a, _COMPARE + 1)} is None", _COMPARE
            if b.kind == "literal" and b.literal_type == "bool":
                if _type(a) == "bool":
                    return (self.emit(a) if b.raw == "true" else (f"not {self.operand(a, _NOT)}", _NOT))
                return f"{self.operand(a, _COMPARE + 1)} is {self.expr(b)}", _COMPARE
        if lt == rt and lt in ("int", "str", "bool", "float"):
            return f"{self.operand(left, _COMPARE + 1)} == {self.operand(right, _COMPARE + 1)}", _COMPARE
        if lt in _NUMBERS and rt in _NUMBERS and lt != rt or {lt, rt} <= {"int", "str", "bool", "float", "null", "array"} and lt != rt \
                and "any" not in (lt, rt):
            return "False", _ATOM
        return self.call("_php_same", [left, right])

    def array(self, items: list[IRExpression], keyed: bool) -> tuple[str, int]:
        cls = self.helper("_PhpArray")
        if not items:
            return f"{cls}()", _ATOM
        if not keyed:
            return f"{cls}([{', '.join(self.expr(i) for i in items)}])", _ATOM
        if all(_is(i, "pair") and i.operands[1].kind == "literal" for i in items):
            pairs = ", ".join(f"{self.expr(i.operands[1])}: {self.expr(i.operands[2])}" for i in items)
            return f"{cls}({{{pairs}}})", _ATOM
        entries = []
        for item in items:
            if _is(item, "pair"):
                entries.append(f"({self.expr(item.operands[1])}, {self.expr(item.operands[2])})")
            elif _is(item, "spread"):
                entries.append(f"({self.expr(item.operands[1])},)")
            else:
                entries.append(f"(None, {self.expr(item)})")
        return f"{self.helper('_php_array_from')}({', '.join(entries)})", _ATOM

    def builtin(self, name: str, helper: str, args: list[IRExpression]) -> tuple[str, int]:
        if name in ("count", "sizeof") and len(args) == 1 and _type(args[0]) == "array":
            return f"len({self.expr(args[0])})", _ATOM
        if name == "strlen" and _type(args[0]) == "str":
            return f"len({self.expr(args[0])})", _ATOM
        if name == "intval" and _type(args[0]) == "int" or name == "strval" and _type(args[0]) == "str":
            return self.emit(args[0])
        if name == "strval" and _type(args[0]) == "int":
            return f"str({self.expr(args[0])})", _ATOM
        if name == "floatval" and _type(args[0]) == "int":
            return f"float({self.expr(args[0])})", _ATOM
        return self.call(helper, args)

    def interpolation(self, parts: list[IRExpression]) -> str:
        pieces = []
        for part in parts:
            if part.kind == "literal" and part.literal_type == "string":
                if not _literal_string(part.raw):
                    return f"{self.helper('_php_cat')}({', '.join(self.expr(p) for p in parts)})"
                pieces.append(_escape(part.raw, braces=True))
                continue
            typ = _type(part)
            code = self.expr(part) if typ in ("str", "int") else f"{self.helper('_php_s')}({self.expr(part)})"
            if any(c in code for c in "\"'\\{}:!"):  # what an f-string expression of Python 3.11 cannot hold
                return f"{self.helper('_php_cat')}({', '.join(self.expr(p) for p in parts)})"
            pieces.append("{" + code + "}")
        return 'f"' + "".join(pieces) + '"'


_RUNTIME_CLASSES = frozenset({
    "Throwable", "PhpException", "PhpError", "PhpTypeError", "PhpValueError", "PhpArithmeticError", "DivisionByZeroError",
    "ArgumentCountError", "UnhandledMatchError", "ErrorException", "RuntimeException", "LogicException", "JsonException",
    "OutOfBoundsException", "OverflowException", "RangeException", "UnderflowException", "UnexpectedValueException",
    "BadFunctionCallException", "BadMethodCallException", "DomainException", "InvalidArgumentException", "LengthException",
    "OutOfRangeException", "PhpAssertionError", "_PhpArray",
})

__all__ = ["PhpPythonGenerator"]
