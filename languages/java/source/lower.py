"""Type the Java tree and write it as IR, with every rule of Java that Kotlin spells differently made explicit.

IR conventions of this front end (read by languages/kotlin/generator.py):
- types: see `types.py`; a class is a named type `type:class:<qualified name>`;
- a literal keeps its Java type in `literal_type` (int, long, float, double, char, string, bool) and its value in `raw`
  (decimal for integers, the source digits for floating-point numbers, the character or the text itself);
- unary "cast" converts its operand to `value_type`; Java's implicit conversions (promotions, widening on assignment or
  in a call, narrowing in a compound assignment) are all written as casts;
- unary "pre++", "pre--", "post++", "post--"; binary "===" and "!==" compare references;
- identifier `local`; member `field` (an instance field, operand: the object; `implicit` when `this.` is not written),
  `static` (a static field; `callee`: the qualified name of its class), `length` (of an array), `const` (a constant
  of the Java library, `callee` "Integer.MAX_VALUE"...);
- call `static` (`callee` "<qualified class>#<method>"), `method` (operands: the object, then the arguments; `raw`
  "implicit" when the object is the implicit this), `new` (`callee`: the qualified class), `api` (`callee`: an
  operation of the Java library, below), `concat` (the pieces of a string concatenation), `this_call`, `super_call`,
  `when` (a switch expression: operands, the subject, then `array` "case" or "default" holding the labels and the value),
  `throw` (a throw used as a value);
- array `new` (operands: the sizes), `init` (operands: the elements), `labels` (the labels of a case);
- a switch statement is a condition whose `operator` is "when": its test is the subject, its consequent the cases
  (conditions whose operator is "case", test an `array` "labels"), its alternate the default branch;
- a bare block or a group of statements is a condition with operator "block" and a test `true`;
- a loop's label is in the statement's `text`; `break` and `continue` carry theirs in `text`;
- a `for` loop with the form `for (int i = a; i < b; i++)` (and its variants) whose counter and bound do not change in
  its body is a `foreach` over a call `api` "range.until", "range.to" or "range.downTo" (operands: start, end, step);
  any other `for` loop keeps its init, condition and update, which Kotlin writes as a `while`;
- try: an exception statement whose catch body holds one exception statement per catch clause (action "try_catch" too,
  with the caught type, its name and the handler as catch body).
"""

from __future__ import annotations

import itertools
import posixpath
from dataclasses import dataclass, field
from typing import NoReturn

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.ir.schema import (
    CURRENT_IR_VERSION,
    IRClass,
    IRCondition,
    IRConstant,
    IRException,
    IRExpression,
    IRFunction,
    IRLoop,
    IRMethod,
    IRModule,
    IRParameter,
    IRReturn,
    IRStatement,
    IRVariable,
    ProvenanceMetadata,
    generate_stable_id,
)

from .parser import N, TypeRef
from .types import (
    BOOLEAN,
    BOXES,
    BUILDER,
    CHAR,
    DOUBLE,
    FLOAT,
    INT,
    JT,
    LONG,
    NSTRING,
    PRIMS,
    STRING,
    VOID,
    binary_promote,
    fits,
    ir_type,
    is_integral,
    is_numeric,
    is_string,
    unary_promote,
    widens,
)

ADAPTER_VERSION = "0.1.0"
PARSER_LABEL = "codetranslator-java-subset"

# Exceptions of the Java library the subset knows: name -> parent.
EXCEPTIONS = {
    "Throwable": None, "Exception": "Throwable", "Error": "Throwable", "RuntimeException": "Exception",
    "ArithmeticException": "RuntimeException", "IndexOutOfBoundsException": "RuntimeException",
    "ArrayIndexOutOfBoundsException": "IndexOutOfBoundsException",
    "StringIndexOutOfBoundsException": "IndexOutOfBoundsException", "NullPointerException": "RuntimeException",
    "IllegalArgumentException": "RuntimeException", "NumberFormatException": "IllegalArgumentException",
    "IllegalStateException": "RuntimeException", "UnsupportedOperationException": "RuntimeException",
    "NegativeArraySizeException": "RuntimeException", "ClassCastException": "RuntimeException",
    "NoSuchElementException": "RuntimeException", "ConcurrentModificationException": "RuntimeException",
    "StackOverflowError": "Error", "AssertionError": "Error",
}
_UTIL_EXCEPTIONS = {"NoSuchElementException", "ConcurrentModificationException"}
_REFUSED_TYPES = {
    "Object": ("OBJECT_UNSUPPORTED", "Le type Object n'est pas pris en charge."),
    "Map": ("MAP_UNSUPPORTED", "Les Map ne sont pas encore prises en charge."),
    "HashMap": ("MAP_UNSUPPORTED", "Les Map ne sont pas encore prises en charge."),
    "TreeMap": ("MAP_UNSUPPORTED", "Les Map ne sont pas encore prises en charge."),
    "LinkedHashMap": ("MAP_UNSUPPORTED", "Les Map ne sont pas encore prises en charge."),
    "Set": ("COLLECTION_UNSUPPORTED", "Les Set ne sont pas encore pris en charge."),
    "HashSet": ("COLLECTION_UNSUPPORTED", "Les Set ne sont pas encore pris en charge."),
    "TreeSet": ("COLLECTION_UNSUPPORTED", "Les Set ne sont pas encore pris en charge."),
    "LinkedList": ("COLLECTION_UNSUPPORTED", "LinkedList n'est pas prise en charge (seules List et ArrayList le sont)."),
    "Deque": ("COLLECTION_UNSUPPORTED", "Les files (Deque) ne sont pas prises en charge."),
    "ArrayDeque": ("COLLECTION_UNSUPPORTED", "Les files (ArrayDeque) ne sont pas prises en charge."),
    "Queue": ("COLLECTION_UNSUPPORTED", "Les files (Queue) ne sont pas prises en charge."),
    "Stack": ("COLLECTION_UNSUPPORTED", "Stack n'est pas pris en charge."),
    "Iterator": ("COLLECTION_UNSUPPORTED", "Les itérateurs explicites ne sont pas pris en charge."),
    "Scanner": ("INPUT_UNSUPPORTED", "La lecture de l'entrée (Scanner) n'est pas prise en charge."),
    "BufferedReader": ("INPUT_UNSUPPORTED", "La lecture de l'entrée ou de fichiers n'est pas prise en charge."),
    "Random": ("NONDETERMINISTIC_UNSUPPORTED", "Les nombres aléatoires ne sont pas pris en charge (résultats non comparables)."),
    "Thread": ("THREADS_UNSUPPORTED", "Les fils d'exécution ne sont pas pris en charge."),
    "Runnable": ("LAMBDA_UNSUPPORTED", "Les interfaces fonctionnelles ne sont pas prises en charge."),
    "Function": ("LAMBDA_UNSUPPORTED", "Les interfaces fonctionnelles ne sont pas prises en charge."),
    "Optional": ("OPTIONAL_UNSUPPORTED", "Optional n'est pas pris en charge."),
    "BigInteger": ("BIGNUM_UNSUPPORTED", "BigInteger n'est pas pris en charge."),
    "BigDecimal": ("BIGNUM_UNSUPPORTED", "BigDecimal n'est pas pris en charge."),
    "Stream": ("STREAM_UNSUPPORTED", "Les flux (Stream) ne sont pas pris en charge."),
}
_LIST_NAMES = {"List", "ArrayList", "java.util.List", "java.util.ArrayList"}
_LIBRARY_CLASSES = {"Math", "Integer", "Long", "Double", "Float", "Short", "Byte", "Boolean", "Character", "String",
                    "System", "Arrays", "Collections", "List", "StringBuilder"}
_CONSTANTS = {
    ("Integer", "MAX_VALUE"): INT, ("Integer", "MIN_VALUE"): INT, ("Long", "MAX_VALUE"): LONG, ("Long", "MIN_VALUE"): LONG,
    ("Short", "MAX_VALUE"): JT("prim", "short"), ("Short", "MIN_VALUE"): JT("prim", "short"),
    ("Byte", "MAX_VALUE"): JT("prim", "byte"), ("Byte", "MIN_VALUE"): JT("prim", "byte"),
    ("Character", "MAX_VALUE"): CHAR, ("Character", "MIN_VALUE"): CHAR,
    ("Double", "MAX_VALUE"): DOUBLE, ("Double", "MIN_VALUE"): DOUBLE, ("Double", "POSITIVE_INFINITY"): DOUBLE,
    ("Double", "NEGATIVE_INFINITY"): DOUBLE, ("Double", "NaN"): DOUBLE, ("Float", "MAX_VALUE"): FLOAT,
    ("Float", "MIN_VALUE"): FLOAT, ("Float", "POSITIVE_INFINITY"): FLOAT, ("Float", "NEGATIVE_INFINITY"): FLOAT,
    ("Float", "NaN"): FLOAT, ("Math", "PI"): DOUBLE, ("Math", "E"): DOUBLE,
}
_CONSTANT_VALUES = {("Integer", "MAX_VALUE"): 2**31 - 1, ("Integer", "MIN_VALUE"): -2**31, ("Long", "MAX_VALUE"): 2**63 - 1,
                    ("Long", "MIN_VALUE"): -2**63, ("Short", "MAX_VALUE"): 32767, ("Short", "MIN_VALUE"): -32768,
                    ("Byte", "MAX_VALUE"): 127, ("Byte", "MIN_VALUE"): -128, ("Character", "MAX_VALUE"): 65535,
                    ("Character", "MIN_VALUE"): 0}
# Math: double -> double functions (their arguments are converted to double, as Java does).
_MATH_DOUBLE1 = {"sqrt", "cbrt", "exp", "log", "log10", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
                 "floor", "ceil", "rint", "toRadians", "toDegrees", "expm1", "log1p"}
_MATH_DOUBLE2 = {"pow", "atan2", "hypot"}
_MATH_EXACT = {"addExact", "subtractExact", "multiplyExact", "floorDiv", "floorMod"}
_MATH_EXACT1 = {"negateExact", "incrementExact", "decrementExact", "absExact"}
_CHAR_TESTS = {"isDigit", "isLetter", "isLetterOrDigit", "isUpperCase", "isLowerCase", "isWhitespace", "isAlphabetic"}
_ARITHMETIC = {"+", "-", "*", "/", "%"}
_SHIFTS = {"<<", ">>", ">>>"}
_COMPARISONS = {"<", ">", "<=", ">="}


