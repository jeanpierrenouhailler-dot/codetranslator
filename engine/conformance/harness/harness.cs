// Guest program (C# side). Same protocol as Harness.java, harness.py and harness.mjs: keep them in step.
// Usage: dotnet harness.dll calls|tests PROJECT.dll, with the plan in /opt/ct/plan.json (started by csharp.py, which
// compiled the project into PROJECT.dll). Events are written to /out/result, one JSON object per line.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Numerics;
using System.Reflection;
using System.Text;
using System.Text.Json;

static class CtHarness
{
    const int Limit = 10_000;
    static readonly TextWriter Stdout = Console.Out;

    static int Main(string[] args)
    {
        string mode = args[0];
        Assembly project = Assembly.LoadFrom(args[1]);
        using JsonDocument plan = JsonDocument.Parse(File.ReadAllText("/opt/ct/plan.json"));
        if (mode == "calls")
        {
            Calls(plan.RootElement, project);
        }
        else
        {
            Tests(plan.RootElement, project);
        }
        Emit(new Dictionary<string, object> { ["id"] = "", ["state"] = "end" });
        return 0;
    }

    // -- calls ----------------------------------------------------------------------------------
    static void Calls(JsonElement plan, Assembly project)
    {
        foreach (JsonElement entry in plan.GetProperty("cases").EnumerateArray())
        {
            string id = entry.GetProperty("id").GetString();
            Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "start" });
            MethodInfo method;
            object[] arguments;
            try
            {
                Type type = Owner(project, entry);
                JsonElement[] values = entry.GetProperty("args").EnumerateArray().ToArray();
                method = Find(type, entry.GetProperty("function").GetString(), values.Length);
                ParameterInfo[] parameters = method.GetParameters();
                arguments = new object[values.Length];
                for (int i = 0; i < values.Length; i++)
                {
                    arguments[i] = Convert(parameters[i].ParameterType, values[i]);
                }
            }
            catch (Exception failure)
            {
                Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "unavailable", ["error"] = Error(Cause(failure)) });
                continue;
            }
            var printed = new StringWriter { NewLine = "\n" };
            Console.SetOut(printed);
            var result = new Dictionary<string, object> { ["id"] = id };
            try
            {
                result["value"] = Encode(method.Invoke(null, arguments), 0);
            }
            catch (Exception failure)
            {
                result["error"] = Error(Cause(failure));
            }
            finally
            {
                Console.Out.Flush();
                Console.SetOut(Stdout);
            }
            result["state"] = "done";
            // What the console would have written: UTF-8, where a lone surrogate becomes U+FFFD.
            result["stdout"] = Truncate(Encoding.UTF8.GetString(Encoding.UTF8.GetBytes(printed.ToString())));
            result["args_after"] = arguments.Select(a => (object)Encode(a, 0)).ToList();
            Emit(result);
        }
    }

    static Type Owner(Assembly project, JsonElement entry)
    {
        string name = entry.TryGetProperty("class", out JsonElement owner) ? owner.GetString()
            : Path.GetFileNameWithoutExtension(entry.GetProperty("module").GetString());
        return project.GetType(name, true);
    }

    static MethodInfo Find(Type type, string name, int count)
    {
        const BindingFlags all = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.DeclaredOnly;
        foreach (MethodInfo method in type.GetMethods(all))
        {
            if (method.Name == name && method.GetParameters().Length == count)
            {
                return method;
            }
        }
        throw new MissingMethodException($"Fonction {name} à {count} paramètre(s) absente de {type.Name}");
    }

    /// JSON values as the parameter types expect them: 2 becomes 2L for a long, 2.0 for a double.
    static object Convert(Type type, JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Null && !type.IsValueType)
        {
            return null;
        }
        if (type.IsArray && value.ValueKind == JsonValueKind.Array)
        {
            JsonElement[] items = value.EnumerateArray().ToArray();
            Array array = Array.CreateInstance(type.GetElementType(), items.Length);
            for (int i = 0; i < items.Length; i++)
            {
                array.SetValue(Convert(type.GetElementType(), items[i]), i);
            }
            return array;
        }
        if (type.IsGenericType && type.GetGenericTypeDefinition() == typeof(List<>) && value.ValueKind == JsonValueKind.Array)
        {
            var list = (IList)Activator.CreateInstance(type);
            foreach (JsonElement item in value.EnumerateArray())
            {
                list.Add(Convert(type.GetGenericArguments()[0], item));
            }
            return list;
        }
        if (value.ValueKind == JsonValueKind.Number)
        {
            bool integral = !value.GetRawText().Any(c => c == '.' || c == 'e' || c == 'E');
            if (integral && value.TryGetInt64(out long number))
            {
                if (type == typeof(long)) return number;
                if (type == typeof(int) && number == (int)number) return (int)number;
                if (type == typeof(short) && number == (short)number) return (short)number;
                if (type == typeof(sbyte) && number == (sbyte)number) return (sbyte)number;
            }
            if (type == typeof(double)) return value.GetDouble();
            if (type == typeof(float) && (float)value.GetDouble() == value.GetDouble()) return (float)value.GetDouble();
        }
        if (type == typeof(char) && value.ValueKind == JsonValueKind.String && value.GetString().Length == 1)
        {
            return value.GetString()[0];
        }
        if (type == typeof(string) && value.ValueKind == JsonValueKind.String)
        {
            return value.GetString();
        }
        if (type == typeof(bool) && (value.ValueKind == JsonValueKind.True || value.ValueKind == JsonValueKind.False))
        {
            return value.GetBoolean();
        }
        throw new ArgumentException($"Argument {value.GetRawText()} incompatible avec le type C# {type.Name}");
    }

    // -- tests ------------------------------------------------------------------------------------
    static void Tests(JsonElement plan, Assembly project)
    {
        foreach (JsonElement entry in plan.GetProperty("modules").EnumerateArray())
        {
            string key = entry.GetProperty("key").GetString();
            Type type;
            try
            {
                type = Owner(project, entry);
            }
            catch (Exception failure)
            {
                Emit(new Dictionary<string, object> { ["id"] = key, ["state"] = "unavailable", ["error"] = Error(Cause(failure)) });
                continue;
            }
            const BindingFlags all = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.DeclaredOnly;
            foreach (MethodInfo method in type.GetMethods(all).OrderBy(m => m.Name, StringComparer.Ordinal))
            {
                if (!method.Name.StartsWith("test", StringComparison.OrdinalIgnoreCase) || method.IsSpecialName
                    || method.Name.Contains('<'))
                {
                    continue;
                }
                string id = key + "::" + method.Name;
                if (method.GetParameters().Length > 0)
                {
                    Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "unsupported", ["message"] = "Test avec paramètres non pris en charge." });
                    continue;
                }
                Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "start" });
                try
                {
                    method.Invoke(null, null);
                    Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "passed", ["message"] = "" });
                }
                catch (Exception failure)
                {
                    Dictionary<string, object> problem = Error(Cause(failure));
                    Emit(new Dictionary<string, object> { ["id"] = id, ["state"] = "failed", ["message"] = Truncate(problem["name"] + ": " + problem["message"]) });
                }
            }
        }
    }

    // -- values -----------------------------------------------------------------------------------
    static Exception Cause(Exception failure)
    {
        while ((failure is TargetInvocationException || failure is TypeInitializationException) && failure.InnerException != null)
        {
            failure = failure.InnerException;
        }
        return failure;
    }

    static Dictionary<string, object> Error(Exception failure) =>
        new Dictionary<string, object> { ["name"] = failure.GetType().Name, ["message"] = Truncate(failure.Message ?? "") };

    static string Truncate(string text) => text.Length <= Limit ? text : text.Substring(0, Limit);

    static Dictionary<string, object> Encode(object value, int depth)
    {
        switch (value)
        {
            case null:
                return new Dictionary<string, object> { ["t"] = "null" };
            case bool flag:
                return new Dictionary<string, object> { ["t"] = "bool", ["v"] = flag };
            case long or int or short or sbyte or byte:
                return new Dictionary<string, object> { ["t"] = "int", ["v"] = Hex(new BigInteger(System.Convert.ToInt64(value))) };
            case char c:
                return new Dictionary<string, object> { ["t"] = "string", ["v"] = c.ToString() };
            case double or float:
                double d = System.Convert.ToDouble(value);
                bool negativeZero = d == 0 && double.IsNegative(d);
                if (double.IsFinite(d) && d == Math.Round(d) && !negativeZero)
                {
                    return new Dictionary<string, object> { ["t"] = "float", ["v"] = Hex(new BigInteger(d)), ["integral"] = true };
                }
                return new Dictionary<string, object> { ["t"] = "float", ["v"] = negativeZero ? "-0.0" : d.ToString("R", CultureInfo.InvariantCulture) };
            case string text when text.Length <= Limit:
                return new Dictionary<string, object> { ["t"] = "string", ["v"] = text };
            case Array array when array.Length <= Limit && depth < 20:
                return new Dictionary<string, object> { ["t"] = "array", ["v"] = array.Cast<object>().Select(x => (object)Encode(x, depth + 1)).ToList() };
            case IList list when list.Count <= Limit && depth < 20:
                return new Dictionary<string, object> { ["t"] = "array", ["v"] = list.Cast<object>().Select(x => (object)Encode(x, depth + 1)).ToList() };
            default:
                return new Dictionary<string, object> { ["t"] = "opaque", ["v"] = value.GetType().Name };
        }
    }

    static string Hex(BigInteger number) =>
        (number.Sign < 0 ? "-0x" : "0x") + BigInteger.Abs(number).ToString("x").TrimStart('0').PadLeft(1, '0');

    // -- JSON ---------------------------------------------------------------------------------------
    static void Emit(Dictionary<string, object> evt)
    {
        File.AppendAllText("/out/result", Write(evt) + "\n", new UTF8Encoding(false));
    }

    static string Write(object value)
    {
        switch (value)
        {
            case null:
                return "null";
            case bool flag:
                return flag ? "true" : "false";
            case string text:
                var json = new StringBuilder("\"");
                foreach (char c in text)
                {
                    switch (c)
                    {
                        case '"': json.Append("\\\""); break;
                        case '\\': json.Append("\\\\"); break;
                        case '\n': json.Append("\\n"); break;
                        case '\r': json.Append("\\r"); break;
                        case '\t': json.Append("\\t"); break;
                        default:
                            if (c < 0x20 || c > 0x7e)
                            {
                                json.Append("\\u").Append(((int)c).ToString("x4"));
                            }
                            else
                            {
                                json.Append(c);
                            }
                            break;
                    }
                }
                return json.Append('"').ToString();
            case Dictionary<string, object> map:
                return "{" + string.Join(",", map.Select(kv => Write(kv.Key) + ":" + Write(kv.Value))) + "}";
            case IEnumerable<object> items:
                return "[" + string.Join(",", items.Select(Write)) + "]";
            default:
                return Write(value.ToString());
        }
    }
}
