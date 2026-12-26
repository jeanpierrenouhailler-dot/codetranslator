"""Checks the tree of a MATLAB file and lowers it to the IR, MATLAB's rules made explicit as calls to mrt.py.

Every operator, index, assignment and function of MATLAB becomes a call to the helper of mrt.py (languages/python)
that reproduces it as GNU Octave 9 runs it (operator "r" of the IR, the helper's name in `raw`). A name is a variable
of the function (or of the script) when it is assigned somewhere in it, a function otherwise: of the file, of another
file of the project, or of MATLAB. What the Python program cannot do as MATLAB does is refused here, with its reason:
the translation is never partial.
"""

from __future__ import annotations

import itertools
import posixpath
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NoReturn

from engine.diagnostics.models import SourceLocation, SourcePosition
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRCondition,
    IRException,
    IRExpression,
    IRFunction,
    IRImport,
    IRImportBinding,
    IRLoop,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRType,
    ProvenanceMetadata,
    generate_stable_id,
)

from .builtins import BUILTINS, OCTAVE_FUNCTIONS, REFUSED, Builtin
from .names import free_name, python_name
from .parser import File, Function, N

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-matlab (sous-ensemble de MATLAB, comme GNU Octave 9)"
MAX_FRAMES = 253  # Octave 9: the 254th nested call of a function stops with « max_recursion_depth exceeded »

_BINARY = {
    "+": "_m_plus", "-": "_m_minus", ".*": "_m_times", "./": "_m_rdivide", ".\\": "_m_ldivide", ".^": "_m_power",
    "*": "_m_mtimes", "/": "_m_mrdivide", "\\": "_m_mldivide", "^": "_m_mpower",
    "==": "_m_eq", "~=": "_m_ne", "<": "_m_lt", "<=": "_m_le", ">": "_m_gt", ">=": "_m_ge", "&": "_m_and", "|": "_m_or",
}
_UNARY = {"-": "_m_uminus", "+": "_m_uplus", "~": "_m_not"}
_SPECIAL_NAMES = frozenset({"nargin", "nargout", "varargin", "varargout", "ans", "end"})


class Refused(Exception):
    def __init__(self, code: str, message: str, line: int, col: int, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col, self.hint = code, message, line, col, hint


@dataclass
class FnInfo:
    """A function of the program, known where it is called."""

    name: str
    python: str
    path: str
    params: list[str]
    outputs: list[str]
    varargin: bool
    varargout: bool
    optional: bool  # it reads nargin: it may be called with fewer arguments than parameters
    node: Function | None = None
    main: bool = False  # the first function of a function file (the one other files call)

    @property
    def fixed(self) -> list[str]:
        return [p for p in self.params if p != "varargin"]

    @property
    def fixed_outputs(self) -> list[str]:
        return [o for o in self.outputs if o != "varargout"]


@dataclass
class Scope:
    """A Python scope being written: the script (the module), a function, or an anonymous function."""

    parent: Scope | None
    kind: str  # script | function | lambda
    info: FnInfo | None
    variables: set[str]  # MATLAB names that are variables here
    names: dict[str, str] = field(default_factory=dict)  # MATLAB variable -> Python name
    assigned: set[str] = field(default_factory=set)  # surely assigned at this point
    undefined: set[str] = field(default_factory=set)  # variables Python must create at the start (_M_UNDEF)
    loops: int = 0
    captures: dict[str, str] = field(default_factory=dict)  # lambda: outer MATLAB variable -> Python name


def walk(node: object) -> Iterator[N]:
    """Every node under `node` (lists, tuples, branches of if and switch), anonymous functions included."""
    stack: list[object] = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, N):
            yield item
            for key, value in item.__dict__.items():
                if key not in ("kind", "line", "col", "show"):
                    stack.append(value)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)


def _base(target: N) -> N:
    while target.kind in ("index", "cellindex", "field", "dynfield"):
        target = target.base
    return target


# The functions whose arguments are dimensions: three of them make an array of three dimensions or more.
_SHAPED = frozenset({"zeros", "ones", "cell", "true", "false", "NaN", "nan", "Inf", "inf", "eye", "repmat", "reshape"})
_VALUE = IRType(id="t_matlab_value", name="matlab_value", kind="unknown")  # any value: the conformance tries several
_NARGOUT = IRType(id="t_matlab_nargout", name="matlab_nargout", kind="primitive")  # given by the caller


def assigned_names(body: list[N]) -> set[str]:
    """The variables a body assigns: targets, loop variables, catch bindings."""
    found: set[str] = set()
    for node in walk(body):
        if node.kind == "assign":
            base = _base(node.target)
            if base.kind == "name":
                found.add(base.id)
        elif node.kind == "multi":
            for target in node.targets:
                if target is not None and _base(target).kind == "name":
                    found.add(_base(target).id)
        elif node.kind == "for":
            found.add(node.var)
        elif node.kind == "try" and node.binding:
            found.add(node.binding)
    return found


def _ans_read(body: list[N]) -> set[str]:
    """ans is a variable when the code reads it: the statements without a target set it."""
    return {"ans"} if any(n.kind == "name" and n.id == "ans" for n in walk(body)) else set()


def deparse(node: N) -> str:
    """The text Octave shows for an anonymous function's body (func2str, display)."""
    kind = node.kind
    if kind == "num":
        return str(node.text)
    if kind == "str":
        return "'" + str(node.value) + "'"
    if kind == "name":
        return str(node.id)
    if kind == "end":
        return "end"
    if kind == "colon":
        return ":"
    if kind == "paren":
        return "(" + deparse(node.value) + ")"
    if kind == "binop":
        op = {"~=": "!="}.get(node.op, node.op)
        return f"{deparse(node.left)} {op} {deparse(node.right)}"
    if kind == "unop":
        return {"~": "!"}.get(node.op, node.op) + deparse(node.operand)
    if kind == "transpose":
        return deparse(node.operand) + str(node.op)
    if kind == "range":
        parts = [node.start] + ([node.step] if node.step is not None else []) + [node.stop]
        return ":".join(deparse(p) for p in parts)
    if kind == "index":
        return f"{deparse(node.base)} ({', '.join(deparse(a) for a in node.args)})"
    if kind == "cellindex":
        return f"{deparse(node.base)} {{{', '.join(deparse(a) for a in node.args)}}}"
    if kind == "field":
        return f"{deparse(node.base)}.{node.name}"
    if kind == "dynfield":
        return f"{deparse(node.base)}.({deparse(node.key)})"
    if kind in ("matrix", "cell"):
        open_, close = ("[", "]") if kind == "matrix" else ("{", "}")
        return open_ + "; ".join(", ".join(deparse(item) for item in row) for row in node.rows) + close
    if kind == "lambda":
        return f"@({', '.join(node.params)}) {deparse(node.body)}"
    if kind == "handle":
        return "@" + str(node.name)
    return "?"


