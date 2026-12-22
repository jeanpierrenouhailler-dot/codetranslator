// Guest library (C++ side). Same protocol as harness.py, harness.mjs and Harness.java: keep them in step.
// The validator writes /opt/ct/driver.cpp: the pyrt blocks, this file, the translated headers, and one
// call per case of /opt/ct/plan.json. cxx.py compiles it, then runs it.
#ifndef CODETRANSLATOR_HARNESS_HPP
#define CODETRANSLATOR_HARNESS_HPP

#include <cctype>
#include <cerrno>
#include <cstdio>
#include <fstream>
#include <functional>
#include <map>
#include <new>
#include <sstream>
#include <typeinfo>

namespace harness {

constexpr std::size_t LIMIT = 10000;

// -- JSON ---------------------------------------------------------------------------------------
struct Value {
    enum Kind { Null, Bool, Int, Float, String, Array, Object } kind = Null;
    bool boolean = false;
    std::string text;  // digits of a number, or the string
    double number = 0;
    std::vector<Value> items;
    std::vector<std::pair<std::string, Value>> fields;

    const Value* get(const std::string& key) const {
        for (const auto& field : fields) {
            if (field.first == key) {
                return &field.second;
            }
        }
        return nullptr;
    }
};

class Parser {
public:
    explicit Parser(std::string text) : text_(std::move(text)) {}

    Value parse() {
        Value value = next();
        space();
        return value;
    }

private:
    std::string text_;
    std::size_t at_ = 0;

    void space() {
        while (at_ < text_.size() && std::isspace(static_cast<unsigned char>(text_[at_]))) {
            ++at_;
        }
    }

    bool word(const char* expected) {
        std::string w(expected);
        if (text_.compare(at_, w.size(), w) == 0) {
            at_ += w.size();
            return true;
        }
        return false;
    }

    unsigned hex4() {
        unsigned code = static_cast<unsigned>(std::stoul(text_.substr(at_, 4), nullptr, 16));
        at_ += 4;
        return code;
    }

    std::string string() {
        std::string out;
        ++at_;  // "
        while (at_ < text_.size() && text_[at_] != '"') {
            char c = text_[at_++];
            if (c != '\\') {
                out += c;
                continue;
            }
            char e = text_[at_++];
            switch (e) {
                case 'n': out += '\n'; break;
                case 't': out += '\t'; break;
                case 'r': out += '\r'; break;
                case 'b': out += '\b'; break;
                case 'f': out += '\f'; break;
                case 'u': {
                    char32_t code = hex4();
                    if (code >= 0xD800 && code < 0xDC00 && text_.compare(at_, 2, "\\u") == 0) {
                        at_ += 2;
                        char32_t low = hex4();
                        code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                    }
                    out += pyrt::encode(code);
                    break;
                }
                default: out += e;
            }
        }
        ++at_;  // "
        return out;
    }

