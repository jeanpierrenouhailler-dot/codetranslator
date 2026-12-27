""".NET semantics in Python: what a module translated from C# carries, on top of the Java semantics of jrt.py.

The C# front end (languages/csharp/lower.py) writes the IR the Java front end writes, with api calls `cs.*` where .NET
defines a result or an error differently from Java. C# -> Java answers them with the class dotnet.DotNet
(languages/java/dotnet/DotNet.java); this file is the same answer in Python, function by function, so that both
translations behave alike. The generator (languages/python/from_csharp.py) copies into each module the definitions
of jrt.py and of this file that the module uses.

As in DotNet.java, an operation Java and .NET share raises the Java exception of jrt.py (an index out of an array
raises ArrayIndexOutOfBoundsException), and .NET's name and message are read from it when they are shown:
`_n_net_name`, `_n_full_name`, `_n_message` (Exception.Message, the unhandled exception, the harness). The
exceptions .NET has and Java has not (FormatException, OverflowException...) are classes of this file. Every message
is the one of .NET 10 (culture invariante, as in the sandbox); `tests/test_phase5_csharp_to_python.py` checks them
against the `dotnet` of the machine. Names begin with `_n_`.
"""

# Its definitions use those of jrt.py (_j_class, RuntimeException...), copied before them into each module: F821.
# ruff: noqa: N801, N802, N818, E501, F821
# mypy: disable-error-code="name-defined"

import decimal as _n_decimal
import math as _n_math
import os as _n_os
import re as _n_re
import sys as _n_sys
import unicodedata as _n_unicodedata


# -- exceptions of .NET without a Java counterpart --------------------------------------------------
FormatException = _j_class("FormatException", RuntimeException, "dotnet.DotNet$FormatException")
DotNetArithmeticException = _j_class("DotNetArithmeticException", RuntimeException, "dotnet.DotNet$ArithmeticException")
OverflowException = _j_class("OverflowException", DotNetArithmeticException, "dotnet.DotNet$OverflowException")
ArgumentOutOfRangeException = _j_class("ArgumentOutOfRangeException", IllegalArgumentException, "dotnet.DotNet$ArgumentOutOfRangeException")
NotSupportedException = _j_class("NotSupportedException", RuntimeException, "dotnet.DotNet$NotSupportedException")

_N_OVERFLOW = "Arithmetic operation resulted in an overflow."
_N_OUT_OF_ARRAY = "Index was outside the bounds of the array."
_N_LIST_INDEX = "Index was out of range. Must be non-negative and less than the size of the collection."
_N_LIST_INDEX_OR_SIZE = "Index was out of range. Must be non-negative and less than or equal to the size of the collection."
# The messages of jrt.py for an index out of bounds: .NET says OUT_OF_ARRAY for all of them.
_N_JDK_INDEX = _n_re.compile(r"Index -?\d+ out of bounds for length -?\d+|index -?\d+, ?length -?\d+|String index out of range: -?\d+"
                             r"|begin -?\d+, end -?\d+, length -?\d+|offset -?\d+, count -?\d+, length -?\d+"
                             r"|Range \[-?\d+, -?\d+\) out of bounds for length -?\d+")
