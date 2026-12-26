"""Structured IR (from Python) -> Rust 2021.

A Python module becomes a Rust module. Types come from the Python annotations (int -> i64, float ->
f64, str -> String, bool -> bool, list[T] -> pyrt::List<T>, a reference shared as in Python), or are
inferred. Where Python and Rust differ (division, modulo, indexing, truthiness, equality, text of
values), the code calls a function of `pyrt` (pyrt.py) that reproduces the Python behaviour.

A Python exception is a value: every translated function returns `pyrt::Result<T>`, and `?` passes
an exception to the caller. A try block is a closure called on the spot, so that `?` stops at the
block; what leaves it (return, break, continue) is carried by `pyrt::Flow` to the code around it,
after the finally block has run. Rust evaluates operands and arguments from left to right, as
Python does: only the assignment of a list element, whose value Python evaluates first, is reordered.

An integer that exceeds i64, which Python would enlarge, stops the program (a panic): the code is
compiled with overflow checks, also in release mode.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import TypedDict

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRModule, IRStatement, IRType
from engine.validation.semantics import nonzero_literal
from languages.cpp.generator import EXCEPTIONS, _always_returns, _assigned_names, _walk_statements

from .generator import KEYWORDS
from .pyrt import inline_module

INDENT = "    "
I64, F64, STR, BOOL, NONE = "i64", "f64", "String", "bool", "()"
_PRIMITIVE = {"int": I64, "float": F64, "string": STR, "bool": BOOL}
_COPY = {I64, F64, BOOL, NONE, f"Option<{I64}>", f"Option<{F64}>", f"Option<{BOOL}>"}
# Names of the generated code: a Python symbol cannot take them.
GENERATED = frozenset({"pyrt", "run_main", "Ok", "Err", "Some", "None"})
RESERVED = frozenset({"self", "Self", "super", "crate", "_"})
# pyrt function -> block of pyrt.py that defines it
_BLOCK = {
    "list": "list", "len": "text", "char_at": "text", "chars": "text",
    "div_int": "arith", "div": "arith", "floordiv": "arith", "modulo": "arith", "floordiv_float": "arith",
    "modulo_float": "arith", "ipow": "arith", "fpow": "arith", "range": "arith",
    "truthy": "value", "eq": "value", "str": "value", "repr": "value",
    "int_of_float": "convert", "int_of_str": "convert", "float_of_str": "convert", "round": "convert", "sqrt": "convert",
    "floor": "convert", "ceil": "convert", "min": "convert", "max": "convert",
}
HEADER = (
    "// Python ne déclare ni la mutabilité ni l'usage d'une variable : ces avertissements de rustc ne s'y appliquent pas.\n"
    "#![allow(non_snake_case, non_upper_case_globals, unused_variables, unused_mut, unused_assignments, unreachable_code, "
    "unused_parens, clippy::all)]"
)
# Precedence of the Rust operators the generator emits.
_PREC = {"*": 80, "/": 80, "%": 80, "+": 70, "-": 70, "<": 50, "<=": 50, ">": 50, ">=": 50, "==": 50, "!=": 50, "&&": 40, "||": 30}


def rust_name(name: str) -> str:
    return f"r#{name}" if name in KEYWORDS else name


def reserved_reason(name: str) -> str | None:
    """Why a Python name cannot be used in the generated Rust code."""
    if name in RESERVED:
        return "un mot réservé de Rust qui ne peut pas servir de nom"
    if name in GENERATED:
        return "un nom utilisé par le code Rust généré"
    return None


@dataclass
class _R:
    """Emitted expression: code, static Rust type (None when unknown) and what its evaluation does.

    `place`: a variable read (copied with clone() where it is moved); `text`: the &str form of a text
    literal; `untyped`: made of integer literals only, which Rust would type i32 without a context;
    `calls`: runs code that can print or change a list; `raises`: contains `?`.
    """

    code: str
    type: str | None = None
    prec: int = 100
    place: bool = False
    text: str | None = None
    untyped: bool = False
    literal: bool = False
    calls: bool = False
    raises: bool = False
    # A concatenation of texts: its operands, printed by one format!.
    parts: tuple[_R, ...] = ()


class _Effects(TypedDict):
    calls: bool
    raises: bool


def _join(*parts: _R) -> _Effects:
    return {"calls": any(p.calls for p in parts), "raises": any(p.raises for p in parts)}


def rust_type(ir_type: IRType | None) -> str | None:
    if ir_type is None:
        return None
    if ir_type.name in _PRIMITIVE:
        return _PRIMITIVE[ir_type.name]
    if ir_type.name in ("null", "void"):
        return NONE
    if ir_type.name == "array" and ir_type.type_args:
        inner = rust_type(ir_type.type_args[0])
        return f"pyrt::List<{inner}>" if inner else None
    return None


def _element(list_type: str | None) -> str | None:
    if list_type and list_type.startswith("pyrt::List<") and list_type.endswith(">"):
        return list_type[len("pyrt::List<"):-1]
    return None


def _plain(rust: str | None) -> str | None:
    """The value type of an Option."""
    if rust and rust.startswith("Option<") and rust.endswith(">"):
        return rust[len("Option<"):-1]
    return rust


def _number(left: str | None, right: str | None) -> str | None:
    kinds = {_plain(left), _plain(right)}
    if kinds <= {I64}:
        return I64
    if kinds <= {I64, F64}:
        return F64
    return None


def _string(text: str) -> str | None:
    """A Rust string literal: UTF-8, control characters as \\u{...} escapes."""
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
            out.append(f"\\u{{{code:x}}}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _default(rust: str) -> str:
    return {I64: "0", F64: "0.0", BOOL: "false", STR: "String::new()", NONE: "()"}.get(rust, "Default::default()")


@dataclass
class _Frame:
    """A function body, or the closure of a try or except block."""

    closure: bool
    loops: int = 0
    flows: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _Signature:
    """A function of another module of the project, as a call from this module needs it."""

    name: str
    params: list[tuple[str, str]]
    defaults: list[str | None]  # Rust code of each literal default value
    has_default: tuple[bool, ...]
    returns: str | None


def _names(expr: IRExpression) -> bool:
    """Whether the expression reads a name (a constant of its module, which the caller cannot see)."""
    return expr.kind in ("identifier", "member", "call") or any(_names(o) for o in expr.operands)


class PythonRustGenerator:
    """Deterministic generator from a Python IRModule to one Rust module."""

    def __init__(self, standalone: bool = True, peers: dict[str, IRModule] | None = None) -> None:
        # standalone: the module carries its own `pyrt` (a file translated alone); otherwise it uses crate::pyrt
        self.standalone = standalone
        # peers: the other modules of the project by their path in the crate (crate::pkg::m), for the signatures
        # of the functions this module imports: Rust has no default value, the call gives it.
        self.peers = peers or {}
        self._signatures: dict[str, dict[str, _Signature]] = {}
        self._imported: dict[str, _Signature] = {}  # local name, or alias.member, of an imported function
        self.diagnostics: list[Diagnostic] = []
        self._helpers: set[str] = set()
        self._aliases: dict[str, str] = {}
        self._returns: dict[str, str | None] = {}
        self._functions: dict[str, IRFunction] = {}
        self._implicit_none: set[str] = set()
        self._globals: dict[str, str | None] = {}
        self._texts: set[str] = set()  # constants of text, declared &str
        self._scope: dict[str, str | None] = {}
        self._mutable: set[str] = set()
        self._hoisted: list[str] = []
        self._frames: list[_Frame] = []
        self._returning: str = NONE  # Rust type the function returns (inside pyrt::Result)
        self._optional = False
        self._math: set[str] = set()
        self._math_functions: dict[str, str] = {}
        self._seen_returns: list[str | None] | None = None
        self._depth = 0
        self._temp = 0
        self._suffix = False
        self._tailed = False

    # -- module -------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics, self._helpers = [], set()
        comments = [f"// {part.strip()}" for c in module.comments for part in c.strip().splitlines() if part.strip()]
        uses = self._imports(module, comments)
        self._prepare(module)

        body: list[str] = []
        for const in module.constants:
            body += self._constant(const.name, rust_type(const.type_ref), const.value, const)
        for var in module.variables:
            body += self._constant(var.name, rust_type(var.type_ref), var.initializer, var)
        for stmt in module.statements:
            if stmt.kind == "comment":
                body += [f"// {part.strip()}" for part in (stmt.text or "").splitlines() if part.strip()]
            else:
                self._unsupported(
                    "Code exécuté au chargement du module : Rust n'exécute rien à l'import. Placez-le dans une fonction "
                    "ou dans le bloc if __name__ == \"__main__\".",
                    stmt,
                )
                break
        functions = [self._function(fn) for fn in module.functions]
        if module.entry_statements:
            functions.append(self._entry(module.entry_statements))
            self._info("ENTRY_POINT_EXTRACTED", "Le bloc __main__ devient la fonction run_main() ; le programme la passe à pyrt::run_program.")

        lines = [*comments, *([""] if comments else []), HEADER, ""]
        if not self.standalone and functions:  # every function returns a pyrt::Result; constants alone do not need pyrt
            uses = ["use crate::pyrt;", *uses]
        if uses:
            lines += [*uses, ""]
        if body:
            lines += [*body, ""]
        lines.append("\n\n".join("\n".join(f) for f in functions))
        if self.standalone:
            lines += ["", inline_module({_BLOCK.get(h, "core") for h in self._helpers}).rstrip()]
        return "\n".join(lines).rstrip() + "\n", self.diagnostics

    def _imports(self, module: IRModule, comments: list[str]) -> list[str]:
        self._aliases, self._math, self._math_functions, self._imported = {}, set(), {}, {}
        uses: list[str] = []
        for imp in module.imports:
            if imp.source == "math" and imp.target_specifier is None:
                if imp.import_kind == "namespace":
                    self._math.add(imp.alias or "math")
                self._math_functions.update({b.local_name: b.name for b in imp.bindings})
                continue
            if imp.source in ("typing", "__future__"):
                continue
            target = imp.target_specifier or ""
            if not target.startswith("crate::"):
                self._warn("IMPORT_NOT_RESOLVED", f"Import '{imp.source}' non résolu automatiquement en Rust.")
                comments.append(f"// TODO(import): {imp.source}")
                continue
            if imp.import_kind == "namespace":
                local = imp.alias or imp.source.split(".")[-1]
                last = target.rsplit("::", 1)[-1]
                uses.append(f"use {target};" if last == rust_name(local) else f"use {target} as {rust_name(local)};")
                self._aliases[local] = rust_name(local)
                self._imported.update({f"{local}.{name}": sig for name, sig in self._peer(target).items()})
            for binding in imp.bindings:
                named = rust_name(binding.name)
                local = rust_name(binding.local_name)
                uses.append(f"use {target}::{named};" if named == local else f"use {target}::{named} as {local};")
                self._aliases[binding.local_name] = local
                if binding.name in self._peer(target):
                    self._imported[binding.local_name] = self._peer(target)[binding.name]
        return sorted(set(uses))

    def _peer(self, target: str) -> dict[str, _Signature]:
        """Signatures of the functions of another module of the project, read with its own constants and imports."""
        if target not in self._signatures:
            self._signatures[target] = {}
            module = self.peers.get(target)
            if module is not None:
                other = PythonRustGenerator(standalone=False)
                other._imports(module, [])
                other._prepare(module)
                for fn in module.functions:
                    other._scope, other._frames = {}, []
                    params = other._parameters(fn)
                    defaults: list[str | None] = []
                    for p, (_, ptype) in zip(fn.parameters, params, strict=True):
                        literal = p.default_value is not None and not _names(p.default_value)
                        defaults.append(other._fit(other._value(p.default_value, ptype), ptype) if literal and p.default_value else None)
                    self._signatures[target][fn.name] = _Signature(
                        fn.name, params, defaults, tuple(p.default_value is not None for p in fn.parameters), other._returns.get(fn.name)
                    )
        return self._signatures[target]

    def _prepare(self, module: IRModule) -> None:
        self._globals, self._texts = {}, set()
        for const in module.constants:
            self._globals[const.name] = rust_type(const.type_ref) or self._infer(const.value)
        for var in module.variables:
            self._globals[var.name] = rust_type(var.type_ref) or (self._infer(var.initializer) if var.initializer else None)
        # A text constant is a &str: read before any function, also when only signatures are wanted (default values).
        self._texts = {name for name, kind in self._globals.items() if kind == STR}
        self._functions = {fn.name: fn for fn in module.functions}
        self._returns = {fn.name: None for fn in module.functions}
        for fn in module.functions:
            self._returns[fn.name] = self._return_type(fn)
        # Python returns None when the end of the body is reached: the value becomes an Option.
        self._implicit_none = {
            fn.name for fn in module.functions if self._returns[fn.name] not in (None, NONE) and not _always_returns(fn.body)
        }
        for name in self._implicit_none:
            self._returns[name] = f"Option<{self._returns[name]}>"

    def _constant(self, name: str, declared: str | None, value: IRExpression | None, node: object) -> list[str]:
        """A module variable: Python cannot rebind it from a function without `global`, so it is a Rust constant."""
        self._scope, self._frames = {}, []
        literal = value is not None and (
            value.kind == "literal" or value.kind == "unary" and value.operator == "-" and len(value.operands) == 1
            and value.operands[0].kind == "literal" and value.operands[0].literal_type in ("int", "float")
        )
        if value is None or not literal:
            self._unsupported(
                f"Variable de module '{name}' : seule une valeur littérale (nombre, texte, booléen, None) devient une constante Rust ; "
                "calculez-la dans une fonction.",
                node,
            )
            return []
        init = self._value(value, declared)
        kind = declared or init.type
        if kind == STR:
            self._texts.add(name)
            return [f"pub const {rust_name(name)}: &str = {init.text};"]
        if kind is None:
            self._error("TYPE_REQUIRED", f"Le type de '{name}' ne peut pas être déterminé : annotez-le.", node)
            kind = I64
        return [f"pub const {rust_name(name)}: {kind} = {init.code};"]

    # -- functions -------------------------------------------------------------------------------
    def _return_type(self, fn: IRFunction) -> str | None:
        if fn.return_type is not None:
            return rust_type(fn.return_type)
        if not any(s.kind == "return" and s.return_stmt and s.return_stmt.value for s in _walk_statements(fn.body)):
            return NONE
        # Without annotation: generate the body once, without keeping anything, to read the type of the values returned.
        saved = (self._helpers, self.diagnostics, self._seen_returns)
        self._helpers, self.diagnostics, self._seen_returns = set(), [], []
        try:
            self._function(fn)
            found = [t for t in self._seen_returns if t not in (None, NONE)]
        finally:
            self._helpers, self.diagnostics, self._seen_returns = saved
        return found[0] if found and all(t == found[0] for t in found) else None

    def _parameters(self, fn: IRFunction) -> list[tuple[str, str]]:
        params = []
        for p in fn.parameters:
            ptype = rust_type(p.type_ref)
            if ptype is None or ptype == NONE:
                if self._seen_returns is None:
                    self._error(
                        "TYPE_REQUIRED",
                        f"Le paramètre '{p.name}' de {fn.name}() n'a pas de type traduisible : Rust exige un type. "
                        "Annotez-le (int, float, str, bool, list[...]).",
                        p,
                    )
                ptype = I64
            if p.default_value is not None and (p.default_value.kind == "array" or _element(ptype)):
                self._unsupported(
                    f"Valeur par défaut de '{p.name}' : Python crée la liste une seule fois et la partage entre les appels.", p
                )
            if p.name in self._globals and self._seen_returns is None:
                self._collision(p.name, p)
            params.append((p.name, ptype))
        return params

    def _enter(self, scope: dict[str, str | None], body: tuple[IRStatement, ...], returning: str, optional: bool) -> None:
        self._scope, self._hoisted, self._temp, self._depth = dict(scope), [], 0, 0
        self._frames = [_Frame(closure=False)]
        self._returning, self._optional = returning, optional
        self._mutable = _mutable_names(body)

    def _function(self, fn: IRFunction) -> list[str]:
        params = self._parameters(fn)
        returns = self._returns.get(fn.name)
        if returns is None:
            if self._seen_returns is None:
                self._error("TYPE_REQUIRED", f"Le type de retour de {fn.name}() ne peut pas être déterminé : annotez-le.", fn)
            returns = I64
        self._enter(dict(params), fn.body, returns, fn.name in self._implicit_none)
        inner = self._body(fn.body)
        lines = [f"/// {line}".rstrip() for line in (fn.docstring or "").splitlines()]
        assigned = _assigned_names(fn.body) | self._mutable
        shown = [f"{'mut ' if name in assigned else ''}{rust_name(name)}: {kind}" for name, kind in params]
        lines.append(f"pub fn {rust_name(fn.name)}({', '.join(shown)}) -> pyrt::Result<{returns}> {{")
        return [*lines, *inner, "}"]

    def _entry(self, statements: tuple[IRStatement, ...]) -> list[str]:
        self._enter({}, statements, NONE, False)
        inner = self._body(statements)
        return ["/// Le bloc __main__ du module Python.", "pub fn run_main() -> pyrt::Result<()> {", *inner, "}"]

    def _body(self, stmts: tuple[IRStatement, ...]) -> list[str]:
        """A function body; the variables first assigned in a nested block are declared at its start."""
        self._tailed = False
        lines = self._block(stmts, 1, tail=True)
        if not self._tailed and not _ends(lines):
            if self._optional:
                lines.append(f"{INDENT}Ok(None) // fin de la fonction : None en Python")
            elif self._returning == NONE:
                lines.append(f"{INDENT}Ok(())")
            else:  # every Python path returns or raises, through a try block Rust cannot follow
                lines.append(f'{INDENT}unreachable!("chaque chemin se termine par return ou raise")')
        return [*self._hoisted, *lines]

    # -- statements -------------------------------------------------------------------------------
    def _block(self, stmts: tuple[IRStatement, ...], indent: int, tail: bool = False) -> list[str]:
        lines: list[str] = []
        last = max((i for i, s in enumerate(stmts) if s.kind != "comment"), default=-1)
        for number, stmt in enumerate(stmts):
            lines += self._stmt(stmt, indent, tail and number == last)
        return lines

    def _nested(self, stmts: tuple[IRStatement, ...], indent: int, tail: bool = False) -> list[str]:
        self._depth += 1
        try:
            return self._block(stmts, indent, tail)
        finally:
            self._depth -= 1

    def _stmt(self, stmt: IRStatement, indent: int, tail: bool = False) -> list[str]:
        pad = INDENT * indent
        if stmt.kind == "comment":
            return [f"{pad}// {part.strip()}" for part in (stmt.text or "").splitlines() if part.strip()]

        if stmt.kind == "return" and stmt.return_stmt is not None:
            return [f"{pad}{line}" for line in self._return(stmt.return_stmt.value, tail)]

        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            return self._bind(v.name, rust_type(v.type_ref), v.initializer, stmt, pad)

        if stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            return self._assignment(stmt, indent)

        if stmt.kind == "expression" and stmt.expression is not None:
            if stmt.expression.kind != "call":
                self._unsupported("Une expression isolée sans appel n'est pas traduite vers Rust.", stmt)
                return [f"{pad}// UNSUPPORTED_STMT"]
            return [f"{pad}{self._expr(stmt.expression).code};"]

        if stmt.kind in ("break", "continue"):
            return [f"{pad}{self._jump(stmt.kind)};"]

        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            # The last if/else of a function whose branches all return: the value of the function, as in idiomatic Rust.
            tail = tail and not self._frames[-1].closure and _tailable((stmt,))
            if tail:
                self._tailed = True
            lines = [f"{pad}if {self._cond(c.test)} {{", *self._nested(c.consequent, indent + 1, tail)]
            alternate = c.alternate
            while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None:
                nested = alternate[0].condition_stmt
                lines += [f"{pad}}} else if {self._cond(nested.test)} {{", *self._nested(nested.consequent, indent + 1, tail)]
                alternate = nested.alternate
            if alternate:
                lines += [f"{pad}}} else {{", *self._nested(alternate, indent + 1, tail)]
            return [*lines, f"{pad}}}"]

        if stmt.kind == "loop" and stmt.loop_stmt is not None:
            return self._loop(stmt, indent)

        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if ex.action == "raise":
                return [f"{pad}{self._raise(stmt, tail)}"]
            return self._try(stmt, indent)

        self._unsupported(f"Instruction IR non générée en Rust : {stmt.kind}", stmt)
        return [f"{pad}// UNSUPPORTED_STMT: {stmt.kind}"]

    def _return(self, value_expr: IRExpression | None, tail: bool) -> list[str]:
        frame = self._frames[-1]
        if value_expr is None:
            value = "None" if self._optional else "()"
        else:
            r = self._value(value_expr, _plain(self._returning))
            if self._seen_returns is not None:
                self._seen_returns.append(r.type)
            value = self._moved(r)
            if self._optional and r.type != NONE:
                value = f"Some({value})"
            elif self._optional:
                value = "None"
        if frame.closure:
            frame.flows.add("Return")
            return [f"return Ok(pyrt::Flow::Return({value}));"]
        return [f"Ok({value})" if tail else f"return Ok({value});"]

    def _jump(self, kind: str) -> str:
        frame = self._frames[-1]
        if frame.loops:
            return kind
        name = "Break" if kind == "break" else "Continue"
        frame.flows.add(name)
        return f"return Ok(pyrt::Flow::{name})"

    def _exception_name(self, python: str, stmt: IRStatement, raising: bool) -> str:
        if python not in EXCEPTIONS:
            self._warn(
                "EXCEPTION_TYPE_LOST",
                f"L'exception Python {python} n'existe pas dans pyrt : elle devient Exception"
                + ("." if raising else ", et le bloc except intercepte aussi les autres exceptions."),
                stmt,
            )
            return "Exception"
        return python

    def _raise(self, stmt: IRStatement, tail: bool) -> str:
        ex = stmt.exception_stmt
        assert ex is not None
        if ex.error_type is None:
            self._unsupported("raise sans exception (relancer l'exception en cours) n'est pas traduit vers Rust.", stmt)
            return "// UNSUPPORTED_RAISE"
        name = self._exception_name(ex.error_type.name, stmt, raising=True)
        if ex.message_expr is None:
            message = '""'
        else:
            text = self._expr(ex.message_expr)
            if ex.error_type.name == "KeyError":  # str(KeyError("b")) is 'b' in Python
                self._helpers.add("repr")
                message = f"pyrt::repr({self._ref(text)})"
            elif text.type == STR:
                message = text.text or text.code
            else:
                self._helpers.add("str")
                message = f"pyrt::str({self._ref(text)})"
        code = f'pyrt::raise("{name}", {message})'
        return code if tail and not self._frames[-1].closure else f"return {code};"

    def _bind(self, name: str, declared: str | None, value_expr: IRExpression | None, node: object, pad: str) -> list[str]:
        """`name = value` where `name` may be new: Python makes it a variable of the whole function."""
        known = name in self._scope
        kind = self._scope.get(name) if known else declared
        value = self._value(value_expr, kind) if value_expr is not None else _R(_default(kind or I64), kind)
        target = rust_name(name)
        if known:
            current = self._scope[name]
            if current is not None and value.type is not None and current != value.type and not (
                current.startswith("Option<") and value.type in (NONE, _plain(current))
            ):
                self._error(
                    "TYPE_CHANGE",
                    f"'{name}' change de type ({current} puis {value.type}) : en Rust une variable garde son type. "
                    "Utilisez une autre variable.",
                    node,
                )
            return [f"{pad}{target} = {self._fit(value, current)};"]
        kind = kind or value.type
        if name in self._globals:
            self._collision(name, node)
        if kind in (None, NONE):
            self._error("TYPE_REQUIRED", f"Le type de '{name}' ne peut pas être déterminé : annotez-le.", node)
            kind = kind or I64
        self._scope[name] = kind
        if self._depth > 0:
            # Python: the variable belongs to the whole function. Declared at its start, it outlives the block.
            self._mutable.add(name)
            self._hoisted.append(f"{INDENT}let mut {target}: {kind} = {_default(kind)};")
            return [f"{pad}{target} = {self._fit(value, kind)};"]
        mutable = "mut " if name in self._mutable else ""
        return [f"{pad}let {mutable}{target}: {kind} = {self._fit(value, kind)};"]

    def _collision(self, name: str, node: object) -> None:
        self._error(
            "NAME_COLLISION",
            f"'{name}' est aussi une constante du module : Rust lirait la variable locale comme un motif de cette constante. "
            "Renommez la variable.",
            node,
        )

    def _fit(self, value: _R, kind: str | None) -> str:
        """The code of `value` stored where `kind` is declared: an Option receives Some(value)."""
        code = self._moved(value)
        if kind and kind.startswith("Option<") and value.type != kind:
            return "None" if value.type == NONE else f"Some({code})"
        return code

    def _assignment(self, stmt: IRStatement, indent: int) -> list[str]:
        assert stmt.target is not None and stmt.expression is not None
        pad = INDENT * indent
        op = stmt.operator or "="
        target = stmt.target
        if target.kind == "index" and len(target.operands) == 2:
            return self._store(stmt, op, pad)
        if target.kind != "identifier":
            self._unsupported("Seules les variables et les éléments de liste peuvent être affectés.", stmt)
            return [f"{pad}// UNSUPPORTED_ASSIGNMENT"]
        name = target.raw
        if op == "=":
            return self._bind(name, None, stmt.expression, stmt, pad)
        kind = self._type_of(name)
        right = self._expr(stmt.expression)
        if _element(kind) or _element(right.type):
            self._unsupported(f"'{op}' sur une liste n'est pas traduit vers Rust.", stmt)
        if kind == I64 and (right.type == F64 or op == "/="):
            self._error(
                "TYPE_CHANGE",
                f"'{name}' est un entier et deviendrait décimal : en Rust une variable garde son type. Déclarez-la en float.",
                stmt,
            )
        variable = rust_name(name)
        if kind == STR and op == "+=" and right.type == STR:
            return [f"{pad}{variable} += {right.text or '&' + _paren(right, 90)};"]
        if op in ("+=", "-=", "*=") and kind in (I64, F64) and right.type in (I64, F64):
            value = self._as_float(right) if kind == F64 and right.type == I64 else right
            return [f"{pad}{variable} {op} {value.code};"]
        updated = self._arith(op[:-1], _R(variable, kind), right, stmt.expression)
        return [f"{pad}{variable} = {updated.code};"]

    def _store(self, stmt: IRStatement, op: str, pad: str) -> list[str]:
        """values[i] = v, values[i] op= v: Python evaluates the list and the index once."""
        assert stmt.target is not None and stmt.expression is not None
        values_expr, index_expr = stmt.target.operands
        base = self._expr(values_expr)
        element = _element(base.type)
        if base.type is not None and element is None:
            self._unsupported("Seuls les éléments d'une liste peuvent être affectés (un texte ne change pas en Python).", stmt)
        index = self._expr(index_expr)
        self._helpers.add("list")
        if op == "=":
            value = self._value(stmt.expression, element)
            if base.calls or index.calls:  # Python evaluates the value first, then the list and the index
                name = self._name("value")
                return [f"{pad}let {name} = {self._fit(value, element)};",
                        f"{pad}{_paren(base, 100)}.set({index.code}, {name})?;"]
            return [f"{pad}{_paren(base, 100)}.set({index.code}, {self._fit(value, element)})?;"]
        lines = [f"{pad}{{"]
        name, at = _paren(base, 100), index.code
        if base.calls or index.calls:
            name, at = self._name("list"), self._name("at")
            lines += [f"{pad}{INDENT}let {name} = {self._moved(base)};", f"{pad}{INDENT}let {at}: i64 = {index.code};"]
        current = _R(f"{name}.get({at})?", element, raises=True)
        updated = self._arith(op[:-1], current, self._expr(stmt.expression), stmt.expression)
        lines += [f"{pad}{INDENT}{name}.set({at}, {updated.code})?;", f"{pad}}}"]
        return lines

    def _loop(self, stmt: IRStatement, indent: int) -> list[str]:
        pad = INDENT * indent
        lp = stmt.loop_stmt
        assert lp is not None
        frame = self._frames[-1]
        if lp.loop_kind == "while" and lp.condition is not None:
            cond = lp.condition
            head = "loop {" if cond.kind == "literal" and cond.raw == "true" else f"while {self._cond(cond)} {{"
            return [f"{pad}{head}", *self._loop_body(lp.body, indent), f"{pad}}}"]
        if lp.loop_kind == "foreach" and lp.binding_name and lp.iterable is not None:
            iterable = self._expr(lp.iterable)
            element: str | None
            if iterable.type == STR:
                self._helpers.add("chars")
                source, element = f"pyrt::chars({self._ref(iterable)})", STR
            else:
                self._helpers.add("list")
                element = _element(iterable.type)
                if element is None:
                    self._unsupported("Seuls une liste et un texte peuvent être parcourus par for ... in vers Rust.", stmt)
                source = f"{_paren(iterable, 100)}.iter()"
            return self._for(lp.binding_name, element, source, lp.body, indent)
        if (
            lp.loop_kind == "for" and lp.binding_name and lp.init_stmt and lp.init_stmt.variable_decl and lp.condition
            and lp.update_stmt and lp.update_stmt.expression is not None and len(lp.condition.operands) == 2
        ):
            init = lp.init_stmt.variable_decl.initializer
            start = self._expr(init) if init is not None else _R("0", I64, untyped=True, literal=True)
            stop = self._expr(lp.condition.operands[1])
            step = self._expr(lp.update_stmt.expression)
            if start.untyped and stop.untyped:  # Rust would count with i32
                start = replace(start, code=f"{start.code}_i64" if start.literal else start.code)
            if step.code == "1" and lp.condition.operator == "<":
                source = f"{_paren(start, 60)}..{_paren(stop, 60)}"
            else:
                self._helpers.add("range")
                source = f"pyrt::range({start.code}, {stop.code}, {step.code})"
            return self._for(lp.binding_name, I64, source, lp.body, indent)
        del frame
        self._unsupported("Forme de boucle non convertible proprement vers Rust.", stmt)
        return [f"{pad}// UNSUPPORTED_LOOP"]

    def _for(self, name: str, element: str | None, source: str, body: tuple[IRStatement, ...], indent: int) -> list[str]:
        pad = INDENT * indent
        target = rust_name(name)
        if name in self._scope:  # Python: the loop assigns the variable that exists, which keeps the last value
            item = self._name("item")
            return [f"{pad}for {item} in {source} {{", f"{pad}{INDENT}{target} = {item};", *self._loop_body(body, indent),
                    f"{pad}}}"]
        self._scope[name] = element
        rebinds = name in _assigned_names(body)
        lines = [f"{pad}for {'mut ' if rebinds else ''}{target} in {source} {{", *self._loop_body(body, indent), f"{pad}}}"]
        del self._scope[name]
        return lines

    def _loop_body(self, body: tuple[IRStatement, ...], indent: int) -> list[str]:
        frame = self._frames[-1]
        frame.loops += 1
        try:
            return self._nested(body, indent + 1)
        finally:
            frame.loops -= 1

    def _try(self, stmt: IRStatement, indent: int) -> list[str]:
        """try / except / finally: each block is a closure, so that `?` stops at it; its Flow says how it ended."""
        pad = INDENT * indent
        ex = stmt.exception_stmt
        assert ex is not None
        outcome = self._name("outcome")
        flow = f"pyrt::Result<pyrt::Flow<{self._returning}>>"
        flows: set[str] = set()

        def closure(stmts: tuple[IRStatement, ...], first: list[str]) -> list[str]:
            self._frames.append(_Frame(closure=True))
            try:
                inner = self._nested(stmts, indent + 1)
            finally:
                flows.update(self._frames.pop().flows)
            return [*first, *inner] if _ends(inner) else [*first, *inner, f"{pad}{INDENT}Ok(pyrt::Flow::Next)"]

        lines = [f"{pad}// try", f"{pad}let {outcome} = (|| -> {flow} {{", *closure(ex.try_body, []), f"{pad}}})();"]
        if ex.catch_body or not ex.finally_body:
            caught = self._exception_name(ex.error_type.name if ex.error_type else "BaseException", stmt, raising=False)
            binding = ex.binding_name
            name = rust_name(binding) if binding else self._name("caught")
            saved = self._scope.get(binding) if binding else None
            if binding:
                self._scope[binding] = "pyrt::Exception"
            body = closure(ex.catch_body, [])
            if binding:
                if saved is None:
                    self._scope.pop(binding, None)
                else:
                    self._scope[binding] = saved
            lines += [
                f"{pad}let {outcome} = match {outcome} {{",
                f'{pad}{INDENT}Err({name}) if {name}.is("{caught}") => (|| -> {flow} {{  // except {caught}',
                *[f"{INDENT}{line}" for line in body],
                f"{pad}{INDENT}}})(),",
                f"{pad}{INDENT}other => other,",
                f"{pad}}};",
            ]
        if ex.finally_body:
            lines += [f"{pad}// finally", *self._nested(ex.finally_body, indent)]
        if not flows:
            return [*lines, f"{pad}{outcome}?;"]
        arms = []
        frame = self._frames[-1]
        if "Return" in flows:
            if frame.closure:
                frame.flows.add("Return")
                arms.append("pyrt::Flow::Return(value) => return Ok(pyrt::Flow::Return(value)),")
            else:
                arms.append("pyrt::Flow::Return(value) => return Ok(value),")
        for name in ("Break", "Continue"):
            if name in flows:
                arms.append(f"pyrt::Flow::{name} => {self._jump(name.lower())},")
        arms.append("pyrt::Flow::Next => {}" if len(flows) == 3 else "_ => {}")
        return [*lines, f"{pad}match {outcome}? {{", *(f"{pad}{INDENT}{arm}" for arm in arms), f"{pad}}}"]

    # -- expressions -------------------------------------------------------------------------------
    def _name(self, stem: str) -> str:
        self._temp += 1
        return f"{stem}_{self._temp}_"

    def _type_of(self, name: str) -> str | None:
        return self._scope[name] if name in self._scope else self._globals.get(name)

    def _infer(self, expr: IRExpression | None) -> str | None:
        """Static type of an expression, without emitting anything."""
        if expr is None:
            return None
        saved = (self._scope, self._helpers, self.diagnostics, self._temp)
        self._scope, self._helpers, self.diagnostics = {}, set(), []
        try:
            return self._expr(expr).type
        finally:
            self._scope, self._helpers, self.diagnostics, self._temp = saved

    def _moved(self, r: _R) -> str:
        """The code of a value given away (argument, return, element): a variable is cloned, a list shared."""
        if r.place and r.type not in _COPY:
            return f"{_paren(r, 100)}.clone()"
        return r.code

    def _ref(self, r: _R) -> str:
        """A reference to the value: a text literal or a text constant is already a &str."""
        if r.text is not None:
            return r.text
        return f"&{_paren(r, 90)}"

    def _typed(self, expr: IRExpression, r: _R) -> _R:
        """A value passed where Rust has no type to give it: integer literals become i64."""
        if r.untyped and r.type == I64:
            saved, self._suffix = self._suffix, True
            try:
                return self._expr(expr)
            finally:
                self._suffix = saved
        return r

    def _value(self, expr: IRExpression | None, expected: str | None) -> _R:
        """An expression stored where `expected` is declared: a list literal takes its element type."""
        if expr is None:
            return _R("()", NONE)
        if expr.kind == "array" and expected and _element(_plain(expected)):
            return self._list(expr, _plain(expected))
        if expr.kind == "literal" and expr.literal_type == "null" and expected and expected.startswith("Option<"):
            return _R("None", expected, literal=True)
        r = self._expr(expr)
        if _plain(expected) == F64 and r.type == I64:
            return self._as_float(r)
        return r

    def _list(self, expr: IRExpression, expected: str | None) -> _R:
        self._helpers.add("list")
        inner = _element(expected)
        items = [self._value(e, inner) for e in expr.operands]
        if inner is None:
            items = [self._typed(e, i) for e, i in zip(expr.operands, items, strict=True)]
        types = {i.type for i in items}
        element = inner or (next(iter(types)) if len(types) == 1 and None not in types else None)
        if element is None:
            self._error("TYPE_REQUIRED", "Le type des éléments de cette liste ne peut pas être déterminé : annotez la variable.", expr)
            element = I64
        listed = ", ".join(self._moved(i) for i in items)
        code = f"pyrt::list(vec![{listed}])" if items else f"pyrt::list::<{element}>(Vec::new())"
        return _R(code, f"pyrt::List<{element}>", **_join(*items))

    def _as_float(self, r: _R) -> _R:
        if r.type == F64:
            return r
        if r.literal and r.code.lstrip("-").isdigit():
            return replace(r, code=f"{r.code.removesuffix('_i64')}.0", type=F64, untyped=False)
        return replace(r, code=f"({_paren(r, 90)} as f64)", type=F64, prec=100, place=False, untyped=False, literal=False)

    def _cond(self, expr: IRExpression) -> str:
        """Expression used as a condition: Python truthiness made explicit."""
        return self._condition(expr).code

    def _condition(self, expr: IRExpression) -> _R:
        if expr.kind == "binary" and expr.operator in ("and", "or") and len(expr.operands) == 2:
            op = "&&" if expr.operator == "and" else "||"
            left, right = (self._condition(e) for e in expr.operands)
            prec = _PREC[op]
            return _R(f"{_paren(left, prec)} {op} {_paren(right, prec + 1)}", BOOL, prec, **_join(left, right))
        if expr.kind == "unary" and expr.operator in ("not", "!") and expr.operands:
            inner = self._condition(expr.operands[0])
            return replace(inner, code=f"!{_paren(inner, 90)}", prec=90, place=False)
        return self._truth(self._expr(expr), expr)

    def _truth(self, r: _R, expr: IRExpression | None = None) -> _R:
        if r.type == BOOL:
            return r
        if expr is not None:
            r = self._typed(expr, r)
        self._helpers.add("truthy")
        return replace(r, code=f"pyrt::truthy({self._ref(r)})", type=BOOL, prec=100, place=False, untyped=False, text=None)

    def _expr(self, expr: IRExpression) -> _R:
        kind = expr.kind
        if kind == "literal":
            return self._literal(expr)
        if kind == "identifier":
            name = expr.raw
            if name in self._aliases and name not in self._scope:
                return _R(self._aliases[name])
            if name in self._texts and name not in self._scope:
                return _R(f"String::from({rust_name(name)})", STR, text=rust_name(name))
            if name in self._scope:
                return _R(rust_name(name), self._scope[name], place=True)
            return _R(rust_name(name), self._globals.get(name))
        if kind == "array":
            return self._list(expr, None)
        if kind == "index" and len(expr.operands) == 2:
            sequence = self._expr(expr.operands[0])
            index = self._expr(expr.operands[1])
            if sequence.type == STR:
                self._helpers.add("char_at")
                return _R(f"pyrt::char_at({self._ref(sequence)}, {index.code})?", STR, calls=sequence.calls or index.calls,
                          raises=True)
            self._helpers.add("list")
            return _R(f"{_paren(sequence, 100)}.get({index.code})?", _element(sequence.type), calls=sequence.calls or index.calls,
                      raises=True)
        if kind == "member" and len(expr.operands) == 1:
            owner = expr.operands[0]
            if owner.kind == "identifier" and owner.raw in self._aliases:
                return _R(f"{self._aliases[owner.raw]}::{rust_name(expr.raw)}")
            self._unsupported(f"Accès à l'attribut '{expr.raw}' non traduit vers Rust.", expr)
            return _R(f"{_paren(self._expr(owner), 100)}.{expr.raw}")
        if kind == "unary" and len(expr.operands) == 1:
            if expr.operator in ("not", "!"):
                inner = self._truth(self._expr(expr.operands[0]), expr.operands[0])
                return replace(inner, code=f"!{_paren(inner, 90)}", prec=90)
            operand = self._expr(expr.operands[0])
            if expr.operator == "+":
                return operand
            code = _paren(operand, 91)
            if operand.literal and expr.operator == "-":
                return replace(operand, code=f"-{code}", prec=90, place=False)
            return replace(operand, code=f"{expr.operator}{code}", prec=90, place=False, literal=False)
        if kind == "binary" and len(expr.operands) == 2:
            return self._binary(expr)
        if kind == "call" and expr.operands:
            return self._call(expr)
        self._unsupported(f"Expression IR non générée en Rust : {kind}", expr)
        return _R(expr.raw or "()")

    def _literal(self, expr: IRExpression) -> _R:
        raw = expr.raw or ""
        if expr.literal_type == "bool":
            return _R("true" if raw == "true" else "false", BOOL, literal=True)
        if expr.literal_type == "null":
            return _R("()", NONE, literal=True)
        if expr.literal_type == "string":
            text = _string(raw)
            if text is None:
                self._unsupported("Texte contenant un caractère de substitution isolé : il n'a pas d'encodage UTF-8.", expr)
                text = '""'
            return _R(f"String::from({text})", STR, text=text, literal=True)
        if expr.literal_type == "float":
            special = {"inf": "f64::INFINITY", "-inf": "f64::NEG_INFINITY", "nan": "f64::NAN"}
            if raw in special:
                return _R(special[raw], F64, literal=True)
            value = float(raw)
            return _R("f64::INFINITY" if math.isinf(value) else repr(value), F64, literal=True)
        if expr.literal_type == "int":
            return _R(f"{raw}_i64" if self._suffix else raw, I64, literal=True, untyped=True)
        return _R(raw, literal=True)

    def _binary(self, expr: IRExpression) -> _R:
        op = expr.operator or ""
        left_expr, right_expr = expr.operands
        if op in ("and", "or"):
            left, right = self._expr(left_expr), self._expr(right_expr)
            if left.type == BOOL and right.type == BOOL:
                rop = "&&" if op == "and" else "||"
                prec = _PREC[rop]
                return _R(f"{_paren(left, prec)} {rop} {_paren(right, prec + 1)}", BOOL, prec, **_join(left, right))
            if left.type != right.type or left.type is None:
                self._unsupported(
                    f"'{op}' rend une de ses deux valeurs : ici elles n'ont pas le même type, ce qu'une expression Rust ne permet pas.",
                    expr,
                )
            self._helpers.add("truthy")
            name = self._name("value")
            kept, other = (self._moved(right), name) if op == "and" else (name, self._moved(right))
            code = f"{{ let {name} = {self._moved(left)}; if pyrt::truthy(&{name}) {{ {kept} }} else {{ {other} }} }}"
            return _R(code, left.type, **_join(left, right))
        if op in ("==", "!="):
            left, right = self._expr(left_expr), self._expr(right_expr)
            if left.type == right.type and left.type in (I64, F64, BOOL, STR):
                if left.type == STR:
                    left, right = (replace(r, code=r.text) if r.text else r for r in (left, right))
                return _R(f"{_paren(left, 51)} {op} {_paren(right, 51)}", BOOL, 50, **_join(left, right))
            left, right = self._typed(left_expr, left), self._typed(right_expr, right)
            self._helpers.add("eq")
            code = f"pyrt::eq({self._ref(left)}, {self._ref(right)})"
            return _R(code if op == "==" else f"!{code}", BOOL, 100 if op == "==" else 90, **_join(left, right))
        if op in ("<", "<=", ">", ">="):
            left, right = self._expr(left_expr), self._expr(right_expr)
            if _element(left.type) or _element(right.type):
                self._unsupported(f"'{op}' entre des listes n'est pas traduit vers Rust.", expr)
            if _number(left.type, right.type) == F64:
                left, right = self._as_float(left), self._as_float(right)
            return _R(f"{_paren(left, 51)} {op} {_paren(right, 51)}", BOOL, 50, **_join(left, right))
        return self._arith(op, self._expr(left_expr), self._expr(right_expr), right_expr)

    def _arith(self, op: str, left: _R, right: _R, right_expr: IRExpression) -> _R:
        """Arithmetic with Python semantics; `right_expr` tells whether the divisor can be zero."""
        numeric = _number(left.type, right.type)
        effects = _join(left, right)
        if op == "+" and STR in (left.type, right.type):
            if left.type != right.type:
                self._unsupported("'+' entre un texte et une autre valeur lève TypeError en Python.", right_expr)
            parts = (*(left.parts or (left,)), *(right.parts or (right,)))
            return _R(f"format!({_format(list(parts))})", STR, parts=parts, calls=effects["calls"], raises=effects["raises"])
        if _element(left.type) or _element(right.type):
            self._unsupported(f"'{op}' sur des listes n'est pas traduit vers Rust.", right_expr)
        if op == "/":
            if numeric == I64 and not nonzero_literal(right_expr):
                self._helpers.add("div_int")
                return _R(f"pyrt::div_int({left.code}, {right.code})?", F64, calls=effects["calls"], raises=True)
            a, b = self._as_float(left), self._as_float(right)
            if nonzero_literal(right_expr):
                return _R(f"{_paren(a, 80)} / {_paren(b, 81)}", F64, 80, calls=effects["calls"], raises=effects["raises"])
            self._helpers.add("div")
            return _R(f"pyrt::div({a.code}, {b.code})?", F64, calls=effects["calls"], raises=True)
        if op in ("//", "%"):
            helper = "floordiv" if op == "//" else "modulo"
            if numeric != I64:
                helper += "_float"
                left, right = self._as_float(left), self._as_float(right)
            self._helpers.add(helper)
            return _R(f"pyrt::{helper}({left.code}, {right.code})?", numeric or F64, calls=effects["calls"], raises=True)
        if op == "**":
            exponent = right_expr.raw if right_expr.kind == "literal" and right_expr.literal_type == "int" else None
            if exponent is not None and _plain(left.type) == I64 and int(exponent) < 2**32:
                self._helpers.add("ipow")
                return _R(f"pyrt::ipow({left.code}, {exponent})", I64, calls=effects["calls"], raises=effects["raises"])
            self._helpers.add("fpow")
            a, b = self._as_float(left), self._as_float(right)
            return _R(f"pyrt::fpow({a.code}, {b.code})?", F64, calls=effects["calls"], raises=True)
        if op in ("+", "-", "*"):
            if numeric == F64:
                left, right = self._as_float(left), self._as_float(right)
            prec = _PREC[op]
            untyped = left.untyped and right.untyped
            return _R(f"{_paren(left, prec)} {op} {_paren(right, prec + 1)}", numeric, prec, untyped=untyped, calls=effects["calls"], raises=effects["raises"])
        self._unsupported(f"Opérateur '{op}' non traduit vers Rust.", right_expr)
        return _R(f"{_paren(left, 70)} {op} {_paren(right, 71)}", None, 70)

    def _call(self, expr: IRExpression) -> _R:
        callee_expr, arg_exprs = expr.operands[0], expr.operands[1:]
        name = callee_expr.raw if callee_expr.kind == "identifier" else None
        member = callee_expr.operands[0].raw if callee_expr.kind == "member" and callee_expr.operands else None
        # A function of the project types its parameters: a list literal, [] included, takes the element type there.
        known = name is not None and name not in self._scope and (name in self._functions or name in self._imported) or (
            member is not None and f"{member}.{callee_expr.raw}" in self._imported
        )
        args = [_R("", None) if known and a.kind == "array" else self._expr(a) for a in arg_exprs]
        local = name is not None and (name in self._scope or name in self._globals or name in self._returns)
        if name is not None and not local and name not in self._aliases:
            builtin = self._builtin(self._math_functions.get(name, name), args, expr, arg_exprs)
            if builtin is not None:
                return builtin
        if callee_expr.kind == "member" and len(callee_expr.operands) == 1:
            base_expr = callee_expr.operands[0]
            member = callee_expr.raw
            if base_expr.kind == "identifier" and base_expr.raw in self._math and member in ("sqrt", "floor", "ceil"):
                builtin = self._builtin(member, args, expr, arg_exprs)
                if builtin is not None:
                    return builtin
            if base_expr.kind == "identifier" and base_expr.raw in self._aliases and base_expr.raw not in self._scope:
                key = f"{base_expr.raw}.{member}"
                listed = self._arguments(key, args, arg_exprs, expr)
                result = self._imported[key].returns if key in self._imported else None
                return _R(f"{self._aliases[base_expr.raw]}::{rust_name(member)}({listed})?", result, calls=True, raises=True)
            base = self._expr(base_expr)
            if member == "append" and len(args) == 1 and (_element(base.type) or base.type is None):
                value = self._value(arg_exprs[0], _element(base.type))
                return _R(f"{_paren(base, 100)}.append({self._fit(value, _element(base.type))})", NONE, calls=True,
                          raises=value.raises)
            self._unsupported(f"Méthode '{member}' non traduite vers Rust.", expr)
            return _R(f"{_paren(base, 100)}.{member}({', '.join(a.code for a in args)})", calls=True)
        if name is not None:
            target = self._aliases.get(name, rust_name(name)) if name not in self._scope else rust_name(name)
            listed = self._arguments(name, args, arg_exprs, expr)
            result = self._returns.get(name) if name not in self._aliases else self._imported[name].returns if name in self._imported else None
            return _R(f"{target}({listed})?", result, calls=True, raises=True)
        self._unsupported("Appel d'une expression calculée non traduit vers Rust.", expr)
        return _R(f"{_paren(self._expr(callee_expr), 100)}({', '.join(a.code for a in args)})", calls=True)

    def _arguments(self, name: str, args: list[_R], arg_exprs: tuple[IRExpression, ...], expr: IRExpression) -> str:
        """Arguments of a call to a function of the module: the default values Python would use are given."""
        fn = self._functions.get(name) if name not in self._aliases else None
        if fn is None and name in self._imported:
            return self._imported_arguments(self._imported[name], args, arg_exprs, expr)
        if fn is None:
            return ", ".join(self._moved(a) for a in args)
        params = self._parameters(fn) if self._seen_returns is None else [(p.name, rust_type(p.type_ref) or I64) for p in fn.parameters]
        codes = []
        for number, (pname, ptype) in enumerate(params):
            if number < len(args):
                value = self._value(arg_exprs[number], ptype)
                codes.append(self._fit(value, ptype))
                continue
            default = fn.parameters[number].default_value
            if default is None:
                self._error("TYPE_ERROR", f"{name}() attend l'argument '{pname}'.", expr)
                break
            codes.append(self._fit(self._value(default, ptype), ptype))
        if len(args) > len(params):
            self._error("TYPE_ERROR", f"{name}() reçoit {len(args)} arguments pour {len(params)} paramètres.", expr)
        return ", ".join(codes)

    def _imported_arguments(self, sig: _Signature, args: list[_R], arg_exprs: tuple[IRExpression, ...], expr: IRExpression) -> str:
        """Arguments of a call to a function of another module of the project, with the default values it would use."""
        codes = []
        for number, (pname, ptype) in enumerate(sig.params):
            if number < len(args):
                codes.append(self._fit(self._value(arg_exprs[number], ptype), ptype))
            elif sig.defaults[number] is not None:
                codes.append(str(sig.defaults[number]))
            elif sig.has_default[number]:
                self._unsupported(
                    f"La valeur par défaut de '{pname}' de {sig.name}(), dans un autre module, n'est pas littérale : "
                    "donnez cet argument à l'appel.",
                    expr,
                )
                break
            else:
                self._error("TYPE_ERROR", f"{sig.name}() attend l'argument '{pname}'.", expr)
                break
        if len(args) > len(sig.params):
            self._error("TYPE_ERROR", f"{sig.name}() reçoit {len(args)} arguments pour {len(sig.params)} paramètres.", expr)
        return ", ".join(codes)

    def default_values(self, module: IRModule, name: str) -> list[str]:
        """Rust code of the default values of a function's parameters, in order (the harness gives them).

        A value may read a constant of the module: the harness imports the module's items before the call.
        """
        self._imports(module, [])
        self._prepare(module)
        fn = self._functions[name]
        self._scope, self._frames = {}, []
        found = []
        for p, (_, ptype) in zip(fn.parameters, self._parameters(fn), strict=True):
            if p.default_value is not None:
                found.append(self._fit(self._value(p.default_value, ptype), ptype))
        return found

    def _builtin(self, name: str, args: list[_R], expr: IRExpression, arg_exprs: tuple[IRExpression, ...]) -> _R | None:
        if name == "print":
            shown: list[_R] = []
            for number, (arg, arg_expr) in enumerate(zip(args, arg_exprs, strict=True)):
                arg = self._typed(arg_expr, arg)
                if number:
                    shown.append(_R('String::from(" ")', STR, text='" "'))
                if arg.type in (STR, I64):
                    shown.append(arg)
                else:
                    self._helpers.add("str")
                    shown.append(_R(f"pyrt::str({self._ref(arg)})", STR))
            return _R(f"println!({_format(shown)})" if args else "println!()", NONE, calls=True, raises=any(a.raises for a in args))
        if len(args) == 1:
            arg = self._typed(arg_exprs[0], args[0])

            def checked(code: str, kind: str) -> _R:
                return _R(code, kind, calls=arg.calls, raises=True)

            if name == "len":
                self._helpers.add("len")
                return _R(f"pyrt::len({self._ref(arg)})", I64, calls=arg.calls, raises=arg.raises)
            if name == "str":
                if arg.type == STR:
                    return arg
                self._helpers.add("str")
                return _R(f"pyrt::str({self._ref(arg)})", STR, calls=arg.calls, raises=arg.raises)
            if name == "int":
                if arg.type == STR:
                    self._helpers.add("int_of_str")
                    return checked(f"pyrt::int_of_str({self._ref(arg)})?", I64)
                if arg.type == F64:
                    self._helpers.add("int_of_float")
                    return checked(f"pyrt::int_of_float({arg.code})?", I64)
                if arg.type == BOOL:
                    return _R(f"i64::from({arg.code})", I64, calls=arg.calls, raises=arg.raises)
                return arg
            if name == "float":
                if arg.type == STR:
                    self._helpers.add("float_of_str")
                    return checked(f"pyrt::float_of_str({self._ref(arg)})?", F64)
                if arg.type == BOOL:
                    return _R(f"f64::from({arg.code})", F64, calls=arg.calls, raises=arg.raises)
                return self._as_float(arg)
            if name in ("round", "floor", "ceil"):
                if arg.type in (I64, BOOL):
                    return arg if arg.type == I64 else _R(f"i64::from({arg.code})", I64, calls=arg.calls, raises=arg.raises)
                self._helpers.add(name)
                return checked(f"pyrt::{name}({self._as_float(arg).code})?", I64)
            if name == "sqrt":
                self._helpers.add("sqrt")
                return checked(f"pyrt::sqrt({self._as_float(arg).code})?", F64)
            if name == "abs":
                kind = F64 if arg.type == F64 else I64
                return _R(f"{kind}::abs({arg.code})", kind, calls=arg.calls, raises=arg.raises)
        if name in ("min", "max") and len(args) >= 2:
            typed = [self._typed(e, a) for e, a in zip(arg_exprs, args, strict=True)]
            kinds = {a.type for a in typed}
            if kinds == {I64, F64}:
                self._unsupported(
                    f"{name}() entre un entier et un décimal rend en Python la valeur d'origine (5 ou 5.0) ; Rust la convertirait.", expr
                )
            self._helpers.add(name)
            listed = ", ".join(self._moved(a) for a in typed)
            return _R(f"pyrt::{name}(&[{listed}])", kinds.pop() if len(kinds) == 1 else None,
                      calls=any(t.calls for t in typed), raises=any(t.raises for t in typed))
        return None

    # -- diagnostics -------------------------------------------------------------------------------
    def _add(self, code: str, message: str, severity: DiagnosticSeverity, node: object = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, severity, "rust-gen", getattr(node, "location", None)))

    def _error(self, code: str, message: str, node: object = None) -> None:
        self._add(code, message, DiagnosticSeverity.ERROR, node)

    def _unsupported(self, message: str, node: object = None) -> None:
        self._error("UNSUPPORTED_CONSTRUCT", message, node)

    def _warn(self, code: str, message: str, node: object = None) -> None:
        if not any(d.code == code and d.message == message for d in self.diagnostics):
            self._add(code, message, DiagnosticSeverity.WARNING, node)

    def _info(self, code: str, message: str) -> None:
        self._add(code, message, DiagnosticSeverity.INFO)


def _format(parts: list[_R]) -> str:
    """Arguments of format! or println!: the text literals inside the format, the other values as {}."""
    text, values = [], []
    for part in parts:
        if part.text is not None and part.text.startswith('"'):
            text.append(part.text[1:-1].replace("{", "{{").replace("}", "}}"))
        else:
            text.append("{}")
            values.append(part.text if part.text is not None else part.code)
    return ", ".join([f'"{"".join(text)}"', *values])


def _paren(r: _R, prec: int) -> str:
    """The code of `r` as an operand of an operator of precedence `prec`."""
    return f"({r.code})" if r.prec < prec else r.code


def _ends(lines: list[str]) -> bool:
    """True when the last line of a body already gives its value or leaves it."""
    last = next((line.strip() for line in reversed(lines) if line.strip() and not line.strip().startswith("//")), "")
    return last.startswith(("return ", "Ok(", "pyrt::raise(")) or last == "unreachable!()"


def _tailable(stmts: tuple[IRStatement, ...]) -> bool:
    """True when the block ends with return, raise, or an if/else whose branches all do."""
    last = next((s for s in reversed(stmts) if s.kind != "comment"), None)
    if last is None:
        return False
    if last.kind == "return":
        return True
    if last.kind == "exception" and last.exception_stmt is not None:
        return last.exception_stmt.action == "raise" and last.exception_stmt.error_type is not None
    if last.kind == "condition" and last.condition_stmt is not None:
        c = last.condition_stmt
        return bool(c.alternate) and _tailable(c.consequent) and _tailable(c.alternate)
    return False


def _mutable_names(body: tuple[IRStatement, ...]) -> set[str]:
    """Names Rust must declare `mut`: assigned more than once, or by an augmented assignment."""
    counts: dict[str, int] = {}
    found: set[str] = set()
    for stmt in _walk_statements(body):
        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            counts[stmt.variable_decl.name] = counts.get(stmt.variable_decl.name, 0) + 1
        if stmt.kind == "assignment" and stmt.target is not None and stmt.target.kind == "identifier":
            name = stmt.target.raw
            counts[name] = counts.get(name, 0) + 1
            if (stmt.operator or "=") != "=":
                found.add(name)
        if stmt.kind == "loop" and stmt.loop_stmt is not None and stmt.loop_stmt.binding_name:
            counts[stmt.loop_stmt.binding_name] = counts.get(stmt.loop_stmt.binding_name, 0) + 1
    return found | {name for name, count in counts.items() if count > 1}
