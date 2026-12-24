"""PHP 8.4 semantics in Python, for code translated from PHP (languages/php).

A translated module copies the definitions it needs from this file (languages/python/from_php.py), so
that the Python program behaves like the PHP one: PHP's values (null, bool, int, float, string, array),
its conversions between them (numeric strings, "12abc", the text of a float with 14 digits), its
arithmetic (integers of 64 bits that become floats when they overflow, / that gives an int or a float,
% and intdiv), its loose and strict comparisons, its ordered arrays with integer and string keys, its
built-in functions and its exceptions. A PHP value is a Python value: null is None, a bool bool, an
integer int, a float float, a string str whose characters are the bytes of the PHP string (one
character each, "é" has a length of 2), an array a _PhpArray (a dict that remembers its next index).
"""
# ruff: noqa: N801, N802, N818, E501, PLR0911, PLR0912, PLR0915, C901

import functools as _php_functools
import math as _php_math
import re as _php_re
import sys as _php_sys

_PHP_INT_MAX = 2 ** 63 - 1
_PHP_INT_MIN = -(2 ** 63)
_PHP_SPACES = " \t\n\r\v\f"
_PHP_INTEGER_KEY = _php_re.compile(r"(?:0|-?[1-9][0-9]*)\Z")


# -- exceptions ------------------------------------------------------------------------------------------
def _php_error_classes():
    """The exceptions of PHP, one set for the whole program: every translated module uses the same classes.

    Without it, the exception thrown by a module would not be caught by the catch (except) of another."""
    shared = _php_sys.modules.setdefault("_php_errors", type(_php_sys)("_php_errors"))
    if not hasattr(shared, "classes"):

        class Throwable(Exception):
            def __init__(self, message="", code=0, previous=None):
                if not isinstance(message, str):
                    message = _php_param_string(message, f"{type(self).__name__}::__construct()", 1, "message")
                super().__init__(message)
                self.message, self.code, self.previous = message, code, previous

            def __str__(self):
                return self.message

            def getMessage(self):
                return self.message

            def getCode(self):
                return self.code

            def getPrevious(self):
                return self.previous

        classes = {"Throwable": Throwable}
        hierarchy = (
            ("Exception", "Throwable"), ("Error", "Throwable"), ("ErrorException", "Exception"),
            ("RuntimeException", "Exception"), ("LogicException", "Exception"), ("JsonException", "Exception"),
            ("OutOfBoundsException", "RuntimeException"), ("OverflowException", "RuntimeException"),
            ("RangeException", "RuntimeException"), ("UnderflowException", "RuntimeException"),
            ("UnexpectedValueException", "RuntimeException"), ("BadFunctionCallException", "LogicException"),
            ("BadMethodCallException", "BadFunctionCallException"), ("DomainException", "LogicException"),
            ("InvalidArgumentException", "LogicException"), ("LengthException", "LogicException"),
            ("OutOfRangeException", "LogicException"), ("TypeError", "Error"), ("ValueError", "Error"),
            ("ArithmeticError", "Error"), ("DivisionByZeroError", "ArithmeticError"), ("ArgumentCountError", "TypeError"),
            ("UnhandledMatchError", "Error"), ("AssertionError", "Error"),
        )
        for name, parent in hierarchy:
            cls = type(name, (classes[parent],), {})
            cls.__module__ = "builtins"
            classes[name] = cls
        Throwable.__module__ = "builtins"
        shared.classes = classes
    return shared.classes


_PHP_ERRORS = _php_error_classes()
Throwable = _PHP_ERRORS["Throwable"]
PhpException = _PHP_ERRORS["Exception"]
PhpError = _PHP_ERRORS["Error"]
PhpTypeError = _PHP_ERRORS["TypeError"]
PhpValueError = _PHP_ERRORS["ValueError"]
PhpArithmeticError = _PHP_ERRORS["ArithmeticError"]
DivisionByZeroError = _PHP_ERRORS["DivisionByZeroError"]
ArgumentCountError = _PHP_ERRORS["ArgumentCountError"]
UnhandledMatchError = _PHP_ERRORS["UnhandledMatchError"]
ErrorException = _PHP_ERRORS["ErrorException"]
RuntimeException = _PHP_ERRORS["RuntimeException"]
LogicException = _PHP_ERRORS["LogicException"]
JsonException = _PHP_ERRORS["JsonException"]
OutOfBoundsException = _PHP_ERRORS["OutOfBoundsException"]
OverflowException = _PHP_ERRORS["OverflowException"]
RangeException = _PHP_ERRORS["RangeException"]
UnderflowException = _PHP_ERRORS["UnderflowException"]
UnexpectedValueException = _PHP_ERRORS["UnexpectedValueException"]
BadFunctionCallException = _PHP_ERRORS["BadFunctionCallException"]
BadMethodCallException = _PHP_ERRORS["BadMethodCallException"]
DomainException = _PHP_ERRORS["DomainException"]
InvalidArgumentException = _PHP_ERRORS["InvalidArgumentException"]
LengthException = _PHP_ERRORS["LengthException"]
OutOfRangeException = _PHP_ERRORS["OutOfRangeException"]
PhpAssertionError = _PHP_ERRORS["AssertionError"]


def _php_source_file(module_file, name):
    """The PHP file a module was translated from, as PHP names it in « called in … »: next to the module."""
    import os as _php_os

    return _php_os.path.join(_php_os.path.dirname(_php_os.path.realpath(module_file)), name)


def _php_uncaught(kind, value, traceback):
    """An exception nobody caught ends the program as PHP's does: « PHP Fatal error: Uncaught … », exit status 255."""
    if isinstance(value, Throwable):
        try:
            _php_sys.stdout.flush()
        except (AttributeError, ValueError):
            pass
        text = f"PHP Fatal error:  Uncaught {type(value).__name__}: {value.message}"
        _php_sys.stderr.write(text.encode("latin-1", "replace").decode("utf-8", "replace") + "\n")
        _php_sys.stderr.flush()
        import os as _php_os

        _php_os._exit(255)
    _php_sys.__excepthook__(kind, value, traceback)


def _php_exit(status=None):
    """exit(): an integer is the exit status; a string is printed, and the status is 0."""
    if isinstance(status, str):
        _php_echo(status)
        status = 0
    try:
        _php_sys.stdout.flush()
    except (AttributeError, ValueError):
        pass
    raise SystemExit(0 if status is None else status & 0xFF if isinstance(status, int) and not isinstance(status, bool) else 0)


# -- types and conversions -------------------------------------------------------------------------------
def _php_type(value):
    """The name PHP gives the type of a value in its messages (int, float, string, bool, null, array)."""
    if value is None:
        return "null"
    kind = type(value)
    if kind is bool:
        return "bool"
    if kind is int:
        return "int"
    if kind is float:
        return "float"
    if kind is str:
        return "string"
    if kind is _PhpArray:
        return "array"
    if isinstance(value, Throwable):
        return type(value).__name__
    return "Closure"


def _php_digits(value, ndigit):
    """The significant digits of a positive finite float and the place of its decimal point (value = 0.DIGITS × 10^decpt):
    ndigit digits rounded (zend_dtoa mode 2), or the shortest that reads back the same float (mode 0) when ndigit is 17."""
    if ndigit == 17:
        text = repr(value)
        mantissa, _, exponent = text.partition("e")
        whole, _, fraction = mantissa.partition(".")
        digits = (whole + fraction).lstrip("0")
        decpt = len(whole) + (int(exponent) if exponent else 0)
        if whole == "0":
            decpt = -(len(fraction) - len(fraction.lstrip("0"))) + (int(exponent) if exponent else 0)
    else:
        text = "%.*e" % (ndigit - 1, value)
        mantissa, _, exponent = text.partition("e")
        digits = mantissa.replace(".", "")
        decpt = int(exponent) + 1
    digits = digits.rstrip("0") or "0"
    return digits, decpt


def _php_gcvt(value, ndigit):
    """zend_gcvt: the text of a float with ndigit significant digits, in exponent form (1.0E+25) beyond them."""
    if value != value:
        return "NAN"
    if value in (_php_math.inf, -_php_math.inf):
        return "INF" if value > 0 else "-INF"
    if value == 0:
        return "-0" if _php_math.copysign(1.0, value) < 0 else "0"
    sign = "-" if value < 0 else ""
    digits, decpt = _php_digits(abs(value), ndigit)
    if (decpt < -3) if decpt < 0 else (decpt > ndigit):
        exponent = decpt - 1
        return f"{sign}{digits[0]}.{digits[1:] or '0'}E{'-' if exponent < 0 else '+'}{abs(exponent)}"
    if decpt <= 0:
        return f"{sign}0.{'0' * -decpt}{digits}"
    whole = digits[:decpt].ljust(decpt, "0")
    fraction = digits[decpt:]
    return f"{sign}{whole}.{fraction}" if fraction else f"{sign}{whole}"


def _php_fmt(value):
    """A float as echo writes it (precision = 14)."""
    return _php_gcvt(value, 14)


def _php_repr(value):
    """A float as var_dump and var_export write it (serialize_precision = -1: the shortest exact text)."""
    return _php_gcvt(value, 17)


def _php_s(value):
    """A value as a string, as PHP converts it (echo, ., interpolation)."""
    kind = type(value)
    if kind is str:
        return value
    if value is None or value is False:
        return ""
    if value is True:
        return "1"
    if kind is int:
        return str(value)
    if kind is float:
        return _php_fmt(value)
    if kind is _PhpArray:
        _php_warn("Array to string conversion")
        return "Array"
    if isinstance(value, Throwable):
        raise PhpError(f"Object of class {type(value).__name__} could not be converted to string")
    raise PhpError("Object of class Closure could not be converted to string")


