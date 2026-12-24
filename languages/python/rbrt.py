"""Ruby semantics in Python: the code that a module translated from Ruby carries.

The generator copies into each module only the definitions it uses (and those they use), in the
order of this file, so a translated module stays standalone. Every message is the one of Ruby 3.3,
so that an exception raised on both sides compares equal; `tests/test_phase5_ruby_to_python.py`
checks them against the `ruby` of the machine.

Conventions: Ruby's nil, true, false, Integer, Float, String and Array are None, True, False, int,
float, str and list. A Python bool is an int, so every test of a number is written `type(x) is int`.
Names begin with `_rb_`, except the exception classes, which keep Ruby's names.
"""

# ruff: noqa: N801, N818, E501

import math as _rb_math
import sys as _rb_sys
import unicodedata as _rb_unicodedata


def _rb_error(name, base):
    """The class of a Ruby exception, one for the whole program: every translated module uses the same.

    Without it, the ArgumentError of one module would not be rescued by `except ArgumentError` in another.
    """
    shared = _rb_sys.modules.setdefault("_rb_errors", type(_rb_sys)("_rb_errors"))
    if not hasattr(shared, name):
        doc = "Ruby's " + name + "; ZeroDivisionError, TypeError, IndexError and RuntimeError are Python's own."
        setattr(shared, name, type(name, (base,), {"__module__": "builtins", "__doc__": doc}))
    return getattr(shared, name)


StandardError = _rb_error("StandardError", Exception)
ArgumentError = _rb_error("ArgumentError", StandardError)
NoMethodError = _rb_error("NoMethodError", NameError)
RangeError = _rb_error("RangeError", StandardError)
FloatDomainError = _rb_error("FloatDomainError", RangeError)
_RbDomainError = _rb_error("Math::DomainError", StandardError)  # Ruby 3.3: no longer an ArgumentError


class _RbUnsupported(BaseException):
    """A Ruby result that has no Python counterpart in the subset (Rational, Complex).

    Not an Exception: no rescue of the translated code catches it, the difference stays visible.
    """


def _rb_cls(x):
    """Name of the Ruby class of a value."""
    if x is None:
        return "NilClass"
    t = type(x)
    if t is bool:
        return "TrueClass" if x else "FalseClass"
    if t is int:
        return "Integer"
    if t is float:
        return "Float"
    if t is str:
        return "String"
    if t is list:
        return "Array"
    return t.__name__  # Range: _RbRange is named so


def _rb_what(x):
    """`nil`, `true`, `false` or the class name, as in « no implicit conversion of … »."""
    if x is None:
        return "nil"
    if x is True:
        return "true"
    if x is False:
        return "false"
    return _rb_cls(x)


def _rb_nomethod(name, x):
    who = _rb_what(x) if x is None or type(x) is bool else "an instance of " + _rb_cls(x)
    if name == "select":  # Kernel#select (IO.select) is a private method of every object
        return NoMethodError(f"private method `select' called for {who}")
    return NoMethodError(f"undefined method `{name}' for {who}")


def _rb_isnum(x):
    t = type(x)
    return t is int or t is float


def _rb_tof(x):
    """Integer#to_f: a too large integer becomes an infinity, not an OverflowError."""
    try:
        return float(x)
    except OverflowError:
        return _rb_math.inf if x > 0 else -_rb_math.inf


def _rb_floats(a, b):
    return (_rb_tof(a) if type(a) is int else a), (_rb_tof(b) if type(b) is int else b)


def _rb_t(x):
    """Ruby truth: only nil and false are false."""
    return x is not None and x is not False


def _rb_special(x):
    """Ruby keeps nil, true, false, small integers and most floats in the reference itself (special constants)."""
    if x is None or type(x) is bool:
        return True
    if type(x) is int:
        return -(1 << 62) <= x < (1 << 62)
    if type(x) is float:
        import struct

        bits = struct.unpack("<Q", struct.pack("<d", x))[0]
        return bits & ~(1 << 63) == 0 or bits != 0x3000000000000000 and ((bits >> 60) & 7) in (3, 4)
    return False


def _rb_cmp_failed(a, b):
    """« comparison of A with B failed »: B is shown by its value when it is a special constant or a Float."""
    shown = _rb_inspect(b) if _rb_special(b) or type(b) is float else _rb_cls(b)
    return ArgumentError(f"comparison of {_rb_cls(a)} with {shown} failed")


def _rb_num_operand(op, a, b):
    """The error of a number operator whose right operand is not a number."""
    if op in ("<", "<=", ">", ">="):
        return _rb_cmp_failed(a, b)
    return TypeError(f"{_rb_what(b)} can't be coerced into {_rb_cls(a)}")


