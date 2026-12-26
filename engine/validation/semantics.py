"""Static equivalence checks run on the IR before code generation.

A syntactically valid target file can still behave differently from its source.
Each rule below either blocks a construct whose translation is known to diverge
(ERROR) or reports a difference that depends on runtime values (WARNING).
Nothing here executes code, and nothing here proves functional equivalence.
"""

from __future__ import annotations

import keyword
import re
from collections.abc import Iterable, Iterator
from dataclasses import fields, is_dataclass, replace
from functools import cached_property
from typing import Any

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.families import runtime
from engine.ir.schema import IRConstant, IRExpression, IRFunction, IRModule, IRStatement, IRType, IRVariable

# Source-language globals the generators know how to translate.
SOURCE_GLOBALS = {
    "python": {"len", "print", "str", "int", "float", "abs", "min", "max", "round"},
    "typescript": {"Math", "console", "String", "Number"},
}
PROVEN_MATH_FUNCTIONS = {"sqrt", "floor", "ceil"}
_TS_MATH_TO_PY = {
    "abs": "abs", "min": "min", "max": "max", "round": "round", "trunc": "int",
    "sqrt": "math", "floor": "math", "ceil": "math",
}
_PY_CALL_TO_TS = {
    "print": "console", "str": "String", "int": "Math", "float": "Number", "abs": "Math",
    "min": "Math", "max": "Math", "round": "Math", "sqrt": "Math", "floor": "Math", "ceil": "Math",
}
# Index accessors added to the generated code, and the target globals they rely on.
_INDEX_HELPERS = {
    "typescript": {"read": ("__pyItem", "__pyIndex"), "write": ("__pyStoreItem", "__pyIndex"), "update": ("__pyIndex",)},
    "python": {"read": ("_ts_item",), "write": ("_ts_store_item", "_ts_index"), "update": ("_ts_index",)},
}
_INDEX_HELPER_GLOBALS = {"typescript": {"Array", "Number", "RangeError", "TypeError"}, "python": {"IndexError", "int", "len"}}
# Names a declaration cannot take in the target language.
_RESERVED = {
    "python": set(keyword.kwlist),
    "typescript": {
        "break", "case", "catch", "class", "const", "continue", "debugger", "default", "delete", "do", "else", "enum",
        "export", "extends", "false", "finally", "for", "function", "if", "import", "in", "instanceof", "new", "null",
        "return", "super", "switch", "this", "throw", "true", "try", "typeof", "var", "void", "while", "with", "yield",
        "let", "static", "implements", "interface", "package", "private", "protected", "public", "await", "arguments", "eval",
    },
}
_EXACT_INTEGER = 2**53  # beyond it a JavaScript number no longer holds every integer
_PRIMITIVES = {"int": "number", "float": "number", "number": "number", "string": "string", "bool": "bool"}


_NESTED: dict[type, tuple[str, ...] | None] = {}


def _nested_fields(cls: type) -> tuple[str, ...] | None:
    """Field names of an IR dataclass, read once per class; None for anything else."""
    if cls not in _NESTED:
        _NESTED[cls] = tuple(f.name for f in fields(cls)) if is_dataclass(cls) else None
    return _NESTED[cls]


def walk(node: Any) -> Iterator[Any]:
    """Yield every IR dataclass nested in `node`, itself included, parents before children."""
    pending = [node]
    while pending:
        item = pending.pop()
        if isinstance(item, tuple):
            pending.extend(reversed(item))
            continue
        names = _nested_fields(type(item))
        if names is None:
            continue
        yield item
        children = [getattr(item, name) for name in names]
        pending.extend(reversed([c for c in children if isinstance(c, tuple) or _nested_fields(type(c)) is not None]))


def identifiers(node: Any) -> set[str]:
    return {n.raw for n in walk(node) if isinstance(n, IRExpression) and n.kind == "identifier"}


def has_call(node: Any) -> bool:
    return any(isinstance(n, IRExpression) and n.kind == "call" for n in walk(node))


def executable(stmts: Iterable[IRStatement]) -> list[IRStatement]:
    """Drop comments, which the Python parser keeps as statements."""
    return [s for s in stmts if s.kind != "comment"]


def nonzero_literal(expr: IRExpression) -> bool:
    """True when a divisor is a literal that cannot be zero: no runtime check is needed."""
    if expr.kind == "unary" and expr.operator == "-":
        expr = expr.operands[0]
    if expr.kind != "literal" or expr.literal_type not in ("int", "float", "number"):
        return False
    try:
        return float(expr.raw) != 0
    except ValueError:  # 0x10 and similar forms: keep the check
        return False


def _root_name(expr: IRExpression) -> str | None:
    while expr.kind in ("index", "member") and expr.operands:
        expr = expr.operands[0]
    return expr.raw if expr.kind == "identifier" else None


def _mutated_names(stmts: tuple[IRStatement, ...]) -> set[str]:
    """Names reassigned, or arrays grown, anywhere in a block."""
    names: set[str] = set()
    for node in walk(stmts):
        if isinstance(node, IRStatement) and node.kind == "assignment" and node.target is not None:
            root = _root_name(node.target)
            if root and node.target.kind == "identifier":
                names.add(root)
        if isinstance(node, IRExpression) and node.kind == "call":
            callee = node.operands[0]
            if callee.kind == "member" and callee.raw in ("append", "push"):
                root = _root_name(callee.operands[0])
                if root:
                    names.add(root)
    return names


def _integral(expr: IRExpression | None, positive: bool = False) -> bool:
    """True for an integer literal (non-negative if asked), or for the length of a collection."""
    if expr is None:
        return False
    if expr.kind == "member" and expr.raw == "length" or expr.kind == "call" and expr.callee == "len":
        return True
    if expr.kind == "unary" and expr.operator == "-" and expr.operands and not positive:
        expr = expr.operands[0]
    return expr.kind == "literal" and bool(re.fullmatch(r"\d+", expr.raw or ""))


def _type_name(ir_type: IRType | None) -> str | None:
    if ir_type is None:
        return None
    if ir_type.name == "array":
        inner = _type_name(ir_type.type_args[0]) if ir_type.type_args else None
        return f"array:{inner or ''}"
    return _PRIMITIVES.get(ir_type.name)


def _line(node: Any) -> int:
    return node.location.start.line if node.location else 0