    Value next() {
        space();
        Value value;
        char c = text_[at_];
        if (c == '{') {
            value.kind = Value::Object;
            ++at_;
            space();
            while (text_[at_] != '}') {
                space();
                std::string key = string();
                space();
                ++at_;  // :
                value.fields.emplace_back(key, next());
                space();
                if (text_[at_] == ',') {
                    ++at_;
                }
                space();
            }
            ++at_;
        } else if (c == '[') {
            value.kind = Value::Array;
            ++at_;
            space();
            while (text_[at_] != ']') {
                value.items.push_back(next());
                space();
                if (text_[at_] == ',') {
                    ++at_;
                }
                space();
            }
            ++at_;
        } else if (c == '"') {
            value.kind = Value::String;
            value.text = string();
        } else if (word("true") || word("false")) {
            value.kind = Value::Bool;
            value.boolean = text_[at_ - 1] == 'e' && text_[at_ - 2] == 'u';
        } else if (word("null")) {
            value.kind = Value::Null;
        } else if (word("NaN")) {
            value.kind = Value::Float;
            value.number = std::nan("");
        } else if (word("Infinity")) {
            value.kind = Value::Float;
            value.number = HUGE_VAL;
        } else if (word("-Infinity")) {
            value.kind = Value::Float;
            value.number = -HUGE_VAL;
        } else {
            std::size_t start = at_;
            while (at_ < text_.size() && std::string("+-0123456789.eE").find(text_[at_]) != std::string::npos) {
                ++at_;
            }
            value.text = text_.substr(start, at_ - start);
            bool decimal = value.text.find_first_of(".eE") != std::string::npos;
            value.kind = decimal ? Value::Float : Value::Int;
            value.number = std::strtod(value.text.c_str(), nullptr);
        }
        return value;
    }
};

/** A JSON string. U+0085, U+2028 and U+2029 are escaped too: Python's splitlines() would cut the line there. */
inline std::string quote(const std::string& text) {
    std::string out = "\"";
    for (std::size_t i = 0; i < text.size(); ++i) {
        auto c = static_cast<unsigned char>(text[i]);
        if (c == 0xC2 && i + 1 < text.size() && static_cast<unsigned char>(text[i + 1]) == 0x85) {
            out += "\\u0085";
            ++i;
            continue;
        }
        if (c == 0xE2 && i + 2 < text.size() && static_cast<unsigned char>(text[i + 1]) == 0x80 &&
            (static_cast<unsigned char>(text[i + 2]) == 0xA8 || static_cast<unsigned char>(text[i + 2]) == 0xA9)) {
            out += static_cast<unsigned char>(text[i + 2]) == 0xA8 ? "\\u2028" : "\\u2029";
            i += 2;
            continue;
        }
        if (c == '"' || c == '\\') {
            out += '\\';
            out += static_cast<char>(c);
        } else if (c < 0x20) {
            char escape[8];
            std::snprintf(escape, sizeof escape, "\\u%04x", c);
            out += escape;
        } else {
            out += static_cast<char>(c);
        }
    }
    return out + "\"";
}

inline std::string truncate(const std::string& text) {
    auto points = pyrt::chars(text);
    if (points.size() <= LIMIT) {
        return text;
    }
    std::string out;
    for (std::size_t i = 0; i < LIMIT; ++i) {
        out += points[i];
    }
    return out;
}

// -- values as harness.py encodes them -------------------------------------------------------
inline std::string hex(std::int64_t value) {
    auto magnitude = value < 0 ? 0ULL - static_cast<unsigned long long>(value) : static_cast<unsigned long long>(value);
    char buffer[32];
    std::snprintf(buffer, sizeof buffer, "%s0x%llx", value < 0 ? "-" : "", magnitude);
    return buffer;
}

/** Hexadecimal digits of an integral double, which can exceed 64 bits: mantissa * 2^exponent. */
inline std::string hex_of_integral(double value) {
    int exponent = 0;
    double fraction = std::frexp(std::fabs(value), &exponent);  // value = fraction * 2^exponent, 0.5 <= fraction < 1
    auto mantissa = static_cast<unsigned long long>(std::ldexp(fraction, 53));
    int shift = exponent - 53;
    if (shift < 0) {
        mantissa >>= -shift;
        shift = 0;
    }
    unsigned long long head = mantissa << (shift % 4);
    char buffer[32];
    std::snprintf(buffer, sizeof buffer, "%llx", head);
    return std::string(value < 0 ? "-0x" : "0x") + buffer + std::string(static_cast<std::size_t>(shift / 4), '0');
}

template <class T>
std::string encode(const T& value, int depth = 0) {
    if constexpr (std::is_same_v<T, std::nullopt_t>) {
        return "{\"t\":\"null\"}";
    } else if constexpr (pyrt::is_optional<T>::value) {
        return value.has_value() ? encode(*value, depth) : "{\"t\":\"null\"}";
    } else if constexpr (std::is_same_v<T, bool>) {
        return std::string("{\"t\":\"bool\",\"v\":") + (value ? "true" : "false") + "}";
    } else if constexpr (std::is_integral_v<T>) {
        return "{\"t\":\"int\",\"v\":\"" + hex(value) + "\"}";
    } else if constexpr (std::is_floating_point_v<T>) {
        if (std::isfinite(value) && value == std::trunc(value) && !(value == 0 && std::signbit(value))) {
            return "{\"t\":\"float\",\"v\":\"" + hex_of_integral(value) + "\",\"integral\":true}";
        }
        return "{\"t\":\"float\",\"v\":\"" + pyrt::float_repr(value) + "\"}";
    } else if constexpr (std::is_same_v<T, std::string>) {
        if (pyrt::len(value) > static_cast<std::int64_t>(LIMIT)) {
            return "{\"t\":\"opaque\",\"v\":\"str\"}";
        }
        return "{\"t\":\"string\",\"v\":" + quote(value) + "}";
    } else if constexpr (pyrt::is_list<T>::value) {
        if (value.size() > LIMIT || depth >= 20) {
            return "{\"t\":\"opaque\",\"v\":\"list\"}";
        }
        std::string out = "{\"t\":\"array\",\"v\":[";
        for (std::size_t i = 0; i < value.size(); ++i) {
            out += (i ? "," : "") + encode(value.items()[i], depth + 1);
        }
        return out + "]}";
    } else {
        return "{\"t\":\"opaque\",\"v\":" + quote(typeid(T).name()) + "}";
    }
}

/** An argument of the plan: converted to the type of the parameter it is passed to. */
struct Incompatible {
    std::string message;
};

template <class T>
std::string type_name() {
    if constexpr (std::is_same_v<T, bool>) {
        return "bool";
    } else if constexpr (std::is_integral_v<T>) {
        return "std::int64_t";
    } else if constexpr (std::is_floating_point_v<T>) {
        return "double";
    } else if constexpr (std::is_same_v<T, std::string>) {
        return "std::string";
    } else if constexpr (pyrt::is_list<T>::value) {
        return "pyrt::list<" + type_name<std::decay_t<decltype(std::declval<T>().items()[0])>>() + ">";
    } else {
        return typeid(T).name();
    }
}

template <class T>
T from_json(const Value& value) {
    auto refuse = [&]() -> T {
        throw Incompatible{"Argument incompatible avec le type C++ " + type_name<T>()};
    };
    if constexpr (std::is_same_v<T, bool>) {
        return value.kind == Value::Bool ? value.boolean : refuse();
    } else if constexpr (std::is_integral_v<T>) {
        if (value.kind != Value::Int) {
            return refuse();
        }
        errno = 0;
        long long number = std::strtoll(value.text.c_str(), nullptr, 10);
        return errno == ERANGE ? refuse() : static_cast<T>(number);
    } else if constexpr (std::is_floating_point_v<T>) {
        return value.kind == Value::Int || value.kind == Value::Float ? static_cast<T>(value.number) : refuse();
    } else if constexpr (std::is_same_v<T, std::string>) {
        return value.kind == Value::String ? value.text : refuse();
    } else if constexpr (pyrt::is_list<T>::value) {
        if (value.kind != Value::Array) {
            return refuse();
        }
        T items;
        for (const auto& item : value.items) {
            items.append(from_json<std::decay_t<decltype(items.items()[0])>>(item));
        }
        return items;
    } else {
        return refuse();
    }
}

struct Arg {
    const Value* value;
    std::function<std::string()> after;

