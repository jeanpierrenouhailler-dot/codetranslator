"""R 4.5 semantics in Python, for code translated from R (languages/r).

A translated module copies the definitions it needs from this file (languages/python/from_r.py), so that
the Python program behaves like the R one. An R value is a Python value:
- NULL is None; a vector of length 1 without names is a Python scalar: a logical bool, an integer int,
  a double float, a character string str; a missing value (NA) of each type is a singleton of _RNA;
- any other vector is a _RVec (its type, its items with None for NA, its names or None), a list a _RList.
R's rules are kept: vectors everywhere and recycling, NA and NaN, integers of 32 bits that become NA when
they overflow, doubles shown with 7 significant digits by print and 15 by as.character and paste, the
coercions between logical, integer, double and character, indexing from 1 (negative, logical, by name),
copy on modification (an assignment to x[i] builds a new vector), and the messages of R's errors.
Strings are compared and sorted by code point, as R does in the C.UTF-8 locale.
"""
# ruff: noqa: N801, N802, N818, E501, PLR0911, PLR0912, PLR0915, C901, PLR2004

import fractions as _r_fractions
import math as _r_math
import re as _r_re
import sys as _r_sys
import unicodedata as _r_unicodedata

_R_INT_MAX = 2147483647
_R_KP_MAX = 27  # long double on x86-64: R's table of powers of ten
_R_TYPES = ("NULL", "logical", "integer", "double", "character", "list")


# -- values ---------------------------------------------------------------------------------------------
def _r_shared():
    """The classes of R's values, one set for the whole program: every translated module uses the same classes.

    Without it, a vector made by a module would not be a vector for another (type(x) is _RVec), and an error raised by
    one module would not be caught by the tryCatch of another."""
    shared = _r_sys.modules.setdefault("_r_values", type(_r_sys)("_r_values"))
    if not hasattr(shared, "RVec"):

        class _RNA:
            """NA of one type: NA (logical), NA_integer_, NA_real_, NA_character_."""

            __slots__ = ("type",)

            def __init__(self, type_):
                self.type = type_

            def __repr__(self):
                return "NA"

        class _RVec:
            """An atomic vector: its type, its items (None for NA) and its names (None when it has none)."""

            __slots__ = ("type", "items", "names")

            def __init__(self, type_, items, names=None):
                self.type, self.items, self.names = type_, items, names

            def __len__(self):
                return len(self.items)

            def __repr__(self):
                return f"_RVec({self.type!r}, {self.items!r}, {self.names!r})"

        class _RList:
            """A list (generic vector): its items, any R values, and its names."""

            __slots__ = ("items", "names")

            def __init__(self, items, names=None):
                self.items, self.names = items, names

            def __len__(self):
                return len(self.items)

            def __repr__(self):
                return f"_RList({self.items!r}, {self.names!r})"

        class _RError(Exception):
            """An R error (stop() or an error of R itself): conditionMessage(e) is its message."""

            def __init__(self, message, call=None):
                super().__init__(message)
                self.message, self.call = message, call

            def __str__(self):
                return self.message

        class _RWarning(Exception):
            """A warning caught by tryCatch(…, warning = function(w) …)."""

            def __init__(self, message):
                super().__init__(message)
                self.message, self.call = message, None

            def __str__(self):
                return self.message

        class _RArg:
            """A named argument passed to c(), list() or a function's `...`: its name and its value."""

            __slots__ = ("name", "value")

            def __init__(self, name, value):
                self.name, self.value = name, value

        class _RMissing:
            def __repr__(self):
                return "_R_MISSING"

        shared.RNA, shared.RVec, shared.RList, shared.RError, shared.RWarning = _RNA, _RVec, _RList, _RError, _RWarning
        shared.RArg, shared.MISSING = _RArg, _RMissing()
        shared.catching = [0]  # the tryCatch(…, warning = …) under way: a warning then stops the expression
        shared.NA = {t: _RNA(t) for t in ("logical", "integer", "double", "character")}
    return shared


_RNA = _r_shared().RNA
_RVec = _r_shared().RVec
_RList = _r_shared().RList
_RError = _r_shared().RError
_RWarning = _r_shared().RWarning
_RArg = _r_shared().RArg
_R_MISSING = _r_shared().MISSING
_NA = _r_shared().NA["logical"]
_NA_int = _r_shared().NA["integer"]
_NA_real = _r_shared().NA["double"]
_NA_chr = _r_shared().NA["character"]


def _r_na(type_):
    return _r_shared().NA[type_]


def _r_typeof(x):
    """typeof(x) for the values of the subset."""
    t = type(x)
    if t is _RVec:
        return x.type
    if t is bool:
        return "logical"
    if t is int:
        return "integer"
    if t is float:
        return "double"
    if t is str:
        return "character"
    if t is _RNA:
        return x.type
    if x is None:
        return "NULL"
    if t is _RList:
        return "list"
    if callable(x):
        return "closure"
    raise _RError(f"valeur non prise en charge : {t.__name__}")


def _r_v(x):
    """(type, items, names) of a value; items are Python scalars, None for NA. Do not modify the items."""
    t = type(x)
    if t is _RVec:
        return x.type, x.items, x.names
    if t is bool:
        return "logical", [x], None
    if t is int:
        return "integer", [x], None
    if t is float:
        return "double", [x], None
    if t is str:
        return "character", [x], None
    if t is _RNA:
        return x.type, [None], None
    if x is None:
        return "NULL", [], None
    if t is _RList:
        return "list", x.items, x.names
    if callable(x):
        raise _RError("object of type 'closure' is not subsettable")
    raise _RError(f"valeur non prise en charge : {t.__name__}")


def _r_out(type_, items, names=None):
    """The value of a vector: a Python scalar when it has one item and no names."""
    if type_ == "list":
        return _RList(items, names)
    if type_ == "NULL":
        return None
    if len(items) == 1 and names is None:
        item = items[0]
        return _r_na(type_) if item is None else item
    return _RVec(type_, items, names)


def _r_len(x):
    t = type(x)
    if t in (bool, int, float, str, _RNA):
        return 1
    if x is None:
        return 0
    if t in (_RVec, _RList):
        return len(x.items)
    return 1  # a function


def _r_higher(a, b):
    """The type that holds both (logical < integer < double < character < list); NULL takes the other."""
    return _R_TYPES[max(_R_TYPES.index(a), _R_TYPES.index(b))]


# -- coercion ---------------------------------------------------------------------------------------------
def _r_warn(message):
    """A warning of R: it stops the expression when a tryCatch(…, warning = …) is under way; otherwise it is written on
    the error stream (R writes it at the end, as « Warning message: »), and the program goes on."""
    if _r_shared().catching[0]:
        raise _RWarning(message)
    _r_sys.stdout.flush()
    print(f"Warning message:\n{message}", file=_r_sys.stderr)


def _r_coerce(items, from_t, to_t):
    """The items of a vector of type from_t, as items of type to_t (as.integer, as.character…)."""
    if from_t == to_t or not items:
        return list(items)
    out = []
    if to_t == "list":
        return [_r_na(from_t) if v is None else v for v in items]
    if from_t == "list":
        for v in items:
            if _r_len(v) != 1 or type(v) is _RList:
                raise _RError(f"'list' object cannot be coerced to type '{to_t}'")
            vt, vi, _n = _r_v(v)
            out.append(_r_coerce(vi, vt, to_t)[0])
        return out
    warned = False
    for v in items:
        if v is None:
            out.append(None)
        elif to_t == "character":
            out.append(_r_item_str(v, from_t))
        elif to_t == "double":
            if from_t == "character":
                d = _r_str_to_dbl(v)
                if d is None and v.strip(" \t\n\r\f\v") not in ("NA", ""):
                    warned = True
                out.append(d)
            else:
                out.append(float(v))
        elif to_t == "integer":
            if from_t == "logical":
                out.append(int(v))
            else:
                d = _r_str_to_dbl(v) if from_t == "character" else v
                if d is None:
                    if from_t == "character" and v.strip(" \t\n\r\f\v") not in ("NA", ""):
                        warned = True
                    out.append(None)
                elif d != d or abs(d) >= 2147483648.0:
                    if d == d:
                        warned = True
                    out.append(None)
                else:
                    out.append(int(d))
        elif to_t == "logical":
            if from_t == "character":
                out.append(True if v in ("TRUE", "true", "T", "True") else False if v in ("FALSE", "false", "F", "False") else None)
            elif from_t == "double" and v != v:
                out.append(None)
            else:
                out.append(v != 0)
        else:
            raise _RError(f"cannot coerce type '{from_t}' to vector of type '{to_t}'")
    if warned:
        _r_warn("NAs introduced by coercion" if from_t == "character" else "NAs introduced by coercion to integer range")
    return out


def _r_str_to_dbl(text):
    """as.numeric() of a string: decimal, hexadecimal, Inf, NaN; None (NA) otherwise."""
    s = text.strip(" \t\n\r\f\v")
    if not s or s == "NA":
        return None
    body = s[1:] if s[0] in "+-" else s
    sign = -1.0 if s[0] == "-" else 1.0
    if body.lower().startswith("0x"):
        try:
            return sign * float(int(body[2:], 16)) if body[2:] and all(c in "0123456789abcdefABCDEF" for c in body[2:]) else None
        except ValueError:
            return None
    if body in ("Inf", "inf", "Infinity", "infinity"):
        return sign * _r_math.inf
    if body == "NaN":
        return _r_math.nan
    if not body or not all(c in "0123456789.eE+-" for c in body) or body[0] in "eE":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _r_item_str(v, type_):
    """as.character() of one item."""
    if type_ == "logical":
        return "TRUE" if v else "FALSE"
    if type_ == "integer":
        return str(v)
    if type_ == "double":
        return _r_dbl_str(v, 15)
    return v


# -- numbers as text --------------------------------------------------------------------------------------
def _r_scientific(x, digits):
    """scientific() of R's format.c: (negative, power of ten, significant digits, rounding widens)."""
    if x == 0:
        return 0, 0, 1, False
    neg = 1 if x < 0 else 0
    r = -x if neg else x
    kp = int(_r_math.floor(_r_math.log10(r))) - digits + 1
    r_prec = _r_fractions.Fraction(r) / _r_fractions.Fraction(10) ** kp if kp >= 0 else _r_fractions.Fraction(r) * 10 ** (-kp)
    if r_prec < 10 ** (digits - 1):
        r_prec *= 10
        kp -= 1
    alpha = round(r_prec)  # half to even, as nearbyintl
    nsig = digits
    for _ in range(digits):
        if alpha % 10 == 0:
            nsig -= 1
            alpha //= 10
        else:
            break
    if nsig == 0 and digits > 0:
        nsig = 1
        kp += 1
    kpower = kp + digits - 1
    rgt = min(max(digits - kpower, 0), _R_KP_MAX)
    fuzz = _r_fractions.Fraction(1, 2 * 10 ** rgt)
    widens = 0 < kpower <= _R_KP_MAX and _r_fractions.Fraction(r) < 10 ** kpower - fuzz
    return neg, kpower, nsig, widens


def _r_format_real(xs, digits=7, nsmall=0):
    """formatReal() of R: the common (width, decimals, exponent digits) of the doubles xs (None: NA); e = 0 for fixed."""
    naflag = nanflag = posinf = neginf = False
    neg = 0
    low = -(10 ** 9)
    rgt = mxl = mxsl = mxns = low
    mnl = 10 ** 9
    for x in xs:
        if x is None:
            naflag = True
        elif x != x:
            nanflag = True
        elif x == _r_math.inf:
            posinf = True
        elif x == -_r_math.inf:
            neginf = True
        else:
            neg_i, kpower, nsig, widens = _r_scientific(x, digits)
            left = kpower + 1
            if widens:
                left -= 1
            sleft = neg_i + (1 if left <= 0 else left)
            right = nsig - left
            if neg_i:
                neg = 1
            rgt, mxl, mnl, mxsl, mxns = max(rgt, right), max(mxl, left), min(mnl, left), max(mxsl, sleft), max(mxns, nsig)
    if mxl != low:
        if mxl < 0:
            mxsl = 1 + neg
        if rgt < 0:
            rgt = 0
        wf = mxsl + rgt + (rgt != 0)
        e = 2 if mxl > 100 or mnl <= -99 else 1
        d = mxns - 1
        w = neg + (d > 0) + d + 4 + e
        if wf <= w:
            e = 0
            if nsmall > rgt:
                rgt = nsmall
                wf = mxsl + rgt + (rgt != 0)
            d, w = rgt, wf
    else:
        w = d = e = 0
    if naflag:
        w = max(w, 2)
    if nanflag or posinf:
        w = max(w, 3)
    if neginf:
        w = max(w, 4)
    return w, d, e


def _r_encode_real(x, w, d, e):
    """encodeReal() of R: one double in the format found by _r_format_real."""
    if x is None:
        text = "NA"
    elif x != x:
        text = "NaN"
    elif x == _r_math.inf:
        text = "Inf"
    elif x == -_r_math.inf:
        text = "-Inf"
    else:
        if x == 0:
            x = 0.0  # R drops the sign of -0
        if e:
            text = ("%#.*e" if d else "%.*e") % (d, x)
        else:
            text = "%.*f" % (d, x)
    return text.rjust(w)


def _r_dbl_str(x, digits=15):
    """A double as as.character() and paste() write it (15 significant digits), or cat (7)."""
    if x is None:
        return "NA"
    w, d, e = _r_format_real([x], digits)
    text = _r_encode_real(x, 0, d, e)
    if e and "." in text:  # EncodeRealDrop0: trailing zeros of the mantissa
        mantissa, exponent = text.split("e")
        text = mantissa.rstrip("0").rstrip(".") + "e" + exponent
    return text


def _r_s(x):
    """A scalar as text (as.character of one value); NA is "NA"."""
    t, items, _names = _r_v(x)
    if not items:
        return ""
    v = items[0]
    if v is None:
        return "NA"
    return _r_item_str(v, t)


def _r_wrap_names(names, n):
    return names if names is not None and len(names) == n else None


def _r_recycle_warn(la, lb, n):
    if la and lb and (n % la or n % lb):
        _r_warn("longer object length is not a multiple of shorter object length")


# -- arithmetic -------------------------------------------------------------------------------------------
_R_EPS = 2.220446049250313e-16


def _r_fmod(x1, x2):
    """myfmod() of R's arithmetic.c: x1 %% x2 for doubles, with the sign of x2."""
    if x2 == 0.0:
        return _r_math.nan
    if abs(x2) * _R_EPS > 1 and _r_math.isfinite(x1) and abs(x1) <= abs(x2):
        return 0.0 if abs(x1) == abs(x2) else x1 + x2 if (x1 < 0 < x2) or (x2 < 0 < x1) else x1
    q = x1 / x2
    if not _r_math.isfinite(q) or not _r_math.isfinite(x1) or not _r_math.isfinite(x2):
        if _r_math.isnan(q) or _r_math.isinf(x1):
            return _r_math.nan
        if _r_math.isinf(x2):
            return x1 if x1 == 0 or (x1 > 0) == (x2 > 0) else x2
    if abs(q) * _R_EPS > 1:
        _r_warn("probable complete loss of accuracy in modulus")
    # R computes in long double (80 bits on x86-64): each step is rounded to 64 bits of mantissa.
    f2 = _r_fractions.Fraction(x2)
    tmp = _r_ld(_r_fractions.Fraction(x1) - _r_ld(_r_math.floor(q) * f2))
    return float(_r_ld(tmp - _r_ld(_r_math.floor(_r_ld(tmp / f2)) * f2)))