def _php_warn(message):
    """A warning of PHP: written on the error output, as php-cli does with display_errors=Off and log_errors=On."""
    try:
        _php_sys.stdout.flush()
    except (AttributeError, ValueError):
        pass


def _php_value_name(value):
    """The value as PHP names it in a TypeError (« true given »): its type, or true and false for a boolean."""
    if type(value) is bool:
        return "true" if value else "false"
    return _php_type(value)


def _php_numeric(text, whole=True):
    """The number a string holds: an int, a float, or None when it is not numeric.

    whole: the whole string must be numeric (spaces around allowed); otherwise its numeric prefix is read
    ("12abc" gives 12), and the second value says whether something followed the number."""
    length = len(text)
    i = 0
    while i < length and text[i] in _PHP_SPACES:
        i += 1
    start = i
    if i < length and text[i] in "+-":
        i += 1
    digits_start = i
    while i < length and "0" <= text[i] <= "9":
        i += 1
    integral = i > digits_start
    is_float = False
    if i < length and text[i] == ".":
        j = i + 1
        while j < length and "0" <= text[j] <= "9":
            j += 1
        if j > i + 1 or integral:
            is_float = True
            integral = True
            i = j
    if not integral:
        return (None, True) if not whole else None
    if i < length and text[i] in "eE":
        j = i + 1
        if j < length and text[j] in "+-":
            j += 1
        if j < length and "0" <= text[j] <= "9":
            while j < length and "0" <= text[j] <= "9":
                j += 1
            is_float = True
            i = j
    end = i
    while i < length and text[i] in _PHP_SPACES:
        i += 1
    rest = i < length
    if whole and rest:
        return None
    number_text = text[start:end]
    if is_float:
        number = float(number_text)
    else:
        number = int(number_text)
        if not _PHP_INT_MIN <= number <= _PHP_INT_MAX:
            number = float(number_text)
    return number if whole else (number, rest)


def _php_operand(value, op, left, right):
    """An operand of + - * / % **: a number, or the TypeError of PHP (« Unsupported operand types: string + int »)."""
    kind = type(value)
    if kind is int or kind is float:
        return value
    if kind is bool:
        return int(value)
    if value is None:
        return 0
    if kind is str:
        number, _rest = _php_numeric(value, whole=False)
        if number is not None:
            return number  # "12abc": 12, with the warning « A non-numeric value encountered »
    raise PhpTypeError(f"Unsupported operand types: {_php_type(left)} {op} {_php_type(right)}")


def _php_dval_to_lval(value):
    """A float as an integer, as PHP converts it: truncated; NAN and INF give 0; beyond 64 bits, modulo 2**64."""
    if value != value or value in (_php_math.inf, -_php_math.inf):
        return 0
    if -9.223372036854775808e18 <= value < 9.223372036854775808e18:
        return int(value)
    modulus = _php_math.fmod(value, 18446744073709551616.0)
    number = int(modulus)
    if number < 0:
        number += 2 ** 64
    if number > _PHP_INT_MAX:
        number -= 2 ** 64
    return number


def _php_int(value):
    """(int) and intval(): a string reads its numeric prefix ("12abc" gives 12, "1e3" gives 1000), saturated to 64 bits."""
    kind = type(value)
    if kind is int:
        return value
    if kind is bool:
        return int(value)
    if value is None:
        return 0
    if kind is float:
        return _php_dval_to_lval(value)
    if kind is str:
        number, _rest = _php_numeric(value, whole=False)
        if number is None:
            return 0
        if type(number) is float:
            if number != number:
                return 0
            if number >= 9.223372036854775807e18:
                return _PHP_INT_MAX
            if number <= -9.223372036854775808e18:
                return _PHP_INT_MIN
            return int(number)
        return number
    if kind is _PhpArray:
        return 1 if value else 0
    raise PhpTypeError(f"Unsupported operand types: {_php_type(value)} to int")


def _php_float(value):
    """(float) and floatval()."""
    kind = type(value)
    if kind is float:
        return value
    if kind is int or kind is bool:
        return float(value)
    if value is None:
        return 0.0
    if kind is str:
        number, _rest = _php_numeric(value, whole=False)
        if number == 0 and type(number) is int and value.lstrip(_PHP_SPACES)[:1] == "-":
            return -0.0  # (float)"-0" is -0.0: PHP reads the string as a double (strtod)
        return 0.0 if number is None else float(number)
    if kind is _PhpArray:
        return 1.0 if value else 0.0
    return 1.0


def _php_t(value):
    """PHP's truth: null, false, 0, 0.0, "", "0" and the empty array are false."""
    if type(value) is str:
        return value != "" and value != "0"
    if type(value) is float:
        return value != 0.0
    return bool(value)


def _php_cast_string(value):
    """(string) and strval()."""
    return _php_s(value)


def _php_cast_array(value):
    """(array): an array stays itself (a copy); null gives []; another value gives [value]."""
    if type(value) is _PhpArray:
        return value.copy()
    if value is None:
        return _PhpArray()
    return _PhpArray([value])


# -- arithmetic ------------------------------------------------------------------------------------------
def _php_int_result(number):
    """An integer result of an operation on two ints: a float when it leaves 64 bits."""
    if _PHP_INT_MIN <= number <= _PHP_INT_MAX:
        return number
    return float(number)


def _php_add(a, b):
    if type(a) is int and type(b) is int:
        return _php_int_result(a + b)
    if type(a) is _PhpArray and type(b) is _PhpArray:
        result = a.copy()
        for key, value in b.items():
            if key not in result:
                result[key] = _php_cp(value)
        return result
    x, y = _php_operand(a, "+", a, b), _php_operand(b, "+", a, b)
    if type(x) is int and type(y) is int:
        return _php_int_result(x + y)
    return float(x) + float(y)


def _php_sub(a, b):
    if type(a) is int and type(b) is int:
        return _php_int_result(a - b)
    x, y = _php_operand(a, "-", a, b), _php_operand(b, "-", a, b)
    if type(x) is int and type(y) is int:
        return _php_int_result(x - y)
    return float(x) - float(y)


def _php_mul(a, b):
    if type(a) is int and type(b) is int:
        return _php_int_result(a * b)
    x, y = _php_operand(a, "*", a, b), _php_operand(b, "*", a, b)
    if type(x) is int and type(y) is int:
        product = x * y
        return product if _PHP_INT_MIN <= product <= _PHP_INT_MAX else float(x) * float(y)
    return float(x) * float(y)


def _php_div(a, b):
    """/: an int when the division of two ints is exact, a float otherwise; DivisionByZeroError for 0."""
    x, y = _php_operand(a, "/", a, b), _php_operand(b, "/", a, b)
    if y == 0:
        raise DivisionByZeroError("Division by zero")
    if type(x) is int and type(y) is int:
        if x % y == 0 and not (x == _PHP_INT_MIN and y == -1):
            return x // y
        return float(x) / float(y)
    return float(x) / float(y)


def _php_mod(a, b):
    """%: the operands as integers; the result has the sign of the left operand."""
    x, y = _php_operand(a, "%", a, b), _php_operand(b, "%", a, b)
    x = x if type(x) is int else _php_dval_to_lval(x)
    y = y if type(y) is int else _php_dval_to_lval(y)
    if y == 0:
        raise DivisionByZeroError("Modulo by zero")
    remainder = abs(x) % abs(y)
    return -remainder if x < 0 else remainder


def _php_intdiv(a, b):
    x, y = _php_param_int(a, "intdiv()", 1, "num1"), _php_param_int(b, "intdiv()", 2, "num2")
    if y == 0:
        raise DivisionByZeroError("Division by zero")
    if x == _PHP_INT_MIN and y == -1:
        raise PhpArithmeticError("Division of PHP_INT_MIN by -1 is not an integer")
    quotient = abs(x) // abs(y)
    return -quotient if (x < 0) != (y < 0) else quotient


def _php_cpow(x, y):
    """pow() of C: an overflow gives INF, a negative number to a fractional power NAN, 0 to a negative power INF."""
    try:
        return _php_math.pow(x, y)
    except OverflowError:
        negative = x < 0 and y == int(y) and int(y) % 2 == 1
        return -_php_math.inf if negative else _php_math.inf
    except ValueError:
        if x == 0:
            negative = _php_math.copysign(1.0, x) < 0 and y == int(y) and int(y) % 2 == 1
            return -_php_math.inf if negative else _php_math.inf
        return _php_math.nan


def _php_mul_long(a, b):
    product = a * b
    if _PHP_INT_MIN <= product <= _PHP_INT_MAX:
        return product, None
    return None, float(a) * float(b)


def _php_pow(a, b):
    """**: exact for ints as long as the result fits in 64 bits, then the float PHP computes."""
    x, y = _php_operand(a, "**", a, b), _php_operand(b, "**", a, b)
    if type(x) is int and type(y) is int:
        if y < 0:
            return _php_cpow(float(x), float(y))
        if y == 0:
            return 1
        if x == 0:
            return 0
        result, base, exponent = 1, x, y
        while exponent >= 1:
            if exponent % 2:
                exponent -= 1
                product, overflow = _php_mul_long(result, base)
                if product is None:
                    return overflow * _php_cpow(float(base), float(exponent))
                result = product
            else:
                exponent //= 2
                product, overflow = _php_mul_long(base, base)
                if product is None:
                    return float(result) * _php_cpow(overflow, float(exponent))
                base = product
        return result
    return _php_cpow(float(x), float(y))


def _php_neg(value):
    if type(value) is int:
        return _php_int_result(-value)
    if type(value) is float:
        return -value
    return _php_mul(value, -1)


