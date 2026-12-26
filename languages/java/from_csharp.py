"""Java 21 from the IR of the C# front end (languages/csharp): one Java file per C# file.

A C# namespace is the Java package; the primary class of the file (languages/csharp/lower.py) is public, the others
are package-private classes of the same file. What .NET defines differently from Java is written with the runtime
class dotnet.DotNet (languages/java/dotnet/DotNet.java), which ships with the translated code: the text of numbers
(DotNet.str, DotNet.format), the parsing of numbers, the exceptions and their messages, the checked operations of
strings and lists. Members take Java's camelCase (languages/csharp/names.py).
"""

from __future__ import annotations

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.ir.schema import IRClass, IRExpression, IRFunction, IRMethod, IRModule, IRStatement, IRType, IRVariable
from languages.csharp.names import java_field, java_local, java_method

# Java type of the .NET exceptions (throw and new).
THROWN = {
    "System.Exception": "RuntimeException", "System.ArgumentException": "IllegalArgumentException",
    "System.ArgumentOutOfRangeException": "DotNet.ArgumentOutOfRangeException",
    "System.ArithmeticException": "DotNet.ArithmeticException", "System.DivideByZeroException": "ArithmeticException",
    "System.OverflowException": "DotNet.OverflowException", "System.FormatException": "DotNet.FormatException",
    "System.IndexOutOfRangeException": "ArrayIndexOutOfBoundsException",
    "System.InvalidOperationException": "IllegalStateException",
    "System.NotImplementedException": "UnsupportedOperationException",
    "System.NotSupportedException": "DotNet.NotSupportedException",
}
# Java types a catch of a .NET exception catches: every Java exception whose .NET name is that one or a subclass.
CAUGHT = {
    "System.Exception": ("RuntimeException",),
    "System.ArgumentException": ("IllegalArgumentException",),
    "System.ArgumentOutOfRangeException": ("DotNet.ArgumentOutOfRangeException",),
    "System.ArithmeticException": ("ArithmeticException", "DotNet.ArithmeticException", "NegativeArraySizeException"),
    "System.DivideByZeroException": ("ArithmeticException",),
    "System.OverflowException": ("DotNet.OverflowException", "NegativeArraySizeException"),
    "System.FormatException": ("DotNet.FormatException",),
    "System.IndexOutOfRangeException": ("ArrayIndexOutOfBoundsException", "StringIndexOutOfBoundsException"),
    "System.InvalidOperationException": ("IllegalStateException", "java.util.ConcurrentModificationException"),
    "System.NotImplementedException": ("UnsupportedOperationException",),
    "System.NotSupportedException": ("DotNet.NotSupportedException",),
}
# Subclass relations among the Java types above (a later catch drops a type an earlier one already catches).
_JAVA_PARENTS = {
    "IllegalArgumentException": "RuntimeException", "DotNet.ArgumentOutOfRangeException": "IllegalArgumentException",
    "ArithmeticException": "RuntimeException", "DotNet.ArithmeticException": "RuntimeException",
    "DotNet.OverflowException": "DotNet.ArithmeticException", "NegativeArraySizeException": "RuntimeException",
    "DotNet.FormatException": "RuntimeException", "ArrayIndexOutOfBoundsException": "IndexOutOfBoundsException",
    "StringIndexOutOfBoundsException": "IndexOutOfBoundsException", "IndexOutOfBoundsException": "RuntimeException",
    "IllegalStateException": "RuntimeException", "java.util.ConcurrentModificationException": "RuntimeException",
    "UnsupportedOperationException": "RuntimeException", "DotNet.NotSupportedException": "RuntimeException",
}
_PRIMS = {"bool": "boolean", "i8": "byte", "i16": "short", "i32": "int", "i64": "long", "f32": "float", "f64": "double",
          "char": "char"}
_BOXES = {"boolean": "Boolean", "byte": "Byte", "short": "Short", "int": "Integer", "long": "Long", "float": "Float",
          "double": "Double", "char": "Character"}
_DEFAULT_MESSAGE = {"System.ArgumentOutOfRangeException": "Specified argument was out of the range of valid values."}
# Precedence of Java operators (higher binds tighter).
_PREC = {"||": 3, "&&": 4, "|": 5, "^": 6, "&": 7, "==": 8, "!=": 8, "<": 9, ">": 9, "<=": 9, ">=": 9, "<<": 10, ">>": 10,
         ">>>": 10, "+": 11, "-": 11, "*": 12, "/": 12, "%": 12}
