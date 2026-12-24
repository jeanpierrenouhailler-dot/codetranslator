"""Structured IR (from Java) -> Kotlin 2 for the JVM.

The Java front end (languages/java/source/lower.py) has made every implicit rule of Java explicit:
this generator prints that IR with the Kotlin forms that keep its meaning on the same JVM.

- A class whose members are all static becomes an `object`; its methods are `@JvmStatic`, so that
  they stay static methods of a class of the same name. Static members of a class with instance
  members go into its `companion object`.
- Java's implicit conversions are explicit calls in Kotlin (`toLong()`, `code`, `toChar()`); a
  widening cast is left out where a Kotlin operator gives the same type (Int + Long is a Long).
- `==` on references compares identities in Java: `===` in Kotlin. `equals` is `==`.
- A `for` loop with a counter and a bound that its body does not change is a range
  (`until`, `..`, `downTo`, `step`); any other `for` is a `while` whose update also runs before
  each `continue`.
- `switch` is `when`; strings concatenated with + are a string template.
- Library calls keep Java's behaviour: a Kotlin function is used only where it is the Java one
  (kotlin.math.sqrt is Math.sqrt); elsewhere the Java call is kept (Character.isWhitespace,
  Pattern.split for String.split, Collections.max, Math.round).
"""

from __future__ import annotations

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRClass, IRExpression, IRFunction, IRMethod, IRModule, IRStatement, IRType, IRVariable

from .naming import kotlin_name

INDENT = "    "
_PRIMS = {"bool": "Boolean", "i8": "Byte", "i16": "Short", "i32": "Int", "i64": "Long", "char": "Char", "f32": "Float",
          "f64": "Double", "string": "String"}
_ARRAYS = {"bool": "BooleanArray", "i8": "ByteArray", "i16": "ShortArray", "i32": "IntArray", "i64": "LongArray",
           "char": "CharArray", "f32": "FloatArray", "f64": "DoubleArray"}
_ARRAY_OF = {"bool": "booleanArrayOf", "i8": "byteArrayOf", "i16": "shortArrayOf", "i32": "intArrayOf", "i64": "longArrayOf",
             "char": "charArrayOf", "f32": "floatArrayOf", "f64": "doubleArrayOf"}
_TO = {"i8": "toByte", "i16": "toShort", "i32": "toInt", "i64": "toLong", "f32": "toFloat", "f64": "toDouble"}
_NUMERIC = {"i8", "i16", "i32", "i64", "f32", "f64"}
_WIDENING = {"i8": {"i16", "i32", "i64", "f32", "f64"}, "i16": {"i32", "i64", "f32", "f64"}, "i32": {"i64", "f32", "f64"},
             "i64": {"f32", "f64"}, "f32": {"f64"}, "f64": set()}
# Binding power of the Kotlin operators; a higher number binds tighter.
_POSTFIX, _PREFIX, _MUL, _ADD, _RANGE, _INFIX, _COMPARE, _EQUAL, _AND, _OR, _LOWEST = 15, 14, 13, 12, 11, 10, 7, 6, 5, 4, 0
_BINARY = {
    "*": ("*", _MUL), "/": ("/", _MUL), "%": ("%", _MUL), "+": ("+", _ADD), "-": ("-", _ADD),
    "<<": ("shl", _INFIX), ">>": ("shr", _INFIX), ">>>": ("ushr", _INFIX), "&": ("and", _INFIX), "|": ("or", _INFIX),
    "^": ("xor", _INFIX), "<": ("<", _COMPARE), ">": (">", _COMPARE), "<=": ("<=", _COMPARE), ">=": (">=", _COMPARE),
    "==": ("==", _EQUAL), "!=": ("!=", _EQUAL), "===": ("===", _EQUAL), "!==": ("!==", _EQUAL), "&&": ("&&", _AND),
    "||": ("||", _OR),
}
_CONSTANTS = {"Integer": "Int", "Long": "Long", "Short": "Short", "Byte": "Byte", "Character": "Char", "Double": "Double",
              "Float": "Float"}
# Math functions of Java whose kotlin.math function is the same call (kotlin.math.sqrt is Math.sqrt on the JVM).
_KOTLIN_MATH = {"sqrt": "sqrt", "cbrt": "cbrt", "exp": "exp", "log": "ln", "log10": "log10", "sin": "sin", "cos": "cos",
                "tan": "tan", "asin": "asin", "acos": "acos", "atan": "atan", "sinh": "sinh", "cosh": "cosh", "tanh": "tanh",
                "floor": "floor", "ceil": "ceil", "expm1": "expm1", "log1p": "ln1p", "atan2": "atan2", "hypot": "hypot",
                "signum": "sign", "abs": "abs"}
_JAVA_MATH = {"rint", "toRadians", "toDegrees", "round", "addExact", "subtractExact", "multiplyExact", "floorDiv", "floorMod",
              "negateExact", "incrementExact", "decrementExact", "absExact", "toIntExact"}
_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r", "\b": "\\b", "$": "\\$"}