def _php_plus(value):
    """Unary +: the value as a number."""
    if type(value) is int or type(value) is float:
        return value
    return _php_mul(value, 1)


def _php_cat(*parts):
    return "".join(p if type(p) is str else _php_s(p) for p in parts)


def _php_alnum_increment(text):
    """"a"++ is "b", "Az"++ is "Ba", "zz"++ is "aaa": the increment of a string of letters and digits."""
    chars = list(text)
    index = len(chars) - 1
    while index >= 0:
        char = chars[index]
        if char == "z":
            chars[index] = "a"
        elif char == "Z":
            chars[index] = "A"
        elif char == "9":
            chars[index] = "0"
        elif char.isascii() and char.isalnum():
            chars[index] = chr(ord(char) + 1)
            return "".join(chars)
        else:
            return "".join(chars)
        index -= 1
    first = text[0]
    prefix = "1" if first == "9" else "a" if first == "z" else "A" if first == "Z" else ""
    return prefix + "".join(chars)


def _php_inc(value):
    """++: null becomes 1, a numeric string its number + 1, another string its alphanumeric successor."""
    kind = type(value)
    if kind is int:
        return _php_int_result(value + 1)
    if kind is float:
        return value + 1.0
    if value is None:
        return 1
    if kind is bool:
        return value
    if kind is str:
        if value == "":
            return "1"
        number = _php_numeric(value)
        if number is not None:
            return _php_inc(number)
        return _php_alnum_increment(value)
    raise PhpTypeError(f"Cannot increment {_php_type(value)}")


def _php_dec(value):
    """--: null stays null; a numeric string its number - 1; another string does not change ("" gives -1)."""
    kind = type(value)
    if kind is int:
        return _php_int_result(value - 1)
    if kind is float:
        return value - 1.0
    if value is None or kind is bool:
        return value
    if kind is str:
        if value == "":
            return -1
        number = _php_numeric(value)
        if number is not None:
            return _php_dec(number)
        return value
    raise PhpTypeError(f"Cannot decrement {_php_type(value)}")


# -- comparison ------------------------------------------------------------------------------------------
def _php_compare(a, b):
    """<=> of PHP 8: -1, 0 or 1; arrays that cannot be compared give 1."""
    ta, tb = type(a), type(b)
    if (ta is int or ta is float) and (tb is int or tb is float):
        return 0 if a == b else -1 if a < b else 1  # NAN: 1, as ZEND_THREEWAY_COMPARE
    if ta is str and tb is str:
        if a == b:
            return 0
        x, y = _php_numeric(a), _php_numeric(b)
        if x is not None and y is not None:
            return 0 if x == y else -1 if x < y else 1
        return (a > b) - (a < b)
    if ta is bool or tb is bool or a is None or b is None:
        if a is None and tb is str:
            return ("" > b) - ("" < b)
        if b is None and ta is str:
            return (a > "") - (a < "")
        x, y = _php_t(a), _php_t(b)
        return (x > y) - (x < y)
    if (ta is float and a != a) or (tb is float and b != b):
        if ta is not _PhpArray and tb is not _PhpArray:
            return 1  # NAN compared with a string: 1 in both directions
    if ta is str and (tb is int or tb is float):
        number = _php_numeric(a)
        if number is not None:
            return 0 if number == b else -1 if number < b else 1
        text = _php_s(b)
        return (a > text) - (a < text)
    if tb is str and (ta is int or ta is float):
        return -_php_compare(b, a)
    if ta is _PhpArray and tb is _PhpArray:
        if len(a) != len(b):
            return (len(a) > len(b)) - (len(a) < len(b))
        for key, value in a.items():
            if key not in b:
                return 1
            result = _php_compare(value, b[key])
            if result:
                return result
        return 0
    if ta is _PhpArray:
        return 1
    if tb is _PhpArray:
        return -1
    if a is b:
        return 0
    return 1


def _php_eq(a, b):
    """== of PHP 8."""
    ta, tb = type(a), type(b)
    if ta is tb and ta is not str and ta is not _PhpArray and ta is not float:
        return a == b
    if ta is _PhpArray and tb is _PhpArray:
        return len(a) == len(b) and all(k in b and _php_eq(v, b[k]) for k, v in a.items())
    if ta is _PhpArray or tb is _PhpArray:
        if ta is bool or tb is bool or a is None or b is None:
            return _php_t(a) == _php_t(b)
        return False
    return _php_compare(a, b) == 0


def _php_ne(a, b):
    return not _php_eq(a, b)


def _php_same(a, b):
    """=== of PHP: same type and same value; two arrays have the same pairs in the same order."""
    ta = type(a)
    if ta is not type(b):
        return False
    if ta is _PhpArray:
        if len(a) != len(b):
            return False
        return all(k1 == k2 and type(k1) is type(k2) and _php_same(v1, v2) for (k1, v1), (k2, v2) in zip(a.items(), b.items()))
    if ta is float or ta is int or ta is str or ta is bool or a is None:
        return a == b
    return a is b


def _php_lt(a, b):
    if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
        return a < b
    return _php_compare(a, b) < 0


def _php_le(a, b):
    if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
        return a <= b
    return _php_compare(a, b) <= 0


def _php_gt(a, b):
    if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
        return a > b
    if type(a) is _PhpArray and type(b) is _PhpArray and len(a) == len(b):
        return _php_compare(b, a) < 0 if all(k in a for k in b) else False
    return _php_compare(b, a) < 0


def _php_ge(a, b):
    if (type(a) is int or type(a) is float) and (type(b) is int or type(b) is float):
        return a >= b
    if type(a) is _PhpArray and type(b) is _PhpArray and len(a) == len(b):
        return _php_compare(b, a) <= 0 if all(k in a for k in b) else False
    return _php_compare(b, a) <= 0


def _php_spaceship(a, b):
    return _php_compare(a, b)


# -- arrays ----------------------------------------------------------------------------------------------
def _php_array_class():
    """The class of PHP arrays, one for the whole program, as the exceptions: an array made by a module is an array for
    every other (type(value) is _PhpArray)."""
    shared = _php_sys.modules.setdefault("_php_errors", type(_php_sys)("_php_errors"))
    if not hasattr(shared, "array"):

        class _PhpArray(dict):
            """A PHP array: ordered pairs of integer or string keys, and the next integer key ($a[] = …)."""

            __slots__ = ("next",)

            def __init__(self, items=()):
                super().__init__()
                self.next = 0
                if isinstance(items, dict):
                    for key, value in items.items():
                        self[key] = value
                else:
                    for value in items:
                        self.append(value)

            def __missing__(self, key):
                return None  # PHP: the warning « Undefined array key », and null

            def __setitem__(self, key, value):
                dict.__setitem__(self, key, value)
                if type(key) is int and key >= self.next:
                    self.next = key + 1 if key < _PHP_INT_MAX else _PHP_INT_MAX + 1

            def append(self, value):
                if self.next > _PHP_INT_MAX:
                    raise PhpError("Cannot add element to the array as the next element is already occupied")
                dict.__setitem__(self, self.next, value)
                self.next += 1

            def copy(self):
                """A copy, as PHP copies an array that is assigned: the arrays it holds are copied too."""
                result = _PhpArray()
                for key, value in self.items():
                    dict.__setitem__(result, key, value.copy() if type(value) is _PhpArray else value)
                result.next = self.next
                return result

            def __repr__(self):
                return f"_PhpArray({dict(self)!r})"

            __hash__ = None  # type: ignore[assignment]

        _PhpArray.__module__ = "builtins"
        shared.array = _PhpArray
    return shared.array


_PhpArray = _php_array_class()


def _php_cp(value):
    """The value an assignment stores: an array is copied (PHP arrays are values), the others are themselves."""
    return value.copy() if type(value) is _PhpArray else value


def _php_key(key):
    """An array key as PHP normalizes it: "5" is 5, true is 1, 2.7 is 2, null is ""."""
    kind = type(key)
    if kind is int:
        return key
    if kind is str:
        if _PHP_INTEGER_KEY.match(key):
            number = int(key)
            if _PHP_INT_MIN <= number <= _PHP_INT_MAX:
                return number
        return key
    if kind is bool:
        return int(key)
    if key is None:
        return ""
    if kind is float:
        if key != key or key in (_php_math.inf, -_php_math.inf):
            return 0
        return _php_dval_to_lval(key)
    raise PhpTypeError(f"Cannot access offset of type {_php_type(key)} on array")


def _php_get(container, key):
    """$a[k]: an array's value (null when absent), a string's byte, null for null or a number."""
    kind = type(container)
    if kind is _PhpArray:
        return container.get(_php_key(key))
    if kind is str:
        return _php_str_offset(container, key)
    if container is None or kind in (int, float, bool):
        return None  # PHP: the warning « Trying to access array offset on null »
    raise PhpError(f"Cannot use object of type {_php_type(container)} as array")


def _php_str_offset(text, key):
    if type(key) is str:
        number = _php_numeric(key)
        if type(number) is not int or key != key.strip(_PHP_SPACES):
            raise PhpTypeError(f"Cannot access offset of type {_php_type(key)} on string")
        key = number
    elif type(key) is float:
        key = _php_dval_to_lval(key)
    elif type(key) is bool:
        key = int(key)
    elif key is None:
        key = 0
    elif type(key) is not int:
        raise PhpTypeError(f"Cannot access offset of type {_php_type(key)} on string")
    if -len(text) <= key < len(text):
        return text[key]
    return ""  # PHP: the warning « Uninitialized string offset »


