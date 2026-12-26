"""Structured IR (from C or C++) -> Rust 2021. From Python, generate() hands the module to from_python.py.

The C and C++ front ends have already made every implicit rule explicit (conversions, promotions,
truth values, copies): this generator prints that IR with the Rust forms that keep its meaning.

- Signed integers: the operators of Rust check overflow (a panic, also in release builds of the
  generated Cargo project); in C an overflow is undefined behaviour. Unsigned integers wrap in C:
  `wrapping_add`, `wrapping_sub`, `wrapping_mul` and `wrapping_neg` do the same.
- An index is converted to `usize`; Rust checks the bounds (a panic) where C does not.
- An array parameter is a slice (`&[T]`, or `&mut [T]` when the function writes through it).
- A global variable that a function writes is a thread-local `Cell`; one that no function writes
  is a `static`; a constant is a `const`.
- `printf` becomes `print!`: the formats the front end accepts have the same text in Rust.
- `main` returns its code through `std::process::exit`, after the standard output is flushed.
- C++: a reference parameter is `&mut T` or `&T`, std::vector<T> is `Vec<T>`, a structure is a
  `struct` with an `impl` (its constructor is `new`, its methods take `&self` or `&mut self`), and
  `std::cout << x` of a floating-point value prints through `fmt_g`, the %g format of the stream.
"""

from __future__ import annotations

import posixpath
import re

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation
from engine.ir.schema import IRClass, IRExpression, IRFunction, IRLoop, IRMethod, IRModule, IRStatement, IRType

INDENT = "    "
KEYWORDS = frozenset({
    "as", "break", "const", "continue", "else", "enum", "extern", "false", "fn", "for", "if", "impl", "in", "let", "loop",
    "match", "mod", "move", "mut", "pub", "ref", "return", "static", "struct", "trait", "true", "type", "unsafe", "use",
    "where", "while", "async", "await", "dyn", "abstract", "become", "box", "do", "final", "macro", "override", "priv",
    "typeof", "unsized", "virtual", "yield", "try", "gen",
})
RESERVED = frozenset({"self", "Self", "super", "crate", "Some", "None", "Ok", "Err", "_"})
_SIGNED = {"i8", "i16", "i32", "i64"}
_UNSIGNED = {"u8", "u16", "u32", "u64", "usize"}
_WRAPPING = {"+": "wrapping_add", "-": "wrapping_sub", "*": "wrapping_mul"}
_LIMITS = {
    "INT_MAX": "i32::MAX", "INT_MIN": "i32::MIN", "UINT_MAX": "u32::MAX", "LONG_MAX": "i64::MAX", "LONG_MIN": "i64::MIN",
    "ULONG_MAX": "u64::MAX", "LLONG_MAX": "i64::MAX", "LLONG_MIN": "i64::MIN", "ULLONG_MAX": "u64::MAX",
    "SHRT_MAX": "i16::MAX as i32", "SHRT_MIN": "i16::MIN as i32", "USHRT_MAX": "u16::MAX as i32",
    "CHAR_MAX": "i8::MAX as i32", "CHAR_MIN": "i8::MIN as i32", "SCHAR_MAX": "i8::MAX as i32", "SCHAR_MIN": "i8::MIN as i32",
    "UCHAR_MAX": "u8::MAX as i32", "CHAR_BIT": "8",
}
_MATH_METHOD = {
    "sqrt": "sqrt", "fabs": "abs", "floor": "floor", "ceil": "ceil", "round": "round", "trunc": "trunc", "exp": "exp",
    "log": "ln", "log10": "log10", "log2": "log2", "sin": "sin", "cos": "cos", "tan": "tan", "asin": "asin",
    "acos": "acos", "atan": "atan", "sinh": "sinh", "cosh": "cosh", "tanh": "tanh", "cbrt": "cbrt", "pow": "powf",
    "atan2": "atan2", "hypot": "hypot", "fmin": "min", "fmax": "max", "abs": "abs",
}
# Binding power of the Rust operators; a higher number binds tighter.
_PRECEDENCE = {
    "||": 1, "&&": 2, "==": 3, "!=": 3, "<": 3, ">": 3, "<=": 3, ">=": 3, "|": 4, "^": 5, "&": 6, "<<": 7, ">>": 7,
    "+": 8, "-": 8, "*": 9, "/": 9, "%": 9,
}
_AS, _UNARY, _ATOM = 10, 11, 12
EXIT_HELPER = (
    "/// Quitte le programme comme exit en C : la sortie standard est vidée d'abord.\n"
    "fn exit(code: i32) -> ! {\n"
    "    use std::io::Write;\n"
    "    let _ = std::io::stdout().flush();\n"
    "    std::process::exit(code)\n"
    "}"
)
PUT_BYTE_HELPER = (
    "/// Écrit un octet tel quel sur la sortie standard, comme putchar en C ou std::cout << c en C++.\n"
    "fn put_byte(byte: u8) {\n"
    "    use std::io::Write;\n"
    "    let _ = std::io::stdout().write_all(&[byte]);\n"
    "}"
)
FMT_G_HELPER = (
    "/// Écrit un nombre décimal comme le flux de sortie du C++ (format %g : 6 chiffres significatifs).\n"
    "fn fmt_g(x: f64) -> String {\n"
    "    if x.is_nan() {\n"
    "        return if x.is_sign_negative() { \"-nan\" } else { \"nan\" }.to_string();\n"
    "    }\n"
    "    if x.is_infinite() {\n"
    "        return if x < 0.0 { \"-inf\" } else { \"inf\" }.to_string();\n"
    "    }\n"
    "    if x == 0.0 {\n"
    "        return if x.is_sign_negative() { \"-0\" } else { \"0\" }.to_string();\n"
    "    }\n"
    "    fn trim(text: &str) -> &str {\n"
    "        if text.contains('.') { text.trim_end_matches('0').trim_end_matches('.') } else { text }\n"
    "    }\n"
    "    let scientific = format!(\"{:.5e}\", x);\n"
    "    let (mantissa, exponent) = scientific.split_once('e').expect(\"exposant\");\n"
    "    let exponent: i32 = exponent.parse().expect(\"exposant\");\n"
    "    if exponent < -4 || exponent >= 6 {\n"
    "        let sign = if exponent < 0 { '-' } else { '+' };\n"
    "        format!(\"{}e{}{:02}\", trim(mantissa), sign, exponent.abs())\n"
    "    } else {\n"
    "        trim(&format!(\"{:.*}\", (5 - exponent) as usize, x)).to_string()\n"
    "    }\n"
    "}"
)


