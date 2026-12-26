// Guest program (Java side). Same protocol as harness.py and harness.mjs: keep them in step.
// Usage: java /opt/ct/Harness.java calls|tests|program <class>, with the plan in /opt/ct/plan.json.
// The classes of /work are compiled in memory (into /tmp), so that the project folder is left as it was: the .java
// files with javac, the .kt files with the Kotlin compiler when it is on the class path (the sandbox tool "kotlin").

import java.io.ByteArrayOutputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.lang.reflect.Array;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import javax.tools.ToolProvider;

public final class Harness {
    private static final int LIMIT = 10_000;
    private static final PrintStream STDOUT = System.out;
    private static FileOutputStream out;
    // Java read towards Kotlin: both sides are on the JVM, the exceptions keep their Java names.
    private static boolean rawNames;
    // C# read towards Java: the names and messages of .NET, as the runtime class dotnet.DotNet of the translation gives them.
    private static Method netName;
    private static Method netMessage;
    // Java exceptions the generator throws for Python ones (see languages/java/generator.py EXCEPTIONS).
    private static final Map<String, String> PYTHON_NAMES = Map.ofEntries(
        Map.entry("IllegalArgumentException", "ValueError"), Map.entry("ClassCastException", "TypeError"),
        Map.entry("IndexOutOfBoundsException", "IndexError"), Map.entry("NoSuchElementException", "KeyError"),
        Map.entry("IllegalStateException", "RuntimeError"), Map.entry("UnsupportedOperationException", "NotImplementedError"),
        Map.entry("AssertionError", "AssertionError"), Map.entry("RuntimeException", "Exception"),
        Map.entry("StackOverflowError", "RecursionError"));

    private Harness() {
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Object plan = new Json(Files.readString(Path.of("/opt/ct/plan.json"))).value();
        rawNames = Boolean.TRUE.equals(map(plan).get("raw_names"));
        if (!mode.equals("program")) {
            out = new FileOutputStream("/out/result", true);
        }
        ClassLoader loader;
        try {
            loader = compile();
        } catch (IllegalStateException failure) {
            if (mode.equals("program")) {
                System.err.println(failure.getMessage());
                System.exit(1);
            }
            Map<String, Object> error = error("CompileError", failure.getMessage());
            for (Object item : list(map(plan).get(mode.equals("calls") ? "cases" : "modules"))) {
                Map<String, Object> entry = map(item);
                emit(Map.of("id", entry.getOrDefault("id", entry.get("key")), "state", "unavailable", "error", error));
            }
            emit(Map.of("id", "", "state", "end"));
            return;
        }
        if (Boolean.TRUE.equals(map(plan).get("csharp"))) {
            Class<?> runtime = Class.forName("dotnet.DotNet", true, loader);
            netName = runtime.getMethod("netName", Throwable.class);
            netMessage = runtime.getMethod("message", Throwable.class);
        }
        switch (mode) {
            case "calls" -> calls(map(plan), loader);
            case "tests" -> tests(map(plan), loader);
            case "program" -> program(args[1], loader);
            default -> throw new IllegalArgumentException(mode);
        }
        emit(Map.of("id", "", "state", "end"));
        System.exit(0);
    }

    // -- compilation ------------------------------------------------------------------------
    private static ClassLoader compile() throws IOException {
        List<String> sources;
        List<String> kotlin;
        try (Stream<Path> files = Files.walk(Path.of("."))) {
            List<String> all = files.map(Path::toString).sorted().toList();
            sources = all.stream().filter(p -> p.endsWith(".java")).toList();
            kotlin = all.stream().filter(p -> p.endsWith(".kt")).toList();
        }
        Path classes = Files.createTempDirectory("ct-classes");
        if (!kotlin.isEmpty()) {
            compileKotlin(kotlin, classes);
        }
        ByteArrayOutputStream messages = new ByteArrayOutputStream();
        List<String> options = new ArrayList<>(List.of("-proc:none", "-implicit:none", "-encoding", "UTF-8", "-nowarn", "-d", classes.toString()));
        options.addAll(sources);
        int code = sources.isEmpty() ? 0 : ToolProvider.getSystemJavaCompiler().run(null, messages, messages, options.toArray(String[]::new));
        if (code != 0) {
            throw new IllegalStateException(messages.toString(StandardCharsets.UTF_8).strip());
        }
        return new URLClassLoader(new URL[] {classes.toUri().toURL()}, Harness.class.getClassLoader());
    }

