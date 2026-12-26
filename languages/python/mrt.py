"""MATLAB semantics, as GNU Octave 9 runs them, in Python: for code translated from MATLAB (languages/matlab).

A translated module copies the definitions it needs from this file (languages/python/from_matlab.py), so that the
Python program behaves like the MATLAB one run by Octave. A MATLAB value is a Python value:
- a 1x1 double is a Python float, a 1x1 logical a bool, a character row vector (1xN, N >= 1) a str, '' (0x0) the
  empty str; any other array of double, logical or char is a _MArray: its class, its size (rows, columns) and its
  items in column-major order (floats, bools, or one-character strings);
- a cell array is a _MCell (size and items), a scalar structure a _MStruct (its fields, in order), a function handle
  a _MFunc (the Python function and the text Octave shows for it); an error is a _MError (message, identifier).
Values are never modified in place: an assignment to x(i) builds a new value, so that MATLAB's copy semantics hold.
Every operator, index and function of MATLAB is a helper here (prefix _m_), with Octave's rules: implicit expansion,
1-based indexing with Octave's messages, growth on assignment, display of `format short`, printf's format recycling.
Complex numbers, integer classes and arrays of more than two dimensions are not reproduced: an operation that would
produce one stops the program with a message that says so.
"""
# ruff: noqa: N801, N802, N818, E501, PLR0911, PLR0912, PLR0913, PLR0915, C901, PLR2004, E741

import math as _m_math
import struct as _m_pack
import sys as _m_sys


# -- values ---------------------------------------------------------------------------------------------
def _m_shared():
    """The classes of MATLAB's values, one set for the whole program: every translated module uses the same classes,
    so that an array made by a module is an array for another, and an error raised by one is caught by another."""
    shared = _m_sys.modules.setdefault("_m_values", type(_m_sys)("_m_values"))
    if not hasattr(shared, "MArray"):

        class _MArray:
            """A double, logical or char array of two dimensions: class, rows, columns, items in column-major order."""

            __slots__ = ("cls", "r", "c", "d")

            def __init__(self, cls, r, c, d):
                self.cls, self.r, self.c, self.d = cls, r, c, d

            def __repr__(self):
                return f"_MArray({self.cls!r}, {self.r}, {self.c}, {self.d!r})"

        class _MCell:
            """A cell array: rows, columns, items (any values) in column-major order."""

            __slots__ = ("r", "c", "d")

            def __init__(self, r, c, d):
                self.r, self.c, self.d = r, c, d

            def __repr__(self):
                return f"_MCell({self.r}, {self.c}, {self.d!r})"

        class _MStruct:
            """A scalar structure: its fields, in the order they were created."""

            __slots__ = ("f",)

            def __init__(self, f):
                self.f = f

            def __repr__(self):
                return f"_MStruct({self.f!r})"

        class _MFunc:
            """A function handle: the Python function, and the text Octave shows (func2str)."""

            __slots__ = ("fn", "text")

            def __init__(self, fn, text):
                self.fn, self.text = fn, text

            def __call__(self, *args, nargout=1):
                return self.fn(*args, nargout=nargout)

            def __repr__(self):
                return f"_MFunc({self.text!r})"

        class _MError(Exception):
            """An error of MATLAB (error() or an error of Octave itself): its message and its identifier."""

            def __init__(self, message, identifier=""):
                super().__init__(message)
                self.message, self.identifier = message, identifier

            def __str__(self):
                return self.message

        class _MUnsupported(Exception):
            """What the translation does not reproduce, met while the program runs: not an error of MATLAB, so that no
            catch of the program takes it for one; it stops the program (status 2)."""

            def __init__(self, message):
                super().__init__(message)
                self.message = message

            def __str__(self):
                return self.message

        class _MColon:
            def __repr__(self):
                return "_M_COLON"

        class _MDiag(list):
            """The items of a diagonal matrix of Octave (eye(n) and what keeps it): shown with « Diagonal Matrix »."""

        class _MRangeList(list):
            """The items of a range a:b:c as Octave keeps it (until it is changed): it indexes a diagonal matrix
            without making it full."""

        shared.MArray, shared.MCell, shared.MStruct, shared.MFunc, shared.MError = _MArray, _MCell, _MStruct, _MFunc, _MError
        shared.MUnsupported = _MUnsupported
        shared.COLON = _MColon()
        shared.Diag, shared.RangeList = _MDiag, _MRangeList
        shared.DEPTH = [0]  # the calls of functions in progress (Octave stops at max_recursion_depth)
    return shared


_MArray = _m_shared().MArray
_MCell = _m_shared().MCell
_MStruct = _m_shared().MStruct
_MFunc = _m_shared().MFunc
_MError = _m_shared().MError
_MUnsupported = _m_shared().MUnsupported
_M_COLON = _m_shared().COLON
_M_DEPTH = _m_shared().DEPTH
_MDiag = _m_shared().Diag
_MRangeList = _m_shared().RangeList
_M_NUMERIC = (float, bool, str)


def _m_a(x):
    """A double, logical or char value as a _MArray (a scalar or a str boxed); None for a cell, a struct, a handle."""
    t = type(x)
    if t is float:
        return _MArray("double", 1, 1, [x])
    if t is bool:
        return _MArray("logical", 1, 1, [x])
    if t is str:
        return _MArray("char", 1, len(x), list(x)) if x else _MArray("char", 0, 0, [])
    if t is _MArray:
        return x
    if t is int:  # defensive: an int of Python is a double of MATLAB
        return _MArray("double", 1, 1, [float(x)])
    return None


def _m_o(cls, r, c, d):
    """The value of an array: a Python float, bool or str when it is a scalar or a character row."""
    if cls == "char":
        if r == 1 and c >= 1:
            return "".join(d)
        if r == 0 and c == 0:
            return ""
        return _MArray(cls, r, c, d)
    if r == 1 and c == 1:
        return d[0]
    return _MArray(cls, r, c, d)


def _m_class(x):
    t = type(x)
    if t is float:
        return "double"
    if t is bool:
        return "logical"
    if t is str:
        return "char"
    if t is _MArray:
        return x.cls
    if t is _MCell:
        return "cell"
    if t is _MStruct:
        return "struct"
    if t is _MFunc:
        return "function_handle"
    if t is _MError:
        return "struct"  # Octave 9: the error of a catch is a structure (message, identifier, stack)
    if t is int:
        return "double"
    raise _MUnsupported(f"codetranslator : valeur inattendue ({t.__name__})")


def _m_dims(x):
    """(rows, columns) of any value."""
    t = type(x)
    if t is float or t is bool:
        return 1, 1
    if t is str:
        return (1, len(x)) if x else (0, 0)
    if t is _MArray or t is _MCell:
        return x.r, x.c
    if x is _M_UNDEF:
        return 0, 0
    return 1, 1


def _m_numel(x):
    r, c = _m_dims(x)
    return r * c


def _m_tname(x):
    """The name Octave gives the type of a value in its messages (binary operator '+' not implemented for 'cell'…)."""
    t = type(x)
    if t is _MCell:
        return "cell"
    if t is _MStruct:
        return "scalar struct"
    if t is _MFunc:
        return "function handle"
    return "scalar" if _m_numel(x) == 1 else "matrix"


def _m_iname(x):
    """The name of a type in Octave's indexing messages (scalar cannot be indexed with {)."""
    t = type(x)
    if t is _MCell:
        return "cell"
    if t is _MStruct:
        return "scalar struct"
    if t is _MFunc:
        return "function handle"
    cls = _m_class(x)
    one = _m_numel(x) == 1
    if cls == "char":
        return "sq_string"
    if cls == "logical":
        return "bool" if one else "bool matrix"
    return "scalar" if one else "matrix"


def _m_otype(x):
    """The type name of Octave's 'wrong type argument' messages. A literal '' written as the argument itself is a
    null_sq_string there; once in a variable it is an sq_string, the name kept here."""
    return _m_iname(x)


def _m_fl(a):
    """The items of a _MArray as floats (logical as 0 and 1, char as its code)."""
    if a.cls == "double":
        return a.d
    if a.cls == "logical":
        return [1.0 if v else 0.0 for v in a.d]
    return [float(ord(v)) for v in a.d]


def _m_complex(what="cette opération"):
    raise _MUnsupported(f"codetranslator : {what} produirait un nombre complexe ; les nombres complexes ne sont pas pris en charge par la traduction")


def _m_unsupported(what):
    raise _MUnsupported(f"codetranslator : {what} n'est pas pris en charge par la traduction")


def _m_size_text(x):
    r, c = _m_dims(x)
    return f"{r}x{c}"


def _m_empty():
    return _MArray("double", 0, 0, [])


def _m_num_text(v):
    """A number in Octave's messages: an integer as is, any other with %g (x(2.5), x(nan))."""
    if v != v:
        return "nan"
    if v in (_m_math.inf, -_m_math.inf):
        return "inf" if v > 0 else "-inf"
    if v == int(v) and abs(v) < 1e16:
        return str(int(v))
    return "%g" % v


# -- numbers --------------------------------------------------------------------------------------------
def _m_div1(a, b):
    try:
        return a / b
    except ZeroDivisionError:
        if a != a or a == 0:
            return _m_math.nan
        return _m_math.copysign(_m_math.inf, a) * _m_math.copysign(1.0, b)


def _m_pow1(a, b):
    try:
        return _m_math.pow(a, b)
    except OverflowError:
        if a < 0 and b == int(b) and int(b) % 2:
            return -_m_math.inf
        return _m_math.inf
    except ValueError:
        if a == 0:  # 0 ^ negative
            if b == int(b) and int(b) % 2 and _m_math.copysign(1.0, a) < 0:
                return -_m_math.inf
            return _m_math.inf
        _m_complex("une puissance d'un nombre négatif par un exposant non entier")


def _m_round1(v):
    """round() of MATLAB: half away from zero (std::round)."""
    if v != v or v in (_m_math.inf, -_m_math.inf):
        return v
    a = abs(v)
    f = _m_math.floor(a)
    r = f + 1.0 if a - f >= 0.5 else f
    return _m_math.copysign(r, v)


def _m_fix1(v):
    if v != v or v in (_m_math.inf, -_m_math.inf):
        return v
    return _m_math.copysign(float(_m_math.trunc(v)), v)


def _m_mod1(x, y):
    """mod() of Octave: x - floor(x/y)*y, with the sign of y; 0 when y is not an integer and x/y is one, to the
    precision of a double."""
    if y == 0:
        return x
    q = x / y
    if _m_x_nint(y) != y and _m_near_int(q):
        r = 0.0
    else:
        r = x - y * _m_math.floor(q) if q == q and q not in (_m_math.inf, -_m_math.inf) else x - y * q
    if x != y:
        r = _m_math.copysign(r, y)
    return r


def _m_rem1(x, y):
    """rem() of Octave: x - fix(x/y)*y, with the sign of x."""
    if y == 0:
        return _m_math.nan
    q = x / y
    if _m_x_nint(y) != y and _m_near_int(q):
        r = 0.0
    else:
        r = x - y * float(_m_math.trunc(q)) if q == q and q not in (_m_math.inf, -_m_math.inf) else x - y * q
    if x != y:
        r = _m_math.copysign(r, x)
    return r


def _m_near_int(q):
    n = _m_x_nint(q)
    if n != n or n in (_m_math.inf, -_m_math.inf) or n == 0:
        return False
    return abs((q - n) / n) < 2.220446049250313e-16


def _m_x_nint(v):
    return _m_math.floor(v + 0.5) if v == v and v not in (_m_math.inf, -_m_math.inf) else v


# -- display (format short) -------------------------------------------------------------------------------
_M_WIDTH = 80  # the width of the terminal Octave assumes without one


def _m_single(v):
    """v rounded to single precision (inf beyond its range)."""
    try:
        return _m_pack.unpack("f", _m_pack.pack("f", v))[0]
    except OverflowError:
        return _m_math.inf


def _m_digits(v):
    """Number of digits of the integer part (calc_digits of Octave): 1 + floor(log10(v)), 0 for 0."""
    if v == 0:
        return 0
    return int(_m_math.floor(_m_math.log10(v))) + 1


def _m_real_format(values, scalar, fraction=False, integers=False):
    """The format of a real array: ("int", fw), ("fixed", fw, rd) or ("e", fw); values are floats (fraction: as if they
    were not all integers)."""
    finite = [abs(v) for v in values if v == v and v not in (_m_math.inf, -_m_math.inf)]
    inf_or_nan = len(finite) != len(values)
    if scalar:
        all_int = all(v == _m_math.floor(v) for v in finite)
    else:  # Octave tests the items of a matrix in single precision: [3.0000001 1] is shown as integers
        all_int = all(_m_single(v) == _m_math.floor(_m_single(v)) for v in finite)
    max_abs = max(finite) if finite else 0.0
    min_abs = min(finite) if finite else 0.0
    x_max = _m_digits(max_abs)
    x_min = _m_digits(min_abs)
    prec = 5
    if (all_int or integers) and not fraction:
        digits = max(x_max, x_min)
        fw = 2 if digits <= 0 else digits + 1
        if inf_or_nan and fw < 4:
            fw = 4
        if fw > (8 if scalar else 7):
            return _m_e_format(values)
        return ("int", fw)
    lds, rds = [], []
    for x in (x_max, x_min):
        if x > 0:
            lds.append(x)
            rds.append(prec - x if prec > x else prec)
        elif x < 0:
            lds.append(1)
            rds.append(prec - x if prec > x else prec)
        else:
            lds.append(1)
            rds.append(prec - 1 if prec > 1 else prec)
    ld, rd = max(lds), max(rds)
    fw = 1 + ld + 1 + rd
    if inf_or_nan and fw < 4:
        fw = 4
    if fw >= 10:
        return _m_e_format(values)
    return ("fixed", fw, rd)


def _m_range_format(items, values):
    """The format of a range a:b:c as Octave shows it: digits counted from its base and its limit, and one more column
    than a matrix when its items are not all integers."""
    fmt = _m_real_format(values, False)
    if fmt[0] == "int":
        return _m_real_format([items.base, items.limit], False, False, True)
    fmt = _m_real_format([items.base, items.limit], False, True)
    if fmt[0] == "e":
        fmt = _m_e_format(values)
        return ("e", fmt[1] + 1)
    return ("fixed", fmt[1] + 1, fmt[2])


def _m_e_format(values):
    width = 0
    for v in values:
        if v == v and v not in (_m_math.inf, -_m_math.inf):
            width = max(width, len("%.4e" % abs(v)))
    return ("e", 1 + max(width, 10))


def _m_fmt_item(v, fmt):
    """One number in a given format, right-aligned in the field width (an exact zero is written 0)."""
    kind, fw = fmt[0], fmt[1]
    if v != v:
        text = "NaN"
    elif v in (_m_math.inf, -_m_math.inf):
        text = "Inf" if v > 0 else "-Inf"
    elif v == 0:
        text = "0"
    elif kind == "int":
        text = "%.0f" % v
    elif kind == "fixed":
        text = "%.*f" % (fmt[2], v)
    else:
        text = "%.4e" % v
    return text.rjust(fw)


def _m_scalar_text(v):
    """A double scalar as Octave shows it after `x = `."""
    return _m_fmt_item(v, _m_real_format([v], True)).strip()