def rust_name(name: str) -> str:
    return f"r#{name}" if name in KEYWORDS else name


def module_path(target: str) -> str:
    """`src/geo/shapes.rs` -> `geo::shapes`."""
    path = target.removeprefix("src/").removesuffix(".rs")
    return "::".join(rust_name(part) for part in path.split("/"))


class _Loop:
    def __init__(self, label: str | None, update: list[str] | None, body_label: str | None) -> None:
        self.label, self.update, self.body_label = label, update, body_label


class RustGenerator:
    def __init__(self, standalone: bool = True) -> None:
        # standalone (Python only): a file translated alone carries its own module pyrt; a project shares src/pyrt.rs
        self.standalone = standalone
        self.diagnostics: list[Diagnostic] = []
        self.cells: set[str] = set()
        self.loops: list[_Loop] = []
        self.labels = 0
        self.needs_exit = False
        self.function: IRFunction | IRMethod | None = None
        self.mutable: set[str] = set()
        self.needs_fmt_g = False
        self.needs_put_byte = False
        self.in_method = False  # `this` is `self` (a method), or a local variable (a constructor)
        self.in_ctor = False

    # -- diagnostics ---------------------------------------------------------------------
    def refuse(self, code: str, message: str, location: SourceLocation | None = None) -> None:
        self.diagnostics.append(Diagnostic(code, message, DiagnosticSeverity.ERROR, "rust", location))

    # -- module ----------------------------------------------------------------------------
    def generate(self, module: IRModule) -> tuple[str, list[Diagnostic]]:
        self.diagnostics = []
        if module.provenance.source_language == "python":  # Python semantics: another generator, with the pyrt runtime
            from .from_python import PythonRustGenerator

            return PythonRustGenerator(standalone=self.standalone).generate(module)
        if module.provenance.source_language not in ("c", "cpp"):
            self.refuse("TARGET_UNSUPPORTED", "Rust n'est une cible que depuis le C, le C++ et Python.")
            return "", self.diagnostics
        self.needs_fmt_g = self.needs_put_byte = False
        self.cells = {v.name for v in module.variables if v.mutable}
        lines: list[str] = []
        names = [f.name for f in module.functions] + [c.name for c in module.constants] + [v.name for v in module.variables] \
            + [c.name for c in module.classes]
        for name in names:
            self.check_name(name, None)
        bodies: list[IRFunction | IRMethod] = [*module.functions, *(m for c in module.classes for m in c.methods)]
        fields = [f.name for c in module.classes for f in c.fields]
        if any(not _snake(f.name) for f in bodies) or any(_local_names_not_snake(f) for f in bodies) or any(not _snake(n) for n in fields):
            lines.append("#![allow(non_snake_case)]")
        if any(not _upper(n) for n in [c.name for c in module.constants] + [v.name for v in module.variables]):
            lines.append("#![allow(non_upper_case_globals)]")
        if any(not re.fullmatch(r"[A-Z][A-Za-z0-9]*", c.name) for c in module.classes):
            lines.append("#![allow(non_camel_case_types)]")
        if lines:
            lines.append("")
        for comment in module.comments:
            for part in comment.strip().splitlines():
                text = part.strip().lstrip("*").strip()
                if text:
                    lines.append(f"// {text}")
        if module.comments:
            lines.append("")
        uses = []
        for imp in module.imports:
            if not imp.target_specifier:
                self.refuse("IMPORT_UNRESOLVED", f"Import '{imp.source}' non résolu.")
                continue
            names_used = sorted(rust_name(b.name) for b in imp.bindings)
            if not names_used:
                continue
            listed = names_used[0] if len(names_used) == 1 else "{" + ", ".join(names_used) + "}"
            uses.append(f"use {imp.target_specifier}::{listed};")
        if uses:
            lines += [*uses, ""]
        blocks: list[str] = []
        for constant in module.constants:
            blocks.append(f"const {rust_name(constant.name)}: {self.type(constant.type_ref)} = {self.expr(constant.value, anchored=True)};")
        statics = [v for v in module.variables if not v.mutable]
        for variable in statics:
            assert variable.initializer is not None
            blocks.append(f"static {rust_name(variable.name)}: {self.type(variable.type_ref)} = {self.expr(variable.initializer, anchored=True)};")
        cells = [v for v in module.variables if v.mutable]
        if cells:
            inner = []
            for variable in cells:
                assert variable.initializer is not None
                kind = self.type(variable.type_ref)
                value = self.expr(variable.initializer, anchored=True)
                inner.append(f"{INDENT}static {rust_name(variable.name)}: std::cell::Cell<{kind}> = const {{ std::cell::Cell::new({value}) }};")
            blocks.append("thread_local! {\n" + "\n".join(inner) + "\n}")
        if blocks:
            lines += ["\n".join(blocks), ""]
        functions = [self.struct_code(c) for c in module.classes]
        functions += [self.function_code(f) for f in module.functions]
        if self.needs_exit:
            if any(f.name == "exit" for f in module.functions):
                self.refuse("RESERVED_NAME", "Une fonction nommée exit empêche la traduction de la sortie du programme.")
            functions.append(EXIT_HELPER)
        if self.needs_fmt_g:
            if any(f.name == "fmt_g" for f in module.functions):
                self.refuse("RESERVED_NAME", "Une fonction nommée fmt_g empêche la traduction de l'affichage des nombres décimaux.")
            functions.append(FMT_G_HELPER)
        if self.needs_put_byte:
            if any(f.name == "put_byte" for f in module.functions):
                self.refuse("RESERVED_NAME", "Une fonction nommée put_byte empêche la traduction de l'affichage des caractères.")
            functions.append(PUT_BYTE_HELPER)
        lines.append("\n\n".join(functions))
        return "\n".join(lines).rstrip() + "\n", self.diagnostics

    def check_name(self, name: str, location: SourceLocation | None) -> None:
        if name in RESERVED:
            self.refuse("RESERVED_NAME", f"'{name}' est un mot réservé en Rust : renommez cet élément.", location)

    # -- types -------------------------------------------------------------------------------
    def type(self, ref: IRType | None) -> str:
        if ref is None:
            return "()"
        if ref.name == "array":
            element = self.type(ref.type_args[0])
            if len(ref.type_args) > 1:
                return f"[{element}; {self.size(ref.type_args[1])}]"
            return f"&mut [{element}]" if ref.id == "type:slice_mut" else f"&[{element}]"
        if ref.name == "void":
            return "()"
        if ref.name == "ref" and ref.type_args:
            return f"{'&mut ' if ref.id == 'type:ref_mut' else '&'}{self.type(ref.type_args[0])}"
        if ref.name == "vec" and ref.type_args:
            return f"Vec<{self.type(ref.type_args[0])}>"
        return ref.name

    def size(self, ref: IRType) -> str:
        return ref.name if ref.name.isdigit() else f"{rust_name(ref.name)} as usize"

    # -- functions -----------------------------------------------------------------------------
    def struct_code(self, cls: IRClass) -> str:
        """A C++ structure: `struct` with its public fields, then `impl` with its constructor and methods."""
        self.check_name(cls.name, cls.location)
        derives = ", ".join(t.name for t in cls.base_types)
        doc = [f"/// {line.strip().lstrip('*').strip()}" for line in (cls.docstring or "").splitlines() if line.strip().lstrip("*").strip()]
        lines = [*doc, f"#[derive({derives})]" if derives else "", f"pub struct {cls.name} {{"]
        for item in cls.fields:
            self.check_name(item.name, item.location)
            lines.append(f"{INDENT}pub {rust_name(item.name)}: {self.type(item.type_ref)},")
        lines.append("}")
        code = "\n".join(line for line in lines if line)
        if not cls.methods:
            return code
        methods = []
        for method in cls.methods:
            methods.append("\n".join(INDENT + line if line else "" for line in self.function_code(method).split("\n")))
        return code + f"\n\nimpl {cls.name} {{\n" + "\n\n".join(methods) + "\n}"

    def function_code(self, function: IRFunction | IRMethod) -> str:
        self.function = function
        self.loops, self.labels = [], 0
        self.in_method = isinstance(function, IRMethod) and bool(function.parameters) and function.parameters[0].name == "self"
        self.in_ctor = isinstance(function, IRMethod) and function.is_static
        self.mutable = _assigned(function.body) - _assigned_once(function.body)
        params = []
        for param in function.parameters:
            if self.in_method and param is function.parameters[0]:
                params.append("&mut self" if param.type_ref is not None and param.type_ref.id == "type:ref_mut" else "&self")
                continue
            self.check_name(param.name, param.location)
            plain = param.type_ref is not None and param.type_ref.name not in ("array", "ref")
            prefix = "mut " if param.name in self.mutable and plain else ""
            params.append(f"{prefix}{rust_name(param.name)}: {self.type(param.type_ref)}")
        is_main = function.name == "main" and isinstance(function, IRFunction)
        returns = "" if is_main or function.return_type is None or function.return_type.name == "void" else f" -> {self.type(function.return_type)}"
        if isinstance(function, IRMethod):
            visibility, docstring = "pub ", None
        else:
            visibility, docstring = ("pub " if function.exported or is_main else ""), function.docstring
        doc = [f"/// {line.strip().lstrip('*').strip()}" for line in (docstring or "").splitlines() if line.strip().lstrip("*").strip()]
        body = self.block(function.body, 1, tail=True)
        if self.in_ctor and _falls_through(function.body):
            body.append(f"{INDENT}this")
        self.function = None
        self.in_method = self.in_ctor = False
        return "\n".join([*doc, f"{visibility}fn {rust_name(function.name)}({', '.join(params)}){returns} {{", *body, "}"])

    # -- statements ------------------------------------------------------------------------------
    def block(self, statements: tuple[IRStatement, ...], depth: int, tail: bool = False) -> list[str]:
        lines: list[str] = []
        for number, stmt in enumerate(statements):
            last = number == len(statements) - 1
            lines += self.statement(stmt, depth, tail and last)
        return lines

    def statement(self, stmt: IRStatement, depth: int, tail: bool = False) -> list[str]:
        pad = INDENT * depth
        kind = stmt.kind
        if kind == "declaration" and stmt.variable_decl is not None:
            variable = stmt.variable_decl
            self.check_name(variable.name, variable.location)
            mutable = "mut " if variable.name in self.mutable else ""
            kind_text = self.type(variable.type_ref)
            if variable.initializer is None:
                return [f"{pad}let {mutable}{rust_name(variable.name)}: {kind_text};"]
            return [f"{pad}let {mutable}{rust_name(variable.name)}: {kind_text} = {self.expr(variable.initializer, anchored=True)};"]
        if kind == "assignment":
            return [pad + self.assignment(stmt) + ";"]
        if kind == "expression" and stmt.expression is not None:
            return [f"{pad}{self.expr(stmt.expression, anchored=True)};"]
        if kind == "return" and stmt.return_stmt is not None:
            return self.return_statement(stmt, pad, tail)
        if kind == "condition" and stmt.condition_stmt is not None:
            return self.condition(stmt, depth)
        if kind == "loop" and stmt.loop_stmt is not None:
            return self.loop(stmt.loop_stmt, depth)
        if kind in ("break", "continue"):
            return [pad + line for line in self.jump(kind)]
        if kind == "comment":
            return [f"{pad}// {stmt.text or ''}"]
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Instruction '{kind}' non traduite en Rust.", stmt.location)
        return []

    def return_statement(self, stmt: IRStatement, pad: str, tail: bool) -> list[str]:
        assert stmt.return_stmt is not None
        value = stmt.return_stmt.value
        assert self.function is not None
        if self.in_ctor:
            return [f"{pad}return this;"]
        if self.function.name == "main" and isinstance(self.function, IRFunction):
            if value is not None and value.kind == "literal" and value.raw == "0":
                return [] if tail else [f"{pad}return;"]
            self.needs_exit = True
            return [f"{pad}exit({self.expr(value, anchored=True) if value is not None else '0'});"]
        if value is None:
            return [] if tail else [f"{pad}return;"]
        code = self.expr(value, anchored=True)
        return [f"{pad}{code}"] if tail else [f"{pad}return {code};"]

    def assignment(self, stmt: IRStatement) -> str:
        assert stmt.target is not None and stmt.expression is not None
        op = stmt.operator or "="
        target = stmt.target
        value = self.expr(stmt.expression, anchored=True)
        if target.kind == "identifier" and target.raw in self.cells and not self.is_local(target.raw):
            name = rust_name(target.raw)
            if op == "=":
                return f"{name}.set({value})"
            inner = self.expr(stmt.expression, parent=_PRECEDENCE[op[:-1]], right=True, anchored=True)
            return f"{name}.set({name}.get() {op[:-1]} {inner})"
        return f"{self.place(target)} {op} {value}"

    def place(self, target: IRExpression) -> str:
        if target.kind == "identifier":
            return rust_name(target.raw)
        return self.expr(target)

    def condition(self, stmt: IRStatement, depth: int) -> list[str]:
        branch = stmt.condition_stmt
        assert branch is not None
        pad = INDENT * depth
        if branch.id.startswith("block_") and not branch.alternate:
            return [f"{pad}{{", *self.block(branch.consequent, depth + 1), f"{pad}}}"]
        lines = [f"{pad}if {self.expr(branch.test, anchored=True)} {{", *self.block(branch.consequent, depth + 1)]
        alternate = branch.alternate
        while len(alternate) == 1 and alternate[0].kind == "condition" and alternate[0].condition_stmt is not None \
                and not alternate[0].condition_stmt.id.startswith("block_"):
            nested = alternate[0].condition_stmt
            lines += [f"{pad}}} else if {self.expr(nested.test, anchored=True)} {{", *self.block(nested.consequent, depth + 1)]
            alternate = nested.alternate
        if alternate:
            lines += [f"{pad}}} else {{", *self.block(alternate, depth + 1)]
        lines.append(f"{pad}}}")
        return lines

    # -- loops -----------------------------------------------------------------------------------------
    def jump(self, kind: str) -> list[str]:
        loop = self.loops[-1] if self.loops else None
        if loop is None:
            return [f"{kind};"]
        if kind == "break":
            return [f"break {loop.label};" if loop.label else "break;"]
        if loop.body_label:  # do ... while: continue goes to the test, after the body
            return [f"break {loop.body_label};"]
        if loop.update:
            return [*loop.update, f"continue {loop.label};" if loop.label else "continue;"]
        return [f"continue {loop.label};" if loop.label else "continue;"]

    def loop(self, loop: IRLoop, depth: int) -> list[str]:
        pad = INDENT * depth
        if loop.loop_kind == "while":
            assert loop.condition is not None
            head = "loop" if _is_true(loop.condition) else f"while {self.expr(loop.condition, anchored=True)}"
            self.loops.append(_Loop(None, None, None))
            body = self.block(loop.body, depth + 1)
            self.loops.pop()
            return [f"{pad}{head} {{", *body, f"{pad}}}"]
        if loop.loop_kind == "do_while":
            assert loop.condition is not None
            needs = _jumps(loop.body, "continue")
            label = self.label() if needs and _jumps(loop.body, "break") else None
            body_label = self.label() if needs else None
            self.loops.append(_Loop(label, None, body_label))
            body = self.block(loop.body, depth + 2 if needs else depth + 1)
            self.loops.pop()
            test = f"{pad}{INDENT}if !{self.expr(loop.condition, parent=_UNARY)} {{\n{pad}{INDENT * 2}break;\n{pad}{INDENT}}}"
            if _is_true(loop.condition):
                test = ""
            if needs:
                head = f"{label}: loop" if label else "loop"
                lines = [f"{pad}{head} {{", f"{pad}{INDENT}{body_label}: {{", *body, f"{pad}{INDENT}}}"]
            else:
                lines = [f"{pad}loop {{", *body]
            if test:
                lines += test.split("\n")
            return [*lines, f"{pad}}}"]
        if loop.loop_kind == "foreach":
            return self.foreach(loop, depth)
        return self.for_loop(loop, depth)

    def foreach(self, loop: IRLoop, depth: int) -> list[str]:
        """C++ range-based for: over copies, clones, shared or modifiable references of the elements."""
        pad = INDENT * depth
        assert loop.iterable is not None and loop.binding_name is not None
        mode = loop.iterable.operator or "iter_copied"
        container = self.receiver(_strip_deref(loop.iterable.operands[0]))
        method = {"iter_copied": "iter().copied()", "iter_cloned": "iter().cloned()", "iter": "iter()", "iter_mut": "iter_mut()"}[mode]
        self.loops.append(_Loop(None, None, None))
        body = self.block(loop.body, depth + 1)
        self.loops.pop()
        name = loop.binding_name
        prefix = "mut " if name in self.mutable and mode in ("iter_copied", "iter_cloned") else ""
        return [f"{pad}for {prefix}{rust_name(name)} in {container}.{method} {{", *body, f"{pad}}}"]

    def for_loop(self, loop: IRLoop, depth: int) -> list[str]:
        pad = INDENT * depth
        ranged = self.as_range(loop)
        if ranged is not None:
            name, bounds = ranged
            self.loops.append(_Loop(None, None, None))
            body = self.block(loop.body, depth + 1)
            self.loops.pop()
            return [f"{pad}for {rust_name(name)} in {bounds} {{", *body, f"{pad}}}"]
        init = _flatten(loop.init_stmt)
        declares = any(s.kind == "declaration" for s in init)
        inner = depth + 1 if declares else depth
        ipad = INDENT * inner
        lines = [f"{pad}{{"] if declares else []
        for stmt in init:
            lines += self.statement(stmt, inner)
        update = [line.strip() for s in _flatten(loop.update_stmt) for line in self.statement(s, 0)]
        self.loops.append(_Loop(None, update if update else None, None))
        body = self.block(loop.body, inner + 1)
        self.loops.pop()
        head = "loop" if loop.condition is None or _is_true(loop.condition) else f"while {self.expr(loop.condition, anchored=True)}"
        lines += [f"{ipad}{head} {{", *body, *[f"{ipad}{INDENT}{u}" for u in update], f"{ipad}}}"]
        if declares:
            lines.append(f"{pad}}}")
        return lines

    def as_range(self, loop: IRLoop) -> tuple[str, str] | None:
        """`for (int i = a; i < b; i++)` -> `for i in a..b`, when the body changes neither i nor b."""
        init, test, update = loop.init_stmt, loop.condition, loop.update_stmt
        if init is None or test is None or update is None or init.kind != "declaration" or init.variable_decl is None:
            return None
        variable = init.variable_decl
        if variable.initializer is None or variable.type_ref is None or variable.type_ref.name not in _SIGNED | _UNSIGNED:
            return None
        name = variable.name
        if test.kind != "binary" or test.operator not in ("<", "<=", ">", ">=") or len(test.operands) != 2:
            return None
        left, bound = test.operands
        if left.kind != "identifier" or left.raw != name or _type_name(bound) != variable.type_ref.name:
            return None
        if update.kind != "assignment" or update.target is None or update.target.kind != "identifier" or update.target.raw != name:
            return None
        step = update.expression
        if step is None or step.kind != "literal" or step.raw != "1":
            return None
        ascending = test.operator in ("<", "<=")
        if update.operator != ("+=" if ascending else "-="):
            return None
        changed = _assigned(loop.body)
        if name in changed or _identifiers(bound) & changed or _has_call(bound):
            return None
        start = self.expr(variable.initializer, parent=1, anchored=True)
        if ascending:
            end = self.expr(bound, parent=1, anchored=True)
            return name, f"{start}..{'=' if test.operator == '<=' else ''}{end}"
        low = self.expr(bound, parent=1, anchored=True)
        if test.operator == ">":
            low = f"{self.expr(bound, parent=8, anchored=True)} + 1"
        return name, f"({low}..={start}).rev()"

    def label(self) -> str:
        self.labels += 1
        return f"'l{self.labels}"

    def is_local(self, name: str) -> bool:
        return self.function is not None and name in _declared(self.function)

    # -- expressions ------------------------------------------------------------------------------------
    def expr(self, expr: IRExpression, parent: int = 0, right: bool = False, anchored: bool = False) -> str:
        code, own = self.code(expr, anchored)
        if own < parent or own == parent and (right or 3 == own) and own < _AS:
            return f"({code})"
        return code

    def code(self, expr: IRExpression, anchored: bool) -> tuple[str, int]:
        kind = expr.kind
        if kind == "literal":
            return self.literal(expr, anchored)
        if kind == "identifier":
            name = expr.raw
            if name == "this" and self.in_method:
                return "self", _ATOM
            if name in self.cells and not self.is_local(name):
                return f"{rust_name(name)}.get()", _ATOM
            return rust_name(name), _ATOM
        if kind == "member":
            base = expr.operands[0].raw if expr.operands else ""
            if base == "limits" and expr.raw in _LIMITS:
                text = _LIMITS[expr.raw]
                return text, _AS if " as " in text else _ATOM
            if base == "math" and expr.raw in ("M_PI", "M_E"):
                return f"std::f64::consts::{'PI' if expr.raw == 'M_PI' else 'E'}", _ATOM
            if expr.operator == "field" and expr.operands:  # C++: a field of a structure
                return f"{self.receiver(_strip_deref(expr.operands[0]))}.{rust_name(expr.raw)}", _ATOM
            self.refuse("UNSUPPORTED_CONSTRUCT", f"Membre '{base}.{expr.raw}' non traduit en Rust.", expr.location)
            return expr.raw, _ATOM
        if kind == "binary":
            return self.binary(expr, anchored)
        if kind == "unary":
            return self.unary(expr, anchored)
        if kind == "conditional":
            test, then, other = expr.operands
            return (f"if {self.expr(test, anchored=True)} {{ {self.expr(then, anchored=anchored)} }} "
                    f"else {{ {self.expr(other, anchored=anchored)} }}"), 0
        if kind == "index":
            array, position = expr.operands
            return f"{self.receiver(_strip_deref(array))}[{self.index(position)}]", _ATOM
        if kind == "call":
            return self.call(expr), _ATOM
        if kind == "array":
            if expr.operator == "vec":
                if not expr.operands:
                    return "Vec::new()", _ATOM
                return "vec![" + ", ".join(self.expr(o, anchored=True) for o in expr.operands) + "]", _ATOM
            if expr.operator == "vec_fill":
                fill, count = expr.operands
                return f"vec![{self.expr(fill, anchored=True)}; {self.expr(count, anchored=True)}]", _ATOM
            if expr.operator == "struct":
                names = (expr.callee or "").split(",") if expr.callee else []
                fields = ", ".join(f"{rust_name(n)}: {self.expr(v, anchored=True)}" for n, v in zip(names, expr.operands, strict=True))
                return f"{expr.raw} {{ {fields} }}" if fields else f"{expr.raw} {{}}", _ATOM
            if expr.operator == "fill":
                assert expr.value_type is not None
                return f"[{self.expr(expr.operands[0], anchored=anchored)}; {self.size(expr.value_type.type_args[1])}]", _ATOM
            return "[" + ", ".join(self.expr(o, anchored=anchored) for o in expr.operands) + "]", _ATOM
        self.refuse("UNSUPPORTED_CONSTRUCT", f"Expression '{kind}' non traduite en Rust.", expr.location)
        return "()", _ATOM

    def literal(self, expr: IRExpression, anchored: bool) -> tuple[str, int]:
        kind = _type_name(expr)
        if expr.literal_type == "bool":
            return expr.raw, _ATOM
        if expr.literal_type == "char":
            byte = _byte(expr.raw)
            return (byte, _ATOM) if kind == "u8" else (f"{byte} as {kind}", _AS)
        if expr.literal_type == "float":
            text = expr.raw
            if "e" not in text and "." not in text and "inf" not in text and "nan" not in text:
                text += ".0"
            if not anchored:
                text = f"{text}_{kind}"
            return text, _UNARY if text.startswith("-") else _ATOM
        text = expr.raw
        if not anchored and kind != "i32":
            text = f"{text}_{kind}"
        return text, _UNARY if text.startswith("-") else _ATOM

    def index(self, index: IRExpression) -> str:
        if index.kind == "literal" and index.literal_type == "int" and not index.raw.startswith("-"):
            return index.raw
        if _type_name(index) == "usize":
            return self.expr(index, anchored=True)
        return f"{self.expr(index, _AS)} as usize"

    def binary(self, expr: IRExpression, anchored: bool) -> tuple[str, int]:
        op = expr.operator or ""
        left, right = expr.operands
        kind = _type_name(expr)
        # Literal operands take their type from the other side; two literals need their own type.
        if op in _WRAPPING and kind in _UNSIGNED:
            receiver = self.receiver(left)
            return f"{receiver}.{_WRAPPING[op]}({self.expr(right, anchored=True)})", _ATOM
        level = _PRECEDENCE[op]
        concrete = not _is_literal(left) or not _is_literal(right)
        if op in ("<<", ">>"):  # the result has the type of the left operand alone
            a = self.expr(left, level, anchored=False)
            b = self.expr(right, level, right=True, anchored=True)
        else:
            anchor = concrete or anchored and op not in _COMPARISON and op not in ("&&", "||")
            a = self.expr(left, level, anchored=anchor)
            b = self.expr(right, level, right=True, anchored=anchor)
        if left.kind == "unary" and left.operator == "as" and not a.startswith("("):
            a = f"({a})"
        if right.kind == "unary" and right.operator == "as" and not b.startswith("("):
            b = f"({b})"
        return f"{a} {op} {b}", level

    def receiver(self, expr: IRExpression) -> str:
        """An expression followed by `.method()`: a literal keeps its type, anything else is grouped."""
        code, level = self.code(expr, anchored=False)
        if expr.kind == "literal" and expr.literal_type == "int" and "_" not in code:
            code = f"{code}_{_type_name(expr)}"  # `(-4_i32).abs()`: a method needs the type of the literal
        if level < _ATOM or code.startswith("-"):
            return f"({code})"
        return code

    def unary(self, expr: IRExpression, anchored: bool) -> tuple[str, int]:
        op = expr.operator or ""
        operand = expr.operands[0]
        kind = _type_name(expr)
        if op == "as":
            if _type_name(operand) == "bool" and kind not in _SIGNED | _UNSIGNED:
                return f"{self.expr(operand, _AS)} as i32 as {kind}", _AS
            if operand.kind == "literal" and operand.literal_type in ("int", "float") and _type_name(operand) == kind:
                return self.code(operand, anchored)
            return f"{self.expr(operand, _AS)} as {kind}", _AS
        if op in ("&", "&mut"):
            if operand.value_type is not None and operand.value_type.id.startswith("type:slice"):
                return self.expr(operand, _ATOM), _ATOM
            if operand.kind == "unary" and operand.operator == "*":
                return self.expr(operand.operands[0], _ATOM), _ATOM  # a reference passed on
            return f"{'&mut ' if op == '&mut' else '&'}{self.expr(operand, _UNARY)}", _UNARY
        if op == "*":
            return f"*{self.expr(operand, _UNARY)}", _UNARY
        if op == "clone":
            return f"{self.receiver(_strip_deref(operand))}.clone()", _ATOM
        if op == "-" and kind in _UNSIGNED:
            return f"{self.receiver(operand)}.wrapping_neg()", _ATOM
        symbol = {"-": "-", "~": "!", "!": "!"}[op]
        inner = self.expr(operand, _UNARY, anchored=anchored)
        if symbol == "-" and inner.startswith("-"):
            inner = f"({inner})"
        if operand.kind == "unary" and operand.operator == "as":
            inner = f"({inner})" if not inner.startswith("(") else inner
        return f"{symbol}{inner}", _UNARY

    def call(self, expr: IRExpression) -> str:
        callee = expr.callee or ""
        args = list(expr.operands[1:])
        if callee in ("io.print", "io.eprint"):
            return self.print(args, "e" if callee == "io.eprint" else "")
        if expr.operands and expr.operands[0].kind == "member" and expr.operands[0].operator in ("vec", "method"):
            return self.method_call(expr)  # C++: a method of std::vector or of a structure
        if callee == "std.swap":
            return f"std::mem::swap({self.expr(args[0], anchored=True)}, {self.expr(args[1], anchored=True)})"
        if callee in ("std.min", "std.max"):
            return f"std::cmp::{callee[4:]}({self.expr(args[0], anchored=True)}, {self.expr(args[1], anchored=True)})"
        if callee == "process.exit":
            self.needs_exit = True
            return f"exit({self.expr(args[0], anchored=True)})"
        if callee.startswith("math."):
            name = callee.removeprefix("math.")
            method = _MATH_METHOD.get(name)
            if name == "fmod":
                return f"{self.expr(args[0], 9, anchored=True)} % {self.expr(args[1], 9, right=True, anchored=True)}"
            if method is None:
                self.refuse("UNSUPPORTED_CONSTRUCT", f"Fonction {name} non traduite en Rust.", expr.location)
                return "()"
            rest = ", ".join(self.expr(a, anchored=True) for a in args[1:])
            return f"{self.receiver(args[0])}.{method}({rest})"
        if callee.endswith(".len") and expr.operands[0].kind == "member":
            base = expr.operands[0].operands[0]
            return f"{self.expr(base, _ATOM)}.len()"
        return f"{rust_name(callee)}({', '.join(self.expr(a, anchored=True) for a in args)})"

    def method_call(self, expr: IRExpression) -> str:
        """A method of std::vector (its member is marked "vec") or of a structure (marked "method")."""
        target = expr.operands[0]
        receiver = self.receiver(_strip_deref(target.operands[0]))
        args = [self.expr(a, anchored=True) for a in expr.operands[1:]]
        name = target.raw
        if target.operator == "method":
            return f"{receiver}.{rust_name(name)}({', '.join(args)})"
        if name in ("last", "first"):
            return f'*{receiver}.{name}().expect("vecteur vide")'
        if name == "pop":
            return f'{receiver}.pop().expect("vecteur vide")'
        if name == "sort_float":
            return f'{receiver}.sort_by(|a, b| a.partial_cmp(b).expect("NaN dans le tri"))'
        return f"{receiver}.{name}({', '.join(args)})"

    def print(self, pieces: list[IRExpression], stream: str = "") -> str:
        """print! (eprint! for stderr). A character computed at run time is written as a raw byte, as C and C++
        do: print! would write a byte above 127 as a two-byte UTF-8 character."""
        calls: list[str] = []
        text, args = "", list[str]()

        def flush() -> None:
            nonlocal text, args
            if not text and not args:
                return
            macro = f"{stream}print"
            if text.endswith("\\n"):
                macro, text = f"{stream}println", text[:-2]
            calls.append(f'{macro}!("{text}"{"".join(", " + a for a in args)})' if text or args else f"{macro}!()")
            text, args = "", []

        for piece in pieces:
            if piece.kind == "literal":
                text += _escape_format(piece.raw)
                continue
            spec, conversion = piece.raw, piece.operator or ""
            value = piece.operands[1]
            if conversion == "s":
                if not spec or spec == ">":
                    text += _escape_format(value.raw)
                    continue
                args.append(_rust_string(value.raw))
            elif conversion == "c" and value.kind == "literal" and value.literal_type == "char" and ord(value.raw) < 128 and not spec:
                text += _escape_format(value.raw)
                continue
            elif conversion == "c" and not spec and not stream:
                flush()
                self.needs_put_byte = True
                calls.append(f"put_byte({self.expr(value, anchored=True)})")
                continue
            elif conversion == "c":
                args.append(f"{self.expr(value, _AS)} as char")
            elif conversion == "g":
                self.needs_fmt_g = True
                args.append(f"fmt_g({self.expr(value, anchored=True)})")
            else:
                args.append(self.expr(value, anchored=True))
            text += "{" + (":" + spec if spec else "") + "}"
        flush()
        if not calls:
            return f"{stream}print!(\"\")"
        return "; ".join(calls)