class _Checker:
    def __init__(self, module: IRModule, target: str, provided: frozenset[str] = frozenset()) -> None:
        self.module = module
        self.source = module.provenance.source_language
        self.target = target
        self.diags: list[Diagnostic] = []
        self._once: set[str] = set()
        self.used_target_names: set[str] = set()
        self.used_helper_globals: set[str] = set()
        self.bound: set[str] = set(provided)
        self.math_aliases: set[str] = set()
        self.namespaces: set[str] = set()
        self.module_env: dict[str, str | None] = dict.fromkeys(provided)
        self.functions = {f.name: f for f in module.functions}

        for imp in module.imports:
            external_math = imp.source == "math" and imp.target_specifier is None
            if imp.import_kind == "namespace":
                local = imp.alias or imp.source.split(".")[0]
                self.namespaces.add(local)
                self.module_env[local] = None
                if external_math:
                    self.math_aliases.add(local)
                else:
                    self.bound.add(local)
            for binding in imp.bindings:
                self.module_env[binding.local_name] = None
                if not external_math:
                    self.bound.add(binding.local_name)
        for const in module.constants:
            self.module_env[const.name] = _type_name(const.type_ref) or self._literal_type(const.value)
        for var in module.variables:
            self.module_env[var.name] = _type_name(var.type_ref) or (
                self._literal_type(var.initializer) if var.initializer else None
            )
        for fn in module.functions:
            self.module_env[fn.name] = None
        self.bound |= {c.name for c in module.constants} | {v.name for v in module.variables} | set(self.functions)

    @cached_property
    def _has_float(self) -> bool:
        """Read only when a division needs it: the walk is costly on large modules."""
        return any(
            isinstance(n, IRType) and n.name == "float" or isinstance(n, IRExpression) and n.kind == "literal" and n.literal_type == "float"
            for n in walk(self.module)
        )

    def bind(self, name: str | None, node: Any) -> None:
        """Every name the generated code declares goes through here."""
        if name and name in _RESERVED.get(self.target, set()):
            self.error(
                "RESERVED_NAME",
                f"'{name}' est un mot réservé en {self.target} : le code généré ne serait pas valide.",
                node,
                hint="Renommez ce symbole dans la source.",
            )

    # -- reporting ---------------------------------------------------------
    def error(self, code: str, message: str, node: Any = None, hint: str | None = None) -> None:
        self._add(code, message, DiagnosticSeverity.ERROR, node, hint)

    def warn(self, code: str, message: str, node: Any = None, hint: str | None = None) -> None:
        """Report a class of runtime-dependent difference once per module."""
        if code + message not in self._once:
            self._once.add(code + message)
            self._add(code, message, DiagnosticSeverity.WARNING, node, hint)

    def _add(self, code: str, message: str, severity: DiagnosticSeverity, node: Any, hint: str | None) -> None:
        self.diags.append(
            Diagnostic(
                code=code,
                message=message,
                severity=severity,
                source="semantics",
                location=getattr(node, "location", None),
                hint=hint,
            )
        )

    # -- entry point -------------------------------------------------------
    def run(self) -> list[Diagnostic]:
        self._check_order()
        declared: tuple[IRConstant | IRVariable | IRFunction, ...] = (*self.module.constants, *self.module.variables, *self.module.functions)
        for node in declared:
            self.bind(node.name, node)
        for item in self.module.constants:
            self.expr(item.value, self.module_env)
        for var in self.module.variables:
            if var.initializer is not None:
                self.expr(var.initializer, self.module_env)
        for fn in self.module.functions:
            self._function(fn)
        self.block(self.module.statements, dict(self.module_env), in_function=False)
        self.block(self.module.entry_statements, dict(self.module_env), in_function=True)
        for name in sorted(self.used_target_names & self.bound | self.used_helper_globals & set(self.module_env)):
            self.error(
                "NAME_COLLISION",
                f"Le nom '{name}' est défini dans ce module alors que le code {self.target} généré en a besoin "
                "comme primitive du langage.",
                hint="Renommez ce symbole dans la source.",
            )
        return self.diags

    def _check_order(self) -> None:
        """Generators emit constants, variables, functions then statements, in that order."""
        emitted: set[str] = set()
        all_data = {c.name for c in self.module.constants} | {v.name for v in self.module.variables}
        statements = executable(self.module.statements)
        first_stmt = min((_line(s) for s in statements), default=None)
        items: list[tuple[str, IRExpression, Any]] = [(c.name, c.value, c) for c in self.module.constants]
        items += [(v.name, v.initializer, v) for v in self.module.variables if v.initializer is not None]
        for name, init, node in items:
            refs = identifiers(init)
            called = refs & set(self.functions)
            closure, pending = set(called), list(called)
            while pending:
                more = identifiers(self.functions[pending.pop()].body)
                refs |= more
                new = (more & set(self.functions)) - closure
                closure |= new
                pending.extend(new)
            late = (refs & all_data) - emitted - {name}
            reason = None
            if late:
                reason = f"dépend de {', '.join(sorted(late))}, initialisé plus tard dans le fichier cible"
            elif called and self.target == "python":
                reason = f"appelle {', '.join(sorted(called))} avant sa définition dans le fichier cible"
            elif first_stmt is not None and 0 < first_stmt < _line(node) and init.kind != "literal":
                reason = "est initialisé après des instructions exécutées au chargement du module"
            if reason:
                self.error("MODULE_ORDER_UNSAFE", f"L'initialisation de '{name}' {reason}.", node)
            emitted.add(name)

    def _function(self, fn: IRFunction) -> None:
        env = dict(self.module_env)
        for param in fn.parameters:
            self.bind(param.name, param)
            env[param.name] = _type_name(param.type_ref)
            self.bound.add(param.name)
            default = param.default_value
            if default is not None:
                self.expr(default, self.module_env)
                if default.kind == "array" or has_call(default):
                    self.error(
                        "MUTABLE_DEFAULT",
                        f"La valeur par défaut de '{param.name}' est évaluée une seule fois en Python mais à chaque "
                        "appel en TypeScript.",
                        param,
                    )
        self.locals = {p.name for p in fn.parameters}
        self.block(fn.body, env, in_function=True, own=self.locals)

    # -- statements --------------------------------------------------------
    def block(
        self,
        stmts: tuple[IRStatement, ...],
        env: dict[str, str | None],
        *,
        in_function: bool,
        own: set[str] | None = None,
    ) -> None:
        """`own` holds names declared by the enclosing function (empty at module level)."""
        own = set() if own is None else own
        for stmt in stmts:
            self.stmt(stmt, env, in_function, own)

    def _nested(self, stmts: tuple[IRStatement, ...], env: dict[str, str | None], in_function: bool, own: set[str], **names: str | None) -> None:
        self.block(stmts, {**env, **names}, in_function=in_function, own=own | set(names))

    def _bind_loop(self, name: str, node: Any, own: set[str], in_function: bool) -> None:
        self.bind(name, node)
        self.bound.add(name)
        if name in own or (not in_function and name in self.module_env):
            self.error(
                "SCOPE_MISMATCH",
                f"La variable de boucle '{name}' réutilise un nom déjà déclaré : les portées Python et TypeScript diffèrent.",
                node,
            )

    def stmt(self, stmt: IRStatement, env: dict[str, str | None], in_function: bool, own: set[str]) -> None:
        if stmt.kind == "return" and stmt.return_stmt and stmt.return_stmt.value:
            self.expr(stmt.return_stmt.value, env)

        elif stmt.kind == "declaration" and stmt.variable_decl:
            var = stmt.variable_decl
            inferred = self.expr(var.initializer, env) if var.initializer else None
            if self.source == "typescript" and var.name in own and var.name in env:
                self.error(
                    "SCOPE_MISMATCH",
                    f"'{var.name}' masque une variable d'un bloc englobant ; Python n'a pas de portée de bloc et l'écraserait.",
                    stmt,
                )
            self.bind(var.name, stmt)
            env[var.name] = _type_name(var.type_ref) or inferred
            own.add(var.name)
            self.bound.add(var.name)

        elif stmt.kind == "assignment" and stmt.target and stmt.expression:
            value = self.expr(stmt.expression, env)
            target = stmt.target
            self._divisor((stmt.operator or "")[:-1], stmt.expression)
            if target.kind == "index" and len(target.operands) == 2:
                self._index(target, env, "write" if stmt.operator == "=" else "update")
                if stmt.operator == "%=":  # only `name %= x` is rewritten with Python's modulo
                    self.warn("MODULO_SIGN", "Le signe du modulo diffère entre Python et TypeScript pour des opérandes négatifs.", stmt)
            elif target.kind != "identifier":
                self.expr(target, env)
            elif self.source == "typescript" and in_function and target.raw not in own and target.raw in self.module_env:
                self.error(
                    "MODULE_STATE_MUTATION",
                    f"La fonction modifie la variable de module '{target.raw}' : en Python, les modules qui l'importent "
                    "garderaient l'ancienne valeur.",
                    stmt,
                    hint="Passez l'état en paramètre ou retournez la nouvelle valeur.",
                )
            else:
                if stmt.operator != "=":
                    self.expr(target, env)
                    self._operator((stmt.operator or "")[:-1], env.get(target.raw), value, stmt)
                elif target.raw not in own:
                    if self.source == "typescript" and target.raw not in env:
                        self.error("UNDEFINED_SYMBOL", f"Affectation à '{target.raw}', jamais déclarée.", stmt)
                    self.bind(target.raw, stmt)
                    env[target.raw] = value
                    own.add(target.raw)
                    self.bound.add(target.raw)

        elif stmt.kind == "expression" and stmt.expression:
            self.expr(stmt.expression, env, statement=True)

        elif stmt.kind == "condition" and stmt.condition_stmt:
            cond = stmt.condition_stmt
            self._truthy(cond.test, env)
            self._nested(cond.consequent, env, in_function, own)
            self._nested(cond.alternate, env, in_function, own)

        elif stmt.kind == "loop" and stmt.loop_stmt:
            self._loop(stmt, env, in_function, own)

        elif stmt.kind == "exception" and stmt.exception_stmt:
            exc = stmt.exception_stmt
            if exc.action == "raise":
                if exc.error_type is None:
                    self.error(
                        "UNSUPPORTED_CONSTRUCT",
                        "Relancer une exception existante, ou lever une valeur, n'a pas d'équivalence établie.",
                        stmt,
                    )
                elif exc.message_expr:
                    self.expr(exc.message_expr, env)
            else:
                self._except_type(exc.error_type, stmt)
                self.bind(exc.binding_name, stmt)
                self._nested(exc.try_body, env, in_function, own)
                self._nested(exc.catch_body, env, in_function, own, **{exc.binding_name or "err": "error"})
                self._nested(exc.finally_body, env, in_function, own)

    def _except_type(self, error_type: IRType | None, stmt: IRStatement) -> None:
        if error_type is not None and error_type.name not in ("Exception", "BaseException"):
            self.warn(
                "EXCEPTION_TYPE_LOST",
                f"'except {error_type.name}' devient un catch général : les autres exceptions seraient aussi interceptées.",
                stmt,
            )

    def _call_globals(self) -> dict[str, str]:
        """Source builtins and the target names their translation uses."""
        return _PY_CALL_TO_TS if self.source == "python" else {"String": "str", "Number": "float"}

    def _loop(self, stmt: IRStatement, env: dict[str, str | None], in_function: bool, own: set[str]) -> None:
        loop = stmt.loop_stmt
        assert loop is not None
        names: dict[str, str | None] = {}
        mutated = _mutated_names(loop.body)
        if loop.loop_kind == "foreach" and loop.binding_name and loop.iterable:
            iterable = self.expr(loop.iterable, env) or ""
            self._bind_loop(loop.binding_name, stmt, own, in_function)
            names[loop.binding_name] = (iterable.partition(":")[2] or None) if iterable.startswith("array:") else (
                "string" if iterable == "string" else None
            )
        elif loop.loop_kind == "for" and loop.binding_name and loop.condition is not None:
            name = loop.binding_name
            self._bind_loop(name, stmt, own, in_function)
            names[name] = "number"
            if loop.init_stmt and loop.init_stmt.variable_decl and loop.init_stmt.variable_decl.initializer:
                self.expr(loop.init_stmt.variable_decl.initializer, env)
            self.expr(loop.condition, {**env, name: "number"})
            init = loop.init_stmt.variable_decl.initializer if loop.init_stmt and loop.init_stmt.variable_decl else None
            stop = loop.condition.operands[1] if loop.condition.kind == "binary" and len(loop.condition.operands) == 2 else None
            if self.target == "python" and not all(_integral(e) for e in (init, stop) if e is not None):
                self.warn(
                    "LOOP_BOUND_INTEGER",
                    "La boucle devient range(), qui n'accepte que des entiers : une borne décimale lève TypeError en Python.",
                    stmt,
                )
            changed = mutated & (identifiers(loop.condition) | {name})
            if changed:
                self.error(
                    "LOOP_BOUND_MUTATED",
                    f"Le corps de la boucle modifie {', '.join(sorted(changed))} : range() fixe ses bornes une fois, "
                    "une boucle TypeScript les réévalue à chaque tour.",
                    stmt,
                    hint="Utilisez une boucle while.",
                )
        elif loop.condition is not None:
            self._truthy(loop.condition, env)
        if mutated & set(names):
            if loop.loop_kind == "foreach":
                self.error("LOOP_BOUND_MUTATED", "Le corps réaffecte la variable de boucle.", stmt)
        self._nested(loop.body, env, in_function, own, **names)

    # -- expressions -------------------------------------------------------
    @staticmethod
    def _literal_type(expr: IRExpression) -> str | None:
        if expr.kind == "literal":
            return _PRIMITIVES.get(expr.literal_type or "")
        if expr.kind == "array":
            inner = {_Checker._literal_type(e) for e in expr.operands}
            return f"array:{(next(iter(inner)) or '') if len(inner) == 1 else ''}"
        return None

    def _truthy(self, expr: IRExpression, env: dict[str, str | None]) -> None:
        kind = self.expr(expr, env)
        if kind and kind.startswith("array"):
            self.error(
                "TRUTHINESS_MISMATCH",
                "Un tableau vide est faux en Python mais vrai en TypeScript.",
                expr,
                hint="Comparez explicitement la longueur à 0.",
            )
        elif kind is None and expr.kind != "call":
            self.warn("TRUTHINESS_UNCERTAIN", "Condition sur une valeur de type inconnu : la véracité peut différer.", expr)

    def _operator(self, op: str, left: str | None, right: str | None, node: Any) -> str | None:
        types = {left, right}
        sequence = any(t and t.startswith("array") for t in types) or op == "*" and "string" in types
        if self.source == "python" and op in ("+", "*") and sequence:
            self.error(
                "SEQUENCE_OPERATOR",
                f"'{op}' sur une liste ou une chaîne (concaténation, répétition) n'a pas d'équivalent établi en TypeScript.",
                node,
            )
            return None
        if self.source == "python" and "bool" in types and op in ("+", "-", "*", "/", "//", "%", "**"):
            self.error("BOOLEAN_ARITHMETIC", "Python calcule avec True et False ; TypeScript strict refuse un booléen dans un calcul.", node)
            return "number"
        if self.source == "typescript" and op == "+" and None in types:
            self.warn(
                "TYPE_UNKNOWN_OPERATION",
                "'+' sur une valeur de type inconnu : TypeScript concatène un texte et un nombre, Python lève TypeError.",
                node,
                hint="Annotez les types dans la source.",
            )
        if self.source == "python" and op in ("*", "**"):
            self.warn(
                "INTEGER_PRECISION",
                "Les entiers Python n'ont pas de limite ; au-delà de 2^53, un nombre TypeScript perd des chiffres.",
                node,
            )
        if op == "**" and not _integral(node.operands[1] if isinstance(node, IRExpression) and len(node.operands) == 2 else None, positive=True):
            self.warn(
                "MATH_DOMAIN",
                "Puissance : 0 ** -1, une base négative avec un exposant décimal ou un débordement lèvent une exception en "
                "Python, alors que TypeScript rend Infinity ou NaN.",
                node,
            )
        if op == "+":
            pair = {left, right}
            if "string" in pair and pair & {"number", "bool"}:
                self.error("IMPLICIT_CONVERSION", "Concaténer une chaîne et un nombre échoue en Python.", node,
                           hint="Convertissez explicitement le nombre en chaîne.")
            return left if left == right else None
        if op == "%" and self.source == "python":
            self.used_target_names.add("__pyMod")  # Python's modulo is reproduced exactly
        elif op == "%":
            self.warn("MODULO_SIGN", "Le signe du modulo diffère entre Python et TypeScript pour des opérandes négatifs.", node)
        return "number" if op in ("-", "*", "/", "//", "%", "**") else None

    def expr(self, expr: IRExpression, env: dict[str, str | None], statement: bool = False) -> str | None:
        kind = expr.kind
        if kind == "literal":
            self._literal_range(expr)
            return _PRIMITIVES.get(expr.literal_type or "")

        if kind == "identifier":
            if expr.raw in env:
                if env[expr.raw] == "error":
                    self.error(
                        "UNSUPPORTED_CONSTRUCT",
                        f"Utiliser l'exception interceptée '{expr.raw}' n'a pas d'équivalence établie "
                        "(String(err) et str(err) produisent des textes différents).",
                        expr,
                    )
                return env[expr.raw]
            extra = "" if expr.raw not in SOURCE_GLOBALS.get(self.source, set()) else " (primitive utilisable seulement en appel)"
            self.error(
                "UNDEFINED_SYMBOL",
                f"'{expr.raw}' n'est pas résolu ici : non défini, sans équivalence connue, ou défini seulement dans un bloc imbriqué{extra}.",
                expr,
            )
            return None

        if kind == "array":
            types = {self.expr(e, env) for e in expr.operands}
            return f"array:{(next(iter(types)) or '') if len(types) == 1 else ''}"

        if kind == "index" and len(expr.operands) == 2:
            return self._index(expr, env, "read")

        if kind == "member" and len(expr.operands) == 1:
            return self._member(expr, env, called=False)

        if kind == "unary" and expr.operands:
            if expr.operator in ("!", "not"):
                self._truthy(expr.operands[0], env)
                return "bool"
            self.expr(expr.operands[0], env)
            return "number"

        if kind == "binary" and len(expr.operands) == 2:
            return self._binary(expr, env)

        if kind == "call" and expr.operands:
            return self._call(expr, env, statement)
        return None

    def _literal_range(self, expr: IRExpression) -> None:
        if re.fullmatch(r"\d+", expr.raw or "") and int(expr.raw) > _EXACT_INTEGER:
            self.error(
                "LITERAL_PRECISION",
                f"Le nombre {expr.raw} dépasse 2^53 : TypeScript ne le représente pas exactement, les deux versions "
                "calculeraient des valeurs différentes.",
                expr,
            )

    def _index(self, expr: IRExpression, env: dict[str, str | None], access: str) -> str | None:
        """Check `values[i]`; the generators emit an accessor that reproduces the source semantics.

        Python -> TypeScript is exact. In the other direction a read outside the bounds gives
        None for undefined, and a write outside the bounds (which grows a JavaScript array)
        raises: both remain visible differences, hence the warnings.
        """
        base, index = expr.operands
        base_type = self.expr(base, env) or ""
        index_type = self.expr(index, env)
        self.used_target_names.update(_INDEX_HELPERS[self.target][access])
        self.used_helper_globals |= _INDEX_HELPER_GLOBALS[self.target]
        if index_type == "string":
            self.error("UNSUPPORTED_CONSTRUCT", "L'accès par clé textuelle n'a pas d'équivalence établie : seuls les index numériques sont traduits.", expr)
        if access == "update" and has_call(base):
            self.error(
                "UNSUPPORTED_CONSTRUCT",
                "Affectation composée sur un élément dont la liste vient d'un appel : le code généré évaluerait cet appel deux fois.",
                expr,
                hint="Rangez d'abord la liste dans une variable.",
            )
        if self.source == "typescript":
            if index.kind == "unary" and index.operator == "-":
                self.error(
                    "NEGATIVE_INDEX",
                    "Un index négatif compte depuis la fin en Python mais vaut undefined en TypeScript.",
                    expr,
                )
            elif access == "read":
                self.warn(
                    "INDEX_OUT_OF_RANGE",
                    "Lire hors des limites donne undefined en TypeScript ; le code Python rend None. La suite peut différer : "
                    "None s'affiche autrement, est égal à null, et lève TypeError dans un calcul ou une concaténation.",
                    expr,
                    hint="Vérifiez l'index avant la lecture.",
                )
            else:
                self.warn(
                    "INDEX_OUT_OF_RANGE",
                    "Écrire hors des limites agrandit ou altère un tableau TypeScript ; le code Python lève IndexError.",
                    expr,
                    hint="Utilisez push() pour ajouter un élément.",
                )
            if base_type == "string":
                self.warn(
                    "STRING_INDEX_UNITS",
                    "TypeScript indexe les chaînes par unité UTF-16, Python par caractère : le résultat diffère après un emoji, par exemple.",
                    expr,
                )
        if base_type.startswith("array:"):
            return base_type.partition(":")[2] or None
        return "string" if base_type == "string" else None

    def _divisor(self, op: str, divisor: IRExpression) -> None:
        """Python raises on a zero divisor, TypeScript gives Infinity or NaN."""
        if op not in ("/", "//", "%") or nonzero_literal(divisor):
            return
        if self.target == "typescript":  # reproduced by a generated check
            self.used_target_names.add("__pyDivisor")
            self.used_helper_globals.add("RangeError")
            if self._has_float:
                self.warn(
                    "ZERO_DIVISION_MESSAGE",
                    "Diviser un nombre décimal par zéro lève bien une exception, mais son message est celui des entiers "
                    "(« division by zero » au lieu de « float division by zero ») : TypeScript ne distingue pas 3.0 de 3.",
                    divisor,
                )
        else:
            self.warn(
                "DIVISION_BY_ZERO",
                "Diviser par zéro donne Infinity ou NaN en TypeScript ; le code Python lève ZeroDivisionError.",
                divisor,
                hint="Vérifiez le diviseur avant l'opération.",
            )

    def _binary(self, expr: IRExpression, env: dict[str, str | None]) -> str | None:
        op, (left, right) = expr.operator or "", expr.operands
        self._divisor(op, right)
        if op in ("and", "or", "&&", "||"):
            self._truthy(left, env)
            rtype = self.expr(right, env)
            ltype = self._literal_type(left)
            return "bool" if rtype == "bool" or ltype == "bool" else rtype
        if op in ("==", "!=", "===", "!=="):
            sides = (left, right)
            zero = any(s.kind == "literal" and s.raw == "0" for s in sides)
            types: list[str | None] = []
            for side in sides:
                if zero and side.kind == "binary" and side.operator == "%":
                    for operand in side.operands:  # `x % n == 0` agrees in both languages
                        self.expr(operand, env)
                    types.append("number")
                else:
                    types.append(self.expr(side, env))
            if any(t and t.startswith("array") for t in types):
                self.error("ARRAY_EQUALITY", "Python compare le contenu des listes, TypeScript leur identité.", expr)
            elif self.source == "python" and None not in types and len(set(types)) == 2:
                self.error(
                    "MIXED_TYPE_EQUALITY",
                    f"Comparaison entre {types[0]} et {types[1]} : Python l'accepte (True == 1 est vrai), TypeScript strict la refuse.",
                    expr,
                )
            if self.source == "typescript" and op in ("==", "!="):
                self.warn("LOOSE_EQUALITY", "L'égalité '==' de TypeScript convertit les types, celle de Python non.", expr)
            return "bool"
        ltype, rtype = self.expr(left, env), self.expr(right, env)
        if op in ("<", "<=", ">", ">="):
            return "bool"
        return self._operator(op, ltype, rtype, expr)

    def _member(self, expr: IRExpression, env: dict[str, str | None], called: bool) -> str | None:
        base = expr.operands[0]
        name = expr.raw
        if base.kind == "identifier" and base.raw in self.namespaces and base.raw in env:
            if base.raw in self.math_aliases and (name not in PROVEN_MATH_FUNCTIONS or not called):
                self.error("DEPENDENCY_MEMBER_UNVERIFIED", f"'math.{name}' n'a pas d'équivalence TypeScript démontrée.", expr)
            return None
        if self.source == "typescript" and base.kind == "identifier" and base.raw in ("Math", "console") and base.raw not in env:
            allowed = _TS_MATH_TO_PY if base.raw == "Math" else {"log"}
            if called and name in allowed:
                return "number" if base.raw == "Math" else None
        else:
            base_type = self.expr(base, env)
            if self.source == "typescript" and name == "length" and not called:
                self.used_target_names.add("len")
                if base_type == "string":
                    self._string_length(expr)
                return "number"
            if called and name == ("append" if self.source == "python" else "push"):
                return None
        self.error("UNSUPPORTED_MEMBER", f"Le membre '.{name}' n'a pas d'équivalence établie vers {self.target}.", expr)
        return None

    def _call(self, expr: IRExpression, env: dict[str, str | None], statement: bool) -> str | None:
        callee, args = expr.operands[0], expr.operands[1:]
        arg_types = [self.expr(a, env) for a in args]
        name = callee.raw

        if callee.kind == "member":
            self._member(callee, env, called=True)
            base = callee.operands[0]
            if name in ("append", "push"):
                if len(args) != 1:
                    self.error("UNSUPPORTED_CONSTRUCT", f".{name}() n'est traduit qu'avec un seul argument.", expr)
                if not statement:
                    self.error("UNSUPPORTED_CONSTRUCT", f"La valeur de retour de .{name}() diffère entre les deux langages.", expr)
                return None
            if base.kind == "identifier" and base.raw in self.math_aliases:
                self.used_target_names.add("Math")
                self._math_domain(name, expr)
                return "number"
            if self.source == "typescript" and base.kind == "identifier" and base.raw not in env:
                if base.raw == "console":
                    self.used_target_names.add("print")
                    self._representation(arg_types, expr)
                    return None
                if base.raw != "Math":
                    return None
                self.used_target_names.add(_TS_MATH_TO_PY.get(name, "math"))
                minimum, maximum = (2, 255) if name in ("min", "max") else (1, 1)
                if not minimum <= len(args) <= maximum:
                    self.error("UNSUPPORTED_CONSTRUCT", f"Math.{name} avec {len(args)} argument(s) n'est pas traduit.", expr)
                self._rounding(name, expr)
                self._math_domain(name, expr)
                return "number"
            return None

        if callee.kind != "identifier":
            self.expr(callee, env)
            self.error("UNSUPPORTED_CONSTRUCT", "Appel d'une expression calculée non pris en charge.", expr)
            return None

        mapped = self._call_globals()
        is_math_symbol = name in PROVEN_MATH_FUNCTIONS and name in env and name not in self.bound
        if name in mapped and name in env and not is_math_symbol or name == "len" and name in env:
            self.error(
                "NAME_COLLISION",
                f"'{name}' est redéfini dans ce module ; le générateur le confondrait avec la primitive du langage.",
                expr,
            )
            return None
        if name in env:
            if is_math_symbol:
                self.used_target_names.add("Math")
                self._math_domain(name, expr)
                return "number"
            fn = self.functions.get(name)
            return _type_name(fn.return_type) if fn else None
        if name in SOURCE_GLOBALS.get(self.source, set()) and name not in ("Math", "console"):
            if len(args) != 1 and name not in ("print", "min", "max") or name in ("min", "max") and len(args) < 2:
                self.error("UNSUPPORTED_CONSTRUCT", f"{name}() avec {len(args)} argument(s) n'est pas traduit.", expr)
            if name == "len" and arg_types[:1] == ["string"]:
                self._string_length(expr)
            if name in mapped:
                self.used_target_names.add(mapped[name])
            self._rounding(name, expr)
            if name in ("str", "String", "print"):
                self._representation(arg_types, expr)
                return None if name == "print" else "string"
            if name in ("int", "float", "Number") and "number" not in arg_types:
                self.warn("NUMBER_PARSING", "Convertir un texte invalide lève une erreur en Python mais donne NaN en TypeScript.", expr)
            return "number"
        self.expr(callee, env)
        return None

    def _math_domain(self, name: str, expr: IRExpression) -> None:
        if name in PROVEN_MATH_FUNCTIONS:
            self.warn(
                "MATH_DOMAIN",
                "sqrt d'un nombre négatif, floor ou ceil d'un infini ou de NaN lèvent une exception en Python ; "
                "TypeScript rend NaN ou l'infini.",
                expr,
            )

    def _string_length(self, expr: IRExpression) -> None:
        self.warn(
            "STRING_LENGTH_UNITS",
            "Python compte les caractères d'une chaîne, TypeScript ses unités UTF-16 : la longueur diffère avec un emoji.",
            expr,
        )

    def _rounding(self, name: str, expr: IRExpression) -> None:
        if name == "round":
            self.warn("ROUNDING_MODE", "Python arrondit les demis au pair, TypeScript vers le haut.", expr)

    def _representation(self, arg_types: list[str | None], expr: IRExpression) -> None:
        if any(t != "string" for t in arg_types):
            self.warn(
                "TEXT_REPRESENTATION",
                "Le texte d'un nombre flottant, d'un booléen ou d'un tableau diffère (ex. 5.0 / 5, True / true).",
                expr,
            )


