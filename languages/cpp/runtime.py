"""C++ code reproducing Python semantics (namespace `pyrt`), emitted only in the headers that use it.

Each block is guarded by its own macro: a project includes several generated headers, each carrying
the blocks it needs, and a block is compiled once per translation unit. The messages are those of
CPython 3.13, so that an exception raised on both sides compares equal. C++ has no Unicode database:
the few tables Python relies on (printable characters, white space, decimal digits) are taken from
the `unicodedata` of the Python that runs the engine.
"""

from __future__ import annotations

import sys
import unicodedata
from functools import lru_cache

GUARD = "CODETRANSLATOR_PYRT_{}_V1"


def _ranges(predicate) -> list[tuple[int, int]]:  # type: ignore[no-untyped-def]
    found: list[tuple[int, int]] = []
    start = None
    for point in range(sys.maxunicode + 2):
        inside = point <= sys.maxunicode and predicate(point)
        if inside and start is None:
            start = point
        elif not inside and start is not None:
            found.append((start, point - 1))
            start = None
    return found


@lru_cache(maxsize=1)
def _tables() -> str:
    """The Unicode data of str.isprintable(), str.isspace() and int()/float() digits."""
    hidden = _ranges(lambda c: not chr(c).isprintable())
    spaces = _ranges(lambda c: chr(c).isspace())
    zeros = [c for c in range(sys.maxunicode + 1) if unicodedata.decimal(chr(c), None) == 0]

    def table(name: str, items: list[tuple[int, int]]) -> str:
        rows = [", ".join(f"{{0x{a:x}, 0x{b:x}}}" for a, b in items[i : i + 6]) for i in range(0, len(items), 6)]
        return f"inline constexpr char32_t {name}[][2] = {{\n    " + ",\n    ".join(rows) + "\n};"

    digits = ", ".join(f"0x{z:x}" for z in zeros)
    return f"""\
// Données Unicode {unicodedata.unidata_version} de Python : caractères non imprimables, espaces, chiffres décimaux.
{table("nonprintable_ranges", hidden)}
{table("space_ranges", spaces)}
inline constexpr char32_t digit_zeros[] = {{{digits}}};

inline bool in_ranges(const char32_t (*ranges)[2], std::size_t count, char32_t c) {{
    std::size_t low = 0, high = count;
    while (low < high) {{
        std::size_t middle = (low + high) / 2;
        if (c < ranges[middle][0]) {{
            high = middle;
        }} else if (c > ranges[middle][1]) {{
            low = middle + 1;
        }} else {{
            return true;
        }}
    }}
    return false;
}}

inline bool is_printable(char32_t c) {{
    return !in_ranges(nonprintable_ranges, std::size(nonprintable_ranges), c);
}}

inline bool is_space(char32_t c) {{
    return in_ranges(space_ranges, std::size(space_ranges), c);
}}

/** Valeur d'un chiffre décimal Unicode (0 à 9), ou -1. */
inline int digit_value(char32_t c) {{
    for (char32_t zero : digit_zeros) {{
        if (c >= zero && c < zero + 10) {{
            return static_cast<int>(c - zero);
        }}
    }}
    return -1;
}}"""