_COMPARISON = frozenset({"==", "!=", "<", ">", "<=", ">="})


def _type_name(expr: IRExpression) -> str:
    return expr.value_type.name if expr.value_type is not None else ""


def _is_literal(expr: IRExpression) -> bool:
    if expr.kind == "literal":
        return True
    return expr.kind in ("unary", "binary") and expr.operator != "as" and all(_is_literal(o) for o in expr.operands)


def _is_true(expr: IRExpression) -> bool:
    return expr.kind == "literal" and expr.literal_type == "bool" and expr.raw == "true"


def _byte(char: str) -> str:
    escapes = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\0": "\\0", "\\": "\\\\", "'": "\\'"}
    if char in escapes:
        return f"b'{escapes[char]}'"
    if 32 <= ord(char) < 127:
        return f"b'{char}'"
    return f"b'\\x{ord(char):02x}'"


def _escape_format(text: str) -> str:
    out = []
    for char in text:
        if char == "{":
            out.append("{{")
        elif char == "}":
            out.append("}}")
        elif char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        elif char == "\r":
            out.append("\\r")
        elif ord(char) < 32 or ord(char) == 127:
            out.append(f"\\u{{{ord(char):x}}}")
        else:
            out.append(char)
    return "".join(out)


def _rust_string(text: str) -> str:
    return '"' + _escape_format(text).replace("{{", "{").replace("}}", "}") + '"'