    /** K2JVMCompiler.exec, found by reflection: the harness itself compiles without Kotlin. */
    private static void compileKotlin(List<String> files, Path classes) {
        ByteArrayOutputStream messages = new ByteArrayOutputStream();
        String code;
        try {
            Class<?> compiler = Class.forName("org.jetbrains.kotlin.cli.jvm.K2JVMCompiler");
            Object instance = compiler.getConstructor().newInstance();
            List<String> options = new ArrayList<>(List.of("-no-reflect", "-jvm-target", "21", "-nowarn", "-d", classes.toString()));
            options.addAll(files);
            Method exec = compiler.getMethod("exec", PrintStream.class, String[].class);
            PrintStream stream = new PrintStream(messages, true, StandardCharsets.UTF_8);
            code = String.valueOf(exec.invoke(instance, stream, options.toArray(String[]::new)));
        } catch (ReflectiveOperationException failure) {
            throw new IllegalStateException("Compilateur Kotlin indisponible : " + cause(failure));
        }
        if (!code.equals("OK")) {
            throw new IllegalStateException(messages.toString(StandardCharsets.UTF_8).strip());
        }
    }

    private static String className(String module) {
        String name = Path.of(module).getFileName().toString();
        return name.endsWith(".java") ? name.substring(0, name.length() - 5) : name;
    }

    // -- calls --------------------------------------------------------------------------------
    private static void calls(Map<String, Object> plan, ClassLoader loader) throws IOException {
        for (Object item : list(plan.get("cases"))) {
            Map<String, Object> entry = map(item);
            Object id = entry.get("id");
            emit(Map.of("id", id, "state", "start"));
            ByteArrayOutputStream printed = new ByteArrayOutputStream();
            System.setOut(new PrintStream(printed, true, StandardCharsets.UTF_8));
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("id", id);
            List<Object> values = new ArrayList<>(list(entry.get("args")));
            Object[] arguments;
            Method method;
            try {
                String owner = entry.containsKey("class") ? (String) entry.get("class") : className((String) entry.get("module"));
                Class<?> type = Class.forName(owner, true, loader);
                method = find(type, (String) entry.get("function"), values.size());
                method.setAccessible(true);
                arguments = convert(method.getGenericParameterTypes(), values);
            } catch (Throwable failure) {
                System.setOut(STDOUT);
                emit(Map.of("id", id, "state", "unavailable", "error", error(cause(failure))));
                continue;
            }
            try {
                event.put("value", encode(method.invoke(null, arguments), 0));
            } catch (InvocationTargetException failure) {
                event.put("error", error(failure.getCause()));
            } catch (Throwable failure) {
                event.put("error", error(failure));
            } finally {
                System.setOut(STDOUT);
            }
            event.put("state", "done");
            event.put("stdout", truncate(printed.toString(StandardCharsets.UTF_8)));
            event.put("args_after", Arrays.stream(arguments).map(a -> encode(a, 0)).toList());
            emit(event);
        }
    }

    private static Method find(Class<?> type, String name, int count) throws NoSuchMethodException {
        for (Method method : type.getDeclaredMethods()) {
            if (method.getName().equals(name) && method.getParameterCount() == count && Modifier.isStatic(method.getModifiers())) {
                return method;
            }
        }
        throw new NoSuchMethodException("Fonction " + name + " à " + count + " paramètre(s) absente de " + type.getSimpleName());
    }

