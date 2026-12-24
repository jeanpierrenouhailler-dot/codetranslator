"""Perl 5 semantics in Python, for code translated from Perl (languages/perl).

A translated module copies the definitions it needs from this file (languages/python/from_perl.py),
so that the Python program behaves like the Perl one: Perl's scalars (undef, numbers, strings, the
booleans of 5.36), its conversions between them, its arithmetic (integers of 64 bits that become
floating-point numbers when they overflow), the text of its numbers, its built-in functions and its
error messages. Perl values are Python values: undef is None, a boolean is bool, an integer int, a
floating-point number float, a string str, an array list. Strings are sequences of characters: the
subset only reads ASCII text from the source.
"""
# ruff: noqa: N801, N818, E501, PLR0911, PLR0912

import functools as _pl_functools
import math as _pl_math
import re as _pl_re
import sys as _pl_sys

_PL_IV_MIN = -(2 ** 63)
_PL_IV_MAX = 2 ** 63 - 1
_PL_UV_MAX = 2 ** 64 - 1
_PL_NV_EXACT = 2 ** 53


# What `die` throws: its value is the message, as $@ holds it.
def _pl_die_class():
    """The exception of die, one for the whole program: every translated module uses the same.

    Without it, the die of a module would not be caught by the eval { … } (except _PlDie) of another.
    """
    shared = _pl_sys.modules.setdefault("_pl_errors", type(_pl_sys)("_pl_errors"))
    if not hasattr(shared, "die"):

        class _PlDie(Exception):
            def __init__(self, value):
                super().__init__(value)
                self.value = value

            def __str__(self):
                return _pl_s(self.value)

        _PlDie.__name__ = _PlDie.__qualname__ = "die"
        _PlDie.__module__ = "builtins"
        shared.die = _PlDie
    return shared.die


_PlDie = _pl_die_class()


def _pl_where(file, line):
    return f" at {file} line {line}.\n"


def _pl_die(items, file, line):
    """die LIST: the text of the list; without a final newline, Perl adds where it died."""
    text = "".join(_pl_s(item) for item in items)
    if text == "":
        text = "Died"
    if not text.endswith("\n"):
        text += _pl_where(file, line)
    raise _PlDie(text)


def _pl_warn(items, file, line):
    text = "".join(_pl_s(item) for item in items)
    if text == "":
        text = "Warning: something's wrong"
    if not text.endswith("\n"):
        text += _pl_where(file, line)
    _pl_out_flush()
    _pl_sys.stderr.write(text)
    _pl_sys.stderr.flush()
    return True


def _pl_uncaught(kind, value, traceback):
    """An exception nobody caught ends the program as Perl's does: the message, then exit status 255."""
    if isinstance(value, _PlDie):
        _pl_out_flush()
        _pl_sys.stderr.write(_pl_s(value.value))
        _pl_sys.stderr.flush()
        import os as _pl_os

        _pl_os._exit(255)
    _pl_sys.__excepthook__(kind, value, traceback)



def _pl_exit(code=0):
    _pl_out_flush()
    raise SystemExit(_pl_iv_trunc(code) & 0xFF)


# -- conversions ----------------------------------------------------------------------------------------
def _pl_fmt_nv(value):
    """The text of a floating-point number: %.15g, Inf, NaN, and 0 for -0.0."""
    if value != value:
        return "NaN"
    if value in (_pl_math.inf, -_pl_math.inf):
        return "Inf" if value > 0 else "-Inf"
    if value == 0:
        return "0"
    return "%.15g" % value


def _pl_s(value):
    """A scalar as a string."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if value is True:
        return "1"
    if value is False:
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _pl_fmt_nv(value)
    raise TypeError(f"valeur Perl inattendue : {value!r}")


_PL_NUMBER = _pl_re.compile(r"[ \t\n\r\f\v]*([+-]?)(?:(\d+)(\.\d*)?|\.(\d+))(?:[eE]([+-]?\d+))?")
_PL_INTEGER = _pl_re.compile(r"[ \t\n\r\f\v]*[+-]?\d+[ \t\n\r\f\v]*\Z")
_PL_INFNAN = _pl_re.compile(r"[ \t\n\r\f\v]*([+-]?)(inf(?:inity)?|nan)", _pl_re.IGNORECASE)


def _pl_str_num(text):
    """Perl's numeric value of a string: an integer when the whole string is one, else a float from its numeric prefix."""
    if _PL_INTEGER.match(text):
        number = int(text)
        if _PL_IV_MIN <= number <= _PL_UV_MAX:
            return number
        return float(number)
    special = _PL_INFNAN.match(text)
    if special:
        value = _pl_math.nan if special.group(2).lower() == "nan" else _pl_math.inf
        return -value if special.group(1) == "-" else value
    match = _PL_NUMBER.match(text)
    if not match:
        return 0.0
    sign, whole, fraction, only_fraction, exponent = match.groups()
    if whole is not None and fraction is None and exponent is not None and match.end() == len(text.rstrip(" \t\n\r\f\v")):
        value = float(match.group(0))
        if value.is_integer() and abs(value) < _PL_NV_EXACT:
            return int(value)
        return value
    try:
        return float(match.group(0))
    except OverflowError:
        return -_pl_math.inf if sign == "-" else _pl_math.inf


