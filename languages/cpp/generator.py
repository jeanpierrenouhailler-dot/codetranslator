"""Structured IR (from Python) -> C++20.

A Python module becomes a header (.hpp) whose content sits in a namespace named after the module
path (`pkg/utils.py` -> `pkg::utils`). Types come from the Python annotations (int -> std::int64_t,
float -> double, str -> std::string, bool -> bool, list[T] -> pyrt::list<T>, a shared reference as
in Python), or are inferred. Where Python and C++ differ (division, modulo, indexing, truthiness,
equality, text of values, exceptions), the code calls a function of `pyrt` (runtime.py) that
reproduces the Python behaviour.

C++ does not fix the order in which the operands of `a + b` or the arguments of `f(a, b)` are
evaluated; Python evaluates from left to right. When that order could be seen (two calls, a call
next to a read of a list, two different exceptions), the operands are evaluated first, in order,
in an immediately invoked lambda.
"""

from __future__ import annotations

import math
import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRModule, IRStatement, IRType
from engine.validation.semantics import nonzero_literal

from .naming import header, namespace
from .runtime import block, closure

INDENT = "    "
I64, F64, STR, BOOL, NONE = "std::int64_t", "double", "std::string", "bool", "std::nullopt_t"
_PRIMITIVE = {"int": I64, "float": F64, "string": STR, "bool": BOOL}
EXCEPTIONS = frozenset({
    "BaseException", "Exception", "ArithmeticError", "ZeroDivisionError", "OverflowError", "LookupError", "IndexError",
    "KeyError", "ValueError", "TypeError", "RuntimeError", "NotImplementedError", "RecursionError", "AssertionError",
})
# pyrt function -> block of runtime.py that defines it
_BLOCK = {
    "index": "sequence", "len": "sequence", "item": "sequence", "store": "sequence", "iter": "sequence",
    "div": "arith", "floordiv": "arith", "mod": "arith", "ipow": "arith", "fpow": "arith",
    "truthy": "logic", "eq": "logic",
    "str": "show", "repr": "show", "print": "show",
    "to_int": "convert", "to_float": "convert", "round": "convert", "sqrt": "convert", "floor": "convert", "ceil": "convert",
    "abs": "convert", "min": "convert", "max": "convert",
}
WRAP_FLAG = "-fwrapv"  # a std::int64_t wraps around like a Java long: the flag makes it defined behaviour


@dataclass
class _C:
    """Emitted expression: code, static C++ type (None when unknown) and what its evaluation can do.

    `calls`: runs code that can print or change a list; `reads`: reads the content of a list;
    `raises`: the Python exceptions it can raise (one tag per message).
    """

    code: str
    type: str | None = None
    infix: bool = False
    calls: bool = False
    reads: bool = False
    raises: frozenset[str] = field(default_factory=frozenset)
    literal: bool = False
    # When the code is a lambda that only fixes the order of evaluation: its declarations and its result.
    prelude: tuple[str, ...] = ()
    result: str = ""
    wrapped: str = ""

    @property
    def effects(self) -> bool:
        return self.calls or self.reads or bool(self.raises)


def cpp_type(ir_type: IRType | None) -> str | None:
    if ir_type is None:
        return None
    if ir_type.name in _PRIMITIVE:
        return _PRIMITIVE[ir_type.name]
    if ir_type.name == "array" and ir_type.type_args:
        inner = cpp_type(ir_type.type_args[0])
        return f"pyrt::list<{inner}>" if inner else None
    return None


def _element(list_type: str | None) -> str | None:
    if list_type and list_type.startswith("pyrt::list<") and list_type.endswith(">"):
        return list_type[len("pyrt::list<"):-1]
    return None


def _plain(cpp: str | None) -> str | None:
    """The value type of an optional."""
    if cpp and cpp.startswith("std::optional<") and cpp.endswith(">"):
        return cpp[len("std::optional<"):-1]
    return cpp


def _is_list(cpp: str | None) -> bool:
    return _element(cpp) is not None


def _merge(*parts: _C) -> dict[str, object]:
    return {
        "calls": any(p.calls for p in parts), "reads": any(p.reads for p in parts),
        "raises": frozenset().union(*(p.raises for p in parts)),
    }


def _order_visible(parts: list[_C]) -> bool:
    """True when evaluating `parts` in another order than left to right could change what is observed."""
    calls = sum(p.calls for p in parts)
    effectful = sum(p.effects for p in parts)
    if calls >= 2 or calls and effectful >= 2:
        return True
    raising = [p.raises for p in parts if p.raises]
    return len(raising) >= 2 and (len(set(raising)) > 1 or any(len(r) > 1 for r in raising))


