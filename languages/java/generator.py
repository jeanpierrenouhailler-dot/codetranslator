"""Structured IR (from Python) -> Java 21.

A Python module becomes a final class of static methods, named after the module. Types come
from the Python annotations (int -> long, float -> double, str -> String, bool -> boolean,
list[T] -> List<T>), or are inferred from literals and known calls. Where Python and Java
differ (division, modulo, indexing, truthiness, equality, text of values), the generated code
calls a small method of `runtime.HELPERS` that reproduces the Python behaviour.
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRModule, IRStatement, IRType
from engine.validation.semantics import nonzero_literal

from .naming import class_name
from .runtime import HELPERS, closure

INDENT = "    "
_PRIMITIVE = {"int": "long", "float": "double", "string": "String", "bool": "boolean"}
_BOXED = {"long": "Long", "double": "Double", "boolean": "Boolean"}
# Python exception -> Java exception, both ways (the harness maps them back for comparison).
EXCEPTIONS = {
    "ValueError": "IllegalArgumentException",
    "TypeError": "ClassCastException",
    "ZeroDivisionError": "ArithmeticException",
    "ArithmeticError": "ArithmeticException",
    "OverflowError": "ArithmeticException",
    "IndexError": "IndexOutOfBoundsException",
    "KeyError": "java.util.NoSuchElementException",
    "LookupError": "IndexOutOfBoundsException | java.util.NoSuchElementException",
    "RuntimeError": "IllegalStateException",
    "NotImplementedError": "UnsupportedOperationException",
    "AssertionError": "AssertionError",
    "Exception": "RuntimeException | AssertionError",
    "BaseException": "RuntimeException | AssertionError",
}
_INT_LITERAL = re.compile(r"-?\d+")


@dataclass
class _J:
    """Emitted expression: code, static Java type (None when unknown) and whether it is an infix operation."""

    code: str
    type: str | None = None
    infix: bool = False


def java_type(ir_type: IRType | None, boxed: bool = False) -> str | None:
    if ir_type is None:
        return None
    if ir_type.name in _PRIMITIVE:
        name = _PRIMITIVE[ir_type.name]
        return _BOXED.get(name, name) if boxed else name
    if ir_type.name == "array" and ir_type.type_args:
        inner = java_type(ir_type.type_args[0], boxed=True)
        return f"List<{inner}>" if inner else None
    return None


def _unboxed(name: str | None) -> str | None:
    reverse = {v: k for k, v in _BOXED.items()}
    return reverse.get(name or "", name)


def _element(list_type: str | None) -> str | None:
    if list_type and list_type.startswith("List<") and list_type.endswith(">"):
        return _unboxed(list_type[5:-1])
    return None


def _long(j: _J) -> _J:
    """An int literal where a Long is expected (List.of, add): 5 would be an Integer."""
    return _J(f"{j.code}L", "long") if _INT_LITERAL.fullmatch(j.code) else j


class JavaGenerator:
    """Deterministic generator from a Python IRModule to one Java class."""

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self._helpers: set[str] = set()
        self._imports: set[str] = set()
        self._aliases: dict[str, str] = {}  # local name -> Class.member, or Class for a namespace
        self._returns: dict[str, str | None] = {}  # function -> Java return type
        self._implicit_none: set[str] = set()  # functions that can reach their end and return None
        self._globals: dict[str, str | None] = {}  # module constants and variables
        self._scope: dict[str, str | None] | None = None  # names declared in the enclosing blocks
        self._function_return: str | None = None
        self._math: set[str] = set()  # names of the math module
        self._math_functions: dict[str, str] = {}  # local name -> math function
        self._seen_returns: list[str | None] | None = None

    # -- module -------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics, self._helpers, self._imports, self._aliases = [], set(), set(), {}
        self._math, self._math_functions = set(), {}
        name = class_name(module.name or posixpath.splitext(posixpath.basename(module.path))[0])
        header: list[str] = [f"// {_comment(part.strip())}" for c in module.comments for part in c.strip().splitlines() if part.strip()]

        for imp in module.imports:
            if imp.source == "math" and imp.target_specifier is None:
                # math.sqrt, floor, ceil: methods of the generated class
                if imp.import_kind == "namespace":
                    self._math.add(imp.alias or "math")
                self._math_functions.update({b.local_name: b.name for b in imp.bindings})
                continue
            if imp.target_specifier is None:
                self._warn("IMPORT_NOT_RESOLVED", f"Import '{imp.source}' non résolu automatiquement en Java.")
                header.append(f"// TODO(import): {imp.source}")
                continue
            other = class_name(posixpath.splitext(posixpath.basename(imp.target_specifier))[0])
            if imp.import_kind == "namespace":
                self._aliases[imp.alias or imp.source.split(".")[-1]] = other
            for binding in imp.bindings:
                self._aliases[binding.local_name] = f"{other}.{binding.name}"

        self._globals = {}
        for const in module.constants:
            self._globals[const.name] = java_type(const.type_ref) or self._infer(const.value, {})
        for var in module.variables:
            self._globals[var.name] = java_type(var.type_ref) or (self._infer(var.initializer, {}) if var.initializer else None)
        self._returns = {fn.name: java_type(fn.return_type) if fn.return_type else None for fn in module.functions}
        for fn in module.functions:
            self._returns[fn.name] = self._return_type(fn)
        # Python returns None when the end of the body is reached: an object type can hold null, a primitive cannot.
        self._implicit_none = {
            fn.name for fn in module.functions
            if self._returns[fn.name] not in (None, "void") and not _always_returns(fn.body)
        }
        for name_ in self._implicit_none:
            self._returns[name_] = _BOXED.get(self._returns[name_] or "", self._returns[name_])

        body: list[str] = [f"private {name}() {{", "}"]
        fields: list[str] = []
        for const in module.constants:
            fields += self._field(const.name, self._globals[const.name], const.value, final=True, exported=const.exported, node=const)
        for var in module.variables:
            fields += self._field(var.name, self._globals[var.name], var.initializer, final=False, exported=var.exported, node=var)
        if fields:
            body += ["", *fields]
        notes = [s for s in module.statements if s.kind == "comment"]
        if len(notes) == len(module.statements):  # a docstring or comments only: nothing to execute
            body += ["", *(line for s in notes for line in self._stmt(s, 0))] if notes else []
        else:
            self._scope = dict(self._globals)
            body += ["", "// Exécuté au premier usage de la classe (en Python : à l'import du module).", "static {"]
            body += self._block(module.statements, 1)
            body.append("}")
            self._warn(
                "MODULE_INIT_ORDER",
                "Les instructions de niveau module s'exécutent au premier usage de la classe Java, et non à l'import du module.",
            )
        for fn in module.functions:
            body += ["", *self._function(fn)]
        if module.entry_statements:
            parameter = "args" if "args" not in _assigned_names(module.entry_statements) else "_args"
            self._scope = dict(self._globals)  # the guarded block runs at module level
            self._function_return = "void"
            body += ["", f"public static void main(String[] {parameter}) {{"]
            body += self._block(module.entry_statements, 1)
            body.append("}")
            self._info(
                "ENTRY_POINT_EXTRACTED",
                f"Le bloc __main__ devient la méthode main(String[]) de la classe {name} : java {name} l'exécute.",
            )
        elif len(notes) != len(module.statements):
            # A Python script runs its top-level code: here `java Class` loads the class, which runs the static block.
            body += ["", "/** Exécuter la classe lance le code de niveau module, comme l'exécution directe du script Python. */",
                     "public static void main(String[] args) {", "}"]
        for helper in closure(self._helpers):
            body += ["", *HELPERS[helper][0].splitlines()]

        text = "\n".join(body)
        used = {n for n, pattern in (("ArrayList", r"\bArrayList<"), ("List", r"(?<![\w.])List[<.]")) if re.search(pattern, text)}
        imports = sorted(f"import java.util.{n};" for n in used)
        lines = [*header, *([""] if header and imports else []), *imports]
        lines += ["", f"public final class {name} {{"] if lines else [f"public final class {name} {{"]
        lines += [INDENT + line if line else "" for line in body]
        lines.append("}")
        return "\n".join(lines) + "\n", self.diagnostics

    def _field(self, name: str, jtype: str | None, value: IRExpression | None, *, final: bool, exported: bool, node: object) -> list[str]:
        if jtype is None:
            self._error("TYPE_REQUIRED", f"Le type de '{name}' ne peut pas être déterminé : Java exige un type pour un champ. Annotez-le.", node)
            jtype = "Object"
        modifiers = ("public " if exported else "") + "static " + ("final " if final else "")
        self._scope = {}
        init = self._value(value, jtype).code if value is not None else _default(jtype)
        return [f"{modifiers}{jtype} {name} = {init};"]

    # -- functions -------------------------------------------------------------------------------
    def _return_type(self, fn: IRFunction) -> str | None:
        if fn.return_type is not None:
            return "void" if fn.return_type.name in ("null", "void") else java_type(fn.return_type)
        if not any(s.kind == "return" and s.return_stmt and s.return_stmt.value for s in _walk_statements(fn.body)):
            return "void"
        # Without annotation: generate the body once, without keeping anything, to read the type of the values returned.
        saved = (self._helpers, self._imports, self.diagnostics, self._seen_returns)
        self._helpers, self._imports, self.diagnostics, self._seen_returns = set(), set(), [], []
        try:
            self._function(fn)
            found = [t for t in self._seen_returns if t is not None]
        finally:
            self._helpers, self._imports, self.diagnostics, self._seen_returns = saved
        return found[0] if found and all(t == found[0] for t in found) else None

    def _function(self, fn: IRFunction) -> list[str]:
        lines: list[str] = []
        params: list[tuple[str, str]] = []
        for p in fn.parameters:
            ptype = java_type(p.type_ref)
            if ptype is None:
                self._error(
                    "TYPE_REQUIRED",
                    f"Le paramètre '{p.name}' de {fn.name}() n'a pas de type traduisible : Java exige un type. Annotez-le (int, float, str, bool, list[...]).",
                    p,
                )
                ptype = "Object"
            params.append((ptype, p.name))
        returns = self._returns[fn.name]
        if returns is None and self._seen_returns is None:
            self._error("TYPE_REQUIRED", f"Le type de retour de {fn.name}() ne peut pas être déterminé : annotez-le.", fn)
        returns = returns or "Object"
        doc = [_comment(line) for line in (fn.docstring or "").replace("*/", "*\\/").splitlines()]
        if len(doc) == 1:
            lines.append(f"/** {doc[0]} */")
        elif doc:
            lines += ["/**", *(f" * {part}".rstrip() for part in doc), " */"]
        modifiers = "public static" if fn.exported else "static"
        lines.append(f"{modifiers} {returns} {fn.name}({', '.join(f'{t} {n}' for t, n in params)}) {{")
        self._scope = {n: t for t, n in params}
        self._function_return = returns
        lines += self._block(fn.body, 1)
        if fn.name in self._implicit_none and self._seen_returns is None:
            lines.append(f"{INDENT}return null; // fin de la fonction : None en Python")
        lines.append("}")
        # Python default values: one overload per omitted trailing argument.
        defaults = [p for p in fn.parameters if p.default_value is not None]
        for count in range(1, len(defaults) + 1):
            kept = params[: len(params) - count]
            self._scope = {n: t for t, n in kept}
            values = [n for _, n in kept] + [
                self._value(p.default_value, t).code for (t, _), p in zip(params[len(kept):], fn.parameters[len(kept):], strict=True)
                if p.default_value is not None
            ]
            call = f"{fn.name}({', '.join(values)})"
            lines += [
                "",
                f"{modifiers} {returns} {fn.name}({', '.join(f'{t} {n}' for t, n in kept)}) {{",
                f"{INDENT}{call};" if returns == "void" else f"{INDENT}return {call};",
                "}",
            ]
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
            if stmt.return_stmt.value is None:
                return [f"{pad}return;"]
            value = self._value(stmt.return_stmt.value, self._function_return)
            if self._seen_returns is not None:
                self._seen_returns.append(value.type)
            return [f"{pad}return {value.code};"]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            declared = java_type(v.type_ref)
            initial = self._value(v.initializer, declared) if v.initializer is not None else None
            if v.name in scope:
                return [f"{pad}{v.name} = {initial.code if initial else _default(scope[v.name])};"]
            jtype = declared or (initial.type if initial else None)
            scope[v.name] = jtype
            if initial is None:
                return [f"{pad}{jtype or 'Object'} {v.name};"]
            return [f"{pad}{jtype or 'var'} {v.name} = {initial.code};"]

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            return self._assignment(stmt, indent, scope)

        if stmt.kind == "expression" and stmt.expression is not None:
            if stmt.expression.kind != "call":
                self._unsupported("Une expression isolée sans appel n'est pas une instruction Java.", stmt)
                return [f"{pad}// UNSUPPORTED_STMT"]
            return [f"{pad}{self._expr(stmt.expression).code};"]

        if stmt.kind in ("break", "continue"):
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
            ex = stmt.exception_stmt
            if ex.action == "raise":
                if ex.error_type is None:
                    return [f"{pad}// UNSUPPORTED_RAISE"]
                java = self._exception(ex.error_type.name, stmt, raising=True)
                if ex.message_expr is None:
                    return [f"{pad}throw new {java}();"]
                message = self._expr(ex.message_expr)
                text = message.code if message.type == "String" else f"{self._helper('__pyStr')}({message.code})"
                return [f"{pad}throw new {java}({text});"]
            lines = [f"{pad}try {{", *self._block(ex.try_body, indent + 1)]
            if ex.catch_body or not ex.finally_body:
                caught = self._exception(ex.error_type.name if ex.error_type else "Exception", stmt, raising=False)
                binding = ex.binding_name or "err"
                lines += [f"{pad}}} catch ({caught} {binding}) {{", *self._block(ex.catch_body, indent + 1, **{binding: None})]
            if ex.finally_body:
                lines += [f"{pad}}} finally {{", *self._block(ex.finally_body, indent + 1)]
            return [*lines, f"{pad}}}"]

        self._unsupported(f"Instruction IR non générée en Java : {stmt.kind}", stmt)
        return [f"{pad}// UNSUPPORTED_STMT: {stmt.kind}"]

    def _exception(self, python: str, stmt: IRStatement, raising: bool) -> str:
        java = EXCEPTIONS.get(python)
        if java is None:
            self._warn(
                "EXCEPTION_TYPE_LOST",
                f"L'exception Python {python} n'a pas d'équivalent Java établi : elle devient RuntimeException"
                + ("." if raising else ", et le catch intercepte aussi les autres exceptions."),
                stmt,
            )
            return "RuntimeException"
        if raising and "|" in java:
            return "RuntimeException"
        return java

    def _assignment(self, stmt: IRStatement, indent: int, scope: dict[str, str | None]) -> list[str]:
        assert stmt.target is not None and stmt.expression is not None
        pad = INDENT * indent
        op = stmt.operator or "="
        target = stmt.target
        if target.kind == "index" and len(target.operands) == 2:
            values, index = target.operands
            base = self._expr(values)
            element = _element(base.type)
            if op == "=":
                value = self._value(stmt.expression, element)
                if element in _BOXED or element is None:
                    value = _long(value) if element in ("long", None) else value
                return [f"{pad}{self._helper('__pyStoreItem')}({value.code}, {base.code}, {self._expr(index).code});"]
            # values[i] op= v: Python reads the list and the index once.
            lines = [f"{pad}{{"]
            name = base.code
            if values.kind != "identifier":
                lines.append(f"{pad}{INDENT}var __list = {base.code};")
                name = "__list"
            self._helpers.add("__pyIndex")
            lines.append(f'{pad}{INDENT}int __at = __pyIndex({name}.size(), {self._expr(index).code}, "list index out of range");')
            current = _J(f"{name}.get(__at)", element)
            updated = self._arith(op[:-1], current, self._expr(stmt.expression), stmt.expression)
            lines += [f"{pad}{INDENT}{name}.set(__at, {updated.code});", f"{pad}}}"]
            return lines
        if target.kind != "identifier":
            self._unsupported("Seules les variables et les éléments de liste peuvent être affectés.", stmt)
            return [f"{pad}// UNSUPPORTED_ASSIGNMENT"]
        name = target.raw
        # In a function, Python makes every assigned name local: only the scope says what exists.
        known = name in scope
        jtype = scope.get(name) if known else self._globals.get(name)
        if op == "=":
            value = self._value(stmt.expression, jtype)
            if not known:
                if indent != 1:
                    self._unsupported(
                        f"'{name}' est affectée pour la première fois dans un bloc imbriqué : sa portée Java ne peut pas "
                        "être établie. Initialisez-la au début de la fonction.",
                        stmt,
                    )
                scope[name] = value.type
                return [f"{pad}{value.type or 'var'} {name} = {value.code};"]
            return [f"{pad}{name} = {value.code};"]
        current = _J(name, jtype)
        right = self._expr(stmt.expression)
        if op in ("+=", "-=", "*=") and jtype is not None and right.type is not None and not (jtype == "long" and right.type == "double"):
            return [f"{pad}{name} {op} {right.code};"]
        if jtype == "long" and right.type == "double" or op == "/=" and jtype == "long":
            self._error(
                "TYPE_CHANGE",
                f"'{name}' est un entier et deviendrait décimal : en Java une variable garde son type. Déclarez-la en float.",
                stmt,
            )
        return [f"{pad}{name} = {self._arith(op[:-1], current, right, stmt.expression).code};"]

    def _loop(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = INDENT * indent
        lp = stmt.loop_stmt
        assert lp is not None
        if lp.loop_kind == "while" and lp.condition is not None:
            return [f"{pad}while ({self._cond(lp.condition)}) {{", *self._block(lp.body, indent + 1), f"{pad}}}"]
        if lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
            iterable = self._expr(lp.iterable)
            element = "String" if iterable.type == "String" else _element(iterable.type)
            head = f"{pad}for ({element or 'var'} {lp.binding_name} : {self._helper('__pyIter')}({iterable.code})) {{"
            return [head, *self._block(lp.body, indent + 1, **{lp.binding_name: element}), f"{pad}}}"]
        if (
            lp.loop_kind == "for" and lp.binding_name and lp.init_stmt and lp.init_stmt.variable_decl and lp.condition
            and lp.update_stmt and lp.update_stmt.expression is not None
        ):
            name = lp.binding_name
            start = self._expr(lp.init_stmt.variable_decl.initializer) if lp.init_stmt.variable_decl.initializer else _J("0", "long")
            condition = self._block_expr(lp.condition, **{name: "long"})
            step = self._expr(lp.update_stmt.expression)
            update = f"{name}++" if step.code == "1" else f"{name}--" if step.code == "-1" else (
                f"{name} -= {step.code[1:]}" if step.code.startswith("-") else f"{name} += {step.code}"
            )
            head = f"{pad}for (long {name} = {start.code}; {condition}; {update}) {{"
            return [head, *self._block(lp.body, indent + 1, **{name: "long"}), f"{pad}}}"]
        self._unsupported("Forme de boucle non convertible proprement vers Java.", stmt)
        return [f"{pad}// UNSUPPORTED_LOOP"]

    def _block_expr(self, expr: IRExpression, **names: str | None) -> str:
        outer = self._scope
        self._scope = {**(outer or {}), **names}
        code = self._cond(expr)
        self._scope = outer
        return code

    # -- expressions -------------------------------------------------------------------------------
    def _helper(self, name: str) -> str:
        self._helpers.add(name)
        return name

    def _type_of(self, name: str) -> str | None:
        scope = self._scope or {}
        return scope[name] if name in scope else self._globals.get(name)

    def _infer(self, expr: IRExpression | None, env: dict[str, str | None]) -> str | None:
        """Static type of an expression, without emitting anything."""
        if expr is None:
            return None
        saved = (self._scope, self._helpers, self._imports, self.diagnostics)
        self._scope, self._helpers, self._imports, self.diagnostics = dict(env), set(), set(), []
        try:
            return self._expr(expr).type
        finally:
            self._scope, self._helpers, self._imports, self.diagnostics = saved

    def _value(self, expr: IRExpression | None, expected: str | None) -> _J:
        """An expression stored where `expected` is declared: a list literal takes its element type."""
        if expr is None:
            return _J("null")
        if expr.kind == "array" and expected and expected.startswith("List<"):
            return self._list(expr, expected)
        j = self._expr(expr)
        if expected == "Double" and j.type == "long":  # no implicit int -> Double conversion in Java
            digits = j.code.removesuffix("L")
            return _J(f"{digits}.0" if re.fullmatch(r"-?\d+", digits) else f"(double) {self._atom_of(j)}", "double")
        return _long(j) if expected == "Long" else j

    @staticmethod
    def _atom_of(j: _J) -> str:
        return f"({j.code})" if j.infix else j.code

    def _list(self, expr: IRExpression, expected: str | None) -> _J:
        self._imports |= {"ArrayList", "List"}
        inner = expected[5:-1] if expected and expected.startswith("List<") else None
        items = [self._value(e, inner) for e in expr.operands]
        items = [_long(i) if inner in ("Long", None) else i for i in items]
        types = {i.type for i in items}
        element = inner or (_BOXED.get(next(iter(types)) or "", next(iter(types))) if len(types) == 1 and None not in types else None)
        jtype = expected or (f"List<{element}>" if element else None)
        if not items:
            return _J("new ArrayList<>()", jtype)
        return _J(f"new ArrayList<>(List.of({', '.join(i.code for i in items)}))", jtype)

    def _operand(self, expr: IRExpression) -> _J:
        j = self._expr(expr)
        return _J(f"({j.code})", j.type) if j.infix else j

    def _cond(self, expr: IRExpression) -> str:
        """Expression used as a condition: Python truthiness made explicit."""
        if expr.kind == "binary" and expr.operator in ("and", "or") and len(expr.operands) == 2:
            op = "&&" if expr.operator == "and" else "||"
            parts = [self._cond(e) for e in expr.operands]
            lower = (" || ", " ? ") if op == "&&" else (" ? ",)
            return " ".join((f"({p})" if _top_level(p, lower) else p) for p in (parts[0], op, parts[1]))
        if expr.kind == "unary" and expr.operator in ("not", "!") and expr.operands:
            return f"!{_atom(self._cond(expr.operands[0]))}"
        j = self._expr(expr)
        if j.type == "boolean" or j.type == "Boolean":
            return j.code
        return f"{self._helper('__pyBool')}({j.code})"

    def _expr(self, expr: IRExpression) -> _J:
        kind = expr.kind
        if kind == "literal":
            return _literal(expr)
        if kind == "identifier":
            if expr.raw in self._aliases:
                return _J(self._aliases[expr.raw])
            return _J(expr.raw, self._type_of(expr.raw))
        if kind == "array":
            return self._list(expr, None)
        if kind == "index" and len(expr.operands) == 2:
            sequence = self._expr(expr.operands[0])
            index = self._expr(expr.operands[1])
            result = "String" if sequence.type == "String" else _element(sequence.type)
            return _J(f"{self._helper('__pyItem')}({sequence.code}, {index.code})", result)
        if kind == "member" and len(expr.operands) == 1:
            owner = expr.operands[0]
            if owner.kind == "identifier" and owner.raw in self._aliases:
                return _J(f"{self._aliases[owner.raw]}.{expr.raw}")
            return _J(f"{self._operand(owner).code}.{expr.raw}")
        if kind == "unary" and len(expr.operands) == 1:
            if expr.operator in ("not", "!"):
                return _J(f"!{_atom(self._cond(expr.operands[0]))}", "boolean")
            operand = self._operand(expr.operands[0])
            code = f"({operand.code})" if operand.code.startswith(("-", "+")) else operand.code
            literal = expr.operands[0].kind == "literal"  # -1 needs no parentheses
            return _J(f"{expr.operator}{code}" if expr.operator != "+" else code, operand.type, infix=not literal)
        if kind == "binary" and len(expr.operands) == 2:
            return self._binary(expr)
        if kind == "call" and expr.operands:
            return self._call(expr)
        return _J(expr.raw or "null")

    def _binary(self, expr: IRExpression) -> _J:
        op = expr.operator or ""
        left_expr, right_expr = expr.operands
        if op in ("and", "or"):
            left, right = self._expr(left_expr), self._expr(right_expr)
            if left.type in ("boolean", "Boolean") and right.type in ("boolean", "Boolean"):
                return _J(f"{_paren(left)} {'&&' if op == 'and' else '||'} {_paren(right)}", "boolean", infix=True)
            if left_expr.kind not in ("identifier", "literal"):
                self._unsupported(
                    f"'{op}' rend une de ses deux valeurs : avec un premier opérande calculé, le code Java l'évaluerait deux fois.",
                    expr,
                )
            test = f"{self._helper('__pyBool')}({left.code})"
            first, second = (right, left) if op == "and" else (left, right)
            same = left.type if left.type == right.type else None
            return _J(f"{test} ? {_paren(first)} : {_paren(second)}", same, infix=True)
        if op in ("==", "!="):
            left, right = self._operand(left_expr), self._operand(right_expr)
            primitive = ("long", "double", "boolean")
            if left.type in primitive and right.type in primitive:
                return _J(f"{left.code} {op} {right.code}", "boolean", infix=True)
            equal = f"{self._helper('__pyEq')}({left.code}, {right.code})"
            return _J(equal if op == "==" else f"!{equal}", "boolean")
        if op in ("<", "<=", ">", ">="):
            left, right = self._operand(left_expr), self._operand(right_expr)
            if left.type == "String" and right.type == "String":
                return _J(f"{self._helper('__pyCompare')}({left.code}, {right.code}) {op} 0", "boolean", infix=True)
            return _J(f"{left.code} {op} {right.code}", "boolean", infix=True)
        return self._arith(op, self._expr(left_expr), self._expr(right_expr), right_expr)

    def _arith(self, op: str, left: _J, right: _J, right_expr: IRExpression) -> _J:
        """Arithmetic with Python semantics; `right_expr` tells whether the divisor can be zero."""
        numeric = _number_type(left.type, right.type)
        checked = not nonzero_literal(right_expr)
        lp, rp = _paren(left), _paren(right)
        if op == "/":
            if not checked:
                cast = "(double) " if numeric == "long" else ""
                return _J(f"{cast}{lp} / {rp}", "double", infix=True)
            return _J(f"{self._helper('__pyDiv')}({left.code}, {right.code})", "double")
        if op == "//":
            if not checked and numeric == "long":
                return _J(f"Math.floorDiv({left.code}, {right.code})", "long")
            return _J(f"{self._helper('__pyFloorDiv')}({left.code}, {right.code})", numeric)
        if op == "%":
            if not checked and numeric == "long":
                return _J(f"Math.floorMod({left.code}, {right.code})", "long")
            return _J(f"{self._helper('__pyMod')}({left.code}, {right.code})", numeric)
        if op == "**":
            if right_expr.kind == "literal" and right_expr.literal_type == "int" and left.type in ("long", "Long"):
                return _J(f"{self._helper('__pyPow')}({left.code}, {right.code})", "long")
            return _J(f"Math.pow({left.code}, {right.code})", "double")
        if op == "+" and "String" in (_unboxed(left.type), _unboxed(right.type)):
            return _J(f"{lp} + {rp}", "String", infix=True)
        if op in ("+", "-", "*"):
            return _J(f"{lp} {op} {rp}", numeric, infix=True)
        self._unsupported(f"Opérateur '{op}' non traduit vers Java.", right_expr)
        return _J(f"{lp} {op} {rp}", None, infix=True)

    def _call(self, expr: IRExpression) -> _J:
        callee_expr, arg_exprs = expr.operands[0], expr.operands[1:]
        args = [self._expr(a) for a in arg_exprs]
        codes = ", ".join(a.code for a in args)
        local = callee_expr.kind == "identifier" and callee_expr.raw in ((self._scope or {}) | self._globals | self._returns)
        if callee_expr.kind == "identifier" and not local and callee_expr.raw not in self._aliases:
            builtin = self._builtin(self._math_functions.get(callee_expr.raw, callee_expr.raw), args, arg_exprs, expr)
            if builtin is not None:
                return builtin
        if callee_expr.kind == "member" and len(callee_expr.operands) == 1:
            base_expr = callee_expr.operands[0]
            member = callee_expr.raw
            if base_expr.kind == "identifier" and base_expr.raw in self._math and member in ("sqrt", "floor", "ceil"):
                builtin = self._builtin(member, args, arg_exprs, expr)
                if builtin is not None:
                    return builtin
            if member == "append" and len(args) == 1:
                base = self._expr(base_expr)
                value = args[0]
                if _element(base.type) in ("long", None):
                    value = _long(value)
                return _J(f"{_paren(base)}.add({value.code})")
            if base_expr.kind == "identifier" and base_expr.raw in self._aliases:
                return _J(f"{self._aliases[base_expr.raw]}.{member}({codes})")
        if callee_expr.kind == "identifier":
            name = self._aliases.get(callee_expr.raw, callee_expr.raw)
            return _J(f"{name}({codes})", self._returns.get(callee_expr.raw))
        return _J(f"{self._operand(callee_expr).code}({codes})")

    def _builtin(self, name: str, args: list[_J], arg_exprs: tuple[IRExpression, ...], expr: IRExpression) -> _J | None:
        codes = ", ".join(a.code for a in args)
        if name == "print":
            if not args:
                return _J("System.out.println()")
            values = ["(Object) null" if a.code == "null" and len(args) == 1 else a.code for a in args]
            return _J(f"{self._helper('__pyPrint')}({', '.join(values)})")
        if len(args) == 1:
            single = {
                "len": ("__pyLen", "long"), "str": ("__pyStr", "String"), "int": ("__pyInt", "long"), "float": ("__pyFloat", "double"),
                "round": ("__pyRound", "long"), "sqrt": ("__pySqrt", "double"), "floor": ("__pyFloor", "long"), "ceil": ("__pyCeil", "long"),
            }
            if name in single:
                helper, result = single[name]
                if name == "float" and args[0].type == "long":
                    return _J(f"(double) {_paren(args[0])}", "double", infix=True)
                return _J(f"{self._helper(helper)}({codes})", result)
            if name == "abs":
                return _J(f"Math.abs({codes})", _unboxed(args[0].type))
        if name in ("min", "max") and len(args) >= 2:
            kinds = {_unboxed(a.type) for a in args}
            if kinds == {"long", "double"}:
                self._unsupported(
                    f"{name}() entre un entier et un décimal rend en Python la valeur d'origine (5 ou 5.0) ; Java la convertirait.", expr
                )
            code = args[0].code
            for arg in args[1:]:
                code = f"Math.{name}({code}, {arg.code})"
            return _J(code, kinds.pop() if len(kinds) == 1 else None)
        return None

    # -- diagnostics -------------------------------------------------------------------------------
    def _add(self, code: str, message: str, severity: DiagnosticSeverity, node: object = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, severity, "java-gen", getattr(node, "location", None)))

    def _error(self, code: str, message: str, node: object = None) -> None:
        self._add(code, message, DiagnosticSeverity.ERROR, node)

    def _unsupported(self, message: str, node: object = None) -> None:
        self._error("UNSUPPORTED_CONSTRUCT", message, node)

    def _warn(self, code: str, message: str, node: object = None) -> None:
        if not any(d.code == code and d.message == message for d in self.diagnostics):
            self._add(code, message, DiagnosticSeverity.WARNING, node)

    def _info(self, code: str, message: str) -> None:
        self._add(code, message, DiagnosticSeverity.INFO)


def _literal(expr: IRExpression) -> _J:
    raw = expr.raw or ""
    if expr.literal_type == "bool":
        return _J("true" if raw == "true" else "false", "boolean")
    if expr.literal_type == "null":
        return _J("null", "Object")
    if expr.literal_type == "string":
        # json.dumps escapes quotes, backslashes and control characters as Java does.
        return _J(json.dumps(raw, ensure_ascii=False), "String")
    if expr.literal_type == "float":
        special = {"inf": "Double.POSITIVE_INFINITY", "-inf": "Double.NEGATIVE_INFINITY", "nan": "Double.NaN"}
        return _J(special.get(raw, raw), "double")
    if expr.literal_type == "int":
        value = int(raw)
        return _J(f"{raw}L" if abs(value) > 2**31 - 1 else raw, "long")
    return _J(raw)


def _number_type(left: str | None, right: str | None) -> str | None:
    kinds = {_unboxed(left), _unboxed(right)}
    if kinds <= {"long"}:
        return "long"
    if kinds <= {"long", "double"}:
        return "double"
    return None


def _paren(j: _J) -> str:
    return f"({j.code})" if j.infix else j.code


def _top_level(code: str, operators: tuple[str, ...]) -> bool:
    """True when one of `operators` appears outside parentheses and string literals."""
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
        elif c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif depth == 0 and any(code.startswith(o, i) for o in operators):
            return True
        i += 1
    return False


def _atom(code: str) -> str:
    """Code usable after `!`: names and calls as they are, anything else in parentheses."""
    return f"({code})" if _top_level(code, (" ",)) else code


def _comment(text: str) -> str:
    """Java reads \\u escapes everywhere, comments included: neutralize them."""
    return text.replace("\\u", "\\\\u")


def _default(jtype: str | None) -> str:
    return {"long": "0", "double": "0.0", "boolean": "false"}.get(jtype or "", "null")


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
    """True when the block cannot end without return or raise (the check javac makes)."""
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