def _pl_n(value):
    """A scalar as a number (int or float)."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return value
    if value is None:
        return 0
    if isinstance(value, str):
        return _pl_str_num(value)
    raise TypeError(f"valeur Perl inattendue : {value!r}")


def _pl_nv(value):
    number = _pl_n(value)
    if isinstance(number, int):
        return float(number)
    return number


def _pl_iv(value):
    """The integer Perl's arithmetic uses for a value, or None when it works on floating-point numbers."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int):
        return value
    if value is None:  # undef: Perl's arithmetic takes the floating-point path
        return None
    if isinstance(value, float):
        if value.is_integer() and abs(value) < _PL_NV_EXACT:
            return int(value)
        return None
    number = _pl_str_num(value)
    return number if isinstance(number, int) else None


def _pl_iv_trunc(value):
    """An integer argument (index, count, character code): the number truncated toward zero, within 64 bits."""
    number = _pl_n(value)
    if isinstance(number, float):
        if number != number:
            return 0
        if number >= 2.0 ** 63:
            return _PL_IV_MAX
        if number <= -(2.0 ** 63):
            return _PL_IV_MIN
        return int(number)
    return number


def _pl_t(value):
    """Perl's truth: undef, 0, 0.0, "" and "0" are false."""
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, str):
        return value != "" and value != "0"
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, (list, range)):
        return len(value) > 0
    return True


def _pl_or(left, right):
    return left if _pl_t(left) else right()


def _pl_and(left, right):
    return right() if _pl_t(left) else left


def _pl_dor(left, right):
    return left if left is not None else right()


def _pl_not(value):
    return not _pl_t(value)


# -- arithmetic ------------------------------------------------------------------------------------------
def _pl_int_result(number, fallback):
    if _PL_IV_MIN <= number <= _PL_UV_MAX:
        return number
    return fallback()


def _pl_add(a, b):
    x, y = _pl_iv(a), _pl_iv(b)
    if x is not None and y is not None:
        return _pl_int_result(x + y, lambda: _pl_nv(a) + _pl_nv(b))
    return _pl_nv(a) + _pl_nv(b)


def _pl_sub(a, b):
    x, y = _pl_iv(a), _pl_iv(b)
    if x is not None and y is not None:
        return _pl_int_result(x - y, lambda: _pl_nv(a) - _pl_nv(b))
    return _pl_nv(a) - _pl_nv(b)


def _pl_mul(a, b):
    x, y = _pl_iv(a), _pl_iv(b)
    if x is not None and y is not None:
        return _pl_int_result(x * y, lambda: _pl_nv(a) * _pl_nv(b))
    return _pl_nv(a) * _pl_nv(b)


def _pl_div(a, b, file, line):
    divisor = _pl_n(b)
    if divisor == 0:
        _pl_die(["Illegal division by zero"], file, line)
    x, y = _pl_iv(a), _pl_iv(b)
    if x is not None and y is not None and (abs(x) >= _PL_NV_EXACT or abs(y) >= _PL_NV_EXACT) and x % y == 0:
        return x // y
    left = _pl_nv(a)
    try:
        return left / float(divisor)
    except OverflowError:
        return _pl_math.copysign(_pl_math.inf, left) * _pl_math.copysign(1.0, float(divisor))


def _pl_ffloor(x):
    """floor() of C: a float, infinities and NaN kept."""
    return float(_pl_math.floor(x)) if _pl_math.isfinite(x) else x