def _walk_statements(statements: tuple[IRStatement, ...]):
    for stmt in statements:
        yield stmt
        if stmt.condition_stmt is not None:
            yield from _walk_statements(stmt.condition_stmt.consequent)
            yield from _walk_statements(stmt.condition_stmt.alternate)
        if stmt.loop_stmt is not None:
            loop = stmt.loop_stmt
            for part in (loop.init_stmt, loop.update_stmt):
                if part is not None:
                    yield from _walk_statements((part,))
            yield from _walk_statements(loop.body)


def _expressions(expr: IRExpression):
    yield expr
    for operand in expr.operands:
        yield from _expressions(operand)


def _root(expr: IRExpression) -> str | None:
    """The variable a place belongs to: through indexes and fields, not through a reference (`*r`)."""
    while expr.kind in ("index", "member"):
        if not expr.operands:
            return None
        expr = expr.operands[0]
    return expr.raw if expr.kind == "identifier" else None


def _assigned(statements: tuple[IRStatement, ...]) -> set[str]:
    """Names a body assigns, writes through an index or a field, lends as `&mut`, or changes by a method."""
    names: set[str] = set()
    for stmt in _walk_statements(statements):
        if stmt.kind == "assignment" and stmt.target is not None:
            root = _root(stmt.target)
            if root is not None:
                names.add(root)
        found = [e for e in (stmt.expression, stmt.target, stmt.return_stmt.value if stmt.return_stmt else None,
                             stmt.variable_decl.initializer if stmt.variable_decl else None,
                             stmt.condition_stmt.test if stmt.condition_stmt else None,
                             stmt.loop_stmt.condition if stmt.loop_stmt else None,
                             stmt.loop_stmt.iterable if stmt.loop_stmt else None) if e is not None]
        for expr in found:
            for item in _expressions(expr):
                place = None
                if item.kind == "unary" and item.operator in ("&mut", "iter_mut"):
                    place = item.operands[0]
                elif item.kind == "call" and item.operator == "&mut" and item.operands and item.operands[0].kind == "member" \
                        and item.operands[0].operator in ("vec", "method"):
                    place = item.operands[0].operands[0]
                if place is not None:
                    root = _root(place)
                    if root is not None:
                        names.add(root)
    return names


