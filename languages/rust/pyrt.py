"""Rust code reproducing Python semantics (module `pyrt`), for the code translated from Python.

A translated file alone carries, in a child module `pyrt`, the blocks it uses; a translated project
has one shared module, src/pyrt.rs, with every block. Only the standard library is used: no crate to
download. The messages are those of CPython 3.13, so that an exception raised on both sides compares
equal. Rust has no Unicode database of Python's: the few tables Python relies on (printable
characters, white space, decimal digits) are taken from the `unicodedata` of the Python that runs
the engine, as for C++.

A Python exception is a value here: every translated function returns a `pyrt::Result`, and `?`
passes the exception to the caller, as Python does. A Rust panic (an integer that exceeds i64, which
Python would enlarge) stops the program: it is never caught by `except`.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from functools import lru_cache

from languages.cpp.runtime import _ranges

_SOURCE = r'''
// == core
/// Exception Python : son type (avec la hiérarchie de Python) et son message.
#[derive(Clone, Debug, PartialEq)]
pub struct Exception {
    pub name: &'static str,
    pub message: String,
}

/// Résultat d'une opération Python : une valeur, ou l'exception levée (transmise par `?`).
pub type Result<T> = std::result::Result<T, Exception>;

/// Sortie d'un bloc try ou except : suite normale, return, break ou continue.
pub enum Flow<T> {
    Next,
    Return(T),
    Break,
    Continue,
}

/// Type -> type parent, comme en Python : except LookupError intercepte IndexError et KeyError.
const PARENTS: &[(&str, &str)] = &[
    ("Exception", "BaseException"),
    ("ArithmeticError", "Exception"),
    ("ZeroDivisionError", "ArithmeticError"),
    ("OverflowError", "ArithmeticError"),
    ("LookupError", "Exception"),
    ("IndexError", "LookupError"),
    ("KeyError", "LookupError"),
    ("ValueError", "Exception"),
    ("TypeError", "Exception"),
    ("RuntimeError", "Exception"),
    ("NotImplementedError", "RuntimeError"),
    ("RecursionError", "RuntimeError"),
    ("AssertionError", "Exception"),
];

impl Exception {
    pub fn new(name: &'static str, message: impl Into<String>) -> Exception {
        Exception { name, message: message.into() }
    }

    /// `except name:` intercepte ce type et ses sous-types.
    pub fn is(&self, name: &str) -> bool {
        let mut current = self.name;
        loop {
            if current == name {
                return true;
            }
            match PARENTS.iter().find(|(child, _)| *child == current) {
                Some((_, parent)) => current = parent,
                None => return false,
            }
        }
    }
}

/// `raise name(message)`.
pub fn raise<T>(name: &'static str, message: impl Into<String>) -> Result<T> {
    Err(Exception::new(name, message))
}

/// Exception non interceptée : ce qu'affiche Python, et le code de sortie 1.
pub fn report(error: &Exception) -> i32 {
    use std::io::Write;
    let _ = std::io::stdout().flush();
    eprintln!("Traceback (most recent call last):");
    if error.message.is_empty() {
        eprintln!("{}", error.name);
    } else {
        eprintln!("{}: {}", error.name, error.message);
    }
    1
}

/// Point d'entrée : exécute le bloc __main__ ; une exception non interceptée termine le programme comme en Python.
pub fn run_program(body: fn() -> Result<()>) {
    use std::io::Write;
    match body() {
        Ok(()) => {
            let _ = std::io::stdout().flush();
        }
        Err(error) => std::process::exit(report(&error)),
    }
}

// == list
/// Liste Python : une référence partagée, comme en Python (l'appelé modifie la liste de l'appelant).
/// `clone()` partage la liste ; il ne la copie pas.
pub struct List<T>(std::rc::Rc<std::cell::RefCell<Vec<T>>>);

impl<T> Clone for List<T> {
    fn clone(&self) -> List<T> {
        List(std::rc::Rc::clone(&self.0))
    }
}

impl<T> Default for List<T> {
    fn default() -> List<T> {
        list(Vec::new())
    }
}

pub fn list<T>(items: Vec<T>) -> List<T> {
    List(std::rc::Rc::new(std::cell::RefCell::new(items)))
}

impl<T: Clone> List<T> {
    /// Index Python : négatif depuis la fin, exception hors des limites.
    pub fn position(&self, at: i64, message: &str) -> Result<usize> {
        let size = self.0.borrow().len() as i64;
        let position = if at < 0 { at + size } else { at };
        if position < 0 || position >= size {
            return raise("IndexError", message);
        }
        Ok(position as usize)
    }

    /// Lecture `values[at]`.
    pub fn get(&self, at: i64) -> Result<T> {
        let position = self.position(at, "list index out of range")?;
        Ok(self.0.borrow()[position].clone())
    }

    /// Écriture `values[at] = value`.
    pub fn set(&self, at: i64, value: T) -> Result<()> {
        let position = self.position(at, "list assignment index out of range")?;
        self.0.borrow_mut()[position] = value;
        Ok(())
    }

    pub fn append(&self, value: T) {
        self.0.borrow_mut().push(value);
    }

    /// Parcours par index, comme Python : les éléments ajoutés pendant la boucle sont parcourus.
    pub fn iter(&self) -> Items<T> {
        Items { values: self.clone(), at: 0 }
    }
}

pub struct Items<T> {
    values: List<T>,
    at: usize,
}

impl<T: Clone> Iterator for Items<T> {
    type Item = T;

    fn next(&mut self) -> Option<T> {
        let item = self.values.0.borrow().get(self.at).cloned();
        self.at += 1;
        item
    }
}

// == text
/// len() : caractères d'un texte (points de code, pas octets), éléments d'une liste.
pub trait Len {
    fn py_len(&self) -> i64;
}

impl Len for str {
    fn py_len(&self) -> i64 {
        self.chars().count() as i64
    }
}

impl Len for String {
    fn py_len(&self) -> i64 {
        self.chars().count() as i64
    }
}

impl<T> Len for List<T> {
    fn py_len(&self) -> i64 {
        self.0.borrow().len() as i64
    }
}

pub fn len<T: Len + ?Sized>(value: &T) -> i64 {
    value.py_len()
}

/// Lecture `text[at]` : un caractère, pas un octet.
pub fn char_at(text: &str, at: i64) -> Result<String> {
    let size = text.chars().count() as i64;
    let position = if at < 0 { at + size } else { at };
    if position < 0 || position >= size {
        return raise("IndexError", "string index out of range");
    }
    Ok(text.chars().nth(position as usize).map(String::from).unwrap_or_default())
}

/// Parcours d'un texte caractère par caractère.
pub fn chars(text: &str) -> Vec<String> {
    text.chars().map(String::from).collect()
}

// == arith
/// Division / de deux entiers : toujours décimale ; zéro lève ZeroDivisionError.
pub fn div_int(value: i64, divisor: i64) -> Result<f64> {
    if divisor == 0 {
        return raise("ZeroDivisionError", "division by zero");
    }
    Ok(value as f64 / divisor as f64)
}

/// Division / décimale : zéro lève ZeroDivisionError au lieu de donner l'infini.
pub fn div(value: f64, divisor: f64) -> Result<f64> {
    if divisor == 0.0 {
        return raise("ZeroDivisionError", "float division by zero");
    }
    Ok(value / divisor)
}

/// Division entière // : arrondie vers le bas (Rust arrondit vers zéro).
pub fn floordiv(value: i64, divisor: i64) -> Result<i64> {
    if divisor == 0 {
        return raise("ZeroDivisionError", "integer division or modulo by zero");
    }
    let quotient = value / divisor;
    Ok(if value % divisor != 0 && (value < 0) != (divisor < 0) { quotient - 1 } else { quotient })
}

/// Modulo % : le résultat a le signe du diviseur (en Rust, celui du dividende).
pub fn modulo(value: i64, divisor: i64) -> Result<i64> {
    if divisor == 0 {
        return raise("ZeroDivisionError", "integer modulo by zero");
    }
    if divisor == -1 {
        return Ok(0);
    }
    let rest = value % divisor;
    Ok(if rest != 0 && (rest < 0) != (divisor < 0) { rest + divisor } else { rest })
}

/// Division entière // de décimaux : le calcul de CPython (float_floor_div).
pub fn floordiv_float(value: f64, divisor: f64) -> Result<f64> {
    if divisor == 0.0 {
        return raise("ZeroDivisionError", "float floor division by zero");
    }
    let rest = value % divisor;
    let mut quotient = (value - rest) / divisor;
    if rest != 0.0 && (divisor < 0.0) != (rest < 0.0) {
        quotient -= 1.0;
    }
    if quotient == 0.0 {
        return Ok((0.0_f64).copysign(value / divisor));
    }
    let floor = quotient.floor();
    Ok(if quotient - floor > 0.5 { floor + 1.0 } else { floor })
}

/// Modulo % de décimaux : le calcul de CPython (float_rem).
pub fn modulo_float(value: f64, divisor: f64) -> Result<f64> {
    if divisor == 0.0 {
        return raise("ZeroDivisionError", "float modulo by zero");
    }
    let rest = value % divisor;
    if rest == 0.0 {
        return Ok((0.0_f64).copysign(divisor));
    }
    Ok(if (divisor < 0.0) != (rest < 0.0) { rest + divisor } else { rest })
}

/// Puissance entière, exposant entier positif connu. Au-delà de i64, Python agrandit l'entier :
/// ici le programme s'arrête (panic), sans donner de résultat faux.
pub fn ipow(base: i64, exponent: u32) -> i64 {
    match base.checked_pow(exponent) {
        Some(value) => value,
        None => panic!("attempt to multiply with overflow"),
    }
}

/// Puissance décimale : 0 ** -1 et le dépassement de la plage des flottants lèvent les exceptions de Python.
pub fn fpow(base: f64, exponent: f64) -> Result<f64> {
    if base == 0.0 && exponent < 0.0 {
        return raise("ZeroDivisionError", "0.0 cannot be raised to a negative power");
    }
    let result = base.powf(exponent);
    if result.is_infinite() && base.is_finite() && exponent.is_finite() {
        return raise("OverflowError", "(34, 'Numerical result out of range')");
    }
    Ok(result)
}

/// range() avec un pas autre que 1 : bornes évaluées une fois, pas négatif possible.
pub fn range(start: i64, stop: i64, step: i64) -> Range {
    Range { next: start as i128, stop: stop as i128, step: step as i128 }
}

pub struct Range {
    next: i128,
    stop: i128,
    step: i128,
}

impl Iterator for Range {
    type Item = i64;

    fn next(&mut self) -> Option<i64> {
        let inside = if self.step > 0 { self.next < self.stop } else { self.next > self.stop };
        if !inside {
            return None;
        }
        let value = self.next as i64;
        self.next += self.step;
        Some(value)
    }
}

// == unicode
{tables}

// == value
/// Une valeur vue comme Python la voit : pour ==, str(), repr() et print().
#[derive(Clone, Debug)]
pub enum Value {
    None,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    List(Vec<Value>),
    Error(Exception),
}

pub trait PyValue {
    fn value(&self) -> Value;
}

impl PyValue for () {
    fn value(&self) -> Value {
        Value::None
    }
}

impl PyValue for bool {
    fn value(&self) -> Value {
        Value::Bool(*self)
    }
}

impl PyValue for i64 {
    fn value(&self) -> Value {
        Value::Int(*self)
    }
}

impl PyValue for f64 {
    fn value(&self) -> Value {
        Value::Float(*self)
    }
}

impl PyValue for str {
    fn value(&self) -> Value {
        Value::Str(self.to_string())
    }
}

impl PyValue for String {
    fn value(&self) -> Value {
        Value::Str(self.clone())
    }
}

impl PyValue for Exception {
    fn value(&self) -> Value {
        Value::Error(self.clone())
    }
}

impl<T: PyValue> PyValue for Option<T> {
    fn value(&self) -> Value {
        match self {
            Some(inner) => inner.value(),
            None => Value::None,
        }
    }
}

impl<T: PyValue> PyValue for List<T> {
    fn value(&self) -> Value {
        Value::List(self.0.borrow().iter().map(PyValue::value).collect())
    }
}

/// Égalité == de Python : nombres par valeur exacte (1 == 1.0, True == 1), listes par contenu, None.
pub fn eq<A: PyValue + ?Sized, B: PyValue + ?Sized>(left: &A, right: &B) -> bool {
    equal(&left.value(), &right.value())
}

fn number(value: &Value) -> Option<Value> {
    match value {
        Value::Bool(flag) => Some(Value::Int(*flag as i64)),
        Value::Int(_) | Value::Float(_) => Some(value.clone()),
        _ => None,
    }
}

fn equal(left: &Value, right: &Value) -> bool {
    match (left, right) {
        (Value::None, Value::None) => true,
        (Value::Str(a), Value::Str(b)) => a == b,
        (Value::List(a), Value::List(b)) => a.len() == b.len() && a.iter().zip(b).all(|(x, y)| equal(x, y)),
        _ => match (number(left), number(right)) {
            (Some(Value::Int(a)), Some(Value::Int(b))) => a == b,
            (Some(Value::Float(a)), Some(Value::Float(b))) => a == b,
            (Some(Value::Int(a)), Some(Value::Float(b))) | (Some(Value::Float(b)), Some(Value::Int(a))) => {
                b == b.floor() && (-9223372036854775808.0..9223372036854775808.0).contains(&b) && b as i64 == a
            }
            _ => false,
        },
    }
}

/// Véracité Python : 0, texte vide, liste vide et None sont faux.
pub trait Truthy {
    fn truthy(&self) -> bool;
}

impl Truthy for bool {
    fn truthy(&self) -> bool {
        *self
    }
}

impl Truthy for i64 {
    fn truthy(&self) -> bool {
        *self != 0
    }
}

impl Truthy for f64 {
    fn truthy(&self) -> bool {
        *self != 0.0
    }
}

impl Truthy for str {
    fn truthy(&self) -> bool {
        !self.is_empty()
    }
}

impl Truthy for String {
    fn truthy(&self) -> bool {
        !self.is_empty()
    }
}

impl Truthy for () {
    fn truthy(&self) -> bool {
        false
    }
}

impl<T: Truthy> Truthy for Option<T> {
    fn truthy(&self) -> bool {
        self.as_ref().is_some_and(Truthy::truthy)
    }
}

impl<T> Truthy for List<T> {
    fn truthy(&self) -> bool {
        !self.0.borrow().is_empty()
    }
}

pub fn truthy<T: Truthy + ?Sized>(value: &T) -> bool {
    value.truthy()
}

/// Texte d'un flottant comme repr() : chiffres les plus courts, notation scientifique hors de [1e-4, 1e16[.
pub fn float_repr(value: f64) -> String {
    if value.is_nan() {
        return "nan".to_string();
    }
    if value.is_infinite() {
        return if value > 0.0 { "inf" } else { "-inf" }.to_string();
    }
    if value == 0.0 {
        return if value.is_sign_negative() { "-0.0" } else { "0.0" }.to_string();
    }
    let text = format!("{:e}", value.abs()); // chiffres les plus courts qui relisent le même nombre
    let (mantissa, exponent) = text.split_once('e').unwrap_or((&text, "0"));
    let exponent: i32 = exponent.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    let sign = if value < 0.0 { "-" } else { "" };
    if (-4..16).contains(&exponent) {
        if exponent < 0 {
            return format!("{}0.{}{}", sign, "0".repeat((-exponent - 1) as usize), digits);
        }
        let whole = (exponent + 1) as usize;
        if digits.len() <= whole {
            return format!("{}{}{}.0", sign, digits, "0".repeat(whole - digits.len()));
        }
        return format!("{}{}.{}", sign, &digits[..whole], &digits[whole..]);
    }
    let shown = if digits.len() == 1 { digits.clone() } else { format!("{}.{}", &digits[..1], &digits[1..]) };
    format!("{}{}e{}{:02}", sign, shown, if exponent < 0 { "-" } else { "+" }, exponent.abs())
}

/// repr() d'un texte : apostrophes ou guillemets et échappements de Python.
pub fn string_repr(text: &str) -> String {
    let delimiter = if text.contains('\'') && !text.contains('"') { '"' } else { '\'' };
    let mut out = String::from(delimiter);
    for c in text.chars() {
        match c {
            _ if c == delimiter || c == '\\' => {
                out.push('\\');
                out.push(c);
            }
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            _ if is_printable(c) => out.push(c),
            _ if (c as u32) < 0x100 => out.push_str(&format!("\\x{:02x}", c as u32)),
            _ if (c as u32) < 0x10000 => out.push_str(&format!("\\u{:04x}", c as u32)),
            _ => out.push_str(&format!("\\U{:08x}", c as u32)),
        }
    }
    out.push(delimiter);
    out
}

fn show(value: &Value, quoted: bool) -> String {
    match value {
        Value::None => "None".to_string(),
        Value::Bool(flag) => if *flag { "True" } else { "False" }.to_string(),
        Value::Int(number) => number.to_string(),
        Value::Float(number) => float_repr(*number),
        Value::Str(text) => if quoted { string_repr(text) } else { text.clone() },
        Value::List(items) => format!("[{}]", items.iter().map(|item| show(item, true)).collect::<Vec<_>>().join(", ")),
        Value::Error(error) => if quoted { format!("{}({})", error.name, string_repr(&error.message)) } else { error.message.clone() },
    }
}

/// str() de Python.
pub fn str<T: PyValue + ?Sized>(value: &T) -> String {
    show(&value.value(), false)
}

/// repr() de Python.
pub fn repr<T: PyValue + ?Sized>(value: &T) -> String {
    show(&value.value(), true)
}

// == convert
/// int() d'un décimal : troncature ; l'infini et NaN lèvent les exceptions de Python.
pub fn int_of_float(value: f64) -> Result<i64> {
    if value.is_nan() {
        return raise("ValueError", "cannot convert float NaN to integer");
    }
    if value.is_infinite() {
        return raise("OverflowError", "cannot convert float infinity to integer");
    }
    let whole = value.trunc();
    if !(-9223372036854775808.0..9223372036854775808.0).contains(&whole) {
        return raise("OverflowError", "int too large to convert to a Rust i64");
    }
    Ok(whole as i64)
}

/// Texte sans les espaces Unicode de début et de fin, comme str.strip().
fn strip(text: &str) -> Vec<char> {
    let points: Vec<char> = text.chars().collect();
    let first = points.iter().position(|c| !is_space(*c)).unwrap_or(points.len());
    let last = points.iter().rposition(|c| !is_space(*c)).map_or(first, |at| at + 1);
    points[first..last.max(first)].to_vec()
}

/// Chiffres ASCII d'un nombre Python (entier ou décimal), ou rien si le texte n'en est pas un.
fn ascii_number(text: &[char], decimal: bool) -> Option<String> {
    let mut out = String::new();
    let mut i = 0;
    if !text.is_empty() && (text[0] == '+' || text[0] == '-') {
        out.push(text[0]);
        i = 1;
    }
    let (mut digit, mut any, mut point, mut exponent) = (false, false, false, false);
    while i < text.len() {
        let c = text[i];
        if let Some(value) = digit_value(c) {
            out.push(char::from(b'0' + value as u8));
            digit = true;
            any = true;
        } else if c == '_' && digit && i + 1 < text.len() && digit_value(text[i + 1]).is_some() {
            digit = false;
        } else if decimal && c == '.' && !point && !exponent {
            out.push('.');
            point = true;
            digit = false;
        } else if decimal && (c == 'e' || c == 'E') && any && !exponent {
            out.push('e');
            exponent = true;
            any = false;
            digit = false;
            if i + 1 < text.len() && (text[i + 1] == '+' || text[i + 1] == '-') {
                i += 1;
                out.push(text[i]);
            }
        } else {
            return None;
        }
        i += 1;
    }
    if any { Some(out) } else { None }
}

/// int() d'un texte : mêmes formes que Python (espaces, signe, _ entre chiffres, chiffres Unicode).
pub fn int_of_str(text: &str) -> Result<i64> {
    match ascii_number(&strip(text), false) {
        None => raise("ValueError", format!("invalid literal for int() with base 10: {}", string_repr(text))),
        Some(digits) => match digits.parse::<i64>() {
            Ok(value) => Ok(value),
            Err(_) => raise("OverflowError", "int too large to convert to a Rust i64"),
        },
    }
}

/// float() d'un texte : mêmes formes que Python, dont inf, infinity et nan.
pub fn float_of_str(text: &str) -> Result<f64> {
    let body = strip(text);
    let word: String = body.iter().map(|c| if c.is_ascii() { c.to_ascii_lowercase() } else { '?' }).collect();
    let bare = word.strip_prefix(['+', '-']).unwrap_or(&word);
    if bare == "inf" || bare == "infinity" || bare == "nan" {
        let special = if bare == "nan" { f64::NAN } else { f64::INFINITY };
        return Ok(if word.starts_with('-') { -special } else { special });
    }
    match ascii_number(&body, true).and_then(|digits| digits.parse::<f64>().ok()) {
        Some(value) => Ok(value), // arrondi correct, débordement vers l'infini comme Python
        None => raise("ValueError", format!("could not convert string to float: {}", string_repr(text))),
    }
}

/// round() à un argument : entier le plus proche, les demis vers le pair.
pub fn round(value: f64) -> Result<i64> {
    int_of_float(value.round_ties_even())
}

/// math.sqrt : un nombre négatif lève ValueError.
pub fn sqrt(value: f64) -> Result<f64> {
    if value < 0.0 {
        return raise("ValueError", "math domain error");
    }
    Ok(value.sqrt())
}

/// math.floor et math.ceil rendent un entier.
pub fn floor(value: f64) -> Result<i64> {
    int_of_float(value.floor())
}

pub fn ceil(value: f64) -> Result<i64> {
    int_of_float(value.ceil())
}

/// min() de Python : la première valeur l'emporte en cas d'égalité ou de NaN.
pub fn min<T: PartialOrd + Clone>(values: &[T]) -> T {
    let mut best = values[0].clone();
    for value in &values[1..] {
        if *value < best {
            best = value.clone();
        }
    }
    best
}

/// max() de Python : la première valeur l'emporte en cas d'égalité ou de NaN.
pub fn max<T: PartialOrd + Clone>(values: &[T]) -> T {
    let mut best = values[0].clone();
    for value in &values[1..] {
        if *value > best {
            best = value.clone();
        }
    }
    best
}
'''

# block -> blocks it needs ("core" is always emitted)
_NEEDS: dict[str, tuple[str, ...]] = {
    "core": (), "list": (), "text": ("list",), "arith": (), "unicode": (), "value": ("list", "unicode"),
    "convert": ("value", "unicode"),
}


@lru_cache(maxsize=1)
def _tables() -> str:
    """The Unicode data of str.isprintable(), str.isspace() and int()/float() digits, in Rust."""
    hidden = _ranges(lambda c: not chr(c).isprintable())
    spaces = _ranges(lambda c: chr(c).isspace())
    zeros = [c for c in range(sys.maxunicode + 1) if unicodedata.decimal(chr(c), None) == 0]

    def table(name: str, items: list[tuple[int, int]]) -> str:
        rows = [", ".join(f"(0x{a:x}, 0x{b:x})" for a, b in items[i : i + 6]) for i in range(0, len(items), 6)]
        return f"const {name}: &[(u32, u32)] = &[\n    " + ",\n    ".join(rows) + ",\n];"

    digits = ", ".join(f"0x{z:x}" for z in zeros)
    return f"""\