def _pl_mod(a, b, file, line):
    """%, as pp_modulo computes it: on integers (up to 2**64) when it can, else on floating-point numbers, with the sign of b."""
    use_double = dright_valid = False
    dright = dleft = 0.0
    right = _pl_iv(b)
    if right is not None:
        right_neg, right = right < 0, abs(right)
    else:
        dright = _pl_nv(b)
        right_neg = dright < 0
        dright = -dright if right_neg else dright
        if dright < 2.0 ** 64:
            right, dright_valid = int(dright), True
        else:
            use_double = True
    left = None if use_double else _pl_iv(a)
    if left is not None:
        left_neg, left = left < 0, abs(left)
    else:
        dleft = _pl_nv(a)
        left_neg = dleft < 0
        dleft = -dleft if left_neg else dleft
        if not use_double:
            if dleft < 2.0 ** 64:
                left = int(dleft)
            else:  # left too big for an integer: both become floating-point numbers, rounded
                dleft = _pl_ffloor(dleft + 0.5)
                use_double = True
                dright = _pl_ffloor(dright + 0.5) if dright_valid else float(right)
    if use_double:
        if not dright:
            _pl_die(["Illegal modulus zero"], file, line)
        answer = _pl_math.fmod(dleft, dright) if dleft != _pl_math.inf and dright == dright else _pl_math.nan
        if dright == _pl_math.inf and dleft == dleft and dleft != _pl_math.inf:
            answer = dleft
        if left_neg != right_neg and answer:
            answer = dright - answer
        return -answer if right_neg else answer
    if not right:
        _pl_die(["Illegal modulus zero"], file, line)
    whole = left % right
    if left_neg != right_neg and whole:
        whole = right - whole
    if right_neg:
        return -whole if whole <= 2 ** 63 else -float(whole)
    return whole


def _pl_pow(a, b):
    """**, as pp_pow computes it: an integer when the result is sure to fit in 64 bits (and the base is not a power of 2)."""
    x, y = _pl_iv(a), _pl_iv(b)
    if x is not None and y is not None and y >= 0:
        base = abs(x)
        if base & (base - 1) == 0:  # 0, 1, 2, 4…: a floating-point product, exact for these bases
            result, factor, power = 1.0, float(x), y
            while power:
                if power & 1:
                    result *= factor
                power >>= 1
                if power:
                    factor *= factor
            return result
        if y * base.bit_length() <= 64:
            whole = base ** y
            if x >= 0 or y % 2 == 0:
                return whole
            return -whole if whole <= 2 ** 63 else -float(whole)
    return _pl_float_pow(_pl_nv(a), _pl_nv(b))


def _pl_float_pow(x, y):
    try:
        return _pl_math.pow(x, y)
    except OverflowError:
        if x < 0 and y.is_integer() and int(y) % 2 == 1:
            return -_pl_math.inf
        return _pl_math.inf
    except (ValueError, ZeroDivisionError):
        if x == 0 and y < 0:
            return _pl_math.copysign(_pl_math.inf, x) if y.is_integer() and int(y) % 2 == 1 else _pl_math.inf
        return _pl_math.nan


def _pl_neg(value):
    if isinstance(value, str) and value:
        first = value[0]
        if first.isalpha() and first.isascii() or first == "_":
            return "-" + value
        if first == "+" or first == "-" and not _pl_looks_like_number(value):
            return ("+" if first == "-" else "-") + value[1:]
    whole = _pl_iv(value)
    if whole is not None:
        result = -whole
        return result if result >= _PL_IV_MIN else float(result)
    result = -_pl_nv(value)
    if result == 0 and not isinstance(value, float):  # -"", -undef, -"0.0": 0, not -0
        return 0.0
    return result


def _pl_looks_like_number(value):
    if not isinstance(value, str):
        return value is not None
    text = value.strip(" \t\n\r\f\v") if value[:1] in " \t\n\r\f\v" else value.rstrip(" \t\n\r\f\v")
    if _PL_INTEGER.match(text):
        return True
    if _pl_re.fullmatch(r"[+-]?(inf(inity)?|nan)", text, _pl_re.IGNORECASE):
        return True
    match = _PL_NUMBER.match(text)
    return bool(match) and match.end() == len(text)


def _pl_int(value):
    number = _pl_n(value)
    if isinstance(number, float):
        if number != number or abs(number) == _pl_math.inf:
            return number
        whole = _pl_math.trunc(number)
        if _PL_IV_MIN <= whole <= _PL_UV_MAX:
            return whole
        return float(whole)
    return number


def _pl_abs(value):
    number = _pl_n(value)
    return abs(number)


def _pl_incr(value):
    """++: on a string of letters then digits, Perl's "magic" increment ("az" -> "ba", "Zz" -> "AAa", "a9" -> "b0")."""
    if isinstance(value, str) and value and _pl_re.fullmatch(r"[a-zA-Z]*[0-9]*", value):
        chars = list(value)
        index = len(chars) - 1
        while index >= 0:
            char = chars[index]
            if char == "z":
                chars[index] = "a"
            elif char == "Z":
                chars[index] = "A"
            elif char == "9":
                chars[index] = "0"
            else:
                chars[index] = chr(ord(char) + 1)
                return "".join(chars)
            index -= 1
        first = value[0]
        lead = "a" if first.islower() else "A" if first.isupper() else "1"
        return lead + "".join(chars)
    return _pl_add(value, 1)