def _r_ld(value):
    """A Fraction rounded as a long double of x86-64 holds it: 64 bits of mantissa, to nearest even."""
    if value == 0:
        return value
    a = abs(value)
    e = a.numerator.bit_length() - a.denominator.bit_length()
    if a < _r_fractions.Fraction(2) ** e:
        e -= 1
    scale = _r_fractions.Fraction(2) ** (63 - e)
    r = _r_fractions.Fraction(round(a * scale)) / scale
    return r if value > 0 else -r


def _r_fdivint(x1, x2):
    """myfloor() of R's arithmetic.c: x1 %/% x2 for doubles."""
    q = x1 / x2 if x2 != 0 else (_r_math.copysign(_r_math.inf, x1) * _r_math.copysign(1.0, x2) if x1 != 0 and x1 == x1 else _r_math.nan)
    if x2 == 0.0 or abs(q) * _R_EPS > 1 or not _r_math.isfinite(q):
        return q
    if abs(q) < 1:
        return -1.0 if q < 0 or (x1 < 0 < x2) or (x1 > 0 > x2) else 0.0
    f2 = _r_fractions.Fraction(x2)
    tmp = _r_ld(_r_fractions.Fraction(x1) - _r_ld(_r_math.floor(q) * f2))
    return float(_r_ld(_r_math.floor(q) + _r_math.floor(_r_ld(tmp / f2))))


def _r_fdiv(x, y):
    try:
        return x / y
    except ZeroDivisionError:
        if x != x or x == 0:
            return _r_math.nan
        return _r_math.copysign(_r_math.inf, x) * _r_math.copysign(1.0, y)


def _r_fpow(x, y):
    """R_pow(): x ^ y for doubles."""
    if x == 1.0 or y == 0.0:
        return 1.0
    if x != x or y != y:
        return x + y
    if x == 0.0:
        return 0.0 if y > 0 else _r_math.inf
    if _r_math.isfinite(x) and _r_math.isfinite(y):
        if y == 2.0:
            return x * x
        try:
            return _r_math.pow(x, y)
        except ValueError:
            return _r_math.nan
        except OverflowError:
            return -_r_math.inf if x < 0 and y == int(y) and int(y) % 2 else _r_math.inf
    if not _r_math.isfinite(x):
        if x > 0:
            return 0.0 if y < 0 else _r_math.inf
        if _r_math.isfinite(y) and y == _r_math.floor(y):
            return 0.0 if y < 0 else (x if _r_fmod(y, 2.0) != 0 else -x)
    if not _r_math.isfinite(y) and x >= 0:
        if y > 0:
            return _r_math.inf if x >= 1 else 0.0
        return _r_math.inf if x < 1 else 0.0
    return _r_math.nan


def _r_dbl_op(op, x, y):
    """One operation on two doubles; None is NA. Of NA and NaN, the first gives the result, as R's scalar code does on
    x86-64 (R leaves it unspecified), but for ^ (R_POW returns x + y, which the compiler reverses) and %% (NA)."""
    if x is None or y is None:
        if op == "^":
            if y == 0 or x == 1:
                return 1.0
            return None if y is None or y == y else y
        if op == "%%":
            return _r_math.nan if y == 0 else None
        return None if x is None or x == x else x
    if op == "+":
        return x + y
    if op == "-":
        return x - y
    if op == "*":
        return x * y
    if op == "/":
        return _r_fdiv(x, y)
    if op == "^":
        return _r_fpow(x, y)
    if op == "%%":
        return _r_fmod(x, y)
    return _r_fdivint(x, y)


def _r_int_op(op, x, y, state):
    """One operation on two integers (or logicals); None is NA. An overflow gives NA and one warning."""
    if x is None or y is None:
        return None
    if op == "+":
        r = x + y
    elif op == "-":
        r = x - y
    elif op == "*":
        r = x * y
    elif op == "%%":
        return None if y == 0 else x % y
    else:  # %/%
        return None if y == 0 else x // y
    if r > _R_INT_MAX or r < -_R_INT_MAX:
        state.append(True)
        return None
    return r


def _r_arith(op, a, b):
    """a op b, R's arithmetic: + - * / ^ %% %/% on vectors, recycled."""
    ta, tb = type(a), type(b)
    if ta is float and tb is float and op in ("+", "-", "*"):
        return a + b if op == "+" else a - b if op == "-" else a * b
    at, ai, an = _r_v(a)
    bt, bi, bn = _r_v(b)
    for t in (at, bt):
        if t not in ("logical", "integer", "double", "NULL"):
            raise _RError("non-numeric argument to binary operator")
    la, lb = len(ai), len(bi)
    if at == "NULL" or bt == "NULL":
        la = lb = 0
    integer = op not in ("/", "^") and "double" not in (at, bt)
    rt = "integer" if integer else "double"
    n = max(la, lb) if la and lb else 0
    _r_recycle_warn(la, lb, n)
    if not integer:
        xs = [None if v is None else float(v) for v in ai] if at != "double" else ai
        ys = [None if v is None else float(v) for v in bi] if bt != "double" else bi
        items = [_r_dbl_op(op, xs[i % la], ys[i % lb]) for i in range(n)]
    else:
        xs = [None if v is None else int(v) for v in ai]
        ys = [None if v is None else int(v) for v in bi]
        state = []
        items = [_r_int_op(op, xs[i % la], ys[i % lb], state) for i in range(n)]
        if state:
            _r_warn("NAs produced by integer overflow")
    names = _r_wrap_names(an, n) or _r_wrap_names(bn, n)
    if not n:
        return _RVec(rt, [], None)
    return _r_out(rt, items, names)


def _r_add(a, b):
    return _r_arith("+", a, b)


def _r_subtract(a, b):
    return _r_arith("-", a, b)


def _r_mul(a, b):
    return _r_arith("*", a, b)


def _r_div(a, b):
    return _r_arith("/", a, b)


def _r_pow(a, b):
    return _r_arith("^", a, b)


def _r_mod(a, b):
    return _r_arith("%%", a, b)


def _r_idiv(a, b):
    return _r_arith("%/%", a, b)


def _r_neg(x):
    """-x"""
    t, items, names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError("invalid argument to unary operator")
    rt = "double" if t == "double" else "integer"
    return _r_out(rt, [None if v is None else -v if rt == "double" else -int(v) for v in items], names) if items else _RVec(rt, [], names)


def _r_pos(x):
    """+x"""
    t, items, names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError("invalid argument to unary operator")
    if t == "logical":
        return _r_out("integer", [None if v is None else int(v) for v in items], names) if items else _RVec("integer", [], names)
    return x


# -- comparison and logic ---------------------------------------------------------------------------------
def _r_cmp(op, a, b):
    """a op b for == != < > <= >=: strings when one side is character, numbers otherwise."""
    at, ai, an = _r_v(a)
    bt, bi, bn = _r_v(b)
    for t in (at, bt):
        if t == "closure":
            raise _RError(f"comparison ({op}) is possible only for atomic and list types")
    la, lb = len(ai), len(bi)
    n = max(la, lb) if la and lb else 0
    if not n:
        return _RVec("logical", [], None)
    _r_recycle_warn(la, lb, n)
    if "list" in (at, bt):  # relop.c: the list is coerced to the type of the other operand
        other = bt if at == "list" else at
        if other == "list":
            raise _RError("comparison of these types is not implemented")
        if at == "list":
            ai, at = _r_coerce(ai, "list", other), other
        if bt == "list":
            bi, bt = _r_coerce(bi, "list", other), other
    if "character" in (at, bt):
        xs, ys = _r_coerce(ai, at, "character"), _r_coerce(bi, bt, "character")
    else:
        xs, ys = ai, bi
    items = []
    for i in range(n):
        x, y = xs[i % la], ys[i % lb]
        if x is None or y is None or x != x or y != y:
            items.append(None)
        elif op == "==":
            items.append(x == y)
        elif op == "!=":
            items.append(x != y)
        elif op == "<":
            items.append(x < y)
        elif op == ">":
            items.append(x > y)
        elif op == "<=":
            items.append(x <= y)
        else:
            items.append(x >= y)
    if not n:
        return _RVec("logical", [], None)
    return _r_out("logical", items, _r_wrap_names(an, n) or _r_wrap_names(bn, n))


def _r_eq(a, b):
    return _r_cmp("==", a, b)


def _r_ne(a, b):
    return _r_cmp("!=", a, b)


def _r_lt(a, b):
    return _r_cmp("<", a, b)


def _r_gt(a, b):
    return _r_cmp(">", a, b)


def _r_le(a, b):
    return _r_cmp("<=", a, b)


def _r_ge(a, b):
    return _r_cmp(">=", a, b)


def _r_lgl_items(x, what):
    t, items, names = _r_v(x)
    if t not in ("logical", "integer", "double", "NULL"):
        raise _RError("operations are possible only for numeric, logical or complex types")
    if t == "logical":
        return items, names
    return [None if v is None or v != v else v != 0 for v in items], names


def _r_logic(op, a, b):
    """a & b, a | b, on vectors (NA: FALSE & NA is FALSE, TRUE | NA is TRUE)."""
    xs, an = _r_lgl_items(a, op)
    ys, bn = _r_lgl_items(b, op)
    la, lb = len(xs), len(ys)
    n = max(la, lb) if la and lb else 0
    _r_recycle_warn(la, lb, n)
    items = []
    for i in range(n):
        x, y = xs[i % la], ys[i % lb]
        if op == "&":
            items.append(False if x is False or y is False else None if x is None or y is None else True)
        else:
            items.append(True if x is True or y is True else None if x is None or y is None else False)
    if not n:
        return _RVec("logical", [], None)
    return _r_out("logical", items, _r_wrap_names(an, n) or _r_wrap_names(bn, n))


def _r_and_v(a, b):
    return _r_logic("&", a, b)


def _r_or_v(a, b):
    return _r_logic("|", a, b)


def _r_not(x):
    """!x"""
    t, items, names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError("invalid argument type")
    if t == "logical":
        out = [None if v is None else not v for v in items]
    else:
        out = [None if v is None or v != v else v == 0 for v in items]
    return _r_out("logical", out, names) if out else _RVec("logical", [], names)


def _r_lgl1(x, side, op):
    """The value of one side of && or ||: TRUE, FALSE or None (NA)."""
    if type(x) is bool:
        return x
    t, items, _names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError(f"invalid '{side}' type in 'x {op} y'")
    if len(items) != 1:
        if not items:
            return None
        raise _RError(f"'length = {len(items)}' in coercion to 'logical(1)'")
    v = items[0]
    if v is None or v != v:
        return None
    return bool(v)


def _r_and(a, b):
    """a && b; b is a function (R does not evaluate it when a is FALSE)."""
    x = _r_lgl1(a, "x", "&&")
    if x is False:
        return False
    y = _r_lgl1(b(), "y", "&&")
    if x is True:
        return _NA if y is None else y
    return False if y is False else _NA


def _r_or(a, b):
    """a || b; b is a function (R does not evaluate it when a is TRUE)."""
    x = _r_lgl1(a, "x", "||")
    if x is True:
        return True
    y = _r_lgl1(b(), "y", "||")
    if x is False:
        return _NA if y is None else y
    return True if y is True else _NA


def _r_if(x):
    """The test of if and while: one TRUE or FALSE, as R requires it."""
    if type(x) is bool:
        return x
    t, items, _names = _r_v(x)
    if len(items) != 1:
        if not items:
            raise _RError("argument is of length zero")
        raise _RError("the condition has length > 1")
    v = items[0]
    if t == "list" or t == "character" and v not in ("TRUE", "true", "T", "True", "FALSE", "false", "F", "False", None):
        raise _RError("argument is not interpretable as logical")
    if v is None:
        raise _RError("missing value where TRUE/FALSE needed")
    if t == "character":
        return v in ("TRUE", "true", "T", "True")
    if v != v:
        raise _RError("argument is not interpretable as logical")
    return bool(v)


def _r_xor(a, b):
    return _r_and_v(_r_or_v(a, b), _r_not(_r_and_v(a, b)))


def _r_isTRUE(x):
    return type(x) is bool and x or type(x) is _RVec and x.type == "logical" and len(x.items) == 1 and x.items[0] is True


def _r_isFALSE(x):
    return type(x) is bool and not x or type(x) is _RVec and x.type == "logical" and len(x.items) == 1 and x.items[0] is False


# -- vectors ----------------------------------------------------------------------------------------------
def _r_pairs(args, kw):
    """The arguments of c(), list() or `...`: (name or None, value) in order."""
    out = [(a.name, a.value) if type(a) is _RArg else (None, a) for a in args]
    out.extend(kw.items())
    return out


def _r_sub_names(tag, names, k):
    """The names an argument gives in c() and unlist(): a.x, a1, a2…"""
    if tag:
        if names is not None:
            return [f"{tag}.{nm}" if nm else (tag if k == 1 else f"{tag}{i + 1}") for i, nm in enumerate(names)]
        return [tag] if k == 1 else [f"{tag}{i + 1}" for i in range(k)]
    return list(names) if names is not None else [""] * k


def _r_combine(pairs):
    rt = "NULL"
    for _name, v in pairs:
        t = _r_typeof(v)
        if t == "closure":
            rt = "list"
        else:
            rt = _r_higher(rt, t)
    if rt == "NULL":
        return None
    named = any(n for n, _v in pairs)
    parts = []
    for name, v in pairs:
        if callable(v) and type(v) not in (_RVec, _RList):
            parts.append((name, "list", [v], None))
            continue
        t, items, nms = _r_v(v)
        if t == "NULL":
            continue
        named = named or nms is not None
        parts.append((name, t, items, nms))
    items, names = [], []
    for name, t, its, nms in parts:
        items += _r_coerce(its, t, rt) if t != rt else list(its)
        if named:
            names += _r_sub_names(name, nms, len(its))
    return _r_out(rt, items, names if named else None) if rt != "list" else _RList(items, names if named else None)


def _r_c(*args, **kw):
    """c(…)"""
    return _r_combine(_r_pairs(args, kw))


def _r_list(*args, **kw):
    """list(…)"""
    pairs = _r_pairs(args, kw)
    names = [n or "" for n, _v in pairs] if any(n for n, _v in pairs) else None
    return _RList([v for _n, v in pairs], names)


def _r_vector(mode="logical", length=0):
    n = _r_count(length, "vector")
    if mode == "list":
        return _RList([None] * n)
    zero = {"logical": False, "integer": 0, "numeric": 0.0, "double": 0.0, "character": ""}.get(mode)
    if zero is None:
        raise _RError(f"vector: cannot make a vector of mode '{mode}'.")
    return _r_out("double" if mode == "numeric" else mode, [zero] * n)