// Données Unicode {unicodedata.unidata_version} de Python : caractères non imprimables, espaces, chiffres décimaux.
{table("NONPRINTABLE", hidden)}
{table("SPACES", spaces)}
const DIGIT_ZEROS: &[u32] = &[{digits}];

fn in_ranges(ranges: &[(u32, u32)], c: char) -> bool {{
    let point = c as u32;
    ranges.binary_search_by(|&(low, high)| if point < low {{ std::cmp::Ordering::Greater }} else if point > high {{ std::cmp::Ordering::Less }} else {{ std::cmp::Ordering::Equal }}).is_ok()
}}

pub fn is_printable(c: char) -> bool {{
    !in_ranges(NONPRINTABLE, c)
}}

pub fn is_space(c: char) -> bool {{
    in_ranges(SPACES, c)
}}

/// Valeur d'un chiffre décimal Unicode (0 à 9).
pub fn digit_value(c: char) -> Option<u32> {{
    let point = c as u32;
    DIGIT_ZEROS.iter().find(|&&zero| point >= zero && point < zero + 10).map(|&zero| point - zero)
}}"""


@lru_cache(maxsize=1)
def _blocks() -> dict[str, str]:
    found: dict[str, str] = {}
    for part in re.split(r"^// == ", _SOURCE.strip(), flags=re.M):
        if part:
            name, _, code = part.partition("\n")
            found[name.strip()] = code.strip().replace("{tables}", _tables()) if name.strip() == "unicode" else code.strip()
    return found


BLOCKS = tuple(_NEEDS)


def closure(names: set[str]) -> list[str]:
    """Blocks needed by `names`, core first, in the order of BLOCKS."""
    needed, pending = {"core"}, list(names)
    while pending:
        name = pending.pop()
        if name not in needed:
            needed.add(name)
            pending.extend(_NEEDS[name])
    return [n for n in BLOCKS if n in needed]


def runtime(names: set[str] | None = None) -> str:
    """The content of module pyrt: every block, or those `names` need."""
    chosen = list(BLOCKS) if names is None else closure(names)
    head = "//! Sémantique de Python en Rust (exceptions, listes partagées, division, texte des valeurs).\n" \
        "//! Généré par CodeTranslator : les messages sont ceux de CPython 3.13.\n" \
        "#![allow(dead_code, clippy::all)]\n"
    return head + "\n" + "\n\n".join(_blocks()[n] for n in chosen) + "\n"


def inline_module(names: set[str]) -> str:
    """`pub mod pyrt { ... }`, for a file translated alone."""
    body = runtime(names).replace("//! ", "// ").replace("#![allow(dead_code, clippy::all)]\n", "")
    inner = "\n".join(("    " + line) if line else "" for line in body.splitlines())
    return "/// Sémantique de Python en Rust : les fonctions utilisées par ce fichier.\n" \
        "#[allow(dead_code, clippy::all)]\npub mod pyrt {\n" + inner + "\n}\n"