class _JavaChecker(_Checker):
    """Python -> Java. The generated Java reproduces Python where helpers can (division, modulo,
    indexing, truthiness, equality, text of values, conversions): those rules do not apply.
    What remains are the differences Java cannot hide: fixed-size integers, names, exceptions,
    and the shared Python rules (scopes, loops, default values, unsupported operators).
    """

    _HELPERS = {
        "print": "__pyPrint", "str": "__pyStr", "int": "__pyInt", "float": "__pyFloat", "abs": "Math", "min": "Math",
        "max": "Math", "round": "__pyRound", "sqrt": "__pySqrt", "floor": "__pyFloor", "ceil": "__pyCeil",
    }

    def bind(self, name: str | None, node: Any) -> None:
        from languages.java.naming import JAVA_CLASSES, JAVA_KEYWORDS

        if name and (name in JAVA_KEYWORDS or name in JAVA_CLASSES):
            what = "un mot réservé" if name in JAVA_KEYWORDS else "le nom d'une classe Java utilisée par le code généré"
            self.error("RESERVED_NAME", f"'{name}' est {what} en Java : le code généré ne serait pas valide.", node,
                       hint="Renommez ce symbole dans la source.")

    _float_names: frozenset[str] = frozenset()

    def _call_globals(self) -> dict[str, str]:
        return self._HELPERS

    def _function(self, fn: IRFunction) -> None:
        self._float_names = frozenset(p.name for p in fn.parameters if p.type_ref is not None and p.type_ref.name == "float")
        try:
            super()._function(fn)
        finally:
            self._float_names = frozenset()

    def _surely_float(self, expr: IRExpression | None) -> bool:
        """A double in the generated Java: a product with it cannot overflow like a long."""
        if expr is None:
            return False
        if expr.kind == "literal":
            return expr.literal_type == "float"
        if expr.kind == "identifier":
            return expr.raw in self._float_names
        if expr.kind == "call":
            return expr.callee in ("float", "sqrt")
        if expr.kind == "binary":
            return expr.operator == "/" or expr.operator in ("+", "-", "*") and any(self._surely_float(o) for o in expr.operands)
        if expr.kind == "unary":
            return self._surely_float(expr.operands[0] if expr.operands else None)
        return False

    def _except_type(self, error_type: IRType | None, stmt: IRStatement) -> None:
        """The generator maps each known Python exception to a Java one, and warns for the others."""

    def _truthy(self, expr: IRExpression, env: dict[str, str | None]) -> None:
        self.expr(expr, env)  # __pyBool reproduces Python truthiness, empty lists included

    def _divisor(self, op: str, divisor: IRExpression) -> None:
        """__pyDiv, __pyFloorDiv and __pyMod raise ZeroDivisionError's messages, for int and float alike."""

    def _literal_range(self, expr: IRExpression) -> None:
        if re.fullmatch(r"\d+", expr.raw or "") and int(expr.raw) > 2**63 - 1:
            self.error(
                "LITERAL_PRECISION",
                f"Le nombre {expr.raw} dépasse 2^63 - 1 : un long Java ne peut pas le contenir.",
                expr,
            )

    def _index(self, expr: IRExpression, env: dict[str, str | None], access: str) -> str | None:
        base, index = expr.operands
        base_type = self.expr(base, env) or ""
        index_type = self.expr(index, env)
        self.used_target_names.update({"read": ("__pyItem", "__pyIndex"), "write": ("__pyStoreItem", "__pyIndex")}.get(access, ("__pyIndex",)))
        if index_type == "string":
            self.error("UNSUPPORTED_CONSTRUCT", "L'accès par clé textuelle n'a pas d'équivalence établie : seuls les index numériques sont traduits.", expr)
        if access == "update" and has_call(base):
            self.error(
                "UNSUPPORTED_CONSTRUCT",
                "Affectation composée sur un élément dont la liste vient d'un appel : le code généré évaluerait cet appel deux fois.",
                expr,
                hint="Rangez d'abord la liste dans une variable.",
            )
        if base_type.startswith("array:"):
            return base_type.partition(":")[2] or None
        return "string" if base_type == "string" else None

    def _operator(self, op: str, left: str | None, right: str | None, node: Any) -> str | None:
        types = {left, right}
        sequence = any(t and t.startswith("array") for t in types) or op == "*" and "string" in types
        if op in ("+", "*") and sequence:
            self.error("SEQUENCE_OPERATOR", f"'{op}' sur une liste ou une chaîne (concaténation, répétition) n'a pas d'équivalent établi en Java.", node)
            return None
        if "bool" in types and op in ("+", "-", "*", "/", "//", "%", "**"):
            self.error("BOOLEAN_ARITHMETIC", "Python calcule avec True et False ; Java refuse un booléen dans un calcul.", node)
            return "number"
        operands = node.operands if isinstance(node, IRExpression) else ()
        if op in ("*", "**") and not any(self._surely_float(o) for o in operands):
            self.warn(
                "INTEGER_PRECISION",
                "Les entiers Python n'ont pas de limite ; un long Java déborde sans erreur au-delà de 2^63.",
                node,
            )
        if op == "**" and len(operands) == 2 and self._surely_float(operands[0]):
            self.warn(
                "MATH_DOMAIN",
                "Puissance d'un nombre décimal : Python lève OverflowError quand le résultat dépasse la plage des flottants, "
                "Java (Math.pow) rend Infinity.",
                node,
            )
        elif op == "**" and not _integral(operands[1] if len(operands) == 2 else None, positive=True):
            self.warn(
                "MATH_DOMAIN",
                "Puissance d'exposant non littéral ou négatif : Java calcule en décimal (Math.pow). 0 ** -1 ou une base négative "
                "avec un exposant décimal lèvent une exception en Python, alors que Java rend Infinity ou NaN ; "
                "et un résultat entier s'écrit 8.0 au lieu de 8.",
                node,
            )
        if op == "+":
            pair = {left, right}
            if "string" in pair and pair & {"number", "bool"}:
                self.error("IMPLICIT_CONVERSION", "Concaténer une chaîne et un nombre échoue en Python, Java l'accepterait.", node,
                           hint="Convertissez explicitement le nombre en chaîne.")
            return left if left == right else None
        if op in ("%", "/", "//"):
            self.used_target_names.add({"%": "__pyMod", "/": "__pyDiv", "//": "__pyFloorDiv"}[op])
        return "number" if op in ("-", "*", "/", "//", "%", "**") else None

    def _binary(self, expr: IRExpression, env: dict[str, str | None]) -> str | None:
        op = expr.operator or ""
        if op in ("==", "!="):
            types = [self.expr(side, env) for side in expr.operands]
            if None not in types and len(set(types)) == 2 and "bool" in types:
                self.error(
                    "MIXED_TYPE_EQUALITY",
                    f"Comparaison entre {types[0]} et {types[1]} : Python l'accepte (True == 1 est vrai), Java la refuse.",
                    expr,
                )
            self.used_target_names.add("__pyEq")
            return "bool"
        return super()._binary(expr, env)

    def _math_domain(self, name: str, expr: IRExpression) -> None:
        """__pySqrt, __pyFloor and __pyCeil raise Python's exceptions."""

    def _string_length(self, expr: IRExpression) -> None:
        """__pyLen counts code points, as Python does."""

    def _rounding(self, name: str, expr: IRExpression) -> None:
        """__pyRound rounds halves to even, as Python does."""

    def _representation(self, arg_types: list[str | None], expr: IRExpression) -> None:
        """__pyStr and __pyPrint write values as Python does."""

    def _call(self, expr: IRExpression, env: dict[str, str | None], statement: bool) -> str | None:
        found = len(self.diags)
        result = super()._call(expr, env, statement)
        # int() and float() of a text: __pyInt and __pyFloat accept and refuse what Python does.
        self.diags[found:] = [d for d in self.diags[found:] if d.code != "NUMBER_PARSING"]
        return result