    template <class T>
    operator T() {
        T converted = from_json<T>(*value);
        after = [converted]() { return encode(converted); };
        return converted;
    }
};

// -- events -------------------------------------------------------------------------------------
class Output {
public:
    Output() : file_("/out/result", std::ios::app) {}

    void emit(const std::string& line) {
        file_ << line << "\n";
        file_.flush();
    }

    void end() { emit("{\"id\":\"\",\"state\":\"end\"}"); }

private:
    std::ofstream file_;
};

inline std::string error(const char* name, const std::string& message) {
    return std::string("{\"name\":") + quote(name) + ",\"message\":" + quote(truncate(message)) + "}";
}

inline Value plan() {
    std::ifstream file("/opt/ct/plan.json");
    std::stringstream text;
    text << file.rdbuf();
    return Parser(text.str()).parse();
}

template <class F, std::size_t... I>
constexpr bool invocable_with(std::index_sequence<I...>) {
    return std::is_invocable_v<F, decltype((void)I, std::declval<Arg&>())...>;
}

/** One case of the plan: call `function` with the arguments of `item`. */
template <std::size_t N, class F>
void call(Output& out, const Value& item, F function) {
    std::string id = quote(item.get("id")->text);
    out.emit("{\"id\":" + id + ",\"state\":\"start\"}");
    const auto& values = item.get("args")->items;
    if constexpr (!invocable_with<F>(std::make_index_sequence<N>{})) {
        out.emit("{\"id\":" + id + ",\"state\":\"unavailable\",\"error\":" +
                 error("TypeError", "Fonction " + item.get("function")->text + " : appel impossible avec " + std::to_string(N) + " argument(s)") + "}");
        return;
    } else {
        std::vector<Arg> args;
        for (std::size_t i = 0; i < N; ++i) {
            args.push_back(Arg{&values[i], {}});
        }
        std::ostringstream printed;
        auto* saved = std::cout.rdbuf(printed.rdbuf());
        std::string result;
        try {
            result = [&]<std::size_t... I>(std::index_sequence<I...>) {
                using R = decltype(function(args[I]...));
                if constexpr (std::is_void_v<R>) {
                    function(args[I]...);
                    return std::string(",\"value\":{\"t\":\"null\"}");
                } else {
                    return ",\"value\":" + encode(function(args[I]...));
                }
            }(std::make_index_sequence<N>{});
        } catch (const Incompatible& problem) {
            std::cout.rdbuf(saved);
            out.emit("{\"id\":" + id + ",\"state\":\"unavailable\",\"error\":" + error("TypeError", problem.message) + "}");
            return;
        } catch (const pyrt::BaseException& raised) {
            result = ",\"error\":" + error(raised.name(), raised.what());
        } catch (const std::bad_alloc&) {
            result = ",\"error\":" + error("MemoryError", "");
        } catch (const std::exception& raised) {
            result = ",\"error\":" + error("SystemError", raised.what());
        }
        std::cout.flush();
        std::cout.rdbuf(saved);
        std::string after;
        for (std::size_t i = 0; i < N; ++i) {
            after += (i ? "," : "") + (args[i].after ? args[i].after() : std::string("{\"t\":\"opaque\",\"v\":\"?\"}"));
        }
        out.emit("{\"id\":" + id + ",\"state\":\"done\",\"stdout\":" + quote(truncate(printed.str())) + ",\"args_after\":[" + after + "]" +
                 result + "}");
    }
}

/** One test function: passed, or failed with the exception it raised. */
template <class F>
void test(Output& out, const std::string& key, F function) {
    std::string id = quote(key);
    out.emit("{\"id\":" + id + ",\"state\":\"start\"}");
    std::ostringstream printed;
    auto* saved = std::cout.rdbuf(printed.rdbuf());
    std::string message;
    bool passed = false;
    try {
        function();
        passed = true;
    } catch (const pyrt::BaseException& raised) {
        message = std::string(raised.name()) + ": " + raised.what();
    } catch (const std::exception& raised) {
        message = std::string("SystemError: ") + raised.what();
    }
    std::cout.flush();
    std::cout.rdbuf(saved);
    out.emit("{\"id\":" + id + ",\"state\":\"" + (passed ? "passed" : "failed") + "\",\"message\":" + quote(truncate(message)) + "}");
}

inline void unavailable(Output& out, const std::string& id, const std::string& message) {
    out.emit("{\"id\":" + quote(id) + ",\"state\":\"unavailable\",\"error\":" + error("ImportError", message) + "}");
}

inline void unsupported(Output& out, const std::string& key, const std::string& message) {
    out.emit("{\"id\":" + quote(key) + ",\"state\":\"unsupported\",\"message\":" + quote(message) + "}");
}

}  // namespace harness

#endif  // CODETRANSLATOR_HARNESS_HPP
