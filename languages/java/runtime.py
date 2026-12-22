"""Java methods reproducing Python semantics, emitted only in the classes that use them.

Each entry is (code, other helpers it calls). The messages are those of CPython 3.13, so that
an exception raised on both sides compares equal. Overloads are chosen by javac from the
static types: `7 // 2` and `7.0 // 2` call different methods, as Python distinguishes them.
"""

from __future__ import annotations

HELPERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "__pyIndex": ("""\
/** Index Python : négatif depuis la fin, exception hors des limites. */
private static int __pyIndex(long length, long index, String message) {
    long position = index < 0 ? index + length : index;
    if (position < 0 || position >= length) {
        throw new IndexOutOfBoundsException(message);
    }
    return (int) position;
}""", ()),
    "__pyItem": ("""\
/** Lecture Python values[index]. */
private static <T> T __pyItem(List<T> values, long index) {
    return values.get(__pyIndex(values.size(), index, "list index out of range"));
}

/** Lecture Python text[index] : par caractère (point de code), pas par unité UTF-16. */
private static String __pyItem(String text, long index) {
    int[] points = text.codePoints().toArray();
    return Character.toString(points[__pyIndex(points.length, index, "string index out of range")]);
}""", ("__pyIndex",)),
    "__pyStoreItem": ("""\
/** Écriture Python values[index] = value ; la valeur est évaluée en premier, comme en Python. */
private static <T> void __pyStoreItem(T value, List<T> values, long index) {
    values.set(__pyIndex(values.size(), index, "list assignment index out of range"), value);
}""", ("__pyIndex",)),
    "__pyLen": ("""\
/** len() d'une chaîne : nombre de caractères (points de code). */
private static long __pyLen(String text) {
    return text.codePointCount(0, text.length());
}

private static long __pyLen(java.util.Collection<?> values) {
    return values.size();
}""", ()),
    "__pyIter": ("""\
/** Parcours d'une chaîne caractère par caractère. */
private static Iterable<String> __pyIter(String text) {
    return text.codePoints().mapToObj(Character::toString).toList();
}

/** Parcours d'une liste par index, comme Python : les éléments ajoutés pendant la boucle sont parcourus. */
private static <T> Iterable<T> __pyIter(List<T> values) {
    return () -> new java.util.Iterator<T>() {
        private int next;

        @Override
        public boolean hasNext() {
            return next < values.size();
        }

        @Override
        public T next() {
            return values.get(next++);
        }
    };
}""", ()),
    "__pyDiv": ("""\
/** Division Python / : toujours décimale ; zéro lève une exception au lieu de donner l'infini. */
private static double __pyDiv(long value, long divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("division by zero");
    }
    return (double) value / divisor;
}

private static double __pyDiv(double value, double divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("float division by zero");
    }
    return value / divisor;
}""", ()),
    "__pyFloorDiv": ("""\
/** Division entière Python // : arrondie vers le bas, pas vers zéro. */
private static long __pyFloorDiv(long value, long divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("integer division or modulo by zero");
    }
    return Math.floorDiv(value, divisor);
}

/** // sur des décimaux : même calcul que CPython (float_floor_div). */
private static double __pyFloorDiv(double value, double divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("float floor division by zero");
    }
    double mod = value % divisor;
    double div = (value - mod) / divisor;
    if (mod != 0 && (divisor < 0) != (mod < 0)) {
        div -= 1.0;
    }
    if (div == 0) {
        return Math.copySign(0.0, value / divisor);
    }
    double floor = Math.floor(div);
    return div - floor > 0.5 ? floor + 1.0 : floor;
}""", ()),
    "__pyMod": ("""\
/** Modulo Python : le résultat a le signe du diviseur. */
private static long __pyMod(long value, long divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("integer modulo by zero");
    }
    return Math.floorMod(value, divisor);
}

/** % sur des décimaux : même calcul que CPython (float_rem). */
private static double __pyMod(double value, double divisor) {
    if (divisor == 0) {
        throw new ArithmeticException("float modulo by zero");
    }
    double mod = value % divisor;
    if (mod == 0) {
        return Math.copySign(0.0, divisor);
    }
    return (divisor < 0) != (mod < 0) ? mod + divisor : mod;
}""", ()),
    "__pyPow": ("""\
/** Puissance entière Python, pour un exposant entier positif connu. */
private static long __pyPow(long base, long exponent) {
    long result = 1;
    for (long i = 0; i < exponent; i++) {
        result *= base;
    }
    return result;
}""", ()),
    "__pyBool": ("""\
/** Véracité Python : 0, chaîne vide, liste vide et None sont faux. */
private static boolean __pyBool(Object value) {
    if (value == null) {
        return false;
    }
    if (value instanceof Boolean flag) {
        return flag;
    }
    if (value instanceof Double number) {
        return number != 0;
    }
    if (value instanceof Number number) {
        return number.longValue() != 0;
    }
    if (value instanceof String text) {
        return !text.isEmpty();
    }
    if (value instanceof java.util.Collection<?> items) {
        return !items.isEmpty();
    }
    return true;
}""", ()),
    "__pyEq": ("""\
/** Égalité Python == : nombres par valeur (1 == 1.0), listes par contenu, chaînes par contenu. */
private static boolean __pyEq(Object left, Object right) {
    if (left instanceof Boolean flag && right instanceof Number) {
        left = flag ? 1L : 0L;
    }
    if (right instanceof Boolean flag && left instanceof Number) {
        right = flag ? 1L : 0L;
    }
    if (left instanceof Number a && right instanceof Number b) {
        if (a instanceof Double || b instanceof Double) {
            return a.doubleValue() == b.doubleValue();
        }
        return a.longValue() == b.longValue();
    }
    if (left instanceof List<?> a && right instanceof List<?> b) {
        if (a.size() != b.size()) {
            return false;
        }
        for (int i = 0; i < a.size(); i++) {
            if (!__pyEq(a.get(i), b.get(i))) {
                return false;
            }
        }
        return true;
    }
    return java.util.Objects.equals(left, right);
}""", ()),
    "__pyCompare": ("""\
/** Ordre Python des chaînes : par point de code, pas par unité UTF-16. */
private static int __pyCompare(String left, String right) {
    return java.util.Arrays.compare(left.codePoints().toArray(), right.codePoints().toArray());
}""", ()),
    "__pyRepr": ("""\
/** repr() Python : texte entre apostrophes, True/False, None, flottants et listes à la manière de Python. */
private static String __pyRepr(Object value) {
    if (value == null) {
        return "None";
    }
    if (value instanceof Boolean flag) {
        return flag ? "True" : "False";
    }
    if (value instanceof Double number) {
        return __pyFloatRepr(number);
    }
    if (value instanceof String text) {
        return __pyStringRepr(text);
    }
    if (value instanceof List<?> items) {
        StringBuilder out = new StringBuilder("[");
        for (int i = 0; i < items.size(); i++) {
            out.append(i > 0 ? ", " : "").append(__pyRepr(items.get(i)));
        }
        return out.append(']').toString();
    }
    return String.valueOf(value);
}

/** Texte d'un flottant comme repr() : chiffres les plus courts, notation scientifique hors de [1e-4, 1e16[. */
private static String __pyFloatRepr(double value) {
    if (Double.isNaN(value)) {
        return "nan";
    }
    if (Double.isInfinite(value)) {
        return value > 0 ? "inf" : "-inf";
    }
    if (value == 0) {
        return 1 / value < 0 ? "-0.0" : "0.0";
    }
    // Double.toString donne les chiffres les plus courts qui relisent le même nombre (Java 19 et plus).
    java.math.BigDecimal exact = new java.math.BigDecimal(Double.toString(Math.abs(value))).stripTrailingZeros();
    if (exact.precision() == 2) {
        // Java écrit au moins deux chiffres (4.9E-324) ; Python garde un seul chiffre s'il suffit (5e-324).
        java.math.BigDecimal one = exact.round(new java.math.MathContext(1, java.math.RoundingMode.HALF_EVEN));
        if (one.doubleValue() == Math.abs(value)) {
            exact = one.stripTrailingZeros();
        }
    }
    String digits = exact.unscaledValue().toString();
    int exponent = digits.length() - exact.scale() - 1;
    String sign = value < 0 ? "-" : "";
    if (-4 <= exponent && exponent < 16) {
        String plain = exact.toPlainString();
        return sign + (plain.contains(".") ? plain : plain + ".0");
    }
    String mantissa = digits.length() == 1 ? digits : digits.charAt(0) + "." + digits.substring(1);
    int size = Math.abs(exponent);
    return sign + mantissa + "e" + (exponent < 0 ? "-" : "+") + (size < 10 ? "0" : "") + size;
}

/** repr() d'une chaîne : guillemets et échappements de Python. */
private static String __pyStringRepr(String text) {
    char quote = text.indexOf('\\'') >= 0 && text.indexOf('"') < 0 ? '"' : '\\'';
    StringBuilder out = new StringBuilder().append(quote);
    text.codePoints().forEach(point -> {
        if (point == quote || point == '\\\\') {
            out.append('\\\\').appendCodePoint(point);
        } else if (point == '\\n') {
            out.append("\\\\n");
        } else if (point == '\\r') {
            out.append("\\\\r");
        } else if (point == '\\t') {
            out.append("\\\\t");
        } else if (__pyPrintable(point)) {
            out.appendCodePoint(point);
        } else if (point < 0x100) {
            out.append(String.format("\\\\x%02x", point));
        } else if (point < 0x10000) {
            out.append(String.format("\\\\u%04x", point));
        } else {
            out.append(String.format("\\\\U%08x", point));
        }
    });
    return out.append(quote).toString();
}

/** str.isprintable() de Python, d'après les catégories Unicode. */
private static boolean __pyPrintable(int point) {
    if (point == ' ') {
        return true;
    }
    return switch (Character.getType(point)) {
        case Character.CONTROL, Character.FORMAT, Character.SURROGATE, Character.PRIVATE_USE, Character.UNASSIGNED,
             Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR, Character.SPACE_SEPARATOR -> false;
        default -> true;
    };
}""", ()),
    "__pyStr": ("""\
/** str() Python. */
private static String __pyStr(Object value) {
    return value instanceof String text ? text : __pyRepr(value);
}""", ("__pyRepr",)),
    "__pyPrint": ("""\
/** print() Python : valeurs séparées par une espace, au format de str(). */
private static void __pyPrint(Object... values) {
    StringBuilder line = new StringBuilder();
    for (int i = 0; i < values.length; i++) {
        line.append(i > 0 ? " " : "").append(__pyStr(values[i]));
    }
    System.out.println(line);
}""", ("__pyStr",)),
    "__pyInt": ("""\
/** int() Python. */
private static long __pyInt(long value) {
    return value;
}

private static long __pyInt(boolean value) {
    return value ? 1 : 0;
}

/** int() d'un décimal : troncature ; l'infini et NaN lèvent les exceptions de Python. */
private static long __pyInt(double value) {
    if (Double.isNaN(value)) {
        throw new IllegalArgumentException("cannot convert float NaN to integer");
    }
    if (Double.isInfinite(value)) {
        throw new ArithmeticException("cannot convert float infinity to integer");
    }
    if (Math.abs(value) >= 0x1p63) {
        throw new ArithmeticException("int too large to convert to a Java long");
    }
    return (long) value;
}

/** int() d'un texte : mêmes formes acceptées que Python (espaces, signe, _ entre chiffres). */
private static long __pyInt(String text) {
    String digits = __pyDigits(text.strip(), false);
    if (digits == null) {
        throw new IllegalArgumentException("invalid literal for int() with base 10: " + __pyRepr(text));
    }
    try {
        return Long.parseLong(digits);
    } catch (NumberFormatException error) {
        throw new ArithmeticException("int too large to convert to a Java long");
    }
}

/** Chiffres ASCII d'un nombre Python (décimal ou non), ou null si le texte n'en est pas un. */
private static String __pyDigits(String text, boolean decimal) {
    StringBuilder out = new StringBuilder();
    int i = 0;
    if (text.startsWith("+") || text.startsWith("-")) {
        out.append(text.charAt(0));
        i = 1;
    }
    boolean digit = false;
    boolean any = false;
    boolean point = false;
    boolean exponent = false;
    while (i < text.length()) {
        int c = text.codePointAt(i);
        i += Character.charCount(c);
        if (Character.isDigit(c)) {
            out.append((char) ('0' + Character.digit(c, 10)));
            digit = true;
            any = true;
        } else if (c == '_' && digit && i < text.length() && Character.isDigit(text.codePointAt(i))) {
            digit = false;
        } else if (decimal && c == '.' && !point && !exponent) {
            out.append('.');
            point = true;
            digit = false;
        } else if (decimal && (c == 'e' || c == 'E') && any && !exponent) {
            out.append('e');
            exponent = true;
            any = false;
            digit = false;
            if (i < text.length() && (text.charAt(i) == '+' || text.charAt(i) == '-')) {
                out.append(text.charAt(i++));
            }
        } else {
            return null;
        }
    }
    return any ? out.toString() : null;
}""", ("__pyRepr",)),
    "__pyFloat": ("""\
/** float() Python. */
private static double __pyFloat(double value) {
    return value;
}

private static double __pyFloat(boolean value) {
    return value ? 1.0 : 0.0;
}

/** float() d'un texte : mêmes formes acceptées que Python, dont inf, infinity et nan. */
private static double __pyFloat(String text) {
    String body = text.strip();
    String word = body.toLowerCase(java.util.Locale.ROOT).replaceFirst("^[+-]", "");
    if (word.equals("inf") || word.equals("infinity") || word.equals("nan")) {
        double special = word.equals("nan") ? Double.NaN : Double.POSITIVE_INFINITY;
        return body.startsWith("-") ? -special : special;
    }
    String digits = __pyDigits(body, true);
    if (digits == null) {
        throw new IllegalArgumentException("could not convert string to float: " + __pyRepr(text));
    }
    return Double.parseDouble(digits);
}""", ("__pyInt", "__pyRepr")),
    "__pyRound": ("""\
/** round() Python à un argument : entier le plus proche, les demis vers le pair. */
private static long __pyRound(long value) {
    return value;
}

private static long __pyRound(double value) {
    return __pyInt(Math.rint(value));
}""", ("__pyInt",)),
    "__pySqrt": ("""\
/** math.sqrt : un nombre négatif lève une exception, comme en Python. */
private static double __pySqrt(double value) {
    if (value < 0) {
        throw new IllegalArgumentException("math domain error");
    }
    return Math.sqrt(value);
}""", ()),
    "__pyFloor": ("""\
/** math.floor : rend un entier, comme en Python. */
private static long __pyFloor(long value) {
    return value;
}

private static long __pyFloor(double value) {
    return __pyInt(Math.floor(value));
}""", ("__pyInt",)),
    "__pyCeil": ("""\
/** math.ceil : rend un entier, comme en Python. */
private static long __pyCeil(long value) {
    return value;
}

private static long __pyCeil(double value) {
    return __pyInt(Math.ceil(value));
}""", ("__pyInt",)),
}


def closure(names: set[str]) -> list[str]:
    """Helpers needed by `names`, in the order of HELPERS."""
    needed, pending = set(), list(names)
    while pending:
        name = pending.pop()
        if name not in needed:
            needed.add(name)
            pending.extend(HELPERS[name][1])
    return [n for n in HELPERS if n in needed]