class _CppChecker(_JavaChecker):
    """Python -> C++. The pyrt functions reproduce Python where Java's helpers do, and more:
    exceptions keep their Python names and hierarchy, 0 ** -1 and the overflow of a float power
    raise as in Python, and == compares numbers of any kind exactly. What remains: fixed-size
    integers, names the generated code cannot use, and the shared Python rules.
    """

    _HELPERS = {name: "pyrt" for name in _JavaChecker._HELPERS}

    def bind(self, name: str | None, node: Any) -> None:
        from languages.cpp.naming import reserved_reason

        reason = reserved_reason(name or "")
        if reason:
            self.error("RESERVED_NAME", f"'{name}' est {reason} : le code C++ généré ne serait pas valide.", node,
                       hint="Renommez ce symbole dans la source.")

    def _literal_range(self, expr: IRExpression) -> None:
        if re.fullmatch(r"\d+", expr.raw or "") and int(expr.raw) > 2**63 - 1:
            self.error(
                "LITERAL_PRECISION",
                f"Le nombre {expr.raw} dépasse 2^63 - 1 : un std::int64_t ne peut pas le contenir.",
                expr,
            )

    def _operator(self, op: str, left: str | None, right: str | None, node: Any) -> str | None:
        types = {left, right}
        sequence = any(t and t.startswith("array") for t in types) or op == "*" and "string" in types
        if op in ("+", "*") and sequence:
            self.error("SEQUENCE_OPERATOR", f"'{op}' sur une liste ou une chaîne (concaténation, répétition) n'a pas d'équivalent établi en C++.", node)
            return None
        if "bool" in types and op in ("+", "-", "*", "/", "//", "%", "**"):
            self.error("BOOLEAN_ARITHMETIC", "Calcul avec True ou False : le résultat n'a pas de type établi dans le code C++ généré.", node)
            return "number"
        operands = node.operands if isinstance(node, IRExpression) else ()
        if op in ("*", "**") and not any(self._surely_float(o) for o in operands):
            self.warn(
                "INTEGER_PRECISION",
                "Les entiers Python n'ont pas de limite ; un std::int64_t C++ déborde sans erreur au-delà de 2^63 (compilé avec -fwrapv).",
                node,
            )
        if op == "**" and len(operands) == 2:
            base, exponent = operands
            if not _integral(exponent):
                self.warn(
                    "MATH_DOMAIN",
                    "Puissance d'exposant non entier ou non littéral : une base négative avec un exposant décimal donne un "
                    "nombre complexe en Python et NaN en C++.",
                    node,
                )
            if not self._surely_float(base) and not _integral(exponent, positive=True) and not (
                _integral(exponent) and exponent.kind == "unary"
            ):
                self.warn(
                    "MATH_DOMAIN",
                    "Puissance d'un entier par un exposant non littéral : C++ calcule en décimal, un résultat entier s'écrit 8.0 au lieu de 8.",
                    node,
                )
        if op == "+":
            pair = {left, right}
            if "string" in pair and pair & {"number", "bool"}:
                self.error("IMPLICIT_CONVERSION", "Concaténer une chaîne et un nombre échoue en Python.", node,
                           hint="Convertissez explicitement le nombre en chaîne.")
            return left if left == right else None
        return "number" if op in ("-", "*", "/", "//", "%", "**") else None

    def error(self, code: str, message: str, node: Any = None, hint: str | None = None) -> None:
        # range(): the generated loop evaluates its bounds once and gives each turn its own copy of the variable.
        if code != "LOOP_BOUND_MUTATED":
            super().error(code, message, node, hint)

    def expr(self, expr: IRExpression, env: dict[str, str | None], statement: bool = False) -> str | None:
        if expr.kind == "identifier" and env.get(expr.raw) == "error":
            return "error"  # str(err) is the message Python shows: pyrt raises Python's messages
        return super().expr(expr, env, statement)

    def _binary(self, expr: IRExpression, env: dict[str, str | None]) -> str | None:
        op = expr.operator or ""
        if op in ("==", "!="):  # pyrt::eq compares as Python does, True == 1 and 1 == 1.0 included
            for side in expr.operands:
                self.expr(side, env)
            return "bool"
        return _Checker._binary(self, expr, env)