def _php_set(container, key, value):
    """$a[k] = v on a value whose type is not known: returns the container (null becomes an array)."""
    kind = type(container)
    if kind is _PhpArray:
        if key is None:
            container.append(value)
        else:
            container[_php_key(key)] = value
        return container
    if container is None or container is False:
        array = _PhpArray()
        return _php_set(array, key, value)
    if kind is str:
        if container == "":
            return _php_set(_PhpArray(), key, value)
        raise PhpError("Cannot use assign-op operators with string offsets" if key is None else "String offset assignment is not supported")
    raise PhpError("Cannot use a scalar value as an array")


def _php_push(container, value):
    """$a[] = v."""
    return _php_set(container, None, value)


def _php_dim(container, key):
    """The array at $a[k], for a write deeper in it ($a[k][j] = v): created when absent or null."""
    if type(container) is not _PhpArray:
        raise PhpError("Cannot use a scalar value as an array")
    key = _php_key(key) if key is not None else None
    if key is None:
        inner = _PhpArray()
        container.append(inner)
        return inner
    inner = container.get(key)
    if inner is None:
        inner = _PhpArray()
        container[key] = inner
    elif type(inner) is not _PhpArray:
        raise PhpError("Cannot use a scalar value as an array")
    return inner


def _php_vivify(value):
    """The array of a variable before $a[k] = v: null (or an undefined variable) becomes a new array."""
    kind = type(value)
    if kind is _PhpArray:
        return value
    if value is None or value is False:
        return _PhpArray()  # PHP 8.4: false still becomes an array (deprecated)
    if kind is str:
        if value == "":
            raise PhpError("[] operator not supported for strings")
        raise PhpError("String offset assignment is not supported by the translation")
    raise PhpError("Cannot use a scalar value as an array")


def _php_coalesce(value, otherwise):
    """$a ?? $b where $a is a call: the call is made once, $b only when it gives null."""
    return otherwise() if value is None else value


def _php_elvis(value, otherwise):
    """$a ?: $b where $a is a call."""
    return value if _php_t(value) else otherwise()


def _php_spread(value):
    """...$a in a call or an array: the values of an array."""
    if type(value) is not _PhpArray:
        raise PhpError("Only arrays and Traversables can be unpacked")
    if any(type(key) is str for key in value):
        raise PhpError("Unpacking an array with string keys into a call is not supported by the translation")
    return list(value.values())


def _php_array_from(*entries):
    """An array literal with keys or ...: (key, value) pairs, (None, value) for the next index, (array,) for ...$array."""
    result = _PhpArray()
    for entry in entries:
        if len(entry) == 1:
            spread = entry[0]
            if type(spread) is not _PhpArray:
                raise PhpError("Only arrays and Traversables can be unpacked")
            for key, value in spread.items():
                if type(key) is str:
                    result[key] = _php_cp(value)
                else:
                    result.append(_php_cp(value))
        elif entry[0] is None:
            result.append(entry[1])
        else:
            result[entry[0]] = entry[1]
    return result


def _php_throw(value):
    """throw as an expression ($x ?? throw new E()): raises the exception."""
    if not isinstance(value, Throwable):
        raise PhpError("Can only throw objects")
    raise value


def _php_unset(container, key):
    if type(container) is _PhpArray:
        container.pop(_php_key(key), None)
    elif type(container) is str:
        raise PhpError("Cannot unset string offsets")


def _php_isset(container, key):
    """isset($a[k]): the key exists and its value is not null."""
    kind = type(container)
    if kind is _PhpArray:
        try:
            return container.get(_php_key(key)) is not None
        except PhpTypeError:
            return False
    if kind is str:
        try:
            return _php_str_offset(container, key) != "" if type(key) is int or type(key) is str and _php_numeric(key) is not None else False
        except PhpTypeError:
            return False
    return False


def _php_iter(value):
    """What foreach goes through: an array; another value is skipped (PHP warns)."""
    if type(value) is _PhpArray:
        return value
    return _PhpArray()


def _php_unpack(value, count):
    """[$a, $b] = $x: the values of keys 0, 1… (null when absent)."""
    if type(value) is _PhpArray:
        return [_php_cp(value.get(index)) for index in range(count)]
    return [None] * count


def _php_count(value):
    if type(value) is _PhpArray:
        return len(value)
    raise PhpTypeError(f"count(): Argument #1 ($value) must be of type Countable|array, {_php_value_name(value)} given")


# -- parameters ------------------------------------------------------------------------------------------
def _php_param_string(value, function, position, name):
    """A string parameter of a built-in function in non-strict mode: a scalar is converted, an array refused."""
    kind = type(value)
    if kind is str:
        return value
    if value is None:
        return ""  # PHP: deprecated « Passing null to parameter »
    if kind in (int, float, bool):
        return _php_s(value)
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type string, {_php_value_name(value)} given")


def _php_param_int(value, function, position, name):
    kind = type(value)
    if kind is int:
        return value
    if kind is bool:
        return int(value)
    if value is None:
        return 0
    if kind is float:
        if value == int(value) if value == value and value not in (_php_math.inf, -_php_math.inf) else False:
            if -9.223372036854775808e18 <= value < 9.223372036854775808e18:
                return int(value)
        if value != value or value in (_php_math.inf, -_php_math.inf) or not -9.223372036854775808e18 <= value < 9.223372036854775808e18:
            raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type int, float given")
        return int(value)  # PHP: deprecated « Implicit conversion from float … loses precision »
    if kind is str:
        number = _php_numeric(value)
        if number is None:
            raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type int, string given")
        return _php_param_int(number, function, position, name)
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type int, {_php_value_name(value)} given")


def _php_param_float(value, function, position, name):
    kind = type(value)
    if kind is float:
        return value
    if kind is int or kind is bool:
        return float(value)
    if value is None:
        return 0.0
    if kind is str:
        number = _php_numeric(value)
        if number is None:
            raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type float, string given")
        return float(number)
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type float, {_php_value_name(value)} given")


def _php_param_number(value, function, position, name):
    """An int|float parameter (abs, round…)."""
    kind = type(value)
    if kind is int or kind is float:
        return value
    if kind is bool:
        return int(value)
    if value is None:
        return 0
    if kind is str:
        number = _php_numeric(value)
        if number is None:
            raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type int|float, string given")
        return number
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type int|float, {_php_value_name(value)} given")


def _php_param_array(value, function, position, name):
    if type(value) is _PhpArray:
        return value
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type array, {_php_value_name(value)} given")


def _php_check(value, declared, function, position, name, strict, where=""):
    """A parameter declared with a type (int, float, string, bool, array, ?int, int|string…) of a function of the program:
    the value converted as PHP converts it (strict_types=1: int to float only), or PHP's TypeError."""
    nullable = declared.startswith("?")
    kinds = declared.lstrip("?").split("|")
    if "mixed" in kinds:
        return value
    if value is None and (nullable or "null" in kinds):
        return None
    actual = _php_type(value)
    if actual in kinds or (actual == "bool" and ("false" in kinds and value is False or "true" in kinds and value is True)):
        return value
    if actual == "array" and "iterable" in kinds:
        return value
    if actual == "int" and "float" in kinds:
        return float(value)
    if actual == "Closure" and "callable" in kinds:
        return value
    if isinstance(value, Throwable) and any(isinstance(value, _PHP_ERRORS.get(k, ())) for k in kinds if k in _PHP_ERRORS):
        return value
    if not strict and value is not None and actual in ("int", "float", "string", "bool"):
        for kind in ("int", "float", "string", "bool"):
            if kind not in kinds:
                continue
            converted = _php_scalar_coerce(value, kind)
            if converted is not None:
                return converted
    expected = declared if not nullable else "?" + declared[1:]
    raise PhpTypeError(f"{function}: Argument #{position} (${name}) must be of type {expected}, {_php_value_name(value)} given{where}")


def _php_checked(function, specs, name, strict, variadic):
    """A function of the program called by array_map, usort…: its typed parameters checked as at a call, the arguments
    it does not declare left out (PHP ignores them)."""
    params = [spec.rsplit(" $", 1) for spec in specs.split(";")]

    def call(*args):
        if not variadic:
            args = args[:len(params)]
        checked = []
        for index, value in enumerate(args):
            declared, param = params[min(index, len(params) - 1)]
            checked.append(_php_check(value, declared, name, index + 1, param, strict) if declared else value)
        return function(*checked)

    return call


def _php_scalar_coerce(value, kind):
    """The conversion of a scalar to int, float, string or bool for a typed parameter of coercive mode, or None."""
    actual = type(value)
    if kind == "string":
        return _php_s(value) if actual is not str else value
    if kind == "bool":
        return _php_t(value)
    if kind == "float":
        if actual is str:
            number = _php_numeric(value)
            return None if number is None else float(number)
        return float(value)
    if kind == "int":
        if actual is bool:
            return int(value)
        if actual is float:
            # A fractional part is lost (PHP: deprecated « Implicit conversion … loses precision »); NaN, INF and floats
            # out of the integers are refused.
            if value == value and -9.223372036854775808e18 <= value < 9.223372036854775808e18:
                return int(value)
            return None
        if actual is str:
            number = _php_numeric(value)
            if type(number) is int:
                return number
            if type(number) is float and number == number and -9.223372036854775808e18 <= number < 9.223372036854775808e18:
                return int(number)
            return None
    return None


