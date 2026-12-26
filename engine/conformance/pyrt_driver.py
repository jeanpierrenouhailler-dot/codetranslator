"""The Rust program that runs a plan of calls on code translated from Python (module pyrt).

The validator writes it for each plan from the translated modules: each case is a function of the
program, run in its own process by native.py, which captures what it prints. The arguments are
written as values of the plan (`J`), converted to the type of each parameter by the trait `Arg`: Rust
infers that type from the call. The result goes to /tmp/ct-result in the format of harness.py: the
returned value, or the Python exception, and the arguments after the call (a list the function
changed). A test function (tests mode) passes when it returns, fails when it raises.

A panic (an integer beyond i64, which Python would enlarge) ends the case without a result: native.py
reports it from the message of the panic.
"""

from __future__ import annotations

import math
import re
import struct
from pathlib import Path
from typing import Any

from languages.rust.from_python import rust_name
from languages.rust.generator import module_path

_FUNCTION = re.compile(r"^pub fn (?P<name>(?:r#)?\w+)\((?P<params>.*)\) -> pyrt::Result<.*> \{$", re.MULTILINE)

_HELPERS = r'''enum J {
    Null,
    Bool(bool),
    Int(i128),
    Float(f64),
    Str(&'static str),
    Arr(Vec<J>),
}

/// Un argument du plan, converti dans le type du paramètre (que Rust déduit de l'appel).
trait Arg: Sized {
    const NAME: &'static str;
    fn from_j(value: &J) -> Option<Self>;
}

impl Arg for i64 {
    const NAME: &'static str = "i64";
    fn from_j(value: &J) -> Option<i64> {
        match value {
            J::Int(n) => i64::try_from(*n).ok(),
            _ => None,
        }
    }
}

impl Arg for f64 {
    const NAME: &'static str = "f64";
    fn from_j(value: &J) -> Option<f64> {
        match value {
            J::Int(n) => Some(*n as f64),
            J::Float(x) => Some(*x),
            _ => None,
        }
    }
}

impl Arg for bool {
    const NAME: &'static str = "bool";
    fn from_j(value: &J) -> Option<bool> {
        match value {
            J::Bool(b) => Some(*b),
            _ => None,
        }
    }
}

impl Arg for String {
    const NAME: &'static str = "String";
    fn from_j(value: &J) -> Option<String> {
        match value {
            J::Str(s) => Some(s.to_string()),
            _ => None,
        }
    }
}

impl<T: Arg> Arg for pyrt::List<T> {
    const NAME: &'static str = "pyrt::List";
    fn from_j(value: &J) -> Option<pyrt::List<T>> {
        match value {
            J::Arr(items) => items.iter().map(T::from_j).collect::<Option<Vec<T>>>().map(pyrt::list),
            _ => None,
        }
    }
}

impl<T: Arg> Arg for Option<T> {
    const NAME: &'static str = "Option";
    fn from_j(value: &J) -> Option<Option<T>> {
        match value {
            J::Null => Some(None),
            other => T::from_j(other).map(Some),
        }
    }
}

fn ct_arg<T: Arg>(value: &J) -> Result<T, String> {
    T::from_j(value).ok_or_else(|| format!("Argument incompatible avec le type Rust {}", T::NAME))
}

fn ct_share<T: Clone>(value: &T) -> T {
    value.clone()
}

const LIMIT: usize = 10000;

fn ct_quote(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn ct_hex(n: i64) -> String {
    if n < 0 { format!("-0x{:x}", n.unsigned_abs()) } else { format!("0x{:x}", n) }
}

/// hex(int(x)) de Python pour un flottant entier, aussi au-delà de 2^64.
fn ct_hex_integral(x: f64) -> String {
    if x == 0.0 {
        return "0x0".to_string();
    }
    let bits = x.abs().to_bits();
    let exponent = ((bits >> 52) & 0x7ff) as i64;
    let mantissa = if exponent == 0 { (bits & ((1 << 52) - 1)) << 1 } else { (bits & ((1 << 52) - 1)) | (1 << 52) };
    let shift = exponent - 1075;
    let digits = if shift >= 0 {
        format!("{:x}{}", mantissa << (shift % 4), "0".repeat((shift / 4) as usize))
    } else {
        format!("{:x}", if shift <= -64 { 0 } else { mantissa >> (-shift) })
    };
    format!("{}0x{}", if x < 0.0 { "-" } else { "" }, digits)
}

/// Une valeur au format de harness.py.
fn ct_encode(value: &pyrt::Value, depth: usize) -> String {
    match value {
        pyrt::Value::None => "{\"t\":\"null\"}".to_string(),
        pyrt::Value::Bool(b) => format!("{{\"t\":\"bool\",\"v\":{}}}", b),
        pyrt::Value::Int(n) => format!("{{\"t\":\"int\",\"v\":\"{}\"}}", ct_hex(*n)),
        pyrt::Value::Float(x) => {
            if x.is_finite() && *x == x.trunc() && !(*x == 0.0 && x.is_sign_negative()) {
                format!("{{\"t\":\"float\",\"v\":\"{}\",\"integral\":true}}", ct_hex_integral(*x))
            } else {
                format!("{{\"t\":\"float\",\"v\":{}}}", ct_quote(&pyrt::float_repr(*x)))
            }
        }
        pyrt::Value::Str(s) if s.chars().count() <= LIMIT => format!("{{\"t\":\"string\",\"v\":{}}}", ct_quote(s)),
        pyrt::Value::Str(_) => "{\"t\":\"opaque\",\"v\":\"str\"}".to_string(),
        pyrt::Value::List(items) if items.len() <= LIMIT && depth < 20 => {
            let inner: Vec<String> = items.iter().map(|item| ct_encode(item, depth + 1)).collect();
            format!("{{\"t\":\"array\",\"v\":[{}]}}", inner.join(","))
        }
        pyrt::Value::List(_) => "{\"t\":\"opaque\",\"v\":\"list\"}".to_string(),
        pyrt::Value::Error(e) => format!("{{\"t\":\"opaque\",\"v\":{}}}", ct_quote(e.name)),
    }
}

fn ct_value<T: pyrt::PyValue>(value: &T) -> String {
    ct_encode(&value.value(), 0)
}

fn ct_error(error: &pyrt::Exception) -> String {
    let message: String = error.message.chars().take(LIMIT).collect();
    format!("{{\"name\":{},\"message\":{}}}", ct_quote(error.name), ct_quote(&message))
}

fn ct_write(out: &str) {
    use std::io::Write;
    let _ = std::io::stdout().flush();
    std::fs::write("/tmp/ct-result", out).expect("ct-result");
}

fn ct_unavailable(message: &str) {
    ct_write(&format!("{{\"unavailable\":{{\"name\":\"TypeError\",\"message\":{}}}}}", ct_quote(message)));
}'''