# .NET name (Type.Name) of the exceptions of jrt.py.
_N_LIBRARY_NAMES = {
    "java.lang.ArithmeticException": "DivideByZeroException", "java.lang.ArrayIndexOutOfBoundsException": "IndexOutOfRangeException",
    "java.lang.StringIndexOutOfBoundsException": "IndexOutOfRangeException", "java.lang.IndexOutOfBoundsException": "IndexOutOfRangeException",
    "java.lang.NegativeArraySizeException": "OverflowException", "java.lang.IllegalArgumentException": "ArgumentException",
    "java.lang.NumberFormatException": "ArgumentException", "java.lang.IllegalStateException": "InvalidOperationException",
    "java.util.ConcurrentModificationException": "InvalidOperationException",
    "java.lang.UnsupportedOperationException": "NotImplementedException", "java.lang.NullPointerException": "NullReferenceException",
    "java.lang.StackOverflowError": "StackOverflowException", "java.lang.ClassCastException": "InvalidCastException",
}
_N_DEFAULT_MESSAGES = {
    "ArgumentException": "Value does not fall within the expected range.",
    "ArgumentOutOfRangeException": "Specified argument was out of the range of valid values.",
    "InvalidOperationException": "Operation is not valid due to the current state of the object.",
    "NotImplementedException": "The method or operation is not implemented.",
    "NotSupportedException": "Specified method is not supported.",
    "FormatException": "One of the identified items was in an invalid format.",
    "OverflowException": _N_OVERFLOW,
    "ArithmeticException": "Overflow or underflow in the arithmetic operation.",
    "IndexOutOfRangeException": _N_OUT_OF_ARRAY,
    "DivideByZeroException": "Attempted to divide by zero.",
}


def _n_with_param(message, param):
    return f"{message} (Parameter '{param}')"


def _n_argument_out_of_range(param, message="Specified argument was out of the range of valid values."):
    return ArgumentOutOfRangeException(_n_with_param(message, param))


def _n_negative(param, value):
    return ArgumentOutOfRangeException(_n_with_param(f"{param} ('{value}') must be a non-negative value.", param) + f"\nActual value was {value}.")


def _n_greater(param, value, other):
    """ArgumentOutOfRangeException.ThrowIfGreaterThan."""
    return ArgumentOutOfRangeException(_n_with_param(f"{param} ('{value}') must be less than or equal to '{other}'.", param)
                                       + f"\nActual value was {value}.")


def _n_library(cls):
    """A class of the runtime (jrt.py or this file), not of the translated program."""
    return cls.__module__ == "builtins"


def _n_library_name(cls):
    java = cls._java_name
    if java.startswith("dotnet."):
        return java.rpartition("$")[2]
    return _N_LIBRARY_NAMES.get(java, "Exception")


def _n_net_name(exc):
    """Type.Name of an exception: the name of a class of the program, or the .NET name of a class of the runtime."""
    if isinstance(exc, RecursionError):
        return "StackOverflowException"
    cls = type(exc)
    if not _n_library(cls):
        return cls._java_name.rpartition(".")[2]
    return _n_library_name(cls)


def _n_full_name(exc):
    """Type.FullName: the namespace and the name."""
    if isinstance(exc, RecursionError):
        return "System.StackOverflowException"
    cls = type(exc)
    return "System." + _n_library_name(cls) if _n_library(cls) else cls._java_name


def _n_message(exc):
    """Exception.Message: the message given, or the one .NET gives by default."""
    if isinstance(exc, RecursionError):
        return "Operation caused a stack overflow."
    m = exc.getMessage()
    if isinstance(exc, ArithmeticException):
        return "Attempted to divide by zero." if m is None or m == "/ by zero" else m
    if isinstance(exc, (ArrayIndexOutOfBoundsException, StringIndexOutOfBoundsException)):
        return _N_OUT_OF_ARRAY if m is None or _N_JDK_INDEX.fullmatch(m) else m
    if isinstance(exc, NegativeArraySizeException):
        return _N_OVERFLOW
    if isinstance(exc, ConcurrentModificationException):
        return "Collection was modified; enumeration operation may not execute."
    if isinstance(exc, StackOverflowError):
        return "Operation caused a stack overflow."
    if m is not None:
        return m
    cls = type(exc)
    while not _n_library(cls):
        cls = cls.__bases__[0]
    name = _n_library_name(cls)
    if name in _N_DEFAULT_MESSAGES:
        return _N_DEFAULT_MESSAGES[name]
    return f"Exception of type '{'System.Exception' if _n_library(type(exc)) else type(exc)._java_name}' was thrown."