def _t(name: str) -> IRType:
    return IRType(id=f"t_{name}", name=name, kind="named")


_ANY = _t("any")


class Lowerer:
    def __init__(self, path: str, tree: File, comments: list[tuple[int, str]], project: dict[str, FnInfo], counted: bool,
                 program: bool) -> None:
        self.path = path
        self.tree = tree
        self.comments = comments
        self.project = project  # functions of other files: name -> info (the main function of each function file)
        self.counted = counted  # the program recurses: every function counts its frames (Octave's limit)
        self.program = program  # the file runs as a program (a function file then runs its function without arguments)
        self.ids = itertools.count(1)
        self.counter = itertools.count(1)
        self.functions: list[IRFunction] = []
        self.local: dict[str, FnInfo] = {}  # functions of this file
        self.used: dict[str, FnInfo] = {}  # functions of other files used here
        self.scope: Scope = Scope(None, "script", None, set())
        self.end_stack: list[tuple[IRExpression, int, int] | None] = []

    # -- helpers ------------------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | Function | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at.line if at is not None else 1, at.col if at is not None else 1, hint)

    def uid(self, prefix: str) -> str:
        return generate_stable_id(prefix, self.path, str(next(self.ids)))

    def loc(self, node: N | Function | None) -> SourceLocation | None:
        if node is None:
            return None
        start = SourcePosition(max(1, node.line), max(1, node.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "matlab")

    def stmt(self, kind: str, at: N | Function | None, **fields: object) -> IRStatement:
        return IRStatement(id=self.uid("stmt"), kind=kind, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def e(self, kind: str, at: N | Function | None, raw: str = "", **fields: object) -> IRExpression:
        return IRExpression(id=self.uid("expr"), kind=kind, raw=raw, value_type=_ANY, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def lit(self, at: N | Function | None, value: object) -> IRExpression:
        if value is None:
            return self.e("literal", at, "null", literal_type="null")
        if isinstance(value, bool):
            return self.e("literal", at, "true" if value else "false", literal_type="bool")
        if isinstance(value, int):
            return self.e("literal", at, str(value), literal_type="int")
        if isinstance(value, float):
            return self.e("literal", at, repr(value), literal_type="float")
        return self.e("literal", at, str(value), literal_type="string")

    def ident(self, name: str, at: N | Function | None) -> IRExpression:
        return self.e("identifier", at, name)

    def r(self, helper: str, at: N | Function | None, *args: IRExpression) -> IRExpression:
        callee = self.e("identifier", at, helper, operator="r")
        return self.e("call", at, helper, operands=(callee, *args), operator="r")

    def op(self, name: str, at: N | Function | None, *args: IRExpression) -> IRExpression:
        callee = self.e("identifier", at, name, operator="form")
        return self.e("call", at, name, operands=(callee, *args), operator="form")

    def kw(self, name: str, value: IRExpression, at: N | Function | None) -> IRExpression:
        return self.op("kw", at, self.lit(at, name), value)

    def star(self, value: IRExpression, at: N | Function | None) -> IRExpression:
        return self.op("star", at, value)

    def tuple_(self, items: list[IRExpression], at: N | Function | None) -> IRExpression:
        return self.op("tuple", at, *items)

    def list_(self, items: list[IRExpression], at: N | Function | None) -> IRExpression:
        return self.op("list", at, *items)

    def fn_call(self, callee: IRExpression, args: list[IRExpression], at: N | Function | None) -> IRExpression:
        return self.e("call", at, "", operands=(callee, *args), operator="fn")

    def assign_stmt(self, py: str, value: IRExpression, at: N | Function | None) -> IRStatement:
        return self.stmt("assignment", at, target=self.ident(py, at), expression=value)

    def expr_stmt(self, value: IRExpression, at: N | Function | None) -> IRStatement:
        return self.stmt("expression", at, expression=value)

    def temp(self, base: str) -> str:
        taken = set(self.scope.names.values()) | {i.python for i in self.local.values()} | {i.python for i in self.used.values()}
        scope = self.scope.parent
        while scope is not None:
            taken |= set(scope.names.values())
            scope = scope.parent
        return free_name(f"{base}{next(self.counter)}", taken | self.reserved_names())

    def reserved_names(self) -> set[str]:
        return {i.python for i in self.project.values()} | {i.python for i in self.local.values()}

    # -- module -------------------------------------------------------------------------------------
    def lower_module(self) -> IRModule:
        self.collect_functions()
        statements: list[IRStatement] = []
        entry: list[IRStatement] = []
        if self.tree.script is not None:
            statements = self.script(self.tree.script)
        else:
            for fn in self.tree.functions:
                self.functions.append(self.function(self.local[fn.name], fn))
            if self.program:
                entry = self.run_main()  # only when the file runs as a program: other files import its function
        shadowing = self.shadowing()
        if shadowing:
            at = self.tree.script[0] if self.tree.script else self.tree.functions[0]
            statements.insert(0, self.expr_stmt(self.r("_m_shadowing", at, *(self.lit(at, n) for n in shadowing)), at))
        name = posixpath.splitext(posixpath.basename(self.path))[0]
        provenance = ProvenanceMetadata(source_language="matlab", adapter_id="matlab", adapter_version=ADAPTER_VERSION, parser=PARSER_LABEL)
        first_line = self.first_line()
        comments = tuple(text for line, text in self.comments if line < first_line)
        return IRModule(
            id=generate_stable_id("module", self.path), name=name, path=self.path, provenance=provenance, schema_version=CURRENT_IR_VERSION,
            imports=tuple(self.imports()), functions=tuple(self.functions), statements=tuple(statements), comments=comments,
            diagnostics=(), entry_statements=tuple(entry),
        )

    def shadowing(self) -> list[str]:
        """The variables named as a function (of Octave, of the project, of this file): Octave notes it in their index
        errors."""
        names: set[str] = set()
        bodies: list[list[N]] = []
        if self.tree.script is not None:
            bodies.append(self.tree.script)
        for fn in self.tree.functions:
            names |= set(fn.params) | set(fn.outputs)
            bodies.append(fn.body)
        for body in bodies:
            names |= assigned_names(body) | _ans_read(body)
            names |= {p for n in walk(body) if n.kind == "lambda" for p in n.params}
        stem = posixpath.splitext(posixpath.basename(self.path))[0]
        functions = OCTAVE_FUNCTIONS | set(self.project) | set(self.local) | {stem}
        return sorted(names & functions)

    def first_line(self) -> int:
        if self.tree.script:
            return self.tree.script[0].line
        if self.tree.functions:
            return self.tree.functions[0].line
        return 1 << 30

    def imports(self) -> list[IRImport]:
        found = []
        for info in sorted(self.used.values(), key=lambda i: i.path):
            binding = IRImportBinding(info.name, info.python)
            found.append(IRImport(id=generate_stable_id("imp", info.path, self.path), source=info.path, is_relative=True,
                                  import_kind="symbols", bindings=(binding,), symbols=(info.name,), resolved_path=info.path))
        return found

    def collect_functions(self) -> None:
        stem = posixpath.splitext(posixpath.basename(self.path))[0]
        taken = {i.python for i in self.project.values()}
        for index, fn in enumerate(self.tree.functions):
            if fn.name in self.local:
                self.refuse("DUPLICATE_FUNCTION", f"La fonction {fn.name} est définie deux fois dans ce fichier.", fn)
            main = index == 0
            if main and fn.name != stem:
                self.refuse("FUNCTION_NAME", f"La première fonction du fichier s'appelle {fn.name} mais le fichier {stem}.m : MATLAB et "
                            "Octave l'appellent par le nom du fichier.", fn, f"Renommez la fonction ou le fichier en {stem}.")
            if fn.name in _SPECIAL_NAMES or fn.name in BUILTINS:
                if fn.name in _SPECIAL_NAMES:
                    self.refuse("NAME_CLASH", f"{fn.name} ne peut pas être le nom d'une fonction.", fn)
            self.check_params(fn)
            optional = any(n.kind == "name" and n.id == "nargin" for n in walk(fn.body))
            python = python_name(fn.name) if main else free_name(fn.name, taken)
            taken.add(python)
            self.local[fn.name] = FnInfo(fn.name, python, self.path, list(fn.params), list(fn.outputs), "varargin" in fn.params,
                                         "varargout" in fn.outputs, optional, fn, main)

    def check_params(self, fn: Function) -> None:
        seen: set[str] = set()
        for index, p in enumerate(fn.params):
            if p in seen:
                self.refuse("NAME_CLASH", f"Le paramètre {p} apparaît deux fois.", fn)
            if p == "varargin" and index != len(fn.params) - 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "varargin doit être le dernier paramètre.", fn)
            if p in ("nargin", "nargout", "varargout", "ans"):
                self.refuse("NAME_CLASH", f"{p} ne peut pas être un paramètre.", fn)
            seen.add(p)
        for index, o in enumerate(fn.outputs):
            if o == "varargout" and index != len(fn.outputs) - 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "varargout doit être la dernière sortie.", fn)
            if o in ("nargin", "nargout", "varargin", "ans"):
                self.refuse("NAME_CLASH", f"{o} ne peut pas être une sortie.", fn)
            if fn.outputs.count(o) > 1:
                self.refuse("NAME_CLASH", f"La sortie {o} apparaît deux fois.", fn)

    def run_main(self) -> list[IRStatement]:
        """A function file run as a program: Octave calls its function without arguments."""
        info = self.local[self.tree.functions[0].name]
        at = self.tree.functions[0]
        if info.fixed and not info.optional:
            missing = info.fixed[0]
            return [self.expr_stmt(self.r("_m_value", at, self.ident("_M_UNDEF", at), self.lit(at, missing)), at)]
        call = self.fn_call(self.ident(info.python, at), [self.kw("nargout", self.lit(at, 0), at)], at)
        if self.counted:
            call = self.r("_m_run_main", at, self.ident(info.python, at))
        return [self.expr_stmt(call, at)]

    # -- scopes ---------------------------------------------------------------------------------------
    def script(self, body: list[N]) -> list[IRStatement]:
        self.check_clear(body)
        variables = assigned_names(body) | _ans_read(body)
        if any(n.kind == "name" and n.id in ("nargin", "nargout", "varargin", "varargout") for n in walk(body)):
            node = next(n for n in walk(body) if n.kind == "name" and n.id in ("nargin", "nargout", "varargin", "varargout"))
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{node.id} n'a de sens que dans une fonction.", node)
        self.scope = Scope(None, "script", None, variables)
        self.bind_all(variables)
        body_ir = self.block(body)
        prologue = [self.assign_stmt(self.scope.names[v], self.ident("_M_UNDEF", None), None) for v in sorted(self.scope.undefined)]
        return prologue + body_ir

    def check_clear(self, body: list[N]) -> None:
        """clear, clc, close all at the start of a script: no effect on a fresh run (refused elsewhere)."""
        for index, node in enumerate(body):
            if node.kind == "expr" and node.value.kind == "name" and node.value.id in ("clear", "clc"):
                if node.value.id == "clear" and any(n.kind in ("assign", "multi", "for") for n in body[:index]):
                    self.refuse("UNSUPPORTED_CONSTRUCT", "clear au milieu d'un script : non pris en charge.", node)

    def bind_all(self, variables: set[str]) -> None:
        taken = self.reserved_names() | {i.python for i in self.used.values()}
        for name in sorted(variables):
            if name in ("nargin", "nargout"):
                continue
            py = free_name(name, taken)
            taken.add(py)
            self.scope.names[name] = py

    def function(self, info: FnInfo, fn: Function) -> IRFunction:
        outer = self.scope
        variables = assigned_names(fn.body) | set(fn.params) | set(fn.outputs) | _ans_read(fn.body)
        for name in ("nargin", "nargout"):
            if name in assigned_names(fn.body):
                node = next(n for n in walk(fn.body) if n.kind in ("assign", "multi", "for"))
                self.refuse("NAME_CLASH", f"{name} ne peut pas être affecté.", node)
        scope = Scope(None, "function", info, variables)
        self.scope = scope
        try:
            self.bind_all(variables)
            params: list[IRParameter] = []
            for p in fn.params:
                py = scope.names[p]
                if p == "varargin":
                    params.append(IRParameter(id=self.uid("param"), name=py, is_variadic=True, location=self.loc(fn)))
                else:
                    default = self.lit(fn, None) if info.optional else None
                    params.append(IRParameter(id=self.uid("param"), name=py, type_ref=_VALUE, default_value=default, location=self.loc(fn)))
                    if not info.optional:
                        scope.assigned.add(p)
            params.append(IRParameter(id=self.uid("param"), name="nargout", type_ref=_NARGOUT, default_value=self.lit(fn, 1), location=self.loc(fn)))
            prologue: list[IRStatement] = []
            if info.optional:
                fixed = [self.ident(scope.names[p], fn) for p in info.fixed]
                if info.varargin:
                    fixed.append(self.star(self.ident(scope.names["varargin"], fn), fn))
                prologue.append(self.assign_stmt("nargin", self.r("_m_nargin", fn, *fixed), fn))
            if info.varargin:
                py = scope.names["varargin"]
                prologue.append(self.assign_stmt(py, self.r("_m_varargin", fn, self.ident(py, fn)), fn))
                scope.assigned.add("varargin")
            body = self.block(fn.body)
            if not body or body[-1].kind != "return":
                body.append(self.return_stmt(fn))
            for output in fn.outputs:
                if output not in fn.params:
                    scope.undefined.add(output)
            starts = [self.assign_stmt(scope.names[v], self.ident("_M_UNDEF", fn), fn) for v in sorted(scope.undefined) if v not in fn.params]
            body = prologue + starts + body
        finally:
            self.scope = outer
        decorated = _t("_m_frame") if self.counted else None
        return IRFunction(id=self.uid("fn"), name=info.python, parameters=tuple(params), body=tuple(body), exported=info.main,
                          return_type=decorated, location=self.loc(fn))

    def return_stmt(self, at: N | Function) -> IRStatement:
        info = self.scope.info
        assert info is not None
        values: list[IRExpression] = [self.lit(at, info.name), self.ident("nargout", at)]
        for output in info.fixed_outputs:
            values.append(self.ident(self.scope.names[output], at))
        if info.varargout:
            values.append(self.star(self.r("_m_varargout", at, self.ident(self.scope.names["varargout"], at)), at))
        return self.stmt("return", at, return_stmt=IRReturn(id=self.uid("ret"), value=self.r("_m_outs", at, *values)))

    # -- statements -----------------------------------------------------------------------------------
    def block(self, body: list[N]) -> list[IRStatement]:
        out: list[IRStatement] = []
        for node in body:
            out.extend(self.statement(node))
        return out

    def statement(self, node: N) -> list[IRStatement]:
        kind = node.kind
        if kind == "expr":
            return self.expression_statement(node)
        if kind == "assign":
            return self.assignment(node)
        if kind == "multi":
            return self.multi_assignment(node)
        if kind == "if":
            return self.if_statement(node)
        if kind == "for":
            return self.for_statement(node)
        if kind == "while":
            return self.while_statement(node)
        if kind == "switch":
            return self.switch_statement(node)
        if kind == "try":
            return self.try_statement(node)
        if kind in ("break", "continue"):
            if self.scope.loops == 0:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} hors d'une boucle.", node)
            return [self.stmt(kind, node)]
        if kind == "return":
            if self.scope.kind == "script":
                return [self.expr_stmt(self.r("_m_script_return", node), node)]
            return [self.return_stmt(node)]
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction non prise en charge : {kind}.", node)

    def expression_statement(self, node: N) -> list[IRStatement]:
        value = node.value
        show = bool(getattr(node, "show", True))
        if value.kind == "name" and value.id in ("clc", "clear") and value.id not in self.scope.variables:
            return []  # checked by check_clear: nothing to do on a fresh run
        if value.kind == "name" and value.id in self.scope.variables:
            read = self.read_variable(value)
            if show:
                return [self.expr_stmt(self.r("_m_show", node, self.lit(node, value.id), read), node)]
            if read.kind == "identifier":
                return []
            return [self.expr_stmt(read, node)]
        call = self.call_of(value, 0)
        if call is not None:
            if call.kind == "call" and call.operator == "r" and self.effect_helper(call.raw):
                return [self.expr_stmt(call, node)]  # disp, fprintf, error…: no value to show
            return self.ans_statement(call, show, node, may_be_none=True)
        return self.ans_statement(self.value(value), show, node, may_be_none=False)

    @staticmethod
    def effect_helper(helper: str) -> bool:
        return any(spec.helper == helper and spec.effect for spec in BUILTINS.values())

    def ans_statement(self, value: IRExpression, show: bool, at: N, may_be_none: bool) -> list[IRStatement]:
        """A statement whose value becomes ans (and is shown without a semicolon); a call may give none."""
        if "ans" in self.scope.variables:
            py = self.scope.names["ans"]
            if may_be_none:
                self.scope.undefined.add("ans")
                return [self.assign_stmt(py, self.r("_m_ans", at, value, self.ident(py, at), self.lit(at, show)), at)]
            self.scope.assigned.add("ans")
            out = [self.assign_stmt(py, value, at)]
            if show:
                out.append(self.expr_stmt(self.r("_m_show", at, self.lit(at, "ans"), self.ident(py, at)), at))
            return out
        if show:
            return [self.expr_stmt(self.r("_m_show", at, self.lit(at, "ans"), value), at)]
        return [self.expr_stmt(value, at)]

    def show_stmt(self, name: str, at: N) -> IRStatement:
        return self.expr_stmt(self.r("_m_show", at, self.lit(at, name), self.ident(self.scope.names[name], at)), at)

    def assignment(self, node: N) -> list[IRStatement]:
        target = node.target
        base = _base(target)
        if base.kind != "name":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Cible d'affectation non prise en charge.", target)
        self.check_target_name(base)
        name = base.id
        py = self.scope.names[name]
        show = bool(getattr(node, "show", True))
        if target.kind == "name":
            value = self.value(node.value)
            self.scope.assigned.add(name)
            out = [self.assign_stmt(py, value, node)]
        else:
            deleting = node.value.kind == "matrix" and not node.value.rows and target.kind == "index"
            value = self.ident("_M_DELETE", node) if deleting else self.value(node.value)
            out = [self.assign_stmt(py, self.set_path(target, value, node), node)]
            self.scope.assigned.add(name)
        if show:
            out.append(self.show_stmt(name, node))
        return out

    def check_target_name(self, base: N) -> None:
        if base.id in ("nargin", "nargout"):
            self.refuse("NAME_CLASH", f"{base.id} ne peut pas être affecté.", base)
        if self.scope.kind == "lambda":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation dans une fonction anonyme.", base)

    def set_path(self, target: N, value: IRExpression, at: N) -> IRExpression:
        """x(i).a{j} = value: the new value of x, built by _m_setp along the path."""
        chain: list[N] = []
        node = target
        while node.kind in ("index", "cellindex", "field", "dynfield"):
            chain.append(node)
            node = node.base
        chain.reverse()
        name = node.id
        py = self.scope.names[name]
        if name not in self.scope.assigned:
            self.scope.undefined.add(name)
        base_ir = self.ident(py, node)
        steps: list[IRExpression] = []
        prefix: list[IRExpression] = []
        for step in chain:
            if step.kind == "field":
                item = self.tuple_([self.lit(step, "."), self.lit(step, step.name)], step)
            elif step.kind == "dynfield":
                key = self.r("_m_dynkey", step, self.value(step.key))
                item = self.tuple_([self.lit(step, "."), key], step)
            else:
                current = base_ir if not prefix else self.r("_m_getp", step, base_ir, self.list_(list(prefix), step))
                args = self.index_args(step.args, current, step)
                item = self.tuple_([self.lit(step, "()" if step.kind == "index" else "{}"), self.tuple_(args, step)], step)
            steps.append(item)
            prefix.append(item)
        return self.r("_m_setp", at, base_ir, self.lit(at, name), self.list_(steps, at), value)

    def multi_assignment(self, node: N) -> list[IRStatement]:
        targets = node.targets
        count = len(targets)
        show = bool(getattr(node, "show", True))
        value = node.value
        if value.kind == "cellindex" and self.is_variable(_base(value)):
            source = self.r("_m_csl_values", node, self.cs_list(value), self.lit(node, count))
        else:
            call = self.call_of(value, count)
            if call is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation multiple [a, b] = … : la valeur doit être un appel de fonction ou c{…}.",
                            value)
            source = call
        temp = self.temp("sorties")
        out = [self.assign_stmt(temp, source, node)]
        for k, target in enumerate(targets):
            if target is None:
                continue
            base = _base(target)
            if base.kind != "name":
                self.refuse("UNSUPPORTED_CONSTRUCT", "Cible d'affectation non prise en charge.", target)
            self.check_target_name(base)
            item = self.r("_m_nth", target, self.ident(temp, node), self.lit(target, k), self.lit(target, count))
            name = base.id
            py = self.scope.names[name]
            if target.kind == "name":
                out.append(self.assign_stmt(py, item, target))
            else:
                out.append(self.assign_stmt(py, self.set_path(target, item, target), target))
            self.scope.assigned.add(name)
            if show:
                out.append(self.show_stmt(name, target))
        return out

    def if_statement(self, node: N) -> list[IRStatement]:
        before = set(self.scope.assigned)
        results: list[set[str]] = []
        branches: list[tuple[IRExpression, list[IRStatement]]] = []
        for cond, body in node.branches:
            self.scope.assigned = set(before)
            test = self.condition(cond)
            entered = set(self.scope.assigned)
            stmts = self.block(body)
            results.append(set(self.scope.assigned))
            branches.append((test, stmts))
            before = entered  # the next test runs after this one
        self.scope.assigned = set(before)
        otherwise = self.block(node.otherwise) if node.otherwise is not None else []
        results.append(set(self.scope.assigned))
        self.scope.assigned = set.intersection(*results)
        alternate: list[IRStatement] = otherwise
        for test, stmts in reversed(branches):
            cond = IRCondition(id=self.uid("cond"), test=test, consequent=tuple(stmts), alternate=tuple(alternate), location=self.loc(node))
            alternate = [self.stmt("condition", node, condition_stmt=cond)]
        return alternate

    def condition(self, cond: N) -> IRExpression:
        """The test of if and while: a Python bool (&& and || already give one)."""
        if cond.kind == "binop" and cond.op in ("&&", "||"):
            return self.value(cond)
        return self.r("_m_true", cond, self.value(cond))

    def for_statement(self, node: N) -> list[IRStatement]:
        var = node.var
        self.check_target_name(N("name", node, id=var))
        py = self.scope.names[var]
        iterable = self.value(node.iterable)
        out: list[IRStatement] = []
        # the loop variable is read after the loop (outside every loop over it, whose own binding comes first)
        inside = {id(n) for loop in walk(self.scope_body()) if loop.kind == "for" and loop.var == var for n in walk(loop.body)}
        read_elsewhere = any(n.kind == "name" and n.id == var and id(n) not in inside for n in walk(self.scope_body()))
        if read_elsewhere:
            items = self.temp("valeurs")
            out.append(self.assign_stmt(items, iterable, node))
            iterable = self.ident(items, node)
            empty = IRCondition(id=self.uid("cond"), test=self.r("_m_isempty", node, iterable),
                                consequent=(self.assign_stmt(py, iterable, node),), location=self.loc(node))
            out.append(self.stmt("condition", node, condition_stmt=empty))
        before = set(self.scope.assigned)
        self.scope.assigned.add(var)
        self.scope.loops += 1
        try:
            body = self.block(node.body)
        finally:
            self.scope.loops -= 1
            self.scope.assigned = before
        if read_elsewhere:
            self.scope.assigned.add(var)
        loop = IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=self.r("_m_iter", node, iterable), binding_name=py,
                      body=tuple(body), location=self.loc(node))
        return out + [self.stmt("loop", node, loop_stmt=loop)]

    def scope_body(self) -> object:
        info = self.scope.info
        if info is not None and info.node is not None:
            return info.node.body
        return self.tree.script or []

    def while_statement(self, node: N) -> list[IRStatement]:
        before = set(self.scope.assigned)
        test = self.condition(node.cond)
        self.scope.loops += 1
        try:
            body = self.block(node.body)
        finally:
            self.scope.loops -= 1
            self.scope.assigned = before
        loop = IRLoop(id=self.uid("loop"), loop_kind="while", condition=test, body=tuple(body), location=self.loc(node))
        return [self.stmt("loop", node, loop_stmt=loop)]

    def switch_statement(self, node: N) -> list[IRStatement]:
        subject = self.temp("valeur")
        out = [self.assign_stmt(subject, self.value(node.subject), node)]
        before = set(self.scope.assigned)
        results: list[set[str]] = []
        branches: list[tuple[IRExpression, list[IRStatement]]] = []
        for value, body in node.cases:
            self.scope.assigned = set(before)
            test = self.r("_m_switch", value, self.ident(subject, node), self.value(value))
            stmts = self.block(body)
            results.append(set(self.scope.assigned))
            branches.append((test, stmts))
        self.scope.assigned = set(before)
        otherwise = self.block(node.otherwise) if node.otherwise is not None else []
        results.append(set(self.scope.assigned))
        self.scope.assigned = set.intersection(*results)
        alternate: list[IRStatement] = otherwise
        for test, stmts in reversed(branches):
            cond = IRCondition(id=self.uid("cond"), test=test, consequent=tuple(stmts), alternate=tuple(alternate), location=self.loc(node))
            alternate = [self.stmt("condition", node, condition_stmt=cond)]
        return out + alternate

    def try_statement(self, node: N) -> list[IRStatement]:
        before = set(self.scope.assigned)
        body = self.block(node.body)
        self.scope.assigned = set(before)
        raw = self.temp("erreur")
        handler: list[IRStatement] = []
        if node.binding:
            self.check_target_name(N("name", node, id=node.binding))
            handler.append(self.assign_stmt(self.scope.names[node.binding], self.r("_m_caught", node, self.ident(raw, node)), node))
            self.scope.assigned.add(node.binding)
        handler += self.block(node.handler)
        self.scope.assigned = before
        clause = self.stmt("exception", node, exception_stmt=IRException(
            id=self.uid("exc"), action="try_catch", error_type=IRType(id="t__MError", name="union", kind="union", type_args=(_t("_MError"),)),
            binding_name=raw, catch_body=tuple(handler), location=self.loc(node)))
        return [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="try_catch", try_body=tuple(body),
                                                                       catch_body=(clause,), location=self.loc(node)))]

    # -- names --------------------------------------------------------------------------------------
    def is_variable(self, node: N) -> bool:
        if node.kind != "name":
            return False
        scope: Scope | None = self.scope
        while scope is not None:
            if node.id in scope.variables:
                return True
            if scope.kind != "lambda":
                return False
            scope = scope.parent
        return False

    def read_variable(self, node: N) -> IRExpression:
        """A variable read: checked at run time when it may not be assigned yet (Octave: « 'x' undefined »)."""
        name = node.id
        scope = self.scope
        if scope.kind == "lambda" and name not in scope.variables:
            return self.capture(name, node)
        py = scope.names[name]
        ident = self.ident(py, node)
        if name in scope.assigned:
            return ident
        scope.undefined.add(name)
        info = scope.info
        where = (self.lit(node, node.line), self.lit(node, node.col))  # Octave: « 'x' undefined near line 3, column 7 »
        if info is not None and name in info.params:
            return self.r("_m_arg", node, ident, self.lit(node, name), *where)
        return self.r("_m_value", node, ident, self.lit(node, name), *where)

    def capture(self, name: str, node: N) -> IRExpression:
        """A variable of the enclosing code an anonymous function uses: its value when the handle is made."""
        scope = self.scope
        if name not in scope.captures:
            outer_scope = scope.parent
            assert outer_scope is not None
            saved = self.scope
            self.scope = outer_scope
            try:
                if outer_scope.kind == "lambda" and name not in outer_scope.variables:
                    self.capture(name, node)
                    py_outer = outer_scope.captures[name]
                else:
                    py_outer = outer_scope.names[name]
                    if name not in outer_scope.assigned:
                        outer_scope.undefined.add(name)
            finally:
                self.scope = saved
            scope.captures[name] = py_outer
        py = scope.captures[name]
        outer = scope.parent
        assert outer is not None
        defined = (outer.kind == "lambda" and name not in outer.variables) or name in outer.assigned
        if defined:
            return self.ident(py, node)
        return self.r("_m_value", node, self.ident(py, node), self.lit(node, name), self.lit(node, node.line), self.lit(node, node.col))

    def function_named(self, name: str) -> tuple[str, FnInfo | Builtin] | None:
        """The function a name calls: of this file, of the project, of MATLAB."""
        if name in self.local:
            return "local", self.local[name]
        if name in self.project:
            info = self.project[name]
            self.used[name] = info
            return "project", info
        if name in BUILTINS:
            return "builtin", BUILTINS[name]
        return None

    def unknown(self, node: N, name: str) -> NoReturn:
        if name in REFUSED:
            self.refuse("UNSUPPORTED_FUNCTION", REFUSED[name], node)
        if name in ("nargin", "nargout", "varargin", "varargout"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} n'a de sens que dans une fonction.", node)
        self.refuse("UNKNOWN_NAME", f"« {name} » n'est ni une variable assignée ici, ni une fonction du projet, ni une fonction de MATLAB "
                    "prise en charge.", node, "Les fonctions d'un autre fichier doivent être dans un fichier du projet nommé comme elles.")

    # -- expressions --------------------------------------------------------------------------------
    def value(self, node: N) -> IRExpression:
        kind = node.kind
        if kind == "num":
            number = float(node.value)
            if number != number or number in (float("inf"), float("-inf")):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Nombre trop grand pour un double : écrivez Inf.", node)
            return self.lit(node, number)
        if kind == "str":
            text = str(node.value)
            if any(ord(ch) > 127 for ch in text):
                self.refuse("NON_ASCII_TEXT", "Texte non ASCII : Octave compte les octets d'un caractère accentué, Python les caractères ; "
                            "les longueurs et les indices différeraient.", node, "Écrivez le texte sans accents.")
            return self.lit(node, text)
        if kind == "name":
            return self.name_value(node)
        if kind == "paren":
            return self.value(node.value)
        if kind == "binop":
            return self.binary(node)
        if kind == "unop":
            return self.r(_UNARY[node.op], node, self.value(node.operand))
        if kind == "transpose":
            if node.op == "'":  # x' and x.' are the same for real values; only Octave's message differs
                return self.r("_m_transpose", node, self.value(node.operand), self.kw("op", self.lit(node, "'"), node))
            return self.r("_m_transpose", node, self.value(node.operand))
        if kind == "range":
            step = self.value(node.step) if node.step is not None else self.lit(node, None)
            return self.r("_m_range", node, self.value(node.start), step, self.value(node.stop))
        if kind == "matrix":
            return self.matrix(node)
        if kind == "cell":
            rows = [self.list_(self.items(row), node) for row in node.rows]
            return self.r("_m_cellarray", node, self.list_(rows, node))
        if kind == "lambda":
            return self.lambda_(node)
        if kind == "handle":
            return self.handle(node)
        if kind == "end":
            return self.end_value(node)
        if kind == "colon":
            self.refuse("UNSUPPORTED_CONSTRUCT", "« : » seul n'est permis que comme indice.", node)
        if kind in ("index", "cellindex", "field", "dynfield"):
            call = self.call_of(node, 1)
            if call is not None:
                return call
            return self.postfix(node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression non prise en charge : {kind}.", node)

    def name_value(self, node: N) -> IRExpression:
        name = node.id
        if self.is_variable(node):
            return self.read_variable(node)
        if name == "nargin" and self.scope.info is not None and self.scope.kind == "function":
            if not self.scope.info.optional:
                return self.lit(node, float(len(self.scope.info.fixed)))
            return self.ident("nargin", node)
        if name == "nargout" and self.scope.info is not None and self.scope.kind == "function":
            return self.fn_call(self.ident("float", node), [self.ident("nargout", node)], node)
        if name == "end":
            return self.end_value(node)
        call = self.call_of(node, 1)
        if call is None:
            self.unknown(node, name)
        return call

    def binary(self, node: N) -> IRExpression:
        if node.op in ("&&", "||"):
            word = "and" if node.op == "&&" else "or"
            left = self.short_operand(node.left, node.op)
            before = set(self.scope.assigned)
            right = self.short_operand(node.right, node.op)
            self.scope.assigned = before
            return self.e("binary", node, word, operands=(left, right), operator=word)
        return self.r(_BINARY[node.op], node, self.value(node.left), self.value(node.right))

    def short_operand(self, node: N, op: str) -> IRExpression:
        if node.kind == "binop" and node.op in ("&&", "||"):
            return self.value(node)
        return self.r("_m_sc", node, self.value(node), self.lit(node, op))

    def items(self, row: list[N]) -> list[IRExpression]:
        """The items of a row of [ ] or { }: c{…} spreads its values."""
        out = []
        for item in row:
            if item.kind == "cellindex" and self.is_variable(_base(item)):
                out.append(self.star(self.cs_list(item), item))
            else:
                out.append(self.value(item))
        return out

    def matrix(self, node: N) -> IRExpression:
        if not node.rows:
            return self.r("_m_empty", node)
        rows = [self.list_(self.items(row), node) for row in node.rows]
        return self.r("_m_cat", node, self.list_(rows, node))

    def end_value(self, node: N) -> IRExpression:
        if not self.end_stack or self.end_stack[-1] is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", "« end » hors d'un indice de variable.", node)
        context = self.end_stack[-1]
        assert context is not None
        base, pos, count = context
        return self.r("_m_end", node, base, self.lit(node, pos), self.lit(node, count))

    def index_args(self, args: list[N], base: IRExpression | None, at: N) -> list[IRExpression]:
        """The subscripts of an index: `:` is _M_COLON, `end` the size of that dimension of `base`, c{:} spreads."""
        out: list[IRExpression] = []
        count = len(args)
        for pos, arg in enumerate(args):
            if arg.kind == "colon":
                out.append(self.ident("_M_COLON", arg))
                continue
            if arg.kind == "cellindex" and self.is_variable(_base(arg)):
                out.append(self.star(self.cs_list(arg), arg))
                continue
            self.end_stack.append((base, pos, count) if base is not None else None)
            try:
                out.append(self.value(arg))
            finally:
                self.end_stack.pop()
        return out

    def call_args(self, args: list[N]) -> list[IRExpression]:
        """The arguments of a function call: `end` is not allowed, c{:} spreads."""
        out: list[IRExpression] = []
        for arg in args:
            if arg.kind == "colon":
                out.append(self.lit(arg, ":"))
                continue
            if arg.kind == "cellindex" and self.is_variable(_base(arg)):
                out.append(self.star(self.cs_list(arg), arg))
                continue
            self.end_stack.append(None)
            try:
                out.append(self.value(arg))
            finally:
                self.end_stack.pop()
        return out

    def cs_list(self, node: N) -> IRExpression:
        """c{…}: the list of its values (a cs-list)."""
        base_ir = self.value(node.base) if node.base.kind != "name" else self.read_variable(node.base)
        root = _base(node.base)
        name = root.id if root.kind == "name" and self.is_variable(root) else None
        args = self.index_args(node.args, base_ir, node)
        return self.r("_m_csl", node, base_ir, self.lit(node, name), *args)

    def postfix(self, node: N) -> IRExpression:
        """x(…), x{…}, x.f, x.(k) on a value (a variable, or what a call gave)."""
        kind = node.kind
        base = node.base
        base_ir = self.value(base)
        root = _base(base)  # Octave names the variable an index chain starts from: s.a(5) is « s(5): out of bound … »
        name = root.id if root.kind == "name" and self.is_variable(root) else None
        if kind == "field":
            return self.r("_m_field", node, base_ir, self.lit(node, node.name))
        if kind == "dynfield":
            return self.r("_m_field", node, base_ir, self.r("_m_dynkey", node, self.value(node.key)))
        args = self.index_args(node.args, base_ir, node)
        if kind == "index":
            return self.r("_m_paren", node, base_ir, self.lit(node, name), *args)
        return self.r("_m_brace", node, base_ir, self.lit(node, name), *args)

    def call_of(self, node: N, nargout: int) -> IRExpression | None:
        """The call `node` makes, asked for `nargout` values (0: a statement), or None when it is not a call: a function
        named with or without arguments, or a variable holding a function handle called with ( )."""
        if node.kind == "name" and not self.is_variable(node):
            if node.id in ("nargin", "nargout", "end"):
                return None
            target = self.function_named(node.id)
            if target is None:
                self.unknown(node, node.id)
            return self.make_call(node.id, target, [], node, nargout)
        if node.kind == "index" and node.base.kind == "name" and not self.is_variable(node.base):
            name = node.base.id
            if name in ("nargin", "nargout"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{name}(…) n'est pas pris en charge.", node)
            target = self.function_named(name)
            if target is None:
                self.unknown(node.base, name)
            if name == "feval" and node.args and node.args[0].kind == "str":
                inner = str(node.args[0].value)
                found = self.function_named(inner)
                if found is None:
                    self.unknown(node.args[0], inner)
                return self.make_call(inner, found, self.call_args(node.args[1:]), node, nargout)
            return self.make_call(name, target, self.call_args(node.args), node, nargout)
        if node.kind == "index" and nargout != 1 and self.is_variable(_base(node)):
            # h(…) with h holding a function handle: the outputs asked for go to the function
            value = self.postfix(node)
            if value.kind == "call" and value.raw == "_m_paren":
                return self.e("call", node, "_m_paren", operands=(*value.operands, self.kw("nargout", self.lit(node, nargout), node)),
                              operator="r")
            return value
        return None

    def make_call(self, name: str, target: tuple[str, FnInfo | Builtin], args: list[IRExpression], node: N, nargout: int) -> IRExpression:
        where, spec = target
        starred = any(a.kind == "call" and a.operator == "form" and a.raw == "star" for a in args)
        if isinstance(spec, Builtin):
            if not starred and (len(args) < spec.low or (spec.high >= 0 and len(args) > spec.high)):
                return self.r("_m_call_error", node, self.lit(node, f"Invalid call to {name}"), *args)
            if nargout > max(spec.outs, 1):
                return self.r("_m_call_error", node, self.lit(node, f"{name}: function called with too many outputs"), *args)
            self.check_builtin(name, node)
            extra: list[IRExpression] = []
            if spec.effect and nargout >= 1:
                extra = [self.kw("nargout", self.lit(node, nargout), node)]
            elif not spec.effect and nargout > 1:
                extra = [self.kw("nargout", self.lit(node, nargout), node)]
            if name == "assert" and node.kind == "index" and node.args:  # its message shows the condition as Octave prints it
                extra.append(self.kw("text", self.lit(node, "(" + deparse(node.args[0]) + ")"), node))
            return self.r(spec.helper, node, *args, *extra)
        info = spec
        if not starred and not info.varargin and len(args) > len(info.fixed):
            return self.r("_m_call_error", node, self.lit(node, f"{name}: function called with too many inputs"), *args)
        if not starred and len(args) < len(info.fixed) and not info.optional:
            self.refuse("ARITY", f"{name} attend {len(info.fixed)} argument(s), l'appel en donne {len(args)} et la fonction ne teste pas "
                        "nargin.", node, "Passez tous les arguments, ou testez nargin dans la fonction.")
        if nargout > max(len(info.outputs), 0) and not info.varargout:
            return self.r("_m_call_error", node, self.lit(node, f"{name}: function called with too many outputs"), *args)
        callee = self.ident(info.python, node)
        extra = [] if nargout == 1 else [self.kw("nargout", self.lit(node, nargout), node)]
        return self.fn_call(callee, [*args, *extra], node)

    def check_builtin(self, name: str, node: N) -> None:
        dims = len(node.args) - (name in ("repmat", "reshape")) if node.kind == "index" else 0  # repmat(A, m, n): A, then dims
        if name in _SHAPED and dims > 2 and not any(a.kind == "str" for a in node.args):
            self.refuse("UNSUPPORTED_FUNCTION", f"{name} avec trois dimensions ou plus : seules les matrices à deux dimensions "
                        "sont prises en charge.", node)
        if name in ("cellfun", "arrayfun") and node.kind == "index" and node.args and node.args[0].kind == "str":
            text = str(node.args[0].value)
            if name == "arrayfun" or text not in ("isempty", "length", "numel", "ndims", "isreal", "islogical", "isnumeric", "isclass"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{name}('{text}', …) : passez une poignée, @{text}.", node)

    def handle(self, node: N) -> IRExpression:
        name = str(node.name)
        target = self.function_named(name)
        if target is None:
            self.unknown(node, name)
        where, spec = target
        if isinstance(spec, Builtin):
            return self.r("_m_handle", node, self.ident(spec.helper, node), self.lit(node, name), self.lit(node, spec.low),
                          self.lit(node, spec.high))
        low = 0 if spec.optional else len(spec.fixed)
        high = -1 if spec.varargin else len(spec.fixed)
        return self.r("_m_handle", node, self.ident(spec.python, node), self.lit(node, name), self.lit(node, low), self.lit(node, high))

    def lambda_(self, node: N) -> IRExpression:
        """@(x) body: a Python lambda; the variables it uses from outside are bound now, as Python defaults."""
        params = list(node.params)
        if len(set(params)) != len(params):
            self.refuse("NAME_CLASH", "Deux paramètres de la fonction anonyme ont le même nom.", node)
        for p in params:
            if p in ("nargin", "nargout", "varargin", "varargout", "end"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{p} comme paramètre d'une fonction anonyme : non pris en charge.", node)
        outer = self.scope
        scope = Scope(outer, "lambda", outer.info, set(params))
        taken = set(outer.names.values()) | self.reserved_names()
        parent = outer.parent
        while parent is not None:
            taken |= set(parent.names.values())
            parent = parent.parent
        for p in params:
            py = free_name(p, set())
            scope.names[p] = py
            scope.assigned.add(p)
        saved_end = self.end_stack
        self.end_stack = []
        self.scope = scope
        try:
            if any(n.kind == "name" and n.id in ("nargin", "nargout") and not self.is_variable(n) for n in walk(node.body)):
                self.refuse("UNSUPPORTED_CONSTRUCT", "nargin et nargout dans une fonction anonyme : non pris en charge.", node)
            call = self.call_of(node.body, 1)
            if call is not None and self.tail_call(node.body):
                body = self.with_nargout(call, node)
            elif node.body.kind == "index" and self.is_variable(_base(node.body)) and node.body.base.kind == "name":
                body = self.with_nargout(self.postfix(node.body), node)  # h(…) with h a handle: the outputs go to it
            else:
                body = self.r("_m_anon_value", node, self.value(node.body), self.ident("nargout", node))
        finally:
            self.scope = outer
            self.end_stack = saved_end
        lam_params: list[IRExpression] = [self.e("identifier", node, scope.names[p]) for p in params]
        lam_params.append(self.op("default", node, self.e("identifier", node, "nargout"), self.lit(node, 1)))
        for name, py in sorted(scope.captures.items()):
            lam_params.append(self.op("default", node, self.e("identifier", node, py), self.ident(py, node)))
        lam = self.op("lambda", node, *lam_params, body, self.lit(node, len(lam_params)))
        return self.r("_m_anon", node, self.lit(node, deparse(node)), self.lit(node, len(params)), lam)

    def tail_call(self, body: N) -> bool:
        """The body of an anonymous function is one call: the outputs asked for go to it."""
        return body.kind in ("index", "name") and (body.kind == "index" or not self.is_variable(body))

    def with_nargout(self, call: IRExpression, at: N) -> IRExpression:
        nargout = self.kw("nargout", self.ident("nargout", at), at)
        operands = [o for o in call.operands if not (o.kind == "call" and o.operator == "form" and o.raw == "kw")]
        if call.operator == "r" and call.raw == "_m_call_error":
            return call
        return self.e("call", at, call.raw, operands=(*operands, nargout), operator=call.operator)


__all__ = ["ADAPTER_VERSION", "MAX_FRAMES", "PARSER_LABEL", "FnInfo", "Lowerer", "Refused", "assigned_names", "deparse", "walk"]