def kotlin_type(t: IRType | None) -> str:
    if t is None:
        return "Unit"
    name = t.name
    if name in _PRIMS:
        return _PRIMS[name] + ("?" if t.nullable else "")
    if name == "java.StringBuilder":
        return "StringBuilder"
    if name == "array":
        inner = t.type_args[0]
        if inner.name in _ARRAYS:
            return _ARRAYS[inner.name]
        return f"Array<{kotlin_type(inner)}>"
    if name == "java.list":
        return f"MutableList<{kotlin_type(t.type_args[0])}>"
    return name


def _fqcn(t: IRType | None) -> str | None:
    return t.id.removeprefix("type:class:") if t is not None and t.id.startswith("type:class:") else None


def _type_name(e: IRExpression) -> str:
    return e.value_type.name if e.value_type is not None else ""


def _char(c: str) -> str:
    if c == "'":
        return "'\\''"
    if c in _ESCAPES and c not in ('"', "$"):
        return f"'{_ESCAPES[c]}'"
    if ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0x2028, 0x2029, 0xFEFF):
        return f"'\\u{ord(c):04X}'"
    return f"'{c}'"


def _string_body(text: str) -> str:
    out = []
    for c in text:
        if c in _ESCAPES:
            out.append(_ESCAPES[c])
        elif ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or 0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0x2028, 0x2029, 0xFEFF):
            out.append(f"\\u{ord(c):04X}")
        else:
            out.append(c)
    return "".join(out)


class _Loop:
    def __init__(self, label: str | None, update: list[IRStatement] | None) -> None:
        self.label, self.update = label, update