_UNARY, _POSTFIX, _PRIMARY = 13, 14, 15
# api calls written as a call of DotNet: callee -> method of DotNet.
_DOTNET = {
    "cs.message": "message", "cs.typeName": "netName", "cs.fullTypeName": "fullName", "cs.div": "div", "cs.rem": "rem",
    "cs.listGet": "get", "cs.listSet": "set", "cs.sbSet": "setChar", "cs.sbSetLength": "setLength",
    "cs.listFromArray": "toList", "cs.repeatChar": "repeat", "cs.exit": "exit", "cs.log": "log", "cs.abs": "abs",
    "cs.truncate": "truncate", "cs.sign": "sign", "cs.toInt32": "toInt32", "cs.toInt64": "toInt64",
    "cs.longToInt32": "toInt32", "cs.parseInt": "parseInt", "cs.parseLong": "parseLong", "cs.parseDouble": "parseDouble",
    "cs.parseBool": "parseBool", "cs.sortArray": "sort", "cs.reverseArray": "reverse", "cs.arrayIndexOf": "indexOf",
    "cs.join": "join", "cs.joinItems": "joinItems", "cs.isBlank": "isNullOrWhiteSpace", "cs.compareDouble": "compare",
    "cs.equalsDouble": "equals", "cs.indexOf": "indexOf", "cs.substring": "substring", "cs.toUpper": "toUpper",
    "cs.toLower": "toLower", "cs.trim": "trim", "cs.trimStart": "trimStart", "cs.trimEnd": "trimEnd",
    "cs.padLeft": "padLeft", "cs.padRight": "padRight", "cs.insert": "insert", "cs.remove": "remove", "cs.replace": "replace",
    "cs.splitChars": "split", "cs.split": "split", "cs.appendLine": "appendLine", "cs.sbInsert": "insert",
    "cs.sbRemove": "remove", "cs.sbReplace": "replace", "cs.sbClear": "clear", "cs.listInsert": "insert",
    "cs.listRemoveAt": "removeAt", "cs.listRemove": "remove", "cs.listContains": "contains", "cs.listIndexOf": "indexOf",
    "cs.listLastIndexOf": "lastIndexOf", "cs.sortList": "sort", "cs.addArray": "addAll", "cs.align": "align",
    "cs.format": "format",
}
_CHAR_TESTS = {"IsDigit": "isDigit", "IsLetter": "isLetter", "IsLetterOrDigit": "isLetterOrDigit",
               "IsWhiteSpace": "isWhiteSpace", "IsUpper": "isUpper", "IsLower": "isLower", "IsPunctuation": "isPunctuation",
               "IsSeparator": "isSeparator", "IsSymbol": "isSymbol", "IsControl": "isControl", "IsNumber": "isNumber"}
_TO_ARRAY = {"int": "toIntArray", "long": "toLongArray", "double": "toDoubleArray", "char": "toCharArray",
             "boolean": "toBooleanArray", "String": "toStringArray"}


def _java_string(text: str, quote: str = '"') -> str:
    out = []
    for c in text:
        code = ord(c)
        if c == quote or c == "\\":
            out.append("\\" + c)
        elif c == "\n":
            out.append("\\n")
        elif c == "\r":
            out.append("\\r")
        elif c == "\t":
            out.append("\\t")
        elif c == "\b":
            out.append("\\b")
        elif c == "\f":
            out.append("\\f")
        elif code < 0x20 or code >= 0x7F:
            if code > 0xFFFF:  # already two UTF-16 units in the IR; a whole character is written as its pair
                code -= 0x10000
                out.append(f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}")
            else:
                out.append(f"\\u{code:04x}")
        else:
            out.append(c)
    return quote + "".join(out) + quote