def _php_return(value, declared, function, strict):
    """The value of `return` in a function declared with a return type."""
    nullable = declared.startswith("?")
    kinds = declared.lstrip("?").split("|")
    if "mixed" in kinds or "void" in kinds:
        return value
    if value is None and (nullable or "null" in kinds):
        return None
    actual = _php_type(value)
    if actual in kinds or (actual == "bool" and ("false" in kinds and value is False or "true" in kinds and value is True)):
        return value
    if actual == "array" and "iterable" in kinds:
        return value
    if actual == "int" and "float" in kinds:
        return float(value)
    if not strict and value is not None and actual in ("int", "float", "string", "bool"):
        for kind in ("int", "float", "string", "bool"):
            if kind in kinds:
                converted = _php_scalar_coerce(value, kind)
                if converted is not None:
                    return converted
    raise PhpTypeError(f"{function}(): Return value must be of type {declared}, {_php_value_name(value)} returned")


# -- output ----------------------------------------------------------------------------------------------
def _php_echo(*parts):
    """echo: the bytes of the strings, written as they are."""
    text = "".join(p if type(p) is str else _php_s(p) for p in parts)
    stream = _php_sys.stdout
    if getattr(stream, "encoding", "latin-1") != "latin-1" and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="latin-1")  # a PHP string is bytes: each character here is one of them
    stream.write(text)


def _php_print(value):
    _php_echo(value)
    return 1


def _php_print_r_text(value, indent):
    if type(value) is _PhpArray:
        pad = " " * indent
        lines = ["Array\n", pad, "(\n"]
        for key, item in value.items():
            lines.append(f"{pad}    [{key}] => ")
            lines.append(_php_print_r_text(item, indent + 8) if type(item) is _PhpArray else _php_s(item))
            lines.append("\n")
        lines.append(pad + ")\n")
        return "".join(lines)
    return _php_s(value)


def _php_print_r(value, give=False):
    """print_r: an array as « Array ( [key] => value … ) »."""
    text = _php_print_r_text(value, 0)
    if _php_t(give):
        return text
    _php_echo(text)
    return True


def _php_var_dump_text(value, indent):
    pad = " " * indent
    kind = type(value)
    if value is None:
        return f"{pad}NULL\n"
    if kind is bool:
        return f"{pad}bool({'true' if value else 'false'})\n"
    if kind is int:
        return f"{pad}int({value})\n"
    if kind is float:
        return f"{pad}float({_php_repr(value)})\n"
    if kind is str:
        return f'{pad}string({len(value)}) "{value}"\n'
    if kind is _PhpArray:
        lines = [f"{pad}array({len(value)}) {{\n"]
        for key, item in value.items():
            shown = key if type(key) is int else f'"{key}"'
            lines.append(f"{pad}  [{shown}]=>\n")
            lines.append(_php_var_dump_text(item, indent + 2))
        lines.append(f"{pad}}}\n")
        return "".join(lines)
    if isinstance(value, Throwable):
        return f"{pad}object({type(value).__name__})#1 (0) {{\n{pad}}}\n"
    return f"{pad}object(Closure)#1 (0) {{\n{pad}}}\n"


def _php_var_dump(*values):
    for value in values:
        _php_echo(_php_var_dump_text(value, 0))


def _php_var_export_text(value, indent):
    kind = type(value)
    if value is None:
        return "NULL"
    if kind is bool:
        return "true" if value else "false"
    if kind is int:
        return str(value) if value != _PHP_INT_MIN else "-9223372036854775807-1"
    if kind is float:
        text = _php_repr(value)
        return text + ".0" if _php_math.isfinite(value) and not any(c in text for c in ".eE") else text
    if kind is str:
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    if kind is _PhpArray:
        pad = " " * indent
        lines = ["array (\n"]
        for key, item in value.items():
            shown = key if type(key) is int else _php_var_export_text(key, 0)
            inner = _php_var_export_text(item, indent + 2)
            if type(item) is _PhpArray:
                lines.append(f"{pad}  {shown} => \n{pad}  {inner},\n")
            else:
                lines.append(f"{pad}  {shown} => {inner},\n")
        lines.append(f"{pad})")
        return "".join(lines)
    return "\\Closure::__set_state(array(\n))"


def _php_var_export(value, give=False):
    text = _php_var_export_text(value, 0)
    if _php_t(give):
        return text
    _php_echo(text)
    return None


# -- sprintf -----------------------------------------------------------------------------------------------
def _php_sprintf(fmt, *args):
    """sprintf of PHP: %d %s %f %F %e %E %g %G %x %X %o %b %c %u %%, flags - + 0 space 'c, width, precision, n$."""
    fmt = _php_param_string(fmt, "sprintf()", 1, "format")
    out = []
    i = 0
    length = len(fmt)
    next_arg = 0
    while i < length:
        char = fmt[i]
        if char != "%":
            j = fmt.find("%", i)
            if j < 0:
                j = length
            out.append(fmt[i:j])
            i = j
            continue
        i += 1
        if i >= length:
            raise PhpValueError("Missing format specifier at end of string")
        if fmt[i] == "%":
            out.append("%")
            i += 1
            continue
        argnum = None
        j = i
        while j < length and fmt[j].isdigit():
            j += 1
        if j < length and fmt[j] == "$" and j > i:
            argnum = int(fmt[i:j]) - 1
            if argnum < 0:
                raise PhpValueError("Argument number specifier must be greater than zero and less than 2147483647")
            i = j + 1
        left = plus = False
        pad = " "
        while i < length:
            flag = fmt[i]
            if flag == "-":
                left = True
            elif flag == "+":
                plus = True
            elif flag == "0":
                pad = "0"
            elif flag == " ":
                pad = " "
            elif flag == "'":
                i += 1
                if i >= length:
                    raise PhpValueError("Missing padding character")
                pad = fmt[i]
            else:
                break
            i += 1
        width = 0
        while i < length and fmt[i].isdigit():
            width = width * 10 + int(fmt[i])
            i += 1
        precision = None
        if i < length and fmt[i] == ".":
            i += 1
            precision = 0
            while i < length and fmt[i].isdigit():
                precision = precision * 10 + int(fmt[i])
                i += 1
        if i < length and fmt[i] == "l":
            i += 1
        if i >= length:
            raise PhpValueError("Missing format specifier at end of string")
        conversion = fmt[i]
        i += 1
        if argnum is None:
            argnum = next_arg
            next_arg += 1
        if argnum >= len(args):
            raise ArgumentCountError(f"{argnum + 2} arguments are required, {len(args) + 1} given")
        value = args[argnum]
        out.append(_php_format_one(conversion, value, left, plus, pad, width, precision))
    return "".join(out)


def _php_pad(text, width, pad, left, numeric=False):
    if len(text) >= width:
        return text
    if left:
        return text + pad * (width - len(text))
    if pad == "0" and numeric and text[:1] in "+-":
        return text[0] + "0" * (width - len(text)) + text[1:]
    return pad * (width - len(text)) + text


def _php_format_one(conversion, value, left, plus, pad, width, precision):
    if conversion == "s":
        text = _php_s(value)
        if precision is not None:
            text = text[:precision]
        return _php_pad(text, width, pad, left)
    if conversion in "du":
        number = _php_int(value)
        if conversion == "u" and number < 0:
            number += 2 ** 64
        text = str(number)
        if plus and number >= 0:
            text = "+" + text
        return _php_pad(text, width, pad, left, numeric=True)
    if conversion in "fFeEgG":
        number = _php_float(value)
        digits = 6 if precision is None else precision
        if number != number:
            return "NaN"
        if number in (_php_math.inf, -_php_math.inf):
            return "-INF" if number < 0 else "+INF" if plus else "INF"
        if number == 0 and conversion in "fFeE":
            number = 0.0  # -0.0 is written without its sign
        if conversion in "fF":
            text = _php_fixed(number, min(digits, 53))
        elif conversion in "eE":
            text = _php_exponent(number, digits, conversion)
        else:
            if digits == 0:
                digits = 1
            text = _php_general(number, digits, conversion)
        if plus and number >= 0:
            text = "+" + text
        return _php_pad(text, width, pad, left, numeric=True)
    if conversion in "xXob":
        number = _php_int(value)
        if number < 0:
            number += 2 ** 64
        text = format(number, {"x": "x", "X": "X", "o": "o", "b": "b"}[conversion])
        return _php_pad(text, width, pad, left)
    if conversion == "c":
        return chr(_php_int(value) & 0xFF)
    raise PhpValueError(f'Unknown format specifier "{conversion}"')


def _php_fixed(number, digits):
    """%.Nf: the number correctly rounded to N decimals (zend_dtoa mode 3)."""
    return "%.*f" % (digits, number)


def _php_exponent(number, digits, conversion):
    text = "%.*e" % (digits, number)
    mantissa, _, exponent = text.partition("e")
    value = int(exponent)
    sign = "-" if value < 0 else "+"
    return f"{mantissa}{'e' if conversion == 'e' else 'E'}{sign}{abs(value)}"


def _php_general(number, digits, conversion):
    text = _php_gcvt(number, digits)
    return text.replace("E", "e") if conversion == "g" else text


def _php_printf(fmt, *args):
    text = _php_sprintf(fmt, *args)
    _php_echo(text)
    return len(text)