def _r_numeric(length=0):
    return _r_vector("double", length)


def _r_integer(length=0):
    return _r_vector("integer", length)


def _r_character(length=0):
    return _r_vector("character", length)


def _r_logical(length=0):
    return _r_vector("logical", length)


def _r_count(x, what):
    """A length given as an argument: one number, not negative."""
    t, items, _names = _r_v(x)
    if len(items) != 1 or t not in ("logical", "integer", "double") or items[0] is None or items[0] != items[0] or items[0] < 0:
        raise _RError(f"invalid '{'length' if what == 'vector' else 'length.out'}' argument" if what != "seq_len" else
                      "argument of length 0" if not items else "argument must be coercible to non-negative integer")
    return int(items[0])


def _r_length(x):
    """length(x)"""
    return _r_len(x)


def _r_names(x):
    """names(x)"""
    if type(x) in (_RVec, _RList) and x.names is not None:
        return _r_out("character", list(x.names))
    return None


def _r_set_names(x, value):
    """names(x) <- value"""
    t, items, _names = _r_v(x)
    if t == "NULL":
        if value is None:
            return None
        raise _RError("attempt to set an attribute on NULL")
    if value is None:
        return _RList(items, None) if t == "list" else _r_out(t, list(items), None) if items else _RVec(t, [], None)
    vt, vi, _vn = _r_v(value)
    names = _r_coerce(vi, vt, "character")
    if len(names) > len(items):
        raise _RError(f"'names' attribute [{len(names)}] must be the same length as the vector [{len(items)}]")
    names += [None] * (len(items) - len(names))
    return _RList(list(items), names) if t == "list" else _RVec(t, list(items), names)


def _r_setNames(object=None, nm=None):
    return _r_set_names(object, nm)


def _r_unname(obj):
    return _r_set_names(obj, None) if type(obj) in (_RVec, _RList) else obj


def _r_colon(a, b):
    """a:b"""
    for side in (a, b):
        t, items, _n = _r_v(side)
        if not items:
            raise _RError("argument of length 0")
        if t not in ("logical", "integer", "double"):
            raise _RError("NA/NaN argument")
        if len(items) > 1:
            _r_warn(f"numerical expression has {len(items)} elements: only the first used")
    n1, n2 = _r_v(a)[1][0], _r_v(b)[1][0]
    if n1 is None or n2 is None or n1 != n1 or n2 != n2:
        raise _RError("NA/NaN argument")
    n1, n2 = float(n1), float(n2)
    n = int(_r_math.floor(abs(n2 - n1) + 1e-10)) + 1
    use_int = n1 == int(n1) and -_R_INT_MAX <= n1 <= _R_INT_MAX
    if use_int:
        r = n1 + (n - 1 if n1 <= n2 else -(n - 1))
        use_int = -_R_INT_MAX <= r <= _R_INT_MAX
    if use_int:
        start = int(n1)
        items = list(range(start, start + n)) if n1 <= n2 else list(range(start, start - n, -1))
        return _r_out("integer", items)
    items = [n1 + i for i in range(n)] if n1 <= n2 else [n1 - i for i in range(n)]
    return _r_out("double", items)


def _r_seq_len(length_out):
    """seq_len(n): the first item of n (a warning when n has another length), as a whole number not negative."""
    t, items, _n = _r_v(length_out)
    bad = "argument must be coercible to non-negative integer"
    if t not in ("logical", "integer", "double", "character", "NULL"):
        raise _RError(bad)
    if len(items) != 1:
        _r_warn("first element used of 'length.out' argument")
    if not items:
        raise _RError(bad)
    v = _r_coerce(items[:1], t, "double")[0] if t == "character" else items[0]
    if v is None or v != v or v < 0 or v >= 2147483648.0:
        raise _RError(bad)
    return _r_out("integer", list(range(1, int(v) + 1)))


def _r_seq_along(along_with):
    """seq_along(x)"""
    return _r_out("integer", list(range(1, _r_len(along_with) + 1)))


def _r_num1(x, what):
    t, items, _n = _r_v(x)
    if len(items) != 1 or t not in ("logical", "integer", "double") or items[0] is None:
        raise _RError(f"'{what}' must be of length 1")
    return items[0], t


def _r_seq(from_=_R_MISSING, to=_R_MISSING, by=_R_MISSING, length_out=_R_MISSING, along_with=_R_MISSING):
    """seq(from, to, by, length.out, along.with): the forms of seq.default."""
    if along_with is not _R_MISSING:
        return _r_seq_along(along_with)
    if from_ is not _R_MISSING and to is _R_MISSING and by is _R_MISSING and length_out is _R_MISSING:
        if _r_len(from_) == 1 and _r_typeof(from_) in ("integer", "double"):
            return _r_colon(1, from_)
        return _r_seq_along(from_)
    if length_out is not _R_MISSING:
        n = _r_count(length_out, "seq")
        if from_ is _R_MISSING and to is _R_MISSING:
            return _r_seq_len(n)
        f = float(_r_num1(from_, "from")[0]) if from_ is not _R_MISSING else None
        t = float(_r_num1(to, "to")[0]) if to is not _R_MISSING else None
        if by is not _R_MISSING:
            step = float(_r_num1(by, "by")[0])
            if f is None:
                f = t - (n - 1) * step
            return _r_out("double", [f + i * step for i in range(n)])
        if f is None:
            f = t - (n - 1)
        if t is None:
            return _r_out("double" if from_ is _R_MISSING or _r_typeof(from_) == "double" else "integer",
                          [f + i for i in range(n)] if _r_typeof(from_) == "double" else [int(f) + i for i in range(n)])
        if n > 2:
            if f == t:
                return _r_out("double", [f] * n)
            n1 = n - 1
            return _r_out("double", [f] + [f + i * ((t - f) / n1) for i in range(1, n1)] + [t])
        return _r_out("double", [f, t][:n])
    f, ft = _r_num1(from_, "from") if from_ is not _R_MISSING else (1, "double")
    t, tt = _r_num1(to, "to") if to is not _R_MISSING else (1, "double")
    if by is _R_MISSING:
        return _r_colon(from_ if from_ is not _R_MISSING else 1.0, to if to is not _R_MISSING else 1.0)
    b, bt = _r_num1(by, "by")
    integer = ft != "double" and tt != "double"  # to - from is an integer
    delta = t - f
    if delta == 0 and t == 0:
        return to
    if b == 0:
        if delta == 0:
            return from_
        raise _RError("invalid '(to - from)/by' in seq(.)")
    n = delta / b
    if n < 0:
        raise _RError("wrong sign in 'by' argument")
    if n > _R_INT_MAX:
        raise _RError("'by' argument is much too small")
    dd = abs(delta) / max(abs(t), abs(f))
    if dd < 100 * _R_EPS:
        return from_
    if integer:
        count = int(n)
        if bt != "double":
            return _r_out("integer", [int(f) + i * int(b) for i in range(count + 1)])
        return _r_out("double", [float(i) * b + f for i in range(count + 1)])
    count = int(n + 1e-10)
    xs = [float(f) + float(i) * b for i in range(count + 1)]
    xs = [min(x, t) for x in xs] if b > 0 else [max(x, t) for x in xs]
    return _r_out("double", xs)


def _r_rep(x, times=_R_MISSING, each=_R_MISSING, length_out=_R_MISSING):
    """rep(x, times, each, length.out)"""
    t, items, names = _r_v(x)
    idx = list(range(len(items)))
    if each is not _R_MISSING:
        e = _r_count(each, "rep")
        idx = [i for i in idx for _ in range(e)]
    if length_out is not _R_MISSING and type(length_out) is not _RNA:
        n = _r_count(length_out, "rep")
        idx = [idx[k % len(idx)] for k in range(n)] if idx else []
    elif times is not _R_MISSING:
        tt, ti, _tn = _r_v(times)
        counts = [int(v) if v is not None else -1 for v in ti]
        if any(c < 0 for c in counts):
            raise _RError("invalid 'times' argument")
        if len(counts) == 1:
            idx = idx * counts[0]
        elif len(counts) == len(idx):
            idx = [i for i, c in zip(idx, counts) for _ in range(c)]
        else:
            raise _RError("invalid 'times' argument")
    out = [items[i] for i in idx]
    nm = [names[i] for i in idx] if names is not None else None
    if t == "list":
        return _RList(out, nm)
    if t == "NULL":
        return None
    return _r_out(t, out, nm) if out else _RVec(t, [], nm)


def _r_callable(f, name=None):
    """The function a call reaches: R looks for a *function* of that name, so a variable that holds another value is not
    called (R then finds no function: the subset refuses a function of the program with that name)."""
    if callable(f) and type(f) not in (_RVec, _RList):
        return f
    raise _RError(f'could not find function "{name}"' if name else "attempt to apply non-function")


def _r_rep_len(x, length_out):
    """rep_len(x, length.out)"""
    return _r_rep(x, length_out=length_out)


def _r_rev(x):
    """rev(x)"""
    t, items, names = _r_v(x)
    if t == "list":
        return _RList(items[::-1], names[::-1] if names is not None else None)
    if t == "NULL":
        return None
    return _r_out(t, items[::-1], names[::-1] if names is not None else None) if items else x


def _r_iter(x):
    """The values a for loop goes through: the items of a vector (as values of length 1) or the elements of a list."""
    t = type(x)
    if t is float or t is int or t is str or t is bool:
        return (x,)
    if t is _RVec:
        if x.type == "double" or None in x.items:
            na = _r_na(x.type)
            return [na if v is None else v for v in x.items]
        return x.items
    if t is _RList:
        return list(x.items)
    if x is None:
        return ()
    if t is _RNA:
        return (x,)
    raise _RError("invalid for() loop sequence")


# -- indexing ---------------------------------------------------------------------------------------------
def _r_positions(n, index, names, assign=False):
    """The positions (from 0; None for NA) that an index selects in a vector of length n; with assign, the names of the
    positions a character index adds."""
    t, items, _inames = _r_v(index)
    if t == "logical":
        m = max(n, len(items)) if items else 0
        out = []
        for i in range(m):
            v = items[i % len(items)]
            if v is None:
                out.append(None)
            elif v:
                out.append(i)
        return out, {}
    if t in ("integer", "double"):
        ints = []
        pos = neg = na = False
        for v in items:
            if v is None or v != v:
                na = True
                ints.append(None)
                continue
            if abs(v) >= 2 ** 52:
                raise _RError("subscript too large")
            k = int(v)
            pos = pos or k > 0
            neg = neg or k < 0
            ints.append(k)
        if neg:
            if pos or na:
                raise _RError("can't mix positive and negative subscripts")
            drop = {-k - 1 for k in ints if k}
            return [i for i in range(n) if i not in drop], {}
        return [None if k is None else k - 1 for k in ints if k != 0], {}
    if t == "character":
        lookup = {}
        for i, nm in enumerate(names or ()):
            if nm is not None and nm != "" and nm not in lookup:
                lookup[nm] = i
        out, added = [], {}
        for v in items:
            if v is not None and v in lookup:
                out.append(lookup[v])
            elif assign:
                p = n + len(added)
                added[p] = v
                if v is not None:
                    lookup[v] = p
                out.append(p)
            else:
                out.append(None)
        return out, added
    if t == "NULL":
        return [], {}
    raise _RError(f"invalid subscript type '{t}'")


def _r_index(x, *index):
    """x[i]"""
    if not index:
        return x
    if len(index) > 1:
        raise _RError("incorrect number of dimensions")
    t, items, names = _r_v(x) if not callable(x) or type(x) in (_RVec, _RList) else ("closure", None, None)
    if t == "closure":
        raise _RError("object of type 'closure' is not subsettable")
    if t == "NULL":
        return None
    n = len(items)
    pos, _added = _r_positions(n, index[0], names)
    out = [items[p] if p is not None and p < n else None for p in pos]
    by_name = _r_typeof(index[0]) == "character"
    nm = None
    if names is not None:
        nm = [names[p] if p is not None and p < n else ("" if t == "list" and p is not None else None) for p in pos]
    elif by_name:
        nm = [None] * len(pos)
    if t == "list":
        return _RList(out, nm)
    return _r_out(t, out, nm) if out else _RVec(t, [], nm)


def _r_get2(x, index):
    """x[[i]]"""
    if x is None:
        return None
    t, items, names = _r_v(x)
    it, ii, _n = _r_v(index)
    if len(ii) != 1:
        if not ii:
            raise _RError("attempt to select less than one element in get1index")
        raise _RError("subscript out of bounds" if t == "list" else "attempt to select more than one element in vectorIndex")
    v = ii[0]
    if it == "character":
        if v is not None and names is not None and v in names:
            el = items[names.index(v)]
        elif t == "list":
            return None
        else:
            raise _RError("subscript out of bounds")
    elif it in ("logical", "integer", "double"):
        if v is None or v != v:
            if t == "list":
                return None
            return _r_na(t)
        k = int(v)
        if k < 0:
            if len(items) == 2 and -k <= 2:
                el = items[1 if k == -1 else 0]
            else:
                raise _RError(f"invalid negative subscript in get1index <{'real' if it == 'double' else it}>")
        elif k == 0:
            raise _RError(f"attempt to select less than one element in get1index <{'real' if it == 'double' else it}>")
        elif k > len(items):
            raise _RError("subscript out of bounds")
        else:
            el = items[k - 1]
    else:
        raise _RError(f"invalid subscript type '{it}'")
    if t == "list":
        return el
    return _r_na(t) if el is None else el


def _r_dollar(x, name):
    """x$name: exact name, else the only name that starts with it."""
    if x is None:
        return None
    t = type(x)
    if t is _RList:
        names = x.names or []
        if name in names:
            return x.items[names.index(name)]
        found = [i for i, nm in enumerate(names) if nm and nm.startswith(name)]
        return x.items[found[0]] if len(found) == 1 else None
    if t is _RError or t is _RWarning:
        return x.message if name == "message" else None
    raise _RError("$ operator is invalid for atomic vectors")