class CSharpToJava:
    """Writes the Java file of one C# file."""

    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.imports: set[str] = set()
        self.package = ""
        self.owner = ""  # qualified name of the class being written
        self.names: set[str] = set()  # Java names of the locals and parameters of the method being written
        self.params: set[str] = set()
        self.local_classes: set[str] = set()

    # -- module ------------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.package = module.name.rpartition(".")[0]
        primary = module.name.rsplit(".", 1)[-1]
        self.local_classes = {primary} | {c.name for c in module.classes}
        own = next((c for c in module.classes if c.name == primary), None)
        blocks: list[str] = []
        statics_written = False
        for cls in module.classes:
            if cls is own:
                blocks.append(self.cls(cls, module, primary=True))
                statics_written = True
            else:
                blocks.append(self.cls(cls, None, primary=False))
        if not statics_written:
            empty = IRClass("class", primary, exported=True)
            blocks.insert(0, self.cls(empty, module, primary=True, static_only=True))
        header = [f"// {line}" for c in module.comments for line in c.splitlines() if line.strip()][:20]
        if header:
            header.append("")
        if self.package:
            header += [f"package {self.package};", ""]
        imports = ["dotnet.DotNet", *sorted(self.imports)]
        header += [f"import {name};" for name in imports] + [""]
        return "\n".join(header) + "\n" + "\n\n".join(blocks) + "\n", self.diagnostics

    def class_ref(self, fqcn: str) -> str:
        """How the code names a class of the project (an import for a class of another package)."""
        package, _, simple = fqcn.rpartition(".")
        if package == self.package:
            return simple
        if simple in self.local_classes:
            return fqcn
        self.imports.add(fqcn)
        return simple

    def cls(self, cls: IRClass, module: IRModule | None, primary: bool, static_only: bool = False) -> str:
        qualified = f"{self.package}.{cls.name}" if self.package else cls.name
        self.owner = qualified
        base = ""
        exception = False
        if cls.base_types:
            base_id = cls.base_types[0].id.removeprefix("type:class:")
            base = " extends " + (THROWN[base_id] if base_id in THROWN else self.class_ref(base_id))
            exception = True
        lines: list[str] = []
        if module is not None:
            for const in module.constants:
                visibility = "public" if const.exported else "private"
                lines.append(f"{visibility} static final {self.type(const.type_ref)} {java_field(const.name)} = "
                             f"{self.expr(const.value, const.type_ref)};")
            for var in module.variables:
                lines.append(self.field(var, static=True))
        for f in cls.fields:
            lines.append(self.field(f, static=f.scope in ("static", "const")))
        if lines:
            lines.append("")
        members: list[str] = []
        for m in cls.methods:
            members.append(self.method(m, cls.name))
        functions = list(module.functions) if module is not None else []
        for fn in functions:
            members.append(self.function(fn))
        main = next((fn for fn in functions if fn.name == "Main"), None)
        if main is None:
            main_m = next((m for m in cls.methods if m.name == "Main" and m.is_static), None)
            if main_m is not None:
                main = IRFunction("fn", "Main", main_m.parameters, main_m.return_type)
        if main is not None:
            members.append(self.entry(main))
        has_to_string = any(m.name == "toString" and not m.parameters for m in cls.methods)
        instance = any(not m.is_static for m in cls.methods) or any(f.scope == "field" for f in cls.fields)
        if not exception and not has_to_string and instance and not static_only:
            members.append("@Override\npublic String toString() {\n    return getClass().getName();\n}")
        body = ("\n".join(lines[:-1]) + "\n\n" if lines else "") + "\n\n".join(members)
        visibility = "public " if primary else ""
        return f"{visibility}class {cls.name}{base} {{\n{_indent(body.rstrip())}\n}}" if body.strip() else \
            f"{visibility}class {cls.name}{base} {{\n}}"

    def field(self, var: IRVariable, static: bool) -> str:
        visibility = "public" if var.exported else "private"
        final = " final" if var.scope == "const" else ""
        init = f" = {self.expr(var.initializer, var.type_ref)}" if var.initializer is not None else ""
        return f"{visibility}{' static' if static else ''}{final} {self.type(var.type_ref)} {java_field(var.name)}{init};"

    def entry(self, main: IRFunction) -> str:
        """The Java entry point: runs Main as .NET does (output in UTF-8, a large stack, exit code, unhandled exception)."""
        call = f"Main({'args' if main.parameters else ''})"
        run = f"DotNet.exit({call})" if main.return_type is not None else call
        return f"public static void main(String[] args) {{\n    DotNet.run(() -> {run});\n}}"

    def begin(self, params: tuple, body: tuple) -> None:  # type: ignore[type-arg]
        self.params = {java_local(p.name) for p in params}
        self.names = set(self.params)
        _collect_locals(body, self.names)

    def function(self, fn: IRFunction) -> str:
        self.begin(fn.parameters, fn.body)
        visibility = "public" if fn.exported else "private"
        params = ", ".join(f"{self.type(p.type_ref)} {java_local(p.name)}" for p in fn.parameters)
        ret = self.type(fn.return_type) if fn.return_type is not None else "void"
        return f"{visibility} static {ret} {java_method(fn.name)}({params}) {{\n{_indent(self.block(fn.body))}\n}}"

    def method(self, m: IRMethod, class_name: str) -> str:
        self.begin(m.parameters, m.body)
        visibility = m.visibility if m.visibility in ("public", "private") else "public"
        params = ", ".join(f"{self.type(p.type_ref)} {java_local(p.name)}" for p in m.parameters)
        if m.name == "<init>":
            return f"{visibility} {class_name}({params}) {{\n{_indent(self.block(m.body))}\n}}"
        ret = self.type(m.return_type) if m.return_type is not None else "void"
        prefix = "@Override\n" if m.name == "toString" and not m.parameters else ""
        static = " static" if m.is_static else ""
        return f"{prefix}{visibility}{static} {ret} {java_method(m.name)}({params}) {{\n{_indent(self.block(m.body))}\n}}"

    # -- types ----------------------------------------------------------------------------------
    def type(self, t: IRType | None) -> str:
        if t is None:
            return "void"
        if t.name in _PRIMS:
            return _PRIMS[t.name]
        if t.name == "string":
            return "String"
        if t.name == "array":
            return self.type(t.type_args[0]) + "[]"
        if t.name == "java.list":
            self.imports.add("java.util.List")
            return f"List<{self.boxed(t.type_args[0])}>"
        if t.name == "java.StringBuilder":
            return "StringBuilder"
        name = t.id.removeprefix("type:class:")
        if name in THROWN:
            return THROWN[name]
        if name == "System.MidpointRounding":
            return "String"
        return self.class_ref(name)

    def boxed(self, t: IRType) -> str:
        java = self.type(t)
        return _BOXES.get(java, java)

    # -- statements -------------------------------------------------------------------------------
    def block(self, statements: tuple[IRStatement, ...] | list[IRStatement]) -> str:
        return "\n".join(line for s in statements for line in [self.statement(s)] if line)

    def statement(self, s: IRStatement) -> str:
        kind = s.kind
        if kind == "expression":
            assert s.expression is not None
            return self.expr_statement(s.expression) + ";"
        if kind == "assignment":
            return self.assignment(s) + ";"
        if kind == "declaration":
            var = s.variable_decl
            assert var is not None
            name = java_local(var.name)
            init = var.initializer
            if init is not None and init.kind == "identifier" and init.raw == var.name and name in self.params:
                return ""  # the local copy of a parameter the Kotlin lowering adds: Java assigns its parameters
            value = f" = {self.expr(init, var.type_ref)}" if init is not None else ""
            return f"{self.type(var.type_ref)} {name}{value};"
        if kind == "return":
            assert s.return_stmt is not None
            returned = s.return_stmt.value
            return f"return {self.expr(returned)};" if returned is not None else "return;"
        if kind in ("break", "continue"):
            return f"{kind} {s.text};" if s.text else f"{kind};"
        if kind == "condition":
            return self.condition(s)
        if kind == "loop":
            return self.loop(s)
        if kind == "exception":
            return self.exception(s)
        raise ValueError(f"Instruction IR inattendue : {kind}")

    def expr_statement(self, e: IRExpression) -> str:
        if e.kind == "call" and e.operator == "this_call":
            return f"this({self.args(e.operands)})"
        if e.kind == "call" and e.operator == "super_call":
            return f"super({self.args(e.operands)})"
        return self.expr(e)

    def assignment(self, s: IRStatement) -> str:
        assert s.target is not None and s.expression is not None
        target = self.expr(s.target)
        op = s.operator or "="
        if op == "+=" and s.target.value_type is not None and s.target.value_type.name == "string":
            return f"{target} += {self.text(s.expression)}"
        return f"{target} {op} {self.expr(s.expression, s.target.value_type)}"

    def condition(self, s: IRStatement) -> str:
        c = s.condition_stmt
        assert c is not None
        if s.operator == "block":
            inner = self.block(c.consequent)
            return f"{{\n{_indent(inner)}\n}}" if inner else ""
        if s.operator == "when":
            return self.switch(c.test, c.consequent, c.alternate)
        text = f"if ({self.expr(c.test)}) {{\n{_indent(self.block(c.consequent))}\n}}"
        alternate = list(c.alternate)
        while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].operator is None:
            nested = alternate[0].condition_stmt
            assert nested is not None
            text += f" else if ({self.expr(nested.test)}) {{\n{_indent(self.block(nested.consequent))}\n}}"
            alternate = list(nested.alternate)
        if alternate:
            text += f" else {{\n{_indent(self.block(alternate))}\n}}"
        return text

    def switch(self, subject: IRExpression, cases: tuple[IRStatement, ...], default: tuple[IRStatement, ...]) -> str:
        lines = []
        for case in cases:
            c = case.condition_stmt
            assert c is not None
            labels = ", ".join(self.label(label) for label in c.test.operands)
            lines.append(f"case {labels} -> {{\n{_indent(self.block(c.consequent))}\n}}")
        if default:
            lines.append(f"default -> {{\n{_indent(self.block(default))}\n}}")
        else:
            lines.append("default -> {\n}")
        return f"switch ({self.expr(subject)}) {{\n{_indent(chr(10).join(lines))}\n}}"

    def label(self, e: IRExpression) -> str:
        if e.kind == "unary" and e.operator == "cast" and e.operands and e.operands[0].kind == "literal":
            inner = e.operands[0]
            if inner.literal_type == "int" and e.value_type is not None and e.value_type.name == "char":
                return _java_string(chr(int(inner.raw)), "'")
            return self.expr(inner)
        return self.expr(e)

    def loop(self, s: IRStatement) -> str:
        loop = s.loop_stmt
        assert loop is not None
        label = f"{s.text}: " if s.text else ""
        body = _indent(self.block(loop.body))
        if loop.loop_kind == "while":
            return f"{label}while ({self.expr(loop.condition)}) {{\n{body}\n}}"  # type: ignore[arg-type]
        if loop.loop_kind == "do_while":
            return f"{label}do {{\n{body}\n}} while ({self.expr(loop.condition)});"  # type: ignore[arg-type]
        if loop.loop_kind == "foreach":
            iterable = loop.iterable
            assert iterable is not None
            name = java_local(loop.binding_name or "item")
            if iterable.kind == "call" and iterable.operator == "api" and (iterable.callee or "").startswith("range."):
                return label + self.range_loop(iterable, name, body)
            t = iterable.value_type
            elem = "var"
            if t is not None and t.type_args:
                elem = self.type(t.type_args[0])
            return f"{label}for ({elem} {name} : {self.expr(iterable)}) {{\n{body}\n}}"
        init = ""
        prelude = ""
        if loop.init_stmt is not None:
            items = _group(loop.init_stmt)
            decls = [i for i in items if i.kind == "declaration"]
            if decls and len(decls) == len(items) and len({self.type(d.variable_decl.type_ref) for d in decls}) == 1:  # type: ignore[union-attr]
                declared = self.type(decls[0].variable_decl.type_ref)  # type: ignore[union-attr]
                parts = []
                for d in decls:
                    var = d.variable_decl
                    assert var is not None
                    value = f" = {self.expr(var.initializer, var.type_ref)}" if var.initializer is not None else ""
                    parts.append(f"{java_local(var.name)}{value}")
                init = f"{declared} {', '.join(parts)}"
            elif not decls:
                init = ", ".join(self.inline(i) for i in items)
            else:
                prelude = self.block(items)
        test = self.expr(loop.condition) if loop.condition is not None else ""
        update = ", ".join(self.inline(i) for i in _group(loop.update_stmt)) if loop.update_stmt is not None else ""
        text = f"{label}for ({init}; {test}; {update}) {{\n{body}\n}}"
        return f"{{\n{_indent(prelude)}\n{_indent(text)}\n}}" if prelude else text

    def inline(self, s: IRStatement) -> str:
        if s.kind == "assignment":
            return self.assignment(s)
        if s.kind == "expression" and s.expression is not None:
            return self.expr_statement(s.expression)
        raise ValueError("Instruction de boucle for inattendue.")

    def range_loop(self, iterable: IRExpression, name: str, body: str) -> str:
        start, end, *rest = iterable.operands
        t = self.type(start.value_type)
        step = self.expr(rest[0]) if rest else "1"
        increment = f"{name}++" if step == "1" else f"{name} += {step}"
        decrement = f"{name}--" if step == "1" else f"{name} -= {step}"
        kind = iterable.callee
        if kind == "range.until":
            head = f"{t} {name} = {self.expr(start)}; {name} < {self.expr(end)}; {increment}"
        elif kind == "range.to":
            head = f"{t} {name} = {self.expr(start)}; {name} <= {self.expr(end)}; {increment}"
        else:
            head = f"{t} {name} = {self.expr(start)}; {name} >= {self.expr(end)}; {decrement}"
        return f"for ({head}) {{\n{body}\n}}"

    def exception(self, s: IRStatement) -> str:
        exc = s.exception_stmt
        assert exc is not None
        if exc.action == "raise":
            assert exc.message_expr is not None
            return f"throw {self.expr(exc.message_expr)};"
        text = f"try {{\n{_indent(self.block(exc.try_body))}\n}}"
        caught: list[str] = []
        for handler in exc.catch_body:
            h = handler.exception_stmt
            assert h is not None and h.error_type is not None
            name = h.error_type.id.removeprefix("type:class:")
            java = list(CAUGHT[name]) if name in CAUGHT else [self.class_ref(name)]
            kept = [t for t in java if not any(_java_subclass(t, c) for c in caught)]
            if not kept:
                continue  # every exception it names is caught by an earlier catch: unreachable in .NET as well
            caught.extend(kept)
            binding = java_local(h.binding_name or "e")
            text += f" catch ({' | '.join(kept)} {binding}) {{\n{_indent(self.block(h.catch_body))}\n}}"
        if exc.finally_body:
            text += f" finally {{\n{_indent(self.block(exc.finally_body))}\n}}"
        return text

    # -- expressions ----------------------------------------------------------------------------
    def expr(self, e: IRExpression | None, expected: IRType | None = None) -> str:
        if e is None:
            return ""
        return self.code(e)[0]

    def code(self, e: IRExpression) -> tuple[str, int]:
        kind = e.kind
        if kind == "literal":
            return self.literal(e)
        if kind == "identifier":
            if e.operator == "this":
                return "this", _PRIMARY
            return java_local(e.raw), _PRIMARY
        if kind == "member":
            return self.member(e)
        if kind == "index":
            target = self.operand(e.operands[0], _POSTFIX)
            return f"{target}[{self.expr(e.operands[1])}]", _POSTFIX
        if kind == "unary":
            return self.unary(e)
        if kind == "binary":
            return self.binary(e)
        if kind == "conditional":
            test, a, b = e.operands
            return f"{self.operand(test, 3)} ? {self.operand(a, 2)} : {self.operand(b, 2)}", 2
        if kind == "array":
            return self.array(e)
        if kind == "call":
            return self.call(e)
        raise ValueError(f"Expression IR inattendue : {kind}")

    def operand(self, e: IRExpression, prec: int) -> str:
        code, own = self.code(e)
        return f"({code})" if own < prec else code

    def literal(self, e: IRExpression) -> tuple[str, int]:
        t = e.literal_type
        raw = e.raw
        if t == "bool":
            return raw, _PRIMARY
        if t == "string":
            return _java_string(raw), _PRIMARY
        if t == "char":
            return _java_string(raw, "'"), _PRIMARY
        if t in ("int", "long"):
            text = raw + ("L" if t == "long" else "")
            return text, _UNARY if raw.startswith("-") else _PRIMARY
        text = raw
        if t == "float":
            text += "f"
        return text, _UNARY if raw.startswith("-") else _PRIMARY

    def member(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator
        if op == "length":
            return f"{self.operand(e.operands[0], _POSTFIX)}.length", _POSTFIX
        if op == "const":
            text = e.callee or ""
            return text, _UNARY if text.startswith("-") else _PRIMARY
        name = java_field(e.raw)
        if op == "static":
            owner = e.callee or ""
            if owner == self.owner and name not in self.names:
                return name, _PRIMARY
            return f"{self.class_ref(owner)}.{name}", _POSTFIX
        target = e.operands[0]
        if e.literal_type == "implicit" and target.kind == "identifier" and target.operator == "this" and name not in self.names:
            return name, _PRIMARY
        return f"{self.operand(target, _POSTFIX)}.{name}", _POSTFIX

    def unary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        operand = e.operands[0]
        if op == "cast":
            target = self.type(e.value_type)
            source = operand.value_type
            if source is not None and self.type(source) == target:
                return self.code(operand)
            if operand.kind == "literal" and operand.literal_type in ("int", "long") and target in ("long", "float", "double"):
                suffix = {"long": "L", "float": ".0f", "double": ".0"}[target]  # the same value, exactly as the cast gives it
                return operand.raw + suffix, _UNARY if operand.raw.startswith("-") else _PRIMARY
            return f"({target}) {self.operand(operand, _UNARY)}", _UNARY
        if op in ("pre++", "pre--"):
            return f"{op[3:]}{self.operand(operand, _UNARY)}", _UNARY
        if op in ("post++", "post--"):
            return f"{self.operand(operand, _POSTFIX)}{op[4:]}", _POSTFIX
        inner = self.operand(operand, _UNARY)
        if op == "-" and inner.startswith("-"):
            inner = f"({inner})"
        return f"{op}{inner}", _UNARY

    def binary(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator or ""
        if op in ("===", "!=="):
            op = "==" if op == "===" else "!="
        prec = _PREC[op]
        left, right = e.operands
        right_prec = prec + 1
        return f"{self.operand(left, prec)} {op} {self.operand(right, right_prec)}", prec

    def array(self, e: IRExpression) -> tuple[str, int]:
        t = e.value_type
        assert t is not None
        if e.operator == "new":
            base = t
            depth = 0
            while base.name == "array":
                base = base.type_args[0]
                depth += 1
            sizes = "".join(f"[{self.expr(s)}]" for s in e.operands)
            return f"new {self.type(base)}{sizes}{'[]' * (depth - len(e.operands))}", _PRIMARY
        items = ", ".join(self.init_item(item) for item in e.operands)
        return f"new {self.type(t)} {{{items}}}", _PRIMARY

    def init_item(self, item: IRExpression) -> str:
        if item.kind == "array" and item.operator == "init":
            return "{" + ", ".join(self.init_item(i) for i in item.operands) + "}"
        return self.expr(item)

    def args(self, operands: tuple[IRExpression, ...] | list[IRExpression]) -> str:
        return ", ".join(self.expr(o) for o in operands)

    def call(self, e: IRExpression) -> tuple[str, int]:
        op = e.operator
        if op == "static":
            owner, _, name = (e.callee or "").partition("#")
            method = java_method(name)
            if owner == self.owner:
                return f"{method}({self.args(e.operands)})", _POSTFIX
            return f"{self.class_ref(owner)}.{method}({self.args(e.operands)})", _POSTFIX
        if op == "method":
            receiver, *rest = e.operands
            method = java_method(e.callee or "")
            if e.raw == "implicit":
                return f"{method}({self.args(rest)})", _POSTFIX
            return f"{self.operand(receiver, _POSTFIX)}.{method}({self.args(rest)})", _POSTFIX
        if op == "new":
            return self.new(e)
        if op == "concat":
            return self.concat(e.operands), _PREC["+"]
        if op == "api":
            return self.api(e)
        if op == "when":
            return self.when(e), _PRIMARY
        if op == "throw":
            return f"throw {self.expr(e.operands[0])}", 0
        if op in ("this_call", "super_call"):
            return self.expr_statement(e), _POSTFIX
        raise ValueError(f"Appel IR inattendu : {op}")

    def new(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        if callee in THROWN:
            args = list(e.operands)
            if callee == "System.ArgumentOutOfRangeException" and args:
                return f"DotNet.argumentOutOfRange({self.args(args)})", _POSTFIX
            if callee == "System.ArgumentException" and len(args) == 2:
                return f"new IllegalArgumentException(DotNet.withParam({self.args(args)}))", _POSTFIX
            return f"new {THROWN[callee]}({self.args(args)})", _POSTFIX
        return f"new {self.class_ref(callee)}({self.args(e.operands)})", _POSTFIX

    def concat(self, operands: tuple[IRExpression, ...]) -> str:
        parts = [self.operand(o, _PREC["+"] + 1) for o in operands]
        first_string = operands[0].value_type is not None and operands[0].value_type.name == "string"
        second_string = len(operands) > 1 and operands[1].value_type is not None and operands[1].value_type.name == "string"
        if not first_string and not second_string:
            parts.insert(0, '""')
        if len(parts) == 1:
            parts.insert(0, '""')
        return " + ".join(parts)

    def text(self, e: IRExpression) -> str:
        """A value appended to a string: its .NET text."""
        t = e.value_type
        if t is not None and t.name in ("f64", "f32", "bool"):
            return f"DotNet.str({self.expr(e)})"
        return self.expr(e)

    def when(self, e: IRExpression) -> str:
        subject, *branches = e.operands
        lines = []
        for branch in branches:
            holder, value = branch.operands
            body = self.expr(value)
            if branch.operator == "default":
                lines.append(f"default -> {body};")
            else:
                labels = ", ".join(self.label(label) for label in holder.operands)
                lines.append(f"case {labels} -> {body};")
        if not any(b.operator == "default" for b in branches):
            lines.append("default -> throw new IllegalStateException();")
        return f"switch ({self.expr(subject)}) {{\n{_indent(chr(10).join(lines))}\n}}"

    # -- library ---------------------------------------------------------------------------------
    def api(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        ops = list(e.operands)
        args = self.args(ops)
        t = e.value_type
        if callee.startswith("print."):
            stream = "System.err" if callee.startswith("print.e") else "System.out"
            method = callee.removeprefix("print.e") if callee.startswith("print.e") else callee.removeprefix("print.")
            return f"{stream}.{method}({args})", _POSTFIX
        if callee == "cs.str":
            return self.str_of(ops[0]), _POSTFIX
        if callee == "cs.format":
            value, spec = ops
            vt = value.value_type
            inner = self.expr(value)
            if vt is not None and vt.name == "char":
                inner = f"(int) {self.operand(value, _UNARY)}"
            return f"DotNet.format({inner}, {self.expr(spec)})", _POSTFIX
        if callee == "cs.round":
            return f"DotNet.round({args})", _POSTFIX
        if callee.startswith("cs.char"):
            return f"DotNet.{_CHAR_TESTS[callee.removeprefix('cs.char')]}({args})", _POSTFIX
        if callee == "cs.listGet":
            return self.unbox(f"DotNet.get({args})", t), _UNARY if self.boxed_read(t) else _POSTFIX
        if callee == "cs.listOf":
            self.imports.update({"java.util.ArrayList", "java.util.List"})
            if not ops:
                return "new ArrayList<>()", _POSTFIX
            assert t is not None
            return f"new ArrayList<{self.boxed(t.type_args[0])}>(List.of({args}))", _POSTFIX
        if callee == "cs.toArray":
            assert t is not None
            return f"DotNet.{_TO_ARRAY[self.type(t.type_args[0])]}({args})", _POSTFIX
        if callee == "cs.addAll":
            return f"{self.operand(ops[0], _POSTFIX)}.addAll({self.expr(ops[1])})", _POSTFIX
        if callee in ("cs.isPositiveInfinity", "cs.isNegativeInfinity"):
            sign = "POSITIVE" if "Positive" in callee else "NEGATIVE"
            return f"{self.operand(ops[0], 9)} == Double.{sign}_INFINITY", 8
        if callee == "cs.contains":
            receiver = self.operand(ops[0], _POSTFIX)
            if ops[1].value_type is not None and ops[1].value_type.name == "char":
                return f"{receiver}.indexOf({self.expr(ops[1])}) >= 0", 9
            return f"{receiver}.contains({self.expr(ops[1])})", _POSTFIX
        if callee in ("cs.startsWith", "cs.endsWith"):
            name = callee.removeprefix("cs.")
            if ops[1].value_type is not None and ops[1].value_type.name == "char":
                return f"DotNet.{name}({args})", _POSTFIX
            return f"{self.operand(ops[0], _POSTFIX)}.{name}({self.expr(ops[1])})", _POSTFIX
        if callee in ("cs.trim", "cs.trimStart", "cs.trimEnd", "cs.splitChars") and len(ops) == 1:
            return f"DotNet.{_DOTNET[callee]}({args})", _POSTFIX
        if callee in _DOTNET:
            return f"DotNet.{_DOTNET[callee]}({args})", _POSTFIX
        return self.java_api(callee, ops, t)

    def boxed_read(self, t: IRType | None) -> bool:
        return t is not None and t.name in _PRIMS

    def unbox(self, code: str, t: IRType | None) -> str:
        """A primitive read from a list (a boxed value in Java): unboxed, so that == compares values."""
        if self.boxed_read(t):
            assert t is not None
            return f"({_PRIMS[t.name]}) {code}"
        return code

    def str_of(self, value: IRExpression) -> str:
        vt = value.value_type
        name = vt.name if vt is not None else ""
        if name in ("f64", "f32", "bool"):
            return f"DotNet.str({self.expr(value)})"
        if name == "string":
            return self.expr(value)
        return f"String.valueOf({self.expr(value)})"

    def java_api(self, callee: str, ops: list[IRExpression], t: IRType | None) -> tuple[str, int]:
        """The api calls of the Java lowering that Java writes with its own library."""
        args = self.args(ops)
        head = callee.split(".", 1)[0]
        name = callee.split(".", 1)[1] if "." in callee else callee

        def recv() -> str:
            return self.operand(ops[0], _POSTFIX)

        def rest() -> str:
            return self.args(ops[1:])

        if head == "math":
            return f"Math.{name}({args})", _POSTFIX
        if callee == "list.new":
            self.imports.add("java.util.ArrayList")
            return f"new ArrayList<>({args})", _POSTFIX
        if callee == "list.add":
            return f"{recv()}.add({rest()})", _POSTFIX
        if callee == "list.size":
            return f"{recv()}.size()", _POSTFIX
        if callee == "list.clear":
            return f"{recv()}.clear()", _POSTFIX
        if callee == "list.reverse":
            self.imports.add("java.util.Collections")
            return f"Collections.reverse({args})", _POSTFIX
        if callee == "array.fill":
            self.imports.add("java.util.Arrays")
            return f"Arrays.fill({args})", _POSTFIX
        if callee == "string.length":
            return f"{recv()}.length()", _POSTFIX
        if callee == "string.charAt":
            return f"{recv()}.charAt({rest()})", _POSTFIX
        if callee in ("string.indexOf", "string.lastIndexOf"):
            return f"{recv()}.{name}({rest()})", _POSTFIX
        if callee in ("string.equals", "string.compareTo"):
            return f"{recv()}.{name}({rest()})", _POSTFIX
        if callee == "string.isEmpty":
            return f"{recv()}.isEmpty()", _POSTFIX
        if callee == "string.toCharArray":
            return f"{recv()}.toCharArray()", _POSTFIX
        if callee == "string.replace":
            return f"{recv()}.replace({rest()})", _POSTFIX
        if callee == "string.fromChars":
            return f"new String({args})", _POSTFIX
        if callee == "sb.new":
            return f"new StringBuilder({args})", _POSTFIX
        if callee == "sb.append":
            return f"{recv()}.append({rest()})", _POSTFIX
        if callee == "sb.length":
            return f"{recv()}.length()", _POSTFIX
        if callee == "sb.charAt":
            return f"{recv()}.charAt({rest()})", _POSTFIX
        if callee == "value.toString":
            vt = ops[0].value_type
            if vt is not None and vt.name in _PRIMS:
                return f"String.valueOf({args})", _POSTFIX
            return f"{recv()}.toString()", _POSTFIX
        if callee == "value.compare":
            vt = ops[0].value_type
            box = _BOXES.get(_PRIMS.get(vt.name, ""), "Integer") if vt is not None else "Integer"
            return f"{box}.compare({args})", _POSTFIX
        if callee in ("double.isNaN", "double.isInfinite", "double.isFinite"):
            return f"Double.{name}({args})", _POSTFIX
        if callee in ("char.toUpperCase", "char.toLowerCase"):
            return f"Character.{name}({args})", _POSTFIX
        raise ValueError(f"Appel de bibliothèque IR inattendu : {callee}")

    def warn(self, code: str, message: str) -> None:
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.WARNING, "java"))


def _java_subclass(child: str, parent: str) -> bool:
    current: str | None = child
    while current is not None:
        if current == parent:
            return True
        current = _JAVA_PARENTS.get(current)
    return False


def _widening(source: str, target: str) -> bool:
    order = ["byte", "short", "int", "long", "float", "double"]
    return source in order and target in order and order.index(source) < order.index(target)


def _group(s: IRStatement | None) -> list[IRStatement]:
    if s is None:
        return []
    if s.kind == "condition" and s.operator == "block" and s.condition_stmt is not None:
        return list(s.condition_stmt.consequent)
    return [s]


def _collect_locals(body: object, names: set[str]) -> None:
    """Java names of every local declared in a body (a field read with the same name is written `this.name`)."""
    if isinstance(body, (list, tuple)):
        for item in body:
            _collect_locals(item, names)
        return
    if not hasattr(body, "__dataclass_fields__"):
        return
    if isinstance(body, IRVariable):
        names.add(java_local(body.name))
    if isinstance(body, IRStatement) and body.loop_stmt is not None and body.loop_stmt.binding_name:
        names.add(java_local(body.loop_stmt.binding_name))
    if isinstance(body, IRStatement) and body.exception_stmt is not None and body.exception_stmt.binding_name:
        names.add(java_local(body.exception_stmt.binding_name))
    for name in body.__dataclass_fields__:  # type: ignore[attr-defined]
        if name in ("location", "value_type", "type_ref"):
            continue
        _collect_locals(getattr(body, name), names)


def _indent(text: str) -> str:
    return "\n".join(("    " + line) if line else line for line in text.split("\n"))
