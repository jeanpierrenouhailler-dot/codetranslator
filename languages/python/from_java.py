"""IR lowered from Java -> Python that behaves like the Java program.

The Java front end (languages/java/source/lower.py) has made every implicit rule of Java explicit: promotions,
widening and narrowing are casts, a counting loop whose bound does not change is a range. This generator
writes that IR as Python, and calls the helpers of languages/python/jrt.py (copied into the module, only those
it uses) wherever Python's own operation would give another result:

- int and long keep 32 and 64 bits: a sum, a difference or a product is wrapped once, by `_j_int` or `_j_long`,
  around the whole computation (the low bits of a + b * c depend only on the low bits of a, b and c); a division
  rounds toward zero and throws ArithmeticException for a zero divisor; a shift reads the low bits of its distance.
- double is a Python float; a division by zero gives an infinity or NaN; float is a float rounded to 32 bits
  after each operation; Double.toString, Float.toString and String.format write the digits Java writes.
- char is a one-character string (a UTF-16 unit); String is a str whose characters are UTF-16 units.
- an array is a list whose indexes are checked (ArrayIndexOutOfBoundsException); List.of is a tuple and
  Arrays.asList a fixed-size list, whose changes throw UnsupportedOperationException as in Java.
- every Java class is a Python class: static members are class attributes and static methods, written
  `Class.member`; methods and constructors that differ by their number of parameters become one Python method
  that chooses by the number of arguments.
- exceptions keep their Java names and messages; Exception and AssertionError are `JavaException` and
  `JavaAssertionError`, so as not to hide Python's own.
"""

from __future__ import annotations

import builtins
import keyword
from decimal import Decimal
from fractions import Fraction

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRClass, IRExpression, IRFunction, IRMethod, IRModule, IRStatement, IRType, IRVariable

from .from_ruby import _escape, runtime_code

INDENT = "    "
RECURSION_LIMIT = 100_000
_RUNTIME_NAME = "jrt.py"
# Python precedence, low to high.
_TERNARY, _OR, _AND, _NOT, _COMPARE, _BOR, _BXOR, _BAND, _SHIFT, _ADD, _MUL, _UNARY, _POWER, _ATOM = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15
_INTEGRAL = {"i8", "i16", "i32", "i64"}
_FLOATING = {"f32", "f64"}
_KIND = {"i32": "int", "i64": "long", "i16": "short", "i8": "byte", "char": "char", "f64": "double", "f32": "float"}
_WRAP = {"i32": "_j_int", "i64": "_j_long", "i16": "_j_short", "i8": "_j_byte"}
_DEFAULTS = {"bool": "False", "i8": "0", "i16": "0", "i32": "0", "i64": "0", "char": '"\\x00"', "f32": "0.0", "f64": "0.0"}
# Exceptions of the Java library: the name of their class in the translated module.
_LIBRARY_EXCEPTIONS = {
    "Throwable", "Error", "RuntimeException", "ArithmeticException", "IndexOutOfBoundsException", "ArrayIndexOutOfBoundsException",
    "StringIndexOutOfBoundsException", "NullPointerException", "IllegalArgumentException", "NumberFormatException",
    "IllegalStateException", "UnsupportedOperationException", "NegativeArraySizeException", "ClassCastException",
    "NoSuchElementException", "ConcurrentModificationException", "StackOverflowError",
}
_RENAMED_EXCEPTIONS = {"Exception": "JavaException", "AssertionError": "JavaAssertionError"}
# Exceptions of .NET that languages/python/dnrt.py adds (C# -> Python): a class of the program does not take their names.
_DOTNET_EXCEPTIONS = {"FormatException", "DotNetArithmeticException", "OverflowException", "ArgumentOutOfRangeException",
                      "NotSupportedException"}
_CONSTANTS = {
    "Integer.MAX_VALUE": "2147483647", "Integer.MIN_VALUE": "-2147483648", "Long.MAX_VALUE": "9223372036854775807",
    "Long.MIN_VALUE": "-9223372036854775808", "Short.MAX_VALUE": "32767", "Short.MIN_VALUE": "-32768", "Byte.MAX_VALUE": "127",
    "Byte.MIN_VALUE": "-128", "Character.MAX_VALUE": '"\\uffff"', "Character.MIN_VALUE": '"\\x00"',
    "Double.MAX_VALUE": "1.7976931348623157e308", "Double.MIN_VALUE": "5e-324", "Float.MAX_VALUE": "3.4028234663852886e38",
    "Float.MIN_VALUE": "1.401298464324817e-45",
}
_MATH_CONSTANTS = {"Math.PI": "pi", "Math.E": "e", "Double.POSITIVE_INFINITY": "inf", "Double.NEGATIVE_INFINITY": "inf",
                   "Double.NaN": "nan", "Float.POSITIVE_INFINITY": "inf", "Float.NEGATIVE_INFINITY": "inf", "Float.NaN": "nan"}
# Functions of java.lang.Math whose Python counterpart gives the same double; the others go through a helper.
_MATH_SAME = {"cbrt": "cbrt", "sin": "sin", "cos": "cos", "tan": "tan", "atan": "atan", "atan2": "atan2", "hypot": "hypot",
              "toRadians": "radians", "toDegrees": "degrees", "tanh": "tanh"}
_MATH_GUARDED = {"exp": "exp", "asin": "asin", "acos": "acos", "sinh": "sinh", "cosh": "cosh", "expm1": "expm1", "log1p": "log1p"}
_NAMES_USED = {"self", "math", "sys"}
# Format conversions that the runtime writes as Java does, and the IR types each accepts.
_FORMAT_TYPES = {
    "d": {"i8", "i16", "i32", "i64"}, "x": {"i8", "i16", "i32", "i64"}, "X": {"i8", "i16", "i32", "i64"}, "o": {"i8", "i16", "i32", "i64"},
    "f": {"f32", "f64"}, "e": {"f32", "f64"}, "c": {"char"}, "C": {"char"}, "b": {"bool"}, "B": {"bool"},
}


def python_name(name: str) -> str:
    """A Java name that Python reserves (a keyword, a built-in function, a name of the runtime) gets a final _."""
    if keyword.iskeyword(name) or name in dir(builtins) or name in _NAMES_USED or name.startswith(("_j_", "_n_")) or \
            name.startswith("__") or name in _RENAMED_EXCEPTIONS.values() or name in _LIBRARY_EXCEPTIONS or name == "StringBuilder" or \
            name in _DOTNET_EXCEPTIONS:
        return name + "_"
    return name


def python_member_name(name: str) -> str:
    """The name of a method or a field: an attribute, which only a keyword or a name of the runtime would break."""
    if keyword.iskeyword(name) or name.startswith(("_j_", "_n_")) or name.startswith("__") or name in ("_java_name", "_message", "_cause"):
        return name + "_"
    return name


def _type(e: IRExpression | None) -> str:
    return e.value_type.name if e is not None and e.value_type is not None else ""


def _fqcn(t: IRType | None) -> str | None:
    return t.id.removeprefix("type:class:") if t is not None and t.id.startswith("type:class:") else None


def python_string(text: str) -> str:
    """A Python literal for a Java string: a character outside the BMP is written as its two UTF-16 units."""
    units = "".join(c if ord(c) < 0x10000 else chr(0xD800 + ((ord(c) - 0x10000) >> 10)) + chr(0xDC00 + ((ord(c) - 0x10000) & 0x3FF))
                    for c in text)
    return '"' + _escape(units, braces=False) + '"'


def _f32_exact(raw: str) -> float:
    """The 32-bit float nearest to a decimal literal (ties to even)."""
    import math

    v = Fraction(Decimal(raw))
    if v == 0:
        return math.copysign(0.0, -1.0 if raw.startswith("-") else 1.0)
    sign = -1.0 if v < 0 else 1.0
    v = abs(v)
    e = v.numerator.bit_length() - v.denominator.bit_length()
    if v < Fraction(2) ** e:
        e -= 1
    e = max(e, -126)
    scale = Fraction(2) ** (e - 23)
    q, r = divmod(v, scale)
    if r > scale / 2 or r == scale / 2 and q % 2:
        q += 1
    return sign * math.ldexp(int(q), e - 23)


class _Loop:
    """A loop being written: its label, the lines to run before a `continue` (the update of a for loop, the test of
    a do-while loop), and the flag through which a labelled jump from an inner loop reaches it."""

    def __init__(self, label: str | None, before_continue: list[str], flag: str | None = None) -> None:
        self.label, self.before_continue, self.flag = label, before_continue, flag