class CppGenerator:
    """Deterministic generator from a Python IRModule to one C++ header."""

    def __init__(self, program: bool = False) -> None:
        # program: also emit int main(), for a module translated alone
        self.program = program
        self.diagnostics: list[Diagnostic] = []
        self._helpers: set[str] = set()
        self._aliases: dict[str, str] = {}  # local name -> ::ns::member, or ::ns for a namespace
        self._returns: dict[str, str | None] = {}
        self._implicit_none: set[str] = set()
        self._globals: dict[str, str | None] = {}
        self._scope: dict[str, str | None] | None = None
        self._function_return: str | None = None
        self._math: set[str] = set()
        self._math_functions: dict[str, str] = {}
        self._seen_returns: list[str | None] | None = None
        self._local = False  # inside a function body: lambdas capture by reference
        self._temp = 0
        self._in_finally = False
        self._function_scope: dict[str, str | None] = {}
        self._hoisted: list[str] = []

    # -- module -------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics, self._helpers, self._aliases = [], set(), {}
        self._math, self._math_functions, self._temp = set(), {}, 0
        own = header(module.path)
        space = namespace(own)
        comments = [f"// {_comment(part.strip())}" for c in module.comments for part in c.strip().splitlines() if part.strip()]
        includes: list[str] = []

        for imp in module.imports:
            if imp.source == "math" and imp.target_specifier is None:
                if imp.import_kind == "namespace":
                    self._math.add(imp.alias or "math")
                self._math_functions.update({b.local_name: b.name for b in imp.bindings})
                continue
            if imp.target_specifier is None:
                self._warn("IMPORT_NOT_RESOLVED", f"Import '{imp.source}' non résolu automatiquement en C++.")
                comments.append(f"// TODO(import): {_comment(imp.source)}")
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(own), imp.target_specifier))
            includes.append(f'#include "{imp.target_specifier.removeprefix("./")}"')
            other = "::" + namespace(target)
            if imp.import_kind == "namespace":
                self._aliases[imp.alias or imp.source.split(".")[-1]] = other
            for binding in imp.bindings:
                self._aliases[binding.local_name] = f"{other}::{binding.name}"

        self._globals = {}
        for const in module.constants:
            self._globals[const.name] = cpp_type(const.type_ref) or self._infer(const.value)
        for var in module.variables:
            self._globals[var.name] = cpp_type(var.type_ref) or (self._infer(var.initializer) if var.initializer else None)
        self._returns = {fn.name: None for fn in module.functions}
        for fn in module.functions:
            self._returns[fn.name] = self._return_type(fn)
        # Python returns None when the end of the body is reached: the value becomes optional.
        self._implicit_none = {
            fn.name for fn in module.functions if self._returns[fn.name] not in (None, "void") and not _always_returns(fn.body)
        }
        for name in self._implicit_none:
            self._returns[name] = f"std::optional<{self._returns[name]}>"

        body: list[str] = ["using namespace std::string_literals;"]
        signatures = {fn.name: self._signature(fn) for fn in module.functions}
        if module.functions:  # declared first: a function can call one defined after it
            body += ["", *(f"{self._signature(fn, defaults=False)[0]};" for fn in module.functions)]
        fields: list[str] = []
        for const in module.constants:
            fields += self._field(const.name, self._globals[const.name], const.value, final=True, node=const)
        for var in module.variables:
            fields += self._field(var.name, self._globals[var.name], var.initializer, final=False, node=var)
        if fields:
            body += ["", *fields]
        with_defaults = [text for text, defaulted in signatures.values() if defaulted]
        if with_defaults:
            body += ["", "// Valeurs par défaut des paramètres.", *(f"{text};" for text in with_defaults)]
        notes = [s for s in module.statements if s.kind == "comment"]
        if len(notes) == len(module.statements):
            body += ["", *(line for s in notes for line in self._stmt(s, 0))] if notes else []
        else:
            self._enter({})
            body += ["", "// Exécuté au démarrage du programme (en Python : à l'import du module).",
                     "inline const bool module_init_ = pyrt::run_module([] {"]
            body += self._body(module.statements)
            body.append("});")
            self._helpers.add("run_module")
        for fn in module.functions:
            body += ["", *self._function(fn, signatures[fn.name][1])]
        if module.entry_statements:
            self._enter({})
            self._function_return = "void"
            body += ["", "/** Le bloc __main__ du module Python. */", "inline void run_main() {"]
            body += self._body(module.entry_statements)
            body.append("}")
            self._info(
                "ENTRY_POINT_EXTRACTED",
                f"Le bloc __main__ devient la fonction {space}::run_main() ; le lanceur la passe à pyrt::run_program depuis main().",
            )
        self._local = False

        guard = "CODETRANSLATOR_" + re.sub(r"\W", "_", posixpath.splitext(own)[0]).upper() + "_HPP"
        runtime = [block(name) for name in closure({_BLOCK.get(h, "core") for h in self._helpers})]
        lines = [*comments, *([""] if comments else []), f"#ifndef {guard}", f"#define {guard}", ""]
        if includes:
            lines += [*sorted(set(includes)), ""]
        lines += ["\n\n".join(runtime), "", f"namespace {space} {{", ""]
        lines += [INDENT + line if line else "" for line in body]
        lines += ["", f"}}  // namespace {space}"]
        if self.program:
            lines += ["", "/** Point d'entrée : un module traduit seul est aussi un programme. */"]
            if module.entry_statements:
                lines.append(f"int main() {{\n{INDENT}return pyrt::run_program({space}::run_main);\n}}")
            else:
                lines.append(f"int main() {{\n{INDENT}return 0;  // le code de niveau module s'exécute avant main()\n}}")
        lines += ["", f"#endif  // {guard}"]
        return "\n".join(lines) + "\n", self.diagnostics

    def _enter(self, scope: dict[str, str | None]) -> None:
        self._scope, self._local, self._temp = scope, True, 0
        self._function_scope, self._hoisted = scope, []

    def _body(self, stmts: tuple[IRStatement, ...]) -> list[str]:
        """A function body; the variables first assigned in a nested block are declared at its start."""
        lines = self._block(stmts, 1)
        return [*self._hoisted, *lines]

    def _field(self, name: str, cpp: str | None, value: IRExpression | None, *, final: bool, node: object) -> list[str]:
        self._scope, self._local = {}, False
        if value is None:
            if cpp is None:
                self._error("TYPE_REQUIRED", f"Le type de '{name}' ne peut pas être déterminé : annotez-le.", node)
            return [f"inline {'const ' if final else ''}{cpp or 'auto'} {name}{{}};"]
        init = self._value(value, cpp)
        code = init.code
        if init.effects:
            # An exception while a global is initialised would end the program without Python's message.
            self._helpers.add("run_module")
            code = f"pyrt::run_init([] {{ return {code}; }})"
        return [f"inline {'const ' if final else ''}{cpp or init.type or 'auto'} {name} = {code};"]

    # -- functions -------------------------------------------------------------------------------
    def _return_type(self, fn: IRFunction) -> str | None:
        if fn.return_type is not None:
            return "void" if fn.return_type.name in ("null", "void") else cpp_type(fn.return_type)
        if not any(s.kind == "return" and s.return_stmt and s.return_stmt.value for s in _walk_statements(fn.body)):
            return "void"
        # Without annotation: generate the body once, without keeping anything, to read the type of the values returned.
        saved = (self._helpers, self.diagnostics, self._seen_returns)
        self._helpers, self.diagnostics, self._seen_returns = set(), [], []
        try:
            self._function(fn, False)
            found = [t for t in self._seen_returns if t not in (None, NONE)]
        finally:
            self._helpers, self.diagnostics, self._seen_returns = saved
        return found[0] if found and all(t == found[0] for t in found) else None

    def _parameters(self, fn: IRFunction) -> list[tuple[str, str]]:
        params = []
        for p in fn.parameters:
            ptype = cpp_type(p.type_ref)
            if ptype is None:
                if self._seen_returns is None:
                    self._error(
                        "TYPE_REQUIRED",
                        f"Le paramètre '{p.name}' de {fn.name}() n'a pas de type traduisible : C++ exige un type. "
                        "Annotez-le (int, float, str, bool, list[...]).",
                        p,
                    )
                ptype = "auto"
            params.append((ptype, p.name))
        return params

    def _signature(self, fn: IRFunction, defaults: bool = True) -> tuple[str, bool]:
        """`inline T f(A a, B b = 2)` and whether a default value is part of it."""
        params = self._parameters(fn)
        returns = self._returns[fn.name] or "auto"
        parts, defaulted = [], False
        for (ptype, name), p in zip(params, fn.parameters, strict=True):
            text = f"{ptype} {name}"
            if p.default_value is not None and defaults:
                defaulted = True
                if p.default_value.kind == "array" or _is_list(ptype):
                    self._unsupported(
                        f"Valeur par défaut de '{p.name}' : Python crée la liste une seule fois et la partage entre les appels, "
                        "C++ en créerait une nouvelle à chaque appel.",
                        p,
                    )
                self._scope, self._local = {}, False
                text += f" = {self._value(p.default_value, ptype).code}"
            parts.append(text)
        return f"inline {returns} {fn.name}({', '.join(parts)})", defaulted

    def _function(self, fn: IRFunction, _defaulted: bool) -> list[str]:
        lines: list[str] = []
        params = self._parameters(fn)
        returns = self._returns.get(fn.name)
        if returns is None and self._seen_returns is None:
            self._error("TYPE_REQUIRED", f"Le type de retour de {fn.name}() ne peut pas être déterminé : annotez-le.", fn)
        returns = returns or "auto"
        doc = [_comment(line) for line in (fn.docstring or "").replace("*/", "*\\/").splitlines()]
        if len(doc) == 1:
            lines.append(f"/** {doc[0]} */")
        elif doc:
            lines += ["/**", *(f" * {part}".rstrip() for part in doc), " */"]
        self._enter({n: t for t, n in params})
        self._function_return = returns
        inner = self._body(fn.body)
        if fn.name in self._implicit_none and self._seen_returns is None:
            inner.append(f"{INDENT}return std::nullopt;  // fin de la fonction : None en Python")
        text = "\n".join(inner)
        unused = {n for _, n in params if not re.search(r"\b" + re.escape(n) + r"\b", text)}
        shown = [f"{'[[maybe_unused]] ' if n in unused else ''}{t} {n}" for t, n in params]
        lines.append(f"inline {returns} {fn.name}({', '.join(shown)}) {{")
        lines += inner
        lines.append("}")
        return lines

    # -- statements -------------------------------------------------------------------------------
    def _block(self, stmts: tuple[IRStatement, ...], indent: int, **names: str | None) -> list[str]:
        outer = self._scope
        self._scope = {**(outer or {}), **names}
        lines: list[str] = []
        for stmt in stmts:
            lines += self._stmt(stmt, indent)
        self._scope = outer
        return lines

    def _stmt(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = INDENT * indent
        scope = self._scope if self._scope is not None else {}
        if stmt.kind == "comment":
            return [f"{pad}// {_comment(part.strip())}" for part in (stmt.text or "").splitlines() if part.strip()]

        if stmt.kind == "return" and stmt.return_stmt is not None:
            if self._in_finally:
                self._unsupported("return dans un bloc finally n'est pas traduit vers C++.", stmt)
            if stmt.return_stmt.value is None:
                return [f"{pad}return std::nullopt;" if (self._function_return or "").startswith("std::optional<") else f"{pad}return;"]
            value = self._value(stmt.return_stmt.value, self._function_return)
            if self._seen_returns is not None:
                self._seen_returns.append(value.type)
            before, code = self._unwrap(value, pad)
            return [*before, f"{pad}return {code};"]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            declared = cpp_type(v.type_ref)
            initial = self._value(v.initializer, declared) if v.initializer is not None else None
            if v.name in scope:
                return [f"{pad}{v.name} = {initial.code if initial else '{}'};"]
            ctype = declared or (initial.type if initial else None)
            scope[v.name] = ctype
            if initial is None:
                return [f"{pad}{ctype or 'auto'} {v.name}{{}};"]
            before, code = self._unwrap(initial, pad)
            return [*before, f"{pad}{_declared(ctype)} {v.name} = {code};"]

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            return self._assignment(stmt, indent, scope)

        if stmt.kind == "expression" and stmt.expression is not None:
            if stmt.expression.kind != "call":
                self._unsupported("Une expression isolée sans appel n'est pas traduite vers C++.", stmt)
                return [f"{pad}// UNSUPPORTED_STMT"]
            before, code = self._unwrap(self._expr(stmt.expression), pad)
            return [*before, f"{pad}{code};"]

        if stmt.kind in ("break", "continue"):
            if self._in_finally:
                self._unsupported(f"{stmt.kind} dans un bloc finally n'est pas traduit vers C++.", stmt)
            return [f"{pad}{stmt.kind};"]

        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            lines = [f"{pad}if ({self._cond(c.test)}) {{", *self._block(c.consequent, indent + 1)]
            alternate = c.alternate
            while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None:
                nested = alternate[0].condition_stmt
                lines += [f"{pad}}} else if ({self._cond(nested.test)}) {{", *self._block(nested.consequent, indent + 1)]
                alternate = nested.alternate
            if alternate:
                lines += [f"{pad}}} else {{", *self._block(alternate, indent + 1)]
            return [*lines, f"{pad}}}"]

        if stmt.kind == "loop" and stmt.loop_stmt is not None:
            return self._loop(stmt, indent)

        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            return self._exception_stmt(stmt, indent)

        self._unsupported(f"Instruction IR non générée en C++ : {stmt.kind}", stmt)
        return [f"{pad}// UNSUPPORTED_STMT: {stmt.kind}"]

    def _exception_type(self, python: str, stmt: IRStatement, raising: bool) -> str:
        if python not in EXCEPTIONS:
            self._warn(
                "EXCEPTION_TYPE_LOST",
                f"L'exception Python {python} n'existe pas dans pyrt : elle devient pyrt::Exception"
                + ("." if raising else ", et le catch intercepte aussi les autres exceptions."),
                stmt,
            )
            return "pyrt::Exception"
        return f"pyrt::{python}"

    def _exception_stmt(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = INDENT * indent
        ex = stmt.exception_stmt
        assert ex is not None
        if ex.action == "raise":
            if self._in_finally:
                self._unsupported("raise dans un bloc finally n'est pas traduit vers C++.", stmt)
            if ex.error_type is None:
                return [f"{pad}throw;"]
            cpp = self._exception_type(ex.error_type.name, stmt, raising=True)
            if ex.message_expr is None:
                return [f"{pad}throw {cpp}();"]
            message = self._expr(ex.message_expr)
            if ex.error_type.name == "KeyError":  # str(KeyError("b")) is 'b' in Python
                text = self._call_helper("repr", [message], STR).code
            else:
                text = message.code if message.type == STR else self._call_helper("str", [message], STR).code
            return [f"{pad}throw {cpp}({text});"]
        lines: list[str] = []
        inner = indent
        if ex.finally_body:
            # C++ has no finally: an object runs the block when it leaves its scope (end, return or exception).
            self._helpers.add("finally_guard")
            saved = self._in_finally
            self._in_finally = True
            final = self._block(ex.finally_body, indent + 2)
            self._in_finally = saved
            name = self._name("finally")
            lines += [f"{pad}{{", f"{pad}{INDENT}pyrt::finally_guard {name}([&] {{", *final, f"{pad}{INDENT}}});"]
            inner = indent + 1
        ipad = INDENT * inner
        if ex.catch_body or not ex.finally_body:
            caught = self._exception_type(ex.error_type.name if ex.error_type else "Exception", stmt, raising=False)
            binding = ex.binding_name
            lines += [f"{ipad}try {{", *self._block(ex.try_body, inner + 1)]
            declared = f"const {caught}& {binding}" if binding else f"const {caught}&"
            names = {binding: caught} if binding else {}
            lines += [f"{ipad}}} catch ({declared}) {{", *self._block(ex.catch_body, inner + 1, **names), f"{ipad}}}"]
        else:
            lines += self._block(ex.try_body, inner)
        if ex.finally_body:
            lines.append(f"{pad}}}")
        return lines

    def _assignment(self, stmt: IRStatement, indent: int, scope: dict[str, str | None]) -> list[str]:
        assert stmt.target is not None and stmt.expression is not None
        pad = INDENT * indent
        op = stmt.operator or "="
        target = stmt.target
        if target.kind == "index" and len(target.operands) == 2:
            values_expr, index_expr = target.operands
            base = self._expr(values_expr)
            element = _element(base.type)
            index = self._expr(index_expr)
            if op == "=":
                value = self._value(stmt.expression, element)
                # Python evaluates the value, then the list, then the index.
                store = self._ordered(
                    [value, base, index], lambda c: _C(f"pyrt::store({c[0]}, {c[1]}, {c[2]})"), helper="store",
                    raises=frozenset({"index:store"}),
                )
                before, code = self._unwrap(store, pad)
                return [*before, f"{pad}{code};"]
            # values[i] op= v: Python reads the list and the index once.
            self._helpers.add("index")
            lines = [f"{pad}{{"]
            name = base.code
            if values_expr.kind != "identifier":
                name = self._name("list")
                lines.append(f"{pad}{INDENT}{_declared(base.type)} {name} = {base.code};")
            at = self._name("at")
            lines.append(f'{pad}{INDENT}const std::size_t {at} = pyrt::index({name}.size(), {index.code}, "list index out of range");')
            current = _C(f"{name}.items()[{at}]", element, reads=True)
            updated = self._arith(op[:-1], current, self._expr(stmt.expression), stmt.expression)
            lines += [f"{pad}{INDENT}{name}.items()[{at}] = {updated.code};", f"{pad}}}"]
            return lines
        if target.kind != "identifier":
            self._unsupported("Seules les variables et les éléments de liste peuvent être affectés.", stmt)
            return [f"{pad}// UNSUPPORTED_ASSIGNMENT"]
        name = target.raw
        # In a function, Python makes every assigned name local: only the scope says what exists.
        if name not in scope and name in self._function_scope:
            scope[name] = self._function_scope[name]
        known = name in scope
        ctype = scope.get(name) if known else self._globals.get(name)
        if op == "=":
            value = self._value(stmt.expression, ctype)
            if not known:
                scope[name] = value.type
                if indent != 1:
                    # Python: the variable belongs to the whole function. Declared at its start, it outlives the block.
                    if value.type in (None, NONE, "void"):
                        self._unsupported(
                            f"'{name}' est affectée pour la première fois dans un bloc imbriqué et son type ne peut pas être "
                            "déterminé : annotez-la au début de la fonction.",
                            stmt,
                        )
                    self._function_scope[name] = value.type
                    self._hoisted.append(f"{INDENT}{value.type or 'auto'} {name}{{}};")
                    before, code = self._unwrap(value, pad)
                    return [*before, f"{pad}{name} = {code};"]
                before, code = self._unwrap(value, pad)
                return [*before, f"{pad}{_declared(value.type)} {name} = {code};"]
            before, code = self._unwrap(value, pad)
            return [*before, f"{pad}{name} = {code};"]
        current = _C(name, ctype)
        right = self._expr(stmt.expression)
        if _is_list(ctype) or _is_list(right.type):
            self._unsupported(f"'{op}' sur une liste n'est pas traduit vers C++.", stmt)
        if ctype == I64 and right.type == F64 or op == "/=" and ctype == I64:
            self._error(
                "TYPE_CHANGE",
                f"'{name}' est un entier et deviendrait décimal : en C++ une variable garde son type. Déclarez-la en float.",
                stmt,
            )
        if op in ("+=", "-=", "*=") and ctype is not None and right.type is not None:
            return [f"{pad}{name} {op} {right.code};"]
        return [f"{pad}{name} = {self._arith(op[:-1], current, right, stmt.expression).code};"]

    def _loop(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = INDENT * indent
        lp = stmt.loop_stmt
        assert lp is not None
        if lp.loop_kind == "while" and lp.condition is not None:
            return [f"{pad}while ({self._cond(lp.condition)}) {{", *self._block(lp.body, indent + 1), f"{pad}}}"]
        if lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
            iterable = self._expr(lp.iterable)
            element = STR if iterable.type == STR else _element(iterable.type)
            self._helpers.add("iter")
            head = f"{pad}for ({element or 'auto'} {lp.binding_name} : pyrt::iter({iterable.code})) {{"
            return [head, *self._block(lp.body, indent + 1, **{lp.binding_name: element}), f"{pad}}}"]
        if (
            lp.loop_kind == "for" and lp.binding_name and lp.init_stmt and lp.init_stmt.variable_decl and lp.condition
            and lp.update_stmt and lp.update_stmt.expression is not None and len(lp.condition.operands) == 2
        ):
            name = lp.binding_name
            start = self._expr(lp.init_stmt.variable_decl.initializer) if lp.init_stmt.variable_decl.initializer else _C("0", I64)
            self._scope = {**(self._scope or {}), name: I64}
            stop = self._expr(lp.condition.operands[1])
            step = self._expr(lp.update_stmt.expression)
            update = "++{}" if step.code == "1" else "--{}" if step.code == "-1" else (
                f"{{}} -= {step.code[1:]}" if step.code.startswith("-") else f"{{}} += {step.code}"
            )
            # range(): the bounds are evaluated once, and assigning the variable in the body does not change the iterations.
            counter = name
            heads = [f"{I64} {name} = {start.code}"]
            if lp.condition.operands[1].kind != "literal":
                limit = self._name("stop")
                heads.append(f"{limit} = {stop.code}")
                stop = _C(limit, I64)
            rebinds = name in _assigned_names(lp.body)
            if rebinds:
                counter = self._name(name)
                heads[0] = f"{I64} {counter} = {start.code}"
            test = f"{counter} {lp.condition.operator} {stop.code}"
            head = f"{pad}for ({', '.join(heads)}; {test}; {update.format(counter)}) {{"
            body = self._block(lp.body, indent + 1, **{name: I64})
            if rebinds:
                body.insert(0, f"{pad}{INDENT}{I64} {name} = {counter};")
            return [head, *body, f"{pad}}}"]
        self._unsupported("Forme de boucle non convertible proprement vers C++.", stmt)
        return [f"{pad}// UNSUPPORTED_LOOP"]

    # -- expressions -------------------------------------------------------------------------------
    def _name(self, stem: str) -> str:
        self._temp += 1
        return f"{stem}_{self._temp}_"

    def _type_of(self, name: str) -> str | None:
        scope = self._scope or {}
        if name in scope:
            return scope[name]
        return self._function_scope[name] if name in self._function_scope else self._globals.get(name)

    def _infer(self, expr: IRExpression | None) -> str | None:
        """Static type of an expression, without emitting anything."""
        if expr is None:
            return None
        saved = (self._scope, self._helpers, self.diagnostics, self._local, self._temp)
        self._scope, self._helpers, self.diagnostics = {}, set(), []
        try:
            return self._expr(expr).type
        finally:
            self._scope, self._helpers, self.diagnostics, self._local, self._temp = saved

    def _ordered(
        self, parts: list[_C], build: Callable[[list[str]], _C], *, helper: str | None = None,
        raises: frozenset[str] = frozenset(), calls: bool = False, reads: bool = False,
    ) -> _C:
        """Combine `parts`, evaluated from left to right as in Python when their order could be seen."""
        if helper:
            self._helpers.add(helper)
        effects = _merge(*parts)
        effects["raises"] = effects["raises"] | raises  # type: ignore[operator]
        effects["calls"] = effects["calls"] or calls
        effects["reads"] = effects["reads"] or reads
        if not _order_visible(parts):
            return replace(build([p.code for p in parts]), **effects)  # type: ignore[arg-type]
        lines, codes = [], []
        for part in parts:
            if part.effects:
                name = self._name("arg")
                lines.append(f"{_declared(part.type, const=True)} {name} = {part.code};")
                codes.append(name)
            else:
                codes.append(part.code)
        inner = build(codes)
        capture = "[&]" if self._local else "[]"
        code = f"{capture} {{ {' '.join(lines)} return {inner.code}; }}()"
        return replace(
            inner, code=code, infix=False, prelude=tuple(lines), result=inner.code, wrapped=code, **effects  # type: ignore[arg-type]
        )

    def _unwrap(self, c: _C, pad: str) -> tuple[list[str], str]:
        """At the level of a statement, the values evaluated first become declarations before it."""
        if c.wrapped and c.code == c.wrapped and self._local:
            return [f"{pad}{line}" for line in c.prelude], c.result
        return [], c.code

    def _call_helper(self, name: str, args: list[_C], result: str | None, raises: frozenset[str] = frozenset(), reads: bool = False) -> _C:
        return self._ordered(args, lambda c: _C(f"pyrt::{name}({', '.join(c)})", result), helper=name, raises=raises, reads=reads)

    def _value(self, expr: IRExpression | None, expected: str | None) -> _C:
        """An expression stored where `expected` is declared: a list literal takes its element type."""
        if expr is None:
            return _C("std::nullopt", NONE)
        if expr.kind == "array" and expected and _is_list(_plain(expected)):
            return self._list(expr, _plain(expected))
        c = self._expr(expr)
        if _plain(expected) == F64 and c.type == I64 and c.literal and re.fullmatch(r"-?\d+", c.code):
            return replace(c, code=f"{c.code}.0", type=F64)
        return c

    def _list(self, expr: IRExpression, expected: str | None) -> _C:
        self._helpers.add("list")
        inner = _element(expected)
        items = [self._value(e, inner) for e in expr.operands]
        if inner == F64:  # no narrowing in braces: an int becomes a double explicitly
            items = [replace(i, code=f"static_cast<double>({i.code})") if i.type == I64 else i for i in items]
        types = {i.type for i in items}
        element = inner or (next(iter(types)) if len(types) == 1 and None not in types else None)
        if element is None:
            self._error("TYPE_REQUIRED", "Le type des éléments de cette liste ne peut pas être déterminé : annotez la variable.", expr)
            element = "auto"
        ctype = f"pyrt::list<{element}>"
        # Braces evaluate the elements from left to right.
        return _C(f"{ctype}{{{', '.join(i.code for i in items)}}}", ctype, **_merge(*items))  # type: ignore[arg-type]

    def _operand(self, expr: IRExpression) -> _C:
        c = self._expr(expr)
        return replace(c, code=f"({c.code})", infix=False) if c.infix else c

    def _cond(self, expr: IRExpression) -> str:
        """Expression used as a condition: Python truthiness made explicit."""
        if expr.kind == "binary" and expr.operator in ("and", "or") and len(expr.operands) == 2:
            op = "&&" if expr.operator == "and" else "||"
            parts = [self._cond(e) for e in expr.operands]
            lower = (" || ", " ? ") if op == "&&" else (" ? ",)
            return " ".join((f"({p})" if _top_level(p, lower) else p) for p in (parts[0], op, parts[1]))
        if expr.kind == "unary" and expr.operator in ("not", "!") and expr.operands:
            return f"!{_atom(self._cond(expr.operands[0]))}"
        return self._truth(self._expr(expr)).code

    def _truth(self, c: _C) -> _C:
        if c.type == BOOL:
            return c
        self._helpers.add("truthy")
        return replace(c, code=f"pyrt::truthy({c.code})", type=BOOL, infix=False, reads=c.reads or _is_list(c.type))

    def _expr(self, expr: IRExpression) -> _C:
        kind = expr.kind
        if kind == "literal":
            return self._literal(expr)
        if kind == "identifier":
            if expr.raw in self._aliases:
                return _C(self._aliases[expr.raw])
            return _C(expr.raw, self._type_of(expr.raw))
        if kind == "array":
            return self._list(expr, None)
        if kind == "index" and len(expr.operands) == 2:
            sequence = self._expr(expr.operands[0])
            index = self._expr(expr.operands[1])
            text = sequence.type == STR
            result = STR if text else _element(sequence.type)
            tag = "index:str" if text else "index:list"
            return self._call_helper("item", [sequence, index], result, frozenset({tag}), reads=not text)
        if kind == "member" and len(expr.operands) == 1:
            owner = expr.operands[0]
            if owner.kind == "identifier" and owner.raw in self._aliases:
                return _C(f"{self._aliases[owner.raw]}::{expr.raw}")
            self._unsupported(f"Accès à l'attribut '{expr.raw}' non traduit vers C++.", expr)
            return _C(f"{self._operand(owner).code}.{expr.raw}")
        if kind == "unary" and len(expr.operands) == 1:
            if expr.operator in ("not", "!"):
                inner = self._truth(self._expr(expr.operands[0]))
                return replace(inner, code=f"!{_atom(inner.code)}", type=BOOL, infix=False)
            operand = self._operand(expr.operands[0])
            code = f"({operand.code})" if operand.code.startswith(("-", "+")) else operand.code
            if expr.operator == "+":
                return operand
            literal = expr.operands[0].kind == "literal"
            return replace(operand, code=f"{expr.operator}{code}", infix=not literal)
        if kind == "binary" and len(expr.operands) == 2:
            return self._binary(expr)
        if kind == "call" and expr.operands:
            return self._call(expr)
        self._unsupported(f"Expression IR non générée en C++ : {kind}", expr)
        return _C(expr.raw or "std::nullopt")

    def _literal(self, expr: IRExpression) -> _C:
        raw = expr.raw or ""
        if expr.literal_type == "bool":
            return _C("true" if raw == "true" else "false", BOOL, literal=True)
        if expr.literal_type == "null":
            return _C("std::nullopt", NONE, literal=True)
        if expr.literal_type == "string":
            text = _string(raw)
            if text is None:
                self._unsupported("Texte contenant un caractère de substitution isolé : il n'a pas d'encodage UTF-8.", expr)
                text = '""s'
            return _C(text, STR, literal=True)
        if expr.literal_type == "float":
            special = {"inf": "HUGE_VAL", "-inf": "(-HUGE_VAL)", "nan": "std::nan(\"\")"}
            return _C(special.get(raw, raw), F64, literal=True)
        if expr.literal_type == "int":
            value = int(raw)
            if value > 2**63 - 1:
                return _C(f"static_cast<{I64}>({value}ULL)", I64, literal=True)
            return _C(raw, I64, literal=True)
        return _C(raw, literal=True)

    def _binary(self, expr: IRExpression) -> _C:
        op = expr.operator or ""
        left_expr, right_expr = expr.operands
        if op in ("and", "or"):
            left, right = self._expr(left_expr), self._expr(right_expr)
            if left.type == BOOL and right.type == BOOL:
                code = f"{_paren(left)} {'&&' if op == 'and' else '||'} {_paren(right)}"
                return _C(code, BOOL, infix=True, **_merge(left, right))  # type: ignore[arg-type]
            if left.type != right.type or left.type is None:
                self._unsupported(
                    f"'{op}' rend une de ses deux valeurs : ici elles n'ont pas le même type, ce qu'une expression C++ ne permet pas.",
                    expr,
                )
            self._helpers.add("truthy")
            name = self._name("value")
            first, second = (right.code, name) if op == "and" else (name, right.code)
            capture = "[&]" if self._local else "[]"
            code = f"{capture} {{ {_declared(left.type)} {name} = {left.code}; return pyrt::truthy({name}) ? {first} : {second}; }}()"
            return _C(code, left.type, **_merge(left, right))  # type: ignore[arg-type]
        if op in ("==", "!="):
            left, right = self._operand(left_expr), self._operand(right_expr)
            same = left.type == right.type and left.type in (I64, F64, BOOL, STR)
            if same:
                return self._ordered([left, right], lambda c: _C(f"{c[0]} {op} {c[1]}", BOOL, infix=True))
            reads = _is_list(left.type) or _is_list(right.type)
            equal = self._call_helper("eq", [left, right], BOOL, reads=reads)
            return equal if op == "==" else replace(equal, code=f"!{equal.code}")
        if op in ("<", "<=", ">", ">="):
            left, right = self._operand(left_expr), self._operand(right_expr)
            return self._ordered([left, right], lambda c: _C(f"{c[0]} {op} {c[1]}", BOOL, infix=True))
        return self._arith(op, self._expr(left_expr), self._expr(right_expr), right_expr)

    def _arith(self, op: str, left: _C, right: _C, right_expr: IRExpression) -> _C:
        """Arithmetic with Python semantics; `right_expr` tells whether the divisor can be zero."""
        numeric = _number_type(left.type, right.type)
        checked = not nonzero_literal(right_expr)
        kind = "int" if numeric == I64 else "float"
        if op == "/":
            if not checked:
                cast = "static_cast<double>" if numeric == I64 else ""
                return self._ordered(
                    [left, right], lambda c: _C(f"{cast}({c[0]}) / {c[1]}" if cast else f"{_paren_code(c[0], left)} / {c[1]}", F64, infix=True)
                )
            return self._call_helper("div", [left, right], F64, frozenset({f"div:{kind}"}))
        if op in ("//", "%"):
            helper = "floordiv" if op == "//" else "mod"
            return self._call_helper(helper, [left, right], numeric, frozenset({f"{helper}:{kind}"}) if checked else frozenset())
        if op == "**":
            exponent = right_expr.raw if right_expr.kind == "literal" and right_expr.literal_type == "int" else None
            if exponent is not None and _plain(left.type) == I64:
                return self._call_helper("ipow", [left, right], I64)
            return self._call_helper("fpow", [left, right], F64, frozenset({"pow"}))
        if op == "+" and STR in (left.type, right.type):
            return self._ordered([left, right], lambda c: _C(f"{_paren_code(c[0], left)} + {_paren_code(c[1], right)}", STR, infix=True))
        if op in ("+", "-", "*"):
            if _is_list(left.type) or _is_list(right.type):
                self._unsupported(f"'{op}' sur des listes n'est pas traduit vers C++.", right_expr)
            return self._ordered(
                [left, right], lambda c: _C(f"{_paren_code(c[0], left)} {op} {_paren_code(c[1], right)}", numeric, infix=True)
            )
        self._unsupported(f"Opérateur '{op}' non traduit vers C++.", right_expr)
        return _C(f"{_paren(left)} {op} {_paren(right)}", None, infix=True)

    def _call(self, expr: IRExpression) -> _C:
        callee_expr, arg_exprs = expr.operands[0], expr.operands[1:]
        args = [self._expr(a) for a in arg_exprs]
        local = callee_expr.kind == "identifier" and callee_expr.raw in ((self._scope or {}) | self._globals | self._returns)
        if callee_expr.kind == "identifier" and not local and callee_expr.raw not in self._aliases:
            builtin = self._builtin(self._math_functions.get(callee_expr.raw, callee_expr.raw), args, expr, arg_exprs)
            if builtin is not None:
                return builtin
        if callee_expr.kind == "member" and len(callee_expr.operands) == 1:
            base_expr = callee_expr.operands[0]
            member = callee_expr.raw
            if base_expr.kind == "identifier" and base_expr.raw in self._math and member in ("sqrt", "floor", "ceil"):
                builtin = self._builtin(member, args, expr, arg_exprs)
                if builtin is not None:
                    return builtin
            if base_expr.kind == "identifier" and base_expr.raw in self._aliases:
                owner = self._aliases[base_expr.raw]
                return self._ordered(args, lambda c: _C(f"{owner}::{member}({', '.join(c)})"), calls=True)
            base = self._expr(base_expr)
            if member == "append" and len(args) == 1 and (_is_list(base.type) or base.type is None):
                value = self._value(arg_exprs[0], _element(base.type))
                return self._ordered([base, value], lambda c: _C(f"{_paren_code(c[0], base)}.append({c[1]})", "void"), calls=True)
            self._unsupported(f"Méthode '{member}' non traduite vers C++.", expr)
            return _C(f"{_paren(base)}.{member}({', '.join(a.code for a in args)})", calls=True)
        if callee_expr.kind == "identifier":
            name = self._aliases.get(callee_expr.raw, callee_expr.raw)
            result = self._returns.get(callee_expr.raw) if callee_expr.raw not in self._aliases else None
            return self._ordered(args, lambda c: _C(f"{name}({', '.join(c)})", result), calls=True)
        self._unsupported("Appel d'une expression calculée non traduit vers C++.", expr)
        return _C(f"{self._operand(callee_expr).code}({', '.join(a.code for a in args)})", calls=True)

    def _builtin(self, name: str, args: list[_C], expr: IRExpression, arg_exprs: tuple[IRExpression, ...]) -> _C | None:
        if name == "print":
            reads = any(_is_list(a.type) for a in args)
            return self._ordered(args, lambda c: _C(f"pyrt::print({', '.join(c)})", "void"), helper="print", calls=True, reads=reads)
        if len(args) == 1:
            arg = args[0]
            # On a literal the conversion accepts, nothing can be raised.
            quiet = bool(arg_exprs) and _accepts_literal(name, arg_exprs[0])

            def tag(text: str) -> frozenset[str]:
                return frozenset() if quiet else frozenset({text})

            if name == "len":
                return self._call_helper("len", args, I64, reads=_is_list(arg.type))
            if name == "str":
                return self._call_helper("str", args, STR, reads=_is_list(arg.type))
            if name == "int":
                return self._call_helper("to_int", args, I64, tag("parse:int" if arg.type == STR else "convert:int") if arg.type != I64 else frozenset())
            if name == "float":
                if arg.type == I64:
                    return replace(arg, code=f"static_cast<double>({arg.code})", type=F64, infix=False, literal=False)
                return self._call_helper("to_float", args, F64, tag("parse:float") if arg.type != F64 else frozenset())
            if name in ("round", "floor", "ceil"):
                return self._call_helper(name, args, I64, tag("convert:int") if arg.type != I64 else frozenset())
            if name == "sqrt":
                return self._call_helper("sqrt", args, F64, tag("math"))
            if name == "abs":
                return self._call_helper("abs", args, F64 if arg.type == F64 else I64 if arg.type in (I64, BOOL) else None)
        if name in ("min", "max") and len(args) >= 2:
            kinds = {a.type for a in args}
            if kinds == {I64, F64}:
                self._unsupported(
                    f"{name}() entre un entier et un décimal rend en Python la valeur d'origine (5 ou 5.0) ; C++ la convertirait.", expr
                )
            return self._call_helper(name, args, kinds.pop() if len(kinds) == 1 else None)
        return None

    # -- diagnostics -------------------------------------------------------------------------------
    def _add(self, code: str, message: str, severity: DiagnosticSeverity, node: object = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, severity, "cpp-gen", getattr(node, "location", None)))

    def _error(self, code: str, message: str, node: object = None) -> None:
        self._add(code, message, DiagnosticSeverity.ERROR, node)

    def _unsupported(self, message: str, node: object = None) -> None:
        self._error("UNSUPPORTED_CONSTRUCT", message, node)

    def _warn(self, code: str, message: str, node: object = None) -> None:
        if not any(d.code == code and d.message == message for d in self.diagnostics):
            self._add(code, message, DiagnosticSeverity.WARNING, node)

    def _info(self, code: str, message: str) -> None:
        self._add(code, message, DiagnosticSeverity.INFO)


def _accepts_literal(name: str, expr: IRExpression) -> bool:
    """True when Python's int(), float(), round(), floor(), ceil() or sqrt() cannot raise on this literal."""
    negative = expr.kind == "unary" and expr.operator == "-" and len(expr.operands) == 1
    literal = expr.operands[0] if negative else expr
    if literal.kind != "literal" or literal.literal_type not in ("int", "float", "string"):
        return False
    try:
        if literal.literal_type == "string":
            if negative:
                return False
            value: float = int(literal.raw or "") if name == "int" else float(literal.raw or "")
            if name == "int":
                return -(2**63) <= value < 2**63
            return name == "float"
        value = float(literal.raw or "") * (-1 if negative else 1)
    except ValueError:
        return False
    if name == "sqrt":
        return value >= 0
    return math.isfinite(value) and abs(value) < 2**63


def _declared(cpp: str | None, const: bool = False) -> str:
    """The declared type of a variable; `auto` where it is unknown or where it would only repeat None."""
    if cpp is None or cpp in (NONE, "void"):
        return "const auto" if const else "auto"
    return f"const {cpp}" if const else cpp


def _string(text: str) -> str | None:
    """A std::string literal ("..."s): UTF-8, control characters as octal escapes."""
    out = []
    for char in text:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            return None
        if char in '"\\':
            out.append("\\" + char)
        elif char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        elif char == "\r":
            out.append("\\r")
        elif code < 0x20 or code == 0x7F:
            out.append(f"\\{code:03o}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"s'


def _number_type(left: str | None, right: str | None) -> str | None:
    kinds = {_plain(left), _plain(right)}
    if kinds <= {I64}:
        return I64
    if kinds <= {I64, F64}:
        return F64
    return None


def _paren(c: _C) -> str:
    return f"({c.code})" if c.infix else c.code


def _paren_code(code: str, c: _C) -> str:
    """`code` stands for `c` (possibly replaced by a temporary name): parentheses only around an infix expression."""
    return f"({code})" if c.infix and code == c.code else code


def _top_level(code: str, operators: tuple[str, ...]) -> bool:
    """True when one of `operators` appears outside parentheses, braces and string literals."""
    depth, quoted, i = 0, False, 0
    while i < len(code):
        c = code[i]
        if quoted:
            if c == "\\":
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and any(code.startswith(o, i) for o in operators):
            return True
        i += 1
    return False


def _atom(code: str) -> str:
    """Code usable after `!`: names and calls as they are, anything else in parentheses."""
    return f"({code})" if _top_level(code, (" ",)) else code


def _comment(text: str) -> str:
    """A backslash at the end of a line would continue the comment on the next line."""
    return text + "." if text.endswith("\\") else text


def _walk_statements(stmts: tuple[IRStatement, ...]):  # type: ignore[no-untyped-def]
    for stmt in stmts:
        yield stmt
        if stmt.condition_stmt:
            yield from _walk_statements(stmt.condition_stmt.consequent)
            yield from _walk_statements(stmt.condition_stmt.alternate)
        if stmt.loop_stmt:
            yield from _walk_statements(stmt.loop_stmt.body)
        if stmt.exception_stmt:
            for body in (stmt.exception_stmt.try_body, stmt.exception_stmt.catch_body, stmt.exception_stmt.finally_body):
                yield from _walk_statements(body)


def _always_returns(stmts: tuple[IRStatement, ...]) -> bool:
    """True when the block cannot end without return or raise."""
    for stmt in reversed(stmts):
        if stmt.kind == "comment":
            continue
        if stmt.kind == "return" or stmt.kind == "exception" and stmt.exception_stmt and stmt.exception_stmt.action == "raise":
            return True
        if stmt.kind == "condition" and stmt.condition_stmt:
            c = stmt.condition_stmt
            return bool(c.alternate) and _always_returns(c.consequent) and _always_returns(c.alternate)
        if stmt.kind == "exception" and stmt.exception_stmt:
            e = stmt.exception_stmt
            return _always_returns(e.finally_body) or _always_returns(e.try_body) and (not e.catch_body or _always_returns(e.catch_body))
        if stmt.kind == "loop" and stmt.loop_stmt and stmt.loop_stmt.loop_kind == "while":
            cond = stmt.loop_stmt.condition
            return bool(cond and cond.kind == "literal" and cond.raw == "true" and not any(
                s.kind == "break" for s in _walk_statements(stmt.loop_stmt.body)))
        return False
    return False


def _assigned_names(stmts: tuple[IRStatement, ...]) -> set[str]:
    names = set()
    for stmt in _walk_statements(stmts):
        if stmt.kind == "assignment" and stmt.target is not None and stmt.target.kind == "identifier":
            names.add(stmt.target.raw)
        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            names.add(stmt.variable_decl.name)
    return names
