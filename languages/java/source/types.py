"""Types of the Java subset and their IR form.

The IR names are those of the test-value pools (engine/conformance/cases.py): boolean is `bool`,
byte `i8`, short `i16`, int `i32`, long `i64`, float `f32`, double `f64`, char `char`, String
`string`; an array is `array` of its element type, a java.util.List `java.list` of its element type.
"""

from __future__ import annotations

from dataclasses import dataclass

from engine.ir.schema import IRType


@dataclass(frozen=True)
class JT:
    """A Java type: `kind` is prim, string, builder, array, list, cls, void or nstring (a String that may be null)."""

    kind: str
    name: str = ""  # the primitive name, or the class's qualified name
    elem: JT | None = None

    def __str__(self) -> str:
        if self.kind == "prim":
            return self.name
        if self.kind == "array":
            return f"{self.elem}[]"
        if self.kind == "list":
            return f"List<{boxed_name(self.elem) if self.elem else '?'}>"
        if self.kind == "cls":
            return self.name.rsplit(".", 1)[-1]
        return {"string": "String", "builder": "StringBuilder", "void": "void", "nstring": "String"}[self.kind]


BOOLEAN, BYTE, SHORT, INT, LONG = JT("prim", "boolean"), JT("prim", "byte"), JT("prim", "short"), JT("prim", "int"), JT("prim", "long")
CHAR, FLOAT, DOUBLE = JT("prim", "char"), JT("prim", "float"), JT("prim", "double")
STRING, BUILDER, VOID, NSTRING = JT("string"), JT("builder"), JT("void"), JT("nstring")
PRIMS = {t.name: t for t in (BOOLEAN, BYTE, SHORT, INT, LONG, CHAR, FLOAT, DOUBLE)}
_IR_NAMES = {"boolean": "bool", "byte": "i8", "short": "i16", "int": "i32", "long": "i64", "char": "char", "float": "f32",
             "double": "f64"}
BOXES = {"Integer": INT, "Long": LONG, "Double": DOUBLE, "Boolean": BOOLEAN, "Character": CHAR, "Short": SHORT,
         "Byte": BYTE, "Float": FLOAT}
_BOX_OF = {v.name: k for k, v in BOXES.items()}
# Widening primitive conversions (JLS 5.1.2).
_WIDER = {
    "byte": {"short", "int", "long", "float", "double"}, "short": {"int", "long", "float", "double"},
    "char": {"int", "long", "float", "double"}, "int": {"long", "float", "double"}, "long": {"float", "double"},
    "float": {"double"}, "double": set(), "boolean": set(),
}
_RANGES = {"byte": (-128, 127), "short": (-32768, 32767), "char": (0, 65535), "int": (-2**31, 2**31 - 1),
           "long": (-2**63, 2**63 - 1)}


def boxed_name(t: JT) -> str:
    return _BOX_OF.get(t.name, str(t)) if t.kind == "prim" else str(t)


def is_numeric(t: JT) -> bool:
    return t.kind == "prim" and t.name != "boolean"


def is_integral(t: JT) -> bool:
    return t.kind == "prim" and t.name in ("byte", "short", "char", "int", "long")


def is_string(t: JT) -> bool:
    return t.kind in ("string", "nstring")


def widens(source: JT, target: JT) -> bool:
    return source.kind == target.kind == "prim" and target.name in _WIDER[source.name]


def fits(value: int, t: JT) -> bool:
    low, high = _RANGES[t.name]
    return low <= value <= high


def unary_promote(t: JT) -> JT:
    return INT if t.name in ("byte", "short", "char") else t


def binary_promote(a: JT, b: JT) -> JT:
    names = {a.name, b.name}
    if "double" in names:
        return DOUBLE
    if "float" in names:
        return FLOAT
    if "long" in names:
        return LONG
    return INT


def ir_type(t: JT | None) -> IRType | None:
    if t is None or t.kind == "void":
        return None
    if t.kind == "prim":
        return IRType(f"type:{_IR_NAMES[t.name]}", _IR_NAMES[t.name], "primitive")
    if t.kind == "string":
        return IRType("type:string", "string", "primitive")
    if t.kind == "nstring":
        return IRType("type:string?", "string", "primitive", nullable=True)
    if t.kind == "builder":
        return IRType("type:java.StringBuilder", "java.StringBuilder", "named")
    if t.kind == "array":
        inner = ir_type(t.elem)
        assert inner is not None
        return IRType(f"type:array<{inner.id[5:]}>", "array", "generic", (inner,))
    if t.kind == "list":
        inner = ir_type(t.elem)
        assert inner is not None
        return IRType(f"type:java.list<{inner.id[5:]}>", "java.list", "generic", (inner,))
    return IRType(f"type:class:{t.name}", t.name.rsplit(".", 1)[-1], "named")


def from_ir(t: IRType | None) -> JT:
    """The Java type an IR type stands for (the generator reads its expressions' types this way)."""
    if t is None:
        return VOID
    names = {v: k for k, v in _IR_NAMES.items()}
    if t.name in names:
        return PRIMS[names[t.name]]
    if t.name == "string":
        return NSTRING if t.nullable else STRING
    if t.name == "java.StringBuilder":
        return BUILDER
    if t.name == "array":
        return JT("array", elem=from_ir(t.type_args[0]))
    if t.name == "java.list":
        return JT("list", elem=from_ir(t.type_args[0]))
    return JT("cls", t.id.removeprefix("type:class:"))
