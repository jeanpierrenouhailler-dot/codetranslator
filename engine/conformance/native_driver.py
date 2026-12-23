"""The C, C++ and Rust programs that run a plan of calls: a compiled language calls a function only from code.

Both are written for each plan from the signatures of the source functions (the plan gives them),
with the arguments written as literals. Each case is a function of the program, run in its own
process by native.py: it writes the returned value and the arrays after the call, in the format of
the other harnesses, to /tmp/ct-result. Floating-point values are written with 17 significant
digits, which give back the same double on both sides.

C++: the cases of a module are compiled with it, in one unit that includes its source: the type of
each argument is the type of the parameter, read with decltype (an `int` received as `const int&`,
a `char`). A variable passed by modifiable reference is written after the call, as `{"t": "ref"}`.
"""

from __future__ import annotations

import math
from typing import Any

from engine.ir.schema import IRType
from languages.rust.generator import rust_name

_C_TYPES = {
    "bool": "_Bool", "i8": "signed char", "u8": "unsigned char", "i16": "short", "u16": "unsigned short", "i32": "int",
    "u32": "unsigned int", "i64": "long", "u64": "unsigned long", "usize": "unsigned long", "f32": "float", "f64": "double",
}
_INT_BITS = {"i8": 8, "u8": 8, "i16": 16, "u16": 16, "i32": 32, "u32": 32, "i64": 64, "u64": 64, "usize": 64}


def describe(ref: IRType | None) -> dict[str, Any]:
    """The type of a parameter or result, as the plan carries it."""
    if ref is None or ref.name == "void":
        return {"n": "void"}
    if ref.name == "array":
        size = int(ref.type_args[1].id.removeprefix("size:")) if len(ref.type_args) > 1 else None
        return {"n": "array", "e": describe(ref.type_args[0]), "s": size, "mut": ref.id == "type:slice_mut"}
    if ref.name == "vec" and ref.type_args:
        return {"n": "vec", "e": describe(ref.type_args[0])}
    if ref.name == "ref" and ref.type_args:
        return {"n": "ref", "e": describe(ref.type_args[0]), "mut": ref.id == "type:ref_mut"}
    if ref.id == "type:struct":
        return {"n": "struct", "name": ref.name}
    return {"n": ref.name}


def _plain(kind: dict[str, Any]) -> dict[str, Any]:
    """The type of the value an argument holds: a reference designates a variable of its inner type."""
    return kind["e"] if kind["n"] == "ref" else kind


def _vec_check(value: Any, kind: dict[str, Any]) -> None:
    """A std::vector argument: a list (of lists), whatever their lengths."""
    if kind["n"] == "struct":
        raise Refused("structure : pas de valeur de test")
    if kind["n"] == "array":
        _shape(value, kind, True)
        return
    if kind["n"] != "vec":
        _check_scalar(value, kind["n"])
        return
    if not isinstance(value, list):
        raise Refused(f"liste attendue, reçu {value!r}")
    for item in value:
        _vec_check(item, kind["e"])


class Refused(ValueError):
    """An argument that the parameter type cannot hold."""


