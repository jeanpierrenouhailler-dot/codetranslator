"""PHP tree -> IR, with PHP's semantics made explicit.

The IR keeps PHP's operations: an operation of the language is a call whose callee is an `identifier`
with the operator "php" (raw: the operation), written by the Python generator as plain Python where the
types proven here make PHP and Python agree, and otherwise as a call to the helpers of
languages/python/phprt.py. What the lowering settles:
- names: each variable of a function gets a Python name (PHP functions see only their own variables);
  a variable that may be read before it is assigned starts as None (PHP reads null);
- types: the type each variable keeps (int, float, str, bool, array…), found by iterating over the
  assignments of its function until it is stable;
- values: PHP arrays are values: an array read from a variable and stored elsewhere is copied (cp),
  a parameter the function modifies is copied when the function starts;
- functions: their parameters (types checked at the call when the argument's type is not proven),
  their return type, and the files of the project that define them (require_once).
"""

from __future__ import annotations

import itertools
import posixpath
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, SourceLocation, SourcePosition
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRClass,
    IRCondition,
    IRConstant,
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

from .names import EXCEPTION_CLASSES, free_name, python_function_name
from .parser import N

PARSER_LABEL = "php-recursive-descent (sous-ensemble PHP 8.4)"
ADAPTER_VERSION = "0.1.0"
_SCALARS = ("int", "float", "str", "bool", "null")
_NUMBERS = ("int", "float")
# Built-in functions: PHP name -> (helper of phprt.py, minimum, maximum arguments, type of the value, first argument by reference).
_BUILTINS: dict[str, tuple[str, int, int, str, bool]] = {
    "strlen": ("_php_strlen", 1, 1, "int", False), "strtolower": ("_php_strtolower", 1, 1, "str", False),
    "strtoupper": ("_php_strtoupper", 1, 1, "str", False), "ucfirst": ("_php_ucfirst", 1, 1, "str", False),
    "lcfirst": ("_php_lcfirst", 1, 1, "str", False), "ucwords": ("_php_ucwords", 1, 2, "str", False),
    "trim": ("_php_trim", 1, 2, "str", False), "ltrim": ("_php_ltrim", 1, 2, "str", False), "rtrim": ("_php_rtrim", 1, 2, "str", False),
    "chop": ("_php_rtrim", 1, 2, "str", False),
    "str_repeat": ("_php_str_repeat", 2, 2, "str", False), "str_pad": ("_php_str_pad", 2, 4, "str", False),
    "substr": ("_php_substr", 2, 3, "str", False), "strpos": ("_php_strpos", 2, 3, "any", False),
    "stripos": ("_php_stripos", 2, 3, "any", False), "strrpos": ("_php_strrpos", 2, 3, "any", False),
    "str_contains": ("_php_str_contains", 2, 2, "bool", False), "str_starts_with": ("_php_str_starts_with", 2, 2, "bool", False),
    "str_ends_with": ("_php_str_ends_with", 2, 2, "bool", False), "str_replace": ("_php_str_replace", 3, 3, "any", False),
    "substr_count": ("_php_substr_count", 2, 2, "int", False), "strrev": ("_php_strrev", 1, 1, "str", False),
    "str_split": ("_php_str_split", 1, 2, "array", False), "explode": ("_php_explode", 2, 3, "array", False),
    "implode": ("_php_implode", 1, 2, "str", False), "join": ("_php_implode", 1, 2, "str", False),
    "sprintf": ("_php_sprintf", 1, 99, "str", False), "printf": ("_php_printf", 1, 99, "int", False),
    "number_format": ("_php_number_format", 1, 4, "str", False), "strcmp": ("_php_strcmp", 2, 2, "int", False),
    "strcasecmp": ("_php_strcasecmp", 2, 2, "int", False), "ord": ("_php_ord", 1, 1, "int", False), "chr": ("_php_chr", 1, 1, "str", False),
    "abs": ("_php_abs", 1, 1, "any", False), "max": ("_php_max", 1, 99, "any", False), "min": ("_php_min", 1, 99, "any", False),
    "floor": ("_php_floor", 1, 1, "float", False), "ceil": ("_php_ceil", 1, 1, "float", False),
    "round": ("_php_round_fn", 1, 2, "float", False), "sqrt": ("_php_sqrt", 1, 1, "float", False),
    "pow": ("_php_pow_fn", 2, 2, "any", False), "intdiv": ("_php_intdiv", 2, 2, "int", False), "fmod": ("_php_fmod", 2, 2, "float", False),
    "array_sum": ("_php_array_sum", 1, 1, "any", False), "array_product": ("_php_array_product", 1, 1, "any", False),
    "intval": ("_php_int", 1, 1, "int", False), "floatval": ("_php_float", 1, 1, "float", False), "doubleval": ("_php_float", 1, 1, "float", False),
    "boolval": ("_php_t", 1, 1, "bool", False), "strval": ("_php_s", 1, 1, "str", False),
    "is_numeric": ("_php_is_numeric", 1, 1, "bool", False), "gettype": ("_php_gettype", 1, 1, "str", False),
    "get_debug_type": ("_php_get_debug_type", 1, 1, "str", False),
    "count": ("_php_count", 1, 1, "int", False), "sizeof": ("_php_count", 1, 1, "int", False),
    "array_keys": ("_php_array_keys", 1, 2, "array", False), "array_values": ("_php_array_values", 1, 1, "array", False),
    "in_array": ("_php_in_array", 2, 3, "bool", False), "array_search": ("_php_array_search", 2, 3, "any", False),
    "array_key_exists": ("_php_array_key_exists", 2, 2, "bool", False), "key_exists": ("_php_array_key_exists", 2, 2, "bool", False),
    "array_merge": ("_php_array_merge", 0, 99, "array", False), "array_combine": ("_php_array_combine", 2, 2, "array", False),
    "array_flip": ("_php_array_flip", 1, 1, "array", False), "array_slice": ("_php_array_slice", 2, 4, "array", False),
    "array_map": ("_php_array_map", 2, 99, "array", False), "array_filter": ("_php_array_filter", 1, 3, "array", False),
    "array_reduce": ("_php_array_reduce", 2, 3, "any", False), "array_reverse": ("_php_array_reverse", 1, 2, "array", False),
    "array_unique": ("_php_array_unique", 1, 1, "array", False), "array_count_values": ("_php_array_count_values", 1, 1, "array", False),
    "array_fill": ("_php_array_fill", 3, 3, "array", False), "array_key_first": ("_php_array_key_first", 1, 1, "any", False),
    "array_key_last": ("_php_array_key_last", 1, 1, "any", False), "array_is_list": ("_php_array_is_list", 1, 1, "bool", False),
    "array_chunk": ("_php_array_chunk", 2, 3, "array", False), "array_column": ("_php_array_column", 2, 2, "array", False),
    "array_diff": ("_php_array_diff", 1, 99, "array", False), "array_intersect": ("_php_array_intersect", 1, 99, "array", False),
    "range": ("_php_range", 2, 3, "array", False),
    "array_push": ("_php_array_push", 1, 99, "int", True), "array_pop": ("_php_array_pop", 1, 1, "any", True),
    "array_shift": ("_php_array_shift", 1, 1, "any", True), "array_unshift": ("_php_array_unshift", 1, 99, "int", True),
    "sort": ("_php_sort", 1, 1, "bool", True), "rsort": ("_php_rsort", 1, 1, "bool", True), "usort": ("_php_usort", 2, 2, "bool", True),
    "uasort": ("_php_uasort", 2, 2, "bool", True), "uksort": ("_php_uksort", 2, 2, "bool", True), "asort": ("_php_asort", 1, 1, "bool", True),
    "arsort": ("_php_arsort", 1, 1, "bool", True), "ksort": ("_php_ksort", 1, 1, "bool", True), "krsort": ("_php_krsort", 1, 1, "bool", True),
    "print_r": ("_php_print_r", 1, 2, "any", False), "var_dump": ("_php_var_dump", 1, 99, "null", False),
    "var_export": ("_php_var_export", 1, 2, "any", False), "get_class": ("_php_get_class", 1, 1, "str", False),
}
_TYPE_TESTS = {"is_int": "int", "is_integer": "int", "is_long": "int", "is_float": "float", "is_double": "float", "is_string": "str",
               "is_bool": "bool", "is_array": "array", "is_null": "null"}