    /** JSON values as the parameter types expect them: 2 becomes 2L for a long, 2.0 for a double. */
    private static Object[] convert(Type[] types, List<Object> values) {
        Object[] converted = new Object[types.length];
        for (int i = 0; i < types.length; i++) {
            converted[i] = convert(types[i], values.get(i));
        }
        return converted;
    }

    private static Object convert(Type type, Object value) {
        if (value == null) {
            return null;
        }
        if (type instanceof ParameterizedType generic && generic.getRawType() == List.class) {
            List<Object> items = new ArrayList<>();
            for (Object item : list(value)) {
                items.add(convert(generic.getActualTypeArguments()[0], item));
            }
            return items;
        }
        if (type instanceof Class<?> array && array.isArray() && value instanceof List<?> items) {
            Object converted = Array.newInstance(array.getComponentType(), items.size());
            for (int i = 0; i < items.size(); i++) {
                Array.set(converted, i, convert(array.getComponentType(), items.get(i)));
            }
            return converted;
        }
        if ((type == long.class || type == Long.class) && value instanceof Long) {
            return value;
        }
        if (value instanceof Long number && (type == int.class || type == Integer.class) && number == number.intValue()) {
            return number.intValue();
        }
        if (value instanceof Long number && (type == short.class || type == Short.class) && number == number.shortValue()) {
            return number.shortValue();
        }
        if (value instanceof Long number && (type == byte.class || type == Byte.class) && number == number.byteValue()) {
            return number.byteValue();
        }
        if ((type == float.class || type == Float.class) && value instanceof Number number && number.floatValue() == number.doubleValue()) {
            return number.floatValue();
        }
        if ((type == char.class || type == Character.class) && value instanceof String text && text.length() == 1) {
            return text.charAt(0);
        }
        if ((type == double.class || type == Double.class) && value instanceof Number number) {
            return number.doubleValue();
        }
        if ((type == boolean.class || type == Boolean.class) && value instanceof Boolean
            || type == String.class && value instanceof String || type == Object.class) {
            return value;
        }
        throw new IllegalArgumentException("Argument " + encode(value, 0) + " incompatible avec le type Java " + type.getTypeName());
    }

    // -- tests ---------------------------------------------------------------------------------
    private static void tests(Map<String, Object> plan, ClassLoader loader) throws IOException {
        for (Object item : list(plan.get("modules"))) {
            Map<String, Object> entry = map(item);
            String key = (String) entry.get("key");
            Class<?> type;
            try {
                String owner = entry.containsKey("class") ? (String) entry.get("class") : className((String) entry.get("module"));
                type = Class.forName(owner, true, loader);
            } catch (Throwable failure) {
                emit(Map.of("id", key, "state", "unavailable", "error", error(cause(failure))));
                continue;
            }
            Method[] methods = type.getDeclaredMethods();
            Arrays.sort(methods, Comparator.comparing(Method::getName));
            for (Method method : methods) {
                String name = method.getName();
                if (!name.toLowerCase().startsWith("test") || !Modifier.isStatic(method.getModifiers()) || method.isSynthetic()) {
                    continue;
                }
                String id = key + "::" + name;
                if (method.getParameterCount() > 0) {
                    emit(Map.of("id", id, "state", "unsupported", "message", "Test avec paramètres non pris en charge."));
                    continue;
                }
                emit(Map.of("id", id, "state", "start"));
                try {
                    method.setAccessible(true);
                    method.invoke(null);
                    emit(Map.of("id", id, "state", "passed", "message", ""));
                } catch (Throwable failure) {
                    Map<String, Object> problem = error(cause(failure));
                    emit(Map.of("id", id, "state", "failed", "message", truncate(problem.get("name") + ": " + problem.get("message"))));
                }
            }
        }
    }

    // -- programs ------------------------------------------------------------------------------
    private static void program(String name, ClassLoader loader) {
        try {
            Method main = Class.forName(name, true, loader).getMethod("main", String[].class);
            main.invoke(null, (Object) new String[0]);
        } catch (Throwable failure) {
            Throwable shown = cause(failure);
            System.out.flush();
            System.err.println("Exception in thread \"main\" " + shown);
            System.exit(1);
        }
        System.out.flush();
        System.exit(0);
    }