def _m_columns(rows_text, fw, ncols, nrows, sep, extra=0, chunk_extra=None):
    """Lines of a matrix, cut in chunks of columns that fit the width of the terminal (Columns 1 through 8:); `extra`
    is the indentation of the value (in a cell, a structure), which Octave takes from the width."""
    width = fw + sep
    if ncols * width <= _M_WIDTH - extra:
        return [None], [list(range(ncols))]
    per = max(1, (_M_WIDTH - (extra if chunk_extra is None else chunk_extra)) // width)
    chunks = []
    headers = []
    for start in range(0, ncols, per):
        cols = list(range(start, min(ncols, start + per)))
        if len(cols) == 1:
            headers.append(f" Column {cols[0] + 1}:")
        elif len(cols) == 2 and start + 2 == ncols:
            headers.append(f" Columns {cols[0] + 1} and {cols[1] + 1}:")
        else:
            headers.append(f" Columns {cols[0] + 1} through {cols[-1] + 1}:")
        chunks.append(cols)
    return headers, chunks


def _m_matrix_lines(a, named, extra=0):
    """The lines of a non-empty double or logical matrix (named: as after `x =`, with the blank lines; extra: the
    indentation of the value)."""
    r, c = a.r, a.c
    if a.cls == "logical":
        fw, items = 1, [("1" if v else "0") for v in a.d]
        sep = 2
    else:
        values = _m_fl(a)
        fmt = _m_range_format(a.d, values) if type(a.d) is _MRangeList else _m_real_format(values, False)
        fw = fmt[1]
        items = [_m_fmt_item(v, fmt) for v in values]
        sep = 2
    ranged = type(a.d) is _MRangeList and a.cls == "double"
    headers, chunks = _m_columns(None, fw, c, r, sep, extra, 0 if ranged else None)  # Octave cuts a range by the full width
    lines = []
    for header, cols in zip(headers, chunks, strict=True):
        if header is not None:
            lines.append(header)
            lines.append("")
        for i in range(r):
            lines.append("".join(" " * sep + items[j * r + i].rjust(fw) for j in cols))
        if header is not None and named:
            lines.append("")
        elif header is not None:
            lines.append("")
    if headers[0] is not None and lines and lines[-1] == "":
        lines.pop()
    return lines


def _m_display(name, x, indent=""):
    """The text of `name = value` (a statement without a semicolon), as Octave writes it."""
    out = []
    _m_display_into(out, name, x, indent)
    return "".join(out)


def _m_display_into(out, name, x, indent):
    t = type(x)
    if t is float:
        out.append(f"{indent}{name} = {_m_scalar_text(x)}\n")
        return
    if t is bool:
        out.append(f"{indent}{name} = {1 if x else 0}\n")
        return
    if t is str:
        out.append(f"{indent}{name} = {x}\n")
        return
    if t is _MArray:
        if x.r == 0 or x.c == 0:
            if x.cls == "char" and x.r <= 1:
                out.append(f"{indent}{name} = \n")
            else:
                out.append(f"{indent}{name} = [](%dx%d)\n" % (x.r, x.c))
            return
        if x.cls == "char":
            out.append(f"{indent}{name} =\n\n")
            for i in range(x.r):
                out.append(indent + "".join(x.d[j * x.r + i] for j in range(x.c)) + "\n")
            out.append("\n")
            return
        out.append(f"{indent}{name} =\n\n")
        if type(x.d) is _MDiag:
            out.append("Diagonal Matrix\n\n")
        for line in _m_matrix_lines(x, True, len(indent)):
            out.append((indent + line).rstrip() + "\n" if not line.strip() else indent + line + "\n")
        out.append("\n")
        return
    if t is _MCell:
        if x.r == 0 or x.c == 0:
            out.append(f"{indent}{name} = {{}}(%dx%d)\n" % (x.r, x.c))
            return
        out.append(f"{indent}{name} =\n")
        _m_cell_body(out, x, indent)
        out.append("\n")
        return
    if t is _MStruct:
        out.append(f"{indent}{name} =\n\n")
        out.append(f"{indent}  scalar structure containing the fields:\n\n")
        _m_struct_body(out, x, indent + "    ")
        out.append("\n")
        return
    if t is _MFunc:
        if x.text.startswith("@("):
            out.append(f"{indent}{name} =\n\n{indent}{x.text}\n\n")
        else:
            out.append(f"{indent}{name} = @{x.text}\n" if not x.text.startswith("@") else f"{indent}{name} = {x.text}\n")
        return
    if t is _MError:  # Octave shows its stack: the files and lines of the program, which the translation does not keep
        _m_unsupported("l'affichage de l'erreur d'un catch (sa pile d'appels)")
    out.append(f"{indent}{name} = {x!r}\n")


def _m_cell_body(out, x, indent):
    out.append(f"{indent}{{\n")
    for j in range(x.c):
        for i in range(x.r):
            item = x.d[j * x.r + i]
            label = f"[{i + 1},{j + 1}]"
            _m_cell_item(out, label, item, indent + "  ")
    out.append(f"{indent}}}\n")


def _m_cell_item(out, label, item, indent):
    t = type(item)
    if t is _MCell:
        if item.r == 0 or item.c == 0:
            out.append(f"{indent}{label} = {{}}(%dx%d)\n" % (item.r, item.c))
            return
        out.append(f"{indent}{label} =\n")
        _m_cell_body(out, item, indent)
        out.append("\n")
        return
    if t is _MStruct:
        out.append(f"{indent}{label} =\n\n")
        out.append(f"{indent}  scalar structure containing the fields:\n\n")
        _m_struct_body(out, item, indent + "    ")
        out.append("\n")
        return
    if t is _MFunc:
        out.append(f"{indent}{label} =\n\n{indent}{_m_htext(item)}\n\n" if item.text.startswith("@(") else f"{indent}{label} = {_m_htext(item)}\n")
        return
    _m_display_into(out, label, item, indent)


def _m_htext(f):
    return f.text if f.text.startswith("@") else "@" + f.text


def _m_struct_body(out, x, indent):
    for key, value in x.f.items():
        t = type(value)
        if t is _MStruct:
            out.append(f"{indent}{key} =\n\n")
            out.append(f"{indent}  scalar structure containing the fields:\n\n")
            _m_struct_body(out, value, indent + "    ")
            out.append("\n")
        elif t is _MCell:
            if value.r == 0 or value.c == 0:
                out.append(f"{indent}{key} = {{}}(%dx%d)\n" % (value.r, value.c))
            else:
                out.append(f"{indent}{key} =\n")
                _m_cell_body(out, value, indent)
                out.append("\n")
        elif t is _MFunc:
            if value.text.startswith("@("):
                out.append(f"{indent}{key} =\n\n{indent}{value.text}\n\n")
            else:
                out.append(f"{indent}{key} = {_m_htext(value)}\n")
        else:
            _m_display_into(out, key, value, indent)


def _m_show(name, x):
    """A statement without a semicolon: Octave shows the value it assigns (or ans)."""
    if x is None:
        return
    _m_sys.stdout.write(_m_display(name, x))


def _m_disp_text(x):
    t = type(x)
    if t is float:
        return _m_scalar_text(x) + "\n"
    if t is bool:
        return ("1" if x else "0") + "\n"
    if t is str:
        return x + "\n"
    if t is _MArray:
        if x.r == 0 or x.c == 0:
            if x.cls == "char":
                return "\n" if x.r <= 1 else ""
            return "[](%dx%d)\n" % (x.r, x.c)
        if x.cls == "char":
            return "".join("".join(x.d[j * x.r + i] for j in range(x.c)) + "\n" for i in range(x.r))
        header = "Diagonal Matrix\n\n" if type(x.d) is _MDiag else ""
        return header + "".join(line + "\n" for line in _m_matrix_lines(x, False))
    if t is _MCell:
        if x.r == 0 or x.c == 0:
            return "{}(%dx%d)\n" % (x.r, x.c)
        out = []
        _m_cell_body(out, x, "")
        return "".join(out)
    if t is _MStruct:
        out = []
        _m_struct_body(out, x, "    ")
        return "".join(out)
    if t is _MFunc:
        return _m_htext(x) + "\n"
    return repr(x) + "\n"


def _m_disp(x, nargout=0):
    _m_need(x, "disp")
    text = _m_disp_text(x)
    if nargout:
        return text
    _m_sys.stdout.write(text)
    return None


def _m_need(x, fn):
    if x is None:
        raise _MError(f"Invalid call to {fn}", "Octave:invalid-fun-call")


# -- errors -----------------------------------------------------------------------------------------------
def _m_assert(cond, *rest, nargout=0, text=None):
    """assert(cond), assert(cond, fmt, …): assert.m of Octave 9; assert(observed, expected) is not reproduced."""
    if rest and not (_m_class(cond) == "logical" and _m_ischar(rest[0])):
        _m_unsupported("assert(observé, attendu) (la comparaison détaillée d'Octave)")
    a = _m_a(cond)
    if a is not None and a.cls != "char" and a.r * a.c and all(v != 0 for v in _m_fl(a)):
        return None
    if rest:
        _m_error(*rest)
    if text is None:
        _m_unsupported("assert appelé par une poignée")
    raise _MError(f"assert {text} failed")


def _m_error(*args, nargout=0):
    """error(msg), error(fmt, …), error(id, fmt, …): the identifier is the first argument when it looks like one
    (component:component, no space) and other arguments follow."""
    if not args:
        raise _MError("Invalid call to error", "Octave:invalid-fun-call")
    first = args[0]
    if type(first) is _MError:
        raise _MError(first.message, first.identifier)
    if type(first) is _MStruct:
        message = first.f.get("message", "")
        identifier = first.f.get("identifier", "")
        if message == "":
            return None
        raise _MError(_m_text(message), _m_text(identifier) if identifier != "" else "")
    identifier = ""
    rest = list(args)
    if len(rest) > 1 and _m_is_id(first):
        identifier = first
        rest = rest[1:]
    fmt = rest[0]
    if not _m_ischar(fmt):
        _m_unsupported("error() sans message texte")
    if len(args) == 1:  # error('text'): the text as is, no format
        if _m_is_id(fmt):
            raise _MError(f"call to error with message identifier '{fmt}' requires message")
        raise _MError(_m_text(fmt), "")
    raise _MError(_m_format(rest[0], rest[1:], "sprintf"), identifier)


def _m_is_id(x):
    if type(x) is not str or ":" not in x or " " in x or x.endswith(":") or x.startswith(":"):
        return False
    return all(part and (part[0].isalpha() or part[0] == "_") and all(ch.isalnum() or ch in "_-" for ch in part) for part in x.split(":"))


def _m_warning(*args, nargout=0):
    """warning(msg) or warning(id, fmt, …): « warning: … » on the error stream, as Octave."""
    if not args:
        return None
    rest = list(args)
    if len(rest) > 1 and _m_is_id(rest[0]):
        rest = rest[1:]
    if type(rest[0]) is str and rest[0] in ("off", "on", "error", "query") and len(args) <= 2:
        _m_unsupported("warning('" + rest[0] + "', …)")
    message = _m_format(rest[0], rest[1:], "sprintf") if len(rest) > 1 or "%" in _m_text(rest[0]) or "\\" in _m_text(rest[0]) else _m_text(rest[0])
    _m_sys.stdout.flush()
    _m_sys.stderr.write(f"warning: {message}\n")
    _m_sys.stderr.flush()
    return None


def _m_rethrow(err, nargout=0):
    if type(err) is _MError:
        raise _MError(err.message, err.identifier)
    if type(err) is _MStruct:
        raise _MError(_m_text(err.f.get("message", "")), _m_text(err.f.get("identifier", "")))
    raise _MError("rethrow: ERR must be a struct")


def _m_caught(exc):
    """The MException of a catch: an error of MATLAB, or a Python error the translation raised for one."""
    if type(exc) is _MError:
        return exc
    if isinstance(exc, RecursionError):
        return _MError("max_recursion_depth exceeded", "Octave:recursion-depth")
    return exc


def _m_main():
    """The program starts: an error nobody catches shown as octave-cli shows it."""
    _m_sys.excepthook = _m_uncaught


def _m_uncaught(kind, exc, tb):
    """An error nobody catches: « error: message » on the error stream and the exit status 1, as octave-cli."""
    if issubclass(kind, _MError):
        _m_sys.stdout.flush()
        _m_sys.stderr.write(f"error: {exc.message}\n")
        _m_sys.stderr.flush()
        _m_sys.exit(1)
    if issubclass(kind, RecursionError):
        _m_sys.stdout.flush()
        _m_sys.stderr.write("error: max_recursion_depth exceeded\n")
        _m_sys.exit(1)
    if issubclass(kind, _MUnsupported):  # never a status Octave gives for an error: the run differs, visibly
        _m_sys.stdout.flush()
        _m_sys.stderr.write(f"{exc.message}\n")
        _m_sys.stderr.flush()
        _m_sys.exit(2)
    _m_sys.__excepthook__(kind, exc, tb)


def _m_text(x):
    """A char value as a Python string (a char matrix read in column-major order)."""
    if type(x) is str:
        return x
    a = _m_a(x)
    if a is None:
        raise _MError("expected a string value")
    if a.cls == "char":
        return "".join(a.d)
    return "".join(_m_chr(v) for v in _m_fl(a))


def _m_high_char():
    _m_unsupported("un caractère de code 128 à 255 obtenu d'un nombre (Octave l'écrit comme un octet seul et l'ordonne comme un "
                   "octet signé)")


def _m_chr(v):
    if 127 < v <= 255:
        _m_high_char()
    if v != v or v < 0 or v > 255:
        return "\x00"
    try:
        return chr(int(v))
    except (OverflowError, ValueError):
        return "\x00"


def _m_ischar(x):
    return type(x) is str or (type(x) is _MArray and x.cls == "char")


# -- truth --------------------------------------------------------------------------------------------------
def _m_true(x):
    """The condition of if and while: every item nonzero, and at least one."""
    t = type(x)
    if t is bool:
        return x
    if t is float:
        if x != x:
            raise _MError("invalid conversion from NaN to logical")
        return x != 0
    if t is str:
        return all(ch != "\x00" for ch in x) and x != ""
    if t is _MArray:
        if not x.d:
            return False
        if x.cls == "logical":
            return all(x.d)
        values = _m_fl(x)
        for v in values:
            if v != v:
                raise _MError("invalid conversion from NaN to logical")
        return all(v != 0 for v in values)
    if t is _MCell:
        raise _MError("invalid conversion from cell array to logical value")
    if t is _MStruct or t is _MFunc:  # Octave: a structure or a function handle is false
        return False
    raise _MError("invalid conversion to logical value")


def _m_sc(x, op):
    """An operand of || or &&: Octave reduces an array with all() (MATLAB would refuse it); an empty array is false."""
    t = type(x)
    if t is bool:
        return x
    if t is float:
        if x != x:
            raise _MError("invalid conversion from NaN to logical")
        return x != 0
    if t is _MCell:
        raise _MError("invalid conversion from cell array to logical value")
    if t is _MStruct or t is _MFunc:
        return False
    a = _m_a(x)
    if not a.d:
        return False
    if a.cls == "logical":
        return all(a.d)
    values = _m_fl(a)
    for v in values:
        if v != v:
            raise _MError("invalid conversion from NaN to logical")
    return all(v != 0 for v in values)


# -- operators ----------------------------------------------------------------------------------------------
_M_OPNAMES = {
    "+": "operator +", "-": "operator -", ".*": "product", "./": "quotient", ".\\": "quotient", ".^": "operator .^",
    "==": "mx_el_eq", "~=": "mx_el_ne", "<": "mx_el_lt", "<=": "mx_el_le", ">": "mx_el_gt", ">=": "mx_el_ge",
    "&": "mx_el_and", "|": "mx_el_or",
}


def _m_operands(x, y, op):
    a = _m_a(x)
    b = _m_a(y)
    if a is None or b is None:
        if type(x) is _MCell and type(y) is _MCell and op in ("==", "~="):
            raise _MError(f"binary operator '{op}' not implemented for 'cell' by 'cell' operations")
        raise _MError(f"binary operator '{_m_opshow(op)}' not implemented for '{_m_tname(x)}' by '{_m_tname(y)}' operations")
    return a, b


def _m_opshow(op):
    return {"~=": "!=", ".\\": ".\\"}.get(op, op)


def _m_shape2(a, b, op):
    """The size of an elementwise result (implicit expansion), or Octave's error."""
    if a.r == b.r:
        r = a.r
    elif a.r == 1:
        r = b.r
    elif b.r == 1:
        r = a.r
    else:
        r = -1
    if a.c == b.c:
        c = a.c
    elif a.c == 1:
        c = b.c
    elif b.c == 1:
        c = a.c
    else:
        c = -1
    if r < 0 or c < 0:
        if op == ".\\":
            a, b = b, a
        raise _MError(f"{_M_OPNAMES.get(op, op)}: nonconformant arguments (op1 is {a.r}x{a.c}, op2 is {b.r}x{b.c})", "Octave:nonconformant-args")
    return r, c


def _m_elementwise(x, y, op, fn, cls="double"):
    """An elementwise operator on two arrays: fn on floats, with implicit expansion."""
    tx, ty = type(x), type(y)
    if tx is float and ty is float:
        return fn(x, y)
    a, b = _m_operands(x, y, op)
    if a.r * a.c == 1 and b.r * b.c == 1:
        return fn(_m_fl(a)[0], _m_fl(b)[0])
    r, c = _m_shape2(a, b, op)
    av, bv = _m_fl(a), _m_fl(b)
    if a.r == r and a.c == c and b.r == r and b.c == c:
        d = [fn(p, q) for p, q in zip(av, bv, strict=True)]
    elif b.r * b.c == 1:
        q = bv[0]
        d = [fn(p, q) for p in av] if a.r == r and a.c == c else [fn(av[_m_bidx(a, i, j)], q) for j in range(c) for i in range(r)]
    elif a.r * a.c == 1:
        p = av[0]
        d = [fn(p, q) for q in bv] if b.r == r and b.c == c else [fn(p, bv[_m_bidx(b, i, j)]) for j in range(c) for i in range(r)]
    else:
        d = [fn(av[_m_bidx(a, i, j)], bv[_m_bidx(b, i, j)]) for j in range(c) for i in range(r)]
    return _m_o(cls, r, c, d)


def _m_bidx(a, i, j):
    return (0 if a.c == 1 else j) * a.r + (0 if a.r == 1 else i)


def _m_plus(x, y, nargout=1):
    value = _m_elementwise(x, y, "+", lambda p, q: p + q)
    return _m_keep_diag(x, value) if _m_isdiag(x) and _m_isdiag(y) else value


def _m_minus(x, y, nargout=1):
    value = _m_elementwise(x, y, "-", lambda p, q: p - q)
    return _m_keep_diag(x, value) if _m_isdiag(x) and _m_isdiag(y) else value


def _m_times(x, y, nargout=1):
    return _m_elementwise(x, y, ".*", lambda p, q: p * q)


def _m_rdivide(x, y, nargout=1):
    return _m_elementwise(x, y, "./", _m_div1)


def _m_ldivide(x, y, nargout=1):
    return _m_elementwise(x, y, ".\\", lambda p, q: _m_div1(q, p))


def _m_power(x, y, nargout=1):
    return _m_elementwise(x, y, ".^", _m_pow1)


def _m_eq(x, y, nargout=1):
    if _m_ischar(x) and _m_ischar(y) and type(x) is str and type(y) is str and len(x) == len(y) == 1:
        return x == y
    return _m_elementwise(x, y, "==", lambda p, q: p == q, "logical")


def _m_ne(x, y, nargout=1):
    return _m_elementwise(x, y, "~=", lambda p, q: p != q, "logical")


def _m_lt(x, y, nargout=1):
    return _m_elementwise(x, y, "<", lambda p, q: p < q, "logical")


def _m_le(x, y, nargout=1):
    return _m_elementwise(x, y, "<=", lambda p, q: p <= q, "logical")


def _m_gt(x, y, nargout=1):
    return _m_elementwise(x, y, ">", lambda p, q: p > q, "logical")


def _m_ge(x, y, nargout=1):
    return _m_elementwise(x, y, ">=", lambda p, q: p >= q, "logical")


def _m_lg(p):
    if p != p:
        raise _MError("invalid conversion from NaN to logical")
    return p != 0


def _m_and(x, y, nargout=1):
    return _m_elementwise(x, y, "&", lambda p, q: _m_lg(p) and _m_lg(q), "logical")


def _m_or(x, y, nargout=1):
    return _m_elementwise(x, y, "|", lambda p, q: _m_lg(p) or _m_lg(q), "logical")


def _m_xor(x, y, nargout=1):
    for v in (x, y):  # xor converts its arguments with logical()
        if type(v) is _MCell or type(v) is _MStruct or type(v) is _MFunc or _m_class(v) == "char":
            raise _MError(f"logical: wrong type argument '{_m_iname(v)}'")
    a, b = _m_a(x), _m_a(y)
    if a is not None and b is not None and not ((a.r == b.r or a.r == 1 or b.r == 1) and (a.c == b.c or a.c == 1 or b.c == 1)):
        raise _MError("xor: X and Y must be of compatible size or scalars")
    return _m_elementwise(x, y, "xor", lambda p, q: _m_lg(p) != _m_lg(q), "logical")


def _m_unary(x, op, fn, cls="double"):
    t = type(x)
    if t is float:
        return fn(x)
    a = _m_a(x)
    if a is None:
        raise _MError(f"unary operator '{op}' not implemented for '{_m_tname(x)}' operands")
    return _m_o(cls, a.r, a.c, [fn(v) for v in _m_fl(a)])


def _m_uminus(x, nargout=1):
    value = _m_unary(x, "-", lambda v: -v)
    return _m_keep_diag(x, value) if _m_isdiag(x) else value


def _m_uplus(x, nargout=1):
    return _m_unary(x, "+", lambda v: v)


def _m_not(x, nargout=1):
    if type(x) is bool:
        return not x
    return _m_unary(x, "!", lambda v: not _m_lg(v), "logical")


def _m_transpose(x, nargout=1, op=".'"):
    t = type(x)
    if t is float or t is bool:
        return x
    if t is _MCell:
        return _MCell(x.c, x.r, [x.d[j * x.r + i] for i in range(x.r) for j in range(x.c)])
    if t is _MStruct or t is _MFunc:
        if t is _MFunc:
            raise _MError(f"unary operator '{op}' not implemented for 'function handle' operands")
        return x
    a = _m_a(x)
    value = _m_o(a.cls, a.c, a.r, [a.d[j * a.r + i] for i in range(a.r) for j in range(a.c)])
    return _m_keep_diag(x, value) if _m_isdiag(x) else value


def _m_mtimes(x, y, nargout=1):
    """* : a product of matrices, or elementwise when one operand is a scalar."""
    if type(x) is float and type(y) is float:
        return x * y
    a, b = _m_operands(x, y, "*")
    if a.r * a.c == 1 or b.r * b.c == 1:
        value = _m_elementwise(a, b, ".*", lambda p, q: p * q)
        return _m_keep_diag(x, value) if _m_isdiag(x) or _m_isdiag(y) else value
    if _m_isdiag(x) and _m_isdiag(y) and a.c == b.r:
        return _m_keep_diag(x, _m_mtimes(_MArray("double", a.r, a.c, list(a.d)), _MArray("double", b.r, b.c, list(b.d))))
    if a.c != b.r:
        raise _MError(f"operator *: nonconformant arguments (op1 is {a.r}x{a.c}, op2 is {b.r}x{b.c})", "Octave:nonconformant-args")
    av, bv = _m_fl(a), _m_fl(b)
    n = a.c
    d = []
    for j in range(b.c):
        for i in range(a.r):
            total = 0.0
            for k in range(n):
                total += av[k * a.r + i] * bv[j * b.r + k]
            d.append(total)
    return _m_o("double", a.r, b.c, d)


def _m_mrdivide(x, y, nargout=1):
    """/ : by a scalar only (a system of equations is not reproduced)."""
    if type(y) is float or (_m_a(y) is not None and _m_numel(y) == 1):
        value = _m_rdivide(x, y)
        return _m_keep_diag(x, value) if _m_isdiag(x) else value
    a, b = _m_operands(x, y, "/")
    if a.c != b.c:
        raise _MError(f"operator /: nonconformant arguments (op1 is {a.r}x{a.c}, op2 is {b.r}x{b.c})", "Octave:nonconformant-args")
    _m_unsupported("la division matricielle / par une matrice")


def _m_mldivide(x, y, nargout=1):
    if type(x) is float or (_m_a(x) is not None and _m_numel(x) == 1):
        value = _m_ldivide(x, y)
        return _m_keep_diag(y, value) if _m_isdiag(y) else value
    a, b = _m_operands(x, y, "\\")
    if a.r != b.r:
        raise _MError(f"operator \\: nonconformant arguments (op1 is {a.r}x{a.c}, op2 is {b.r}x{b.c})", "Octave:nonconformant-args")
    _m_unsupported("la division matricielle \\ (résolution d'un système)")


def _m_mpower(x, y, nargout=1):
    """^ : a power of scalars; a square matrix to a natural power, by squaring as Octave does (xpow.cc); other powers
    of matrices (inverse, eigenvalues) are not reproduced."""
    if type(x) is float and type(y) is float:
        return _m_pow1(x, y)
    a, b = _m_operands(x, y, "^")
    scalar_a, scalar_b = a.r * a.c == 1, b.r * b.c == 1
    if scalar_a and scalar_b:
        return _m_pow1(_m_fl(a)[0], _m_fl(b)[0])
    if not scalar_a and not scalar_b:
        raise _MError("can't do A ^ B for A and B both matrices")
    if (a.r != a.c) if scalar_b else (b.r != b.c):
        raise _MError("for x^y, only square matrix arguments are permitted and one argument must be scalar.  Use .^ for elementwise power.")
    if scalar_a:
        _m_unsupported("un scalaire à la puissance ^ d'une matrice (écrivez .^ pour une puissance élément par élément)")
    n = _m_fl(b)[0]
    if n != n or n < 0 or n != int(n) or n > 2 ** 31:
        _m_unsupported("la puissance ^ d'une matrice par un nombre négatif ou non entier (écrivez .^ pour une puissance élément par élément)")
    base = _MArray("double", a.r, a.c, list(_m_fl(a)))
    count = int(n)
    if count == 0:
        return _m_eye(float(a.r))  # a diagonal matrix, as in Octave
    result = base
    count -= 1
    while count > 0:
        if count & 1:
            result = _m_a(_m_mtimes(base, result))  # atmp * result, the order of Octave (bug #52706)
        count >>= 1
        if count > 0:
            base = _m_a(_m_mtimes(base, base))
    return _m_o("double", result.r, result.c, list(result.d))


# -- ranges ---------------------------------------------------------------------------------------------------
def _m_tfloor(x, ct):
    """Hagerty's tolerant floor (FL5), as Octave counts the items of a range."""
    q = 1.0 if x >= 0 else 1.0 - ct
    rmax = q / (2.0 - ct)
    t1 = 1.0 + _m_math.floor(x)
    t1 = (ct / q) * (-t1 if t1 < 0 else t1)
    t1 = rmax if rmax < t1 else t1
    t1 = ct if ct > t1 else t1
    t1 = _m_math.floor(x + t1)
    if x <= 0 or (t1 - x) < rmax:
        return t1
    return t1 - 1.0


def _m_teq(u, v):
    """Equal within 3 eps of the larger magnitude (xteq of Octave's ranges)."""
    return abs(u - v) < max(abs(u), abs(v)) * 3.0 * 2.220446049250313e-16


def _m_range_scalar(x):
    """An operand of a range: its first item (Octave warns when there are more), None when it is empty."""
    a = _m_a(x)
    if a is None or a.cls == "logical":
        raise _MError("invalid types found in range expression")
    if not a.d:
        return None
    if len(a.d) > 1:
        _m_sys.stdout.flush()
        _m_sys.stderr.write("warning: colon arguments should be scalars\n")
    return _m_fl(a)[0]


def _m_range(start, step, stop):
    """start:step:stop (step is None for start:stop): a row, counted as Octave counts it; of chars when an end is a char."""
    base = _m_range_scalar(start)
    inc = 1.0 if step is None else _m_range_scalar(step)
    limit = _m_range_scalar(stop)
    cls = "char" if _m_ischar(start) or _m_ischar(stop) else "double"
    if base is None or inc is None or limit is None:
        return _MArray(cls, 1, 0, [])
    if base != base or inc != inc or limit != limit:
        return _m_math.nan
    if inc == 0 or (limit > base and inc < 0) or (limit < base and inc > 0):
        return _MArray(cls, 1, 0, [])
    infinite = (_m_math.inf, -_m_math.inf)
    if base in infinite or limit in infinite:
        raise _MError("range with infinite number of elements cannot be stored")
    if inc in infinite:
        return _m_o(cls, 1, 1, [base if cls == "double" else _m_chr(base)])
    ct = 3.0 * 2.220446049250313e-16
    tmp = _m_tfloor((limit - base + inc) / inc, ct)
    n = int(tmp) if tmp > 0 else 0
    if not _m_teq(base + (n - 1) * inc, limit):  # so that 0:0.1:1 ends on 1
        if _m_teq(base + (n - 2) * inc, limit):
            n -= 1
        elif _m_teq(base + n * inc, limit):
            n += 1
    if n == 2 and ((inc > 0 and base + inc > limit) or (inc < 0 and base + inc < limit)):
        n = 1  # observed in Octave 9: a second item beyond the limit is dropped
    if n <= 0:
        return _MArray(cls, 1, 0, [])
    final = base + (n - 1) * inc
    if (inc > 0 and final >= limit) or (inc < 0 and final <= limit):
        final = limit
    if base == int(base) and inc == int(inc):
        final = _m_round1(final)
    d = [base]
    for i in range(1, n - 1):
        d.append(base + i * inc)
    if n > 1:
        d.append(final)
    if cls == "char":
        return _m_o(cls, 1, n, [_m_chr(v) for v in d])
    items = _MRangeList(d)
    items.base, items.limit = base, limit  # Octave shows a range from its base and its limit
    return _m_o(cls, 1, n, items)


# -- concatenation ----------------------------------------------------------------------------------------------
def _m_cat(rows):
    """[a, b; c, d]: each row concatenated horizontally, then the rows vertically, with Octave's rules of classes."""
    built = [_m_hcat(row) for row in rows]
    return _m_vcat(built)


def _m_concat_class(items):
    """The class of a concatenation: cell if any item is a cell, char if any is char, double unless all are logical."""
    classes = {_m_class(v) for v in items}
    if "cell" in classes:
        return "cell"
    if "struct" in classes or "function_handle" in classes or "MException" in classes:
        if len(items) == 1:
            return classes.pop()
        if classes <= {"struct"} or "struct" in classes:
            _m_unsupported("un tableau de structures")
        raise _MError("concatenation operator not implemented for 'function handle' by 'function handle' operations" if classes == {"function_handle"}
                      else "concatenation operator not implemented for '" + _m_tname(items[0]) + "' by '" + _m_tname(items[1]) + "' operations")
    if "char" in classes:
        return "char"
    if classes == {"logical"}:
        return "logical"
    return "double"


def _m_cat_dims(arrays, horizontal):
    """The size of a concatenation, by the rule of Octave (dim_vector::hvcat): sizes that agree add up; a 0x0 array, and
    a 1x0 or 0x1 array, give way to the others."""
    dv = None
    for a in arrays:
        dvb = (a.r, a.c)
        if dv is None:
            dv = dvb
            continue
        if horizontal and dv[0] == dvb[0]:
            dv = (dv[0], dv[1] + dvb[1])
        elif not horizontal and dv[1] == dvb[1]:
            dv = (dv[0] + dvb[0], dv[1])
        elif dvb == (0, 0):
            pass
        elif dv == (0, 0):
            dv = dvb
        elif dvb[0] + dvb[1] == 1:
            if dv[0] + dv[1] == 1:
                dv = (0, 0)
        elif dv[0] + dv[1] == 1:
            dv = dvb
        else:
            which = "horizontal" if horizontal else "vertical"
            raise _MError(f"{which} dimensions mismatch ({dv[0]}x{dv[1]} vs {dvb[0]}x{dvb[1]})")
    return dv


def _m_char_warning(items, cls):
    """Octave warns of numbers joined to characters once the sizes agree."""
    if cls == "char" and {_m_class(v) for v in items} & {"double", "logical"}:
        _m_sys.stdout.flush()
        _m_sys.stderr.write("warning: implicit conversion from numeric to char\n")


def _m_cast_items(a, cls):
    """The items of a _MArray in the class of a concatenation."""
    if a.cls == cls:
        return a.d
    if cls == "double":
        return _m_fl(a)
    if cls == "char":
        return [_m_chr_wrap(v) for v in _m_fl(a)]
    return a.d


def _m_chr_wrap(v):
    """A number joined to characters ([65 'a']): Octave truncates it and keeps it modulo 256; NaN and Inf give 0."""
    if v != v or v in (_m_math.inf, -_m_math.inf):
        return "\x00"
    code = int(v) % 256
    if code > 127:
        _m_high_char()
    return chr(code)


def _m_hcat(items):
    items = [v for v in items]
    if not items:
        return _m_empty()
    if len(items) == 1:
        return items[0]
    cls = _m_concat_class(items)
    if cls == "cell":
        return _m_cell_hcat([v if type(v) is _MCell else _MCell(1, 1, [v]) for v in items])
    if cls in ("struct", "function_handle", "MException"):
        return items[0]
    arrays = [_m_a(v) for v in items]
    r, c = _m_cat_dims(arrays, True)
    _m_char_warning(items, cls)
    d = []
    for a in arrays:
        d.extend(_m_cast_items(a, cls))
    return _m_o(cls, r, c, d) if r or c or cls != "char" else ""


def _m_vcat(items):
    if not items:
        return _m_empty()
    if len(items) == 1:
        return items[0]
    cls = _m_concat_class(items)
    if cls == "cell":
        return _m_cell_vcat([v if type(v) is _MCell else _MCell(1, 1, [v]) for v in items])
    if cls in ("struct", "function_handle", "MException"):
        return items[0]
    arrays = [_m_a(v) for v in items]
    r, c = _m_cat_dims(arrays, False)
    _m_char_warning(items, cls)
    if r == 0 and c == 0:
        return _m_o(cls, 0, 0, []) if cls != "char" else ""
    keep = [a for a in arrays if a.r * a.c]
    cols = [_m_cast_items(a, cls) for a in keep]
    d = []
    for j in range(c):
        for a, items_ in zip(keep, cols, strict=True):
            d.extend(items_[j * a.r:(j + 1) * a.r])
    return _m_o(cls, r, c, d)


def _m_cell_hcat(cells):
    keep = [x for x in cells if not (x.r == 0 and x.c == 0)]
    if not keep:
        return _MCell(0, 0, [])
    r = keep[0].r
    for x in keep[1:]:
        if x.r != r:
            raise _MError(f"horizontal dimensions mismatch ({keep[0].r}x{keep[0].c} vs {x.r}x{x.c})")
    d = []
    for x in keep:
        d.extend(x.d)
    return _MCell(r, sum(x.c for x in keep), d)


def _m_cell_vcat(cells):
    keep = [x for x in cells if not (x.r == 0 and x.c == 0)]
    if not keep:
        return _MCell(0, 0, [])
    c = keep[0].c
    for x in keep[1:]:
        if x.c != c:
            raise _MError(f"vertical dimensions mismatch ({keep[0].r}x{keep[0].c} vs {x.r}x{x.c})")
    d = []
    for j in range(c):
        for x in keep:
            d.extend(x.d[j * x.r:(j + 1) * x.r])
    return _MCell(sum(x.r for x in keep), c, d)


def _m_cellarray(rows):
    """{a, b; c, d}: a cell array; a cell inside the braces is concatenated as Octave does ({c, 2} with c = {1}
    is {1, 2})... except that Octave nests it: {c, 2} holds c itself."""
    built_rows = []
    for row in rows:
        parts = [_MCell(1, 1, [v]) for v in row]
        built_rows.append(_m_cell_hcat(parts) if parts else _MCell(0, 0, []))
    if not built_rows:
        return _MCell(0, 0, [])
    return _m_cell_vcat(built_rows)


# -- indexing -------------------------------------------------------------------------------------------------
_M_BAD_INDEX = "subscripts must be either integers 1 to (2^63)-1 or logicals"


def _m_where(name, pos, count, text):
    """x(_,3): the place of a subscript in Octave's messages; `index` when the value has no name."""
    parts = ["_"] * count
    parts[pos] = text
    return f"{name or 'index '}({','.join(parts)})"


def _m_subscript(sub, extent, name, pos, count, total=None):
    """A subscript as a list of 0-based positions, checked against `extent` (the size of its dimension)."""
    if sub is _M_COLON:
        return list(range(extent))
    t = type(sub)
    if t is bool:
        if sub:
            if extent < 1:
                raise _m_oob(name, pos, count, 1, extent, total)
            return [0]
        return []
    if t is _MCell or t is _MStruct or t is _MFunc:
        kind = "cell" if t is _MCell else "struct" if t is _MStruct else "function handle"
        raise _MError(f"{_m_where(name, pos, count, '<' + kind + '>')}: {_M_BAD_INDEX}", "Octave:invalid-index")
    a = _m_a(sub)
    if a.cls == "logical":
        out = [i for i, v in enumerate(a.d) if v]
        if out and out[-1] >= extent:
            raise _m_oob(name, pos, count, out[-1] + 1, extent, total)
        return out
    out = []
    for v in _m_fl(a):
        if v != v or v in (_m_math.inf, -_m_math.inf) or v != int(v) or v < 1:
            raise _MError(f"{_m_where(name, pos, count, _m_num_text(v))}: {_M_BAD_INDEX}", "Octave:invalid-index")
        out.append(int(v) - 1)
    if out:
        top = max(out)
        if top >= extent:
            raise _m_oob(name, pos, count, top + 1, extent, total)
    return out


def _m_oob(name, pos, count, k, extent, total):
    r, c = total if total is not None else (extent, 1)
    return _MError(f"{_m_where(name, pos, count, str(k))}: out of bound {extent} (dimensions are {r}x{c})", "Octave:index-out-of-bounds")


def _m_index_shape(x_r, x_c, sub, n):
    """The size of x(sub) for one subscript selecting n items (Octave's rules: the orientation of a vector x for a
    vector subscript, the shape of the subscript otherwise; a logical mask selects a column, a row for a row mask)."""
    if sub is _M_COLON:
        return n, 1
    sr, sc = _m_dims(sub)
    if type(sub) is bool or (type(sub) is _MArray and sub.cls == "logical"):
        if sr * sc == 1:
            sr, sc = (1, 1) if n else (0, 0)
        elif sr == 1:
            sr, sc = 1, n
        else:
            sr, sc = n, 1
    if sr == 0 and sc == 0:
        return 0, 0
    if (x_r == 1 or x_c == 1) and x_r * x_c != 1 and (sr == 1 or sc == 1):
        return (1, n) if x_r == 1 else (n, 1)
    return sr, sc


def _m_items(x):
    """(kind, rows, cols, items) of an indexable value: kind is a class for arrays, "cell" for a cell array."""
    t = type(x)
    if t is _MCell:
        return "cell", x.r, x.c, x.d
    a = _m_a(x)
    if a is None:
        return None
    return a.cls, a.r, a.c, a.d


def _m_build(kind, r, c, d):
    if kind == "cell":
        return _MCell(r, c, d)
    return _m_o(kind, r, c, d)


def _m_index(x, name, subs):
    """x(subs): an element or a part of an array, of a cell array (a cell array), a struct (s(1))."""
    t = type(x)
    if t is _MFunc:
        return x(*subs)
    if t is _MStruct:
        for pos, sub in enumerate(subs):
            _m_subscript(sub, 1, name, pos, len(subs), (1, 1))
        return x
    if t is _MError:
        _m_unsupported("l'indexation d'un objet MException")
    kind, r, c, d = _m_items(x)
    count = len(subs)
    if count == 0:
        return x
    if count == 1:
        sub = subs[0]
        if type(sub) is float and kind != "cell":
            v = sub
            k = int(v) if v == v and v not in (_m_math.inf, -_m_math.inf) and v == int(v) else 0
            if 1 <= k <= r * c:
                return d[k - 1]
        positions = _m_subscript(sub, r * c, name, 0, 1, (r, c))
        nr, nc = _m_index_shape(r, c, sub, len(positions))
        return _m_build(kind, nr, nc, [d[p] for p in positions])
    rows = _m_subscript(subs[0], r, name, 0, count, (r, c))
    extent = c
    cols = _m_subscript(subs[1], extent, name, 1, count, (r, c))
    for pos in range(2, count):
        _m_subscript(subs[pos], 1, name, pos, count, (r, c))
    out = [d[j * r + i] for j in cols for i in rows]
    value = _m_build(kind, len(rows), len(cols), out)
    if type(d) is _MDiag and count == 2 and _m_leading(subs[0]) and _m_leading(subs[1]):
        return _m_keep_diag(x, value)  # Octave: a leading block of a diagonal matrix stays diagonal
    return value


def _m_paren(x, name, *subs, nargout=1):
    """x(…): a call when x holds a function handle, an index otherwise."""
    if type(x) is _MFunc:
        return x(*subs, nargout=nargout)
    return _m_index_read(x, name, subs)


def _m_shadowing(*names):
    """Variables of the program named as a function of Octave or of the project (registered by each module)."""
    _m_shared().__dict__.setdefault("SHADOWS", set()).update(names)


def _m_index_read(x, name, subs):
    """An index read: Octave adds « (note: variable 'x' shadows function) » to its errors for such a variable."""
    try:
        return _m_index(x, name, subs)
    except _MError as exc:
        if name and name in _m_shared().__dict__.get("SHADOWS", ()) and exc.message.startswith(name + "("):
            raise _MError(f"{exc.message} (note: variable '{name}' shadows function)", exc.identifier) from None
        raise


def _m_brace(x, name, *subs):
    """x{…}: the content of one cell (of several, the first, as Octave assigns a cs-list)."""
    values = _m_brace_list(x, name, subs)
    if not values:
        raise _MError("invalid number of elements on RHS of assignment")
    return values[0]


def _m_brace_list(x, name, subs):
    """x{…} as a list of values (a cs-list: f(c{:}), [c{:}])."""
    if type(x) is not _MCell:
        raise _MError(f"{_m_iname(x)} cannot be indexed with {{" if type(x) is not _MStruct else "struct cannot be indexed with {")
    if not subs:
        return list(x.d)
    part = _m_index_read(x, name, subs)
    return list(part.d)


def _m_field(x, key):
    """s.key."""
    t = type(x)
    if t is _MStruct:
        if key in x.f:
            return x.f[key]
        raise _MError(f"structure has no member '{key}'")
    if t is _MError:
        if key == "message":
            return x.message
        if key == "identifier":
            return x.identifier
        if key == "stack":
            _m_unsupported("err.stack (la pile d'appels d'Octave : fichiers et lignes du programme)")
        raise _MError(f"structure has no member '{key}'")
    raise _MError(f"{_m_iname(x)} cannot be indexed with .")


def _m_dynkey(key):
    if not _m_ischar(key):
        raise _MError("dynamic structure field names must be strings")
    return _m_text(key)


def _m_end(x, pos, count):
    """end in the subscript `pos` of `count`: the size of that dimension (the number of items for one subscript)."""
    r, c = _m_dims(x)
    if type(x) is _MStruct or type(x) is _MFunc:
        r, c = 1, 1
    if count == 1:
        return float(r * c)
    if pos == 0:
        return float(r)
    if pos == 1:
        return float(c)
    return 1.0


# -- assignment -------------------------------------------------------------------------------------------------
class _MUndef:
    """The value of a variable not yet assigned, for x(3) = 1 or s.a = 1 (which create it)."""

    def __repr__(self):
        return "_M_UNDEF"


_M_UNDEF = _MUndef()
_M_DELETE = _MUndef()  # the value of x(i) = []: the items are removed


def _m_blank(kind):
    """The item that fills an array that grows: 0, false, the character 0, or [] in a cell array."""
    if kind == "double":
        return 0.0
    if kind == "logical":
        return False
    if kind == "char":
        return "\x00"
    return _m_empty()


def _m_is_null(x):
    return x is _M_UNDEF or (type(x) is _MArray and x.cls == "double" and x.r == 0 and x.c == 0)


def _m_setp(base, name, path, value):
    """base…path = value (x(i) = v, x{i} = v, s.a.b(2) = v…): the new value of the variable."""
    kind, arg = path[0]
    rest = path[1:]
    if kind == ".":
        if _m_is_null(base):
            base = _MStruct({})
        elif type(base) is not _MStruct:
            raise _MError(f"{_m_iname(base)} cannot be indexed with .")
        child = base.f.get(arg, _M_UNDEF)
        fields = dict(base.f)
        fields[arg] = value if not rest else _m_setp(child, None, rest, value)
        return _MStruct(fields)
    if kind == "{}":
        if _m_is_null(base):
            base = _MCell(0, 0, [])
        elif type(base) is not _MCell:
            raise _MError(f"{_m_iname(base)} cannot be indexed with {{")
        if rest:
            try:
                child = _m_brace(base, name, *arg)
            except _MError:
                child = _M_UNDEF
            value = _m_setp(child, None, rest, value)
        return _m_assign(base, name, arg, _MCell(1, 1, [value]), True)
    if value is _M_DELETE and not rest:
        return _m_delete(base, name, arg)
    if rest:  # x(i).field, x(i){j}
        if type(base) is _MStruct or _m_is_null(base):
            for sub in arg:
                if not (sub is _M_COLON or (type(sub) is float and sub == 1.0) or sub is True):
                    _m_unsupported("un tableau de structures")
            return _m_setp(base, name, rest, value)
        if type(base) is _MCell:
            _m_unsupported("l'affectation c(i).champ ou c(i){j} sur un tableau de cellules")
        raise _MError(f"{_m_iname(base)} cannot be indexed with {rest[0][0][0]}")
    return _m_assign(base, name, arg, value, False)


def _m_assign(base, name, subs, value, brace):
    """x(subs) = value (brace: x{subs} = value, value being the 1x1 cell to store)."""
    tb = type(base)
    if tb is _MFunc:
        raise _MError("can't perform indexed assignment for function handle type")
    if tb is _MStruct:
        if all(sub is _M_COLON or (type(sub) is float and sub == 1.0) for sub in subs) and type(value) is _MStruct:
            return value
        if type(value) is not _MStruct:
            raise _MError("invalid structure assignment")
        _m_unsupported("un tableau de structures")
    if tb is _MError:
        _m_unsupported("l'affectation indexée d'un objet MException")
    tv = type(value)
    if tv is _MStruct or tv is _MFunc:
        if base is _M_UNDEF and tv is _MFunc:
            raise _MError("can't perform indexed assignment for function handle type")
        if base is not _M_UNDEF and _m_is_null(base):  # [] is a double matrix in Octave 9: it takes no structure
            raise _MError(f"operator =: no conversion for assignment of '{_m_tname(value)}' to indexed 'matrix'")
        if base is _M_UNDEF and all(sub is _M_COLON or (type(sub) is float and sub == 1.0) for sub in subs):
            return value
        _m_unsupported("un tableau de structures ou de poignées de fonction")
    if base is _M_UNDEF:
        kind = "cell" if tv is _MCell else _m_class(value)
        r, c, d = 0, 0, []
    elif _m_is_null(base):  # x = []; x(i) = v keeps the class double (x{i} = v makes a cell array)
        kind = "cell" if brace else "double"
        r, c, d = 0, 0, []
    else:
        kind, r, c, d = _m_items(base)
    if kind == "cell":
        if tv is not _MCell:
            value = _MCell(1, 1, [value])
        vr, vc, vd = value.r, value.c, value.d
    else:
        if tv is _MCell:
            raise _MError(f"operator =: no conversion for assignment of 'cell' to indexed '{'scalar' if r * c == 1 else 'matrix'}'")
        va = _m_a(value)
        vr, vc = va.r, va.c
        vd = _m_assigned_items(va, kind)
    count = len(subs)
    if count == 0:
        return base
    if count == 1:
        sub = subs[0]
        n = r * c
        if sub is _M_COLON:
            positions = list(range(n))
        else:
            positions = _m_set_positions(sub, name, 0, 1)
        top = max(positions) + 1 if positions else 0
        nvals = vr * vc
        if nvals != 1 and nvals != len(positions):
            raise _MError(f"=: nonconformant arguments (op1 is {len(positions)}x1, op2 is {vr}x{vc})" if len(positions) != 1 else
                          f"=: nonconformant arguments (op1 is 1x1, op2 is {vr}x{vc})", "Octave:nonconformant-args")
        if top > n:
            if r == 0 and c == 0:
                r, c = 1, top
            elif r == 1:
                c = top
            elif c == 1:
                r = top
            else:
                raise _MError("Invalid resizing operation or ambiguous assignment to an out-of-bounds array element")
            d = list(d) + [_m_blank(kind)] * (r * c - n)
        else:
            d = list(d)
        if nvals == 1:
            item = vd[0]
            for p in positions:
                d[p] = item
        else:
            for p, item in zip(positions, vd, strict=True):
                d[p] = item
        return _m_build(kind, r, c, d)
    for pos in range(2, count):
        if not (subs[pos] is _M_COLON or (type(subs[pos]) is float and subs[pos] == 1.0)):
            _m_unsupported("un tableau à plus de deux dimensions")
    rs, cs = subs[0], subs[1]
    rows = list(range(r if r or rs is not _M_COLON else (vr if vr * vc != 1 else 1))) if rs is _M_COLON else _m_set_positions(rs, name, 0, count)
    cols = list(range(c if c or cs is not _M_COLON else (vc if vr * vc != 1 else 1))) if cs is _M_COLON else _m_set_positions(cs, name, 1, count)
    if rs is _M_COLON and r == 0 and vr * vc != 1:
        rows = list(range(vr if cs is _M_COLON or len(cols) == vc else vr * vc // max(1, len(cols))))
    nvals = vr * vc
    shape_ok = nvals == 1 or (vr == len(rows) and vc == len(cols)) or (nvals == len(rows) * len(cols) and (len(rows) == 1 or len(cols) == 1) and (vr == 1 or vc == 1))
    if not shape_ok:
        raise _MError(f"=: nonconformant arguments (op1 is {len(rows)}x{len(cols)}, op2 is {vr}x{vc})", "Octave:nonconformant-args")
    nr = max(r, max(rows) + 1 if rows else 0)
    nc = max(c, max(cols) + 1 if cols else 0)
    if (nr, nc) != (r, c):
        blank = _m_blank(kind)
        grown = [blank] * (nr * nc)
        for j in range(c):
            grown[j * nr:j * nr + r] = d[j * r:(j + 1) * r]
        d = grown
    else:
        d = list(d)
    k = 0
    for j in cols:
        for i in rows:
            d[j * nr + i] = vd[0] if nvals == 1 else vd[k]
            k += 1
    return _m_build(kind, nr, nc, d)


def _m_set_positions(sub, name, pos, count):
    """The 0-based positions a subscript of an assignment names (they may be beyond the end: the array grows)."""
    t = type(sub)
    if t is bool:
        return [0] if sub else []
    if t is _MCell or t is _MStruct or t is _MFunc:
        raise _MError(f"{_m_where(name, pos, count, '<' + _m_class(sub) + '>')}: {_M_BAD_INDEX}", "Octave:invalid-index")
    a = _m_a(sub)
    if a.cls == "logical":
        return [i for i, v in enumerate(a.d) if v]
    out = []
    for v in _m_fl(a):
        if v != v or v in (_m_math.inf, -_m_math.inf) or v != int(v) or v < 1:
            raise _MError(f"{_m_where(name, pos, count, _m_num_text(v))}: {_M_BAD_INDEX}", "Octave:invalid-index")
        out.append(int(v) - 1)
    return out


def _m_assigned_items(va, kind):
    """The items of an assigned value in the class of the array that receives them (Octave keeps that class)."""
    if va.cls == kind:
        return va.d
    if kind == "double":
        return _m_fl(va)
    if kind == "char":
        return [_m_chr(_m_round1(v)) for v in _m_fl(va)]
    if kind == "logical":
        if va.cls == "char":
            raise _MError("octave_base_value::bool_array_value(): wrong type argument 'sq_string'")
        out = []
        for v in _m_fl(va):
            if v != v:
                raise _MError("invalid conversion from NaN to logical")
            if v not in (0.0, 1.0):
                _m_sys.stdout.flush()
                _m_sys.stderr.write("warning: value not equal to 1 or 0 converted to logical 1\n")
            out.append(v != 0)
        return out
    return va.d


def _m_delete(base, name, subs):
    """x(subs) = []: the items removed (a row remains, or a column for a column vector)."""
    if base is _M_UNDEF:
        raise _MError(f"'{name}' undefined")
    if type(base) is _MStruct or type(base) is _MFunc:
        _m_unsupported("la suppression d'éléments d'une structure ou d'une poignée")
    kind, r, c, d = _m_items(base)
    if len(subs) == 1:
        sub = subs[0]
        n = r * c
        if sub is _M_COLON:
            return _m_build(kind, 0, 0, [])
        positions = _m_set_positions(sub, name, 0, 1)
        if positions and max(positions) >= n:
            raise _MError(f"A(I) = []: index out of bounds: value {max(positions) + 1} out of bound {n}", "Octave:index-out-of-bounds")
        if not positions:
            return base
        gone = set(positions)
        kept = [v for i, v in enumerate(d) if i not in gone]
        if c == 1 and r != 1:
            return _m_build(kind, len(kept), 1, kept)
        return _m_build(kind, 1, len(kept), kept)
    for pos in range(2, len(subs)):
        if not (subs[pos] is _M_COLON or (type(subs[pos]) is float and subs[pos] == 1.0)):
            _m_unsupported("un tableau à plus de deux dimensions")
    rs, cs = subs[0], subs[1]
    rows = None if rs is _M_COLON else _m_set_positions(rs, name, 0, len(subs))
    cols = None if cs is _M_COLON else _m_set_positions(cs, name, 1, len(subs))
    if rows is not None and sorted(set(rows)) == list(range(r)):
        rows = None if cols is not None else rows
    if cols is not None and sorted(set(cols)) == list(range(c)) and rows is not None:
        cols = None
    if rows is not None and cols is not None:
        raise _MError("a null assignment can only have one non-colon index")
    if rows is None and cols is None:
        return _m_build(kind, 0, c, [])
    if rows is not None:
        if rows and max(rows) >= r:
            raise _MError(f"A(I,J,...) = []: index out of bounds: value {max(rows) + 1} out of bound {r}", "Octave:index-out-of-bounds")
        keep = [i for i in range(r) if i not in set(rows)]
        return _m_build(kind, len(keep), c, [d[j * r + i] for j in range(c) for i in keep])
    if cols and max(cols) >= c:
        raise _MError(f"A(I,J,...) = []: index out of bounds: value {max(cols) + 1} out of bound {c}", "Octave:index-out-of-bounds")
    keep = [j for j in range(c) if j not in set(cols)]
    return _m_build(kind, r, len(keep), [d[j * r + i] for j in keep for i in range(r)])


# -- loops and functions ----------------------------------------------------------------------------------------
def _m_iter(x):
    """The values a for loop takes: the columns of x (a scalar for a row vector)."""
    t = type(x)
    if t is float or t is bool:
        return [x]
    if t is str:
        return list(x)
    if t is _MStruct or t is _MFunc:
        return [x]
    if t is _MCell:
        return [_MCell(x.r, 1, x.d[j * x.r:(j + 1) * x.r]) for j in range(x.c)] if x.r else []
    if x.r == 0:
        return []
    if x.r == 1:
        return [_m_o(x.cls, 1, 1, [v]) for v in x.d]
    return [_m_o(x.cls, x.r, 1, x.d[j * x.r:(j + 1) * x.r]) for j in range(x.c)]


def _m_anon(text, count, fn):
    """@(params) body: a handle whose function receives exactly `count` arguments (the values it uses from outside
    are bound when the handle is made, as in MATLAB: the translation passes them as defaults of the Python lambda)."""

    def call(*args, nargout=1):
        if len(args) > count:
            raise _MError("@<anonymous>: function called with too many inputs", "Octave:invalid-fun-call")
        if len(args) < count:
            args = args + (_M_UNDEF,) * (count - len(args))
        _m_push()
        try:
            return fn(*args, nargout=nargout)
        finally:
            _M_DEPTH[0] -= 1

    return _MFunc(call, text)


def _m_anon_value(value, nargout):
    """The value of an anonymous function whose body is not a call: one output only."""
    return value if nargout <= 1 else (value,)


def _m_handle(fn, name, low=0, high=-1):
    """@name: a handle to a function of the program or of MATLAB; low and high bound its number of arguments
    (high -1: any number)."""

    def call(*args, nargout=1):
        if high >= 0 and len(args) > high:
            raise _MError(f"{name}: function called with too many inputs", "Octave:invalid-fun-call")
        if len(args) < low:
            raise _MError(f"Invalid call to {name}", "Octave:invalid-fun-call")
        return fn(*args, nargout=nargout)

    return _MFunc(call, name)


def _m_outs(name, nargout, *values):
    """The values a function returns: its first output (None when nargout is 0 and it is not set), or a tuple of
    the first nargout outputs (unset ones are _M_UNDEF: the assignment that reads one stops there)."""
    if not values:
        if nargout >= 1:
            raise _MError(f"{name}: function called with too many outputs", "Octave:invalid-fun-call")
        return None
    if nargout <= 1:
        first = values[0]
        if first is _M_UNDEF:
            if nargout == 0:
                return None
            raise _MError("value on right hand side of assignment is undefined")
        return first
    if nargout > len(values):
        raise _MError(f"{name}: function called with too many outputs", "Octave:invalid-fun-call")
    return tuple(values[:nargout])


def _m_varargout(cell):
    """The outputs a function gives through varargout."""
    if cell is _M_UNDEF:
        return ()
    if type(cell) is not _MCell:
        raise _MError("varargout must be a cell array object")
    return tuple(cell.d)


def _m_nth(values, k, count):
    """Output k (0-based) of a call asked for `count` outputs."""
    if count == 1:
        if values is None or values is _M_UNDEF:
            raise _MError("value on right hand side of assignment is undefined")
        return values
    if type(values) is not tuple or k >= len(values) or values[k] is _M_UNDEF:
        raise _MError(f"element number {k + 1} undefined in return list")
    return values[k]


def _m_call_error(message, *args):
    """A call Octave refuses once its arguments are evaluated (too many arguments)."""
    raise _MError(message, "Octave:invalid-fun-call")


def _m_value_of(value):
    """The value of a call used as an argument or an operand: there must be one."""
    if value is None:
        raise _MError("value on right hand side of assignment is undefined")
    return value


def _m_nargin(*params):
    """nargin: the number of arguments the caller passed (the missing ones are None)."""
    count = 0
    for index, p in enumerate(params):
        if p is not None and p is not _M_UNDEF:
            count = index + 1
    return float(count)


def _m_arg(value, name, line=0, col=0):
    """A parameter the caller may not have passed."""
    if value is None or value is _M_UNDEF:
        return _m_value(_M_UNDEF, name, line, col)
    return value


def _m_value(value, name, line=0, col=0):
    """A variable that may not be assigned yet (with its place, as Octave says it)."""
    if value is _M_UNDEF:
        where = f" near line {line}, column {col}" if line else ""
        raise _MError(f"'{name}' undefined{where}", "Octave:undefined-function")
    return value


def _m_varargin(args):
    return _MCell(1 if args else 0, len(args), list(args)) if args else _MCell(0, 0, [])


def _m_csl(x, name, *subs):
    """c{…} in a list of arguments or a concatenation: its values, spread."""
    return _m_brace_list(x, name, subs)


def _m_csl_values(values, count):
    """[a, b] = c{:}: the values of a cs-list, as the outputs of a call."""
    return tuple(values) + (_M_UNDEF,) * max(0, count - len(values)) if count > 1 else (values[0] if values else None)


# -- printf ---------------------------------------------------------------------------------------------------
_M_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", "a": "\a", "b": "\b", "f": "\f", "r": "\r", "v": "\v", '"': '"', "'": "'"}


def _m_escapes(text):
    """The escape sequences of a printf format (\\n, \\t, \\\\, octal \\101, hexadecimal \\x41)."""
    if "\\" not in text:
        return text
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch != "\\" or i + 1 >= n:
            out.append(ch)
            i += 1
            continue
        nxt = text[i + 1]
        if nxt in _M_ESCAPES:
            out.append(_M_ESCAPES[nxt])
            i += 2
        elif nxt in "01234567":
            j = i + 1
            while j < n and j < i + 4 and text[j] in "01234567":
                j += 1
            out.append(chr(int(text[i + 1:j], 8) & 0xFF))
            i = j
        elif nxt == "x" and i + 2 < n and text[i + 2] in "0123456789abcdefABCDEF":
            j = i + 2
            while j < n and j < i + 4 and text[j] in "0123456789abcdefABCDEF":
                j += 1
            out.append(chr(int(text[i + 2:j], 16)))
            i = j
        else:
            _m_sys.stdout.flush()
            _m_sys.stderr.write(f"warning: unrecognized escape sequence '\\{nxt}' -- converting to '{nxt}'\n")
            out.append(nxt)
            i += 2
    return "".join(out)


def _m_parse_format(fmt):
    """The parts of a format: literal text, or conversions (flags, width, precision, type)."""
    parts = []
    i = 0
    n = len(fmt)
    text = []
    while i < n:
        ch = fmt[i]
        if ch != "%":
            text.append(ch)
            i += 1
            continue
        if i + 1 < n and fmt[i + 1] == "%":
            text.append("%")
            i += 2
            continue
        j = i + 1
        while j < n and fmt[j] in "-+ #0":
            j += 1
        flags = fmt[i + 1:j]
        k = j
        if k < n and fmt[k] == "*":
            k += 1
        else:
            while k < n and fmt[k].isdigit():
                k += 1
        width = fmt[j:k]
        precision = None
        if k < n and fmt[k] == ".":
            m = k + 1
            if m < n and fmt[m] == "*":
                m += 1
            else:
                while m < n and fmt[m].isdigit():
                    m += 1
            precision = fmt[k + 1:m]
            k = m
        while k < n and fmt[k] in "lhLqjzt":
            k += 1
        if k >= n or fmt[k] not in "diouxXfFeEgGcs":
            raise _MError("sprintf: invalid format specified")
        if text:
            parts.append("".join(text))
            text = []
        parts.append((flags, width, precision, fmt[k]))
        i = k + 1
    if text:
        parts.append("".join(text))
    return parts


class _MPrintfArgs:
    """The arguments of printf, one item at a time, as Octave reads them: a char array (or an array of character codes)
    is the rest of a string for %s; an empty argument is one empty item."""

    def __init__(self, args, who="sprintf"):
        self.args = []
        for a in args:
            if type(a) is _MCell:
                raise _MError(f"{who}: wrong type argument 'cell'")
            if type(a) is _MStruct:
                raise _MError(f"{who}: wrong type argument 'scalar struct'")
            if type(a) is _MFunc or type(a) is _MError:
                _m_unsupported("une poignée de fonction ou une erreur passée à " + who)
            arr = _m_a(a)
            self.args.append(arr if arr.r * arr.c else None)
        self.arg = 0
        self.pos = 0

    def empty(self):
        return not self.args

    def done(self):
        return self.arg >= len(self.args)

    def next(self, conv):
        """The next item: (kind, value), kind "s" for a string, "e" for an empty argument, "-" for nothing at all."""
        arr = self.args[self.arg]
        if arr is None:
            self.arg += 1
            return "e", ""
        if conv == "s" and arr.cls == "char":
            rest = "".join(arr.d[self.pos:])
            self.arg += 1
            self.pos = 0
            return "s", rest
        if conv == "s":
            values = _m_fl(arr)[self.pos:]
            if all(v == v and v not in (_m_math.inf, -_m_math.inf) and v == int(v) and 0 <= v < 256 for v in values):
                if any(v >= 128 for v in values):
                    _m_unsupported("un caractère non ASCII")
                self.arg += 1
                self.pos = 0
                return "s", "".join(chr(int(v)) for v in values)
            v = values[0]  # one item: a code, NaN or Inf written as such, any other number writes nothing
            self.pos += 1
            if self.pos >= len(arr.d):
                self.arg += 1
                self.pos = 0
            if v != v or v in (_m_math.inf, -_m_math.inf):
                return "s", "NaN" if v != v else ("Inf" if v > 0 else "-Inf")
            if v == int(v) and 0 <= v < 128:
                return "s", chr(int(v))
            if v == int(v) and 128 <= v < 256:
                _m_unsupported("un caractère non ASCII")
            return "-", ""
        if arr.cls == "char":
            value = float(ord(arr.d[self.pos]))
        else:
            value = _m_fl(arr)[self.pos] if arr.cls != "double" else arr.d[self.pos]
        self.pos += 1
        if self.pos >= len(arr.d):
            self.arg += 1
            self.pos = 0
        if arr.cls == "char" and conv == "s":
            return "s", chr(int(value))
        return "n", value


def _m_conv(spec, kind, value):
    """One conversion of printf, with Octave's rules for a value that does not fit it."""
    flags, width, precision, conv = spec
    prec = "" if precision is None else "." + precision
    if kind == "-":
        return ""
    if kind == "e":  # an empty argument: nothing, padded to the width for %s and %c
        return ("%" + flags.replace("0", "") + width + "s") % "" if conv in "sc" else ""
    if kind == "s":
        if conv in "sc":
            return ("%" + flags + width + prec + "s") % value
        if conv == "c":
            return value
        value = float(ord(value)) if len(value) == 1 else value
    if conv in "sc" and kind == "n":
        if value == value and value not in (_m_math.inf, -_m_math.inf) and value == int(value):
            if conv == "c":
                if value < 0:
                    return ""
                return ("%" + flags + width + "c") % chr(int(value)) if value < 128 else _m_unsupported("un caractère non ASCII")
            return ("%" + flags + width + prec + "s") % chr(int(value))
        return _m_gconv(flags, width, prec, value)
    if value != value or value in (_m_math.inf, -_m_math.inf):
        text = "NaN" if value != value else ("Inf" if value > 0 else "-Inf")
        return ("%" + flags.replace("0", "") + width + "s") % text
    if conv in "diouxX":
        if value != int(value) or value > 9223372036854775808.0:
            return _m_gconv(flags, width, prec, value)
        number = int(value)
        number = max(-9223372036854775808, min(9223372036854775807, number))
        if number < 0 and conv in "ouxX":
            return _m_gconv(flags, width, prec, value)
        return ("%" + flags + width + prec + ("d" if conv in "iu" else conv)) % number
    return ("%" + flags + width + prec + conv) % value


def _m_gconv(flags, width, prec, value):
    """A number written with %g (Octave's choice for %d, %x… of a value that is not an integer)."""
    return ("%" + flags + width + prec + "g") % value


def _m_sprintf(fmt, *args, nargout=1, who="sprintf"):
    """sprintf(fmt, …): the format applied to the arguments, recycled until they are all used."""
    if not _m_ischar(fmt):
        raise _MError(f"{who}: format TEMPLATE must be a string")
    return _m_char_row(_m_format(fmt, args, who))


def _m_char_row(text):
    """A text Octave builds as a row: '' is a 1x0 char then, not the 0x0 of the literal ''."""
    return text if text else _MArray("char", 1, 0, [])


def _m_format(fmt, args, who):
    parts = _m_parse_format(_m_escapes(_m_text(fmt)))
    values = _MPrintfArgs(args, who)
    out = []
    specs = [p for p in parts if type(p) is tuple]
    if not specs:
        return "".join(parts)
    if values.empty():  # no argument: the text before the first conversion
        for p in parts:
            if type(p) is tuple:
                break
            out.append(p)
        return "".join(out)
    while True:
        for p in parts:
            if type(p) is str:
                out.append(p)
                continue
            if values.done():
                return "".join(out)
            flags, width, precision, conv = p
            if width == "*":
                width = str(int(values.next("d")[1]))
                if values.done():
                    return "".join(out)
            if precision == "*":
                precision = str(int(values.next("d")[1]))
                if values.done():
                    return "".join(out)
            kind, value = values.next(conv)
            out.append(_m_conv((flags, width, precision, conv), kind, value))
        if values.done():
            return "".join(out)


def _m_write(text):
    _m_sys.stdout.write(text)


def _m_fprintf(*args, nargout=0):
    """fprintf(fmt, …) or fprintf(fid, fmt, …): fid 1 is the output, 2 the error stream."""
    if not args:
        raise _MError("Invalid call to fprintf", "Octave:invalid-fun-call")
    stream = _m_sys.stdout
    first = args[0]
    if type(first) is float and len(args) >= 1 and not _m_ischar(first):
        if first == 1.0:
            args = args[1:]
        elif first == 2.0:
            stream = _m_sys.stderr
            _m_sys.stdout.flush()
            args = args[1:]
        else:
            _m_unsupported("fprintf vers un fichier")
        if not args:
            return None
    if not _m_ischar(args[0]):
        raise _MError("fprintf: format TEMPLATE must be a string")
    text = _m_format(args[0], args[1:], "fprintf")
    stream.write(text)
    if stream is _m_sys.stderr:
        stream.flush()
    return float(len(text)) if nargout else None


# -- conversions to text ----------------------------------------------------------------------------------------
def _m_charmat(lines):
    """char(lines): the rows padded with spaces to the same length ('' for no row; a str for one row)."""
    if not lines:
        return ""
    width = max(len(s) for s in lines)
    if len(lines) == 1:
        return lines[0] if width else ""
    rows = [s.ljust(width) for s in lines]
    if width == 0:
        return _MArray("char", len(rows), 0, [])
    return _MArray("char", len(rows), width, [rows[i][j] for j in range(width) for i in range(len(rows))])


def _m_strtrim_rows(lines):
    """strtrim of a char matrix: the blank columns common to every row removed on both sides."""
    if not lines:
        return lines
    width = max(len(s) for s in lines)
    rows = [s.ljust(width) for s in lines]
    ws = " \t\n\v\f\r\x00"
    left = min((len(s) - len(s.lstrip(ws)) for s in rows), default=0)
    right = max((len(s.rstrip(ws)) for s in rows), default=0)
    return [s[left:right] for s in rows] if right > left else [""] * len(rows)


def _m_rows_text(a, fmt):
    """sprintf(fmt repeated for each column, x.') split into lines: the helper of num2str and int2str."""
    values = _m_fl(a)
    lines = []
    for i in range(a.r):
        row = _MArray("double", 1, a.c, [values[j * a.r + i] for j in range(a.c)])
        lines.append(_m_format(fmt, (row,), "sprintf"))
    return lines


def _m_num2str(x, arg=None, nargout=1):
    """num2str(x) and num2str(x, precision or format), as Octave's num2str.m."""
    if _m_ischar(x):
        return x
    a = _m_a(x)
    if a is None:
        raise _MError("num2str: X must be a numeric, logical, or character array")
    if not a.d:
        return ""
    values = _m_fl(a)
    if arg is not None:
        if _m_ischar(arg):
            fmt = _m_text(arg)
        elif type(arg) is float and arg >= 0 and arg == int(arg):
            fmt = "%%%d.%dg" % (int(arg) + 7, int(arg))
        else:
            raise _MError("num2str: PRECISION must be a scalar integer >= 0")
    elif a.cls == "logical":
        fmt = "%3d"
    else:
        valid = [v for v in values if v == v and v not in (_m_math.inf, -_m_math.inf)]
        top = max((abs(v) for v in valid), default=0.0)
        ndgt = _m_math.floor(_m_math.log10(top)) if top > 0 else 0
        if ndgt > 15 or any(v != _m_math.trunc(v) for v in valid):
            ndgt = min(max(ndgt + 5, 5), 16)
            fmt = "%%%d.%dg" % (ndgt + 7, ndgt)
        else:
            ndgt += 3
            if len(valid) != len(values):
                ndgt = max(ndgt, 5)
            fmt = "%%%d.0f" % ndgt
    count = sum(1 for p in _m_parse_format(_m_escapes(fmt)) if type(p) is tuple)
    if not (count > 1 or fmt in ("%s", "%c")):
        fmt = (fmt * a.c).rstrip(" \t\n\v\f\r\x00") + "\n"
        text = _m_format(fmt, (_m_transpose(a),), "sprintf")
    else:
        text = _m_format(fmt, (_m_transpose(a),), "sprintf")
    lines = [s for s in text.split("\n") if s != ""]
    return _m_charmat(_m_strtrim_rows(lines))


def _m_int2str(x, nargout=1):
    if _m_ischar(x):
        return x
    a = _m_a(x)
    if a is None:
        raise _MError("int2str: N must be a numeric, logical, or character array")
    if not a.d:
        return ""
    values = [_m_round1(v) for v in _m_fl(a)]
    valid = [v for v in values if v == v and v not in (_m_math.inf, -_m_math.inf)]
    top = max((abs(v) for v in valid), default=0.0)
    ndgt = (_m_math.floor(_m_math.log10(top)) if top > 0 else 0) + 3
    if len(valid) != len(values):
        ndgt = max(ndgt, 5)
    fmt = ("%%%d.0f" % ndgt) * a.c + "\n"
    text = _m_format(fmt, (_m_transpose(_MArray("double", a.r, a.c, values)),), "sprintf")
    lines = [s for s in text.split("\n") if s != ""]
    return _m_charmat(_m_strtrim_rows(lines))


def _m_mat2str(x, n=None, nargout=1):
    a = _m_a(x)
    if a is None or a.cls == "char":
        raise _MError("Invalid call to mat2str", "Octave:invalid-fun-call")
    prec = 15 if n is None else int(_m_fix1(_m_fl(_m_a(n))[0]))
    if not a.d:
        return "[]"

    def item(v):
        if a.cls == "logical":
            return "true" if v else "false"
        return _m_format("%." + str(prec) + "g", (v,), "sprintf")

    if a.r * a.c == 1:
        return item(a.d[0])
    rows = [" ".join(item(a.d[j * a.r + i]) for j in range(a.c)) for i in range(a.r)]
    return "[" + ";".join(rows) + "]"


def _m_disp_num(x, nargout=1):
    return _m_num2str(x)


# -- shapes and classes -----------------------------------------------------------------------------------------
def _m_size(x, dim=None, nargout=1):
    r, c = _m_dims(x)
    if dim is not None:
        k = int(_m_fl(_m_a(dim))[0])
        if k < 1:
            raise _MError("size: requested dimension DIM (= %d) out of range" % k)
        return float(r if k == 1 else c if k == 2 else 1)
    if nargout <= 1:
        return _MArray("double", 1, 2, [float(r), float(c)])
    return tuple([float(r), float(c)] + [1.0] * (nargout - 2))


def _m_numel_b(x, nargout=1):
    return float(_m_numel(x))


def _m_length(x, nargout=1):
    r, c = _m_dims(x)
    return 0.0 if r == 0 or c == 0 else float(max(r, c))


def _m_ndims(x, nargout=1):
    return 2.0


def _m_rows(x, nargout=1):
    return float(_m_dims(x)[0])


def _m_columns_b(x, nargout=1):
    return float(_m_dims(x)[1])


def _m_isempty(x, nargout=1):
    return _m_numel(x) == 0


def _m_isscalar(x, nargout=1):
    return _m_dims(x) == (1, 1)


def _m_isvector(x, nargout=1):
    r, c = _m_dims(x)
    return (r == 1 and c >= 1) or (c == 1 and r >= 1)


def _m_isrow(x, nargout=1):
    return _m_dims(x)[0] == 1


def _m_iscolumn(x, nargout=1):
    return _m_dims(x)[1] == 1


def _m_ismatrix(x, nargout=1):
    return True


def _m_issquare(x, nargout=1):
    r, c = _m_dims(x)
    return r == c


def _m_class_b(x, nargout=1):
    return _m_class(x)


def _m_isa(x, name, nargout=1):
    cls = _m_class(x)
    name = _m_text(name)
    if name == "numeric":
        return cls == "double"
    if name == "float":
        return cls == "double"
    if name == "integer":
        return False
    return cls == name


def _m_isnumeric(x, nargout=1):
    return _m_class(x) == "double"


def _m_isfloat(x, nargout=1):
    return _m_class(x) == "double"


def _m_isinteger(x, nargout=1):
    return False


def _m_isreal(x, nargout=1):
    return type(x) in (float, bool, str, _MArray)


def _m_ischar_b(x, nargout=1):
    return _m_ischar(x)


def _m_islogical(x, nargout=1):
    return _m_class(x) == "logical"


def _m_iscell(x, nargout=1):
    return type(x) is _MCell


def _m_isstruct(x, nargout=1):
    return type(x) is _MStruct or type(x) is _MError


def _m_is_function_handle(x, nargout=1):
    return type(x) is _MFunc


def _m_iscellstr(x, nargout=1):
    return type(x) is _MCell and all(_m_ischar(v) for v in x.d)


def _m_double(x, nargout=1):
    a = _m_a(x)
    if a is None:
        raise _MError(f"invalid conversion from {_m_tname(x)} to double")
    return _m_o("double", a.r, a.c, list(_m_fl(a)))


def _m_logical(x, nargout=1):
    a = _m_a(x)
    if a is None:
        raise _MError(f"logical: wrong type argument '{_m_tname(x)}'")
    if a.cls == "char":
        raise _MError(f"logical: wrong type argument '{_m_iname(x)}'")
    out = []
    for v in _m_fl(a):
        if v != v:
            raise _MError("invalid conversion from NaN to logical")
        out.append(v != 0)
    return _m_o("logical", a.r, a.c, out)


def _m_char(*args, nargout=1):
    """char(x): codes to characters; char(a, b, …) or char(cell): rows padded with spaces."""
    if len(args) == 1 and type(args[0]) is not _MCell:
        a = _m_a(args[0])
        if a is None:
            raise _MError("char: wrong type argument '" + _m_tname(args[0]) + "'")
        if a.cls == "char":
            return args[0]
        return _m_o("char", a.r, a.c, _m_as_chars(a, True))
    lines = []
    for arg in args:
        items = arg.d if type(arg) is _MCell else [arg]
        for item in items:
            if type(item) is _MCell:
                raise _MError("char: wrong type argument 'cell array'")
            a = _m_a(item)
            if a is None:
                raise _MError("char: wrong type argument '" + _m_tname(item) + "'")
            if a.r <= 1:
                lines.append(_m_text(item) if a.cls == "char" else "".join(_m_chr(v) for v in _m_fl(a)))
            else:
                for i in range(a.r):
                    lines.append("".join(a.d[j * a.r + i] if a.cls == "char" else _m_chr(_m_fl(a)[j * a.r + i]) for j in range(a.c)))
    return _m_charmat(lines) if len(lines) != 1 else lines[0]


def _m_func2str(f, nargout=1):
    if type(f) is not _MFunc:
        raise _MError("func2str: FCN_HANDLE argument must be a function handle object")
    return f.text


# -- building arrays --------------------------------------------------------------------------------------------
def _m_dims_args(args, fn):
    """The size zeros(…), ones(…), cell(…) receive: n (n x n), (r, c) or [r c]; negative sizes count as 0."""
    if not args:
        return 1, 1
    if len(args) == 1:
        a = _m_a(args[0])
        if a is None:
            raise _MError(f"octave_base_value::array_value(): wrong type argument '{_m_tname(args[0])}'")
        values = _m_fl(a)
        if len(values) == 1:
            n = values[0]
            return _m_dim_count(n, fn), _m_dim_count(n, fn)
        if len(values) == 2:
            return _m_dim_count(values[0], fn), _m_dim_count(values[1], fn)
        if len(values) > 2 and all(v == 1 for v in values[2:]):
            return _m_dim_count(values[0], fn), _m_dim_count(values[1], fn)
        _m_unsupported("un tableau à plus de deux dimensions")
    dims = []
    for arg in args:
        a = _m_a(arg)
        if a is None or a.r * a.c != 1:
            raise _MError(f"{fn}: dimensions must be scalars.")
        dims.append(_m_fl(a)[0])
    if len(dims) > 2 and not all(v == 1 for v in dims[2:]):
        _m_unsupported("un tableau à plus de deux dimensions")
    return _m_dim_count(dims[0], fn), _m_dim_count(dims[1], fn)


def _m_dim_count(v, fn):
    if v != v:
        raise _MError("conversion of nan to octave_idx_type value failed")
    if v == _m_math.inf:
        raise _MError("out of memory or dimension too large for Octave's index type")
    n = int(v) if v > 0 else 0
    return n


def _m_filled(value, cls, args, fn):
    args = list(args)
    if args and _m_ischar(args[-1]):
        name = _m_text(args.pop())
        if name not in ("double", "like"):
            if name == "logical" and fn in ("zeros", "ones"):
                pass
            _m_unsupported(f"{fn}(…, '{name}')")
    r, c = _m_dims_args(args, fn)
    return _m_o(cls, r, c, [value] * (r * c))


def _m_zeros(*args, nargout=1):
    return _m_filled(0.0, "double", args, "zeros")


def _m_ones(*args, nargout=1):
    return _m_filled(1.0, "double", args, "ones")


def _m_true_b(*args, nargout=1):
    return _m_filled(True, "logical", args, "true")


def _m_false_b(*args, nargout=1):
    return _m_filled(False, "logical", args, "false")


def _m_nan(*args, nargout=1):
    return _m_filled(_m_math.nan, "double", args, "NaN")


def _m_inf(*args, nargout=1):
    return _m_filled(_m_math.inf, "double", args, "Inf")


def _m_pi(*args, nargout=1):
    return _m_filled(_m_math.pi, "double", args, "pi")


def _m_e(*args, nargout=1):
    return _m_filled(_m_math.e, "double", args, "e")


def _m_eps(*args, nargout=1):
    if len(args) == 1 and not _m_ischar(args[0]):
        a = _m_a(args[0])
        out = []
        for v in _m_fl(a):
            v = abs(v)
            if v != v or v == _m_math.inf:
                out.append(_m_math.nan)
            elif v < 2.2250738585072014e-308:
                out.append(5e-324)
            else:
                out.append(_m_math.ulp(v))
        return _m_o("double", a.r, a.c, out)
    return _m_filled(2.220446049250313e-16, "double", args, "eps")


def _m_eye(*args, nargout=1):
    """eye(n), eye(r, c): a diagonal matrix of Octave (shown with « Diagonal Matrix »)."""
    r, c = _m_dims_args(args, "eye")
    d = [1.0 if i == j else 0.0 for j in range(c) for i in range(r)]
    return _m_o("double", r, c, _MDiag(d) if r * c > 1 else d)


def _m_isdiag(x):
    return type(x) is _MArray and type(x.d) is _MDiag


def _m_keep_diag(x, value):
    """The result of an operation that keeps a diagonal matrix diagonal (Octave 9)."""
    if type(value) is _MArray and value.r * value.c > 1 and value.cls == "double":
        return _MArray("double", value.r, value.c, _MDiag(value.d))
    return value


def _m_cell(*args, nargout=1):
    r, c = _m_dims_args(args, "cell")
    return _MCell(r, c, [_m_empty() for _ in range(r * c)])


def _m_linspace(base, limit, n=None, nargout=1):
    a, b = _m_fl(_m_a(base))[0], _m_fl(_m_a(limit))[0]
    count = 100 if n is None else _m_math.floor(_m_fl(_m_a(n))[0])
    if count < 1:
        return _MArray("double", 1, 0, [])
    if count == 1:
        return b
    delta = (b - a) / (count - 1)
    d = [a + i * delta for i in range(count)]
    d[-1] = b
    return _MArray("double", 1, count, d)


def _m_colon_b(base, *rest, nargout=1):
    if len(rest) == 1:
        return _m_range(base, None, rest[0])
    return _m_range(base, rest[0], rest[1])


def _m_repmat(x, *args, nargout=1):
    m, n = _m_dims_args(args, "repmat")
    if type(x) is _MCell:
        kind, r, c, d = "cell", x.r, x.c, x.d
    else:
        a = _m_a(x)
        if a is None:
            if m == 1 and n == 1:
                return x
            _m_unsupported("repmat d'une structure ou d'une poignée")
        kind, r, c, d = a.cls, a.r, a.c, a.d
    nr, nc = r * m, c * n
    out = [d[(j % c) * r + (i % r)] for j in range(nc) for i in range(nr)] if r and c else []
    return _m_build(kind, nr, nc, out)


def _m_reshape(x, *args, nargout=1):
    if type(x) is _MCell:
        kind, r, c, d = "cell", x.r, x.c, x.d
    else:
        a = _m_a(x)
        if a is None:
            _m_unsupported("reshape d'une structure ou d'une poignée")
        kind, r, c, d = a.cls, a.r, a.c, a.d
    total = r * c
    if len(args) == 1:
        dims = [int(v) for v in _m_fl(_m_a(args[0]))]
        if len(dims) != 2 and not (len(dims) > 2 and all(v == 1 for v in dims[2:])):
            _m_unsupported("un tableau à plus de deux dimensions") if len(dims) > 2 else None
            raise _MError("reshape: SIZE must have 2 or more dimensions")
        nr, nc = dims[0], dims[1]
    else:
        parts = []
        empty = None
        for k, arg in enumerate(args):
            a = _m_a(arg)
            if a is not None and not a.d:
                if empty is not None:
                    raise _MError("reshape: only a single dimension can be unknown")
                empty = k
                parts.append(None)
            else:
                parts.append(int(_m_fl(a)[0]))
        if len(parts) > 2:
            if not all(v == 1 for v in parts[2:] if v is not None):
                _m_unsupported("un tableau à plus de deux dimensions")
            parts = parts[:2]
        if empty is not None:
            known = 1
            for v in parts:
                if v is not None:
                    known *= v
            if known == 0 or total % known:
                raise _MError(f"reshape: SIZE is not divisible by the product of known dimensions (= {known})")
            parts = [v if v is not None else total // known for v in parts]
        nr, nc = parts
    if nr * nc != total:
        raise _MError(f"reshape: can't reshape {r}x{c} array to {nr}x{nc} array")
    return _m_build(kind, nr, nc, list(d))


def _m_horzcat(*args, nargout=1):
    return _m_hcat(list(args))


def _m_vertcat(*args, nargout=1):
    return _m_vcat(list(args))


def _m_cat_b(dim, *args, nargout=1):
    k = _m_fl(_m_a(dim))[0]
    if k == 1:
        return _m_vcat(list(args))
    if k == 2:
        return _m_hcat(list(args))
    _m_unsupported("un tableau à plus de deux dimensions")


def _m_fliplr(x, nargout=1):
    if type(x) is _MFunc:
        _m_unsupported("fliplr d'une poignée de fonction")
    kind, r, c, d = _m_items(x) if type(x) is not _MStruct else ("struct", 1, 1, [x])
    if kind == "struct":
        return x
    return _m_build(kind, r, c, [d[j * r + i] for j in range(c - 1, -1, -1) for i in range(r)])


def _m_flipud(x, nargout=1):
    if type(x) is _MFunc:
        _m_unsupported("flipud d'une poignée de fonction")
    kind, r, c, d = _m_items(x) if type(x) is not _MStruct else ("struct", 1, 1, [x])
    if kind == "struct":
        return x
    return _m_build(kind, r, c, [d[j * r + i] for j in range(c) for i in range(r - 1, -1, -1)])


def _m_flip(x, dim=None, nargout=1):
    r, c = _m_dims(x)
    k = (1 if r != 1 else 2) if dim is None else int(_m_fl(_m_a(dim))[0])
    return _m_flipud(x) if k == 1 else _m_fliplr(x) if k == 2 else x


def _m_num2cell(x, nargout=1):
    if type(x) is _MCell:
        return _MCell(x.r, x.c, [_MCell(1, 1, [v]) for v in x.d])
    a = _m_a(x)
    if a is None:
        return _MCell(1, 1, [x])
    return _MCell(a.r, a.c, [_m_o(a.cls, 1, 1, [v]) for v in a.d])


def _m_cell2mat(c, nargout=1):
    if type(c) is not _MCell:
        raise _MError("cell2mat: C must be a cell array")
    if not c.d:
        return _m_empty()
    if any(type(v) is _MCell for v in c.d):
        raise _MError("cell2mat: wrong type elements or mixed cells, structs, and matrices")
    classes = {_m_class(v) for v in c.d}
    if len(classes) > 1 and not classes <= {"double", "logical", "char"}:
        raise _MError("cell2mat: wrong type elements or mixed cells, structs, and matrices")
    if len(classes) > 1:
        raise _MError("cell2mat: wrong type elements or mixed cells, structs, and matrices")
    rows = []
    for i in range(c.r):
        rows.append([c.d[j * c.r + i] for j in range(c.c)])
    if c.r == 1 or c.c == 1:
        pass
    return _m_cat(rows)


# -- elementwise functions ----------------------------------------------------------------------------------------
# The mapping functions that refuse characters (the others take their codes); sign is signum in Octave's messages.
_M_NUMERIC_ONLY = frozenset({"sqrt", "exp", "log", "log2", "log10", "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh",
                             "tanh", "sign", "gamma"})


def _m_map(x, fn, name, cls="double"):
    t = type(x)
    if t is float:
        return fn(x)
    a = _m_a(x)
    label = "signum" if name == "sign" else name
    if a is None:
        raise _MError(f"{label}: not defined for {_m_tname(x)}")
    if a.cls == "char" and name in _M_NUMERIC_ONLY:
        raise _MError(f"{label}: argument must be numeric")
    d = [fn(v) for v in _m_fl(a)]
    return _m_o(cls, a.r, a.c, d if cls != "logical" else [bool(v) for v in d])


def _m_real_only(fn, test, what):
    def run(v):
        if test(v):
            _m_complex(what)
        return fn(v)

    return run


def _m_abs(x, nargout=1):
    value = _m_map(x, abs, "abs")
    return _m_keep_diag(x, value) if _m_isdiag(x) else value


def _m_sqrt(x, nargout=1):
    return _m_map(x, _m_real_only(lambda v: _m_math.sqrt(v) if v != _m_math.inf else v, lambda v: v < 0, "sqrt d'un nombre négatif"), "sqrt")


def _m_exp(x, nargout=1):
    return _m_map(x, lambda v: _m_math.exp(v) if v < 709.8 else (_m_math.inf if v == v else v), "exp")


def _m_log_any(v, fn):
    if v != v:
        return v
    if v < 0:
        _m_complex("le logarithme d'un nombre négatif")
    if v == 0:
        return -_m_math.inf
    if v == _m_math.inf:
        return v
    return fn(v)


def _m_log(x, nargout=1):
    return _m_map(x, lambda v: _m_log_any(v, _m_math.log), "log")


def _m_log2(x, nargout=1):
    if nargout > 1:
        _m_unsupported("[f, e] = log2(x)")
    return _m_map(x, lambda v: _m_log_any(v, _m_math.log2), "log2")


def _m_log10(x, nargout=1):
    return _m_map(x, lambda v: _m_log_any(v, _m_math.log10), "log10")


def _m_log1p(x, nargout=1):
    return _m_map(x, lambda v: _m_complex("log1p(x) pour x < -1") if v < -1 else (-_m_math.inf if v == -1 else (v if v != v or v == _m_math.inf else _m_math.log1p(v))), "log1p")


def _m_expm1(x, nargout=1):
    return _m_map(x, lambda v: _m_math.expm1(v) if v < 709.8 else (_m_math.inf if v == v else v), "expm1")


def _m_trig(fn):
    def run(v):
        if v != v or v in (_m_math.inf, -_m_math.inf):
            return _m_math.nan
        return fn(v)

    return run


def _m_sin(x, nargout=1):
    return _m_map(x, _m_trig(_m_math.sin), "sin")


def _m_cos(x, nargout=1):
    return _m_map(x, _m_trig(_m_math.cos), "cos")


def _m_tan(x, nargout=1):
    return _m_map(x, _m_trig(_m_math.tan), "tan")


def _m_asin(x, nargout=1):
    return _m_map(x, lambda v: v if v != v else (_m_complex("asin(x) pour |x| > 1") if abs(v) > 1 else _m_math.asin(v)), "asin")


def _m_acos(x, nargout=1):
    return _m_map(x, lambda v: v if v != v else (_m_complex("acos(x) pour |x| > 1") if abs(v) > 1 else _m_math.acos(v)), "acos")


def _m_atan(x, nargout=1):
    return _m_map(x, _m_math.atan, "atan")


def _m_sinh(x, nargout=1):
    return _m_map(x, lambda v: _m_math.sinh(v) if abs(v) < 710 else _m_math.copysign(_m_math.inf, v) if v == v else v, "sinh")


def _m_cosh(x, nargout=1):
    return _m_map(x, lambda v: _m_math.cosh(v) if abs(v) < 710 else _m_math.inf if v == v else v, "cosh")


def _m_tanh(x, nargout=1):
    return _m_map(x, _m_math.tanh, "tanh")


def _m_atan2(y, x, nargout=1):
    _m_numeric2(y, x, "atan2")
    return _m_elementwise(y, x, "atan2", _m_math.atan2)


def _m_hypot(x, y, nargout=1):
    _m_numeric2(x, y, "hypot")
    return _m_elementwise(x, y, "hypot", _m_math.hypot)


def _m_floor(x, nargout=1):
    return _m_map(x, lambda v: _m_math.copysign(float(_m_math.floor(v)), v) if v == v and v not in (_m_math.inf, -_m_math.inf) else v,
                  "floor")


def _m_ceil(x, nargout=1):
    return _m_map(x, lambda v: _m_math.copysign(float(_m_math.ceil(v)), v) if v == v and v not in (_m_math.inf, -_m_math.inf) else v,
                  "ceil")  # ceil(-0.5) is -0


def _m_round(x, nargout=1):
    return _m_map(x, _m_round1, "round")


def _m_fix(x, nargout=1):
    return _m_map(x, _m_fix1, "fix")


def _m_numeric2(x, y, name):
    for v in (x, y):
        if type(v) is _MCell or type(v) is _MStruct or type(v) is _MFunc or _m_class(v) in ("logical", "char"):
            raise _MError(f"{name}: wrong type argument '{_m_otype(v)}'")


def _m_mod(x, y, nargout=1):
    _m_numeric2(x, y, "mod")
    return _m_elementwise(x, y, "mod", _m_mod1)


def _m_rem(x, y, nargout=1):
    _m_numeric2(x, y, "rem")
    return _m_elementwise(x, y, "rem", _m_rem1)


def _m_sign(x, nargout=1):
    return _m_map(x, lambda v: v if v != v else (1.0 if v > 0 else -1.0 if v < 0 else 0.0), "sign")


def _m_isnan(x, nargout=1):
    return _m_map(x, lambda v: v != v, "isnan", "logical")


def _m_isinf(x, nargout=1):
    return _m_map(x, lambda v: v in (_m_math.inf, -_m_math.inf), "isinf", "logical")


def _m_isfinite(x, nargout=1):
    return _m_map(x, lambda v: v == v and v not in (_m_math.inf, -_m_math.inf), "isfinite", "logical")


def _m_gamma1(v):
    if v != v:
        return v
    if v == int(v) and v <= 0:
        return _m_math.inf if v == 0 else _m_math.nan
    if v == _m_math.inf:
        return v
    if v == -_m_math.inf:
        return _m_math.nan
    try:
        return _m_math.gamma(v)
    except OverflowError:
        return _m_math.inf


def _m_gamma(x, nargout=1):
    return _m_map(x, _m_gamma1, "gamma")


def _m_factorial(x, nargout=1):
    def one(v):
        if v != v or v < 0 or v != int(v):
            raise _MError("factorial: all N must be real non-negative integers")
        return _m_round1(_m_gamma1(v + 1))

    if _m_a(x) is None:
        raise _MError("factorial: all N must be real non-negative integers")
    return _m_map(x, one, "factorial")


def _m_nchoosek(n, k, nargout=1):
    nv, kv = _m_fl(_m_a(n)), _m_fl(_m_a(k))[0]
    if len(nv) != 1:
        _m_unsupported("nchoosek d'un vecteur")
    nv = nv[0]
    if kv < 0 or kv != int(kv) or nv != int(nv) or nv < 0:
        raise _MError("nchoosek: N must be a non-negative integer >= K")
    if kv > nv:
        raise _MError("nchoosek: N must be a non-negative integer >= K")
    kk = int(min(kv, nv - kv))
    result = 1.0
    for i in range(1, kk + 1):
        result = result * (nv - kk + i) / i
    return float(_m_round1(result))


def _m_gcd_one(p, q):
    if not (_m_math.isfinite(p) and _m_math.isfinite(q)) or p != int(p) or q != int(q):
        raise _MError("gcd: all values must be integers")
    return float(_m_math.gcd(int(p), int(q)))


def _m_gcd(*args, nargout=1):
    """gcd of Octave 9: doubles and logicals only, implicit expansion, then the values (integers)."""
    if len(args) < 2:
        raise _MError("Invalid call to gcd", "Octave:invalid-fun-call")
    result = args[0]
    for arg in args[1:]:
        ca, cb = _m_class(result), _m_class(arg)
        if ca not in ("double", "logical") or cb not in ("double", "logical"):
            raise _MError(f"gcd: invalid class combination for gcd: {ca} and {cb}")
        result = _m_elementwise(result, arg, "gcd", _m_gcd_one)
    return result


def _m_lcm(*args, nargout=1):
    """lcm.m of Octave 9: same sizes or scalars, numeric (double) arguments, l .*= x ./ gcd (l, x)."""
    if len(args) < 2:
        raise _MError("Invalid call to lcm", "Octave:invalid-fun-call")
    if len({_m_dims(a) for a in args if _m_dims(a) != (1, 1)}) > 1:
        raise _MError("lcm: all args must be the same size or scalar")
    if any(_m_class(a) != "double" for a in args):
        raise _MError("lcm: all arguments must be numeric")

    def one(p, q):
        g = _m_gcd_one(p, q)
        return 0.0 if p == 0 and q == 0 else p * (q / g)

    result = args[0]
    for arg in args[1:]:
        result = _m_elementwise(result, arg, "lcm", one)
    return result


def _m_isprime(x, nargout=1):
    def one(v):
        if v != v or v in (_m_math.inf, -_m_math.inf) or v != int(v):
            raise _MError("isprime: X contains non-integer entries")
        n = abs(int(v))
        if n < 2:
            return False
        if n < 4:
            return True
        if n % 2 == 0:
            return False
        k = 3
        while k * k <= n:
            if n % k == 0:
                return False
            k += 2
        return True

    if _m_a(x) is None:  # Octave's isprime starts with fix(x)
        raise _MError(f"fix: not defined for {_m_tname(x)}")
    return _m_map(x, one, "isprime", "logical")


def _m_primes(n, nargout=1):
    a = _m_a(n)
    if a is None or a.cls == "char" or a.r * a.c != 1:
        raise _MError("primes: N must be a real scalar")
    limit = _m_fl(a)[0]
    if limit < 2:
        return _MArray(a.cls, 1, 0, [])  # Octave keeps the class: primes(true) is a logical 1x0
    top = int(limit)
    sieve = [True] * (top + 1)
    sieve[0] = sieve[1] = False
    for i in range(2, int(top ** 0.5) + 1):
        if sieve[i]:
            sieve[i * i::i] = [False] * len(sieve[i * i::i])
    values = [float(i) for i, p in enumerate(sieve) if p]
    return _m_o("double", 1, len(values), values)


# -- reductions ---------------------------------------------------------------------------------------------------
def _m_dim_of(a, dim, name="sum"):
    """The dimension of a reduction: the one given, or the first whose size is not 1."""
    if dim is None:
        return 1 if a.r != 1 else 2
    k = _m_fl(_m_a(dim))[0]
    if k != k or k < 1 or k != int(k):
        if name in ("max", "min"):
            raise _MError(f"{name}: DIM must be a valid dimension")
        if name in ("cumsum", "cumprod"):
            raise _MError(f"{name}: invalid dimension argument = {_m_num_text(k)}")
        if name in ("mean", "median", "mode", "var", "std"):
            raise _MError(f"{name}: DIM must be a positive integer scalar or vector")
        raise _MError(f"{name}: invalid dimension DIM = {_m_num_text(k)}")
    return int(k)


def _m_reduce(x, dim, fn, name, cls="double", empty_one=True):
    """fn applied along a dimension: each column (dim 1) or each row (dim 2) gives one value. empty_one: a 0x0
    argument with no dim gives one value (sum([]) is 0)."""
    if type(x) is _MCell or type(x) is _MStruct or type(x) is _MFunc:
        raise _MError(f"{name}: wrong type argument '{_m_tname(x)}'")
    a = _m_a(x)
    values = _m_fl(a)
    if dim is None and a.r == 0 and a.c == 0 and empty_one:
        return _m_o(cls, 1, 1, [fn([])])
    k = _m_dim_of(a, dim, name)
    if k == 1:
        d = [fn(values[j * a.r:(j + 1) * a.r]) for j in range(a.c)]
        return _m_o(cls, 1, a.c, d)
    if k == 2:
        d = [fn([values[j * a.r + i] for j in range(a.c)]) for i in range(a.r)]
        return _m_o(cls, a.r, 1, d)
    return _m_o(cls, a.r, a.c, [fn([v]) for v in values])


def _m_fsum(values):
    total = 0.0
    for v in values:
        total += v
    return total


def _m_fprod(values):
    total = 1.0
    for v in values:
        total *= v
    return total


def _m_sum(x, dim=None, nargout=1):
    return _m_reduce(x, dim, _m_fsum, "sum")


def _m_prod(x, dim=None, nargout=1):
    return _m_reduce(x, dim, _m_fprod, "prod")


def _m_mean(x, dim=None, nargout=1):
    if _m_a(x) is None:
        raise _MError("mean: X must be either a numeric, boolean, or character array")
    return _m_reduce(x, dim, lambda v: _m_fsum(v) / len(v) if v else _m_math.nan, "mean")


def _m_median(x, dim=None, nargout=1):
    def one(v):
        if not v or any(p != p for p in v):
            return _m_math.nan
        s = sorted(v)
        n = len(s)
        if n % 2:
            return s[n // 2]
        lo, hi = s[n // 2 - 1], s[n // 2]
        if lo == hi:
            return lo
        return (lo + hi) / 2 if not (_m_math.isinf(lo) and _m_math.isinf(hi)) else (lo + hi)

    a = _m_a(x)
    if a is None or a.cls == "char":
        raise _MError("median: X must be either numeric or logical")
    value = _m_reduce(x, dim, one, "median")
    if a.cls != "logical":
        return value
    m = _m_a(value)  # the median of logical values is logical
    return _m_o("logical", m.r, m.c, [v != 0 for v in m.d])


def _m_mode(x, dim=None, nargout=1):
    def one(v):
        if not v:
            return _m_math.nan
        counts = {}
        for p in v:
            counts[p] = counts.get(p, 0) + 1
        best = max(counts.values())
        return min(p for p, n in counts.items() if n == best)

    a = _m_a(x)
    if a is None or a.cls == "char":
        raise _MError("mode: X must be a numeric vector or matrix")
    value = _m_reduce(x, dim, one, "mode")
    if a.cls != "logical":
        return value
    m = _m_a(value)  # the mode of logical values is logical
    return _m_o("logical", m.r, m.c, [v != 0 for v in m.d])


def _m_var_one(v, opt=0.0):
    n = len(v)
    if n == 0:
        return _m_math.nan
    if n == 1:
        return 0.0 if v[0] == v[0] and not _m_math.isinf(v[0]) else _m_math.nan
    m = _m_fsum(v) / n
    total = 0.0
    for p in v:
        total += (p - m) * (p - m)
    return total / (n - 1 if opt == 0 else n)


def _m_var_check(x):
    if _m_class(x) != "double" or type(x) is _MCell or type(x) is _MStruct or type(x) is _MFunc:
        raise _MError("var: X must be a numeric vector or matrix")


def _m_var(x, w=None, dim=None, nargout=1):
    _m_var_check(x)
    opt = 0.0 if w is None or _m_isempty(w) else _m_fl(_m_a(w))[0]
    if opt not in (0.0, 1.0):
        _m_unsupported("var(x, poids)")
    return _m_reduce(x, dim, lambda v: _m_var_one(v, opt), "var", empty_one=True)


def _m_std(x, w=None, dim=None, nargout=1):
    _m_var_check(x)
    opt = 0.0 if w is None or _m_isempty(w) else _m_fl(_m_a(w))[0]
    if opt not in (0.0, 1.0):
        _m_unsupported("std(x, poids)")
    return _m_reduce(x, dim, lambda v: _m_math.sqrt(_m_var_one(v, opt)), "std", empty_one=True)


def _m_any_other(x):
    """any and all of a value that is not an array, as Octave 9 gives them: a cell array 0x0 logical, others 0."""
    return _MArray("logical", 0, 0, []) if type(x) is _MCell else 0.0


def _m_any(x, dim=None, nargout=1):
    if _m_a(x) is None:
        return _m_any_other(x)
    return _m_reduce(x, dim, lambda v: any(p != 0 and p == p for p in v), "any", "logical")  # Octave: any(NaN) is false


def _m_all(x, dim=None, nargout=1):
    if _m_a(x) is None:
        return _m_any_other(x)
    return _m_reduce(x, dim, lambda v: all(p != 0 for p in v), "all", "logical")


def _m_cumulate(x, dim, step, name):
    a = _m_a(x)
    if a is None:
        raise _MError(f"{name}: wrong type argument '{_m_tname(x)}'")
    if a.cls == "char":
        raise _MError(f"cumsum: wrong type argument '{_m_otype(x)}'" if name == "cumsum" else "invalid conversion from string to real N-D array")
    values = _m_fl(a)
    k = _m_dim_of(a, dim, name)
    out = list(values)
    if k == 1:
        for j in range(a.c):
            for i in range(1, a.r):
                out[j * a.r + i] = step(out[j * a.r + i - 1], out[j * a.r + i])
    elif k == 2:
        for j in range(1, a.c):
            for i in range(a.r):
                out[j * a.r + i] = step(out[(j - 1) * a.r + i], out[j * a.r + i])
    return _m_o("double", a.r, a.c, out)


def _m_cumsum(x, dim=None, nargout=1):
    return _m_cumulate(x, dim, lambda p, q: p + q, "cumsum")


def _m_cumprod(x, dim=None, nargout=1):
    return _m_cumulate(x, dim, lambda p, q: p * q, "cumprod")


def _m_extreme(name, better, args, nargout):
    """max/min: max(x), max(x, [], dim), max(x, y); NaN is ignored unless all are NaN; [m, i] = max(x)."""
    x = args[0]
    if len(args) >= 2 and not (len(args) == 3 and _m_a(args[1]) is not None and _m_isempty(args[1])):
        if len(args) == 2:
            if nargout > 1:
                raise _MError("element number 2 undefined in return list")

            def pick(p, q):
                if p != p:
                    return q
                if q != q:
                    return p
                return p if better(p, q) or p == q else q

            a, b = _m_a(x), _m_a(args[1])
            if a is None or b is None or a.cls == "char" or b.cls == "char":
                raise _MError(f"{name}: cannot compute {name} ({_m_otype(x)}, {_m_otype(args[1])})")
            cls = "logical" if a.cls == b.cls == "logical" else "double"
            return _m_elementwise(a, b, name, pick, cls)
        raise _MError(f"Invalid call to {name}", "Octave:invalid-fun-call")
    dim = args[2] if len(args) == 3 else None
    a = _m_a(x)
    if a is None:
        raise _MError(f"{name}: wrong type argument '{_m_tname(x)}'")
    values = _m_fl(a)
    cls = "logical" if a.cls == "logical" else "double"

    def one(v):
        best = None
        index = 0
        for i, p in enumerate(v):
            if p != p:
                continue
            if best is None or better(p, best):
                best, index = p, i
        if best is None:
            return (_m_math.nan, 1.0) if v else (None, None)
        return best, float(index + 1)

    if dim is None and a.r == 0 and a.c == 0:
        empty = _m_empty()
        return empty if nargout <= 1 else (empty, empty)
    k = _m_dim_of(a, dim, name)
    if k == 1:
        groups = [values[j * a.r:(j + 1) * a.r] for j in range(a.c)]
        shape = (1 if a.r else 0, a.c)
    elif k == 2:
        groups = [[values[j * a.r + i] for j in range(a.c)] for i in range(a.r)]
        shape = (a.r, 1 if a.c else 0)
    else:
        groups = [[v] for v in values]
        shape = (a.r, a.c)
    results = [one(g) for g in groups] if shape[0] * shape[1] else []
    m = _m_o(cls, shape[0], shape[1], [p if cls == "double" else p != 0 for p, _i in results])
    if nargout <= 1:
        return m
    return m, _m_o("double", shape[0], shape[1], [i for _p, i in results])


def _m_operands_named(x, y, name):
    a, b = _m_a(x), _m_a(y)
    if a is None or b is None:
        raise _MError(f"{name}: wrong type argument '{'cell array' if type(x if a is None else y) is _MCell else _m_tname(x if a is None else y)}'")
    return a, b


def _m_max(*args, nargout=1):
    return _m_extreme("max", lambda p, q: p > q, args, nargout)


def _m_min(*args, nargout=1):
    return _m_extreme("min", lambda p, q: p < q, args, nargout)


def _m_nnz(x, nargout=1):
    a = _m_a(x)
    if a is None:
        raise _MError("nnz: wrong type argument 'cell array'" if type(x) is _MCell else
                      f"octave_base_value::nnz (): wrong type argument '{_m_tname(x)}'")
    return float(sum(1 for v in _m_fl(a) if v != 0))


def _m_diff(x, nargout=1):
    a = _m_a(x)
    if a is None or a.cls == "char":
        raise _MError("diff: X must be numeric or logical")
    if a.cls == "logical" and a.r * a.c == 1:
        return _MArray("logical", 0, 0, [])
    values = _m_fl(a)
    if a.r == 0:
        return _m_o("double", 0, 0 if a.c <= 1 else 1, [])  # observed in Octave 9
    if a.r == 1:
        if a.c <= 1:
            return _m_o("double", 1 if a.c == 0 else 0, 0, [])
        return _m_o("double", 1, a.c - 1, [values[j + 1] - values[j] for j in range(a.c - 1)])
    d = [values[j * a.r + i + 1] - values[j * a.r + i] for j in range(a.c) for i in range(a.r - 1)]
    return _m_o("double", a.r - 1, a.c, d)


def _m_dot(x, y, nargout=1):
    a, b = _m_a(x), _m_a(y)
    av, bv = _m_fl(a), _m_fl(b)
    if len(av) != len(bv):
        raise _MError("dot: sizes of X and Y must match")
    if not ((a.r == 1 or a.c == 1) and (b.r == 1 or b.c == 1)):
        _m_unsupported("dot de matrices")
    total = 0.0
    for p, q in zip(av, bv, strict=True):
        total += p * q
    return total


def _m_cross(x, y, nargout=1):
    a, b = _m_a(x), _m_a(y)
    if len(a.d) != 3 or len(b.d) != 3:
        raise _MError("cross: both X and Y must have 3 elements")
    p, q = _m_fl(a), _m_fl(b)
    d = [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]]
    return _m_o("double", a.r, a.c, d)


def _m_norm(x, p=None, nargout=1):
    a = _m_a(x)
    if a is None:
        raise _MError("norm: X must be a numeric matrix")
    if not (a.r == 1 or a.c == 1) and a.d:
        _m_unsupported("la norme d'une matrice")
    values = _m_fl(a)
    kind = 2.0 if p is None else (_m_fl(_m_a(p))[0] if not _m_ischar(p) else _m_text(p))
    if kind == 2.0:
        scale = max((abs(v) for v in values), default=0.0)
        if scale == 0 or scale != scale or scale == _m_math.inf:
            return scale if not any(v != v for v in values) else _m_math.nan
        total = 0.0
        for v in values:
            total += (v / scale) * (v / scale)
        return scale * _m_math.sqrt(total)
    if kind == 1.0:
        return _m_fsum([abs(v) for v in values])
    if kind == _m_math.inf or kind == "inf" or kind == "Inf":
        return max((abs(v) for v in values), default=0.0)
    _m_unsupported("cette norme")


# -- sorting and searching ----------------------------------------------------------------------------------------
def _m_sort_key(descending):
    """The order of sort: NaN last in ascending order, first in descending order (as Octave)."""
    if descending:
        return lambda pair: (0 if pair[0] != pair[0] else 1, -pair[0] if pair[0] == pair[0] else 0.0, pair[1])
    return lambda pair: (1 if pair[0] != pair[0] else 0, pair[0] if pair[0] == pair[0] else 0.0, pair[1])


def _m_sort(x, *args, nargout=1):
    """sort(x), sort(x, dim), sort(x, 'descend'), [s, i] = sort(…); a stable sort; a cell array of strings too."""
    descending = False
    dim = None
    for arg in args:
        if _m_ischar(arg):
            mode = _m_text(arg).lower()
            if mode not in ("ascend", "descend"):
                raise _MError('sort: MODE must be either "ascend" or "descend"')
            descending = mode == "descend"
        else:
            dim = arg
    if type(x) is _MStruct or type(x) is _MFunc:
        raise _MError(f"octave_base_value::sort (): wrong type argument '{_m_tname(x)}'")
    if type(x) is _MCell:
        if not all(_m_ischar(v) for v in x.d):
            raise _MError("sort: only cell arrays of character strings may be sorted")
        if x.r > 1 and x.c > 1:
            _m_unsupported("sort d'une matrice de cellules")
        order = sorted(range(len(x.d)), key=lambda i: (_m_text(x.d[i]), i), reverse=False)
        if descending:
            order = sorted(range(len(x.d)), key=lambda i: _m_text(x.d[i]), reverse=True)
        out = _MCell(x.r, x.c, [x.d[i] for i in order])
        if nargout <= 1:
            return out
        return out, _m_o("double", x.r, x.c, [float(i + 1) for i in order])
    a = _m_a(x)
    if a is None:
        raise _MError(f"sort: wrong type argument '{_m_tname(x)}'" if type(x) is not _MStruct else "sort: only cell arrays of character strings may be sorted")
    k = _m_dim_of(a, dim, "sort")
    values = _m_fl(a)
    out = list(a.d)
    index = [0.0] * len(out)
    key = _m_sort_key(descending)

    def place(positions):
        pairs = sorted(((values[p], n) for n, p in enumerate(positions)), key=key)
        for slot, (_v, n) in zip(positions, pairs, strict=True):
            out[slot] = a.d[positions[n]]
            index[slot] = float(n + 1)

    if k == 1:
        for j in range(a.c):
            place(list(range(j * a.r, (j + 1) * a.r)))
    elif k == 2:
        for i in range(a.r):
            place([j * a.r + i for j in range(a.c)])
    s = _m_o(a.cls, a.r, a.c, out)
    if nargout <= 1:
        return s
    return s, _m_o("double", a.r, a.c, index)


def _m_unique(x, *args, nargout=1):
    """unique(x): the sorted distinct values (a column, a row for a row vector); [u, i, j] = unique(x)."""
    options = [_m_text(v) for v in args if _m_ischar(v)]
    if [o for o in options if o not in ("stable", "sorted", "first", "last")]:
        _m_unsupported("cette option de unique")
    stable = "stable" in options
    first = "first" in options or stable
    if type(x) is _MCell:
        if not all(_m_ischar(v) for v in x.d):
            raise _MError("unique: X must be an array or cell array of strings")
        items = [_m_text(v) for v in x.d]
        row = x.r == 1 and x.c >= 1

        def build(values):
            if row:
                return _MCell(1, len(values), values)
            if values or x.d:
                return _MCell(len(values), 1 if values else 0, values)
            return _MCell(0, 0 if x.r == 0 and x.c == 0 else 1, [])

        texts = True
    else:
        a = _m_a(x)
        if a is None:
            raise _MError("unique: X must be an array or cell array of strings")
        items = list(a.d)
        numbers = _m_fl(a)
        row = a.r == 1 and a.c >= 1
        cls = a.cls

        if a.r * a.c == 0 and (a.r or a.c) and cls == "char":
            raise _MError("zeros: invalid class name")  # unique.m of Octave 9 calls zeros (0, 1, "char")

        def build(values):
            if not values and a.r * a.c == 0:
                return _m_o(cls, a.r if a.r == 0 and a.c == 0 else (1 if row else 0), 0 if a.r == 0 and a.c == 0 else (0 if row else 1), [])
            return _m_o(cls, 1, len(values), values) if row else _m_o(cls, len(values), 1, values)

        texts = False
    n = len(items)
    if not texts:
        keys = numbers
        order = sorted(range(n), key=lambda i: (1 if keys[i] != keys[i] else 0, keys[i] if keys[i] == keys[i] else 0.0, i))
    else:
        keys = items
        order = sorted(range(n), key=lambda i: (keys[i], i))

    def same(p, q):
        return keys[p] == keys[q]

    groups = []
    for i in order:
        if groups and same(groups[-1][0], i):
            groups[-1].append(i)
        else:
            groups.append([i])
    if stable:
        groups.sort(key=lambda g: g[0])
    chosen = [g[0] if first else g[-1] for g in groups]
    u = build([items[g[0]] for g in groups])
    if nargout <= 1:
        return u
    position = {}
    for k, g in enumerate(groups):
        for i in g:
            position[i] = float(k + 1)
    iv = [float(c + 1) for c in chosen]
    jv = [position[i] for i in range(n)]
    i_out = _m_o("double", 1, len(iv), iv) if row else _m_o("double", len(iv), 1, iv)
    j_out = _m_o("double", 1, len(jv), jv) if row else _m_o("double", len(jv), 1, jv)
    return (u, i_out, j_out)[:nargout]


def _m_find(x, n=None, *rest, nargout=1):
    """find(x), find(x, n): the positions of the nonzero items (a row for a row vector, a column otherwise)."""
    if rest:
        _m_unsupported("find(x, n, 'last')" if _m_ischar(rest[0]) else "find à plus de deux arguments")
    a = _m_a(x)
    if a is None:
        raise _MError(f"find: wrong type argument '{_m_tname(x)}'")
    values = _m_fl(a)
    found = [i for i, v in enumerate(values) if v != 0]
    if n is not None:
        limit = _m_fl(_m_a(n))[0]
        if limit < 1 or limit != int(limit):
            raise _MError("find: N must be an integer greater than zero")
        found = found[:int(limit)]
    if nargout <= 1:
        positions = [float(i + 1) for i in found]
        return _m_find_shape(a, positions)
    rows = [float(i % a.r + 1) for i in found] if a.r else []
    cols = [float(i // a.r + 1) for i in found] if a.r else []
    outs = [_m_find_shape(a, rows), _m_find_shape(a, cols)]
    if nargout >= 3:
        outs.append(_m_o(a.cls if a.cls != "char" else "char", *_m_dims(_m_find_shape(a, rows)), [a.d[i] for i in found]) if found else _m_find_shape(a, []))
    return tuple(outs[:nargout])


def _m_find_shape(a, values):
    n = len(values)
    if not n and a.r == 0 and a.c == 0 and a.cls == "logical":
        return _MArray("double", 0, 1, [])  # find of a logical 0x0 is 0x1 (of [] it is 0x0)
    if a.r == 1 and a.c != 1:
        return _m_o("double", 1, n, values)
    if a.r * a.c == 1 or (a.r == 0 and a.c == 0):
        return _m_o("double", 1 if n else 0, n if n else 0, values) if n else _m_empty()
    return _m_o("double", n, 1, values)


def _m_ismember(x, s, nargout=1):
    """ismember(x, s): whether each item of x is in s (a string in a cell array of strings)."""
    if _m_ischar(x) and type(s) is _MCell:
        text = _m_text(x)
        hits = [i for i, v in enumerate(s.d) if _m_ischar(v) and _m_text(v) == text]
        found = bool(hits)
        if nargout <= 1:
            return found
        return found, float(hits[0] + 1) if hits else 0.0
    if type(x) is _MCell and type(s) is _MCell:
        texts = [_m_text(v) for v in s.d]
        flags = [_m_text(v) in texts for v in x.d]
        out = _m_o("logical", x.r, x.c, flags)
        if nargout <= 1:
            return out
        return out, _m_o("double", x.r, x.c, [float(texts.index(_m_text(v)) + 1) if f else 0.0 for v, f in zip(x.d, flags, strict=True)])
    a, b = _m_a(x), _m_a(s)
    if a is None or b is None:
        _m_unsupported("ismember de ces valeurs")
    pool = _m_fl(b)
    values = _m_fl(a)
    first = {}
    for i, v in enumerate(pool):
        first.setdefault(v, i)
    flags = [v in first for v in values]
    out = _m_o("logical", a.r, a.c, flags)
    if nargout <= 1:
        return out
    return out, _m_o("double", a.r, a.c, [float(first[v] + 1) if f else 0.0 for v, f in zip(values, flags, strict=True)])


def _m_setargs(name, a, b):
    """validsetargs.m of Octave 9: a cell array of strings goes with text, or with an empty value."""
    icx, icy = _m_iscellstr(a), _m_iscellstr(b)
    if icx or icy:
        if icx and _m_ischar(b):
            return a, _m_cellstr_row(b)
        if icy and _m_ischar(a):
            return _m_cellstr_row(a), b
        if icy and _m_isempty(a):
            return _MCell(0, 0, []), b
        if icx and _m_isempty(b):
            return a, _MCell(0, 0, [])
        if not (icx and icy):
            raise _MError(f"{name}: cell array of strings cannot be combined with a nonstring value")
        return a, b
    if _m_a(a) is None or _m_a(b) is None:
        raise _MError(f"{name}: A and B must be arrays or cell arrays of strings")
    return a, b


def _m_cellstr_row(x):
    a = _m_a(x)
    if a.r > 1:
        _m_unsupported("cellstr d'une matrice de caractères")
    return _MCell(1, 1, [x])


def _m_all_items(x):
    """x(:)"""
    return _m_index(x, "x", (_M_COLON,))


def _m_set_matches(c):
    """The positions (1-based, a column) where an item of a sorted column equals the next one."""
    n = _m_numel(c)
    if n < 2:
        return _MArray("double", 0, 1, [])
    head = _m_index(c, "c", (_m_range(1.0, 1.0, float(n - 1)),))
    tail = _m_index(c, "c", (_m_range(2.0, 1.0, float(n)),))
    same = _m_strcmp(head, tail) if _m_iscellstr(c) else _m_eq(head, tail)
    return _m_find(same)


def _m_union(x, y, nargout=1):
    """union.m of Octave 9: unique([a(:); b(:)]), a row when a and b are rows."""
    if nargout > 1:
        _m_unsupported("[c, ia, ib] = union(…)")
    a, b = _m_setargs("union", x, y)
    c = _m_vcat([_m_all_items(a), _m_all_items(b)])
    if _m_isrow(a) and _m_isrow(b):
        c = _m_transpose(c)
    return _m_unique(c)


def _m_intersect(x, y, nargout=1):
    """intersect.m of Octave 9."""
    if nargout > 1:
        _m_unsupported("[c, ia, ib] = intersect(…)")
    a, b = _m_setargs("intersect", x, y)
    if _m_isempty(a) or _m_isempty(b):
        if _m_isnumeric(a) and _m_isnumeric(b):
            return _m_empty()
        return _MCell(0, 0, []) if type(b) is _MCell else ""
    row = _m_isrow(a) and _m_isrow(b)
    a, b = _m_unique(a), _m_unique(b)
    c = _m_sort(_m_vcat([_m_all_items(a), _m_all_items(b)]))
    c = _m_index(c, "c", (_m_set_matches(c),))
    return _m_transpose(c) if row else c


def _m_setdiff(x, y, nargout=1):
    """setdiff.m of Octave 9."""
    if nargout > 1:
        _m_unsupported("[c, i] = setdiff(…)")
    a, b = _m_setargs("setdiff", x, y)
    row = _m_isrow(a)
    c = _m_unique(a)
    if not _m_isempty(c) and not _m_isempty(b):
        b = _m_unique(b)
        csort, idx = _m_sort(_m_vcat([_m_all_items(c), _m_all_items(b)]), nargout=2)
        dups = _m_set_matches(csort)
        c = _m_delete(c, "c", (_m_index(idx, "idx", (dups,)),))
        c = _m_transpose(_m_all_items(c)) if row else _m_all_items(c)
    return c


def _m_triu(x, k=None, nargout=1):
    a = _m_a(x)
    shift = 0 if k is None else int(_m_fl(_m_a(k))[0])
    zero = _m_blank(a.cls)
    return _m_o(a.cls, a.r, a.c, [a.d[j * a.r + i] if j - i >= shift else zero for j in range(a.c) for i in range(a.r)])


def _m_tril(x, k=None, nargout=1):
    a = _m_a(x)
    shift = 0 if k is None else int(_m_fl(_m_a(k))[0])
    zero = _m_blank(a.cls)
    return _m_o(a.cls, a.r, a.c, [a.d[j * a.r + i] if j - i <= shift else zero for j in range(a.c) for i in range(a.r)])


def _m_trace(x, nargout=1):
    a = _m_a(x)
    if a.r != a.c:
        raise _MError("trace: only valid on square matrix")
    values = _m_fl(a)
    return _m_fsum([values[i * a.r + i] for i in range(a.r)])


def _m_isequal(x, *others, nargout=1):
    """isequal(a, b, …): the same size and the same values, whatever the class (NaN is never equal)."""
    for y in others:
        if not _m_equal(x, y):
            return False
    return True


def _m_equal(x, y):
    tx, ty = type(x), type(y)
    if tx is _MCell or ty is _MCell:
        return tx is ty and (x.r, x.c) == (y.r, y.c) and all(_m_equal(p, q) for p, q in zip(x.d, y.d, strict=True))
    if tx is _MStruct or ty is _MStruct:
        return tx is ty and set(x.f) == set(y.f) and all(_m_equal(x.f[k], y.f[k]) for k in x.f)
    if tx is _MFunc or ty is _MFunc:
        return tx is ty and x.fn is y.fn
    a, b = _m_a(x), _m_a(y)
    if (a.r, a.c) != (b.r, b.c):
        return False
    return _m_fl(a) == _m_fl(b)


# -- strings ------------------------------------------------------------------------------------------------------
def _m_strings_of(x, name, wrong=None, wrong_item=None):
    """The strings of a char row or of a cell array of strings (with a function to rebuild the result). wrong: Octave's
    message for another value (None: regexprep, which converts numbers to text, a conversion not translated)."""
    if _m_ischar(x):
        a = _m_a(x)
        if a.r > 1:
            _m_unsupported(f"{name} d'une matrice de caractères")
        return [_m_text(x)], lambda values: values[0]
    if wrong is None:
        if type(x) is _MStruct:
            raise _MError("octave_base_value::convert_to_str_internal (): wrong type argument 'scalar struct'")
        if type(x) is not _MCell or not all(_m_ischar(v) for v in x.d):
            _m_unsupported(f"{name} d'une valeur qui n'est pas du texte (Octave la convertit en caractères)")
    if type(x) is _MCell:
        if not all(_m_ischar(v) for v in x.d):
            raise _MError(wrong_item or wrong)
        return [_m_text(v) for v in x.d], lambda values: _MCell(x.r, x.c, list(values))
    raise _MError(wrong)


_M_SPACE = " \t\n\v\f\r\x00"


def _m_strtrim(x, nargout=1):
    texts, rebuild = _m_strings_of(x, "strtrim", "strtrim: S argument must be a string or cellstring")
    return rebuild([t.strip(_M_SPACE) for t in texts])


def _m_deblank(x, nargout=1):
    if _m_ischar(x) or type(x) is _MCell:
        texts, rebuild = _m_strings_of(x, "deblank", "deblank: S argument must be a string or cellstring")
        return rebuild([t.rstrip(_M_SPACE) for t in texts])
    raise _MError("deblank: S argument must be a string or cellstring")


def _m_case(x, fn):
    if _m_ischar(x):
        a = _m_a(x)
        return _m_o("char", a.r, a.c, [fn(v) for v in a.d])
    if type(x) is _MCell:
        return _MCell(x.r, x.c, [_m_case(v, fn) for v in x.d])
    if _m_class(x) == "logical":  # upper(true) is the double 1
        a = _m_a(x)
        return _m_o("double", a.r, a.c, _m_fl(a))
    return x


def _m_upper(x, nargout=1):
    return _m_case(x, lambda ch: ch.upper() if "a" <= ch <= "z" else ch)


def _m_lower(x, nargout=1):
    return _m_case(x, lambda ch: ch.lower() if "A" <= ch <= "Z" else ch)


def _m_strcat(*args, nargout=1):
    """strcat: char arguments lose their trailing blanks; with a cell array, item by item without trimming."""
    if any(type(a) is _MCell for a in args):
        size = None
        for a in args:
            if type(a) is _MCell and a.r * a.c != 1:
                size = (a.r, a.c)
        r, c = size or (1, 1)
        out = [""] * (r * c)
        for a in args:
            for k in range(r * c):
                if type(a) is _MCell:
                    item = a.d[k if a.r * a.c != 1 else 0]
                else:
                    item = a
                out[k] += _m_text(item)
        return _MCell(r, c, out)
    pieces = []
    for a in args:
        if _m_ischar(a):
            pieces.append(_m_text(a).rstrip(" \t\n\v\f\r\x00"))
        elif _m_a(a) is not None:
            pieces.append("".join(_m_chr(v) for v in _m_fl(_m_a(a))))  # a number: its character
        else:
            raise _MError("strcat: inputs must be strings or cells of strings")
    return "".join(pieces)


def _m_cmp_items(x, y, test):
    if type(x) is _MCell or type(y) is _MCell:
        other = y if type(x) is _MCell else x
        if type(other) is not _MCell and not _m_ischar(other):
            return False  # strcmp(1, {'a', 'b'}) is a single false
        if type(x) is _MCell and type(y) is _MCell:
            if x.r * x.c == 1:
                x, y = y, x
            if y.r * y.c == 1:
                return _m_o("logical", x.r, x.c, [test(p, y.d[0]) for p in x.d])
            if (x.r, x.c) != (y.r, y.c):
                return False
            return _m_o("logical", x.r, x.c, [test(p, q) for p, q in zip(x.d, y.d, strict=True)])
        cell, other = (x, y) if type(x) is _MCell else (y, x)
        return _m_o("logical", cell.r, cell.c, [test(p, other) for p in cell.d])
    return test(x, y)


def _m_same_text(p, q, fold=False, n=None):
    if not (_m_ischar(p) and _m_ischar(q)):
        return False
    a, b = _m_a(p), _m_a(q)
    if n is None and (a.r, a.c) != (b.r, b.c) and not (a.r * a.c == 0 and b.r * b.c == 0):
        return False
    s, t = "".join(a.d), "".join(b.d)
    if fold:
        s, t = s.lower(), t.lower()
    if n is not None:
        if len(s) < n or len(t) < n:
            return False
        return s[:n] == t[:n]
    return s == t


def _m_strcmp(x, y, nargout=1):
    return _m_cmp_items(x, y, _m_same_text)


def _m_strcmpi(x, y, nargout=1):
    return _m_cmp_items(x, y, lambda p, q: _m_same_text(p, q, True))


def _m_strncmp(x, y, n, nargout=1):
    count = int(_m_fl(_m_a(n))[0])
    if count <= 0:
        raise _MError("strncmp: N must be greater than 0")
    return _m_cmp_items(x, y, lambda p, q: _m_same_text(p, q, False, count))


def _m_strncmpi(x, y, n, nargout=1):
    count = int(_m_fl(_m_a(n))[0])
    if count <= 0:
        raise _MError("strncmpi: N must be greater than 0")
    return _m_cmp_items(x, y, lambda p, q: _m_same_text(p, q, True, count))


def _m_strrep(x, old, new, nargout=1):
    """strrep: every match replaced, matches found on the original text (they may overlap, as in Octave)."""
    if not (_m_ischar(old) and _m_ischar(new)):
        raise _MError("strrep: PTN and REP arguments must be strings or cell arrays of strings")
    texts, rebuild = _m_strings_of(x, "strrep", "strrep: S must be a string or cell array of strings",
                                   "strrep: each element of S must be a string")
    p, r = _m_text(old), _m_text(new)

    def one(s):
        if not p:
            return s
        starts = [i for i in range(len(s) - len(p) + 1) if s.startswith(p, i)]
        if not starts:
            return s
        out = []
        last = 0
        for i in starts:
            if i >= last:
                out.append(s[last:i])
            else:
                out.append("")
            out.append(r)
            last = max(last, i + len(p))
        out.append(s[last:])
        return "".join(out)

    return rebuild([one(t) for t in texts])


def _m_strsplit(x, delimiter=None, *rest, nargout=1):
    """strsplit(s), strsplit(s, d): consecutive delimiters collapsed (the default of Octave and MATLAB)."""
    if rest:
        _m_unsupported("les options de strsplit")
    if not _m_ischar(x):
        raise _MError("strsplit: S and DEL must be string values")
    text = _m_text(x)
    if delimiter is None:
        seps = [" "]
    elif type(delimiter) is _MCell:
        seps = [_m_escapes(_m_text(v)) for v in delimiter.d]
    elif _m_ischar(delimiter):
        seps = [_m_escapes(_m_text(delimiter))]
    else:
        raise _MError("strsplit: S and DEL must be string values")
    seps = sorted(seps, key=len, reverse=True)
    parts = []
    current = []
    i = 0
    last_sep = False
    while i < len(text):
        for sep in seps:
            if sep and text.startswith(sep, i):
                if not last_sep:
                    parts.append("".join(current))
                    current = []
                last_sep = True
                i += len(sep)
                break
        else:
            current.append(text[i])
            last_sep = False
            i += 1
    parts.append("".join(current))
    return _MCell(1, len(parts), parts)


def _m_strjoin(c, delimiter=" ", nargout=1):
    if type(c) is not _MCell or not all(_m_ischar(v) for v in c.d):
        raise _MError("strjoin: CSTR must be a cell array of strings")
    sep = _m_escapes(_m_text(delimiter))
    return sep.join(_m_text(v) for v in c.d)


def _m_strfind(x, pattern, nargout=1):
    if not _m_ischar(pattern):
        raise _MError("strfind: PATTERN must be a string or cell array of strings")
    p = _m_text(pattern)

    def one(s):
        found = [float(i + 1) for i in range(len(s) - len(p) + 1) if p and s.startswith(p, i)]
        return _m_o("double", 1, len(found), found) if found else _m_empty()

    if type(x) is _MCell:
        return _MCell(x.r, x.c, [one(_m_text(v)) for v in x.d])
    if not _m_ischar(x):
        raise _MError("strfind: STR must be a string or cell array of strings")
    return one(_m_text(x))


def _m_str2double(x, nargout=1):
    def one(v):
        if not _m_ischar(v):
            return _m_math.nan
        a = _m_a(v)
        if a.r > 1:
            return _m_math.nan
        s = _m_text(v).strip().replace(",", "")
        low = s.lower()
        for sign in ("", "+", "-"):
            if low in (sign + "inf", sign + "infinity"):
                return -_m_math.inf if sign == "-" else _m_math.inf
            if low == sign + "nan":
                return _m_math.nan
        if not s or not all(ch in "0123456789.eEdD+-" for ch in s):
            return _m_math.nan
        try:
            return float(s.replace("d", "e").replace("D", "e"))
        except ValueError:
            return _m_math.nan

    if type(x) is _MCell:
        return _m_o("double", x.r, x.c, [one(v) for v in x.d])
    return one(x)


def _m_isspace(x, nargout=1):
    if not _m_ischar(x):
        a = _m_a(x)
        if a is None:
            raise _MError(f"isspace: wrong type argument '{_m_tname(x)}'")
        return _m_o("logical", a.r, a.c, [ch in " \t\n\v\f\r" for ch in _m_as_chars(a)])
    a = _m_a(x)
    return _m_o("logical", a.r, a.c, [ch in " \t\n\v\f\r" for ch in a.d])


def _m_as_chars(a, value=False):
    """The characters Octave makes of numbers for isletter, isspace…: each code rounded; a code outside 0..255 gives
    the character 0 and one warning."""
    out = []
    wrong = False
    for v in _m_fl(a):
        if v != v:
            raise _MError("invalid conversion from NaN to character")
        code = _m_round1(v)
        if not 0 <= code <= 255:
            wrong = True
            code = 0
        if value and code > 127:
            _m_high_char()
        out.append(chr(int(code)))
    if wrong:
        _m_sys.stdout.flush()
        _m_sys.stderr.write("warning: range error for conversion to character value\n")
    return out


def _m_char_test(x, test):
    if not _m_ischar(x):
        a = _m_a(x)
        if a is None:
            return False
        return _m_o("logical", a.r, a.c, [test(ch) for ch in _m_as_chars(a)])
    a = _m_a(x)
    return _m_o("logical", a.r, a.c, [test(ch) for ch in a.d])


def _m_isletter(x, nargout=1):
    return _m_char_test(x, lambda ch: ("a" <= ch <= "z") or ("A" <= ch <= "Z"))


def _m_isdigit(x, nargout=1):
    return _m_char_test(x, lambda ch: "0" <= ch <= "9")


def _m_isupper(x, nargout=1):
    return _m_char_test(x, lambda ch: "A" <= ch <= "Z")


def _m_islower(x, nargout=1):
    return _m_char_test(x, lambda ch: "a" <= ch <= "z")


def _m_blanks(n, nargout=1):
    count = _m_fl(_m_a(n))[0]
    if count < 0 or count != int(count):
        raise _MError("blanks: N must be a non-negative integer")
    return " " * int(count) if count else _MArray("char", 1, 0, [])


def _m_fix_affix(x, pattern, name, test):
    texts, rebuild = _m_strings_of(x, name, f"{name}: STR must be a string or cell array of strings")
    if type(pattern) is _MCell:
        pats = [_m_text(v) for v in pattern.d]
    elif _m_ischar(pattern):
        pats = [_m_text(pattern)]
    else:
        raise _MError(f"{name}: PATTERN must be a string or cell array of strings")
    flags = [any(test(t, p) for p in pats) for t in texts]
    if type(x) is _MCell:
        return _m_o("logical", x.r, x.c, flags)
    return flags[0]


def _m_startsWith(x, pattern, nargout=1):
    return _m_fix_affix(x, pattern, "startsWith", lambda t, p: t.startswith(p))


def _m_endsWith(x, pattern, nargout=1):
    return _m_fix_affix(x, pattern, "endsWith", lambda t, p: t.endswith(p))


# -- regular expressions (the common subset of PCRE and Python's re) ----------------------------------------------
def _m_pattern(text):
    """A pattern of regexp: the constructs whose meaning differs between PCRE and Python's re are refused."""
    for bad in ("(?<", "(?P", "\\k<", "(?#", "\\Q", "\\E", "(?(", "\\p{", "\\X", "\\G", "\\z", "[[:"):
        if bad in text and not (bad == "(?<" and ("(?<=" in text or "(?<!" in text) and text.count("(?<") == text.count("(?<=") + text.count("(?<!")):
            _m_unsupported(f"le motif d'expression régulière « {bad} »")
    import re as _m_re
    try:
        return _m_re.compile(text)
    except _m_re.error as exc:
        raise _MError(f"regexp: {exc}") from None


def _m_replacement(template, match):
    """$0, $1… of a replacement of regexprep; the escapes \\n, \\t, \\\\ and \\$."""
    out = []
    i = 0
    n = len(template)
    while i < n:
        ch = template[i]
        if ch == "$" and i + 1 < n and template[i + 1].isdigit():
            j = i + 1
            while j < n and template[j].isdigit():
                j += 1
            k = int(template[i + 1:j])
            out.append((match.group(k) or "") if k <= (match.re.groups) else "")
            i = j
        elif ch == "\\" and i + 1 < n:
            nxt = template[i + 1]
            out.append({"n": "\n", "t": "\t"}.get(nxt, nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _m_regexprep(x, pattern, replacement, *options, nargout=1):
    flags = [_m_text(o) for o in options]
    if [f for f in flags if f not in ("once", "ignorecase")]:
        _m_unsupported("cette option de regexprep")
    import re as _m_re
    compiled = _m_pattern(_m_text(pattern))
    if "ignorecase" in flags:
        compiled = _m_re.compile(compiled.pattern, _m_re.IGNORECASE)
    template = _m_text(replacement)
    texts, rebuild = _m_strings_of(x, "regexprep")
    count = 1 if "once" in flags else 0
    return rebuild([compiled.sub(lambda m: _m_replacement(template, m), t, count=count) for t in texts])


def _m_regexp(x, pattern, *options, nargout=1):
    """regexp(str, pat, 'match' | 'tokens' | 'split' | 'start' | 'end' | 'once' …): the outputs named, in order."""
    names = [_m_text(o) for o in options]
    once = "once" in names
    names = [o for o in names if o != "once"]
    if [o for o in names if o not in ("match", "tokens", "split", "start", "end")]:
        _m_unsupported("cette option de regexp")
    if not names:
        names = ["start", "end", "te", "match", "tokens", "names", "split"]
        if nargout > 1 and nargout > 2:
            _m_unsupported("regexp sans option avec plus de deux sorties")
    if type(x) is _MStruct:
        raise _MError("octave_base_value::convert_to_str_internal (): wrong type argument 'scalar struct'")
    if not _m_ischar(x):
        _m_unsupported("regexp d'une cellule ou d'un nombre (Octave convertit les nombres en caractères)")
    text = _m_text(x)
    compiled = _m_pattern(_m_text(pattern))
    matches = list(compiled.finditer(text))
    if once:
        matches = matches[:1]
    results = []
    for name in names[:max(nargout, 1)]:
        if name == "match":
            items = [m.group(0) for m in matches]
            results.append((items[0] if items else "") if once else _MCell(1, len(items), items))
        elif name == "tokens":
            def toks(m):
                groups = [g if g is not None else "" for g in m.groups()] if compiled.groups else [m.group(0)]
                return _MCell(1, len(groups), groups)
            items = [toks(m) for m in matches]
            results.append((items[0] if items else _MCell(1, 0, [])) if once else _MCell(1, len(items), items))
        elif name == "split":
            pieces = []
            last = 0
            for m in matches:
                pieces.append(text[last:m.start()])
                last = m.end()
            pieces.append(text[last:])
            results.append(_MCell(1, len(pieces), pieces))
        elif name in ("start", "end"):
            values = [float(m.start() + 1) if name == "start" else float(m.end()) for m in matches]
            if once:
                results.append(values[0] if values else _m_empty())
            else:
                results.append(_m_o("double", 1, len(values), values) if values else _MArray("double", 1, 0, []))
        else:
            _m_unsupported("regexp sans option avec plus de deux sorties")
    if nargout <= 1:
        return results[0]
    return tuple(results)


# -- structures and cell arrays -------------------------------------------------------------------------------------
def _m_struct(*args, nargout=1):
    """struct(), struct('a', v, 'b', w…): a scalar structure; a cell value of one item gives its content."""
    if len(args) % 2:
        raise _MError("struct: additional arguments must occur as \"field\", VALUE pairs")
    fields = {}
    for k in range(0, len(args), 2):
        name, value = args[k], args[k + 1]
        if not _m_ischar(name):
            raise _MError("struct: additional arguments must occur as \"field\", VALUE pairs")
        if type(value) is _MCell:
            if value.r * value.c != 1:
                _m_unsupported("un tableau de structures (struct avec une cellule de plusieurs éléments)")
            value = value.d[0]
        fields[_m_text(name)] = value
    return _MStruct(fields)


def _m_fieldnames(s, nargout=1):
    if type(s) is _MError:
        names = ["message", "identifier", "stack"]
    elif type(s) is not _MStruct:
        raise _MError("fieldnames: Invalid input argument")
    else:
        names = list(s.f)
    return _MCell(len(names), 1 if names else 0, names) if names else _MCell(0, 1, [])


def _m_isfield(s, name, nargout=1):
    if type(s) is _MError:
        s = _MStruct({"message": None, "identifier": None, "stack": None})  # its fields only
    if type(s) is not _MStruct:
        return False if type(name) is not _MCell else _m_o("logical", name.r, name.c, [False] * len(name.d))
    if type(name) is _MCell:
        return _m_o("logical", name.r, name.c, [_m_ischar(v) and _m_text(v) in s.f for v in name.d])
    return _m_ischar(name) and _m_text(name) in s.f


def _m_rmfield(s, name, nargout=1):
    if type(s) is not _MStruct:
        raise _MError("rmfield: first argument must be a struct")
    names = [_m_text(v) for v in name.d] if type(name) is _MCell else [_m_text(name)]
    fields = dict(s.f)
    for n in names:
        if n not in fields:
            raise _MError(f"rmfield: structure does not contain remove field {n}")
        del fields[n]
    return _MStruct(fields)


def _m_setfield(s, name, value, nargout=1):
    if type(s) is not _MStruct:
        _m_unsupported("setfield sur une valeur qui n'est pas une structure")
    fields = dict(s.f)
    fields[_m_text(name)] = value
    return _MStruct(fields)


def _m_getfield(s, name, nargout=1):
    return _m_field(s, _m_text(name))


def _m_orderfields(s, nargout=1):
    if type(s) is not _MStruct:
        raise _MError("orderfields: argument must be a struct")
    return _MStruct({k: s.f[k] for k in sorted(s.f)})


def _m_numfields(s, nargout=1):
    return float(len(s.f)) if type(s) is _MStruct else 0.0


def _m_struct2cell(s, nargout=1):
    values = list(s.f.values())
    return _MCell(len(values), 1, values) if values else _MCell(0, 1, [])


def _m_cell2struct(c, fields, dim=None, nargout=1):
    names = [_m_text(v) for v in fields.d] if type(fields) is _MCell else [_m_text(fields)]
    if type(c) is not _MCell or len(c.d) != len(names):
        _m_unsupported("cell2struct vers un tableau de structures")
    return _MStruct(dict(zip(names, c.d, strict=True)))


def _m_deal(*args, nargout=1):
    if len(args) == 1:
        return args[0] if nargout <= 1 else tuple([args[0]] * nargout)
    if nargout != len(args) and not (nargout <= 1 and len(args) == 1):
        raise _MError("deal: nargin > 1 and nargin != nargout")
    return args[0] if nargout <= 1 else tuple(args)


def _m_fun_of(f, name):
    """The function cellfun and arrayfun call: a handle, or the name of a function (a str)."""
    if type(f) is _MFunc:
        return f
    raise _MError(f"{name}: argument NAME must be a string or function handle")


def _m_apply_each(name, f, arrays, options, nargout):
    """The loop of cellfun and arrayfun: f on the items of the same place; UniformOutput true gathers scalars."""
    uniform = True
    handler = None
    k = 0
    while k < len(options):
        key = _m_text(options[k]).lower() if _m_ischar(options[k]) else None
        if key == "uniformoutput" and k + 1 < len(options):
            uniform = _m_true(options[k + 1])
            k += 2
        elif key == "errorhandler" and k + 1 < len(options):
            handler = options[k + 1]
            k += 2
        else:
            break
    if k < len(options):
        _m_unsupported(f"ces arguments de {name}")
    if handler is not None:
        _m_unsupported(f"{name}(…, 'ErrorHandler', …)")
    sizes = [_m_dims(a) for a in arrays]
    for size in sizes[1:]:
        if size != sizes[0]:
            raise _MError(f"{name}: all the input arguments must have the same size and shape")
    r, c = sizes[0]
    count = max(nargout, 1)
    columns = [[] for _ in range(count)]
    for k in range(r * c):
        args = [a.d[k] if type(a) is _MCell else _m_item(a, k) for a in arrays]
        if nargout == 0:
            value = f(*args, nargout=0)
            values = [] if value is None else [value]
        else:
            value = f(*args, nargout=count)
            values = list(value) if count > 1 else [value]
        if uniform:
            for v in values:
                if not (type(v) in (float, bool) or (type(v) is str and len(v) == 1) or (type(v) is _MArray and v.r * v.c == 1)):
                    raise _MError(f"{name}: all values must be scalars when UniformOutput = true; use the 'UniformOutput', false options")
        if nargout == 0 and values:
            columns[0].append(values[0])
        else:
            for slot, v in zip(columns, values, strict=False):
                slot.append(v)
    outs = []
    for slot in columns[:count]:
        if not uniform:
            outs.append(_MCell(r, c, slot))
            continue
        if not slot:
            if nargout == 0:
                return None
            outs.append(_m_o("double", r, c, []))
            continue
        classes = {_m_class(v) for v in slot}
        if len(classes) > 1:
            cls = "double"
            items = [_m_fl(_m_a(v))[0] for v in slot]
        else:
            cls = classes.pop()
            items = [_m_a(v).d[0] for v in slot]
        outs.append(_m_o(cls, r, c, items))
    if nargout <= 1:
        return outs[0]
    return tuple(outs)


def _m_item(a, k):
    """The k-th item of an array, as a value (arrayfun)."""
    t = type(a)
    if t is float or t is bool or t is _MStruct or t is _MFunc:
        return a
    if t is str:
        return a[k]
    return _m_o(a.cls, 1, 1, [a.d[k]])


_M_CELLFUN_NAMES = {"isempty", "length", "numel", "ndims", "prodofsize", "isreal", "isclass", "islogical", "isnumeric", "size"}


def _m_cellfun(f, *args, nargout=1):
    if _m_ischar(f):
        name = _m_text(f)
        if name == "isempty":
            c = args[0]
            return _m_o("logical", c.r, c.c, [_m_numel(v) == 0 for v in c.d])
        if name in ("length", "numel", "ndims"):
            c = args[0]
            fn = {"length": _m_length, "numel": _m_numel_b, "ndims": _m_ndims}[name]
            return _m_o("double", c.r, c.c, [fn(v) for v in c.d])
        if name == "isreal":
            c = args[0]
            return _m_o("logical", c.r, c.c, [_m_isreal(v) for v in c.d])
        if name in ("islogical", "isnumeric"):
            c = args[0]
            test = _m_islogical if name == "islogical" else _m_isnumeric
            return _m_o("logical", c.r, c.c, [test(v) for v in c.d])
        if name == "isclass":
            c, cls = args[0], _m_text(args[1])
            return _m_o("logical", c.r, c.c, [_m_class(v) == cls for v in c.d])
        _m_unsupported(f"cellfun('{name}', …) : passez une poignée @{name}")
    cells = []
    rest = list(args)
    while rest and type(rest[0]) is _MCell:
        cells.append(rest.pop(0))
    if not cells:
        raise _MError("cellfun: C must be a cell array")
    return _m_apply_each("cellfun", _m_fun_of(f, "cellfun"), cells, rest, nargout)


def _m_arrayfun(f, *args, nargout=1):
    if _m_ischar(f):
        _m_unsupported(f"arrayfun('{_m_text(f)}', …) : passez une poignée")
    arrays = []
    rest = list(args)
    while rest and not (_m_ischar(rest[0]) and _m_text(rest[0]).lower() in ("uniformoutput", "errorhandler")):
        arrays.append(rest.pop(0))
    if not arrays:
        raise _MError("Invalid call to arrayfun", "Octave:invalid-fun-call")
    converted = []
    for a in arrays:
        if type(a) is _MCell:
            converted.append(_MCell(a.r, a.c, [_MCell(1, 1, [v]) for v in a.d]))
        elif type(a) in (_MStruct, _MFunc):
            converted.append(_MCell(1, 1, [a]))
        else:
            arr = _m_a(a)
            converted.append(_MCell(arr.r, arr.c, [_m_o(arr.cls, 1, 1, [v]) for v in arr.d]))
    return _m_apply_each("arrayfun", _m_fun_of(f, "arrayfun"), converted, rest, nargout)


def _m_feval(f, *args, nargout=1):
    if type(f) is _MFunc:
        return f(*args, nargout=nargout)
    if _m_ischar(f):  # the translation keeps no table of names: a name computed while running is not resolved
        _m_unsupported(f"feval('{_m_text(f)}', …) avec un nom calculé à l'exécution (passez une poignée, @{_m_text(f)})")
    raise _MError("feval: FUNC must be a string or function handle")


def _m_validatestring(s, options, *rest, nargout=1):
    if not _m_ischar(s):
        raise _MError("validatestring: STR must be a character string")
    text = _m_text(s).lower()
    hits = [_m_text(v) for v in options.d if _m_text(v).lower().startswith(text)]
    if not hits:
        raise _MError(f"validatestring: '{_m_text(s)}' does not match any valid string:\n" + "\n".join(_m_text(v) for v in options.d))
    if len(hits) > 1:
        exact = [h for h in hits if h.lower() == text]
        if exact:
            return exact[0]
        shortest = min(hits, key=len)
        if all(h.lower().startswith(shortest.lower()) for h in hits):
            return shortest
        raise _MError(f"validatestring: '{_m_text(s)}' allows multiple unique matches:\n" + "\n".join(hits))
    return hits[0]


def _m_MException(identifier, fmt, *args, nargout=1):
    return _MError(_m_format(fmt, args, "sprintf") if args or "%" in _m_text(fmt) else _m_text(fmt), _m_text(identifier))


def _m_throw(err, nargout=0):
    if type(err) is not _MError:
        _m_unsupported("throw d'une valeur qui n'est pas une MException")
    raise err


def _m_getReport(err, nargout=1):
    return "error: " + err.message


def _m_lasterr(nargout=1):
    _m_unsupported("lasterr")


def _m_tic(nargout=0):
    _m_unsupported("tic/toc (le temps écoulé change à chaque exécution)")


def _m_typecast(*args, nargout=1):
    _m_unsupported("typecast")


# -- statements -----------------------------------------------------------------------------------------------
def _m_switch(subject, case):
    """case value of switch, as Octave decides: a cell array matches when one of its items does; otherwise the two
    values must have the same size and == must hold for every item (two empty values match)."""
    if type(case) is _MCell:
        return any(_m_switch(subject, item) for item in case.d)
    if _m_dims(subject) != _m_dims(case):
        return False
    equal = _m_eq(subject, case)
    if _m_numel(equal) == 0:
        return True
    return _m_true(equal)


def _m_ans(value, old, show):
    """A statement whose value becomes ans: a call may give none, and ans keeps its value."""
    if value is None:
        return old
    if show:
        _m_show("ans", value)
    return value


def _m_getp(base, path):
    """The value at a path of an assignment (for its `end`), or [] where it does not exist yet."""
    value = base
    for kind, arg in path:
        if value is _M_UNDEF:
            return _m_empty()
        if kind == ".":
            if type(value) is not _MStruct or arg not in value.f:
                return _m_empty()
            value = value.f[arg]
        elif kind == "{}":
            try:
                value = _m_brace(value, None, *arg)
            except _MError:
                return _m_empty()
        else:
            if type(value) is _MStruct:
                continue
            try:
                value = _m_index(value, None, arg)
            except _MError:
                return _m_empty()
    return _m_empty() if value is _M_UNDEF else value


def _m_script_return():
    """return in a script: the script stops there."""
    _m_sys.stdout.flush()
    raise SystemExit(0)


def _m_push():
    _M_DEPTH[0] += 1
    if _M_DEPTH[0] > 253:
        _M_DEPTH[0] -= 1
        raise _MError("max_recursion_depth exceeded", "Octave:recursion-depth")


def _m_frame(fn):
    """A function of a program that recurses: Octave stops at the 254th call in progress."""
    if _m_sys.getrecursionlimit() < 20000:
        _m_sys.setrecursionlimit(20000)

    def counted(*args, nargout=1):
        _m_push()
        try:
            return fn(*args, nargout=nargout)
        finally:
            _M_DEPTH[0] -= 1

    counted.__name__ = fn.__name__
    counted.__wrapped__ = fn
    return counted


def _m_run_main(fn):
    """A function file run as a program: Octave runs its function without counting it as a call."""
    _M_DEPTH[0] -= 1
    try:
        return fn(nargout=0)
    finally:
        _M_DEPTH[0] += 1


def _m_leading(sub):
    """A subscript Octave keeps as a range from 1 (or a colon): it indexes a diagonal matrix into a diagonal matrix."""
    if sub is _M_COLON:
        return True
    if type(sub) is float:
        return sub == 1.0
    return type(sub) is _MArray and type(sub.d) is _MRangeList and sub.d[:1] == [1.0] and all(
        sub.d[k + 1] - sub.d[k] == 1.0 for k in range(len(sub.d) - 1))
