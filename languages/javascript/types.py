"""Infer the TypeScript types of a JavaScript module, deterministically.

TypeScript in strict mode needs a type for every parameter (`noImplicitAny`); it infers the
rest itself. This module gives each parameter the type established by, in order:

1. its JSDoc `@param` (already in the IR, read by the parser);
2. its default value (`b = 2` -> number);
3. how the function body uses it (`a * 2`, `a < 3`, `a.push(1)`, `Math.sqrt(a)`, `a === "x"`...);
4. the arguments of the calls made in the module (`f(1)` -> number), and in a project, in the
   modules that import the function (`infer_project`).

When these sources disagree, or when none decides between two types (`a + 1` may add numbers
or join texts), the translation is blocked with TYPE_REQUIRED and asks for a JSDoc comment.
Nothing is guessed. A parameter that is only passed through (printed, compared, returned)
becomes `unknown`, which is what JavaScript accepts.

Return types are written only when every returned value has a known type: TypeScript infers
the others, but cannot for a function used in its own return expressions (recursion).
The types change nothing at run time: TypeScript erases them, so the program stays the
JavaScript program, and `tsc --strict` checks that the inferred types are consistent.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRExpression, IRFunction, IRModule, IRParameter, IRStatement, IRType, generate_stable_id

NUMBER, STRING, BOOL, NULL, VOID, UNKNOWN = "number", "string", "bool", "null", "void", "unknown"

# Results of the global functions and members the subset uses.
_NUMBER_CALLS = {"Number", "parseInt", "parseFloat"} | {f"Math.{m}" for m in (
    "abs", "acos", "asin", "atan", "atan2", "cbrt", "ceil", "cos", "exp", "floor", "hypot", "log", "log10", "log2",
    "max", "min", "pow", "random", "round", "sign", "sin", "sqrt", "tan", "trunc",
)}
_STRING_METHODS = {"toUpperCase", "toLowerCase", "trim", "trimStart", "trimEnd", "toString", "charAt", "slice", "substring",
                   "repeat", "padStart", "padEnd", "toFixed", "join", "concat", "at"}
_BOOL_CALLS = {"Boolean", "isNaN", "isFinite", "Number.isInteger", "Number.isFinite", "Number.isNaN", "Array.isArray"}
_NUMBER_OPERATORS = {"-", "*", "/", "%", "**"}
_COMPARISONS = {"<", "<=", ">", ">="}
_EQUALITY = {"===", "!==", "==", "!="}

# A function seen from another module: the types of its parameters, and of its result.
Signature = tuple[tuple["str | None", ...], "str | None"]
_UNSEEN: Signature = ((), None)
_PENDING = "pending"


def array_of(item: str) -> str:
    return f"{item}[]"


def item_of(kind: str | None) -> str | None:
    if kind is None:
        return None
    if kind == STRING:
        return STRING
    return kind[:-2] if kind.endswith("[]") else None


def union(kinds: Iterable[str | None]) -> str | None:
    """One type for several values: None when one is unknown."""
    found: list[str] = []
    for kind in kinds:
        if kind is None:
            return None
        for part in kind.split(" | "):
            if part not in found:
                found.append(part)
    if not found:
        return None
    return " | ".join(sorted(found, key=lambda k: (k in (NULL, "undefined"), k)))


def to_ir(kind: str, owner: str, path: str) -> IRType:
    def make(name: str, kind_: str, args: tuple[IRType, ...] = ()) -> IRType:
        return IRType(id=generate_stable_id("type", f"js-infer:{owner}:{name}", path), name=name, kind=kind_, type_args=args)

    if " | " in kind:
        parts = tuple(to_ir(p, owner, path) for p in kind.split(" | "))
        return make(kind, "union", parts)
    if kind.endswith("[]"):
        return make("array", "generic", (to_ir(kind[:-2], owner, path),))
    return make(kind, "primitive" if kind != UNKNOWN else "unknown")


def from_ir(ir_type: IRType | None) -> str | None:
    if ir_type is None:
        return None
    if ir_type.name == "array" and len(ir_type.type_args) == 1:
        inner = from_ir(ir_type.type_args[0])
        return array_of(inner) if inner else None
    if ir_type.kind == "union":
        return union(from_ir(t) for t in ir_type.type_args)
    return {"number": NUMBER, "int": NUMBER, "float": NUMBER, "string": STRING, "bool": BOOL, "null": NULL, "void": VOID,
            "unknown": UNKNOWN}.get(ir_type.name)


@dataclass
class _Parameter:
    function: str
    name: str
    declared: str | None
    hints: dict[str, list[str]] = field(default_factory=dict)  # type -> where it comes from
    needed: list[str] = field(default_factory=list)  # uses that need a concrete type

    def hint(self, kind: str | None, reason: str) -> None:
        if kind is not None and kind != UNKNOWN:
            self.hints.setdefault(kind, []).append(reason)


class _Inference:
    def __init__(self, module: IRModule, imported: Mapping[str, Signature] | None = None,
                 callers: Mapping[str, list[tuple[str | None, ...]]] | None = None) -> None:
        self.module = module
        self.imported = dict(imported or {})  # local name -> signature of the imported function
        self.callers = dict(callers or {})  # exported function -> argument types of the calls from other modules
        self.outgoing: list[tuple[str, tuple[str | None, ...]]] = []  # calls to imported functions, last pass
        self.functions = {f.name: f for f in module.functions}
        self.params: dict[tuple[str, str], _Parameter] = {}
        self.returns: dict[str, str | None] = {}
        self.globals: dict[str, str | None] = {}
        self.locals: dict[str, dict[str, str | None]] = {}  # function -> local name -> inferred type of an empty start value
        self.starts: dict[str, str | None] = {}  # those of the function being read
        self.diagnostics: list[Diagnostic] = []
        self.refusals: list[Diagnostic] = []  # operations TypeScript rejects, found in the last pass
        self.previous: dict[tuple[str, str], str | None] = {}  # parameter types found by the previous pass

    # -- types of parameters ------------------------------------------------------------------
    def type_of_parameter(self, fn: str, name: str) -> str | None:
        param = self.params[(fn, name)]
        if param.declared:
            return param.declared
        if len(param.hints) == 1:
            return next(iter(param.hints))
        return None

    def run(self) -> tuple[IRModule, list[Diagnostic]]:
        for fn in self.module.functions:
            for p in fn.parameters:
                declared = from_ir(p.type_ref)
                if declared is None and p.default_value is not None:
                    declared = self._literal(p.default_value)
                self.params[(fn.name, p.name)] = _Parameter(fn.name, p.name, declared)
            self.returns[fn.name] = from_ir(fn.return_type)
        for _ in range(6):  # each pass can type what the previous one found; the module is small
            before = (self._snapshot(), dict(self.returns), dict(self.globals))
            self.previous = before[0]  # read until this pass finds the calls again
            for param in self.params.values():
                param.hints.clear()
                param.needed.clear()
            self.refusals = []
            self.outgoing = []
            for name, calls in self.callers.items():
                function = self.functions.get(name)
                if function is None:
                    continue
                for arg_types in calls:
                    for p, kind in zip(function.parameters, arg_types):
                        self.params[(name, p.name)].hint(kind, f"appel {name}() depuis un autre module")
            self._module_scope()
            for fn in self.module.functions:
                self._function(fn)
            if (self._snapshot(), self.returns, self.globals) == before:
                break
        return self._apply()

    def _current(self, fn: str, name: str) -> str | None:
        """The type of a parameter while a pass runs: calls read later in the pass count too."""
        return self.type_of_parameter(fn, name) or self.previous.get((fn, name))

    def _snapshot(self) -> dict[tuple[str, str], str | None]:
        return {key: self.type_of_parameter(*key) for key in self.params}

    def _module_scope(self) -> None:
        env: dict[str, str | None] = {}
        for const in self.module.constants:
            env[const.name] = from_ir(const.type_ref) or self.expr(const.value, env, None)
        for var in self.module.variables:
            env[var.name] = from_ir(var.type_ref) or (self.expr(var.initializer, env, None) if var.initializer else None)
        self.globals = env
        self.starts = {}
        self._block(self.module.statements, dict(env), None, self.starts)

    def _function(self, fn: IRFunction) -> None:
        env = dict(self.globals)
        for p in fn.parameters:
            env[p.name] = self._current(fn.name, p.name)
        returned: list[str | None] = []
        starts = self.starts = dict(self.locals.get(fn.name, {}))  # what the previous pass found
        self._block(fn.body, env, fn.name, starts, returned)
        self.locals[fn.name] = starts
        if from_ir(fn.return_type) is not None:
            return
        if not returned:
            self.returns[fn.name] = VOID
            return
        kinds = [k for k in returned if k != _PENDING]
        if not kinds:
            return  # only recursive calls: nothing to deduce the type from
        if _may_complete(fn.body):
            kinds.append("undefined")
        self.returns[fn.name] = union(kinds)

    # -- statements ------------------------------------------------------------------------------
    def _block(self, stmts: tuple[IRStatement, ...], env: dict[str, str | None], fn: str | None,
               starts: dict[str, str | None], returned: list[str | None] | None = None) -> None:
        for stmt in stmts:
            self._stmt(stmt, env, fn, starts, returned if returned is not None else [])

    def _stmt(self, stmt: IRStatement, env: dict[str, str | None], fn: str | None,
              starts: dict[str, str | None], returned: list[str | None]) -> None:
        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            v = stmt.variable_decl
            declared = from_ir(v.type_ref)
            value = self.expr(v.initializer, env, fn) if v.initializer is not None else None
            if declared is None and v.initializer is not None and _empty_start(v.initializer):
                starts.setdefault(v.name, None)
                env[v.name] = starts.get(v.name)
            else:
                env[v.name] = declared or value
        elif stmt.kind == "assignment" and stmt.target is not None and stmt.expression is not None:
            value = self.expr(stmt.expression, env, fn)
            target = stmt.target
            op = stmt.operator or "="
            if op in ("++", "--") or op[:-1] in _NUMBER_OPERATORS:
                self._need(target, NUMBER, env, fn, f"opérateur {op}")
                self.expr(target, env, fn)
            elif op == "+=":
                if value == NUMBER:
                    self._need(target, None, env, fn, "opérateur +=")
                self.expr(target, env, fn)
            elif target.kind == "identifier":
                if target.raw in starts:
                    self._start(starts, env, target.raw, value, target)
                elif (fn, target.raw) in self.params:
                    self._param(fn, target.raw).hint(value, "valeur affectée")
            elif target.kind == "index" and len(target.operands) == 2:
                base, index = target.operands
                self._need(index, NUMBER, env, fn, "index")
                if base.kind == "identifier" and base.raw in starts and value is not None:
                    self._start(starts, env, base.raw, array_of(value), base)
                else:
                    self._need(base, array_of(value) if value else None, env, fn, "écriture dans un tableau")
            else:
                self.expr(target, env, fn)
        elif stmt.kind == "expression" and stmt.expression is not None:
            self.expr(stmt.expression, env, fn)
        elif stmt.kind == "return" and stmt.return_stmt is not None:
            returning = stmt.return_stmt.value
            if returning is None:
                returned.append("undefined")
            else:
                kind = self.expr(returning, env, fn)
                if kind is None and returning.kind == "call" and returning.callee in self.functions and returning.operands[0].kind == "identifier":
                    kind = _PENDING  # a call whose result is being inferred (recursion): the other returns decide
                returned.append(kind)
        elif stmt.kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            self.expr(c.test, env, fn)
            self._block(c.consequent, dict(env), fn, starts, returned)
            self._block(c.alternate, dict(env), fn, starts, returned)
        elif stmt.kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            inner = dict(env)
            if lp.init_stmt is not None:
                self._stmt(lp.init_stmt, inner, fn, starts, returned)
            if lp.condition is not None:
                self.expr(lp.condition, inner, fn)
            if lp.loop_kind == "foreach" and lp.iterable is not None and lp.binding_name:
                iterable = self.expr(lp.iterable, inner, fn)
                if iterable is None:
                    self._need(lp.iterable, None, inner, fn, "boucle for...of")
                inner[lp.binding_name] = item_of(iterable)
            self._block(lp.body, inner, fn, starts, returned)
            if lp.update_stmt is not None:
                self._stmt(lp.update_stmt, inner, fn, starts, returned)
        elif stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if ex.message_expr is not None:
                self.expr(ex.message_expr, env, fn)
            self._block(ex.try_body, dict(env), fn, starts, returned)
            catch_env = dict(env)
            if ex.binding_name:
                catch_env[ex.binding_name] = UNKNOWN
            self._block(ex.catch_body, catch_env, fn, starts, returned)
            self._block(ex.finally_body, dict(env), fn, starts, returned)

    def _start(self, starts: dict[str, str | None], env: dict[str, str | None], name: str, value: str | None,
               where: IRExpression) -> None:
        """A variable started empty (`[]`, `null`) takes the type of what is stored in it."""
        current = starts.get(name)
        if value is None:
            return
        merged = value if current is None else union([current, value])
        if current is not None and current != merged and current.endswith("[]") and value.endswith("[]"):
            self._refuse(where, "TYPE_REQUIRED",
                         f"Le tableau '{name}' reçoit des éléments de types différents ({_shown(current)}, {_shown(value)}).",
                         "Un tableau TypeScript typé n'a qu'un type d'éléments : n'y rangez que des valeurs du même type.")
            return
        starts[name] = merged
        env[name] = merged

    # -- expressions --------------------------------------------------------------------------------
    def _param(self, fn: str | None, name: str) -> _Parameter:
        return self.params[(fn or "", name)]

    def _is_param(self, expr: IRExpression, env: dict[str, str | None], fn: str | None) -> bool:
        return fn is not None and expr.kind == "identifier" and (fn, expr.raw) in self.params

    def _need(self, expr: IRExpression, kind: str | None, env: dict[str, str | None], fn: str | None, reason: str) -> None:
        """`expr` is used where `kind` is expected (None: a concrete type, whichever)."""
        if self._is_param(expr, env, fn):
            param = self._param(fn, expr.raw)
            if kind is None:
                param.needed.append(reason)
            else:
                param.hint(kind, reason)

    def expr(self, expr: IRExpression | None, env: dict[str, str | None], fn: str | None) -> str | None:
        if expr is None:
            return None
        kind = expr.kind
        if kind == "literal":
            return self._literal(expr)
        if kind == "identifier":
            if expr.raw in env:
                return env[expr.raw]
            return None
        if kind == "array":
            items = [self.expr(e, env, fn) for e in expr.operands]
            same = union(items) if items else None
            return array_of(same) if same is not None and " | " not in same else None
        if kind == "index" and len(expr.operands) == 2:
            base, index = expr.operands
            self._need(index, NUMBER, env, fn, "index")
            self.expr(index, env, fn)
            base_type = self.expr(base, env, fn)
            if base_type is None:
                self._need(base, None, env, fn, "lecture par index")
            return item_of(base_type)
        if kind == "member" and len(expr.operands) == 1:
            obj = expr.operands[0]
            if obj.kind == "identifier" and obj.raw == "Math":
                return NUMBER
            obj_type = self.expr(obj, env, fn)
            if expr.raw == "length":
                if obj_type is None:
                    self._need(obj, None, env, fn, ".length")
                return NUMBER
            if obj_type is None:
                self._need(obj, None, env, fn, f".{expr.raw}")
            return None
        if kind == "unary" and len(expr.operands) == 1:
            operand = expr.operands[0]
            if expr.operator == "!":
                self.expr(operand, env, fn)
                return BOOL
            self._need(operand, NUMBER, env, fn, f"opérateur unaire {expr.operator}")
            self.expr(operand, env, fn)
            return NUMBER
        if kind == "binary" and len(expr.operands) == 2:
            return self._binary(expr, env, fn)
        if kind == "call" and expr.operands:
            return self._call(expr, env, fn)
        return None

    def _binary(self, expr: IRExpression, env: dict[str, str | None], fn: str | None) -> str | None:
        left, right = expr.operands
        op = expr.operator or ""
        lt, rt = self.expr(left, env, fn), self.expr(right, env, fn)
        if op in _NUMBER_OPERATORS:
            self._need(left, NUMBER, env, fn, f"opérateur {op}")
            self._need(right, NUMBER, env, fn, f"opérateur {op}")
            if STRING in (lt, rt) or BOOL in (lt, rt):
                self._refuse(expr, "IMPLICIT_CONVERSION",
                             f"Opérateur {op} appliqué à un {'texte' if STRING in (lt, rt) else 'booléen'} : JavaScript le convertit "
                             "en nombre, TypeScript le refuse.", "Convertissez explicitement avec Number(...).")
            return NUMBER
        if op in _EQUALITY and {lt, rt} <= {NUMBER, STRING, BOOL} and lt != rt:
            self._refuse(expr, "MIXED_TYPE_EQUALITY",
                         f"Comparaison {op} entre un {_named(lt or '')} et un {_named(rt or '')} : "
                         + ("JavaScript convertit l'un en l'autre" if op in ("==", "!=") else "toujours fausse en JavaScript")
                         + ", TypeScript la refuse.",
                         "Convertissez explicitement (String(...), Number(...)) pour comparer des valeurs du même type.")
        if op in _COMPARISONS or op in _EQUALITY:
            # Compared with a value of known type: the same type (number < number, text === text).
            for side, other in ((right, lt), (left, rt)):
                if other in (NUMBER, STRING) or other == BOOL and op in _EQUALITY:
                    self._need(side, other, env, fn, f"comparaison {op}")
                elif op in _COMPARISONS and other is None:
                    self._need(side, None, env, fn, f"comparaison {op}")
            return BOOL
        if op == "+":
            if lt == STRING or rt == STRING:
                return STRING
            if lt == NUMBER and rt == NUMBER:
                return NUMBER
            # number + ? or ? + ?: adds numbers or joins texts, depending on the values.
            for side, other in ((left, rt), (right, lt)):
                if other in (NUMBER, None):
                    self._need(side, None, env, fn, "opérateur + (addition ou concaténation)")
            return None
        if op in ("&&", "||", "??"):
            return union([lt, rt]) if lt == rt else (union([lt, rt]) if lt is not None and rt is not None and op != "&&" else None)
        return None

    def _call(self, expr: IRExpression, env: dict[str, str | None], fn: str | None) -> str | None:
        callee_expr = expr.operands[0]
        args = expr.operands[1:]
        callee = expr.callee or ""
        arg_types = [self.expr(a, env, fn) for a in args]
        if callee in _NUMBER_CALLS:
            if callee.startswith("Math."):
                for a in args:
                    self._need(a, NUMBER, env, fn, f"argument de {callee}")
            return NUMBER
        if callee in _BOOL_CALLS:
            return BOOL
        if callee == "String":
            return STRING
        if callee in ("console.log", "console.error"):
            return VOID
        if callee in self.functions and callee_expr.kind == "identifier":
            target = self.functions[callee]
            for param, arg, arg_type in zip(target.parameters, args, arg_types):
                known = self._current(callee, param.name)
                if known is not None and known != UNKNOWN:
                    self._need(arg, known, env, fn, f"argument de {callee}()")
                self.params[(callee, param.name)].hint(arg_type, f"appel {callee}()")
            return self.returns.get(callee)
        if callee in self.imported and callee_expr.kind == "identifier":
            params, returns = self.imported[callee]
            for arg, known in zip(args, params):
                if known is not None and known != UNKNOWN:
                    self._need(arg, known, env, fn, f"argument de {callee}()")
            self.outgoing.append((callee, tuple(arg_types)))
            return returns
        if callee_expr.kind == "member" and len(callee_expr.operands) == 1:
            obj = callee_expr.operands[0]
            method = callee_expr.raw
            obj_type = self.expr(obj, env, fn)
            if method == "push":
                item = union(arg_types) if arg_types else None
                if obj.kind == "identifier" and obj.raw in self.starts:
                    if item is not None:
                        self._start(self.starts, env, obj.raw, array_of(item), obj)
                else:
                    self._need(obj, array_of(item) if item else None, env, fn, ".push()")
                return NUMBER
            if obj_type is not None and obj_type.endswith("[]") and method in ("slice", "concat", "at"):
                return obj_type if method != "at" else union([item_of(obj_type), "undefined"])
            if method in _STRING_METHODS:
                if obj_type is None:
                    self._need(obj, None, env, fn, f".{method}()")
                return STRING if method != "at" or obj_type == STRING else item_of(obj_type)
            if method in ("indexOf", "lastIndexOf"):
                return NUMBER
            if method in ("includes", "startsWith", "endsWith"):
                return BOOL
            if obj_type is None:
                self._need(obj, None, env, fn, f".{method}()")
        return None

    @staticmethod
    def _literal(expr: IRExpression) -> str | None:
        if expr.kind != "literal":
            return None
        return {"int": NUMBER, "float": NUMBER, "string": STRING, "bool": BOOL, "null": NULL}.get(expr.literal_type or "")

    # -- result ---------------------------------------------------------------------------------------
    def _apply(self) -> tuple[IRModule, list[Diagnostic]]:
        path = self.module.path
        functions = []
        for fn in self.module.functions:
            parameters: list[IRParameter] = []
            for p in fn.parameters:
                param = self.params[(fn.name, p.name)]
                kind = self.type_of_parameter(fn.name, p.name)
                if kind is None and len(param.hints) > 1:
                    found = "; ".join(f"{_shown(k)} ({', '.join(sorted(set(r)))})" for k, r in sorted(param.hints.items()))
                    self._error(fn, f"Le paramètre '{p.name}' de {fn.name}() reçoit des valeurs de types différents : {found}.",
                                f"Une fonction TypeScript typée n'accepte qu'un type : précisez-le par /** @param {{type}} {p.name} */.")
                elif kind is None and param.needed:
                    uses = ", ".join(sorted(set(param.needed)))
                    self._error(fn, f"Le type du paramètre '{p.name}' de {fn.name}() ne peut pas être déduit ({uses}).",
                                f"Ajoutez un commentaire JSDoc : /** @param {{number}} {p.name} */ (ou string, boolean, number[]...).")
                elif kind is None:
                    kind = UNKNOWN
                    self.diagnostics.append(Diagnostic(
                        "TYPE_INFERRED_UNKNOWN",
                        f"'{p.name}' de {fn.name}() n'est utilisé dans aucune opération typée : il devient 'unknown', "
                        "qui accepte toutes les valeurs, comme en JavaScript.",
                        DiagnosticSeverity.INFO, "javascript", fn.location,
                    ))
                parameters.append(replace(p, type_ref=to_ir(kind, f"{fn.name}.{p.name}", path)) if kind and p.type_ref is None else p)
            returns = fn.return_type
            inferred = self.returns.get(fn.name)
            if returns is None and inferred is not None:
                returns = to_ir(inferred, f"{fn.name}.return", path)
            body = self._typed_starts(fn.body, self.locals.get(fn.name, {}), fn.name)
            functions.append(replace(fn, parameters=tuple(parameters), return_type=returns, body=body))
        module = replace(self.module, functions=tuple(functions))
        return module, self.diagnostics + self.refusals

    def _typed_starts(self, stmts: tuple[IRStatement, ...], starts: dict[str, str | None], owner: str) -> tuple[IRStatement, ...]:
        """Write the type of variables started with [] or null, found from what is stored in them."""
        out = []
        for stmt in stmts:
            v = stmt.variable_decl
            if stmt.kind == "declaration" and v is not None and v.type_ref is None and v.name in starts and v.initializer is not None:
                kind = starts[v.name]
                if kind is not None:
                    if v.initializer.literal_type == "null":
                        kind = union([kind, NULL]) or kind
                    stmt = replace(stmt, variable_decl=replace(v, type_ref=to_ir(kind, f"{owner}.{v.name}", self.module.path)))
            out.append(_map_blocks(stmt, lambda block: self._typed_starts(block, starts, owner)))
        return tuple(out)

    def _refuse(self, expr: IRExpression, code: str, message: str, hint: str) -> None:
        if not any(d.code == code and d.location == expr.location for d in self.refusals):
            self.refusals.append(Diagnostic(code, message, DiagnosticSeverity.ERROR, "javascript", expr.location, hint))

    def _error(self, fn: IRFunction, message: str, hint: str) -> None:
        self.diagnostics.append(Diagnostic("TYPE_REQUIRED", message, DiagnosticSeverity.ERROR, "javascript", fn.location, hint))


def _shown(kind: str) -> str:
    """A type as TypeScript writes it."""
    return kind.replace(BOOL, "boolean")


def _named(kind: str) -> str:
    """A type in words, for messages."""
    return {NUMBER: "nombre", STRING: "texte", BOOL: "booléen"}.get(kind, kind)


def _empty_start(expr: IRExpression) -> bool:
    return expr.kind == "array" and not expr.operands or expr.kind == "literal" and expr.literal_type == "null"


def _map_blocks(stmt: IRStatement, convert) -> IRStatement:  # type: ignore[no-untyped-def]
    if stmt.condition_stmt is not None:
        c = stmt.condition_stmt
        return replace(stmt, condition_stmt=replace(c, consequent=convert(c.consequent), alternate=convert(c.alternate)))
    if stmt.loop_stmt is not None:
        return replace(stmt, loop_stmt=replace(stmt.loop_stmt, body=convert(stmt.loop_stmt.body)))
    if stmt.exception_stmt is not None:
        ex = stmt.exception_stmt
        return replace(stmt, exception_stmt=replace(
            ex, try_body=convert(ex.try_body), catch_body=convert(ex.catch_body), finally_body=convert(ex.finally_body)))
    return stmt


def _terminates(stmt: IRStatement) -> bool:
    """True when control never goes past `stmt` (return, throw, or both branches do)."""
    if stmt.kind == "return":
        return True
    if stmt.kind == "exception" and stmt.exception_stmt is not None:
        ex = stmt.exception_stmt
        if ex.action == "raise":
            return True
        if ex.finally_body and not _may_complete(ex.finally_body):
            return True
        return not _may_complete(ex.try_body) and (not ex.catch_body and not ex.finally_body or bool(ex.catch_body) and not _may_complete(ex.catch_body))
    if stmt.kind == "condition" and stmt.condition_stmt is not None:
        c = stmt.condition_stmt
        return bool(c.alternate) and not _may_complete(c.consequent) and not _may_complete(c.alternate)
    if stmt.kind == "loop" and stmt.loop_stmt is not None:
        lp = stmt.loop_stmt
        forever = lp.loop_kind == "while" and lp.condition is not None and lp.condition.kind == "literal" and lp.condition.raw == "true"
        return forever and not _breaks(lp.body)
    return False


def _may_complete(stmts: tuple[IRStatement, ...]) -> bool:
    return not any(_terminates(s) for s in stmts)


def _breaks(stmts: tuple[IRStatement, ...]) -> bool:
    for stmt in stmts:
        if stmt.kind == "break":
            return True
        if stmt.kind == "condition" and stmt.condition_stmt is not None:
            if _breaks(stmt.condition_stmt.consequent) or _breaks(stmt.condition_stmt.alternate):
                return True
        if stmt.kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            if _breaks(ex.try_body) or _breaks(ex.catch_body) or _breaks(ex.finally_body):
                return True
    return False


def infer_types(module: IRModule) -> tuple[IRModule, list[Diagnostic]]:
    """Return the module with the inferred types, and the diagnostics explaining what is missing."""
    return _Inference(module).run()


def infer_project(
    modules: Mapping[str, IRModule], imports: Mapping[str, Mapping[str, tuple[str, str]]],
) -> dict[str, tuple[IRModule, list[Diagnostic]]]:
    """Infer the types of the modules of one project together.

    `imports[path][local]` is the (module path, exported name) a local name of `path` imports.
    The signatures of exported functions go to their importers, and the argument types of the
    importers' calls come back to them, until nothing changes.
    """
    signatures: dict[str, dict[str, Signature]] = {}
    calls: dict[str, dict[str, list[tuple[str | None, ...]]]] = {}
    results: dict[str, tuple[IRModule, list[Diagnostic]]] = {}
    for _ in range(len(modules) + 4):  # a chain of n modules needs about n rounds
        found_signatures: dict[str, dict[str, Signature]] = {}
        found_calls: dict[str, dict[str, list[tuple[str | None, ...]]]] = {}
        for path, module in sorted(modules.items()):
            links = imports.get(path, {})
            imported = {local: signatures.get(src, {}).get(name, _UNSEEN) for local, (src, name) in links.items()}
            inference = _Inference(module, imported, calls.get(path, {}))
            results[path] = inference.run()
            found_signatures[path] = {
                f.name: (tuple(from_ir(p.type_ref) for p in f.parameters), from_ir(f.return_type))
                for f in results[path][0].functions if f.exported
            }
            for local, arg_types in inference.outgoing:
                src, name = links[local]
                found_calls.setdefault(src, {}).setdefault(name, []).append(arg_types)
        if (found_signatures, found_calls) == (signatures, calls):
            break
        signatures, calls = found_signatures, found_calls
    return results