def _literal(value: Any) -> str:
    """A value of the plan as a J."""
    if value is None:
        return "J::Null"
    if isinstance(value, bool):
        return f"J::Bool({'true' if value else 'false'})"
    if isinstance(value, int):
        return f"J::Int({value})" if -(2**127) <= value < 2**127 else "J::Null"
    if isinstance(value, float):
        if math.isnan(value):
            return "J::Float(f64::NAN)"
        if math.isinf(value):
            return "J::Float(f64::INFINITY)" if value > 0 else "J::Float(f64::NEG_INFINITY)"
        return f"J::Float(f64::from_bits(0x{struct.unpack('>Q', struct.pack('>d', value))[0]:016x}))"
    if isinstance(value, str):  # a lone surrogate has no UTF-8 form: no String can receive it
        return "J::Null" if any(0xD800 <= ord(c) <= 0xDFFF for c in value) else f"J::Str({_rust_string(value)})"
    if isinstance(value, list):
        return "J::Arr(vec![" + ", ".join(_literal(v) for v in value) + "])"
    return "J::Null"


def _rust_string(text: str) -> str:
    out = []
    for char in text:
        if char in '"\\':
            out.append("\\" + char)
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{{{ord(char):x}}}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _functions(folder: Path, module: str) -> dict[str, str] | None:
    """Functions of a translated module -> their parameters; None when the module is missing."""
    path = (folder / module).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    return {m["name"].removeprefix("r#"): m["params"] for m in _FUNCTION.finditer(text)}


def _count(params: str) -> int:
    """Number of parameters of a signature (the types hold no comma at the top level)."""
    depth, count = 0, 1 if params.strip() else 0
    for char in params:
        depth += char in "<(["
        depth -= char in ">)]"
        count += char == "," and depth == 0
    return count