def _n_register():
    """The harness reads .NET's names and messages from the shared module, whatever module raised."""
    shared = _j_shared()
    shared.net_name = _n_net_name
    shared.net_message = _n_message
    return True


_n_registered = _n_register()


# -- program ---------------------------------------------------------------------------------------
def _n_out(text):
    """A .NET string written out in UTF-8: a surrogate pair becomes its character, a lone surrogate U+FFFD."""
    if text.isascii() or not any("\ud800" <= c <= "\udfff" for c in text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _n_print(text, end="\n", err=False):
    """Console.Write and WriteLine (Console.Error with err)."""
    stream = _n_sys.stderr if err else _n_sys.stdout
    stream.write(_n_out(text) + end)


def _n_unhandled(exc):
    """An unhandled exception: .NET writes its name and message, then aborts the process (SIGABRT, code 134)."""
    _n_sys.stdout.flush()
    _n_sys.stderr.write(f"Unhandled exception. {_n_out(_n_full_name(exc))}: {_n_out(_n_message(exc))}\n")
    _n_sys.stderr.flush()
    _n_os._exit(134)


def _n_run(main, *args):
    """Runs Main as .NET does: an exception that escapes it ends the program (code 134); the int Main returns is
    the exit code."""
    try:
        code = main(*args)
    except RecursionError:  # .NET cannot catch a stack overflow: it writes it and aborts the process
        _n_sys.stdout.flush()
        _n_sys.stderr.write("Stack overflow.\n")
        _n_sys.stderr.flush()
        _n_os._exit(134)
    except Throwable as exc:
        _n_unhandled(exc)
    else:
        _n_sys.stdout.flush()
        if code is not None:
            _j_exit(code)


def _n_args(argv):
    """The arguments of Main: strings of UTF-16 units."""
    return [_j_utf16(arg) for arg in argv]


# -- text of values ----------------------------------------------------------------------------------
def _n_bool(b):
    return "True" if b else "False"


def _n_layout(digits, e, precision):
    """d.ddd x 10^e as .NET writes it: in scientific notation when e < -4 or e >= precision (17 or 9)."""
    if e >= precision or e < -4:
        mantissa = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
        return f"{mantissa}E{'-' if e < 0 else '+'}{abs(e):02d}"
    if e < 0:
        return "0." + "0" * (-e - 1) + digits
    if len(digits) <= e + 1:
        return digits + "0" * (e + 1 - len(digits))
    return digits[:e + 1] + "." + digits[e + 1:]


def _n_float_digits(x):
    """The shortest decimal digits that read back as the 32-bit float x (the nearest when several do)."""
    for precision in range(1, 10):
        text = f"{x:.{precision - 1}e}"
        if _j_f32_exact(_n_decimal.Decimal(text)) == x:
            return _j_shortest(float(text), lambda v: text)
    return _j_shortest(x, repr)


def _n_number_text(x, digits_of, precision):
    if x != x:
        return "NaN"
    if x in (_n_math.inf, -_n_math.inf):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "-0" if _n_math.copysign(1.0, x) < 0 else "0"
    digits, exp = digits_of(abs(x))  # value = 0.<digits> * 10^exp
    return ("-" if x < 0 else "") + _n_layout(digits, exp - 1, precision)


def _n_dstr(x):
    """double.ToString(): the shortest digits that read back as x."""
    return _n_number_text(float(x), lambda v: _j_shortest(v, repr), 17)


def _n_fstr(x):
    """float.ToString()."""
    return _n_number_text(float(x), _n_float_digits, 9)


def _n_text(value, kind):
    """The text of a value of a known type (an element of a list or an array)."""
    if kind == "double":
        return _n_dstr(value)
    if kind == "float":
        return _n_fstr(value)
    if kind == "bool":
        return _n_bool(value)
    if kind == "object":
        return value.toString()
    return str(value)


# -- standard formats (F, N, E, D, X, P) ----------------------------------------------------------------
def _n_format(value, spec, kind):
    """value.ToString(spec) and {value:spec}; kind is double, float or the size in bits of an integer."""
    letter = spec[0]
    digits = int(spec[1:]) if len(spec) > 1 else -1
    if kind in ("double", "float"):
        if value != value:
            return "NaN"
        if value in (_n_math.inf, -_n_math.inf):
            return "Infinity" if value > 0 else "-Infinity"
        return _n_fixed(_n_decimal.Decimal(value).copy_abs(), _n_math.copysign(1.0, value) < 0, letter, digits)
    upper = letter.upper()
    if upper == "D":
        text = str(abs(value))
        return ("-" if value < 0 else "") + text.rjust(digits, "0")
    if upper == "X":
        text = format(value & ((1 << kind) - 1), "x")
        if letter == "X":
            text = text.upper()
        return text.rjust(digits, "0")
    return _n_fixed(_n_decimal.Decimal(abs(value)), value < 0, letter, digits)


_N_EXACT = _n_decimal.Context(prec=2000, rounding=_n_decimal.ROUND_HALF_EVEN, Emin=-9999, Emax=9999)


def _n_scale(number, digits):
    """number rounded to `digits` decimals, halves to even (the exact value of the double: BigDecimal in DotNet.java)."""
    return number.quantize(_n_decimal.Decimal(1).scaleb(-digits, _N_EXACT), context=_N_EXACT)


def _n_plain(number):
    return format(number, "f")


def _n_group(plain):
    whole, dot, rest = plain.partition(".")
    out = []
    for i, c in enumerate(whole):
        if i > 0 and (len(whole) - i) % 3 == 0:
            out.append(",")
        out.append(c)
    return "".join(out) + dot + rest


def _n_fixed(number, negative, letter, digits):
    upper = letter.upper()
    if upper == "F":
        body = _n_plain(_n_scale(number, 2 if digits < 0 else digits))
    elif upper == "N":
        body = _n_group(_n_plain(_n_scale(number, 2 if digits < 0 else digits)))
    elif upper == "P":
        body = _n_group(_n_plain(_n_scale(number.scaleb(2, _N_EXACT), 2 if digits < 0 else digits))) + " %"
    elif upper == "E":
        body = _n_scientific(number, 6 if digits < 0 else digits, letter == "e")
    else:
        raise FormatException("Format specifier was invalid.")
    return "-" + body if negative else body


def _n_scientific(number, digits, lower):
    exponent = 0
    if number != 0:
        exponent = number.adjusted()
        mantissa = _n_scale(number.scaleb(-exponent, _N_EXACT), digits)
        if mantissa >= 10:
            exponent += 1
            mantissa = _n_scale(number.scaleb(-exponent, _N_EXACT), digits)
    else:
        mantissa = _n_scale(number, digits)
    sign = "-" if exponent < 0 else "+"
    return f"{_n_plain(mantissa)}{'e' if lower else 'E'}{sign}{abs(exponent):03d}"


def _n_align(text, width):
    """{value,width}: right-aligned (positive width) or left-aligned (negative)."""
    size = abs(width)
    if len(text) >= size:
        return text
    pad = " " * (size - len(text))
    return pad + text if width > 0 else text + pad


# -- parsing numbers -----------------------------------------------------------------------------------
def _n_trim_number(s):
    end = len(s)
    while end > 0 and s[end - 1] == "\x00":
        end -= 1
    s = s[:end]
    return s.strip(" \t\n\x0b\x0c\r")


def _n_bad_format(s):
    return FormatException(f"The input string '{s}' was not in a correct format.")


def _n_parse_int(s, bits=32):
    """int.Parse and long.Parse (Convert.ToInt32 and ToInt64 of a string)."""
    t = _n_trim_number(s)
    body = t[1:] if t[:1] in ("+", "-") else t
    if not body or any(not "0" <= c <= "9" for c in body):
        raise _n_bad_format(s)
    value = -int(body) if t[:1] == "-" else int(body)
    if not -(1 << (bits - 1)) <= value < (1 << (bits - 1)):
        raise OverflowException(f"Value was either too large or too small for an {'Int32' if bits == 32 else 'Int64'}.")
    return value


_N_FLOAT = _n_re.compile(r"[+-]?([0-9][0-9,]*)?(\.[0-9]*)?([eE][+-]?[0-9]+)?")


def _n_parse_double(s):
    """double.Parse (Convert.ToDouble of a string), culture invariante."""
    t = _n_trim_number(s)
    body = t
    negative = False
    if body[:1] in ("+", "-"):
        negative = body[0] == "-"
        body = body[1:]
    if body.lower() == "infinity":
        return -_n_math.inf if negative else _n_math.inf
    if body.lower() == "nan":
        return _n_math.nan
    if not _N_FLOAT.fullmatch(t):
        raise _n_bad_format(s)
    mantissa = _n_re.split("[eE]", body)[0]
    if not any("0" <= c <= "9" for c in mantissa):
        raise _n_bad_format(s)
    value = float(body.replace(",", ""))
    return -value if negative else value


def _n_parse_bool(s):
    t = s.strip()
    while t.endswith("\x00"):
        t = t[:-1].strip()
    if t.lower() == "true":
        return True
    if t.lower() == "false":
        return False
    raise FormatException(f"String '{s}' was not recognized as a valid Boolean.")


def _n_to_integer(value, bits):
    """Convert.ToInt32 and ToInt64 of a double: rounded to even, OverflowException out of range."""
    high, low = (2147483647.5, -2147483648.5) if bits == 32 else (9223372036854775807.5, -9223372036854775808.5)
    if value >= 0:
        if value < high:
            whole = int(value)
            dif = value - whole
            return whole + 1 if dif > 0.5 or dif == 0.5 and whole & 1 else whole
    elif value >= low:
        whole = int(value)
        dif = value - whole
        return whole - 1 if dif < -0.5 or dif == -0.5 and whole & 1 else whole
    raise OverflowException("Value was either too large or too small for an Int32." if bits == 32 else _N_OVERFLOW)


def _n_long_to_int(value):
    if not -(1 << 31) <= value < (1 << 31):
        raise OverflowException("Value was either too large or too small for an Int32.")
    return value


# -- arithmetic --------------------------------------------------------------------------------------
def _n_div(a, b, bits):
    """/ of integers: int.MinValue / -1 overflows in .NET (Java gives int.MinValue)."""
    if b == -1 and a == -(1 << (bits - 1)):
        raise OverflowException(_N_OVERFLOW)
    return _j_quotient(a, b)


def _n_rem(a, b, bits):
    if b == -1 and a == -(1 << (bits - 1)):
        raise OverflowException(_N_OVERFLOW)
    return _j_rem(a, b)


def _n_abs(a, bits):
    if a == -(1 << (bits - 1)):
        raise OverflowException("Negating the minimum value of a twos complement number is invalid.")
    return abs(a)


def _n_sign(a):
    """Math.Sign of a double: NaN is refused."""
    if a != a:
        raise DotNetArithmeticException("Function does not accept floating point Not-a-Number values.")
    return 1 if a > 0 else -1 if a < 0 else 0


def _n_truncate(x):
    return _j_ceil(x) if x < 0 else _j_floor(x)


def _n_log(a, base):
    """Math.Log(a, base), with the special cases of .NET."""
    if a != a:
        return a
    if base != base:
        return base
    if base == 1:
        return _n_math.nan
    if a != 1 and (base == 0 or base == _n_math.inf):
        return _n_math.nan
    return _j_ddiv(_j_log(a), _j_log(base))


_N_POWERS = [1e0, 1e1, 1e2, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8, 1e9, 1e10, 1e11, 1e12, 1e13, 1e14, 1e15]


def _n_round(value, digits, mode):
    """Math.Round(value, digits, mode) as .NET computes it."""
    if digits < 0 or digits > 15:
        raise _n_argument_out_of_range("digits", "Rounding digits must be between 0 and 15, inclusive.")
    if abs(value) < 1e16:
        power = _N_POWERS[digits]
        value *= power
        if mode == "away":
            value = _n_truncate(value + _n_math.copysign(0.49999999999999994, value))
        elif mode == "zero":
            value = _n_truncate(value)
        elif mode == "floor":
            value = _j_floor(value)
        elif mode == "ceiling":
            value = _j_ceil(value)
        else:
            value = _j_rint(value)
        value /= power
    return value


def _n_dcompare(a, b):
    """double.CompareTo: NaN before every number, -0 equal to 0."""
    if a < b:
        return -1
    if a > b:
        return 1
    if a == b:
        return 0
    if a != a:
        return 0 if b != b else -1
    return 1


def _n_dequals(a, b):
    """double.Equals: NaN equal to NaN, -0 equal to 0."""
    return a == b or a != a and b != b


def _n_same(a, b):
    return _n_dequals(a, b) if type(a) is float and type(b) is float else a == b


# -- chars ---------------------------------------------------------------------------------------------
# .NET 10 follows Unicode 16, Python 3.13 Unicode 15.1: the characters of the BMP whose category differs (read from .NET).
_N_CATEGORIES = {
    "\u0897": "Mn", "\u1b4e": "Po", "\u1b4f": "Po", "\u1b7f": "Po", "\u1c89": "Lu", "\u1c8a": "Ll", "\u2427": "So", "\u2428": "So",
    "\u2429": "So", "\u31e4": "So", "\u31e5": "So", "\ua7cb": "Lu", "\ua7cc": "Lu", "\ua7cd": "Ll", "\ua7da": "Lu", "\ua7db": "Ll",
    "\ua7dc": "Lu",
}


def _n_category(c):
    return _N_CATEGORIES.get(c) or _n_unicodedata.category(c)


def _n_is_white_space(c):
    if c == " " or "\t" <= c <= "\r" or c in "\x85\xa0":
        return True
    return _n_category(c) in ("Zs", "Zl", "Zp")


def _n_is_digit(c):
    return _n_category(c) == "Nd"


def _n_is_letter(c):
    return _n_category(c) in ("Lu", "Ll", "Lt", "Lm", "Lo")


def _n_is_letter_or_digit(c):
    return _n_is_letter(c) or _n_is_digit(c)


def _n_is_upper(c):
    return _n_category(c) == "Lu"


def _n_is_lower(c):
    return _n_category(c) == "Ll"


def _n_is_number(c):
    return _n_category(c) in ("Nd", "Nl", "No")


def _n_is_punctuation(c):
    return _n_category(c) in ("Pc", "Pd", "Ps", "Pe", "Pi", "Pf", "Po")


def _n_is_symbol(c):
    return _n_category(c) in ("Sm", "Sc", "Sk", "So")


def _n_is_separator(c):
    return _n_category(c) in ("Zs", "Zl", "Zp")


def _n_is_control(c):
    return _n_category(c) == "Cc"


# -- strings -------------------------------------------------------------------------------------------
def _n_substring(s, start, length=None):
    if start < 0:
        raise _n_negative("startIndex", start)
    if length is not None and length < 0:
        raise _n_negative("length", length)
    if start > len(s):
        raise _n_argument_out_of_range("startIndex", "startIndex cannot be larger than length of string.")
    if length is None:
        return s[start:]
    if length > len(s) - start:
        raise _n_argument_out_of_range("length", "Index and length must refer to a location within the string.")
    return s[start:start + length]


def _n_index_of(s, value, start):
    if start < 0 or start > len(s):
        raise _n_argument_out_of_range("startIndex", _N_LIST_INDEX_OR_SIZE)
    return s.find(value, start)


# Simple case mappings of .NET's invariant culture that Python's full mappings do not give (read from .NET): ı and ſ
# stay, and the pairs of Unicode 16.
_N_UPPER = {"\u0131": "\u0131", "\u017f": "\u017f", "\u019b": "\ua7dc", "\u0264": "\ua7cb", "\u1c8a": "\u1c89",
            "\ua7cd": "\ua7cc", "\ua7db": "\ua7da"}
_N_LOWER = {"\u1c89": "\u1c8a", "\ua7cb": "\u0264", "\ua7cc": "\ua7cd", "\ua7da": "\ua7db", "\ua7dc": "\u019b"}


def _n_case_char(c, upper):
    """One character mapped alone (ß stays ß; ᾀ becomes ᾈ, its simple mapping, which Python gives as its title case)."""
    table = _N_UPPER if upper else _N_LOWER
    if c in table:
        return table[c]
    mapped = c.upper() if upper else c.lower()
    if len(mapped) == 1:
        return mapped
    if upper:
        title = c.title()
        if len(title) == 1:
            return title
    return c


def _n_case(s, upper):
    """ToUpperInvariant and ToLowerInvariant: each character (a surrogate pair is one) mapped alone."""
    if s.isascii():
        return s.upper() if upper else s.lower()
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if "\ud800" <= c <= "\udbff" and i + 1 < len(s) and "\udc00" <= s[i + 1] <= "\udfff":
            whole = chr(0x10000 + ((ord(c) - 0xD800) << 10) + (ord(s[i + 1]) - 0xDC00))
            out.append(_j_utf16(_n_case_char(whole, upper)))
            i += 2
            continue
        out.append(c if "\ud800" <= c <= "\udfff" else _n_case_char(c, upper))
        i += 1
    return "".join(out)


def _n_to_upper(s):
    return _n_case(s, True)


def _n_to_lower(s):
    return _n_case(s, False)


def _n_chars(chars):
    """The characters given to Trim or Split: several arguments, or one array of them."""
    if len(chars) == 1 and isinstance(chars[0], list):
        return chars[0]
    return chars


def _n_trimmed(c, chars):
    return _n_is_white_space(c) if not chars else c in chars


def _n_trim_start(s, *chars):
    chars = _n_chars(chars)
    i = 0
    while i < len(s) and _n_trimmed(s[i], chars):
        i += 1
    return s[i:]


def _n_trim_end(s, *chars):
    chars = _n_chars(chars)
    i = len(s)
    while i > 0 and _n_trimmed(s[i - 1], chars):
        i -= 1
    return s[:i]


def _n_trim(s, *chars):
    return _n_trim_end(_n_trim_start(s, *chars), *chars)


def _n_is_blank(s):
    """string.IsNullOrWhiteSpace."""
    return all(_n_is_white_space(c) for c in s)


def _n_pad_left(s, width, c=" "):
    if width < 0:
        raise _n_negative("totalWidth", width)
    return s if len(s) >= width else c * (width - len(s)) + s


def _n_pad_right(s, width, c=" "):
    if width < 0:
        raise _n_negative("totalWidth", width)
    return s if len(s) >= width else s + c * (width - len(s))


def _n_repeat(c, count):
    """new string(c, count)."""
    if count < 0:
        raise _n_negative("count", count)
    return c * count


def _n_insert(s, index, value):
    if index < 0 or index > len(s):  # .NET compares the index as an unsigned number, and shows it so
        raise _n_greater("startIndex", index & 0xFFFFFFFF, len(s))
    return s[:index] + value + s[index:]


def _n_remove(s, start, count=None):
    if count is None:
        if start < 0:
            raise _n_argument_out_of_range("startIndex", "StartIndex cannot be less than zero.")
        if start > len(s):
            raise _n_argument_out_of_range("startIndex", "startIndex cannot be larger than length of string.")
        return s[:start]
    if start < 0:
        raise _n_negative("startIndex", start)
    if count < 0:
        raise _n_negative("count", count)
    if count > len(s) - start:
        raise _n_greater("count", count, len(s) - start)
    return s[:start] + s[start + count:]


def _n_replace(s, old, new):
    if old == "":
        raise IllegalArgumentException(_n_with_param("The value cannot be an empty string.", "oldValue"))
    return s.replace(old, new)


def _n_split_chars(s, *separators):
    """string.Split(char...): every separator cuts, empty pieces kept; no separator: the white spaces."""
    separators = _n_chars(separators)
    parts = []
    start = 0
    for i, c in enumerate(s):
        if _n_trimmed(c, separators):
            parts.append(s[start:i])
            start = i + 1
    parts.append(s[start:])
    return parts


def _n_split(s, separator):
    """string.Split(string): an empty separator gives the whole string."""
    if separator == "":
        return [s]
    return s.split(separator)


def _n_join(sep, items, kind):
    return sep.join(_n_text(item, kind) for item in items)


# -- StringBuilder ---------------------------------------------------------------------------------------
def _n_append_line(sb, text=""):
    return sb.append(text).append("\n")


def _n_sb_insert(sb, index, text):
    if index < 0 or index > sb.length():
        raise _n_argument_out_of_range("index", _N_LIST_INDEX_OR_SIZE)
    return sb.insert(index, text)


def _n_sb_remove(sb, start, length):
    if start < 0:
        raise _n_negative("startIndex", start)
    if length < 0:
        raise _n_negative("length", length)
    if length > sb.length() - start:
        raise _n_argument_out_of_range("length", _N_LIST_INDEX_OR_SIZE)
    del sb._units[start:start + length]
    return sb


def _n_sb_replace(sb, old, new):
    if old == "":
        raise IllegalArgumentException(_n_with_param("The value cannot be an empty string.", "oldValue"))
    sb._units = list(sb.toString().replace(old, new))
    return sb


def _n_sb_clear(sb):
    sb._units = []
    return sb


def _n_sb_set_length(sb, length):
    if length < 0:
        raise _n_negative("value", length)
    sb.setLength(length)


def _n_sb_set(sb, index, c):
    if index < 0 or index >= sb.length():
        raise _n_argument_out_of_range("index", _N_LIST_INDEX)
    sb.setCharAt(index, c)


# -- lists and arrays ------------------------------------------------------------------------------------
def _n_get(lst, index):
    if index < 0 or index >= len(lst):
        raise _n_argument_out_of_range("index", _N_LIST_INDEX)
    return lst[index]


def _n_set(lst, index, value):
    if index < 0 or index >= len(lst):
        raise _n_argument_out_of_range("index", _N_LIST_INDEX)
    lst[index] = value


def _n_list_insert(lst, index, value):
    if index < 0 or index > len(lst):
        raise _n_argument_out_of_range("index", "Index must be within the bounds of the List.")
    lst.insert(index, value)


def _n_remove_at(lst, index):
    if index < 0 or index >= len(lst):
        raise _n_argument_out_of_range("index", _N_LIST_INDEX)
    del lst[index]


def _n_index_of_item(items, value):
    for i, item in enumerate(items):
        if _n_same(item, value):
            return i
    return -1


def _n_last_index_of_item(items, value):
    for i in range(len(items) - 1, -1, -1):
        if _n_same(items[i], value):
            return i
    return -1


def _n_list_contains(lst, value):
    return _n_index_of_item(lst, value) >= 0


def _n_list_remove(lst, value):
    i = _n_index_of_item(lst, value)
    if i < 0:
        return False
    del lst[i]
    return True


def _n_sort_key(value):
    """The order of List.Sort and Array.Sort: NaN before every number, -0 equal to 0."""
    if type(value) is float:
        return (0, 0.0) if value != value else (1, value + 0.0)
    return value


def _n_sort(items):
    items.sort(key=_n_sort_key)