def _assigned_once(statements: tuple[IRStatement, ...]) -> set[str]:
    """Variables declared without a value that no path of the function assigns more than once.

    Rust lets `let x: T;` receive its value later without `mut`, once per path (each branch of an
    `if` may assign it). An assignment inside a loop, or a compound one, keeps `mut`.
    """
    declarations: dict[str, int] = {}
    for stmt in _walk_statements(statements):
        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            name = stmt.variable_decl.name
            declarations[name] = declarations.get(name, 0) + (1 if stmt.variable_decl.initializer is None else 2)
        if stmt.loop_stmt is not None and stmt.loop_stmt.loop_kind == "foreach" and stmt.loop_stmt.binding_name:
            declarations[stmt.loop_stmt.binding_name] = 2  # a range-based for gives the binding its value
    many = 2

    def count(items: tuple[IRStatement, ...], name: str) -> int:
        total = 0
        for stmt in items:
            if stmt.kind == "assignment" and stmt.target is not None and stmt.target.kind == "identifier" and stmt.target.raw == name:
                if (stmt.operator or "=") != "=":
                    return many
                total += 1
            if stmt.condition_stmt is not None:
                total += max(count(stmt.condition_stmt.consequent, name), count(stmt.condition_stmt.alternate, name))
            if stmt.loop_stmt is not None:
                loop = stmt.loop_stmt
                if loop.init_stmt is not None:
                    total += count((loop.init_stmt,), name)
                if count(loop.body + ((loop.update_stmt,) if loop.update_stmt is not None else ()), name):
                    return many
            if total >= many:
                return many
        return total

    return {name for name, declared in declarations.items() if declared == 1 and count(statements, name) <= 1}