def _pl_decr(value):
    return _pl_sub(value, 1)


def _pl_sqrt(value, file, line):
    number = _pl_nv(value)
    if number < 0:
        _pl_die([f"Can't take sqrt of {'%g' % number}"], file, line)
    return _pl_math.sqrt(number)


def _pl_log(value, file, line):
    number = _pl_nv(value)
    if number <= 0:
        _pl_die([f"Can't take log of {'%g' % number}"], file, line)
    return _pl_math.log(number)


def _pl_exp(value):
    try:
        return _pl_math.exp(_pl_nv(value))
    except OverflowError:
        return _pl_math.inf


def _pl_sin(value):
    number = _pl_nv(value)
    return _pl_math.nan if abs(number) == _pl_math.inf else _pl_math.sin(number)


def _pl_cos(value):
    number = _pl_nv(value)
    return _pl_math.nan if abs(number) == _pl_math.inf else _pl_math.cos(number)


def _pl_atan2(y, x):
    return _pl_math.atan2(_pl_nv(y), _pl_nv(x))


def _pl_hex(value):
    text = _pl_s(value)
    text = text[2:] if text[:2] in ("0x", "0X") else text[1:] if text[:1] in ("x", "X") else text
    return _pl_digits(text, 16)


def _pl_oct(value):
    text = _pl_s(value).lstrip(" \t\n\r\f\v")
    prefix = text[:2].lower()
    if prefix in ("0x", "0b", "0o"):
        return _pl_digits(text[2:], {"0x": 16, "0b": 2, "0o": 8}[prefix])
    if text[:1].lower() in ("x", "b", "o"):
        return _pl_digits(text[1:], {"x": 16, "b": 2, "o": 8}[text[:1].lower()])
    return _pl_digits(text, 8)


def _pl_digits(text, base):
    """The digits of `base` at the start of `text` (an underscore may separate two of them), as hex() and oct() read them."""
    value = 0
    previous_digit = False
    for index, char in enumerate(text):
        if char == "_" and previous_digit and index + 1 < len(text) and text[index + 1] in "0123456789abcdefABCDEF"[:base + (6 if base == 16 else 0)]:
            previous_digit = False
            continue
        digit = int(char, 16) if char in "0123456789abcdefABCDEF" else 99
        if digit >= base:
            break
        value = value * base + digit
        previous_digit = True
    return value if value <= _PL_UV_MAX else float(value)


# -- comparison ------------------------------------------------------------------------------------------
def _pl_num_eq(a, b):
    return _pl_n(a) == _pl_n(b)


def _pl_num_ne(a, b):
    return _pl_n(a) != _pl_n(b)


def _pl_lt(a, b):
    return _pl_n(a) < _pl_n(b)


def _pl_le(a, b):
    return _pl_n(a) <= _pl_n(b)


def _pl_gt(a, b):
    return _pl_n(a) > _pl_n(b)


def _pl_ge(a, b):
    return _pl_n(a) >= _pl_n(b)


def _pl_ncmp(a, b):
    x, y = _pl_n(a), _pl_n(b)
    if x != x or y != y:
        return None
    return (x > y) - (x < y)


def _pl_str_eq(a, b):
    return _pl_s(a) == _pl_s(b)


def _pl_str_ne(a, b):
    return _pl_s(a) != _pl_s(b)


def _pl_str_lt(a, b):
    return _pl_s(a) < _pl_s(b)


def _pl_str_le(a, b):
    return _pl_s(a) <= _pl_s(b)


def _pl_str_gt(a, b):
    return _pl_s(a) > _pl_s(b)


def _pl_str_ge(a, b):
    return _pl_s(a) >= _pl_s(b)


def _pl_scmp(a, b):
    x, y = _pl_s(a), _pl_s(b)
    return (x > y) - (x < y)


# -- strings ---------------------------------------------------------------------------------------------
def _pl_cat(*parts):
    return "".join(_pl_s(part) for part in parts)


def _pl_repeat(value, count):
    times = _pl_n(count)
    if isinstance(times, float) and (times != times or abs(times) == _pl_math.inf):
        return ""
    times = _pl_iv_trunc(times)
    return _pl_s(value) * times if times > 0 else ""


def _pl_repeat_list(items, count):
    times = _pl_n(count)
    if isinstance(times, float) and (times != times or abs(times) == _pl_math.inf):
        return []
    times = _pl_iv_trunc(times)
    return list(items) * times if times > 0 else []


def _pl_length(value):
    return None if value is None else len(_pl_s(value))


def _pl_lc(value):
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c.lower() if ord(c) > 255 else c for c in _pl_s(value))