_CALLBACKS = {"array_map": 0, "array_filter": 1, "array_reduce": 1, "usort": 1, "uasort": 1, "uksort": 1}
_REFUSED_FUNCTIONS = {
    "rand": "rand n'est pas pris en charge : les suites aléatoires diffèrent d'un langage à l'autre.",
    "mt_rand": "mt_rand n'est pas pris en charge : les suites aléatoires diffèrent d'un langage à l'autre.",
    "random_int": "random_int n'est pas pris en charge : le hasard n'est pas reproductible.",
    "shuffle": "shuffle n'est pas pris en charge : le hasard n'est pas reproductible.",
    "array_rand": "array_rand n'est pas pris en charge : le hasard n'est pas reproductible.",
    "time": "time n'est pas pris en charge.", "microtime": "microtime n'est pas pris en charge.", "date": "date n'est pas pris en charge.",
    "mktime": "mktime n'est pas pris en charge.", "sleep": "sleep n'est pas pris en charge.", "usleep": "usleep n'est pas pris en charge.",
    "fopen": "Les fichiers (fopen) ne sont pas pris en charge.", "file_get_contents": "Les fichiers ne sont pas pris en charge.",
    "file_put_contents": "Les fichiers ne sont pas pris en charge.", "fgets": "La lecture de l'entrée (fgets) n'est pas prise en charge.",
    "readline": "La lecture de l'entrée (readline) n'est pas prise en charge.", "file": "Les fichiers ne sont pas pris en charge.",
    "json_encode": "json_encode n'est pas encore pris en charge.", "json_decode": "json_decode n'est pas encore pris en charge.",
    "preg_match": "Les expressions régulières (preg_*) ne sont pas encore prises en charge.",
    "preg_replace": "Les expressions régulières (preg_*) ne sont pas encore prises en charge.",
    "preg_split": "Les expressions régulières (preg_*) ne sont pas encore prises en charge.",
    "preg_match_all": "Les expressions régulières (preg_*) ne sont pas encore prises en charge.",
    "mb_strlen": "Les fonctions mb_* (extension mbstring) ne sont pas prises en charge.",
    "mb_substr": "Les fonctions mb_* (extension mbstring) ne sont pas prises en charge.",
    "mb_strtoupper": "Les fonctions mb_* (extension mbstring) ne sont pas prises en charge.",
    "mb_strtolower": "Les fonctions mb_* (extension mbstring) ne sont pas prises en charge.",
    "define": "define() n'est pris en charge qu'au niveau du fichier, avec un nom littéral : préférez const.",
    "compact": "compact n'est pas pris en charge.", "extract": "extract n'est pas pris en charge.",
    "func_get_args": "func_get_args n'est pas pris en charge : utilisez ...$args.", "call_user_func": "call_user_func n'est pas pris en charge.",
    "call_user_func_array": "call_user_func_array n'est pas pris en charge.", "function_exists": "function_exists n'est pas pris en charge.",
    "array_walk": "array_walk (passage par référence) n'est pas pris en charge.", "array_splice": "array_splice n'est pas pris en charge.",
    "serialize": "serialize n'est pas pris en charge.", "unserialize": "unserialize n'est pas pris en charge.",
    "ctype_digit": "Les fonctions ctype_* (extension ctype) ne sont pas prises en charge.",
    "ctype_alpha": "Les fonctions ctype_* (extension ctype) ne sont pas prises en charge.",
    "error_log": "error_log n'est pas pris en charge.", "assert": "assert n'est pas pris en charge.",
    "set_error_handler": "set_error_handler n'est pas pris en charge.", "ini_set": "ini_set n'est pas pris en charge.",
    "error_reporting": "error_reporting n'est pas pris en charge.", "spl_autoload_register": "spl_autoload_register n'est pas pris en charge.",
}
_CONSTANTS: dict[str, tuple[object, str]] = {
    "PHP_EOL": ("\n", "str"), "PHP_INT_MAX": (2 ** 63 - 1, "int"), "PHP_INT_MIN": (-(2 ** 63), "int"), "PHP_INT_SIZE": (8, "int"),
    "PHP_FLOAT_EPSILON": (2.220446049250313e-16, "float"), "PHP_FLOAT_MAX": (1.7976931348623157e308, "float"),
    "PHP_FLOAT_MIN": (2.2250738585072014e-308, "float"), "PHP_FLOAT_DIG": (15, "int"), "M_PI": (3.141592653589793, "float"),
    "M_E": (2.718281828459045, "float"), "M_SQRT2": (1.4142135623730951, "float"), "NAN": ("nan", "float"), "INF": ("inf", "float"),
    "STR_PAD_LEFT": (0, "int"), "STR_PAD_RIGHT": (1, "int"), "STR_PAD_BOTH": (2, "int"), "ARRAY_FILTER_USE_KEY": (2, "int"),
    "ARRAY_FILTER_USE_BOTH": (1, "int"), "SORT_REGULAR": (0, "int"), "E_ALL": (32767, "int"),
}
_REFUSED_CONSTANTS = {"PHP_VERSION", "PHP_OS", "PHP_OS_FAMILY", "PHP_MAJOR_VERSION", "PHP_MINOR_VERSION", "STDIN", "STDOUT", "STDERR",
                      "DIRECTORY_SEPARATOR", "PHP_FLOAT_DIG"}
_WRITES_FIRST = frozenset(name for name, spec in _BUILTINS.items() if spec[4])


