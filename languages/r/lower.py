"""Checks the tree of an R file and lowers it to the IR, R's rules made explicit as calls to rrt.py (languages/python).

Every value of R is a vector: an operator, an index or a function of R becomes a call to the helper of rrt.py that
reproduces it (operator "r" of the IR, the helper's name in `raw`). What the Python program cannot do as R does is
refused here, with its reason: the translation is never partial.
"""

from __future__ import annotations

import itertools
import posixpath
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, SourceLocation, SourcePosition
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

from .builtins import BASE_PACKAGES, BUILTINS, CONSTANTS, OPERATORS, REFUSED, Builtin
from .names import free_name, python_argument_name, python_function_name
from .parser import Arg, N

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-r (sous-ensemble de R 4.5)"

_BINARY = {
    "+": "_r_add", "-": "_r_subtract", "*": "_r_mul", "/": "_r_div", "^": "_r_pow", "%%": "_r_mod", "%/%": "_r_idiv",
    "==": "_r_eq", "!=": "_r_ne", "<": "_r_lt", ">": "_r_gt", "<=": "_r_le", ">=": "_r_ge", "&": "_r_and_v", "|": "_r_or_v",
    "%in%": "_r_in", ":": "_r_colon",
}
_EFFECTS = frozenset({"cat", "print", "message", "warning", "stop", "writeLines", "quit", "q", "stopifnot"})
_SPECIAL = frozenset({"return", "tryCatch", "try", "switch", "suppressWarnings", "stopifnot", "invisible", "library", "require",
                      "source", "function", "requireNamespace", "suppressMessages", "suppressPackageStartupMessages"})
_REPLACEMENTS = {"names": "_r_set_names"}
class Refused(Exception):
    def __init__(self, code: str, message: str, line: int, col: int, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col, self.hint = code, message, line, col, hint


@dataclass
class FnInfo:
    """A function of the program, known where it is called: its parameters, whether it writes or stops the program,
    whether its value is printed at the top level."""

    name: str
    python: str
    path: str
    params: list[str]
    defaults: dict[str, N | None]
    node: N
    effectful: bool = False
    visibility: str = "visible"  # visible | invisible | mixed
    forced_first: set[str] = field(default_factory=set)  # parameters the first statement uses in any case
    returns_function: N | None = None  # the function it returns, when it always returns one literal function
    ir_id: str = ""


@dataclass
class Imported:
    """A name another file of the project defines, available after its source()."""

    path: str
    what: str  # function | value
    python: str
    info: FnInfo | None = None


@dataclass
class Scope:
    """A Python scope being written: the module, or a function."""

    parent: Scope | None
    info: FnInfo | None
    names: dict[str, str] = field(default_factory=dict)  # R variable -> Python name
    functions: dict[str, FnInfo] = field(default_factory=dict)  # functions defined in this scope by name <- function(…)
    locals_: set[str] = field(default_factory=set)  # R names assigned in this scope, and parameters
    assigned: set[str] = field(default_factory=set)  # R names surely assigned at this point
    dots: str | None = None
    loops: int = 0
    closures: dict[str, N] = field(default_factory=dict)  # variable -> literal function it holds (to know if its value prints)
    body: object = None  # the R code of the scope (a function's body, the module's expressions)


def _walk(node: object, into_functions: bool = True) -> Iterator[N]:
    stack: list[object] = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, N):
            yield item
            if item.kind == "function" and not into_functions:
                continue
            for key, value in item.__dict__.items():
                if key in ("kind", "line", "col"):
                    continue
                if key == "params":
                    stack.extend(default for _name, default, _tok in value if default is not None)
                    continue
                stack.append(value)
        elif isinstance(item, Arg):
            if item.value is not None:
                stack.append(item.value)
        elif isinstance(item, (list, tuple)):
            stack.extend(item)


def _base_name(target: N) -> N | None:
    """The variable an assignment changes: x for x, x[i], x$a[[2]], names(x)…"""
    while True:
        if target.kind in ("name", "str"):
            return target
        if target.kind in ("index", "index2", "dollar"):
            target = target.x
        elif target.kind == "call" and target.fn.kind == "name" and target.args and target.args[0].value is not None:
            target = target.args[0].value
        else:
            return None


def _target_name(node: N) -> str:
    return str(node.id if node.kind == "name" else node.value)


def assigned_names(body: N | list[N]) -> list[N]:
    """The assignments and for loops of a function body (or of the top level), not those of the functions inside it."""
    found = []
    for node in _walk(body, into_functions=False):
        if node.kind in ("assign", "for"):
            found.append(node)
    return found


def _call_name(node: N) -> str | None:
    if node.kind == "call" and node.fn.kind in ("name", "str"):
        fn = node.fn
        if fn.kind == "name" and fn.namespace not in (None, "base", "stats", "utils"):
            return None
        return str(fn.id if fn.kind == "name" else fn.value)
    return None


def deparse(node: N) -> str:
    """The text R gives an expression in a message (stopifnot): deparse()'s spacing."""
    kind = node.kind
    if kind == "num":
        return _deparse_number(node.value)
    if kind == "int":
        return f"{node.value}L"
    if kind == "str":
        from languages.python.rrt import _r_quote
        return str(_r_quote(node.value))
    if kind == "const":
        return str(node.value)
    if kind == "name":
        return node.id if _syntactic(node.id) else f"`{node.id}`"
    if kind == "paren":
        return f"({deparse(node.x)})"
    if kind == "unary":
        return f"{node.op}{deparse(node.x)}"
    if kind == "binary":
        if node.op in ("^", ":"):
            return f"{deparse(node.left)}{node.op}{deparse(node.right)}"
        return f"{deparse(node.left)} {node.op} {deparse(node.right)}"
    if kind == "call":
        return f"{deparse(node.fn)}({_deparse_args(node.args)})"
    if kind == "index":
        return f"{deparse(node.x)}[{_deparse_args(node.args)}]"
    if kind == "index2":
        return f"{deparse(node.x)}[[{_deparse_args(node.args)}]]"
    if kind == "dollar":
        return f"{deparse(node.x)}${node.name}"
    raise Refused("STOPIFNOT_UNSUPPORTED", "stopifnot() : expression trop complexe pour reproduire le message de R ; nommez la condition "
                  "(stopifnot(\"message\" = condition)).", node.line, node.col)


def _deparse_args(args: list[Arg]) -> str:
    return ", ".join((f"{a.name} = " if a.name else "") + (deparse(a.value) if a.value is not None else "") for a in args)


def _deparse_number(value: float) -> str:
    from languages.python.rrt import _r_dbl_str
    return str(_r_dbl_str(value, 15))


def _syntactic(name: str) -> bool:
    from languages.python.rrt import _r_syntactic
    return bool(_r_syntactic(name))


# The type of a parameter of R: any value (the conformance suite tries several kinds, engine/conformance/cases.py).
_R_VALUE = IRType(id="t_r_value", name="r_value", kind="unknown")


def _t(name: str) -> IRType:
    return IRType(id=f"t_{name}", name=name, kind="unknown")


