package dotnet;

import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.PrintStream;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.regex.Pattern;

/**
 * Comportements de .NET (culture invariante) que les programmes Java traduits depuis C# reproduisent :
 * texte des nombres, formats standard, analyse des nombres, noms et messages des exceptions,
 * opérations de chaînes, de StringBuilder et de listes dont .NET définit autrement le résultat ou l'erreur.
 * Fichier produit par codetranslator ; il accompagne le code traduit.
 */
public final class DotNet {
    private DotNet() {
    }

    // -- exceptions de .NET sans équivalent Java ----------------------------------------------
    public static class FormatException extends RuntimeException {
        public FormatException() { super(); }
        public FormatException(String message) { super(message); }
    }

    public static class ArithmeticException extends RuntimeException {
        public ArithmeticException() { super(); }
        public ArithmeticException(String message) { super(message); }
    }

    public static class OverflowException extends ArithmeticException {
        public OverflowException() { super(); }
        public OverflowException(String message) { super(message); }
    }

    public static class ArgumentOutOfRangeException extends IllegalArgumentException {
        public ArgumentOutOfRangeException() { super(); }
        public ArgumentOutOfRangeException(String message) { super(message); }
    }

    public static class NotSupportedException extends RuntimeException {
        public NotSupportedException() { super(); }
        public NotSupportedException(String message) { super(message); }
    }

    private static final String OVERFLOW = "Arithmetic operation resulted in an overflow.";
    private static final String OUT_OF_ARRAY = "Index was outside the bounds of the array.";
    private static final String LIST_INDEX = "Index was out of range. Must be non-negative and less than the size of the collection.";
    private static final String LIST_INDEX_OR_SIZE = "Index was out of range. Must be non-negative and less than or equal to the size of the collection.";
    private static final Pattern JDK_INDEX = Pattern.compile(
        "Index -?\\d+ out of bounds for length -?\\d+|index -?\\d+, ?length -?\\d+|String index out of range: -?\\d+"
        + "|begin -?\\d+, end -?\\d+, length -?\\d+|offset -?\\d+, count -?\\d+, length -?\\d+");

    public static String withParam(String message, String param) {
        return message + " (Parameter '" + param + "')";
    }

    public static ArgumentOutOfRangeException argumentOutOfRange(String param) {
        return new ArgumentOutOfRangeException(withParam("Specified argument was out of the range of valid values.", param));
    }

    public static ArgumentOutOfRangeException argumentOutOfRange(String param, String message) {
        return new ArgumentOutOfRangeException(withParam(message, param));
    }

    private static ArgumentOutOfRangeException negative(String param, long value) {
        return new ArgumentOutOfRangeException(withParam(param + " ('" + value + "') must be a non-negative value.", param)
            + "\nActual value was " + value + ".");
    }

    private static boolean library(Class<?> c) {
        return c.getName().startsWith("java.") || c.getEnclosingClass() == DotNet.class;
    }

    /** Le nom .NET (Type.Name) d'une exception. */
    public static String netName(Throwable e) {
        Class<?> c = e.getClass();
        if (!library(c)) {
            return c.getSimpleName();
        }
        return libraryName(c);
    }

    private static String libraryName(Class<?> c) {
        if (c.getEnclosingClass() == DotNet.class) {
            return c.getSimpleName();
        }
        if (c == java.lang.ArithmeticException.class) return "DivideByZeroException";
        if (c == ArrayIndexOutOfBoundsException.class || c == StringIndexOutOfBoundsException.class
            || c == IndexOutOfBoundsException.class) return "IndexOutOfRangeException";
        if (c == NegativeArraySizeException.class) return "OverflowException";
        if (c == IllegalArgumentException.class || c == NumberFormatException.class) return "ArgumentException";
        if (c == IllegalStateException.class || c == java.util.ConcurrentModificationException.class) return "InvalidOperationException";
        if (c == UnsupportedOperationException.class) return "NotImplementedException";
        if (c == NullPointerException.class) return "NullReferenceException";
        if (c == StackOverflowError.class) return "StackOverflowException";
        if (c == OutOfMemoryError.class) return "OutOfMemoryException";
        if (c == ClassCastException.class) return "InvalidCastException";
        return "Exception";
    }

    /** Le nom complet .NET (Type.FullName) d'une exception. */
    public static String fullName(Throwable e) {
        Class<?> c = e.getClass();
        return library(c) ? "System." + libraryName(c) : c.getName();
    }

    /** Exception.Message : le message donné, ou celui que .NET donne par défaut. */
    public static String message(Throwable e) {
        String m = e.getMessage();
        if (e instanceof java.lang.ArithmeticException) {
            return m == null || m.equals("/ by zero") ? "Attempted to divide by zero." : m;
        }
        if (e instanceof ArrayIndexOutOfBoundsException || e instanceof StringIndexOutOfBoundsException) {
            return m == null || JDK_INDEX.matcher(m).matches() ? OUT_OF_ARRAY : m;
        }
        if (e instanceof NegativeArraySizeException) {
            return OVERFLOW;
        }
        if (e instanceof java.util.ConcurrentModificationException) {
            return "Collection was modified; enumeration operation may not execute.";
        }
        if (e instanceof StackOverflowError) {
            return "Operation caused a stack overflow.";
        }
        if (m != null) {
            return m;
        }
        Class<?> c = e.getClass();
        while (!library(c)) {
            c = c.getSuperclass();
        }
        switch (libraryName(c)) {
            case "ArgumentException": return "Value does not fall within the expected range.";
            case "ArgumentOutOfRangeException": return "Specified argument was out of the range of valid values.";
            case "InvalidOperationException": return "Operation is not valid due to the current state of the object.";
            case "NotImplementedException": return "The method or operation is not implemented.";
            case "NotSupportedException": return "Specified method is not supported.";
            case "FormatException": return "One of the identified items was in an invalid format.";
            case "OverflowException": return OVERFLOW;
            case "ArithmeticException": return "Overflow or underflow in the arithmetic operation.";
            case "IndexOutOfRangeException": return OUT_OF_ARRAY;
            case "DivideByZeroException": return "Attempted to divide by zero.";
            default: return "Exception of type '" + (library(e.getClass()) ? "System.Exception" : e.getClass().getName()) + "' was thrown.";
        }
    }