def _php_number_format(number, decimals=0, point=".", separator=","):
    number = _php_param_number(number, "number_format()", 1, "num")
    decimals = _php_param_int(decimals, "number_format()", 2, "decimals")
    point = _php_param_string(point, "number_format()", 3, "decimal_separator")
    separator = _php_param_string(separator, "number_format()", 4, "thousands_separator")
    if type(number) is float and (number != number or number in (_php_math.inf, -_php_math.inf)):
        return "nan" if number != number else "-inf" if number < 0 else "inf"
    places = max(decimals, 0)
    if type(number) is int and decimals >= 0:
        rounded = number
        text = str(abs(number)) + ("." + "0" * places if places else "")
    else:
        rounded = _php_round(float(number), decimals)
        text = "%.*f" % (places, abs(rounded))
    whole, _, fraction = text.partition(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    result = separator.join(groups)
    if places:
        result += point + fraction
    if rounded < 0:
        result = "-" + result
    return result


# -- mathematics -----------------------------------------------------------------------------------------
def _php_round_helper_edge(integral, exponent, places):
    return abs((integral + _php_math.copysign(0.5, integral)) / exponent) if places > 0 else abs((integral + _php_math.copysign(0.5, integral)) * exponent)


def _php_pow10(power):
    if power < 0 or power > 22:
        return _php_cpow(10.0, float(power))
    return float(10 ** power)


def _php_round(value, places=0):
    """round() of PHP 8.4: half away from zero, on the decimal value the float stands for."""
    if type(value) is int:
        if places >= 0:
            return float(value)
        value = float(value)
    if not _php_math.isfinite(value) or value == 0.0:
        return value
    places = max(places, -(2 ** 31) + 1)
    exponent = _php_pow10(abs(places))
    scaled = value * exponent if places > 0 else value / exponent
    if not _php_math.isfinite(scaled):
        return value
    integral = _php_math.floor(scaled) if value >= 0.0 else _php_math.ceil(scaled)
    if (integral / exponent if places > 0 else integral * exponent) == value:
        return value
    if abs(value) >= _php_round_helper_edge(integral, exponent, places):
        integral = integral + _php_math.copysign(1.0, integral) if integral != 0 else _php_math.copysign(1.0, value)
    if abs(places) < 23:
        result = integral / exponent if places > 0 else integral * exponent
    else:
        result = float("%15fe%d" % (integral, -places))
    if not _php_math.isfinite(result):
        return value
    return result if result != 0.0 else _php_math.copysign(0.0, value)  # round(-0.4) is -0.0


def _php_round_fn(value, precision=0):
    value = _php_param_number(value, "round()", 1, "num")
    precision = _php_param_int(precision, "round()", 2, "precision")
    if type(value) is int:
        if precision >= 0:
            return float(value)
        return _php_round(float(value), precision)
    return _php_round(value, precision)


def _php_floor(value):
    value = _php_param_number(value, "floor()", 1, "num")
    if not _php_math.isfinite(value):
        return value
    return _php_math.copysign(float(_php_math.floor(value)), value)  # floor(-0.0) is -0.0, as in C


def _php_ceil(value):
    value = _php_param_number(value, "ceil()", 1, "num")
    if not _php_math.isfinite(value):
        return value
    return _php_math.copysign(float(_php_math.ceil(value)), value)  # ceil(-0.5) is -0.0, as in C


def _php_abs(value):
    value = _php_param_number(value, "abs()", 1, "num")
    if type(value) is int:
        return _php_int_result(abs(value))
    return abs(value)


def _php_sqrt(value):
    value = _php_param_float(value, "sqrt()", 1, "num")
    if value < 0:
        return _php_math.nan
    return _php_math.sqrt(value)


def _php_pow_fn(base, exponent):
    return _php_pow(base, exponent)


def _php_fmod(a, b):
    x, y = _php_param_float(a, "fmod()", 1, "num1"), _php_param_float(b, "fmod()", 2, "num2")
    if y == 0 or not _php_math.isfinite(x):
        return _php_math.nan
    return _php_math.fmod(x, y)


def _php_max(*args):
    items = list(args[0].values()) if len(args) == 1 and type(args[0]) is _PhpArray else list(args)
    if len(args) == 1 and type(args[0]) is not _PhpArray:
        raise PhpTypeError(f"max(): Argument #1 ($value) must be of type array, {_php_value_name(args[0])} given")
    if not items:
        raise PhpValueError("max(): Argument #1 ($value) must contain at least one element")
    best = items[0]
    for item in items[1:]:
        if _php_compare(item, best) > 0:
            best = item
    return _php_cp(best)


def _php_min(*args):
    items = list(args[0].values()) if len(args) == 1 and type(args[0]) is _PhpArray else list(args)
    if len(args) == 1 and type(args[0]) is not _PhpArray:
        raise PhpTypeError(f"min(): Argument #1 ($value) must be of type array, {_php_value_name(args[0])} given")
    if not items:
        raise PhpValueError("min(): Argument #1 ($value) must contain at least one element")
    best = items[0]
    for item in items[1:]:
        if _php_compare(item, best) < 0:
            best = item
    return _php_cp(best)


def _php_array_sum(items):
    items = _php_param_array(items, "array_sum()", 1, "array")
    total = 0
    for value in items.values():
        if type(value) is _PhpArray:
            continue  # PHP: the warning « Addition is not supported on type array »
        total = _php_add(total, value if type(value) in (int, float) else _php_number_of(value))
    return total


def _php_array_product(items):
    items = _php_param_array(items, "array_product()", 1, "array")
    total = 1
    for value in items.values():
        if type(value) is _PhpArray:
            continue
        total = _php_mul(total, value if type(value) in (int, float) else _php_number_of(value))
    return total


def _php_number_of(value):
    """The number a value counts for in array_sum: a non-numeric string counts for 0."""
    if value is None:
        return 0
    if type(value) is bool:
        return int(value)
    if type(value) is str:
        number, _rest = _php_numeric(value, whole=False)
        return 0 if number is None else number
    return value


def _php_is_numeric(value):
    if type(value) is int or type(value) is float:
        return True
    return type(value) is str and _php_numeric(value) is not None


# -- strings ---------------------------------------------------------------------------------------------
def _php_b(text):
    """A string literal of the PHP source: the bytes of its UTF-8, one character each ("é" has a length of 2)."""
    return text.encode("utf-8", "surrogateescape").decode("latin-1")


def _php_strlen(value):
    return len(_php_param_string(value, "strlen()", 1, "string"))


def _php_strtolower(value):
    text = _php_param_string(value, "strtolower()", 1, "string")
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def _php_strtoupper(value):
    text = _php_param_string(value, "strtoupper()", 1, "string")
    return "".join(chr(ord(c) - 32) if "a" <= c <= "z" else c for c in text)


def _php_ucfirst(value):
    text = _php_param_string(value, "ucfirst()", 1, "string")
    return (chr(ord(text[0]) - 32) + text[1:]) if text[:1] and "a" <= text[0] <= "z" else text


def _php_lcfirst(value):
    text = _php_param_string(value, "lcfirst()", 1, "string")
    return (chr(ord(text[0]) + 32) + text[1:]) if text[:1] and "A" <= text[0] <= "Z" else text


def _php_ucwords(value, delimiters=" \t\r\n\f\v"):
    text = _php_param_string(value, "ucwords()", 1, "string")
    out = []
    upper = True
    for char in text:
        out.append(chr(ord(char) - 32) if upper and "a" <= char <= "z" else char)
        upper = char in delimiters
    return "".join(out)


def _php_char_list(characters):
    """The characters of trim's list, with the ranges a..z."""
    chars = set()
    i = 0
    while i < len(characters):
        if i + 3 < len(characters) and characters[i + 1:i + 3] == ".." and ord(characters[i + 3]) >= ord(characters[i]):
            chars.update(chr(c) for c in range(ord(characters[i]), ord(characters[i + 3]) + 1))
            i += 4
        else:
            chars.add(characters[i])
            i += 1
    return "".join(sorted(chars))


def _php_trim(value, characters=" \n\r\t\v\x00"):
    text = _php_param_string(value, "trim()", 1, "string")
    return text.strip(_php_char_list(_php_param_string(characters, "trim()", 2, "characters")))


def _php_ltrim(value, characters=" \n\r\t\v\x00"):
    text = _php_param_string(value, "ltrim()", 1, "string")
    return text.lstrip(_php_char_list(_php_param_string(characters, "ltrim()", 2, "characters")))


def _php_rtrim(value, characters=" \n\r\t\v\x00"):
    text = _php_param_string(value, "rtrim()", 1, "string")
    return text.rstrip(_php_char_list(_php_param_string(characters, "rtrim()", 2, "characters")))


def _php_str_repeat(value, times):
    text = _php_param_string(value, "str_repeat()", 1, "string")
    count = _php_param_int(times, "str_repeat()", 2, "times")
    if count < 0:
        raise PhpValueError("str_repeat(): Argument #2 ($times) must be greater than or equal to 0")
    return text * count


def _php_str_pad(value, length, pad=" ", kind=1):
    text = _php_param_string(value, "str_pad()", 1, "string")
    length = _php_param_int(length, "str_pad()", 2, "length")
    pad = _php_param_string(pad, "str_pad()", 3, "pad_string")
    kind = _php_param_int(kind, "str_pad()", 4, "pad_type")
    if pad == "":
        raise PhpValueError("str_pad(): Argument #3 ($pad_string) must be a non-empty string")
    if kind not in (0, 1, 2):
        raise PhpValueError("str_pad(): Argument #4 ($pad_type) must be STR_PAD_LEFT, STR_PAD_RIGHT, or STR_PAD_BOTH")
    missing = length - len(text)
    if missing <= 0:
        return text
    if kind == 0:
        left, right = missing, 0
    elif kind == 1:
        left, right = 0, missing
    else:
        left = missing // 2
        right = missing - left
    return (pad * left)[:left] + text + (pad * right)[:right]


def _php_substr(value, offset, length=None):
    text = _php_param_string(value, "substr()", 1, "string")
    offset = _php_param_int(offset, "substr()", 2, "offset")
    size = len(text)
    if offset > size:
        return ""
    if offset < 0:
        offset = max(size + offset, 0)
    if length is None:
        return text[offset:]
    length = _php_param_int(length, "substr()", 3, "length")
    if length < 0:
        end = size + length
        return text[offset:end] if end > offset else ""
    return text[offset:offset + length]


def _php_strpos(haystack, needle, offset=0):
    text = _php_param_string(haystack, "strpos()", 1, "haystack")
    needle = _php_param_string(needle, "strpos()", 2, "needle")
    offset = _php_param_int(offset, "strpos()", 3, "offset")
    if offset < -len(text) or offset > len(text):
        raise PhpValueError("strpos(): Argument #3 ($offset) must be contained in argument #1 ($haystack)")
    if offset < 0:
        offset += len(text)
    found = text.find(needle, offset)
    return False if found < 0 else found


def _php_stripos(haystack, needle, offset=0):
    text = _php_strtolower(_php_param_string(haystack, "stripos()", 1, "haystack"))
    needle = _php_strtolower(_php_param_string(needle, "stripos()", 2, "needle"))
    offset = _php_param_int(offset, "stripos()", 3, "offset")
    if offset < -len(text) or offset > len(text):
        raise PhpValueError("stripos(): Argument #3 ($offset) must be contained in argument #1 ($haystack)")
    if offset < 0:
        offset += len(text)
    found = text.find(needle, offset)
    return False if found < 0 else found


def _php_strrpos(haystack, needle, offset=0):
    text = _php_param_string(haystack, "strrpos()", 1, "haystack")
    needle = _php_param_string(needle, "strrpos()", 2, "needle")
    offset = _php_param_int(offset, "strrpos()", 3, "offset")
    if offset < -len(text) or offset > len(text):
        raise PhpValueError("strrpos(): Argument #3 ($offset) must be contained in argument #1 ($haystack)")
    if offset >= 0:
        found = text.rfind(needle, offset)
    else:
        found = text.rfind(needle, 0, len(text) + offset + len(needle))
    return False if found < 0 else found


def _php_str_contains(haystack, needle):
    return _php_param_string(needle, "str_contains()", 2, "needle") in _php_param_string(haystack, "str_contains()", 1, "haystack")


def _php_str_starts_with(haystack, needle):
    return _php_param_string(haystack, "str_starts_with()", 1, "haystack").startswith(_php_param_string(needle, "str_starts_with()", 2, "needle"))


def _php_str_ends_with(haystack, needle):
    return _php_param_string(haystack, "str_ends_with()", 1, "haystack").endswith(_php_param_string(needle, "str_ends_with()", 2, "needle"))


def _php_str_replace(search, replace, subject):
    """str_replace with strings or arrays of strings; the subject may be an array."""
    if type(subject) is _PhpArray:
        result = _PhpArray()
        for key, value in subject.items():
            result[key] = value if type(value) is _PhpArray else _php_str_replace(search, replace, value)
        return result
    text = _php_s(subject)
    if type(search) is _PhpArray:
        searches = [_php_s(s) for s in search.values()]
        if type(replace) is _PhpArray:
            replacements = [_php_s(r) for r in replace.values()]
        else:
            replacements = [_php_param_string(replace, "str_replace()", 2, "replace")] * len(searches)
        for index, needle in enumerate(searches):
            if needle:
                text = text.replace(needle, replacements[index] if index < len(replacements) else "")
        return text
    if type(replace) is _PhpArray:
        raise PhpTypeError("str_replace(): Argument #2 ($replace) must be of type string when argument #1 ($search) is a string")
    needle = _php_s(search)
    return text.replace(needle, _php_s(replace)) if needle else text


def _php_substr_count(haystack, needle):
    text = _php_param_string(haystack, "substr_count()", 1, "haystack")
    needle = _php_param_string(needle, "substr_count()", 2, "needle")
    if needle == "":
        raise PhpValueError("substr_count(): Argument #2 ($needle) cannot be empty")
    return text.count(needle)


def _php_strrev(value):
    return _php_param_string(value, "strrev()", 1, "string")[::-1]


def _php_str_split(value, length=1):
    text = _php_param_string(value, "str_split()", 1, "string")
    size = _php_param_int(length, "str_split()", 2, "length")
    if size < 1:
        raise PhpValueError("str_split(): Argument #2 ($length) must be greater than 0")
    if text == "":
        return _PhpArray([""])
    return _PhpArray([text[i:i + size] for i in range(0, len(text), size)])


def _php_explode(separator, value, limit=_PHP_INT_MAX):
    separator = _php_param_string(separator, "explode()", 1, "separator")
    text = _php_param_string(value, "explode()", 2, "string")
    limit = _php_param_int(limit, "explode()", 3, "limit")
    if separator == "":
        raise PhpValueError("explode(): Argument #1 ($separator) cannot be empty")
    parts = text.split(separator)
    if limit > 0:
        if len(parts) > limit:
            parts = parts[:limit - 1] + [separator.join(parts[limit - 1:])]
    elif limit < 0:
        parts = parts[:limit]
    else:
        if len(parts) > 1:
            parts = [separator.join(parts)]
    return _PhpArray(parts)


def _php_implode(separator, items=None):
    if items is None:
        if type(separator) is not _PhpArray:
            raise PhpTypeError(f"implode(): Argument #1 ($pieces) must be of type array, {_php_value_name(separator)} given")
        separator, items = "", separator
    elif type(separator) is _PhpArray and type(items) is not _PhpArray:
        separator, items = items, separator
    if type(items) is not _PhpArray:
        raise PhpTypeError(f"implode(): Argument #2 ($array) must be of type ?array, {_php_value_name(items)} given")
    separator = _php_param_string(separator, "implode()", 1, "separator")
    return separator.join(_php_s(v) for v in items.values())


def _php_byte_compare(x, y):
    """strcmp of PHP: the difference of the first bytes that differ; -1 or 1 when one string starts the other (PHP 8.2)."""
    for a, b in zip(x, y):
        if a != b:
            return ord(a) - ord(b)
    return (len(x) > len(y)) - (len(x) < len(y))


def _php_strcmp(a, b):
    x, y = _php_param_string(a, "strcmp()", 1, "string1"), _php_param_string(b, "strcmp()", 2, "string2")
    return _php_byte_compare(x, y)


def _php_strcasecmp(a, b):
    x = _php_strtolower(_php_param_string(a, "strcasecmp()", 1, "string1"))
    y = _php_strtolower(_php_param_string(b, "strcasecmp()", 2, "string2"))
    return _php_byte_compare(x, y)


def _php_ord(value):
    text = _php_param_string(value, "ord()", 1, "character")
    return ord(text[0]) if text else 0


def _php_chr(value):
    return chr(_php_param_int(value, "chr()", 1, "codepoint") % 256)


# -- functions on arrays ---------------------------------------------------------------------------------
def _php_call(function, *args):
    """$f(…): an anonymous function held by a variable."""
    if not callable(function) or type(function) is type:
        if type(function) is str:
            raise PhpError("Calling a function by its name in a string is not supported by the translation")
        raise PhpError("Value not callable")
    return function(*args)


def _php_array_keys(items, *search):
    items = _php_param_array(items, "array_keys()", 1, "array")
    if search:
        return _PhpArray([k for k, v in items.items() if _php_eq(v, search[0])])
    return _PhpArray(list(items.keys()))


def _php_array_values(items):
    items = _php_param_array(items, "array_values()", 1, "array")
    return _PhpArray([_php_cp(v) for v in items.values()])


def _php_in_array(needle, items, strict=False):
    items = _php_param_array(items, "in_array()", 2, "haystack")
    test = _php_same if _php_t(strict) else _php_eq
    return any(test(v, needle) for v in items.values())


def _php_array_search(needle, items, strict=False):
    items = _php_param_array(items, "array_search()", 2, "haystack")
    test = _php_same if _php_t(strict) else _php_eq
    for key, value in items.items():
        if test(value, needle):
            return key
    return False


def _php_array_key_exists(key, items):
    items = _php_param_array(items, "array_key_exists()", 2, "array")
    return _php_key(key) in items


def _php_array_merge(*arrays):
    result = _PhpArray()
    for position, items in enumerate(arrays, 1):
        items = _php_param_array(items, "array_merge()", position, "arrays")
        for key, value in items.items():
            if type(key) is int:
                result.append(_php_cp(value))
            else:
                result[key] = _php_cp(value)
    return result


def _php_array_combine(keys, values):
    keys = _php_param_array(keys, "array_combine()", 1, "keys")
    values = _php_param_array(values, "array_combine()", 2, "values")
    if len(keys) != len(values):
        raise PhpValueError("array_combine(): Argument #1 ($keys) and argument #2 ($values) must have the same number of elements")
    result = _PhpArray()
    for key, value in zip(keys.values(), values.values()):
        result[_php_key(key if type(key) is not float else _php_s(key))] = _php_cp(value)
    return result


def _php_array_flip(items):
    items = _php_param_array(items, "array_flip()", 1, "array")
    result = _PhpArray()
    for key, value in items.items():
        if type(value) is int or type(value) is str:
            result[_php_key(value)] = key
    return result


def _php_array_slice(items, offset, length=None, preserve=False):
    items = _php_param_array(items, "array_slice()", 1, "array")
    offset = _php_param_int(offset, "array_slice()", 2, "offset")
    size = len(items)
    if offset > size:
        return _PhpArray()
    if offset < 0:
        offset = max(size + offset, 0)
    if length is None:
        end = size
    else:
        length = _php_param_int(length, "array_slice()", 3, "length")
        end = size + length if length < 0 else min(offset + length, size)
    result = _PhpArray()
    for key, value in list(items.items())[offset:end]:
        if type(key) is int and not _php_t(preserve):
            result.append(_php_cp(value))
        else:
            result[key] = _php_cp(value)
    return result


def _php_array_map(callback, items, *more):
    items = _php_param_array(items, "array_map()", 2, "array")
    if not more:
        result = _PhpArray()
        if callback is None:
            return items.copy()
        for key, value in items.items():
            result[key] = callback(value)
        return result
    arrays = [items, *(_php_param_array(m, "array_map()", n, "arrays") for n, m in enumerate(more, 3))]
    longest = max(len(a) for a in arrays)
    columns = [list(a.values()) + [None] * (longest - len(a)) for a in arrays]
    result = _PhpArray()
    for row in zip(*columns):
        result.append(_PhpArray(list(row)) if callback is None else callback(*row))
    return result


def _php_array_filter(items, callback=None, mode=0):
    items = _php_param_array(items, "array_filter()", 1, "array")
    result = _PhpArray()
    for key, value in items.items():
        if callback is None:
            keep = _php_t(value)
        elif mode == 2:
            keep = _php_t(callback(key))
        elif mode == 1:
            keep = _php_t(callback(value, key))
        else:
            keep = _php_t(callback(value))
        if keep:
            result[key] = _php_cp(value)
    return result


def _php_array_reduce(items, callback, initial=None):
    items = _php_param_array(items, "array_reduce()", 1, "array")
    carry = initial
    for value in items.values():
        carry = callback(carry, value)
    return carry


def _php_array_reverse(items, preserve=False):
    items = _php_param_array(items, "array_reverse()", 1, "array")
    result = _PhpArray()
    for key, value in reversed(list(items.items())):
        if type(key) is int and not _php_t(preserve):
            result.append(_php_cp(value))
        else:
            result[key] = _php_cp(value)
    return result


def _php_array_unique(items):
    items = _php_param_array(items, "array_unique()", 1, "array")
    result = _PhpArray()
    seen = []
    for key, value in items.items():
        text = _php_s(value) if type(value) is not _PhpArray else "Array"
        if text in seen:
            continue
        seen.append(text)
        result[key] = _php_cp(value)
    return result


def _php_array_count_values(items):
    items = _php_param_array(items, "array_count_values()", 1, "array")
    result = _PhpArray()
    for value in items.values():
        if type(value) is int or type(value) is str:
            key = _php_key(value)
            result[key] = (result.get(key) or 0) + 1
    return result


def _php_array_fill(start, count, value):
    start = _php_param_int(start, "array_fill()", 1, "start_index")
    count = _php_param_int(count, "array_fill()", 2, "count")
    if count < 0:
        raise PhpValueError("array_fill(): Argument #2 ($count) must be greater than or equal to 0")
    result = _PhpArray()
    for index in range(count):
        result[start + index] = _php_cp(value)
    return result


def _php_array_key_first(items):
    items = _php_param_array(items, "array_key_first()", 1, "array")
    return next(iter(items), None)


def _php_array_key_last(items):
    items = _php_param_array(items, "array_key_last()", 1, "array")
    return next(reversed(items.keys()), None) if items else None


def _php_array_is_list(items):
    items = _php_param_array(items, "array_is_list()", 1, "array")
    return all(type(k) is int and k == i for i, k in enumerate(items))


def _php_array_chunk(items, size, preserve=False):
    items = _php_param_array(items, "array_chunk()", 1, "array")
    size = _php_param_int(size, "array_chunk()", 2, "length")
    if size < 1:
        raise PhpValueError("array_chunk(): Argument #2 ($length) must be greater than 0")
    result = _PhpArray()
    chunk = None
    for key, value in items.items():
        if chunk is None or len(chunk) >= size:
            chunk = _PhpArray()
            result.append(chunk)
        if _php_t(preserve):
            chunk[key] = _php_cp(value)
        else:
            chunk.append(_php_cp(value))
    return result


def _php_array_column(items, column):
    items = _php_param_array(items, "array_column()", 1, "array")
    result = _PhpArray()
    key = _php_key(column)
    for row in items.values():
        if type(row) is _PhpArray and key in row:
            result.append(_php_cp(row[key]))
    return result


def _php_array_diff(items, *others):
    items = _php_param_array(items, "array_diff()", 1, "array")
    excluded = {_php_s(v) for other in others for v in _php_param_array(other, "array_diff()", 2, "arrays").values()}
    result = _PhpArray()
    for key, value in items.items():
        if _php_s(value) not in excluded:
            result[key] = _php_cp(value)
    return result


def _php_array_intersect(items, *others):
    items = _php_param_array(items, "array_intersect()", 1, "array")
    kept = [{_php_s(v) for v in _php_param_array(other, "array_intersect()", 2, "arrays").values()} for other in others]
    result = _PhpArray()
    for key, value in items.items():
        if all(_php_s(value) in k for k in kept):
            result[key] = _php_cp(value)
    return result


def _php_range(start, end, step=1):
    """range(): integers, floats, or letters ('a', 'e')."""
    if type(start) is str and type(end) is str and len(start) >= 1 and len(end) >= 1 and \
            _php_numeric(start) is None and _php_numeric(end) is None:
        low, high = ord(start[0]), ord(end[0])
        jump = abs(_php_int(step)) or 1
        values = range(low, high + 1, jump) if low <= high else range(low, high - 1, -jump)
        return _PhpArray([chr(v) for v in values])
    a = _php_numeric(start) if type(start) is str else start
    b = _php_numeric(end) if type(end) is str else end
    a = 0 if a is None else a
    b = 0 if b is None else b
    if type(step) is str:
        step = _php_numeric(step) or 0
    if type(a) is bool:
        a = int(a)
    if type(b) is bool:
        b = int(b)
    if step == 0:
        raise PhpValueError("range(): Argument #3 ($step) cannot be 0")
    if type(a) is int and type(b) is int and type(step) is int:
        jump = abs(step)
        if a <= b:
            if jump > b - a and a != b:
                raise PhpValueError("range(): Argument #3 ($step) must not exceed the specified range")
            return _PhpArray(list(range(a, b + 1, jump)))
        if jump > a - b:
            raise PhpValueError("range(): Argument #3 ($step) must not exceed the specified range")
        return _PhpArray(list(range(a, b - 1, -jump)))
    x, y, jump = float(a), float(b), abs(float(step))
    if abs(y - x) < jump and x != y:
        raise PhpValueError("range(): Argument #3 ($step) must not exceed the specified range")
    count = int(_php_math.floor(abs(y - x) / jump + 1e-9)) + 1
    return _PhpArray([x + i * jump if x <= y else x - i * jump for i in range(count)])


def _php_array_push(items, *values):
    for value in values:
        items.append(_php_cp(value))
    return len(items)


def _php_array_pop(items):
    if not items:
        return None
    key = next(reversed(items.keys()))
    value = dict.pop(items, key)
    items.next = max((k for k in items if type(k) is int), default=-1) + 1
    return value


def _php_array_shift(items):
    """array_shift: the first value; the integer keys are numbered again from 0."""
    if not items:
        return None
    pairs = list(items.items())
    first = pairs[0][1]
    dict.clear(items)
    items.next = 0
    for key, value in pairs[1:]:
        if type(key) is int:
            items.append(value)
        else:
            items[key] = value
    return first


def _php_array_unshift(items, *values):
    pairs = list(items.items())
    dict.clear(items)
    items.next = 0
    for value in values:
        items.append(_php_cp(value))
    for key, value in pairs:
        if type(key) is int:
            items.append(value)
        else:
            items[key] = value
    return len(items)


def _php_sorted_pairs(items, compare, by_key, reverse):
    def key_order(left, right):
        result = compare(left[0], right[0]) if by_key else compare(left[1], right[1])
        return -result if reverse else result

    return sorted(items.items(), key=_php_functools.cmp_to_key(key_order))


def _php_user_compare(callback):
    def compare(left, right):
        result = callback(left, right)
        return _php_int(result) if type(result) is not int else result

    return compare


def _php_reorder(items, pairs, keep_keys):
    dict.clear(items)
    items.next = 0
    for key, value in pairs:
        if keep_keys:
            items[key] = value
        else:
            items.append(value)
    return True


def _php_sort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, False, False), False)