def _r_set_index(x, index, value):
    """x[i] <- value: a new vector (R copies; the old value stays as it was for whoever still has it)."""
    xt, xi, xn = _r_v(x) if not callable(x) or type(x) in (_RVec, _RList) else ("closure", None, None)
    if xt == "closure":
        raise _RError("object of type 'closure' is not subsettable")
    vt, vi, _vn = _r_v(value) if not callable(value) or type(value) in (_RVec, _RList) else ("list", [value], None)
    n = len(xi)
    pos, added = _r_positions(n, index, xn, assign=True)
    if xt == "list" and vt == "NULL":
        drop = {p for p in pos if p is not None and p < n}
        keep = [i for i in range(n) if i not in drop]
        return _RList([xi[i] for i in keep], [xn[i] for i in keep] if xn is not None else None)
    rt = "list" if "list" in (xt, vt) else (vt if xt == "NULL" else _r_higher(xt, vt))
    if vt == "NULL" or not vi:
        if pos:
            raise _RError("replacement has length zero")
        return x
    vals = _r_coerce(vi, vt, rt) if vt != rt else vi
    if len(pos) % len(vals):
        _r_warn("number of items to replace is not a multiple of replacement length")
    if None in pos and len(vals) > 1:
        raise _RError("NAs are not allowed in subscripted assignments")
    items = _r_coerce(xi, xt, rt) if xt not in (rt, "NULL") else list(xi)
    names = list(xn) if xn is not None else None
    for k, p in enumerate(pos):
        if p is None:
            continue
        while p >= len(items):
            items.append(None)
            if names is not None:
                names.append("")
        items[p] = vals[k % len(vals)]
    if added:
        if names is None:
            names = [""] * len(items)
        for p, nm in added.items():
            names[p] = nm
    if rt == "list":
        return _RList(items, names)
    return _r_out(rt, items, names)


def _r_set2(x, index, value):
    """x[[i]] <- value"""
    xt = _r_typeof(x) if not callable(x) or type(x) in (_RVec, _RList) else "closure"
    if xt == "closure":
        raise _RError("object of type 'closure' is not subsettable")
    it, ii, _n = _r_v(index)
    if len(ii) != 1:
        raise _RError("[[ ]] with missing subscript" if not ii else "[[ ]] subscript out of bounds")
    plain = type(value) not in (_RList,) and not (callable(value) and type(value) is not _RVec)
    if xt != "list" and plain and value is not None and xt != "NULL":
        if _r_len(value) != 1:
            raise _RError("replacement has length zero" if not _r_len(value) else "more elements supplied than there are to replace")
        return _r_set_index(x, index, value)
    if xt != "list" and xt != "NULL" and value is None:
        raise _RError("replacement has length zero" if xt != "NULL" else "more elements supplied than there are to replace")
    xt2, xi, xn = _r_v(x)
    items = list(xi) if xt2 == "list" else _r_coerce(xi, xt2, "list")
    names = list(xn) if xn is not None else None
    v = ii[0]
    if it == "character":
        p = names.index(v) if names is not None and v in names else None
        if p is None:
            if value is None:
                return _RList(items, names)
            p = len(items)
            items.append(None)
            names = (names or [""] * p) + [v]
    else:
        if v is None:
            raise _RError("[[ ]] subscript out of bounds")
        p = int(v) - 1
        if p < 0:
            raise _RError("[[ ]] with missing subscript" if p == -1 else "invalid negative subscript in get1index <real>")
        if p >= len(items):
            if value is None:
                return _RList(items, names)
            while p >= len(items):
                items.append(None)
                if names is not None:
                    names.append("")
    if value is None:
        del items[p]
        if names is not None:
            del names[p]
    else:
        items[p] = value
    return _RList(items, names)


def _r_set_dollar(x, name, value):
    """x$name <- value"""
    t = type(x)
    if x is not None and t is not _RList:
        if t in (_RVec, bool, int, float, str, _RNA):
            _r_warn("Coercing LHS to a list")
            xt, xi, xn = _r_v(x)
            x = _RList(_r_coerce(xi, xt, "list"), xn)
        else:
            raise _RError("invalid type/length (closure/1) in vector allocation")
    return _r_set2(x, name, value)


# -- text of values ---------------------------------------------------------------------------------------
_R_RESERVED = frozenset({"if", "else", "repeat", "while", "function", "for", "next", "break", "TRUE", "FALSE", "NULL", "Inf", "NaN",
                         "NA", "NA_integer_", "NA_real_", "NA_character_", "in"})
_R_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r", "\a": "\\a", "\b": "\\b", "\f": "\\f", "\v": "\\v"}


def _r_char_width(c):
    if _r_unicodedata.combining(c) or _r_unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if _r_unicodedata.east_asian_width(c) in ("W", "F") else 1


def _r_width(text):
    """The number of columns a string takes (wide characters take two), as R pads them."""
    if text.isascii():
        return len(text)
    return sum(_r_char_width(c) for c in text)


def _r_quote(text):
    """A string as print() writes it: between quotes, with its escapes."""
    out = []
    for c in text:
        if c in _R_ESCAPES:
            out.append(_R_ESCAPES[c])
        elif ord(c) < 32 or ord(c) == 127:
            out.append(f"\\{ord(c):03o}")
        elif not c.isprintable() and ord(c) > 127:
            out.append(f"\\u{ord(c):04x}" if ord(c) < 0x10000 else f"\\U{ord(c):08x}")
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


def _r_syntactic(name):
    if not name or name in _R_RESERVED:
        return False
    if not (name[0].isalpha() or name[0] == "." and not (len(name) > 1 and name[1].isdigit())):
        return False
    return all(c.isalnum() or c in "._" for c in name)


def _r_pad(text, width, left=False):
    gap = width - _r_width(text)
    if gap <= 0:
        return text
    return text + " " * gap if left else " " * gap + text


def _r_format_items(t, items, quote=True, digits=7, nsmall=0):
    """The text of each item of a vector, in the common format print() and format() use, and the common width."""
    if t == "double":
        w, d, e = _r_format_real(items, digits, nsmall)
        return [_r_encode_real(v, w, d, e) for v in items], w
    if t == "logical":
        out = ["NA" if v is None else "TRUE" if v else "FALSE" for v in items]
    elif t == "integer":
        out = ["NA" if v is None else str(v) for v in items]
    else:
        out = ["NA" if v is None else (_r_quote(v) if quote else v) for v in items]
    return out, max((_r_width(s) for s in out), default=0)


_R_EMPTY = {"logical": "logical(0)", "integer": "integer(0)", "double": "numeric(0)", "character": "character(0)"}