def _pl_uc(value):
    return "".join(chr(ord(c) - 32) if "a" <= c <= "z" else c.upper() if ord(c) > 255 else c for c in _pl_s(value))


def _pl_lcfirst(value):
    text = _pl_s(value)
    return _pl_lc(text[:1]) + text[1:]


def _pl_ucfirst(value):
    text = _pl_s(value)
    return _pl_uc(text[:1]) + text[1:]


def _pl_chr(value):
    code = _pl_iv_trunc(value)
    if code < 0:
        return "\ufffd"
    if code > 0x10FFFF:
        raise ValueError("chr : code de caractère hors d'Unicode")
    return chr(code)


def _pl_ord(value):
    text = _pl_s(value)
    return ord(text[0]) if text else 0


def _pl_substr(value, offset, *length):
    """substr EXPR, OFFSET [, LENGTH]: Perl's rules for negative offsets and lengths, undef outside the string."""
    text = _pl_s(value)
    size = len(text)
    start = _pl_iv_trunc(offset)
    if start < 0 and size:
        start += size
    if start > size:
        return None
    if length:
        count = _pl_iv_trunc(length[0])
        if count < 0:
            end = size + count
        elif start < 0:
            end = start + count
        else:
            end = min(size, start + count)
    else:
        end = size
    if end < 0:
        if start < 0:
            return None
        end = 0
    elif start < 0:
        start = 0
    end = max(end, start)
    end = min(end, size)
    return text[start:end]


def _pl_index(text, needle, *position):
    haystack, sought = _pl_s(text), _pl_s(needle)
    start = _pl_iv_trunc(position[0]) if position else 0
    start = min(max(start, 0), len(haystack))
    return haystack.find(sought, start)


def _pl_rindex(text, needle, *position):
    haystack, sought = _pl_s(text), _pl_s(needle)
    start = _pl_iv_trunc(position[0]) if position else len(haystack)
    start = min(max(start, 0), len(haystack))
    return haystack.rfind(sought, 0, start + len(sought))


def _pl_reverse_str(*items):
    return "".join(_pl_s(item) for item in items)[::-1]


def _pl_join(separator, items):
    return _pl_s(separator).join(_pl_s(item) for item in items)


def _pl_chomp(value):
    text = _pl_s(value) if value is not None else None
    if text is not None and text.endswith("\n"):
        return text[:-1]
    return value


def _pl_chop(value):
    text = _pl_s(value)
    return text[:-1]


def _pl_quotemeta(value):
    """Every character but [A-Za-z0-9_] gets a backslash; in a string of characters (one above 255), not those above 127."""
    text = _pl_s(value)
    wide = any(ord(c) > 255 for c in text)
    return "".join(c if c.isascii() and (c.isalnum() or c == "_") or wide and ord(c) > 127 else "\\" + c for c in text)


def _pl_interp_list(items):
    """An array inside a double-quoted string: its elements joined by a space ($")."""
    return " ".join(_pl_s(item) for item in items)


# -- sprintf ---------------------------------------------------------------------------------------------
_PL_FORMAT = _pl_re.compile(r"%(?:(\d+)\$)?([-+ 0#]*)(\*(?:\d+\$)?|\d+)?(?:\.(\*(?:\d+\$)?|\d*))?(hh|h|ll|l|q|L|V|z|t|j)?([csdiuoxXeEfFgGbB%])")


def _pl_sprintf(fmt, *args):
    """Perl's sprintf: C's conversions, with Perl's conversions of the values (strings to numbers, Inf, NaN)."""
    text = _pl_s(fmt)
    out = []
    position = 0
    next_arg = 0

    def take(explicit):
        nonlocal next_arg
        if explicit:
            index = int(explicit) - 1
        else:
            index = next_arg
            next_arg += 1
        return args[index] if 0 <= index < len(args) else None

    index = 0
    while index < len(text):
        percent = text.find("%", index)
        if percent < 0:
            out.append(text[index:])
            break
        out.append(text[index:percent])
        match = _PL_FORMAT.match(text, percent)
        if not match:
            out.append("%")
            index = percent + 1
            continue
        explicit, flags, width, precision, _size, conversion = match.groups()
        index = match.end()
        if conversion == "%":
            out.append("%")
            continue
        if width and width.startswith("*"):
            given = _pl_iv_trunc(take(width[1:-1] if width.endswith("$") else None))
            if given < 0:
                flags += "-"
                given = -given
            width_value = given
        else:
            width_value = int(width) if width else 0
        precision_value = None
        if precision is not None:
            if precision.startswith("*"):
                given = _pl_iv_trunc(take(precision[1:-1] if precision.endswith("$") else None))
                precision_value = given if given >= 0 else None
            else:
                precision_value = int(precision) if precision else 0
        value = take(explicit)
        out.append(_pl_format_one(conversion, flags, width_value, precision_value, value))
        position += 1
    return "".join(out)