def _strip_deref(expr: IRExpression) -> IRExpression:
    """`(*r).x`, `(*r)[i]`, `(*r).len()`: Rust reaches through the reference by itself."""
    while expr.kind == "unary" and expr.operator == "*" and expr.operands:
        expr = expr.operands[0]
    return expr


def _falls_through(body: tuple[IRStatement, ...]) -> bool:
    if not body:
        return True
    last = body[-1]
    if last.kind == "return":
        return False
    if last.kind == "condition" and last.condition_stmt is not None:
        branch = last.condition_stmt
        if branch.id.startswith("block_"):
            return _falls_through(branch.consequent)
        return not branch.alternate or _falls_through(branch.consequent) or _falls_through(branch.alternate)
    return True


def _declared(function: IRFunction | IRMethod) -> set[str]:
    names = {p.name for p in function.parameters}
    for stmt in _walk_statements(function.body):
        if stmt.kind == "declaration" and stmt.variable_decl is not None:
            names.add(stmt.variable_decl.name)
    return names


def _identifiers(expr: IRExpression) -> set[str]:
    return {e.raw for e in _expressions(expr) if e.kind == "identifier"}


def _has_call(expr: IRExpression) -> bool:
    return any(e.kind == "call" and not (e.callee or "").endswith(".len") for e in _expressions(expr))