class _RustChecker(_CppChecker):
    """Python -> Rust. The pyrt module of Rust reproduces what the pyrt of C++ does (exceptions and their
    hierarchy, ==, division, conversions, text of values). What differs: an integer that exceeds i64
    stops the program (a panic) where C++ wraps around, and a Rust keyword is written r#name.
    """

    def bind(self, name: str | None, node: Any) -> None:
        from languages.rust.from_python import reserved_reason

        reason = reserved_reason(name or "")
        if reason:
            self.error("RESERVED_NAME", f"'{name}' est {reason} : le code Rust généré ne serait pas valide.", node,
                       hint="Renommez ce symbole dans la source.")

    def _literal_range(self, expr: IRExpression) -> None:
        if re.fullmatch(r"\d+", expr.raw or "") and int(expr.raw) > 2**63 - 1:
            self.error("LITERAL_PRECISION", f"Le nombre {expr.raw} dépasse 2^63 - 1 : un i64 Rust ne peut pas le contenir.", expr)

    def _bind_loop(self, name: str, node: Any, own: set[str], in_function: bool) -> None:
        if in_function and name in own and name not in self.module_env:
            # The generated loop assigns the variable that exists, which keeps its last value after the loop, as in Python.
            self.bind(name, node)
            self.bound.add(name)
            return
        super()._bind_loop(name, node, own, in_function)

    def warn(self, code: str, message: str, node: Any = None, hint: str | None = None) -> None:
        if code == "INTEGER_PRECISION":
            message = ("Les entiers Python n'ont pas de limite ; un i64 Rust s'arrête au-delà de 2^63 - 1 : le programme "
                       "s'interrompt (panic) là où Python donne le résultat exact.")
        super().warn(code, message.replace("C++", "Rust"), node, hint)