def driver(mode: str, plan: dict[str, Any], folder: Path) -> tuple[str, dict[str, Any]]:
    """driver.rs and the plan native.py runs (tests mode: one case per test function)."""
    crate = plan["crate"]
    cases: list[dict[str, Any]] = []
    bodies: list[str] = []
    if mode == "tests":
        for entry in plan.get("modules", []):
            functions = _functions(folder, entry["module"])
            if functions is None:
                cases.append({"id": entry["key"], "args": [], "unavailable": {"name": "ImportError", "message": "Module introuvable"}})
                bodies.append("")
                continue
            for name in sorted(n for n in functions if n.lower().startswith("test")):
                cases.append({"id": f"{entry['key']}::{name}", "args": [], "test": True})
                if functions[name].strip():
                    cases[-1]["unsupported"] = True
                    bodies.append('    ct_write("{\\"test\\":\\"unsupported\\",\\"message\\":\\"Test avec paramètres non pris en charge.\\"}");')
                    continue
                call = f"{crate}::{module_path(entry['module'])}::{rust_name(name)}()"
                bodies.append(
                    f"    match {call} {{\n"
                    '        Ok(_) => ct_write("{\\"test\\":\\"passed\\",\\"message\\":\\"\\"}"),\n'
                    '        Err(e) => ct_write(&format!("{{\\"test\\":\\"failed\\",\\"message\\":{}}}", ct_quote(&format!("{}: {}", e.name, e.message)))),\n'
                    "    }"
                )
    else:
        for case in plan.get("cases", []):
            case = dict(case)
            cases.append(case)
            functions = _functions(folder, case["module"])
            if functions is None or case["function"] not in functions:
                what = "Module introuvable" if functions is None else f"Fonction {case['function']} absente de {case['module']}"
                case["unavailable"] = {"name": "ImportError" if functions is None else "AttributeError", "message": what}
                bodies.append("")
                continue
            count = _count(functions[case["function"]])
            args = list(case["args"])
            defaults = list(case.get("defaults", []))
            if len(args) > count or len(args) + len(defaults) < count:
                bodies.append(f'    ct_unavailable("Fonction {case["function"]} : appel impossible avec {len(args)} argument(s)");')
                continue
            lines = []
            names = []
            for number, value in enumerate(args):
                lines.append(f"    let a{number} = match ct_arg(&{_literal(value)}) {{ Ok(v) => v, Err(m) => return ct_unavailable(&m) }};")
                names.append(f"a{number}")
            missing = defaults[len(defaults) - (count - len(args)):] if count > len(args) else []
            call_args = [f"ct_share(&{n})" for n in names] + list(missing)
            function = f"{crate}::{module_path(case['module'])}::{rust_name(case['function'])}"
            lines += [
                # A default value may read a constant of the module: its items are visible around the call only.
                f"    let outcome = {{\n        use {crate}::{module_path(case['module'])}::*;\n        {function}({', '.join(call_args)})\n    }};"
                if missing else f"    let outcome = {function}({', '.join(call_args)});",
                "    let after: Vec<String> = vec![" + ", ".join(f"ct_value(&{n})" for n in names) + "];",
                '    let after = after.join(",");',
                "    match outcome {",
                '        Ok(v) => ct_write(&format!("{{\\"value\\":{},\\"args_after\\":[{}]}}", ct_value(&v), after)),',
                '        Err(e) => ct_write(&format!("{{\\"error\\":{},\\"args_after\\":[{}]}}", ct_error(&e), after)),',
                "    }",
            ]
            bodies.append("\n".join(lines))
    functions_code = [f"fn ct_case_{n}() {{\n{body}\n}}" if body else f"fn ct_case_{n}() {{}}" for n, body in enumerate(bodies)]
    dispatch = "\n".join(f"        {n} => ct_case_{n}()," for n in range(len(bodies)))
    code = "\n".join([
        "// Généré par le validateur pour ce plan. Ne pas modifier.",
        "#![allow(unused_mut, unused_variables, unused_imports, unreachable_code, dead_code, clippy::all)]",
        f"use {crate}::pyrt;", "", _HELPERS, "", *functions_code, "",
        "fn main() {",
        "    let case: usize = std::env::args().nth(1).and_then(|a| a.parse().ok()).unwrap_or(usize::MAX);",
        "    match case {", dispatch, "        _ => {}", "    }", "}", "",
    ])
    return code, {**plan, "cases": cases}