def _r_print_vector(t, items, names, quote=True, digits=7, out=None):
    write = out.append
    n = len(items)
    if not n:
        write(("named " if names is not None else "") + _R_EMPTY[t])
        return
    strs, w = _r_format_items(t, items, quote, digits)
    left = t == "character" and names is None
    if names is None:
        labwidth = len(str(n)) + 2
        line = "[1]".rjust(labwidth)
        width = labwidth
        for i, text in enumerate(strs):
            if i > 0 and width + w + 1 > 80:
                write(line)
                line = f"[{i + 1}]".rjust(labwidth)
                width = labwidth
            line += " " + _r_pad(text, w, left)
            width += w + 1
        write(line)
        return
    labels = ["<NA>" if nm is None else nm for nm in names]
    w = max(w, max(_r_width(nm) for nm in labels))
    per = max(80 // (w + 1), 1)
    for start in range(0, n, per):
        write("".join(_r_pad(nm, w) + " " for nm in labels[start:start + per]))
        write("".join(_r_pad(text, w) + " " for text in strs[start:start + per]))


def _r_print_value(x, tag, out, digits=7, quote=True):
    if x is None:
        out.append("NULL")
        return
    t = type(x)
    if t is _RList:
        n = len(x.items)
        if not n:
            out.append("list()" if x.names is None else "named list()")
            return
        for i, item in enumerate(x.items):
            if i > 0:
                out.append("")
            nm = x.names[i] if x.names is not None else ""
            if nm is None:
                sub = f"{tag}$<NA>"
            elif nm:
                sub = f"{tag}${nm}" if _r_syntactic(nm) else f"{tag}$`{nm}`"
            else:
                sub = f"{tag}[[{i + 1}]]"
            out.append(sub)
            _r_print_value(item, sub, out, digits, quote)
        out.append("")
        return
    if t is _RError or t is _RWarning:
        kind = "simpleError" if t is _RError else "simpleWarning"
        out.append(f"<{kind}: {x.message}>")
        return
    if callable(x) and t is not _RVec:
        raise _RError("l'affichage d'une fonction n'est pas pris en charge par la traduction")
    vt, items, names = _r_v(x)
    _r_print_vector(vt, items, names, quote, digits, out)


def _r_print(x, digits=None, quote=True):
    """print(x): its text as R writes it, then x (invisible)."""
    out = []
    _r_print_value(x, "", out, 7 if digits is None else _r_count(digits, "digits"), quote is not False)
    _r_sys.stdout.write("\n".join(out) + "\n")
    return x


def _r_cat_item(v, t):
    if v is None:
        return "NA"
    if t == "double":
        return _r_dbl_str(v, 7)
    return _r_item_str(v, t)


def _r_cat(*args, sep=" ", fill=False, file=None):
    """cat(…, sep = " ", fill = FALSE): the items without quotes, doubles with 7 significant digits.

    As R's do_cat: a separator before each argument but the first that is not NULL (even an empty one), and between
    the items of an argument; the separators are taken in turn from sep."""
    st, seps, _sn = _r_v(sep)
    if st != "character":
        raise _RError("invalid separator")
    seps = ["NA" if v is None else v for v in seps] or [""]
    out = []
    count = [0]

    def separator():
        out.append(seps[count[0] % len(seps)])
        count[0] += 1

    items_written = False
    for k, a in enumerate(args, 1):
        if type(a) is _RArg:
            a = a.value
        if a is None:
            continue
        if type(a) is _RList and a.items:
            raise _RError(f"argument {k} (type 'list') cannot be handled by 'cat'")
        if callable(a) and type(a) not in (_RVec, _RList):
            raise _RError(f"argument {k} (type 'closure') cannot be handled by 'cat'")
        if k != 1:
            separator()
        t, items, _names = _r_v(a)
        for i, v in enumerate(items):
            if i:
                separator()
            out.append(_r_cat_item(v, t))
            items_written = True
    text = "".join(out)
    if _r_isTRUE(fill) and items_written and not text.endswith("\n"):
        text += "\n"
    (file or _r_sys.stdout).write(text)
    return None


def _r_stderr():
    return _r_sys.stderr


def _r_stdout():
    return _r_sys.stdout


def _r_as_strings(x, k=1, what="paste"):
    if callable(x) and type(x) not in (_RVec, _RList):
        raise _RError("cannot coerce type 'closure' to vector of type 'character'")
    t, items, _names = _r_v(x)
    if t == "list":
        out = []
        for el in items:
            et, ei, _en = _r_v(el)
            if len(ei) != 1 or et == "list":
                raise _RError("paste() d'une liste dont un élément n'est pas une valeur simple : non pris en charge par la traduction")
            out.append("NA" if ei[0] is None else _r_item_str(ei[0], et))
        return out
    return ["NA" if v is None else _r_item_str(v, t) for v in items]


def _r_string1(x, what):
    t, items, _n = _r_v(x)
    if t != "character" or len(items) != 1 or items[0] is None:
        raise _RError(f"invalid {what} argument")
    return items[0]


def _r_paste(*args, sep=" ", collapse=None):
    """paste(…, sep = " ", collapse = NULL)"""
    vectors = [_r_as_strings(a.value if type(a) is _RArg else a) for a in args]
    separator = _r_string1(sep, "separator")
    n = max((len(v) for v in vectors), default=0)
    if n == 0:
        result = []
    else:
        vectors = [v or [""] for v in vectors]
        result = [separator.join(v[i % len(v)] for v in vectors) for i in range(n)]
    if collapse is not None:
        return _r_string1(collapse, "'collapse'").join(result)
    return _r_out("character", result) if result else _RVec("character", [], None)


def _r_paste0(*args, collapse=None):
    """paste0(…, collapse = NULL)"""
    return _r_paste(*args, sep="", collapse=collapse)


def _r_toString(x, collapse=", "):
    return _r_paste(x, collapse=collapse)


def _r_big_mark(text, mark):
    if not mark:
        return text
    sign = "-" if text.startswith("-") else ""
    body = text.lstrip(" -")
    lead = text[:len(text) - len(text.lstrip(" "))]
    whole, dot, frac = body.partition(".")
    if not whole.isdigit():
        return text
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    return lead + sign + mark.join(groups) + dot + frac


def _r_format(x, trim=False, digits=None, nsmall=0, justify="left", width=None, big_mark=""):
    """format(x, trim, digits, nsmall, justify, width, big.mark): the items in a common format, as text."""
    t, items, names = _r_v(x)
    if t == "NULL":
        return "NULL"
    if t == "list" or callable(x) and type(x) not in (_RVec, _RList):
        raise _RError("format() d'une liste : non pris en charge par la traduction")
    small = _r_count(nsmall, "nsmall") if nsmall else 0
    mark = _r_string1(big_mark, "big.mark") if big_mark != "" else ""
    if t == "character":
        strs = ["NA" if v is None else v for v in items]
        w = max([_r_width(v) for v in strs] + [int(_r_num1(width, "width")[0]) if width is not None else 0])
        how = _r_string1(justify, "justify") if justify != "left" else "left"
        if how == "left":
            strs = [_r_pad(v, w, True) for v in strs]
        elif how == "right":
            strs = [_r_pad(v, w) for v in strs]
        elif how == "centre":
            strs = [" " * ((w - _r_width(v)) // 2) + v + " " * (w - _r_width(v) - (w - _r_width(v)) // 2) for v in strs]
        return _r_out("character", strs, names) if strs else _RVec("character", [], names)
    strs, w = _r_format_items(t, items, False, 7 if digits is None else _r_count(digits, "digits"), small)
    if t != "double":
        strs = [_r_pad(v, w) for v in strs]
    if mark:
        strs = [_r_big_mark(v.strip(), mark) for v in strs]
        w = max(_r_width(v) for v in strs) if strs else 0
        strs = [_r_pad(v, w) for v in strs]
    if _r_isTRUE(trim):
        strs = [v.strip() for v in strs]
    if width is not None:
        least = int(_r_num1(width, "width")[0])
        strs = [_r_pad(v, least) for v in strs]
    return _r_out("character", strs, names) if strs else _RVec("character", [], names)


def _r_formatC(x, width=0, digits=None, format=None, flag="", big_mark=""):
    """formatC(x, width, digits, format, flag, big.mark): each item with C's printf."""
    t, items, names = _r_v(x)
    w = int(_r_num1(width, "width")[0])
    fl = _r_string1(flag, "flag") if flag != "" else ""
    mark = _r_string1(big_mark, "big.mark") if big_mark != "" else ""
    conv = _r_string1(format, "format") if format is not None else {"integer": "d", "logical": "d", "double": "g", "character": "s"}[t]
    out = []
    for v in items:
        if v is None:
            text = "NA"
        elif conv == "s":
            text = v if t == "character" else _r_item_str(v, t)
        elif t == "character":
            raise _RError("unsupported type ")
        elif conv == "d":
            text = "%d" % round(v) if t == "double" else "%d" % int(v)
        elif v != v or v in (_r_math.inf, -_r_math.inf):
            text = "NaN" if v != v else "Inf" if v > 0 else "-Inf"
        else:
            spec = "%" + ("." + str(int(_r_num1(digits, "digits")[0])) if digits is not None else "") + conv
            text = spec % float(v)
        if mark and conv in ("d", "f"):
            text = _r_big_mark(text, mark)
        if "0" in fl and "-" not in fl and v is not None and conv != "s":
            sign = "-" if text.startswith("-") else ("+" if "+" in fl else " " if " " in fl else "")
            body = text.lstrip("-")
            text = sign + body.rjust(max(w - len(sign), 0), "0")
        else:
            if "+" in fl and v is not None and conv != "s" and not text.startswith("-"):
                text = "+" + text
            elif " " in fl and v is not None and conv != "s" and not text.startswith("-"):
                text = " " + text
            text = _r_pad(text, abs(w), left="-" in fl or w < 0)
        out.append(text)
    return _r_out("character", out, names) if out else _RVec("character", [], names)


def _r_sprintf_one(spec, conv, value, t):
    """One conversion of sprintf(): spec is the % and its flags, width and precision."""
    if t == "logical" and conv in "xXo":
        raise _RError(f"invalid format '{spec}{conv}'; use format %d or %i for logical objects")
    if value is None or t == "double" and value != value or t == "double" and value in (_r_math.inf, -_r_math.inf):
        # NA, NaN, Inf: written with %s, in the width of the format (its precision and its 0 flag left out)
        text = "NA" if value is None else "NaN" if value != value else "Inf" if value > 0 else "-Inf"
        if conv == "s":
            return _r_sprintf_s(spec, text)
        if value is not None and value > 0 and "+" in spec and value == value:
            text = "+" + text
        flags = spec[1:len(spec) - len(spec[1:].lstrip("-+ 0#"))]
        width = spec[1 + len(flags):].split(".")[0]
        return text.ljust(int(width)) if width and "-" in flags else text.rjust(int(width)) if width else text
    if conv == "s":
        return _r_sprintf_s(spec, value if t in ("character", "list") else _r_item_str(value, t))
    if t == "list":
        raise _RError("unsupported type")
    if t == "character":
        raise _RError(f"invalid format '{spec}{conv}'; use format %s for character objects")
    if conv in "dixXo":
        if t == "double":
            if value != int(value) or abs(value) > _R_INT_MAX:
                raise _RError(f"invalid format '{spec}{conv}'; use format %f, %e, %g or %a for numeric objects")
            value = int(value)
        if conv in "xXo":  # C's unsigned int
            value = int(value) & 0xFFFFFFFF
        return (spec + conv) % int(value)
    return (spec + conv) % float(value)


def _r_sprintf_s(spec, text):
    """%s with a width and a precision: R counts them in bytes of UTF-8 (as C), without cutting a character."""
    body = spec[1:]
    left = "-" in body
    digits = body.lstrip("-+ #0")
    width, _dot, precision = digits.partition(".")
    if _dot:
        limit = int(precision or 0)
        kept, size = [], 0
        for c in text:
            size += len(c.encode())
            if size > limit:
                break
            kept.append(c)
        text = "".join(kept)
    if width:
        pad = " " * max(0, int(width) - len(text.encode()))
        text = text + pad if left else pad + text
    return text


def _r_sprintf(fmt, *args):
    """sprintf(fmt, …): C's printf for each item, recycled."""
    ft, fi, _fn = _r_v(fmt)
    if ft != "character":
        raise _RError("'fmt' is not a character vector")
    vals = []
    for a in args:
        if type(a) is _RArg:
            a = a.value
        t, items, _n = _r_v(a)
        if t == "list":  # as.character(): only %s accepts it
            items = _r_v(_r_as_character(a))[1]
        vals.append((t, items))
    lengths = [len(fi)] + [len(items) for _t, items in vals]
    if min(lengths) == 0:
        return _RVec("character", [], None)
    n = max(lengths)
    out = []
    used = set()
    for i in range(n):
        f = fi[i % len(fi)]
        if f is None:
            out.append(None)
            continue
        out.append(_r_sprintf_format(f, vals, i, used))
    unused = len(vals) - len(used)
    if unused > 0:
        where = f" '{fi[0]}'" if len(fi) == 1 else ""
        _r_warn(("one argument" if unused == 1 else f"{unused} arguments") + " not used by format" + where)
    return _r_out("character", out)


def _r_sprintf_format(f, vals, i, used):
    res = []
    k = 0
    nxt = 0
    while k < len(f):
        c = f[k]
        if c != "%":
            res.append(c)
            k += 1
            continue
        if f[k + 1:k + 2] == "%":
            res.append("%")
            k += 2
            continue
        j = k + 1
        position = None
        m = j
        while m < len(f) and f[m].isdigit():
            m += 1
        if m < len(f) and f[m] == "$" and m > j:
            position = int(f[j:m]) - 1
            j = m + 1
        spec = "%"
        while j < len(f) and f[j] in "-+ 0#":
            spec += f[j]
            j += 1
        if j < len(f) and f[j] == "*":
            if nxt >= len(vals):
                raise _RError("too few arguments")
            t, items = vals[nxt]
            spec += str(int(items[i % len(items)]))
            used.add(nxt)
            nxt += 1
            j += 1
        while j < len(f) and f[j].isdigit():
            spec += f[j]
            j += 1
        if j < len(f) and f[j] == ".":
            spec += "."
            j += 1
            while j < len(f) and f[j].isdigit():
                spec += f[j]
                j += 1
        if j >= len(f) or f[j] not in "sdifeEgGxXo":
            raise _RError(f"unrecognised format specification '{f[k:]}'")
        conv = f[j]
        index = position if position is not None else nxt
        if position is None:
            nxt += 1
        if index >= len(vals):
            raise _RError("too few arguments")
        t, items = vals[index]
        used.add(index)
        res.append(_r_sprintf_one(spec, conv, items[i % len(items)], t))
        k = j + 1
    return "".join(res)


# -- mathematics ------------------------------------------------------------------------------------------
def _r_numeric_items(x, what):
    t, items, names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError("non-numeric argument to mathematical function" if what == "math" else f"invalid 'type' ({t}) of argument")
    return t, items, names


def _r_math1(x, fn, keep_int=False, nan_warn=True):
    """A function of one double applied to each item (sqrt, exp, log…): NaN with a warning where it is undefined."""
    t, items, names = _r_numeric_items(x, "math")
    if keep_int and t != "double":
        return _r_out("integer", [None if v is None else fn(int(v)) for v in items], names) if items else _RVec("integer", [], names)
    out, produced = [], False
    for v in items:
        if v is None:
            out.append(None)
            continue
        r = fn(float(v))
        if r != r and v == v:
            produced = True
        out.append(r)
    if produced and nan_warn:
        _r_warn("NaNs produced")
    return _r_out("double", out, names) if out else _RVec("double", [], names)


def _r_safe(fn):
    def apply(v):
        try:
            return fn(v)
        except ValueError:
            return _r_math.nan
        except OverflowError:
            return _r_math.inf
    return apply


def _r_abs(x):
    return _r_math1(x, abs, keep_int=True)


def _r_sqrt(x):
    return _r_math1(x, _r_safe(lambda v: _r_math.sqrt(v) if v >= 0 or v != v else _r_math.nan))


def _r_exp(x):
    return _r_math1(x, _r_safe(lambda v: _r_math.exp(v) if v == v else v))


def _r_log_one(v):
    if v != v:
        return v
    if v < 0:
        return _r_math.nan
    if v == 0:
        return -_r_math.inf
    if v == _r_math.inf:
        return v
    return _r_math.log(v)


def _r_log(x, base=_R_MISSING):
    if base is _R_MISSING:
        return _r_math1(x, _r_log_one)
    b = float(_r_num1(base, "base")[0])
    if b == 10:
        return _r_log10(x)
    if b == 2:
        return _r_log2(x)
    return _r_math1(x, lambda v: _r_log_one(v) / _r_log_one(b))


def _r_log2(x):
    return _r_math1(x, lambda v: v if v != v else _r_math.nan if v < 0 else -_r_math.inf if v == 0 else v if v == _r_math.inf else _r_math.log2(v))


def _r_log10(x):
    return _r_math1(x, lambda v: v if v != v else _r_math.nan if v < 0 else -_r_math.inf if v == 0 else v if v == _r_math.inf else _r_math.log10(v))


def _r_log1p(x):
    return _r_math1(x, lambda v: v if v != v else _r_math.nan if v < -1 else -_r_math.inf if v == -1 else _r_math.log1p(v))


def _r_trig(fn):
    return _r_safe(lambda v: v if v != v else _r_math.nan if _r_math.isinf(v) and fn in (_r_math.sin, _r_math.cos, _r_math.tan) else fn(v))


def _r_sin(x):
    return _r_math1(x, _r_trig(_r_math.sin))


def _r_cos(x):
    return _r_math1(x, _r_trig(_r_math.cos))


def _r_tan(x):
    return _r_math1(x, _r_trig(_r_math.tan))


def _r_asin(x):
    return _r_math1(x, _r_safe(lambda v: v if v != v else _r_math.asin(v)))


def _r_acos(x):
    return _r_math1(x, _r_safe(lambda v: v if v != v else _r_math.acos(v)))


def _r_atan(x):
    return _r_math1(x, _r_safe(lambda v: v if v != v else _r_math.atan(v)))


def _r_whole(v, fn):
    """floor, ceiling, trunc of a double, as C computes them: a zero keeps the sign of v (ceiling(-0.5) is -0)."""
    if v != v or _r_math.isinf(v):
        return v
    r = float(fn(v))
    return _r_math.copysign(0.0, v) if r == 0 else r


def _r_floor(x):
    return _r_math1(x, lambda v: _r_whole(v, _r_math.floor))


def _r_ceiling(x):
    return _r_math1(x, lambda v: _r_whole(v, _r_math.ceil))


def _r_trunc(x):
    return _r_math1(x, lambda v: _r_whole(v, _r_math.trunc))


def _r_sign(x):
    return _r_math1(x, lambda v: v if v != v else 1.0 if v > 0 else -1.0 if v < 0 else 0.0)


def _r_rint(x):
    """nearbyint(): half to even."""
    return float(round(x))


def _r_fround(x, digits):
    """fround() of R 4 (src/nmath/fround.c): round(x, digits)."""
    if x != x or not _r_math.isfinite(x) or x == 0.0:
        return x
    if digits > 323:
        return x
    if digits == 0:
        return _r_rint(x)
    if digits < -308:
        return 0.0
    dig = int(_r_math.floor(digits + 0.5))
    sgn = 1.0
    if x < 0:
        sgn, x = -1.0, -x
    if 0.30102999566398119521 * (0.5 + _r_math.frexp(x)[1] - 1) + dig > 15:
        return sgn * x
    if dig > 0:
        pow10 = 10.0 ** dig  # R_pow_di: exact for dig <= 22
        x10 = pow10 * x
        i10 = _r_math.floor(x10)
        xd = i10 / pow10
        xu = _r_math.ceil(x10) / pow10
    else:
        pow10 = 10.0 ** (-dig)
        x10 = x / pow10
        i10 = _r_math.floor(x10)
        xd = i10 * pow10
        xu = _r_math.ceil(x10) * pow10
    du, dd = xu - x, x - xd
    return sgn * (xu if du < dd or du == dd and _r_math.fmod(i10, 2.0) == 1 else xd)


def _r_round(x, digits=0.0):
    d = float(_r_num1(digits, "digits")[0])
    t, items, names = _r_numeric_items(x, "math")
    if t != "double" and d >= 0:
        return _r_out("double", [None if v is None else float(v) for v in items], names) if items else _RVec("double", [], names)
    return _r_math1(x, lambda v: _r_fround(v, d))


def _r_fprec(x, digits):
    """fprec() of R: signif(x, digits)."""
    if x != x or not _r_math.isfinite(x) or x == 0:
        return x
    dig = int(round(digits))
    if dig > 22:
        return x
    dig = max(dig, 1)
    sgn = 1.0
    if x < 0:
        sgn, x = -1.0, -x
    l10 = _r_math.log10(x)
    e10 = dig - 1 - int(_r_math.floor(l10))
    if abs(l10) < 306:
        p10 = 1.0
        if e10 > 308:
            p10 = 10.0 ** (e10 - 308)
            e10 = 308
        if e10 > 0:
            pow10 = 10.0 ** e10
            return sgn * (round(x * pow10 * p10) / pow10) / p10
        pow10 = 10.0 ** (-e10)
        return sgn * (round(x / pow10) * pow10)
    do_round = 308 - l10 >= 10.0 ** (-dig)
    e2 = dig + (4 if e10 > 0 else 2)
    p10 = 10.0 ** e2
    x *= p10
    P10 = 10.0 ** (e10 - e2)
    x *= P10
    if do_round:
        x += 0.5
    x = _r_math.floor(x) / p10
    return sgn * x / P10


def _r_signif(x, digits=6.0):
    d = float(_r_num1(digits, "digits")[0])
    t, items, names = _r_numeric_items(x, "math")
    if t != "double":
        return _r_out("integer", list(items), names) if t == "integer" else _r_math1(x, float)
    return _r_math1(x, lambda v: _r_fprec(v, d))


def _r_flatten_numbers(args, what):
    """The items of the arguments of sum, prod, max, min, range: (type, items)."""
    rt = "logical"
    parts = []
    for a in args:
        if type(a) is _RArg:
            a = a.value
        t, items, _names = _r_v(a)
        if t == "NULL":
            continue
        if t not in ("logical", "integer", "double") and not (t == "character" and what in ("max", "min", "range")):
            raise _RError(f"invalid 'type' ({t}) of argument")
        rt = _r_higher(rt, t)
        parts.append((t, items))
    items = []
    for t, its in parts:
        items += _r_coerce(its, t, rt) if t != rt else its
    return rt, items


def _r_narm(items, na_rm):
    if _r_isTRUE(na_rm):
        return [v for v in items if v is not None and v == v]
    return items


def _r_sum(*args, na_rm=False):
    """sum(…, na.rm = FALSE): integers stay integers (NA when they overflow), doubles are added in extended precision."""
    t, items = _r_flatten_numbers(args, "sum")
    items = _r_narm(items, na_rm)
    if t != "double":
        if any(v is None for v in items):
            return _NA_int
        total = sum(int(v) for v in items)
        if abs(total) > _R_INT_MAX:
            _r_warn("integer overflow - use sum(as.numeric(.))")
            return _NA_int
        return total
    return _r_exact_sum(items)


def _r_exact_sum(items):
    for v in items:
        if v is None or v != v:
            return _NA_real if v is None else v
    if any(_r_math.isinf(v) for v in items):
        pos = any(v == _r_math.inf for v in items)
        neg = any(v == -_r_math.inf for v in items)
        return _r_math.nan if pos and neg else _r_math.inf if pos else -_r_math.inf
    return _r_math.fsum(items)


def _r_prod(*args, na_rm=False):
    t, items = _r_flatten_numbers(args, "prod")
    items = _r_narm(items, na_rm)
    result = 1.0
    for v in items:
        if v is None:
            return _NA_real
        result *= float(v)
    return result


def _r_extreme(args, na_rm, biggest):
    what = "max" if biggest else "min"
    t, items = _r_flatten_numbers(args, what)
    items = _r_narm(items, na_rm)
    if not items:
        if t == "character":
            raise _RError(f"no non-missing arguments to {what}; returning {'-' if biggest else ''}Inf")
        _r_warn(f"no non-missing arguments to {what}; returning {'-' if biggest else ''}Inf")
        return -_r_math.inf if biggest else _r_math.inf
    if any(v is None for v in items):
        return _r_na(t if t != "logical" else "integer")
    if t == "double" and any(v != v for v in items):
        return _r_math.nan
    best = max(items) if biggest else min(items)
    if t == "logical":
        return int(best)
    return best


def _r_max(*args, na_rm=False):
    return _r_extreme(args, na_rm, True)


def _r_min(*args, na_rm=False):
    return _r_extreme(args, na_rm, False)


def _r_range(*args, na_rm=False):
    return _r_c(_r_min(*args, na_rm=na_rm), _r_max(*args, na_rm=na_rm))


def _r_mean(x, na_rm=False):
    """mean(x): the exact mean of the items, rounded once (R adds them in extended precision)."""
    t, items, _names = _r_v(x)
    if t not in ("logical", "integer", "double"):
        _r_warn("argument is not numeric or logical: returning NA")
        return _NA_real
    items = _r_narm(items, na_rm)
    if not items:
        return _r_math.nan
    for v in items:
        if v is None or v != v:
            return _NA_real if v is None else v
    if any(_r_math.isinf(v) for v in items):
        return _r_exact_sum(items) + 0.0
    return float(sum(_r_fractions.Fraction(v) for v in items) / len(items))


def _r_median(x, na_rm=False):
    """median(x, na.rm): the middle item, of the type of x (an odd count), or the mean of the two middle ones."""
    t, items, _names = _r_v(x)
    if t == "NULL":
        return None
    if t not in ("logical", "integer", "double", "character"):
        raise _RError("'x' must be atomic")
    if any(v is None or v != v for v in items):
        if not _r_isTRUE(na_rm):
            return _r_na(t)
        items = [v for v in items if v is not None and v == v]
    n = len(items)
    if not n:
        return _r_na(t)
    s = sorted(items)
    half = (n + 1) // 2
    if n % 2:
        return _r_out(t, [s[half - 1]])
    if t == "character":
        _r_warn("argument is not numeric or logical: returning NA")
        return _NA_real
    return float((_r_fractions.Fraction(s[half - 1]) + _r_fractions.Fraction(s[half])) / 2)


def _r_var(x, na_rm=False):
    t, items, _names = _r_numeric_items(x, "var")
    items = [float(v) if v is not None else None for v in _r_narm(items, na_rm)]
    if any(v is None for v in items):
        return _NA_real
    n = len(items)
    if n < 2:
        return _NA_real
    mean = float(sum(_r_fractions.Fraction(v) for v in items) / n)
    total = sum(_r_fractions.Fraction((v - mean) * (v - mean)) for v in items)
    return float(total / (n - 1))


def _r_sd(x, na_rm=False):
    v = _r_var(x, na_rm)
    return v if type(v) is _RNA else _r_math.sqrt(v)


def _r_cumulate(x, how):
    t, items, names = _r_v(x)
    if t in ("NULL", "character", "list"):  # as.numeric(x) first
        items, t = _r_coerce(items, t, "double"), "double"
    t, items, names = _r_numeric_items(_RVec(t, items, names), "math")
    integer = t != "double" and how in ("sum", "max", "min")
    out = []
    acc = None
    exact = _r_fractions.Fraction(0)
    for v in items:
        if v is None or (acc is not None and acc is _NA_real):
            out.extend([None] * (len(items) - len(out)))
            break
        v = int(v) if integer else float(v)
        if how == "sum":
            if integer:
                acc = v if acc is None else acc + v
                if abs(acc) > _R_INT_MAX:
                    _r_warn("integer overflow in 'cumsum'; use 'cumsum(as.numeric(.))'")
                    out.extend([None] * (len(items) - len(out)))
                    break
            else:
                if v != v or _r_math.isinf(v):
                    acc = v if acc is None or acc == acc and not _r_math.isinf(acc) else acc + v
                else:
                    exact += _r_fractions.Fraction(v)
                    acc = float(exact) if acc is None or not (_r_math.isinf(acc) or acc != acc) else acc
        elif how == "prod":
            acc = v if acc is None else acc * v
        elif how == "max":
            acc = v if acc is None or v > acc or v != v else acc
        else:
            acc = v if acc is None or v < acc or v != v else acc
        out.append(acc)
    rt = "integer" if integer else "double"
    return _r_out(rt, out, names) if out else _RVec(rt, [], names)


def _r_cumsum(x):
    return _r_cumulate(x, "sum")


def _r_cumprod(x):
    return _r_cumulate(x, "prod")


def _r_cummax(x):
    return _r_cumulate(x, "max")


def _r_cummin(x):
    return _r_cumulate(x, "min")


def _r_order_items(items, decreasing):
    """The positions of items in increasing (or decreasing) order, stable, NA last."""
    present = [i for i, v in enumerate(items) if v is not None and v == v]
    missing = [i for i, v in enumerate(items) if v is None or v != v]
    present.sort(key=lambda i: items[i], reverse=decreasing)
    return present, missing


def _r_sort(x, decreasing=False):
    """sort(x, decreasing = FALSE): NA dropped; the names follow their items."""
    t, items, names = _r_v(x)
    if t == "list":
        raise _RError("'x' must be atomic")
    if t == "NULL":
        return None
    present, _missing = _r_order_items(items, _r_isTRUE(decreasing))
    out = [items[i] for i in present]
    nm = [names[i] for i in present] if names is not None else None
    return _r_out(t, out, nm) if out else _RVec(t, [], nm)


def _r_order(*args, decreasing=False):
    """order(…, decreasing = FALSE): positions sorting the first vector, ties broken by the next ones; NA last."""
    keys = []
    for k, a in enumerate(args, 1):
        t, items, _n = _r_v(a.value if type(a) is _RArg else a)
        if t == "list":
            raise _RError("unimplemented type 'list' in 'orderVector1'\n")
        if t not in ("logical", "integer", "double", "character"):
            raise _RError(f"argument {k} is not a vector")
        keys.append(items)
    if not keys:
        return _RVec("integer", [], None)
    n = len(keys[0])
    dec = _r_isTRUE(decreasing)
    idx = list(range(n))
    for items in reversed(keys):
        present = [i for i in idx if items[i] is not None and items[i] == items[i]]
        missing = [i for i in idx if items[i] is None or items[i] != items[i]]
        present.sort(key=lambda i: items[i], reverse=dec)
        idx = present + missing
    return _r_out("integer", [i + 1 for i in idx]) if idx else _RVec("integer", [], None)


def _r_which(x):
    t, items, names = _r_v(x)
    if t != "logical":
        raise _RError("argument to 'which' is not logical")
    pos = [i for i, v in enumerate(items) if v is True]
    return _r_out("integer", [i + 1 for i in pos], [names[i] for i in pos] if names is not None else None) if pos else \
        _RVec("integer", [], [] if names is not None else None)


def _r_which_ext(x, biggest):
    t, items, names = _r_numeric_items(x, "math")
    best = None
    for i, v in enumerate(items):
        if v is None or v != v:
            continue
        if best is None or (v > items[best] if biggest else v < items[best]):
            best = i
    if best is None:
        return _RVec("integer", [], None)
    return _r_out("integer", [best + 1], [names[best]] if names is not None else None)


def _r_which_max(x):
    return _r_which_ext(x, True)


def _r_which_min(x):
    return _r_which_ext(x, False)


def _r_any_all(args, na_rm, want):
    found_na = False
    for a in args:
        if type(a) is _RArg:
            a = a.value
        t, items, _n = _r_v(a)
        if t == "NULL":
            continue
        if t not in ("logical", "integer", "double", "character", "list"):
            raise _RError(f"invalid 'type' ({t}) of argument")
        if t not in ("logical", "integer"):
            _r_warn(f"coercing argument of type '{t}' to logical")
        if t in ("character", "list"):
            items = _r_coerce(items, t, "logical")
        for v in items:
            if v is None or v != v:
                found_na = True
            elif bool(v) == want:
                return want
    if found_na and not _r_isTRUE(na_rm):
        return _NA
    return not want


def _r_any(*args, na_rm=False):
    return _r_any_all(args, na_rm, True)


def _r_all(*args, na_rm=False):
    return _r_any_all(args, na_rm, False)


def _r_bitw(a, b, fn, name):
    at, ai, _an = _r_v(a)
    bt, bi, _bn = _r_v(b)
    if at != bt:
        raise _RError("'a' and 'b' must have the same type")
    if at not in ("integer", "double"):
        raise _RError(f"unimplemented type '{at}' in '{name}'\n")
    n = max(len(ai), len(bi)) if ai and bi else 0
    out = []
    for i in range(n):
        x, y = ai[i % len(ai)], bi[i % len(bi)]
        out.append(None if x is None or y is None else fn(int(x), int(y)))
    return _r_out("integer", out) if out else _RVec("integer", [], None)


def _r_bitwAnd(a, b):
    return _r_bitw(a, b, lambda x, y: x & y, "bitwAnd")


def _r_bitwOr(a, b):
    return _r_bitw(a, b, lambda x, y: x | y, "bitwOr")


def _r_bitwXor(a, b):
    return _r_bitw(a, b, lambda x, y: x ^ y, "bitwXor")


# -- types ------------------------------------------------------------------------------------------------
def _r_as(x, to):
    """as.logical, as.integer, as.numeric, as.character: the items converted, without their names."""
    if callable(x) and type(x) not in (_RVec, _RList):
        raise _RError(f"cannot coerce type 'closure' to vector of type '{to}'")
    t, items, _names = _r_v(x)
    if t == "NULL":
        return _RVec(to, [], None)
    out = _r_coerce(items, t, to)
    return _r_out(to, out) if out else _RVec(to, [], None)


def _r_as_logical(x):
    return _r_as(x, "logical")


def _r_as_integer(x):
    return _r_as(x, "integer")


def _r_as_numeric(x):
    return _r_as(x, "double")


def _r_as_character(x):
    return _r_as(x, "character")


def _r_as_list(x):
    if type(x) is _RList:
        return x
    t, items, names = _r_v(x)
    return _RList([_r_na(t) if v is None else v for v in items], list(names) if names is not None else None)


def _r_typeof_(x):
    return _r_typeof(x)


def _r_class(x):
    t = _r_typeof(x)
    return {"double": "numeric", "closure": "function"}.get(t, t)


def _r_mode(x):
    t = _r_typeof(x)
    return {"double": "numeric", "integer": "numeric", "closure": "function"}.get(t, t)


def _r_is_type(x, *types):
    return (_r_typeof(x) if not (callable(x) and type(x) not in (_RVec, _RList)) else "closure") in types


def _r_is_numeric(x):
    return _r_is_type(x, "integer", "double")


def _r_is_character(x):
    return _r_is_type(x, "character")


def _r_is_logical(x):
    return _r_is_type(x, "logical")


def _r_is_integer(x):
    return _r_is_type(x, "integer")


def _r_is_double(x):
    return _r_is_type(x, "double")


def _r_is_list(x):
    return type(x) is _RList


def _r_is_null(x):
    return x is None


def _r_is_function(x):
    return callable(x) and type(x) not in (_RVec, _RList)


def _r_is_vector(x):
    return _r_is_type(x, "logical", "integer", "double", "character", "list")


def _r_is_atomic(x):
    return _r_is_type(x, "logical", "integer", "double", "character")


def _r_item_test(x, test, what):
    if callable(x) and type(x) not in (_RVec, _RList):
        _r_warn(f"{what}() applied to non-(list or vector) of type 'closure'")
        return False
    t, items, names = _r_v(x)
    if t == "list":
        out = []
        for el in items:
            et, ei, _en = _r_v(el) if not callable(el) else ("closure", [0], None)
            out.append(len(ei) == 1 and et != "list" and test(ei[0], et))
        return _r_out("logical", out, names) if out else _RVec("logical", [], names)
    out = [test(v, t) for v in items]
    return _r_out("logical", out, names) if out else _RVec("logical", [], names)


def _r_is_na(x):
    return _r_item_test(x, lambda v, t: v is None or t == "double" and v != v, "is.na")


def _r_is_nan(x):
    return _r_item_test(x, lambda v, t: t == "double" and v is not None and v != v, "is.nan")


def _r_is_finite(x):
    return _r_item_test(x, lambda v, t: t in ("logical", "integer", "double") and v is not None and _r_math.isfinite(v), "is.finite")


def _r_is_infinite(x):
    return _r_item_test(x, lambda v, t: t == "double" and v is not None and _r_math.isinf(v), "is.infinite")


def _r_identical(x, y):
    return _r_same(x, y)


def _r_same(x, y):
    tx = type(x)
    if (callable(x) and tx not in (_RVec, _RList)) or (callable(y) and type(y) not in (_RVec, _RList)):
        return x is y
    xt, xi, xn = _r_v(x)
    yt, yi, yn = _r_v(y)
    if xt != yt or len(xi) != len(yi) or xn != yn:
        return False
    if xt == "list":
        return all(_r_same(a, b) for a, b in zip(xi, yi))
    for a, b in zip(xi, yi):
        if a is None or b is None:
            if a is not b:
                return False
        elif xt == "double" and (a != a or b != b):
            if not (a != a and b != b):
                return False
        elif a != b:
            return False
    return True


def _r_all_equal(target, current, tolerance=1.5e-8):
    tt, ti, tn = _r_v(target)
    ct, ci, cn = _r_v(current)
    if tt in ("integer", "double") and ct in ("integer", "double") and tn is None and cn is None:
        if len(ti) != len(ci):
            return f"Numeric: lengths ({len(ti)}, {len(ci)}) differ"
        if any((a is None) != (b is None) for a, b in zip(ti, ci)):
            return f"'is.NA' value mismatch: {sum(b is None for b in ci)} in current {sum(a is None for a in ti)} in target"
        # Only the items that differ count (R 4: all.equal.numeric leaves out the equal ones).
        pairs = [(float(a), float(b)) for a, b in zip(ti, ci) if a is not None and b is not None and a != b]
        if not pairs:
            return True
        xy = sum(abs(a - b) for a, b in pairs) / len(pairs)
        what = "relative"
        xn = sum(abs(a) for a, _b in pairs) / len(pairs)
        if _r_math.isfinite(xn) and xn > tolerance:
            xy /= xn
        else:
            what = "absolute"
        if xy != xy or xy > tolerance:
            return f"Mean {what} difference: {_r_dbl_str(xy, 7)}"
        return True
    if _r_same(target, current):
        return True
    raise _RError("all.equal() de valeurs non numériques : non pris en charge par la traduction")


def _r_ifelse(test, yes, no):
    """ifelse(test, yes, no): the items of yes where test is TRUE, of no where it is FALSE, NA where it is NA."""
    t, items, names = _r_v(test)
    if t != "logical":
        items = _r_coerce(items, t, "logical")
    result = _RVec("logical", list(items), names)
    n = len(items)
    if any(v is True for v in items):
        yt, yi, _yn = _r_v(yes)
        if yi:
            vals = [yi[i % len(yi)] for i in range(n)]
            result = _r_set_index(result, _RVec("logical", [v is True for v in items], None), _r_out(yt, vals) if yt != "list" else _RList(vals))
    if any(v is False for v in items):
        nt, ni, _nn = _r_v(no)
        if ni:
            vals = [ni[i % len(ni)] for i in range(n)]
            result = _r_set_index(result, _RVec("logical", [v is False for v in items], None), _r_out(nt, vals) if nt != "list" else _RList(vals))
    if type(result) in (_RVec, _RList) and names is not None:
        result = _r_set_names(result, _RVec("character", list(names), None))
    return _r_out(result.type, result.items, result.names) if type(result) is _RVec else result


# -- sets and matching ------------------------------------------------------------------------------------
def _r_key(v, t):
    if v is None:
        return ("NA",)
    if t == "double" and v != v:
        return ("NaN",)
    if t == "double" and v == 0:
        return 0.0
    return v


def _r_unique(x):
    t, items, _names = _r_v(x)
    seen, out = set(), []
    for v in items:
        k = _r_key(v, t) if t != "list" else repr(v)
        if k not in seen:
            seen.add(k)
            out.append(v)
    if t == "list":
        return _RList(out)
    return _r_out(t, out) if out else (None if t == "NULL" else _RVec(t, [], None))


def _r_duplicated(x):
    t, items, _names = _r_v(x)
    seen, out = set(), []
    for v in items:
        k = _r_key(v, t)
        out.append(k in seen)
        seen.add(k)
    return _r_out("logical", out) if out else _RVec("logical", [], None)


def _r_match_items(x, table):
    # Lists are matched as their as.character(), then both sides take their common type.
    xt, xi, _xn = _r_v(x if type(x) is not _RList else _r_as_character(x))
    tt, ti, _tn = _r_v(table if type(table) is not _RList else _r_as_character(table))
    rt = _r_higher(xt, tt) if "NULL" not in (xt, tt) else "logical"
    if rt in ("logical", "integer"):
        rt = "double" if "double" in (xt, tt) else rt
    xs = _r_coerce(xi, xt, rt) if xt not in (rt, "NULL") else list(xi)
    ts = _r_coerce(ti, tt, rt) if tt not in (rt, "NULL") else list(ti)
    first = {}
    for i, v in enumerate(ts):
        first.setdefault(_r_key(v, rt), i)
    return [first.get(_r_key(v, rt)) for v in xs]


def _r_match(x, table, nomatch=_NA_int):
    found = _r_match_items(x, table)
    nt, ni, _nn = _r_v(nomatch)
    miss = None if ni[0] is None else int(ni[0])
    out = [miss if i is None else i + 1 for i in found]
    return _r_out("integer", out) if out else _RVec("integer", [], None)


def _r_in(x, table):
    """x %in% table"""
    out = [i is not None for i in _r_match_items(x, table)]
    return _r_out("logical", out) if out else _RVec("logical", [], None)


def _r_setdiff(x, y):
    x = _r_unique(_r_as_vector(x))
    keep = [not v for v in _r_v(_r_in(x, y))[1]]
    return _r_index(x, _RVec("logical", keep, None)) if x is not None else None


def _r_union(x, y):
    return _r_unique(_r_c(_r_as_vector(x), _r_as_vector(y)))


def _r_intersect(x, y):
    x = _r_unique(_r_as_vector(x))
    keep = _r_v(_r_in(x, y))[1]
    return _r_index(x, _RVec("logical", list(keep), None)) if x is not None else None


def _r_as_vector(x):
    t, items, _names = _r_v(x)
    if t == "list":
        return _RList(list(items))
    return _r_out(t, list(items)) if items else (None if t == "NULL" else _RVec(t, [], None))


def _r_head(x, n=6.0):
    k = int(_r_num1(n, "n")[0])
    length = _r_len(x)
    end = min(k, length) if k >= 0 else max(length + k, 0)
    return _r_index(x, _r_seq_len(end)) if x is not None else None


def _r_tail(x, n=6.0):
    k = int(_r_num1(n, "n")[0])
    length = _r_len(x)
    count = min(k, length) if k >= 0 else max(length + k, 0)
    return _r_index(x, _r_out("integer", list(range(length - count + 1, length + 1)))) if x is not None else None


def _r_append(x, values, after=_R_MISSING):
    n = _r_len(x)
    a = n if after is _R_MISSING else int(_r_num1(after, "after")[0])
    if a <= 0:
        return _r_c(values, x)
    if a >= n:
        return _r_c(x, values)
    return _r_c(_r_index(x, _r_seq_len(a)), values, _r_index(x, _r_neg(_r_seq_len(a))))


def _r_unlist(x, use_names=True):
    """unlist(x): the items of a list and of the lists inside it, in one vector."""
    if type(x) is not _RList:
        return x
    pairs = []

    def walk(value, tag):
        if type(value) is _RList:
            names = value.names
            for i, item in enumerate(value.items):
                nm = names[i] if names is not None else ""
                sub = (f"{tag}.{nm}" if nm else tag) if tag else nm
                if type(item) is _RList:
                    walk(item, sub if nm or not tag else f"{tag}{i + 1}" if len(value.items) > 1 else tag)
                else:
                    pairs.append((sub if nm else (tag if tag and len(value.items) == 1 else f"{tag}{i + 1}" if tag else None), item))
        else:
            pairs.append((tag or None, value))

    if any(type(item) is _RList for item in x.items):
        walk(x, "")
    else:
        names = x.names
        pairs = [((names[i] or None) if names is not None else None, item) for i, item in enumerate(x.items)]
    result = _r_combine(pairs)
    if not _r_isTRUE(use_names) and result is not None:
        return _r_unname(result)
    return result


# -- strings ----------------------------------------------------------------------------------------------
def _r_chars(x, what="x"):
    t, items, names = _r_v(x)
    if t == "character":
        return items, names
    if t == "closure" or callable(x) and type(x) not in (_RVec, _RList):
        raise _RError("non-character argument")
    # as.character(x): the names are dropped.
    return _r_v(_r_as_character(x))[1], None


def _r_str_map(x, fn, keep_names=True, rt="character"):
    items, names = _r_chars(x)
    out = [None if v is None else fn(v) for v in items]
    names = names if keep_names else None
    return _r_out(rt, out, names) if out else _RVec(rt, [], names)


def _r_nchar(x, type="chars"):
    t, items, names = _r_v(x)
    if t == "list":
        items, t = _r_v(_r_as_character(x))[1], "character"
    out = []
    for v in items:
        if v is None:
            out.append(None)
        else:
            s = v if t == "character" else _r_item_str(v, t)
            out.append(len(s.encode("utf-8")) if type == "bytes" else len(s))
    return _r_out("integer", out, names) if out else _RVec("integer", [], names)


def _r_case(text, upper):
    out = []
    for c in text:
        m = c.upper() if upper else c.lower()
        out.append(m if len(m) == 1 else c)
    return "".join(out)


def _r_toupper(x):
    return _r_str_map(x, lambda s: _r_case(s, True))


def _r_tolower(x):
    return _r_str_map(x, lambda s: _r_case(s, False))


def _r_casefold(x, upper=False):
    return _r_toupper(x) if _r_isTRUE(upper) else _r_tolower(x)


def _r_ints(x, what):
    t, items, _n = _r_v(x)
    if t not in ("logical", "integer", "double"):
        raise _RError("invalid substring arguments")
    return [None if v is None or v != v else int(v) for v in items]


def _r_substr(x, start, stop):
    items, names = _r_chars(x)
    starts, stops = _r_ints(start, "start"), _r_ints(stop, "stop")
    if items and (not starts or not stops):
        raise _RError("invalid substring arguments")
    out = []
    for i, v in enumerate(items):
        a, b = starts[i % len(starts)], stops[i % len(stops)]
        if v is None or a is None or b is None:
            out.append(None)
            continue
        a = max(a, 1)
        out.append(v[a - 1:b] if b >= a else "")
    return _r_out("character", out, names) if out else _RVec("character", [], names)


def _r_substring(text, first, last=1000000):
    items, names = _r_chars(text)
    firsts, lasts = _r_ints(first, "first"), _r_ints(last, "last")
    if not items or not firsts or not lasts:
        return _RVec("character", [], None)
    n = max(len(items), len(firsts), len(lasts))
    out = []
    for i in range(n):
        v, a, b = items[i % len(items)], firsts[i % len(firsts)], lasts[i % len(lasts)]
        if v is None or a is None or b is None:
            out.append(None)
            continue
        a = max(a, 1)
        out.append(v[a - 1:b] if b >= a else "")
    return _r_out("character", out, names if n == len(items) else None)


def _r_strrep(x, times):
    items, names = _r_chars(x)
    counts = _r_ints(times, "times")
    n = max(len(items), len(counts)) if items and counts else 0
    out = []
    for i in range(n):
        v, c = items[i % len(items)], counts[i % len(counts)]
        if c is not None and c < 0:
            raise _RError("invalid 'times' value")
        out.append(None if v is None or c is None else v * c)
    return _r_out("character", out, names if n == len(items) else None) if out else _RVec("character", [], None)


def _r_trimws(x, which="both"):
    how = _r_string1(which, "which") if which != "both" else "both"
    chars = " \t\r\n"
    if how == "left":
        return _r_str_map(x, lambda s: s.lstrip(chars))
    if how == "right":
        return _r_str_map(x, lambda s: s.rstrip(chars))
    return _r_str_map(x, lambda s: s.strip(chars))


def _r_need_strings(*values):
    for v in values:
        if _r_typeof(v) != "character":
            raise _RError("non-character object(s)")


def _r_startsWith(x, prefix):
    _r_need_strings(x, prefix)
    items, _n = _r_chars(x)
    pre, _pn = _r_chars(prefix)
    n = max(len(items), len(pre)) if items and pre else 0
    out = [None if items[i % len(items)] is None or pre[i % len(pre)] is None else items[i % len(items)].startswith(pre[i % len(pre)])
           for i in range(n)]
    return _r_out("logical", out) if out else _RVec("logical", [], None)


def _r_endsWith(x, suffix):
    _r_need_strings(x, suffix)
    items, _n = _r_chars(x)
    suf, _sn = _r_chars(suffix)
    n = max(len(items), len(suf)) if items and suf else 0
    out = [None if items[i % len(items)] is None or suf[i % len(suf)] is None else items[i % len(items)].endswith(suf[i % len(suf)])
           for i in range(n)]
    return _r_out("logical", out) if out else _RVec("logical", [], None)


def _r_chartr(old, new, x):
    o, n = _r_string1(old, "'old'"), _r_string1(new, "'new'")
    if len(o) > len(n):
        raise _RError("'old' is longer than 'new'")
    table = {ord(a): b for a, b in zip(o, n)}
    return _r_str_map(x, lambda s: s.translate(table))


def _r_strtoi(x, base=10):
    b = int(_r_num1(base, "base")[0])
    def conv(s):
        text = s.lstrip(" \t\n\r\f\v")
        if not text or "_" in text or text != text.rstrip():
            return None
        try:
            v = int(text, b)
        except ValueError:
            return None
        return v if abs(v) <= _R_INT_MAX else None
    return _r_str_map(x, conv, keep_names=False, rt="integer")


def _r_utf8ToInt(x):
    s = _r_string1(x, "argument")
    return _r_out("integer", [ord(c) for c in s]) if len(s) != 1 else ord(s)


def _r_intToUtf8(x, multiple=False):
    t, items, _n = _r_v(x)
    chars = [None if v is None else chr(int(v)) if v else "" for v in items]
    if _r_isTRUE(multiple):
        return _r_out("character", chars) if chars else _RVec("character", [], None)
    if any(c is None for c in chars):
        return _NA_chr
    return "".join(chars)


# The POSIX classes Python can put in a set, and the sets made of one class of letters.
_R_CLASSES = {"digit": r"0-9", "space": r"\s", "punct": r"!-/:-@\[-`{-~", "blank": r" \t", "xdigit": r"0-9A-Fa-f", "cntrl": r"\x00-\x1f\x7f"}
_R_WHOLE = {"[[:alpha:]]": r"[^\W\d_]", "[^[:alpha:]]": r"[\W\d_]", "[[:alnum:]]": r"[^\W_]", "[^[:alnum:]]": r"[\W_]"}


def _r_regex(pattern, fixed, ignore_case, perl):
    """A Python regular expression for an R pattern (the subset the translation accepts)."""
    if _r_isTRUE(fixed):
        return _r_re.compile(_r_re.escape(pattern))
    out = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        whole = next((k for k in _R_WHOLE if pattern.startswith(k, i)), None)
        if whole is not None:
            out.append(_R_WHOLE[whole])
            i += len(whole)
            continue
        if c == "$" and not _r_isTRUE(perl):
            out.append(r"\Z")
            i += 1
            continue
        if c == "[":
            j = i + 1
            part = ["["]
            if j < len(pattern) and pattern[j] == "^":
                part.append("^")
                j += 1
            if j < len(pattern) and pattern[j] == "]":
                part.append("\\]")
                j += 1
            while j < len(pattern) and pattern[j] != "]":
                if pattern.startswith("[:", j):
                    end = pattern.find(":]", j)
                    name = pattern[j + 2:end]
                    cls = _R_CLASSES.get(name)
                    if cls is None:
                        raise _RError(f"classe [:{name}:] dans un ensemble : non prise en charge par la traduction")
                    part.append(cls)
                    j = end + 2
                    continue
                ch = pattern[j]
                if ch == "\\" and not _r_isTRUE(perl):
                    part.append("\\\\")
                elif ch == "[":
                    part.append("\\[")
                else:
                    part.append(ch)
                    if ch == "\\" and j + 1 < len(pattern):
                        part.append(pattern[j + 1])
                        j += 1
                j += 1
            if j >= len(pattern):
                raise _RError(f"invalid regular expression '{pattern}', reason 'Missing ']''")
            part.append("]")
            out.append("".join(part))
            i = j + 1
            continue
        if c == "\\" and i + 1 < len(pattern):
            out.append(pattern[i:i + 2])
            i += 2
            continue
        out.append(c)
        i += 1
    text = "".join(out)
    flags = (_r_re.IGNORECASE if _r_isTRUE(ignore_case) else 0) | (0 if _r_isTRUE(perl) else _r_re.DOTALL)
    try:
        return _r_re.compile(text, flags)
    except _r_re.error as exc:
        raise _RError(f"invalid regular expression '{pattern}', reason '{exc}'") from None


def _r_replacement(repl, fixed):
    """The text R puts for a match: \\\\1 to \\\\9 are the groups (unless fixed = TRUE)."""
    if _r_isTRUE(fixed):
        return lambda m: repl
    parts = []
    i = 0
    while i < len(repl):
        c = repl[i]
        if c == "\\" and i + 1 < len(repl):
            nxt = repl[i + 1]
            if nxt.isdigit():
                parts.append(int(nxt))
            else:
                parts.append(nxt)
            i += 2
            continue
        parts.append(c)
        i += 1
    def build(m):
        return "".join((m.group(p) or "") if type(p) is int else p for p in parts)
    return build


def _r_sub_all(pattern, replacement, x, count, ignore_case, perl, fixed):
    pat = _r_string1(pattern, "'pattern'")
    rep = _r_v(replacement)[1][0]
    rx = _r_regex(pat, fixed, ignore_case, perl)
    if rep is None:
        return _r_str_map(x, lambda s: None if rx.search(s) else s)
    build = _r_replacement(rep, fixed)
    return _r_str_map(x, lambda s: rx.sub(build, s, count=count))


def _r_sub(pattern, replacement, x, ignore_case=False, perl=False, fixed=False):
    return _r_sub_all(pattern, replacement, x, 1, ignore_case, perl, fixed)


def _r_gsub(pattern, replacement, x, ignore_case=False, perl=False, fixed=False):
    return _r_sub_all(pattern, replacement, x, 0, ignore_case, perl, fixed)


def _r_grepl(pattern, x, ignore_case=False, perl=False, fixed=False):
    rx = _r_regex(_r_string1(pattern, "'pattern'"), fixed, ignore_case, perl)
    items, _names = _r_chars(x)
    out = [False if v is None else rx.search(v) is not None for v in items]
    return _r_out("logical", out) if out else _RVec("logical", [], None)


def _r_grep(pattern, x, ignore_case=False, perl=False, value=False, fixed=False):
    rx = _r_regex(_r_string1(pattern, "'pattern'"), fixed, ignore_case, perl)
    items, names = _r_chars(x)
    pos = [i for i, v in enumerate(items) if v is not None and rx.search(v)]
    if _r_isTRUE(value):
        out = [items[i] for i in pos]
        return _r_out("character", out, [names[i] for i in pos] if names is not None else None) if out else _RVec("character", [], None)
    return _r_out("integer", [i + 1 for i in pos], [names[i] for i in pos] if names is not None else None) if pos else _RVec("integer", [], None)


def _r_strsplit(x, split, fixed=False, perl=False):
    """strsplit(x, split): a list of the pieces of each string; "" cuts between characters."""
    if _r_typeof(x) != "character":
        raise _RError("non-character argument")
    items, names = _r_chars(x)
    pat = _r_string1(split, "'split'") if _r_len(split) else ""
    rx = _r_regex(pat, fixed, False, perl) if pat else None
    out = []
    for v in items:
        if v is None:
            out.append(_NA_chr)
            continue
        pieces = []
        rest = v
        if rx is None:
            pieces = list(v)
        else:
            while rest:
                m = rx.search(rest)
                if m is None:
                    pieces.append(rest)
                    break
                if m.end() == 0:
                    pieces.append(rest[0])
                    rest = rest[1:]
                    continue
                pieces.append(rest[:m.start()])
                rest = rest[m.end():]
        out.append(_r_out("character", pieces) if pieces else _RVec("character", [], None))
    return _RList(out, list(names) if names is not None else None)


# -- functions on functions --------------------------------------------------------------------------------
def _r_call(f, args):
    """f(…) with arguments given as (name or None, value)."""
    if not callable(f) or type(f) in (_RVec, _RList):
        raise _RError("attempt to apply non-function")
    positional = [v for n, v in args if not n]
    named = {n: v for n, v in args if n}
    return f(*positional, **named)


def _r_function(f, what="FUN"):
    if type(f) is str:
        raise _RError("appel d'une fonction par son nom dans une chaîne calculée : non pris en charge par la traduction")
    if not callable(f) or type(f) in (_RVec, _RList):
        raise _RError(f"'{_r_typeof(f) if f is not None else 'NULL'}' is not a function, character or symbol" if what == "FUN" else
                      f"'{what}' must be a function")
    return f


def _r_elements(x):
    """The elements lapply() goes through, with the names of the result."""
    t = type(x)
    if t is _RList:
        return list(x.items), x.names
    if callable(x) and t is not _RVec:
        raise _RError("argument is not a vector")
    t, items, names = _r_v(x)
    na = _r_na(t) if t != "NULL" else None
    return [na if v is None else v for v in items], names


def _r_lapply(X, FUN, *args, **kw):
    """lapply(X, FUN, …)"""
    f = _r_function(FUN)
    items, names = _r_elements(X)
    return _RList([f(item, *args, **kw) for item in items], list(names) if names is not None else None)


def _r_simplify(results, names):
    if not results:
        return _RList([], names)
    lengths = {_r_len(r) if not (callable(r) and type(r) not in (_RVec, _RList)) else -1 for r in results}
    if lengths == {1} and all(type(r) is not _RList for r in results):
        return _r_combine([(None, r) for r in results]) if names is None else _r_set_names(_r_combine([(None, r) for r in results]), _RVec("character", names, None))
    if lengths == {1}:
        out = _RList([r.items[0] if type(r) is _RList else r for r in results], names)
        return out
    if len(lengths) == 1 and -1 not in lengths and 0 not in lengths:
        raise _RError("sapply() dont chaque résultat a plusieurs valeurs (une matrice) : non pris en charge par la traduction")
    return _RList(results, names)


def _r_sapply(X, FUN, *args, simplify=True, USE_NAMES=True, **kw):
    """sapply(X, FUN, …): lapply(), then one vector when every result has one value."""
    f = _r_function(FUN)
    items, names = _r_elements(X)
    results = [f(item, *args, **kw) for item in items]
    if _r_isTRUE(USE_NAMES) and names is None and _r_typeof(X) == "character":
        names = [v for v in _r_v(X)[1]]
    if not _r_isTRUE(USE_NAMES):
        names = None
    if _r_isFALSE(simplify):
        return _RList(results, list(names) if names is not None else None)
    return _r_simplify(results, list(names) if names is not None else None)


def _r_vapply(X, FUN, FUN_VALUE, *args, USE_NAMES=True, **kw):
    """vapply(X, FUN, FUN.VALUE, …): sapply() whose results must each be of the type and length of FUN.VALUE."""
    f = _r_function(FUN)
    want_t, want_i, _wn = _r_v(FUN_VALUE)
    items, names = _r_elements(X)
    results = []
    for k, item in enumerate(items):
        r = f(item, *args, **kw)
        rt, ri, _rn = _r_v(r)
        if len(ri) != len(want_i):
            raise _RError(f"values must be length {len(want_i)},\n but FUN(X[[{k + 1}]]) result is length {len(ri)}")
        order = ("logical", "integer", "double")
        if rt != want_t and not (rt in order and want_t in order and order.index(rt) < order.index(want_t)):
            raise _RError(f"values must be type '{want_t}',\n but FUN(X[[{k + 1}]]) result is type '{rt}'")
        results.append(r)
    if _r_isTRUE(USE_NAMES) and names is None and _r_typeof(X) == "character":
        names = list(_r_v(X)[1])
    if len(want_i) != 1:
        raise _RError("vapply() avec FUN.VALUE de longueur différente de 1 : non pris en charge par la traduction")
    if not results:
        return _RVec(want_t, [], None)
    out = [ri for r in results for ri in _r_coerce(_r_v(r)[1], _r_v(r)[0], want_t)]
    return _r_out(want_t, out, list(names) if names is not None and _r_isTRUE(USE_NAMES) else None)


def _r_Map(f, *args):
    fn = _r_function(f)
    lists = [_r_elements(a) for a in args]
    n = max((len(items) for items, _n in lists), default=0)
    if any(not items for items, _n in lists):
        n = 0
    results = [fn(*[items[i % len(items)] for items, _n in lists]) for i in range(n)]
    first_items, first_names = lists[0] if lists else ([], None)
    names = first_names
    if names is None and args and _r_typeof(args[0]) == "character":
        names = [v for v in _r_v(args[0])[1]]
    return _RList(results, list(names) if names is not None and len(names) == n else None)


def _r_Filter(f, x):
    fn = _r_function(f)
    items, _names = _r_elements(x)
    keep = [i + 1 for i, item in enumerate(items) if _r_isTRUE(_r_as_logical(fn(item)))]
    return _r_index(x, _r_out("integer", keep) if keep else _RVec("integer", [], None))


def _r_Reduce(f, x, init=_R_MISSING, right=False, accumulate=False):
    fn = _r_function(f)
    items, _names = _r_elements(x)
    if init is not _R_MISSING:
        items = items + [init] if _r_isTRUE(right) else [init] + items
    if not items:
        return None
    if _r_isTRUE(right):
        acc = items[-1]
        steps = [acc]
        for item in reversed(items[:-1]):
            acc = fn(item, acc)
            steps.insert(0, acc)
    else:
        acc = items[0]
        steps = [acc]
        for item in items[1:]:
            acc = fn(acc, item)
            steps.append(acc)
    if _r_isTRUE(accumulate):
        return _r_simplify(steps, None)
    return acc


def _r_do_call(what, args):
    fn = _r_function(what, "what")
    items, names = _r_elements(args)
    return _r_call(fn, [(names[i] if names is not None and names[i] else None, item) for i, item in enumerate(items)])


def _r_Negate(f):
    fn = _r_function(f)
    return lambda *a, **k: _r_not(fn(*a, **k))


def _r_identity(x):
    return x


def _r_invisible(x=None):
    return x


# -- conditions ---------------------------------------------------------------------------------------------
def _r_message_text(args):
    return "".join("".join(_r_as_strings(a.value if type(a) is _RArg else a)) for a in args)


def _r_stop(*args, call_=True):
    """stop(…): an error whose message is the arguments pasted together."""
    if len(args) == 1 and type(args[0]) in (_RError, _RWarning):
        raise _RError(args[0].message)
    raise _RError(_r_message_text(args))


def _r_warning(*args, call_=True):
    """warning(…): a warning, which a tryCatch(…, warning = …) under way catches; its message, invisible."""
    text = _r_message_text(args)
    _r_warn(text)
    return text


def _r_message(*args, appendLF=True):
    _r_sys.stdout.flush()
    _r_sys.stderr.write(_r_message_text(args) + ("\n" if _r_isTRUE(appendLF) else ""))
    return None


def _r_conditionMessage(c):
    if type(c) in (_RError, _RWarning):
        return c.message
    raise _RError("no applicable method for 'conditionMessage' applied to an object of class \"" + _r_class(c) + "\"")


def _r_catching():
    """Count of the tryCatch(…, warning = …) under way: one more while the expression runs."""
    return _r_shared().catching


def _r_with_warnings(body, on_warning):
    """tryCatch(body(), warning = on_warning) for an expression."""
    depth = _r_shared().catching
    depth[0] += 1
    try:
        return body()
    except _RWarning as w:
        depth[0] -= 1
        try:
            return on_warning(w)
        finally:
            depth[0] += 1
    finally:
        depth[0] -= 1


def _r_try_error(body, on_error):
    """tryCatch(body(), error = on_error) for an expression."""
    try:
        return body()
    except _RError as e:
        return on_error(e)
    except RecursionError:
        return on_error(_RError("evaluation nested too deeply: infinite recursion / options(expressions=)?"))


def _r_suppressWarnings(body):
    depth = _r_shared().catching
    saved = depth[0]
    depth[0] = 0
    stream = _r_sys.stderr
    try:
        _r_sys.stderr = _r_Quiet()
        return body()
    finally:
        _r_sys.stderr = stream
        depth[0] = saved


class _r_Quiet:
    def write(self, text):
        return len(text)

    def flush(self):
        return None


def _r_stopifnot(*checks):
    """stopifnot(…): checks are (text of the expression, its value, whether the text is the message itself)."""
    for text, value, own in checks:
        t, items, _n = _r_v(value)
        if not (t == "logical" and all(v is True for v in items)):
            if own:
                raise _RError(text)
            raise _RError(f"{text} {'is' if len(items) == 1 else 'are'} not {'TRUE' if len(items) == 1 else 'all TRUE'}")
    return None


def _r_quit(save="default", status=0):
    _r_sys.stdout.flush()
    raise SystemExit(int(_r_num1(status, "status")[0]))


def _r_uncaught(kind, error, trace):
    """An error nobody catches: « Error: message », as Rscript writes it, and the exit status 1."""
    _r_sys.stdout.flush()
    if isinstance(error, (_RError, _RWarning)):
        print(f"Error: {error.message}", file=_r_sys.stderr)
    elif isinstance(error, RecursionError):
        print("Error: evaluation nested too deeply: infinite recursion / options(expressions=)?", file=_r_sys.stderr)
    else:
        _r_sys.__excepthook__(kind, error, trace)
        return
    print("Execution halted", file=_r_sys.stderr)


def _r_writeLines(text="", con=None, sep="\n"):
    """writeLines(text, con = stdout(), sep = "\\n")"""
    items, _names = _r_chars(text)
    separator = _r_string1(sep, "'sep'")
    (con or _r_sys.stdout).write("".join(("NA" if v is None else v) + separator for v in items))
    return None


def _r_catch_warnings():
    """with _r_catch_warnings(): the body of a tryCatch(…, warning = …): a warning stops it."""
    return _r_WarningScope()


class _r_WarningScope:
    def __enter__(self):
        _r_shared().catching[0] += 1

    def __exit__(self, kind, error, trace):
        _r_shared().catching[0] -= 1
        return False


def _r_switch(x, names, positions, default):
    """switch(x, …): the number of the branch to run (from 0), or -1 when none runs (the value is then NULL).

    names: the names that lead to each branch (a name whose alternative is empty leads to the next one); positions: for
    each alternative, its branch, or None when it is empty (a number x selects an alternative by its position)."""
    t, items, _names = _r_v(x)
    if len(items) != 1 or t not in ("logical", "integer", "double", "character"):
        raise _RError("EXPR must be a length 1 vector")
    v = items[0]
    if t == "character":
        if type(default) is str:  # no named alternative, or several unnamed ones: R stops (the message is given)
            raise _RError(default)
        if v is not None:
            for index, branch in enumerate(names):
                if v in branch:
                    return index
        return default
    if v is None or v != v:
        return -1
    k = int(v)
    if 1 <= k <= len(positions):
        if positions[k - 1] is None:
            raise _RError("empty alternative in numeric switch")
        return positions[k - 1]
    return -1


def _r_try_message(error, silent):
    if not _r_isTRUE(silent):
        _r_sys.stdout.flush()
        print(f"Error : {error.message}", file=_r_sys.stderr)


_R_INF = float("inf")
_R_NAN = float("nan")


def _r_try(body, error=None, warning=None, finally_=None):
    """tryCatch(expr, error = …, warning = …, finally = …) for an expression: body, error, warning and finally_ are functions.

    A handler runs outside the protected expression: an error in the warning handler is not caught by the error handler."""
    try:
        caught = None
        try:
            if warning is not None:
                with _r_catch_warnings():
                    return body()
            return body()
        except _RWarning as w:
            if warning is None:
                raise
            caught = (warning, w)
        except _RError as e:
            if error is None:
                raise
            caught = (error, e)
        handler, condition = caught
        return _r_function(handler, "handler")(condition)
    finally:
        if finally_ is not None:
            finally_()