def check_module_semantics(module: IRModule, target_language: str, provided: frozenset[str] = frozenset()) -> list[Diagnostic]:
    """Run the equivalence rules between Python and TypeScript, JavaScript (same runtime) or Java.

    `provided` names exist in the target module without being in the IR.
    """
    if target_language == "rust":
        if module.provenance.source_language != "python":
            return []
        return [replace(d, message=d.message.replace("TypeScript", "Rust").replace("C++", "Rust"))
                for d in _RustChecker(module, "rust", provided).run()]
    if target_language == "cpp":
        if module.provenance.source_language != "python":
            return []
        return [replace(d, message=d.message.replace("TypeScript", "C++")) for d in _CppChecker(module, "cpp", provided).run()]
    if target_language == "java":
        if module.provenance.source_language != "python":
            return []
        # Shared rules are worded for TypeScript; here they concern Java.
        return [replace(d, message=d.message.replace("TypeScript", "Java")) for d in _JavaChecker(module, "java", provided).run()]
    named = target_language
    target_language = runtime(target_language)
    if {module.provenance.source_language, target_language} != {"python", "typescript"}:
        return []
    found = _Checker(module, target_language, provided).run()
    if named == "javascript":  # same rules, named after the language the user chose
        found = [replace(d, message=d.message.replace("TypeScript", "JavaScript")) for d in found]
    return found
