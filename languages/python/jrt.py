"""Java semantics in Python: the code that a module translated from Java carries.

The generator (languages/python/from_java.py) copies into each module only the definitions it uses (and
those they use), in the order of this file, so a translated module stays standalone. Every message is the
one of Java 21, so that an exception thrown on both sides compares equal; `tests/test_phase5_java_to_python.py`
checks them against the `java` of the machine.

Conventions: Java's int, long, short and byte are Python ints kept in their range by `_j_int`, `_j_long`,
`_j_short` and `_j_byte`; double is float, and float a float rounded to 32 bits by `_j_f32`; char is a
string of one UTF-16 unit; String is a str whose characters are UTF-16 units (a character outside the BMP
is two surrogates, as in Java), converted only when it is written out; boolean is bool; an array or an
ArrayList is a list; List.of(...) is a tuple and Arrays.asList(...) a `_JFixedList`. The exception classes
keep the names of Java's, except Exception and AssertionError, which are `JavaException` and
`JavaAssertionError` in the code (their Python names would hide Python's own). Names begin with `_j_`.
"""

# ruff: noqa: N801, N802, N818, E501

import decimal as _j_decimal
import math as _j_math
import os as _j_os
import struct as _j_struct
import sys as _j_sys
import unicodedata as _j_unicodedata


# -- exceptions ----------------------------------------------------------------------------------
def _j_shared():
    """The module that holds the exception classes, one for the whole program: every translated module uses the
    same, so that the ArithmeticException thrown in one is caught by `except ArithmeticException` in another."""
    return _j_sys.modules.setdefault("_java_lang", type(_j_sys)("_java_lang"))


def _j_throwable():
    shared = _j_shared()
    if not hasattr(shared, "Throwable"):

        class Throwable(Exception):
            """java.lang.Throwable: a message (None for null) and a cause."""

            _java_name = "java.lang.Throwable"

            def __init__(self, message=None, cause=None):
                if isinstance(message, Throwable):  # new X(cause): the message is the cause's toString()
                    message, cause = message.toString(), message
                super().__init__(message)
                self._message = message
                self._cause = cause

            def getMessage(self):
                return self._message

            def getCause(self):
                return self._cause

            def toString(self):
                name = type(self)._java_name
                return name if self._message is None else name + ": " + self._message

            def __str__(self):
                return "" if self._message is None else self._message

        Throwable.__module__ = "builtins"
        shared.Throwable = Throwable
    return shared.Throwable


Throwable = _j_throwable()


def _j_class(name, base, java_name):
    """The class of a Java exception, created once for the whole program (see _j_shared)."""
    shared = _j_shared()
    if not hasattr(shared, name):
        setattr(shared, name, type(name, (base,), {"__module__": "builtins", "_java_name": java_name, "__doc__": java_name}))
    return getattr(shared, name)


JavaException = _j_class("Exception", Throwable, "java.lang.Exception")
Error = _j_class("Error", Throwable, "java.lang.Error")
RuntimeException = _j_class("RuntimeException", JavaException, "java.lang.RuntimeException")
ArithmeticException = _j_class("ArithmeticException", RuntimeException, "java.lang.ArithmeticException")
IndexOutOfBoundsException = _j_class("IndexOutOfBoundsException", RuntimeException, "java.lang.IndexOutOfBoundsException")
ArrayIndexOutOfBoundsException = _j_class("ArrayIndexOutOfBoundsException", IndexOutOfBoundsException, "java.lang.ArrayIndexOutOfBoundsException")
StringIndexOutOfBoundsException = _j_class("StringIndexOutOfBoundsException", IndexOutOfBoundsException, "java.lang.StringIndexOutOfBoundsException")
NullPointerException = _j_class("NullPointerException", RuntimeException, "java.lang.NullPointerException")
IllegalArgumentException = _j_class("IllegalArgumentException", RuntimeException, "java.lang.IllegalArgumentException")
NumberFormatException = _j_class("NumberFormatException", IllegalArgumentException, "java.lang.NumberFormatException")
IllegalStateException = _j_class("IllegalStateException", RuntimeException, "java.lang.IllegalStateException")
UnsupportedOperationException = _j_class("UnsupportedOperationException", RuntimeException, "java.lang.UnsupportedOperationException")
NegativeArraySizeException = _j_class("NegativeArraySizeException", RuntimeException, "java.lang.NegativeArraySizeException")
ClassCastException = _j_class("ClassCastException", RuntimeException, "java.lang.ClassCastException")
NoSuchElementException = _j_class("NoSuchElementException", RuntimeException, "java.util.NoSuchElementException")
ConcurrentModificationException = _j_class("ConcurrentModificationException", RuntimeException, "java.util.ConcurrentModificationException")
StackOverflowError = _j_class("StackOverflowError", Error, "java.lang.StackOverflowError")
JavaAssertionError = _j_class("AssertionError", Error, "java.lang.AssertionError")


def _j_throw(exc):
    """`throw` used as a value (a branch of a switch expression)."""
    raise exc