def _pl_pad(body, flags, width, numeric):
    if len(body) >= width:
        return body
    if "-" in flags:
        return body + " " * (width - len(body))
    if "0" in flags and numeric is not False:
        sign = body[:1] if body[:1] in "+- " and numeric else ""
        prefix = ""
        rest = body[len(sign):]
        if numeric and rest[:2].lower() in ("0x", "0b"):
            prefix, rest = rest[:2], rest[2:]
        return sign + prefix + "0" * (width - len(body)) + rest
    return " " * (width - len(body)) + body


def _pl_infnan(number, flags):
    text = "NaN" if number != number else "Inf" if number > 0 else "-Inf"
    if text == "Inf" and "+" in flags:
        text = "+Inf"
    return text


def _pl_format_one(conversion, flags, width, precision, value):
    if conversion == "s":
        body = _pl_s(value)
        if precision is not None:
            body = body[:precision]
        return _pl_pad(body, flags, width, None)
    if conversion == "c":
        return _pl_pad(_pl_chr(value), flags, width, None)
    number = _pl_n(value)
    if isinstance(number, float) and (number != number or abs(number) == _pl_math.inf):
        return _pl_pad(_pl_infnan(number, flags), flags.replace("0", ""), width, None)
    if conversion in "diuoxXbB":
        if isinstance(number, float):
            if conversion in "di":
                if -(2.0 ** 63) <= number < 2.0 ** 63:
                    number = _pl_math.trunc(number)
                else:  # Perl converts through an unsigned integer, clamped
                    number = min(_pl_math.trunc(number), _PL_UV_MAX) if number > 0 else _PL_IV_MIN
            else:
                number = _pl_math.trunc(number) if -(2.0 ** 63) <= number < 2.0 ** 64 else (_PL_UV_MAX if number > 0 else _PL_IV_MIN)
        if conversion in "di":
            if number > _PL_IV_MAX:
                number -= 2 ** 64
            sign = "-" if number < 0 else "+" if "+" in flags else " " if " " in flags else ""
            digits = str(abs(number))
        else:
            if number < 0:
                number += 2 ** 64
            sign = ""
            base = {"u": 10, "o": 8, "x": 16, "X": 16, "b": 2, "B": 2}[conversion]
            digits = _pl_base_digits(number, base, conversion == "X")
        if precision is not None:
            if precision == 0 and number == 0:
                digits = ""
            digits = digits.rjust(precision, "0")
            flags = flags.replace("0", "")
        if "#" in flags and number != 0:
            if conversion == "o" and not digits.startswith("0"):
                digits = "0" + digits
            elif conversion in "xXbB":
                digits = {"x": "0x", "X": "0X", "b": "0b", "B": "0B"}[conversion] + digits
        return _pl_pad(sign + digits, flags, width, True)
    real = float(number)
    spec = "%" + "".join(f for f in "-+ #" if f in flags) + ("." + str(precision) if precision is not None else "") + conversion
    body = spec % real
    return _pl_pad(body, flags, width, True)


def _pl_base_digits(number, base, upper):
    if number == 0:
        return "0"
    digits = []
    alphabet = "0123456789ABCDEF" if upper else "0123456789abcdef"
    while number:
        number, rest = divmod(number, base)
        digits.append(alphabet[rest])
    return "".join(reversed(digits))


# -- output ----------------------------------------------------------------------------------------------
def _pl_out_flush():
    try:
        _pl_sys.stdout.flush()
    except (AttributeError, ValueError):
        pass


def _pl_b(text):
    """A string of a Perl file read without use utf8: the bytes of its UTF-8, one character each (\"é\" has a length of 2)."""
    return text.encode("utf-8", "surrogateescape").decode("latin-1")


def _pl_write(stream, text):
    """Perl writes the bytes of its strings: a character above 255 makes the whole string UTF-8.
    A stream without bytes (a test that captures the output) receives these bytes, one character each."""
    buffer = getattr(stream, "buffer", None)
    if buffer is None:
        stream.write(text.encode("utf-8", "surrogatepass").decode("latin-1") if any(ord(c) > 255 for c in text) else text)
        return
    stream.flush()
    if any(ord(c) > 255 for c in text):
        buffer.write(text.encode("utf-8", "surrogatepass"))
    else:
        buffer.write(text.encode("latin-1"))
    buffer.flush()


def _pl_print(*items):
    _pl_write(_pl_sys.stdout, "".join(_pl_s(item) for item in items))
    return True


def _pl_say(*items):
    _pl_write(_pl_sys.stdout, "".join(_pl_s(item) for item in items) + "\n")
    return True


