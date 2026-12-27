"""IR lowered from C# -> Python that behaves like the C# program on .NET 10.

The C# front end (languages/csharp/lower.py) writes the IR of the Java front end: the rules C# shares with Java (int
and long that wrap around, truncated division, chars as UTF-16 units, saturating conversions of doubles) are already
explicit, and what .NET defines differently is an api call `cs.*`. So this generator is the Java -> Python generator
(languages/python/from_java.py), which writes the shared rules with the helpers of jrt.py, plus the answers to `cs.*`,
written with the helpers of dnrt.py, the Python counterpart of the class dotnet.DotNet of C# -> Java:

- the text of a double, a float or a bool (`1E+16`, `True`), standard formats (`F2`, `N0`, `X8`...), alignment;
- parsing (int.Parse, double.Parse, Convert), Math.Round with its modes, int.MinValue / -1 (OverflowException);
- strings, StringBuilder and List<T> with the checks and the messages of .NET;
- exceptions: .NET's exceptions are those of jrt.py as C# -> Java maps them (THROWN and CAUGHT of
  languages/java/from_csharp.py), plus those of dnrt.py; `e.Message`, `e.GetType().Name`, the unhandled exception
  (`Unhandled exception. System.FormatException: ...`, code 134) read .NET's name and message from them.

Members keep their C# names (`Total`, `Add`): a Python name only changes when Python reserves it.
"""

from __future__ import annotations

from engine.ir.schema import IRClass, IRExpression, IRFunction, IRMethod, IRModule, IRType
from languages.java.from_csharp import CAUGHT, THROWN

from .from_java import _ATOM, _COMPARE, _FLOATING, INDENT, JavaPythonGenerator, _fqcn, _type, python_name

# The Python class of a Java exception named by THROWN or CAUGHT (jrt.py, or dnrt.py for those of DotNet).
_PYTHON_EXCEPTION = {"DotNet.ArithmeticException": "DotNetArithmeticException"}
_BITS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}
_CHAR_TESTS = {"IsDigit": "_n_is_digit", "IsLetter": "_n_is_letter", "IsLetterOrDigit": "_n_is_letter_or_digit",
               "IsWhiteSpace": "_n_is_white_space", "IsUpper": "_n_is_upper", "IsLower": "_n_is_lower",
               "IsPunctuation": "_n_is_punctuation", "IsSeparator": "_n_is_separator", "IsSymbol": "_n_is_symbol",
               "IsControl": "_n_is_control", "IsNumber": "_n_is_number"}
# cs.* calls that are one helper of dnrt.py with the same arguments.
_HELPERS = {
    "round": "_n_round", "listGet": "_n_get", "listSet": "_n_set", "listInsert": "_n_list_insert", "listRemoveAt": "_n_remove_at",
    "listRemove": "_n_list_remove", "listContains": "_n_list_contains", "listIndexOf": "_n_index_of_item",
    "listLastIndexOf": "_n_last_index_of_item", "arrayIndexOf": "_n_index_of_item", "sortList": "_n_sort", "sortArray": "_n_sort",
    "message": "_n_message", "typeName": "_n_net_name", "fullTypeName": "_n_full_name", "sbSet": "_n_sb_set",
    "sbSetLength": "_n_sb_set_length", "sbRemove": "_n_sb_remove", "sbReplace": "_n_sb_replace", "sbClear": "_n_sb_clear",
    "repeatChar": "_n_repeat", "exit": "_j_exit", "log": "_n_log", "truncate": "_n_truncate", "longToInt32": "_n_long_to_int",
    "parseInt": "_n_parse_int", "parseDouble": "_n_parse_double", "parseBool": "_n_parse_bool", "isBlank": "_n_is_blank",
    "compareDouble": "_n_dcompare", "equalsDouble": "_n_dequals", "indexOf": "_n_index_of", "substring": "_n_substring",
    "toUpper": "_n_to_upper", "toLower": "_n_to_lower", "trim": "_n_trim", "trimStart": "_n_trim_start", "trimEnd": "_n_trim_end",
    "padLeft": "_n_pad_left", "padRight": "_n_pad_right", "insert": "_n_insert", "remove": "_n_remove", "replace": "_n_replace",
    "splitChars": "_n_split_chars", "split": "_n_split",
}


