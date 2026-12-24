"""Ruby tree -> IR, with Ruby's semantics made explicit.

The IR keeps Ruby's operations as they are: a binary node carries Ruby's operator, a method of the
language is a call whose callee is a `member` (or, for Kernel, an `identifier`) with the operator "rb".
The Python generator maps each one to code that behaves like Ruby (languages/python/rbrt.py).

What the lowering settles:
- names: local variables get their final Python names (a block parameter that hides a variable of the
  method is renamed; a name Python reserves gets a final `_`); method names stay Ruby's;
- the value of a method: its last expression is returned (implicit return), through if, case and begin;
- variables that Ruby creates as nil when the parser sees them, before any assignment runs;
- the types the code proves (literals, counters, comparisons), so that the generator can write plain
  Python where Ruby and Python agree, and the runtime helpers everywhere else.
"""

from __future__ import annotations

import itertools
import posixpath
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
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
    IRVariable,
    ProvenanceMetadata,
    generate_stable_id,
)

from .names import RESERVED, free_name, python_function_name, python_identifier_ok
from .parser import N

PARSER_LABEL = "ruby-recursive-descent (sous-ensemble Ruby 3.3)"
ADAPTER_VERSION = "0.1.0"

# Kernel methods of the subset: name -> (minimum, maximum arguments; None: any number), result type.
KERNEL = {
    "puts": (0, None, "nil"), "print": (0, None, "nil"), "p": (0, None, "unknown"),
    "Integer": (1, 1, "int"), "Float": (1, 1, "float"), "String": (1, 1, "string"),
}
KERNEL_REFUSED = {
    "gets": "La lecture de l'entrée (gets) n'est pas prise en charge.",
    "rand": "Les nombres aléatoires (rand) ne sont pas pris en charge : leurs suites diffèrent d'un langage à l'autre.",
    "srand": "srand n'est pas pris en charge.", "sleep": "sleep n'est pas pris en charge.",
    "format": "format et sprintf ne sont pas encore pris en charge.", "sprintf": "format et sprintf ne sont pas encore pris en charge.",
    "printf": "printf n'est pas encore pris en charge.", "exit": "exit n'est pas pris en charge.", "abort": "abort n'est pas pris en charge.",
    "eval": "eval n'est pas pris en charge.", "send": "send (appel dynamique) n'est pas pris en charge.",
    "define_method": "define_method (métaprogrammation) n'est pas pris en charge.", "lambda": "Les lambdas ne sont pas prises en charge.",
    "proc": "Les procs ne sont pas pris en charge.", "require": "require (bibliothèques et gems) n'est pas pris en charge : seul require_relative l'est.",
    "load": "load n'est pas pris en charge.", "attr_accessor": "Les classes ne sont pas encore prises en charge.",
    "catch": "catch/throw n'est pas pris en charge.", "throw": "catch/throw n'est pas pris en charge.",
    "binding": "binding n'est pas pris en charge.", "system": "system n'est pas pris en charge.",
    "freeze": "freeze n'est pas pris en charge.", "method_missing": "method_missing n'est pas pris en charge.",
}
# Methods of values: name -> (minimum, maximum arguments), result type ("same": the receiver's type).
METHODS: dict[str, tuple[int, int, str]] = {
    "to_s": (0, 0, "string"), "inspect": (0, 0, "string"), "to_i": (0, 0, "int"), "to_f": (0, 0, "float"), "to_a": (0, 0, "array"),
    "length": (0, 0, "int"), "size": (0, 0, "int"), "empty?": (0, 0, "bool"), "nil?": (0, 0, "bool"), "abs": (0, 0, "same"),
    "even?": (0, 0, "bool"), "odd?": (0, 0, "bool"), "zero?": (0, 0, "bool"), "positive?": (0, 0, "bool"), "negative?": (0, 0, "bool"),
    "round": (0, 1, "round"), "floor": (0, 0, "int"), "ceil": (0, 0, "int"),
    "upcase": (0, 0, "string"), "downcase": (0, 0, "string"), "capitalize": (0, 0, "string"), "strip": (0, 0, "string"),
    "reverse": (0, 0, "same"), "chars": (0, 0, "array"), "split": (0, 1, "array"), "include?": (1, 1, "bool"),
    "start_with?": (1, 1, "bool"), "end_with?": (1, 1, "bool"), "first": (0, 0, "unknown"), "last": (0, 0, "unknown"),
    "push": (1, 99, "array"), "append": (1, 99, "array"), "pop": (0, 0, "unknown"), "shift": (0, 0, "unknown"),
    "sort": (0, 0, "array"), "max": (0, 0, "unknown"), "min": (0, 0, "unknown"), "sum": (0, 0, "unknown"),
    "uniq": (0, 0, "array"), "join": (0, 1, "string"), "message": (0, 0, "string"), "dup": (0, 0, "same"),
    "class": (0, 0, "unknown"), "fetch": (1, 1, "unknown"),
    "is_a?": (1, 1, "bool"), "kind_of?": (1, 1, "bool"), "instance_of?": (1, 1, "bool"), "count": (0, 0, "int"),
}
# Methods that take a block and are loops: the block's parameters, the value of the call.
LOOP_METHODS = {"each": 1, "each_with_index": 2, "times": 1, "upto": 1, "downto": 1, "each_char": 1}
LOOP_ARGS = {"each": 0, "each_with_index": 0, "times": 0, "upto": 1, "downto": 1, "each_char": 0}
# Methods whose block is one expression: written as a Python comprehension or a lambda.
EXPRESSION_BLOCKS = {
    "map": (1, "array"), "collect": (1, "array"), "select": (1, "array"), "filter": (1, "array"), "reject": (1, "array"),
    "count": (1, "int"), "any?": (1, "bool"), "all?": (1, "bool"), "none?": (1, "bool"), "find": (1, "unknown"),
    "detect": (1, "unknown"), "sum": (1, "unknown"), "sort_by": (1, "array"), "max_by": (1, "unknown"), "min_by": (1, "unknown"),
    "flat_map": (1, "array"), "inject": (2, "unknown"), "reduce": (2, "unknown"),
}
EXCEPTIONS = {
    "StandardError", "RuntimeError", "ArgumentError", "TypeError", "ZeroDivisionError", "NameError", "NoMethodError",
    "IndexError", "RangeError", "FloatDomainError", "Math::DomainError", "Exception",
}
CLASSES = {"Integer", "Float", "String", "Array", "NilClass", "TrueClass", "FalseClass", "Numeric", "Object", "Range", "Comparable"}
CONSTANTS = {"Math::PI": "float", "Math::E": "float", "Float::INFINITY": "float", "Float::NAN": "float"}
_NUMERIC = ("int", "float")