def _pl_printf(fmt, *args):
    _pl_write(_pl_sys.stdout, _pl_sprintf(fmt, *args))
    return True


def _pl_print_err(*items):
    _pl_out_flush()
    _pl_write(_pl_sys.stderr, "".join(_pl_s(item) for item in items))
    return True


def _pl_say_err(*items):
    _pl_out_flush()
    _pl_write(_pl_sys.stderr, "".join(_pl_s(item) for item in items) + "\n")
    return True


def _pl_printf_err(fmt, *args):
    _pl_out_flush()
    _pl_write(_pl_sys.stderr, _pl_sprintf(fmt, *args))
    return True


# -- arrays and lists ------------------------------------------------------------------------------------
def _pl_elem(items, index):
    """$a[i]: undef outside the array; a negative index counts from the end."""
    position = _pl_iv_trunc(index)
    if position < 0:
        position += len(items)
    if 0 <= position < len(items):
        return items[position]
    return None


def _pl_store(items, index, value, file, line):
    position = _pl_iv_trunc(index)
    if position < 0:
        if position + len(items) < 0:
            _pl_die([f"Modification of non-creatable array value attempted, subscript {position}"], file, line)
        position += len(items)
    if position >= len(items):
        items.extend([None] * (position + 1 - len(items)))
    items[position] = value
    return value


def _pl_push(items, *values):
    items.extend(values)
    return len(items)


def _pl_unshift(items, *values):
    items[0:0] = values
    return len(items)


def _pl_pop(items):
    return items.pop() if items else None


def _pl_shift(items):
    return items.pop(0) if items else None


def _pl_splice(items, *args):
    """splice ARRAY, OFFSET, LENGTH, LIST: the elements removed, in a list."""
    size = len(items)
    offset = _pl_iv_trunc(args[0]) if args else 0
    if offset < 0:
        offset += size
    offset = max(0, min(offset, size))
    if len(args) > 1:
        length = _pl_iv_trunc(args[1])
        end = size + length if length < 0 else offset + length
    else:
        end = size
    end = max(offset, min(end, size))
    removed = items[offset:end]
    items[offset:end] = list(args[2:])
    return removed


def _pl_assign_list(values, count, rest=False):
    """(a, b, @c) = LIST: missing values are undef, extra values are dropped (or go to the array)."""
    values = list(values)
    if len(values) < count:
        values.extend([None] * (count - len(values)))
    return values if rest else values[:count]


def _pl_last_of(values):
    """A list in scalar context (the comma operator): its last value."""
    values = list(values)
    return values[-1] if values else None


def _pl_range(low, high):
    """low..high in list context: integers, or Perl's "magic" strings ("a".."e", "01".."10")."""
    if _pl_range_is_numeric(low, high):
        first, last = _pl_n(low), _pl_n(high)
        for bound in (first, last):
            if isinstance(bound, float) and (bound != bound or not -(2.0 ** 63) <= bound < 2.0 ** 63):
                raise _PlDie("Range iterator outside integer range")
        return range(_pl_iv_trunc(first), _pl_iv_trunc(last) + 1)
    text = "" if low is None else _pl_s(low)
    limit = "" if high is None else _pl_s(high)
    out = []
    current = text
    while len(current) <= len(limit):
        out.append(current)
        if current == limit:
            break
        following = _pl_incr(current)
        if not isinstance(following, str):
            break
        current = following
    return out


def _pl_range_is_numeric(low, high):
    def number(value):
        return value is not None and not isinstance(value, str)

    if number(low) or number(high):
        return True
    if not ((low is None and high is not None) or ((low is None or _pl_looks_like_number(low)) and isinstance(low, str) and low[:1] != "0")):
        return False
    return high is None or _pl_looks_like_number(high)


def _pl_sort(items, compare=None):
    """sort LIST (as strings) or sort { … } LIST: Perl's sort is a stable merge sort, like Python's."""
    if compare is None:
        return sorted(items, key=_pl_s)

    def order(a, b):
        result = _pl_n(compare(a, b))
        if result != result:
            return 0
        return -1 if result < 0 else 1 if result > 0 else 0

    return sorted(items, key=_pl_functools.cmp_to_key(order))


def _pl_reverse(items):
    return list(items)[::-1]


def _pl_flatten(*parts):
    out = []
    for part in parts:
        out.extend(part)
    return out


# -- List::Util and POSIX -------------------------------------------------------------------------------
def _pl_sum(*items):
    if not items:
        return None
    total = 0
    for item in items:
        total = _pl_add(total, item)
    return total


def _pl_sum0(*items):
    return _pl_sum(*items) if items else 0


def _pl_product(*items):
    total = 1
    for item in items:
        total = _pl_mul(total, item)
    return total