def _php_rsort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, False, True), False)


def _php_usort(items, callback):
    return _php_reorder(items, _php_sorted_pairs(items, _php_user_compare(callback), False, False), False)


def _php_uasort(items, callback):
    return _php_reorder(items, _php_sorted_pairs(items, _php_user_compare(callback), False, False), True)


def _php_uksort(items, callback):
    return _php_reorder(items, _php_sorted_pairs(items, _php_user_compare(callback), True, False), True)


def _php_asort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, False, False), True)


def _php_arsort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, False, True), True)


def _php_ksort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, True, False), True)


def _php_krsort(items):
    return _php_reorder(items, _php_sorted_pairs(items, _php_compare, True, True), True)


def _php_is_int(value):
    return type(value) is int


def _php_is_float(value):
    return type(value) is float


def _php_is_str(value):
    return type(value) is str


def _php_is_bool(value):
    return type(value) is bool


def _php_is_array(value):
    return type(value) is _PhpArray


def _php_is_null(value):
    return value is None


def _php_gettype(value):
    names = {"null": "NULL", "bool": "boolean", "int": "integer", "float": "double", "string": "string", "array": "array"}
    return names.get(_php_type(value), "object")


def _php_get_debug_type(value):
    return _php_type(value)


def _php_match_error(value):
    """UnhandledMatchError: the value as PHP shows it in the message."""
    if type(value) is str:
        shown = "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
        raise UnhandledMatchError(f"Unhandled match case {shown}")
    if type(value) is _PhpArray or isinstance(value, Throwable) or callable(value):
        raise UnhandledMatchError(f"Unhandled match case of type {_php_type(value)}")
    raise UnhandledMatchError(f"Unhandled match case {_php_var_export_text(value, 0)}")


def _php_get_class(value):
    return type(value).__name__