    // -- programme ------------------------------------------------------------------------------
    /** La sortie de .NET : UTF-8, tamponnée ; l'erreur standard est écrite à mesure. */
    public static void init() {
        System.setOut(new PrintStream(new FileOutputStream(FileDescriptor.out), false, StandardCharsets.UTF_8));
        System.setErr(new PrintStream(new FileOutputStream(FileDescriptor.err), true, StandardCharsets.UTF_8));
    }

    /**
     * Exécute Main comme .NET : sortie UTF-8, pile de 256 Mio (celle de .NET est de 8 Mio, mais un cadre Java est plus
     * grand), exception non interceptée signalée comme .NET le fait.
     */
    public static void run(Runnable main) {
        init();
        Thread thread = new Thread(null, () -> {
            try {
                main.run();
                flush();
            } catch (Throwable e) {
                unhandled(e);
            }
        }, "main", 1L << 28);
        thread.start();
        try {
            thread.join();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    public static void flush() {
        System.out.flush();
        System.err.flush();
    }

    /** Environment.Exit. */
    public static void exit(int code) {
        flush();
        System.exit(code);
    }

    /** Une exception non interceptée : le message de .NET, puis l'arrêt du processus (SIGABRT, code 134). */
    public static void unhandled(Throwable e) {
        System.out.flush();
        System.err.println("Unhandled exception. " + fullName(e) + ": " + message(e));
        flush();
        Runtime.getRuntime().halt(134);
    }

    // -- texte des valeurs ------------------------------------------------------------------------
    public static String str(boolean b) {
        return b ? "True" : "False";
    }

    public static String str(double d) {
        if (Double.isNaN(d)) return "NaN";
        if (Double.isInfinite(d)) return d > 0 ? "Infinity" : "-Infinity";
        if (d == 0) return (Double.doubleToRawLongBits(d) < 0) ? "-0" : "0";
        String[] digits = shortest(Double.toString(Math.abs(d)));
        String best = digits[0];
        int exponent = Integer.parseInt(digits[1]);
        if (best.length() == 2) {  // Java écrit au moins deux chiffres significatifs ; .NET le moins possible
            String one = oneDigit(best, exponent, Math.abs(d), false);
            if (one != null) {
                exponent = Integer.parseInt(one.substring(1));
                best = one.substring(0, 1);
            }
        }
        return (d < 0 ? "-" : "") + layout(best, exponent, 17);
    }

    public static String str(float f) {
        if (Float.isNaN(f)) return "NaN";
        if (Float.isInfinite(f)) return f > 0 ? "Infinity" : "-Infinity";
        if (f == 0) return (Float.floatToRawIntBits(f) < 0) ? "-0" : "0";
        String[] digits = shortest(Float.toString(Math.abs(f)));
        String best = digits[0];
        int exponent = Integer.parseInt(digits[1]);
        if (best.length() == 2) {
            String one = oneDigit(best, exponent, Math.abs(f), true);
            if (one != null) {
                exponent = Integer.parseInt(one.substring(1));
                best = one.substring(0, 1);
            }
        }
        return (f < 0 ? "-" : "") + layout(best, exponent, 9);
    }

    public static String str(int i) { return Integer.toString(i); }
    public static String str(long i) { return Long.toString(i); }
    public static String str(char c) { return String.valueOf(c); }
    public static String str(String s) { return s; }

    /** Le texte .NET d'une valeur quelconque (éléments de liste, arguments d'un format). */
    public static String str(Object o) {
        if (o instanceof Double) return str(((Double) o).doubleValue());
        if (o instanceof Float) return str(((Float) o).floatValue());
        if (o instanceof Boolean) return str(((Boolean) o).booleanValue());
        return String.valueOf(o);
    }

    /** Chiffres significatifs (sans zéros de tête ni de fin) et exposant e (valeur = d.ddd × 10^e) d'un texte Java. */
    private static String[] shortest(String text) {
        int e = 0;
        int cut = text.indexOf('E');
        if (cut >= 0) {
            e = Integer.parseInt(text.substring(cut + 1));
            text = text.substring(0, cut);
        }
        int dot = text.indexOf('.');
        String intPart = dot < 0 ? text : text.substring(0, dot);
        String frac = dot < 0 ? "" : text.substring(dot + 1);
        String all = intPart + frac;
        int point = intPart.length() + e;  // position du point décimal dans `all`
        int start = 0;
        while (start < all.length() - 1 && all.charAt(start) == '0') {
            start++;
        }
        String digits = all.substring(start);
        point -= start;
        int end = digits.length();
        while (end > 1 && digits.charAt(end - 1) == '0') {
            end--;
        }
        digits = digits.substring(0, end);
        return new String[] {digits, Integer.toString(point - 1)};
    }

    /** Un seul chiffre qui relit la même valeur (le plus proche), ou null. */
    private static String oneDigit(String two, int exponent, double value, boolean single) {
        int first = two.charAt(0) - '0';
        String best = null;
        BigDecimal exact = new BigDecimal(value);
        BigDecimal bestDistance = null;
        for (int candidate = first; candidate <= first + 1; candidate++) {
            int digit = candidate;
            int e = exponent;
            if (digit == 10) {
                digit = 1;
                e += 1;
            }
            if (digit == 0) continue;
            String text = digit + "E" + e;
            boolean same = single ? Float.parseFloat(text) == (float) value : Double.parseDouble(text) == value;
            if (!same) continue;
            BigDecimal distance = new BigDecimal(text).subtract(exact).abs();
            if (bestDistance == null || distance.compareTo(bestDistance) < 0) {
                bestDistance = distance;
                best = digit + "" + e;
            }
        }
        return best;
    }

    /** d.ddd × 10^e écrit comme .NET : en notation scientifique quand e < -4 ou e >= précision (17 ou 9). */
    private static String layout(String digits, int e, int precision) {
        if (e >= precision || e < -4) {
            StringBuilder sb = new StringBuilder();
            sb.append(digits.charAt(0));
            if (digits.length() > 1) {
                sb.append('.').append(digits, 1, digits.length());
            }
            sb.append('E').append(e < 0 ? '-' : '+');
            int abs = Math.abs(e);
            if (abs < 10) sb.append('0');
            sb.append(abs);
            return sb.toString();
        }
        if (e < 0) {
            StringBuilder sb = new StringBuilder("0.");
            for (int i = -1; i > e; i--) sb.append('0');
            return sb.append(digits).toString();
        }
        if (digits.length() <= e + 1) {
            StringBuilder sb = new StringBuilder(digits);
            for (int i = digits.length(); i <= e; i++) sb.append('0');
            return sb.toString();
        }
        return digits.substring(0, e + 1) + "." + digits.substring(e + 1);
    }

    // -- formats standard (F, N, E, D, X, P) ------------------------------------------------------
    public static String format(double d, String spec) {
        char kind = spec.charAt(0);
        int digits = spec.length() > 1 ? Integer.parseInt(spec.substring(1)) : -1;
        if (Double.isNaN(d)) return "NaN";
        if (Double.isInfinite(d)) return d > 0 ? "Infinity" : "-Infinity";
        boolean negative = Double.doubleToRawLongBits(d) < 0;
        return fixed(new BigDecimal(d).abs(), negative, kind, digits);
    }

    public static String format(float f, String spec) {
        if (Float.isNaN(f) || Float.isInfinite(f)) return format((double) f, spec);
        char kind = spec.charAt(0);
        int digits = spec.length() > 1 ? Integer.parseInt(spec.substring(1)) : -1;
        return fixed(new BigDecimal(f).abs(), Float.floatToRawIntBits(f) < 0, kind, digits);
    }

    public static String format(long value, String spec) {
        return integral(value, 64, spec);
    }

    public static String format(int value, String spec) {
        return integral(value, 32, spec);
    }

    public static String format(short value, String spec) {
        return integral(value, 16, spec);
    }

    public static String format(byte value, String spec) {
        return integral(value, 8, spec);
    }

    private static String integral(long value, int bits, String spec) {
        char kind = spec.charAt(0);
        int digits = spec.length() > 1 ? Integer.parseInt(spec.substring(1)) : -1;
        switch (Character.toUpperCase(kind)) {
            case 'D': {
                String text = Long.toString(value).replace("-", "");
                if (value == Long.MIN_VALUE) text = "9223372036854775808";
                StringBuilder sb = new StringBuilder();
                for (int i = text.length(); i < digits; i++) sb.append('0');
                return (value < 0 ? "-" : "") + sb + text;
            }
            case 'X': {
                long masked = bits == 64 ? value : value & ((1L << bits) - 1);
                String text = Long.toHexString(masked);
                if (kind == 'X') text = text.toUpperCase();
                StringBuilder sb = new StringBuilder();
                for (int i = text.length(); i < digits; i++) sb.append('0');
                return sb + text;
            }
            default:
                return fixed(new BigDecimal(value).abs(), value < 0, kind, digits);
        }
    }

    private static String fixed(BigDecimal abs, boolean negative, char kind, int digits) {
        String body;
        switch (Character.toUpperCase(kind)) {
            case 'F':
                body = abs.setScale(digits < 0 ? 2 : digits, RoundingMode.HALF_EVEN).toPlainString();
                break;
            case 'N':
                body = group(abs.setScale(digits < 0 ? 2 : digits, RoundingMode.HALF_EVEN).toPlainString());
                break;
            case 'P':
                body = group(abs.movePointRight(2).setScale(digits < 0 ? 2 : digits, RoundingMode.HALF_EVEN).toPlainString()) + " %";
                break;
            case 'E':
                body = scientific(abs, digits < 0 ? 6 : digits, kind == 'e');
                break;
            default:
                throw new FormatException("Format specifier was invalid.");
        }
        return negative ? "-" + body : body;
    }

    private static String group(String plain) {
        int dot = plain.indexOf('.');
        String intPart = dot < 0 ? plain : plain.substring(0, dot);
        String rest = dot < 0 ? "" : plain.substring(dot);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < intPart.length(); i++) {
            if (i > 0 && (intPart.length() - i) % 3 == 0) sb.append(',');
            sb.append(intPart.charAt(i));
        }
        return sb + rest;
    }

    private static String scientific(BigDecimal abs, int digits, boolean lower) {
        int exponent = 0;
        BigDecimal mantissa = abs;
        if (abs.signum() != 0) {
            exponent = abs.precision() - abs.scale() - 1;
            mantissa = abs.movePointLeft(exponent);
            mantissa = mantissa.setScale(digits, RoundingMode.HALF_EVEN);
            if (mantissa.compareTo(BigDecimal.TEN) >= 0) {
                exponent += 1;
                mantissa = abs.movePointLeft(exponent).setScale(digits, RoundingMode.HALF_EVEN);
            }
        } else {
            mantissa = mantissa.setScale(digits, RoundingMode.HALF_EVEN);
        }
        StringBuilder sb = new StringBuilder(mantissa.toPlainString());
        sb.append(lower ? 'e' : 'E').append(exponent < 0 ? '-' : '+');
        String e = Integer.toString(Math.abs(exponent));
        for (int i = e.length(); i < 3; i++) sb.append('0');
        return sb.append(e).toString();
    }

    /** {valeur,largeur} : aligné à droite (largeur positive) ou à gauche (négative). */
    public static String align(String text, int width) {
        int size = Math.abs(width);
        if (text.length() >= size) return text;
        String pad = " ".repeat(size - text.length());
        return width > 0 ? pad + text : text + pad;
    }

    // -- analyse des nombres --------------------------------------------------------------------
    private static boolean white(char c) {
        return c == ' ' || (c >= '\t' && c <= '\r');
    }

    private static String trimNumber(String s) {
        int start = 0;
        int end = s.length();
        while (end > 0 && s.charAt(end - 1) == '\0') end--;
        while (start < end && white(s.charAt(start))) start++;
        while (end > start && white(s.charAt(end - 1))) end--;
        return s.substring(start, end);
    }

    private static FormatException badFormat(String s) {
        return new FormatException("The input string '" + s + "' was not in a correct format.");
    }

    private static long parseIntegral(String s, long min, long max, String type) {
        String t = trimNumber(s);
        int i = 0;
        boolean negative = false;
        if (i < t.length() && (t.charAt(i) == '+' || t.charAt(i) == '-')) {
            negative = t.charAt(i) == '-';
            i++;
        }
        if (i >= t.length()) throw badFormat(s);
        for (int j = i; j < t.length(); j++) {
            char c = t.charAt(j);
            if (c < '0' || c > '9') throw badFormat(s);
        }
        BigInteger value = new BigInteger(t.substring(i));
        if (negative) value = value.negate();
        if (value.compareTo(BigInteger.valueOf(min)) < 0 || value.compareTo(BigInteger.valueOf(max)) > 0) {
            throw new OverflowException("Value was either too large or too small for an " + type + ".");
        }
        return value.longValue();
    }

    public static int parseInt(String s) {
        return (int) parseIntegral(s, Integer.MIN_VALUE, Integer.MAX_VALUE, "Int32");
    }

    public static long parseLong(String s) {
        return parseIntegral(s, Long.MIN_VALUE, Long.MAX_VALUE, "Int64");
    }

    private static final Pattern FLOAT = Pattern.compile("[+-]?(\\d[\\d,]*)?(\\.\\d*)?([eE][+-]?\\d+)?");

    public static double parseDouble(String s) {
        String t = trimNumber(s);
        String body = t;
        boolean negative = false;
        if (!body.isEmpty() && (body.charAt(0) == '+' || body.charAt(0) == '-')) {
            negative = body.charAt(0) == '-';
            body = body.substring(1);
        }
        if (body.equalsIgnoreCase("Infinity")) return negative ? Double.NEGATIVE_INFINITY : Double.POSITIVE_INFINITY;
        if (body.equalsIgnoreCase("NaN")) return Double.NaN;
        if (!FLOAT.matcher(t).matches()) throw badFormat(s);
        String mantissa = body;
        int exp = Math.max(mantissa.indexOf('e'), mantissa.indexOf('E'));
        if (exp >= 0) mantissa = mantissa.substring(0, exp);
        boolean digit = false;
        for (int i = 0; i < mantissa.length(); i++) {
            if (Character.isDigit(mantissa.charAt(i))) digit = true;
        }
        if (!digit) throw badFormat(s);
        double value = Double.parseDouble(body.replace(",", ""));
        return negative ? -value : value;
    }

    public static boolean parseBool(String s) {
        String t = s.strip();
        while (t.endsWith("\0")) t = t.substring(0, t.length() - 1).strip();
        if (t.equalsIgnoreCase("True")) return true;
        if (t.equalsIgnoreCase("False")) return false;
        throw new FormatException("String '" + s + "' was not recognized as a valid Boolean.");
    }

    /** Convert.ToInt32(double) : arrondi au pair, OverflowException hors de l'intervalle. */
    public static int toInt32(double value) {
        if (value >= 0) {
            if (value < 2147483647.5) {
                int result = (int) value;
                double dif = value - result;
                if (dif > 0.5 || dif == 0.5 && (result & 1) != 0) result++;
                return result;
            }
        } else if (value >= -2147483648.5) {
            int result = (int) value;
            double dif = value - result;
            if (dif < -0.5 || dif == -0.5 && (result & 1) != 0) result--;
            return result;
        }
        throw new OverflowException("Value was either too large or too small for an Int32.");
    }

    public static int toInt32(long value) {
        if (value < Integer.MIN_VALUE || value > Integer.MAX_VALUE) {
            throw new OverflowException("Value was either too large or too small for an Int32.");
        }
        return (int) value;
    }

    public static long toInt64(double value) {
        if (value >= 0) {
            if (value < 9223372036854775807.5) {
                long result = (long) value;
                double dif = value - result;
                if (dif > 0.5 || dif == 0.5 && (result & 1) != 0) result++;
                return result;
            }
        } else if (value >= -9223372036854775808.5) {
            long result = (long) value;
            double dif = value - result;
            if (dif < -0.5 || dif == -0.5 && (result & 1) != 0) result--;
            return result;
        }
        throw new OverflowException("Value was either too large or too small for an Int64.");
    }

    // -- arithmétique ------------------------------------------------------------------------------
    public static int div(int a, int b) {
        if (b == -1 && a == Integer.MIN_VALUE) throw new OverflowException(OVERFLOW);
        return a / b;
    }

    public static long div(long a, long b) {
        if (b == -1 && a == Long.MIN_VALUE) throw new OverflowException(OVERFLOW);
        return a / b;
    }

    public static int rem(int a, int b) {
        if (b == -1 && a == Integer.MIN_VALUE) throw new OverflowException(OVERFLOW);
        return a % b;
    }

    public static long rem(long a, long b) {
        if (b == -1 && a == Long.MIN_VALUE) throw new OverflowException(OVERFLOW);
        return a % b;
    }

    public static int abs(int a) {
        if (a == Integer.MIN_VALUE) throw new OverflowException("Negating the minimum value of a twos complement number is invalid.");
        return Math.abs(a);
    }

    public static long abs(long a) {
        if (a == Long.MIN_VALUE) throw new OverflowException("Negating the minimum value of a twos complement number is invalid.");
        return Math.abs(a);
    }

    public static int sign(int a) { return Integer.signum(a); }
    public static int sign(long a) { return Long.signum(a); }

    public static int sign(double a) {
        if (Double.isNaN(a)) throw new ArithmeticException("Function does not accept floating point Not-a-Number values.");
        return a > 0 ? 1 : a < 0 ? -1 : 0;
    }

    public static double truncate(double x) {
        return x < 0 ? Math.ceil(x) : Math.floor(x);
    }

    /** Math.Log(a, base), avec les cas particuliers de .NET. */
    public static double log(double a, double newBase) {
        if (Double.isNaN(a)) return a;
        if (Double.isNaN(newBase)) return newBase;
        if (newBase == 1) return Double.NaN;
        if (a != 1 && (newBase == 0 || newBase == Double.POSITIVE_INFINITY)) return Double.NaN;
        return Math.log(a) / Math.log(newBase);
    }

    private static final double[] POWERS = {1e0, 1e1, 1e2, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8, 1e9, 1e10, 1e11, 1e12, 1e13, 1e14, 1e15};

    /** Math.Round(value, digits, mode) comme .NET le calcule. */
    public static double round(double value, int digits, String mode) {
        if (digits < 0 || digits > 15) {
            throw argumentOutOfRange("digits", "Rounding digits must be between 0 and 15, inclusive.");
        }
        if (Math.abs(value) < 1e16) {
            double power = POWERS[digits];
            value *= power;
            switch (mode) {
                case "away": value = truncate(value + Math.copySign(Math.nextDown(0.5), value)); break;
                case "zero": value = truncate(value); break;
                case "floor": value = Math.floor(value); break;
                case "ceiling": value = Math.ceil(value); break;
                default: value = Math.rint(value); break;
            }
            value /= power;
        }
        return value;
    }

    /** double.CompareTo : NaN avant tout nombre, -0 égal à 0. */
    public static int compare(double a, double b) {
        if (a < b) return -1;
        if (a > b) return 1;
        if (a == b) return 0;
        if (Double.isNaN(a)) return Double.isNaN(b) ? 0 : -1;
        return 1;
    }

    /** double.Equals : NaN égal à NaN, -0 égal à 0. */
    public static boolean equals(double a, double b) {
        return a == b || Double.isNaN(a) && Double.isNaN(b);
    }

    private static boolean same(Object a, Object b) {
        if (a instanceof Double && b instanceof Double) return equals((Double) a, (Double) b);
        if (a instanceof Float && b instanceof Float) return equals((Float) a, (Float) b);
        return a.equals(b);
    }

    // -- caractères -----------------------------------------------------------------------------
    public static boolean isWhiteSpace(char c) {
        if (c == ' ' || (c >= '\t' && c <= '\r') || c == '\u0085' || c == '\u00a0') return true;
        int t = Character.getType(c);
        return t == Character.SPACE_SEPARATOR || t == Character.LINE_SEPARATOR || t == Character.PARAGRAPH_SEPARATOR;
    }

    public static boolean isDigit(char c) { return Character.getType(c) == Character.DECIMAL_DIGIT_NUMBER; }

    public static boolean isLetter(char c) {
        int t = Character.getType(c);
        return t == Character.UPPERCASE_LETTER || t == Character.LOWERCASE_LETTER || t == Character.TITLECASE_LETTER
            || t == Character.MODIFIER_LETTER || t == Character.OTHER_LETTER;
    }

    public static boolean isLetterOrDigit(char c) { return isLetter(c) || isDigit(c); }
    public static boolean isUpper(char c) { return Character.getType(c) == Character.UPPERCASE_LETTER; }
    public static boolean isLower(char c) { return Character.getType(c) == Character.LOWERCASE_LETTER; }

    public static boolean isNumber(char c) {
        int t = Character.getType(c);
        return t == Character.DECIMAL_DIGIT_NUMBER || t == Character.LETTER_NUMBER || t == Character.OTHER_NUMBER;
    }

    public static boolean isPunctuation(char c) {
        int t = Character.getType(c);
        return t == Character.CONNECTOR_PUNCTUATION || t == Character.DASH_PUNCTUATION || t == Character.START_PUNCTUATION
            || t == Character.END_PUNCTUATION || t == Character.INITIAL_QUOTE_PUNCTUATION
            || t == Character.FINAL_QUOTE_PUNCTUATION || t == Character.OTHER_PUNCTUATION;
    }

    public static boolean isSymbol(char c) {
        int t = Character.getType(c);
        return t == Character.MATH_SYMBOL || t == Character.CURRENCY_SYMBOL || t == Character.MODIFIER_SYMBOL
            || t == Character.OTHER_SYMBOL;
    }

    public static boolean isSeparator(char c) {
        int t = Character.getType(c);
        return t == Character.SPACE_SEPARATOR || t == Character.LINE_SEPARATOR || t == Character.PARAGRAPH_SEPARATOR;
    }

    public static boolean isControl(char c) { return Character.getType(c) == Character.CONTROL; }

    // -- chaînes ------------------------------------------------------------------------------------
    public static String substring(String s, int start) {
        if (start < 0) throw negative("startIndex", start);
        if (start > s.length()) throw argumentOutOfRange("startIndex", "startIndex cannot be larger than length of string.");
        return s.substring(start);
    }

    public static String substring(String s, int start, int length) {
        if (start < 0) throw negative("startIndex", start);
        if (length < 0) throw negative("length", length);
        if (start > s.length()) throw argumentOutOfRange("startIndex", "startIndex cannot be larger than length of string.");
        if (length > s.length() - start) throw argumentOutOfRange("length", "Index and length must refer to a location within the string.");
        return s.substring(start, start + length);
    }

    public static int indexOf(String s, String value, int start) {
        if (start < 0 || start > s.length()) throw argumentOutOfRange("startIndex", LIST_INDEX_OR_SIZE);
        return s.indexOf(value, start);
    }

    public static int indexOf(String s, char value, int start) {
        if (start < 0 || start > s.length()) throw argumentOutOfRange("startIndex", LIST_INDEX_OR_SIZE);
        return s.indexOf(value, start);
    }

    public static boolean startsWith(String s, char c) { return !s.isEmpty() && s.charAt(0) == c; }
    public static boolean endsWith(String s, char c) { return !s.isEmpty() && s.charAt(s.length() - 1) == c; }

    public static String toUpper(String s) {
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); ) {
            int cp = s.codePointAt(i);
            sb.appendCodePoint(Character.toUpperCase(cp));
            i += Character.charCount(cp);
        }
        return sb.toString();
    }

    public static String toLower(String s) {
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); ) {
            int cp = s.codePointAt(i);
            sb.appendCodePoint(Character.toLowerCase(cp));
            i += Character.charCount(cp);
        }
        return sb.toString();
    }

    private static boolean trimmed(char c, char[] chars) {
        if (chars.length == 0) return isWhiteSpace(c);
        for (char x : chars) {
            if (x == c) return true;
        }
        return false;
    }

    public static String trim(String s, char... chars) {
        return trimEnd(trimStart(s, chars), chars);
    }

    public static String trimStart(String s, char... chars) {
        int i = 0;
        while (i < s.length() && trimmed(s.charAt(i), chars)) i++;
        return s.substring(i);
    }

    public static String trimEnd(String s, char... chars) {
        int i = s.length();
        while (i > 0 && trimmed(s.charAt(i - 1), chars)) i--;
        return s.substring(0, i);
    }

    public static boolean isNullOrWhiteSpace(String s) {
        for (int i = 0; i < s.length(); i++) {
            if (!isWhiteSpace(s.charAt(i))) return false;
        }
        return true;
    }

    public static String padLeft(String s, int width, char c) {
        if (width < 0) throw negative("totalWidth", width);
        return s.length() >= width ? s : String.valueOf(c).repeat(width - s.length()) + s;
    }

    public static String padRight(String s, int width, char c) {
        if (width < 0) throw negative("totalWidth", width);
        return s.length() >= width ? s : s + String.valueOf(c).repeat(width - s.length());
    }

    public static String repeat(char c, int count) {
        if (count < 0) throw negative("count", count);
        return String.valueOf(c).repeat(count);
    }

    public static String insert(String s, int index, String value) {
        if (index < 0 || index > s.length()) {
            throw new ArgumentOutOfRangeException(withParam("startIndex ('" + index + "') must be "
                + (index < 0 ? "a non-negative value." : "less than or equal to '" + s.length() + "'."), "startIndex")
                + "\nActual value was " + index + ".");
        }
        return s.substring(0, index) + value + s.substring(index);
    }

    public static String remove(String s, int start) {
        if (start < 0) throw negative("startIndex", start);
        if (start > s.length()) throw argumentOutOfRange("startIndex", "startIndex cannot be larger than length of string.");
        return s.substring(0, start);
    }

    public static String remove(String s, int start, int count) {
        if (start < 0) throw negative("startIndex", start);
        if (count < 0) throw negative("count", count);
        if (count > s.length() - start) throw argumentOutOfRange("count", "Index and count must refer to a location within the string.");
        return s.substring(0, start) + s.substring(start + count);
    }

    public static String replace(String s, String oldValue, String newValue) {
        if (oldValue.isEmpty()) throw new IllegalArgumentException(withParam("The value cannot be an empty string.", "oldValue"));
        return s.replace(oldValue, newValue);
    }

    public static String[] split(String s, char... separators) {
        List<String> parts = new ArrayList<>();
        int start = 0;
        for (int i = 0; i < s.length(); i++) {
            if (trimmed(s.charAt(i), separators)) {
                parts.add(s.substring(start, i));
                start = i + 1;
            }
        }
        parts.add(s.substring(start));
        return parts.toArray(new String[0]);
    }

    public static String[] split(String s, String separator) {
        if (separator.isEmpty()) return new String[] {s};
        List<String> parts = new ArrayList<>();
        int start = 0;
        int at;
        while ((at = s.indexOf(separator, start)) >= 0) {
            parts.add(s.substring(start, at));
            start = at + separator.length();
        }
        parts.add(s.substring(start));
        return parts.toArray(new String[0]);
    }

    public static String join(String sep, List<?> items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) sb.append(sep);
            sb.append(str(items.get(i)));
        }
        return sb.toString();
    }

    public static String join(String sep, Object[] items) { return join(sep, Arrays.asList(items)); }

    public static String join(String sep, int[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(items[i]);
        return sb.toString();
    }

    public static String join(String sep, long[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(items[i]);
        return sb.toString();
    }

    public static String join(String sep, short[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(items[i]);
        return sb.toString();
    }

    public static String join(String sep, byte[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(items[i]);
        return sb.toString();
    }

    public static String join(String sep, char[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(items[i]);
        return sb.toString();
    }

    public static String join(String sep, double[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(str(items[i]));
        return sb.toString();
    }

    public static String join(String sep, float[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(str(items[i]));
        return sb.toString();
    }

    public static String join(String sep, boolean[] items) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.length; i++) sb.append(i > 0 ? sep : "").append(str(items[i]));
        return sb.toString();
    }

    public static String joinItems(String sep, Object... items) { return join(sep, Arrays.asList(items)); }

    // -- StringBuilder ------------------------------------------------------------------------------
    public static StringBuilder appendLine(StringBuilder sb) { return sb.append('\n'); }
    public static StringBuilder appendLine(StringBuilder sb, String s) { return sb.append(s).append('\n'); }

    public static StringBuilder insert(StringBuilder sb, int index, String value) {
        if (index < 0 || index > sb.length()) throw argumentOutOfRange("index", LIST_INDEX_OR_SIZE);
        return sb.insert(index, value);
    }

    public static StringBuilder remove(StringBuilder sb, int start, int length) {
        if (start < 0) throw argumentOutOfRange("startIndex", "StartIndex cannot be less than zero.");
        if (length < 0) throw argumentOutOfRange("length", "Length cannot be less than zero.");
        if (length > sb.length() - start) throw argumentOutOfRange("length", LIST_INDEX_OR_SIZE);
        return sb.delete(start, start + length);
    }

    public static StringBuilder replace(StringBuilder sb, String oldValue, String newValue) {
        if (oldValue.isEmpty()) throw new IllegalArgumentException(withParam("The value cannot be an empty string.", "oldValue"));
        String text = sb.toString().replace(oldValue, newValue);
        sb.setLength(0);
        return sb.append(text);
    }

    public static StringBuilder replace(StringBuilder sb, char oldChar, char newChar) {
        for (int i = 0; i < sb.length(); i++) {
            if (sb.charAt(i) == oldChar) sb.setCharAt(i, newChar);
        }
        return sb;
    }

    public static StringBuilder clear(StringBuilder sb) {
        sb.setLength(0);
        return sb;
    }

    public static void setLength(StringBuilder sb, int length) {
        if (length < 0) throw negative("value", length);
        sb.setLength(length);
    }

    public static void setChar(StringBuilder sb, int index, char c) {
        if (index < 0 || index >= sb.length()) throw argumentOutOfRange("index", LIST_INDEX);
        sb.setCharAt(index, c);
    }

    // -- listes et tableaux ---------------------------------------------------------------------------
    public static <T> T get(List<T> list, int index) {
        if (index < 0 || index >= list.size()) throw argumentOutOfRange("index", LIST_INDEX);
        return list.get(index);
    }

    public static <T> void set(List<T> list, int index, T value) {
        if (index < 0 || index >= list.size()) throw argumentOutOfRange("index", LIST_INDEX);
        list.set(index, value);
    }

    public static <T> void insert(List<T> list, int index, T value) {
        if (index < 0 || index > list.size()) throw argumentOutOfRange("index", "Index must be within the bounds of the List.");
        list.add(index, value);
    }

    public static <T> void removeAt(List<T> list, int index) {
        if (index < 0 || index >= list.size()) throw argumentOutOfRange("index", LIST_INDEX);
        list.remove(index);
    }

    public static <T> int indexOf(List<T> list, T value) {
        for (int i = 0; i < list.size(); i++) {
            if (same(list.get(i), value)) return i;
        }
        return -1;
    }

    public static <T> int lastIndexOf(List<T> list, T value) {
        for (int i = list.size() - 1; i >= 0; i--) {
            if (same(list.get(i), value)) return i;
        }
        return -1;
    }

    public static <T> boolean contains(List<T> list, T value) { return indexOf(list, value) >= 0; }

    public static <T> boolean remove(List<T> list, T value) {
        int i = indexOf(list, value);
        if (i < 0) return false;
        list.remove(i);
        return true;
    }

    private static final java.util.Comparator<Object> ORDER = (a, b) -> {
        if (a instanceof Double) return compare((Double) a, (Double) b);
        if (a instanceof Float) return compare((Float) a, (Float) b);
        @SuppressWarnings("unchecked")
        Comparable<Object> c = (Comparable<Object>) a;
        return c.compareTo(b);
    };

    /** List.Sort de nombres, de caractères ou de booléens (NaN en tête, comme .NET). */
    public static <T> void sort(List<T> list) {
        list.sort(ORDER);
    }

    public static void sort(int[] a) { Arrays.sort(a); }
    public static void sort(long[] a) { Arrays.sort(a); }
    public static void sort(short[] a) { Arrays.sort(a); }
    public static void sort(byte[] a) { Arrays.sort(a); }
    public static void sort(char[] a) { Arrays.sort(a); }

    public static void sort(double[] a) {
        Double[] boxed = new Double[a.length];
        for (int i = 0; i < a.length; i++) boxed[i] = a[i];
        Arrays.sort(boxed, ORDER);
        for (int i = 0; i < a.length; i++) a[i] = boxed[i];
    }

    public static void sort(float[] a) {
        Float[] boxed = new Float[a.length];
        for (int i = 0; i < a.length; i++) boxed[i] = a[i];
        Arrays.sort(boxed, ORDER);
        for (int i = 0; i < a.length; i++) a[i] = boxed[i];
    }

    public static void sort(boolean[] a) {
        int falses = 0;
        for (boolean b : a) if (!b) falses++;
        for (int i = 0; i < a.length; i++) a[i] = i >= falses;
    }

    public static void reverse(int[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { int t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(long[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { long t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(short[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { short t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(byte[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { byte t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(char[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { char t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(double[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { double t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(float[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { float t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static void reverse(boolean[] a) { for (int i = 0, j = a.length - 1; i < j; i++, j--) { boolean t = a[i]; a[i] = a[j]; a[j] = t; } }
    public static <T> void reverse(T[] a) { Collections.reverse(Arrays.asList(a)); }

    public static int indexOf(int[] a, int v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(long[] a, long v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(short[] a, short v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(byte[] a, byte v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(char[] a, char v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(boolean[] a, boolean v) { for (int i = 0; i < a.length; i++) if (a[i] == v) return i; return -1; }
    public static int indexOf(double[] a, double v) { for (int i = 0; i < a.length; i++) if (equals(a[i], v)) return i; return -1; }
    public static int indexOf(float[] a, float v) { for (int i = 0; i < a.length; i++) if (equals(a[i], v)) return i; return -1; }
    public static int indexOf(String[] a, String v) { for (int i = 0; i < a.length; i++) if (a[i].equals(v)) return i; return -1; }

    public static List<Integer> toList(int[] a) { List<Integer> l = new ArrayList<>(a.length); for (int x : a) l.add(x); return l; }
    public static List<Long> toList(long[] a) { List<Long> l = new ArrayList<>(a.length); for (long x : a) l.add(x); return l; }
    public static List<Short> toList(short[] a) { List<Short> l = new ArrayList<>(a.length); for (short x : a) l.add(x); return l; }
    public static List<Double> toList(double[] a) { List<Double> l = new ArrayList<>(a.length); for (double x : a) l.add(x); return l; }
    public static List<Float> toList(float[] a) { List<Float> l = new ArrayList<>(a.length); for (float x : a) l.add(x); return l; }
    public static List<Character> toList(char[] a) { List<Character> l = new ArrayList<>(a.length); for (char x : a) l.add(x); return l; }
    public static List<Boolean> toList(boolean[] a) { List<Boolean> l = new ArrayList<>(a.length); for (boolean x : a) l.add(x); return l; }
    public static <T> List<T> toList(T[] a) { return new ArrayList<>(Arrays.asList(a)); }

    public static void addAll(List<Integer> l, int[] a) { for (int x : a) l.add(x); }
    public static void addAll(List<Long> l, long[] a) { for (long x : a) l.add(x); }
    public static void addAll(List<Short> l, short[] a) { for (short x : a) l.add(x); }
    public static void addAll(List<Double> l, double[] a) { for (double x : a) l.add(x); }
    public static void addAll(List<Float> l, float[] a) { for (float x : a) l.add(x); }
    public static void addAll(List<Character> l, char[] a) { for (char x : a) l.add(x); }
    public static void addAll(List<Boolean> l, boolean[] a) { for (boolean x : a) l.add(x); }
    public static <T> void addAll(List<T> l, T[] a) { l.addAll(Arrays.asList(a)); }

    public static int[] toIntArray(List<Integer> l) { int[] a = new int[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }
    public static long[] toLongArray(List<Long> l) { long[] a = new long[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }
    public static double[] toDoubleArray(List<Double> l) { double[] a = new double[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }
    public static char[] toCharArray(List<Character> l) { char[] a = new char[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }
    public static boolean[] toBooleanArray(List<Boolean> l) { boolean[] a = new boolean[l.size()]; for (int i = 0; i < a.length; i++) a[i] = l.get(i); return a; }
    public static String[] toStringArray(List<String> l) { return l.toArray(new String[0]); }
}