class Refused(Exception):
    def __init__(self, code: str, message: str, at: N | None, hint: str | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.at, self.hint = code, message, at, hint


_ids = itertools.count()


def _id(kind: str) -> str:
    return f"{kind}_{next(_ids)}"


@dataclass
class FieldInfo:
    name: str
    type: JT
    static: bool
    final: bool
    private: bool
    node: N
    owner: str
    const: object = None  # the value of a static final constant


@dataclass
class MethodInfo:
    name: str
    params: list[tuple[str, JT]]
    ret: JT
    static: bool
    private: bool
    node: N
    owner: str


@dataclass
class ClassInfo:
    name: str
    fqcn: str
    package: str
    path: str
    node: N
    public: bool
    base: str | None = None  # the exception it extends (qualified name), if any
    fields: dict[str, FieldInfo] = field(default_factory=dict)
    methods: dict[str, list[MethodInfo]] = field(default_factory=dict)
    ctors: list[MethodInfo] = field(default_factory=list)
    resolved: bool = False

    @property
    def has_instance(self) -> bool:
        return bool(self.ctors) or self.base is not None or any(not f.static for f in self.fields.values()) or \
            any(not m.static for ms in self.methods.values() for m in ms)

    def has_to_string(self) -> bool:
        return any(not m.static and not m.params for m in self.methods.get("toString", []))


@dataclass
class FileContext:
    path: str
    package: str
    imports: dict[str, str]  # simple name -> qualified name (project classes)
    star: list[str]  # packages imported with .*
    unit: N
    comments: list[tuple[int, str]]


@dataclass
class Project:
    classes: dict[str, ClassInfo] = field(default_factory=dict)
    files: dict[str, FileContext] = field(default_factory=dict)

    def lookup(self, name: str, ctx: FileContext) -> ClassInfo | None:
        if "." in name:
            return self.classes.get(name)
        if name in ctx.imports:
            return self.classes.get(ctx.imports[name])
        same = f"{ctx.package}.{name}" if ctx.package else name
        if same in self.classes:
            return self.classes[same]
        for package in ctx.star:
            found = self.classes.get(f"{package}.{name}")
            if found:
                return found
        return None


def _location(path: str, at: N | None) -> SourceLocation | None:
    if at is None:
        return None
    start = SourcePosition(max(1, at.line), max(1, at.col))
    return SourceLocation(path, start, SourcePosition(start.line, start.column + 1), "java")


def _is_exception_name(name: str) -> bool:
    return name in EXCEPTIONS or name.removeprefix("java.lang.") in EXCEPTIONS or name.removeprefix("java.util.") in _UTIL_EXCEPTIONS


def exception_type(name: str) -> JT:
    simple = name.rsplit(".", 1)[-1]
    return JT("cls", ("java.util." if simple in _UTIL_EXCEPTIONS else "java.lang.") + simple)


@dataclass
class Local:
    name: str
    type: JT
    final: bool


class Lowerer:
    language = "java"

    def __init__(self, ctx: FileContext, project: Project) -> None:
        self.ctx = ctx
        self.project = project
        self.path = ctx.path
        self.diagnostics: list[Diagnostic] = []
        self.cls: ClassInfo | None = None
        self.static = True
        self.scopes: list[dict[str, Local]] = []
        self.assigned: set[str] = set()
        self.targets: list[tuple[str, str | None]] = []  # ("loop" | "switch", label)
        self.ret: JT = VOID
        self.in_ctor = False

    # -- helpers -------------------------------------------------------------------------
    def refuse(self, code: str, message: str, at: N | None, hint: str | None = None) -> NoReturn:
        raise Refused(code, message, at, hint)

    def loc(self, at: N | None) -> SourceLocation | None:
        return _location(self.path, at)

    def warn(self, code: str, message: str, at: N | None) -> None:
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "java", self.loc(at)))

    def resolve(self, ref: TypeRef, at: N | None = None) -> JT:
        """The Java type a written type names."""
        if ref.name == "var":
            self.refuse("PARSE_ERROR", "var n'est admis que pour une variable locale initialisée.", at)
        if ref.name in PRIMS:
            if ref.args:
                self.refuse("PARSE_ERROR", "Un type primitif n'a pas d'arguments de type.", at)
            base: JT = PRIMS[ref.name]
        else:
            base = self.reference_type(ref, at)
        for _ in range(ref.dims):
            if base.kind == "list":
                self.refuse("COLLECTION_UNSUPPORTED", "Les tableaux de listes ne sont pas pris en charge.", at)
            base = JT("array", elem=base)
        return base

    def reference_type(self, ref: TypeRef, at: N | None) -> JT:
        name = ref.name
        simple = name.removeprefix("java.lang.").removeprefix("java.util.")
        if simple in ("String",):
            return STRING
        if simple == "StringBuilder":
            return BUILDER
        if name in _LIST_NAMES:
            if len(ref.args) != 1:
                self.refuse("GENERICS_UNSUPPORTED", f"{name} demande un argument de type (List<Integer>...).", at)
            arg = ref.args[0]
            if arg.dims:
                self.refuse("COLLECTION_UNSUPPORTED", "Les listes de tableaux ne sont pas prises en charge.", at)
            if arg.name in BOXES:
                elem: JT = BOXES[arg.name]
            elif arg.name in _LIST_NAMES or arg.name in ("String", "java.lang.String"):
                elem = self.reference_type(arg, at)
            else:
                found = self.project.lookup(arg.name, self.ctx)
                if found is None:
                    self.reference_type(arg, at)  # refused with the reason of that type
                    self.refuse("TYPE_UNSUPPORTED", f"Type d'élément de liste non pris en charge : {arg.name}.", at)
                elem = JT("cls", found.fqcn)
            return JT("list", elem=elem)
        if ref.args and ref.args[0].name != "<>":
            if simple in _REFUSED_TYPES:
                code, message = _REFUSED_TYPES[simple]
                self.refuse(code, message, at)
            self.refuse("GENERICS_UNSUPPORTED", f"Type générique non pris en charge : {name}.", at)
        if simple in BOXES:
            self.refuse("BOXED_UNSUPPORTED", f"Le type enveloppe {simple} n'est admis que dans List<{simple}> ; "
                        f"utilisez le type primitif {BOXES[simple].name}.", at)
        if simple in _REFUSED_TYPES:
            code, message = _REFUSED_TYPES[simple]
            self.refuse(code, message, at)
        found = self.project.lookup(name, self.ctx)
        if found is not None:
            return JT("cls", found.fqcn)
        if _is_exception_name(name):
            return exception_type(name)
        self.refuse("TYPE_UNSUPPORTED", f"Type inconnu ou non pris en charge : {name}.", at)

    def exception_base(self, ref: TypeRef, at: N) -> str | None:
        """The qualified name of the library exception a class extends, or None when it names a class of the project."""
        if not _is_exception_name(ref.name) or self.project.lookup(ref.name, self.ctx) is not None:
            return None
        simple = ref.name.rsplit(".", 1)[-1]
        if simple in ("Throwable", "Error", "StackOverflowError", "AssertionError"):
            raise Refused("INHERITANCE_UNSUPPORTED", f"Une classe dérivée de {simple} n'est pas prise en charge.", at)
        return exception_type(ref.name).name

    def info(self, t: JT) -> ClassInfo | None:
        return self.project.classes.get(t.name) if t.kind == "cls" else None

    def is_throwable(self, t: JT) -> bool:
        if t.kind != "cls":
            return False
        if _is_exception_name(t.name):
            return True
        found = self.info(t)
        return found is not None and found.base is not None

    def printable(self, t: JT, at: N) -> None:
        """A value printed (println, concatenation, format) must print the same text on both sides."""
        if t.kind == "array":
            self.refuse("ARRAY_PRINT_UNSUPPORTED", "Afficher un tableau écrit son adresse (comme [I@1b6d3586), qui change "
                        "d'une exécution à l'autre : utilisez Arrays.toString.", at)
        if t.kind == "list" and t.elem is not None:
            self.printable(t.elem, at)
        if t.kind == "cls" and not self.is_throwable(t):
            found = self.info(t)
            if found is not None and not found.has_to_string():
                self.refuse("OBJECT_PRINT_UNSUPPORTED", f"Afficher un objet {found.name} sans méthode toString écrit son "
                            "adresse, qui change d'une exécution à l'autre.", at)

    # -- module ---------------------------------------------------------------------------
    def module(self) -> IRModule:
        unit = self.ctx.unit
        infos = [self.project.classes[self.fqcn(c.name)] for c in unit.types]
        primary = self.primary(infos)
        functions: list[IRFunction] = []
        constants: list[IRConstant] = []
        variables: list[IRVariable] = []
        classes: list[IRClass] = []
        for item in unit.imports:  # before the bodies: a name a refused import brings would be reported as unknown
            self.check_import(item)
        for info in infos:
            self.cls = info
            if info is primary:
                for f in info.fields.values():
                    if f.static:
                        lowered = self.static_field(f)
                        (constants if isinstance(lowered, IRConstant) else variables).append(lowered)  # type: ignore[arg-type]
                for ms in info.methods.values():
                    for m in ms:
                        if m.static:
                            functions.append(self.function(m))
                if info.has_instance:
                    classes.append(self.lower_class(info, statics=False))
            else:
                classes.append(self.lower_class(info, statics=True))
        stem = posixpath.splitext(posixpath.basename(self.path))[0] or "module"
        name = primary.fqcn if primary else stem
        return IRModule(
            id=generate_stable_id("module", name, self.path), name=name, path=self.path,
            provenance=ProvenanceMetadata("java", "java-subset", ADAPTER_VERSION, PARSER_LABEL),
            schema_version=CURRENT_IR_VERSION, constants=tuple(constants), variables=tuple(variables),
            functions=tuple(functions), classes=tuple(classes), comments=self.header_comments(),
            diagnostics=tuple(self.diagnostics),
        )

    def primary(self, infos: list[ClassInfo]) -> ClassInfo | None:
        """The class whose static members are the module's functions: the public class of the file, else the first."""
        return next((i for i in infos if i.public), infos[0] if infos else None)

    def check_import(self, item: N) -> None:
        """An import names a class of the project, or one of the few classes of java.util the subset knows."""
        if item.static:
            self.refuse("STATIC_IMPORT_UNSUPPORTED", "Les imports static ne sont pas pris en charge.", item)
        if item.star:
            if item.name in ("java.util", "java.lang") or any(c.package == item.name for c in self.project.classes.values()):
                return
            self.refuse("IMPORT_UNSUPPORTED", f"Import non pris en charge : {item.name}.*.", item)
        if item.name in self.project.classes:
            return
        package, _, simple = item.name.rpartition(".")
        if package in ("java.util", "java.lang") and simple in ("List", "ArrayList", "Arrays", "Collections", *_UTIL_EXCEPTIONS):
            return
        if simple in _REFUSED_TYPES:
            code, message = _REFUSED_TYPES[simple]
            self.refuse(code, message, item)
        self.refuse("IMPORT_UNSUPPORTED", f"Import non pris en charge : {item.name} (seuls java.util.List, ArrayList, Arrays, "
                    "Collections et les classes du projet le sont).", item)

    def fqcn(self, name: str) -> str:
        return f"{self.ctx.package}.{name}" if self.ctx.package else name

    def header_comments(self) -> tuple[str, ...]:
        unit = self.ctx.unit
        starts = [i.line for i in unit.imports] + [c.line for c in unit.types] + ([unit.package.line] if unit.package else [])
        first = min(starts, default=10**9)
        return tuple(text for line, text in self.ctx.comments if text and line < first)[:20]

    def static_field(self, f: FieldInfo) -> IRConstant | IRVariable:
        self.static = True
        value = self.field_value(f)
        if f.final and f.const is not None and value is not None:
            return IRConstant(_id("const"), f.name, value, ir_type(f.type), exported=not f.private, location=self.loc(f.node))
        return IRVariable(_id("var"), f.name, ir_type(f.type), value, mutable=not f.final, scope="static",
                          location=self.loc(f.node), exported=not f.private)

    def field_value(self, f: FieldInfo) -> IRExpression | None:
        self.scopes = [{}]
        self.assigned = set()
        node = f.node
        if node.init is None:
            if f.final and not f.static and self.assigned_in_constructors(f):
                return None  # assigned once by each constructor: a Kotlin val is too
            if f.type.kind == "prim":
                return self.zero(f.type, node)
            if f.static or not self.assigned_in_constructors(f):
                self.refuse("NULL_UNSUPPORTED", f"Le champ '{f.name}' n'a pas de valeur initiale : il vaudrait null, qui "
                            "n'est pas pris en charge (donnez-lui une valeur ou affectez-le dans chaque constructeur).", node)
            return None
        return self.initializer(node.init, f.type)

    def assigned_in_constructors(self, f: FieldInfo) -> bool:
        assert self.cls is not None
        if not self.cls.ctors:
            return False
        for ctor in self.cls.ctors:
            items = ctor.node.body.items
            if items and items[0].kind == "expr" and items[0].expr.kind == "this_call":
                continue
            if not any(s.kind == "expr" and s.expr.kind == "assign" and s.expr.op == "=" and _field_target(s.expr.target, f.name)
                       for s in items):
                return False
        return True

    def zero(self, t: JT, at: N) -> IRExpression:
        if t == BOOLEAN:
            return self.literal("false", "bool", t, at)
        if t == CHAR:
            return self.literal("\0", "char", t, at)
        if t in (FLOAT, DOUBLE):
            return self.literal("0.0", "float" if t == FLOAT else "double", t, at)
        return self.literal("0", "long" if t == LONG else "int", t, at)

    def lower_class(self, info: ClassInfo, statics: bool) -> IRClass:
        fields: list[IRVariable] = []
        methods: list[IRMethod] = []
        for f in info.fields.values():
            if f.static and not statics:
                continue
            if f.static:
                lowered = self.static_field(f)
                if isinstance(lowered, IRConstant):
                    fields.append(IRVariable(lowered.id, f.name, lowered.type_ref, lowered.value, mutable=False, scope="const",
                                             location=lowered.location, exported=lowered.exported))
                else:
                    fields.append(lowered)
                continue
            self.static = False
            value = self.field_value(f)
            fields.append(IRVariable(_id("field"), f.name, ir_type(f.type), value, mutable=not f.final, scope="field",
                                     location=self.loc(f.node), exported=not f.private))
        for ctor in info.ctors:
            methods.append(self.method(ctor, constructor=True))
        for ms in info.methods.values():
            for m in ms:
                if m.static and not statics:
                    continue
                methods.append(self.method(m))
        bases = (ir_type(exception_type(info.base) if _is_exception_name(info.base) else JT("cls", info.base)),) if info.base else ()
        return IRClass(_id("class"), info.name, tuple(b for b in bases if b is not None), tuple(fields), tuple(methods),
                       exported=info.public, location=self.loc(info.node))

    # -- functions -----------------------------------------------------------------------
    def begin(self, m: MethodInfo) -> None:
        self.static = m.static
        self.ret = m.ret
        self.scopes = [{name: Local(name, t, m.node.params[i].final) for i, (name, t) in enumerate(m.params)}]
        self.assigned = set()
        _scan_assigned(m.node.body, self.assigned)
        self.targets = []

    def parameters(self, m: MethodInfo) -> tuple[IRParameter, ...]:
        return tuple(IRParameter(_id("param"), name, ir_type(t), location=self.loc(m.node.params[i]))
                     for i, (name, t) in enumerate(m.params))

    def body(self, m: MethodInfo) -> tuple[IRStatement, ...]:
        statements: list[IRStatement] = []
        items = list(m.node.body.items)
        if self.in_ctor and items and items[0].kind == "expr" and items[0].expr.kind in ("this_call", "super_call"):
            statements.append(self.delegation(items[0].expr))
            items = items[1:]
        elif self.in_ctor and self.cls is not None and self.cls.base is not None:
            statements.append(IRStatement(_id("stmt"), "expression", expression=IRExpression(
                _id("call"), "call", operator="super_call", operands=(), location=self.loc(m.node)), location=self.loc(m.node)))
        for name, t in m.params:  # a Java parameter can be assigned; a Kotlin one cannot: a local copy takes its place
            if name in self.assigned:
                statements.append(self.declaration(name, t, self.identifier(name, t, m.node), True, m.node))
        statements += self.block_items(items)
        return tuple(statements)

    def delegation(self, node: N) -> IRStatement:
        """this(...) or super(...) at the head of a constructor."""
        assert self.cls is not None
        loc = self.loc(node)
        if node.kind == "this_call":
            matching = [c for c in self.cls.ctors if len(c.params) == len(node.args)]
            if not matching:
                self.refuse("PARSE_ERROR", f"Aucun constructeur à {len(node.args)} argument(s) pour this(...).", node)
            self.static = True  # the arguments of this(...) cannot use the object being built
            try:
                operands = self.arguments(matching[0].params, node.args, node)
            finally:
                self.static = False
        else:
            if self.cls.base is None:
                self.refuse("INHERITANCE_UNSUPPORTED", "super(...) sans classe parente.", node)
            parent = self.project.classes.get(self.cls.base)
            self.static = True
            try:
                if parent is not None:
                    matching = [c for c in parent.ctors or [MethodInfo("<init>", [], VOID, False, False, parent.node, parent.fqcn)]
                                if len(c.params) == len(node.args)]
                    if not matching:
                        self.refuse("PARSE_ERROR", f"Aucun constructeur de {parent.name} à {len(node.args)} argument(s).", node)
                    operands = self.arguments(matching[0].params, node.args, node)
                else:
                    args = [self.expr(a) for a in node.args]
                    if len(args) > 1 or args and args[0][1] != STRING:
                        self.refuse("API_UNSUPPORTED", "super(...) d'une exception prend au plus un message (String).", node)
                    operands = [a for a, _ in args]
            finally:
                self.static = False
        call = IRExpression(_id("call"), "call", operator=node.kind, operands=tuple(operands), location=loc)
        return IRStatement(_id("stmt"), "expression", expression=call, location=loc)

    def function(self, m: MethodInfo) -> IRFunction:
        self.begin(m)
        self.in_ctor = False
        if m.name == "main" and m.params and m.params[0][1] == JT("array", elem=STRING) and m.ret == VOID:
            if m.private or not m.static or len(m.params) != 1:
                self.refuse("UNSUPPORTED_CONSTRUCT", "main doit être public static void main(String[] args).", m.node)
        body = self.body(m)
        return IRFunction(_id("fn"), m.name, self.parameters(m), ir_type(m.ret), body, exported=not m.private,
                          location=self.loc(m.node))

    def method(self, m: MethodInfo, constructor: bool = False) -> IRMethod:
        self.begin(m)
        self.in_ctor = constructor
        visibility = "private" if m.private else "public"
        body = self.body(m)
        self.in_ctor = False
        return IRMethod(_id("method"), "<init>" if constructor else m.name, visibility, m.static, False, self.parameters(m),
                        ir_type(m.ret), body, self.loc(m.node))

    # -- statements ------------------------------------------------------------------------
    def lookup_local(self, name: str) -> Local | None:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def declare_local(self, name: str, t: JT, final: bool, at: N) -> None:
        if self.lookup_local(name) is not None:
            self.refuse("PARSE_ERROR", f"La variable '{name}' est déjà définie.", at)
        self.scopes[-1][name] = Local(name, t, final)

    def scoped(self, items: list[N]) -> list[IRStatement]:
        self.scopes.append({})
        try:
            return self.block_items(items)
        finally:
            self.scopes.pop()

    def block_items(self, items: list[N]) -> list[IRStatement]:
        out: list[IRStatement] = []
        for item in items:
            out.extend(self.statement(item))
        return out

    def body_of(self, node: N) -> list[IRStatement]:
        return self.scoped(node.items if node.kind == "block" else [node])

    def declaration(self, name: str, t: JT, value: IRExpression | None, mutable: bool, at: N) -> IRStatement:
        var = IRVariable(_id("var"), name, ir_type(t), value, mutable=mutable, location=self.loc(at))
        return IRStatement(_id("stmt"), "declaration", variable_decl=var, location=self.loc(at))

    def group(self, statements: list[IRStatement], at: N) -> IRStatement:
        test = self.literal("true", "bool", BOOLEAN, at)
        return IRStatement(_id("stmt"), "condition", operator="block",
                           condition_stmt=IRCondition(_id("cond"), test, tuple(statements), (), self.loc(at)), location=self.loc(at))

    def statement(self, node: N) -> list[IRStatement]:
        kind = node.kind
        loc = self.loc(node)
        if kind == "local":
            return [self.local(node)]
        if kind == "block":
            inner = self.scoped(node.items)
            return [self.group(inner, node)] if inner else []
        if kind == "empty":
            return []
        if kind == "expr":
            return [self.expression_statement(node.expr)]
        if kind == "if":
            test = self.condition(node.test)
            then = self.body_of(node.then)
            other = self.body_of(node.other) if node.other is not None else []
            return [IRStatement(_id("stmt"), "condition", condition_stmt=IRCondition(_id("cond"), test, tuple(then), tuple(other), loc),
                                location=loc)]
        if kind == "labeled":
            if any(label == node.label for _, label in self.targets):
                self.refuse("PARSE_ERROR", f"Étiquette '{node.label}' déjà utilisée.", node)
            return self.loop(node.body, node.label)
        if kind in ("while", "do", "for", "foreach"):
            return self.loop(node, None)
        if kind == "switch":
            return [self.switch_statement(node)]
        if kind == "return":
            value = None
            if node.value is not None:
                if self.ret == VOID:
                    self.refuse("PARSE_ERROR", "return avec une valeur dans une méthode void.", node)
                e, t = self.expr(node.value)
                value = self.assign_convert(e, t, self.ret, node.value)
            elif self.ret != VOID:
                self.refuse("PARSE_ERROR", "return sans valeur dans une méthode qui en rend une.", node)
            return [IRStatement(_id("stmt"), "return", return_stmt=IRReturn(_id("ret"), value, loc), location=loc)]
        if kind in ("break", "continue"):
            self.check_jump(node)
            return [IRStatement(_id("stmt"), kind, text=node.label, location=loc)]
        if kind == "throw":
            e, t = self.expr(node.value)
            if not self.is_throwable(t):
                self.refuse("PARSE_ERROR", "throw demande une exception.", node)
            return [IRStatement(_id("stmt"), "exception", exception_stmt=IRException(_id("exc"), "raise", ir_type(t),
                                message_expr=e, location=loc), location=loc)]
        if kind == "try":
            return [self.try_statement(node)]
        if kind == "yield":
            self.refuse("SWITCH_UNSUPPORTED", "yield n'est pris en charge qu'en dernière instruction d'une branche "
                        "case -> { ... } d'une expression switch.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction non prise en charge : {kind}.", node)

    def check_jump(self, node: N) -> None:
        if node.label is not None:
            if not any(label == node.label for _, label in self.targets):
                self.refuse("PARSE_ERROR", f"Étiquette '{node.label}' inconnue.", node)
            return
        if node.kind == "break" and self.targets and self.targets[-1][0] == "switch":
            self.refuse("SWITCH_BREAK_UNSUPPORTED", "Un break qui sort d'un switch avant la fin de son case n'est pas pris en "
                        "charge : en Kotlin, break dans un when sort de la boucle qui l'entoure.", node)
        if not any(t[0] == "loop" for t in self.targets):
            self.refuse("PARSE_ERROR", f"{node.kind} hors d'une boucle.", node)

    def local(self, node: N) -> IRStatement:
        if node.type.name == "var":
            if node.init is None or node.init.kind == "array_init" and node.init.type is None:
                self.refuse("PARSE_ERROR", "var demande une valeur initiale (et pas un initialiseur { ... }).", node)
            e, t = self.expr(node.init)
            if t.kind == "nstring":
                self.refuse("NULL_UNSUPPORTED", "getMessage() peut valoir null : sa valeur ne peut qu'être affichée.", node.init)
            if t.kind == "list" and t.elem is None:
                self.refuse("GENERICS_UNSUPPORTED", "var x = new ArrayList<>() : le type des éléments serait Object.", node.init)
            value: IRExpression | None = e
        else:
            t = self.resolve(node.type, node)
            value = self.initializer(node.init, t) if node.init is not None else None
        mutable = not node.final and (node.init is None or node.name in self.assigned)
        self.declare_local(node.name, t, node.final, node)
        return self.declaration(node.name, t, value, mutable, node)

    def initializer(self, init: N, t: JT) -> IRExpression:
        if init.kind == "array_init" and init.type is None:
            return self.array_init(init, t)
        e, et = self.expr(init)
        return self.assign_convert(e, et, t, init)

    def array_init(self, node: N, t: JT) -> IRExpression:
        if t.kind != "array" or t.elem is None:
            self.refuse("PARSE_ERROR", "Un initialiseur { ... } demande un type tableau.", node)
        items = [self.initializer(item, t.elem) for item in node.items]
        return IRExpression(_id("array"), "array", operator="init", operands=tuple(items), value_type=ir_type(t), location=self.loc(node))

    def condition(self, node: N) -> IRExpression:
        e, t = self.expr(node)
        if t != BOOLEAN:
            self.refuse("TYPE_ERROR", f"Une condition doit être booléenne (trouvé {t}).", node)
        return e

    def expression_statement(self, node: N) -> IRStatement:
        loc = self.loc(node)
        if node.kind == "assign":
            return self.assignment(node)
        if node.kind in ("prefix", "postfix"):
            e, _ = self.expr(N(node.kind, node, op=node.op, operand=node.operand))
            return IRStatement(_id("stmt"), "expression", expression=e, location=loc)
        if node.kind in ("call", "new", "this_call", "super_call"):
            if node.kind in ("this_call", "super_call"):
                self.refuse("PARSE_ERROR", f"{'this' if node.kind == 'this_call' else 'super'}(...) n'est admis qu'en première "
                            "instruction d'un constructeur.", node)
            e, _ = self.expr(node)
            return IRStatement(_id("stmt"), "expression", expression=e, location=loc)
        if node.kind == "paren":
            return self.expression_statement(node.inner)
        self.refuse("PARSE_ERROR", "Cette expression n'est pas une instruction.", node)

    def assignment(self, node: N) -> IRStatement:
        loc = self.loc(node)
        target, tt = self.lvalue(node.target)
        if node.value.kind == "assign":
            self.refuse("ASSIGNMENT_EXPRESSION_UNSUPPORTED", "Les affectations en chaîne (a = b = c) ne sont pas prises en "
                        "charge : en Kotlin, une affectation n'est pas une expression.", node.value)
        if node.op == "=":
            if node.value.kind == "array_init":
                value = self.initializer(node.value, tt)
            else:
                e, et = self.expr(node.value)
                value = self.assign_convert(e, et, tt, node.value)
            return IRStatement(_id("stmt"), "assignment", target=target, expression=value, operator="=", location=loc)
        op = node.op[:-1]
        e, et = self.expr(node.value)
        if op == "+" and is_string(tt):
            self.printable(et, node.value)
            return IRStatement(_id("stmt"), "assignment", target=target, expression=e, operator="+=", location=loc)
        result_t, left, right = self.binary_operands(op, target, tt, e, et, node)
        if result_t == tt and op in _ARITHMETIC:
            return IRStatement(_id("stmt"), "assignment", target=target, expression=right, operator=node.op, location=loc)
        if _has_side_effect(node.target):
            self.refuse("COMPOUND_SIDE_EFFECT_UNSUPPORTED", f"'{node.op}' sur une cible qui a un effet (appel, ++) : Kotlin "
                        "l'écrirait en deux évaluations.", node.target)
        combined = IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(result_t), location=loc)
        value = self.cast(combined, result_t, tt, node)
        return IRStatement(_id("stmt"), "assignment", target=target, expression=value, operator="=", location=loc)

    def lvalue(self, node: N) -> tuple[IRExpression, JT]:
        if node.kind == "paren":
            return self.lvalue(node.inner)
        if node.kind not in ("name", "field", "index"):
            self.refuse("PARSE_ERROR", "Cible d'affectation invalide.", node)
        e, t = self.expr(node)
        if node.kind == "name":
            local = self.lookup_local(node.name)
            if local is not None and local.final:
                self.refuse("PARSE_ERROR", f"La variable final '{node.name}' ne peut pas être modifiée.", node)
        if e.kind == "member" and e.operator == "length":
            self.refuse("PARSE_ERROR", "La longueur d'un tableau ne peut pas être modifiée.", node)
        if e.kind == "member" and e.operator == "const":
            self.refuse("PARSE_ERROR", "Une constante ne peut pas être modifiée.", node)
        if e.kind == "member" and e.operator in ("field", "static"):
            owner = self.project.classes.get(e.callee or "") if e.operator == "static" else self.info(self.type_of_operand(e))
            found = owner.fields.get(e.raw) if owner else None
            if found is not None and found.final and not (self.in_ctor and not found.static and owner is self.cls):
                self.refuse("PARSE_ERROR", f"Le champ final '{e.raw}' ne peut pas être modifié.", node)
        return e, t

    def type_of_operand(self, e: IRExpression) -> JT:
        from .types import from_ir

        return from_ir(e.operands[0].value_type) if e.operands else VOID

    def loop(self, node: N, label: str | None) -> list[IRStatement]:
        loc = self.loc(node)
        self.targets.append(("loop", label))
        try:
            if node.kind == "while":
                test = self.condition(node.test)
                ir = IRLoop(_id("loop"), "while", condition=test, body=tuple(self.body_of(node.body)), location=loc)
                return [IRStatement(_id("stmt"), "loop", loop_stmt=ir, text=label, location=loc)]
            if node.kind == "do":
                self.scopes.append({})
                try:
                    items = node.body.items if node.body.kind == "block" else [node.body]
                    body = self.block_items(items)
                    names = set(self.scopes[-1])
                finally:
                    self.scopes.pop()
                if names & _names_in(node.test):
                    self.refuse("PARSE_ERROR", "La condition d'un do-while utilise une variable de son corps.", node.test)
                test = self.condition(node.test)
                ir = IRLoop(_id("loop"), "do_while", condition=test, body=tuple(body), location=loc)
                return [IRStatement(_id("stmt"), "loop", loop_stmt=ir, text=label, location=loc)]
            if node.kind == "foreach":
                return [self.foreach(node, label)]
            return self.for_loop(node, label)
        finally:
            self.targets.pop()

    def foreach(self, node: N, label: str | None) -> IRStatement:
        loc = self.loc(node)
        iterable, it = self.expr(node.iterable)
        if it.kind not in ("array", "list") or it.elem is None:
            self.refuse("TYPE_ERROR", "for (x : ...) parcourt un tableau ou une liste.", node.iterable)
        elem = it.elem
        t = elem if node.type.name == "var" else self.resolve(node.type, node)
        if t != elem:
            self.refuse("FOREACH_CONVERSION_UNSUPPORTED", f"La variable de la boucle ({t}) n'a pas le type des éléments ({elem}).", node)
        self.scopes.append({})
        try:
            self.declare_local(node.name, t, node.final, node)
            items = node.body.items if node.body.kind == "block" else [node.body]
            prologue = []
            if node.name in self.assigned:  # the variable of a Kotlin for is read-only
                prologue.append(self.declaration(node.name, t, self.identifier(node.name, t, node), True, node))
            body = prologue + self.block_items(items)
        finally:
            self.scopes.pop()
        ir = IRLoop(_id("loop"), "foreach", iterable=iterable, binding_name=node.name, body=tuple(body), location=loc)
        return IRStatement(_id("stmt"), "loop", loop_stmt=ir, text=label, location=loc)

    def for_loop(self, node: N, label: str | None) -> list[IRStatement]:
        loc = self.loc(node)
        self.scopes.append({})
        try:
            ranged = self.range_loop(node, label)
            if ranged is not None:
                return [ranged]
            init: list[IRStatement] = []
            for item in node.init:
                init.extend(self.statement(item))
            test = self.condition(node.test) if node.test is not None else None
            update = [self.expression_statement(u.expr) for u in node.update]
            body = self.body_of(node.body)
        finally:
            self.scopes.pop()
        ir = IRLoop(_id("loop"), "for", condition=test, init_stmt=self.group(init, node) if init else None,
                    update_stmt=self.group(update, node) if update else None, body=tuple(body), location=loc)
        return [IRStatement(_id("stmt"), "loop", loop_stmt=ir, text=label, location=loc)]

    def range_loop(self, node: N, label: str | None) -> IRStatement | None:
        """`for (int i = a; i < b; i++)` and its variants, as a Kotlin range, when nothing in the body changes i or b."""
        if len(node.init) != 1 or node.init[0].kind != "local" or node.test is None or len(node.update) != 1:
            return None
        decl = node.init[0]
        if decl.init is None or decl.type.name == "var":
            return None
        t = self.resolve(decl.type, decl)
        if t not in (INT, LONG, CHAR):
            return None
        name = decl.name
        test = node.test
        if test.kind != "binary" or test.op not in _COMPARISONS or test.left.kind != "name" or test.left.name != name:
            return None
        step = _step(node.update[0].expr, name)
        if step is None or (step > 0) != (test.op in ("<", "<=")):
            return None
        written: set[str] = set()
        _scan_assigned(node.body, written)
        if name in written or _calls_or_shadows(test.right, written):
            return None
        for used in _names_in(test.right):  # a field could change in a method the body calls
            local = self.lookup_local(used)
            if local is None or _length_receiver(test.right, used) and local.type != STRING and local.type.kind != "array":
                return None
        start, st = self.expr(decl.init)
        start = self.assign_convert(start, st, t, decl.init)
        self.declare_local(name, t, decl.final, decl)
        end, et = self.expr(test.right)
        if et != t or not _stable_bound(test.right):
            self.scopes[-1].pop(name)
            return None
        if test.op == ">":
            value = _literal_value(test.right)
            if value is None or t == CHAR:
                self.scopes[-1].pop(name)
                return None
            end = self.literal(str(value + 1), "long" if t == LONG else "int", t, test.right)
        kind = {"<": "range.until", "<=": "range.to", ">=": "range.downTo", ">": "range.downTo"}[test.op]
        operands = [start, end]
        if abs(step) != 1:
            operands.append(self.literal(str(abs(step)), "long" if t == LONG else "int", LONG if t == LONG else INT, node))
        iterable = IRExpression(_id("call"), "call", operator="api", callee=kind, operands=tuple(operands), value_type=None,
                                location=self.loc(node))
        body = self.body_of(node.body)
        ir = IRLoop(_id("loop"), "foreach", iterable=iterable, binding_name=name, body=tuple(body), location=self.loc(node))
        return IRStatement(_id("stmt"), "loop", loop_stmt=ir, text=label, location=self.loc(node))

    def switch_statement(self, node: N) -> IRStatement:
        loc = self.loc(node)
        subject, st = self.expr(node.subject)
        if not (is_integral(st) and st != LONG or st == STRING):
            self.refuse("SWITCH_UNSUPPORTED", f"switch sur une valeur de type {st} non pris en charge (int, char, String).", node.subject)
        cases: list[IRStatement] = []
        default: list[IRStatement] = []
        pending: list[IRExpression] = []
        count = len(node.cases)
        self.targets.append(("switch", None))
        try:
            for index, case in enumerate(node.cases):
                labels = [] if case.labels is None else [self.case_label(label, st) for label in case.labels]
                body = list(case.body)
                if not node.arrow:
                    if not body and index < count - 1:  # case 1: case 2: ... share the next body
                        if case.labels is None:
                            self.refuse("SWITCH_FALLTHROUGH_UNSUPPORTED", "default suivi d'un autre case sans instruction : "
                                        "le passage d'un case au suivant n'est pas pris en charge.", case)
                        pending += labels
                        continue
                    if body and body[-1].kind == "break" and body[-1].label is None:
                        body = body[:-1]
                    elif body and body[-1].kind == "block" and body[-1].items and body[-1].items[-1].kind == "break" \
                            and body[-1].items[-1].label is None:  # case 1: { ...; break; }
                        body = [*body[:-1], N("block", body[-1], items=body[-1].items[:-1])]
                    elif index < count - 1 and not _ends_jump(body):
                        self.refuse("SWITCH_FALLTHROUGH_UNSUPPORTED", "Un case qui continue dans le suivant (sans break) n'est "
                                    "pas pris en charge : when n'enchaîne pas ses branches.", case)
                lowered = self.scoped(body)
                if case.labels is None:
                    if pending:
                        self.refuse("SWITCH_FALLTHROUGH_UNSUPPORTED", "case vide suivi de default : non pris en charge.", case)
                    default = lowered
                    continue
                labels = pending + labels
                pending = []
                test = IRExpression(_id("labels"), "array", operator="labels", operands=tuple(labels), location=self.loc(case))
                cases.append(IRStatement(_id("stmt"), "condition", operator="case",
                                         condition_stmt=IRCondition(_id("cond"), test, tuple(lowered), (), self.loc(case)),
                                         location=self.loc(case)))
        finally:
            self.targets.pop()
        return IRStatement(_id("stmt"), "condition", operator="when",
                           condition_stmt=IRCondition(_id("cond"), subject, tuple(cases), tuple(default), loc), location=loc)

    def case_label(self, label: N, subject_t: JT) -> IRExpression:
        e, t = self.expr(label)
        if _constant(label, self) is None and not (e.kind == "member" and e.operator in ("static", "const")):
            self.refuse("SWITCH_UNSUPPORTED", "Un case porte sur une constante.", label)
        return self.assign_convert(e, t, subject_t, label)

    def try_statement(self, node: N) -> IRStatement:
        loc = self.loc(node)
        body = self.body_of(node.body)
        catches: list[IRStatement] = []
        for catch in node.catches:
            for written in catch.types:
                t = self.resolve(written, catch)
                if not self.is_throwable(t):
                    self.refuse("TYPE_ERROR", f"catch demande une exception (trouvé {t}).", catch)
                if catch.name in self.assigned:
                    self.refuse("UNSUPPORTED_CONSTRUCT", "Le paramètre d'un catch ne peut pas être réaffecté en Kotlin.", catch)
                self.scopes.append({})
                try:
                    self.declare_local(catch.name, t, True, catch)
                    handler = self.block_items(catch.body.items)
                finally:
                    self.scopes.pop()
                catches.append(IRStatement(_id("stmt"), "exception", exception_stmt=IRException(
                    _id("exc"), "try_catch", ir_type(t), catch.name, catch_body=tuple(handler), location=self.loc(catch)), location=self.loc(catch)))
        final = self.body_of(node.final) if node.final is not None else []
        exc = IRException(_id("exc"), "try_catch", try_body=tuple(body), catch_body=tuple(catches), finally_body=tuple(final), location=loc)
        return IRStatement(_id("stmt"), "exception", exception_stmt=exc, location=loc)

    # -- expressions -----------------------------------------------------------------------
    def literal(self, raw: str, ltype: str, t: JT, at: N | None) -> IRExpression:
        return IRExpression(_id("lit"), "literal", raw=raw, value_type=ir_type(t), literal_type=ltype, location=self.loc(at))

    def identifier(self, name: str, t: JT, at: N) -> IRExpression:
        return IRExpression(_id("id"), "identifier", raw=name, operator="local", value_type=ir_type(t), location=self.loc(at))

    def cast(self, e: IRExpression, source: JT, target: JT, at: N) -> IRExpression:
        if source == target:
            return e
        return IRExpression(_id("cast"), "unary", operator="cast", operands=(e,), value_type=ir_type(target), location=self.loc(at))

    def assign_convert(self, e: IRExpression, source: JT, target: JT, at: N, invocation: bool = False) -> IRExpression:
        """Assignment conversion (JLS 5.2), or method invocation conversion (5.3) when `invocation`."""
        if source == target:
            return e
        if source.kind == "list" and source.elem is None and target.kind == "list":  # new ArrayList<>(): the declared type
            from dataclasses import replace

            return replace(e, value_type=ir_type(target), raw="")
        if source.kind == "nstring":
            self.refuse("NULL_UNSUPPORTED", "getMessage() peut valoir null : sa valeur ne peut qu'être affichée.", at)
        if widens(source, target):
            return self.cast(e, source, target, at)
        if not invocation and target.name in ("byte", "short", "char") and target.kind == "prim" and \
                source.name in ("byte", "short", "char", "int") and source.kind == "prim":
            value = _constant(at, self)
            if isinstance(value, int) and not isinstance(value, bool) and fits(value, target):
                if target == CHAR:
                    return self.literal(chr(value), "char", CHAR, at)
                return self.cast(e, source, target, at)
        self.refuse("TYPE_ERROR", f"Conversion de {source} vers {target} impossible sans cast explicite.", at)

    def expr(self, node: N) -> tuple[IRExpression, JT]:
        kind = node.kind
        loc = self.loc(node)
        if kind == "literal":
            return self.lower_literal(node, negative=False)
        if kind == "paren":
            return self.expr(node.inner)
        if kind == "null":
            self.refuse("NULL_UNSUPPORTED", "null n'est pas pris en charge (les types Kotlin produits ne l'admettent pas).", node)
        if kind == "name":
            return self.name(node)
        if kind == "this":
            if self.static or self.cls is None:
                self.refuse("PARSE_ERROR", "this dans un contexte static.", node)
            t = JT("cls", self.cls.fqcn)
            return IRExpression(_id("id"), "identifier", raw="this", operator="this", value_type=ir_type(t), location=loc), t
        if kind == "field":
            return self.field_access(node)
        if kind == "index":
            target, tt = self.expr(node.target)
            if tt.kind != "array" or tt.elem is None:
                self.refuse("TYPE_ERROR", f"[] s'applique à un tableau (trouvé {tt}) ; pour une liste, utilisez get(i).", node)
            index, it = self.expr(node.index)
            index = self.index_value(index, it, node.index)
            return IRExpression(_id("idx"), "index", operands=(target, index), value_type=ir_type(tt.elem), location=loc), tt.elem
        if kind == "unary":
            return self.unary(node)
        if kind in ("prefix", "postfix"):
            operand, t = self.lvalue(node.operand)
            if not is_numeric(t):
                self.refuse("TYPE_ERROR", f"{node.op} s'applique à un nombre (trouvé {t}).", node)
            op = ("pre" if kind == "prefix" else "post") + node.op
            return IRExpression(_id("inc"), "unary", operator=op, operands=(operand,), value_type=ir_type(t), location=loc), t
        if kind == "cast":
            return self.cast_expr(node)
        if kind == "binary":
            return self.binary(node)
        if kind == "ternary":
            return self.ternary(node)
        if kind == "call":
            return self.call(node)
        if kind == "new":
            return self.new(node)
        if kind == "new_array":
            return self.new_array(node)
        if kind == "array_init":
            assert node.type is not None
            t = self.resolve(node.type, node)
            return self.array_init(node, t), t
        if kind == "switch":
            return self.switch_expression(node)
        if kind == "assign":
            self.refuse("ASSIGNMENT_EXPRESSION_UNSUPPORTED", "Une affectation utilisée comme valeur n'est pas prise en charge : "
                        "en Kotlin, une affectation n'est pas une expression.", node)
        if kind in ("this_call", "super_call"):
            self.refuse("PARSE_ERROR", "this(...) et super(...) ne s'écrivent qu'en tête d'un constructeur.", node)
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression non prise en charge : {kind}.", node)

    def index_value(self, e: IRExpression, t: JT, at: N) -> IRExpression:
        if not is_integral(t) or t == LONG:
            self.refuse("TYPE_ERROR", f"Un indice est un int (trouvé {t}).", at)
        return self.cast(e, t, INT, at)

    def lower_literal(self, node: N, negative: bool) -> tuple[IRExpression, JT]:
        ltype = node.type
        text = node.value
        if ltype == "boolean":
            return self.literal(text, "bool", BOOLEAN, node), BOOLEAN
        if ltype == "string":
            return self.literal(text, "string", STRING, node), STRING
        if ltype == "char":
            return self.literal(text, "char", CHAR, node), CHAR
        if ltype in ("int", "long"):
            value, radix = _integer(text)
            bits = 32 if ltype == "int" else 64
            if radix == 10:
                limit = 2 ** (bits - 1)
                if value > limit or value == limit and not negative:
                    self.refuse("PARSE_ERROR", f"Littéral entier trop grand pour un {ltype} : {text}.", node)
            else:
                if value >= 2 ** bits:
                    self.refuse("PARSE_ERROR", f"Littéral entier trop grand pour un {ltype} : {text}.", node)
                if value >= 2 ** (bits - 1):
                    value -= 2 ** bits
            if negative:
                value = -value
            t = INT if ltype == "int" else LONG
            return self.literal(str(value), ltype, t, node), t
        digits = text.replace("_", "").rstrip("fFdD")
        if digits.endswith("."):
            digits += "0"
        if digits.startswith("."):
            digits = "0" + digits
        if "." not in digits and "e" not in digits.lower():
            digits += ".0"
        try:
            number = float(digits)
        except ValueError:
            self.refuse("PARSE_ERROR", f"Littéral flottant invalide : {text}.", node)
        if number == float("inf"):
            self.refuse("PARSE_ERROR", f"Littéral flottant trop grand : {text}.", node)
        if ltype == "float":
            import struct

            try:
                struct.pack("f", number)
            except OverflowError:
                self.refuse("PARSE_ERROR", f"Littéral float trop grand : {text}.", node)
        if negative:
            digits = "-" + digits
        t = FLOAT if ltype == "float" else DOUBLE
        return self.literal(digits, ltype, t, node), t

    def name(self, node: N) -> tuple[IRExpression, JT]:
        local = self.lookup_local(node.name)
        if local is not None:
            return self.identifier(node.name, local.type, node), local.type
        found = self.find_field(self.cls, node.name)
        if found is not None:
            return self.field_expr(found, None, node, implicit=True)
        self.refuse("UNKNOWN_NAME", f"Nom inconnu : '{node.name}'.", node)

    def find_field(self, info: ClassInfo | None, name: str) -> FieldInfo | None:
        if info is None:
            return None
        return info.fields.get(name)

    def field_expr(self, f: FieldInfo, target: IRExpression | None, node: N, implicit: bool = False) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        if f.static:
            return IRExpression(_id("mem"), "member", raw=f.name, operator="static", callee=f.owner, value_type=ir_type(f.type),
                                literal_type="implicit" if implicit else None, location=loc), f.type
        if target is None:
            if self.static:
                self.refuse("PARSE_ERROR", f"Le champ d'instance '{f.name}' n'est pas accessible dans un contexte static.", node)
            assert self.cls is not None
            this_t = JT("cls", self.cls.fqcn)
            target = IRExpression(_id("id"), "identifier", raw="this", operator="this", value_type=ir_type(this_t), location=loc)
        return IRExpression(_id("mem"), "member", raw=f.name, operator="field", operands=(target,), value_type=ir_type(f.type),
                            literal_type="implicit" if implicit else None, location=loc), f.type

    def class_named(self, node: N) -> ClassInfo | str | None:
        """A name used as a class: a project class, or the name of a class of the Java library."""
        dotted = _dotted(node)
        if node.kind == "field" and dotted is not None and self.lookup_local(dotted.split(".")[0]) is None and \
                self.find_field(self.cls, dotted.split(".")[0]) is None:
            if dotted in self.project.classes:
                return self.project.classes[dotted]
            package, _, simple = dotted.rpartition(".")
            if package in ("java.lang", "java.util") and (simple in _LIBRARY_CLASSES or _is_exception_name(simple)):
                return simple
            return None
        if node.kind != "name" or self.lookup_local(node.name) is not None or self.find_field(self.cls, node.name) is not None:
            return None
        found: ClassInfo | None = self.project.lookup(node.name, self.ctx)
        if found is not None:
            return found
        if node.name in _LIBRARY_CLASSES or node.name in _REFUSED_TYPES or _is_exception_name(node.name):
            return str(node.name)
        return None

    def field_access(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        owner = self.class_named(node.target)
        if isinstance(owner, ClassInfo):
            f = owner.fields.get(node.name)
            if f is None or not f.static:
                self.refuse("UNKNOWN_NAME", f"Champ static inconnu : {owner.name}.{node.name}.", node)
            if f.private and owner is not self.cls:
                self.refuse("PARSE_ERROR", f"Le champ {owner.name}.{node.name} est privé.", node)
            return self.field_expr(f, None, node)
        if isinstance(owner, str):
            key = (owner, node.name)
            if key in _CONSTANTS:
                t = _CONSTANTS[key]
                return IRExpression(_id("mem"), "member", raw=node.name, operator="const", callee=f"{owner}.{node.name}",
                                    value_type=ir_type(t), location=loc), t
            if owner == "System" and node.name in ("out", "err"):
                self.refuse("UNSUPPORTED_CONSTRUCT", f"System.{node.name} n'est pris en charge que pour print, println et printf.", node)
            if owner in _REFUSED_TYPES:
                code, message = _REFUSED_TYPES[owner]
                self.refuse(code, message, node)
            self.refuse("API_UNSUPPORTED", f"{owner}.{node.name} n'est pas pris en charge.", node)
        target, tt = self.expr(node.target)
        if tt.kind == "array" and node.name == "length":
            return IRExpression(_id("mem"), "member", raw="length", operator="length", operands=(target,), value_type=ir_type(INT),
                                location=loc), INT
        found = self.info(tt)
        if found is not None and node.name in found.fields:
            f = found.fields[node.name]
            if f.private and found is not self.cls:
                self.refuse("PARSE_ERROR", f"Le champ {found.name}.{node.name} est privé.", node)
            if f.static:
                self.refuse("STATIC_THROUGH_INSTANCE_UNSUPPORTED", f"Le champ static {node.name} lu à travers un objet : "
                            f"écrivez {found.name}.{node.name}.", node)
            return self.field_expr(f, target, node)
        self.refuse("UNKNOWN_NAME", f"Champ inconnu : {node.name} (sur {tt}).", node)

    def unary(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        op = node.op
        if op == "-" and node.operand.kind == "literal" and node.operand.type in ("int", "long", "float", "double"):
            return self.lower_literal(node.operand, negative=True)
        e, t = self.expr(node.operand)
        if op == "!":
            if t != BOOLEAN:
                self.refuse("TYPE_ERROR", f"! s'applique à un booléen (trouvé {t}).", node)
            return IRExpression(_id("un"), "unary", operator="!", operands=(e,), value_type=ir_type(BOOLEAN), location=loc), BOOLEAN
        if op == "~":
            if not is_integral(t):
                self.refuse("TYPE_ERROR", f"~ s'applique à un entier (trouvé {t}).", node)
        elif not is_numeric(t):
            self.refuse("TYPE_ERROR", f"{op} s'applique à un nombre (trouvé {t}).", node)
        p = unary_promote(t)
        e = self.cast(e, t, p, node)
        if op == "+":
            return e, p
        return IRExpression(_id("un"), "unary", operator=op, operands=(e,), value_type=ir_type(p), location=loc), p

    def cast_expr(self, node: N) -> tuple[IRExpression, JT]:
        target = self.resolve(node.type, node)
        e, t = self.expr(node.operand)
        if target == t:
            return e, t
        if target.kind == "prim" and t.kind == "prim":
            if (target == BOOLEAN) != (t == BOOLEAN):
                self.refuse("TYPE_ERROR", f"Cast de {t} vers {target} impossible.", node)
            return IRExpression(_id("cast"), "unary", operator="cast", operands=(e,), value_type=ir_type(target), location=self.loc(node)), target
        self.refuse("CAST_UNSUPPORTED", f"Le cast de {t} vers {target} n'est pas pris en charge.", node)

    def binary_operands(self, op: str, left: IRExpression, lt: JT, right: IRExpression, rt: JT, node: N) -> tuple[JT, IRExpression, IRExpression]:
        """The type of `left op right` (numeric operators) and the operands converted to it."""
        if op in _SHIFTS:
            if not is_integral(lt) or not is_integral(rt):
                self.refuse("TYPE_ERROR", f"{op} s'applique à des entiers ({lt}, {rt}).", node)
            pl, pr = unary_promote(lt), unary_promote(rt)
            return pl, self.cast(left, lt, pl, node), self.cast(right, rt, pr, node)
        if op in ("&", "|", "^") and lt == BOOLEAN and rt == BOOLEAN:
            return BOOLEAN, left, right
        if op in ("&", "|", "^"):
            if not is_integral(lt) or not is_integral(rt):
                self.refuse("TYPE_ERROR", f"{op} s'applique à des entiers ou à des booléens ({lt}, {rt}).", node)
        elif not is_numeric(lt) or not is_numeric(rt):
            self.refuse("TYPE_ERROR", f"{op} s'applique à des nombres ({lt}, {rt}).", node)
        p = binary_promote(lt, rt)
        return p, self.cast(left, lt, p, node), self.cast(right, rt, p, node)

    def binary(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        op = node.op
        if op == "+":
            pieces = _concat_pieces(node, self)
            if pieces is not None:
                return self.concat(pieces, node)
        left, lt = self.expr(node.left)
        right, rt = self.expr(node.right)
        if op in ("&&", "||"):
            if lt != BOOLEAN or rt != BOOLEAN:
                self.refuse("TYPE_ERROR", f"{op} s'applique à des booléens ({lt}, {rt}).", node)
            return IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(BOOLEAN), location=loc), BOOLEAN
        if op in ("==", "!="):
            if is_numeric(lt) and is_numeric(rt):
                p = binary_promote(lt, rt) if lt != rt else lt
                if lt == rt == CHAR:
                    p = CHAR
                left, right = self.cast(left, lt, p, node), self.cast(right, rt, p, node)
            elif lt == BOOLEAN and rt == BOOLEAN:
                pass
            elif is_string(lt) and is_string(rt):
                self.refuse("STRING_IDENTITY_UNSUPPORTED", "== sur des chaînes compare leurs références en Java : utilisez "
                            "equals.", node)
            elif lt.kind in ("cls", "array", "list", "builder") and lt == rt:
                op = "===" if op == "==" else "!=="
            else:
                self.refuse("TYPE_ERROR", f"{op} entre {lt} et {rt} non pris en charge.", node)
            return IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(BOOLEAN), location=loc), BOOLEAN
        result, left, right = self.binary_operands(op, left, lt, right, rt, node)
        if op in _COMPARISONS:
            return IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(BOOLEAN), location=loc), BOOLEAN
        return IRExpression(_id("bin"), "binary", operator=op, operands=(left, right), value_type=ir_type(result), location=loc), result

    def concat(self, pieces: list[N], node: N) -> tuple[IRExpression, JT]:
        """`a + b + ...` where Java concatenates: the pieces, each with its own type, from left to right.

        A leading group of non-string operands (1 + 2 + "x") is added first: it is one piece."""
        parts: list[IRExpression] = []
        for piece in pieces:
            e, t = self.expr(piece)
            self.printable(t, piece)
            parts.append(e)
        return IRExpression(_id("cat"), "call", operator="concat", operands=tuple(parts), value_type=ir_type(STRING), location=self.loc(node)), STRING

    def ternary(self, node: N) -> tuple[IRExpression, JT]:
        test = self.condition(node.test)
        a, at = self.expr(node.then)
        b, bt = self.expr(node.other)
        if at == bt:
            t = at
        elif is_numeric(at) and is_numeric(bt):
            t = binary_promote(at, bt)
            for small, other_t, other in ((at, bt, node.other), (bt, at, node.then)):
                if small.name in ("byte", "short", "char") and other_t == INT:
                    value = _constant(other, self)
                    if isinstance(value, int) and fits(value, small):
                        t = small
            if {at.name, bt.name} == {"byte", "short"}:
                t = JT("prim", "short")
            a = self.convert_branch(a, at, t, node.then)
            b = self.convert_branch(b, bt, t, node.other)
        else:
            self.refuse("TYPE_ERROR", f"Les deux branches de ?: ont des types incompatibles ({at}, {bt}).", node)
        return IRExpression(_id("cond"), "conditional", operands=(test, a, b), value_type=ir_type(t), location=self.loc(node)), t

    def convert_branch(self, e: IRExpression, source: JT, target: JT, at: N) -> IRExpression:
        if source == target:
            return e
        if widens(source, target):
            return self.cast(e, source, target, at)
        value = _constant(at, self)
        if target == CHAR and isinstance(value, int):
            return self.literal(chr(value), "char", CHAR, at)
        return self.cast(e, source, target, at)

    def switch_expression(self, node: N) -> tuple[IRExpression, JT]:
        subject, st = self.expr(node.subject)
        if not (is_integral(st) and st != LONG or st == STRING):
            self.refuse("SWITCH_UNSUPPORTED", f"switch sur une valeur de type {st} non pris en charge (int, char, String).", node.subject)
        if not node.arrow:
            self.refuse("SWITCH_UNSUPPORTED", "Une expression switch s'écrit avec case ... -> dans le sous-ensemble.", node)
        values: list[tuple[N, list[IRExpression] | None, N]] = []
        for case in node.cases:
            labels = None if case.labels is None else [self.case_label(label, st) for label in case.labels]
            body = case.body[0]
            if case.arrow == "block":
                items = body.items
                if len(items) != 1 or items[0].kind != "yield":
                    self.refuse("SWITCH_UNSUPPORTED", "Une branche case -> { ... } d'une expression switch ne contient que "
                                "yield valeur; dans le sous-ensemble.", body)
                values.append((case, labels, items[0].value))
            elif case.arrow == "throw":
                values.append((case, labels, body))
            else:
                values.append((case, labels, body.expr))
        if not any(labels is None for _, labels, _ in values):
            self.refuse("SWITCH_UNSUPPORTED", "Une expression switch demande une branche default.", node)
        typed: list[tuple[N, list[IRExpression] | None, IRExpression, JT | None, N]] = []
        for case, labels, value in values:
            if value.kind == "throw":
                e, t = self.expr(value.value)
                if not self.is_throwable(t):
                    self.refuse("PARSE_ERROR", "throw demande une exception.", value)
                typed.append((case, labels, IRExpression(_id("throw"), "call", operator="throw", operands=(e,), location=self.loc(value)), None, value))
            else:
                e, t = self.expr(value)
                typed.append((case, labels, e, t, value))
        kinds: list[JT] = [kind for *_, kind, _ in typed if kind is not None]
        if not kinds:
            self.refuse("SWITCH_UNSUPPORTED", "Une expression switch dont toutes les branches lèvent une exception.", node)
        result = kinds[0]
        for other in kinds[1:]:
            if other != result:
                if is_numeric(other) and is_numeric(result):
                    result = binary_promote(result, other)
                else:
                    self.refuse("TYPE_ERROR", "Les branches d'une expression switch ont des types incompatibles.", node)
        branches = []
        for case, labels, e, branch_type, value in typed:
            if branch_type is not None:
                e = self.convert_branch(e, branch_type, result, value)
            holder = IRExpression(_id("labels"), "array", operator="labels", operands=tuple(labels or ()), location=self.loc(case))
            branches.append(IRExpression(_id("case"), "array", operator="default" if labels is None else "case", operands=(holder, e),
                                         location=self.loc(case)))
        return IRExpression(_id("when"), "call", operator="when", operands=(subject, *branches), value_type=ir_type(result),
                            location=self.loc(node)), result

    def new_array(self, node: N) -> tuple[IRExpression, JT]:
        t = self.resolve(node.type, node)
        if None in node.dims:
            self.refuse("NULL_UNSUPPORTED", "Un tableau dont les dernières dimensions ne sont pas données contient null.", node)
        leaf = t
        while leaf.kind == "array" and leaf.elem is not None:
            leaf = leaf.elem
        if leaf.kind != "prim":
            self.refuse("NULL_UNSUPPORTED", f"new {leaf}[n] crée un tableau rempli de null : utilisez un initialiseur "
                        "{ ... }.", node)
        sizes = []
        for dim in node.dims:
            e, dt = self.expr(dim)
            sizes.append(self.index_value(e, dt, dim))
        return IRExpression(_id("array"), "array", operator="new", operands=tuple(sizes), value_type=ir_type(t), location=self.loc(node)), t

    def new(self, node: N) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        name = node.type.name
        if name in _LIST_NAMES:
            if name in ("List", "java.util.List"):
                self.refuse("TYPE_ERROR", "List est une interface : new ArrayList<>().", node)
            args = node.type.args
            if not args:
                self.refuse("GENERICS_UNSUPPORTED", "Les types bruts (new ArrayList()) ne sont pas pris en charge : new ArrayList<>().", node)
            t = None if args[0].name == "<>" else self.reference_type(node.type, node)
            operands = []
            if node.args:
                if len(node.args) != 1:
                    self.refuse("API_UNSUPPORTED", "new ArrayList prend au plus un argument.", node)
                e, et = self.expr(node.args[0])
                if et.kind != "list":
                    self.refuse("API_UNSUPPORTED", "new ArrayList(n) (capacité) n'est pas pris en charge : new ArrayList<>() "
                                "ou new ArrayList<>(autreListe).", node)
                if t is not None and et != t:
                    self.refuse("TYPE_ERROR", f"new {t} depuis une liste {et}.", node)
                t = t or et
                operands.append(e)
            return IRExpression(_id("new"), "call", operator="api", callee="list.new", operands=tuple(operands),
                                value_type=ir_type(t) if t else None, raw="diamond" if t is None else "", location=loc), t or JT("list")
        simple = name.removeprefix("java.lang.")
        if simple == "StringBuilder":
            operands = []
            if len(node.args) > 1:
                self.refuse("API_UNSUPPORTED", "new StringBuilder prend au plus un argument.", node)
            if node.args:
                e, et = self.expr(node.args[0])
                if et != STRING:
                    self.refuse("API_UNSUPPORTED", "new StringBuilder(n) (capacité) n'est pas pris en charge : "
                                "new StringBuilder() ou new StringBuilder(chaine).", node)
                operands.append(e)
            return IRExpression(_id("new"), "call", operator="api", callee="sb.new", operands=tuple(operands),
                                value_type=ir_type(BUILDER), location=loc), BUILDER
        if simple == "String":
            if len(node.args) == 1:
                e, et = self.expr(node.args[0])
                if et == JT("array", elem=CHAR):
                    return IRExpression(_id("call"), "call", operator="api", callee="string.fromChars", operands=(e,),
                                        value_type=ir_type(STRING), location=loc), STRING
            self.refuse("API_UNSUPPORTED", "new String(...) n'est pris en charge que depuis un char[].", node)
        if node.type.args:
            self.refuse("GENERICS_UNSUPPORTED", f"new {name}<...> n'est pas pris en charge.", node)
        found = self.project.lookup(name, self.ctx)
        if found is None:
            if _is_exception_name(name):
                t = exception_type(name)
                args = [self.expr(a) for a in node.args]
                if len(args) > 1 or args and args[0][1] != STRING:
                    self.refuse("API_UNSUPPORTED", f"new {simple}(...) prend au plus un message (String).", node)
                return IRExpression(_id("new"), "call", operator="new", callee=t.name, operands=tuple(a for a, _ in args),
                                    value_type=ir_type(t), location=loc), t
            if simple in _REFUSED_TYPES:
                code, message = _REFUSED_TYPES[simple]
                self.refuse(code, message, node)
            self.refuse("TYPE_UNSUPPORTED", f"Classe inconnue : {name}.", node)
        if not found.has_instance:
            self.refuse("UNSUPPORTED_CONSTRUCT", f"La classe {found.name} n'a que des membres static : Kotlin en fait un "
                        "object, qui ne s'instancie pas.", node)
        ctors = found.ctors or [MethodInfo("<init>", [], VOID, False, False, found.node, found.fqcn)]
        args = node.args
        matching = [c for c in ctors if len(c.params) == len(args)]
        if not matching:
            self.refuse("PARSE_ERROR", f"Aucun constructeur de {found.name} à {len(args)} argument(s).", node)
        ctor = matching[0]
        if ctor.private and found is not self.cls:
            self.refuse("PARSE_ERROR", f"Le constructeur de {found.name} est privé.", node)
        operands = self.arguments(ctor.params, args, node)
        t = JT("cls", found.fqcn)
        return IRExpression(_id("new"), "call", operator="new", callee=found.fqcn, operands=tuple(operands), value_type=ir_type(t),
                            location=loc), t

    def arguments(self, params: list[tuple[str, JT]], args: list[N], node: N) -> list[IRExpression]:
        out = []
        for (_, pt), arg in zip(params, args, strict=True):
            e, at = self.expr(arg)
            out.append(self.assign_convert(e, at, pt, arg, invocation=True))
        return out

    # -- calls -------------------------------------------------------------------------------
    def call(self, node: N) -> tuple[IRExpression, JT]:
        target = node.target
        if target is None:
            return self.user_call(self.cls, None, node, implicit=True)
        if target.kind == "field" and target.target.kind == "name" and target.target.name == "System" and \
                self.class_named(target.target) == "System" and target.name in ("out", "err"):
            return self.print_call(target.name, node)
        owner = self.class_named(target)
        if isinstance(owner, ClassInfo):
            return self.user_call(owner, None, node, static_only=True)
        if isinstance(owner, str):
            return self.library_static(owner, node)
        receiver, rt = self.expr(target)
        if rt.kind == "cls" and self.info(rt) is not None and not self.is_library_exception(rt):
            info = self.info(rt)
            if node.name in info.methods:  # type: ignore[union-attr]
                return self.user_call(info, receiver, node)
        return self.library_method(receiver, rt, node)

    def is_library_exception(self, t: JT) -> bool:
        return t.kind == "cls" and _is_exception_name(t.name) and self.info(t) is None

    def user_call(self, info: ClassInfo | None, receiver: IRExpression | None, node: N, implicit: bool = False,
                  static_only: bool = False) -> tuple[IRExpression, JT]:
        loc = self.loc(node)
        if info is None or node.name not in info.methods:
            if implicit:
                self.refuse("UNKNOWN_NAME", f"Méthode inconnue : {node.name}.", node)
            if info is not None and info.base is not None and node.name in ("getMessage", "toString") and receiver is not None:
                return self.library_method(receiver, JT("cls", info.fqcn), node)
            self.refuse("UNKNOWN_NAME", f"Méthode inconnue : {info.name if info else '?'}.{node.name}.", node)
        candidates = [m for m in info.methods[node.name] if len(m.params) == len(node.args)]
        if not candidates:
            self.refuse("PARSE_ERROR", f"Aucune méthode {node.name} à {len(node.args)} argument(s).", node)
        m = candidates[0]
        if m.private and info is not self.cls:
            self.refuse("PARSE_ERROR", f"La méthode {info.name}.{node.name} est privée.", node)
        operands = self.arguments(m.params, node.args, node)
        if m.static:
            if receiver is not None:
                self.refuse("STATIC_THROUGH_INSTANCE_UNSUPPORTED", f"La méthode static {node.name} appelée à travers un objet : "
                            f"écrivez {info.name}.{node.name}(...).", node)
            return IRExpression(_id("call"), "call", operator="static", callee=f"{info.fqcn}#{m.name}", operands=tuple(operands),
                                value_type=ir_type(m.ret), raw="implicit" if implicit else "", location=loc), m.ret
        if static_only:
            self.refuse("PARSE_ERROR", f"La méthode d'instance {node.name} appelée sur la classe {info.name}.", node)
        if receiver is None:
            if self.static:
                self.refuse("PARSE_ERROR", f"La méthode d'instance {node.name} n'est pas accessible dans un contexte static.", node)
            this_t = JT("cls", info.fqcn)
            receiver = IRExpression(_id("id"), "identifier", raw="this", operator="this", value_type=ir_type(this_t), location=loc)
        return IRExpression(_id("call"), "call", operator="method", callee=m.name, operands=(receiver, *operands),
                            value_type=ir_type(m.ret), raw="implicit" if implicit else "", location=loc), m.ret

    def api(self, callee: str, operands: list[IRExpression], ret: JT, node: N) -> tuple[IRExpression, JT]:
        return IRExpression(_id("call"), "call", operator="api", callee=callee, operands=tuple(operands), value_type=ir_type(ret),
                            location=self.loc(node)), ret

    def typed_args(self, node: N) -> list[tuple[IRExpression, JT]]:
        return [self.expr(a) for a in node.args]

    def expect_args(self, node: N, count: int | tuple[int, ...]) -> None:
        counts = (count,) if isinstance(count, int) else count
        if len(node.args) not in counts:
            self.refuse("API_UNSUPPORTED", f"{node.name} : {' ou '.join(map(str, counts))} argument(s) attendu(s).", node)

    def convert_to(self, item: tuple[IRExpression, JT], target: JT, at: N) -> IRExpression:
        return self.assign_convert(item[0], item[1], target, at, invocation=True)

    def print_call(self, stream: str, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        prefix = "print." if stream == "out" else "print.e"
        if name in ("println", "print"):
            self.expect_args(node, (0, 1) if name == "println" else 1)
            operands = []
            if node.args:
                e, t = self.expr(node.args[0])
                if t == JT("array", elem=CHAR):
                    self.refuse("ARRAY_PRINT_UNSUPPORTED", "println(char[]) n'est pas pris en charge : new String(tableau).", node)
                self.printable(t, node.args[0])
                operands.append(e)
            return self.api(prefix + name, operands, VOID, node)
        if name in ("printf", "format"):
            return self.api(prefix + "printf", self.format_args(node), VOID, node)
        if name == "flush":
            self.expect_args(node, 0)
            return self.api(prefix + "flush", [], VOID, node)
        self.refuse("API_UNSUPPORTED", f"System.{stream}.{name} n'est pas pris en charge.", node)

    def format_args(self, node: N) -> list[IRExpression]:
        if not node.args:
            self.refuse("API_UNSUPPORTED", "Format attendu.", node)
        fmt, ft = self.expr(node.args[0])
        if ft != STRING:
            self.refuse("API_UNSUPPORTED", "Le format est une chaîne (String).", node.args[0])
        out = [fmt]
        for arg in node.args[1:]:
            e, t = self.expr(arg)
            if t.kind == "array":
                self.refuse("API_UNSUPPORTED", "Un tableau passé à printf ou String.format serait étalé en arguments.", arg)
            self.printable(t, arg)
            out.append(e)
        return out

    def library_static(self, owner: str, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        if owner in _REFUSED_TYPES:
            code, message = _REFUSED_TYPES[owner]
            self.refuse(code, message, node)
        if owner == "Math":
            return self.math(node)
        if owner == "String":
            if name == "valueOf":
                self.expect_args(node, 1)
                e, t = self.expr(node.args[0])
                if t == JT("array", elem=CHAR):
                    return self.api("string.fromChars", [e], STRING, node)
                if t.kind not in ("prim", "string"):
                    self.refuse("API_UNSUPPORTED", f"String.valueOf({t}) n'est pas pris en charge.", node)
                return self.api("value.toString", [e], STRING, node)
            if name == "format":
                return self.api("string.format", self.format_args(node), STRING, node)
            if name == "join":
                if len(node.args) == 2:
                    sep, st = self.expr(node.args[0])
                    items, it = self.expr(node.args[1])
                    if st == STRING and it in (JT("list", elem=STRING), JT("array", elem=STRING)):
                        return self.api("string.join", [sep, items], STRING, node)
                self.refuse("API_UNSUPPORTED", "String.join(séparateur, liste ou tableau de String) seulement.", node)
            self.refuse("API_UNSUPPORTED", f"String.{name} n'est pas pris en charge.", node)
        if owner == "Character":
            self.expect_args(node, 1)
            e, t = self.expr(node.args[0])
            if t != CHAR:
                self.refuse("CODEPOINT_UNSUPPORTED", f"Character.{name} sur un int (point de code) n'est pas pris en charge : "
                            "passez un char.", node)
            if name in _CHAR_TESTS and name != "isAlphabetic":
                return self.api(f"char.{name}", [e], BOOLEAN, node)
            if name in ("toUpperCase", "toLowerCase"):
                return self.api(f"char.{name}", [e], CHAR, node)
            if name == "toString":
                return self.api("value.toString", [e], STRING, node)
            if name == "getNumericValue":
                return self.api("char.getNumericValue", [e], INT, node)
            self.refuse("API_UNSUPPORTED", f"Character.{name} n'est pas pris en charge.", node)
        if owner in ("Integer", "Long", "Double", "Float", "Short", "Byte", "Boolean"):
            return self.wrapper_static(owner, node)
        if owner == "System":
            if name == "exit":
                self.expect_args(node, 1)
                return self.api("system.exit", [self.convert_to(self.expr(node.args[0]), INT, node.args[0])], VOID, node)
            if name in ("currentTimeMillis", "nanoTime"):
                self.refuse("NONDETERMINISTIC_UNSUPPORTED", f"System.{name} change d'une exécution à l'autre.", node)
            self.refuse("API_UNSUPPORTED", f"System.{name} n'est pas pris en charge.", node)
        if owner == "Arrays":
            return self.arrays(node)
        if owner == "Collections":
            self.expect_args(node, 1)
            e, t = self.expr(node.args[0])
            if t.kind != "list" or t.elem is None:
                self.refuse("API_UNSUPPORTED", f"Collections.{name} sur une liste seulement.", node)
            if name in ("sort", "reverse"):
                if name == "sort" and t.elem.kind not in ("prim", "string"):
                    self.refuse("API_UNSUPPORTED", "Collections.sort d'objets demande un comparateur : non pris en charge.", node)
                return self.api(f"list.{name}", [e], VOID, node)
            if name in ("max", "min"):
                if t.elem.kind not in ("prim", "string"):
                    self.refuse("API_UNSUPPORTED", f"Collections.{name} d'objets n'est pas pris en charge.", node)
                return self.api(f"list.{name}", [e], t.elem, node)
            self.refuse("API_UNSUPPORTED", f"Collections.{name} n'est pas pris en charge.", node)
        if owner == "List":
            if name == "of":
                return self.list_of(node, "list.of")
            self.refuse("API_UNSUPPORTED", f"List.{name} n'est pas pris en charge.", node)
        self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)

    def list_of(self, node: N, callee: str) -> tuple[IRExpression, JT]:
        items = self.typed_args(node)
        if not items:
            self.refuse("API_UNSUPPORTED", f"{node.name}() sans élément : le type des éléments est inconnu.", node)
        elem = items[0][1]
        if any(t != elem for _, t in items) or elem.kind not in ("prim", "string", "cls"):
            self.refuse("API_UNSUPPORTED", f"{node.name}(...) d'éléments d'un même type simple seulement.", node)
        if elem.kind == "prim" and elem.name in ("byte", "short", "float"):
            self.refuse("API_UNSUPPORTED", f"Liste de {elem} non prise en charge.", node)
        t = JT("list", elem=elem)
        return self.api(callee, [e for e, _ in items], t, node)

    def math(self, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        items = self.typed_args(node)
        for _, t in items:
            if not is_numeric(t):
                self.refuse("TYPE_ERROR", f"Math.{name} s'applique à des nombres.", node)
        if name == "random":
            self.refuse("NONDETERMINISTIC_UNSUPPORTED", "Math.random change d'une exécution à l'autre.", node)
        if name in _MATH_DOUBLE1 or name in _MATH_DOUBLE2:
            self.expect_args(node, 1 if name in _MATH_DOUBLE1 else 2)
            return self.api(f"math.{name}", [self.convert_to(i, DOUBLE, node) for i in items], DOUBLE, node)
        if name == "signum":
            self.expect_args(node, 1)
            t = FLOAT if items[0][1] == FLOAT else DOUBLE
            return self.api("math.signum", [self.convert_to(items[0], t, node)], t, node)
        if name == "abs":
            self.expect_args(node, 1)
            t = unary_promote(items[0][1])
            return self.api("math.abs", [self.convert_to(items[0], t, node)], t, node)
        if name in ("max", "min"):
            self.expect_args(node, 2)
            t = binary_promote(items[0][1], items[1][1])
            return self.api(f"math.{name}", [self.convert_to(i, t, node) for i in items], t, node)
        if name == "round":
            self.expect_args(node, 1)
            if items[0][1] == FLOAT:
                return self.api("math.round", [items[0][0]], INT, node)
            return self.api("math.round", [self.convert_to(items[0], DOUBLE, node)], LONG, node)
        if name in _MATH_EXACT or name in _MATH_EXACT1:
            self.expect_args(node, 2 if name in _MATH_EXACT else 1)
            if any(not is_integral(t) for _, t in items):
                self.refuse("TYPE_ERROR", f"Math.{name} s'applique à des entiers.", node)
            t = LONG if any(t == LONG for _, t in items) else INT
            return self.api(f"math.{name}", [self.convert_to(i, t, node) for i in items], t, node)
        if name == "toIntExact":
            self.expect_args(node, 1)
            return self.api("math.toIntExact", [self.convert_to(items[0], LONG, node)], INT, node)
        self.refuse("API_UNSUPPORTED", f"Math.{name} n'est pas pris en charge.", node)

    def wrapper_static(self, owner: str, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        prim = BOXES[owner if owner != "Integer" else "Integer"]
        items = self.typed_args(node)
        if name in ("parseInt", "parseLong", "parseDouble", "parseBoolean", "valueOf", "parseFloat", "parseShort", "parseByte"):
            expected = {"parseInt": "Integer", "parseLong": "Long", "parseDouble": "Double", "parseBoolean": "Boolean",
                        "parseFloat": "Float", "parseShort": "Short", "parseByte": "Byte"}.get(name, owner)
            if expected != owner or len(items) not in (1, 2) or items[0][1] != STRING:
                self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge sous cette forme.", node)
            if owner in ("Short", "Byte", "Float"):
                self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)
            if len(items) == 2:
                if owner not in ("Integer", "Long"):
                    self.refuse("API_UNSUPPORTED", f"{owner}.{name} avec une base n'existe pas.", node)
                radix = _constant(node.args[1], self)
                if not isinstance(radix, int) or not 2 <= radix <= 36:
                    self.refuse("API_UNSUPPORTED", "La base de parseInt est une constante entre 2 et 36.", node)
                return self.api(f"parse.{prim.name}", [items[0][0], self.convert_to(items[1], INT, node)], prim, node)
            return self.api(f"parse.{prim.name}", [items[0][0]], prim, node)
        if name == "toString" and len(items) == 1:
            return self.api("value.toString", [self.convert_to(items[0], prim, node)], STRING, node)
        if name in ("toBinaryString", "toHexString", "toOctalString") and owner in ("Integer", "Long") and len(items) == 1:
            return self.api(f"{owner.lower()}.{name}", [self.convert_to(items[0], prim, node)], STRING, node)
        if name == "compare" and len(items) == 2:
            return self.api("value.compare", [self.convert_to(i, prim, node) for i in items], INT, node)
        if name in ("max", "min", "sum") and len(items) == 2 and owner in ("Integer", "Long", "Double"):
            if name == "sum":
                left = self.convert_to(items[0], prim, node)
                right = self.convert_to(items[1], prim, node)
                return IRExpression(_id("bin"), "binary", operator="+", operands=(left, right), value_type=ir_type(prim),
                                    location=self.loc(node)), prim
            return self.api(f"math.{name}", [self.convert_to(i, prim, node) for i in items], prim, node)
        if name in ("isNaN", "isInfinite", "isFinite") and owner in ("Double", "Float") and len(items) == 1:
            return self.api(f"double.{name}", [self.convert_to(items[0], prim, node)], BOOLEAN, node)
        if name == "signum" and owner in ("Integer", "Long") and len(items) == 1:
            return self.api(f"{owner.lower()}.signum", [self.convert_to(items[0], prim, node)], INT, node)
        if name == "bitCount" and owner in ("Integer", "Long") and len(items) == 1:
            return self.api(f"{owner.lower()}.bitCount", [self.convert_to(items[0], prim, node)], INT, node)
        self.refuse("API_UNSUPPORTED", f"{owner}.{name} n'est pas pris en charge.", node)

    def arrays(self, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        if name == "asList":
            return self.list_of(node, "list.asList")
        items = self.typed_args(node)
        if not items or items[0][1].kind != "array" or items[0][1].elem is None:
            self.refuse("API_UNSUPPORTED", f"Arrays.{name} sur un tableau seulement.", node)
        array, at = items[0]
        elem = at.elem
        assert elem is not None
        if name == "sort" and len(items) == 1:
            if elem.kind not in ("prim", "string") or elem == BOOLEAN:
                self.refuse("API_UNSUPPORTED", "Arrays.sort d'objets ou de booléens n'est pas pris en charge.", node)
            return self.api("array.sort", [array], VOID, node)
        if name == "toString" and len(items) == 1:
            self.printable(elem, node)
            return self.api("array.toString", [array], STRING, node)
        if name == "fill" and len(items) == 2:
            return self.api("array.fill", [array, self.convert_to(items[1], elem, node)], VOID, node)
        if name == "copyOf" and len(items) == 2:
            return self.api("array.copyOf", [array, self.convert_to(items[1], INT, node)], at, node)
        if name == "copyOfRange" and len(items) == 3:
            return self.api("array.copyOfRange", [array, self.convert_to(items[1], INT, node), self.convert_to(items[2], INT, node)], at, node)
        if name == "equals" and len(items) == 2 and items[1][1] == at:
            return self.api("array.equals", [array, items[1][0]], BOOLEAN, node)
        self.refuse("API_UNSUPPORTED", f"Arrays.{name} n'est pas pris en charge sous cette forme.", node)

    def library_method(self, receiver: IRExpression, rt: JT, node: N) -> tuple[IRExpression, JT]:
        name = node.name
        items = self.typed_args(node)
        count = len(items)
        if rt == STRING:
            return self.string_method(receiver, name, items, node)
        if rt == BUILDER:
            return self.builder_method(receiver, name, items, node)
        if rt.kind == "list":
            return self.list_method(receiver, rt, name, items, node)
        if rt.kind == "array":
            if name == "clone" and count == 0:
                return self.api("array.clone", [receiver], rt, node)
            self.refuse("API_UNSUPPORTED", f"Méthode de tableau non prise en charge : {name}.", node)
        if rt.kind == "nstring":
            self.refuse("NULL_UNSUPPORTED", "getMessage() peut valoir null : sa valeur ne peut qu'être affichée.", node)
        if self.is_throwable(rt):
            if name == "getMessage" and count == 0:
                return self.api("exc.getMessage", [receiver], NSTRING, node)
            if name == "toString" and count == 0:
                return self.api("value.toString", [receiver], STRING, node)
            if name == "printStackTrace":
                self.refuse("API_UNSUPPORTED", "printStackTrace écrit une pile d'appels qui diffère entre Java et Kotlin.", node)
            self.refuse("API_UNSUPPORTED", f"Méthode d'exception non prise en charge : {name}.", node)
        found = self.info(rt)
        if found is not None:
            if name == "toString" and count == 0 and found.has_to_string():
                return self.api("value.toString", [receiver], STRING, node)
            if name == "equals" and count == 1 and items[0][1] == rt:
                return self.api("value.equals", [receiver, items[0][0]], BOOLEAN, node)
            if name in ("hashCode", "toString", "getClass"):
                self.refuse("IDENTITY_UNSUPPORTED", f"{name}() d'un objet sans redéfinition dépend de son adresse.", node)
            self.refuse("UNKNOWN_NAME", f"Méthode inconnue : {found.name}.{name}.", node)
        if rt.kind == "prim":
            self.refuse("TYPE_ERROR", f"Un {rt} n'a pas de méthodes.", node)
        self.refuse("API_UNSUPPORTED", f"Méthode non prise en charge : {name}.", node)

    def string_method(self, s: IRExpression, name: str, items: list[tuple[IRExpression, JT]], node: N) -> tuple[IRExpression, JT]:
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]
        if name == "length" and count == 0:
            return self.api("string.length", [s], INT, node)
        if name == "charAt" and count == 1:
            return self.api("string.charAt", [s, self.index_value(args[0], kinds[0], node)], CHAR, node)
        if name == "substring" and count in (1, 2):
            return self.api("string.substring", [s, *(self.index_value(a, t, node) for a, t in items)], STRING, node)
        if name in ("indexOf", "lastIndexOf") and count in (1, 2):
            if kinds[0] not in (STRING, CHAR):
                self.refuse("CODEPOINT_UNSUPPORTED", f"{name}(int) cherche un point de code : passez un char ou une chaîne.", node)
            rest = [self.index_value(args[1], kinds[1], node)] if count == 2 else []
            return self.api(f"string.{name}", [s, args[0], *rest], INT, node)
        if name in ("contains", "startsWith", "endsWith", "equals", "equalsIgnoreCase") and count == 1:
            if kinds[0] != STRING:
                self.refuse("API_UNSUPPORTED", f"{name} attend une chaîne (String).", node)
            return self.api(f"string.{name}", [s, args[0]], BOOLEAN, node)
        if name in ("compareTo", "compareToIgnoreCase") and count == 1 and kinds[0] == STRING:
            return self.api(f"string.{name}", [s, args[0]], INT, node)
        if name in ("isEmpty", "toUpperCase", "toLowerCase", "trim", "toCharArray", "hashCode") and count == 0:
            ret = {"isEmpty": BOOLEAN, "toCharArray": JT("array", elem=CHAR), "hashCode": INT}.get(name, STRING)
            return self.api(f"string.{name}", [s], ret, node)
        if name == "replace" and count == 2:
            if kinds[0] == kinds[1] and kinds[0] in (CHAR, STRING):
                return self.api("string.replace", [s, *args], STRING, node)
            self.refuse("API_UNSUPPORTED", "replace(char, char) ou replace(String, String) seulement.", node)
        if name == "split" and count == 1 and kinds[0] == STRING:
            return self.api("string.split", [s, args[0]], JT("array", elem=STRING), node)
        if name == "repeat" and count == 1:
            value = _constant(node.args[0], self)
            if not isinstance(value, int) or value < 0:
                self.refuse("API_UNSUPPORTED", "repeat(n) est pris en charge avec un nombre constant positif : pour n < 0, "
                            "Java et Kotlin lèvent la même exception avec des messages différents.", node)
            return self.api("string.repeat", [s, self.convert_to(items[0], INT, node)], STRING, node)
        if name == "concat" and count == 1 and kinds[0] == STRING:
            return IRExpression(_id("cat"), "call", operator="concat", operands=(s, args[0]), value_type=ir_type(STRING),
                                location=self.loc(node)), STRING
        if name == "toString" and count == 0:
            return s, STRING
        if name in ("strip", "isBlank", "stripLeading", "stripTrailing", "matches", "replaceAll", "replaceFirst", "chars",
                    "lines", "format", "formatted", "intern", "codePointAt", "getBytes"):
            self.refuse("API_UNSUPPORTED", f"String.{name} n'est pas pris en charge (son équivalent Kotlin ne donne pas "
                        "toujours le même résultat, ou il n'en a pas).", node)
        self.refuse("API_UNSUPPORTED", f"String.{name} n'est pas pris en charge sous cette forme.", node)

    def builder_method(self, sb: IRExpression, name: str, items: list[tuple[IRExpression, JT]], node: N) -> tuple[IRExpression, JT]:
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]
        if name == "append" and count == 1:
            if kinds[0].kind == "array":
                self.refuse("API_UNSUPPORTED", "append d'un tableau n'est pas pris en charge.", node)
            self.printable(kinds[0], node)
            return self.api("sb.append", [sb, args[0]], BUILDER, node)
        if name == "insert" and count == 2:
            if kinds[1].kind == "array":
                self.refuse("API_UNSUPPORTED", "insert d'un tableau n'est pas pris en charge.", node)
            self.printable(kinds[1], node)
            return self.api("sb.insert", [sb, self.index_value(args[0], kinds[0], node), args[1]], BUILDER, node)
        if name in ("reverse",) and count == 0:
            return self.api("sb.reverse", [sb], BUILDER, node)
        if name == "length" and count == 0:
            return self.api("sb.length", [sb], INT, node)
        if name == "toString" and count == 0:
            return self.api("value.toString", [sb], STRING, node)
        if name == "charAt" and count == 1:
            return self.api("sb.charAt", [sb, self.index_value(args[0], kinds[0], node)], CHAR, node)
        if name == "setCharAt" and count == 2 and kinds[1] == CHAR:
            return self.api("sb.setCharAt", [sb, self.index_value(args[0], kinds[0], node), args[1]], VOID, node)
        if name == "deleteCharAt" and count == 1:
            return self.api("sb.deleteCharAt", [sb, self.index_value(args[0], kinds[0], node)], BUILDER, node)
        if name == "setLength" and count == 1:
            return self.api("sb.setLength", [sb, self.index_value(args[0], kinds[0], node)], VOID, node)
        if name in ("indexOf",) and count == 1 and kinds[0] == STRING:
            return self.api("sb.indexOf", [sb, args[0]], INT, node)
        self.refuse("API_UNSUPPORTED", f"StringBuilder.{name} n'est pas pris en charge sous cette forme.", node)

    def list_method(self, lst: IRExpression, lt: JT, name: str, items: list[tuple[IRExpression, JT]], node: N) -> tuple[IRExpression, JT]:
        elem = lt.elem
        assert elem is not None
        count = len(items)
        kinds = [t for _, t in items]
        args = [e for e, _ in items]

        def element(index: int) -> IRExpression:
            if kinds[index] != elem:
                self.refuse("TYPE_ERROR", f"Élément de type {kinds[index]} pour une liste de {elem} (Java ne convertit pas "
                            "avant d'envelopper).", node)
            return args[index]

        if name == "add" and count == 1:
            return self.api("list.add", [lst, element(0)], BOOLEAN, node)
        if name == "add" and count == 2:
            return self.api("list.addAt", [lst, self.index_value(args[0], kinds[0], node), element(1)], VOID, node)
        if name == "get" and count == 1:
            return self.api("list.get", [lst, self.index_value(args[0], kinds[0], node)], elem, node)
        if name == "set" and count == 2:
            return self.api("list.set", [lst, self.index_value(args[0], kinds[0], node), element(1)], elem, node)
        if name in ("size",) and count == 0:
            return self.api("list.size", [lst], INT, node)
        if name in ("isEmpty",) and count == 0:
            return self.api("list.isEmpty", [lst], BOOLEAN, node)
        if name == "clear" and count == 0:
            return self.api("list.clear", [lst], VOID, node)
        if name in ("contains", "indexOf", "lastIndexOf") and count == 1:
            return self.api(f"list.{name}", [lst, element(0)], BOOLEAN if name == "contains" else INT, node)
        if name == "remove" and count == 1:
            if is_integral(kinds[0]) and kinds[0] != LONG and kinds[0] != CHAR:
                return self.api("list.removeAt", [lst, self.cast(args[0], kinds[0], INT, node)], elem, node)
            if elem.kind == "prim":
                self.refuse("API_UNSUPPORTED", "remove d'une valeur dans une liste de nombres : Java choisit selon le type "
                            "de l'argument ; utilisez remove(indexOf(x)).", node)
            return self.api("list.remove", [lst, element(0)], BOOLEAN, node)
        if name == "addAll" and count == 1 and kinds[0] == lt:
            return self.api("list.addAll", [lst, args[0]], BOOLEAN, node)
        if name == "equals" and count == 1 and kinds[0] == lt:
            return self.api("value.equals", [lst, args[0]], BOOLEAN, node)
        if name == "toString" and count == 0:
            self.printable(lt, node)
            return self.api("value.toString", [lst], STRING, node)
        if name == "sort":
            self.refuse("LAMBDA_UNSUPPORTED", "list.sort(comparateur) n'est pas pris en charge : Collections.sort(liste).", node)
        self.refuse("API_UNSUPPORTED", f"List.{name} n'est pas pris en charge sous cette forme.", node)


# -- tree helpers ------------------------------------------------------------------------------
def _field_target(node: N, name: str) -> bool:
    return node.kind == "field" and node.target.kind == "this" and node.name == name or node.kind == "name" and node.name == name


def _scan_assigned(node: object, found: set[str]) -> None:
    """Names assigned (=, op=, ++, --) anywhere under `node`."""
    if isinstance(node, list):
        for item in node:
            _scan_assigned(item, found)
        return
    if not isinstance(node, N):
        return
    if node.kind == "assign" and node.target.kind == "name":
        found.add(node.target.name)
    if node.kind in ("prefix", "postfix") and node.operand.kind == "name":
        found.add(node.operand.name)
    for value in node.__dict__.values():
        if isinstance(value, (N, list)):
            _scan_assigned(value, found)


def _names_in(node: object) -> set[str]:
    found: set[str] = set()

    def walk(item: object) -> None:
        if isinstance(item, list):
            for x in item:
                walk(x)
        elif isinstance(item, N):
            if item.kind == "name":
                found.add(item.name)
            for value in item.__dict__.values():
                if isinstance(value, (N, list)):
                    walk(value)

    walk(node)
    return found


def _has_side_effect(node: N) -> bool:
    if node.kind in ("call", "new", "prefix", "postfix", "assign", "switch"):
        return True
    return any(isinstance(v, N) and _has_side_effect(v) for v in node.__dict__.values())


def _calls_or_shadows(node: N, written: set[str]) -> bool:
    """A loop bound that the body could change: it names a variable the body writes, or it calls something."""
    if node.kind == "call" and node.name == "length" and not node.args and node.target is not None and node.target.kind == "name":
        return node.target.name in written
    if node.kind in ("call", "new", "prefix", "postfix", "assign", "switch", "index"):
        return True
    if node.kind == "name" and node.name in written:
        return True
    return any(isinstance(v, N) and _calls_or_shadows(v, written) for v in node.__dict__.values())


def _dotted(node: N) -> str | None:
    """`a.b.c` written as a chain of names (a qualified class name), else None."""
    if node.kind == "name":
        return str(node.name)
    if node.kind == "field":
        head = _dotted(node.target)
        return f"{head}.{node.name}" if head is not None else None
    return None


def _length_receiver(node: N, name: str) -> bool:
    """Whether `name` is read in `node` as the receiver of .length() or .length (the bound of a range loop)."""
    if node.kind == "call" and node.name == "length" and node.target is not None and node.target.kind == "name":
        return bool(node.target.name == name)
    if node.kind == "field" and node.name == "length" and node.target.kind == "name":
        return bool(node.target.name == name)
    return any(isinstance(v, N) and _length_receiver(v, name) for v in node.__dict__.values())


def _stable_bound(node: N) -> bool:
    """A bound Kotlin may read once: a literal, a local or parameter, `t.length`, `s.length()`, or simple arithmetic of them."""
    if node.kind == "literal":
        return True
    if node.kind == "paren":
        return _stable_bound(node.inner)
    if node.kind == "unary" and node.op == "-":
        return _stable_bound(node.operand)
    if node.kind == "name":
        return True
    if node.kind == "field" and node.name == "length" and node.target.kind == "name":
        return True
    if node.kind == "call" and node.name == "length" and not node.args and node.target is not None and node.target.kind == "name":
        return True
    if node.kind == "binary" and node.op in ("+", "-", "*", "/"):
        return _stable_bound(node.left) and _stable_bound(node.right)
    return False


def _step(node: N, name: str) -> int | None:
    if node.kind in ("prefix", "postfix") and node.operand.kind == "name" and node.operand.name == name:
        return 1 if node.op == "++" else -1
    if node.kind == "assign" and node.op in ("+=", "-=") and node.target.kind == "name" and node.target.name == name:
        value = _literal_value(node.value)
        if isinstance(value, int) and value > 0 and node.value.kind == "literal" and node.value.type == "int":
            return value if node.op == "+=" else -value
    return None


def _literal_value(node: N) -> int | None:
    if node.kind == "literal" and node.type == "int":
        return _integer(node.value)[0]
    if node.kind == "unary" and node.op == "-" and node.operand.kind == "literal" and node.operand.type == "int":
        return -_integer(node.operand.value)[0]
    return None


def _integer(text: str) -> tuple[int, int]:
    digits = text.replace("_", "").rstrip("lL")
    lower = digits.lower()
    if lower.startswith("0x"):
        return int(lower[2:], 16), 16
    if lower.startswith("0b"):
        return int(lower[2:], 2), 2
    if len(digits) > 1 and digits.startswith("0"):
        return int(digits, 8), 8
    return int(digits), 10


def _constant(node: N, owner: Lowerer) -> object:
    """The value of a constant expression of int type (or char, as its code, or String), or None."""
    kind = node.kind
    if kind == "paren":
        return _constant(node.inner, owner)
    if kind == "literal":
        if node.type == "int":
            value, _ = _integer(node.value)
            return value - 2**32 if value >= 2**31 else value
        if node.type == "char":
            return ord(node.value)
        if node.type == "string":
            return node.value
        return None
    if kind == "unary" and node.op == "-":
        inner = _constant(node.operand, owner)
        return -inner if isinstance(inner, int) else None
    if kind == "name" and owner.lookup_local(node.name) is None:
        f = owner.find_field(owner.cls, node.name)
        return f.const if f is not None and f.static and f.final else None
    if kind == "field" and node.target.kind == "name":
        key = (node.target.name, node.name)
        if key in _CONSTANT_VALUES:
            return _CONSTANT_VALUES[key]
        found = owner.class_named(node.target)
        if isinstance(found, ClassInfo) and node.name in found.fields:
            f = found.fields[node.name]
            return f.const if f.static and f.final else None
    if kind == "binary" and node.op in ("+", "-", "*"):
        a, b = _constant(node.left, owner), _constant(node.right, owner)
        if isinstance(a, int) and isinstance(b, int):
            value = a + b if node.op == "+" else a - b if node.op == "-" else a * b
            return (value + 2**31) % 2**32 - 2**31
    return None


def _ends_jump(body: list[N]) -> bool:
    if not body:
        return False
    last = body[-1]
    if last.kind in ("break", "continue", "return", "throw"):
        return True
    if last.kind == "block":
        return _ends_jump(last.items)
    if last.kind == "if" and last.other is not None:
        return _ends_jump([last.then]) and _ends_jump([last.other])
    return False


def _concat_pieces(node: N, owner: Lowerer) -> list[N] | None:
    """`a + b + c`, read from the left: None when no operand is a String (an addition); otherwise the pieces Java
    concatenates, a leading numeric sum (1 + 2 + "x") staying one piece."""
    chain: list[N] = []
    current = node
    while current.kind == "binary" and current.op == "+":
        chain.append(current.right)
        current = current.left
    chain.append(current)
    chain.reverse()
    types = []
    for item in chain:
        types.append(_static_string(item, owner))
    if not any(types):
        return None
    first = types.index(True)
    pieces: list[N] = []
    if first > 1:
        head = chain[0]
        for item in chain[1:first]:
            head = N("binary", item, op="+", left=head, right=item)
        pieces.append(head)
    else:
        pieces.extend(chain[:first])
    pieces.extend(chain[first:])
    return pieces


def _static_string(node: N, owner: Lowerer) -> bool:
    """Whether an operand of + is a String, without lowering it twice (its type is computed on a copy of the scope)."""
    try:
        _, t = owner.expr(node)
    except Refused:
        return False
    return is_string(t)