class KotlinGenerator:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.imports: set[str] = set()
        self.package = ""
        self.owner = ""  # qualified name of the class whose code is being written
        self.members: set[str] = set()  # names of the functions of that class (a Kotlin function they would hide)
        self.loops: list[_Loop] = []

    # -- module -----------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.package = module.name.rpartition(".")[0]
        primary = module.name.rsplit(".", 1)[-1]
        blocks: list[str] = []
        own = next((c for c in module.classes if c.name == primary), None)
        self.owner = module.name
        self.members = {f.name for f in module.functions} | ({m.name for m in own.methods} if own else set())
        statics = self.statics(module)
        if own is None and statics:
            blocks.append(self.object(primary, statics))
        for cls in module.classes:
            qualified = f"{self.package}.{cls.name}" if self.package else cls.name
            self.owner = qualified
            self.members = {m.name for m in cls.methods} | ({f.name for f in module.functions} if cls is own else set())
            blocks.append(self.cls(cls, statics if cls is own else []))
        header = [f"// {line}" for c in module.comments for line in c.splitlines() if line.strip()][:20]
        if header:
            header.append("")
        if self.package:
            header += [f"package {self.package}", ""]
        if self.imports:
            header += [f"import {name}" for name in sorted(self.imports)] + [""]
        return "\n".join(header) + ("\n" if header else "") + "\n\n".join(blocks) + "\n", self.diagnostics

    def statics(self, module: IRModule) -> list[str]:
        """The static members of the primary class: constants, variables, then functions."""
        out = []
        for c in module.constants:
            out.append(self.constant(c.name, c.type_ref, c.value, not c.exported))
        for v in module.variables:
            out.append(self.property(v, static=True))
        for f in module.functions:
            out.append(self.function(f))
        return out

    def object(self, name: str, members: list[str]) -> str:
        body = "\n\n".join(_indent(m) for m in members)
        return f"object {kotlin_name(name)} {{\n{body}\n}}"

    def constant(self, name: str, t: IRType | None, value: IRExpression, private: bool) -> str:
        code = self.declared_value(value, t)
        prefix = "private " if private else ""
        typed = f": {kotlin_type(t)}" if _type_name(value) != (t.name if t else "") or (t and t.name in ("i8", "i16")) else ""
        return f"{prefix}const val {kotlin_name(name)}{typed} = {code}"

    def property(self, v: IRVariable, static: bool) -> str:
        private = "private " if not v.exported else ""
        keyword = "var" if v.mutable else "val"
        t = kotlin_type(v.type_ref)
        if v.initializer is None:  # assigned by every constructor
            return f"{private}{keyword} {kotlin_name(v.name)}: {t}"
        if v.scope == "const":
            return self.constant(v.name, v.type_ref, v.initializer, not v.exported)
        field = "@JvmField " if not static and v.exported and self.clashes(v.name) else ""
        return f"{field}{private}{keyword} {kotlin_name(v.name)}: {t} = {self.declared_value(v.initializer, v.type_ref)}"

    def clashes(self, name: str) -> bool:
        """A property `x` has a getter getX (and setX): a Java method of that name would clash with it."""
        cap = name[:1].upper() + name[1:]
        return any(m in self.members for m in (f"get{cap}", f"set{cap}", f"is{cap}"))

    def cls(self, cls: IRClass, statics: list[str]) -> str:
        members: list[str] = []
        companion: list[str] = list(statics)
        for f in cls.fields:
            if f.scope in ("static", "const"):
                companion.append(self.property(f, static=True))
            else:
                members.append(self.property(f, static=False))
        constructors = [m for m in cls.methods if m.name == "<init>"]
        base = cls.base_types[0] if cls.base_types else None
        for m in constructors:
            members.append(self.constructor(m, base is not None))
        for m in cls.methods:
            if m.name == "<init>":
                continue
            (companion if m.is_static else members).append(self.method(m))
        if companion:
            members.append("companion object {\n" + "\n\n".join(_indent(c) for c in companion) + "\n}")
        supertype = ""
        if base is not None:
            supertype = f" : {self.class_ref(base)}" + ("" if constructors else "()")
        # An exception of the project may be extended by another one: Kotlin classes are final unless open.
        keyword = "open class" if base is not None else "class"
        if not members:
            return f"{keyword} {kotlin_name(cls.name)}{supertype}"
        body = "\n\n".join(_indent(m) for m in members)
        return f"{keyword} {kotlin_name(cls.name)}{supertype} {{\n{body}\n}}"

    def class_ref(self, t: IRType) -> str:
        qualified = _fqcn(t)
        if qualified is None:
            return kotlin_type(t)
        package, _, name = qualified.rpartition(".")
        if package in ("java.lang", "java.util"):
            return name
        if package and package != self.package:
            self.imports.add(qualified)
        return kotlin_name(name)

    def type_ref(self, t: IRType | None) -> str:
        """A type in a declaration: a class of another package is imported."""
        if t is not None:
            for inner in (t, *t.type_args, *(a for b in t.type_args for a in b.type_args)):
                if _fqcn(inner):
                    self.class_ref(inner)
        return kotlin_type(t)

    def params(self, params: tuple) -> str:
        return ", ".join(f"{kotlin_name(p.name)}: {self.type_ref(p.type_ref)}" for p in params)

    def function(self, f: IRFunction) -> str:
        visibility = "" if f.exported else "private "
        annotation = "@JvmStatic\n" if f.exported else ""
        returns = f": {self.type_ref(f.return_type)}" if f.return_type is not None else ""
        body = self.body(f.body)
        return f"{annotation}{visibility}fun {kotlin_name(f.name)}({self.params(f.parameters)}){returns} {body}"

    def method(self, m: IRMethod) -> str:
        visibility = "private " if m.visibility == "private" else ""
        if m.is_static:
            visibility = ("@JvmStatic\n" if m.visibility != "private" else "") + visibility
        override = "override " if m.name == "toString" and not m.parameters and not m.is_static else ""
        returns = f": {self.type_ref(m.return_type)}" if m.return_type is not None else ""
        return f"{visibility}{override}fun {kotlin_name(m.name)}({self.params(m.parameters)}){returns} {self.body(m.body)}"

    def constructor(self, m: IRMethod, derived: bool) -> str:
        body = list(m.body)
        head = ""
        if body and body[0].kind == "expression" and body[0].expression is not None and \
                body[0].expression.operator in ("this_call", "super_call"):
            call = body.pop(0).expression
            assert call is not None
            word = "this" if call.operator == "this_call" else "super"
            head = f" : {word}({', '.join(self.expr(a) for a in call.operands)})"
        elif derived:
            head = " : super()"
        visibility = "private " if m.visibility == "private" else ""
        inner = self.body(tuple(body))
        if inner == "{\n}":
            return f"{visibility}constructor({self.params(m.parameters)}){head}"
        return f"{visibility}constructor({self.params(m.parameters)}){head} {inner}"

    # -- statements --------------------------------------------------------------------------
    def body(self, statements: tuple[IRStatement, ...] | list[IRStatement]) -> str:
        lines = self.block(list(statements))
        return "{\n" + "".join(INDENT + line + "\n" for line in lines) + "}"

    def block(self, statements: list[IRStatement]) -> list[str]:
        """Lines of a block. A Java scope that Kotlin would not keep (the init of a for, a bare block) is written in
        `run { }` when one of its names is declared again in the same block."""
        counts: dict[str, int] = {}
        for s in statements:
            for name in _declared(s):
                counts[name] = counts.get(name, 0) + 1
        lines: list[str] = []
        for s in statements:
            leaky = _leaky(s)
            if leaky and any(counts.get(n, 0) > 1 for n in leaky):
                inner = self.statement(s, scoped=True)
                lines.append("run {")
                lines += [INDENT + line for line in _split(inner)]
                lines.append("}")
            else:
                lines += _split(self.statement(s, scoped=False))
        return lines

    def statement(self, s: IRStatement, scoped: bool) -> list[str]:
        kind = s.kind
        if kind == "declaration":
            assert s.variable_decl is not None
            return [self.local(s.variable_decl)]
        if kind == "expression":
            assert s.expression is not None
            return [self.expression_statement(s.expression)]
        if kind == "assignment":
            assert s.target is not None and s.expression is not None
            target = self.expr(s.target)
            if s.operator == "=":
                return [f"{target} = {self.declared_value(s.expression, s.target.value_type)}"]
            value = self.operand(s.expression, _LOWEST, False, s.operator in ("+=", "-=", "*=", "/=", "%="))
            return [f"{target} {s.operator} {value}"]
        if kind == "return":
            returned = s.return_stmt.value if s.return_stmt else None
            return ["return" if returned is None else f"return {self.expr(returned)}"]
        if kind in ("break", "continue"):
            label = f"@{s.text}" if s.text else ""
            lines = []
            if kind == "continue":
                loop = next((item for item in reversed(self.loops) if s.text is None or item.label == s.text), None)
                if loop is not None and loop.update:
                    for update in loop.update:
                        lines += self.statement(update, scoped=False)
            return lines + [f"{kind}{label}"]
        if kind == "condition":
            return self.condition(s, scoped)
        if kind == "loop":
            return self.loop(s)
        if kind == "exception":
            return self.exception(s)
        self.refuse(f"Instruction '{kind}' non traduite en Kotlin.", s)
        return []

    def refuse(self, message: str, s: IRStatement | IRExpression | None) -> None:
        location = s.location if s is not None else None
        self.diagnostics.append(Diagnostic("UNSUPPORTED_CONSTRUCT", message, DiagnosticSeverity.ERROR, "kotlin-generator", location))

    def local(self, v: IRVariable) -> str:
        keyword = "var" if v.mutable else "val"
        name = kotlin_name(v.name)
        if v.initializer is None:
            return f"{keyword} {name}: {self.type_ref(v.type_ref)}"
        value = self.declared_value(v.initializer, v.type_ref)
        if _needs_type(v.initializer, v.type_ref):
            return f"{keyword} {name}: {self.type_ref(v.type_ref)} = {value}"
        return f"{keyword} {name} = {value}"

    def declared_value(self, e: IRExpression, t: IRType | None) -> str:
        """A value stored in a variable of type `t`: a small integer literal needs no conversion there."""
        if t is not None and t.name in ("i8", "i16") and e.kind == "unary" and e.operator == "cast" and \
                e.operands[0].kind == "literal" and e.operands[0].literal_type == "int":
            limit = 2**7 if t.name == "i8" else 2**15
            if -limit <= int(e.operands[0].raw) < limit:
                return e.operands[0].raw
        return self.expr(e)

    def expression_statement(self, e: IRExpression) -> str:
        if e.kind == "call" and e.operator == "api" and e.callee == "list.set":
            lst, index, value = e.operands
            return f"{self.receiver(lst)}[{self.expr(index)}] = {self.expr(value)}"
        return self.expr(e)

    def branch(self, statements: tuple[IRStatement, ...]) -> list[str]:
        return [INDENT + line for line in self.block(_flatten(statements))]

    def condition(self, s: IRStatement, scoped: bool) -> list[str]:
        c = s.condition_stmt
        assert c is not None
        if s.operator == "block":
            if scoped:
                return self.block(list(c.consequent))
            return self.block(_flatten(c.consequent))
        if s.operator == "when":
            lines = [f"when ({self.expr(c.test)}) {{"]
            for case in c.consequent:
                inner = case.condition_stmt
                assert inner is not None
                labels = ", ".join(self.expr(label) for label in inner.test.operands)
                lines += [INDENT + line for line in self.when_branch(labels, inner.consequent)]
            if c.alternate:
                lines += [INDENT + line for line in self.when_branch("else", c.alternate)]
            lines.append("}")
            return lines
        lines = [f"if ({self.expr(c.test)}) {{"]
        lines += self.branch(c.consequent)
        other = c.alternate
        while len(other) == 1 and other[0].kind == "condition" and other[0].operator is None:
            nested = other[0].condition_stmt
            assert nested is not None
            lines.append(f"}} else if ({self.expr(nested.test)}) {{")
            lines += self.branch(nested.consequent)
            other = nested.alternate
        if other:
            lines.append("} else {")
            lines += self.branch(other)
        lines.append("}")
        return lines

    def when_branch(self, labels: str, body: tuple[IRStatement, ...]) -> list[str]:
        inner = self.block(_flatten(body))
        if not inner:
            return [f"{labels} -> {{}}"]
        if len(inner) == 1 and not inner[0].endswith("{"):
            return [f"{labels} -> {inner[0]}"]
        return [f"{labels} -> {{", *(INDENT + line for line in inner), "}"]

    def loop(self, s: IRStatement) -> list[str]:
        loop = s.loop_stmt
        assert loop is not None
        label = f"{s.text}@ " if s.text else ""
        kind = loop.loop_kind
        if kind == "foreach":
            assert loop.iterable is not None
            self.loops.append(_Loop(s.text, None))
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
            return [f"{label}for ({kotlin_name(loop.binding_name or '_')} in {self.iterable(loop.iterable)}) {{", *body, "}"]
        if kind == "while":
            assert loop.condition is not None
            self.loops.append(_Loop(s.text, None))
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
            return [f"{label}while ({self.expr(loop.condition)}) {{", *body, "}"]
        if kind == "do_while":
            assert loop.condition is not None
            self.loops.append(_Loop(s.text, None))
            try:
                body = self.branch(loop.body)
            finally:
                self.loops.pop()
            return [f"{label}do {{", *body, f"}} while ({self.expr(loop.condition)})"]
        # for: init, then a while whose update also runs before each continue that targets it
        lines: list[str] = []
        if loop.init_stmt is not None:
            lines += self.statement(loop.init_stmt, scoped=True)
        update = list(loop.update_stmt.condition_stmt.consequent) if loop.update_stmt and loop.update_stmt.condition_stmt else []
        self.loops.append(_Loop(s.text, update))
        try:
            body = self.branch(loop.body)
        finally:
            self.loops.pop()
        for u in update:
            body += [INDENT + line for line in self.statement(u, scoped=False)]
        test = self.expr(loop.condition) if loop.condition is not None else "true"
        lines += [f"{label}while ({test}) {{", *body, "}"]
        return lines

    def iterable(self, e: IRExpression) -> str:
        if e.kind == "call" and e.operator == "api" and (e.callee or "").startswith("range."):
            start, end, *step = e.operands
            word = {"range.until": " until ", "range.to": "..", "range.downTo": " downTo "}[e.callee or ""]
            level = _RANGE if word == ".." else _INFIX
            text = f"{self.expr(start, level + 1)}{word}{self.expr(end, level + 1, right=True)}"
            if step:
                text += f" step {self.expr(step[0], _INFIX + 1, right=True)}"
            return text
        return self.expr(e)

    def exception(self, s: IRStatement) -> list[str]:
        exc = s.exception_stmt
        assert exc is not None
        if exc.action == "raise":
            assert exc.message_expr is not None
            return [f"throw {self.expr(exc.message_expr)}"]
        lines = ["try {", *self.branch(exc.try_body)]
        for catch in exc.catch_body:
            handler = catch.exception_stmt
            assert handler is not None and handler.error_type is not None
            lines.append(f"}} catch ({kotlin_name(handler.binding_name or 'e')}: {self.class_ref(handler.error_type)}) {{")
            lines += self.branch(handler.catch_body)
        if exc.finally_body:
            lines.append("} finally {")
            lines += self.branch(exc.finally_body)
        lines.append("}")
        return lines

    # -- expressions -------------------------------------------------------------------------
    def expr(self, e: IRExpression, parent: int = _LOWEST, right: bool = False) -> str:
        code, level = self.code(e)
        if level < parent or level == parent and right and level != _POSTFIX:
            return f"({code})"
        return code

    def receiver(self, e: IRExpression) -> str:
        """An expression followed by `.name`: grouped unless it is an atom."""
        code, level = self.code(e)
        if level < _POSTFIX or code.startswith("-"):
            return f"({code})"
        return code

    def code(self, e: IRExpression) -> tuple[str, int]:
        kind = e.kind
        if kind == "literal":
            return self.literal(e)
        if kind == "identifier":
            return ("this" if e.operator == "this" else kotlin_name(e.raw)), _POSTFIX
        if kind == "member":
            return self.member(e), _POSTFIX
        if kind == "index":
            array, index = e.operands
            return f"{self.receiver(array)}[{self.expr(index)}]", _POSTFIX
        if kind == "unary":
            return self.unary(e)
        if kind == "binary":
            return self.binary(e)
        if kind == "conditional":
            test, a, b = e.operands
            return f"if ({self.expr(test)}) {self.expr(a)} else {self.expr(b)}", _LOWEST
        if kind == "array":
            return self.array(e), _POSTFIX
        if kind == "call":
            return self.call(e)
        self.refuse(f"Expression '{kind}' non traduite en Kotlin.", e)
        return "TODO()", _POSTFIX

    def literal(self, e: IRExpression) -> tuple[str, int]:
        kind, raw = e.literal_type, e.raw
        if kind == "bool":
            return raw, _POSTFIX
        if kind == "char":
            return _char(raw), _POSTFIX
        if kind == "string":
            return f'"{_string_body(raw)}"', _POSTFIX
        if kind == "int":
            if raw == str(-2**31):
                return "Int.MIN_VALUE", _POSTFIX
            return raw, _PREFIX if raw.startswith("-") else _POSTFIX
        if kind == "long":
            if raw == str(-2**63):
                return "Long.MIN_VALUE", _POSTFIX
            return raw + "L", _PREFIX if raw.startswith("-") else _POSTFIX
        text = raw + ("f" if kind == "float" else "")
        return text, _PREFIX if text.startswith("-") else _POSTFIX

    def member(self, e: IRExpression) -> str:
        op = e.operator
        if op == "length":
            return f"{self.receiver(e.operands[0])}.size"
        if op == "field":
            if e.literal_type == "implicit":
                return kotlin_name(e.raw)
            return f"{self.receiver(e.operands[0])}.{kotlin_name(e.raw)}"
        if op == "static":
            owner = e.callee or ""
            if owner == self.owner and e.literal_type == "implicit" or owner == self.owner:
                return kotlin_name(e.raw)
            return f"{self.owner_ref(owner)}.{kotlin_name(e.raw)}"
        if op == "const":
            owner, _, name = (e.callee or "").partition(".")
            if owner == "Math":
                self.imports.add(f"kotlin.math.{name}")
                return name
            return f"{_CONSTANTS[owner]}.{name}"
        self.refuse(f"Membre '{e.raw}' non traduit en Kotlin.", e)
        return e.raw

    def owner_ref(self, qualified: str) -> str:
        package, _, name = qualified.rpartition(".")
        if package and package != self.package:
            self.imports.add(qualified)
        return kotlin_name(name)

    def unary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        operand = e.operands[0]
        if op == "cast":
            return self.cast(operand, e.value_type)
        if op in ("post++", "post--"):
            return f"{self.expr(operand, _POSTFIX)}{op[4:]}", _POSTFIX
        if op in ("pre++", "pre--"):
            return f"{op[3:]}{self.expr(operand, _PREFIX)}", _PREFIX
        if op == "~":
            return f"{self.receiver(operand)}.inv()", _POSTFIX
        if op == "-" and operand.kind == "unary" and operand.operator == "cast" and _elidable(operand) and \
                _type_name(operand) == "i32" and _type_name(operand.operands[0]) in ("i8", "i16"):
            operand = operand.operands[0]  # -b of a Byte is an Int in Kotlin too
        inner = self.expr(operand, _PREFIX)
        if op == "-" and inner.startswith("-"):
            inner = f"({inner})"
        return f"{op}{inner}", _PREFIX

    def cast(self, operand: IRExpression, target: IRType | None) -> tuple[str, int]:
        to = target.name if target else ""
        source = _type_name(operand)
        if operand.kind == "literal" and operand.literal_type == "int" and to in ("i64", "f64", "f32"):
            raw = operand.raw
            text = raw + {"i64": "L", "f64": ".0", "f32": "f"}[to]
            if to == "i64" and raw == str(-2**31):
                text = "-2147483648L"
            return text, _PREFIX if text.startswith("-") else _POSTFIX
        if source == "char":
            code = f"{self.receiver(operand)}.code"
            if to == "i32":
                return code, _POSTFIX
            return f"{code}.{_TO[to]}()", _POSTFIX
        if to == "char":
            if source == "i32":
                return f"{self.receiver(operand)}.toChar()", _POSTFIX
            return f"{self.receiver(operand)}.toInt().toChar()", _POSTFIX
        if to in ("i8", "i16") and source in ("f32", "f64"):
            return f"{self.receiver(operand)}.toInt().{_TO[to]}()", _POSTFIX
        if to in _TO:
            return f"{self.receiver(operand)}.{_TO[to]}()", _POSTFIX
        self.refuse(f"Conversion de {source} vers {to} non traduite en Kotlin.", operand)
        return self.receiver(operand), _POSTFIX

    def operand(self, e: IRExpression, level: int, right: bool, elide: bool) -> str:
        """An operand of an arithmetic operator: a widening cast is left out where Kotlin's operator gives the same type,
        that is when the other operand already has the wider type (`elide`)."""
        if elide and e.kind == "unary" and e.operator == "cast" and _elidable(e):
            inner = e.operands[0]
            if not (inner.kind == "literal" and inner.literal_type == "int"):
                return self.expr(inner, level, right)
        return self.expr(e, level, right)

    def binary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        left, right = e.operands
        symbol, level = _BINARY[op]
        arithmetic = op in ("+", "-", "*", "/", "%", "<", ">", "<=", ">=")
        # (long) a * b: without its cast, a * b would be an Int product. A cast goes only beside a wider operand.
        a = self.operand(left, level, False, arithmetic and _wider_beside(left, right))
        if op in ("<<", ">>", ">>>") and _type_name(right) == "i64":
            b = f"{self.receiver(right)}.toInt()"  # the distance of a shift is an Int in Kotlin (Java reads its low bits)
        else:
            b = self.operand(right, level, True, arithmetic and _wider_beside(right, left))
        return f"{a} {symbol} {b}", level

    def array(self, e: IRExpression) -> str:
        t = e.value_type
        assert t is not None
        elem = t.type_args[0]
        if e.operator == "init":
            items = ", ".join(self.declared_value(o, elem) for o in e.operands)
            if elem.name in _ARRAY_OF:
                return f"{_ARRAY_OF[elem.name]}({items})"
            self.type_ref(elem)
            return f"arrayOf({items})"
        if e.operator == "new":
            return self.new_array(t, list(e.operands))
        self.refuse("Tableau non traduit en Kotlin.", e)
        return "arrayOf()"

    def new_array(self, t: IRType, sizes: list[IRExpression]) -> str:
        size, rest = sizes[0], sizes[1:]
        elem = t.type_args[0]
        if not rest:
            return f"{_ARRAYS[elem.name]}({self.expr(size)})"
        return f"Array({self.expr(size)}) {{ {self.new_array(elem, rest)} }}"

    def call(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator
        args = list(e.operands)
        if op == "static":
            owner, _, name = (e.callee or "").partition("#")
            prefix = "" if owner == self.owner else f"{self.owner_ref(owner)}."
            return f"{prefix}{kotlin_name(name)}({self.args(args)})", _POSTFIX
        if op == "method":
            receiver, *rest = args
            if e.raw == "implicit":
                return f"{kotlin_name(e.callee or '')}({self.args(rest)})", _POSTFIX
            return f"{self.receiver(receiver)}.{kotlin_name(e.callee or '')}({self.args(rest)})", _POSTFIX
        if op == "new":
            qualified = e.callee or ""
            package, _, name = qualified.rpartition(".")
            if package not in ("java.lang", "java.util", "") and package != self.package:
                self.imports.add(qualified)
            return f"{kotlin_name(name)}({self.args(args)})", _POSTFIX
        if op == "concat":
            return self.template(args), _POSTFIX
        if op == "when":
            return self.when_expression(e), _LOWEST
        if op == "throw":
            return f"throw {self.expr(args[0])}", _LOWEST
        if op == "api":
            return self.api(e)
        self.refuse(f"Appel '{op}' non traduit en Kotlin.", e)
        return "TODO()", _POSTFIX

    def args(self, args: list[IRExpression]) -> str:
        return ", ".join(self.expr(a) for a in args)

    def template(self, parts: list[IRExpression]) -> str:
        out = []
        for index, part in enumerate(parts):
            if part.kind == "literal" and part.literal_type == "string":
                out.append(_string_body(part.raw))
                continue
            code = self.expr(part)
            after = parts[index + 1] if index + 1 < len(parts) else None
            follows = after is not None and after.kind == "literal" and after.literal_type == "string" and after.raw[:1] and \
                (after.raw[:1].isalnum() or after.raw[:1] == "_")
            simple = part.kind == "identifier" and part.operator == "local" or \
                part.kind == "member" and part.literal_type == "implicit" and code == part.raw
            if simple and not follows and not code.startswith("`"):
                out.append(f"${code}")
            else:
                out.append(f"${{{code}}}")
        return '"' + "".join(out) + '"'

    def when_expression(self, e: IRExpression) -> str:
        subject, *branches = e.operands
        lines = [f"when ({self.expr(subject)}) {{"]
        for branch in branches:
            holder, value = branch.operands
            labels = "else" if branch.operator == "default" else ", ".join(self.expr(label) for label in holder.operands)
            lines.append(f"{INDENT}{labels} -> {self.expr(value)}")
        lines.append("}")
        return "\n".join(lines)

    def kotlin_function(self, name: str, package: str) -> str:
        """A Kotlin library function, written in full when a function of the class has its name."""
        if name in self.members:
            return f"{package}.{name}"
        if package != "kotlin.io" and package != "kotlin":
            self.imports.add(f"{package}.{name}")
        return name

    def api(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        args = list(e.operands)
        group, _, name = callee.partition(".")
        r = self.receiver
        x = self.expr
        if group in ("print", "print."):
            stream = "System.err." if name.startswith("e") else ""
            base = name[1:] if name.startswith("e") else name
            if base == "flush":
                return f"System.{'err' if stream else 'out'}.flush()", _POSTFIX
            if base == "printf":
                text = f"{r(args[0])}.format({self.args(args[1:])})"
                fn = f"{stream}print" if stream else self.kotlin_function("print", "kotlin.io")
                return f"{fn}({text})", _POSTFIX
            fn = f"{stream}{base}" if stream else self.kotlin_function(base, "kotlin.io")
            return f"{fn}({self.args(args)})", _POSTFIX
        if group == "string":
            s = args[0] if args else None
            if name == "format":
                return f"{r(args[0])}.format({self.args(args[1:])})", _POSTFIX
            if name == "fromChars":
                return f"String({x(args[0])})", _POSTFIX
            if name == "join":
                return f"{r(args[1])}.joinToString({x(args[0])})", _POSTFIX
            assert s is not None
            rest = args[1:]
            if name == "length":
                return f"{r(s)}.length", _POSTFIX
            if name == "charAt":
                return f"{r(s)}[{x(rest[0])}]", _POSTFIX
            if name == "equals":
                return f"{self.expr(s, _EQUAL)} == {self.expr(rest[0], _EQUAL, right=True)}", _EQUAL
            if name == "equalsIgnoreCase":
                return f"{r(s)}.equals({x(rest[0])}, ignoreCase = true)", _POSTFIX
            if name == "compareToIgnoreCase":
                return f"{r(s)}.compareTo({x(rest[0])}, ignoreCase = true)", _POSTFIX
            if name in ("toUpperCase", "toLowerCase"):
                self.imports.add("java.util.Locale")
                word = "uppercase" if name == "toUpperCase" else "lowercase"
                return f"{r(s)}.{word}(Locale.getDefault())", _POSTFIX
            if name == "trim":
                return f"{r(s)}.trim {{ it <= ' ' }}", _POSTFIX
            if name == "split":
                self.imports.add("java.util.regex.Pattern")
                return f"Pattern.compile({x(rest[0])}).split({x(s)})", _POSTFIX
            return f"{r(s)}.{name}({self.args(rest)})", _POSTFIX
        if group == "value":
            if name == "toString":
                return f"{r(args[0])}.toString()", _POSTFIX
            if name == "compare":
                return f"{r(args[0])}.compareTo({x(args[1])})", _POSTFIX
            if name == "equals":
                return f"{self.expr(args[0], _EQUAL)} == {self.expr(args[1], _EQUAL, right=True)}", _EQUAL
        if group == "char":
            if name in ("isWhitespace", "getNumericValue"):
                return f"Character.{name}({x(args[0])})", _POSTFIX
            if name in ("toUpperCase", "toLowerCase"):
                return f"{r(args[0])}.{'uppercaseChar' if name == 'toUpperCase' else 'lowercaseChar'}()", _POSTFIX
            return f"{r(args[0])}.{name}()", _POSTFIX
        if group == "parse":
            word = {"int": "toInt", "long": "toLong", "double": "toDouble", "boolean": "toBoolean"}[name]
            return f"{r(args[0])}.{word}({self.args(args[1:])})", _POSTFIX
        if group in ("integer", "long"):
            owner = "Integer" if group == "integer" else "java.lang.Long"
            return f"{owner}.{name}({x(args[0])})", _POSTFIX
        if group == "double":
            return f"{r(args[0])}.{name}()", _POSTFIX
        if group == "math":
            if name in ("max", "min"):
                return f"{self.kotlin_function(name + 'Of', 'kotlin')}({self.args(args)})", _POSTFIX
            if name == "pow":
                self.imports.add("kotlin.math.pow")
                return f"{r(args[0])}.pow({x(args[1])})", _POSTFIX
            if name in _KOTLIN_MATH:
                return f"{self.kotlin_function(_KOTLIN_MATH[name], 'kotlin.math')}({self.args(args)})", _POSTFIX
            if name in _JAVA_MATH:
                return f"Math.{name}({self.args(args)})", _POSTFIX
        if group == "system" and name == "exit":
            self.imports.add("kotlin.system.exitProcess")
            return f"exitProcess({x(args[0])})", _POSTFIX
        if group == "sb":
            if name == "new":
                return f"StringBuilder({self.args(args)})", _POSTFIX
            sb, *rest = args
            if name == "length":
                return f"{r(sb)}.length", _POSTFIX
            if name == "charAt":
                return f"{r(sb)}[{x(rest[0])}]", _POSTFIX
            return f"{r(sb)}.{name}({self.args(rest)})", _POSTFIX
        if group == "list":
            if name == "new":
                assert e.value_type is not None
                inner = kotlin_type(e.value_type.type_args[0])
                self.type_ref(e.value_type)
                return f"ArrayList<{inner}>({self.args(args)})", _POSTFIX
            if name == "of":
                return f"java.util.List.of({self.args(args)})", _POSTFIX
            if name == "asList":
                return f"java.util.Arrays.asList({self.args(args)})", _POSTFIX
            lst, *rest = args
            if name in ("max", "min"):
                return f"java.util.Collections.{name}({x(lst)})", _POSTFIX
            if name == "get":
                return f"{r(lst)}[{x(rest[0])}]", _POSTFIX
            if name == "size":
                return f"{r(lst)}.size", _POSTFIX
            if name == "addAt":
                return f"{r(lst)}.add({self.args(rest)})", _POSTFIX
            return f"{r(lst)}.{name}({self.args(rest)})", _POSTFIX
        if group == "array":
            arr, *rest = args
            if name == "toString":
                return f"{r(arr)}.contentToString()", _POSTFIX
            if name == "equals":
                return f"{r(arr)}.contentEquals({x(rest[0])})", _POSTFIX
            if name == "copyOfRange":
                return f"java.util.Arrays.copyOfRange({self.args(args)})", _POSTFIX
            return f"{r(arr)}.{name}({self.args(rest)})", _POSTFIX
        if group == "exc" and name == "getMessage":
            return f"{r(args[0])}.message", _POSTFIX
        self.refuse(f"Opération '{callee}' non traduite en Kotlin.", e)
        return "TODO()", _POSTFIX


def _elidable(cast: IRExpression) -> bool:
    """A widening between two numeric types (not char): Kotlin's mixed operators give the same result."""
    target = _type_name(cast)
    source = _type_name(cast.operands[0])
    return source in _WIDENING and target in _WIDENING.get(source, set())


def _wider_beside(cast: IRExpression, other: IRExpression) -> bool:
    """Whether the other operand of a binary operator has, as written, the type `cast` converts to."""
    if other.kind == "unary" and other.operator == "cast" and _elidable(other):
        return False
    return _type_name(other) == _type_name(cast)


def _needs_type(value: IRExpression, t: IRType | None) -> bool:
    """A local whose type Kotlin would not infer as the Java one."""
    if t is None:
        return False
    if t.name in ("i8", "i16", "java.list") or t.nullable:
        return True
    if value.kind == "call" and value.operator in ("when", "throw"):
        return True
    if value.kind == "conditional":
        return True
    return False


def _flatten(statements: tuple[IRStatement, ...] | list[IRStatement]) -> list[IRStatement]:
    """A bare block alone in a branch adds nothing: its statements are the branch."""
    items = list(statements)
    if len(items) == 1 and items[0].kind == "condition" and items[0].operator == "block" and items[0].condition_stmt:
        return list(items[0].condition_stmt.consequent)
    return items


def _declared(s: IRStatement) -> list[str]:
    """Names a statement declares in the Kotlin block it is written in."""
    if s.kind == "declaration" and s.variable_decl is not None:
        return [s.variable_decl.name]
    return _leaky(s)


def _leaky(s: IRStatement) -> list[str]:
    """Names of a Java scope that Kotlin writes in the enclosing block: the init of a for, a bare block."""
    if s.kind == "loop" and s.loop_stmt is not None and s.loop_stmt.loop_kind == "for" and s.loop_stmt.init_stmt is not None:
        init = s.loop_stmt.init_stmt.condition_stmt
        return [d.variable_decl.name for d in (init.consequent if init else ()) if d.kind == "declaration" and d.variable_decl]
    if s.kind == "condition" and s.operator == "block" and s.condition_stmt is not None:
        return [n for inner in s.condition_stmt.consequent for n in _declared(inner)]
    return []


def _split(lines: list[str]) -> list[str]:
    """A multi-line expression (a when) is one item: its lines are indented with the block."""
    return [part for line in lines for part in line.split("\n")]


def _indent(text: str) -> str:
    return "\n".join(INDENT + line if line else line for line in text.split("\n"))