def _jumps(body: tuple[IRStatement, ...], kind: str) -> bool:
    """A `break` or `continue` of this loop (not of a nested one)."""
    for stmt in body:
        if stmt.kind == kind:
            return True
        if stmt.condition_stmt is not None and (_jumps(stmt.condition_stmt.consequent, kind) or _jumps(stmt.condition_stmt.alternate, kind)):
            return True
    return False


def _flatten(stmt: IRStatement | None) -> list[IRStatement]:
    if stmt is None:
        return []
    if stmt.kind == "condition" and stmt.condition_stmt is not None and stmt.condition_stmt.id.startswith("block_"):
        return list(stmt.condition_stmt.consequent)
    return [stmt]


def _snake(name: str) -> bool:
    return bool(re.fullmatch(r"_*[a-z0-9_]*", name))


def _upper(name: str) -> bool:
    return bool(re.fullmatch(r"_*[A-Z0-9_]*", name))


def _local_names_not_snake(function: IRFunction | IRMethod) -> bool:
    return any(not _snake(n) for n in _declared(function))


def bin_wrapper(crate: str, target: str) -> str:
    """The program of a Cargo binary: it calls the translated main() of one module."""
    path = module_path(target)
    return f"fn main() {{\n    {crate}::{path}::main();\n}}\n"


def lib_root(targets: list[str], origin: str = "C ou C++") -> str:
    """src/lib.rs: one `pub mod` per translated module, nested by folder."""
    tree: dict = {}
    for target in sorted(targets):
        node = tree
        parts = target.removeprefix("src/").removesuffix(".rs").split("/")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node.setdefault(parts[-1], {})["__file__"] = True

    def emit(node: dict, depth: int) -> list[str]:
        lines = []
        for name in sorted(k for k in node if k != "__file__"):
            child = node[name]
            pad = INDENT * depth
            children = [k for k in child if k != "__file__"]
            if child.get("__file__") and not children:
                lines.append(f"{pad}pub mod {rust_name(name)};")
            else:
                lines += [f"{pad}pub mod {rust_name(name)} {{", *emit(child, depth + 1), f"{pad}}}"]
        return lines

    return f"// Racine de la bibliothèque : un module par fichier {origin} traduit.\n\n" + "\n".join(emit(tree, 0)) + "\n"


def posix(path: str) -> str:
    return posixpath.normpath(path)