class Refused(Exception):
    def __init__(self, code: str, message: str, line: int, col: int, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col, self.hint = code, message, line, col, hint


@dataclass
class Signature:
    """A method defined at the top level of a file of the project."""

    name: str
    path: str
    minimum: int
    maximum: int
    line: int


@dataclass
class Scope:
    """Local variables: Ruby name -> Python name. A block sees the variables of the scopes around it."""

    parent: Scope | None = None
    names: dict[str, str] = field(default_factory=dict)

    def lookup(self, name: str) -> str | None:
        scope: Scope | None = self
        while scope is not None:
            if name in scope.names:
                return scope.names[name]
            scope = scope.parent
        return None


def _join(a: str | None, b: str | None) -> str | None:
    """None and "bottom" mean "not known yet" (the fixpoint starts there)."""
    if a is None or a == "bottom":
        return None if b == "bottom" else b
    if b is None or b == "bottom" or a == b:
        return a
    return "unknown"


class Lowerer:
    def __init__(self, path: str, tree: list[N], comments: list[tuple[int, str]], visible: dict[str, Signature],
                 types: dict[str, str | None] | None = None) -> None:
        self.path = path
        self.tree = tree
        self.comments = comments
        self.visible = visible  # methods callable from this file (its own and those of the files it requires)
        self.types = types or {}  # Python name of a variable (qualified by its function) -> type, from the previous pass
        self.assigned: dict[str, str | None] = {}  # what this pass sees assigned to each variable
        self.ids = itertools.count(1)
        self.diagnostics: list[Diagnostic] = []
        self.function = "<module>"
        self.scope = Scope()
        self.taken: set[str] = set()
        self.module_names: set[str] = set()  # Python names of the module namespace (methods, constants)
        self.used: dict[str, set[str]] = {}  # file -> methods used from it
        self.block_locals: list[set[str]] = []
        self.temps = itertools.count(1)
        self.in_rescue = 0
        self.loop_depth = 0
        self.defined_constants: set[str] = set()

    # -- building blocks ----------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | None = None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at.line if at else 1, at.col if at else 1, hint)

    def warn(self, code: str, message: str, at: N | None, hint: str | None = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "ruby", self.loc(at), hint))

    def may_mutate_string(self, target: IRExpression, operator: str, at: N) -> None:
        """`x << v`, `x[i] = v` on a value that may be a string: Python cannot change a string in place."""
        if self.vtype(target) not in ("array", "bottom"):
            self.warn("STRING_MUTATION", f"Si '{target.raw or 'la valeur'}' est une chaîne, {operator} la modifierait sur place en Ruby : "
                      "la traduction lève alors une exception (une chaîne Python ne se modifie pas).", at)

    def loc(self, at: N | None) -> SourceLocation | None:
        if at is None:
            return None
        start = SourcePosition(max(1, at.line), max(1, at.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "ruby")

    def uid(self, kind: str) -> str:
        return generate_stable_id(kind, f"{self.function}:{next(self.ids)}", self.path)

    def type_of(self, name: str) -> IRType:
        return IRType(id=f"t_{name}", name=name, kind="unknown" if name == "unknown" else "primitive")

    def expr(self, kind: str, at: N | None, raw: str = "", vtype: str = "unknown", operator: str | None = None,
             operands: tuple[IRExpression, ...] = (), literal: str | None = None) -> IRExpression:
        return IRExpression(id=self.uid("expr"), kind=kind, raw=raw, value_type=self.type_of(vtype), operator=operator,
                            operands=operands, literal_type=literal, location=self.loc(at))

    def stmt(self, kind: str, at: N | None, **fields: object) -> IRStatement:
        return IRStatement(id=self.uid("stmt"), kind=kind, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def vtype(self, e: IRExpression) -> str:
        return e.value_type.name if e.value_type else "unknown"

    def rb(self, at: N | None, name: str, args: list[IRExpression], vtype: str, receiver: IRExpression | None = None) -> IRExpression:
        """A built-in operation of Ruby: a Kernel method (no receiver) or a method of a value."""
        callee = self.expr("identifier", at, name, operator="rb") if receiver is None else \
            self.expr("member", at, name, operator="rb", operands=(receiver,))
        return self.expr("call", at, name, vtype, operands=(callee, *args))

    def literal(self, at: N | None, value: str, literal: str) -> IRExpression:
        types = {"int": "int", "float": "float", "string": "string", "bool": "bool", "null": "nil"}
        return self.expr("literal", at, value, types[literal], literal=literal)

    def nil(self, at: N | None) -> IRExpression:
        return self.literal(at, "nil", "null")

    # -- names -------------------------------------------------------------------------------------
    def new_local(self, name: str, at: N) -> str:
        """The Python name of a new local variable of the current scope."""
        if not python_identifier_ok(name):
            self.refuse("NAME_UNSUPPORTED", f"Le nom '{name}' n'a pas d'équivalent Python sûr.", at)
        python = free_name(name, self.taken | self.module_names)
        self.taken.add(python)
        self.scope.names[name] = python
        if self.block_locals:
            self.block_locals[-1].add(python)
        return python

    def variable(self, name: str, at: N) -> str:
        found = self.scope.lookup(name)
        if found is None:
            self.refuse("UNDEFINED_VARIABLE", f"La variable '{name}' n'est pas définie ici.", at)
        return found

    def assign_type(self, python: str, value: str | None) -> None:
        key = f"{self.function}:{python}"
        self.assigned[key] = _join(self.assigned.get(key), value) if key in self.assigned else value

    def known(self, python: str) -> str:
        """The type of a variable from the previous pass; "bottom" while nothing is known of it yet."""
        found = self.types.get(f"{self.function}:{python}")
        return "bottom" if found is None else found

    def reference(self, python: str, at: N) -> IRExpression:
        return self.expr("identifier", at, python, self.known(python))

    # -- module --------------------------------------------------------------------------------------
    def module(self) -> IRModule:
        defs = [n for n in self.tree if n.kind == "def"]
        names: dict[str, N] = {}
        for item in defs:
            self.check_method_name(item)
            if item.name in names:
                self.refuse("DUPLICATE_METHOD", f"La méthode '{item.name}' est définie deux fois.", item)
            names[item.name] = item
        python_names: dict[str, str] = {}
        for name in self.visible:
            python = python_function_name(name)
            if python in python_names and python_names[python] != name:
                self.refuse("NAME_COLLISION", f"Les méthodes '{name}' et '{python_names[python]}' deviendraient toutes deux '{python}' en Python.",
                            names.get(name) or names.get(python_names[python]))
            python_names[python] = name
        self.module_names = set(python_names)
        for item in self.tree:
            if item.kind == "constant":
                self.module_names.add(item.name)

        imports: list[IRImport] = []
        statements: list[N] = []
        entry: list[IRStatement] = []
        functions: list[IRFunction] = []
        seen_code = False
        guard: N | None = None
        position: dict[str, int] = {n.name: i for i, n in enumerate(self.tree) if n.kind == "def"}
        for index, item in enumerate(self.tree):
            if item.kind == "def":
                functions.append(self.method(item))
                continue
            if item.kind == "call" and item.receiver is None and item.name == "require_relative":
                if seen_code:
                    self.refuse("REQUIRE_ORDER", "require_relative doit précéder le code exécuté au chargement du fichier "
                                "(Python importe les modules en tête de fichier).", item)
                imports.append(self.require(item))
                continue
            seen_code = True
            if self.is_main_guard(item):
                if any(n.kind != "def" for n in self.tree[index + 1:]):
                    self.refuse("ENTRY_ORDER", "Le bloc if __FILE__ == $0 doit être la dernière instruction du fichier.", item)
                self.check_order(item, index, position)
                guard = item
                continue
            self.check_order(item, index, position)
            statements.append(item)  # lowered below, all together: the module is one scope
        self.function = "<module>"
        self.scope, self.taken = Scope(), set()
        self.temps = itertools.count(1)
        lowered: list[IRStatement] = []
        for item in statements:
            lowered.extend(self.statement(item, "discard"))
        if guard is not None:
            entry = self.statements(guard.body, "discard")
        # The variables of the program (code of the file and of its if __FILE__ == $0) start as nil.
        needed = _read_before_assigned([*lowered, *entry], set(self.scope.names.values()))
        lowered = self.with_inits(lowered, needed, all_needed=True)
        stem = posixpath.splitext(posixpath.basename(self.path))[0] or "module"
        return IRModule(
            id=generate_stable_id("module", stem, self.path), name=stem, path=self.path,
            provenance=ProvenanceMetadata("ruby", "ruby-subset", ADAPTER_VERSION, PARSER_LABEL),
            schema_version=CURRENT_IR_VERSION, imports=tuple(imports), functions=tuple(functions),
            statements=tuple(lowered), entry_statements=tuple(entry), comments=self.header_comments(),
            diagnostics=tuple(self.diagnostics),
        )

    def check_method_name(self, item: N) -> None:
        name = item.name
        if name.endswith(("!", "=")):
            self.refuse("NAME_UNSUPPORTED", f"Les méthodes dont le nom finit par '{name[-1]}' ne sont pas prises en charge.", item)
        if name in KERNEL or name in KERNEL_REFUSED or name in ("require_relative", "loop", "raise"):
            self.refuse("RESERVED_NAME", f"La méthode '{name}' redéfinit une méthode de Ruby : non prise en charge.", item)
        if name[0].isupper() or not python_identifier_ok(name.rstrip("?")):
            self.refuse("NAME_UNSUPPORTED", f"Le nom de méthode '{name}' n'est pas pris en charge.", item)
        if name.startswith("_rb_"):
            self.refuse("RESERVED_NAME", f"Les noms commençant par _rb_ sont réservés à la traduction ('{name}').", item)

    def is_main_guard(self, item: N) -> bool:
        if item.kind != "if" or item.orelse or item.modifier:
            return False
        test = item.test
        if test.kind != "binary" or test.op != "==":
            return False
        sides = {test.left.kind, test.right.kind}
        program = [s for s in (test.left, test.right) if s.kind == "gvar"]
        return sides == {"file", "gvar"} and program[0].name in ("$0", "$PROGRAM_NAME")

    def check_order(self, item: N, index: int, position: dict[str, int]) -> None:
        """Python defines every function before the code of the module runs; Ruby defines them as it goes."""
        reachable = self.calls_of(item)
        todo = list(reachable)
        while todo:
            name = todo.pop()
            definition = next((n for n in self.tree if n.kind == "def" and n.name == name), None)
            if definition is None:
                continue
            for more in self.calls_of(definition) - reachable:
                reachable.add(more)
                todo.append(more)
        late = sorted(name for name in reachable if position.get(name, -1) > index)
        if late:
            self.refuse("DEFINITION_ORDER", f"Cette instruction appelle '{late[0]}' avant sa définition : Ruby lèverait NoMethodError, "
                        "Python trouverait la fonction.", item, "Placez les définitions de méthodes avant le code qui les appelle.")

    def calls_of(self, node: N) -> set[str]:
        found: set[str] = set()

        def walk(value: object) -> None:
            if isinstance(value, N):
                if value.kind == "call" and value.receiver is None:
                    found.add(value.name)
                for item in value.__dict__.values():
                    walk(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    walk(item)

        walk(node)
        return found

    def require(self, item: N) -> IRImport:
        if len(item.args) != 1 or item.args[0].kind != "string" or not all(isinstance(p, str) for p in item.args[0].parts):
            self.refuse("REQUIRE_UNSUPPORTED", "require_relative attend un nom de fichier écrit en toutes lettres.", item)
        specifier = "".join(item.args[0].parts)
        return IRImport(id=self.uid("imp"), source=specifier, is_relative=True, location=self.loc(item), import_kind="symbols")

    def header_comments(self) -> tuple[str, ...]:
        first = min((n.line for n in self.tree), default=10**9)
        kept = []
        for line, text in self.comments:
            if line >= first:
                break
            stripped = text.strip()
            if stripped.startswith("!") or stripped.replace(" ", "").startswith(("frozen_string_literal:", "encoding:", "-*-")):
                continue
            kept.append(text.strip())
        while kept and not kept[0]:
            kept.pop(0)
        return tuple(kept)[:20]

    # -- methods --------------------------------------------------------------------------------------
    def method(self, item: N) -> IRFunction:
        self.function = item.name
        self.scope = Scope()
        self.taken = set()
        self.temps = itertools.count(1)
        params: list[IRParameter] = []
        optional = False
        for param in item.params:
            default = None
            if param.default is not None:
                default = self.default_value(param.default)
                optional = True
            elif optional:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Un paramètre obligatoire après un paramètre optionnel n'est pas pris en charge.", param)
            python = self.new_local(param.name, param)
            self.assign_type(python, "unknown")
            # Any value may be passed: the conformance suite tries several kinds (pool "dynamic").
            params.append(IRParameter(id=self.uid("param"), name=python, type_ref=_DYNAMIC, default_value=default, location=self.loc(param)))
        body = item.body
        if item.rescue is not None:
            body = [replace_node(item.rescue, body=item.body)]
        lowered = self.statements(body, "return")
        lowered = self.with_inits(lowered, set(self.scope.names.values()) - {p.name for p in params})
        doc = "\n".join(line.strip() for line in item.doc).strip() or None
        return IRFunction(id=generate_stable_id("function", item.name, self.path), name=item.name, parameters=tuple(params),
                          body=tuple(lowered), exported=True, docstring=doc, location=self.loc(item))

    def default_value(self, node: N) -> IRExpression:
        """Ruby evaluates a default at each call, Python once: only values that cannot change are translated."""
        if node.kind == "number":
            return self.number(node)
        if node.kind in ("nil", "true", "false"):
            return self.expression(node)
        if node.kind == "string" and all(isinstance(p, str) for p in node.parts):
            return self.expression(node)
        self.refuse("DEFAULT_UNSUPPORTED", "Valeur par défaut non prise en charge : seuls les nombres, chaînes, nil, true et false le sont "
                    "(Ruby la calcule à chaque appel, Python une seule fois).", node)

    # -- statements ------------------------------------------------------------------------------------
    def statements(self, nodes: list[N], sink: str | tuple[str, str]) -> list[IRStatement]:
        """Lower a sequence; only the last statement gives its value to `sink`."""
        out: list[IRStatement] = []
        for index, node in enumerate(nodes):
            out.extend(self.statement(node, sink if index == len(nodes) - 1 else "discard"))
        if not nodes and sink != "discard":
            out.extend(self.give(self.nil(None), sink, None))
        return out

    def give(self, value: IRExpression, sink: str | tuple[str, str], at: N | None) -> list[IRStatement]:
        """Send the value of an expression to its destination: nowhere, returned, or into a variable."""
        if sink == "discard":
            if value.kind in ("literal", "identifier"):
                return []
            return [self.stmt("expression", at, expression=value)]
        if sink == "return":
            if value.kind == "literal" and value.literal_type == "null":
                return []  # falling off the end of a Python function returns None
            if value.kind == "call" and self.vtype(value) == "nil" and value.operands[0].operator == "rb":
                return [self.stmt("expression", at, expression=value)]  # puts and print return nil
            return [self.stmt("return", at, return_stmt=IRReturn(id=self.uid("ret"), value=value))]
        assert isinstance(sink, tuple)
        target = sink[1]
        self.assign_type(target, self.vtype(value))
        return [self.stmt("assignment", at, target=self.expr("identifier", at, target, self.known(target)), operator="=", expression=value)]

    def statement(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        kind = node.kind
        if kind == "def":
            self.refuse("NESTED_DEF_UNSUPPORTED", "Une méthode définie ailleurs qu'au niveau du fichier n'est pas prise en charge.", node)
        if kind == "constant":
            if self.function != "<module>" or self.block_locals or self.loop_depth:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Une constante se définit au niveau du fichier.", node)
            if node.name in self.defined_constants:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"La constante '{node.name}' est redéfinie (Ruby l'accepte avec un avertissement).", node)
            self.defined_constants.add(node.name)
            value = self.expression(node.value)
            target = self.expr("identifier", node, node.name, self.vtype(value), operator="const")
            return [self.stmt("assignment", node, target=target, operator="=", expression=value),
                    *(self.give(target, sink, node) if sink != "discard" else [])]
        if kind == "assign":
            return self.assignment(node, sink)
        if kind == "multi_assign":
            return self.multi_assignment(node, sink)
        if kind == "if":
            return self.condition(node, sink)
        if kind == "case":
            return self.case(node, sink)
        if kind == "while":
            return [*self.while_loop(node), *self.give(self.nil(node), sink, node)]
        if kind == "for":
            return [*self.for_loop(node), *self.give(self.nil(node), sink, node)]
        if kind == "begin":
            return self.begin(node, sink)
        if kind == "return":
            if self.function == "<module>":
                self.refuse("UNSUPPORTED_CONSTRUCT", "return au niveau du fichier n'est pas pris en charge.", node)
            if not node.values:
                return [self.stmt("return", node, return_stmt=IRReturn(id=self.uid("ret"), value=self.nil(node)))]
            values = [self.expression(v) for v in node.values]
            value = values[0] if len(values) == 1 else self.expr("array", node, vtype="array", operands=tuple(values))
            return [self.stmt("return", node, return_stmt=IRReturn(id=self.uid("ret"), value=value))]
        if kind in ("break", "next"):
            if not self.loop_depth:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"« {kind} » hors d'une boucle n'est pas pris en charge.", node)
            return [self.stmt("break" if kind == "break" else "continue", node)]
        if kind == "call" and node.receiver is None and node.name == "raise":
            return self.raise_statement(node)
        if kind == "call" and node.block is not None and (node.name in LOOP_METHODS or node.name == "loop"):
            return self.block_loop(node, sink)
        if kind == "call" and node.receiver is None and node.name == "require_relative":
            self.refuse("REQUIRE_ORDER", "require_relative se place en tête de fichier.", node)
        return self.give(self.expression(node), sink, node)

    def assignment(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        target = node.target
        if target.kind == "index":
            receiver = self.simple(self.expression(target.target), target.target)
            index = self.simple(self.expression(target.index), target.index)
            value = self.expression(node.value)
            if node.op != "=":
                current = self.rb(node, "[]", [index], "unknown", receiver)
                value = self.binary_ir(node, node.op[:-1], current, value)
            self.may_mutate_string(receiver, "[]=", node)
            store = self.rb(node, "[]=", [index, value], self.vtype(value), receiver)
            return self.give(store, sink, node) if sink != "discard" else [self.stmt("expression", node, expression=store)]
        name = target.name
        python = self.scope.lookup(name)
        loop = node.value.kind == "call" and node.value.block is not None and (node.value.name in LOOP_METHODS or node.value.name == "loop")
        if (node.value.kind in ("if", "case", "begin") or loop) and node.op == "=":  # r = xs.each { … }: the loop, then r = xs
            if python is None:
                python = self.new_local(name, target)
            out = self.statement(node.value, ("assign", python))
            return [*out, *self.give(self.reference(python, target), sink, node)] if sink != "discard" else out
        value = self.expression(node.value)
        if node.op != "=":
            assert python is not None
            value = self.binary_ir(node, node.op[:-1], self.reference(python, target), value)
        if python is None:
            python = self.new_local(name, target)
        self.assign_type(python, self.vtype(value))
        out = [self.stmt("assignment", node, target=self.expr("identifier", target, python, self.known(python)), operator="=", expression=value)]
        if sink != "discard":
            out.extend(self.give(self.reference(python, target), sink, node))
        return out

    def multi_assignment(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        values = [self.expression(v) for v in node.values]
        names = []
        for target, value in zip(node.targets, values, strict=True):
            python = self.scope.lookup(target.name) or self.new_local(target.name, target)
            self.assign_type(python, self.vtype(value))
            names.append(self.expr("identifier", target, python, self.known(python)))
        out = [self.stmt("assignment", node, target=self.expr("array", node, operands=tuple(names)), operator="=",
                         expression=self.expr("array", node, vtype="array", operands=tuple(values)))]
        if sink != "discard":
            out.extend(self.give(self.expr("array", node, vtype="array", operands=tuple(self.reference(n.raw, node) for n in names)), sink, node))
        return out

    def simple(self, e: IRExpression, at: N) -> IRExpression:
        if e.kind in ("identifier", "literal"):
            return e
        self.refuse("UNSUPPORTED_CONSTRUCT", "Affectation composée sur un indice calculé : utilisez une variable.", at)

    def condition(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        test = self.expression(node.test)
        consequent = self.statements(node.body, sink)
        alternate = self.statements(node.orelse, sink) if node.orelse or sink != "discard" else []
        if sink != "discard" and not node.orelse:
            alternate = self.give(self.nil(node), sink, node)
        return [self.stmt("condition", node, condition_stmt=IRCondition(id=self.uid("cond"), test=test, consequent=tuple(consequent),
                                                                       alternate=tuple(alternate), location=self.loc(node)))]

    def case(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        out: list[IRStatement] = []
        subject = None
        if node.subject is not None:
            subject = self.expression(node.subject)
            if subject.kind not in ("identifier", "literal"):
                temp = f"_rb_v{next(self.temps)}"
                out.append(self.stmt("assignment", node, target=self.expr("identifier", node, temp, self.vtype(subject)), operator="=",
                                     expression=subject))
                subject = self.expr("identifier", node, temp, self.vtype(subject))
        chain: list[IRStatement] = self.statements(node.orelse, sink) if node.orelse is not None else \
            (self.give(self.nil(node), sink, node) if sink != "discard" else [])
        for values, body in reversed(node.whens):
            tests = [self.when_test(subject, v) for v in values]
            test = tests[0]
            for more in tests[1:]:
                test = self.expr("binary", node, "||", "bool" if all(self.vtype(t) == "bool" for t in (test, more)) else "unknown",
                                 operator="||", operands=(test, more))
            chain = [self.stmt("condition", node, condition_stmt=IRCondition(
                id=self.uid("cond"), test=test, consequent=tuple(self.statements(body, sink)), alternate=tuple(chain), location=self.loc(node)))]
        return out + chain

    def when_test(self, subject: IRExpression | None, value: N) -> IRExpression:
        if subject is None:
            return self.expression(value)
        if value.kind == "const" and value.name in CLASSES:
            return self.rb(value, "is_a?", [self.literal(value, value.name, "string")], "bool", subject)
        if value.kind == "range":
            return self.rb(value, "===", [subject], "bool", self.expression(value))
        pattern = self.expression(value)
        if pattern.kind == "literal" or self.vtype(pattern) in ("int", "float", "string", "array", "nil", "bool"):
            return self.binary_ir(value, "==", subject, pattern)
        return self.rb(value, "===", [subject], "bool", pattern)

    def while_loop(self, node: N) -> list[IRStatement]:
        test = self.expression(node.test)
        self.loop_depth += 1
        try:
            body = self.statements(node.body, "discard")
        finally:
            self.loop_depth -= 1
        return [self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="while", condition=test, body=tuple(body),
                                                         location=self.loc(node)))]

    def for_loop(self, node: N) -> list[IRStatement]:
        iterable = self.iteration(node.iterable)
        python = self.scope.lookup(node.name) or self.new_local(node.name, node)
        self.assign_type(python, "unknown")
        self.loop_depth += 1
        try:
            body = self.statements(node.body, "discard")
        finally:
            self.loop_depth -= 1
        return [self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=iterable, binding_name=python,
                                                         body=tuple(body), location=self.loc(node)))]

    def iteration(self, node: N) -> IRExpression:
        """What `for x in …` and `….each` go through."""
        return self.rb(node, "each", [], "unknown", self.expression(node))

    def block_loop(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        """`n.times do |i| … end`, `list.each { |x| … }`, `loop do … end`: a Python loop."""
        block = node.block
        out: list[IRStatement] = []
        if node.name == "loop":
            if node.receiver is not None or node.args or block.params:
                self.refuse("UNSUPPORTED_CONSTRUCT", "loop s'écrit loop do … end, sans argument ni paramètre.", node)
            body = self.block_body(block, [], [])
            out.append(self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="while",
                                                                condition=self.literal(node, "true", "bool"), body=tuple(body),
                                                                location=self.loc(node))))
            return out + self.give(self.nil(node), sink, node)
        if node.receiver is None:
            self.refuse("BLOCK_UNSUPPORTED", f"'{node.name}' sans objet n'est pas pris en charge.", node)
        expected = LOOP_ARGS[node.name]
        if len(node.args) != expected:
            self.refuse("ARITY_MISMATCH", f"{node.name} attend {expected} argument(s).", node)
        if len(block.params) > LOOP_METHODS[node.name]:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Le bloc de {node.name} a trop de paramètres (|{', '.join(block.params)}|) : "
                        "la décomposition des éléments n'est pas prise en charge.", block)
        receiver = self.expression(node.receiver)
        if sink != "discard" and receiver.kind not in ("identifier", "literal"):
            temp = f"_rb_v{next(self.temps)}"
            out.append(self.stmt("assignment", node, target=self.expr("identifier", node, temp, self.vtype(receiver)), operator="=",
                                 expression=receiver))
            receiver = self.expr("identifier", node, temp, self.vtype(receiver))
        args = [self.expression(a) for a in node.args]
        element = "int" if node.name in ("times", "upto", "downto") else "string" if node.name == "each_char" else \
            "int" if node.name == "each" and receiver.kind == "call" and receiver.operands[0].raw == ".." and \
            all(self.vtype(o) == "int" for o in receiver.operands[1:3]) else "unknown"
        types = [element] if node.name != "each_with_index" else ["unknown", "int"]
        iterable = self.rb(node, node.name, args, "unknown", receiver)
        names, body = self.block_with_params(block, types)
        binding = ", ".join(reversed(names)) if node.name == "each_with_index" else ", ".join(names) or "_"
        if node.name == "each_with_index" and len(names) == 1:
            binding = f"_, {names[0]}"
        out.append(self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=iterable,
                                                            binding_name=binding, body=tuple(body), location=self.loc(node))))
        if sink != "discard":
            if any(s.kind == "break" for s in _walk_loop_level(body)):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"break dans un bloc dont la valeur sert ({node.name} vaudrait nil) n'est pas pris en charge.", node)
            out.extend(self.give(receiver, sink, node))
        return out

    def block_with_params(self, block: N, types: list[str]) -> tuple[list[str], list[IRStatement]]:
        outer = self.scope
        self.scope = Scope(parent=outer)
        self.block_locals.append(set())
        try:
            names = []
            for name, kind in zip(block.params, types, strict=False):
                python = self.new_local(name, block)
                self.assign_type(python, kind)
                names.append(python)
            body = self.loop_body(block.body)
            locals_ = self.block_locals[-1] - set(names)
            body = self.with_inits(body, locals_)
        finally:
            self.block_locals.pop()
            self.scope = outer
        return names, body

    def block_body(self, block: N, names: list[str], types: list[str]) -> list[IRStatement]:
        _, body = self.block_with_params(block, types)
        return body

    def loop_body(self, nodes: list[N]) -> list[IRStatement]:
        self.loop_depth += 1
        try:
            return self.statements(nodes, "discard")
        finally:
            self.loop_depth -= 1

    def begin(self, node: N, sink: str | tuple[str, str]) -> list[IRStatement]:
        if node.orelse is not None:
            self.refuse("RESCUE_ELSE_UNSUPPORTED", "La clause else de begin/rescue n'est pas encore prise en charge.", node)
        body = self.statements(node.body, sink)
        if not node.rescues and node.ensure is None:
            return body
        catch: list[IRStatement] = []
        binding = None
        if node.rescues:
            variables = {r.variable for r in node.rescues}
            shared = next(iter(variables)) if len(variables) == 1 else None
            binding = "_rb_exc"
            if shared is not None:  # one name for every clause: Python's own `except … as name`
                binding = self.scope.lookup(shared) or self.new_local(shared, node)
                self.assign_type(binding, "unknown")
            chain: list[IRStatement] = [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="raise"))]
            for clause in reversed(node.rescues):
                classes = clause.classes or ["StandardError"]
                for name in classes:
                    if name not in EXCEPTIONS:
                        self.refuse("EXCEPTION_UNSUPPORTED", f"L'exception '{name}' n'est pas prise en charge.", clause)
                self.in_rescue += 1
                try:
                    handler = self.statements(clause.body, sink)
                finally:
                    self.in_rescue -= 1
                if clause.variable is not None and shared is None:
                    python = self.scope.lookup(clause.variable) or self.new_local(clause.variable, clause)
                    self.assign_type(python, "unknown")
                    handler = [self.stmt("assignment", clause, target=self.expr("identifier", clause, python), operator="=",
                                         expression=self.expr("identifier", clause, "_rb_exc")), *handler]
                test = self.rb(clause, "rescue?", [self.literal(clause, c, "string") for c in classes], "bool",
                               self.expr("identifier", clause, binding))
                chain = [self.stmt("condition", clause, condition_stmt=IRCondition(id=self.uid("cond"), test=test, consequent=tuple(handler),
                                                                                  alternate=tuple(chain), location=self.loc(clause)))]
            catch = chain
        final = self.statements(node.ensure, "discard") if node.ensure is not None else []
        return [self.stmt("exception", node, exception_stmt=IRException(
            id=self.uid("exc"), action="try_catch", binding_name=binding, try_body=tuple(body), catch_body=tuple(catch),
            finally_body=tuple(final), location=self.loc(node)))]

    def raise_statement(self, node: N) -> list[IRStatement]:
        args = node.args
        if not args:
            if not self.in_rescue:
                self.refuse("UNSUPPORTED_CONSTRUCT", "raise sans argument hors d'un rescue n'est pas pris en charge.", node)
            return [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="raise"))]
        first = args[0]
        name, message = "RuntimeError", None
        if first.kind == "const" or first.kind == "scoped":
            name = self.exception_name(first)
            if len(args) > 2:
                self.refuse("UNSUPPORTED_CONSTRUCT", "raise avec plus de deux arguments n'est pas pris en charge.", node)
            message = self.expression(args[1]) if len(args) == 2 else self.literal(node, name, "string")
            if len(args) == 2 and self.vtype(message) != "string":
                message = self.rb(node, "to_s", [], "string", message)
        elif first.kind == "call" and first.name == "new" and first.receiver is not None and first.receiver.kind in ("const", "scoped"):
            name = self.exception_name(first.receiver)
            if len(first.args) > 1 or len(args) > 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Exception.new prend au plus un message.", node)
            message = self.expression(first.args[0]) if first.args else self.literal(node, name, "string")
            if first.args and self.vtype(message) != "string":
                message = self.rb(node, "to_s", [], "string", message)
        else:
            if len(args) != 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "Forme de raise non prise en charge.", node)
            message = self.expression(first)
            if self.vtype(message) != "string":
                message = self.rb(node, "raise_message", [message], "string")
        return [self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="raise", error_type=self.type_of(name),
                                                                         message_expr=message, location=self.loc(node)))]

    def exception_name(self, node: N) -> str:
        name = node.name if node.kind == "const" else f"{node.scope.name}::{node.name}" if node.scope.kind == "const" else "?"
        if name not in EXCEPTIONS or name == "Math::DomainError":
            self.refuse("EXCEPTION_UNSUPPORTED", f"Lever l'exception '{name}' n'est pas pris en charge.", node)
        return name

    def with_inits(self, body: list[IRStatement], candidates: set[str], all_needed: bool = False) -> list[IRStatement]:
        """Ruby creates a local variable as nil as soon as the parser sees it: give Python the same start."""
        needed = sorted(candidates if all_needed else _read_before_assigned(body, candidates))
        inits = []
        for name in needed:
            self.assign_type(name, "nil")
            inits.append(self.stmt("declaration", None, variable_decl=IRVariable(id=self.uid("var"), name=name, initializer=self.nil(None))))
        return inits + body

    # -- expressions ---------------------------------------------------------------------------------
    def expression(self, node: N) -> IRExpression:
        kind = node.kind
        if kind == "number":
            return self.number(node)
        if kind == "string":
            return self.string(node)
        if kind == "nil":
            return self.nil(node)
        if kind in ("true", "false"):
            return self.literal(node, kind, "bool")
        if kind == "array":
            return self.expr("array", node, vtype="array", operands=tuple(self.expression(i) for i in node.items))
        if kind == "var":
            return self.reference(self.variable(node.name, node), node)
        if kind == "paren":
            inner = node.value
            if inner.kind in ("if", "case", "begin", "while", "assign", "multi_assign"):
                self.refuse("UNSUPPORTED_CONSTRUCT", "Une instruction entre parenthèses utilisée comme valeur n'est pas prise en charge.", node)
            return self.expression(inner)
        if kind == "binary":
            return self.binary_ir(node, node.op, self.expression(node.left), self.expression(node.right))
        if kind == "logical":
            left, right = self.expression(node.left), self.expression(node.right)
            both = self.vtype(left) == "bool" and self.vtype(right) == "bool"
            return self.expr("binary", node, node.op, "bool" if both else "unknown", operator=node.op, operands=(left, right))
        if kind == "not":
            return self.expr("unary", node, "!", "bool", operator="!", operands=(self.expression(node.value),))
        if kind == "neg":
            value = self.expression(node.value)
            return self.expr("unary", node, "-", self.vtype(value) if self.vtype(value) in _NUMERIC else "unknown", operator="-", operands=(value,))
        if kind == "ternary":
            test, yes, no = self.expression(node.test), self.expression(node.yes), self.expression(node.no)
            same = self.vtype(yes) if self.vtype(yes) == self.vtype(no) else "unknown"
            return self.expr("conditional", node, vtype=same, operands=(test, yes, no))
        if kind == "range":
            low, high = self.expression(node.low), self.expression(node.high)
            return self.rb(node, "..." if node.exclusive else "..", [low, high], "range")
        if kind == "index":
            return self.rb(node, "[]", [self.expression(node.index)], "unknown", self.expression(node.target))
        if kind == "append":
            target = self.expression(node.target)
            if self.vtype(target) == "string":
                self.refuse("MUTABLE_STRING_UNSUPPORTED", "Modifier une chaîne sur place (<<) n'a pas d'équivalent Python : utilisez +=.", node)
            self.may_mutate_string(target, "<<", node)
            return self.rb(node, "<<", [self.expression(node.value)], "array" if self.vtype(target) == "array" else "unknown", target)
        if kind == "const":
            return self.constant(node)
        if kind == "scoped":
            name = f"{node.scope.name}::{node.name}" if node.scope.kind == "const" else "?"
            if name not in CONSTANTS:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"La constante '{name}' n'est pas prise en charge.", node)
            return self.expr("identifier", node, name, CONSTANTS[name], operator="rb_const")
        if kind == "call":
            return self.call(node)
        if kind in ("if", "case", "begin", "while", "for"):
            if kind == "if" and len(node.body) == 1 and len(node.orelse) <= 1 and _expression_like(node.body[0]) and \
                    all(_expression_like(n) for n in node.orelse):
                test = self.expression(node.test)
                yes = self.expression(node.body[0])
                no = self.expression(node.orelse[0]) if node.orelse else self.nil(node)
                same = self.vtype(yes) if self.vtype(yes) == self.vtype(no) else "unknown"
                return self.expr("conditional", node, vtype=same, operands=(test, yes, no))
            self.refuse("UNSUPPORTED_CONSTRUCT", f"« {kind} » utilisé comme valeur au milieu d'une expression n'est pas pris en charge.", node)
        if kind in ("assign", "multi_assign"):
            self.refuse("UNSUPPORTED_CONSTRUCT", "Une affectation utilisée comme valeur n'est pas prise en charge.", node)
        if kind == "gvar":
            self.refuse("GLOBAL_UNSUPPORTED", f"La variable globale {node.name} n'est prise en charge que dans if __FILE__ == $0.", node)
        if kind == "file":
            self.refuse("UNSUPPORTED_CONSTRUCT", "__FILE__ n'est pris en charge que dans if __FILE__ == $0.", node)
        if kind in ("return", "break", "next"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"« {kind} » au milieu d'une expression n'est pas pris en charge.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Construction Ruby non prise en charge : {kind}.", node)

    def number(self, node: N) -> IRExpression:
        token = node.value
        text = token.value
        if node.negative:
            text = repr(-float(text)) if token.kind == "float" else str(-int(text))
        return self.literal(node, text, "float" if token.kind == "float" else "int")

    def string(self, node: N) -> IRExpression:
        parts: list[IRExpression] = []
        for part in node.parts:
            if isinstance(part, str):
                parts.append(self.literal(node, part, "string"))
            else:
                parts.append(self.expression(part))
        if len(parts) == 1 and parts[0].kind == "literal":
            return parts[0]
        if not parts:
            return self.literal(node, "", "string")
        return self.rb(node, "interpolate", parts, "string")

    def constant(self, node: N) -> IRExpression:
        name = node.name
        if name in CLASSES or name in EXCEPTIONS:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La classe {name} n'est prise en charge que dans is_a?, when et rescue.", node)
        if name not in self.module_names:
            self.refuse("CONSTANT_NOT_FOUND", f"La constante '{name}' n'est pas définie dans ce fichier.", node)
        return self.expr("identifier", node, name, operator="const")

    def binary_ir(self, at: N, op: str, left: IRExpression, right: IRExpression) -> IRExpression:
        if op in ("=~", "!~", "===", "<=>"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"L'opérateur {op} n'est pas pris en charge.", at)
        lt, rt = self.vtype(left), self.vtype(right)
        result = "unknown"
        if "bottom" in (lt, rt) and op not in ("<", "<=", ">", ">=", "==", "!="):
            result = "bottom"
        elif op in ("<", "<=", ">", ">=", "==", "!="):
            result = "bool"
        elif lt == rt == "int" and op in ("+", "-", "*", "/", "%"):
            result = "int"
        elif lt in _NUMERIC and rt in _NUMERIC and "float" in (lt, rt) and op in ("+", "-", "*", "/", "%", "**"):
            result = "float"
        elif lt == rt == "string" and op == "+" or lt == "string" and rt == "int" and op == "*":
            result = "string"
        elif lt == rt == "array" and op in ("+", "-") or lt == "array" and rt == "int" and op == "*":
            result = "array"
        if op == "**" and not (lt == "float" or rt == "float" or right.kind == "literal" and right.literal_type == "int" and not right.raw.startswith("-")):
            self.warn("RATIONAL_POWER", "Une puissance d'entier à exposant négatif donne un Rational en Ruby : la traduction lève une "
                      "exception dans ce cas.", at)
        if op == "**" and lt == rt == "int" and right.kind == "literal":
            result = "int"
        return self.expr("binary", at, op, result, operator=op, operands=(left, right))

    def call(self, node: N) -> IRExpression:
        name = node.name
        if node.receiver is None:
            return self.kernel_or_method(node)
        if node.block is not None:
            return self.block_expression(node)
        if name in LOOP_METHODS and name in ("times", "each", "each_with_index", "upto", "downto", "each_char"):
            self.refuse("BLOCK_UNSUPPORTED", f"'{name}' sans bloc (énumérateur) n'est pas pris en charge ici.", node)
        if node.receiver.kind == "const" and node.receiver.name == "Math":
            return self.math(node)
        if node.receiver.kind == "const" and name == "new":
            self.refuse("CLASS_UNSUPPORTED", f"{node.receiver.name}.new : les classes ne sont pas encore prises en charge.", node)
        receiver = self.expression(node.receiver)
        if name not in METHODS:
            self.refuse("METHOD_UNSUPPORTED", f"La méthode '{name}' n'est pas encore prise en charge.", node,
                        "Voir la matrice de compatibilité pour les méthodes traduites.")
        low, high, result = METHODS[name]
        if not low <= len(node.args) <= high:
            self.refuse("ARITY_MISMATCH", f"{name} attend entre {low} et {high} argument(s).", node)
        if name in ("is_a?", "kind_of?", "instance_of?"):
            target = node.args[0]
            if target.kind != "const" or target.name not in CLASSES:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} n'est pris en charge qu'avec une classe de base (Integer, String…).", node)
            if name == "instance_of?" and target.name in ("Numeric", "Object", "Comparable"):
                self.refuse("UNSUPPORTED_CONSTRUCT", "instance_of? avec une classe abstraite n'est pas pris en charge.", node)
            return self.rb(node, name, [self.literal(target, target.name, "string")], "bool", receiver)
        args = [self.expression(a) for a in node.args]
        kind = self.vtype(receiver)
        if result == "same":
            result = kind if kind != "unknown" else "unknown"
        elif result == "round":
            result = "int" if not args else "float" if kind == "float" and args[0].kind == "literal" and int(args[0].raw) > 0 else \
                "int" if kind == "int" else "unknown"
        if name in ("push", "append") and kind == "string":
            self.refuse("METHOD_UNSUPPORTED", f"La méthode '{name}' n'existe pas pour une chaîne.", node)
        return self.rb(node, name, args, result, receiver)

    def math(self, node: N) -> IRExpression:
        if node.name != "sqrt" or len(node.args) != 1:
            self.refuse("METHOD_UNSUPPORTED", f"Math.{node.name} n'est pas encore pris en charge (seul Math.sqrt l'est).", node)
        return self.rb(node, "Math.sqrt", [self.expression(node.args[0])], "float")

    def kernel_or_method(self, node: N) -> IRExpression:
        name = node.name
        if name in self.visible:
            if node.block is not None:
                self.refuse("BLOCK_UNSUPPORTED", f"Passer un bloc à la méthode '{name}' n'est pas pris en charge.", node)
            signature = self.visible[name]
            if not signature.minimum <= len(node.args) <= signature.maximum:
                expected = str(signature.minimum) if signature.minimum == signature.maximum else f"{signature.minimum}..{signature.maximum}"
                self.refuse("ARITY_MISMATCH", f"'{name}' reçoit {len(node.args)} argument(s) au lieu de {expected} : Ruby lèverait "
                            "ArgumentError.", node)
            if signature.path != self.path:
                self.used.setdefault(signature.path, set()).add(name)
            args = [self.expression(a) for a in node.args]
            callee = self.expr("identifier", node, name, operator="fn")
            return self.expr("call", node, name, operands=(callee, *args))
        if name in KERNEL_REFUSED:
            self.refuse("UNSUPPORTED_CONSTRUCT", KERNEL_REFUSED[name], node)
        if name == "raise":
            self.refuse("UNSUPPORTED_CONSTRUCT", "raise au milieu d'une expression n'est pas pris en charge.", node)
        if name in ("loop", "require_relative"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{name} n'est pris en charge que comme instruction.", node)
        if name not in KERNEL:
            self.refuse("METHOD_NOT_FOUND", f"La méthode '{name}' n'est définie ni dans ce fichier ni dans ceux qu'il charge (require_relative).",
                        node)
        if node.block is not None:
            self.refuse("BLOCK_UNSUPPORTED", f"Un bloc passé à {name} n'est pas pris en charge.", node)
        low, high, result = KERNEL[name]
        if len(node.args) < low or high is not None and len(node.args) > high:
            self.refuse("ARITY_MISMATCH", f"{name} attend {low} argument(s).", node)
        return self.rb(node, name, [self.expression(a) for a in node.args], result)

    def block_expression(self, node: N) -> IRExpression:
        """map, select, count… with a block of one expression: a comprehension or a lambda."""
        name = node.name
        if name not in EXPRESSION_BLOCKS:
            if name in LOOP_METHODS or name == "loop":
                self.refuse("BLOCK_UNSUPPORTED", f"La valeur de '{name}' avec un bloc n'est prise en charge qu'en instruction.", node)
            self.refuse("BLOCK_UNSUPPORTED", f"La méthode '{name}' avec un bloc n'est pas encore prise en charge.", node)
        count, result = EXPRESSION_BLOCKS[name]
        block = node.block
        if name in ("inject", "reduce"):
            if len(node.args) > 1:
                self.refuse("ARITY_MISMATCH", f"{name} prend au plus une valeur initiale.", node)
        elif node.args:
            self.refuse("ARITY_MISMATCH", f"{name} avec un bloc ne prend pas d'argument.", node)
        source = node.receiver
        chained = source.kind == "call" and source.block is None and source.receiver is not None and \
            source.name in ("times", "each_with_index", "each", "each_char") and not source.args
        if chained and source.name == "each_with_index":
            count = 2
        if len(block.params) > count or name not in ("inject", "reduce") and len(block.params) < 1 or \
                name in ("inject", "reduce") and len(block.params) != 2:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Le bloc de {name} attend {count} paramètre(s).", block)
        if len(block.body) != 1 or not _expression_like(block.body[0]):
            self.refuse("BLOCK_UNSUPPORTED", f"Le bloc de {name} doit être une seule expression (sans affectation, next ni break).", block)
        if chained:  # n.times.map { |i| … }, list.each_with_index.map { |x, i| … }
            receiver = self.rb(source, source.name, [], "unknown", self.expression(source.receiver))
        else:
            receiver = self.expression(source)
        args = [self.expression(a) for a in node.args]
        outer = self.scope
        self.scope = Scope(parent=outer)
        saved = set(self.taken)
        try:
            params = []
            types = ["unknown", "int"] if chained and source.name == "each_with_index" else \
                ["int"] if chained and source.name == "times" else ["unknown"] * count
            for param, kind in zip(block.params, types, strict=False):
                if not python_identifier_ok(param):
                    self.refuse("NAME_UNSUPPORTED", f"Le nom '{param}' n'a pas d'équivalent Python sûr.", block)
                python = free_name(param, self.module_names)  # local to the comprehension or the lambda
                self.scope.names[param] = python
                self.assign_type(python, kind)
                params.append(self.expr("identifier", block, python, kind))
            body = self.expression(block.body[0])
        finally:
            self.scope = outer
            self.taken = saved
        lam = self.expr("call", block, "block", operator="rb_block",
                        operands=(self.expr("identifier", block, "lambda", operator="rb"), *params, body))
        return self.rb(node, name, [*args, lam], result, receiver)


def replace_node(node: N, **fields: object) -> N:
    copy = N(node.kind, node)
    copy.__dict__.update({k: v for k, v in node.__dict__.items() if k not in ("kind", "line", "col")})
    copy.__dict__.update(fields)
    return copy


def _expression_like(node: N) -> bool:
    return node.kind not in ("assign", "multi_assign", "constant", "while", "for", "begin", "return", "break", "next", "def", "case") and \
        not (node.kind == "if" and (len(node.body) != 1 or len(node.orelse) > 1)) and \
        not (node.kind == "call" and node.receiver is None and node.name in ("raise", "loop", "require_relative")) and \
        not (node.kind == "call" and node.block is not None and (node.name in LOOP_METHODS and node.name != "each_with_index" or node.name == "loop"))


def _walk_loop_level(body: list[IRStatement]) -> list[IRStatement]:
    """The statements of a loop body, without those of nested loops (whose break is theirs)."""
    found: list[IRStatement] = []
    for stmt in body:
        found.append(stmt)
        if stmt.condition_stmt:
            found.extend(_walk_loop_level(list(stmt.condition_stmt.consequent + stmt.condition_stmt.alternate)))
        if stmt.exception_stmt:
            ex = stmt.exception_stmt
            found.extend(_walk_loop_level(list(ex.try_body + ex.catch_body + ex.finally_body)))
    return found


def _reads(expr: IRExpression | None, names: set[str]) -> set[str]:
    if expr is None:
        return set()
    found = {expr.raw} if expr.kind == "identifier" and expr.operator is None and expr.raw in names else set()
    for operand in expr.operands:
        found |= _reads(operand, names)
    return found


def _read_before_assigned(body: list[IRStatement] | tuple[IRStatement, ...], candidates: set[str]) -> set[str]:
    """The candidates that a path through `body` may read before assigning them (definite assignment)."""
    needed: set[str] = set()

    def run(stmts: tuple[IRStatement, ...] | list[IRStatement], assigned: set[str]) -> set[str]:
        assigned = set(assigned)
        for stmt in stmts:
            assigned = step(stmt, assigned)
        return assigned

    def read(expr: IRExpression | None, assigned: set[str]) -> None:
        needed.update(_reads(expr, candidates) - assigned)

    def step(stmt: IRStatement, assigned: set[str]) -> set[str]:
        kind = stmt.kind
        if kind == "assignment":
            read(stmt.expression, assigned)
            target = stmt.target
            if target is not None and target.kind == "identifier":
                return assigned | {target.raw}
            if target is not None and target.kind == "array":
                return assigned | {t.raw for t in target.operands}
            read(target, assigned)
            return assigned
        if kind == "declaration" and stmt.variable_decl is not None:
            read(stmt.variable_decl.initializer, assigned)
            return assigned | {stmt.variable_decl.name}
        if kind in ("expression",):
            read(stmt.expression, assigned)
            return assigned
        if kind == "return" and stmt.return_stmt is not None:
            read(stmt.return_stmt.value, assigned)
            return assigned
        if kind == "condition" and stmt.condition_stmt is not None:
            c = stmt.condition_stmt
            read(c.test, assigned)
            return run(c.consequent, assigned) & run(c.alternate, assigned)
        if kind == "loop" and stmt.loop_stmt is not None:
            lp = stmt.loop_stmt
            read(lp.condition, assigned)
            read(lp.iterable, assigned)
            inner = assigned | {n.strip() for n in (lp.binding_name or "").split(",") if n.strip()}
            run(lp.body, inner)
            return assigned  # the body may not run
        if kind == "exception" and stmt.exception_stmt is not None:
            ex = stmt.exception_stmt
            read(ex.message_expr, assigned)
            if ex.action == "raise":
                return assigned
            run(ex.try_body, assigned)  # an exception may stop it anywhere
            run(ex.catch_body, assigned | ({ex.binding_name} if ex.binding_name else set()))
            run(ex.finally_body, assigned)
            return assigned
        return assigned

    run(body, set())
    return needed


def collect_signatures(path: str, tree: list[N]) -> dict[str, Signature]:
    found: dict[str, Signature] = {}
    for node in tree:
        if node.kind == "def":
            required = sum(1 for p in node.params if p.default is None)
            found.setdefault(node.name, Signature(node.name, path, required, len(node.params), node.line))
    return found


def lower_module(path: str, tree: list[N], comments: list[tuple[int, str]], visible: dict[str, Signature]) -> tuple[IRModule, dict[str, set[str]]]:
    """Lower one file, iterating until the types of its variables are stable (they start unknown)."""
    types: dict[str, str | None] = {}
    for _ in range(12):
        lowerer = Lowerer(path, tree, comments, visible, types)
        module = lowerer.module()
        found = dict(lowerer.assigned)
        if found == types:
            if not any(v is None or v == "bottom" for v in found.values()):
                return module, lowerer.used
            found = {k: "unknown" if v is None or v == "bottom" else v for k, v in found.items()}
        types = found
    lowerer = Lowerer(path, tree, comments, visible, {k: "unknown" for k in types})
    return lowerer.module(), lowerer.used


_DYNAMIC = IRType(id="t_dynamic", name="dynamic", kind="unknown")


def bind_imports(module: IRModule, used: dict[str, set[str]], resolve: Callable[[str], str | None]) -> IRModule:
    """Each require_relative imports, from the file that defines them, the methods this file calls."""
    imports: list[IRImport] = []
    by_path: dict[str, IRImport] = {}
    for imp in module.imports:
        target = resolve(imp.source)
        if target is not None:
            by_path[target] = imp
        imports.append(imp)
    extra: list[IRImport] = []
    for path, names in sorted(used.items()):
        bindings = tuple(IRImportBinding(n, n) for n in sorted(names))
        if path in by_path:
            imp = by_path[path]
            imports[imports.index(imp)] = replace(imp, bindings=bindings, symbols=tuple(sorted(names)))
        else:
            relative = posixpath.relpath(path, posixpath.dirname(module.path) or ".").removesuffix(".rb")
            extra.append(IRImport(id=generate_stable_id("imp", path, module.path), source=relative, is_relative=True,
                                  import_kind="symbols", bindings=bindings, symbols=tuple(sorted(names))))
    kept = [i if i.bindings else replace(i, import_kind="side_effect") for i in imports]
    return replace(module, imports=tuple(kept + extra))


__all__ = ["RESERVED", "Lowerer", "Refused", "Signature", "bind_imports", "collect_signatures", "lower_module"]