def _check_scalar(value: Any, kind: str) -> Any:
    if kind == "bool":
        if not isinstance(value, bool):
            raise Refused(f"booléen attendu, reçu {value!r}")
        return value
    if kind in ("f32", "f64"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise Refused(f"nombre fini attendu, reçu {value!r}")
        return float(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise Refused(f"entier attendu, reçu {value!r}")
    bits = _INT_BITS[kind]
    low, high = (0, 2 ** bits - 1) if kind.startswith("u") else (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1)
    if not low <= value <= high:
        raise Refused(f"{value} hors des limites du type {kind}")
    return value


def _shape(value: Any, kind: dict[str, Any], outer: bool) -> list[int]:
    """Sizes of each dimension; an inner dimension must match the declared size."""
    if kind["n"] != "array":
        _check_scalar(value, kind["n"])
        return []
    if not isinstance(value, list):
        raise Refused(f"liste attendue, reçu {value!r}")
    if not outer and kind["s"] is not None and len(value) != kind["s"]:
        raise Refused(f"liste de {kind['s']} éléments attendue, reçu {len(value)}")
    inner = [_shape(item, kind["e"], False) for item in value]
    if inner and any(i != inner[0] for i in inner):
        raise Refused("liste de listes de tailles différentes")
    return [len(value), *(inner[0] if inner else _sizes(kind["e"]))]


def _sizes(kind: dict[str, Any]) -> list[int]:
    return [kind["s"], *_sizes(kind["e"])] if kind["n"] == "array" else []


def _scalar_type(kind: dict[str, Any]) -> str:
    return kind["n"] if kind["n"] != "array" else _scalar_type(kind["e"])


def _float_literal(value: float) -> str:
    text = repr(float(value))
    return text if any(c in text for c in ".en") else text + ".0"


# -- C -----------------------------------------------------------------------------------------------
def _c_literal(value: Any, kind: dict[str, Any]) -> str:
    if kind["n"] == "array":
        return "{" + ", ".join(_c_literal(v, kind["e"]) for v in value) + "}" if value else "{0}"
    value = _check_scalar(value, kind["n"])
    if kind["n"] == "bool":
        return "1" if value else "0"
    if kind["n"] in ("f32", "f64"):
        return _float_literal(value) + ("f" if kind["n"] == "f32" else "")
    suffix = "UL" if kind["n"] in ("u64", "usize") else "L" if kind["n"] == "i64" else "U" if kind["n"].startswith("u") else ""
    if kind["n"] in ("i64", "i32") and value == -(2 ** (_INT_BITS[kind["n"]] - 1)):
        return f"({value + 1}{suffix} - 1)"
    return f"{value}{suffix}"


def _c_param(name: str, kind: dict[str, Any]) -> str:
    if kind["n"] != "array":
        return f"{_C_TYPES[kind['n']]} {name}"
    dims = "[]" + "".join(f"[{s}]" for s in _sizes(kind["e"]))
    return f"{_C_TYPES[_scalar_type(kind)]} {name}{dims}"


def _c_put(expr: str, kind: dict[str, Any], depth: int = 0) -> list[str]:
    name = kind["n"]
    if name == "array":
        raise AssertionError("arrays are written by _c_put_array")
    if name == "bool":
        return [f"fputs({expr} ? \"{{\\\"t\\\":\\\"bool\\\",\\\"v\\\":true}}\" : \"{{\\\"t\\\":\\\"bool\\\",\\\"v\\\":false}}\", ct_out);"]
    if name in ("f32", "f64"):
        return [f"ct_float((double){expr});"]
    if name.startswith("u"):
        return [f"ct_uint((unsigned long long){expr});"]
    return [f"ct_int((long long){expr});"]


def _c_put_array(expr: str, kind: dict[str, Any], size: int, depth: int = 0) -> list[str]:
    i = f"ct_i{depth}"
    lines = ["fputs(\"{\\\"t\\\":\\\"array\\\",\\\"v\\\":[\", ct_out);",
             f"for (int {i} = 0; {i} < {size}; {i}++) {{", f"    if ({i}) fputc(',', ct_out);"]
    element = kind["e"]
    if element["n"] == "array":
        lines += ["    " + line for line in _c_put_array(f"{expr}[{i}]", element, element["s"], depth + 1)]
    else:
        lines += ["    " + line for line in _c_put(f"{expr}[{i}]", element)]
    return [*lines, "}", "fputs(\"]}\", ct_out);"]


_C_HELPERS = r'''static FILE *ct_out;
static void ct_int(long long v) {
    if (v < 0) fprintf(ct_out, "{\"t\":\"int\",\"v\":\"-0x%llx\"}", 0ULL - (unsigned long long)v);
    else fprintf(ct_out, "{\"t\":\"int\",\"v\":\"0x%llx\"}", (unsigned long long)v);
}
static void ct_uint(unsigned long long v) { fprintf(ct_out, "{\"t\":\"int\",\"v\":\"0x%llx\"}", v); }
static void ct_float(double v) {
    if (v == 0 && signbit(v)) { fputs("{\"t\":\"float\",\"v\":\"-0.0\"}", ct_out); return; }
    int integral = isfinite(v) && v == trunc(v);
    fprintf(ct_out, "{\"t\":\"float\",\"v\":\"%.16e\"%s}", v, integral ? ",\"integral\":true" : "");
}'''


def c_driver(plan: dict[str, Any]) -> str:
    """driver.c: one function per case. Marks in the plan the cases whose arguments do not fit."""
    prototypes: dict[str, str] = {}
    cases: list[str] = []
    for number, case in enumerate(plan.get("cases", [])):
        params, returns = case["params"], case["returns"]
        name = case["function"]
        prototypes[name] = f"{'void' if returns['n'] == 'void' else _C_TYPES[returns['n']]} {name}(" + (
            ", ".join(_c_param(f"p{i}", p) for i, p in enumerate(params)) or "void") + ");"
        body: list[str] = []
        try:
            if len(case["args"]) != len(params):
                raise Refused(f"Fonction {name} : appel impossible avec {len(case['args'])} argument(s)")
            shapes = []
            for i, (value, kind) in enumerate(zip(case["args"], params, strict=True)):
                shape = _shape(value, kind, True)
                shapes.append(shape)
                if kind["n"] == "array":
                    dims = "".join(f"[{max(1, s)}]" for s in shape)
                    body.append(f"{_C_TYPES[_scalar_type(kind)]} a{i}{dims} = {_c_literal(value, kind)};")
                else:
                    body.append(f"{_C_TYPES[kind['n']]} a{i} = {_c_literal(value, kind)};")
        except Refused as exc:
            case["unavailable"] = {"name": "TypeError", "message": str(exc)}
            cases.append(f"static void ct_case_{number}(void) {{ }}")
            continue
        call = f"{name}({', '.join(f'a{i}' for i in range(len(params)))})"
        body.append(f"{call};" if returns["n"] == "void" else f"{_C_TYPES[returns['n']]} ct_r = {call};")
        body += ["fflush(stdout);", "ct_out = fopen(\"/tmp/ct-result\", \"w\");", "fputs(\"{\\\"value\\\":\", ct_out);"]
        body += ["fputs(\"{\\\"t\\\":\\\"null\\\"}\", ct_out);"] if returns["n"] == "void" else _c_put("ct_r", returns)
        body.append("fputs(\",\\\"args_after\\\":[\", ct_out);")
        for i, (kind, shape) in enumerate(zip(params, shapes, strict=True)):
            if i:
                body.append("fputc(',', ct_out);")
            body += _c_put_array(f"a{i}", kind, shape[0]) if kind["n"] == "array" else _c_put(f"a{i}", kind)
        body += ["fputs(\"]}\", ct_out);", "fclose(ct_out);"]
        cases.append(f"static void ct_case_{number}(void) {{\n" + "\n".join("    " + line for line in body) + "\n}")
    dispatch = "\n".join(f"    case {n}: ct_case_{n}(); break;" for n in range(len(cases)))
    return "\n".join([
        "/* Généré par le validateur pour ce plan. Ne pas modifier. */",
        "#undef main", "#include <stdio.h>", "#include <stdlib.h>", "#include <math.h>", "",
        *prototypes.values(), "", _C_HELPERS, "", *cases, "",
        "int main(int argc, char **argv) {", "    setvbuf(stdout, NULL, _IONBF, 0);", "    if (argc < 2) return 2;",
        "    switch (atoi(argv[1])) {", dispatch, "    default: break;", "    }", "    return 0;", "}", "",
    ])


# -- C++ ---------------------------------------------------------------------------------------------
def _cpp_literal(value: Any, kind: dict[str, Any]) -> str:
    """A value written for a declaration or a braced list: `{1, 2}` for a vector or an array."""
    if kind["n"] in ("array", "vec"):
        return "{" + ", ".join(_cpp_literal(v, kind["e"]) for v in value) + "}"
    if kind["n"] == "bool":
        return "true" if _check_scalar(value, "bool") else "false"
    return _c_literal(value, kind)


_CPP_HELPERS = r'''static FILE *ct_out;
static void ct_int(long long v) {
    if (v < 0) fprintf(ct_out, "{\"t\":\"int\",\"v\":\"-0x%llx\"}", 0ULL - (unsigned long long)v);
    else fprintf(ct_out, "{\"t\":\"int\",\"v\":\"0x%llx\"}", (unsigned long long)v);
}
static void ct_uint(unsigned long long v) { fprintf(ct_out, "{\"t\":\"int\",\"v\":\"0x%llx\"}", v); }
static void ct_float(double v) {
    if (v == 0 && std::signbit(v)) { fputs("{\"t\":\"float\",\"v\":\"-0.0\"}", ct_out); return; }
    int integral = std::isfinite(v) && v == std::trunc(v);
    fprintf(ct_out, "{\"t\":\"float\",\"v\":\"%.16e\"%s}", v, integral ? ",\"integral\":true" : "");
}
template <typename T> struct ct_is_vector : std::false_type {};
template <typename T, typename A> struct ct_is_vector<std::vector<T, A>> : std::true_type {};
template <typename T> static void ct_put(const T &v) {
    if constexpr (std::is_same_v<T, bool>) {
        fputs(v ? "{\"t\":\"bool\",\"v\":true}" : "{\"t\":\"bool\",\"v\":false}", ct_out);
    } else if constexpr (std::is_floating_point_v<T>) {
        ct_float((double)v);
    } else if constexpr (std::is_integral_v<T> && std::is_signed_v<T>) {
        ct_int((long long)v);
    } else if constexpr (std::is_integral_v<T>) {
        ct_uint((unsigned long long)v);
    } else if constexpr (std::is_array_v<T> || ct_is_vector<T>::value) {
        fputs("{\"t\":\"array\",\"v\":[", ct_out);
        std::size_t n = 0;
        for (const auto &item : v) {
            if (n++) fputc(',', ct_out);
            ct_put(item);
        }
        fputs("]}", ct_out);
    } else {
        static_assert(ct_is_vector<T>::value, "type sans écriture");
    }
}
template <typename F> struct ct_sig;
template <typename R, typename... A> struct ct_sig<R (*)(A...)> {
    template <std::size_t I> using arg = std::remove_cv_t<std::remove_reference_t<std::tuple_element_t<I, std::tuple<A...>>>>;
    using ret = R;
};
template <typename R, typename... A> struct ct_sig<R (*)(A...) noexcept> : ct_sig<R (*)(A...)> {};'''


def cpp_driver(plan: dict[str, Any], sources: list[str]) -> dict[str, str]:
    """driver.cpp and one unit per module with cases (`unit_N.cpp`, which includes the module).

    Marks in the plan the cases whose arguments do not fit, and sets plan["units"] and
    plan["sources"] (the modules compiled on their own).
    """
    units: dict[str, list[str]] = {}
    declared: list[str] = []
    for number, case in enumerate(plan.get("cases", [])):
        params, returns = case["params"], case["returns"]
        name = case["function"]
        body: list[str] = []
        try:
            if len(case["args"]) != len(params):
                raise Refused(f"Fonction {name} : appel impossible avec {len(case['args'])} argument(s)")
            if returns["n"] == "struct" or any(_plain(p)["n"] == "struct" for p in params):
                raise Refused(f"Fonction {name} : une structure n'a pas de valeur de test")
            body.append(f"using S = ct_sig<decltype(&{name})>;")
            for i, (value, kind) in enumerate(zip(case["args"], params, strict=True)):
                held = _plain(kind)
                _vec_check(value, held)
                if held["n"] == "array":
                    shape = _shape(value, held, True)
                    body.append(f"using E{i} = std::remove_pointer_t<S::arg<{i}>>;")
                    body.append(f"E{i} a{i}[{max(1, shape[0])}] = {_cpp_literal(value, held) if value else '{}'};")
                else:
                    body.append(f"S::arg<{i}> a{i} = {_cpp_literal(value, held)};")
        except Refused as exc:
            case["unavailable"] = {"name": "TypeError", "message": str(exc)}
            continue
        call = f"{name}({', '.join(f'a{i}' for i in range(len(params)))})"
        body.append(f"{call};" if returns["n"] == "void" else f"S::ret ct_r = {call};")
        body += ["fflush(stdout);", "ct_out = fopen(\"/tmp/ct-result\", \"w\");", "fputs(\"{\\\"value\\\":\", ct_out);"]
        body.append("fputs(\"{\\\"t\\\":\\\"null\\\"}\", ct_out);" if returns["n"] == "void" else "ct_put(ct_r);")
        body.append("fputs(\",\\\"args_after\\\":[\", ct_out);")
        for i, kind in enumerate(params):
            if i:
                body.append("fputc(',', ct_out);")
            if kind["n"] == "ref" and kind["mut"] and kind["e"]["n"] not in ("array", "vec"):
                body += ["fputs(\"{\\\"t\\\":\\\"ref\\\",\\\"v\\\":\", ct_out);", f"ct_put(a{i});", "fputc('}', ct_out);"]
            else:
                body.append(f"ct_put(a{i});")
        body += ["fputs(\"]}\", ct_out);", "fclose(ct_out);"]
        units.setdefault(case["module"], []).append(f"void ct_case_{number}() {{\n" + "\n".join("    " + line for line in body) + "\n}")
        declared.append(str(number))
    files: dict[str, str] = {}
    for index, (module, cases) in enumerate(sorted(units.items())):
        files[f"unit_{index}.cpp"] = "\n".join([
            "/* Généré par le validateur pour ce plan. Ne pas modifier. */",
            f'#include "/work/{module}"', "#undef main", "#include <cmath>", "#include <cstdio>", "#include <cstddef>",
            "#include <tuple>", "#include <type_traits>", "#include <vector>", "", "namespace {", _CPP_HELPERS, "}", "", *cases, "",
        ])
    plan["units"] = sorted(files)
    plan["sources"] = [s for s in sources if s not in units]
    dispatch = "\n".join(f"    case {n}: ct_case_{n}(); break;" for n in declared)
    files["driver.cpp"] = "\n".join([
        "/* Généré par le validateur pour ce plan. Ne pas modifier. */",
        "#undef main", "#include <cstdio>", "#include <cstdlib>", "",
        *(f"void ct_case_{n}();" for n in declared), "",
        "int main(int argc, char **argv) {", "    setvbuf(stdout, NULL, _IONBF, 0);", "    if (argc < 2) return 2;",
        "    switch (atoi(argv[1])) {", dispatch, "    default: break;", "    }", "    return 0;", "}", "",
    ])
    return files


# -- Rust --------------------------------------------------------------------------------------------
def _rust_type(kind: dict[str, Any], top: bool = True) -> str:
    if kind["n"] == "array":
        return f"[{_rust_type(kind['e'], False)}; {kind['s']}]"
    if kind["n"] == "vec":
        return f"Vec<{_rust_type(kind['e'], False)}>"
    return str(kind["n"])


def _rust_literal(value: Any, kind: dict[str, Any]) -> str:
    if kind["n"] == "array":
        return "[" + ", ".join(_rust_literal(v, kind["e"]) for v in value) + "]"
    if kind["n"] == "vec":
        return "vec![" + ", ".join(_rust_literal(v, kind["e"]) for v in value) + "]" if value else "Vec::new()"
    value = _check_scalar(value, kind["n"])
    if kind["n"] == "bool":
        return "true" if value else "false"
    if kind["n"] in ("f32", "f64"):
        return f"{_float_literal(value)}_{kind['n']}"
    return f"{value}_{kind['n']}" if value >= 0 else f"({value}_{kind['n']})"


def _rust_put(expr: str, kind: dict[str, Any], depth: int = 0) -> list[str]:
    name = kind["n"]
    if name in ("array", "vec"):
        item = f"ct_v{depth}"
        return [
            "out.push_str(\"{\\\"t\\\":\\\"array\\\",\\\"v\\\":[\");",
            f"for (ct_n, {item}) in {expr}.iter().enumerate() {{",
            "    if ct_n > 0 { out.push(','); }",
            *["    " + line for line in _rust_put(f"(*{item})", kind["e"], depth + 1)],
            "}",
            "out.push_str(\"]}\");",
        ]
    if name == "bool":
        return [f"ct_bool(&mut out, {expr});"]
    if name in ("f32", "f64"):
        return [f"ct_float(&mut out, {expr} as f64);"]
    return [f"ct_int(&mut out, {expr} as i128);"]


def _rust_argument(index: int, kind: dict[str, Any]) -> str:
    """How the case passes its variable: a slice or a modifiable reference lends it, a vector by value is a copy."""
    if kind["n"] == "array" or kind["n"] == "ref" and kind["mut"]:
        return f"&mut a{index}"
    if kind["n"] == "ref":
        return f"&a{index}"
    if kind["n"] == "vec":
        return f"a{index}.clone()"
    return f"a{index}"


_RUST_HELPERS = r'''fn ct_int(out: &mut String, v: i128) {
    if v < 0 {
        out.push_str(&format!("{{\"t\":\"int\",\"v\":\"-0x{:x}\"}}", v.unsigned_abs()));
    } else {
        out.push_str(&format!("{{\"t\":\"int\",\"v\":\"0x{:x}\"}}", v));
    }
}

fn ct_float(out: &mut String, v: f64) {
    if v == 0.0 && v.is_sign_negative() {
        out.push_str("{\"t\":\"float\",\"v\":\"-0.0\"}");
        return;
    }
    let integral = v.is_finite() && v == v.trunc();
    out.push_str(&format!("{{\"t\":\"float\",\"v\":\"{:.16e}\"{}}}", v, if integral { ",\"integral\":true" } else { "" }));
}

fn ct_bool(out: &mut String, v: bool) {
    out.push_str(if v { "{\"t\":\"bool\",\"v\":true}" } else { "{\"t\":\"bool\",\"v\":false}" });
}

fn ct_write(out: &str) {
    use std::io::Write;
    let _ = std::io::stdout().flush();
    std::fs::write("/tmp/ct-result", out).expect("ct-result");
}'''


def rust_driver(plan: dict[str, Any], paths: dict[str, str]) -> str:
    """driver.rs, linked with the translated library. `paths`: module of each case -> its Rust path."""
    crate = plan["crate"]
    cases: list[str] = []
    for number, case in enumerate(plan.get("cases", [])):
        params, returns = case["params"], case["returns"]
        if case.get("unavailable") or case["module"] not in paths:
            if case["module"] not in paths and not case.get("unavailable"):
                case["unavailable"] = {"name": "ImportError", "message": "Module introuvable"}
            cases.append(f"fn ct_case_{number}() {{}}")
            continue
        body: list[str] = []
        try:
            if len(case["args"]) != len(params):
                raise Refused(f"Fonction {case['function']} : appel impossible avec {len(case['args'])} argument(s)")
            if returns["n"] == "struct" or any(_plain(p)["n"] == "struct" for p in params):
                raise Refused(f"Fonction {case['function']} : une structure n'a pas de valeur de test")
            for i, (value, kind) in enumerate(zip(case["args"], params, strict=True)):
                held = _plain(kind)
                _vec_check(value, held)
                if held["n"] == "array":
                    shape = _shape(value, held, True)
                    sized = {**held, "s": shape[0]}
                    body.append(f"let mut a{i}: {_rust_type(sized)} = {_rust_literal(value, held)};")
                else:
                    body.append(f"let mut a{i}: {_rust_type(held)} = {_rust_literal(value, held)};")
        except Refused as exc:
            case["unavailable"] = {"name": "TypeError", "message": str(exc)}
            cases.append(f"fn ct_case_{number}() {{}}")
            continue
        args = ", ".join(_rust_argument(i, p) for i, p in enumerate(params))
        call = f"{crate}::{paths[case['module']]}::{rust_name(case['function'])}({args})"
        body.append(f"{call};" if returns["n"] == "void" else f"let ct_r = {call};")
        body += ["let mut out = String::from(\"{\\\"value\\\":\");"]
        body += ["out.push_str(\"{\\\"t\\\":\\\"null\\\"}\");"] if returns["n"] == "void" else _rust_put("ct_r", returns)
        body.append("out.push_str(\",\\\"args_after\\\":[\");")
        for i, kind in enumerate(params):
            if i:
                body.append("out.push(',');")
            if kind["n"] == "ref" and kind["mut"] and kind["e"]["n"] not in ("array", "vec"):
                body += ["out.push_str(\"{\\\"t\\\":\\\"ref\\\",\\\"v\\\":\");", *_rust_put(f"a{i}", kind["e"]), "out.push('}');"]
            else:
                body += _rust_put(f"a{i}", _plain(kind))
        body += ["out.push_str(\"]}\");", "ct_write(&out);"]
        cases.append(f"fn ct_case_{number}() {{\n" + "\n".join("    " + line for line in body) + "\n}")
    dispatch = "\n".join(f"        {n} => ct_case_{n}()," for n in range(len(cases)))
    return "\n".join([
        "// Généré par le validateur pour ce plan. Ne pas modifier.",
        "#![allow(unused_mut, unused_variables, clippy::all)]", "", _RUST_HELPERS, "", *cases, "",
        "fn main() {",
        "    let case: usize = std::env::args().nth(1).and_then(|a| a.parse().ok()).unwrap_or(usize::MAX);",
        "    match case {", dispatch, "        _ => {}", "    }", "}", "",
    ])