def _pl_max(*items):
    best = None
    for index, item in enumerate(items):
        if index == 0 or _pl_n(item) > _pl_n(best):
            best = item
    return best


def _pl_min(*items):
    best = None
    for index, item in enumerate(items):
        if index == 0 or _pl_n(item) < _pl_n(best):
            best = item
    return best


def _pl_maxstr(*items):
    best = None
    for index, item in enumerate(items):
        if index == 0 or _pl_s(item) > _pl_s(best):
            best = item
    return best


def _pl_minstr(*items):
    best = None
    for index, item in enumerate(items):
        if index == 0 or _pl_s(item) < _pl_s(best):
            best = item
    return best


def _pl_uniq(*items):
    seen = set()
    out = []
    for item in items:
        key = None if item is None else _pl_s(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _pl_first(test, items):
    for item in items:
        if _pl_t(test(item)):
            return item
    return None


def _pl_reduce(function, items):
    items = list(items)
    if not items:
        return None
    total = items[0]
    for item in items[1:]:
        total = function(total, item)
    return total


def _pl_floor(value):
    return float(_pl_math.floor(_pl_nv(value))) if _pl_math.isfinite(_pl_nv(value)) else _pl_nv(value)


def _pl_ceil(value):
    return float(_pl_math.ceil(_pl_nv(value))) if _pl_math.isfinite(_pl_nv(value)) else _pl_nv(value)


def _pl_fmod(a, b):
    try:
        return _pl_math.fmod(_pl_nv(a), _pl_nv(b))
    except ValueError:
        return _pl_math.nan


# -- regular expressions -----------------------------------------------------------------------------------
class _PlCaptures(list):
    """$1, $2…: the groups of the last successful match of a block (a failed match keeps them)."""


def _pl_caps(outer=None):
    return _PlCaptures(outer if outer is not None else [])


def _pl_group(captures, number):
    return captures[number] if number < len(captures) else None


def _pl_match(pattern, value, captures):
    found = pattern.search(_pl_s(value))
    if found is None:
        return False
    captures[:] = [found.group(0), *found.groups()]
    return True


def _pl_match_list(pattern, value, captures):
    """A match in list context: its groups (or (1) without groups), the empty list when it fails."""
    found = pattern.search(_pl_s(value))
    if found is None:
        return []
    captures[:] = [found.group(0), *found.groups()]
    return list(found.groups()) if pattern.groups else [1]


def _pl_match_all(pattern, value, captures):
    """m//g in list context: every match (or the groups of every match)."""
    text = _pl_s(value)
    out = []
    last = None
    for found in pattern.finditer(text):
        last = found
        out.extend(found.groups() if pattern.groups else [found.group(0)])
    if last is not None:
        captures[:] = [last.group(0), *last.groups()]
    return out


def _pl_subst(pattern, value, replacement, every, captures):
    """s/// on a value: (the new string, the number of replacements or false)."""
    text = _pl_s(value)
    count = 0
    pieces = []
    position = 0
    last = None
    for found in pattern.finditer(text):
        pieces.append(text[position:found.start()])
        groups = [found.group(0), *found.groups()]
        pieces.append(_pl_s(replacement(groups)))
        position = found.end()
        count += 1
        last = groups
        if not every:
            break
    if not count:
        return value, False
    pieces.append(text[position:])
    captures[:] = last
    return "".join(pieces), count


def _pl_grep_match(pattern, items, negate):
    """grep { /motif/ } LIST (or grep { !/motif/ }): the elements the pattern finds (or does not find)."""
    return [item for item in items if (pattern.search(_pl_s(item)) is None) == negate]


def _pl_split(pattern, value, limit=0):
    """split /PATTERN/, EXPR, LIMIT: Perl's rules (no empty leading field for an empty match, trailing empty fields removed)."""
    text = _pl_s(value)
    limit = _pl_iv_trunc(limit)
    if pattern is None:  # split ' ': awk's split on whitespace
        text = text.lstrip(" \t\n\r\f\v")
        pattern = _pl_re.compile(r"\s+", _pl_re.ASCII)
    out = []
    start = 0
    remaining = limit
    end = len(text)
    while start < end:
        if limit > 0:
            remaining -= 1
            if remaining <= 0:
                break
        found = pattern.search(text, start)
        if found is not None and found.end() == start:  # the match must take a character after start: try further on
            found = pattern.search(text, start + 1)
        if found is None:
            break
        out.append(text[start:found.start()])
        out.extend(found.groups())
        start = found.end()
    if start < end or (out and limit != 0):
        out.append(text[start:])
    if limit == 0:
        while out and (out[-1] is None or out[-1] == ""):
            out.pop()
    return out