def python_exception(java: str) -> str:
    """The Python class of a Java exception of THROWN or CAUGHT."""
    return _PYTHON_EXCEPTION.get(java, java.rsplit(".", 1)[-1])


def _kind(t: IRType | None) -> str:
    """What dnrt.py calls the type of a value (the text of an element of a list, a format)."""
    name = t.name if t is not None else ""
    if name == "f64":
        return "double"
    if name == "f32":
        return "float"
    if name == "bool":
        return "bool"
    if t is not None and _fqcn(t):
        return "object"
    return "other"


class CSharpPythonGenerator(JavaPythonGenerator):
    RUNTIME_FILES = ("jrt.py", "dnrt.py")
    RUNTIME_TITLE = ".NET 10"
    # The stack of .NET (8 Mio) holds about 260 000 calls of a small method, 130 000 of a method of three parameters.
    RECURSION_LIMIT = 250_000

    def generate(self, module: IRModule) -> tuple[str, list]:
        self.helper("_n_registered")  # the harness reads .NET's names and messages of exceptions through it
        return super().generate(module)

    def recursion_warning(self, m: IRMethod | IRFunction) -> str:
        return (f"{m.name} est récursive : la traduction porte la limite de profondeur de Python à {self.RECURSION_LIMIT:_} appels "
                "(.NET dépend de la taille de sa pile et de ses cadres : environ 260 000 appels d'une petite méthode) ; une "
                "récursion très profonde peut échouer d'un seul côté. Un débordement de pile arrête le programme avec le code "
                "134, en .NET comme dans la traduction.")

    # -- classes and exceptions ------------------------------------------------------------------
    def class_name(self, qualified: str) -> str:
        if qualified in THROWN:
            return self.helper(python_exception(THROWN[qualified]))
        return super().class_name(qualified)

    def caught(self, error_type: IRType) -> str:
        name = _fqcn(error_type) or ""
        if name not in CAUGHT:
            return self.class_name(name)
        names = [self.helper(python_exception(java)) for java in CAUGHT[name]]
        return names[0] if len(names) == 1 else f"({', '.join(names)})"

    def cls(self, cls: IRClass, statics: tuple[list, list, list], after: list[str]) -> str:
        """A class with objects and no ToString writes its full name, as .NET's object.ToString does."""
        text = super().cls(cls, statics, after)
        has_to_string = any(m.name == "toString" and not m.parameters for m in cls.methods)
        instance = any(not m.is_static for m in cls.methods) or any(f.scope == "field" for f in cls.fields)
        if not cls.base_types and not has_to_string and instance:
            text += f'\n\n{INDENT}def toString(self) -> str:\n{INDENT * 2}return "{self.qualified(cls.name)}"'
        return text

    def main_call(self, module: IRModule, primary: str) -> str:
        """Main (with or without string[] args, returning void or an exit code): run as .NET runs it."""
        functions = list(module.functions) + [m for c in module.classes if c.name == primary for m in c.methods if m.is_static]
        main = next((f for f in functions if f.name == "Main"), None)
        if main is None:
            return ""
        args = f", {self.helper('_n_args')}(sys.argv[1:])" if main.parameters else ""
        return f'if __name__ == "__main__":\n{INDENT}{self.helper("_n_run")}({python_name(primary)}.Main{args})'

    # -- values ----------------------------------------------------------------------------------
    def text_code(self, e: IRExpression) -> tuple[str, int]:
        """The text .NET writes for a value (ToString)."""
        name = _type(e)
        names = {"f64": "_n_dstr", "f32": "_n_fstr", "bool": "_n_bool"}
        if name in names:
            return f"{self.helper(names[name])}({self.expr(e)})", _ATOM
        return super().text_code(e)

    def call(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        if e.operator == "new" and callee in THROWN:
            args = list(e.operands)
            if callee == "System.ArgumentOutOfRangeException" and args:
                return f"{self.helper('_n_argument_out_of_range')}({self.args(args)})", _ATOM
            if callee == "System.ArgumentException" and len(args) == 2:
                return f"{self.class_name(callee)}({self.helper('_n_with_param')}({self.args(args)}))", _ATOM
            return f"{self.class_name(callee)}({self.args(args)})", _ATOM
        return super().call(e)

    # -- library ---------------------------------------------------------------------------------
    def api(self, e: IRExpression) -> tuple[str, int]:
        callee = e.callee or ""
        args = list(e.operands)
        x, r, h = self.expr, self.receiver, self.helper
        if callee.startswith("print."):
            err = callee.startswith("print.e")
            base = callee.removeprefix("print.e") if err else callee.removeprefix("print.")
            text = self.text(args[0]) if args else '""'
            return f"{h('_n_print')}({text}{', end=\"\"' if base == 'print' else ''}{', err=True' if err else ''})", _ATOM
        if not callee.startswith("cs."):
            return super().api(e)
        name = callee.removeprefix("cs.")
        if name == "str":
            return self.text_code(args[0])
        if name == "format":
            value, spec = args
            t = _type(value)
            if t == "char":
                return f"{h('_n_format')}(ord({x(value)}), {x(spec)}, 32)", _ATOM
            kind = '"double"' if t == "f64" else '"float"' if t == "f32" else str(_BITS.get(t, 32))
            return f"{h('_n_format')}({x(value)}, {x(spec)}, {kind})", _ATOM
        if name == "align":
            return f"{h('_n_align')}({self.text(args[0])}, {x(args[1])})", _ATOM
        if name.startswith("charIs"):
            return f"{h(_CHAR_TESTS[name.removeprefix('char')])}({x(args[0])})", _ATOM
        if name in ("div", "rem", "abs"):
            bits = _BITS.get(_type(e), 32)
            return f"{h('_n_' + name)}({self.args(args)}, {bits})", _ATOM
        if name == "sign":
            if _type(args[0]) in _FLOATING:
                return f"{h('_n_sign')}({x(args[0])})", _ATOM
            return f"{h('_j_signum')}({x(args[0])})", _ATOM
        if name in ("toInt32", "toInt64"):
            return f"{h('_n_to_integer')}({x(args[0])}, {32 if name == 'toInt32' else 64})", _ATOM
        if name == "parseLong":
            return f"{h('_n_parse_int')}({x(args[0])}, 64)", _ATOM
        if name == "join":
            items = args[1]
            elem = items.value_type.type_args[0] if items.value_type is not None and items.value_type.type_args else None
            return f'{h("_n_join")}({x(args[0])}, {x(items)}, "{_kind(elem)}")', _ATOM
        if name == "joinItems":
            return f"{r(args[0])}.join([{', '.join(self.text(item) for item in args[1:])}])", _ATOM
        if name in ("appendLine", "sbInsert"):
            texts = [x(args[0]), *(x(a) for a in args[1:-1]), *(self.text(a) for a in args[-1:] if len(args) > 1)]
            return f"{h('_n_append_line' if name == 'appendLine' else '_n_sb_insert')}({', '.join(texts)})", _ATOM
        if name == "reverseArray":
            return f"{r(args[0])}.reverse()", _ATOM
        if name in ("listFromArray", "toArray"):
            return f"list({x(args[0])})", _ATOM
        if name == "listOf":
            return f"[{self.args(args)}]", _ATOM
        if name in ("addAll", "addArray"):
            return f"{r(args[0])}.extend({x(args[1])})", _ATOM
        if name == "contains":
            return f"{x(args[1], _COMPARE + 1)} in {x(args[0], _COMPARE + 1)}", _COMPARE
        if name in ("startsWith", "endsWith"):
            return f"{r(args[0])}.{name.lower()}({x(args[1])})", _ATOM
        if name in ("isPositiveInfinity", "isNegativeInfinity"):
            self.std.add("math")
            return f"{x(args[0], _COMPARE + 1)} == {'-' if 'Negative' in name else ''}math.inf", _COMPARE
        if name in _HELPERS:
            return f"{h(_HELPERS[name])}({self.args(args)})", _ATOM
        self.refuse(f"Opération .NET « {name} » non traduite en Python.", e)
        return "None", _ATOM