    // -- values -------------------------------------------------------------------------------
    private static Throwable cause(Throwable failure) {
        while ((failure instanceof InvocationTargetException || failure instanceof ExceptionInInitializerError) && failure.getCause() != null) {
            failure = failure.getCause();
        }
        return failure;
    }

    private static Map<String, Object> error(Throwable failure) {
        String java = failure.getClass().getSimpleName();
        String message = failure.getMessage() == null ? "" : failure.getMessage();
        if (netName != null) {
            try {
                return error((String) netName.invoke(null, failure), (String) netMessage.invoke(null, failure));
            } catch (ReflectiveOperationException unexpected) {
                return error(java, message);
            }
        }
        if (rawNames) {
            return error(java, message);
        }
        String name = PYTHON_NAMES.getOrDefault(java, java);
        if (java.equals("ArithmeticException")) {
            // ZeroDivisionError and OverflowError are both ArithmeticException in the generated code.
            name = message.contains("by zero") || message.contains("negative power") ? "ZeroDivisionError" : "OverflowError";
        }
        if (java.equals("StackOverflowError")) {
            message = "maximum recursion depth exceeded";
        }
        return error(name, message);
    }

    private static Map<String, Object> error(String name, String message) {
        return Map.of("name", name, "message", truncate(message));
    }

    private static String truncate(String text) {
        return text.length() <= LIMIT ? text : text.substring(0, LIMIT);
    }

    private static Map<String, Object> encode(Object value, int depth) {
        if (value == null) {
            return Map.of("t", "null");
        }
        if (value instanceof Boolean flag) {
            return Map.of("t", "bool", "v", flag);
        }
        if (value instanceof Long || value instanceof Integer || value instanceof Short || value instanceof Byte) {
            return Map.of("t", "int", "v", hex(BigInteger.valueOf(((Number) value).longValue())));
        }
        if (value instanceof Character c) {
            return Map.of("t", "string", "v", String.valueOf(c));
        }
        if (value instanceof Double || value instanceof Float) {
            double d = ((Number) value).doubleValue();
            boolean negativeZero = d == 0 && 1 / d < 0;
            if (Double.isFinite(d) && d == Math.rint(d) && !negativeZero) {
                return Map.of("t", "float", "v", hex(new BigDecimal(d).toBigInteger()), "integral", true);
            }
            return Map.of("t", "float", "v", negativeZero ? "-0.0" : Double.toString(d));
        }
        if (value instanceof String text && text.length() <= LIMIT) {
            return Map.of("t", "string", "v", text);
        }
        if (value.getClass().isArray() && Array.getLength(value) <= LIMIT && depth < 20) {
            List<Object> encoded = new ArrayList<>();
            for (int i = 0; i < Array.getLength(value); i++) {
                encoded.add(encode(Array.get(value, i), depth + 1));
            }
            return Map.of("t", "array", "v", encoded);
        }
        if (value instanceof List<?> items && items.size() <= LIMIT && depth < 20) {
            List<Object> encoded = new ArrayList<>();
            for (Object item : items) {
                encoded.add(encode(item, depth + 1));
            }
            return Map.of("t", "array", "v", encoded);
        }
        return Map.of("t", "opaque", "v", value.getClass().getSimpleName());
    }