class Refused(Exception):
    def __init__(self, code: str, message: str, line: int, col: int, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.line, self.col, self.hint = code, message, line, col, hint


@dataclass
class Param:
    name: str
    type: str | None
    has_default: bool
    variadic: bool


@dataclass
class FunctionInfo:
    """A function of the project: what its callers need to know."""

    name: str  # as declared
    python: str
    path: str
    params: list[Param]
    rtype: str | None
    returns: str = "any"  # the type its value is proven to have
    strict: bool = False  # declared in a file with strict_types=1


@dataclass
class ClassInfo:
    name: str
    python: str
    path: str
    parent: str  # the Python name of the parent class


@dataclass
class Fn:
    """A Python scope being written: a function, or the module's top level."""

    info: FunctionInfo | None
    names: dict[str, str] = field(default_factory=dict)  # PHP variable -> Python name
    types: dict[str, str] = field(default_factory=dict)  # PHP variable -> type proven for the whole function
    assigned: dict[str, str] = field(default_factory=dict)  # PHP variable -> join of the types assigned (this pass)
    maybe_undefined: set[str] = field(default_factory=set)
    aliased: set[str] = field(default_factory=set)  # variables that may share their array with another (uncopied parameters, foreach values)
    breakables: list[str] = field(default_factory=list)  # "loop" or "switch" for each enclosing construct
    caught: set[str] = field(default_factory=set)
    strings: set[str] = field(default_factory=set)  # variables assigned a string: $s[i] = … on them is refused
    stored: dict[str, N] = field(default_factory=dict)  # variables whose elements are assigned ($a[k] = …), with the first
    temps: itertools.count = field(default_factory=lambda: itertools.count(1))


def _join(a: str | None, b: str) -> str:
    if a is None or a == "bottom":
        return b
    if b == "bottom":
        return a
    return a if a == b else "any"


def _t(name: str) -> IRType:
    return IRType(id=f"t_{name}", name=name, kind="primitive" if name in _SCALARS else "unknown")


def _type(e: IRExpression) -> str:
    return e.value_type.name if e.value_type else "any"


def _declared(text: str | None) -> str:
    """The type a declared PHP type proves: int, float, str, bool, array, or any."""
    if text is None:
        return "any"
    return {"int": "int", "float": "float", "string": "str", "bool": "bool", "array": "array", "false": "bool", "true": "bool",
            "null": "null", "void": "null"}.get(text, "any")


def _is_lvalue_read(node: N) -> bool:
    return node.kind in ("var", "index", "const")


def _walk(nodes: object) -> list[N]:
    """Every node under `nodes` (lists, tuples and fields of nodes), depth first."""
    found: list[N] = []
    stack: list[object] = [nodes]
    while stack:
        item = stack.pop()
        if isinstance(item, N):
            found.append(item)
            if item.kind in ("closure", "arrow"):
                stack.extend(v for k, v in item.__dict__.items() if k not in ("kind", "line", "col", "body"))
                continue
            stack.extend(v for k, v in item.__dict__.items() if k not in ("kind", "line", "col"))
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return found


class Lowerer:
    def __init__(self, path: str, tree: list[N], comments: list[tuple[int, str]], functions: dict[str, FunctionInfo],
                 classes: dict[str, ClassInfo], constants: dict[str, tuple[str, str]], resolve: Callable[[N], str | None],
                 types: dict[str, dict[str, str]] | None = None) -> None:
        self.path = path
        self.tree = tree
        self.comments = comments
        self.functions = functions  # lower-case name -> function, of this file and of the project
        self.classes = classes  # lower-case name -> class of the program (exceptions)
        self.constants = constants  # name -> (path, type)
        self.resolve = resolve
        self.known_types = types or {}  # scope -> PHP variable -> type, from the previous pass
        self.found_types: dict[str, dict[str, str]] = {}
        self.ids = itertools.count(1)
        self.diagnostics: list[Diagnostic] = []
        self.strict = any(n.kind == "declare" and n.strict for n in tree)
        self.used: dict[str, set[str]] = {}  # path of another file -> Python names imported from it
        self.module_names: set[str] = set()
        self.fn = Fn(None)
        self.scope_key = "<file>"
        self.file_used = False
        self.counters: set[str] = set()
        self.current_body: list[N] = []

    # -- helpers ---------------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at.line if at else 1, at.col if at else 1, hint)

    def uid(self, prefix: str) -> str:
        return generate_stable_id(prefix, self.path, str(next(self.ids)))

    def loc(self, node: N | None) -> SourceLocation | None:
        if node is None:
            return None
        start = SourcePosition(max(1, node.line), max(1, node.col))
        return SourceLocation(self.path, start, SourcePosition(start.line, start.column + 1), "php")

    def stmt(self, kind: str, at: N | None, **fields: object) -> IRStatement:
        return IRStatement(id=self.uid("stmt"), kind=kind, location=self.loc(at), **fields)  # type: ignore[arg-type]

    def e(self, kind: str, at: N | None, raw: str = "", typ: str = "any", **fields: object) -> IRExpression:
        return IRExpression(id=self.uid("expr"), kind=kind, raw=raw, value_type=_t(typ), location=self.loc(at), **fields)  # type: ignore[arg-type]

    def lit(self, at: N | None, value: object) -> IRExpression:
        if value is None:
            return self.e("literal", at, "null", "null", literal_type="null")
        if isinstance(value, bool):
            return self.e("literal", at, "true" if value else "false", "bool", literal_type="bool")
        if isinstance(value, int):
            return self.e("literal", at, str(value), "int", literal_type="int")
        if isinstance(value, float):
            return self.e("literal", at, repr(value), "float", literal_type="float")
        return self.e("literal", at, str(value), "str", literal_type="string")

    def php(self, op: str, at: N | None, *args: IRExpression, typ: str = "any") -> IRExpression:
        callee = self.e("identifier", at, op, operator="php")
        return self.e("call", at, op, typ, operands=(callee, *args), operator="php")

    def binary(self, op: str, at: N | None, left: IRExpression, right: IRExpression, typ: str) -> IRExpression:
        """A plain Python operator: the types make PHP's and Python's results the same."""
        return self.e("binary", at, op, typ, operands=(left, right), operator=op)

    def ident(self, name: str, at: N | None, typ: str = "any", operator: str | None = None) -> IRExpression:
        return self.e("identifier", at, name, typ, operator=operator)

    def temp(self, at: N | None, typ: str = "any") -> IRExpression:
        name = f"_php_t{next(self.fn.temps)}"
        return self.ident(name, at, typ)

    # -- variables ---------------------------------------------------------------------------------
    def python_name(self, name: str) -> str:
        found = self.fn.names.get(name)
        if found is None:
            taken = set(self.fn.names.values()) | self.module_names
            found = free_name(name, taken)
            self.fn.names[name] = found
        return found

    def var_type(self, name: str) -> str:
        known = self.known_types.get(self.scope_key, {})
        return self.fn.types.get(name) or known.get(name) or "bottom"

    def read_var(self, node: N) -> IRExpression:
        return self.ident(self.python_name(node.name), node, self.var_type(node.name))

    def undefined_prelude(self, body: list[N], start: set[str]) -> list[IRStatement]:
        """The variables a scope may read before assigning them start as None, as PHP reads them (null)."""
        maybe = DefiniteAssignment().run(body, start)
        self.fn.maybe_undefined = maybe
        for name in maybe:
            self.note_assign(name, "null")
        return [self.stmt("assignment", None, target=self.ident(self.python_name(v), None, "null"), expression=self.lit(None, None))
                for v in sorted(maybe)]

    def note_assign(self, name: str, typ: str) -> None:
        self.fn.assigned[name] = _join(self.fn.assigned.get(name), typ)
        if typ == "str":
            self.fn.strings.add(name)
            if name in self.fn.stored:
                self.refuse("STRING_OFFSET_UNSUPPORTED", "La modification d'un caractère d'une chaîne ($s[i] = …) n'est pas prise en "
                            "charge : cette variable reçoit aussi une chaîne.", self.fn.stored[name])

    # -- module ------------------------------------------------------------------------------------
    def module(self) -> IRModule:
        functions: list[IRFunction] = []
        constants: list[IRConstant] = []
        classes: list[IRClass] = []
        statements: list[IRStatement] = []
        for node in self.tree:
            if node.kind == "function":
                self.module_names.add(python_function_name(node.name))
            elif node.kind == "class":
                self.module_names.add(self.classes[node.name.lower()].python)
            elif node.kind == "const":
                self.module_names.update(name for name, _value, _at in node.items)
        for info in self.functions.values():
            self.module_names.add(info.python)
        for cls in self.classes.values():
            self.module_names.add(cls.python)
        self.module_names.update(self.constants)
        self.current_body = [n for n in self.tree if n.kind not in ("function", "class", "const", "declare")]
        prelude = self.undefined_prelude(self.current_body, set())
        seen_code = False
        for node in self.tree:
            if node.kind == "declare":
                continue
            if node.kind == "function":
                functions.append(self.function(node))
            elif node.kind == "class":
                cls = self.classes[node.name.lower()]
                parent = IRType(id=f"t_{cls.parent}", name=cls.parent, kind="named")
                classes.append(IRClass(id=self.uid("class"), name=cls.python, base_types=(parent,), exported=True, location=self.loc(node)))
            elif node.kind == "const":
                for name, value, at in node.items:
                    constants.append(IRConstant(id=self.uid("const"), name=name, value=self.constant_value(value), exported=True,
                                                location=self.loc(at)))
            elif node.kind == "expr" and node.expr.kind == "require":
                if seen_code:
                    self.refuse("REQUIRE_POSITION", "require_once n'est pris en charge qu'en tête de fichier, avant les instructions.", node)
                self.require(node.expr)
            elif node.kind == "expr" and node.expr.kind == "call" and node.expr.name.lower() == "define":
                name, value = self.define(node.expr)
                constants.append(IRConstant(id=self.uid("const"), name=name, value=value, exported=True, location=self.loc(node)))
            else:
                seen_code = True
                statements.extend(self.statement(node))
        self.found_types["<file>"] = dict(self.fn.assigned)
        name = posixpath.splitext(posixpath.basename(self.path))[0]
        provenance = ProvenanceMetadata(source_language="php", adapter_id="php", adapter_version=ADAPTER_VERSION, parser=PARSER_LABEL)
        comments = tuple(text for line, text in self.comments if self.tree and line < self.tree[0].line or not self.tree)
        return IRModule(
            id=generate_stable_id("module", self.path), name=name, path=self.path, provenance=provenance,
            schema_version=CURRENT_IR_VERSION, imports=tuple(self.imports()), constants=tuple(constants), functions=tuple(functions),
            classes=tuple(classes), statements=tuple(prelude + statements), comments=comments, diagnostics=tuple(self.diagnostics),
        )

    def imports(self) -> list[IRImport]:
        found = []
        for path, names in sorted(self.used.items()):
            # The source is the path of the file in the project: ModuleResolver("php") finds it as it is.
            bindings = tuple(IRImportBinding(n, n) for n in sorted(names))
            found.append(IRImport(id=generate_stable_id("imp", path, self.path), source=path, is_relative=True,
                                  import_kind="symbols" if names else "side_effect", bindings=bindings, symbols=tuple(sorted(names)),
                                  resolved_path=path))
        return found

    def require(self, node: N) -> None:
        target = self.resolve(node)
        if target is None:
            self.refuse("IMPORT_UNRESOLVED", "require_once : le fichier n'est pas un fichier PHP du projet (chemin littéral, "
                        "éventuellement __DIR__ . '/fichier.php').", node, "Importez le dossier complet comme projet.")
        self.used.setdefault(target, set())

    def define(self, node: N) -> tuple[str, IRExpression]:
        if len(node.args) != 2 or node.args[0].kind != "str":
            self.refuse("UNSUPPORTED_CONSTRUCT", "define() n'est pris en charge qu'avec un nom littéral et une valeur.", node)
        return node.args[0].value, self.constant_value(node.args[1])

    def constant_value(self, node: N) -> IRExpression:
        if any(n.kind in ("var", "call", "callvar", "closure", "arrow", "new", "incdec", "assign") for n in _walk(node)):
            self.refuse("UNSUPPORTED_CONSTRUCT", "La valeur d'une constante doit être une expression constante.", node)
        return self.expr(node)

    # -- functions -----------------------------------------------------------------------------------
    def function(self, node: N) -> IRFunction:
        info = self.functions[node.name.lower()]
        outer, outer_key = self.fn, self.scope_key
        self.fn = Fn(info)
        self.scope_key = info.name
        try:
            params = []
            prelude: list[IRStatement] = []
            mutated = self.mutated_variables(node.body)
            self.current_body = node.body
            self.counters = set()
            undefined = self.undefined_prelude(node.body, {p.name for p in node.params})
            for param in node.params:
                name = self.python_name(param.name)
                typ = "array" if param.variadic else _declared(param.type)
                default = self.param_default(param) if param.default is not None else None
                if default is not None and _type(default) != typ:
                    typ = "any" if _declared(param.type) == "any" or _type(default) != "null" else typ
                    self.note_assign(param.name, _type(default))
                self.note_assign(param.name, typ)
                params.append(IRParameter(id=self.uid("param"), name=name, default_value=default, is_variadic=param.variadic,
                                          type_ref=_t(self.test_pool(param)), location=self.loc(param)))
                if param.variadic:
                    prelude.append(self.stmt("assignment", param, target=self.ident(name, param, "array"),
                                             expression=self.php("variadic", param, self.ident(name, param), typ="array")))
                elif param.name in mutated and typ in ("array", "any"):
                    prelude.append(self.stmt("assignment", param, target=self.ident(name, param, typ),
                                             expression=self.php("cp", param, self.ident(name, param, typ), typ=typ)))
                else:
                    self.fn.aliased.add(param.name)
            body = self.block(node.body)
            self.found_types[info.name] = dict(self.fn.assigned)
            return_type = IRType(id=f"t_{info.returns}", name=info.returns, kind="unknown")
            return IRFunction(id=self.uid("fn"), name=info.python, parameters=tuple(params), return_type=return_type,
                              body=tuple(undefined + prelude + body), exported=True, location=self.loc(node))
        finally:
            self.fn, self.scope_key = outer, outer_key

    def test_pool(self, param: N) -> str:
        """The values the conformance harness tries for a parameter: those of its declared type, any value otherwise."""
        if param.variadic:
            return "rest"
        return "php:" + (param.type or "")  # engine/conformance/cases.py: the values of the declared type

    def param_default(self, param: N) -> IRExpression:
        value = self.expr(param.default)
        if param.type is not None and _type(value) not in ("null", _declared(param.type)):
            if _declared(param.type) == "float" and _type(value) == "int":
                return self.lit(param.default, float(value.raw))
        return value

    def mutated_variables(self, body: list[N]) -> set[str]:
        """The variables whose array a function changes in place: $a[...] = …, $a[] = …, unset($a[…]), sort($a)…"""
        found: set[str] = set()
        for node in _walk(body):
            target = None
            if node.kind == "assign" and node.target.kind == "index" or node.kind == "incdec" and node.target.kind == "index":
                target = node.target
            elif node.kind == "unset":
                for t in node.targets:
                    if t.kind == "index":
                        root = t
                        while root.kind == "index":
                            root = root.base
                        if root.kind == "var":
                            found.add(root.name)
            elif node.kind == "call" and node.name.lower() in _WRITES_FIRST and node.args and node.args[0].kind == "var":
                found.add(node.args[0].name)
            if target is not None:
                root = target
                while root.kind == "index":
                    root = root.base
                if root.kind == "var":
                    found.add(root.name)
        return found

    # -- statements ----------------------------------------------------------------------------------
    def block(self, nodes: list[N]) -> list[IRStatement]:
        out: list[IRStatement] = []
        for node in nodes:
            out.extend(self.statement(node))
        return out

    def statement(self, node: N) -> list[IRStatement]:
        kind = node.kind
        if kind == "expr":
            return self.expression_statement(node.expr, node)
        if kind == "echo":
            args = [self.expr(a) for a in node.args]
            return [self.stmt("expression", node, expression=self.php("echo", node, *args, typ="null"))]
        if kind == "block":
            return self.block(node.body)
        if kind == "if":
            return [self.if_statement(node)]
        if kind == "while":
            return [self.while_loop(node)]
        if kind == "dowhile":
            return [self.do_while(node)]
        if kind == "for":
            return self.for_loop(node)
        if kind == "foreach":
            return self.foreach(node)
        if kind == "switch":
            return self.switch(node)
        if kind in ("break", "continue"):
            return self.jump(node)
        if kind == "return":
            return [self.return_statement(node)]
        if kind == "try":
            return [self.try_statement(node)]
        if kind == "unset":
            return [s for target in node.targets for s in self.unset(target)]
        if kind == "function":
            self.refuse("NESTED_FUNCTION", "Une fonction déclarée dans un bloc n'est pas prise en charge.", node)
        if kind in ("class", "const", "declare"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{kind} n'est pris en charge qu'au niveau du fichier.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction non prise en charge : {kind}.", node)

    def expression_statement(self, expr: N, at: N) -> list[IRStatement]:
        kind = expr.kind
        if kind == "assign":
            return self.assignment(expr)
        if kind == "destructure":
            return self.destructure(expr)
        if kind == "incdec":
            return self.increment(expr.target, expr.op, expr)
        if kind == "throw":
            return [self.stmt("exception", expr, exception_stmt=IRException(id=self.uid("exc"), action="raise",
                                                                             message_expr=self.value(expr.expr), location=self.loc(expr)))]
        if kind == "exit":
            if self.fn.info is not None:
                self.refuse("EXIT_UNSUPPORTED", "exit() et die() ne sont pris en charge qu'au niveau du fichier, pas dans une fonction.", expr)
            args = [self.value(expr.value)] if expr.value is not None else []
            return [self.stmt("expression", expr, expression=self.php("exit", expr, *args, typ="null"))]
        if kind == "require":
            self.refuse("REQUIRE_POSITION", "require_once n'est pris en charge qu'en tête de fichier.", expr)
        if kind == "call" and expr.name.lower() in _WRITES_FIRST:
            return [self.stmt("expression", at, expression=self.expr(expr))]
        return [self.stmt("expression", at, expression=self.expr(expr))]

    # -- assignments ---------------------------------------------------------------------------------
    def value(self, node: N) -> IRExpression:
        """An expression whose value is stored or kept: an array read from a variable is copied (PHP arrays are values)."""
        result = self.expr(node)
        # $a = $b = [...]: the inner assignment gives the array of $b, which $a must not share.
        if (_is_lvalue_read(node) or node.kind == "assign") and _type(result) in ("array", "any"):
            return self.php("cp", node, result, typ=_type(result))
        return result

    def assignment(self, node: N) -> list[IRStatement]:
        target, op = node.target, node.op
        if op == "??=":
            test = self.php("is_null", node, self.expr(target), typ="bool")
            body = self.assignment(N("assign", node, op="=", target=target, value=node.value))
            return [self.stmt("condition", node, condition_stmt=IRCondition(id=self.uid("cond"), test=test, consequent=tuple(body)))]
        if op != "=":
            binary = N("binary", node, op=op[:-1], left=target, right=node.value)
            if target.kind == "index" and not self.simple_key(target):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"{op} sur un élément dont l'indice a des effets (appel, ++) n'est pas pris en charge.", node)
            return self.assignment(N("assign", node, op="=", target=target, value=binary))
        if target.kind == "var":
            value = self.value(node.value)
            self.note_assign(target.name, _type(value))
            self.fn.aliased.discard(target.name)
            return [self.stmt("assignment", node, target=self.ident(self.python_name(target.name), target, _type(value)), expression=value)]
        return self.element_store(target, self.value(node.value), node)

    def simple_key(self, target: N) -> bool:
        node = target
        while node.kind == "index":
            if node.key is not None and any(n.kind in ("call", "callvar", "incdec", "assign") for n in _walk(node.key)):
                return False
            node = node.base
        return True

    def element_store(self, target: N, value: IRExpression, at: N) -> list[IRStatement]:
        """$a[k] = v, $a[] = v, $a[k][j] = v: the array of the variable is changed in place (made an array if it was null)."""
        chain: list[N] = []
        root = target
        while root.kind == "index":
            chain.append(root)
            root = root.base
        chain.reverse()
        if root.kind != "var":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Seul l'élément d'un tableau rangé dans une variable peut être modifié.", at)
        statements: list[IRStatement] = []
        root_type = self.var_type(root.name)
        name = self.python_name(root.name)
        if root_type == "str" or root.name in self.fn.strings:
            self.refuse("STRING_OFFSET_UNSUPPORTED", "La modification d'un caractère d'une chaîne ($s[i] = …) n'est pas prise en charge.", at)
        self.fn.stored.setdefault(root.name, at)
        if root_type != "array":
            statements.append(self.stmt("assignment", at, target=self.ident(name, root, "array"),
                                        expression=self.php("vivify", at, self.ident(name, root), typ="array")))
        self.note_assign(root.name, "array")
        container = self.ident(name, root, "array")
        for level in chain[:-1]:
            key = self.key(level.key) if level.key is not None else None
            container = self.php("dim", level, container, *([key] if key else []), typ="array")
        last = chain[-1]
        if last.key is None:
            statements.append(self.stmt("expression", at, expression=self.php("push", at, container, value, typ="null")))
        else:
            target_expr = self.php("index", last, container, self.key(last.key), typ="any")
            statements.append(self.stmt("assignment", at, target=target_expr, expression=value))
        return statements

    def key(self, node: N) -> IRExpression:
        """An array key: PHP normalizes it ("5" is 5, true is 1…) unless its type proves it needs nothing."""
        if node.kind == "str":
            value = node.value
            if value == "0" or (value[:1] in "123456789" or value[:1] == "-" and value[1:2] in "123456789") and value.lstrip("-").isdigit() \
                    and -(2 ** 63) <= int(value) <= 2 ** 63 - 1:
                return self.lit(node, int(value))
            return self.lit(node, value)
        key = self.expr(node)
        if _type(key) == "int":
            return key
        return self.php("key", node, key, typ="any")

    def increment(self, target: N, op: str, at: N) -> list[IRStatement]:
        helper = "inc" if op == "++" else "dec"
        if target.kind == "var":
            current = self.read_var(target)
            typ = _type(current)
            if target.name in self.counters:
                value = self.binary("+" if op == "++" else "-", at, current, self.lit(at, 1), "int")
            elif typ == "float":
                value = self.binary("+" if op == "++" else "-", at, current, self.lit(at, 1.0), "float")
            else:
                value = self.php(helper, at, current, typ="any")
            self.note_assign(target.name, _type(value))
            return [self.stmt("assignment", at, target=self.ident(self.python_name(target.name), target, _type(value)), expression=value)]
        if not self.simple_key(target):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{op} sur un élément dont l'indice a des effets n'est pas pris en charge.", at)
        current = self.expr(target)
        return self.element_store(target, self.php(helper, at, current), at)

    def destructure(self, node: N) -> list[IRStatement]:
        targets = node.targets
        for target in targets:
            if target is not None and target.kind != "var":
                self.refuse("UNSUPPORTED_CONSTRUCT", "Seules des variables sont prises en charge dans une déstructuration.", target)
        names = [self.ident(self.python_name(t.name), t) if t is not None else self.ident("_", node) for t in targets]
        if node.value.kind == "array" and len(node.value.items) == len(targets) and all(k is None and not s for k, _v, s in node.value.items):
            values = [self.value(v) for _k, v, _s in node.value.items]
            for target, value in zip(targets, values, strict=True):
                if target is not None:
                    self.note_assign(target.name, _type(value))
            left = self.e("array", node, operands=tuple(names))
            right = self.e("array", node, operands=tuple(values))
            return [self.stmt("assignment", node, target=left, expression=right)]
        value = self.expr(node.value)
        for target in targets:
            if target is not None:
                self.note_assign(target.name, "any")
        left = self.e("array", node, operands=tuple(names))
        return [self.stmt("assignment", node, target=left, expression=self.php("unpack", node, value, self.lit(node, len(targets))))]

    def unset(self, target: N) -> list[IRStatement]:
        if target.kind == "var":
            self.note_assign(target.name, "null")
            return [self.stmt("assignment", target, target=self.ident(self.python_name(target.name), target, "null"),
                              expression=self.lit(target, None))]
        if target.kind == "index" and target.key is not None:
            container = self.expr(target.base)
            return [self.stmt("expression", target, expression=self.php("unset", target, container, self.key(target.key), typ="null"))]
        self.refuse("UNSUPPORTED_CONSTRUCT", "unset() ne s'applique qu'à une variable ou un élément de tableau.", target)

    # -- control flow ----------------------------------------------------------------------------------
    def if_statement(self, node: N) -> IRStatement:
        alternate: tuple[IRStatement, ...] = tuple(self.block(node.orelse)) if node.orelse is not None else ()
        for test, body in reversed(node.clauses[1:]):
            nested = IRCondition(id=self.uid("cond"), test=self.condition(test), consequent=tuple(self.block(body)), alternate=alternate)
            alternate = (self.stmt("condition", test, condition_stmt=nested),)
        test, body = node.clauses[0]
        first_test = self.condition(test)
        consequent = tuple(self.block(body))
        return self.stmt("condition", node, condition_stmt=IRCondition(id=self.uid("cond"), test=first_test, consequent=consequent,
                                                                       alternate=alternate))

    def condition(self, node: N) -> IRExpression:
        return self.expr(node)

    def loop_body(self, body: list[N], kind: str = "loop") -> list[IRStatement]:
        self.fn.breakables.append(kind)
        try:
            return self.block(body)
        finally:
            self.fn.breakables.pop()

    def while_loop(self, node: N) -> IRStatement:
        test = self.condition(node.test)
        body = self.loop_body(node.body)
        return self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="while", condition=test, body=tuple(body)))

    def do_while(self, node: N) -> IRStatement:
        body = self.loop_body(node.body)
        test = self.condition(node.test)
        return self.stmt("loop", node, loop_stmt=IRLoop(id=self.uid("loop"), loop_kind="do_while", condition=test, body=tuple(body)))

    def counter(self, node: N) -> str | None:
        """`for ($i = 0; $i < $n; $i++)`: $i never leaves 64 bits, its ++ is Python's += 1."""
        if len(node.test) != 1 or len(node.step) != 1 or len(node.init) != 1:
            return None
        init, test, step = node.init[0], node.test[0], node.step[0]
        if not (init.kind == "assign" and init.op == "=" and init.target.kind == "var" and init.value.kind == "int"):
            return None
        name = init.target.name
        if not (step.kind == "incdec" and step.target.kind == "var" and step.target.name == name):
            return None
        if test.kind != "binary" or test.left.kind != "var" or test.left.name != name:
            return None
        # The bound may be any expression without side effects: counting one by one from a literal, the counter cannot
        # reach the limits of the integers.
        if step.op == "++" and test.op not in ("<", "<=") or step.op == "--" and test.op not in (">", ">="):
            return None
        if any(n.kind in ("assign", "incdec", "call", "callvar", "closure", "arrow") and not (n.kind == "call" and n.name.lower() in
               ("count", "strlen", "sizeof")) or n.kind == "var" and n.name == name for n in _walk(test.right)):
            return None
        writes = [n for n in _walk(node.body) if n.kind in ("assign", "incdec") and n.target.kind == "var" and n.target.name == name]
        others = [n for n in _walk(self.current_body) if n.kind in ("assign", "incdec", "destructure", "foreach") and n is not init
                  and n is not step and (getattr(n, "target", None) is not None and n.target.kind == "var" and n.target.name == name
                                         or n.kind == "destructure" and any(t is not None and t.name == name for t in n.targets)
                                         or n.kind == "foreach" and (n.value.name == name or n.key is not None and n.key.name == name))]
        if writes or others:
            return None
        return str(name)

    def for_loop(self, node: N) -> list[IRStatement]:
        counter = self.counter(node)
        if counter is not None:
            self.counters.add(counter)
        init: list[IRStatement] = []
        for item in node.init:
            init.extend(self.expression_statement(item, item))
        if len(node.test) > 1:
            self.refuse("UNSUPPORTED_CONSTRUCT", "Une condition de for faite de plusieurs expressions n'est pas prise en charge.", node)
        test = self.condition(node.test[0]) if node.test else self.lit(node, True)
        body = self.loop_body(node.body)
        update: list[IRStatement] = []
        for item in node.step:
            update.extend(self.expression_statement(item, item))
        step = update[0] if len(update) == 1 else None
        if len(update) > 1:
            # Several updates ($i++, $j--): a condition that is always true carries them as one statement.
            step = self.stmt("condition", node, condition_stmt=IRCondition(id=self.uid("cond"), test=self.lit(node, True),
                                                                           consequent=tuple(update)))
        loop = IRLoop(id=self.uid("loop"), loop_kind="for", condition=test, update_stmt=step, body=tuple(body))
        return [*init, self.stmt("loop", node, loop_stmt=loop)]

    def foreach(self, node: N) -> list[IRStatement]:
        subject = self.expr(node.subject)
        writes_subject = node.subject.kind == "var" and node.subject.name in self.mutated_variables(node.body) | self.assigned_in(node.body)
        value_var = node.value
        key_var = node.key
        mutated = self.mutated_variables(node.body)
        element = "any"
        if node.subject.kind == "call" and node.subject.name.lower() == "range" and len(node.subject.args) == 2 \
                and all(a.kind == "int" for a in node.subject.args):
            element = "int"
        self.note_assign(value_var.name, element)
        if key_var is not None:
            self.note_assign(key_var.name, "any")
        self.fn.aliased.add(value_var.name)
        prelude = []
        if value_var.name in mutated:
            name = self.python_name(value_var.name)
            prelude.append(self.stmt("assignment", value_var, target=self.ident(name, value_var),
                                     expression=self.php("cp", value_var, self.ident(name, value_var))))
            self.fn.aliased.discard(value_var.name)
        body = prelude + self.loop_body(node.body)
        names = [self.python_name(key_var.name)] if key_var is not None else []
        names.append(self.python_name(value_var.name))
        op = "items" if key_var is not None else "values"
        iterable = self.php(op, node, subject, self.lit(node, writes_subject), typ="any")
        loop = IRLoop(id=self.uid("loop"), loop_kind="foreach", iterable=iterable, binding_name=", ".join(names), body=tuple(body))
        return [self.stmt("loop", node, loop_stmt=loop)]

    def assigned_in(self, body: list[N]) -> set[str]:
        return {n.target.name for n in _walk(body) if n.kind == "assign" and n.target.kind == "var"}

    def switch(self, node: N) -> list[IRStatement]:
        """switch: an if/elif chain on ==; each case ends with break (or return, throw, continue), or is empty (cases grouped)."""
        statements: list[IRStatement] = []
        subject = self.expr(node.subject)
        if node.subject.kind not in ("var", "int", "str", "float"):
            temp = self.temp(node, _type(subject))
            statements.append(self.stmt("assignment", node, target=temp, expression=subject))
            subject = temp
        groups: list[tuple[list[N | None], list[N], N]] = []
        pending: list[N | None] = []
        cases = node.cases
        for index, (test, body, label) in enumerate(cases):
            pending.append(test)
            if not body and index < len(cases) - 1:
                continue
            last = index == len(cases) - 1
            ends = body and body[-1].kind in ("break", "return", "continue") or body and body[-1].kind == "expr" and body[-1].expr.kind == "throw"
            if not ends and not last:
                self.refuse("SWITCH_FALLTHROUGH", "Un case qui continue dans le suivant (sans break) n'est pas pris en charge.", label)
            if body and body[-1].kind == "break" and body[-1].depth == 1:
                body = body[:-1]
            groups.append((pending, body, label))
            pending = []
        default_body: list[IRStatement] | None = None
        branches: list[tuple[IRExpression, list[IRStatement], N]] = []
        for tests, body, label in groups:
            self.fn.breakables.append("switch")
            try:
                for inner in _walk(body):
                    if inner.kind == "break" and inner.depth == 1 and not self.inside_loop(body, inner):
                        self.refuse("UNSUPPORTED_CONSTRUCT", "Un break au milieu d'un case (ailleurs qu'à sa fin) n'est pas pris en charge.", inner)
                    if inner.kind == "continue" and inner.depth == 1 and not self.inside_loop(body, inner):
                        self.refuse("UNSUPPORTED_CONSTRUCT", "continue dans un switch agit comme break : écrivez break, ou continue 2.", inner)
                lowered = self.block(body)
            finally:
                self.fn.breakables.pop()
            if None in tests:
                if len(tests) > 1 or label is not groups[-1][2]:
                    if any(t is not None for t in tests) or label is not groups[-1][2]:
                        self.refuse("UNSUPPORTED_CONSTRUCT", "default doit être le dernier cas du switch, seul.", label)
                default_body = lowered
                continue
            test_exprs = [self.php("eq", t, subject, self.expr(t), typ="bool") for t in tests if t is not None]
            test = test_exprs[0]
            for other in test_exprs[1:]:
                test = self.php("or", label, test, other, typ="bool")
            branches.append((test, lowered, label))
        alternate: tuple[IRStatement, ...] = tuple(default_body or ())
        for test, body, label in reversed(branches):
            alternate = (self.stmt("condition", label, condition_stmt=IRCondition(id=self.uid("cond"), test=test, consequent=tuple(body),
                                                                                  alternate=alternate)),)
        return statements + list(alternate)

    def inside_loop(self, body: list[N], target: N) -> bool:
        """Is `target` (a break or continue) inside a loop or switch nested in `body`?"""
        for node in _walk(body):
            if node.kind in ("while", "dowhile", "for", "foreach", "switch") and target in _walk(node.body if node.kind != "switch"
                                                                                                     else [s for _t, b, _l in node.cases for s in b]):
                return True
        return False

    def jump(self, node: N) -> list[IRStatement]:
        depth = node.depth
        stack = self.fn.breakables
        if depth < 1 or depth > len(stack):
            self.refuse("SYNTAX_ERROR", f"{node.kind} {depth} : il n'y a pas {depth} boucle(s) autour.", node)
        target = stack[-depth]
        crossed = stack[len(stack) - depth + 1:]
        if any(c == "loop" for c in crossed):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{node.kind} {depth} qui sort de plusieurs boucles n'est pas pris en charge.", node)
        if target == "switch":
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{node.kind} {depth} vers un switch n'est pas pris en charge à cet endroit.", node)
        return [self.stmt(node.kind, node)]

    def return_statement(self, node: N) -> IRStatement:
        info = self.fn.info
        if info is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", "return au niveau du fichier n'est pas pris en charge.", node)
        if node.value is None:
            value = None
        else:
            value = self.expr(node.value)
            if node.value.kind == "var" and node.value.name in self.fn.aliased and _type(value) in ("array", "any"):
                value = self.php("cp", node, value, typ=_type(value))
            elif node.value.kind == "index" and _type(value) in ("array", "any"):
                value = self.php("cp", node, value, typ=_type(value))
            value = self.return_check(value, info, node)
        return self.stmt("return", node, return_stmt=IRReturn(id=self.uid("ret"), value=value, location=self.loc(node)))

    def return_check(self, value: IRExpression, info: FunctionInfo, at: N) -> IRExpression:
        if info.rtype is None:
            return value
        declared = _declared(info.rtype)
        typ = _type(value)
        if info.rtype in ("mixed", "void"):
            return value
        if typ == declared and declared != "any":
            return value
        if declared == "float" and typ == "int":
            return self.php("float", at, value, typ="float")
        if info.rtype.startswith("?") and typ in ("null", _declared(info.rtype[1:])) and typ != "any":
            return value
        return self.php("return_check", at, value, self.lit(at, info.rtype), self.lit(at, info.name), self.lit(at, self.strict),
                        typ=declared if declared != "null" else "any")

    def try_statement(self, node: N) -> IRStatement:
        body = self.block(node.body)
        catches: list[IRStatement] = []
        for clause in node.catches:
            types = []
            for name in clause.types:
                python = self.exception_class(name, clause)
                types.append(IRType(id=f"t_{python}", name=python, kind="named"))
            binding = None
            if clause.var is not None:
                binding = self.python_name(clause.var)
                self.note_assign(clause.var, "exception")
            handler = self.block(clause.body)
            union = IRType(id="t_catch", name="|".join(t.name for t in types), kind="union", type_args=tuple(types))
            catches.append(self.stmt("exception", clause, exception_stmt=IRException(
                id=self.uid("exc"), action="try_catch", error_type=union, binding_name=binding, catch_body=tuple(handler),
                location=self.loc(clause))))
        final = tuple(self.block(node.final)) if node.final is not None else ()
        return self.stmt("exception", node, exception_stmt=IRException(id=self.uid("exc"), action="try_catch", try_body=tuple(body),
                                                                       catch_body=tuple(catches), finally_body=final, location=self.loc(node)))

    def exception_class(self, name: str, at: N) -> str:
        lowered = name.lower()
        for known, python in EXCEPTION_CLASSES.items():
            if known.lower() == lowered:
                return python
        cls = self.classes.get(lowered)
        if cls is None:
            self.refuse("CLASS_UNSUPPORTED", f"Classe inconnue : {name} (seules les exceptions sont prises en charge).", at)
        if cls.path != self.path:
            self.used.setdefault(cls.path, set()).add(cls.python)
        return cls.python

    # -- expressions -----------------------------------------------------------------------------------
    def expr(self, node: N) -> IRExpression:
        handler = getattr(self, f"x_{node.kind}", None)
        if handler is None:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression non prise en charge : {node.kind}.", node)
        return handler(node)  # type: ignore[no-any-return]

    def x_int(self, node: N) -> IRExpression:
        return self.lit(node, node.value)

    def x_float(self, node: N) -> IRExpression:
        return self.lit(node, node.value)

    def x_str(self, node: N) -> IRExpression:
        return self.lit(node, node.value)

    def x_bool(self, node: N) -> IRExpression:
        return self.lit(node, node.value)

    def x_null(self, node: N) -> IRExpression:
        return self.lit(node, None)

    def x_var(self, node: N) -> IRExpression:
        return self.read_var(node)

    def x_magic(self, node: N) -> IRExpression:
        if node.name == "__function__":
            return self.lit(node, self.fn.info.name if self.fn.info else "")
        self.refuse("UNSUPPORTED_CONSTRUCT", f"{node.name.upper()} n'est pris en charge que dans require_once.", node)

    def x_const(self, node: N) -> IRExpression:
        name = node.name
        upper = name.upper()
        if upper in _CONSTANTS:
            value, typ = _CONSTANTS[upper]
            if upper in ("NAN", "INF"):
                return self.e("literal", node, str(value), "float", literal_type="float")
            return self.lit(node, value) if typ != "float" or not isinstance(value, float) else self.lit(node, value)
        if upper in _REFUSED_CONSTANTS:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La constante {name} dépend de la machine : non prise en charge.", node)
        if name in self.constants:
            path, typ = self.constants[name]
            if path != self.path:
                self.used.setdefault(path, set()).add(name)
            return self.ident(name, node, typ)
        self.refuse("UNDEFINED_CONSTANT", f"Constante inconnue : {name}.", node)

    def x_interp(self, node: N) -> IRExpression:
        parts = [self.lit(node, p) if isinstance(p, str) else self.expr(p) for p in node.parts]
        return self.php("interp", node, *parts, typ="str")

    def x_array(self, node: N) -> IRExpression:
        items = []
        keyed = False
        for key, value, spread in node.items:
            if spread:
                items.append(self.php("spread", node, self.expr(value)))
                keyed = True
            elif key is None:
                items.append(self.value(value))
            else:
                keyed = True
                items.append(self.php("pair", key, self.key(key), self.value(value)))
        return self.php("array", node, *items, self.lit(node, keyed), typ="array")

    def x_index(self, node: N) -> IRExpression:
        if node.key is None:
            self.refuse("SYNTAX_ERROR", "$a[] ne se lit pas : il ne s'écrit qu'à gauche d'une affectation.", node)
        base = self.expr(node.base)
        typ = _type(base)
        if typ == "array":
            return self.php("index", node, base, self.key(node.key))
        if typ == "str":
            return self.php("str_offset", node, base, self.expr(node.key), typ="str")
        return self.php("get", node, base, self.expr(node.key))

    def x_assign(self, node: N) -> IRExpression:
        """An assignment inside an expression (while ($x = f())): Python's := for a variable."""
        if node.target.kind != "var" or node.op != "=":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Une affectation à l'intérieur d'une expression n'est prise en charge que sous la forme "
                        "($variable = valeur).", node)
        value = self.value(node.value)
        self.note_assign(node.target.name, _type(value))
        name = self.ident(self.python_name(node.target.name), node.target, _type(value))
        return self.php("walrus", node, name, value, typ=_type(value))

    def x_incdec(self, node: N) -> IRExpression:
        if not node.prefix or node.target.kind != "var":
            self.refuse("UNSUPPORTED_CONSTRUCT", f"{node.op} à l'intérieur d'une expression n'est pas pris en charge : écrivez-le "
                        "sur sa propre ligne.", node)
        current = self.read_var(node.target)
        value = self.php("inc" if node.op == "++" else "dec", node, current, typ="any")
        self.note_assign(node.target.name, _type(value))
        return self.php("walrus", node, self.ident(self.python_name(node.target.name), node.target), value, typ=_type(value))

    def x_unary(self, node: N) -> IRExpression:
        operand = self.expr(node.operand)
        typ = _type(operand)
        if node.op == "!":
            return self.php("not", node, operand, typ="bool")
        if node.op == "-":
            if operand.kind == "literal" and operand.literal_type in ("int", "float") and node.operand.kind in ("int", "float"):
                value = -node.operand.value
                if isinstance(value, int) and value < -(2 ** 63):
                    value = float(value)
                return self.lit(node, value)
            if typ == "float":
                return self.e("unary", node, "-", "float", operands=(operand,), operator="-")
            return self.php("neg", node, operand, typ="float" if typ == "float" else "any")
        if node.op == "+":
            return operand if typ in _NUMBERS else self.php("plus", node, operand)
        self.refuse("UNSUPPORTED_CONSTRUCT", "Les opérateurs bit à bit (~) ne sont pas pris en charge.", node)

    def x_cast(self, node: N) -> IRExpression:
        operand = self.expr(node.operand)
        typ = _type(operand)
        target = node.type
        if target == "int":
            return operand if typ == "int" else self.php("int", node, operand, typ="int")
        if target == "float":
            if typ == "float":
                return operand
            return self.php("float", node, operand, typ="float")
        if target == "bool":
            return self.php("truth", node, operand, typ="bool")
        if target == "string":
            return self.to_string(operand, node)
        if target == "array":
            return self.php("cast_array", node, operand, typ="array")
        self.refuse("UNSUPPORTED_CONSTRUCT", f"La conversion ({target}) n'est pas prise en charge.", node)

    def to_string(self, value: IRExpression, at: N) -> IRExpression:
        typ = _type(value)
        if typ == "str":
            return value
        if typ == "int":
            return self.php("str_int", at, value, typ="str")
        return self.php("s", at, value, typ="str")

    def x_binary(self, node: N) -> IRExpression:
        op = node.op
        if op in ("&&", "||", "xor"):
            left, right = self.expr(node.left), self.expr(node.right)
            return self.php({"&&": "and", "||": "or", "xor": "xor"}[op], node, left, right, typ="bool")
        if op == "??":
            return self.coalesce(node)
        if op in ("&", "|", "^", "<<", ">>"):
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Les opérateurs bit à bit ({op}) ne sont pas pris en charge.", node)
        left, right = self.expr(node.left), self.expr(node.right)
        lt, rt = _type(left), _type(right)
        if op == ".":
            return self.php("cat", node, self.to_string(left, node.left), self.to_string(right, node.right), typ="str")
        if op in ("+", "-", "*"):
            if lt == "float" and rt in _NUMBERS or rt == "float" and lt in _NUMBERS:
                return self.binary(op, node, left, right, "float")
            if op in ("+", "-") and self.small_offset(node.left, node.right):
                return self.binary(op, node, left, right, "int")  # $i + 1 on a loop counter: far from the limits of the integers
            typ = "array" if op == "+" and lt == rt == "array" else "any"  # int + int: a float when it leaves 64 bits
            return self.php({"+": "add", "-": "sub", "*": "mul"}[op], node, left, right, typ=typ)
        if op == "/":
            if lt == "float" and rt == "float" and right.kind == "literal" and float(right.raw) != 0:
                return self.binary("/", node, left, right, "float")
            if lt in _NUMBERS and right.kind == "literal" and right.literal_type == "float" and float(right.raw) != 0:
                return self.binary("/", node, left, right, "float")
            return self.php("div", node, left, right, typ="float" if "float" in (lt, rt) and lt in _NUMBERS and rt in _NUMBERS else "any")
        if op == "%":
            return self.php("mod", node, left, right, typ="int")
        if op == "**":
            return self.php("pow", node, left, right, typ="float" if "float" in (lt, rt) and lt in _NUMBERS and rt in _NUMBERS else "any")
        if op in ("==", "!=", "<>"):
            test = self.php("eq", node, left, right, typ="bool")
            return test if op == "==" else self.php("not", node, test, typ="bool")
        if op in ("===", "!=="):
            test = self.php("same", node, left, right, typ="bool")
            return test if op == "===" else self.php("not", node, test, typ="bool")
        if op in ("<", "<=", ">", ">="):
            return self.php({"<": "lt", "<=": "le", ">": "gt", ">=": "ge"}[op], node, left, right, typ="bool")
        if op == "<=>":
            return self.php("spaceship", node, left, right, typ="int")
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Opérateur non pris en charge : {op}.", node)

    def small_offset(self, left: N, right: N) -> bool:
        """A loop counter plus or minus a small integer literal."""
        return left.kind == "var" and left.name in self.counters and right.kind == "int" and abs(right.value) < 2 ** 31

    def coalesce(self, node: N) -> IRExpression:
        """$a ?? $b: the left value unless it is null (an absent key or an undefined variable is null)."""
        left_node = node.left
        if left_node.kind == "var":
            left = self.read_var(left_node)
        elif left_node.kind == "index":
            left = self.isset_read(left_node)
        else:
            left = self.expr(left_node)
        right = self.expr(node.right)
        simple = left_node.kind == "var" or left_node.kind == "index" and self.simple_key(left_node)
        return self.php("coalesce", node, left, right, self.lit(node, simple), typ=_type(left) if _type(left) == _type(right) else "any")

    def isset_read(self, node: N) -> IRExpression:
        """$a[k] read where the absent key is expected (isset, ??): no error for a value that is not an array."""
        base = self.isset_read(node.base) if node.base.kind == "index" else self.expr(node.base)
        if node.key is None:
            self.refuse("SYNTAX_ERROR", "$a[] ne se lit pas.", node)
        if _type(base) == "array":
            return self.php("index", node, base, self.key(node.key))
        return self.php("get", node, base, self.expr(node.key))

    def x_ternary(self, node: N) -> IRExpression:
        test = self.expr(node.test)
        no = self.expr(node.no)
        if node.yes is None:  # $a ?: $b
            typ = _type(test) if _type(test) == _type(no) else "any"
            return self.php("elvis", node, test, no, self.lit(node, node.test.kind == "var"), typ=typ)
        yes = self.expr(node.yes)
        typ = _type(yes) if _type(yes) == _type(no) else "any"
        return self.e("conditional", node, "?:", typ, operands=(test, yes, no))

    def x_isset(self, node: N) -> IRExpression:
        tests = []
        for arg in node.args:
            if arg.kind == "var":
                tests.append(self.php("is_set", arg, self.read_var(arg), typ="bool"))
            elif arg.kind == "index":
                if arg.key is None:
                    self.refuse("SYNTAX_ERROR", "isset($a[]) n'a pas de sens.", arg)
                base = self.isset_read(arg.base) if arg.base.kind == "index" else self.isset_base(arg.base)
                if _type(base) == "array":
                    tests.append(self.php("is_set", arg, self.php("index", arg, base, self.key(arg.key)), typ="bool"))
                else:
                    tests.append(self.php("isset", arg, base, self.expr(arg.key), typ="bool"))
            else:
                self.refuse("SYNTAX_ERROR", "isset() s'applique à des variables ou des éléments de tableau.", arg)
        result = tests[0]
        for other in tests[1:]:
            result = self.php("and", node, result, other, typ="bool")
        return result

    def isset_base(self, node: N) -> IRExpression:
        if node.kind == "var":
            return self.read_var(node)
        return self.expr(node)

    def x_empty(self, node: N) -> IRExpression:
        arg = node.args[0]
        if arg.kind == "var":
            value = self.read_var(arg)
        elif arg.kind == "index":
            value = self.isset_read(arg)
        else:
            value = self.expr(arg)
        return self.php("not", node, value, typ="bool")

    def x_print(self, node: N) -> IRExpression:
        return self.php("print", node, self.expr(node.expr), typ="int")

    def x_throw(self, node: N) -> IRExpression:
        return self.php("throw", node, self.expr(node.expr))

    def x_exit(self, node: N) -> IRExpression:
        self.refuse("EXIT_UNSUPPORTED", "exit() et die() ne sont pris en charge que comme instruction au niveau du fichier.", node)

    def x_require(self, node: N) -> IRExpression:
        self.refuse("REQUIRE_POSITION", "require_once n'est pris en charge qu'en tête de fichier, comme instruction.", node)

    def x_new(self, node: N) -> IRExpression:
        python = self.exception_class(node.cls, node)
        if len(node.args) > 3:
            self.refuse("UNSUPPORTED_CONSTRUCT", "Une exception se construit avec au plus trois arguments (message, code, précédente).", node)
        args = [self.value(a) for a in node.args]
        return self.php("new", node, self.ident(python, node), *args, typ="exception")

    def x_instanceof(self, node: N) -> IRExpression:
        python = self.exception_class(node.cls, node)
        return self.php("instanceof", node, self.expr(node.expr), self.ident(python, node), typ="bool")

    def x_method(self, node: N) -> IRExpression:
        target = self.expr(node.object)
        if _type(target) not in ("exception", "bottom"):  # bottom: the first pass, before the types of the variables are known
            self.refuse("OBJECT_UNSUPPORTED", f"->{node.name}() ne s'applique qu'à une exception attrapée par catch.", node)
        return self.php("method", node, target, self.lit(node, node.name), typ="str" if node.name == "getMessage" else "any")

    def x_match(self, node: N) -> IRExpression:
        subject = self.expr(node.subject)
        if node.subject.kind not in ("var", "int", "str", "float", "bool", "null"):
            temp = self.temp(node, _type(subject))
            first = self.php("walrus", node, temp, subject, typ=_type(subject))
        else:
            temp = subject
            first = subject
        result: IRExpression = self.php("match_error", node, temp)
        types: set[str] = set()
        arms = node.arms
        default = next((value for conditions, value, _at in arms if conditions is None), None)
        if default is not None:
            result = self.expr(default)
            types.add(_type(result))
        conditional = [(c, v, a) for c, v, a in arms if c is not None]
        for index in range(len(conditional) - 1, -1, -1):
            conditions, value, at = conditional[index]
            lowered = self.expr(value)
            types.add(_type(lowered))
            tests = []
            for position, condition in enumerate(conditions):
                left = first if index == 0 and position == 0 else temp
                tests.append(self.php("same", condition, left, self.expr(condition), typ="bool"))
            test = tests[0]
            for other in tests[1:]:
                test = self.php("or", at, test, other, typ="bool")
            result = self.e("conditional", at, "?:", "any", operands=(test, lowered, result))
        if not conditional:
            return self.php("match_default", node, first, result, typ=_type(result))
        typ = types.pop() if len(types) == 1 else "any"
        return IRExpression(id=result.id, kind=result.kind, raw=result.raw, value_type=_t(typ), operands=result.operands, location=result.location)

    def x_arrow(self, node: N) -> IRExpression:
        """fn($x) => expr: a lambda; the variables it reads from outside are captured by value when it is created."""
        return self.lambda_(node, node.params, node.body, None)

    def x_closure(self, node: N) -> IRExpression:
        body = node.body
        if len(body) != 1 or body[0].kind != "return" or body[0].value is None:
            self.refuse("CLOSURE_UNSUPPORTED", "Une fonction anonyme n'est prise en charge que si son corps est un seul return expression; "
                        "(ou écrivez fn($x) => expression).", node)
        return self.lambda_(node, node.params, body[0].value, node.uses)

    def lambda_(self, node: N, params: list[N], body: N, uses: list[str] | None) -> IRExpression:
        for param in params:
            if param.variadic:
                self.refuse("CLOSURE_UNSUPPORTED", "Les paramètres variadiques d'une fonction anonyme ne sont pas pris en charge.", param)
        own = {p.name for p in params}
        if uses is None:
            reads = [n.name for n in _walk(body) if n.kind == "var"]
            captured = [name for name in dict.fromkeys(reads) if name not in own]
        else:
            captured = list(uses)
        outer = self.fn
        inner = Fn(outer.info)
        inner.names = {k: v for k, v in outer.names.items() if k in captured}
        inner.types = {k: self.var_type(k) for k in captured}
        lambda_params = []
        for param in params:
            taken = set(inner.names.values()) | self.module_names | set(outer.names.values())
            name = free_name(param.name, taken)
            inner.names[param.name] = name
            inner.types[param.name] = "any"  # the declared type of an anonymous function's parameter is not checked: not proven
            identifier = self.ident(name, param, inner.types[param.name])
            if param.default is not None:
                identifier = self.php("default", param, identifier, self.expr(param.default))
            lambda_params.append(identifier)
        captures = []
        for name in captured:
            outer_name = self.python_name(name)
            inner.names[name] = outer_name
            captures.append(self.php("capture", node, self.ident(outer_name, node, self.var_type(name)), typ="any"))
        for name in body_writes(body):
            if name not in own:
                self.refuse("CLOSURE_UNSUPPORTED", "Une fonction anonyme qui modifie une variable n'est pas prise en charge.", node)
        self.fn = inner
        try:
            value = self.value(body)
        finally:
            self.fn = outer
        return self.php("lambda", node, *lambda_params, *captures, value, self.lit(node, len(lambda_params)), typ="fn")

    def x_callvar(self, node: N) -> IRExpression:
        callee = self.expr(node.callee)
        if _type(callee) == "str":
            self.refuse("UNSUPPORTED_CONSTRUCT", "L'appel d'une fonction par son nom dans une chaîne ($f = 'nom'; $f()) n'est pas pris en "
                        "charge : utilisez une fonction anonyme.", node)
        args = [self.argument(a) for a in node.args]
        return self.php("call_value", node, callee, *args)

    def argument(self, node: N) -> IRExpression:
        if node.kind == "spread":
            return self.php("spread", node, self.expr(node.expr))
        return self.expr(node)

    def x_call(self, node: N) -> IRExpression:
        name = node.name
        lowered = name.lower()
        if lowered in self.functions:
            return self.user_call(self.functions[lowered], node)
        if lowered in _TYPE_TESTS:
            self.arity(node, 1, 1)
            return self.php("is_type", node, self.expr(node.args[0]), self.lit(node, _TYPE_TESTS[lowered]), typ="bool")
        if lowered in _REFUSED_FUNCTIONS:
            self.refuse("FUNCTION_UNSUPPORTED", _REFUSED_FUNCTIONS[lowered], node)
        if lowered in _BUILTINS:
            return self.builtin_call(lowered, node)
        self.refuse("UNDEFINED_FUNCTION", f"Fonction inconnue : {name}() (ni du projet, ni des fonctions PHP prises en charge).", node)

    def arity(self, node: N, low: int, high: int) -> None:
        count = len(node.args)
        if any(a.kind == "spread" for a in node.args):
            return
        if count < low or count > high:
            expected = f"{low}" if low == high else f"{low} à {high}"
            self.refuse("ARGUMENT_COUNT", f"{node.name}() attend {expected} argument(s), {count} donné(s).", node)

    def builtin_call(self, name: str, node: N) -> IRExpression:
        helper, low, high, typ, by_ref = _BUILTINS[name]
        self.arity(node, low, high)
        args: list[IRExpression] = []
        for index, arg in enumerate(node.args):
            if index == 0 and by_ref:
                if arg.kind != "var":
                    self.refuse("UNSUPPORTED_CONSTRUCT", f"{name}() modifie son premier argument : il doit être une variable.", arg)
                if self.var_type(arg.name) not in ("array", "bottom"):
                    args.append(self.php("param_array", arg, self.read_var(arg), self.lit(arg, f"{name}()")))
                else:
                    args.append(self.read_var(arg))
                self.note_assign(arg.name, "array")
                continue
            if name in _CALLBACKS and index == _CALLBACKS[name]:
                args.append(self.callback(arg))
                continue
            if arg.kind == "spread":
                args.append(self.php("spread", arg, self.expr(arg.expr)))
                continue
            args.append(self.expr(arg) if name not in ("array_push", "array_unshift") else self.value(arg))
        if name in ("max", "min") and len(args) > 1:
            typ = _type(args[0]) if all(_type(a) == _type(args[0]) for a in args) else "any"
        if name == "abs" and args and _type(args[0]) == "float":
            typ = "float"
        if name in ("array_filter",) and len(args) == 3 and args[2].kind != "literal":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Le mode de array_filter doit être ARRAY_FILTER_USE_KEY ou ARRAY_FILTER_USE_BOTH.", node)
        return self.php("builtin", node, self.ident(helper, node), *args, self.lit(node, name), typ=typ)

    def callback(self, node: N) -> IRExpression:
        if node.kind in ("closure", "arrow"):
            return self.expr(node)
        if node.kind == "null":
            return self.lit(node, None)
        if node.kind == "str":
            lowered = node.value.lower()
            if lowered in self.functions:
                info = self.functions[lowered]
                if info.path != self.path:
                    self.used.setdefault(info.path, set()).add(info.python)
                function = self.ident(info.python, node, "fn")
                if any(p.type not in (None, "mixed") for p in info.params):
                    # Called by array_map, usort…: its typed parameters are checked as at a call of the program.
                    specs = ";".join(f"{p.type or ''} ${p.name}" for p in info.params)
                    return self.php("checked", node, function, self.lit(node, specs), self.lit(node, f"{info.name}()"),
                                    self.lit(node, self.strict), self.lit(node, bool(info.params and info.params[-1].variadic)), typ="fn")
                return function
            if lowered in _TYPE_TESTS:
                return self.ident(f"_php_is_{_TYPE_TESTS[lowered]}", node, "fn")
            if lowered in _BUILTINS and not _BUILTINS[lowered][4] and lowered not in _CALLBACKS:
                return self.ident(_BUILTINS[lowered][0], node, "fn")
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La fonction de rappel '{node.value}' n'est pas prise en charge.", node)
        value = self.expr(node)
        if _type(value) != "fn" and node.kind != "var":
            self.refuse("UNSUPPORTED_CONSTRUCT", "Fonction de rappel non prise en charge : utilisez fn($x) => …, une fonction anonyme ou "
                        "le nom d'une fonction du programme.", node)
        return value

    def user_call(self, info: FunctionInfo, node: N) -> IRExpression:
        if info.path != self.path:
            self.used.setdefault(info.path, set()).add(info.python)
        params = info.params
        variadic = bool(params) and params[-1].variadic
        fixed = [p for p in params if not p.variadic]
        required = sum(1 for p in fixed if not p.has_default)
        spread = any(a.kind == "spread" for a in node.args)
        if not spread:
            if len(node.args) < required:
                self.refuse("ARGUMENT_COUNT", f"{info.name}() attend au moins {required} argument(s), {len(node.args)} donné(s) : PHP lèverait "
                            "ArgumentCountError.", node)
            if len(node.args) > len(fixed) and not variadic:
                self.refuse("ARGUMENT_COUNT", f"{info.name}() reçoit {len(node.args)} arguments pour {len(fixed)} paramètre(s) : PHP ignore "
                            "les arguments en trop, la traduction ne les accepte pas.", node)
        args: list[IRExpression] = []
        for index, arg in enumerate(node.args):
            if arg.kind == "spread":
                args.append(self.php("spread", arg, self.expr(arg.expr)))
                continue
            value = self.expr(arg)
            param = params[min(index, len(params) - 1)] if params else None
            if param is not None and param.type is not None and param.type != "mixed":
                value = self.coerce(value, param, index, info, arg)
            args.append(value)
        callee = self.ident(info.python, node, "fn")
        return self.e("call", node, info.python, info.returns, operands=(callee, *args), operator="fn")

    def coerce(self, value: IRExpression, param: Param, index: int, info: FunctionInfo, at: N) -> IRExpression:
        """An argument of a typed parameter: as it is when its type is proven, else checked (and converted) as PHP does."""
        declared = _declared(param.type)
        typ = _type(value)
        assert param.type is not None
        if typ == declared and declared != "any":
            return value
        if declared == "float" and typ == "int":
            return self.php("float", at, value, typ="float")
        if param.type.startswith("?") and typ in ("null", _declared(param.type[1:])) and typ != "any":
            return value
        where = self.lit(at, at.line)
        self.file_used = True
        return self.php("check", at, value, self.lit(at, param.type), self.lit(at, f"{info.name}()"), self.lit(at, index + 1),
                        self.lit(at, param.name), self.lit(at, self.strict), where, typ=declared)