class Lowerer:
    def __init__(self, path: str, tree: list[N], comments: list[tuple[int, str]], imported: dict[str, Imported],
                 resolve: Callable[[N], str | None], library: bool, available_by: dict[str, set[str]] | None = None) -> None:
        self.path = path
        self.tree = tree
        self.comments = comments
        self.imported = imported  # name -> what another file of the project defines
        self.resolve = resolve
        self.library = library  # loaded by source(): only definitions
        self.available_by = available_by or {}  # path given to source() -> the names it makes available
        self.pending: list[IRStatement] = []
        self.in_handler = False
        self.in_thunk = 0
        self.ids = itertools.count(1)
        self.diagnostics: list[Diagnostic] = []
        self.used: dict[str, set[tuple[str, str]]] = {}  # file loaded by source() -> (R name, Python name) of what is used
        self.functions: list[IRFunction] = []  # every function: those of the top level (exported) and those inside them
        self.module = Scope(None, None, body=tree)
        self.scope = self.module
        self.top_functions: dict[str, FnInfo] = {}
        self.available: set[str] = set()  # names of other files available at this point of the top level
        self.defined: set[str] = set()  # functions of this file defined at this point of the top level
        self.counter = itertools.count(1)

    # -- helpers ------------------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | Arg | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at.line if at else 1, at.col if at else 1, hint)

    def uid(self, prefix: str) -> str:
        return generate_stable_id(prefix, self.path, str(next(self.ids)))

    def loc(self, node: N | Arg | None) -> SourceLocation | None:
        if node is None:
            return None
        start = SourcePosition(max(1, node.line), max(1, node.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "r")

    def stmt(self, kind: str, at: N | Arg | None, **fields: object) -> IRStatement:
        return IRStatement(id=self.uid("stmt"), kind=kind, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def e(self, kind: str, at: N | Arg | None, raw: str = "", **fields: object) -> IRExpression:
        return IRExpression(id=self.uid("expr"), kind=kind, raw=raw, value_type=_t("any"), location=self.loc(at), **fields)  # type: ignore[arg-type]

    def lit(self, at: N | Arg | None, value: object) -> IRExpression:
        if value is None:
            return self.e("literal", at, "null", literal_type="null")
        if isinstance(value, bool):
            return self.e("literal", at, "true" if value else "false", literal_type="bool")
        if isinstance(value, int):
            return self.e("literal", at, str(value), literal_type="int")
        if isinstance(value, float):
            return self.e("literal", at, repr(value), literal_type="float")
        return self.e("literal", at, str(value), literal_type="string")

    def ident(self, name: str, at: N | Arg | None) -> IRExpression:
        return self.e("identifier", at, name)

    def r(self, helper: str, at: N | Arg | None, *args: IRExpression) -> IRExpression:
        callee = self.e("identifier", at, helper, operator="r")
        return self.e("call", at, helper, operands=(callee, *args), operator="r")

    def op(self, name: str, at: N | Arg | None, *args: IRExpression) -> IRExpression:
        """A form of the generator: kw (keyword argument), star, lambda, tuple, walrus, def, call."""
        callee = self.e("identifier", at, name, operator="form")
        return self.e("call", at, name, operands=(callee, *args), operator="form")

    def kw(self, name: str, value: IRExpression, at: N | Arg | None) -> IRExpression:
        return self.op("kw", at, self.lit(at, name), value)

    def lam(self, params: list[IRExpression], body: IRExpression, at: N | Arg | None) -> IRExpression:
        return self.op("lambda", at, *params, body, self.lit(at, len(params)))

    def thunk(self, body: IRExpression, at: N | Arg | None) -> IRExpression:
        return self.lam([], body, at)

    def temp(self, base: str) -> str:
        taken = self.taken()
        return free_name(f"{base}{next(self.counter)}", taken)

    def taken(self) -> set[str]:
        names: set[str] = set()
        scope: Scope | None = self.scope
        while scope is not None:
            names.update(scope.names.values())
            names.update(info.python for info in scope.functions.values())
            scope = scope.parent
        names.update(info.python for info in self.top_functions.values())
        names.update(item.python for item in self.imported.values())
        return names

    # -- module -------------------------------------------------------------------------------------
    def lower_module(self) -> IRModule:
        self.collect_top()
        statements: list[IRStatement] = []
        for node in self.tree:
            statements.extend(self.top_statement(node))
        name = posixpath.splitext(posixpath.basename(self.path))[0]
        provenance = ProvenanceMetadata(source_language="r", adapter_id="r", adapter_version=ADAPTER_VERSION, parser=PARSER_LABEL)
        comments = tuple(text for line, text in self.comments if not self.tree or line < self.tree[0].line)
        return IRModule(
            id=generate_stable_id("module", self.path), name=name, path=self.path, provenance=provenance, schema_version=CURRENT_IR_VERSION,
            imports=tuple(self.imports()), functions=tuple(self.functions), statements=tuple(statements), comments=comments,
            diagnostics=tuple(self.diagnostics),
        )

    def imports(self) -> list[IRImport]:
        found = []
        for path, names in sorted(self.used.items()):
            bindings = tuple(IRImportBinding(r_name, python) for r_name, python in sorted(names))
            found.append(IRImport(id=generate_stable_id("imp", path, self.path), source=path, is_relative=True,
                                  import_kind="symbols" if names else "side_effect", bindings=bindings,
                                  symbols=tuple(r_name for r_name, _python in sorted(names)),
                                  resolved_path=path))
        return found

    def collect_top(self) -> None:
        """The functions of the top level (name <- function(…)), the variables, and what each function does."""
        seen_values: dict[str, N] = {}
        for node in self.tree:
            if node.kind == "assign" and node.op == "<-" and node.target.kind in ("name", "str") and node.value.kind == "function":
                name = _target_name(node.target)
                if name in self.top_functions or name in seen_values:
                    self.refuse("DUPLICATE_FUNCTION", f"{name} est défini plusieurs fois : la traduction exige une seule définition par fonction.",
                                node)
                if name in self.imported:
                    self.refuse("DUPLICATE_FUNCTION", f"{name} est déjà défini dans {self.imported[name].path}, chargé par source().", node)
                self.top_functions[name] = self.fn_info(name, node.value)
        for assign in assigned_names(self.tree):
            target = assign.target if assign.kind == "assign" else None
            if assign.kind == "for":
                name = assign.var
            else:
                base = _base_name(assign.target)
                if base is None:
                    continue
                name = _target_name(base)
            if name in self.top_functions and not (assign.kind == "assign" and assign in self.tree and target is not None
                                                   and target.kind in ("name", "str") and assign.value.kind == "function"):
                self.refuse("DUPLICATE_FUNCTION", f"{name} désigne une fonction du programme : la traduction refuse de lui affecter "
                            "une autre valeur.", assign)
            if assign.kind == "assign" and assign.value.kind == "function" and name not in self.top_functions:
                self.refuse("FUNCTION_POSITION", f"La fonction {name} n'est pas définie au niveau supérieur du fichier : la traduction "
                            "exige name <- function(…) en dehors des blocs.", assign)
            if name in self.imported:
                self.refuse("GLOBAL_UNSUPPORTED", f"{name} vient de {self.imported[name].path} (source()) : la traduction refuse de le "
                            "modifier dans un autre fichier.", assign)
            if name in ("T", "F", "pi", "letters", "LETTERS", "month.name", "month.abb"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"La traduction refuse de redéfinir {name}, une valeur de R.", assign)
            seen_values.setdefault(name, assign)
            self.module.locals_.add(name)
        taken = {info.python for info in self.top_functions.values()} | {item.python for item in self.imported.values()}
        for info in self.top_functions.values():
            if info.python in {python_function_name(o.name) for o in self.top_functions.values() if o is not info}:
                self.refuse("NAME_CLASH", f"Les fonctions {info.name} et une autre ont le même nom Python ({info.python}).", info.node)
        for name in sorted(self.module.locals_):
            if name not in self.top_functions:
                self.module.names[name] = free_name(name, taken)
                taken.add(self.module.names[name])
        self.module.functions = dict(self.top_functions)
        self.analyse_functions()

    def fn_info(self, name: str, node: N) -> FnInfo:
        params = [p for p, _d, _t in node.params]
        defaults = {p: d for p, d, _t in node.params}
        return FnInfo(name, python_function_name(name), self.path, params, defaults, node)

    # -- what functions do ----------------------------------------------------------------------------
    def analyse_functions(self) -> None:
        infos = dict(self.top_functions)
        for item in self.imported.values():
            if item.info is not None:
                infos.setdefault(item.info.name, item.info)
        changed = True
        while changed:
            changed = False
            for info in self.top_functions.values():
                effect = self.effectful(info.node.body, infos)
                visibility = self.visibility(info.node.body, infos)
                if effect != info.effectful or visibility != info.visibility:
                    info.effectful, info.visibility = effect, visibility
                    changed = True
        for info in self.top_functions.values():
            info.forced_first = self.forced_first(info.node)
            info.returns_function = self.returned_function(info.node.body)

    def effectful(self, node: N, infos: dict[str, FnInfo]) -> bool:
        for n in _walk(node):
            name = _call_name(n)
            if name is None:
                if n.kind == "assign" and n.op == "<<-":
                    return True
                continue
            if name in _EFFECTS or name == "tryCatch":
                return True
            info = infos.get(name)
            if info is not None and info.effectful:
                return True
        return False

    def visibility(self, body: N, infos: dict[str, FnInfo]) -> str:
        tails = self.tails(body, infos)
        for n in _walk(body, into_functions=False):
            if _call_name(n) == "return":
                tails |= self.return_tails(n, infos)
        if tails == {"v"}:
            return "visible"
        if tails == {"i"}:
            return "invisible"
        return "mixed"

    def return_tails(self, node: N, infos: dict[str, FnInfo]) -> set[str]:
        if not node.args or node.args[0].value is None:
            return {"v"}
        return self.tails(node.args[0].value, infos)

    def tails(self, node: N, infos: dict[str, FnInfo]) -> set[str]:
        """Whether the value of node prints at the top level: "v" (visible), "i" (invisible), for each way it ends."""
        kind = node.kind
        if kind == "block":
            return self.tails(node.body[-1], infos) if node.body else {"v"}
        if kind == "if":
            then = self.tails(node.then, infos)
            return then | (self.tails(node.otherwise, infos) if node.otherwise is not None else {"i"})
        if kind in ("assign", "for", "while", "repeat"):
            return {"i"}
        name = _call_name(node)
        if name is not None:
            info = infos.get(name)
            if info is not None:
                return {"v"} if info.visibility == "visible" else {"i"} if info.visibility == "invisible" else {"v", "i"}
            builtin = BUILTINS.get(name)
            if builtin is not None and builtin.invisible:
                return {"i"}
            if name == "return":
                return self.return_tails(node, infos)
            if name == "switch":
                result: set[str] = set()
                for arg in node.args[1:]:
                    if arg.value is not None:
                        result |= self.tails(arg.value, infos)
                if not any(a.name is None for a in node.args[1:]):
                    result.add("i")
                return result or {"i"}
            if name in ("library", "require", "source", "suppressWarnings", "suppressMessages", "suppressPackageStartupMessages"):
                return {"i"} if name != "suppressWarnings" else (self.tails(node.args[0].value, infos) if node.args and node.args[0].value else {"i"})
            if name == "tryCatch":
                result = self.tails(node.args[0].value, infos) if node.args and node.args[0].value is not None and node.args[0].name is None else {"v"}
                for arg in node.args[1:]:
                    if arg.name in ("error", "warning") and arg.value is not None and arg.value.kind == "function":
                        result |= self.tails(arg.value.body, infos)
                return result
        return {"v"}

    def forced_first(self, node: N) -> set[str]:
        """The parameters the first statement of a function surely evaluates (before anything else can happen)."""
        body = node.body
        first = body.body[0] if body.kind == "block" and body.body else body if body.kind != "block" else None
        if first is None:
            return set()
        return self.surely_read(first)

    def surely_read(self, node: N) -> set[str]:
        kind = node.kind
        if kind == "name":
            return {node.id}
        if kind in ("num", "int", "str", "const", "function"):
            return set()
        if kind == "binary":
            if node.op in ("&&", "||"):
                return self.surely_read(node.left)
            return self.surely_read(node.left) | self.surely_read(node.right)
        if kind in ("unary", "paren"):
            return self.surely_read(node.x)
        if kind == "assign":
            return self.surely_read(node.value)
        if kind == "if":
            return self.surely_read(node.cond)
        if kind in ("index", "index2"):
            found = self.surely_read(node.x)
            for arg in node.args:
                if arg.value is not None:
                    found |= self.surely_read(arg.value)
            return found
        if kind == "dollar":
            return self.surely_read(node.x)
        if kind == "call":
            name = _call_name(node)
            if name in ("switch", "tryCatch", "try", "suppressWarnings", "function", "ifelse") or name not in BUILTINS and name != "return":
                return self.surely_read(node.args[0].value) if name in ("switch", "ifelse") and node.args and node.args[0].value else set()
            found = set()
            for arg in node.args:
                if arg.value is not None:
                    found |= self.surely_read(arg.value)
            return found
        return set()

    def returned_function(self, body: N) -> N | None:
        node = body
        while node.kind == "block" and node.body:
            node = node.body[-1]
        if node.kind == "function":
            return node
        if _call_name(node) == "return" and node.args and node.args[0].value is not None and node.args[0].value.kind == "function":
            found: N = node.args[0].value
            return found
        return None

    # -- scopes and names -------------------------------------------------------------------------------
    def lookup_function(self, name: str) -> FnInfo | None:
        """The function of the program a call to `name` reaches, when it is known where it is written."""
        scope: Scope | None = self.scope
        while scope is not None:
            if name in scope.functions:
                return scope.functions[name]
            if name in scope.locals_ and scope.parent is not None:
                return None  # a variable of a function: its value is not known
            scope = scope.parent
        if name in self.top_functions:
            return self.top_functions[name]
        found = self.imported.get(name)
        if found is not None and found.what == "function":
            return found.info
        return None

    def variable_scope(self, name: str) -> Scope | None:
        scope: Scope | None = self.scope
        while scope is not None:
            if name in scope.locals_ or name in scope.functions:
                return scope
            scope = scope.parent
        return None

    def read_name(self, node: N) -> IRExpression:
        name = node.id if node.kind == "name" else node.value
        if node.kind == "name" and node.namespace not in (None, "base", "stats", "utils"):
            self.refuse("PACKAGE_UNSUPPORTED", f"{node.namespace}::{name} : seuls les paquets de base de R sont pris en charge.", node)
        if name == "...":
            self.refuse("DOTS_UNSUPPORTED", "... n'est pris en charge que comme argument d'un appel (f(...), list(...), c(...)).", node)
        if name.startswith("..") and name[2:].isdigit():
            self.refuse("DOTS_UNSUPPORTED", f"{name} n'est pas pris en charge : utilisez list(...)[[{name[2:]}]].", node)
        scope = self.variable_scope(name)
        if scope is not None:
            if name in scope.functions:
                info = scope.functions[name]
                if scope is self.module:
                    self.require_defined(name, node)
                return self.ident(info.python, node)
            if scope is self.scope and name not in scope.assigned:
                if scope is self.module:
                    self.refuse("UNDEFINED_VARIABLE", f"La variable {name} est lue avant d'avoir reçu une valeur.", node)
                self.refuse("UNDEFINED_VARIABLE", f"La variable {name} est lue avant d'être affectée dans la fonction : R lirait alors la "
                            "variable du même nom à l'extérieur, ce que Python ne fait pas. Donnez-lui une valeur avant, ou renommez-la.", node)
            return self.ident(scope.names[name], node)
        if name in self.top_functions:
            if self.scope is self.module:
                self.require_defined(name, node)
            return self.ident(self.top_functions[name].python, node)
        found = self.imported.get(name)
        if found is not None:
            self.use_import(name, node)
            return self.ident(found.python, node)
        if name in CONSTANTS:
            kind, items = CONSTANTS[name]
            if len(items) == 1:
                return self.lit(node, items[0])
            return self.r("_RVec", node, self.lit(node, kind), self.op("list", node, *(self.lit(node, v) for v in items)), self.lit(node, None))
        if name in OPERATORS:
            return self.ident(OPERATORS[name], node)
        if name in BUILTINS:
            return self.builtin_value(name, node)
        if name in REFUSED:
            code, reason = REFUSED[name]
            self.refuse(code, f"{reason} ({name}).", node)
        self.refuse("UNDEFINED_VARIABLE", f"Objet inconnu : {name} (ni variable du programme, ni fonction de R prise en charge).", node)

    def builtin_value(self, name: str, at: N) -> IRExpression:
        spec = BUILTINS[name]
        if spec.effect and name not in ("print", "cat", "message", "stop", "warning"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La fonction {name} ne peut pas être passée comme valeur.", at)
        return self.ident(spec.helper, at)

    def require_defined(self, name: str, at: N) -> None:
        """At the top level, a function runs only once it is defined, and so must the functions it calls."""
        if self.scope is not self.module:
            return
        todo, seen = [name], set()
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            if current in self.top_functions:
                if current not in self.defined:
                    what = f"{name} est utilisé" if current == name else f"{name} appelle {current}, utilisé"
                    self.refuse("FUNCTION_ORDER", f"{what} avant sa définition : R s'arrêterait (could not find function).", at)
                todo.extend(n for n in (_call_name(c) or (c.id if c.kind == "name" else "") for c in _walk(self.top_functions[current].node.body))
                            if n in self.top_functions or n in self.imported)
            elif current in self.imported and current not in self.available:
                self.refuse("FUNCTION_ORDER", f"{current} vient de {self.imported[current].path}, chargé plus loin par source() : R "
                            "s'arrêterait.", at)

    def use_import(self, name: str, at: N) -> None:
        item = self.imported[name]
        if self.scope is self.module and name not in self.available:
            self.refuse("FUNCTION_ORDER", f"{name} vient de {item.path}, chargé plus loin par source() : R s'arrêterait.", at)
        self.used.setdefault(item.path, set()).add((name, item.python))

    def bind(self, name: str, at: N) -> str:
        """The Python name of a variable the current scope assigns."""
        if name in ("T", "F", "pi", "letters", "LETTERS", "month.name", "month.abb"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La traduction refuse de redéfinir {name}, une valeur de R.", at)
        scope = self.scope
        found = scope.names.get(name)
        if found is None:
            found = free_name(name, self.taken())
            scope.names[name] = found
        return found

    # -- top level ------------------------------------------------------------------------------------
    def top_statement(self, node: N) -> list[IRStatement]:
        if node.kind == "assign" and node.op == "<-" and node.target.kind in ("name", "str") and node.value.kind == "function" \
                and _target_name(node.target) in self.top_functions:
            name = _target_name(node.target)
            info = self.top_functions[name]
            self.functions.append(self.function(info.python, node.value, info, exported=True))
            self.defined.add(name)
            return []
        called = _call_name(node)
        if called == "source":
            self.source(node)
            return []
        if called in ("library", "require", "suppressPackageStartupMessages", "suppressMessages", "requireNamespace"):
            self.library_call(node)
            return []
        if self.library:
            if node.kind == "assign" and node.target.kind in ("name", "str") and not self.effectful(node.value, self.all_functions()) \
                    and node.value.kind not in ("block", "if", "for", "while", "repeat"):
                return self.statements(node, None)
            self.refuse("SOURCE_EFFECT", "Un fichier chargé par source() ne doit contenir que des définitions (fonctions, valeurs) : "
                        "son code serait exécuté au chargement, ce que la traduction ne reproduit pas.", node)
        return self.statements(node, "top")

    def all_functions(self) -> dict[str, FnInfo]:
        infos = {name: item.info for name, item in self.imported.items() if item.info is not None}
        infos.update(self.top_functions)
        return infos

    def source(self, node: N) -> None:
        if self.scope is not self.module:
            self.refuse("SOURCE_POSITION", "source() n'est pris en charge qu'au niveau supérieur du fichier.", node)
        target = self.resolve(node)
        if target is None:
            self.refuse("IMPORT_UNRESOLVED", "source() : le fichier n'est pas un fichier R du projet (chemin littéral, relatif au dossier "
                        "du projet).", node, "Importez le dossier complet comme projet.")
        self.used.setdefault(target, set())
        self.available |= self.available_by.get(target, set())

    def library_call(self, node: N) -> None:
        inner = node
        name = _call_name(node)
        if name in ("suppressPackageStartupMessages", "suppressMessages"):
            if not node.args or node.args[0].value is None or _call_name(node.args[0].value) not in ("library", "require"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{name}() n'est pris en charge qu'autour de library().", node)
            inner = node.args[0].value
        if not inner.args or inner.args[0].value is None or inner.args[0].value.kind not in ("name", "str"):
            self.refuse("PACKAGE_UNSUPPORTED", "library() : nom de paquet attendu.", node)
        package = _target_name(inner.args[0].value)
        if package not in BASE_PACKAGES:
            self.refuse("PACKAGE_UNSUPPORTED", f"Le paquet {package} n'est pas pris en charge : seules les fonctions de base de R le sont.",
                        node)

    # -- functions -------------------------------------------------------------------------------------
    def function(self, python: str, node: N, info: FnInfo | None, exported: bool) -> IRFunction:
        outer = self.scope
        scope = Scope(outer, info, body=node.body)
        for assign in assigned_names(node.body):
            if assign.kind == "for":
                scope.locals_.add(assign.var)
                continue
            if assign.op == "<<-":
                self.refuse("SUPERASSIGN_UNSUPPORTED", "<<- (affectation dans l'environnement englobant) n'est pas pris en charge : rendez la "
                            "valeur avec return() et affectez-la à l'appel.", assign)
            base = _base_name(assign.target)
            if base is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Cible d'affectation non prise en charge.", assign)
            scope.locals_.add(_target_name(base))
        local_defs: dict[str, list[N]] = {}
        for assign in assigned_names(node.body):
            if assign.kind == "assign" and assign.target.kind in ("name", "str"):
                local_defs.setdefault(_target_name(assign.target), []).append(assign)
        for name, assigns in local_defs.items():
            if any(a.value.kind == "function" for a in assigns):
                if len(assigns) > 1 or not any(a is s for s in (node.body.body if node.body.kind == "block" else [node.body]) for a in assigns):
                    self.refuse("FUNCTION_POSITION", f"La fonction locale {name} doit être définie une seule fois, directement dans le corps "
                                "de la fonction.", assigns[0])
                info_local = self.fn_info(name, assigns[0].value)
                info_local.python = free_name(name, self.taken() | {i.python for i in scope.functions.values()})
                scope.functions[name] = info_local
        self.scope = scope
        try:
            params: list[IRParameter] = []
            prologue: list[IRStatement] = []
            dots_index = next((i for i, (p, _d, _t) in enumerate(node.params) if p == "..."), None)
            seen: set[str] = set()
            for index, (pname, default, tok) in enumerate(node.params):
                if pname == "...":
                    scope.dots = free_name("dots", self.taken() | seen)
                    seen.add(scope.dots)
                    params.append(IRParameter(id=self.uid("param"), name=scope.dots, is_variadic=True, location=self.loc(tok)))
                    continue
                py = python_argument_name(pname)
                if py in seen:
                    self.refuse("NAME_CLASH", f"Deux paramètres ont le même nom Python ({py}).", tok)
                seen.add(py)
                scope.names[pname] = py
                scope.locals_.add(pname)
                if pname in scope.functions:
                    self.refuse("NAME_CLASH", f"Le paramètre {pname} est aussi le nom d'une fonction locale.", tok)
                default_ir = None
                if default is not None:
                    if self.constant(default) and not (dots_index is not None and index < dots_index):
                        default_ir = self.value(default)
                    else:
                        self.check_default(default, [p for p, _d, _t in node.params[:index]], pname, node)
                        default_ir = self.ident("_R_MISSING", default)
                        scope.assigned.add(pname)
                        value = self.value(default)
                        test = self.e("binary", default, "is", operands=(self.ident(py, default), self.ident("_R_MISSING", default)), operator="is")
                        prologue.append(self.stmt("condition", default, condition_stmt=IRCondition(
                            id=self.uid("cond"), test=test, consequent=(self.assign_stmt(py, value, default),))))
                scope.assigned.add(pname)
                params.append(IRParameter(id=self.uid("param"), name=py, type_ref=_R_VALUE, default_value=default_ir, location=self.loc(tok)))
            body = prologue + self.statements(node.body, "return")
        finally:
            self.scope = outer
        fn_id = self.uid("fn")
        if info is not None:
            info.ir_id = fn_id
        fn = IRFunction(id=fn_id, name=python, parameters=tuple(params), body=tuple(body), exported=exported, location=self.loc(node))
        return fn

    def constant(self, node: N) -> bool:
        """A default Python may compute once: a literal, NULL, NA, a negated number, c() of literals."""
        if node.kind in ("num", "int", "str", "const"):
            return True
        if node.kind == "unary" and node.op in ("-", "+") and node.x.kind in ("num", "int"):
            return True
        if node.kind == "call" and _call_name(node) in ("c", "character", "numeric", "integer", "logical", "list") \
                and self.lookup_function(_call_name(node) or "") is None:
            return all(a.value is not None and self.constant(a.value) for a in node.args)
        return False

    def check_default(self, node: N, earlier: list[str], param: str, function: N) -> None:
        """R evaluates a default at the first use of its parameter; the translation when the function starts. The two
        give the same value when the default writes nothing, stops nothing, and reads only what cannot change in
        between: earlier parameters the function does not change, and variables outside the function (no function of the
        subset changes them: <<- is refused)."""
        changed = {(_target_name(b) if (b := _base_name(a.target)) is not None else "") if a.kind == "assign" else a.var
                   for a in assigned_names(function.body)}
        params = {p for p, _d, _t in function.params}
        for n in _walk(node):
            if n.kind == "name" and n.namespace is None:
                if n.id in earlier and n.id in changed:
                    self.refuse("DEFAULT_UNSUPPORTED", f"La valeur par défaut de {param} utilise {n.id}, que la fonction modifie : R la "
                                f"calculerait au premier usage de {param}, avec la nouvelle valeur.", n)
                if n.id in params and n.id not in earlier:
                    self.refuse("DEFAULT_UNSUPPORTED", f"La valeur par défaut de {param} utilise le paramètre {n.id}, déclaré après lui.", n)
                if n.id in changed and n.id not in params:
                    self.refuse("DEFAULT_UNSUPPORTED", f"La valeur par défaut de {param} utilise {n.id}, une variable de la fonction : R "
                                "lirait sa valeur au premier usage du paramètre.", n)
            if n.kind == "call":
                name = _call_name(n)
                info = self.lookup_function(name) if name else None
                if name is None or name in _EFFECTS or name in _SPECIAL or (info is not None and info.effectful) or \
                        (info is None and BUILTINS.get(name) is not None and BUILTINS[name].effect):
                    self.refuse("DEFAULT_UNSUPPORTED", f"La valeur par défaut de {param} appelle {name or 'une fonction'} : R ne l'évaluerait "
                                "qu'à son premier usage ; la traduction l'évaluerait dès l'appel.", n)
            if n.kind in ("assign", "function", "block", "for", "while", "repeat"):
                self.refuse("DEFAULT_UNSUPPORTED", f"Valeur par défaut de {param} trop complexe.", n)

    # -- statements -----------------------------------------------------------------------------------
    def assign_stmt(self, py: str, value: IRExpression, at: N | Arg | None) -> IRStatement:
        return self.stmt("assignment", at, target=self.ident(py, at), expression=value)

    def sink(self, value: IRExpression, sink: str | None, visible: bool | None, at: N) -> list[IRStatement]:
        """What becomes of a value: dropped (None), returned ("return"), printed at the top level when visible ("top"),
        or assigned ("=name")."""
        if sink is None:
            if value.kind in ("literal", "identifier"):
                return []
            return [self.stmt("expression", at, expression=value)]
        if sink == "return":
            return [self.stmt("return", at, return_stmt=IRReturn(id=self.uid("ret"), value=value, location=self.loc(at)))]
        if sink == "top":
            if visible is None:
                self.refuse("VISIBILITY_UNSUPPORTED", "Cette fonction rend sa valeur tantôt visible, tantôt invisible (affectation ou "
                            "invisible() en dernier) : la traduction ne sait pas si R l'afficherait ici. Utilisez print() ou affectez le "
                            "résultat.", at)
            if visible:
                return [self.stmt("expression", at, expression=self.r("_r_print", at, value))]
            return [] if value.kind in ("literal", "identifier") else [self.stmt("expression", at, expression=value)]
        return [self.assign_stmt(sink[1:], value, at)]

    def null_sink(self, sink: str | None, at: N) -> list[IRStatement]:
        if sink in (None, "top"):
            return []
        return self.sink(self.lit(at, None), sink, False, at)

    def statements(self, node: N, sink: str | None) -> list[IRStatement]:
        saved = self.pending
        self.pending = []
        try:
            out = self.statements_of(node, sink)
            return self.pending + out
        finally:
            self.pending = saved

    def statements_of(self, node: N, sink: str | None) -> list[IRStatement]:
        kind = node.kind
        if kind == "block":
            if not node.body:
                return self.sink(self.lit(node, None), sink, True, node) if sink != "top" else [
                    self.stmt("expression", node, expression=self.r("_r_print", node, self.lit(node, None)))]
            out: list[IRStatement] = []
            for item in node.body[:-1]:
                out.extend(self.statements(item, None))
            out.extend(self.statements(node.body[-1], sink))
            return out
        if kind == "if":
            return self.if_statement(node, sink)
        if kind == "for":
            return self.for_statement(node) + self.null_sink(sink, node)
        if kind == "while":
            test = self.r("_r_if", node.cond, self.value(node.cond))
            body = self.loop_body(node.body)
            loop = IRLoop(id=self.uid("loop"), loop_kind="while", condition=test, body=tuple(body), location=self.loc(node))
            return [self.stmt("loop", node, loop_stmt=loop)] + self.null_sink(sink, node)
        if kind == "repeat":
            body = self.loop_body(node.body)
            loop = IRLoop(id=self.uid("loop"), loop_kind="while", condition=self.lit(node, True), body=tuple(body), location=self.loc(node))
            return [self.stmt("loop", node, loop_stmt=loop)] + self.null_sink(sink, node)
        if kind in ("break", "next"):
            if not self.scope.loops:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} hors d'une boucle.", node)
            return [self.stmt("break" if kind == "break" else "continue", node)]
        if kind == "assign":
            return self.assignment(node, sink)
        if kind == "function":
            if sink == "top":
                self.refuse("UNSUPPORTED_CONSTRUCT", "L'affichage d'une fonction n'est pas pris en charge.", node)
            if sink is None:
                return []
            pre, value = self.function_value(node)
            return pre + self.sink(value, sink, True, node)
        name = _call_name(node)
        if name is not None and self.lookup_function(name) is None and self.variable_scope(name) is None:
            if name == "return":
                return self.return_statement(node)
            if name == "tryCatch":
                return self.try_catch(node, sink)
            if name == "try":
                return self.try_statement(node, sink)
            if name == "switch":
                return self.switch(node, sink)
            if name == "invisible":
                if not node.args:
                    return self.null_sink(sink, node)
                inner = node.args[0].value
                if inner is None:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "invisible() : argument vide.", node)
                return self.statements(inner, sink if sink != "top" else None)
            if name in ("source", "library", "require"):
                self.refuse("SOURCE_POSITION", f"{name}() n'est pris en charge qu'au niveau supérieur du fichier.", node)
        if kind == "paren" and node.x.kind == "assign":
            if node.x.target.kind not in ("name", "str") or node.x.value.kind == "function":
                self.refuse("UNSUPPORTED_CONSTRUCT", "(cible <- valeur) n'est pris en charge qu'avec une variable simple.", node)
            out = self.assignment(node.x, None)
            if sink is None:
                return out
            return out + self.sink(self.ident(self.scope.names[_target_name(node.x.target)], node), sink, True, node)
        pre, value = self.value_with_pre(node)
        return pre + self.sink(value, sink, self.visible(node), node)

    def visible(self, node: N) -> bool | None:
        tails = self.tails(node, self.visible_infos())
        if node.kind == "name" and self.variable_scope(node.id) is None and node.id in self.top_functions:
            self.refuse("UNSUPPORTED_CONSTRUCT", "L'affichage d'une fonction n'est pas pris en charge.", node)
        if node.kind == "call" and node.fn.kind == "name" and self.lookup_function(node.fn.id) is None:
            closure = self.closure_of(node.fn.id)
            if closure is not None:
                vis = self.visibility(closure.body, self.visible_infos())
                return True if vis == "visible" else False if vis == "invisible" else None
        if tails == {"v"}:
            return True
        if tails == {"i"}:
            return False
        return None

    def closure_of(self, name: str) -> N | None:
        scope: Scope | None = self.scope
        while scope is not None:
            if name in scope.closures:
                return scope.closures[name]
            if name in scope.locals_:
                return None
            scope = scope.parent
        return None

    def visible_infos(self) -> dict[str, FnInfo]:
        infos = self.all_functions()
        scope: Scope | None = self.scope
        chain = []
        while scope is not None:
            chain.append(scope)
            scope = scope.parent
        for s in reversed(chain):
            infos.update(s.functions)
        for s in reversed(chain):
            for name in s.locals_:
                if name not in s.functions:
                    infos.pop(name, None)
        return infos

    def if_statement(self, node: N, sink: str | None) -> list[IRStatement]:
        test = self.r("_r_if", node.cond, self.value(node.cond))
        before = set(self.scope.assigned)
        then = self.statements(node.then, sink)
        after_then = set(self.scope.assigned)
        self.scope.assigned = set(before)
        if node.otherwise is not None:
            otherwise = self.statements(node.otherwise, sink)
            after_else = set(self.scope.assigned)
        else:
            otherwise = self.null_sink(sink, node)
            after_else = set(before)
            if sink == "top":
                otherwise = []
        self.scope.assigned = after_then & after_else
        if sink and sink.startswith("="):
            self.scope.assigned.add(self.reverse_name(sink[1:]))
        cond = IRCondition(id=self.uid("cond"), test=test, consequent=tuple(then), alternate=tuple(otherwise), location=self.loc(node))
        return [self.stmt("condition", node, condition_stmt=cond)]

    def reverse_name(self, py: str) -> str:
        for name, value in self.scope.names.items():
            if value == py:
                return name
        return py

    def loop_body(self, body: N) -> list[IRStatement]:
        before = set(self.scope.assigned)
        self.scope.loops += 1
        try:
            out = self.statements(body, None)
        finally:
            self.scope.loops -= 1
            self.scope.assigned = before
        return out

    def for_statement(self, node: N) -> list[IRStatement]:
        """for (v in seq): after the loop, v holds the last item, or NULL when seq is empty (R sets it then)."""
        iterable = self.r("_r_iter", node.seq, self.value(node.seq))
        var = self.bind(node.var, node)
        inside = {id(n) for n in _walk(node.body)}
        read_elsewhere = any(n.kind == "name" and n.id == node.var and id(n) not in inside for n in _walk(self.scope.body))
        out: list[IRStatement] = []
        if read_elsewhere:
            if any(n.kind == "name" and n.id == node.var for n in _walk(node.seq)):
                items = self.temp("elements")
                out.append(self.assign_stmt(items, iterable, node))
                iterable = self.ident(items, node)
            out.append(self.assign_stmt(var, self.lit(node, None), node))
        before = set(self.scope.assigned)
        self.scope.assigned.add(node.var)
        self.scope.loops += 1
        try:
            body = self.statements(node.body, None)
        finally:
            self.scope.loops -= 1
            self.scope.assigned = before
        if read_elsewhere:
            self.scope.assigned.add(node.var)
        loop = IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=iterable, binding_name=var, body=tuple(body), location=self.loc(node))
        return out + [self.stmt("loop", node, loop_stmt=loop)]

    def return_statement(self, node: N) -> list[IRStatement]:
        if self.scope.info is None and self.scope is self.module:
            self.refuse("UNSUPPORTED_CONSTRUCT", "return() en dehors d'une fonction.", node)
        if self.in_handler:
            self.refuse("UNSUPPORTED_CONSTRUCT", "return() dans un gestionnaire de tryCatch n'est pas pris en charge.", node)
        if len(node.args) > 1:
            self.refuse("UNSUPPORTED_CONSTRUCT", "return() prend une seule valeur : utilisez return(list(…)).", node)
        if not node.args or node.args[0].value is None:
            return self.sink(self.lit(node, None), "return", True, node)
        return self.statements(node.args[0].value, "return")

    def assignment(self, node: N, sink: str | None) -> list[IRStatement]:
        if node.op == "<<-":
            self.refuse("SUPERASSIGN_UNSUPPORTED", "<<- (affectation dans l'environnement englobant) n'est pas pris en charge : rendez la "
                        "valeur avec return() et affectez-la à l'appel.", node)
        target, value_node = node.target, node.value
        if target.kind in ("name", "str"):
            name = _target_name(target)
            if value_node.kind == "function":
                return self.local_function(name, value_node, node) + (
                    [] if sink in (None, "top") else self.sink(self.ident(self.scope.functions[name].python, node), sink, False, node))
            py = self.bind(name, target)
            out: list[IRStatement] = self.statements(value_node, "=" + py) if self.complex(value_node) else []
            if not out:
                pre, value = self.value_with_pre(value_node)
                out = pre + [self.assign_stmt(py, value, node)]
                if value_node.kind == "call" and value_node.fn.kind == "name":
                    info = self.lookup_function(value_node.fn.id)
                    if info is not None and info.returns_function is not None:
                        self.scope.closures[name] = info.returns_function
            self.scope.assigned.add(name)
            if sink in (None, "top"):
                return out
            return out + self.sink(self.ident(py, node), sink, False, node)
        base = _base_name(target)
        if base is None or base.kind not in ("name", "str"):
            self.refuse("UNSUPPORTED_CONSTRUCT", "Cible d'affectation non prise en charge.", node)
        name = _target_name(base)
        if name in self.scope.functions or (self.scope is self.module and name in self.top_functions):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} est une fonction : la traduction refuse de la modifier.", node)
        out = []
        if self.complex(value_node):
            tmp = self.temp("valeur")
            out += self.statements(value_node, "=" + tmp)
            value = self.ident(tmp, node)
        else:
            pre, value = self.value_with_pre(value_node)
            out += pre
            if sink not in (None, "top") and value.kind not in ("literal", "identifier"):
                tmp = self.temp("valeur")
                out.append(self.assign_stmt(tmp, value, node))
                value = self.ident(tmp, node)
        current = self.read_name(base)
        new_value = self.replace(target, value, node)
        py = self.bind(name, base)
        del current
        out.append(self.assign_stmt(py, new_value, node))
        self.scope.assigned.add(name)
        if sink in (None, "top"):
            return out
        return out + self.sink(value, sink, False, node)

    def replace(self, target: N, value: IRExpression, at: N) -> IRExpression:
        """The new value of the variable of target, once target takes value: x[i] <- v is x <- `[<-`(x, i, v)."""
        if target.kind in ("name", "str"):
            return value
        if target.kind == "index":
            indices = self.index_args(target)
            container = self.value(target.x)
            return self.replace(target.x, self.r("_r_set_index", target, container, *indices, value), at)
        if target.kind == "index2":
            indices = self.index_args(target)
            if len(indices) != 1:
                self.refuse("MATRIX_UNSUPPORTED", "x[[i]] <- v attend un seul indice.", target)
            return self.replace(target.x, self.r("_r_set2", target, self.value(target.x), indices[0], value), at)
        if target.kind == "dollar":
            return self.replace(target.x, self.r("_r_set_dollar", target, self.value(target.x), self.lit(target, target.name), value), at)
        if target.kind == "call":
            name = _call_name(target)
            helper = _REPLACEMENTS.get(name or "")
            if helper is None or len(target.args) != 1 or target.args[0].value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"La fonction de remplacement {name}<- n'est pas prise en charge (seule names(x) <- … l'est).",
                            target)
            inner = target.args[0].value
            return self.replace(inner, self.r(helper, target, self.value(inner), value), at)
        self.refuse("UNSUPPORTED_CONSTRUCT", "Cible d'affectation non prise en charge.", target)

    def complex(self, node: N) -> bool:
        """A value that needs statements: a block of several statements, an if whose branches are blocks, a switch, tryCatch…"""
        kind = node.kind
        if kind == "block":
            return len(node.body) != 1 or self.complex(node.body[0])
        if kind == "if":
            return self.complex(node.then) or (node.otherwise is not None and self.complex(node.otherwise)) or \
                any(n.kind == "assign" for n in _walk([node.then, node.otherwise], into_functions=False))
        if kind in ("for", "while", "repeat", "assign"):
            return True
        if kind == "paren":
            return self.complex(node.x)
        name = _call_name(node)
        if name in ("switch", "tryCatch", "try") and self.lookup_function(name) is None:
            return True
        return False

    def local_function(self, name: str, node: N, at: N) -> list[IRStatement]:
        if self.scope is self.module:
            self.refuse("FUNCTION_POSITION", f"La fonction {name} doit être définie au niveau supérieur du fichier.", at)
        info = self.scope.functions.get(name)
        if info is None:
            self.refuse("FUNCTION_POSITION", f"La fonction locale {name} doit être définie directement dans le corps de la fonction.", at)
        py = info.python
        fn = self.function(py, node, info, exported=False)
        self.functions.append(fn)
        self.scope.assigned.add(name)
        return [self.stmt("expression", at, expression=self.op("def", at, self.lit(at, fn.id)))]

    def function_value(self, node: N) -> tuple[list[IRStatement], IRExpression]:
        """An anonymous function: a lambda when its body is one expression, else a def written just before."""
        lam = self.lambda_(node)
        if lam is not None:
            return [], lam
        py = self.temp("_fn_")
        fn = self.function(py, node, None, exported=False)
        self.functions.append(fn)
        self.scope.names[f"\x00{py}"] = py
        return [self.stmt("expression", node, expression=self.op("def", node, self.lit(node, fn.id)))], self.ident(py, node)

    def lambda_(self, node: N) -> IRExpression | None:
        body = node.body
        while body.kind == "block" and len(body.body) == 1:
            body = body.body[0]
        if _call_name(body) == "return" and len(body.args) == 1 and body.args[0].value is not None:
            body = body.args[0].value
        if body.kind == "block" or self.complex(body):
            return None
        for n in _walk(body):
            if n.kind in ("assign", "function", "for", "while", "repeat", "block") or _call_name(n) in ("return", "tryCatch", "switch", "try"):
                return None
        if any(p == "..." for p, _d, _t in node.params):
            return None
        outer = self.scope
        scope = Scope(outer, None)
        params: list[IRExpression] = []
        for pname, default, tok in node.params:
            py = python_argument_name(pname)
            scope.names[pname] = py
            scope.locals_.add(pname)
            scope.assigned.add(pname)
            ident = self.ident(py, None)
            if default is not None:
                if not self.constant(default):
                    return None
                self.scope = outer
                ident = self.op("default", None, ident, self.value(default))
            params.append(ident)
        self.scope = scope
        try:
            value = self.value(body)
        finally:
            self.scope = outer
        return self.lam(params, value, node)

    # -- tryCatch, try, switch ---------------------------------------------------------------------------
    def handlers(self, node: N) -> tuple[N, dict[str, N], N | None]:
        expr = None
        handlers: dict[str, N] = {}
        final = None
        for arg in node.args:
            if arg.value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "tryCatch() : argument vide.", arg)
            if arg.name is None or arg.name == "expr":
                if expr is not None:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "tryCatch() : une seule expression à protéger.", arg)
                expr = arg.value
            elif arg.name in ("error", "warning"):
                handlers[arg.name] = arg.value
            elif arg.name == "finally":
                final = arg.value
            else:
                self.refuse("CONDITION_UNSUPPORTED", f"tryCatch(…, {arg.name} = …) : seules les conditions error et warning (et finally) sont "
                            "prises en charge.", arg)
        if expr is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", "tryCatch() sans expression.", node)
        return expr, handlers, final

    def try_catch(self, node: N, sink: str | None) -> list[IRStatement]:
        expr, handlers, final = self.handlers(node)
        before = set(self.scope.assigned)
        body = self.statements(expr, sink)
        self.scope.assigned = set(before)
        clauses = []
        for kind, error_class in (("warning", "_RWarning"), ("error", "_RError")):
            handler = handlers.get(kind)
            if handler is None:
                continue
            binding = self.temp("erreur" if kind == "error" else "avertissement")
            stmts = self.handler(handler, binding, sink, node)
            self.scope.assigned = set(before)
            union = IRType(id=f"t_{error_class}", name="union", kind="union", type_args=(_t(error_class),))
            clauses.append(self.stmt("exception", handler, exception_stmt=IRException(
                id=self.uid("exc"), action="try_catch", error_type=union, binding_name=binding, catch_body=tuple(stmts),
                location=self.loc(handler))))
        final_body = tuple(self.statements(final, None)) if final is not None else ()
        self.scope.assigned = before
        if sink and sink.startswith("="):
            self.scope.assigned.add(self.reverse_name(sink[1:]))
        return [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="try_catch", try_body=tuple(body),
                                                                       catch_body=tuple(clauses), finally_body=final_body,
                                                                       location=self.loc(node)))]

    def handler(self, handler: N, binding: str, sink: str | None, at: N) -> list[IRStatement]:
        """The body of a handler, run with the condition: inline when it is function(e) … without assignment, else called."""
        if handler.kind == "function" and len(handler.params) == 1 and handler.params[0][1] is None and handler.params[0][0] != "..." \
                and not any(n.kind in ("assign", "function") or _call_name(n) in ("return", "tryCatch") or n.kind in ("break", "next")
                            for n in _walk(handler.body)):
            pname = handler.params[0][0]
            saved = self.scope.names.get(pname, None)
            had = pname in self.scope.locals_
            was = pname in self.scope.assigned
            self.scope.names[pname] = binding
            self.scope.locals_.add(pname)
            self.scope.assigned.add(pname)
            self.in_handler = True
            try:
                return self.statements(handler.body, sink)
            finally:
                self.in_handler = False
                if saved is None:
                    del self.scope.names[pname]
                else:
                    self.scope.names[pname] = saved
                if not had:
                    self.scope.locals_.discard(pname)
                if not was:
                    self.scope.assigned.discard(pname)
        pre, fn = self.value_with_pre(handler)
        call = self.e("call", at, "", operands=(fn, self.ident(binding, at)), operator="fn")
        visible = True
        if handler.kind == "function":
            vis = self.visibility(handler.body, self.visible_infos())
            visible = True if vis == "visible" else False if vis == "invisible" else None  # type: ignore[assignment]
        return pre + self.sink(call, sink, visible, at)

    def try_statement(self, node: N, sink: str | None) -> list[IRStatement]:
        if sink not in (None, "top"):
            self.refuse("CONDITION_UNSUPPORTED", "La valeur de try() (objet « try-error ») n'est pas prise en charge : utilisez tryCatch().", node)
        expr = None
        silent: IRExpression = self.lit(node, False)
        for arg in node.args:
            if arg.value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "try() : argument vide.", arg)
            if arg.name in (None, "expr") and expr is None:
                expr = arg.value
            elif arg.name == "silent":
                silent = self.value(arg.value)
            else:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"try() : argument {arg.name} non pris en charge.", arg)
        if expr is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", "try() sans expression.", node)
        before = set(self.scope.assigned)
        body = self.statements(expr, sink)
        self.scope.assigned = before
        binding = self.temp("erreur")
        report = self.stmt("expression", node, expression=self.r("_r_try_message", node, self.ident(binding, node), silent))
        union = IRType(id="t__RError", name="union", kind="union", type_args=(_t("_RError"),))
        clause = self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="try_catch", error_type=union,
                                                                         binding_name=binding, catch_body=(report,)))
        return [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="try_catch", try_body=tuple(body),
                                                                       catch_body=(clause,), location=self.loc(node)))]

    def switch(self, node: N, sink: str | None) -> list[IRStatement]:
        if not node.args or node.args[0].value is None or node.args[0].name not in (None, "EXPR"):
            self.refuse("UNSUPPORTED_CONSTRUCT", "switch() : expression attendue en premier argument.", node)
        subject = self.value(node.args[0].value)
        alternatives = node.args[1:]
        branches: list[N] = []
        names: list[list[str]] = []
        positions: list[int | None] = []
        pending: list[str] = []
        default = -1
        unnamed: list[N] = []
        for alt in alternatives:
            if alt.value is None:
                if alt.name is None:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "switch() : alternative vide sans nom.", alt)
                pending.append(alt.name)
                positions.append(None)
                continue
            if alt.name is None:
                unnamed.append(alt.value)
                if default < 0:
                    default = len(branches)
            branches.append(alt.value)
            names.append(pending + ([alt.name] if alt.name is not None else []))
            pending = []
            positions.append(len(branches) - 1)
        default_value: IRExpression = self.lit(node, default)
        if alternatives and all(alt.name is None for alt in alternatives):
            default_value = self.lit(node, "numeric EXPR required for 'switch' without named alternatives")
        elif len(unnamed) > 1:
            default_value = self.lit(node, f"duplicate 'switch' defaults: '{deparse(unnamed[0])}' and '{deparse(unnamed[1])}'")
        key = self.temp("branche")
        table = self.op("tuple", node, *(self.op("tuple", node, *(self.lit(node, n) for n in group)) for group in names))
        where = self.op("tuple", node, *(self.lit(node, p) for p in positions))
        out = [self.assign_stmt(key, self.r("_r_switch", node, subject, table, where, default_value), node)]
        before = set(self.scope.assigned)
        results = []
        alternate: list[IRStatement] = self.null_sink(sink, node)
        for index in reversed(range(len(branches))):
            self.scope.assigned = set(before)
            consequent = self.statements(branches[index], sink)
            results.append(set(self.scope.assigned))
            test = self.e("binary", node, "==", operands=(self.ident(key, node), self.lit(node, index)), operator="==")
            cond = IRCondition(id=self.uid("cond"), test=test, consequent=tuple(consequent), alternate=tuple(alternate))
            alternate = [self.stmt("condition", node, condition_stmt=cond)]
        self.scope.assigned = before
        if sink and sink.startswith("="):
            self.scope.assigned.add(self.reverse_name(sink[1:]))
        return out + alternate

    # -- expressions ----------------------------------------------------------------------------------------
    def value_with_pre(self, node: N) -> tuple[list[IRStatement], IRExpression]:
        """A value; the def of an anonymous function written in it goes to self.pending, which statements() puts first."""
        return [], self.value(node)

    def value(self, node: N) -> IRExpression:
        kind = node.kind
        if kind == "num":
            return self.lit(node, float(node.value))
        if kind == "int":
            return self.lit(node, int(node.value))
        if kind == "str":
            return self.lit(node, node.value)
        if kind == "const":
            return self.constant_value(node)
        if kind == "name":
            return self.read_name(node)
        if kind == "paren":
            return self.value(node.x)
        if kind == "unary":
            if node.op == "-" and node.x.kind in ("num", "int"):
                return self.lit(node, -float(node.x.value) if node.x.kind == "num" else -int(node.x.value))
            helper = {"-": "_r_neg", "+": "_r_pos", "!": "_r_not"}[node.op]
            return self.r(helper, node, self.value(node.x))
        if kind == "binary":
            return self.binary(node)
        if kind == "call":
            return self.call(node)
        if kind == "index":
            return self.r("_r_index", node, self.value(node.x), *self.index_args(node))
        if kind == "index2":
            indices = self.index_args(node)
            if len(indices) != 1:
                self.refuse("MATRIX_UNSUPPORTED", "x[[i]] attend un seul indice.", node)
            return self.r("_r_get2", node, self.value(node.x), indices[0])
        if kind == "dollar":
            return self.r("_r_dollar", node, self.value(node.x), self.lit(node, node.name))
        if kind == "function":
            pre, value = self.function_value(node)
            self.pending.extend(pre)
            return value
        if kind == "if":
            if self.complex(node):
                self.refuse("UNSUPPORTED_CONSTRUCT", "if … else dont les branches sont des blocs, au milieu d'une expression : affectez d'abord "
                            "son résultat à une variable.", node)
            test = self.r("_r_if", node.cond, self.value(node.cond))
            then = self.value(node.then)
            otherwise = self.value(node.otherwise) if node.otherwise is not None else self.lit(node, None)
            return self.e("conditional", node, "", operands=(test, then, otherwise))
        if kind == "block":
            if len(node.body) == 1:
                return self.value(node.body[0])
            if not node.body:
                return self.lit(node, None)
            self.refuse("UNSUPPORTED_CONSTRUCT", "Bloc { … } de plusieurs instructions au milieu d'une expression : affectez d'abord son "
                        "résultat à une variable.", node)
        if kind == "assign":
            simple = node.target.kind == "name" and node.op == "<-" and node.value.kind != "function" and not self.complex(node.value)
            if simple and not self.in_thunk:
                value = self.value(node.value)
                py = self.bind(node.target.id, node.target)
                self.scope.assigned.add(node.target.id)
                return self.op("walrus", node, self.ident(py, node), value)
            self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation au milieu d'une expression : écrivez-la sur sa propre ligne.", node)
        if kind in ("for", "while", "repeat", "break", "next"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} au milieu d'une expression n'est pas pris en charge.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Construction R non prise en charge : {kind}.", node)

    def constant_value(self, node: N) -> IRExpression:
        value = node.value
        if value in ("TRUE", "FALSE"):
            return self.lit(node, value == "TRUE")
        if value == "NULL":
            return self.lit(node, None)
        return self.ident({"NA": "_NA", "NA_integer_": "_NA_int", "NA_real_": "_NA_real", "NA_character_": "_NA_chr", "Inf": "_R_INF",
                           "NaN": "_R_NAN"}[value], node)

    def binary(self, node: N) -> IRExpression:
        op = node.op
        if op in ("&&", "||"):
            left = self.value(node.left)
            self.in_thunk += 1
            try:
                right = self.value(node.right)
            finally:
                self.in_thunk -= 1
            return self.r("_r_and" if op == "&&" else "_r_or", node, left, self.thunk(right, node))
        helper = _BINARY.get(op)
        if helper is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"L'opérateur {op} n'est pas pris en charge.", node)
        return self.r(helper, node, self.value(node.left), self.value(node.right))

    def index_args(self, node: N) -> list[IRExpression]:
        out = []
        for arg in node.args:
            if arg.name is not None:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Argument nommé {arg.name} dans un indice non pris en charge.", arg)
            if arg.value is None:
                if len(node.args) == 1:
                    return []
                self.refuse("MATRIX_UNSUPPORTED", "Indice vide (x[, j]) : les matrices ne sont pas prises en charge.", arg)
            out.append(self.value(arg.value))
        if len(out) > 1:
            self.refuse("MATRIX_UNSUPPORTED", "Plusieurs indices (x[i, j]) : les matrices ne sont pas prises en charge.", node)
        return out

    # -- calls ----------------------------------------------------------------------------------------------
    def call(self, node: N) -> IRExpression:
        fn = node.fn
        if fn.kind in ("name", "str"):
            name = fn.id if fn.kind == "name" else fn.value
            if fn.kind == "name" and fn.namespace not in (None, "base", "stats", "utils"):
                self.refuse("PACKAGE_UNSUPPORTED", f"{fn.namespace}::{name} : seuls les paquets de base de R sont pris en charge.", node)
            info = self.lookup_function(name)
            if info is not None:
                if self.scope is self.module:
                    self.require_defined(name, node)
                if name in self.imported and name not in self.top_functions and self.variable_scope(name) is None:
                    self.use_import(name, node)
                return self.user_call(info, node)
            scope = self.variable_scope(name)
            if scope is not None:
                # R calls the first *function* it finds under that name: the variable when it holds one, else the function of
                # R of the same name.
                variable = self.read_name(fn)
                fallback: IRExpression | None = None
                if name in self.top_functions or name in self.imported:
                    self.refuse("NAME_CLASH", f"{name} est à la fois une variable locale et une fonction du programme : R appellerait la "
                                "fonction quand la variable ne contient pas de fonction. Renommez la variable.", node)
                if name in _SPECIAL:
                    self.refuse("NAME_CLASH", f"{name} est à la fois une variable du programme et une fonction de R : renommez la variable.",
                                node)
                elif name in BUILTINS:
                    fallback = self.builtin_call(name, BUILTINS[name], node)
                if fallback is None:
                    known = scope.functions.get(name) is not None
                    return self.value_call(variable if known else self.r("_r_callable", node, variable, self.lit(node, name)), node)
                test = self.r("_r_is_function", node, variable)
                return self.e("conditional", node, "", operands=(test, self.value_call(variable, node), fallback))
            if name in _SPECIAL:
                return self.special(name, node)
            if name in BUILTINS:
                return self.builtin_call(name, BUILTINS[name], node)
            if name in OPERATORS:
                return self.builtin_call(name, Builtin(OPERATORS[name], ("e1", "e2")), node)
            if name in REFUSED:
                code, reason = REFUSED[name]
                self.refuse(code, f"{reason} ({name}).", node)
            self.refuse("UNSUPPORTED_FUNCTION", f"Fonction R non prise en charge par la traduction : {name}().", node)
        return self.value_call(self.r("_r_callable", node, self.value(fn)), node)

    def special(self, name: str, node: N) -> IRExpression:
        if name == "invisible":
            if not node.args:
                return self.lit(node, None)
            if node.args[0].value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "invisible() : argument vide.", node)
            return self.value(node.args[0].value)
        if name == "suppressWarnings":
            if len(node.args) != 1 or node.args[0].value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "suppressWarnings() attend une expression.", node)
            inner = node.args[0].value
            if any(n.kind == "assign" for n in _walk(inner, into_functions=False)):
                self.refuse("UNSUPPORTED_CONSTRUCT", "suppressWarnings() autour d'une affectation : affectez son résultat (x <- "
                            "suppressWarnings(…)).", node)
            return self.r("_r_suppressWarnings", node, self.thunk(self.value(inner), node))
        if name == "stopifnot":
            checks = []
            for arg in node.args:
                if arg.value is None:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "stopifnot() : argument vide.", arg)
                text = arg.name if arg.name is not None else deparse(arg.value)
                checks.append(self.op("tuple", arg, self.lit(arg, text), self.value(arg.value), self.lit(arg, arg.name is not None)))
            return self.r("_r_stopifnot", node, *checks)
        if name == "tryCatch":
            expr, handlers, final = self.handlers(node)
            for n in _walk([expr, final] if final is not None else [expr], into_functions=False):
                if n.kind in ("assign", "for", "while", "repeat") or _call_name(n) == "return":
                    self.refuse("UNSUPPORTED_CONSTRUCT", "tryCatch() au milieu d'une expression avec des affectations ou des boucles : "
                                "affectez son résultat (x <- tryCatch(…)) ou écrivez-le comme instruction.", node)
            args = [self.thunk(self.value(expr), node)]
            for kind in ("error", "warning"):
                if kind in handlers:
                    args.append(self.kw(kind, self.value(handlers[kind]), node))
            if final is not None:
                args.append(self.kw("finally_", self.thunk(self.value(final), node), node))
            return self.r("_r_try", node, *args)
        if name == "return":
            self.refuse("UNSUPPORTED_CONSTRUCT", "return() au milieu d'une expression n'est pas pris en charge.", node)
        if name == "switch":
            self.refuse("UNSUPPORTED_CONSTRUCT", "switch() au milieu d'une expression : affectez son résultat (x <- switch(…)) ou "
                        "écrivez-le comme instruction.", node)
        if name == "try":
            self.refuse("CONDITION_UNSUPPORTED", "La valeur de try() n'est pas prise en charge : utilisez tryCatch().", node)
        if name == "function":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Construction non prise en charge.", node)
        self.refuse("SOURCE_POSITION", f"{name}() n'est pris en charge qu'au niveau supérieur du fichier.", node)

    def argument_value(self, arg: Arg) -> list[IRExpression]:
        """The value of an argument; ... gives the extra arguments of the function being written (*dots)."""
        assert arg.value is not None
        if arg.value.kind == "name" and arg.value.id == "...":
            if self.scope.dots is None:
                self.refuse("DOTS_UNSUPPORTED", "... utilisé dans une fonction qui n'a pas de paramètre ... .", arg)
            return [self.op("star", arg, self.ident(self.scope.dots, arg))]
        return [self.value(arg.value)]

    def match(self, params: list[str], args: list[Arg], what: str, at: N) -> tuple[dict[str, Arg], list[Arg]]:
        """R's matching of arguments: exact names, then unique prefixes (before ...), then positions. Returns the arguments of
        each parameter and those that go to ... (in their order)."""
        formals = [p.lstrip("!") for p in params]
        dots = "..." in formals
        before_dots = formals[:formals.index("...")] if dots else formals
        matched: dict[str, Arg] = {}
        extras: list[Arg] = []
        named_extra: set[int] = set()
        for index, arg in enumerate(args):
            if arg.value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Argument vide dans l'appel de {what}().", arg)
            if arg.name is None:
                continue
            if arg.name in formals and arg.name != "...":
                if arg.name in matched:
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"{what}() : l'argument {arg.name} est donné deux fois.", arg)
                matched[arg.name] = arg
                continue
            partial = [p for p in before_dots if p.startswith(arg.name) and p not in matched]
            if len(partial) == 1:
                matched[partial[0]] = arg
                continue
            if dots:
                named_extra.add(index)
                continue
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{what}() n'a pas d'argument {arg.name}.", arg)
        free = [p for p in before_dots if p not in matched]
        for index, arg in enumerate(args):
            if arg.name is not None and index not in named_extra:
                continue
            spread = arg.value is not None and arg.value.kind == "name" and arg.value.id == "..."
            if spread and not dots:
                self.refuse("DOTS_UNSUPPORTED", f"... passé à {what}(), qui n'a pas de paramètre ... : non pris en charge.", arg)
            if arg.name is None and free and not spread:
                matched[free.pop(0)] = arg
                continue
            if not dots:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Trop d'arguments pour {what}().", arg)
            extras.append(arg)
        for p in params:
            if p.startswith("!") and p[1:] in matched:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"L'argument {p[1:]} de {what}() n'est pas pris en charge.", matched[p[1:]])
        return matched, extras

    def builtin_call(self, name: str, spec: Builtin, node: N) -> IRExpression:
        matched, extras = self.match(list(spec.params), node.args, name, node)
        formals = [p.lstrip("!") for p in spec.params]
        dots_at = formals.index("...") if "..." in formals else None
        self.check_builtin(name, matched, node)
        args: list[IRExpression] = []
        keywords: list[IRExpression] = []
        positional = True
        for index, p in enumerate(formals):
            if p == "...":
                positional = False
                continue
            arg = matched.get(p)
            if arg is None:
                if dots_at is not None and index < dots_at and extras:
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"{name}() : l'argument {p} doit être donné.", node)
                positional = False
                continue
            value = self.callable_value(arg, name, p) if p in ("FUN", "f", "what") else self.argument_value(arg)[0]
            if positional and (dots_at is None or index < dots_at):
                args.append(value)
            else:
                keywords.append(self.kw(python_argument_name(p), value, arg))
        extra_values = self.extra_arguments(name, spec, extras)
        return self.r(spec.helper, node, *args, *extra_values, *keywords)

    def extra_arguments(self, name: str, spec: Builtin, extras: list[Arg]) -> list[IRExpression]:
        out: list[IRExpression] = []
        named = [a for a in extras if a.name is not None]
        as_keywords = spec.pass_names or (name in ("c", "list") and named and all(
            a.name.isidentifier() and not a.name.startswith("_") and python_argument_name(str(a.name)) == a.name for a in named)  # type: ignore[union-attr]
            and all(a.name is not None for a in extras[extras.index(named[0]):]))
        positional = [a for a in extras if a.name is None or not as_keywords]
        for arg in positional:
            values = self.argument_value(arg)
            if arg.name is not None:
                out.append(self.r("_RArg", arg, self.lit(arg, arg.name), values[0]))
            else:
                out.extend(values)
        if as_keywords:
            for arg in named:
                assert arg.name is not None
                out.append(self.kw(python_argument_name(arg.name) if spec.pass_names else arg.name, self.argument_value(arg)[0], arg))
        return out

    def check_builtin(self, name: str, matched: dict[str, Arg], node: N) -> None:
        if name in ("sub", "gsub", "grepl", "grep", "strsplit"):
            key = "split" if name == "strsplit" else "pattern"
            arg = matched.get(key)
            if name == "strsplit" and arg is not None and arg.value is not None and arg.value.kind == "const" and arg.value.value == "NULL":
                return
            if arg is None or arg.value is None or arg.value.kind != "str":
                self.refuse("REGEX_UNSUPPORTED", f"{name}() : le motif doit être une chaîne écrite dans le code (la traduction vérifie qu'elle "
                            "sait le reproduire).", node)
            pattern = arg.value.value
            fixed = matched.get("fixed")
            perl = matched.get("perl")
            literal = fixed is not None and fixed.value is not None and fixed.value.kind == "const" and fixed.value.value == "TRUE"
            is_perl = perl is not None and perl.value is not None and perl.value.kind == "const" and perl.value.value == "TRUE"
            if (fixed is not None and not literal and not (fixed.value is not None and fixed.value.kind == "const")) or \
                    (perl is not None and not (perl.value is not None and perl.value.kind == "const")):
                self.refuse("REGEX_UNSUPPORTED", f"{name}() : fixed et perl doivent valoir TRUE ou FALSE dans le code.", node)
            if not literal and pattern:
                self.check_regex(pattern, is_perl, node)
        if name in ("cat", "writeLines"):
            target = matched.get("file" if name == "cat" else "con")
            if target is not None and not (target.value is not None and _call_name(target.value) in ("stderr", "stdout")
                                           or target.value is not None and target.value.kind == "str" and target.value.value == ""):
                self.refuse("IO_UNSUPPORTED", f"{name}(…, file = …) : seuls stdout() et stderr() sont pris en charge.", node)
        if name == "formatC":
            fmt = matched.get("format")
            x = matched.get("x")
            text = x is not None and x.value is not None and (x.value.kind == "str" or _call_name(x.value) == "c" and all(
                a.value is not None and a.value.kind == "str" for a in x.value.args))
            if fmt is None and text:
                return  # strings: format "s", the default of R for a character vector
            if fmt is None or fmt.value is None or fmt.value.kind != "str" or fmt.value.value not in ("d", "f", "e", "E", "g", "G", "s"):
                self.refuse("UNSUPPORTED_CONSTRUCT", "formatC() : format = \"d\", \"f\", \"e\", \"g\" ou \"s\" doit être écrit dans le code.",
                            node)
            if fmt.value.value in ("f", "e", "E", "g", "G") and "digits" not in matched:
                self.refuse("UNSUPPORTED_CONSTRUCT", "formatC() : digits doit être donné avec format = \"f\", \"e\" ou \"g\".", node)
        if name in ("sprintf",):
            fmt = matched.get("fmt")
            if fmt is not None and fmt.value is not None and fmt.value.kind == "str" and "%a" in fmt.value.value:
                self.refuse("UNSUPPORTED_CONSTRUCT", "sprintf() : le format %a n'est pas pris en charge.", node)

    def check_regex(self, pattern: str, perl: bool, at: N) -> None:
        from languages.python.rrt import _RError, _r_regex
        if not perl:
            depth = 0
            escaped = False
            for char in pattern:
                if escaped:
                    escaped = False
                    if char.isdigit():
                        self.refuse("REGEX_UNSUPPORTED", "Référence arrière (\\\\1) dans un motif : non prise en charge.", at)
                    continue
                if char == "\\":
                    escaped = True
                elif char == "[":
                    depth += 1
                elif char == "]" and depth:
                    depth -= 1
                elif char == "|" and not depth:
                    self.refuse("REGEX_UNSUPPORTED", "Alternative (|) dans une expression régulière étendue de R : R choisit la "
                                "correspondance la plus longue, Python la première. Utilisez perl = TRUE.", at)
        for bad in ("(?", "\\<", "\\>", "[[:upper:]]", "[[:lower:]]", "[[:print:]]", "[[:graph:]]"):
            if bad in pattern:
                self.refuse("REGEX_UNSUPPORTED", f"Motif non pris en charge par la traduction : {bad}.", at)
        try:
            _r_regex(pattern, False, False, perl)
        except _RError as exc:
            self.refuse("REGEX_UNSUPPORTED", f"Motif non pris en charge : {exc.message}", at)

    def callable_value(self, arg: Arg, name: str, param: str) -> IRExpression:
        """The function given to lapply, sapply, Reduce…: a function of the program, of R, an anonymous function, or its name."""
        assert arg.value is not None
        node = arg.value
        if node.kind == "str":
            fake = N("name", node, id=node.value, namespace=None, quoted=True)
            return self.read_name(fake)
        return self.value(node)

    def user_call(self, info: FnInfo, node: N) -> IRExpression:
        """A call to a function of the program: R's matching of the arguments, written as a Python call."""
        matched, extras = self.match(info.params, node.args, info.name, node)
        dots = "..." in info.params
        formals = info.params
        dots_at = formals.index("...") if dots else None
        self.check_lazy(info, node)
        for p in formals:
            if p != "..." and p not in matched and info.defaults.get(p) is None:
                self.refuse("MISSING_ARGUMENT", f"{info.name}() est appelée sans l'argument {p}, qui n'a pas de valeur par défaut : R ne "
                            "s'arrêterait que si la fonction l'utilise.", node)
        args: list[IRExpression] = []
        keywords: list[IRExpression] = []
        positional = True
        for index, p in enumerate(formals):
            if p == "...":
                positional = False
                continue
            arg = matched.get(p)
            if dots_at is not None and index < dots_at:
                args.append(self.argument_value(arg)[0] if arg is not None else self.ident("_R_MISSING", node))
                continue
            if arg is None:
                positional = False
                continue
            value = self.argument_value(arg)[0]
            if positional:
                args.append(value)
            else:
                keywords.append(self.kw(python_argument_name(p), value, arg))
        for arg in extras:
            values = self.argument_value(arg)
            if arg.name is not None:
                args.append(self.r("_RArg", arg, self.lit(arg, arg.name), values[0]))
            else:
                args.extend(values)
        callee = self.ident(info.python, node)
        return self.e("call", node, info.python, operands=(callee, *args, *keywords), operator="fn")

    def check_lazy(self, info: FnInfo, node: N) -> None:
        """R evaluates an argument when the function first uses it; Python before the call. The two orders are the same when
        the arguments cannot write or stop the program, or when the function uses such an argument first."""
        infos = self.all_functions()
        effectful = [a for a in node.args if a.value is not None and self.effectful(a.value, infos)]
        if not effectful:
            return
        matched, _extras = self.match(info.params, node.args, info.name, node)
        param_of = {id(arg): p for p, arg in matched.items()}
        if len(effectful) > 1:
            self.refuse("LAZY_ARGUMENT", f"Plusieurs arguments de {info.name}() affichent ou arrêtent le programme : R les évaluerait dans "
                        "l'ordre où la fonction les utilise. Affectez-les d'abord à des variables.", node)
        param = param_of.get(id(effectful[0]))
        forced = info.forced_first if info.forced_first else self.forced_first(info.node)
        if param is None or param not in forced:
            self.refuse("LAZY_ARGUMENT", f"Un argument de {info.name}() affiche ou arrête le programme, et la fonction ne l'utilise pas dès "
                        "sa première instruction : R ne l'évaluerait qu'à ce moment-là. Affectez-le d'abord à une variable.", node)

    def value_call(self, callee: IRExpression, node: N) -> IRExpression:
        """A call to a function held by a variable (a parameter, a closure): positional and named (Python keywords) arguments."""
        args: list[IRExpression] = []
        keywords: list[IRExpression] = []
        for arg in node.args:
            if arg.value is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Argument vide dans un appel.", arg)
            if arg.name is not None:
                keywords.append(self.kw(python_argument_name(arg.name), self.argument_value(arg)[0], arg))
            else:
                if keywords:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "Argument sans nom après un argument nommé, dans l'appel d'une fonction dont la "
                                "définition n'est pas connue ici.", arg)
                args.extend(self.argument_value(arg))
        return self.e("call", node, "", operands=(callee, *args, *keywords), operator="fn")