    private static String hex(BigInteger number) {
        return (number.signum() < 0 ? "-0x" : "0x") + number.abs().toString(16);
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> map(Object value) {
        return (Map<String, Object>) value;
    }

    @SuppressWarnings("unchecked")
    private static List<Object> list(Object value) {
        return (List<Object>) value;
    }

    // -- JSON ---------------------------------------------------------------------------------
    private static void emit(Map<String, ?> event) throws IOException {
        out.write((write(event) + "\n").getBytes(StandardCharsets.UTF_8));
        out.flush();
    }

    private static String write(Object value) {
        if (value == null) {
            return "null";
        }
        if (value instanceof Boolean || value instanceof Number) {
            return value.toString();
        }
        if (value instanceof String text) {
            StringBuilder json = new StringBuilder("\"");
            for (char c : text.toCharArray()) {
                switch (c) {
                    case '"' -> json.append("\\\"");
                    case '\\' -> json.append("\\\\");
                    case '\n' -> json.append("\\n");
                    case '\r' -> json.append("\\r");
                    case '\t' -> json.append("\\t");
                    default -> {
                        if (c < 0x20 || Character.isSurrogate(c) || c > 0x7e) {
                            json.append(String.format("\\u%04x", (int) c));
                        } else {
                            json.append(c);
                        }
                    }
                }
            }
            return json.append('"').toString();
        }
        if (value instanceof Map<?, ?> object) {
            StringBuilder json = new StringBuilder("{");
            for (Map.Entry<?, ?> entry : object.entrySet()) {
                json.append(json.length() > 1 ? "," : "").append(write(String.valueOf(entry.getKey()))).append(':').append(write(entry.getValue()));
            }
            return json.append('}').toString();
        }
        if (value instanceof List<?> items) {
            StringBuilder json = new StringBuilder("[");
            for (Object item : items) {
                json.append(json.length() > 1 ? "," : "").append(write(item));
            }
            return json.append(']').toString();
        }
        return write(value.toString());
    }

    /** Minimal JSON reader: the plan is written by CodeTranslator itself. */
    private static final class Json {
        private final String text;
        private int at;

        Json(String text) {
            this.text = text;
        }

        Object value() {
            skip();
            char c = text.charAt(at);
            if (c == '{') {
                Map<String, Object> object = new LinkedHashMap<>();
                at++;
                skip();
                while (text.charAt(at) != '}') {
                    String key = (String) value();
                    skip();
                    at++; // :
                    object.put(key, value());
                    skip();
                    if (text.charAt(at) == ',') {
                        at++;
                        skip();
                    }
                }
                at++;
                return object;
            }
            if (c == '[') {
                List<Object> array = new ArrayList<>();
                at++;
                skip();
                while (text.charAt(at) != ']') {
                    array.add(value());
                    skip();
                    if (text.charAt(at) == ',') {
                        at++;
                        skip();
                    }
                }
                at++;
                return array;
            }
            if (c == '"') {
                StringBuilder string = new StringBuilder();
                at++;
                while (text.charAt(at) != '"') {
                    char d = text.charAt(at++);
                    if (d == '\\') {
                        char e = text.charAt(at++);
                        switch (e) {
                            case 'n' -> string.append('\n');
                            case 'r' -> string.append('\r');
                            case 't' -> string.append('\t');
                            case 'b' -> string.append('\b');
                            case 'f' -> string.append('\f');
                            case 'u' -> {
                                string.append((char) Integer.parseInt(text.substring(at, at + 4), 16));
                                at += 4;
                            }
                            default -> string.append(e);
                        }
                    } else {
                        string.append(d);
                    }
                }
                at++;
                return string.toString();
            }
            if (text.startsWith("true", at) || text.startsWith("false", at) || text.startsWith("null", at)) {
                String word = text.startsWith("true", at) ? "true" : text.startsWith("false", at) ? "false" : "null";
                at += word.length();
                return word.equals("null") ? null : Boolean.valueOf(word);
            }
            int start = at;
            while (at < text.length() && "+-0123456789.eE".indexOf(text.charAt(at)) >= 0) {
                at++;
            }
            String number = text.substring(start, at);
            if (number.contains(".") || number.contains("e") || number.contains("E")) {
                return Double.parseDouble(number);
            }
            return Long.parseLong(number);
        }

        private void skip() {
            while (at < text.length() && Character.isWhitespace(text.charAt(at))) {
                at++;
            }
        }
    }
}
