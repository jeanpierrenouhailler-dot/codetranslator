"""C types of the subset and the conversion rules of C11 (6.3) that apply to them.

Type names are those of fixed-size types (i32, u64, f64...): the sizes are those of gcc on
x86-64 Linux (LP64), where `int` has 32 bits and `long` 64, and `char` is signed.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.ir.schema import IRType

INTEGERS = ("i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64", "usize")
FLOATS = ("f32", "f64")
BITS = {"bool": 1, "i8": 8, "u8": 8, "i16": 16, "u16": 16, "i32": 32, "u32": 32, "i64": 64, "u64": 64, "usize": 64}
RANK = {"bool": 0, "i8": 1, "u8": 1, "i16": 2, "u16": 2, "i32": 3, "u32": 3, "i64": 4, "u64": 4, "usize": 4}
C_NAMES = {
    "bool": "bool", "i8": "char", "u8": "unsigned char", "i16": "short", "u16": "unsigned short", "i32": "int",
    "u32": "unsigned int", "i64": "long", "u64": "unsigned long", "usize": "size_t", "f32": "float", "f64": "double",
    "void": "void",
}


@dataclass(frozen=True)
class CType:
    """A scalar (`name`), or an array of `element` (`size` None: a parameter, which C passes as a pointer).

    C++ adds `vec` (std::vector of `element`), `struct` (named by `tag`) and references (`ref`:
    "mut" for T&, "const" for const T&, on a parameter only).
    """

    name: str
    element: CType | None = None
    size: int | None = None
    size_text: str | None = None  # the size as written, when it is a constant's name
    const: bool = False
    ref: str | None = None
    tag: str | None = None

    @property
    def is_array(self) -> bool:
        return self.name == "array"

    @property
    def is_integer(self) -> bool:
        return self.name in INTEGERS

    @property
    def is_float(self) -> bool:
        return self.name in FLOATS

    @property
    def is_arithmetic(self) -> bool:
        return self.name in INTEGERS or self.name in FLOATS or self.name == "bool"

    @property
    def is_unsigned(self) -> bool:
        return self.name.startswith("u")

    @property
    def is_vector(self) -> bool:
        return self.name == "vec"

    @property
    def is_struct(self) -> bool:
        return self.name == "struct"

    @property
    def is_scalar(self) -> bool:
        return self.is_arithmetic

    def plain(self) -> CType:
        return CType(self.name, self.element, self.size, self.size_text, ref=self.ref, tag=self.tag) if self.const else self

    def referent(self) -> CType:
        """The type a reference designates (the type itself when it is not a reference)."""
        return CType(self.name, self.element, self.size, self.size_text, tag=self.tag) if self.ref or self.const else self

    def describe(self) -> str:
        if self.ref:
            return f"{'const ' if self.ref == 'const' else ''}{self.referent().describe()}&"
        if self.is_vector:
            assert self.element is not None
            return f"std::vector<{self.element.describe()}>"
        if self.is_struct:
            return self.tag or "struct"
        if self.is_array:
            assert self.element is not None
            return f"{self.element.describe()}[{'' if self.size is None else self.size}]"
        return C_NAMES.get(self.name, self.name)


def scalar(name: str) -> CType:
    return CType(name)


BOOL, I32, I64, U32, U64, F64, F32, VOID, I8, U8, USIZE = (
    scalar(n) for n in ("bool", "i32", "i64", "u32", "u64", "f64", "f32", "void", "i8", "u8", "usize")
)


def promote(t: CType) -> CType:
    """Integer promotions (6.3.1.1): every type narrower than int becomes int."""
    return I32 if t.name in ("bool", "i8", "u8", "i16", "u16") else t.plain()


def common(a: CType, b: CType) -> CType:
    """Usual arithmetic conversions (6.3.1.8)."""
    if "f64" in (a.name, b.name):
        return F64
    if "f32" in (a.name, b.name):
        return F32
    a, b = promote(a), promote(b)
    if a.name == b.name:
        return a
    if a.is_unsigned == b.is_unsigned:
        return a if RANK[a.name] >= RANK[b.name] else b
    unsigned, signed = (a, b) if a.is_unsigned else (b, a)
    if RANK[unsigned.name] >= RANK[signed.name]:
        return unsigned
    if BITS[signed.name] > BITS[unsigned.name]:
        return signed
    return scalar("u" + signed.name[1:])


def fits(value: int, t: CType) -> bool:
    if t.name == "bool":
        return value in (0, 1)
    bits = BITS[t.name]
    if t.is_unsigned:
        return bool(0 <= value < 2 ** bits)
    return bool(-(2 ** (bits - 1)) <= value < 2 ** (bits - 1))


def literal_type(value: int, suffix: str, decimal: bool) -> CType | None:
    """Type of an integer constant (6.4.4.1): the first of its list that holds the value."""
    unsigned = "u" in suffix
    longs = suffix.count("l")
    if unsigned:
        candidates = ["u32", "u64"] if longs == 0 else ["u64"]
    elif decimal:
        candidates = ["i32", "i64"] if longs == 0 else ["i64"]
    else:  # octal and hexadecimal constants may be unsigned
        candidates = ["i32", "u32", "i64", "u64"] if longs == 0 else ["i64", "u64"]
    for name in candidates:
        if fits(value, scalar(name)):
            return scalar(name)
    return None


def ir_type(t: CType, mutable: bool = False) -> IRType:
    """IR form. An array parameter is a slice: `type:slice_mut` marks one the function writes through.

    C++: `type:vec` (generic over its element), `type:struct` (named by the struct), and a reference
    `type:ref_mut` or `type:ref` around the type it designates.
    """
    if t.ref:
        inner = ir_type(t.referent())
        return IRType("type:ref_mut" if t.ref == "mut" else "type:ref", "ref", "generic", (inner,))
    if t.is_vector:
        assert t.element is not None
        return IRType("type:vec", "vec", "generic", (ir_type(t.element),))
    if t.is_struct:
        assert t.tag is not None
        return IRType("type:struct", t.tag, "named")
    if t.is_array:
        assert t.element is not None
        args: tuple[IRType, ...] = (ir_type(t.element),)
        if t.size is not None:
            text = t.size_text or str(t.size)
            args += (IRType(f"size:{t.size}", text, "named"),)
            return IRType("type:array", "array", "generic", args)
        return IRType("type:slice_mut" if mutable else "type:slice", "array", "generic", args)
    return IRType(f"type:{t.name}", t.name, "primitive")


def from_ir(t: IRType | None) -> CType | None:
    """Back from the IR form (other modules of the project are read through their IR)."""
    if t is None:
        return None
    if t.name == "ref" and t.type_args:
        inner = from_ir(t.type_args[0])
        if inner is None:
            return None
        return CType(inner.name, inner.element, inner.size, inner.size_text, ref="mut" if t.id == "type:ref_mut" else "const", tag=inner.tag)
    if t.name == "vec" and t.type_args:
        element = from_ir(t.type_args[0])
        return CType("vec", element) if element is not None else None
    if t.id == "type:struct":
        return CType("struct", tag=t.name)
    if t.name == "array" and t.type_args:
        element = from_ir(t.type_args[0])
        if element is None:
            return None
        if len(t.type_args) > 1:
            size = t.type_args[1]
            return CType("array", element, int(size.id.removeprefix("size:")), None if size.name.isdigit() else size.name)
        return CType("array", element)
    return scalar(t.name)