class JavaPythonGenerator:
    # The runtime files whose definitions the module carries, and the language whose rules they keep (the header of
    # the copied block); C# -> Python (from_csharp.py) adds dnrt.py.
    RUNTIME_FILES: tuple[str, ...] = (_RUNTIME_NAME,)
    RUNTIME_TITLE = "Java 21"
    RECURSION_LIMIT = RECURSION_LIMIT

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.helpers: set[str] = set()
        self.imports: dict[str, set[str]] = {}  # module -> names
        self.std: set[str] = set()  # modules of Python's library (math, sys)
        self.package = ""
        self.local_classes: dict[str, str] = {}  # qualified name -> Python name, for the classes of this module
        self.owner = ""  # Python name of the class being written
        self.loops: list[_Loop] = []
        self.temps = 0
        self.safe_indexes: list[tuple[str, str]] = []  # (array, counter) of the range loops being written
        self.known_lists: set[str] = set()  # locals that are certainly ArrayLists (built with new ArrayList, never reassigned)
        self.recursive = False
        self.owner_qualified = ""  # the Java class being written
        self.field_names: dict[tuple[str, str], str] = {}  # (class, Java field) -> attribute, when a method has the name

    # -- module -------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.package = module.name.rpartition(".")[0]
        primary = module.name.rsplit(".", 1)[-1]
        for cls in module.classes:
            self.local_classes[self.qualified(cls.name)] = python_name(cls.name)
        own = next((c for c in module.classes if c.name == primary), None)
        if own is None and (module.constants or module.variables or module.functions):
            self.local_classes[self.qualified(primary)] = python_name(primary)
        deferred: dict[str, set[str]] = {}  # a cycle of imports: imported once the classes of this module exist
        for imp in module.imports:
            spec = imp.target_specifier
            if spec is None:
                self.refuse(f"Fichier Java {imp.source} non résolu.", None, code="IMPORT_NOT_RESOLVED")
                continue
            for binding in imp.bindings:
                (deferred if imp.deferred else self.imports).setdefault(spec, set()).add(python_name(binding.name))
        blocks: list[str] = []
        after: list[str] = []
        statics = (list(module.constants), list(module.variables), list(module.functions))
        for cls in module.classes:
            own_statics = statics if cls is own else ([], [], [])
            self.rename_fields(cls, [*own_statics[0], *own_statics[1], *cls.fields], [*own_statics[2], *cls.methods])
        if own is None and any(statics):
            self.rename_fields(IRClass(f"{module.id}:primary", primary), [*statics[0], *statics[1]], statics[2])
        if own is None and any(statics):
            blocks.append(self.cls(IRClass(f"{module.id}:primary", primary, exported=True), statics, after))
        for cls in module.classes:
            blocks.append(self.cls(cls, statics if cls is own else ([], [], []), after))
        main = self.main_call(module, primary)
        lines: list[str] = [f"# {line}".rstrip() for c in module.comments for line in c.splitlines() if line.strip()][:20]
        if lines:
            lines.append("")
        lines.append("from __future__ import annotations")
        runtime: list[str] = []
        std = set(self.std)
        if main:
            std.add("sys")
        if self.helpers:
            code = runtime_code(self.helpers, tuple(_runtime_path(name) for name in self.RUNTIME_FILES))
            imports = [line for line in code.splitlines() if line.startswith(("import ", "from "))]
            body = "\n".join(line for line in code.splitlines() if not line.startswith(("import ", "from "))).strip("\n")
            title = self.RUNTIME_TITLE
            runtime = ["", "", f"# --- Sémantique de {title}, reproduite par la traduction (codetranslator) ---", "", *imports, "", "",
                       body, "", "", f"# --- Fin de la sémantique de {title.split()[0]} ---"]
        if self.recursive:
            std.add("sys")
        lines += ["", *[f"import {name}" for name in sorted(std)]] if std else []
        if self.imports:
            lines.append("")
            lines += [f"from {spec} import {', '.join(sorted(names))}" for spec, names in sorted(self.imports.items())]
        if self.recursive:  # the stack of the JVM (option -Xss4m of the sandbox) holds about 100 000 simple calls
            runtime += ["", "", f"sys.setrecursionlimit(max(sys.getrecursionlimit(), {self.RECURSION_LIMIT}))"]
        text = "\n".join(lines + runtime + ["", ""] + "\n\n\n".join(blocks).split("\n"))
        if deferred:
            text += "\n\n\n# Import circulaire : placé après les définitions pour que le module soit initialisé.\n"
            text += "\n".join(f"from {spec} import {', '.join(sorted(names))}  # noqa: E402" for spec, names in sorted(deferred.items()))
        if after:
            text += "\n\n\n" + "\n".join(after)
        if main:
            text += "\n\n\n" + main
        return text.strip("\n") + "\n", self.diagnostics

    def rename_fields(self, cls: IRClass, fields: list, methods: list) -> None:
        """Java keeps fields and methods apart, Python has one namespace per class: a field that has the name of a
        method of its class becomes name_ if it is private (only its class sees it), and is refused otherwise."""
        called = {python_member_name(m.name) for m in methods if m.name != "<init>"}
        taken = called | {python_member_name(f.name) for f in fields}
        for f in fields:
            if python_member_name(f.name) not in called:
                continue
            if f.exported:
                self.refuse(f"Le champ {cls.name}.{f.name} porte le nom d'une méthode de sa classe : Python ne peut pas garder "
                            "les deux. Rendez le champ private (il sera renommé) ou renommez-le.", None, code="NAME_CONFLICT")
                continue
            attribute = python_member_name(f.name) + "_"
            while attribute in taken:
                attribute += "_"
            taken.add(attribute)
            self.field_names[(self.qualified(cls.name), f.name)] = attribute

    def attribute(self, owner: str, name: str) -> str:
        return self.field_names.get((owner, name), python_member_name(name))

    def field_attribute(self, e: IRExpression) -> str:
        """The attribute of a member expression (a field of an object or a static field of a class)."""
        if e.operator == "static":
            return self.attribute(e.callee or "", e.raw)
        if e.literal_type == "implicit":
            return self.attribute(self.owner_qualified, e.raw)
        receiver = e.operands[0]
        owner = self.owner_qualified if receiver.kind == "identifier" and receiver.operator == "this" else _fqcn(receiver.value_type)
        return self.attribute(owner or "", e.raw)

    def qualified(self, name: str) -> str:
        return f"{self.package}.{name}" if self.package else name

    def main_call(self, module: IRModule, primary: str) -> str:
        """A class with `public static void main(String[] args)`: run when the module is the program."""
        functions = list(module.functions) + [m for c in module.classes if c.name == primary for m in c.methods if m.is_static]
        found = any(f.name == "main" and len(f.parameters) == 1 and f.parameters[0].type_ref is not None
                    and f.parameters[0].type_ref.id == "type:array<string>" for f in functions)
        if not found:
            return ""
        return f'if __name__ == "__main__":\n{INDENT}{self.helper("_j_main")}({python_name(primary)}.main, sys.argv[1:])'

    def helper(self, name: str) -> str:
        self.helpers.add(name)
        return name

    def refuse(self, message: str, at: IRStatement | IRExpression | None, code: str = "UNSUPPORTED_CONSTRUCT") -> None:
        location = at.location if at is not None else None
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.ERROR, "python-gen", location))

    def warn(self, code: str, message: str, at: IRStatement | IRExpression | IRMethod | IRFunction | None) -> None:
        location = at.location if at is not None else None
        if not any(d.code == code and d.location == location for d in self.diagnostics):
            self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "python-gen", location))

    # -- classes ------------------------------------------------------------------------------
    def class_name(self, qualified: str) -> str:
        """The Python name of a class: a class of the Java library, of this module or of an imported one."""
        simple = qualified.rsplit(".", 1)[-1]
        if qualified.startswith(("java.lang.", "java.util.")) or qualified in _LIBRARY_EXCEPTIONS or qualified in _RENAMED_EXCEPTIONS:
            name = _RENAMED_EXCEPTIONS.get(simple, simple)
            return self.helper(name)
        if qualified in self.local_classes:
            return self.local_classes[qualified]
        return python_name(simple)

    def cls(self, cls: IRClass, statics: tuple[list, list, list], after: list[str]) -> str:
        name = python_name(cls.name)
        self.owner = name
        self.owner_qualified = self.qualified(cls.name)
        attr = lambda field: self.attribute(self.owner_qualified, field)  # noqa: E731
        base = cls.base_types[0] if cls.base_types else None
        head = f"class {name}({self.class_name(_fqcn(base) or '')}):" if base is not None else f"class {name}:"
        body: list[str] = []
        if base is not None:  # Throwable.toString writes the qualified name of the class
            body.append(f'_java_name = "{self.qualified(cls.name)}"')
        constants, variables, functions = statics
        for c in constants:
            body.append(f"{attr(c.name)} = {self.expr(c.value)}")
        for v in [*variables, *(f for f in cls.fields if f.scope in ("static", "const"))]:
            value = v.initializer
            if value is None:
                body.append(f"{attr(v.name)} = {self.default(v.type_ref)}")
            elif _literal(value):
                body.append(f"{attr(v.name)} = {self.expr(value)}")
            else:  # run once every class of the module exists, in the order of the source
                body.append(f"{attr(v.name)} = {self.default(v.type_ref)}  # valeur donnée après les classes")
                after.append(f"{name}.{attr(v.name)} = {self.expr(value)}")
        fields = [f for f in cls.fields if f.scope == "field"]
        members: list[str] = []
        ctors = [m for m in cls.methods if m.name == "<init>"]
        if ctors or fields:
            members.append(self.constructors(ctors, fields, base is not None))
        methods: dict[str, list[IRMethod | IRFunction]] = {}
        for f in functions:
            methods.setdefault(f.name, []).append(f)
        for m in cls.methods:
            if m.name != "<init>":
                methods.setdefault(m.name, []).append(m)
        taken = {python_member_name(n) for n in methods} | {attr(f.name) for f in cls.fields}
        for group in methods.values():
            if len(group) == 1:
                members.append(self.method(group[0], python_member_name(group[0].name)))
                continue
            names = {}
            for overload in sorted(group, key=lambda m: len(m.parameters)):
                mangled = f"{python_member_name(overload.name)}_{len(overload.parameters)}"
                while mangled in taken:
                    mangled += "_"
                taken.add(mangled)
                names[len(overload.parameters)] = mangled
                members.append(self.method(overload, mangled))
            members.append(self.dispatcher(group, names))
        if not body and not members:
            body.append("pass")
        text = [head, *(INDENT + line for line in body)]
        for member in members:
            if len(text) > 1:
                text.append("")
            text += [INDENT + line if line else line for line in member.split("\n")]
        return "\n".join(text)

    def default(self, t: IRType | None) -> str:
        if t is None:
            return "None"
        return _DEFAULTS.get(t.name, "None")

    def is_static(self, m: IRMethod | IRFunction) -> bool:
        return isinstance(m, IRFunction) or m.is_static

    def dispatcher(self, group: list[IRMethod | IRFunction], names: dict[int, str]) -> str:
        """One Python method for the Java methods of one name: Java chooses by the number of arguments."""
        static = self.is_static(group[0])
        name = python_member_name(group[0].name)
        target = self.owner if static else "self"
        shown = ", ".join(f"{name}({', '.join(p.name for p in m.parameters)})" for m in sorted(group, key=lambda m: len(m.parameters)))
        lines = ["@staticmethod"] if static else []
        lines.append(f"def {name}({'' if static else 'self, '}*args):")
        lines.append(f'{INDENT}"""{shown} : Java choisit selon le nombre d\'arguments."""')
        counts = sorted(names)
        for count in counts[:-1]:
            lines.append(f"{INDENT}if len(args) == {count}:")
            lines.append(f"{INDENT * 2}return {target}.{names[count]}(*args)")
        lines.append(f"{INDENT}return {target}.{names[counts[-1]]}(*args)")
        return "\n".join(lines)

    def constructors(self, ctors: list[IRMethod], fields: list[IRVariable], derived: bool) -> str:
        inits = [f"self.{self.attribute(self.owner_qualified, f.name)} = {self.expr(f.initializer)}" for f in fields if f.initializer is not None]
        if not ctors:
            lines = ["def __init__(self):"]
            if derived:
                lines.append(f"{INDENT}super().__init__()")
            lines += [INDENT + line for line in inits] or ([] if derived else [f"{INDENT}pass"])
            return "\n".join(lines)
        if len(ctors) == 1:
            return self.constructor(ctors[0], "__init__", inits, {})
        names = {len(c.parameters): f"_init_{len(c.parameters)}" for c in ctors}
        parts = [self.constructor(c, names[len(c.parameters)], inits, names) for c in sorted(ctors, key=lambda c: len(c.parameters))]
        counts = sorted(names)
        shown = ", ".join(f"({', '.join(p.name for p in c.parameters)})" for c in sorted(ctors, key=lambda c: len(c.parameters)))
        lines = ["def __init__(self, *args):", f'{INDENT}"""Constructeurs {shown} : Java choisit selon le nombre d\'arguments."""']
        for count in counts[:-1]:
            lines.append(f"{INDENT}if len(args) == {count}:")
            lines.append(f"{INDENT * 2}self.{names[count]}(*args)")
            lines.append(f"{INDENT * 2}return")
        lines.append(f"{INDENT}self.{names[counts[-1]]}(*args)")
        return "\n\n".join(["\n".join(lines), *parts])

    def constructor(self, m: IRMethod, name: str, inits: list[str], names: dict[int, str]) -> str:
        body = list(m.body)
        head: list[str] = []
        delegated = False
        if body and body[0].kind == "expression" and body[0].expression is not None and \
                body[0].expression.operator in ("this_call", "super_call"):
            call = body.pop(0).expression
            assert call is not None
            args = ", ".join(self.expr(a) for a in call.operands)
            if call.operator == "this_call":
                head.append(f"self.{names.get(len(call.operands), '__init__')}({args})")
                delegated = True
            else:
                head.append(f"super().__init__({args})")
        lines = head + ([] if delegated else inits)
        self.begin_function(m)
        lines += self.block(body)
        params = self.params(m.parameters)
        return "\n".join([f"def {name}(self{', ' if params else ''}{params}):", *(INDENT + line for line in lines or ["pass"])])

    def params(self, params: tuple) -> str:
        return ", ".join(f"{python_name(p.name)}: {self.hint(p.type_ref)}" for p in params)

    def hint(self, t: IRType | None) -> str:
        """A type annotation (written, not evaluated: `from __future__ import annotations`)."""
        if t is None:
            return "None"
        name = t.name
        if name in _INTEGRAL:
            return "int"
        if name in _FLOATING:
            return "float"
        if name == "bool":
            return "bool"
        if name in ("char", "string"):
            return "str | None" if t.nullable else "str"
        if name in ("array", "java.list"):
            return f"list[{self.hint(t.type_args[0])}]"
        if name == "java.StringBuilder":
            return "StringBuilder"
        qualified = _fqcn(t)
        return self.class_name(qualified) if qualified else "object"

    def method(self, m: IRMethod | IRFunction, name: str) -> str:
        static = self.is_static(m)
        params = self.params(m.parameters)
        self.begin_function(m)
        body = self.block(list(m.body))
        returns = self.hint(m.return_type)
        own = f"self{', ' if params else ''}" if not static else ""
        lines = ["@staticmethod"] if static else []
        lines.append(f"def {name}({own}{params}) -> {returns}:")
        lines += [INDENT + line for line in body or ["pass"]]
        return "\n".join(lines)

    def begin_function(self, m: IRMethod | IRFunction) -> None:
        self.loops = []
        self.temps = 0
        self.safe_indexes = []
        self.known_lists = _array_lists(list(m.body))
        if _calls_itself(m, self.owner):
            self.recursive = True
            self.warn("RECURSION_DEPTH", self.recursion_warning(m), m)

    def recursion_warning(self, m: IRMethod | IRFunction) -> str:
        return (f"{m.name} est récursive : la traduction porte la limite de profondeur de Python à {self.RECURSION_LIMIT:_} appels "
                "(Java dépend de la taille de sa pile) ; une récursion très profonde peut échouer d'un seul côté "
                "(StackOverflowError en Java, RecursionError traduite en StackOverflowError en Python).")

    # -- statements ---------------------------------------------------------------------------
    def block(self, statements: list[IRStatement]) -> list[str]:
        lines: list[str] = []
        for s in statements:
            lines += self.statement(s)
            lines += self.jump_checks(s)
        return lines

    def branch(self, statements: tuple[IRStatement, ...] | list[IRStatement]) -> list[str]:
        lines = self.block(_flatten(statements))
        return [INDENT + line for line in lines] or [INDENT + "pass"]

    def statement(self, s: IRStatement) -> list[str]:
        kind = s.kind
        if kind == "declaration":
            assert s.variable_decl is not None
            v = s.variable_decl
            if v.initializer is None:
                return []
            if v.initializer.kind == "identifier" and v.initializer.raw == v.name:  # a copy of a parameter Java may assign
                return []
            return [f"{python_name(v.name)} = {self.expr(v.initializer)}"]
        if kind == "expression":
            assert s.expression is not None
            return self.expression_statement(s.expression)
        if kind == "assignment":
            assert s.target is not None and s.expression is not None
            return self.assignment(s.target, s.operator or "=", s.expression, s)
        if kind == "return":
            value = s.return_stmt.value if s.return_stmt else None
            return ["return" if value is None else f"return {self.expr(value)}"]
        if kind in ("break", "continue"):
            return self.jump(kind, s.text, s)
        if kind == "condition":
            return self.condition(s)
        if kind == "loop":
            return self.loop(s)
        if kind == "exception":
            return self.exception(s)
        self.refuse(f"Instruction « {kind} » non traduite en Python.", s)
        return []

    def jump(self, kind: str, label: str | None, s: IRStatement) -> list[str]:
        target = next((loop for loop in reversed(self.loops) if label is None or loop.label == label), None)
        if target is None:
            self.refuse(f"{kind} sans boucle englobante.", s)
            return [kind]
        if target is self.loops[-1]:
            return ([*target.before_continue] if kind == "continue" else []) + [kind]
        if target.flag is None:
            self.refuse(f"{kind} {label} : saut étiqueté non pris en charge ici.", s)
            return [kind]
        return [f'{target.flag} = "{kind}"', "break"]

    def jump_checks(self, s: IRStatement) -> list[str]:
        """After an inner loop from which a labelled break or continue leaves: go on leaving, or act at the target."""
        if s.kind != "loop" or not self.loops:
            return []
        lines: list[str] = []
        for label in _labels_jumped(s):
            target = next((loop for loop in reversed(self.loops) if loop.label == label), None)
            if target is None or target.flag is None:
                continue
            if target is self.loops[-1]:
                lines += [f'if {target.flag} == "break":', f"{INDENT}break", f'if {target.flag} == "continue":',
                          f"{INDENT}{target.flag} = None", *(INDENT + line for line in target.before_continue), f"{INDENT}continue"]
            else:
                lines += [f"if {target.flag}:", f"{INDENT}break"]
        return lines

    def expression_statement(self, e: IRExpression) -> list[str]:
        if e.kind == "unary" and e.operator in ("post++", "pre++", "post--", "pre--"):
            delta = 1 if e.operator.endswith("++") else -1
            return self.update(e.operands[0], lambda read: self.step(read, delta, _type(e.operands[0])), e)
        if e.kind == "call" and e.operator == "api":
            callee = e.callee or ""
            args = list(e.operands)
            if callee == "list.add" and _is_known_list(args[0], self.known_lists):
                return [f"{self.receiver(args[0])}.append({self.expr(args[1])})"]
            if callee == "list.set":
                return [f"{self.helper('_j_set')}({self.args(args)})"]
            if callee == "list.add":
                return [f"{self.helper('_j_add')}({self.args(args)})"]
        return [self.expr(e)]

    def step(self, read: str, delta: int, t: str) -> str:
        if t == "char":
            return f"{self.helper('_j_chr')}(ord({read}) {'+' if delta > 0 else '-'} 1)"
        if t == "f64":
            return f"{read} {'+' if delta > 0 else '-'} 1"
        if t == "f32":
            return f"{self.helper('_j_f32')}({read} {'+' if delta > 0 else '-'} 1)"
        return f"{self.helper(_WRAP[t])}({read} {'+' if delta > 0 else '-'} 1)"

    def update(self, target: IRExpression, compute, at: IRStatement | IRExpression) -> list[str]:
        """target = compute(read of target): the object and the index are evaluated once, as in Java."""
        if target.kind == "identifier":
            name = python_name(target.raw)
            return [f"{name} = {compute(name)}"]
        if target.kind == "member" and target.operator in ("field", "static"):
            if target.operator == "static" or target.literal_type == "implicit" or _pure(target.operands[0]):
                place = self.expr(target)
                return [f"{place} = {compute(place)}"]
            temp = self.temp()
            place = f"{temp}.{self.field_attribute(target)}"
            return [f"{temp} = {self.expr(target.operands[0])}", f"{place} = {compute(place)}"]
        if target.kind == "index":
            array, index = target.operands
            lines: list[str] = []
            array_code = self.receiver(array)
            if not _pure(array):
                temp = self.temp()
                lines.append(f"{temp} = {self.expr(array)}")
                array_code = temp
            if self.safe_index(array, index):
                index_code = self.expr(index)
            elif _pure(index) and _simple(index):
                lines.append(f"{self.helper('_j_ix')}({array_code}, {self.expr(index)})")
                index_code = self.expr(index)
            else:
                temp = self.temp()
                lines.append(f"{temp} = {self.helper('_j_ix')}({array_code}, {self.expr(index)})")
                index_code = temp
            place = f"{array_code}[{index_code}]"
            return lines + [f"{place} = {compute(place)}"]
        self.refuse("Affectation d'une cible non prise en charge.", at)
        return []

    def temp(self) -> str:
        self.temps += 1
        return f"_t{self.temps}"

    def assignment(self, target: IRExpression, op: str, value: IRExpression, at: IRStatement) -> list[str]:
        t = _type(target)
        if op == "=":
            if target.kind == "index":
                array, index = target.operands
                if self.safe_index(array, index):
                    return [f"{self.receiver(array)}[{self.expr(index)}] = {self.expr(value)}"]
                if not _pure(value) and not (index.kind == "literal" and array.kind == "identifier"):
                    # Java evaluates the array and the index before the value; Python, the value first
                    lines = []
                    array_code = self.receiver(array)
                    if not (array.kind == "identifier" or array.kind == "member" and _pure(array)):
                        temp = self.temp()
                        lines.append(f"{temp} = {self.expr(array)}")
                        array_code = temp
                    temp = self.temp()  # checked after the value is computed (JLS 15.26.1)
                    lines.append(f"{temp} = {self.expr(index)}")
                    return lines + [f"{array_code}[{self.helper('_j_ix')}({array_code}, {temp})] = {self.expr(value)}"]
                if _pure(array):
                    return [f"{self.receiver(array)}[{self.helper('_j_ix')}({self.expr(array)}, {self.expr(index)})] = {self.expr(value)}"]
                temp = self.temp()
                return [f"{temp} = {self.expr(array)}", f"{temp}[{self.helper('_j_ix')}({temp}, {self.expr(index)})] = {self.expr(value)}"]
            if target.kind == "member" and target.operator == "field" and target.literal_type != "implicit" and \
                    not _pure(target.operands[0]) and not _pure(value):  # the object first, as in Java
                temp = self.temp()
                return [f"{temp} = {self.expr(target.operands[0])}", f"{temp}.{self.field_attribute(target)} = {self.expr(value)}"]
            return [f"{self.place(target)} = {self.expr(value)}"]
        symbol = op[:-1]
        if t in ("string",) and symbol == "+":
            return self.update(target, lambda read: f"{read} + {self.text(value, _ADD + 1)}", at)
        return self.update(target, lambda read: self.combine(symbol, read, value, t, _type(value)), at)

    def combine(self, symbol: str, read: str, value: IRExpression, t: str, vt: str) -> str:
        """`read symbol value` computed in Java's type t (a compound assignment)."""
        right = self.expr(value, _MUL + 1)
        if t in ("i32", "i64"):
            wrap = self.helper(_WRAP[t])
            if symbol in ("+", "-", "*"):
                return f"{wrap}({read} {symbol} {right})"
            if symbol == "/":
                return f"{self.helper('_j_idiv' if t == 'i32' else '_j_ldiv')}({read}, {self.expr(value)})"
            if symbol == "%":
                return f"{self.helper('_j_rem')}({read}, {self.expr(value)})"
            if symbol in ("&", "|", "^"):
                return f"{read} {symbol} {right}"
            return self.shift(symbol, read, value, t)
        if t in ("i8", "i16"):
            self.refuse("Affectation composée sur un byte ou un short non prise en charge.", value)
            return read
        if t == "char":
            self.refuse("Affectation composée sur un char non prise en charge.", value)
            return read
        if t in _FLOATING:
            if symbol in ("+", "-", "*"):
                code = f"{read} {symbol} {right}"
            elif symbol == "/":
                code = self.divide(read, value)
            elif symbol == "%":
                code = f"{self.helper('_j_drem')}({read}, {self.expr(value)})"
            else:
                self.refuse(f"Opérateur {symbol}= sur un nombre à virgule.", value)
                return read
            return f"{self.helper('_j_f32')}({code})" if t == "f32" else code
        if t == "bool" and symbol in ("&", "|", "^"):
            return f"{read} {symbol} {right}"
        self.refuse(f"Affectation composée {symbol}= de type {t} non traduite.", value)
        return read

    def place(self, target: IRExpression) -> str:
        if target.kind == "identifier":
            return python_name(target.raw)
        return self.expr(target)

    def condition(self, s: IRStatement) -> list[str]:
        c = s.condition_stmt
        assert c is not None
        if s.operator == "block":
            return self.block(list(c.consequent))
        if s.operator == "when":
            return self.switch(s)
        lines = [f"if {self.expr(c.test)}:", *self.branch(c.consequent)]
        other = c.alternate
        while len(other) == 1 and other[0].kind == "condition" and other[0].operator is None:
            nested = other[0].condition_stmt
            assert nested is not None
            lines += [f"elif {self.expr(nested.test)}:", *self.branch(nested.consequent)]
            other = nested.alternate
        if other:
            lines += ["else:", *self.branch(other)]
        return lines

    def switch(self, s: IRStatement) -> list[str]:
        c = s.condition_stmt
        assert c is not None
        cases = []
        for case in c.consequent:
            inner = case.condition_stmt
            assert inner is not None
            patterns = [self.pattern(label) for label in inner.test.operands]
            cases.append((patterns, inner.consequent))
        if all(p is not None for patterns, _ in cases for p in patterns):
            lines = [f"match {self.expr(c.test)}:"]
            for patterns, body in cases:
                lines.append(f"{INDENT}case {' | '.join(p for p in patterns if p)}:")
                lines += [INDENT + line for line in self.branch(body)]
            if c.alternate:
                lines.append(f"{INDENT}case _:")
                lines += [INDENT + line for line in self.branch(c.alternate)]
            return lines
        subject = self.expr(c.test)
        lines = []
        if not _simple(c.test):
            temp = self.temp()
            lines.append(f"{temp} = {subject}")
            subject = temp
        first = True
        for case in c.consequent:
            inner = case.condition_stmt
            assert inner is not None
            test = " or ".join(f"{subject} == {self.expr(label, _COMPARE + 1)}" for label in inner.test.operands)
            lines += [f"{'if' if first else 'elif'} {test}:", *self.branch(inner.consequent)]
            first = False
        if c.alternate:
            lines += (["else:"] if not first else ["if True:"]) + self.branch(c.alternate)
        return lines

    def pattern(self, label: IRExpression) -> str | None:
        """A case label as a pattern of `match`: a literal, or a constant written Class.NAME (a value pattern)."""
        if label.kind == "literal" and label.literal_type in ("int", "long", "char", "string"):
            return self.expr(label)
        if label.kind == "unary" and label.operator == "cast" and label.operands[0].kind == "literal":
            return self.pattern(label.operands[0]) if label.operands[0].literal_type != "char" or _type(label) == "char" else None
        if label.kind == "member" and label.operator == "static":
            return self.expr(label)
        return None

    def loop(self, s: IRStatement) -> list[str]:
        loop = s.loop_stmt
        assert loop is not None
        label = s.text
        flag = None
        lines: list[str] = []
        if label and _jumped_from_inner(loop, label):
            flag = f"_saut_{label}"
            lines.append(f"{flag} = None")
        kind = loop.loop_kind
        if kind == "foreach":
            assert loop.iterable is not None
            head, safe = self.iterable(loop)
            self.loops.append(_Loop(label, [], flag))
            if safe:
                self.safe_indexes.append(safe)
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
                if safe:
                    self.safe_indexes.pop()
            return lines + [head, *body]
        if kind == "while":
            assert loop.condition is not None
            self.loops.append(_Loop(label, [], flag))
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
            return lines + [f"while {self.expr(loop.condition)}:", *body]
        if kind == "do_while":
            assert loop.condition is not None
            test = self.expr(loop.condition, _NOT + 1)
            check = [f"if not {test}:", f"{INDENT}break"]
            self.loops.append(_Loop(label, check, flag))
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
            return lines + ["while True:  # do ... while", *body, *(INDENT + line for line in check)]
        if loop.init_stmt is not None:
            lines += self.statement(loop.init_stmt)
        update = list(loop.update_stmt.condition_stmt.consequent) if loop.update_stmt and loop.update_stmt.condition_stmt else []
        update_lines = [line for u in update for line in self.statement(u)]
        self.loops.append(_Loop(label, update_lines, flag))
        try:
            body = self.branch(loop.body)
        finally:
            self.loops.pop()
        test = self.expr(loop.condition) if loop.condition is not None else "True"
        body = [line for line in body if line != INDENT + "pass"] if update_lines else body
        return lines + [f"while {test}:", *body, *(INDENT + line for line in update_lines)]

    def iterable(self, loop) -> tuple[str, tuple[str, str] | None]:
        e = loop.iterable
        name = python_name(loop.binding_name or "_")
        if e.kind == "call" and e.operator == "api" and (e.callee or "").startswith("range."):
            start, end, *step = e.operands
            char = _type(start) == "char"
            a = f"ord({self.expr(start)})" if char else self.expr(start)
            b_expr = f"ord({self.expr(end)})" if char else self.expr(end, _ADD + 1)
            callee = e.callee
            if callee == "range.until":
                args = [a, self.expr(end) if not char else b_expr]
            elif callee == "range.to":
                args = [a, _plus(b_expr, 1)]
            else:
                args = [a, _plus(b_expr, -1)]
            if step:
                args.append(("-" if callee == "range.downTo" else "") + self.expr(step[0], _UNARY))
            elif callee == "range.downTo":
                args.append("-1")
            if args[0] == "0" and len(args) == 2:
                args = args[1:]
            text = f"range({', '.join(args)})"
            if char:
                return f"for {name} in map(chr, {text}):", None
            safe = None
            if callee == "range.until" and not step and _type(start) == "i32" and start.kind == "literal" and start.raw == "0" and \
                    end.kind == "member" and end.operator == "length" and end.operands[0].kind == "identifier":
                safe = (end.operands[0].raw, loop.binding_name or "")
            return f"for {name} in {text}:", safe
        return f"for {name} in {self.expr(e)}:", None

    def safe_index(self, array: IRExpression, index: IRExpression) -> bool:
        """a[i] in `for (int i = 0; i < a.length; i++)`: the front end has checked that neither a nor i changes."""
        return array.kind == "identifier" and index.kind == "identifier" and (array.raw, index.raw) in self.safe_indexes

    def exception(self, s: IRStatement) -> list[str]:
        exc = s.exception_stmt
        assert exc is not None
        if exc.action == "raise":
            assert exc.message_expr is not None
            return [f"raise {self.expr(exc.message_expr)}"]
        lines = ["try:", *self.branch(exc.try_body)]
        for item in exc.catch_body:  # catch (A | B e): one handler per type, the same body
            handler = item.exception_stmt
            assert handler is not None and handler.error_type is not None
            caught = self.caught(handler.error_type)
            lines += [f"except {caught} as {python_name(handler.binding_name or 'e')}:", *self.branch(handler.catch_body)]
        if exc.finally_body:
            lines += ["finally:", *self.branch(exc.finally_body)]
        return lines

    def caught(self, error_type: IRType) -> str:
        """What an `except` names for one type of a catch."""
        caught = self.class_name(_fqcn(error_type) or "")
        if (_fqcn(error_type) or "").rsplit(".", 1)[-1] in ("StackOverflowError", "Error", "Throwable"):
            caught = f"({caught}, RecursionError)"  # Python's StackOverflowError
        return caught

    # -- expressions --------------------------------------------------------------------------
    def expr(self, e: IRExpression, parent: int = 0) -> str:
        code, level = self.code(e)
        return f"({code})" if level < parent else code

    def receiver(self, e: IRExpression) -> str:
        code, level = self.code(e)
        return f"({code})" if level < _ATOM else code

    def args(self, args: list[IRExpression]) -> str:
        return ", ".join(self.expr(a) for a in args)

    def code(self, e: IRExpression) -> tuple[str, int]:
        kind = e.kind
        if kind == "literal":
            return self.literal(e)
        if kind == "identifier":
            return ("self" if e.operator == "this" else python_name(e.raw)), _ATOM
        if kind == "member":
            return self.member(e), _ATOM
        if kind == "index":
            array, index = e.operands
            if self.safe_index(array, index):
                return f"{self.receiver(array)}[{self.expr(index)}]", _ATOM
            if _pure(array):
                return f"{self.receiver(array)}[{self.helper('_j_ix')}({self.expr(array)}, {self.expr(index)})]", _ATOM
            return f"{self.helper('_j_get_item')}({self.expr(array)}, {self.expr(index)})", _ATOM
        if kind == "unary":
            return self.unary(e)
        if kind == "binary":
            return self.binary(e)
        if kind == "conditional":
            test, a, b = e.operands
            return f"{self.expr(a, _TERNARY + 1)} if {self.expr(test, _TERNARY + 1)} else {self.expr(b, _TERNARY)}", _TERNARY
        if kind == "array":
            return self.array(e), _ATOM
        if kind == "call":
            return self.call(e)
        self.refuse(f"Expression « {kind} » non traduite en Python.", e)
        return "None", _ATOM

    def literal(self, e: IRExpression) -> tuple[str, int]:
        kind, raw = e.literal_type, e.raw
        if kind == "bool":
            return ("True" if raw == "true" else "False"), _ATOM
        if kind in ("char", "string"):
            return python_string(raw), _ATOM
        if kind in ("int", "long"):
            return raw, _UNARY if raw.startswith("-") else _ATOM
        if kind == "float":
            value = _f32_exact(raw)
            if float(raw) == value:
                text = raw
            else:
                text = f"{self.helper('_j_f32')}({raw})"
                import struct

                if struct.unpack("f", struct.pack("f", float(raw)))[0] != value:
                    text = repr(value)
            return text, _UNARY if text.startswith("-") else _ATOM
        return raw, _UNARY if raw.startswith("-") else _ATOM

    def member(self, e: IRExpression) -> str:
        op = e.operator
        if op == "length":
            return f"len({self.expr(e.operands[0])})"
        if op == "field":
            if e.literal_type == "implicit":
                return f"self.{self.field_attribute(e)}"
            return f"{self.receiver(e.operands[0])}.{self.field_attribute(e)}"
        if op == "static":
            return f"{self.class_name(e.callee or '')}.{self.field_attribute(e)}"
        if op == "const":
            key = e.callee or ""
            if key in _CONSTANTS:
                return _CONSTANTS[key]
            if key in _MATH_CONSTANTS:
                self.std.add("math")
                text = f"math.{_MATH_CONSTANTS[key]}"
                return f"-{text}" if "NEGATIVE" in key else text
        self.refuse(f"Membre « {e.raw} » non traduit en Python.", e)
        return "None"

    def unary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        operand = e.operands[0]
        if op == "cast":
            return self.cast(operand, _type(e))
        if op in ("post++", "post--", "pre++", "pre--"):
            return self.increment(e)
        if op == "!":
            return f"not {self.expr(operand, _NOT)}", _NOT
        t = _type(e)
        if op == "-":
            if t in ("i32", "i64"):
                inner, _ = self.ring(operand, t)
                return f"{self.helper(_WRAP[t])}(-{_wrap_unary(inner)})", _ATOM
            if t == "f32":
                return f"-{self.expr(operand, _UNARY)}", _UNARY
            return f"-{self.expr(operand, _UNARY)}", _UNARY
        if op == "+":
            return self.code(operand)
        if op == "~":
            return f"~{self.expr(operand, _UNARY)}", _UNARY
        self.refuse(f"Opérateur unaire « {op} » non traduit.", e)
        return "None", _ATOM

    def increment(self, e: IRExpression) -> tuple[str, int]:
        """++ or -- inside an expression: the old value (post) or the new one (pre)."""
        op = e.operator or ""
        target = e.operands[0]
        delta = 1 if op.endswith("++") else -1
        post = op.startswith("post")
        t = _type(target)
        if target.kind == "identifier":
            name = python_name(target.raw)
            new = self.step(name, delta, t)
            if post:
                return f"({name}, {name} := {new})[0]", _ATOM
            return f"({name} := {new})", _ATOM
        if target.kind == "member" and target.operator in ("field", "static"):
            if target.operator == "static":
                obj = self.class_name(target.callee or "")
            elif target.literal_type == "implicit":
                obj = "self"
            else:
                obj = self.expr(target.operands[0])
            return f'{self.helper("_j_bump_attr")}({obj}, "{self.field_attribute(target)}", {delta}, "{_KIND[t]}", {post})', _ATOM
        if target.kind == "index":
            array, index = target.operands
            return f'{self.helper("_j_bump_item")}({self.expr(array)}, {self.expr(index)}, {delta}, "{_KIND[t]}", {post})', _ATOM
        self.refuse("++ ou -- sur une cible non prise en charge.", e)
        return "None", _ATOM

    def cast(self, operand: IRExpression, to: str) -> tuple[str, int]:
        source = _type(operand)
        if operand.kind == "literal" and operand.literal_type == "int" and to in ("i64", "f64", "f32"):
            raw = operand.raw
            text = raw if to == "i64" else f"{raw}.0"
            if to == "f32" and _f32_exact(raw) != int(raw):  # the nearest float, as Java converts it
                text = repr(_f32_exact(raw))
            return text, _UNARY if text.startswith("-") else _ATOM
        if operand.kind == "literal" and operand.literal_type == "char" and to in ("i32", "i64"):
            return str(ord(operand.raw)), _ATOM
        if source == to:
            return self.code(operand)
        if source == "char":
            code = f"ord({self.expr(operand)})"
            if to in ("i32", "i64"):
                return code, _ATOM
            if to == "f64":
                return f"float({code})", _ATOM
            if to == "f32":
                return f"{self.helper('_j_f32')}(float({code}))", _ATOM
            return f"{self.helper(_WRAP[to])}({code})", _ATOM
        if to == "char":
            if source in _FLOATING:
                return f"{self.helper('_j_chr')}({self.helper('_j_d2i')}({self.expr(operand)}))", _ATOM
            return f"{self.helper('_j_chr')}({self.expr(operand)})", _ATOM
        if source in _FLOATING:
            if to == "f64":
                return self.code(operand)
            if to == "f32":
                return f"{self.helper('_j_f32')}({self.expr(operand)})", _ATOM
            if to == "i64":
                return f"{self.helper('_j_d2l')}({self.expr(operand)})", _ATOM
            whole = f"{self.helper('_j_d2i')}({self.expr(operand)})"
            return (whole if to == "i32" else f"{self.helper(_WRAP[to])}({whole})"), _ATOM
        if source in _INTEGRAL:
            if to == "f64":
                return f"float({self.expr(operand)})", _ATOM
            if to == "f32":
                if source == "i64":
                    return f"{self.helper('_j_l2f')}({self.expr(operand)})", _ATOM
                return f"{self.helper('_j_f32')}(float({self.expr(operand)}))", _ATOM
            if to in _INTEGRAL:
                bits = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}
                if bits[to] >= bits[source]:
                    return self.code(operand)
                inner, _ = self.ring(operand, source) if source in ("i32", "i64") else (self.expr(operand), 0)
                return f"{self.helper(_WRAP[to])}({inner})", _ATOM
        self.refuse(f"Conversion de {source} vers {to} non traduite en Python.", operand)
        return self.code(operand)

    def ring(self, e: IRExpression, t: str) -> tuple[str, bool]:
        """An int or long computation of +, -, *, <<, &, |, ^ and ~, written without wrapping its intermediate results:
        their low bits are those Java computes. The flag says whether the result may be out of range."""
        if e.kind == "binary" and _type(e) == t and e.operator in ("+", "-", "*", "&", "|", "^", "<<"):
            left, right = e.operands
            if e.operator == "<<":
                if right.kind != "literal":
                    return self.expr(e, _ADD), False
                a, _ = self.ring(left, t)
                distance = int(right.raw) & (31 if t == "i32" else 63)
                return f"{_group(a, _SHIFT)} << {distance}", True
            a, wide_a = self.ring(left, t)
            b, wide_b = self.ring(right, t)
            level = {"+": _ADD, "-": _ADD, "*": _MUL, "&": _BAND, "|": _BOR, "^": _BXOR}[e.operator]
            text = f"{_group(a, level)} {e.operator} {_group(b, level + (1 if e.operator in '-' else 0), right_side=True)}"
            if e.operator in ("&", "|", "^"):
                return text, wide_a or wide_b
            return text, True
        if e.kind == "unary" and e.operator == "-" and _type(e) == t:
            inner, _ = self.ring(e.operands[0], t)
            return f"-{_wrap_unary(inner)}", True
        if e.kind == "unary" and e.operator == "~" and _type(e) == t:
            inner, wide = self.ring(e.operands[0], t)
            return f"~{_wrap_unary(inner)}", wide
        return self.expr(e, _UNARY), False

    def binary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        left, right = e.operands
        t = _type(e)
        if op in ("&&", "||"):
            level = _AND if op == "&&" else _OR
            word = "and" if op == "&&" else "or"
            return f"{self.expr(left, level)} {word} {self.expr(right, level + 1)}", level
        if op in ("===", "!=="):
            word = "is" if op == "===" else "is not"
            return f"{self.expr(left, _COMPARE + 1)} {word} {self.expr(right, _COMPARE + 1)}", _COMPARE
        if op in ("==", "!=", "<", ">", "<=", ">="):
            a, b = _char_pair(left, right)
            if a is not None and b is not None:  # two chars promoted to int: compared as characters
                return f"{self.expr(a, _COMPARE + 1)} {op} {self.expr(b, _COMPARE + 1)}", _COMPARE
            return f"{self.expr(left, _COMPARE + 1)} {op} {self.expr(right, _COMPARE + 1)}", _COMPARE
        if t == "bool" and op in ("&", "|", "^"):
            level = {"&": _BAND, "|": _BOR, "^": _BXOR}[op]
            return f"{self.expr(left, level)} {op} {self.expr(right, level + 1)}", level
        if t in ("i32", "i64"):
            if op in ("+", "-", "*", "&", "|", "^") or op == "<<" and right.kind == "literal":
                text, wide = self.ring(e, t)
                if wide:
                    return f"{self.helper(_WRAP[t])}({text})", _ATOM
                level = {"&": _BAND, "|": _BOR, "^": _BXOR}.get(op, _ADD)
                return text, level
            if op == "/":
                return f"{self.helper('_j_idiv' if t == 'i32' else '_j_ldiv')}({self.expr(left)}, {self.expr(right)})", _ATOM
            if op == "%":
                return f"{self.helper('_j_rem')}({self.expr(left)}, {self.expr(right)})", _ATOM
            return self.shift(op, self.expr(left, _SHIFT), right, t), _ATOM if op != ">>" else _SHIFT
        if t in _FLOATING:
            if op in ("+", "-", "*"):
                level = _ADD if op in "+-" else _MUL
                code = f"{self.expr(left, level)} {op} {self.expr(right, level + 1)}"
            elif op == "/":
                code = self.divide(self.expr(left, _MUL), right)
                level = _MUL
            elif op == "%":
                code, level = f"{self.helper('_j_drem')}({self.expr(left)}, {self.expr(right)})", _ATOM
            else:
                self.refuse(f"Opérateur « {op} » sur des nombres à virgule.", e)
                return "None", _ATOM
            if t == "f32":
                return f"{self.helper('_j_f32')}({code})", _ATOM
            return code, level
        self.refuse(f"Opérateur binaire « {op} » de type {t} non traduit en Python.", e)
        return "None", _ATOM

    def divide(self, left: str, right: IRExpression) -> str:
        """/ of doubles: a division by zero gives an infinity or NaN in Java, an error in Python."""
        value = _number(right)
        if value is not None and value != 0:
            return f"{left} / {self.expr(right, _MUL + 1)}"
        return f"{self.helper('_j_ddiv')}({left}, {self.expr(right)})"

    def shift(self, op: str, left: str, right: IRExpression, t: str) -> str:
        mask = 31 if t == "i32" else 63
        if right.kind == "literal":
            distance = str(int(right.raw) & mask)
        else:
            distance = None
        if op == "<<":
            name = "_j_ishl" if t == "i32" else "_j_lshl"
            return f"{self.helper(name)}({left}, {distance if distance is not None else self.expr(right)})"
        if op == ">>":
            if distance is not None:
                return f"{left} >> {distance}"
            return f"{left} >> ({self.expr(right, _BAND)} & {mask})"
        name = "_j_iushr" if t == "i32" else "_j_lushr"
        return f"{self.helper(name)}({left}, {distance if distance is not None else self.expr(right)})"

    def array(self, e: IRExpression) -> str:
        t = e.value_type
        assert t is not None
        elem = t.type_args[0]
        if e.operator == "init":
            return f"[{', '.join(self.expr(o) for o in e.operands)}]"
        if e.operator == "new":
            sizes = list(e.operands)
            inner = elem
            for _ in sizes[1:]:
                inner = inner.type_args[0] if inner.type_args else inner
            default = self.default(inner)
            if len(sizes) == 1 and sizes[0].kind == "literal" and int(sizes[0].raw) >= 0:
                return f"[{default}] * {sizes[0].raw}" if sizes[0].raw != "0" else "[]"
            return f"{self.helper('_j_new_array')}([{self.args(sizes)}], {default})"
        self.refuse("Tableau non traduit en Python.", e)
        return "[]"

    # -- calls --------------------------------------------------------------------------------
    def call(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator
        args = list(e.operands)
        if op == "static":
            owner, _, name = (e.callee or "").partition("#")
            return f"{self.class_name(owner)}.{python_member_name(name)}({self.args(args)})", _ATOM
        if op == "method":
            receiver, *rest = args
            if e.raw == "implicit":
                return f"self.{python_member_name(e.callee or '')}({self.args(rest)})", _ATOM
            return f"{self.receiver(receiver)}.{python_member_name(e.callee or '')}({self.args(rest)})", _ATOM
        if op == "new":
            return f"{self.class_name(e.callee or '')}({self.args(args)})", _ATOM
        if op == "concat":
            return self.concat(args), _ATOM
        if op == "when":
            return self.when(e), _TERNARY
        if op == "throw":
            return f"{self.helper('_j_throw')}({self.expr(args[0])})", _ATOM
        if op == "api":
            return self.api(e)
        self.refuse(f"Appel « {op} » non traduit en Python.", e)
        return "None", _ATOM

    def text(self, e: IRExpression, parent: int = 0) -> str:
        """String.valueOf(e): the text Java writes for the value, from its type."""
        code, level = self.text_code(e)
        return f"({code})" if level < parent else code

    def text_code(self, e: IRExpression) -> tuple[str, int]:
        t = e.value_type
        name = t.name if t is not None else ""
        if name == "string":
            if t is not None and t.nullable:
                return f"{self.helper('_j_nstr')}({self.expr(e)})", _ATOM
            return self.code(e)
        if name == "char":
            return self.code(e)
        if name in _INTEGRAL:
            return f"str({self.expr(e)})", _ATOM
        if name == "f64":
            return f"{self.helper('_j_dstr')}({self.expr(e)})", _ATOM
        if name == "f32":
            return f"{self.helper('_j_fstr')}({self.expr(e)})", _ATOM
        if name == "bool":
            return f"{self.helper('_j_bool')}({self.expr(e)})", _ATOM
        if name == "java.list":
            return f"{self.helper('_j_str')}({self.expr(e)})", _ATOM
        if name == "java.StringBuilder" or _fqcn(t):
            return f"{self.receiver(e)}.toString()", _ATOM
        self.refuse(f"Valeur de type {name} écrite comme texte : non prise en charge.", e)
        return "str(None)", _ATOM

    def concat(self, parts: list[IRExpression]) -> str:
        """A + chain with a String: an f-string when every piece fits in one, else a sum of strings."""
        pieces: list[tuple[str, str]] = []  # ("text", literal) or ("code", expression)
        for part in parts:
            if part.kind == "literal" and part.literal_type in ("string", "char"):
                pieces.append(("text", part.raw))
            elif _type(part) in _INTEGRAL and not (part.value_type and part.value_type.nullable):
                pieces.append(("code", self.expr(part)))
            else:
                pieces.append(("code", self.text(part)))
        codes = [c for k, c in pieces if k == "code"]
        if codes and all(not any(ch in c for ch in "\"'\\{}#") and "\n" not in c for c in codes):
            body = []
            for kind, value in pieces:
                if kind == "text":
                    units = python_string(value)[1:-1]
                    body.append(units.replace("{", "{{").replace("}", "}}"))
                else:
                    body.append("{" + value + "}")
            return 'f"' + "".join(body) + '"'
        out = []
        for (kind, value), part in zip(pieces, parts):
            if kind == "text":
                out.append(python_string(value))
            elif _type(part) in _INTEGRAL and not (part.value_type and part.value_type.nullable):
                out.append(f"str({value})")
            else:
                out.append(f"({value})" if " if " in value or " or " in value or " and " in value else value)
        return " + ".join(out) if len(out) > 1 else f"str({out[0]})" if out else '""'

    def when(self, e: IRExpression) -> str:
        """A switch expression: a chain of conditional expressions on the subject, evaluated once."""
        subject, *branches = e.operands
        code = self.expr(subject, _COMPARE + 1)
        first_test = code
        if not _simple(subject):
            temp = self.temp()
            first_test = f"({temp} := {self.expr(subject)})"
            code = temp
        default = None
        tests: list[tuple[str, str]] = []
        for branch in branches:
            holder, value = branch.operands
            if branch.operator == "default":
                default = self.expr(value, _TERNARY)
                continue
            labels = [self.expr(label, _COMPARE + 1) for label in holder.operands]
            subject_code = first_test if not tests else code
            test = " or ".join(f"{subject_code if i == 0 else code} == {label}" for i, label in enumerate(labels))
            tests.append((test, self.expr(value, _TERNARY + 1)))
        if default is None:
            default = f"{self.helper('_j_throw')}({self.helper('IllegalStateException')}())"
        text = default
        for test, chosen in reversed(tests):
            text = f"{chosen} if {_group(test, _TERNARY + 1)} else {text}"
        return text

    def api(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        args = list(e.operands)
        group, _, name = callee.partition(".")
        x = self.expr
        r = self.receiver
        h = self.helper
        if group == "print":
            err = name.startswith("e")
            base = name[1:] if err else name
            tail = ", err=True" if err else ""
            if base == "flush":
                return f"sys.{'stderr' if err else 'stdout'}.flush()", self._std("sys")
            if base == "printf":
                return f"{h('_j_print')}({self.format(args, e)}, end=\"\"{tail})", _ATOM
            text = self.text(args[0]) if args else '""'
            end = "" if base == "print" else None
            return f"{h('_j_print')}({text}{', end=\"\"' if end == '' else ''}{tail})", _ATOM
        if group == "string":
            return self.string_api(name, args, e)
        if group == "value":
            if name == "toString":
                return self.text_code(args[0])
            if name == "compare":
                if _type(args[0]) in _FLOATING:
                    return f"{h('_j_dcompare')}({self.args(args)})", _ATOM
                if _type(args[0]) == "bool":
                    return f"({x(args[0], _ADD)} - {x(args[1], _ADD)})", _ATOM
                if _type(args[0]) == "char":
                    return f"ord({x(args[0])}) - ord({x(args[1])})", _ADD
                return f"{h('_j_signum')}({x(args[0], _ADD)} - {x(args[1], _ADD + 1)})", _ATOM
            if name == "equals":
                return self.equals(args[0], args[1], e)
        if group == "char":
            c = x(args[0])
            names = {"isLetter": "_j_is_letter", "isDigit": "_j_is_digit", "isLetterOrDigit": "_j_is_letter_or_digit",
                     "isUpperCase": "_j_is_upper", "isLowerCase": "_j_is_lower", "isWhitespace": "_j_is_whitespace",
                     "isSpaceChar": "_j_is_space_char", "toUpperCase": "_j_upper_char", "toLowerCase": "_j_lower_char",
                     "getNumericValue": "_j_numeric_value"}
            if name in names:
                return f"{h(names[name])}({c})", _ATOM
        if group == "parse":
            if name in ("int", "long"):
                bits = 32 if name == "int" else 64
                given = f", {x(args[1])}" if len(args) > 1 else ""
                extra = f", bits={bits}" if bits != 32 else ""
                return f"{h('_j_parse_int')}({x(args[0])}{given}{extra})", _ATOM
            if name == "double":
                return f"{h('_j_parse_double')}({x(args[0])})", _ATOM
            if name == "boolean":
                return f"{h('_j_parse_bool')}({x(args[0])})", _ATOM
        if group in ("integer", "long"):
            bits = 32 if group == "integer" else 64
            if name in ("toBinaryString", "toHexString", "toOctalString"):
                numeral = {"toBinaryString": 2, "toHexString": 16, "toOctalString": 8}[name]
                return f"{h('_j_radix')}({x(args[0])}, {bits}, {numeral})", _ATOM
            if name == "signum":
                return f"{h('_j_signum')}({x(args[0])})", _ATOM
            if name == "bitCount":
                return f"{h('_j_bit_count')}({x(args[0])}, {bits})", _ATOM
        if group == "double":
            self.std.add("math")
            word = {"isNaN": "isnan", "isInfinite": "isinf", "isFinite": "isfinite"}[name]
            return f"math.{word}({x(args[0])})", _ATOM
        if group == "math":
            return self.math(name, args, e)
        if group == "system" and name == "exit":
            return f"{h('_j_exit')}({x(args[0])})", _ATOM
        if group == "sb":
            return self.builder_api(name, args, e)
        if group == "list":
            return self.list_api(name, args, e)
        if group == "array":
            return self.array_api(name, args, e)
        if group == "exc" and name == "getMessage":
            return f"{r(args[0])}.getMessage()", _ATOM
        self.refuse(f"Opération « {callee} » non traduite en Python.", e)
        return "None", _ATOM

    def _std(self, module: str) -> int:
        self.std.add(module)
        return _ATOM

    def equals(self, a: IRExpression, b: IRExpression, e: IRExpression) -> tuple[str, int]:
        t = a.value_type
        name = t.name if t is not None else ""
        if name == "java.list":
            doubles = t is not None and t.type_args and t.type_args[0].name in _FLOATING
            return f"{self.helper('_j_list_equals')}({self.expr(a)}, {self.expr(b)}{', True' if doubles else ''})", _ATOM
        if name in ("string", "char", "bool") or name in _INTEGRAL:
            return f"{self.expr(a, _COMPARE + 1)} == {self.expr(b, _COMPARE + 1)}", _COMPARE
        if name in _FLOATING:  # Double.equals: NaN equals NaN, 0.0 is not -0.0
            return f"{self.helper('_j_dkey')}({self.expr(a)}) == {self.helper('_j_dkey')}({self.expr(b)})", _COMPARE
        return f"{self.expr(a, _COMPARE + 1)} is {self.expr(b, _COMPARE + 1)}", _COMPARE

    def string_api(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        x, r, h = self.expr, self.receiver, self.helper
        if name == "format":
            return self.format(args, e), _ATOM
        if name == "fromChars":
            return f'"".join({x(args[0])})', _ATOM
        if name == "join":
            return f"{r(args[0])}.join({x(args[1])})", _ATOM
        s, *rest = args
        if name == "length":
            return f"len({x(s)})", _ATOM
        if name == "charAt":
            return f"{h('_j_char_at')}({x(s)}, {x(rest[0])})", _ATOM
        if name == "substring":
            return f"{h('_j_substring')}({x(s)}, {self.args(rest)})", _ATOM
        if name == "indexOf":
            if len(rest) == 2:
                return f"{h('_j_index_of')}({x(s)}, {self.args(rest)})", _ATOM
            return f"{r(s)}.find({x(rest[0])})", _ATOM
        if name == "lastIndexOf":
            if len(rest) == 2:
                return f"{h('_j_last_index_of')}({x(s)}, {self.args(rest)})", _ATOM
            return f"{r(s)}.rfind({x(rest[0])})", _ATOM
        if name == "contains":
            return f"{x(rest[0], _COMPARE + 1)} in {x(s, _COMPARE + 1)}", _COMPARE
        if name == "startsWith":
            return f"{r(s)}.startswith({x(rest[0])})", _ATOM
        if name == "endsWith":
            return f"{r(s)}.endswith({x(rest[0])})", _ATOM
        if name == "equals":
            return f"{x(s, _COMPARE + 1)} == {x(rest[0], _COMPARE + 1)}", _COMPARE
        if name == "equalsIgnoreCase":
            return f"{h('_j_equals_ignore_case')}({x(s)}, {x(rest[0])})", _ATOM
        if name == "compareTo":
            return f"{h('_j_compare')}({x(s)}, {x(rest[0])})", _ATOM
        if name == "compareToIgnoreCase":
            return f"{h('_j_compare_ignore_case')}({x(s)}, {x(rest[0])})", _ATOM
        if name == "isEmpty":
            return f"len({x(s)}) == 0", _COMPARE
        if name == "toUpperCase":
            return f"{r(s)}.upper()", _ATOM
        if name == "toLowerCase":
            return f"{r(s)}.lower()", _ATOM
        if name == "trim":
            return f"{h('_j_trim')}({x(s)})", _ATOM
        if name == "toCharArray":
            return f"list({x(s)})", _ATOM
        if name == "hashCode":
            return f"{h('_j_hash')}({x(s)})", _ATOM
        if name == "replace":
            return f"{r(s)}.replace({self.args(rest)})", _ATOM
        if name == "split":
            pattern = rest[0]
            if pattern.kind != "literal" or not _python_regex_ok(pattern.raw):
                self.refuse("String.split : le motif doit être une chaîne constante, une expression régulière que Python lit "
                            "comme Java (sans \\p{...}, sans quantificateur possessif, sans groupe nommé).", e, code="API_UNSUPPORTED")
            return f"{h('_j_split')}({x(s)}, {x(pattern)})", _ATOM
        if name == "repeat":
            return f"{r(s)} * {x(rest[0], _MUL + 1)}", _MUL
        self.refuse(f"String.{name} non traduit en Python.", e)
        return "None", _ATOM

    def format(self, args: list[IRExpression], e: IRExpression) -> str:
        """String.format and printf: the format is a constant whose conversions match the types of the arguments
        (otherwise Java throws at run time, and the translation is refused)."""
        import re

        fmt, *values = args
        if fmt.kind != "literal":
            self.refuse("String.format et printf : le format doit être une chaîne constante.", e, code="API_UNSUPPORTED")
            return '""'
        converted: list[str] = []
        index = 0
        position = 0
        for match in re.finditer(r"%([-#+ 0,(]*)(\d+)?(?:\.(\d+))?([a-zA-Z%])", fmt.raw):
            if "%" in fmt.raw[position:match.start()]:
                self.refuse(f"Format « {fmt.raw} » : spécification non prise en charge.", e, code="API_UNSUPPORTED")
                return '""'
            position = match.end()
            flags, width, precision, conversion = match.groups()
            if conversion in ("n", "%"):
                continue
            if conversion not in "dxXofecCbBsS" or "$" in flags or "#" in flags and conversion not in "xXo" or \
                    "(" in flags and conversion != "d" or precision is not None and conversion in "dxXocC":
                self.refuse(f"Format « {fmt.raw} » : conversion %{conversion} avec ces options non prise en charge.", e,
                            code="API_UNSUPPORTED")
                return '""'
            if index >= len(values):
                self.refuse(f"Format « {fmt.raw} » : argument manquant (Java lève MissingFormatArgumentException).", e,
                            code="API_UNSUPPORTED")
                return '""'
            value = values[index]
            index += 1
            t = _type(value)
            if conversion in "sS":
                converted.append(self.text(value))
                continue
            if t not in _FORMAT_TYPES[conversion]:
                self.refuse(f"Format « {fmt.raw} » : %{conversion} reçoit un {t} (Java lève IllegalFormatConversionException).",
                            e, code="API_UNSUPPORTED")
                return '""'
            if conversion in "xXo":
                bits = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}[t]
                converted.append(f"{self.expr(value, _BAND + 1)} & 0x{(1 << bits) - 1:X}")
            else:
                converted.append(self.expr(value))
        if "%" in fmt.raw[position:]:
            self.refuse(f"Format « {fmt.raw} » : spécification non prise en charge.", e, code="API_UNSUPPORTED")
            return '""'
        return f"{self.helper('_j_format')}({', '.join([python_string(fmt.raw), *converted])})"

    def math(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        x, h = self.expr, self.helper
        t = _type(e)
        if name in _MATH_SAME:
            self.std.add("math")
            if name in ("cbrt", "tanh", "atan", "atan2", "hypot", "toRadians", "toDegrees"):
                return f"math.{_MATH_SAME[name]}({self.args(args)})", _ATOM
            return f"{h('_j_math_call')}(math.{_MATH_SAME[name]}, {self.args(args)})", _ATOM
        if name in _MATH_GUARDED:
            self.std.add("math")
            return f"{h('_j_math_call')}(math.{_MATH_GUARDED[name]}, {self.args(args)})", _ATOM
        simple = {"sqrt": "_j_sqrt", "log": "_j_log", "log10": "_j_log10", "pow": "_j_pow", "floor": "_j_floor", "ceil": "_j_ceil",
                  "rint": "_j_rint", "signum": "_j_dsignum"}
        if name in simple:
            return f"{h(simple[name])}({self.args(args)})", _ATOM
        if name == "abs":
            if t in ("i32", "i64"):
                return f"{h(_WRAP[t])}(abs({x(args[0])}))", _ATOM
            if t == "f32":
                return f"abs({x(args[0])})", _ATOM
            return f"abs({x(args[0])})", _ATOM
        if name in ("max", "min"):
            if t in _FLOATING:
                return f"{h('_j_dmax' if name == 'max' else '_j_dmin')}({self.args(args)})", _ATOM
            return f"{name}({self.args(args)})", _ATOM
        if name == "round":
            bits = 32 if _type(args[0]) == "f32" else 64
            return f"{h('_j_round')}({x(args[0])}, {bits})", _ATOM
        bits = 64 if t == "i64" else 32
        if name in ("addExact", "subtractExact", "multiplyExact"):
            symbol = {"addExact": "+", "subtractExact": "-", "multiplyExact": "*"}[name]
            level = _ADD if symbol in "+-" else _MUL
            return f"{h('_j_exact')}({x(args[0], level)} {symbol} {x(args[1], level + 1)}, {bits})", _ATOM
        if name in ("incrementExact", "decrementExact", "negateExact"):
            text = {"incrementExact": f"{x(args[0], _ADD)} + 1", "decrementExact": f"{x(args[0], _ADD)} - 1",
                    "negateExact": f"-{x(args[0], _UNARY)}"}[name]
            return f"{h('_j_exact')}({text}, {bits})", _ATOM
        if name == "absExact":
            return f"{h('_j_abs_exact')}({x(args[0])}, {bits})", _ATOM
        if name == "toIntExact":
            return f"{h('_j_exact')}({x(args[0])}, 32)", _ATOM
        if name == "floorDiv":
            return f"{h('_j_floor_div')}({self.args(args)})", _ATOM
        if name == "floorMod":
            return f"{h('_j_floor_mod')}({self.args(args)})", _ATOM
        self.refuse(f"Math.{name} non traduit en Python.", e)
        return "None", _ATOM

    def builder_api(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        x, r, h = self.expr, self.receiver, self.helper
        h("StringBuilder")
        if name == "new":
            if args and _type(args[0]) in _INTEGRAL:  # a capacity: no effect on the content
                return "StringBuilder()", _ATOM
            return f"StringBuilder({self.args(args)})", _ATOM
        sb, *rest = args
        if name == "append":
            return f"{r(sb)}.append({self.text(rest[0])})", _ATOM
        if name == "insert":
            return f"{r(sb)}.insert({x(rest[0])}, {self.text(rest[1])})", _ATOM
        if name in ("reverse", "length", "charAt", "setCharAt", "deleteCharAt", "setLength", "indexOf"):
            return f"{r(sb)}.{name}({self.args(rest)})", _ATOM
        self.refuse(f"StringBuilder.{name} non traduit en Python.", e)
        return "None", _ATOM

    def list_api(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        x, r, h = self.expr, self.receiver, self.helper
        if name == "new":
            if args and _type(args[0]) == "java.list":
                return f"list({x(args[0])})", _ATOM
            return "[]", _ATOM  # new ArrayList<>(capacity): the capacity changes nothing visible
        if name == "of":
            return f"({self.args(args)}{',' if len(args) == 1 else ''})", _ATOM
        if name == "asList":
            return f"{h('_j_as_list')}({self.args(args)})", _ATOM
        lst, *rest = args
        known = _is_known_list(lst, self.known_lists)
        elem = e.operands[0].value_type.type_args[0] if e.operands[0].value_type and e.operands[0].value_type.type_args else None
        doubles = elem is not None and elem.name in _FLOATING
        if name == "size":
            return f"len({x(lst)})", _ATOM
        if name == "isEmpty":
            return f"len({x(lst)}) == 0", _COMPARE
        if name == "get":
            return f"{h('_j_get')}({x(lst)}, {x(rest[0])})", _ATOM
        if name == "contains":
            return f"{x(rest[0], _COMPARE + 1)} in {x(lst, _COMPARE + 1)}", _COMPARE
        if name == "indexOf":
            return f"{h('_j_list_index_of')}({x(lst)}, {x(rest[0])})", _ATOM
        if name == "lastIndexOf":
            return f"{h('_j_list_last_index_of')}({x(lst)}, {x(rest[0])})", _ATOM
        if name == "clear":
            return (f"{r(lst)}.clear()" if known else f"{h('_j_clear')}({x(lst)})"), _ATOM
        helpers = {"add": "_j_add", "addAt": "_j_add_at", "set": "_j_set", "removeAt": "_j_remove_at", "remove": "_j_remove",
                   "addAll": "_j_add_all"}
        if name in helpers:
            return f"{h(helpers[name])}({self.args(args)})", _ATOM
        if name in ("sort", "max", "min"):
            word = {"sort": "_j_list_sort", "max": "_j_list_max", "min": "_j_list_min"}[name]
            return f"{h(word)}({x(lst)}{', True' if doubles else ''})", _ATOM
        if name == "reverse":
            return f"{h('_j_list_reverse')}({x(lst)})", _ATOM
        self.refuse(f"List.{name} non traduit en Python.", e)
        return "None", _ATOM

    def array_api(self, name: str, args: list[IRExpression], e: IRExpression) -> tuple[str, int]:
        x, r, h = self.expr, self.receiver, self.helper
        arr, *rest = args
        t = arr.value_type
        elem = t.type_args[0] if t is not None and t.type_args else None
        kind = elem.name if elem is not None else ""
        if name == "toString":
            shown = {"f64": "double", "f32": "float"}.get(kind, "other")
            return f'{h("_j_array_str")}({x(arr)}, "{shown}")', _ATOM
        if name == "sort":
            return f"{h('_j_sort')}({x(arr)}{', True' if kind in _FLOATING else ''})", _ATOM
        if name == "fill":
            return f"{h('_j_fill')}({x(arr)}, {x(rest[0])})", _ATOM
        if name == "copyOf":
            return f"{h('_j_copy_of')}({x(arr)}, {x(rest[0])}, {self.default(elem)})", _ATOM
        if name == "copyOfRange":
            label = {"bool": "boolean", "i8": "byte", "i16": "short", "i32": "int", "i64": "long", "char": "char", "f32": "float",
                     "f64": "double"}.get(kind, "object array")
            return f'{h("_j_copy_of_range")}({x(arr)}, {x(rest[0])}, {x(rest[1])}, {self.default(elem)}, "{label}")', _ATOM
        if name == "equals":
            shown = "array" if kind == "array" else "double" if kind in _FLOATING else "other"
            return f'{h("_j_array_equals")}({x(arr)}, {x(rest[0])}, "{shown}")', _ATOM
        if name == "clone":
            return f"{r(arr)}.copy()", _ATOM
        self.refuse(f"Arrays.{name} non traduit en Python.", e)
        return "None", _ATOM


# -- helpers on the IR ------------------------------------------------------------------------------
def _runtime_path(name: str = _RUNTIME_NAME):
    from pathlib import Path

    return Path(__file__).with_name(name)


def _literal(e: IRExpression) -> bool:
    """A value that can be written in a class body: a literal, a negative literal, a constant of the library."""
    if e.kind == "literal":
        return True
    if e.kind == "unary" and e.operator in ("-", "cast") and e.operands[0].kind == "literal":
        return True
    return e.kind == "member" and e.operator == "const"


def _simple(e: IRExpression) -> bool:
    return e.kind in ("identifier", "literal") or e.kind == "member" and e.operator in ("field", "static", "const") and \
        (e.literal_type == "implicit" or not e.operands or e.operands[0].kind == "identifier")


def _pure(e: IRExpression) -> bool:
    """An expression without side effect: evaluating it twice gives the same value (it may throw the first time)."""
    if e.kind in ("identifier", "literal"):
        return True
    if e.kind == "member":
        return all(_pure(o) for o in e.operands)
    if e.kind in ("binary", "index", "conditional"):
        return all(_pure(o) for o in e.operands)
    if e.kind == "unary":
        return e.operator not in ("post++", "post--", "pre++", "pre--") and all(_pure(o) for o in e.operands)
    if e.kind == "call" and e.operator == "api" and (e.callee or "").startswith(("string.", "math.", "value.", "char.")):
        return all(_pure(o) for o in e.operands)
    return False


def _number(e: IRExpression) -> float | None:
    if e.kind == "literal" and e.literal_type in ("int", "long", "float", "double"):
        return float(e.raw)
    if e.kind == "unary" and e.operator == "cast" and _type(e) in _FLOATING and e.operands[0].kind == "literal" and \
            e.operands[0].literal_type in ("int", "long"):  # an integer written as a double or a float: its value is kept
        return float(e.operands[0].raw)
    return None


def _group(text: str, level: int, right_side: bool = False) -> str:
    """Parentheses around a piece of `ring` output when its top operator binds less tightly than `level`."""
    depth = 0
    lowest = _ATOM
    i = 0
    while i < len(text):
        c = text[i]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif depth == 0 and c == " " and i + 1 < len(text):
            token = text[i + 1:].split(" ", 1)[0]
            found = {"+": _ADD, "-": _ADD, "*": _MUL, "&": _BAND, "|": _BOR, "^": _BXOR, "<<": _SHIFT, ">>": _SHIFT}.get(token)
            if found is not None:
                lowest = min(lowest, found)
        i += 1
    if lowest < level or right_side and lowest == level:
        return f"({text})"
    return text


def _wrap_unary(text: str) -> str:
    return text if _group(text, _UNARY) == text and not text.startswith("-") else f"({text})"


def _plus(code: str, delta: int) -> str:
    if code.lstrip("-").isdigit():
        return str(int(code) + delta)
    return f"{code} {'+' if delta > 0 else '-'} {abs(delta)}"


def _char_pair(left: IRExpression, right: IRExpression) -> tuple[IRExpression | None, IRExpression | None]:
    """Two operands that are chars promoted to int: the chars themselves."""

    def char_of(e: IRExpression) -> IRExpression | None:
        if e.kind == "unary" and e.operator == "cast" and _type(e.operands[0]) == "char":
            return e.operands[0]
        return None

    a, b = char_of(left), char_of(right)
    return (a, b) if a is not None and b is not None else (None, None)


def _python_regex_ok(pattern: str) -> bool:
    """A regular expression that Python's re reads as Java's java.util.regex does (the common subset)."""
    import re

    if any(token in pattern for token in ("\\p", "\\P", "\\h", "\\H", "\\R", "\\X", "\\Q", "\\E", "\\G", "\\Z", "(?<", "*+", "++", "?+", "}+", "[[", "&&")):
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


def _flatten(statements: tuple[IRStatement, ...] | list[IRStatement]) -> list[IRStatement]:
    items = list(statements)
    if len(items) == 1 and items[0].kind == "condition" and items[0].operator == "block" and items[0].condition_stmt:
        return list(items[0].condition_stmt.consequent)
    return items


def _walk_statements(statements, visit) -> None:
    for s in statements:
        visit(s)
        for child in _children(s):
            _walk_statements(child, visit)


def _children(s: IRStatement) -> list[tuple[IRStatement, ...]]:
    out: list[tuple[IRStatement, ...]] = []
    if s.condition_stmt is not None:
        out += [s.condition_stmt.consequent, s.condition_stmt.alternate]
    if s.loop_stmt is not None:
        out.append(s.loop_stmt.body)
        if s.loop_stmt.init_stmt is not None:
            out.append((s.loop_stmt.init_stmt,))
    if s.exception_stmt is not None:
        out += [s.exception_stmt.try_body, s.exception_stmt.catch_body, s.exception_stmt.finally_body]
    return out


def _jumps(statements, depth: int, found: list[tuple[str, int]]) -> None:
    """Labelled break and continue under `statements`, with the number of loops between them and `statements`."""
    for s in statements:
        if s.kind in ("break", "continue") and s.text:
            found.append((s.text, depth))
        inner = depth + 1 if s.kind == "loop" else depth
        for child in _children(s):
            _jumps(child, inner, found)


def _jumped_from_inner(loop, label: str) -> bool:
    found: list[tuple[str, int]] = []
    _jumps(loop.body, 0, found)
    return any(name == label and depth > 0 for name, depth in found)


def _labels_jumped(s: IRStatement) -> list[str]:
    """The labels that a labelled jump inside the loop `s` targets outside it."""
    assert s.loop_stmt is not None
    found: list[tuple[str, int]] = []
    _jumps(s.loop_stmt.body, 0, found)
    return list(dict.fromkeys(name for name, _ in found if name != s.text))


def _array_lists(body: list[IRStatement]) -> set[str]:
    """Locals declared with `new ArrayList` and never assigned again: certainly ArrayLists."""
    declared: dict[str, bool] = {}
    assigned: set[str] = set()

    def visit(s: IRStatement) -> None:
        if s.kind == "declaration" and s.variable_decl is not None:
            v = s.variable_decl
            init = v.initializer
            fresh = init is not None and init.kind == "call" and init.operator == "api" and init.callee == "list.new"
            declared[v.name] = fresh and v.name not in declared
        if s.kind == "assignment" and s.target is not None and s.target.kind == "identifier":
            assigned.add(s.target.raw)

    _walk_statements(body, visit)
    return {name for name, fresh in declared.items() if fresh and name not in assigned}


def _is_known_list(e: IRExpression, known: set[str]) -> bool:
    return e.kind == "identifier" and e.raw in known


def _calls_itself(m: IRMethod | IRFunction, owner: str) -> bool:
    """A method that calls itself (directly): Python's recursion limit may then differ from Java's stack."""
    found = False

    def expressions(value: object) -> None:
        nonlocal found
        if found:
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                expressions(item)
            return
        if isinstance(value, IRExpression):
            if value.kind == "call" and value.operator in ("static", "method"):
                name = (value.callee or "").partition("#")[2] if value.operator == "static" else value.callee
                count = len(value.operands) - (1 if value.operator == "method" else 0)
                if name == m.name and count == len(m.parameters):  # the same overload (Java chooses by arity here)
                    found = True
                    return
        if hasattr(value, "__dataclass_fields__"):
            for field_name in value.__dataclass_fields__:  # type: ignore[attr-defined]
                if field_name not in ("location", "provenance", "value_type", "type_ref"):
                    expressions(getattr(value, field_name))

    expressions(list(m.body))
    return found