# -- integers --------------------------------------------------------------------------------------
def _j_int(x):
    """An int result: Java keeps its low 32 bits (Integer.MAX_VALUE + 1 is Integer.MIN_VALUE)."""
    return ((x + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def _j_long(x):
    """A long result: Java keeps its low 64 bits."""
    return ((x + 0x8000000000000000) & 0xFFFFFFFFFFFFFFFF) - 0x8000000000000000


def _j_short(x):
    return ((x + 0x8000) & 0xFFFF) - 0x8000


def _j_byte(x):
    return ((x + 0x80) & 0xFF) - 0x80


def _j_chr(x):
    """(char) x: the low 16 bits of an integer, as a UTF-16 unit."""
    return chr(x & 0xFFFF)


def _j_quotient(a, b):
    if b == 0:
        raise ArithmeticException("/ by zero")
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _j_idiv(a, b):
    """int division: rounded toward zero; Integer.MIN_VALUE / -1 is Integer.MIN_VALUE."""
    return _j_int(_j_quotient(a, b))


def _j_ldiv(a, b):
    """long division: rounded toward zero; Long.MIN_VALUE / -1 is Long.MIN_VALUE."""
    return _j_long(_j_quotient(a, b))


def _j_rem(a, b):
    """% of integers: the sign of the dividend."""
    if b == 0:
        raise ArithmeticException("/ by zero")
    r = abs(a) % abs(b)
    return r if a >= 0 else -r


def _j_ishl(a, n):
    return _j_int(a << (n & 31))


def _j_lshl(a, n):
    return _j_long(a << (n & 63))


def _j_iushr(a, n):
    """>>> of an int: the bits move right, zeros enter on the left."""
    return _j_int((a & 0xFFFFFFFF) >> (n & 31))


def _j_lushr(a, n):
    return _j_long((a & 0xFFFFFFFFFFFFFFFF) >> (n & 63))


def _j_exact(x, bits):
    """Math.addExact and the others: an ArithmeticException instead of wrapping around."""
    if not -(1 << (bits - 1)) <= x < 1 << (bits - 1):
        raise ArithmeticException("integer overflow" if bits == 32 else "long overflow")
    return x


def _j_abs_exact(x, bits):
    if x == -(1 << (bits - 1)):
        name = "Integer" if bits == 32 else "Long"
        raise ArithmeticException(f"Overflow to represent absolute value of {name}.MIN_VALUE")
    return abs(x)


def _j_floor_div(a, b):
    if b == 0:
        raise ArithmeticException("/ by zero")
    return a // b


def _j_floor_mod(a, b):
    if b == 0:
        raise ArithmeticException("/ by zero")
    return a % b


def _j_signum(x):
    return (x > 0) - (x < 0)


def _j_bit_count(x, bits):
    return bin(x & ((1 << bits) - 1)).count("1")


def _j_radix(x, bits, base):
    """Integer.toBinaryString and the others: the bits of a negative number as an unsigned one."""
    value = x & ((1 << bits) - 1)
    return format(value, {2: "b", 8: "o", 16: "x"}[base])


def _j_digit(c, radix):
    """Character.digit: a decimal digit of any script, or a Latin letter (also full-width) for the digits above 9."""
    value = _j_unicodedata.decimal(c, -1)
    if value < 0:
        code = ord(c)
        if 0xFF21 <= code <= 0xFF3A or 0xFF41 <= code <= 0xFF5A:  # full-width letters
            c = chr(code - 0xFEE0)
        if "a" <= c.lower() <= "z" and c.isascii():
            value = ord(c.lower()) - ord("a") + 10
    return value if 0 <= value < radix else -1


def _j_parse_int(s, radix=10, bits=32):
    """Integer.parseInt and Long.parseLong: an optional sign, then digits (of any script); nothing else."""
    message = f'For input string: "{s}"' + (f" under radix {radix}" if radix != 10 else "")
    text = s[1:] if s[:1] in ("+", "-") else s
    if not text:
        raise NumberFormatException(message)
    value = 0
    for c in text:
        digit = _j_digit(c, radix)
        if digit < 0:
            raise NumberFormatException(message)
        value = value * radix + digit
    if s[:1] == "-":
        value = -value
    if not -(1 << (bits - 1)) <= value < 1 << (bits - 1):
        raise NumberFormatException(message)
    return value


# -- floating-point numbers --------------------------------------------------------------------------
def _j_f32(x):
    """A float result: the double rounded to the nearest 32-bit float (Java computes float in 32 bits)."""
    if x != x or x in (_j_math.inf, -_j_math.inf):
        return x
    try:
        return _j_struct.unpack("f", _j_struct.pack("f", x))[0]
    except OverflowError:
        return _j_math.copysign(_j_math.inf, x)


def _j_f32_exact(value):
    """The 32-bit float nearest to an exact number (an int or a Fraction; ties to even): (float) of a long, the
    digits of Float.toString."""
    from fractions import Fraction

    v = Fraction(value)
    if v == 0:
        return 0.0
    sign = -1.0 if v < 0 else 1.0
    v = abs(v)
    e = v.numerator.bit_length() - v.denominator.bit_length()
    if v < Fraction(2) ** e:
        e -= 1
    e = max(e, -126)  # below, the subnormal floats: steps of 2^-149
    scale = Fraction(2) ** (e - 23)
    q, r = divmod(v, scale)
    if r > scale / 2 or r == scale / 2 and q % 2:
        q += 1
    result = _j_math.ldexp(int(q), e - 23)
    return sign * (_j_math.inf if result > 3.4028234663852886e38 else result)


def _j_l2f(x):
    """(float) of a long: rounded once, from the exact integer."""
    return _j_f32_exact(x)


def _j_d2i(x):
    """(int) of a double: toward zero, NaN is 0, beyond the range the nearest bound."""
    if x != x:
        return 0
    if x >= 2147483647.0:
        return 2147483647
    if x <= -2147483648.0:
        return -2147483648
    return int(x)


def _j_d2l(x):
    if x != x:
        return 0
    if x >= 9.223372036854776e18:
        return 9223372036854775807
    if x <= -9.223372036854776e18:
        return -9223372036854775808
    return int(x)


def _j_ddiv(a, b):
    """/ of doubles: a division by zero gives Infinity or NaN, as IEEE 754 says."""
    if b == 0:
        if a != a or a == 0:
            return _j_math.nan
        return _j_math.copysign(_j_math.inf, a) * _j_math.copysign(1.0, b)
    return a / b


def _j_drem(a, b):
    """% of doubles: the sign of the dividend (fmod); NaN for a division by zero or an infinite dividend."""
    if b == 0 or a != a or b != b or a in (_j_math.inf, -_j_math.inf):
        return _j_math.nan
    if b in (_j_math.inf, -_j_math.inf):
        return a
    return _j_math.fmod(a, b)


def _j_shortest(x, digits_for):
    """Digits and exponent of the decimal Java writes for x: the shortest that reads back as x; when one digit is
    enough, the nearest of one or two digits (Double.toString of Java 19 and later)."""
    text = digits_for(x)
    mantissa, _, exponent = text.partition("e")
    digits = mantissa.replace(".", "").replace("-", "")
    point = mantissa.find(".")
    exp = int(exponent) if exponent else 0
    if point < 0:
        point = len(mantissa.replace("-", ""))
    else:
        point -= mantissa.startswith("-")
    stripped = digits.lstrip("0")
    exp += point - len(digits) + len(stripped)  # value = 0.<stripped> * 10^exp
    digits = stripped.rstrip("0") or "0"
    return digits, exp


def _j_double_digits(x):
    digits, exp = _j_shortest(x, repr)
    if len(digits) == 1:  # one digit: Java takes the two-digit decimal instead when it is nearer to x
        two = f"{abs(x):.1e}"
        candidate = float(two)
        if candidate == abs(x):
            pair, pair_exp = _j_shortest(candidate, lambda v: two)
            if len(pair) == 2 and abs(_j_decimal.Decimal(two) - _j_decimal.Decimal(abs(x))) < abs(_j_decimal.Decimal(f"0.{digits}e{exp}") - _j_decimal.Decimal(abs(x))):
                return pair, pair_exp
    return digits, exp


def _j_float_digits(x):
    for precision in range(1, 10):
        text = f"{abs(x):.{precision - 1}e}"
        if _j_f32_exact(_j_decimal.Decimal(text)) == abs(x):
            digits, exp = _j_shortest(float(text), lambda v: text)
            if len(digits) == 1:
                two = f"{abs(x):.1e}"
                if _j_f32_exact(_j_decimal.Decimal(two)) == abs(x) and abs(_j_decimal.Decimal(two) - _j_decimal.Decimal(abs(x))) < abs(_j_decimal.Decimal(text) - _j_decimal.Decimal(abs(x))):
                    return _j_shortest(float(two), lambda v: two)
            return digits, exp
    return _j_shortest(abs(x), repr)


def _j_decimal_text(x, digits_of):
    """Double.toString and Float.toString: plain between 10^-3 and 10^7, else d.dddE±n."""
    if x != x:
        return "NaN"
    if x in (_j_math.inf, -_j_math.inf):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "-0.0" if _j_math.copysign(1.0, x) < 0 else "0.0"
    sign = "-" if x < 0 else ""
    digits, exp = digits_of(abs(x))  # value = 0.<digits> * 10^exp
    if 1e-3 <= abs(x) < 1e7:
        if exp <= 0:
            return f"{sign}0.{'0' * -exp}{digits}"
        whole, fraction = digits[:exp].ljust(exp, "0"), digits[exp:]
        return f"{sign}{whole}.{fraction or '0'}"
    return f"{sign}{digits[0]}.{digits[1:] or '0'}E{exp - 1}"


def _j_dstr(x):
    """Double.toString."""
    return _j_decimal_text(float(x), _j_double_digits)


def _j_fstr(x):
    """Float.toString."""
    return _j_decimal_text(float(x), _j_float_digits)


def _j_floor(x):
    if x != x or x in (_j_math.inf, -_j_math.inf):
        return x
    r = float(_j_math.floor(x))
    return _j_math.copysign(r, x) if r == 0 else r


def _j_ceil(x):
    if x != x or x in (_j_math.inf, -_j_math.inf):
        return x
    r = float(_j_math.ceil(x))
    return _j_math.copysign(r, x) if r == 0 else r


def _j_rint(x):
    if x != x or x in (_j_math.inf, -_j_math.inf):
        return x
    r = float(round(x))
    return _j_math.copysign(r, x) if r == 0 else r


def _j_round(x, bits):
    """Math.round: the nearest integer, halves up; NaN is 0; beyond the range the nearest bound."""
    if x != x:
        return 0
    low, high = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    if x in (_j_math.inf, -_j_math.inf):
        return high if x > 0 else low
    whole = _j_math.floor(x)
    if x - whole >= 0.5:
        whole += 1
    return max(low, min(high, int(whole)))


def _j_dsignum(x):
    if x != x or x == 0:
        return x
    return 1.0 if x > 0 else -1.0


def _j_dmax(a, b):
    """Math.max of doubles: NaN if either is NaN; 0.0 is greater than -0.0."""
    if a != a or b != b:
        return _j_math.nan
    if a == b == 0:
        return b if _j_math.copysign(1.0, a) < 0 else a
    return a if a > b else b


def _j_dmin(a, b):
    if a != a or b != b:
        return _j_math.nan
    if a == b == 0:
        return a if _j_math.copysign(1.0, a) < 0 else b
    return a if a < b else b


def _j_dcompare(a, b):
    """Double.compare: -0.0 before 0.0, NaN after everything (and equal to itself)."""
    ka, kb = _j_dkey(a), _j_dkey(b)
    return (ka > kb) - (ka < kb)


def _j_dkey(x):
    """The order of Double.compareTo, as a sort key."""
    if x != x:
        return (1, 0.0, 0.0)
    return (0, x, _j_math.copysign(1.0, x))


def _j_math_call(function, *args):
    """A function of java.lang.Math: NaN or an infinity where Python's math raises an error."""
    try:
        return function(*args)
    except OverflowError:
        return _j_math.inf
    except (ValueError, ZeroDivisionError):
        return _j_math.nan


def _j_sqrt(x):
    return _j_math.sqrt(x) if x >= 0 or x != x else _j_math.nan


def _j_log(x):
    if x == 0:
        return -_j_math.inf
    if x < 0 or x != x:
        return _j_math.nan
    return _j_math.log(x) if x != _j_math.inf else x


def _j_log10(x):
    if x == 0:
        return -_j_math.inf
    if x < 0 or x != x:
        return _j_math.nan
    return _j_math.log10(x) if x != _j_math.inf else x


def _j_pow(x, y):
    """Math.pow, IEEE 754: pow(0, -1) is Infinity, pow(-8, 1/3) is NaN, an overflow is an infinity."""
    try:
        return _j_math.pow(x, y)
    except OverflowError:
        odd = y == int(y) and int(y) % 2 == 1 if _j_math.isfinite(y) else False
        return -_j_math.inf if x < 0 and odd else _j_math.inf
    except (ValueError, ZeroDivisionError):
        if x == 0 and y < 0:
            odd = _j_math.isfinite(y) and y == int(y) and int(y) % 2 == 1
            return -_j_math.inf if odd and _j_math.copysign(1.0, x) < 0 else _j_math.inf
        return _j_math.nan


def _j_parse_double(s):
    """Double.parseDouble: spaces and control characters around, an optional sign, NaN, Infinity, decimal or
    hexadecimal digits, a final f, F, d or D."""
    import re

    text = s.strip("".join(chr(c) for c in range(33)))
    if not text:
        raise NumberFormatException("empty String")
    match = re.fullmatch(r"([+-]?)(?:(NaN)|(Infinity)|((?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[fFdD]?|(0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)[pP][+-]?\d+)[fFdD]?)", text)
    if match is None:
        raise NumberFormatException(f'For input string: "{text}"')
    sign, nan, infinity, decimal, hexadecimal = match.groups()
    if nan:
        return _j_math.nan
    value = _j_math.inf if infinity else float(decimal) if decimal else float.fromhex(hexadecimal)
    return -value if sign == "-" else value


# -- characters and strings ----------------------------------------------------------------------
def _j_bool(x):
    return "true" if x else "false"


def _j_nstr(x):
    """A String that may be null, written out."""
    return "null" if x is None else x


def _j_str(x):
    """String.valueOf of a value whose Java type the generator did not resolve further: an element of a list."""
    if x is None:
        return "null"
    if x is True or x is False:
        return "true" if x else "false"
    if type(x) is float:
        return _j_dstr(x)
    if type(x) is str:
        return x
    if isinstance(x, (list, tuple)):
        return "[" + ", ".join(_j_str(v) for v in x) + "]"
    if hasattr(x, "toString"):
        return x.toString()
    return str(x)


def _j_array_str(a, kind):
    """Arrays.toString: the elements as Java writes them (kind: double, float or other)."""
    show = _j_dstr if kind == "double" else _j_fstr if kind == "float" else _j_str
    return "[" + ", ".join(show(v) for v in a) + "]"


def _j_utf16(text):
    """A text read from outside (a character outside the BMP is one Python character): Java's UTF-16 units."""
    if all(c < "\U00010000" for c in text):
        return text
    return "".join(c if c < "\U00010000" else chr(0xD800 + ((ord(c) - 0x10000) >> 10)) + chr(0xDC00 + ((ord(c) - 0x10000) & 0x3FF))
                   for c in text)


def _j_out(text):
    """A Java string written out: surrogate pairs become their character; a lone surrogate becomes ?, as Java writes it."""
    if text.isascii() or not any("\ud800" <= c <= "\udfff" for c in text):
        return text
    out = []
    i = 0
    while i < len(text):
        c = text[i]
        if "\ud800" <= c <= "\udbff" and i + 1 < len(text) and "\udc00" <= text[i + 1] <= "\udfff":
            out.append(chr(0x10000 + ((ord(c) - 0xD800) << 10) + (ord(text[i + 1]) - 0xDC00)))
            i += 2
            continue
        out.append("?" if "\ud800" <= c <= "\udfff" else c)
        i += 1
    return "".join(out)


def _j_print(text, end="\n", err=False):
    """System.out.print and println (System.err with err)."""
    stream = _j_sys.stderr if err else _j_sys.stdout
    stream.write(_j_out(text) + end)


def _j_exit(status):
    """System.exit: the program stops at once, without running finally blocks."""
    _j_sys.stdout.flush()
    _j_sys.stderr.flush()
    _j_os._exit(status & 0xFF)


def _j_main(main, args):
    """Runs `public static void main`: an exception that escapes it is written as the JVM writes it, status 1."""
    try:
        main([_j_utf16(arg) for arg in args])
    except Throwable as exc:
        _j_sys.stdout.flush()
        _j_sys.stderr.write(f'Exception in thread "main" {_j_out(exc.toString())}\n')
        _j_sys.exit(1)
    except RecursionError:
        _j_sys.stdout.flush()
        _j_sys.stderr.write('Exception in thread "main" java.lang.StackOverflowError\n')
        _j_sys.exit(1)


def _j_char_at(s, i):
    if not 0 <= i < len(s):
        raise StringIndexOutOfBoundsException(f"Index {i} out of bounds for length {len(s)}")
    return s[i]


def _j_substring(s, begin, end=None):
    if end is None:
        end = len(s)
    if not 0 <= begin <= end <= len(s):
        raise StringIndexOutOfBoundsException(f"Range [{begin}, {end}) out of bounds for length {len(s)}")
    return s[begin:end]


def _j_index_of(s, part, start=0):
    """String.indexOf(part, from): a start before 0 counts as 0; the empty string is found at min(from, length)."""
    start = max(start, 0)
    if start > len(s):
        return len(s) if part == "" else -1
    return s.find(part, start)


def _j_last_index_of(s, part, start=None):
    if start is None:
        return s.rfind(part)
    if start < 0:
        return -1
    return s.rfind(part, 0, min(start, len(s)) + len(part))


def _j_trim(s):
    """String.trim: removes the characters up to the space (U+0020), not the other spaces of Unicode."""
    return s.strip("".join(chr(c) for c in range(33)))


def _j_upper_char(c):
    """Character.toUpperCase: a character stays one character (ß stays ß)."""
    upper = c.upper()
    return upper if len(upper) == 1 else c


def _j_lower_char(c):
    lower = c.lower()
    return lower if len(lower) == 1 else c


def _j_compare(a, b):
    """String.compareTo: the difference of the first different UTF-16 units, else of the lengths."""
    for x, y in zip(a, b):
        if x != y:
            return ord(x) - ord(y)
    return len(a) - len(b)


def _j_fold(c):
    return _j_lower_char(_j_upper_char(c))


def _j_compare_ignore_case(a, b):
    for x, y in zip(a, b):
        if x != y:
            x, y = _j_fold(x), _j_fold(y)
            if x != y:
                return ord(x) - ord(y)
    return len(a) - len(b)


def _j_equals_ignore_case(a, b):
    return len(a) == len(b) and _j_compare_ignore_case(a, b) == 0


def _j_hash(s):
    """String.hashCode: s[0]*31^(n-1) + ... + s[n-1], on 32 bits."""
    h = 0
    for c in s:
        h = (31 * h + ord(c)) & 0xFFFFFFFF
    return h - (1 << 32) if h >= 1 << 31 else h


def _j_split(s, regex):
    """String.split(regex): no empty string at the start for a match of length zero, no empty strings at the end."""
    import re

    parts = []
    index = 0
    for match in re.finditer(regex, s):
        if match.end() == 0:
            continue
        if index == 0 and match.start() == 0 and match.start() == match.end():
            continue
        parts.append(s[index:match.start()])
        index = match.end()
    if index == 0 and not parts:
        return [s]
    parts.append(s[index:])
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def _j_repeat(s, count):
    if count < 0:
        raise IllegalArgumentException(f"count is negative: {count}")
    return s * count


def _j_is_whitespace(c):
    """Character.isWhitespace: the separators of Unicode except the no-break spaces, and the controls \\t to \\r
    and \\u001C to \\u001F."""
    if "\t" <= c <= "\r" or "\x1c" <= c <= "\x1f":
        return True
    return _j_unicodedata.category(c) in ("Zs", "Zl", "Zp") and c not in "\u00a0\u2007\u202f"


def _j_is_space_char(c):
    return _j_unicodedata.category(c) in ("Zs", "Zl", "Zp")


def _j_is_letter(c):
    return c.isalpha()


def _j_is_digit(c):
    return c.isdecimal()


def _j_is_letter_or_digit(c):
    return c.isalpha() or c.isdecimal()


def _j_is_upper(c):
    return c.isupper()


def _j_is_lower(c):
    return c.islower()


def _j_numeric_value(c):
    """Character.getNumericValue: a digit, 10 to 35 for a Latin letter, the value of a Roman numeral; -2 for a
    fraction, -1 otherwise."""
    digit = _j_digit(c, 36)
    if digit >= 0:
        return digit
    value = _j_unicodedata.numeric(c, None)
    if value is None:
        return -1
    return int(value) if value == int(value) and value >= 0 else -2


def _j_parse_bool(s):
    return _j_equals_ignore_case(s, "true")


# -- String.format and printf (the C locale, as in the sandbox) -----------------------------------------
def _j_half_up(x, places):
    """A double rounded to `places` decimals as Java's Formatter does: halves up, from the digits of Double.toString."""
    digits, exp = _j_double_digits(abs(x))
    value = _j_decimal.Decimal(f"{'-' if _j_math.copysign(1.0, x) < 0 else ''}0.{digits}e{exp}")
    return value.quantize(_j_decimal.Decimal(1).scaleb(-places), rounding=_j_decimal.ROUND_HALF_UP)


def _j_format_one(conversion, flags, width, precision, value):
    if conversion in "fe":
        if value != value or value in (_j_math.inf, -_j_math.inf):
            text = "NaN" if value != value else ("Infinity" if value > 0 else "-Infinity")
            if value == _j_math.inf and "+" in flags:
                text = "+Infinity"
            flags = flags.replace("0", "").replace(",", "")
        elif conversion == "f":
            places = 6 if precision is None else precision
            rounded = _j_half_up(value, places)
            text = f"{rounded:{',' if ',' in flags else ''}.{places}f}"
            if rounded == 0 and _j_math.copysign(1.0, value) < 0 and not text.startswith("-"):
                text = "-" + text
        else:
            places = 6 if precision is None else precision
            if value == 0:
                text = f"{'-' if _j_math.copysign(1.0, value) < 0 else ''}{0:.{places}f}e+00"
            else:
                digits, exp = _j_double_digits(abs(value))
                exact = _j_decimal.Decimal(f"0.{digits}e{exp}")
                shift = exact.adjusted()
                mantissa = (exact.scaleb(-shift)).quantize(_j_decimal.Decimal(1).scaleb(-places), rounding=_j_decimal.ROUND_HALF_UP)
                if mantissa >= 10:
                    shift += 1
                    mantissa = (exact.scaleb(-shift)).quantize(_j_decimal.Decimal(1).scaleb(-places), rounding=_j_decimal.ROUND_HALF_UP)
                text = f"{'-' if value < 0 else ''}{mantissa:.{places}f}e{'-' if shift < 0 else '+'}{abs(shift):02d}"
        if "+" in flags and not text.startswith("-") and text[0].isdigit():
            text = "+" + text
        elif " " in flags and not text.startswith("-") and text[0].isdigit():
            text = " " + text
    elif conversion == "d":
        text = f"{value:{',' if ',' in flags else ''}d}"
        if "+" in flags and value >= 0:
            text = "+" + text
        elif " " in flags and value >= 0:
            text = " " + text
        if "(" in flags and value < 0:
            text = "(" + text[1:] + ")"
    elif conversion in "xXo":
        text = format(value, "o" if conversion == "o" else "x")  # the generator gives the unsigned value of the bits
        if "#" in flags:
            text = ("0" if conversion == "o" else "0x") + text
        if conversion == "X":
            text = text.upper()
    elif conversion in "sS":
        text = value if precision is None else value[:precision]
        if conversion == "S":
            text = text.upper()
    elif conversion in "bB":
        text = "true" if value else "false"
        if precision is not None:
            text = text[:precision]
        if conversion == "B":
            text = text.upper()
    elif conversion in "cC":
        text = value.upper() if conversion == "C" else value
    else:
        raise UnsupportedOperationException(f"%{conversion}")
    if width is not None and len(text) < width:
        if "-" in flags:
            text = text.ljust(width)
        elif "0" in flags and conversion in "dfexXo":
            sign = text[0] if text[:1] in "+- " and text[:1] != "" else ""
            body = text[len(sign):]
            if body.startswith("0x"):
                sign, body = sign + "0x", body[2:]
            text = sign + body.rjust(width - len(sign), "0")
        else:
            text = text.rjust(width)
    return text


def _j_format(fmt, *args):
    """String.format and printf in the C locale. The generator has checked the format and the types of the
    arguments: each one is already what its conversion expects (a %s argument is its Java text)."""
    import re

    out = []
    position = 0
    index = 0
    for match in re.finditer(r"%([-#+ 0,(]*)(\d+)?(?:\.(\d+))?([a-zA-Z%])", fmt):
        out.append(fmt[position:match.start()])
        position = match.end()
        flags, width, precision, conversion = match.groups()
        if conversion == "n":
            out.append("\n")
            continue
        if conversion == "%":
            out.append("%".rjust(int(width)) if width else "%")
            continue
        out.append(_j_format_one(conversion, flags, int(width) if width else None, int(precision) if precision else None, args[index]))
        index += 1
    out.append(fmt[position:])
    return "".join(out)


# -- StringBuilder ---------------------------------------------------------------------------------
class StringBuilder:
    """java.lang.StringBuilder: a list of UTF-16 units; append and insert receive the Java text of their value."""

    def __init__(self, text=""):
        self._units = list(text) if isinstance(text, str) else []

    def append(self, text):
        self._units.extend(text)
        return self

    def insert(self, offset, text):
        if not 0 <= offset <= len(self._units):
            raise StringIndexOutOfBoundsException(f"Range [{offset}, {len(self._units)}) out of bounds for length {len(self._units)}")
        self._units[offset:offset] = list(text)
        return self

    def reverse(self):
        """The units in reverse order, a surrogate pair staying in its order (as Java does)."""
        units = self._units[::-1]
        i = 0
        while i < len(units) - 1:
            if "\udc00" <= units[i] <= "\udfff" and "\ud800" <= units[i + 1] <= "\udbff":
                units[i], units[i + 1] = units[i + 1], units[i]
                i += 2
            else:
                i += 1
        self._units = units
        return self

    def length(self):
        return len(self._units)

    def charAt(self, index):
        if not 0 <= index < len(self._units):
            raise StringIndexOutOfBoundsException(f"Index {index} out of bounds for length {len(self._units)}")
        return self._units[index]

    def setCharAt(self, index, c):
        if not 0 <= index < len(self._units):
            raise StringIndexOutOfBoundsException(f"Index {index} out of bounds for length {len(self._units)}")
        self._units[index] = c

    def deleteCharAt(self, index):
        if not 0 <= index < len(self._units):
            raise StringIndexOutOfBoundsException(f"Index {index} out of bounds for length {len(self._units)}")
        del self._units[index]
        return self

    def setLength(self, length):
        if length < 0:
            raise StringIndexOutOfBoundsException(f"String index out of range: {length}")
        self._units = self._units[:length] + ["\x00"] * (length - len(self._units))

    def indexOf(self, text):
        return _j_index_of("".join(self._units), text)

    def toString(self):
        return "".join(self._units)


# -- arrays ----------------------------------------------------------------------------------------
def _j_ix(a, i):
    """An index of an array, checked as Java checks it."""
    if not 0 <= i < len(a):
        raise ArrayIndexOutOfBoundsException(f"Index {i} out of bounds for length {len(a)}")
    return i


def _j_get_item(a, i):
    """a[i] when `a` is computed: evaluated once."""
    return a[_j_ix(a, i)]


def _j_new_array(sizes, default):
    """new T[a][b]...: each size checked (NegativeArraySizeException), the elements at their default value."""
    for size in sizes:
        if size < 0:
            raise NegativeArraySizeException(str(size))

    def build(level):
        if level == len(sizes) - 1:
            return [default] * sizes[level]
        return [build(level + 1) for _ in range(sizes[level])]

    return build(0)


def _j_fill(a, value):
    a[:] = [value] * len(a)


def _j_copy_of(a, length, default):
    if length < 0:
        raise NegativeArraySizeException(str(length))
    return a[:length] + [default] * (length - len(a))


def _j_copy_of_range(a, start, end, default, kind):
    """Arrays.copyOfRange: the elements beyond the end of `a` at their default value (kind: int, double...
    or object array, for the message)."""
    if start > end:
        raise IllegalArgumentException(f"{start} > {end}")
    if start < 0:
        raise ArrayIndexOutOfBoundsException(f"arraycopy: source index {start} out of bounds for {kind}[{len(a)}]")
    length = min(len(a) - start, end - start)
    if length < 0:
        raise ArrayIndexOutOfBoundsException(f"arraycopy: length {length} is negative")
    return a[start:start + length] + [default] * (end - start - length)


def _j_sort(a, doubles=False):
    """Arrays.sort and Collections.sort: doubles in the order of Double.compareTo (-0.0 first, NaN last)."""
    a.sort(key=_j_dkey if doubles else None)


def _j_array_equals(a, b, kind):
    """Arrays.equals: element by element; a double compared as Double.equals (NaN equals NaN, 0.0 is not -0.0);
    arrays of arrays compared by identity, as Java does."""
    if a is b:
        return True
    if len(a) != len(b):
        return False
    if kind == "array":
        return all(x is y for x, y in zip(a, b))
    if kind == "double":
        return all(_j_dkey(x) == _j_dkey(y) for x, y in zip(a, b))
    return a == b


# -- lists -----------------------------------------------------------------------------------------
class _JFixedList(list):
    """Arrays.asList(...): a list whose size cannot change; its elements can."""


def _j_list_of(*items):
    return tuple(items)


def _j_as_list(*items):
    return _JFixedList(items)


def _j_list_new(items=None):
    return list(items) if items is not None else []


def _j_unsupported(lst):
    if type(lst) is not list:
        raise UnsupportedOperationException()


def _j_list_index(lst, i):
    if not 0 <= i < len(lst):
        if type(lst) is tuple:
            raise IndexOutOfBoundsException(f"Index: {i} Size: {len(lst)}")
        if type(lst) is _JFixedList:
            raise ArrayIndexOutOfBoundsException(f"Index {i} out of bounds for length {len(lst)}")
        raise IndexOutOfBoundsException(f"Index {i} out of bounds for length {len(lst)}")
    return i


def _j_get(lst, i):
    return lst[_j_list_index(lst, i)]


def _j_set(lst, i, value):
    if type(lst) is tuple:
        raise UnsupportedOperationException()
    i = _j_list_index(lst, i)
    old = lst[i]
    lst[i] = value
    return old


def _j_add(lst, value):
    _j_unsupported(lst)
    lst.append(value)
    return True


def _j_add_at(lst, i, value):
    _j_unsupported(lst)
    if not 0 <= i <= len(lst):
        raise IndexOutOfBoundsException(f"Index: {i}, Size: {len(lst)}")
    lst.insert(i, value)


def _j_remove_at(lst, i):
    _j_unsupported(lst)
    return lst.pop(_j_list_index(lst, i))


def _j_remove(lst, value):
    _j_unsupported(lst)
    for i, item in enumerate(lst):
        if item is value or item == value:
            del lst[i]
            return True
    return False


def _j_add_all(lst, other):
    _j_unsupported(lst)
    lst.extend(list(other))
    return len(other) > 0


def _j_clear(lst):
    _j_unsupported(lst)
    lst.clear()


def _j_list_index_of(lst, value):
    for i, item in enumerate(lst):
        if item is value or item == value:
            return i
    return -1


def _j_list_last_index_of(lst, value):
    for i in range(len(lst) - 1, -1, -1):
        if lst[i] is value or lst[i] == value:
            return i
    return -1


def _j_list_sort(lst, doubles=False):
    if type(lst) is tuple:
        raise UnsupportedOperationException()
    lst.sort(key=_j_dkey if doubles else None)


def _j_list_reverse(lst):
    if type(lst) is tuple:
        raise UnsupportedOperationException()
    lst.reverse()


def _j_list_max(lst, doubles=False):
    if not lst:
        raise NoSuchElementException()
    return max(lst, key=_j_dkey) if doubles else max(lst)


def _j_list_min(lst, doubles=False):
    if not lst:
        raise NoSuchElementException()
    return min(lst, key=_j_dkey) if doubles else min(lst)


def _j_list_equals(a, b, doubles=False):
    """List.equals: the same elements in the same order, whatever the kind of list; a double compared as
    Double.equals."""
    if a is b:
        return True
    if len(a) != len(b):
        return False
    if doubles:
        return all(_j_dkey(x) == _j_dkey(y) for x, y in zip(a, b))
    return list(a) == list(b)


# -- increments inside an expression ---------------------------------------------------------------
_J_WRAP = {"int": _j_int, "long": _j_long, "short": _j_short, "byte": _j_byte}


def _j_step(value, delta, kind):
    if kind == "char":
        return _j_chr(ord(value) + delta)
    if kind == "float":
        return _j_f32(value + delta)
    if kind == "double":
        return value + delta
    return _J_WRAP[kind](value + delta)


def _j_bump_attr(obj, name, delta, kind, post):
    """obj.x++ (post) or ++obj.x inside an expression: the old or the new value."""
    old = getattr(obj, name)
    new = _j_step(old, delta, kind)
    setattr(obj, name, new)
    return old if post else new


def _j_bump_item(a, i, delta, kind, post):
    """a[i]++ or ++a[i] inside an expression (a: an array, i checked)."""
    i = _j_ix(a, i)
    old = a[i]
    a[i] = _j_step(old, delta, kind)
    return old if post else a[i]