def _rb_add(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("+", a, b)
        if ta is int and type(b) is int:
            return a + b
        a, b = _rb_floats(a, b)
        return a + b
    if ta is str:
        if type(b) is not str:
            raise TypeError(f"no implicit conversion of {_rb_what(b)} into String")
        return a + b
    if ta is list:
        if type(b) is not list:
            raise TypeError(f"no implicit conversion of {_rb_what(b)} into Array")
        return a + b
    raise _rb_nomethod("+", a)


def _rb_sub(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("-", a, b)
        if ta is int and type(b) is int:
            return a - b
        a, b = _rb_floats(a, b)
        return a - b
    if ta is list:
        if type(b) is not list:
            raise TypeError(f"no implicit conversion of {_rb_what(b)} into Array")
        return [x for x in a if not any(_rb_eql(x, y) for y in b)]
    raise _rb_nomethod("-", a)


def _rb_eql(a, b):
    """Ruby's eql? (Array#-, uniq, include? use == except - and uniq): 1 and 1.0 differ."""
    if type(a) is not type(b):
        return False
    if type(a) is list:
        return len(a) == len(b) and all(_rb_eql(x, y) for x, y in zip(a, b))
    return a == b


def _rb_int_arg(x, into="Integer"):
    """Implicit conversion to Integer (to_int): a Float is truncated, anything else is refused."""
    if type(x) is int:
        return x
    if type(x) is float:
        return _rb_float_to_i(x)
    if x is None:
        raise TypeError("no implicit conversion from nil to integer")
    raise TypeError(f"no implicit conversion of {_rb_what(x)} into {into}")


_RB_LONG_MAX = (1 << 63) - 1


def _rb_long_arg(x):
    """Conversion to a C long (NUM2LONG): what Ruby does for a count or an index."""
    if type(x) is float:
        if not (-9223372036854775808.0 <= x < 9223372036854775808.0):
            shown = "NaN" if x != x else ("Inf" if x > 0 else "-Inf") if _rb_math.isinf(x) else "%-.10g" % x
            raise RangeError(f"float {shown} out of range of integer")
        return int(x)
    n = _rb_int_arg(x)
    if not -_RB_LONG_MAX - 1 <= n <= _RB_LONG_MAX:
        raise RangeError("bignum too big to convert into `long'")
    return n


def _rb_mul(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("*", a, b)
        if ta is int and type(b) is int:
            return a * b
        a, b = _rb_floats(a, b)
        return a * b
    if ta is str:
        n = _rb_long_arg(b)
        if n < 0:
            raise ArgumentError("negative argument")
        if n and _RB_LONG_MAX // n < len(a.encode()):
            raise ArgumentError("argument too big")
        return a * n
    if ta is list:
        if type(b) is str:
            return _rb_join(a, b)
        n = _rb_long_arg(b)
        if n < 0:
            raise ArgumentError("negative argument")
        if n and _RB_LONG_MAX // 8 // n < len(a):
            raise ArgumentError("argument too big")
        return a * n
    raise _rb_nomethod("*", a)


def _rb_fdiv(a, b):
    """IEEE division of two floats: Ruby gives Infinity or NaN where Python raises."""
    if b == 0:
        if a == 0 or a != a:
            return _rb_math.nan
        return _rb_math.copysign(_rb_math.inf, a) * _rb_math.copysign(1.0, b)
    return a / b


def _rb_div(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("/", a, b)
        if ta is int and type(b) is int:
            if b == 0:
                raise ZeroDivisionError("divided by 0")
            return a // b
        a, b = _rb_floats(a, b)
        return _rb_fdiv(a, b)
    raise _rb_nomethod("/", a)


def _rb_mod(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("%", a, b)
        if b == 0:
            raise ZeroDivisionError("divided by 0")
        if ta is int and type(b) is int:
            return a % b
        a, b = _rb_floats(a, b)
        if b != b:
            return _rb_math.nan
        mod = a if a == 0 or _rb_math.isinf(b) and not _rb_math.isinf(a) else _rb_math.fmod(a, b) if _rb_math.isfinite(a) else _rb_math.nan
        if b * mod < 0:
            mod += b
        return mod
    if ta is str:
        return _rb_format(a, b)
    raise _rb_nomethod("%", a)


def _rb_format(text, values):
    """String#%: only a text without directive (or with %%) is translated; a format would need sprintf."""
    if "%" not in text.replace("%%", ""):
        return text.replace("%%", "%")
    raise _rb_unsupported("String#%", "les formats (%d, %s, %.2f…) ne sont pas encore traduits")


def _rb_pow(a, b):
    ta = type(a)
    if ta is int or ta is float:
        if not _rb_isnum(b):
            raise _rb_num_operand("**", a, b)
        if ta is int and type(b) is int:
            if b >= 0:
                return a ** b
            if a == 0:
                raise ZeroDivisionError("divided by 0")
            if a == 1:
                return 1
            if a == -1:
                return 1 if b % 2 == 0 else -1
            raise _rb_unsupported("Rational", "un entier élevé à une puissance négative donne un Rational en Ruby")
        a, b = _rb_floats(a, b)
        if a < 0 and (b != b or _rb_math.isfinite(b) and not b.is_integer()):
            raise _rb_unsupported("Complex", "un nombre négatif élevé à une puissance non entière donne un Complex en Ruby")
        try:
            return _rb_math.pow(a, b)
        except (OverflowError, ValueError, ZeroDivisionError):
            if a == 0:
                return _rb_math.inf if b > 0 or _rb_math.copysign(1.0, a) > 0 or b % 2 != 1 else -_rb_math.inf
            negative = a < 0 and _rb_math.isfinite(b) and b % 2 == 1
            return -_rb_math.inf if negative else _rb_math.inf
    raise _rb_nomethod("**", a)


def _rb_unsupported(kind, why):
    return _RbUnsupported(f"résultat {kind} sans équivalent dans la traduction : {why}")


def _rb_neg(a):
    if type(a) is int or type(a) is float:
        return -a
    if type(a) is str:  # String#-@: the same text, frozen
        return a
    raise _rb_nomethod("-@", a)


def _rb_cmp_error(op, a, b):
    if _rb_isnum(a) or type(a) is str:
        return _rb_cmp_failed(a, b)
    return _rb_nomethod(op, a)


def _rb_lt(a, b):
    if _rb_isnum(a) and _rb_isnum(b) or type(a) is str and type(b) is str:
        return a < b
    raise _rb_cmp_error("<", a, b)


def _rb_le(a, b):
    if _rb_isnum(a) and _rb_isnum(b) or type(a) is str and type(b) is str:
        return a <= b
    raise _rb_cmp_error("<=", a, b)


def _rb_gt(a, b):
    if _rb_isnum(a) and _rb_isnum(b) or type(a) is str and type(b) is str:
        return a > b
    raise _rb_cmp_error(">", a, b)


def _rb_ge(a, b):
    if _rb_isnum(a) and _rb_isnum(b) or type(a) is str and type(b) is str:
        return a >= b
    raise _rb_cmp_error(">=", a, b)


def _rb_eq(a, b):
    """Ruby ==: 1 == 1.0, but true is not 1 and an array equals only an array."""
    ta, tb = type(a), type(b)
    if ta is int or ta is float:
        return (tb is int or tb is float) and a == b
    if a is None or ta is bool:
        return a is b
    if ta is list:
        return tb is list and len(a) == len(b) and all(_rb_eq(x, y) for x, y in zip(a, b))
    if ta.__name__ == "Range":
        return tb is ta and a.exclusive == b.exclusive and _rb_eq(a.low, b.low) and _rb_eq(a.high, b.high)
    return ta is tb and a == b


def _rb_spaceship(a, b):
    """<=> for sort, max and min: -1, 0, 1, or None when not comparable."""
    if _rb_isnum(a) and _rb_isnum(b) or type(a) is str and type(b) is str:
        if a != a or b != b:
            return None
        return -1 if a < b else 1 if a > b else 0
    if type(a) is list and type(b) is list:
        for x, y in zip(a, b):
            c = _rb_spaceship(x, y)
            if c != 0:
                return c
        return -1 if len(a) < len(b) else 1 if len(a) > len(b) else 0
    if _rb_eq(a, b):
        return 0
    return None


def _rb_compare(a, b):
    c = _rb_spaceship(a, b)
    if c is None:
        raise _rb_cmp_failed(a, b)
    return c


# -- text -----------------------------------------------------------------------------------------
def _rb_int_s(i):
    try:
        return str(i)
    except ValueError:  # beyond the 4300 digits Python converts by default; Ruby has no limit
        _rb_sys.set_int_max_str_digits(0)
        return str(i)


def _rb_float_s(f):
    """Float#to_s: shortest digits, fixed notation from 1.0e-04 to below 1.0e+16."""
    if f != f:
        return "NaN"
    if _rb_math.isinf(f):
        return "Infinity" if f > 0 else "-Infinity"
    if f == 0:
        return "-0.0" if _rb_math.copysign(1.0, f) < 0 else "0.0"
    from decimal import Decimal

    exact = Decimal(repr(abs(f))).normalize().as_tuple()
    digits = "".join(map(str, exact.digits))
    point = len(digits) + int(exact.exponent)  # digits before the decimal point
    sign = "-" if f < 0 else ""
    # Fixed notation down to 0.0001; up to 16 digits before the point when a fraction follows, 15 otherwise.
    if -4 < point <= 0 or 0 < point <= (16 if point < len(digits) else 15):
        if point <= 0:
            return f"{sign}0.{'0' * -point}{digits}"
        if point >= len(digits):
            return f"{sign}{digits}{'0' * (point - len(digits))}.0"
        return f"{sign}{digits[:point]}.{digits[point:]}"
    e = point - 1
    return f"{sign}{digits[0]}.{digits[1:] or '0'}e{'+' if e >= 0 else '-'}{abs(e):02d}"


def _rb_s(x):
    """to_s, as in "#{x}", puts and print."""
    t = type(x)
    if t is str:
        return x
    if x is None:
        return ""
    if t is bool:
        return "true" if x else "false"
    if t is int:
        return _rb_int_s(x)
    if t is float:
        return _rb_float_s(x)
    if t.__name__ == "Class":
        return str(x)
    if isinstance(x, BaseException):
        return _rb_message(x)
    return _rb_inspect(x)


_RB_ESCAPES = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\f": "\\f", "\v": "\\v", "\b": "\\b", "\a": "\\a", "\x1b": "\\e", '"': '\\"', "\\": "\\\\"}
# Characters of Unicode 15.1, which Ruby 3.3 (Unicode 15.0) does not know and escapes.
_RB_UNICODE_15_1 = ((0x2FFC, 0x2FFF), (0x31EF, 0x31EF), (0x2EBF0, 0x2EE5D))


def _rb_escaped(c):
    if _rb_unicodedata.category(c) in ("Cn", "Cc", "Zl", "Zp", "Cs"):
        return True
    point = ord(c)
    return any(low <= point <= high for low, high in _RB_UNICODE_15_1)


def _rb_inspect_str(s):
    out = ['"']
    for index, c in enumerate(s):
        if c in _RB_ESCAPES:
            out.append(_RB_ESCAPES[c])
        elif c == "#" and s[index + 1:index + 2] in ("{", "$", "@"):
            out.append("\\#")
        elif (c < " " or c == "\x7f") or c > "\x7f" and _rb_escaped(c):
            point = ord(c)
            out.append(f"\\u{point:04X}" if point <= 0xFFFF else f"\\u{{{point:X}}}")
        else:
            out.append(c)
    out.append('"')
    return "".join(out)


def _rb_inspect_bytes(s):
    """inspect of the bytes of a string, as Float() shows them: anything outside printable ASCII as \\xHH."""
    out = ['"']
    data = s.encode()
    for index, byte in enumerate(data):
        c = chr(byte)
        if c in _RB_ESCAPES:
            out.append(_RB_ESCAPES[c])
        elif c == "#" and data[index + 1:index + 2] in (b"{", b"$", b"@"):
            out.append("\\#")
        elif byte < 0x20 or byte >= 0x7F:
            out.append(f"\\x{byte:02X}")
        else:
            out.append(c)
    out.append('"')
    return "".join(out)


def _rb_inspect(x):
    """inspect, as in p."""
    t = type(x)
    if x is None:
        return "nil"
    if t is str:
        return _rb_inspect_str(x)
    if t is list:
        return "[" + ", ".join(_rb_inspect(item) for item in x) + "]"
    if t.__name__ == "Range":  # an open end is not shown: 1.., ..5
        return ("" if x.low is None else _rb_inspect(x.low)) + ("..." if x.exclusive else "..") + ("" if x.high is None else _rb_inspect(x.high))
    if isinstance(x, BaseException):  # #<ZeroDivisionError: divided by 0>
        message = _rb_message(x)
        if not message:
            return t.__name__
        return "#<" + t.__name__ + (":" + _rb_inspect_str(message) if "\n" in message else ": " + message) + ">"
    return _rb_s(x)


def _rb_puts(*values):
    """puts: one line per value, the elements of an array each on its own line."""
    if not values:
        _rb_sys.stdout.write("\n")
        return None
    for value in values:
        if type(value) is list:
            _rb_puts_items(value)
            continue
        text = _rb_s(value)
        _rb_sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return None


def _rb_puts_items(values):
    for value in values:
        if type(value) is list:
            _rb_puts_items(value)
        else:
            text = _rb_s(value)
            _rb_sys.stdout.write(text if text.endswith("\n") else text + "\n")


def _rb_print(*values):
    for value in values:
        _rb_sys.stdout.write(_rb_s(value))
    return None


def _rb_p(*values):
    for value in values:
        _rb_sys.stdout.write(_rb_inspect(value) + "\n")
    if not values:
        return None
    return values[0] if len(values) == 1 else list(values)


def _rb_join(values, separator=""):
    if type(values) is not list:
        raise _rb_nomethod("join", values)
    if type(separator) is not str:
        raise TypeError(f"no implicit conversion of {_rb_what(separator)} into String")
    return separator.join(_rb_join(v, separator) if type(v) is list else _rb_s(v) for v in values)


# -- conversions --------------------------------------------------------------------------------------
def _rb_float_to_i(f):
    if f != f:
        raise FloatDomainError("NaN")
    if _rb_math.isinf(f):
        raise FloatDomainError("Infinity" if f > 0 else "-Infinity")
    return int(f)


def _rb_to_i(x):
    t = type(x)
    if t is int:
        return x
    if t is float:
        return _rb_float_to_i(x)
    if t is str:
        return _rb_str_to_i(x)
    if x is None:
        return 0
    raise _rb_nomethod("to_i", x)


def _rb_str_to_i(s):
    """String#to_i: the leading integer, 0 when there is none; underscores between digits count."""
    import re

    match = re.match(r"[ \t\n\v\f\r]*([+-]?)(\d+(?:_\d+)*)", s)
    if not match:
        return 0
    value = int(match[2].replace("_", ""))
    return -value if match[1] == "-" else value


def _rb_to_f(x):
    t = type(x)
    if t is float:
        return x
    if t is int:
        return _rb_tof(x)
    if t is str:
        return _rb_str_to_f(x)
    if x is None:
        return 0.0
    raise _rb_nomethod("to_f", x)


def _rb_str_to_f(s):
    import re

    match = re.match(r"[ \t\n\v\f\r]*([+-]?\d+(?:_\d+)*(?:\.\d+(?:_\d+)*)?(?:[eE][+-]?\d+)?)", s)
    if not match:
        match = re.match(r"[ \t\n\v\f\r]*([+-]?\.\d+(?:[eE][+-]?\d+)?)", s)
        if not match:
            return 0.0
    try:
        return float(match[1].replace("_", ""))
    except OverflowError:
        return _rb_math.inf


def _rb_Integer(x):
    """Kernel#Integer: a strict conversion."""
    import re

    t = type(x)
    if t is int:
        return x
    if t is float:
        return _rb_float_to_i(x)
    if t is str:
        text = x.strip(" \t\n\v\f\r")
        match = re.fullmatch(r"([+-]?)(0[xX][0-9a-fA-F]+(?:_[0-9a-fA-F]+)*|0[bB][01]+(?:_[01]+)*|0[oO]?[0-7]+(?:_[0-7]+)*|[1-9]\d*(?:_\d+)*|0)", text)
        if not match or "\0" in x:
            raise ArgumentError(f"invalid value for Integer(): {_rb_inspect_str(x)}")
        body = match[2].replace("_", "").lower()
        if body.startswith("0x"):
            value = int(body[2:], 16)
        elif body.startswith("0b"):
            value = int(body[2:], 2)
        elif body.startswith("0") and len(body) > 1:
            value = int(body.lstrip("0o") or "0", 8)
        else:
            value = int(body)
        return -value if match[1] == "-" else value
    if x is None:
        raise TypeError("can't convert nil into Integer")
    raise TypeError(f"can't convert {_rb_cls(x) if type(x) is not bool else _rb_what(x)} into Integer")


def _rb_Float(x):
    """Kernel#Float: a strict conversion."""
    import re

    t = type(x)
    if t is float:
        return x
    if t is int:
        return _rb_tof(x)
    if t is str:
        text = x.strip(" \t\n\v\f\r")
        if re.fullmatch(r"[+-]?(\d+(_\d+)*)(\.\d+(_\d+)*)?([eE][+-]?\d+)?", text) and "\0" not in x:
            try:
                return float(text.replace("_", ""))
            except OverflowError:
                return _rb_math.inf
        if re.fullmatch(r"[+-]?0[xX][0-9a-fA-F]+", text):
            return _rb_tof(int(text, 16))
        raise ArgumentError(f"invalid value for Float(): {_rb_inspect_bytes(x)}")
    if x is None:
        raise TypeError("can't convert nil into Float")
    raise TypeError(f"can't convert {_rb_cls(x) if type(x) is not bool else _rb_what(x)} into Float")


def _rb_math_arg(x):
    """The argument of a Math function: a number, nothing else."""
    if type(x) is int:
        return _rb_tof(x)
    if type(x) is float:
        return x
    if x is None:
        raise TypeError("can't convert nil into Float")
    if type(x) is str:
        raise TypeError("can't convert String into Float")
    raise TypeError(f"can't convert {_rb_what(x) if type(x) is bool else _rb_cls(x)} into Float")


def _rb_sqrt(x):
    value = _rb_math_arg(x)
    if value < 0:
        raise _RbDomainError("Numerical argument is out of domain - sqrt")
    return _rb_math.sqrt(value)


# -- methods ----------------------------------------------------------------------------------------
def _rb_length(x, name="length"):
    if type(x) is str or type(x) is list:
        return len(x)
    raise _rb_nomethod(name, x)


def _rb_size(x):
    """size: length of a string or an array; bytes of an Integer."""
    if type(x) is int:
        return 8 if -(1 << 62) <= x < (1 << 62) else (abs(x).bit_length() + 7) // 8
    return _rb_length(x, "size")


def _rb_empty(x):
    if type(x) is str or type(x) is list:
        return len(x) == 0
    raise _rb_nomethod("empty?", x)


def _rb_abs(x):
    if type(x) is int or type(x) is float:
        return abs(x)
    raise _rb_nomethod("abs", x)


def _rb_even(x):
    if type(x) is int:
        return x % 2 == 0
    raise _rb_nomethod("even?", x)


def _rb_odd(x):
    if type(x) is int:
        return x % 2 == 1
    raise _rb_nomethod("odd?", x)


def _rb_zero(x):
    if type(x) is int or type(x) is float:
        return x == 0
    raise _rb_nomethod("zero?", x)


def _rb_positive(x):
    if type(x) is int or type(x) is float:
        return x > 0
    raise _rb_nomethod("positive?", x)


def _rb_negative(x):
    if type(x) is int or type(x) is float:
        return x < 0
    raise _rb_nomethod("negative?", x)


def _rb_round(x, digits=None):
    """Integer#round and Float#round: halves away from zero, with Ruby's own steps for floats."""
    if type(x) is int:
        n = 0 if digits is None else _rb_int_arg(digits)
        if n >= 0:
            return x
        step = 10 ** -n
        q, r = divmod(abs(x), step)
        q += 1 if r * 2 >= step else 0
        return q * step if x >= 0 else -q * step
    if type(x) is float:
        n = 0 if digits is None else _rb_int_arg(digits)
        if n == 0:
            return _rb_float_to_i(_rb_c_round(x)) if _rb_math.isfinite(x) else _rb_float_to_i(x)
        if n < 0:
            return _rb_round(_rb_float_to_i(x), n)
        return _rb_round_float(x, n)
    raise _rb_nomethod("round", x)


def _rb_c_round(v):
    """C's round(): the nearest integer, halves away from zero."""
    if v < 0:
        return -_rb_c_round(-v)
    whole = _rb_math.floor(v)
    return float(whole + 1 if v - whole >= 0.5 else whole)


def _rb_round_float(x, digits):
    """Float#round(n), n > 0, as float.c computes it (round_half_up, then a correction)."""
    if x == 0 or not _rb_math.isfinite(x):
        return x
    binexp = _rb_math.frexp(x)[1]

    def cdiv(a, b):  # C integer division truncates toward zero
        return -(-a // b) if a < 0 else a // b

    if digits >= 17 - (cdiv(binexp, 4) if binexp > 0 else cdiv(binexp, 3) - 1):
        return x
    if digits < -(cdiv(binexp, 3) + 1 if binexp > 0 else cdiv(binexp, 4)):
        return 0.0
    if digits > 14:
        from decimal import ROUND_HALF_UP, Decimal, localcontext

        with localcontext() as context:
            context.prec = 800
            return float(Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))
    s = 10.0 ** digits
    f = _rb_c_round(x * s)
    if x > 0:
        if (f + 0.5) / s <= x:
            f += 1
    elif (f - 0.5) / s >= x:
        f -= 1
    return f / s


def _rb_floor(x):
    if type(x) is int:
        return x
    if type(x) is float:
        if not _rb_math.isfinite(x):
            return _rb_float_to_i(x)
        return _rb_math.floor(x)
    raise _rb_nomethod("floor", x)


def _rb_ceil(x):
    if type(x) is int:
        return x
    if type(x) is float:
        if not _rb_math.isfinite(x):
            return _rb_float_to_i(x)
        return _rb_math.ceil(x)
    raise _rb_nomethod("ceil", x)


def _rb_upcase(s):
    if type(s) is str:
        return s.upper()
    raise _rb_nomethod("upcase", s)


def _rb_downcase(s):
    if type(s) is str:
        return s.lower()
    raise _rb_nomethod("downcase", s)


def _rb_capitalize(s):
    if type(s) is str:
        return s[:1].upper() + s[1:].lower()
    raise _rb_nomethod("capitalize", s)


def _rb_strip(s):
    if type(s) is str:
        return s.strip(" \t\n\v\f\r\0")
    raise _rb_nomethod("strip", s)


def _rb_reverse(x):
    if type(x) is str or type(x) is list:
        return x[::-1]
    raise _rb_nomethod("reverse", x)


def _rb_include(x, item):
    if type(x) is str:
        if type(item) is not str:
            raise TypeError(f"no implicit conversion of {_rb_what(item)} into String")
        return item in x
    if type(x) is list:
        return any(_rb_eq(element, item) for element in x)
    if type(x).__name__ == "Range":
        return x.covers(item)
    raise _rb_nomethod("include?", x)


def _rb_chars(s):
    if type(s) is str:
        return list(s)
    raise _rb_nomethod("chars", s)


def _rb_split(s, separator=None):
    """String#split without a limit: by runs of white space, or by a string; trailing empty fields go."""
    if type(s) is not str:
        raise _rb_nomethod("split", s)
    if separator is None or separator == " ":
        return s.split()
    if type(separator) is not str:
        raise TypeError(f"wrong argument type {_rb_cls(separator) if not (separator is True or separator is False) else _rb_what(separator)} (expected Regexp)")
    parts = list(s) if separator == "" else s.split(separator)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def _rb_start_with(s, prefix):
    if type(s) is not str:
        raise _rb_nomethod("start_with?", s)
    if type(prefix) is not str:
        raise TypeError(f"no implicit conversion of {_rb_what(prefix)} into String")
    return s.startswith(prefix)


def _rb_end_with(s, suffix):
    if type(s) is not str:
        raise _rb_nomethod("end_with?", s)
    if type(suffix) is not str:
        raise TypeError(f"no implicit conversion of {_rb_what(suffix)} into String")
    return s.endswith(suffix)


def _rb_first(x):
    if type(x) is list:
        return x[0] if x else None
    raise _rb_nomethod("first", x)


def _rb_last(x):
    if type(x) is list:
        return x[-1] if x else None
    raise _rb_nomethod("last", x)


def _rb_push(x, *items):
    if type(x) is list:
        x.extend(items)
        return x
    raise _rb_nomethod("push", x)


def _rb_shovel(x, item):
    """Array#<<: the array grows in place; strings are refused by the translation (they are immutable in Python)."""
    if type(x) is list:
        x.append(item)
        return x
    if type(x) is int and type(item) is int:
        return x << item if item >= 0 else x >> -item
    if type(x) is str:
        raise _rb_unsupported("String#<<", "une chaîne modifiée sur place n'a pas d'équivalent Python")
    raise _rb_nomethod("<<", x)


def _rb_pop(x):
    if type(x) is list:
        return x.pop() if x else None
    raise _rb_nomethod("pop", x)


def _rb_shift(x):
    if type(x) is list:
        return x.pop(0) if x else None
    raise _rb_nomethod("shift", x)


def _rb_sort(x):
    if type(x) is not list:
        raise _rb_nomethod("sort", x)
    import functools

    # Python compares (new, existing); Ruby (existing, new): the same failing pair gives the same message.
    return sorted(x, key=functools.cmp_to_key(lambda a, b: -_rb_compare(b, a)))


def _rb_max(x):
    if type(x) is not list:
        raise _rb_nomethod("max", x)
    best = None
    for index, item in enumerate(x):
        if index == 0 or _rb_compare(best, item) < 0:
            best = item
    return best


def _rb_min(x):
    if type(x) is not list:
        raise _rb_nomethod("min", x)
    best = None
    for index, item in enumerate(x):
        if index == 0 or _rb_compare(best, item) > 0:
            best = item
    return best


def _rb_newarray_max(x):
    """[a, b].max on an array written in place: Ruby's VM compares the new element on the left (opt_newarray_send)."""
    best = None
    for index, item in enumerate(x):
        if index == 0 or _rb_compare(item, best) > 0:
            best = item
    return best


def _rb_newarray_min(x):
    best = None
    for index, item in enumerate(x):
        if index == 0 or _rb_compare(item, best) < 0:
            best = item
    return best


def _rb_sum(x):
    """Array#sum: integers exactly, floats with Kahan-Babuska compensation, as Ruby does."""
    if type(x) is str:  # String#sum: a checksum of the bytes
        return sum(x.encode()) % 65536
    if type(x).__name__ == "Range":
        x = list(x.values())
    if type(x) is not list:
        raise _rb_nomethod("sum", x)
    total = 0
    index = 0
    while index < len(x) and type(x[index]) is int:
        total += x[index]
        index += 1
    if index == len(x):
        return total
    if type(x[index]) is float:
        f = _rb_tof(total)
        c = 0.0
        while index < len(x) and _rb_isnum(x[index]):
            value = _rb_tof(x[index]) if type(x[index]) is int else x[index]
            if not _rb_math.isfinite(value) or not _rb_math.isfinite(f):
                f, c = f + value, 0.0
                if f != f:
                    break
            else:
                t = f + value
                if _rb_math.isfinite(t):
                    c += (f - t) + value if abs(f) >= abs(value) else (value - t) + f
                f = t
            index += 1
        total = f + c
    for item in x[index:]:
        total = _rb_add(total, item)
    return total


def _rb_uniq(x):
    if type(x) is not list:
        raise _rb_nomethod("uniq", x)
    out = []
    for item in x:
        if not any(_rb_eql(item, seen) for seen in out):
            out.append(item)
    return out


def _rb_index(x, i):
    """x[i] for one integer index: nil outside the bounds."""
    if type(x) is str and type(i) is str:  # String#[] with a string: the string itself when found
        return i if i in x else None
    if type(x) is list or type(x) is str:
        n = _rb_long_arg(i)
        if n < 0:
            n += len(x)
        if 0 <= n < len(x):
            return x[n]
        return None
    if type(x) is int:
        if i is None and _rb_special(x):  # a small Integer converts nil itself; a big one through to_int
            raise TypeError("no implicit conversion of nil into Integer")
        n = _rb_int_arg(i)
        return (x >> n) & 1 if n >= 0 else 0
    raise _rb_nomethod("[]", x)


def _rb_fetch(x, i):
    """Array#fetch: IndexError outside the bounds."""
    if type(x) is not list:
        raise _rb_nomethod("fetch", x)
    n = _rb_long_arg(i)
    k = n + len(x) if n < 0 else n
    if not 0 <= k < len(x):
        raise IndexError(f"index {n} outside of array bounds: {-len(x)}...{len(x)}")
    return x[k]


def _rb_store(x, i, value):
    """x[i] = value: past the end, the array grows with nil; before the start, IndexError."""
    if type(x) is list:
        n = _rb_long_arg(i)
        if n < 0:
            if n + len(x) < 0:
                raise IndexError(f"index {n} too small for array; minimum: -{len(x)}")
            n += len(x)
        if n >= len(x):
            x.extend([None] * (n - len(x) + 1))
        x[n] = value
        return value
    if type(x) is str:
        raise _rb_unsupported("String#[]=", "une chaîne modifiée sur place n'a pas d'équivalent Python")
    raise _rb_nomethod("[]=", x)


def _rb_times(n):
    if type(n) is int:
        return range(n)
    raise _rb_nomethod("times", n)


def _rb_upto(a, b):
    if type(a) is not int:
        raise _rb_nomethod("upto", a)
    if type(b) is int:
        return range(a, b + 1)
    if type(b) is float:
        return range(a, _rb_math.floor(b) + 1) if _rb_math.isfinite(b) or b < 0 else _rb_count_from(a)
    raise ArgumentError(f"comparison of Integer with {_rb_what(b) if b is None or type(b) is bool else _rb_cls(b)} failed")


def _rb_downto(a, b):
    if type(a) is not int:
        raise _rb_nomethod("downto", a)
    if type(b) is int:
        return range(a, b - 1, -1)
    if type(b) is float:
        return range(a, _rb_math.ceil(b) - 1, -1) if _rb_math.isfinite(b) or b > 0 else _rb_count_from(a, -1)
    raise ArgumentError(f"comparison of Integer with {_rb_what(b) if b is None or type(b) is bool else _rb_cls(b)} failed")


def _rb_count_from(start, step=1):
    while True:
        yield start
        start += step


def _rb_iter(x, name="each"):
    """What each (map, select…) goes through: the array itself (it sees the elements added during the loop), a range."""
    if type(x) is list:
        return x
    if type(x).__name__ == "Range":
        return x.values()
    if type(x) is str and name == "count":  # String#count counts characters: it needs an argument
        raise ArgumentError("wrong number of arguments (given 0, expected 1+)")
    raise _rb_nomethod(name, x)


def _rb_each_char(s):
    if type(s) is str:
        return s
    raise _rb_nomethod("each_char", s)


def _rb_each(x):
    return _rb_iter(x, "each")


def _rb_each_with_index(x):
    if type(x) is list:
        return enumerate(x)
    if type(x).__name__ == "Range":
        return enumerate(x.values())
    raise _rb_nomethod("each_with_index", x)


class _RbRange:
    """A Ruby range (a..b, a...b), with the iteration rules of Integer ranges."""

    __slots__ = ("low", "high", "exclusive")

    def __init__(self, low, high, exclusive):
        if not (_rb_isnum(low) and _rb_isnum(high)) and not (type(low) is str and type(high) is str) and not (low is None or high is None):
            raise ArgumentError("bad value for range")
        self.low, self.high, self.exclusive = low, high, exclusive

    def values(self):
        if type(self.low) is float or self.low is None:
            raise TypeError("can't iterate from " + _rb_cls(self.low))
        if type(self.low) is not int:
            raise _rb_unsupported("Range", "seuls les intervalles d'entiers sont parcourus par la traduction")
        if self.high is None:  # 1.. : without end
            return _rb_count_from(self.low)
        if type(self.high) is int:
            return range(self.low, self.high if self.exclusive else self.high + 1)
        high = self.high
        if not _rb_math.isfinite(high):
            return _rb_count_from(self.low) if high > 0 else range(0)
        stop = _rb_math.ceil(high) if self.exclusive else _rb_math.floor(high) + 1
        return range(self.low, stop)

    def covers(self, item):
        if self.low is not None and _rb_spaceship(self.low, item) not in (-1, 0):
            return False
        if self.high is None:
            return True
        c = _rb_spaceship(item, self.high)
        return c == -1 or c == 0 and not self.exclusive

    def to_a(self):
        if self.high is None and self.low is not None:
            raise RangeError("cannot convert endless range to an array")
        return list(self.values())


_RbRange.__name__ = _RbRange.__qualname__ = "Range"


def _rb_range(low, high, exclusive):
    return _RbRange(low, high, exclusive)


def _rb_to_a(x):
    if type(x) is list:
        return x
    if type(x).__name__ == "Range":
        return x.to_a()
    if x is None:
        return []
    raise _rb_nomethod("to_a", x)


def _rb_message(error):
    """Exception#message."""
    if not isinstance(error, BaseException):
        raise _rb_nomethod("message", error)
    return str(error) if error.args else type(error).__name__


class _RbClass(str):
    """A Ruby class, known by its name (x.class): shown as Ruby shows it, Integer and not "Integer"."""


_RbClass.__name__ = _RbClass.__qualname__ = "Class"


def _rb_class(x):
    """Object#class."""
    return _RbClass(_rb_cls(x))


def _rb_is_a(x, name):
    """is_a? for the classes of the subset."""
    t = type(x)
    if name in ("Object", "BasicObject", "Kernel", "Comparable"):
        return name != "Comparable" or _rb_isnum(x) or t is str
    if name == "Numeric":
        return t is int or t is float
    return _rb_cls(x) == name


def _rb_and(a, b):
    """a && b: a when it is nil or false, b otherwise (b is computed only then)."""
    return b() if a is not None and a is not False else a


def _rb_or(a, b):
    """a || b: a when it is neither nil nor false, b otherwise."""
    return a if a is not None and a is not False else b()


def _rb_count(x):
    if type(x) is list:
        return len(x)
    if type(x) is str:
        raise ArgumentError("wrong number of arguments (given 0, expected 1+)")
    raise _rb_nomethod("count", x)


def _rb_append(x, *items):
    if type(x) is list:
        x.extend(items)
        return x
    raise _rb_nomethod("append", x)


def _rb_dup(x):
    return list(x) if type(x) is list else x


def _rb_case_eq(pattern, value):
    """pattern === value, as `when` compares: a range contains, anything else is ==."""
    if type(pattern).__name__ == "Range":
        return pattern.covers(value)
    return _rb_eq(pattern, value)


def _rb_raise_message(x):
    """raise with one value: a String becomes a RuntimeError."""
    if type(x) is str:
        return x
    raise TypeError("exception class/object expected")


def _rb_flat_map(results):
    out = []
    for item in results:
        if type(item) is list:
            out.extend(item)
        else:
            out.append(item)
    return out


def _rb_sort_by(values, key):
    import functools

    keyed = [(key(v), v) for v in values]
    keyed.sort(key=functools.cmp_to_key(lambda a, b: -_rb_compare(b[0], a[0])))
    return [v for _, v in keyed]


def _rb_max_by(values, key):
    best, best_key = None, None
    for index, value in enumerate(values):
        k = key(value)
        if index == 0 or _rb_compare(k, best_key) > 0:
            best, best_key = value, k
    return best


def _rb_min_by(values, key):
    best, best_key = None, None
    for index, value in enumerate(values):
        k = key(value)
        if index == 0 or _rb_compare(k, best_key) < 0:
            best, best_key = value, k
    return best


def _rb_inject(values, combine, *initial):
    """inject/reduce: without a start value the first element is the start, and an empty list gives nil."""
    items = list(values)
    if initial:
        total = initial[0]
    elif not items:
        return None
    else:
        total, items = items[0], items[1:]
    for item in items:
        total = combine(total, item)
    return total