def body_writes(node: N) -> set[str]:
    return {n.target.name for n in _walk(node) if n.kind in ("assign", "incdec") and n.target.kind == "var"}


class DefiniteAssignment:
    """Which variables are sure to be assigned at each read: the others start as None (PHP reads them as null)."""

    def __init__(self) -> None:
        self.maybe: set[str] = set()

    def run(self, body: list[N], start: set[str]) -> set[str]:
        self.block(body, set(start))
        return self.maybe

    def block(self, nodes: list[N], assigned: set[str]) -> set[str]:
        for node in nodes:
            assigned = self.statement(node, assigned)
        return assigned

    def statement(self, node: N, assigned: set[str]) -> set[str]:
        kind = node.kind
        if kind == "expr":
            return self.expression(node.expr, assigned)
        if kind == "echo":
            for arg in node.args:
                assigned = self.expression(arg, assigned)
            return assigned
        if kind == "block":
            return self.block(node.body, assigned)
        if kind == "if":
            branches = []
            current = assigned
            for test, body in node.clauses:
                current = self.expression(test, current)
                branches.append(self.block(body, set(current)))
            branches.append(self.block(node.orelse, set(current)) if node.orelse is not None else set(current))
            return set.intersection(*branches)
        if kind == "while":
            after = self.expression(node.test, assigned)
            self.block(node.body, set(after))
            return after
        if kind == "dowhile":
            inner = self.block(node.body, set(assigned))
            return self.expression(node.test, inner)
        if kind == "for":
            for item in node.init:
                assigned = self.expression(item, assigned)
            for item in node.test:
                assigned = self.expression(item, assigned)
            inner = self.block(node.body, set(assigned))
            for item in node.step:
                inner = self.expression(item, inner)
            return assigned
        if kind == "foreach":
            assigned = self.expression(node.subject, assigned)
            inner = set(assigned) | {node.value.name} | ({node.key.name} if node.key is not None else set())
            self.block(node.body, inner)
            return assigned
        if kind == "switch":
            assigned = self.expression(node.subject, assigned)
            results = []
            for test, body, _label in node.cases:
                current = self.expression(test, set(assigned)) if test is not None else set(assigned)
                results.append(self.block(body, current))
            has_default = any(t is None for t, _b, _l in node.cases)
            if not has_default:
                results.append(set(assigned))
            return set.intersection(*results) if results else assigned
        if kind == "return":
            if node.value is not None:
                self.expression(node.value, assigned)
            return assigned
        if kind == "try":
            inner = self.block(node.body, set(assigned))
            results = [inner]
            for clause in node.catches:
                start = set(assigned) | ({clause.var} if clause.var else set())
                results.append(self.block(clause.body, start))
            after = set.intersection(*results)
            if node.final is not None:
                after = self.block(node.final, after) | after
            return after
        if kind == "unset":
            for target in node.targets:
                if target.kind == "index":
                    self.expression(target, assigned)
            return assigned
        return assigned

    def expression(self, node: N | None, assigned: set[str]) -> set[str]:
        if node is None:
            return assigned
        kind = node.kind
        if kind == "var":
            if node.name not in assigned:
                self.maybe.add(node.name)
            return assigned
        if kind == "assign":
            if node.op == "=" and node.target.kind == "var":
                assigned = self.expression(node.value, assigned)
                return assigned | {node.target.name}
            if node.op == "??=" and node.target.kind == "var":
                assigned = self.expression(node.value, assigned)
                return assigned | {node.target.name}
            assigned = self.expression(node.target, assigned)
            return self.expression(node.value, assigned)
        if kind == "destructure":
            assigned = self.expression(node.value, assigned)
            return assigned | {t.name for t in node.targets if t is not None and t.kind == "var"}
        if kind == "binary" and node.op == "??":
            assigned = self.expression(node.left, assigned)
            self.expression(node.right, set(assigned))
            return assigned
        if kind == "binary" and node.op in ("&&", "||"):
            assigned = self.expression(node.left, assigned)
            self.expression(node.right, set(assigned))
            return assigned
        if kind == "ternary":
            assigned = self.expression(node.test, assigned)
            if node.yes is not None:
                self.expression(node.yes, set(assigned))
            self.expression(node.no, set(assigned))
            return assigned
        if kind in ("closure", "arrow"):
            own = {p.name for p in node.params}
            for name in (node.uses if kind == "closure" else [n.name for n in _walk(node.body) if n.kind == "var"]):
                if name not in own and name not in assigned:
                    self.maybe.add(name)
            return assigned
        if kind == "match":
            assigned = self.expression(node.subject, assigned)
            for conditions, value, _at in node.arms:
                for condition in conditions or []:
                    self.expression(condition, set(assigned))
                self.expression(value, set(assigned))
            return assigned
        for key, value in node.__dict__.items():
            if key in ("kind", "line", "col"):
                continue
            if isinstance(value, N):
                assigned = self.expression(value, assigned)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, N):
                        assigned = self.expression(item, assigned)
                    elif isinstance(item, tuple):
                        for part in item:
                            if isinstance(part, N):
                                assigned = self.expression(part, assigned)
        return assigned


__all__ = ["ADAPTER_VERSION", "PARSER_LABEL", "ClassInfo", "DefiniteAssignment", "FunctionInfo", "Lowerer", "Param", "Refused"]