# name -> (code, blocks it needs). "core" is always emitted.
BLOCKS: dict[str, tuple[str, tuple[str, ...]]] = {
    "core": ("""\
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <initializer_list>
#include <iostream>
#include <iterator>
#include <memory>
#include <optional>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

namespace pyrt {

/** Exceptions Python, avec leur hiérarchie : except ValueError intercepte ce qu'il intercepte en Python. */
class BaseException : public std::exception {
public:
    explicit BaseException(std::string message = "") : message_(std::move(message)) {}
    const char* what() const noexcept override { return message_.c_str(); }
    virtual const char* name() const noexcept { return "BaseException"; }

private:
    std::string message_;
};

#define CODETRANSLATOR_PYRT_EXCEPTION(NAME, BASE) \\
    class NAME : public BASE { \\
    public: \\
        using BASE::BASE; \\
        const char* name() const noexcept override { return #NAME; } \\
    };
CODETRANSLATOR_PYRT_EXCEPTION(Exception, BaseException)
CODETRANSLATOR_PYRT_EXCEPTION(ArithmeticError, Exception)
CODETRANSLATOR_PYRT_EXCEPTION(ZeroDivisionError, ArithmeticError)
CODETRANSLATOR_PYRT_EXCEPTION(OverflowError, ArithmeticError)
CODETRANSLATOR_PYRT_EXCEPTION(LookupError, Exception)
CODETRANSLATOR_PYRT_EXCEPTION(IndexError, LookupError)
CODETRANSLATOR_PYRT_EXCEPTION(KeyError, LookupError)
CODETRANSLATOR_PYRT_EXCEPTION(ValueError, Exception)
CODETRANSLATOR_PYRT_EXCEPTION(TypeError, Exception)
CODETRANSLATOR_PYRT_EXCEPTION(RuntimeError, Exception)
CODETRANSLATOR_PYRT_EXCEPTION(NotImplementedError, RuntimeError)
CODETRANSLATOR_PYRT_EXCEPTION(RecursionError, RuntimeError)
CODETRANSLATOR_PYRT_EXCEPTION(AssertionError, Exception)
#undef CODETRANSLATOR_PYRT_EXCEPTION

/** Liste Python : une référence partagée, comme en Python (l'appelé modifie la liste de l'appelant). */
template <class T>
class list {
public:
    list() : items_(std::make_shared<std::vector<T>>()) {}
    list(std::initializer_list<T> items) : items_(std::make_shared<std::vector<T>>(items)) {}
    std::vector<T>& items() const { return *items_; }
    std::size_t size() const { return items_->size(); }
    void append(T value) const { items_->push_back(std::move(value)); }

private:
    std::shared_ptr<std::vector<T>> items_;
};

template <class T>
struct is_list : std::false_type {};
template <class T>
struct is_list<list<T>> : std::true_type {};
template <class T>
struct is_optional : std::false_type {};
template <class T>
struct is_optional<std::optional<T>> : std::true_type {};

/** Exception non interceptée : ce qu'affiche Python, et le code de sortie 1. */
inline int report(const BaseException& error) {
    std::cout.flush();
    std::cerr << "Traceback (most recent call last):\\n" << error.name() << (*error.what() ? ": " : "") << error.what() << "\\n";
    return 1;
}

/** Point d'entrée : exécute le bloc __main__. */
template <class F>
int run_program(F body) {
    try {
        body();
    } catch (const BaseException& error) {
        return report(error);
    }
    std::cout.flush();
    return 0;
}

/** Code de niveau module : exécuté une fois, au démarrage du programme (en Python : à l'import). */
template <class F>
bool run_module(F body) {
    try {
        body();
    } catch (const BaseException& error) {
        std::exit(report(error));
    }
    return true;
}

/** Initialisation d'une variable globale : une exception termine le programme comme en Python. */
template <class F>
auto run_init(F body) {
    try {
        return body();
    } catch (const BaseException& error) {
        std::exit(report(error));
    }
}

/** Bloc finally : exécuté à la sortie du bloc, qu'elle soit normale, par return ou par exception. */
template <class F>
class finally_guard {
public:
    explicit finally_guard(F body) : body_(std::move(body)) {}
    finally_guard(const finally_guard&) = delete;
    finally_guard& operator=(const finally_guard&) = delete;
    ~finally_guard() noexcept(false) { body_(); }

private:
    F body_;
};

}  // namespace pyrt""", ()),
    "text": ("""\
namespace pyrt {

/** Découpe un texte UTF-8 en caractères (points de code), comme Python les compte. */
inline std::vector<std::string> chars(const std::string& text) {
    std::vector<std::string> out;
    for (std::size_t i = 0; i < text.size();) {
        auto lead = static_cast<unsigned char>(text[i]);
        std::size_t size = lead >= 0xF0 ? 4 : lead >= 0xE0 ? 3 : lead >= 0xC0 ? 2 : 1;
        out.push_back(text.substr(i, size));
        i += size;
    }
    return out;
}

inline std::u32string decode(const std::string& text) {
    std::u32string out;
    for (std::size_t i = 0; i < text.size();) {
        auto lead = static_cast<unsigned char>(text[i]);
        std::size_t size = lead >= 0xF0 ? 4 : lead >= 0xE0 ? 3 : lead >= 0xC0 ? 2 : 1;
        char32_t point = size == 1 ? lead : lead & (0x3F >> (size - 1));
        for (std::size_t k = 1; k < size && i + k < text.size(); ++k) {
            point = (point << 6) | (static_cast<unsigned char>(text[i + k]) & 0x3F);
        }
        out.push_back(point);
        i += size;
    }
    return out;
}

inline std::string encode(char32_t c) {
    std::string out;
    if (c < 0x80) {
        out += static_cast<char>(c);
    } else if (c < 0x800) {
        out += static_cast<char>(0xC0 | (c >> 6));
        out += static_cast<char>(0x80 | (c & 0x3F));
    } else if (c < 0x10000) {
        out += static_cast<char>(0xE0 | (c >> 12));
        out += static_cast<char>(0x80 | ((c >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (c & 0x3F));
    } else {
        out += static_cast<char>(0xF0 | (c >> 18));
        out += static_cast<char>(0x80 | ((c >> 12) & 0x3F));
        out += static_cast<char>(0x80 | ((c >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (c & 0x3F));
    }
    return out;
}

}  // namespace pyrt""", ()),
    "sequence": ("""\
namespace pyrt {

/** Index Python : négatif depuis la fin, exception hors des limites. */
inline std::size_t index(std::size_t length, std::int64_t at, const char* message) {
    auto size = static_cast<std::int64_t>(length);
    std::int64_t position = at < 0 ? at + size : at;
    if (position < 0 || position >= size) {
        throw IndexError(message);
    }
    return static_cast<std::size_t>(position);
}

/** len() : caractères d'un texte (points de code, pas octets), éléments d'une liste. */
inline std::int64_t len(const std::string& text) {
    std::int64_t count = 0;
    for (char c : text) {
        count += (static_cast<unsigned char>(c) & 0xC0) != 0x80;
    }
    return count;
}

template <class T>
std::int64_t len(const list<T>& values) {
    return static_cast<std::int64_t>(values.size());
}

/** Lecture values[at]. */
template <class T>
T item(const list<T>& values, std::int64_t at) {
    return values.items()[index(values.size(), at, "list index out of range")];
}

/** Lecture text[at] : un caractère, pas un octet. */
inline std::string item(const std::string& text, std::int64_t at) {
    auto points = chars(text);
    return points[index(points.size(), at, "string index out of range")];
}

/** Écriture values[at] = value ; la valeur est évaluée en premier, comme en Python. */
template <class V, class T>
void store(V value, const list<T>& values, std::int64_t at) {
    values.items()[index(values.size(), at, "list assignment index out of range")] = std::move(value);
}

/** Parcours d'une liste par index, comme Python : les éléments ajoutés pendant la boucle sont parcourus. */
template <class T>
class live_range {
public:
    explicit live_range(list<T> values) : values_(std::move(values)) {}

    struct cursor {
        const list<T>* values;
        std::size_t at;
        T operator*() const { return values->items()[at]; }
        cursor& operator++() {
            ++at;
            return *this;
        }
        bool operator!=(std::default_sentinel_t) const { return at < values->size(); }
    };

    cursor begin() const { return {&values_, 0}; }
    std::default_sentinel_t end() const { return {}; }

private:
    list<T> values_;
};

template <class T>
live_range<T> iter(const list<T>& values) {
    return live_range<T>(values);
}

/** Parcours d'un texte caractère par caractère. */
inline std::vector<std::string> iter(const std::string& text) {
    return chars(text);
}

}  // namespace pyrt""", ("text",)),
    "arith": ("""\
namespace pyrt {

template <class A, class B>
inline constexpr bool both_integral = std::is_integral_v<A> && std::is_integral_v<B>;

/** Division / : toujours décimale ; zéro lève ZeroDivisionError au lieu de donner l'infini. */
template <class A, class B>
double div(A value, B divisor) {
    if (divisor == 0) {
        throw ZeroDivisionError(both_integral<A, B> ? "division by zero" : "float division by zero");
    }
    return static_cast<double>(value) / static_cast<double>(divisor);
}

/** Division entière // : arrondie vers le bas ; sur des décimaux, le calcul de CPython (float_floor_div). */
template <class A, class B>
auto floordiv(A value, B divisor) {
    if constexpr (both_integral<A, B>) {
        std::int64_t x = value, y = divisor;
        if (y == 0) {
            throw ZeroDivisionError("integer division or modulo by zero");
        }
        if (y == -1) {
            return static_cast<std::int64_t>(0ULL - static_cast<std::uint64_t>(x));  // INT64_MIN // -1 déborde comme un long
        }
        std::int64_t quotient = x / y;
        return (x % y != 0 && (x < 0) != (y < 0)) ? quotient - 1 : quotient;
    } else {
        double x = value, y = divisor;
        if (y == 0) {
            throw ZeroDivisionError("float floor division by zero");
        }
        double mod = std::fmod(x, y);
        double quotient = (x - mod) / y;
        if (mod != 0 && (y < 0) != (mod < 0)) {
            quotient -= 1.0;
        }
        if (quotient == 0) {
            return std::copysign(0.0, x / y);
        }
        double floor = std::floor(quotient);
        return quotient - floor > 0.5 ? floor + 1.0 : floor;
    }
}

/** Modulo % : le résultat a le signe du diviseur ; sur des décimaux, le calcul de CPython (float_rem). */
template <class A, class B>
auto mod(A value, B divisor) {
    if constexpr (both_integral<A, B>) {
        std::int64_t x = value, y = divisor;
        if (y == 0) {
            throw ZeroDivisionError("integer modulo by zero");
        }
        if (y == -1) {
            return std::int64_t{0};
        }
        std::int64_t rest = x % y;
        return (rest != 0 && (rest < 0) != (y < 0)) ? rest + y : rest;
    } else {
        double x = value, y = divisor;
        if (y == 0) {
            throw ZeroDivisionError("float modulo by zero");
        }
        double rest = std::fmod(x, y);
        if (rest == 0) {
            return std::copysign(0.0, y);
        }
        return (y < 0) != (rest < 0) ? rest + y : rest;
    }
}

/** Puissance entière, exposant entier positif connu : déborde au-delà de 2^63 comme un long. */
inline std::int64_t ipow(std::int64_t base, std::int64_t exponent) {
    std::uint64_t result = 1, factor = static_cast<std::uint64_t>(base);
    for (; exponent > 0; exponent >>= 1) {
        if (exponent & 1) {
            result *= factor;
        }
        factor *= factor;
    }
    return static_cast<std::int64_t>(result);
}

/** Puissance décimale : 0 ** -1 et le dépassement de la plage des flottants lèvent les exceptions de Python. */
inline double fpow(double base, double exponent) {
    if (base == 0 && exponent < 0) {
        throw ZeroDivisionError("0.0 cannot be raised to a negative power");
    }
    double result = std::pow(base, exponent);
    if (std::isinf(result) && std::isfinite(base) && std::isfinite(exponent)) {
        throw OverflowError("(34, 'Numerical result out of range')");
    }
    return result;
}

}  // namespace pyrt""", ()),
    "logic": ("""\
namespace pyrt {

/** Véracité Python : 0, texte vide, liste vide et None sont faux. */
inline bool truthy(bool value) {
    return value;
}

template <class T>
    requires std::is_arithmetic_v<T>
bool truthy(T value) {
    return value != 0;
}

inline bool truthy(const std::string& value) {
    return !value.empty();
}

template <class T>
bool truthy(const list<T>& values) {
    return values.size() != 0;
}

template <class T>
bool truthy(const std::optional<T>& value) {
    return value.has_value() && truthy(*value);
}

inline bool truthy(std::nullopt_t) {
    return false;
}

/** Égalité == de Python : nombres par valeur exacte (1 == 1.0, True == 1), listes par contenu, None. */
template <class A, class B>
bool eq(const A& left, const B& right) {
    if constexpr (std::is_arithmetic_v<A> && std::is_arithmetic_v<B>) {
        if constexpr (std::is_floating_point_v<A> == std::is_floating_point_v<B>) {
            return left == right;
        } else {
            double number = std::is_floating_point_v<A> ? static_cast<double>(left) : static_cast<double>(right);
            std::int64_t whole = std::is_floating_point_v<A> ? static_cast<std::int64_t>(right) : static_cast<std::int64_t>(left);
            if (!(number == std::floor(number)) || number < -9223372036854775808.0 || number >= 9223372036854775808.0) {
                return false;
            }
            return static_cast<std::int64_t>(number) == whole;
        }
    } else if constexpr (std::is_same_v<A, std::string> && std::is_same_v<B, std::string>) {
        return left == right;
    } else if constexpr (is_list<A>::value && is_list<B>::value) {
        if (left.size() != right.size()) {
            return false;
        }
        for (std::size_t i = 0; i < left.size(); ++i) {
            if (!eq(left.items()[i], right.items()[i])) {
                return false;
            }
        }
        return true;
    } else if constexpr (is_optional<A>::value) {
        if (!left.has_value()) {
            if constexpr (is_optional<B>::value) {
                return !right.has_value();
            } else {
                return std::is_same_v<B, std::nullopt_t>;
            }
        }
        return eq(*left, right);
    } else if constexpr (is_optional<B>::value) {
        return eq(right, left);
    } else if constexpr (std::is_same_v<A, std::nullopt_t> && std::is_same_v<B, std::nullopt_t>) {
        return true;
    } else {
        return false;
    }
}

}  // namespace pyrt""", ()),
    "unicode": ("namespace pyrt {\n\n{tables}\n\n}  // namespace pyrt", ()),
    "show": ("""\
#include <charconv>
#include <cstdio>

namespace pyrt {

/** Texte d'un flottant comme repr() : chiffres les plus courts, notation scientifique hors de [1e-4, 1e16[. */
inline std::string float_repr(double value) {
    if (std::isnan(value)) {
        return "nan";
    }
    if (std::isinf(value)) {
        return value > 0 ? "inf" : "-inf";
    }
    if (value == 0) {
        return std::signbit(value) ? "-0.0" : "0.0";
    }
    char buffer[64];
    auto end = std::to_chars(buffer, buffer + sizeof buffer, std::fabs(value), std::chars_format::scientific).ptr;
    std::string text(buffer, end);  // d.ddde±XX, chiffres les plus courts qui relisent le même nombre
    auto e = text.find('e');
    std::string digits = text.substr(0, 1) + (e > 2 ? text.substr(2, e - 2) : "");
    int exponent = std::stoi(text.substr(e + 1));
    std::string out = value < 0 ? "-" : "";
    if (exponent >= -4 && exponent < 16) {
        if (exponent < 0) {
            return out + "0." + std::string(static_cast<std::size_t>(-exponent - 1), '0') + digits;
        }
        auto whole = static_cast<std::size_t>(exponent + 1);
        if (digits.size() <= whole) {
            return out + digits + std::string(whole - digits.size(), '0') + ".0";
        }
        return out + digits.substr(0, whole) + "." + digits.substr(whole);
    }
    out += digits.size() == 1 ? digits : digits.substr(0, 1) + "." + digits.substr(1);
    std::string size = std::to_string(exponent < 0 ? -exponent : exponent);
    return out + "e" + (exponent < 0 ? "-" : "+") + (size.size() < 2 ? "0" : "") + size;
}

/** repr() d'un texte : apostrophes ou guillemets et échappements de Python. */
inline std::string string_repr(const std::string& text) {
    std::u32string points = decode(text);
    bool apostrophe = points.find(U'\\'') != std::u32string::npos, quote = points.find(U'"') != std::u32string::npos;
    char32_t delimiter = apostrophe && !quote ? U'"' : U'\\'';
    std::string out(1, static_cast<char>(delimiter));
    for (char32_t c : points) {
        char escape[16];
        if (c == delimiter || c == U'\\\\') {
            out += '\\\\';
            out += static_cast<char>(c);
        } else if (c == U'\\n') {
            out += "\\\\n";
        } else if (c == U'\\r') {
            out += "\\\\r";
        } else if (c == U'\\t') {
            out += "\\\\t";
        } else if (is_printable(c)) {
            out += encode(c);
        } else if (c < 0x100) {
            std::snprintf(escape, sizeof escape, "\\\\x%02x", static_cast<unsigned>(c));
            out += escape;
        } else if (c < 0x10000) {
            std::snprintf(escape, sizeof escape, "\\\\u%04x", static_cast<unsigned>(c));
            out += escape;
        } else {
            std::snprintf(escape, sizeof escape, "\\\\U%08x", static_cast<unsigned>(c));
            out += escape;
        }
    }
    return out + static_cast<char>(delimiter);
}

template <class T>
std::string repr(const T& value);

/** str() de Python. */
template <class T>
std::string str(const T& value) {
    if constexpr (std::is_same_v<T, std::string>) {
        return value;
    } else if constexpr (std::is_same_v<T, bool>) {
        return value ? "True" : "False";
    } else if constexpr (std::is_integral_v<T>) {
        return std::to_string(value);
    } else if constexpr (std::is_floating_point_v<T>) {
        return float_repr(value);
    } else if constexpr (is_list<T>::value) {
        std::string out = "[";
        for (std::size_t i = 0; i < value.size(); ++i) {
            out += (i > 0 ? ", " : "") + repr(value.items()[i]);
        }
        return out + "]";
    } else if constexpr (is_optional<T>::value) {
        return value.has_value() ? str(*value) : "None";
    } else if constexpr (std::is_same_v<T, std::nullopt_t>) {
        return "None";
    } else {
        static_assert(std::is_base_of_v<BaseException, T>, "valeur sans équivalent Python");
        return value.what();
    }
}

/** repr() de Python. */
template <class T>
std::string repr(const T& value) {
    if constexpr (std::is_same_v<T, std::string>) {
        return string_repr(value);
    } else if constexpr (is_optional<T>::value) {
        return value.has_value() ? repr(*value) : "None";
    } else {
        return str(value);
    }
}

/** print() : valeurs séparées par une espace, au format de str(). */
template <class... T>
void print(const T&... values) {
    std::string line;
    bool first = true;
    ((line += (first ? "" : " ") + str(values), first = false), ...);
    std::cout << line << '\\n';
}

}  // namespace pyrt""", ("text", "unicode")),
    "convert": ("""\
#include <cerrno>
#include <cstdlib>

namespace pyrt {

/** int() d'un décimal : troncature ; l'infini et NaN lèvent les exceptions de Python. */
inline std::int64_t to_int(double value) {
    if (std::isnan(value)) {
        throw ValueError("cannot convert float NaN to integer");
    }
    if (std::isinf(value)) {
        throw OverflowError("cannot convert float infinity to integer");
    }
    double whole = std::trunc(value);
    if (whole >= 9223372036854775808.0 || whole < -9223372036854775808.0) {
        throw OverflowError("int too large to convert to a C++ int64_t");
    }
    return static_cast<std::int64_t>(whole);
}

inline std::int64_t to_int(bool value) {
    return value ? 1 : 0;
}

template <class T>
    requires std::is_integral_v<T>
std::int64_t to_int(T value) {
    return value;
}

/** Texte sans les espaces Unicode de début et de fin, comme str.strip(). */
inline std::u32string strip(const std::string& text) {
    std::u32string points = decode(text);
    std::size_t first = 0, last = points.size();
    while (first < last && is_space(points[first])) {
        ++first;
    }
    while (last > first && is_space(points[last - 1])) {
        --last;
    }
    return points.substr(first, last - first);
}

/** Chiffres ASCII d'un nombre Python (entier ou décimal), ou rien si le texte n'en est pas un. */
inline std::optional<std::string> ascii_number(const std::u32string& text, bool decimal) {
    std::string out;
    std::size_t i = 0;
    if (!text.empty() && (text[0] == U'+' || text[0] == U'-')) {
        out += static_cast<char>(text[0]);
        i = 1;
    }
    bool digit = false, any = false, point = false, exponent = false;
    for (; i < text.size(); ++i) {
        char32_t c = text[i];
        int value = digit_value(c);
        if (value >= 0) {
            out += static_cast<char>('0' + value);
            digit = any = true;
        } else if (c == U'_' && digit && i + 1 < text.size() && digit_value(text[i + 1]) >= 0) {
            digit = false;
        } else if (decimal && c == U'.' && !point && !exponent) {
            out += '.';
            point = true;
            digit = false;
        } else if (decimal && (c == U'e' || c == U'E') && any && !exponent) {
            out += 'e';
            exponent = true;
            any = digit = false;
            if (i + 1 < text.size() && (text[i + 1] == U'+' || text[i + 1] == U'-')) {
                out += static_cast<char>(text[++i]);
            }
        } else {
            return std::nullopt;
        }
    }
    if (!any) {
        return std::nullopt;
    }
    return out;
}

/** int() d'un texte : mêmes formes que Python (espaces, signe, _ entre chiffres, chiffres Unicode). */
inline std::int64_t to_int(const std::string& text) {
    auto digits = ascii_number(strip(text), false);
    if (!digits) {
        throw ValueError("invalid literal for int() with base 10: " + string_repr(text));
    }
    errno = 0;
    char* end = nullptr;
    long long value = std::strtoll(digits->c_str(), &end, 10);
    if (errno == ERANGE) {
        throw OverflowError("int too large to convert to a C++ int64_t");
    }
    return value;
}

/** float() d'un texte : mêmes formes que Python, dont inf, infinity et nan. */
inline double to_float(const std::string& text) {
    std::u32string body = strip(text);
    std::string word;
    for (char32_t c : body) {
        word += c < 0x80 ? static_cast<char>(c >= U'A' && c <= U'Z' ? c + 32 : c) : '?';
    }
    std::string bare = !word.empty() && (word[0] == '+' || word[0] == '-') ? word.substr(1) : word;
    if (bare == "inf" || bare == "infinity" || bare == "nan") {
        double special = bare == "nan" ? std::nan("") : HUGE_VAL;
        return word[0] == '-' ? -special : special;
    }
    auto digits = ascii_number(body, true);
    if (!digits) {
        throw ValueError("could not convert string to float: " + string_repr(text));
    }
    return std::strtod(digits->c_str(), nullptr);  // arrondi correct, débordement vers l'infini comme Python
}

inline double to_float(double value) {
    return value;
}

template <class T>
    requires std::is_integral_v<T>
double to_float(T value) {
    return static_cast<double>(value);
}

/** round() à un argument : entier le plus proche, les demis vers le pair. */
inline std::int64_t round(double value) {
    return to_int(std::nearbyint(value));
}

template <class T>
    requires std::is_integral_v<T>
std::int64_t round(T value) {
    return value;
}

/** math.sqrt : un nombre négatif lève ValueError. */
inline double sqrt(double value) {
    if (value < 0) {
        throw ValueError("math domain error");
    }
    return std::sqrt(value);
}

/** math.floor et math.ceil rendent un entier. */
inline std::int64_t floor(double value) {
    return to_int(std::floor(value));
}

inline std::int64_t ceil(double value) {
    return to_int(std::ceil(value));
}

template <class T>
    requires std::is_integral_v<T>
std::int64_t floor(T value) {
    return value;
}

template <class T>
    requires std::is_integral_v<T>
std::int64_t ceil(T value) {
    return value;
}

inline double abs(double value) {
    return std::fabs(value);
}

template <class T>
    requires std::is_integral_v<T>
std::int64_t abs(T value) {
    std::int64_t number = value;
    return number < 0 ? static_cast<std::int64_t>(0ULL - static_cast<std::uint64_t>(number)) : number;
}

/** min() et max() de Python : la première valeur l'emporte en cas d'égalité ou de NaN. */
template <class T, class... R>
T min(T first, R... rest) {
    T best = first;
    ((best = (T(rest) < best) ? T(rest) : best), ...);
    return best;
}

template <class T, class... R>
T max(T first, R... rest) {
    T best = first;
    ((best = (T(rest) > best) ? T(rest) : best), ...);
    return best;
}

}  // namespace pyrt""", ("text", "unicode", "show")),
}


def block(name: str) -> str:
    code = BLOCKS[name][0]
    if name == "unicode":
        code = code.replace("{tables}", _tables())
    guard = GUARD.format(name.upper())
    return f"#ifndef {guard}\n#define {guard}\n{code}\n#endif  // {guard}"


def closure(names: set[str]) -> list[str]:
    """Blocks needed by `names`, core first, in the order of BLOCKS."""
    needed, pending = {"core"}, list(names)
    while pending:
        name = pending.pop()
        if name not in needed:
            needed.add(name)
            pending.extend(BLOCKS[name][1])
    return [n for n in BLOCKS if n in needed]
